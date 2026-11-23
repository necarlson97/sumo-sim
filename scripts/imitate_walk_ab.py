"""EXPERIMENT (2026-11-22): imitating pull's legs, now that stepping has its own action.

Drills' pull help replaces the arms (imitated) and steers the legs through inputs: a walk
hint (C_VEL) giving ground while B comes on, then strafing aside in the pull, and a facing
hint. The legs were not imitated (`Drills.imitate_walk` / `imitate_hips` off), so unhelped
pull's legs had no teacher and kept walking in and pushing B over. Imitating them was tried
once (2026-11-21/22, walk and hips together) and backed A off and sank it without the pull,
but then the walk command also kept the gait stepping (back on 99.5% of steps). Since the
march (wrestler.A_MARCH) the command can mean direction. Arms, from the same policy
(runs/imitate_walk_ab/start: the ladder's drills_simple latest.zip of 2026-11-22 17:45):

  base     as the ladder trains now (arms imitated)
  walk     + the walk command imitated while the leg hint steers it (--stage-set
           imitate_walk=1), toward the command whose gait velocity is the hint's
           (Drills.walk_target "hint", Gait.command_for: ~-0.47 while giving ground, where
           the policy holds ~-0.15 whichever way it goes); the turn, hips and march
           stay the policy's own. (A first walk arm imitating the policy's own hinted
           command was stopped after 10 min: the 17:45 policy's march is ~0, so its
           hinted command barely differs from its unhinted one and the arm tested nothing.)
  cues     (added after the oracle probes, docs/experiments.md) helped pull shows only the
           help's cues in the inputs, every action the policy's own, and the policy is
           self-distilled: its unprompted action toward a frozen copy of itself prompted
           (Drills.help_mode "cues", --stage-set help_mode=cues; the teacher is each chunk's
           --init). The walk arm was stopped at ~3M (no better than base)

Each arm trains drills_simple with the ladder's own flags (the last `train drills_simple:`
line of runs/ladder.log, frozen in the arm's folder) in chunks; before the first and after
each it runs the ladder's gate eval and `gait_check` (unhelped pull and push: how often the
walk command's sign agrees with the body's motion, and in pull, once touching B, the walk
command and how fast A closes on B: + = still pushing in), appended to
runs/imitate_walk_ab/results.jsonl. Re-running resumes. `--probe` then records
`probe.py --unassisted` on 128 paired seeds (5000-) per drill for each arm's latest.zip,
and `--report` prints the evals and probe_stats' paired comparison.

    python scripts/imitate_walk_ab.py --arm base       (and --arm walk, side by side)
    python scripts/imitate_walk_ab.py --probe
    python scripts/imitate_walk_ab.py --report
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import time

ap = argparse.ArgumentParser()
ap.add_argument("--arm", choices=("base", "walk", "cues"))
ap.add_argument("--seed", type=int, default=0)
ap.add_argument("--steps", type=float, default=5e6)
ap.add_argument("--chunk", type=float, default=2.5e6)
ap.add_argument("--episodes", type=int, default=10, help="gate eval episodes per eval body")
ap.add_argument("--check-n", type=int, default=16, help="gait_check episodes per drill type")
ap.add_argument("--n-envs", type=int, default=None, help="override the ladder's --n-envs (CPU sharing)")
ap.add_argument("--probe", action="store_true")
ap.add_argument("--probe-n", type=int, default=128)
ap.add_argument("--report", action="store_true")
args = ap.parse_args()
os.environ.setdefault("SUMO_WRESTLER", "median")

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

import ladder  # noqa: E402

STAGE = "drills_simple"
AB = os.path.join(ROOT, "runs", "imitate_walk_ab")
RESULTS = os.path.join(AB, "results.jsonl")
SOURCE = os.path.join(AB, "start")
ARM_SET = {"base": "", "walk": "imitate_walk=1", "cues": "help_mode=cues"}
GOALS = ("pull", "push")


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
    out, skip = [], {"--stage", "--run-name", "--steps", "--init", "--seed", "--difficulty", "--rehearse-remember",
                     "--stage-set"}
    i = 0
    while i < len(toks):
        if toks[i] in skip:
            i += 2
            continue
        out.append(toks[i])
        i += 1
    return out


def gait_check(model: str) -> dict:
    """Unhelped pull and push, as training runs them: per step, the walk command (after the
    gait's smoothing) against the body's motion along its heading, the march, and once
    A has touched B, the walk command and A's speed toward B."""
    import numpy as np
    from sumo import roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    from sumo import difficulty as dmod
    from sumo.wrestler import A_MARCH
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
    for goal in GOALS:
        env.stage.set_goal(goal)
        cmd, vel, step, c_cmd, c_close, wins, falls = [], [], [], [], [], 0, 0
        for i in range(args.check_n):
            obs, _ = env.reset(seed=9000 + i)
            if hasattr(env.stage, "_helped"):
                env.stage._helped = False
            while True:
                a = np.asarray(env.drive(0, pol, obs), dtype=float)
                obs, r, term, trunc, info = env.step(a)
                w, dd = env.me, env.data
                _, Rh, _ = w.heading(dd)
                v = dd.subtree_linvel[w.b["pelvis"]]
                cmd.append(float(w.gait.cmd[0]))
                vel.append(float((v @ Rh)[0]))
                step.append(max(0.0, float(a[A_MARCH])))
                if env.stage.tracker.t_contact > 0.0:
                    u = dd.xpos[env.opp.b["pelvis"]][:2] - dd.xpos[w.b["pelvis"]][:2]
                    u = u / max(float(np.linalg.norm(u)), 1e-6)
                    c_cmd.append(float(w.gait.cmd[0]))
                    c_close.append(float(v[:2] @ u))
                if term or trunc:
                    break
            wins += bool(dmod.episode_success(STAGE, term, trunc, info))
            falls += bool(info.get("loss"))         # A lost (fell or out), as probe.py counts
        c, v = np.array(cmd), np.array(vel)
        moving = (np.abs(v) > 0.1) & (np.abs(c) > 0.1)
        rnd = lambda x: round(float(x), 3)  # noqa: E731
        out[goal] = {"wins": wins, "losses": falls, "n": args.check_n,
                     "agree": rnd(np.mean(np.sign(c[moving]) == np.sign(v[moving]))) if moving.any() else None,
                     "cmd_fwd": rnd(np.mean(c > 0.1)), "cmd_back": rnd(np.mean(c < -0.1)),
                     "cmd_mean": rnd(c.mean()), "step_mean": rnd(np.mean(step)),
                     "contact_cmd": rnd(np.mean(c_cmd)) if c_cmd else None,
                     "contact_closing": rnd(np.mean(c_close)) if c_close else None}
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


def run_dir(arm: str, seed: int) -> str:
    return os.path.join(ROOT, "runs", f"imitate_walk_ab_{arm}_s{seed}")


def run_arm(arm: str, seed: int):
    name = os.path.basename(run_dir(arm, seed))
    run = run_dir(arm, seed)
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
    if ARM_SET[arm]:
        flags += ["--stage-set", ARM_SET[arm]]
    done = [r["steps"] for r in results() if r["arm"] == arm and r["seed"] == seed]
    if 0 not in done and arm == "base":          # both arms start from the same policy: one eval
        evaluate(arm, seed, os.path.join(run, "start.zip"), 0)
    steps = max(done, default=0)
    while steps < args.steps:
        init = os.path.join(run, "latest.zip") if steps else os.path.join(run, "start.zip")
        with open(os.path.join(run, "difficulty.json")) as fh:
            diff = json.load(fh)["difficulty"]
        cmd = [sys.executable, os.path.join(ROOT, "scripts", "train.py"), "--stage", STAGE, "--run-name", name,
               "--steps", str(int(args.chunk)), "--init", init, "--seed", str(seed),
               "--difficulty", str(diff)] + flags
        os.makedirs(AB, exist_ok=True)
        with open(os.path.join(AB, f"{name}.log"), "a") as fh:
            fh.write(f"\n{time.strftime('%Y-%m-%d %H:%M:%S')}  {' '.join(cmd[1:])}\n")
            fh.flush()
            subprocess.run(cmd, cwd=ROOT, stdout=fh, stderr=subprocess.STDOUT, check=True)
        steps += int(args.chunk)
        evaluate(arm, seed, os.path.join(run, "latest.zip"), steps)


def probe_dir(arm: str, goal: str) -> str:
    return os.path.join(AB, "probe", f"{arm}_{goal}")


def probe():
    """probe.py --unassisted on the same seeds for each arm's latest.zip (copied, so a
    resumed arm can't change it underneath), every (arm, drill) at once."""
    procs = []
    for arm in ARM_SET:
        run = run_dir(arm, args.seed)
        snap = os.path.join(AB, "probe", f"_model_{arm}")
        os.makedirs(snap, exist_ok=True)
        shutil.copy(os.path.join(run, "latest.zip"), os.path.join(snap, "latest.zip"))
        shutil.copy(os.path.join(run, "latest_vecnormalize.pkl"), os.path.join(snap, "latest_vecnormalize.pkl"))
        shutil.copy(os.path.join(run, "rung_start.txt"), snap)
        for goal in GOALS:
            out = probe_dir(arm, goal)
            os.makedirs(out, exist_ok=True)
            cmd = [sys.executable, os.path.join(ROOT, "scripts", "probe.py"), "--run", f"median_{STAGE}",
                   "--model", os.path.join(snap, "latest.zip"), "--goal", goal, "--n", str(args.probe_n),
                   "--seed", "5000", "--unassisted", "--out", out]
            fh = open(os.path.join(AB, "probe", f"{arm}_{goal}.log"), "w")
            procs.append((subprocess.Popen(cmd, cwd=ROOT, stdout=fh, stderr=subprocess.STDOUT), fh, arm, goal))
    for p, fh, arm, goal in procs:
        p.wait()
        fh.close()
        print(f"probe {arm} {goal}: exit {p.returncode}", flush=True)


def report():
    rows = results()
    print("gate eval success / pull push (gate) / gait_check pull: wins, walk cmd agrees, cmd & closing speed on contact")
    for r in sorted(rows, key=lambda r: (r["steps"], r["arm"])):
        t, g = r["eval"].get("types", {}), r["gait"]["pull"]
        print(f"  {r['arm']:5s} {r['steps'] / 1e6:4.1f}M  {r['eval']['success']:.2f} / {t.get('pull', 0):.2f} "
              f"{t.get('push', 0):.2f} / {g['wins']}/{g['n']}  agree {g['agree']}  cmd {g['contact_cmd']}  "
              f"closing {g['contact_closing']} m/s")
    for goal in GOALS:
        dirs = [probe_dir(a, goal) for a in ARM_SET]
        if all(glob.glob(os.path.join(d, "*.json")) for d in dirs):
            print(f"\n== probe, {goal} (unassisted, paired seeds) ==", flush=True)
            subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "probe_stats.py"), *dirs], cwd=ROOT)


if __name__ == "__main__":
    if args.report:
        report()
    elif args.probe:
        probe()
    elif args.arm:
        run_arm(args.arm, args.seed)
    else:
        ap.error("--arm, --probe or --report")
