"""PPO with a mirror-symmetry loss (Yu, Turk & Liu 2018, "Learning Symmetric and
Low-Energy Locomotion"): the policy's mean action for the mirrored state should
be the mirrored action, and the critic should value both alike,

  L_sym = coef * ( mean |mu(M_o s) - M_a mu(s)|^2  +  vf_share * mean (V(M_o s) - V(s))^2 )

added to the PPO loss on every minibatch (gradient through both halves). The
maps are sumo/mirror.py's OBS and ACT. The action noise (state-independent
log_std) is kept exactly symmetric by projection after every step.

Works on the *normalized* observations in the rollout buffer, which is right
only while VecNormalize's stats are mirror-symmetric: train() symmetrizes them
before every update (mirror.symmetrize_rms), and train.py once at the start.

`sym_coef` ramps in linearly over `sym_ramp` timesteps from `sym_t0` (train.py:
the run's first step with the loss, kept in mirror_start.txt so a chunked run
doesn't restart the ramp every chunk): a policy warm-started from an asymmetric
one shouldn't be yanked into symmetry at once.

Optionally (set_distill, train.py --distill) a second extra term, the goal
self-distillation of sumo/goal_distill.py (marked "# distill"), its weight fading
linearly to 0 over `distill_fade` timesteps from `distill_t0`.

Optionally (set_anchor, train.py --anchor) a third, the anchor (marked "# anchor"): on
the rehearsal workers' states only, the squared gap between the policy's mean action and a
frozen copy of the policy the run started from (Learning without Forgetting, Li & Hoiem
2016; Kickstarting, Schmitt et al. 2018; Wolczyk et al. 2024 found this kind of behaviour
anchor kept a fine-tuned policy's old skills best). Each update draws ANCHOR_SAMPLES of
those states from the rollout, the frozen policy's actions computed once.

train() is SB3 2.9.2's PPO.train with the extra terms (marked "# sym", "# distill", "# anchor");
keep it in step with the installed version.
"""
from __future__ import annotations

import numpy as np
import torch as th
from gymnasium import spaces
from stable_baselines3 import PPO
from stable_baselines3.common.utils import explained_variance
from torch.nn import functional as F

from . import goal_distill
from .mirror import ACT, OBS, symmetrize_rms

ANCHOR_SAMPLES = 1024      # rehearsal states drawn per minibatch for the anchor


class SymmetricPPO(PPO):
    def __init__(self, *args, sym_coef: float = 1.0, sym_vf_share: float = 0.5,
                 sym_ramp: float = 2e6, sym_t0: int = 0, **kwargs):
        super().__init__(*args, **kwargs)
        self.set_symmetry(sym_coef, sym_vf_share, sym_ramp, sym_t0)
        self.set_distill(0.0)
        self.set_anchor(0.0)

    def set_symmetry(self, coef: float, vf_share: float = 0.5, ramp: float = 2e6, t0: int = 0):
        self.sym_coef, self.sym_vf_share, self.sym_ramp, self.sym_t0 = coef, vf_share, ramp, t0
        self._project_log_std()

    def current_sym_coef(self) -> float:
        if self.sym_ramp <= 0:
            return self.sym_coef
        return self.sym_coef * float(np.clip((self.num_timesteps - self.sym_t0) / self.sym_ramp, 0.0, 1.0))

    def set_distill(self, coef: float, fade: float = 0.0, t0: int = 0, stand_off: float = 0.3,
                    teacher=None, teacher_rms=None, teacher_eps: float = 1e-8):
        """Goal self-distillation (sumo/goal_distill.py) at `coef`, fading to 0 over
        `fade` timesteps from t0 (fade <= 0: no fade), toward the frozen `teacher`
        policy (an SB3 ActorCriticPolicy) and its observation normalizer."""
        self.distill_coef, self.distill_fade, self.distill_t0 = coef, fade, t0
        self.distill_stand_off = stand_off
        self.distill_teacher = teacher
        if teacher is not None:
            teacher.set_training_mode(False)
            for p in teacher.parameters():
                p.requires_grad_(False)
            dev = self.device
            self._t_mean = th.as_tensor(teacher_rms.mean, dtype=th.float32, device=dev)
            self._t_std = th.sqrt(th.as_tensor(teacher_rms.var, dtype=th.float32, device=dev) + teacher_eps)

    def set_anchor(self, coef: float, envs=None, teacher=None, teacher_rms=None, teacher_eps: float = 1e-8):
        """The anchor at `coef` on the samples of workers `envs` (indices), toward the frozen
        `teacher` policy and its observation normalizer."""
        self.anchor_coef, self.anchor_envs, self.anchor_teacher = coef, list(envs or []), teacher
        if teacher is not None:
            teacher.set_training_mode(False)
            for p in teacher.parameters():
                p.requires_grad_(False)
            dev = self.device
            self._a_mean = th.as_tensor(teacher_rms.mean, dtype=th.float32, device=dev)
            self._a_std = th.sqrt(th.as_tensor(teacher_rms.var, dtype=th.float32, device=dev) + teacher_eps)

    def _anchor_pool(self, vn):
        """(the anchored workers' normalized observations from this rollout, the frozen
        policy's mean actions on them), or None."""
        if getattr(self, "anchor_coef", 0.0) <= 0 or getattr(self, "anchor_teacher", None) is None                 or not self.anchor_envs or vn is None or not vn.norm_obs:
            return None
        obs = self.rollout_buffer.observations[:, self.anchor_envs]      # (steps, envs, dim), not yet flattened
        obs = th.as_tensor(obs.reshape(-1, obs.shape[-1]), dtype=th.float32, device=self.device)
        rms = vn.obs_rms
        mean = th.as_tensor(rms.mean, dtype=obs.dtype, device=obs.device)
        std = th.sqrt(th.as_tensor(rms.var, dtype=obs.dtype, device=obs.device) + vn.epsilon)
        t_obs = ((obs * std + mean - self._a_mean) / self._a_std).clamp(-vn.clip_obs, vn.clip_obs)
        with th.no_grad():
            target = th.cat([self.anchor_teacher.get_distribution(c).distribution.mean
                             for c in th.split(t_obs, 4096)])
        return obs, target

    def _anchor_loss(self, pool) -> th.Tensor:
        obs, target = pool
        idx = th.randint(0, obs.shape[0], (min(ANCHOR_SAMPLES, obs.shape[0]),), device=obs.device)
        mu = self.policy.get_distribution(obs[idx]).distribution.mean
        return th.mean((mu - target[idx]) ** 2)

    def _excluded_save_params(self) -> list[str]:
        # the frozen teachers live in the run (distill_teacher.zip, anchor_teacher.zip), not in every save
        return super()._excluded_save_params() + ["distill_teacher", "_t_mean", "_t_std",
                                                  "anchor_teacher", "_a_mean", "_a_std"]

    def current_distill_coef(self) -> float:
        c = getattr(self, "distill_coef", 0.0)       # (a loaded model: set_distill never ran)
        if c <= 0 or getattr(self, "distill_teacher", None) is None:
            return 0.0
        if self.distill_fade <= 0:
            return c
        return c * float(np.clip(1.0 - (self.num_timesteps - self.distill_t0) / self.distill_fade, 0.0, 1.0))

    def _distill_loss(self, obs: th.Tensor, vn) -> tuple[th.Tensor, float]:
        """(the mean squared gap between student and teacher mean actions over the
        samples it applies to, their share of the minibatch)."""
        rms = vn.obs_rms
        mean = th.as_tensor(rms.mean, dtype=obs.dtype, device=obs.device)
        std = th.sqrt(th.as_tensor(rms.var, dtype=obs.dtype, device=obs.device) + vn.epsilon)
        raw, mask = goal_distill.with_goal(obs * std + mean, self.distill_stand_off)
        if not bool(mask.any()):
            return obs.new_zeros(()), 0.0
        t_obs = ((raw[mask] - self._t_mean) / self._t_std).clamp(-vn.clip_obs, vn.clip_obs)
        with th.no_grad():
            target = self.distill_teacher.get_distribution(t_obs).distribution.mean
        mu = self.policy.get_distribution(obs[mask]).distribution.mean
        return th.mean((mu - target) ** 2), float(mask.float().mean())

    def _project_log_std(self):
        ls = getattr(getattr(self, "policy", None), "log_std", None)   # (none yet inside load())
        if ls is not None and ls.shape[0] == len(ACT):
            with th.no_grad():
                ls.copy_(0.5 * (ls + ls[th.as_tensor(ACT.perm)]))

    def _symmetry_loss(self, obs: th.Tensor) -> tuple[th.Tensor, th.Tensor]:
        both = th.cat([obs, OBS(obs)], dim=0)
        mu = self.policy.get_distribution(both).distribution.mean
        v = self.policy.predict_values(both).flatten()
        n = obs.shape[0]
        sym_pi = th.mean((mu[n:] - ACT(mu[:n])) ** 2)
        sym_v = th.mean((v[n:] - v[:n]) ** 2)
        return sym_pi, sym_v

    def train(self) -> None:
        vn = self.get_vec_normalize_env()                                          # sym
        if vn is not None and vn.norm_obs:                                         # sym
            symmetrize_rms(vn.obs_rms)                                             # sym
        coef = self.current_sym_coef()                                             # sym
        sym_pi_losses, sym_v_losses = [], []                                       # sym
        dcoef = self.current_distill_coef() if vn is not None and vn.norm_obs else 0.0   # distill
        distill_losses, distill_shares = [], []                                    # distill
        pool = self._anchor_pool(vn)                                               # anchor
        anchor_losses = []                                                         # anchor

        self.policy.set_training_mode(True)
        self._update_learning_rate(self.policy.optimizer)
        clip_range = self.clip_range(self._current_progress_remaining)  # type: ignore[operator]
        if self.clip_range_vf is not None:
            clip_range_vf = self.clip_range_vf(self._current_progress_remaining)  # type: ignore[operator]

        entropy_losses = []
        pg_losses, value_losses = [], []
        clip_fractions = []

        continue_training = True
        for epoch in range(self.n_epochs):
            approx_kl_divs = []
            for rollout_data in self.rollout_buffer.get(self.batch_size):
                actions = rollout_data.actions
                if isinstance(self.action_space, spaces.Discrete):
                    actions = rollout_data.actions.long().flatten()

                values, log_prob, entropy = self.policy.evaluate_actions(rollout_data.observations, actions)
                values = values.flatten()
                advantages = rollout_data.advantages
                if self.normalize_advantage and len(advantages) > 1:
                    advantages = (advantages - advantages.mean()) / (advantages.std() + 1e-8)

                ratio = th.exp(log_prob - rollout_data.old_log_prob)
                policy_loss_1 = advantages * ratio
                policy_loss_2 = advantages * th.clamp(ratio, 1 - clip_range, 1 + clip_range)
                policy_loss = -th.min(policy_loss_1, policy_loss_2).mean()

                pg_losses.append(policy_loss.item())
                clip_fraction = th.mean((th.abs(ratio - 1) > clip_range).float()).item()
                clip_fractions.append(clip_fraction)

                if self.clip_range_vf is None:
                    values_pred = values
                else:
                    values_pred = rollout_data.old_values + th.clamp(
                        values - rollout_data.old_values, -clip_range_vf, clip_range_vf
                    )
                value_loss = F.mse_loss(rollout_data.returns, values_pred)
                value_losses.append(value_loss.item())

                if entropy is None:
                    entropy_loss = -th.mean(-log_prob)
                else:
                    entropy_loss = -th.mean(entropy)
                entropy_losses.append(entropy_loss.item())

                loss = policy_loss + self.ent_coef * entropy_loss + self.vf_coef * value_loss

                sym_pi, sym_v = self._symmetry_loss(rollout_data.observations)     # sym
                sym_pi_losses.append(sym_pi.item())                                # sym
                sym_v_losses.append(sym_v.item())                                  # sym
                if coef > 0:                                                       # sym
                    loss = loss + coef * (sym_pi + self.sym_vf_share * sym_v)      # sym
                if dcoef > 0:                                                      # distill
                    dl, share = self._distill_loss(rollout_data.observations, vn)  # distill
                    distill_losses.append(dl.item())                               # distill
                    distill_shares.append(share)                                   # distill
                    loss = loss + dcoef * dl                                       # distill
                if pool is not None:                                               # anchor
                    al = self._anchor_loss(pool)                                   # anchor
                    anchor_losses.append(al.item())                                # anchor
                    loss = loss + self.anchor_coef * al                            # anchor

                with th.no_grad():
                    log_ratio = log_prob - rollout_data.old_log_prob
                    approx_kl_div = th.mean((th.exp(log_ratio) - 1) - log_ratio).cpu().numpy()
                    approx_kl_divs.append(approx_kl_div)

                if self.target_kl is not None and approx_kl_div > 1.5 * self.target_kl:
                    continue_training = False
                    if self.verbose >= 1:
                        print(f"Early stopping at step {epoch} due to reaching max kl: {approx_kl_div:.2f}")
                    break

                self.policy.optimizer.zero_grad()
                loss.backward()
                th.nn.utils.clip_grad_norm_(self.policy.parameters(), self.max_grad_norm)
                self.policy.optimizer.step()
                if coef > 0:                                                       # sym
                    self._project_log_std()                                        # sym

            self._n_updates += 1
            if not continue_training:
                break

        explained_var = explained_variance(self.rollout_buffer.values.flatten(), self.rollout_buffer.returns.flatten())

        self.logger.record("train/entropy_loss", np.mean(entropy_losses))
        self.logger.record("train/policy_gradient_loss", np.mean(pg_losses))
        self.logger.record("train/value_loss", np.mean(value_losses))
        self.logger.record("train/approx_kl", np.mean(approx_kl_divs))
        self.logger.record("train/clip_fraction", np.mean(clip_fractions))
        self.logger.record("train/loss", loss.item())
        self.logger.record("train/explained_variance", explained_var)
        self.logger.record("train/sym_pi", np.mean(sym_pi_losses))                 # sym
        self.logger.record("train/sym_v", np.mean(sym_v_losses))                   # sym
        self.logger.record("train/sym_coef", coef)                                 # sym
        if dcoef > 0:                                                              # distill
            self.logger.record("train/distill", np.mean(distill_losses))           # distill
            self.logger.record("train/distill_share", np.mean(distill_shares))     # distill
            self.logger.record("train/distill_coef", dcoef)                        # distill
        if anchor_losses:                                                          # anchor
            self.logger.record("train/anchor", np.mean(anchor_losses))             # anchor
        if hasattr(self.policy, "log_std"):
            self.logger.record("train/std", th.exp(self.policy.log_std).mean().item())

        self.logger.record("train/n_updates", self._n_updates, exclude="tensorboard")
        self.logger.record("train/clip_range", clip_range)
        if self.clip_range_vf is not None:
            self.logger.record("train/clip_range_vf", clip_range_vf)
