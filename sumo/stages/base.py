"""sumo.stages.base: the Stage base class, the command layout (C_*), the shikiri / low poses and shared helpers."""
from __future__ import annotations

import math

import numpy as np

from ..body import SceneSpec
from ..env import BEAT_OBS, CMD_DIM, HEIGHT_OBS, POSE_OBS, PUSH_PRIV, STRAT_K, tag_src
from ..mathutil import clamp
from ..shaping import close_all
from ..wrestler import A_GAIT, N_ACTIONS_PRE_ROLL


# Drills: pull's tip potential at a full tip (the old rate's 0.4 x d/dt at 50 Hz, as a potential)
PULL_TIP_PHI = 20.0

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
    from ..shikiri import shikiri_pose
    got = shikiri_pose(w)
    return got if got is not None else (SHIKIRI_POSE, SHIKIRI_PITCH)


def blend_pose(w, pose: dict, alpha: float) -> dict:
    """Joint angles alpha of the way from the neutral stance to `pose` (a shikiri's girdle angles from 0, rest)."""
    nominal = dict(zip(w.joint_names, w.q_nom))
    return {n: (1 - alpha) * nominal.get(n, 0.0) + alpha * v for n, v in pose.items()}


# everything a locomotion stage can ask for, in the order the live viewer numbers them
GOALS = {"still": "stand still", "forward": "walk forward", "backward": "walk backward",
         "strafe_left": "strafe left", "strafe_right": "strafe right"}
# plain names for episode types that aren't a goal of their own (docs/glossary.md "Episode type")
TYPE_LABELS = {**GOALS, "strafe": "strafe", "shikiri": "shikiri rise"}


def type_label(t: str) -> str:
    return TYPE_LABELS.get(t, t.replace("_", " "))


def _yaw_of(w, d) -> float:
    return w.heading(d)[2]




def _wrap(a):
    return (a + np.pi) % (2 * np.pi) - np.pi


ACTION_BOUND_WEIGHT = 0.05   # per (unit beyond +-1)^2, summed over action dims
# held tension (Stage.posture_terms "cocon"): per step, per unit of mean effort over the free level (~-0.02 a
# step at the 2026-11-30 policy's tension, 1-4% of the rehearsed stages' reward per step, about twice the
# torque-based effort term), and the effort it leaves free (resting tone; the run rung's --trunk-floor 0.3,
# so the two don't pull against each other). Added 2026-12-01: stiffness was free (the effort cost reads
# the torque produced), so the policy held its arms at effort ~0.93 everywhere though 0.5 costs it nothing
# (runs/probe/human/gains_probe.py a05 / a02)
COCON_W, COCON_FREE = 0.04, 0.3
# locked joints (posture_terms "lock_knee" / "lock_elbow", added 2026-12-04; lock_units).
# The H 1 policy (scripts/lock_check.py, runs/probe/lock/baseline_rise_c14.txt) landed ~1 in 8 of recover's
# and the run's footsteps on a straight knee, the stop then taking up to ~160 N m, and hung its elbows within
# 3 deg of straight 70-95% of the time in every stage but recover (zero actions hold both at ~20 deg). The
# effort cost reads muscle torque, so a stop carrying the load was free.
# Knees: the straight stop's constraint torque over LOCK_TAU x mass / 75 kg (~107 N m on the 160 kg median),
# capped at LOCK_CAP, a unit per knee: ~1 for a stance knee on its stop, ~1.5 for the H 1 run's hard locked
# landings (p95 157 N m). Elbows: (1 - angle / LOCK_ELBOW_FREE)^2 inside the last 8 deg, 1 an elbow dead
# straight (a brief touch at the end of a thrust costs little, an arm hung straight all along does).
# Weights per unit a step: both elbows straight cost 0.02, the cocontraction cost's weight; a locked stance
# knee 0.05.
LOCK_TAU, LOCK_CAP, LOCK_ELBOW_FREE = 50.0, 3.0, math.radians(8.0)
LOCK_KNEE_W, LOCK_ELBOW_W = 0.05, 0.01
# The stretch pain (posture_terms "hip_pain", docs/hip_envelope.md part 3): per hip joint and side, the capsule's
# toe torque over its peak plus the envelope's hard end's torque over LOCK_TAU x mass / 75 kg (capped at
# LOCK_CAP), hip_envelope.HipEnvelope.pain_units; only on a body with the envelope. 0 until its own A/B, after
# the envelope's: walking and standing pay to stay off the end, a shiko pays because the move is worth more.
HIP_PAIN_W = 0.0
# The hands asked past the arm's reach (which holds an elbow dead straight whatever the action does) had a cost
# of their own, "lock_reach", 2026-12-04 to 2026-12-05: at 0.005 and then 0.02 a unit (0.2 m), with the hands'
# dims out of the anchor, it brought the hands from ~20 cm to ~15 cm past reach standing and walking and then
# stalled: there the policy's exploration noise lands past reach and moves nothing, inside it the noise shakes
# the arms and costs falls. The targets are clamped to reach instead (body_tune.BodyTune.reach_inset).


def lock_units(knee_tau, elbow_angle, mass_scale: float, elbow_free: float = LOCK_ELBOW_FREE) -> tuple[float, float]:
    """The locks cost's units before its weights: (knees, elbows), each summed over both sides.
    knee_tau: N m on each knee's straight stop (averaged over the control step); elbow_angle: rad
    from straight; elbow_free: the angle from which an elbow costs nothing (LOCK_ELBOW_FREE, or the
    bent-elbow switch's)."""
    k = np.minimum(np.asarray(knee_tau, float) / (LOCK_TAU * mass_scale), LOCK_CAP)
    e = np.maximum(1.0 - np.asarray(elbow_angle, float) / elbow_free, 0.0) ** 2
    return float(np.sum(np.maximum(k, 0.0))), float(np.sum(e))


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
    head_acc_scale = 0.0      # m/s^2: over 0, this stage's head_jitter_scale in place of the config's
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

    def apply_help(self, env, a: np.ndarray, prior: np.ndarray, k: float, full: bool = False,
                   src: str = "help") -> np.ndarray:
        """The action carried out: the policy's `a` blended `k` of the way toward the help's
        `prior` (NaN: the policy's own), or replaced by it outright (`full`, k = 1). Every
        action help goes through here: it sets `steering` and `_help_k`, and, where this
        episode type's help is declared "imitate", leaves the step's imitation target in
        `_imitate` (tagged `src`, env.tag_src)."""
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
            self._imitate = tag_src(imi, src)
        return out

    # DAgger labels (Ross et al. 2011; docs/hand_holds.md): in these episode types (each declared
    # "imitate"), unhelped steps too leave the help's action as an imitation target, without
    # carrying it out (`label_help`), so the imitation also covers the states the policy reaches
    # on its own, not only those the help steered it into; `label_weight`: their share of a
    # helped step's pull in the imitation loss (symmetric_ppo, a row's "weight")
    label_types: tuple = ()
    label_grip_only: tuple = ()     # of label_types: label only the grip (Drills' strike)
    label_weight = 0.5
    label_weights: dict = {}        # per episode type, over label_weight (Drills' strike: 1)

    def label_help(self, env, a: np.ndarray, prior: np.ndarray | None, src: str = "label"):
        """An unhelped step of a `label_types` episode: the help's action `prior` (NaN where it
        leaves the policy alone, None: nothing to say here) left as a weighted imitation
        target (tagged `src`, env.tag_src); the policy's action `a` is carried out unchanged."""
        if prior is None or self.ep_type not in self.label_types or self.help_kind() != "imitate":
            return
        imi = self.imitation(env, prior, a)
        imi["action"] = np.asarray(imi["action"]).astype(np.float32)
        imi["weight"] = float(self.label_weights.get(self.ep_type, self.label_weight))
        imi["label"] = True               # (symmetric_ppo: a label, whatever its weight)
        self._imitate = tag_src(imi, src)

    def caps_free(self, env) -> tuple | None:
        """Action dims CAPS's smoothness term leaves alone on this step (info["caps_free"], train.py's
        ImitateCallback -> SymmetricPPO.note_caps_free), or None for none: a move that must change fast
        (Drills' strike strokes)."""
        return None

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
    # Early cut (2026-12-04, on since; training only): a stage whose success is settled
    # well before max_time sets `cut` in task_reward, and SumoEnv ends the episode there as a
    # timeout (truncated, not terminated), so the rollouts bootstrap the rest with the critic's
    # value (worker_rollouts: as at max_time), no reward of ours standing in for it. `cut_keep` of
    # the episodes (drawn by `cut_draw` at reset) run on to max_time, keeping the critic's value of
    # what comes after grounded in real returns; judged episodes are never cut.
    early_cut = True
    # the reach inputs (2026-12-08; env REACH_OBS): off (runs from before, `apply_switches`), the block
    # stays zero, so a policy's (zero) weights on it get no gradient and it acts and learns as before it existed
    reach_obs = True
    # the opponent's skeleton (2026-12-08; env OPP_SEG_OBS): off, zero, as reach_obs
    opp_segs = True
    # my own skeleton as positions (2026-12-08; env SELF_SEG_OBS): off, zero, as reach_obs
    self_segs = True
    cut_keep = 0.25
    cut = False
    _cuttable = False
    ep_type: str | None = None
    pending_type: str | None = None   # already drawn by SumoEnv.reset (per-type dials)

    # Rise pace label (2026-12-04, 0: off): from a shikiri start
    # (`_paces`), the feet's height targets (heading frame, relative to the pelvis: the legs'
    # extension, so the rise) are labelled toward a track that follows the policy's own command
    # but extends at most `rise_pace` m/s, for `pace_window` s. The policies learned "stand at
    # once" on the old body, whose 2.5 m/s target slew paced it into a rise; on the human body
    # (15 m/s) that command launches the body off the clay at ~2.2 m/s (rise_measure, 2026-12-04).
    # A label (weight `pace_weight`, merged into the intent label's row), nothing carried out:
    # the policy's targets still go where it asks. Only steps asking faster than the track are
    # labelled, and only those two dims.
    rise_pace = 0.7                  # m/s
    pace_window = 1.5                # s from the start
    pace_weight = 1.0                # (0.5 for the retrain's chunks 8-11: the launch slowed only 2.36 -> 2.17 m/s)
    _pace_z = None

    def _paces(self) -> bool:
        """Does this episode start from shikiri (the rise the pace label paces)?"""
        return False

    def pace_row(self, env, pre: np.ndarray) -> dict | None:
        """This step's rise pace label (see `rise_pace`), or None. `pre`: the feet's height
        targets before this step's action (the track's start on an episode's first step)."""
        if self.rise_pace <= 0.0 or not self._paces() or env.t > self.pace_window:
            return None
        from ..wrestler import A_TARGETS, N_ACTIONS
        w = env.me
        if self._pace_z is None:
            self._pace_z = np.asarray(pre, dtype=float).copy()
        cmd = w.targets_cmd[2:4, 2]
        self._pace_z = np.maximum(cmd, self._pace_z - self.rise_pace * env.dt)
        over = cmd < self._pace_z - 1e-4
        if not over.any():
            return None
        a = np.zeros(N_ACTIONS, dtype=np.float32)
        mask = np.zeros(N_ACTIONS, dtype=bool)
        for i, row in enumerate((2, 3)):
            if over[i]:
                off = self._pace_z[i] - w.t_center[row, 2] - w.target_offset[row, 2]
                j = A_TARGETS.start + 3 * row + 2
                a[j] = np.clip(off / (w.t_pos[row, 2] if off >= 0 else w.t_neg[row, 2]), -1.0, 1.0)
                mask[j] = True
        return tag_src({"action": a, "mask": mask, "inputs": {}, "weight": float(self.pace_weight)}, "pace")

    def cut_draw(self, rng) -> None:
        """At reset: may this episode be cut early (see `early_cut`)? Draws from `rng` only
        when early_cut is on, so the episodes' other draws stay as they were without it."""
        self.cut = False
        self._cuttable = bool(self.early_cut and not self.judging and rng.uniform() >= self.cut_keep)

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
        from ..strategies import renamed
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
        return np.zeros(env.action_space.shape)

    @staticmethod
    def drive_b(env, policy) -> np.ndarray:
        """B's action from a frozen policy."""
        a = policy(env.observe(1))
        env.note_gate(1, policy)
        return a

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

    def pose_obs(self, env, i) -> np.ndarray:
        """The pose wrestler i is asked to follow (env.POSE_OBS, sumo/choreo.py: values and care
        mask now and ahead; all zero, every stage's default but choreo: none)."""
        return np.zeros(POSE_OBS)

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

    def outside_forces(self, env) -> dict:
        """Outside forces this stage puts on bodies through qfrc_applied (which the env's push log, reading
        xfrc_applied, can't see): {body id: world force at the body's centre of mass}, logged as the replay's
        "pushes" (the gyoji's staff, else an arrow). Only called when recording."""
        return {}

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
        actions beyond the caps the body actually uses ([-1, 1] on most dims, wrestler.A_LO / A_HI)."""
        w = env.me
        effort = w.muscles.avg_effort
        prev = getattr(self, "_prev_action", w.action)
        d2 = (w.action - prev) ** 2
        # (the mean over the 36 dims before the pelvis roll, the roll's added at the same weight: exact for
        # policies that never move it)
        jerk = float(np.mean(d2[:N_ACTIONS_PRE_ROLL])) + float(np.sum(d2[N_ACTIONS_PRE_ROLL:])) / N_ACTIONS_PRE_ROLL
        self._prev_action = w.action.copy()
        # steady head: penalise head acceleration (jitter, bobbing, snapping)
        cfg = env.cfg
        head = min((env.head_acc[0] / (self.head_acc_scale or cfg.head_jitter_scale)) ** 2, 4.0)
        if self.head_window > 0.0:
            if env.t <= env.dt + 1e-9:        # a new episode
                self._head_avg = 0.0
            self._head_avg += min(env.dt / self.head_window, 1.0) * (head - self._head_avg)
            head = max(0.0, self._head_avg - self.head_allow)
        raw = env.raw_action
        excess = np.maximum(np.maximum(raw - w.a_hi, w.a_lo - raw), 0.0)   # (past the body's caps, wrestler.A_LO / A_HI)
        # (the forward walk command is a speed up to GaitParams.c_top: only its excess past that)
        excess[A_GAIT.start] = max(-raw[A_GAIT.start] - 1.0, raw[A_GAIT.start] - env.me.gait.p.c_top, 0.0)
        bound = ACTION_BOUND_WEIGHT * float(np.sum(excess ** 2))
        t = self.terms
        t["effort"], t["jerk"], t["bound"] = -0.2 * effort, -0.05 * jerk, -bound
        t["head"] = -self.head_scale * cfg.head_jitter_weight * head
        total = t["effort"] + t["jerk"] + t["head"] + t["bound"]
        # held tension (COCON_W): the effort actions themselves, over a free resting tone, equal per
        # effector; linear, so exploration noise on the effort adds nothing on average. "effort" above
        # reads the torque produced, which a stiff joint on target hardly makes.
        t["cocon"] = -COCON_W * float(np.mean(np.maximum(w.effort - COCON_FREE, 0.0)))
        # locked joints (LOCK_*): a knee whose straight stop carries the load, an elbow hung dead straight;
        # the stop's torque is free to the effort cost above
        d = env.data
        elbow = [float(d.qpos[w.qadr[k]] - w.q_lo[k]) for k in w.elbow_idx]
        knees, elbows = lock_units(w.knee_stop, elbow, w.mass_scale)
        t["lock_knee"], t["lock_elbow"] = -LOCK_KNEE_W * knees, -LOCK_ELBOW_W * elbows
        total += t["cocon"]
        total += t["lock_knee"] + t["lock_elbow"]
        if HIP_PAIN_W > 0.0 and w.hip_env is not None:
            t["hip_pain"] = -HIP_PAIN_W * w.hip_env.pain_units(w.mass_scale, LOCK_TAU, LOCK_CAP)
            total += t["hip_pain"]
        return total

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
