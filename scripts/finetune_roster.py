"""Fine-tune every rikishi from the median wrestler's sumo policy, one at a time,
so each learns to use their own body and tags. Records the result as the
wrestler's "policy" in data/wrestlers/<id>.json (used by honbasho.py).

  python scripts/finetune_roster.py --init runs/median_economy/best.zip --steps 3e6
  python scripts/finetune_roster.py --init ... --only black_otter,dead_mountain
  python scripts/finetune_roster.py --init ... --skip-done      # resume after a stop

Each run is `train.py --stage sumo --wrestler <id> --self-play
--opponent-wrestlers roster`, written to runs/wrestlers/<id>/.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sumo import roster  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--init", required=True, help="median wrestler's final policy (runs/median_economy/best.zip)")
    ap.add_argument("--steps", type=float, default=3e6)
    ap.add_argument("--n-envs", type=int, default=10)
    ap.add_argument("--only", default="", help="comma-separated wrestler ids")
    ap.add_argument("--skip-done", action="store_true", help="skip wrestlers that already have a policy")
    args = ap.parse_args()

    wrestlers = roster.load_wrestlers()
    ids = [w for w in args.only.split(",") if w] or list(wrestlers)
    train = os.path.join(os.path.dirname(__file__), "train.py")
    for i, wid in enumerate(ids):
        w = wrestlers[wid]
        if args.skip_done and w.get("policy") and os.path.exists(w["policy"]):
            continue
        run = f"wrestlers/{wid}"
        print(f"[{i + 1}/{len(ids)}] {w['shikona']}", flush=True)
        subprocess.run([sys.executable, train, "--stage", "sumo", "--wrestler", wid, "--init", args.init,
                        "--self-play", "--opponent-wrestlers", "roster", "--steps", str(args.steps),
                        "--n-envs", str(args.n_envs), "--run-name", run], check=True)
        w = roster.load_wrestlers()[wid]       # re-read: something else may have changed it
        best = os.path.join("runs", run, "best.zip")
        w["policy"] = best if os.path.exists(best) else os.path.join("runs", run, "latest.zip")
        roster.save("wrestlers", w)


if __name__ == "__main__":
    main()
