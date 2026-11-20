"""A KL-adaptive learning rate for PPO (train.py --kl-lr).

After each update the learning rate moves to keep the update's size, its mean
approximate KL divergence between the old and new policy, near a target: above twice
the target, lr / 1.5; under half of it, lr x 1.5; kept within [LR_MIN, LR_MAX]. This is
rsl_rl's "adaptive" schedule (ETH's legged_gym and the locomotion work built on it),
there per minibatch, here per update.

Why: at a fixed 3e-4, harder_perturbed's updates ran at KL ~0.02 with ~23% of samples
clipped (2026-11-17) while its full-difficulty gate score held flat for 45M steps:
updates that coarse keep a policy at good-enough without letting it make the small
corrections that holding off a shove needs.

The rate carries over between chunks in runs/<run>/lr.json ({"lr", "target",
"history": [[step, lr], ...]}).
"""
from __future__ import annotations

import json
import os

from . import run_dirs

LR_MIN = 1e-5
LR_MAX = 1e-3
FACTOR = 1.5
HISTORY_EVERY = 100_000      # steps between history points (and file writes)


class _ConstLR:
    """A schedule returning the current rate (a picklable object, not a closure over the model)."""

    def __init__(self, v: float):
        self.v = v

    def __call__(self, _progress: float) -> float:
        return self.v


class AdaptiveLR:
    """Mixin for an SB3 PPO class: call setup_adaptive_lr before learn()."""

    kl_target: float | None = None

    def setup_adaptive_lr(self, target: float, lr0: float, path: str):
        self.kl_target = target
        self._lr_path = path
        st = {}
        if os.path.exists(path):
            with open(path) as f:
                st = json.load(f)
        self._lr_hist = st.get("history", [])
        self._set_lr(float(st.get("lr", lr0)))
        self._lr_last_write = -HISTORY_EVERY
        return self.lr_schedule.v

    def _set_lr(self, v: float):
        v = min(LR_MAX, max(LR_MIN, v))
        self.learning_rate = v
        self.lr_schedule = _ConstLR(v)

    def train(self) -> None:
        super().train()
        if self.kl_target is None:
            return
        kl = self.logger.name_to_value.get("train/approx_kl")
        if kl is None:
            return
        lr = self.lr_schedule.v
        if kl > 2.0 * self.kl_target:
            lr /= FACTOR
        elif kl < 0.5 * self.kl_target:
            lr *= FACTOR
        self._set_lr(lr)
        if self.num_timesteps - self._lr_last_write >= HISTORY_EVERY:
            self._lr_last_write = self.num_timesteps
            self.save_lr_state()

    def save_lr_state(self):
        if self.kl_target is None:
            return
        lr = round(self.lr_schedule.v, 8)
        if not self._lr_hist or abs(self._lr_hist[-1][1] - lr) > 1e-9 or \
                self.num_timesteps - self._lr_hist[-1][0] >= 1_000_000:
            self._lr_hist.append([int(self.num_timesteps), lr])
        tmp = self._lr_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"lr": lr, "target": self.kl_target, "history": self._lr_hist}, f)
        run_dirs.replace(tmp, self._lr_path)

    def _excluded_save_params(self):
        # rebuilt from learning_rate (the current rate) on load
        return super()._excluded_save_params() + ["lr_schedule"]


def with_adaptive_lr(cls):
    return type(f"AdaptiveLR{cls.__name__}", (AdaptiveLR, cls), {})
