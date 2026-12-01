"""Browse the sumo rung's kept highlights (sumo/highlights.py): runs/highlights/<run>/round_*.

  highlights.py                         every run's rounds: bouts kept, MB, crowned
  highlights.py --table [--run R]       each category's #1 value per round (how it changed)
  highlights.py --cat thud [--run R] [--round N] [--rank K]
                                        the replay grid command for a category: one round's
                                        top bouts (--round), or every round's #K (default #1)
  highlights.py --usage                 disk used against the cap
  highlights.py --prune [--cap GB]      evict down to the cap now
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sumo import highlights as H  # noqa: E402

GODOT = r"F:\Program Files (x86)\SteamLibrary\steamapps\common\Godot Engine\godot.windows.opt.tools.64.exe"
VIEWER = r"F:\godot\sumo-sim\godot_viewer"


def load(root, run=None):
    out = []
    for d in H.rounds(root):
        if run and os.path.basename(os.path.dirname(d)) != run:
            continue
        with open(os.path.join(d, "index.json"), encoding="utf-8") as fh:
            out.append((d, json.load(fh)))
    return out


def win(p):
    """The path as Windows writes it (the viewer is launched from PowerShell)."""
    p = os.path.abspath(p)
    return p.replace("/", "\\")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=H.ROOT)
    ap.add_argument("--run")
    ap.add_argument("--table", action="store_true")
    ap.add_argument("--cat")
    ap.add_argument("--round", type=int)
    ap.add_argument("--rank", type=int, default=1)
    ap.add_argument("--usage", action="store_true")
    ap.add_argument("--prune", action="store_true")
    ap.add_argument("--cap", type=float, default=H.CAP_GB)
    a = ap.parse_args()
    rounds = load(a.root, a.run)
    if a.prune:
        print("\n".join(H.prune(a.cap, a.root)) or f"under {a.cap:g} GB: nothing evicted")
        return
    if a.usage:
        print(f"{H.usage(a.root) / 1e9:.2f} GB of {a.cap:g} GB in {len(rounds)} rounds")
        return
    if a.cat:
        if a.round is not None:
            rows = [(d, r) for d, ix in rounds if ix["round"] == a.round
                    for r in ix["categories"].get(a.cat, [])]
        else:
            rows = [(d, r) for d, ix in rounds for r in ix["categories"].get(a.cat, []) if r["rank"] == a.rank]
        files = [os.path.join(d, r["file"]) for d, r in rows if r["file"] and os.path.exists(os.path.join(d, r["file"]))]
        gone = sum(1 for _, r in rows if not r["file"])
        for d, r in rows:
            print(f"{os.path.basename(d):<28} #{r['rank']}  {r['value']:>10}  {r['file'] or '(evicted)'}")
        if not files:
            print("no files to show" + (f" ({gone} evicted)" if gone else ""))
            return
        print("\n& \"" + GODOT + "\" --screen 0 --path " + VIEWER + " res://replay_grid.tscn -- --replays="
              + ",".join(win(f) for f in files))
        return
    if a.table:
        cats = sorted({c for _, ix in rounds for c in ix["categories"]},
                      key=lambda c: (c.startswith("kimarite_"), list(H.CATEGORIES).index(c) if c in H.CATEGORIES else 99, c))
        names = [os.path.basename(d)[:14] for d, _ in rounds]
        print(f"{'category':<24}" + "".join(f"{n:>16}" for n in names))
        for c in cats:
            line = f"{c:<24}"
            for _, ix in rounds:
                top = ix["categories"].get(c)
                line += f"{H._fmt(c, top[0]['value']) if top else '-':>16}"
            print(line)
        return
    run = None
    for d, ix in rounds:
        if ix["run"] != run:
            run = ix["run"]
            print(run)
        kept = [v for v in ix["files"].values() if not v.get("evicted")]
        print(f"  round {ix['round']:>3}  gen {ix['gen']:>3}{' crowned' if ix['crowned'] else '        '}  "
              f"{len(kept):>4} of {len(ix['files'])} kept, {sum(v['bytes'] for v in kept) / 1e6:6.0f} MB, "
              f"{len(ix['categories'])} categories, from {ix['bouts']} bouts")
    print(f"{H.usage(a.root) / 1e9:.2f} GB of {a.cap:g} GB")


if __name__ == "__main__":
    main()
