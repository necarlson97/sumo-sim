"""Tune tag bonuses with bouts between random tagged wrestlers until every tag is settled.

  python scripts/balance_tags.py --policy runs/median_sumo/best.zip
  python scripts/balance_tags.py --status                 # print the tag table and exit
  python scripts/balance_tags.py --reset-records          # forget results (keeps bonuses)

Both sides of every bout are driven by --policy (the untagged median wrestler's
policy). Tags are saved to data/tags/ after every round, so it can be stopped
and resumed at any time.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sumo import roster  # noqa: E402
from sumo.balance import BalanceConfig, plan_round, record, status_table, update  # noqa: E402
from sumo.bout import BoutPool  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--policy", default=None)
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--bouts-per-round", type=int, default=40)
    ap.add_argument("--max-rounds", type=int, default=1000)
    ap.add_argument("--min-bouts", type=int, default=BalanceConfig.min_bouts)
    ap.add_argument("--step", type=float, default=BalanceConfig.step)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--reset-records", action="store_true",
                    help="clear every tag's results and settled flag (bonuses are kept)")
    args = ap.parse_args()

    tags = roster.load_tags()
    if args.reset_records:
        for t in tags.values():
            t["balance"].update(settled=False, wins=0, losses=0, draws=0, recent="")
            roster.save("tags", t)
        print("cleared all tag records")
    if args.status or args.reset_records:
        print(status_table(tags))
        return
    if not args.policy:
        ap.error("--policy is required")
    policy = os.path.abspath(args.policy)
    cfg = BalanceConfig(min_bouts=args.min_bouts, step=args.step)
    rng = np.random.default_rng(args.seed)

    with BoutPool(args.workers) as pool:
        for rnd in range(args.max_rounds):
            specs = plan_round(rng, tags, cfg, args.bouts_per_round, policy)
            if not specs:
                print("every tag is settled")
                break
            t0 = time.time()
            draws = 0
            for res in pool.run(specs):
                e, w = res.meta["east_tags"], res.meta["west_tags"]
                if res.winner is None:
                    draws += 1
                    record(tags, e, "D", cfg)
                    record(tags, w, "D", cfg)
                else:
                    record(tags, e, "W" if res.winner == 0 else "L", cfg)
                    record(tags, w, "L" if res.winner == 0 else "W", cfg)
            for t in tags.values():
                msg = update(t, cfg)
                if msg:
                    print("  " + msg)
                roster.save("tags", t)
            n_set = sum(t["balance"]["settled"] for t in tags.values())
            print(f"round {rnd + 1}: {len(specs)} bouts ({draws} draws) in {time.time() - t0:.0f} s, "
                  f"{n_set}/{len(tags)} tags settled", flush=True)
    print(status_table(tags))


if __name__ == "__main__":
    main()
