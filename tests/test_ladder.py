"""scripts/ladder.py's rung bookkeeping: dials, the difficulty now, how the gate judges,
eval episode types, forgotten and forward stages. Run folders are redirected to tmp_path."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import ladder  # noqa: E402

from sumo import difficulty  # noqa: E402


@pytest.fixture
def runs(tmp_path, monkeypatch):
    """Every rung's run folder under tmp_path; a three-rung ladder a < b < c."""
    def run_dir(stage):
        d = tmp_path / stage
        d.mkdir(exist_ok=True)
        return str(d)
    lad = [dict(stage="a", gate=0.5), dict(stage="b", gate=0.5, rehearse=["a"]),
           dict(stage="c", gate=0.5), dict(stage="d", generations=4)]
    monkeypatch.setattr(ladder, "run_dir", run_dir)
    monkeypatch.setattr(ladder, "LADDER", lad)
    monkeypatch.setattr(ladder, "BY_STAGE", {r["stage"]: r for r in lad})
    monkeypatch.setattr(ladder, "WRESTLER", "median")
    monkeypatch.setattr(ladder, "EVAL_EPISODES", None)
    return run_dir


def _put(run_dir, stage, name, obj=None):
    with open(os.path.join(run_dir(stage), name), "w") as f:
        f.write(json.dumps(obj) if obj is not None else "x")


# ---------------------------------------------------------------------------- dials and difficulty

def test_dials_add_the_body_only_when_randomized(runs, monkeypatch):
    rung = dict(stage="a", difficulty={"push": (0.2, 0.8)})
    assert ladder.dials(rung) == {"push": (0.2, 0.8), "body": (ladder.BODY_DR["start"], 1.0)}
    assert ladder.dials(dict(rung, body_dr=False)) == {"push": (0.2, 0.8)}
    assert ladder.dials(dict(rung, generations=3)) == {}                  # bouts don't adapt
    monkeypatch.setattr(ladder, "WRESTLER", "some_roster_id")
    assert "body" not in ladder.dials(rung)


def test_rung_difficulty_from_its_state_or_old_files(runs):
    rung = dict(stage="a", difficulty={"push": (0.2, 0.8)})
    assert ladder.rung_difficulty(rung) == 0.0                            # nothing yet
    _put(runs, "a", "push.json", {"scale": 0.5})                          # pre-rename key
    _put(runs, "a", "body_dr.json", {"level": 0.9})
    assert ladder.rung_difficulty(rung) == pytest.approx(0.5)            # the lowest place
    difficulty.save(runs("a"), {"difficulty": 0.25})
    assert ladder.rung_difficulty(rung) == 0.25
    assert ladder.dial_now(rung, "push") == pytest.approx(0.2 + 0.25 * 0.6)
    assert ladder.dial_now(rung, "nothing") is None


def test_judged_at_puts_every_dial_on_top(runs, monkeypatch):
    rung = dict(stage="a", difficulty={"push": (0.2, 0.8)}, eval_episodes=30)
    assert ladder.judged_at(rung) == dict(body_difficulty=1.0, push_difficulty=0.8, episodes=30)
    off = dict(stage="a", body_dr=False)
    assert ladder.judged_at(off) == dict(body_difficulty=None, push_difficulty=None)
    monkeypatch.setattr(ladder, "EVAL_EPISODES", 4)
    assert ladder.judged_at(rung)["episodes"] == 4
    assert ladder.body_difficulty(dict(stage="d", generations=2)) == 1.0


def test_judged_model_prefers_latest_with_a_difficulty(runs):
    adapt, fixed = dict(stage="a"), dict(stage="a", body_dr=False)
    assert ladder.judged_model(adapt) is None
    _put(runs, "a", "best.zip")
    assert ladder.judged_model(adapt).endswith("best.zip")
    _put(runs, "a", "latest.zip")
    assert ladder.judged_model(adapt).endswith("latest.zip")
    assert ladder.judged_model(fixed).endswith("best.zip")


# ---------------------------------------------------------------------------- eval episode types

def test_type_schedule_is_stratified_and_fixed():
    assert ladder.type_schedule({"x": 1.0}, 5) == [None] * 5
    s = ladder.type_schedule({"x": 0.5, "y": 0.3, "z": 0.2}, 10)
    assert s == ["x"] * 5 + ["y"] * 3 + ["z"] * 2
    s = ladder.type_schedule({"x": 0.9, "y": 0.1}, 4)                     # every type at least once
    assert s.count("y") == 1 and len(s) == 4
    assert len(ladder.type_schedule({"x": 0.5, "y": 0.3, "z": 0.2}, 2)) == 3   # at least one of each
    s = ladder.type_schedule({"x": 0.45, "y": 0.35, "z": 0.2}, 10)        # largest remainder
    assert (s.count("x"), s.count("y"), s.count("z")) == (5, 3, 2)          # ties: first listed


# ---------------------------------------------------------------------------- forgotten and forward

def test_forgotten_stages_below_with_a_policy(runs):
    _put(runs, "a", ladder.FORGOTTEN_FILE, {"by": "b"})
    c = ladder.BY_STAGE["c"]
    assert ladder.forgotten_stages(c) == {}                               # a has no policy
    _put(runs, "a", "best.zip")
    assert ladder.forgotten_stages(c) == {"a": {"by": "b"}}
    assert ladder.forgotten_stages(ladder.BY_STAGE["a"]) == {}            # only rungs below


def test_forward_stages_and_dials(runs):
    rec = {"worked_on": {"a": {"passed": True}, "c": {"values": {"push": 0.3}},
                         "d": {"values": {"x": 1}}, "zzz": {}}}
    _put(runs, "b", ladder.WORKED_FILE, rec)
    b = ladder.BY_STAGE["b"]
    assert ladder.forward_stages(b) == ["c"]                              # above, not bouts, known
    assert ladder.forward_dials(b) == {"c": {"values": {"push": 0.3}}}
    rec["worked_on"]["c"]["passed"] = True
    _put(runs, "b", ladder.WORKED_FILE, rec)
    assert ladder.forward_dials(b) == {}
