"""Record roster bouts played on past their decision, for watching what happens after
(docs/ceremonies.md "Post-bout"): the fight policy keeps driving both bodies `--tail` s
on (bout.BoutSpec.tail), so they bounce out of the ring and come to rest. Viewing only:
nothing here touches the banzuke, the canon or training.

    .venv\\Scripts\\python.exe scripts\\bout_tails.py [--n 8] [--tail 4] [--policy PATH]
        [--pairs a:b,c:d] [--seed S] [--workers 8] [--out runs\\bout_tails\\<stamp>]

Pairs are random roster wrestlers unless --pairs names them (data/wrestlers ids). The
policy is the live drills_advanced best.zip unless --policy is given. Prints the replay
grid command for the folder.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from sumo import roster, run_dirs  # noqa: E402
from sumo.bout import BoutPool, BoutSpec  # noqa: E402

GODOT = r"F:\Program Files (x86)\SteamLibrary\steamapps\common\Godot Engine\godot.windows.opt.tools.64.exe"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=8, help="bouts (with random pairs)")
    ap.add_argument("--tail", type=float, default=4.0, help="s played on past the decision")
    ap.add_argument("--policy", default=os.path.join(run_dirs.path("median_drills_advanced"), "best.zip"))
    ap.add_argument("--pairs", default=None, help="east:west,... (wrestler ids) instead of random pairs")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    rng = np.random.default_rng(args.seed)
    tags, stables, wrestlers = roster.load_tags(), roster.load_stables(), roster.load_wrestlers()
    if args.pairs:
        pairs = [tuple(p.split(":")) for p in args.pairs.split(",")]
    else:
        ids = sorted(wrestlers)
        pairs = [tuple(str(x) for x in rng.choice(ids, 2, replace=False)) for _ in range(args.n)]
    out = os.path.abspath(args.out or os.path.join(ROOT, "runs", "bout_tails", time.strftime("%Y%m%d_%H%M%S")))
    os.makedirs(out, exist_ok=True)
    policy = os.path.abspath(args.policy)
    specs = []
    for k, (e, w) in enumerate(pairs):
        seed = int(rng.integers(2 ** 31))
        specs.append(BoutSpec(roster.athlete(wrestlers[e], tags, stables), roster.athlete(wrestlers[w], tags, stables),
                              policy, policy, seed=seed, tail=args.tail, meta={"k": k},
                              replay=os.path.join(out, f"{k:02d}_{e}_vs_{w}.json"),
                              replay_meta={"note": f"{e} vs {w}, seed {seed}, +{args.tail:g} s"}))
    print(f"{len(specs)} bouts, +{args.tail:g} s each, policy {policy}", flush=True)
    with BoutPool(min(args.workers, len(specs))) as pool:
        for res in pool.run(specs):
            s = specs[res.meta["k"]]
            who = {0: s.east.name, 1: s.west.name}.get(res.winner, "draw")
            print(f"  {os.path.basename(s.replay)}: {who} ({res.how}, {res.kimarite}) at {res.seconds:.1f} s", flush=True)
    print(f"\nreplays in {out}\n")
    print(f'& "{GODOT}" --screen 0 --path F:\\godot\\sumo-sim\\godot_viewer res://replay_grid.tscn -- '
          f'--dir={out} --cols=2')


if __name__ == "__main__":
    main()
