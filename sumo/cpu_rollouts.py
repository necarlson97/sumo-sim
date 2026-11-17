"""Act on the CPU, train on the GPU.

PPO's update is much faster on a GPU, but a rollout step runs the policy on one
small batch (one observation per worker) while every worker waits on it, and for
such a batch the trip to the GPU and back costs more than the arithmetic: on the
i5-12600KF + RTX 2070, harder_perturbed with 12 workers, the policy took 1.9 ms
of a 5.7 ms rollout step on cuda and 1.0 ms of 4.6 ms on the CPU (2090 -> 2610
env-steps/s). So rollouts use a CPU copy of the policy, re-synced from the
trained one before each rollout; the update stays on `device`.
"""
from __future__ import annotations

import copy

import torch


class CpuRollouts:
    """Mixin for an SB3 on-policy algorithm (put it first in the bases)."""

    _cpu_policy = None

    def collect_rollouts(self, *args, **kwargs):
        if self.device.type == "cpu":
            return super().collect_rollouts(*args, **kwargs)
        train_policy, train_device = self.policy, self.device
        if self._cpu_policy is None:
            opt, train_policy.optimizer = train_policy.optimizer, None     # don't copy Adam's state
            try:
                self._cpu_policy = copy.deepcopy(train_policy).to("cpu")
            finally:
                train_policy.optimizer = opt
        else:
            self._cpu_policy.load_state_dict(train_policy.state_dict())
        # a save from a callback mid-rollout writes self.policy (same weights) and its optimizer
        self._cpu_policy.optimizer = train_policy.optimizer
        self.policy, self.device = self._cpu_policy, torch.device("cpu")
        try:
            return super().collect_rollouts(*args, **kwargs)
        finally:
            self.policy, self.device = train_policy, train_device

    def _excluded_save_params(self) -> list[str]:
        return super()._excluded_save_params() + ["_cpu_policy"]


def with_cpu_rollouts(cls):
    return type(f"CpuRollouts{cls.__name__}", (CpuRollouts, cls), {})
