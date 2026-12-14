"""ab_queue's arms take the rung's dials from ladder.py now, not from the ladder's last train line."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "scripts"), ROOT]

import ab_queue  # noqa: E402
import ladder  # noqa: E402
from sumo import difficulty  # noqa: E402


def test_stale_dials_are_replaced():
    now = difficulty.format_dials(ladder.dials(ladder.BY_STAGE["drills_advanced"]))
    stale = "--stage drills_advanced --run-name r --steps 5000000 --dials hand_hold=1.0:-1.0 --difficulty 0.5"
    line = {"stage": "drills_advanced", "run": "r", "args": stale, "wrestler": "median"}
    args = ab_queue.arm_args(line, os.path.join(ab_queue.LIVE, "r_x_e"), "r_x_e", {"phase": "cost"}, {})
    assert f"--dials {now} " in args
    assert "--run-name r_x_e" in args


def test_no_dials_flag_left_alone():
    line = {"stage": "stand", "run": "r", "args": "--stage stand --run-name r --steps 100", "wrestler": "median"}
    args = ab_queue.arm_args(line, os.path.join(ab_queue.LIVE, "r_x_e"), "r_x_e", {"phase": "cost"}, {})
    assert "--dials" not in args


def test_unknown_stage():
    assert ab_queue.ladder_dials("no_such_stage") is None
