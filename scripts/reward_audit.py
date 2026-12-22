"""Reward audit: play a rung's episodes with a policy and sum every reward term per episode
(docs/reward_audit.md). For each episode type: each term's sum (undiscounted and discounted at
the stage's gamma), the per-step costs' means, the target behaviour's pay as it happened (the
slot's shaping, `style` x the tracker's raw shaping), the head cost's raw level against the
allowance, and the ending.

  .venv\\Scripts\\python.exe scripts\\reward_audit.py --model runs\\reward_audit\\snap\\latest.zip --goal strike --n 12
  .venv\\Scripts\\python.exe scripts\\reward_audit.py --model ... --goal belt --n 12 --unassisted
  .venv\\Scripts\\python.exe scripts\\reward_audit.py --report runs\\reward_audit\\*.json

Episodes run as probe.py runs them (scripts/rung_env.worker_env: training's dials and per-type
difficulty, or the gate's with --unassisted, shikiri starts all the way down). Writes
runs/reward_audit/<stage>_<goal>_<train|gate>.json (one record per episode, per-step series of
the shaping kept compact), then prints the table. No replays.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

COSTS = ("effort", "jerk", "bound", "head", "cocon", "lock_knee", "lock_elbow", "hip_pain")


def play(args):
    import numpy as np
    from sumo.full_speed import lower_priority
    lower_priority()
    import torch
    torch.set_num_threads(1)
    from sumo import difficulty as difficulty_mod
    from sumo.opponent import FrozenPolicy
    from sumo.runs import parse_run, policy_of
    from rung_env import worker_env

    run, zp = policy_of(args)
    wrestler, stage = parse_run(run)
    if args.stage:
        stage = args.stage
    env = worker_env(stage, wrestler, zp, assisted=not args.unassisted, body=not args.median, record=False,
                     full_shikiri=True)
    policy = FrozenPolicy(zp)
    if args.goal and hasattr(env.stage, "set_goal"):
        env.stage.set_goal(args.goal)
    gamma = float(getattr(env.stage, "gamma", 0.99))
    eps = []
    for i in range(args.n):
        obs, _ = env.reset(seed=args.seed + i)
        st = env.stage
        sums, dsums, disc = {}, {}, 1.0
        rew = dret = 0.0
        head_raw, head_avg, shape_raw, style_pay, head_ms2 = [], [], [], [], []
        events = {"yank": [], "lift_share": [], "belt_grips": [], "strike_paid": []}
        n = 0
        while True:
            obs, r, term, trunc, info = env.step(env.drive(0, policy, obs))
            terms = dict(env._last_terms)
            for k, v in terms.items():
                sums[k] = sums.get(k, 0.0) + float(v)
                dsums[k] = dsums.get(k, 0.0) + disc * float(v)
            rew += float(r)
            dret += disc * float(r)
            disc *= gamma
            n += 1
            cfg = env.cfg
            head_raw.append(min((env.head_acc[0] / cfg.head_jitter_scale) ** 2, 4.0))
            head_ms2.append(float(env.head_acc[0]))
            head_avg.append(float(getattr(st, "_head_avg", 0.0)))
            sd = float(getattr(st, "style", 0.0) or 0.0)
            sp = float(terms.get("style", 0.0))
            style_pay.append(sp)
            shape_raw.append(sp / sd if sd > 1e-9 else 0.0)
            tr = getattr(st, "tracker", None)
            if tr is not None:
                events["yank"].append(float(getattr(tr, "yank_now", 0.0)))
                events["lift_share"].append(float(getattr(tr, "lift_share", 0.0)))
            if term or trunc:
                break
        success = difficulty_mod.episode_success(stage, term, trunc, info)
        how = info.get("kimarite") or ("stall" if info.get("stall") else
                                       "lost" if info.get("loss") else ("time" if trunc else "ended"))
        tr = getattr(st, "tracker", None)
        desc = {}
        if tr is not None:
            for k in ("open_blows", "hit_blows", "fist_blows", "pulls", "t_yank", "t_belt", "t_contact",
                      "lift_share_peak", "carried_peak", "t_air", "back_dist", "t_hands_body"):
                v = getattr(tr, k, None)
                if isinstance(v, (int, float)):
                    desc[k] = float(v)
            desc["reached"] = bool(getattr(tr, "reached", False))
        ep = dict(seed=args.seed + i, type=getattr(st, "ep_type", None) or args.goal, steps=n, dt=env.dt,
                  t=float(env.t), success=bool(success), how=how, win=bool(info.get("win")),
                  loss=bool(info.get("loss")), trunc=bool(trunc), helped=bool(getattr(st, "_helped", False)),
                  style=float(getattr(st, "style", 0.0) or 0.0), low=bool(getattr(st, "_low", False)),
                  head_allow=float(getattr(st, "head_allow", 0.0)), head_window=float(getattr(st, "head_window", 0.0)),
                  ret=rew, dret=dret, sums=sums, dsums=dsums,
                  head_raw_mean=float(np.mean(head_raw)), head_raw_p50=float(np.median(head_raw)),
                  head_avg_mean=float(np.mean(head_avg)),
                  head_ms2=[float(x) for x in np.percentile(head_ms2, [10, 25, 50, 75, 90])],
                  head_capped=float(np.mean(np.array(head_raw) >= 4.0 - 1e-9)),
                  head_over=float(np.mean(np.array(head_avg) > ep_allow(st))),
                  shape_raw=[round(x, 4) for x in shape_raw], head_step=[round(x, 3) for x in head_raw],
                  head_ms2_step=[round(x, 1) for x in head_ms2], style_pay=[round(x, 4) for x in style_pay],
                  yank=[round(x, 3) for x in events["yank"]], lift_share=[round(x, 3) for x in events["lift_share"]],
                  desc=desc, full_pay=float(st._full_pay()) if hasattr(st, "_full_pay") else None,
                  stay_pay=float(st._stay_pay()) if hasattr(st, "_stay_pay") else None,
                  win_bonus=float(getattr(st, "win_bonus", 0.0)))
        eps.append(ep)
        print(f"{str(ep['type']):10s} seed {ep['seed']} t {ep['t']:5.2f} {how:14s} ret {rew:7.1f} "
              f"outcome {sums.get('outcome', 0.0):7.1f} style {sums.get('style', 0.0):6.2f} "
              f"head {sums.get('head', 0.0):6.1f} helped {ep['helped']} styledial {ep['style']:.2f}", flush=True)
    os.makedirs(os.path.join(ROOT, "runs", "reward_audit"), exist_ok=True)
    out = args.out or os.path.join(ROOT, "runs", "reward_audit",
                                   f"{stage}_{args.goal or 'mix'}_{'gate' if args.unassisted else 'train'}.json")
    json.dump(dict(stage=stage, goal=args.goal, gate=args.unassisted, model=os.path.relpath(zp, ROOT),
                   seed=args.seed, gamma=gamma, episodes=eps), open(out, "w"))
    print("->", os.path.relpath(out, ROOT))
    report([out])


def ep_allow(st):
    return float(getattr(st, "head_allow", 0.0))


def report(paths):
    import numpy as np
    for p in paths:
        d = json.load(open(p))
        eps = d["episodes"]
        if not eps:
            continue
        n = len(eps)
        dt = eps[0]["dt"]
        steps = sum(e["steps"] for e in eps)
        keys = sorted({k for e in eps for k in e["sums"]}, key=lambda k: (k in COSTS, k))
        print(f"\n== {os.path.basename(p)}  ({d['model']}, {n} eps, {'gate' if d['gate'] else 'train'} dials, "
              f"dt {dt:.4f}, style {np.mean([e['style'] for e in eps]):.2f}, helped {sum(e['helped'] for e in eps)})")
        print(f"   results: {sum(e['success'] for e in eps)} pass, {sum(e['loss'] for e in eps)} A lost, "
              f"{sum(e['trunc'] for e in eps)} time/cut;  mean length {np.mean([e['t'] for e in eps]):.1f} s;  "
              f"return {np.mean([e['ret'] for e in eps]):.1f} (disc {np.mean([e['dret'] for e in eps]):.1f})")
        print(f"   {'term':14s} {'sum/ep':>8s} {'disc/ep':>8s} {'per s':>8s} {'share|.|':>8s}")
        tot_abs = sum(abs(np.mean([e['sums'].get(k, 0.0) for e in eps])) for k in keys)
        for k in keys:
            s = np.mean([e["sums"].get(k, 0.0) for e in eps])
            ds = np.mean([e["dsums"].get(k, 0.0) for e in eps])
            per_s = sum(e["sums"].get(k, 0.0) for e in eps) / (steps * dt) if k != "outcome" else float("nan")
            print(f"   {k:14s} {s:8.2f} {ds:8.2f} {per_s:8.3f} {100 * abs(s) / max(tot_abs, 1e-9):7.1f}%")
        hr = np.mean([e["head_raw_mean"] for e in eps])
        ha = np.mean([e["head_avg_mean"] for e in eps])
        print(f"   head: raw cost/step {hr:.2f} (median {np.mean([e['head_raw_p50'] for e in eps]):.2f}), window avg "
              f"{ha:.2f} vs allow {eps[0]['head_allow']:.2f}, over the allowance {100 * np.mean([e['head_over'] for e in eps]):.0f}% of steps")
        if "head_ms2" in eps[0]:
            q = np.mean([e["head_ms2"] for e in eps], axis=0)
            print(f"   head acc m/s^2 p10/25/50/75/90: " + " / ".join(f"{x:.1f}" for x in q) +
                  f"; steps at the cap (10 m/s^2): {100 * np.mean([e['head_capped'] for e in eps]):.0f}%")
        pays = np.concatenate([np.array(e["style_pay"]) for e in eps])
        pos = pays[pays > 1e-6]
        print(f"   slot shaping (style term): >0 on {100 * len(pos) / max(len(pays), 1):.0f}% of steps, "
              f"mean when >0 {pos.mean() if len(pos) else 0:.4f}, p90 {np.percentile(pos, 90) if len(pos) else 0:.4f}, "
              f"max {pays.max():.3f}; negative steps {100 * np.mean(pays < -1e-6):.0f}%")
        fp = eps[0].get("full_pay")
        if fp is not None and eps[0].get("stay_pay") is not None:
            print(f"   win would pay {eps[0]['win_bonus'] + fp / (1 - d['gamma']):.1f} (bonus {eps[0]['win_bonus']:.0f} + "
                  f"full pay {fp:.3f}/step); stay pay {eps[0]['stay_pay']:.3f}/step")
        descs = sorted({k for e in eps for k in e["desc"] if k != "reached"})
        if descs:
            print("   " + "  ".join(f"{k} {np.mean([e['desc'].get(k, 0.0) for e in eps]):.2f}" for k in descs))
        hows = {}
        for e in eps:
            hows[e["how"]] = hows.get(e["how"], 0) + 1
        print("   endings: " + ", ".join(f"{k} {v}" for k, v in sorted(hows.items(), key=lambda x: -x[1])))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    from sumo.runs import add_policy_args
    add_policy_args(ap)
    ap.add_argument("--stage", default=None, help="another stage than the run's (a rehearsed one)")
    ap.add_argument("--goal", default=None)
    ap.add_argument("--n", type=int, default=12)
    ap.add_argument("--seed", type=int, default=11000)
    ap.add_argument("--unassisted", action="store_true")
    ap.add_argument("--median", action="store_true")
    ap.add_argument("--out", default=None)
    ap.add_argument("--report", nargs="*", default=None, help="print the tables of saved batches (globs)")
    args = ap.parse_args()
    if args.report is not None:
        report(sorted(p for g in args.report for p in glob.glob(g)))
        return
    play(args)


if __name__ == "__main__":
    main()
