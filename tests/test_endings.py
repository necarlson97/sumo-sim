"""data/bout_endings.json: the rules hang together and name the classic finishes (scripts/ending_check.py
also checks the viewer's twin evaluator against sumo/endings.py, which needs Godot)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

from sumo import endings, kimarite  # noqa: E402
import ending_check  # noqa: E402

TOUCHED = {"contact": 300.0, "contact_peak": 600.0, "facing": 0.9, "facing_end": 0.9, "winner_edge_early": 2.0}


def test_structure():
    assert ending_check.structure() == []


def test_draws_and_foul():
    assert endings.evaluate({}, "time")[0] == "hikiwake"
    assert endings.evaluate({}, "both")[0] == "dotai"
    assert endings.evaluate({}, "kinjite")[0] == "hansoku"


def test_hiwaza():
    assert kimarite.name({"how": "out"}) == "fumidashi"
    assert kimarite.name({"how": "out", "loser_fwd": 0.8}) == "isamiashi"      # (stepped out going forward)
    assert kimarite.name({"how": "down", "touch": "hand_l"}) == "tsukite"
    assert kimarite.name({"how": "down", "touch": "shin_r", "knee_z": 0.07}) == "tsukihiza"
    assert kimarite.name({"how": "down", "touch": "thigh_r", "knee_z": 0.3}) == "koshikudake"
    assert kimarite.name({"how": "down", "touch": "shin_r"}) == "koshikudake"     # (no knee_z: older replays)


def test_kimarite():
    assert kimarite.name({**TOUCHED, "how": "out", "belt_hands": 1}) == "yorikiri"
    assert kimarite.name({**TOUCHED, "how": "out", "strikes": 3}) == "tsukidashi"
    assert kimarite.name({**TOUCHED, "how": "out"}) == "oshidashi"
    assert kimarite.name({**TOUCHED, "how": "down", "loser_spin": 2.0, "main_grip": "mawashi",
                          "main_inside": True}) == "shitatenage"
    assert kimarite.name({**TOUCHED, "how": "down", "trip_side": "outside"}) == "sotogake"
    assert kimarite.name({**TOUCHED, "how": "down", "lift": 0.5, "belt_hands": 2}) == "tsuriotoshi"


BACK = {**TOUCHED, "facing": -0.8, "facing_end": -0.8}


def test_okuri():
    assert kimarite.name({**BACK, "how": "out"}) == "okuridashi"
    assert kimarite.name({**BACK, "how": "down"}) == "okuritaoshi"
    assert kimarite.name({**BACK, "how": "down", "trip_side": "inside"}) == "okurigake"
    assert kimarite.name({**BACK, "how": "down", "fall_toward": 0.8}) == "okurihikiotoshi"
    assert kimarite.name({**BACK, "how": "out", "lift": 0.5, "belt_hands": 2}) == "okuritsuridashi"
    assert kimarite.name({**BACK, "how": "down", "lift": 0.5, "belt_hands": 2}) == "okuritsuriotoshi"
    # spun down from behind: their back was to me before the spin began (else a throw from the front)
    spun = {**TOUCHED, "how": "down", "loser_spin": 2.0, "main_grip": "arm"}
    assert kimarite.name({**spun, "facing_early": -0.8}) == "okurinage"
    assert kimarite.name(spun) == "kotenage"                     # (no facing_early: older replays)


def test_overstep_and_pulling_throws():
    over = {**TOUCHED, "how": "out", "loser_fwd": 0.8, "pressing": 0.5, "winner_into": -0.3, "push": 10.0}
    assert kimarite.name(over) == "isamiashi"
    assert kimarite.name({**over, "push": 200.0}) == "oshidashi"     # (pushed out as they came)
    throw = {**TOUCHED, "how": "down", "loser_spin": 2.0, "main_grip": "mawashi", "belt_hands": 1,
             "winner_adv": -0.5, "loser_away": -0.4}
    assert kimarite.name({**throw, "main_inside": True}) == "shitatedashinage"
    assert kimarite.name(throw) == "uwatedashinage"
    assert kimarite.name({**throw, "winner_adv": 0.5}) == "uwatenage"


def test_isamiashi_self_inflicted_only_untouched():
    from sumo.strategies import self_inflicted
    assert self_inflicted("isamiashi", {"how": "out", "loser_fwd": 0.8})
    assert not self_inflicted("isamiashi", {**TOUCHED, "how": "out"})
    assert self_inflicted("fumidashi") and not self_inflicted("oshidashi")


def test_trace_marks_close_calls():
    e, trace = endings.evaluate({**TOUCHED, "how": "down", "loser_spin": 1.25, "main_grip": "arm"})
    assert e == "kotenage"
    spun = next(t for t in trace if t["gate"] == "spun")
    assert spun["pass"] and spun["terms"][0]["close"] and abs(spun["terms"][0]["margin"] - 0.05) < 1e-9
