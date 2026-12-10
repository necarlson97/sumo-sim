"""Is the policy running out of room? A capacity / interference reading of one snapshot.

  .venv\\Scripts\\python.exe scripts\\capacity_check.py                    # the ladder's current rung, latest.zip
  .venv\\Scripts\\python.exe scripts\\capacity_check.py --run median_run --which best --steps 4096
  .venv\\Scripts\\python.exe scripts\\capacity_check.py --model F:\\snap\\latest.zip --run median_run
  .venv\\Scripts\\python.exe scripts\\capacity_check.py --history             # every saved report, one line each

Plays the rung's own stage and each stage it rehearses (as train.py's workers build them:
the rung's dials and progress for its own, finished rungs or rehearse_dials.json for the
rehearsed, the run's wrestler, the rung's body dial), `--steps` steps each with the
policy's own action noise, then reads off the network:

- **dead / flat units**, per hidden layer of actor and critic over all stages pooled.
  Dead: ReDo's score (a unit's mean |activation| over its layer's mean) under 0.1.
  Flat: its activation's std under 5% of its layer's mean std (with ELU a unit stuck on
  the negative side reads -1 always: not dead by ReDo, but carrying nothing). Stuck: under
  -0.99 on 99% of samples, ELU's floor, where almost no gradient gets through. All mean
  width the network has stopped using; rising rung by rung is plasticity loss (the fix is
  resetting those units, not a wider net).
- **stage-private units**: units that vary in exactly one stage. Many, and shrinking
  shared ones, mean stages are being packed into separate corners of the net.
- **effective rank** of the last hidden layer (128 wide): srank (Kumar et al. 2021: the
  fewest singular values holding 99% of their sum, features centred) pooled and per
  stage. Falling while stages are added: the features collapsing.
- **critic explained variance** per stage, on GAE returns from these rollouts (the
  critic usually saturates before the actor: one head predicting every stage's returns).
- **gradient conflict**: each stage's PPO policy gradient (surrogate at ratio 1, advantages
  normalised per stage, as a minibatch sees them) and value gradient, and the cosine
  between every pair. `self` is the cosine between the two halves of a stage's own batch:
  the noise floor. A pair only means something next to that; a stage whose gradient
  points against the others' sum (`vs rest` < 0) is fighting them for the same weights.
  At 2048 steps the `self` cosines run -0.5..0.5 (one or two episodes a stage): the pairs
  are within noise there; use --steps 16384 or more (and fewer --stages) to read them.

With ELU, ReDo's "dead" stays 0 (a unit pinned at -1 has |activation| 1): `stuck` is the
count that matters. On the median ladder (2026-11-24) the actor's last layer went from
18 stuck of 128 (stand_perturbed) to 112 (crouch_walk on), srank 83 -> 16: since then the
action head reads 16 features.

How to read it over time (runs/capacity/*.json, `--history`): a seesaw in the ladder log
(the new rung gains as rehearsed stages slip, and back) together with negative `vs rest`
cosines is interference; with dead / flat units climbing it is plasticity loss; with
neither, but specialists beating the generalist and a distilled wider student beating a
same-size one, it is capacity.

Runs below normal priority, so it can run beside the ladder. Deterministic per --seed.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

OUT = os.path.join(ROOT, "runs", "capacity")
DEAD_TAU = 0.1      # ReDo score under this: dead
FLAT_TAU = 0.05     # std under this share of the layer's mean std: flat
SRANK_DELTA = 0.01


def rung_setup(run: str) -> dict:
    """The rung's own stage, its rehearsed stages and its rehearse_dials.json: from the last
    `train` line in ladder.log for this run, else the ladder's rehearse list."""
    import ladder
    from live import parse_run
    from sumo import run_dirs
    wrestler, stage = parse_run(run)
    rehearse, dials_file = None, None
    log = os.path.join(ROOT, "runs", "ladder.log")
    if os.path.exists(log):
        for line in reversed(open(log, encoding="utf-8", errors="replace").read().splitlines()):
            if f"--run-name {run} " in line and "--stage" in line:
                toks = line.split()
                if "--rehearse" in toks:
                    rehearse = toks[toks.index("--rehearse") + 1].split(",")
                if "--rehearse-dials" in toks:
                    dials_file = toks[toks.index("--rehearse-dials") + 1]
                break
    if rehearse is None:
        rehearse = list(ladder.BY_STAGE.get(stage, {}).get("rehearse", []))
    if dials_file is None:
        p = os.path.join(run_dirs.path(run), "rehearse_dials.json")
        dials_file = p if os.path.exists(p) else None
    return {"wrestler": wrestler, "stage": stage, "rehearse": rehearse, "dials_file": dials_file}


def make_env(stage: str, own: bool, setup: dict, run: str):
    import ladder
    from sumo import difficulty as diff_mod, roster, run_dirs
    from sumo.env import SumoEnv
    state = diff_mod.load(run_dirs.path(run)) or {}
    vals = dict(state.get("values", {}))
    env_kwargs = {}
    if setup["wrestler"]:
        env_kwargs["athletes"] = [roster.resolve_athlete(setup["wrestler"])]
    if vals.get("body", 0) > 0:
        env_kwargs["body_difficulty"] = vals["body"]
    if own:
        kw = {"push_scale": vals["push"]} if "push" in vals else {}
        rung = ladder.BY_STAGE.get(stage, {})
        if rung.get("opponent"):
            opp = ladder.best_of(rung["opponent"])
            if opp:
                kw["opponent_path"] = opp
        env = SumoEnv(stage, stage_kwargs=kw, **env_kwargs)
        if vals:
            env.set_dials(vals)
        env.set_progress(10 ** 12)        # well into the rung (bench_env's choice)
    else:
        env = SumoEnv(stage, rehearsal=True, **env_kwargs)
        if setup["dials_file"] and os.path.exists(setup["dials_file"]):
            with open(setup["dials_file"]) as f:
                sd = {k: v for k, v in json.load(f).items() if k == stage}
            if sd:
                env.set_stage_dials(sd)
    return env


def rollout(env, fp, steps: int, seed: int, gamma=0.99, lam=0.95):
    """`steps` steps with the policy's sampling noise; normalised obs, actions and GAE
    advantages / returns in the critic's (normalised-reward) units."""
    import numpy as np
    import torch
    pol = fp.model.policy
    lo, hi = float(env.action_space.low.min()), float(env.action_space.high.max())  # (older policies' width differs)
    obs, _ = env.reset(seed=seed)
    O, A, R, V, TERM, BOOT, EP = [], [], [], [], [], [], []
    ep, n_ep, ep_ret, rets = 0, 0, 0.0, []
    with torch.no_grad():
        for _ in range(steps):
            o = fp._norm(obs)
            t = torch.as_tensor(o[None])
            dist = pol.get_distribution(t)
            a = dist.sample()[0].numpy()
            v = float(pol.predict_values(t)[0, 0])
            obs, r, term, trunc, _ = env.step(np.clip(a, lo, hi))
            O.append(o); A.append(a); R.append(r / fp.ret_scale); V.append(v); EP.append(ep)
            ep_ret += r
            boot = 0.0
            if trunc and not term:
                boot = float(pol.predict_values(torch.as_tensor(fp._norm(obs)[None]))[0, 0])
            TERM.append(term or trunc); BOOT.append(boot)
            if term or trunc:
                rets.append(ep_ret); ep_ret = 0.0; ep += 1
                obs, _ = env.reset()
        last_v = float(pol.predict_values(torch.as_tensor(fp._norm(obs)[None]))[0, 0])
    R, V = np.array(R), np.array(V)
    adv = np.zeros_like(R)
    g = 0.0
    for k in reversed(range(len(R))):
        if TERM[k]:
            nv, g = BOOT[k], 0.0
        else:
            nv = V[k + 1] if k + 1 < len(R) else last_v
        delta = R[k] + gamma * nv - V[k]
        g = delta + gamma * lam * g
        adv[k] = g
    return {"obs": np.array(O, np.float32), "act": np.array(A, np.float32), "adv": adv,
            "ret": adv + V, "val": V, "ep": np.array(EP), "episodes": ep, "ep_returns": rets}


def features(fp, obs):
    """Each ELU's output, actor and critic: {"pi0": (n, 512), ...}."""
    import torch
    out = {}
    mlp = fp.model.policy.mlp_extractor
    from sumo.policy_net import is_moe
    if is_moe(fp.model.policy):      # the multi-expert actor: the gate's hidden layers, then each expert's
        import torch.nn.functional as F
        with torch.no_grad():
            x = torch.as_tensor(obs)
            g = x[:, mlp.gate_cols]
            k = 0
            for layer in mlp.gate:
                g = layer(g)
                if isinstance(layer, torch.nn.SiLU):
                    out[f"pi_gate{k}"] = g.numpy().copy()
                    k += 1
            B = x.shape[0]
            h = mlp.expert_in(x[:, mlp.expert_cols]).view(B, mlp.E, mlp.hs[0])
            hs = [F.silu(F.layer_norm(h, (mlp.hs[0],)) * mlp.ln_g[0] + mlp.ln_b[0])]
            for i, (w, b) in enumerate(zip(mlp.w, mlp.b)):
                h = torch.einsum("beh,eho->beo", hs[-1], w) + b
                hs.append(F.silu(F.layer_norm(h, (mlp.hs[i + 1],)) * mlp.ln_g[i + 1] + mlp.ln_b[i + 1]))
            for i, h in enumerate(hs):
                for e in range(mlp.E):
                    out[f"pi_x{e}_{i}"] = h[:, e].numpy().copy()
            out["pi_weights"] = mlp.weights(x).numpy().copy()     # (last pi: srank of the blend per stage)
            v = x
            k = 0
            for layer in mlp.value_net:
                v = layer(v)
                if not isinstance(layer, torch.nn.Linear):
                    out[f"vf{k}"] = v.numpy().copy()
                    k += 1
        return out
    with torch.no_grad():
        for tag, net in (("pi", mlp.policy_net), ("vf", mlp.value_net)):
            x = torch.as_tensor(obs)
            k = 0
            for layer in net:
                x = layer(x)
                if not isinstance(layer, torch.nn.Linear):
                    out[f"{tag}{k}"] = x.numpy().copy()
                    k += 1
    return out


def srank(h, delta=SRANK_DELTA) -> int:
    import numpy as np
    x = (h - h.mean(0)).astype(np.float64)
    s = np.sqrt(np.clip(np.linalg.eigvalsh(x.T @ x), 0.0, None))[::-1]   # (singular values, cheaply)
    c = np.cumsum(s) / max(s.sum(), 1e-12)
    return int(np.searchsorted(c, 1.0 - delta) + 1)


def grads(fp, ro, idx):
    """Flattened policy-gradient and value-gradient vectors on rows `idx`."""
    import numpy as np
    import torch
    from sumo.env import ACTOR_OBS_DIM
    pol = fp.model.policy
    obs = torch.as_tensor(ro["obs"][idx])
    act = torch.as_tensor(ro["act"][idx])
    adv = ro["adv"][idx]
    adv = torch.as_tensor(((adv - adv.mean()) / (adv.std() + 1e-8)).astype(np.float32))
    ret = torch.as_tensor(ro["ret"][idx].astype(np.float32))
    from sumo.policy_net import actor_params, critic_params, first_layers
    pi_params, vf_params = actor_params(pol), critic_params(pol)
    pol.zero_grad(set_to_none=True)
    values, logp, _ = pol.evaluate_actions(obs, act)
    (-(logp * adv).mean()).backward(retain_graph=True)
    for lin, lcols, _ in first_layers(pol, roles=("pi",)):
        if lin.weight.grad is not None and (lcols >= ACTOR_OBS_DIM).any():
            lin.weight.grad[:, torch.as_tensor(np.flatnonzero(lcols >= ACTOR_OBS_DIM))] = 0.0   # (train.py mask_privileged)
    gp = torch.cat([p.grad.flatten() for p in pi_params if p.grad is not None]).numpy().copy()
    pol.zero_grad(set_to_none=True)
    ((values.flatten() - ret) ** 2).mean().backward()
    gv = torch.cat([p.grad.flatten() for p in vf_params if p.grad is not None]).numpy().copy()
    pol.zero_grad(set_to_none=True)
    return gp, gv


def cos(a, b) -> float:
    import numpy as np
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12))


def analyse(fp, ros: dict) -> dict:
    import numpy as np
    stages = list(ros)
    feats = {s: features(fp, ro["obs"]) for s, ro in ros.items()}
    layers = list(next(iter(feats.values())))
    rep = {"layers": {}, "stages": {}}
    for L in layers:
        H = np.concatenate([feats[s][L] for s in stages])
        mabs = np.abs(H).mean(0)
        sd = H.std(0)
        dead = mabs / max(mabs.mean(), 1e-12) < DEAD_TAU
        flat = sd / max(sd.mean(), 1e-12) < FLAT_TAU
        stuck = (H < -0.99).mean(0) > 0.99          # ELU pinned at -1: no gradient through it
        varies = np.array([feats[s][L].std(0) / max(sd.mean(), 1e-12) >= FLAT_TAU for s in stages])
        n_var = varies.sum(0)
        private = {s: int((varies[i] & (n_var == 1)).sum()) for i, s in enumerate(stages)}
        rep["layers"][L] = {"width": int(H.shape[1]), "dead": int(dead.sum()), "flat": int(flat.sum()), "stuck": int(stuck.sum()),
                            "shared": int((n_var == len(stages)).sum()), "private": private,
                            "srank": srank(H)}
    last = {k: [L for L in layers if L.startswith(k)][-1] for k in ("pi", "vf")}
    halves, gps, gvs = {}, {}, {}
    for s, ro in ros.items():
        n = len(ro["obs"])
        ev = 1.0 - np.var(ro["ret"] - ro["val"]) / max(np.var(ro["ret"]), 1e-12)
        gp, gv = grads(fp, ro, np.arange(n))
        gp1, gv1 = grads(fp, ro, np.arange(n // 2))
        gp2, gv2 = grads(fp, ro, np.arange(n // 2, n))
        gps[s], gvs[s] = gp, gv
        rep["stages"][s] = {"steps": n, "episodes": int(ro["episodes"]),
                            "mean_return": float(np.mean(ro["ep_returns"])) if ro["ep_returns"] else None,
                            "explained_variance": float(ev),
                            "srank_pi": srank(feats[s][last["pi"]]), "srank_vf": srank(feats[s][last["vf"]]),
                            "pi_grad_norm": float(np.linalg.norm(gp)), "vf_grad_norm": float(np.linalg.norm(gv)),
                            "pi_self": cos(gp1, gp2), "vf_self": cos(gv1, gv2)}
    for kind, G in (("pi", gps), ("vf", gvs)):
        unit = {s: g / (np.linalg.norm(g) + 1e-12) for s, g in G.items()}
        rep[f"{kind}_cos"] = {a: {b: cos(G[a], G[b]) for b in stages} for a in stages}
        for s in stages:
            rest = sum(unit[t] for t in stages if t != s) if len(stages) > 1 else unit[s]
            rep["stages"][s][f"{kind}_vs_rest"] = cos(G[s], rest)
        off = [rep[f"{kind}_cos"][a][b] for i, a in enumerate(stages) for b in stages[i + 1:]]
        rep[f"{kind}_conflict_share"] = float(np.mean([c < 0 for c in off])) if off else 0.0
        rep[f"{kind}_mean_cos"] = float(np.mean(off)) if off else 1.0
    return rep


def short(s: str) -> str:
    return s if len(s) <= 15 else s[:14] + "~"


def print_report(rep: dict):
    print(f"\n{rep['model']}  ({rep['timesteps'] / 1e6:.1f} M steps, {len(rep['stages'])} stages, "
          f"{rep['steps']} steps each)")
    print("\nlayer   width  dead  flat  stuck  shared  srank   private (units varying in one stage only)")
    for L, d in rep["layers"].items():
        priv = ", ".join(f"{short(s)} {n}" for s, n in d["private"].items() if n)
        print(f"{L:6s} {d['width']:6d} {d['dead']:5d} {d['flat']:5d} {d.get('stuck', 0):6d} {d['shared']:7d} {d['srank']:6d}   {priv or '-'}")
    print("\nstage            episodes  return   expl.var  srank pi/vf   pi: self  vs rest   vf: self  vs rest")
    for s, d in rep["stages"].items():
        r = f"{d['mean_return']:8.1f}" if d["mean_return"] is not None else "       -"
        print(f"{short(s):16s} {d['episodes']:8d} {r}   {d['explained_variance']:7.2f}   {d['srank_pi']:4d} /{d['srank_vf']:4d}"
              f"   {d['pi_self']:8.2f} {d['pi_vs_rest']:8.2f}   {d['vf_self']:8.2f} {d['vf_vs_rest']:8.2f}")
    stages = list(rep["stages"])
    print("\npolicy-gradient cosines (row vs column; the diagonal is each stage's own halves)")
    print(" " * 16 + "".join(f"{i:>6d}" for i in range(len(stages))))
    for i, a in enumerate(stages):
        row = "".join(f"{(rep['stages'][a]['pi_self'] if a == b else rep['pi_cos'][a][b]):6.2f}" for b in stages)
        print(f"{i:2d} {short(a):13s}{row}")
    print(f"\npairs pulling against each other: policy {rep['pi_conflict_share']:.0%} (mean cos {rep['pi_mean_cos']:+.2f}),"
          f" value {rep['vf_conflict_share']:.0%} (mean cos {rep['vf_mean_cos']:+.2f})")


def history():
    rows = []
    for p in sorted(glob.glob(os.path.join(OUT, "*.json"))):
        with open(p) as f:
            r = json.load(f)
        rows.append(r)
    rows.sort(key=lambda r: r["written"])
    print("written              snapshot              M steps  stages  dead pi/vf  flat pi/vf  stuck pi/vf  srank pi/vf  "
          "min EV  pi conflict  vf conflict")
    for r in rows:
        L = r["layers"]
        pis = [d for k, d in L.items() if k.startswith("pi")]
        vfs = [d for k, d in L.items() if k.startswith("vf")]
        ev = min(d["explained_variance"] for d in r["stages"].values())
        print(f"{r['written']:20s} {(os.path.basename(os.path.dirname(r['model'])) + '/' + os.path.basename(r['model'])[:-4])[-21:]:21s} {r['timesteps'] / 1e6:8.1f} {len(r['stages']):7d}"
              f"  {sum(d['dead'] for d in pis):4d}/{sum(d['dead'] for d in vfs):<5d}"
              f" {sum(d['flat'] for d in pis):4d}/{sum(d['flat'] for d in vfs):<5d}"
              f" {sum(d.get('stuck', 0) for d in pis):4d}/{sum(d.get('stuck', 0) for d in vfs):<5d}"
              f"  {pis[-1]['srank']:4d}/{vfs[-1]['srank']:<6d} {ev:6.2f}"
              f"  {r['pi_conflict_share']:10.0%}  {r['vf_conflict_share']:10.0%}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", default=None, help="run folder (default: the ladder's current rung)")
    ap.add_argument("--which", default="latest", choices=["best", "latest"])
    ap.add_argument("--model", default=None, help="a policy zip (its _vecnormalize.pkl beside it); --run still "
                    "picks the stages")
    ap.add_argument("--stages", default=None, help="comma-separated stages to play (default: the rung's own and "
                    "the ones it rehearses)")
    ap.add_argument("--steps", type=int, default=2048, help="steps per stage")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--history", action="store_true", help="print every saved report, one line each, and quit")
    ap.add_argument("--no-save", action="store_true")
    args = ap.parse_args()
    if args.history:
        return history()

    from live import current_ladder_run, lower_priority
    lower_priority()
    import torch
    torch.set_num_threads(2)
    torch.manual_seed(args.seed)
    from sumo import run_dirs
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
    ros = {}
    for i, st in enumerate(stages):
        t0 = time.time()
        env = make_env(st, st == setup["stage"], setup, run)
        ros[st] = rollout(env, fp, args.steps, args.seed + 1000 * i)
        print(f"  {st}: {ros[st]['episodes']} episodes in {time.time() - t0:.0f} s", flush=True)
        env.close()
    rep = analyse(fp, ros)
    rep.update({"run": run, "model": zp, "timesteps": int(fp.model.num_timesteps), "steps": args.steps,
                "seed": args.seed, "written": time.strftime("%Y-%m-%d %H:%M:%S")})
    print_report(rep)
    if not args.no_save:
        os.makedirs(OUT, exist_ok=True)
        tag = f"{os.path.basename(os.path.dirname(zp))}_{os.path.splitext(os.path.basename(zp))[0]}"
        p = os.path.join(OUT, f"{tag}_{rep['timesteps'] // 10 ** 6}M"
                         + (f"_{len(stages)}st" if args.stages else "") + ".json")
        with open(p, "w") as f:
            json.dump(rep, f, indent=1)
        print(f"\nsaved {p}")


if __name__ == "__main__":
    main()
