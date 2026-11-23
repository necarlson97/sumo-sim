r"""Which pushes make the wrestler fall? Runs a policy on a shoved stage
(stand_perturbed, walk_perturbed, crouch_walk), logs every push (Pushes.push_log:
which body, shove or lean, force, duration, impulse = force x duration, direction
in the heading frame) and every fall, and ties each fall to the pushes that were
on in the `--window` seconds before it (the latest of them is its "cause").

Prints, per kind of push: how many there were, the share of them followed by a fall
(the push's own duration + the window), and the share of all falls they caused;
broken down by kind (shove / lean), body part, direction, and force / impulse /
duration bins, plus kind x body part. Then how well force, impulse and duration
each predict a fall (AUC: 0.5 = no better than chance, 1 = perfect), overall and
within shoves and leans, to say which measure matters.

  .venv\Scripts\python.exe scripts\push_falls.py --push 0.6 --episodes 200
  ... --model runs\_live\median_walk_perturbed\latest.zip --body-difficulty 1
  ... --csv runs\push_falls.csv     (every push, one row each, to slice further)
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

GROUPS = {"foot": ("foot",), "shin": ("shin",), "thigh": ("thigh",), "arm": ("upper_arm", "forearm"),
          "hips": ("pelvis", "abdomen"), "chest/head": ("chest", "head")}


def group(body: str) -> str:
    for g, keys in GROUPS.items():
        if any(body.startswith(k) for k in keys):
            return g
    return body


def direction(p: dict) -> str:
    """The push's main horizontal direction, in the wrestler's heading frame."""
    f, l = p["fwd"], p["left"]
    if abs(f) >= abs(l):
        return "forward" if f > 0 else "backward"
    return "left" if l > 0 else "right"


def run_episodes(job) -> list[dict]:
    stage, model, push, body_diff, wrestler, raw, seeds = job
    from sumo import roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    pol = FrozenPolicy(model)
    kw = {"push_scale": push} if push is not None else {}
    env = SumoEnv(stage, stage_kwargs=kw, athletes=[roster.resolve_athlete(wrestler)] if wrestler else None,
                  body_difficulty=body_diff or 0.0)
    env.stage.moment_sized = not raw
    if hasattr(env.stage, "start_mix"):
        env.stage.start_mix = (1.0, 0.0, 0.0)      # from a standstill, as the gate judges
    out = []
    for seed in seeds:
        env.stage.push_log = []
        obs, _ = env.reset(seed=seed)
        env.stage.push_log = []                     # (walking starts can push during reset)
        while True:
            obs, r, term, trunc, info = env.step(env.drive(0, pol, obs))
            if term or trunc:
                break
        out.append(dict(seed=seed, fell=bool(term and not trunc), t=float(env.t),
                        mode=str(getattr(env.stage, "mode", "")), pushes=list(env.stage.push_log)))
    return out


def auc(score, label) -> float:
    """P(a random fall-push scores higher than a random no-fall push)."""
    s, y = np.asarray(score, float), np.asarray(label, bool)
    if y.all() or not y.any():
        return float("nan")
    order = s.argsort()
    ranks = np.empty(len(s))
    ranks[order] = np.arange(1, len(s) + 1)
    for v in np.unique(s):                          # ties: mean rank
        m = s == v
        ranks[m] = ranks[m].mean()
    n1, n0 = y.sum(), (~y).sum()
    return float((ranks[y].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def bins(values, n=4):
    q = np.quantile(values, np.linspace(0, 1, n + 1)[1:-1]) if len(values) else []
    return [float(x) for x in q]


def label_bin(v, edges, unit):
    lo = 0.0
    for e in edges:
        if v < e:
            return f"{lo:5.0f}-{e:<5.0f}{unit}"
        lo = e
    return f"{lo:5.0f}+     {unit}"


def table(title, pushes, key, n_falls, order=None):
    rows = {}
    for p in pushes:
        rows.setdefault(key(p), []).append(p)
    names = order or sorted(rows)
    print(f"\n{title:<22} {'pushes':>7} {'fell after':>10} {'rate':>6} {'of falls':>9}")
    for k in names:
        ps = rows.get(k, [])
        if not ps:
            continue
        fa = sum(p["followed"] for p in ps)
        caused = sum(p["cause"] for p in ps)
        print(f"  {str(k):<20} {len(ps):>7} {fa:>10} {fa / len(ps):>6.1%} {caused / max(1, n_falls):>9.1%}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stage", default="walk_perturbed")
    ap.add_argument("--model", default=None, help="default: the stage's run latest.zip (runs/_live or runs)")
    ap.add_argument("--push", type=float, default=0.6, help="push strength (Pushes.push_scale)")
    ap.add_argument("--body-difficulty", type=float, default=0.0, help="body randomization (0 = the wrestler alone)")
    ap.add_argument("--wrestler", default="median")
    ap.add_argument("--episodes", type=int, default=120)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--window", type=float, default=1.5, help="s before a fall that a push still counts")
    ap.add_argument("--raw-force", action="store_true", help="size pushes by raw force (before moment sizing)")
    ap.add_argument("--csv", default=None, help="write every push here")
    args = ap.parse_args()

    model = args.model
    if model is None:
        from sumo import run_dirs
        model = os.path.join(run_dirs.path(f"{args.wrestler}_{args.stage}"), "latest.zip")
    seeds = [20_000 + i for i in range(args.episodes)]
    jobs = [(args.stage, model, args.push, args.body_difficulty, args.wrestler, args.raw_force, seeds[i::args.workers])
            for i in range(args.workers)]
    with ProcessPoolExecutor(args.workers) as ex:
        eps = [e for part in ex.map(run_episodes, jobs) for e in part]

    pushes, unexplained = [], 0
    for e in eps:
        for p in e["pushes"]:
            p.update(seed=e["seed"], mode=e["mode"], group=group(p["body"]), dir=direction(p),
                     followed=bool(e["fell"] and p["t"] <= e["t"] <= p["t"] + p["dur"] + args.window),
                     cause=False)
        if e["fell"]:
            on = [p for p in e["pushes"] if p["t"] <= e["t"] and p["t"] + p["dur"] >= e["t"] - args.window]
            if on:
                max(on, key=lambda p: p["t"])["cause"] = True
            else:
                unexplained += 1
        pushes += e["pushes"]
    falls = sum(e["fell"] for e in eps)
    print(f"{args.stage}, {model}\npush strength {args.push}, body difficulty {args.body_difficulty}: "
          f"{len(eps)} episodes, {falls} fell ({falls / len(eps):.0%}), {len(pushes)} pushes; "
          f"{unexplained} falls had no push in the {args.window} s before")
    modes = sorted({e["mode"] for e in eps})
    if len(modes) > 1:
        print("falls by mode: " + ", ".join(
            f"{m} {sum(e['fell'] for e in eps if e['mode'] == m)}/{sum(e['mode'] == m for e in eps)}" for m in modes))
    if not pushes:
        return

    table("kind", pushes, lambda p: p["kind"], falls)
    table("body part", pushes, lambda p: p["group"], falls, list(GROUPS))
    table("direction", pushes, lambda p: p["dir"], falls, ["forward", "backward", "left", "right"])
    table("kind x body part", pushes, lambda p: f"{p['kind']} {p['group']}", falls,
          [f"{k} {g}" for k in ("shove", "lean") for g in GROUPS])
    for kind in ("shove", "lean"):
        ps = [p for p in pushes if p["kind"] == kind]
        if not ps:
            continue
        fe, ie, me = bins([p["force"] for p in ps]), bins([p["impulse"] for p in ps]), bins([p["moment"] for p in ps])
        table(f"{kind}: force", ps, lambda p: label_bin(p["force"], fe, "N"), falls,
              sorted({label_bin(p["force"], fe, "N") for p in ps}, key=lambda s: float(s.split("-")[0].split("+")[0])))
        table(f"{kind}: moment", ps, lambda p: label_bin(p["moment"], me, "Nm"), falls,
              sorted({label_bin(p["moment"], me, "Nm") for p in ps}, key=lambda s: float(s.split("-")[0].split("+")[0])))
        table(f"{kind}: impulse", ps, lambda p: label_bin(p["impulse"], ie, "Ns"), falls,
              sorted({label_bin(p["impulse"], ie, "Ns") for p in ps}, key=lambda s: float(s.split("-")[0].split("+")[0])))

    print(f"\nhow well each predicts a fall after the push (AUC; 0.5 = chance)")
    print(f"  {'':<18} {'force':>7} {'impulse':>8} {'duration':>9} {'horiz. force':>13} {'moment':>7} {'moment x s':>11}")
    for name, sel in (("all pushes", lambda p: True), ("shoves", lambda p: p["kind"] == "shove"),
                      ("leans", lambda p: p["kind"] == "lean")):
        ps = [p for p in pushes if sel(p)]
        y = [p["followed"] for p in ps]
        hz = [np.hypot(p["fwd"], p["left"]) for p in ps]
        print(f"  {name:<18} {auc([p['force'] for p in ps], y):>7.2f} {auc([p['impulse'] for p in ps], y):>8.2f} "
              f"{auc([p['dur'] for p in ps], y):>9.2f} {auc(hz, y):>13.2f} {auc([p['moment'] for p in ps], y):>7.2f}"
              f" {auc([p['moment'] * p['dur'] for p in ps], y):>11.2f}")

    if args.csv:
        keys = ["seed", "mode", "t", "kind", "body", "group", "dir", "force", "dur", "impulse", "height", "moment",
                "fwd", "left", "up", "followed", "cause"]
        with open(args.csv, "w", newline="") as f:
            wr = csv.DictWriter(f, keys, extrasaction="ignore")
            wr.writeheader()
            wr.writerows(pushes)
        print(f"\n{len(pushes)} pushes -> {args.csv}")


if __name__ == "__main__":
    main()
