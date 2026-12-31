"""Strike per body: why each eval body's drills_advanced strike episodes fail, as the gate plays them (eval bodies,
judging, the gate's seeds, unhelped unless --helped). Every open-hand contact wrestler A makes (strikes.StrikeTracker
events) is checked against the counted-blow rule (strategies.strike_counts: an open hand, on the head, trunk or upper
arms but not the mawashi, travel >= STRIKE_TRAVEL, arm_smack >= STRIKE_HIT) one test at a time, so a body's failures
split into:

    reach    no open-hand contact on a target region at all
    travel   target contacts strong enough, but too few wound up STRIKE_TRAVEL (no room to wind up within reach)
    force    target contacts wound up, but too few reached STRIKE_HIT (not enough behind the hand)
    both     too few pass either test alone
    other    STRIKE_WIN_BLOWS counted blows and still failed (A fell, B went over first, the clock, ...: see the
             episode's `end`)
(force is checked first: wound-up contacts enough but too weak counts as force even if strong ones were enough too)

Per body it also prints the size of what is behind a blow (A's mass, arm mass and length; B's mass), each contact's
arm_smack / arm_speed / travel quantiles, the pelvises' gap and how far out the arm was (shoulder to contact over arm
length) at contact, and what the counted-blow rule would give at other thresholds (`--hits`), so a body-relative
threshold can be judged before any trial.

    .venv\\Scripts\\python.exe scripts\\strike_bodies.py --model Z --json OUT [--n 24] [--procs 5] [--helped]
        [--seed0 S] [--bodies tiny,median] [--hits 150,200,300]

The switches are the environment's ($SUMO_*). Runs at below-normal priority (importing sumo under game mode, or
started so), beside the ladder."""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _q(xs, ps=(0.25, 0.5, 0.75, 0.9)):
    import numpy as np
    return [round(float(np.quantile(xs, p)), 3) for p in ps] if len(xs) else None


def _body(a):
    b, name, hz, wz, model, n, wrestler, helped, seed0 = a
    sys.path[:0] = [os.path.join(ROOT, "scripts"), ROOT]
    import sumo  # noqa: F401
    import numpy as np
    import torch
    torch.set_num_threads(1)
    import ladder
    from sumo import roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    from sumo import strategies as S
    from sumo.recover import xcom, support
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
    st.force_helped = helped
    tags = roster.load_tags()
    rest = env.athletes[1:]
    out = []
    seeds = ladder.eval_seeds(n, b) if seed0 is None else [seed0 + 1000 * b + i for i in range(n)]
    m = None
    for seed in seeds:
        real, shown = roster.random_mods(np.random.default_rng(seed), 1.0, tags, hz, wz)
        env.set_athletes([roster.size_athlete(hz, wz, real, name)] + rest, shown={0: shown})
        st.force_type = "strike"
        obs, _ = env.reset(seed=seed)
        if hasattr(st, "_helped"):
            st._helped = helped
        md, d, w, B = env.model, env.data, env.me, env.opp
        ua = [md.body(w.p + f"upper_arm_{s}").id for s in "lr"]
        fa = [w.b["forearm_l"], w.b["forearm_r"]]
        hs = [w.site["hand_l"], w.site["hand_r"]]
        if m is None:     # (the body is the same every seed: its size, once)
            arm_len = [float(np.linalg.norm(d.xpos[ua[h]] - d.xpos[fa[h]]) + np.linalg.norm(d.xpos[fa[h]] - d.site_xpos[hs[h]]))
                       for h in (0, 1)]
            m = {"a_mass": round(float(md.body_subtreemass[md.body(w.p + "pelvis").id]), 1),
                 "a_arm_mass": round(float(md.body_subtreemass[ua[0]]), 2),
                 "a_arm_len": round(float(np.mean(arm_len)), 3),
                 "b_mass": round(float(md.body_subtreemass[md.body(B.p + "pelvis").id]), 1)}
        a_pel0 = float(d.xpos[w.b["pelvis"]][2])
        track = []          # (t, shoulder l, shoulder r, pelvis gap)
        bal = []            # per step: (t, touched, own support share, capture point past the feet's front edge toward
        a_low = a_pel0      #   B (m), chest lean toward B (sin), pelvis height share)
        t_down = None
        weight = float(md.body_subtreemass[md.body(w.p + "pelvis").id]) * 9.81
        feet = set(int(g) for g in w.foot_geoms)
        while True:
            obs, r, term, trunc, info = env.step(env.drive(0, pol, obs))
            gap = float(np.linalg.norm((d.xpos[w.b["pelvis"]] - d.xpos[B.b["pelvis"]])[:2]))
            track.append((float(d.time), d.xpos[ua[0]].copy(), d.xpos[ua[1]].copy(), gap))
            z = float(d.xpos[w.b["pelvis"]][2])
            a_low = min(a_low, z)
            if t_down is None and z < 0.6 * a_pel0:
                t_down = float(d.time)
            u = (d.xpos[B.b["pelvis"]] - d.xpos[w.b["pelvis"]])[:2]
            u = u / max(float(np.linalg.norm(u)), 1e-6)
            keep = (d.subtree_linvel.copy(), d.subtree_angmom.copy())   # (xcom refreshes these: leave the episode as
            xc = xcom(env, w)                                            #  the gate plays it)
            d.subtree_linvel[:], d.subtree_angmom[:] = keep
            _, corners = support(env, w, xc["feet"])
            cp = float((xc["x"] - xc["centre"]) @ u) - max(float((c - xc["centre"]) @ u) for c in corners)
            own = S.ground_force(env, feet) / weight
            lean = float(d.xmat[w.b["chest"]].reshape(3, 3)[:2, 2] @ u)     # chest's up axis tipped toward B (+) / back (-)
            touched = getattr(st.tracker, "t_first_touch", None) is not None
            yaw = w.heading(d)[2]
            f = np.array([np.cos(yaw), np.sin(yaw)])                       # my own forward
            face = float(f @ u)                                             # B ahead (+1) / behind (-1)
            cp_f = float((xc["x"] - xc["centre"]) @ f)                      # capture point ahead of my feet (+) / behind
            lean_f = float(d.xmat[w.b["chest"]].reshape(3, 3)[:2, 2] @ f)    # chest tipped forward (+) / back (-)
            bal.append((float(d.time), touched, own, cp, lean, z / a_pel0, face, cp_f, lean_f, gap, float(xc["k"])))
            if term or trunc:
                break
        ts = np.array([x[0] for x in track])
        bt = np.array([x[0] for x in bal])
        ev = env.strikes[0].events if env.strikes else []
        rows = []
        for e in ev:
            if e["fist"]:
                continue
            target = (e["region"] in ("head", "torso") or e.get("part") in S.STRIKE_ARMS) and e.get("part") != "mawashi"
            j = int(min(np.searchsorted(ts, e["t0"]), len(ts) - 1))
            h = "lr".index(e["hand"])
            ext = float(np.linalg.norm(np.asarray(e["at"]) - track[j][1 + h])) / m["a_arm_len"]
            k = int(min(np.searchsorted(bt, e["t0"]), len(bt) - 1))
            rows.append({"t": e["t0"], "hand": e["hand"], "target": bool(target), "part": e.get("part"),
                         "own": round(bal[k][2], 3), "cp": round(bal[k][3], 3), "lean": round(bal[k][4], 3),
                         "xk": round(bal[k][10], 3),
                         "arm_smack": float(e["arm_smack"]), "peak": float(e["peak"]), "arm_speed": float(e["arm_speed"]),
                         "travel": float(e.get("travel", e.get("draw", 0.0))), "gap": round(track[j][3], 3),
                         "ext": round(ext, 3), "counted": bool(S.strike_counts(e))})
        tg = [x for x in rows if x["target"]]
        nf = sum(x["arm_smack"] >= S.STRIKE_HIT for x in tg)
        nt = sum(x["travel"] >= S.STRIKE_TRAVEL for x in tg)
        nc = sum(x["counted"] for x in rows)
        ok = bool(ladder.success(stage, term, trunc, info))
        K = S.STRIKE_WIN_BLOWS
        if ok:
            why = "pass"
        elif not tg:
            why = "reach"
        elif nc >= K:
            why = "other"
        elif nt >= K:
            why = "force"
        elif nf >= K:
            why = "travel"
        else:
            why = "both"
        end = {k: v for k, v in info.items() if isinstance(v, (bool, np.bool_)) and v}
        post = [x for x in bal if x[1] and (t_down is None or x[0] < t_down)]   # after first touch, before A went down
        pre_down = [x for x in bal if t_down is not None and t_down - 0.5 <= x[0] < t_down]
        bstat = {"t_down": t_down, "post_s": round(len(post) * env.dt, 2),
                 "post_own": [round(x[2], 3) for x in post][::5], "post_cp": [round(x[3], 3) for x in post][::5],
                 "post_lean": [round(x[4], 3) for x in post][::5], "post_xk": [round(x[10], 3) for x in post][::5],
                 "pre_down": None if not pre_down else {k: round(float(np.mean([x[i] for x in pre_down])), 3) for k, i in
                                                        (("own", 2), ("cp", 3), ("lean", 4), ("face", 6), ("cp_f", 7),
                                                         ("lean_f", 8), ("gap", 9), ("xk", 10))}}
        out.append({"body": name, "seed": int(seed), "ok": ok, "why": why, "counted": nc, "target": len(tg),
                    "force_ok": nf, "travel_ok": nt, "a_drop": round(1.0 - a_low / a_pel0, 3),
                    "t_end": round(float(env.t), 2), "end": sorted(end), "rows": rows, **bstat, **m})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--json", required=True)
    ap.add_argument("--n", type=int, default=24, help="strike episodes per eval body")
    ap.add_argument("--procs", type=int, default=5)
    ap.add_argument("--wrestler", default=os.environ.get("SUMO_WRESTLER") or "median")
    ap.add_argument("--helped", action="store_true", help="the hand-hold on (the help's own strokes: the ceiling)")
    ap.add_argument("--seed0", type=int, help="seeds seed0 + 1000 x body + i in place of the gate's")
    ap.add_argument("--bodies", help="comma list of eval bodies (default all five)")
    ap.add_argument("--hits", default="150,200,250,300", help="N: thresholds to re-count blows at")
    a = ap.parse_args()
    sys.path.insert(0, ROOT)
    import sumo  # noqa: F401
    import numpy as np
    from sumo import roster
    from sumo import strategies as S
    import multiprocessing as mp
    keep = set(a.bodies.split(",")) if a.bodies else None
    jobs = [(b, name, hz, wz, a.model, a.n, a.wrestler, a.helped, a.seed0)
            for b, (name, hz, wz) in enumerate(roster.eval_bodies(1.0)) if keep is None or name in keep]
    with mp.get_context("spawn").Pool(min(a.procs, len(jobs)), maxtasksperchild=1) as pool:
        eps = [e for part in pool.map(_body, jobs) for e in part]
    hits = [float(x) for x in a.hits.split(",")]
    summary = {}
    for name in dict.fromkeys(e["body"] for e in eps):
        E = [e for e in eps if e["body"] == name]
        R = [x for e in E for x in e["rows"]]
        T = [x for x in R if x["target"]]
        W = [x for x in T if x["travel"] >= S.STRIKE_TRAVEL]
        why = {k: sum(e["why"] == k for e in E) for k in ("pass", "reach", "travel", "force", "both", "other")}
        recount = {}
        for th in hits:       # episodes with STRIKE_WIN_BLOWS blows counted at this threshold (travel as now)
            recount[str(int(th))] = sum(sum(x["travel"] >= S.STRIKE_TRAVEL and x["arm_smack"] >= th for x in e["rows"]
                                            if x["target"]) >= S.STRIKE_WIN_BLOWS for e in E)
        summary[name] = {
            "n": len(E), "ok": round(sum(e["ok"] for e in E) / len(E), 3), "why": why,
            **{k: E[0][k] for k in ("a_mass", "a_arm_mass", "a_arm_len", "b_mass")},
            "contacts_per_ep": round(len(R) / len(E), 2), "target_per_ep": round(len(T) / len(E), 2),
            "counted_per_ep": round(sum(e["counted"] for e in E) / len(E), 2),
            "travel_ok_share": round(len(W) / max(len(T), 1), 3),
            "force_ok_share": round(sum(x["arm_smack"] >= S.STRIKE_HIT for x in T) / max(len(T), 1), 3),
            "force_ok_given_travel": round(sum(x["arm_smack"] >= S.STRIKE_HIT for x in W) / max(len(W), 1), 3),
            "arm_smack_q": _q([x["arm_smack"] for x in T]), "arm_smack_wound_q": _q([x["arm_smack"] for x in W]),
            "peak_wound_q": _q([x["peak"] for x in W]), "arm_speed_wound_q": _q([x["arm_speed"] for x in W]),
            "travel_q": _q([x["travel"] for x in T]), "gap_q": _q([x["gap"] for x in T]), "ext_q": _q([x["ext"] for x in T]),
            "a_drop_q": _q([e["a_drop"] for e in E]),
            # balance: at each target contact, and every 5th step after first touch until A went down
            "own_at_blow_q": _q([x["own"] for x in T]), "cp_at_blow_q": _q([x["cp"] for x in T]),
            "lean_at_blow_q": _q([x["lean"] for x in T]),
            "own_at_counted_q": _q([x["own"] for x in T if x["counted"]]),
            "post_own_q": _q([v for e in E for v in e["post_own"]]), "post_cp_q": _q([v for e in E for v in e["post_cp"]]),
            "post_lean_q": _q([v for e in E for v in e["post_lean"]]),
            "xk_at_blow_q": _q([x["xk"] for x in T]), "xk_at_counted_q": _q([x["xk"] for x in T if x["counted"]]),
            "post_xk_q": _q([v for e in E for v in e["post_xk"]]),
            "post_xk_gt": {str(th): round(float(np.mean([v > th for e in E for v in e["post_xk"]] or [0])), 3)
                           for th in (0.0, 0.1, 0.2, 0.3)},
            "post_own_lt_0.8": round(float(np.mean([v < 0.8 for e in E for v in e["post_own"]] or [0])), 3),
            "post_cp_gt_0.05": round(float(np.mean([v > 0.05 for e in E for v in e["post_cp"]] or [0])), 3),
            "went_down": sum(e["t_down"] is not None for e in E),
            "pre_down": {k: _q([e["pre_down"][k] for e in E if e["pre_down"]], (0.25, 0.5, 0.75))
                         for k in ("own", "cp", "lean", "face", "cp_f", "lean_f", "gap", "xk")},
            "episodes_3_blows_at": recount,
            "ends": {k: sum(k in e["end"] for e in E) for k in sorted({k for e in E for k in e["end"]})},
        }
    os.makedirs(os.path.dirname(os.path.abspath(a.json)), exist_ok=True)
    with open(a.json, "w", encoding="utf-8") as f:
        json.dump({"model": a.model, "n": a.n, "helped": a.helped, "summary": summary, "episodes": eps}, f, indent=1)
    for name, s in summary.items():
        print(name, json.dumps(s))


if __name__ == "__main__":
    main()
