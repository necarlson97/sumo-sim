"""Check that the viewer's canon time (godot_viewer/canon_time.gd, canon_ledger.gd,
conditions.gd) agrees with sumo/canon_time.py and sumo/conditions.py on a fixture:
date math, a calendar with a moved, renamed and omitted basho, swapped days and a
moved bout, births, the ledger's records / ranks up to a cutoff (checked against a
plain reference here), and conditions derived from measurements (every reducer,
an opponent's grips, the dohyo, "extend" stacking, days_by, an unmeasured signal).
With --replays, also every replay's conditions under data/canon/conditions.json and
its foot slides (sumo/measure.py against event_icons.gd).

    .venv\\Scripts\\python.exe scripts\\canon_check.py [--replays FILE_OR_GLOB...] [--godot PATH] [--keep]

Exits 1 on any difference.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from sumo import canon_time as ct  # noqa: E402
from sumo import conditions as cd  # noqa: E402
from sumo import measure  # noqa: E402

GODOT = r"F:\Program Files (x86)\SteamLibrary\steamapps\common\Godot Engine\godot.windows.opt.tools.64.exe"


def bout(e, w, winner, kim=None):
    return {"east": e, "west": w, "winner": winner, "how": None if winner else "hikiwake", "kimarite": kim}


def lim(t, area, energy):
    return {"t": t, "joint": area, "area": area, "energy": energy}


COND_DEFS = {
    "joint": {"signal": "limit", "group": "area", "value": "energy", "reduce": "peak", "min": 15,
              "severity": [["severe", 30], ["minor", 0]], "days": "x * 6.0", "days_by": {"ankle": "x * 8.0"},
              "stack": "longest", "look": "wrap"},
    "conc": {"signal": "head", "value": "max(lin, ang / 10.0)", "reduce": "peak", "min": 100,
             "days": "x / 25.0", "stack": "extend"},
    "rash": {"source": "opponent", "signal": "grips", "group": "held", "value": "t1 - t0",
             "where": "on == \"skin\"", "reduce": "sum", "min": 4, "days": "x / 2.0", "look": "rash"},
    "bruise": {"signal": "impacts", "group": "part", "value": "bruise", "where": "bruise > 0.0", "reduce": "each",
               "min": 0.05, "days": "2.0 + x * 12.0", "look": "bruise"},
    "stomps": {"signal": "thuds", "group": "part", "value": "smack", "where": "smack >= 1000.0", "reduce": "count",
               "min": 2, "days": "1.0"},
    "dent": {"subject": "dohyo", "signal": "thuds", "value": "smack", "reduce": "each", "min": 1500,
             "until": "basho_end", "look": "dent"},
}
M_B1D1 = {"wrestlers": [
    {"prefix": "a_", "limit": [lim(0.5, "ankle_l", 20.0), lim(0.9, "ankle_l", 12.0), lim(1.0, "hip_r", 9.0)],
     "head": [{"t": 1.0, "lin": 150.0, "ang": 600.0}],
     "impacts": [{"t": 1.1, "part": "head", "bruise": 0.3, "region": "head"}, {"t": 1.2, "part": "chest", "bruise": 0.0}],
     "thuds": [{"t": 1.3, "part": "foot_l", "smack": 1800.0}, {"t": 1.4, "part": "foot_l", "smack": 1200.0},
               {"t": 1.5, "part": "hand_r", "smack": 900.0}], "grips": []},
    {"prefix": "b_", "limit": [], "head": [],
     "grips": [{"t0": 0.2, "t1": 3.0, "held": "chest", "on": "skin"}, {"t0": 3.1, "t1": 5.5, "held": "chest", "on": "skin"},
               {"t0": 0.0, "t1": 9.0, "held": "pelvis", "on": "belt"}], "thuds": [{"t": 2.0, "part": "body", "smack": 4000.0}]}]}
M_B1D2 = {"wrestlers": [{"prefix": "a_", "limit": [], "head": []},
                        {"prefix": "b_", "limit": [], "head": [{"t": 0.4, "lin": 300.0, "ang": 100.0}]}]}
M_B2D1 = {"wrestlers": [{"prefix": "a_", "limit": [lim(0.3, "knee_r", 35.0)]},     # no "head": not measured
                        {"prefix": "b_", "limit": []}]}
M_B3D1 = {"wrestlers": [{"prefix": "a_", "limit": [lim(0.3, "neck", 50.0)], "head": []}, {"prefix": "b_"}]}


def measured(b, *blocks):
    return {**b, "measure": list(blocks)}


FIXTURE = {
    "calendar": {
        "basho": {"2": {"start": "0-04-02", "name": "Spring Special", "days": {"3": 4, "4": 3},
                        "slots": {"1": {"1": -1}}},
                  "3": {"omit": True}},
        "births": {"newt": "-23-02-01"},
        "debuts": {"crab": "0-03-15"},
    },
    "conditions": COND_DEFS,
    "dates": ["0-01-01", "-1-12-31", "-23-02-01", "-400-02-29", "1-03-01", "2-02-29", "-100-03-01", "99-12-31"],
    "durations": [["0-08-31", "6m"], ["0-01-31", "1m"], ["-1-02-28", "1y"], ["3-05-14", "45d"], ["0-12-30", "2w"]],
    "basho": [1, 2, 3, 4, 6, 7, 13],
    "instants": [[1, 1, -1], [1, 1, 0], [2, 1, 0], [2, 1, 1], [2, 3, 0], [2, 4, 2], [3, 1, 0], [1, 16, 0], [1, 17, 1]],
    "age_on": "1-02-01",
    "wrestlers": {
        "newt": {"starting_age": 23,
                 "history": [{"basho": 1, "rank": "M1E", "wins": 2, "losses": 1, "draws": 1, "yusho": True},
                             {"basho": 2, "rank": "M2W", "wins": 1, "losses": 3, "draws": 0},
                             {"basho": 3, "rank": "M1W", "wins": 1, "losses": 0, "draws": 0}]},
        "crab": {"starting_age": 30.4, "history": [{"basho": 1, "rank": "M1W", "wins": 1, "losses": 1, "draws": 1}]},
        "eel": {"starting_age": 20, "born": "-19-12-31", "debut": "-1-06-01",
                "history": [{"basho": 1, "rank": "M2E", "wins": 2, "losses": 1, "draws": 0},
                            {"basho": 4, "rank": "M1E", "wins": 9, "losses": 6, "draws": 0}]},
    },
    "results": {
        "1": {"basho": 1, "banzuke": {"newt": "M1E", "crab": "M1W", "eel": "M2E"}, "yusho": "newt",
              "days": [[measured(bout("newt", "crab", "newt", "yorikiri"), M_B1D1), bout("eel", "x", "x", "oshidashi")],
                       [measured(bout("eel", "newt", "eel", "hatakikomi"), M_B1D2), bout("crab", "x", "crab", "yorikiri")],
                       [bout("crab", "newt", None), bout("x", "eel", "eel", "uwatenage")]],
              "playoff": [[bout("newt", "eel", "newt", "yorikiri")]]},
        "2": {"basho": 2, "banzuke": {"newt": "M2W"},
              "days": [[bout("x", "y", "x"), measured(bout("newt", "y", "newt", "oshidashi"), M_B2D1)],
                       [bout("x", "y", "x"), bout("newt", "y", "y", "yorikiri")],
                       [bout("x", "y", "x"), bout("y", "newt", "y", "kotenage")],
                       [bout("x", "y", "x"), bout("newt", "x", "x", "tsukiotoshi")]]},
        "3": {"basho": 3, "banzuke": {"newt": "M1W"}, "days": [[measured(bout("newt", "y", "newt", "yorikiri"), M_B3D1)]]},
    },
    # conditions active: newt's (east in basho 1 day 1, west day 2), crab's (rash from newt's... no: crab
    # held newt, so newt has the rash) and the dohyo's ("@dohyo")
    "conds": [["newt", ["0-01-09", 0]], ["newt", ["0-01-09", 0.5]], ["newt", ["0-01-10", 0]], ["newt", ["0-01-10", "end"]],
              ["newt", ["0-01-12", "start"]], ["newt", ["0-01-20", "start"]], ["newt", ["0-01-30", "start"]],
              ["newt", ["0-04-02", "end"]], ["newt", ["0-06-01", "start"]], ["newt", ["0-06-15", "start"]],
              ["newt", ["0-10-30", "start"]], ["newt", ["0-05-20", "end"]], ["crab", ["0-01-09", "end"]],
              ["@dohyo", ["0-01-09", 0]], ["@dohyo", ["0-01-09", "end"]], ["@dohyo", ["0-01-23", "end"]],
              ["@dohyo", ["0-01-24", "start"]], ["@dohyo", ["0-04-03", "start"]]],
    "ledger": [["newt", ["0-01-09", 0]], ["newt", ["0-01-09", 1]], ["newt", ["0-01-10", "end"]],
               ["newt", ["0-01-11", 0]], ["newt", ["0-01-23", 0]], ["newt", ["0-01-23", "end"]],
               ["newt", ["0-04-02", -1]], ["newt", ["0-04-02", "end"]], ["newt", ["0-04-04", "end"]],
               ["newt", ["0-04-05", 1]], ["newt", ["0-04-05", "end"]], ["newt", ["1-01-01", "start"]],
               ["eel", ["0-08-01", "start"]], ["eel", ["0-07-23", "end"]],
               ["crab", ["0-03-01", "start"]], ["eel", ["-1-01-01", "start"]]],
}


def instant(q):
    n = ct.parse(q[0])
    return ct.start_of(n) if q[1] == "start" else ct.end_of(n) if q[1] == "end" else (n, float(q[1]))


def slot(y):
    return "start" if y == -math.inf else "end" if y == math.inf else y


def onset_rows(onsets) -> list:
    """Onsets as comparable rows: [condition, group, severity, x, days it lasts], sorted."""
    rows = [[o["condition"], o["group"], o["severity"], float(o["x"]),
             round(float(o["end"]) - float(o["t"][0]), 3) if o["end"] != math.inf else "basho"] for o in onsets]
    return sorted(rows, key=lambda r: (r[0], r[1], r[3], str(r[4])))


def replay_answers(paths) -> list:
    """Per replay: each side's bout onsets under data/canon/conditions.json, and its
    foot slides' [t0, t1, foot, sample count]."""
    conds = cd.Conditions()
    out = []
    for path in paths:
        head = measure.pull(path)
        rows = [onset_rows(conds.bout_onsets(head, (0, 0.0), k)) for k in range(len(head["wrestlers"]))]
        rows.append(onset_rows(conds.bout_onsets(head, (0, 0.0), None)))
        if measure.read_head(path) is None:
            rows = "no head"      # (the viewer only reads head lines: scripts/measure_replays.py)
        slides = [[s["t0"], s["t1"], len(s["samples"])] for w in head["wrestlers"] for s in w.get("slides", [])]
        out.append({"onsets": rows, "slides": sorted(slides)})
    return out


def python_answers(f) -> dict:
    cal = ct.Calendar(f["calendar"])
    out = {"dates": [], "durations": [], "basho": [], "instants": [], "births": [], "conds": [], "ledger": []}
    for s in f["dates"]:
        n = ct.parse(s)
        out["dates"].append([n, ct.fmt(n), ct.weekday(n), list(ct.civil_from_days(n))])
    for d, dur in f["durations"]:
        out["durations"].append(ct.fmt(ct.add_duration(ct.parse(d), dur)))
    for b in f["basho"]:
        out["basho"].append([ct.fmt(cal.basho_start(b)), cal.basho_name(b), cal.omitted(b)])
    for b, d, i in f["instants"]:
        t = cal.instant(b, d, None if i < 0 else i)
        out["instants"].append(None if t is None else [ct.fmt(t[0]), slot(t[1])])
    for wid, w in f["wrestlers"].items():
        out["births"].append([ct.fmt(cal.born(wid, w)), cal.age_at(wid, w, ct.start_of(ct.parse(f["age_on"]))),
                              ct.fmt(cal.debut(wid, w))])
    known = sorted({int(b) for b in f["results"]} | {int(b) for b in f["calendar"].get("basho", {})}
                   | {h["basho"] for w in f["wrestlers"].values() for h in w.get("history", [])})

    def basho_at(t):
        starts = [(cal.basho_start(b), b) for b in known if not cal.omitted(b) and cal.basho_start(b) <= t[0]]
        return max(starts)[1] if starts else 0

    hist = cd.History(cal, cd.Conditions(f["conditions"]), results={int(b): r for b, r in f["results"].items()})
    for wid, q in f["conds"]:
        t = instant(q)
        act = hist.dohyo_active(basho_at(t), t) if wid == "@dohyo" else hist.active(wid, t)
        out["conds"].append(onset_rows(act))
    # the ledger, the plain way: every bout of every kept basho, counted if before t
    for wid, q in f["ledger"]:
        t = instant(q)
        now_b = basho_at(t)
        rec, brec, n_bouts, seen = [0, 0, 0], [0, 0], 0, set()
        for b, r in f["results"].items():
            b = int(b)
            if cal.omitted(b):
                continue
            rounds = [(d + 1, bs) for d, bs in enumerate(r["days"])] + \
                     [(ct.BASHO_DAYS + p + 1, bs) for p, bs in enumerate(r.get("playoff", []))]
            for day, bs in rounds:
                for i, x in enumerate(bs):
                    if wid not in (x["east"], x["west"]) or not cal.instant(b, day, i) < t:
                        continue
                    n_bouts += 1
                    seen.add(b)
                    if day > ct.BASHO_DAYS:
                        continue
                    k = 2 if x["winner"] is None else 0 if x["winner"] == wid else 1
                    rec[k] += 1
                    if b == now_b and k < 2:
                        brec[k] += 1
        w = f["wrestlers"][wid]
        for h in w.get("history", []):     # basho without a result file: the history, at its end
            b = h["basho"]
            if str(b) not in f["results"] and not cal.omitted(b) and cal.day(b, ct.BASHO_DAYS) < t[0]:
                seen.add(b)
                rec = [rec[0] + h["wins"], rec[1] + h["losses"], rec[2] + h["draws"]]
        rank = next((h["rank"] for h in w.get("history", []) if h["basho"] == now_b), "")
        out["ledger"].append([*rec, len(seen), now_b, *brec, rank, n_bouts])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--godot", default=GODOT)
    ap.add_argument("--keep", action="store_true", help="keep the fixture and answers (prints where)")
    ap.add_argument("--replays", nargs="*", default=[], help="replay files (globs) to compare conditions and slides on")
    a = ap.parse_args()
    import glob
    FIXTURE["replays"] = [os.path.abspath(p) for g in a.replays for p in sorted(glob.glob(g))]
    tmp = tempfile.mkdtemp(prefix="canon_check_")
    fix, got = os.path.join(tmp, "fixture.json"), os.path.join(tmp, "godot.json")
    with open(fix, "w", encoding="utf-8") as fh:
        json.dump(FIXTURE, fh)
    p = subprocess.run([a.godot, "--headless", "--quit-after", "600", "--path", os.path.join(ROOT, "godot_viewer"), "--script",
                        "res://canon_check.gd", "--", f"--fixture={fix}", f"--out={got}"],
                       capture_output=True, text=True, timeout=300)
    if not os.path.exists(got):
        print(p.stdout[-3000:], p.stderr[-3000:])
        sys.exit("godot wrote no answers")
    with open(got, encoding="utf-8") as fh:
        g = json.load(fh)
    ans = python_answers(FIXTURE)
    ans["replays"] = replay_answers(FIXTURE["replays"])
    py = json.loads(json.dumps(ans))     # tuples -> lists, as Godot's

    def norm(v):     # Godot's JSON numbers are floats (and its sums can differ in the last bits)
        if isinstance(v, list):
            return [norm(x) for x in v]
        if isinstance(v, dict):
            return {k: norm(x) for k, x in v.items()}
        return round(float(v), 3) if isinstance(v, (int, float)) and not isinstance(v, bool) else v

    def slides_close(x, y):   # float32 (Godot) vs float64 at the speed threshold: a frame (or a merged gap, 0.1 s) either way
        return len(x) == len(y) and all(abs(a[0] - b[0]) <= 0.101 and abs(a[1] - b[1]) <= 0.101
                                        and abs(a[2] - b[2]) <= 5 for a, b in zip(x, y))

    bad = 0
    for key in py:
        for i, (x, y) in enumerate(zip(py[key], g.get(key, []))):
            if key == "replays" and norm(x["onsets"]) == norm(y["onsets"]) and slides_close(x["slides"], y["slides"]):
                continue
            if norm(x) != norm(y):
                bad += 1
                print(f"{key}[{i}]: python {x}  godot {y}")
        if len(py[key]) != len(g.get(key, [])):
            bad += 1
            print(f"{key}: python has {len(py[key])}, godot {len(g.get(key, []))}")
    if a.keep:
        print("fixture and answers in", tmp)
    for key in ("basho", "births", "ledger"):
        print(key, py[key])
    for i, c in enumerate(py["conds"]):
        print("conds", FIXTURE["conds"][i], c)
    print("replays checked:", len(py["replays"]))
    print("OK: python and godot agree" if not bad else f"{bad} differences")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
