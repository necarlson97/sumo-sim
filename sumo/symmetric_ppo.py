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

train() is SB3 2.9.2's PPO.train with the extra term (marked "# sym"); keep it
in step with the installed version.
"""
from __future__ import annotations

import numpy as np
import torch as th
from gymnasium import spaces
from stable_baselines3 import PPO
from stable_baselines3.common.utils import explained_variance
from torch.nn import functional as F

from .mirror import ACT, OBS, symmetrize_rms


class SymmetricPPO(PPO):
    def __init__(self, *args, sym_coef: float = 1.0, sym_vf_share: float = 0.5,
                 sym_ramp: float = 2e6, sym_t0: int = 0, **kwargs):
        super().__init__(*args, **kwargs)
        self.set_symmetry(sym_coef, sym_vf_share, sym_ramp, sym_t0)

    def set_symmetry(self, coef: float, vf_share: float = 0.5, ramp: float = 2e6, t0: int = 0):
        self.sym_coef, self.sym_vf_share, self.sym_ramp, self.sym_t0 = coef, vf_share, ramp, t0
        self._project_log_std()

    def current_sym_coef(self) -> float:
        if self.sym_ramp <= 0:
            return self.sym_coef
        return self.sym_coef * float(np.clip((self.num_timesteps - self.sym_t0) / self.sym_ramp, 0.0, 1.0))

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
        if hasattr(self.policy, "log_std"):
            self.logger.record("train/std", th.exp(self.policy.log_std).mean().item())

        self.logger.record("train/n_updates", self._n_updates, exclude="tensorboard")
        self.logger.record("train/clip_range", clip_range)
        if self.clip_range_vf is not None:
            self.logger.record("train/clip_range_vf", clip_range_vf)
