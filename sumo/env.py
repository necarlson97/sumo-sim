"""Gymnasium environment: one learning wrestler (A), optionally an opponent (B).

Observation and action layouts are identical for every curriculum stage, so a
policy trained on one stage can be loaded straight into the next (absent
objects are zero-filled with a `present` flag).

This module deliberately does not import torch / SB3, so vectorised worker
processes stay small. Frozen opponent policies are loaded lazily.
"""
from __future__ import annotations

import os
from dataclasses import fields

import gymnasium as gym
import mujoco
import numpy as np

from . import body_density, limb_shape, roster
from .body import EFFECTORS, scene_xml
from .athlete import (FEEL_NOISE, LATE_FIELDS, OPP_PRIVATE_FIELDS, OPP_PUBLIC_FIELDS, TRAIT_FIELDS, Athlete,
                      Modifiers, feel_noise)
from .config import SimConfig
from .dohyo import out_past
from .kimarite import ARM, FOOT, HAND, HEAD, LEG, MAWASHI, TORSO, FinishTracker, _part
from .body_tune import joint_damping
from .hip_envelope import JOINTS as HIP_ENV_JOINTS
from .strikes import StrikeTracker
from .wrestler import A_GAIT, N_ACTIONS, Wrestler
from .mathutil import clip, cross, norm

# The observation, block by block (SumoEnv.observe concatenates them in this order).
# Each block's size and meaning is below; OBS_LAYOUTS lists every layout a saved
# policy may have, by block name, and layout_map moves weights and inputs between
# any two of them (train.py load_init, opponent.FrozenPolicy).
#
# self: own body. It ends with the walk command's three actions and the gait
# generator's state (sin, cos of its phase, how engaged it is): the "gait" block,
# 6 inputs added after the first ladder rungs were trained.
SELF_DIM_PRE_GAIT = 198
GAIT_OBS = 6
SELF_DIM = SELF_DIM_PRE_GAIT + GAIT_OBS
OPP_DIM = 37
# The command (Stage.command_obs; stages.C_*): walk velocity, goal, facing, gaze
# (CMD_MAIN), then the gait clock (sin, cos of the stride phase, added later).
# Until 2026-11-19 a box-mode one-hot (3) and a "fight" flag (1) sat between
# them, and a box block (17) before the command: retired with the box and
# mannequin stages (the fight flag said nothing the opponent block's present
# flag doesn't).
CMD_MAIN = 12
CLOCK_DIM = 2
CMD_DIM = CMD_MAIN + CLOCK_DIM
# The asked velocity (the command's first two inputs, stages.C_VEL, m/s) reaches the policy
# unchanged up to VEL_LINEAR m/s and compressed past it (VEL_LINEAR x (1 + log(|v| / VEL_LINEAR))):
# every walk asks under it, so trained policies see exactly what they did, and a 7 m/s run reads
# ~2.9, not ~20 spreads out on the walks' statistics (whose two columns train.py freezes:
# FROZEN_OBS). docs/running.md
VEL_LINEAR = 1.0


def encode_vel(v) -> np.ndarray:
    """The asked velocity's observation (see VEL_LINEAR); identity under it."""
    v = np.asarray(v, dtype=float)
    a = np.abs(v)
    return np.where(a <= VEL_LINEAR, v, np.sign(v) * VEL_LINEAR * (1.0 + np.log(np.maximum(a, VEL_LINEAR) / VEL_LINEAR)))
ACTION_LIMIT = 4.0
# N: lighter opponent contacts don't have their closing speed measured (impacts
# need far more than this, so it only saves the work)
SPEED_MIN_FORCE = 20.0
# s after the episode starts in which no ground thud opens: the bodies settle
# onto the clay from where they were placed (spikes of several kN at ~2 m/s)
THUD_SETTLE = 0.15
# The replay's winces (recording only; godot_viewer/face.gd): each eye shuts while
# the contact force on its side of the body (raw N from anything but the ground,
# summed over the contacts left / right of the chest's midline) is past
# WINCE_FORCE, so a hard press shuts it as well as a blow, and each eye goes by
# its own side. Contacts within WINCE_MID of the midline count on both sides.
# Spans of one side less than WINCE_MERGE apart are joined (the viewer holds an
# eye shut a little past each span's end too).
WINCE_FORCE = 800.0
WINCE_MID = 0.04      # m
WINCE_MERGE = 0.1     # s
# recording: a head jolt from either of these up is logged (_note_head; per control step averages)
HEAD_LIN_FLOOR = 40.0     # m/s^2
HEAD_ANG_FLOOR = 150.0    # rad/s^2
# Who is wrestling (added for body randomization): own height and weight z, the
# log of each of own Modifiers (as the tags declare them), the opponent's height
# and weight z (0 without one). All zero for the untagged median wrestler alone.
MOD_FIELDS = [f.name for f in fields(Modifiers) if f.name not in TRAIT_FIELDS + LATE_FIELDS]
BODY_OBS = 2 + len(MOD_FIELDS) + 2
# Handedness (added for mirror-symmetry training): own and the opponent's, +1
# right-handed, -1 left-handed, 0 neither (Athlete.handedness). The mirror image
# of a right-hander is a left-hander (sumo/mirror.py).
HAND_OBS = 2
# Body-shape and muscle-character traits (Low Centre, Long Reach, Leggy, Supple,
# Twitchy, Diesel): the log of own Modifiers in athlete.TRAIT_FIELDS.
TRAIT_OBS = len(TRAIT_FIELDS)
# Hip height command (added for the crouch_walk rung): the pelvis height asked
# for, x neutral standing, minus 1 (0 = stand normally), and 1 when there is one
# (Stage.height_obs; 0, 0 in stages that don't ask).
HEIGHT_OBS = 2
# Balance sensing (added for push recovery; SumoEnv.foot_pressure), all in the
# heading frame: each foot's ground force / body weight (l, r); each foot's
# centre of pressure minus its foot site (x, y; l then r; 0 when the foot
# carries nothing); the capture point (CoM + CoM velocity / omega, omega =
# sqrt(g / CoM height): where a step would stop the body) relative to the waist
# root (x, y); and the capture point minus the overall centre of pressure (x, y;
# 0 with no foot loaded). What soles and an inner ear would tell a wrestler.
FOOT_OBS = 10
# Touch (added for the bout rungs; SumoEnv._touch_obs), all zero without an opponent:
#   the opponent's balance, as FOOT_OBS (foot loads / their weight, centres of
#     pressure, capture point -- relative to their waist root -- and capture point
#     minus centre of pressure), in my heading frame;
#   their rates: pelvis angular velocity, and 0.3 x the velocity of each effector;
#   each of my hands: holding them, holding their mawashi, the point held (in their
#     pelvis frame: front / side / back of the belt reads the same however we stand);
#   each of their hands holding me: on my mawashi, the point held (my pelvis frame);
#   what I feel of them: their force on my head and trunk, and on my limbs (contacts
#     and grips, over the control step, / my weight), in my heading frame.
GRIP_OBS = 5                       # per hand of mine
HELD_OBS = 4                       # per hand of theirs
TOUCH_OBS = FOOT_OBS + 3 + 3 * len(EFFECTORS) + 2 * GRIP_OBS + 2 * HELD_OBS + 6
# Reach (added 2026-12-08; SumoEnv._reach_obs): what each of my hands would take hold of. The
# opponent block shows only their pelvis, CoM and effectors, so where their elbow, thigh or chest
# is had to be guessed, and the grip block says "belt or not" of a hold. Per hand (l, r), all zero
# without an opponent:
#   the vector from my hand's collider centre to the nearest point of their colliders' surface
#     (my heading frame, m; inside one: the way out);
#   that nearest collider's class, one-hot over REACH_CLASSES;
#   the class of what this hand is holding of them, one-hot over REACH_CLASSES[1:] (the belt is
#     the grip block's "mawashi"; all zero holding nothing).
# Policies from before 2026-12-10 trained with it all zero (and opp_segs, self_segs): FrozenPolicy feeds a
# policy zeros wherever its normalizer says an input never varied.
REACH_CLASSES = ("belt", "trunk", "arm", "leg", "head")
REACH_HAND = 3 + len(REACH_CLASSES) + len(REACH_CLASSES) - 1
REACH_OBS = 2 * REACH_HAND
# The opponent's skeleton (added 2026-12-08; SumoEnv._opp_seg_obs): the opponent block shows their
# pelvis, CoM and effectors only (as DeepMind's football did; the two-character papers give the whole
# body: Won et al. 2021 boxing, SMPLOlympics, Zhang et al. 2023, Rhythm 2026, whose partner-obs
# ablation lost most contact success). Each of OPP_SEGMENTS' frame origin (where it hangs from its
# parent: waist root, spine, neck, shoulders, elbows, hips, knees, ankles; with the effectors, their
# whole skeleton), relative to my heading origin, then 0.3 x each one's velocity, in my heading frame.
# All zero without an opponent.
OPP_SEGMENTS = ("pelvis", "abdomen", "chest", "head", "upper_arm_l", "upper_arm_r", "forearm_l", "forearm_r",
                "thigh_l", "thigh_r", "shin_l", "shin_r", "foot_l", "foot_r")
OPP_SEG_OBS = 6 * len(OPP_SEGMENTS)
# My own skeleton (added 2026-12-08; SumoEnv._self_seg_obs): the same 14 joint points and velocities for my own
# body, in my heading frame. The self block has every joint angle, so this says nothing new, only says it as
# positions: Reda et al. 2020 found Cartesian positions added to joint angles sped the Humanoid's learning (same
# final level); DeepMimic and its line observe per-link positions.
SELF_SEG_OBS = OPP_SEG_OBS
# kimarite.PARTS -> REACH_CLASSES (hands count as the arm, feet as the leg)
_REACH_OF_PART = {MAWASHI: 0, TORSO: 1, ARM: 2, HAND: 2, LEG: 3, FOOT: 3, HEAD: 4}
# Strategy code `z` (added for the drill rungs; docs/strategies.md,
# sumo/strategies.py): a one-hot over STRAT_K slots, constant for the episode
# (Stage.strategy_obs). All zero = "your call", as in every stage before the
# drills and in a share of drill and bout episodes.
STRAT_K = 8
# The Tag Tinkerer's dependent effects and handedness strength (added for the
# sumo rung's trait balancing): the log of own Modifiers in athlete.LATE_FIELDS
# (start stamina, pain tolerance, foot and touch feel, joint endurance, tachiai
# strength, dominant and off arm). None has a side: the arms are "dominant" /
# "off", and handedness says which is which.
LATE_OBS = len(LATE_FIELDS)
# Privileged inputs, for the critic only (asymmetric actor-critic): train.py
# keeps the actor's weights on them at zero, so the policy never depends on them
# and a bout needs nothing it can't sense. The push being applied
# (Stage.privileged_obs: force / body weight, point relative to the waist root,
# both in the heading frame; seconds left; 1 while on) and the hidden body errors
# (log of real / shown, per MOD_FIELDS; 0 unless body randomization hides some).
PUSH_PRIV = 8
PRIV_OBS = PUSH_PRIV + len(MOD_FIELDS)
# beat: a rhythm the stage asks to be played to (Stage.beat_obs: sin, cos of its phase; 0, 0 =
# none). strike's thrusts (stages.Drills.strike_beat) since 2026-11-23: the helped thrusts follow a
# 3 Hz clock, and in the gait clock's place ("clock") the policy stepped to it instead (falls
# 3 -> 18 of 60), so it has its own input.
BEAT_OBS = 2
# The opponent's body (added for the sumo rung; docs/strategies.md section 2): the log of
# their Modifiers, the public ones (athlete.OPP_PUBLIC_FIELDS) for the actor, the last of
# its inputs, and the private ones (OPP_PRIVATE_FIELDS) for the critic only, after
# "priv". As shown (SumoEnv._shown: body randomization's hidden errors stay hidden);
# all zero without an opponent. Size and handedness stay in the body and hand blocks.
OPP_BODY_OBS = len(OPP_PUBLIC_FIELDS)
OPP_PRIV_OBS = len(OPP_PRIVATE_FIELDS)

# The pose to follow (added 2026-12-12 for the pose follower; docs/ceremonies.md, sumo/choreo.py): the
# choreographer's pose in the action's own units (choreo.POSE_DIMS: hand / foot / head targets, the feet's
# turn, twist, gaze, pelvis pitch, grips) and its care mask (choreo.GROUPS: which of them the pose sets),
# now and at choreo.LOOKAHEAD s ahead (Stage.pose_obs). All zero in every stage but choreo.
from .choreo import POSE_OBS  # noqa: E402

OBS_BLOCKS = {
    "self": SELF_DIM_PRE_GAIT, "gait": GAIT_OBS, "opp": OPP_DIM,
    "box": 17,                                       # retired 2026-11-19
    "cmd": CMD_MAIN,
    "cmd_box": 3, "cmd_fight": 1,                    # retired 2026-11-19
    "clock": CLOCK_DIM, "time_left": 1, "body": BODY_OBS, "hand": HAND_OBS, "trait": TRAIT_OBS,
    "height": HEIGHT_OBS, "foot": FOOT_OBS, "touch": TOUCH_OBS, "strat": STRAT_K, "late": LATE_OBS,
    "beat": BEAT_OBS, "priv": PRIV_OBS, "opp_body": OPP_BODY_OBS, "opp_priv": OPP_PRIV_OBS,
    "reach": REACH_OBS, "opp_segs": OPP_SEG_OBS, "self_segs": SELF_SEG_OBS, "pose": POSE_OBS,
}
# Every observation layout a saved policy may have, oldest first; the last is
# today's. To add or remove inputs: a new block in OBS_BLOCKS (if any), a new
# layout here, the observation code (SumoEnv.observe) and the mirror map
# (sumo/mirror.py). Loading, widening / narrowing, opponents and the normalizer
# follow from the block names (layout_map), and scripts/check_layouts.py checks
# every layout round-trips. Policies are saved with their layout's name (the
# VecNormalize pickle's `obs_layout`, train.py); ones saved before that (every
# layout up to v11_late) are known by their input count, unique among them.
OBS_LAYOUTS = {
    "v0": ["self", "opp", "box", "cmd", "cmd_box", "cmd_fight", "time_left"],
    "v1_clock": ["self", "opp", "box", "cmd", "cmd_box", "cmd_fight", "clock", "time_left"],
    "v2_gait": ["self", "gait", "opp", "box", "cmd", "cmd_box", "cmd_fight", "clock", "time_left"],
}
_prev = OBS_LAYOUTS["v2_gait"]
for _name, _add in (("v3_body", "body"), ("v4_hand", "hand"), ("v5_trait", "trait"),
                    ("v6_height", "height"), ("v7_foot", "foot"), ("v8_priv", "priv")):
    _prev = OBS_LAYOUTS[_name] = _prev + [_add]
for _name, _add in (("v9_touch", "touch"), ("v10_strat", "strat"), ("v11_late", "late")):
    _prev = OBS_LAYOUTS[_name] = _prev[:-1] + [_add, "priv"]           # the actor's last, before priv
UNTAGGED_LAYOUTS = list(OBS_LAYOUTS)        # saved before layouts were named: known by input count
OBS_LAYOUTS["v12_no_box"] = [b for b in _prev if b not in ("box", "cmd_box", "cmd_fight")]
OBS_LAYOUTS["v13_beat"] = OBS_LAYOUTS["v12_no_box"][:-1] + ["beat", "priv"]   # the actor's last, before priv
OBS_LAYOUTS["v14_opp_body"] = OBS_LAYOUTS["v13_beat"][:-1] + ["opp_body", "priv", "opp_priv"]
OBS_LAYOUTS["v15_reach"] = OBS_LAYOUTS["v14_opp_body"][:-2] + ["reach", "opp_segs", "priv", "opp_priv"]
OBS_LAYOUTS["v16_self_segs"] = OBS_LAYOUTS["v15_reach"][:-2] + ["self_segs", "priv", "opp_priv"]
OBS_LAYOUTS["v17_pose"] = OBS_LAYOUTS["v16_self_segs"][:-2] + ["pose", "priv", "opp_priv"]
# today's. The pose block is built but not yet in it: the live ladder keeps v16 until the pose follower's
# branch is ready to train and the switch lands between A/B verdicts (docs/ceremonies.md); until then the
# choreo stage's own processes run with $SUMO_OBS_LAYOUT=v17_pose (a temporary development switch, removed
# when v17 becomes today's)
OBS_LAYOUT = os.environ.get("SUMO_OBS_LAYOUT") or "v16_self_segs"
assert OBS_LAYOUT in OBS_LAYOUTS, OBS_LAYOUT


def layout_dim(name: str) -> int:
    return sum(OBS_BLOCKS[b] for b in OBS_LAYOUTS[name])


def tag_src(row: dict | None, name: str, mask=None) -> dict | None:
    """Mark imitation row `row` (Stage.imitation's shape) as coming from source `name` on
    `mask`'s dims (default: the row's own mask), after any sources it already has: the
    replay's "imitate" "src" / ghosts (record only; the trainer never reads it). Names:
    intent (the walk command's intent label), pace (rise pace), help (an imitated hand-hold
    carried out), label (a DAgger label), cue (a self-distilled cue), arm (pull's arm label),
    grip (strike's grip label), belt (belt's arm label), letgo (dodge's let-go), strafe (dodge's
    strafe: the walk command pinned to the cue's), turn (pull's turn label: twist + gait turn)."""
    if row is None:
        return None
    m = np.asarray(row["mask"] if mask is None else mask, dtype=bool).copy()
    row["src"] = [*row.get("src", []), (name, m)]
    return row


def imitate_info(imi: dict) -> dict:
    """A stage's helped-step imitation target (stages.Stage.imitation) for the trainer
    (symmetric_ppo.set_imitate): "action", "mask" (N_ACTIONS), and "idx" / "vals", today's
    observation indices and the raw values the unhelped inputs have there; "weight", the
    row's share in the loss (1: a helped step; Stage.label_weight: an unhelped step's label; either times the row's
    "weight_k", Drills' forced swings), and
    "label" on a DAgger label (Stage.label_help), whatever its weight.
    A self-distillation row ("self", Drills' pull cues) also has "t_idx" / "t_vals": the
    raw values put into the teacher's observation (empty: the observation as it was), and may
    have "fixed" (N_ACTIONS bools): dims whose target is its "action" instead of the teacher's.
    A row with "alts" ((K, N_ACTIONS), Drills' strike strokes) and "alt_groups" (lists of dims) has several
    valid targets: per group, the trainer imitates whichever is nearest the policy's own mean, or with "shown" the
    stroke "strokes" names (per group [id, index]), weighted by its outcome, which a later row of the same worker
    brings ("stroke_done": [id, landed]). "step" ((dims, k)): the trust region on those dims is k x IMITATE_STEP."""
    sl = block_slices()

    def put(inputs):
        idx, vals = [], []
        for block, (within, v) in inputs.items():
            idx += list(range(sl[block].start, sl[block].stop))[within]
            vals += list(np.asarray(v, dtype=float).ravel())
        return np.array(idx, dtype=np.int64), np.array(vals, dtype=np.float32)

    idx, vals = put(imi["inputs"])
    out = {"action": imi["action"], "mask": imi["mask"],
           "weight": float(imi.get("weight", 1.0)) * float(imi.get("weight_k", 1.0)),
           "idx": idx, "vals": vals}
    if imi.get("label"):                 # a DAgger label (Stage.label_help), whatever its weight
        out["label"] = True
    if imi.get("alts") is not None:      # several valid targets (Drills' strike strokes): the trainer imitates,
        out["alts"] = np.asarray(imi["alts"], dtype=np.float32)          # per group of dims, the nearest
        out["alt_groups"] = [np.asarray(g, dtype=np.int64) for g in imi["alt_groups"]]
        if imi.get("strokes") is not None:   # each group's stroke [id, index]; "shown": carried out (helped)
            out["strokes"], out["shown"] = [list(map(int, x)) for x in imi["strokes"]], bool(imi.get("shown"))
    if imi.get("step") is not None:      # a wider (or narrower) trust region on some dims (Drills' strike hands)
        out["step"] = (np.asarray(imi["step"][0], dtype=np.int64), float(imi["step"][1]))
    if imi.get("stroke_done"):           # strokes that ended: [id, landed a counted blow]
        out["stroke_done"] = [[int(i), bool(ok)] for i, ok in imi["stroke_done"]]
    if imi.get("self"):                  # self-distillation (Drills' pull cues): the target is the
        out["self"] = True               # trainer's frozen teacher on the observation with these put in
        out["t_idx"], out["t_vals"] = put(imi.get("teacher_inputs", {}))
        if imi.get("fixed") is not None:     # dims whose target is "action" after all (Drills._with_arm_label)
            out["fixed"] = np.asarray(imi["fixed"], dtype=bool)
    return out


def block_slices(name: str | None = None) -> dict[str, slice]:
    """Each block's columns in layout `name` (default today's)."""
    out, at = {}, 0
    for b in OBS_LAYOUTS[name or OBS_LAYOUT]:
        out[b] = slice(at, at + OBS_BLOCKS[b])
        at += OBS_BLOCKS[b]
    return out


_BY_DIM: dict[int, str] = {}
for _name in UNTAGGED_LAYOUTS:
    assert layout_dim(_name) not in _BY_DIM, f"layouts {_BY_DIM[layout_dim(_name)]} and {_name} share a size"
    _BY_DIM[layout_dim(_name)] = _name


def layout_of(n_in: int, tag: str | None = None) -> str:
    """The layout of a saved policy with `n_in` inputs: its saved name if it has one
    (`tag`), else the untagged layout of that size."""
    if tag is not None:
        assert tag in OBS_LAYOUTS and layout_dim(tag) == n_in, (tag, n_in)
        return tag
    if n_in in _BY_DIM:
        return _BY_DIM[n_in]
    if n_in == layout_dim(OBS_LAYOUT):      # today's, saved without its normalizer
        return OBS_LAYOUT
    raise ValueError(f"no known observation layout with {n_in} inputs (now {layout_dim(OBS_LAYOUT)})")


def saved_layout(zip_path: str, n_in: int) -> str:
    """layout_of for a policy file: the name saved in its _vecnormalize.pkl, if any."""
    import pickle
    vn = zip_path[:-4] + "_vecnormalize.pkl"
    tag = None
    if os.path.exists(vn):
        with open(vn, "rb") as f:
            tag = pickle.load(f).__dict__.get("obs_layout")  # (an unpickled VecNormalize recurses on a missing getattr)
    return layout_of(n_in, tag)


def layout_map(old: str, new: str | None = None) -> np.ndarray:
    """For each column of layout `old`, its column in layout `new` (default today's),
    or -1 where `new` has no such input (a retired block). Blocks only `new` has are
    simply never hit (new inputs)."""
    ns = block_slices(new)
    out = []
    for b, s in block_slices(old).items():
        out += list(range(ns[b].start, ns[b].stop)) if b in ns else [-1] * (s.stop - s.start)
    return np.asarray(out, dtype=int)


_S = block_slices()
_POSE = "pose" in _S                         # (today's layout has the pose block: observe fills it)
OBS_DIM = layout_dim(OBS_LAYOUT)
ACTOR_OBS_DIM = _S["priv"].start
assert all(_S[b].start >= ACTOR_OBS_DIM for b in ("priv", "opp_priv"))   # the critic's inputs come last
CMD0 = _S["cmd"].start                      # the command block's first column (stages.C_* index it)
assert _S["clock"].start == CMD0 + CMD_MAIN  # the command block is contiguous
# Inputs set by the body generator, not by play (own and opponent sizes, modifiers, traits,
# handedness): their normalization comes from the generator's own spread
# (scripts/rescale_inputs.py) and stays there.
STATIC_OBS_BLOCKS = ("body", "hand", "trait", "late", "opp_body", "opp_priv")
# inputs whose VecNormalize statistics are held (train.py freeze_obs_stats): the asked velocity
# where the walking rungs left it, so a run's speeds don't rescale every walk's, and the static
# blocks (a running average over ~2e9 samples never learned a block added late: 2026-12-03)
FROZEN_CMD_OBS = [CMD0, CMD0 + 1]
FROZEN_OBS = FROZEN_CMD_OBS + [k for b in STATIC_OBS_BLOCKS for k in range(_S[b].start, _S[b].stop)]
assert _S["opp"].start == SELF_DIM

# Inputs that only an opponent fills (the opponent block, their sizes and
# handedness in the body block, the touch block, their body's modifiers), today's columns; OPP_PRESENT is
# the opponent block's "present" flag. A policy whose normalizer never saw that
# flag set never had an opponent: those inputs were constant zeros to it, their
# first-layer weights never trained (see opponent.FrozenPolicy, train.py
# silence_unseen_opponent).
_BODY_OPP = _S["body"].start + 2 + len(MOD_FIELDS)                  # body block: opponent's height, weight z
OPP_PRESENT = _S["opp"].start
OPPONENT_COLUMNS = np.concatenate([np.arange(_S["opp"].start, _S["opp"].stop), [_BODY_OPP, _BODY_OPP + 1],
                                   [_S["hand"].start + 1],                # their handedness
                                   np.arange(_S["touch"].start, _S["touch"].stop),
                                   np.arange(_S["opp_body"].start, _S["opp_body"].stop),
                                   np.arange(_S["reach"].start, _S["reach"].stop),
                                   np.arange(_S["opp_segs"].start, _S["opp_segs"].stop),
                                   np.arange(_S["opp_priv"].start, _S["opp_priv"].stop)]).astype(int)


REHEARSAL_DONE = 10 ** 12    # rung steps a rehearsed stage's curriculum is set to: past every ramp


def _pad_action(action) -> np.ndarray:
    """An action as floats, an older policy's shorter one padded with 0 (= untouched)."""
    a = np.asarray(action, dtype=float)
    # (a policy saved before 2026-11-24 has two more: the march and the sprint, last; dropped)
    if a.shape[0] >= N_ACTIONS:
        return a[:N_ACTIONS]
    return np.concatenate([a, np.zeros(N_ACTIONS - a.shape[0])])


class SumoEnv(gym.Env):
    metadata = {"render_modes": ["rgb_array"], "render_fps": 50}

    def __init__(self, stage: str = "stand", sim_cfg: SimConfig | None = None,
                 stage_kwargs: dict | None = None, record: bool = False,
                 render_mode: str | None = None, athletes: list[Athlete | None] | None = None,
                 body_difficulty: float = 0.0, rehearsal: bool = False):
        """`athletes[i]` sets wrestler i's body and trait modifiers (None = the
        default body). With `body_difficulty` > 0 (body randomization, see
        roster.random_athlete) every wrestler is a new made-up one each episode,
        spread over that share of the league.

        `stage` may name several stages, comma-separated: each episode draws one
        (info "stage" names it). A `rehearsal` worker (train.py --rehearse) runs its
        stages as at the end of their own rungs: their curricula (Stage.set_progress:
        training aids, head cost, walking starts) are set to finished once, and the
        set_progress calls that follow, which count the *current* rung's steps, pass
        it by; without that every rung's start switched the old aids back on."""
        from .stages import make_stage
        self.cfg = sim_cfg or SimConfig()
        self.stages = [make_stage(s, **(stage_kwargs or {})) for s in stage.split(",")]
        self.stage = self.stages[0]
        self.rehearsal = rehearsal
        if rehearsal:
            for s in self.stages:
                s.set_progress(REHEARSAL_DONE)
        self.athletes = list(athletes or [])
        self.body_difficulty = float(body_difficulty)
        # intent labels for the walk command (set_intent_label, train.py --intent-label): each
        # step with no other imitation target, wrestler A's walk command (forward, left) is
        # labelled with the one asking the gait for the velocity the stage asks of A
        # (Stage.intent_velocity; stages that ask none get no label), at this weight (< 1: a
        # label row, not a helped step; symmetric_ppo's imitation, train.py --imitate). 0: off.
        # (Until v4 of scripts/step_apart.py the label was the body's own motion: that taught
        # the command to copy a shove's drift, which zeroes the gait's catch-step error.)
        self.intent_label = 0.0
        self.body_weights: dict | None = None     # the body teacher's region shares (set_body_weights)
        self.body_region: str | None = None       # this episode's A body region (body-randomized only)
        self.type_dials: dict[str, dict] | None = None   # set_type_dials
        self.stage_weights: dict | None = None           # set_stage_weights
        self.stage_dials: dict | None = None             # set_stage_dials
        self._tags = roster.load_tags() if self.body_difficulty > 0 else None
        self._shown: dict[int, Modifiers] = {}    # wrestler -> modifiers its body block shows, if not its own
        self._renderer = None
        self._build()
        self.dt = self.cfg.timestep * self.cfg.frame_skip
        # The policy may output up to +-ACTION_LIMIT; the wrestler clips to [-1, 1]
        # and stages charge a penalty for the excess (see Stage.posture_terms).
        # Without that slack, Gaussian means drift past the clip where PPO gets no
        # gradient, and the policy ends up stuck bang-bang.
        self.action_space = gym.spaces.Box(-ACTION_LIMIT, ACTION_LIMIT, (N_ACTIONS,), np.float32)
        self.raw_action = np.zeros(N_ACTIONS)
        self.observation_space = gym.spaces.Box(-np.inf, np.inf, (OBS_DIM,), np.float32)
        self.render_mode = render_mode
        self.record = record
        self.frames: list[np.ndarray] = []
        # joint loads past the end of range (injuries.py), for bouts; off in training
        self.track_joints = False
        self.joint_loads = None
        self.t = 0.0
        self.rng = np.random.default_rng()
        self.command = [np.zeros(CMD_DIM), np.zeros(CMD_DIM)]
        self._vel = np.zeros(6)
        # continuing a bout (sumo/continuation.py): per wrestler, a Role that stands in
        # for the stage in what that wrestler is asked (its command, hip height, strategy
        # and clock inputs, and what its hip-height action is relative to), None = the
        # stage's; and play_on: an ending the stage calls is recorded (result) but the
        # episode's close (open strikes, the last thuds) waits for end_recording()
        self.roles: list | None = None
        self.play_on = False

    def _resolve_athletes(self) -> list[Athlete]:
        n = self.stage.scene.n_wrestlers
        return [(self.athletes[i] if i < len(self.athletes) and self.athletes[i] is not None
                 else Athlete(body=self.cfg.body)) for i in range(n)]

    def set_athletes(self, athletes: list[Athlete | None], shown: dict[int, Modifiers] | None = None):
        """Change who is wrestling; the model is rebuilt on the next reset().
        `shown[i]`: the modifiers wrestler i's observation reports, when they
        differ from the real ones (hidden nuisance errors)."""
        self.athletes = list(athletes)
        self._shown = dict(shown or {})

    def set_body_difficulty(self, difficulty: float):
        """Body difficulty (share of the league randomized over) for the following episodes (0 = off)."""
        self.body_difficulty = float(difficulty)
        if self.body_difficulty > 0 and self._tags is None:
            self._tags = roster.load_tags()

    def set_dials(self, dials: dict, own: bool = True):
        """A rung's difficulty dials (sumo/difficulty.py) for the following episodes:
        'body' -> set_body_difficulty (on every
        worker), the rest -> the stage's (Stage.set_dial; only when `own`: rehearsal
        workers keep their own stage's)."""
        if "body" in dials:
            self.set_body_difficulty(dials["body"])
        if own:
            for k, v in dials.items():
                if k != "body":
                    for s in self.stages:
                        s.set_dial(k, v)

    def set_type_dials(self, per_type: dict[str, dict] | None):
        """Dials per episode type (sumo/difficulty.py TypedAdapter): each following
        episode draws its type first and runs at that type's dials (set_dials, body
        included). None: back to whatever set_dials last set."""
        self.type_dials = {t: dict(v) for t, v in per_type.items()} if per_type else None

    def set_stage_weights(self, weights: dict | None):
        """Shares of this worker's stages, by name (the rehearsal teacher's,
        teacher.SlipTeacher); None: even."""
        self.stage_weights = dict(weights) if weights else None

    def set_stage_dials(self, per_stage: dict | None):
        """Dials for some of a rehearsal worker's stages, {stage: {"values": {dial: v},
        "types": {type: {dial: v}}}}: a stage rehearsed ahead of its own rung (ladder.py
        "rehearse forward") runs where its own training had got to, each episode type at
        its own dials, not as a finished rung. Others run as before."""
        self.stage_dials = {k: dict(v) for k, v in per_stage.items()} if per_stage else None

    def episode_types(self) -> dict[str, float]:
        """This worker's (first) stage's episode types at their nominal shares."""
        return self.stage.episode_types()

    def set_type_weights(self, weights: dict | None):
        """The teacher's episode-type shares (Stage.set_type_weights) for the following
        episodes of this worker's stage (not used on rehearsal workers)."""
        for s in self.stages:
            s.set_type_weights(weights)

    def body_regions(self) -> dict[str, float]:
        """The body regions (roster.body_region) at their nominal shares, for the body
        teacher; {} without body randomization."""
        return roster.region_shares() if self.body_difficulty > 0 else {}

    def set_body_weights(self, weights: dict | None):
        """The body teacher's region shares for the following episodes' wrestler A
        (None: sizes drawn as random_size_z draws them)."""
        self.body_weights = dict(weights) if weights else None

    def _body_block(self, i: int) -> np.ndarray:
        a = self._built_for[i]
        mods = self._shown.get(i, a.mods)
        opp, hand = np.zeros(2), [a.handedness, 0.0]
        if len(self._built_for) > 1:
            opp = np.array(roster.body_z(self._built_for[1 - i]))
            hand[1] = self._built_for[1 - i].handedness
        return np.concatenate([roster.body_z(a), np.log([getattr(mods, f) for f in MOD_FIELDS]), opp, hand,
                               np.log([getattr(mods, f) for f in TRAIT_FIELDS])])

    def _opp_blocks(self, i: int) -> tuple[np.ndarray, np.ndarray]:
        """OPP_BODY_OBS and OPP_PRIV_OBS for wrestler i: the log of the opponent's public and
        private Modifiers (as shown), or zeros without an opponent."""
        if len(self._built_for) < 2:
            return np.zeros(OPP_BODY_OBS), np.zeros(OPP_PRIV_OBS)
        j = 1 - i
        mods = self._shown.get(j, self._built_for[j].mods)
        return (np.log([getattr(mods, f) for f in OPP_PUBLIC_FIELDS]),
                np.log([getattr(mods, f) for f in OPP_PRIVATE_FIELDS]))

    def _late_block(self, i: int) -> np.ndarray:
        """LATE_OBS for wrestler i: the log of its LATE_FIELDS modifiers (as shown)."""
        mods = self._shown.get(i, self._built_for[i].mods)
        return np.log([getattr(mods, f) for f in LATE_FIELDS])

    def _numb(self, obs: np.ndarray, sl: slice, feel: float, scale: float):
        """Add foot_feel / touch_feel noise to obs[sl] in place (nothing drawn at full feel)."""
        k = feel_noise(feel)
        if k > 0.0:
            obs[sl] += self.rng.normal(0.0, scale * k, obs[sl].shape)

    def _build(self):
        """(Re)compile the MuJoCo model for the current athletes."""
        spec = self.stage.scene
        self._built_for = self._resolve_athletes()
        if self._renderer is not None:
            self._renderer.close()
            self._renderer = None
        self.model = mujoco.MjModel.from_xml_string(scene_xml(self.cfg, spec, self._built_for))
        self.data = mujoco.MjData(self.model)
        self._gravity0 = self.model.opt.gravity.copy()     # (reset restores it: Recover lowers it)
        m = self.model
        self.wrestlers = [Wrestler(m, "a_", self.cfg, self._built_for[0])]
        if spec.n_wrestlers > 1:
            self.wrestlers.append(Wrestler(m, "b_", self.cfg, self._built_for[1]))
        self.me = self.wrestlers[0]
        self.opp = self.wrestlers[1] if len(self.wrestlers) > 1 else None
        # the last moments of a bout, for naming the winning technique
        self.finish = FinishTracker(self) if self.opp is not None else None
        self.floor = m.geom("floor").id
        # the ground: the floor, and on the dohyo also its clay, slopes and bales.
        # Touching a ring bale never counts as out (it is part of the ring).
        names = [m.geom(g).name for g in range(m.ngeom)]
        self.is_ground = [g == self.floor or n.startswith(("clay", "bale_", "edge_bale_"))
                          for g, n in enumerate(names)]
        self.is_ring_bale = [n.startswith("bale_") for n in names]
        # Out is touching the ground beyond the bales, as in the rules: on the dohyo past
        # their outer edge (ring_radius is their inner one, and the tokudawara stand
        # further out), so a heel jammed against the straw's foot is still in. Flat
        # stages keep the drawn ring.
        self._on_dohyo = any(self.is_ring_bale)
        # geom -> owning wrestler index (-1 = world)
        self.geom_owner = np.full(m.ngeom, -1)
        for i, w in enumerate(self.wrestlers):
            self.geom_owner[w.geoms] = i
        # the same as Python lists, for _scan_contacts' per-contact loop
        self._geom_owner_list = self.geom_owner.tolist()
        self._foot_geoms_list = [w.foot_geoms.tolist() for w in self.wrestlers]
        # hand geom -> (wrestler, hand), for strikes on the opponent
        self.hand_of = {int(g): (i, h) for i, w in enumerate(self.wrestlers) for h, g in enumerate(w.hand_geoms)}
        self.strikes = [StrikeTracker(self, i) for i in range(len(self.wrestlers))] \
            if len(self.wrestlers) > 1 else []
        # what each wrestler's hands may grab, as geom -> (body, max hold force, that
        # force before grip_resist, reach): the opponent's mawashi (wrapped-finger
        # grip) and the rest of them (flesh). A slippery (high grip_resist)
        # opponent is harder to hold, and slips short of the reach.
        gc = self.cfg.grip
        self.grippable = []
        for i, w in enumerate(self.wrestlers):
            g = {}
            for j, o in enumerate(self.wrestlers):
                if j != i:
                    for x in o.geoms:
                        f, r = (gc.max_force_mawashi, gc.reach_mawashi) if x == o.mawashi_geom                             else (gc.max_force_flesh, gc.reach_flesh)
                        g[int(x)] = (int(m.geom_bodyid[x]), f / o.mods.grip_resist, f, r)
            self.grippable.append(g)
        self._reach_geoms = [self._reach_table(i) for i in range(len(self.wrestlers))]
        # each wrestler's OPP_SEGMENTS bodies and their kinematic tree roots (for _opp_seg_obs)
        self._seg_ids = [np.array([m.body(w.p + s).id for s in OPP_SEGMENTS]) for w in self.wrestlers]
        self._seg_roots = [m.body_rootid[s] for s in self._seg_ids]
        # body -> REACH_CLASSES index, for the class of a hold (-1: not a wrestler's)
        self._reach_of_body = np.full(m.nbody, -1)
        for w in self.wrestlers:
            for b in w.body_ids:
                self._reach_of_body[b] = _REACH_OF_PART.get(_part(m.body(b).name[len(w.p):]), -1)
        self._f6 = np.zeros(6)
        # stages may change model constants for an episode (until 2026-11-19 the
        # mannequin's sole friction); every reset starts from the built model's
        self._geom_friction0 = m.geom_friction.copy()
        self._geom_priority0 = m.geom_priority.copy()
        # the bodies' tunes (sumo/body_tune.py): both the human body, with their joints' damping (a stage
        # may put B on another for an episode: set_tune; every reset puts it back, `_tune0`)
        self._dof_damping0 = m.dof_damping.copy()      # (body.py's, before any tune's)
        self._jnt_range0 = m.jnt_range.copy()          # (likewise)
        for i, w in enumerate(self.wrestlers):
            self.set_tune(i, w.tune)
        self._tune0 = [w.tune for w in self.wrestlers]
        # touch block: per wrestler, the opponent's force on (head and trunk, limbs),
        # summed over the control step's physics steps; geom / body -> which of the two
        self._feel = np.zeros((len(self.wrestlers), 2, 3))
        self._limb_of = {g: int(r == 2) for w in self.wrestlers for g, r in w.geom_region.items()}
        self._limb_of_body = {int(m.geom_bodyid[g]): v for g, v in self._limb_of.items()}

    # ------------------------------------------------------------------ gym API
    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        if seed is not None:
            self.rng = np.random.default_rng(seed)
        self.episode_seed = seed           # (None: the stream goes on; ladder evals seed each one)
        if len(self.stages) > 1:           # several stages: draw this episode's
            if self.stage_weights:         # (the rehearsal teacher's shares, else even)
                p = np.array([self.stage_weights.get(s.name, 0.0) for s in self.stages], float)
                k = int(self.rng.choice(len(self.stages), p=p / p.sum())) if p.sum() > 0                     else int(self.rng.integers(len(self.stages)))
            else:
                k = int(self.rng.integers(len(self.stages)))
            new = self.stages[k]
            rebuild = new.scene != self.stage.scene
            self.stage = new
            if rebuild:
                self._build()
        # the world's gravity as compiled, whatever the last episode's stage did with it (Recover's
        # hand-hold lowers it; until 2026-11-24 only Locomotion stages put it back)
        self.model.opt.gravity[:] = self._gravity0
        own = (self.stage_dials or {}).get(self.stage.name)
        if own:                            # a stage rehearsed at its own difficulty (set_stage_dials)
            per = own.get("types") or {}
            kind = self.stage.draw_type(self.rng) if per else None
            if kind is not None:
                self.stage.pending_type = kind
            for k, v in (per.get(kind) or own.get("values") or {}).items():
                if k != "body" and k in self.stage.DIALS:
                    self.stage.set_dial(k, v)
        elif self.type_dials:              # its type first: the body and dials follow it
            kind = self.stage.draw_type(self.rng)
            self.stage.pending_type = kind
            if kind in self.type_dials:
                self.set_dials(self.type_dials[kind])
        n = self.stage.scene.n_wrestlers
        self.body_region = None
        if self.body_difficulty > 0:
            a = self._resolve_athletes()
            for i in range(n):
                region = None
                if i == 0 and self.body_weights:       # the body teacher's pick for the learner
                    names = list(self.body_weights)
                    p = np.array([self.body_weights[k] for k in names], float)
                    region = names[int(self.rng.choice(len(names), p=p / p.sum()))]
                a[i], self._shown[i] = roster.random_athlete(self.rng, self.body_difficulty, self._tags,
                                                             region=region)
                if i == 0:
                    hz, wz = roster.body_z(a[0])
                    d = max(self.body_difficulty, 1e-6)
                    self.body_region = roster.body_region(hz / d, wz / d)
            self.athletes = a
        if n > 1 and getattr(self.stage, "b_own_size", None):
            # (stages.Carry: B a default-modifier wrestler of A's height and A's weight up to a BMI of b_own_size,
            # in training and at the gate alike; any draw above still made, so the stream is as it was)
            a = self._resolve_athletes()
            h, kg = a[0].body.height, min(a[0].body.mass, float(self.stage.b_own_size) * a[0].body.height ** 2)
            if a[1].name != "b_own" or abs(a[1].body.height - h) > 1e-6 or abs(a[1].body.mass - kg) > 1e-3:
                a[1] = roster.size_athlete(roster.value_to_z(100.0 * h, roster.POP.height_cm),
                                           roster.value_to_z(kg, roster.POP.weight_kg), name="b_own")
                self._shown[1] = a[1].mods
                self.athletes = a
        if n > 1 and getattr(self.stage, "size_b", None) is not None:
            # (stages.DrillsAll's lift, `lift_size`: B drawn against A's size, `size_b`'s candidates tried in turn and the
            # first whose belt A's hands reach kept (`reach_miss` within `lift_reach_tol`), else the nearest miss)
            a = self._resolve_athletes()
            cands = self.stage.size_b(self, a[0], self.rng)
            self.stage.reach_now = None
            if cands:
                best = None
                for c in cands:
                    a[1], self._shown[1] = c, c.mods
                    self.athletes = list(a)
                    if self._resolve_athletes() != self._built_for:
                        self._build()
                    miss = float(self.stage.reach_miss(self))
                    if best is None or miss < best[0]:
                        best = (miss, c)
                    if miss <= self.stage.lift_reach_tol:
                        break
                a[1], self._shown[1] = best[1], best[1].mods
                self.athletes = list(a)
                self.stage.reach_now = best[0]
        if self._resolve_athletes() != self._built_for:
            self._build()
        self._body_obs = [self._body_block(i) for i in range(len(self.wrestlers))]
        self._late_obs = [self._late_block(i) for i in range(len(self.wrestlers))]
        self._opp_obs = [self._opp_blocks(i) for i in range(len(self.wrestlers))]
        self.model.geom_friction[:] = self._geom_friction0
        self.model.geom_priority[:] = self._geom_priority0
        for i, tune in enumerate(self._tune0):          # (a stage's tune for last episode's B undone)
            if self.wrestlers[i].tune is not tune:
                self.set_tune(i, tune)
        mujoco.mj_resetData(self.model, self.data)
        self.t = 0.0
        self.frames = []
        # for the replay's training panel: per frame, the reward of the step that
        # led to it, split into the stage's named terms, and the raw policy action
        self.step_log = {"reward": [], "terms": [], "action": [], "height_base": [], "imitate": []}
        self._last_reward, self._last_terms = 0.0, {}
        self.raw_action = np.zeros(N_ACTIONS)    # (a lead-in's last frame logged the last episode's)
        self.roles, self.play_on = None, False   # (a new episode is the stage's: sumo/continuation.py)
        # outside pushes (a stage's xfrc_applied, e.g. stand_perturbed's shoves):
        # {t0, t1, body, force (world N), at (the body's COM, in its own frame)},
        # and if it's past bruise_force, hit (where a pusher would meet the skin,
        # in the body's frame) and bruise (its size, Wrestler.bruise_size)
        self.push_log = []
        self._push_open = {}      # body id -> its entry in push_log, while still pushing
        self.assist_log = []      # per frame, the stage's training assist level (0..1)
        # a stage's lead-in (e.g. a walking start, played out in its reset): when
        # recording, its frames go in the replay too, flagged in control_log, and
        # the replay's clock (rec_t) runs lead_t ahead of self.t from then on
        self.control_log = []     # per frame, 1 while the lead-in drives the wrestler, else 0
        # per frame, how much of the policy's action the stage's hand-hold took over
        # (Stage.shape_action's steering, 0..1: e.g. crouch_walk's posture)
        self.steer_log = []
        self.height_log = []      # per frame, the stage's asked-for pelvis height (m, None = none)
        self.press_log = []       # per frame, N the stage presses the hips down with (Stage.down_press)
        self.hint_log = []        # per frame, the stage's velocity hint (world xy m/s, None = none; Stage.vel_hint)
        self.goal_log = []        # per frame, the spot the stage wants reached (world xy m, None = none; Stage.goal_spot)
        self.stall_log = []       # per frame, how near a no-progress ending is (0..1, None = none; Stage.stall_level)
        self.help_log = []        # per frame, what a drill's helpers did (Stage.help_row: a dict, None = nothing)
        self.speed_log = []       # per frame, [asked, actual] planar m/s of A's hips (Stage.speed_readout stages; None = not asking)
        # per wrestler, per frame: where its hands, feet and head are asked to be (Wrestler.reach_ghosts:
        # centres hand_l, hand_r, foot_l, foot_r, head, then the feet's and the head's quaternions, then
        # each one's effort 0..1, Wrestler.effort), the viewer's reach ghosts
        self.reach_log = [[] for _ in self.wrestlers]
        # per wrestler, per frame: a multi-expert policy's gate weights on the step that led to it
        # (sumo/moe_policy.py; None: no multi-expert policy drove that wrestler then), noted by
        # drive() / Stage.drive_b (note_gate), for the viewer's gate band and dial (gate_band.gd)
        self.gate_log = [[] for _ in self.wrestlers]
        self.lead_t = 0.0
        self._controlled = None   # the lead-in's action, while recording one of its frames
        self.face_log = [{"stamina": [], "effort": [], "joints": [], "strain": [], "hits": [], "strikes": [], "feet": [],
                          "balance": [], "ring": [], "winces": []}
                         for _ in self.wrestlers]
        self._face_pending = [{"hit": None, "strike": False} for _ in self.wrestlers]
        # per wrestler, the most force on its left / right side in any physics step
        # since the last frame, and each side's latest wince span ([t0, t1, side])
        self._side_max = np.zeros((len(self.wrestlers), 2))
        self._wince_last = [[None, None] for _ in self.wrestlers]
        # for the replay's event icons: each hand's hold per frame, and every impact
        # (where it landed, who delivered it, and once it ends, how hard it was)
        self.event_log = [{"grips": [], "grip_ends": [], "impacts": [], "ripples": [], "touches": [], "motion": [],
                           "thuds": [], "bales": []} for _ in self.wrestlers]
        self._thuds = [{} for _ in self.wrestlers]              # own geom -> ground spike state (_note_thuds)
        self._impact_new = [[] for _ in self.wrestlers]
        self._impact_open = [{} for _ in self.wrestlers]     # region -> unfinished impact
        self._hits_seen = [len(w.hits) for w in self.wrestlers]
        self._ripple_new = [[] for _ in self.wrestlers]
        self._ripple_open = [{} for _ in self.wrestlers]     # region -> unfinished ripple
        self._clock0 = (0.0, 0.0)                           # (replay clock, physics time) at the step's start
        self._ripples_seen = [len(w.ripples) for w in self.wrestlers]
        self._grip_ends = [[None, None] for _ in self.wrestlers]
        self._floor_seen = [set() for _ in self.wrestlers]     # geoms on the floor last step
        # recording: own geom -> [peak N, closing m/s, point] on a ring bale this frame, and last frame's
        self._bale_now = [{} for _ in self.wrestlers]
        self._bale_seen = [set() for _ in self.wrestlers]
        self._floor_at = {}                                     # geom -> latest floor contact point
        self._floor_out = {}                                    # geom -> was that contact outside the ring
        self.result = None
        for w in self.wrestlers:
            for g in w.grips:
                g.reset()         # (the stage's set_pose would too, but a lead-in records frames
                                  # first: their slip, against _slid_seen, came out as minus the
                                  # last episode's total)
        self._slid_seen = [[g.slid for g in w.grips] for w in self.wrestlers]
        self.events = self._empty_events()
        self._feel[:] = 0.0
        if self.track_joints or self.record:      # (recording: for the measurements, sumo/measure.py)
            from .injuries import JointLoads
            if self.joint_loads is None or self.joint_loads.model is not self.model:
                self.joint_loads = JointLoads(self.model, self.wrestlers)
            self.joint_loads.reset()
        else:
            self.joint_loads = None
        if self.finish is not None:
            self.finish.reset()
        for s in self.strikes:
            s.reset()
        self.stage.steering = 0.0         # no action shaped yet this episode
        # nor a previous action for the jerk cost (posture_terms): the first step
        # used to be charged against the last episode's final action
        self.stage.__dict__.pop("_prev_action", None)
        for w in self.wrestlers:
            w.grip_scale = 1.0            # (a stage's reset may lower it: Drills.grip)
            w.grip_allow = None           # (a stage's helper may narrow it: Drills.shape_action)
            w.grip_snap = None            # (a stage's hand-hold may set it: Drills.belt_snap)
        self.stage.reset(self, self.rng)
        self.stage.pending_type = None    # (a stage that didn't draw one, e.g. a forced goal)
        # an intimidating wrestler's opponent comes to the tachiai already drained
        for i, w in enumerate(self.wrestlers):
            for j, o in enumerate(self.wrestlers):
                if j != i:
                    o.muscles.body_stamina = min(o.muscles.body_stamina, w.mods.opponent_start_stamina)
        for w in self.wrestlers:          # and a wrestler with poor start stamina comes to it short
            w.muscles.body_stamina = min(w.muscles.body_stamina, w.mods.start_stamina)
        mujoco.mj_forward(self.model, self.data)
        mujoco.mj_subtreeVel(self.model, self.data)
        self._scan_contacts()
        self.head_vel = [self._site_vel(w.site["head"]) for w in self.wrestlers]
        self.head_spin = [self._site_vel(w.site["head"], angular=True) for w in self.wrestlers]
        self.head_log = [[] for _ in self.wrestlers]     # recording: head jolts (sumo/measure.py "head")
        self._head_open = [None for _ in self.wrestlers]
        self.head_acc = [0.0 for _ in self.wrestlers]
        if self.record:
            self._record()
        return self.observe(0), {}

    def set_progress(self, steps: int):
        """Training steps done so far on the current ladder rung (for stage curricula;
        a rehearsal worker's stages stay finished)."""
        if self.rehearsal:
            return
        for s in self.stages:
            s.set_progress(steps)

    def set_tune(self, i: int, tune):
        """Wrestler i on body_tune.BodyTune `tune` (Wrestler.set_tune) with its joints' MuJoCo
        damping: by group under `tune.damping`, else body.py's."""
        w, m = self.wrestlers[i], self.model
        w.set_tune(tune)
        for j, s in enumerate(w.specs):      # the tune's ranges (BodyTune.ranges), else the built model's (body.py's
            jid = w.jids[j]                  # MJCF text rounds them: the IK's q_lo / q_hi stay unrounded, as always)
            own = s.name in tune.ranges or (w.hip_env is not None and s.name in HIP_ENV_JOINTS)
            m.jnt_range[jid] = (w.q_lo[j], w.q_hi[j]) if own else self._jnt_range0[jid]
        for j, name in enumerate(w.joint_names):
            m.dof_damping[w.dadr[j]] = joint_damping(name) if tune.damping else self._dof_damping0[w.dadr[j]]

    def set_intent_label(self, weight: float):
        """Intent labels for the walk command at `weight` (0: off); see `intent_label`."""
        self.intent_label = float(weight)

    def intent_command(self, i: int = 0) -> np.ndarray | None:
        """The (forward, left) walk command, as the policy outputs it (dead zone included),
        asking wrestler i's gait for the velocity the stage asks of A (Stage.intent_velocity),
        or None where it asks none (or for B)."""
        v = self.stage.intent_velocity(self) if i == 0 else None
        if v is None:
            return None
        w = self.wrestlers[i]
        return w.gait.command_for(v, w.k)

    def _intent_row(self):
        """This step's intent label (`intent_label`), shaped as Stage.imitation's, or None."""
        from .wrestler import A_GAIT
        c = self.intent_command(0)
        if c is None:
            return None
        target = np.zeros(N_ACTIONS)
        mask = np.zeros(N_ACTIONS, dtype=bool)
        target[A_GAIT.start:A_GAIT.start + 2] = c        # (the turn is left to the policy)
        mask[A_GAIT.start:A_GAIT.start + 2] = True
        return tag_src({"action": target.astype(np.float32), "mask": mask, "inputs": {}, "weight": self.intent_label},
                       "intent")

    def drive(self, i: int, policy, obs) -> np.ndarray:
        """Wrestler i's action from `policy` (an opponent.FrozenPolicy) on `obs`. Drive saved
        policies through this, not policy(obs) alone."""
        if i == 0 and self.record:  # (self-distillation rows show this policy's answer to the cues: _record)
            self._drive_obs = (policy, obs)
        a = policy(obs)
        self.note_gate(i, policy)
        return a

    def note_gate(self, i: int, policy) -> None:
        """When recording: wrestler i's action this step came from `policy`; keep its multi-expert
        gate weights (FrozenPolicy.gate, None for a plain MLP) for the replay's "gate" rows."""
        if self.record:
            g = getattr(policy, "gate", None)
            w = g() if callable(g) else None
            if w is not None:
                self.__dict__.setdefault("_gate_now", {})[i] = w

    def _role(self, i: int):
        return self.roles[i] if self.roles and i < len(self.roles) else None

    def step(self, action, opp_action=None):
        """`opp_action`: wrestler B's action from outside (sumo/continuation.py), in
        place of the stage's opponent_action."""
        m, d = self.model, self.data
        self.raw_action = _pad_action(action)
        role = self._role(0)
        self.stage._imitate = None    # (a helped step's imitation target, if shape_action leaves one)
        self.stage._help_k = 0.0      # (the share of the action a help took over, Stage.apply_help)
        intent = self._intent_row() if self.intent_label > 0.0 and role is None else None
        if role is None:
            pre = self.me.targets_local[2:4, 2].copy()                  # (the rise pace label's start)
            self.me.set_action(self.stage.shape_action(self, self.raw_action), self.dt, d)
            if intent is not None and self.stage._imitate is None:      # (a help's own target first)
                self.stage._imitate = intent
            if self.stage.rise_pace > 0.0 and (self.stage._imitate is None or self.stage._imitate is intent):
                pace = self.stage.pace_row(self, pre)                   # (Stage.rise_pace: merged into the
                if pace is not None:                                    #  intent label's row, its weight)
                    if self.stage._imitate is None:
                        self.stage._imitate = pace
                    else:
                        row = dict(intent, action=intent["action"].copy(), mask=intent["mask"].copy())
                        row["action"][pace["mask"]] = pace["action"][pace["mask"]]
                        row["mask"] |= pace["mask"]
                        self.stage._imitate = tag_src(row, "pace", pace["mask"])
        else:                     # (no stage hand-hold: the role asks, the policy answers)
            role.before_step(self, 0)
            self.me.set_action(self.raw_action, self.dt, d)
        if self.opp is not None:
            if opp_action is None:
                self.opp.set_action(_pad_action(self.stage.opponent_action(self)), self.dt, d)
            else:
                if self._role(1) is not None:
                    self._role(1).before_step(self, 1)
                self.opp.set_action(_pad_action(opp_action), self.dt, d)
        for w in self.wrestlers:
            w.begin_step(d)
        self.events = self._empty_events()
        self._feel[:] = 0.0
        self._clock0 = (self.rec_t, float(d.time))     # replay clock vs physics time this step (_note_thuds)
        if self.finish is not None:
            self.finish.begin_step()
        h = self.cfg.timestep
        me = self.wrestlers[0]
        me.knee_stop[:] = 0.0                    # (the locks cost: A's knees' straight stops)
        for w in self.wrestlers:                 # (the hips' envelope: the stretch pain's sums)
            if w.hip_env is not None:
                w.hip_env.begin_step()
        for _ in range(self.cfg.frame_skip):
            d.qfrc_applied[:] = 0.0
            touching = self._scan_contacts(h)
            for i, w in enumerate(self.wrestlers):
                held = [g.body for g in w.grips] if self.record else None
                w.update_grips(d, touching[i], self.grippable[i], h)
                if held is not None:      # how any hold that just ended, ended
                    for hand, g in enumerate(w.grips):
                        if g.ended:
                            self._grip_ends[i][hand], g.ended = g.ended, None
                if held is not None and self.opp is not None:     # a fresh grip on the opponent
                    o = self.wrestlers[1 - i]
                    if any(g.body != b and g.body in o.body_ids for g, b in zip(w.grips, held)):
                        self._face_pending[i]["strike"] = True
                if self.opp is not None:
                    self._feel_grips(i)
                w.actuate(d, h)
            self.stage.perturb(self, h)
            mujoco.mj_step(m, d)
            if self.joint_loads is not None:
                self.joint_loads.substep(d, h)
            me.add_knee_stop(d, 1.0 / self.cfg.frame_skip)
        self._scan_contacts()
        for w in self.wrestlers:
            w.end_step(self.dt)
        mujoco.mj_subtreeVel(m, d)
        for i, w in enumerate(self.wrestlers):      # head acceleration, for the steadiness penalty
            v = self._site_vel(w.site["head"])
            self.head_acc[i] = float(norm(v - self.head_vel[i])) / self.dt
            self.head_vel[i] = v
            if self.record:
                self._note_head(i)
        self.t += self.dt
        if self.joint_loads is not None:
            self.joint_loads.end_step(self.t)
        if self.finish is not None:
            self.finish.end_step(self)
        reward, terminated, info = self.stage.evaluate(self)
        if terminated:            # shaping potentials pay back to a terminal 0 (sumo/shaping.py)
            end = self.stage.close_shaping(self)
            if end:
                reward += end
                terms = getattr(self.stage, "terms", None)
                if terms is not None:
                    terms["shaping_end"] = end
        if len(self.stages) > 1:
            info["stage"] = self.stage.name
        if self.stage._imitate is not None:
            info["imitate"] = imitate_info(self.stage._imitate)
        free = self.stage.caps_free(self)
        if free:
            info["caps_free"] = free                  # dims CAPS leaves alone this step (Stage.caps_free)
        self._last_reward, self._last_terms = float(reward), getattr(self.stage, "terms", {})
        truncated = (not terminated) and (self.t >= self.stage.max_time - 1e-6 or self.stage.cut)
        if truncated and self.stage.cut:
            info["cut"] = True                      # an early cut (Stage.cut_draw), not the time limit
        if (terminated or truncated) and self.stage.ep_type is not None:
            info["ep_type"] = self.stage.ep_type      # the episode's type (Stage.episode_types)
        if (terminated or truncated) and self.body_region is not None:
            info["body_region"] = self.body_region    # A's body region (roster.body_region)
        if (terminated or truncated) and not self.play_on:
            for s in self.strikes:
                s.close_all()
        if self.record:
            if (terminated or truncated) and not self.play_on:
                self._last_thuds(h)
            if (terminated or truncated) and self.result is None:
                self.result = {"t": round(self.rec_t, 3), "truncated": bool(truncated),
                               **{k: (v.item() if hasattr(v, "item") else v) for k, v in info.items()
                                  if k not in ("imitate", "cost_signal")}}   # training-only arrays
            self._record()
        return self.observe(0), float(reward), bool(terminated), bool(truncated), info

    def end_recording(self):
        """Close a played-on episode (play_on) as step() closes one that ends: open
        strikes logged, the last physics step's ground contacts read for thuds, and a
        result if the stage never called an ending (truncated, at rec_t)."""
        for s in self.strikes:
            s.close_all()
        if self.record:
            self._last_thuds(self.cfg.timestep)
            if self.result is None:
                self.result = {"t": round(self.rec_t, 3), "truncated": True}

    def snapshot(self):
        """This moment, to restore() later and carry on exactly from (sumo/snapshot.py)."""
        from .snapshot import snapshot
        return snapshot(self)

    def restore(self, snap):
        """Back to a snapshot()'s moment (the same build of the model; sumo/snapshot.py)."""
        from .snapshot import restore
        restore(self, snap)

    @property
    def rec_t(self) -> float:
        """The replay's clock: self.t plus any recorded lead-in."""
        return self.t + self.lead_t

    def lead_in_step(self, action):
        """advance() for a stage's lead-in; when recording, first a replay frame of
        the state it steps from, flagged as under control (control_log)."""
        if self.record:
            self._controlled = np.asarray(action, dtype=float)
            self._record()
            self._controlled = None
            self._clock0 = (self.rec_t, float(self.data.time))
            self.lead_t += self.dt
        self.advance(action)

    def discard_lead_in(self):
        """Forget a recorded lead-in (the stage rewound to its planned start)."""
        self.frames.clear()
        for log in [self.step_log] + self.face_log + self.event_log:
            for k, v in log.items():
                if isinstance(v, list):
                    v.clear()
                else:
                    log[k] = None    # (per-episode values, e.g. face_log "strategy": written again by the next frame)
        self._wince_last = [[None, None] for _ in self.wrestlers]
        self.head_log = [[] for _ in self.wrestlers]
        self._head_open = [None for _ in self.wrestlers]
        if self.joint_loads is not None:
            self.joint_loads.log = [[] for _ in self.wrestlers]
            self.joint_loads._open.clear()
        for state in self._thuds:       # open thuds were in the cleared logs: forget them (keep the baselines)
            for st in state.values():
                st["open"] = None
        self.push_log.clear()
        self._push_open.clear()
        self.assist_log.clear()
        self.control_log.clear()
        self.steer_log.clear()
        self.height_log.clear()
        self.press_log.clear()
        self.hint_log.clear()
        self.goal_log.clear()
        self.stall_log.clear()
        self.help_log.clear()
        self.speed_log.clear()
        for rl in self.reach_log:
            rl.clear()
        for gl in getattr(self, "gate_log", []):
            gl.clear()
        self.lead_t = 0.0

    def advance(self, action):
        """Physics only: one control step for wrestler A with `action` (B holds
        still), with no reward, perturbation, logging or clock. For a stage's reset
        to play out a lead-in (e.g. a walking start) before the policy takes over.
        The floor events it collects are cleared when it's done."""
        m, d = self.model, self.data
        self.me.set_action(action, self.dt, d)
        if self.opp is not None:
            self.opp.set_action(np.zeros(N_ACTIONS), self.dt, d)
        for w in self.wrestlers:
            w.begin_step(d)
        self._feel[:] = 0.0
        h = self.cfg.timestep
        for _ in range(self.cfg.frame_skip):
            d.qfrc_applied[:] = 0.0
            self._scan_contacts(h)
            for w in self.wrestlers:
                w.actuate(d, h)
            mujoco.mj_step(m, d)
        self._scan_contacts()
        for w in self.wrestlers:
            w.end_step(self.dt)
        mujoco.mj_subtreeVel(m, d)

    # ------------------------------------------------------------------ contacts
    def _empty_events(self):
        n = len(self.wrestlers)
        return {"floor_geoms": [set() for _ in range(n)],    # own geoms that touched the floor
                "out_of_ring": [False] * n,                   # touched floor outside the dohyo
                "floor_t": [{} for _ in range(n)]}            # geom -> (sim time of first touch, outside)

    def _scan_contacts(self, dt: float | None = None):
        """Accumulate floor-touch events, refresh each wrestler's foot-contact flags,
        and return per-wrestler hand-touch sets. With `dt` (once per physics step),
        also feed external contact forces per body region to the impact model."""
        d = self.data
        n = d.ncon
        touching = [[set(), set()] for _ in self.wrestlers]
        rec = dt is not None and self.record
        if rec:     # where each wrestler is being pushed, and how much of it by the opponent
            nw = len(self.wrestlers)
            self._cf, self._cp, self._cf_opp = np.zeros(nw), np.zeros((nw, 3)), np.zeros(nw)
            self._cmax = [(0.0, -1, None, -1)] * nw   # strongest contact on each: (N, own geom, point, other geom)
            side_f = np.zeros((nw, 2))                 # N on each one's left / right side (winces)
            chest = [(d.xpos[w.b["chest"]], d.xmat[w.b["chest"]].reshape(3, 3)[:, 1]) for w in self.wrestlers]
        for w in self.wrestlers:
            w.foot_contact[:] = 0.0
        region_force = [np.zeros(3) for _ in self.wrestlers]
        # per wrestler and region, the closing speed (m/s) its contacts meet at, weighted by their
        # force: summed here as force x speed, divided by the region's force before it is fed on.
        # (The fastest contact's speed paired a light quick brush, a forearm at 2 m/s and 270 N,
        # with the 4 kN of a belly lean beside it on the same region, and charged the lean as a
        # full-speed blow: -41% of a lifter's body stamina, 2026-12-09, scripts/lift_rig.py.)
        region_speed = [np.zeros(3) for _ in self.wrestlers]
        body_vel = {}       # body -> its 6D velocity this step (computed once, for contacts that matter)
        # per wrestler, each hand's force on the opponent and its strongest contact
        hand_force = [np.zeros(2) for _ in self.wrestlers]
        hand_best = [[None, None] for _ in self.wrestlers]
        # recording: per wrestler, own geom -> [ground force N, closing m/s, force-weighted point]
        ground_acc = [{} for _ in self.wrestlers] if rec else None
        if n == 0:
            if rec:
                self._note_thuds(ground_acc, dt)
            if dt is not None:
                for w, rf, rs in zip(self.wrestlers, region_force, region_speed):
                    w.take_contact_forces(rf, dt, rs)
                for s in self.strikes:
                    s.step(hand_force[s.i], hand_best[s.i], dt)
                if self.finish is not None:
                    self.finish.add_time(dt)
            return touching
        # This loop runs every physics step over every contact, so it works on plain
        # Python ints / bools (tolist) instead of numpy scalars, which cost ~10x more
        # per index and comparison. The ring test is done for all contacts at once.
        g1 = d.contact.geom1[:n].tolist()
        g2 = d.contact.geom2[:n].tolist()
        pos = d.contact.pos[:n]
        if self._on_dohyo:
            past_ring = out_past(pos[:, 0], pos[:, 1], self.cfg.ring_radius).tolist()
        else:
            past_ring = (pos[:, 0] * pos[:, 0] + pos[:, 1] * pos[:, 1] > self.cfg.ring_radius ** 2).tolist()
        ev = self.events
        is_ground, owner_of, hand_of = self.is_ground, self._geom_owner_list, self.hand_of
        for ci in range(n):
            a, b = g1[ci], g2[ci]
            if is_ground[a] or is_ground[b]:
                ground, other = (a, b) if is_ground[a] else (b, a)
                owner = owner_of[other]
                outside = past_ring[ci] and not self.is_ring_bale[ground]
                if self.record:
                    self._floor_at[int(other)] = pos[ci].copy()
                    self._floor_out[int(other)] = outside
                if owner >= 0:
                    ev["floor_geoms"][owner].add(int(other))
                    ev["floor_t"][owner].setdefault(int(other), (float(d.time), bool(outside)))
                    fg = self._foot_geoms_list[owner]
                    if other == fg[0]:
                        self.wrestlers[owner].foot_contact[0] = 1.0
                    elif other == fg[1]:
                        self.wrestlers[owner].foot_contact[1] = 1.0
                    if outside:
                        ev["out_of_ring"][owner] = True
                    if rec:       # how hard it meets the ground, for the replay's dust
                        mujoco.mj_contactForce(self.model, d, ci, self._f6)
                        fn = abs(self._f6[0])
                        if fn > 0.0:
                            v = self._closing_speed(ci, int(a), int(b), body_vel) if fn > SPEED_MIN_FORCE else 0.0
                            acc = ground_acc[owner].get(int(other))
                            if acc is None:
                                ground_acc[owner][int(other)] = [fn, v, pos[ci] * fn]
                            else:
                                acc[0] += fn
                                acc[1] = max(acc[1], v)
                                acc[2] = acc[2] + pos[ci] * fn
                            if self.is_ring_bale[ground]:     # a part on the ring's bales (the replay's step.bale)
                                bn = self._bale_now[owner].get(int(other))
                                if bn is None:
                                    self._bale_now[owner][int(other)] = [fn, v, pos[ci].copy()]
                                else:
                                    bn[0] = max(bn[0], fn)
                                    bn[1] = max(bn[1], v)
                continue
            oa, ob = owner_of[a], owner_of[b]
            if oa < 0 and ob < 0:
                continue
            if dt is not None and oa != ob:      # opponent contact: possible impact
                p = pos[ci]
                mujoco.mj_contactForce(self.model, d, ci, self._f6)
                fn = abs(self._f6[0])
                if oa >= 0 and ob >= 0:     # felt: +f on geom2, -f on geom1
                    f = d.contact.frame[ci].reshape(3, 3).T @ self._f6[:3]
                    self._feel[ob][self._limb_of[int(b)]] += f
                    self._feel[oa][self._limb_of[int(a)]] -= f
                v = self._closing_speed(ci, int(a), int(b), body_vel) if fn > SPEED_MIN_FORCE else 0.0
                if oa >= 0:
                    r = self.wrestlers[oa].geom_region[int(a)]
                    region_force[oa][r] += fn
                    region_speed[oa][r] += fn * v
                if ob >= 0:
                    r = self.wrestlers[ob].geom_region[int(b)]
                    region_force[ob][r] += fn
                    region_speed[ob][r] += fn * v
                if oa >= 0 and ob >= 0:
                    if self.finish is not None:
                        self.finish.add_contact(oa, int(a), int(b), fn, dt)
                    for hand, target in ((int(a), int(b)), (int(b), int(a))):
                        if hand in self.hand_of:
                            i, h = self.hand_of[hand]
                            hand_force[i][h] += fn
                            hb = hand_best[i][h]
                            if hb is None or fn > hb[0]:
                                hand_best[i][h] = (fn, target, p.copy())
                if rec:
                    for me, other, own in ((oa, ob, a), (ob, oa, b)):
                        if me >= 0:
                            self._cf[me] += fn
                            self._cp[me] += fn * p
                            if other >= 0:
                                self._cf_opp[me] += fn
                            if fn > self._cmax[me][0]:
                                self._cmax[me] = (fn, int(own), p.copy(), int(b if own == a else a))
                            lat = chest[me][1] @ (p - chest[me][0])     # + = toward its left
                            if lat > -WINCE_MID:
                                side_f[me, 0] += fn
                            if lat < WINCE_MID:
                                side_f[me, 1] += fn
            if a in hand_of:                     # a hand touching something
                i, h = hand_of[a]
                touching[i][h].add(b)
            if b in hand_of:
                i, h = hand_of[b]
                touching[i][h].add(a)
        if dt is not None:
            for w, rf, rs in zip(self.wrestlers, region_force, region_speed):
                w.take_contact_forces(rf, dt, rs / np.maximum(rf, 1e-9))
            for s in self.strikes:
                s.step(hand_force[s.i], hand_best[s.i], dt)
            if self.finish is not None:
                self.finish.add_time(dt)
        if rec:
            np.maximum(self._side_max, side_f, out=self._side_max)
            self._note_impacts()
            self._note_thuds(ground_acc, dt)
        return touching

    def _last_thuds(self, h: float):
        """The episode's end, recording: one more _note_thuds on the contacts the last
        physics step found. The scans inside the step run before each mj_step, so those
        are otherwise first read by the next step's, which never comes: a fall whose
        first touch lands in that last substep (often the one that ends it) had no thud."""
        m, d = self.model, self.data
        acc = [{} for _ in self.wrestlers]
        body_vel = {}
        for ci in range(d.ncon):
            a, b = int(d.contact.geom1[ci]), int(d.contact.geom2[ci])
            if not (self.is_ground[a] or self.is_ground[b]):
                continue
            other = b if self.is_ground[a] else a
            owner = self._geom_owner_list[other]
            if owner < 0:
                continue
            mujoco.mj_contactForce(m, d, ci, self._f6)
            fn = abs(self._f6[0])
            if fn <= 0.0:
                continue
            v = self._closing_speed(ci, a, b, body_vel) if fn > SPEED_MIN_FORCE else 0.0
            p = d.contact.pos[ci]
            e = acc[owner].get(other)
            if e is None:
                acc[owner][other] = [fn, v, p * fn]
            else:
                e[0] += fn
                e[1] = max(e[1], v)
                e[2] = e[2] + p * fn
        self._note_thuds(acc, h)

    def _closing_speed(self, ci: int, a: int, b: int, cache: dict) -> float:
        """How fast (m/s) contact ci's two geoms are coming together along its
        normal, at the contact point (0 if separating). Body velocities are
        cached for the physics step in `cache`."""
        m, d = self.model, self.data
        p = d.contact.pos[ci]
        vel = []
        for g in (a, b):
            body = int(m.geom_bodyid[g])
            if body not in cache:
                v6 = np.zeros(6)
                mujoco.mj_objectVelocity(m, d, mujoco.mjtObj.mjOBJ_BODY, body, v6, 0)
                cache[body] = v6
            v6 = cache[body]
            vel.append(v6[3:] + cross(v6[:3], p - d.xpos[body]))
        n = d.contact.frame[ci][:3]          # from geom1 (a) toward geom2 (b)
        return max(0.0, float((vel[0] - vel[1]) @ n))

    def _note_thuds(self, acc: list, dt: float):
        """Ground impacts, for the replay's clay dust: per own geom on the ground,
        its contact force's spike above a running average (HitConfig.baseline_tau),
        measured as the impacts are. A spike past ripple_force opens a thud, logged
        at once into event_log "thuds" and grown in place while it lasts (so one
        still going when the episode stops, often the fall that ended it, keeps
        where it got to): {t, part (own geom, unprefixed), at (world, the contact
        point at the peak), raw_peak (N), speed (closing m/s, held over smack_hold
        as for impacts), smack (raw_peak x min(1, speed / smack_speed))}. Standing
        weight never spikes; a stomp, a fall, a knee or hand slapping down does.
        Ones that end under ripple_min are dropped, and none open in the first
        THUD_SETTLE s (the bodies settling from where they were placed)."""
        t0, time0 = self._clock0     # on the replay clock, as the other events (a discarded lead-in
        t = round(t0 + float(self.data.time) - time0, 4)     # leaves physics time ahead of it)
        for i, w in enumerate(self.wrestlers):
            hc = w.hit_cfg
            state = self._thuds[i]
            k = min(1.0, dt / hc.baseline_tau)
            hold = np.exp(-dt / hc.smack_hold)
            log = self.event_log[i]["thuds"]
            for g in set(state) | set(acc[i]):
                f, v, fp = acc[i].get(g, (0.0, 0.0, None))
                st = state.get(g)
                if st is None:
                    st = state[g] = {"base": 0.0, "v": 0.0, "open": None}
                spike = f - st["base"]
                st["base"] += (f - st["base"]) * k
                st["v"] = max(v, st["v"] * hold)
                th = st["open"]
                if spike > hc.ripple_force and (th is not None or t >= THUD_SETTLE):
                    if th is None:
                        th = st["open"] = {"t": t, "part": self.model.geom(g).name[len(w.p):], "at": fp / f,
                                           "raw_peak": 0.0, "speed": 0.0, "smack": 0.0}
                        log.append(th)
                    th["speed"] = max(th["speed"], st["v"])
                    if spike > th["raw_peak"]:
                        th["raw_peak"], th["at"] = spike, fp / f
                    th["smack"] = th["raw_peak"] * min(1.0, th["speed"] / hc.smack_speed)
                elif th is not None:
                    st["open"] = None
                    if th["smack"] < hc.ripple_min:
                        log.remove(th)
                if f == 0.0 and st["open"] is None and st["base"] < 1.0:
                    del state[g]

    def _note_impacts(self):
        """For the replay's faces: which side each new impact landed on, and
        whether the opponent delivered it."""
        d = self.data
        for i, w in enumerate(self.wrestlers):
            # (any step a region's ripple is under way unplaced, not only its first:
            # the strongest contact may have been elsewhere then)
            if w.rip_peak.any() and self._cf[i] > 0.0:
                _, geom, cp, _ = self._cmax[i]
                if geom >= 0:
                    region = w.geom_region.get(geom, 1)
                    if w.rip_peak[region] > 0.0 and region not in self._ripple_open[i]:
                        body = int(self.model.geom_bodyid[geom])
                        rip = {"body": body - 1, "local": d.xmat[body].reshape(3, 3).T @ (cp - d.xpos[body]),
                               "region": region}
                        self._ripple_open[i][region] = rip
                        self._ripple_new[i].append(rip)
            if not w.impact_onset or self._cf[i] <= 0.0:
                continue
            p = self._cp[i] / self._cf[i]
            c = w.b["chest"]
            left = d.xmat[c].reshape(3, 3)[:, 1]
            self._face_pending[i]["hit"] = "l" if left @ (p - d.xpos[c]) >= 0.0 else "r"
            by_opp = self._cf_opp[i] > 0.5 * self._cf[i]
            if by_opp:
                self._face_pending[1 - i]["strike"] = True
            _, geom, cp, other = self._cmax[i]
            if geom >= 0:
                region = w.geom_region.get(geom, 1)
                if region not in self._impact_open[i]:
                    body = int(self.model.geom_bodyid[geom])
                    local = d.xmat[body].reshape(3, 3).T @ (cp - d.xpos[body])
                    by = (1 - i) if by_opp and len(self.wrestlers) > 1 else None
                    imp = {"body": body - 1, "local": local, "region": ("head", "torso", "limb")[region], "by": by,
                           # the attacker's part that landed it: hand_l / head / chest / ...
                           "with": self.model.geom(other).name[len(self.wrestlers[by].p):]
                           if by is not None and self.geom_owner[other] == by else None}
                    self._impact_open[i][region] = imp
                    self._impact_new[i].append(imp)

    def fouled(self, i: int) -> bool:
        """Did wrestler i commit a punch kinjite (sumo/strikes.py) this bout?"""
        return bool(self.strikes) and self.strikes[i].foul is not None

    def fell(self, i: int, allowed: np.ndarray | None = None) -> bool:
        """Did wrestler i touch the floor with anything but its feet (or `allowed`)?"""
        w = self.wrestlers[i]
        ok = w.foot_geoms if allowed is None else np.concatenate([w.foot_geoms, allowed])
        return any(g not in ok for g in self.events["floor_geoms"][i])

    # ------------------------------------------------------------------ observations
    def observe(self, i: int) -> np.ndarray:
        d = self.data
        w = self.wrestlers[i]
        o, Rh, yaw = w.heading(d)

        def hp(p):   # world point -> heading frame
            return (p - o) @ Rh

        def hv(v):   # world vector -> heading frame
            return v @ Rh

        pel = w.b["pelvis"]
        R_pel = d.xmat[pel].reshape(3, 3)
        rd = w.root_d
        eff_pos = np.array([hp(d.site_xpos[w.site[e]]) for e in EFFECTORS])
        eff_vel = np.array([hv(self._site_vel(w.site[e])) for e in EFFECTORS])
        fc = w.foot_contact
        if fc.sum() > 0:
            feet = np.array([d.site_xpos[w.site["foot_l"]], d.site_xpos[w.site["foot_r"]]])
            support = hp((fc[:, None] * feet).sum(0) / fc.sum())
        else:
            support = np.zeros(3)
        chest_fwd = d.xmat[w.b["chest"]].reshape(3, 3)[:, 0]
        head_fwd = d.xmat[w.b["head"]].reshape(3, 3)[:, 0]
        mus = w.muscles
        R = self.cfg.ring_radius
        parts = [
            [o[2]], -R_pel[2, :], hv(d.qvel[rd:rd + 3]), d.qvel[rd + 3:rd + 6],
            d.qpos[w.qadr], 0.1 * d.qvel[w.dadr],
            eff_pos.ravel(), 0.3 * eff_vel.ravel(), (w.targets_local - eff_pos).ravel(),
            hp(d.subtree_com[pel]), hv(d.subtree_linvel[pel]),
            fc, support, hv(chest_fwd), hv(head_fwd),
            [mus.body_stamina], mus.joint_stamina.min(axis=0), [g.stamina for g in w.grips],
            [float(g.active) for g in w.grips], w.grip_cmd, w.action[:A_GAIT.start],
            hp(np.array([0.0, 0.0, o[2]]))[:2], [R - np.hypot(o[0], o[1])],
            # (added later, so last:) the walk command and the gait generator's state
            w.action[A_GAIT], [np.sin(2 * np.pi * w.gait.phase), np.cos(2 * np.pi * w.gait.phase),
                               w.gait.info.get("engaged", 0.0)],
        ]
        self_obs = np.concatenate([np.asarray(p, dtype=float).ravel() for p in parts])

        opp_obs = np.zeros(OPP_DIM)
        if len(self.wrestlers) > 1:
            u = self.wrestlers[1 - i]
            up = u.b["pelvis"]
            Ru = d.xmat[up].reshape(3, 3)
            ufwd = hv(Ru[:, 0])
            parts = [
                [1.0], hp(d.xpos[up]), hv(d.qvel[u.root_d:u.root_d + 3]),
                ufwd[:2] / max(norm(ufwd[:2]), 1e-6), -Ru[2, :],
                np.array([hp(d.site_xpos[u.site[e]]) for e in EFFECTORS]).ravel(),
                hp(d.subtree_com[up]), hv(d.subtree_linvel[up]),
                [R - np.hypot(*d.xpos[up][:2])],
                [float(g.active and g.body in w.body_ids) for g in u.grips],
                [u.muscles.body_stamina],
            ]
            opp_obs = np.concatenate([np.asarray(p, dtype=float).ravel() for p in parts])

        role = self._role(i)
        if role is None:
            cmd = self.stage.command_obs(self, i)
            t_left = [max(0.0, 1.0 - self.t / self.stage.max_time)]
            height, strategy = self.stage.height_obs(self, i), self.stage.strategy_obs(self, i)
            beat = self.stage.beat_obs(self, i)
            pose = self.stage.pose_obs(self, i) if _POSE else None
        else:
            cmd, t_left = role.command(self, i), [role.t_left(self, i)]
            height, strategy = role.height(self, i), role.strategy(self, i)
            beat = role.beat(self, i)
            pose = role.pose(self, i) if _POSE else None
        if np.any(np.abs(cmd[:2]) > VEL_LINEAR):              # (stages.C_VEL: the first two)
            cmd = cmd.copy()
            cmd[:2] = encode_vel(cmd[:2])
        touch = self._touch_obs(i, hp, hv)
        feet = self._balance_obs(w, hp, hv)
        if w.mods.foot_feel < 1.0:        # thick soles: noisy foot loads and centres of pressure
            self._numb(feet, slice(0, 2), w.mods.foot_feel, FEEL_NOISE["foot_load"])
            self._numb(feet, slice(2, 6), w.mods.foot_feel, FEEL_NOISE["foot_cop"])
        if self.opp is not None and w.mods.touch_feel < 1.0:   # numb: noisy force felt from them
            self._numb(touch, slice(TOUCH_OBS - 6, TOUCH_OBS), w.mods.touch_feel, FEEL_NOISE["touch"])
        obs = np.concatenate([self_obs, opp_obs, cmd, t_left, self._body_obs[i],
                              height, feet, touch, strategy, self._late_obs[i], beat, self._opp_obs[i][0],
                              self._reach_obs(i, hv), self._opp_seg_obs(i, hp, hv), self._self_seg_obs(i, hp, hv),
                              *([pose] if _POSE else []),
                              self.stage.privileged_obs(self, i), self._hidden_errors(i),
                              self._opp_obs[i][1]]).astype(np.float32)
        return obs

    def _touch_obs(self, i: int, hp, hv) -> np.ndarray:
        """TOUCH_OBS for wrestler i (see the layout note at the top)."""
        out = np.zeros(TOUCH_OBS)
        if len(self.wrestlers) < 2:
            return out
        d = self.data
        w, u = self.wrestlers[i], self.wrestlers[1 - i]
        up = u.b["pelvis"]
        ou = d.xpos[up]
        Ru = d.xmat[up].reshape(3, 3)
        hu = hp(ou)

        def hp_u(p):         # world point -> my heading axes, from their waist root
            return hp(p) - hu

        rates = [hv(Ru @ d.qvel[u.root_d + 3:u.root_d + 6])] + \
                [0.3 * hv(self._site_vel(u.site[e])) for e in EFFECTORS]
        grips = []
        for g in w.grips:                                   # my hands on them
            if g.active and g.body in u.body_ids:
                grips += [1.0, float(g.body == up), *(Ru.T @ (self._grip_point(g) - ou))]
            else:
                grips += [0.0] * GRIP_OBS
        pel = w.b["pelvis"]
        Rw = d.xmat[pel].reshape(3, 3)
        for g in u.grips:                                   # their hands on me
            if g.active and g.body in w.body_ids:
                grips += [float(g.body == pel), *(Rw.T @ (self._grip_point(g) - d.xpos[pel]))]
            else:
                grips += [0.0] * HELD_OBS
        feel = self._feel[i] / (self.cfg.frame_skip * w.body.mass * 9.81)
        return np.concatenate([self._balance_obs(u, hp_u, hv), *rates, grips, hv(feel[0]), hv(feel[1])])

    def _reach_table(self, i: int) -> dict:
        """The opponent's colliders as _reach_obs measures them, for wrestler i: capsules and
        spheres (a sphere a capsule of half-length 0) and boxes, each with its REACH_CLASSES
        index. Empty without an opponent."""
        m = self.model
        if len(self.wrestlers) < 2:
            return {}
        u = self.wrestlers[1 - i]
        caps, boxes, cones = [], [], []
        for g in u.geoms:
            cls = _REACH_OF_PART.get(_part(m.geom(int(g)).name[len(u.p):]), -1)
            assert cls >= 0, m.geom(int(g)).name
            t = m.geom_type[g]
            if t in (mujoco.mjtGeom.mjGEOM_CAPSULE, mujoco.mjtGeom.mjGEOM_SPHERE):
                caps.append((int(g), cls))
            elif limb_shape.cone(m, int(g)) is not None:      # a tapered limb (limb_shape.py)
                cones.append((int(m.geom_bodyid[g]), *limb_shape.cone(m, int(g))[:4], cls))
            else:
                assert t == mujoco.mjtGeom.mjGEOM_BOX, m.geom(int(g)).name
                boxes.append((int(g), cls))
        cg, cc = (np.array(x, dtype=int) for x in zip(*caps))
        bg, bc = (np.array(x, dtype=int) for x in zip(*boxes)) if boxes else (np.zeros(0, int), np.zeros(0, int))
        is_cap = m.geom_type[cg] == mujoco.mjtGeom.mjGEOM_CAPSULE
        return {"cap": cg, "cap_cls": cc, "cap_r": m.geom_size[cg, 0].copy(),
                "cap_half": np.where(is_cap, m.geom_size[cg, 1], 0.0),
                "box": bg, "box_cls": bc, "box_size": m.geom_size[bg].copy(), "cones": cones}

    def _reach_obs(self, i: int, hv) -> np.ndarray:
        """REACH_OBS for wrestler i (see the layout note at the top)."""
        out = np.zeros(REACH_OBS)
        tab = self._reach_geoms[i] if len(self.wrestlers) > 1 else None
        if not tab:
            return out
        d = self.data
        w, u = self.wrestlers[i], self.wrestlers[1 - i]
        cg = tab["cap"]
        c = d.geom_xpos[cg]
        ax = d.geom_xmat[cg][:, [2, 5, 8]]                    # each capsule's axis (its z)
        bg = tab["box"]
        bc, bR = d.geom_xpos[bg], d.geom_xmat[bg].reshape(-1, 3, 3)
        size = tab["box_size"]
        n_cls = len(REACH_CLASSES)
        for h in range(2):
            p = d.geom_xpos[w.hand_geoms[h]]
            # capsules / spheres: the nearest point on the segment, then out by the radius
            t = clip(((p - c) * ax).sum(1), -tab["cap_half"], tab["cap_half"])
            q = c + ax * t[:, None]
            v = p - q
            r = np.linalg.norm(v, axis=1)
            sd = r - tab["cap_r"]
            k = int(np.argmin(sd))
            best, near, cls = sd[k], q[k] + v[k] / max(r[k], 1e-9) * tab["cap_r"][k], tab["cap_cls"][k]
            # boxes: clamp into the box (inside: out through the nearest face)
            for j in range(len(bg)):
                loc = bR[j].T @ (p - bc[j])
                cl = clip(loc, -size[j], size[j])
                if np.array_equal(cl, loc):
                    a = int(np.argmin(size[j] - np.abs(loc)))
                    s = -float(size[j][a] - abs(loc[a]))
                    cl = loc.copy()
                    cl[a] = size[j][a] * (1.0 if loc[a] >= 0 else -1.0)
                else:
                    s = float(norm(loc - cl))
                if s < best:
                    best, near, cls = s, bc[j] + bR[j] @ cl, tab["box_cls"][j]
            # tapered limbs: round cones
            for b, z0, z1, r0, r1, c_cls in tab["cones"]:
                Rz, pb = d.xmat[b][[2, 5, 8]], d.xpos[b]
                s, n = limb_shape.signed_distance(pb + Rz * z0, pb + Rz * z1, r0, r1, p)
                if s < best:
                    best, near, cls = s, p - n * s, c_cls
            o = h * REACH_HAND
            out[o:o + 3] = hv(near - p)
            out[o + 3 + cls] = 1.0
            g = w.grips[h]
            if g.active and g.body in u.body_ids:
                held = self._reach_of_body[g.body]
                if held >= 1:                                 # the belt is the grip block's
                    out[o + 3 + n_cls + held - 1] = 1.0
        return out

    def _opp_seg_obs(self, i: int, hp, hv) -> np.ndarray:
        """OPP_SEG_OBS for wrestler i (see the layout note at the top)."""
        if len(self.wrestlers) < 2:
            return np.zeros(OPP_SEG_OBS)
        return self._segs(1 - i, hp, hv)

    def _self_seg_obs(self, i: int, hp, hv) -> np.ndarray:
        """SELF_SEG_OBS for wrestler i (see the layout note at the top)."""
        return self._segs(i, hp, hv)

    def _segs(self, j: int, hp, hv) -> np.ndarray:
        """Wrestler j's OPP_SEGMENTS joint points, then 0.3 x their velocities, in the observer's heading frame."""
        d = self.data
        ids, roots = self._seg_ids[j], self._seg_roots[j]
        p = d.xpos[ids]
        cv = d.cvel[ids]                       # [angular, linear] at the tree's subtree CoM (world)
        v = cv[:, 3:] + cross(cv[:, :3], p - d.subtree_com[roots])
        return np.concatenate([hp(p).ravel(), 0.3 * hv(v).ravel()])

    def _feel_grips(self, i: int):
        """Touch: wrestler i's holds on the opponent, felt by both (the grip spring
        pulls i's hand by its force, and the held body by minus it)."""
        o = self.wrestlers[1 - i]
        for g in self.wrestlers[i].grips:
            if g.active and g.body in o.body_ids:
                self._feel[i][1] += g.force
                self._feel[1 - i][self._limb_of_body[g.body]] -= g.force

    def _grip_point(self, g) -> np.ndarray:
        """Where a grip holds (world): its anchor on the held body."""
        d = self.data
        return d.xpos[g.body] + d.xmat[g.body].reshape(3, 3) @ g.local

    def foot_pressure(self, w) -> tuple[np.ndarray, np.ndarray]:
        """Each foot's ground force (N, vertical) and centre of pressure (world;
        the foot site where the foot carries nothing)."""
        d = self.data
        force, cop = np.zeros(2), np.zeros((2, 3))
        n = d.ncon
        g1, g2 = d.contact.geom1[:n].tolist(), d.contact.geom2[:n].tolist()   # plain ints: see _scan_contacts
        feet = w.foot_geoms.tolist()
        for ci in range(n):
            a, b = g1[ci], g2[ci]
            if not (self.is_ground[a] or self.is_ground[b]):
                continue
            other = b if self.is_ground[a] else a
            for k in range(2):
                if other == feet[k]:
                    mujoco.mj_contactForce(self.model, d, ci, self._f6)
                    fz = abs(float((d.contact.frame[ci].reshape(3, 3).T @ self._f6[:3])[2]))
                    force[k] += fz
                    cop[k] += fz * d.contact.pos[ci]
        for k, s in enumerate(("foot_l", "foot_r")):
            cop[k] = cop[k] / force[k] if force[k] > 1e-6 else d.site_xpos[w.site[s]]
        return force, cop

    def _sole_pressure(self, w) -> list[float]:
        """Per foot, l then r: its load (x body weight) and its centre of pressure
        on the sole box, in the box's frame over its half sizes (u: -1 heel ..
        +1 toes, v: -1 .. +1 toward the wrestler's left; 0, 0 when unloaded).
        For the viewer's footprints (the stat card's body figure)."""
        d, m = self.data, self.model
        force, cop = self.foot_pressure(w)
        weight = w.body.mass * 9.81
        row = []
        for k in range(2):
            g = int(w.foot_geoms[k])
            u = v = 0.0
            if force[k] > 1e-6:
                local = d.geom_xmat[g].reshape(3, 3).T @ (cop[k] - d.geom_xpos[g])
                u, v = (float(clip(local[i] / m.geom_size[g][i], -1.0, 1.0)) for i in range(2))
            row += [round(float(force[k] / weight), 3), round(u, 3), round(v, 3)]
        return row

    def _balance_points(self, w):
        """(foot forces, each foot's centre of pressure, CoM, capture point, the
        overall centre of pressure or None with no foot loaded), world. The
        capture point is CoM + CoM velocity / omega (omega = sqrt(g / CoM height
        over the lower foot)): where a step would stop the body."""
        d = self.data
        force, cop = self.foot_pressure(w)
        pel = w.b["pelvis"]
        com, vel = d.subtree_com[pel], d.subtree_linvel[pel]
        ground = min(d.site_xpos[w.site["foot_l"]][2], d.site_xpos[w.site["foot_r"]][2])
        omega = np.sqrt(9.81 / max(0.3, com[2] - ground))
        cp = com.copy()
        cp[:2] += vel[:2] / omega
        total = (force[:, None] * cop).sum(0) / force.sum() if force.sum() > 1e-6 else None
        return force, cop, com, cp, total

    def _balance_obs(self, w, hp, hv) -> np.ndarray:
        """FOOT_OBS: foot loads, centres of pressure, capture point."""
        d = self.data
        force, cop, com, cp, total = self._balance_points(w)
        weight = w.body.mass * 9.81
        feet = [d.site_xpos[w.site["foot_l"]], d.site_xpos[w.site["foot_r"]]]
        cop_off = [(hp(cop[k]) - hp(feet[k]))[:2] for k in range(2)]
        cp_h = hp(cp)[:2]
        cp_cop = cp_h - hp(total)[:2] if total is not None else np.zeros(2)
        return np.concatenate([force / weight, cop_off[0], cop_off[1], cp_h, cp_cop])

    def _radar_rows(self, i: int) -> tuple[list[float], list[float]]:
        """For the viewer's radar dials (the stat card's body figure), all in
        wrestler i's heading frame (x forward, y left; m from the waist root),
        as the policy senses them:
          balance  CoM x, y; capture point x, y; overall centre of pressure x, y;
                   1 if a foot carries weight (else 0, and the CoP is 0, 0)
          ring     the ring's centre x, y; the opponent's waist root x, y and
                   facing x, y (unit); 1 if there is an opponent (else zeros)"""
        d = self.data
        w = self.wrestlers[i]
        o, Rh, _ = w.heading(d)

        def hp(p):
            return ((p - o) @ Rh)[:2]

        _, _, com, cp, total = self._balance_points(w)
        r3 = lambda xs: [round(float(x), 3) for x in xs]   # noqa: E731
        cop = hp(total) if total is not None else np.zeros(2)
        balance = r3([*hp(com), *hp(cp), *cop, total is not None])
        ring = [*hp(np.array([0.0, 0.0, o[2]]))]
        if len(self.wrestlers) > 1:
            u = self.wrestlers[1 - i]
            up = u.b["pelvis"]
            fwd = (d.xmat[up].reshape(3, 3)[:, 0] @ Rh)[:2]
            ring += [*hp(d.xpos[up]), *(fwd / max(norm(fwd), 1e-6)), 1.0]
        else:
            ring += [0.0] * 5
        return balance, r3(ring)

    def _strategy_name(self, i: int) -> str | None:
        """The strategy slot wrestler i is asked to play (Stage.strategy_obs), by name:
        a named slot (strategies.SLOTS), "own-N" for the Nth free slot, "own" for
        "your call" (all zero) where the stage asks one (Stage.asks_strategy), else
        None. For the replay's stat card icon."""
        from .strategies import OWN, SLOTS
        z = np.asarray(self.stage.strategy_obs(self, i))
        if not z.any():
            return OWN if self.stage.asks_strategy(self, i) else None
        k = int(np.argmax(z))
        return SLOTS[k] if k < len(SLOTS) else f"own-{k - len(SLOTS) + 1}"

    def _hidden_errors(self, i: int) -> np.ndarray:
        """Privileged: log(real / shown) of each MOD_FIELDS modifier (0 when shown = real)."""
        if i >= len(self._built_for):
            return np.zeros(len(MOD_FIELDS))
        a = self._built_for[i]
        shown = self._shown.get(i)
        if shown is None:
            return np.zeros(len(MOD_FIELDS))
        return np.log([getattr(a.mods, f) / getattr(shown, f) for f in MOD_FIELDS])

    def _site_vel(self, site: int, angular: bool = False) -> np.ndarray:
        res = np.zeros(6)
        mujoco.mj_objectVelocity(self.model, self.data, mujoco.mjtObj.mjOBJ_SITE, site, res, 0)
        return res[:3] if angular else res[3:]

    def _note_head(self, i: int):
        """Recording: wrestler i's head jolts, for the measurements (sumo/measure.py
        "head"): each run of control steps whose head acceleration (m/s^2, linear,
        or rad/s^2, angular; each averaged over the step) passes HEAD_LIN_FLOOR or
        HEAD_ANG_FLOOR is one entry {t, lin, ang} at its peaks."""
        spin = self._site_vel(self.wrestlers[i].site["head"], angular=True)
        ang = float(norm(spin - self.head_spin[i])) / self.dt
        self.head_spin[i] = spin
        lin = self.head_acc[i]
        if lin >= HEAD_LIN_FLOOR or ang >= HEAD_ANG_FLOOR:
            e = self._head_open[i]
            if e is None:
                e = self._head_open[i] = {"t": round(self.rec_t + self.dt, 2), "lin": 0.0, "ang": 0.0}
                self.head_log[i].append(e)
            e["lin"], e["ang"] = round(max(e["lin"], lin), 1), round(max(e["ang"], ang), 1)
        else:
            self._head_open[i] = None

    # ------------------------------------------------------------------ helpers for stages
    def heading_xy(self, i: int, p_world: np.ndarray) -> np.ndarray:
        o, Rh, _ = self.wrestlers[i].heading(self.data)
        return ((np.asarray(p_world, float) - o) @ Rh)

    # ------------------------------------------------------------------ recording / render
    def _record_pushes(self):
        """Open / extend / close a push_log entry per body under an outside force."""
        t = round(self.rec_t, 3)
        f = self.data.xfrc_applied[:, :3]
        extra = self.stage.outside_forces(self)     # (a stage's own through qfrc_applied: Carry's jolts; no bruise)
        if extra:
            f = f.copy()
            for b, fb in extra.items():
                f[b] += fb
        now = {int(b) for b in np.flatnonzero(np.linalg.norm(f, axis=1) > 1e-6)}
        for b in list(self._push_open):
            e = self._push_open[b]
            if b not in now or not np.allclose(f[b], e["force"]):
                e["t1"] = t
                del self._push_open[b]
        for b in now:
            if b not in self._push_open:
                e = {"t0": t, "t1": None, "body": b - 1, "force": f[b].copy(),
                     "at": self.model.body_ipos[b].copy()}
                if b not in extra:
                    e.update(self._push_bruise(b, f[b]))
                self.push_log.append(e)
                self._push_open[b] = e

    def _push_bruise(self, b: int, force: np.ndarray) -> dict:
        """A push's bruise, as an impact of its force would leave one (the push
        comes on all at once, so its spike is its force): {hit, bruise}, or {}
        if it's under bruise_force or not on a wrestler. `hit`: where a pusher
        driving along the force through the body's COM first meets one of the
        body's geoms, in the body's frame."""
        w = next((w for w in self.wrestlers if b in w.body_ids), None)
        n = float(norm(force))
        if w is None or n <= w.hit_cfg.bruise_force:
            return {}
        m, d = self.model, self.data
        u = force / n
        com = d.xipos[b]
        start = com - u * 2.0            # well outside the body, coming in along the push
        best, region = np.inf, 1
        for g in np.flatnonzero(m.geom_bodyid == b):
            if m.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH:          # a tapered limb (limb_shape.py)
                dist = mujoco.mj_rayMesh(m, d, int(g), start, u)
            else:
                dist = mujoco.mju_rayGeom(d.geom_xpos[g], d.geom_xmat[g], m.geom_size[g], start, u, m.geom_type[g])
            if 0.0 <= dist < best:
                best, region = dist, w.geom_region.get(int(g), 1)
        p = start + u * best if np.isfinite(best) else com
        local = d.xmat[b].reshape(3, 3).T @ (p - d.xpos[b])
        return {"hit": local, "bruise": round(w.bruise_size(("head", "torso", "limb")[region], n), 4)}

    def _record(self):
        d = self.data
        self.frames.append(np.concatenate([[self.rec_t], d.xpos[1:].ravel(), d.xquat[1:].ravel()]))
        sl = self.step_log
        sl["reward"].append(self._last_reward)
        sl["terms"].append(dict(self._last_terms))
        if self._controlled is not None:
            sl["action"].append(self._controlled.copy())
        else:
            sl["action"].append(self.raw_action.copy() if self.frames[1:] else np.zeros(N_ACTIONS))
        sl["height_base"].append(float(self.me.height_base))   # what the hip-height action is relative to
        # the step's imitation target (Stage.imitation; helped, or a DAgger label), for the
        # body card's imitation rings: none on the reset frame (a last episode's) or a lead-in's
        imi = self.stage._imitate if (self._controlled is None and self.frames[1:]) else None
        target = imi["action"] if imi is not None else None
        drv = self.__dict__.pop("_drive_obs", None)       # (this step's, never left in a snapshot)
        if imi is not None and imi.get("self"):
            # a self-distillation row (Drills' pull cues) carries no target of its own: the
            # trainer's is its frozen teacher on the cued inputs. Shown here: the policy driving
            # A (drive()) on them, its answer to the cues (on a helped step, the cued inputs are
            # what it saw, so its own action), a stand-in for the teacher (the chunk's start)
            target = None
            pol, obs = drv or (None, None)
            if pol is not None and obs is not None and obs.shape == (layout_dim(OBS_LAYOUT),):
                info = imitate_info(imi)
                o = np.array(obs, dtype=np.float32, copy=True)
                o[info["t_idx"]] = info["t_vals"]
                target = np.asarray(pol(o), dtype=float)
                if target.shape[0] < N_ACTIONS:     # an older policy without the newest actions: 0 (as widened)
                    target = np.concatenate([target, np.zeros(N_ACTIONS - target.shape[0])])
                if info.get("fixed") is not None:
                    target[info["fixed"]] = np.asarray(imi["action"], dtype=float)[info["fixed"]]
        if target is None:
            sl["imitate"].append(None)
        else:
            dims = np.flatnonzero(imi["mask"])
            row = {"w": round(float(imi.get("weight", 1.0)), 3), "k": round(float(self.stage._help_k), 3),
                   "dims": [int(i) for i in dims],
                   "to": [round(float(target[i]), 2) for i in dims]}
            # where it came from (env.tag_src: each source and its dims, later ones over earlier
            # ones) and where it asks the hands, feet and head to be (Wrestler.label_ghosts)
            srcs = imi.get("src") or [("label" if self.stage._help_k <= 0.0 else "help", imi["mask"])]
            names = list(dict.fromkeys(n for n, _ in srcs))
            row["src"] = "+".join(names)
            from .body import EFFECTORS
            ghosts = []
            for e, at, q in self.me.label_ghosts(self.data, target, imi["mask"]):
                dims_e = {"foot_l": [6, 7, 8, 25, 26, 27], "foot_r": [9, 10, 11, 28, 29, 30],
                          "head": [12, 13, 14, 23, 24]}.get(EFFECTORS[e], [3 * e, 3 * e + 1, 3 * e + 2])
                src = row["src"]
                for n, m in srcs:          # the last source covering this effector's dims names it
                    if np.asarray(m, dtype=bool)[dims_e].any():
                        src = n
                ghosts.append([e, src, *(float(x) for x in at), *([] if q is None else (float(x) for x in q))])
            if ghosts:
                row["ghosts"] = ghosts
            sl["imitate"].append(row)
        gnow = self.__dict__.pop("_gate_now", None) or {}   # (this step's, never left in a snapshot)
        for i, gl in enumerate(self.gate_log):
            w = gnow.get(i) if self._controlled is None else None
            gl.append(None if w is None else [round(float(x), 3) for x in w])
        for w, rl in zip(self.wrestlers, self.reach_log):
            at, quats = w.reach_ghosts(d)
            rl.append(np.concatenate([at.ravel(), quats.ravel(), w.effort[:5]]))
        self._record_pushes()
        self.assist_log.append(round(float(self.stage.assist_level()), 3))
        self.control_log.append(0 if self._controlled is None else 1)
        self.steer_log.append(0.0 if self._controlled is not None else round(float(self.stage.steering), 3))
        # the asked-for pelvis height (m); none while a lead-in drives (it isn't asking yet)
        h = self.stage.height_goal(self) if self._controlled is None else None
        self.height_log.append(None if h is None else round(float(h), 4))
        if getattr(self.stage, "speed_readout", False):
            ask = self.stage.intent_velocity(self) if self._controlled is None else None
            v = self.data.subtree_linvel[self.me.b["pelvis"]][:2]
            self.speed_log.append(None if ask is None else
                                  [round(float(np.hypot(*ask)), 3), round(float(np.hypot(*v)), 3)])
        self.press_log.append(0.0 if self._controlled is not None else round(float(self.stage.down_press()), 1))
        v = self.stage.vel_hint(self) if self._controlled is None else None
        self.hint_log.append(None if v is None else [round(float(v[0]), 4), round(float(v[1]), 4)])
        g = self.stage.goal_spot(self) if self._controlled is None else None
        self.goal_log.append(None if g is None else [round(float(g[0]), 4), round(float(g[1]), 4)])
        s = self.stage.stall_level(self) if self._controlled is None else None
        self.stall_log.append(None if s is None else round(float(s), 3))
        self.help_log.append(self.stage.help_row(self) if self._controlled is None else None)
        t = round(self.rec_t, 3)
        for w, log, ev in zip(self.wrestlers, self.face_log, self._face_pending):
            if not log["stamina"]:      # the episode's first frame: its strategy slot (constant)
                log["strategy"] = self._strategy_name(self.wrestlers.index(w))
            log["stamina"].append(round(float(w.muscles.body_stamina), 3))
            log["effort"].append(round(float(w.muscles.avg_effort), 3))     # what drains it (sweat icons)
            # per joint, its more tired muscle group, in % (the stat card's body figure)
            log["joints"].append([int(round(100 * x)) for x in w.muscles.joint_stamina.min(axis=0)])
            # per joint, the last control step's strain (MuscleModel.strain), in %, capped at 150
            log["strain"].append([min(150, int(round(100 * x))) for x in w.muscles.strain])
            log["feet"].append(self._sole_pressure(w))
            bal, ring = self._radar_rows(self.wrestlers.index(w))
            log["balance"].append(bal)
            log["ring"].append(ring)
            if ev["hit"]:
                log["hits"].append([t, ev["hit"]])
            if ev["strike"]:
                log["strikes"].append(t)
            ev["hit"], ev["strike"] = None, False
        for i, log in enumerate(self.face_log):
            for k, side in enumerate("lr"):
                if self._side_max[i, k] <= WINCE_FORCE:
                    continue
                span = self._wince_last[i][k]
                if span is not None and t - span[1] <= WINCE_MERGE + 1e-6:
                    span[1] = t
                else:
                    span = [t, t, side]
                    log["winces"].append(span)
                    self._wince_last[i][k] = span
        self._side_max[:] = 0.0
        for i, (w, log) in enumerate(zip(self.wrestlers, self.event_log)):
            row = []
            for h, g in enumerate(w.grips):
                held = g.active and g.max_force > 0
                row.append((g.body - 1 if held else -1,
                            round(min(1.0, float(norm(g.force)) / g.max_force), 3) if held else 0.0,
                            round(g.stamina, 3), round(1000.0 * (g.slid - self._slid_seen[i][h]), 1),
                            # where it holds (the held body's frame) and hand minus anchor (world)
                            *(np.round(g.local, 4).tolist() if held else [0.0] * 3),
                            *(np.round(g.pull, 4).tolist() if held else [0.0] * 3)))
                self._slid_seen[i][h] = g.slid
                if self._grip_ends[i][h]:
                    log["grip_ends"].append({"t": t, "hand": "lr"[h], "why": self._grip_ends[i][h]})
                    self._grip_ends[i][h] = None
            log["grips"].append(row)
            # new floor contacts: anything but a foot (down), or a foot outside the ring (out)
            now = self.events["floor_geoms"][i]
            for geom in now - self._floor_seen[i]:
                p = self._floor_at.get(geom)
                foot = geom in w.foot_geoms
                outside = p is not None and self._floor_out[geom]
                if p is not None and (not foot or outside):
                    log["touches"].append({"t": t, "part": self.model.geom(geom).name[len(w.p):],
                                           "at": p.copy(), "kind": "out" if foot else "down", "outside": bool(outside)})
            self._floor_seen[i] = set(now)
            # a part newly on a ring bale: where, how hard (peak N this frame) and how fast it met it
            bn = self._bale_now[i]
            for geom in bn.keys() - self._bale_seen[i]:
                fn, v, p = bn[geom]
                log["bales"].append({"t": t, "part": self.model.geom(geom).name[len(w.p):], "at": p,
                                     "force": round(float(fn), 1), "speed": round(float(v), 3)})
            self._bale_seen[i] = set(bn)
            self._bale_now[i] = {}
            log["motion"].append(self._motion_row(i))
            for imp in self._impact_new[i]:
                imp["t"] = t
                log["impacts"].append(imp)
            self._impact_new[i] = []
            for k, (region, peak, drain) in enumerate(w.hits[self._hits_seen[i]:], self._hits_seen[i]):  # impacts that just ended
                imp = self._impact_open[i].pop(("head", "torso", "limb").index(region), None)
                if imp is not None:
                    raw, speed = w.hit_detail[k]
                    if peak < w.hit_cfg.bruise_force and imp in log["impacts"]:
                        log["impacts"].remove(imp)       # too slow to be a blow: a lean, a brush
                        continue
                    imp["peak"], imp["drain"] = round(peak, 1), round(drain, 4)
                    imp["raw_peak"], imp["speed"] = round(raw, 1), round(speed, 3)
                    imp["bruise"] = round(w.bruise_size(region, peak), 4)
            self._hits_seen[i] = len(w.hits)
            # ripples (for the replay's skin): logged at onset, sized once over
            for rip in self._ripple_new[i]:
                rip["t"] = t
                log["ripples"].append(rip)
            self._ripple_new[i] = []
            for region, smack, raw, speed in w.ripples[self._ripples_seen[i]:]:
                rip = self._ripple_open[i].pop(("head", "torso", "limb").index(region), None)
                if rip is None or rip not in log["ripples"]:
                    continue
                if smack < w.hit_cfg.ripple_min:
                    log["ripples"].remove(rip)
                    continue
                rip["smack"], rip["raw_peak"], rip["speed"] = round(smack, 1), round(raw, 1), round(speed, 3)
            self._ripples_seen[i] = len(w.ripples)

    def _motion_row(self, i: int) -> list:
        """MOTION_FIELDS (replay.py) for wrestler i, from the finish tracker's latest
        frame: speed toward the opponent, pushing force from head / torso / arms
        onto them, facing toward them (+1 .. -1 back turned), leg-on-leg force,
        and whether each hand's hold on them is inside their arms (1 / 0, -1 none)."""
        tr = self.finish
        if tr is None or not tr.frames:
            return [0.0, 0.0, 1.0, 0.0, -1, -1]
        f, j = tr.frames[-1], 1 - i
        d = f["com"][j, :2] - f["com"][i, :2]
        d = d / max(float(norm(d)), 1e-6)
        pair = f["pair"] if i == 0 else f["pair"].T          # rows: wrestler i's parts
        push = pair[[HEAD, TORSO, ARM, HAND]][:, [HEAD, TORSO, MAWASHI, ARM]].sum()
        leg = pair[[LEG, FOOT]][:, [LEG, FOOT]].sum()
        inside = [(1 if g[1] else 0) if g[0] >= 0 else -1 for g in f["grips"][i]]
        return [round(float(f["vel"][i, :2] @ d), 3), round(float(push), 1), round(float(f["fwd"][i] @ d), 3),
                round(float(leg), 1), *inside]

    def render(self):
        if self._renderer is None:
            self._renderer = mujoco.Renderer(self.model, 480, 640)
        cam = mujoco.MjvCamera()
        cam.lookat[:] = self.data.xpos[self.me.b["pelvis"]]
        cam.distance, cam.azimuth, cam.elevation = 4.0, 120.0, -15.0
        self._renderer.update_scene(self.data, cam)
        return self._renderer.render()

    def close(self):
        if self._renderer is not None:
            self._renderer.close()
            self._renderer = None
