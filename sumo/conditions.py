"""Conditions: injuries, bruises, rashes, the clay's marks, ... derived on demand
from bouts' measurements (sumo/measure.py), never stored.

Each condition is a definition in data/canon/conditions.json:
  signal    the measurement list it reads ("limit", "head", "impacts", "pushes",
            "grips", "thuds", "slides", ...)
  source    "self" (default) or "opponent": whose measurements (a grip rash is on
            the held wrestler, measured on the gripper)
  subject   "wrestler" (default) or "dohyo": the clay's, from both wrestlers
  group     the entry field naming where it is ("area", "part", "held"); one
            condition per group, so a left ankle and a right ankle are two
  where     an expression over the entry's fields that must hold (`region == "head"`)
  value     a field or an expression over the fields (`t1 - t0`): x
  reduce    "each" (every entry is a candidate), "peak" (the worst per group per
            bout), "sum" / "count" (per group per bout, at the group's last entry)
  min       x from this up is an onset
  severity  [[name, from x], ...], highest first: the first that x reaches
  days      how long it lasts, an expression in x (and `severity`); "days_by"
            overrides it per group without its side ("ankle")
  until     "basho_end" instead of days: until the end of the basho's last day
  stack     "longest" (overlapping onsets each run their own course) or "extend"
            (one while still active adds its days to the end so far)
  look      what the viewer draws for it ("wrap", "bruise", "blood", "rash",
            "dent", "skid", null), with the entry's fields to place it

Expressions are arithmetic, comparisons and min / max / abs / sqrt / pow /
floor / clamp: the same text runs in Godot's Expression class
(godot_viewer/conditions.gd), so write numbers as floats (`x / 25.0`: Godot
divides ints as ints).

An onset is {condition, group, t (its bout's instant, sumo/canon_time.py), x,
severity, end (day number it is over at, a float), look, entry, bout_t (s into
the bout)}; it is active at instant t if onset t < t and t's day < end. After the
bout (its skin, its clay): the instant after_bout(bout instant).
"""
from __future__ import annotations

import glob
import json
import math
import os

from . import canon_time

PATH = os.path.join(canon_time.CANON_DIR, "conditions.json")
FUNCS = {"null": None, "true": True, "false": False, "min": min, "max": max, "abs": abs, "sqrt": math.sqrt, "pow": pow, "floor": math.floor,
         "clamp": lambda v, a, b: max(a, min(b, v))}
ENTRY_KEEP = ("t", "t0", "t1", "part", "local", "dir", "at", "region", "joint", "area", "held", "on", "hand", "foot",
              "bruise", "smack", "peak", "energy", "lin", "ang", "hit", "samples")
_compiled: dict = {}


def evaluate(expr, names: dict):
    """An expression (or a number) with `names` as its variables."""
    if not isinstance(expr, str):
        return expr
    code = _compiled.get(expr)
    if code is None:
        code = _compiled[expr] = compile(expr, "<condition>", "eval")
    return eval(code, {"__builtins__": {}}, {**FUNCS, **names})    # noqa: S307 (our own data file)


def after_bout(t: tuple) -> tuple:
    """The instant just after the bout at instant t (before the next one)."""
    return (t[0], t[1] + 0.5)


def _names(e: dict) -> dict:
    """An entry's fields an expression can read: numbers, strings, bools, None and
    lists of numbers (`dir[0]`)."""
    return {k: v for k, v in e.items() if isinstance(v, (int, float, str, bool)) or v is None
            or (isinstance(v, list) and all(isinstance(x, (int, float)) for x in v))}


def _base(group: str) -> str:
    return group[:-2] if group[-2:] in ("_l", "_r") else group


class Conditions:
    def __init__(self, defs: dict | str | None = None):
        if isinstance(defs, dict):
            self.defs = defs
        else:
            with open(defs or PATH, encoding="utf-8") as fh:
                self.defs = json.load(fh)

    def bout_onsets(self, measure: dict, t: tuple, side: int | None, basho_end: float | None = None) -> list[dict]:
        """The onsets in one bout (its measurement block, at instant t): wrestler
        `side`'s (index in measure["wrestlers"]), or the dohyo's with side None.
        `basho_end`: day number the basho's last day ends at (for until basho_end)."""
        ws = measure.get("wrestlers", [])
        out = []
        for name, d in self.defs.items():
            dohyo = d.get("subject", "wrestler") == "dohyo"
            if dohyo != (side is None):
                continue
            if dohyo:
                lists = [w.get(d["signal"]) for w in ws]
            else:
                src = side if d.get("source", "self") == "self" else (1 - side if len(ws) == 2 else None)
                lists = [ws[src].get(d["signal"])] if src is not None and src < len(ws) else []
            entries = [e for lst in lists if lst is not None for e in lst]
            if not any(lst is not None for lst in lists):
                continue                              # not measured in this bout
            out += self._reduce(name, d, entries, t, basho_end)
        return out

    def _reduce(self, name: str, d: dict, entries: list, t: tuple, basho_end) -> list[dict]:
        rows = []
        for e in entries:
            names = _names(e)
            if "where" in d and not evaluate(d["where"], names):
                continue
            x = evaluate(d["value"], names)
            rows.append((str(e.get(d["group"], "")) if "group" in d else "", float(x) if x is not None else 0.0, e))
        how = d.get("reduce", "each")
        picks = []                                    # (group, x, entry)
        if how == "each":
            picks = rows
        else:
            groups: dict = {}
            for g, x, e in rows:
                groups.setdefault(g, []).append((x, e))
            for g, xs in groups.items():
                if how == "peak":
                    x, e = max(xs, key=lambda r: r[0])
                elif how == "sum":
                    x, e = sum(r[0] for r in xs), max(xs, key=lambda r: _time(r[1]))[1]
                else:                                 # count
                    x, e = float(len(xs)), max(xs, key=lambda r: _time(r[1]))[1]
                picks.append((g, x, e))
        out = []
        for g, x, e in picks:
            if x < float(d.get("min", 0.0)):
                continue
            sev = next((s for s, lo in d.get("severity", []) if x >= lo), None)
            if d.get("until") == "basho_end":
                end = float(basho_end) if basho_end is not None else math.inf
            else:
                expr = d.get("days_by", {}).get(_base(g), d.get("days", 1.0))
                end = t[0] + float(evaluate(expr, {"x": x, "severity": sev}))
            out.append({"condition": name, "group": g, "t": t, "x": x, "severity": sev, "end": end,
                        "look": d.get("look"), "bout_t": _time(e),
                        "entry": {k: e[k] for k in ENTRY_KEEP if k in e}})
        return out

    def resolve(self, onsets: list[dict]) -> list[dict]:
        """Onsets in canon order with "extend" stacking applied (each onset's end
        depends only on earlier ones, so a cutoff never sees the future)."""
        onsets = sorted((dict(o) for o in onsets), key=lambda o: (o["t"], o["bout_t"]))
        chain_end: dict = {}
        for o in onsets:
            d = self.defs.get(o["condition"], {})
            if d.get("stack") == "extend":
                key = (o["condition"], o["group"])
                prev = chain_end.get(key)
                if prev is not None and o["t"][0] < prev:
                    o["end"] = prev + (o["end"] - o["t"][0])
                chain_end[key] = o["end"]
        return onsets

    @staticmethod
    def active(onsets: list[dict], t: tuple, look: str | None = None) -> list[dict]:
        """The onsets (resolved) still active at instant t (only `look`'s if given)."""
        return [o for o in onsets if o["t"] < t and t[0] < o["end"] and (look is None or o["look"] == look)]


def _time(e: dict) -> float:
    return float(e.get("t", e.get("t0", 0.0)))


# ---------------------------------------------------------------------- bout history
def instant_for(cal: canon_time.Calendar, basho: int, day: int, bout: int) -> tuple:
    """A bout's instant; an omitted basho's sim bouts still get their default
    date (the sim keeps fighting it, so its wraps still need answering)."""
    t = cal.instant(basho, day, bout)
    if t is None:
        t = canon_time.Calendar({}, {}).instant(basho, day, bout)
    return t


class History:
    """Every honbasho bout's measurements per wrestler, from the basho result
    files (data/honbasho/basho_NNN.json "days" / "playoff" entries' "measure", a
    list: one per fight, refights included), plus bouts added as they are fought."""

    def __init__(self, cal: canon_time.Calendar | None = None, conds: Conditions | None = None,
                 results_dir: str | None = None, results: dict | None = None):
        """`results`: basho number -> result dict, instead of reading results_dir
        (default data/honbasho/)."""
        self.cal = cal or canon_time.calendar()
        self.conds = conds or Conditions()
        self.onsets: dict = {}          # wrestler id -> [onset]
        self.dohyo: dict = {}           # basho -> [onset]
        self._live: set = set()
        if results is None:
            results = {}
            d = results_dir or os.path.join(canon_time.DATA_DIR, "honbasho")
            for path in sorted(glob.glob(os.path.join(d, "basho_*.json"))):
                with open(path, encoding="utf-8") as fh:
                    r = json.load(fh)
                results[r["basho"]] = r
        for b, r in results.items():
            r = {**r, "basho": int(b)}
            for di, bouts in enumerate(r.get("days", [])):
                for i, b in enumerate(bouts):
                    self.add(r["basho"], di + 1, i, b)
            for pi, bouts in enumerate(r.get("playoff", [])):
                for i, b in enumerate(bouts):
                    self.add(r["basho"], canon_time.BASHO_DAYS + pi + 1, i, b)

    def dohyo_active(self, basho: int, t: tuple) -> list[dict]:
        return Conditions.active(self.conds.resolve(list(self.dohyo.get(basho, []))), t)

    def add(self, basho: int, day: int, index: int, bout: dict):
        """One bout entry (east, west, measure: [block, ...])."""
        if self.cal.omitted(basho) and basho not in self._live:
            return
        t = instant_for(self.cal, basho, day, index)
        end = float(self.cal.day(basho, canon_time.BASHO_DAYS) + 1) if not self.cal.omitted(basho) else None
        for m in bout.get("measure", []):
            for side, wid in enumerate((bout["east"], bout["west"])):
                self.onsets.setdefault(wid, []).extend(self.conds.bout_onsets(m, t, side, end))
            self.dohyo.setdefault(basho, []).extend(self.conds.bout_onsets(m, t, None, end))

    def live(self, basho: int):
        """Count basho `basho`'s bouts even if the calendar omits it (the sim is fighting it)."""
        self._live.add(basho)

    def active(self, wid: str, t: tuple, look: str | None = None) -> list[dict]:
        return Conditions.active(self.conds.resolve(list(self.onsets.get(wid, []))), t, look)

    def wrapped(self, wid: str, basho: int, day: int) -> list[str]:
        """The areas wrestler `wid` has wrapped before the bouts of sim day `day`."""
        t = instant_for(self.cal, basho, day, 0)
        out = []
        for o in self.active(wid, canon_time.start_of(t[0]), "wrap"):
            if o["group"] not in out:
                out.append(o["group"])
        return out
