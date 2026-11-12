"""Search the gait generator's parameters for the most robust walk across body sizes.

    python scripts/tune_gait.py [--grid 3] [--gens 30] [--workers 14] [--seconds 8]
    python scripts/tune_gait.py --height 0.85,0.8 --fixed '{"helpers_idle": 1}' --out data/gait_params_crouch.json

--height runs every job at those hip heights too (walk_lab.Walker.height_cmd,
sumo/posture.py), for a crouched walk; --only limits the commands, --fixed
holds parameters outside the search, --out saves somewhere other than
data/gait_params.json (the default only at height 1, so a crouch search can't
overwrite the walk everything else uses).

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

--space back searches only the backward walk's own parameters (GaitParams
*_back, BACK_SPACE) on the backward commands, and merges the result into the
existing file, so every other walk is untouched; --space fwd does the same for
the forward walk (*_fwd):

    python scripts/tune_gait.py --space back --fixed '{"v_back": 0.6}'
    python scripts/tune_gait.py --space fwd

(--fixed values are saved with the result in that mode.)

--space low searches only the crouched walk's own parameters (GaitParams
*_low, LOW_SPACE, lean_low among them), every command, at crouched hip heights
(default 0.8,0.7), and merges them into data/gait_params.json as well: they only
blend in below GaitParams.low_top, so the everyday walk is untouched. Here
--fixed values are *not* saved (helpers_idle, say, is the lab standing in for a
policy holding the crouch):

    python scripts/tune_gait.py --space low --fixed '{"helpers_idle": 1}'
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
    ("period_low", 0.5, 1.3), ("swing_low", 0.25, 0.5), ("lift_low", 0.03, 0.14), ("sway_low", 0.0, 0.12),
    ("place_gain_low", 0.0, 0.6), ("stance_kv_low", 0.0, 0.4), ("torso_kp_low", 0.0, 5.0),
    ("upright_kp_low", 0.0, 2.0), ("lean_low", -0.1, 0.6),
]
LOW_HEIGHTS = "0.8,0.7"
SPACES = {"back": BACK_SPACE, "fwd": FWD_SPACE, "low": LOW_SPACE}


def decode(x: np.ndarray) -> dict:
    x = np.clip(x, 0.0, 1.0)
    return {n: float(lo + v * (hi - lo)) for (n, lo, hi), v in zip(SPACE, x)}


def encode(p: dict) -> np.ndarray:
    return np.array([np.clip((p.get(n, (lo + hi) / 2) - lo) / (hi - lo), 0, 1) for n, lo, hi in SPACE])


def score_run(r: dict) -> float:
    if r["fell"] is not None:
        return 2.0 * max(0.0, r["fell"]) / r["seconds"]          # (fell: s after the command started)
    if r.get("stress"):
        return 3.0
    if r["track"] is None:                       # standing still: drift costs
        return 3.0 - min(r["side"] / 0.1, 1.0)
    return 2.0 + max(-1.0, 1.0 - abs(1.0 - r["track"])) - min(r["side"] / 0.3, 1.0)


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
    ap.add_argument("--height", default="", help=f"hip heights x standing, comma list (default 1; {LOW_HEIGHTS} for --space low)")
    ap.add_argument("--only", default="", help="comma-separated command names")
    ap.add_argument("--fixed", default="", help="json of params held fixed (not searched)")
    ap.add_argument("--out", default="", help="where the best set goes (default data/gait_params.json at height 1)")
    ap.add_argument("--space", default="all", choices=("all", "back", "fwd", "low"),
                    help="back / fwd / low: only that walk's own params")
    args = ap.parse_args()
    global SPACE
    if args.space != "all":
        SPACE = SPACES[args.space]
        if not args.only and args.space != "low":
            args.only = ",".join(BACK_COMMANDS if args.space == "back" else FWD_COMMANDS)
    heights = [float(x) for x in (args.height or (LOW_HEIGHTS if args.space == "low" else "1")).split(",")]
    only = [s for s in args.only.split(",") if s] or None
    fixed = json.loads(args.fixed) if args.fixed else {}
    out_path = args.out or (PARAMS_PATH if heights == [1.0] or args.space == "low" else "")
    if not out_path:
        ap.error("--out is needed when --height isn't 1 (data/gait_params.json is the everyday walk)")
    ev = dict(heights=heights, only=only, fixed=fixed)

    start = GaitParams.load().as_dict()
    start["feet_effort"] = 0.7
    if os.path.exists(PARAMS_PATH):
        with open(PARAMS_PATH) as fh:
            start.update(json.load(fh).get("params", {}))
    if args.start:
        start.update(json.loads(args.start))
    for name, _, _ in BACK_SPACE + FWD_SPACE + LOW_SPACE:    # unset own params start at the shared ones
        base, _, sfx = name.rpartition("_")
        if sfx in ("back", "fwd", "low") and base != "lean" and start.get(name, 0.0) != start.get(name, 0.0):
            start[name] = start[base]
    keep, file_rest = {}, {}                 # --space back / fwd / low: everything else in the file stays
    if args.space != "all" and os.path.exists(out_path):
        with open(out_path) as fh:
            file_rest = json.load(fh)
        keep = file_rest.get("params", {})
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
        if args.space == "low":              # only the *_low params change; the rest of the file stays
            out = {**file_rest, "params": {**keep, **{k: round(float(v), 4) for k, v in best[1].items()}},
                   "low": {"score": round(best[0], 4), "summary": summary(best[2]), "heights": heights,
                           "fixed": fixed, "how": "tune_gait.py " + " ".join(sys.argv[1:])}}
            with open(out_path, "w") as fh:
                json.dump(out, fh, indent=1)
            return
        with open(out_path, "w") as fh:
            json.dump({"score": round(best[0], 4), "grid": args.grid, "seconds": args.seconds,
                       "heights": heights, "fixed": fixed,
                       "summary": summary(best[2]),
                       "params": {k: round(float(v), 4) for k, v in
                                  ({**keep, **fixed, **best[1]} if args.space != "all" else best[1]).items()}},
                      fh, indent=1)

    with ProcessPoolExecutor(args.workers) as ex:
        s0, rs0 = evaluate_many([decode(mean)], args.grid, args.seconds, ex, not args.no_stress, **ev)[0]
        best = (s0, decode(mean), rs0)
        print(f"start  score {s0:.3f}  {summary(rs0)}", flush=True)
        for gen in range(args.gens):
            t0 = time.time()
            z = rng.standard_normal((lam, n))
            xs = np.clip(mean + sigma * z, 0.0, 1.0)
            cands = [decode(x) for x in xs]
            scored = evaluate_many(cands, args.grid, args.seconds, ex, not args.no_stress, **ev)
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
