"""Search the gait generator's parameters for the most robust walk across body sizes.

    python scripts/tune_gait.py [--grid 3] [--gens 30] [--workers 14] [--seconds 8]

Each candidate walks every body in the walk lab's grid through every command
(scripts/walk_lab.py COMMANDS) with no policy. Its score per run: 2 x the share
of the run it stayed up, plus, if it never fell, how close its speed along the
command came to the asked speed (1 at exactly right) minus its sideways drift
(relative to the asked speed; for "still", drift relative to 0.1 m/s). The
stress runs (walk_lab.STRESS: commands changing every 1.5 s, shoves) score 3 for
staying up; --no-stress leaves them out. The
search is a plain evolution strategy (weighted recombination, cumulative
step-size control) over the parameters' ranges scaled to [0, 1]. The best set so
far goes to data/gait_params.json after every generation; GaitParams.load()
reads it (the walk lab, and later the env).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from sumo.gait import PARAMS_PATH, GaitParams  # noqa: E402
from walk_lab import COMMANDS, STRESS, grid_sizes, run_one  # noqa: E402

# (name, low, high) of everything searched
SPACE = [
    ("period", 0.5, 1.3), ("swing", 0.25, 0.5), ("lift", 0.03, 0.14), ("crouch", 0.0, 0.16),
    ("sway", 0.0, 0.12), ("sway_lead", -0.1, 0.2), ("min_width", 0.15, 0.32),
    ("place_gain", 0.0, 0.6), ("place_gain_lat", 0.0, 0.6),
    ("stance_kv", 0.0, 0.4), ("stance_kp", 0.0, 2.0),
    ("torso_kp", 0.0, 5.0), ("torso_kd", 0.0, 0.3), ("upright_kp", 0.0, 2.0),
    ("feet_effort", 0.4, 1.0),
]


def decode(x: np.ndarray) -> dict:
    x = np.clip(x, 0.0, 1.0)
    return {n: float(lo + v * (hi - lo)) for (n, lo, hi), v in zip(SPACE, x)}


def encode(p: dict) -> np.ndarray:
    return np.array([np.clip((p.get(n, (lo + hi) / 2) - lo) / (hi - lo), 0, 1) for n, lo, hi in SPACE])


def score_run(r: dict) -> float:
    if r["fell"] is not None:
        return 2.0 * max(0.0, r["fell"] - 1.0) / r["seconds"]
    if r.get("stress"):
        return 3.0
    if r["track"] is None:                       # standing still: drift costs
        return 3.0 - min(r["side"] / 0.1, 1.0)
    return 2.0 + max(-1.0, 1.0 - abs(1.0 - r["track"])) - min(r["side"] / 0.3, 1.0)


def evaluate_many(cands: list[dict], grid: int, seconds: float, ex, stress: bool = True) -> list[tuple[float, list]]:
    jobs, owner = [], []
    for ci, p in enumerate(cands):
        for lbl, h, m, _, _ in grid_sizes(grid):
            for name, cmd in COMMANDS + (STRESS if stress else []):
                jobs.append((lbl, h, m, name, cmd, p, seconds))
                owner.append(ci)
    res = list(ex.map(run_one, jobs, chunksize=2))
    out = [[0.0, []] for _ in cands]
    for ci, r in zip(owner, res):
        out[ci][0] += score_run(r)
        out[ci][1].append(r)
    n = len(res) // len(cands)
    return [(s / n, rs) for s, rs in out]


def summary(rs: list) -> str:
    fell = sum(r["fell"] is not None for r in rs)
    tr = [r["track"] for r in rs if r["fell"] is None and r["track"] is not None]
    return f"fell {fell}/{len(rs)}, track {np.mean(tr) if tr else float('nan'):.2f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--grid", type=int, default=3)
    ap.add_argument("--gens", type=int, default=30)
    ap.add_argument("--pop", type=int, default=14)
    ap.add_argument("--sigma", type=float, default=0.2)
    ap.add_argument("--workers", type=int, default=14)
    ap.add_argument("--seconds", type=float, default=8.0)
    ap.add_argument("--start", default="", help="json of starting params (on top of data/gait_params.json)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--no-stress", action="store_true", help="skip walk_lab.STRESS (changing commands, shoves)")
    args = ap.parse_args()

    start = GaitParams.load().as_dict()
    start["feet_effort"] = 0.7
    if os.path.exists(PARAMS_PATH):
        with open(PARAMS_PATH) as fh:
            start.update(json.load(fh).get("params", {}))
    if args.start:
        start.update(json.loads(args.start))
    n = len(SPACE)
    mean = encode(start)
    sigma = args.sigma
    lam, mu = args.pop, args.pop // 2
    w = np.log(mu + 0.5) - np.log(np.arange(1, mu + 1))
    w /= w.sum()
    mueff = 1.0 / (w ** 2).sum()
    cs = (mueff + 2) / (n + mueff + 5)
    ds = 1 + 2 * max(0.0, np.sqrt((mueff - 1) / (n + 1)) - 1) + cs
    chi = np.sqrt(n) * (1 - 1 / (4 * n) + 1 / (21 * n * n))
    ps = np.zeros(n)
    rng = np.random.default_rng(args.seed)

    def save(best):
        with open(PARAMS_PATH, "w") as fh:
            json.dump({"score": round(best[0], 4), "grid": args.grid, "seconds": args.seconds,
                       "summary": summary(best[2]),
                       "params": {k: round(v, 4) for k, v in best[1].items()}}, fh, indent=1)

    with ProcessPoolExecutor(args.workers) as ex:
        s0, rs0 = evaluate_many([decode(mean)], args.grid, args.seconds, ex, not args.no_stress)[0]
        best = (s0, decode(mean), rs0)
        print(f"start  score {s0:.3f}  {summary(rs0)}", flush=True)
        for gen in range(args.gens):
            t0 = time.time()
            z = rng.standard_normal((lam, n))
            xs = np.clip(mean + sigma * z, 0.0, 1.0)
            cands = [decode(x) for x in xs]
            scored = evaluate_many(cands, args.grid, args.seconds, ex, not args.no_stress)
            order = np.argsort([-s for s, _ in scored])
            zsel = (xs[order[:mu]] - mean) / sigma
            mean = mean + sigma * (w @ zsel)
            ps = (1 - cs) * ps + np.sqrt(cs * (2 - cs) * mueff) * (w @ zsel)
            sigma = float(np.clip(sigma * np.exp((cs / ds) * (np.linalg.norm(ps) / chi - 1)), 0.02, 0.5))
            top = scored[order[0]]
            if top[0] > best[0]:
                best = (top[0], cands[order[0]], top[1])
                save(best)
            print(f"gen {gen:3d}  top {top[0]:.3f} ({summary(top[1])})  pop mean {np.mean([s for s, _ in scored]):.3f}"
                  f"  sigma {sigma:.3f}  best {best[0]:.3f}  {time.time() - t0:.0f}s", flush=True)
    print("best:", json.dumps({k: round(v, 3) for k, v in best[1].items()}))


if __name__ == "__main__":
    main()
