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
  sumo             full self-play bout (behaviour costs as constraints: sumo/costs.py)

  choreo           (a branch off the ladder, docs/ceremonies.md) follow a choreographer's poses:
                   random sequences, shiko, rituals (sumo/choreo.py)

  (no longer on the ladder, kept for older runs: static_opponent (beat a frozen
  standing B, now the drills' "own" episodes). goto_gaze (walk to a point looking at
  a 3-D spot, the only filler of the cmd.gaze inputs) was removed 2026-11-24. Retired 2026-11-19, with their inputs: box_* and
  mannequin_* (the drills' tasks on a box, then on a held-up statue of B))

Rewards are roughly within [-1, 1] per step plus terminal bonuses.

The package (one file until 2026-12-11): base (Stage, the command layout, shared helpers), standing,
locomotion, run, goto, bout (B's policy, OpponentStage, GotoOpponent), drills, recovery (Sumo, Recover),
registry (STAGES, make_stage, help_problems, SWITCHES), choreo (Choreo). Every name is offered here as before.
"""
from __future__ import annotations

# (the names the stages' code imported, as `sumo.stages.X` has always offered them)
from ..body import SceneSpec  # noqa: F401
from ..body import pelvis_height  # noqa: F401
from ..env import BEAT_OBS, CMD_DIM, HEIGHT_OBS, PUSH_PRIV, STRAT_K, tag_src  # noqa: F401
from ..mathutil import clamp  # noqa: F401
from ..shaping import Potential, close_all  # noqa: F401
from ..wrestler import A_GAIT, A_HEIGHT, HEIGHT_MAX, HEIGHT_MIN, height_action  # noqa: F401

from .base import (  # noqa: F401
    ACTION_BOUND_WEIGHT,
    COCON_FREE,
    COCON_W,
    C_CLOCK,
    C_FACE,
    C_GAZE,
    C_GOAL,
    C_VEL,
    GOALS,
    HeadCentre,
    LOCK_CAP,
    LOCK_ELBOW_FREE,
    LOCK_ELBOW_W,
    LOCK_KNEE_W,
    LOCK_TAU,
    LOW_POSE,
    PULL_TIP_PHI,
    SHIKIRI_PITCH,
    SHIKIRI_POSE,
    Stage,
    TYPE_LABELS,
    _wrap,
    _yaw_of,
    balance_reward,
    blend_pose,
    lock_units,
    shikiri_for,
    type_label,
)
from .standing import (  # noqa: F401
    Pushes,
    ShikiriRise,
    Stand,
    StandPerturbed,
)
from .locomotion import (  # noqa: F401
    CrouchWalk,
    HarderPerturbed,
    Locomotion,
    Strafe,
    WalkBackward,
    WalkForward,
    WalkPerturbed,
)
from .run import (  # noqa: F401
    Run,
    _run_head,
)
from .goto import (  # noqa: F401
    GotoFacing,
)
from .bout import (  # noqa: F401
    GotoOpponent,
    OpponentStage,
    ShikiriStart,
    StaticOpponent,
    _FOUND,
    _face_and_gaze,
    _gaze_prior,
    _toward,
    find_policy,
)
from .drills import (  # noqa: F401
    Drills,
    DrillsAll,
    LiftOnly,
)
from .recovery import (  # noqa: F401
    Recover,
    Sumo,
)
from .carry import (  # noqa: F401
    Carry,
)
from .registry import (  # noqa: F401
    CURRICULUM,
    HELP_KINDS,
    STAGES,
    SWITCHES,
    apply_switches,
    help_problems,
    make_stage,
    switches_now,
)
