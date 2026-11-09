"""Frozen policy used to drive wrestler B (imports torch lazily, inside workers)."""
from __future__ import annotations

import os
import pickle

import numpy as np


class FrozenPolicy:
    """Loads `<name>.zip` (SB3 PPO) and, if present, `<name>_vecnormalize.pkl`."""

    def __init__(self, path: str):
        import torch
        from stable_baselines3 import PPO
        torch.set_num_threads(1)
        self.path = path
        self.model = PPO.load(path, device="cpu")
        stats = path[:-4] + "_vecnormalize.pkl" if path.endswith(".zip") else path + "_vecnormalize.pkl"
        self.obs_rms, self.clip, self.eps = None, 10.0, 1e-8
        if os.path.exists(stats):
            with open(stats, "rb") as f:
                vn = pickle.load(f)
            self.obs_rms, self.clip, self.eps = vn.obs_rms, vn.clip_obs, vn.epsilon

    def __call__(self, obs: np.ndarray) -> np.ndarray:
        if self.obs_rms is not None:
            obs = np.clip((obs - self.obs_rms.mean) / np.sqrt(self.obs_rms.var + self.eps),
                          -self.clip, self.clip)
        action, _ = self.model.predict(obs.astype(np.float32), deterministic=True)
        return action
