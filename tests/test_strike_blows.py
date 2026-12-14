"""strike's blows-to-win dial (stages.Drills.strike_blows -> SlotTracker.win_blows)."""
import types

import numpy as np

from sumo import strategies
from sumo.stages.drills import Drills, DrillsAll


def _need(v, seed=0):
    return DrillsAll._win_blows(types.SimpleNamespace(strike_blows=v), np.random.default_rng(seed))


def test_whole_values_draw_nothing():
    rng = np.random.default_rng(0)
    before = rng.bit_generator.state
    assert DrillsAll._win_blows(types.SimpleNamespace(strike_blows=3.0), rng) == 3
    assert rng.bit_generator.state == before          # (the episode's random stream is left alone)


def test_floor_of_one():
    assert _need(-1.0) == 1 and _need(0.4) == 1 and _need(1.0) == 1


def test_fraction_is_the_odds_of_one_more():
    got = [_need(2.4, s) for s in range(4000)]
    assert set(got) == {2, 3}
    assert abs(np.mean(got) - 2.4) < 0.03


def test_ladder_runs_it_from_one_to_three():
    import sys
    sys.path.insert(0, "scripts")
    import ladder
    from sumo import difficulty
    dials = ladder.dials(ladder.BY_STAGE["drills_advanced"])
    at = lambda d: difficulty.dial_values(dials, d)
    assert at(0.0)["strike_blows"] <= 1.0 and abs(at(0.5)["strike_blows"] - 1.0) < 1e-9
    assert at(0.5)["hand_hold"] <= 0.0                 # 1 blow until the hand-hold is gone
    assert at(1.0)["strike_blows"] == strategies.STRIKE_WIN_BLOWS


def test_tracker_default_is_the_gate():
    assert Drills.strike_blows == strategies.STRIKE_WIN_BLOWS == 3
