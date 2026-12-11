"""Leg lab: can a scripted attack on a leg win, and how much does a sticky-contact
help (docs/hand_holds.md "A world help instead") add? The groundwork for a "legs"
strategy slot (hook and leg grab as its two episode types; docs/strategies.md).

Two moves, each a scripted A against the drill dummy (B: the stand_perturbed policy,
as in `drills_advanced`), its plan's knobs found by CMA-ES:

  hook   (kake: sotogake / uchigake) from a clinch: A's hands on B's belt, chest to
         chest. A sinks, swings one foot behind B's near leg (on the outside or the
         inside of it, knob `lat`), reels it in and drives B back and down over it
         (hands pushing, pulling down, a twist).
         Help: the sliding foot (`Slide`, SLIDE_*). Once A's shin or foot is within
         `SLIDE_R` x level of B's attacked shin or foot, a force on A's foot (capped at
         `SLIDE_W` x level x A's weight) draws it round behind B's shin, on the side it
         is already on: the sticky thigh's idea for a leg. On A only; B's body and policy
         are untouched. (The first help, the leg latch, `LEG_LATCH=1`: a capped spring
         holding A's shin to B's shin once wrapped behind; it added nothing measurable.)
  grab   (ashitori / komatasukui) from apart: A sinks low, steps in, both hands to one
         of B's thighs above the knee, then lifts it (hands up and in) and drives
         forward, B left hopping on the other leg.
         Help: the sticky thigh. A closing hand within `SNAP_R` x level of the thigh
         latches as if touching it (Wrestler.grip_snap, the sticky belt's mechanism),
         and the hold on it is a wrap, not friction: up to `WRAP_FORCE` (the belt's
         hook grip) at level 1 from flesh's 180 N at 0.

A win "fits" the move when kimarite names a trip (sotogake / uchigake) or B goes down off
the attacked leg: over the last FIT_WINDOW (0.5 s) before the finish A's foot in hook position (hook;
the latch's geometry, help or not) or thigh hold (grab), and that foot at least FIT_UNLOAD (0.7)
unloaded. (A first
score paying any B-down found the hook's clinch driving B over on the belt: yoritaoshi.)
Score (CMA maximises): 2 for a fitting win, 0.5 for B down any other way, -1 if A falls,
plus 0.5 x the most B's attacked foot was unloaded (0.2 s mean of 1 - its ground force /
half B's weight) and 0.5 x how far B tipped (COM past the middle of its feet, / 0.3 m).

    .venv\\Scripts\\python.exe scripts\\leg_lab.py --search [--move hook|grab|both] [--pairs core|A:B,..] [--gens 15] [--procs 6]
    .venv\\Scripts\\python.exe scripts\\leg_lab.py --levels [--seeds 16]     # best plans at help 1 / 0.5 / 0: wins
    .venv\\Scripts\\python.exe scripts\\leg_lab.py --record                  # replays of the best, for the replay grid
    .venv\\Scripts\\python.exe scripts\\leg_lab.py --show hook:median:median [--level 1]

Bodies as lift_lab.py (eval names or pNN). Pairs `core`: median:median, p10:p75, p90:p10.
Writes runs/leg_lab/<set>/best.json (per move and pair: knobs, score, result; merged),
levels.json, and with --record `<move>__<A>__<B>__<level>.json` replays (meta "note" says
how it ended) plus index.json. Watch them with the replay grid:

    godot ... res://replay_grid.tscn -- --dir=F:\\godot\\sumo-sim\\runs\\leg_lab\\core
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

OUT = os.path.join(ROOT, "runs", "leg_lab", "core")
BEST = os.path.join(OUT, "best.json")
SECONDS = 5.0
SEARCH_SEEDS = (0, 1, 2, 3)
FIT_WINDOW = 0.5        # s before the finish: the latch / thigh hold on ...
FIT_UNLOAD = 0.7        # ... and the attacked foot at least this unloaded (mean)

# the helps at level 1
LATCH_R = 0.08          # m: A's shin / foot this near B's shin (and wrapped behind) latches
LATCH_W = 0.6           # x A's weight: the latch's most force
LATCH_REACH = 0.04      # m of stretch at which the latch is at its most (its spring: force / this)
LATCH_TEAR = 0.15       # m: torn past this stretch
LATCH_ON = float(os.environ.get("LEG_LATCH", 0.0))   # the latch's share of the level (off since the
                        # sliding foot: counted fairly it added nothing, docs/strategies.md "Legs")
# the sliding foot (the hook's help since 2026-11-23, the sticky thigh's idea for a leg): once A's
# shin or foot is within SLIDE_R x level of B's attacked lower leg, a force on A's foot (capped at
# SLIDE_W x level x A's weight, SLIDE_K N/m) draws it round behind B's shin: to SLIDE_PAST m past
# it (along A -> B) at SLIDE_Z m up from B's ankle, on the side the foot is already on. On A only:
# B's leg is moved by what A's foot then does
SLIDE_ON = float(os.environ.get("LEG_SLIDE", 1.0))
# which part of a help fades with the level (`LEG_FADE`): "all", "radius" (the snap / slide reach
# fades, the hold's strength / the slide's force stays full) or "force" (the other way round). For
# choosing what a hand-hold dial should take away first
# "staged" (the default): the part the move needs least halves first (level 1 -> 0.75), then the
# other halves (0.75 -> 0.5), then both fade out together (0.5 -> 0). Each part can lose half
# alone, not all: taking the first part all the way out (grab: hold strength back to flesh's,
# hook: the slide's reach) lost the move (docs/strategies.md "Legs")
FADE = os.environ.get("LEG_FADE", "staged")
FIRST = {"grab": "force", "hook": "radius"}


def fade(level: float, part: str, move: str) -> float:
    """This part's level: `level` if it fades (FADE), else full (1, or 0 with the help off);
    staged: see FADE."""
    level = float(level)
    if level <= 0.0:
        return 0.0
    if FADE == "staged":
        if level <= 0.5:
            return level
        lo, hi = (0.75, 1.0) if part == FIRST[move] else (0.5, 0.75)
        return 0.5 + 0.5 * float(np.clip((level - lo) / (hi - lo), 0.0, 1.0))
    return level if FADE in ("all", part) else 1.0
SLIDE_R = float(os.environ.get("LEG_SLIDE_R", 0.2))
SLIDE_W = float(os.environ.get("LEG_SLIDE_W", 0.3))
SLIDE_K = 3000.0
SLIDE_PAST = 0.1
SLIDE_Z = 0.15
SLIDE_NEAR = 0.4        # m: only with A's foot this near B's shin (horizontally)
SNAP_R = float(os.environ.get("LEG_SNAP_R", 0.2))   # m: a closing hand this near B's thigh latches onto it (or a hold there moves to it)
WRAP_FORCE = 1000.0     # N per hand at grip 1 (GripConfig.max_force_mawashi): an arm wrapped round the leg

# name: (lo, hi, start)
KNOBS = {
    "hook": {
        "gap": (0.0, 0.15, 0.05),       # m between bellies at the start
        "sink": (-1.0, 0.3, -0.4),      # hip height action in the clinch
        "t_hook": (0.3, 1.5, 0.7),      # s: the foot starts its swing
        "swing_z": (0.05, 0.35, 0.15),  # m the foot rises mid-swing
        "back": (0.0, 0.25, 0.1),       # m behind B's ankle (along B's facing)
        "lat": (-0.2, 0.2, 0.08),       # m beside B's leg: + outside (sotogake), - inside (uchigake)
        "hook_z": (0.0, 0.35, 0.12),    # m up B's leg from its ankle
        "reel": (0.0, 0.4, 0.2),        # m the hooked foot then comes back toward me
        "push": (0.0, 0.35, 0.15),      # m the hands go into B (driving them back over the leg)
        "down": (0.0, 0.35, 0.1),       # m the hands go down
        "twist": (-1.0, 1.0, 0.3),      # twist action toward the hooked side
        "drive_t": (0.2, 1.2, 0.5),     # s from the swing to the drive's full
        "hold": (-1.0, 1.0, 1.0),       # grip action in the clinch (> 0.3 holds the belt; the belt
                                        # clinch alone toppled the dummy in 1.1-1.8 s, yoritaoshi)
        "let_go": (0.0, 1.0, 0.3),      # s after the hook: the hands let go of the belt (a belt
                                        # hold into the finish isn't a legs win: strategies.LegsWatch)
    },
    # hookin: the hook against the advancing dummy (goto_opponent's policy, coming on as pull's
    # does), started apart; the foot swings once they are `near`. Since 2026-11-23: the standing
    # dummy toppled from a clinch on its own in 1.1-1.8 s, before any hook (docs/strategies.md "Legs")
    "hookin": None,   # (filled below from hook's)
    "grab": {
        "gap": (0.5, 1.1, 0.8),         # m between bellies at the start
        "sink": (-1.0, 0.0, -0.6),      # hip height action going in
        "pitch": (-0.2, 1.0, 0.5),      # pelvis pitch going in (forward)
        "walk": (0.0, 1.0, 0.6),        # walk forward action going in ...
        "stop": (0.4, 1.0, 0.7),        # ... easing off to none by this pelvis-to-pelvis gap (m)
        "along": (0.1, 0.8, 0.35),      # where on the thigh: knee (0) to hip (1)
        "wrap": (0.0, 1.2, 0.6),        # rad round the thigh's back from its sides
        "t_lift": (0.1, 1.0, 0.3),      # s after both hands hold: the lift starts
        "rise": (0.0, 0.5, 0.25),       # m the hands rise
        "pull": (-0.1, 0.4, 0.15),      # m the hands come toward me
        "lift_time": (0.2, 1.2, 0.5),   # s
        "drive": (-0.6, 1.0, 0.5),      # walk action after the lift (+ forward: push them over)
        "height_end": (-0.5, 1.0, 0.3), # hip height action at the top
    },
}


# offensive_legs' three types over the policy (docs/strategies.md "Attacks on the legs"): A is the
# trained policy (LEG_POLICY, z = 0, "own"), the plan only sets its attacking foot's target, from the
# moment the advancing B's pelvis is `near` for `hold_t` s: toward B's attacked ankle offset by
# (`back` behind it along B's facing, `lat` to its outside, `z` up), rising `swing_z` mid-swing over
# `dur` s, then drawn `reel` m back toward me. The sliding foot (`Slide`) is aimed per type (OVERLAY)
OVERLAY = {   # slide aim: (m past B's shin along A -> B, m to its outside, m up from B's ankle, fixed side)
    "kick": (0.0, 0.08, 0.08, True),      # ketaguri: beside the ankle, from the outside
    "sweep": (0.0, 0.06, 0.04, True),     # at the ankle, low, from the outside
    "hookp": (0.1, 0.05, 0.15, False),    # behind the shin, on the side the foot is on (as hook)
}
from sumo import run_dirs  # noqa: E402
LEG_POLICY = os.environ.get("LEG_POLICY", os.path.join(run_dirs.path("median_drills_advanced"), "best.zip"))
_OV = {"gap": (0.6, 1.8, 1.1), "near": (0.6, 1.4, 0.95), "dur": (0.1, 0.6, 0.25), "swing_z": (0.0, 0.3, 0.1),
       "lat": (-0.1, 0.25, 0.08), "z": (0.0, 0.3, 0.08), "reel": (0.0, 0.4, 0.15), "hold_t": (0.2, 1.5, 0.6),
       # the reel's way: 0 back toward me, 1 across their stance (inward, from their leg's outside), -1 outward
       "reel_side": (-1.0, 1.0, 0.5)}
KNOBS["kick"] = {**_OV, "back": (-0.25, 0.1, -0.05)}
KNOBS["sweep"] = {**_OV, "back": (-0.15, 0.15, 0.0), "z": (0.0, 0.15, 0.03), "reel": (0.0, 0.5, 0.3)}
KNOBS["hookp"] = {**_OV, "back": (0.0, 0.25, 0.1), "z": (0.05, 0.35, 0.15)}

KNOBS["hookin"] = {**KNOBS["hook"],
                   "gap": (0.3, 1.2, 0.7),         # m between bellies at the start
                   "t_hook": (0.0, 1.0, 0.2),      # s: the swing no sooner than this ...
                   "near": (0.35, 0.9, 0.6),       # ... and once their pelvis is this near mine (m)
                   "give": (-0.6, 0.4, -0.2),      # walk action once hooked (- back: let them come on)
                   "hold": (-1.0, 1.0, -1.0)}
FIRST["hookin"] = FIRST["hook"]
FIRST.update({mv: "radius" for mv in OVERLAY})


def names(move):
    return list(KNOBS[move])


def bounds(move):
    k = KNOBS[move]
    return (np.array([v[0] for v in k.values()]), np.array([v[1] for v in k.values()]),
            np.array([v[2] for v in k.values()]))


def to_knobs(move, u) -> dict:
    lo, hi, _ = bounds(move)
    return {k: float(v) for k, v in zip(names(move), lo + np.clip(u, 0.0, 1.0) * (hi - lo))}


def to_unit(move, knobs: dict) -> np.ndarray:
    lo, hi, _ = bounds(move)
    return (np.array([knobs[k] for k in names(move)]) - lo) / (hi - lo)


def start_knobs(move) -> dict:
    return dict(zip(names(move), bounds(move)[2]))


def use_set(name: str):
    global OUT, BEST
    OUT = os.path.join(ROOT, "runs", "leg_lab", name)
    BEST = os.path.join(OUT, "best.json")


def pairs_for(spec: str) -> list[tuple[str, str]]:
    if spec == "core":
        return [("median", "median"), ("p10", "p75"), ("p90", "p10")]
    return [tuple(p.split(":")) for p in spec.split(",")]


class Latch:
    """The hook's leg latch: a capped spring between a point on A's hooking leg (shin
    or foot) and one on B's shin, made when they meet wrapped behind, torn past
    LATCH_TEAR. Forces go into qfrc_applied each physics substep (Stage.perturb)."""

    def __init__(self, env, a_side: str, b_side: str, level: float):
        import mujoco
        m, A, B = env.model, env.me, env.opp
        self.level = float(level)
        self.a_geoms = [m.geom(A.p + "shin_" + a_side).id, m.geom(A.p + "foot_" + a_side).id]
        self.b_geom = m.geom(B.p + "shin_" + b_side).id
        self.a_foot = A.b["foot_" + a_side]
        self.fmax = LATCH_W * self.level * A.body.mass * 9.81
        self.k = self.fmax / LATCH_REACH if self.fmax > 0 else 0.0
        gc = env.cfg.grip
        self.c = gc.damping_per_sqrt_k * float(np.sqrt(self.k)) if self.k > 0 else 0.0
        self.on = None             # (A body, A local, B body, B local)
        self.prev = None
        self.cooldown = 0.0
        self.t_on, self.t_last = None, None
        self.made = 0
        self._ft = np.zeros(6)
        self._mj = mujoco

    def in_hook(self, env) -> bool:
        """A's shin or foot within LATCH_R of B's shin with A's ankle past it (wrapped
        behind): where the latch would take hold at level 1, whatever the level (the
        plan's drive waits for it, so help on and off run the same script)."""
        mj, m, d = self._mj, env.model, env.data
        ft = np.zeros(6)
        u = d.xpos[env.opp.b["pelvis"]][:2] - d.xpos[env.me.b["pelvis"]][:2]
        u /= max(float(np.linalg.norm(u)), 1e-6)
        for g in self.a_geoms:
            if (mj.mj_geomDistance(m, d, g, self.b_geom, LATCH_R + 0.01, ft) <= LATCH_R
                    and float((d.xpos[self.a_foot][:2] - ft[3:5]) @ u) > 0.0):
                return True
        return False

    def step(self, env, dt):
        if self.level <= 0.0:
            return
        mj, m, d = self._mj, env.model, env.data
        self.cooldown = max(0.0, self.cooldown - dt)
        if self.on is None:
            if self.cooldown > 0.0:
                return
            ft = np.zeros(6)
            best = None
            for g in self.a_geoms:
                dist = mj.mj_geomDistance(m, d, g, self.b_geom, LATCH_R * self.level + 0.01, ft)
                if dist <= LATCH_R * self.level and (best is None or dist < best[0]):
                    best = (dist, g, ft[:3].copy(), ft[3:].copy())
            if best is None:
                return
            _, g, pa, pb = best
            u = d.xpos[env.opp.b["pelvis"]][:2] - d.xpos[env.me.b["pelvis"]][:2]
            u /= max(float(np.linalg.norm(u)), 1e-6)
            if float((d.xpos[self.a_foot][:2] - pb[:2]) @ u) <= 0.0:     # not wrapped behind their leg
                return
            ba, bb = int(m.geom_bodyid[g]), int(m.geom_bodyid[self.b_geom])
            Ra, Rb = d.xmat[ba].reshape(3, 3), d.xmat[bb].reshape(3, 3)
            self.on = (ba, Ra.T @ (pa - d.xpos[ba]), bb, Rb.T @ (pb - d.xpos[bb]))
            self.prev = None
            self.made += 1
            if self.t_on is None:
                self.t_on = env.t
        ba, la, bb, lb = self.on
        pa = d.xpos[ba] + d.xmat[ba].reshape(3, 3) @ la
        pb = d.xpos[bb] + d.xmat[bb].reshape(3, 3) @ lb
        s = pb - pa
        if float(np.linalg.norm(s)) > LATCH_TEAR:
            self.on, self.cooldown = None, 0.3
            return
        rate = np.zeros(3) if self.prev is None else (s - self.prev) / dt
        self.prev = s.copy()
        F = self.k * s + self.c * rate
        n = float(np.linalg.norm(F))
        if n > self.fmax:
            F *= self.fmax / n
        mj.mj_applyFT(m, d, F, np.zeros(3), pa, ba, d.qfrc_applied)
        mj.mj_applyFT(m, d, -F, np.zeros(3), pb, bb, d.qfrc_applied)
        self.t_last = env.t


# the eased foot (offensive_legs' second help, 2026-11-23): while my attacking leg (shin or foot)
# presses their attacked leg (shin or foot) with EASE_TOUCH N or more, and EASE_HOLD s after, that
# foot of theirs grips the clay less: its friction x (1 - EASE x level), its contact priority raised
# so its own friction counts (MuJoCo mixes equal-priority geoms by the larger, and the floor's is
# 1). A help on the contact I make, as the sticky belt is: their body and policy are untouched, and
# a foot I don't touch grips as ever. The sliding foot moves my foot, not theirs; a foot pressed on
# a leg that bears weight barely moved it (docs/strategies.md "Attacks on the legs")
EASE_ON = float(os.environ.get("LEG_EASE", 1.0))
EASE = float(os.environ.get("LEG_EASE_K", 0.8))
EASE_TOUCH = 20.0       # N
EASE_HOLD = 0.2         # s


class Ease:
    def __init__(self, env, a_side: str, b_side: str, level: float):
        import mujoco
        m, A, B = env.model, env.me, env.opp
        self.level = float(level) * EASE_ON
        self.a = {m.geom(A.p + "shin_" + a_side).id, m.geom(A.p + "foot_" + a_side).id}
        self.b = {m.geom(B.p + "shin_" + b_side).id, m.geom(B.p + "foot_" + b_side).id}
        self.foot = np.flatnonzero(m.geom_bodyid == B.b["foot_" + b_side])
        self.mu0 = m.geom_friction[self.foot, 0].copy()
        self.pr0 = m.geom_priority[self.foot].copy()
        self.top = int(m.geom_priority.max()) + 1
        self.t_touch, self.eased, self.steps = None, False, 0
        self._f6 = np.zeros(6)
        self._mj = mujoco

    def step(self, env, dt):
        if self.level <= 0.0:
            return
        m, d = env.model, env.data
        n = d.ncon
        g1, g2 = d.contact.geom1[:n].tolist(), d.contact.geom2[:n].tolist()
        f = 0.0
        for ci in range(n):
            a, b = g1[ci], g2[ci]
            if (a in self.a and b in self.b) or (b in self.a and a in self.b):
                self._mj.mj_contactForce(m, d, ci, self._f6)
                f += abs(float(self._f6[0]))
        if f >= EASE_TOUCH:
            self.t_touch = env.t
        on = self.t_touch is not None and env.t - self.t_touch <= EASE_HOLD
        if on != self.eased:
            if on:
                m.geom_friction[self.foot, 0] = self.mu0 * (1.0 - EASE * self.level)
                m.geom_priority[self.foot] = self.top
            else:
                m.geom_friction[self.foot, 0] = self.mu0
                m.geom_priority[self.foot] = self.pr0
            self.eased = on
        self.steps += on


class Slide:
    """The hook's sliding foot (SLIDE_*): A's foot drawn round behind B's shin once A's
    lower leg comes near it. Forces into qfrc_applied each physics substep."""

    def __init__(self, env, a_side: str, b_side: str, level: float, aim=None):
        import mujoco
        m, A, B = env.model, env.me, env.opp
        self.level = float(level) * SLIDE_ON
        # (m past B's shin, m to its side, m up from its ankle, side fixed to the outside?): OVERLAY
        self.aim = aim or (SLIDE_PAST, 0.05, SLIDE_Z, False)
        self.out_side = 1.0 if a_side == "l" else -1.0      # B's attacked leg's outside, in my left
        self.r_level, self.f_level = fade(self.level, "radius", "hook"), fade(self.level, "force", "hook")   # (hookin: as hook)
        self.a_geoms = [m.geom(A.p + "shin_" + a_side).id, m.geom(A.p + "foot_" + a_side).id]
        self.b_geoms = [m.geom(B.p + "shin_" + b_side).id, m.geom(B.p + "foot_" + b_side).id]
        self.b_shin = m.geom(B.p + "shin_" + b_side).id
        self.a_foot, self.b_foot = A.b["foot_" + a_side], B.b["foot_" + b_side]
        self.fmax = SLIDE_W * self.f_level * A.body.mass * 9.81
        self.on_steps = 0
        self._mj = mujoco

    def step(self, env, dt):
        if self.level <= 0.0:
            return
        mj, m, d = self._mj, env.model, env.data
        r = SLIDE_R * self.r_level
        ft = np.zeros(6)
        if min(mj.mj_geomDistance(m, d, a, b, r + 0.01, ft) for a in self.a_geoms for b in self.b_geoms) > r:
            return
        u = d.xpos[env.opp.b["pelvis"]][:2] - d.xpos[env.me.b["pelvis"]][:2]
        u /= max(float(np.linalg.norm(u)), 1e-6)
        left = np.array([-u[1], u[0]])
        # the point on B's shin SLIDE_Z up from its ankle
        c = d.geom_xpos[self.b_shin]
        ax = d.geom_xmat[self.b_shin].reshape(3, 3)[:, 2]
        ank = d.xpos[self.b_foot]
        past, aside, up, fixed = self.aim
        t = (ank[2] + up - c[2]) / ax[2] if abs(ax[2]) > 1e-3 else 0.0
        half = float(m.geom_size[self.b_shin][1])
        q = c + float(np.clip(t, -half, half)) * ax
        f = d.xpos[self.a_foot]
        rel = f[:2] - q[:2]
        if float(np.linalg.norm(rel)) > SLIDE_NEAR:
            return
        side = self.out_side if fixed else (1.0 if float(rel @ left) >= 0.0 else -1.0)
        goal = np.array([*(q[:2] + past * u + side * aside * left), q[2]])
        F = SLIDE_K * (goal - f)
        n = float(np.linalg.norm(F))
        if n > self.fmax:
            F *= self.fmax / n
        mj.mj_applyFT(m, d, F, np.zeros(3), f, self.a_foot, d.qfrc_applied)
        self.on_steps += 1


class Lab:
    """One move and pair in one env: run a plan at a help level, score it."""

    def __init__(self, move: str, a: str, b: str, record: bool = False):
        from lift_lab import body
        from sumo.env import SumoEnv
        from sumo.stages import Drills
        self.move, self.names = move, (a, b)
        self.env = SumoEnv("drills_advanced", athletes=[body(a), body(b)], record=record)
        lab = self

        class LegStage(Drills):
            name = "leg_lab"
            slots = ("belt",)
            snap_types = ()
            own_share = 0.0
            shikiri_share = advance_share = hand_hold = 0.0
            strength = 1.0

            def draw_type(self, rng):
                return "own" if lab.move in OVERLAY else "belt"

            def reset(self, env, rng):
                super().reset(env, rng)
                lab._place(env, rng)

            def perturb(self, env, dt):
                super().perturb(env, dt)
                if lab.latch is not None:
                    lab.latch.step(env, dt)
                if lab.slide is not None:
                    lab.slide.step(env, dt)
                if lab.ease is not None:
                    lab.ease.step(env, dt)

        st = LegStage()
        if move == "hookin" or move in OVERLAY:
            st.advance_share = 1.0       # B walks in (Drills: advance_stage's policy)
        self.policy = None
        if move in OVERLAY:
            from sumo.opponent import FrozenPolicy
            self.policy = FrozenPolicy(LEG_POLICY)
        self.env.stages, self.env.stage = [st], st
        self.knobs = start_knobs(move)
        self.level = 1.0
        self.latch, self.slide, self.ease = None, None, None

    # ------------------------------------------------------------------ setup
    def _place(self, env, rng):
        A, B, d, m = env.me, env.opp, env.data, env.model
        ra = float(m.geom_size[m.geom(A.p + "mawashi").id][0])
        rb = float(m.geom_size[m.geom(B.p + "mawashi").id][0])
        sep = ra + rb + self.knobs["gap"]
        jit = rng.uniform(-0.15, 0.15)
        A.set_pose(d, xy=(-0.5 * sep, 0.0), yaw=0.0 + 0.3 * jit)
        B.set_pose(d, xy=(0.5 * sep, 0.0), yaw=np.pi + jit)
        # A's attacking side: my left (A's left foot / B's right leg, which stands on my left)
        self.a_side, self.b_side = "l", "r"
        self.latch, self.slide, self.ease = None, None, None
        A.grip_snap = None
        if self.move in OVERLAY:
            self.slide = Slide(env, self.a_side, self.b_side, self.level, OVERLAY[self.move])
            self.ease = Ease(env, self.a_side, self.b_side, self.level)
        elif self.move in ("hook", "hookin"):
            self.latch = Latch(env, self.a_side, self.b_side, self.level * LATCH_ON)
            self.slide = Slide(env, self.a_side, self.b_side, self.level)
            g = int(B.mawashi_geom)          # the clinch: the hands find their belt
            A.grip_snap = ({g}, int(m.geom_bodyid[g]), 0.12, True)
        else:
            gs = {int(m.geom(B.p + "thigh_" + self.b_side).id)}
            tb = int(m.geom_bodyid[next(iter(gs))])
            if self.level > 0.0:
                A.grip_snap = (gs, tb, SNAP_R * fade(self.level, "radius", "grab"), True)   # (geoms, body, radius, hold)
            gc = env.cfg.grip
            f = gc.max_force_flesh + fade(self.level, "force", "grab") * (WRAP_FORCE - gc.max_force_flesh)
            for x in gs:          # the wrap: the thigh hold as strong as the level says
                body_, _, _, reach = env.grippable[0][x]
                env.grippable[0][x] = (body_, f / B.mods.grip_resist, f, reach)

    # ------------------------------------------------------------------ plans
    def _overlay_action(self, t):
        """The policy's action, its attacking foot's target set by the plan while it runs, and the
        walk held off meanwhile (A_GAIT 0: with GaitParams.helpers_idle off the gait then adds
        nothing, so the other leg stands and the attacking foot is the plan's alone; until 2026-11-23 the
        walk kept stepping it and loading it as a stance leg, and help on and off played the same)."""
        from sumo.wrestler import A_GAIT, A_TARGETS
        k, env = self.knobs, self.env
        d, A, B = env.data, env.me, env.opp
        a = np.array(env.drive(0, self.policy, self._obs), dtype=float)
        o, Rh, _ = A.heading(d)
        pb = d.xpos[B.b["pelvis"]]
        if self.t_swing is None and float(np.linalg.norm((pb - o)[:2])) <= k["near"]:
            self.t_swing = t
        if self.t_swing is None or t - self.t_swing > k["hold_t"]:
            return a
        u = pb - o
        u[2] = 0.0
        u /= max(np.linalg.norm(u), 1e-6)
        left = np.array([-u[1], u[0], 0.0])
        Rb = d.xmat[B.b["pelvis"]].reshape(3, 3)
        bfwd = Rb[:, 0].copy()
        bfwd[2] = 0.0
        bfwd /= max(np.linalg.norm(bfwd), 1e-6)
        out = 1.0 if self.a_side == "l" else -1.0
        ank = d.xpos[B.b["foot_" + self.b_side]]
        goal = ank - k["back"] * bfwd + out * k["lat"] * left + np.array([0.0, 0.0, k["z"]])
        e = t - self.t_swing
        swing = float(np.clip(e / k["dur"], 0.0, 1.0))
        goal[2] += k["swing_z"] * np.sin(np.pi * swing)
        rs = float(k.get("reel_side", 0.0))
        way = (1.0 - abs(rs)) * -u + rs * (-out * left)
        way /= max(float(np.linalg.norm(way)), 1e-6)
        goal = goal + k["reel"] * float(np.clip((e - k["dur"]) / 0.3, 0.0, 1.0)) * way
        h = 2 if self.a_side == "l" else 3
        off = (goal - o) @ Rh - A.t_center[h] - A.target_offset[h]
        off[1] *= A.mirror_y[h]
        j = A_TARGETS.start + 3 * h
        a[j:j + 3] = np.clip(np.where(off >= 0, off / A.t_pos[h], off / A.t_neg[h]), -1.0, 1.0)
        a[A_GAIT] = 0.0
        return a

    def _hold(self, tg, extra):
        from sumo.wrestler import A_EFFORT
        A = self.env.me
        saved = A.targets_local
        A.targets_local = tg
        a = A.hold_action()
        A.targets_local = saved
        a[A_EFFORT] = 1.0
        for k, v in extra.items():
            a[k] = v
        return a

    def _hook_action(self, t):
        from sumo.wrestler import A_GAIT, A_GRIP, A_HEIGHT, A_TWIST
        k, env = self.knobs, self.env
        d, A, B, m = env.data, env.me, env.opp, env.model
        o, Rh, _ = A.heading(d)
        pb = d.xpos[B.b["pelvis"]]
        Rb = d.xmat[B.b["pelvis"]].reshape(3, 3)
        gid = m.geom(B.p + "mawashi").id
        rad, half = float(m.geom_size[gid][0]), float(m.geom_size[gid][1])
        u = pb - o
        u[2] = 0.0
        u /= max(np.linalg.norm(u), 1e-6)
        left = np.array([-u[1], u[0], 0.0])
        # the drive waits for the hook (until 2026-11-23 it came on by the clock, and the
        # search found B toppled by the clinch's push before any hook: yoritaoshi)
        if self.t_swing is None and t >= k["t_hook"] and (
                self.move == "hook" or float(np.linalg.norm((pb - o)[:2])) <= k["near"]):
            self.t_swing = t
        if self.t_hooked is None and self.t_swing is not None and self.latch.in_hook(env):
            self.t_hooked = t
        drive = 0.0 if self.t_hooked is None else float(np.clip((t - self.t_hooked) / k["drive_t"], 0.0, 1.0))
        tg = A.targets_local.copy()
        for h, s in ((0, 1.0), (1, -1.0)):          # hands on the belt's sides
            local = np.array([0.85 * rad * np.cos(0.6), -s * (0.8 * half + 0.85 * rad * np.sin(0.6)), -0.02])
            p = pb + Rb @ local + drive * (k["push"] * u - np.array([0.0, 0.0, k["down"]]))
            tg[h] = (p - o) @ Rh
        if self.t_swing is not None:
            fi = 2 if self.a_side == "l" else 3
            ank = d.xpos[B.b["foot_" + self.b_side]].copy()
            bfwd = Rb[:, 0].copy()
            bfwd[2] = 0.0
            bfwd /= max(np.linalg.norm(bfwd), 1e-6)
            side = 1.0 if self.a_side == "l" else -1.0     # my attacking side, + = my left
            goal = ank - k["back"] * bfwd + side * k["lat"] * left + np.array([0.0, 0.0, k["hook_z"]])
            swing = float(np.clip((t - self.t_swing) / 0.3, 0.0, 1.0))
            goal[2] += k["swing_z"] * np.sin(np.pi * min(swing, 1.0)) * (1.0 - drive)
            goal = goal - drive * k["reel"] * u
            tg[fi] = (goal - o) @ Rh
        grip = -1.0 if self.t_hooked is not None and t - self.t_hooked >= k["let_go"] else k.get("hold", 1.0)
        if grip < 0.0:
            env.me.grip_snap = None          # (the clinch's sticky belt off too)
        extra = {A_GRIP.start: grip, A_GRIP.start + 1: grip, A_HEIGHT: k["sink"], A_TWIST: k["twist"] * drive}
        if "give" in k:
            extra[A_GAIT.start] = k["give"] * drive
        return self._hold(tg, extra)

    def _grab_action(self, t):
        from sumo.wrestler import A_GAIT, A_GRIP, A_HEIGHT, A_PELVIS
        k, env = self.knobs, self.env
        d, A, B, m = env.data, env.me, env.opp, env.model
        o, Rh, _ = A.heading(d)
        tgid = m.geom(B.p + "thigh_" + self.b_side).id
        c = d.geom_xpos[tgid]
        R = d.geom_xmat[tgid].reshape(3, 3)
        half, rad = float(m.geom_size[tgid][1]), float(m.geom_size[tgid][0])
        ax = R[:, 2]
        knee_end = c - ax * half if (c - ax * half)[2] < (c + ax * half)[2] else c + ax * half
        hip_end = 2 * c - knee_end
        p = knee_end + k["along"] * (hip_end - knee_end)
        u = p - o
        u[2] = 0.0
        u /= max(np.linalg.norm(u), 1e-6)
        left = np.array([-u[1], u[0], 0.0])
        held = sum(g.active for g in A.grips)
        if held == 2 and self.t_held is None:
            self.t_held = t
        lift = 0.0 if self.t_held is None else float(np.clip((t - self.t_held - k["t_lift"]) / k["lift_time"], 0, 1))
        tg = A.targets_local.copy()
        w = k["wrap"]
        for h, s in ((0, 1.0), (1, -1.0)):          # either side of the thigh, wrapping toward its back
            q = p + rad * (s * np.cos(w) * left + np.sin(w) * u)
            q = q + lift * (np.array([0.0, 0.0, k["rise"]]) - k["pull"] * u)
            tg[h] = (q - o) @ Rh
        # going in, the walk eases off by `stop` (until 2026-11-23 it walked on until both hands
        # held, and the search found B bumped over before the grab: oshitaoshi)
        gap = float(np.linalg.norm(d.xpos[B.b["pelvis"]][:2] - o[:2]))
        walk = (k["walk"] * float(np.clip((gap - k["stop"]) / 0.3, 0.0, 1.0)) if self.t_held is None
                else k["drive"] * lift)
        extra = {A_GRIP.start: 1.0 if t > 0.1 else -1.0, A_GRIP.start + 1: 1.0 if t > 0.1 else -1.0,
                 A_HEIGHT: k["sink"] + lift * (k["height_end"] - k["sink"]),
                 A_PELVIS: k["pitch"] * (1.0 - lift), A_GAIT.start: walk}
        return self._hold(tg, extra)

    # ------------------------------------------------------------------ run
    def run(self, knobs: dict, seed: int = 0, level: float = 1.0, seconds: float = SECONDS,
            verbose: bool = False) -> dict:
        from sumo import kimarite
        from sumo.strategies import ground_force
        self.knobs, self.level = dict(knobs), float(level)
        env = self.env
        self._obs, _ = env.reset(seed=seed)
        self.t_held, self.t_hooked, self.t_swing = None, None, None
        A, B, d, m = env.me, env.opp, env.data, env.model
        bfoot = set(int(x) for x in np.flatnonzero(m.geom_bodyid == B.b["foot_" + self.b_side]))
        half_w = 0.5 * B.body.mass * 9.81
        n2 = max(1, int(round(0.2 / env.dt)))
        unload, tip, hold_t, hook_t = [], 0.0, None, None
        thigh = m.geom_bodyid[m.geom(B.p + "thigh_" + self.b_side).id]
        res = {"a_fell": False, "b_down": False, "kimarite": None, "fits": False, "trip_side": None}
        act = (self._overlay_action if self.move in OVERLAY else
               self._hook_action if self.move in ("hook", "hookin") else self._grab_action)
        from sumo.strategies import LegsWatch
        watch = LegsWatch(env)          # the legs slot's own win rule (strategies.LEGS_*)
        for _ in range(int(seconds / env.dt)):
            self._obs, _, term, trunc, info = env.step(act(env.t))
            watch.step(env)
            unload.append(float(np.clip(1.0 - ground_force(env, bfoot) / half_w, 0.0, 1.0)))
            feet = 0.5 * (d.xpos[B.b["foot_l"]][:2] + d.xpos[B.b["foot_r"]][:2])
            tip = max(tip, float(np.linalg.norm(d.subtree_com[B.b["pelvis"]][:2] - feet)))
            if any(g.active and g.body == thigh for g in A.grips):
                hold_t = env.t
            if self.latch is not None and self.latch.in_hook(env):
                hook_t = env.t
            if verbose and len(unload) % 10 == 0:
                lat = self.latch
                print(f"  t={env.t:4.2f} unload={unload[-1]:4.2f} tip={tip:4.2f} grips="
                      f"{[int(g.body) for g in A.grips]} latch={'on' if lat and lat.on else '-'}")
            if term or trunc:
                res["a_fell"] = bool(info.get("loss"))
                res["kimarite"] = info.get("kimarite")
                res["b_down"] = bool(res["kimarite"]) and not res["a_fell"]
                if res["b_down"]:
                    try:
                        res["trip_side"] = kimarite.classify(env, 0)[1].get("trip_side")
                    except Exception:
                        pass
                break
        u = np.array(unload)
        un = float(np.convolve(u, np.ones(n2) / n2, "valid").max()) if len(u) >= n2 else float(u.mean())
        tip_s = float(np.clip(tip / 0.3, 0.0, 1.0))
        # fits: a trip by name, or B went down off the attacked leg: in the last FIT_WINDOW s
        # the latch (hook) or a thigh hold (grab) was on and that foot carried little
        # (the hook's geometry, not the latch: with the help off there is no latch, and until
        # 2026-11-23 a help-off hook could never fit)
        last = hook_t if self.latch is not None else hold_t
        nw = max(1, int(round(FIT_WINDOW / env.dt)))
        off_leg = float(u[-nw:].mean()) >= FIT_UNLOAD if len(u) else False
        # the lab's first count (the planned leg, the help's own geometry) and the slot's rule
        # (strategies.LegsWatch: any leg of theirs my leg / foot / hand worked on), which judges
        # since 2026-11-23
        res["fits_lab"] = res["b_down"] and (res["kimarite"] in ("sotogake", "uchigake") or (
            last is not None and env.t - last <= FIT_WINDOW and off_leg))
        res["fits"] = res["b_down"] and watch.fits(res["kimarite"])
        res["off_leg"] = res["b_down"] and watch.off_leg() is not None      # before the belt / push test
        res["belt_or_push"] = watch.belt_or_push()
        res.update(score=round(2.0 * res["fits"] + 0.5 * (res["b_down"] and not res["fits"])
                               - 1.0 * res["a_fell"] + 0.5 * un + 0.5 * tip_s, 4),
                   unload=round(un, 3), tip=round(tip, 3), t_end=round(env.t, 2),
                   latched=bool(self.latch is not None and self.latch.made),
                   held=hold_t is not None, hooked=self.t_hooked is not None,
                   slid=bool(self.slide is not None and self.slide.on_steps),
                   eased=bool(getattr(self, "ease", None) is not None and self.ease.steps))
        return res

    def mean(self, knobs, seeds=SEARCH_SEEDS, level=1.0) -> tuple[float, list]:
        rs = [self.run(knobs, s, level) for s in seeds]
        return float(np.mean([r["score"] for r in rs])), rs


# ---------------------------------------------------------------------- search
def _search(args):
    move, a, b, gens, pop, seed = args
    import cma
    lab = Lab(move, a, b)
    best = {"score": -9.0}
    t0 = time.time()
    es = cma.CMAEvolutionStrategy(np.clip(to_unit(move, start_knobs(move)), 0.02, 0.98), 0.3,
                                  {"bounds": [0.0, 1.0], "popsize": pop, "seed": seed, "verbose": -9})
    for _ in range(gens):
        xs = es.ask()
        fs = []
        for x in xs:
            kn = to_knobs(move, x)
            s, rs = lab.mean(kn)
            fs.append(-s)
            if s > best["score"]:
                best = {"score": round(s, 4), "knobs": kn,
                        "runs": [{k: v for k, v in r.items()} for r in rs]}
        es.tell(xs, fs)
        if es.stop():
            break
    best["evals"] = es.countevals
    best["minutes"] = round((time.time() - t0) / 60, 1)
    return move, a, b, best


def _load(path):
    return json.load(open(path)) if os.path.exists(path) else {}


def _save(path, table):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w") as fh:
        json.dump(table, fh, indent=1)
    os.replace(path + ".tmp", path)


def search(moves, pairs, gens, pop, procs):
    from multiprocessing import Pool
    table = _load(BEST)
    jobs = [(mv, a, b, gens, pop, 1 + i) for i, (mv, (a, b)) in enumerate((mv, p) for mv in moves for p in pairs)]
    print(f"searching {len(jobs)} (move, pair)s, {gens} generations x {pop} x {len(SEARCH_SEEDS)} seeds, "
          f"{procs} processes", flush=True)
    with Pool(procs) as pool:
        for mv, a, b, best in pool.imap_unordered(_search, jobs):
            key = f"{mv}:{a}:{b}"
            if key not in table or best["score"] >= table[key]["score"]:
                table[key] = best
            r = best["runs"]
            print(f"{mv:5s} {a:>7} vs {b:<7} score {best['score']:5.2f}  B down {sum(x['b_down'] for x in r)}/{len(r)}"
                  f"  fits {sum(x['fits'] for x in r)}  A fell {sum(x['a_fell'] for x in r)}  "
                  f"{[x['kimarite'] for x in r]}  ({best['minutes']} min)", flush=True)
            _save(BEST, table)


# ---------------------------------------------------------------------- help levels
def _levels(args):
    key, knobs, seeds, levels = args
    mv, a, b = key.split(":")
    lab = Lab(mv, a, b)
    out = {}
    for lv in levels:
        rs = [lab.run(knobs, s, lv) for s in seeds]
        out[str(lv)] = {"b_down": sum(r["b_down"] for r in rs), "fits": sum(r["fits"] for r in rs),
                        "fits_lab": sum(r["fits_lab"] for r in rs),
                        "off_leg": sum(r["off_leg"] for r in rs),
                        "a_fell": sum(r["a_fell"] for r in rs), "n": len(rs),
                        "kimarite": sorted({str(r["kimarite"]) for r in rs if r["kimarite"]}),
                        "latched_or_held": sum(r["latched"] or r["held"] for r in rs), "hooked": sum(r.get("hooked", False) for r in rs)}
    return key, out


def levels(seeds: int, procs: int, levels_=(1.0, 0.5, 0.0)):
    from multiprocessing import Pool
    table = _load(BEST)
    jobs = [(k, v["knobs"], list(range(100, 100 + seeds)), levels_) for k, v in table.items()]
    res = {}
    with Pool(procs) as pool:
        for key, out in pool.imap_unordered(_levels, jobs):
            res[key] = out
            print(key, "  ".join(f"help {lv}: fits {o['fits']}/{o['n']} (off a leg {o['off_leg']}, lab count {o['fits_lab']}, B down {o['b_down']}, A fell {o['a_fell']}, "
                                 f"latched/held {o["latched_or_held"]}, hooked {o["hooked"]}) {o['kimarite']}" for lv, o in out.items()),
                  flush=True)
    _save(os.path.join(OUT, "levels.json"), res)


# ---------------------------------------------------------------------- record
def record(levels_=(1.0, 0.0), seeds=(100,), out=None):
    """Each best plan at each level and seed, one replay each (meta "success": the legs rule's
    verdict, so the replay grid tags PASS / FAIL). `out`: a folder (default the set's)."""
    from sumo.replay import export_replay
    out = out or OUT
    os.makedirs(out, exist_ok=True)
    table = _load(BEST)
    index = []
    for key, best in table.items():
        mv, a, b = key.split(":")
        lab = Lab(mv, a, b, record=True)
        for lv in levels_:
            for seed in seeds:
                r = lab.run(best["knobs"], seed, lv)
                how = ("A fell" if r["a_fell"] else f"B {r['kimarite']}" if r["b_down"] else "no finish")
                tail = "" if len(seeds) == 1 else f"__s{seed}_{'pass' if r['fits'] else 'fail'}"
                name = f"{mv}__{a}__{b}__help{lv:g}{tail}.json"
                meta = {"stage": "leg lab", "success": bool(r["fits"]),
                        "note": f"{mv} {a} vs {b}, help {lv:g}, seed {seed}: {how}"
                                f"{' (legs win)' if r['fits'] else ''}",
                        "leg_lab": {"move": mv, "a": a, "b": b, "level": lv, "seed": seed,
                                    "knobs": best["knobs"], **{k: v for k, v in r.items()}}}
                export_replay(lab.env, lab.env.frames, os.path.join(out, name), meta=meta)
                index.append({"file": name, **meta["leg_lab"]})
                print(f"recorded {name}: {meta['note']}", flush=True)
    with open(os.path.join(out, "index.json"), "w") as fh:
        json.dump({"type": "leg_lab", "runs": index}, fh, indent=1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--search", action="store_true")
    ap.add_argument("--levels", action="store_true")
    ap.add_argument("--record", action="store_true")
    ap.add_argument("--record-seeds", type=int, default=1, help="--record: seeds per plan (from 100)")
    ap.add_argument("--record-levels", default="1,0", help="--record: help levels")
    ap.add_argument("--out", default=None, help="--record: folder (default the set's)")
    ap.add_argument("--show", help="move:A:B, the best (or starting) plan step by step")
    ap.add_argument("--move", default="both", choices=["hook", "hookin", "grab", "kick", "sweep", "hookp",
                                                       "overlay", "both"])
    ap.add_argument("--set", default="core")
    ap.add_argument("--pairs", default="core")
    ap.add_argument("--gens", type=int, default=15)
    ap.add_argument("--pop", type=int, default=12)
    ap.add_argument("--procs", type=int, default=6)
    ap.add_argument("--seeds", type=int, default=16)
    ap.add_argument("--level", type=float, default=1.0)
    ap.add_argument("--level-list", default="1,0.5,0", help="--levels: the help levels to play")
    a = ap.parse_args()
    use_set(a.set)
    moves = ["hook", "grab"] if a.move == "both" else list(OVERLAY) if a.move == "overlay" else [a.move]
    if a.search:
        search(moves, pairs_for(a.pairs), a.gens, a.pop, a.procs)
    if a.levels:
        levels(a.seeds, a.procs, tuple(float(x) for x in a.level_list.split(",")))
    if a.record:
        record(tuple(float(x) for x in a.record_levels.split(",")), tuple(range(100, 100 + a.record_seeds)),
               a.out and os.path.abspath(a.out))
    if a.show:
        mv, l, b = a.show.split(":")
        knobs = _load(BEST).get(a.show, {}).get("knobs", start_knobs(mv))
        r = Lab(mv, l, b).run(knobs, 0, a.level, verbose=True)
        print(r)


if __name__ == "__main__":
    main()
