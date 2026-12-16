"""Tapered limbs (`$SUMO_CONE_LIMBS`, off by default): thighs, shins and forearms as straight round cones (the convex
hull of a sphere at each end of the segment) rather than capsules, their radii from human measurements.

The radii (2026-12-15, docs/body_audit.md "Tapered limbs"):
  forearm  elbow end = the upper arm's radius, wrist end = ANSUR II wrist circumference
  shin     knee end  = ANSUR II calf circumference, ankle end = ANSUR II ankle circumference
  thigh    knee end  = the shin's knee, hip end = THIGH_K x ANSUR II thigh circumference, capped so the thigh's
           side stays THIGH_CLEAR inside the belt's (so the belt can be gripped from the front standing and the side
           crouched: the line-of-sight check that chose the cap is in the body audit)
ANSUR II's men (4082, Gordon et al. 2014) are fitted as log(girth) ~ log(height) + log(weight) and extrapolated past
its heaviest man (144 kg). THIGH_K 1.21: the hip end that gives the thigh the flesh outside the belt and belly that a
thigh widest at the buttock crease (ANSUR's thigh girth) would show, measured on the five grid bodies (1.18-1.22).

Masses: shins and forearms weigh their cone at DENSITY (they overlap nothing), the trunk (pelvis, abdomen, chest, by
their shares) taking up the difference so the whole body's mass stands; thighs keep the girth model's mass, as half or
more of a thigh cone lies inside the pelvis and belly colliders (space the trunk's mass already fills). Inertia
follows each cone's shape at its mass. Off ("" / "0"): capsules. "1": wrestler A only (B's frozen policies learned on
capsules, as B keeps the PAST body); "both": B too.

In MuJoCo each cone is a convex mesh (`<mesh>` asset per wrestler and part, vertices in the limb body's frame, so
the geom sits where the capsule did) plus a `<numeric name="{geom}_cone">` of (z joint end, z far end, r joint
end, r far end, the capsule radius it replaced): `cone(m, g)` reads it, so code that measures a collider
(the reach observation, grips' skin, thuds, the replay export) needs only the model.
"""
from __future__ import annotations

import math
import os

import numpy as np

from . import baked, body_density

_V = baked.get("SUMO_CONE_LIMBS")
PARTS = ("thigh", "shin", "forearm")

# log(girth m) = a + b log(height m) + c log(mass kg), ANSUR II men (rmse 0.03-0.04 in log)
ANSUR = {"calf": (-2.6050, -0.3149, 0.4156),
         "ankle": (-2.7198, 0.0586, 0.2733),
         "wrist": (-2.7397, 0.2551, 0.1933),
         "thigh": (-2.7141, -0.5382, 0.5733)}
THIGH_K = 1.21
DENSITY = 1000.0          # kg/m3, as body_density's
MASS_PARTS = ("shin", "forearm")     # weighed by their cone; the thigh keeps its mass (see the docstring)
TRUNK = ("pelvis", "abdomen", "chest")
THIGH_CLEAR = 0.01        # m: the thigh's side inside the belt's
_RINGS, _AROUND = 6, 24   # the mesh: rings per end's hemisphere, points round each ring (facets within ~2 mm of the cone)


def enabled(prefix: str) -> bool:
    return _V not in ("", "0") and (prefix != "b_" or _V == "both" or body_density.B_NEW)


def ansur_r(what: str, height: float, mass: float) -> float:
    """ANSUR II's fitted girth for this body, as a radius (m)."""
    a, b, c = ANSUR[what]
    return math.exp(a + b * math.log(height) + c * math.log(mass)) / (2.0 * math.pi)


def radii(height: float, mass: float, r_elbow: float, hip_y: float, belt_side: float) -> dict[str, tuple[float, float]]:
    """{part: (joint end radius, far end radius)}. `hip_y` the hip joint's offset from the midline, `belt_side`
    the belt's widest offset (its half-length plus radius)."""
    knee = ansur_r("calf", height, mass)
    top = min(THIGH_K * ansur_r("thigh", height, mass), belt_side - hip_y - THIGH_CLEAR)
    return {"thigh": (max(top, knee), knee),
            "shin": (knee, ansur_r("ankle", height, mass)),
            "forearm": (r_elbow, ansur_r("wrist", height, mass))}


def hull_points(z0: float, z1: float, r0: float, r1: float) -> np.ndarray:
    """Points whose convex hull is the round cone: a sphere of r0 at (0, 0, z0) and of r1 at (0, 0, z1)."""
    pts = []
    for zc, r in ((z0, r0), (z1, r1)):
        pts.append((0.0, 0.0, zc + r))
        pts.append((0.0, 0.0, zc - r))
        for i in range(-_RINGS + 1, _RINGS):
            el = 0.5 * math.pi * i / _RINGS
            for j in range(_AROUND):
                a = 2.0 * math.pi * j / _AROUND
                pts.append((r * math.cos(el) * math.cos(a), r * math.cos(el) * math.sin(a), zc + r * math.sin(el)))
    return np.array(pts)


def asset_xml(name: str, z0: float, z1: float, r0: float, r1: float) -> str:
    v = " ".join(f"{x:.5g}" for x in hull_points(z0, z1, r0, r1).ravel())
    return f'<mesh name="{name}" vertex="{v}"/>'


def numeric_xml(geom: str, z0: float, z1: float, r0: float, r1: float, r_cap: float) -> str:
    return f'<numeric name="{geom}_cone" data="{z0:.6g} {z1:.6g} {r0:.6g} {r1:.6g} {r_cap:.6g}"/>'


def cone(m, g: int):
    """(z joint end, z far end, r joint end, r far end, capsule radius) of a cone geom, in its body's frame; None
    for any other geom."""
    if m.nnumeric == 0 or int(m.geom_type[g]) != _MESH:
        return None
    try:
        return tuple(float(x) for x in m.numeric(m.geom(int(g)).name + "_cone").data)
    except KeyError:
        return None


_MESH = 7    # mujoco.mjtGeom.mjGEOM_MESH


def ends(m, d, g: int):
    """World (joint end centre, far end centre, r joint end, r far end) of a cone geom, or None."""
    c = cone(m, g)
    if c is None:
        return None
    b = int(m.geom_bodyid[g])
    R, p = d.xmat[b].reshape(3, 3), d.xpos[b]
    return p + R[:, 2] * c[0], p + R[:, 2] * c[1], c[2], c[3]


def signed_distance(a: np.ndarray, b: np.ndarray, ra: float, rb: float, p: np.ndarray) -> tuple[float, np.ndarray]:
    """Signed distance (m, + outside) from point p to the round cone (sphere ra at a, rb at b, their hull), and the
    outward normal at the nearest surface point (Quilez's round cone, both ends any size)."""
    ab = b - a
    h = float(np.linalg.norm(ab))
    if h < 1e-9:
        v = p - a
        r = float(np.linalg.norm(v))
        return r - max(ra, rb), (v / r if r > 1e-9 else np.array([0.0, 0.0, 1.0]))
    ax = ab / h
    sb = (ra - rb) / h                     # sin of the side's slope
    if abs(sb) >= 1.0:                     # one sphere holds the other
        c, r = (a, ra) if ra >= rb else (b, rb)
        v = p - c
        n = float(np.linalg.norm(v))
        return n - r, (v / n if n > 1e-9 else ax)
    ca = math.sqrt(1.0 - sb * sb)
    v = p - a
    y = float(v @ ax)                      # along the axis from a
    rad = v - ax * y
    x = float(np.linalg.norm(rad))
    e = rad / x if x > 1e-9 else _perp(ax)
    k = -sb * x + ca * y                   # where along the side the nearest point falls
    if k < 0.0:
        n = float(np.linalg.norm(v))
        return n - ra, (v / n if n > 1e-9 else -ax)
    if k > ca * h:
        w = p - b
        n = float(np.linalg.norm(w))
        return n - rb, (w / n if n > 1e-9 else ax)
    return ca * x + sb * y - ra, ca * e + sb * ax


def _perp(ax: np.ndarray) -> np.ndarray:
    t = np.array([1.0, 0.0, 0.0]) if abs(ax[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    v = np.cross(ax, t)
    return v / np.linalg.norm(v)


def profile(z0: float, z1: float, r0: float, r1: float, n: int = 48) -> list[list[float]]:
    """The cone as the viewer's lathe profile (Style.lathe_profile): [[z, r], ...], z from the joint end's sphere
    centre toward the far end's, past both to the poles (r 0 there)."""
    L = abs(z1 - z0)
    s = np.linspace(0.0, 1.0, 64)
    rs = r0 + (r1 - r0) * s
    z = np.linspace(-r0, L + r1, n)
    r = np.sqrt(np.maximum(0.0, rs[None, :] ** 2 - (z[:, None] - s[None, :] * L) ** 2)).max(1)
    return [[round(float(a), 5), round(float(b), 5)] for a, b in zip(z, r)]


def volume(z0: float, z1: float, r0: float, r1: float) -> float:
    """The round cone's volume (m3), from its lathe profile."""
    pr = np.array(profile(z0, z1, r0, r1, n=600))
    return float(abs(np.trapezoid(np.pi * pr[:, 1] ** 2, pr[:, 0])))


def follow_mass(frac: dict[str, float], total: float, cones: dict, segs: dict) -> dict[str, float]:
    """Mass fractions (per side for limbs) with MASS_PARTS weighing their cones and the trunk taking up the difference."""
    out = dict(frac)
    moved = 0.0
    for part in MASS_PARTS:
        f = DENSITY * volume(*segs[part], *cones[part]) / total
        moved += 2.0 * (f - out[part])
        out[part] = f
    trunk = sum(out[t] for t in TRUNK)
    for t in TRUNK:
        out[t] -= moved * out[t] / trunk
    return out
