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

Optionally (set_imitate, train.py --imitate) a fourth, helped imitation (marked "# imitate"):
on the rollout's helped steps (stages.Stage.imitation, collected by train.py's
ImitateCallback through note_imitate), the squared gap between the policy's mean action and
the action the help carried out, on the dims the help set, from the observation with the
help's cues replaced by what an unhelped episode shows (so the move is learnt from inputs the
policy has without the help). Stages may also label unhelped steps with what the help would
have done (stages.Stage.label_types, DAgger), each row weighted by its "weight". PPO credits the policy's own sampled action, which the help
overrode, so without this helped wins never taught the move (2026-11-21: helped pull 35 wins
in 48, unhelped 4). Each update draws IMITATE_SAMPLES of those steps per minibatch. A row may carry several valid targets
("alts", Drills' strike strokes): per group of dims the nearest to the policy's mean is imitated (_pick_alts),
so the policy is never pulled to an average of two. A row that was shown one of them ("shown", "strokes": per
group its stroke's id and index) imitates that one instead, its group's dims weighted by how the stroke went
(_stroke_weights: IMITATE_HIT if it landed, IMITATE_MISS if not, or not known this rollout), each outcome
arriving on a later row of the same worker ("stroke_done").

Optionally (set_costs, train.py --cost-weights) a cost critic (marked "# cost"): behaviour
costs (sumo/costs.py) kept out of the reward get a value network of their own, one output per
priced cost, so the outcome's noise doesn't drown them (docs/rl_techniques.md §15 "A critic per
cost"). The rollout replay (worker_rollouts.py) runs GAE per cost into _cost_adv / _cost_ret;
each minibatch's advantage is then PPO-Lagrangian's

  A = (A_task_normalized - sum_k lambda_k (A_k - mean A_k)) / (1 + sum_k lambda_k)

(the costs' advantages centred, not scaled: lambda prices a unit of cost against a std of the
task's surprise), and the cost critic regresses on the cost returns with its own Adam (and the
mirror loss's critic share, when on). It is not part of the policy: saved beside the zip as
<base>_costcritic.pt (save_cost_critic / load_cost_critic), so every loader of policies is
untouched.

Optionally (set_floor, train.py --trunk-floor) an action floor (marked "# floor"): on every minibatch
state, a one-sided squared gap pulling the policy's mean up wherever it sits under a floor on some
action dims (the trunk's effort: forced to 0.3 on the frozen 2026-11-28 policy at H 0.299 it won
356 of 600 episodes to its own 0.07's 330, runs/probe/human/trunk_probe.py; docs/hand_holds.md
"Floors"). Each step's target is no more than IMITATE_STEP of the noise's std above the mean; a
mean at or over the floor feels nothing, so the policy stays free to go higher.

Optionally (set_caps, train.py --caps) CAPS (Mysore et al. 2021, "Regularizing action policies for
smooth control"; marked "# caps"): on the mean action only, so exploration is untouched (the
2026-11 jitter reward taxed the noise instead), the temporal term: the squared change of the mean
action between consecutive steps of one episode in the rollout (the paper's spatial term, under a
nudge of the observation, was never used and was removed 2026-12-11). Aimed at the policy's 25 Hz
target dither (foot targets alternating every control step, lag-1 autocorrelation -0.5 to -0.7,
runs/probe/human/dither_split.py), which sank the PD's velocity target and the intent-relative
reflex (2026-12-01). Each update draws CAPS_SAMPLES pairs.

_train() is SB3 2.9.2's PPO.train with the extra terms (marked "# sym", "# distill", "# anchor", "# imitate",
"# floor", "# caps", "# cost"); keep it in step with the installed version.
"""
from __future__ import annotations


import numpy as np
import torch as th
from gymnasium import spaces
from stable_baselines3 import PPO
from stable_baselines3.common.type_aliases import RolloutBufferSamples
from stable_baselines3.common.utils import explained_variance
from torch.nn import functional as F

from . import goal_distill
from .mirror import ACT, OBS, symmetrize_rms

ANCHOR_SAMPLES = 1024      # rehearsal states drawn per minibatch for the anchor
IMITATE_SAMPLES = 1024     # helped steps drawn per minibatch for the imitation
CAPS_SAMPLES = 1024        # consecutive-step pairs drawn per minibatch for CAPS
# the imitation's trust region: each update's target is the help's action, but no more than
# IMITATE_STEP of the action noise's std from the policy's mean at the update's start, so the
# mean walks to the help over several rollouts. Smoke test 2026-11-21 (4 envs, help always
# on): the full target at once spiked the update's approx KL to 3.8 and 10.7 (0.02-0.05 without)
IMITATE_STEP = 0.25
# a shown stroke's dims (strike, Drills.strike_kinds): imitated in full if it landed a counted blow, at
# IMITATE_MISS if not (all strokes are valid; one that missed just isn't taught)
IMITATE_HIT = 1.0
IMITATE_MISS = 0.1
COST_NET = (256, 128)      # the cost critic's hidden layers (ELU, as the policy's)
COST_LR = 3e-4
_BUF_FIELDS = ("observations", "actions", "values", "log_probs", "advantages", "returns")   # RolloutBufferSamples' order
_LS_PERM = {}              # device -> ACT.perm there (_project_log_std)


class SymmetricPPO(PPO):
    def __init__(self, *args, sym_coef: float = 1.0, sym_vf_share: float = 0.5,
                 sym_ramp: float = 2e6, sym_t0: int = 0, **kwargs):
        super().__init__(*args, **kwargs)
        self.set_symmetry(sym_coef, sym_vf_share, sym_ramp, sym_t0)
        self.set_distill(0.0)
        self.set_anchor(0.0)
        self.set_imitate(0.0)
        self.set_floor({}, 0.0)
        self.set_costs([], {})

    # ------------------------------------------------------------------ cost critic
    def set_costs(self, names, weights: dict, lr: float = COST_LR):
        """A cost critic for these priced costs (costs.priced order), their multipliers
        `weights`; no names: off. Keeps an existing critic with the same names (a resumed
        chunk: load_cost_critic first), only taking the new multipliers."""
        names = list(names)
        self.cost_lambda = np.array([float(weights[k]) for k in names], dtype=np.float32)
        if not names:
            self.cost_names, self.cost_critic, self.cost_opt = [], None, None
            return
        if getattr(self, "cost_critic", None) is not None and self.cost_names == names:
            return
        self.cost_names = names
        d, layers = self.observation_space.shape[0], []
        for h in COST_NET:
            layers += [th.nn.Linear(d, h), th.nn.ELU()]
            d = h
        last = th.nn.Linear(d, len(names))
        with th.no_grad():            # starts predicting 0 cost everywhere
            last.weight.zero_()
            last.bias.zero_()
        self.cost_critic = th.nn.Sequential(*layers, last).to(self.device)
        self.cost_opt = th.optim.Adam(self.cost_critic.parameters(), lr=lr)

    def cost_values(self, obs) -> np.ndarray:
        """The cost critic's values (n, K) for normalized observations (n, dim)."""
        with th.no_grad():
            o = th.as_tensor(np.asarray(obs, dtype=np.float32), device=self.device)
            return th.cat([self.cost_critic(c) for c in th.split(o, 8192)]).cpu().numpy()

    def save_cost_critic(self, path: str):
        th.save({"names": self.cost_names, "state": self.cost_critic.state_dict(),
                 "opt": self.cost_opt.state_dict()}, path)

    def load_cost_critic(self, path: str, names) -> bool:
        """Take a saved cost critic if it prices the same costs. True if taken."""
        blob = th.load(path, map_location=self.device, weights_only=False)
        if list(blob["names"]) != list(names):
            return False
        lam = dict(zip(getattr(self, "cost_names", []), getattr(self, "cost_lambda", [])))
        self.set_costs([], {})
        self.set_costs(names, {k: float(lam.get(k, 0.0)) for k in names})
        self.cost_critic.load_state_dict(blob["state"])
        self.cost_opt.load_state_dict(blob["opt"])
        return True

    def _flat_batches(self, batch_size: int):
        """RolloutBuffer.get, also yielding each minibatch's flat indices (to pick the
        cost arrays' rows: same swap-and-flatten order). The rollout goes to the device
        once an update and the minibatches are cut there (SB3's _get_samples copies each
        one from numpy): the same permutation, rows and values."""
        buf = self.rollout_buffer
        n = buf.buffer_size * buf.n_envs
        bs = batch_size or n
        indices = np.random.permutation(n)
        if not buf.generator_ready:
            for name in _BUF_FIELDS:
                buf.__dict__[name] = buf.swap_and_flatten(buf.__dict__[name])
            buf.generator_ready = True
        dev = self.__dict__.get("_dev_rollout")
        if dev is None or dev[0] is not buf.observations:     # (a new rollout)
            dev = (buf.observations, [th.as_tensor(buf.__dict__[k].astype(np.float32, copy=False)
                                                   if k == "actions" else buf.__dict__[k], device=self.device)
                                      for k in _BUF_FIELDS])
            self.__dict__["_dev_rollout"] = dev
        obs, act, val, logp, adv, ret = dev[1]
        perm = th.as_tensor(indices, device=self.device)   # (one upload an epoch: each blocks until the GPU is idle)
        for start in range(0, n, bs):
            idx = perm[start:start + bs]
            yield RolloutBufferSamples(obs[idx], act[idx], val[idx].flatten(), logp[idx].flatten(),
                                       adv[idx].flatten(), ret[idx].flatten()), idx

    def set_input_gain(self, cols=(), gain: float = 1.0):
        """Each update's change to the first layers' weights on input columns `cols` (actor
        and critic) x `gain`: those inputs learn `gain` x as fast. Adam's steps don't scale with
        the gradient, so this is what a `gain` x larger input would do (normalized inputs can't
        be scaled up: VecNormalize divides it out). train.py --z-gain: the strategy block
        (since 2026-11-23: after 20M steps of drills_advanced its new slots' weights were
        0.17-0.28 against a typical input's 3.7, push's 1.2 and pull's 1.9)."""
        self.gain_cols, self.input_gain = [int(c) for c in cols], float(gain)

    def _first_layers(self):
        """[(first-layer weight, its input positions reading gain_cols)] (sumo/policy_net.py: the plain MLP's
        two first layers, or the multi-expert actor's gate, experts and critic)."""
        from .policy_net import first_layers, positions
        out = []
        for lin, lcols, _ in first_layers(self.policy):
            pos, _c = positions(lcols, getattr(self, "gain_cols", []))
            if len(pos):
                out.append((lin.weight, th.as_tensor(pos, device=lin.weight.device)))
        return out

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

    def set_anchor(self, coef: float, envs=None, teacher=None, teacher_rms=None, teacher_eps: float = 1e-8,
                   free=()):
        """The anchor at `coef` on the samples of workers `envs` (indices), toward the frozen
        `teacher` policy and its observation normalizer; action dims in `free` left out of it."""
        self.anchor_coef, self.anchor_envs, self.anchor_teacher = coef, list(envs or []), teacher
        self.anchor_free = sorted(int(i) for i in free)
        if teacher is not None:
            teacher.set_training_mode(False)
            for p in teacher.parameters():
                p.requires_grad_(False)
            dev = self.device
            self._a_mean = th.as_tensor(teacher_rms.mean, dtype=th.float32, device=dev)
            self._a_std = th.sqrt(th.as_tensor(teacher_rms.var, dtype=th.float32, device=dev) + teacher_eps)

    def set_imitate(self, coef: float, teacher=None, teacher_rms=None, teacher_eps: float = 1e-8):
        """Helped imitation at `coef` (0: off); its rows come from note_imitate. `teacher`: a
        frozen policy (and its observation normalizer) giving the target of self-distillation
        rows ("self": its mean action on the observation with the row's teacher inputs put in;
        without one, this policy's own at the update's start)."""
        self.imitate_coef = coef
        self._imitate_rows = []
        self.imitate_teacher = teacher
        if teacher is not None:
            teacher.set_training_mode(False)
            for p in teacher.parameters():
                p.requires_grad_(False)
            dev = self.device
            self._i_mean = th.as_tensor(teacher_rms.mean, dtype=th.float32, device=dev)
            self._i_std = th.sqrt(th.as_tensor(teacher_rms.var, dtype=th.float32, device=dev) + teacher_eps)

    def set_floor(self, floors: dict, coef: float):
        """Action floors {action index: floor in action units} at `coef` (0 or {}: off)."""
        self.floor_dims = sorted(int(k) for k in floors)
        self.floor_vals = [float(floors[k]) for k in self.floor_dims]
        self.floor_coef = float(coef) if self.floor_dims else 0.0

    def _floor_loss(self, obs):
        d = self.policy.get_distribution(obs).distribution
        dims = th.as_tensor(self.floor_dims, device=obs.device)
        mu, sd = d.mean[:, dims], d.stddev[:, dims].detach()
        fl = th.as_tensor(self.floor_vals, dtype=mu.dtype, device=obs.device)
        tgt = th.minimum(fl.expand_as(mu), mu.detach() + IMITATE_STEP * sd)
        with th.no_grad():
            short = th.relu(fl - mu)
        return (th.relu(tgt - mu) ** 2).mean(), float(short.mean()), float((short > 0).float().mean())

    def note_imitate(self, t: int, env_i: int, row: dict):
        """Rollout step `t`, worker `env_i` was helped: `row` is its info["imitate"]."""
        if getattr(self, "imitate_coef", 0.0) > 0:
            self._imitate_rows.append((t, env_i, row))

    def _imitate_pool(self, vn):
        """(normalized observations with the unhelped inputs put in, target actions, masks)
        for this rollout's helped steps, or None. Clears the rows."""
        rows, self._imitate_rows = getattr(self, "_imitate_rows", []), []
        if getattr(self, "imitate_coef", 0.0) <= 0 or not rows or vn is None or not vn.norm_obs:
            return None
        buf = self.rollout_buffer.observations                           # (steps, envs, dim), not yet flattened
        obs = np.stack([buf[t, i] for t, i, _ in rows]).astype(np.float32)
        t_obs = obs.copy()                                               # (self rows' teacher view)
        rms = vn.obs_rms
        mu_, sd_ = rms.mean, np.sqrt(rms.var + vn.epsilon)               # (elementwise: as per index)
        for k, (_, _, r) in enumerate(rows):
            j = r["idx"]
            obs[k, j] = np.clip((r["vals"] - mu_[j]) / sd_[j], -vn.clip_obs, vn.clip_obs)
            if r.get("self") and len(r["t_idx"]):
                j = r["t_idx"]
                t_obs[k, j] = np.clip((r["t_vals"] - mu_[j]) / sd_[j], -vn.clip_obs, vn.clip_obs)
        dev = self.device
        obs = th.as_tensor(obs, device=dev)
        raw = np.stack([np.asarray(r["action"], dtype=np.float32) for _, _, r in rows])
        act = th.tensor(raw, device=dev)                                 # (a copy: act is written in place)
        own = np.array([bool(r.get("self")) for _, _, r in rows])
        if own.any():                              # self-distillation: the teacher on the cued view
            tv = th.as_tensor(t_obs[own], device=dev)
            with th.no_grad():
                teach = getattr(self, "imitate_teacher", None)
                if teach is not None:
                    mean = th.as_tensor(rms.mean, dtype=th.float32, device=dev)
                    std = th.sqrt(th.as_tensor(rms.var, dtype=th.float32, device=dev) + vn.epsilon)
                    tv = ((tv * std + mean - self._i_mean) / self._i_std).clamp(-vn.clip_obs, vn.clip_obs)
                else:
                    teach = self.policy
                tgt = th.cat([teach.get_distribution(c).distribution.mean for c in th.split(tv, 4096)])
            act[th.as_tensor(own, device=dev)] = th.clamp(tgt, -1.0, 1.0)
            fixed = np.zeros(raw.shape, dtype=bool)   # a self row's "fixed" dims keep its own action (pull's arm label)
            for k, (_, _, r) in enumerate(rows):
                if r.get("fixed") is not None:
                    fixed[k] = r["fixed"]
            if fixed.any():
                act = th.where(th.as_tensor(fixed, device=dev), th.as_tensor(raw, device=dev), act)
        self._imitate_self_share = float(own.mean())
        mask = th.as_tensor(np.stack([r["mask"] for _, _, r in rows]), dtype=th.float32, device=dev)
        w = np.array([r.get("weight", 1.0) for _, _, r in rows], dtype=np.float32)
        dw, self._imitate_landed = self._stroke_weights(rows, raw.shape)   # shown strokes: by how they went
        helped = th.as_tensor((w >= 1.0) & ~np.array([bool(r.get("label")) for _, _, r in rows]), device=dev)
        with th.no_grad():                         # the trust region (IMITATE_STEP)
            dist = [self.policy.get_distribution(c).distribution for c in th.split(obs, 4096)]
            mu0 = th.cat([d.mean for d in dist])
            sd = th.cat([d.stddev for d in dist])
            self._imitate_alt0 = self._pick_alts(rows, act, mu0, sd)     # several valid targets: the nearest
            gap = act - mu0
            z = (gap.abs() / sd) * mask
            self._imitate_gap = float(z[helped].sum() / mask[helped].sum().clamp(min=1.0)) \
                if bool(helped.any()) else float("nan")     # (no helped step this rollout)
            self._imitate_gap_label = float(z[~helped].sum() / mask[~helped].sum().clamp(min=1.0)) \
                if bool((~helped).any()) else None
            step = IMITATE_STEP * sd * th.as_tensor(self._step_scale(rows, raw.shape), device=dev)
            act = mu0 + th.maximum(th.minimum(gap, step), -step)
        self._imitate_share = float(helped.sum()) / float(buf.shape[0] * buf.shape[1])
        self._imitate_label_share = float((~helped).sum()) / float(buf.shape[0] * buf.shape[1])
        if dw is not None:
            return obs, act, mask * th.as_tensor(w[:, None] * dw, device=dev), mask
        if bool(helped.all()):
            return obs, act, mask                  # (helped steps only: as before labels)
        return obs, act, mask * th.as_tensor(w, device=dev)[:, None], mask

    @staticmethod
    def _step_scale(rows, shape):
        """Per row and dim, the trust region's multiple of IMITATE_STEP: 1, or a row's "step" (dims, k) there."""
        k = np.ones(shape, dtype=np.float32)
        for j, (_, _, r) in enumerate(rows):
            if r.get("step") is not None:
                k[j, r["step"][0]] = r["step"][1]
        return k

    @staticmethod
    def _stroke_weights(rows, shape):
        """Rows shown strokes ("shown", "strokes": per alt group [id, index]): (per-dim weights (`shape`), share of
        those rows' strokes that landed), or (None, None) with none. A group's weight is IMITATE_HIT if its stroke
        landed by any row's "stroke_done" ([id, landed], keyed by worker), else IMITATE_MISS."""
        outcome = {}
        for _, i, r in rows:
            for sid, ok in r.get("stroke_done") or ():
                outcome[(i, int(sid))] = outcome.get((i, int(sid)), False) or bool(ok)
        dw, landed, n = None, 0, 0
        for k, (_, i, r) in enumerate(rows):
            if not r.get("shown") or r.get("strokes") is None:
                continue
            if dw is None:
                dw = np.ones(shape, dtype=np.float32)
            for (sid, _), g in zip(r["strokes"], r["alt_groups"]):
                ok = outcome.get((i, int(sid)), False)
                dw[k, np.asarray(g)] = IMITATE_HIT if ok else IMITATE_MISS
                landed += ok
                n += 1
        return dw, (landed / n if n else None)

    @staticmethod
    def _pick_alts(rows, act, mu0, sd):
        """Rows with "alts" (several valid targets, Drills' strike strokes): per group of dims ("alt_groups"), `act`
        (in place) takes the target nearest the policy's mean `mu0` (summed |gap| in its stds `sd`). Returns the
        share of picks that were each row's first target (None: no such rows)."""
        firsts, n = 0, 0
        for k, (_, _, r) in enumerate(rows):
            alts = r.get("alts")
            if alts is None or r.get("self") or r.get("shown"):     # (shown: its own stroke, _stroke_weights)
                continue
            alts = th.as_tensor(alts, dtype=act.dtype, device=act.device)
            for g in r["alt_groups"]:
                gi = th.as_tensor(g, device=act.device)
                z = ((alts[:, gi] - mu0[k, gi]).abs() / sd[k, gi]).sum(dim=1)
                j = int(th.argmin(z))
                act[k, gi] = alts[j, gi]
                firsts += j == 0
                n += 1
        return firsts / n if n else None

    def _imitate_loss(self, pool) -> th.Tensor:
        obs, act, mask = pool[:3]
        dims = pool[3] if len(pool) > 3 else mask   # weighted rows: mask x weight over the plain mask's count
        idx = th.randint(0, obs.shape[0], (min(IMITATE_SAMPLES, obs.shape[0]),), device=obs.device)
        mu = self.policy.get_distribution(obs[idx]).distribution.mean
        m = mask[idx]
        return ((mu - act[idx]) ** 2 * m).sum() / dims[idx].sum().clamp(min=1.0)

    def set_caps(self, t_coef: float):
        """CAPS's temporal term at weight `t_coef`; 0: off."""
        self.caps_t = float(t_coef)

    def note_caps_free(self, t: int, env_i: int, dims):
        """Rollout step `t`, worker `env_i`: CAPS leaves action `dims` alone (its info["caps_free"])."""
        if getattr(self, "caps_t", 0.0) > 0:
            if not hasattr(self, "_caps_free_rows"):
                self._caps_free_rows = []
            self._caps_free_rows.append((t, env_i, tuple(dims)))

    def _caps_pool(self):
        """(observations at t, at t + 1, per-dim weights or None) for every consecutive pair within one
        episode of this rollout; a dim either step marked caps_free weighs 0 in that pair. Clears the rows."""
        rows, self._caps_free_rows = getattr(self, "_caps_free_rows", []), []
        if getattr(self, "caps_t", 0.0) <= 0:
            return None
        obs = self.rollout_buffer.observations                      # (steps, envs, dim), normalized, not flattened
        keep = self.rollout_buffer.episode_starts[1:] == 0          # t + 1 isn't a new episode's first step
        a, b = obs[:-1][keep], obs[1:][keep]
        if len(a) == 0:
            return None
        dev = self.device
        w = None
        if rows:
            n_act = self.action_space.shape[0]
            free = np.ones(obs.shape[:2] + (n_act,), dtype=np.float32)
            for t, i, dims in rows:
                if 0 <= t < free.shape[0]:
                    free[t, i, [d for d in dims if d < n_act]] = 0.0
            w = th.as_tensor(np.minimum(free[:-1], free[1:])[keep], device=dev)
        return th.as_tensor(a, dtype=th.float32, device=dev), th.as_tensor(b, dtype=th.float32, device=dev), w

    def _caps_loss(self, pool) -> th.Tensor:
        a, b, w = pool
        idx = th.randint(0, a.shape[0], (min(CAPS_SAMPLES, a.shape[0]),), device=a.device)
        n = len(idx)
        mu = self.policy.get_distribution(th.cat([a[idx], b[idx]])).distribution.mean
        d2 = (mu[:n] - mu[n:]) ** 2
        return th.mean(d2 if w is None else d2 * w[idx])            # (freed dims count as 0: the rest unchanged)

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
        free = getattr(self, "anchor_free", [])
        if free:                                # (the mean over the anchored dims only)
            keep = th.ones(mu.shape[-1], dtype=th.bool, device=mu.device)
            keep[free] = False
            return th.mean((mu[:, keep] - target[idx][:, keep]) ** 2)
        return th.mean((mu - target[idx]) ** 2)

    def _excluded_save_params(self) -> list[str]:
        # the frozen teachers live in the run (distill_teacher.zip, anchor_teacher.zip), not in every save
        return super()._excluded_save_params() + ["distill_teacher", "_t_mean", "_t_std",
                                                  "anchor_teacher", "_a_mean", "_a_std",
                                                  "_imitate_rows", "_caps_free_rows", "imitate_teacher", "_i_mean", "_i_std",
                                                  # (the cost critic: <base>_costcritic.pt beside the zip)
                                                  "cost_critic", "cost_opt", "_cost_adv", "_cost_ret",
                                                  "_dev_rollout"]                 # (a device copy of the rollout)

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
            perm = _LS_PERM.get(ls.device)
            if perm is None:
                perm = _LS_PERM[ls.device] = th.as_tensor(ACT.perm, device=ls.device)
            with th.no_grad():
                ls.copy_(0.5 * (ls + ls[perm]))

    def _symmetry_loss(self, obs: th.Tensor) -> tuple[th.Tensor, th.Tensor]:
        both = th.cat([obs, OBS(obs)], dim=0)
        mu = self.policy.get_distribution(both).distribution.mean
        v = self.policy.predict_values(both).flatten()
        n = obs.shape[0]
        sym_pi = th.mean((mu[n:] - ACT(mu[:n])) ** 2)
        sym_v = th.mean((v[n:] - v[:n]) ** 2)
        return sym_pi, sym_v

    def train(self) -> None:
        """_train, with two things that only cost speed out of its way: Adam's step counts kept on
        the CPU (a load maps them to the GPU, and Adam then reads each one back, a sync per tensor
        a step; the same counts and bias corrections), and torch.distributions' argument checks off
        (a sync per distribution built; they only raise on NaNs, which the loss would show anyway)."""
        for opt in (self.policy.optimizer, getattr(self, "cost_opt", None)):
            for st in (opt.state.values() if opt is not None else ()):
                step = st.get("step")
                if isinstance(step, th.Tensor) and step.device.type != "cpu" \
                        and not any(g.get("capturable") or g.get("fused") for g in opt.param_groups):
                    st["step"] = step.cpu()
        check = th.distributions.Distribution._validate_args
        th.distributions.Distribution.set_default_validate_args(False)
        try:
            self._train()
        finally:
            th.distributions.Distribution.set_default_validate_args(check)
        params = list(self.policy.parameters())     # (what the checks stopped: a NaN must not train on)
        if not bool(th.stack([p.isfinite().all() for p in params]).all()):
            bad = [n for n, p in self.policy.named_parameters() if not bool(p.isfinite().all())]
            raise ValueError(f"the update left non-finite weights: {bad[:5]}")

    def _train(self) -> None:
        vn = self.get_vec_normalize_env()                                          # sym
        if vn is not None and vn.norm_obs:                                         # sym
            symmetrize_rms(vn.obs_rms)                                             # sym
        coef = self.current_sym_coef()                                             # sym
        gain = getattr(self, "input_gain", 1.0)                                    # z gain
        gain_layers = self._first_layers() if getattr(self, "gain_cols", []) and gain != 1.0 else []   # z gain (once: same tensors all update)
        sym_pi_losses, sym_v_losses = [], []                                       # sym
        dcoef = self.current_distill_coef() if vn is not None and vn.norm_obs else 0.0   # distill
        distill_losses, distill_shares = [], []                                    # distill
        pool = self._anchor_pool(vn)                                               # anchor
        anchor_losses = []                                                         # anchor
        ipool = self._imitate_pool(vn)                                             # imitate
        imitate_losses = []                                                        # imitate
        cpool = self._caps_pool()                                                  # caps
        caps_losses = []                                                           # caps
        fcoef = getattr(self, "floor_coef", 0.0)                                   # floor
        balance_losses = []                                                        # moe
        floor_losses, floor_gaps, floor_shares = [], [], []                        # floor
        cc = getattr(self, "cost_critic", None)                                    # cost
        if cc is not None and getattr(self, "_cost_adv", None) is None:            # cost (SB3's own loop runs no cost GAE)
            raise RuntimeError("cost critic: the rollout gave no cost advantages (needs worker rollouts)")
        if cc is not None:                                                         # cost
            sf = self.rollout_buffer.swap_and_flatten                              # cost
            c_adv = th.as_tensor(sf(self._cost_adv), dtype=th.float32, device=self.device)   # cost (N, K)
            c_ret = th.as_tensor(sf(self._cost_ret), dtype=th.float32, device=self.device)   # cost
            lam = th.as_tensor(self.cost_lambda, device=self.device)               # cost
            cost_losses = []                                                       # cost
            cc.train()                                                             # cost

        self.policy.set_training_mode(True)
        self._update_learning_rate(self.policy.optimizer)
        clip_range = self.clip_range(self._current_progress_remaining)  # type: ignore[operator]
        if self.clip_range_vf is not None:
            clip_range_vf = self.clip_range_vf(self._current_progress_remaining)  # type: ignore[operator]

        entropy_losses = []
        pg_losses, value_losses = [], []
        clip_fractions = []

        continue_training = True
        w_gate = None                                                              # moe
        for epoch in range(self.n_epochs):
            approx_kl_divs = []
            for rollout_data, idx in self._flat_batches(self.batch_size):
                actions = rollout_data.actions
                if isinstance(self.action_space, spaces.Discrete):
                    actions = rollout_data.actions.long().flatten()

                values, log_prob, entropy = self.policy.evaluate_actions(rollout_data.observations, actions)
                w_gate = getattr(self.policy.mlp_extractor, "last_weights", None)  # moe: this minibatch's gate weights
                values = values.flatten()
                advantages = rollout_data.advantages
                if self.normalize_advantage and len(advantages) > 1:
                    advantages = (advantages - advantages.mean()) / (advantages.std() + 1e-8)
                if cc is not None:                                                 # cost: PPO-Lagrangian
                    a_c = c_adv[idx]                                               # cost
                    a_c = a_c - a_c.mean(dim=0)                                    # cost
                    advantages = (advantages - (a_c * lam).sum(dim=1)) / (1.0 + lam.sum())   # cost

                ratio = th.exp(log_prob - rollout_data.old_log_prob)
                policy_loss_1 = advantages * ratio
                policy_loss_2 = advantages * th.clamp(ratio, 1 - clip_range, 1 + clip_range)
                policy_loss = -th.min(policy_loss_1, policy_loss_2).mean()

                pg_losses.append(policy_loss.detach())
                clip_fractions.append(th.mean((th.abs(ratio - 1) > clip_range).float()))

                if self.clip_range_vf is None:
                    values_pred = values
                else:
                    values_pred = rollout_data.old_values + th.clamp(
                        values - rollout_data.old_values, -clip_range_vf, clip_range_vf
                    )
                value_loss = F.mse_loss(rollout_data.returns, values_pred)
                value_losses.append(value_loss.detach())

                if entropy is None:
                    entropy_loss = -th.mean(-log_prob)
                else:
                    entropy_loss = -th.mean(entropy)
                entropy_losses.append(entropy_loss.detach())

                loss = policy_loss + self.ent_coef * entropy_loss + self.vf_coef * value_loss

                sym_pi, sym_v = self._symmetry_loss(rollout_data.observations)     # sym
                sym_pi_losses.append(sym_pi.detach())                                # sym
                sym_v_losses.append(sym_v.detach())                                  # sym
                if coef > 0:                                                       # sym
                    loss = loss + coef * (sym_pi + self.sym_vf_share * sym_v)      # sym
                if dcoef > 0:                                                      # distill
                    dl, share = self._distill_loss(rollout_data.observations, vn)  # distill
                    distill_losses.append(dl.detach())                               # distill
                    distill_shares.append(share)                                   # distill
                    loss = loss + dcoef * dl                                       # distill
                if pool is not None:                                               # anchor
                    al = self._anchor_loss(pool)                                   # anchor
                    anchor_losses.append(al.detach())                                # anchor
                    loss = loss + self.anchor_coef * al                            # anchor
                if ipool is not None:                                              # imitate
                    il = self._imitate_loss(ipool)                                 # imitate
                    imitate_losses.append(il.detach())                               # imitate
                    loss = loss + self.imitate_coef * il                           # imitate
                if cpool is not None:                                              # caps
                    lt = self._caps_loss(cpool)                                    # caps
                    caps_losses.append(lt.detach())                                  # caps
                    loss = loss + self.caps_t * lt                                 # caps
                if fcoef > 0:                                                      # floor
                    fl, fgap, fshare = self._floor_loss(rollout_data.observations)  # floor
                    floor_losses.append(fl.detach())                                 # floor
                    floor_gaps.append(fgap)                                        # floor
                    floor_shares.append(fshare)                                    # floor
                    loss = loss + fcoef * fl                                       # floor
                mb = getattr(self, "moe_balance", 0.0)                             # moe
                if mb > 0 and w_gate is not None:                                  # moe: KL(mean gate weight || uniform)
                    pw = w_gate.mean(0).clamp_min(1e-8)                            # moe
                    bl = (pw * (pw * pw.numel()).log()).sum()                      # moe
                    balance_losses.append(bl.detach())                               # moe
                    loss = loss + mb * bl                                          # moe

                if cc is not None:                                                 # cost: its critic
                    v_c = cc(rollout_data.observations)                            # cost
                    c_loss = F.mse_loss(v_c, c_ret[idx])                           # cost
                    cost_losses.append(c_loss.detach())                              # cost
                    if coef > 0:                                                   # cost (+ sym)
                        c_loss = c_loss + coef * self.sym_vf_share * th.mean(     # cost
                            (cc(OBS(rollout_data.observations)) - v_c) ** 2)       # cost

                with th.no_grad():
                    log_ratio = log_prob - rollout_data.old_log_prob
                    approx_kl_div = th.mean((th.exp(log_ratio) - 1) - log_ratio)
                    approx_kl_divs.append(approx_kl_div)

                if self.target_kl is not None and float(approx_kl_div) > 1.5 * self.target_kl:
                    continue_training = False
                    if self.verbose >= 1:
                        print(f"Early stopping at step {epoch} due to reaching max kl: {approx_kl_div:.2f}")
                    break

                self.policy.optimizer.zero_grad()
                loss.backward()
                th.nn.utils.clip_grad_norm_(self.policy.parameters(), self.max_grad_norm)
                if gain_layers:                                                    # z gain
                    before = [(w, p, w.data[:, p].clone()) for w, p in gain_layers]
                self.policy.optimizer.step()
                if gain_layers:                                                    # z gain
                    with th.no_grad():
                        for w, p, w0 in before:
                            w[:, p] = w0 + gain * (w[:, p] - w0)
                if coef > 0:                                                       # sym
                    self._project_log_std()                                        # sym
                if cc is not None:                                                 # cost
                    self.cost_opt.zero_grad()                                      # cost
                    c_loss.backward()                                              # cost
                    th.nn.utils.clip_grad_norm_(cc.parameters(), self.max_grad_norm)   # cost
                    self.cost_opt.step()                                           # cost

            self._n_updates += 1
            if not continue_training:
                break

        # the logged terms stayed on the device through the update (an .item() a minibatch held the CPU
        # back until the GPU caught up): one transfer each now, the same values (approx KL as float32
        # arrays, as SB3's .cpu().numpy() gave them, for the same mean)
        def floats(xs):
            return th.stack(xs).cpu().tolist() if xs else []
        approx_kl_divs = list(th.stack(approx_kl_divs).cpu().numpy()) if approx_kl_divs else []
        entropy_losses, pg_losses, value_losses, clip_fractions = map(
            floats, (entropy_losses, pg_losses, value_losses, clip_fractions))
        sym_pi_losses, sym_v_losses, distill_losses, anchor_losses, imitate_losses, caps_losses, \
            floor_losses, balance_losses = map(floats, (sym_pi_losses, sym_v_losses, distill_losses, anchor_losses,
                                                        imitate_losses, caps_losses, floor_losses, balance_losses))
        if cc is not None:
            cost_losses = floats(cost_losses)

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
        if imitate_losses:                                                         # imitate
            self.logger.record("train/imitate", np.mean(imitate_losses))           # imitate
            self.logger.record("train/imitate_share", self._imitate_share)         # imitate
            self.logger.record("train/imitate_gap", self._imitate_gap)             # imitate (in stds)
            self.logger.record("train/imitate_self_share", getattr(self, "_imitate_self_share", 0.0))
            if getattr(self, "_imitate_alt0", None) is not None:                   # imitate: the first of several
                self.logger.record("train/imitate_alt0", self._imitate_alt0)       # targets' share (strike: swing)
            if getattr(self, "_imitate_landed", None) is not None:                 # imitate: shown strokes'
                self.logger.record("train/imitate_landed", self._imitate_landed)   # share that landed
            if getattr(self, "_imitate_gap_label", None) is not None:              # imitate: labels
                self.logger.record("train/imitate_gap_label", self._imitate_gap_label)
                self.logger.record("train/imitate_label_share", self._imitate_label_share)
        if caps_losses:                                                            # caps
            self.logger.record("train/caps_t", np.mean(caps_losses))               # caps (action units^2)
        if floor_losses:                                                           # floor
            self.logger.record("train/floor", np.mean(floor_losses))               # floor
            self.logger.record("train/floor_gap", np.mean(floor_gaps))             # floor (action units)
            self.logger.record("train/floor_share", np.mean(floor_shares))         # floor: means under it
        if cc is not None:                                                         # cost
            self.logger.record("train/cost_value_loss", np.mean(cost_losses) if cost_losses else float("nan"))
            v_old = self._cost_ret - self._cost_adv                                # cost: values at the rollout
            for k, name in enumerate(self.cost_names):                             # cost
                self.logger.record(f"train/cost_ev_{name}", explained_variance(
                    v_old[..., k].flatten(), self._cost_ret[..., k].flatten()))    # cost
                self.logger.record(f"train/cost_lambda_{name}", float(self.cost_lambda[k]))
            self._cost_adv = self._cost_ret = None                                 # cost (used once)
        if hasattr(self.policy, "log_std"):
            self.logger.record("train/std", th.exp(self.policy.log_std).mean().item())

        if balance_losses:                                                         # moe
            self.logger.record("train/moe_balance", np.mean(balance_losses))       # moe
        if w_gate is not None:                                                     # moe: share per expert, entropy
            pw = w_gate.detach().mean(0).cpu().numpy()                             # moe
            for e, v in enumerate(pw):                                             # moe
                self.logger.record(f"moe/share_{e}", float(v))                     # moe
            ent = -(w_gate.detach() * w_gate.detach().clamp_min(1e-8).log()).sum(-1).mean().item()   # moe
            self.logger.record("moe/gate_entropy", ent)                            # moe (log E = uniform)
        self.logger.record("train/n_updates", self._n_updates, exclude="tensorboard")
        self.logger.record("train/clip_range", clip_range)
        if self.clip_range_vf is not None:
            self.logger.record("train/clip_range_vf", clip_range_vf)
