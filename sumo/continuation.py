"""Continuing a bout with other policies at the helm: one recording, one seamless
replay, the drivers changing hands at seams.

A **driver** is what moves one wrestler: a frozen policy plus a **role**, what that
wrestler is asked. A policy only makes sense answering the questions it trained on:
the stage-written parts of its observation (the command, hip-height, strategy and clock
inputs) and what its hip-height action is relative to (Wrestler.height_base). A role
stands in for a stage there (SumoEnv.roles); role None is the stage's own (the bout's,
for the fight policies). A seam can swap the policy, the role or both.

    bout = Bout(env, Driver("fight", pol), Driver("fight", pol))   # after env.reset(...)
    while not bout.done:
        bout.step()
        if bout.decided_now:                        # the stage called the bout
            bout.hand_over(1 - bout.winner, Driver("stand", recover_pol, Stand()), "fell")
    bout.end()                                      # close the recording
    data = build_replay(env, env.frames, {..., **bout.meta()})

The bout's own decision is kept as it is called (env.result: the replay's verdict, win
touch, crowd cheer), and the episode plays on past it (env.play_on) to the Bout's own
`max_time`, or the stage's time limit for one never decided. Segments go in the replay's
meta "segments": [{t0, t1, east, west, why}] (replay clock, driver names).

Bout.snapshot() / restore() carry env.snapshot() plus the Bout's own state, for
branching continuations off one moment (sumo/snapshot.py).

Roles so far: Stand (the recover / harder_perturbed family's still command: stand still
facing a fixed way at an asked-for hip height). A get-up policy will want its own.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field

import numpy as np

from .body import pelvis_height
from .env import BEAT_OBS, CMD_DIM, HEIGHT_OBS, POSE_OBS, STRAT_K
from .mathutil import clamp


class Role:
    """What one wrestler is asked, in place of the stage (SumoEnv.roles). Defaults: the
    sumo stage's (nothing asked, no strategy, standing hip height)."""
    name = "role"
    max_time = 60.0               # s the clock input counts down over (the stage's max_time)

    def start(self, env, i: int):
        """Called at the hand-over."""
        self.t0 = env.t

    def before_step(self, env, i: int):
        """Each step before the action is applied (where a stage's shape_action runs)."""
        env.wrestlers[i].height_base = 1.0

    def command(self, env, i: int) -> np.ndarray:
        return np.zeros(CMD_DIM)

    def height(self, env, i: int) -> np.ndarray:
        return np.zeros(HEIGHT_OBS)

    def strategy(self, env, i: int) -> np.ndarray:
        return np.zeros(STRAT_K)

    def beat(self, env, i: int) -> np.ndarray:
        return np.zeros(BEAT_OBS)

    def pose(self, env, i: int) -> np.ndarray:
        return np.zeros(POSE_OBS)

    def t_left(self, env, i: int) -> float:
        return max(0.0, 1.0 - (env.t - self.t0) / self.max_time)


class Stand(Role):
    """Stand still, facing the way the wrestler faced at the hand-over, the asked-for hip
    height moving from where the hips are toward `height` (x standing) at `rate` /s, as
    the recover stage asks (Locomotion's still command; its clock over 6 s)."""
    name = "stand"
    max_time = 6.0

    def __init__(self, height: float = 0.9, rate: float = 0.3, low: float = 0.55):
        self.goal, self.rate, self.low = height, rate, low

    def start(self, env, i):
        from .stages import _yaw_of
        super().start(env, i)
        w, d = env.wrestlers[i], env.data
        self.face_yaw = _yaw_of(w, d)
        self.h = float(clamp(d.xpos[w.b["pelvis"]][2] / pelvis_height(w.k, w.mods), self.low, 1.0))

    def before_step(self, env, i):
        step = self.rate * env.dt
        self.h += float(clamp(self.goal - self.h, -step, step))
        env.wrestlers[i].height_base = self.h

    def command(self, env, i):
        from .stages import C_FACE, _wrap, _yaw_of
        c = np.zeros(CMD_DIM)        # C_VEL 0: keep still
        dy = _wrap(self.face_yaw - _yaw_of(env.wrestlers[i], env.data))
        c[C_FACE] = (np.cos(dy), np.sin(dy), 1.0)
        return c

    def height(self, env, i):
        return np.array([self.h - 1.0, 1.0])


@dataclass
class Driver:
    name: str                     # for the replay's segments ("fight", "stand", a run name...)
    policy: object                # obs -> action (opponent.FrozenPolicy)
    role: Role | None = None      # None: the stage's own questions


@dataclass
class Bout:
    env: object
    east: Driver
    west: Driver
    max_time: float = 10.0        # s (replay clock) the bout plays on to once decided ...
    after: float | None = None    # ... or this long after the decision, if set
    obs: np.ndarray | None = None  # east's observation now (env.reset's; None: observed here)
    segments: list = field(default_factory=list)
    winner: int | None = None     # 0 east, 1 west, None undecided / draw
    decided: bool = False
    decided_now: bool = False     # the step just taken was the one the stage called it on
    done: bool = False
    _decided_t: float = 0.0

    def __post_init__(self):
        env = self.env
        env.play_on = True
        env.roles = [None, None]
        for i, d in enumerate((self.east, self.west)):
            self._seat(i, d)
        if self.obs is None or self.east.role is not None:
            self.obs = env.observe(0)
        self.segments = [self._segment("start")]

    def _seat(self, i: int, d: Driver):
        role = copy.deepcopy(d.role) if d.role is not None else None    # (its own state per seat)
        if role is not None:
            role.start(self.env, i)
        self.env.roles[i] = role

    def _segment(self, why: str) -> dict:
        return {"t0": round(self.env.rec_t, 3), "t1": None, "east": self.east.name, "west": self.west.name,
                "why": why}

    def hand_over(self, side: int, driver: Driver, why: str = ""):
        """From the next step, `driver` moves wrestler `side` (0 east, 1 west)."""
        if side == 0:
            self.east = driver
        else:
            self.west = driver
        self._seat(side, driver)
        if side == 0:                 # (asked other questions now)
            self.obs = self.env.observe(0)
        now, last = round(self.env.rec_t, 3), self.segments[-1]
        if last["t0"] == now and len(self.segments) > 1:     # another hand-over at the same moment
            whys = [w for w in (last["why"], why) if w]
            self.segments[-1] = {**self._segment(", ".join(dict.fromkeys(whys)))}
            return
        last["t1"] = now
        self.segments.append(self._segment(why))

    def step(self):
        env = self.env
        # (east's observation is the one step() returned, west's taken just before the
        # step: the same moments and order as the stage driving B, bout.run_bout)
        a0 = env.drive(0, self.east.policy, self.obs)
        a1 = env.drive(1, self.west.policy, env.observe(1)) if env.opp is not None else None
        self.obs, _, term, trunc, info = env.step(a0, a1)
        self.decided_now = False
        if term and not self.decided:
            self.decided = self.decided_now = True
            self._decided_t = env.rec_t
            self.winner = 0 if info.get("win") else 1 if info.get("loss") else None
        if self.decided:
            limit = self.max_time if self.after is None else self._decided_t + self.after
            self.done = env.rec_t >= limit - 1e-9
        else:
            self.done = bool(trunc)

    def end(self):
        """Close the recording (env.end_recording) and the last segment."""
        self.env.end_recording()
        self.segments[-1]["t1"] = round(self.env.rec_t, 3)
        self.env.play_on = False

    def meta(self) -> dict:
        return {"segments": [dict(s) for s in self.segments]}

    # --- branching -------------------------------------------------------
    _OWN = ("east", "west", "obs", "segments", "winner", "decided", "decided_now", "done", "_decided_t",
            "max_time", "after")

    def snapshot(self):
        own = {k: getattr(self, k) for k in self._OWN}
        own = {**own, "segments": copy.deepcopy(own["segments"])}
        return self.env.snapshot(), own

    def restore(self, snap):
        env_snap, own = snap
        self.env.restore(env_snap)
        for k, v in own.items():
            setattr(self, k, copy.deepcopy(v) if k == "segments" else v)
