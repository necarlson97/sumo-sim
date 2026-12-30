"""Pull's success unhelped: drills_advanced's pull and pull_still episodes as the gate judges them (eval bodies, judging,
the gate's seeds, no help), one verdict each. Paired across models by body, type and seed. For pull_power's trial
(runs/ab_queue/pull_power, docs/evop.md), but any model and switches; stroke_probe.py's twin.

    .venv\\Scripts\\python.exe scripts\\pull_probe.py --model Z --json OUT [--n 20] [--procs 5]

Per episode: body, type, seed, ok (the drill's success), stall, loss, and "place": its pull by placement (sumo/pull_place.py:
per class the impulse of each hand's force on B along B's facing plus down, N s, and its peak, N), whatever the switches;
with $SUMO_PULL_POSTURE the dummy's posture and whether B went down untouched ("b_alone"), summed per posture. The switches are the environment's ($SUMO_*): the
reward's switches change nothing here but what the episode is judged on, which they don't touch."""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TYPES = ("pull", "pull_still")


def _body(a):
    b, name, hz, wz, model, n, wrestler = a
    sys.path[:0] = [os.path.join(ROOT, "scripts"), ROOT]
    import sumo  # noqa: F401
    import numpy as np
    import torch
    torch.set_num_threads(1)
    import ladder
    from sumo import roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    from sumo import pull_place as pp
    ladder.WRESTLER = wrestler
    stage = "drills_advanced"
    pol = FrozenPolicy(model)
    env = SumoEnv(stage, athletes=[roster.resolve_athlete(wrestler)])
    for s in env.stages:
        s.judging = True
    st = env.stage
    st.force_helped = False
    tags = roster.load_tags()
    rest = env.athletes[1:]
    out = []
    for typ in TYPES:
        for seed in ladder.eval_seeds(n, b):
            real, shown = roster.random_mods(np.random.default_rng(seed), 1.0, tags, hz, wz)
            env.set_athletes([roster.size_athlete(hz, wz, real, name)] + rest, shown={0: shown})
            st.force_type = typ
            obs, _ = env.reset(seed=seed)
            if hasattr(st, "_helped"):
                st._helped = False
            tally = pp.Tally()
            while True:
                obs, r, term, trunc, info = env.step(env.drive(0, pol, obs))
                F, on = pp.hand_forces(env)
                tally.add([pp.classify(env, h, on[h]) for h in (0, 1)], pp.pull_of(F, pp.fwd(env)), env.dt)
                if term or trunc:
                    break
            out.append({"body": name, "type": typ, "seed": int(seed),
                        "ok": float(ladder.success(stage, term, trunc, info)),
                        "stall": float(bool(info.get("stall"))), "loss": float(bool(info.get("loss"))),
                        "place": tally.out(), "posture": info.get("pull_posture"),
                        "b_alone": float(bool(env.fell(1)) and st.tracker.t_contact <= 0.0)})
    return out


def place_shares(eps) -> dict:
    """Each placement class's share of these episodes' pull impulse, pooled."""
    from sumo.pull_place import CLASSES
    tot = {k: sum(e["place"]["imp"][k] for e in eps if "place" in e) for k in CLASSES}
    s = sum(tot.values())
    return {k: round(v / s, 3) if s > 0 else 0.0 for k, v in tot.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--json", required=True)
    ap.add_argument("--n", type=int, default=20, help="episodes per eval body and type")
    ap.add_argument("--procs", type=int, default=5)
    ap.add_argument("--wrestler", default=os.environ.get("SUMO_WRESTLER") or "median")
    a = ap.parse_args()
    sys.path.insert(0, ROOT)
    import sumo  # noqa: F401
    from sumo import roster
    import multiprocessing as mp
    jobs = [(b, name, hz, wz, a.model, a.n, a.wrestler) for b, (name, hz, wz) in enumerate(roster.eval_bodies(1.0))]
    with mp.get_context("spawn").Pool(min(a.procs, len(jobs)), maxtasksperchild=1) as pool:
        eps = [e for part in pool.map(_body, jobs) for e in part]
    summary = {t: round(sum(e["ok"] for e in eps if e["type"] == t) / max(sum(e["type"] == t for e in eps), 1), 4)
               for t in TYPES}
    summary["ok"] = round(sum(e["ok"] for e in eps) / max(len(eps), 1), 4)
    summary["won_place"] = place_shares([e for e in eps if e["ok"]])
    summary["all_place"] = place_shares(eps)
    poses = sorted({e["posture"] for e in eps if e.get("posture")})
    if poses:            # ($SUMO_PULL_POSTURE: per posture, success, B down untouched, and the wins' placements)
        summary["by_posture"] = {
            p: {"n": len(pe), "ok": round(sum(e["ok"] for e in pe) / len(pe), 4),
                "b_alone": round(sum(e["b_alone"] for e in pe) / len(pe), 4),
                "won_place": place_shares([e for e in pe if e["ok"]])}
            for p in poses for pe in [[e for e in eps if e.get("posture") == p]]}
    os.makedirs(os.path.dirname(os.path.abspath(a.json)), exist_ok=True)
    with open(a.json, "w", encoding="utf-8") as f:
        json.dump({"model": a.model, "n": a.n, "summary": summary, "episodes": eps}, f, indent=1)
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
