"""The Tag Tinkerer by hand (sumo/tinkerer.py; the ladder runs a round after each sumo chunk).

  python scripts/tinker.py --status                       # every tag's effects, estimate, walls
  python scripts/tinker.py --policy runs/median_sumo/best.zip [--rounds 3] [--bouts 600]
  python scripts/tinker.py --freeze ["why"]               # stop all rounds (traits fixed for honbasho)
  python scripts/tinker.py --unfreeze
  python scripts/tinker.py --forget                       # drop the stored bouts (keeps values)

Both sides of every bout are driven by --policy. Tags are saved after every round.
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sumo import tinkerer  # noqa: E402
from sumo.bout import BoutPool  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--policy", default=None)
    ap.add_argument("--rounds", type=int, default=1)
    ap.add_argument("--bouts", type=int, default=tinkerer.TinkerConfig.bouts)
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--freeze", nargs="?", const="", default=None, metavar="WHY")
    ap.add_argument("--unfreeze", action="store_true")
    ap.add_argument("--forget", action="store_true")
    args = ap.parse_args()

    if args.freeze is not None:
        print(tinkerer.set_frozen(True, args.freeze))
    if args.unfreeze:
        print(tinkerer.set_frozen(False))
    if args.forget:
        s = tinkerer.load_state()
        s["bouts"] = []
        tinkerer.save_state(s)
        print("forgot the stored bouts")
    if args.policy:
        cfg = tinkerer.TinkerConfig(bouts=args.bouts)
        with BoutPool(args.workers) as pool:
            for k in range(args.rounds):
                seed = None if args.seed is None else args.seed + k
                print("\n".join(tinkerer.run_round(args.policy, cfg, seed=seed, pool=pool)), flush=True)
    elif not (args.status or args.freeze is not None or args.unfreeze or args.forget):
        ap.error("nothing to do: --policy, --status, --freeze, --unfreeze or --forget")
    print(tinkerer.status_table())


if __name__ == "__main__":
    main()
