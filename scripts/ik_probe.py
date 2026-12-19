"""Hand IK: how far wrestler A's arm IK leaves each hand from its target, in drills_advanced's strike and push
episodes, unhelped, as the gate judges them (eval bodies, judging, the gate's seeds). For the IK error cap's A/B
(`$SUMO_IK_CAP`, wrestler.IK_CAP; runs/ab_queue/ik_cap), but any model and switches.

    .venv\\Scripts\\python.exe scripts\\ik_probe.py --model Z --json OUT [--n 12] [--types strike,push] [--procs 5]

Per episode (paired across models by body, type and seed): ok (the drill's success), ik (m: the IK's own miss, each
hand's planned target vs where the plan's joint angles put that hand, median over the episode's steps past 0.8 s and
both hands), reach (m: the planned target vs the real hand in the heading frame, the same median), wound (open blows
on B's head, trunk or upper arms of at least STRIKE_STALL_MIN wound up STRIKE_TRAVEL: what keeps strike's stall clock
going), stall (ended by strike's stall), loss (A lost: fell, out or stalled). The switches are the environment's
($SUMO_*), as the A/B queue sets them per row."""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _body(a):
    b, name, hz, wz, model, n, types, wrestler = a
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
    from sumo.strategies import STRIKE_STALL_MIN, STRIKE_TRAVEL, STRIKE_ARMS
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
    kinds = [types[i % len(types)] for i in range(n * len(types))]
    out = []
    for seed, kind in zip(ladder.eval_seeds(len(kinds), b), kinds):
        real, shown = roster.random_mods(np.random.default_rng(seed), 1.0, tags, hz, wz)
        env.set_athletes([roster.size_athlete(hz, wz, real, name)] + rest, shown={0: shown})
        st.force_type = kind
        obs, _ = env.reset(seed=seed)
        if hasattr(st, "_helped"):
            st._helped = False
        m, w = env.model, env.me
        hands = [w.site["hand_l"], w.site["hand_r"]]
        ik_miss, reach = [], []
        while True:
            obs, r, term, trunc, info = env.step(env.drive(0, pol, obs))
            if env.t > 0.8:
                d, ik = env.data, w._ik
                ik.qpos[w.qadr] = w.q_des
                if w.g_qadr is not None:
                    ik.qpos[w.g_qadr] = w.girdle_des
                mujoco.mj_kinematics(m, ik)
                tgt = w.targets_local[:2]
                ik_miss += list(np.linalg.norm(tgt - ik.site_xpos[hands], axis=1))
                o, Rh, _ = w.heading(d)
                reach += list(np.linalg.norm(tgt - (d.site_xpos[hands] - o) @ Rh, axis=1))
            if term or trunc:
                break
        wound = 0
        if env.strikes:
            for s in env.strikes[0].events:
                target = ((s["region"] in ("head", "torso") or s.get("part") in STRIKE_ARMS) and s.get("part") != "mawashi")
                if (not s["fist"] and target and float(s.get("arm_smack", s["smack"])) >= STRIKE_STALL_MIN
                        and float(s.get("travel", s.get("draw", 0.0))) >= STRIKE_TRAVEL):
                    wound += 1
        out.append({"body": name, "type": kind, "seed": int(seed), "ok": float(ladder.success(stage, term, trunc, info)),
                    "ik": round(float(np.median(ik_miss)) if ik_miss else 0.0, 4),
                    "reach": round(float(np.median(reach)) if reach else 0.0, 4),
                    "wound": wound, "stall": float(bool(info.get("stall"))), "loss": float(bool(info.get("loss")))})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--json", required=True)
    ap.add_argument("--n", type=int, default=12, help="episodes per type per eval body")
    ap.add_argument("--types", default="strike,push")
    ap.add_argument("--procs", type=int, default=5)
    ap.add_argument("--wrestler", default=os.environ.get("SUMO_WRESTLER") or "median")
    a = ap.parse_args()
    sys.path.insert(0, ROOT)
    import sumo  # noqa: F401
    from sumo import roster
    import multiprocessing as mp
    types = a.types.split(",")
    jobs = [(b, name, hz, wz, a.model, a.n, types, a.wrestler) for b, (name, hz, wz) in enumerate(roster.eval_bodies(1.0))]
    with mp.get_context("spawn").Pool(min(a.procs, len(jobs)), maxtasksperchild=1) as pool:
        eps = [e for part in pool.map(_body, jobs) for e in part]
    keys = ("ok", "ik", "reach", "wound", "stall", "loss")
    summary = {k: round(sum(e[k] for e in eps) / max(len(eps), 1), 4) for k in keys}
    by = {}
    for e in eps:
        by.setdefault(e["type"], []).append(e)
    summary["by"] = {t: {k: round(sum(e[k] for e in v) / len(v), 4) for k in keys} for t, v in sorted(by.items())}
    os.makedirs(os.path.dirname(os.path.abspath(a.json)), exist_ok=True)
    with open(a.json, "w", encoding="utf-8") as f:
        json.dump({"model": a.model, "types": types, "n": a.n, "summary": summary, "episodes": eps}, f, indent=1)
    print(json.dumps({k: summary[k] for k in keys}))


if __name__ == "__main__":
    main()
