"""sumo.stages.standing: standing stages: Stand, ShikiriRise, the Pushes mixin and StandPerturbed."""
from __future__ import annotations

import numpy as np

from ..body import pelvis_height
from ..env import PUSH_PRIV
from .base import LOW_POSE, Stage, balance_reward, blend_pose, shikiri_for


# ======================================================================
class Stand(Stage):
    asks_velocity = True             # (Stage.intent_velocity: its C_VEL, 0 = stand still)
    name = "stand"

    def task_reward(self, env):
        r, info = balance_reward(env)
        return 0.5 + r, False, info


class ShikiriRise(Stage):
    """Rise from shikiri and hold. Fists may rest on the clay only until they
    lift off: once they've been clear for `release_time`, any hand touch is a
    fall (no catching yourself after an over-eager rise). A hard cap
    (`max_hands_down`) stops it from simply staying down. The rise should be
    controlled: fast upward centre-of-mass speed and both feet leaving the
    ground (a leap) are penalised."""
    asks_velocity = True             # (Stage.intent_velocity: its C_VEL, 0 = stand still)
    name = "shikiri_rise"
    max_time = 20.0
    release_time = 0.25        # s hands must stay off the clay before they count as lifted
    max_hands_down = 3.0       # s, hands down after this is a fall regardless
    rise_speed_ok = 1.0        # m/s of upward COM speed before the penalty starts
    rise_speed_weight = 0.5    # per (m/s) above that
    airborne_penalty = 0.5     # per step with neither sole on the clay
    # early cut (Stage.early_cut): once risen and still for `cut_after` s (hands released, head
    # at `cut_height` of its standing height or more, pelvis slower than `cut_speed`), the rest is
    # standing, which stand / stand_perturbed train
    cut_after = 3.0            # s
    cut_height = 0.85          # balance_reward's "height" (risen wrestlers stand still at 0.87-0.95)
    cut_speed = 0.2            # m/s

    full_shikiri_prob = 0.5

    def reset(self, env, rng):
        # Reference-state init: half the episodes start in full shikiri, the rest
        # part-way between standing and shikiri, so rising is learnable from
        # shallow crouches first.
        alpha = 1.0 if rng.random() < self.full_shikiri_prob else rng.uniform(0.0, 1.0)
        q, pitch = shikiri_for(env.me)
        pose = blend_pose(env.me, q, alpha)
        env.me.set_pose(env.data, pose, xy=rng.uniform(-0.5, 0.5, 2),
                        yaw=rng.uniform(-np.pi, np.pi), pitch=alpha * pitch, noise=0.03, rng=rng)
        self.cmd_world = {}
        self.hands_released = False
        self._hands_off_for = 0.0
        self._still_for = 0.0
        self._pace_z = None
        self.cut_draw(rng)

    def _paces(self):
        return True

    def allowed_floor(self, env):
        if self.hands_released or env.t > self.max_hands_down:
            self.hands_released = True
            return None
        arms = set(env.me.arm_geoms.tolist())
        if arms & env.events["floor_geoms"][0]:
            self._hands_off_for = 0.0
        else:
            self._hands_off_for += env.dt
            if self._hands_off_for >= self.release_time:
                self.hands_released = True
        return env.me.arm_geoms     # this step's touch (if any) is still allowed

    def task_reward(self, env):
        r, info = balance_reward(env)
        w = env.me
        vz = float(env.data.subtree_linvel[w.b["pelvis"]][2])
        leap = self.rise_speed_weight * max(0.0, vz - self.rise_speed_ok)
        airborne = self.airborne_penalty if w.foot_contact.sum() == 0 else 0.0
        info["hands_released"] = float(self.hands_released)
        self.terms["leap"], self.terms["airborne"] = -leap, -airborne
        if self._cuttable:
            v = float(np.linalg.norm(env.data.subtree_linvel[w.b["pelvis"]]))
            still = self.hands_released and info["height"] >= self.cut_height and v < self.cut_speed
            self._still_for = self._still_for + env.dt if still else 0.0
            self.cut = self._still_for >= self.cut_after
        return 0.5 + r - leap - airborne, False, info


class Pushes:
    """Random outside pushes on random bodies: short shoves and sustained
    leans, one at a time. `push_scale` scales both force ranges (forces are
    also scaled by the body's mass).

    Pushes are sized by the tipping moment they make about the feet, not by raw
    force: the drawn force is what a push at the hips (the standing pelvis height
    h_ref) would get, and a push higher up, at height h, gets force x h_ref / h:
    the same push strength is about equally hard on the head as on the hips.
    Pushes below the hips keep the drawn force (`moment_floor` 1): a push on a
    foot doesn't tip the body, it sweeps the leg, and sized by moment (1.67x the
    force at a floor of 0.6) foot pushes went from 11% to 35% followed by a fall.
    (measured with scripts/push_falls.py, removed 2026-12-11: with raw force, upper-body leans caused ~45% of falls.)"""
    push_scale = 1.0
    moment_floor = 1.0

    def privileged_obs(self, env, i) -> np.ndarray:
        """For the critic (env.PUSH_PRIV): the push on wrestler 0 now, in its heading
        frame: force / body weight, point relative to the waist root, s left, on."""
        out = np.zeros(PUSH_PRIV)
        if i != 0 or getattr(self, "push", None) is None:
            return out
        body, force, left = self.push
        w, d = env.me, env.data
        o, Rh, _ = w.heading(d)
        out[0:3] = (force @ Rh) / (w.body.mass * 9.81)
        out[3:6] = (d.xipos[body] - o) @ Rh
        out[6], out[7] = left, 1.0
        return out
    moment_sized = True               # False: raw force (as before 2026-11)

    def reset_pushes(self, rng):
        self.rng = rng
        self.push = None          # (body, force, remaining)
        self.next_push = rng.uniform(1.5, 3.0)

    def perturb(self, env, dt):
        d = env.data
        w = env.me
        if self.push is not None:
            body, force, left = self.push
            d.xfrc_applied[body, :3] = force
            left -= dt
            if left <= 0:
                d.xfrc_applied[body, :3] = 0.0
                self.push = None
            else:
                self.push = (body, force, left)
            return
        self.next_push -= dt
        if self.next_push <= 0:
            rng = self.rng
            body = int(rng.choice(w.body_ids))
            ang = rng.uniform(-np.pi, np.pi)
            direction = np.array([np.cos(ang), np.sin(ang), rng.uniform(-0.3, 0.3)])
            ms = w.mass_scale * self.push_scale
            shove = rng.random() < 0.5
            if shove:                # short shove
                force, dur = rng.uniform(150, 450) * ms, rng.uniform(0.1, 0.25)
            else:                    # sustained lean
                force, dur = rng.uniform(40, 150) * ms, rng.uniform(1.0, 3.0)
            ground = min(d.site_xpos[w.site["foot_l"]][2], d.site_xpos[w.site["foot_r"]][2])
            h_ref = pelvis_height(w.k, w.mods)
            h = float(d.xipos[body][2] - ground)
            if self.moment_sized:
                force *= h_ref / max(h, self.moment_floor * h_ref)   # same tipping moment as at the hips
            self.push = (body, direction * force, dur)
            self.next_push = rng.uniform(1.0, 3.0)
            if getattr(self, "push_log", None) is not None:   # scripts/montage.py's screening (hardest shove)
                _, Rh, _ = w.heading(d)
                vec = direction * force
                loc = vec @ Rh                                  # heading frame: x forward, y left
                self.push_log.append(dict(
                    t=float(env.t), body=env.model.body(body).name[len(w.p):], kind="shove" if shove else "lean",
                    force=float(np.linalg.norm(vec)), dur=float(dur), impulse=float(np.linalg.norm(vec) * dur),
                    fwd=float(loc[0]), left=float(loc[1]), up=float(loc[2]), height=h,
                    moment=float(np.hypot(loc[0], loc[1]) * h)))


class StandPerturbed(Pushes, Stage):
    asks_velocity = True             # (Stage.intent_velocity: its C_VEL, 0 = stand still)
    name = "stand_perturbed"
    max_time = 30.0

    def reset(self, env, rng):
        env.me.set_pose(env.data, LOW_POSE, xy=rng.uniform(-0.5, 0.5, 2),
                        yaw=rng.uniform(-np.pi, np.pi), pitch=0.3, noise=0.05, rng=rng)
        self.cmd_world = {}
        self.reset_pushes(rng)

    def task_reward(self, env):
        r, info = balance_reward(env)
        return 0.5 + r, False, info
