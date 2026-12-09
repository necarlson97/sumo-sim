"""label_fit.py: fit a policy to one drill type's DAgger label offline, holding everything else it does in place,
and check the result against the policy it came from (2026-12-08, strike; docs/experiments.md "Imitation has barely
pulled since the noise shrink").

Why: in training a label's pull is a target clipped to IMITATE_STEP (0.25) noise stds per rollout, ~20 Adam steps,
summed with PPO and every other row; with the noise at 0.038 strike's grip label moved 0.05 in 5M steps. Fitted
offline (Adam on the label rows, the other types' actions anchored) the grip reached the label in ~2000 steps and the
policy struck open-handed unhelped (11 of 32 wins, from 0).

    label_fit.py fit   [--model Z] [--goal strike] [--n 16] [--anchor-n 6] [--steps 2000] [--lr 1e-5] [--anchor W] [--out DIR]
    label_fit.py check [--out DIR] [--probe-n 32] [--workers 6]

fit: from MODEL (default the live run's latest.zip), runs the rung's episodes (drills_advanced, the run's own body
randomization and per-type dials as training draws them) with the policy as it is, and collects
  - GOAL's label rows from unhelped GOAL episodes (Stage.label_help: the observation with the row's inputs put in,
    the label's action and mask),
  - anchor states: every other episode type of the rung, and every rehearsed stage at its dials' tops (as the
    rehearsal workers see it), with the policy's mean action there,
each with its mirror image (sumo/mirror.py OBS / ACT on the raw observation), so the fit stays left-right symmetric.
Then Adam on  label gap^2 (masked dims) + ANCHOR_TOTAL x the sets' mean anchor gap^2 (all dims), a fifth of each set's states held out,
and saves DIR/latest.zip (+ _vecnormalize.pkl, rung_start.txt copied) and DIR/fit.json (the fit's curve, per anchor
set the held-out drift in action units and in noise stds).

check: the rule, fixed before any result (2026-12-08). Rows "base" (MODEL) and "fit", under the ladder's switches:
  - GOAL unhelped at the gate's dials (runs/probe/open/strike_open.py for strike, seeds 7000..): open-blow episodes
    fit - base >= probe_n / 4;
  - the rung's gate eval (ladder._regress_one, the gate's episodes): not worse at McNemar p < 0.05;
  - the rehearsed stages' gate evals pooled: not worse at McNemar p < 0.05.
Prints {"pass": bool, "why": ...} and writes DIR/check.json. Putting the fit into the live run is left to a person
(archive the live run as runs/<run>_vN with a NOTE, as ever)."""
import argparse
import copy
import json
import os
import pickle
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "scripts")]
import sumo  # noqa: F401  (opts out of power throttling)
import numpy as np

STAGE = "drills_advanced"
RUN = "median_drills_advanced"
WRESTLER = "median"
LIVE = os.path.join(ROOT, "runs", "_live", RUN)
ANCHOR_TOTAL = 10.8       # the anchors' weight, shared over the sets (2026-12-08's trial: 3 sets at 3.6)


def _norm_rows(pol, raw):
    return pol._norm(np.asarray(raw, dtype=np.float32))


def collect(args, pol):
    import ladder
    from sumo import roster
    from sumo.env import SumoEnv
    from sumo import difficulty as difficulty_mod
    from sumo.mirror import ACT, OBS
    os.environ["SUMO_WRESTLER"] = WRESTLER
    ladder.WRESTLER = WRESTLER
    rung = ladder.BY_STAGE[STAGE]
    ath = [roster.resolve_athlete(WRESTLER)]

    def run(env, n, seed0, goal=None, helped=None, rows=None):
        raws, acts = [], []
        if goal is not None:
            env.stage.set_goal(goal)
        if helped is not None:
            env.stage.force_helped = helped
        for i in range(n):
            obs, _ = env.reset(seed=seed0 + i)
            if helped is not None and hasattr(env.stage, "_helped"):
                env.stage._helped = helped
            while True:
                act = env.drive(0, pol, obs)
                o = np.array(obs, dtype=np.float32)
                obs, r, term, trunc, info = env.step(act)
                imi = info.get("imitate")
                if rows is not None:
                    if imi and imi.get("label"):
                        o = o.copy()
                        o[imi["idx"]] = imi["vals"]
                        rows.append((o, np.asarray(imi["action"], np.float32), np.asarray(imi["mask"], np.float32)))
                else:
                    raws.append(o)
                if term or trunc:
                    break
        return raws

    env = SumoEnv(STAGE, record=False, athletes=ath)
    env.set_body_difficulty(ladder.body_difficulty(rung))
    d = {k: v for k, v in ladder.dials(rung).items() if k != "body"}
    env.set_dials(difficulty_mod.dial_values(d, ladder.rung_difficulty(rung)))
    per = (difficulty_mod.load(ladder.run_dir(STAGE)) or {}).get("types")
    if per:
        env.set_type_dials({t: dict(e.get("values", {})) for t, e in per.items()})
    rows = []
    run(env, args.n, 7000, goal=args.goal, helped=False, rows=rows)
    types = [t for t in json.load(open(os.path.join(LIVE, "teacher.json")))["nominal"] if t != args.goal]
    sets = {}
    for t in types:
        sets[t] = run(env, args.anchor_n, 8000, goal=t)
        print(f"  {t}: {len(sets[t])} states", flush=True)
    env.stage.force_helped = None
    env.stage.set_goal(None)
    for s in [r for r in rung.get("rehearse", []) if not ladder.retired(r)]:
        e2 = SumoEnv(s, record=False, athletes=ath)
        r2 = ladder.BY_STAGE.get(s, {})
        if r2:
            e2.set_body_difficulty(ladder.body_difficulty(r2) if os.path.exists(os.path.join(ladder.run_dir(s), "difficulty.json")) else 1.0)
        sets["stage:" + s] = run(e2, args.anchor_n, 9000)
        print(f"  stage {s}: {len(sets['stage:' + s])} states", flush=True)
    # mirror images (raw observation: OBS works in today's layout, as the env makes it)
    X = [o for o, _, _ in rows] + [OBS(o) for o, _, _ in rows]
    T = [a for _, a, _ in rows] + [ACT(a) for _, a, _ in rows]
    M = [m for _, _, m in rows] + [np.abs(ACT(m)) for _, _, m in rows]
    sets = {k: v + [OBS(o) for o in v] for k, v in sets.items()}
    print(f"{args.goal} label rows {len(rows)} (x2 mirrored)", flush=True)
    return np.array(X), np.array(T), np.array(M), sets


def fit(args):
    import torch as th
    from sumo.opponent import FrozenPolicy
    th.manual_seed(0)
    rng = np.random.default_rng(0)
    pol = FrozenPolicy(args.model)
    X, T, M, sets = collect(args, pol)
    p0 = pol.model.policy
    p = copy.deepcopy(p0)

    def split(n):
        k = rng.permutation(n)
        h = max(1, n // 5)
        return k[h:], k[:h]

    xs = th.as_tensor(_norm_rows(pol, X)); ts = th.as_tensor(T); ms = th.as_tensor(M)
    tr_l, ho_l = split(len(xs))
    A = {}
    with th.no_grad():
        for k, raw in sets.items():
            x = th.as_tensor(_norm_rows(pol, raw))
            keep = th.cat([p0.get_distribution(c).distribution.mean for c in th.split(x, 4096)])
            tr, ho = split(len(x))
            A[k] = (x, keep, tr, ho)
        sd = p0.get_distribution(xs[:2]).distribution.stddev[0]
    opt = th.optim.Adam(p.parameters(), lr=args.lr)
    G = [20, 21] if args.goal == "strike" else None
    curve = []

    def report(step):
        with th.no_grad():
            mu = p.get_distribution(xs[ho_l]).distribution.mean
            lab = float(((((mu - ts[ho_l]) ** 2) * ms[ho_l]).sum() / ms[ho_l].sum()).sqrt())
            drift = {}
            for k, (x, keep, tr, ho) in A.items():
                d = p.get_distribution(x[ho]).distribution.mean - keep[ho]
                drift[k] = (float(d.abs().mean()), float((d.abs() / sd).mean()))
            row = {"step": step, "label_rms": round(lab, 4),
                   "drift_max": round(max(v[0] for v in drift.values()), 4),
                   "drift": {k: [round(a, 4), round(b, 3)] for k, (a, b) in drift.items()}}
            if G:
                row["grip"] = round(float(mu[:, G].mean()), 3)
        curve.append(row)
        print(f"  step {step:5d}  label rms {row['label_rms']:.3f}" + (f"  grip {row['grip']:+.3f}" if G else "") +
              "  drift (action units) " + "  ".join(f"{k.replace('stage:', '')} {v[0]:.3f}" for k, v in row["drift"].items()),
              flush=True)

    report(0)
    for step in range(1, args.steps + 1):
        i = th.as_tensor(rng.choice(tr_l, 1024))
        mu = p.get_distribution(xs[i]).distribution.mean
        loss = (((mu - ts[i]) ** 2) * ms[i]).sum() / ms[i].sum()
        for k, (x, keep, tr, ho) in A.items():
            j = th.as_tensor(rng.choice(tr, 256))
            loss = loss + args.anchor / len(A) * ((p.get_distribution(x[j]).distribution.mean - keep[j]) ** 2).mean()
        opt.zero_grad(); loss.backward(); opt.step()
        if step % max(1, args.steps // 10) == 0:
            report(step)
    os.makedirs(args.out, exist_ok=True)
    pol.model.policy.load_state_dict(p.state_dict())
    pol.model.save(os.path.join(args.out, "latest.zip"))
    base = args.model[:-4]
    shutil.copy(base + "_vecnormalize.pkl", os.path.join(args.out, "latest_vecnormalize.pkl"))
    rs = os.path.join(os.path.dirname(args.model), "rung_start.txt")
    if os.path.exists(rs):
        shutil.copy(rs, os.path.join(args.out, "rung_start.txt"))
    # the base, copied beside it, so check compares against exactly what was fitted
    shutil.copy(args.model, os.path.join(args.out, "base.zip"))
    shutil.copy(base + "_vecnormalize.pkl", os.path.join(args.out, "base_vecnormalize.pkl"))
    json.dump({"model": args.model, "goal": args.goal, "n": args.n, "anchor_n": args.anchor_n, "steps": args.steps,
               "lr": args.lr, "anchor": args.anchor, "label_rows": int(len(X)), "sets": {k: len(v) for k, v in sets.items()},
               "curve": curve}, open(os.path.join(args.out, "fit.json"), "w"), indent=1)
    print("saved", args.out)


def check(args):
    import ab_queue
    from sumo import ab
    import ladder
    rung = ladder.BY_STAGE[STAGE]
    sw = ab_queue.read_json(ab_queue.SWITCHES_FILE, {})
    rows = {"base": (os.path.join(args.out, "base.zip"), sw), "fit": (os.path.join(args.out, "latest.zip"), sw)}
    reh = [r for r in rung.get("rehearse", []) if not ladder.retired(r)]
    evals = [{"name": s, "stage": s} for s in [STAGE] + reh]
    res = {"rows": {k: {} for k in rows}, "evals": ab_queue.evaluate(args.out, evals, rows, WRESTLER, workers=args.workers)}
    goal = json.load(open(os.path.join(args.out, "fit.json")))["goal"]
    probe = {}
    if goal == "strike":
        for row, (z, s) in rows.items():
            js = os.path.join(args.out, f"probe_{row}.json")
            if not os.path.exists(js):
                import subprocess
                subprocess.run([ab_queue.PY, os.path.join(ROOT, "runs", "probe", "open", "strike_open.py"), z,
                                str(args.probe_n), js, "7000"], cwd=ROOT, env=ab_queue.env_for(s, WRESTLER, human=True))
            probe[row] = json.load(open(js))
    op = {r: probe[r]["open_eps"] for r in probe} if probe else {}
    more = (op.get("fit", 0) - op.get("base", 0)) >= args.probe_n / 4 if op else False
    rung_f = ab.flips(res, STAGE, "fit", "base")
    pool = ab.pooled(res, "fit", "base", skip=(STAGE,))
    bad_rung, bad_reh = ab.worse(rung_f, 0.05), ab.worse(pool, 0.05)
    ok = more and not bad_rung and not bad_reh
    why = ("open blows up, rung and rehearsals held" if ok else
           f"open-blow episodes {op.get('fit')} vs {op.get('base')} (needs +{args.probe_n / 4:g})" if not more else
           f"{STAGE} worse: {rung_f['gained']} vs {rung_f['lost']}, p {rung_f['p']:.3f}" if bad_rung else
           f"rehearsed stages pooled worse: {pool['gained']} vs {pool['lost']}, p {pool['p']:.3f}")
    out = {"pass": ok, "why": why, "open_eps": op,
           "label": {r: probe[r].get("label") for r in probe},
           "success": {ev["name"]: {r: res["evals"][ev["name"]][r]["success"] for r in rows} for ev in evals},
           "rung": rung_f, "rehearsed_pooled": pool,
           "per_stage": {ev["name"]: (lambda f: (f["gained"], f["lost"]))(ab.flips(res, ev["name"], "fit", "base"))
                         for ev in evals}}
    json.dump(out, open(os.path.join(args.out, "check.json"), "w"), indent=1)
    print(json.dumps(out))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["fit", "check"])
    ap.add_argument("--model", default=os.path.join(LIVE, "latest.zip"))
    ap.add_argument("--goal", default="strike")
    ap.add_argument("--n", type=int, default=16, help="GOAL episodes whose label rows are fitted")
    ap.add_argument("--anchor-n", type=int, default=6, help="episodes per anchor set")
    ap.add_argument("--steps", type=int, default=2000)
    ap.add_argument("--lr", type=float, default=1e-5)
    ap.add_argument("--anchor", type=float, default=ANCHOR_TOTAL, help="the anchors' total weight")
    ap.add_argument("--out", default=os.path.join(ROOT, "runs", "label_fit", "strike"))
    ap.add_argument("--probe-n", type=int, default=32)
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()
    args.model = os.path.abspath(args.model)
    args.out = os.path.abspath(args.out)
    if args.cmd == "fit":
        snap = os.path.join(args.out, "_snap")           # the live latest.zip changes while the ladder trains
        if args.model.startswith(LIVE):
            os.makedirs(snap, exist_ok=True)
            for f in ("latest.zip", "latest_vecnormalize.pkl", "rung_start.txt"):
                shutil.copy(os.path.join(os.path.dirname(args.model), f), os.path.join(snap, f))
            args.model = os.path.join(snap, "latest.zip")
        fit(args)
    else:
        check(args)


if __name__ == "__main__":
    main()
