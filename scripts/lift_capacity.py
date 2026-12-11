r"""Can body A hold body B up? A static, controller-free check of a lift (tsuri).

No physics stepping and no controller: A is posed by its own IK (Wrestler.plan) in a lift
posture, feet flat on the clay, belly or chest against B, hands on B's belt; a share s of B's
weight hangs on A through the hands and the trunk contact. Inverse dynamics (mj_inverse,
static: qvel = qacc = 0, A alone) gives the torque every joint needs to hold A's own weight,
the load gives the rest through the Jacobians, and the feet take what reaches the root
(both feet the same sagittal wrench, a symmetric lift). Each joint's need is set against what
its muscles can give at that angle, held still (Muscles.fresh_capacity at qd = 0, the body tune
A plays with, times body stamina's factor). s* is the largest share for which every joint is
within capacity, each hand's pull is within the mawashi grip's hold (GripConfig.max_force_mawashi),
the trunk contact's friction holds, and the feet's centre of pressure stays on the soles.
s* >= 1: A can hold B off the clay (B's feet bear nothing); s* < 1: B's feet must carry the rest.

What is loaded where (B rigid, its own feet's support through its centre of mass while s < 1):
on B, the hands hold the belt (any direction) and A's trunk pushes along its surface's normal
there (leaning back, A's belly faces up and carries weight itself) plus friction up to --mu;
force and moment balance on B leave one free number, the friction over the push, searched per
posture (the row's `v` is the share of the carried weight the trunk contact takes). Each hand's
pull is capped as Wrestler's grip caps it (scaled by A's strength and body stamina). The feet
of the two may not overlap (B's toes point at A) until B is 8 cm up; the stance is symmetric,
so A's feet go outside B's or stop short of them (no foot stepped between B's). A's posture is searched too (random
search, then a local one): crouch, pelvis pitch, head (lean back), stance, where the trunks meet
(height on B), where the hands hold the belt (angle round it from B's front). B's centre of
mass is raised `--raise` m over its standing height (0.02: the moment its feet would unload;
0.12: up off the clay).

Optimistic in that the lift is slow (isometric; a quick stand-up gives less: `--speed`) and
the posture is the best the search finds; pessimistic in that joint limits carry nothing (a
locked knee does in the physics), no step or hop, and B is as rigid as a statue.

Not what the trained policy does, and not what the physics would do with a controller: what the
body could do at best. If s* < 1 against a body the goal says A should lift, the body (muscle
peaks, grip, geometry) is the limit, whatever the policy learns.

usage: .venv\Scripts\python.exe scripts\lift_capacity.py [--a tiny,p25,median,...] [--b p0,p25,p50,p80,p100]
           [--raise 0.02,0.12] [--stamina 1.0] [--accel 0.1] [--speed 0] [--mu M] [--grip N]
           [--evals 400] [--restarts 3] [--need-at 1.0] [--seed 0] [--out runs/lift_capacity/NAME.json] [--detail A:B]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from statistics import NormalDist

import mujoco
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sumo  # noqa: E402,F401  (opts out of power throttling)
from sumo import roster as RO  # noqa: E402

G = 9.81
TRUNK = ("pelvis", "abdomen", "chest")
# the posture search's box: (name, lo, hi)
PARAMS = [
    ("crouch", 0.0, 0.55),      # m the feet come up toward the pelvis (the pelvis sinks)
    ("pitch", -0.6, 0.6),     # rad, pelvis pitch (+ forward)
    ("head_x", -0.5, 0.25),    # m, head target forward of neutral (- leans back)
    ("head_z", -0.5, 0.05),    # m, head target up from neutral
    ("feet_x", -0.30, 0.50),    # m, feet forward of neutral
    ("feet_w", -0.05, 0.35),
    ("stagger", 0.0, 0.7),      # m the left foot steps forward of the right (--need-at only)    # m, feet wider than neutral (each)
    ("phi", 0.9, 2.2),          # rad, hands round B's belt from its front (pi/2: its sides)
]
LO = np.array([p[1] for p in PARAMS])
HI = np.array([p[2] for p in PARAMS])
S_GRID = np.linspace(0.0, 4.0, 401)
TAU_GRID = np.linspace(-1.0, 1.0, 41)     # the trunk contact's friction over its push, x mu
IK_ROUNDS = 8
OUTER = 3


def body(name: str):
    """An eval body by name, or `pNN`: height and weight both at the league's NNth percentile."""
    ev = {n: (hz, wz) for n, hz, wz in RO.eval_bodies(1.0)}
    if name in ev:
        return RO.size_athlete(*ev[name], name=name)
    if not (name.startswith("p") and name[1:].isdigit()):
        raise SystemExit(f"unknown body {name!r}: an eval body or pNN")
    p, zm = int(name[1:]) / 100.0, RO.POP.z_max
    z = -zm if p <= 0 else zm if p >= 1 else max(-zm, min(zm, NormalDist().inv_cdf(p)))
    return RO.size_athlete(z, z, name=name)


def support_down(m, d, g) -> float:
    """Lowest z of geom g (sphere, capsule, ellipsoid, cylinder, box)."""
    R = d.geom_xmat[g].reshape(3, 3)
    s = m.geom_size[g]
    t = m.geom_type[g]
    z = d.geom_xpos[g][2]
    if t == mujoco.mjtGeom.mjGEOM_SPHERE:
        return z - s[0]
    if t == mujoco.mjtGeom.mjGEOM_CAPSULE:
        return z - abs(R[2, 2]) * s[1] - s[0]
    if t == mujoco.mjtGeom.mjGEOM_ELLIPSOID:
        return z - float(np.sqrt(np.sum((R[2, :] * s) ** 2)))
    if t == mujoco.mjtGeom.mjGEOM_CYLINDER:
        return z - abs(R[2, 2]) * s[1] - s[0] * float(np.sqrt(max(0.0, 1.0 - R[2, 2] ** 2)))
    if t == mujoco.mjtGeom.mjGEOM_BOX:
        return z - float(np.sum(np.abs(R[2, :]) * s))
    return z - m.geom_rbound[g]


def _reach_x(m, d, g) -> float:
    """How far geom g reaches along +x from its centre (box, capsule, sphere, ellipsoid)."""
    R = d.geom_xmat[g].reshape(3, 3)
    s = m.geom_size[g]
    t = m.geom_type[g]
    if t == mujoco.mjtGeom.mjGEOM_BOX:
        return float(np.sum(np.abs(R[0, :]) * s))
    if t == mujoco.mjtGeom.mjGEOM_CAPSULE:
        return abs(R[0, 2]) * s[1] + s[0]
    if t == mujoco.mjtGeom.mjGEOM_ELLIPSOID:
        return float(np.sqrt(np.sum((R[0, :] * s) ** 2)))
    return float(m.geom_rbound[g])


def _normal_xz(m, d, g, p) -> tuple[float, float]:
    """Geom g's outward surface normal at (or near) point p, in the x-z plane."""
    c = d.geom_xpos[g]
    if m.geom_type[g] == mujoco.mjtGeom.mjGEOM_CAPSULE:
        ax = d.geom_xmat[g].reshape(3, 3)[:, 2]
        h = m.geom_size[g][1]
        c = c + ax * float(np.clip(np.dot(p - c, ax), -h, h))
    n = np.array([p[0] - c[0], p[2] - c[2]])
    n /= max(float(np.linalg.norm(n)), 1e-9)
    return float(n[0]), float(n[1])


def _nelder_mead(f, x0, step, iters):
    """Minimise f from x0 (Nelder-Mead, a simplex of `step` along each axis)."""
    n = len(x0)
    pts = [x0] + [x0 + step * e for e in np.eye(n)]
    vals = [f(p) for p in pts]
    for _ in range(iters):
        order = np.argsort(vals)
        pts = [pts[i] for i in order]
        vals = [vals[i] for i in order]
        c = np.mean(pts[:-1], axis=0)
        xr = c + (c - pts[-1])
        fr = f(xr)
        if fr < vals[0]:
            xe = c + 2.0 * (c - pts[-1])
            fe = f(xe)
            pts[-1], vals[-1] = (xe, fe) if fe < fr else (xr, fr)
        elif fr < vals[-2]:
            pts[-1], vals[-1] = xr, fr
        else:
            xc = c + 0.5 * (pts[-1] - c)
            fc = f(xc)
            if fc < vals[-1]:
                pts[-1], vals[-1] = xc, fc
            else:
                pts = [pts[0] + 0.5 * (p - pts[0]) for p in pts]
                vals = [vals[0]] + [f(p) for p in pts[1:]]
    i = int(np.argmin(vals))
    return pts[i], vals[i]


def ray_x(m, d, geoms, y, z, start=6.0, sign=1.0):
    """The furthest point along +x (sign 1) / -x (-1) of `geoms` on the line (., y, z): (x, geom),
    or (None, -1) if the line misses them all."""
    best, bg = None, -1
    pnt = np.array([sign * start, y, z])
    vec = np.array([-sign, 0.0, 0.0])
    for g in geoms:
        dist = mujoco.mju_rayGeom(d.geom_xpos[g], d.geom_xmat[g], m.geom_size[g], pnt, vec, m.geom_type[g])
        if dist >= 0:
            x = sign * start - sign * dist
            if best is None or sign * x > sign * best:
                best, bg = x, g
    return best, bg


def ray_y(m, d, geoms, x, z, start=6.0):
    best = None
    pnt = np.array([x, start, z])
    vec = np.array([0.0, -1.0, 0.0])
    for g in geoms:
        dist = mujoco.mju_rayGeom(d.geom_xpos[g], d.geom_xmat[g], m.geom_size[g], pnt, vec, m.geom_type[g])
        if dist >= 0:
            y = start - dist
            best = y if best is None else max(best, y)
    return best


def trunk_geoms(m, w):
    return [int(g) for g in w.geoms if any(m.body(int(m.geom_bodyid[g])).name.endswith("_" + t) for t in TRUNK)]


def park(d, w, at):
    d.qpos[w.root_q:w.root_q + 3] = at
    d.qpos[w.root_q + 3:w.root_q + 7] = (1.0, 0.0, 0.0, 0.0)


class Pair:
    def __init__(self, a_name: str, b_name: str, args):
        from sumo.env import SumoEnv
        self.args = args
        self.env = env = SumoEnv("drills_advanced")
        env.set_athletes([body(a_name), body(b_name)] + env.athletes[2:])
        env.reset(seed=0)
        self.m = m = env.model
        self.A, self.B = env.me, env.opp
        self.mA, self.mB = float(self.A.body.mass), float(self.B.body.mass)
        self.trunkA, self.trunkB = trunk_geoms(m, self.A), trunk_geoms(m, self.B)
        self._forearms = {int(g) for g in self.A.geoms if m.body(int(m.geom_bodyid[g])).name[len(self.A.p):].startswith("forearm")}
        self._legs = {int(g) for w_ in (self.A, self.B) for g in w_.geoms
                      if m.body(int(m.geom_bodyid[g])).name[len(w_.p):].startswith(("thigh", "shin", "foot"))}
        B = self.B
        self.d = mujoco.MjData(m)
        self._b_geometry()
        w = self.A
        self.sites = [w.site[e] for e in ("hand_l", "hand_r")]
        self.hand_body = [int(m.site_bodyid[s]) for s in self.sites]
        self.foot_body = [m.body(w.p + f"foot_{x}").id for x in "lr"]
        self.root_dofs = np.arange(w.root_d, w.root_d + 6)
        self.dadr = np.asarray(w.dadr)
        self.mu = args.mu if args.mu is not None else float(max(m.geom_friction[self.trunkA, 0].max(),
                                                                   m.geom_friction[self.trunkB, 0].max()))
        c = w.muscles.cfg
        self.body_factor = c.body_floor + (1.0 - c.body_floor) * args.stamina
        # the hold's cap as Wrestler's grip computes it: max_force for strength_scale 1.5, scaled
        # with the body's strength and its body stamina (a fresh grip, grip_strength 1)
        self.grip = (args.grip if args.grip is not None else float(env.cfg.grip.max_force_mawashi))             * w.body.strength_scale / 1.5 * self.body_factor / float(B.mods.grip_resist)
        self.names = list(w.joint_names)

    # -- B's standing geometry (its own frame: facing +x, centre of mass at x = 0) --------------
    def _b_geometry(self):
        m, d, A, B = self.m, self.d, self.A, self.B
        d.qpos[:] = m.qpos0
        park(d, A, (50.0, 50.0, 1.0))
        park(d, B, (0.0, 0.0, 0.0))
        d.qpos[B.qadr] = B.q_nom
        mujoco.mj_kinematics(m, d)
        mujoco.mj_comPos(m, d)
        com = d.subtree_com[m.body(B.p + "pelvis").id].copy()
        floor = min(support_down(m, d, int(g)) for g in B.foot_geoms)
        self.b_com_h = com[2] - floor
        self.b_com_local = com.copy()          # B's centre of mass from its root, standing, facing +x
        g = B.mawashi_geom
        belt = d.geom_xpos[g].copy()
        self.b_belt_h = belt[2] - floor
        self.b_belt_dx = belt[0] - com[0]
        self.b_belt_front = (ray_x(m, d, [g], 0.0, belt[2])[0] or belt[0]) - belt[0]
        self.b_belt_side = (ray_y(m, d, [g], belt[0], belt[2]) or 0.0)
        # B's front (toward A) at heights round its centre of mass, as x past the centre of mass
        hs = np.linspace(-0.45, 0.6, 43)
        fr = []
        for h in hs:
            x, _ = ray_x(m, d, self.trunkB, 0.0, com[2] + h)
            fr.append(np.nan if x is None else x - com[0])
        fr = np.array(fr)
        ok = ~np.isnan(fr)
        self.b_front = lambda h: float(np.interp(h, hs[ok], fr[ok]))
        # B's soles as (x past its centre of mass, y, half length, half width), for the feet's overlap
        self.b_feet = [(float(d.geom_xpos[g][0] - com[0]), float(d.geom_xpos[g][1]),
                        _reach_x(m, d, g), float(m.geom_size[g][1])) for g in map(int, B.foot_geoms)]

    # -- one posture ----------------------------------------------------------------------------
    def pose(self, x: np.ndarray, raise_m: float):
        """A posed for parameters x: dict of the posture's geometry, or None if A can't reach it."""
        m, w = self.m, self.A
        p = dict(zip([q[0] for q in PARAMS], x))
        ik = w._ik
        park(ik, self.B, (50.0, -50.0, 1.0))
        t = w.t_center.copy()
        t[2:4, 0] += p["feet_x"]
        st = p["stagger"] if self.args.need_at is not None else 0.0
        t[2, 0] += 0.5 * st
        t[3, 0] -= 0.5 * st
        t[2, 1] += p["feet_w"]
        t[3, 1] -= p["feet_w"]
        t[2:4, 2] += p["crouch"]
        t[4] += (p["head_x"], 0.0, p["head_z"])
        w.pelvis_pitch = float(p["pitch"])
        w.foot_rot = np.zeros((2, 3))
        w.twist, w.gaze = 0.0, np.zeros(2)
        w.q_des = w.q_nom.copy()
        geo = None
        ph = p["phi"]
        x_b = 1.0
        for it in range(OUTER + 1):
            w.targets_local = t.copy()
            for _ in range(IK_ROUNDS):
                w.plan(None)
            q = w.q_des.copy()
            h = 0.5 * w.pelvis_pitch
            ik.qpos[w.root_q:w.root_q + 3] = 0.0
            ik.qpos[w.root_q + 3:w.root_q + 7] = (np.cos(h), 0.0, np.sin(h), 0.0)
            ik.qpos[w.qadr] = q
            mujoco.mj_kinematics(m, ik)
            floor = min(support_down(m, ik, int(g)) for g in w.foot_geoms)
            z_com = floor + self.b_com_h + raise_m
            # B as close as the bodies allow (A's arms aside: the IK moves them round B next)
            x_b, touch = self._close_in(q, w.pelvis_pitch, z_com, self.args.touch)
            if touch is None:
                return None
            belt_x = x_b - self.b_belt_dx            # B faces -x: its offsets flip
            z_belt = floor + self.b_belt_h + raise_m
            hx = belt_x - self.b_belt_front * np.cos(ph)
            hy = self.b_belt_side * np.sin(ph)
            t[0] = (hx, hy, z_belt)
            t[1] = (hx, -hy, z_belt)
            pt, nrm, body, trunk = touch
            # the arch: A's hips (the thighs' roots) this far ahead of its shoulders
            hips = np.mean([ik.xpos[m.body(w.p + f"thigh_{x}").id][0] for x in "lr"])
            shoulders = np.mean([ik.xpos[m.body(w.p + f"upper_arm_{x}").id][0] for x in "lr"])
            geo = dict(q=q, floor=floor, c_b=np.array([x_b, 0.0, z_com]), p_c=pt,
                       contact_body=body, hands_t=t[:2].copy(), n_c=nrm, trunk_touch=trunk,
                       arch=float(hips - shoulders))
        mujoco.mj_kinematics(m, ik)
        hands = ik.site_xpos[self.sites].copy()
        geo["hand_err"] = float(np.linalg.norm(hands - geo["hands_t"], axis=1).max())
        feet = ik.site_xpos[[w.site["foot_l"], w.site["foot_r"]]]
        geo["foot_err"] = float(np.linalg.norm(feet - t[2:4], axis=1).max())
        geo["hands"] = hands
        # A's soles against B's (B faces -x, so its offsets flip): the gap between the nearest
        # pair of rectangles, < 0 where they overlap; B's feet off the clay by then don't count
        gap = 1.0
        if raise_m < 0.08:
            for g in map(int, w.foot_geoms):
                ax_, ay_ = float(ik.geom_xpos[g][0]), float(ik.geom_xpos[g][1])
                ahx, ahy = _reach_x(m, ik, g), float(m.geom_size[g][1])
                for bx, by, bhx, bhy in self.b_feet:
                    dx = abs((geo["c_b"][0] - bx) - ax_) - ahx - bhx
                    dy = abs(-by - ay_) - ahy - bhy
                    gap = min(gap, max(dx, dy))
        geo["feet_gap"] = gap
        geo["pitch"] = w.pelvis_pitch
        return geo

    def _close_in(self, q, pitch, z_com, tol=0.01):
        """B's centre of mass x (pelvis frame, B facing A at height z_com) where A's and B's bodies
        (A's arms aside) first touch, overlapping by tol at most; and that touch: (point, A's
        outward normal in x-z, A's body), the deepest one there. None if they never meet."""
        m, d, A, B = self.m, self.d, self.A, self.B
        arms = {int(g) for g in A.geoms
                if m.body(int(m.geom_bodyid[g])).name[len(A.p):].startswith(("upper_arm", "forearm"))}
        a_set, b_set = set(map(int, A.geoms)) - arms, set(map(int, B.geoms))
        legs = self._legs
        h = 0.5 * pitch
        d.qpos[:] = m.qpos0
        d.qpos[A.root_q:A.root_q + 3] = 0.0
        d.qpos[A.root_q + 3:A.root_q + 7] = (np.cos(h), 0.0, np.sin(h), 0.0)
        d.qpos[A.qadr] = q
        d.qpos[B.qadr] = B.q_nom
        d.qpos[B.root_q + 3:B.root_q + 7] = (0.0, 0.0, 0.0, 1.0)
        cl = self.b_com_local

        def deepest(x):
            d.qpos[B.root_q:B.root_q + 3] = np.array([x, 0.0, z_com]) - np.array([-cl[0], -cl[1], cl[2]])
            mujoco.mj_fwdPosition(m, d)
            best, pen = None, 0.0
            for i in range(d.ncon):
                c = d.contact[i]
                g1, g2 = int(c.geom1), int(c.geom2)
                if g1 in a_set and g2 in b_set:
                    sign, ga = 1.0, g1
                elif g2 in a_set and g1 in b_set:
                    sign, ga = -1.0, g2
                else:
                    continue
                if g1 in legs and g2 in legs:      # legs slide past each other (overlap() caps them)
                    continue
                if -float(c.dist) > pen:
                    pen = -float(c.dist)
                    gb = g2 if ga == g1 else g1
                    best = (c.pos.copy(), sign * np.array(c.frame[:3]), int(m.geom_bodyid[ga]), (ga, gb))
            return pen, best

        lo, hi = -0.3, 2.0
        if deepest(hi)[0] > tol:
            return None, None
        for _ in range(16):
            mid = 0.5 * (lo + hi)
            if deepest(mid)[0] > tol:
                lo = mid
            else:
                hi = mid
        pen, best = deepest(hi)
        if best is None:
            return hi, None
        pt, n3, body, pair_g = best
        n = np.array([n3[0], n3[2]])
        if np.linalg.norm(n) < 0.3:              # a sideways touch carries nothing in x-z
            return hi, None
        n /= np.linalg.norm(n)
        trunk = pair_g[0] in self.trunkA and pair_g[1] in self.trunkB
        return hi, (np.array([pt[0], 0.0, pt[2]]), (float(n[0]), float(n[1])), body, trunk)

    def place(self, d, geo, raise_m, u=1.0):
        """Both wrestlers into MjData d as the check sees them (soles on z = 0, B turned to face A,
        its centre of mass at geo's), A blended from standing by u (1: the lift posture)."""
        m, A, B = self.m, self.A, self.B
        d.qpos[:] = m.qpos0
        if not hasattr(self, "_stand_z"):
            d.qpos[A.root_q:A.root_q + 7] = (0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0)
            d.qpos[A.qadr] = A.q_nom
            mujoco.mj_kinematics(m, d)
            self._stand_z = -min(support_down(m, d, int(g)) for g in A.foot_geoms)
        h = 0.5 * geo["pitch"] * u
        d.qpos[A.qadr] = (1 - u) * A.q_nom + u * geo["q"]
        d.qpos[A.root_q:A.root_q + 3] = (0.0, 0.0, (1 - u) * self._stand_z - u * geo["floor"])
        d.qpos[A.root_q + 3:A.root_q + 7] = (np.cos(h), 0.0, np.sin(h), 0.0)
        cl = self.b_com_local
        c_b = geo["c_b"] + np.array([0.0, 0.0, -geo["floor"] - (1 - u) * raise_m])
        d.qpos[B.root_q:B.root_q + 3] = c_b - np.array([-cl[0], -cl[1], cl[2]])
        d.qpos[B.root_q + 3:B.root_q + 7] = (0.0, 0.0, 0.0, 1.0)          # 180 deg about z
        d.qpos[B.qadr] = B.q_nom

    def overlap(self, geo, raise_m):
        """The deepest overlap of A's and B's geoms (m), the trunks' meeting apart, and the trunks'.
        Flesh gives, so a few cm pass; more and B stands inside A."""
        m, d = self.m, self.d
        self.place(d, geo, raise_m)
        mujoco.mj_fwdPosition(m, d)
        # A's hands hold B's belt (their targets sit on its surface): they may sink in
        hands = {int(g) for g in self.A.geoms if self.m.geom(int(g)).name.endswith(("hand_l", "hand_r"))}
        a_set, b_set = set(map(int, self.A.geoms)) - hands, set(map(int, self.B.geoms))
        ta, tb = set(self.trunkA), set(self.trunkB)
        worst, trunk = 0.0, 0.0
        legs, leg = self._legs, 0.0
        for i in range(d.ncon):
            c = d.contact[i]
            g1, g2 = int(c.geom1), int(c.geom2)
            if not ((g1 in a_set and g2 in b_set) or (g1 in b_set and g2 in a_set)):
                continue
            pen = max(0.0, -float(c.dist))
            if (g1 in ta and g2 in tb) or (g2 in ta and g1 in tb):
                trunk = max(trunk, pen)
            elif (g1 in legs and g2 in legs) or \
                    (g1 in self._forearms and g2 == self.B.mawashi_geom) or (g2 in self._forearms and g1 == self.B.mawashi_geom):
                leg = max(leg, pen)           # (and a gripping forearm resting on B's belt)
            else:
                worst = max(worst, pen)
        # legs pressed together squash further than the rest (thighs): within leg_overlap they count
        # as touching, past it as the overlap
        return max(worst, leg - (self.args.leg_overlap - self.args.overlap)), trunk

    # -- the statics of one posture ---------------------------------------------------------------
    def need_of(self, geo):
        """--need-at: k, the multiplier on every muscle (and the grip, which scales with them) that
        the posture needs to carry need_at of B. The feet each take their own wrench (a staggered
        stance is not symmetric): any pair that gives the root what it needs, each within its sole
        (centre of pressure) and its friction, the best found (Nelder-Mead over the 6 ways the
        feet can share it)."""
        m, d, w = self.m, self.d, self.A
        args = self.args
        d.qpos[:] = m.qpos0
        park(d, self.B, (50.0, -50.0, 1.0))
        h = 0.5 * geo["pitch"]
        d.qpos[w.root_q:w.root_q + 3] = (0.0, 0.0, -geo["floor"])
        d.qpos[w.root_q + 3:w.root_q + 7] = (np.cos(h), 0.0, np.sin(h), 0.0)
        d.qpos[w.qadr] = geo["q"]
        d.qvel[:] = 0.0
        d.qacc[:] = 0.0
        flags = m.opt.disableflags
        m.opt.disableflags = flags | mujoco.mjtDisableBit.mjDSBL_CONSTRAINT
        try:
            mujoco.mj_inverse(m, d)
        finally:
            m.opt.disableflags = flags
        need0 = d.qfrc_inverse.copy()
        lift = np.array([0.0, 0.0, -geo["floor"]])
        hands, p_c, c_b = geo["hands"] + lift, geo["p_c"] + lift, geo["c_b"] + lift

        def jac(bid, pt):
            jp, jr = np.zeros((3, m.nv)), np.zeros((3, m.nv))
            mujoco.mj_jac(m, d, jp, jr, pt, bid)
            return jp, jr

        Jh = [jac(b, hands[i])[0] for i, b in enumerate(self.hand_body)]
        Jc = jac(geo["contact_body"], p_c)[0]
        cols = []
        for i, b in enumerate(self.foot_body):
            pt = d.geom_xpos[int(w.foot_geoms[i])].copy()
            pt[2] = 0.0
            jp, jr = jac(b, pt)
            cols += [jp[0], jp[1], jp[2], jr[0], jr[1], jr[2]]
        F = np.array(cols).T                                    # (nv, 12): Fx Fy Fz Mx My Mz, left then right
        root, jd = self.root_dofs, self.dadr
        _, _, vt = np.linalg.svd(F[root])
        Nsp = vt[6:].T                                          # (12, 6): what the feet can trade unseen
        g0 = int(w.foot_geoms[0])
        hl, hw = 0.9 * float(m.geom_size[g0, 0]), 0.9 * float(m.geom_size[g0, 1])
        mu = float(m.geom_friction[g0, 0]) / np.sqrt(2.0)
        S = float(args.need_at)
        W = self.mB * G
        r_h = hands.mean(axis=0) - c_b
        r_c = p_c - c_b
        nx, nz = geo["n_c"]
        tx, tz = -nz, nx
        cap = w.muscles.fresh_capacity(geo["q"], np.full(len(self.names), args.speed))[0] * self.body_factor
        cap = cap / (1.0 + args.accel)
        total = (self.mA + S * self.mB) * G

        def foot_violation(f):
            v = 0.0
            for i in (0, 6):
                fx, fy, fz, mx, my, mz = f[i:i + 6]
                v = max(v, -fz, abs(fx) - mu * fz, abs(fy) - mu * fz, abs(mx) - hw * fz,
                        abs(my) - hl * fz, abs(mz) - 0.5 * mu * hl * fz)
            return v / total

        best = None
        for tau_k in np.linspace(-1.0, 1.0, 11):
            tau_ = tau_k * self.mu
            cx, cz = nx + tau_ * tx, nz + tau_ * tz
            den = cx * (r_c[2] - r_h[2]) + cz * (r_h[0] - r_c[0])
            if abs(den) < 1e-6:
                continue
            n = W * r_h[0] / den
            if n < 0.0:
                continue
            fh = np.array([n * cx / 2.0, 0.0, -(W - n * cz) / 2.0]) * S
            fc = np.array([-n * cx, 0.0, -n * cz]) * S
            req = need0 - (Jh[0].T @ fh + Jh[1].T @ fh + Jc.T @ fc)
            fp, *_ = np.linalg.lstsq(F[root], req[root], rcond=None)
            a = (req - F @ fp)[jd]
            Bm = -(F @ Nsp)[jd]
            grip_k = float(np.linalg.norm(fh)) / self.grip

            def obj(z):
                tau = a + Bm @ z
                c = np.where(tau >= 0, cap[0], cap[1])
                return max(float(np.max(np.abs(tau) / c)), grip_k) + 50.0 * max(0.0, foot_violation(fp + Nsp @ z))

            z, val = _nelder_mead(obj, np.zeros(6), 0.05 * total, 400)
            if foot_violation(fp + Nsp @ z) > 1e-3:
                continue
            if best is None or val < best["k"]:
                tau = a + Bm @ z
                c = np.where(tau >= 0, cap[0], cap[1])
                ratio = np.abs(tau) / c
                f = fp + Nsp @ z
                j = int(np.argmax(ratio))
                best = dict(k=round(float(val), 3), s=-float(val), grip_k=round(grip_k, 3),
                            v=round(float(n * cz / W), 2), normal=(round(nx, 2), round(nz, 2)),
                            why="grip" if grip_k >= ratio[j] else f"{self.names[j]} {'+' if tau[j] >= 0 else '-'}",
                            ratios={self.names[i]: round(float(ratio[i]), 3) for i in range(len(ratio))},
                            signs={self.names[i]: int(np.sign(tau[i])) for i in range(len(ratio))},
                            grip_n=round(float(np.linalg.norm(fh)), 0),
                            front_share=round(float(f[2] / max(f[2] + f[8], 1e-9)), 2))
        return best

    def capacity_of(self, geo):
        """s* for this posture (over the contact's share v), and what limits it."""
        if self.args.need_at is not None:
            return self.need_of(geo)
        m, d, w = self.m, self.d, self.A
        args = self.args
        d.qpos[:] = m.qpos0
        park(d, self.B, (50.0, -50.0, 1.0))
        h = 0.5 * geo["pitch"]
        d.qpos[w.root_q:w.root_q + 3] = (0.0, 0.0, -geo["floor"])      # the soles on z = 0
        d.qpos[w.root_q + 3:w.root_q + 7] = (np.cos(h), 0.0, np.sin(h), 0.0)
        d.qpos[w.qadr] = geo["q"]
        d.qvel[:] = 0.0
        d.qacc[:] = 0.0
        flags = m.opt.disableflags
        m.opt.disableflags = flags | mujoco.mjtDisableBit.mjDSBL_CONSTRAINT
        try:
            mujoco.mj_inverse(m, d)
        finally:
            m.opt.disableflags = flags
        need0 = d.qfrc_inverse.copy()
        lift = np.array([0.0, 0.0, -geo["floor"]])
        hands = geo["hands"] + lift
        p_c = geo["p_c"] + lift
        c_b = geo["c_b"] + lift

        def jac(bid, pt):
            jp, jr = np.zeros((3, m.nv)), np.zeros((3, m.nv))
            mujoco.mj_jac(m, d, jp, jr, pt, bid)
            return jp, jr

        Jh = [jac(b, hands[i])[0] for i, b in enumerate(self.hand_body)]
        Jc = jac(geo["contact_body"], p_c)[0]
        foot_pts, Jf = [], []
        for i, b in enumerate(self.foot_body):
            g = int(w.foot_geoms[i])
            pt = d.geom_xpos[g].copy()
            pt[2] = 0.0
            foot_pts.append(pt)
            jp, jr = jac(b, pt)
            Jf.append((jp, jr))
        # each foot the same (Fx, Fz, My): the generalized force of one unit of each, both feet
        F_cols = np.zeros((m.nv, 3))
        for jp, jr in Jf:
            F_cols[:, 0] += jp[0]
            F_cols[:, 1] += jp[2]
            F_cols[:, 2] += jr[1]
        # what the clay can add that the root never sees: the feet pushed apart / together by equal
        # and opposite sideways friction, and twisted by equal and opposite torsion (the sole's
        # contacts sliding), both per unit of a foot's load and within its friction
        mu_f = float(m.geom_friction[int(w.foot_geoms[0]), 0])
        jd = self.dadr
        side = (Jf[0][0][1] - Jf[1][0][1])[jd]
        twist = (Jf[0][1][2] - Jf[1][1][2])[jd] * 0.5 * float(m.geom_size[int(w.foot_geoms[0]), 0])
        combos = np.array([(a, b) for a in np.linspace(-1, 1, 9) for b in (-1.0, 0.0, 1.0)
                           if abs(a) + abs(b) <= 1.0]) * mu_f
        extra = combos[:, 0:1] * side[None, :] + combos[:, 1:2] * twist[None, :]       # (C, joints)
        W = self.mB * G
        r_h = hands.mean(axis=0) - c_b
        r_c = p_c - c_b
        nx, nz = geo["n_c"]                     # A's trunk surface's outward normal there (x-z)
        tx, tz = -nz, nx                         # its tangent, upward when the normal faces B
        sole_half = float(m.geom_size[int(w.foot_geoms[0]), 0]) * 0.9
        cap = w.muscles.fresh_capacity(geo["q"], np.full(len(self.names), args.speed))[0] * self.body_factor
        cap = cap / (1.0 + args.accel)
        root = self.root_dofs
        jd = self.dadr

        def feet(rhs):
            sol, *_ = np.linalg.lstsq(F_cols[root], rhs[root], rcond=None)
            return sol, float(np.abs(F_cols[root] @ sol - rhs[root]).max())

        f0, res0 = feet(need0)
        T0 = need0 - F_cols @ f0
        best = None
        for tau_k in TAU_GRID:
            # on B (per unit s): the contact N (n + tau t), the hands (hx, hz) between them, its
            # weight W carried: force and moment balance about B's centre of mass give N
            tau_ = tau_k * self.mu
            cx, cz = nx + tau_ * tx, nz + tau_ * tz
            den = cx * (r_c[2] - r_h[2]) + cz * (r_h[0] - r_c[0])
            if abs(den) < 1e-6:
                continue
            n = W * r_h[0] / den                                          # trunk contact's push per unit s
            if n < 0.0:
                continue
            v = n * cz / W                                                # the share of W the contact carries
            fh = np.array([n * cx / 2.0, 0.0, -(W - n * cz) / 2.0])       # on A, each hand
            fc = np.array([-n * cx, 0.0, -n * cz])                        # on A, the trunk contact
            load = Jh[0].T @ fh + Jh[1].T @ fh + Jc.T @ fc
            f1, res1 = feet(-load)
            T1 = -load - F_cols @ f1
            Fz = f0[1] + S_GRID * f1[1]
            tau_c = (T0[jd][None, None, :] + S_GRID[None, :, None] * T1[jd][None, None, :]
                     + np.maximum(Fz, 0.0)[None, :, None] * extra[:, None, :])                 # (C, S, joints)
            c_c = np.where(tau_c >= 0, cap[0], cap[1])
            r_c_ = np.abs(tau_c) / np.maximum(c_c, 1e-9)
            pick = np.argmin(r_c_.max(axis=2), axis=0)                                          # per s, the clay's best
            tau = tau_c[pick, np.arange(len(S_GRID))]
            ratio = r_c_[pick, np.arange(len(S_GRID))]
            joint_ok = ratio.max(axis=1) <= 1.0
            grip = S_GRID * float(np.linalg.norm(fh))
            grip_ok = grip <= self.grip
            My = f0[2] + S_GRID * f1[2]
            cop = -My / np.maximum(Fz, 1e-9)
            bal_ok = (Fz > 0) & (np.abs(cop) <= sole_half)
            ok = joint_ok & grip_ok & bal_ok
            if args.need_at is not None:
                # required strength: carrying need_at of B, the joints' need over capacity (the
                # strength multiplier the worst one wants) and the grip's; balance must hold there
                i_n = int(np.argmin(np.abs(S_GRID - args.need_at)))
                if not bal_ok[i_n]:
                    continue
                k_j = ratio[i_n]
                k = float(k_j.max())
                if best is None or k < best["k"]:
                    best = dict(k=round(k, 3), s=-k, grip_k=round(float(grip[i_n] / self.grip), 3),
                                v=round(float(v), 2), normal=(round(nx, 2), round(nz, 2)),
                                why=f"{self.names[int(np.argmax(k_j))]} {'+' if tau[i_n, int(np.argmax(k_j))] >= 0 else '-'}",
                                ratios={self.names[j]: round(float(k_j[j]), 3) for j in range(len(k_j))},
                                signs={self.names[j]: int(np.sign(tau[i_n, j])) for j in range(len(k_j))},
                                grip_n=round(float(grip[i_n]), 0), cop=round(float(cop[i_n]), 3))
                continue
            s_star = float(S_GRID[ok].max()) if ok.any() else -1.0
            if best is None or s_star > best["s"]:
                k = min(np.searchsorted(S_GRID, max(s_star, 0.0)) + 1, len(S_GRID) - 1)
                why = []
                if not joint_ok[k]:
                    j = int(np.argmax(ratio[k]))
                    why.append(f"{self.names[j]} {'+' if tau[k, j] >= 0 else '-'}")
                if not grip_ok[k]:
                    why.append("grip")
                if not bal_ok[k]:
                    why.append("balance")
                i_s = max(0, np.searchsorted(S_GRID, max(s_star, 0.0)))
                top = np.argsort(-ratio[i_s])[:4]
                best = dict(s=s_star, v=round(float(v), 2), normal=(round(nx, 2), round(nz, 2)), why=", ".join(why) or "s grid top",
                            near={self.names[j]: round(float(ratio[i_s, j]), 2) for j in top},
                            grip_n=round(float(grip[i_s]), 0), push_n=round(float(n * S_GRID[i_s]), 0),
                            cop=round(float(cop[i_s]), 3), feet_res=round(max(res0, res1), 1))
        return best

    def score(self, x, raise_m):
        bad = -1e9 if self.args.need_at is not None else -1.0
        geo = self.pose(x, raise_m)
        if geo is None or geo["hand_err"] > 0.04 or geo["foot_err"] > 0.03 or geo["feet_gap"] < 0.0:
            return bad, None, geo
        if self.args.lift_form and (not geo["trunk_touch"] or geo["arch"] < self.args.arch):
            return bad, None, geo
        worst, trunk = self.overlap(geo, raise_m)
        if worst > self.args.overlap or trunk > self.args.trunk_overlap:
            return bad, None, geo
        r = self.capacity_of(geo)
        if r is None:
            return bad, None, geo
        r.update(arch=round(geo["arch"], 3), overlap=round(worst, 3), trunk_overlap=round(trunk, 3), feet_gap=round(geo["feet_gap"], 3), b_ahead=round(float(geo["c_b"][0]), 3),
                 hand_err=round(geo["hand_err"], 3))
        return r["s"], r, geo

    def search(self, raise_m, evals, rng, restarts=1):
        best = (-1e9, None, None)
        for _ in range(restarts):
            got = self._search(raise_m, evals, rng)
            if best[1] is None or got[0] > best[0]:
                best = got
        return best

    def _search(self, raise_m, evals, rng):
        n0 = max(evals // 2, 20)
        pop = []
        for _ in range(n0):
            x = LO + rng.random(len(LO)) * (HI - LO)
            s, r, _ = self.score(x, raise_m)
            pop.append((s, x, r))
        pop.sort(key=lambda t: -t[0])
        s_b, x_b, r_b = pop[0]
        step = 0.15
        for i in range(evals - n0):
            base = pop[i % 3][1] if i < 30 else x_b
            x = np.clip(base + rng.normal(0, step, len(LO)) * (HI - LO), LO, HI)
            s, r, _ = self.score(x, raise_m)
            if s > s_b:
                s_b, x_b, r_b = s, x, r
            if i % 40 == 39:
                step *= 0.7
        return s_b, x_b, r_b


def write_replays(args):
    """--replays-from: each pairing's best posture (the lowest k, or highest s*, over the files
    given) as a replay: A in the lift posture, B a statue where the check put it (facing A, raised),
    held for a few seconds after a second's blend from standing. For the replay grid."""
    import glob
    from sumo.replay import export_replay
    best = {}
    for f in sorted(glob.glob(args.replays_from)):
        for r in json.load(open(f))["rows"]:
            if r.get("posture") is None or (args.b and r["b"] not in args.b.split(",")):
                continue
            key = (r["a"], r["b"], r["raise_m"])
            better = (lambda o: r["k"] < o["k"]) if "k" in r else (lambda o: r["s"] > o["s"])
            if key not in best or better(best[key]):
                best[key] = r
    os.makedirs(args.replays_out, exist_ok=True)
    order = [n.strip() for n in args.a.split(",")]
    for (a, b, rz), r in sorted(best.items(), key=lambda kv: (kv[0][2], order.index(kv[0][0]) if kv[0][0] in order else 99)):
        pair = Pair(a, b, args)
        x = np.array([r["posture"][q[0]] for q in PARAMS])
        geo = pair.pose(x, rz)
        m = pair.m
        d = mujoco.MjData(m)
        frames, n_blend, n_hold, dt = [], 30, 120, 1.0 / 30.0
        for k in range(n_blend + n_hold):
            u = min(1.0, k / n_blend)
            pair.place(d, geo, rz, u * u * (3.0 - 2.0 * u))
            mujoco.mj_kinematics(m, d)
            frames.append(np.concatenate([[k * dt], d.xpos[1:].ravel(), d.xquat[1:].ravel()]))
        what = (f"k {r['k']:.2f} (strength needed to hold B off the clay)" if "k" in r
                else f"s* {r['s']:.2f} (share of B held)")
        near = r.get("ratios") or r.get("near") or {}
        top = sorted(near.items(), key=lambda t: -t[1])[:4]
        note = (f"{a} {pair.mA:.0f} kg holds {b} {pair.mB:.0f} kg, raised {rz * 100:.0f} cm: {what}; "
                f"the touch carries {r.get('v', 0):.0%}, grip {r.get('grip_n', 0):.0f} N; "
                + ", ".join(f"{j} {v:.2f}" for j, v in top))
        path = os.path.join(args.replays_out, f"{int(rz * 100):02d}cm_{order.index(a) if a in order else 9}_{a}_vs_{b}.json")
        export_replay(pair.env, frames, path, {"stage": "lift_capacity", "note": note, "goal_shown": "lift"})
        print("wrote", path, "|", note)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--a", default="tiny,p25,median,p75,giant,tall_light,short_heavy")
    ap.add_argument("--b", default="p0,p25,p50,p80,p100")
    ap.add_argument("--raise", dest="raise_", default="0.02,0.12")
    ap.add_argument("--stamina", type=float, default=1.0, help="body stamina (strength x 0.4 + 0.6 x this)")
    ap.add_argument("--accel", type=float, default=0.1, help="margin for lifting B upward: capacity / (1 + this)")
    ap.add_argument("--speed", type=float, default=0.0, help="joint speed (rad/s) the capacity is read at")
    ap.add_argument("--mu", type=float, default=None, help="trunk contact friction (default: the geoms')")
    ap.add_argument("--grip", type=float, default=None, help="N per hand at strength_scale 1.5 (default: max_force_mawashi)")
    ap.add_argument("--evals", type=int, default=400)
    ap.add_argument("--restarts", type=int, default=3)
    ap.add_argument("--need-at", type=float, default=None,
                    help="instead of s*: the strength multiplier (k, on every muscle) the best posture needs to carry "
                         "this share of B (1: off the clay), and each joint's need over its capacity there")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default=None)
    ap.add_argument("--no-lift-form", dest="lift_form", action="store_false",
                    help="drop the lift's form: B's weight on A's trunk (belly / chest, not head or legs), back arched")
    ap.add_argument("--arch", type=float, default=0.0, help="m A's hips must be ahead of its shoulders (the arch)")
    ap.add_argument("--touch", type=float, default=0.01,
                    help="m the bodies may sink into each other where B is pressed against A (flesh, bellies squashing)")
    ap.add_argument("--leg-overlap", type=float, default=0.05, help="m the two's legs may squash into each other")
    ap.add_argument("--overlap", type=float, default=0.03, help="m two bodies' geoms may overlap (flesh), trunks apart")
    ap.add_argument("--trunk-overlap", type=float, default=0.06, help="m the trunks may press into each other")
    ap.add_argument("--replays-from", default=None, help="glob of result files: write each pairing's best posture as a replay")
    ap.add_argument("--replays-out", default=os.path.join("runs", "lift_capacity", "replays"))
    args = ap.parse_args()
    if args.replays_from:
        write_replays(args)
        return
    raises = [float(r) for r in args.raise_.split(",")]
    a_names, b_names = args.a.split(","), args.b.split(",")
    out = args.out or os.path.join("runs", "lift_capacity", time.strftime("%Y%m%d_%H%M%S") + ".json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    rows = []
    for a in a_names:
        for b in b_names:
            pair = Pair(a, b, args)
            for rz in raises:
                t0 = time.time()
                rng = np.random.default_rng(args.seed)
                s, x, r = pair.search(rz, args.evals, rng, args.restarts)
                row = dict(a=a, b=b, a_kg=round(pair.mA, 1), b_kg=round(pair.mB, 1), raise_m=rz, s=s,
                           kg=round(max(s, 0) * pair.mB, 1), posture=None if x is None else {k[0]: round(float(v), 3) for k, v in zip(PARAMS, x)},
                           **{k: v for k, v in (r or {}).items() if k != "s"})
                rows.append(row)
                if args.need_at is not None:
                    print(f"{a:>12} {pair.mA:6.1f} kg  {b:>5} {pair.mB:6.1f} kg  raise {rz:.2f}  k {-s:5.2f}"
                          f"  grip {(r or {}).get('grip_k')}  worst {(r or {}).get('why')}"
                          f"  [{time.time() - t0:.0f} s]", flush=True)
                    continue
                print(f"{a:>12} {pair.mA:6.1f} kg  {b:>5} {pair.mB:6.1f} kg  raise {rz:.2f}  s* {s:5.2f}"
                      f"  ({row['kg']:6.1f} kg)  limit: {(r or {}).get('why', 'no posture')}"
                      f"  near {(r or {}).get('near', {})}  [{time.time() - t0:.0f} s]", flush=True)
            with open(out, "w") as f:
                json.dump(dict(args=vars(args), rows=rows), f, indent=1)
    print("wrote", out)


if __name__ == "__main__":
    main()
