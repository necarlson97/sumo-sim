"""Env factory for vectorised training (kept free of torch imports so worker
processes started with forkserver stay small)."""
from __future__ import annotations

from functools import partial


def _make(stage: str, seed: int, stage_kwargs: dict | None, env_kwargs: dict | None):
    from .env import SumoEnv
    env = SumoEnv(stage, stage_kwargs=stage_kwargs, **(env_kwargs or {}))
    env.reset(seed=seed)
    return env


def make_env_fns(stage: str, n: int, seed: int = 0, stage_kwargs: dict | None = None,
                 env_kwargs: dict | None = None):
    """`env_kwargs` go to SumoEnv (e.g. athletes / opponent_athletes)."""
    return [partial(_make, stage, seed + i, stage_kwargs, env_kwargs) for i in range(n)]
