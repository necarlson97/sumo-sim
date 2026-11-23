"""Env factory for vectorised training (kept free of torch imports so worker
processes started with forkserver stay small)."""
from __future__ import annotations

import multiprocessing as mp
from functools import partial

# forkserver keeps workers lean on Linux/macOS; Windows only has spawn.
MP_START = "forkserver" if "forkserver" in mp.get_all_start_methods() else "spawn"


def _make(stage: str, seed: int, stage_kwargs: dict | None, env_kwargs: dict | None):
    from .full_speed import opt_out
    opt_out()                              # (runs in the worker: keep it off the E-cores)
    from .env import SumoEnv
    env = SumoEnv(stage, stage_kwargs=stage_kwargs, **(env_kwargs or {}))
    env.reset(seed=seed)
    from .bench import instrument_env      # (a no-op unless SUMO_BENCH is set)
    return instrument_env(env)


def make_env_fns(stage: str, n: int, seed: int = 0, stage_kwargs: dict | None = None,
                 env_kwargs: dict | None = None):
    """`env_kwargs` go to SumoEnv (e.g. athletes / opponent_athletes)."""
    return [partial(_make, stage, seed + i, stage_kwargs, env_kwargs) for i in range(n)]
