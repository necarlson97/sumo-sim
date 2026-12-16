"""sumo.belt_spots: the belt drill's side grab ($SUMO_BELT_SIDE, Drills.belt_side; behind its A/B).

The belt label (Drills.hand_hold_prior for the belt slot) sent each hand to one spot: the front of B's
mawashi capsule at its end on that hand's side, on the line toward A. On a big belly that spot is inside B's
abdomen (the giant eval body: ~15 cm; median ~2, short_heavy ~5, measured 2026-12-14 with a hand sphere at
each angle round the hips), so the hand met the belly, and B's own arms held forward cover it on any body.
The belt's side and rear side (120-150 degrees round from the front) were clear on every eval body.

Here each hand gets, every step, a spot round the belt on its own side:
  - candidates: the hand's centre just off the mawashi's end cap, its outward normal turned `THETAS` round
    from the direction toward A (0: the old front spot) to the hand's side and back, at the belt's axis
    height and `LIFTS` up (its top edge, where the fingers go over);
  - clear: the hand sphere there `CLEAR` m off every other collider of B (belly, chest, thighs, arms and
    hands where they are now, so arms held forward close the front);
  - chosen: the clear one with the least turn (most frontal), reachable from A's shoulder preferred; the
    last choice kept while still clear and within `KEEP` of the best (no flicker); none clear: the clearest;
  - approach: while the straight line from the hand to its spot passes through B (the belly in the way),
    the target is `WIDE` m out from the spot along its level normal, so the hand goes round, then in.
Drills keeps the rest: the label's grip (closed only near the belt, open on any other hold with the switch),
the let-go (any hold off the belt, with the switch) and the sticky belt (which with the switch only latches
a closing free hand, never moving a hold on flesh: the hand lets go and goes round itself).
"""
from __future__ import annotations

import os

import mujoco
import numpy as np

from sumo import limb_shape

ENABLED = os.environ.get("SUMO_BELT_SIDE", "") not in ("", "0")

THETAS = np.radians(np.arange(0.0, 151.0, 15.0))   # round the belt from the direction toward A
LIFTS = np.radians([0.0, 30.0])                     # up from the belt's axis height
CLEAR = -0.02       # m, a spot's hand sphere this clear of B's other colliders (into flesh by 2 cm: at 1 cm clear B's new body
                    # left the front shut whenever it moved, the label sent hands 120 deg round, 73 vs 83 of 120 won)
KEEP = np.radians(30.0)
LIFT_COST = 0.5     # x the lift (rad) added to a candidate's turn: the axis height preferred
REACH_COST = np.pi  # a spot past A's arm reach: after every reachable one
WIDE = 0.15         # m, the approach's waypoint out from the spot
PATH_N = 6          # points tested along the hand's straight path
CONE_SPLIT = 6      # capsules per cone limb (B on the new body)

_CAPSULE, _SPHERE = int(mujoco.mjtGeom.mjGEOM_CAPSULE), int(mujoco.mjtGeom.mjGEOM_SPHERE)


def colliders(env, skip_body: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """B's capsules, spheres and cone limbs (in CONE_SPLIT capsules) (segment ends A, B (G, 3), radius R (G,)) but `skip_body`'s (the belt's)."""
    m, d = env.model, env.data
    a, b, r = [], [], []
    for g in env.opp.geoms:
        g = int(g)
        if int(m.geom_bodyid[g]) == skip_body:
            continue
        t = int(m.geom_type[g])
        c = d.geom_xpos[g]
        if t == _CAPSULE:
            ax = d.geom_xmat[g].reshape(3, 3)[:, 2] * float(m.geom_size[g][1])
            a.append(c - ax)
            b.append(c + ax)
        elif t == _SPHERE:
            a.append(c)
            b.append(c)
        else:
            e = limb_shape.ends(m, d, g)      # (a cone limb: thighs, shins, forearms; boxes, the feet, skipped)
            if e is None:
                continue
            p0, p1, r0, r1 = e
            for i in range(CONE_SPLIT):      # as capsules, each with the larger of its ends' radii
                u0, u1 = i / CONE_SPLIT, (i + 1) / CONE_SPLIT
                a.append(p0 + (p1 - p0) * u0)
                b.append(p0 + (p1 - p0) * u1)
                r.append(max(r0 + (r1 - r0) * u0, r0 + (r1 - r0) * u1))
            continue
        r.append(float(m.geom_size[g][0]))
    return np.array(a), np.array(b), np.array(r)


def clearance(P: np.ndarray, cols) -> np.ndarray:
    """(N,) each point's distance to the nearest of `cols`' surfaces (negative inside)."""
    A, B, R = cols
    if len(R) == 0:
        return np.full(len(P), np.inf)
    ab = B - A
    ll = np.maximum(np.einsum("gk,gk->g", ab, ab), 1e-12)
    ap = P[:, None, :] - A[None]
    t = np.clip(np.einsum("ngk,gk->ng", ap, ab) / ll, 0.0, 1.0)
    near = A[None] + t[..., None] * ab[None]
    return (np.linalg.norm(P[:, None, :] - near, axis=2) - R[None]).min(axis=1)


class BeltSide:
    """One episode's side-grab spots (Drills._belt_side). `spots` once a step (cached on the sim time)."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.pick = [None, None]          # each hand's chosen candidate index
        self._t = None
        self._out = None

    def _frame(self, env):
        m, d = env.model, env.data
        g = int(env.opp.mawashi_geom)
        c = d.geom_xpos[g].copy()
        ax = d.geom_xmat[g].reshape(3, 3)[:, 2].copy()
        half, r = float(m.geom_size[g][1]), float(m.geom_size[g][0])
        to_a = d.xpos[env.me.b["pelvis"]] - c
        to_a[2] = 0.0
        f = to_a - (to_a @ ax) * ax
        if np.linalg.norm(f) < 1e-6:                # (A in line with the belt's axis: B's own front)
            f = d.xmat[env.opp.b["pelvis"]].reshape(3, 3)[:, 0].copy()
            f -= (f @ ax) * ax
        f /= max(np.linalg.norm(f), 1e-9)
        up = np.cross(f, ax)
        if up[2] < 0.0:
            up = -up
        left = np.array([-f[1], f[0], 0.0])        # (A's left, A facing B: -f is A toward B)
        left = -left
        return g, c, ax, half, r, f, up, left

    def spots(self, env, press: float) -> np.ndarray:
        """(2, 3) world: each hand's (l, r) centre at its chosen spot (Drills._hand_spots' meaning)."""
        if self._t == env.data.time and self._out is not None:
            return self._out[0]
        d, w = env.data, env.me
        g, c, ax, half, r, f, up, left = self._frame(env)
        rh = float(env.model.geom_size[w.hand_geoms[0]][0])
        cols = colliders(env, int(env.model.geom_bodyid[g]))
        sh = None
        if w.shoulder is not None:
            o, Rh, _ = w.heading(d)
            sh = o + np.asarray(w.shoulder) @ Rh.T
        out, normals = np.zeros((2, 3)), np.zeros((2, 3))
        th, ph = np.meshgrid(THETAS, LIFTS, indexing="ij")
        th, ph = th.ravel(), ph.ravel()
        base_cost = th + LIFT_COST * ph
        for h in (0, 1):
            side = left if h == 0 else -left
            sv = ax if side @ ax >= 0.0 else -ax
            e = c + half * sv
            n = (np.cos(ph)[:, None] * (np.cos(th)[:, None] * f + np.sin(th)[:, None] * sv)
                 + np.sin(ph)[:, None] * up)
            q = e + (r + rh - press) * n
            clear = clearance(q, cols) - rh
            ok = clear >= CLEAR
            cost = base_cost.copy()
            if sh is not None:
                cost += REACH_COST * (np.linalg.norm(q - sh[h], axis=1) > float(w.arm_reach[h]))
            if ok.any():
                best = int(np.flatnonzero(ok)[np.argmin(cost[ok])])
                last = self.pick[h]
                if last is not None and ok[last] and cost[last] <= cost[best] + KEEP:
                    best = last
            else:
                best = int(np.argmax(clear))
            self.pick[h] = best
            out[h], normals[h] = q[best], n[best]
        self._t, self._out = env.data.time, (out, normals, cols, rh)
        return out

    def approach(self, env, spots: np.ndarray) -> np.ndarray:
        """(2, 3) the label's hand targets: each spot (`spots`, this step's from `spots()`, moved by the
        slot's press), or while the straight path there passes through B, a waypoint `WIDE` m out along
        the spot's level normal."""
        if self._out is None or self._t != env.data.time:
            self.spots(env, 0.0)
        _, normals, cols, rh = self._out
        d, w = env.data, env.me
        out = np.array(spots, dtype=float, copy=True)
        s = np.linspace(0.0, 1.0, PATH_N + 2)[1:-1]
        for h in (0, 1):
            H = d.geom_xpos[w.hand_geoms[h]]
            path = H[None] + s[:, None] * (out[h] - H)[None]
            if (clearance(path, cols) - rh < 0.0).any():
                lev = normals[h].copy()
                lev[2] = 0.0
                lev /= max(np.linalg.norm(lev), 1e-9)
                out[h] = out[h] + WIDE * lev
        return out

    def chosen_turn(self) -> list:
        """Each hand's chosen turn round the belt, degrees (None before the first step): for probes."""
        if self._out is None:
            return [None, None]
        th = np.repeat(THETAS, len(LIFTS))
        return [None if p is None else float(np.degrees(th[p])) for p in self.pick]
