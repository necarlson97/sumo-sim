"""Can the body do what a mocap clip does, with the action's ranges out of the way?

Retargets a clip (sumo/choreo_mocap.py) and, frame by frame, hands its unclipped targets (hands, feet,
head, the feet's turn, twist, pelvis pitch) straight to the wrestler's own IK (Wrestler.plan's solve,
copied here so the pelvis can also be rolled), run to convergence. Reports per effector how far the
solve falls short and which joints sit on a limit while it does, for variants:

  base      the body as it is
  roll      the pelvis rolled as the clip's hip line is (the IK solves with pitch only)
  wide      joint ranges widened (--wide joint=lo:hi,...; default a flexible rikishi's hips)
  roll+wide both

  .venv\\Scripts\\python.exe scripts\\mocap_reach.py FILE.bvh [--body median] [--every 3] [--wide ...] [--rot-weight 1]
      [--replay DIR]   (each variant's posed frames as replays, for the viewer)
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sumo  # noqa: E402,F401
import mujoco  # noqa: E402

from sumo import choreo_mocap as cm  # noqa: E402
from sumo.env import SumoEnv  # noqa: E402
from sumo.wrestler import EFFECTORS, orientation_error, rotx, roty, rotz  # noqa: E402

# a flexible rikishi's hips (matawari: legs ~90 deg each side; generous rotation), a little more lateral trunk
WIDE = "hip_abd_l=-0.5:1.6,hip_abd_r=-0.5:1.6,hip_rot_l=-1.0:1.0,hip_rot_r=-1.0:1.0,hip_flex_l=-0.5:2.4,hip_flex_r=-0.5:2.4"


def solve(w, m, targets, foot_rot, twist, pitch, roll, iters=60, rot_weight=1.0):
    """Wrestler.plan's damped least squares with the pelvis at (pitch, roll); returns per effector miss (m)."""
    ik = w._ik
    r = w.root_q
    ik.qpos[r:r + 3] = 0.0
    q4 = np.zeros(4)
    mujoco.mju_mulQuat(q4, np.array([np.cos(0.5 * roll), np.sin(0.5 * roll), 0, 0]),
                       np.array([np.cos(0.5 * pitch), 0, np.sin(0.5 * pitch), 0]))
    ik.qpos[r + 3:r + 7] = q4
    q = np.append(w.q_des, 0.0)
    q[w.twist_i] = twist
    R_des = np.stack([np.eye(3)] + [rotz(fy) @ roty(-fp) @ rotx(fr) for fy, fp, fr in foot_rot])
    sites = [w.site[e] for e in EFFECTORS]
    bodies = w._ik_rot_bodies
    for _ in range(iters):
        ik.qpos[w.qadr] = q[:-1]
        mujoco.mj_kinematics(m, ik)
        mujoco.mj_comPos(m, ik)
        for k, sid in enumerate(sites):
            mujoco.mj_jacSite(m, ik, w._jac_buf[k], None, sid)
        for k, bid in enumerate(bodies):
            mujoco.mj_jacBody(m, ik, None, w._jac_buf[5 + k], bid)
        J = w._jac_flat[w._ik_take]
        err = np.empty((8, 3))
        err[:5] = targets - ik.site_xpos[sites]
        err[5:] = orientation_error(ik.xmat[bodies].reshape(3, 3, 3), R_des)
        err[5] *= 0.0                                   # (gaze: free here)
        err[6:] *= rot_weight                           # (the feet's turn against their place: 1 rad = 1 m in plan())
        JT = np.swapaxes(J, 1, 2)
        x = np.linalg.solve(J @ JT + w._eye_lam, err[..., None])
        q[w._ik_loc] += np.clip((JT @ x)[..., 0], -w.ik_step, w.ik_step)
        q[-1] = 0.0
        q[:-1] = np.clip(q[:-1], w.q_lo, w.q_hi)
    w.q_des = q[:-1].copy()
    ik.qpos[w.qadr] = w.q_des
    mujoco.mj_kinematics(m, ik)
    return np.linalg.norm(targets - ik.site_xpos[sites], axis=1), q4


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("--body", default="median")
    ap.add_argument("--every", type=int, default=3)
    ap.add_argument("--wide", default=WIDE)
    ap.add_argument("--replay", default="")
    ap.add_argument("--rot-weight", type=float, default=1.0, help="the feet's orientation error's weight (plan(): 1)")
    args = ap.parse_args()
    from sumo import roster as R
    env = SumoEnv("choreo", athletes=[R.body_named(args.body)])
    J, ft = cm.read_any(args.file)
    names = cm.find_points(J)
    P = cm.to_zup({p: (0.5 * (J[names["hip_l"]] + J[names["hip_r"]]) if j is None else J[j]) for p, j in names.items()})
    seq, rep = cm.retarget(P, ft, env, name="reach")
    raw = seq.raw
    w, m = env.me, env.model
    base_lo, base_hi = w.q_lo.copy(), w.q_hi.copy()
    wide = {}
    for kv in filter(None, args.wide.split(",")):
        k, v = kv.split("=")
        lo, hi = (float(x) for x in v.split(":"))
        wide[w.joint_names.index(k)] = (lo, hi)
    frames = list(range(0, len(raw["height"]), args.every))
    print(f"clip: hips {raw['height'].min():.2f}-{raw['height'].max():.2f} of standing, pelvis roll "
          f"{np.degrees(raw['roll']).min():.0f}..{np.degrees(raw['roll']).max():.0f} deg, trunk sideways "
          f"{np.degrees(raw['lat']).min():.0f}..{np.degrees(raw['lat']).max():.0f} deg")
    out = {}
    for variant in ("base", "roll", "wide", "roll+wide"):
        w.q_lo, w.q_hi = base_lo.copy(), base_hi.copy()
        if "wide" in variant:
            for j, (lo, hi) in wide.items():
                w.q_lo[j], w.q_hi[j] = lo, hi
        env.reset(seed=0)
        miss, at_lim, poses = [], {}, []
        for i in frames:
            roll = float(raw["roll"][i]) if "roll" in variant else 0.0
            best = None
            warm = w.q_des.copy()
            for start in (warm, w.q_nom.copy()):           # (the solve can lock into a crossed leg: try both)
                w.q_des = start.copy()
                e, q4 = solve(w, m, raw["targets"][i], raw["foot_rot"][i], float(raw["twist"][i]),
                              float(raw["pitch"][i]), roll, iters=150, rot_weight=args.rot_weight)
                if best is None or e.sum() < best[0].sum():
                    best = (e, q4, w.q_des.copy())
            e, q4, w.q_des = best
            miss.append(e)
            for j, n in enumerate(w.joint_names):
                if w.q_des[j] <= w.q_lo[j] + 1e-3 or w.q_des[j] >= w.q_hi[j] - 1e-3:
                    if max(e) > 0.03:
                        at_lim[n] = at_lim.get(n, 0) + 1
            poses.append((i, w.q_des.copy(), q4))
        miss = np.array(miss) * 100
        out[variant] = (miss, at_lim, poses)
        print(f"\n{variant}: miss cm (median / p95 / max) over {len(frames)} frames")
        for k, eff in enumerate(EFFECTORS):
            print(f"  {eff:7s} {np.median(miss[:, k]):5.1f} {np.percentile(miss[:, k], 95):5.1f} {miss[:, k].max():5.1f}")
        top = sorted(at_lim.items(), key=lambda kv: -kv[1])[:8]
        print("  on a limit while missing > 3 cm (frames):", ", ".join(f"{n} {c}" for n, c in top) or "none")
        Q = np.degrees(np.array([p[1] for p in poses]))
        print("  joint angles used (deg, min..max): " + ", ".join(
            f"{n} {Q[:, j].min():.0f}..{Q[:, j].max():.0f}" for j, n in enumerate(w.joint_names)
            if n.startswith(("hip_", "knee", "lumbar_lat", "thoracic_lat", "ankle_inv"))))
        worst = int(np.argmax(miss[:, 2:4].max(axis=1)))
        qi = poses[worst][1]
        print(f"  worst foot frame t={frames[worst] / cm.RATE:.2f}s: " + ", ".join(
            f"{n}={np.degrees(qi[j]):.0f}" for j, n in enumerate(w.joint_names) if n.startswith(("hip", "knee", "lumbar_lat"))))
    if args.replay:
        from sumo.replay import build_replay
        os.makedirs(args.replay, exist_ok=True)
        for variant, (miss, _, poses) in out.items():
            env.reset(seed=0)
            d = env.data
            fr = []
            for i, q, q4 in poses:
                d.qpos[w.qadr] = q
                d.qpos[w.root_q:w.root_q + 3] = (0, 0, 2.0)
                d.qpos[w.root_q + 3:w.root_q + 7] = q4
                mujoco.mj_kinematics(m, d)
                low = min(d.geom_xpos[g][2] - 0.03 for g in w.foot_geoms)
                d.qpos[w.root_q + 2] = 2.0 - low
                mujoco.mj_forward(m, d)
                fr.append(np.concatenate([[i / cm.RATE], d.xpos[1:].ravel(), d.xquat[1:].ravel()]))
            data = build_replay(env, fr, {"note": f"mocap reach · {variant}"})
            data["result"] = None
            with open(os.path.join(args.replay, f"reach_{variant.replace('+', '_')}.json"), "w") as fh:
                json.dump(data, fh, separators=(",", ":"), default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o))
        print("replays in", args.replay)


if __name__ == "__main__":
    main()
