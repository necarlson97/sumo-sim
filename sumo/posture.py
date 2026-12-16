"""Standing postures at a chosen hip height: crouched, normal, or up on the toes.

`posture(w, frac)` gives the effector offsets, pelvis pitch and foot pitch that
hold wrestler `w`'s pelvis at `frac` x its neutral standing height with the
centre of mass over the soles. The walk lab uses it to stand in for the part of
a policy that picks the height, so the footstep generator (sumo/gait.py) can be
tried at other heights than the neutral stance.

Why this is more than "draw the feet up": with the feet kept under the hips
the shins must lean forward as the knees bend, and the ankle runs out of
dorsiflexion (0.7 rad; 0.5 until 2026-11) at some point as the hips drop. Past that the hips sink
behind the heels and the body falls over backward. A real crouch puts the feet
ahead of the hips and leans the trunk forward (the shikiri pose is the extreme).
Going up on the toes is the opposite: the legs straighten, the foot points
toes-down, and the centre of mass has to come forward over the balls of the feet.

The solve is static: the wrestler's own IK (Wrestler.plan) on its scratch data,
pelvis at the origin with the commanded pitch, feet as the targets put them. For
each candidate (feet forward / down, pelvis pitch, trunk lean, foot pitch) it
measures the hip height above the lowest point of the soles, the part of each
sole that touches (within a few mm of that floor), and the centre of mass's
place along it. A coarse grid, refined twice around the best, per height; cached
per body.
"""
from __future__ import annotations

from dataclasses import dataclass

import mujoco
import numpy as np

from .body import EFFECTORS
from .mathutil import clip

FOOT_L, FOOT_R, HEAD = 2, 3, 4
TOUCH = 0.006            # m: sole corners this close to the lowest one count as touching
ANKLE_MARGIN = 0.06      # rad kept clear of the ankle's dorsiflexion limit
# where the centre of mass should sit: this far ahead of the ankle joints (x body
# height / 1.80 m). Not mid-sole: the joint PD only makes ankle torque by giving
# way, so a centre of mass held well ahead of the ankles creeps forward and
# topples (the neutral stance has it ~2 cm ahead). Kept inside the touching sole.
COM_AHEAD = 0.015
PITCH_MAX = 0.6          # Wrestler's PELVIS_PITCH_RANGE


@dataclass
class Posture:
    frac: float               # hip height asked for (x neutral)
    got: float                # hip height the solve reached (x neutral)
    offset: np.ndarray        # (5, 3) effector offsets from Wrestler.t_center, heading frame (m)
    pitch: float              # pelvis pitch (rad, + = forward)
    chest: float              # chest's forward tilt the upper-body targets make (rad): for Gait.lean_ref
    gaze: float               # gaze pitch (rad, - = down): half the trunk lean, so the neck isn't at its stop
    foot_pitch: float         # rad, Wrestler.foot_rot[:, 1] (+ = toes up, so tiptoe is -)
    com_at: float             # centre of mass along the touching sole, 0 heel .. 1 toe
    ankle: float              # ankle flex at the solution (rad)

    def as_dict(self) -> dict:
        return {"frac": round(self.frac, 3), "got": round(self.got, 3), "pitch": round(self.pitch, 3),
                "chest": round(self.chest, 3), "gaze": round(self.gaze, 3),
                "foot_pitch": round(self.foot_pitch, 3), "com_at": round(self.com_at, 2),
                "ankle": round(self.ankle, 3), "feet": np.round(self.offset[FOOT_L], 3).tolist(),
                "head": np.round(self.offset[HEAD], 3).tolist()}


def gaze_for(lean: float) -> float:
    """Gaze pitch for a trunk leaning `lean` rad forward: half of it, downward."""
    return float(clip(-0.5 * lean, -0.8, 0.0))


def _ry(a: float) -> np.ndarray:
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])


# solved postures per body (and joint limits), shared by every solver in this
# process: the walk lab builds a new wrestler per run, and re-solving the same
# crouch was ~90% of a crouched run's time
_SOLVES: dict[tuple, dict[float, "Posture"]] = {}


class PostureSolver:
    """Static posture search for one wrestler (its IK scratch data is borrowed and
    its controller state restored afterwards)."""

    def __init__(self, w):
        self.w = w
        m = w.m
        self.sole = [int(g) for g in w.foot_geoms]
        self.ankles = [w.joint_names.index(f"ankle_flex_{s}") for s in ("l", "r")]
        self.ankle_hi = float(w.q_hi[self.ankles[0]])
        self.pel = w.b["pelvis"]
        self.feet = [w.b["foot_l"], w.b["foot_r"]]
        # corners of each sole box, geom frame
        self.corners = []
        for g in self.sole:
            hx, hy, hz = m.geom_size[g]
            self.corners.append(np.array([[sx * hx, sy * hy, -hz] for sx in (-1, 1) for sy in (-1, 1)]))
        key = (repr(w.body), repr(w.mods), tuple(np.round(w.q_lo, 6)), tuple(np.round(w.q_hi, 6)))
        self.cache: dict[float, Posture] = _SOLVES.setdefault(key, {})
        self.ref = None
        self.ref = self._measure(np.zeros((5, 3)), 0.0, 0.0)["height"]

    # ------------------------------------------------------------------ one pose
    def _measure(self, off: np.ndarray, pitch: float, foot_pitch: float, gaze: float = 0.0, iters: int = 6) -> dict:
        w, ik, m = self.w, self.w._ik, self.w.m
        saved = (w.targets_local.copy(), w.foot_rot.copy(), w.pelvis_pitch, w.q_des.copy(), w.twist, w.gaze.copy(), w.pelvis_roll)
        w.pelvis_roll = 0.0
        try:
            w.targets_local = w.t_center + off
            w.foot_rot = np.array([[0.0, foot_pitch, 0.0], [0.0, foot_pitch, 0.0]])
            w.pelvis_pitch = pitch
            w.twist, w.gaze = 0.0, np.array([0.0, gaze])
            w.q_des = w.q_nom.copy()
            for _ in range(iters):
                w.plan(None)
            q = w.q_des.copy()
            ik.qpos[w.qadr] = q
            mujoco.mj_kinematics(m, ik)
            mujoco.mj_comPos(m, ik)
            reach = float(np.max(np.linalg.norm(ik.site_xpos[[w.site[e] for e in EFFECTORS[2:4]]]
                                                - w.targets_local[2:4], axis=1)))
        finally:
            (w.targets_local, w.foot_rot, w.pelvis_pitch, w.q_des, w.twist, w.gaze, w.pelvis_roll) = saved
        pts = [ik.geom_xpos[g] + c @ ik.geom_xmat[g].reshape(3, 3).T for g, c in zip(self.sole, self.corners)]
        allp = np.concatenate(pts)
        floor = float(allp[:, 2].min())
        touch = allp[allp[:, 2] < floor + TOUCH]
        com = ik.subtree_com[self.pel]
        up = ik.xmat[w.b["chest"]].reshape(3, 3)[:, 2]
        chest = float(np.arctan2(up[0], up[2]))                     # forward tilt (rad)
        # joints pressed against a limit (the spine and neck give up there)
        pinned = float(np.sum(np.maximum(0.0, 0.05 - np.minimum(q - w.q_lo, w.q_hi - q))))
        x0, x1 = float(touch[:, 0].min()), float(touch[:, 0].max())
        cx = float(com[0])
        ankle_x = 0.5 * float(ik.xpos[self.feet[0]][0] + ik.xpos[self.feet[1]][0])
        want = float(clip(ankle_x + COM_AHEAD * self.w.k, x0 + 0.03, x1 - 0.03)) if x1 - x0 > 0.06 else x0
        height = -floor
        return {"height": height, "frac": height / self.ref if self.ref else 1.0,
                "com_at": (cx - x0) / max(x1 - x0, 1e-3),
                "com_err": cx - want,                               # m off the preferred spot
                "margin": min(cx - x0, x1 - cx),                    # m inside the touching sole
                "span": x1 - x0, "chest": chest, "pinned": pinned, "ankle": float(max(q[self.ankles])), "reach": reach,
                "feet_both": bool(min(p[:, 2].min() for p in pts) < floor + TOUCH and
                                  max(p[:, 2].min() for p in pts) < floor + TOUCH)}

    def _pose(self, frac: float, dx: float, pitch: float, lean: float, fp: float, dz_extra: float = 0.0):
        """Offsets for one candidate: feet up by the height drop (+ dz_extra) and
        forward by dx; head and hands carried round by `lean` x the pelvis pitch."""
        w = self.w
        off = np.zeros((5, 3))
        drop = (1.0 - frac) * self.ref
        off[FOOT_L] = off[FOOT_R] = (dx, 0.0, drop + dz_extra)
        for e in (0, 1, HEAD):
            # the IK works in the pitched pelvis frame's parent (heading frame), so a
            # target fixed to the pelvis would tip with it; lean = 1 keeps the spine
            # straight (upper body tips with the pelvis), 0 keeps the head where it was
            tc = w.t_center[e]
            off[e] = _ry(lean * pitch) @ tc - tc
        return off

    def _cost(self, r: dict, frac: float, pitch: float, lean: float, fp: float) -> float:
        c = 40.0 * abs(r["frac"] - frac)
        # above neutral there is no flat-footed answer (straight legs give ~1.01):
        # the heels have to come up, and a box sole then stands on its front edge,
        # so only ask that the centre of mass not be past it
        need = 0.03 if frac <= 1.0 else 0.0
        c += 20.0 * abs(r["com_err"]) + 60.0 * max(0.0, need - r["margin"])
        c += 20.0 * max(0.0, r["ankle"] - (self.ankle_hi - ANKLE_MARGIN))
        c += 20.0 * max(0.0, r["reach"] - 0.01)
        c += 0.0 if r["feet_both"] else 5.0
        c += 10.0 * r["pinned"]
        c += 0.3 * abs(pitch) + 0.1 * abs(lean - 1.0) * abs(pitch) + 0.2 * abs(fp)
        return c

    # ------------------------------------------------------------------ search
    def solve(self, frac: float) -> Posture:
        frac = round(float(frac), 3)
        if frac in self.cache:
            return self.cache[frac]
        if frac == 1.0:                       # the neutral stance itself: nothing to add
            p = self.cache[frac] = Posture(1.0, 1.0, np.zeros((5, 3)), 0.0, 0.0, 0.0, 0.0, float("nan"),
                                           float(self.w.q_nom[self.ankles[0]]))
            return p
        k = self.w.k
        tip = frac > 1.0
        # (centre, half-range) per variable: dx, pitch, lean, foot pitch (toes down), extra dz
        ctr = np.array([0.0, 0.0, 1.0, 0.0, 0.0])
        half = np.array([0.30 * k, 0.6, 0.0, 0.0, 0.0]) if not tip else np.array([0.08 * k, 0.15, 0.0, 0.5, 0.06 * k])
        if not tip:
            ctr[0], half[0] = 0.15 * k, 0.30 * k
            ctr[1], half[1] = 0.3, 0.3            # the pelvis pitch action reaches 0.6 rad
            ctr[2], half[2] = 1.4, 0.9            # past that the spine bends the rest
        best = None
        for level in range(3):
            n = 7 if level == 0 else 5
            axes = [np.linspace(c - h, c + h, n) if h > 0 else [c] for c, h in zip(ctr, half)]
            for dx in axes[0]:
                for pitch in axes[1]:
                    if not tip and pitch < 0.0 or pitch > PITCH_MAX:
                        continue
                    for lean in axes[2]:
                        for fp in axes[3]:
                            if fp < 0.0:
                                continue
                            for dz in axes[4]:
                                off = self._pose(frac, dx, pitch, lean, fp, dz)
                                r = self._measure(off, pitch, -fp, gaze_for(lean * pitch))
                                c = self._cost(r, frac, pitch, lean, fp)
                                if best is None or c < best[0]:
                                    best = (c, (dx, pitch, lean, fp, dz), r, off)
            ctr = np.array(best[1])
            half = half * 0.35
        _, (dx, pitch, lean, fp, dz), r, off = best
        p = Posture(frac=frac, got=r["frac"], offset=off, pitch=float(pitch), chest=r["chest"],
                    gaze=gaze_for(lean * pitch), foot_pitch=-float(fp),
                    com_at=r["com_at"], ankle=r["ankle"])
        self.cache[frac] = p
        return p

    def at(self, frac: float, step: float = 0.05) -> Posture:
        """The posture for any height, interpolated between solves `step` apart."""
        lo = np.floor(frac / step + 1e-9) * step
        hi = lo + step
        a, b = self.solve(lo), self.solve(hi)
        t = float(clip((frac - lo) / step, 0.0, 1.0))
        mix = lambda x, y: (1.0 - t) * x + t * y   # noqa: E731
        return Posture(frac=frac, got=mix(a.got, b.got), offset=mix(a.offset, b.offset), pitch=mix(a.pitch, b.pitch),
                       chest=mix(a.chest, b.chest), gaze=mix(a.gaze, b.gaze),                       foot_pitch=mix(a.foot_pitch, b.foot_pitch), com_at=mix(a.com_at, b.com_at),
                       ankle=mix(a.ankle, b.ankle))


def apply_to_action(w, p: Posture, a: np.ndarray) -> np.ndarray:
    """Write posture `p` into action `a` (in place): the effector targets, the pelvis
    pitch and the foot pitch, the way a policy would ask for them (inverse of
    Wrestler.set_action's decoding). Other slots are left alone."""
    from .wrestler import A_FOOT, A_GAZE, A_PELVIS, A_TARGETS, FOOT_RANGE, GAZE_RANGE, PELVIS_PITCH_RANGE
    off = p.offset.copy()
    off[:, 1] *= w.mirror_y
    a[A_TARGETS] = np.clip(np.where(off >= 0, off / w.t_pos, off / w.t_neg).ravel(), w.a_lo[A_TARGETS], w.a_hi[A_TARGETS])
    a[A_PELVIS] = clip(p.pitch / PELVIS_PITCH_RANGE, -1.0, 1.0)
    a[A_GAZE.start + 1] = clip(p.gaze / GAZE_RANGE[1], -1.0, 1.0)
    for i in range(2):
        a[A_FOOT[i].start + 1] = clip(p.foot_pitch / FOOT_RANGE[1], -1.0, 1.0)
    return a


# ---------------------------------------------------------------- shared table
# Solving takes ~1.3 s per height and body, too slow for training (a new body every
# episode). data/crouch_postures.json (scripts/build_crouch_table.py) keeps a few
# bodies' solves averaged, lengths divided by the body's scale k, so any body can
# take one by scaling back: the training lead-in into a crouched walk (sumo/stages/)
# and the gait's own trunk lean when crouched (Gait.lean_ref unset) both use it.
# $SUMO_CROUCH_TABLE points at another table (a new body's, built beside: docs/body_change_checklist.md).
TABLE_PATH = __import__("sumo.baked").baked.get("SUMO_CROUCH_TABLE") or \
    __import__("os").path.join(__import__("os").path.dirname(__file__), "..", "data", "crouch_postures.json")
_TABLE: dict = {}


def _table():
    if "t" not in _TABLE:
        import json
        import os
        t = None
        if os.path.exists(TABLE_PATH):
            with open(TABLE_PATH) as fh:
                rows = json.load(fh)["rows"]
            t = {k: np.array([r[k] for r in rows], dtype=float) for k in rows[0]}
        _TABLE["t"] = t
    return _TABLE["t"]


def _per_body():
    """The table's "per_body" solves (build_crouch_table.py --grid N), as
    (log heights, log masses, their spreads, [per-body arrays]); None without."""
    if "pb" not in _TABLE:
        import json
        import os
        pb = None
        if os.path.exists(TABLE_PATH):
            with open(TABLE_PATH) as fh:
                bodies = json.load(fh).get("per_body")
            if bodies:
                lh = np.log([b["height"] for b in bodies])
                lm = np.log([b["mass"] for b in bodies])
                arrs = [{k: np.array([r[k] for r in b["rows"]], dtype=float) for k in b["rows"][0]} for b in bodies]
                pb = (lh, lm, max(float(np.ptp(lh)), 1e-6), max(float(np.ptp(lm)), 1e-6), arrs)
        _TABLE["pb"] = pb
    return _TABLE["pb"]


def table_chest(frac: float) -> float:
    """The table's trunk lean (rad) for a hip height (x standing); 0 without a table."""
    t = _table()
    if t is None:
        return 0.0
    return float(np.interp(frac, t["frac"], t["chest"]))


def table_posture(w, frac: float) -> Posture:
    """Posture for wrestler `w` at hip height `frac` from the shared table (None-free:
    the neutral stance without a table): the nearest grid body's own solves when the
    table has them ("per_body"), else the bodies' average."""
    t = _table()
    if t is None or frac == 1.0:
        return Posture(frac, 1.0, np.zeros((5, 3)), 0.0, 0.0, 0.0, 0.0, float("nan"), float("nan"))
    pb = _per_body()
    if pb is not None:     # the nearest grid body's own solves (log height and mass, each over its spread)
        lh, lm, sh, sm, arrs = pb
        d2 = ((lh - np.log(w.body.height)) / sh) ** 2 + ((lm - np.log(w.body.mass)) / sm) ** 2
        t = arrs[int(np.argmin(d2))]
    fr = t["frac"]
    i = int(clip(np.searchsorted(fr, frac) - 1, 0, len(fr) - 2))
    u = float(clip((frac - fr[i]) / (fr[i + 1] - fr[i]), 0.0, 1.0))
    f = lambda k: float((1.0 - u) * t[k][i] + u * t[k][i + 1])   # noqa: E731
    off = (1.0 - u) * t["offset"][i] + u * t["offset"][i + 1]
    return Posture(frac=frac, got=f("got"), offset=off * w.k, pitch=f("pitch"), chest=f("chest"), gaze=f("gaze"),
                   foot_pitch=f("foot_pitch"), com_at=float("nan"), ankle=float("nan"))
