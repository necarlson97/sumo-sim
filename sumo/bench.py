"""Training-speed instrumentation, on only when SUMO_BENCH names an output file
(scripts/bench_train.py sets it; workers inherit it).

- worker side (`instrument_env`, from training._make): each env counts the wall time
  of its own step() and reset() calls, read back with env_method("bench_take").
- trainer side (`BenchVecEnv` around the worker VecEnv, `BenchCallback`): per
  iteration the rollout time, the time spent waiting on workers (step_wait), the
  update time and each env's busy time. After `SUMO_BENCH_WARMUP` iterations it
  measures `SUMO_BENCH_ITERS` more, writes them to the SUMO_BENCH file as JSON and
  stops training.
"""
from __future__ import annotations

import json
import os
import time

OUT = os.environ.get("SUMO_BENCH")


def instrument_env(env):
    """Time env.step / env.reset on this instance (the worker process)."""
    if not OUT:
        return env
    step, reset = env.step, env.reset
    acc = {"busy": 0.0, "steps": 0, "resets": 0, "reset_s": 0.0}
    per = []        # each step's wall time (s), reset included when the step ended an episode

    def timed_step(a):
        t = time.perf_counter()
        try:
            return step(a)
        finally:
            dt = time.perf_counter() - t
            acc["busy"] += dt
            acc["steps"] += 1
            per.append(dt)

    def timed_reset(**kw):
        t = time.perf_counter()
        try:
            return reset(**kw)
        finally:
            dt = time.perf_counter() - t
            acc["busy"] += dt
            acc["reset_s"] += dt
            acc["resets"] += 1
            if per:
                per[-1] += dt
    def bench_take():
        out = dict(acc, cpu=time.process_time(), per=list(per))
        per.clear()
        acc.update(busy=0.0, steps=0, resets=0, reset_s=0.0)
        return out

    env.step, env.reset, env.bench_take = timed_step, timed_reset, bench_take
    return env


def wrap_venv(venv):
    if not OUT:
        return venv
    from stable_baselines3.common.vec_env import VecEnvWrapper

    class BenchVecEnv(VecEnvWrapper):
        """Counts the trainer's time blocked in step_wait (waiting on workers)."""

        def __init__(self, v):
            super().__init__(v)
            self.wait = 0.0
            self.calls = 0

        def reset(self):
            return self.venv.reset()

        def step_wait(self):
            t = time.perf_counter()
            r = self.venv.step_wait()
            self.wait += time.perf_counter() - t
            self.calls += 1
            return r

    return BenchVecEnv(venv)


def callback(raw_venv):
    """A BenchCallback reading `raw_venv` (the BenchVecEnv), or None when off."""
    if not OUT:
        return None
    from stable_baselines3.common.callbacks import BaseCallback

    class BenchCallback(BaseCallback):
        def __init__(self):
            super().__init__()
            self.warmup = int(os.environ.get("SUMO_BENCH_WARMUP", "1"))
            self.iters = int(os.environ.get("SUMO_BENCH_ITERS", "8"))
            self.k = 0
            self.rows = []
            self.t_roll0 = self.t_roll1 = None
            self.cpu0 = None
            self.stop = False
            self.per = []

        def _on_rollout_start(self):
            now = time.perf_counter()
            if self.t_roll1 is not None and self.rows:
                self.rows[-1]["update_s"] = now - self.t_roll1
                if len(self.rows) >= self.iters:
                    self._finish()
            raw_venv.wait, raw_venv.calls = 0.0, 0
            raw_venv.env_method("bench_take")       # zero the workers' counters
            self.t_roll0 = now
            self.cpu0 = time.process_time()

        def _on_step(self) -> bool:
            return not self.stop

        def _on_rollout_end(self):
            now = time.perf_counter()
            self.t_roll1 = now
            self.k += 1
            if self.k <= self.warmup:
                return
            w = raw_venv.env_method("bench_take")
            roll = now - self.t_roll0
            self.rows.append({
                "rollout_s": roll, "wait_s": raw_venv.wait, "vec_steps": raw_venv.calls,
                "main_cpu_s": time.process_time() - self.cpu0,
                "env_busy_s": [x["busy"] for x in w], "env_steps": [x["steps"] for x in w],
                "env_resets": [x["resets"] for x in w], "env_reset_s": [x["reset_s"] for x in w],
            })
            import numpy as np
            k = min(len(x["per"]) for x in w)
            P = np.array([x["per"][:k] for x in w])           # (envs, vec steps)
            self.per.append(P)
            rt = getattr(self.model, "_rollout_times", None)
            if rt is not None:
                self.rows[-1]["parts"] = dict(rt, worker_play=list(self.model._worker_play))

        def _finish(self):
            n_env = len(self.rows[0]["env_busy_s"])
            steps = sum(sum(r["env_steps"]) for r in self.rows)
            wall = sum(r["rollout_s"] + r["update_s"] for r in self.rows)
            roll = sum(r["rollout_s"] for r in self.rows)
            busy = [sum(r["env_busy_s"][i] for r in self.rows) for i in range(n_env)]
            summary = {
                "env_steps_per_s": steps / wall,
                "rollout_steps_per_s": steps / roll,
                "rollout_share": roll / wall,
                "update_s_mean": sum(r["update_s"] for r in self.rows) / len(self.rows),
                "rollout_s_mean": roll / len(self.rows),
                "main_wait_share_of_rollout": sum(r["wait_s"] for r in self.rows) / roll,
                "main_cpu_per_rollout_s": sum(r["main_cpu_s"] for r in self.rows) / roll,
                "env_busy_share": [b / roll for b in busy],
                "reset_share_of_busy": sum(sum(r["env_reset_s"]) for r in self.rows) / max(1e-9, sum(busy)),
                "n_envs": n_env, "iters": len(self.rows),
            }
            import numpy as np
            P = np.concatenate(self.per, axis=1) * 1e3
            mx = P.max(axis=0)
            summary.update({
                "step_ms_mean": float(P.mean()), "step_ms_p50": float(np.median(P)),
                "step_ms_p99": float(np.percentile(P, 99)), "vec_max_ms_mean": float(mx.mean()),
                "vec_max_ms_p50": float(np.median(mx)),
                "slowest_env_share": np.bincount(P.argmax(axis=0), minlength=n_env).tolist(),
                "vec_max_if_no_resets_ms": float(np.minimum(P, np.percentile(P, 99.5)).max(axis=0).mean()),
            })
            np.save(OUT[:-5] + "_per.npy", P)
            with open(OUT, "w") as f:
                json.dump({"summary": summary, "rows": self.rows}, f, indent=1)
            print(f"bench: {summary['env_steps_per_s']:.0f} env-steps/s -> {OUT}", flush=True)
            self.stop = True

    return BenchCallback()
