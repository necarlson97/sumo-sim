"""Distil a frozen teacher policy into fresh students (train.py --distil-from; docs/multi_expert.md phase 3).

A mixin over train.py's algorithm (put it first): rollouts are collected exactly as training collects them
(the ladder's environments, rehearsal mix and worker rollouts), but by a driver chosen per rollout: the
teacher with probability beta (falling from 1 to 0 between `beta_steps`), else one of the students in turn
(DAgger: each student's own mistakes get labels too). Every rollout's raw states go into a pool (`pool`
states, a ring); train() then takes `grad_steps` minibatches from the pool and fits every student to the
teacher there:

  actor:  0.5 * mean_dims ((mu_s - mu_t) / max(sigma_t, sigma_floor))^2     (PPO's own measure, the KL)
  critic: (V_s - V_t)^2                                                     (in the shared return scale)

each net reading the raw state through its own normalizer (the students' fresh and windowed one, the
teacher's as saved), so no student inherits the teacher's stale input statistics (docs/capacity.md). The
students' reward normalizer is the teacher's (values share a scale), their log-std the teacher's (set once;
not trained here). Multi-expert students add the gate's balance term (moe_balance).

The primary student is the algorithm's own policy (saved as train.py saves any run). Extra students
(train.py --distil-also) share the pool and the drives; each is its own SB3 model, saved every
`save_every` updates to <run>/students/<name>/latest.zip with the run's normalizer beside it.
"""
from __future__ import annotations

import os

import numpy as np
import torch as th


class DistilMixin:
    def setup_distil(self, teacher, teacher_rms, eps: float, clip: float, beta_steps: tuple, pool: int = 400_000,
                     grad_steps: int = 8, batch: int = 4096, lr: float = 3e-4, sigma_floor: float = 0.02,
                     value_coef: float = 0.5, seed: int = 0, extras: dict | None = None, run_dir: str = "",
                     save_every: int = 25):
        self.d_teacher = teacher                         # an SB3 policy (eval mode, on self.device)
        self.d_teacher.set_training_mode(False)
        for p in self.d_teacher.parameters():
            p.requires_grad_(False)
        self.d_t_mean = th.as_tensor(teacher_rms.mean, dtype=th.float32, device=self.device)
        self.d_t_std = th.as_tensor(np.sqrt(teacher_rms.var + eps), dtype=th.float32, device=self.device)
        self.d_t_norm = (teacher_rms.mean.copy(), teacher_rms.var.copy(), eps, clip)
        self.d_eps, self.d_clip = eps, clip
        self.d_beta = tuple(float(b) for b in beta_steps)
        self.d_pool = None
        self.d_pool_n = self.d_pool_i = 0
        self.d_pool_size = int(pool)
        self.d_grad_steps, self.d_batch, self.d_lr = int(grad_steps), int(batch), float(lr)
        self.d_sigma = th.clamp(self.d_teacher.log_std.detach().exp(), min=sigma_floor)
        self.d_vcoef = float(value_coef)
        self.d_rng = np.random.default_rng(seed)
        self.d_t0 = None
        self.d_extras = dict(extras or {})               # name -> SB3 model
        self.d_run_dir, self.d_save_every = run_dir, int(save_every)
        self.d_turn = 0
        for pol in self._d_students().values():
            with th.no_grad():
                pol.log_std.copy_(self.d_teacher.log_std.detach().to(pol.log_std.device))

    def _d_students(self) -> dict:
        out = {"main": self.policy}
        out.update({n: m.policy for n, m in self.d_extras.items()})
        return out

    def beta(self) -> float:
        a, b = self.d_beta
        t = self.num_timesteps - (self.d_t0 or 0)
        if t <= a:
            return 1.0
        if t >= b:
            return 0.0
        return 1.0 - (t - a) / max(b - a, 1.0)

    # ---- collection: the driver per rollout ----
    def collect_rollouts(self, env, callback, rollout_buffer, n_rollout_steps) -> bool:
        if self.d_t0 is None:
            self.d_t0 = self.num_timesteps
        b = self.beta()
        vn = self.get_vec_normalize_env()
        if self.d_rng.random() < b:
            self._d_driver, driver = "teacher", self.d_teacher
            norm = self.d_t_norm
        else:
            names = list(self._d_students())
            self._d_driver = names[self.d_turn % len(names)]
            self.d_turn += 1
            driver = self._d_students()[self._d_driver]
            norm = (vn.obs_rms.mean.copy(), vn.obs_rms.var.copy(), vn.epsilon, vn.clip_obs)
        # (self.policy stays the main student throughout: callbacks may save the model mid-collection)
        self._driver_policy = None if driver is self.policy else driver
        self._norm_override = norm
        try:
            ok = super().collect_rollouts(env, callback, rollout_buffer, n_rollout_steps)
        finally:
            self._driver_policy = None
            self._norm_override = None
        mean, var, eps, _ = norm
        obs_n = rollout_buffer.observations.reshape(-1, rollout_buffer.observations.shape[-1])
        raw = obs_n * np.sqrt(var + eps).astype(np.float32) + mean.astype(np.float32)
        self._d_add(raw.astype(np.float32))
        self._d_beta_now = b
        return ok

    def _d_add(self, raw: np.ndarray):
        if self.d_pool is None:
            self.d_pool = np.empty((self.d_pool_size, raw.shape[1]), np.float32)
        n = len(raw)
        i = self.d_pool_i
        if i + n <= self.d_pool_size:
            self.d_pool[i:i + n] = raw
        else:
            k = self.d_pool_size - i
            self.d_pool[i:] = raw[:k]
            self.d_pool[:n - k] = raw[k:]
        self.d_pool_i = (i + n) % self.d_pool_size
        self.d_pool_n = min(self.d_pool_n + n, self.d_pool_size)

    # ---- the update: fit every student to the teacher on the pool ----
    def train(self) -> None:
        from .mirror import symmetrize_rms
        from .policy_net import actor_mean, value
        vn = self.get_vec_normalize_env()
        symmetrize_rms(vn.obs_rms)
        s_mean = th.as_tensor(vn.obs_rms.mean, dtype=th.float32, device=self.device)
        s_std = th.as_tensor(np.sqrt(vn.obs_rms.var + vn.epsilon), dtype=th.float32, device=self.device)
        sig = self.d_sigma.to(self.device)
        mb = float(getattr(self, "moe_balance", 0.0))
        studs = self._d_students()
        for pol in studs.values():
            pol.set_training_mode(True)
            for g in pol.optimizer.param_groups:
                g["lr"] = self.d_lr
        logs = {n: {"kl": [], "v": [], "mse": [], "bal": [], "w": None} for n in studs}
        for _ in range(self.d_grad_steps):
            idx = self.d_rng.integers(0, self.d_pool_n, size=min(self.d_batch, self.d_pool_n))
            raw = th.as_tensor(self.d_pool[idx], device=self.device)
            x_s = th.clamp((raw - s_mean) / s_std, -self.d_clip, self.d_clip)
            x_t = th.clamp((raw - self.d_t_mean) / self.d_t_std, -self.d_clip, self.d_clip)
            with th.no_grad():
                mu_t = actor_mean(self.d_teacher, x_t)
                v_t = value(self.d_teacher, x_t)
            for name, pol in studs.items():
                mu_s = actor_mean(pol, x_s)
                w = getattr(pol.mlp_extractor, "last_weights", None)
                v_s = value(pol, x_s)
                kl = 0.5 * (((mu_s - mu_t) / sig) ** 2).mean()
                vl = ((v_s - v_t) ** 2).mean()
                loss = kl + self.d_vcoef * vl
                L = logs[name]
                if mb > 0 and w is not None and w.shape[1] > 1:
                    pw = w.mean(0).clamp_min(1e-8)
                    bl = (pw * (pw * pw.numel()).log()).sum()
                    loss = loss + mb * bl
                    L["bal"].append(bl.item())
                pol.optimizer.zero_grad()
                loss.backward()
                th.nn.utils.clip_grad_norm_(pol.parameters(), self.max_grad_norm)
                pol.log_std.grad = None                 # (held at the teacher's)
                pol.optimizer.step()
                L["kl"].append(kl.item())
                L["v"].append(vl.item())
                L["mse"].append(((mu_s - mu_t) ** 2).mean().item())
                L["w"] = None if w is None else w.detach()
        self._n_updates += 1
        for name, L in logs.items():
            pre = "distil" if name == "main" else f"distil_{name}"
            self.logger.record(f"{pre}/kl", float(np.mean(L["kl"])))
            self.logger.record(f"{pre}/value_mse", float(np.mean(L["v"])))
            self.logger.record(f"{pre}/action_mse", float(np.mean(L["mse"])))
            if L["bal"]:
                self.logger.record(f"{pre}/moe_balance", float(np.mean(L["bal"])))
            w = L["w"]
            if w is not None and w.shape[1] > 1:
                ent = -(w * w.clamp_min(1e-8).log()).sum(-1).mean().item()
                self.logger.record(f"{pre}/gate_entropy", ent)
                self.logger.record(f"{pre}/top_share", float(w.mean(0).max().item()))
        self.logger.record("distil/beta", float(getattr(self, "_d_beta_now", 1.0)))
        self.logger.record("distil/pool", int(self.d_pool_n))
        self.logger.record("distil/driver", -1 if self._d_driver == "teacher" else list(studs).index(self._d_driver))
        self.logger.record("train/n_updates", self._n_updates, exclude="tensorboard")
        if self.d_extras and self.d_run_dir and self._n_updates % self.d_save_every == 0:
            self.save_students()

    def save_students(self):
        vn = self.get_vec_normalize_env()
        for name, m in self.d_extras.items():
            d = os.path.join(self.d_run_dir, "students", name)
            os.makedirs(d, exist_ok=True)
            for mod in m.policy.modules():
                if getattr(mod, "last_weights", None) is not None:
                    mod.last_weights = None
            m.num_timesteps = self.num_timesteps
            from sumo.moe_policy import keep_cols
            keep_cols(m)
            m.save(os.path.join(d, "latest.zip"))
            vn.save(os.path.join(d, "latest_vecnormalize.pkl"))

    def _excluded_save_params(self) -> list[str]:
        return super()._excluded_save_params() + [k for k in self.__dict__
                                                  if k.startswith(("d_", "_d_", "_norm_override", "_driver_policy"))]


def with_distil(cls):
    return type(f"Distil{cls.__name__}", (DistilMixin, cls), {})


def parse_students(spec: str) -> dict:
    """--distil-also "NAME:E:HIDDEN:INPUTS;...", HIDDEN as 256-256 -> {name: moe config}."""
    out = {}
    for part in [p for p in spec.split(";") if p.strip()]:
        name, e, hidden, inputs = part.strip().split(":")
        out[name] = dict(experts=int(e), hidden=[int(h) for h in hidden.split("-")], expert_inputs=inputs)
    return out
