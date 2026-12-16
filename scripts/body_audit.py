"""Measure the wrestler bodies against the human form: volume and density, joint heights, segment lengths,
breadths, reach and span, girths, mass layout, centre of mass, foot and hand size, joint ranges, and what each
body-shape trait does to them.

    .venv\\Scripts\\python.exe scripts\\body_audit.py [--out runs\\body_audit\\NAME.json]

Run it under the body's switches ($SUMO_DENSITY_GIRTH, $SUMO_LONG_ARMS, $SUMO_GIRDLE, $SUMO_SHOULDER_DROP) to
measure that body. Each body stands straight (every joint at 0, the arms in their rest pose, Wrestler.q_nom) with the pelvis upright; lengths are in m
and as a share of the standing height H measured off the model (sole to the top of the head), which a trait like
Leggy moves away from the body's stated height. docs/body_audit.md compares the numbers with the references.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import mujoco  # noqa: E402
import numpy as np  # noqa: E402

import sumo  # noqa: E402,F401
from sumo.athlete import Athlete, Modifiers, body_for  # noqa: E402
from sumo import limb_shape  # noqa: E402
from sumo.env import SumoEnv  # noqa: E402

BODIES = [  # (name, height m, mass kg, modifiers)
    ("human75", 1.78, 75.0, {}),          # an average man: should land on the textbook ratios
    ("lightest", 1.68, 97.0, {}), ("median", 1.84, 160.0, {}), ("Akebono", 2.04, 230.0, {}),
    ("Konishiki", 1.84, 285.0, {}),
    ("median+leggy", 1.84, 160.0, {"leg_length": 1.06}),
    ("median+long_reach", 1.84, 160.0, {"arm_length": 1.08}),
    ("median+low_centre", 1.84, 160.0, {"low_centre": 1.25}),
    ("median+low_centre_stumpy", 1.84, 160.0, {"low_centre": 1.25, "leg_length": 0.9}),
    ("median+supple", 1.84, 160.0, {"suppleness": 1.2}),
]
VOX = 0.01   # m, the volume grid


def geom_points_inside(m, d, gid, P):
    """Which of points P (N, 3) lie inside geom gid (capsule, sphere, box, ellipsoid, cylinder)."""
    t, s = m.geom_type[gid], m.geom_size[gid]
    R, c = d.geom_xmat[gid].reshape(3, 3), d.geom_xpos[gid]
    L = (P - c) @ R                  # local
    if t == mujoco.mjtGeom.mjGEOM_SPHERE:
        return (L ** 2).sum(1) < s[0] ** 2
    if t == mujoco.mjtGeom.mjGEOM_CAPSULE:
        z = np.clip(L[:, 2], -s[1], s[1])
        return L[:, 0] ** 2 + L[:, 1] ** 2 + (L[:, 2] - z) ** 2 < s[0] ** 2
    if t == mujoco.mjtGeom.mjGEOM_BOX:
        return (np.abs(L) < s[:3]).all(1)
    if t == mujoco.mjtGeom.mjGEOM_ELLIPSOID:
        return ((L / s[:3]) ** 2).sum(1) < 1
    if t == mujoco.mjtGeom.mjGEOM_CYLINDER:
        return (L[:, 0] ** 2 + L[:, 1] ** 2 < s[0] ** 2) & (np.abs(L[:, 2]) < s[1])
    e = limb_shape.ends(m, d, gid)          # a cone limb ($SUMO_CONE_LIMBS): its round cone, as spheres along it
    if e is not None:
        a, b, ra, rb = e
        ins = np.zeros(len(P), bool)
        for u in np.linspace(0.0, 1.0, 81):
            ins |= ((P - (a + u * (b - a))) ** 2).sum(1) < (ra + u * (rb - ra)) ** 2
        return ins
    return np.zeros(len(P), bool)


def measure(name, h, kg, mods):
    env = SumoEnv(stage="stand", athletes=[Athlete(name=name, body=body_for(h, kg), mods=Modifiers(**mods))])
    env.reset(seed=0)
    w = env.me
    m = w.m
    d = mujoco.MjData(m)
    r = w.root_q
    d.qpos[:] = m.qpos0
    d.qpos[r:r + 3] = (0.0, 0.0, 0.0)
    d.qpos[r + 3:r + 7] = (1.0, 0.0, 0.0, 0.0)
    q = np.array(w.q_nom)          # standing straight: every joint at 0 but the arms' rest
    for i, n in enumerate(w.joint_names):
        if not n.startswith(("shoulder", "elbow")):
            q[i] = 0.0
    d.qpos[w.qadr] = q
    mujoco.mj_kinematics(m, d)
    mujoco.mj_comPos(m, d)
    p = "a_"
    geoms = [g for g in range(m.ngeom) if (m.geom(g).name or "").startswith(p) and m.geom_bodyid[g] > 0]
    sole = 1e9
    for g in geoms:     # the soles' lowest corner
        if m.geom_type[g] == mujoco.mjtGeom.mjGEOM_BOX:
            R, sz = d.geom_xmat[g].reshape(3, 3), m.geom_size[g]
            corners = np.array([[a, b, c] for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)]) * sz
            sole = min(sole, (d.geom_xpos[g] + corners @ R.T)[:, 2].min())
    hg = m.geom(p + "head").id
    top = d.geom_xpos[hg][2] + m.geom_size[hg][0]
    H = top - sole

    def z(v):
        return float(v - sole)

    def bpos(b):
        return d.xpos[m.body(p + b).id]

    def jpos(j):
        return d.xanchor[m.joint(p + j).id]

    out = {"name": name, "stated_h": h, "mass": kg, "H": float(H), "mods": mods}
    # volume: a grid over the body's box, every geom
    lo = np.full(3, np.inf)
    hi = -lo
    for g in geoms:
        e = m.geom_rbound[g]
        lo, hi = np.minimum(lo, d.geom_xpos[g] - e), np.maximum(hi, d.geom_xpos[g] + e)
    axes = [np.arange(a + VOX / 2, b, VOX) for a, b in zip(lo, hi)]
    inside_by = {}
    vol = 0.0
    seg_inside = {}
    for zi in range(len(axes[2])):          # slab by slab (memory)
        X, Y = np.meshgrid(axes[0], axes[1], indexing="ij")
        P = np.stack([X.ravel(), Y.ravel(), np.full(X.size, axes[2][zi])], 1)
        ins = np.zeros(len(P), bool)
        for g in geoms:
            gi = geom_points_inside(m, d, g, P)
            ins |= gi
        vol += ins.sum() * VOX ** 3
        # girths at a few heights: the slab's cross-section area -> equivalent perimeter (convex hull would be better)
        inside_by[round(z(axes[2][zi]), 2)] = (P[ins], ins.sum() * VOX ** 2)
    out["volume_L"] = vol * 1000
    out["density"] = kg / (vol * 1000)
    out["bmi"] = kg / h ** 2

    # joint heights (share of H)
    J = {"ankle": z(jpos("ankle_flex_l")[2]), "knee": z(jpos("knee_l")[2]), "hip": z(jpos("hip_flex_l")[2]),
         "elbow": z(jpos("elbow_l")[2]), "shoulder": z(jpos("shoulder_flex_l")[2]),
         "neck": z(jpos("neck_flex")[2]), "chin": z(d.geom_xpos[hg][2] - m.geom_size[hg][0]),
         "grip": z(d.site_xpos[m.site(p + "hand_l").id][2]),
         "com": z(d.subtree_com[m.body(p + "pelvis").id][2])}
    hand_g = m.geom(p + "hand_l").id
    fa = m.geom(p + "forearm_l").id
    # the wrist: the forearm capsule's far end
    R = d.geom_xmat[fa].reshape(3, 3)
    wrist = d.geom_xpos[fa] - R[:, 2] * m.geom_size[fa][1]
    J["wrist"] = z(wrist[2])
    out["heights"] = {k: v / H for k, v in J.items()}
    out["heights_m"] = J
    S, E, Hs = jpos("shoulder_flex_l"), jpos("elbow_l"), d.site_xpos[m.site(p + "hand_l").id]
    HIP, K, A = jpos("hip_flex_l"), jpos("knee_l"), jpos("ankle_flex_l")
    up, fore, grip = np.linalg.norm(E - S), np.linalg.norm(wrist - E), np.linalg.norm(Hs - wrist)
    thigh, shank = np.linalg.norm(K - HIP), np.linalg.norm(A - K)
    foot = m.geom(p + "foot_l").id
    fl, fw = 2 * m.geom_size[foot][0], 2 * m.geom_size[foot][1]
    hand_r = m.geom_size[hand_g][0]
    Sr, HIPr = jpos("shoulder_flex_r"), jpos("hip_flex_r")
    sh_breadth = abs(S[1] - Sr[1])
    hip_breadth = abs(HIP[1] - HIPr[1])
    arm_grip = up + fore + grip
    out["lengths"] = {"upper_arm": up / H, "forearm": fore / H, "wrist_to_grip": grip / H, "thigh": thigh / H,
                      "shank": shank / H, "ankle_height": J["ankle"] / H, "foot_length": fl / H,
                      "foot_width": fw / H, "fist_diameter": 2 * hand_r / H,
                      "shoulder_joints_apart": sh_breadth / H, "hip_joints_apart": hip_breadth / H,
                      "arm_to_grip": arm_grip / H, "leg": (J["hip"]) / H}
    # spans: arms straight out sideways at shoulder height (the girdle at rest), grip centres and fist edges
    out["spans"] = {"grip_span": (sh_breadth + 2 * arm_grip) / H,
                    "fist_span": (sh_breadth + 2 * (arm_grip + hand_r)) / H}
    # outer breadths from the volume grid: widest point of the trunk at shoulder level and over the hips
    def widest(zz, arms=True):
        key = min(inside_by, key=lambda k: abs(k - zz))
        pts = inside_by[key][0]
        return float(np.ptp(pts[:, 1])) if len(pts) else 0.0

    def depth(zz):
        key = min(inside_by, key=lambda k: abs(k - zz))
        pts = inside_by[key][0]
        pts = pts[np.abs(pts[:, 1]) < 0.5 * sh_breadth]     # the trunk, between the shoulder joints
        return float(np.ptp(pts[:, 0])) if len(pts) else 0.0

    def area(zz, half=None):
        key = min(inside_by, key=lambda k: abs(k - zz))
        pts = inside_by[key][0]
        if half is not None:
            pts = pts[np.abs(pts[:, 1]) < half]
        return len(pts) * VOX ** 2, pts

    def hull_perim(pts):
        if len(pts) < 3:
            return 0.0
        P = np.unique(np.round(pts[:, :2] / VOX).astype(int), axis=0) * VOX
        P = P[np.lexsort((P[:, 1], P[:, 0]))]

        def cross(o, a, b):
            return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
        lower, upper = [], []
        for q in P:
            while len(lower) >= 2 and cross(lower[-2], lower[-1], q) <= 0:
                lower.pop()
            lower.append(q)
        for q in P[::-1]:
            while len(upper) >= 2 and cross(upper[-2], upper[-1], q) <= 0:
                upper.pop()
            upper.append(q)
        hull = np.array(lower[:-1] + upper[:-1])
        return float(np.linalg.norm(np.diff(np.vstack([hull, hull[:1]]), axis=0), axis=1).sum()) + math.pi * VOX

    trunk_half = 0.5 * sh_breadth + 0.02
    zs = {"chest": J["shoulder"] - 0.14 * H / 1.8 * 1.0, "waist": J["hip"] + 0.16 * H / 1.84,
          "hips": J["hip"] - 0.02}
    girths = {}
    no_arms = [g for g in geoms if not any(t in m.geom(g).name for t in ("upper_arm", "forearm", "hand"))]
    X, Y = np.meshgrid(axes[0], axes[1], indexing="ij")
    for k, zz in zs.items():     # the trunk alone (and the thighs at the hips), arms left out, as a tape would
        P = np.stack([X.ravel(), Y.ravel(), np.full(X.size, zz + sole)], 1)
        ins = np.zeros(len(P), bool)
        for g in no_arms:
            ins |= geom_points_inside(m, d, g, P)
        girths[k] = hull_perim(P[ins])
    ua = m.geom(p + "upper_arm_l").id
    th = m.geom(p + "thigh_l").id
    def limb_r(g, at):                  # a capsule's radius; a cone's at `at` of the way from its joint end
        c = limb_shape.cone(m, g)
        return m.geom_size[g][0] if c is None else c[2] + at * (c[3] - c[2])
    girths["upper_arm"] = 2 * math.pi * m.geom_size[ua][0]
    girths["thigh"] = 2 * math.pi * limb_r(th, 0.0)            # cones: the widest, at the hip end
    girths["forearm"] = 2 * math.pi * limb_r(fa, 0.0)          # at the elbow end
    girths["calf"] = 2 * math.pi * limb_r(m.geom(p + "shin_l").id, 0.25)   # the calf's widest, a quarter down
    out["girths_m"] = girths
    out["breadths"] = {"chest_outer": widest(J["shoulder"] - 0.05) / H,
                       "belly_depth": depth(zs["waist"]) / H, "chest_depth": depth(zs["chest"]) / H}
    # mass layout
    seg = {}
    for b in range(m.nbody):
        n = m.body(b).name
        if n.startswith(p):
            key = n[len(p):].replace("_l", "").replace("_r", "")
            seg[key] = seg.get(key, 0.0) + float(m.body_mass[b])
    out["mass_kg"] = seg
    out["mass_share"] = {k: v / kg for k, v in seg.items()}
    # joint ranges (rad -> deg), the left side
    rng = {}
    for jn in w.joint_names:
        jid = m.joint(p + jn).id
        rng[jn] = [round(math.degrees(v), 1) for v in m.jnt_range[jid]]
    out["ranges_deg"] = rng
    out["rest_arm_deg"] = {n: round(math.degrees(float(w.q_nom[w.joint_names.index(n)])), 1)
                           for n in ("shoulder_flex_l", "shoulder_abd_l", "shoulder_rot_l", "elbow_l")}
    # side split (matawari): both hips at full abduction, legs straight
    abd_max = m.jnt_range[m.joint(p + "hip_abd_l").id][1]
    leg_len = thigh + shank + J["ankle"]
    out["spans"]["leg_split"] = (hip_breadth + 2 * leg_len * math.sin(abd_max)) / H
    out["spans"]["hip_abd_max_deg"] = math.degrees(abd_max)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    ap.add_argument("--only", default=None)
    a = ap.parse_args()
    res = []
    for b in BODIES:
        if a.only and b[0] not in a.only.split(","):
            continue
        r = measure(*b)
        res.append(r)
        print(f"{r['name']:26s} H {r['H']:.3f} (stated {r['stated_h']:.2f})  {r['volume_L']:.0f} L  "
              f"{r['density']:.2f} kg/L  shoulder {r['heights']['shoulder']:.3f} H  com {r['heights']['com']:.3f} H",
              flush=True)
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, "w") as fh:
            json.dump(res, fh, indent=1)


if __name__ == "__main__":
    main()
