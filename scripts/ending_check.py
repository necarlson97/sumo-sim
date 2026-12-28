"""Check the bout-ending rules (data/bout_endings.json) and their two evaluators.

1. The rules hang together: every gate's targets are gates or endings, no id is both, every
   gate and ending is reachable from "start", every name a test uses is an input, a threshold
   or a derived test, and data/kimarite.json's "detected" flags are exactly the endings.
2. sumo/endings.py and the viewer's godot_viewer/bout_endings.gd agree, ending and whole trace
   (every comparison's value, threshold, pass and margin), on cases reaching every ending:
   seeded draws round the thresholds, plus the features of any replays given.
3. With --replays, the viewer finds each replay's inputs (bout_endings.gd for_replay) and they
   name the replay's own kimarite (meta "kimarite", probe's file name aside).

    .venv\\Scripts\\python.exe scripts\\ending_check.py [--replays FILE_OR_GLOB...] [--godot PATH] [--keep] [--no-godot]

Exits 1 on any difference.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import random
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from sumo import endings  # noqa: E402

GODOT = r"F:\Program Files (x86)\SteamLibrary\steamapps\common\Godot Engine\godot.windows.opt.tools.64.exe"


def names_in(t, out: set):
    if isinstance(t, list):
        out.add(("input", t[0]))
        if isinstance(t[2], str):
            out.add(("rhs", t[2]))
    elif "all" in t or "any" in t:
        for x in t.get("all", t.get("any")):
            names_in(x, out)
    elif "not" in t:
        names_in(t["not"], out)
    elif "is" in t:
        out.add(("derived", t["is"]))
    elif "starts" in t:
        out.add(("input", t["starts"][0]))
    return out


def structure() -> list[str]:
    r = endings.rules()
    bad = []
    gates, ends = r["_gates"], r["endings"]
    for i in set(gates) & set(ends):
        bad.append(f"{i!r} is both a gate and an ending")
    seen, todo = set(), [r["start"]]
    while todo:
        n = todo.pop()
        if n in seen:
            continue
        seen.add(n)
        if n in gates:
            todo += [gates[n]["yes"], gates[n]["no"]]
        elif n not in ends:
            bad.append(f"{n!r} is neither a gate nor an ending")
    for n in list(gates) + list(ends):
        if n not in seen:
            bad.append(f"{n!r} is never reached")
    tests = [g["test"] for g in r["gates"]] + [d["test"] for d in r["derived"].values()]
    for t in tests:
        for kind, name in names_in(t, set()):
            if kind == "input" and name not in r["inputs"]:
                bad.append(f"test uses unknown input {name!r}")
            if kind == "derived" and name not in r["derived"]:
                bad.append(f"test uses unknown derived {name!r}")
    with open(os.path.join(ROOT, "data", "kimarite.json"), encoding="utf-8") as fh:
        kim = {k["id"]: k for k in json.load(fh)["kimarite"]}
    named = {e for e, v in ends.items() if v.get("kind") in ("kimarite", "hiwaza")}
    for e in named - set(kim):
        bad.append(f"ending {e!r} is not in kimarite.json")
    for k, v in kim.items():
        if bool(v.get("detected")) != (k in named):
            bad.append(f"kimarite.json {k!r} detected={v.get('detected')} but {'an' if k in named else 'no'} ending")
    return bad


def cases(n: int, seed: int, extra: list) -> list[dict]:
    """Seeded draws round the thresholds, until every ending is reached (and `n` at least)."""
    r = endings.rules()
    rnd = random.Random(seed)
    strings = {"how": ["out", "down"], "touch": [None, "hand_l", "hand_r", "shin_l", "thigh_r", "chest", "foot_l"],
               "main_grip": [None, "mawashi", "torso", "arm", "head", "leg"], "trip_side": [None, None, "inside", "outside"],
               "end": ["decided"] * 12 + ["time", "both", "kinjite"]}
    thr = [v["value"] for v in r["thresholds"].values()]
    out = [{"features": f, "end": "decided"} for f in extra]
    reached = {endings.evaluate(c["features"], c["end"])[0] for c in out}
    tries = 0
    while (len(out) < n or reached != set(r["endings"])) and tries < 200000:
        tries += 1
        f = {}
        for k, v in r["inputs"].items():
            if k in strings:
                f[k] = rnd.choice(strings[k])
            elif v.get("type") == "bool":
                f[k] = rnd.random() < 0.5
            elif k in ("belt_hands", "arm_hands", "strikes"):
                f[k] = rnd.choice([0, 0, 1, 2, 3])
            else:   # near a threshold (either sign), or anywhere
                base = rnd.choice(thr + [0.0])
                f[k] = round(base * rnd.choice([1, -1, 0.5, 2]) + rnd.gauss(0, 0.2 + abs(base) * 0.3), 3)
            if rnd.random() < 0.05:
                del f[k]                  # (missing: the default)
        if rnd.random() < 0.3:            # draws that pass the early gates
            f.update(contact=50.0, contact_peak=300.0, lift=0.0, facing=1.0, facing_end=1.0, winner_edge_early=2.0)
        end = f.pop("end", "decided")
        e = endings.evaluate(f, end)[0]
        if len(out) < n or e not in reached:
            out.append({"features": f, "end": end})
            reached.add(e)
    missing = set(r["endings"]) - reached
    if missing:
        print("cases reach no", sorted(missing))
    return out


def norm(v):
    if isinstance(v, list):
        return [norm(x) for x in v]
    if isinstance(v, dict):
        return {k: norm(x) for k, x in v.items()}
    return round(float(v), 4) if isinstance(v, (int, float)) and not isinstance(v, bool) else v


def replay_features(path: str) -> tuple[dict | None, str, str | None]:
    """(features, end, the replay's own name) as the viewer will find them."""
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    meta = d.get("meta", {})
    how = meta.get("how", "")
    end = how if how in ("time", "both", "kinjite") else "decided"
    own = meta.get("kimarite") or (d.get("result") or {}).get("kimarite")
    fin = d.get("finish")
    if isinstance(fin, dict):
        return fin["features"], end, own
    for key in ("finish", "kimarite_features"):
        mf = meta.get(key)
        if isinstance(mf, dict) and "loser_spin" in mf:
            return mf, end, own
    return ({} if end != "decided" else None), end, own


# endings split off older ones since replays were named: a replay named the old one is fine
SPLIT_FROM = {"tsukihiza": {"koshikudake"},                                          # 2026-12-27
              "isamiashi": {"fumidashi", "oshidashi", "yorikiri", "tsukidashi", "kimedashi"},   # 2026-12-28 on
              "okuritsuridashi": {"tsuridashi"}, "okuritsuriotoshi": {"tsuriotoshi"},
              "okurigake": {"okuritaoshi"}, "okurihikiotoshi": {"okuritaoshi"},
              "okurinage": {"kotenage", "katasukashi", "tsukiotoshi"},
              "uwatedashinage": {"uwatenage"}, "shitatedashinage": {"shitatenage"}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--godot", default=GODOT)
    ap.add_argument("--keep", action="store_true", help="keep the cases and answers (prints where)")
    ap.add_argument("--no-godot", action="store_true", help="the structure and replays only")
    ap.add_argument("--n", type=int, default=3000, help="seeded cases (more if needed to reach every ending)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--replays", nargs="*", default=[], help="replay files (globs)")
    a = ap.parse_args()
    bad = structure()
    for b in bad:
        print("RULES:", b)
    paths = [os.path.abspath(p) for g in a.replays for p in sorted(glob.glob(g))]
    extra, rep_bad = [], 0
    for p in paths:
        f, end, own = replay_features(p)
        if f is None:
            continue
        e = endings.evaluate(f, end)[0]
        extra.append(f)
        if own and own != e and own not in SPLIT_FROM.get(e, ()):
            rep_bad += 1
            print(f"REPLAY {os.path.basename(p)}: named {own}, the rules say {e}")
    cs = cases(a.n, a.seed, extra)
    from collections import Counter
    counts = Counter(endings.evaluate(c["features"], c["end"])[0] for c in cs)
    print(f"{len(cs)} cases, {len(counts)} endings reached; {len(paths)} replays")
    g_bad = 0
    if not a.no_godot:
        tmp = tempfile.mkdtemp(prefix="ending_check_")
        cf, got = os.path.join(tmp, "cases.json"), os.path.join(tmp, "godot.json")
        with open(cf, "w", encoding="utf-8") as fh:
            json.dump(cs, fh)
        p = subprocess.run([a.godot, "--headless", "--quit-after", "600", "--path", os.path.join(ROOT, "godot_viewer"),
                            "--script", "res://ending_check.gd", "--", f"--cases={cf}", f"--out={got}",
                            "--replays=" + ",".join(paths[:200])],
                           capture_output=True, text=True, timeout=300)
        if not os.path.exists(got):
            print(p.stdout[-3000:], p.stderr[-3000:])
            sys.exit("godot wrote no answers")
        with open(got, encoding="utf-8") as fh:
            g = json.load(fh)
        for c, ga in zip(cs, g["cases"]):
            e, tr = endings.evaluate(c["features"], c["end"])
            py = norm(json.loads(json.dumps({"ending": e, "trace": tr})))
            if py != norm(ga):
                g_bad += 1
                if g_bad <= 5:
                    print("DIFF", json.dumps(c)[:400], "\n  py", json.dumps(py)[:600], "\n  gd", json.dumps(norm(ga))[:600])
        for p_, ga in zip(paths[:200], g["replays"]):
            f, end, _ = replay_features(p_)
            if f is None:
                f = None if not ga else ga.get("features")
            if (f is None) != (not ga) or (ga and (norm(ga.get("features")) != norm(f) or ga.get("end") != end)):
                g_bad += 1
                print(f"FOR_REPLAY {os.path.basename(p_)}: godot found {json.dumps(ga)[:200]}")
        if a.keep:
            print("kept in", tmp)
        print(f"godot: {len(cs) - g_bad if g_bad <= len(cs) else 0} / {len(cs)} agree")
    if bad or g_bad or rep_bad:
        sys.exit(1)
    print("OK")


if __name__ == "__main__":
    main()
