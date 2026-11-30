"""Reset a snapshot's stuck units (sumo/unit_reset.py) and check the policy still does what it did.

  .venv\\Scripts\\python.exe scripts\\unit_reset_check.py                         # the ladder's rung, latest.zip
  .venv\\Scripts\\python.exe scripts\\unit_reset_check.py --run median_run --which best --steps 2048
  .venv\\Scripts\\python.exe scripts\\unit_reset_check.py --model F:\\snap\\latest.zip --run median_run --out F:\\snap\\reset.zip

Plays the rung's stage and the ones it rehearses (capacity_check.py's setup) with the
snapshot, finds and resets the stuck units on the first half of each stage's steps, then
compares the reset copy's mean actions and values with the original's on the second half
(held out) and on the first. Prints the units reset per layer, the largest and mean changes,
the stuck counts and the last layers' effective rank before and after (on held-out steps),
and saves the reset copy with its _vecnormalize.pkl (and rung_start.txt) beside it, default
runs/unit_reset/<run>_<which>_reset.zip. Exits 1 if the held-out KL between the old and new action distributions passes --max-kl
on any step (default 0.03, PPO's target_kl: what one update moves it by) or --mean-kl on
average (1e-4), or the value moves more than --max-value (normalised return units).
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def outputs(policy, obs):
    """Mean actions and values on `obs`."""
    import torch
    with torch.no_grad():
        t = torch.as_tensor(obs)
        return (policy.get_distribution(t).distribution.mean.numpy(),
                policy.predict_values(t)[:, 0].numpy())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", default=None, help="run folder (default: the ladder's current rung)")
    ap.add_argument("--which", default="latest", choices=["best", "latest"])
    ap.add_argument("--model", default=None, help="a policy zip (its _vecnormalize.pkl beside it); --run still "
                    "picks the stages")
    ap.add_argument("--stages", default=None, help="comma-separated stages (default: the rung's and its rehearsed)")
    ap.add_argument("--steps", type=int, default=1024, help="steps per stage (half to fit, half held out)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--share", type=float, default=None, help="stuck on this share of the fit steps "
                    "(default unit_reset.STUCK_SHARE, every one)")
    ap.add_argument("--max-kl", type=float, default=0.03, help="largest KL (old || new action distribution) on any "
                    "held-out step: PPO's target_kl, what one training update may move it by on average")
    ap.add_argument("--mean-kl", type=float, default=1e-4, help="largest mean KL over the held-out steps")
    ap.add_argument("--max-value", type=float, default=1e-2)
    ap.add_argument("--out", default=None, help="where to save the reset copy (.zip)")
    args = ap.parse_args()

    from live import current_ladder_run, lower_priority
    lower_priority()
    import numpy as np
    import torch
    torch.set_num_threads(2)
    torch.manual_seed(args.seed)
    from stable_baselines3 import PPO
    from capacity_check import make_env, rollout, rung_setup, srank
    from sumo import run_dirs, unit_reset
    from sumo.env import ACTOR_OBS_DIM
    from sumo.opponent import FrozenPolicy

    run = args.run or current_ladder_run()
    if not run:
        raise SystemExit("no --run and no ladder run found")
    setup = rung_setup(run)
    if setup["wrestler"]:
        os.environ["SUMO_WRESTLER"] = setup["wrestler"]
    zp = os.path.abspath(args.model) if args.model else os.path.join(run_dirs.path(run), f"{args.which}.zip")
    fp = FrozenPolicy(zp)
    stages = args.stages.split(",") if args.stages else [setup["stage"]] + [s for s in setup["rehearse"]
                                                                             if s != setup["stage"]]
    print(f"{run}: {zp}\nstages: {', '.join(stages)}", flush=True)
    fit, held = [], {}
    for i, st in enumerate(stages):
        t0 = time.time()
        env = make_env(st, st == setup["stage"], setup, run)
        ro = rollout(env, fp, args.steps, args.seed + 1000 * i)
        env.close()
        half = len(ro["obs"]) // 2
        fit.append(ro["obs"][:half])
        held[st] = ro["obs"][half:]
        print(f"  {st}: {ro['episodes']} episodes in {time.time() - t0:.0f} s", flush=True)
    fit_obs = np.concatenate(fit)
    held_obs = np.concatenate(list(held.values()))

    model = PPO.load(zp, device="cpu")       # (a second copy: the one reset, optimizer and all)
    pol = model.policy
    before_stuck = unit_reset.stuck_units(pol, held_obs)
    h0 = unit_reset.activations(pol, held_obs)
    a0, v0 = outputs(pol, held_obs)
    af0, vf0 = outputs(pol, fit_obs)
    actor_inputs = ACTOR_OBS_DIM if pol.mlp_extractor.policy_net[0].in_features > ACTOR_OBS_DIM else None
    share = unit_reset.STUCK_SHARE if args.share is None else args.share
    counts = unit_reset.reset_units(pol, fit_obs, optimizer=pol.optimizer, seed=args.seed,
                                    actor_inputs=actor_inputs, share=share)
    a1, v1 = outputs(pol, held_obs)
    af1, vf1 = outputs(pol, fit_obs)
    after_stuck = unit_reset.stuck_units(pol, held_obs)
    h1 = unit_reset.activations(pol, held_obs)

    print("\nlayer   width  reset   stuck before -> after (held out)   srank before -> after")
    for tag in ("pi", "vf"):
        for k, n in enumerate(counts[tag]):
            w = h0[tag][k].shape[1]
            print(f"{tag}{k:<5d} {w:6d} {n:6d}   {len(before_stuck[tag][k]):12d} -> {len(after_stuck[tag][k]):<5d}"
                  f"             {srank(h0[tag][k].numpy()):6d} -> {srank(h1[tag][k].numpy())}")

    da, dv = np.abs(a1 - a0), np.abs(v1 - v0)
    dfa, dfv = np.abs(af1 - af0), np.abs(vf1 - vf0)
    print(f"\nmean action change: held out max {da.max():.2e}, mean {da.mean():.2e};  fit max {dfa.max():.2e}")
    print(f"value change:       held out max {dv.max():.2e}, mean {dv.mean():.2e};  fit max {dfv.max():.2e}"
          f"  (normalised units; value std {v0.std():.2f})")
    sig = pol.log_std.exp().detach().numpy()
    kl = ((a1 - a0) ** 2 / (2 * sig ** 2)).sum(1)           # (same std before and after)
    print(f"KL old || new:      held out max {kl.max():.2e}, mean {kl.mean():.2e}; steps over 1e-3: "
          f"{(kl > 1e-3).mean():.2%}  (PPO's target_kl per update: 0.03)")
    print("per stage (held out), largest action / value change / KL:")
    lo = 0
    for st, o in held.items():
        s = slice(lo, lo + len(o))
        lo += len(o)
        print(f"  {st:18s} {da[s].max():.2e} / {dv[s].max():.2e} / {kl[s].max():.2e}")

    out = os.path.abspath(args.out) if args.out else os.path.join(
        ROOT, "runs", "unit_reset", f"{run}_{os.path.splitext(os.path.basename(zp))[0]}_reset.zip")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    model.save(out)
    src_dir = os.path.dirname(zp)
    vn = zp[:-4] + "_vecnormalize.pkl"
    if os.path.exists(vn):
        shutil.copy(vn, out[:-4] + "_vecnormalize.pkl")
    rs = os.path.join(src_dir, "rung_start.txt")
    if os.path.exists(rs) and os.path.abspath(src_dir) != os.path.dirname(out):
        shutil.copy(rs, os.path.join(os.path.dirname(out), "rung_start.txt"))
    print(f"\nsaved {out}")

    bad = kl.max() > args.max_kl or kl.mean() > args.mean_kl or dv.max() > args.max_value
    print("FAIL: the reset changed the policy more than allowed" if bad else "ok: the policy is unchanged within bounds")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
