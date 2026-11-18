"""Create the makuuchi: wrestlers with sizes, skin, unique special-tag pairs,
stables and monikers, written to data/wrestlers/ and data/stables/.

  python scripts/make_roster.py --seed 7          # refuses if wrestlers already exist
  python scripts/make_roster.py --seed 7 --force  # replace the whole roster
  python scripts/make_roster.py --show            # print the current roster
  python scripts/make_roster.py --fill --seed 7   # give existing wrestlers any fields added since
                                                  # (starting_age, sim_years, injuries, handedness)
"""
from __future__ import annotations

import argparse
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sumo import roster  # noqa: E402


def show(wrestlers: dict, tags: dict, stables: dict):
    by_stable = {s: [] for s in stables}
    for w in wrestlers.values():
        by_stable.setdefault(w["stable"], []).append(w)
    for sid, members in by_stable.items():
        print(f"\n{stables[sid]['name'] if sid in stables else sid}")
        for w in members:
            t = w["tags"]
            print(f"  {w['shikona']:<26} {roster.age(w):4.1f} y {w['height_cm']:5.1f} cm {w['weight_kg']:5.1f} kg  "
                  f"{tags[t['height']]['name']:<8} {tags[t['weight']]['name']:<8} "
                  f"{' + '.join(tags[s]['name'] for s in t['special']):<36} rank {w.get('rank') or '-'}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=42)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--fill", action="store_true")
    args = ap.parse_args()

    existing = roster.load_wrestlers()
    if args.show:
        show(existing, roster.load_tags(), roster.load_stables())
        return
    if args.fill:
        ws = list(existing.values())
        rng = np.random.default_rng(args.seed)
        roster.assign_ages(rng, ws)
        roster.assign_handedness(rng, ws)
        for w in ws:
            w.setdefault("injuries", [])
            if not w.get("sim_years"):      # basho already fought count too
                w["sim_years"] = round(len(w.get("history", [])) / roster.BASHO_PER_YEAR, 4)
            roster.save("wrestlers", w)
        show(existing, roster.load_tags(), roster.load_stables())
        return
    if existing and not args.force:
        sys.exit(f"{len(existing)} wrestlers already exist in data/wrestlers (use --force to replace them)")
    wrestlers, stables = roster.generate_roster(np.random.default_rng(args.seed), args.n)
    for w in existing:
        os.remove(os.path.join(roster.DATA_DIR, "wrestlers", w + ".json"))
    banzuke = os.path.join(roster.DATA_DIR, "banzuke.json")
    if os.path.exists(banzuke):
        os.remove(banzuke)
    for w in wrestlers:
        roster.save("wrestlers", w)
    for s in stables.values():
        roster.save("stables", s)
    show({w["id"]: w for w in wrestlers}, roster.load_tags(), stables)
    print(f"\nwrote {len(wrestlers)} wrestlers to data/wrestlers/")


if __name__ == "__main__":
    main()
