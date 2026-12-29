"""Strike's strokes by distance: each stroke of wrestler A's hands (one wind-up and drive, as Drills._strike_choose
counts them) in drills_advanced's strike episodes, unhelped, as the gate judges them (eval bodies, judging, the gate's
seeds), with the pelvises' horizontal gap as its wind-up starts, the stroke it was nearest (swing or jab: the label's
pick, nearest the policy's own arm action) and whether it landed a counted blow (strategies.strike_counts, by that hand
from the stroke's start to its next). For the stroke pick (Drills.strike_pick_gap; trial runs/ab_queue/strike_pick_gap_trial),
but any model and switches.

    .venv\\Scripts\\python.exe scripts\\stroke_probe.py --model Z --json OUT [--n 24] [--procs 5] [--close 0.6]
        [--replays DIR] [--helped] [--seed0 S] [--set k=v;...]

Per episode (paired across models by body, type and seed): ok (the drill's success), strokes, landed, close (strokes
whose wind-up started with the pelvises under --close m apart), close_landed, close_swing (of those, picked as the
swing), close_swing_landed, contact_steps / close_steps (steps from first contact, and
those with the pelvises under --close: the time spent close in), gap_mean, rows (every stroke's [gap, stroke, landed, t, why: landed or _miss's reason]), stall, loss. The switches are the environment's ($SUMO_*), as the A/B queue sets them per row; the pick is
read with the gap rule off, so it says what the policy did whatever the switch."""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _miss(evs) -> str:
    """Why a stroke's touches (strike events) didn't count (strategies.strike_counts), the touch nearest counting:
    none (no touch), fist, target (not head / torso / upper arm, or the mawashi), soft (arm_smack under STRIKE_HIT),
    short (wound up under STRIKE_TRAVEL)."""
    from sumo.strategies import STRIKE_ARMS, STRIKE_HIT, STRIKE_TRAVEL
    if not evs:
        return "none"
    def fails(e):
        out = []
        if e["fist"]:
            out.append("fist")
        if not ((e["region"] in ("head", "torso") or e.get("part") in STRIKE_ARMS) and e.get("part") != "mawashi"):
            out.append("target:" + str(e.get("part") or e["region"]))
        if float(e.get("arm_smack", e["smack"])) < STRIKE_HIT:
            out.append("soft")
        if float(e.get("travel", e.get("draw", STRIKE_TRAVEL))) < STRIKE_TRAVEL:
            out.append("short")
        return out
    return "+".join(min((fails(e) for e in evs), key=len)) or "?"


def _body(a):
    b, name, hz, wz, model, n, close, wrestler, replays, helped, seed0, sets = a
    sys.path[:0] = [os.path.join(ROOT, "scripts"), ROOT]
    import sumo  # noqa: F401
    import numpy as np
    import torch
    torch.set_num_threads(1)
    import ladder
    from sumo import roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    from sumo.strategies import strike_counts
    ladder.WRESTLER = wrestler
    stage = "drills_advanced"
    pol = FrozenPolicy(model)
    env = SumoEnv(stage, athletes=[roster.resolve_athlete(wrestler)], record=bool(replays))
    for s in env.stages:
        s.judging = True
    st = env.stage
    st.force_helped = helped
    for k, v in sets.items():        # --set: stage attributes, numbers as numbers
        old = getattr(st, k)
        setattr(st, k, None if v == "none" else tuple(float(x) for x in v.split("+")) if isinstance(old, tuple) or "+" in v
                else type(old)(float(v)) if isinstance(old, (int, float)) and not isinstance(old, bool) else v)
    if not helped:   # (unhelped, the pick only labels: off, it reads the stroke nearest the policy's own; helped: the
        st.strike_pick_gap = None   # pick is the help's stroke, as training plays it)
    tags = roster.load_tags()
    rest = env.athletes[1:]
    out = []
    seeds = ladder.eval_seeds(n, b) if seed0 is None else [seed0 + 1000 * b + i for i in range(n)]
    for seed in seeds:
        real, shown = roster.random_mods(np.random.default_rng(seed), 1.0, tags, hz, wz)
        env.set_athletes([roster.size_athlete(hz, wz, real, name)] + rest, shown={0: shown})
        st.force_type = "strike"
        obs, _ = env.reset(seed=seed)
        if hasattr(st, "_helped"):
            st._helped = helped
        strokes = {}                       # (hand, stroke id) -> [t0, gap, kind]
        gaps = []                          # the pelvises' gap each step from first contact (strike_range's measure)
        while True:
            obs, r, term, trunc, info = env.step(env.drive(0, pol, obs))
            if st.tracker.t_contact > 0.0:
                d = env.data
                gaps.append(float(np.linalg.norm((d.xpos[env.me.b["pelvis"]] - d.xpos[env.opp.b["pelvis"]])[:2])))
            if st._stroke_id is not None:
                d, w, B = env.data, env.me, env.opp
                gap = float(np.linalg.norm((d.xpos[w.b["pelvis"]] - d.xpos[B.b["pelvis"]])[:2]))
                kinds = st._kinds()
                for h in (0, 1):
                    sid = st._stroke_id[h]
                    if sid is not None and (h, sid) not in strokes:
                        strokes[(h, sid)] = [float(env.t), gap, kinds[st._strike_pick[h]]]
            if term or trunc:
                break
        ev = env.strikes[0].events if env.strikes else []
        rows = []
        for h in (0, 1):
            mine = sorted([(v[0], v[1], v[2]) for (hh, _), v in strokes.items() if hh == h])
            for j, (t0, gap, kind) in enumerate(mine):
                t1 = mine[j + 1][0] if j + 1 < len(mine) else 1e9
                mine_ev = [e for e in ev if "lr".index(e["hand"]) == h and t0 - 1e-6 <= e["t0"] < t1]
                landed = any(strike_counts(e) for e in mine_ev)
                rows.append((gap, kind, landed, t0, "landed" if landed else _miss(mine_ev)))
        near = [x for x in rows if x[0] < close]
        swings = [x for x in near if x[1] == "swing"]
        if replays and swings:
            from sumo.replay import export_replay
            ok = bool(ladder.success(stage, term, trunc, info))
            note = (f"strike{' helped' if helped else ''} {name} seed {seed}: close-in swings at "
                    + ", ".join(f"{x[3]:.1f}s ({x[0]:.2f} m, {'landed' if x[2] else 'missed'})" for x in swings))
            fn = f"{name}_s{seed}_{sum(x[2] for x in swings)}of{len(swings)}_{'pass' if ok else 'fail'}.json"
            export_replay(env, env.frames, os.path.join(replays, fn),
                          {"stage": stage, "model": model, "seed": int(seed), "success": ok, "goal_shown": "strike",
                           "note": note, "swings": [[round(x[3], 2), round(x[0], 3), bool(x[2])] for x in swings]})
        out.append({"body": name, "type": "strike", "seed": int(seed),
                    "ok": float(ladder.success(stage, term, trunc, info)),
                    "strokes": len(rows), "landed": sum(x[2] for x in rows),
                    "close": len(near), "close_landed": sum(x[2] for x in near),
                    "close_swing": sum(x[1] == "swing" for x in near),
                    "close_swing_landed": sum(x[1] == "swing" and x[2] for x in near),
                    "rows": [[round(g, 3), k, bool(l), round(t, 2), why] for g, k, l, t, why in rows],
                    "contact_steps": len(gaps), "close_steps": sum(x < close for x in gaps),
                    "gap_mean": round(float(np.mean(gaps)), 3) if gaps else None,
                    "stall": float(bool(info.get("stall"))), "loss": float(bool(info.get("loss")))})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--json", required=True)
    ap.add_argument("--n", type=int, default=24, help="strike episodes per eval body")
    ap.add_argument("--close", type=float, default=0.6, help="m: a stroke started with the pelvises nearer is close in")
    ap.add_argument("--procs", type=int, default=5)
    ap.add_argument("--wrestler", default=os.environ.get("SUMO_WRESTLER") or "median")
    ap.add_argument("--replays", help="dir: save every episode with a close-in swing as a replay (note: each swing's "
                    "time, gap and outcome; name BODY_sSEED_LANDEDofSWINGS_pass|fail)")
    ap.add_argument("--helped", action="store_true", help="the hand-hold on (the help's own strokes)")
    ap.add_argument("--set", default="", help="k=v;k=v: stage attributes (swing_depth=0.4; tuples joined by +)")
    ap.add_argument("--seed0", type=int, help="seeds seed0 + 1000 x body + i in place of the gate's")
    a = ap.parse_args()
    sys.path.insert(0, ROOT)
    import sumo  # noqa: F401
    from sumo import roster
    import multiprocessing as mp
    if a.replays:
        os.makedirs(a.replays, exist_ok=True)
    jobs = [(b, name, hz, wz, a.model, a.n, a.close, a.wrestler, a.replays, a.helped, a.seed0,
             dict(kv.split("=") for kv in a.set.split(";") if kv)) for b, (name, hz, wz) in enumerate(roster.eval_bodies(1.0))]
    with mp.get_context("spawn").Pool(min(a.procs, len(jobs)), maxtasksperchild=1) as pool:
        eps = [e for part in pool.map(_body, jobs) for e in part]
    tot = lambda k: sum(e[k] for e in eps)
    summary = {"ok": round(tot("ok") / max(len(eps), 1), 4), "strokes": tot("strokes"), "landed": tot("landed"),
               "close": tot("close"), "close_landed": tot("close_landed"), "close_swing": tot("close_swing"),
               "close_time": round(tot("close_steps") / max(tot("contact_steps"), 1), 4),
               "close_swing_landed": tot("close_swing_landed"),
               "land_rate": round(tot("landed") / max(tot("strokes"), 1), 4),
               "close_rate": round(tot("close_landed") / max(tot("close"), 1), 4),
               "close_swing_share": round(tot("close_swing") / max(tot("close"), 1), 4),
               "close_swing_rate": round(tot("close_swing_landed") / max(tot("close_swing"), 1), 4),
               "close_jab_rate": round((tot("close_landed") - tot("close_swing_landed"))
                                       / max(tot("close") - tot("close_swing"), 1), 4)}
    os.makedirs(os.path.dirname(os.path.abspath(a.json)), exist_ok=True)
    with open(a.json, "w", encoding="utf-8") as f:
        json.dump({"model": a.model, "n": a.n, "close": a.close, "summary": summary, "episodes": eps}, f, indent=1)
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
