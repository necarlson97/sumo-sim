"""sumo/gyoji.py: seniority, ranks and who referees which bout."""
from sumo import canon_time, gyoji

ROSTER = [
    {"id": "young", "debut": "-5-01-01"},
    {"id": "old", "debut": "-30-01-01"},
    {"id": "gone", "debut": "-40-01-01", "retired": "-1-01-01"},
    {"id": "mid", "debut": "-20-01-01"},
]


def test_active_by_seniority_and_retirement():
    day = canon_time.parse("0-01-01")
    assert [g["id"] for g in gyoji.active(day, ROSTER)] == ["old", "mid", "young"]
    before = canon_time.parse("-2-01-01")
    assert [g["id"] for g in gyoji.active(before, ROSTER)] == ["gone", "old", "mid", "young"]


def test_ranks_and_patterns():
    assert [gyoji.rank_of(s) for s in range(6)] == ["tate", "tate", "sanyaku", "sanyaku", "sanyaku", "makuuchi"]
    assert gyoji.pattern_of(0) == "confetti" and gyoji.pattern_of(-1) == "solid"
    assert gyoji.pattern_of(99) == "small_dots"


def test_assign_full_day():
    seats = gyoji.assign(21, 8)
    assert seats[:2] == [0, 1] and seats == sorted(seats)
    counts = [seats.count(s) for s in range(8)]
    assert counts[:2] == [1, 1] and max(counts[2:]) - min(counts[2:]) <= 1
    assert gyoji.assign(3, 8) == [0, 1, 2]


def test_top_bout_gets_senior_tate():
    order = [f"w{i}" for i in range(6)]
    pairs = [("w4", "w5"), ("w0", "w1"), ("w2", "w3")]
    ids = gyoji.for_bouts(pairs, order, canon_time.parse("0-01-01"), ROSTER)
    assert ids == ["young", "old", "mid"]


def test_faces_from_the_pool():
    """Every gyoji's eyes and mouth come from data/gyoji.json's face_pool, and the art exists."""
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    data = json.loads((root / "data" / "gyoji.json").read_text(encoding="utf8"))
    pool = data["face_pool"]
    for kind, folder in (("eyes", "eyes"), ("mouths", "mouths")):
        for name in pool[kind]:
            assert (root / "assets" / folder / f"{name}.png").exists(), name
    for g in data["gyoji"]:
        assert g["eyes"] in pool["eyes"], g["id"]
        assert g["mouth"] in pool["mouths"], g["id"]


def test_training_from_the_lowest_rank_up():
    """Training fills from the lowest rank serving up: makuuchi, then sanyaku, then tate."""
    import random
    day = canon_time.parse("0-01-01")
    full = [{"id": f"g{i}", "debut": f"-{20 - i}-01-01"} for i in range(8)]
    def drawn(k, n=1):
        rng = random.Random(1)
        return {tuple(gyoji.for_training(day, rng, full[:k], n)) for _ in range(60)}
    assert drawn(1) == {("g0",)} and drawn(1, 2) == {("g0",)}
    assert drawn(2) == {("g0",), ("g1",)}
    assert drawn(4) == {("g2",), ("g3",)} and drawn(8) == {("g5",), ("g6",), ("g7",)}
    assert {(frozenset(p[:3]), p[3] in ("g0", "g1")) for p in drawn(5, 4)} == {(frozenset({"g2", "g3", "g4"}), True)}
    assert gyoji.for_training(day, random.Random(1), []) == []


def test_training_meta_keeps_named_and_honbasho():
    assert gyoji.training_meta({"gyoji": "x"}) == {"gyoji": "x"}
    assert gyoji.training_meta({"basho": 2, "day": 3}) == {"basho": 2, "day": 3}
    assert gyoji.training_meta({}, 7) == gyoji.training_meta({}, 7)
