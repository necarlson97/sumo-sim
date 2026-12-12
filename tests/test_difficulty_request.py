"""Hand-set difficulty (sumo/difficulty.py request / take_request / apply_request)."""
import os

from sumo import difficulty as d


def test_request_take_apply(tmp_path):
    run = str(tmp_path)
    d.request(run, {"strike": {"difficulty": 0.25}})
    d.request(run, {"push": {"difficulty": 0.9, "high_water": 1.2}})      # merges
    a = d.TypedAdapter({"strike": 1, "push": 1, "belt": 1},
                       {"strike": (1.3, 1.5), "push": (1.5, 1.5), "belt": (1.0, 1.0)}, backslide=0.2, top=1.5)
    req = d.take_request(run)
    assert set(req) == {"strike", "push"}
    assert not os.path.exists(os.path.join(run, d.REQUEST_FILE))
    assert d.take_request(run) is None
    done = d.apply_request(a, req)
    assert done == {"strike": (0.25, 0.25), "push": (0.9, 1.2)}
    assert a.by["strike"].floor == 0.05 and a.by["belt"].difficulty == 1.0
    # it moves on from there by the usual rule
    for _ in range(a.by["strike"].window):
        a.add(False, "strike")
    assert a.by["strike"].difficulty == 0.23


def test_all_and_untyped(tmp_path):
    a = d.Adapter(0.8, 1.0)
    assert d.apply_request(a, {d.ALL: {"difficulty": 0.3}}) == {None: (0.3, 0.3)}
    t = d.TypedAdapter({"x": 1, "y": 1}, {"x": (1.0, None), "y": (0.5, None)})
    d.apply_request(t, {d.ALL: {"difficulty": 0.1}, "nope": {"difficulty": 0.2}})
    assert t.of("x") == t.of("y") == 0.1


def test_bad_request_left_alone(tmp_path):
    p = os.path.join(tmp_path, d.REQUEST_FILE)
    with open(p, "w") as f:
        f.write("{not json")
    assert d.take_request(str(tmp_path)) is None
    assert os.path.exists(p)
