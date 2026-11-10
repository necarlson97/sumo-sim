"""Climb the curriculum: train each stage from the previous stage's best policy,
rehearsing earlier stages, and only promote once an evaluation gate passes.

  python scripts/ladder.py                     # resume from the first unfinished rung
  python scripts/ladder.py --from walk_forward # start (or restart) at a given rung
  python scripts/ladder.py --only stand_perturbed
  python scripts/ladder.py --eval shikiri_rise # just run that rung's gate

Each rung trains in chunks of `chunk` steps (continuing from its own latest.zip)
until its gate passes or `max_steps` is used up. A passed rung writes
runs/<stage>/PASSED (with the eval numbers), so re-running skips it.
Logs: runs/<stage>.log, summary: runs/ladder.log.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
PY = sys.executable

# explore_log_std: when the rung starts from the previous rung's policy, raise its
#       action noise to at least this log-std (a converged stand policy barely explores)
# ent_coef: PPO entropy bonus for every chunk of the rung
# gate: success = fraction of eval episodes counted as a success (see `success`)
#       metric = optional (info key, minimum mean) on top of that
LADDER = [
    dict(stage="stand", init=None, rehearse=[], chunk=2e6, max_steps=10e6, gate=0.9),
    dict(stage="shikiri_rise", rehearse=["stand"], chunk=3e6, max_steps=20e6, gate=0.8),
    dict(stage="stand_perturbed", rehearse=["shikiri_rise", "stand"], chunk=4e6, max_steps=25e6, gate=0.7),
    dict(stage="walk_forward", rehearse=["stand_perturbed", "shikiri_rise"], chunk=5e6, max_steps=40e6,
         gate=0.7, metric=("track", 0.5), explore_log_std=-0.9, ent_coef=0.002),
    dict(stage="walk_backward", rehearse=["stand_perturbed", "shikiri_rise"], chunk=4e6, max_steps=25e6,
         gate=0.7, metric=("track", 0.5), ent_coef=0.002),   # forward walking is mixed into the stage itself
    dict(stage="strafe", rehearse=["walk_forward", "walk_backward", "stand_perturbed"], chunk=4e6,
         max_steps=25e6, gate=0.7, metric=("track", 0.5)),
    dict(stage="walk_perturbed", rehearse=["strafe", "walk_forward", "walk_backward", "stand_perturbed"],
         chunk=5e6, max_steps=30e6, gate=0.6, metric=("track", 0.4)),
    dict(stage="goto_facing", rehearse=["strafe", "walk_forward", "stand_perturbed"], chunk=5e6,
         max_steps=30e6, gate=0.7, metric=("goal_dist", -0.3)),
    dict(stage="goto_gaze", rehearse=["goto_facing", "stand_perturbed"], chunk=5e6, max_steps=30e6,
         gate=0.7, metric=("goal_dist", -0.3)),
    dict(stage="box_push_over", rehearse=["goto_facing", "stand_perturbed"], chunk=5e6, max_steps=30e6,
         gate=0.6),
    dict(stage="box_pull_over", rehearse=["box_push_over", "stand_perturbed"], chunk=5e6, max_steps=30e6,
         gate=0.5),
    dict(stage="box_mixed", rehearse=["goto_facing", "stand_perturbed", "shikiri_rise"], chunk=5e6,
         max_steps=40e6, gate=0.5),
    dict(stage="static_opponent", rehearse=["box_mixed", "stand_perturbed"], chunk=5e6, max_steps=40e6,
         gate=0.5, opponent="stand_perturbed"),
    dict(stage="sumo", rehearse=["static_opponent", "stand_perturbed"], chunk=10e6, max_steps=100e6,
         gate=None, self_play=True),
]
BY_STAGE = {r["stage"]: r for r in LADDER}


def log(msg: str):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}"
    print(line, flush=True)
    with open(os.path.join(ROOT, "runs", "ladder.log"), "a") as f:
        f.write(line + "\n")


def run_name(stage):
    return f"{WRESTLER}_{stage}" if WRESTLER else stage


def run_dir(stage):
    return os.path.join(ROOT, "runs", run_name(stage))


def best_of(stage):
    p = os.path.join(run_dir(stage), "best.zip")
    return p if os.path.exists(p) else None


def success(stage: str, term: bool, trunc: bool, info: dict) -> bool:
    if stage in ("static_opponent", "sumo"):
        return bool(info.get("win"))
    if stage.startswith("box_"):
        return term and not info.get("fell") and not info.get("out")
    return trunc and not term          # survived to the time limit


WRESTLER: str | None = None     # body to climb with ('median' or a roster id); None = default body


def evaluate(stage: str, model: str, episodes: int = 20, opponent: str | None = None) -> dict:
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    pol = FrozenPolicy(model)
    kw = {"opponent_path": opponent} if opponent else {}
    athletes = None
    if WRESTLER:
        from sumo import roster
        athletes = [roster.resolve_athlete(WRESTLER)]
    env = SumoEnv(stage, stage_kwargs=kw, athletes=athletes)
    if hasattr(env.stage, "full_shikiri_prob"):
        env.stage.full_shikiri_prob = 1.0      # judge the real task, not the eased starts
    if hasattr(env.stage, "start_mix"):
        env.stage.start_mix = (1.0, 0.0, 0.0)  # walks are judged from a standstill
    if hasattr(env.stage, "mode_mix"):
        env.stage.mode_mix = {next(iter(env.stage.mode_mix)): 1.0}   # judge the stage's own mode alone
    wins, metrics = 0, {}
    for ep in range(episodes):
        obs, _ = env.reset(seed=10_000 + ep)
        vals = {}
        while True:
            obs, r, term, trunc, info = env.step(pol(obs))
            for k, v in info.items():
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    vals.setdefault(k, []).append(v)
            if term or trunc:
                break
        wins += success(stage, term, trunc, info)
        for k, v in vals.items():
            metrics.setdefault(k, []).append(float(np.mean(v)))
    return {"success": wins / episodes, **{k: float(np.mean(v)) for k, v in metrics.items()}}


def gate_ok(rung, res) -> bool:
    if rung.get("gate") is None:
        return False
    ok = res["success"] >= rung["gate"]
    if "metric" in rung:
        key, thr = rung["metric"]
        val = res.get(key)
        if val is None:
            return False
        ok &= (val >= thr) if thr >= 0 else (val <= -thr)   # negative threshold = "at most"
    return ok


def train_chunk(rung, steps: float, init: str, fresh: bool = False):
    st = rung["stage"]
    cmd = [PY, os.path.join(ROOT, "scripts", "train.py"), "--stage", st, "--run-name", run_name(st),
           "--steps", str(int(steps)), "--init", init]
    reh = [r for r in rung.get("rehearse", []) if best_of(r)]
    if reh:
        cmd += ["--rehearse", ",".join(reh)]
    if rung.get("opponent"):
        opp = best_of(rung["opponent"])
        if opp:
            cmd += ["--opponent", opp]
    if rung.get("self_play"):
        cmd += ["--self-play"]
    if fresh and rung.get("explore_log_std") is not None:
        cmd += ["--min-log-std", str(rung["explore_log_std"])]
    if rung.get("ent_coef"):
        cmd += ["--ent-coef", str(rung["ent_coef"])]
    cmd += ADDITIONAL_ARGS
    log(f"train {st}: {' '.join(cmd[2:])}")
    with open(os.path.join(ROOT, "runs", f"{run_name(st)}.log"), "a") as f:
        subprocess.run(cmd, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT, check=True)


def climb(rung, prev_best: str | None):
    st = rung["stage"]
    passed = os.path.join(run_dir(st), "PASSED")
    if os.path.exists(passed):
        log(f"{st}: already passed, skipping")
        return
    used = 0.0
    opp = best_of(rung["opponent"]) if rung.get("opponent") else None
    if best_of(st):      # already has a policy (earlier run): maybe it's good enough
        res = evaluate(st, best_of(st), opponent=opp)
        log(f"{st}: existing policy eval {json.dumps({k: round(v, 3) for k, v in res.items()})}")
        if gate_ok(rung, res):
            with open(passed, "w") as f:
                json.dump({"steps": "pre-existing", **res}, f, indent=1)
            log(f"{st}: PASSED")
            return
    while used < rung["max_steps"]:
        latest = os.path.join(run_dir(st), "latest.zip")
        fresh = not os.path.exists(latest)
        init = prev_best if fresh else latest
        if init is None:
            raise SystemExit(f"{st}: nothing to start from (train the previous rung first)")
        train_chunk(rung, rung["chunk"], init, fresh)
        used += rung["chunk"]
        opp = best_of(rung["opponent"]) if rung.get("opponent") else None
        res = evaluate(st, best_of(st) or latest, opponent=opp)
        log(f"{st}: after {used / 1e6:.0f}M steps eval {json.dumps({k: round(v, 3) for k, v in res.items()})}")
        if gate_ok(rung, res):
            with open(passed, "w") as f:
                json.dump({"steps": used, **res}, f, indent=1)
            log(f"{st}: PASSED")
            return
    log(f"{st}: gate not reached within {rung['max_steps'] / 1e6:.0f}M steps -- stopping for a human look")
    raise SystemExit(1)


ADDITIONAL_ARGS: list[str] = []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="start", default=None, help="first rung to (re)train")
    ap.add_argument("--only", default=None, help="train just this rung")
    ap.add_argument("--eval", default=None, help="evaluate this rung's best.zip and exit")
    ap.add_argument("--wrestler", default=None,
                    help="climb with this body ('median' or a roster id); runs go to runs/<wrestler>_<stage>")
    ap.add_argument("--seed-from", default=None,
                    help="if this wrestler has no policy for the first rung yet, start from runs/<stage>/best.zip of "
                         "this other body ('default' = the untagged default-body ladder)")
    ap.add_argument("--n-envs", default="12")
    ap.add_argument("--torch-threads", default="4")
    args = ap.parse_args()
    global WRESTLER
    WRESTLER = args.wrestler
    ADDITIONAL_ARGS.extend(["--n-envs", args.n_envs, "--torch-threads", args.torch_threads])
    if WRESTLER:
        ADDITIONAL_ARGS.extend(["--wrestler", WRESTLER])
    os.makedirs(os.path.join(ROOT, "runs"), exist_ok=True)

    if args.eval:
        rung = BY_STAGE[args.eval]
        opp = best_of(rung["opponent"]) if rung.get("opponent") else None
        res = evaluate(args.eval, best_of(args.eval), opponent=opp)
        print(json.dumps(res, indent=1), "\ngate passed:", gate_ok(rung, res))
        return

    names = [r["stage"] for r in LADDER]
    first = names.index(args.only or args.start) if (args.only or args.start) else 0
    last = first + 1 if args.only else len(names)
    if args.start and not args.only:   # restarting at a rung re-opens it and everything above
        for n in names[first:]:
            p = os.path.join(run_dir(n), "PASSED")
            if os.path.exists(p):
                os.remove(p)
    for i in range(first, last):
        prev = None
        for j in range(i - 1, -1, -1):        # nearest earlier rung with a policy
            prev = best_of(names[j])
            if prev:
                break
        if prev is None and args.seed_from:   # a new body can start from another body's ladder
            src = names[i - 1] if i > 0 else names[i]
            d = src if args.seed_from == "default" else f"{args.seed_from}_{src}"
            p = os.path.join(ROOT, "runs", d, "best.zip")
            prev = p if os.path.exists(p) else None
        climb(LADDER[i], prev)


if __name__ == "__main__":
    main()
