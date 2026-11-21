"""Benchmark training speed: the real train.py, with a rung's exact ladder arguments, for
a few PPO iterations, timed (sumo/bench.py).

The rung's run directory (its policy, dials, teachers, anchor) is copied to a scratch
run, runs/bench/<stage>/ (wiped first), so the run itself is never touched. The
arguments are the last `train <stage>:` line of runs/ladder.log, with --init and
--rehearse-dials pointed at the copies. Run it with nothing else training: the
numbers are only comparable between runs made in the same conditions.

  python scripts/bench_train.py --stage recover --src runs/_live/median_recover_v2 --label baseline
  python scripts/bench_train.py ... --label threads1 --extra="--torch-threads 1"
  python scripts/bench_train.py ... --label old_loop --extra=--lockstep

(--extra takes its value after "=", since it starts with dashes.)

Prints env-steps/s, how the trainer's rollout time splits (waiting on workers vs its
own work), each env's busy share, and the update time; appends the summary to
runs/bench/results.jsonl.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PY = sys.executable


def ladder_args(stage: str) -> list[str]:
    line = None
    with open(os.path.join(ROOT, "runs", "ladder.log"), encoding="utf8") as f:
        for ln in f:
            m = re.search(rf"  train {re.escape(stage)}: (.*)$", ln)
            if m:
                line = m.group(1)
    if line is None:
        raise SystemExit(f"no 'train {stage}:' line in runs/ladder.log")
    return shlex.split(line, posix=False)


def set_arg(args: list[str], name: str, value: str | None):
    if name in args:
        i = args.index(name)
        if value is None:
            del args[i:i + 2]
        else:
            args[i + 1] = value
    elif value is not None:
        args += [name, value]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stage", required=True)
    ap.add_argument("--src", required=True, help="the run directory to copy (policy, dials, teachers)")
    ap.add_argument("--label", default="run")
    ap.add_argument("--iters", type=int, default=8, help="measured PPO iterations")
    ap.add_argument("--warmup", type=int, default=1)
    ap.add_argument("--extra", default="", help="more train.py arguments (override the ladder's)")
    ap.add_argument("--env", default="", help="KEY=VALUE;... environment variables for train.py")
    args = ap.parse_args()

    name = f"bench/{args.stage}"
    dst = os.path.join(ROOT, "runs", "bench", args.stage)
    shutil.rmtree(dst, ignore_errors=True)
    src = os.path.abspath(args.src)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("checkpoints", "tb", "pool"))

    targs = ladder_args(args.stage)
    set_arg(targs, "--run-name", name)
    set_arg(targs, "--init", os.path.join(dst, "latest.zip"))
    if "--rehearse-dials" in targs:
        set_arg(targs, "--rehearse-dials", os.path.join(dst, os.path.basename(targs[targs.index("--rehearse-dials") + 1])))
    extra = shlex.split(args.extra, posix=False)
    i = 0
    while i < len(extra):          # --flag value pairs override; bare flags are added
        if i + 1 < len(extra) and not extra[i + 1].startswith("--"):
            set_arg(targs, extra[i], extra[i + 1])
            i += 2
        else:
            if extra[i] not in targs:
                targs.append(extra[i])
            i += 1
    n_envs = int(targs[targs.index("--n-envs") + 1]) if "--n-envs" in targs else 10
    n_steps = 512
    set_arg(targs, "--steps", str((args.warmup + args.iters + 2) * n_envs * n_steps))

    out = os.path.join(dst, "bench.json")
    env = dict(os.environ, SUMO_BENCH=out, SUMO_BENCH_ITERS=str(args.iters), SUMO_BENCH_WARMUP=str(args.warmup))
    for kv in filter(None, args.env.split(";")):
        k, v = kv.split("=", 1)
        env[k] = v
    cmd = [PY, os.path.join(ROOT, "scripts", "train.py")] + targs
    print("running:", " ".join(cmd[1:]), flush=True)
    t0 = time.time()
    log = os.path.join(dst, "train_out.log")
    with open(log, "w") as f:
        r = subprocess.run(cmd, cwd=ROOT, env=env, stdout=f, stderr=subprocess.STDOUT)
    if not os.path.exists(out):
        print(open(log).read()[-3000:])
        raise SystemExit(f"train.py exited {r.returncode} without a bench result")
    s = json.load(open(out))["summary"]
    busy = s["env_busy_share"]
    print(f"\n[{args.label}] {s['env_steps_per_s']:.0f} env-steps/s  (rollouts {s['rollout_steps_per_s']:.0f}/s, "
          f"{s['rollout_share'] * 100:.0f}% of wall; total {time.time() - t0:.0f}s)")
    print(f"  rollout {s['rollout_s_mean']:.2f}s, update {s['update_s_mean']:.2f}s per iteration")
    print(f"  trainer: {s['main_wait_share_of_rollout'] * 100:.0f}% of rollout waiting on workers; "
          f"its CPU {s['main_cpu_per_rollout_s']:.2f} cores during rollouts")
    print(f"  env busy share: mean {sum(busy) / len(busy) * 100:.0f}%  "
          + " ".join(f"{b * 100:.0f}" for b in busy) + f"  (resets {s['reset_share_of_busy'] * 100:.0f}% of busy)")
    print(f"  env step: mean {s['step_ms_mean']:.2f} ms, p50 {s['step_ms_p50']:.2f}, p99 {s['step_ms_p99']:.2f}; "
          f"slowest env per vec step: mean {s['vec_max_ms_mean']:.2f} ms, p50 {s['vec_max_ms_p50']:.2f}")
    print(f"  slowest-env counts: {s['slowest_env_share']}")
    with open(os.path.join(ROOT, "runs", "bench", "results.jsonl"), "a") as f:
        f.write(json.dumps({"label": args.label, "stage": args.stage, "extra": args.extra, "env": args.env,
                            "time": time.strftime("%Y-%m-%d %H:%M:%S"), **s}) + "\n")


if __name__ == "__main__":
    main()
