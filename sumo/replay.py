"""Export recorded episodes as JSON for the Godot viewer (godot_viewer/).

Coordinates are converted from MuJoCo (z up, x forward) to Godot (y up):
    godot = (x, z, -y)
which is a proper rotation, so quaternions convert the same way on their
vector part: (w, x, y, z) -> (w, x, z, -y).
"""
from __future__ import annotations

import json

import mujoco
import numpy as np

_GEOM_TYPES = {
    mujoco.mjtGeom.mjGEOM_SPHERE: "sphere",
    mujoco.mjtGeom.mjGEOM_CAPSULE: "capsule",
    mujoco.mjtGeom.mjGEOM_BOX: "box",
}


def _pos(p):
    return [round(float(p[0]), 4), round(float(p[2]), 4), round(float(-p[1]), 4)]


def _quat(q):   # -> Godot Quaternion(x, y, z, w)
    return [round(float(q[1]), 4), round(float(q[3]), 4), round(float(-q[2]), 4), round(float(q[0]), 4)]


def export_replay(env, frames: list[np.ndarray], path: str, meta: dict | None = None):
    m = env.model
    nb = m.nbody - 1
    geoms = []
    for g in range(m.ngeom):
        t = _GEOM_TYPES.get(int(m.geom_type[g]))
        if t is None or m.geom_bodyid[g] == 0:
            continue
        size = m.geom_size[g]
        if t == "box":   # half extents -> Godot box size (x, z, y)
            sz = [2 * size[0], 2 * size[2], 2 * size[1]]
        elif t == "capsule":
            sz = [size[0], 2 * size[1] + 2 * size[0]]     # radius, total height
        else:
            sz = [size[0]]
        geoms.append({"body": int(m.geom_bodyid[g]) - 1, "type": t, "size": [round(float(s), 4) for s in sz],
                      "pos": _pos(m.geom_pos[g]), "quat": _quat(m.geom_quat[g]),
                      "rgba": [round(float(c), 3) for c in m.geom_rgba[g]],
                      "name": m.geom(g).name})
    out_frames = []
    for f in frames:
        t = float(f[0])
        xpos = f[1:1 + 3 * nb].reshape(nb, 3)
        xquat = f[1 + 3 * nb:].reshape(nb, 4)
        out_frames.append({"t": round(t, 3), "p": [_pos(p) for p in xpos], "q": [_quat(q) for q in xquat]})
    data = {"dt": env.dt, "ring_radius": env.cfg.ring_radius,
            "bodies": [m.body(i).name for i in range(1, m.nbody)],
            "geoms": geoms, "frames": out_frames, "meta": meta or {}}
    with open(path, "w") as fh:
        json.dump(data, fh, separators=(",", ":"))
