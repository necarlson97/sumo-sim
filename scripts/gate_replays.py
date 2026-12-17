"""Record a rung's gate episodes as the ladder judges them (ladder.evaluate: every dial at
its top, the same seeds, eval bodies and episode types, Stage.judging on), one replay each,
to watch side by side in the replay grid:

  .venv\\Scripts\\python.exe scripts\\gate_replays.py --stage recover
  .venv\\Scripts\\python.exe scripts\\gate_replays.py --stage recover --model F:\\snap\\best.zip --bodies giant,tiny

Files: <out>/<body>/<NN>_<type>_<pass|fail>.json (default out runs/gate_replays/<stage>/; each
body's folder is emptied first), meta "note" saying what the start was. Then:

  godot ... res://replay_grid.tscn -- --dir=F:\\...\\runs\\gate_replays\\recover\\median
"""
from __future__ import annotations

import argparse
import glob
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def note(stage, ok: bool) -> str:
    """What the start was, for the grid's label."""
    parts = [stage.ep_type or "", "PASS" if ok else "FAIL"]
    if getattr(stage, "tip_drawn", None) is not None:          # recover
        import numpy as np
        deg = int(round(float(np.degrees(stage.tip_ang)))) % 360
        way = {0: "fwd", 90: "left", 180: "back", 270: "right"}[min((0, 90, 180, 270, 360),
                                                                      key=lambda a: abs(a - deg)) % 360]
        a = getattr(stage, "angled_info", None)
        if a is not None:
            parts.append(f"lean {np.degrees(a['theta']):.0f} deg {way}, reach {100 * a['reach']:.0f} cm, "
                         f"k {a['k']:+.2f}" + ("" if a["valid"] else " (no valid pose)"))
        elif getattr(stage, "lean_w", 0.0) > 0.0:
            parts.append(f"lean {stage.lean_w:.2f} x weight {way}")
        else:
            parts.append(f"k {stage.tip_drawn:+.2f} {way} ({stage.tip_speed:.1f} m/s)")
    return "  ".join(p for p in parts if p)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stage", required=True)
    ap.add_argument("--wrestler", default="median")
    ap.add_argument("--model", default=None, help="policy zip (default: the rung's judged one)")
    ap.add_argument("--bodies", default=None, help="eval bodies to record (default: all)")
    ap.add_argument("--episodes", type=int, default=None, help="per body (default: the rung's eval_episodes)")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    try:
        import psutil
        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if os.name == "nt" else 10)
    except Exception:
        pass
    os.environ["SUMO_WRESTLER"] = args.wrestler
    import numpy as np
    import torch
    torch.set_num_threads(1)
    import ladder
    from sumo import roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    from sumo.replay import export_replay

    ladder.WRESTLER = args.wrestler
    rung = ladder.BY_STAGE[args.stage]
    model = args.model or ladder.judged_model(rung)
    at = ladder.judged_at(rung)
    n = args.episodes or at.get("episodes") or ladder.BODY_DR["episodes"]
    pol = FrozenPolicy(model)
    kw = {"push_scale": at["push_difficulty"]} if at.get("push_difficulty") is not None else {}
    if rung.get("opponent"):
        kw["opponent_path"] = ladder.best_of(rung["opponent"])
    env = SumoEnv(args.stage, stage_kwargs=kw, record=True, athletes=[roster.resolve_athlete(args.wrestler)])
    st = env.stage
    for s in env.stages:
        s.judging = True
    if hasattr(st, "full_shikiri_prob"):
        st.full_shikiri_prob = 1.0
    if getattr(st, "mode_mix", None) and not getattr(st, "judge_mix", False):
        st.mode_mix = {next(iter(st.mode_mix)): 1.0}
    kinds = ladder.gate_schedule(st.episode_types(), n)
    tags = roster.load_tags()
    rest = env.athletes[1:]
    body_d = at.get("body_difficulty") or 1.0
    want = set(args.bodies.split(",")) if args.bodies else None
    out = args.out or os.path.join(ROOT, "runs", "gate_replays", args.stage)
    print(f"{model}  {args.stage}  {len(kinds)} episodes per body -> {out}")
    for b, (name, hz, wz) in enumerate(roster.eval_bodies(body_d)):
        if want and name not in want:
            continue
        d = os.path.join(out, name)
        os.makedirs(d, exist_ok=True)
        for old in glob.glob(os.path.join(d, "*.json")):
            os.remove(old)
        wins = 0
        for i, (seed, kind) in enumerate(zip(ladder.eval_seeds(len(kinds), b), kinds)):
            real, shown = roster.random_mods(np.random.default_rng(seed), body_d, tags, hz, wz)
            env.set_athletes([roster.size_athlete(hz, wz, real, name)]
                             + ladder.gate_opponents(rest, hz, wz, name, at.get("b_size", False)), shown={0: shown})
            st.force_type = kind
            obs, _ = env.reset(seed=seed)
            values = [pol.value(obs)]
            ret = 0.0
            while True:
                obs, r, term, trunc, info = env.step(env.drive(0, pol, obs))
                values.append(pol.value(obs))
                ret += r
                if term or trunc:
                    break
            ok = bool(ladder.success(args.stage, term, trunc, info))
            wins += ok
            label = note(st, ok)
            path = os.path.join(d, f"{i:02d}_{st.ep_type or 'ep'}_{'pass' if ok else 'fail'}.json")
            export_replay(env, env.frames, path, {"stage": args.stage, "model": model,
                                                  "episode": i, "seed": seed, "body": name, "success": ok,
                                                  "result": "time limit" if trunc else "fell", "note": label},
                          values=values)
            print(f"  {name:12s} {i:02d}  {label}", flush=True)
        print(f"{name}: {wins}/{len(kinds)}", flush=True)


if __name__ == "__main__":
    main()
