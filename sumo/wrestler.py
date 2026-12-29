"""One simulated rikishi: index bookkeeping, target-based controller, grip.

The policy never commands joints directly. Each control step it sets:

  * a position target for each end effector (hands, feet, head), expressed in
    the wrestler's *heading frame* (origin at the waist root, gravity-aligned,
    rotated by the pelvis yaw),
  * an effort level per effector (how hard to pursue that target),
  * grip strength per hand,
  * torso twist, gaze direction (yaw/pitch), foot orientation, pelvis pitch,
  * a walk command (forward, left, turn) for the footstep generator in sumo/gait.py,
    whose foot motion is added on top of the foot targets,
  * a hip height (A_HEIGHT), the walk lab's height slider: the gait generator's
    fourth input. It adds the shared crouch posture for that height on top of the
    targets, pelvis, foot and gaze pitch, and leans the trunk to match. It is
    relative to `height_base`, the height a stage asks for (crouch_walk's; 1 = the
    neutral stance everywhere else): 0 = "as asked", so a policy that leaves it at
    0 crouches to the asked-for height with the shared posture, and one that never
    gets asked is untouched.

Once per control step, damped-least-squares IK turns those targets into desired
joint angles (relative to the current pelvis tilt). Every physics step a joint
PD (stiffness scaled by effort) produces desired torques, and the muscle model
clips them to what the joints can physically produce, so reaching with a
straight arm or pushing from a deep squat is naturally weaker.
"""
from __future__ import annotations

import copy
import os
from dataclasses import replace

import mujoco
import numpy as np

from .athlete import TWITCH_VMAX_POW, Athlete, joint_range
from .body import EFFECTORS, SIDES, joint_list, length_scale
from . import body_density, girdle, limb_shape
from .config import SimConfig
from .gait import PARAMS_PATH, Gait, GaitParams
from .mathutil import clamp, clip, norm
from .body_tune import HUMAN
from .muscles import MuscleModel, _sat_count

# Trial heading_hip (2026-12-28, docs/body_pipeline.md "The heading's yaw"): the heading's yaw from the hip line,
# atan2(-R01, R11), the yaw of the IK's own pelvis Rz(yaw) Rx(roll) Ry(pitch), not the forward axis's atan2(R10, R00),
# which sits off where the IK sends the limbs by about roll x tan(pitch) when the crouched pelvis rolls (a quarter of
# drill steps over 2 deg). Off when unset.
HEADING_HIP = os.environ.get("SUMO_HEADING_HIP", "0") == "1"
# Wrap holds (2026-12-29, GripConfig.max_force_wrap, Wrestler._wrap_option): a hand closing round a limb thin enough
# to encircle (wrist, ankle) holds up to 900 N, not flesh's 180 N of friction. Off when unset.
WRAP_GRIP = os.environ.get("SUMO_WRAP_GRIP", "") not in ("", "0")
# Trial trunk_brace (2026-12-29, docs/body_pipeline.md "The trunk's effort"): the trunk's bending joints (lumbar and
# thoracic flex / lat; not the twist or the neck) driven at the greatest of the head's and the hands' efforts, not the
# head's alone: the arms working brace the trunk they ride on. The policy kept the head's effort low (the steady-head
# cost pays a soft trunk), so the trunk sat at its effort-limited cap and moved the hands p50 12 cm off. Off when unset.
TRUNK_BRACE = os.environ.get("SUMO_TRUNK_BRACE", "0") == "1"

N_ACTIONS = 39
N_ACTIONS_PRE_GAIT = 32     # policies saved before the walk command (see train.load_init)
N_ACTIONS_PRE_HEIGHT = 35   # ... and before the hip height
N_ACTIONS_PRE_ROLL = 36     # ... and before the pelvis roll (2026-12-12)
N_ACTIONS_PRE_SWIVEL = 37   # ... and before the elbows' swivel (2026-12-14)
A_TARGETS = slice(0, 15)
A_EFFORT = slice(15, 20)
A_GRIP = slice(20, 22)
A_TWIST = 22
A_GAZE = slice(23, 25)
A_FOOT = (slice(25, 28), slice(28, 31))
A_PELVIS = 31
A_GAIT = slice(32, 35)      # walk command: forward (-1 .. GaitParams.c_top: past +1 a jog), left, turn (sumo/gait.py)
A_HEIGHT = 35               # hip height: base + HEIGHT_RANGE x this (x neutral standing), 0 = as asked
A_ROLL = 36                 # pelvis roll (sideways tilt about the heading's forward axis): + lifts the left hip
A_SWIVEL = slice(37, 39)    # each elbow's swivel about its shoulder-hand line (left, right): 0 hangs it down
                            # (a little out), + swings it out and up, - in (BodyTune.elbow_swivel; Wrestler.plan)
# (2026-11-24: the march, 36, and the sprint, 37, are gone; docs/locomotion.md. Their history:
# docs/experiments.md "Step effort apart from the walk command", docs/running.md)
HEIGHT_RANGE = 0.4
HEIGHT_MIN, HEIGHT_MAX = 0.42, 1.05    # the posture table's span (data/crouch_postures.json)
# (0.6 until 2026-12-12: a high shiko's hips go down to ~0.44 of standing, docs/ceremonies.md
# "What the high shiko needs")
# (Until 2026-11-15 the base was always 1: crouch_walk's policy then sat at +0.35, past
# the 1.05 clamp, whatever height was asked, and never moved the gait's posture; it
# crouched with the foot targets instead. Relative to the asked-for height, 0 crouches.)


def height_of(x: float, base: float = 1.0, lo: float | None = None) -> float:
    """The hip height (x neutral standing) an A_HEIGHT action value asks for, on top of
    `base` (the stage's asked-for height, Wrestler.height_base), no lower than `lo` (HEIGHT_MIN)."""
    return float(min(HEIGHT_MAX, max(HEIGHT_MIN if lo is None else lo, float(base) + HEIGHT_RANGE * float(x))))


def height_action(h: float, base: float = 1.0) -> float:
    """The A_HEIGHT action value that asks for hip height `h` over `base` (inverse of height_of)."""
    return float(min(A_HI[A_HEIGHT], max(A_LO[A_HEIGHT], (float(h) - float(base)) / HEIGHT_RANGE)))

# Per-dim action caps (set_action clips to these). +-1 everywhere but where a real move asks for
# more (2026-12-12, the high shiko from video, docs/ceremonies.md "What the high shiko needs"):
# a foot lifted high and out to the side, turned far out, the pelvis rolled to it, the trunk over the
# stance leg, the hips low.
# Past +-1 the policy's mean only goes there if it learns to: training's noise is the same.
# Only under BodyTune.wide_caps (HUMAN): without it +-1 and the 0.6 floor, as every policy before 2026-12-12 was clipped
# (the old B body's frozen policies asked past +-1 freely, feet up to ~2.9, and relied on the clip).
A_LO = -np.ones(N_ACTIONS)
A_HI = np.ones(N_ACTIONS)
for _f in (2, 3):                                   # the feet's targets: (forward, outward, up)
    A_HI[3 * _f + 1] = 1.8                          # out: ~0.8 m to the side (1.80 m body)
    A_HI[3 * _f + 2] = 2.2                          # up: ~1.4 m over its neutral spot
for _s in (25, 28):                                 # the feet's yaw (A_FOOT[i].start): ~70 deg
    A_LO[_s], A_HI[_s] = -2.0, 2.0
A_LO[A_ROLL], A_HI[A_ROLL] = -1.7, 1.7              # ~58 deg
A_LO[A_SWIVEL], A_HI[A_SWIVEL] = -2.0, 2.0          # ~137 deg: an elbow up past the shoulder's height
A_LO[13], A_HI[13] = -1.4, 1.4                      # the head sideways (plain left, so both ways): ~0.56 m, the trunk
                                                    # leaning ~57 deg over the stance leg
A_LO[A_HEIGHT] = (HEIGHT_MIN - 1.0) / HEIGHT_RANGE  # down to HEIGHT_MIN from standing (-1.45)
# The head back and the gaze up (2026-12-22): a lift leaning back under its load
# (data/body_feats.json's lifts in scripts/feat_check.py's posture: pelvis back 0.6 rad, the spine extended) puts the
# head 0.46-0.64 m behind its neutral spot, action -1.4 to -1.7 (-1 reaches ~0.36 m), the gaze 1.1-1.5 up; clipped,
# the hold's head target came 23 cm forward and the IK folded the lumbar into flexion (-0.2 -> +0.9 rad) to reach it,
# so the lean couldn't be held. docs/body_pipeline.md "Feats the body must manage".
A_LO[12] = -2.0                                 # the head back: ~0.72 m (1.80 m body)
A_HI[24] = 1.75                                 # the gaze up: 1.4 rad (the trunk leaned back, the neck extended)
del _f, _s


UNIT_LO, UNIT_HI = -np.ones(N_ACTIONS), np.ones(N_ACTIONS)
HEIGHT_MIN_UNIT = 0.6                               # (the floor before 2026-12-12, for the past body)


def cap_action(a: np.ndarray, lo: np.ndarray = A_LO, hi: np.ndarray = A_HI) -> np.ndarray:
    """`a` (N_ACTIONS wide) clipped to the per-dim caps (A_LO / A_HI by default; a copy)."""
    return np.minimum(np.maximum(a, lo), hi)

_GAIT_PARAMS: GaitParams | None = None
_GAIT_MTIME: float | None = None


def gait_params(reload: bool = False) -> GaitParams:
    """The tuned step-cycle parameters (data/gait_params.json), read once per process.
    reload=True re-reads them if the file changed since (the live viewer, which runs
    for days); a file caught mid-write keeps the previous set."""
    global _GAIT_PARAMS, _GAIT_MTIME
    try:
        mtime = os.path.getmtime(PARAMS_PATH)
    except OSError:
        mtime = None
    if _GAIT_PARAMS is None or (reload and mtime != _GAIT_MTIME):
        try:
            _GAIT_PARAMS, _GAIT_MTIME = GaitParams.load(), mtime
        except (OSError, ValueError):
            if _GAIT_PARAMS is None:
                _GAIT_PARAMS = GaitParams()
    return _GAIT_PARAMS

# Target ranges in the heading frame, centred on where each effector sits in the
# neutral pose (so action 0 = "hold neutral stance"). Asymmetric per axis: how far
# action +1 / -1 moves the target, for a 1.80 m body (scaled by height). Axes are
# (forward, outward, up) -- y is mirrored so + means "away from the midline".
# Sized to reach the whole sumo repertoire: fists on the clay, deep shikiri
# crouch (feet 0.65 m up toward the hips), shiko stance, head down at chest level.
TARGET_POS = {   # reach for action +1: forward, outward, up
    "hand": np.array([0.75, 0.60, 0.90]), "foot": np.array([0.50, 0.45, 0.65]),
    "head": np.array([0.75, 0.40, 0.10]),
}
TARGET_NEG = {   # reach for action -1: backward, inward, down
    "hand": np.array([0.60, 0.60, 0.95]), "foot": np.array([0.50, 0.25, 0.10]),
    "head": np.array([0.35, 0.40, 0.65]),
}


# Joint PD: stiffness = KP_PER_PEAK * (peak torque) per radian at full effort,
# so a ~0.25 rad error asks for the joint's full strength. Effort scales it down.
KP_PER_PEAK = 4.0
# (kd / kp and the stiffness at effort 0 are the BodyTune's, sumo/body_tune.py: 0.03 s and 0.05 on the
# human body, 0.06 s and 0.2 on the 2026-11-26 one)
# Effort is neural drive: it also caps force, at this fraction of what the
# muscles can give (at effort 0) rising linearly to all of it (at effort 1).
# Without this, big target errors saturate every joint regardless of effort
# and the policy can't ask for a gentle movement (rising from shikiri launched
# the body into the air at any effort).
DRIVE_FLOOR = 0.15


# The targets' slew and filter are the BodyTune's (sumo/body_tune.py: target_speed, filter_hz,
# aux_hz, angle_speed). TARGET_SPEED is the old slew (until 2026-11-26), kept as the floor the
# jog opens the feet's from: m/s for hands/feet/head.
TARGET_SPEED = np.array([4.0, 4.0, 2.5, 2.5, 1.5])
# extra m/s the feet's targets may move at the jog (x the gait's jog share, Gait.jog): a
# stance foot slides back under the hips at the body's own speed, so 2.5 m/s capped any
# gait at about that (the swing foot, coming through at up to ~2x it, well under)
RUN_FOOT_SPEED = 20.0
FEET_MASK = np.array([0.0, 0.0, 1.0, 1.0, 0.0])
RUN_PD_FF = 1.0               # x the joint PD's velocity target at the jog (Wrestler.qd_des)
LIMB_ROWS = np.array([True, True, True, True, False])[:, None]
ANGLE_SPEED = 6.0          # rad/s for gaze / foot orientation / twist / pelvis pitch (until 2026-11-26; swing_check.py's rig)
# extra rad/s the feet's orientation may turn at the jog (x Gait.jog): a running foot pitches at up
# to ~9 rad/s (the Mixamo clips at 4.5 m/s; sprinters' ankles ~18), and 6 put the ankle's target half
# a stride behind (docs/experiments.md "How fast can the legs swing?")
RUN_FOOT_ANGLE_SPEED = 14.0
IK_ITERS = 4
IK_DAMPING = 0.05
# Each effector's position error capped at this length (m) per IK pass (clamped-error damped least squares; the
# targets themselves unchanged). The policy asks the head 30-50 cm past where the trunk's joints can put it on most
# steps; uncapped, each pass swung the trunk 0.4 rad (ik_step) one way and the next back, and the arms, solved for the
# shoulders the trunk had just moved, ended ~10 cm off their targets on every step (strike and push alike; capped: 2-3
# cm). Since 2026-12-20; runs from before it trained uncapped.
IK_CAP = 0.05
# A knee the IK has straightened can't start the leg shortening again (at 0 the foot's distance
# from the hip doesn't change to first order with the knee), so a foot target that came back
# within reach after a moment past it stayed out of reach for good: the leg locked straight, the
# hip angles flipping between frames (2026-12-13, the mocap shiko: right leg stuck 99% of a clip).
# Wrestler.plan bends such a knee to the bend that reaches the target before its iterations.
KNEE_STRAIGHT = 0.05    # rad: a knee this straight (or less) may be trapped
KNEE_REACH = 0.98       # x the leg's full length: a foot target nearer the hip than this needs a bend
# The legs' coupled solve (2026-12-14, BodyTune.leg_ik; docs/ceremonies.md "Two views merged"). The IK solves
# a foot's place with hip flexion, abduction and knee, and its turn with hip rotation and the ankle, each block
# as if the other's joints held still. Where both can be met they meet; where one can't (a deep wide squat with
# the hip's flexion or rotation at its stop, the toes asked out past the ankle) the two undo each other from one
# plan to the next: abduction 0.1 -> 1.1, rotation 0.8 -> -0.4, the foot 13-19 cm off a target well within
# reach on half a mocap shiko's frames, the puppet's planted feet shaking ~8 cm a frame. With leg_ik a plan
# that leaves a foot more than LEG_TOL off a target nearer its hip than LEG_REACH x the leg is solved again from
# the same start with each leg's six joints together: its place first (hip and knee: the ankle only turns the
# foot), its turn in what that leaves (the ankle and the leg's swing about the hip-foot line), a joint at a stop
# that the step would push further left out of it (and kept out from one plan to the next until the error
# pulls it back). Only there: run on every plan (or past reach too) it cost the live policy, untrained, 67
# gate episodes for 28 (runs/probe/leg_ik); gated, 46 gained vs 43 lost.
LEG_TOL = 0.03          # m: a foot left this far off its target ...
LEG_REACH = 0.95        # ... nearer the hip than this x the leg (thigh + shin to the sole site): solved coupled
LEG_EDGE = 1e-4         # rad: a joint this near a stop is at it
LEG_POS_COLS = np.array([1.0, 1.0, 1.0, 1.0, 0.0, 0.0])   # (flex, abd, knee, rot | ankle flex, inv): the place's joints
GAZE_RANGE = np.array([1.2, 0.8])         # yaw, pitch (rad)
FOOT_RANGE = np.array([0.6, 0.5, 0.35])   # yaw, pitch, roll (rad)
TWIST_RANGE = 0.5
PELVIS_PITCH_RANGE = 0.6                # forward/back pelvis tilt target (rad)
PELVIS_ROLL_RANGE = 0.6                 # sideways pelvis tilt target (rad), + = left hip up
# The elbows' swivel (2026-12-14, BodyTune.elbow_swivel): an arm's 4 joints (shoulder flex, abduction,
# rotation, elbow) for its hand's 3 coordinates leave the elbow free to turn about the shoulder-hand
# line, and the IK (damped least squares, warm-started) left it wherever its path had put it, so the
# elbows rose over the shoulders in strikes for no reason the policy chose. With the swivel on, each
# hand's IK also pulls its elbow toward the asked swivel in that line's nullspace (the hand unmoved):
# 0 is down from the line, tilted SWIVEL_OUT out to its side (the relaxed arm), + out and up, - in.
SWIVEL_RANGE = 1.2                      # rad per unit
SWIVEL_OUT = 0.3                        # the zero's tilt: down + this x outward, before normalizing
SWIVEL_GAIN = 0.5                       # share of the elbow's error closed per IK iteration (nullspace)
SWIVEL_EDGE = 0.02                      # rad: a joint this near a limit stops the swivel (its clamp leaves the nullspace)
SWIVEL_STILL = 1e-9                     # rad: a joint step this small counts as none at the edge (2026-12-19: one copy
                                        # of a mirrored pair stepped a ~1e-17 rounding residue into its stop, which
                                        # cancelled the whole swivel step; the other copy's residue had the other sign)
# The arms' re-seed (2026-12-16, BodyTune.arm_reseed). With the girdle on, a hand asked up past the face folds its arm
# onto two stops (elbow 2.6, shoulder flex -1.0, the arm swung back) as the target passes close by the shoulder, and
# the girdle's lift toward the hand keeps the target too near for the gradient ever to swing the arm forward again:
# the hand stays ~16 cm off a target it can reach for good (runs/swivel_bug: pinned replays e / f, seeds.py). Without
# the girdle the distance grows back and the arm escapes. So an arm with its elbow at the stop and its hand more than
# ARM_TOL off is solved again (its four joints alone, ARM_ITERS damped steps) from each of ARM_SEEDS, and of the solves
# that reach the target the one nearest the planned arm kept; the plans after it track from there. (Keeping any solve
# that came nearer reshuffled arms whose target was inside the folded arm's reach, unreachable from any start, and
# switched between far-apart solves plan to plan: 82 re-seeds in one drills_advanced episode, runs/probe/arm_reseed.)
ARM_TOL = 0.03          # m: a hand this far off its target ...
ARM_FOLD_EDGE = 0.05    # rad: ... with its elbow this near its folded stop is re-seeded
ARM_ITERS = 20
ARM_SEEDS = np.array([(1.2, 0.6, -0.8, 2.2), (1.2, 0.6, 0.8, 2.2), (2.0, 1.0, 0.0, 1.6)])   # flex, abd, rot, elbow


def rotz(a: float) -> np.ndarray:
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def roty(a: float) -> np.ndarray:
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])


def rotx(a: float) -> np.ndarray:
    c, s = np.cos(a), np.sin(a)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]])


_I1, _I2 = np.array([1, 2, 0]), np.array([2, 0, 1])   # (arrays: a list index is converted on every call)


def orientation_error(R_cur: np.ndarray, R_des: np.ndarray) -> np.ndarray:
    """Small-angle rotation vector taking R_cur toward R_des. Works on (..., 3, 3)."""
    a = np.swapaxes(R_cur, -1, -2)    # rows = column vectors
    b = np.swapaxes(R_des, -1, -2)
    cross = a[..., _I1] * b[..., _I2] - a[..., _I2] * b[..., _I1]
    return 0.5 * cross.sum(axis=-2)


class Grip:
    """A hand latches onto whatever grippable body it touches, as a force-limited spring."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.reset()

    def reset(self):
        self.body = -1
        self.max_force = 0.0       # N at grip=1, depends on what was grabbed (mawashi/flesh/box)
        self.k = 0.0               # N/m, this hold's spring (GripConfig reach)
        self.c = 0.0               # N*s/m, its damping
        self.reach = 0.0           # m, the stretch at which a full-strength hold slips
        self.lift = 0.0            # m, the anchor's height above the held body's skin at the latch
        self.local = np.zeros(3)
        self.cooldown = 0.0
        self.force = np.zeros(3)
        self.stamina = 1.0
        self.slid = 0.0            # m the anchor has slipped, in total (for replays)
        self.pull = np.zeros(3)    # m, world: hand minus anchor while held (for the replay's skin)
        self.ended = None          # "release" / "break" when a hold just ended (a reader clears it);
                                   # "moved" (the sticky belt took it), "refused" (grip_allow let it go)
        # the sticky belt's part in this hold (Wrestler.grip_snap), for replays: 0 none, 1 latched
        # by the snap (the hand wasn't touching it) or moved there, 2 held past where a hold without
        # the snap would have torn
        self.sticky = 0
        self.snapped = False       # latched / moved by the snap

    @property
    def active(self) -> bool:
        return self.body >= 0


class Wrestler:
    def __init__(self, model: mujoco.MjModel, prefix: str, cfg: SimConfig, athlete: Athlete | None = None):
        m = model
        self.m, self.p, self.cfg = m, prefix, cfg
        self.athlete = athlete or Athlete(body=cfg.body)
        self.body, self.mods = self.athlete.body, self.athlete.mods
        mods = self.mods
        # a training dial on this wrestler's holding force (x the cap; SumoEnv.reset
        # puts it back to 1 each episode, a stage may lower it): a weaker hold slips sooner
        self.grip_scale = 1.0
        # a helper's say over what this wrestler's hands may hold: None, anything; else
        # only these geoms (opponent's), and a hold on any other body lets go (a stage's
        # arm help: Drills.shape_action). SumoEnv.reset puts it back to None
        self.grip_allow: set[int] | None = None
        # a hand-hold's "sticky" target (Drills.belt_snap): (geoms, their body, radius m, hold)
        # or None. A closing hand within the radius of that body latches onto it as if touching
        # it, and one holding something else there moves its hold to it (update_grips); with
        # `hold` true a hold on it tears only the radius further out. An optional fifth item `move` (default
        # true), false: a hold on something else stays put. SumoEnv.reset puts it back to None
        self.grip_snap: tuple | None = None
        self.k = length_scale(self.body.height, mods)   # (body.py)
        self.mass_scale = self.body.mass / 75.0

        jl = joint_list()
        self.joint_names = [n for n, _, _ in jl]
        self.specs = [s for _, s, _ in jl]
        self.ankle_flex_idx = [self.joint_names.index(f"ankle_flex_{s}") for s in ("l", "r")]
        jids = [m.joint(prefix + n).id for n in self.joint_names]
        self.jids = np.array(jids)
        self.qadr = np.array([m.jnt_qposadr[j] for j in jids])
        self.dadr = np.array([m.jnt_dofadr[j] for j in jids])
        self.act = np.array([m.actuator(prefix + n).id for n in self.joint_names])
        self.knee_jid = [m.joint(prefix + f"knee_{s}").id for s in "lr"]
        self.knee_q = [int(self.qadr[self.joint_names.index(f"knee_{s}")]) for s in "lr"]
        self.knee_i = [self.joint_names.index(f"knee_{s}") for s in "lr"]
        self.hip_jid = [m.joint(prefix + f"hip_flex_{s}").id for s in "lr"]
        self.elbow_idx = [self.joint_names.index(f"elbow_{s}") for s in "lr"]
        self.arm_jid = np.array([[m.joint(prefix + f"shoulder_flex_{s}").id, m.joint(prefix + f"elbow_{s}").id]
                                 for s in "lr"])
        self.upper_arm = [int(m.body_parentid[m.jnt_bodyid[j]]) for j in self.arm_jid[:, 1]]   # (the elbow's body)
        self._girdle_setup(m, prefix)
        self._jac_elbow = np.zeros((3, m.nv))
        self.overreach = np.zeros(2)     # m each hand's asked target lay past the arm's reach, before the clamp
                                         # (set_action; tune.reach_inset; scripts/lock_check.py reports it)
        self.shoulder = None             # the shoulders in the targets' frame and each arm's reach (shoulder to
        self.arm_reach = np.zeros(2)     # elbow to hand, straight), as plan()'s last IK pass left them
        self.knee_stop = np.zeros(2)     # N m on each knee's straight stop, over the last control step (SumoEnv.step,
                                         # wrestler A only; the locks cost)
        root = m.joint(prefix + "root").id
        self.root_q = m.jnt_qposadr[root]
        self.root_d = m.jnt_dofadr[root]
        idx = {n: i for i, n in enumerate(self.joint_names)}

        def chain(*names):
            return self.dadr[[idx[n] for n in names]]

        self.chains = {
            "hand_l": chain("shoulder_flex_l", "shoulder_abd_l", "shoulder_rot_l", "elbow_l"),
            "hand_r": chain("shoulder_flex_r", "shoulder_abd_r", "shoulder_rot_r", "elbow_r"),
            "foot_l": chain("hip_flex_l", "hip_abd_l", "knee_l"),
            "foot_r": chain("hip_flex_r", "hip_abd_r", "knee_r"),
            "head": chain("lumbar_flex", "lumbar_lat", "thoracic_flex", "thoracic_lat"),
        }
        self.rot_chains = {
            "gaze": chain("neck_flex", "neck_lat", "neck_twist"),
            "foot_l": chain("hip_rot_l", "ankle_flex_l", "ankle_inv_l"),
            "foot_r": chain("hip_rot_r", "ankle_flex_r", "ankle_inv_r"),
        }
        self.site = {e: m.site(prefix + e).id for e in EFFECTORS}
        self.waist_site = m.site(prefix + "waist").id
        self.face_site = m.site(prefix + "face").id
        self.b = {n: m.body(prefix + n).id for n in
                  ("pelvis", "chest", "head", "foot_l", "foot_r", "forearm_l", "forearm_r")}
        self.twist_i = idx["lumbar_twist"]
        self.brace_i = np.array([idx[n] for n in ("lumbar_flex", "lumbar_lat", "thoracic_flex", "thoracic_lat")])
        hips = [[f"hip_flex_{s}", f"hip_abd_{s}", f"hip_rot_{s}"] for s in ("l", "r")]
        self.hip_l, self.hip_r = [(np.array(jids)[[idx[n] for n in h]], chain(*h)) for h in hips]
        # map dof address -> local joint index for scattering torques
        self.dof_to_local = {d: i for i, d in enumerate(self.dadr)}
        self.chain_local = {k: np.array([self.dof_to_local[d] for d in v]) for k, v in self.chains.items()}
        self.rot_local = {k: np.array([self.dof_to_local[d] for d in v]) for k, v in self.rot_chains.items()}

        body_ids = [i for i in range(m.nbody) if m.body(i).name.startswith(prefix)]
        self.body_ids = np.array(body_ids)
        self.geoms = np.array([g for g in range(m.ngeom) if m.geom_bodyid[g] in body_ids])
        self.foot_geoms = np.array([m.geom(prefix + "foot_l").id, m.geom(prefix + "foot_r").id])
        self.hand_geoms = np.array([m.geom(prefix + "hand_l").id, m.geom(prefix + "hand_r").id])
        # impact regions: 0 head, 1 torso (incl. mawashi), 2 limbs
        torso = {m.geom(prefix + n).id for n in ("mawashi", "abdomen", "chest")}
        self.geom_region = {int(g): 0 if g == m.geom(prefix + "head").id else 1 if g in torso else 2
                            for g in self.geoms}
        self.mawashi_geom = m.geom(prefix + "mawashi").id
        self.chest_geom = m.geom(prefix + "chest").id
        self.arm_geoms = np.array([m.geom(prefix + n).id for n in
                                   ("hand_l", "hand_r", "forearm_l", "forearm_r")])

        self.q_nom = np.array([s.nominal for s in self.specs])
        # the resting arm solved round the belly: hand beside it, elbow bent
        arm = body_density.rest_arm(m, prefix, dict(zip(self.joint_names, self.q_nom)))
        for s in "lr":
            for n, v in arm.items():
                self.q_nom[self.joint_names.index(f"{n}_{s}")] = v

        # human hip spacing: the legs angle out so the feet stand where they did
        st = mujoco.MjData(m)
        st.qpos[self.root_q + 3:self.root_q + 7] = (1.0, 0.0, 0.0, 0.0)
        st.qpos[self.qadr] = self.q_nom
        mujoco.mj_kinematics(m, st)
        pel = st.xpos[self.b["pelvis"]]
        for s in "lr":
            hip = st.xpos[m.body(f"{prefix}thigh_{s}").id] - pel
            leg = np.linalg.norm(st.xpos[m.body(f"{prefix}foot_{s}").id] - pel - hip)
            out = abs(st.site_xpos[m.site(f"{prefix}stance_{s}").id][1] - pel[1]) - abs(hip[1])
            off = float(np.arcsin(np.clip(out / leg, -1, 1)))
            self.q_nom[self.joint_names.index(f"hip_abd_{s}")] += off

        # target boxes (heading frame), per effector, centred on the neutral pose
        tmp = mujoco.MjData(m)
        # upright and unrotated: the full quaternion, since qpos0 holds the spawn
        # yaw (wrestler B faces the other way; setting only w left it 90 deg off)
        tmp.qpos[self.root_q + 3:self.root_q + 7] = (1.0, 0.0, 0.0, 0.0)
        tmp.qpos[self.qadr] = self.q_nom
        mujoco.mj_kinematics(m, tmp)
        pel = tmp.xpos[self.b["pelvis"]]
        self.t_center = np.array([tmp.site_xpos[self.site[e]] - pel for e in EFFECTORS])
        # target box sizes follow the limb they move (Long Reach / Leggy)
        limb = {"hand": mods.arm_length * body_density.ARM_K, "foot": mods.leg_length, "head": 1.0}
        self.t_pos = np.array([TARGET_POS[e.split("_")[0]] * self.k * limb[e.split("_")[0]] for e in EFFECTORS])
        self.t_neg = np.array([TARGET_NEG[e.split("_")[0]] * self.k * limb[e.split("_")[0]] for e in EFFECTORS])
        self.mirror_y = np.array([1.0, -1.0, 1.0, -1.0, 1.0])

        peak = np.maximum([s.pos_peak for s in self.specs], [s.neg_peak for s in self.specs])
        strength = np.array(mods.joint_strength(self.joint_names, self.athlete.handedness))
        self.kp_full = KP_PER_PEAK * peak * self.body.strength_scale * strength
        ranges = [joint_range(n, s.range, mods) for n, s in zip(self.joint_names, self.specs)]   # Supple
        self.q_lo = np.array([r[0] for r in ranges])
        self.q_hi = np.array([r[1] for r in ranges])
        # which effector's effort drives each joint
        self.joint_effort_src = np.zeros(len(self.specs), dtype=int)
        for e_i, e in enumerate(EFFECTORS):
            self.joint_effort_src[self.chain_local[e]] = e_i
        for key, e_i in (("foot_l", 2), ("foot_r", 3), ("gaze", 4)):
            self.joint_effort_src[self.rot_local[key]] = e_i
        self.joint_effort_src[self.twist_i] = 4
        self._ik = mujoco.MjData(m)
        # IK tasks: 5 position (sites) + 3 orientation (bodies), dof lists padded to 4
        # with a dummy index pointing at an all-zero Jacobian column / scratch q slot.
        nv, nj = m.nv, len(self.specs)
        chains = [self.chains[e] for e in EFFECTORS] + [self.rot_chains[k] for k in ("gaze", "foot_l", "foot_r")]
        locs = [self.chain_local[e] for e in EFFECTORS] + [self.rot_local[k] for k in ("gaze", "foot_l", "foot_r")]
        self._ik_dofs = np.array([np.pad(c, (0, 4 - len(c)), constant_values=nv) for c in chains])
        self._ik_loc = np.array([np.pad(c, (0, 4 - len(c)), constant_values=nj) for c in locs])
        self._ik_rot_bodies = [self.b["head"], self.b["foot_l"], self.b["foot_r"]]
        # Jacobians are written straight into one flat buffer (a (3, nv) view per
        # task) whose extra last element stays 0, and each task's (3, 4) block is
        # gathered with one precomputed index: the padded slots (dof nv) read that 0.
        size = 8 * 3 * nv
        self._jac_flat = np.zeros(size + 1)
        self._link_jac_views()
        task, row = np.arange(8)[:, None, None], np.arange(3)[None, :, None]
        dof = self._ik_dofs[:, None, :]
        self._ik_take = np.where(dof < nv, task * 3 * nv + row * nv + dof, size)    # (8, 3, 4)
        self._eye_lam = IK_DAMPING ** 2 * np.eye(3)
        # the legs' coupled solve (LEG_TOL): each leg's six joints, its place's Jacobian rows and its turn's
        leg_dofs = np.array([np.concatenate([self.chains[f"foot_{s}"], self.rot_chains[f"foot_{s}"]]) for s in "lr"])
        self._leg_loc = np.array([np.concatenate([self.chain_local[f"foot_{s}"], self.rot_local[f"foot_{s}"]])
                                  for s in "lr"])
        self._leg_take_pos = np.array([2, 3])[:, None, None] * 3 * nv + row * nv + leg_dofs[:, None, :]
        self._leg_take_rot = np.array([6, 7])[:, None, None] * 3 * nv + row * nv + leg_dofs[:, None, :]
        self._leg_held = np.zeros((2, 6), dtype=bool)

        # trait modifiers: a bigger stamina pool drains slower, toughness raises the
        # force an impact needs to drain it all, joint endurance slows joint fatigue
        fatigue = 1.0 / mods.joint_endurance
        stamina = replace(cfg.stamina, body_drain=cfg.stamina.body_drain / mods.stamina_capacity,
                          body_recover=cfg.stamina.body_recover * mods.recovery,
                          joint_recover=cfg.stamina.joint_recover * mods.recovery,
                          joint_iso_drain=cfg.stamina.joint_iso_drain * fatigue,
                          joint_power_drain=cfg.stamina.joint_power_drain * fatigue)
        self.hit_cfg = replace(cfg.hits, full_drain_head=cfg.hits.full_drain_head * mods.head_toughness,
                               full_drain_torso=cfg.hits.full_drain_torso * mods.body_toughness,
                               full_drain_limb=cfg.hits.full_drain_limb * mods.body_toughness)
        self.muscles = MuscleModel(jl, self.body, stamina, strength,
                                   mods.muscle_speed * mods.twitch ** TWITCH_VMAX_POW,
                                   activation_speed=mods.twitch, diesel=mods.diesel,
                                   tachiai=mods.tachiai_strength)
        self.grips = [Grip(cfg.grip), Grip(cfg.grip)]
        self.base_kp_full = self.kp_full.copy()
        self._jacp = np.zeros((3, m.nv))
        self._jacr = np.zeros((3, m.nv))
        self.gait = Gait(gait_params())
        self.set_tune(HUMAN)                     # (SumoEnv gives B the PAST body)
        self.reset_control()

    def _link_jac_views(self):
        """_jac_buf: one (3, nv) view into _jac_flat per IK task (mj_jac* write there)."""
        nv = self.m.nv
        self._jac_buf = [self._jac_flat[k * 3 * nv:(k + 1) * 3 * nv].reshape(3, nv) for k in range(8)]

    def __deepcopy__(self, memo):
        """A plain deep copy, then the Jacobian views re-made: deepcopy turns views into
        separate arrays, and the copy's IK would read a _jac_flat nothing writes to."""
        new = self.__class__.__new__(self.__class__)
        memo[id(self)] = new
        for k, v in self.__dict__.items():
            setattr(new, k, copy.deepcopy(v, memo))
        new._link_jac_views()
        return new

    # ------------------------------------------------------------------
    def reset_control(self):
        self.action = np.zeros(N_ACTIONS)
        self.targets_local = self.t_center.copy()
        self.targets_cmd = self.targets_local.copy()
        self._tf1, self._tf2 = self.targets_local.copy(), self.targets_local.copy()
        self._af1 = self._af2 = self._hf1 = self._hf2 = None   # (the angles' and head's filter, _filter_targets)
        # added to the decoded effector targets before the slew limit (heading
        # frame, m): how a gait generator (sumo/gait.py) moves the feet on top of
        # whatever the policy asks for
        self.target_offset = np.zeros((5, 3))
        # extra joint torque added to the PD every physics step (before the muscle
        # limits), e.g. sumo/gait.py's stance-leg weight support
        self.tau_ff = np.zeros(len(self.specs))
        self.foot_yaw_offset = np.zeros(2)      # rad, added to each foot's yaw target (turning)
        self.foot_pitch_offset = np.zeros(2)    # rad, added to each foot's pitch target (gait's ankle helper)
        self.gait_cmd = np.zeros(3)
        self.height_cmd = 1.0                   # hip height asked for (A_HEIGHT), x neutral standing
        self.height_base = 1.0                  # what A_HEIGHT = 0 means (a stage's asked-for height)
        self.pelvis_pitch_offset = 0.0          # rad, from the gait (the hip height's posture)
        self.gaze_pitch_offset = 0.0            # rad, likewise
        self.gait.reset()
        self.effort = np.full(5, 0.6)
        self.grip_cmd = np.zeros(2)
        self.twist = 0.0
        self.gaze = np.zeros(2)
        self.gaze_cmd = np.zeros(2)              # (asked, before the slew: the replay's reach ghosts)
        self.foot_rot = np.zeros((2, 3))
        self.foot_rot_cmd = np.zeros((2, 3))     # (asked, before the slew: the replay's reach ghosts)
        self.pelvis_pitch = 0.0
        self.pelvis_roll = 0.0
        self.swivel = np.zeros(2)                # rad, the elbows' asked swivel (after the slew; A_SWIVEL)
        if getattr(self, "hip_env", None) is not None:
            self.hip_env.reset()
        self.foot_contact = np.zeros(2)
        self.q_des = self.q_nom.copy()
        self._leg_held = np.zeros((2, 6), dtype=bool)
        # the joint PD's velocity target while running (None otherwise: it damps toward
        # standing still, as it always has): run share x how fast q_des moved over the
        # last control step. The PD's damping (kd_ratio x kp) against the joints' own
        # speed braked a leg swinging at 5 rad/s with ~1000 N m, so no run got past ~1 m/s
        self.qd_des = None
        self._ctrl_dt = 0.0
        self.hit_baseline = np.zeros(3)
        self.hit_peak = np.zeros(3)
        self.hit_speed = np.zeros(3)     # m/s, each open impact's closing speed so far
        self.hit_approach = np.zeros(3)  # m/s, recent closing speed per region (decaying max)
        # (region, smacking force N, stamina drained); smacking force under bruise_force
        # drains nothing (a lean or a brush, not a blow)
        self.hits: list[tuple[str, float, float]] = []
        self.hit_detail: list[tuple[float, float]] = []   # per hit: (raw peak N, closing speed m/s)
        self.impact_onset = False   # an impact event began this physics step
        # ripples (HitConfig.ripple_force): the same, from a lower floor, for the replay's skin
        self.rip_peak = np.zeros(3)
        self.rip_speed = np.zeros(3)
        self.ripples: list[tuple[str, float, float, float]] = []   # (region, smacking force, raw peak, speed)
        self.ripple_onset = False
        self.muscles.reset()
        for g in self.grips:
            g.reset()

    def hold_action(self) -> np.ndarray:
        """The action that keeps every current target where it is (inverse of set_action)."""
        a = np.zeros(N_ACTIONS)
        off = self.targets_local - self.t_center - self.target_offset
        off[:, 1] *= self.mirror_y
        a[A_TARGETS] = np.where(off >= 0, off / self.t_pos, off / self.t_neg).ravel()
        a[A_EFFORT] = 2.0 * self.effort - 1.0
        a[A_GRIP] = 2.0 * self.grip_cmd - 1.0
        a[A_TWIST] = self.twist / TWIST_RANGE
        a[A_GAZE] = self.gaze / GAZE_RANGE
        for i, (side, s) in enumerate(SIDES):
            y, p, r = self.foot_rot[i]
            y -= self.foot_yaw_offset[i]
            a[A_FOOT[i]] = np.array([s * y, p, s * r]) / FOOT_RANGE
        a[A_PELVIS] = (self.pelvis_pitch - self.pelvis_pitch_offset) / PELVIS_PITCH_RANGE
        a[A_GAZE.start + 1] -= self.gaze_pitch_offset / GAZE_RANGE[1]
        a[A_GAIT] = self.gait_cmd
        a[A_HEIGHT] = height_action(self.height_cmd, self.height_base)
        a[A_ROLL] = self.pelvis_roll / PELVIS_ROLL_RANGE
        a[A_SWIVEL] = self.swivel / SWIVEL_RANGE
        a = cap_action(a, self.a_lo, self.a_hi)
        a[A_GAIT.start] = self.gait_cmd[0]
        return a

    def set_action(self, a: np.ndarray, dt: float | None = None, d: mujoco.MjData | None = None):
        """Decode a policy action. With `dt`, targets are filtered and slewed toward the
        command (_filter_targets, the BodyTune's); without, they jump (used on reset). With `d`
        too, the walk command first steps the gait generator, which sets
        target_offset / foot_yaw_offset / tau_ff for this step. A short action
        (from a policy saved before the walk command) is padded with zeros."""
        a = np.asarray(a, dtype=float)
        if a.shape[0] < N_ACTIONS:
            a = np.concatenate([a, np.zeros(N_ACTIONS - a.shape[0])])
        fwd = float(clamp(a[A_GAIT.start], -1.0, self.gait.p.c_top))   # (the forward command's speed range)
        a = cap_action(a, self.a_lo, self.a_hi)
        a[A_GAIT.start] = fwd
        self.action = a
        self.gait_cmd = a[A_GAIT].copy()
        self.height_cmd = height_of(a[A_HEIGHT], self.height_base, self.h_min)
        if d is not None and dt is not None:     # the gait's inputs: the walk command, the hip height
            self._ctrl_dt = dt
            self.gait.step(self, d, dt, np.append(self.gait_cmd, self.height_cmd))
        t = a[A_TARGETS].reshape(5, 3)
        off = np.where(t >= 0, t * self.t_pos, t * self.t_neg)
        off[:, 1] *= self.mirror_y      # +y means "outward" for both sides
        new_t = self.t_center + off + self.target_offset
        foot_rot = np.zeros((2, 3))
        for i, (side, s) in enumerate(SIDES):
            r = a[A_FOOT[i]] * FOOT_RANGE
            foot_rot[i] = (s * r[0] + self.foot_yaw_offset[i], r[1] + self.foot_pitch_offset[i], s * r[2])   # yaw/roll mirrored: + = toes out
        twist, gaze, pitch = a[A_TWIST] * TWIST_RANGE, a[A_GAZE] * GAZE_RANGE, a[A_PELVIS] * PELVIS_PITCH_RANGE
        gaze = gaze + np.array([0.0, self.gaze_pitch_offset])
        pitch = pitch + self.pelvis_pitch_offset
        roll = a[A_ROLL] * PELVIS_ROLL_RANGE
        swivel = a[A_SWIVEL] * SWIVEL_RANGE
        if self.shoulder is not None:  # the hands' targets past reach (from the last plan's shoulders), clamped in
            sh = self.shoulder           # (with the girdle: from where it would carry the shoulder for this target)
            if self.girdle_on and self._chest_pose is not None:
                sh = self._girdle_for(new_t[:2])[1]
            v = new_t[:2] - sh
            n = np.linalg.norm(v, axis=1)
            self.overreach = np.maximum(n - self.arm_reach, 0.0)
            inset = self.tune.reach_inset
            if inset is not None:
                lim = self.arm_reach - inset
                far = n > lim
                if far.any():
                    new_t[:2][far] = sh[far] + v[far] * (lim[far] / n[far])[:, None]
        self.targets_cmd = new_t.copy()          # (asked, before the slew: reach ghosts read it)
        self.foot_rot_cmd = foot_rot.copy()
        self.gaze_cmd = np.array(gaze, dtype=float)
        new_t, foot_rot, twist, gaze, pitch, roll, swivel = self._filter_targets(new_t, foot_rot, twist, gaze, pitch,
                                                                                 roll, dt, swivel)
        self.targets_local, self.foot_rot = new_t, foot_rot
        self.twist, self.gaze, self.pelvis_pitch, self.pelvis_roll = float(twist), gaze, float(pitch), float(roll)
        self.swivel = swivel
        self.effort = 0.5 * (a[A_EFFORT] + 1.0)
        self.grip_cmd = 0.5 * (a[A_GRIP] + 1.0)

    # ------------------------------------------------------------------
    def heading(self, d: mujoco.MjData) -> tuple[np.ndarray, np.ndarray, float]:
        """(origin, R_heading, yaw): gravity-aligned frame at the waist root."""
        R = d.xmat[self.b["pelvis"]].reshape(3, 3)
        yaw = float(np.arctan2(-R[0, 1], R[1, 1]) if HEADING_HIP else np.arctan2(R[1, 0], R[0, 0]))
        return d.xpos[self.b["pelvis"]].copy(), rotz(yaw), yaw

    def targets_world(self, d) -> np.ndarray:
        o, Rh, _ = self.heading(d)
        return o + self.targets_local @ Rh.T

    def add_knee_stop(self, d, share: float):
        """Add `share` of this physics step's limit torque on each knee's straight stop to knee_stop."""
        n = d.nefc
        if n == 0:
            return
        lim = np.flatnonzero(d.efc_type[:n] == mujoco.mjtConstraint.mjCNSTR_LIMIT_JOINT)
        for r in lim:
            j = int(d.efc_id[r])
            for k in (0, 1):
                if j == self.knee_jid[k] and d.efc_force[r] > 0.0 and d.qpos[self.knee_q[k]] < 1.3:
                    self.knee_stop[k] += share * float(d.efc_force[r])   # (the straight stop at 0, not the folded one)

    def reach_ghosts(self, d) -> tuple[np.ndarray, np.ndarray]:
        """Where the hands, feet and head are asked to be this step (targets_cmd, foot_rot_cmd,
        gaze_cmd: the policy's action plus the gait's offsets, before the slew limit), as each
        one's geom would sit there: (centres (5, 3) world: hand_l, hand_r, foot_l, foot_r, head;
        the feet bodies' and the head body's quaternions (3, 4) world, MuJoCo wxyz: foot_l,
        foot_r, head, the head's +x the asked gaze). For the replay's reach ghosts."""
        if not hasattr(self, "_reach_geom_off"):
            m, p = self.m, self.p
            # each foot's sole box centre from its site, in the foot body's frame (the hands'
            # site is their sphere's centre)
            self._reach_geom_off = np.array([m.geom_pos[m.geom(p + f"foot_{s}").id] - m.site_pos[self.site[f"foot_{s}"]]
                                             for s, _ in SIDES])
        o, Rh, _ = self.heading(d)
        at = o + self.targets_cmd[:5] @ Rh.T     # (the head's site is its sphere's centre)
        quats = np.zeros((3, 4))
        for i in range(2):
            fy, fp, fr = self.foot_rot_cmd[i]
            R = Rh @ rotz(fy) @ roty(-fp) @ rotx(fr)
            at[2 + i] = at[2 + i] + R @ self._reach_geom_off[i]
            mujoco.mju_mat2Quat(quats[i], R.ravel())
        R = Rh @ rotz(self.gaze_cmd[0]) @ roty(-self.gaze_cmd[1])     # (as plan()'s head target)
        mujoco.mju_mat2Quat(quats[2], R.ravel())
        return at, quats

    def label_ghosts(self, d, target: np.ndarray, mask: np.ndarray) -> list[tuple[int, np.ndarray, np.ndarray | None]]:
        """Where an imitation target asks the hands, feet and head to be (the replay's label
        ghosts, reach_ghosts.gd): this step's action (`self.action`) with `mask`'s dims set to
        `target`'s, decoded as set_action does (the gait's offsets as they are), placed as
        reach_ghosts places the asked ones, so a label ghost and its reach ghost differ by the
        label alone. Only effectors whose target, foot turn or gaze dims `mask` covers:
        [(effector index in EFFECTORS order, centre (3,) world, quaternion (4,) wxyz world for
        a foot or the head, else None)]."""
        mask = np.asarray(mask, dtype=bool)
        if mask.shape[0] < N_ACTIONS:
            mask = np.concatenate([mask, np.zeros(N_ACTIONS - mask.shape[0], bool)])
        which = [e for e in range(5) if mask[3 * e:3 * e + 3].any()
                 or (e in (2, 3) and mask[A_FOOT[e - 2]].any()) or (e == 4 and mask[A_GAZE].any())]
        if not which:
            return []
        if not hasattr(self, "_reach_geom_off"):
            self.reach_ghosts(d)
        a = np.array(self.action, dtype=float, copy=True)
        tg = np.asarray(target, dtype=float)
        a[mask[:a.shape[0]]] = tg[:a.shape[0]][mask[:a.shape[0]]]
        a = cap_action(a, self.a_lo, self.a_hi)
        t = a[A_TARGETS].reshape(5, 3)
        off = np.where(t >= 0, t * self.t_pos, t * self.t_neg)
        off[:, 1] *= self.mirror_y
        tl = self.t_center + off + self.target_offset
        o, Rh, _ = self.heading(d)
        out = []
        for e in which:
            at = o + Rh @ tl[e]
            q = None
            if e in (2, 3):
                i = e - 2
                s = SIDES[i][1]
                r = a[A_FOOT[i]] * FOOT_RANGE
                fy, fp, fr = s * r[0] + self.foot_yaw_offset[i], r[1] + self.foot_pitch_offset[i], s * r[2]
                R = Rh @ rotz(fy) @ roty(-fp) @ rotx(fr)
                at = at + R @ self._reach_geom_off[i]
                q = np.zeros(4)
                mujoco.mju_mat2Quat(q, R.ravel())
            elif e == 4:
                gz = a[A_GAZE] * GAZE_RANGE + np.array([0.0, self.gaze_pitch_offset])
                R = Rh @ rotz(gz[0]) @ roty(-gz[1])
                q = np.zeros(4)
                mujoco.mju_mat2Quat(q, R.ravel())
            out.append((e, at, q))
        return out

    def _girdle_setup(self, m, prefix: str):
        """The shoulder girdle's joints, if the body has them (sumo/girdle.py); else g_qadr is None."""
        self.g_qadr = self.g_dadr = self.g_act = None
        self.girdle_on = False                   # (set_tune: BodyTune.girdle)
        self.girdle_des = np.zeros((2, 2))       # rad, each side's (elev, prot) the PD drives toward
        self._chest_pose = None                  # the chest's (pos, R) in the targets' frame at the last plan
        try:
            jids = np.array([[m.joint(f"{prefix}{n}_{s}").id for n in girdle.NAMES] for s in "lr"])
        except KeyError:
            return
        self.g_qadr, self.g_dadr = m.jnt_qposadr[jids], m.jnt_dofadr[jids]
        self.g_act = np.array([[m.actuator(f"{prefix}{n}_{s}").id for n in girdle.NAMES] for s in "lr"])
        mirror = np.array([[1.0, 1.0, 1.0], [1.0, -1.0, 1.0]])      # (each side as the left one)
        clav = [m.body(f"{prefix}clavicle_{s}").id for s in "lr"]
        arm = [m.body(f"{prefix}upper_arm_{s}").id for s in "lr"]
        self.g_sc = m.body_pos[clav] * mirror
        self.g_clav = m.body_pos[arm] * mirror
        ss = self.body.strength_scale
        self.g_kp, self.g_peak = girdle.KP * ss, girdle.PEAK * ss

    def _girdle_for(self, targets: np.ndarray) -> np.ndarray:
        """Each hand target's (2, 3; the targets' frame) girdle (elev, prot) and the shoulder it puts
        there: ((2, 2), (2, 3)), from the chest's pose at the last plan."""
        p, R = self._chest_pose
        out, sh = np.zeros((2, 2)), np.zeros((2, 3))
        for k, s in enumerate((1.0, -1.0)):
            t = R.T @ (targets[k] - p)
            t[1] *= s
            e, pr, S = girdle.solve(t, self.g_sc[k], self.g_clav[k], float(self.arm_reach[k]))
            S[1] *= s
            out[k], sh[k] = (e, pr), p + R @ S
        return out, sh

    def plan(self, d: mujoco.MjData):
        """IK: effector targets (heading frame) -> desired joint angles self.q_des.

        Solved on a scratch copy where the pelvis sits at the origin with the
        *commanded* pitch and roll (no yaw; rolled about the heading's forward axis after the
        pitch), so scratch world == heading frame.
        With feet planted, driving the legs to this shape is what rotates the
        pelvis to the commanded tilt. Warm-started, so a few iterations suffice.
        """
        m, ik = self.m, self._ik
        h, g = 0.5 * self.pelvis_pitch, 0.5 * self.pelvis_roll
        r = self.root_q
        ik.qpos[r:r + 3] = 0.0
        if g == 0.0:      # (as before the roll, to the bit)
            ik.qpos[r + 3:r + 7] = (np.cos(h), 0.0, np.sin(h), 0.0)
        else:             # rotx(roll) @ roty(pitch)
            cp, sp, cr, sr = np.cos(h), np.sin(h), np.cos(g), np.sin(g)
            ik.qpos[r + 3:r + 7] = (cr * cp, sr * cp, cr * sp, sr * sp)
        q = np.append(self.q_des, 0.0)            # last slot = dummy for padding
        q[self.twist_i] = self.twist
        if self.g_qadr is not None:      # the girdle first, from the hands' targets; the arms' IK then runs from there
            if self.girdle_on:
                ik.qpos[self.qadr] = q[:-1]
                mujoco.mj_kinematics(m, ik)
                c = self.b["chest"]
                self._chest_pose = (ik.xpos[c].copy(), ik.xmat[c].reshape(3, 3).copy())
                self.girdle_des = self._girdle_for(self.targets_local[:2])[0]
            ik.qpos[self.g_qadr] = self.girdle_des
        R_des =np.stack([rotz(self.gaze[0]) @ roty(-self.gaze[1])] +
                         [rotz(fy) @ roty(-fp) @ rotx(fr) for fy, fp, fr in self.foot_rot])
        sites = [self.site[e] for e in EFFECTORS]
        bodies = self._ik_rot_bodies
        if q[self.knee_i[0]] < KNEE_STRAIGHT or q[self.knee_i[1]] < KNEE_STRAIGHT:
            self._unlock_knees(q, sites)
        q0 = q.copy() if self.tune.leg_ik else None
        self._ik_iterate(q, R_des, sites, bodies, False)
        self.q_des = q[:-1].copy()
        # the shoulders where the IK's last pass put them and each arm's reach, for set_action's clamp
        S, E = ik.xanchor[self.arm_jid[:, 0]], ik.xanchor[self.arm_jid[:, 1]]
        H = ik.site_xpos[sites[:2]]
        self.shoulder = S.copy()
        self.arm_reach = np.linalg.norm(E - S, axis=1) + np.linalg.norm(H - E, axis=1)
        if q0 is not None and self._legs_missed(q, sites):
            self._ik_iterate(q0, R_des, sites, bodies, True)
            self.q_des = q0[:-1].copy()
        if self.tune.arm_reseed:
            self._arm_reseed(sites)

    def _ik_iterate(self, q: np.ndarray, R_des: np.ndarray, sites: list, bodies: list, legs: bool):
        """plan()'s IK_ITERS damped least-squares steps on the scratch, q (joints + the padding slot) updated in
        place; `legs`: each leg's six joints solved together (LEG_TOL, _legs_step) in place of its two blocks."""
        m, ik = self.m, self._ik
        for _ in range(IK_ITERS):
            ik.qpos[self.qadr] = q[:-1]
            mujoco.mj_kinematics(m, ik)
            mujoco.mj_comPos(m, ik)          # jacobians need cdof / subtree_com
            for k, sid in enumerate(sites):
                mujoco.mj_jacSite(m, ik, self._jac_buf[k], None, sid)
            for k, bid in enumerate(bodies):
                mujoco.mj_jacBody(m, ik, None, self._jac_buf[5 + k], bid)
            J = self._jac_flat[self._ik_take]                                # (8, 3, 4)
            err = np.empty((8, 3))
            err[:5] = self.targets_local - ik.site_xpos[sites]
            err[5:] = orientation_error(ik.xmat[bodies].reshape(3, 3, 3), R_des)
            if IK_CAP > 0.0:
                n = np.sqrt(np.einsum("ij,ij->i", err[:5], err[:5]))
                err[:5] *= np.minimum(1.0, IK_CAP / np.maximum(n, 1e-9))[:, None]
            JT = np.swapaxes(J, 1, 2)
            x = np.linalg.solve(J @ JT + self._eye_lam, err[..., None])
            dq = (JT @ x)[..., 0]
            if self.tune.elbow_swivel:                # the elbows toward their swivel, the hands unmoved
                for k in (0, 1):
                    dq[k] += self._swivel_step(k, J[k], sites[k], q)
            # (np.minimum / np.maximum: what np.clip computes, without its dispatch cost)
            step = np.minimum(np.maximum(dq, -self.ik_step), self.ik_step)
            if legs:
                L = self._leg_loc
                dl = self._legs_step(self._jac_flat[self._leg_take_pos], err[2:4], self._jac_flat[self._leg_take_rot],
                                     err[6:8], q[L], self.q_lo[L], self.q_hi[L])
                step[[2, 3, 6, 7]] = 0.0              # (the legs' blocks: their joints moved by dl instead)
                q[self._ik_loc] += step
                q[L] += dl
            else:
                q[self._ik_loc] += step
            q[-1] = 0.0
            qj = q[:-1]
            np.minimum(np.maximum(qj, self.q_lo, out=qj), self.q_hi, out=qj)
            if self.hip_env is not None:              # (the hips' own ends at the planned flexion / abduction)
                self.hip_env.clamp_ik(qj)

    def _arm_reseed(self, sites: list):
        """Each arm folded onto its elbow's stop and its hand more than ARM_TOL off: its four joints solved again from
        ARM_SEEDS on the scratch (the rest of q_des and the girdle as planned); of the solves that bring the hand within
        ARM_TOL, the one nearest the arm's planned joints is kept (none: the plan stands, a target nearer the shoulder
        than the folded arm reaches being out of reach whatever the start)."""
        m, ik = self.m, self._ik
        q = self.q_des
        hit = False
        for k in (0, 1):
            loc = self._ik_loc[k][:4]
            if q[loc[3]] < self.q_hi[loc[3]] - ARM_FOLD_EDGE:
                continue
            if not hit:
                ik.qpos[self.qadr] = q
                mujoco.mj_kinematics(m, ik)
                hit = True
            miss = float(np.linalg.norm(self.targets_local[k] - ik.site_xpos[sites[k]]))
            if miss <= ARM_TOL:
                continue
            lo, hi, adr, dofs = self.q_lo[loc], self.q_hi[loc], self.qadr[loc], self._ik_dofs[k][:4]
            best, best_q = np.inf, None
            for seed in ARM_SEEDS:
                qa = np.minimum(np.maximum(seed, lo), hi)
                for _ in range(ARM_ITERS):
                    ik.qpos[adr] = qa
                    mujoco.mj_kinematics(m, ik)
                    mujoco.mj_comPos(m, ik)
                    mujoco.mj_jacSite(m, ik, self._jac_buf[k], None, sites[k])
                    J = self._jac_buf[k][:, dofs]
                    e = self.targets_local[k] - ik.site_xpos[sites[k]]
                    dq = J.T @ np.linalg.solve(J @ J.T + self._eye_lam, e)
                    qa = np.minimum(np.maximum(qa + np.minimum(np.maximum(dq, -self.ik_step), self.ik_step), lo), hi)
                ik.qpos[adr] = qa
                mujoco.mj_kinematics(m, ik)
                if float(np.linalg.norm(self.targets_local[k] - ik.site_xpos[sites[k]])) <= ARM_TOL:
                    gap = float(np.abs(qa - q[loc]).sum())       # (the nearest of the solves: no jumping between them)
                    if gap < best:
                        best, best_q = gap, qa
            if best_q is not None:
                q[loc] = best_q
            ik.qpos[adr] = q[loc]
        if hit:
            mujoco.mj_kinematics(m, ik)

    def _legs_missed(self, q: np.ndarray, sites: list) -> bool:
        """Does the plan `q` leave a foot more than LEG_TOL off a target within LEG_REACH of its leg? (the scratch
        posed at q)"""
        ik = self._ik
        ik.qpos[self.qadr] = q[:-1]
        mujoco.mj_kinematics(self.m, ik)
        for k in (0, 1):
            site = ik.site_xpos[sites[2 + k]]
            if np.linalg.norm(self.targets_local[2 + k] - site) <= LEG_TOL:
                continue
            hip, knee = ik.xanchor[self.hip_jid[k]], ik.xanchor[self.knee_jid[k]]
            leg = np.linalg.norm(knee - hip) + np.linalg.norm(site - knee)
            if np.linalg.norm(self.targets_local[2 + k] - hip) < LEG_REACH * leg:
                return True
        return False

    def _legs_step(self, J1, e1, J2, e2, q, lo, hi) -> np.ndarray:
        """Both legs' joint step (2, 6) toward their foot's place (J1 (2, 3, 6), e1 (2, 3)) and, in what that
        leaves free, its turn (J2, e2): damped least squares, the place on LEG_POS_COLS. A joint at a stop that the
        step would push further is held out and the step solved again; held joints stay out from plan to plan
        (self._leg_held) until the error's gradient pulls them back off the stop."""
        lam = self._eye_lam
        at_lo, at_hi = q <= lo + LEG_EDGE, q >= hi - LEG_EDGE
        held = self._leg_held
        held &= at_lo | at_hi
        if held.any():
            g = ((np.swapaxes(J1, 1, 2) @ e1[..., None])[..., 0] * LEG_POS_COLS
                 + (np.swapaxes(J2, 1, 2) @ e2[..., None])[..., 0] * (1.0 - LEG_POS_COLS))
            held &= ~((at_lo & (g > 0.0)) | (at_hi & (g < 0.0)))
        for _ in range(4):
            free = 1.0 - held
            A1 = J1 * (free * LEG_POS_COLS)[:, None, :]
            A2 = J2 * free[:, None, :]
            A1T = np.swapaxes(A1, 1, 2)
            X = np.linalg.solve(A1 @ A1T + lam, np.concatenate([e1[..., None], A1], axis=2))    # (2, 3, 7)
            dq1 = (A1T @ X[:, :, :1])[..., 0]
            N = (np.eye(6) - A1T @ X[:, :, 1:]) * free[:, None, :] * free[:, :, None]        # the place's nullspace
            B = A2 @ N
            BT = np.swapaxes(B, 1, 2)
            r = e2 - (A2 @ dq1[..., None])[..., 0]
            dq = dq1 + (N @ (BT @ np.linalg.solve(B @ BT + lam, r[..., None])))[..., 0]
            dq = np.minimum(np.maximum(dq, -self.ik_step), self.ik_step)
            out = ((at_lo & (dq < 0.0)) | (at_hi & (dq > 0.0))) & ~held
            if not out.any():
                return dq * free
            held |= out
        return dq * (1.0 - held)

    def _swivel_step(self, k: int, Jh: np.ndarray, site: int, q: np.ndarray) -> np.ndarray:
        """Arm `k`'s joint step (4: its IK chain's) toward its elbow at the asked swivel (self.swivel[k]),
        in the nullspace of its hand's Jacobian `Jh` (3, 4), on the scratch at this iteration's pose `q`. The
        elbow's goal is on the circle it can lie on with the hand at its target: about the shoulder-target
        line, at the swivel from the line's down (tilted SWIVEL_OUT outward), + toward out and up. No step
        that pushes a joint at its limit further in: the clamp would take it out of the nullspace (the hand
        missed by up to 20 cm), and the nullspace is one line, so that way the elbow can go no further."""
        ik = self._ik
        S, E = ik.xanchor[self.arm_jid[k, 0]], ik.xanchor[self.arm_jid[k, 1]]
        l1 = float(np.linalg.norm(E - S))
        l2 = float(np.linalg.norm(ik.site_xpos[site] - E))
        v = self.targets_local[k] - S
        dist = float(np.linalg.norm(v))
        if dist < 1e-6 or l1 < 1e-6:
            return np.zeros(4)
        u = v / dist
        dist = min(max(dist, abs(l1 - l2) + 1e-4), l1 + l2 - 1e-4)
        along = (l1 * l1 - l2 * l2 + dist * dist) / (2.0 * dist)
        rad = float(np.sqrt(max(l1 * l1 - along * along, 0.0)))
        s = self.mirror_y[k]                                   # (+1 left, -1 right: out)
        ref = np.array([0.0, SWIVEL_OUT * s, -1.0])
        ref -= (ref @ u) * u
        n = float(np.linalg.norm(ref))
        if n < 1e-3:
            return np.zeros(4)
        ref /= n
        b = s * np.cross(u, ref)
        phi = float(self.swivel[k])
        goal = S + along * u + rad * (np.cos(phi) * ref + np.sin(phi) * b)
        mujoco.mj_jac(self.m, ik, self._jac_elbow, None, E, self.upper_arm[k])
        Je = self._jac_elbow[:, self._ik_dofs[k]]
        de = Je.T @ np.linalg.solve(Je @ Je.T + self._eye_lam, goal - E)
        null = np.eye(4) - Jh.T @ np.linalg.solve(Jh @ Jh.T + self._eye_lam, Jh)
        out = SWIVEL_GAIN * (null @ de)
        loc = self._ik_loc[k]
        if (((q[loc] <= self.q_lo[loc] + SWIVEL_EDGE) & (out < -SWIVEL_STILL)).any()
                or ((q[loc] >= self.q_hi[loc] - SWIVEL_EDGE) & (out > SWIVEL_STILL)).any()):
            return np.zeros(4)
        return out

    def _unlock_knees(self, q: np.ndarray, sites: list):
        """Bend a straight knee whose foot target lies within reach (KNEE_STRAIGHT): to the knee
        angle at which thigh and shank span the hip -> target distance (law of cosines), on the
        scratch at q's pose. plan()'s iterations then place the foot from there."""
        m, ik = self.m, self._ik
        ik.qpos[self.qadr] = q[:-1]
        mujoco.mj_kinematics(m, ik)
        for k in (0, 1):
            ki = self.knee_i[k]
            if q[ki] >= KNEE_STRAIGHT:
                continue
            hip, knee = ik.xanchor[self.hip_jid[k]], ik.xanchor[self.knee_jid[k]]
            l1 = float(np.linalg.norm(knee - hip))
            l2 = float(np.linalg.norm(ik.site_xpos[sites[2 + k]] - knee))
            dist = float(np.linalg.norm(self.targets_local[2 + k] - hip))
            if dist < KNEE_REACH * (l1 + l2):
                c = (l1 * l1 + l2 * l2 - dist * dist) / (2.0 * l1 * l2)
                q[ki] = min(max(q[ki], np.pi - np.arccos(min(max(c, -1.0), 1.0))), self.q_hi[ki])

    def set_tune(self, tune):
        """Run on sumo/body_tune.py's BodyTune `tune`: its filter, slews, IK step and PD gains here,
        its muscle values in MuscleModel.set_tune, the PD's stiffness following the peaks."""
        self.tune = tune
        wide = tune.wide_caps                    # the action's caps and the hip height's floor (A_LO / A_HI)
        self.a_lo, self.a_hi = (A_LO, A_HI) if wide else (UNIT_LO, UNIT_HI)
        self.h_min = HEIGHT_MIN if wide else HEIGHT_MIN_UNIT
        ranges = [joint_range(n, tune.ranges.get(s.name, s.range), self.mods)      # (Supple widens them still)
                  for n, s in zip(self.joint_names, self.specs)]
        self.q_lo = np.array([r[0] for r in ranges])
        self.q_hi = np.array([r[1] for r in ranges])
        self.hip_env = None
        if tune.hip_envelope:                        # (sumo/hip_envelope.py: the generic clamp at the outer ends)
            from . import hip_envelope as he
            spec = {s.name: s.range for s in self.specs}
            wide = he.outer(spec["hip_rot"], spec["hip_abd"])
            for k, (n, s) in enumerate(zip(self.joint_names, self.specs)):
                if s.name in wide:
                    self.q_lo[k], self.q_hi[k] = joint_range(n, wide[s.name], self.mods)
            self.hip_env = he.HipEnvelope(self)
        self.girdle_on = tune.girdle and self.g_qadr is not None
        if not self.girdle_on:
            self.girdle_des[:] = 0.0
        self._target_speed = np.asarray(tune.target_speed, float)
        self.ik_step = tune.ik_step
        self.muscles.set_tune(tune)
        mu = self.muscles
        self.kp_full = self.base_kp_full * (mu.peak.max(axis=0) / mu.base_peak.max(axis=0))
        # the trunk's servo (BodyTune.trunk_servo): its joints' stiffness and their damping on top of kd_ratio
        trunk = np.array([n.startswith(("lumbar", "thoracic")) for n in self.joint_names])
        kp_k, kd_k = tune.trunk_servo
        self.kp_full = self.kp_full * np.where(trunk, kp_k, 1.0)
        self._kd_k = np.where(trunk, kd_k, 1.0)

    def _filter_targets(self, new_t, foot_rot, twist, gaze, pitch, roll, dt, swivel=None):
        """set_action's filter and slews (self.tune): the hands' and feet's targets through two
        poles at filter_hz, the head's and the angles' at aux_hz (None: unfiltered), then the
        slews at target_speed (the feet's opened further by the jog) and angle_speed. The elbows' swivel
        (`swivel`, rad, 2) is an angle like the others."""
        tn = self.tune
        if swivel is None:
            swivel = self.swivel
        ang = np.concatenate([np.ravel(foot_rot), [twist], np.ravel(gaze), [pitch, roll], swivel])
        if dt is None or self._af1 is None:
            self._af1, self._af2 = ang.copy(), ang.copy()
        if dt is None:
            self._tf1, self._tf2 = new_t.copy(), new_t.copy()
            self._hf1 = self._hf2 = None
            return new_t, foot_rot, twist, gaze, pitch, roll, np.array(swivel, dtype=float)
        al = 1.0 - np.exp(-2.0 * np.pi * tn.filter_hz * dt)
        self._tf1 = self._tf1 + al * (new_t - self._tf1)
        self._tf2 = self._tf2 + al * (self._tf1 - self._tf2)
        if tn.aux_hz is None:
            new_t = np.where(LIMB_ROWS, self._tf2, new_t)
            self._af1, self._af2 = ang.copy(), ang.copy()
        else:
            ax = 1.0 - np.exp(-2.0 * np.pi * tn.aux_hz * dt)
            if self._hf1 is None:
                self._hf1, self._hf2 = new_t[4].copy(), new_t[4].copy()
            self._hf1 = self._hf1 + ax * (new_t[4] - self._hf1)
            self._hf2 = self._hf2 + ax * (self._hf1 - self._hf2)
            new_t = np.where(LIMB_ROWS, self._tf2, new_t)
            new_t[4] = self._hf2
            self._af1 = self._af1 + ax * (ang - self._af1)
            self._af2 = self._af2 + ax * (self._af1 - self._af2)
            ang = self._af2
            foot_rot = ang[:6].reshape(2, 3)
            twist, gaze, pitch, roll = float(ang[6]), ang[7:9].copy(), float(ang[9]), float(ang[10])
            swivel = ang[11:13].copy()
        step = new_t - self.targets_local
        n = np.linalg.norm(step, axis=1, keepdims=True)
        jog = self.gait.jog
        lim = np.maximum(self._target_speed, TARGET_SPEED + RUN_FOOT_SPEED * jog * FEET_MASK) * dt
        new_t = self.targets_local + step * np.minimum(1.0, lim[:, None] / np.maximum(n, 1e-9))
        da = tn.angle_speed * dt
        df = (tn.angle_speed + RUN_FOOT_ANGLE_SPEED * jog) * dt
        foot_rot = self.foot_rot + clip(foot_rot - self.foot_rot, -df, df)
        twist = self.twist + clamp(twist - self.twist, -da, da)
        gaze = self.gaze + clip(gaze - self.gaze, -da, da)
        pitch = self.pelvis_pitch + clamp(pitch - self.pelvis_pitch, -da, da)
        roll = self.pelvis_roll + clamp(roll - self.pelvis_roll, -da, da)
        swivel = self.swivel + clip(np.asarray(swivel, dtype=float) - self.swivel, -da, da)
        return new_t, foot_rot, twist, gaze, pitch, roll, swivel

    def compute_torque(self, d: mujoco.MjData) -> np.ndarray:
        """Desired joint torques: joint PD + feed-forward, with stiffness and force
        both scaled by effort (the muscle model then applies its own limits).
        Gains and limits come from begin_step (they hold for the control step)."""
        q = d.qpos[self.qadr]
        qd = d.qvel[self.dadr]
        tau = self._kp * (self.q_des - q) - self._kd * qd
        if self.qd_des is not None:
            tau += self._kd * self.qd_des
        tau += d.qfrc_bias[self.dadr]            # gravity/coriolis internal model
        tau += self.tau_ff
        if self.muscles._sat is not None:
            _sat_count(self.muscles._sat, tau, self._tau_hi, self._tau_lo, self._drive, self.muscles._conc)
        return np.minimum(np.maximum(tau, self._tau_lo), self._tau_hi)

    def begin_step(self, d: mujoco.MjData):
        """Once per control step: IK for the new targets, refresh muscle limits,
        and the PD gains and force limits compute_torque uses on every physics
        step until the next one (effort and muscle capacity are per control step)."""
        jog = self.gait.jog
        q_prev = self.q_des if jog > 0.0 and self._ctrl_dt > 0.0 and RUN_PD_FF else None
        self.plan(d)
        self.qd_des = RUN_PD_FF * jog * (self.q_des - q_prev) / self._ctrl_dt if q_prev is not None else None
        self.muscles.begin_step(d.qpos[self.qadr], d.qvel[self.dadr])
        effort = self.effort[self.joint_effort_src]
        if TRUNK_BRACE:                          # (trial trunk_brace: the trunk braced by the hands' effort too)
            effort[self.brace_i] = max(self.effort[4], self.effort[0], self.effort[1])
        ef, kdr = self.tune.effort_floor, self.tune.kd_ratio
        self._kp = self.kp_full * (ef + (1.0 - ef) * effort)
        self._kd = kdr * self._kp * self._kd_k
        drive = DRIVE_FLOOR + (1.0 - DRIVE_FLOOR) * effort
        self._drive = drive
        cap = self.muscles._cap
        self._tau_lo, self._tau_hi = -cap[1] * drive, cap[0] * drive

    def actuate(self, d: mujoco.MjData, dt: float):
        """Every physics step: PD toward q_des, limited by the muscles."""
        d.ctrl[self.act] = self.muscles.torque(self.compute_torque(d), dt)
        if self.g_qadr is not None:      # the girdle's PD (held at 0 when off: wrestler B)
            tau = (self.g_kp * (self.girdle_des - d.qpos[self.g_qadr]) - girdle.KD_RATIO * self.g_kp * d.qvel[self.g_dadr]
                   + d.qfrc_bias[self.g_dadr])
            d.ctrl[self.g_act] = np.minimum(np.maximum(tau, -self.g_peak), self.g_peak)
        if self.hip_env is not None:
            self.hip_env.substep(self.m, d, 1.0 / self.cfg.frame_skip)

    def end_step(self, dt: float):
        self.muscles.end_step(dt, self.grip_cmd)

    # ------------------------------------------------------------------
    def update_grips(self, d: mujoco.MjData, touching: list[set[int]],
                     grippable: dict[int, tuple[int, float, float, float]], dt: float):
        """Latch / hold / slip / release each hand. `touching[h]` = geoms hand h touches,
        `grippable` maps geom -> (body, max holding force at grip=1, that material's
        force before the holder's grip_resist, reach: GripConfig.reach_*).

        Applies forces into d.qfrc_applied (caller zeroes it each physics step).
        """
        cfg = self.cfg.grip
        if not grippable and not (self.grips[0].active or self.grips[1].active):
            self._grip_fatigue(dt)      # nothing to hold, but a clenched fist still tires
            return
        body_f = self.muscles.body_factor()
        allow = self.grip_allow
        allow_bodies = None if allow is None else {grippable[x][0] for x in allow if x in grippable}
        snap = self.grip_snap
        if snap is not None and (snap[2] <= 0.0 or (allow is not None and not (snap[0] & allow))):
            snap = None
        if snap is not None:
            touching = [set(t) for t in touching]
        for h, g in enumerate(self.grips):
            cmd = self.grip_cmd[h]
            g.cooldown = max(0.0, g.cooldown - dt)
            hand_body = self.b["forearm_l" if h == 0 else "forearm_r"]
            p_h = d.site_xpos[self.site[EFFECTORS[h]]]
            if (snap is not None and cmd > cfg.engage_threshold and g.body != snap[1]
                    and (g.cooldown <= 0.0 if not g.active else (len(snap) < 5 or snap[4]))
                    and self._hand_off(d, h, snap[1], snap[2]) <= snap[2]):
                was_on = bool(touching[h] & snap[0])
                touching[h] |= snap[0]           # sticky: as if touching it
                if g.active:                     # a hold on something else moves there
                    g.body = -1
                    g.force[:] = 0.0
                    g.ended = "moved"
                    was_on = False
                snapping = not was_on
            else:
                snapping = False
            if not g.active:
                g.force[:] = 0.0
                if cmd > cfg.engage_threshold and g.cooldown <= 0.0:
                    # prefer the strongest hold among the things this hand touches
                    options = [self._wrap_option(d, h, x, grippable[x]) if WRAP_GRIP else grippable[x]
                               for x in touching[h] if x in grippable and (allow is None or x in allow)]
                    if options:
                        self.latch(d, h, max(options, key=lambda o: o[1]))
                        g.snapped = snapping and snap is not None and g.body == snap[1]
            elif cmd < cfg.release_threshold or (allow_bodies is not None and g.body not in allow_bodies):
                g.ended = "release" if cmd < cfg.release_threshold else "refused"
                g.body = -1
                g.force[:] = 0.0
            if not g.active:
                g.sticky, g.snapped = 0, False
            if g.active:
                R = d.xmat[g.body].reshape(3, 3)
                p_a = d.xpos[g.body] + R @ g.local
                stretch = p_a - p_h
                dist = float(norm(stretch))
                # (a hold on the sticky target tears only the snap's radius further out)
                extra = snap[2] if snap is not None and snap[3] and g.body == snap[1] else 0.0
                off = g.reach + cfg.off_margin + extra
                hoff = None if dist > cfg.break_distance + extra else self._hand_off(d, h, g.body, off)
                if hoff is None or hoff > off:
                    g.body, g.cooldown = -1, cfg.regrip_delay
                    g.force[:] = 0.0
                    g.ended = "break"
                    g.sticky, g.snapped = 0, False
                else:
                    g.sticky = 0 if extra <= 0.0 else (
                        2 if dist > cfg.break_distance or hoff > off - extra else 1 if g.snapped else 0)
                    F = self._hold_force(d, g, hand_body, p_h, p_a, stretch, dt)
                    cap = cmd * g.max_force * self.body.strength_scale / 1.5 * self.mods.grip_strength * \
                        self.grip_scale * (0.35 + 0.65 * g.stamina) * body_f
                    fn = float(norm(F))
                    if fn > cap:
                        # slip: anchor slides toward the hand so the spring sits at the cap
                        F *= cap / fn
                        if dist > 1e-6:
                            new_a = self._keep_lift(d, g, p_h + stretch * min(1.0, cap / max(g.k * dist, 1e-6)))
                            g.slid += float(norm(new_a - p_a))
                            g.local = R.T @ (new_a - d.xpos[g.body])
                    g.force[:] = F
                    g.pull[:] = p_h - (d.xpos[g.body] + R @ g.local)
                    mujoco.mj_applyFT(self.m, d, F, np.zeros(3), p_h, hand_body, d.qfrc_applied)
                    mujoco.mj_applyFT(self.m, d, -F, np.zeros(3), p_a, g.body, d.qfrc_applied)
        self._grip_fatigue(dt)

    def _wrap_option(self, d: mujoco.MjData, h: int, x: int, option: tuple) -> tuple:
        """`option` (a flesh `grippable` entry for the opponent's geom x) as a wrap ($SUMO_WRAP_GRIP): its
        force and reach raised toward GripConfig.max_force_wrap / reach_mawashi by how far round the limb hand
        h's fingers close (the limb's radius at the hand over the hand ball's: full by `wrap_full`, none from
        `wrap_none`). Capsules and tapered cones only (a cone's radius where the hand projects on its axis);
        the belt, spheres and boxes as they were."""
        cfg, m = self.cfg.grip, self.m
        if option[2] != cfg.max_force_flesh:
            return option                     # (the belt)
        t = int(m.geom_type[x])
        if t == mujoco.mjtGeom.mjGEOM_CAPSULE:
            r = float(m.geom_size[x][0])
        else:
            e = limb_shape.ends(m, d, x)
            if e is None:
                return option
            a, b, ra, rb = e
            ab = b - a
            p = d.site_xpos[self.site[EFFECTORS[h]]]
            s = float(np.clip((p - a) @ ab / max(float(ab @ ab), 1e-12), 0.0, 1.0))
            r = ra + (rb - ra) * s
        k = float(np.clip((cfg.wrap_none - r / float(m.geom_size[self.hand_geoms[h]][0]))
                          / (cfg.wrap_none - cfg.wrap_full), 0.0, 1.0))
        if k <= 0.0:
            return option
        body, f, base, reach = option
        base_w = base + k * (cfg.max_force_wrap - base)
        return (body, f * base_w / base, base_w, reach + k * (cfg.reach_mawashi - reach))

    def latch(self, d: mujoco.MjData, h: int, option: tuple[int, float, float, float]):
        """Hand h takes hold where it is of `option` (a `grippable` entry: body, max force, base
        force, reach). update_grips' latch; also a start already holding (DrillsAll's clinch)."""
        g, cfg = self.grips[h], self.cfg.grip
        p_h = d.site_xpos[self.site[EFFECTORS[h]]]
        g.body, g.max_force, base, g.reach = option
        g.k = base * self.body.strength_scale / 1.5 / g.reach
        g.c = cfg.damping_per_sqrt_k * float(np.sqrt(g.k))
        R = d.xmat[g.body].reshape(3, 3)
        g.local = R.T @ (p_h - d.xpos[g.body])
        g.lift = self._skin(d, g.body, p_h)[0]

    def _hold_force(self, d: mujoco.MjData, g, hand_body: int, p_h: np.ndarray, p_a: np.ndarray,
                    stretch: np.ndarray, dt: float) -> np.ndarray:
        """The hold's spring-damper force on the hand (the anchor gets minus it), integrated implicitly
        (backward Euler over this physics step, through both points' effective masses): F = (I + dt (c + dt k)
        A)^-1 (k s + (c + dt k) v), s the stretch (anchor minus hand), v its rate, A the stretch's response to
        a force (J_h M^-1 J_h' + J_a M^-1 J_a'). The explicit k s + c v rang: at k ~25 kN/m on a forearm's
        few kg the 5 ms step overshot, the hold's pull swinging +-0.5 of a lifted body's weight at ~28 Hz and
        the anchor sliding tens of cm (2026-12-11; halving the step calmed it the same)."""
        nv = self.m.nv
        J = np.zeros((6, nv))
        mujoco.mj_jac(self.m, d, J[:3], None, p_h, hand_body)
        mujoco.mj_jac(self.m, d, J[3:], None, p_a, g.body)
        MiJ = np.zeros((6, nv))
        mujoco.mj_solveM(self.m, d, MiJ, J)
        Jh, Ja = J[:3], J[3:]
        A = Jh @ MiJ[:3].T + Ja @ MiJ[3:].T
        v = (Ja - Jh) @ d.qvel
        s = stretch + dt * v        # (positions are the last mj_step's start, a step behind qvel)
        ce = g.c + dt * g.k
        return np.linalg.solve(np.eye(3) + dt * ce * A, g.k * s + ce * v)

    def _body_geoms(self, body: int) -> np.ndarray:
        cache = self.__dict__.setdefault("_body_geom_cache", {})
        if body not in cache:
            cache[body] = np.flatnonzero(self.m.geom_bodyid == body)
        return cache[body]

    def _hand_off(self, d: mujoco.MjData, h: int, body: int, limit: float) -> float:
        """How far (m) hand h's collider is from the nearest collider of `body`
        (0 or less while touching; capped just past `limit`)."""
        cap = limit + 0.01
        hand = int(self.hand_geoms[h])
        return min((mujoco.mj_geomDistance(self.m, d, hand, int(g), cap, None) for g in self._body_geoms(body)),
                   default=cap)

    def _skin(self, d: mujoco.MjData, body: int, p: np.ndarray) -> tuple[float, np.ndarray]:
        """Signed distance (m, + outside) from point `p` to the nearest collider
        surface of `body`, and the outward normal there. Spheres, capsules, boxes and
        tapered limbs' cones (all a wrestler's grippable colliders are)."""
        best, n_best = np.inf, np.array([0.0, 0.0, 1.0])
        for gi in self._body_geoms(body):
            t, size = self.m.geom_type[gi], self.m.geom_size[gi]
            c, R = d.geom_xpos[gi], d.geom_xmat[gi].reshape(3, 3)
            if t == mujoco.mjtGeom.mjGEOM_BOX:
                q = R.T @ (p - c)
                out = np.abs(q) - size
                if np.any(out > 0):
                    e = np.maximum(out, 0.0) * np.sign(q)
                    sd = float(norm(e))
                    n = R @ (e / max(sd, 1e-9))
                else:
                    a = int(np.argmax(out))
                    sd = float(out[a])
                    n = R[:, a] * (1.0 if q[a] >= 0 else -1.0)
            elif t == mujoco.mjtGeom.mjGEOM_MESH:          # a tapered limb (limb_shape.py)
                e = limb_shape.ends(self.m, d, int(gi))
                if e is None:
                    continue
                sd, n = limb_shape.signed_distance(*e[:2], e[2], e[3], p)
            else:
                if t == mujoco.mjtGeom.mjGEOM_CAPSULE:
                    ax = R[:, 2]
                    c = c + ax * float(clip((p - c) @ ax, -size[1], size[1]))
                elif t != mujoco.mjtGeom.mjGEOM_SPHERE:
                    continue
                v = p - c
                r = float(norm(v))
                sd = r - float(size[0])
                n = v / r if r > 1e-9 else np.array([0.0, 0.0, 1.0])
            if sd < best:
                best, n_best = sd, n
        return best, n_best

    def _keep_lift(self, d: mujoco.MjData, g: Grip, a: np.ndarray) -> np.ndarray:
        """A slipped anchor `a` put back at the height above the held body's skin
        it was latched at: slipping slides it along the skin toward the hand, and
        never lifts it off into the air (or sinks it in)."""
        sd, n = self._skin(d, g.body, a)
        return a if not np.isfinite(sd) else a - n * (sd - g.lift)

    def _grip_fatigue(self, dt: float):
        """Grip stamina: the joints' fast-fatigue law, on the held force's share of
        the hold's max, or a fraction of the squeeze command if that is more."""
        sc, empty = self.muscles.cfg, self.cfg.grip.empty_squeeze
        for h, g in enumerate(self.grips):
            held = min(1.0, float(norm(g.force)) / g.max_force) if g.active and g.max_force > 0 else 0.0
            e = max(held, empty * float(clamp(self.grip_cmd[h], 0.0, 1.0)))
            g.stamina = float(clamp(g.stamina + dt * (sc.joint_recover * (1 - g.stamina) * (1 - e)
                                                         - sc.joint_iso_drain * 1.5 * e * e), 0.0, 1.0))

    # ------------------------------------------------------------------ impacts
    def take_contact_forces(self, region_force: np.ndarray, dt: float, region_speed: np.ndarray | None = None):
        """Feed this physics step's external contact force per region (head, torso,
        limbs), and the closing speed its contacts on each meet at (force-weighted). Spikes above a
        slow running average are impact events. Each one's size is its smacking
        force (HitConfig.smack: peak x min(1, closing speed / smack_speed)): the rigid
        colliders give big force spikes for any touch, where flesh's peak grows with
        the speed it meets at, so leans and brushes come to little. It drains body
        stamina once, when it ends."""
        hc = self.hit_cfg
        spike = region_force - self.hit_baseline
        self.hit_baseline += (region_force - self.hit_baseline) * min(1.0, dt / hc.baseline_tau)
        # closing speed, held briefly: the contact slows them as the force builds
        self.hit_approach *= np.exp(-dt / hc.smack_hold)
        if region_speed is not None:
            np.maximum(self.hit_approach, region_speed, out=self.hit_approach)
        self.impact_onset = False
        for r in range(3):
            if spike[r] > hc.bruise_force:
                self.impact_onset |= self.hit_peak[r] == 0.0
                self.hit_peak[r] = max(self.hit_peak[r], spike[r])
                self.hit_speed[r] = max(self.hit_speed[r], self.hit_approach[r])
            elif self.hit_peak[r] > 0.0:      # event over: apply it
                region = ("head", "torso", "limb")[r]
                smack = hc.smack(self.hit_peak[r], self.hit_speed[r])
                full = (hc.full_drain_head, hc.full_drain_torso, hc.full_drain_limb)[r]
                drain = min(1.0, max(0.0, smack - hc.bruise_force) / (full - hc.bruise_force)
                            / (self.mods.stamina_capacity * self.mods.pain_tolerance))
                self.muscles.body_stamina = max(0.0, self.muscles.body_stamina - drain)
                self.hits.append((region, float(smack), float(drain)))
                self.hit_detail.append((float(self.hit_peak[r]), float(self.hit_speed[r])))
                self.hit_peak[r] = 0.0
                self.hit_speed[r] = 0.0
        self.ripple_onset = False
        for r in range(3):
            if spike[r] > hc.ripple_force:
                self.ripple_onset |= self.rip_peak[r] == 0.0
                self.rip_peak[r] = max(self.rip_peak[r], spike[r])
                self.rip_speed[r] = max(self.rip_speed[r], self.hit_approach[r])
            elif self.rip_peak[r] > 0.0:
                smack = self.rip_peak[r] * min(1.0, self.rip_speed[r] / hc.smack_speed)
                self.ripples.append((("head", "torso", "limb")[r], float(smack),
                                     float(self.rip_peak[r]), float(self.rip_speed[r])))
                self.rip_peak[r] = 0.0
                self.rip_speed[r] = 0.0

    def bruise_size(self, region: str, peak: float) -> float:
        """How big a bruise an impact of `peak` N (smacking force) on `region` leaves, 0..1: 0 at
        bruise_force (the smallest that bruises), 1 at the region's full-drain
        force (this wrestler's toughness included). The viewer draws it from
        about a nipple to about a fist (godot_viewer/wounds.gd)."""
        hc = self.hit_cfg
        full = {"head": hc.full_drain_head, "torso": hc.full_drain_torso, "limb": hc.full_drain_limb}[region]
        return float(clamp((peak - hc.bruise_force) / (full - hc.bruise_force), 0.0, 1.0))

    def release_grips(self):
        for g in self.grips:
            g.body = -1
            g.force[:] = 0.0

    # ------------------------------------------------------------------
    def set_pose(self, d: mujoco.MjData, joint_angles: dict[str, float] | None = None,
                 xy=(0.0, 0.0), yaw: float = 0.0, pitch: float = 0.0, noise: float = 0.0, rng=None,
                 quat=None):
        """Place the wrestler at (xy, yaw) with given joint angles and pelvis pitch,
        resting on the floor, and point all controller targets at that pose. `quat`
        (w, x, y, z) sets the pelvis's whole orientation instead of yaw and pitch
        (the controller's pelvis pitch is still `pitch`): recover's leaned starts."""
        q = self.q_nom.copy()
        g_set = {}                       # the shoulder girdle's angles, if given ("girdle_elev_l", ...: a shikiri start)
        for n, v in (joint_angles or {}).items():
            if n.startswith("girdle_"):
                g_set[n] = v
                continue
            q[self.joint_names.index(n)] = v
        if noise and rng is not None:
            q += rng.uniform(-noise, noise, size=q.shape)
        d.qpos[self.qadr] = clip(q, self.q_lo, self.q_hi)
        r = self.root_q
        d.qpos[r:r + 3] = (xy[0], xy[1], 2.0)
        qy = np.array([np.cos(yaw / 2), 0, 0, np.sin(yaw / 2)])
        qp = np.array([np.cos(pitch / 2), 0, np.sin(pitch / 2), 0])
        if quat is None:
            quat = np.zeros(4)
            mujoco.mju_mulQuat(quat, qy, qp)
        d.qpos[r + 3:r + 7] = quat
        d.qvel[self.root_d:self.root_d + 6] = 0.0
        d.qvel[self.dadr] = 0.0
        if self.g_qadr is not None:      # (the girdle at rest, or as given; plan() places it from the targets after)
            d.qpos[self.g_qadr] = d.qvel[self.g_dadr] = self.girdle_des[:] = 0.0
            if g_set and self.girdle_on:
                self.girdle_des[:] = [[g_set.get(f"{n}_{s}", 0.0) for n in girdle.NAMES] for s in "lr"]
                d.qpos[self.g_qadr] = self.girdle_des
            self._chest_pose = None
        mujoco.mj_kinematics(self.m, d)
        # lowest point of any of our geoms (approx via AABB of geom spheres)
        low = min(geom_low(self.m, d, g) for g in self.geoms)
        d.qpos[r + 2] -= low - 0.001
        mujoco.mj_kinematics(self.m, d)
        self.reset_control()
        # controller state = current pose, so nothing jumps on the first step
        o, Rh, _ = self.heading(d)
        self.targets_local = np.array([(d.site_xpos[self.site[e]] - o) @ Rh for e in EFFECTORS])
        self.targets_cmd = self.targets_local.copy()
        self._tf1, self._tf2 = self.targets_local.copy(), self.targets_local.copy()
        self._af1 = self._af2 = self._hf1 = self._hf2 = None   # (the angles' and head's filter, _filter_targets)
        self.q_des = d.qpos[self.qadr].copy()
        self.qd_des = None
        self.pelvis_pitch = float(pitch)
        self.twist = float(self.q_des[self.twist_i])
        # orientations as yaw/pitch/roll in the heading frame (R = Rz(y) Ry(-p) Rx(r))
        for i, (side, _) in enumerate(SIDES):
            R = Rh.T @ d.xmat[self.b[f"foot_{side}"]].reshape(3, 3)
            self.foot_rot[i] = (np.arctan2(R[1, 0], R[0, 0]), np.arcsin(clip(R[2, 0], -1, 1)),
                                np.arctan2(R[2, 1], R[2, 2]))
        self.foot_rot_cmd = self.foot_rot.copy()
        R = Rh.T @ d.xmat[self.b["head"]].reshape(3, 3)
        self.gaze = np.array([np.arctan2(R[1, 0], R[0, 0]), np.arcsin(clip(R[2, 0], -1, 1))])
        self.gaze_cmd = self.gaze.copy()
        # the shoulders and arm reach from the pose, in the targets' frame, until this episode's first plan
        S, E = d.xanchor[self.arm_jid[:, 0]], d.xanchor[self.arm_jid[:, 1]]
        H = d.site_xpos[[self.site["hand_l"], self.site["hand_r"]]]
        self.shoulder = (S - o) @ Rh
        self.arm_reach = np.linalg.norm(E - S, axis=1) + np.linalg.norm(H - E, axis=1)
        self.overreach = np.zeros(2)


def geom_low(m, d, g) -> float:
    """Lowest world z of a box / capsule / sphere geom, or a tapered limb's cone."""
    e = limb_shape.ends(m, d, g) if m.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH else None
    if e is not None:
        return float(min(e[0][2] - e[2], e[1][2] - e[3]))
    R = d.geom_xmat[g].reshape(3, 3)
    z, size, t = d.geom_xpos[g][2], m.geom_size[g], m.geom_type[g]
    if t == mujoco.mjtGeom.mjGEOM_BOX:
        return float(z - np.abs(R[2, :]) @ size)
    if t == mujoco.mjtGeom.mjGEOM_CAPSULE:
        return float(z - abs(R[2, 2]) * size[1] - size[0])
    return float(z - size[0])
