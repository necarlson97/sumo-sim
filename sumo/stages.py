"""Curriculum stages. Each stage sets up the scene, the command the policy sees,
the reward, termination, and (for later stages) what the opponent does.

Stages, in curriculum order:

  stand            start upright, stay upright (soles only) for 30 s
  shikiri_rise     start in the shikiri crouch (fists down), rise, hold
  stand_perturbed  start low, stand, survive random shoves on random limbs
  walk_forward     walk forward, chest facing forward
  walk_backward    walk backward, chest facing forward
  strafe           side-step left / right, chest facing forward
  walk_perturbed   walk forward / backward / sideways while being shoved
  goto_facing      walk to a point, keep chest pointed in a given direction
  goto_gaze        walk to a point, keep head pointed at a 3-D spot
  box_push_over    topple a heavy standing box onto its back (away from you)
  box_pull_over    topple it onto its face (toward you; needs grip)
  box_mixed        commanded: push over / pull over / push out of the ring
  static_opponent  beat a frozen "just stand there" wrestler
  sumo             full self-play bout

Rewards are roughly within [-1, 1] per step plus terminal bonuses.
"""
from __future__ import annotations

import glob
import os

import numpy as np

from .body import SceneSpec
from .env import CMD_DIM

# command vector layout (see env.observe): all positional fields in heading frame
C_VEL = slice(0, 2)       # desired planar velocity (forward, left)
C_GOAL = slice(2, 5)      # goal x, y, valid
C_FACE = slice(5, 8)      # cos, sin of desired yaw relative to current, valid
C_GAZE = slice(8, 12)     # gaze point x, y, z, valid
C_BOX = slice(12, 15)     # one-hot: push over / pull over / push out
C_FIGHT = 15
C_CLOCK = slice(16, 18)   # gait clock: sin, cos of the stride phase (0, 0 = no clock)

# Deep crouch, wide knees, trunk forward, fists on the clay (found by a small
# grid search so the fists are the only thing besides the soles touching down).
SHIKIRI_POSE = {
    "hip_flex_l": 1.9, "hip_flex_r": 1.9, "hip_abd_l": 0.9, "hip_abd_r": 0.9,
    "hip_rot_l": -0.4, "hip_rot_r": -0.4, "knee_l": 2.4, "knee_r": 2.4,
    "ankle_flex_l": 0.45, "ankle_flex_r": 0.45, "lumbar_flex": 0.9, "thoracic_flex": 0.2,
    "neck_flex": -0.6, "shoulder_flex_l": 1.2, "shoulder_flex_r": 1.2,
    "shoulder_abd_l": 0.3, "shoulder_abd_r": 0.3, "elbow_l": 0.4, "elbow_r": 0.4,
}
SHIKIRI_PITCH = 0.5
LOW_POSE = {
    "hip_flex_l": 0.9, "hip_flex_r": 0.9, "hip_abd_l": 0.35, "hip_abd_r": 0.35,
    "hip_rot_l": -0.2, "hip_rot_r": -0.2, "knee_l": 1.2, "knee_r": 1.2,
    "ankle_flex_l": 0.4, "ankle_flex_r": 0.4, "lumbar_flex": 0.3, "neck_flex": -0.3,
    "shoulder_flex_l": 0.5, "shoulder_flex_r": 0.5, "elbow_l": 0.8, "elbow_r": 0.8,
}


def blend_pose(w, pose: dict, alpha: float) -> dict:
    """Joint angles alpha of the way from the neutral stance to `pose`."""
    nominal = dict(zip(w.joint_names, w.q_nom))
    return {n: (1 - alpha) * nominal[n] + alpha * v for n, v in pose.items()}


def _yaw_of(w, d) -> float:
    return w.heading(d)[2]


def _wrap(a):
    return (a + np.pi) % (2 * np.pi) - np.pi


ACTION_BOUND_WEIGHT = 0.05   # per (unit beyond +-1)^2, summed over action dims


class Stage:
    name = "base"
    scene = SceneSpec(1)            # flat floor; the box and bout stages use the dohyo
    max_time = 30.0
    fall_penalty = 10.0
    ring_out_loses = False

    head_scale = 1.0          # multiplies the head-steadiness cost (curricula ramp it in)

    def __init__(self, **kw):
        self.kw = kw

    def set_progress(self, steps: int):
        """Training steps done so far on this ladder rung (hook for curricula)."""

    # --- setup ---------------------------------------------------------
    def reset(self, env, rng):
        env.me.set_pose(env.data, xy=rng.uniform(-0.5, 0.5, 2), yaw=rng.uniform(-np.pi, np.pi),
                        noise=0.04, rng=rng)
        self.cmd_world = {}

    def perturb(self, env, dt):
        pass

    def opponent_action(self, env):
        return np.zeros(env.action_space.shape)

    # --- command (per observer, converted to their heading frame) -------
    def command_obs(self, env, i) -> np.ndarray:
        c = np.zeros(CMD_DIM)
        cw = self.cmd_world
        d = env.data
        w = env.wrestlers[i]
        if i != 0:
            return self.opponent_command(env, i)
        if "vel" in cw:
            c[C_VEL] = cw["vel"]
        if "goal" in cw:
            c[C_GOAL] = (*env.heading_xy(i, [*cw["goal"], 0.0])[:2], 1.0)
        if "face_yaw" in cw:
            dy = _wrap(cw["face_yaw"] - _yaw_of(w, d))
            c[C_FACE] = (np.cos(dy), np.sin(dy), 1.0)
        if "gaze" in cw:
            c[C_GAZE] = (*env.heading_xy(i, cw["gaze"]), 1.0)
        if "box_mode" in cw:
            c[C_BOX][cw["box_mode"]] = 1.0
        if cw.get("fight"):
            c[C_FIGHT] = 1.0
        return c

    def opponent_command(self, env, i):
        return np.zeros(CMD_DIM)

    # --- reward --------------------------------------------------------
    def evaluate(self, env):
        """Return (reward, terminated, info). `self.terms` is left holding the
        reward split into named parts (for replays): "task" plus any parts the
        stage's task_reward names itself, and the posture costs."""
        self.terms = {}
        fell = env.fell(0, self.allowed_floor(env))
        out = self.ring_out_loses and env.events["out_of_ring"][0]
        if fell or out:
            self.terms = {"fall": -self.fall_penalty}
            return -self.fall_penalty, True, {"fell": fell, "out": out}
        r, done, info = self.task_reward(env)
        self._task_term(r)
        return r + self.posture_terms(env), done, info

    def _task_term(self, r: float):
        """Book what task_reward returned as "task", minus the parts it already named."""
        named = sum(self.terms.values())
        self.terms = {"task": float(r) - named, **self.terms}

    def allowed_floor(self, env):
        return None

    def task_reward(self, env):
        return 0.0, False, {}

    def posture_terms(self, env) -> float:
        """Small shared costs: muscle effort, action jerk, head jitter, and
        actions beyond the [-1, 1] the body actually uses."""
        w = env.me
        effort = w.muscles.avg_effort
        prev = getattr(self, "_prev_action", w.action)
        jerk = float(np.mean((w.action - prev) ** 2))
        self._prev_action = w.action.copy()
        # steady head: penalise head acceleration (jitter, bobbing, snapping)
        cfg = env.cfg
        head = min((env.head_acc[0] / cfg.head_jitter_scale) ** 2, 4.0)
        excess = np.maximum(np.abs(env.raw_action) - 1.0, 0.0)
        bound = ACTION_BOUND_WEIGHT * float(np.sum(excess ** 2))
        t = self.terms
        t["effort"], t["jerk"], t["bound"] = -0.2 * effort, -0.05 * jerk, -bound
        t["head"] = -self.head_scale * cfg.head_jitter_weight * head
        return t["effort"] + t["jerk"] + t["head"] + t["bound"]


def balance_reward(env, w=None, height_frac=0.95, moving=False) -> tuple[float, dict]:
    """Upright, tall, centred over the feet, not drifting. ~[0, 1]. With
    `moving` (the walk stages) only upright and tall count: being centred over
    the feet and not drifting are exactly what a walking step gives up."""
    d = env.data
    w = w or env.me
    chest_up = d.xmat[w.b["chest"]].reshape(3, 3)[2, 2]
    pelvis_up = d.xmat[w.b["pelvis"]].reshape(3, 3)[2, 2]
    head_z = d.site_xpos[w.site["head"]][2]
    head_nom = w.t_center[4][2] + w.t_center[2][2] * -1   # neutral head height above floor
    height = np.clip(head_z / (height_frac * head_nom), 0.0, 1.0)
    com = d.subtree_com[w.b["pelvis"]]
    fl, fr = d.site_xpos[w.site["foot_l"]], d.site_xpos[w.site["foot_r"]]
    mid = 0.5 * (fl + fr)
    com_off = np.linalg.norm((com - mid)[:2])
    com_vel = np.linalg.norm(d.subtree_linvel[w.b["pelvis"]][:2])
    r = 0.25 * max(chest_up, 0) + 0.15 * max(pelvis_up, 0) + 0.25 * height
    if moving:
        r /= 0.65
    else:
        r += 0.2 * np.exp(-(com_off / 0.08) ** 2) + 0.15 * np.exp(-(com_vel / 0.3) ** 2)
    return float(r), {"height": float(height), "com_off": float(com_off)}


# ======================================================================
class Stand(Stage):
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
    name = "shikiri_rise"
    max_time = 20.0
    release_time = 0.25        # s hands must stay off the clay before they count as lifted
    max_hands_down = 3.0       # s, hands down after this is a fall regardless
    rise_speed_ok = 1.0        # m/s of upward COM speed before the penalty starts
    rise_speed_weight = 0.5    # per (m/s) above that
    airborne_penalty = 0.5     # per step with neither sole on the clay

    full_shikiri_prob = 0.5

    def reset(self, env, rng):
        # Reference-state init: half the episodes start in full shikiri, the rest
        # part-way between standing and shikiri, so rising is learnable from
        # shallow crouches first.
        alpha = 1.0 if rng.random() < self.full_shikiri_prob else rng.uniform(0.0, 1.0)
        pose = blend_pose(env.me, SHIKIRI_POSE, alpha)
        env.me.set_pose(env.data, pose, xy=rng.uniform(-0.5, 0.5, 2),
                        yaw=rng.uniform(-np.pi, np.pi), pitch=alpha * SHIKIRI_PITCH, noise=0.03, rng=rng)
        self.cmd_world = {}
        self.hands_released = False
        self._hands_off_for = 0.0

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
        return 0.5 + r - leap - airborne, False, info


class Pushes:
    """Random outside pushes on random bodies: short shoves and sustained
    leans, one at a time. `push_scale` scales both force ranges (forces are
    also scaled by the body's mass)."""
    push_scale = 1.0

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
            if rng.random() < 0.5:   # short shove
                force, dur = rng.uniform(150, 450) * ms, rng.uniform(0.1, 0.25)
            else:                    # sustained lean
                force, dur = rng.uniform(40, 150) * ms, rng.uniform(1.0, 3.0)
            self.push = (body, direction * force, dur)
            self.next_push = rng.uniform(1.0, 3.0)


class StandPerturbed(Pushes, Stage):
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


class Locomotion(Stage):
    """Track a planar velocity command (heading frame) while chest faces a fixed yaw.

    Reward: a small alive bonus, velocity tracking (0 standing still, so standing
    pays little), posture/facing terms scaled up by how well it's tracking, and a
    touchdown bonus for each swing of one foot while the other stands (legged_gym's
    "feet air time"), which pays for stepping before tracking does.

    Tracking is half the body's velocity, half the feet's: the midpoint between
    the feet, smoothed over `feet_tau`, has to move at the commanded velocity too.
    Leaning or falling moves the body but not the feet, so it only earns half; and
    the touchdown bonus only pays for a swing that carried the foot `step_min`
    along the command (no kicking a leg back to push the body forward).

    Gait clock: the command carries sin/cos of a stride phase (period drawn per
    episode from `gait_period`). The left foot should swing while sin > 0, the
    right while sin < 0, with double support around the crossings. Each step pays
    `contact_weight` for feet matching that pattern (on the clay in stance, off it
    in swing; standing on both feet averages 0) and `swing_weight` for a swinging
    foot moving along the command (Siekmann et al.'s periodic reward composition,
    roughly). The head-steadiness cost is ramped in over the rung (`head_ramp`
    training steps), since early stepping is anything but smooth.

    Starts (`start_mix`): standing still; "stagger" -- already moving with the
    feet split front and back, the clock starting the rear foot's swing; and
    "swing" -- mid-step, moving, standing on one foot with the other raised and
    ahead (left or right at random), the clock at mid-swing for it and the swing
    already counting for the touchdown bonus, so landing it pays straight away
    (reference-state initialisation). Forward and backward walks only: strafing
    falls back to a moving start with the neutral stance."""
    name = "walk_forward"
    max_time = 20.0
    speed = (0.2, 0.8)
    direction = (1.0, 0.0)       # in the initial heading frame
    random_sign = False

    start_mix = (0.4, 0.2, 0.4)      # probabilities: standing, stagger, swing
    moving_start_frac = (0.3, 0.8)   # of the commanded speed (stagger starts)
    swing_start_frac = (0.5, 1.0)    # of the commanded speed (swing starts)
    stagger = 0.25                   # rad of hip flexion split between the legs on a stagger start
    # swing start, per unit of a random amplitude in swing_amp: swing hip / knee flexion
    # (forward walk: foot ~0.36 m ahead and ~0.1 m up at 1), stance hip extension (ankle
    # flexed back by the same so its sole sits flat)
    swing_hip, swing_knee, stance_hip = 0.6, 0.6, 0.15
    swing_hip_back = -0.15           # swing hip for a backward walk (the foot goes behind)
    swing_amp = (0.6, 1.0)
    swing_air = 0.3                  # s the raised foot counts as already airborne (landing it pays ~2)
    # still: a zero velocity command (stand where you are, chest to the heading). No
    # clock (its inputs read 0), no gait or touchdown rewards, and tracking pays for
    # keeping body and feet within `still_tol` m/s of motionless.
    still = False
    still_tol = 0.2
    alive_bonus = 0.1
    track_weight = 0.8
    air_min, air_max = 0.15, 0.45    # s of swing: below min earns nothing, above max isn't paid
    air_weight = 15.0                # per s of swing beyond air_min, paid at touchdown
    gait_period = (0.8, 1.0)         # s per stride (two steps)
    clock_band = 0.3                 # |sin(phase)| below this blends stance <-> swing (double support)
    contact_weight = 0.3
    swing_weight = 0.2
    head_ramp = (2e6, 15e6)          # rung steps: no head cost before the first, full after the second
    step_min = 0.05                  # m a swing must carry the foot along the command to be paid
    feet_tau = 0.4                   # s, smoothing of the feet-midpoint velocity

    def reset(self, env, rng):
        yaw = rng.uniform(-np.pi, np.pi)
        v = rng.uniform(*self.speed)
        sgn = rng.choice([-1, 1]) if self.random_sign else 1
        self.v_cmd = np.zeros(2) if self.still else np.array(self.direction) * v * sgn
        c, s = np.cos(yaw), np.sin(yaw)
        v_world = np.array([c * self.v_cmd[0] - s * self.v_cmd[1], s * self.v_cmd[0] + c * self.v_cmd[1]])
        kind = "stand" if self.still else             rng.choice(["stand", "stagger", "swing"], p=np.array(self.start_mix) / sum(self.start_mix))
        nominal = dict(zip(env.me.joint_names, env.me.q_nom))
        sx = float(np.sign(self.v_cmd[0]))    # +1 forward walk, -1 backward, 0 strafe
        pose, swing_foot = None, None
        if kind == "stagger" and sx != 0.0:
            # one leg ahead along the walking direction, the other behind
            lead = rng.choice([-1, 1])   # +1: left foot ahead along the walk
            k = self.stagger * sx * lead
            pose = {"hip_flex_l": nominal["hip_flex_l"] + k, "hip_flex_r": nominal["hip_flex_r"] - k,
                    # ankles the other way, so both soles land flat
                    "ankle_flex_l": nominal["ankle_flex_l"] - k, "ankle_flex_r": nominal["ankle_flex_r"] + k}
        elif kind == "swing" and sx != 0.0:
            swing_foot = int(rng.integers(2))      # 0 left, 1 right
            sw, st = ("l", "r") if swing_foot == 0 else ("r", "l")
            amp = rng.uniform(*self.swing_amp)
            hip = self.swing_hip if sx > 0 else self.swing_hip_back
            pose = {f"hip_flex_{sw}": nominal[f"hip_flex_{sw}"] + amp * hip,
                    f"knee_{sw}": nominal[f"knee_{sw}"] + amp * self.swing_knee,
                    f"hip_flex_{st}": nominal[f"hip_flex_{st}"] - amp * sx * self.stance_hip,
                    f"ankle_flex_{st}": nominal[f"ankle_flex_{st}"] + amp * sx * self.stance_hip}
        env.me.set_pose(env.data, pose, xy=rng.uniform(-0.3, 0.3, 2), yaw=yaw, noise=0.04, rng=rng)
        kick = np.zeros(2)
        if kind != "stand":
            rd = env.me.root_d
            kick = v_world * rng.uniform(*(self.swing_start_frac if kind == "swing" else self.moving_start_frac))
            env.data.qvel[rd:rd + 2] = kick
        self.face_yaw = yaw
        self.cmd_world = {"vel": self.v_cmd, "face_yaw": yaw}
        self.period = rng.uniform(*self.gait_period)
        # clock: left swings over phase (0, 0.5), right over (0.5, 1)
        if swing_foot is not None:       # mid-swing for the raised foot
            self.phase0 = 0.25 if swing_foot == 0 else 0.75
        elif pose is not None:           # stagger: the rear foot swings first
            self.phase0 = 0.5 if lead > 0 else 0.0
        else:
            self.phase0 = rng.uniform(0.0, 1.0)
        self.air = np.zeros(2)       # s each foot has been off the clay
        self.u_cmd = v_world / max(float(np.linalg.norm(v_world)), 1e-6)   # world unit command direction
        feet = self._feet_xy(env)
        self.lift_at = feet.copy()   # where each foot was when it last left the clay
        if swing_foot is not None:   # as if it lifted off beside the stance foot swing_air ago
            self.air[swing_foot] = self.swing_air
            self.lift_at[swing_foot] = feet[1 - swing_foot]
        self.start_kind = kind
        self.feet_mid = feet.mean(axis=0)
        self.feet_vel = np.zeros(2)  # smoothed velocity of the feet midpoint
        self.feet_prev = feet.copy()
        # for the replay's target marker: a spot that keeps a fixed lead ahead of
        # the wrestler along the commanded world velocity; kick is the planar
        # velocity a moving start gave the hips (zero for a standing start)
        self.target = {"at": np.array(env.data.qpos[env.me.root_q:env.me.root_q + 2]), "vel": v_world,
                       "follow": env.me.b["pelvis"], "kick": kick}

    def set_progress(self, steps: int):
        a, b = self.head_ramp
        self.head_scale = float(np.clip((steps - a) / (b - a), 0.0, 1.0))

    def _phase(self, env) -> float:
        return (self.phase0 + env.t / self.period) % 1.0

    def stance_weights(self, env) -> np.ndarray:
        """Per foot (left, right): +1 should be on the clay, -1 should be swinging,
        in between around the double-support crossings."""
        s = np.sin(2 * np.pi * self._phase(env))
        return np.clip(np.array([-s, s]) / self.clock_band, -1.0, 1.0)

    def command_obs(self, env, i):
        c = super().command_obs(env, i)
        if i == 0 and not self.still:
            ph = 2 * np.pi * self._phase(env)
            c[C_CLOCK] = (np.sin(ph), np.cos(ph))
        return c

    def gait_terms(self, env, speed: float) -> tuple[float, float]:
        """(contact, swing), each ~[-1, 1]: feet matching the clock's stance/swing
        pattern, and swinging feet moving along the command (at 2x body speed = 1)."""
        cw = self.stance_weights(env)
        fc = env.me.foot_contact > 0
        contact = float(np.mean(cw * np.where(fc, 1.0, -1.0)))
        feet = self._feet_xy(env)
        v_feet = (feet - self.feet_prev) / env.dt
        self.feet_prev = feet
        fwd = np.clip(v_feet @ self.u_cmd / (2.0 * speed), -1.0, 1.0)
        swing = float(np.mean(np.maximum(-cw, 0.0) * fwd))
        return contact, swing

    @staticmethod
    def _feet_xy(env) -> np.ndarray:
        w, d = env.me, env.data
        return np.array([d.site_xpos[w.site["foot_l"]][:2], d.site_xpos[w.site["foot_r"]][:2]])

    def step_reward(self, env) -> float:
        """Touchdown bonus: on landing, air_weight * (swing time - air_min), the
        swing capped at air_max, never negative (a short tap or contact flicker
        isn't punished, so lifting a foot to try a step costs nothing). Only
        swings with the other foot down count (no hops), and only a swing that
        moved the foot `step_min` along the command."""
        fc = env.me.foot_contact > 0
        feet = self._feet_xy(env)
        r = 0.0
        for i in range(2):
            if fc[i]:
                if self.air[i] > 0.0 and (feet[i] - self.lift_at[i]) @ self.u_cmd >= self.step_min:
                    r += self.air_weight * max(0.0, min(self.air[i], self.air_max) - self.air_min)
                self.air[i] = 0.0
                self.lift_at[i] = feet[i]   # stays at the last stance spot once the foot lifts
            elif fc[1 - i]:
                self.air[i] += env.dt
            else:
                self.air[i] = 0.0     # both feet up: a hop, not a step
        return r

    def task_reward(self, env):
        d = env.data
        w = env.me
        # command is in the *desired* facing frame, measured in world
        c, s = np.cos(self.face_yaw), np.sin(self.face_yaw)
        v_world = d.subtree_linvel[w.b["pelvis"]][:2]
        v_cmd_world = np.array([c * self.v_cmd[0] - s * self.v_cmd[1], s * self.v_cmd[0] + c * self.v_cmd[1]])
        # track: 1 at the commanded speed along the commanded direction, falling
        # linearly to 0 at standing still (or at twice the speed), negative going
        # the wrong way, minus sideways drift -- so standing earns nothing here
        speed = max(float(np.linalg.norm(v_cmd_world)), 1e-3)
        u = v_cmd_world / speed

        def tracking(v):
            if self.still:
                return float(np.clip(1.0 - np.linalg.norm(v) / self.still_tol, -1.0, 1.0))
            along = float(v @ u)
            side = float(np.linalg.norm(v - along * u))
            return float(np.clip(1.0 - abs(along - speed) / speed - 0.5 * min(side / speed, 1.0), -1.0, 1.0))

        mid = self._feet_xy(env).mean(axis=0)
        a = min(1.0, env.dt / self.feet_tau)
        self.feet_vel = (1 - a) * self.feet_vel + a * (mid - self.feet_mid) / env.dt
        self.feet_mid = mid
        track_body, track_feet = tracking(v_world), tracking(self.feet_vel)
        track = 0.5 * (track_body + track_feet)
        chest = d.xmat[w.b["chest"]].reshape(3, 3)[:, 0]
        face = np.exp(-_wrap(np.arctan2(chest[1], chest[0]) - self.face_yaw) ** 2 / 0.1)
        bal, info = balance_reward(env, height_frac=0.85, moving=True)
        # posture only pays in full while tracking, so standing tall and still isn't a living
        posture = (0.1 * face + 0.2 * bal) * (0.3 + 0.7 * max(track, 0.0))
        steps = self.step_reward(env)
        contact, swing = self.gait_terms(env, speed)
        if self.still:
            steps, contact, swing = 0.0, 0.0, 0.0
        gait = self.contact_weight * contact + self.swing_weight * swing
        info["track"], info["track_body"], info["track_feet"] = track, track_body, track_feet
        info["gait_contact"] = contact
        self.terms["track"] = self.track_weight * track      # own colours in the replay's reward chart
        self.terms["steps"] = steps
        self.terms["gait"] = gait
        return self.alive_bonus + self.track_weight * track + posture + steps + gait, False, info


class WalkForward(Locomotion):
    name = "walk_forward"


class WalkBackward(Locomotion):
    """Walk backward -- mixed, per episode, with walking forward (at
    walk_forward's speeds) and standing still on a zero command, so the
    shared stepping skill isn't bent toward one direction and the forward
    walk isn't forgotten. The ladder judges the backward walk alone."""
    name = "walk_backward"
    direction = (-1.0, 0.0)
    speed = (0.1, 0.5)
    mode_mix = {"backward": 0.5, "forward": 0.35, "still": 0.15}

    def reset(self, env, rng):
        names = list(self.mode_mix)
        p = np.array([self.mode_mix[n] for n in names], dtype=float)
        self.mode = names[rng.choice(len(names), p=p / p.sum())]
        cls = WalkForward if self.mode == "forward" else WalkBackward
        self.direction, self.speed = cls.direction, cls.speed
        self.still = self.mode == "still"
        super().reset(env, rng)


class Strafe(Locomotion):
    name = "strafe"
    direction = (0.0, 1.0)
    speed = (0.1, 0.5)
    random_sign = True


class WalkPerturbed(Pushes, Locomotion):
    """Walk forward, backward or sideways (picked per episode, with that
    stage's speed range) while being shoved, like stand_perturbed but at
    `push_scale` of its strength."""
    name = "walk_perturbed"
    push_scale = 0.6
    modes = (WalkForward, WalkBackward, Strafe)

    def reset(self, env, rng):
        mode = self.modes[rng.integers(len(self.modes))]
        self.direction, self.speed, self.random_sign = mode.direction, mode.speed, mode.random_sign
        super().reset(env, rng)
        self.reset_pushes(rng)


class GotoFacing(Stage):
    name = "goto_facing"
    max_time = 20.0

    def reset(self, env, rng):
        env.me.set_pose(env.data, xy=rng.uniform(-0.5, 0.5, 2), yaw=rng.uniform(-np.pi, np.pi),
                        noise=0.04, rng=rng)
        r = rng.uniform(0, 1.6)
        a = rng.uniform(-np.pi, np.pi)
        self.goal = np.array([r * np.cos(a), r * np.sin(a)])
        self.cmd_world = {"goal": self.goal, "face_yaw": rng.uniform(-np.pi, np.pi)}
        self.target = {"at": self.goal}
        self._prev_dist = None

    def _goal_terms(self, env):
        d = env.data
        w = env.me
        dist = np.linalg.norm(d.xpos[w.b["pelvis"]][:2] - self.goal)
        prog = 0.0 if self._prev_dist is None else (self._prev_dist - dist) / env.dt
        self._prev_dist = dist
        return dist, np.clip(prog, -1, 1)

    def task_reward(self, env):
        d = env.data
        w = env.me
        dist, prog = self._goal_terms(env)
        chest = d.xmat[w.b["chest"]].reshape(3, 3)[:, 0]
        face = np.exp(-_wrap(np.arctan2(chest[1], chest[0]) - self.cmd_world["face_yaw"]) ** 2 / 0.2)
        bal, info = balance_reward(env, height_frac=0.85)
        info["goal_dist"] = float(dist)
        return 0.2 + 0.3 * prog + 0.3 * np.exp(-dist / 0.3) + 0.2 * face + 0.2 * bal, False, info


class GotoGaze(GotoFacing):
    name = "goto_gaze"

    def reset(self, env, rng):
        super().reset(env, rng)
        del self.cmd_world["face_yaw"]
        r = rng.uniform(1.5, 4.0)
        a = rng.uniform(-np.pi, np.pi)
        self.cmd_world["gaze"] = np.array([r * np.cos(a), r * np.sin(a), rng.uniform(0.3, 2.5)])

    def task_reward(self, env):
        d = env.data
        w = env.me
        dist, prog = self._goal_terms(env)
        head = d.site_xpos[w.site["head"]]
        look = d.xmat[w.b["head"]].reshape(3, 3)[:, 0]
        to = self.cmd_world["gaze"] - head
        to /= np.linalg.norm(to)
        gaze = np.exp(-(1 - float(look @ to)) / 0.05)
        bal, info = balance_reward(env, height_frac=0.85)
        info["goal_dist"] = float(dist)
        return 0.2 + 0.3 * prog + 0.3 * np.exp(-dist / 0.3) + 0.2 * gaze + 0.2 * bal, False, info


# ---------------------------------------------------------------------- box
class BoxStage(Stage):
    name = "box_push_over"
    scene = SceneSpec(1, box=True, dohyo=True)     # pushing out means over the bales
    max_time = 20.0
    ring_out_loses = True
    modes = (0,)        # 0 push over (onto back), 1 pull over (onto face), 2 push out

    def reset(self, env, rng):
        yaw = rng.uniform(-np.pi, np.pi)
        pos = rng.uniform(-0.3, 0.3, 2)
        env.me.set_pose(env.data, xy=pos, yaw=yaw, noise=0.04, rng=rng)
        dist = rng.uniform(0.7, 1.0)
        bxy = pos + dist * np.array([np.cos(yaw), np.sin(yaw)])
        # box local +x ("face") points back at the wrestler
        env.set_box(bxy, yaw + np.pi + rng.uniform(-0.2, 0.2))
        self.mode = int(rng.choice(self.modes))
        self.cmd_world = {"box_mode": self.mode}
        self._prev = None

    def _box_state(self, env):
        d = env.data
        Rb = d.xmat[env.box_body].reshape(3, 3)
        return Rb[2, 0], Rb[2, 2], np.hypot(*d.xpos[env.box_body][:2])   # face-up-ness, upright-ness, radius

    def task_reward(self, env):
        face_up, upright, rad = self._box_state(env)
        if self.mode == 0:
            score = face_up
            done = face_up > 0.9
        elif self.mode == 1:
            score = -face_up
            done = face_up < -0.9
        else:
            score = rad / env.cfg.ring_radius
            done = env.events["box_out"]
        prog = 0.0 if self._prev is None else (score - self._prev) / env.dt
        self._prev = score
        d = env.data
        hand_mid = 0.5 * (d.site_xpos[env.me.site["hand_l"]] + d.site_xpos[env.me.site["hand_r"]])
        reach = np.exp(-np.linalg.norm(hand_mid - d.xpos[env.box_body]) / 0.5)
        bal, info = balance_reward(env, height_frac=0.8)
        r = 0.1 + 0.5 * np.clip(prog, -1, 1) + 0.2 * reach + 0.2 * bal
        if done:
            r += 10.0
        info["box_score"] = float(score)
        return r, bool(done), info


class BoxPushOver(BoxStage):
    name = "box_push_over"
    modes = (0,)


class BoxPullOver(BoxStage):
    name = "box_pull_over"
    modes = (1,)


class BoxMixed(BoxStage):
    name = "box_mixed"
    modes = (0, 1, 2)


# ---------------------------------------------------------------------- opponents
class OpponentStage(Stage):
    """Bout against wrestler B. B is driven by a frozen policy (or holds still)."""
    name = "static_opponent"
    scene = SceneSpec(2, dohyo=True)
    max_time = 30.0
    ring_out_loses = True
    win_bonus = 10.0
    opponent_fights = False

    def __init__(self, opponent_path: str | None = None, opponent_pool: str | None = None,
                 pool_refresh: int = 20, **kw):
        super().__init__(**kw)
        self.opponent_path = opponent_path
        self.opponent_pool = opponent_pool
        self.pool_refresh = pool_refresh
        self._policy = None
        self._episodes = 0

    def _maybe_load_opponent(self, rng):
        from .opponent import FrozenPolicy
        path = self.opponent_path
        if self.opponent_pool:
            if self._policy is not None and self._episodes % self.pool_refresh:
                return
            pool = sorted(glob.glob(os.path.join(self.opponent_pool, "*.zip")))
            if pool:
                # bias toward recent snapshots, keep some old ones for robustness
                idx = len(pool) - 1 - min(int(rng.exponential(len(pool) / 3)), len(pool) - 1)
                path = pool[idx]
        if path and (self._policy is None or self._policy.path != path):
            self._policy = FrozenPolicy(path)

    def reset(self, env, rng):
        self._maybe_load_opponent(rng)
        self._episodes += 1
        sep = rng.uniform(0.8, 1.0)
        a = rng.uniform(-np.pi, np.pi)
        off = sep * np.array([np.cos(a), np.sin(a)])
        pose = SHIKIRI_POSE if self.opponent_fights else None
        pitch = SHIKIRI_PITCH if self.opponent_fights else 0.0
        env.me.set_pose(env.data, pose, xy=-off, yaw=a, pitch=pitch, noise=0.04, rng=rng)
        env.opp.set_pose(env.data, pose, xy=off, yaw=a + np.pi, pitch=pitch, noise=0.04, rng=rng)
        self.cmd_world = {"fight": True}
        self._prev_edge = None

    def allowed_floor(self, env):
        return env.me.arm_geoms if (self.opponent_fights and env.t < 1.5) else None

    def opponent_command(self, env, i):
        c = np.zeros(CMD_DIM)
        c[C_FIGHT] = 1.0 if self.opponent_fights else 0.0
        return c

    def opponent_action(self, env):
        if self._policy is None:
            return np.zeros(env.action_space.shape)
        return self._policy(env.observe(1))

    def evaluate(self, env):
        self.terms = {}
        allowed_b = env.opp.arm_geoms if (self.opponent_fights and env.t < 1.5) else None
        me_lost = env.fell(0, self.allowed_floor(env)) or env.events["out_of_ring"][0]
        opp_lost = env.fell(1, allowed_b) or env.events["out_of_ring"][1]
        if me_lost or opp_lost:
            r = (self.win_bonus if opp_lost else 0.0) - (self.win_bonus if me_lost else 0.0)
            self.terms = {"outcome": r}
            return r, True, {"win": opp_lost and not me_lost, "loss": me_lost and not opp_lost}
        d = env.data
        me, op = env.me, env.opp
        # push the opponent toward the edge, stay central yourself
        R = env.cfg.ring_radius
        opp_edge = R - np.hypot(*d.xpos[op.b["pelvis"]][:2])
        my_edge = R - np.hypot(*d.xpos[me.b["pelvis"]][:2])
        prog = 0.0 if self._prev_edge is None else (self._prev_edge - opp_edge) / env.dt
        self._prev_edge = opp_edge
        # face the opponent's face
        to = d.site_xpos[op.site["head"]] - d.site_xpos[me.site["head"]]
        to /= max(np.linalg.norm(to), 1e-6)
        look = d.xmat[me.b["head"]].reshape(3, 3)[:, 0]
        facing = float(look @ to)
        op_up = d.xmat[op.b["chest"]].reshape(3, 3)[2, 2]
        bal, info = balance_reward(env, height_frac=0.7)
        r = (0.3 * np.clip(prog, -1, 1) + 0.1 * np.tanh(my_edge) - 0.1 * (1 - facing)
             + 0.1 * (1 - op_up) + 0.1 * bal)
        self._task_term(r)
        return r + self.posture_terms(env), False, info


class StaticOpponent(OpponentStage):
    name = "static_opponent"


class Sumo(OpponentStage):
    name = "sumo"
    max_time = 60.0
    opponent_fights = True


STAGES = {cls.name: cls for cls in [
    Stand, ShikiriRise, StandPerturbed, WalkForward, WalkBackward, Strafe, WalkPerturbed, GotoFacing, GotoGaze,
    BoxPushOver, BoxPullOver, BoxMixed, StaticOpponent, Sumo]}
CURRICULUM = list(STAGES)


def make_stage(name: str, **kw) -> Stage:
    return STAGES[name](**kw)
