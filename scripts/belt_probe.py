"""Belt reach: how soon and how long wrestler A's hands hold B's mawashi in drills_advanced's belt and lift
episodes, unhelped, as the gate judges them (eval bodies, judging, the gate's seeds). For the new body's
behaviour A/B (runs/ab_queue/new_body: flesh-density girth, long arms, girdle), but any model and switches.

    .venv\\Scripts\\python.exe scripts\\belt_probe.py --model Z --json OUT [--n 24] [--types belt,lift] [--procs 5]

Per episode (paired across models by body, type and seed): ok (the drill's success), ever (a hand held the belt
at some step), t_belt (s to the first hold; the episode's length if never), share (steps with a hand on the
belt), both (steps with both), flesh (hand-steps holding B anywhere but the belt, of both hands'), released (holds off
the belt the hand let go of itself, its grip under the release threshold, not slipped or torn), regrip (of those,
ones the same hand then moved to the belt), press (N: A's own arms pressing on A's own trunk, mean over steps). The
switches are the environment's ($SUMO_*), as the A/B queue sets them per row.

`--record DIR` writes each episode's replay to DIR (`<body>_<type>_s<seed>_<pass|fail>.json`, meta "note" its
belt numbers, for the replay grid); `--only body:type:seed,...` plays just those episodes (the same draw as in
the full probe, so a pair of models' flipped episodes can be seen side by side)."""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _body(a):
    b, name, hz, wz, model, n, types, wrestler, *rest = a
    record, only = rest if rest else (None, None)
    sys.path[:0] = [os.path.join(ROOT, "scripts"), ROOT]
    import sumo  # noqa: F401
    import numpy as np
    import mujoco
    import torch
    torch.set_num_threads(1)
    import ladder
    from sumo import roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    ladder.WRESTLER = wrestler
    stage = "drills_advanced"
    pol = FrozenPolicy(model)
    env = SumoEnv(stage, athletes=[roster.resolve_athlete(wrestler)], record=bool(record))
    for s in env.stages:
        s.judging = True
    st = env.stage
    st.force_helped = False
    tags = roster.load_tags()
    rest = env.athletes[1:]
    kinds = [types[i % len(types)] for i in range(n * len(types))]
    out = []
    f6 = np.zeros(6)
    for i, (seed, kind) in enumerate(zip(ladder.eval_seeds(len(kinds), b), kinds)):
        if only is not None and (name, kind, int(seed)) not in only:
            continue
        real, shown = roster.random_mods(np.random.default_rng(seed), 1.0, tags, hz, wz)
        env.set_athletes([roster.size_athlete(hz, wz, real, name)] + rest, shown={0: shown})
        st.force_type = kind
        obs, _ = env.reset(seed=seed)
        if hasattr(st, "_helped"):
            st._helped = False
        m = env.model
        arm = {m.geom(f"a_{g}_{s}").id for g in ("upper_arm", "forearm", "hand") for s in "lr"}
        trunk = {m.geom(f"a_{g}").id for g in ("abdomen", "mawashi", "chest")}
        belt = int(m.geom_bodyid[env.opp.mawashi_geom])
        steps = on = both = flesh = released = regrip = 0
        was = [-1, -1]
        let = [False, False]
        t_first = None
        press = 0.0
        while True:
            obs, r, term, trunc, info = env.step(env.drive(0, pol, obs))
            d = env.data
            held = [g.active and g.body == belt for g in env.me.grips[:2]]
            steps += 1
            on += any(held)
            both += all(held)
            flesh += sum(g.active and g.body != belt for g in env.me.grips[:2])
            for h, g in enumerate(env.me.grips[:2]):
                if was[h] >= 0 and was[h] != belt and not g.active and g.ended == "release":
                    released += 1
                    let[h] = True
                if let[h] and g.active and g.body == belt:
                    regrip += 1
                    let[h] = False
                was[h] = g.body if g.active else -1
            if any(held) and t_first is None:
                t_first = env.t
            for c in range(d.ncon):
                g1, g2 = d.contact[c].geom1, d.contact[c].geom2
                if (g1 in arm and g2 in trunk) or (g2 in arm and g1 in trunk):
                    mujoco.mj_contactForce(m, d, c, f6)
                    press += abs(f6[0])
            if term or trunc:
                break
        out.append({"body": name, "type": kind, "seed": int(seed), "ok": float(ladder.success(stage, term, trunc, info)),
                    "ever": float(t_first is not None), "t_belt": round(t_first if t_first is not None else env.t, 3),
                    "share": round(on / steps, 4), "both": round(both / steps, 4),
                    "flesh": round(flesh / (2 * steps), 4), "press": round(press / steps, 2),
                    "released": released, "regrip": regrip,
                    "helped": bool(getattr(st, "_helped", False))})
        if record:
            from sumo.replay import export_replay
            e = out[-1]
            ok = bool(e["ok"])
            meta = {"stage": stage, "model": model, "seed": int(seed), "success": ok, "goal_shown": kind,
                    "note": (f"{name} {kind} seed {seed}: belt " + (f"at {e['t_belt']:.2f} s, share {e['share']:.2f}"
                             if e["ever"] else "never") + f", flesh {e['flesh']:.2f}, press {e['press']:.0f} N")}
            export_replay(env, env.frames, os.path.join(record, f"{name}_{kind}_s{seed}_{'pass' if ok else 'fail'}.json"),
                          meta)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--json", required=True)
    ap.add_argument("--n", type=int, default=24, help="episodes per type per eval body")
    ap.add_argument("--types", default="belt,lift")
    ap.add_argument("--procs", type=int, default=5)
    ap.add_argument("--wrestler", default=os.environ.get("SUMO_WRESTLER") or "median")
    ap.add_argument("--record", default=None, help="write each episode's replay to this folder")
    ap.add_argument("--only", default="", help="body:type:seed,... plays only these episodes")
    a = ap.parse_args()
    sys.path.insert(0, ROOT)
    import sumo  # noqa: F401
    from sumo import roster
    import multiprocessing as mp
    types = a.types.split(",")
    only = {(o.split(":")[0], o.split(":")[1], int(o.split(":")[2])) for o in a.only.split(",") if o} or None
    if a.record:
        os.makedirs(a.record, exist_ok=True)
    jobs = [(b, name, hz, wz, a.model, a.n, types, a.wrestler, a.record, only)
            for b, (name, hz, wz) in enumerate(roster.eval_bodies(1.0)) if only is None or name in {o[0] for o in only}]
    with mp.get_context("spawn").Pool(min(a.procs, len(jobs)), maxtasksperchild=1) as pool:
        eps = [e for part in pool.map(_body, jobs) for e in part]
    keys = ("ok", "ever", "t_belt", "share", "both", "flesh", "press", "released", "regrip")
    summary = {k: round(sum(e[k] for e in eps) / max(len(eps), 1), 4) for k in keys}
    by = {}
    for e in eps:
        by.setdefault(f"{e['body']}:{e['type']}", []).append(e)
    summary["by"] = {s: {k: round(sum(e[k] for e in v) / len(v), 4) for k in keys} for s, v in sorted(by.items())}
    os.makedirs(os.path.dirname(os.path.abspath(a.json)), exist_ok=True)
    with open(a.json, "w", encoding="utf-8") as f:
        json.dump({"model": a.model, "types": types, "n": a.n, "summary": summary, "episodes": eps}, f, indent=1)
    print(json.dumps({k: summary[k] for k in keys}))


if __name__ == "__main__":
    main()
