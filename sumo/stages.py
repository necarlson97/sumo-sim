"""Curriculum stages. Each stage sets up the scene, the command the policy sees,
the reward, termination, and (for later stages) what the opponent does.

Stages, in curriculum order:

  stand            start upright, stay upright (soles only) for 30 s
  shikiri_rise     start in the shikiri crouch (fists down), rise, hold
  stand_perturbed  start low, stand, survive random shoves on random limbs
  walk_forward     walk forward, chest facing forward
  walk_backward    walk backward, chest facing forward
  strafe           side-step left / right, chest facing forward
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
    scene = SceneSpec(1)
    max_time = 30.0
    fall_penalty = 10.0
    ring_out_loses = False

    def __init__(self, **kw):
        self.kw = kw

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
        """Return (reward, terminated, info)."""
        fell = env.fell(0, self.allowed_floor(env))
        out = self.ring_out_loses and env.events["out_of_ring"][0]
        if fell or out:
            return -self.fall_penalty, True, {"fell": fell, "out": out}
        r, done, info = self.task_reward(env)
        return r + self.posture_terms(env), done, info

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
        return -0.2 * effort - 0.05 * jerk - cfg.head_jitter_weight * head - bound


def balance_reward(env, w=None, height_frac=0.95) -> tuple[float, dict]:
    """Upright, tall, centred over the feet, not drifting. ~[0, 1]."""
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
    r = (0.25 * max(chest_up, 0) + 0.15 * max(pelvis_up, 0) + 0.25 * height
         + 0.2 * np.exp(-(com_off / 0.08) ** 2) + 0.15 * np.exp(-(com_vel / 0.3) ** 2))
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
        return 0.5 + r - leap - airborne, False, info


class StandPerturbed(Stage):
    name = "stand_perturbed"
    max_time = 30.0

    def reset(self, env, rng):
        env.me.set_pose(env.data, LOW_POSE, xy=rng.uniform(-0.5, 0.5, 2),
                        yaw=rng.uniform(-np.pi, np.pi), pitch=0.3, noise=0.05, rng=rng)
        self.cmd_world = {}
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
            ms = w.mass_scale
            if rng.random() < 0.5:   # short shove
                force, dur = rng.uniform(150, 450) * ms, rng.uniform(0.1, 0.25)
            else:                    # sustained lean
                force, dur = rng.uniform(40, 150) * ms, rng.uniform(1.0, 3.0)
            self.push = (body, direction * force, dur)
            self.next_push = rng.uniform(1.0, 3.0)

    def task_reward(self, env):
        r, info = balance_reward(env)
        return 0.5 + r, False, info


class Locomotion(Stage):
    """Track a planar velocity command (heading frame) while chest faces a fixed yaw."""
    name = "walk_forward"
    max_time = 20.0
    speed = (0.2, 0.8)
    direction = (1.0, 0.0)       # in the initial heading frame
    random_sign = False

    def reset(self, env, rng):
        yaw = rng.uniform(-np.pi, np.pi)
        env.me.set_pose(env.data, xy=rng.uniform(-0.3, 0.3, 2), yaw=yaw, noise=0.04, rng=rng)
        v = rng.uniform(*self.speed)
        sgn = rng.choice([-1, 1]) if self.random_sign else 1
        self.v_cmd = np.array(self.direction) * v * sgn
        self.face_yaw = yaw
        self.cmd_world = {"vel": self.v_cmd, "face_yaw": yaw}

    def task_reward(self, env):
        d = env.data
        w = env.me
        # command is in the *desired* facing frame, measured in world
        c, s = np.cos(self.face_yaw), np.sin(self.face_yaw)
        v_world = d.subtree_linvel[w.b["pelvis"]][:2]
        v_cmd_world = np.array([c * self.v_cmd[0] - s * self.v_cmd[1], s * self.v_cmd[0] + c * self.v_cmd[1]])
        track = np.exp(-np.sum((v_world - v_cmd_world) ** 2) / 0.1)
        chest = d.xmat[w.b["chest"]].reshape(3, 3)[:, 0]
        face = np.exp(-_wrap(np.arctan2(chest[1], chest[0]) - self.face_yaw) ** 2 / 0.1)
        bal, info = balance_reward(env, height_frac=0.85)
        info["track"] = float(track)
        return 0.2 + 0.4 * track + 0.2 * face + 0.3 * bal, False, info


class WalkForward(Locomotion):
    name = "walk_forward"


class WalkBackward(Locomotion):
    name = "walk_backward"
    direction = (-1.0, 0.0)
    speed = (0.1, 0.5)


class Strafe(Locomotion):
    name = "strafe"
    direction = (0.0, 1.0)
    speed = (0.1, 0.5)
    random_sign = True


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
    scene = SceneSpec(1, box=True)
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
    scene = SceneSpec(2)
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
        allowed_b = env.opp.arm_geoms if (self.opponent_fights and env.t < 1.5) else None
        me_lost = env.fell(0, self.allowed_floor(env)) or env.events["out_of_ring"][0]
        opp_lost = env.fell(1, allowed_b) or env.events["out_of_ring"][1]
        if me_lost or opp_lost:
            r = (self.win_bonus if opp_lost else 0.0) - (self.win_bonus if me_lost else 0.0)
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
        return r + self.posture_terms(env), False, info


class StaticOpponent(OpponentStage):
    name = "static_opponent"


class Sumo(OpponentStage):
    name = "sumo"
    max_time = 60.0
    opponent_fights = True


STAGES = {cls.name: cls for cls in [
    Stand, ShikiriRise, StandPerturbed, WalkForward, WalkBackward, Strafe, GotoFacing, GotoGaze,
    BoxPushOver, BoxPullOver, BoxMixed, StaticOpponent, Sumo]}
CURRICULUM = list(STAGES)


def make_stage(name: str, **kw) -> Stage:
    return STAGES[name](**kw)
