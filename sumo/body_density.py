"""Segment masses and radii that fill each part of a rikishi at flesh density.

The default body (body.py) sets each part's mass from fixed shares of the total
(de Leva's, for an average man) and its thickness separately from `build`, so the
two never meet: measured as the union of its colliders, the median rikishi
(184 cm, 160 kg) is 206 L, 0.78 kg/L, its trunk 0.53 kg/L, and tall heavy bodies
go as low as 0.56 (0.35 in the trunk), while human flesh is ~1.0 (sumo wrestlers
measured by underwater weighing too). The trunk came out ~1.5-3x too big for its
mass, the limbs thin for theirs, the head ~10 kg.

This model (`$SUMO_DENSITY_GIRTH`, off by default) builds the body from the mass:

- An athletic man of the same height (BMI `LEAN_BMI`) gets de Leva's shares; that
  is head, hands and feet whole, and the base of every other part.
- The rest of the mass (`mass - lean`) is laid on as `EXTRA_SHARE`: trunk 52 %,
  legs 33 %, arms 15 %, roughly where DXA puts fat in heavy men (a judgement:
  no published segment masses for sumo), with the forearms' share raised for a sumo
  wrestler's grip-trained forearms (2026-12-15, docs/body_audit.md: at 1 % a side they
  came out 29 cm round on the median, a lean man's forearm with a little fat).
- Each limb capsule's radius is solved so it holds its part's mass at `RHO`; the
  three trunk capsules (belt, belly, chest) keep the lean / massive proportions
  `build` picks and are scaled together until their union holds the trunk's mass.
- Shoulder joints sit `SHOULDER_IN` inside the chest capsule's side (0.23-0.29 H apart
  over the roster's range; the default body's sat 1 cm outside it, 0.28-0.34 H, and a
  protracted girdle carried the arm off the chest), hips just outside the thighs. The
  hanging arms then angle out round the belly: Wrestler.q_nom's shoulder abduction is
  each body's `rest_abduction`.
"""
from __future__ import annotations

import math
import os

import numpy as np

from . import baked

def _blend(var: str, default: float = 0.0) -> float:
    v = baked.get(var)
    return default if v == "" else min(1.0, max(0.0, float(v)))


# `$SUMO_DENSITY_GIRTH` is a blend K in [0, 1] (1: this model; 0.5: radii and masses halfway from the default
# body's), for easing the girth in under a trained policy. `$SUMO_GIRTH_B` sets wrestler B's apart (default: A's):
# B's frozen policies learned on the default body.
BLEND = _blend("SUMO_DENSITY_GIRTH")
# `$SUMO_B_NEW_BODY` (2026-12-16, docs/body_change_checklist.md section 8; off until B's dummies are judged on it):
# wrestler B built and tuned exactly as A (girth, belly, shoulder drop, belt cloth, cone limbs; body_tune.HUMAN, the
# girdle free), for B's dummies learned on the new body (runs/dummies/new_body). Off: B the old body, PAST.
B_NEW = os.environ.get("SUMO_B_NEW_BODY", "") not in ("", "0")
BLEND_B = BLEND if B_NEW else _blend("SUMO_GIRTH_B", BLEND)
ENABLED = BLEND > 0.0 or BLEND_B > 0.0


# Shoulder height (`$SUMO_SHOULDER_DROP`, off by default): the default body's shoulder joints sit 0.24 k over
# the chest body's origin, 0.833 H standing, while a person's glenohumeral centre is ~0.80-0.81 H (acromion
# 0.818 H, Drillis & Contini; the joint a few cm under it; the neck, chin and sternoclavicular point already
# match). Dropped, they sit at 0.19 k (0.806 H), the collarbone (girdle.SC at 0.22 k) running a little down to
# them, and with the girth model SHOULDER_IN is measured from the chest capsule's side at the joint's own height
# (from its middle the joint sat 0.3-2.5 cm outside the rounded chest). "1": wrestler A only (B's frozen policies
# learned on the old shoulders, as B holds its girdle at 0); "both": B too.
_DROP = baked.get("SUMO_SHOULDER_DROP")
SHOULDER_Z, SHOULDER_Z_DROP = 0.24, 0.19     # x k, over the chest body's origin
CHEST_AXIS_Z = 0.13                          # x k, the chest capsule's axis over that origin (body.py)


def shoulder_dropped(prefix: str) -> bool:
    return _DROP not in ("", "0") and (prefix != "b_" or _DROP == "both" or B_NEW)


def shoulder_z(prefix: str) -> float:
    """The shoulder joint's height over the chest body's origin, per unit k."""
    return SHOULDER_Z_DROP if shoulder_dropped(prefix) else SHOULDER_Z


def blend_for(prefix: str) -> float:
    """The girth blend of the wrestler whose geoms start with `prefix` ("b_": wrestler B)."""
    return BLEND_B if prefix == "b_" else BLEND
# test knob (2026-12-14, the arm-centre comparison): the hands' target box stays centred where the old
# resting arm hang (config's shoulder_abd nominal) put the hands, though the arms rest at rest_abduction
OLD_ARM_CENTRE = os.environ.get("SUMO_OLD_ARM_CENTRE", "") not in ("", "0")
# test knob (2026-12-15, look only so far): hip joints at a human spacing, ~0.10 H apart (each HIP_HALF of the
# 1.80 m model's height from the midline, times k) whatever the thighs' girth; heavy thighs then overlap, and
# body.py stops the two thighs colliding. `$SUMO_HIP_NARROW=1` (or the half spacing as a share of H, e.g. 0.055)
_HN = baked.get("SUMO_HIP_NARROW")
HIP_HALF = 0.0 if _HN in ("", "0") else (0.05 if _HN == "1" else float(_HN))
# With the hips narrowed the legs angle out to keep the feet where they stood (Wrestler.q_nom, 3-6 deg), which put the
# wide stance that much nearer the abduction stop: untrained, stand_perturbed leaned on it 6.7 % of leg-steps (1.3 %
# before; runs/body_change/hip_stops_*.txt). `$SUMO_HIP_ABD_SHIFT` (2026-12-15) opens each hip's abduction end by its
# own neutral offset (Wrestler.abd_shift: q_hi, the hip envelope, the model's range); to fold into the narrow hips.
HIP_ABD_SHIFT = bool(HIP_HALF) and os.environ.get("SUMO_HIP_ABD_SHIFT", "") not in ("", "0")


def wide_hip_spacing(k: float, sg_thigh: float) -> float:
    """The girth solve's hip spacing (sg units): the hip joint a thigh's radius plus 3 cm out, 12.6 cm at least."""
    return max(0.126 * k, 0.09 * sg_thigh + 0.03 * k) / 0.12


def hip_spacing(k: float, default: float) -> float:
    """sg["hip_spacing"] (the hip joint's offset is 0.12 times it): `default` unless $SUMO_HIP_NARROW."""
    return HIP_HALF * 1.80 * k / 0.12 if HIP_HALF else default

# Arm length (`$SUMO_LONG_ARMS`, off by default; both wrestlers). The default arm, shoulder joint to
# elbow 0.30 m and elbow to the hand sphere's centre 0.29 m at 1.80 m, is ~12 % short of the human
# one: Drillis & Contini's upper arm 0.186 H (0.335 m) and forearm 0.146 H (0.263 m) plus ~0.07 m
# on to a fist's grip centre (0.333 m). ARM_K lengthens both, through the same `ka` and hand-target
# box that Long Reach's arm_length scales, so it stacks with the trait.
LONG_ARMS = baked.get("SUMO_LONG_ARMS") not in ("", "0")
ARM_K = 1.13


def arm_k() -> float:
    """Base arm length on top of the trait's (1 with the switch off)."""
    return ARM_K if LONG_ARMS else 1.0

# Belly depth (`$SUMO_BELLY_DEPTH=K[,LIFT]`, off by default; A only, with the girth model on). The girth solve keeps
# the trunk's lean / massive proportions, which gives heavy bodies a belly as wide as a sumo wrestler's but much
# shallower: Akebono's front 0.27 m ahead of the abdomen's axis against the default body's 0.40 and the photos'
# (res://girth_compare.tscn, 2026-12-15). The belly deepens with the BMI past BELLY_BMI0, BELLY_DR a BMI unit (x K;
# m at 1.80 m), the width kept: the capsule's radius grows by dr while its half length shrinks by dr, its back stays
# put (it moves forward dr), so the front comes 2 dr forward; and it rises LIFT x dr (1: its bottom stays where it
# was, off the belt). K 1 takes Akebono's front about halfway to the default body's and gives the short heavy ones
# (Takakeisho, 54 BMI) as much (the default body's own depth followed height, so it barely deepened them). The
# extra volume is not taken off elsewhere: the trunk drops below RHO (~0.93 kg/L on the heaviest; a judgement).
BELLY_BMI0 = 35.0     # kg/m^2: lighter bodies keep the girth model's belly
BELLY_DR = 0.0015     # m of radius per BMI unit past BELLY_BMI0, at 1.80 m
BELLY_HL_KEEP = 0.8   # at most this share of the half length goes (MuJoCo refuses a zero-length capsule: BMI ~74+ at K 1.2)


def _belly_depth():
    v = baked.get("SUMO_BELLY_DEPTH")
    if v in ("", "0"):
        return 0.0, 1.0
    parts = [float(x) for x in v.split(",")]
    return parts[0], (parts[1] if len(parts) > 1 else 1.0)


BELLY_DEPTH, BELLY_LIFT = _belly_depth()


def belly_deepen(r: float, x: float, k: float, height: float, mass: float) -> tuple[float, float, float, float]:
    """(radius, forward shift, half length, rise) of the abdomen capsule under `$SUMO_BELLY_DEPTH`, from its
    radius `r` and forward shift `x`."""
    hl = 0.07 * k
    dr = BELLY_DEPTH * BELLY_DR * k * max(0.0, mass / height ** 2 - BELLY_BMI0)
    if BELLY_RMAX <= 0.0:
        dr = min(BELLY_HL_KEEP * hl, dr)
    else:                           # the stop eased (no kink in the body), then past the knee BELLY_RMAX_SLOPE of the rate
        dr -= _smooth_max0(dr - BELLY_HL_KEEP * hl, BELLY_HL_SOFT * k)
        past = r + dr - BELLY_RMAX * k
        dr = BELLY_RMAX * k + past - (1.0 - BELLY_RMAX_SLOPE) * _smooth_max0(past, BELLY_RMAX_SOFT * k) - r
    return r + dr, x + dr, hl - dr, BELLY_LIFT * dr


# The belly's knee (`$SUMO_BELLY_RMAX=R,S`, baked 2026-12-20: 0.275,0.3; "0" off, sumo/baked.py). A capsule's
# cross-section is a circle, so the deepest bellies were as tall as deep: Konishiki's (184 cm, 285 kg) 0.67 m deep,
# rising past his chest's axis (his side photo: the fold under the breasts ~1.30 m; res://girth_compare.tscn).
# Past a knee at R m of radius (at 1.80 m) the belly's whole radius (girth model plus deepening) grows at S of its
# rate, bending smoothly (`_smooth_max0` over ±BELLY_RMAX_SOFT), its back, width and bottom kept as the deepening keeps
# them: Konishiki 0.59 m deep, the roster's heaviest (BMI 66-68) 2.4-2.8 cm shallower, BMI 60 and under untouched, and
# heavier still means deeper. (Tried and dropped the same day: a hard ceiling, which made every body past BMI ~75 at a
# height the same; an ellipsoid with the height eased, +9% MuJoCo step, which the knee made unnecessary.)
def _belly_rmax():
    v = baked.get("SUMO_BELLY_RMAX")
    if v in ("", "0"):
        return 0.0, 0.0
    parts = [float(x) for x in v.split(",")]
    return parts[0], (parts[1] if len(parts) > 1 else 0.0)


BELLY_RMAX, BELLY_RMAX_SLOPE = _belly_rmax()
BELLY_RMAX_SOFT = 0.0166  # m (at 1.80 m): the knee's bend, ± round it (as soft as a 6 mm softplus: 4 ln 2 x 6 mm)
BELLY_HL_SOFT = 0.005     # m (at 1.80 m): the half length's stop (BELLY_HL_KEEP) bent the same way, ± round it


def _smooth_max0(x: float, h: float) -> float:
    """max(x, 0) with its corner rounded over |x| < h by a parabola: value and slope continuous, and exactly 0 below
    -h and exactly x above h (so bodies clear of a bend are built to the bit as without it)."""
    return 0.0 if x <= -h else x if x >= h else (x + h) ** 2 / (4.0 * h)


RHO = 1000.0          # kg/m^3, whole-body density of heavy athletes (fat 0.9, muscle 1.06)
LEAN_BMI = 25.0       # the athletic man under the extra mass
EXTRA_SHARE = {       # share of (mass - lean) per segment; limbs per side
    "pelvis": 0.17, "abdomen": 0.22, "chest": 0.13,
    "thigh": 0.15, "shin": 0.015, "upper_arm": 0.05, "forearm": 0.025,
}
_TRUNK = ("pelvis", "abdomen", "chest")
_LIMB = ("upper_arm", "forearm", "thigh", "shin")
# base radii (m, for 1.80 m) of the trunk capsules, as body.py draws them
_TRUNK_R = {"mawashi": 0.14, "abdomen": 0.16, "chest": 0.15}
SHOULDER_IN = 0.03    # m (for 1.80 m): the shoulder joint inside the chest capsule's side
ARM_CLEAR = 0.01      # m: a hanging arm's gap to its own belly at rest (rest_abduction; rest_arm's forearm and hand)
ARM_PRESS = 0.01      # m: how far rest_arm lets the upper arm rest pressed into the belly's flesh


def segment_masses(height: float, mass: float, mass_frac: dict, low_centre: float = 1.0) -> dict[str, float]:
    """kg per segment (limbs per side). Low Centre scales pelvis and thighs, the
    rest following so the total stays `mass`, as body.mass_fractions does."""
    lean = min(mass, LEAN_BMI * height ** 2)
    extra = mass - lean
    out = {s: f * lean + extra * EXTRA_SHARE.get(s, 0.0) for s, f in mass_frac.items()}
    if low_centre != 1.0:
        out = {s: v * (low_centre if s in ("pelvis", "thigh") else 1.0) for s, v in out.items()}
    total = sum(v * (2 if s not in ("pelvis", "abdomen", "chest", "head") else 1) for s, v in out.items())
    return {s: v * mass / total for s, v in out.items()}


def belly_x(r_abdomen: float, k: float) -> float:
    """The belly capsule's forward shift (body.py's formula, in radius terms)."""
    return 0.03 * k + 0.8 * (r_abdomen - 0.20 * k)


def trunk_volume(rm: float, ra: float, rc: float, k: float, n: int = 100) -> float:
    """Union volume (m^3) of the belt, belly and chest capsules, which all lie along
    y: summed over y slices of an x-z grid. ~0.5 % from a fine Monte Carlo."""
    bx = belly_x(ra, k)
    caps = ((0.0, -0.02 * k, 0.10 * k, rm), (bx, 0.16 * k, 0.07 * k, ra), (0.0, 0.41 * k, 0.09 * k, rc))
    R = max(rm, ra, rc)
    xs = np.linspace(-R, bx + R, n)
    zs = np.linspace(-0.02 * k - R, 0.41 * k + R, n)
    X, Z = np.meshgrid(xs, zs)
    dA = (xs[1] - xs[0]) * (zs[1] - zs[0])
    ys = np.linspace(0.0, max(c[2] + c[3] for c in caps), n // 2 + 1)
    area = []
    for y in ys:
        inside = np.zeros_like(X, bool)
        for x0, z0, hl, r in caps:
            e = max(0.0, abs(y) - hl)
            if e < r:
                inside |= (X - x0) ** 2 + (Z - z0) ** 2 < r * r - e * e
        area.append(inside.sum() * dA)
    return 2.0 * float(np.trapezoid(area, ys))


def _capsule_radius(volume: float, length: float) -> float:
    """r with pi r^2 L + 4/3 pi r^3 = volume."""
    r = math.sqrt(volume / (math.pi * length))
    for _ in range(30):
        f = math.pi * r * r * length + 4.0 / 3.0 * math.pi * r ** 3 - volume
        r -= f / (2 * math.pi * r * length + 4 * math.pi * r * r)
    return r


def _trunk_scale(gm: float, ga: float, gc: float, k: float, volume: float, s: float = 1.0) -> float:
    """The scale on the trunk's radii that makes their union `volume`: secant steps on
    log V against log s (V ~ s^2..3), from `s`; ~4 volumes to 0.1 %."""
    def logv(s):
        return math.log(trunk_volume(s * k * _TRUNK_R["mawashi"] * gm, s * k * _TRUNK_R["abdomen"] * ga,
                                     s * k * _TRUNK_R["chest"] * gc, k, n=_N_SLICE))
    target = math.log(volume)
    x0, f0 = math.log(s), logv(s) - target
    x1 = x0 - f0 / 2.5
    for _ in range(8):
        f1 = logv(math.exp(x1)) - target
        if abs(f1) < 1e-3 or f1 == f0:
            break
        x0, f0, x1 = x1, f1, x1 - f1 * (x1 - x0) / (f1 - f0)
    return math.exp(x1)


_N_SLICE = 64     # trunk_volume's grid at build time (0.3 % off the fine one)
_N_OVERLAP = 36   # limb_overlap's (the overlap is ~10 % of the body; ~2 % off the fine one)


def limb_overlap(sg: dict, k: float, ka: float, kl: float, n: int = _N_OVERLAP, sz: float = SHOULDER_Z) -> float:
    """Volume (m^3) the arms and thighs share with the trunk in the neutral pose
    (counted in both, so the trunk is grown by it): a grid over the trunk's box."""
    rm, ra, rc = (_TRUNK_R[s] * sg[s] for s in ("mawashi", "abdomen", "chest"))
    bx = belly_x(ra, k)
    trunk = ((0.0, -0.02 * k, 0.10 * k, rm), (bx, 0.16 * k, 0.07 * k, ra), (0.0, 0.41 * k, 0.09 * k, rc))
    y_sh, y_hip = 0.24 * sg["shoulder_spacing"], 0.12 * sg["hip_spacing"]
    z_sh = 0.52 * k if sz == SHOULDER_Z else (0.28 + sz) * k
    limbs = []    # vertical capsules: (y, z_top, z_bottom, r), both sides
    for y in (y_sh, -y_sh):
        limbs += [(y, z_sh, z_sh - 0.27 * ka, 0.06 * sg["upper_arm"]),
                  (y, z_sh - 0.30 * ka, z_sh - 0.52 * ka, 0.05 * sg["forearm"])]
    for y in (y_hip, -y_hip):
        limbs.append((y, -0.07 * k, -0.05 * k - 0.40 * kl, 0.09 * sg["thigh"]))
    R = max(rm, ra, rc)
    xs = np.linspace(-R, bx + R, n)
    ys = np.linspace(-0.10 * k - R, 0.10 * k + R, n)
    zs = np.linspace(-0.02 * k - R, 0.41 * k + R, n)
    X, Y, Z = np.meshgrid(xs, ys, zs, indexing="ij")
    in_trunk = np.zeros(X.shape, bool)
    for x0, z0, hl, r in trunk:
        e = np.maximum(0.0, np.abs(Y) - hl)
        in_trunk |= (X - x0) ** 2 + (Z - z0) ** 2 + e ** 2 < r * r
    in_limb = np.zeros(X.shape, bool)
    for y0, zt, zb, r in limbs:
        e = np.maximum(0.0, np.maximum(Z - zt, zb - Z))
        in_limb |= X ** 2 + (Y - y0) ** 2 + e ** 2 < r * r
    dv = (xs[1] - xs[0]) * (ys[1] - ys[0]) * (zs[1] - zs[0])
    return float((in_trunk & in_limb).sum() * dv)


def girth(k: float, ka: float, kl: float, shape: dict, masses: dict, sz: float = SHOULDER_Z) -> dict[str, float]:
    """body.py's `sg` (radius multipliers, height scale included) for these masses.
    `shape` is body.segment_girth's (the trunk's proportions and the foot); `sz` shoulder_z's."""
    gm, ga, gc = shape["mawashi"], shape["abdomen"], shape["chest"]
    sg = {"foot": shape["foot"] * k}
    lengths = {"upper_arm": 0.27 * ka, "forearm": 0.22 * ka, "thigh": 0.40 * kl - 0.02 * k, "shin": 0.38 * kl - 0.02 * k}
    base = {"upper_arm": 0.06, "forearm": 0.05, "thigh": 0.09, "shin": 0.06}
    for seg in _LIMB:
        sg[seg] = _capsule_radius(masses[seg] / RHO, lengths[seg]) / base[seg]
    vol = sum(masses[s] for s in _TRUNK) / RHO
    shared, s = 0.0, 1.0
    for _ in range(3):           # the trunk's size moves the shoulders, so the overlap
        s = _trunk_scale(gm, ga, gc, k, vol + shared, s)
        sg.update(mawashi=s * k * gm, abdomen=s * k * ga, chest=s * k * gc)
        r_chest = _TRUNK_R["chest"] * sg["chest"]
        if sz == SHOULDER_Z:
            sg["shoulder_spacing"] = (0.09 * k + r_chest - SHOULDER_IN * k) / 0.24
        else:            # the chest's side at the joint's own height
            dz = (sz - CHEST_AXIS_Z) * k
            side = 0.09 * k + math.sqrt(max(r_chest * r_chest - dz * dz, 0.0))
            sg["shoulder_spacing"] = (side - SHOULDER_IN * k) / 0.24
        sg["hip_spacing"] = hip_spacing(k, wide_hip_spacing(k, sg["thigh"]))
        shared = limb_overlap(sg, k, ka, kl, sz=sz)
    return sg


REST_ARM = ("shoulder_flex", "shoulder_abd", "shoulder_rot", "elbow")
# rest_arm's weights (residuals in m): the hand's height and fore-aft place, its pull in toward the plain hang, the
# clearances, and each joint's pull toward its nominal angle per rad (abduction dearest, so the elbow and the
# upper arm's turn carry the hand round the belly before the whole arm swings out)
REST_W = {"hand": 1.0, "hand_in": 0.3, "clear": 10.0,
          "shoulder_flex": 0.05, "shoulder_abd": 0.12, "shoulder_rot": 0.03, "elbow": 0.02}


def rest_arm(m, prefix: str, nominal: dict[str, float]) -> dict[str, float]:
    """The resting arm's joint angles (left; the right mirrors them: flex and elbow as they are, abd and rot through
    their mirrored axes) for a body whose belly is in the plain hang's way. The hand rests where the nominal arm
    hangs it, as high and as far forward, pulled in only until it and the forearm are ARM_CLEAR off the belly,
    belt and chest, the upper arm lying at most ARM_PRESS into the belly (the elbow hangs at the belly's widest, so
    an upper arm held clear swung the whole arm out: Konishiki 46 deg, 33 pressed 2 cm); the arm's four joints are
    solved for that by least squares (`mujoco.minimize`), every other joint at `nominal` and the girdle at 0. Light
    bodies get the nominal arm."""
    import mujoco
    from mujoco import minimize
    d = mujoco.MjData(m)
    d.qpos[:] = m.qpos0
    for n, v in nominal.items():
        d.qpos[m.joint(prefix + n).qposadr] = v
    adr = [int(m.joint(prefix + n + "_l").qposadr[0]) for n in REST_ARM]
    q0 = np.array([nominal[n + "_l"] for n in REST_ARM])
    lo = np.array([m.jnt_range[m.joint(prefix + n + "_l").id][0] for n in REST_ARM])
    hi = np.array([m.jnt_range[m.joint(prefix + n + "_l").id][1] for n in REST_ARM])
    hand = m.site(prefix + "hand_l").id
    G = {g: m.geom(prefix + g).id for g in ("upper_arm_l", "forearm_l", "hand_l", "abdomen", "mawashi", "chest")}
    pairs = [(a, b) for a in ("upper_arm_l", "forearm_l", "hand_l") for b in ("abdomen", "mawashi")]
    pairs += [("forearm_l", "chest"), ("hand_l", "chest")]
    need = np.array([-ARM_PRESS if a == "upper_arm_l" else ARM_CLEAR for a, _ in pairs])
    ft = np.zeros(6)
    mujoco.mj_kinematics(m, d)
    h0 = d.site_xpos[hand].copy()
    w = np.array([REST_W[n] for n in REST_ARM])

    def one(q):
        d.qpos[adr] = q
        mujoco.mj_kinematics(m, d)
        h = d.site_xpos[hand]
        gaps = [mujoco.mj_geomDistance(m, d, G[a], G[b], 1.0, ft) for a, b in pairs]
        return np.concatenate([REST_W["hand"] * (h[[0, 2]] - h0[[0, 2]]), [REST_W["hand_in"] * (h[1] - h0[1])],
                               REST_W["clear"] * np.maximum(0.0, need - np.array(gaps)), w * (q - q0)])

    if (one(q0)[3:3 + len(pairs)] == 0.0).all():
        return dict(zip(REST_ARM, q0))
    x, _ = minimize.least_squares(q0, lambda X: np.stack([one(c) for c in X.T], axis=1),
                                  bounds=(lo, hi), verbose=0, max_iter=200)
    return dict(zip(REST_ARM, (float(v) for v in x)))


def rest_abduction(m, prefix: str, nominal: dict[str, float], top: float = 1.2) -> float:
    """The least shoulder abduction (rad, both sides; at least the nominal one) at which the left arm,
    every other joint at `nominal` (joint name -> angle), hangs ARM_CLEAR off its own belly: upper arm
    and forearm against the abdomen, by bisection on a scratch copy of model `m`."""
    import mujoco
    d = mujoco.MjData(m)
    d.qpos[:] = m.qpos0
    for n, v in nominal.items():
        d.qpos[m.joint(prefix + n).qposadr] = v
    abd = m.joint(prefix + "shoulder_abd_l").qposadr
    belly = m.geom(prefix + "abdomen").id
    arm = [m.geom(prefix + g).id for g in ("upper_arm_l", "forearm_l")]
    ft = np.zeros(6)

    def gap(a):
        d.qpos[abd] = a
        mujoco.mj_kinematics(m, d)
        return min(mujoco.mj_geomDistance(m, d, g, belly, 1.0, ft) for g in arm)

    lo = nominal["shoulder_abd_l"]
    if gap(lo) >= ARM_CLEAR:
        return lo
    hi = top
    if gap(hi) < ARM_CLEAR:
        return hi
    for _ in range(14):
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if gap(mid) < ARM_CLEAR else (lo, mid)
    return hi


# ---------------------------------------------------------------------- soft bellies (docs/soft_belly.md)
# `$SUMO_SOFT_BELLY` (2026-12-17; baked in 2026-12-19, "0" off; "1" wrestler A, "both" B too, as does $SUMO_B_NEW_BODY): each
# wrestler's belly and chest contacts as soft as their own fat. MuJoCo's contact force is mass-normalised (at rest a
# contact r deep holds F = k r / R, R ~ (1 - d) / d / m, k = 1 / (dmax tc zeta)^2), so the tissue table's one solref
# made heavy bellies the stiffer ones. Here depth for a given force follows the fat layer h: with s = h / h_ref and m
# the part's contact mass, width x s and timeconst x sqrt(s m / m_ref), from the median body's values, which the data
# sets (two median bellies ~6 cm at 1 kN, firming at the abdomen's depth; the chest half the belly's give).
_SOFT = baked.get("SUMO_SOFT_BELLY")
FAT_RHO = 900.0        # kg/m^3
LEAN_FAT = 0.12        # body fat share of the athletic man under the extra mass
# the part's effective mass at its front, pushed straight in (measured 2026-12-17 on the eval and pNN bodies, both
# wrestlers, the pair placed touching: belly 0.381-0.406 x body mass, chest 0.265-0.310)
CONTACT_MASS = {"abdomen": 0.385, "chest": 0.285}
# the median body (1.84 m, 160 kg): its fat layer (m), and the part's solref (timeconst, dampratio) / solimp at it
SOFT_REF = {"abdomen": {"h": 0.043, "mass": 160.0, "solref": (0.15, 0.8), "solimp": (0.7, 0.95, 0.10)},
            "chest":   {"h": 0.031, "mass": 160.0, "solref": (0.106, 1.0), "solimp": (0.8, 0.95, 0.05)}}


def soft_belly(prefix: str) -> bool:
    return _SOFT not in ("", "0") and (prefix != "b_" or _SOFT == "both" or B_NEW)


def fat_layer(height: float, mass: float, part: str, r: float, hl: float) -> float:
    """m of fat over the `part` capsule (radius r, half length hl): the extra mass this model lays on the segment
    (fat) plus LEAN_FAT of the lean man's share there, as an outer shell of the capsule's volume."""
    from .body import MASS_FRAC
    lean = min(mass, LEAN_BMI * height ** 2)
    fat = (mass - lean) * EXTRA_SHARE.get(part, 0.0) + LEAN_FAT * lean * MASS_FRAC[part]
    L = 2.0 * hl + 4.0 / 3.0 * r                     # the cylinder with the capsule's volume
    return r - float(np.sqrt(max(r * r - fat / FAT_RHO / (np.pi * L), (0.3 * r) ** 2)))


def soft_tissue(height: float, mass: float, part: str, r: float, hl: float) -> tuple[tuple, tuple]:
    """(solref, solimp) for wrestler `part` ("abdomen" / "chest") of this body, its capsule r, hl."""
    ref = SOFT_REF[part]
    s = fat_layer(height, mass, part, r, hl) / ref["h"]
    m = mass / ref["mass"]                           # contact masses are a fixed share of the body's
    tc, zeta = ref["solref"]
    dmin, dmax, w = ref["solimp"]
    return (max(0.01, tc * float(np.sqrt(s * m))), zeta), (dmin, dmax, max(0.004, w * s))
