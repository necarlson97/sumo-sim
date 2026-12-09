"""Tabulate scripts/lift_rig.py --json results: per label (config, or body pairing), how its runs ended.

  .venv\\Scripts\\python.exe scripts\\lift_rig_table.py runs\\probe\\lift_batch\\results.jsonl [--by label|bodies]

Kinds (lift_rig.py): lift (a win, or my feet carrying >= 0.6 of their weight past my own over 0.2 s
with their feet off the clay >= 0.1 s), overload (not a lift, my legs at capacity >= 0.25 s while
balanced), tip_A_fwd / tip_A_back / tip_B_fall (the first of my capture point 0.3 m off my feet or
their lean past 0.5 rad), other. "useful" = lift + overload: the runs whose limit is the body, not
balance. Also each label's means: carry (my feet's peak carry, share of their weight), cycles reached,
time legs were bound while balanced, grip snaps.
"""
from __future__ import annotations

import argparse
import collections
import json


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("path")
    ap.add_argument("--by", choices=["label", "bodies"], default="label")
    args = ap.parse_args()
    rows = [json.loads(line) for line in open(args.path) if line.strip()]
    groups = collections.defaultdict(list)
    for r in rows:
        key = r["label"] if args.by == "label" else f"{r['a_body']} lifts {r['b_body']}"
        groups[key].append(r)
    kinds = ["lift", "overload", "tip_A_fwd", "tip_A_back", "tip_B_fall", "other"]
    head = f"{'':28s} {'n':>3s} " + " ".join(f"{k:>10s}" for k in kinds) + f" {'useful':>7s} {'wins':>5s} {'carry':>6s} {'cycles':>6s} {'bound s':>7s} {'snaps':>5s}"
    print(head)
    for key in sorted(groups, key=lambda k: -sum(r["kind"] in ("lift", "overload") for r in groups[k])):
        g = groups[key]
        c = collections.Counter(r["kind"] for r in g)
        mean = lambda f: sum(r[f] for r in g) / len(g)
        print(f"{key[:28]:28s} {len(g):3d} " + " ".join(f"{c.get(k, 0):10d}" for k in kinds)
              + f" {c.get('lift', 0) + c.get('overload', 0):7d} {sum(r['success'] for r in g):5d} {mean('carry_legs'):6.2f}"
              f" {mean('cycles'):6.1f} {mean('bound_balanced_s'):7.2f} {mean('grip_snaps'):5.1f}")


if __name__ == "__main__":
    main()
