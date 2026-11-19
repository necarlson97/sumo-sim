"""Lift probe: can one body carry another off the clay at all?

A scripted lifter (A) stands chest to chest with the opponent (B), takes both
sides of B's mawashi at full grip and full effort, then rises: hands up and
toward its own chest, hips up. Each step measures how much of B's weight A
carries, by Newton on B's whole body:

    carried = (m g + m a_z - F_ground) / (m g)

(F_ground: every ground contact on B, a_z: B's centre of mass's vertical
acceleration). B falling freely reads 0, B stood on the clay reads 0, B held
clear of it reads 1. Also logged: the grips' own upward pull on B, and the
longest run with both of B's feet off the clay (kimarite.LIFT needs 0.25 s with
a belt grip for tsuridashi).

    .venv\\Scripts\\python.exe scripts\\lift_probe.py [--pairs all|diag] [--opponent still|policy]

Prints one row per (lifter, lifted) eval-body pair: peak and 0.5 s-mean carried
share, peak grip lift (N and x B's weight), airborne time, and whether either
fell.
"""
from __future__ import annotations

import argparse
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import mujoco  # noqa: E402

from sumo import roster as R  # noqa: E402
from sumo.env import SumoEnv  # noqa: E402
from sumo.wrestler import A_EFFORT, A_GRIP, A_HEIGHT, A_PELVIS  # noqa: E402

G = 9.81


def ground_force(env, w) -> float:
    """Vertical ground force on all of w's geoms (N)."""
    d, f6 = env.data, np.zeros(6)
    own = set(w.geoms.tolist()) if hasattr(w.geoms, "tolist") else set(w.geoms)
    total = 0.0
    for ci in range(d.ncon):
        a, b = int(d.contact.geom1[ci]), int(d.contact.geom2[ci])
        if env.is_ground[a] and b in own or env.is_ground[b] and a in own:
            mujoco.mj_contactForce(env.model, d, ci, f6)
            total += abs(float((d.contact.frame[ci].reshape(3, 3).T @ f6[:3])[2]))
    return total


def feet_down(env, w) -> bool:
    return bool(env.events["floor_geoms"][env.wrestlers.index(w)] & set(w.foot_geoms.tolist()))


KNOBS = {"toward": 0.10, "rise": 0.30, "lift_time": 1.5}


def lifter_action(env, t: float, latched: np.ndarray | None, pitch: float) -> np.ndarray:
    """A's scripted action at t: reach for B's belt sides, then lift."""
    d, A, B = env.data, env.me, env.opp
    o, Rh, _ = A.heading(d)
    Rb = d.xmat[B.b["pelvis"]].reshape(3, 3)
    pb = d.xpos[B.b["pelvis"]]
    mg = B.p + "mawashi"
    gid = env.model.geom(mg).id
    rad, half = float(env.model.geom_size[gid][0]), float(env.model.geom_size[gid][1])
    lift = float(np.clip((t - 1.0) / KNOBS["lift_time"], 0.0, 1.0))     # 0 reach, 1 full lift
    tg = A.targets_local.copy()
    for h, s in ((0, 1.0), (1, -1.0)):    # A's left hand to B's right side (B faces A: B's -y is A's +y side)
        if latched is not None and A.grips[h].active:
            p = latched[h]
        else:
            p = pb + Rb @ np.array([0.55 * rad, -s * (half + 0.5 * rad), -0.02])
        # up and toward A's own chest as the lift goes on
        toward_a = (o - pb)
        toward_a[2] = 0.0
        toward_a /= max(np.linalg.norm(toward_a), 1e-6)
        p = p + lift * (np.array([0.0, 0.0, KNOBS["rise"]]) + KNOBS["toward"] * toward_a)
        tg[h] = (p - o) @ Rh
    saved = A.targets_local
    A.targets_local = tg
    a = A.hold_action()
    A.targets_local = saved
    a[A_EFFORT] = 1.0
    a[A_GRIP] = 1.0 if t > 0.3 else -1.0
    a[A_HEIGHT] = -0.6 + 1.6 * lift            # sink to take it, then drive the hips up
    a[A_PELVIS] = pitch * lift                 # lean back into it (the belly under them)
    return a


def probe(lifter, lifted, opponent: str, pitch: float, seconds: float = 4.0, verbose: bool = False) -> dict:
    env = SumoEnv("drills_advanced", athletes=[lifter, lifted])
    st = env.stage
    st.shikiri_share, st.advance_share, st.hand_hold, st.strength = 0.0, 0.0, 0.0, 1.0
    env.reset(seed=0)
    d, A, B = env.data, env.me, env.opp
    # chest to chest: bellies touching
    ra = float(env.model.geom_size[env.model.geom(A.p + "mawashi").id][0])
    rb = float(env.model.geom_size[env.model.geom(B.p + "mawashi").id][0])
    sep = ra + rb + 0.12
    A.set_pose(d, xy=(-0.5 * sep, 0.0), yaw=0.0)
    B.set_pose(d, xy=(0.5 * sep, 0.0), yaw=np.pi)
    mujoco.mj_forward(env.model, d)
    if opponent == "still":
        st.opponent_action = lambda e: e.opp.hold_action()
    mB = float(sum(env.model.body_mass[b] for b in B.body_ids))
    root = B.b["pelvis"]
    prev_v = None
    rows, carried_s, air, air_best, grip_up_best, fell = [], 0.0, 0.0, 0.0, 0.0, ""
    latched = None
    n = int(seconds / env.dt)
    for k in range(n):
        t = env.t
        if latched is None and all(g.active for g in A.grips):
            latched = np.array([d.site_xpos[A.site[s]].copy() for s in ("hand_l", "hand_r")])
        _, _, term, trunc, info = env.step(lifter_action(env, t, latched, pitch))
        v = float(d.subtree_linvel[root][2])
        az = 0.0 if prev_v is None else (v - prev_v) / env.dt
        prev_v = v
        fg = ground_force(env, B)
        c = (mB * G + mB * az - fg) / (mB * G)
        carried_s = c if k == 0 else 0.8 * carried_s + 0.2 * c      # ~0.1 s smoothing
        # g.force pulls A's hand toward the anchor; B's belt gets -g.force
        up = sum(-float(g.force[2]) for g in A.grips if g.active)
        grip_up_best = max(grip_up_best, up)
        off = not feet_down(env, B) and any(g.active for g in A.grips) and v > -0.3
        air = air + env.dt if off else 0.0
        air_best = max(air_best, air)
        rows.append((t, carried_s, fg / (mB * G), up, sum(g.active for g in A.grips)))
        if verbose and k % 10 == 0:
            print(f"  t={t:4.2f} carried={carried_s:5.2f} ground={fg / (mB * G):5.2f} grip_z={up:7.1f} "
                  f"grips={sum(g.active for g in A.grips)} B_com_z={d.subtree_com[root][2]:.3f}")
        if term:
            fell = "A" if info.get("loss") else "B" if info.get("win") is not None else "?"
            break
    arr = np.array(rows)
    late = arr[arr[:, 0] > 1.0]
    peak = float(late[:, 1].max()) if len(late) else 0.0
    # best 0.5 s window mean
    w = int(0.5 / env.dt)
    mean5 = float(max(np.convolve(late[:, 1], np.ones(w) / w, "valid"))) if len(late) > w else 0.0
    return {"peak": peak, "mean0.5s": mean5, "grip_lift_N": grip_up_best, "grip_lift_x": grip_up_best / (mB * G),
            "air_s": air_best, "fell": fell, "mB": mB, "mA": float(sum(env.model.body_mass[b] for b in A.body_ids)),
            "grips_end": int(arr[-1, 4])}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", default="diag", choices=["diag", "all", "median"])
    ap.add_argument("--opponent", default="still", choices=["still", "policy"])
    ap.add_argument("--pitch", type=float, default=-0.5, help="pelvis pitch action at full lift (lean back < 0)")
    ap.add_argument("--seconds", type=float, default=4.0)
    ap.add_argument("--toward", type=float, default=KNOBS["toward"], help="m the hands pull toward A's chest")
    ap.add_argument("--rise", type=float, default=KNOBS["rise"], help="m the hands rise")
    ap.add_argument("--lift-time", type=float, default=KNOBS["lift_time"], help="s the lift takes")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    KNOBS.update(toward=args.toward, rise=args.rise, lift_time=args.lift_time)
    bodies = {n: R.size_athlete(hz, wz, name=n) for n, hz, wz in R.eval_bodies(1.0)}
    if args.pairs == "median":
        pairs = [("median", "median")]
    elif args.pairs == "diag":
        pairs = [(n, n) for n in bodies] + [("giant", "tiny"), ("tiny", "giant"), ("median", "giant"), ("median", "tiny")]
    else:
        pairs = [(a, b) for a in bodies for b in bodies]
    print(f"opponent={args.opponent} pitch={args.pitch}")
    print(f"{'lifter':>12} {'lifted':>12} {'mA':>5} {'mB':>5} {'peak':>5} {'mean.5':>6} {'gripN':>6} {'grip_x':>6} "
          f"{'air_s':>5} {'grips':>5} fell")
    for a, b in pairs:
        r = probe(bodies[a], bodies[b], args.opponent, args.pitch, args.seconds, args.verbose)
        print(f"{a:>12} {b:>12} {r['mA']:5.0f} {r['mB']:5.0f} {r['peak']:5.2f} {r['mean0.5s']:6.2f} "
              f"{r['grip_lift_N']:6.0f} {r['grip_lift_x']:6.2f} {r['air_s']:5.2f} {r['grips_end']:5d} {r['fell']}")


if __name__ == "__main__":
    main()
