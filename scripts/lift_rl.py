"""The lift-only RL test (2026-12-10; docs/experiments.md "Can every body lift?"): does a policy learn to
lift a heavier, still opponent, and does it need more strength to? Stage `lift_only` (sumo/stages.py
LiftOnly): drills_advanced's lift episodes from the close start, no help, B a statue, bodies pinned
(train.py --bodies), A's muscle capacity and grip x `a_strength` (--stage-set a_strength=K).

Training (one run per strength, from the pre-migration drills_advanced policy, its switches):
  train.py --stage lift_only --bodies p75,p85 --stage-set a_strength=2 --run-name lift_only_k2 ...

This script judges a snapshot: N episodes on fixed seeds, unhelped, one line each, and replays for the grid.
  .venv\\Scripts\\python.exe scripts\\lift_rl.py --run lift_only_k2 [--which latest] [--n 16] [--seed 5000]
      [--strength K (default: the run's)] [--bodies p75,p85 (default: the run's)] [--out DIR]
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", default=None, help="run folder name under runs/ (its run_info.json: bodies, strength, switches)")
    ap.add_argument("--which", default="latest", choices=["best", "latest"])
    ap.add_argument("--model", default=None, help="a policy zip instead (with its _vecnormalize.pkl)")
    ap.add_argument("--strength", type=float, default=None)
    ap.add_argument("--bodies", default=None)
    ap.add_argument("--n", type=int, default=16)
    ap.add_argument("--seed", type=int, default=5000)
    ap.add_argument("--out", default=None, help="replays here (default runs/lift_rl/<run>_k<K>)")
    ap.add_argument("--no-replays", action="store_true")
    args = ap.parse_args()

    info = {}
    if args.run:
        from sumo import run_dirs
        with open(os.path.join(run_dirs.path(args.run), "run_info.json")) as f:
            info = json.load(f)
    sw = info.get("switches") or {}
    if args.model and not sw and os.path.exists(os.path.join(os.path.dirname(args.model), "switches.json")):
        with open(os.path.join(os.path.dirname(args.model), "switches.json")) as f:
            sw = json.load(f)                                 # (runs/pre_multi_expert keeps its own)
    for k, v in sw.items():          # (before sumo reads them: $SUMO_GAIT_SET; the stages' below)
        os.environ[k] = str(v)
    from sumo.full_speed import lower_priority
    lower_priority()
    import numpy as np
    import torch
    torch.set_num_threads(1)
    from sumo import roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    from sumo.replay import export_replay

    zp = os.path.abspath(args.model) if args.model else os.path.join(run_dirs.path(args.run), f"{args.which}.zip")
    k = args.strength if args.strength is not None else float((info.get("stage_set") or {}).get("a_strength", 1.0))
    bodies = (args.bodies or info.get("bodies") or "p75,p85").split(",")
    env = SumoEnv("lift_only", record=not args.no_replays, athletes=[roster.body_named(n) for n in bodies])
    from sumo import stages as _stages
    _stages.apply_switches(env.stage, sw)                     # the former switches as the run had them
    env.stage.a_strength = k
    policy = FrozenPolicy(zp)
    out = args.out or os.path.join(ROOT, "runs", "lift_rl", f"{args.run or 'model'}_k{k:g}")
    if not args.no_replays:
        os.makedirs(out, exist_ok=True)
    print(f"{os.path.relpath(zp, ROOT)}  {bodies[0]} lifting {bodies[1]}  strength x{k:g}", flush=True)
    rows = []
    for i in range(args.n):
        obs, _ = env.reset(seed=args.seed + i)
        ret = 0.0
        while True:
            obs, r, term, trunc, inf = env.step(env.drive(0, policy, obs))
            ret += r
            if term or trunc:
                break
        tr = env.stage.tracker
        row = dict(seed=args.seed + i, carried_1s=round(float(tr.carry_mean()), 3),
                   peak=round(float(tr.lift_share_peak), 3), air=round(float(tr.t_air), 2),
                   win=bool(inf.get("success", False) or inf.get("win", False)),
                   how=inf.get("kimarite") or ("A fell" if inf.get("loss") else "time" if trunc else "ended"),
                   t=round(env.t, 2), ret=round(ret, 1))
        rows.append(row)
        print("  ".join(f"{a} {b}" for a, b in row.items()), flush=True)
        if not args.no_replays:
            name = f"k{k:g}_s{args.seed + i}_{'pass' if row['air'] >= 0.3 else 'fail'}.json"
            meta = {"stage": "lift_only", "model": os.path.relpath(zp, ROOT), "seed": args.seed + i,
                    "success": row["air"] >= 0.3,
                    "note": f"x{k:g} s{args.seed + i}: peak {row['peak']:.2f}, air {row['air']:.2f} s, {row['how']}"}
            export_replay(env, env.frames, os.path.join(out, name), meta)
    m = lambda key: float(np.mean([r[key] for r in rows]))
    print(f"mean: peak {m('peak'):.3f}  carried_1s {m('carried_1s'):.3f}  air {m('air'):.2f} s  "
          f"off the clay >= 0.3 s in {sum(r['air'] >= 0.3 for r in rows)} of {len(rows)}  "
          f"wins {sum(r['win'] for r in rows)}  A fell {sum(r['how'] == 'A fell' for r in rows)}")


if __name__ == "__main__":
    main()
