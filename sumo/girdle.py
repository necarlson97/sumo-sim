"""The shoulder girdle: the shoulder joint carried on a collarbone that turns about the
sternoclavicular point, so the shoulder itself can move forward / back and up / down
(every wrestler's body since 2026-12-16).

Without it the arm hangs from a point fixed to the chest, so a hand gets only as far as
the arm's length from there; a person's shoulder blade slides ~8-10 cm forward reaching
(protraction) and rises with the arm (the scapulohumeral rhythm). Built as:

- An invisible `clavicle_{l,r}` body per side, a child of the chest at the sternoclavicular
  point `sc_point`, carrying the upper arm at the old shoulder spot. Two hinges in it,
  `girdle_elev` (about the chest's forward axis: + lifts the shoulder) and `girdle_prot`
  (about its vertical: + brings the shoulder forward), `RANGE` their limits. At 0 the
  body is exactly the one without the girdle.
- The joints are not in body.joint_list(): the observation, the action, the muscles and
  the mirror map are as before, and a policy loads unchanged. They have their own motors
  (after every other actuator, so none moves) driven by a PD (`KP`, `KD_RATIO`, `PEAK`,
  x the wrestler's strength_scale) toward `Wrestler.girdle_des`.
- No action of their own: the hand's target sets them (`solve`). The rhythm lifts the
  collarbone `RHYTHM` of the arm's elevation past `RHYTHM_FROM`; past `SLACK` of the
  arm's reach from there the shoulder moves toward the target until the arm is back at
  SLACK, as far as the limits allow. Wrestler.plan solves it before the arm's IK, which
  then runs as before from the moved shoulder; set_action's reach clamp measures from
  the shoulder solve() gives the asked target.
- `SUMO_GIRDLE_PROT` (off unless set) adds a protraction rhythm by the hand target's direction (`PROT_K`),
  so an arm swung forward or across the chest carries its shoulder forward before it runs short.
- A body tune with `BodyTune.girdle` off holds it at 0.
"""
from __future__ import annotations

import math
import os

import numpy as np

# the sternoclavicular point in the chest body's frame, left side (y mirrored on the right),
# for a 1.80 m body: ahead of the shoulder joint (the collarbone runs ~20 deg back from the
# frontal plane), near the midline, a little below the shoulder joint
SC = (0.08, 0.03, 0.22)
RANGE = {"girdle_elev": (-0.10, 0.40), "girdle_prot": (-0.25, 0.40)}   # rad: ~2 cm down .. 8 up, 5 back .. 9 forward (median)
AXES = {"girdle_elev": (1.0, 0.0, 0.0), "girdle_prot": (0.0, 0.0, -1.0)}   # left; mirrored on the right
NAMES = ("girdle_elev", "girdle_prot")
MASS = 0.05            # kg, the collarbone body (MuJoCo wants mass on a body with joints)
KP = 800.0             # N m/rad x strength_scale: ~40 rad/s with the arm hung on it
KD_RATIO = 0.05        # s
PEAK = 80.0            # N m x strength_scale: serratus / trapezius about the collarbone
RHYTHM = 0.15          # collarbone elevation per rad of the arm's elevation (~4 cm with the arm level) ...
RHYTHM_FROM = 0.52     # ... past this (rad from hanging down)
SLACK = 0.995          # the arm's share of its reach past which the girdle carries the shoulder on (a hanging arm: ~0.99)
# The protraction rhythm (switch SUMO_GIRDLE_PROT=K, 0 / unset off: trial pending): the shoulder blade slides forward
# as the arm swings forward and across the body, whatever the reach, as a person's does (a hug's or a hook's forearms
# then clear the other's back). prot = K x (the arm's horizontal angle from straight out past PROT_FROM) x the share of
# the arm that is horizontal; K 0.22 gives the full 0.40 rad at 150 deg (well across the chest).
PROT_K = float(os.environ.get("SUMO_GIRDLE_PROT", "") or 0.0)
PROT_FROM = math.radians(45.0)   # rad from straight out sideways (90 deg: straight ahead)


def sc_point(k: float, side: float) -> np.ndarray:
    return np.array([SC[0] * k, side * SC[1] * k, SC[2] * k])


def _rot(c: np.ndarray, elev: float, prot: float) -> np.ndarray:
    """Rx(elev) Rz(-prot) c (MuJoCo applies a body's joints in order: elev, then prot), left side."""
    cp, sp = math.cos(prot), math.sin(prot)
    x, y, z = c[0] * cp + c[1] * sp, -c[0] * sp + c[1] * cp, c[2]
    ce, se = math.cos(elev), math.sin(elev)
    return np.array([x, y * ce - z * se, y * se + z * ce])


def solve(target: np.ndarray, sc: np.ndarray, clav: np.ndarray, reach: float,
          lo=(RANGE["girdle_elev"][0], RANGE["girdle_prot"][0]),
          hi=(RANGE["girdle_elev"][1], RANGE["girdle_prot"][1]),
          prot_k: float | None = None) -> tuple[float, float, np.ndarray]:
    """(elev, prot, shoulder) for a hand `target`, all in the chest's frame mirrored to the
    left side (y >= 0 out): `sc` the sternoclavicular point, `clav` the shoulder joint's
    offset from it at 0, `reach` the arm's (shoulder to hand, straight). `prot_k` the
    protraction rhythm's (None: PROT_K)."""
    s0 = sc + clav
    v = target - s0
    n = float(np.linalg.norm(v))
    up = math.acos(max(-1.0, min(1.0, -v[2] / n))) if n > 1e-9 else 0.0     # the arm's elevation from down
    elev = min(max(RHYTHM * max(up - RHYTHM_FROM, 0.0), lo[0]), hi[0])
    prot = 0.0
    k = PROT_K if prot_k is None else prot_k
    if k > 0.0 and n > 1e-9:
        flat = math.hypot(v[0], v[1])
        across = math.atan2(v[0], v[1])          # 0 straight out, 90 deg ahead, past 90 across the chest
        prot = min(max(k * max(across - PROT_FROM, 0.0) * flat / n, lo[1]), hi[1])
    s = sc + _rot(clav, elev, prot)
    v = target - s
    n = float(np.linalg.norm(v))
    short = n - SLACK * reach
    if short <= 0.0 or n < 1e-9:
        return elev, prot, s
    want = s + v * (short / n)              # the shoulder that puts the arm back at SLACK
    x = np.array([elev, prot])
    eps = 1e-4
    for _ in range(6):                       # Gauss-Newton on the two angles, clamped to their range
        f = sc + _rot(clav, x[0], x[1])
        r = want - f
        J = np.stack([(_rot(clav, x[0] + eps, x[1]) - _rot(clav, x[0] - eps, x[1])) / (2 * eps),
                      (_rot(clav, x[0], x[1] + eps) - _rot(clav, x[0], x[1] - eps)) / (2 * eps)], axis=1)
        dx = np.linalg.solve(J.T @ J + 1e-6 * np.eye(2), J.T @ r)
        x = np.minimum(np.maximum(x + dx, lo), hi)
        if float(dx @ dx) < 1e-10:
            break
    return float(x[0]), float(x[1]), sc + _rot(clav, x[0], x[1])
