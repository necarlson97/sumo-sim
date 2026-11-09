"""Export recorded episodes as JSON for the Godot viewer (godot_viewer/).

Coordinates are converted from MuJoCo (z up, x forward) to Godot (y up):
    godot = (x, z, -y)
which is a proper rotation, so quaternions convert the same way on their
vector part: (w, x, y, z) -> (w, x, z, -y).

"faces" carries what the viewer needs to animate each wrestler's face; the
expressions themselves are worked out in godot_viewer/face.gd. "events" carries
grips and impacts for the viewer's event icons (godot_viewer/event_icons.gd).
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


GRIP_FIELDS = ["body", "force", "stamina", "slip_mm"]
MOTION_FIELDS = ["drive", "push", "facing", "leg", "inside_l", "inside_r"]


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
    # per wrestler: resting face, body stamina per frame, and the moments it was
    # hit ([t, "l"/"r" side of its body]) or struck / grabbed the opponent
    faces = []
    log = getattr(env, "face_log", None)
    if log and len(log[0]["stamina"]) == len(frames):
        for w, f in zip(env.wrestlers, log):
            face = w.athlete.face
            faces.append({"prefix": w.p, "name": w.athlete.name,
                          "eyes": face[0] if face else None, "mouth": face[1] if face else None, **f})
    # per wrestler, for the viewer's event icons:
    #   grips      per frame, GRIP_FIELDS for the left hand then the right: the
    #              body held (index, -1 = none), force / that hold's max, grip
    #              stamina, and mm the hold slipped during the frame
    #   grip_ends  {t, hand "l"/"r", why "release" (let go) / "break" (torn away)}
    #   impacts    {t, body, local (point in that body's frame), region, by (the
    #              attacking wrestler's index, None for anything else), with (the
    #              attacker's part that landed it), and once over: peak N, drain}
    #   touches    {t, part, at (world point), kind "down" (not a foot) / "out" (a
    #              foot outside the ring), outside}
    #   motion     per frame, MOTION_FIELDS (two-wrestler bouts): m/s toward the
    #              opponent, N pushing them with head / torso / arms, facing them
    #              (+1 .. -1), N leg-on-leg, each hand's hold inside their arms
    #              (1 / 0, -1 none); see SumoEnv._motion_row
    # and "result": how the episode ended ({t, truncated, the stage's info}).
    events = []
    elog = getattr(env, "event_log", None)
    if elog and len(elog[0]["grips"]) == len(frames):
        for w, e in zip(env.wrestlers, elog):
            events.append({"prefix": w.p, "grips": [[x for hand in f for x in hand] for f in e["grips"]],
                           "grip_ends": e["grip_ends"],
                           "impacts": [{**imp, "local": _pos(imp["local"])} for imp in e["impacts"]],
                           "touches": [{**tc, "at": _pos(tc["at"])} for tc in e["touches"]],
                           "motion": e["motion"]})
    data = {"dt": env.dt, "ring_radius": env.cfg.ring_radius,
            "bodies": [m.body(i).name for i in range(1, m.nbody)],
            "geoms": geoms, "frames": out_frames, "faces": faces,
            "events": events, "grip_fields": GRIP_FIELDS, "motion_fields": MOTION_FIELDS, "result": getattr(env, "result", None), "meta": meta or {}}
    with open(path, "w") as fh:
        json.dump(data, fh, separators=(",", ":"))
