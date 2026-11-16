"""EXPERIMENT (march-gait branch): walker vs marcher, head to head.

One arm = one stage, one gait (walk: the directional walk gait; march:
SUMO_GAIT=march) and one seed. Every arm of a stage starts from the same policy
(STAGES) and trains with the ladder's own flags for that stage, in chunks;
before the first chunk and after each one it runs the ladder's gate eval
(scripts/ladder.py evaluate, every dial at its top) and appends the numbers to
runs/ab/<stage>_results.jsonl. Re-running an arm resumes it.

    python scripts/march_ab.py --stage crouch_walk --arm walk --seed 0
    python scripts/march_ab.py --stage walk_perturbed --arm march --seed 0 --steps 10e6 --chunk 2.5e6
    python scripts/march_ab.py --stage crouch_walk --report
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time

ap = argparse.ArgumentParser()
ap.add_argument("--stage", default="walk_perturbed", choices=("walk_perturbed", "crouch_walk"))
ap.add_argument("--arm", choices=("walk", "march"))
ap.add_argument("--seed", type=int, default=0)
ap.add_argument("--steps", type=float, default=10e6)
ap.add_argument("--chunk", type=float, default=2.5e6)
ap.add_argument("--episodes", type=int, default=20, help="eval episodes per eval body")
ap.add_argument("--report", action="store_true")
args = ap.parse_args()
if args.arm:
    os.environ["SUMO_GAIT"] = args.arm          # before sumo is imported: the gait reads it then

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

import ladder  # noqa: E402

COMMON = ["--mirror", "1.0", "--mirror-ramp", "2000000", "--difficulty-up", "0.6", "--difficulty-down", "0.3",
          "--backslide", "0.2", "--no-best", "--n-envs", "12", "--torch-threads", "4", "--wrestler", "median"]
# per stage: the start policy, and the ladder's flags for it (runs/ladder.log)
STAGES = {
    # the passed rung, at the top difficulty it passed at
    "walk_perturbed": (os.path.join(ROOT, "runs", "median_walk_perturbed", "best.zip"),
                       ["--rehearse", "strafe,walk_forward,walk_backward,stand_perturbed,shikiri_rise",
                        "--dials", "push=0.4:0.6,body=0.5:1.0", "--difficulty", "1.0"]),
    # the ladder's crouch_walk latest.zip of 2026-11-15 21:47 (its chunk then died),
    # at the difficulty it was training at
    "crouch_walk": (os.path.join(ROOT, "runs", "ab", "start_crouch_walk", "start.zip"),
                    ["--rehearse", "walk_perturbed,strafe,walk_forward,walk_backward,stand_perturbed,shikiri_rise",
                     "--ent-coef", "0.002",
                     "--dials", "push=0.4:0.6,depth=0.9:0.65,hand_hold=1.0:-1.0,low_start=1.0:0.0,press=1.0:-0.5,"
                                "body=0.5:1.0", "--difficulty", "0.78"]),
}
STAGE = args.stage
START, FLAGS = STAGES[STAGE][0], STAGES[STAGE][1] + COMMON
AB = os.path.join(ROOT, "runs", "ab")
RESULTS = os.path.join(AB, f"{STAGE}_results.jsonl")


def results() -> list[dict]:
    if not os.path.exists(RESULTS):
        return []
    with open(RESULTS) as fh:
        return [json.loads(line) for line in fh if line.strip()]


def evaluate(arm: str, seed: int, model: str, steps: int):
    ladder.WRESTLER, ladder.EVAL_EPISODES = "median", args.episodes
    rung = next(r for r in ladder.LADDER if r["stage"] == STAGE)
    t0 = time.time()
    res = ladder.evaluate(STAGE, model, **ladder.judged_at(rung))
    row = {"arm": arm, "seed": seed, "steps": steps, "gate": round(ladder.gate_score(rung, res), 3),
           "time": time.strftime("%Y-%m-%d %H:%M:%S"), "eval_s": round(time.time() - t0),
           "eval": ladder.rounded(res)}
    with open(RESULTS, "a") as fh:
        fh.write(json.dumps(row) + "\n")
    print(f"{arm} s{seed} @ {steps / 1e6:.1f}M: gate {row['gate']}  success {res['success']:.2f}"
          f"  track {res.get('track', float('nan')):.3f}", flush=True)


def run_arm(arm: str, seed: int):
    name = f"ab_{STAGE}_{arm}_s{seed}" if STAGE != "walk_perturbed" else f"ab_{arm}_s{seed}"
    run = os.path.join(ROOT, "runs", name)
    os.makedirs(run, exist_ok=True)
    os.makedirs(AB, exist_ok=True)
    start = os.path.join(run, "start.zip")
    if not os.path.exists(start):
        shutil.copy(START, start)
        shutil.copy(START[:-4] + "_vecnormalize.pkl", start[:-4] + "_vecnormalize.pkl")
    done = [r["steps"] for r in results() if r["arm"] == arm and r["seed"] == seed]
    if 0 not in done:
        evaluate(arm, seed, start, 0)
    steps = max(done, default=0)
    while steps < args.steps:
        init = os.path.join(run, "latest.zip") if steps else start
        cmd = [sys.executable, os.path.join(ROOT, "scripts", "train.py"), "--stage", STAGE, "--run-name", name,
               "--steps", str(int(args.chunk)), "--init", init, "--seed", str(seed)] + FLAGS
        with open(os.path.join(AB, f"{name}.log"), "a") as fh:
            fh.write(f"\n{time.strftime('%Y-%m-%d %H:%M:%S')}  SUMO_GAIT={arm} {' '.join(cmd[1:])}\n")
            fh.flush()
            subprocess.run(cmd, cwd=ROOT, stdout=fh, stderr=subprocess.STDOUT, check=True)
        steps += int(args.chunk)
        evaluate(arm, seed, os.path.join(run, "latest.zip"), steps)


def report():
    rows = results()
    by = {}
    for r in rows:
        by.setdefault((r["arm"], r["seed"]), {})[r["steps"]] = r
    steps = sorted({r["steps"] for r in rows})
    print(f"{'arm':10s}" + "".join(f"{s / 1e6:>14.1f}M" for s in steps) + "   (gate score / success / track)")
    for (arm, seed), d in sorted(by.items()):
        cells = []
        for s in steps:
            r = d.get(s)
            cells.append(f"{r['gate']:.2f}/{r['eval']['success']:.2f}/{r['eval'].get('track', 0):.2f}" if r else "-")
        print(f"{arm + ' s' + str(seed):10s}" + "".join(f"{c:>15s}" for c in cells))


if __name__ == "__main__":
    if args.report:
        report()
    elif args.arm:
        run_arm(args.arm, args.seed)
    else:
        ap.error("--arm or --report")
