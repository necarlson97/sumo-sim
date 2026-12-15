"""Body glyphs: a wrestler's body as a flat front view of capsules, for the viewer's
little body icons (godot_viewer/body_glyph.gd).

The body is built the way the simulation builds it (body.scene_xml), stood in its
neutral pose, and each geom is projected onto the plane the wrestler faces from:
a capsule stays a capsule (its axis's ends, its radius), a sphere becomes a disc
(both ends the same) and a box (the feet) the capsule that fits its front face. So
the icons keep the 3D bodies' proportions, and two drawn at the same scale compare
in size as the bodies do.

A glyph is a list of [ax, ay, bx, by, r] in metres: x to the viewer's right (the
wrestler's left, as if facing them), y up from the ground; trunk first, then head,
arms and legs.
"""
from __future__ import annotations

import functools

import numpy as np

from sumo.athlete import Athlete

ORDER = ("mawashi", "abdomen", "chest", "head", "upper_arm", "forearm", "hand", "thigh", "shin", "foot")


def front_capsules(a: Athlete) -> list[list[float]]:
    """`a`'s body as a front view of capsules (see the module docstring)."""
    import mujoco
    from sumo.body import SceneSpec, scene_xml
    from sumo.config import SimConfig
    m = mujoco.MjModel.from_xml_string(scene_xml(SimConfig(), SceneSpec(1), [a]))
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    out = []
    for g in range(m.ngeom):
        name = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, g) or ""
        if not name.startswith("a_"):
            continue
        part = name[2:].removesuffix("_l").removesuffix("_r")
        if part not in ORDER:
            continue
        pos, size = d.geom_xpos[g], m.geom_size[g]
        axis = d.geom_xmat[g].reshape(3, 3)
        t = m.geom_type[g]
        if t == mujoco.mjtGeom.mjGEOM_CAPSULE:
            e = axis[:, 2] * size[1]
            ends, r = (pos + e, pos - e), size[0]
        elif t == mujoco.mjtGeom.mjGEOM_SPHERE:
            ends, r = (pos, pos), size[0]
        elif t == mujoco.mjtGeom.mjGEOM_MESH:        # a tapered limb ($SUMO_CONE_LIMBS): its axis, mean radius
            from sumo import limb_shape
            e = limb_shape.ends(m, d, g)
            if e is None:
                continue
            ends, r = (e[0], e[1]), 0.5 * (e[2] + e[3])
        elif t == mujoco.mjtGeom.mjGEOM_BOX:
            # its front face's half-extents along world y (across) and z (up)
            hy = float(np.abs(axis[1, :]) @ size)
            hz = float(np.abs(axis[2, :]) @ size)
            r = min(hy, hz)
            e = np.array([0.0, hy - r, 0.0]) if hy >= hz else np.array([0.0, 0.0, hz - r])
            ends = (pos + e, pos - e)
        else:
            continue
        (a0, a1) = ends
        out.append((ORDER.index(part), [round(float(a0[1]), 4), round(float(a0[2]), 4),
                                        round(float(a1[1]), 4), round(float(a1[2]), 4), round(float(r), 4)]))
    out.sort(key=lambda o: o[0])
    return [c for _, c in out]


def size_t(hz: float, wz: float) -> list[float]:
    """Where a size (league z) sits in the league, 0 (smallest) .. 1 (biggest), per
    height and weight: what the viewer colours a made-up wrestler by (Style.size_skin)."""
    from sumo import roster
    zm = roster.POP.z_max
    return [round(min(max(0.5 + 0.5 * z / zm, 0.0), 1.0), 3) for z in (hz, wz)]


@functools.lru_cache(maxsize=1)
def eval_body_glyphs() -> dict:
    """The gate's test bodies (roster.eval_bodies at difficulty 1, which are also the
    body teacher's regions): name -> {"glyph", "size_t", "height_cm", "weight_kg"}."""
    from sumo import roster
    out = {}
    for name, hz, wz in roster.eval_bodies(1.0):
        a = roster.size_athlete(hz, wz)
        out[name] = {"glyph": front_capsules(a), "size_t": size_t(hz, wz),
                     "height_cm": round(100.0 * a.body.height, 1), "weight_kg": round(a.body.mass, 1)}
    return out
