"""Where a training run's directory lives.

A run the ladder is still working on lives in runs/_live/<run>/ (git-ignored,
so its constantly rewritten weights stay out of commits); once its rung passes
it moves to runs/<run>/, where best/latest weights get committed. A run that
crashed or was stopped stays in _live and the ladder resumes it from there.
Archiving a stopped run = renaming runs/_live/<run> to runs/<run>_vN.

Everything that reads or writes a run directory goes through path(), which
prefers the live copy, so callers don't care which side a run is on.
"""
from __future__ import annotations

import os
import shutil
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
RUNS = os.path.join(ROOT, "runs")
LIVE = os.path.join(RUNS, "_live")


def path(run: str) -> str:
    """runs/_live/<run> if the run is live, else runs/<run> (which may not exist yet)."""
    live = os.path.join(LIVE, run)
    return live if os.path.isdir(live) else os.path.join(RUNS, run)


def is_live(run: str) -> bool:
    return os.path.isdir(os.path.join(LIVE, run))


def _move(src: str, dst: str, tries: int = 10):
    if os.path.exists(dst):
        raise RuntimeError(f"can't move {src} -> {dst}: destination exists (sort it out by hand)")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    for k in range(tries):
        try:
            os.rename(src, dst)
            return
        except PermissionError:   # Windows: a file inside still open (a viewer, tensorboard)
            if k == tries - 1:
                raise
            time.sleep(3)


def replace(src: str, dst: str, tries: int = 20, wait: float = 0.5):
    """os.replace, retried: on Windows a reader holding `dst` open (the viewer's live
    mode, tensorboard) makes it fail for a moment (2026-11-20: a climb died on
    body_teacher.json)."""
    for k in range(tries):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if k == tries - 1:
                raise
            time.sleep(wait)


def begin(run: str) -> str:
    """Mark a run as being trained: move runs/<run> into _live (or create it there)."""
    live = os.path.join(LIVE, run)
    done = os.path.join(RUNS, run)
    if not os.path.isdir(live):
        if os.path.isdir(done):
            _move(done, live)
        else:
            os.makedirs(live)
    elif os.path.isdir(done):
        raise RuntimeError(f"run '{run}' exists both live and finished: {live} and {done}")
    return live


def finish(run: str) -> str:
    """The run is done (its rung passed): move it out of _live so it gets committed."""
    live = os.path.join(LIVE, run)
    done = os.path.join(RUNS, run)
    if os.path.isdir(live):
        _move(live, done)
    return done
