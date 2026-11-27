"""Record a batch of episodes from a run for diagnosis: replays to look at with the
viewer's diagnosis stills (replay_viewer.gd `--clean --at= --view= --sheet`) and a
one-line verdict per episode.

  .venv\\Scripts\\python.exe scripts\\probe.py --goal pull --n 8
  .venv\\Scripts\\python.exe scripts\\probe.py --goal push --helped off --unassisted --n 12 --out runs\\probe\\push_eval
  .venv\\Scripts\\python.exe scripts\\probe.py --goal pull --set hand_hold=1,advance=1 --which best

Episodes run as training runs them (live.py's setup: the ladder's dials, the goal's
own per-type difficulty, the policy's rung progress), or as the gate judges them
with --unassisted (the dials' tops). `--goal` forces the episode type, `--set` pins
dials for every type (after the ladder's), `--helped on|off` forces a drill's arm help
(Drills._helped) whatever the hand-hold dial drew. Seeds run from --seed, so a
change can be compared on the same starts.

Files: <out>/<goal>_<NN>_<pass|fail>_<result>.json (the folder's older *.json are removed first), result the kimarite or how it
ended (fell, out, time). The printed table ends with the counts.
"""
from __future__ import annotations

import argparse
import glob
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", default=None, help="run folder (default: the ladder's current rung)")
    ap.add_argument("--which", default="latest", choices=["best", "latest"])
    ap.add_argument("--model", default=None, help="a policy zip (with its _vecnormalize.pkl beside it), e.g. a "
                    "snapshot of latest.zip, so batches compared later run the same policy; --run still picks the stage")
    ap.add_argument("--goal", default=None, help="episode type to force (default: the stage's mix)")
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--seed", type=int, default=1000)
    ap.add_argument("--set", default="", help="dials pinned for every type, e.g. hand_hold=1,advance=1")
    ap.add_argument("--stage-set", default="", help="stage attributes to override, e.g. pull_give=0.3,pull_turn=-0.8")
    ap.add_argument("--helped", choices=["on", "off"], default=None, help="force a drill's arm help")
    ap.add_argument("--unassisted", action="store_true", help="the dials' tops, as the gate judges")
    ap.add_argument("--median", action="store_true", help="the run's own body, not the rung's randomized ones")
    ap.add_argument("--features", action="store_true", help="print the kimarite rules' inputs per episode")
    ap.add_argument("--out", default=None, help="folder (default runs/probe/<goal or mix>)")
    ap.add_argument("--trips", type=float, default=None, metavar="S",
                    help="tally A-leg / B-leg contacts (thigh, shin, foot) and, for each episode A lost, "
                         "whether one came within S s before the end (a trip)")
    args = ap.parse_args()

    from live import lower_priority
    lower_priority()                 # below the ladder's training
    import torch
    torch.set_num_threads(1)
    import numpy as np
    from sumo import difficulty as difficulty_mod
    from sumo import roster, run_dirs
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    from sumo.replay import export_replay
    import ladder
    from live import current_ladder_run, parse_run

    run = args.run or current_ladder_run()
    zp = os.path.abspath(args.model) if args.model else os.path.join(run_dirs.path(run), f"{args.which}.zip")
    wrestler, stage = parse_run(run)
    if wrestler:
        os.environ["SUMO_WRESTLER"] = wrestler
    ladder.WRESTLER = wrestler
    from sumo import human as _human
    _human.use_state(wrestler)   # (judge at the body schedule's level, docs/body_pipeline.md)
    rung = ladder.BY_STAGE.get(stage, {})
    kw = {}
    if rung.get("opponent"):
        opp = ladder.best_of(rung["opponent"])
        if opp:
            kw["opponent_path"] = opp
    athletes = [roster.resolve_athlete(wrestler)] if wrestler else None
    env = SumoEnv(stage, stage_kwargs=kw, record=True, athletes=athletes)
    if hasattr(env.stage, "full_shikiri_prob"):
        env.stage.full_shikiri_prob = 1.0
    policy = FrozenPolicy(zp)

    pinned = difficulty_mod.parse_dials(",".join(f"{p}:0" for p in args.set.split(",") if p)) if args.set else {}
    pinned = {k: lo for k, (lo, _) in pinned.items()}
    difficulty = None
    randomized = os.path.exists(ladder.dr_state_path(stage)) or \
        os.path.exists(os.path.join(ladder.run_dir(stage), "difficulty.json"))
    if rung and not args.median and randomized:
        difficulty = ladder.body_difficulty(rung)
    env.set_body_difficulty(difficulty or 0.0)
    if rung and not args.unassisted:
        d = {k: v for k, v in ladder.dials(rung).items() if k != "body"}
        if d:
            env.set_dials(difficulty_mod.dial_values(d, ladder.rung_difficulty(rung)))
    if pinned:
        env.set_dials(pinned)
    per = None if args.unassisted else (difficulty_mod.load(ladder.run_dir(stage)) or {}).get("types")
    env.set_type_dials({t: {**{k: v for k, v in e.get("values", {}).items() if k != "body" or difficulty},
                            **pinned} for t, e in per.items()} if per else None)
    if not args.unassisted:
        try:
            from sumo.train_info import _num_timesteps
            with open(os.path.join(os.path.dirname(zp), "rung_start.txt")) as f:
                env.set_progress(max(0, _num_timesteps(zp) - int(f.read().strip())))
        except (OSError, TypeError, ValueError):
            pass
    env.stage.set_goal(args.goal)
    for kv in filter(None, args.stage_set.split(",")):       # numbers as numbers, else strings
        k, v = kv.split("=")
        old = getattr(env.stage, k)
        if isinstance(old, bool):
            v = v.lower() in ("1", "true", "on", "yes")
        elif isinstance(old, (int, float)):
            v = type(old)(v)
        setattr(env.stage, k, v)
        print(f"stage {k} = {getattr(env.stage, k)!r} (was {old!r})")

    out = args.out or os.path.join(ROOT, "runs", "probe", args.goal or "mix")
    os.makedirs(out, exist_ok=True)
    for old in glob.glob(os.path.join(out, "*.json")):   # the folder holds this batch only
        os.remove(old)
    print(f"{os.path.relpath(zp, ROOT)}  {stage}  goal {args.goal or 'mix'}  -> {os.path.relpath(out, ROOT)}")
    wins = falls = 0
    trip_rows = []
    if args.trips is not None:
        legs = ("thigh_l", "shin_l", "foot_l", "thigh_r", "shin_r", "foot_r")
        m = env.model
        leg_part = {m.geom(w.p + n).id: (k, n) for k, w in enumerate(env.wrestlers[:2]) for n in legs}
    if args.helped is not None:
        env.stage.force_helped = args.helped == "on"   # (Drills.reset reads it: lift's close start, assist)
    for i in range(args.n):
        obs, _ = env.reset(seed=args.seed + i)
        if args.helped is not None and hasattr(env.stage, "_helped"):
            env.stage._helped = args.helped == "on"
        ret, values = 0.0, [policy.value(obs)]
        leg_hits = []                    # (t, A part, B part): A's leg touching B's leg
        while True:
            obs, r, term, trunc, info = env.step(env.drive(0, policy, obs))
            if args.trips is not None:
                d = env.data
                for c in d.contact[:d.ncon]:
                    a, b = leg_part.get(int(c.geom1)), leg_part.get(int(c.geom2))
                    if a and b and a[0] != b[0]:
                        pa, pb = (a, b) if a[0] == 0 else (b, a)
                        leg_hits.append((float(env.t), pa[1], pb[1]))
            values.append(policy.value(obs))
            ret += r
            if term or trunc:
                break
        success = difficulty_mod.episode_success(stage, term, trunc, info)
        # the kimarite rules' inputs (kimarite.features), when B lost: why it got that name
        feats = {}
        if info.get("kimarite") and getattr(env, "finish", None) is not None:
            from sumo import kimarite
            feats = kimarite.classify(env, 0)[1]
        how = info.get("kimarite") or ("fell" if info.get("loss") or info.get("fell") else ("time" if trunc else "ended"))
        kind = getattr(env.stage, "ep_type", None) or args.goal or "ep"
        helped = getattr(env.stage, "_helped", None)
        name = f"{kind}_{i:02d}_{'pass' if success else 'fail'}_{how}.json"
        meta = {"stage": stage, "model": os.path.relpath(zp, ROOT), "episode": i, "seed": args.seed + i,
                "result": "fell" if info.get("fell") else ("time limit" if trunc else "ended"),
                "success": bool(success), "return": round(ret, 1), "goal_shown": kind,
                "note": f"{kind}{' helped' if helped else ''} seed {args.seed + i}: {how}",
                "kimarite_features": feats}
        export_replay(env, env.frames, os.path.join(out, name), meta, values=values)
        wins += bool(success)
        falls += bool(info.get("loss"))
        extra = "  ".join(f"{k} {info[k]:.2f}" for k in ("hands_on", "advancing", "shove", "hand_push", "back_dist")
                          if isinstance(info.get(k), (int, float)))
        if getattr(env.stage, "recover", False):
            extra += f"  recovers {env.stage._recover_n}"
        if args.trips is not None:
            lost = bool(info.get("loss"))
            how_lost = ("fell" if env.fell(0, env.stage.allowed_floor(env)) else
                        "out" if env.events["out_of_ring"][0] else "foul") if lost else ""
            last = max(leg_hits, default=None)
            gap = env.t - last[0] if last else None
            trip = lost and gap is not None and gap <= args.trips
            trip_rows.append(dict(kind=kind, lost=lost, how=how_lost, any_leg=bool(leg_hits), trip=trip,
                                  gap=gap, parts=last[1:] if last else None))
            extra += f"  legs {'none' if last is None else f'{last[1]}>{last[2]} {gap:.2f}s before end'}" +                 (f"  A {how_lost}{' TRIP' if trip else ''}" if lost else "")
        print(f"{name:44s} t {env.t:5.2f}  return {ret:6.1f}  helped {helped}  {extra}", flush=True)
        if args.features and feats:
            keys = ("loser_away", "winner_adv", "fall_toward", "fall_front", "loser_fwd", "push", "hand_on_upper", "arm_hands",
                    "belt_hands", "strikes", "loser_spin", "facing", "touch")
            print("    " + "  ".join(f"{k} {feats[k]}" for k in keys), flush=True)
    print(f"{wins} wins, {falls} A lost, {args.n - wins - falls} other, of {args.n}")
    if args.trips is not None:
        lost = [r for r in trip_rows if r["lost"]]
        kept = [r for r in trip_rows if not r["lost"]]
        by = {}
        for r in lost:
            by[r["how"]] = by.get(r["how"], 0) + 1
        print(f"A lost {len(lost)}: " + ", ".join(f"{k} {v}" for k, v in sorted(by.items())) +
              f"; leg contact within {args.trips}s of the end: {sum(r['trip'] for r in lost)} "
              f"(fell {sum(r['trip'] and r['how'] == 'fell' for r in lost)}, out {sum(r['trip'] and r['how'] == 'out' for r in lost)})")
        print(f"any leg contact: in {sum(r['any_leg'] for r in lost)}/{len(lost)} A-lost episodes, "
              f"{sum(r['any_leg'] for r in kept)}/{len(kept)} others")
        parts = {}
        for r in lost:
            if r["trip"]:
                parts[r["parts"]] = parts.get(r["parts"], 0) + 1
        if parts:
            print("trip contacts (A part > B part): " + ", ".join(f"{a}>{b} {n}" for (a, b), n in
                                                               sorted(parts.items(), key=lambda x: -x[1])))


if __name__ == "__main__":
    main()
