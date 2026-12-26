# Importing sumo opts the process out of Windows power throttling (EcoQoS), which would park
# it on the E-cores at ~1/3 speed: every script and spawned worker that imports sumo runs on
# the P-cores however it was launched (sumo/full_speed.py, docs/cpu_cores.md).
from .full_speed import opt_out as _opt_out
import os as _os

# numpy's OpenBLAS sets aside buffers for every core as it loads: ~490 MB committed a process
# (16 threads), which nothing here uses (the env's matrices are tiny; torch has its own threads).
# Across an A/B's 26 training processes that was ~12.5 GB of commit charge, and running out of it
# crashed both leg_ik arms (MuJoCo "Could not allocate memory", 2026-12-14). Set before numpy
# loads; spawned workers inherit it. Set the variable yourself to override.
_os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

_opt_out()

# Game mode (runs/ab_queue/game_mode, scripts/game_mode.py): below normal priority, so a game comes first.
from .game_mode import lower_if_on as _lower_if_on
_lower_if_on()

# The ladder's $SUMO_* switches (runs/ab_queue/switches.json, the one place they are kept) for any process that
# didn't set its own (2026-12-19): probes, labs, the showcase, gate replays, ... see the body and opponent the
# ladder trains on (B on the new body, B's dummies) with nothing to keep in step by hand. A variable already in
# the environment wins ("0" or "" too); a process that sets its switches on purpose (golden.pin_environment,
# live.py's replays of a run under its own) sets $SUMO_SWITCHES_FIXED and gets none. A/B arms and the ladder's
# launcher set every switch, so this fills nothing in for them. Read before any body module, which read
# their switches at import.
FIXED = "SUMO_SWITCHES_FIXED"
LADDER_SWITCHES = {}


def _ladder_switches() -> None:
    if _os.environ.get(FIXED, "") not in ("", "0"):
        return
    import json
    path = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
                         "runs", "ab_queue", "switches.json")
    try:
        with open(path) as f:
            sw = json.load(f)
    except (OSError, ValueError):
        return
    for k, v in sw.items():
        if k not in _os.environ:
            _os.environ[k] = str(v)
            LADDER_SWITCHES[k] = str(v)


_ladder_switches()
