"""Run honbasho with the roster in data/wrestlers and update the banzuke.

  python scripts/honbasho.py --policy runs/median_sumo/best.zip            # one basho
  python scripts/honbasho.py --policy runs/median_sumo/best.zip --count 3
  python scripts/honbasho.py --policy ... --replays replays/                # Godot replay of every bout
  python scripts/honbasho.py --show                                         # print the banzuke

Each wrestler fights with their own fine-tuned policy (the "policy" field of
their datafile) if it exists, otherwise with --policy.
"""
from __future__ import annotations

import argparse
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sumo import honbasho as hb  # noqa: E402
from sumo import roster  # noqa: E402
from sumo.bout import BoutPool  # noqa: E402


def show(banzuke: dict, wrestlers: dict, stables: dict):
    labels = hb.rank_labels(banzuke)
    print(f"banzuke after basho {banzuke['basho']}")
    for wid in banzuke["order"]:
        w = wrestlers[wid]
        last = w["history"][-1] if w["history"] else None
        rec = f"{last['wins']}-{last['losses']}" + (f"-{last['draws']}" if last["draws"] else "") if last else ""
        flags = (" kadoban" if wid in banzuke["kadoban"] else "") + (" YUSHO" if last and last["yusho"] else "")
        print(f"  {labels[wid]:<5} {w['shikona']:<26} {stables[w['stable']]['name']:<16} {rec:<8}{flags}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--policy", default=None, help="fallback policy for wrestlers without their own")
    ap.add_argument("--count", type=int, default=1, help="number of basho to run")
    ap.add_argument("--days", type=int, default=hb.DAYS)
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--replays", default=None, help="directory for Godot replays of every bout")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--show", action="store_true")
    args = ap.parse_args()

    wrestlers, stables = roster.load_wrestlers(), roster.load_stables()
    if not wrestlers:
        sys.exit("no wrestlers; run scripts/make_roster.py first")
    rng = np.random.default_rng(args.seed)
    banzuke = hb.load_banzuke()
    if banzuke is None or set(banzuke["order"]) != set(wrestlers):
        banzuke = hb.new_banzuke(rng, list(wrestlers))
        print("no banzuke for this roster yet: starting from a random order")
    if args.show:
        show(banzuke, wrestlers, stables)
        return

    with BoutPool(args.workers) as pool:
        for _ in range(args.count):
            n = banzuke["basho"] + 1
            replay_dir = os.path.join(args.replays, f"basho_{n:03d}") if args.replays else None
            basho = hb.Basho(pool, args.policy, rng, replay_dir)
            print(f"=== basho {n} ===")
            result = basho.run(banzuke, args.days)
            wrestlers = basho.wrestlers
            hb.record_history(result, wrestlers)
            banzuke = hb.next_banzuke(banzuke, result, wrestlers)
            labels = hb.rank_labels(banzuke)
            for wid, w in wrestlers.items():
                w["rank"] = labels[wid]
                roster.save("wrestlers", w)
            hb.save_banzuke(banzuke)
            print(f"wrote {hb.save_result(result)}")
            show(banzuke, wrestlers, stables)


if __name__ == "__main__":
    main()
