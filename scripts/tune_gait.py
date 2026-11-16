"""Search the gait generator's parameters for the most robust walk across body sizes.

Four modes (--mode):

  tune     (default) CMA-ES (pycma) from the current params, with optional
           BIPOP restarts; stops a run when it converges or stalls, and the whole
           search at a time or evaluation limit. Saves the best set as it goes.
  screen   scores Latin-hypercube samples of the space once each: a map of where
           the good areas are and which parameters matter. Writes a CSV, a
           report, and the best distinct points as starts for tune. Saves no params.
  rescore  re-scores rows of a screen CSV at the current fidelity and reports how
           well the two rankings agree (is the cheap fidelity trustworthy?).
  probe    sweeps one parameter with everything else held at the current set.

    python scripts/tune_gait.py                                   # tune, full fidelity
    python scripts/tune_gait.py --fidelity cheap --mode screen --samples 200
    python scripts/tune_gait.py --mode rescore --from runs/screen_all_....csv --n 30
    python scripts/tune_gait.py --starts runs/screen_all_..._starts.json --restarts 4 --minutes 240
    python scripts/tune_gait.py --fidelity cheap --mode probe --param sway_lead
    python scripts/tune_gait.py --fidelity cheap --max-evals 300 --add new_gain:0:1 --out runs/with.json
    python scripts/tune_gait.py --height 0.85,0.8 --fixed '{"helpers_idle": 1}' --out data/gait_params_crouch.json

Fidelity: --fidelity full (default) is the 3x3 body grid, 8 s runs; cheap is the
middle body only, 5 s runs (about 10x faster per candidate). --grid / --seconds
override either. Cheap runs never write data/gait_params.json unless --out says
so: their default --out is runs/tune_<space>_cheap.json.

Scoring: each candidate walks every body in the grid through every command
(scripts/walk_lab.py COMMANDS) with no policy. Per run: 2 x the share of the run
it stayed up, plus, if it never fell, how close its speed along the command came
to the asked speed (1 at exactly right) minus its sideways drift (relative to the
asked speed; for "still", drift relative to 0.1 m/s). The stress runs
(walk_lab.STRESS: commands changing every 1.5 s, shoves) score 3 for staying up;
--no-stress leaves them out. The walk lab is deterministic, so the same
parameters always score the same.

Tune stopping: a run ends when pycma's own criteria fire (tolx, tolfun, ...),
after --gens generations, or when its best hasn't gained --min-gain in
--patience generations. With --restarts N it then restarts (BIPOP: alternately a
doubled population from a fresh point, and a small population with a small step),
from the --starts points first, then uniform random points. --minutes and
--max-evals bound the whole search. The best set so far is saved after every
improvement; GaitParams.load() reads it (the walk lab, and later the env).

--space back / fwd / low search only that walk's own parameters (GaitParams
*_back, *_fwd, *_low) and merge the result into the existing file, so every other
walk is untouched. back / fwd use only their own commands; low uses every command
at crouched hip heights (default 0.8,0.7), and its --fixed values are *not* saved
(helpers_idle, say, is the lab standing in for a policy holding the crouch):

    python scripts/tune_gait.py --space back --fixed '{"v_back": 0.6}'
    python scripts/tune_gait.py --space low --fixed '{"helpers_idle": 1}'

EXPERIMENT (march-gait branch): --space march, run with SUMO_GAIT=march, tunes the
march in place (data/march_params.json) on walk_lab.MARCH_RUNS at hip heights
1, 0.9, 0.8 (scored on staying up only).

--fixed parameters are left out of the search. --add NAME:LO:HI[,...] adds
parameters to it (a new GaitParams field must exist first: unknown names are
ignored by the gait, so they are refused here).
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import fields

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from sumo.gait import MARCH, PARAMS_PATH, GaitParams  # noqa: E402
from walk_lab import COMMANDS, STRESS, grid_sizes, run_one  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")

# (name, low, high) of everything searched
SPACE = [
    ("period", 0.5, 1.3), ("swing", 0.25, 0.5), ("lift", 0.03, 0.14), ("crouch", 0.0, 0.16),
    ("sway", 0.0, 0.12), ("sway_lead", -0.1, 0.2), ("min_width", 0.15, 0.32),
    ("place_gain", 0.0, 0.6), ("place_gain_lat", 0.0, 0.6),
    ("stance_kv", 0.0, 0.4), ("stance_kp", 0.0, 2.0),
    ("torso_kp", 0.0, 5.0), ("torso_kd", 0.0, 0.3), ("upright_kp", 0.0, 2.0),
    ("feet_effort", 0.4, 1.0),
]
# the backward walk alone (--space back); starts from the forward values
BACK_SPACE = [
    ("period_back", 0.4, 1.1), ("swing_back", 0.25, 0.5), ("lift_back", 0.03, 0.14), ("crouch_back", 0.0, 0.16),
    ("sway_back", 0.0, 0.12), ("place_gain_back", 0.0, 0.6), ("stance_kv_back", 0.0, 0.4),
    ("lean_back", -0.25, 0.25),
]
BACK_COMMANDS = ["back", "half back", "back-left", "mixed"]
FWD_SPACE = [(n.replace("_back", "_fwd"), lo, hi) for n, lo, hi in BACK_SPACE]
FWD_COMMANDS = ["forward", "half fwd", "fwd-right", "fwd+turn", "mixed", "shoved"]
# the crouched walk alone (--space low): every command, at crouched heights
LOW_SPACE = [
    ("period_low", 0.25, 1.3), ("swing_low", 0.2, 0.5), ("lift_low", 0.015, 0.14), ("crouch_low", 0.0, 0.16),
    ("foot_x_low", -0.12, 0.06), ("width_low", 0.0, 0.2),
    ("sway_low", 0.0, 0.18), ("place_gain_low", 0.0, 0.6), ("stance_kv_low", 0.0, 0.4),
    ("torso_kp_low", 0.0, 5.0), ("upright_kp_low", 0.0, 2.0), ("lean_low", -0.1, 0.9), ("ankle_kp_low", 0.0, 10.0),
]
LOW_HEIGHTS = "0.8,0.7"
# EXPERIMENT (march-gait branch): the march in place (SUMO_GAIT=march), standing
# and crouched together, scored on staying up through walk_lab.MARCH_RUNS. The
# stride period is held to human cadences (~100-190 footsteps a minute) and the
# full-effort lift to a real step (>= 8 cm on a 1.80 m body), so the search can't
# settle on a fast shuffle.
MARCH_SPACE = [
    ("period", 0.63, 1.2), ("swing", 0.25, 0.5), ("lift", 0.08, 0.16), ("crouch", 0.0, 0.1),
    ("sway", 0.0, 0.12), ("sway_lead", -0.1, 0.2), ("min_width", 0.15, 0.32),
    ("place_gain", 0.0, 0.6), ("place_gain_lat", 0.0, 0.6), ("stance_kv", 0.0, 0.4), ("stance_kp", 0.0, 2.0),
    ("torso_kp", 0.0, 5.0), ("torso_kd", 0.0, 0.3), ("upright_kp", 0.0, 2.0), ("feet_effort", 0.4, 1.0),
    ("v_tau", 0.1, 3.0),
    ("period_low", 0.63, 1.2), ("swing_low", 0.2, 0.5), ("lift_low", 0.08, 0.16),
    ("foot_x_low", -0.12, 0.06), ("width_low", 0.0, 0.2), ("sway_low", 0.0, 0.18),
    ("place_gain_low", 0.0, 0.6), ("stance_kv_low", 0.0, 0.4), ("torso_kp_low", 0.0, 5.0),
    ("upright_kp_low", 0.0, 2.0), ("lean_low", -0.1, 0.9), ("ankle_kp_low", 0.0, 10.0),
]
MARCH_HEIGHTS = "1,0.9,0.8"
SPACES = {"back": BACK_SPACE, "fwd": FWD_SPACE, "low": LOW_SPACE, "march": MARCH_SPACE}
FIDELITY = {"cheap": {"grid": 1, "seconds": 5.0}, "full": {"grid": 3, "seconds": 8.0}}
GAIT_NAMES = {f.name for f in fields(GaitParams)} | {"feet_effort"}   # feet_effort: walk_lab.run_one


def decode(x: np.ndarray) -> dict:
    x = np.clip(x, 0.0, 1.0)
    return {n: float(lo + v * (hi - lo)) for (n, lo, hi), v in zip(SPACE, x)}


def encode(p: dict) -> np.ndarray:
    return np.array([np.clip((p.get(n, (lo + hi) / 2) - lo) / (hi - lo), 0, 1) for n, lo, hi in SPACE])


TRACK_WEIGHT = 1.0      # --track-weight: x the walking runs' tracking part (survival stays 2)


def score_run(r: dict) -> float:
    if r["fell"] is not None:
        return 2.0 * max(0.0, r["fell"]) / r["seconds"]          # (fell: s after the command started)
    if r.get("stress"):
        return 3.0
    if r["track"] is None:                       # standing still: drift costs
        return 3.0 - min(r["side"] / 0.1, 1.0)
    return 2.0 + TRACK_WEIGHT * (max(-1.0, 1.0 - abs(1.0 - r["track"])) - min(r["side"] / 0.3, 1.0))


def evaluate_many(cands: list[dict], grid: int, seconds: float, ex, stress: bool = True,
                  heights=(1.0,), only=None, fixed=None) -> list[tuple[float, list]]:
    jobs, owner = [], []
    for ci, p in enumerate(cands):
        p = {**p, **(fixed or {})}
        for hgt in heights:
            for lbl, h, m, _, _ in grid_sizes(grid):
                for name, cmd in COMMANDS + (STRESS if stress else []):
                    if not only or name in only:
                        jobs.append((lbl, h, m, name, cmd, p, seconds, hgt))
                        owner.append(ci)
    res = list(ex.map(run_one, jobs, chunksize=1))
    out = [[0.0, []] for _ in cands]
    for ci, r in zip(owner, res):
        out[ci][0] += score_run(r)
        out[ci][1].append(r)
    n = len(res) // len(cands)
    return [(s / n, rs) for s, rs in out]


def fell_track(rs: list) -> tuple[int, float]:
    tr = [r["track"] for r in rs if r["fell"] is None and r["track"] is not None]
    return sum(r["fell"] is not None for r in rs), (float(np.mean(tr)) if tr else float("nan"))


def summary(rs: list) -> str:
    fell, tr = fell_track(rs)
    return f"fell {fell}/{len(rs)}, track {tr:.2f}"


def lhs(n: int, d: int, rng) -> np.ndarray:
    """n Latin-hypercube points in [0, 1]^d: each dimension's n strata hit once."""
    u = (np.arange(n)[:, None] + rng.random((n, d))) / n
    for j in range(d):
        u[:, j] = u[rng.permutation(n), j]
    return u


def spearman(a, b) -> float:
    ra, rb = np.argsort(np.argsort(a)), np.argsort(np.argsort(b))
    return float(np.corrcoef(ra, rb)[0, 1]) if len(a) > 2 and np.std(ra) and np.std(rb) else float("nan")


def distinct_top(xs: np.ndarray, scores: np.ndarray, k: int, min_dist: float = 0.15) -> list[int]:
    """The best k points at least min_dist apart (RMS distance per dimension, unit space)."""
    picked = []
    for i in np.argsort(-scores):
        if all(np.sqrt(np.mean((xs[i] - xs[j]) ** 2)) >= min_dist for j in picked):
            picked.append(int(i))
        if len(picked) == k:
            break
    return picked


class Search:
    """Everything the modes share: the pool, the evaluation settings, the start, saving."""

    def __init__(self, args, ex, start: dict, out_path: str, file_rest: dict):
        self.args, self.ex, self.start, self.out_path, self.file_rest = args, ex, start, out_path, file_rest
        self.t0 = time.time()
        self.deadline = self.t0 + args.minutes * 60 if args.minutes > 0 else float("inf")
        self.evals = 0
        self.best = None                               # (score, params, results)

    def evaluate(self, cands: list[dict]) -> list[tuple[float, list]]:
        a = self.args
        self.evals += len(cands)
        return evaluate_many(cands, a.grid, a.seconds, self.ex, not a.no_stress,
                             heights=a.heights, only=a.only, fixed=a.fixed)

    def out_of_budget(self) -> str:
        if time.time() >= self.deadline:
            return "time limit"
        if self.args.max_evals and self.evals >= self.args.max_evals:
            return "evaluation limit"
        return ""

    def offer(self, score: float, params: dict, rs: list) -> bool:
        if self.best is None or score > self.best[0]:
            self.best = (score, params, rs)
            if self.evals > 1:                       # the start's own score isn't news
                self.save()
            return True
        return False

    def save(self):
        a, (score, params, rs) = self.args, self.best
        keep = self.file_rest.get("params", {})
        new = {**params} if a.space == "low" else {**a.fixed, **params}
        meta = {"score": round(score, 4), "summary": summary(rs), "grid": a.grid, "seconds": a.seconds,
                "heights": a.heights, "fixed": a.fixed, "how": "tune_gait.py " + " ".join(sys.argv[1:])}
        out = {**self.file_rest, "params": {**keep, **{k: round(float(v), 4) for k, v in new.items()}}}
        if a.space == "all":
            out.update(meta)
        else:
            out[a.space] = meta
        with open(self.out_path, "w") as fh:
            json.dump(out, fh, indent=1)

    def elapsed(self) -> str:
        m = (time.time() - self.t0) / 60
        return f"{m:.0f} min" if m < 120 else f"{m / 60:.1f} h"


# ---------------------------------------------------------------- tune

def tune(S: Search):
    import cma

    a, n = S.args, len(SPACE)
    s0, rs0 = S.evaluate([decode(encode(S.start))])[0]
    S.offer(s0, decode(encode(S.start)), rs0)
    print(f"start  score {s0:.3f}  {summary(rs0)}", flush=True)
    starts = [encode(p) for p in json.load(open(a.starts))] if a.starts else [encode(S.start)]
    rng = np.random.default_rng(a.seed)
    lam0, lam_large, used = a.pop, a.pop, {"large": 0, "small": 0}
    stop_all = ""
    for run in range(a.restarts + 1):
        x0 = starts[run] if run < len(starts) else rng.random(n)
        if run == 0:
            regime, lam, sig = "large", lam0, a.sigma
        elif used["large"] <= used["small"]:        # BIPOP: spend about as much on each regime
            lam_large *= 2
            regime, lam, sig = "large", lam_large, max(a.sigma, 0.3)
        else:
            u = rng.random()
            regime, lam = "small", max(4, int(lam0 * (0.5 * lam_large / lam0) ** (u ** 2)))
            sig = a.sigma * 10 ** (-2 * u)
        es = cma.CMAEvolutionStrategy(x0, sig, {
            "popsize": lam, "bounds": [0, 1], "seed": a.seed * 1000 + run + 1, "verbose": -9,
            "maxiter": a.gens, "tolx": a.tolx, "tolfun": 1e-3, "tolflatfitness": 3})
        print(f"run {run}: {regime} regime, pop {lam}, sigma {sig:.3f}, from "
              f"{'the start' if run == 0 and not a.starts else 'a screened point' if run < len(starts) else 'a random point'}",
              flush=True)
        run_best, since, why = -np.inf, 0, ""
        while not es.stop():
            t0 = time.time()
            xs = es.ask()
            cands = [decode(x) for x in xs]
            scored = S.evaluate(cands)
            es.tell(xs, [-s for s, _ in scored])
            used[regime] += lam
            i = int(np.argmax([s for s, _ in scored]))
            top = scored[i]
            S.offer(top[0], cands[i], top[1])
            if top[0] > run_best + a.min_gain:
                run_best, since = max(run_best, top[0]), 0
            else:
                run_best, since = max(run_best, top[0]), since + 1
            print(f"run {run} gen {es.countiter:3d}  top {top[0]:.3f} ({summary(top[1])})"
                  f"  pop mean {np.mean([s for s, _ in scored]):.3f}  sigma {es.sigma:.3f}"
                  f"  best {S.best[0]:.3f}  {time.time() - t0:.0f}s  [{S.evals} evals, {S.elapsed()}]", flush=True)
            if since >= a.patience:
                why = f"no gain of {a.min_gain} in {a.patience} gens"
                break
            stop_all = S.out_of_budget()
            if stop_all:
                why = stop_all
                break
        why = why or ", ".join(f"{k}" for k in es.stop())
        print(f"run {run} ended ({why}): its best {run_best:.3f}", flush=True)
        if stop_all:
            break
    print(f"best {S.best[0]:.3f} ({summary(S.best[2])}):", json.dumps({k: round(v, 3) for k, v in S.best[1].items()}))
    print(f"saved to {S.out_path}" if S.evals > 1 and S.best[0] > s0 else "no improvement on the start; nothing saved")


# ---------------------------------------------------------------- screen

def report(xs: np.ndarray, scores: np.ndarray, start_score: float | None, k_starts: int, starts_path: str):
    order = np.argsort(-scores)
    top = xs[order[:max(3, len(xs) // 10)]]
    print(f"\n{len(xs)} points: best {scores.max():.3f}, median {np.median(scores):.3f}"
          + (f", start {start_score:.3f} (beats {np.mean(scores < start_score):.0%})" if start_score is not None else ""))
    print(f"\n{'param':16s} {'rank corr':>9s} {'top10% mean':>11s} {'top10% sd':>9s}   (unit range; uniform sd 0.29)")
    for j, (name, lo, hi) in enumerate(SPACE):
        m, sd = top[:, j].mean(), top[:, j].std()
        flag = "  <- low edge" if m < 0.15 else "  <- high edge" if m > 0.85 else ""
        flag += "  (narrow: matters)" if sd < 0.15 and len(top) >= 8 else ""
        print(f"{name:16s} {spearman(xs[:, j], scores):9.2f} {m:11.2f} {sd:9.2f}{flag}")
    picked = distinct_top(xs, scores, k_starts)
    with open(starts_path, "w") as fh:
        json.dump([{**decode(xs[i]), "_score": round(float(scores[i]), 4)} for i in picked], fh, indent=1)
    print(f"\n{len(picked)} distinct starts ({', '.join(f'{scores[i]:.3f}' for i in picked)}) -> {starts_path}")
    print(f"best point: {json.dumps({n: round(v, 3) for n, v in decode(xs[order[0]]).items()})}")


def screen(S: Search):
    a, n = S.args, len(SPACE)
    rng = np.random.default_rng(a.seed)
    xs = np.vstack([encode(S.start)[None], lhs(a.samples, n, rng)])
    path = a.csv or os.path.join(ROOT, "runs", f"screen_{a.space}_{time.strftime('%Y%m%d_%H%M')}.csv")
    names = [s[0] for s in SPACE]
    scores = []
    print(f"screening {a.samples} points (+ the start), {n} params, grid {a.grid}, {a.seconds:g} s -> {path}",
          flush=True)
    with open(path, "w", newline="") as fh:
        wr = csv.writer(fh)
        wr.writerow(["i", "score", "fell", "runs", "track"] + names)
        for b in range(0, len(xs), a.pop):
            chunk = xs[b:b + a.pop]
            for i, (x, (s, rs)) in enumerate(zip(chunk, S.evaluate([decode(x) for x in chunk])), b):
                fell, tr = fell_track(rs)
                wr.writerow([i, round(s, 4), fell, len(rs), round(tr, 3)] + [round(v, 4) for v in decode(x).values()])
                scores.append(s)
            fh.flush()
            print(f"{len(scores)}/{len(xs)}  best {max(scores):.3f}  [{S.elapsed()}]", flush=True)
            why = S.out_of_budget()
            if why:
                print(f"stopped early: {why}")
                break
    xs, scores = xs[:len(scores)], np.array(scores)
    report(xs[1:], scores[1:], scores[0], a.n_starts, path.replace(".csv", "_starts.json"))


def read_screen(path: str) -> tuple[np.ndarray, np.ndarray]:
    with open(path) as fh:
        rows = list(csv.DictReader(fh))
    missing = [n for n, _, _ in SPACE if n not in rows[0]]
    if missing:
        sys.exit(f"{path} has no column for {missing}: screened with another --space?")
    return np.array([encode({k: float(v) for k, v in r.items()}) for r in rows]), np.array([float(r["score"]) for r in rows])


def rescore(S: Search):
    a = S.args
    xs, old = read_screen(a.from_csv)
    order = np.argsort(-old)
    pick = order[np.unique(np.linspace(0, len(order) - 1, min(a.n, len(order))).round().astype(int))]
    print(f"re-scoring {len(pick)} of {len(xs)} points (spread over the ranking), grid {a.grid}, {a.seconds:g} s",
          flush=True)
    new = []
    for b in range(0, len(pick), a.pop):
        new += [s for s, _ in S.evaluate([decode(xs[i]) for i in pick[b:b + a.pop]])]
        print(f"{len(new)}/{len(pick)}  [{S.elapsed()}]", flush=True)
    new, oldp = np.array(new), old[pick]
    k = max(3, len(pick) // 5)
    overlap = len(set(np.argsort(-oldp)[:k]) & set(np.argsort(-new)[:k]))
    print(f"\nrank correlation {spearman(oldp, new):.2f};  top {k} shared: {overlap}/{k}")
    for o, s in sorted(zip(oldp, new), reverse=True):
        print(f"  screen {o:.3f}  now {s:.3f}")


# ---------------------------------------------------------------- probe

def probe(S: Search):
    a = S.args
    if a.range:
        lo, hi = (float(v) for v in a.range.split(","))
    else:
        found = [s for s in SPACE + BACK_SPACE + FWD_SPACE + LOW_SPACE + MARCH_SPACE if s[0] == a.param]
        if not found:
            sys.exit(f"{a.param} has no range in the search spaces: give --range LO,HI")
        _, lo, hi = found[0]
    cur = S.start.get(a.param)
    values = sorted(set(np.round(np.linspace(lo, hi, a.steps), 5)) | ({round(cur, 5)} if cur is not None else set()))
    print(f"probing {a.param} over {lo:g}..{hi:g} (now {cur}), grid {a.grid}, {a.seconds:g} s", flush=True)
    res = []
    for b in range(0, len(values), a.pop):
        vs = values[b:b + a.pop]
        res += S.evaluate([{**S.start, a.param: v} for v in vs])
    best = max(s for s, _ in res)
    for v, (s, rs) in zip(values, res):
        bar = "#" * int(max(0.0, s) * 15)
        mark = "  <- now" if cur is not None and abs(v - cur) < 1e-4 else "  <- best" if s == best else ""
        print(f"{a.param} {v:9.4f}  score {s:.3f}  {summary(rs):26s} {bar}{mark}")
    print(f"[{S.elapsed()}]")


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--mode", default="tune", choices=("tune", "screen", "rescore", "probe"))
    ap.add_argument("--fidelity", default="full", choices=tuple(FIDELITY), help="cheap: middle body, 5 s runs")
    ap.add_argument("--grid", type=int, default=None, help="body grid 1/3/5 (default from --fidelity)")
    ap.add_argument("--seconds", type=float, default=None, help="run length (default from --fidelity)")
    ap.add_argument("--workers", type=int, default=14)
    ap.add_argument("--pop", type=int, default=14, help="population (tune), batch size (screen/probe)")
    ap.add_argument("--sigma", type=float, default=0.2, help="initial step, as a share of each range")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--start", default="", help="json of starting params (on top of data/gait_params.json)")
    ap.add_argument("--no-stress", action="store_true", help="skip walk_lab.STRESS (changing commands, shoves)")
    ap.add_argument("--height", default="", help=f"hip heights x standing, comma list (default 1; {LOW_HEIGHTS} for --space low)")
    ap.add_argument("--only", default="", help="comma-separated command names")
    ap.add_argument("--fixed", default="", help="json of params held fixed (left out of the search)")
    ap.add_argument("--add", default="", help="NAME:LO:HI[,...] extra params to search")
    ap.add_argument("--out", default="", help="where the best set goes")
    ap.add_argument("--space", default="all", choices=("all", "back", "fwd", "low", "march"),
                    help="back / fwd / low: only that walk's own params; march: the march (SUMO_GAIT=march)")
    ap.add_argument("--track-weight", type=float, default=1.0,
                    help="x the tracking part of a walking run's score (2+: moving matters more than standing up)")
    ap.add_argument("--minutes", type=float, default=0, help="wall-clock limit for the whole search (0: none)")
    ap.add_argument("--max-evals", type=int, default=0, help="candidate limit for the whole search (0: none)")
    g = ap.add_argument_group("tune")
    g.add_argument("--gens", type=int, default=100, help="generation limit per run")
    g.add_argument("--patience", type=int, default=10, help="end a run after this many gens without --min-gain")
    g.add_argument("--min-gain", type=float, default=0.005)
    g.add_argument("--tolx", type=float, default=0.005, help="end a run when its steps get this small (unit space)")
    g.add_argument("--restarts", type=int, default=0, help="BIPOP restarts after the first run")
    g.add_argument("--starts", default="", help="json list of start points (screen's *_starts.json)")
    g = ap.add_argument_group("screen / rescore")
    g.add_argument("--samples", type=int, default=150)
    g.add_argument("--csv", default="", help="screen output (default runs/screen_<space>_<time>.csv)")
    g.add_argument("--n-starts", type=int, default=5)
    g.add_argument("--from", dest="from_csv", default="", help="rescore: the screen CSV")
    g.add_argument("--n", type=int, default=30, help="rescore: how many points")
    g = ap.add_argument_group("probe")
    g.add_argument("--param", default="")
    g.add_argument("--range", default="", help="LO,HI (default: its search range)")
    g.add_argument("--steps", type=int, default=9)
    a = ap.parse_args()

    for k, v in FIDELITY[a.fidelity].items():
        if getattr(a, k) is None:
            setattr(a, k, v)
    global SPACE, TRACK_WEIGHT
    TRACK_WEIGHT = a.track_weight
    if (a.space == "march") != MARCH:
        ap.error("--space march goes with SUMO_GAIT=march (and only it)")
    if a.space != "all":
        SPACE = SPACES[a.space]
        if not a.only and a.space not in ("low", "march"):
            a.only = ",".join(BACK_COMMANDS if a.space == "back" else FWD_COMMANDS)
    a.fixed = json.loads(a.fixed) if a.fixed else {}
    for spec in filter(None, a.add.split(",")):
        name, lo, hi = spec.split(":")
        SPACE = SPACE + [(name, float(lo), float(hi))]
    unknown = [n for n, _, _ in SPACE if n not in GAIT_NAMES] + \
              ([a.param] if a.param and a.param not in GAIT_NAMES else [])
    if unknown:
        ap.error(f"not GaitParams fields (the gait would ignore them): {unknown}")
    SPACE = [s for s in SPACE if s[0] not in a.fixed]
    a.heights = [float(x) for x in (a.height or {"low": LOW_HEIGHTS, "march": MARCH_HEIGHTS}.get(a.space, "1")).split(",")]
    a.only = [s for s in a.only.split(",") if s] or None
    if a.mode == "probe" and not a.param:
        ap.error("--mode probe needs --param")
    if a.mode == "rescore" and not a.from_csv:
        ap.error("--mode rescore needs --from")

    out_path = a.out
    if not out_path and a.mode == "tune":
        if a.fidelity == "cheap":
            out_path = os.path.join(ROOT, "runs", f"tune_{a.space}_cheap.json")
        elif a.heights == [1.0] or a.space in ("low", "march"):
            out_path = PARAMS_PATH
        else:
            ap.error("--out is needed when --height isn't 1 (data/gait_params.json is the everyday walk)")

    start = GaitParams.load().as_dict()
    start["feet_effort"] = 0.7
    if os.path.exists(PARAMS_PATH):
        with open(PARAMS_PATH) as fh:
            start.update(json.load(fh).get("params", {}))
    if a.start:
        start.update(json.loads(a.start))
    for name, _, _ in BACK_SPACE + FWD_SPACE + LOW_SPACE + MARCH_SPACE:    # unset own params start at the shared ones
        base, _, sfx = name.rpartition("_")
        if sfx in ("back", "fwd", "low") and base != "lean" and start.get(name, 0.0) != start.get(name, 0.0):
            start[name] = start[base]
    file_rest = {}                     # what's already in the output (else the live file): everything else stays
    for p in (out_path, PARAMS_PATH):
        if p and os.path.exists(p):
            with open(p) as fh:
                file_rest = json.load(fh)
            break

    with ProcessPoolExecutor(a.workers) as ex:
        S = Search(a, ex, start, out_path, file_rest)
        {"tune": tune, "screen": screen, "rescore": rescore, "probe": probe}[a.mode](S)


if __name__ == "__main__":
    main()
