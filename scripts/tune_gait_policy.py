"""Tune the jog (GaitParams *_jog and the stride sizing) with a trained policy in the loop.

tune_gait.py scores the gait on its own (walk_lab, no policy). On the human-goal body (sumo/human.py
at 1.0) that no longer stands: passive damping, the PD gains and the damping ratio each alone drop
walk_lab's scripted runs from 3/27 to 0/27 (2026-12-03), since the body now holds together only under
the policy's active control. So here every candidate gait drives the frozen policy's episodes of the
run rung, as training runs them (probe.py's setup: the ladder's dials, each type's own difficulty, the
rung's progress, the wrestler's body schedule), on fixed seeds, deterministic actions:

  per episode   success (the type's own rule) + its hold's mean hips speed / asked (clipped to 1.05;
                0 if it fell before the hold), so a near miss still counts
  per candidate the mean over types (ramp, stand, walking, shikiri, running by default) and seeds

CMA-ES (pycma) over JOG_SPACE (tune_gait.py's) normalised to [0, 1], from today's params with a small
step (--sigma, 0.08 of each range): the policy is co-adapted to today's gait, so far candidates are
judged unfairly (a better gait it hasn't learned can score worse), and training follows whatever wins.
Every episode is a task in one process pool (workers build the env and policy once), so a generation
runs at the pool's width. Below-normal priority: the ladder keeps the CPU.

    .venv\\Scripts\\python.exe scripts\\tune_gait_policy.py --name jog1 --gens 30 --seeds 8 --workers 6
    .venv\\Scripts\\python.exe scripts\\tune_gait_policy.py --name jog1 --validate --seeds 24 --seed0 1000
    .venv\\Scripts\\python.exe scripts\\tune_gait_policy.py --name jog1 --write    # into data/gait_params.json

NOISE: the episodes are deterministic (the same params and seeds score the same, whatever the pool's
width or order), but chaotic: today's params rebuilt from CMA's normalised coordinates (float rounding
only) scored 1.07 vs 1.33 on 4 episodes (2026-12-03). So every candidate's score carries seed-like noise
even on fixed seeds; use many episodes (--seeds 12 x 5 types: SE ~0.06) and --validate a winner on fresh
seeds before writing it.

Files in runs/gait_tune_policy/<name>/: log.txt, history.csv (every candidate), best.json (params,
score, the baseline's score on the same seeds). --validate scores the baseline and best.json's params on
other seeds (by type), to check the win isn't the tuning seeds'. --write merges best.json's params into
data/gait_params.json (a backup beside it first); every process reads that file at start, so the
ladder's next chunk trains on it.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path[:0] = [ROOT, os.path.dirname(os.path.abspath(__file__))]

import numpy as np  # noqa: E402

DEFAULT_MODEL = os.path.join(ROOT, "runs", "milestones", "median", "humanized", "policy.zip")
TYPES = ["ramp", "stand", "walking", "shikiri", "running"]
HOLD_CLIP = 1.05

_W = {}      # the worker's env, policy, setup


def _init_worker(model: str, wrestler: str, threads: int):
    os.environ["SUMO_WRESTLER"] = wrestler
    import torch
    torch.set_num_threads(threads)
    import sumo  # noqa: F401  (full speed)
    from live import lower_priority
    lower_priority()
    from sumo import difficulty as difficulty_mod, human, roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    from sumo.train_info import _num_timesteps
    import ladder
    ladder.WRESTLER = wrestler
    human.use_state(wrestler)
    rung = ladder.BY_STAGE["run"]
    env = SumoEnv("run", stage_kwargs={}, record=False, athletes=[roster.resolve_athlete(wrestler)])
    env.set_body_difficulty(ladder.body_difficulty(rung))
    d = {k: v for k, v in ladder.dials(rung).items() if k != "body"}
    env.set_dials(difficulty_mod.dial_values(d, ladder.rung_difficulty(rung)))
    per = (difficulty_mod.load(ladder.run_dir("run")) or {}).get("types")
    env.set_type_dials({t: dict(e.get("values", {})) for t, e in per.items()} if per else None)
    try:
        with open(os.path.join(os.path.dirname(model), "rung_start.txt")) as f:
            env.set_progress(max(0, _num_timesteps(model) - int(f.read().strip())))
    except (OSError, TypeError, ValueError):
        pass
    _W.update(env=env, policy=FrozenPolicy(model), difficulty_mod=difficulty_mod)


def _episode(job) -> tuple[float, bool, float]:
    """(score, success, hold) of one episode under gait params `p` (a dict of overrides)."""
    p, kind, seed = job
    from sumo import wrestler as wmod
    from sumo.gait import GaitParams
    gp = GaitParams.load()
    gp.update(**p)
    wmod._GAIT_PARAMS = gp              # (Wrestler builds its Gait from gait_params())
    env, policy = _W["env"], _W["policy"]
    for w in env.wrestlers:
        w.gait.p = gp
    env.stage.set_goal(kind)
    obs, _ = env.reset(seed=seed)
    for w in env.wrestlers:
        w.gait.p = gp
    info = {}
    while True:
        obs, r, term, trunc, info = env.step(env.drive(0, policy, obs))
        if term or trunc:
            break
    ok = bool(_W["difficulty_mod"].episode_success("run", term, trunc, info))
    st = env.stage
    hold = min(HOLD_CLIP, st.hold_sum / st.hold_n) if getattr(st, "hold_n", 0) else 0.0
    return float(ok) + hold, ok, hold


def score(pool, cands: list[dict], types, seeds) -> list[dict]:
    """Each candidate's mean score, success and hold, overall and by type."""
    jobs = [(c, t, s) for c in cands for t in types for s in seeds]
    res = list(pool.map(_episode, jobs, chunksize=1))
    out, n = [], len(types) * len(seeds)
    for i in range(len(cands)):
        r = res[i * n:(i + 1) * n]
        by = {t: float(np.mean([x[0] for x in r[j * len(seeds):(j + 1) * len(seeds)]])) for j, t in enumerate(types)}
        out.append({"score": float(np.mean([x[0] for x in r])), "success": float(np.mean([x[1] for x in r])),
                    "hold": float(np.mean([x[2] for x in r])), "by_type": by})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", required=True, help="runs/gait_tune_policy/<name>/")
    ap.add_argument("--model", default=DEFAULT_MODEL, help="the policy (its _vecnormalize.pkl and rung_start.txt beside it)")
    ap.add_argument("--wrestler", default="median")
    ap.add_argument("--types", default=",".join(TYPES))
    ap.add_argument("--seeds", type=int, default=8, help="seeds per type")
    ap.add_argument("--seed0", type=int, default=100)
    ap.add_argument("--gens", type=int, default=30)
    ap.add_argument("--popsize", type=int, default=0, help="0: pycma's default for the space")
    ap.add_argument("--sigma", type=float, default=0.08, help="CMA's first step, a share of each range")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--threads", type=int, default=1, help="torch threads per worker")
    ap.add_argument("--fixed", default="{}", help="JSON: params held at these values, out of the search")
    ap.add_argument("--validate", action="store_true", help="score the baseline and best.json on --seed0's seeds")
    ap.add_argument("--write", action="store_true", help="merge best.json into data/gait_params.json")
    a = ap.parse_args()

    from sumo.gait import PARAMS_PATH, GaitParams
    from tune_gait import JOG_SPACE
    out = os.path.join(ROOT, "runs", "gait_tune_policy", a.name)
    os.makedirs(out, exist_ok=True)
    best_path = os.path.join(out, "best.json")

    if a.write:
        best = json.load(open(best_path))
        with open(PARAMS_PATH) as f:
            cur = json.load(f)
        bak = PARAMS_PATH.replace(".json", f"_before_{a.name}.json")
        shutil.copy(PARAMS_PATH, bak)
        cur.setdefault("params", {}).update(best["params"])
        with open(PARAMS_PATH, "w") as f:
            json.dump(cur, f, indent=1)
        print(f"merged {len(best['params'])} params into {PARAMS_PATH} (backup {bak})")
        return

    fixed = json.loads(a.fixed)
    space = [(n, lo, hi) for n, lo, hi in JOG_SPACE if n not in fixed]
    base = GaitParams.load()
    x0 = np.array([float(np.clip((getattr(base, n) - lo) / (hi - lo), 0.0, 1.0)) for n, lo, hi in space])
    to_params = lambda x: {**fixed, **{n: float(lo + (hi - lo) * float(np.clip(v, 0.0, 1.0)))  # noqa: E731
                                        for (n, lo, hi), v in zip(space, x)}}
    types = a.types.split(",")
    seeds = list(range(a.seed0, a.seed0 + a.seeds))
    log = open(os.path.join(out, "log.txt"), "a")

    def say(s):
        print(s, flush=True)
        log.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + s + "\n")
        log.flush()

    with ProcessPoolExecutor(a.workers, initializer=_init_worker,
                             initargs=(os.path.abspath(a.model), a.wrestler, a.threads)) as pool:
        if a.validate:
            best = json.load(open(best_path))
            res = score(pool, [dict(fixed), best["params"]], types, seeds)
            for lab, r in zip(("baseline", "best"), res):
                say(f"validate {lab:8s} seeds {seeds[0]}..{seeds[-1]}: score {r['score']:.3f} success {r['success']:.3f} "
                    f"hold {r['hold']:.3f} | " + " ".join(f"{t} {v:.2f}" for t, v in r["by_type"].items()))
            return
        import cma
        t0 = time.time()
        b = score(pool, [dict(fixed)], types, seeds)[0]       # (today's exact values: see NOISE)
        say(f"start {a.name}: {a.model} types {types} seeds {seeds[0]}..{seeds[-1]}; baseline score {b['score']:.3f} "
            f"success {b['success']:.3f} hold {b['hold']:.3f} ({time.time() - t0:.0f}s) | "
            + " ".join(f"{t} {v:.2f}" for t, v in b["by_type"].items()))
        opts = {"bounds": [0.0, 1.0], "seed": 1, "verbose": -9}
        if a.popsize:
            opts["popsize"] = a.popsize
        es = cma.CMAEvolutionStrategy(x0, a.sigma, opts)
        best = {"score": b["score"], "params": dict(fixed), "baseline": b, "gen": 0}
        hist = open(os.path.join(out, "history.csv"), "a", newline="")
        hw = csv.writer(hist)
        if hist.tell() == 0:
            hw.writerow(["gen", "score", "success", "hold"] + [n for n, *_ in space])
        for g in range(1, a.gens + 1):
            t0 = time.time()
            xs = es.ask()
            cands = [to_params(x) for x in xs]
            res = score(pool, cands, types, seeds)
            es.tell(xs, [-r["score"] for r in res])
            for x, c, r in zip(xs, cands, res):
                hw.writerow([g, round(r["score"], 4), round(r["success"], 4), round(r["hold"], 4)]
                            + [round(c[n], 5) for n, *_ in space])
            hist.flush()
            i = int(np.argmax([r["score"] for r in res]))
            if res[i]["score"] > best["score"]:
                best = {"score": res[i]["score"], "params": cands[i], "result": res[i], "baseline": b, "gen": g}
                with open(best_path, "w") as f:
                    json.dump(best, f, indent=1)
            say(f"gen {g}: best {res[i]['score']:.3f} (success {res[i]['success']:.3f} hold {res[i]['hold']:.3f}) "
                f"mean {np.mean([r['score'] for r in res]):.3f}  overall best {best['score']:.3f} (gen {best['gen']}, "
                f"baseline {b['score']:.3f})  sigma {es.sigma:.3f}  {time.time() - t0:.0f}s")
            if es.stop():
                say(f"cma stopped: {es.stop()}")
                break
        if best["gen"]:
            diff = {n: (round(getattr(base, n), 4), round(v, 4)) for n, v in best["params"].items()
                    if abs(v - getattr(base, n)) > 1e-4}
            say(f"best (gen {best['gen']}) vs today's: " + ", ".join(f"{n} {o} -> {v}" for n, (o, v) in diff.items()))
        else:
            say("nothing beat today's params")


if __name__ == "__main__":
    main()
