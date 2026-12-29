"""Index every replay's bout ending for the kimarite deck (sumo/kimarite_deck.py has the rules).

  .venv\\Scripts\\python.exe scripts\\kimarite_deck.py [--workers 16] [--show [DECK]]

Writes runs/kimarite_deck/index.json, which res://kimarite_deck.tscn reads (and runs this
for when it is missing or older than a day: `-- --reindex` asks for it). The first run
opens every replay (~40,000: minutes); later runs only new or changed ones.
`--show` prints a deck's counts (all, canon, honbasho, or a wrestler's id).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import argparse

import sumo  # noqa: F401  (full speed: no E-core throttling)
from sumo import kimarite_deck as kd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--show", nargs="?", const="all", default=None)
    a = ap.parse_args()
    cache = kd.update_cache(a.workers)
    index = kd.build(cache)
    print(f"{index['entries']} entries -> {kd.write(index)}")
    if index["unknown"]:
        print("endings not in data/kimarite.json (skipped):", index["unknown"])
    known = sorted(kd.endings())
    for name in ("all", "canon", "honbasho"):
        d = index["decks"][name]
        print(f"  {name:9s} {len(d):3d} / {len(known)} endings seen, {sum(c['n'] for c in d.values())} bouts")
    if a.show:
        decks = index["decks"]
        d = decks.get(a.show) if a.show in ("all", "canon", "honbasho") else decks["wrestlers"].get(a.show, {})
        for k in known:
            c = (d or {}).get(k)
            print(f"  {k:20s} {c['n'] if c else '-':>7}  {c['first'].get('path') if c else ''}")


if __name__ == "__main__":
    main()
