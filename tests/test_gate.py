"""sumo/gate.py: the ladder's sequential gate and its eval bookkeeping (docs/gate_test.md)."""
import math

import pytest

from sumo import gate


# ---------------------------------------------------------------------------- the schedule and z

def test_batch_totals_double_up_to_the_cap():
    assert gate.batch_totals(10) == [10, 20, 40, 80]
    assert gate.batch_totals(10, cap=50) == [10, 20, 40, 50]
    assert gate.batch_totals(100, cap=80) == [100]          # a first batch past the cap is all there is


def test_z_is_bonferroni_over_bodies():
    assert gate.z_for(0.05, 1) == pytest.approx(1.6449, abs=1e-4)      # one-sided 95%
    assert gate.z_for(0.05, 5) == pytest.approx(2.3263, abs=1e-4)      # 1 - 0.01
    assert gate.z_for(0.05, 0) == gate.z_for(0.05, 1)


# ---------------------------------------------------------------------------- Wilson

def test_wilson_matches_the_textbook_interval():
    lo, hi = gate.wilson(0.5, 10, 1.96)
    assert (lo, hi) == pytest.approx((0.2366, 0.7634), abs=1e-4)
    lo, hi = gate.wilson(0.0, 20, 1.96)                       # never 0-width at the edges
    assert lo == pytest.approx(0.0, abs=1e-12) and hi == pytest.approx(0.1611, abs=1e-4)
    assert gate.wilson(1.0, 20, 1.96)[0] == pytest.approx(1 - 0.1611, abs=1e-4)


def test_wilson_without_episodes_is_everything():
    assert gate.wilson(0.7, 0, 1.96) == (0.0, 1.0)


def test_wilson_narrows_with_n():
    w = [hi - lo for lo, hi in (gate.wilson(0.6, n, 1.96) for n in (10, 40, 160))]
    assert w[0] > w[1] > w[2]


# ---------------------------------------------------------------------------- one body's verdict

def _res(oks, metrics=None):
    """A body-less eval result as summarize() would give it (one episode type)."""
    recs = [(None, ok, {k: v[i] for k, v in (metrics or {}).items()}) for i, ok in enumerate(oks)]
    return gate.summarize(recs, {}, keep=tuple(metrics or {}))


def test_clear_pass_and_clear_miss_decide_early():
    z = gate.z_for(0.05, 1)
    assert gate.body_verdict({"gate": 0.5}, _res([1] * 20), z, at_cap=False)[0] == "pass"
    assert gate.body_verdict({"gate": 0.5}, _res([0] * 20), z, at_cap=False)[0] == "miss"


def test_straddling_stays_open_until_the_cap_then_the_point_estimate_decides():
    z = gate.z_for(0.05, 1)
    res = _res([1] * 11 + [0] * 9)                      # 0.55 against 0.5
    v, why = gate.body_verdict({"gate": 0.5}, res, z, at_cap=False)
    assert v == "open" and "n=20" in why
    assert gate.body_verdict({"gate": 0.5}, res, z, at_cap=True)[0] == "pass"
    assert gate.body_verdict({"gate": 0.6}, res, z, at_cap=True)[0] == "miss"


def test_no_gate_is_a_miss():
    assert gate.body_verdict({}, _res([1] * 10), 1.6, at_cap=True) == ("miss", "no gate")


def test_metric_at_least_and_at_most():
    z = gate.z_for(0.05, 1)
    tight = [0.80, 0.81, 0.79, 0.80] * 5
    res = _res([1] * 20, {"track": tight})
    assert gate.body_verdict({"gate": 0.5, "metric": ("track", 0.7)}, res, z, False)[0] == "pass"
    assert gate.body_verdict({"gate": 0.5, "metric": ("track", 0.9)}, res, z, False)[0] == "miss"
    # a negative threshold reads "at most": 0.8 <= 0.9 passes, 0.8 <= 0.7 misses
    assert gate.body_verdict({"gate": 0.5, "also": [("track", -0.9)]}, res, z, False)[0] == "pass"
    assert gate.body_verdict({"gate": 0.5, "also": [("track", -0.7)]}, res, z, False)[0] == "miss"


def test_a_missing_metric_misses_and_one_value_is_open():
    z = gate.z_for(0.05, 1)
    v, why = gate.body_verdict({"gate": 0.5, "metric": ("track", 0.7)}, _res([1] * 20), z, False)
    assert v == "miss" and "track missing" in why
    one = _res([1], {"track": [0.8]})                          # one value: no spread, infinite se
    assert gate.body_verdict({"gate": 0.0, "metric": ("track", 0.7)}, one, z, False)[0] == "open"


def test_episodes_that_never_report_a_metric_are_left_out():
    z = gate.z_for(0.05, 1)
    recs = [(None, 1, {"track": 0.8} if i % 2 else {}) for i in range(20)]
    res = gate.summarize(recs, {}, keep=("track",))
    assert res["track"] == pytest.approx(0.8)
    assert sum(math.isnan(x) for x in res["per_ep"]["m"]["track"]) == 10      # recorded as NaN per episode
    assert gate.body_verdict({"gate": 0.5, "metric": ("track", 0.7)}, res, z, False)[0] == "pass"


# ---------------------------------------------------------------------------- summarize / records

def test_summarize_weights_types_by_their_nominal_shares():
    recs = [("a", 1, {}), ("a", 1, {}), ("b", 0, {}), ("b", 0, {}), ("b", 1, {}), ("b", 1, {})]
    out = gate.summarize(recs, {"a": 0.25, "b": 0.75})
    assert out["types"] == {"a": 1.0, "b": 0.5}
    assert out["success"] == pytest.approx(0.25 * 1.0 + 0.75 * 0.5)
    assert sum(out["per_ep"]["w"]) == pytest.approx(1.0)
    assert out["per_ep"]["w"][0] == pytest.approx(0.25 / 2) and out["per_ep"]["w"][2] == pytest.approx(0.75 / 4)


def test_summarize_with_no_nominal_weights_types_evenly_and_unknown_types_count_too():
    out = gate.summarize([("a", 1, {}), ("b", 0, {}), ("b", 0, {})], {})
    assert out["success"] == pytest.approx(0.5) and "types" not in out
    out = gate.summarize([("x", 1, {})], {"a": 1.0})      # no nominal weight at all: even
    assert out["success"] == 1.0


def test_summarize_metric_means_are_type_weighted_and_skip_types_without_it():
    recs = [("a", 1, {"m": 2.0}), ("b", 1, {"m": 4.0}), ("b", 1, {})]
    assert gate.summarize(recs, {"a": 0.5, "b": 0.5})["m"] == pytest.approx(3.0)
    assert gate.summarize([("a", 1, {"m": 2.0}), ("b", 1, {})], {"a": 0.5, "b": 0.5})["m"] == pytest.approx(2.0)


def test_success_se_is_laplace_smoothed():
    out = gate.summarize([(None, 1, {})] * 4, {})
    sm = 5 / 6                                                  # (4 + 1) / (4 + 2)
    assert out["success_se"] == pytest.approx(math.sqrt(sm * (1 - sm) / 4))


def test_records_round_trip():
    recs = [("a", 1, {"m": 1.0}), ("b", 0, {}), ("a", 0, {"m": 3.0})]
    res = gate.summarize(recs, {"a": 0.5, "b": 0.5}, keep=("m",), body="giant")
    assert res["per_ep"]["s"] == ["giant:a", "giant:b", "giant:a"]
    assert gate.records(res) == recs
    plain = gate.summarize([(None, 1, {})], {})
    assert gate.records(plain) == [(None, 1, {})]


def test_combine_bodies_means_and_concatenates():
    a = gate.summarize([("t", 1, {}), ("t", 1, {})], {"t": 1.0}, body="a")
    b = gate.summarize([("t", 0, {}), ("t", 1, {})], {"t": 1.0}, body="b")
    out = gate.combine_bodies({"a": a, "b": b})
    assert out["success"] == pytest.approx(0.75)
    assert out["types"] == {"t": pytest.approx(0.75)}
    assert out["per_ep"]["b"] == ["a", "a", "b", "b"]
    assert sum(out["per_ep"]["w"]) == pytest.approx(1.0)
    assert out["success_se"] == pytest.approx(math.hypot(a["success_se"], b["success_se"]) / 2)


# ---------------------------------------------------------------------------- paired

def _body_eval(body_oks):
    return gate.combine_bodies({b: gate.summarize([("t", ok, {}) for ok in oks], {"t": 1.0}, body=b)
                                for b, oks in body_oks.items()})


def test_paired_difference_on_the_common_prefix():
    new = _body_eval({"a": [1, 1, 1, 1], "b": [1, 1, 0, 0, 1, 1]})
    old = _body_eval({"a": [1, 0, 1, 0], "b": [1, 1, 0, 0]})        # b ran fewer: compared on its first 4
    d, se = gate.paired(new, old)
    assert d == pytest.approx(0.25)                               # a: +0.5, b: 0, each half the weight
    assert se > 0


def test_paired_identical_evals_still_have_an_error():
    e = _body_eval({"a": [1, 0, 1, 0]})
    d, se = gate.paired(e, e)
    assert d == 0.0 and se > 0


def test_paired_refuses_other_episodes():
    assert gate.paired(_body_eval({"a": [1]}), _body_eval({"b": [1]})) is None           # other bodies
    assert gate.paired({"success": 1.0}, _body_eval({"a": [1]})) is None                 # no per_ep
    x = gate.summarize([("t", 1, {})], {"t": 1.0}, body="a")
    y = gate.summarize([("u", 1, {})], {"u": 1.0}, body="a")
    assert gate.paired(x, y) is None                                                     # other strata


def test_bodies_read_from_strata_when_b_is_absent():
    pe = {"ok": [1, 0], "s": ["giant:t", "tiny:t"]}
    assert gate._bodies(pe) == ["giant", "tiny"]
    assert gate._bodies({"ok": [1], "s": ["t"]}) == [""]


# ---------------------------------------------------------------------------- each type's own floor

def _bodies_res(per_type, bodies=("a", "b", "c", "d", "e")):
    """A multi-body eval: per_type {type: (wins, n)} per body, every body alike."""
    nominal = {t: 1.0 / len(per_type) for t in per_type}
    out = {}
    for name in bodies:
        recs = [(t, 1.0 if i < w else 0.0, {}) for t, (w, n) in per_type.items() for i in range(n)]
        out[name] = gate.summarize(recs, nominal, body=name)
    return {**gate.combine_bodies(out), "bodies": out}


def test_a_type_at_zero_is_a_decided_miss_however_good_the_rest():
    # the 2026-12-14 drills_advanced pass: strike 0/~47 pooled while push and own near 1
    res = _bodies_res({"push": (9, 10), "own": (9, 10), "strike": (0, 10)})
    v = gate.type_verdicts({"gate": 0.45}, res, at_cap=False)
    assert v["strike"][0] == "miss"
    assert v["push"][0] == "pass" and v["own"][0] == "pass"


def test_a_type_near_the_floor_is_open_then_the_point_estimate_decides():
    # the floor is the rung's own gate
    res = _bodies_res({"push": (9, 10), "pull_still": (3, 6)})     # 15/30 = 0.5, interval straddles 0.45
    assert gate.type_verdicts({"gate": 0.45}, res, at_cap=False)["pull_still"][0] == "open"
    assert gate.type_verdicts({"gate": 0.45}, res, at_cap=True)["pull_still"][0] == "pass"
    res = _bodies_res({"push": (9, 10), "pull_still": (2, 6)})     # 10/30 = 0.33
    assert gate.type_verdicts({"gate": 0.45}, res, at_cap=True)["pull_still"][0] == "miss"
    assert gate.type_verdicts({"gate": 0.45, "type_gate": 0.2}, res, at_cap=True)["pull_still"][0] == "pass"


def test_type_floor_off_one_type_and_overridden():
    res = _bodies_res({"push": (9, 10), "strike": (0, 10)})
    assert gate.type_verdicts({"gate": 0.45, "type_gate": None}, res, at_cap=True) == {}
    assert gate.type_verdicts({"gate": 0.45}, _res([1, 0] * 10), at_cap=True) == {}
    v = gate.type_verdicts({"gate": 0.45, "type_gate": 0.95}, res, at_cap=True)
    assert v["push"][0] == "miss"


def test_type_z_is_bonferroni_over_types():
    # 8/40 = 0.2 exactly sits on the floor: open before the cap with 2 types or 8
    res = _bodies_res({t: (8 if t == "x" else 40, 40) for t in "xyzwvuts"}, bodies=("a",))
    lo2 = gate.wilson(0.2, 40, gate.z_for(0.05, 2))[0]
    lo8 = gate.wilson(0.2, 40, gate.z_for(0.05, 8))[0]
    assert lo8 < lo2
    assert gate.type_verdicts({"gate": 0.2}, res, at_cap=False)["x"][1].startswith(f"x 8/40 = 0.20 [{lo8:.2f}")
