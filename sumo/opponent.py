"""Frozen policy used to drive wrestler B (imports torch lazily, inside workers)."""
from __future__ import annotations

import os
import pickle

import numpy as np

from .env import OBS_DIM, OPP_PRESENT, OPPONENT_COLUMNS, obs_columns


class FrozenPolicy:
    """Loads `<name>.zip` (SB3 PPO) and, if present, `<name>_vecnormalize.pkl`."""

    def __init__(self, path: str):
        import torch
        from stable_baselines3 import PPO
        torch.set_num_threads(1)
        self.path = path
        self.model = PPO.load(path, device="cpu")
        # saved with an older observation layout (before the gait clock, or the walk
        # command): feed it just the inputs it knows. Its shorter action is padded
        # with zeros by Wrestler.set_action, so it never uses the walk command.
        n_in = self.model.observation_space.shape[0]
        self.columns = None if n_in == OBS_DIM else obs_columns(n_in)
        stats = path[:-4] + "_vecnormalize.pkl" if path.endswith(".zip") else path + "_vecnormalize.pkl"
        self.obs_rms, self.clip, self.eps = None, 10.0, 1e-8
        self.ret_scale = 1.0     # training divides rewards by this (VecNormalize norm_reward)
        if os.path.exists(stats):
            with open(stats, "rb") as f:
                vn = pickle.load(f)
            self.obs_rms, self.clip, self.eps = vn.obs_rms, vn.clip_obs, vn.epsilon
            if getattr(vn, "norm_reward", False):
                self.ret_scale = float(np.sqrt(vn.ret_rms.var + vn.epsilon))

        # Trained without an opponent (env.OPPONENT_COLUMNS were constant zeros to it):
        # its normalizer squashed their variance to ~0, so a real opponent there
        # would come in clipped at +-clip, onto first-layer weights that never
        # trained. It is fed the zeros it knows (a stand_perturbed policy as
        # static_opponent's wrestler B stands as it learned to, blind to A).
        self.blind = False
        if self.obs_rms is not None:
            own = np.arange(n_in) if self.columns is None else self.columns
            at = np.flatnonzero(own == OPP_PRESENT)
            self.blind = bool(len(at)) and float(self.obs_rms.mean[at[0]]) == 0.0

    def _norm(self, obs: np.ndarray) -> np.ndarray:
        if self.blind:
            obs = obs.copy()
            obs[..., OPPONENT_COLUMNS] = 0.0
        if self.columns is not None:
            obs = obs[..., self.columns]
        if self.obs_rms is not None:
            obs = np.clip((obs - self.obs_rms.mean) / np.sqrt(self.obs_rms.var + self.eps),
                          -self.clip, self.clip)
        return obs.astype(np.float32)

    def __call__(self, obs: np.ndarray) -> np.ndarray:
        action, _ = self.model.predict(self._norm(obs), deterministic=True)
        return action

    def value(self, obs: np.ndarray) -> float:
        """The critic's estimate V(obs) of the discounted return from here, in raw
        reward units (comparable with the stage's rewards)."""
        import torch
        with torch.no_grad():
            t = torch.as_tensor(self._norm(obs)[None])
            return float(self.model.policy.predict_values(t)[0, 0]) * self.ret_scale
