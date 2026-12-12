"""Show or hand-set a run's difficulty without stopping training (sumo/difficulty.py, "Setting
it by hand").

    difficulty.py show [--run R]
    difficulty.py set TYPE D [--high-water H] [--run R]     TYPE an episode type, or * for all
    difficulty.py cancel [--run R]                          drop a request not yet taken

The run defaults to the ladder's current rung. `set` writes runs/<run>/difficulty_request.json;
the training chunk takes it at its next rollout (or the next chunk at its start), sets the type's
difficulty and high water (to D unless --high-water: the floor follows it down), and logs it to
difficulty_requests.jsonl.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sumo import difficulty as diff_mod, run_dirs  # noqa: E402
from sumo.runs import current_ladder_run  # noqa: E402


def show(run_dir: str):
    st = diff_mod.load(run_dir) or {}
    print(f"{run_dir}\n  rung: difficulty {st.get('difficulty')}  high water {st.get('high_water')}")
    for t, e in (st.get("types") or {}).items():
        floor = max(0.0, e.get("high_water", 0.0) - 0.2)
        print(f"  {t:<12} difficulty {e.get('difficulty'):<6}  high water {e.get('high_water'):<6}"
              f"  (floor ~{floor:.2f} at the ladder's backslide 0.2)")
    p = os.path.join(run_dir, diff_mod.REQUEST_FILE)
    if os.path.exists(p):
        with open(p) as f:
            print(f"  waiting request: {json.load(f)}")
    log = os.path.join(run_dir, diff_mod.REQUEST_LOG)
    if os.path.exists(log):
        with open(log) as f:
            last = f.readlines()[-3:]
        for ln in last:
            print(f"  applied: {ln.strip()}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("show", "set", "cancel"))
    ap.add_argument("type", nargs="?")
    ap.add_argument("difficulty", nargs="?", type=float)
    ap.add_argument("--high-water", type=float)
    ap.add_argument("--run", help="run name (default: the ladder's current rung)")
    args = ap.parse_args()
    run = args.run or current_ladder_run()
    if not run:
        sys.exit("no --run and no ladder run found")
    run_dir = run_dirs.path(run)
    if not os.path.isdir(run_dir):
        sys.exit(f"no run folder {run_dir}")
    if args.cmd == "show":
        show(run_dir)
    elif args.cmd == "cancel":
        p = os.path.join(run_dir, diff_mod.REQUEST_FILE)
        print("dropped" if os.path.exists(p) else "nothing waiting")
        if os.path.exists(p):
            os.remove(p)
    else:
        if args.type is None or args.difficulty is None:
            sys.exit("set needs TYPE and D")
        st = diff_mod.load(run_dir) or {}
        types = st.get("types") or {}
        if types and args.type != diff_mod.ALL and args.type not in types:
            sys.exit(f"no type {args.type!r} in {run}: {', '.join(types)}")
        want = {"difficulty": args.difficulty}
        if args.high_water is not None:
            want["high_water"] = args.high_water
        waiting = diff_mod.request(run_dir, {args.type: want})
        print(f"{run}: waiting for training to take {waiting}")


if __name__ == "__main__":
    main()
