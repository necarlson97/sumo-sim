"""The sole as a box, whatever MuJoCo made of it: a plain box sole is its own geom frame; a
rounded one (body.SOLE_ROUND) is a convex mesh, which MuJoCo turns to its inertia axes. Here,
so posture / shikiri / gait (which wrestler imports) can use it without an import cycle."""
from __future__ import annotations

import mujoco
import numpy as np


def sole_frame(m, d, g) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Sole geom `g` as the box it is built on: centre (world), axes (3x3 columns: toes,
    left, up) and half sizes. A box sole is its own geom frame. A rounded sole
    (body.SOLE_ROUND) is a mesh, whose geom frame MuJoCo aligns to its inertia axes (its
    long axis comes out as z): its box is the foot body's frame (the sole is built
    unrotated in it) with the geom's half sizes turned back into it."""
    if m.geom_type[g] != mujoco.mjtGeom.mjGEOM_MESH:
        return d.geom_xpos[g], d.geom_xmat[g].reshape(3, 3), m.geom_size[g]
    return d.geom_xpos[g], d.xmat[m.geom_bodyid[g]].reshape(3, 3), sole_half_of(m, g)


def sole_half_of(m, g) -> np.ndarray:
    """Half sizes (toes, left, up) of sole geom `g`'s box (see sole_frame)."""
    if m.geom_type[g] != mujoco.mjtGeom.mjGEOM_MESH:
        return m.geom_size[g]
    Rbg = np.zeros(9)
    mujoco.mju_quat2Mat(Rbg, m.geom_quat[g])
    return np.abs(Rbg.reshape(3, 3)) @ m.geom_size[g]


def sole_round(m, g) -> float:
    """Edge radius of sole geom `g` (0 for a box sole)."""
    if m.geom_type[g] != mujoco.mjtGeom.mjGEOM_MESH:
        return 0.0
    from .body import SOLE_ROUND
    return SOLE_ROUND * float(sole_half_of(m, g)[2])
