"""How low can each body squat with its soles flat, and what stops it?

    .venv\\Scripts\\python.exe scripts\\squat_depth.py [--bodies median,giant,...] [--ankles 0.70,0.82,1.2] [--arms rest,forward]

A static, kinematic sweep (no controller): feet flat and together at the standing stance, both legs alike, over the
knee, the ankle (up to each `--ankles` stop), the hip flexion and the spine's flexion (lumbar and thoracic, each a
share of its range), the arms at rest or reaching forward; the pelvis pitched so the soles lie flat. A squat counts
when the centre of mass is over the soles with `MARGIN` to spare. For each body and ankle stop it prints the lowest
hip height (hip joint over the clay, as a share of standing), the joints there, and how far the thighs sink into the
belly (past where they meet it standing) and the calves into the thighs (soft tissue: reported, not a limit, unless `--belly-cap` / `--calf-cap`; the sim lets both pass:
body.py `_excludes` and parent / child).
Human comparison: docs/experiments.md "How low can the bodies squat?".
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import mujoco  # noqa: E402
import numpy as np  # noqa: E402

import sumo  # noqa: E402,F401
from sumo import limb_shape, roster  # noqa: E402
from sumo.env import SumoEnv  # noqa: E402

MARGIN = 0.02    # m the centre of mass keeps inside the sole, heel and toe


class Body:
    def __init__(self, name: str):
        self.name = name
        if name == "human75":                       # an average man (body_audit.py's), to check the method
            from sumo.athlete import Athlete, body_for
            ath = Athlete(name=name, body=body_for(1.78, 75.0))
        else:
            ath = roster.body_named(name)
        self.env = SumoEnv(stage="stand", athletes=[ath])
        self.env.reset(seed=0)
        w = self.w = self.env.me
        self.m, self.d = w.m, mujoco.MjData(w.m)
        self.j = {n: i for i, n in enumerate(w.joint_names)}
        self.q0 = np.array(w.q_nom, dtype=float)
        for n, i in self.j.items():
            if not n.startswith(("shoulder", "elbow")):
                self.q0[i] = 0.0
        g = lambda n: self.m.geom("a_" + n).id      # noqa: E731
        self.sole = [g("foot_l"), g("foot_r")]
        self.belly = [g(n) for n in ("abdomen", "mawashi", "chest")]
        self.thighs = [g("thigh_l"), g("thigh_r")]
        self.shins = [g("shin_l"), g("shin_r")]
        self.pel = w.b["pelvis"]
        self.hip_z0 = None
        self.hip_z0 = self.pose({})["hip"]
        self.belly0, self.calf0 = self.belly_depth(), self.calf_depth()   # standing: the thigh's top meets the belt already

    def _set(self, q: np.ndarray, pitch: float):
        m, d, r = self.m, self.d, self.w.root_q
        d.qpos[:] = m.qpos0
        d.qpos[r:r + 3] = 0.0
        d.qpos[r + 3:r + 7] = (np.cos(pitch / 2), 0.0, np.sin(pitch / 2), 0.0)
        d.qpos[self.w.qadr] = q
        mujoco.mj_kinematics(m, d)

    def pose(self, set_q: dict) -> dict:
        q = self.q0.copy()
        for n, v in set_q.items():
            q[self.j[n]] = v
        self._set(q, 0.0)
        R = self.d.geom_xmat[self.sole[0]].reshape(3, 3)
        pitch = -float(np.arctan2(-R[2, 0], R[0, 0]))       # turn the pelvis so the sole's long axis lies level
        self._set(q, pitch)
        R = self.d.geom_xmat[self.sole[0]].reshape(3, 3)
        if abs(R[2, 0]) > 1e-3:                              # wrong way round: the other sign
            pitch = pitch + 2 * float(np.arcsin(np.clip(R[2, 0], -1, 1)))
            self._set(q, pitch)
        mujoco.mj_comPos(self.m, self.d)
        m, d = self.m, self.d
        pts = []
        for gid in self.sole:
            Rg, s = d.geom_xmat[gid].reshape(3, 3), m.geom_size[gid]
            c = np.array([[a, b, -1] for a in (-1, 1) for b in (-1, 1)]) * s
            pts.append(d.geom_xpos[gid] + c @ Rg.T)
        P = np.concatenate(pts)
        floor = P[:, 2].min()
        com = d.subtree_com[self.pel]
        hipz = 0.5 * (d.xanchor[self.m.joint("a_hip_flex_l").id][2] + d.xanchor[self.m.joint("a_hip_flex_r").id][2]) - floor
        up = d.xmat[self.w.b["chest"]].reshape(3, 3)[:, 2]
        ank = 0.5 * (d.xanchor[self.m.joint("a_ankle_flex_l").id][0] + d.xanchor[self.m.joint("a_ankle_flex_r").id][0])
        out = {"ahead": float(com[0] - ank), "lean": float(np.degrees(np.arctan2(up[0], up[2]))), "hip": hipz, "frac": hipz / self.hip_z0 if self.hip_z0 else 1.0, "pitch": pitch,
               "com_in": min(com[0] - P[:, 0].min(), P[:, 0].max() - com[0]), "q": q}
        return out

    def _capsule(self, g):
        s, R, c = self.m.geom_size[g], self.d.geom_xmat[g].reshape(3, 3), self.d.geom_xpos[g]
        return c - R[:, 2] * s[1], c + R[:, 2] * s[1], s[0]

    def _seg_dist(self, p, a, b):
        ab = b - a
        t = float(np.clip(np.dot(p - a, ab) / max(np.dot(ab, ab), 1e-12), 0, 1))
        return float(np.linalg.norm(p - (a + t * ab)))

    def belly_depth(self) -> float:
        """How far the thighs' knee halves (40-100% of the way from the hip) sink into the belly's capsules (m)."""
        caps = [self._capsule(g) for g in self.belly]
        worst = 0.0
        for g in self.thighs:
            a, b, ra, rb = limb_shape.ends(self.m, self.d, g)
            for t in np.linspace(0.4, 1.0, 13):
                p, r = a + t * (b - a), ra + t * (rb - ra)
                for ca, cb, cr in caps:
                    worst = max(worst, r + cr - self._seg_dist(p, ca, cb))
        return worst

    def calf_depth(self) -> float:
        """How far the shins' middles (30-90% of the way from the knee) sink into the thighs' cones (m)."""
        worst = 0.0
        for gt, gs in zip(self.thighs, self.shins):
            ta, tb, tra, trb = limb_shape.ends(self.m, self.d, gt)
            sa, sb, sra, srb = limb_shape.ends(self.m, self.d, gs)
            for u in np.linspace(0.3, 0.9, 13):
                p, r = sa + u * (sb - sa), sra + u * (srb - sra)
                dist, _ = limb_shape.signed_distance(ta, tb, tra, trb, p)
                worst = max(worst, r - dist)
        return worst


def sweep(B: Body, ankle_hi: float, arms: str, belly_cap: float | None, calf_cap: float | None = None, lean_max: float | None = None, com_max: float | None = None):
    w = B.w
    lim = lambda n: (w.q_lo[B.j[n]], w.q_hi[B.j[n]])    # noqa: E731
    k_hi, h_hi = lim("knee_l")[1], lim("hip_flex_l")[1]
    lum, tho = lim("lumbar_flex")[1], lim("thoracic_flex")[1]
    arm = {}
    if arms == "forward":
        arm = {"shoulder_flex_l": 1.5, "shoulder_flex_r": 1.5, "elbow_l": 0.0, "elbow_r": 0.0}
    best = None
    for knee in np.arange(0.4, k_hi + 1e-9, 0.05):
        for ank in np.arange(0.0, ankle_hi + 1e-9, 0.02):
            legs = {"knee_l": knee, "knee_r": knee, "ankle_flex_l": ank, "ankle_flex_r": ank}
            if best is not None and B.pose(legs)["frac"] >= best["frac"] - 1e-4:
                continue              # the hip height is the legs' alone (soles flat): no lower than the best
            found = None
            for hip in np.arange(0.0, h_hi + 1e-9, 0.1):
                for sp in (0.0, 0.33, 0.66, 1.0):
                    qs = {**legs, "hip_flex_l": hip, "hip_flex_r": hip, "lumbar_flex": sp * lum,
                          "thoracic_flex": sp * tho, **arm}
                    r = B.pose(qs)
                    if r["com_in"] < MARGIN or (lean_max is not None and r["lean"] > lean_max) \
                            or (com_max is not None and r["ahead"] > com_max):
                        continue
                    bel = B.belly_depth() - B.belly0
                    if belly_cap is not None and bel > belly_cap:
                        continue
                    calf = B.calf_depth() - B.calf0
                    if calf_cap is not None and calf > calf_cap:
                        continue
                    if found is None or bel < found["belly"]:
                        r.update(knee=knee, ankle=ank, hipf=hip, spine=sp, belly=bel, calf=calf)
                        found = r
            if found is not None:
                best = found
    return best


LEG = ("hip_flex", "hip_abd", "hip_rot", "knee", "ankle_flex", "ankle_inv")


def ik_squat(B: Body, ankle_hi: float, width: float, toes: float, pitch: float = 0.0, step: float = 0.01, back: float = 0.0):
    """The IK's lowest squat: feet `width` x H apart (centres), turned out `toes` rad, soles flat, the pelvis at
    `pitch`, lowered `step` of standing a time through the wrestler's own IK (Wrestler.plan, warm started) until a
    foot can't reach its target (1.5 cm) or lie flat (3 deg). No balance. Returns the last reached height and the joints
    at a stop there and at the first miss."""
    w = B.w
    ka = B.j["ankle_flex_l"], B.j["ankle_flex_r"]
    q_hi0 = w.q_hi.copy()
    for k in ka:
        w.q_hi[k] = ankle_hi
    H = w.body.height
    saved = (w.targets_local.copy(), w.foot_rot.copy(), w.pelvis_pitch, w.q_des.copy(), w.twist, w.gaze.copy(), w.pelvis_roll)
    try:
        w.pelvis_pitch, w.pelvis_roll, w.twist, w.gaze = pitch, 0.0, 0.0, np.zeros(2)
        w.foot_rot = np.array([[toes, 0.0, 0.0], [-toes, 0.0, 0.0]])
        w.q_des = w.q_nom.copy()
        for sd in "lr":                       # seeded bent: from straight knees the IK can stay straight (a local minimum)
            w.q_des[B.j[f"knee_{sd}"]], w.q_des[B.j[f"hip_flex_{sd}"]], w.q_des[B.j[f"ankle_flex_{sd}"]] = 0.6, 0.3, 0.3
        base = w.t_center.copy()
        for f, sgn in ((2, 1.0), (3, -1.0)):
            base[f, 1] = sgn * 0.5 * width * H
            base[f, 0] += back * H            # the feet this far ahead of where they stand (the hips sat back)
        last, miss = None, None
        for frac in np.arange(0.95, 0.15, -step):
            t = base.copy()
            t[2:4, 2] += (1.0 - frac) * B.hip_z0
            w.targets_local = t
            for _ in range(12):
                w.plan(None)
            q = w.q_des.copy()
            ik = w._ik
            ik.qpos[w.qadr] = q
            mujoco.mj_kinematics(w.m, ik)
            err = max(float(np.linalg.norm(ik.site_xpos[w.site[e]] - t[2 + n])) for n, e in enumerate(("foot_l", "foot_r")))
            tilt = max(float(np.degrees(np.arccos(np.clip(ik.geom_xmat[g].reshape(3, 3)[2, 2], -1, 1)))) for g in B.sole)
            stops = [f"{n}{'+' if q[k] > w.q_hi[k] - 0.02 else '-'}" for n, k in B.j.items()
                     if n.rsplit("_", 1)[0] in LEG and n.endswith("_l")
                     and (q[k] > w.q_hi[k] - 0.02 or q[k] < w.q_lo[k] + 0.02)]
            if w.hip_env is not None:         # the hip's envelope (its IK clamp's ends at this flexion / abduction)
                lo_r, hi_r, lo_a, hi_a = w.hip_env.target(float(q[B.j["hip_flex_l"]]), float(q[B.j["hip_abd_l"]]), 0)
                qr, qa = q[B.j["hip_rot_l"]], q[B.j["hip_abd_l"]]
                stops = [x for x in stops if not x.startswith(("hip_rot", "hip_abd"))]
                stops += ["hip_rot_l(out)"] * int(qr < lo_r + 0.02) + ["hip_rot_l(in)"] * int(qr > hi_r - 0.02)
                stops += ["hip_abd_l+"] * int(qa > hi_a - 0.02) + ["hip_abd_l-"] * int(qa < lo_a + 0.02)
            row = {"frac": frac, "err": err, "tilt": tilt, "stops": stops,
                   "q": {n.rsplit("_", 1)[0]: float(np.degrees(q[B.j[n]])) for n in B.j if n.endswith("_l") and n.rsplit("_", 1)[0] in LEG}}
            if err > 0.015 or tilt > 3.0:
                for _ in range(40):           # give the warm start more passes before calling it a miss
                    w.plan(None)
                q = w.q_des.copy()
                ik.qpos[w.qadr] = q
                mujoco.mj_kinematics(w.m, ik)
                err = max(float(np.linalg.norm(ik.site_xpos[w.site[e]] - t[2 + n])) for n, e in enumerate(("foot_l", "foot_r")))
                tilt = max(float(np.degrees(np.arccos(np.clip(ik.geom_xmat[g].reshape(3, 3)[2, 2], -1, 1)))) for g in B.sole)
                row.update(err=err, tilt=tilt, q={n.rsplit("_", 1)[0]: float(np.degrees(q[B.j[n]])) for n in B.j
                                                  if n.endswith("_l") and n.rsplit("_", 1)[0] in LEG})
            if err > 0.015 or tilt > 3.0:
                if last is None:
                    continue                  # straight legs can't reach wide feet yet: lower until they can
                miss = row
                break
            last = row
        return last, miss
    finally:
        (w.targets_local, w.foot_rot, w.pelvis_pitch, w.q_des, w.twist, w.gaze, w.pelvis_roll) = saved
        w.q_hi[:] = q_hi0


def _rot_err(R, R_des):
    """Rotation vector (rad) taking R to R_des."""
    E = R_des @ R.T
    c = float(np.clip((np.trace(E) - 1) / 2, -1, 1))
    ang = np.arccos(c)
    v = np.array([E[2, 1] - E[1, 2], E[0, 2] - E[2, 0], E[1, 0] - E[0, 1]])
    return v * (0.5 / np.sinc(ang / np.pi)) if ang > 1e-6 else 0.5 * v


SEEDS = {  # left leg (hip_flex, hip_abd, hip_rot, knee, ankle_flex, ankle_inv) to start each solve from
    "knees out": (1.3, 0.9, -0.3, 1.8, 0.4, 0.0),
    "knees in": (1.3, 0.4, 0.4, 1.8, 0.4, -0.2),
    "forward": (1.0, 0.3, 0.0, 1.6, 0.5, 0.0),
    "koshiwari": (1.5, 1.4, 0.0, 1.5, 0.2, 0.0),     # thigh out sideways (flexed, then abducted), shin hanging
}


def leg_solve(B: Body, tgt_p, tgt_R, ankle_hi: float, q_start, iters: int = 80):
    """The left leg's joints putting its sole site at tgt_p with the foot at tgt_R (pelvis at the origin, level),
    within the joint ranges and the hip's envelope: damped Gauss-Newton with a numeric Jacobian, clamped each pass.
    Returns (q6, position error m, orientation error deg)."""
    w, m = B.w, B.m
    ik = mujoco.MjData(m)
    names = [f"{n}_l" for n in LEG]
    idx = [B.j[n] for n in names]
    lo = np.array([w.q_lo[k] for k in idx])
    hi = np.array([w.q_hi[k] for k in idx])
    hi[4] = ankle_hi
    site, foot = w.site["foot_l"], w.b["foot_l"]
    q_all = B.q0.copy()

    def fk(x):
        q_all[idx] = x
        ik.qpos[:] = m.qpos0
        r = w.root_q
        ik.qpos[r:r + 3] = 0.0
        ik.qpos[r + 3:r + 7] = (1, 0, 0, 0)
        ik.qpos[w.qadr] = q_all
        mujoco.mj_kinematics(m, ik)
        return ik.site_xpos[site].copy(), ik.xmat[foot].reshape(3, 3).copy()

    def clamp(x):
        x = np.clip(x, lo, hi)
        if w.hip_env is not None:
            lo_r, hi_r, lo_a, hi_a = w.hip_env.target(float(x[0]), float(x[1]), 0)
            x[1] = min(max(x[1], lo_a), hi_a)
            lo_r, hi_r, _, _ = w.hip_env.target(float(x[0]), float(x[1]), 0)
            x[2] = min(max(x[2], lo_r), hi_r)
        return x

    def res(x):
        p, R = fk(x)
        return np.concatenate([p - tgt_p, 0.1 * _rot_err(R, tgt_R)])

    x = clamp(np.array(q_start, dtype=float))
    lam = 1e-3
    r = res(x)
    for _ in range(iters):
        J = np.zeros((6, 6))
        for k in range(6):
            dx = np.zeros(6)
            dx[k] = 1e-5
            J[:, k] = (res(x + dx) - r) / 1e-5
        step = np.linalg.solve(J.T @ J + lam * np.eye(6), -J.T @ r)
        xn = clamp(x + step)
        rn = res(xn)
        if rn @ rn < r @ r:
            x, r, lam = xn, rn, max(lam * 0.5, 1e-6)
        else:
            lam *= 4.0
        if r @ r < 1e-10:
            break
    p, R = fk(x)
    return x, float(np.linalg.norm(p - tgt_p)), float(np.degrees(np.linalg.norm(_rot_err(R, tgt_R))))


def free_squat(B: Body, ankle_hi: float, width: float, toes: float, step: float = 0.01):
    """ik_squat without the wrestler's IK: each height solved by leg_solve from every seed and the last answer; the
    lowest height any of them reaches (1 cm, 3 deg), the seed it came from, and the joints at a stop there."""
    from sumo.wrestler import rotz
    w, H = B.w, B.w.body.height
    p0 = w.t_center[2].copy()                 # the left sole site standing (heading frame, pelvis at the origin)
    p0[1] = 0.5 * width * H
    R_des = rotz(toes)
    prev, best = None, None
    for frac in np.arange(0.95, 0.15, -step):
        tgt = p0 + np.array([0.0, 0.0, (1.0 - frac) * B.hip_z0])
        found = None
        for name, seed in ([("last", prev)] if prev is not None else []) + list(SEEDS.items()):
            x, pe, oe = leg_solve(B, tgt, R_des, ankle_hi, seed)
            if pe < 0.01 and oe < 3.0 and (found is None or name == "last"):
                found = (name, x)
                if name == "last":
                    break
        if found is None:
            if best is None:
                continue
            break
        prev = found[1]
        best = (frac, found[0] if found[0] != "last" else best[1] if best else "last", found[1])
    return best


def main_free(a):
    print("body         ankle  stance            lowest hip   hip_flex  abd   rot  knee  ankle  inv  | at a stop (seed)")
    for name in a.bodies.split(","):
        B = Body(name)
        w = B.w
        for ah in [float(x) for x in a.ankles.split(",")]:
            for st in a.stances.split(";"):
                wd, toe = (float(x) for x in st.split(","))
                r = free_squat(B, ah, wd, np.radians(toe))
                if r is None:
                    print(f"{name:12s} {np.degrees(ah):4.0f}  {wd:.2f} H, {toe:2.0f} deg out  none")
                    continue
                frac, seed, x = r
                lo = [w.q_lo[B.j[f"{n}_l"]] for n in LEG]
                hi = [w.q_hi[B.j[f"{n}_l"]] for n in LEG]
                hi[4] = ah
                lo_r, hi_r, lo_a, hi_a = w.hip_env.target(float(x[0]), float(x[1]), 0) if w.hip_env else (lo[2], hi[2], lo[1], hi[1])
                lo[1], hi[1], lo[2], hi[2] = lo_a, hi_a, lo_r, hi_r
                tags = {0: "hip_flex", 1: "hip_abd", 2: "hip_rot", 3: "knee", 4: "ankle_flex", 5: "ankle_inv"}
                stops = [f"{tags[k]}{'+' if x[k] > hi[k] - 0.02 else '-'}" for k in range(6)
                         if x[k] > hi[k] - 0.02 or x[k] < lo[k] + 0.02]
                d = np.degrees(x)
                print(f"{name:12s} {np.degrees(ah):4.0f}  {wd:.2f} H, {toe:2.0f} deg out  {frac:.2f} ({100 * frac * B.hip_z0:3.0f} cm)"
                      f"  {d[0]:6.0f} {d[1]:5.0f} {d[2]:5.0f} {d[3]:5.0f} {d[4]:5.0f} {d[5]:4.0f}  | {' '.join(stops) or '-'} ({seed})", flush=True)


def main_ik(a):
    print("body         ankle  stance            lowest hip   hip_flex abd  rot  knee  ankle  | first miss: err, tilt, at a stop")
    for name in a.bodies.split(","):
        B = Body(name)
        for ah in [float(x) for x in a.ankles.split(",")]:
            for st in a.stances.split(";"):
                wd, toe = (float(x) for x in st.split(","))
                last, miss = ik_squat(B, ah, wd, np.radians(toe), np.radians(a.pitch), back=a.back)
                if last is None:
                    print(f"{name:12s} {np.degrees(ah):4.0f}  {wd:.2f} H, {toe:2.0f} deg out  none")
                    continue
                q = last["q"]
                ms = f"{100 * miss['err']:.1f} cm, {miss['tilt']:.0f} deg, {' '.join(miss['stops']) or '-'}" if miss else "-"
                print(f"{name:12s} {np.degrees(ah):4.0f}  {wd:.2f} H, {toe:2.0f} deg out  {last['frac']:.2f} ({100 * last['frac'] * B.hip_z0:3.0f} cm)"
                      f"  {q['hip_flex']:5.0f} {q['hip_abd']:4.0f} {q['hip_rot']:4.0f} {q['knee']:5.0f} {q['ankle_flex']:5.0f}  | {ms}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bodies", default="tiny,tall_light,median,short_heavy,giant")
    ap.add_argument("--ankles", default="0.70,0.82,1.20")
    ap.add_argument("--arms", default="rest,forward")
    ap.add_argument("--belly-cap", type=float, default=None, help="m of thigh in the belly allowed (past standing)")
    ap.add_argument("--lean-max", type=float, default=None, help="deg the chest may lean forward of vertical")
    ap.add_argument("--com-max", type=float, default=None, help="m the centre of mass may sit ahead of the ankles")
    ap.add_argument("--calf-cap", type=float, default=None, help="m of calf in the thigh allowed")
    ap.add_argument("--free", action="store_true", help="as --ik, the leg solved directly from several seeds (free_squat)")
    ap.add_argument("--ik", action="store_true", help="the IK's lowest squat, no balance (ik_squat)")
    ap.add_argument("--stances", default="0.26,25;0.40,40", help="W,TOES;...: feet centres W x H apart, toes out TOES deg")
    ap.add_argument("--back", type=float, default=0.0, help="x H the feet sit ahead of their standing spot (--ik)")
    ap.add_argument("--pitch", type=float, default=0.0, help="deg the pelvis pitches forward (--ik)")
    a = ap.parse_args()
    if a.free:
        return main_free(a)
    if a.ik:
        return main_ik(a)
    print("body         ankle stop  arms     lowest hip  knee  ankle  hip  spine  pelvis pitch  thigh in belly  calf in thigh")
    for name in a.bodies.split(","):
        B = Body(name)
        for ah in [float(x) for x in a.ankles.split(",")]:
            for arms in a.arms.split(","):
                r = sweep(B, ah, arms, a.belly_cap, a.calf_cap, a.lean_max, a.com_max)
                if r is None:
                    print(f"{name:12s} {np.degrees(ah):5.0f} deg   {arms:8s} none")
                    continue
                print(f"{name:12s} {np.degrees(ah):5.0f} deg   {arms:8s} {r['frac']:5.2f} ({100 * r['hip']:3.0f} cm)"
                      f"  {np.degrees(r['knee']):4.0f}  {np.degrees(r['ankle']):4.0f}  {np.degrees(r['hipf']):4.0f}"
                      f"  {r['spine']:4.2f}  {np.degrees(r['pitch']):6.0f} lean {r['lean']:3.0f} com +{100 * r['ahead']:2.0f} cm       {100 * r['belly']:5.1f} cm      {100 * r['calf']:5.1f} cm",
                      flush=True)


if __name__ == "__main__":
    main()
