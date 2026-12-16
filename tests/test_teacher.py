"""sumo/teacher.py: the episode-type teacher and the rehearsal (slip) teacher."""
import pytest

from sumo import teacher as T


def test_clip_shares_normalizes_within_floor_and_cap():
    nominal = {"a": 0.5, "b": 0.25, "c": 0.25}
    s = T._clip_shares(nominal, {"a": 1.0, "b": 100.0, "c": 1.0})
    assert sum(s.values()) == pytest.approx(1.0)
    assert s["b"] == pytest.approx(T.CAP * 0.25)                       # capped at twice nominal
    assert all(s[t] >= T.FLOOR * nominal[t] - 1e-9 for t in nominal)
    assert T._clip_shares(nominal, {t: 1.0 for t in nominal}) == pytest.approx(nominal)


def _teacher(**fast):
    t = T.Teacher({k: 1.0 for k in fast})
    for k, (wins, n) in fast.items():
        for i in range(n):
            t.add(k, i < wins)
    return t


def test_emas_are_plain_means_until_warm():
    t = _teacher(a=(3, 4))
    assert t.fast["a"] == pytest.approx(0.75) and t.slow["a"] == pytest.approx(0.75)
    assert t.count["a"] == 4


def test_add_signals_an_update_every_EVERY_episodes_and_ignores_unknown_types():
    t = T.Teacher({"a": 1.0})
    flags = [t.add("a", True) for _ in range(T.EVERY)]
    assert flags[-1] and not any(flags[:-1])
    assert t.add("zzz", True) is False and t.n == T.EVERY


def test_target_leans_toward_the_type_behind():
    t = _teacher(a=(9, 10), b=(3, 10))
    tgt = t.target()
    assert tgt["b"] > 0.5 > tgt["a"]
    assert sum(tgt.values()) == pytest.approx(1.0)


def test_a_hopeless_type_without_progress_gets_no_boost():
    t = _teacher(a=(9, 10), b=(0, 10))
    assert t.target() == pytest.approx({"a": 0.5, "b": 0.5})


def test_a_type_over_the_mean_is_cut_down_to_the_floor():
    t = _teacher(a=(10, 10), b=(5, 10), c=(0, 10), d=(1, 10))     # (c hopeless: left out of the mean)
    tgt = t.target()
    assert tgt["a"] < 0.25 < tgt["d"]
    assert tgt["a"] >= T.FLOOR * 0.25 - 1e-9


def test_the_latest_eval_sets_the_gaps_in_place_of_training_success(tmp_path):
    t = _teacher(a=(9, 10), b=(3, 10))
    t.judged = {"a": 0.0, "b": 1.0}                 # the eval says the reverse of training
    tgt = t.target()
    assert tgt["a"] > 0.5 > tgt["b"]
    T.save(str(tmp_path), {"types": {"a": 0.25, "zzz": 1.0}}, T.JUDGED_FILE)
    j = T.Teacher({"a": 1.0, "b": 1.0}, None, T.load_judged(str(tmp_path)))
    assert j.judged == {"a": 0.25} and j.success("a") == 0.25 and j.success("b") is None
    assert T.load_judged(str(tmp_path / "nowhere")) is None


def test_the_body_teacher_takes_the_eval_bodies_success(tmp_path):
    T.save(str(tmp_path), {"types": {"a": 0.5}, "bodies": {"median": 0.9, "giant": 0.1}}, T.JUDGED_FILE)
    j = T.Teacher({"median": 1.0, "giant": 1.0}, None, T.load_judged(str(tmp_path), "bodies"))
    assert j.judged == {"median": 0.9, "giant": 0.1}
    T.save(str(tmp_path), {"types": {"a": 0.5}}, T.JUDGED_FILE)     # (written before 2026-12-16)
    assert T.load_judged(str(tmp_path), "bodies") is None


def test_no_success_known_means_nominal():
    assert T.Teacher({"a": 3.0, "b": 1.0}).target() == {"a": 0.75, "b": 0.25}


def test_update_eases_halfway_and_keeps_thinned_history():
    t = _teacher(a=(9, 10), b=(3, 10))
    tgt = t.target()
    w = t.update(step=5)
    assert w["b"] == pytest.approx(round(0.5 * 0.5 + 0.5 * tgt["b"], 4), abs=1e-4)
    assert t.history[-1][0] == 5 and set(t.history[-1][2]) == {"a", "b"}
    t.history = [[i, {}, {}] for i in range(T.HISTORY_MAX)]
    t.update(step=T.HISTORY_MAX)
    assert len(t.history) < T.HISTORY_MAX and t.history[-1][0] == T.HISTORY_MAX


def test_state_round_trip_and_moved_nominal_restarts_shares():
    t = _teacher(a=(9, 10), b=(3, 10))
    t.update()
    again = T.Teacher({"a": 1.0, "b": 1.0}, t.state())
    assert again.weights == t.weights and again.fast == pytest.approx(t.fast) and again.count == t.count
    moved = T.Teacher({"a": 3.0, "b": 1.0}, t.state())          # nominal changed: shares restart there
    assert moved.weights == {"a": 0.75, "b": 0.25}
    assert moved.fast["b"] == pytest.approx(t.fast["b"])
    other = T.Teacher({"x": 1.0}, t.state())                     # other types: fresh
    assert other.fast == {"x": None}


def test_save_and_load(tmp_path):
    T.save(str(tmp_path), {"weights": {"a": 1.0}})
    assert T.load(str(tmp_path)) == {"weights": {"a": 1.0}}
    assert T.load(str(tmp_path), "nothing.json") is None


# ---------------------------------------------------------------------------- the slip teacher

def _slip(stages, feeds, **kw):
    t = T.SlipTeacher(stages, **kw)
    for s, oks in feeds.items():
        for ok in oks:
            t.add(s, ok)
    return t


def test_slip_is_measured_from_the_high_water_mark_after_warmup():
    t = _slip(["a"], {"a": [True] * T.SLIP_WARMUP})
    assert t.high["a"] == pytest.approx(1.0) and t.slip("a") == 0.0
    for _ in range(T.FAST):
        t.add("a", False)
    assert t.slip("a") > 0.5
    cold = _slip(["a"], {"a": [True] * (T.SLIP_WARMUP - 1)})
    assert cold.high["a"] is None and cold.slip("a") == 0.0


def test_remembered_success_floors_the_high_water_mark():
    t = _slip(["a"], {"a": [False] * 10}, remembered={"a": 0.8, "zzz": 1.0})
    assert t.remembered == {"a": 0.8}
    assert t.slip("a") == pytest.approx(0.8)


def test_slip_update_leans_toward_the_slipping_stage_within_its_cap():
    t = _slip(["a", "b"], {"a": [True] * 20, "b": [False] * 20}, remembered={"b": 0.9})
    w = t.update(step=1)
    assert w["b"] > w["a"] and sum(w.values()) == pytest.approx(1.0, abs=1e-3)
    for _ in range(20):
        w = t.update()
    assert w["b"] <= T.SLIP_CAP * 0.5 + 1e-3 and w["a"] >= T.SLIP_FLOOR * 0.5 - 1e-3


def test_lean_scales_nominal_shares():
    t = T.SlipTeacher(["a", "b"], lean={"a": 3.0})
    assert t.nominal == {"a": 0.75, "b": 0.25} and t.weights == t.nominal


def test_old_states_restart_high_water_from_the_slow_ema():
    t = _slip(["a"], {"a": [True] * T.SLIP_WARMUP})
    st = t.state()
    st.pop("ema")
    st["high"] = {"a": 0.99}
    again = T.SlipTeacher(["a"], st)
    assert again.high["a"] == pytest.approx(again.slow["a"])
    assert T.SlipTeacher(["a"], t.state()).high == pytest.approx(t.high)
