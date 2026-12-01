"""Post-bout interviews (sumo/interview.py): build one, check the quote table, redo the pairs.

  interview.py REPLAY [--b] [--explain]   interview wrestler a (east), or b, about the bout: who,
                                          the reason and the venue all come from the replay;
                                          writes runs/interviews/<...>/interview.json (+ its wav)
      then plays it in Godot (--no-and-play: just build), the announcer asking the question
      (--no-announcer: the wrestler alone)
      overrides: [--wrestler ID] [--reason R] [--venue ID|none] [--corner se] [--out DIR]
      --explain  every interviewable reason's value, score and where the score came from
                 (pool N: percentile against the highlight rounds; rough: ROUGH's guess)
      --dry      explain and stop (no file, no audio)
  interview.py --check        quotes and questions: missing slots, repeats; personalities per wrestler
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


def explain(scores: list[dict], chosen: str, why: str) -> None:
    print(f"reason: {chosen} ({why})")
    for r in scores:
        mark = "*" if r["reason"] == chosen else " "
        print(f"  {mark} {r['reason']:15s} {str(r['value']):>12s}  score {r['score']:5.2f}  {r['role'] or '':4s}  {r['source']}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("replay", nargs="?")
    ap.add_argument("--replay", dest="replay_opt", help=argparse.SUPPRESS)
    ap.add_argument("--b", action="store_true", help="interview wrestler b (west) instead of a")
    ap.add_argument("--wrestler", help="interview this wrestler (by id) instead")
    ap.add_argument("--reason")
    ap.add_argument("--venue")
    ap.add_argument("--corner", choices=["ne", "nw", "se", "sw"])
    ap.add_argument("--out")
    ap.add_argument("--and-play", action=argparse.BooleanOptionalAction, default=True,
                    help="play it in Godot (interview.tscn) once built (default; --no-and-play to just build)")
    ap.add_argument("--announcer", action=argparse.BooleanOptionalAction, default=True,
                    help="the announcer asks the question in the scene (default; --no-announcer: the wrestler alone)")
    ap.add_argument("--explain", action="store_true")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--assign", action="store_true")
    ap.add_argument("--keep", default="")
    a = ap.parse_args()

    if a.check:
        bad = I.check_quotes() + I.check_questions()
        q = I.load_quotes()
        n = sum(len(v) for v in q.values())
        print(f"{n} lines in {len(q)} headings, {len(I.slots())} slots x {len(I.PERSONALITY_IDS)} personalities; "
              f"{len(I.load_questions())} questions")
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

    replay = a.replay or a.replay_opt
    if not replay:
        ap.error("a replay is needed")
    side = 1 if a.b else 0
    venue = "" if a.venue == "none" else a.venue
    if a.dry:
        data, head = I.read_replay(replay)
        if a.wrestler:
            side = I.side_of(data, a.wrestler)
        sit = I.situation(data, head, side, a.reason)
        print(f"{sit['wrestler']} ({'ab'[side]}) vs {sit['opponent']}: {sit['outcome']}, {sit['kimarite']}")
        explain(sit["scores"], sit["reason"], sit["why"])
        return
    doc = I.build(replay, side, a.wrestler, a.reason, venue, a.out, a.corner)
    path = os.path.normpath(os.path.join(os.path.dirname(doc["audio"]), "..", "interview.json"))
    if a.explain:
        explain(doc["scores"], doc["reason"], doc["reason_why"])
    print(f"{doc['shikona']} ({doc['personality_name']}), {doc['reason']} {doc['outcome']} {doc['role'] or ''}"
          f" in {doc['venue'] or 'the bare dohyo'}: \"{doc['quote']}\"  [{doc['pitch']} Hz, {doc['duration']} s] -> {path}")
    if a.and_play:
        subprocess.Popen([GODOT, "--screen", "0", "--path", str(I.ROOT / "godot_viewer"), "res://interview.tscn",
                          "--", f"--interview={path}"] + ([] if a.announcer else ["--announcer=0"]))


if __name__ == "__main__":
    main()
