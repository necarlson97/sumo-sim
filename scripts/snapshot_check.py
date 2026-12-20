"""Check SumoEnv.snapshot() / restore() (sumo/snapshot.py) are bit-exact: an episode
restored to a moment and carried on gives the same observations, rewards, endings and
replay, to the bit, as the run that never stopped.

Per case: run a seeded episode, snapshotting at --at seconds, to --until seconds (or its
end), logging every step; then muddle the env (a reset on another seed and some steps,
which also rewinds a stage's model constants) and restore, carry on to the same point and
compare; then restore the same snapshot again and compare once more (a snapshot is
reusable, for branching). A plain re-run from reset checks the episode is deterministic at
all, and that taking a snapshot doesn't disturb it.

Cases: `sumo` (a two-wrestler bout on the sumo stage, both sides driven by --policy,
recording, joint loads tracked, as bout.run_bout runs them), `recover` (the recover
stage, at full hand-hold so its lowered gravity is in play, driven by --recover-policy), `drills` (helped pull) and `belt` (drills_advanced belt at full hand-hold: the sticky belt), `lift` (drills_advanced lift at full hand-hold: the close start, sticky belt and lift assist). `lift_legs`: lift's clinch against the statue with its legs on (`lift_legs`, from the start), weighing 0.7 of itself (`lift_b_weight`).

    .venv\\Scripts\\python.exe scripts\\snapshot_check.py [--cases sumo,recover,drills,dodge,lift,lift_legs,ramp,running,lunge,carry,choreo_shiko,choreo_random] [--at 0.6] [--until 8.0] [--seed 4]

Exits 1 on any difference.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from sumo import run_dirs  # noqa: E402
from sumo.env import SumoEnv  # noqa: E402
from sumo.opponent import FrozenPolicy  # noqa: E402
from sumo.replay import build_replay  # noqa: E402

RUNS = os.path.join(ROOT, "runs")


def _default(o):
    return o.tolist() if hasattr(o, "tolist") else str(o)


def replay_json(env) -> str:
    return json.dumps(build_replay(env, env.frames, {}, props=()), sort_keys=True, default=_default)


def run_to(env, obs, policy, until: float, log: list):
    """Step `env` with `policy` until env.t reaches `until` or the episode ends."""
    done = False
    while env.t < until - 1e-9 and not done:
        obs, r, term, trunc, info = env.step(env.drive(0, policy, obs))
        done = term or trunc
        log.append((obs.copy(), r, term, trunc, json.dumps(info, sort_keys=True, default=_default)))
    return obs, done


def diff(a: list, b: list) -> str | None:
    if len(a) != len(b):
        return f"{len(a)} steps vs {len(b)}"
    for i, (x, y) in enumerate(zip(a, b)):
        if not np.array_equal(x[0], y[0]):
            return f"step {i}: observation differs (max |d| {np.abs(x[0] - y[0]).max():.3g})"
        if x[1:] != y[1:]:
            return f"step {i}: {x[1:]} vs {y[1:]}"
    return None


def make(case: str, args):
    if case == "sumo":
        env = SumoEnv("sumo", record=True)
        env.track_joints = True
        pol = FrozenPolicy(args.policy)
        env.stages[0]._policy = pol
        return env, pol
    if case == "drills":             # helped pull: the arm help, leg hint and imitation targets
        env = SumoEnv("drills_simple", record=True)
        env.set_dials({"hand_hold": 1.0})
        env.stage.set_goal("pull")
        return env, FrozenPolicy(args.policy)
    if case == "dodge":              # drills_advanced dodge, helped, no hand-hold: the runner (B on HUMAN) and the strafe cue
        env = SumoEnv("drills_advanced", record=True)
        env.set_dials({"hand_hold": 0.0})
        env.stage.set_goal("dodge")
        env.stage.dodge_strafe, env.stage.force_helped = 0.35, True
        return env, FrozenPolicy(args.policy)
    if case == "lift":               # drills_advanced lift's clinch against the braced statue: hands latched at the start
        env = SumoEnv("drills_advanced", record=True)
        env.set_dials({"hand_hold": 0.0, "lift_apart": 0.0, "lift_b": 0.0})
        env.stage.set_goal("lift")
        env.stage.force_helped = False
        return env, FrozenPolicy(args.policy)
    if case == "lift_legs":          # lift's clinch against the statue with its legs on (DrillsAll.lift_legs): the dummy's legs, catches
        env = SumoEnv("drills_advanced", record=True)
        env.set_dials({"hand_hold": 0.0, "lift_apart": 0.0, "lift_b": 0.0, "lift_legs": 1.0})
        env.stage.set_goal("lift")
        env.stage.force_helped = False
        env.stage.lift_legs_from = "start"
        env.stage.lift_b_weight = 0.7       # (and lighter: DrillsAll.lift_b_weight)
        return env, FrozenPolicy(args.policy)
    if case == "belt":               # drills_advanced belt at full hand-hold: the sticky belt (Wrestler.grip_snap)
        env = SumoEnv("drills_advanced", record=True)
        env.set_dials({"hand_hold": 1.0})
        env.stage.set_goal("belt")
        return env, FrozenPolicy(args.policy)
    if case == "pull_still":         # drills_advanced pull_still, helped at full hand-hold: the yank (on its beat) and the pull assist
        env = SumoEnv("drills_advanced", record=True)
        env.set_dials({"hand_hold": 1.0})
        env.stage.set_goal("pull_still")
        env.stage.force_helped = True
        return env, FrozenPolicy(args.policy)
    if case == "lift":               # drills_advanced lift at full hand-hold: the close start, sticky belt, lift assist
        env = SumoEnv("drills_advanced", record=True)
        env.set_dials({"hand_hold": 1.0})
        env.stage.set_goal("lift")
        return env, FrozenPolicy(args.policy)
    if case == "ramp":               # run's ramp episode (stages.Run): the asked speed rising, then held
        env = SumoEnv("run", record=True)
        env.set_dials({"speed": 0.6, "accel": 3.0})
        env.stage.force_type = "ramp"
        return env, FrozenPolicy(args.policy)
    if case == "running":            # run's running start (stages.Run, sumo/run_starts.py): mid-stride from tick 0
        env = SumoEnv("run", record=True)
        env.set_dials({"speed": 0.7})
        env.stage.force_type = "running"
        return env, FrozenPolicy(args.policy)
    if case == "lunge":              # run's lunge (stages.Run): ring start, braking curve, the launch's payback
        env = SumoEnv("run", record=True)
        env.set_dials({"speed": 0.6})
        env.stage.force_type = "lunge"
        return env, FrozenPolicy(args.policy)
    if case == "carry":              # carry (stages.Carry): the stone dummy (B's ranges locked, its tune copied), light, the edge goal, the release help, the jolts
        env = SumoEnv("carry", record=True)
        env.set_dials({"hand_hold": 1.0, "carry_weight": 0.0, "carry_goal": 1.0, "carry_jolt": 1.0})
        return env, FrozenPolicy(args.policy)
    if case.startswith("choreo"):     # choreo (the pose follower): choreo_shiko / choreo_random / choreo_ritual, half helped
        env = SumoEnv("choreo", record=True)
        env.set_dials({"hand_hold": 0.5, "lift": 0.5})
        env.stage.force_type = case.split("_", 1)[1] if "_" in case else "shiko"
        return env, FrozenPolicy(args.policy)
    env = SumoEnv("recover", record=True)
    env.set_dials({"hand_hold": 1.0})
    return env, FrozenPolicy(args.recover_policy)


def check(case: str, args) -> bool:
    env, pol = make(case, args)
    t0 = time.time()
    # the episode straight through, twice (deterministic at all?), the second snapshotting
    straight = []
    obs, _ = env.reset(seed=args.seed)
    run_to(env, obs, pol, args.until, straight)
    ref_replay = replay_json(env)
    ref = []
    obs, _ = env.reset(seed=args.seed)
    obs, done = run_to(env, obs, pol, args.at, ref)
    if done:
        print(f"{case}: the episode ended before --at {args.at} s; pick an earlier moment")
        return False
    snap, snap_obs, k = env.snapshot(), obs.copy(), len(ref)
    run_to(env, obs, pol, args.until, ref)
    ok = True
    for what, a, b in (("re-run", straight, ref), ("re-run replay", ref_replay, replay_json(env))):
        bad = diff(a, b) if isinstance(a, list) else (None if a == b else "replay JSON differs")
        if bad:
            print(f"{case}: {what} not deterministic ({'' if what.endswith('replay') else 'or snapshotting disturbed it: '}{bad})")
            ok = False
    if not ok:
        return False
    for attempt in ("restore", "restore again"):
        # muddle: another episode on another seed (a stage reset rewrites its state and
        # may change model constants; the logs restart)
        obs, _ = env.reset(seed=args.seed + 101)
        run_to(env, obs, pol, 0.5, [])
        env.restore(snap)
        obs = env.observe(0)
        if not np.array_equal(obs, snap_obs):
            print(f"{case}: {attempt}: the restored observation differs from the snapshot's")
            ok = False
            continue
        rest = []
        run_to(env, obs, pol, args.until, rest)
        bad = diff(ref[k:], rest)
        if bad is None and replay_json(env) != ref_replay:
            bad = "replay JSON differs"
        if bad:
            print(f"{case}: {attempt}: {bad}")
            ok = False
    end = ref[-1]
    print(f"{case}: {'ok' if ok else 'FAILED'}  (snapshot at {snap.t:.2f} s, {len(ref) - k} steps after it, "
          f"{'ended' if end[2] or end[3] else 'still going'} at {env.t:.2f} s; {time.time() - t0:.0f} s)")
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cases", default="sumo,recover")
    ap.add_argument("--at", type=float, default=0.6, help="snapshot here (s)")
    ap.add_argument("--until", type=float, default=8.0, help="compare to here (s) or the episode's end")
    ap.add_argument("--seed", type=int, default=4)
    ap.add_argument("--policy", default=os.path.join(run_dirs.path("median_drills_simple"), "best.zip"))
    ap.add_argument("--recover-policy", default=os.path.join(run_dirs.path("median_recover"), "best.zip"))
    args = ap.parse_args()
    try:
        from sumo.full_speed import lower_priority
        lower_priority()             # below a ladder's training
    except Exception:
        pass
    results = [check(c, args) for c in args.cases.split(",")]
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
