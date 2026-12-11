"""A sumo bout played on past its decision with other policies at the helm
(sumo/continuation.py), written as one replay: both fight with --policy until the
stage calls the bout, then the loser (and with --winner-then the winner) is handed to
--then under the Stand role (stand still, hips toward --height), for --after s.

    .venv\\Scripts\\python.exe scripts\\continue_bout.py [--seed 2] [--after 4] [--then PATH|fight] [--winner-then PATH|fight]
        [--out runs\\continue\\bout_<seed>.json] [--check]

--check tests the machinery instead (exits 1 on a difference): a Bout that never hands
over records the same replay, to the bit, as the stage driving B (bout.run_bout's loop)
up to the decision; and continuations branched off a snapshot at the decision repeat
exactly (recover, then fight, then recover again: the first and last agree).
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from sumo.continuation import Bout, Driver, Stand  # noqa: E402
from sumo.env import SumoEnv  # noqa: E402
from sumo.opponent import FrozenPolicy  # noqa: E402
from sumo.replay import build_replay  # noqa: E402

RUNS = os.path.join(ROOT, "runs")
from sumo import run_dirs  # noqa: E402
FIGHT = os.path.join(run_dirs.path("median_drills_simple"), "best.zip")
RECOVER = os.path.join(run_dirs.path("median_recover"), "best.zip")


def _default(o):
    return o.tolist() if hasattr(o, "tolist") else str(o)


def new_env():
    env = SumoEnv("sumo", record=True)
    env.track_joints = True       # (as bout.run_bout)
    return env


def driver(spec: str, fight: Driver, height: float) -> Driver:
    if spec == "fight":
        return fight
    name = os.path.basename(os.path.dirname(spec)) or os.path.basename(spec)
    return Driver(f"{name} (stand)", FrozenPolicy(spec), Stand(height=height))


def play(env, fight: Driver, then: Driver | None, winner_then: Driver | None, seed: int, after: float,
         snap_at_decision: bool = False):
    obs, _ = env.reset(seed=seed)
    bout = Bout(env, fight, fight, after=after, obs=obs)
    snap = None
    while not bout.done:
        bout.step()
        if bout.decided_now:
            if snap_at_decision:
                snap = bout.snapshot()
            if bout.winner is not None:
                if then is not None:
                    bout.hand_over(1 - bout.winner, then, "lost")
                if winner_then is not None:
                    bout.hand_over(bout.winner, winner_then, "won")
            elif then is not None:            # both down at once: both handed over
                bout.hand_over(0, then, "both down")
                bout.hand_over(1, then, "both down")
    bout.end()
    return bout, snap


def replay_of(env, bout, note: str) -> dict:
    return build_replay(env, env.frames, {"winner": bout.winner, "note": note, **bout.meta()}, props=())


def as_json(data) -> str:
    return json.dumps(data, sort_keys=True, default=_default)


def check(args) -> bool:
    ok = True
    fight_pol = FrozenPolicy(args.policy)
    fight = Driver("fight", fight_pol)
    then = Driver("recover (stand)", FrozenPolicy(args.then if args.then != "fight" else RECOVER),
                  Stand(height=args.height))
    # 1. no hand-overs: the same as the stage driving B, up to the decision
    env = new_env()
    env.stages[0]._policy = fight_pol
    obs, _ = env.reset(seed=args.seed)
    while True:
        obs, _, term, trunc, _ = env.step(env.drive(0, fight_pol, obs))
        if term or trunc:
            break
    plain = env.frames[:]
    plain_t = env.rec_t
    bout, _ = play(env, fight, None, None, args.seed, args.after)
    n = len(plain)
    same = len(env.frames) >= n and all((a == b).all() for a, b in zip(plain, env.frames[:n]))
    print(f"no hand-over vs the stage driving B: {'ok' if same else 'DIFFERENT'} "
          f"(decided at {plain_t:.2f} s, played on to {env.rec_t:.2f} s)")
    ok &= same
    # 2. branches off the decision repeat
    env = new_env()
    bout, snap = play(env, fight, then, then, args.seed, args.after, snap_at_decision=True)
    first = as_json(replay_of(env, bout, ""))
    results = []
    for cont in (fight, then):
        bout.restore(snap)
        for side in (0, 1):
            bout.hand_over(side, cont, "branch")
        while not bout.done:
            bout.step()
        bout.end()
        results.append(as_json(replay_of(env, bout, "")))
    if snap is None:
        print("branches: the bout was never decided; pick another --seed")
        return False
    # the first run handed over in the same step as the snapshot; the branch
    # restores and hands over: same segments but the "why"s differ, so compare frames
    strip = lambda s: {k: v for k, v in json.loads(s).items() if k != "meta"}   # noqa: E731
    rep = strip(first) == strip(results[1])
    diff = strip(first) != strip(results[0])
    print(f"branch repeats (recover, restore, recover): {'ok' if rep else 'DIFFERENT'}; "
          f"the fight branch differs from it: {'yes' if diff else 'NO (suspicious)'}")
    ok &= rep and diff
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=2)
    ap.add_argument("--policy", default=FIGHT, help="both fight with this")
    ap.add_argument("--then", default=RECOVER, help="the loser's driver after the decision (a .zip, or 'fight')")
    ap.add_argument("--winner-then", default=None, help="the winner's, if not fight on (a .zip, or 'fight')")
    ap.add_argument("--height", type=float, default=0.9, help="Stand's asked-for hip height (x standing)")
    ap.add_argument("--after", type=float, default=4.0, help="s played on past the decision")
    ap.add_argument("--out", default=None)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    try:
        from sumo.full_speed import lower_priority
        lower_priority()
    except Exception:
        pass
    if args.check:
        sys.exit(0 if check(args) else 1)
    fight = Driver("fight", FrozenPolicy(args.policy))
    then = driver(args.then, fight, args.height)
    winner_then = driver(args.winner_then, fight, args.height) if args.winner_then else None
    env = new_env()
    bout, _ = play(env, fight, then, winner_then, args.seed, args.after)
    from sumo.measure import measure, write_with_head
    out = args.out or os.path.join(RUNS, "continue", f"bout_{args.seed}.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    data = replay_of(env, bout, f"seed {args.seed}: " + "; ".join(
        f"{s['t0']:.2f} s {s['why']}: {s['east']} / {s['west']}" for s in bout.segments))
    write_with_head(data, out, measure(data))
    print(f"{out}  (winner {bout.winner}, result at {env.result['t']:.2f} s, ends {env.rec_t:.2f} s)")
    for s in bout.segments:
        print(f"  {s['t0']:6.2f} .. {s['t1']:6.2f}  {s['why']:<10} east {s['east']}, west {s['west']}")


if __name__ == "__main__":
    main()
