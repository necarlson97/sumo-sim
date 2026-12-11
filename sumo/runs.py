"""Runs by name: which wrestler and stage a run is, its run_info.json, which run to follow.

A ladder run is named <wrestler>_<stage> (runs/_live/<run> while climbed, runs/<run> once passed:
run_dirs); any other run (a one-off) is known by the run_info.json train.py writes into it.
"""
from __future__ import annotations

import glob
import json
import os

from . import run_dirs
from .stages import CURRICULUM

RUNS = run_dirs.RUNS


def parse_run(run: str) -> tuple[str | None, str]:
    """'median_shikiri_rise' -> ('median', 'shikiri_rise'); 'stand' -> (None, 'stand')."""
    for st in sorted(CURRICULUM, key=len, reverse=True):
        if run == st:
            return None, st
        if run.endswith("_" + st):
            return run[: -len(st) - 1], st
    raise ValueError(f"can't tell which stage run '{run}' is")


def current_ladder_run() -> str | None:
    from .ladder_log import last_train
    line = last_train(path=os.path.join(RUNS, "ladder.log"))
    return line.run if line else None


def run_info(run: str) -> dict | None:
    """runs/<run>/run_info.json (train.py writes it every chunk: stage, wrestler, dials,
    stage_set), or None. How a run outside the ladder (its name not <wrestler>_<stage>,
    e.g. scripts/step_apart.py's "step_apart") is followed."""
    try:
        with open(os.path.join(run_dirs.path(run), "run_info.json")) as f:
            info = json.load(f)
        return info if info.get("stage") in CURRICULUM else None
    except (OSError, ValueError, AttributeError):
        return None


def run_spec(run: str) -> tuple[str | None, str, dict | None]:
    """(wrestler, stage, run_info): from a ladder run's name, else its run_info.json.
    A ladder run (named <wrestler>_<stage>) takes its dials from the ladder's rung; any
    other from its own run_info and difficulty.json."""
    try:
        wrestler, stage = parse_run(run)
        return wrestler, stage, None
    except ValueError:
        info = run_info(run)
        if info is None:
            raise
        return info.get("wrestler") or None, info["stage"], info


def newest_run(which: str) -> str | None:
    zips = glob.glob(os.path.join(RUNS, "*", f"{which}.zip")) + glob.glob(os.path.join(run_dirs.LIVE, "*", f"{which}.zip"))
    zips = [z for z in zips if parse_ok(os.path.basename(os.path.dirname(z)))]
    return os.path.basename(os.path.dirname(max(zips, key=os.path.getmtime))) if zips else None


def parse_ok(run: str) -> bool:
    try:
        run_spec(run)
        return True
    except ValueError:
        return False


def default_run(which: str) -> str | None:
    """The run to follow without --run: the one a live ladder process is climbing; else
    the run whose policy was saved last (ladder or not: a one-off like step_apart.py's
    while the ladder is paused); else the ladder's last rung by its log."""
    from . import ladder_pid
    return ladder_pid.running() or newest_run(which) or current_ladder_run()


def add_policy_args(ap, which: str = "latest") -> None:
    """A tool's --run / --which / --model (resolved by `policy_of`)."""
    ap.add_argument("--run", default=None, help="run folder (default: the ladder's current rung)")
    ap.add_argument("--which", default=which, choices=["best", "latest"])
    ap.add_argument("--model", default=None, help="a policy zip (its _vecnormalize.pkl beside it), e.g. a snapshot "
                    "of latest.zip, which moves while the ladder trains; --run still picks the stage")


def policy_of(args) -> tuple[str, str]:
    """(run, policy zip) from `add_policy_args`' flags: --run, else the ladder's current rung."""
    run = args.run or current_ladder_run()
    if not run:
        raise SystemExit("no --run and no ladder run found")
    zp = os.path.abspath(args.model) if args.model else os.path.join(run_dirs.path(run), f"{args.which}.zip")
    return run, zp
