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
- The rest of the mass (`mass - lean`) is laid on as `EXTRA_SHARE`: trunk 55 %,
  legs 33 %, arms 12 %, roughly where DXA puts fat in heavy men (a judgement:
  no published segment masses for sumo).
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

ENABLED = os.environ.get("SUMO_DENSITY_GIRTH", "") not in ("", "0")
# test knob (2026-12-14, the arm-centre comparison): the hands' target box stays centred where the old
# resting arm hang (config's shoulder_abd nominal) put the hands, though the arms rest at rest_abduction
OLD_ARM_CENTRE = os.environ.get("SUMO_OLD_ARM_CENTRE", "") not in ("", "0")

# Arm length (`$SUMO_LONG_ARMS`, off by default; both wrestlers). The default arm, shoulder joint to
# elbow 0.30 m and elbow to the hand sphere's centre 0.29 m at 1.80 m, is ~12 % short of the human
# one: Drillis & Contini's upper arm 0.186 H (0.335 m) and forearm 0.146 H (0.263 m) plus ~0.07 m
# on to a fist's grip centre (0.333 m). ARM_K lengthens both, through the same `ka` and hand-target
# box that Long Reach's arm_length scales, so it stacks with the trait.
LONG_ARMS = os.environ.get("SUMO_LONG_ARMS", "") not in ("", "0")
ARM_K = 1.13


def arm_k() -> float:
    """Base arm length on top of the trait's (1 with the switch off)."""
    return ARM_K if LONG_ARMS else 1.0

RHO = 1000.0          # kg/m^3, whole-body density of heavy athletes (fat 0.9, muscle 1.06)
LEAN_BMI = 25.0       # the athletic man under the extra mass
EXTRA_SHARE = {       # share of (mass - lean) per segment; limbs per side
    "pelvis": 0.17, "abdomen": 0.25, "chest": 0.13,
    "thigh": 0.15, "shin": 0.015, "upper_arm": 0.05, "forearm": 0.01,
}
_TRUNK = ("pelvis", "abdomen", "chest")
_LIMB = ("upper_arm", "forearm", "thigh", "shin")
# base radii (m, for 1.80 m) of the trunk capsules, as body.py draws them
_TRUNK_R = {"mawashi": 0.14, "abdomen": 0.16, "chest": 0.15}
SHOULDER_IN = 0.03    # m (for 1.80 m): the shoulder joint inside the chest capsule's side
ARM_CLEAR = 0.01      # m: a hanging arm's gap to its own belly at rest (rest_abduction)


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


def limb_overlap(sg: dict, k: float, ka: float, kl: float, n: int = _N_OVERLAP) -> float:
    """Volume (m^3) the arms and thighs share with the trunk in the neutral pose
    (counted in both, so the trunk is grown by it): a grid over the trunk's box."""
    rm, ra, rc = (_TRUNK_R[s] * sg[s] for s in ("mawashi", "abdomen", "chest"))
    bx = belly_x(ra, k)
    trunk = ((0.0, -0.02 * k, 0.10 * k, rm), (bx, 0.16 * k, 0.07 * k, ra), (0.0, 0.41 * k, 0.09 * k, rc))
    y_sh, y_hip = 0.24 * sg["shoulder_spacing"], 0.12 * sg["hip_spacing"]
    z_sh = 0.52 * k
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


def girth(k: float, ka: float, kl: float, shape: dict, masses: dict) -> dict[str, float]:
    """body.py's `sg` (radius multipliers, height scale included) for these masses.
    `shape` is body.segment_girth's (the trunk's proportions and the foot)."""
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
        sg["shoulder_spacing"] = (0.09 * k + r_chest - SHOULDER_IN * k) / 0.24
        sg["hip_spacing"] = max(0.126 * k, 0.09 * sg["thigh"] + 0.03 * k) / 0.12
        shared = limb_overlap(sg, k, ka, kl)
    return sg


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
