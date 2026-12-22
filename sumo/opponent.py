"""Frozen policy used to drive wrestler B (imports torch lazily, inside workers)."""
from __future__ import annotations

import os
import pickle

import numpy as np

from .env import OBS_LAYOUT, OPP_PRESENT, OPPONENT_COLUMNS, layout_map, layout_of
from .wrestler import N_ACTIONS
from .mathutil import clip


class FrozenPolicy:
    """Loads `<name>.zip` (SB3 PPO) and, if present, `<name>_vecnormalize.pkl`."""

    def __init__(self, path: str):
        import torch
        from stable_baselines3 import PPO
        torch.set_num_threads(1)
        self.path = path
        self.model = PPO.load(path, device="cpu")
        n_in = self.model.observation_space.shape[0]
        stats = path[:-4] + "_vecnormalize.pkl" if path.endswith(".zip") else path + "_vecnormalize.pkl"
        self.obs_rms, self.clip, self.eps = None, 10.0, 1e-8
        self.ret_scale = 1.0     # training divides rewards by this (VecNormalize norm_reward)
        tag = None
        if os.path.exists(stats):
            with open(stats, "rb") as f:
                vn = pickle.load(f)
            self.obs_rms, self.clip, self.eps = vn.obs_rms, vn.clip_obs, vn.epsilon
            if getattr(vn, "norm_reward", False):
                self.ret_scale = float(np.sqrt(vn.ret_rms.var + vn.epsilon))
            tag = vn.__dict__.get("obs_layout")
        # saved with another observation layout (env.OBS_LAYOUTS): each of its inputs
        # is taken from today's observation where today's has it (`columns`), and is 0
        # where it doesn't (a retired block, always 0 to it while it trained). A
        # shorter action is padded with zeros by Wrestler.set_action, so an old policy
        # never uses the walk command; a longer one (the march and sprint, before
        # 2026-11-24) loses its last dims (env._pad_action).
        self.layout = layout_of(n_in, tag)
        self.columns = None if self.layout == OBS_LAYOUT else layout_map(self.layout)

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

        # Inputs that never varied while it trained (normalizer variance ~0 at mean ~0): a block
        # that came on since (reach, opp_segs, self_segs on 2026-12-10) was zeros to it, and its
        # first-layer weights there are still the random start. Today's values would reach them
        # divided by ~1e-4 and clipped to +-clip (xF's actions moved ~5 noise stds), so it is fed
        # the zeros it knew, as train.py's frozen_teacher silences them. No record of what was on
        # when is needed: the policy's own normalizer says what it saw.
        self.flat = None
        if self.obs_rms is not None:
            flat = (np.asarray(self.obs_rms.var) < 1e-6) & (np.abs(np.asarray(self.obs_rms.mean)) < 1e-6)
            self.flat = np.flatnonzero(flat) if flat.any() else None

    def _norm(self, obs: np.ndarray) -> np.ndarray:
        if self.blind:
            obs = obs.copy()
            obs[..., OPPONENT_COLUMNS] = 0.0
        if self.columns is not None:
            have = self.columns >= 0
            old = np.zeros(obs.shape[:-1] + (len(self.columns),), dtype=obs.dtype)
            old[..., have] = obs[..., self.columns[have]]
            obs = old
        if self.obs_rms is not None:
            obs = clip((obs - self.obs_rms.mean) / np.sqrt(self.obs_rms.var + self.eps),
                          -self.clip, self.clip)
            if self.flat is not None:
                obs[..., self.flat] = 0.0
        return obs.astype(np.float32)

    def _fast_actor(self):
        """The deterministic actor as bare torch ops (Flatten, then the policy MLP's
        Linear / activation layers, then action_net; clipped to the action box), or
        None if the policy isn't that plain shape. The same kernels in the same order
        as SB3's predict(deterministic=True), so the same bits, at ~1/3 the cost: predict's
        per-call overhead (training-mode toggles, a distribution object, checks) was most
        of an opponent's step in rehearsal workers (docs/perf_plan.md)."""
        import torch
        from stable_baselines3.common.distributions import DiagGaussianDistribution
        from stable_baselines3.common.torch_layers import FlattenExtractor
        p = self.model.policy
        space = self.model.action_space
        if (p.squash_output or not isinstance(p.action_dist, DiagGaussianDistribution)
                or not isinstance(p.pi_features_extractor, FlattenExtractor)
                or not hasattr(space, "low") or len(self.model.observation_space.shape) != 1):
            return None
        if hasattr(p, "fast_mean"):            # the multi-expert actor (sumo/moe_policy.py)
            return ("fn", p.fast_mean), space.low, space.high
        layers = []
        for layer in p.mlp_extractor.policy_net:
            if isinstance(layer, torch.nn.Linear):
                layers.append(("lin", layer.weight.detach(), layer.bias.detach()))
            elif isinstance(layer, (torch.nn.ELU, torch.nn.Tanh, torch.nn.ReLU)):
                layers.append(("act", layer, None))
            else:
                return None
        layers.append(("lin", p.action_net.weight.detach(), p.action_net.bias.detach()))
        return layers, space.low, space.high

    def __call__(self, obs: np.ndarray) -> np.ndarray:
        fast = self.__dict__.get("_fast", False)
        if fast is False:
            fast = self._fast = self._fast_actor()
        obs = self._norm(obs)
        if fast is None or obs.ndim != 1:
            action, _ = self.model.predict(obs, deterministic=True)
            return action[..., :N_ACTIONS]
        import torch
        import torch.nn.functional as F
        layers, low, high = fast
        with torch.no_grad():
            x = torch.from_numpy(obs)[None]
            if layers[0] == "fn":
                x = layers[1](x)
            else:
                for kind, a, b in layers:
                    x = F.linear(x, a, b) if kind == "lin" else a(x)
        return clip(x.numpy()[0], low, high)[:N_ACTIONS]

    def gate(self):
        """The multi-expert gate's weights (E,) on the last call (sumo/moe_policy.py), None for a
        plain MLP or a batched call."""
        w = getattr(self.model.policy.mlp_extractor, "last_weights", None)
        if w is None or w.shape[0] != 1:
            return None
        return w[0].detach().cpu().numpy().copy()

    def value(self, obs: np.ndarray) -> float:
        """The critic's estimate V(obs) of the discounted return from here, in raw
        reward units (comparable with the stage's rewards)."""
        import torch
        with torch.no_grad():
            t = torch.as_tensor(self._norm(obs)[None])
            return float(self.model.policy.predict_values(t)[0, 0]) * self.ret_scale
