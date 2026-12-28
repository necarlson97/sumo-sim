"""How a bout ended, named: `data/bout_endings.json` evaluated.

The rules (draws, the foul, the hiwaza and every kimarite we tell apart) are data, so this
module and the replay viewer's ending chart (`godot_viewer/bout_endings.gd`, its twin, and
`ending_chart.gd`, which draws them) read one source. `scripts/ending_check.py` checks the
two evaluators agree and the kimarite table's "detected" flags match the endings.

    ending, trace = evaluate({"end": "decided", **features})

`ending` is an id in the rules' "endings" (a kimarite, a hiwaza, "hansoku", or a draw:
"hikiwake" time up, "dotai" both at once). `trace` is the path taken: per gate visited
{"gate", "pass", "terms"}, each term a comparison {"lhs", "op", "rhs", "k", "value", "thr",
"pass", "margin", "close"} (every comparison of the gate, none skipped by short circuit, so
the chart can show them all); `margin` is how far the value sits on its side of the threshold
(positive: the side that passed), `close` within the feature's "near".

The inputs: "end" (time, both, kinjite or decided) and `kimarite.features()`'s finish features.
A feature an older replay lacks takes its "default" from the rules.
"""
from __future__ import annotations

import json
import os

PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "bout_endings.json")
_RULES: dict | None = None
_ORDER = ("<", "<=", ">", ">=")


def rules() -> dict:
    global _RULES
    if _RULES is None:
        with open(PATH, encoding="utf-8") as fh:
            _RULES = json.load(fh)
        _RULES["_gates"] = {g["id"]: g for g in _RULES["gates"]}
    return _RULES


def threshold(name: str) -> float:
    return rules()["thresholds"][name]["value"]


def inputs(features: dict, end: str = "decided") -> dict:
    """The rules' inputs: the features, defaults filled in, and the bout's `end`."""
    r = rules()
    out = {k: v.get("default") for k, v in r["inputs"].items()}
    out.update({k: v for k, v in features.items() if k in r["inputs"]})
    if "end" not in features:
        out["end"] = end
    return out


def _rhs(x, f: dict):
    """(value, name) of a comparison's right side."""
    r = rules()
    if isinstance(x, str):
        if x in r["thresholds"]:
            return r["thresholds"][x]["value"], x
        if x in r["inputs"]:
            return f.get(x), x
    return x, None


def _cmp(t: list, f: dict, terms: list) -> bool:
    lhs, op, rhs = t[0], t[1], t[2]
    k = t[3] if len(t) > 3 else None
    v = f.get(lhs)
    thr, name = _rhs(rhs, f)
    if k is not None and thr is not None:
        thr = thr * k
    if op in _ORDER:
        if v is None or thr is None or isinstance(v, (str, bool)) or isinstance(thr, (str, bool)):
            ok, margin = False, None
        else:
            ok = {"<": v < thr, "<=": v <= thr, ">": v > thr, ">=": v >= thr}[op]
            margin = (v - thr) if op in (">", ">=") else (thr - v)
            if not ok:
                margin = -abs(margin) if margin != 0 else 0.0
    elif op == "==":
        ok, margin = v == thr, None
    elif op == "!=":
        ok, margin = v != thr, None
    else:
        raise ValueError(f"bout_endings: unknown op {op!r}")
    near = rules()["inputs"].get(lhs, {}).get("near")
    close = margin is not None and near is not None and abs(margin) < near
    terms.append({"lhs": lhs, "op": op, "rhs": name if name is not None else rhs, "k": k,
                  "value": v, "thr": thr, "pass": bool(ok),
                  "margin": None if margin is None else round(float(margin), 6), "close": bool(close)})
    return bool(ok)


def test(t, f: dict, terms: list | None = None) -> bool:
    """A test's truth on inputs `f`, every comparison appended to `terms`."""
    terms = [] if terms is None else terms
    if isinstance(t, list):
        return _cmp(t, f, terms)
    if "all" in t:
        res = [test(x, f, terms) for x in t["all"]]
        return all(res)
    if "any" in t:
        res = [test(x, f, terms) for x in t["any"]]
        return any(res)
    if "not" in t:
        return not test(t["not"], f, terms)
    if "is" in t:
        return test(rules()["derived"][t["is"]]["test"], f, terms)
    if "starts" in t:
        name, prefixes = t["starts"]
        v = f.get(name)
        ok = isinstance(v, str) and any(v.startswith(p) for p in prefixes)
        terms.append({"lhs": name, "op": "starts", "rhs": prefixes, "k": None, "value": v, "thr": None,
                      "pass": ok, "margin": None, "close": False})
        return ok
    raise ValueError(f"bout_endings: unknown test {t!r}")


def derived(name: str, features: dict) -> bool:
    """One derived test ("onto_front", "spun", ...) on features (defaults filled in)."""
    return test(rules()["derived"][name]["test"], inputs(features))


def evaluate(features: dict, end: str = "decided") -> tuple[str, list]:
    """(ending id, trace) for a finish's features and the bout's `end`."""
    r = rules()
    f = inputs(features, end)
    node, trace = r["start"], []
    while node in r["_gates"]:
        g = r["_gates"][node]
        terms: list = []
        ok = test(g["test"], f, terms)
        trace.append({"gate": node, "pass": ok, "terms": terms})
        node = g["yes"] if ok else g["no"]
        if len(trace) > len(r["gates"]):
            raise ValueError("bout_endings: the gates loop")
    if node not in r["endings"]:
        raise ValueError(f"bout_endings: {node!r} is neither a gate nor an ending")
    return node, trace
