"""The project's own check scripts (scripts/*_check.py, check_*.py), run as they would be by hand.
Each exits 1 on a failure; the policies they need come from tests/.pinned/."""
import os
import subprocess
import sys

import pytest

import golden

ROOT = golden.ROOT
PY = sys.executable
DRIVER = os.path.join(golden.PIN_DIR, "driver.zip")
needs_pins = pytest.mark.skipif(not os.path.exists(DRIVER), reason="no pinned policies: tests\\golden.py --pin")


def run(script: str, *args: str, timeout: float = 600) -> None:
    p = subprocess.run([PY, os.path.join(ROOT, "scripts", script), *args], cwd=ROOT, capture_output=True,
                       text=True, timeout=timeout, env=dict(os.environ))
    tail = "\n".join((p.stdout + p.stderr).splitlines()[-25:])
    assert p.returncode == 0, f"{script} {' '.join(args)} exited {p.returncode}:\n{tail}"


def test_canon_python_and_godot_agree():
    run("canon_check.py")


def test_observation_layouts():
    run("check_layouts.py")


@pytest.mark.parametrize("stage", ["stand", "crouch_walk", "run", "drills_advanced", "sumo"])
def test_mirror_maps(stage):
    run("check_mirror.py", "--stage", stage)


@needs_pins
@pytest.mark.slow
def test_snapshot_restore_bit_exact():
    run("snapshot_check.py", "--cases", "sumo,recover,drills,belt,lift,dodge,ramp,running,lunge", "--until", "3",
        "--policy", DRIVER, "--recover-policy", DRIVER)


@needs_pins
@pytest.mark.slow
def test_action_help_declared_and_imitated():
    run("help_check.py", "--policy", DRIVER)
