"""train.py runs the live rung's command line (the ladder's last `train` line in runs/ladder.log) for a few
thousand steps, from the pinned driver, into a scratch run: every flag the ladder passes still parses and the
whole pipeline (workers, rehearsal, teacher, imitation, mirror, CAPS, dials) gets through rollouts and updates."""
import os
import re
import shlex
import shutil
import subprocess
import sys

import pytest

import golden

ROOT = golden.ROOT
RUN = "_smoke_test"
DRIVER = os.path.join(golden.PIN_DIR, "driver.zip")


def _ladder_train_args() -> list[str]:
    last = None
    with open(os.path.join(ROOT, "runs", "ladder.log"), encoding="utf-8") as f:
        for line in f:
            m = re.search(r"  train \S+: (--stage .*)$", line)
            if m:
                last = m.group(1)
    if last is None:
        pytest.skip("no train line in runs/ladder.log")
    return shlex.split(last, posix=False)


def _set(args: list[str], flag: str, value: str) -> list[str]:
    if flag in args:
        args[args.index(flag) + 1] = value
        return args
    return args + [flag, value]


def test_retired_flags_are_dropped():
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import train
    for flag, n in train.RETIRED_FLAGS.items():
        argv = ["--stage", "stand", flag, *(["1"] * n), "--steps", "5"]
        assert train._drop_retired(argv) == ["--stage", "stand", "--steps", "5"]
        assert train._drop_retired([f"{flag}=1"]) == []


@pytest.mark.slow
@pytest.mark.skipif(not os.path.exists(DRIVER), reason="no pinned policies: tests\\golden.py --pin")
def test_live_rung_command_trains():
    from sumo import run_dirs
    args = _ladder_train_args()
    for flag, value in (("--run-name", RUN), ("--init", DRIVER), ("--steps", "4096"), ("--n-steps", "256"),
                        ("--n-envs", "4"), ("--torch-threads", "2")):
        args = _set(args, flag, value)
    out = run_dirs.path(RUN)
    shutil.rmtree(out, ignore_errors=True)
    try:
        p = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "train.py"), *args], cwd=ROOT,
                           capture_output=True, text=True, timeout=1200, env=dict(os.environ))
        tail = "\n".join((p.stdout + p.stderr).splitlines()[-30:])
        assert p.returncode == 0, tail
        assert os.path.exists(os.path.join(out, "latest.zip")), tail
    finally:
        shutil.rmtree(out, ignore_errors=True)


@pytest.mark.slow
@pytest.mark.golden
@pytest.mark.skipif(not os.path.exists(DRIVER), reason="no pinned policies: tests\\golden.py --pin")
def test_training_as_golden():
    """The trainer (PPO's update, workers, callbacks) trains bit for bit as recorded (tests/train_golden.py)."""
    import train_golden
    why = train_golden.check()
    assert why is None, f"{why}  (meant? tests\\train_golden.py --update)"
