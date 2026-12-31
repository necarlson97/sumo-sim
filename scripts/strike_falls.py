"""Strike falls: what happens in the seconds before wrestler A goes down in drills_advanced's strike episodes, as the
gate plays them (eval bodies, judging, the gate's seeds, unhelped), and whether variants of the dummy change it, on the
same seeds. Per step it keeps the brace's window (Drills._strike_brace_window), the anchor's push on B (Drills._anchor's
spring, worked out again), B's push on A along the line between them (every A-B contact's force, + pushing A away
from B), A's and B's speed along it (+ away from the other), A's extrapolated CoM past its feet (recover.xcom_k, x leg
length) and in A's own frame (cp_f, + ahead), A's chest lean (+ forward), the feet's share of A's weight and the
counted blows so far. A fall is A's pelvis under 0.6 of its start.

Variants (--variant, several by comma; each a full pass over the same seeds):
    base     as the gate plays it
    scaled   the brace's and anchor's strength and caps x (A's mass / B's mass), when A is the lighter
    light    B's weight lightened to A's (an upward force on each of B's bodies, as lift's `lift_b_weight`;
             B's inertia unchanged)
    nobrace  no brace or anchor (B as it was before 2026-12-13)

    .venv\\Scripts\\python.exe scripts\\strike_falls.py --model Z --json OUT [--bodies tiny] [--n 24] [--variant base,scaled]
        [--procs 5] [--trace 2.0]"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _job(a):
    b, name, hz, wz, model, n, wrestler, variant, trace = a
    sys.path[:0] = [os.path.join(ROOT, "scripts"), ROOT]
    import sumo  # noqa: F401
    import mujoco
    import numpy as np
    import torch
    torch.set_num_threads(1)
    import ladder
    from sumo import roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    from sumo.recover import xcom
    from sumo import strategies as S
    try:
        import psutil
        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    except Exception:
        pass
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
    base = {k: getattr(st, k) for k in ("strike_brace", "strike_anchor", "strike_anchor_max", "strike_brace_max")}
    if variant == "light":
        perturb = st.perturb

        def perturb_light(env_, dt):
            perturb(env_, dt)
            if st.ep_type == "strike":
                st._lighten(env_)
        st.perturb = perturb_light
    out = []
    for seed in ladder.eval_seeds(n, b):
        real, shown = roster.random_mods(np.random.default_rng(seed), 1.0, tags, hz, wz)
        env.set_athletes([roster.size_athlete(hz, wz, real, name)] + rest, shown={0: shown})
        st.force_type = "strike"
        obs, _ = env.reset(seed=seed)
        if hasattr(st, "_helped"):
            st._helped = False
        md, d, w, B = env.model, env.data, env.me, env.opp
        ma = float(md.body_subtreemass[md.body(w.p + "pelvis").id])
        mb = float(md.body_subtreemass[md.body(B.p + "pelvis").id])
        r = min(1.0, ma / mb)
        for k, v in base.items():
            setattr(st, k, v)
        if variant == "scaled":
            st.strike_brace = base["strike_brace"] * r
            st.strike_anchor_max = base["strike_anchor_max"] * r
        elif variant == "nobrace":
            st.strike_brace = 0.0
        st.lift_b_weight = r if variant == "light" else 1.0
        a_geoms = set(np.flatnonzero(np.isin(md.geom_bodyid, list(w.body_ids))).tolist())
        b_geoms = set(np.flatnonzero(np.isin(md.geom_bodyid, list(B.body_ids))).tolist())
        feet = set(int(g) for g in w.foot_geoms)
        z0 = float(d.xpos[w.b["pelvis"]][2])
        f6 = np.zeros(6)
        rows, t_down = [], None
        while True:
            obs, rew, term, trunc, info = env.step(env.drive(0, pol, obs))
            u = (d.xpos[B.b["pelvis"]] - d.xpos[w.b["pelvis"]])[:2]
            gap = float(np.linalg.norm(u))
            u = u / max(gap, 1e-6)
            push = 0.0                    # B's contact force on A, along -u (+: pushing A away from B)
            for ci in range(d.ncon):
                g1, g2 = int(d.contact.geom1[ci]), int(d.contact.geom2[ci])
                if (g1 in a_geoms and g2 in b_geoms) or (g2 in a_geoms and g1 in b_geoms):
                    mujoco.mj_contactForce(md, d, ci, f6)
                    f = d.contact.frame[ci].reshape(3, 3).T @ f6[:3]     # on geom2, from geom1
                    on_a = f if g2 in a_geoms else -f
                    push += float(on_a[:2] @ -u)
            k = st._strike_brace_window(env) * st.strike_brace if st.ep_type == "strike" else 0.0
            anchor = 0.0
            if k > 0.0 and st._anchor_at is not None:
                pel = B.b["pelvis"]
                off = d.xipos[pel][:2] - st._anchor_at
                dist = float(np.linalg.norm(off))
                if dist > st.strike_anchor_slack:
                    uu = off / dist
                    mg = B.body.mass * 9.81
                    v = d.subtree_linvel[pel][:2]
                    anchor = min(k * st.strike_anchor * mg * ((dist - st.strike_anchor_slack) + st.lift_brace_damp
                                                              * max(float(v @ uu), 0.0)), st.strike_anchor_max * mg)
            xc = xcom(env, w)
            yaw = w.heading(d)[2]
            fw = np.array([np.cos(yaw), np.sin(yaw)])
            z = float(d.xpos[w.b["pelvis"]][2])
            if t_down is None and z < 0.6 * z0:
                t_down = float(d.time)
            rows.append([round(float(d.time), 2), round(k, 2), round(anchor / (ma * 9.81), 2), round(push / (ma * 9.81), 2),
                         round(-float(d.subtree_linvel[w.b["pelvis"]][:2] @ u), 2),
                         round(float(d.subtree_linvel[B.b["pelvis"]][:2] @ u), 2),
                         round(float(xc["k"]), 2), round(float((xc["x"] - xc["centre"]) @ fw), 2),
                         round(float(d.xmat[w.b["chest"]].reshape(3, 3)[:2, 2] @ fw), 2),
                         round(float(fw @ u), 2), round(S.ground_force(env, feet) / (ma * 9.81), 2),
                         len(getattr(st.tracker, "_hits", ())), round(gap, 2), round(z / z0, 2)])
            if term or trunc:
                break
        ok = bool(ladder.success(stage, term, trunc, info))
        keep = [x for x in rows if t_down is not None and t_down - trace <= x[0] <= t_down + 0.2][::5]
        R = np.array([x[1:] for x in rows])
        out.append({"body": name, "variant": variant, "seed": int(seed), "ok": ok, "t_down": t_down,
                    "t_end": rows[-1][0], "hits": rows[-1][11], "a_mass": round(ma, 1), "b_mass": round(mb, 1),
                    "peak_anchor": float(R[:, 1].max()), "peak_push": float(R[:, 2].max()),
                    "trace": keep})
    return out


COLS = ["t", "brace", "anchor/Wa", "push/Wa", "a_away", "b_away", "xk", "cp_f", "lean_f", "face", "own", "hits", "gap", "z"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--json", required=True)
    ap.add_argument("--n", type=int, default=24)
    ap.add_argument("--bodies", default="tiny")
    ap.add_argument("--variant", default="base")
    ap.add_argument("--procs", type=int, default=5)
    ap.add_argument("--trace", type=float, default=2.0, help="s before each fall kept (every 5th step)")
    ap.add_argument("--wrestler", default=os.environ.get("SUMO_WRESTLER") or "median")
    a = ap.parse_args()
    sys.path.insert(0, ROOT)
    import sumo  # noqa: F401
    from sumo import roster
    import multiprocessing as mp
    keep = set(a.bodies.split(","))
    jobs = [(b, name, hz, wz, a.model, a.n, a.wrestler, v, a.trace)
            for v in a.variant.split(",") for b, (name, hz, wz) in enumerate(roster.eval_bodies(1.0)) if name in keep]
    with mp.get_context("spawn").Pool(min(a.procs, len(jobs)), maxtasksperchild=1) as pool:
        eps = [e for part in pool.map(_job, jobs) for e in part]
    summary = {}
    for e in eps:
        s = summary.setdefault(f"{e['body']}/{e['variant']}", {"n": 0, "ok": 0, "down": 0})
        s["n"] += 1
        s["ok"] += e["ok"]
        s["down"] += e["t_down"] is not None
    os.makedirs(os.path.dirname(os.path.abspath(a.json)), exist_ok=True)
    with open(a.json, "w", encoding="utf-8") as f:
        json.dump({"model": a.model, "cols": COLS, "summary": summary, "episodes": eps}, f, indent=1)
    for k, s in summary.items():
        print(k, json.dumps(s))


if __name__ == "__main__":
    main()
