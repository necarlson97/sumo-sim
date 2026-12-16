"""Running starts from motion capture: reference state initialisation (Peng et al. 2018,
DeepMimic) for the run rung.

A start state is one tick of a run: the root's place, pitch and velocity and every joint's
angle and velocity, taken from a moment of a Mixamo run clip and fitted to this body. Nothing
plays the clip: the policy takes over at tick 0. (Driving the run open-loop, the clips' shape
as the gait generator's footsteps, fell on every body within ~2 s: docs/running.md.)

Build (from the clips' bone positions, scripts/mocap_dump.gd -> runs/mocap/<clip>.json):

    .venv\\Scripts\\python.exe -m sumo.run_starts --build [--clips jogging,jog_forward,running]

writes data/run_starts.json: per clip one stride, from the left foot's lift-off, `N` frames,
each the points below relative to the hip joints' midpoint in a gravity-aligned frame (x along
the clip's root motion, y left, z up), in units of the clip's leg length (hip joint to ankle,
straight), plus each sole's height over the clay, the feet's swing windows (share of the
stride from the left lift-off) and the clip's Froude speed (speed / sqrt(g leg)), taking the
clip's hip joints at `H_CLIP` m (a 1.80 m person).

Fitting (`pose_state`): the clip's leg, arm and trunk directions on this body's own lengths:
each ankle at its hip joint plus the clip's hip -> ankle over this leg's length, the sole's
pitch from the clip's ankle -> toe; each hand at its shoulder plus the clip's shoulder -> hand
over this arm's length; the head along the clip's hips -> head at this body's own head offset,
the trunk lean (hips -> neck from vertical) split `PELVIS_SHARE` into the pelvis's pitch. The
wrestler's IK (Wrestler.plan) turns those into joint angles; set_pose stands the lowest part
on the clay, then the clip's lowest sole height lifts it (a run's flight). Velocities: the same
pose a moment later (`DT` of the clip's time), the root moved on by the start's speed and kept over
the lower foot sideways, through mj_differentiatePos; the hips' rise and fall from the clip's
own hip height. The speed: a clip's Froude speed on this body is its own speed here; a
start asked for another speed plays the nearest clip faster or slower (`TAU`: the share of
its speed, joint velocities scaled alike). Mirrored in half the draws (left / right swapped).
"""
from __future__ import annotations

import argparse
import json
import os

import mujoco
import numpy as np

from sumo.wrestler import orientation_error, rotx, roty, rotz

ROOT = os.path.join(os.path.dirname(__file__), "..")
DATA = os.path.join(ROOT, "data", "run_starts.json")
MOCAP = os.path.join(ROOT, "runs", "mocap")
G = 9.81
H_CLIP = 0.92            # m: a clip's hip-joint height taken as a 1.80 m person's (Mixamo units are arbitrary)
N = 60                   # frames per stride
CONTACT = 0.015          # x leg length: a sole this close to the clay is down
PELVIS_SHARE = 0.5       # of the trunk's lean taken by the pelvis's pitch (the rest by lumbar / thoracic)
LEAN_SCALE = 1.0         # x the clip's trunk lean (hips -> neck from vertical)
DT = 1.0 / 120.0         # s of clip time between the two poses differenced for velocities
TAU = (0.4, 1.3)         # a clip played between these shares of its own speed (0.4: the jog at ~0.9 m/s)
IK_ROUNDS = 12           # Wrestler.plan calls per pose (each IK_ITERS iterations, warm-started)
LEG_JOINTS = ("hip_flex", "hip_abd", "hip_rot", "knee", "ankle_flex", "ankle_inv")
LEG_ITERS = 40           # _legs' damped least-squares steps per leg
LEG_DAMP = 1e-3          # its damping (m^2)
LEG_ROT_W = 0.1          # m per radian: the foot's orientation against the knee and ankle positions
ARM_CLEAR = 0.005        # m: forearms and hands kept this far outside the rest of the body (_arms_out)
ARM_ROUNDS = 20          # its push-and-resolve rounds
ARM_LEVER = 0.1          # a forearm point's share of the elbow -> hand way below which the push stops growing (x 1 / share)
ARM_PARTS = ("forearm", "hand")
ARM_SKIP = ("foot", "head", "neck", "upper_arm", "shin", "forearm", "hand")   # not pushed out of (the arm's own chain, ...)
KNEE_BEND = 0.15        # clip leg lengths: the knee's offset from the hip-ankle line from which its plane sets the foot's yaw
CLIPS = ("jogging", "jog_forward", "running")
PTS = ("hip_l", "hip_r", "knee_l", "knee_r", "ankle_l", "ankle_r", "toe_l", "toe_r",
       "sh_l", "sh_r", "elbow_l", "elbow_r", "hand_l", "hand_r", "neck", "head", "hips")
BONE = {"hip_l": "LeftUpLeg", "hip_r": "RightUpLeg", "knee_l": "LeftLeg", "knee_r": "RightLeg",
        "ankle_l": "LeftFoot", "ankle_r": "RightFoot", "toe_l": "LeftToeBase", "toe_r": "RightToeBase",
        "sh_l": "LeftArm", "sh_r": "RightArm", "elbow_l": "LeftForeArm", "elbow_r": "RightForeArm",
        "hand_l": "LeftHand", "hand_r": "RightHand", "neck": "Neck", "head": "Head", "hips": "Hips"}


# ---------------------------------------------------------------------------------- build
def _cyc(t_src, v_src, t_new, period):
    """Linear interpolation of rows v_src at t_new, wrapping at `period`."""
    t_src = np.concatenate([t_src - period, t_src, t_src + period])
    v_src = np.concatenate([v_src, v_src, v_src])
    return np.stack([np.interp(t_new, t_src, v_src[:, j]) for j in range(v_src.shape[1])], axis=1)


def build_clip(name: str) -> dict:
    with open(os.path.join(MOCAP, name + ".json")) as fh:
        a = json.load(fh)["anims"]["mixamo_com"]
    fr, length = a["frames"], float(a["length"])
    raw = {b: np.array([f[b] for f in fr], float) for b in fr[0]}
    # Mixamo: y up, z forward; +x is the character's left or right (checked)
    left_x = np.sign(np.mean(raw["LeftUpLeg"][:, 0] - raw["RightUpLeg"][:, 0]))
    P = {k: np.stack([raw[b][:, 2], left_x * raw[b][:, 0], raw[b][:, 1]], axis=1) for k, b in BONE.items()}
    nf = len(fr)
    dt = length / (nf - 1)
    t = np.arange(nf) * dt
    hip = 0.5 * (P["hip_l"] + P["hip_r"])
    # heading: the root motion's direction (yaw), applied to every point
    move = hip[-1, :2] - hip[0, :2]
    yaw = float(np.arctan2(move[1], move[0]))
    c, s = np.cos(-yaw), np.sin(-yaw)
    Rz = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    P = {k: v @ Rz.T for k, v in P.items()}
    hip = hip @ Rz.T
    leg = float(np.mean([np.linalg.norm(P[f"knee_{x}"] - P[f"hip_{x}"], axis=1).mean()
                         + np.linalg.norm(P[f"ankle_{x}"] - P[f"knee_{x}"], axis=1).mean() for x in "lr"]))
    arm = float(np.mean([np.linalg.norm(P[f"elbow_{x}"] - P[f"sh_{x}"], axis=1).mean()
                         + np.linalg.norm(P[f"hand_{x}"] - P[f"elbow_{x}"], axis=1).mean() for x in "lr"]))
    floor = min(P["toe_l"][:, 2].min(), P["toe_r"][:, 2].min())
    H = float(np.mean(hip[:, 2]) - floor)
    m_per_unit = H_CLIP / H
    speed = float(np.linalg.norm(hip[-1, :2] - hip[0, :2]) / length) * m_per_unit
    leg_m = leg * m_per_unit
    sole = {}
    for x in "lr":
        za = P[f"ankle_{x}"][:, 2] - P[f"ankle_{x}"][:, 2].min()
        zt = P[f"toe_{x}"][:, 2] - P[f"toe_{x}"][:, 2].min()
        sole[x] = np.minimum(za, zt) / leg
    down = {x: sole[x] < CONTACT for x in "lr"}
    cyc = nf - 1                     # the clips loop: the last frame is the first
    lifts = [i for i in range(cyc) if down["l"][i - 1] and not down["l"][i]]
    if not lifts:
        raise SystemExit(f"{name}: no left lift-off")
    t0 = t[lifts[0]]
    period = (t[lifts[1]] - t0) if len(lifts) >= 2 else cyc * dt
    u = np.arange(N) / N
    tt = (t0 + u * period) % (cyc * dt)
    rel = {k: _cyc(t[:cyc], (v[:cyc] - hip[:cyc]) / leg, tt, cyc * dt) for k, v in P.items()}
    soles = np.stack([_cyc(t[:cyc], sole[x][:cyc, None], tt, cyc * dt)[:, 0] for x in "lr"], axis=1)
    hip_h = _cyc(t[:cyc], (hip[:cyc, 2:3] - floor) / leg, tt, cyc * dt)[:, 0]
    # swing windows (share of the stride from the left lift-off), from a fine resampling
    uf = np.arange(600) / 600
    win = {}
    for x in "lr":
        dd = _cyc(t[:cyc], down[x][:cyc, None].astype(float), (t0 + uf * period) % (cyc * dt), cyc * dt)[:, 0] > 0.5
        lo = [i for i in range(600) if dd[i - 1] and not dd[i]][0]
        td = [i for i in range(lo, lo + 600) if dd[i % 600] and not dd[(i - 1) % 600]][0]
        win[x] = (lo / 600 % 1.0, td / 600 % 1.0)
    # flat sole pitch: the clip's ankle -> toe pitch at mid-stance
    def pitch(x, k):
        v = rel[f"toe_{x}"][k] - rel[f"ankle_{x}"][k]
        return float(np.arctan2(v[2], np.linalg.norm(v[:2])))
    flat = {}
    for x in "lr":
        a0, a1 = win[x]
        ks = [k for k in range(N) if not ((u[k] - a0) % 1.0 < (a1 - a0) % 1.0)]
        flat[x] = float(np.median([pitch(x, k) for k in ks]))
    return {"name": name, "speed": speed, "period": period, "leg_m": leg_m, "arm_over_leg": arm / leg,
            "froude": speed / np.sqrt(G * leg_m), "period_hat": period * np.sqrt(G / leg_m),
            "swing": {x: list(win[x]) for x in "lr"}, "flat_pitch": flat,
            "points": {k: np.round(v, 5).tolist() for k, v in rel.items()},
            "sole": np.round(soles, 5).tolist(), "hip_h": np.round(hip_h, 5).tolist()}


def build(clips=CLIPS) -> dict:
    out = {"how": "python -m sumo.run_starts --build --clips " + ",".join(clips),
           "units": "clip leg lengths (hip joint to ankle); x along the root motion, y left, z up; "
                    "relative to the hip joints' midpoint; one stride from the left lift-off",
           "N": N, "clips": [build_clip(c) for c in clips]}
    with open(DATA, "w") as fh:
        json.dump(out, fh, indent=1)
    return out


# ---------------------------------------------------------------------------------- fit
_CACHE: dict = {}


def clips() -> list[dict]:
    if "clips" not in _CACHE:
        with open(DATA) as fh:
            raw = json.load(fh)["clips"]
        for c in raw:
            c["points"] = {k: np.array(v) for k, v in c["points"].items()}
            c["sole"] = np.array(c["sole"])
            c["hip_h"] = np.array(c["hip_h"])
        _CACHE["clips"] = raw
    return _CACHE["clips"]


def _ry(a):
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


class Body:
    """This wrestler's lengths and rest offsets (pelvis frame), measured once."""

    def __init__(self, w):
        m = w.m
        bp = lambda n: m.body_pos[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, w.p + n)].copy()
        sp = lambda n: m.site_pos[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_SITE, w.p + n)].copy()
        self.hip = {x: bp(f"thigh_{x}") for x in "lr"}
        self.leg = float(np.mean([np.linalg.norm(bp(f"shin_{x}")) + np.linalg.norm(bp(f"foot_{x}")) for x in "lr"]))
        self.sole = {x: sp(f"foot_{x}") for x in "lr"}            # ankle -> sole site, foot frame
        # rest kinematics: shoulders and the head site relative to the pelvis at q_nom
        ik = w._ik
        r = w.root_q
        ik.qpos[r:r + 3] = 0.0
        ik.qpos[r + 3:r + 7] = (1.0, 0.0, 0.0, 0.0)
        ik.qpos[w.qadr] = w.q_nom
        mujoco.mj_kinematics(m, ik)
        bid = lambda n: mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, w.p + n)
        self.sh = {x: ik.xpos[bid(f"upper_arm_{x}")].copy() for x in "lr"}
        hand = {x: ik.site_xpos[w.site[f"hand_{x}"]].copy() for x in "lr"}
        fore = {x: ik.xpos[bid(f"forearm_{x}")].copy() for x in "lr"}
        self.arm = float(np.mean([np.linalg.norm(fore[x] - self.sh[x]) + np.linalg.norm(hand[x] - fore[x]) for x in "lr"]))
        self.head = ik.site_xpos[w.site["head"]].copy()
        self.hip_height = float(np.mean([-self.hip[x][2] for x in "lr"])) + self.leg + float(-np.mean([self.sole[x][2] for x in "lr"]))


def _body(w) -> Body:
    b = getattr(w, "_run_start_body", None)
    if b is None:
        b = w._run_start_body = Body(w)
    return b


def clip_speed(c: dict, w) -> float:
    """m/s a clip runs at on this body (its Froude speed on this leg length)."""
    return float(c["froude"] * np.sqrt(G * _body(w).leg))


def pick(w, v: float) -> tuple[dict, float]:
    """The clip nearest speed v on this body, and the share of its speed it plays at."""
    cs = clips()
    sp = np.array([clip_speed(c, w) for c in cs])
    i = int(np.argmin(np.abs(np.log(v / sp))))
    return cs[i], float(np.clip(v / sp[i], *TAU))


def _frame(c: dict, u: float, mirror: bool) -> tuple[dict, np.ndarray]:
    """The clip's points (and sole heights, l / r) at stride share u, mirrored if asked."""
    n = len(c["sole"])
    x = (u % 1.0) * n
    i0 = int(np.floor(x)) % n
    i1 = (i0 + 1) % n
    f = x - np.floor(x)
    pts = {k: (1 - f) * v[i0] + f * v[i1] for k, v in c["points"].items()}
    sole = (1 - f) * c["sole"][i0] + f * c["sole"][i1]
    if mirror:
        sw = {}
        for k, v in pts.items():
            k2 = k[:-1] + {"l": "r", "r": "l"}[k[-1]] if k[-2:] in ("_l", "_r") else k
            sw[k2] = v * np.array([1.0, -1.0, 1.0])
        pts, sole = sw, sole[::-1]
    return pts, sole


def _targets(w, c: dict, pts: dict, mirror: bool):
    """IK targets (heading frame at the pelvis), foot orientations and pelvis pitch for one
    clip frame on this body."""
    B = _body(w)
    hm = 0.5 * (pts["hip_l"] + pts["hip_r"])
    neck = pts["neck"] - hm
    lean = LEAN_SCALE * float(np.arctan2(neck[0], neck[2]))
    p = PELVIS_SHARE * lean
    Rp = _ry(p)
    Rl = _ry(lean)
    t = np.zeros((5, 3))
    knees, ankles = np.zeros((2, 3)), np.zeros((2, 3))
    foot_rot = np.zeros((2, 3))
    flat = c["flat_pitch"]
    for j, x in enumerate("lr"):
        hip = Rp @ B.hip[x]
        ankle = hip + B.leg * (pts[f"ankle_{x}"] - pts[f"hip_{x}"])
        v = pts[f"toe_{x}"] - pts[f"ankle_{x}"]
        xc = {"l": "r", "r": "l"}[x] if mirror else x        # (the flat pitch is the clip's foot's)
        # yaw: the clip's knee plane, not its toes (the dumped ankle -> toe vectors turn 15-75 deg
        # in, and with no ankle yaw joint the foot's yaw is the hip's rotation, so toe yaw swung
        # bent knees in, crossing them); straight legs (no plane to read) face ahead
        h_, k_, a_ = pts[f"hip_{x}"], pts[f"knee_{x}"], pts[f"ankle_{x}"]
        ax = a_ - h_
        kn = k_ - (h_ + ax * float(np.dot(k_ - h_, ax) / np.dot(ax, ax)))
        bend = float(np.linalg.norm(kn))
        fy = float(np.arctan2(kn[1], kn[0])) * float(np.clip(bend / KNEE_BEND, 0.0, 1.0)) if bend > 1e-6 else 0.0
        fp = float(np.arctan2(v[2], np.linalg.norm(v[:2]))) - flat[xc]
        Rf = np.array([[np.cos(fy), -np.sin(fy), 0], [np.sin(fy), np.cos(fy), 0], [0, 0, 1]]) @ _ry(-fp)
        t[2 + j] = ankle + Rf @ B.sole[x]
        knees[j] = hip + B.leg * (k_ - h_)
        ankles[j] = ankle
        foot_rot[j] = (fy, fp, 0.0)
        sh = Rl @ B.sh[x]
        arm = (pts[f"hand_{x}"] - pts[f"sh_{x}"]) / c["arm_over_leg"]
        t[j] = sh + B.arm * arm
    t[4] = Rl @ B.head
    return t, foot_rot, p, lean, knees, ankles


def _solve(w, t, foot_rot, p, q0) -> np.ndarray:
    saved = (w.targets_local.copy(), w.foot_rot.copy(), w.pelvis_pitch, w.q_des.copy(), w.twist, w.gaze.copy(), w.pelvis_roll)
    w.pelvis_roll = 0.0
    try:
        w.targets_local, w.foot_rot, w.pelvis_pitch = t, foot_rot, p
        w.twist, w.gaze = 0.0, np.zeros(2)
        w.q_des = q0.copy()
        for _ in range(IK_ROUNDS):
            w.plan(None)
        return w.q_des.copy()
    finally:
        (w.targets_local, w.foot_rot, w.pelvis_pitch, w.q_des, w.twist, w.gaze, w.pelvis_roll) = saved


def _legs(w, q, knees, ankles, foot_rot, p) -> np.ndarray:
    """Each leg's joints refit to its knee and ankle positions as well as the foot's orientation
    (damped least squares within the joint ranges). The foot-only IK, given a pose past the
    body's reach (a high back-kick wants more hip extension than a wrestler has), twisted the
    leg sideways to get the foot there, the knee swinging in across the other; with the knee
    held, it falls short along the leg instead."""
    m, ik = w.m, w._ik
    r = w.root_q
    ik.qpos[r:r + 3] = 0.0
    ik.qpos[r + 3:r + 7] = (np.cos(0.5 * p), 0.0, np.sin(0.5 * p), 0.0)
    q = q.copy()
    bid = lambda n: mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, w.p + n)
    jacp, jacr = np.zeros((3, m.nv)), np.zeros((3, m.nv))
    for j, x in enumerate("lr"):
        idx = np.array([w.joint_names.index(f"{n}_{x}") for n in LEG_JOINTS])
        cols = np.asarray(w.dadr)[idx]
        lo, hi = w.q_lo[idx], w.q_hi[idx]
        shin, foot = bid(f"shin_{x}"), bid(f"foot_{x}")
        fy, fp, fr = foot_rot[j]
        R_des = rotz(fy) @ roty(-fp) @ rotx(fr)
        for _ in range(LEG_ITERS):
            ik.qpos[w.qadr] = q
            mujoco.mj_kinematics(m, ik)
            mujoco.mj_comPos(m, ik)
            rows, errs = [], []
            for b, tgt, wt in ((shin, knees[j], 1.0), (foot, ankles[j], 1.0)):
                mujoco.mj_jacBody(m, ik, jacp, None, b)
                rows.append(wt * jacp[:, cols])
                errs.append(wt * (tgt - ik.xpos[b]))
            mujoco.mj_jacBody(m, ik, None, jacr, foot)
            rows.append(LEG_ROT_W * jacr[:, cols])
            errs.append(LEG_ROT_W * orientation_error(ik.xmat[foot].reshape(3, 3), R_des))
            J, e = np.vstack(rows), np.concatenate(errs)
            dq = J.T @ np.linalg.solve(J @ J.T + LEG_DAMP * np.eye(len(e)), e)
            q[idx] = np.clip(q[idx] + dq, lo, hi)
    return q


def _place(w, d, q, p, xy, yaw, lift):
    """set_pose at joint angles q, pelvis pitch p, the lowest part on the clay, lifted `lift` m."""
    w.set_pose(d, dict(zip(w.joint_names, q)), xy=xy, yaw=yaw, pitch=p)
    d.qpos[w.root_q + 2] += lift
    mujoco.mj_kinematics(w.m, d)
    return d.qpos.copy()


def _arms_out(w, d, t, fr, p, q, knees, ankles, xy, yaw, lift) -> np.ndarray:
    """The pose q with each forearm and hand at least ARM_CLEAR outside the rest of the body: the clip's arm swing,
    scaled to this body, put them inside a deep belly or thigh (2026-12-16 on the new body: median 3 cm, worst
    19 cm). Each round measures them (mj_geomDistance: own-body pairs are excluded from contacts), moves that hand's
    target along the deepest pair's separating direction to the nearest point outside, and solves the pose again."""
    m = w.m
    mine = [g for g in range(m.ngeom) if (mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, g) or "").startswith(w.p)]
    name = lambda g: mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, g)[len(w.p):]
    body = [g for g in mine if not any(name(g).startswith(k) for k in ARM_SKIP)]
    arms = [[m.geom(w.p + f"{a}_{x}").id for a in ARM_PARTS] for x in "lr"]
    elbow = [m.body(w.p + f"forearm_{x}").id for x in "lr"]
    hand = [w.site[f"hand_{x}"] for x in "lr"]
    c_, s_ = np.cos(yaw), np.sin(yaw)
    to_heading = np.array([[c_, s_, 0.0], [-s_, c_, 0.0], [0.0, 0.0, 1.0]])
    ft = np.zeros(6)
    t = t.copy()
    for _ in range(ARM_ROUNDS):
        _place(w, d, q, p, xy, yaw, lift)
        moved = False
        for j in range(2):
            push, need = np.zeros(3), 0.0
            for ga in arms[j]:
                for gb in body:
                    dist = mujoco.mj_geomDistance(m, d, ga, gb, ARM_CLEAR, ft)
                    if dist >= ARM_CLEAR:
                        continue
                    # the hand moves the forearm's point by its share of the way from the elbow (the elbow stays)
                    e, h = d.xpos[elbow[j]], d.site_xpos[hand[j]]
                    share = float(np.clip(np.dot(ft[:3] - e, h - e) / max(np.dot(h - e, h - e), 1e-9), ARM_LEVER, 1.0))
                    gap = (ARM_CLEAR - dist) / share
                    if gap > need:
                        v = ft[3:] - ft[:3]                     # from the arm part's nearest (deepest) point to the other's
                        n = np.linalg.norm(v)
                        if n < 1e-9:
                            continue
                        need, push = gap, (v if dist < 0 else -v) / n
            if need > 0.0:
                t[j] += to_heading @ (push * need)
                moved = True
        if not moved:
            break
        q = _legs(w, _solve(w, t, fr, p, q), knees, ankles, fr, p)
    return q


def gait_phase(c: dict, u: float, mirror: bool, swing: float) -> float:
    """The generator's clock for clip stride share u: its left foot swings over [0, swing), so
    a foot partway through the clip's swing (or stance) is that far through the clock's."""
    lo, td = c["swing"]["r" if mirror else "l"]       # mirrored: the clip's right foot is our left
    sw = (td - lo) % 1.0
    a = (u - lo) % 1.0
    if a < sw:
        return a / sw * swing
    return swing + (a - sw) / max(1.0 - sw, 1e-6) * (1.0 - swing)


def apply(env, rng, v: float, xy=None, yaw: float | None = None) -> dict:
    """Put env.me mid-run at about v m/s along its heading: a random moment of the nearest
    clip, mirrored half the time. Returns what was drawn."""
    w, d, m = env.me, env.data, env.model
    c, tau = pick(w, v)
    u = float(rng.uniform(0.0, 1.0))
    mirror = bool(rng.random() < 0.5)
    if xy is None:
        xy = d.qpos[w.root_q:w.root_q + 2].copy()
    if yaw is None:
        yaw = w.heading(d)[2]
    du = DT / c["period"]
    B = _body(w)
    qs, ps, lifts, soles = [], [], [], []
    q0 = w.q_nom.copy()
    for uu in (u, u + du):
        pts, sole = _frame(c, uu, mirror)
        t, fr, p, lean, knees, ankles = _targets(w, c, pts, mirror)
        q0 = _legs(w, _solve(w, t, fr, p, q0), knees, ankles, fr, p)
        q0 = _arms_out(w, d, t, fr, p, q0, knees, ankles, xy, yaw, float(min(sole)) * B.leg)
        qs.append(q0)
        ps.append(p)
        lifts.append(float(min(sole)) * B.leg)
        soles.append(sole)
    # time on this body for du of the clip: its stride's Froude period, played at tau
    dt = du * c["period_hat"] * np.sqrt(B.leg / G) / tau
    c_, s_ = np.cos(yaw), np.sin(yaw)
    fwd, side = np.array([c_, s_]), np.array([-s_, c_])
    qa = _place(w, d, qs[0], ps[0], xy, yaw, lifts[0])
    j = int(np.argmin(soles[0]))
    feet = ("foot_l", "foot_r")
    stance = soles[0][j] < 4 * CONTACT     # near the clay (in a run's flight: the next to land)
    pa = d.site_xpos[w.site[feet[j]]][:2].copy()
    qb = _place(w, d, qs[1], ps[1], xy + fwd * v * dt, yaw, lifts[1])
    if stance:          # the hips' sway over the lower foot (the clip's points are hip-relative)
        lat = float((pa - d.site_xpos[w.site[feet[j]]][:2]) @ side)
        qb = _place(w, d, qs[1], ps[1], xy + fwd * v * dt + side * lat, yaw, lifts[1])
    qvel = np.zeros(m.nv)
    mujoco.mj_differentiatePos(m, qvel, dt, qa, qb)
    # the hips' rise and fall from the clip's own hip height (set_pose's drop to the lowest
    # part jumps when another part becomes the lowest)
    n = len(c["hip_h"])
    x0, x1 = (u % 1.0) * n, ((u + du) % 1.0) * n
    hh = lambda x: float(np.interp(x, np.arange(n + 1), np.append(c["hip_h"], c["hip_h"][0])))
    qvel[w.root_d + 2] = (hh(x1) - hh(x0)) * B.leg / dt
    # back to the first pose (set_pose also points the controller at it), moving
    _place(w, d, qs[0], ps[0], xy, yaw, lifts[0])
    sl = list(range(w.root_d, w.root_d + 6)) + list(np.atleast_1d(w.dadr))
    d.qvel[sl] = qvel[sl]
    mujoco.mj_forward(m, d)
    return {"clip": c["name"], "u": u, "mirror": mirror, "tau": tau, "v": v, "lift": lifts[0]}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--clips", default=",".join(CLIPS))
    a = ap.parse_args()
    if a.build:
        out = build(tuple(a.clips.split(",")))
        for c in out["clips"]:
            print(f"{c['name']:12s} {c['speed']:.2f} m/s  Froude {c['froude']:.2f}  period {c['period']:.2f} s  "
                  f"swing l {c['swing']['l']} r {c['swing']['r']}  flat {c['flat_pitch']}")
