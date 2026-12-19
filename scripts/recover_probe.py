r"""Recoverability probe: which balance measures predict whether the policy recovers from a lift state?

Lift episodes are played (the policy alone, or the policy on its legs under a lift_hybrid.py plan), on
past the stage's ending (env.play_on) for PLAY_ON s so the moments after B lands are in. Every EVERY
steps while A holds B's belt (or within AFTER s of letting go / of the ending), a state is kept:
its features (below) and two labels, each "A still up HORIZON s later" (nothing but the feet on the clay):
  carry    what really followed: the same run carrying on (plan and policy as they were)
  release  a branch off the state's snapshot: A's grips forced open, the policy alone on everything
Then `--fit` scores each feature (AUC, best single threshold) and small logistic fits for both labels.

Features (A's own and the pair's; the pair weights B by the weight they bear on A, lift_b_weight
less what their feet carry):
  cp_out / pair_cp_out   capture point's signed distance outside A's support polygon (m; < 0 inside):
                         the hull of both soles' corners, the feet bearing load or not
  cp_fwd / pair_cp_fwd   the same along A -> B past the polygon's front edge (m)
  cp_side                sideways outside the polygon (m, >= 0)
  com_h                  A's centre of mass height / its standing value; com_vz, com_vh (m/s)
  lean                   A's trunk from upright (deg); lean_fwd: toward B (deg, signed)
  feet_load              A's feet's ground force / A's weight; planted: nothing else of A on the clay
  b_borne                B's weight on A / A's weight (their weight less their ground force, both lightened)
  b_air, b_tip           B off the clay; B's trunk from upright (deg)

  .venv\Scripts\python.exe scripts\recover_probe.py --collect NAME [--sources policy,plan:median_v1]
      [--weights 0.3,0.46,0.7] [--seeds 8] [--procs 6]     -> runs/recover_probe/NAME/states.jsonl
  .venv\Scripts\python.exe scripts\recover_probe.py --fit NAME    -> report.md beside it
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

HORIZON = 1.5       # s a state's labels look ahead
EVERY = 3           # steps between kept states
AFTER = 0.4         # s past letting go / the ending still kept
PLAY_ON = HORIZON + AFTER + 0.2
FEATURES = ["cp_out", "pair_cp_out", "cp_fwd", "pair_cp_fwd", "cp_side", "com_h", "com_vz", "com_vh", "lean",
            "lean_fwd", "feet_load", "planted", "b_borne", "b_air", "b_tip"]


def _hull(pts):
    """Convex hull (counter-clockwise) of 2D points."""
    pts = sorted(set(map(tuple, pts)))
    if len(pts) < 3:
        return pts
    cross = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, hi = [], []
    for p in pts:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(hi) >= 2 and cross(hi[-2], hi[-1], p) <= 0:
            hi.pop()
        hi.append(p)
    return lo[:-1] + hi[:-1]


def _out(hull, p):
    """Signed distance of p outside the convex polygon (< 0 inside: minus the distance to the nearest edge)."""
    import numpy as np
    p = np.asarray(p, float)
    best_in, best_out, inside = 1e9, 1e9, True
    n = len(hull)
    for i in range(n):
        a, b = np.asarray(hull[i]), np.asarray(hull[(i + 1) % n])
        e = b - a
        nrm = np.array([e[1], -e[0]]) / max(np.linalg.norm(e), 1e-9)    # outward for a CCW hull
        side = float((p - a) @ nrm)
        if side > 0:
            inside = False
        t = float(np.clip((p - a) @ e / max(e @ e, 1e-12), 0, 1))
        dist = float(np.linalg.norm(p - (a + t * e)))
        best_out = min(best_out, dist)
        best_in = min(best_in, abs(side))
    return -best_in if inside else best_out


def _sole_corners(env, g):
    import numpy as np
    d, m = env.data, env.model
    c, R, s = d.geom_xpos[g], d.geom_xmat[g].reshape(3, 3), m.geom_size[g]
    out = []
    for sx in (-1, 1):
        for sy in (-1, 1):
            out.append((c + R @ np.array([sx * s[0], sy * s[1], 0.0]))[:2])
    return out


def features(env):
    import numpy as np
    from sumo.strategies import ground_force
    from sumo.body import pelvis_height
    d, A, B, st = env.data, env.me, env.opp, env.stage
    g = 9.81
    a_feet = set(int(x) for x in A.foot_geoms)
    a_rest = set(np.asarray(A.geoms).tolist()) - a_feet
    b_geoms = set(np.asarray(B.geoms).tolist())
    ma, mb_full = A.body.mass, B.body.mass
    b_ground = ground_force(env, b_geoms)
    b_weight = max(mb_full * g - float(getattr(st, "_lighten_now", 0.0)), 0.0)
    b_borne = max(b_weight - b_ground, 0.0)
    mb = b_borne / g
    ca, cb = d.subtree_com[A.b["pelvis"]], d.subtree_com[B.b["pelvis"]]
    va, vb = d.subtree_linvel[A.b["pelvis"]], d.subtree_linvel[B.b["pelvis"]]
    u = (cb - ca)[:2]; u = u / max(np.linalg.norm(u), 1e-6)
    corners = [c for f in A.foot_geoms for c in _sole_corners(env, int(f))]
    hull = _hull([tuple(np.round(c, 5)) for c in corners])
    floor = min(float(d.geom_xpos[int(f)][2]) for f in A.foot_geoms) - 0.03

    def cp(com, vel):
        om = np.sqrt(g / max(float(com[2]) - floor, 0.3))
        return com[:2] + vel[:2] / om
    own = cp(ca, va)
    pc = (ma * ca + mb * cb) / (ma + mb); pv = (ma * va + mb * vb) / (ma + mb)
    pair = cp(pc, pv)
    front = max(float(np.asarray(c) @ u) for c in corners)
    side_ax = np.array([-u[1], u[0]])
    lat = [float(np.asarray(c) @ side_ax) for c in corners]
    side = float(own @ side_ax)
    ch = d.xpos[A.b["chest"]] - d.xpos[A.b["pelvis"]]
    lean = float(np.degrees(np.arccos(np.clip(ch[2] / max(np.linalg.norm(ch), 1e-9), -1, 1))))
    lean_fwd = float(np.degrees(np.arctan2(float(ch[:2] @ u), float(ch[2]))))
    bc = d.xpos[B.b["chest"]] - d.xpos[B.b["pelvis"]]
    b_tip = float(np.degrees(np.arccos(np.clip(bc[2] / max(np.linalg.norm(bc), 1e-9), -1, 1))))
    stand_com = pelvis_height(A.k, A.mods)
    return dict(cp_out=_out(hull, own), pair_cp_out=_out(hull, pair),
                cp_fwd=float(own @ u) - front, pair_cp_fwd=float(pair @ u) - front,
                cp_side=max(0.0, side - max(lat), min(lat) - side),
                com_h=float(ca[2] - floor) / stand_com, com_vz=float(va[2]), com_vh=float(np.linalg.norm(va[:2])),
                lean=lean, lean_fwd=lean_fwd, feet_load=ground_force(env, a_feet) / (ma * g),
                planted=float(ground_force(env, a_rest) <= 0.0), b_borne=b_borne / (ma * g),
                b_air=float(b_ground <= 0.0), b_tip=b_tip)


def _down(env, strict=False):
    """down: anything but feet on the floor, or (STRICT, 2026-12-19: lift_v1 counted A lying on B as up) hips under
    lift_hybrid.UP_HIP of standing or the trunk past UP_LEAN"""
    if env.fell(0):
        return True
    if not (strict and STRICT):
        return False
    import numpy as np
    import lift_hybrid as LH
    from sumo.body import pelvis_height
    A, d = env.me, env.data
    ch = d.xpos[A.b["chest"]] - d.xpos[A.b["pelvis"]]
    lean = float(np.degrees(np.arccos(np.clip(ch[2] / max(np.linalg.norm(ch), 1e-9), -1, 1))))
    return float(d.xpos[A.b["pelvis"]][2]) / pelvis_height(A.k, A.mods) < LH.UP_HIP or lean > LH.UP_LEAN


STRICT = True


def _holding(env):
    body = int(env.model.geom_bodyid[env.opp.mawashi_geom])
    return any(gr.active and gr.body == body for gr in env.me.grips[:2])


def run_episode(env, pol, source, plan, weight, seed):
    """One lift episode played on; its kept states with both labels."""
    import numpy as np
    import lift_hybrid as LH
    from sumo.wrestler import A_GAIT, A_HEIGHT, A_GRIP, A_TARGETS
    st = env.stage
    if plan is not None:
        for k, v in {**LH.FIXED, **plan}.items():
            if not k.startswith("drop_"):
                setattr(st, k, type(getattr(st, k))(v))
    obs, _ = env.reset(seed=seed)
    st._helped = False
    st.lift_b_weight = float(weight)
    env.play_on = True
    t0 = A_TARGETS.start

    def act(obs):
        a = np.array(env.drive(0, pol, obs), dtype=float)
        if plan is not None:
            prior = st._lift_prior(env, a)
            if prior is not None:
                prior[A_GAIT] = np.nan
                prior[t0 + 6:t0 + 12] = np.nan
                keep = ~np.isnan(prior)
                a[keep] = prior[keep]
        return a.astype(np.float32)

    states, down_t = [], None
    line = []                                   # (t, strictly down) every step: carry_up's horizon end
    ended_t = let_go_t = None
    held = False
    k = 0
    while env.t < 6.0:
        k += 1
        obs, r, term, trunc, info = env.step(act(obs))
        if (term or trunc) and ended_t is None:
            ended_t = env.t
        if _down(env) and down_t is None:
            down_t = env.t
        line.append((env.t, _down(env, True)))
        h = _holding(env)
        held = held or h
        if held and not h and let_go_t is None:
            let_go_t = env.t
        cut = min(x for x in (ended_t, let_go_t, 99.0) if x is not None)
        if held and down_t is None and k % EVERY == 0 and env.t <= cut + AFTER:
            f = features(env)
            snap = env.snapshot()
            o2 = obs
            rel = True
            for _ in range(int(round(HORIZON / env.dt))):
                a = np.array(env.drive(0, pol, o2), dtype=float)
                a[A_GRIP] = -1.0
                o2, *_ = env.step(a.astype(np.float32))
                if _down(env):
                    rel = False
                    break
            if rel and _down(env, True):       # (strict: judged at the horizon's end, so a deep crouch on the way counts)
                rel = False
            env.restore(snap)
            states.append(dict(source=source, weight=weight, seed=seed, t=round(env.t, 3),
                               ended=ended_t is not None, since_end=round(env.t - ended_t, 3) if ended_t else None,
                               holding=h, release_up=rel, **{kk: round(v, 4) for kk, v in f.items()}))
        if ended_t is not None and env.t > ended_t + PLAY_ON:
            break
        if down_t is not None and (ended_t is None or env.t > ended_t):
            if env.t > down_t + 0.1:
                break
    for s in states:      # carry: up HORIZON s on in this run (states without that much run left are dropped)
        if down_t is not None and down_t <= s["t"] + HORIZON:
            s["carry_up"] = False
        elif env.t >= s["t"] + HORIZON:
            te = s["t"] + HORIZON
            s["carry_up"] = not min(line, key=lambda x: abs(x[0] - te))[1]
        else:
            s["carry_up"] = None
    return states, dict(source=source, weight=weight, seed=seed, ended=ended_t, down=down_t, let_go=let_go_t,
                        how=info.get("kimarite") or ("stall" if info.get("stall") else "fell" if info.get("loss") else None))


_W = {}


def _init(model):
    import lift_hybrid as LH
    from sumo.full_speed import lower_priority
    lower_priority()
    _W["env"], _W["pol"] = LH.make_env(model)


def _job(job):
    source, plan, weight, seed = job
    import copy
    env = _W["env"]
    from sumo.stages.drills import DrillsAll
    import lift_hybrid as LH
    for k in [k for k in {**LH.FIXED, **LH.SPACE} if not k.startswith("drop_")]:   # back to the stage's defaults
        setattr(env.stage, k, getattr(DrillsAll, k))
    return run_episode(env, _W["pol"], source, copy.deepcopy(plan), weight, seed)


def collect(args):
    import multiprocessing as mp
    import lift_hybrid as LH
    out = os.path.join(ROOT, "runs", "recover_probe", args.collect)
    os.makedirs(out, exist_ok=True)
    jobs = []
    for src in args.sources.split(","):
        plan = None
        if src.startswith("plan:"):
            plan = json.load(open(os.path.join(ROOT, "runs", "lift_hybrid", src[5:], "best.json")))["knobs"]
        for w in [float(x) for x in args.weights.split(",")]:
            for i in range(args.seeds):
                jobs.append((src, plan, w, args.seed0 + i))
    fs, fe = open(os.path.join(out, "states.jsonl"), "a"), open(os.path.join(out, "episodes.jsonl"), "a")
    n = 0
    with mp.get_context("spawn").Pool(args.procs, initializer=_init, initargs=(args.model,)) as pool:
        for states, ep in pool.imap_unordered(_job, jobs):
            for s in states:
                fs.write(json.dumps(s) + "\n")
            fe.write(json.dumps({**ep, "states": len(states)}) + "\n")
            fs.flush(); fe.flush()
            n += 1
            print(f"{n}/{len(jobs)} {ep['source']} w{ep['weight']} s{ep['seed']}: {len(states)} states, "
                  f"ended {ep['ended']}, down {ep['down']}", flush=True)


def _auc(x, y):
    import numpy as np
    pos, neg = x[y == 1], x[y == 0]
    if not len(pos) or not len(neg):
        return float("nan")
    allv = np.concatenate([pos, neg])
    ranks = allv.argsort().argsort() + 1.0
    # ties: average ranks
    order = np.argsort(allv)
    sv = allv[order]
    r = np.empty(len(allv))
    i = 0
    while i < len(sv):
        j = i
        while j + 1 < len(sv) and sv[j + 1] == sv[i]:
            j += 1
        r[order[i:j + 1]] = (i + j) / 2 + 1
        i = j + 1
    return float((r[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def _best_cut(x, y):
    """Best single threshold (either direction): (accuracy, cut, 'le'|'ge' meaning up when x <= / >= cut)."""
    import numpy as np
    best = (0.0, None, None)
    for c in np.unique(np.quantile(x, np.linspace(0.01, 0.99, 99))):
        for sense in ("le", "ge"):
            pred = x <= c if sense == "le" else x >= c
            acc = float((pred == (y == 1)).mean())
            if acc > best[0]:
                best = (acc, float(c), sense)
    return best


def _logit(X, y, iters=3000, lr=0.5, l2=1e-3):
    import numpy as np
    mu, sd = X.mean(0), X.std(0) + 1e-9
    Z = (X - mu) / sd
    w = np.zeros(Z.shape[1]); b = 0.0
    for _ in range(iters):
        p = 1 / (1 + np.exp(-(Z @ w + b)))
        gw = Z.T @ (p - y) / len(y) + l2 * w
        gb = float((p - y).mean())
        w -= lr * gw; b -= lr * gb
    return w, b, mu, sd


def fit(args):
    import numpy as np
    out = os.path.join(ROOT, "runs", "recover_probe", args.fit)
    rows = [json.loads(l) for l in open(os.path.join(out, "states.jsonl"))]
    rng = np.random.default_rng(0)
    lines = [f"# Recoverability probe: {args.fit}", "",
             f"{len(rows)} states from {len(set((r['source'], r['weight'], r['seed']) for r in rows))} episodes; "
             f"horizon {HORIZON} s. A label is 1 when A is still up (only feet on the clay) {HORIZON} s on.", ""]
    for label in ("release_up", "carry_up"):
        R = [r for r in rows if r.get(label) is not None]
        y = np.array([float(r[label]) for r in R])
        X = np.array([[float(r[f]) for f in FEATURES] for r in R])
        # hold out whole episodes
        eps = sorted(set((r["source"], r["weight"], r["seed"]) for r in R))
        test_eps = set(eps[i] for i in rng.permutation(len(eps))[:max(1, len(eps) // 4)])
        te = np.array([(r["source"], r["weight"], r["seed"]) in test_eps for r in R])
        lines += [f"## {label}: {int(y.sum())} up of {len(y)} ({y.mean():.0%})", "",
                  "| feature | AUC | best cut (train) | held-out acc | up when |", "|---|---|---|---|---|"]
        scored = []
        for j, f in enumerate(FEATURES):
            a = _auc(X[:, j], y)
            acc, c, sense = _best_cut(X[~te, j], y[~te])
            if c is None:
                continue
            pred = X[te, j] <= c if sense == "le" else X[te, j] >= c
            hacc = float((pred == (y[te] == 1)).mean()) if te.any() else float("nan")
            scored.append((abs(a - 0.5), f, a, c, sense, hacc))
        for _, f, a, c, sense, hacc in sorted(scored, reverse=True):
            lines.append(f"| {f} | {a:.3f} | {c:.3f} | {hacc:.1%} | {'<=' if sense == 'le' else '>='} {c:.3f} |")
        base = max(y[te].mean(), 1 - y[te].mean()) if te.any() else float("nan")
        lines += ["", f"held-out base rate (always the majority): {base:.1%}", ""]
        top = [s[1] for s in sorted(scored, reverse=True)]
        for combo in (top[:2], top[:3], FEATURES):
            idx = [FEATURES.index(f) for f in combo]
            w, b, mu, sd = _logit(X[~te][:, idx], y[~te])
            p = 1 / (1 + np.exp(-(((X[te][:, idx] - mu) / sd) @ w + b)))
            acc = float(((p >= 0.5) == (y[te] == 1)).mean())
            lines.append(f"logistic on {', '.join(combo) if len(combo) < len(FEATURES) else 'all features'}: "
                         f"held-out acc {acc:.1%}, AUC {_auc(p, y[te]):.3f}; weights (standardized) "
                         + ", ".join(f"{f} {wi:+.2f}" for f, wi in zip(combo, w)))
        lines.append("")
        # by source / ended
        for key in ("source", "ended"):
            parts = sorted(set(r[key] for r in R), key=str)
            lines.append(f"by {key}: " + "; ".join(
                f"{p}: {np.mean([r[label] for r in R if r[key] == p]):.0%} up of {sum(r[key] == p for r in R)}" for p in parts))
        lines.append("")
    open(os.path.join(out, "report.md"), "w").write("\n".join(lines))
    print("\n".join(lines))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    import lift_hybrid as LH
    ap.add_argument("--model", default=LH.DEFAULT_MODEL)
    ap.add_argument("--collect", default=None, metavar="NAME")
    ap.add_argument("--fit", default=None, metavar="NAME")
    ap.add_argument("--sources", default="policy,plan:median_v1")
    ap.add_argument("--weights", default="0.3,0.46,0.7")
    ap.add_argument("--seeds", type=int, default=8)
    ap.add_argument("--seed0", type=int, default=8000)
    ap.add_argument("--procs", type=int, default=6)
    args = ap.parse_args()
    import sumo  # noqa: F401
    if args.collect:
        collect(args)
    elif args.fit:
        fit(args)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
