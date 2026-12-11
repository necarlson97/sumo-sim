"""sumo.stages.recovery: Sumo (the bout stage) and Recover (catch a fall)."""
from __future__ import annotations

import numpy as np

from ..mathutil import clamp
from ..shaping import Potential
from .base import Stage
from .locomotion import HarderPerturbed
from .bout import OpponentStage


class Sumo(OpponentStage):
    name = "sumo"
    max_time = 60.0
    opponent_fights = True


from .. import recover as _recover  # noqa: E402  (Recover's helpers and docs)
class Recover(HarderPerturbed):
    __doc__ = _recover.__doc__
    name = "recover"
    max_time = 6.0
    push_share = 0.0
    shikiri_share = 0.0
    low_start = 1.0                 # always crouched to the asked-for height first
    free_time = 2.0                 # s from the start with no pay for keeping still or the hip height (catch footsteps are free)
    height_back = 1.0               # s over which the height pay then fades back in
    tip_k = 0.35
    lean_force = _recover.LEAN_TOP
    angle_max = 30.0                # deg
    reach_max = 0.30                # m
    release = 0.0                   # angled's added tip past difficulty 1 (recover.release; 0 at the gate)
    cap_phi = 10.0                  # capture shaping (recover docstring): its potential's top,
    cap_scale = 0.1                 # x leg length of XCoM past the feet to fall to 1 / e of it
    gamma = 0.99                    # train.py's PPO gamma
    grav_min = 0.5                  # the hand-hold: gravity x this at full help (recover docstring)
    DIALS = {**HarderPerturbed.DIALS, "tip": "tip_k", "lean": "lean_force", "angle": "angle_max",
             "reach": "reach_max", "release": "release"}
    # catch_side: catch's sideways share (recover.DIRS' two side entries, 0.3 of its starts), its
    # own type since 2026-11-20 so it has its own difficulty (recover docstring "Sideways")
    TYPES = {"catch": 0.245, "catch_side": 0.105, "angled": 0.35, "pressed": 0.3}

    def episode_types(self) -> dict[str, float]:
        return dict(self.TYPES)

    def _choose_mode(self, rng):
        self.mode, self.still = "still", True
        self.direction, self.speed, self.random_sign = (0.0, 0.0), (0.0, 0.0), False
        return None

    def reset(self, env, rng):
        kind = Stage.draw_type(self, rng)
        super().reset(env, rng)                     # still, at a goal height, crouched there
        # the hand-hold: gravity lowered (to grav_min at full help; after Locomotion.reset,
        # which sets it from its own aid), so a fall plays out slower and a late catch footstep
        # still lands in time; gone by the gate
        env.model.opt.gravity[:] = self._g0 * (1.0 - (1.0 - self.grav_min) * self.hand_hold_level())
        self.ep_type = kind
        self._t0 = env.t
        self._phi = Potential(self.gamma)
        w, d = env.me, env.data
        # judged (ladder evals, which seed every episode): the start's draws come from the
        # episode's number alone, as evenly spread quantiles over the whole range (catch:
        # TIP_LO to the top; angled: ANGLE_LO to the top), so every eval body meets the same
        # set and none is dealt a run of the hardest by luck. Training draws catch's k and
        # angled's lean in a band under the dial (CATCH_BAND; half the dial to it), so the
        # difficulty only rises as the hard starts are caught
        i = None if not self.judging or env.episode_seed is None else env.episode_seed % 1000
        q = _recover.quantiles(i, rng)
        dirs = _recover.dirs_for(kind)
        shares = np.array([s for s, _, _ in dirs])
        cum = np.cumsum(shares / shares.sum())
        _, centre, spread = dirs[min(int(np.searchsorted(cum, q[0], side="right")), len(cum) - 1)]
        ang = centre + (2.0 * q[1] - 1.0) * spread
        _, Rh, _ = w.heading(d)
        u = Rh[:2, :2] @ np.array([np.cos(ang), np.sin(ang)])
        u /= np.linalg.norm(u)
        self.tip_dir, self.tip_ang = u, float(ang)
        self.next_push = np.inf                     # no random shoves after
        self.push, self.pushing, self.lean_w, self.angled_info = None, False, 0.0, None
        self.tip_drawn, self.tip_speed = 0.0, 0.0
        if kind == "pressed":
            lo = _recover.LEAN_LO
            self.lean_w = lo + q[2] * max(0.0, self.lean_force - lo)     # x body weight
            f = self.lean_w * w.body.mass * _recover.G
            vec = np.array([u[0], u[1], -_recover.LEAN_DOWN])
            vec *= f / np.linalg.norm(vec[:2])
            self.push = (w.b["chest"], vec, float(_recover.LEAN_DUR[0] + q[3] * (_recover.LEAN_DUR[1] - _recover.LEAN_DUR[0])))
            self.pushing = True
            self.tip_drawn = float(_recover.LEAN_TIP[0] + q[4] * (_recover.LEAN_TIP[1] - _recover.LEAN_TIP[0]))  # sway, XCoM inside
            self.tip_speed = _recover.tip(env, u, self.tip_drawn)
        elif kind == "angled":
            lo = _recover.ANGLE_LO if i is not None else max(_recover.ANGLE_LO, 0.5 * self.angle_max)
            theta = lo + q[2] * max(0.0, self.angle_max - lo)
            self.angled_info = _recover.angled(env, u, np.radians(theta), self.reach_max, rng)
            self.tip_drawn = float(self.angled_info["k"])
            if self.release > 0.0:         # past difficulty 1: let go tipping toward the lean
                extra = q[3] * self.release
                self.tip_drawn, self.tip_speed = _recover.release(env, u, extra)
                self.angled_info["release"] = float(extra)
            if env.record:                 # the replay opens on the leaned pose, not the crouch it replaced
                env.discard_lead_in()
        else:                                        # catch
            lo = _recover.TIP_LO if i is not None else self.tip_k - _recover.CATCH_BAND
            self.tip_drawn = float(lo + q[2] * max(0.0, self.tip_k - lo))
            self.tip_speed = _recover.tip(env, u, self.tip_drawn)

    action_help = {}                # (no action help: the world's, lowered gravity)

    def hand_hold_prior(self, env, a):
        return None                 # the hand-hold is the lowered gravity (reset), not crouch_walk's posture help

    def assist_level(self) -> float:
        return 0.0                  # nor its training wheels

    def task_reward(self, env):
        # the first free_time s: the still command's pay for keeping still is held at its
        # full value whatever the body does, so a catch footstep costs nothing (the lean, the
        # height and staying up still count)
        free = env.t - self._t0 < self.free_time
        if free:
            tol, self.still_tol = self.still_tol, 1e9
        try:
            r, done, info = super().task_reward(env)
        finally:
            if free:
                self.still_tol = tol
        # the height pay too: held at full for free_time, then faded back in over
        # height_back s, so a catch footstep that drops the hips costs nothing while it lasts
        el = env.t - self._t0
        f = float(clamp((el - self.free_time) / self.height_back, 0.0, 1.0)) if self.height_back > 0             else float(el >= self.free_time)
        if f < 1.0:
            pay = self.terms.get("height", 0.0)
            held = (1.0 - f) * self.height_weight + f * pay
            r += held - pay
            self.terms["height"] = held
        info["tip_k"] = self.tip_drawn
        k = _recover.xcom_k(env)
        phi = self.cap_phi * float(np.exp(-max(0.0, k) / self.cap_scale))
        shaping = self._phi.step(env, phi)
        self.terms["capture"] = shaping
        info["xcom_out"] = max(0.0, k)
        return r + shaping, done, info
