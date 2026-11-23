"""Run a trained policy: print episode stats, record a Godot replay, or watch live.

  python scripts/watch.py --model runs/stand/best.zip --stage stand --episodes 3
  python scripts/watch.py --model runs/stand/best.zip --replay replays/stand.json
  python scripts/watch.py --model runs/stand/best.zip --viewer      # MuJoCo viewer window
  python scripts/watch.py --stage stand --zero                      # no policy: action 0
"""
from __future__ import annotations

import argparse
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sumo import roster  # noqa: E402
from sumo.env import SumoEnv  # noqa: E402
from sumo.replay import export_replay  # noqa: E402
from sumo.stages import CURRICULUM  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=None)
    ap.add_argument("--stage", default="stand", choices=CURRICULUM)
    ap.add_argument("--episodes", type=int, default=1)
    ap.add_argument("--replay", default=None, help="write Godot replay JSON of the first episode")
    ap.add_argument("--viewer", action="store_true", help="live MuJoCo viewer (needs a display)")
    ap.add_argument("--zero", action="store_true", help="ignore --model, send action 0")
    ap.add_argument("--opponent", default=None)
    ap.add_argument("--wrestler", default=None, help="'median' or a wrestler id (default body otherwise)")
    ap.add_argument("--opponent-wrestler", default=None, help="'median' or a wrestler id for wrestler B")
    ap.add_argument("--seed", type=int, default=123)
    args = ap.parse_args()

    policy = None
    if args.model and not args.zero:
        from sumo.opponent import FrozenPolicy
        policy = FrozenPolicy(args.model)
    kw = {"opponent_path": os.path.abspath(args.opponent)} if args.opponent else {}
    athletes = [roster.resolve_athlete(x) if x else None for x in (args.wrestler, args.opponent_wrestler)]
    env = SumoEnv(args.stage, stage_kwargs=kw, record=bool(args.replay), athletes=athletes)
    if hasattr(env.stage, "full_shikiri_prob"):
        env.stage.full_shikiri_prob = 1.0      # show the real task, not the eased starts

    viewer = None
    if args.viewer:
        import mujoco.viewer
        viewer = mujoco.viewer.launch_passive(env.model, env.data)

    for ep in range(args.episodes):
        obs, _ = env.reset(seed=args.seed + ep)
        ret, steps, info = 0.0, 0, {}
        values = [policy.value(obs)] if policy else None
        while True:
            a = env.drive(0, policy, obs) if policy else np.zeros(env.action_space.shape)
            obs, r, term, trunc, info = env.step(a)
            if values is not None:
                values.append(policy.value(obs))
            ret += r
            steps += 1
            if viewer is not None:
                viewer.sync()
                time.sleep(env.dt)
                if not viewer.is_running():
                    return
            if term or trunc:
                break
        print(f"episode {ep}: return {ret:.1f}, {steps} steps ({steps * env.dt:.1f} s), "
              f"{'terminated' if term else 'time limit'} {info}  body stamina {env.me.muscles.body_stamina:.2f}")
        if env.me.hits:
            print("  hits taken (region, peak N, stamina drained):", [(r, round(f), round(s, 3)) for r, f, s in env.me.hits])
        if args.replay and ep == 0:
            os.makedirs(os.path.dirname(args.replay) or ".", exist_ok=True)
            meta = {"stage": args.stage, "model": args.model, "return": round(ret, 1)}
            if policy:
                from sumo.train_info import summarize
                meta["training"] = summarize(args.model, args.stage)
            export_replay(env, env.frames, args.replay, meta, values=values)
            print(f"wrote {args.replay} ({len(env.frames)} frames)")


if __name__ == "__main__":
    main()
