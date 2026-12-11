"""runs/ladder.log's `train` lines: the command line the ladder ran each chunk with.

Each chunk the ladder logs `<YYYY-mm-dd HH:MM:SS>  train <stage>: <train.py arguments>` (scripts/ladder.py).
Tools that want the live rung's exact arguments (the A/B queue, the benchmarks, the tests' training golden),
the rung being climbed (live.py, train_info) or a run's chunk starts read them here.
"""
from __future__ import annotations

import os
import re
import shlex
from dataclasses import dataclass

from . import run_dirs

LOG = os.path.join(run_dirs.RUNS, "ladder.log")
_TRAIN = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)  train (\S+): (--stage .*)$")


@dataclass(frozen=True)
class TrainLine:
    t: str               # "YYYY-mm-dd HH:MM:SS", the ladder's clock
    stage: str
    args: str            # train.py's arguments, as logged

    @property
    def argv(self) -> list[str]:
        return shlex.split(self.args, posix=False)      # (Windows paths keep their backslashes)

    def flag(self, name: str) -> str | None:
        """The value after `name` (e.g. "--run-name"), or None if it isn't there."""
        a = self.argv
        return a[a.index(name) + 1] if name in a[:-1] else None

    def has(self, name: str) -> bool:
        return name in self.argv

    @property
    def run(self) -> str | None:
        return self.flag("--run-name")

    @property
    def wrestler(self) -> str | None:
        return self.flag("--wrestler")


def train_lines(path: str = LOG) -> list[TrainLine]:
    """Every `train` line in the log, oldest first ([] if there is no log)."""
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = _TRAIN.match(line.rstrip("\r\n"))
            if m:
                out.append(TrainLine(m.group(1), m.group(2), m.group(3).strip()))
    return out


def last_train(stage: str | None = None, run: str | None = None, path: str = LOG) -> TrainLine | None:
    """The newest `train` line (of `stage` / `run`, if given), or None."""
    for line in reversed(train_lines(path)):
        if (stage is None or line.stage == stage) and (run is None or line.run == run):
            return line
    return None
