"""sumo.stages.registry: STAGES / CURRICULUM, make_stage, help_problems."""
from __future__ import annotations


from .base import Stage
from .standing import ShikiriRise, Stand, StandPerturbed
from .locomotion import CrouchWalk, HarderPerturbed, Strafe, WalkBackward, WalkForward, WalkPerturbed
from .run import Run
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
