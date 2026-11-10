"""Keep replays/live.json fresh with episodes from the newest policy, while
training runs. Pair it with the Godot viewer's live mode:

  .venv/bin/python scripts/live.py                       # follow the ladder's current rung
  gd-godot-engine-snapcraft --path godot_viewer -- --live

  .venv/bin/python scripts/live.py --run median_stand --which best
  .venv/bin/python scripts/live.py --which latest --interval 20

Which policy: by default the rung the ladder is training right now (last
"train ..." line in runs/ladder.log), otherwise the most recently updated run.
The policy reloads whenever its zip changes on disk (latest.zip: every 250k
training steps; best.zip: whenever training finds a better one).

Runs niced on one thread, recording an episode and then sleeping, so it takes
almost nothing away from training.
"""
from __future__ import annotations

import argparse
import glob
import os
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from sumo.stages import CURRICULUM  # noqa: E402

RUNS = os.path.join(ROOT, "runs")


def parse_run(run: str) -> tuple[str | None, str]:
    """'median_shikiri_rise' -> ('median', 'shikiri_rise'); 'stand' -> (None, 'stand')."""
    for st in sorted(CURRICULUM, key=len, reverse=True):
        if run == st:
            return None, st
        if run.endswith("_" + st):
            return run[: -len(st) - 1], st
    raise ValueError(f"can't tell which stage run '{run}' is")


def current_ladder_run() -> str | None:
    path = os.path.join(RUNS, "ladder.log")
    if not os.path.exists(path):
        return None
    for line in reversed(open(path).read().splitlines()):
        if "--run-name" in line:
            return line.split("--run-name", 1)[1].split()[0]
    return None


def newest_run(which: str) -> str | None:
    zips = glob.glob(os.path.join(RUNS, "*", f"{which}.zip"))
    zips = [z for z in zips if parse_ok(os.path.basename(os.path.dirname(z)))]
    return os.path.basename(os.path.dirname(max(zips, key=os.path.getmtime))) if zips else None


def parse_ok(run: str) -> bool:
    try:
        parse_run(run)
        return True
    except ValueError:
        return False


def lower_priority() -> None:
    """Run below normal priority so training keeps the CPU (best effort, any OS)."""
    try:
        if hasattr(os, "nice"):
            os.nice(10)
        elif sys.platform == "win32":
            import ctypes
            from ctypes import wintypes
            BELOW_NORMAL_PRIORITY_CLASS = 0x4000
            k32 = ctypes.windll.kernel32
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            k32.SetPriorityClass.argtypes = (wintypes.HANDLE, wintypes.DWORD)
            k32.SetPriorityClass(k32.GetCurrentProcess(), BELOW_NORMAL_PRIORITY_CLASS)
    except (OSError, AttributeError):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default=None, help="run folder to follow (default: ladder's current rung, else newest)")
    ap.add_argument("--which", default="best", choices=["best", "latest"])
    ap.add_argument("--out", default=os.path.join(ROOT, "replays", "live.json"))
    ap.add_argument("--interval", type=float, default=None,
                    help="seconds between episodes (default: the episode's own length, i.e. real time)")
    args = ap.parse_args()

    lower_priority()
    import torch
    torch.set_num_threads(1)
    import numpy as np
    from sumo import roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    from sumo.replay import export_replay
    from sumo.train_info import summarize
    import ladder

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    loaded = (None, None)          # (zip path, mtime)
    policy = env = None
    training = {}
    env_key = None
    episode = 0
    while True:
        run = args.run or current_ladder_run() or newest_run(args.which)
        zp = os.path.join(RUNS, run, f"{args.which}.zip") if run else None
        if not zp or not os.path.exists(zp):
            print(f"waiting for {zp or 'a run'} ...", flush=True)
            time.sleep(10)
            continue
        mtime = os.path.getmtime(zp)
        if loaded != (zp, mtime):
            try:
                policy = FrozenPolicy(zp)
            except Exception as e:          # caught mid-save: try again shortly
                print(f"couldn't load {zp} yet ({e.__class__.__name__}), retrying", flush=True)
                time.sleep(5)
                continue
            loaded = (zp, mtime)
            try:
                training = summarize(zp, parse_run(run)[1])
            except Exception as e:          # the card is a nicety; never stop the replays for it
                print(f"no training summary ({e.__class__.__name__}: {e})", flush=True)
                training = {}
            print(f"{time.strftime('%H:%M:%S')}  loaded {os.path.relpath(zp, ROOT)} "
                  f"(saved {time.strftime('%H:%M:%S', time.localtime(mtime))})", flush=True)

        wrestler, stage = parse_run(run)
        if env_key != (wrestler, stage):
            kw = {}
            rung = ladder.BY_STAGE.get(stage, {})
            if rung.get("opponent"):
                ladder.WRESTLER = wrestler
                opp = ladder.best_of(rung["opponent"])
                if opp:
                    kw["opponent_path"] = opp
            athletes = [roster.resolve_athlete(wrestler)] if wrestler else None
            env = SumoEnv(stage, stage_kwargs=kw, record=True, athletes=athletes)
            if hasattr(env.stage, "full_shikiri_prob"):
                env.stage.full_shikiri_prob = 1.0      # show the real task
            env_key = (wrestler, stage)

        obs, _ = env.reset(seed=int(time.time()) % 100_000)
        ret = 0.0
        values = [policy.value(obs)]
        while True:
            obs, r, term, trunc, info = env.step(policy(obs))
            values.append(policy.value(obs))
            ret += r
            if term or trunc:
                break
        episode += 1
        meta = {"stage": stage, "model": os.path.relpath(zp, ROOT), "live": True, "episode": episode,
                "policy_saved": time.strftime("%H:%M:%S", time.localtime(mtime)),
                "result": "fell" if info.get("fell") else ("time limit" if trunc else "ended"),
                "return": round(ret, 1), "training": training}
        tmp = args.out + ".tmp"
        export_replay(env, env.frames, tmp, meta, values=values)
        os.replace(tmp, args.out)               # atomic: the viewer never sees half a file
        print(f"{time.strftime('%H:%M:%S')}  episode {episode}: {stage} {env.t:.1f}s {meta['result']}, "
              f"return {ret:.0f}", flush=True)
        time.sleep(args.interval if args.interval is not None else max(env.t, 2.0))


if __name__ == "__main__":
    main()
