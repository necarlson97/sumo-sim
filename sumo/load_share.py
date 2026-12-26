"""sumo.load_share: where one wrestler's weight goes when the other holds it up, and what that load does to the
holder's balance. Shared by the carry rung (`stages.carry`: its pay, its legs rule and its replay marks) and
drills_advanced's lift episodes (`stages.drills.DrillsAll.help_row`: the same replay marks, viewing only).

- `trunk_geoms` / `low_leg_geoms`: a wrestler's trunk (belt, belly, chest) and shins and feet, as geom ids.
- `up_force(env, mine, theirs, where)`: the upward force (N) geoms `mine` put on geoms `theirs` this step (and
  with `where`, the contacts' point weighted by it).
- `balance(env, A, B, borne, mine)`: the pair's extrapolated centre of mass (A plus the `borne` N of B it bears)
  past A's loaded soles, x leg, as the carry's capture shaping pays on it, with the points the viewer draws.
- `hull(pts)`: a convex hull (the loaded soles' outline for the replay).
"""
from __future__ import annotations

import mujoco
import numpy as np

from .mathutil import norm


def trunk_geoms(env, w) -> set[int]:
    """Wrestler `w`'s trunk geoms (belt, belly, chest)."""
    m = env.model
    return {m.geom(w.p + n).id for n in ("mawashi", "abdomen", "chest")}


def low_leg_geoms(env, w) -> set[int]:
    """Wrestler `w`'s shin and foot geoms."""
    m = env.model
    return {int(g) for g in w.geoms if m.geom(int(g)).name[len(w.p):].startswith(("shin", "foot"))}


def up_force(env, mine: set[int], theirs: set[int], where: bool = False):
    """Upward force (N) geoms `mine` put on geoms `theirs` this step (0 at least); with `where`, (that, the
    contacts' point weighted by their upward force, world xyz, or None)."""
    m, d = env.model, env.data
    f6, up, at = np.zeros(6), 0.0, np.zeros(3)
    for ci in range(d.ncon):
        g1, g2 = int(d.contact.geom1[ci]), int(d.contact.geom2[ci])
        if g1 in mine and g2 in theirs:
            sign = 1.0                   # the force on geom2 is +f along the normal, geom1 to geom2
        elif g2 in mine and g1 in theirs:
            sign = -1.0
        else:
            continue
        mujoco.mj_contactForce(m, d, ci, f6)
        u = sign * float((d.contact.frame[ci].reshape(3, 3).T @ f6[:3])[2])
        up += u
        if where and u > 0.0:
            at += u * d.contact.pos[ci]
    if not where:
        return max(up, 0.0)
    return max(up, 0.0), (at / up if up > 1e-6 else None)


def balance(env, A, B, borne: float, mine: bool = False) -> dict:
    """A's balance under the load: "k" the pair's extrapolated centre of mass (A plus the weight of B it bears,
    `borne` N) past A's soles along the way it strays, x leg (< 0 inside), "x" that point (world xy), "corners"
    the loaded soles' corners (world xy), and with `mine` "x_a", A's own extrapolated centre of mass, the load
    left out (for the viewer: the gap is the load's)."""
    from . import recover
    from .body import pelvis_height
    from .wrestler import geom_low
    m, d = env.model, env.data
    lows = {int(g): geom_low(m, d, g) for g in A.foot_geoms}
    ground = min(lows.values())
    feet = [g for g, z in lows.items() if z <= ground + recover.CAP_LIFT]
    centre, corners = recover.support(env, A, feet)
    ca, cb = d.subtree_com[A.b["pelvis"]], d.subtree_com[B.b["pelvis"]]
    va, vb = d.subtree_linvel[A.b["pelvis"]], d.subtree_linvel[B.b["pelvis"]]

    def xcom(mb):
        ma = A.body.mass
        com = (ma * ca + mb * cb) / (ma + mb)
        vel = (ma * va + mb * vb) / (ma + mb)
        h = max(0.3, float(com[2] - ground))
        return com[:2] + vel[:2] / np.sqrt(9.81 / h)

    x = xcom(borne / 9.81)
    off = x - centre
    n = float(norm(off))
    uu = off / n if n > 1e-6 else np.array([1.0, 0.0])
    edge = max(float((cc - centre) @ uu) for cc in corners)
    out = {"k": (n - edge) / pelvis_height(A.k, A.mods), "x": x, "corners": corners}
    if mine:
        out["x_a"] = xcom(0.0)
    return out


def bal_row(env, A, B, borne: float, soles: bool = True) -> list:
    """The replay's "bal" row: [k, the pair's point x, y, A's own x, y, the loaded soles' hull x0, y0, ...]
    (world xy; sumo/replay.py turns them into Godot's [x, z]), for godot_viewer/carry_marks.gd; `soles` False
    leaves the hull out (drills' lift: the line's colour says inside / edge / past)."""
    bal = balance(env, A, B, borne, mine=True)
    pts = [bal["x"], bal["x_a"], *(hull(bal["corners"]) if soles else [])]
    return [round(float(bal["k"]), 3), *[round(float(v), 4) for p in pts for v in p]]


def hull(pts) -> list:
    """The convex hull of world xy points, counter-clockwise (Andrew's monotone chain)."""
    p = sorted({(float(x), float(y)) for x, y in pts})
    if len(p) < 3:
        return p

    def half(seq):
        out = []
        for q in seq:
            while len(out) >= 2 and ((out[-1][0] - out[-2][0]) * (q[1] - out[-2][1])
                                     - (out[-1][1] - out[-2][1]) * (q[0] - out[-2][0])) <= 0.0:
                out.pop()
            out.append(q)
        return out[:-1]
    return half(p) + half(p[::-1])
