"""sumo/difficulty.py: dials, the difficulty staircase (Adapter, TypedAdapter), what counts as success."""
import pytest

from sumo import difficulty as D


# ---------------------------------------------------------------------------- dials

def test_dial_values_are_linear_and_may_run_downward():
    dials = {"body": (0.5, 1.0), "hand_hold": (1.0, -1.0)}
    assert D.dial_values(dials, 0.0) == {"body": 0.5, "hand_hold": 1.0}
    assert D.dial_values(dials, 0.5) == {"body": 0.75, "hand_hold": 0.0}
    assert D.dial_values(dials, 1.0) == {"body": 1.0, "hand_hold": -1.0}


def test_only_overshoot_dials_go_past_one():
    v = D.dial_values({"push": (0.6, 0.8), "body": (0.5, 1.0), "release": (-0.6, 0.0)}, 1.5)
    assert v == {"push": 0.9, "body": 1.0, "release": 0.3}


def test_parse_and_format_round_trip():
    text = "push=0.4:0.6,body=0.5:1.0,hand_hold=1.0:-1.0"
    d = D.parse_dials(text)
    assert d == {"push": (0.4, 0.6), "body": (0.5, 1.0), "hand_hold": (1.0, -1.0)}
    assert D.parse_dials(D.format_dials(d)) == d
    assert D.parse_dials("") == {} and D.parse_dials(" a=0:1,") == {"a": (0.0, 1.0)}


def test_state_save_and_load(tmp_path):
    D.save(str(tmp_path), {"difficulty": 0.3, "types": {"push": {"difficulty": 0.2}}})
    assert D.load(str(tmp_path))["types"]["push"]["difficulty"] == 0.2
    assert D.load(str(tmp_path / "nowhere")) is None


# ---------------------------------------------------------------------------- the staircase

def _feed(a, oks, kind=None):
    return [a.add(ok, kind) for ok in oks]


def test_a_window_above_up_steps_up_and_a_fresh_window_starts():
    a = D.Adapter(0.5, up=0.6, down=0.3, step=0.02, window=10)
    out = _feed(a, [1] * 9)
    assert out == [None] * 9 and a.difficulty == 0.5
    assert a.add(True) == 1.0 and a.difficulty == 0.52 and a.high_water == 0.52
    assert _feed(a, [1] * 9) == [None] * 9 and a.difficulty == 0.52     # a new window's first 9


def test_in_between_holds_and_below_down_steps_down():
    a = D.Adapter(0.5, up=0.6, down=0.3, step=0.02, window=10)
    _feed(a, [1] * 5 + [0] * 5)
    assert a.difficulty == 0.5
    _feed(a, [1] * 2 + [0] * 8)
    assert a.difficulty == 0.48 and a.high_water == 0.5


def test_backslide_floor_and_top():
    a = D.Adapter(0.5, high_water=0.6, down=0.3, step=0.05, window=2, backslide=0.15)
    assert a.floor == pytest.approx(0.45)
    for _ in range(10):
        _feed(a, [0, 0])
    assert a.difficulty == pytest.approx(0.45)                  # never below high_water - backslide
    b = D.Adapter(0.99, up=0.5, step=0.05, window=1, top=1.0)
    b.add(True)
    assert b.difficulty == 1.0
    assert b.add(True) is None and b.difficulty == 1.0          # at the top: holds
    c = D.Adapter(1.0, up=0.5, step=0.1, window=1, top=1.5)     # past 1 when top allows
    c.add(True)
    assert c.difficulty == pytest.approx(1.1)


def test_high_water_starts_at_least_at_the_difficulty():
    assert D.Adapter(0.7, high_water=0.2).high_water == 0.7
    assert D.Adapter(0.7).high_water == 0.7


def test_rate_weights_types_by_nominal_share():
    a = D.Adapter(0.5, types={"a": 0.75, "b": 0.25}, window=100)
    a.results = [(True, "a"), (False, "b"), (False, "b"), (False, "b")]
    assert a.rate() == pytest.approx(0.75)                     # 0.75 x 1 + 0.25 x 0
    a.results.append((True, "unknown"))                        # an untyped episode: plain share
    assert a.rate() == pytest.approx(2 / 5)


def test_typed_adapter_moves_each_type_alone():
    t = D.TypedAdapter({"push": 3.0, "pull": 1.0}, {"push": (0.5, None)}, up=0.6, down=0.3, step=0.1, window=2)
    assert t.types == {"push": 0.75, "pull": 0.25}
    assert t.of("pull") == 0.0                                 # no start given: 0
    assert t.add(True, "push") is None
    assert t.add(True, "push") == 1.0
    assert t.of("push") == pytest.approx(0.6) and t.of("pull") == 0.0
    assert t.difficulty == pytest.approx(0.75 * 0.6)
    assert t.add(True, "other") is None                        # unknown types are ignored


def test_typed_adapter_from_state():
    state = {"difficulty": 0.4, "high_water": 0.5, "types": {"push": {"difficulty": 0.8, "high_water": 0.9}}}
    t = D.TypedAdapter.from_state({"push": 1.0, "pull": 1.0}, state, default=0.0)
    assert t.of("push") == 0.8 and t.by["push"].high_water == 0.9
    assert t.of("pull") == 0.4 and t.by["pull"].high_water == 0.5     # no own state: the rung's
    assert t.high_water == pytest.approx(0.7)


# ---------------------------------------------------------------------------- success

def test_episode_success():
    s = D.episode_success
    assert s("drills_advanced", True, False, {"win": True}) and not s("sumo", True, False, {})
    assert s("stand", False, True, {}) and not s("stand", True, False, {})          # survived to the limit
    assert s("goto_facing", False, True, {"task_ok": True})
    assert not s("goto_facing", False, True, {"task_ok": False})
    assert s("goto_opponent", True, False, {"task_ok": True, "win": True})          # put B down early
    assert s("run", True, False, {"task_ok": True, "lunge_finished": True})
    assert not s("goto_facing", True, False, {"task_ok": True})                     # fell after getting there
    ok = {"height_err_mean": 0.01}
    assert s("crouch_walk", False, True, ok) and not s("crouch_walk", False, True, {"height_err_mean": 9.0})


def test_no_result():
    assert D.no_result({"hiwaza": True}) and not D.no_result({})
