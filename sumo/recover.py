"""The `recover` stage (stages.Recover): get back to balance from a start already falling.

Measured on drills_simple (2026-11-19, scripts/probe.py --trips): A's falls were rarely
trips over B's legs; most were A going over backwards with B's weight on it, its feet
hemmed in. So every episode here starts with A's balance already lost, within what a
person catches with a step or two, and A must not fall: harder_perturbed's still mode
(a velocity command of zero, an asked-for hip height, its rewards), from a low start at
that height, then one of two episode types:

  tipped   the whole body set rotating about the feet (a rigid-body angular velocity
           about a horizontal axis through the support's centre, so the soles barely
           move), sized by the extrapolated centre of mass (XCoM, Hof et al. 2005:
           com + v / w0, w0 = sqrt(g / com height)): it lands `tip_k` x leg length
           (the standing pelvis height) past the edge of the support polygon, k drawn
           from TIP_LO up to the dial. Past ~0.5 leg length a single step no longer
           catches it (Hof 2007; Pai & Patton 1997's feasible region); the top here,
           0.35, adds ~1.8 m/s to the CoM, a hard shove's worth.
  pressed  a sustained lean on the chest, as an opponent leaning in (`lean_force` x the
           body's weight at most, from LEAN_LO of it, LEAN_DUR s, pressing down a little:
           LEAN_DOWN), from a little sway the same way (LEAN_TIP: XCoM still inside the
           feet). harder_perturbed's sustained leans reach ~0.12 x body weight.

Directions are drawn backward-biased (DIRS: shares and spreads about back, either side,
forward, in the heading frame), as the drills' falls were. A success is surviving the
episode (`max_time`, short: the recovery is the first second or two, then hold). No
random shoves (push_share 0); the critic sees the lean through the push block.

Dials (class defaults are the tops, what the gate judges):
  tip   tip_k, the largest XCoM overshoot (x leg length); the ladder runs it -0.1 -> 0.35
  lean  lean_force (x body weight); 0.08 -> LEAN_TOP

Calibration (2026-11-20, median body, 20 starts per level, harder_perturbed's best /
drills_simple's latest; tipped at a fixed k, pressed at a fixed force):
  tipped  k -1 (no tip) 18/15, -0.2 19/17, 0 7/8, 0.1 1/3, 0.2 and up 0/0 of 20
  pressed 0.03 16/16, 0.06 16/14, 0.1 10/10, 0.15 4/2, 0.2 1/0, 0.3 0/0 of 20
(the untipped failures are the low start's handover, as in harder_perturbed).
"""
from __future__ import annotations

import mujoco
import numpy as np

from .body import pelvis_height

G = 9.81
TIP_LO = -0.3           # the smallest overshoot drawn (x leg length; under 0: XCoM inside the feet)
LEAN_LO = 0.03          # x body weight
LEAN_TOP = 0.3
LEAN_DUR = (0.6, 2.0)   # s
LEAN_TIP = (-0.6, -0.2)  # the pressed type's tip: some sway, its XCoM still inside the feet
LEAN_DOWN = 0.3         # the lean's downward component (of its horizontal one)
# (share, centre angle in the heading frame (0 = forward, pi/2 = left), half-spread)
DIRS = [(0.45, np.pi, 0.6), (0.15, np.pi / 2, 0.5), (0.15, -np.pi / 2, 0.5), (0.25, 0.0, 0.6)]


def support(env, w=None) -> tuple[np.ndarray, list[np.ndarray]]:
    """(centre of the support (world xy), the corners of both soles (world xy))."""
    m, d = env.model, env.data
    w = w or env.me
    corners = []
    for g in w.foot_geoms:
        R = d.geom_xmat[g].reshape(3, 3)
        sx, sy = m.geom_size[g][:2]
        for a in (-1, 1):
            for b in (-1, 1):
                corners.append((d.geom_xpos[g] + R[:, 0] * a * sx + R[:, 1] * b * sy)[:2])
    return np.mean(corners, axis=0), corners


def tip(env, u: np.ndarray, k: float, w=None) -> float:
    """Set the body rotating about the support's centre so its XCoM lands k x leg length
    past the support's edge along u (world xy, unit), on top of whatever it is doing.
    Returns the CoM speed added (m/s)."""
    m, d = env.model, env.data
    w = w or env.me
    mujoco.mj_forward(m, d)
    root = int(m.jnt_bodyid[m.joint(w.p + "root").id])
    centre, corners = support(env, w)
    edge = max(float((c - centre) @ u) for c in corners)
    com = d.subtree_com[root].copy()
    ground = min(float(d.geom_xpos[g][2] - m.geom_size[g][2]) for g in w.foot_geoms)
    h = max(0.3, float(com[2] - ground))
    w0 = np.sqrt(G / h)
    v_now = float(d.subtree_linvel[root][:2] @ u)
    want = edge + k * pelvis_height(w.k, w.mods)        # XCoM's distance from the centre along u
    speed = max(0.0, (want - float((com[:2] - centre) @ u)) * w0 - v_now)
    axis = np.cross([0.0, 0.0, 1.0], [u[0], u[1], 0.0])  # rotating about it moves the CoM along u
    omega = axis * speed / h
    P = np.array([centre[0], centre[1], ground])
    r = w.root_d
    d.qvel[r:r + 3] += np.cross(omega, d.xpos[root] - P)
    d.qvel[r + 3:r + 6] += d.xmat[root].reshape(3, 3).T @ omega   # (free joints: angular in the body frame)
    mujoco.mj_forward(m, d)
    return speed


# irrational steps (Kronecker / golden-ratio sequences): episode i's u_j = frac(0.5 + i x STEPS[j])
# spreads every draw evenly over 0..1 for any run of episodes, and differently for each draw
STEPS = (0.6180339887, 0.7548776662, 0.5698402910, 0.4142135624, 0.7320508076)


def quantiles(i: int | None, rng) -> np.ndarray:
    """The five 0..1 draws of a start (direction, its spread, k or the lean force, the lean's
    duration, the lean's sway): random in training (i None), else episode i's evenly spread
    ones, the same on every eval body."""
    if i is None:
        return rng.random(len(STEPS))
    return np.array([(0.5 + i * s) % 1.0 for s in STEPS])

