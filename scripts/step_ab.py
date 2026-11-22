"""EXPERIMENT (2026-11-22): the gait's step effort, head to head (wrestler.STEP_MODE).

The policy holds a small "back" walk command in every drill just to keep the gait stepping
(its catch steps), and walks wherever its lean takes it, so the command's direction means
nothing and a help through it has no lever (measured 2026-11-22: never a forward command;
hiki and oshi alike). Arms, each from the same policy:

  walk     today's gait (SUMO_STEP unset): stepping only from the walk command's size
  step     SUMO_STEP=1: a step effort action turns the stepping on by itself; the walk
           command sets only direction and speed
  rhythm   SUMO_STEP=rhythm: step effort, the walk command carried out as 0 (its size
           becomes step effort), so the gait steps in place, braking toward standing.
           Unlike the rejected march (docs/experiments.md) its placement aims at 0 m/s,
           not the body's own velocity

An arm trains its stage with the ladder's own flags (the last `train <stage>:` line of
runs/ladder.log when the arm starts, frozen in the arm's folder), from a copy of the live
run's policy and state files, in chunks; before the first chunk and after each it runs the
ladder's gate eval and the walk-command check (`gait_check`: per step of unhelped hiki and
oshi, how often the walk command's sign agrees with the body's motion, how big it is, and
the step effort), appended to runs/step_ab/<stage>_results.jsonl. Re-running resumes it.

    python scripts/step_ab.py --stage drills_simple --arm step --seed 0 [--steps 5e6 --chunk 2.5e6]
    python scripts/step_ab.py --stage drills_simple --report
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time

ap = argparse.ArgumentParser()
ap.add_argument("--stage", default="drills_simple")
ap.add_argument("--arm", choices=("walk", "step", "rhythm"))
ap.add_argument("--seed", type=int, default=0)
ap.add_argument("--steps", type=float, default=5e6)
ap.add_argument("--chunk", type=float, default=2.5e6)
ap.add_argument("--episodes", type=int, default=10, help="gate eval episodes per eval body")
ap.add_argument("--check-n", type=int, default=16, help="gait_check episodes per drill type")
ap.add_argument("--n-envs", type=int, default=None, help="override the ladder's --n-envs (CPU sharing)")
ap.add_argument("--report", action="store_true")
args = ap.parse_args()
os.environ.setdefault("SUMO_WRESTLER", "median")
if args.arm:                    # before sumo is imported: wrestler.py reads it then
    os.environ["SUMO_STEP"] = {"walk": "", "step": "1", "rhythm": "rhythm"}[args.arm]

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

import ladder  # noqa: E402

STAGE = args.stage
AB = os.path.join(ROOT, "runs", "step_ab")
RESULTS = os.path.join(AB, f"{STAGE}_results.jsonl")
SOURCE = os.path.join(ROOT, "runs", "_live", f"median_{STAGE}")


def results() -> list[dict]:
    if not os.path.exists(RESULTS):
        return []
    with open(RESULTS) as fh:
        return [json.loads(line) for line in fh if line.strip()]


def ladder_flags() -> list[str]:
    """The ladder's last train command for STAGE, minus what each arm sets itself."""
    line = None
    with open(os.path.join(ROOT, "runs", "ladder.log"), encoding="utf-8") as fh:
        for ln in fh:
            if f"  train {STAGE}: " in ln:
                line = ln
    if line is None:
        raise SystemExit(f"no 'train {STAGE}:' line in runs/ladder.log")
    toks = line.split(f"train {STAGE}: ", 1)[1].split()
    out, skip = [], {"--stage", "--run-name", "--steps", "--init", "--seed", "--difficulty", "--rehearse-remember"}
    i = 0
    while i < len(toks):
        if toks[i] in skip:
            i += 2
            continue
        out.append(toks[i])
        i += 1
    return out


def gait_check(model: str) -> dict:
    """Unhelped hiki and oshi, as training runs them: per step, the walk command (after the
    gait's smoothing) against the body's motion along its heading, and the step effort."""
    import numpy as np
    from sumo import roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    from sumo import difficulty as dmod
    from sumo.wrestler import A_STEP, N_ACTIONS
    rung = ladder.BY_STAGE[STAGE]
    env = SumoEnv(STAGE, athletes=[roster.resolve_athlete("median")])
    pol = FrozenPolicy(model)
    run = os.path.dirname(model)
    d = {k: v for k, v in ladder.dials(rung).items() if k != "body"}
    st = dmod.load(run) or {}
    if d:
        env.set_dials(dmod.dial_values(d, st.get("difficulty", 1.0)))
    per = st.get("types")
    env.set_type_dials({t: dict(e.get("values", {})) for t, e in per.items()} if per else None)
    out = {}
    for goal in ("hiki", "oshi"):
        env.stage.set_goal(goal)
        cmd, vel, step, wins = [], [], [], 0
        for i in range(args.check_n):
            obs, _ = env.reset(seed=9000 + i)
            if hasattr(env.stage, "_helped"):
                env.stage._helped = False
            while True:
                a = np.asarray(pol(obs), dtype=float)
                obs, r, term, trunc, info = env.step(a)
                w = env.me
                _, Rh, _ = w.heading(env.data)
                cmd.append(float(w.gait.cmd[0]))
                vel.append(float((env.data.subtree_linvel[w.b["pelvis"]] @ Rh)[0]))
                step.append(max(0.0, float(a[A_STEP])) if len(a) > A_STEP else 0.0)
                if term or trunc:
                    break
            wins += bool(dmod.episode_success(STAGE, term, trunc, info))
        c, v = np.array(cmd), np.array(vel)
        moving = (np.abs(v) > 0.1) & (np.abs(c) > 0.1)
        out[goal] = {"wins": wins, "n": args.check_n,
                     "agree": round(float(np.mean(np.sign(c[moving]) == np.sign(v[moving]))) if moving.any() else float("nan"), 3),
                     "cmd_fwd": round(float(np.mean(c > 0.1)), 3), "cmd_back": round(float(np.mean(c < -0.1)), 3),
                     "cmd_mean": round(float(c.mean()), 3), "step_mean": round(float(np.mean(step)), 3)}
    return out


def evaluate(arm: str, seed: int, model: str, steps: int):
    ladder.WRESTLER, ladder.EVAL_EPISODES = "median", args.episodes
    rung = ladder.BY_STAGE[STAGE]
    t0 = time.time()
    res = ladder.evaluate(STAGE, model, **ladder.judged_at(rung))
    chk = gait_check(model)
    row = {"arm": arm, "seed": seed, "steps": steps, "gate": round(ladder.gate_score(rung, res), 3),
           "time": time.strftime("%Y-%m-%d %H:%M:%S"), "eval_s": round(time.time() - t0),
           "eval": ladder.rounded(res), "gait": chk}
    os.makedirs(AB, exist_ok=True)
    with open(RESULTS, "a") as fh:
        fh.write(json.dumps(row) + "\n")
    print(f"{arm} s{seed} @ {steps / 1e6:.1f}M: gate {row['gate']}  success {res['success']:.2f}  types "
          f"{res.get('types')}  gait {chk}", flush=True)


def run_arm(arm: str, seed: int):
    name = f"step_ab_{STAGE}_{arm}_s{seed}"
    run = os.path.join(ROOT, "runs", name)
    if not os.path.exists(os.path.join(run, "start.zip")):
        os.makedirs(run, exist_ok=True)
        for f in glob.glob(os.path.join(SOURCE, "*.json")) + glob.glob(os.path.join(SOURCE, "*.txt")):
            shutil.copy(f, run)
        shutil.copy(os.path.join(SOURCE, "latest.zip"), os.path.join(run, "start.zip"))
        shutil.copy(os.path.join(SOURCE, "latest_vecnormalize.pkl"), os.path.join(run, "start_vecnormalize.pkl"))
        with open(os.path.join(run, "flags.json"), "w") as fh:
            json.dump(ladder_flags(), fh)
    with open(os.path.join(run, "flags.json")) as fh:
        flags = json.load(fh)
    if args.n_envs:
        i = flags.index("--n-envs")
        flags[i + 1] = str(args.n_envs)
    remember = os.path.join(run, "rehearse_remember.json")
    if os.path.exists(remember):
        flags += ["--rehearse-remember", remember]
    done = [r["steps"] for r in results() if r["arm"] == arm and r["seed"] == seed]
    if 0 not in done:
        evaluate(arm, seed, os.path.join(run, "start.zip"), 0)
    steps = max(done, default=0)
    while steps < args.steps:
        init = os.path.join(run, "latest.zip") if steps else os.path.join(run, "start.zip")
        with open(os.path.join(run, "difficulty.json")) as fh:
            diff = json.load(fh)["difficulty"]
        cmd = [sys.executable, os.path.join(ROOT, "scripts", "train.py"), "--stage", STAGE, "--run-name", name,
               "--steps", str(int(args.chunk)), "--init", init, "--seed", str(seed),
               "--difficulty", str(diff)] + flags
        with open(os.path.join(AB, f"{name}.log"), "a") as fh:
            fh.write(f"\n{time.strftime('%Y-%m-%d %H:%M:%S')}  SUMO_STEP={os.environ['SUMO_STEP']!r} "
                     f"{' '.join(cmd[1:])}\n")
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
    print("cells: gate success / hiki oshi (gate eval) / walk command agrees with motion, hiki oshi")
    print(f"{'arm':10s}" + "".join(f"{s / 1e6:>30.1f}M" for s in steps))
    for (arm, seed), d in sorted(by.items()):
        cells = []
        for s in steps:
            r = d.get(s)
            if not r:
                cells.append("-")
                continue
            t, g = r["eval"].get("types", {}), r["gait"]
            cells.append(f"{r['eval']['success']:.2f} / {t.get('hiki', 0):.2f} {t.get('oshi', 0):.2f} / "
                         f"{g['hiki']['agree']:.2f} {g['oshi']['agree']:.2f}")
        print(f"{arm + ' s' + str(seed):10s}" + "".join(f"{c:>31s}" for c in cells))


if __name__ == "__main__":
    if args.report:
        report()
    elif args.arm:
        run_arm(args.arm, args.seed)
    else:
        ap.error("--arm or --report")
