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


def test_trace_marks_close_calls():
    e, trace = endings.evaluate({**TOUCHED, "how": "down", "loser_spin": 1.25, "main_grip": "arm"})
    assert e == "kotenage"
    spun = next(t for t in trace if t["gate"] == "spun")
    assert spun["pass"] and spun["terms"][0]["close"] and abs(spun["terms"][0]["margin"] - 0.05) < 1e-9
