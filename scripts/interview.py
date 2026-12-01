"""Post-bout interviews (sumo/interview.py): build one, check the quote table, redo the pairs.

  interview.py --wrestler ID --replay PATH [--reason R] [--venue ID] [--corner se] [--out DIR] [--view]
                              build runs/interviews/<...>/interview.json (+ its wav); --reason
                              defaults to the replay's best-ranked interviewable highlight
  interview.py --replay PATH  the situation for both wrestlers under every interviewable reason
  interview.py --check        quote table: missing slots, repeated lines; personalities per wrestler
  interview.py --assign       rewrite data/personalities.json "pairs" from the anchors (pins kept
                              with --keep KEY=ID,...)
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sumo import interview as I  # noqa: E402

GODOT = r"F:\Program Files (x86)\SteamLibrary\steamapps\common\Godot Engine\godot.windows.opt.tools.64.exe"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--wrestler")
    ap.add_argument("--replay")
    ap.add_argument("--reason")
    ap.add_argument("--venue")
    ap.add_argument("--corner", choices=["ne", "nw", "se", "sw"])
    ap.add_argument("--out")
    ap.add_argument("--view", action="store_true", help="open it in Godot after building")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--assign", action="store_true")
    ap.add_argument("--keep", default="")
    a = ap.parse_args()

    if a.check:
        bad = I.check_quotes()
        q = I.load_quotes()
        n = sum(len(v) for v in q.values())
        print(f"{n} lines in {len(q)} headings, {len(I.slots())} slots x {len(I.PERSONALITY_IDS)} personalities")
        for b in bad:
            print("  " + b)
        t = I.load_personalities()
        ws = [json.load(open(p, encoding="utf-8")) for p in glob.glob(str(I.DATA / "wrestlers" / "*.json"))]
        by = Counter(I.personality_of(w, t) for w in ws)
        print("roster: " + ", ".join(f"{k} {v}" for k, v in sorted(by.items())))
        sys.exit(1 if bad else 0)

    if a.assign:
        t = I.load_personalities()
        specials = sorted(json.load(open(p, encoding="utf-8"))["id"] for p in glob.glob(str(I.DATA / "tags" / "*.json"))
                          if json.load(open(p, encoding="utf-8")).get("kind") == "special")
        pins = dict(kv.split("=") for kv in a.keep.split(",") if kv)
        t["pairs"] = I.assign_pairs(t, specials, pins)
        with open(I.PERSONALITIES, "w", encoding="utf-8") as fh:
            json.dump(t, fh, indent=1)
        print(Counter(t["pairs"].values()))
        return

    if not a.replay:
        ap.error("--replay is needed")
    if not a.wrestler:
        data, head = I.read_replay(a.replay)
        meta = data.get("meta", {})
        print(f"{meta.get('east')} vs {meta.get('west')}: winner {meta.get('winner')}, {meta.get('kimarite')}, "
              f"highlight {meta.get('highlight', {}).get('cats')}")
        for w in (meta.get("east"), meta.get("west")):
            for r in I.INTERVIEWABLE:
                try:
                    s = I.situation(data, head, w, r if r != "kimarite" else f"kimarite_{meta.get('kimarite')}")
                    print(f"  {w:24s} {r:15s} {s['outcome']:5s} {s['role'] or ''}")
                except ValueError as e:
                    print(f"  {w:24s} {r:15s} -- {e}")
        return
    doc = I.build(a.wrestler, a.replay, a.reason, a.venue, a.out, a.corner)
    path = os.path.join(os.path.dirname(doc["audio"]), "..", "interview.json")
    path = os.path.normpath(path)
    print(f"{doc['shikona']} ({doc['personality_name']}), {doc['reason']} {doc['outcome']} {doc['role'] or ''}: "
          f"\"{doc['quote']}\"  [{doc['pitch']} Hz, {doc['duration']} s] -> {path}")
    if a.view:
        subprocess.Popen([GODOT, "--screen", "0", "--path", str(I.ROOT / "godot_viewer"), "res://interview.tscn",
                          "--", f"--interview={path}"])


if __name__ == "__main__":
    main()
