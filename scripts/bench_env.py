"""Benchmark and regression-check the training env (SumoEnv) on its own, without PPO.

Two steps. `record` plays a policy (with exploration-like noise) through one rung's
env, as a training worker of that rung builds it, and saves every action, reward,
observation and episode end:

  python scripts/bench_env.py record --stage drills_advanced --wrestler median \
      --policy runs/_live/median_drills_advanced/latest.zip --steps 3000 [--type pull]

`time` replays those actions open-loop (same seed, so the same episodes) with no
torch in the loop, reports env steps/s, and checks every observation and reward
against the recording, so a speed-up that changes behaviour shows up at once:

  python scripts/bench_env.py time runs/bench/crouch_walk.npz            # timing + check
  python scripts/bench_env.py time runs/bench/crouch_walk.npz --profile  # + cProfile table

Timing runs alongside training are noisy (the workers share the CPU): use --repeat
and read the best run, and compare against a baseline measured in the same
conditions. The cProfile *shares* are much steadier than its absolute times.
For a live training worker, sample it instead (no pause, ~1% overhead):

  py-spy record --pid <worker pid> --duration 30 --format speedscope -o worker.json
"""
from __future__ import annotations

import argparse
import cProfile
import json
import os
import pstats
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sumo import run_dirs
from sumo.env import SumoEnv


def make_env(cfg: dict) -> SumoEnv:
    """The env as train.py builds a main (non-rehearsal) worker of the rung (rung_env.worker_env:
    the rung's opponent, body randomization, dials at its difficulty and per type, progress),
    held to one episode type if the recording asked for one."""
    import ladder
    from rung_env import worker_env
    model = cfg.get("model")
    run_dir = ladder.run_dir
    if model:                       # the rung's state as frozen beside the policy (frozen_copy)
        ladder.run_dir = lambda st: os.path.dirname(model) if st == cfg["stage"] else run_dir(st)
    try:
        env = worker_env(cfg["stage"], cfg.get("wrestler"), model)
    finally:
        ladder.run_dir = run_dir
    env.stage.force_type = cfg.get("type")
    return env


FROZEN = ("rung_start.txt", "difficulty.json", "body_dr.json", "push.json")   # the rung's state worker_env reads


def frozen_copy(policy: str, stage: str) -> str:
    """The policy zip copied (with its normalizer and its run's state files, FROZEN) to
    runs/bench/policy_<stage>/, so a live run moving on can't change what the recording and its
    replays see (make_env reads the rung's state from there)."""
    import shutil
    dst = os.path.join(run_dirs.RUNS, "bench", f"policy_{stage}")
    shutil.rmtree(dst, ignore_errors=True)
    os.makedirs(dst)
    base, src_dir = policy[:-4], os.path.dirname(policy)
    pairs = [(policy, "policy.zip"), (base + "_vecnormalize.pkl", "policy_vecnormalize.pkl")]
    for src, name in pairs + [(os.path.join(src_dir, f), f) for f in FROZEN]:
        if os.path.exists(src):
            shutil.copyfile(src, os.path.join(dst, name))
    return os.path.join(dst, "policy.zip")


def cmd_record(args):
    model = frozen_copy(os.path.abspath(args.policy), args.stage) if args.policy else None
    cfg = {"stage": args.stage, "wrestler": args.wrestler, "model": model, "type": args.type,
           "seed": args.seed}
    env = make_env(cfg)
    policy = None
    if model:
        from sumo.opponent import FrozenPolicy
        policy = FrozenPolicy(model)
    rng = np.random.default_rng(args.seed + 1)
    obs, _ = env.reset(seed=args.seed)
    acts, rews, obss, ends = [], [], [obs], []
    for _ in range(args.steps):
        a = env.drive(0, policy, obs) if policy is not None else np.zeros(env.action_space.shape)
        a = np.asarray(a, float) + args.noise * rng.standard_normal(env.action_space.shape)
        obs, r, term, trunc, _ = env.step(a)
        acts.append(a)
        rews.append(r)
        ends.append(term or trunc)
        if term or trunc:
            obs, _ = env.reset()
        obss.append(obs)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    np.savez_compressed(args.out, cfg=json.dumps(cfg), actions=np.array(acts), rewards=np.array(rews),
                        obs=np.array(obss), ends=np.array(ends))
    print(f"recorded {args.steps} steps ({int(np.sum(ends))} episode ends) of {args.stage} -> {args.out}")


def replay(env: SumoEnv, rec, check: bool) -> tuple[float, float, float]:
    """Play the recorded actions; returns (seconds, worst obs error, worst reward error)."""
    cfg = json.loads(str(rec["cfg"]))
    acts, rews, obss, ends = rec["actions"], rec["rewards"], rec["obs"], rec["ends"]
    t0 = time.perf_counter()
    obs, _ = env.reset(seed=cfg["seed"])
    worst_o = float(np.max(np.abs(obs - obss[0]))) if check else 0.0
    worst_r = 0.0
    for k, a in enumerate(acts):
        obs, r, term, trunc, _ = env.step(a)
        if (term or trunc) != bool(ends[k]):
            raise SystemExit(f"step {k}: episode end differs from the recording")
        if term or trunc:
            obs, _ = env.reset()
        if check:
            worst_o = max(worst_o, float(np.max(np.abs(obs - obss[k + 1]))))
            worst_r = max(worst_r, abs(r - float(rews[k])))
    return time.perf_counter() - t0, worst_o, worst_r


def cmd_time(args):
    rec = np.load(args.recording)
    cfg = json.loads(str(rec["cfg"]))
    n = len(rec["actions"])
    env = make_env(cfg)
    times = []
    for i in range(args.repeat):
        dt, eo, er = replay(env, rec, check=(i == 0))
        times.append(dt)
        if i == 0:
            print(f"check: worst obs error {eo:.3g}, worst reward error {er:.3g}"
                  + ("" if eo <= args.tol and er <= args.tol else "   <-- DIFFERS from the recording"))
        print(f"run {i + 1}: {n / dt:7.1f} steps/s  ({1e3 * dt / n:.3f} ms/step)")
    print(f"best: {n / min(times):7.1f} steps/s")
    if args.profile:
        pr = cProfile.Profile()
        pr.enable()
        replay(env, rec, check=False)
        pr.disable()
        st = pstats.Stats(pr).strip_dirs()
        st.sort_stats("tottime").print_stats(args.top)
        st.sort_stats("cumulative").print_stats(args.top)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record")
    r.add_argument("--stage", required=True)
    r.add_argument("--wrestler", default=None)
    r.add_argument("--policy", default=None, help="zip to drive the wrestler (default: zero actions); "
                   "its run's rung_start.txt gives the progress")
    r.add_argument("--type", default=None, help="hold every episode to this type")
    r.add_argument("--noise", type=float, default=0.3, help="Gaussian noise on each action (exploration)")
    r.add_argument("--steps", type=int, default=3000)
    r.add_argument("--seed", type=int, default=0)
    r.add_argument("--out", default=None)
    t = sub.add_parser("time")
    t.add_argument("recording")
    t.add_argument("--repeat", type=int, default=3)
    t.add_argument("--profile", action="store_true")
    t.add_argument("--top", type=int, default=35)
    t.add_argument("--tol", type=float, default=1e-9, help="largest obs / reward difference that passes")
    args = ap.parse_args()
    if args.cmd == "record":
        args.out = args.out or os.path.join("runs", "bench", f"{args.stage}{'_' + args.type if args.type else ''}.npz")
        cmd_record(args)
    else:
        cmd_time(args)


if __name__ == "__main__":
    main()
