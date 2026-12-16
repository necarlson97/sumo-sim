"""Choreo clips from motion capture (docs/ceremonies.md "Clips from video"): a video-to-mocap
tool's output (BVH, or an FBX's bone positions dumped by scripts/mocap_dump.gd --all) turned
into a `choreo.TrackSequence`, the pose follower's clip in the action's own units.

Reading: `read_bvh` (any rotation order, position channels on any joint, units and up axis
the file's own) or `read_dump` (mocap_dump.gd JSON, y up) give per frame the world position
of every joint. `find_points` names the ones used (hips, hip / knee / ankle / toe, shoulder /
elbow / hand, neck, head) from the usual exporters' names (Mixamo, SMPL / SMPL-X, Blender
rigify-ish; `overrides` for others).

Retargeting is by directions, as sumo/run_starts.py fits its running starts: the clip's
gravity-aligned heading frame at its hip joints' midpoint (x forward, y left, z up; heading
from the hip line), and on this body
  - each ankle at its hip joint plus the clip's hip -> ankle over this leg's length (hip ->
    knee -> ankle, straight), the foot's yaw and pitch from the clip's ankle -> toe, the foot
    site where it sits off the ankle in the neutral pose, turned with the foot;
  - the trunk: the clip's chest frame (up hips -> neck, left along the shoulders) applied to
    this body's neutral shoulders and neck; the pelvis's pitch `PELVIS_SHARE` of the trunk's
    lean, the twist the shoulders' yaw off the hips';
  - each hand at its shoulder plus the clip's shoulder -> hand over this arm's length (shoulder
    -> hand site), the head site off the neck along the clip's neck -> head over this neck;
  - hip height (x standing) the clip's hip midpoint over the clay against its standing height
    (leg length + ankle height); the clay is the clip's low toe / ankle level.
Every point is then expressed as Wrestler.set_action's action (`to_action`, the gait's offsets for
that hip height as the puppet gets them) and clipped to -1..1; how much was clipped is reported:
what the clip asks past the action's range on this body.

A foot's group is in the care mask only while that foot is off the clay (plus `FOOT_PAD` s
either side), so balance on the standing foot stays the policy's, as in the authored shiko;
`feet="always"` sets both throughout.
"""
from __future__ import annotations

import json
import re

import numpy as np

from . import choreo as cg

PELVIS_SHARE = 0.5      # of the trunk's lean taken by the pelvis's pitch (run_starts.py's)
FOOT_PAD = 0.25         # s a foot's group stays on before it leaves / after it lands
CONTACT = 0.08          # x leg length: a foot this far over its own planted level (10th percentile) is lifted
RATE = 30.0             # Hz the track is kept at
HAND_TOUCH = 0.03       # m: a fingertip this near the clay (the clip's) puts the fist on the clay
POINTS = ("hips", "hip_l", "hip_r", "knee_l", "knee_r", "ankle_l", "ankle_r", "toe_l", "toe_r",
          "sh_l", "sh_r", "elbow_l", "elbow_r", "hand_l", "hand_r", "neck", "head")
# accepted joint names per point (lowercased, namespace "x:" and "mixamorig" stripped). Order
# matters only within a list (the first present wins). Mixamo's LeftFoot is the ankle, SMPL's
# left_foot / L_Foot the toe.
ALIASES = {
    "hips": ["hips", "pelvis", "root", "hip"],
    "hip_l": ["leftupleg", "l_hip", "left_hip", "thigh.l", "leftthigh", "leftupperleg", "lhip"],
    "knee_l": ["leftleg", "l_knee", "left_knee", "shin.l", "leftshin", "leftcalf", "leftlowerleg", "lknee"],
    "ankle_l": ["leftfoot", "l_ankle", "left_ankle", "foot.l", "lankle"],
    "toe_l": ["lefttoebase", "lefttoe", "l_foot", "left_foot", "l_toe", "left_toe", "toe.l", "lefttoes", "lefttoe_end"],
    "sh_l": ["leftarm", "l_shoulder", "left_shoulder", "upper_arm.l", "leftupperarm", "lshoulder"],
    "elbow_l": ["leftforearm", "l_elbow", "left_elbow", "forearm.l", "leftlowerarm", "lelbow"],
    "hand_l": ["lefthand", "l_wrist", "left_wrist", "hand.l", "lwrist", "l_hand", "left_hand"],
    "neck": ["neck", "neck1", "neck_01"],
    "head": ["head", "head_top", "headtop_end"],
}
# optional points, used when the file has them: a fingertip per hand (the middle finger's last
# joint), for the hands' touches on the clay (`retarget`)
OPTIONAL = ("tip_l", "tip_r")
ALIASES["tip_l"] = ["lefthandmiddle3", "lefthandmiddle4", "left_middle3", "l_middle3", "lefthandindex3", "left_index3",
                    "l_index3"]
for _l in [k for k in ALIASES if k.endswith("_l")]:
    ALIASES[_l[:-2] + "_r"] = [re.sub(r"left|^l_|^l(?=[a-z])|\.l$|_l$", lambda m: {"left": "right", "l_": "r_", "l": "r", ".l": ".r", "_l": "_r"}[m.group(0)], n)
                              for n in ALIASES[_l]]


# ---------------------------------------------------------------------- reading
def _norm(name: str) -> str:
    n = name.split(":")[-1].lower()
    return n[len("mixamorig"):].lstrip("_") if n.startswith("mixamorig") else n


def _euler(order: str, angles_deg) -> np.ndarray:
    R = np.eye(3)
    for ax, a in zip(order, np.radians(angles_deg)):
        c, s = np.cos(a), np.sin(a)
        if ax == "X":
            M = np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
        elif ax == "Y":
            M = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
        else:
            M = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
        R = R @ M
    return R


def read_bvh(path: str) -> tuple[dict, float]:
    """({joint name: (frames, 3) world positions}, frame time s). End sites are left out."""
    with open(path) as fh:
        tok = fh.read().split()
    i = 0
    joints = []          # (name, parent index, offset, channels)
    stack = []
    n_ch = 0
    while tok[i] != "MOTION":
        t = tok[i]
        if t in ("ROOT", "JOINT"):
            joints.append([tok[i + 1], stack[-1] if stack else -1, None, []])
            stack.append(len(joints) - 1)
            i += 2
        elif t == "End":
            stack.append(None)                      # (an end site: skipped)
            i += 2
        elif t == "OFFSET":
            if stack[-1] is not None:
                joints[stack[-1]][2] = np.array([float(x) for x in tok[i + 1:i + 4]])
            i += 4
        elif t == "CHANNELS":
            k = int(tok[i + 1])
            joints[stack[-1]][3] = tok[i + 2:i + 2 + k]
            n_ch += k
            i += 2 + k
        elif t == "}":
            stack.pop()
            i += 1
        else:
            i += 1
    n_frames = int(tok[i + 2])
    ftime = float(tok[i + 5])
    vals = np.array([float(x) for x in tok[i + 6:i + 6 + n_frames * n_ch]]).reshape(n_frames, n_ch)
    pos = {j[0]: np.zeros((n_frames, 3)) for j in joints}
    for f in range(n_frames):
        G = [None] * len(joints)
        c = 0
        for k, (name, par, off, chans) in enumerate(joints):
            v = vals[f, c:c + len(chans)]
            c += len(chans)
            tr = np.array(off, dtype=float)
            rot_order, rot = "", []
            p = {}
            for ch, x in zip(chans, v):
                if ch.endswith("position"):
                    p[ch[0].upper()] = x
                else:
                    rot_order += ch[0].upper()
                    rot.append(x)
            if p:
                tr = np.array([p.get("X", 0.0), p.get("Y", 0.0), p.get("Z", 0.0)]) + (tr if par < 0 else 0.0)
            R = _euler(rot_order, rot) if rot_order else np.eye(3)
            if par < 0:
                G[k] = (R, tr)
            else:
                Rp, tp = G[par]
                G[k] = (Rp @ R, tp + Rp @ tr)
            pos[name][f] = G[k][1]
    return pos, ftime


def read_dump(path: str, anim: str | None = None) -> tuple[dict, float]:
    """mocap_dump.gd's JSON (30 fps, every bone with --all): ({bone: (frames, 3)}, 1/30)."""
    with open(path) as fh:
        a = json.load(fh)["anims"]
    clip = a[anim] if anim else max(a.values(), key=lambda c: len(c["frames"]))
    names = clip["frames"][0].keys()
    return {n: np.array([fr[n] for fr in clip["frames"]], dtype=float) for n in names}, 1.0 / 30.0


def read_any(path: str, anim: str | None = None) -> tuple[dict, float]:
    return read_bvh(path) if path.lower().endswith(".bvh") else read_dump(path, anim)


def find_points(joints: dict, overrides: dict | None = None) -> dict:
    """POINTS -> joint name in `joints` (ALIASES; `overrides` point -> name first). Raises with the
    names it has when one is missing."""
    by_norm = {_norm(n): n for n in joints}
    out = {}
    for p in POINTS:
        if overrides and p in overrides:
            out[p] = overrides[p]
            continue
        for a in ALIASES[p]:
            if a in by_norm:
                out[p] = by_norm[a]
                break
    if "hips" not in out and "hip_l" in out and "hip_r" in out:
        out["hips"] = None                          # (the hip joints' midpoint stands in)
    for p in OPTIONAL:
        if overrides and p in overrides:
            out[p] = overrides[p]
            continue
        for a in ALIASES[p]:
            if a in by_norm:
                out[p] = by_norm[a]
                break
    missing = [p for p in POINTS if p not in out]
    if missing:
        raise KeyError(f"no joint for {missing}; the file has: {sorted(joints)} "
                       f"(name them with --map point=joint,...)")
    return out


# ---------------------------------------------------------------------- the clip's frames
def to_zup(P: dict) -> dict:
    """Points into a right-handed z-up frame: up is the axis from the ankles to the head; the
    forward sign is fixed by the toes being ahead of the ankles."""
    first = {k: v[0] for k, v in P.items()}
    upv = first["head"] - 0.5 * (first["ankle_l"] + first["ankle_r"])
    ax = int(np.argmax(np.abs(upv)))
    sgn = np.sign(upv[ax])
    others = [k for k in range(3) if k != ax]
    # (a, b, up): a right-handed permutation of the file's axes, then flipped if the toes say so
    a, b = others if (others[0] - ax) % 3 == 1 else others[::-1]
    M = np.zeros((3, 3))
    M[0, a], M[1, b], M[2, ax] = 1.0, 1.0, 1.0
    if sgn < 0:
        M[2, ax], M[1, b] = -1.0, -1.0
    Q = {k: v @ M.T for k, v in P.items()}
    hip_left = Q["hip_l"] - Q["hip_r"]
    fwd = np.cross(hip_left, [0.0, 0.0, 1.0])
    toe = 0.5 * (Q["toe_l"] + Q["toe_r"] - Q["ankle_l"] - Q["ankle_r"])
    if np.median(np.sum(fwd * toe, axis=1)) < 0:            # a left-handed file: mirror one horizontal axis
        Q = {k: v * np.array([1.0, -1.0, 1.0]) for k, v in Q.items()}
    return Q


def _smooth(x: np.ndarray, sigma_frames: float) -> np.ndarray:
    if sigma_frames <= 0:
        return x
    r = int(np.ceil(3 * sigma_frames))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma_frames) ** 2)
    k /= k.sum()
    pad = np.concatenate([np.repeat(x[:1], r, 0), x, np.repeat(x[-1:], r, 0)])
    return np.stack([np.convolve(pad[:, j], k, mode="valid") for j in range(x.shape[1])], axis=1)


def _unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def _yaw_of(v):
    return np.arctan2(v[..., 1], v[..., 0])


def _rotz(a):
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def _rotx(a):
    c, s = np.cos(a), np.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def _roty(a):
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


# ---------------------------------------------------------------------- the body
def body_points(env) -> dict:
    """This body's neutral points (from its pelvis origin, heading frame) and lengths."""
    import mujoco
    w, m = env.me, env.model
    tmp = mujoco.MjData(m)
    tmp.qpos[w.root_q + 3:w.root_q + 7] = (1.0, 0.0, 0.0, 0.0)
    tmp.qpos[w.qadr] = w.q_nom
    mujoco.mj_kinematics(m, tmp)
    pel = tmp.xpos[w.b["pelvis"]].copy()
    b = lambda n: tmp.xpos[m.body(w.p + n).id] - pel           # noqa: E731
    s = lambda n: tmp.site_xpos[w.site[n]] - pel               # noqa: E731
    pts = {"hip_l": b("thigh_l"), "hip_r": b("thigh_r"), "knee_l": b("shin_l"), "knee_r": b("shin_r"),
           "ankle_l": b("foot_l"), "ankle_r": b("foot_r"), "sh_l": b("upper_arm_l"), "sh_r": b("upper_arm_r"),
           "elbow_l": b("forearm_l"), "elbow_r": b("forearm_r"), "neck": b("head"),
           "foot_l": s("foot_l"), "foot_r": s("foot_r"), "hand_l": s("hand_l"), "hand_r": s("hand_r"), "head": s("head")}
    leg = float(np.linalg.norm(pts["knee_l"] - pts["hip_l"]) + np.linalg.norm(pts["ankle_l"] - pts["knee_l"]))
    arm = float(np.linalg.norm(pts["elbow_l"] - pts["sh_l"]) + np.linalg.norm(pts["hand_l"] - pts["elbow_l"]))
    return {"pts": pts, "leg": leg, "arm": arm}



# ---------------------------------------------------------------------- balance check
# A mostly static move (a shiko, a salt throw) keeps its centre of mass and capture point over
# the feet on the clay; a clip whose capture point wanders far outside them is mis-tracked (a
# foot or the hips misplaced), whatever it looks like. Segment masses: de Leva 1996 (male), each
# segment's centre at its points' midpoint (hand and forearm together, the trunk hips -> neck).
SEGMENTS = (("hips_mid", "neck", 0.497), ("neck", "head", 0.081),
            ("sh", "elbow", 0.0271), ("elbow", "hand", 0.0222),
            ("hip", "knee", 0.1416), ("knee", "ankle", 0.0433), ("ankle", "toe", 0.0137))
G = 9.81


def com_of(Q: dict) -> np.ndarray:
    """(frames, 3) centre of mass of the clip's points (z up)."""
    pt = lambda k: 0.5 * (Q["hip_l"] + Q["hip_r"]) if k == "hips_mid" else Q[k]   # noqa: E731
    tot, wsum = 0.0, 0.0
    for a, b, mf in SEGMENTS:
        if a in ("hips_mid", "neck"):
            tot, wsum = tot + mf * 0.5 * (pt(a) + pt(b)), wsum + mf
        else:
            for s in ("l", "r"):
                tot, wsum = tot + mf * 0.5 * (Q[f"{a}_{s}"] + Q[f"{b}_{s}"]), wsum + mf
    return tot / wsum


def _hull(pts: np.ndarray) -> np.ndarray:
    """2D convex hull (counter-clockwise), monotone chain."""
    p = sorted(set(map(tuple, np.round(pts, 9))))
    if len(p) <= 2:
        return np.array(p)
    cross = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])   # noqa: E731
    lo, hi = [], []
    for q in p:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], q) <= 0:
            lo.pop()
        lo.append(q)
    for q in reversed(p):
        while len(hi) >= 2 and cross(hi[-2], hi[-1], q) <= 0:
            hi.pop()
        hi.append(q)
    return np.array(lo[:-1] + hi[:-1])


def outside(pt: np.ndarray, pts: np.ndarray) -> float:
    """How far 2D `pt` lies outside the convex hull of `pts` (0 inside)."""
    h = _hull(pts)
    if len(h) == 1:
        return float(np.linalg.norm(pt - h[0]))
    best, inside = np.inf, len(h) >= 3
    for i in range(len(h)):
        a, b = h[i], h[(i + 1) % len(h)]
        ab = b - a
        u = float(np.clip(np.dot(pt - a, ab) / max(np.dot(ab, ab), 1e-12), 0.0, 1.0))
        best = min(best, float(np.linalg.norm(pt - (a + u * ab))))
        if ab[0] * (pt[1] - a[1]) - ab[1] * (pt[0] - a[0]) < 0:
            inside = False
    return 0.0 if inside else best


def balance(Q: dict, planted: dict, rate: float, scale: float, foot_w: float = 0.10) -> dict:
    """The clip's centre of mass and capture point (com + v / w0, w0 = sqrt(g / com height)),
    in metres (`scale`: m per clip unit), against the support of its planted feet (`planted`:
    side -> (frames,) bool; each planted foot its ankle -> toe, `foot_w` m wide): per frame how
    far each lies outside it (m; nan with no foot down)."""
    com = com_of(Q) * scale
    v = np.gradient(com, 1.0 / rate, axis=0)
    clay = np.minimum.reduce([Q[k][:, 2] for k in ("toe_l", "toe_r", "ankle_l", "ankle_r")]) * scale
    z = np.maximum(com[:, 2] - np.percentile(clay, 5), 0.3)
    cp = com[:, :2] + v[:, :2] / np.sqrt(G / z)[:, None]
    n = len(com)
    out_com, out_cp = np.full(n, np.nan), np.full(n, np.nan)
    for i in range(n):
        pts = []
        for s in ("l", "r"):
            if planted[s][i]:
                a, t = Q[f"ankle_{s}"][i, :2] * scale, Q[f"toe_{s}"][i, :2] * scale
                ax = t - a
                side = np.array([-ax[1], ax[0]]) / max(np.linalg.norm(ax), 1e-9) * 0.5 * foot_w
                pts += [a + side, a - side, t + side, t - side]
        if pts:
            P = np.array(pts)
            out_com[i], out_cp[i] = outside(com[i, :2], P), outside(cp[i], P)
    return {"com": com, "cp": cp, "out_com": out_com, "out_cp": out_cp}


def balance_report(b: dict, tol: float = 0.05) -> dict:
    """The balance check's summary: shares of frames whose com / capture point lie more than
    `tol` m outside the planted feet, worst and p95 distances (cm), the com's wander (cm)."""
    def stats(x):
        ok = ~np.isnan(x)
        if not ok.any():
            return None
        return {"share_out": round(float((x[ok] > tol).mean()), 3),
                "worst_cm": round(100 * float(np.nanmax(x)), 1),
                "p95_cm": round(100 * float(np.nanpercentile(x, 95)), 1)}
    c = b["com"][:, :2]
    return {"tol_cm": round(100 * tol, 1), "com": stats(b["out_com"]), "capture_point": stats(b["out_cp"]),
            "com_wander_cm": round(100 * float(np.linalg.norm(c - np.median(c, axis=0), axis=1).max()), 1),
            "no_foot_down_s": round(float(np.isnan(b["out_com"]).sum()) / RATE, 2)}


# ---------------------------------------------------------------------- two views merged
# A single camera's fit is surest across the image and unsure along its own axis (depth): a front
# view puts the hips and trunk wherever along the body's forward axis, a side view the same along
# its sideways axis (and loses the far leg behind the body). Two synced fits of one take, front
# and side, are merged per frame in the body's frame: forward from the side view, sideways and up
# from the front view (`fuse`). Both in their own fixed heading (the clip's median: a mostly
# static move), each about its own hip midpoint, scaled to the front's leg length.

def _leg_len(P: dict) -> float:
    L = lambda a, b: float(np.median(np.linalg.norm(P[a] - P[b], axis=1)))   # noqa: E731
    return 0.5 * (L("hip_l", "knee_l") + L("knee_l", "ankle_l") + L("hip_r", "knee_r") + L("knee_r", "ankle_r"))


def _heading(P: dict) -> float:
    """The clip's median forward yaw (the hip line's normal), rad."""
    hl = P["hip_l"] - P["hip_r"]
    f = np.stack([hl[:, 1], -hl[:, 0]], axis=1)                  # (retarget's: cross(hip line, up))
    f /= np.maximum(np.linalg.norm(f, axis=1, keepdims=True), 1e-9)
    m = f.mean(axis=0)
    return float(np.arctan2(m[1], m[0]))


def sync_lag(front: dict, side: dict, max_lag: int = 15) -> int:
    """Frames the side fit runs behind the front one (+: side later), by the hips' height."""
    def sig(P):
        h = 0.5 * (P["hip_l"] + P["hip_r"])[:, 2]
        return (h - h.mean()) / max(h.std(), 1e-9)
    a, b = sig(front), sig(side)
    best, lag_best = -2.0, 0
    for lag in range(-max_lag, max_lag + 1):
        x, y = (a[:len(a) - lag], b[lag:]) if lag >= 0 else (a[-lag:], b[:len(b) + lag])
        n = min(len(x), len(y))
        c = float(np.corrcoef(x[:n], y[:n])[0, 1])
        if c > best:
            best, lag_best = c, lag
    return lag_best


def fuse(front: dict, side: dict, lag: int | None = None) -> tuple[dict, dict]:
    """Front and side fits of one take (POINTS -> (frames, 3), z up, synced up to `lag` frames;
    None: found by `sync_lag`) merged as above, in the front fit's world: (points, info)."""
    lag = sync_lag(front, side) if lag is None else int(lag)
    if lag >= 0:
        side = {k: v[lag:] for k, v in side.items()}
    else:
        front = {k: v[-lag:] for k, v in front.items()}
    n = min(len(next(iter(front.values()))), len(next(iter(side.values()))))
    front = {k: v[:n] for k, v in front.items()}
    side = {k: v[:n] for k, v in side.items()}
    yf, ys = _heading(front), _heading(side)
    Rf, Rs = _rotz(yf), _rotz(ys)                                 # world <- each fit's heading frame
    lf, ls = _leg_len(front), _leg_len(side)
    hm_f = 0.5 * (front["hip_l"] + front["hip_r"])
    hm_s = 0.5 * (side["hip_l"] + side["hip_r"])
    # the hip midpoint: the front's path, its forward from the side's (about each one's median)
    hf = (hm_f - np.median(hm_f, axis=0)) @ Rf                   # (heading frame: x forward, y left, z up)
    hs = (hm_s - np.median(hm_s, axis=0)) @ Rs * (lf / ls)
    hip = hf.copy()
    hip[:, 0] = hs[:, 0]
    hip_w = np.median(hm_f, axis=0) + hip @ Rf.T
    out = {}
    for k in (k for k in front if k in side):
        a = (front[k] - hm_f) @ Rf
        b = (side[k] - hm_s) @ Rs * (lf / ls)
        a[:, 0] = b[:, 0]
        out[k] = hip_w + a @ Rf.T
    info = {"lag": lag, "frames": n, "front_yaw_deg": round(float(np.degrees(yf)), 1),
            "side_yaw_deg": round(float(np.degrees(ys)), 1), "leg_ratio": round(lf / ls, 3)}
    return out, info

# ---------------------------------------------------------------------- retargeting
def encode(env, t_rel, targets, foot_rot, twist, pitch, roll, h_asked) -> tuple[np.ndarray, np.ndarray]:
    """The retarget's layer (per frame at times `t_rel` from 0: the five targets in the heading frame from
    the pelvis (n, 5, 3), the feet's yaw / pitch / roll (n, 2, 3), the trunk's twist, the pelvis's pitch
    and roll, the asked hip height) as the pose's values (n, N_POSE, clipped to the action's caps) and the
    targets' unclipped action (n, 5, 3), with the gait's offsets for each frame's hip height."""
    from .wrestler import A_FOOT, A_GAZE, A_HI, A_LO, A_PELVIS, A_ROLL, A_TWIST, FOOT_RANGE, GAZE_RANGE, \
        N_ACTIONS, PELVIS_PITCH_RANGE, PELVIS_ROLL_RANGE, SIDES, height_of, TWIST_RANGE
    n = len(targets)
    w = env.me
    env.reset(seed=0)
    d = env.data
    vals = np.zeros((n, cg.N_POSE))
    raw_t = np.zeros((n, 5, 3))
    # The gait eases its own hip height toward the asked one (gait.HEIGHT_RATE) and every target carries
    # that height's posture offset, so the offsets depend on the path the asked height took. Step it as the
    # stage (and the choreo lab's puppet) will: every env.dt from the reset, the asked height interpolated
    # between frames as TrackSequence.height plays it, no step at t = 0. (Once per clip frame, the gait's
    # height ran at RATE x dt of the stage's pace: 0.6x, and up to 37 cm of head offset apart.)
    k_done = 0
    for i in range(n):
        h = float(h_asked[i])
        k_i = int(round(t_rel[i] / env.dt))
        while k_done < k_i:
            k_done += 1
            hk = float(np.interp(k_done * env.dt, t_rel, h_asked))
            w.height_base = hk
            w.gait.step(w, d, env.dt, np.array([0.0, 0.0, 0.0, float(height_of(0.0, hk))]))
        w.height_base = h
        off = targets[i] - w.t_center - w.target_offset
        off[:, 1] *= w.mirror_y
        a_t = np.where(off >= 0, off / w.t_pos, off / w.t_neg)
        raw_t[i] = a_t
        a = np.zeros(N_ACTIONS)
        a[0:15] = a_t.ravel()
        for k, (side, sg) in enumerate(SIDES):
            y, p, r = foot_rot[i, k]
            a[A_FOOT[k]] = np.array([sg * (y - w.foot_yaw_offset[k]), p - w.foot_pitch_offset[k], sg * r]) / FOOT_RANGE
        a[A_TWIST] = twist[i] / TWIST_RANGE
        a[A_PELVIS] = (pitch[i] - w.pelvis_pitch_offset) / PELVIS_PITCH_RANGE
        a[A_ROLL] = roll[i] / PELVIS_ROLL_RANGE
        a[A_GAZE.start] = 0.0
        a[A_GAZE.start + 1] = -w.gaze_pitch_offset / GAZE_RANGE[1]
        vals[i] = np.clip(a[cg.POSE_DIMS], A_LO[cg.POSE_DIMS], A_HI[cg.POSE_DIMS])
    return vals, raw_t


def retarget(P: dict, ftime: float, env, smooth: float = 0.04, feet: str = "lifted",
             groups=("hand_l", "hand_r", "foot_l", "foot_r", "head", "trunk"),
             start: float = 0.0, end: float | None = None, name: str = "mocap",
             travel: bool = False) -> tuple["cg.TrackSequence", dict]:
    """The clip's points (POINTS -> (frames, 3), z up) as a TrackSequence on env's wrestler A,
    with a report (what was clipped, the clip's scale, ...). `travel`: the sequence carries the
    clip's own path (its hip midpoint over the clay, scaled by this body's legs over the clip's)
    and heading as `places`, both from the first frame's (else it stays on its spot).
    With fingertips (OPTIONAL) a hand whose fingertip is within HAND_TOUCH of the clip's clay has
    its fist's target put on this body's clay (its planted sole's level, from the feet's targets):
    the wrist, which the arm is scaled to, sits a hand's length up."""
    from .wrestler import A_FOOT, A_GAZE, A_HI, A_LO, A_PELVIS, A_ROLL, A_TWIST, FOOT_RANGE, GAZE_RANGE, \
        N_ACTIONS, PELVIS_PITCH_RANGE, PELVIS_ROLL_RANGE, SIDES, TWIST_RANGE, height_of
    n0 = len(next(iter(P.values())))
    t_src = np.arange(n0) * ftime
    end = t_src[-1] if end is None else min(end, t_src[-1])
    t = np.arange(start, end + 1e-9, 1.0 / RATE)
    # resample to RATE, smooth
    Q = {k: _smooth(np.stack([np.interp(t, t_src, v[:, j]) for j in range(3)], axis=1), smooth * RATE)
         for k, v in P.items()}
    n = len(t)
    # the clip's lengths (bones are rigid: medians)
    L = lambda a, b: float(np.median(np.linalg.norm(Q[a] - Q[b], axis=1)))   # noqa: E731
    leg_c = 0.5 * (L("hip_l", "knee_l") + L("knee_l", "ankle_l") + L("hip_r", "knee_r") + L("knee_r", "ankle_r"))
    arm_c = 0.5 * (L("sh_l", "elbow_l") + L("elbow_l", "hand_l") + L("sh_r", "elbow_r") + L("elbow_r", "hand_r"))
    # the clay and the standing hip height
    low = np.minimum.reduce([Q["toe_l"][:, 2], Q["toe_r"][:, 2], Q["ankle_l"][:, 2], Q["ankle_r"][:, 2]])
    clay = float(np.percentile(low, 5))
    ankle_h = float(np.percentile(np.minimum(Q["ankle_l"][:, 2], Q["ankle_r"][:, 2]), 5)) - clay
    stand_c = leg_c + ankle_h
    hip_mid = 0.5 * (Q["hip_l"] + Q["hip_r"])
    # heading frame: x forward from the hip line, y left, z up
    yaw_h = _yaw_of(np.cross(Q["hip_l"] - Q["hip_r"], [0.0, 0.0, 1.0]))
    Rh = np.stack([_rotz(a) for a in yaw_h])                      # world <- heading
    loc = {k: np.einsum("nji,nj->ni", Rh, v - hip_mid) for k, v in Q.items()}   # heading frame, from the hip midpoint
    # the trunk frame (heading frame): up hips -> neck, left along the shoulders
    up = _unit(loc["neck"])
    left = loc["sh_l"] - loc["sh_r"]
    left = _unit(left - np.sum(left * up, axis=1, keepdims=True) * up)
    Rt = np.stack([np.cross(left, up), left, up], axis=2)          # heading <- trunk
    lean = np.arctan2(up[:, 0], up[:, 2])                          # + forward
    twist = _yaw_of(left) - np.pi / 2
    twist = (twist + np.pi) % (2 * np.pi) - np.pi
    pitch = PELVIS_SHARE * lean
    # this body
    bp = body_points(env)
    ours, leg_o, arm_o = bp["pts"], bp["leg"], bp["arm"]
    w = env.me
    hipmid_o0 = 0.5 * (ours["hip_l"] + ours["hip_r"])              # from the pelvis origin, neutral
    neck_o0 = ours["neck"] - hipmid_o0
    trunk_len_c = float(np.percentile(np.linalg.norm(loc["neck"], axis=1), 95))
    neck_len_c = L("neck", "head")
    neck_len_o = float(np.linalg.norm(ours["head"] - ours["neck"]))
    targets = np.zeros((n, 5, 3))
    foot_rot = np.zeros((n, 2, 3))
    hl = loc["hip_l"] - loc["hip_r"]
    roll = np.arctan2(hl[:, 2], hl[:, 1])                          # the clip's pelvis roll, + the left hip up
    for i in range(n):
        Rp = _rotx(roll[i]) @ _roty(pitch[i])                      # (the pelvis as the clip's: hips move with it)
        hm = Rp @ hipmid_o0
        for k, s in enumerate(("l", "r")):
            hip = Rp @ ours[f"hip_{s}"]
            d_leg = loc[f"ankle_{s}"][i] - loc[f"hip_{s}"][i]
            ankle = hip + d_leg * (leg_o / leg_c)
            toe = loc[f"toe_{s}"][i] - loc[f"ankle_{s}"][i]
            fy = float(_yaw_of(toe))
            fp = float(np.arctan2(toe[2], np.hypot(toe[0], toe[1])))
            fp0 = float(np.median(np.arctan2(loc[f"toe_{s}"][:, 2] - loc[f"ankle_{s}"][:, 2],
                                             np.hypot(*(loc[f"toe_{s}"][:, :2] - loc[f"ankle_{s}"][:, :2]).T))))
            Rf = _rotz(fy) @ _roty(-(fp - fp0))                     # (pitch from the clip's usual flat foot)
            targets[i, 2 + k] = ankle + Rf @ (ours[f"foot_{s}"] - ours[f"ankle_{s}"])
            foot_rot[i, k] = (fy, fp - fp0, 0.0)
            # arms: our shoulder carried by the clip's trunk
            sh = hm + Rt[i] @ (ours[f"sh_{s}"] - hipmid_o0)
            d_arm = loc[f"hand_{s}"][i] - loc[f"sh_{s}"][i]
            targets[i, k] = sh + d_arm * (arm_o / arm_c)
        neck = hm + Rt[i] @ neck_o0
        targets[i, 4] = neck + (loc["head"][i] - loc["neck"][i]) * (neck_len_o / max(neck_len_c, 1e-9))
    height = (hip_mid[:, 2] - clay) / stand_c
    # the hands on the clay where the clip's fingertips touch it
    touch = {}
    if all(f"tip_{s}" in Q for s in ("l", "r")):
        import mujoco
        m_ = env.model
        fist_r = float(m_.geom_size[m_.geom(w.p + "hand_l").id][0])
        tmp = mujoco.MjData(m_)
        tmp.qpos[w.root_q + 3:w.root_q + 7] = (1.0, 0.0, 0.0, 0.0)
        tmp.qpos[w.qadr] = w.q_nom
        mujoco.mj_kinematics(m_, tmp)
        gf = m_.geom(w.p + "foot_l").id
        sole_h = float(tmp.site_xpos[w.site["foot_l"]][2] - (tmp.geom_xpos[gf][2] - m_.geom_size[gf][2]))
        clay_o = np.minimum(targets[:, 2, 2], targets[:, 3, 2]) - sole_h      # this body's clay, targets' frame
        for k, s in enumerate(("l", "r")):
            on = Q[f"tip_{s}"][:, 2] - clay < HAND_TOUCH
            touch[f"hand_{s}"] = on
            dz = np.where(on, clay_o + fist_r - targets[:, k, 2], 0.0)
            targets[:, k, 2] += _smooth(dz[:, None], smooth * RATE)[:, 0]
    # the clip's own path, if asked: the hip midpoint's ground track and heading from the first frame's
    places = None
    if travel:
        yaw_u = np.unwrap(yaw_h)
        R0 = _rotz(float(yaw_u[0]))
        path = (hip_mid - hip_mid[0]) @ R0                       # (first frame's heading: x forward, y left)
        places = np.stack([path[:, 0] * (leg_o / leg_c), path[:, 1] * (leg_o / leg_c), yaw_u - yaw_u[0]], axis=1)
    # the feet off the clay
    def lifted_of(s):          # (each foot against its own planted level: a fit's loaded foot can sit a few cm up)
        h = np.maximum(Q[f"toe_{s}"][:, 2], Q[f"ankle_{s}"][:, 2] - ankle_h)
        return h - np.percentile(h, 10) > CONTACT * leg_c
    up_l, up_r = lifted_of("l"), lifted_of("r")
    pad = int(round(FOOT_PAD * RATE))

    def padded(x):
        y = x.copy()
        for k in np.flatnonzero(x):
            y[max(0, k - pad):k + pad + 1] = True
        return y
    lifted = {"foot_l": padded(up_l), "foot_r": padded(up_r)}
    # into the action, with the gait's offsets for each frame's hip height (as the puppet gets them)
    h_asked = np.array([float(height_of(0.0, float(x))) for x in height])
    vals, raw_t = encode(env, t - t[0], targets, foot_rot, twist, pitch, roll, h_asked)
    masks = np.zeros((n, cg.N_GROUPS))
    for i in range(n):
        for g in groups:
            on = lifted[g][i] if (g in lifted and feet == "lifted") else True
            masks[i, cg.GROUP_NAMES.index(g)] = float(on)
    eff = ("hand_l", "hand_r", "foot_l", "foot_r", "head")
    over = np.maximum(np.maximum(raw_t - A_HI[0:15].reshape(5, 3), A_LO[0:15].reshape(5, 3) - raw_t), 0.0)
    report = {
        "frames": n, "length": round(float(t[-1] - t[0]), 2), "rate": RATE,
        "clip_leg": round(leg_c, 3), "clip_arm": round(arm_c, 3), "body_leg": round(leg_o, 3), "body_arm": round(arm_o, 3),
        "hip_height": [round(float(height.min()), 3), round(float(height.max()), 3)],
        "hip_height_asked": [round(float(h_asked.min()), 3), round(float(h_asked.max()), 3)],
        "lean_deg": [round(float(np.degrees(lean.min())), 1), round(float(np.degrees(lean.max())), 1)],
        "feet_up_s": {"l": round(float(up_l.sum()) / RATE, 2), "r": round(float(up_r.sum()) / RATE, 2)},
        "clipped": {e: {"share": round(float((over[:, k].max(axis=1) > 0).mean()), 3),
                        "worst": round(float(over[:, k].max()), 3),
                        "asked_min": np.round(raw_t[:, k].min(axis=0), 2).tolist(),     # (forward, outward, up) action
                        "asked_max": np.round(raw_t[:, k].max(axis=0), 2).tolist()} for k, e in enumerate(eff)},
        "foot_yaw_asked_deg": [round(float(np.degrees(foot_rot[:, k, 0]).max()), 1) for k in range(2)],
        "foot_rot_clipped": round(float((np.abs(foot_rot[:, :, :2] / FOOT_RANGE[:2]) > A_HI[[25, 26]]).mean()), 3),
        "roll_deg": [round(float(np.degrees(roll.min())), 1), round(float(np.degrees(roll.max())), 1)],
        "roll_clipped": round(float((np.abs(roll / PELVIS_ROLL_RANGE) > A_HI[A_ROLL]).mean()), 3),
        "trunk_lean_clipped": round(float((np.abs(pitch / PELVIS_PITCH_RANGE) > 1).mean()), 3),
        "twist_clipped": round(float((np.abs(twist / TWIST_RANGE) > 1).mean()), 3),
        "trunk_len_clip": round(trunk_len_c, 3),
    }
    # the balance check, in metres on this body's scale (the clip's legs as long as ours)
    bal = balance(Q, {"l": ~up_l, "r": ~up_r}, RATE, leg_o / leg_c)
    report["balance"] = balance_report(bal)
    report["hands_down_s"] = {k: round(float(v.sum()) / RATE, 2) for k, v in touch.items()}
    if places is not None:
        sp = np.linalg.norm(np.gradient(places[:, :2], 1.0 / RATE, axis=0), axis=1)
        report["travel"] = {"m": round(float(np.linalg.norm(places[-1, :2])), 2), "top_mps": round(float(sp.max()), 2),
                            "turn_deg": round(float(np.degrees(places[-1, 2])), 1)}
    seq = cg.TrackSequence(vals, masks, h_asked, RATE, name, places=places)
    seq.raw = {"targets": targets, "foot_rot": foot_rot, "twist": twist, "pitch": pitch, "height": height,
               "roll": roll, "balance": bal, "h_asked": h_asked, "t_rel": t - t[0],
               "lat": np.arctan2(-up[:, 1], up[:, 2]),            # trunk's sideways lean, + toward the right
               **ground_track(env, hip_mid, yaw_h, roll, pitch, targets, leg_o / leg_c)}
    return seq, report


def sole_height(env) -> float:
    """How far wrestler A's foot site sits above its sole's bottom (neutral)."""
    import mujoco
    w, m = env.me, env.model
    tmp = mujoco.MjData(m)
    tmp.qpos[w.root_q + 3:w.root_q + 7] = (1.0, 0.0, 0.0, 0.0)
    tmp.qpos[w.qadr] = w.q_nom
    mujoco.mj_kinematics(m, tmp)
    gf = m.geom(w.p + "foot_l").id
    return float(tmp.site_xpos[w.site["foot_l"]][2] - (tmp.geom_xpos[gf][2] - m.geom_size[gf][2]))


def ground_track(env, hip_mid, yaw_h, roll, pitch, targets, scale) -> dict:
    """The pelvis on the ground (sumo/choreo_curves.py's grounded curves): per frame its origin and facing
    in the ground frame G (the clay under the pelvis origin at the first frame, x its facing, y left, z
    up): "pelvis_g" (n, 4) x, y, z, yaw. Across, the clip's hip path scaled to this body's legs (as
    `places`); up, the height that puts the lower foot target's sole on the clay (as the lab's puppet
    stands). "sole_h", "z_stand": the foot site over its sole, the pelvis origin over the clay standing."""
    n = len(targets)
    sole_h = sole_height(env)
    ours = body_points(env)["pts"]
    hipmid_o0 = 0.5 * (ours["hip_l"] + ours["hip_r"])
    yaw = np.unwrap(yaw_h) - float(np.unwrap(yaw_h)[0])
    R0 = _rotz(float(np.unwrap(yaw_h)[0]))
    path = (hip_mid - hip_mid[0]) @ R0 * scale                   # the hip midpoint, first frame's heading
    hm = np.array([_rotx(roll[i]) @ _roty(pitch[i]) @ hipmid_o0 for i in range(n)])   # hip mid from the pelvis origin
    hm_g = np.array([_rotz(yaw[i]) @ hm[i] for i in range(n)])
    xy = path[:, :2] - hm_g[:, :2] + hm_g[0, :2]
    z = sole_h - np.minimum(targets[:, 2, 2], targets[:, 3, 2])
    return {"pelvis_g": np.column_stack([xy, z, yaw]), "sole_h": sole_h,
            "z_stand": float(sole_h - 0.5 * (ours["foot_l"][2] + ours["foot_r"][2]))}


# ---------------------------------------------------------------------- the hands on the body
# A fit's hand resting on a knee or a belt lands inside this body's thigh or belly whenever
# this body is thicker there than the person filmed (the hand is placed by arm length off the
# shoulder, blind to the flesh). `hands_on_body` plays the clip on the puppet, finds each
# stretch where a hand's target sits inside a segment (its fist sunk deeper than HAND_SINK) and
# puts it on the surface instead. Not the nearest surface point, which flips sides as the asked
# point crosses a limb's middle: a proxy (haptics' god-object, Zilles & Salisbury 1995) starts
# where the hand went in and each frame walks from where it was, carried along with the segment
# it rests on, toward the asked point, never into a segment; and over the stretch it is drawn
# toward where the hand will come out (the target the frame after, carried with its segment),
# so it leaves where the clip leaves. The change goes back into the clip's hand targets.
HAND_SINK = 0.01        # m a fist may sit into a segment (flesh gives) before it counts as inside
PROXY_STEP = 0.01       # m the proxy walks at a time (then pushed back out): short, so it slides round a
PROXY_ITERS = 40        #   segment or along a crease rather than tunnelling through; at most this many a frame
                        #   and HAND_SLIDE fast


def _geom_sd(typ: int, size, R, c, x):
    """Signed distance from x to a sphere / capsule / box geom's surface, or a cone limb's (type 7, size its
    limb_shape.cone, R / c its body's frame), and the outward normal there (world)."""
    if typ == 7:                                            # cone limb (limb_shape: thighs, shins, forearms)
        from . import limb_shape
        return limb_shape.signed_distance(c + R[:, 2] * size[0], c + R[:, 2] * size[1], size[2], size[3], x)
    v = R.T @ (x - c)
    if typ == 2:                                            # sphere
        n = v
        d = float(np.linalg.norm(v)) - size[0]
    elif typ == 3:                                          # capsule (z the axis)
        n = v.copy()
        n[2] -= np.clip(v[2], -size[1], size[1])
        d = float(np.linalg.norm(n)) - size[0]
    elif typ == 6:                                          # box
        q = np.abs(v) - size[:3]
        out = np.maximum(q, 0.0)
        if out.any():
            n = np.sign(v) * out
            d = float(np.linalg.norm(out))
        else:
            ax = int(np.argmax(q))
            n = np.zeros(3)
            n[ax] = 1.0 if v[ax] >= 0 else -1.0
            d = float(q[ax])
    else:
        raise ValueError(f"geom type {typ}: no distance for it")
    ln = float(np.linalg.norm(n))
    n = n / ln if ln > 1e-9 else np.array([0.0, 0.0, 1.0])
    return d, R @ n


def _push_out(G, x, clear: float, iters: int = 6):
    """x moved out of every geom in G to `clear` off its surface (along each one's normal)."""
    x = np.array(x, dtype=float)
    for _ in range(iters):
        moved = False
        for typ, size, R, c in G:
            d, n = _geom_sd(typ, size, R, c, x)
            if d < clear - 1e-6:
                x = x + n * (clear - d)
                moved = True
        if not moved:
            break
    return x


def _frame_geoms(m, fr, gids):
    """Each geom's (type, size, R, centre) in a puppet frame (choreo_lab.puppet's rows: t, every
    body's xpos, then xquat, bodies from 1)."""
    import mujoco
    nb = m.nbody - 1
    xpos = np.asarray(fr[1:1 + 3 * nb]).reshape(nb, 3)
    xquat = np.asarray(fr[1 + 3 * nb:1 + 7 * nb]).reshape(nb, 4)
    out = []
    for g in gids:
        b = int(m.geom_bodyid[g]) - 1
        Rb = np.zeros(9)
        mujoco.mju_quat2Mat(Rb, xquat[b])
        Rb = Rb.reshape(3, 3)
        if int(m.geom_type[g]) == 7:                        # a cone limb: its limb_shape.cone in its body's frame
            from . import limb_shape
            out.append((7, np.array(limb_shape.cone(m, g)[:4]), Rb, xpos[b].copy()))
            continue
        Rg = np.zeros(9)
        mujoco.mju_quat2Mat(Rg, m.geom_quat[g])
        out.append((int(m.geom_type[g]), m.geom_size[g].copy(), Rb @ Rg.reshape(3, 3), xpos[b] + Rb @ m.geom_pos[g]))
    return out


def _nearest(G, x):
    """Index of the geom in G whose surface x is nearest (signed)."""
    return int(np.argmin([abs(_geom_sd(*g, x)[0]) for g in G]))


CYL_SHALLOW = 0.5       # x the capsule's radius: an asked point this deep or deeper no longer pulls the angle
EXIT_EASE = 0.3         # s before a stretch ends that the target eases round to where it comes out
HAND_SLIDE = 2.0        # m/s the target may slide round a capsule
MERGE_GAP = 0.1         # s outside between two stretches that still makes them one


def _round_capsule(G, gc, at, tf, a, b, clear: float):
    """The fixed targets for frames a..b, inside capsule G[t][gc] (hands_on_body): on its surface
    (`clear` off it), along it where the asked point is, and round it at an angle that stays
    where it was (from where the target went in, the frame before), follows the asked point's
    own angle while that is shallow (under CYL_SHALLOW x the radius deep), and over the last
    EXIT_EASE s turns to where the target comes out (the frame after); at most HAND_SLIDE fast.
    A frame of the stretch outside the capsule keeps the asked point's own distance. Then out of
    every other geom."""
    def local(t, x):
        _, size, R, c = G[t][gc]
        return R.T @ (x - c), size

    def ang(v):
        return float(np.arctan2(v[1], v[0]))

    def wrap(x):
        return (x + np.pi) % (2.0 * np.pi) - np.pi
    T = len(G)
    th = ang(local(a - 1 if a > 0 else a, at[a - 1 if a > 0 else a])[0])
    th_out = ang(local(b + 1, at[b + 1])[0]) if b + 1 < T else None
    t_end = tf[b + 1] if b + 1 < T else None
    out = np.zeros((b - a + 1, 3))
    for t in range(a, b + 1):
        v, size = local(t, at[t])
        r, h = size[0], size[1]
        rho = float(np.hypot(v[0], v[1]))
        z = float(np.clip(v[2], -h, h))
        dist = float(np.linalg.norm([v[0], v[1], v[2] - z]))
        wa = float(np.clip(1.0 - (r - dist) / (CYL_SHALLOW * r), 0.0, 1.0))
        goal = th + (wa * wrap(ang(v) - th) if rho > 1e-6 else 0.0)
        if th_out is not None:
            u = float(np.clip((tf[t] - (t_end - EXIT_EASE)) / EXIT_EASE, 0.0, 1.0))
            goal = goal + u * u * (3.0 - 2.0 * u) * wrap(th_out - goal)
        lim = HAND_SLIDE * (tf[t] - tf[t - 1] if t > 0 else 0.0) / (r + clear)
        th = th + float(np.clip(wrap(goal - th), -lim, lim)) if t > a or a > 0 else goal
        d = np.array([np.cos(th) * max(rho, 1e-3), np.sin(th) * max(rho, 1e-3), v[2] - z])
        d = d / np.linalg.norm(d)
        _, _, R, c = G[t][gc]
        out[t - a] = _push_out(G[t], c + R @ (np.array([0.0, 0.0, z]) + d * max(r + clear, dist)), clear)
    return out


def hands_on_body(env, seq: "cg.TrackSequence", poser, sink: float = HAND_SINK, apply: bool = True) -> dict:
    """Put a clip's hand targets that sit inside this body on its surface (the section's comment);
    `poser(env, seq)` plays it (choreo_lab.puppet: frames, and env.reach_log's asked targets).
    Changes seq.vals' hand columns in place unless `apply` is False; returns what it found:
    per hand the share of frames inside, the deepest (cm), the stretches, and how far it moved
    the targets (cm, largest)."""
    import mujoco
    from . import limb_shape
    m, w = env.model, env.me
    nb = m.nbody - 1
    env.reset(seed=0)
    frames, _ = poser(env, seq)
    reach = env.reach_log[0]
    T = len(frames)
    fist = float(m.geom_size[m.geom(w.p + "hand_l").id][0])
    clear = fist - sink
    tf = np.array([fr[0] for fr in frames])
    report = {}
    delta = np.zeros((T, 2, 3))                                       # heading frame, per puppet frame
    pel = w.b["pelvis"] - 1
    for k, s in enumerate(("l", "r")):
        o = "r" if s == "l" else "l"
        skip = {m.geom(w.p + n).id for n in (f"hand_{s}", f"forearm_{s}", f"upper_arm_{s}", f"hand_{o}")}
        gids = [g for g in w.geoms if g not in skip and (int(m.geom_type[g]) in (2, 3, 6) or limb_shape.cone(m, g))]
        G = [_frame_geoms(m, fr, gids) for fr in frames]
        at = np.array([r[3 * k:3 * k + 3] for r in reach])
        gap = np.array([min(_geom_sd(*g, at[t])[0] for g in G[t]) - clear for t in range(T)])
        inside = gap < 0
        runs, t = [], 0
        while t < T:
            if inside[t]:
                a = t
                while t + 1 < T and inside[t + 1]:
                    t += 1
                if runs and tf[a] - tf[runs[-1][1]] <= MERGE_GAP + 1e-9:
                    runs[-1] = (runs[-1][0], t)
                else:
                    runs.append((a, t))
            t += 1
        out = at.copy()
        for a, b in runs:
            # a stretch spent in one capsule (a thigh, nearly always): round its axis from the
            # side it went in to the side it comes out
            deep = [int(np.argmin([_geom_sd(*g, at[t])[0] for g in G[t]])) for t in range(a, b + 1) if inside[t]]
            gc = max(set(deep), key=deep.count)
            if G[a][gc][0] == 3 and deep.count(gc) >= 0.8 * len(deep):
                out[a:b + 1] = _round_capsule(G, gc, at, tf, a, b, clear)
                continue
            # where it comes out: the target the frame after, carried with the segment it is nearest
            ex = None
            if b + 1 < T:
                ge = _nearest(G[b + 1], at[b + 1])
                _, _, Re, ce = G[b + 1][ge]
                ex = (ge, Re.T @ (at[b + 1] - ce))
            # the proxy: from the target the frame before (outside), else the surface point nearest
            p = at[a - 1] if a > 0 else _push_out(G[a], at[a], clear)
            src = a - 1 if a > 0 else a
            for t in range(a, b + 1):
                gp = _nearest(G[src], p)                         # carried with the segment it rests on
                _, _, Rp, cp = G[src][gp]
                _, _, Rn, cn = G[t][gp]
                p = _push_out(G[t], cn + Rn @ (Rp.T @ (p - cp)), clear)
                goal = at[t]
                if ex is not None:                               # drawn toward where it comes out
                    u = (t - a + 1) / (b - a + 2)
                    sm = u * u * (3.0 - 2.0 * u)
                    _, _, Re, ce = G[t][ex[0]]
                    goal = (1.0 - sm) * goal + sm * (ce + Re @ ex[1])
                budget = HAND_SLIDE * (tf[t] - tf[t - 1]) if t > 0 else np.inf
                for _ in range(PROXY_ITERS):
                    if budget <= 1e-6:
                        break
                    step = goal - p
                    for typ, size, R, c in G[t]:                 # sliding: no step into a surface it rests on
                        d, nrm = _geom_sd(typ, size, R, c, p)
                        if d < clear + 1e-3:
                            step = step - min(0.0, float(step @ nrm)) * nrm
                    ln = float(np.linalg.norm(step))
                    if ln < 1e-3:                                # (over the asked point: arrived)
                        break
                    p_new = _push_out(G[t], p + step * min(1.0, min(PROXY_STEP, budget) / ln), clear)
                    budget -= float(np.linalg.norm(p_new - p))
                    p = p_new
                out[t] = p
                src = t
        for t in range(T):
            R = np.zeros(9)
            mujoco.mju_quat2Mat(R, np.asarray(frames[t][1 + 3 * nb:1 + 7 * nb]).reshape(nb, 4)[pel])
            R = R.reshape(3, 3)
            yaw = float(np.arctan2(R[1, 0], R[0, 0]))
            c, sn = np.cos(yaw), np.sin(yaw)
            Rh = np.array([[c, -sn, 0.0], [sn, c, 0.0], [0.0, 0.0, 1.0]])
            delta[t, k] = Rh.T @ (out[t] - at[t])
        moved = np.linalg.norm(out - at, axis=1)
        report[f"hand_{s}"] = {"inside_share": round(float(inside.mean()), 3),
                               "deepest_cm": round(float(-gap.min() * 100) if inside.any() else 0.0, 1),
                               "p90_cm": round(float(np.percentile(-gap[inside], 90) * 100) if inside.any() else 0.0, 1),
                               "stretches": [[round(float(tf[a]), 2), round(float(tf[b]), 2)] for a, b in runs],
                               "moved_cm": round(float(moved.max() * 100), 1)}
    if apply:
        n = len(seq.vals)
        ti = np.arange(n) / seq.rate
        tp, tn = np.asarray(w.t_pos)[:2], np.asarray(w.t_neg)[:2]
        my = np.asarray(w.mirror_y)[:2]
        for k in range(2):
            dk = np.stack([np.interp(ti, tf, delta[:, k, j]) for j in range(3)], axis=1)
            a = seq.vals[:, 3 * k:3 * k + 3]
            off = np.where(a >= 0, a * tp[k], a * tn[k])                 # (after the mirror: the target's frame)
            off[:, 1] *= my[k]
            off = off + dk
            off[:, 1] *= my[k]
            a_new = np.where(off >= 0, off / tp[k], off / tn[k])
            lo, hi = _pose_caps()
            seq.vals[:, 3 * k:3 * k + 3] = np.clip(a_new, lo[3 * k:3 * k + 3], hi[3 * k:3 * k + 3])
            if getattr(seq, "raw", None) is not None:                    # (the retarget's layer follows)
                seq.raw["targets"][:, k] += dk
    return report


def _pose_caps():
    """The action's caps on the pose's dims (wrestler.A_LO / A_HI at choreo.POSE_DIMS)."""
    from .wrestler import A_HI, A_LO
    return A_LO[cg.POSE_DIMS], A_HI[cg.POSE_DIMS]
