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
