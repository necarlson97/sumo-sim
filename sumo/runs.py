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


def newest_run(which: str, among=None) -> str | None:
    """The run whose `which`.zip was saved last (only runs named in `among`, if given)."""
    zips = glob.glob(os.path.join(RUNS, "*", f"{which}.zip")) + glob.glob(os.path.join(run_dirs.LIVE, "*", f"{which}.zip"))
    zips = [z for z in zips if parse_ok(os.path.basename(os.path.dirname(z)))
            and (among is None or os.path.basename(os.path.dirname(z)) in among)]
    return os.path.basename(os.path.dirname(max(zips, key=os.path.getmtime))) if zips else None


def parse_ok(run: str) -> bool:
    try:
        run_spec(run)
        return True
    except ValueError:
        return False


def default_run(which: str) -> str | None:
    """The run to follow without --run: the one a live ladder process is climbing; else
    the run a train.py is training now whose policy was saved last (an A/B's arms while the
    ladder waits: one arm finishing first doesn't take the view off the other); else the run
    whose policy was saved last (ladder or not: a one-off like step_apart.py's while the
    ladder is paused); else the ladder's last rung by its log."""
    from . import ladder_pid
    return (ladder_pid.running() or newest_run(which, among=set(ladder_pid.training_runs()))
            or newest_run(which) or current_ladder_run())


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


# ------------------------------------------------------------------ a run's process switches
# The $SUMO_* switches the A/B queue sets on training processes (scripts/ab_queue.py SWITCHES: the ones an
# open experiment tries) are read once, at import, so a process that plays a run's policy (live.py) must be
# started with that run's own: run_env() says which. train.py records them in run_info.json "env"; for runs
# from before that, an A/B arm's come from its queue folder and a ladder run's from runs/ab_queue/switches.json.
# A switch that is decided is baked in and removed, so older runs then play under today's code (the body
# included); replaying one exactly is a checkout of its run_info "commit".
NOT_PLAYED = ()     # switches that only shape training's worker processes (none since 2026-12-28)


def env_names() -> list[str]:
    """The import-time $SUMO_* switches a run's processes carry (ab_queue.SWITCHES less NOT_PLAYED)."""
    import importlib.util
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "ab_queue.py")
    spec = importlib.util.spec_from_file_location("_ab_queue_switches", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return [k for k in mod.SWITCHES if k not in NOT_PLAYED]


def env_now(names=None) -> dict:
    """This process's switches among `names` (env_names()), off ones ("" / "0") left out."""
    names = env_names() if names is None else names
    return {k: os.environ[k] for k in names if os.environ.get(k, "") not in ("", "0")}


def git_commit() -> str:
    """HEAD's commit, "+" after it when the working tree has changes to tracked files; "" outside git."""
    import subprocess
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True,
                              timeout=20, creationflags=flags).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=root,
                               capture_output=True, text=True, timeout=20, creationflags=flags).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""
    return head + ("+" if head and dirty else "")


def _complete(d: dict, names) -> dict:
    """A run's recorded switches in env_now's form: today's (`names`) that are on."""
    return {k: str(v) for k, v in (d or {}).items() if k in names and str(v) not in ("", "0")}


def _read_json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def run_env(run: str, names=None) -> dict:
    """The switches `run`'s policy trained under (env_now's form)."""
    names = env_names() if names is None else names
    d = run_dirs.path(run)
    info = _read_json(os.path.join(d, "run_info.json")) or {}
    keep = lambda rec: _complete(rec, names)
    if "env" in info:
        return keep(info["env"])
    q = os.path.join(RUNS, "ab_queue")
    if os.path.exists(os.path.join(d, "ab_args.txt")):          # an A/B arm: <run>_<name>_<arm>
        for status in glob.glob(os.path.join(q, "*", "status.json")):
            st = _read_json(status) or {}
            spec = _read_json(os.path.join(os.path.dirname(status), "spec.json")) or {}
            name = st.get("name") or os.path.basename(os.path.dirname(status))
            for arm, a in (spec.get("arms") or {}).items():
                if run == f"{st.get('run')}_{name}_{arm}":
                    out = dict(st.get("switches") or {})
                    for k, v in ((a or {}).get("switches") or {}).items():
                        if str(v) == "":
                            out.pop(k, None)
                        else:
                            out[k] = str(v)
                    return keep(out)
    if os.path.dirname(os.path.abspath(d)) == os.path.abspath(run_dirs.LIVE):   # a ladder run, today's
        return keep(_read_json(os.path.join(q, "switches.json")) or {})
    return keep({})
