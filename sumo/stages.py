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
  crouch_walk      all of the above at a commanded hip height (crouched .. a little tall)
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
import json
import os

import mujoco
import numpy as np

from .body import SceneSpec
from .body import pelvis_height
from .env import CMD_DIM, HEIGHT_OBS, PUSH_PRIV
from .posture import apply_to_action, table_posture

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


# everything a locomotion stage can ask for, in the order the live viewer numbers them
GOALS = {"still": "stand still", "forward": "walk forward", "backward": "walk backward",
         "strafe_left": "strafe left", "strafe_right": "strafe right"}


def _yaw_of(w, d) -> float:
    return w.heading(d)[2]


_GUIDE = {}


def _walk_guide():
    """(right foot per clock bin, its mean, the walk speed it came from) for a 1.80 m
    body, from data/walk_guide.json; None if it hasn't been built."""
    if "g" not in _GUIDE:
        path = os.path.join(os.path.dirname(__file__), "..", "data", "walk_guide.json")
        g = None
        if os.path.exists(path):
            with open(path) as f:
                j = json.load(f)
            foot = np.array(j["foot_r"], dtype=float)
            g = (foot, foot.mean(axis=0), float(j["speed"]))
        _GUIDE["g"] = g
    return _GUIDE["g"]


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
        if kw.get("push_scale") is not None:     # the ladder's push difficulty (train.py --push-difficulty)
            self.push_scale = float(kw["push_scale"])

    def set_progress(self, steps: int):
        """Training steps done so far on this ladder rung (hook for curricula)."""

    # --- setup ---------------------------------------------------------
    def reset(self, env, rng):
        env.me.set_pose(env.data, xy=rng.uniform(-0.5, 0.5, 2), yaw=rng.uniform(-np.pi, np.pi),
                        noise=0.04, rng=rng)
        self.cmd_world = {}

    def perturb(self, env, dt):
        pass

    def assist_level(self) -> float:
        """How strongly a training assist is holding the wrestler up this episode
        (0 none .. 1 full), for the replay's icons."""
        return 0.0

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

    def privileged_obs(self, env, i) -> np.ndarray:
        """The critic-only push block (env.PUSH_PRIV; zeros without pushes)."""
        return np.zeros(PUSH_PRIV)

    def height_obs(self, env, i) -> np.ndarray:
        """The hip height command (env.HEIGHT_OBS): asked-for height x standing - 1, valid."""
        return np.zeros(HEIGHT_OBS)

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
    also scaled by the body's mass).

    Pushes are sized by the tipping moment they make about the feet, not by raw
    force: the drawn force is what a push at the hips (the standing pelvis height
    h_ref) would get, and a push higher up, at height h, gets force x h_ref / h:
    the same push strength is about equally hard on the head as on the hips.
    Pushes below the hips keep the drawn force (`moment_floor` 1): a push on a
    foot doesn't tip the body, it sweeps the leg, and sized by moment (1.67x the
    force at a floor of 0.6) foot pushes went from 11% to 35% followed by a fall.
    (scripts/push_falls.py: with raw force, upper-body leans caused ~45% of falls.)"""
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
    moment_sized = True               # False: raw force (as before; push_falls.py --raw-force)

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
            if getattr(self, "push_log", None) is not None:   # scripts/push_falls.py
                _, Rh, _ = w.heading(d)
                vec = direction * force
                loc = vec @ Rh                                  # heading frame: x forward, y left
                self.push_log.append(dict(
                    t=float(env.t), body=env.model.body(body).name[len(w.p):], kind="shove" if shove else "lean",
                    force=float(np.linalg.norm(vec)), dur=float(dur), impulse=float(np.linalg.norm(vec) * dur),
                    fwd=float(loc[0]), left=float(loc[1]), up=float(loc[2]), height=h,
                    moment=float(np.hypot(loc[0], loc[1]) * h)))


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
    the touchdown bonus only pays for a swing that carried the foot `footstep_min`
    along the command (no kicking a leg back to push the body forward).

    Gait clock: the command carries sin/cos of the stride phase of the wrestler's
    own footstep generator (sumo/gait.py, started at the episode's `phase0`), which
    the walk command (actions 32-34) drives. The left foot should swing while
    sin > 0, the right while sin < 0, with double support around the crossings,
    which is the generator's own rhythm. Each step pays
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
    falls back to a moving start with the neutral stance. Both moving starts give
    the hips a velocity kick and are off now (start_mix): training's walking
    starts (`walk_start`) do that job with a real walk."""
    name = "walk_forward"
    max_time = 20.0
    speed = (0.2, 0.8)
    direction = (1.0, 0.0)       # in the initial heading frame
    random_sign = False

    # probabilities: standing, stagger, swing. The kicked moving starts (stagger /
    # swing) are off: walking starts (below) put the policy into moving states with
    # a real walk instead of a frozen pose given a shove
    start_mix = (1.0, 0.0, 0.0)
    # walking starts (jump-start RL, Uchendu et al. 2023, played out inside reset):
    # in this share of training episodes the footstep generator first walks the wrestler
    # at the episode's commanded velocity for `walk_start_time` s, with the policy
    # not yet acting (the posture actions held neutral), so the policy takes over
    # mid-stride, moving, its last action the walk command. The share falls from
    # walk_start[0] to walk_start[1] over walk_start_ramp rung steps. Only
    # set_progress turns it on: training, and the live viewer (as of the policy's
    # step); ladder evals always start from the stage's own starts.
    walk_start = (0.7, 0.15)
    walk_start_ramp = 20e6
    walk_start_time = (0.6, 2.0)
    walk_start_prob = 0.0
    guide_effort = (0.3, 1.0, 0.6)    # hands, legs, head effort while the generator walks alone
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
    face_ok, face_none = np.radians(20.0), np.radians(90.0)   # hip yaw error: full pay .. no pay
    air_min, air_max = 0.15, 0.45    # s of swing: below min earns nothing, above max isn't paid
    air_weight = 15.0                # per s of swing beyond air_min, paid at touchdown
    gait_period = (0.8, 1.0)         # (unused: the clock is the footstep generator's, sumo/gait.py)
    clock_band = 0.3                 # |sin(phase)| below this blends stance <-> swing (double support)
    contact_weight = 0.3
    swing_weight = 0.2
    head_ramp = (2e6, 15e6)          # rung steps: no head cost before the first, full after the second
    footstep_min = 0.05              # m a swing must carry the foot along the command to be paid
    feet_tau = 0.4                   # s, smoothing of the feet-midpoint velocity
    # foot guide (a reference-motion reward on the feet only): in `guide_modes` episodes,
    # pays for each foot being near where data/walk_guide.json puts it at this point of
    # the gait clock (relative to the hips, heading frame; built by
    # scripts/build_walk_guide.py from the forward walk, flipped front-to-back). The
    # stride scales with the commanded speed. Full weight until guide_ramp[0] rung
    # steps, gone by guide_ramp[1], so the policy can settle into its own gait.
    guide_modes: tuple = ()
    guide_weight = 0.6
    guide_sigma = 0.08               # m of foot error at which the pay falls to exp(-1/2)
    guide_ramp = (10e6, 30e6)
    guide_scale = 1.0
    guide_stride = (0.4, 1.2)        # clip of commanded speed / the guide's own speed
    # training wheels (Yu, Turk & Liu 2018): in `assist_modes` episodes, a spring-damper
    # on the pelvis holds it upright and props up its height (no push along the walk,
    # so tracking is still earned by the legs). Full strength until assist_ramp[0]
    # rung steps, gone by assist_ramp[1]. Only set_progress turns it on: training,
    # and the live viewer (scripts/live.py, as of the policy's step); ladder evals
    # always see the unassisted body.
    assist_modes: tuple = ()
    assist_ramp = (3e6, 15e6)
    assist_scale = 0.0
    # Both act only past a deadband, so a normal gait (the forward walk leans its
    # pelvis ~15 deg) feels nothing and only a fall gets caught.
    assist_band = 0.35               # rad of pelvis lean from vertical before the spring engages
    assist_tilt = 3.0                # x M g, N m per rad of lean beyond the band
    assist_tilt_damp = 0.04          # s (more goes unstable: the pelvis alone is light, ~0.55 kg m^2)
    assist_sag = 0.06                # m below the start height before the lift engages
    assist_drop = 0.08               # m beyond that at which the lift reaches M g
    assist_lift_max = 0.9            # x M g (hips can sag, but not to the clay)
    assist_lift_damp = 0.1           # s
    # pull + light gravity (training aids): in `aid_modes` episodes, a horizontal pull
    # at the body's centre of mass toward a point that runs along the command at the
    # commanded speed. It grows as the body lags behind the point, so standing still
    # stops being an option (step, or be pulled over), and it never holds the body
    # back. Gravity can be scaled down too (gravity_min), so a fall takes longer and a
    # footstep has time to land; that is off now. Both at full strength until aid_ramp[0] rung steps, gone by aid_ramp[1];
    # like the assist, only set_progress (training) turns them on.
    aid_modes: tuple = ()
    aid_ramp = (2e6, 20e6)
    aid_scale = 0.0
    pull_max = 0.07                  # x M g (0.1+ pulls the walk_forward policy over in ~2 s)
    pull_lag = 0.4                   # m behind the point at which the pull reaches pull_max
    pull_leash = 0.5                 # m: the point never runs further ahead of the hips than this
    # x g at full aid. 1.0 = off: the footstep generator (sumo/gait.py) is tuned at full
    # gravity, and a lighter world would teach walk commands that only work there
    gravity_min = 1.0
    mode = "forward"                 # this stage's own mode
    # other modes mixed in per episode ({mode: probability}; empty = only `mode`), each
    # taking that mode's stage's direction and speeds; "still" is the zero command
    mode_mix: dict = {}
    # a goal to show instead of the training mix (the live viewer's number keys):
    # a mode, or "strafe_left" / "strafe_right"
    force_goal: str | None = None

    def goals(self) -> list[tuple[str, str]]:
        """(goal, label) for each thing this stage asks for, in a fixed order."""
        modes = set(self.mode_mix) or {type(self).mode}
        if "strafe" in modes:
            modes |= {"strafe_left", "strafe_right"}
        return [(g, lbl) for g, lbl in GOALS.items() if g in modes]

    def _choose_mode(self, rng) -> int | None:
        """Pick this episode's mode (forced or from mode_mix); returns the strafe side if forced."""
        side = None
        if self.force_goal:
            mode, _, s = self.force_goal.partition("_")
            side = {"left": 1, "right": -1}.get(s)
        else:
            names = list(self.mode_mix)
            p = np.array([self.mode_mix[n] for n in names], dtype=float)
            mode = names[rng.choice(len(names), p=p / p.sum())]
        self.mode = mode
        cls = {"forward": WalkForward, "backward": WalkBackward, "strafe": Strafe}.get(mode, type(self))
        self.direction, self.speed, self.random_sign = cls.direction, cls.speed, cls.random_sign
        self.still = mode == "still"
        return side

    def reset(self, env, rng):
        side = self._choose_mode(rng) if (self.mode_mix or self.force_goal) else None
        yaw = rng.uniform(-np.pi, np.pi)
        v = rng.uniform(*self.speed) * self.speed_scale()
        sgn = side if side else (rng.choice([-1, 1]) if self.random_sign else 1)
        self.v_cmd = np.zeros(2) if self.still else np.array(self.direction) * v * sgn
        c, s = np.cos(yaw), np.sin(yaw)
        v_world = np.array([c * self.v_cmd[0] - s * self.v_cmd[1], s * self.v_cmd[0] + c * self.v_cmd[1]])
        walking = not self.still and rng.random() < self.walk_start_prob   # (from a plain standing pose)
        kind = "stand" if self.still or walking else             rng.choice(["stand", "stagger", "swing"], p=np.array(self.start_mix) / sum(self.start_mix))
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
        self.assist_z0 = float(env.data.qpos[env.me.root_q + 2])
        self.pull_at = env.data.qpos[env.me.root_q:env.me.root_q + 2].copy()
        self.v_world = v_world
        if not hasattr(self, "_g0"):
            self._g0 = env.model.opt.gravity.copy()
        env.model.opt.gravity[:] = self._g0 * (1.0 - (1.0 - self.gravity_min) * self.aid_level())
        kick = np.zeros(2)
        if kind != "stand":
            rd = env.me.root_d
            kick = v_world * rng.uniform(*(self.swing_start_frac if kind == "swing" else self.moving_start_frac))
            env.data.qvel[rd:rd + 2] = kick
        self.face_yaw = yaw
        self.cmd_world = {"vel": self.v_cmd, "face_yaw": yaw}
        # the clock is the footstep generator's (its period is the tuned one)
        g = env.me.gait
        self.period = g.p.period
        # clock: left swings over phase (0, swing), right half a stride later
        if swing_foot is not None:       # mid-swing for the raised foot
            self.phase0 = 0.5 * g.p.swing + (0.0 if swing_foot == 0 else 0.5)
        elif pose is not None:           # stagger: the rear foot swings first
            self.phase0 = 0.5 if lead > 0 else 0.0
        else:
            self.phase0 = rng.uniform(0.0, 1.0)
        g.phase = self.phase0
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
        if walking:
            self.walking_start(env, rng)

    def speed_scale(self) -> float:
        """Multiplies the episode's commanded speed (crouch_walk: slower when deep)."""
        return 1.0

    # walking-start hooks (crouch_walk lowers the hips before the walk starts)
    def lead_in_pre(self) -> float:
        """s of lead-in before the walk command starts."""
        return 0.0

    def lead_in_pose(self, env, a: np.ndarray, t: float):
        """Write the lead-in's posture into action `a` at lead-in time t (in place)."""

    def lead_in_walks(self) -> bool:
        """Does the lead-in walk (or only settle into its posture)?"""
        return True

    def lead_in_floor(self) -> float:
        """The lead-in failed if the hips ended below this x their starting height."""
        return 0.75

    def lead_in_done(self, env=None):
        """Bookkeeping after a lead-in that went well."""

    def walk_command(self, env) -> np.ndarray:
        """The walk command (actions 32-34) that asks the footstep generator for this
        episode's commanded velocity, in [-1, 1]."""
        p, k = env.me.gait.p, env.me.k
        vx, vy = self.v_cmd
        return np.clip([vx / ((p.v_fwd if vx >= 0 else p.v_back) * k), vy / (p.v_lat * k), 0.0], -1.0, 1.0)

    def walking_start(self, env, rng):
        """Play the episode's start out as a walk: the generator alone (the walk
        command for the commanded velocity, every other action neutral) for
        walk_start_time s, then hand over. If the wrestler went down on the way,
        start standing instead."""
        from .wrestler import A_EFFORT, A_GAIT, N_ACTIONS
        w, d = env.me, env.data
        a = np.zeros(N_ACTIONS)
        hands, legs, head = self.guide_effort
        a[A_EFFORT] = 2.0 * np.array([hands, hands, legs, legs, head]) - 1.0
        a[A_GAIT] = self.walk_command(env)
        z0 = float(d.xpos[w.b["pelvis"]][2])
        snap = (d.qpos.copy(), d.qvel.copy(), w.gait.phase)
        walk = a[A_GAIT].copy() if self.lead_in_walks() else np.zeros(3)
        pre = self.lead_in_pre()
        n = int((pre + (rng.uniform(*self.walk_start_time) if self.lead_in_walks() else 0.3)) / env.dt)
        for j in range(n):
            t = j * env.dt
            a[A_GAIT] = walk if t >= pre else 0.0
            self.lead_in_pose(env, a, t)
            env.lead_in_step(a)
        fell = env.fell(0) or d.xpos[w.b["pelvis"]][2] < self.lead_in_floor() * z0
        env.events = env._empty_events()
        if fell:                         # back to the planned (standing) start
            env.discard_lead_in()
            d.qpos[:], d.qvel[:] = snap[0], snap[1]
            mujoco.mj_forward(env.model, d)
            w.reset_control()
            w.set_pose(d, None, xy=d.qpos[w.root_q:w.root_q + 2].copy(), yaw=self.face_yaw)
            w.gait.phase = snap[2]
            return
        # the stage's per-episode bookkeeping, from where the walk got to
        feet = self._feet_xy(env)
        self.lift_at = feet.copy()
        self.air = np.zeros(2)
        self.feet_mid = feet.mean(axis=0)
        self.feet_prev = feet.copy()
        self.feet_vel = np.zeros(2)
        self.pull_at = d.qpos[w.root_q:w.root_q + 2].copy()
        self.assist_z0 = z0
        self.start_kind = "walking" if self.lead_in_walks() else "crouched"
        self.target["at"] = d.qpos[w.root_q:w.root_q + 2].copy()
        self.target["kick"] = (d.subtree_linvel[w.b["pelvis"]][:2]).copy()
        self.lead_in_done(env)

    def set_progress(self, steps: int):
        a, b = self.head_ramp
        self.head_scale = float(np.clip((steps - a) / (b - a), 0.0, 1.0))
        a, b = self.assist_ramp
        self.assist_scale = float(np.clip((b - steps) / (b - a), 0.0, 1.0))
        a, b = self.guide_ramp
        self.guide_scale = float(np.clip((b - steps) / (b - a), 0.0, 1.0))
        a, b = self.aid_ramp
        self.aid_scale = float(np.clip((b - steps) / (b - a), 0.0, 1.0))
        hi, lo = self.walk_start
        self.walk_start_prob = float(hi + (lo - hi) * np.clip(steps / self.walk_start_ramp, 0.0, 1.0))

    def aid_level(self) -> float:
        return self.aid_scale if self.mode in self.aid_modes and not self.still else 0.0

    def guide_feet(self, env, speed: float) -> np.ndarray | None:
        """Where the guide wants (left, right) foot now: heading frame, relative to the hips."""
        g = _walk_guide()
        if g is None:
            return None
        foot_r, mean, g_speed = g
        nb = len(foot_r)

        def at(ph):                  # linear interpolation round the clock
            x = (ph % 1.0) * nb
            i = int(x) % nb
            f = x - int(x)
            return (1 - f) * foot_r[i] + f * foot_r[(i + 1) % nb]

        stride = float(np.clip(speed / g_speed, *self.guide_stride))
        ph = self._phase(env)
        right, left = at(ph), at(ph + 0.5) * (1.0, -1.0, 1.0)   # left: half a stride later, mirrored
        feet = np.array([left, right])
        feet[:, 0] = mean[0] + stride * (feet[:, 0] - mean[0])
        return feet * env.me.k

    def guide_reward(self, env, speed: float) -> float:
        want = self.guide_feet(env, speed)
        if want is None:
            return 0.0
        w, d = env.me, env.data
        o, Rh, _ = w.heading(d)
        have = np.array([(d.site_xpos[w.site[f]] - o) @ Rh for f in ("foot_l", "foot_r")])
        err2 = np.sum((have - want) ** 2, axis=1)
        return float(np.mean(np.exp(-err2 / (2 * self.guide_sigma ** 2))))

    def assist_level(self) -> float:
        return self.assist_scale if self.mode in self.assist_modes else 0.0

    def perturb(self, env, dt):
        self.pull(env, dt)
        self.assist(env)

    def pull(self, env, dt):
        k = self.aid_level()
        if k <= 0.0:
            return
        m, d, w = env.model, env.data, env.me
        pelvis = w.b["pelvis"]
        self.pull_at = self.pull_at + self.v_world * dt
        lead = float((self.pull_at - d.xpos[pelvis][:2]) @ self.u_cmd)
        if lead > self.pull_leash:
            self.pull_at = self.pull_at - (lead - self.pull_leash) * self.u_cmd
            lead = self.pull_leash
        f = k * self.pull_max * w.body.mass * 9.81 * float(np.clip(lead / self.pull_lag, 0.0, 1.0))
        if f > 0.0:
            mujoco.mj_applyFT(m, d, np.array([*(f * self.u_cmd), 0.0]), np.zeros(3), d.subtree_com[pelvis],
                              pelvis, d.qfrc_applied)

    def assist(self, env):
        k = self.assist_level()
        if k <= 0.0:
            return
        m, d, w = env.model, env.data, env.me
        pelvis = w.b["pelvis"]
        mg = w.body.mass * 9.81
        vel = np.zeros(6)                       # world frame: angular, linear
        mujoco.mj_objectVelocity(m, d, mujoco.mjtObj.mjOBJ_BODY, pelvis, vel, 0)
        up = d.xmat[pelvis].reshape(3, 3)[:, 2]
        axis = np.cross(up, (0.0, 0.0, 1.0))    # horizontal, |axis| = sin(lean); torque along it rights the pelvis
        s = float(np.linalg.norm(axis))
        lean = float(np.arctan2(s, up[2]))
        torque = np.zeros(3)
        if lean > self.assist_band and s > 1e-9:
            n = axis / s
            kp = k * self.assist_tilt * mg
            falling = -float(np.dot(vel[:3], n))    # rad/s the lean is growing
            torque = kp * ((lean - self.assist_band) + self.assist_tilt_damp * max(falling, 0.0)) * n
        drop = self.assist_z0 - self.assist_sag - d.xpos[pelvis][2]
        lift = 0.0
        if drop > 0.0:
            lift = k * mg / self.assist_drop * (drop - self.assist_lift_damp * vel[5])
            lift = float(np.clip(lift, 0.0, k * self.assist_lift_max * mg))
        if lift > 0.0 or torque.any():
            mujoco.mj_applyFT(m, d, np.array([0.0, 0.0, lift]), torque, d.xipos[pelvis], pelvis,
                              d.qfrc_applied)

    def _phase(self, env) -> float:
        return env.me.gait.phase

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

    def footstep_reward(self, env) -> float:
        """Touchdown bonus: on landing, air_weight * (swing time - air_min), the
        swing capped at air_max, never negative (a short tap or contact flicker
        isn't punished, so lifting a foot to try a footstep costs nothing). Only
        swings with the other foot down count (no hops), and only a swing that
        moved the foot `footstep_min` along the command."""
        fc = env.me.foot_contact > 0
        feet = self._feet_xy(env)
        r = 0.0
        for i in range(2):
            if fc[i]:
                if self.air[i] > 0.0 and (feet[i] - self.lift_at[i]) @ self.u_cmd >= self.footstep_min:
                    r += self.air_weight * max(0.0, min(self.air[i], self.air_max) - self.air_min)
                self.air[i] = 0.0
                self.lift_at[i] = feet[i]   # stays at the last stance spot once the foot lifts
            elif fc[1 - i]:
                self.air[i] += env.dt
            else:
                self.air[i] = 0.0     # both feet up: a hop, not a footstep
        return r

    def balance(self, env) -> tuple[float, dict]:
        return balance_reward(env, height_frac=0.85, moving=True)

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
        # hips must keep the commanded facing while moving: full pay within face_ok of it,
        # none from face_none on -- so walking backward by turning round and walking
        # forward (or strafing by turning sideways) earns no tracking, footsteps or gait.
        # Only the positive part of track is scaled; going the wrong way still costs.
        hip_err = abs(_wrap(_yaw_of(w, d) - self.face_yaw))
        hips = float(np.clip((self.face_none - hip_err) / (self.face_none - self.face_ok), 0.0, 1.0))
        track = hips * max(track, 0.0) + min(track, 0.0)
        chest = d.xmat[w.b["chest"]].reshape(3, 3)[:, 0]
        face = np.exp(-_wrap(np.arctan2(chest[1], chest[0]) - self.face_yaw) ** 2 / 0.1)
        bal, info = self.balance(env)
        # posture only pays in full while tracking, so standing tall and still isn't a living
        posture = (0.1 * face + 0.2 * bal) * (0.3 + 0.7 * max(track, 0.0))
        footsteps = hips * self.footstep_reward(env)
        contact, swing = self.gait_terms(env, speed)
        contact, swing = hips * contact, hips * swing
        if self.still:
            footsteps, contact, swing = 0.0, 0.0, 0.0
        gait = self.contact_weight * contact + self.swing_weight * swing
        info["face_hips"] = hips
        guide = 0.0
        if self.mode in self.guide_modes and not self.still:
            g = self.guide_reward(env, speed)
            info["guide"] = g
            guide = self.guide_weight * self.guide_scale * g
            self.terms["guide"] = guide
        info["track"], info["track_body"], info["track_feet"] = track, track_body, track_feet
        info["gait_contact"] = contact
        self.terms["track"] = self.track_weight * track      # own colours in the replay's reward chart
        self.terms["footsteps"] = footsteps
        self.terms["gait"] = gait
        return self.alive_bonus + self.track_weight * track + posture + footsteps + gait + guide, False, info


class WalkForward(Locomotion):
    """Walk forward. No pull: walking starts (Locomotion.walk_start) and the walk
    command's imitation warm start (scripts/warm_start_walk.py) show it how.

    A few still and backward episodes are mixed in. Trained on forward alone, the
    policy learned to ask the footstep generator for a forward walk whatever the
    command said (the warm start's command-to-walk mapping wore off), and
    walk_backward had to unlearn it. The ladder judges the forward walk alone."""
    name = "walk_forward"
    mode_mix = {"forward": 0.75, "still": 0.15, "backward": 0.1}


class WalkBackward(Locomotion):
    """Walk backward -- mixed, per episode, with walking forward (at
    walk_forward's speeds) and standing still on a zero command, so the
    shared stepping skill isn't bent toward one direction and the forward
    walk isn't forgotten. The ladder judges the backward walk alone.

    Up to 0.55 m/s: a wrestler gives ground quickly, and the footstep generator's own
    backward walk (GaitParams *_back) reaches ~0.6 m/s on a median body. No pull,
    as for walk_forward: a pull backward paid for leaning back on a forward walk
    instead of using the backward one."""
    name = "walk_backward"
    direction = (-1.0, 0.0)
    speed = (0.15, 0.55)
    mode = "backward"
    mode_mix = {"backward": 0.5, "forward": 0.35, "still": 0.15}
    contact_weight = 0.45            # gait clock terms up from 0.3 / 0.2: they pay for stepping
    swing_weight = 0.4               # in rhythm and swinging the foot the commanded way


class Strafe(Locomotion):
    """Side-step left or right -- mixed, per episode, with walking forward,
    walking backward and standing still (each at its own stage's speeds), as
    walk_backward does, so neither earlier walk is forgotten. Strafe episodes
    get a training pull (as walk_backward once did). The ladder judges
    strafing alone."""
    name = "strafe"
    direction = (0.0, 1.0)
    speed = (0.1, 0.5)
    random_sign = True
    mode = "strafe"
    mode_mix = {"strafe": 0.5, "forward": 0.2, "backward": 0.2, "still": 0.1}
    aid_modes = ("strafe",)
    contact_weight = 0.45
    swing_weight = 0.4


class WalkPerturbed(Pushes, Locomotion):
    """Walk forward, backward or sideways (picked per episode, with that
    stage's speed range) while being shoved, like stand_perturbed but at
    `push_scale` of its strength."""
    name = "walk_perturbed"
    push_scale = 0.6
    mode_mix = {"forward": 1.0, "backward": 1.0, "strafe": 1.0}

    def reset(self, env, rng):
        super().reset(env, rng)
        self.reset_pushes(rng)


class CrouchWalk(Pushes, Locomotion):
    """Everything walk_perturbed asks (walk forward, backward, sideways, stand still,
    with shoves in `push_share` of episodes) at a commanded hip height: the pelvis
    at h x its neutral standing height, from deep (`depth_min`) to a little taller
    than standing (`h_max`). The command is the last two observation inputs
    (env.HEIGHT_OBS); earlier stages leave them 0, 0, which means "your own height".

    The asked-for height moves at `height_rate` /s toward a goal, so a reset (always
    from the neutral stance) asks the policy to get down first, and in
    `change_prob` of episodes the goal changes now and then (mid-step too). Reward
    on top of the walk's: `height_weight` x exp(-(error / height_sigma)^2) on the
    pelvis height. The walk's balance term pays for the head being centred over the
    feet side to side and the chest not rolled sideways: dropping the hips, and
    leaning forward or back, cost nothing (balance_reward's "upright and tall"
    would punish exactly the crouch). Deeper is slower: the commanded speed
    x (1 - depth_speed x (1 - h)), at least `speed_floor` of it.

    Training widens the depth as the rung goes: the lowest goal falls from
    depth_start to depth_min over `depth_ramp` rung steps; ladder evals (no
    set_progress) use the whole range and judge the whole mix of modes
    (`judge_mix`), shoves included. Walking starts (Locomotion.walk_start) first
    lower the hips with the shared crouch postures (sumo/posture.py table_posture,
    what the scripted crouched walk was tuned with), then walk."""
    name = "crouch_walk"
    push_scale = 0.6
    push_share = 0.5
    mode_mix = {"forward": 0.3, "backward": 0.25, "strafe": 0.3, "still": 0.15}
    judge_mix = True
    contact_weight = 0.45
    swing_weight = 0.4
    h_max = 1.03
    depth_min = 0.65
    depth_start = 0.9
    depth_ramp = (1e6, 15e6)
    stand_share = 0.15               # goals of exactly the standing height
    height_rate = 0.3                # /s the asked-for height moves toward the goal
    change_prob = 0.5
    change_every = (3.0, 8.0)        # s between goal changes, when they change
    height_weight = 0.4
    height_sigma = 0.06              # x standing height
    depth_speed = 1.5
    speed_floor = 0.4
    lead_rate = 0.4                  # /s the lead-in lowers the hips
    # the scripted gait's crouched walk falls within a second or two below ~0.8 (its
    # tune: data/gait_params.json "low"), so deeper lead-ins only crouch and hand over
    # standing: the policy starts that walk itself
    lead_walk_min = 0.82
    training = False
    depth_lo = depth_min

    def set_progress(self, steps: int):
        super().set_progress(steps)
        self.training = True
        a, b = self.depth_ramp
        f = float(np.clip((steps - a) / (b - a), 0.0, 1.0))
        self.depth_lo = self.depth_start + (self.depth_min - self.depth_start) * f

    def _goal(self, rng) -> float:
        if rng.random() < self.stand_share:
            return 1.0
        return float(rng.uniform(self.depth_lo if self.training else self.depth_min, self.h_max))

    def speed_scale(self) -> float:
        return float(max(self.speed_floor, 1.0 - self.depth_speed * max(0.0, 1.0 - self.h_goal)))

    def reset(self, env, rng):
        self.h_goal = self._goal(rng)
        self.h_now = 1.0
        self.next_change = rng.uniform(*self.change_every) if rng.random() < self.change_prob else np.inf
        self.pushing = False
        self.reset_pushes(rng)
        Locomotion.reset(self, env, rng)
        self.pushing = rng.random() < self.push_share
        self.reset_pushes(rng)

    def perturb(self, env, dt):
        if self.pushing:
            Pushes.perturb(self, env, dt)
        Locomotion.perturb(self, env, dt)

    # lead-in: lower the hips, then walk
    def lead_in_pre(self) -> float:
        return 0.0 if self.h_goal == 1.0 else abs(1.0 - self.h_goal) / self.lead_rate + 0.4

    def lead_in_pose(self, env, a, t):
        if self.h_goal == 1.0:
            return
        f = 1.0 + (self.h_goal - 1.0) * min(1.0, t * self.lead_rate / abs(1.0 - self.h_goal))
        apply_to_action(env.me, table_posture(env.me, f), a)

    def lead_in_walks(self) -> bool:
        return self.h_goal >= self.lead_walk_min

    def lead_in_floor(self) -> float:
        return min(1.0, self.h_goal) - 0.25

    def lead_in_done(self, env=None):
        # ask for where the hips got to (the posture sags a few cm below its goal);
        # the asked-for height then moves on to the goal at height_rate
        w = env.me
        self.h_now = float(env.data.xpos[w.b["pelvis"]][2]) / pelvis_height(w.k, w.mods)

    def height_obs(self, env, i):
        return np.array([self.h_now - 1.0, 1.0]) if i == 0 else np.zeros(HEIGHT_OBS)

    def _change_goal(self, env):
        old = self.speed_scale()
        self.h_goal = self._goal(self.rng)
        k = self.speed_scale() / old
        self.v_cmd = self.v_cmd * k
        self.v_world = self.v_world * k
        self.cmd_world["vel"] = self.v_cmd
        self.target["vel"] = self.v_world
        self.next_change = env.t + self.rng.uniform(*self.change_every)

    def balance(self, env):
        """~[0, 1]: head over the feet side to side, chest not rolled sideways."""
        w, d = env.me, env.data
        o, Rh, _ = w.heading(d)
        mid = 0.5 * (d.site_xpos[w.site["foot_l"]] + d.site_xpos[w.site["foot_r"]])
        lat = float(((d.site_xpos[w.site["head"]] - mid) @ Rh)[1])
        roll = float((d.xmat[w.b["chest"]].reshape(3, 3)[:, 2] @ Rh)[1])
        r = 0.6 * np.exp(-(lat / 0.12) ** 2) + 0.4 * np.exp(-(roll / 0.25) ** 2)
        return float(r), {"head_lat": abs(lat)}

    def task_reward(self, env):
        if env.t >= self.next_change:
            self._change_goal(env)
        step = self.height_rate * env.dt
        self.h_now += float(np.clip(self.h_goal - self.h_now, -step, step))
        r, done, info = super().task_reward(env)
        w, d = env.me, env.data
        z = float(d.xpos[w.b["pelvis"]][2]) / pelvis_height(w.k, w.mods)
        err = z - self.h_now
        hold = float(np.exp(-(err / self.height_sigma) ** 2))
        self.terms["height"] = self.height_weight * hold
        info["height"], info["height_cmd"], info["height_err"], info["height_hold"] = z, self.h_now, abs(err), hold
        return r + self.height_weight * hold, done, info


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
        foul = [env.fouled(0), env.fouled(1)]      # punch kinjite (sumo/strikes.py) loses too
        me_lost = env.fell(0, self.allowed_floor(env)) or env.events["out_of_ring"][0] or foul[0]
        opp_lost = env.fell(1, allowed_b) or env.events["out_of_ring"][1] or foul[1]
        if me_lost or opp_lost:
            r = (self.win_bonus if opp_lost else 0.0) - (self.win_bonus if me_lost else 0.0)
            self.terms = {"outcome": r}
            return r, True, {"win": opp_lost and not me_lost, "loss": me_lost and not opp_lost, "kinjite": foul}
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


class Economy(Sumo):
    """Sumo, plus a slight reward for keeping body stamina: no wasted effort
    (a fist clenched on nothing, needless tension). Run after the sumo
    generations against their champions; the ladder tunes `econ_weight` between
    chunks, raising it while the bouts stay even with the champion and backing
    it off when they don't (a Lagrangian-style constraint on win rate).

    Per step: econ_weight * (effort-driven body stamina change / full drain rate),
    so -econ_weight at all-out effort, slightly positive while resting.
    Impacts taken don't count: that's the opponent's doing, not wasted effort."""
    name = "economy"

    def __init__(self, econ_weight: float = 0.002, **kw):
        super().__init__(**kw)
        self.econ_weight = econ_weight

    def evaluate(self, env):
        r, done, info = super().evaluate(env)
        mus = env.me.muscles
        e = self.econ_weight * mus.d_body / mus.cfg.body_drain
        self.terms["stamina"] = e
        return r + e, done, info


STAGES = {cls.name: cls for cls in [
    Stand, ShikiriRise, StandPerturbed, WalkForward, WalkBackward, Strafe, WalkPerturbed, CrouchWalk, GotoFacing,
    GotoGaze,
    BoxPushOver, BoxPullOver, BoxMixed, StaticOpponent, Sumo, Economy]}
CURRICULUM = list(STAGES)


def make_stage(name: str, **kw) -> Stage:
    return STAGES[name](**kw)
