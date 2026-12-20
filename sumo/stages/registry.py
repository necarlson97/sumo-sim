"""sumo.stages.registry: STAGES / CURRICULUM, make_stage, help_problems and the former switches (SWITCHES, apply_switches)."""
from __future__ import annotations


from .base import Stage
from .standing import ShikiriRise, Stand, StandPerturbed
from .locomotion import CrouchWalk, HarderPerturbed, Strafe, WalkBackward, WalkForward, WalkPerturbed
from .run import Run, _run_head
from .goto import GotoFacing
from .choreo import Choreo
from .bout import GotoOpponent, StaticOpponent
from .drills import Drills, DrillsAll, LiftOnly
from .recovery import Recover, Sumo
from .carry import Carry


STAGES = {cls.name: cls for cls in [
    Stand, ShikiriRise, StandPerturbed, WalkForward, WalkBackward, Strafe, WalkPerturbed, CrouchWalk, HarderPerturbed,
    Run,
    Recover, GotoFacing, GotoOpponent, Drills, DrillsAll, LiftOnly,
    StaticOpponent, Sumo, Choreo, Carry]}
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


# ======================================================================
# Former switches (2026-12-04 to 2026-12-11): stage settings that were A/B'd through $SUMO_* and
# won, now always on (their class attributes). train.py records them in run_info.json
# ("switches", `switches_now`), and live.py applies a run's to its own stages (`apply_switches`),
# so a run from before one was on (no "switches" there, or the var absent) plays with it off, as it
# trained. {var: (value now, [(stage class, attribute, parse)])}
SWITCHES = {
    "SUMO_EARLY_CUT": ("1", [(Stage, "early_cut", lambda v: v == "1")]),
    "SUMO_GOTO_CAPTURE": ("1", [(GotoFacing, "capture", lambda v: v == "1"),
                                (GotoOpponent, "capture", lambda v: v == "1")]),
    "SUMO_RISE_PACE": ("0.7", [(Stage, "rise_pace", lambda v: float(v or 0.0))]),
    "SUMO_RUN_TRACK_POW": ("3", [(Run, "track_power", lambda v: float(v or 1.0))]),
    "SUMO_RUN_HEAD": ("1.5,2.0", [(Run, "head_window", lambda v: _run_head(v)[0]),
                                  (Run, "head_allow", lambda v: _run_head(v)[1])]),
    "SUMO_REACH_OBS": ("1", [(Stage, "reach_obs", lambda v: v == "1")]),
    "SUMO_OPP_SEGS": ("1", [(Stage, "opp_segs", lambda v: v == "1")]),
    "SUMO_SELF_SEGS": ("1", [(Stage, "self_segs", lambda v: v == "1")]),
    # (never an env switch: a mirror fix, 2026-12-16; listed so runs from before it replay the full-rate beat)
    "SUMO_YANK_BEAT_HALF": ("1", [(Drills, "yank_beat_half", lambda v: v == "1")]),
}


def switches_now() -> dict:
    """The former switches as this code runs them ({var: value}), for run_info.json."""
    return {k: v for k, (v, _) in SWITCHES.items()}


def apply_switches(stage, switches: dict) -> None:
    """Set `stage`'s switch attributes as `switches` (a run's run_info "switches") has them,
    every switch absent there back to off; before the stage's reset."""
    for var, (_, targets) in SWITCHES.items():
        v = str(switches.get(var, "") or "")
        for cls, attr, parse in targets:
            if isinstance(stage, cls):
                setattr(stage, attr, parse(v))
