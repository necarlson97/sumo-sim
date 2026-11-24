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
  harder_perturbed crouch_walk with stronger shoves, in most episodes
  goto_facing      walk to a point, keep chest pointed in a given direction
  goto_opponent    get to wrestler B (standing or walking about): reach them, push them,
                   step into them; B down or out is a win; opponent inputs alone
  drills_simple    strategy drills on a standing B: win by the asked-for slot's play
                   (push, pull, or "own": z = 0), sumo/strategies.py
  drills_advanced  the same with belt, strike, dodge, lift, and the low stance
  sumo             full self-play bout

  (no longer on the ladder, kept for older runs: goto_gaze (walk to a point
  looking at a 3-D spot) and static_opponent (beat a frozen standing B, now the
  drills' "own" episodes). Retired 2026-11-19, with their inputs: box_* and
  mannequin_* (the drills' tasks on a box, then on a held-up statue of B))

Rewards are roughly within [-1, 1] per step plus terminal bonuses.
"""
from __future__ import annotations

import collections
import glob
import json
import os

import mujoco
import numpy as np

from .body import SceneSpec
from .body import pelvis_height
from .env import BEAT_OBS, CMD_DIM, HEIGHT_OBS, PUSH_PRIV, STRAT_K
from .mathutil import clamp
from .shaping import Potential, close_all
from .wrestler import A_HEIGHT, HEIGHT_MAX, HEIGHT_MIN, height_action

# command vector layout (see env.observe): all positional fields in heading frame
C_VEL = slice(0, 2)       # desired planar velocity (forward, left)
C_GOAL = slice(2, 5)      # goal x, y, valid
C_FACE = slice(5, 8)      # cos, sin of desired yaw relative to current, valid
C_GAZE = slice(8, 12)     # gaze point x, y, z, valid
C_CLOCK = slice(12, 14)   # gait clock: sin, cos of the stride phase (0, 0 = no clock)
# (until 2026-11-19: a box-mode one-hot at 12-14 and a "fight" flag at 15, before the clock)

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


def shikiri_for(w) -> tuple[dict, float]:
    """(joint angles, pelvis pitch) of wrestler w's shikiri: its body's balanced one
    from data/shikiri_postures.json (sumo/shikiri.py, scripts/shikiri_lab.py: soles
    flat, fists just off the clay), else the old fixed SHIKIRI_POSE (on its toes and
    fists, it rolls back onto the mawashi within ~1 s). SUMO_SHIKIRI_TABLE=none for
    the old one."""
    from .shikiri import shikiri_pose
    got = shikiri_pose(w)
    return got if got is not None else (SHIKIRI_POSE, SHIKIRI_PITCH)


def blend_pose(w, pose: dict, alpha: float) -> dict:
    """Joint angles alpha of the way from the neutral stance to `pose`."""
    nominal = dict(zip(w.joint_names, w.q_nom))
    return {n: (1 - alpha) * nominal[n] + alpha * v for n, v in pose.items()}


# everything a locomotion stage can ask for, in the order the live viewer numbers them
GOALS = {"still": "stand still", "forward": "walk forward", "backward": "walk backward",
         "strafe_left": "strafe left", "strafe_right": "strafe right"}
# plain names for episode types that aren't a goal of their own (docs/glossary.md "Episode type")
TYPE_LABELS = {**GOALS, "strafe": "strafe", "shikiri": "shikiri rise"}


def type_label(t: str) -> str:
    return TYPE_LABELS.get(t, t.replace("_", " "))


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
    scene = SceneSpec(1)            # flat floor; the bout stages use the dohyo
    max_time = 30.0
    fall_penalty = 10.0
    ring_out_loses = False

    head_scale = 1.0          # multiplies the head-steadiness cost (curricula ramp it in)
    # the head cost as a background goal (0: per step, every jolt paid as it happens).
    # Over 0: a running average of the per-step cost over about `head_window` s, and only
    # its excess over `head_allow` is paid, so the odd jolt (hands landing, a shove)
    # averages away and only sustained bobbing or jitter costs
    head_window = 0.0         # s
    head_allow = 0.0          # of the per-step cost, (head acc / head_jitter_scale)^2 capped at 4
    _head_avg = 0.0

    def __init__(self, **kw):
        self.kw = kw
        for k, v in (kw.get("stage_set") or {}).items():   # train.py --stage-set (experiments)
            if not hasattr(self, k):
                raise AttributeError(f"{self.name}: no stage attribute {k!r} to set")
            setattr(self, k, v)
        if kw.get("push_scale") is not None:     # the ladder's push difficulty (train.py --push-difficulty)
            self.push_scale = float(kw["push_scale"])

    def set_progress(self, steps: int):
        """Training steps done so far on this ladder rung (hook for curricula)."""

    # difficulty dials this stage takes (sumo/difficulty.py), {dial: attribute}; each
    # attribute's class default is the dial's top, what ladder evals judge at
    DIALS = {"push": "push_scale", "hand_hold": "hand_hold"}
    # The hand-hold (docs/glossary.md): help that makes the rung's task easier early
    # and fades with difficulty, each stage its own kind (hand_hold_prior, and any
    # stage that reads hand_hold_level). 1 = full help, 0 or below = none; the ladder
    # runs the dial 1 -> -1, so it is gone by difficulty 0.5 and the gate (judged at
    # the top) never sees it. Within an episode it can also be only an opening help,
    # like the walking starts: full for `hh_time` s of the episode, then fading out
    # over `hh_fade` s (the default: the whole episode).
    hand_hold = 0.0
    hh_time = float("inf")
    hh_fade = 0.0
    steering = 0.0     # how much of the last action shape_action took over (0..1)
    # Action help and its imitation (docs/hand_holds.md). Help that sets the policy's
    # actions (hand_hold_prior) goes through apply_help, and the stage says here, per
    # episode type ("*": any type), what kind it is:
    #   "imitate"          helped steps leave an imitation target (`imitation`), which
    #                      train.py --imitate (the rung's `imitate`) pulls the policy toward
    #   "blend"            the policy's action mixed hand_hold_level of the way toward the
    #                      help's, the share fading with the hand-hold dial: the policy's own
    #                      sample still moves the outcome by the rest (1 - k)
    #   "unimitated: WHY"  overridden with no imitation, on purpose, and why
    # PPO credits the policy's own sampled action (env.raw_action), not the one carried
    # out, so a help that overrides all the way teaches the overridden dims nothing
    # however often it wins (helped pull 35 of 48 wins, unhelped 4, 2026-11-21).
    # help_problems() refuses to train a rung against this, and scripts/help_check.py
    # finds overrides the declaration doesn't cover.
    action_help: dict = {}
    _imitate = None    # a helped step's imitation target (`imitation`), left by apply_help
    _help_k = 0.0      # the share apply_help took over this step (0: no action help); SumoEnv.step resets both
    _help_dims = None  # the dims apply_help set this step

    def help_kind(self, ep_type: str | None = None) -> str | None:
        """This episode type's declared action help (`action_help`), None if undeclared."""
        t = self.ep_type if ep_type is None else ep_type
        return self.action_help.get(t, self.action_help.get("*"))

    def apply_help(self, env, a: np.ndarray, prior: np.ndarray, k: float, full: bool = False) -> np.ndarray:
        """The action carried out: the policy's `a` blended `k` of the way toward the help's
        `prior` (NaN: the policy's own), or replaced by it outright (`full`, k = 1). Every
        action help goes through here: it sets `steering` and `_help_k`, and, where this
        episode type's help is declared "imitate", leaves the step's imitation target in
        `_imitate`."""
        if full:
            k = 1.0
        self.steering = k
        self._help_k = k
        self._help_dims = ~np.isnan(prior)    # (scripts/help_check.py: changes outside these bypassed this)
        if full:
            out = np.where(np.isnan(prior), a, np.nan_to_num(prior))
        else:
            out = np.where(np.isnan(prior), a, (1.0 - k) * a + k * np.nan_to_num(prior))
        if self.help_kind() == "imitate":
            imi = self.imitation(env, prior, out)
            imi["action"] = np.asarray(imi["action"]).astype(np.float32)
            self._imitate = imi
        return out

    # DAgger labels (Ross et al. 2011; docs/hand_holds.md): in these episode types (each declared
    # "imitate"), unhelped steps too leave the help's action as an imitation target, without
    # carrying it out (`label_help`), so the imitation also covers the states the policy reaches
    # on its own, not only those the help steered it into; `label_weight`: their share of a
    # helped step's pull in the imitation loss (symmetric_ppo, a row's "weight")
    label_types: tuple = ()
    label_grip_only: tuple = ()     # of label_types: label only the grip (Drills' strike)
    label_weight = 0.5

    def label_help(self, env, a: np.ndarray, prior: np.ndarray | None):
        """An unhelped step of a `label_types` episode: the help's action `prior` (NaN where it
        leaves the policy alone, None: nothing to say here) left as a weighted imitation
        target; the policy's action `a` is carried out unchanged."""
        if prior is None or self.ep_type not in self.label_types or self.help_kind() != "imitate":
            return
        imi = self.imitation(env, prior, a)
        imi["action"] = np.asarray(imi["action"]).astype(np.float32)
        imi["weight"] = float(self.label_weight)
        self._imitate = imi

    def imitation(self, env, prior: np.ndarray, out: np.ndarray) -> dict:
        """One helped step's imitation target (for an "imitate" help, see `action_help`):
        "action" (what the help asked for on its dims, clipped), "mask" (the dims it set),
        and "inputs" ({obs block: (slice within it, values)}: what an unhelped episode's
        observation shows where the help put cues, e.g. a velocity hint; SumoEnv's
        imitate_info turns them into observation indices). Stages whose help also steers
        through inputs or asked-for heights extend this (Drills)."""
        mask = ~np.isnan(prior)
        target = np.where(mask, np.nan_to_num(prior), np.asarray(out, dtype=np.float64))
        return {"action": np.clip(target.astype(np.float64), -1.0, 1.0), "mask": mask, "inputs": {}}

    def hand_hold_level(self, t: float = 0.0) -> float:
        """The hand-hold's strength (0..1) at t s into the episode."""
        k = float(clamp(self.hand_hold, 0.0, 1.0))
        if k <= 0.0 or t <= self.hh_time:
            return k
        if self.hh_fade <= 0.0:
            return 0.0
        return k * float(clamp(1.0 - (t - self.hh_time) / self.hh_fade, 0.0, 1.0))

    def hand_hold_prior(self, env, a: np.ndarray) -> np.ndarray | None:
        """The action a scripted helper would take now, NaN in the slots it leaves to
        the policy (None: no help through the action). shape_action blends the
        policy's action toward it, hand_hold_level of the way."""
        return None

    # Episode types (docs/glossary.md): the kinds of episode a stage mixes, each with
    # its nominal share (`episode_types`; {} = one kind). The teacher (train.py
    # TeacherCallback) may lean training toward some (`type_weights`, from
    # set_type_weights); the gate and the pundit always use the nominal shares, and
    # ladder evals ask for each kind in turn (`force_type`). `ep_type` is this
    # episode's kind (SumoEnv puts it in the last step's info as "ep_type").
    type_weights: dict | None = None
    force_type: str | None = None
    # set by the ladder's evals (ladder.evaluate): a stage may then draw its starts so every
    # eval body meets the same, evenly spread set (Recover), not luck of the draw
    judging = False
    ep_type: str | None = None
    pending_type: str | None = None   # already drawn by SumoEnv.reset (per-type dials)

    def episode_types(self) -> dict[str, float]:
        """{episode type: nominal share} (shares sum to 1; {} = a stage of one kind)."""
        return {}

    def set_type_weights(self, weights: dict | None):
        """The teacher's shares for the following episodes (None: back to nominal)."""
        self.type_weights = dict(weights) if weights else None

    def goals(self) -> list[tuple[str, str]]:
        """(goal, label) for each thing the live viewer's number keys can ask for: here
        the episode types (none on a stage of one kind)."""
        return [(t, type_label(t)) for t in self.episode_types()]

    def set_goal(self, goal: str | None):
        """Show only `goal` (one of goals()) from now on; None: back to the mix. Old slot
        names (strategies.LEGACY) still work."""
        from .strategies import renamed
        goal = renamed(goal)
        # (a type left out of the mix, Drills.types_off, can still be forced)
        self.force_type = goal if goal in self.episode_types() or goal in getattr(self, "types_off", ()) else None

    def draw_type(self, rng) -> str | None:
        """This episode's type: forced, or drawn from the teacher's shares or the nominal
        ones (or the one SumoEnv.reset already drew, so its dials match)."""
        if self.pending_type:
            kind, self.pending_type = self.pending_type, None
            return kind
        if self.force_type:
            return self.force_type
        w = self.type_weights or self.episode_types()
        if len(w) < 2:
            return next(iter(w), None)
        names = list(w)
        p = np.array([w[n] for n in names], dtype=float)
        return names[rng.choice(len(names), p=p / p.sum())]

    def set_dial(self, name: str, value: float):
        """Set one difficulty dial (SumoEnv.set_dials)."""
        if name not in self.DIALS:
            raise KeyError(f"stage {self.name} has no dial {name!r} (it has {', '.join(self.DIALS)})")
        setattr(self, self.DIALS[name], float(value))

    def shape_action(self, env, a: np.ndarray) -> np.ndarray:
        """The action wrestler 0 actually gets, from the policy's (SumoEnv.step): the
        policy's, blended toward hand_hold_prior. The policy's own is env.raw_action.
        Sets `steering` to the share it took over (0 when it left the action alone),
        for the replay's control icon (SumoEnv.steer_log). An override goes through
        apply_help and is declared in `action_help`."""
        self.steering = 0.0
        k = self.hand_hold_level(env.t)
        if k <= 0.0:
            return a
        prior = self.hand_hold_prior(env, a)
        if prior is None:
            return a
        return self.apply_help(env, a, prior, k)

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
        env.march_apart[1] = 0.0
        return np.zeros(env.action_space.shape)

    @staticmethod
    def drive_b(env, policy) -> np.ndarray:
        """B's action from a frozen policy, on the gait that policy was trained on
        (opponent.FrozenPolicy.march_apart, env.SumoEnv.march_apart)."""
        env.march_apart[1] = policy.march_apart
        return policy(env.observe(1))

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
        return c

    def opponent_command(self, env, i):
        return np.zeros(CMD_DIM)

    def privileged_obs(self, env, i) -> np.ndarray:
        """The critic-only push block (env.PUSH_PRIV; zeros without pushes)."""
        return np.zeros(PUSH_PRIV)

    def height_obs(self, env, i) -> np.ndarray:
        """The hip height command (env.HEIGHT_OBS): asked-for height x standing - 1, valid."""
        return np.zeros(HEIGHT_OBS)

    def strategy_obs(self, env, i) -> np.ndarray:
        """The strategy code `z` wrestler i is playing (env.STRAT_K one-hot; all zero =
        "your call", which is every stage's default)."""
        return np.zeros(STRAT_K)

    def beat_obs(self, env, i) -> np.ndarray:
        """The beat wrestler i is asked to play to (env.BEAT_OBS: sin, cos of its phase; all
        zero, every stage's default: none). Drills: strike's thrusts."""
        return np.zeros(BEAT_OBS)

    def asks_strategy(self, env, i) -> bool:
        """Does this stage pick wrestler i's strategy code (so all zero means "your
        call" was asked for, not that no strategy exists here)? For the replay."""
        return False

    def down_press(self) -> float:
        """N the stage is pressing the hips straight down with right now (crouch_walk's
        press_down), for the replay's overhead push icon."""
        return 0.0

    # the velocity hint's full speed (m/s): its arrow in the replay is solid at this
    hh_speed = 0.35

    def hint_local(self, env) -> np.ndarray | None:
        """The velocity hint wrestler A's C_VEL input gets right now (the goto rungs'
        hand-hold: heading frame, m/s, already x hand_hold_level), None for none."""
        return None

    def vel_hint(self, env) -> np.ndarray | None:
        """hint_local in world xy (m/s), for the replay's ground arrow."""
        v = self.hint_local(env)
        if v is None:
            return None
        _, Rh, _ = env.me.heading(env.data)
        return (Rh @ np.array([v[0], v[1], 0.0]))[:2]

    def goal_spot(self, env) -> np.ndarray | None:
        """The spot (world xy, m) the stage wants wrestler A to reach right now, for
        the replay's moving ground target (whether or not A is told it: that is the
        control icon's job); None for none. A fixed goal stays in `target`."""
        return None

    def footstep_plan_now(self, env) -> list | None:
        """A planned catch footstep as the replay's ground marker shows it (recover.FootstepPlan.row);
        None for none. Only called when recording."""
        return None

    def height_goal(self, env) -> float | None:
        """The pelvis height (m, world) the stage is asking for right now, for the
        replay's hip-height hoop; None when it asks for none."""
        return None

    def stall_level(self, env) -> float | None:
        """How near a no-progress ending is (0..1, 1 = it ends now), for the replay's
        floor ring; None for a stage without one. Only called when recording."""
        return None

    def help_row(self, env) -> dict | None:
        """What a drill's helpers did this frame, for the replay's "drill_help" rows
        (Drills.help_row has the keys); None for nothing. Only called when recording."""
        return None

    def help_meta(self, env) -> dict | None:
        """The replay's "drill_help" besides its rows (Drills.help_meta); None for none."""
        return None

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

    def close_shaping(self, env) -> float:
        """The episode ended (terminated, not truncated): every shaping potential the
        stage holds pays back to a terminal Phi of 0 (sumo/shaping.py), so ending an
        episode never saves the cost of staying where the potential is high."""
        return close_all(env, self)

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
        if self.head_window > 0.0:
            if env.t <= env.dt + 1e-9:        # a new episode
                self._head_avg = 0.0
            self._head_avg += min(env.dt / self.head_window, 1.0) * (head - self._head_avg)
            head = max(0.0, self._head_avg - self.head_allow)
        excess = np.maximum(np.abs(env.raw_action) - 1.0, 0.0)
        bound = ACTION_BOUND_WEIGHT * float(np.sum(excess ** 2))
        t = self.terms
        t["effort"], t["jerk"], t["bound"] = -0.2 * effort, -0.05 * jerk, -bound
        t["head"] = -self.head_scale * cfg.head_jitter_weight * head
        out = t["effort"] + t["jerk"] + t["head"] + t["bound"]
        if self.gait_honest > 0.0:
            out += self._gait_honest(env)
        return out

    # An honest walk command (`gait_honest`, a weight; 0 = off): pay for the gait's walk
    # command (as the gait carries it out, Gait.cmd) asking for the planar velocity the
    # body actually has, gait_honest x exp(-(|v_body - v_cmd| / gait_honest_sigma)^2) a
    # step, whether or not the gait is marching, so it pushes neither for nor against
    # marching. The policy walks on its own foot actions and lean; its command said 0.15
    # m/s while it went 0.50 on walk_perturbed, forward speeds correlated -0.23 (17:45
    # drills_simple policy, 2026-11-22), so a help or imitation through the command had no
    # lever. scripts/step_apart.py turns it on (--stage-set)
    gait_honest = 0.0
    gait_honest_sigma = 0.2          # m/s

    # The velocity this stage asks wrestler A for (`intent_velocity`): the walk command's
    # intent label (env.SumoEnv.intent_label, train.py --intent-label) is the command that
    # asks the gait for it. Stages that ask for a planar velocity, standing still included,
    # set `asks_velocity`; the rest (goto, drills, bouts: nothing asked) get no label
    asks_velocity = False

    def intent_velocity(self, env) -> np.ndarray | None:
        """The planar velocity (A's heading frame, m/s) asked of wrestler A now, or None."""
        if not self.asks_velocity:
            return None
        return np.asarray(self.command_obs(env, 0)[C_VEL], dtype=float)

    def _gait_honest(self, env) -> float:
        w = env.me
        g = w.gait
        _, Rh, _ = w.heading(env.data)
        v_body = (env.data.subtree_linvel[w.b["pelvis"]] @ Rh)[:2]
        e = float(np.linalg.norm(v_body - g.velocity(g.cmd, w.k)))
        self.terms["gait_honest"] = self.gait_honest * float(np.exp(-(e / self.gait_honest_sigma) ** 2))
        return self.terms["gait_honest"]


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
    height = clamp(head_z / (height_frac * head_nom), 0.0, 1.0)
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


class HeadCentre:
    """~[0, 1]: the head over the feet side to side (as CrouchWalk.balance measures it:
    head minus the feet's midpoint, heading frame), averaged over ~`tau` s so a walk's
    sway is free and only a held lean costs. exp(-(lat / sigma)^2): a 10 cm lean pays
    ~0.5. The goto rungs pay it lightly (2026-11-18: their balance_reward has no head
    term; goto_facing's policy held its head 6 cm off on average, 15 cm at p90)."""

    tau = 1.0       # s
    sigma = 0.12    # m

    def __init__(self):
        self.lat = None

    def reset(self):
        self.lat = None

    def step(self, env, w=None) -> tuple[float, float]:
        """(pay, smoothed lateral offset in m)."""
        w, d = w or env.me, env.data
        _, Rh, _ = w.heading(d)
        mid = 0.5 * (d.site_xpos[w.site["foot_l"]] + d.site_xpos[w.site["foot_r"]])
        lat = float(((d.site_xpos[w.site["head"]] - mid) @ Rh)[1])
        a = min(1.0, env.dt / self.tau)
        self.lat = lat if self.lat is None else (1.0 - a) * self.lat + a * lat
        return float(np.exp(-(self.lat / self.sigma) ** 2)), abs(self.lat)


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
    asks_velocity = True             # (Stage.intent_velocity: its C_VEL, 0 = stand still)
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
    # WARNING (2026-11-23): DON'T USE THIS FOR NEW HELP, and don't rebuild it under another name
    # (a "hip-hold", a guide spring pulling the hips or centre of mass to a spot, an upright
    # spring). The wrestler hangs on the spring and kicks about to rotate itself: the wins come
    # from the force, with nonsense actions under it. Kept only because crouch_walk's opening
    # hand-hold (1 s full, gone by 2 s) still runs through it, and even there, held all episode,
    # the wrestler hung off the lift. The dodge probe of 2026-11-23 (a damped spring on A's centre
    # of mass to a spot beside B's line, plus this upright spring) "won" 18/24 that way: rejected.
    # docs/hand_holds.md "Don't: springs on the body".
    #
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
        out = [(g, lbl) for g, lbl in GOALS.items() if g in modes]
        # episode types that aren't a mode (harder_perturbed's shikiri starts) come first
        extra = [(t, type_label(t)) for t in self.episode_types() if t not in self.mode_mix]
        return extra + out

    def set_goal(self, goal: str | None):
        """A mode (strafe with its side), or another episode type; None: the mix. The
        type is forced too, so a stage that draws its types first (HarderPerturbed)
        doesn't draw a different one."""
        types = self.episode_types()
        mode = goal.partition("_")[0] if goal else None
        self.force_goal = goal if goal in GOALS else None
        self.force_type = goal if goal in types else (mode if mode in types else None)

    _next_mode: str | None = None     # a mode already drawn as this episode's type (CrouchWalk)

    def episode_types(self) -> dict[str, float]:
        """The modes of mode_mix, at its shares."""
        tot = sum(self.mode_mix.values())
        return {m: w / tot for m, w in self.mode_mix.items()} if len(self.mode_mix) > 1 else {}

    def _choose_mode(self, rng) -> int | None:
        """Pick this episode's mode (forced or from mode_mix); returns the strafe side if forced."""
        side = None
        if self.force_goal:
            mode, _, s = self.force_goal.partition("_")
            side = {"left": 1, "right": -1}.get(s)
        else:
            mode = self._next_mode or self.draw_type(rng)
        self._next_mode = None
        self.mode = self.ep_type = mode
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
        self._led = bool(self.command_led > 0.0 and rng.random() < self.command_led)   # (no draw at 0)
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
        """Does the lead-in walk (or only settle into its posture, for `lead_settle` s)?"""
        return True

    lead_settle = 0.3    # s a lead-in that doesn't walk holds its posture after lead_in_pre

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
        n = int((pre + (rng.uniform(*self.walk_start_time) if self.lead_in_walks() else self.lead_settle)) / env.dt)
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
        f = k * self.pull_max * w.body.mass * 9.81 * float(clamp(lead / self.pull_lag, 0.0, 1.0))
        if f > 0.0:
            mujoco.mj_applyFT(m, d, np.array([*(f * self.u_cmd), 0.0]), np.zeros(3), d.subtree_com[pelvis],
                              pelvis, d.qfrc_applied)

    def assist(self, env):
        """The pelvis tilt spring and hip lift. WARNING: not for new help (see the `assist_*`
        settings): the wrestler hangs on it and kicks about to rotate."""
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
            lift = float(clamp(lift, 0.0, k * self.assist_lift_max * mg))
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
        if i == 0 and self._led:
            c[C_VEL] = 0.0                 # command-led: the request is in the walk command only
        return c

    # Command-led episodes (`command_led`: their share; 0 = none): the requested velocity is
    # hidden from the inputs (C_VEL 0) and carried by the walk command instead, which the stage
    # sets to the one asking the gait for it (Gait.command_for; the turn stays the policy's),
    # while tracking pays as ever. The only place the request is then is the policy's own
    # last walk command (an input, env.observe), so its legs learn to follow the command:
    # what lets a later drill steer A by setting or imitating its walk command. Before
    # (2026-11-22, the 17:45 drills_simple policy) a command of -0.5 (back) with the gait full
    # on left it walking forward at 0.73 m/s. scripts/step_apart.py turns it on (--stage-set)
    command_led = 0.0
    _led = False
    action_help = {"command_led": "unimitated: command-led episodes hand the policy its walk command "
                                  "(the request it must follow); the legs, not the command, are what they teach"}

    def help_kind(self, ep_type: str | None = None):
        if ep_type is None and self._led:
            return self.action_help.get("command_led")
        return super().help_kind(ep_type)

    def intent_velocity(self, env):
        return None if self._led else super().intent_velocity(env)   # (no intent label on a command it's handed)

    def shape_action(self, env, a):
        out = super().shape_action(env, a)
        if self._led:
            from .wrestler import A_GAIT, N_ACTIONS
            prior = np.full(N_ACTIONS, np.nan)
            prior[A_GAIT.start:A_GAIT.start + 2] = env.me.gait.command_for(np.asarray(self.v_cmd, float), env.me.k)
            out = self.apply_help(env, out, prior, 1.0, full=True)
        return out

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
                return float(clamp(1.0 - np.linalg.norm(v) / self.still_tol, -1.0, 1.0))
            along = float(v @ u)
            side = float(np.linalg.norm(v - along * u))
            return float(clamp(1.0 - abs(along - speed) / speed - 0.5 * min(side / speed, 1.0), -1.0, 1.0))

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
        hips = float(clamp((self.face_none - hip_err) / (self.face_none - self.face_ok), 0.0, 1.0))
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
    The policy's hip-height action (wrestler.A_HEIGHT) is relative to the asked-for
    height (shape_action sets Wrestler.height_base): left at 0, the gait crouches
    to it with the shared posture, and the policy only corrects.

    The asked-for height moves at `height_rate` /s toward a goal, so a reset (always
    from the neutral stance) asks the policy to get down first, and in
    `change_prob` of episodes the goal changes now and then (mid-step too). Reward
    on top of the walk's: `height_weight` x exp(-(error / height_sigma)^2) on the
    pelvis height. The walk's balance term pays for the head being centred over the
    feet side to side and the chest not rolled sideways: dropping the hips, and
    leaning forward or back, cost nothing (balance_reward's "upright and tall"
    would punish exactly the crouch). Deeper is slower: the commanded speed
    x (1 - depth_speed x (1 - h)), at least `speed_floor` of it.

    The height reward is two kernels: a wide one (`height_sigma_wide`), so that
    standing tall feels a partial crouch pay off, and the narrow one for holding the
    height closely; info "height_hold" is the narrow one alone (the gate's). An
    episode only counts as a success (difficulty.episode_success) if, besides not
    falling, its mean height error ("height_err_mean") stays under `success_err`; and
    one ends early ("off_height") once the hips stay `off_gap` off the asked-for height
    for `off_grace` s, so standing tall is no longer a safe choice.

    Difficulty dials (Stage.DIALS; the class defaults are the tops, what evals judge):
      depth      the lowest goal (the ladder runs it 0.9 -> depth_min)
      hand_hold  the posture hand-hold: the action's hip height (wrestler.A_HEIGHT,
                 which puts the shared crouch posture, sumo/posture.py table_posture,
                 on top of the policy's targets) is blended toward the asked-for
                 height plus hold_kp x the hips' shortfall below it (a fixed
                 posture sags ~0.1 under it), that share of the way (clipped to 0..1).
                 (Before the hip height was an action it blended the feet targets'
                 heights and the pelvis pitch toward that posture: blending every
                 slot the posture sets took the feet's placement and the hands away
                 from balancing.) The
                 training wheels come with it, at its strength: Locomotion.assist's
                 pelvis tilt spring and lift (from assist_sag under the asked-for
                 height), and a press from press_band over it, so the hips are held
                 near the height either way. (The posture alone sags ~0.1 below:
                 the footstep generator holds the stance leg at the measured height.)
                 Only at the start of an episode (hh_time, hh_fade: full for 1 s,
                 gone by 2 s), as the walking starts help only the opening: held
                 all episode, the wrestler hung off the lift. The ladder runs it 1 -> -1, so both are gone by
                 difficulty 0.5
      press      the downward press's strength (press_down, below; 0 at the top)
      low_start  the share of episodes that start already at the goal height (the
                 lead-in below), the rest starting standing (0 at the top: evals
                 start standing and the policy crouches itself)
      shikiri    the share of episodes that start in shikiri (`shikiri_share`; 0 here,
                 harder_perturbed has its own): fists on the clay as in shikiri_rise,
                 the asked-for height starting at the hips' own and rising to the goal
                 at `shikiri_rate`, then held standing still. The fists may rest down
                 only until they lift (ShikiriRise's rule), the off-height cutoff and the
                 success's mean height error only count from `shikiri_settle` s after the
                 asked-for height reaches the goal, shoves wait until the fists are up,
                 and ShikiriRise's leap / airborne costs apply
    Walking starts (Locomotion.walk_start) and low starts first lower the hips with
    the shared crouch postures, through the gait's hip height as the walk lab tunes
    the crouched walk and the policy crouches, then walk. Ladder evals judge the whole mix of modes (`judge_mix`), shoves
    included."""
    name = "crouch_walk"
    push_scale = 0.6
    push_share = 0.5
    mode_mix = {"forward": 0.3, "backward": 0.25, "strafe": 0.3, "still": 0.15}
    judge_mix = True
    contact_weight = 0.45
    swing_weight = 0.4
    h_max = 1.03
    depth_min = 0.65
    stand_share = 0.15               # goals of exactly the standing height
    height_rate = 0.3                # /s the asked-for height moves toward the goal
    change_prob = 0.5
    change_every = (3.0, 8.0)        # s between goal changes, when they change
    # 0.4 paid only ~+0.17/step for dropping from standing (~0.97) to a 0.9 goal, out of
    # ~1.27/step: the walk's terms outweighed it and 60M+ steps stood tall whatever was asked
    height_weight = 1.0
    height_sigma = 0.06              # x standing height
    height_sigma_wide = 0.2          # the wide kernel's
    height_wide_share = 0.5          # of height_weight
    # the off-height cutoff: an episode ends (no penalty beyond the reward it forgoes) once the
    # hips have stayed more than off_gap (x standing) from the asked-for height for off_grace s
    # in a row. The weight alone (0.4, then 1.0) never got it off ~0.97: standing tall was a safe,
    # well-paid choice whatever was asked. A fixed gap: one wide at first (a dial) would let
    # standing tall pass the shallow goals the climb starts on, where it stalled before.
    # The grace was 1.5 s: with the cutoff off, the
    # policy of 2026-11-15 (crouch as a gait input) had 24 excursions past 1.5 s in 30
    # episodes, all too high and 22 of them came back inside the gap (most within 3.5 s),
    # still lagging down after a lowered goal; at 3 s, 11 of those 24 were cut
    off_gap = 0.07
    off_grace = 3.0
    # the downward press (dial "press", 0 at the top): all episode, a push straight down on
    # the pelvis while the hips are more than pd_band over the asked-for height, growing
    # to press_down x pd_max x M g at pd_full over the band. It never lifts, so it can't
    # hold up a wrestler who should fall, and it eases off as the hips drop. Each step
    # costs press_cost x the mean press (x M g), so it is cheaper to crouch than to be
    # pushed: the press puts the body in the low stances it never visits by itself
    # (98% of steps at >= 0.95 after the opening), the cost makes it want them unaided
    press_down = 0.0
    pd_band = 0.02                   # m
    pd_full = 0.08                   # m over the band at which the press is at its most
    pd_max = 1.0                     # x M g: at 0.6 straight legs carried it (hips 0.93-0.97 against
                                     # a 0.83 goal); at 1.0 within ~0.05, the policy of the time falling
                                     # 2-3 s later; at 2.5 down to it, but over in ~2 s
    pd_damp = 0.1                    # s: rising hips are pressed harder, falling ones less
    press_cost = 1.0                 # reward per step per M g of press
    _press_imp = 0.0
    press_now = 0.0                  # N, the press at the last physics step (down_press)
    success_err = 0.04               # mean height error (x standing) a success may have: at 0.08
                                     # standing tall (~0.97) passed the shallow 0.9 goals, so the
                                     # climb paid for not crouching until it hit a wall near 0.45
    depth_speed = 1.5
    speed_floor = 0.4
    lead_rate = 0.4                  # /s the lead-in lowers the hips
    # the scripted gait's crouched walk falls within a second or two below ~0.8 (its
    # tune: data/gait_params.json "low"), so deeper lead-ins only crouch and hand over
    # standing: the policy starts that walk itself
    lead_walk_min = 0.82
    lead_pause = 0.4                 # s a walking lead-in holds the crouch before it walks
    # s a low start (crouch, no walk) holds the posture once at the goal before the policy
    # takes over; the policy can't act meanwhile, and the posture alone starts to topple.
    # It was 0.7 (0.4 + 0.3). Latest policy of 2026-11-15, 40 low starts each, no shoves,
    # fell in the first 5 s after handover / lead-ins that fell first: 0.7 s 17 of 34 / 6,
    # 0.4 s 19/40 / 0, 0.2 s 15/40, 0.1 s 13/40, 0 s 8/40 / 0: hand over on arrival
    lead_settle = 0.0
    # ("hold": its first name, for a ladder started before the rename)
    DIALS = {**Stage.DIALS, "depth": "depth_lo", "hold": "hand_hold", "low_start": "low_start",
             "press": "press_down", "shikiri": "shikiri_share"}
    depth_lo = depth_min
    low_start = 0.0
    # (unused since the hip height became an action) the slots the hand-hold blended: each foot
    # target's height (A_TARGETS rows 2, 3, z), which sets the hip height, and the
    # pelvis pitch; the policy keeps the rest (foot placement, hands, head) to balance
    hold_slots = (2 * 3 + 2, 3 * 3 + 2, 31)
    assist_band = 0.5                # rad: the crouch pitches the pelvis forward (Locomotion.assist)
    # the hand-hold is an opening help (Stage.hh_time): full for the first second, gone a
    # second later. Held all episode, the wrestler learned to hang off the pelvis lift
    hh_time = 1.0
    hh_fade = 1.0
    _ep_t = 0.0
    assist_sag = 0.02                # m under the asked-for height before the lift engages
    press_band = 0.02                # m over it before the press does
    press_max = 0.5                  # x M g
    hold_kp = 1.0                    # the hand-hold asks the table for the asked-for height plus
                                     # this x how far the hips are below it (a fixed posture sags)
    _crouch_only = False
    # shikiri starts (dial "shikiri"): see the class docstring
    shikiri_share = 0.0
    full_shikiri_prob = 0.5          # of them in full shikiri (ladder evals: all), the rest alpha in shikiri_alpha of the way
    shikiri_alpha = (0.5, 1.0)
    shikiri_rate = 0.6               # /s the asked-for height rises from the hips' own to the goal
    shikiri_settle = 1.0             # s after it gets there before the cutoff and the mean error count
    release_time = ShikiriRise.release_time
    max_hands_down = ShikiriRise.max_hands_down
    rise_speed_ok = ShikiriRise.rise_speed_ok
    rise_speed_weight = ShikiriRise.rise_speed_weight
    airborne_penalty = ShikiriRise.airborne_penalty
    _shikiri = False

    def _choose_mode(self, rng):
        if self._shikiri:               # rise, then stand still
            self.mode, self.still, self.ep_type = "still", True, "shikiri"
            return None
        return super()._choose_mode(rng)

    def episode_types(self) -> dict[str, float]:
        """The modes, and shikiri starts at shikiri_share (the rest share 1 - it)."""
        modes = super().episode_types() or {type(self).mode: 1.0}
        s = float(self.shikiri_share)
        if s <= 0.0:
            return modes if len(modes) > 1 else {}
        return {"shikiri": s, **{m: (1.0 - s) * w for m, w in modes.items()}}

    def _shikiri_start(self, env, rng):
        """Re-pose the (still, standing) start into shikiri, facing the same way, and
        ask for the hips' own height to start with."""
        w, d = env.me, env.data
        alpha = 1.0 if rng.random() < self.full_shikiri_prob else rng.uniform(*self.shikiri_alpha)
        xy = d.qpos[w.root_q:w.root_q + 2].copy()
        q, pitch = shikiri_for(w)
        w.set_pose(d, blend_pose(w, q, alpha), xy=xy, yaw=self.face_yaw,
                   pitch=alpha * pitch, noise=0.03, rng=rng)
        mujoco.mj_forward(env.model, d)
        self.h_now = float(d.xpos[w.b["pelvis"]][2]) / pelvis_height(w.k, w.mods)
        w.height_base = self.h_now
        w.gait.h_cmd = float(clamp(self.h_now, HEIGHT_MIN, HEIGHT_MAX))
        self.assist_z0 = float(d.qpos[w.root_q + 2])
        self.start_kind = "shikiri"
        self.hands_released = False
        self._hands_off_for = 0.0
        self._rising = True
        self._settle_at = np.inf

    def allowed_floor(self, env):
        if not self._shikiri:
            return None
        return ShikiriRise.allowed_floor(self, env)

    def _goal(self, rng) -> float:
        if rng.random() < self.stand_share:
            return 1.0
        return float(rng.uniform(self.depth_lo, self.h_max))

    def speed_scale(self) -> float:
        return float(max(self.speed_floor, 1.0 - self.depth_speed * max(0.0, 1.0 - self.h_goal)))

    def reset(self, env, rng):
        self.h_goal = self._goal(rng)
        self.h_now = 1.0
        kind = self.draw_type(rng)                  # shikiri or a mode
        self._shikiri = kind == "shikiri"
        self._next_mode = None if self._shikiri else kind
        self._rising, self._settle_at = False, 0.0
        self.next_change = rng.uniform(*self.change_every) if rng.random() < self.change_prob else np.inf
        self.pushing = False
        self.reset_pushes(rng)
        Locomotion.reset(self, env, rng)
        if self._shikiri:
            self._shikiri_start(env, rng)
        elif (self.h_goal != 1.0 and self.start_kind not in ("walking", "crouched")
                and rng.random() < self.low_start):
            self._crouch_only = True         # a low start: crouch to the goal, no walk
            self.walking_start(env, rng)
            self._crouch_only = False
        self.pushing = rng.random() < self.push_share
        self.reset_pushes(rng)
        self.err_sum, self.err_n = 0.0, 0
        self.off_t = 0.0
        self._press_imp = 0.0
        self.press_now = 0.0
        self._ep_t = 0.0

    # the hip-height help blends with the dial: all the way at its top (early in the rung),
    # the policy's own by hand_hold 0 (difficulty 0.5); it passed this way (2026-11)
    action_help = {**Locomotion.action_help, "*": "blend"}

    def hand_hold_prior(self, env, a):
        if self.h_now >= 1.0:
            return None
        w = env.me
        z = float(env.data.xpos[w.b["pelvis"]][2]) / pelvis_height(w.k, w.mods)
        f = self.h_now + self.hold_kp * (self.h_now - z)    # feedback: taller while the hips sit low
        h = float(clamp(f, self.depth_min - 0.1, 1.0))
        prior = np.full_like(a, np.nan)        # NaN: the policy's own
        prior[A_HEIGHT] = height_action(h, w.height_base)    # (the action is relative to h_now)
        return prior

    def shape_action(self, env, a):
        # the hip-height action is relative to the asked-for height (Wrestler.height_base):
        # 0 asks the gait for exactly the height the observation asks for
        env.me.height_base = self.h_now
        return super().shape_action(env, a)

    def assist_level(self) -> float:
        # the training wheels come with the hand-hold, at its strength (and fade with it)
        return self.hand_hold_level(self._ep_t)

    def perturb(self, env, dt):
        self._ep_t = env.t
        if self.pushing and not (self._shikiri and not self.hands_released):   # shoves wait for the rise
            Pushes.perturb(self, env, dt)
        w, d = env.me, env.data
        want = self.h_now * pelvis_height(w.k, w.mods)
        self.assist_z0 = want      # the wheels' lift props the hips up from assist_sag under the asked-for height
        Locomotion.perturb(self, env, dt)
        k = self.assist_level()
        pel = w.b["pelvis"]
        over = float(d.xpos[pel][2]) - want - self.press_band
        if k > 0.0 and over > 0.0:  # ... and a press holds them down to it
            vz = float(d.subtree_linvel[pel][2])
            mg = w.body.mass * 9.81
            press = k * mg / self.assist_drop * (over + self.assist_lift_damp * vz)
            press = float(clamp(press, 0.0, k * self.press_max * mg))
            mujoco.mj_applyFT(env.model, d, np.array([0.0, 0.0, -press]), np.zeros(3), d.xipos[pel], pel,
                              d.qfrc_applied)
        kd = float(np.clip(self.press_down, 0.0, 1.0))
        self.press_now = 0.0
        if kd > 0.0:                # the downward press (never a lift)
            vz = float(d.subtree_linvel[pel][2])
            over = float(d.xpos[pel][2]) - want - self.pd_band
            mg = w.body.mass * 9.81
            f = kd * self.pd_max * mg * float(np.clip((over + self.pd_damp * vz) / self.pd_full, 0.0, 1.0))
            if f > 0.0:
                mujoco.mj_applyFT(env.model, d, np.array([0.0, 0.0, -f]), np.zeros(3), d.xipos[pel], pel,
                                  d.qfrc_applied)
                self._press_imp += f / mg * dt
                self.press_now = f

    # lead-in: lower the hips, then walk
    def lead_in_pre(self) -> float:
        if self.h_goal == 1.0:
            return 0.0
        return abs(1.0 - self.h_goal) / self.lead_rate + (self.lead_pause if self.lead_in_walks() else 0.0)

    def lead_in_pose(self, env, a, t):
        if self.h_goal == 1.0:
            return
        f = 1.0 + (self.h_goal - 1.0) * min(1.0, t * self.lead_rate / abs(1.0 - self.h_goal))
        # through the gait's hip height, as the policy (A_HEIGHT 0) and the walk lab crouch:
        # the hand-over then leaves the posture where it is. The gait's own ramp
        # (HEIGHT_RATE) is slower than lead_rate, so it is set straight
        w = env.me
        w.height_base = f
        w.gait.h_cmd = f
        a[A_HEIGHT] = 0.0

    def lead_in_walks(self) -> bool:
        return self.h_goal >= self.lead_walk_min and not self._crouch_only

    def lead_in_floor(self) -> float:
        return min(1.0, self.h_goal) - 0.25

    def lead_in_done(self, env=None):
        # ask for where the hips got to (the posture sags a few cm below its goal);
        # the asked-for height then moves on to the goal at height_rate
        w = env.me
        self.h_now = float(env.data.xpos[w.b["pelvis"]][2]) / pelvis_height(w.k, w.mods)
        w.height_base = self.h_now

    def height_obs(self, env, i):
        return np.array([self.h_now - 1.0, 1.0]) if i == 0 else np.zeros(HEIGHT_OBS)

    def down_press(self) -> float:
        return self.press_now

    def height_goal(self, env):
        w = env.me
        return self.h_now * pelvis_height(w.k, w.mods)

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
        step = (self.shikiri_rate if self._rising else self.height_rate) * env.dt
        self.h_now += float(clamp(self.h_goal - self.h_now, -step, step))
        if self._rising and abs(self.h_now - self.h_goal) < 1e-9:
            self._rising, self._settle_at = False, env.t + self.shikiri_settle
        settled = env.t >= self._settle_at
        r, done, info = super().task_reward(env)
        w, d = env.me, env.data
        z = float(d.xpos[w.b["pelvis"]][2]) / pelvis_height(w.k, w.mods)
        err = z - self.h_now
        hold = float(np.exp(-(err / self.height_sigma) ** 2))
        wide = float(np.exp(-(err / self.height_sigma_wide) ** 2))
        pay = self.height_weight * (self.height_wide_share * wide + (1.0 - self.height_wide_share) * hold)
        self.terms["height"] = pay
        if settled:
            self.err_sum += abs(err)
            self.err_n += 1
        info["height"], info["height_cmd"], info["height_err"], info["height_hold"] = z, self.h_now, abs(err), hold
        info["height_err_mean"] = self.err_sum / max(1, self.err_n)
        if self._shikiri:                 # ShikiriRise's costs: no leaping up, no leaving the clay
            vz = float(d.subtree_linvel[w.b["pelvis"]][2])
            leap = self.rise_speed_weight * max(0.0, vz - self.rise_speed_ok)
            airborne = self.airborne_penalty if w.foot_contact.sum() == 0 else 0.0
            self.terms["leap"], self.terms["airborne"] = -leap, -airborne
            pay -= leap + airborne
            info["hands_released"] = float(self.hands_released)
        if self.press_down > 0.0:
            press = self._press_imp / env.dt          # mean press over the step, x M g
            self._press_imp = 0.0
            self.terms["press"] = -self.press_cost * press
            pay -= self.press_cost * press
            info["press"] = press
        self.off_t = self.off_t + env.dt if (settled and abs(err) > self.off_gap) else 0.0
        if self.off_t >= self.off_grace:
            done, info["off_height"] = True, True
        return r + pay, done, info


class HarderPerturbed(CrouchWalk):
    """crouch_walk with harder shoves: stronger (`push_scale` up to 0.8, the ladder's
    push dial runs 0.6 -> 0.8) and in most episodes (`push_share`), at the whole depth
    range from the start (crouch_walk has already widened it). Dropping the hips is
    there to be used against them; the gate asks for more episodes kept up.

    The rung is about staying up: an episode is a success if it survives, whatever its
    mean height error (`success_err` off), and there is no off-height cutoff (`off_grace`
    off). crouch_walk already taught it to go to the asked-for heights; the height
    reward still pays for holding them. With both on (2026-11-17), 18 of 23 failures at
    difficulty 0 were upright episodes a few cm off the height, so no episode type got
    near the difficulty's 0.75 and it never left 0."""
    name = "harder_perturbed"
    push_scale = 0.8
    push_share = 0.85
    shikiri_share = 0.25
    # no walking starts (Locomotion.walk_start, a 15% floor on the walk rungs): the
    # policy has walked from a standing start since walk_forward, so a generator lead-in
    # only hands it states it can reach itself, and episodes it didn't start (2026-11-17)
    walk_start = (0.0, 0.0)
    success_err = float("inf")
    off_grace = float("inf")


class Run(Pushes, Locomotion):
    """Run forward at an asked speed (docs/running.md), at standing height, on the flat floor.

    The asked speed (C_VEL, m/s; env.encode_vel compresses it past 1 m/s) rises from where the
    episode starts at up to `accel` m/s^2 toward a target drawn from 0 to the top (`speed_top` x
    the body's 100%: GaitParams.v_run x sqrt(k), an offensive lineman's Froude number), a share
    of them near the top (`edge_share`) so the edge isn't rare; every `change_every` s a new
    target, a stop in `stop_share` of them (eased off at `decel`). Under `still_below` m/s with a
    stop asked, the walk's still-standing tracking applies (no clock, no footsteps). Tracking,
    facing, footsteps and the gait clock's terms are the walk's (Locomotion.task_reward).

    Episode types: "stand" (from standing), "walking" (the footstep generator walks the start,
    Locomotion.walking_start, then it is asked to run), "shikiri" (from the shikiri crouch,
    stages.shikiri_for: the hands may stay down by ShikiriRise's rule, the gait rises from the
    crouch's height). Shoves in `push_share` of episodes at `push_scale` (the "push" dial, from 0).

    "lunge" (docs/running.md "The lunge"): off the mark as fast as possible, the tachiai's launch.
    From the shikiri crouch (the hands by the same rule), the asked speed at the top from step 0
    (`lunge_set`: the gait's sprint already in too, off); `lunge_time` s long.
    For the first `lunge_launch` s each step pays `lunge_weight` x the hips' forward speed over the
    body's Froude speed (v_run x sqrt(k), whatever the speed dial), so every body earns alike and
    faster always pays (the run's tracking stops paying at the asked speed). The dive is the cheap
    way to cover a second, so a fall pays all of it back (close_shaping: each step's pay grown by
    1 / gamma for every step since, so from the start a lunge that falls is worth exactly no
    launch pay; no fall within the stay-up time after the launch, no pay). Then the asked speed
    holds or (`lunge_stop_share`) eases to a stop. A success: up at the end and `lunge_dist` x k m
    covered by 0.5 s (about when contact comes at a bout's spacing; dial "lunge"). No shoves, and,
    as the shikiri type, none of shikiri_rise's leap or airborne costs: a launch bounds. Its
    tracking is logged as "lunge_track", not "track", so the gate's tracking is the run's.

    The sprint action (wrestler.A_SPRINT) asks the gait for the run; its intent label (env
    `labels_sprint`, train.py --intent-label) is the sprint that asks for the asked speed. While
    the asked speed is past the walk's, `guide_weight` pays the feet for being where the gait
    puts them (with its run guide, data/run_guide.json, that is the clips' run), fading out over
    `guide_ramp` rung steps (Locomotion.set_progress's guide_scale)."""
    name = "run"
    asks_velocity = True
    speed_readout = True             # env.speed_log: the viewer's m/s over the head (speed_readout.gd)
    labels_sprint = True             # env._intent_row labels the sprint action too
    max_time = 10.0
    direction = (1.0, 0.0)
    speed = (0.3, 0.6)               # m/s: only the walking start's lead-in walk (then the ramp takes over)
    mode = "forward"
    mode_mix: dict = {}
    walk_start = (0.0, 0.0)          # (the "walking" type sets walk_start_prob itself)
    walk_start_time = (0.8, 1.6)
    types = {"stand": 0.3, "walking": 0.25, "shikiri": 0.25, "lunge": 0.2}
    speed_top = 1.0                  # x the body's 100% (dial "speed")
    accel = 3.0                      # m/s^2 the asked speed rises at
    decel = 4.0                      # m/s^2 it falls at
    edge_share = 0.3                 # targets drawn from the top 15% of the range
    min_frac = 0.15                  # the lowest target, x the top
    change_every = (2.5, 4.0)        # s
    stop_share = 0.2
    still_below = 0.15               # m/s
    push_scale = 0.0
    push_share = 0.7
    guide_weight = 0.5
    guide_sigma_run = 0.12           # m of foot error at which the guide's pay falls to exp(-1/2)
    guide_ramp = (10e6, 30e6)
    lunge_time = 2.5                 # s, the lunge's episode
    lunge_launch = 1.5               # s of launch pay
    lunge_weight = 1.0               # a step at the body's Froude speed
    lunge_stop_share = 0.5           # after the launch: asked to stop (else to keep running)
    lunge_dist = 0.6                 # m x k by 0.5 s for a success (dial "lunge": its top)
    # the gait's sprint already in at the start (the generator's ramp was 1.25 s, sprint_rate 0.8; 0.5 s since). Off: on the run
    # rung's policy at 5M steps it fell a little sooner and peaked slower with it (2026-11-23)
    lunge_set = False
    gamma = 0.99                     # train.py's PPO gamma (the fall's payback)
    DIALS = {**Stage.DIALS, "speed": "speed_top", "lunge": "lunge_dist"}
    release_time = ShikiriRise.release_time
    max_hands_down = ShikiriRise.max_hands_down
    _shikiri = False
    _lunge = False
    _owed = 0.0
    # The sprint hand-hold (docs/hand_holds.md, docs/running.md "The sprint hand-hold"): in a
    # helped episode (drawn at reset with the hand-hold's chance) the sprint action is set all
    # the way to its intent label's (the sprint asking the gait for the asked speed: env
    # _intent_row's), so the rest of the policy meets the run's states, and imitated (with the
    # walk command's intent label beside it, at intent_label's weight). PPO's "sprinting falls"
    # pushed the sprint row back to zero twice under the label alone (run v1, v2); an overridden
    # dim's sample moves nothing, so helped steps carry only the imitation's pull.
    action_help = {"*": "imitate"}
    _helped = False
    force_helped = None              # probe.py --helped on|off

    def hand_hold_prior(self, env, a):
        from .wrestler import A_SPRINT
        w = env.me
        prior = np.full(len(a), np.nan)
        prior[A_SPRINT] = w.gait.sprint_action(w.gait.sprint_for(self.intent_velocity(env), w.k))
        return prior

    def shape_action(self, env, a):
        self.steering = 0.0
        if not self._helped:
            return a
        return self.apply_help(env, a, self.hand_hold_prior(env, a), 1.0, full=True)

    def imitation(self, env, prior, out) -> dict:
        imi = Stage.imitation(self, env, prior, out)
        row = env._intent_row() if env.intent_label > 0.0 else None
        if row is not None:              # the walk command's intent label too, at its own weight
            walk = row["mask"] & ~imi["mask"]
            imi["action"] = np.where(walk, row["action"], imi["action"])
            imi["mask"] = imi["mask"] | walk
            scale = np.ones(len(walk), dtype=np.float32)
            scale[walk] = env.intent_label
            imi["dim_scale"] = scale
        return imi

    def episode_types(self) -> dict[str, float]:
        return dict(self.types)

    def froude_speed(self, env) -> float:
        """This body's 100% run speed (v_run x sqrt(k)), whatever the speed dial."""
        w = env.me
        return float(w.gait.p.v_run * np.sqrt(w.k))

    def top_speed(self, env) -> float:
        """This body's asked-speed top at the current dial: speed_top x v_run x sqrt(k)."""
        w = env.me
        return float(self.speed_top * w.gait.p.v_run * np.sqrt(w.k))

    def _new_target(self, env, rng, first: bool = False):
        top = self.top_speed(env)
        if not first and rng.random() < self.stop_share:
            self.v_target = 0.0
        elif rng.random() < self.edge_share:
            self.v_target = top * rng.uniform(0.85, 1.0)
        else:
            self.v_target = top * rng.uniform(self.min_frac, 1.0)
        self.next_change = env.t + rng.uniform(*self.change_every)

    def reset(self, env, rng):
        kind = self.draw_type(rng) or "stand"
        self._lunge = kind == "lunge"
        self._shikiri = kind in ("shikiri", "lunge")
        self.max_time = self.lunge_time if self._lunge else type(self).max_time
        self.hands_released = not self._shikiri
        self._hands_off_for = 0.0
        self.walk_start_prob = 1.0 if kind == "walking" else 0.0
        self.pushing = False
        self.reset_pushes(rng)
        Locomotion.reset(self, env, rng)
        self.ep_type = kind
        k = self.hand_hold_level()
        self._helped = bool(k > 0.0 and rng.random() < k)      # (no draw unhelped: the gate's stream as before)
        if self.force_helped is not None:
            self._helped = bool(self.force_helped)
        w, d = env.me, env.data
        if self._shikiri:
            xy = d.qpos[w.root_q:w.root_q + 2].copy()
            q, pitch = shikiri_for(w)
            w.set_pose(d, q, xy=xy, yaw=self.face_yaw, pitch=pitch, noise=0.03, rng=rng)
            mujoco.mj_forward(env.model, d)
            h = float(d.xpos[w.b["pelvis"]][2]) / pelvis_height(w.k, w.mods)
            w.gait.h_cmd = float(clamp(h, HEIGHT_MIN, HEIGHT_MAX))
            self.start_kind = "shikiri"
        # the asked speed starts where the body is: 0, or the lead-in walk's speed
        self.v_now = float(self.v_cmd[0]) if self.start_kind == "walking" else 0.0
        self.rng = rng
        self._new_target(env, rng, first=True)
        self._set_speed(env)
        self.pushing = rng.random() < self.push_share
        self.reset_pushes(rng)
        self.guide_sum, self.guide_n = 0.0, 0
        self.auth_sum, self.auth_n, self.auth_steps = 0.0, 0, 0
        self._owed = 0.0
        if self._lunge:
            self.pushing = False
            self.v_target = self.v_now = self.top_speed(env)
            self.next_change = self.lunge_launch
            self._set_speed(env)
            if self.lunge_set:
                w.gait.sprint = 1.0
            c, s = np.cos(self.face_yaw), np.sin(self.face_yaw)
            self._u = np.array([c, s])
            self._x0 = float(d.subtree_com[w.b["pelvis"]][:2] @ self._u)
            self._d05, self._peak1, self._t1m = None, 0.0, None
            self._launch_sum = 0.0

    def _set_speed(self, env):
        self.v_cmd = np.array([self.v_now, 0.0])
        c, s = np.cos(self.face_yaw), np.sin(self.face_yaw)
        self.v_world = np.array([c * self.v_now, s * self.v_now])
        self.cmd_world["vel"] = self.v_cmd
        self.target["vel"] = self.v_world
        n = float(np.linalg.norm(self.v_world))
        if n > 1e-6:
            self.u_cmd = self.v_world / n
        self.still = self.v_target == 0.0 and self.v_now < self.still_below

    def set_progress(self, steps: int):
        super().set_progress(steps)
        self.walk_start_prob = 0.0       # (reset sets it per episode type)

    def allowed_floor(self, env):
        if not self._shikiri:
            return None
        return ShikiriRise.allowed_floor(self, env)

    def perturb(self, env, dt):
        if env.t >= self.next_change:
            if self._lunge:           # the launch is over: keep running, or stop
                if self.rng.random() < self.lunge_stop_share:
                    self.v_target = 0.0
                self.next_change = float("inf")
            else:
                self._new_target(env, self.rng)
        dv = self.v_target - self.v_now
        self.v_now += float(clamp(dv, -self.decel * dt, self.accel * dt))
        self._set_speed(env)
        if self.pushing and self.hands_released:
            Pushes.perturb(self, env, dt)
        Locomotion.perturb(self, env, dt)

    def task_reward(self, env):
        r, done, info = Locomotion.task_reward(self, env)
        w, d = env.me, env.data
        info["speed_cmd"], info["speed_top"] = self.v_now, self.top_speed(env)
        info["sprint"] = float(w.gait.sprint)
        walk_top = w.gait.p.v_fwd * w.k
        if self.v_now > walk_top and self.guide_weight > 0.0:
            o, Rh, _ = w.heading(d)
            have = np.array([(d.site_xpos[w.site[f]] - o) @ Rh for f in ("foot_l", "foot_r")])
            want = w.t_center[2:4] + w.target_offset[2:4]
            err2 = np.sum((have - want) ** 2, axis=1)
            g = float(np.mean(np.exp(-err2 / (2 * self.guide_sigma_run ** 2))))
            self.guide_sum += g
            self.guide_n += 1
            info["run_guide"] = g
            pay = self.guide_weight * self.guide_scale * g
            self.terms["guide"] = pay
            r += pay
        info["run_guide_mean"] = self.guide_sum / max(1, self.guide_n)
        # authority (as step_apart's, docs/experiments.md): does the body follow the gait's run?
        # On steps with the run more than half in, the hips' forward speed over the velocity the
        # gait asks for (its walk command and sprint); a policy can sprint and still run in place
        # on its own foot targets (march v6: the action learned, authority 0)
        self.auth_steps += 1
        g = w.gait
        v_gait = float(g.velocity(g.cmd, w.k)[0])
        if g.run > 0.5 and v_gait > 0.5:
            _, Rh, _ = w.heading(d)
            v_body = float((d.subtree_linvel[w.b["pelvis"]] @ Rh)[0])
            self.auth_sum += float(clamp(v_body / v_gait, -0.5, 1.5))
            self.auth_n += 1
        info["run_share"] = self.auth_n / self.auth_steps
        if self.auth_n:
            info["authority"] = self.auth_sum / self.auth_n
        if self._shikiri:
            info["hands_released"] = float(self.hands_released)
        if self._lunge:
            r += self._lunge_terms(env, info)
        return r, done, info

    def _lunge_terms(self, env, info) -> float:
        """The lunge's launch pay this step (the docstring), and its metrics and success."""
        w, d = env.me, env.data
        v = float(d.subtree_linvel[w.b["pelvis"]][:2] @ self._u)
        x = float(d.subtree_com[w.b["pelvis"]][:2] @ self._u) - self._x0
        t = env.t
        if self._d05 is None and t >= 0.5 - 1e-6:
            self._d05 = x
        if t <= 1.0 + 1e-6:
            self._peak1 = max(self._peak1, v)
        if self._t1m is None and x >= 1.0:
            self._t1m = t
        pay = 0.0
        if t <= self.lunge_launch + 1e-6:
            pay = self.lunge_weight * float(clamp(v / self.froude_speed(env), -0.5, 1.5))
            self._launch_sum += pay
            self.terms["lunge"] = pay
        self._owed = self._owed / self.gamma + pay
        info["lunge_track"] = info.pop("track", 0.0)
        k = w.k
        d05 = x if self._d05 is None else self._d05
        info["lunge_d05"], info["lunge_d05_k"] = d05, d05 / k
        info["lunge_peak1"], info["lunge_peak1_fr"] = self._peak1, self._peak1 / self.froude_speed(env)
        info["lunge_t1m"] = self.lunge_time if self._t1m is None else self._t1m
        info["lunge_pay"] = self._launch_sum
        info["task_ok"] = bool(self._d05 is not None and self._d05 >= self.lunge_dist * k)
        return pay

    def close_shaping(self, env) -> float:
        end = super().close_shaping(env)
        if self._lunge and self._owed:     # a fall: the launch pay back (the docstring)
            back = -self._owed     # (env.step books the whole as "shaping_end")
            self._owed = 0.0
            return end + back
        return end


class GotoFacing(Stage):
    """Walk to a spot and face a given way, getting there and settled soon: a sidestep
    for a near spot, a turn and a walk for a far one, a turning step on the way in.

    Reward (2026-11-18, a minimum-time objective): the main pay is for being settled,
    the hips within ~`settle_sigma` of the spot and the chest facing the asked way, so
    every step not settled is pay missed and arriving sooner is worth more, however it
    gets there. Nothing pays for speed itself (a lurch gains nothing over a brisk walk).
    The spot's pay is beyond gamma 0.99's ~2 s reach from a far start, so a
    potential-based shaping term (Ng, Harada & Russell 1999: gamma Phi(s') - Phi(s),
    which leaves the best policy unchanged) says each step which way is better: Phi
    rises toward the spot and toward the facing. Its potential is bounded
    (exp(-d / `phi_scale`)), so with the small upright pay every step stays positive
    and ending an episode (fall, stall) always costs.

    An episode is a success (task_ok) if it stays up and is settled in the gate's
    sense (within `ok_dist`, chest within `ok_face`) by its deadline, `deadline_base` s
    + start distance / `deadline_speed`, and for at least `hold_share` of the steps from
    then to the end (info "settled_by_deadline", "held").

    Hand-hold: a velocity hint. The velocity-command inputs (C_VEL, which the walking
    rungs followed and goto otherwise leaves 0) ask for a walk at the spot
    (`hh_speed`, slowing within `hh_slow` of it), x hand_hold_level, so the policy
    gets there with the walk it knows and, as the hint fades, has to read the goal
    inputs itself. (Driving the footstep generator from a scripted walk command
    instead, legs held neutral as in walking starts, fell over: the generator alone
    doesn't balance, the walking policies do.)"""
    name = "goto_facing"
    max_time = 20.0
    ok_dist = 0.3                    # m, as the gate's goal_dist
    hh_speed = 0.5                   # m/s (0.35 until 2026-11-18: slower than the success deadline's 0.5)
    hh_slow = 0.5                    # m
    # No progress, no episode: further than ok_dist from the spot and not `stall_gain`
    # m nearer than `stall_window` s ago (after `stall_grace` s) ends it as a failure
    # ("stalled"). The latest policy at 10M steps (2026-11-18) stepped in place: 1.5 m
    # of hip travel over 20 s for no net gain, which a stillness test would miss.
    # Every step pays more than 0 (alive), so the ending costs what the rest would have.
    stall_window = 3.0               # s (2 s with 1 s grace ended 3 in 4 of the 40%-hint episodes at 3 s)
    stall_gain = 0.1                 # m
    stall_grace = 2.0                # s
    # reward: settled (main), shaping, a small upright pay (see the docstring)
    settle_weight = 1.0
    settle_sigma = 0.15              # m: exp(-(d / this)^2)
    face_sigma2 = 0.2                # rad^2: exp(-err^2 / this), ~25 deg to half pay
    # potential: phi_dist x exp(-d / phi_scale) + phi_face x facing. Standing still it
    # costs (1 - gamma) x Phi a step, at most 0.35, under the upright pay (alive + bal +
    # head, 0.4 upright): standing anywhere stays above 0 (at 50 / 10 and alive 0.1, on
    # the spot facing the wrong way paid -0.2 a step, and ending an episode would pay)
    phi_dist = 30.0
    phi_scale = 1.0                  # m
    phi_face = 5.0
    gamma = 0.99                     # the shaping's discount: train.py's PPO gamma
    alive = 0.2
    bal_weight = 0.1
    head_weight = 0.1                # head over the feet side to side (HeadCentre)
    # success: settled (ok_dist, ok_face) by the deadline and held from then on
    ok_face = np.radians(25.0)
    deadline_base = 1.5              # s
    deadline_speed = 0.5             # m/s: a brisk walk
    hold_share = 0.9

    def hint_local(self, env):
        k = self.hand_hold_level()
        if k <= 0.0:
            return None
        g = env.heading_xy(0, [*self.goal, 0.0])[:2]
        dist = float(np.linalg.norm(g))
        if dist <= 0.05:
            return None
        return k * g / dist * self.hh_speed * min(1.0, dist / self.hh_slow)

    def command_obs(self, env, i):
        c = super().command_obs(env, i)
        if i == 0:
            v = self.hint_local(env)
            if v is not None:
                c[C_VEL] = v
        return c

    def reset(self, env, rng):
        env.me.set_pose(env.data, xy=rng.uniform(-0.5, 0.5, 2), yaw=rng.uniform(-np.pi, np.pi),
                        noise=0.04, rng=rng)
        r = rng.uniform(0, 1.6)
        a = rng.uniform(-np.pi, np.pi)
        self.goal = np.array([r * np.cos(a), r * np.sin(a)])
        self.cmd_world = {"goal": self.goal, "face_yaw": rng.uniform(-np.pi, np.pi)}
        self.target = {"at": self.goal, "face_yaw": self.cmd_world["face_yaw"]}
        self._prev_dist = None
        self._dist_sum, self._dist_n = 0.0, 0
        self._dist_hist = collections.deque()
        self.head = HeadCentre()
        self._stalled_now = False
        self._phi = Potential(self.gamma)
        self._d0 = None
        self._settled_by = False
        self._after, self._held = 0, 0

    def stall_level(self, env):
        """_stalled as a clock: the time since the hips were last `stall_gain` m
        further from the spot than now (within the window kept), held back during the
        grace, over `stall_window`. Full when it ends the episode."""
        h = self._dist_hist
        if self._stalled_now:
            return 1.0
        if not h or h[-1] <= self.ok_dist:
            return 0.0
        dist = h[-1]
        k = len(h) - 2
        while k >= 0 and h[k] - dist < self.stall_gain:
            k -= 1
        clock = (len(h) - 2 - k) * env.dt
        clock = min(clock, self._dist_n * env.dt - self.stall_grace)
        return float(np.clip(clock / self.stall_window, 0.0, 1.0))

    def _stalled(self, env, dist: float) -> bool:
        """No `stall_gain` m nearer the spot over the last `stall_window` s while away from it."""
        n = int(round(self.stall_window / env.dt))
        h = self._dist_hist
        h.append(dist)
        if len(h) > n + 1:
            h.popleft()
        if dist <= self.ok_dist or len(h) <= n or self._dist_n * env.dt < self.stall_grace + self.stall_window:
            return False
        return h[0] - dist < self.stall_gain

    def _goal_terms(self, env):
        d = env.data
        w = env.me
        dist = np.linalg.norm(d.xpos[w.b["pelvis"]][:2] - self.goal)
        prog = 0.0 if self._prev_dist is None else (self._prev_dist - dist) / env.dt
        self._prev_dist = dist
        self._dist_sum += float(dist)
        self._dist_n += 1
        return dist, np.clip(prog, -1, 1)

    def _goal_info(self, info, dist):
        info["goal_dist"] = float(dist)
        info["goal_dist_mean"] = self._dist_sum / self._dist_n
        info["task_ok"] = info["goal_dist_mean"] <= self.ok_dist

    def task_reward(self, env):
        d = env.data
        w = env.me
        dist, prog = self._goal_terms(env)
        dist = float(dist)
        chest = d.xmat[w.b["chest"]].reshape(3, 3)[:, 0]
        err = abs(float(_wrap(np.arctan2(chest[1], chest[0]) - self.cmd_world["face_yaw"])))
        face = float(np.exp(-err ** 2 / self.face_sigma2))
        bal, info = balance_reward(env, height_frac=0.85)
        self._goal_info(info, dist)
        head, info["head_lat"] = self.head.step(env)
        settled = float(np.exp(-(dist / self.settle_sigma) ** 2)) * face
        phi = self.phi_dist * float(np.exp(-dist / self.phi_scale)) + self.phi_face * face
        shaping = self._phi.step(env, phi)
        self.terms["settled"] = self.settle_weight * settled
        self.terms["shaping"] = shaping
        self.terms["head_centre"] = self.head_weight * head
        r = (self.alive + self.bal_weight * bal + self.head_weight * head
             + self.settle_weight * settled + shaping)
        # success: settled by the deadline, and held from then on
        if self._d0 is None:
            self._d0 = dist
        t = self._dist_n * env.dt
        deadline = self.deadline_base + self._d0 / self.deadline_speed
        ok_now = dist <= self.ok_dist and err <= self.ok_face
        if t <= deadline and ok_now:
            self._settled_by = True
        if t >= deadline:
            self._after += 1
            self._held += ok_now
        held = self._held / max(1, self._after)
        if self._after:
            # only from the deadline on: the ladder averages an info value over the
            # steps that report it, and a 0 before the deadline would weigh it down
            info["settled_by_deadline"] = float(self._settled_by)
            info["held"] = held
        info["task_ok"] = bool(self._settled_by and held >= self.hold_share)
        stalled = self._stalled(env, float(dist))
        self._stalled_now = stalled
        if stalled:
            info["stalled"] = True
        return r, stalled, info


class GotoGaze(GotoFacing):
    """Walk to a spot looking at a point. Hand-hold: goto_facing's velocity hint,
    and the gaze actions blended toward the point."""
    name = "goto_gaze"
    action_help = {"*": "blend"}     # the gaze, fading with the dial

    def hand_hold_prior(self, env, a):
        from .wrestler import A_GAZE, GAZE_RANGE
        prior = np.full_like(a, np.nan)
        w, d = env.me, env.data
        _, Rh, _ = w.heading(d)
        to = (self.cmd_world["gaze"] - d.site_xpos[w.site["head"]]) @ Rh
        look = np.array([np.arctan2(to[1], to[0]), np.arctan2(to[2], np.hypot(to[0], to[1]))])
        prior[A_GAZE] = np.clip(look / GAZE_RANGE, -1.0, 1.0)
        return prior

    def reset(self, env, rng):
        super().reset(env, rng)
        del self.cmd_world["face_yaw"]
        del self.target["face_yaw"]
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
        self._goal_info(info, dist)
        return 0.2 + 0.3 * prog + 0.3 * np.exp(-dist / 0.3) + 0.2 * gaze + 0.2 * bal, False, info


# ---------------------------------------------------------------------- opponents
_FOUND: dict = {}


def find_policy(stage: str) -> str | None:
    """best.zip of `stage`'s run for the wrestler being trained (env SUMO_WRESTLER,
    set by train.py / ladder.py: runs/<wrestler>_<stage>), else of runs/<stage>;
    None if neither exists (B then stands with a zero action)."""
    from . import run_dirs
    w = os.environ.get("SUMO_WRESTLER")
    key = (w, stage)
    if key not in _FOUND:
        _FOUND[key] = None
        for run in ([f"{w}_{stage}"] if w else []) + [stage]:
            p = os.path.join(run_dirs.path(run), "best.zip")
            if os.path.exists(p):
                _FOUND[key] = p
                break
        if _FOUND[key] is None and not w:
            # a tool that didn't say whose climb it is (watch.py, showcase.py, ...):
            # the newest wrestler's run of that stage, rather than a zero action
            # (B collapses at once without a policy)
            runs = glob.glob(os.path.join(run_dirs.RUNS, f"*_{stage}", "best.zip")) + \
                glob.glob(os.path.join(run_dirs.LIVE, f"*_{stage}", "best.zip"))
            if runs:
                _FOUND[key] = max(runs, key=os.path.getmtime)
                print(f"find_policy: no wrestler set (SUMO_WRESTLER); B uses {_FOUND[key]}", flush=True)
        if _FOUND[key] is None:
            print(f"find_policy: no best.zip for {stage!r} (wrestler {w}); B gets a zero action", flush=True)
    return _FOUND[key]


class OpponentStage(Stage):
    """Bout against wrestler B. B is driven by a frozen policy (or holds still).

    Hand-hold (static_opponent): the pair starts shifted along the line between them,
    B's back to the bales, B's hips `hh_edge` m inside the ring's edge at full
    hand-hold (a start-state curriculum: out first from close, then from further)."""
    name = "static_opponent"
    scene = SceneSpec(2, dohyo=True)
    max_time = 30.0
    ring_out_loses = True
    win_bonus = 10.0
    opponent_fights = False
    hh_edge = 0.5                    # m
    # the rung whose best policy drives B when none is given (--opponent): so a
    # rehearsal worker, which gets no --opponent, still has one (find_policy)
    opponent_stage: str | None = None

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
        path = self.opponent_path or (find_policy(self.opponent_stage) if self.opponent_stage else None)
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
        u = np.array([np.cos(a), np.sin(a)])
        off = sep * u
        shift = self.hand_hold_level() * max(0.0, env.cfg.ring_radius - self.hh_edge - sep) * u
        for w, xy, yaw in ((env.me, shift - off, a), (env.opp, shift + off, a + np.pi)):
            pose, pitch = shikiri_for(w) if self.opponent_fights else (None, 0.0)
            w.set_pose(env.data, pose, xy=xy, yaw=yaw, pitch=pitch, noise=0.04, rng=rng)
        self.cmd_world = {}
        self._prev_edge = None

    def allowed_floor(self, env):
        return env.me.arm_geoms if (self.opponent_fights and env.t < 1.5) else None

    def opponent_command(self, env, i):
        return np.zeros(CMD_DIM)

    def opponent_action(self, env):
        if self._policy is None:
            env.march_apart[1] = 0.0
            return np.zeros(env.action_space.shape)
        return self.drive_b(env, self._policy)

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
        # (no pay for own balance on the fighting rungs, since 2026-11-19: many
        # techniques give it up, and falling second still wins; the outcome prices it)
        _, info = balance_reward(env, height_frac=0.7)
        r = (0.3 * np.clip(prog, -1, 1) + 0.1 * np.tanh(my_edge) - 0.1 * (1 - facing)
             + 0.1 * (1 - op_up))
        self._task_term(r)
        return r + self.posture_terms(env), False, info


class StaticOpponent(OpponentStage):
    name = "static_opponent"
    opponent_stage = "stand_perturbed"     # (when rehearsed: no --opponent there)


def _toward(env, i: int, p_world) -> np.ndarray:
    """Unit xy vector (world) from wrestler i's pelvis to a world point."""
    v = np.asarray(p_world, float)[:2] - env.data.xpos[env.wrestlers[i].b["pelvis"]][:2]
    return v / max(float(np.linalg.norm(v)), 1e-6)


def _face_and_gaze(env, i: int = 0) -> tuple[float, float]:
    """How squarely wrestler i's chest faces the other's pelvis, and how well their
    head looks at the other's head: each 1 on target, falling off."""
    d = env.data
    me, them = env.wrestlers[i], env.wrestlers[1 - i]
    u = _toward(env, i, d.xpos[them.b["pelvis"]])
    chest = d.xmat[me.b["chest"]].reshape(3, 3)[:2, 0]
    ang = np.arctan2(chest[0] * u[1] - chest[1] * u[0], chest @ u)
    face = float(np.exp(-ang ** 2 / 0.2))
    to = d.site_xpos[them.site["head"]] - d.site_xpos[me.site["head"]]
    to /= max(float(np.linalg.norm(to)), 1e-6)
    look = d.xmat[me.b["head"]].reshape(3, 3)[:, 0]
    gaze = float(np.exp(-(1.0 - float(look @ to)) / 0.05))
    return face, gaze


def _gaze_prior(env, a, i: int = 0):
    """The gaze actions that look wrestler i at the other's head (NaN elsewhere)."""
    from .wrestler import A_GAZE, GAZE_RANGE
    prior = np.full_like(a, np.nan)
    w, d = env.wrestlers[i], env.data
    _, Rh, _ = w.heading(d)
    to = (d.site_xpos[env.wrestlers[1 - i].site["head"]] - d.site_xpos[w.site["head"]]) @ Rh
    look = np.array([np.arctan2(to[1], to[0]), np.arctan2(to[2], np.hypot(to[0], to[1]))])
    prior[A_GAZE] = np.clip(look / GAZE_RANGE, -1.0, 1.0)
    return prior


class ShikiriStart:
    """A share of episodes (`shikiri_share`) where A starts in its shikiri crouch
    (stages.shikiri_for: fists just off the clay), `full_shikiri_prob` of them in the
    full pose and the rest `shikiri_alpha` of the way from standing. B always starts
    standing (its policy never learned the fists-down start). As in shikiri_rise, the
    arms may touch the clay until the fists have stayed up for `release_time` s, or
    for `max_hands_down` s at most; after that a hand down is a fall."""
    shikiri_share = 0.0
    full_shikiri_prob = 0.5
    shikiri_alpha = (0.5, 1.0)
    release_time = ShikiriRise.release_time
    max_hands_down = 1.5
    _shikiri = False

    def _draw_shikiri(self, rng) -> bool:
        return bool(rng.random() < float(self.shikiri_share))

    def _start_pose(self, env, rng, xy, yaw, shikiri: bool):
        """Pose A at `xy`, `yaw`: in shikiri (see _draw_shikiri), else standing."""
        w, d = env.me, env.data
        self._shikiri = bool(shikiri)
        self.hands_released = not self._shikiri
        self._hands_off_for = 0.0
        if not self._shikiri:
            w.set_pose(d, xy=xy, yaw=yaw, noise=0.04, rng=rng)
            return
        alpha = 1.0 if rng.random() < self.full_shikiri_prob else rng.uniform(*self.shikiri_alpha)
        q, pitch = shikiri_for(w)
        w.set_pose(d, blend_pose(w, q, alpha), xy=xy, yaw=yaw, pitch=alpha * pitch, noise=0.03, rng=rng)

    def allowed_floor(self, env):
        if not self._shikiri:
            return None
        return ShikiriRise.allowed_floor(self, env)

    def _shikiri_info(self, info: dict):
        info["shikiri_start"] = float(self._shikiri)
        if self._shikiri:
            info["hands_released"] = float(self.hands_released)


class GotoOpponent(ShikiriStart, OpponentStage):
    """Go and get wrestler B: close in and reach them (any contact: chest, hands, a
    step into them); pressing and driving them back pay a little, down or out is a win. B is the harder_perturbed
    policy (blind to A: it braces and steps to save itself, as it learned against
    shoves), standing at a crouch it is told or, in "moving" episodes, walking about
    at up to `move_speed` x the `move` dial m/s, so the target sidesteps and backs
    off. There is no goal input outside the hand-hold: where to go comes from the
    opponent block alone, as in a bout, so what this rung learns carries over. No
    hip-height or gaze command either. (Until 2026-11-18: stand `stand_off` 0.85 m
    off them, with contact force a small cost; this rung is now the clash that
    drills and bouts start from, and the lean on another body they need.)

    Reward per step, all of it >= 0 so falling (fall_penalty) always costs:
    - upright: alive + bal (upright and tall only, balance_reward moving=True: a lean
      puts the centre of mass ahead of the feet) + the centred head (HeadCentre);
    - facing: chest square to them, eyes on their head;
    - contact (`contact_weight`): touching them at all (pair force > `touch_force`)
      x facing; press (`press_weight`): tanh(push / `press_scale` x A's weight) x
      facing, push = A's head/torso/arms/hands on B's head/torso/belt/arms (the
      env's opponent push); drive (`drive_weight`): B's speed away from A along
      the line between them, while touching, up to `drive_speed`;
    - approach: potential-based shaping gamma Phi' - Phi (as goto_facing), Phi =
      `phi_dist` exp(-gap / `phi_scale`), gap = pelvis distance past `touch_dist`;
      an ending (fall, win) pays it back to 0 (sumo/shaping.py; until 2026-11-21 it
      didn't, so ending the episode once close saved ~0.3 a step of standing there).
    B down or out of the ring while A is up is a win: the episode ends with
    `win_bonus` plus the full per-step pay for the rest of it, discounted (what
    staying pressed would have earned), so toppling them is never worse than
    leaning on them. Nothing pays speed or impact itself (no lunging).

    Success (task_ok): A stays up, and either wins or reaches them (touching:
    pair force > `touch_force`) by the deadline (`deadline_base` + starting gap /
    `deadline_speed`). How it meets them (chest, hands, a step onto them) and what
    it does after are not judged: this rung is getting to them; the later ones
    are what to do there. ("pressed", the share of steps after the deadline
    leaning on them with push >= `ok_push` x weight, is still reported.) Until
    2026-11-18 evening success also asked for that leaning in 80% of the steps
    after the deadline with the chest square, and the gate judged "pressed".

    A quarter of the episodes start in shikiri (ShikiriStart), facing them: rise,
    then close in.

    Hand-hold: a closer start, the gaze actions blended toward their head (as
    goto_gaze's), and in a share of episodes equal to the hand-hold level a spot
    `stand_off` m from their pelvis (inside their body: walking to it walks into
    them) in goto_facing's goal input (C_GOAL, following them) with its facing
    command turned to them: the walk to a point it already has, so it closes in
    from the first step. The other episodes get no goal and must find them from the
    opponent block (whose weights start silent: train.py silence_unseen_opponent),
    and as the dial falls those become all of them. Whole episodes with or without,
    never a faded goal, so the policy only sees inputs it knows.

    In replays that spot is the ground target in every episode (goal_spot) and the
    control icon over the head marks the goal episodes (shape_action)."""
    name = "goto_opponent"
    scene = SceneSpec(2, dohyo=True)
    max_time = 15.0
    ring_out_loses = False
    opponent_stage = "harder_perturbed"
    DIALS = {**Stage.DIALS, "move": "move"}
    move = 1.0
    move_speed = 0.3                 # m/s at move = 1
    stand_off = 0.3                  # m, pelvis to pelvis: the hand-hold goal, inside them
    touch_dist = 0.6                 # m, pelvis to pelvis where median bodies meet (probe 2026-11-18: 0.6-0.77)
    touch_force = 20.0               # N, any part on any part: touching (kimarite.NO_CONTACT)
    alive = 0.2
    bal_weight = 0.1
    head_weight = 0.1                # head over the feet side to side (HeadCentre)
    face_weight = 0.15
    gaze_weight = 0.15
    contact_weight = 0.3
    press_weight = 0.3               # (1.0 while success asked for leaning)
    press_scale = 0.15               # x A's weight: press pays tanh(1) there
    drive_weight = 0.3
    drive_speed = 0.3                # m/s of B backing away that pays drive in full
    phi_dist = 30.0
    phi_scale = 1.0                  # m
    gamma = 0.99                     # train.py's PPO gamma
    ok_push = 0.05                   # x A's weight: leaning on them, not brushing ("pressed", reported only)
    deadline_base = 1.5              # s
    deadline_speed = 0.5             # m/s
    start_dist = (1.4, 3.0)          # m, pelvis to pelvis
    hh_dist = (1.0, 1.4)
    _goal_ep = False                 # this episode gets the goal spot (hand-hold)
    b_height = (0.8, 1.0)            # B's asked-for hip height, x standing
    shikiri_share = 0.25

    def episode_types(self):
        return {"still": 0.5, "moving": 0.5}

    def command_obs(self, env, i):
        if i != 0:
            return self.opponent_command(env, i)
        c = np.zeros(CMD_DIM)
        if self._goal_ep:
            # goto_facing's goal and facing commands: the spot in them, them
            c[C_GOAL] = (*env.heading_xy(0, [*self._spot(env), 0.0])[:2], 1.0)
            to = env.heading_xy(0, env.data.xpos[env.opp.b["pelvis"]])[:2]
            c[C_FACE] = (*(to / max(float(np.linalg.norm(to)), 1e-6)), 1.0)
        return c

    def _spot(self, env):
        """The hand-hold goal: `stand_off` m from their pelvis, on my side (inside them)."""
        d = env.data
        return d.xpos[env.opp.b["pelvis"]][:2] + self.stand_off * _toward(env, 1, d.xpos[env.me.b["pelvis"]])

    def goal_spot(self, env):
        """The hand-hold goal spot, in every episode (the replay's ground target); only
        goal episodes are told it, which the control icon shows (shape_action)."""
        return self._spot(env)

    def shape_action(self, env, a):
        """As Stage's (the gaze blend), but the replay's control icon (`steering`)
        says whether this episode gets the goal input: 1 in goal episodes, else 0."""
        a = super().shape_action(env, a)
        self.steering = 1.0 if self._goal_ep else 0.0
        return a

    action_help = {"*": "blend"}     # the gaze toward their head, fading with the dial

    def hand_hold_prior(self, env, a):
        return _gaze_prior(env, a)

    def opponent_command(self, env, i):
        c = np.zeros(CMD_DIM)
        if self._b_vel is not None and np.linalg.norm(self._b_vel) > 1e-6:
            yaw = _yaw_of(env.opp, env.data)
            cy, sy = np.cos(yaw), np.sin(yaw)
            v = self._b_vel
            c[C_VEL] = (cy * v[0] + sy * v[1], -sy * v[0] + cy * v[1])     # world -> B's heading
            ph = 2 * np.pi * env.opp.gait.phase
            c[C_CLOCK] = (np.sin(ph), np.cos(ph))
        return c

    def height_obs(self, env, i):
        return np.array([self._b_h - 1.0, 1.0]) if i == 1 else np.zeros(HEIGHT_OBS)

    def opponent_action(self, env):
        env.opp.height_base = self._b_h
        if self.ep_type == "moving" and env.t >= self._next_turn:
            self._new_b_vel(env)
        return super().opponent_action(env)

    def _new_b_vel(self, env):
        rng = self.rng
        self._next_turn = env.t + rng.uniform(1.5, 3.0)
        if rng.uniform() < 0.25:
            self._b_vel = np.zeros(2)
            return
        bp = env.data.xpos[env.opp.b["pelvis"]][:2]
        a = rng.uniform(-np.pi, np.pi)
        u = np.array([np.cos(a), np.sin(a)])
        if np.linalg.norm(bp) > env.cfg.ring_radius - 0.8 and u @ bp > 0:
            u = -u                                        # not out over the bales
        self._b_vel = u * rng.uniform(0.4, 1.0) * self.move_speed * float(clamp(self.move, 0.0, 1.0))

    def reset(self, env, rng):
        self._maybe_load_opponent(rng)
        self.rng = rng
        self.ep_type = self.draw_type(rng)
        k = self.hand_hold_level()
        r = (1.0 - k) * rng.uniform(*self.start_dist) + k * rng.uniform(*self.hh_dist)
        a = rng.uniform(-np.pi, np.pi)
        u = np.array([np.cos(a), np.sin(a)])
        c = rng.uniform(-0.3, 0.3, 2)
        shikiri = self._draw_shikiri(rng)
        yaw = a + rng.uniform(-0.5, 0.5) if shikiri else rng.uniform(-np.pi, np.pi)   # shikiri faces them, roughly
        self._goal_ep = bool(rng.uniform() < k)        # hand-hold: a goal episode
        self.steering = 1.0 if self._goal_ep else 0.0  # (the reset frame's control icon)
        self._start_pose(env, rng, c - 0.5 * r * u, yaw, shikiri)
        b_yaw = a + np.pi + rng.uniform(-1.0, 1.0) if rng.uniform() < 0.5 else rng.uniform(-np.pi, np.pi)
        env.opp.set_pose(env.data, xy=c + 0.5 * r * u, yaw=b_yaw, noise=0.02, rng=rng)
        self._b_h = float(rng.uniform(*self.b_height))
        self._b_vel = None
        self._next_turn = 0.0 if self.ep_type == "moving" else float("inf")
        self.cmd_world = {}
        self.head = HeadCentre()
        self._phi = Potential(self.gamma)
        self._gap0 = None
        self._touched_by = False
        self._after, self._pressed = 0, 0

    def evaluate(self, env):
        return Stage.evaluate(self, env)

    def _full_pay(self) -> float:
        """The most one step can pay (every term at 1, no shaping)."""
        return (self.alive + self.bal_weight + self.head_weight + self.face_weight + self.gaze_weight
                + self.contact_weight + self.press_weight + self.drive_weight)

    def task_reward(self, env):
        from .kimarite import ARM, HAND, HEAD, MAWASHI, TORSO
        d = env.data
        me, op = env.me, env.opp
        rel = d.xpos[op.b["pelvis"]][:2] - d.xpos[me.b["pelvis"]][:2]
        dist = float(np.linalg.norm(rel))
        u = rel / max(dist, 1e-6)
        gap = max(0.0, dist - self.touch_dist)
        face, gaze = _face_and_gaze(env)
        bal, info = balance_reward(env, height_frac=0.8, moving=True)
        head, info["head_lat"] = self.head.step(env)      # as goto_facing (HeadCentre)
        fr = env.finish.frames[-1] if env.finish is not None and env.finish.frames else None
        weight = me.body.mass * 9.81
        total = push = 0.0
        if fr is not None:
            pair = fr["pair"]                            # rows: A's parts
            total = float(pair.sum())
            push = float(pair[[HEAD, TORSO, ARM, HAND]][:, [HEAD, TORSO, MAWASHI, ARM]].sum())
        touching = total > self.touch_force
        contact = float(touching) * face
        press = float(np.tanh(push / (self.press_scale * weight))) * face
        back = float(d.subtree_linvel[op.b["pelvis"]][:2] @ u)     # B moving away from A
        drive = float(touching) * float(np.clip(back / self.drive_speed, 0.0, 1.0))
        phi = self.phi_dist * float(np.exp(-gap / self.phi_scale))
        shaping = self._phi.step(env, phi)
        t = self.terms
        t["contact"] = self.contact_weight * contact
        t["press"] = self.press_weight * press
        t["drive"] = self.drive_weight * drive
        t["head_centre"], t["shaping"] = self.head_weight * head, shaping
        r = (self.alive + self.bal_weight * bal + self.head_weight * head + self.face_weight * face
             + self.gaze_weight * gaze + t["contact"] + t["press"] + t["drive"] + shaping)

        # success: touching them by the deadline; or a win
        if self._gap0 is None:
            self._gap0 = gap
        deadline = self.deadline_base + self._gap0 / self.deadline_speed
        leaning = push >= self.ok_push * weight
        if env.t <= deadline and touching:
            self._touched_by = True
        if env.t >= deadline:
            self._after += 1
            self._pressed += leaning
        info.update(gap=gap, push=push / weight, face=face, gaze=gaze)
        if self._after:
            info["touched_by_deadline"] = float(self._touched_by)
            info["pressed"] = self._pressed / self._after
        info["task_ok"] = bool(self._touched_by)
        self._shikiri_info(info)

        # B down or out (A is up: Stage.evaluate checked first): a win, paid as staying pressed
        if env.fell(1) or env.events["out_of_ring"][1]:
            n = max(0, int(round((self.max_time - env.t) / env.dt)))
            bonus = self.win_bonus + self._full_pay() * (1.0 - self.gamma ** n) / (1.0 - self.gamma)
            t["win"] = bonus
            info.update(win=True, task_ok=True)
            return float(r + bonus), True, info
        return float(r), False, info


class Drills(ShikiriStart, OpponentStage):
    """Strategy drills (docs/strategies.md): the episode's strategy slot is the
    strategy code `z` (Stage.strategy_obs; all zero in "own" episodes: "your call"),
    and the win has to come from that slot's play: a finish (kimarite.classify) in
    its group (strategies.FINISHES; strike: also enough of their stamina taken by
    open-hand blows; push: also the hands doing the pushing, `PUSH_HAND` x my weight
    on their trunk / head over the last `PUSH_WINDOW` s, or a shove of `PUSH_SHOVE` x my
    weight before they tipped (strategies.SlotTracker.shove); dodge: any finish of theirs,
    their own step-out or fall included, once they have passed me). Any other finish of theirs ends the episode with nothing won;
    falling, stepping out or a punch foul loses `win_bonus` and the rest of the episode's
    stay pay (`_stay_pay`, discounted: what standing on them would have earned). Per step: the slot's
    shaping (strategies.SlotTracker) x the `style` dial, plus progress (them toward
    the edge; for pull, them tipping toward me), hands on them (`hand_*`: each hand
    shaped toward its spot on them, paid a step per hand on them), facing. Nothing
    pays own balance (since 2026-11-19): losing it costs only if it loses the bout.

    B is the stand_perturbed policy (blind to A: it stands, keeps its balance and
    steps to save itself, as it learned against shoves), or in `advance_share` of
    episodes (a dial) goto_opponent's (it walks at A and leans in, as a real
    opponent comes on: the forward weight pull needs, and a push must meet), at
    `strength` x its muscles. In dodge episodes (rung `drills_advanced`) B charges: a walking
    rung's policy (`charge_stage`) told to walk a fixed world direction, toward A at
    the start and never re-aimed (goto_opponent's would follow A's dodge), at
    `charge_speed`, from `charge_dist` apart so it is up to speed when it arrives. A
    sidestep lets it carry on and step out; touching it is not penalized (a nudge as
    it passes helps). dodge's progress is B carrying on along its line once past A.

    Endings: a win that fits the slot pays `win_bonus` plus the most the rest of
    the episode could have paid (`_full_pay` per step, discounted), so finishing is
    never worse than staying in contact (before 2026-11-19 a win paid only
    `win_bonus` and ended a stream of ~0.4 a step worth ~35 at gamma 0.99: the
    policy learned to lean on them until time ran out). Any other finish of theirs
    pays the rest of the episode at `_stay_pay` (standing on them, facing, no
    style or progress) x `off_slot_rest`: neither a prize nor a loss (drills_advanced: nothing
    more, but in push and own).
    Starts face to face, `far_dist` apart (pelvis to pelvis), or in `shikiri_share`
    of episodes (a dial) with A in shikiri at a bout's spacing (`shikiri_dist`, as
    OpponentStage places a bout's pair), B standing (ShikiriStart).

    Dials: `strength` (B's muscles, weak -> full), `style` (the shaping, high -> its
    floor, never 0: with it gone, slots collapse back to one answer), the hand-hold
    (a closer start, the pair shifted toward the bales behind B; every slot: in a hand-hold
    share of episodes, the slot played all the way (`_helped`: hands onto their spots once
    near, holding only there, and the slot's play: push's press, strike's thrusts, lift's
    lift, the walk-in, pull's step back then let go and aside); and B advancing in at least
    that share of pull episodes, and always while `pull_advance` is 1; dodge: B's charge aimed `hh_aim`
    m beside A at full hand-hold, from `hh_charge_dist` and already moving, A's back near its
    bales, nothing on A). Episode types are the slots (and "own"), so the
    teacher and the per-type difficulty follow each slot on its own."""
    name = "drills_simple"
    max_time = 20.0
    opponent_stage = "stand_perturbed"
    slots = ("push", "pull")
    own_share = 0.2
    DIALS = {**Stage.DIALS, "strength": "strength", "style": "style", "shikiri": "shikiri_share",
             "advance": "advance_share", "pull_advance": "pull_advance", "grip": "grip",
             "still_press": "still_press", "dodge_touch": "dodge_touch"}
    strength = 1.0
    # A's holding force (Wrestler.grip_scale): holds slip at this share of their cap, so the
    # pull of holding on (which the full arm help brings: probe 2026-11-19) comes in by dial
    grip = 1.0
    # head cost on sustained jitter only (Stage.head_window). Probe 2026-11-19: the per-step
    # cost took -5 to -6.7/s (as much as hands on paid, +2 to +8.4/s), and drills_simple's
    # best then jittered all through (per-step cost averaging 1.0-1.3, standing or falling,
    # 90th percentile 2.3-4); the allowance is a calm head's (~0.5), so that still costs
    head_window = 1.5
    head_allow = 0.5
    style = 0.3
    shikiri_share = 0.4
    advance_stage = "goto_opponent"  # B's policy in advancing episodes (find_policy)
    advance_share = 0.5
    # pull episodes: at least this share with B advancing (dial "pull_advance"). 1 in
    # drills_simple: pull is pulling the one who comes on; pulling a standing B (reach,
    # grip, yank them over) is rung drills_advanced's (its ladder dial 1 -> 0.5, and `pull_yank`)
    pull_advance = 1.0
    # hands on them (every slot; since 2026-11-19): each hand's spot on B (`_hand_spots`:
    # their chest, or mawashi (`spot_parts`), pull on their shoulders, `hand_spread` m either side), paid
    # by potential shaping (gamma Phi' - Phi, Phi = `hand_phi` x exp(-dist / `hand_scale`)
    # per hand) and `hand_on` a step per hand touching or gripping them; the hand-hold
    # blends the hand target actions toward the spots within `hand_help_dist`
    hand_spread = 0.15               # m, each hand's spot either side of B's midline (A's left / right)
    hand_phi = 2.0
    hand_scale = 0.3                 # m
    hand_on = 0.1                    # per hand, a step
    hand_help_dist = 1.2             # m, pelvis to pelvis: the hand-hold's arm help starts
    hand_help = 1.0                  # the arm help's share at full hand-hold. Probe 2026-11-19 with the
                                     # spots at B's chest body origin (~0.2 m inside them): all the way,
                                     # hands on 0.49 of steps but A fell in 8 of 12; 0.5, 0.28 and 1 fall;
                                     # none, 0.15. Short of 1 the hands fall back as B nears (the blend
                                     # stops a share of the gap short), so the spots are now on B's surface
    # The slot's help is all or nothing per episode: on in a hand-hold share of episodes
    # (`_helped`, drawn at reset), off in the rest; on, it plays the slot all the way:
    # the arm help (hands onto their spots, the press, effort) and the slot's hint
    # (hint_local). Probe 2026-11-19, push at the ladder's hand-hold 0.72 blended part way:
    # hands 0.53 m from their spots, touching 4% of near steps, 0 wins in 12; all the way,
    # 46%, 12 of 12. The rest of the hand-hold (closer start, room behind, B slower in
    # dodge) still fades with the dial
    _helped = False
    # per slot, B's collider the hands are sent to (`_hand_spots`, also the hands-on
    # shaping's), and while the arm help guides them the only one they may hold
    # (Wrestler.grip_allow: a hand meeting the mawashi on its way to the chest held on
    # there, a belt finish, not push's). strike strikes with open hands: holds nothing.
    # dodge gets no arm help (it dodges); nor, since 2026-11-22, push and "own" (episode types,
    # `no_arm_help_types`): the policy had learnt them, and the help only made them fall more
    # (best.zip seeds 5000-5047: push helped 37/48 wins, unhelped 36/48, falls 10 vs 4; own
    # helped 36/48, unhelped 40/48, falls 12 vs 7). Their helped episodes keep the rest (push's
    # walk hint, the nearer start)
    spot_parts = {"belt": "mawashi", "lift": "mawashi"}   # else "chest" (pull: on top of it)
    no_grip_slots = ("strike",)    # (and pull in pull_mode "slap": open hands)
    no_arm_help_types = ("dodge", "push", "own")
    # the sticky belt (`snap_types`, rung drills_advanced's belt): in every episode of those
    # types a closing hand of mine within `belt_snap` x the hand-hold (0..1) m of their mawashi
    # latches onto it, a hold on their flesh there moves to it, and (`belt_hold`) a hold on it
    # tears only that much further out than a belt hold's own reach (Wrestler.grip_snap). A
    # world help, not on the action: the wins are the policy's own reach and grip. Gone at
    # hand-hold 0. Probes at full hand-hold (20M snapshot, docs/hand_holds.md): 0.09 m without
    # `belt_hold` won 47/64 (seeds 7000-): 6 of its 17 losses held the belt 0.2-0.3 s and tore
    # off; with it 55/64, 0.15 m 60/64, 0.2 m 61/64; fresh seeds 8000-8127: 0.15 m 117/128,
    # 0.2 m 124/128 (A fell 3). Holding nothing but the belt (no flesh holds) did worse: 42/64
    snap_types: tuple = ()
    belt_snap = 0.2                  # m at full hand-hold
    belt_hold = 1
    hand_press = 0.02                # m, the spots this far into B's surface (a light touch)
    hand_reach = 1.0                 # the spots held within this share of each hand target's range
    # the arm help gives way as B closes in: its spots stepped back toward A by `hand_yield`
    # s x B's speed toward A (B's centre of mass, m/s; A's own walk in left out; negative, B pulling away,
    # leads them after B), held within `hand_yield_max` m. A still B: hands all the way on
    hand_yield = 0.0                 # s (off: probe 2026-11-19, 0.5 / 1.0 changed nothing; the falls
                                     # with B advancing are A backing off, not B loading the arms)
    hand_yield_max = (-0.1, 0.3)     # m (lead, give)
    # the arm help pushes, in `press_slots`: while a hand is on them its spots sink into B
    # by `_press` m, which climbs (`press_rate` m/s at full shortfall, up to `press_max`)
    # until my hands + forearms push `push_goal` x my weight (the kimarite tracker's
    # "push", what push's win and shaping read), and eases off as my own capture point goes
    # behind the middle of my feet (away from B: the push sending me back), from
    # `press_back` (0, 1) m: none at the first, the goal gone at the second; the arms'
    # effort rises with it (a deep target on a slack arm barely pushes). Touching alone
    # pushed ~2% of my weight, short of `PUSH_HAND` (15%) for a push win
    # the arms' effort while the arm help guides them (every slot). Probe 2026-11-19
    # (drills_simple best, push): the policy's own ~0.1 left the hands 23-37 cm under
    # their chest spots, on B's hands, forearm and mawashi; full effort, 2-15 cm
    hand_effort = 0.6
    press_slots = ("push",)
    # and the legs follow (hint_local): pushing alone, B gave way after the first shove
    # (18% of my weight) and contact broke with my arms at full reach. Also belt / lift
    # once a hand holds their mawashi (yorikiri: walk them out on the belt), and strike
    push_walk = 0.4                  # m/s at full balance (press_level)
    push_walk_keep = 1.0             # s after they last touched me
    walk_slots = ("push", "strike", "belt", "lift")
    # strike: the hands thrust in turn, each spot sunk `thrust_depth` m into them for
    # half of each `thrust_hz` cycle (antiphase), `thrust_back` m short the other half, open handed (grip action at -1) and
    # at full effort, so each thrust is a strike (strikes.StrikeTracker: a force spike)
    # 3 since 2026-11-23 (scripts/strike_lab.py, help forced, 60 starts each, B standing, reload 0.3):
    # at the hand-hold's start (difficulty 0) 52 wins against 2 Hz's 44 (10 seeds won only at 3 Hz,
    # 2 only at 2 Hz): the weakened B fell to the first contact before a 300 N blow at 2 Hz; at the
    # gate's dials 50 against 52
    # The beat runs on episode time, so A sees it: its own input, env.BEAT_OBS (beat_obs, since
    # 2026-11-23; docs/hand_holds.md rule 4). In A's gait clock input (C_CLOCK) it failed (strike_lab,
    # 20M snapshot, same 60 starts): gate 37 wins and 18 A falls against 55 and 3, d0 48 against 56:
    # the policy reads that input as its stride clock (crouch_walk's gait) and stepped to it.
    thrust_hz = 3.0
    # strike's spots (`_hand_spots`, the help's and the hands-on shaping's): raised `strike_up` x
    # their chest capsule's radius, `strike_spread` m either side of their midline (None: hand_spread).
    # strike_lab 2026-11-23: at the chest's middle ~a quarter of the blows over 300 N landed on B's
    # arms (upper arms, forearms), which a strike win doesn't count. Raising (0.4, 0.8) or narrowing
    # (0.07 m) didn't help: 49-52 wins in 60 against 54-55 at the gate's dials, 50-55 against 56 at
    # the hand-hold's start, and still 23-29 hard blows on the arms against 33 (B's arms cover it all)
    strike_up = 0.0
    strike_spread = None
    thrust_depth = 0.3               # m into them on the thrust
    # m short of their surface between thrusts (room to gather speed). 0.3 since 2026-11-23
    # (scripts/strike_lab.py, help forced, gate dials, 30 starts each, B standing / arms slack):
    # 20 / 27 wins against 0.15's 18 / 24, the share of open blows over 300 N 56 / 61% against 44 / 48%
    thrust_back = 0.3
    # `thrust_mode` "clock" (above: the phase is episode time, which no input shows, so imitating
    # it can learn only the average, a steady press) or "state" (scripts/strike_lab.py): each
    # hand reloads (spot `thrust_back` m short of their surface) until it is that far back
    # (within `thrust_tol`), then drives (spot `thrust_depth` m into them) until it touches
    # them or has gone `thrust_drive_max` s, then reloads; a hand drives only while the other
    # one isn't (`thrust_alternate`). Each switch reads the hand's place relative to them and
    # its touch, both inputs, so the target is a function of what the policy sees (rule 4,
    # docs/hand_holds.md); the timeouts only unstick a hand that can't get there.
    # strike_lab 2026-11-23 (snapshot runs/snap_da_20M, gate dials, help forced, eval bodies, paired
    # starts): no "state" setting matched the clock: reload 0.1-0.3 m, depth 0.15-0.45 m, walk
    # 0-0.8 m/s, follow-through 0.1-0.6 m/s all 8-20 wins in 60 against the clock's 27 (clock-only
    # wins 11-14 seeds, state-only 2-4). What decides a helped strike is the start: B advancing,
    # A topples forward into it (clock 5/30 wins), B standing, 22/30. So "clock" stays
    thrust_mode = "clock"
    thrust_tol = 0.03                # m
    thrust_drive_max = 0.5           # s
    thrust_reload_max = 0.6          # s
    thrust_alternate = True
    strike_walk = None               # m/s, strike's walk in while striking (None: push_walk)
    # "state": a hand starts a drive only while my capture point is at most `thrust_cp` m ahead of
    # the middle of my feet toward them (None: always). strike_lab 2026-11-23 (balance set): 0.1,
    # 0 and -0.05 all cost blows and wins and A fell as often, so off
    thrust_cp = None
    _cp_ahead = 0.0
    # "state": a touching hand drives on until it stops going in (under `thrust_stall` m/s: the
    # follow-through, as the clock's half cycle pressed on); None: back on the first touch.
    # strike_lab 2026-11-23: back on touch lost to the clock 2 / 13 in 90 paired starts
    thrust_stall = 0.2
    _thrust = None                   # per hand: [driving, since, last position]
    # lift, lift_lab's plan (scripts/lift_lab.py; its best plans carried 0.3-1 of B's
    # weight; the arms alone, 0.29 at their peak and no lift win in 12): the hands on the
    # belt's sides (`lift_spread` of its half length); once both hold, the hips sink
    # (A_HEIGHT `lift_sink`) for `lift_gather` s, then over `lift_time` s the hands rise
    # `lift_up` m and come `lift_in` m toward me, the hips rise to `lift_height` and the
    # pelvis tilts back (A_PELVIS `lift_pitch`). The walk-in only once carrying
    # `lift_walk` of their weight (before that it made yoritaoshi)
    lift_spread = 0.8
    lift_sink = -0.9
    lift_gather = 0.6                # s
    lift_time = 0.8                  # s
    lift_up = 0.3                    # m
    lift_in = 0.25                   # m
    lift_height = 0.6
    lift_pitch = -0.5
    lift_walk = 0.5
    _lift_t0 = None
    # pull, a slap-down (hatakikomi): from contact the hands, open, press down on top of
    # their shoulders (`_hand_spots`: the chest capsule's top, `pull_over` m past its axis
    # toward their back, sunk `pull_sink` m) at full effort, while the legs step back at
    # `hh_speed` (not x my balance: stepping back is what catches me falling back).
    # Probe 2026-11-19 (drills_simple latest, advancing B, full help): 4 pull wins and 26
    # falls in 48 (unhelped: 1 win, 3 falls, the rest pushing B over: oshitaoshi). Until
    # then the hands held their mawashi, A backed off x balance then let go and stepped
    # aside: 0 wins, 11-12 falls in 12. Tried and dropped: stepping aside too (0.1-0.6
    # m/s: more falls), capping the step back at 0.3-1 m, slapping only once they lean
    # in, softer arms, other slap spots
    pull_over = 0.05                 # m
    pull_sink = 0.2                  # m
    # pull_mode "pull" (since 2026-11-19; "slap" is the slap-down above): a pull-down to the side.
    # The hands, closed, go onto the front-top of their shoulders (`_hand_spots`: the chest
    # capsule's front surface raised `pull_up` x its radius) at `hand_effort`, holding only their
    # chest or upper arms (`_pull_geoms`). Once a hand holds (`_pull_t0`), with B coming on: A
    # strafes away from the side B is on (`_pull_side`, B's pelvis left / right of my heading,
    # drawn at random within `pull_centre` m) at `pull_strafe` m/s and back at `pull_back`, turns
    # `pull_turn` rad toward B's side (C_FACE: the arms swing them across me; negative turns away),
    # and over `pull_time` s the hands pull `pull_down` m down, `pull_in` m toward me and
    # `pull_across` m toward B's side, at full effort: they come on past where I was and go down.
    # Before the pull, from contact, the legs give ground at `pull_back` (a zero hint left the
    # policy's push charge on: A drove B backward over the ring in 11 of 12). Probe 2026-11-19
    # (latest.zip, full help, 12 seeds each): these values 6 wins (hatakikomi / hikiotoshi), 6 A
    # falls (B comes on chest to chest and bears A down); strafe 0.3: 4, 0.55: 4, 0.7: 3; turning
    # away instead of toward ~ the same; shifted toward B's bales (`pull_centred` off): 3 wins, 6 falls
    pull_mode = "pull"
    pull_up = 0.6
    pull_centre = 0.05               # m
    pull_strafe = 0.2                # m/s
    pull_back = 0.3                  # m/s
    pull_turn = 0.4                  # rad
    pull_time = 0.5                  # s
    pull_down = 0.35                 # m
    pull_in = 0.0                    # m (0.25 pulled them onto me)
    pull_across = 0.35               # m
    pull_come = 0.2                  # m/s
    pull_centred = True              # hand-hold starts in the middle (not shifted toward B's bales)
    pull_room = 0.0                  # m, pull starts shifted this far toward B: more room behind A (probe knob, 0 off)
    # Probe 2026-11-23 (13:25 snapshot, gate dials, unhelped pull, seeds 9000-9095): base 25/96 wins;
    # pull_room 0.6 40 (p 0.011); oracle "hold" -0.15 33 (p 0.12), 0 38 (p 0.011); oracle "arms" (the
    # help's arms carried out, perfect imitation) 66 (p < 0.001), and with the pull started sooner
    # (pull_give 0.1, pull_come 0.1) 66 again: the arms are the gap, not the timing
    pull_give = 0.5                  # s
    pull_hold_only = True            # strafe / turn only while holding them
    pull_back_time = float("inf")    # s after the pull starts that A keeps stepping back (shorter: worse,
                                     # probe 2026-11-20: 0.6 s 17% wins, 0.3 s 9%, against 34%)
    # helped pull's B (`pull_charge_speed` > 0): the charging walker (`charge_stage`) told to
    # walk at me at that speed, re-aimed each step, in place of goto_opponent's advance (which
    # came on at ~0.3 m/s with its weight back: A had to retreat the ring's radius)
    pull_charge_speed = 0.0          # m/s (0: off)
    pull_overcommit = 0.4            # helped pull: B's muscles drop by this once over its toes (_overcommit).
                                     # Probe 2026-11-20 (snapshot 1120_0001, hips 0.85, 128 fresh seeds 2128-2255):
                                     # 0 41% wins / 58 A falls, 0.2 65% / 25, 0.3 65% / 15, 0.4 72% / 8 (+30%,
                                     # McNemar p < 0.001); seeds 2000-2127: 0.3 76%, 0.5 73% / 1, 0.7 55% (B then
                                     # folds on its own: 27 koshikudake). Oshi with its help on: 77% over both sets
    overcommit_cp = 0.1              # m, B's capture point past the middle of its feet toward me
    _overcommitted = False
    _weak_now = False                # B weakened this step (for the replay's "drill_help" rows)
    _beat = None                     # helped strike this step: (drive (2,), the hands' spots before the thrust (2, 3))
    _charge_rec = None               # dodge: (B's start, its line, A's start, the aim's offset beside A), world xy
    pull_charge_height = 1.0
    _charge_track = False
    # pull's dummy, the same helped or not (`overcommit_always`, since 2026-11-22): in every
    # pull episode B weakens as above once a hand of mine has been on them (touching or
    # holding; `_on_t0`) and their weight goes over their toes. Off: helped episodes only, from
    # the help's pull (`_pull_t0`), and helped and unhelped pull faced different opponents.
    # Probe 2026-11-22 (drills_simple latest, gate dials, help forced, seeds 5000-5047): the help
    # wins 29/48 against it, 2/48 against B never weakened (A fell in 35); unhelped with it on
    # in both 3/48 (old: 1/48), mostly pushing B over (oshitaoshi 19): the policy's gap
    overcommit_always = True
    _on_t0 = None
    # the help answers B's motion (`pull_by_motion`, since 2026-11-22): from contact it
    # gives ground at `pull_back` only while B comes on (`_b_coming`), else holds still; the
    # pull, once started, is "strafe" (as above: step back and aside, turn, pull across) if B
    # was coming on then, else "back": walk straight back at `still_back` m/s, the hands
    # pulling `still_pull_down` m down and `still_pull_in` m toward me (a still B pulled
    # over its toes). Off: always "strafe". Probe 2026-11-22 (as above): on 29/48, off 25/48
    # (+4 / -0 seeds, McNemar p 0.125)
    pull_by_motion = True
    still_back = 0.4                 # m/s
    # (tried 2026-11-22: a walk hint slowing A to 0.1-0.2 m/s from 1.4-1.8 m out before
    # contact with a standing B: the policy's walk-in still reached 1.1 m/s and drove B
    # back ~1 m and over, 0 of 48 pull wins either way)
    still_start = 0.0                # m, pelvis to pelvis: "pull_still" starts this far apart (0: as any)
    # pull_still's help, a brake cue (since 2026-11-23; help_mode "cues": the policy answers it its own
    # way, self-distilled): within `still_brake_dist` m (pelvis to pelvis) before contact the walk
    # hint says back at `still_brake` m/s, so A arrives at arm's length instead of falling onto B;
    # from first touch, back at `still_back`. 0: off (the pull machinery's hints, which a standing B
    # never set going: hand_hold_prior skips `no_arm_help_types`). The policy walks by its lean, not
    # its walk command: forcing the command (probe oracle=walk) left A closing at 0.67 m/s as with no
    # help; the cue in the inputs slowed it to 0.51 and cut B knocked over from 18 to 7 of 24, and in
    # 8 more B was drawn over its toes and folded forward (then judged tsukite: kimarite TOUCH_PEAK).
    # Probe 2026-11-23 (snap of latest at 20M, gate dials, seeds 6000-6023, help forced)
    still_brake = 0.3                # m/s
    # pull_still's B leaning in (dial "still_press", since 2026-11-23): in this share of pull_still
    # episodes B stands (stand_perturbed) until we first touch, then presses back into me with
    # advance_stage's policy (goto_opponent: it leans and walks in), the forward weight a pull
    # needs. A standing balance policy never commits forward: pulled, it leans back, and
    # falls away from me when the hold goes (pull_still probes 2026-11-23, brake cue on: 14 of 24
    # down backward at 0.9-1.7 m/s, A's push 0 N in 10 of them; 0-1 pull wins). The same B
    # helped or not (docs/hand_holds.md rule 3); the ladder tapers the share with pull_still's
    # own difficulty
    still_press = 0.0
    _pressing_b = False
    still_brake_dist = 1.0           # m
    # after first touch: "back" (walk back at still_back), or "pull": walk back until B comes on, then
    # pull's cues (the strafing pull and its turn, hand_hold_prior's state run for pull_still too)
    # Probe 2026-11-23 (20M snapshot, B always pressing, help forced): the cue as is won 30 of 48 at the
    # gate's dials, 41 of 48 (85%) at the rung's training dials (B at 0.8 strength, nearer start); "pull"
    # 15 of 24 (as is: 15), with help_mode "full" (pull's scripted gripping pull-down) 21 of 48: its
    # reaching arms shove B away. still_back 0.25 / 0.6: 14 / 12 of 24; still_brake_dist 0.85 / 1.2:
    # 15 / 17; pull_overcommit 0.5: 15 (all within the 24-seed noise)
    still_after = "back"
    still_pull_down = 0.2            # m
    still_pull_in = 0.3              # m
    _pull_kind = None
    # DAgger labels (Stage.label_types): unhelped pull steps run the help's script without
    # acting on it (its state is read only in helped episodes, but for the pull side's coin,
    # `_label_rng`, kept off the episode's stream) and leave its arms as a label. Since
    # 2026-11-22: helped pull imitated to within ~0.3-0.4 noise stds, unhelped pull still 3/48
    label_types = ("pull",)
    # of label_types: labelled on every step, helped or not, and never carried out (belt: its
    # help is the sticky belt, a world help; the arm script only labels), the grip label closed
    # only within `label_grip_near` m of their mawashi (`_belt_label_grip`)
    label_only_types: tuple = ()
    label_grip_near = 0.05           # m
    _label_rng = None
    pull_height = 0.85               # hip height (x standing) asked of A in a helped pull (1: off). Probe 2026-11-20
                                     # (snapshot 1120_0001, seeds 2000-2127): 1.0 38% wins / 64 falls in 128,
                                     # 0.85 50% / 49 (+12%, McNemar p 0.048; 41% on fresh seeds: some was the
                                     # pick's luck), 0.875 / 0.825 39%, 0.8 28% / 78; with pull_overcommit 0.3,
                                     # fresh seeds: 1.0 57%, 0.85 65%. 0.85 with a
                                     # harder pull (pull_down 0.5 over 0.3 s) 38%; the help's falls are a race
                                     # (A walking back under B's weight until one goes down), A follows the hint
                                     # (94% of its speed in falls), and less retreat loses wins to push finishes
    # the sidestep as they come in (before contact, within `pull_near` m, them closing at
    # `pull_come` or more): `pull_pre_side` m/s off their line; `pull_give_side` m/s sideways
    # while giving ground after contact too (both away from the side they're on)
    pull_near = 1.2                  # m, pelvis to pelvis
    pull_pre_side = 0.0
    pull_give_side = 0.0
    pull_lean = 0.3                  # x my weight on my upper body from theirs: no strafe / turn
    # balance first (`_update_recover`): the help stands aside while my capture point is off
    # my feet, until it has been back for `recover_hold` s. Off: probe 2026-11-19 (latest.zip,
    # 16 seeds, help on): pull off 9 wins / 6 A falls, on at recover_cp 0.05 7 / 4 (+5 push
    # finishes: the policy's own arms push), 0.15 or 0.3 6 / 7; push off 12 / 2, on 9-11 / 1-2
    # (more wins lost to no hand push). At 0.05 it fired in every episode (walking and pushing
    # put the capture point ahead of the feet); looser, it fires once A is already going
    recover = False
    recover_cp = 0.05                # m outside the feet
    recover_foot = 0.12              # m: the feet's half width / length round the segment between them
    recover_hold = 0.25              # s
    _recovering = False
    _steady_t = None
    _recover_n = 0
    pull_edge = 0.7                  # m: this near the bales the hint walks no further out
    # the edge pivot (pull; `edge_pivot` m, 0 off): with my pelvis that near the bales and them on
    # me, the walk hint goes along the bales at `edge_strafe` m/s (the way the pull's strafe goes,
    # away from their side) and the facing cue turns `edge_turn` rad toward their side, holding
    # or not: their charge carries them past me instead of me out. Probe 2026-11-23 (13:25
    # snapshot, gate dials, unhelped, seeds 9000-9047): 32 of 48 pull episodes lost, 29 of them
    # after A's pelvis came within 0.6 m of the bales (24 a foot out), still backing out at
    # 0.5-1 m/s; 4 of the 36 that got that near won. A's own walk command there: back (-0.4) on
    # 95-99% of steps, |left| 0.03, |turn| 0.09; B follows at A's speed. Tried (same snapshot,
    # seeds 9000-9095, 96 each): as a cue in helped episodes (help_mode "cues") 26 vs 28 wins, the
    # policy ignored it (its walk and turn unchanged); carried out unhelped (oracle "edge", perfect
    # imitation) 0.6 m 30, 0.9 m at 0.6 m/s 31, always while touching 31, against 25 (p 0.11-0.24):
    # B's weight still carried A out at ~0.5 m/s. Left off: worth ~5 points at best
    edge_pivot = 0.0
    edge_strafe = 0.4                # m/s
    edge_turn = 1.0                  # rad
    _pull_t0 = None
    _hold_t0 = None
    _pull_side = 0.0                 # +1: B on my left (pulled down on my left, me stepping right)
    # dodge (helped, `dodge_hint` on): step aside at `side_speed` once B is within `dodge_near` m,
    # coming on. Off since 2026-11-23 (see `hh_aim`): the hint changed nothing, earlier or faster ones toppled A
    dodge_hint = False
    dodge_near = 1.6
    side_speed = 0.4                 # m/s
    push_goal = 0.6                  # x my weight (strategies.PUSH_FORCE: push's shaping pays in full)
    press_rate = 0.5                 # m/s
    press_max = 0.2                  # m into B
    press_back = (0.0, 0.1)          # m, my capture point behind the middle of my feet
    _press = 0.0
    press_level = 1.0                # this step's balance share of push_goal (1: pushing in full)
    # pull's yank (strategies.SlotTracker._yank: my grips pulling them toward me),
    # weight <= 1. 0 here: drills_simple's pull shaping is pull + off feet alone
    pull_yank = 0.0
    gamma = 0.99                   # train.py's PPO gamma (the win's pay for the rest)
    shape_max = 1.5                  # the most a slot's shaping pays a step (push 1; pull's potential pays its
                                     # changes, not a rate, plus the yank's <= 1)
    # a finish of theirs that doesn't fit the slot: the rest of the episode at `_stay_pay` x this
    # (types in `off_slot_kept` always 1). 1 here: neither prize nor loss. drills_advanced: 0
    off_slot_rest = 1.0
    # the per-step standing pay (alive 0.1, face 0.1, the low stance's) only once A has first touched B
    # (any drill but dodge, since 2026-11-23). Before it, a standoff out-earned trying: pull_still probe
    # (latest at 25M, seeds 6000-6023) had 2-3 of 24 never reaching B, 2-3 more holding to time up,
    # discounted return ~17-29 standing off vs ~45 a win and ~0-15 an attempt that knocked B over
    # (off-slot, paid 0), with ~35% of attempts winning. Until touch only the hand-reach potential
    # and the win draw A in
    stand_pay_touched = True
    # no hands-on pay (`hand_on`) in these slots: dodge (since 2026-11-23: it paid the grab that
    # spoils it) and strike (since 2026-11-23, late: it paid up to 10/s for leaning on B against
    # the blows' 1.5/s cap, and at difficulty 0.77 the policy shoved B over with its hands on for
    # 0.7-1.8 s at a time, every blow a fist: 73 of 73 in 20 unhelped gate episodes)
    no_hands_pay_slots = ("dodge", "strike")
    # strike: a cost on a long hand contact, `long_touch_w` a step once my hands have been on them
    # (either, without a break) longer than `long_touch_grace` s; a break with both off restarts
    # it, so a run of strikes costs nothing. The helped thrusts' hand contacts ran
    # 0.02-0.5 s (20 gate episodes, 20M snapshot), the policy's shoves 0.6-1.8 s
    long_touch_slots = ("strike",)
    long_touch_grace = 0.5           # s
    long_touch_w = 0.1               # a step (5/s at 50 Hz; hands-on paid up to 0.2 a step)
    _hand_run = 0.0
    off_slot_kept: tuple = ()
    _advancing = False
    _adv_policy = None
    far_dist = (1.1, 1.6)
    shikiri_dist = (1.6, 2.0)
    hh_shikiri_dist = (1.3, 1.5)
    hh_dist = (0.85, 0.95)
    hh_speed = 0.3                   # m/s, pull's step back at full hand-hold
    # pull's feet (hand_hold_prior, once a hand of mine has touched them): the foot targets'
    # forward offsets (A_TARGETS foot_l / foot_r x) this share of the way to 0, the feet under
    # the hips where the gait puts them. The policy holds its feet 12-26 cm back (a forward
    # lean) in every drill and walks by falling forward onto the gait's catch footsteps, its walk
    # command a small "back" whatever way it goes; helped pull's retreats differed from
    # unhelped pull's advances by the feet (-3 cm vs -12 cm), the command barely
    # (-0.18 vs -0.13 m/s). Measured 2026-11-22, latest.zip, 32 episodes each. 0: off
    # Off: helped pull A/B (snapshot of latest.zip 2026-11-22, seeds 5000-5127, probe
    # --stage-set): 0 won 107/128 (A fell 9), 0.5 104 (14), 1 92 (24; p = 0.017). The lean
    # carries B's weight in the pull; taking it away drops A, it doesn't make the retreat
    pull_feet = 0.0
    # dodge: B charges, walking a fixed world direction (toward A at the start, never
    # re-aimed) with a walking rung's policy given that velocity command
    charge_stage = "harder_perturbed"   # B's policy in dodge episodes (find_policy): it follows C_VEL
    charge_speed = (0.5, 0.8)        # m/s, B's commanded walk (walk_forward trained 0.2-0.8)
    # dodge's hand-hold (since 2026-11-23): B's line aimed `hh_aim` x hand-hold m beside A's start
    # (a side drawn per episode), the same B at the same speed; and (since the same evening) A's back
    # near its bales (`hh_dodge_edge`); no hint, no slower B. Nothing on A's action or inputs, so every win is the policy's
    # own. Probe 2026-11-23 (drills_advanced 20M snapshot, gate dials, seeds 5000-5011): B aimed
    # 1.0 m aside 5/12 wins (4 A lost), 0.7 m 2/12; every cue tried toppled A on its own before
    # contact (aside / back + aside / diagonal hints, goto_facing's goal spot, with or without
    # training wheels: 0-3/12, 6-12 A lost), the old help (aside hint from 1.6 m, B slowed 0.4,
    # pair shifted toward A's bales) 0/10. A charges ~1.4 m/s at B whatever it's told, and
    # stepping off that line drops it: an aim beside A lets that charge meet B side-on as it passes.
    # Fresh seeds 6000-6047 (same snapshot, gate dials but the hand-hold): full 13/48 wins (13 A lost),
    # half 5/48, none 4/48 (full vs none +12/-3, McNemar p 0.035). If full help stays short of the
    # teacher's step up, a wider aim is the knob
    hh_aim = 1.0                     # m at full hand-hold
    hh_dodge_edge = 0.6              # m: A's pelvis this far inside its bales at full hand-hold (the pair shifted that way)
    hh_charge_slow = 0.0             # (was 0.4: at full hand-hold B walked (1 - this) x as fast; off, docs/hand_holds.md rule 3)
    # and (since 2026-11-23, late) B starting close and already moving: `hh_charge_dist` apart at full
    # hand-hold (charge_dist at none, between by the dial), its root given k x its charge velocity at
    # the start. From charge_dist A charged B at ~0.8 m/s whatever it was paid; from 0.8-1.0 m there is
    # no time to, and it closed at ~0.1-0.3. Probe (20M snapshot, strict clean-dodge rule, aim + edge,
    # 24 seeds): 0.8-1.0 m 3/24 clean dodges, the same faster (0.9-1.1 m/s) 4/24, 1.2-1.4 m 0/24, from
    # charge_dist 0/48; the rest mostly A grabbing B for 1-3 s (hence no hands-on pay in dodge, and
    # strategies.DODGE_TOUCH_* charging a long touch)
    hh_charge_dist = (0.8, 1.0)      # m apart at full hand-hold
    # and (since 2026-11-23, evening) the let-go (`_let_go`, imitated): in helped episodes, once A
    # has touched B strategies.DODGE_TOUCH_GRACE s in all, its hands open and hold nothing. With the
    # close start B got past A or was turned aside in 36-41 of 48, but A's touch ran to a median
    # 1.9 s (arms and body too), so 4 counted. Probe (drills_advanced latest at 13:23, full hand-hold,
    # seeds 6000-6047) as clean dodges with the touch limit at 0.5 / 1.0 / 1.5 / 2.0 s: policy alone
    # 4 / 6 / 11 / 16, let-go 3 / 11 / 16 / 21, A lost 12 -> 7
    hh_letgo = True
    # the clean dodge's touch limit (s, the `dodge_touch` dial: eased at low difficulty, as the let-go
    # alone doesn't bring the touch down to strategies.DODGE_TOUCH_MAX); never under that
    dodge_touch = 0.5
    charge_dist = (2.2, 2.8)         # m apart at the start, so B is up to speed when it arrives
    charge_height = (0.85, 1.0)      # B's asked-for hip height, x standing
    _charging = False
    _charge_policy = None
    _charge_vel = None               # B's world velocity command (dodge)
    _b_h = 1.0
    # low stance (docs/strategies.md "Low stance"): a modifier on any slot, not a slot. In
    # `low_share` of episodes A's hip-height command (height_obs, the one crouch_walk
    # taught; Wrestler.height_base follows it) asks for `low_height` x standing all
    # episode, and `low_pay` x style a step pays: `low_track` share for the pelvis at or
    # under the asked-for height, the rest while touching them for being under them (my
    # pelvis / standing at least `low_under_margin` below theirs / their standing).
    # Wins still count by the slot's own finishes. 0 in drills_simple: off.
    low_share = 0.0
    low_height = (0.78, 0.9)
    low_pay = 0.3
    low_track = 0.5
    low_band = 0.05                  # x standing, the tracking term's width above the asked-for height
    low_under_margin = 0.05
    _low = False
    _a_h = 1.0
    _a_h_free = 1.0                  # the hip height asked of an unhelped episode (the low stance's, or 1)
    # helped imitation (2026-11-21, train.py --imitate, symmetric_ppo.set_imitate): the help
    # replaces the arms' actions outright and steers the legs and hips through inputs (C_VEL
    # hint, asked-for height; imitated only with `imitate_walk` / `imitate_hips`, off), but PPO credits the policy's own sampled action, so helped wins
    # taught the arms nothing and the legs only "follow the hint": helped pull won 35 of 48,
    # unhelped 4 (probe 2026-11-21, drills_simple latest). In these slots each helped step
    # leaves `_imitate` (SumoEnv.step puts it in info["imitate"]): the action carried out (the
    # walk command and hips re-expressed for an unhelped episode's inputs), which of its dims
    # the help set, and the inputs an unhelped episode would show in place of the help's
    # cues, so the policy learns the move from inputs it will have without the help.
    # Which slots' help is imitated: `action_help` (Stage; docs/hand_holds.md). Every episode
    # type whose arm help overrides (all but `no_arm_help_types`) must be listed
    action_help = {
        "pull": "imitate",
    }
    slot: str | None = None
    # episode types besides the slots' own, each playing a slot (its strategy code) against
    # its own dummy, splitting the slot's share: {type: slot}. "pull" is B walking in,
    # "pull_still" (drills_advanced) B standing (`still_types`: never advancing)
    type_slots: dict = {}
    still_types = ("pull_still",)
    # episode types judged by the legs rule (strategies.LegsWatch, SlotTracker `legs`) in place of
    # their slot's own (lift's leg_grab; docs/strategies.md "Attacks on the legs")
    legs_types: tuple = ()
    # episode types left out of the mix (episode_types) until turned on, e.g. one still being built;
    # a forced goal (set_goal, probe.py --goal) still plays them
    types_off: tuple = ()
    # episode types whose B never walks in (whatever `advance_share`), besides `still_types`;
    # unlike those, nothing else about the episode changes (no brake, no nearer start)
    standing_types: tuple = ()

    def episode_types(self):
        share = (1.0 - self.own_share) / len(self.slots)
        out = {}
        for s in self.slots:
            ts = [s] + [t for t, of in self.type_slots.items() if of == s and t not in self.types_off]
            for t in ts:
                out[t] = share / len(ts)
        out["own"] = self.own_share
        return out

    def strategy_obs(self, env, i):
        from .strategies import one_hot
        return one_hot(self.slot) if i == 0 else np.zeros(STRAT_K)

    def asks_strategy(self, env, i):
        return i == 0

    def hint_local(self, env, oracle: bool = False):
        """The slot's legs (C_VEL, heading frame), in helped episodes (`_helped`; or for
        `oracle`, in any), all
        the way. pull, once touching: step back from them at `hh_speed`. dodge: aside at `side_speed` while they come
        on within `dodge_near`. `walk_slots` (push, strike; belt, lift once a hand
        holds their mawashi), within `push_walk_keep` s of touching them: walk into them
        at `push_walk` x my balance (`press_level`), so the push follows B as they give
        way. No hint walks A at them before contact: goto_opponent taught it to find them
        from the opponent inputs alone (until 2026-11-19 a walk-at-them hint out to 0.95 m)."""
        if not (self._helped or oracle) or self.slot is None or self._recovering:
            return None
        tr = self.tracker
        g = env.heading_xy(0, env.data.xpos[env.opp.b["pelvis"]])[:2]
        dist = float(np.linalg.norm(g))
        g = g / max(dist, 1e-6)
        side = np.array([-g[1], g[0]])
        if self.slot == "dodge":
            if not self.dodge_hint:
                return None
            coming = tr.line is not None and not tr.passed and dist < self.dodge_near
            return self.side_speed * side if coming else None
        if self.ep_type in self.still_types and self.still_brake > 0.0:
            # pull_still's brake: back as I come within reach, then walk back from first touch
            if tr.t_contact <= 0.0:
                return -self.still_brake * g if dist < self.still_brake_dist else None
            if self.still_after == "back" or not (self._pull_t0 is not None or self._b_coming(env)):
                return self._off_edge(env, -self.still_back * g)
            # still_after "pull": once B comes on, pull's own cues (below: the strafe and turn)
        if tr.t_contact <= 0.0:
            # pull's pull: step off their line as they come in, before their weight arrives
            if (self.slot == "pull" and self.pull_mode == "pull" and self.pull_pre_side > 0.0
                    and dist < self.pull_near
                    and float(env.data.subtree_linvel[env.opp.b["pelvis"]][:2] @ -_toward(env, 0, env.data.xpos[env.opp.b["pelvis"]]))
                    >= self.pull_come):
                self._choose_pull_side(env)
                return self._off_edge(env, -self._pull_side * self.pull_pre_side * side)
            return None
        if self.slot == "pull":
            if self.pull_mode != "pull":
                return -self.hh_speed * g
            pv = self._edge_pivot(env)
            if pv is not None:
                return pv[0]
            if self.pull_by_motion and self._pull_kind == "back":
                return self._off_edge(env, -self.still_back * g)
            if self.pull_by_motion and self._pull_t0 is None and not self._b_coming(env):
                return np.zeros(2)         # B still: hold on, no ground given
            if self._pull_t0 is None or not self._pull_strafing(env):
                v = -self.pull_back * g    # give ground (a zero hint while touching them didn't stop the
                if self._pull_side != 0.0:  # push charge); the strafe only on a hold, them not on me
                    v = v - self._pull_side * self.pull_give_side * side
            else:
                v = -self.pull_back * g - self._pull_side * self.pull_strafe * side
            if self._pull_t0 is not None and env.t - self._pull_t0 > self.pull_back_time:
                v = v + self.pull_back * g     # the step back is a step, not a retreat: past it, the strafe only
            return self._off_edge(env, v)
        if self.slot not in self.walk_slots:
            return None
        if self.spot_parts.get(self.slot) == "mawashi" and not self._on_belt(env):
            return None
        if self.slot == "lift" and tr.carried < self.lift_walk:
            return None
        if tr.t_last_touch is None or env.t - tr.t_last_touch > self.push_walk_keep:
            return None
        walk = self.strike_walk if self.slot == "strike" and self.strike_walk is not None else self.push_walk
        return walk * self.press_level * g

    def _overcommit(self, env):
        """Helped pull (`pull_overcommit` > 0): once the pull is on and their capture point is
        `overcommit_cp` m past the middle of their feet toward me (their weight going over
        their toes), their muscles drop to (1 - pull_overcommit) of the drill's strength:
        an early opponent who has committed forward and can't catch himself. Back to the
        drill's strength otherwise (never weakened on contact alone)."""
        self._weak_now = False
        if self.pull_overcommit <= 0.0 or self.slot != "pull" or not (self._helped or self.overcommit_always):
            return
        d, B = env.data, env.opp
        m = B.muscles
        base = m._peak_full * max(float(self.strength), 0.05)
        k = 1.0
        if self.overcommit_always and self._on_t0 is None and (
                any(g.active for g in env.me.grips) or self._hands_touching(env).any()):
            self._on_t0 = env.t
        if (self._on_t0 if self.overcommit_always else self._pull_t0) is not None:
            com = d.subtree_com[B.b["pelvis"]]
            cp = com[:2] + d.subtree_linvel[B.b["pelvis"]][:2] / np.sqrt(9.81 / max(float(com[2]), 0.3))
            mid = 0.5 * (d.site_xpos[B.site["foot_l"]] + d.site_xpos[B.site["foot_r"]])[:2]
            to_me = d.xpos[env.me.b["pelvis"]][:2] - mid
            to_me = to_me / max(float(np.linalg.norm(to_me)), 1e-6)
            if float((cp - mid) @ to_me) > self.overcommit_cp:
                k = 1.0 - self.pull_overcommit
                self._overcommitted = True
                self._weak_now = True
        m.peak = base * k

    def help_row(self, env):
        """This frame's helpers, for the replay's "drill_help" rows (only keys that acted):
        "sticky" [l, r] (the sticky belt's part in each hold: Grip.sticky), "lift" (N, the lift
        assist's push up on B: DrillsAll), "beat" (helped strike's thrust clock: [drive_l,
        drive_r, spot_l, spot_r], the spots world, before the thrust), "weak" (B weakened
        over its toes: _overcommit)."""
        row = {}
        st = [int(getattr(g, "sticky", 0)) for g in env.me.grips]
        if any(st):
            row["sticky"] = st
        lift = float(getattr(self, "_assist_now", 0.0))
        if lift > 0.0:
            row["lift"] = round(lift, 1)
        if self._beat is not None:
            drive, spots = self._beat
            row["beat"] = [int(drive[0]), int(drive[1]), spots[0].tolist(), spots[1].tolist()]
        if self._weak_now:
            row["weak"] = 1
        return row or None

    def help_meta(self, env):
        """The replay's "drill_help" besides its rows: helped (did any help act on the episode:
        the slot's help drawn on, `_helped`, a hold the sticky belt made or kept, or dodge's aim
        beside A), type (the episode type), b_head, knees (B's head and shin bodies), b_weight
        (N), and for dodge charge (world xy: B's start "from", its line "dir", A's start, and the
        aim's offset beside A, m, signed)."""
        m, B = env.model, env.opp
        rows = getattr(env, "help_log", [])
        acted = any(r is not None and ("sticky" in r or "lift" in r or "beat" in r) for r in rows)
        rec = self._charge_rec
        out = {"helped": bool(self._helped or acted or (rec is not None and rec[3] != 0.0)),
               "type": self.ep_type,
               "b_head": int(B.b["head"]),
               "knees": [int(m.body(B.p + f"shin_{s}").id) for s in "lr"],
               "b_weight": round(float(m.body_subtreemass[B.b["pelvis"]]) * 9.81, 1)}
        if rec is not None:
            out["charge"] = {"from": rec[0].tolist(), "dir": rec[1].tolist(), "a_start": rec[2].tolist(),
                             "aim": round(float(rec[3]), 3)}
        return out

    def _b_coming(self, env) -> bool:
        """B's pelvis closing on mine at `pull_come` m/s or more (their own motion: what the
        policy can see of them too)."""
        d = env.data
        u = _toward(env, 0, d.xpos[env.opp.b["pelvis"]])
        return float(d.subtree_linvel[env.opp.b["pelvis"]][:2] @ -u) >= self.pull_come

    def _edge_pivot(self, env):
        """pull's edge pivot (`edge_pivot`): (walk hint, heading frame; facing yaw relative to
        my heading) while my pelvis is within `edge_pivot` m of the bales and they touch me,
        else None. Along the bales the way the pull's strafe goes (`_pull_side`), turning
        toward their side."""
        if self.edge_pivot <= 0.0 or self.slot != "pull" or self.pull_mode != "pull" or self.tracker.t_contact <= 0.0:
            return None
        d = env.data
        p = d.xpos[env.me.b["pelvis"]][:2]
        r = float(np.linalg.norm(p))
        if r < 1e-6 or env.cfg.ring_radius - r > self.edge_pivot:
            return None
        if self.tracker.t_last_touch is None or env.t - self.tracker.t_last_touch > 0.3:
            return None
        self._choose_pull_side(env)
        out = env.heading_xy(0, np.array([*(p * (1.0 + 1.0 / r)), d.xpos[env.me.b["pelvis"]][2]]))[:2]
        out = out / max(float(np.linalg.norm(out)), 1e-6)
        g = env.heading_xy(0, d.xpos[env.opp.b["pelvis"]])[:2]
        g = g / max(float(np.linalg.norm(g)), 1e-6)
        want = -self._pull_side * np.array([-g[1], g[0]])           # the strafe's way, away from their side
        tan = np.array([-out[1], out[0]])
        tan = tan if float(tan @ want) >= 0.0 else -tan
        dy = float(np.arctan2(g[1], g[0])) + self._pull_side * self.edge_turn
        return self.edge_strafe * tan, dy

    def _choose_pull_side(self, env):
        """Once an episode: `_pull_side`, +1 with B's pelvis to my left (I step right and
        pull them down on my left), at random within `pull_centre` m of straight ahead."""
        if self._pull_side == 0.0:
            y = float(env.heading_xy(0, env.data.xpos[env.opp.b["pelvis"]])[1])
            self._pull_side = float(np.sign(y)) if abs(y) > self.pull_centre else                 float(self._pull_rng.choice([-1.0, 1.0]))

    def _pull_strafing(self, env) -> bool:
        """The pull's strafe and turn go only while a hand of mine holds them (pulling on a
        touch dragged nothing and A wandered off) and they aren't leaning on me: their
        contact on my trunk, head and arms (kimarite.FinishTracker "pair", legs left out)
        under `pull_lean` x my weight (strafing under it tangled our legs and they bore me
        down). `pull_hold_only` / `pull_lean` <= 0 switch either off."""
        if self.pull_hold_only and not any(g.active for g in env.me.grips):
            return False
        if self.pull_lean > 0.0:
            from .kimarite import ARM, HAND, HEAD, MAWASHI, TORSO
            fr = env.finish.frames[-1] if env.finish is not None and env.finish.frames else None
            if fr is not None:
                upper = [HEAD, TORSO, MAWASHI, ARM, HAND]
                load = float(np.asarray(fr["pair"])[np.ix_(upper, upper)].sum())
                if load > self.pull_lean * env.me.body.mass * 9.81:
                    return False
        return True

    def _update_recover(self, env) -> bool:
        """`recover` (a switch): while my capture point is more than `recover_cp` m outside
        my feet (the segment between them, widened by `recover_foot` m), the help stands
        aside: no arm help, no grip, no walk hint, no turn, so the policy's own balance can
        catch me; it comes back once the capture point has been back inside for
        `recover_hold` s. Updated once a step (shape_action); returns whether recovering."""
        if not self.recover:
            self._recovering = False
            return False
        d, w = env.data, env.me
        com = d.subtree_com[w.b["pelvis"]]
        cp = com[:2] + d.subtree_linvel[w.b["pelvis"]][:2] / np.sqrt(9.81 / max(float(com[2]), 0.3))
        fl, fr = d.site_xpos[w.site["foot_l"]][:2], d.site_xpos[w.site["foot_r"]][:2]
        seg = fr - fl
        k = float(np.clip((cp - fl) @ seg / max(float(seg @ seg), 1e-9), 0.0, 1.0))
        out = float(np.linalg.norm(cp - (fl + k * seg))) - self.recover_foot
        if out > self.recover_cp:
            if not self._recovering:
                self._recover_n += 1
            self._recovering, self._steady_t = True, None
        elif self._recovering:
            self._steady_t = env.t if self._steady_t is None else self._steady_t
            if env.t - self._steady_t >= self.recover_hold:
                self._recovering = False
        return self._recovering

    def _off_edge(self, env, v):
        """A heading-frame walk hint with its part toward the bales taken out while my
        pelvis is within `pull_edge` m of them (backing away walked A out over the edge)."""
        d = env.data
        p = d.xpos[env.me.b["pelvis"]][:2]
        r = float(np.linalg.norm(p))
        if env.cfg.ring_radius - r > self.pull_edge or r < 1e-6:
            return v
        out = env.heading_xy(0, np.array([*(p * (1.0 + 1.0 / r)), d.xpos[env.me.b["pelvis"]][2]]))[:2]
        out = out / max(float(np.linalg.norm(out)), 1e-6)          # outward, in my heading frame
        return v - max(0.0, float(v @ out)) * out

    def _on_belt(self, env) -> bool:
        """A hand of mine holds their mawashi."""
        body = int(env.model.geom_bodyid[env.opp.mawashi_geom])
        return any(g.active and g.body == body for g in env.me.grips)

    def command_obs(self, env, i):
        c = super().command_obs(env, i)
        if i == 0:
            cues = (not self._helped and bool(self.oracle) and self.ep_type in self.label_types
                    and "cues" in self._oracle_pieces())
            self._apply_cues(env, c, force=cues)
        return c

    def beat_obs(self, env, i):
        if i == 0 and self.slot == "strike" and self.thrust_mode == "clock":
            return self.strike_beat(env)
        return np.zeros(BEAT_OBS)

    def strike_beat(self, env) -> np.ndarray:
        """strike's beat (env.BEAT_OBS), sin, cos of the thrust phase (`thrust_hz` on episode
        time): A's in every strike episode, helped or not (since 2026-11-23), so the helped
        thrusts (left hand in while sin > 0, right while sin < 0, hand_hold_prior) are a function
        of what the policy sees (docs/hand_holds.md rule 4)."""
        ph = 2.0 * np.pi * self.thrust_hz * env.t
        return np.array([np.sin(ph), np.cos(ph)])

    def _apply_cues(self, env, c, force: bool = False) -> bool:
        """The help's cues written into command `c` (in place): the walk hint (C_VEL) and, in
        pull's strafing pull, the facing (C_FACE: toward B's side, relative to facing B now,
        so it keeps turning with them). In helped episodes, or any with `force`. True if a
        cue was written."""
        v = self.hint_local(env, oracle=force)
        if v is not None:
            c[C_VEL] = v
        pv = self._edge_pivot(env) if (self._helped or force) and v is not None else None
        if pv is not None:
            c[C_FACE] = (np.cos(pv[1]), np.sin(pv[1]), 1.0)
            return True
        if ((self._helped or force) and self.slot == "pull" and self.pull_mode == "pull" and self._pull_t0 is not None
                and self._pull_kind != "back" and not self._recovering and self._pull_strafing(env)):
            g = env.heading_xy(0, env.data.xpos[env.opp.b["pelvis"]])[:2]
            dy = float(np.arctan2(g[1], g[0])) + self._pull_side * self.pull_turn
            c[C_FACE] = (np.cos(dy), np.sin(dy), 1.0)
            return True
        return v is not None

    def _pull_geoms(self, env) -> set:
        """B's geoms a pulling hand may hold: their chest and upper arms."""
        m, p = env.model, env.opp.p
        key = (id(m), p, env.opp.chest_geom)      # (name lookups cost ~0.1 ms: once per model)
        if getattr(self, "_pull_key", None) != key:
            self._pull_key = key
            self._pull_set = {env.opp.chest_geom} | {m.geom(p + "upper_arm_" + s).id for s in "lr"}
        return set(self._pull_set)

    # help_mode "cues" (the default since 2026-11-23; "full": the scripted help): helped pull shows
    # only the help's cues in the inputs (`_apply_cues`: the walk hint, the pull's facing) and
    # carries out the policy's own actions, all of them (no arm override, grip limits or
    # hips asked low). Probe 2026-11-22 (drills_simple 17:45, 128 seeds): the cues alone won
    # 71, the full help 80, no help 12 (docs/experiments.md). What's imitated is then the
    # policy itself: `_cue_row` leaves a self-distillation row (the trainer's target: a frozen
    # copy of the policy on the cued observation, symmetric_ppo set_imitate's teacher) on
    # every step with a cue, helped (student: the free inputs) or unhelped (DAgger, at
    # `label_weight`; teacher: the cued inputs), all actions. Adopted 2026-11-23: one 2.5M
    # chunk took unassisted pull 12 -> 27 of 128 (p 0.001) with no more falls. It covers every
    # pull-slot type, so drills_advanced's pull_still too (untested there: probe it on arrival).
    # Other slots keep "full": push's and dodge's help is already only a hint in the inputs,
    # and the arm-helped slots (belt, strike, lift) have no cues oracle yet
    help_mode = "cues"
    # pull's arms labelled too (since 2026-11-23): every pull step within reach (hand_hold_prior's
    # `hand_help_dist`), helped or not, has the help's arm actions as imitation targets, never
    # carried out, beside the cues' self-distillation (which never shows the arm move). Probe
    # 2026-11-23 (13:25 snapshot, gate dials, unhelped pull, seeds 9000-9095): the help's arms
    # carried out (oracle "arms": perfect imitation) won 66 of 96 against 25
    arm_label_types: tuple = ("pull",)
    arm_label = True                 # (off: --stage-set arm_label=0)

    def _cue_row(self, env):
        """This step's self-distillation row (help_mode "cues"), or None (no cue now)."""
        from .wrestler import N_ACTIONS
        free = super().command_obs(env, 0)          # what an unhelped episode shows
        cued = free.copy()
        if not self._apply_cues(env, cued, force=True) or np.allclose(cued, free):
            return None
        main = slice(0, C_CLOCK.start)              # the obs "cmd" block (the clock is a block of its own)
        if self._helped:
            ins, t_ins, w = {"cmd": (main, free[main])}, {}, 1.0
        else:
            ins, t_ins, w = {}, {"cmd": (main, cued[main])}, float(self.label_weight)
        return {"action": np.zeros(N_ACTIONS, np.float32), "mask": np.ones(N_ACTIONS, bool), "inputs": ins,
                "teacher_inputs": t_ins, "self": True, "weight": w}

    # oracle (diagnostic only, probe.py --stage-set oracle=...; never for training): in an
    # unhelped `label_types` episode, carry out pieces of the help as if imitation were
    # perfect, so a probe shows what learning them could win before any training. A list
    # (",", ";" or "+": probe.py's --stage-set splits on commas) of:
    #   walk   the walk command imitate_walk would teach (Gait.command_for the hint, forward, left)
    #   arms   the arm help's dims (hand targets, effort, grip), within `hand_help_dist`
    #   hips   the hips as a helped pull asks them: the policy's own A_HEIGHT offset on top of
    #          `pull_height` (the imitate_hips target), all episode
    #   turn   the turn command toward the facing a helped pull asks for (command_obs' C_FACE:
    #          B's bearing + `_pull_side` x `pull_turn`, while strafing), at `oracle_turn_k`
    #          /s of the angle left (the helped policy follows C_FACE by its own turning; this gain is a guess)
    #   grips  grips only on their chest and upper arms (`_pull_geoms`), while the arm help is
    #          on: a placement the policy could learn, not an action
    #   cues   the help's hints shown in the inputs as a helped episode shows them (C_VEL walk
    #          hint, C_FACE turn while strafing); the policy answers them its own way
    #   edge   the edge pivot (`_edge_pivot`, needs `edge_pivot` > 0): while it's on, the walk
    #          command along the bales and the turn toward their side, as `walk` and `turn` do
    #   hold   give less ground: while they touch me, the walk command's forward part no further
    #          back than `oracle_hold` (the policy's own is ~-0.4 once touching, pull)
    # ("both" = walk,arms.) Nothing else of the help comes with them.
    oracle = ""
    oracle_turn_k = 2.0              # /s
    oracle_hold = -0.15

    def _oracle_pieces(self) -> set:
        import re
        p = {x.strip() for x in re.split(r"[,;+]", str(self.oracle)) if x.strip()}
        if "both" in p:
            p |= {"walk", "arms"}
        bad = p - {"walk", "arms", "hips", "turn", "grips", "cues", "both", "edge", "hold"}
        if bad:
            raise ValueError(f"oracle: unknown pieces {sorted(bad)}")
        return p

    def _oracle_action(self, env, a, prior):
        from .wrestler import A_GAIT, A_HEIGHT, height_action, height_of
        pieces = self._oracle_pieces()
        out = np.array(a, dtype=np.float64, copy=True)
        if "arms" in pieces and prior is not None:
            m = ~np.isnan(prior)
            out[m] = prior[m]
        if "walk" in pieces:
            hint = self.hint_local(env, oracle=True)
            if hint is not None:
                i = A_GAIT.start
                out[i:i + 2] = env.me.gait.command_for(np.asarray(hint, dtype=float), env.me.k)
        if "hips" in pieces and self.slot == "pull" and self.pull_mode == "pull" and self.pull_height < 1.0:
            out[A_HEIGHT] = height_action(height_of(float(out[A_HEIGHT]), self.pull_height), self._a_h_free)
        if ("turn" in pieces and self.slot == "pull" and self.pull_mode == "pull" and self._pull_t0 is not None
                and self._pull_kind != "back" and self._pull_strafing(env)):
            g = env.heading_xy(0, env.data.xpos[env.opp.b["pelvis"]])[:2]
            dy = float(np.arctan2(g[1], g[0])) + self._pull_side * self.pull_turn
            g_ = env.me.gait
            w = float(np.clip(dy * self.oracle_turn_k / g_.p.v_turn, -1.0, 1.0))
            dz = g_.p.dead_zone
            out[A_GAIT.start + 2] = np.sign(w) * (dz + abs(w) * (1.0 - dz)) if w != 0.0 else 0.0
        if ("hold" in pieces and self.tracker.t_last_touch is not None
                and env.t - self.tracker.t_last_touch <= 0.3):
            i = A_GAIT.start
            out[i] = max(float(out[i]), float(self.oracle_hold))
        pv = self._edge_pivot(env) if "edge" in pieces else None
        if pv is not None:
            g_ = env.me.gait
            i = A_GAIT.start
            out[i:i + 2] = g_.command_for(np.asarray(pv[0], dtype=float), env.me.k)
            w = float(np.clip(pv[1] * self.oracle_turn_k / g_.p.v_turn, -1.0, 1.0))
            dz = g_.p.dead_zone
            out[i + 2] = np.sign(w) * (dz + abs(w) * (1.0 - dz)) if w != 0.0 else 0.0
        self.steering = float(not np.allclose(out, a))
        return out.astype(np.asarray(a).dtype)

    def shape_action(self, env, a):
        """The arm help (`_helped` episodes): the hand target and effort actions (and
        strike's grip) replaced by hand_hold_prior's, all the way (not Stage's
        hand_hold_level blend), the hands holding only their spot's collider (none for
        `no_grip_slots`). The replay's control icon
        (`steering`) also shows while a hint is on. The hip-height action is relative to
        the asked-for height (as crouch_walk's)."""
        env.me.height_base = self._a_h
        self.steering = 0.0
        self._beat = None
        label = self.ep_type in self.label_types and (not self._helped or self.ep_type in self.label_only_types)
        prior = self.hand_hold_prior(env, a) if (self._helped or label) else None
        self._overcommit(env)
        if self.help_mode == "cues" and self.slot == "pull" and (self._helped or label):
            # the help's state ran (hand_hold_prior: the pull's timing, side) for the cues only
            env.me.grip_allow = None
            self._imitate = self._cue_row(env)
            if self.arm_label and self.ep_type in self.arm_label_types and prior is not None:
                self._imitate = self._with_arm_label(env, a, prior, self._imitate)
            if self._helped and self.hint_local(env) is not None:
                self.steering = 1.0
            if self.oracle and not self._helped:   # (diagnostic: probe.py --stage-set oracle=...)
                return self._oracle_action(env, a, prior)
            return a
        out = a
        oracle_grips = None
        if label:                        # unhelped (or label-only): the help's arms as a label only
            if prior is not None and self.ep_type in self.label_only_types:
                prior = self._belt_label_grip(env, prior)
            if prior is not None and self.ep_type in self.label_grip_only:
                from .wrestler import A_GRIP
                grip = prior[A_GRIP].copy()
                prior = np.full_like(prior, np.nan)
                prior[A_GRIP] = grip
            self.label_help(env, a, prior)
            if self.oracle:
                out = self._oracle_action(env, a, prior)
                if "grips" in self._oracle_pieces() and prior is not None and self.slot == "pull":
                    oracle_grips = self._pull_geoms(env)
            prior = None
        if self._helped and self._update_recover(env):
            env.me.grip_allow = set()    # recovering: let go, arms and legs the policy's own
            return out
        if prior is None:
            env.me.grip_allow = oracle_grips
        else:
            if self.slot in self.no_grip_slots or (self.slot == "pull" and self.pull_mode != "pull"):
                env.me.grip_allow = set()
            elif self.slot == "pull":
                env.me.grip_allow = self._pull_geoms(env)
            else:
                env.me.grip_allow = {self._spot_geom(env)}
            # all the way: a part-way blend leaves the hands short of them
            out = self.apply_help(env, a, prior, 1.0, full=True)
        out = self._let_go(env, out, label)
        if self.hint_local(env) is not None:
            self.steering = 1.0
        return out

    def _with_arm_label(self, env, a, prior, row):
        """pull's arm label (`arm_label_types`) added to this step's imitation row: the help's
        arm dims (hand targets, effort, grip; `prior`'s non-NaN) as targets of their own, on a
        cue row as its "fixed" dims (the rest still the frozen teacher's), else a row of their
        own (helped: weight 1, from the unhelped inputs; unhelped: a DAgger label)."""
        arms = ~np.isnan(prior)
        if not arms.any():
            return row
        if row is not None:
            row = dict(row)
            act = np.array(row["action"], dtype=np.float32, copy=True)
            act[arms] = np.clip(prior[arms], -1.0, 1.0)
            row["action"], row["fixed"] = act, arms
            return row
        imi = self.imitation(env, prior, a)
        imi["action"] = np.asarray(imi["action"]).astype(np.float32)
        imi["weight"] = 1.0 if self._helped else float(self.label_weight)
        return imi

    def _belt_label_grip(self, env, prior):
        """A label-only type's grip label (belt): each hand closed within `label_grip_near` m of
        their mawashi (or holding it), open farther out, so the label doesn't teach a hand that
        closes on their belly or arms on its way to the belt."""
        from .wrestler import A_GRIP
        w = env.me
        body = int(env.model.geom_bodyid[env.opp.mawashi_geom])
        prior = prior.copy()
        for h, g in enumerate(w.grips):
            near = g.body == body or w._hand_off(env.data, h, body, self.label_grip_near) <= self.label_grip_near
            prior[A_GRIP.start + h] = 1.0 if near else -1.0
        return prior

    def _let_go(self, env, out, label: bool):
        """dodge's let-go (`hh_letgo`): once I've touched them strategies.DODGE_TOUCH_GRACE s in
        all, the hands open (A_GRIP) and hold nothing (grip_allow empty), the rest the policy's;
        helped episodes carry it out, `label_types` ones' unhelped steps only label it."""
        from .strategies import DODGE_TOUCH_GRACE
        from .wrestler import A_GRIP
        if (self.slot != "dodge" or not self.hh_letgo or not (self._helped or label)
                or self.tracker.t_contact <= DODGE_TOUCH_GRACE):
            return out
        prior = np.full_like(out, np.nan)
        prior[A_GRIP] = -1.0
        if not self._helped:
            self.label_help(env, out, prior)
            return out
        env.me.grip_allow = set()
        return self.apply_help(env, out, prior, 1.0, full=True)

    # imitate_walk / imitate_hips: also imitate what the help steers through inputs: the walk
    # command while a leg hint steers it (A_GAIT, the command carried out under the hint;
    # the march stays the policy's own), the hips while asked low. Both were one switch
    # until 2026-11-22, off since then: with it on, 35M steps of drills_simple (from
    # 2026-11-21 23:59) left pull at the gate at 0-0.1, and after the first chunk unhelped
    # pull fell in 23 of 48 (10 before) and the gate's in 28: it backed off and sank without
    # the pull. That was before the march (A_MARCH), when the walk command also kept
    # the gait marching (back on 99.5% of steps). Walk only: A/B scripts/imitate_walk_ab.py
    imitate_walk = False
    imitate_hips = False
    # imitate_walk's target: "hint", the walk command whose gait velocity is the hint's
    # (Gait.command_for; forward and left, the turn left the policy's own), or "own", the
    # command the policy carried out while hinted (before 2026-11-22: near what it does
    # unhinted, -0.18 vs -0.13, as it walks by its lean)
    walk_target = "hint"

    def imitation(self, env, prior, out) -> dict:
        """Stage's (the arm help's dims), with "inputs" the command's C_VEL and the height
        input as an unhelped episode shows them; "mask" also has the walk command while a
        leg hint steers it (`imitate_walk`, toward `walk_target`) and the hips while asked low for the help
        (`imitate_hips`, re-expressed for an unhelped episode's asked-for height)."""
        from .wrestler import A_GAIT, A_HEIGHT, height_action, height_of
        imi = super().imitation(env, prior, out)
        target, mask = imi["action"], imi["mask"]
        hint = self.hint_local(env) if self.imitate_walk else None
        if hint is not None and self.walk_target == "hint":
            i = A_GAIT.start
            target[i:i + 2] = env.me.gait.command_for(np.asarray(hint, dtype=float), env.me.k)
            mask[i:i + 2] = True
        elif hint is not None:
            mask[A_GAIT] = True
        if self.imitate_hips and self._a_h != self._a_h_free:
            target[A_HEIGHT] = height_action(height_of(out[A_HEIGHT], self._a_h), self._a_h_free)
            mask[A_HEIGHT] = True
        free_cmd = super().command_obs(env, 0)[C_VEL]          # (Drills' own adds the hint)
        free_h = np.array([self._a_h_free - 1.0, 1.0]) if self._low else np.zeros(HEIGHT_OBS)
        return {"action": target, "mask": mask,
                "inputs": {"cmd": (C_VEL, free_cmd), "height": (slice(0, HEIGHT_OBS), free_h)}}

    def opponent_command(self, env, i):
        """dodge: B's fixed world velocity, in B's heading frame each step, and its
        gait clock (as goto_opponent drives its walking B)."""
        c = np.zeros(CMD_DIM)
        if self._charging:
            yaw = _yaw_of(env.opp, env.data)
            cy, sy = np.cos(yaw), np.sin(yaw)
            v = self._charge_vel
            if self._charge_track:       # helped pull: re-aimed at me each step, so they keep coming on
                to = env.data.xpos[env.me.b["pelvis"]][:2] - env.data.xpos[env.opp.b["pelvis"]][:2]
                v = to / max(float(np.linalg.norm(to)), 1e-6) * self.pull_charge_speed
            c[C_VEL] = (cy * v[0] + sy * v[1], -sy * v[0] + cy * v[1])     # world -> B's heading
            ph = 2 * np.pi * env.opp.gait.phase
            c[C_CLOCK] = (np.sin(ph), np.cos(ph))
        return c

    def height_obs(self, env, i):
        if i == 1 and self._charging:
            return np.array([self._b_h - 1.0, 1.0])
        if i == 0 and (self._low or self._a_h < 1.0):
            return np.array([self._a_h - 1.0, 1.0])
        return super().height_obs(env, i)

    def _hip_ratio(self, env, w) -> float:
        """Pelvis height / its neutral standing height."""
        return float(env.data.xpos[w.b["pelvis"]][2]) / pelvis_height(w.k, w.mods)

    def _low_terms(self, env, info) -> float:
        """The low stance's shaping (before x style) and its descriptors: `low_hip`
        (pelvis / standing) and `low_under` (share of touching steps under them) in low
        episodes, `under` in the others (the same measure, for comparison)."""
        mine, theirs = self._hip_ratio(env, env.me), self._hip_ratio(env, env.opp)
        touching = bool(self.tracker.touching)
        under = touching and mine <= theirs - self.low_under_margin
        if touching:
            self._touch_steps += 1
            self._under_steps += under
        key = "low_under" if self._low else "under"
        if self._touch_steps:
            info[key] = self._under_steps / self._touch_steps
        if not self._low:
            return 0.0
        info["low_hip"] = mine
        over = max(0.0, mine - self._a_h)
        track = float(np.exp(-(over / self.low_band) ** 2))
        return self.low_pay * (self.low_track * track + (1.0 - self.low_track) * float(under))

    def reset(self, env, rng):
        from .strategies import DODGE_TOUCH_MAX, SlotTracker
        self._maybe_load_opponent(rng)
        self._episodes += 1
        kind = self.draw_type(rng)
        self.ep_type = kind
        self.slot = None if kind == "own" else self.type_slots.get(kind, kind)
        d = env.data
        k = self.hand_hold_level()
        self._helped = bool(k > 0.0 and rng.random() < k)
        if getattr(self, "force_helped", None) is not None:   # (probe.py --helped: set before the
            self._helped = bool(self.force_helped)            # reset, so reset-time helps follow it)
        self._lift_t0 = None
        self._thrust = None
        self._pull_t0, self._hold_t0, self._pull_side = None, None, 0.0
        self._on_t0, self._pull_kind = None, None
        self._recovering, self._steady_t, self._recover_n = False, None, 0
        self._overcommitted = False
        self._weak_now, self._beat, self._charge_rec = False, None, None
        self._pull_rng = rng
        if not self._helped and kind in self.label_types:     # (the label's script: not the episode's stream)
            if self._label_rng is None:
                self._label_rng = np.random.default_rng(0x1ABE1)
            self._pull_rng = self._label_rng
        shikiri = self._draw_shikiri(rng)
        far, near = (self.shikiri_dist, self.hh_shikiri_dist) if shikiri else (self.far_dist, self.hh_dist)
        sep = (1.0 - k) * rng.uniform(*far) + k * rng.uniform(*near)
        if kind in self.still_types and self.still_start > 0.0:
            sep = self.still_start
        charge = self.slot == "dodge"
        if charge:                      # far apart, nearer with the hand-hold (which also aims B beside A, below)
            sep = rng.uniform(*self.charge_dist)
            if k > 0.0:                 # (no draw at the gate)
                sep = (1.0 - k) * sep + k * rng.uniform(*self.hh_charge_dist)
        a = rng.uniform(-np.pi, np.pi)
        u = np.array([np.cos(a), np.sin(a)])
        shift = k * max(0.0, env.cfg.ring_radius - self.hh_edge - 0.5 * sep) * u
        if self.slot == "pull" and self.pull_mode == "pull" and self.pull_centred:   # no edge behind B
            shift = 0.0 * u
        if self.slot == "pull" and self.pull_room > 0.0:   # more room behind A (probe knob)
            shift = shift + self.pull_room * u
        if charge:                      # A's back toward its bales, `hh_dodge_edge` m inside at full hand-hold:
            # B, once past A, is out within a step or two, so a brief touch as it goes by is
            # close in time to its ring-out (a dodge, not a drive)
            shift = -k * max(0.0, env.cfg.ring_radius - self.hh_dodge_edge - 0.5 * sep) * u
        c = shift + rng.uniform(-0.2, 0.2, 2)
        self._start_pose(env, rng, c - 0.5 * sep * u, a, shikiri)
        env.opp.set_pose(d, xy=c + 0.5 * sep * u, yaw=a + np.pi + rng.uniform(-0.3, 0.3), noise=0.02, rng=rng)
        m = env.opp.muscles
        if getattr(m, "_peak_full", None) is None:
            m._peak_full = m.peak.copy()
        # over 1 (probes only: the dial tops out at 1) B is stronger than its full muscles
        m.peak = m._peak_full * max(float(self.strength), 0.05)
        env.me.grip_scale = float(clamp(self.grip, 0.0, 1.0))
        self.tracker = SlotTracker(env, self.slot or "own", yank=self.pull_yank, gamma=self.gamma,
                                   legs=kind in self.legs_types)
        self.tracker.touch_max = max(DODGE_TOUCH_MAX, float(self.dodge_touch))
        if self.ep_type in self.snap_types and self.belt_snap > 0.0 and k > 0.0:   # the sticky belt
            g = int(env.opp.mawashi_geom)
            env.me.grip_snap = ({g}, int(env.model.geom_bodyid[g]), self.belt_snap * min(k, 1.0),
                                bool(self.belt_hold))
        self.cmd_world = {}
        self._prev = None
        self._hand_phi = Potential(self.gamma)
        self._head_avg = 0.0
        self._press, self.press_level = 0.0, 1.0
        self._hands_on_steps, self._steps = 0, 0
        self._low = bool(self.low_share > 0.0 and rng.random() < self.low_share)
        self._a_h = float(rng.uniform(*self.low_height)) if self._low else 1.0
        self._a_h_free = self._a_h
        if (self._helped and self.slot == "pull" and self.pull_mode == "pull" and self.pull_height < 1.0
                and self.help_mode != "cues"):
            self._a_h = self.pull_height     # the pull's hips asked low all episode (height_obs, as low stance)
        env.me.height_base = self._a_h
        self._touch_steps, self._under_steps = 0, 0
        self._hand_run = 0.0
        share = float(clamp(self.advance_share, 0.0, 1.0))
        if kind in self.still_types or kind in self.standing_types:    # B standing
            share = 0.0
        elif self.slot == "pull":       # pull needs their forward weight (pull_advance)
            share = max(share, float(clamp(self.pull_advance, 0.0, 1.0)), k)
        self._advancing = bool(rng.random() < share) and not charge
        if self._advancing and self._adv_policy is None:
            from .opponent import FrozenPolicy
            path = find_policy(self.advance_stage)
            self._adv_policy = FrozenPolicy(path) if path else None
        self._advancing = self._advancing and self._adv_policy is not None
        # pull_still: in `still_press` of episodes B presses back once touched (_b_presses)
        self._pressing_b = False
        if kind in self.still_types and self.still_press > 0.0:
            self._pressing_b = bool(rng.random() < float(clamp(self.still_press, 0.0, 1.0)))
            if self._pressing_b and self._adv_policy is None:
                from .opponent import FrozenPolicy
                path = find_policy(self.advance_stage)
                self._adv_policy = FrozenPolicy(path) if path else None
            self._pressing_b = self._pressing_b and self._adv_policy is not None
        self._charging = False
        env.opp.height_base = 1.0
        if charge:
            if self._charge_policy is None:
                from .opponent import FrozenPolicy
                path = find_policy(self.charge_stage)
                self._charge_policy = FrozenPolicy(path) if path else None
            self._charging = self._charge_policy is not None
            speed = rng.uniform(*self.charge_speed) * (1.0 - self.hh_charge_slow * k)
            line = -u                                 # B's start toward A's, kept all episode
            aim_off = 0.0
            if k > 0.0 and self.hh_aim > 0.0:         # the hand-hold: aimed beside A (no draw at the gate)
                aim_off = k * self.hh_aim * (1.0 if rng.random() < 0.5 else -1.0)
                aim = (c - 0.5 * sep * u) + aim_off * np.array([-u[1], u[0]])
                line = aim - (c + 0.5 * sep * u)
                line = line / np.linalg.norm(line)
            self._charge_rec = (c + 0.5 * sep * u, line.copy(), c - 0.5 * sep * u, aim_off)
            self._charge_vel = line * speed
            self._b_h = float(rng.uniform(*self.charge_height))
            self.tracker.line = line
            if k > 0.0:                               # the hand-hold's close start: B already on its way
                r = env.opp.root_d
                d.qvel[r:r + 2] = k * self._charge_vel
        self._charge_track = False
        if (self._helped and self.slot == "pull" and self.pull_mode == "pull" and self.pull_charge_speed > 0.0):
            if self._charge_policy is None:
                from .opponent import FrozenPolicy
                path = find_policy(self.charge_stage)
                self._charge_policy = FrozenPolicy(path) if path else None
            if self._charge_policy is not None:
                self._charging, self._advancing, self._charge_track = True, False, True
                self._charge_vel = -u * self.pull_charge_speed
                self._b_h = self.pull_charge_height

    def opponent_action(self, env):
        """B: goto_opponent's policy in advancing episodes (its command all zero, as in
        its own no-goal episodes: it finds A from the opponent inputs), else
        stand_perturbed's; in dodge episodes the walking policy charging (opponent_command)."""
        if self._charging:
            env.opp.height_base = self._b_h
            return self.drive_b(env, self._charge_policy)
        if self._advancing or (self._pressing_b and self.tracker.t_contact > 0.0):
            return self.drive_b(env, self._adv_policy)
        return super().opponent_action(env)

    def _spot_geom(self, env) -> int:
        """B's geom the hands are sent to (`spot_parts`): their mawashi or chest."""
        return env.opp.mawashi_geom if self.spot_parts.get(self.slot) == "mawashi" else env.opp.chest_geom

    def _hand_spots(self, env) -> np.ndarray:
        """(2, 3) world: where each of A's hand centres (l, r) should go on B: their
        chest (push, own, ...) or mawashi (`spot_parts`). On the capsule's axis
        `hand_spread` m to A's left / right of B's midline (held within the capsule),
        then stepped back toward A by the capsule's radius and the hand's, less
        `hand_press`: a hand there just touches B's surface, not inside them. pull: on
        top of their chest capsule instead (their shoulders), `pull_over` m past its
        axis away from me."""
        d, m = env.data, env.model
        g = self._spot_geom(env)
        c = d.geom_xpos[g].copy()
        axis = d.geom_xmat[g].reshape(3, 3)[:, 2]            # capsule axis (B's left-right)
        half = float(m.geom_size[g][1])
        t = _toward(env, 0, c)
        u = np.array([t[0], t[1], 0.0])
        left = np.array([-t[1], t[0], 0.0])
        back = float(m.geom_size[g][0] + m.geom_size[env.me.hand_geoms[0]][0]) - self.hand_press
        out = []
        spread = self.lift_spread * half if self.slot == "lift" else self.hand_spread
        lift = np.zeros(3)
        if self.slot == "strike":       # higher up their chest, nearer its middle (past their arms)
            spread = self.hand_spread if self.strike_spread is None else self.strike_spread
            lift = np.array([0.0, 0.0, self.strike_up * float(m.geom_size[g][0])])
        for s in (spread, -spread):
            along = float(np.clip(s * (left @ axis), -half, half))
            if self.slot == "pull" and self.pull_mode == "pull":
                r = float(m.geom_size[g][0])
                out.append(c + along * axis - back * u + np.array([0.0, 0.0, self.pull_up * r]))
            elif self.slot == "pull":
                out.append(c + along * axis + np.array([0.0, 0.0, back]) + self.pull_over * u)
            else:
                out.append(c + along * axis - back * u + lift)
        return np.array(out)

    def _thrust_drive(self, env, spots, u3) -> np.ndarray:
        """strike's `thrust_mode` "state": (2,) bool, each hand driving (else reloading),
        switched by where the hand is (its gap to its spot along me -> them: the spot is
        where it just touches their surface) and whether it touches them."""
        d, hg = env.data, env.me.hand_geoms
        if self._thrust is None:
            self._thrust = [[False, env.t, d.geom_xpos[hg[h]].copy()] for h in (0, 1)]
        touch = self._hands_touching(env)
        for h in (0, 1):
            st = self._thrust[h]
            pos = d.geom_xpos[hg[h]]
            gap = float((spots[h] - pos) @ u3)                      # > 0: short of them
            speed = float((pos - st[2]) @ u3) / max(env.dt, 1e-6)   # the hand's speed toward them
            st[2] = pos.copy()
            if st[0]:
                # the drive ends on touching them (`thrust_stall` None) or, following through,
                # once the touching hand has stopped going in (under `thrust_stall` m/s)
                hit = touch[h] and (self.thrust_stall is None or speed < self.thrust_stall)
                if hit or env.t - st[1] >= self.thrust_drive_max:
                    st[0], st[1] = False, env.t
            else:
                back = gap >= self.thrust_back - self.thrust_tol or env.t - st[1] >= self.thrust_reload_max
                other = self._thrust[1 - h][0]
                steady = self.thrust_cp is None or self._cp_ahead <= self.thrust_cp
                if back and steady and not (self.thrust_alternate and other) and not touch[h]:
                    st[0], st[1] = True, env.t
        return np.array([self._thrust[0][0], self._thrust[1][0]])

    def _hands_touching(self, env) -> np.ndarray:
        """(2,) bool: each of A's hands touching B (any contact) or gripping them."""
        d, me, op = env.data, env.me, env.opp
        on = np.zeros(2, dtype=bool)
        hg = me.hand_geoms
        n = d.ncon
        if n:       # (all contacts at once: a Python loop over d.contact cost ~0.1 ms)
            g1, g2 = d.contact.geom1[:n], d.contact.geom2[:n]
            in1, in2 = np.isin(g1, op.geoms), np.isin(g2, op.geoms)
            for h in (0, 1):
                on[h] = bool(np.any(((g1 == hg[h]) & in2) | ((g2 == hg[h]) & in1)))
        fr = env.finish.frames[-1] if env.finish is not None and env.finish.frames else None
        if fr is not None:
            for h, g in enumerate(fr["grips"][0][:2]):
                on[h] |= g[0] >= 0
        return on

    def hand_hold_prior(self, env, a):
        """Within `hand_help_dist`: the hand target actions (A_TARGETS rows hand_l,
        hand_r) `hand_help` of the way toward each hand's spot (_hand_spots), moved
        by the slot's play: push's press, strike's thrusts, pull's slap down, lift's
        lift; the arms' effort; strike's and pull's grip open. Everything else the
        policy's own. None (no arm help): `no_arm_help_types`, or farther than `hand_help_dist`."""
        from .wrestler import A_GRIP, A_TARGETS
        d, w = env.data, env.me
        u = _toward(env, 0, d.xpos[env.opp.b["pelvis"]])
        self._update_balance(env, u)
        gap = float(np.linalg.norm(d.xpos[env.opp.b["pelvis"]][:2] - d.xpos[w.b["pelvis"]][:2]))
        still_pull = self.ep_type in self.still_types and self.still_after == "pull"
        if gap > self.hand_help_dist or (self.ep_type in self.no_arm_help_types and not still_pull):
            return None
        o, Rh, _ = w.heading(d)
        prior = np.full_like(a, np.nan)
        t0 = A_TARGETS.start
        u3 = np.array([u[0], u[1], 0.0])
        vb = d.subtree_linvel[env.opp.b["pelvis"]][:2]          # B's own motion, not A's walk in
        give = float(np.clip(-self.hand_yield * float(vb @ u), *self.hand_yield_max))
        give -= self._update_press(env, u)
        spots = self._hand_spots(env) - give * u3
        thrust = np.zeros(2)
        if self.slot == "strike":      # each hand in turn, half a cycle in
            if self.thrust_mode == "state":
                drive = self._thrust_drive(env, spots, u3)
            else:
                s = self.strike_beat(env)[0]          # the beat A sees (beat_obs)
                drive = np.array([s, -s]) > 0.0
            if self._helped:
                self._beat = (np.asarray(drive, dtype=bool).copy(), spots.copy())
            thrust = np.where(drive, self.thrust_depth, -self.thrust_back)
            spots = spots + thrust[:, None] * u3
            prior[A_GRIP] = -1.0         # open hands
        if self.slot == "pull" and self.pull_mode != "pull":   # open hands pressing down on their shoulders
            spots = spots - np.array([0.0, 0.0, self.pull_sink])
            prior[A_GRIP] = -1.0
        pull = 0.0
        if self.slot == "pull" and self.pull_mode == "pull":   # closed hands; once holding, the pull
            prior[A_GRIP] = 1.0
            # the pull starts from a hand on them (touching or holding) once they come on (B's
            # speed toward me at least `pull_come` m/s), or `pull_give` s after that first touch
            # (until 2026-11-19 from the first grip, waiting up to 1 s: A gave ground for 3 s
            # and walked itself out over the bales)
            if self._hold_t0 is None and (any(gr.active for gr in w.grips) or self._hands_touching(env).any()):
                self._hold_t0 = env.t
            coming = self._b_coming(env)
            if self._pull_t0 is None and self._hold_t0 is not None and (
                    coming or env.t - self._hold_t0 >= self.pull_give):
                self._pull_t0 = env.t
                self._pull_kind = "strafe" if coming or not self.pull_by_motion else "back"
                self._choose_pull_side(env)
            if self._pull_t0 is not None:
                pull = float(np.clip((env.t - self._pull_t0) / self.pull_time, 0.0, 1.0))
                left3 = np.array([-u[1], u[0], 0.0])
                if self._pull_kind == "back":
                    spots = spots + pull * (np.array([0.0, 0.0, -self.still_pull_down]) - self.still_pull_in * u3)
                else:
                    spots = spots + pull * (np.array([0.0, 0.0, -self.pull_down]) - self.pull_in * u3
                                            + self._pull_side * self.pull_across * left3)
        if self.spot_parts.get(self.slot) == "mawashi":
            prior[A_GRIP] = 1.0          # closed: grip_allow keeps it to the belt
        if self.slot == "lift":
            from .wrestler import A_HEIGHT, A_PELVIS
            held = self._on_belt(env) and all(g.active for g in w.grips)
            if not held:
                self._lift_t0 = None
            elif self._lift_t0 is None:
                self._lift_t0 = env.t
            if self._lift_t0 is not None:
                lift = float(np.clip((env.t - self._lift_t0 - self.lift_gather) / self.lift_time, 0.0, 1.0))
                spots = spots + lift * (np.array([0.0, 0.0, self.lift_up]) - self.lift_in * u3)
                prior[A_HEIGHT] = self.lift_sink + lift * (self.lift_height - self.lift_sink)
                prior[A_PELVIS] = self.lift_pitch * lift
        for h, p in enumerate(spots):
            off = (p - o) @ Rh - w.t_center[h] - w.target_offset[h]
            off[1] *= w.mirror_y[h]
            spot = np.clip(np.where(off >= 0, off / w.t_pos[h], off / w.t_neg[h]), -self.hand_reach, self.hand_reach)
            own = a[t0 + 3 * h:t0 + 3 * h + 3]
            prior[t0 + 3 * h:t0 + 3 * h + 3] = own + self.hand_help * (spot - own)   # (x the hand-hold, in shape_action)
        # the arms' effort (A_EFFORT hand_l, hand_r; effort = (a + 1) / 2): at least
        # `hand_effort`, so the arms hold the spots up against gravity, and toward full by
        # the press's share of its top x the balance share (a deep target on a slack arm
        # barely pushes)
        from .wrestler import A_EFFORT
        k = min(self._press / self.press_max, 1.0) * self.press_level
        if self.slot in ("strike", "pull", "belt", "lift"):   # strikes, slaps and holds: full
            k = self.press_level
        if self.slot == "pull" and self.pull_mode == "pull":      # reaching: hand_effort; pulling: full
            k = pull
        goal = 2.0 * (self.hand_effort + (1.0 - self.hand_effort) * k) - 1.0
        e = a[A_EFFORT.start:A_EFFORT.start + 2]
        prior[A_EFFORT.start:A_EFFORT.start + 2] = np.maximum(e, goal)
        if self.slot == "pull" and self.pull_mode == "pull" and self.pull_feet > 0.0 and self.tracker.t_contact > 0.0:
            for i in (2, 3):             # EFFECTORS foot_l, foot_r: x, forward (`pull_feet`)
                j = t0 + 3 * i
                prior[j] = a[j] * (1.0 - self.pull_feet)
        return prior

    def _update_balance(self, env, u):
        """`press_level`: 1 while my capture point is over my feet, easing to 0 as it
        goes `press_back` behind them (away from B: my own push sending me back)."""
        d, w = env.data, env.me
        com = d.subtree_com[w.b["pelvis"]]
        cp = com[:2] + d.subtree_linvel[w.b["pelvis"]][:2] / np.sqrt(9.81 / max(float(com[2]), 0.3))
        mid = 0.5 * (d.site_xpos[w.site["foot_l"]] + d.site_xpos[w.site["foot_r"]])[:2]
        back = -float((cp - mid) @ u)                          # > 0: behind my feet, away from B
        self._cp_ahead = -back
        lo, hi = self.press_back
        self.press_level = float(np.clip((hi - back) / max(hi - lo, 1e-6), 0.0, 1.0))

    def _update_press(self, env, u) -> float:
        """Step the arm help's press (m into B; see `push_goal`) and return it. 0 outside
        `press_slots`; eases back to 0 while no hand is on them."""
        if self.slot not in self.press_slots:
            self._press = 0.0
            return 0.0
        d, w, dt = env.data, env.me, env.dt
        if not self._hands_touching(env).any():
            self._press = max(0.0, self._press - self.press_rate * dt)
            return self._press
        fr = env.finish.frames[-1] if env.finish is not None and env.finish.frames else None
        push = 0.0 if fr is None else float(fr["push"][0].sum()) / (w.body.mass * 9.81)
        goal = self.push_goal * self.press_level
        err = float(np.clip((goal - push) / self.push_goal, -1.0, 1.0))
        self._press = float(np.clip(self._press + self.press_rate * dt * err, 0.0, self.press_max))
        return self._press

    def _full_pay(self) -> float:
        """The most one step pays (every term at its top: alive, progress, hands on, face, style)."""
        low = self.low_pay if self._low else 0.0
        return 0.1 + 0.4 + self._hands_pay() + 0.1 + float(clamp(self.style, 0.0, 2.0)) * (self.shape_max + low)

    def _stay_pay(self) -> float:
        """A step standing on them, both hands on, facing: alive, hands on, face."""
        return 0.1 + self._hands_pay() + 0.1

    def _hands_pay(self) -> float:
        """Both hands on them, a step (none in dodge: evaluate pays no hands-on there)."""
        return 0.0 if self.slot in self.no_hands_pay_slots else 2 * self.hand_on

    def _rest(self, env, per_step: float) -> float:
        """`per_step` for the rest of the episode, discounted."""
        n = max(0, int(round((self.max_time - env.t) / env.dt)))
        return per_step * (1.0 - self.gamma ** n) / (1.0 - self.gamma)

    def _progress_score(self, env) -> float:
        d, B = env.data, env.opp
        if self.slot == "pull":       # tipping toward me (their chest's forward axis going down)
            return -float(d.xmat[B.b["chest"]].reshape(3, 3)[2, 0])
        if self.slot == "dodge":      # once past me: them carrying on along their line
            if not self.tracker.passed or self.tracker.line is None:
                return None
            return float(d.xpos[B.b["pelvis"]][:2] @ self.tracker.line) / env.cfg.ring_radius
        return float(np.hypot(*d.xpos[B.b["pelvis"]][:2])) / env.cfg.ring_radius

    def evaluate(self, env):
        from . import kimarite
        self.terms = {}
        d = env.data
        me_lost = env.fell(0, self.allowed_floor(env)) or env.events["out_of_ring"][0] or env.fouled(0)
        b_lost = env.fell(1) or env.events["out_of_ring"][1]
        info = {"slot": self.ep_type, "advancing": float(self._advancing)}
        self._shikiri_info(info)
        if me_lost or b_lost:
            info.update(self.tracker.descriptors(env.t))
            info["hands_on"] = self._hands_on_steps / max(self._steps, 1)
            if me_lost:
                # and the rest of the episode's stay pay, as a win collects the rest at
                # full pay (until 2026-11-19 win_bonus alone: under a second of the shaping
                # A earned while alive, so falling episodes paid as well as standing ones)
                r = -(self.win_bonus + self._rest(env, self._stay_pay()))
                info.update(win=False, loss=True, foul=bool(env.fouled(0)))
            else:
                kim, feats = kimarite.classify(env, 0)
                win = self.tracker.fits(kim, feats)
                off = 1.0 if self.ep_type in self.off_slot_kept else float(self.off_slot_rest)
                r = (self.win_bonus + self._rest(env, self._full_pay())) if win else off * self._rest(env, self._stay_pay())
                info.update(win=bool(win), loss=False, kimarite=kim)
                if self.slot == "dodge":
                    info["dodge_aside"] = float(self.tracker.turned_aside)
            self.terms = {"outcome": r}
            return r, True, info
        bal, binfo = balance_reward(env, height_frac=0.7)
        shape = self.tracker.step(env, bal)
        score = self._progress_score(env)
        prog = 0.0 if self._prev is None or score is None else float(np.clip((score - self._prev) / env.dt, -1, 1))
        self._prev = score
        # hands on them (until 2026-11-19: 0.2 x exp(-|hands' midpoint - their middle| / 0.5),
        # most of it earned by a chest charge with the hands 30 cm off)
        spots = self._hand_spots(env)
        dist = np.linalg.norm(spots - np.array([d.site_xpos[env.me.site[h]] for h in ("hand_l", "hand_r")]), axis=1)
        phi = self.hand_phi * float(np.sum(np.exp(-dist / self.hand_scale)))
        hand_pay = self.slot not in self.no_hands_pay_slots
        reach = self._hand_phi.step(env, phi if self.slot != "dodge" else 0.0)   # (strike keeps the reach)
        on = self._hands_touching(env)
        hands = self.hand_on * float(on.sum()) * hand_pay
        self._hand_run = self._hand_run + env.dt if on.any() else 0.0
        if self.slot in self.long_touch_slots and self._hand_run > self.long_touch_grace:
            hands -= self.long_touch_w
        self._steps += 1
        self._hands_on_steps += bool(on.any())
        info["hands_on"] = self._hands_on_steps / self._steps
        face, _ = _face_and_gaze(env)
        style = float(clamp(self.style, 0.0, 2.0)) * shape
        low = float(clamp(self.style, 0.0, 2.0)) * self._low_terms(env, info)
        # (0.2 x bal until 2026-11-19: see OpponentStage.evaluate; bal still gates
        # strike's pay in the slot tracker, so flailing blows don't pay)
        # standing pay (alive, face, the low stance) only from first touch (`stand_pay_touched`)
        stand = 1.0 if (not self.stand_pay_touched or self.slot == "dodge" or self.tracker.t_contact > 0.0) else 0.0
        low *= stand
        r = stand * (0.1 + 0.1 * face) + 0.4 * prog + reach + hands + style + low
        self.terms = {"style": style, "progress": 0.4 * prog, "hand_reach": reach, "hands_on": hands}
        if self._low:
            self.terms["low"] = low
        self._task_term(r)
        info.update(binfo)
        if env.t >= self.max_time - 1e-6:
            info.update(win=False, loss=False, **self.tracker.descriptors(env.t))
        return r + self.posture_terms(env), False, info


class DrillsAll(Drills):
    """drills_simple's slots plus belt (a belt grip, then out) and strike (open-hand
    blows that drain them) and dodge (B charges in a straight line: step aside and let
    it run itself out; see Drills) and lift (lift them by the belt: paid on the share
    of their weight carried, strategies.SlotTracker._carry). pull also pulls down a
    standing B: episode type "pull_still" (`type_slots`; strategy code pull, B never
    advancing, its own difficulty), "pull" keeping B walking in; the pull shaping adds the
    yank (`pull_yank`: my grips pulling them toward me, strategies.SlotTracker._yank),
    paid before they move.
    And the low stance (Drills.low_share) asked for in a share of episodes, any slot."""
    name = "drills_advanced"
    slots = ("push", "pull", "belt", "strike", "dodge", "lift")
    # the new slots' arm help is imitated from the start (docs/hand_holds.md); dodge has none,
    # nor belt since 2026-11-23: its help is the sticky belt (`snap_types`). Its arm help won
    # 5/10 helped (20M snapshot) but the policy's walk-in knocked B over before the hands got
    # there, and the wins taught the arms through imitation only. Unhelped, the policy already
    # grips (B's forearms, arms, belly by 0.5-1 s) and a hand came within 10 cm of the mawashi
    # in 12 of 14 failed gate episodes; a hand on the belt then won 7 of 8 (its charge finishes
    # as yoritaoshi). Probe (20M snapshot, gate dials, unhelped, seeds 6000-6031): latching from
    # 0 / 6 / 10 cm / 10 cm moving flesh holds over: 1 / 8 / 10 / 12 of 32 wins, no seed lost
    # pull_still: its brake cue is self-distilled (help_mode "cues", as pull's), so "imitate" too.
    # dodge: since 2026-11-23 (evening) the let-go (Drills.hh_letgo: hands open past a brief touch),
    # imitated, unhelped steps labelled
    # belt: since 2026-11-23 (late) its arm script (hands to the belt's sides, closing there) is a
    # label on every belt step, never carried out (`label_only_types`); the sticky belt stays its
    # help. The sticky belt alone won 109/128 at hand-hold 1 after ~10M steps of it but 10/128 at
    # hand-hold 0 and 7/128 at the gate (13:25 snapshot, seeds 8000-8127; the 20M one 11): the
    # hands were no nearer the belt (gate: median closest 8.6 cm, against 5.7; flesh held in 97%),
    # since a hand closing near the belt won helped and grabbed their belly unhelped
    action_help = {**Drills.action_help, "strike": "imitate", "lift": "imitate", "pull_still": "imitate",
                   "dodge": "imitate", "belt": "imitate"}
    snap_types = ("belt",)
    # leg_grab (2026-11-23): lift's leg grab (ashitori / komatasukui) against the standing B, judged by
    # the legs rule; off (`types_off`) until its help (the sticky thigh, scripts/leg_lab.py) is in
    type_slots = {"pull_still": "pull", "leg_grab": "lift"}
    legs_types = ("leg_grab",)
    types_off = ("leg_grab",)
    # strike's B stands (since 2026-11-23): advancing, goto_opponent's policy held A by its grips
    # 59-94% of the time and the helped strike won 5 of 30 against it (A, held, toppled forward
    # into it), 22 of 30 against the standing B (scripts/strike_lab.py, gate dials, help forced).
    # An advancing B comes back once strike is learnt, better one that doesn't grab
    standing_types = ("strike", "leg_grab")
    # no arm help for pull_still yet: no help tried wins it. Probe 2026-11-22 (drills_simple
    # latest, gate dials, seeds 5000-5047): the walk-back pull (`pull_by_motion`'s "back") 0/48,
    # the strafe pull 0/48, starting within reach (`still_start` 0.85 m) 1/48: the policy's walk
    # in drives the standing B back and over (oshitaoshi / tsukitaoshi) before or through the pull
    no_arm_help_types = (*Drills.no_arm_help_types, "pull_still")
    # its help is the brake cue (Drills.still_brake), self-distilled as pull's cues are, unhelped
    # steps labelled too
    # strike's labels are its grip alone (`label_grip_only`, since 2026-11-23, late): open hands
    # whenever the help would act, the thrusts' timing left to the policy. With the help faded
    # (hand_hold 0 from difficulty 0.5) every blow was a fist (73 of 73, 20 gate episodes at 0.77)
    label_types = ("pull", "pull_still", "strike", "dodge", "belt")
    label_grip_only = ("strike",)
    label_only_types = ("belt",)
    still_press = 0.5                # B presses back once touched; the gate's (the dial's top: ladder 1 -> 0.5)
    pull_advance = 1.0              # "pull" B walking in; standing B is "pull_still"
    pull_yank = 0.6
    low_share = 0.3
    # off-slot finishes pay nothing more (since 2026-11-23) but in push and own. Gate replays
    # (latest at 20M, 120 episodes): whatever the slot, the policy walked in and knocked B over
    # chest first (belt 9 of 15, strike 8, dodge 9, lift 12, pull_still 9 of 10), and the rest
    # at stay pay made that +50 to +90 a episode against -20 to -30 for falling: a safe answer
    # to every slot. Now it ends the episode with only what was earned so far
    off_slot_rest = 0.0
    off_slot_kept = ("push", "own")

    # lift's hand-hold (since 2026-11-23). Until then it was the lift lab's plan as an imitated
    # arm help, which won 0 of 10 helped (20M snapshot): both hands held the belt in 1 of 10,
    # the policy's walk-in having B down 0.4-0.9 s after the first hand caught, and the plan
    # needs ~1.4 s from there. None of it sets the policy's action (PPO's credit stays its
    # own, nothing to imitate); in helped lift episodes:
    # - the close start (`lift_close`): belly to belly, `lift_close_gap` m between the trunks'
    #   fronts (belt, belly, chest), so there is no walk-in to knock B over. From there the
    #   policy closed its hands on the belt itself (0.24 s in one smoke episode). A scripted
    #   lead-in reaching for the belt was tried and dropped (2026-11-23): held in place, a
    #   heavy body's hands stopped 25-30 cm short, round its own belly, at any wrap of the
    #   spots, latching in 0-4 of 12 starts for every eval body but tiny
    # - the sticky belt (Drills.snap_types, belt's help): a closing hand near their mawashi
    #   latches onto it, in every lift episode, fading with the hand-hold
    # - the lift assist (`lift_assist`): while my hands hold them, each hold's upward pull on B
    #   is matched by K x it more, at its anchor (K = `lift_assist` x the hand-hold). No lift
    #   from the policy, no assist. Scripted probe (the lift lab's placement and the old plan,
    #   9 eval-body pairs): K 1 took tiny / tiny, tall_light / tall_light and median / tiny
    #   from carried 0.50-0.55 (yoritaoshi, uwatenage) to 0.83-0.94 and tsuriotoshi; K 2 made
    #   A fall in 3 of 5. giant and short_heavy lifting their own size never got both hands
    #   on (nor in the lift lab)
    lift_close = True
    lift_close_gap = (0.0, 0.06)     # m between the trunks' fronts
    # K at full hand-hold. Probe (20M snapshot, helped, seeds 7000-7015, with the belt's
    # sticky holds tearing only the snap radius further out): K 0 / 1 / 1.5 / 2 won
    # 0 / 13 / 15 / 15 of 16 (2: 4 of them tsuriotoshi). Tried and dropped (on the holds before
    # that change, K 1 winning 5): a back-stop pushing my pelvis back once my centre of mass was
    # 10 cm ahead of my feet (the policy leans in and drives B over backwards): 5 and 3 of 16;
    # the assist matching each hold's whole pull (toward me too), not only its lift: 0 of 16
    lift_assist = 2.0
    action_help = {k: v for k, v in action_help.items() if k != "lift"}
    no_arm_help_types = (*no_arm_help_types, "lift", "leg_grab")   # (leg_grab: no arm help; its hand
                                     # spots still lift's mawashi ones until the sticky thigh is in)
    snap_types = (*snap_types, "lift")
    # The assist's gate (`lift_gate`, since 2026-11-23): the assist fades out while I drive
    # toward them, my root's speed toward their pelvis from `lift_gate_v[0]` (full) to
    # `lift_gate_v[1]` m/s (none), until they have been carried `lift_gate_carried` of their
    # weight; from then on it is on whatever I do (walking them out, tsuridashi). The policy
    # (snap_da_gate, the ladder's dials) walked at them at 0.4 m/s from 0.2 s, carried 0.02,
    # and the full assist made the lift on the way (0.86 carried walking at 0.6 m/s); a faded
    # one doesn't, B driven over before they are lifted: helped, ungated, 27 / 8 / 0 of 32 at
    # hand-hold 1 / 0.5 / 0.25 (seeds 7200-7231). Gated, the lift has to come planted: 15 of
    # 32 at full help (the walk-first episodes now fail, as they would faded). A latch that
    # let go when they sank back under 0.25 / 0.1 carried won 10 / 13 (the share dips between
    # holds just as the walk starts); unlatched, 6.
    lift_gate = True
    lift_gate_v = (0.1, 0.35)
    lift_gate_carried = 0.6
    _gate_open = False
    _assist_k = 0.0
    _assist_now = 0.0                # N, the assist's push up on B in the last physics step (replay rows)

    def reset(self, env, rng):
        super().reset(env, rng)
        self._assist_k, self._assist_now, self._gate_open = 0.0, 0.0, False
        if self.ep_type == "lift" and self._helped:
            self._assist_k = float(self.lift_assist * np.clip(self.hand_hold_level(), 0.0, 1.0))
            if self.lift_close:
                self._close_start(env, rng)

    def _close_start(self, env, rng):
        """The close start (see `lift_close`): the pair moved belly to belly along the
        line between them, `lift_close_gap` m between their trunks' fronts."""
        A, B, d, m = env.me, env.opp, env.data, env.model
        pa, pb = d.xpos[A.b["pelvis"]][:2].copy(), d.xpos[B.b["pelvis"]][:2].copy()
        u = pb - pa
        u /= max(float(np.linalg.norm(u)), 1e-6)
        mid = 0.5 * (pa + pb)
        yaw = float(np.arctan2(u[1], u[0]))

        def place(sep):
            A.set_pose(d, xy=mid - 0.5 * sep * u, yaw=yaw)
            B.set_pose(d, xy=mid + 0.5 * sep * u, yaw=yaw + np.pi)
            mujoco.mj_forward(m, d)
            mujoco.mj_subtreeVel(m, d)

        def front(w, v):    # how far the trunk (belt, belly, chest) reaches in front of the pelvis, m
            p = d.xpos[w.b["pelvis"]][:2]
            return max(float((d.geom_xpos[g][:2] - p) @ v) + float(m.geom_size[g][0])
                       for g in (w.mawashi_geom, m.geom(w.p + "abdomen").id, m.geom(w.p + "chest").id))
        place(1.5)          # (apart, to measure the fronts)
        place(front(A, u) + front(B, -u) + float(rng.uniform(*self.lift_close_gap)))
        self.tracker = type(self.tracker)(env, self.slot or "own", yank=self.pull_yank, gamma=self.gamma,
                                          legs=self.ep_type in self.legs_types)

    def perturb(self, env, dt):
        """The lift assist (`lift_assist`): each of my holds on B lifts them K x as much
        again, at its anchor (a hold pulls B by minus its force on my hand)."""
        super().perturb(env, dt)
        self._assist_now = 0.0
        if self._assist_k <= 0.0:
            return
        d, m, A, B = env.data, env.model, env.me, env.opp
        k = self._assist_k * self._gate(env)
        if k <= 0.0:
            return
        for g in A.grips:
            if g.active and g.body in B.body_ids and g.force[2] < 0.0:
                p_a = d.xpos[g.body] + d.xmat[g.body].reshape(3, 3) @ g.local
                up = -k * float(g.force[2])
                self._assist_now += up
                mujoco.mj_applyFT(m, d, np.array([0.0, 0.0, up]), np.zeros(3),
                                  p_a, g.body, d.qfrc_applied)

    def _gate(self, env) -> float:
        """The assist's share let through (`lift_gate`): 1 standing or once they have been
        carried (for the rest of the episode), falling to 0 as my root's speed toward them rises through `lift_gate_v`."""
        self._gate_open = self._gate_open or getattr(self.tracker, "carried", 0.0) >= self.lift_gate_carried
        if not self.lift_gate or self._gate_open:
            return 1.0
        d, A, B = env.data, env.me, env.opp
        u = d.xpos[B.b["pelvis"]][:2] - d.xpos[A.b["pelvis"]][:2]
        u = u / max(float(np.linalg.norm(u)), 1e-6)
        v = float(d.qvel[A.root_d:A.root_d + 2] @ u)
        lo, hi = self.lift_gate_v
        return float(np.clip((hi - v) / (hi - lo), 0.0, 1.0))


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


from . import recover as _recover  # noqa: E402  (Recover's helpers and docs)
class Recover(HarderPerturbed):
    __doc__ = _recover.__doc__
    name = "recover"
    max_time = 6.0
    push_share = 0.0
    shikiri_share = 0.0
    low_start = 1.0                 # always crouched to the asked-for height first
    free_time = 2.0                 # s from the start with no pay for keeping still or the hip height (catch footsteps are free)
    height_back = 1.0               # s over which the height pay then fades back in
    rescue = 0                      # diagnostic only (recover.Rescue): 1 snaps a catch foot in when falling
    rescue_set: dict = {}           # its knobs (Rescue's arguments)
    tip_k = 0.35
    lean_force = _recover.LEAN_TOP
    angle_max = 30.0                # deg
    reach_max = 0.30                # m
    release = 0.0                   # angled's added tip past difficulty 1 (recover.release; 0 at the gate)
    cap_phi = 10.0                  # capture shaping (recover docstring): its potential's top,
    cap_scale = 0.1                 # x leg length of XCoM past the feet to fall to 1 / e of it
    gamma = 0.99                    # train.py's PPO gamma
    grav_min = 0.5                  # the hand-hold: gravity x this at full help (recover docstring)
    footstep_plan = 0               # the planned-footstep reward (recover.FootstepPlan; 1 on): off since 2026-11-21, it changed nothing
    footstep_plan_set: dict = {}    # its knobs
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
        self._rescue = _recover.Rescue(**self.rescue_set) if self.rescue else None
        self._plan = _recover.FootstepPlan(gamma=self.gamma, **self.footstep_plan_set) if self.footstep_plan else None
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

    def perturb(self, env, dt):
        super().perturb(env, dt)
        if self.rescue:             # (its swing mode pulls a foot every substep)
            self._rescue.substep(env)

    def shape_action(self, env, a):
        a = super().shape_action(env, a)
        if self.rescue:             # the diagnostic super power (recover.Rescue), never in training
            a = self._rescue.act(env, a, env.t - self._t0)
        return a

    def assist_level(self) -> float:
        return 0.0                  # nor its training wheels

    def footstep_plan_now(self, env):
        return None if self._plan is None else self._plan.row()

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
        if self._plan is not None:      # the planned catch footstep (recover.FootstepPlan)
            s_plan, b_plan = self._plan.update(env, el)
            self.terms["footstep_plan"], self.terms["footstep_bonus"] = s_plan, b_plan
            shaping += s_plan + b_plan
        return r + shaping, done, info


STAGES = {cls.name: cls for cls in [
    Stand, ShikiriRise, StandPerturbed, WalkForward, WalkBackward, Strafe, WalkPerturbed, CrouchWalk, HarderPerturbed,
    Run,
    Recover, GotoFacing, GotoOpponent, Drills, DrillsAll,
    GotoGaze,
    StaticOpponent, Sumo, Economy]}
CURRICULUM = list(STAGES)


def make_stage(name: str, **kw) -> Stage:
    return STAGES[name](**kw)


HELP_KINDS = ("imitate", "blend")    # and "unimitated: WHY" (Stage.action_help)


def help_problems(stage: str, imitate: float, helped: bool = True) -> list[str]:
    """Why training `stage` this way would waste or mis-teach its action help (Stage.action_help;
    docs/hand_holds.md), [] if nothing: a declaration that isn't "imitate", "blend" or
    "unimitated: <why>", or an "imitate" help trained without imitation (`imitate` is
    train.py's --imitate, the rung's `imitate`; `helped`: the hand-hold dial is on). Checked by
    train.py at start and ladder.py for every rung before it climbs."""
    out = []
    cls = STAGES[stage]
    for kind_of, kind in cls.action_help.items():
        if kind in HELP_KINDS:
            continue
        if not (isinstance(kind, str) and kind.startswith("unimitated:") and kind[len("unimitated:"):].strip()):
            out.append(f"{stage}: action_help[{kind_of!r}] = {kind!r}: say \"imitate\", \"blend\" or \"unimitated: <why>\"")
    imitated = [t for t, kind in cls.action_help.items() if kind == "imitate"]
    for t in cls.label_types:
        if cls.action_help.get(t, cls.action_help.get("*")) != "imitate":
            out.append(f"{stage}: label_types has {t!r}, whose help isn't declared 'imitate' in action_help")
    if cls.label_types and imitate <= 0:
        out.append(f"{stage}: labels unhelped {', '.join(cls.label_types)} steps (label_types), but imitation is "
                   f"off (train.py --imitate, the rung's `imitate`)")
    if helped and imitated and imitate <= 0:
        out.append(f"{stage}: the hand-hold overrides the policy's actions in {', '.join(imitated)} episodes and is "
                   f"declared imitated, but imitation is off (train.py --imitate, the rung's `imitate`): helped "
                   f"wins would teach those actions nothing")
    return out
