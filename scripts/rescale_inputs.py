"""Re-measure some observation inputs' normalization and apply it without changing the policy.

  .venv\\Scripts\\python.exe scripts\\rescale_inputs.py --model runs\\_live\\median_run\\latest.zip --dry
  .venv\\Scripts\\python.exe scripts\\rescale_inputs.py --model runs\\_live\\median_run\\latest.zip

Why (2026-12-03): VecNormalize's running stats average every sample since the first rung (~2e9
by the run rung), so blocks added later kept widen_obs_rms's placeholder (mean 0, variance 1)
and reached the network at a fraction of their scale (the opponent's modifiers at ~1/25).

Two kinds of input:
  * static (env.STATIC_OBS_BLOCKS: own and opponent modifiers, sizes, traits): set by the body
    generator, not by play. Measured from `--bodies` draws of two random wrestlers at body
    difficulty 1 with every tag's dependent effect drawn across its whole range (so a
    Tinkerer move later stays in scale), through SumoEnv's own block code; the opponent's
    columns over bouts with an opponent. env.FROZEN_OBS holds them there from now on.
  * dynamic (the rest of `--blocks`): measured from the policy playing the rung's training
    mix (its stage and the rehearsed ones, sampled actions, `--steps` per stage), the run stage
    at `--run-share` of the weight. They keep updating as before.

For each column, sumo/obs_rescale.py moves the stats and compensates in the first layers (and
Adam's moments), so the policy and value are the same functions; checked on the recorded
observations (max action / value change, apart from inputs the old stats clipped at +-10).
The originals are kept beside the model as <name>_prerescale.zip / _prerescale_vecnormalize.pkl.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import pickle
import shutil
import sys
import time

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
os.environ.setdefault("SUMO_WRESTLER", "median")
import sumo  # noqa: E402,F401  (full speed)
from sumo import env as E, roster  # noqa: E402

REHEARSE = "recover,harder_perturbed,strafe,stand_perturbed,walk_backward,walk_perturbed,crouch_walk," \
           "goto_facing,goto_opponent,drills_simple,drills_advanced"


def design_static(n: int, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """Mean and variance of every static column (env.STATIC_OBS_BLOCKS) over `n` random pairs,
    each tag's dependent value uniform over its range; the opponent's over bouts (pairs)."""
    rng = np.random.default_rng(seed)
    base = roster.load_tags()
    env = E.SumoEnv("goto_opponent")
    env.reset(seed=0)
    sl = E.block_slices()
    rows = []
    for _ in range(n):
        tags = copy.deepcopy(base)
        for t in tags.values():
            d = t.get("dependent")
            if d and d.get("range"):
                d["value"] = float(rng.uniform(*d["range"]))
        pair = [roster.random_athlete(rng, 1.0, tags) for _ in range(2)]
        env._built_for = [a for a, _ in pair]
        env._shown = {i: s for i, (_, s) in enumerate(pair)}
        own = np.concatenate([env._body_block(0), env._late_block(0)])
        ob, op = env._opp_blocks(0)
        rows.append(np.concatenate([own, ob, op]))
    X = np.array(rows)
    order = ["body", "hand", "trait", "late", "opp_body", "opp_priv"]     # (_body_block = body, hand, trait)
    cols = np.concatenate([np.arange(sl[b].start, sl[b].stop) for b in order])
    mean, var, span = (np.full(E.OBS_DIM, np.nan) for _ in range(3))
    mean[cols], var[cols] = X.mean(0), X.var(0)
    span[cols] = np.abs(X - X.mean(0)).max(0)
    return mean, var, span


def record(model_path: str, stages: list[str], run_stage: str, steps: int) -> dict[str, np.ndarray]:
    """Raw observations of the policy (sampled actions) playing each stage."""
    from sumo.opponent import FrozenPolicy
    pol = FrozenPolicy(model_path)
    out = {}
    for st in stages:
        env = E.SumoEnv(st, body_difficulty=1.0, rehearsal=(st != run_stage))
        obs, _ = env.reset(seed=1)
        rows, ep = [], 1
        while len(rows) < steps:
            rows.append(obs.copy())
            act = pol.model.predict(pol._norm(obs), deterministic=False)[0]
            obs, _, term, trunc, _ = env.step(act)
            if term or trunc:
                ep += 1
                obs, _ = env.reset(seed=ep)
        out[st] = np.array(rows, dtype=np.float64)
        print(f"  recorded {st}: {len(rows)} steps, {ep} episodes", flush=True)
    return out


def write_weights(src: str, dst: str, model):
    """`src` with its policy weights and optimizer state replaced by `model`'s (everything
    else in the zip byte for byte), written to `dst`."""
    import io
    import zipfile
    import torch
    new = {}
    for name, obj in (("policy.pth", model.policy.state_dict()),
                      ("policy.optimizer.pth", model.policy.optimizer.state_dict())):
        buf = io.BytesIO()
        torch.save(obj, buf)
        new[name] = buf.getvalue()
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            zout.writestr(item, new.get(item.filename, zin.read(item.filename)))


def mix_stats(data: dict[str, np.ndarray], run_stage: str, run_share: float):
    reh = [s for s in data if s != run_stage]
    w = {s: (run_share if s == run_stage else (1.0 - run_share) / max(1, len(reh))) for s in data}
    tot = sum(w.values())
    mean = sum(w[s] * data[s].mean(0) for s in data) / tot
    sq = sum(w[s] * (data[s] ** 2).mean(0) for s in data) / tot
    span = np.max([np.abs(data[s] - mean).max(0) for s in data], axis=0)
    return mean, np.maximum(sq - mean ** 2, 0.0), span


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True, help="a policy zip (its _vecnormalize.pkl beside it)")
    ap.add_argument("--also", default="", help="more policy zips to apply the same new stats to")
    ap.add_argument("--blocks", default="body,trait,late,opp_body,opp_priv,touch,strat,beat",
                    help="blocks to re-measure (static ones from the body generator, the rest from play)")
    ap.add_argument("--stage", default="run")
    ap.add_argument("--rehearse", default=REHEARSE)
    ap.add_argument("--run-share", type=float, default=0.3)
    ap.add_argument("--steps", type=int, default=5000, help="per stage, for the dynamic blocks")
    ap.add_argument("--bodies", type=int, default=20000, help="random pairs, for the static blocks")
    ap.add_argument("--min-ratio", type=float, default=0.5,
                    help="leave a column whose measured std is within this factor of its old std (and mean "
                         "within half a std) alone")
    ap.add_argument("--data", default=None, help="an .npz of recorded raw observations per stage (one array per "
                                                 "stage name) to use instead of recording")
    ap.add_argument("--span-z", type=float, default=5.0,
                    help="each new std at least the largest deviation seen / this, so a sparse input's rare "
                         "values (a strategy one-hot, a grip flag, stamina dropping) land well inside the +-10 "
                         "clip rather than past it")
    ap.add_argument("--dry", action="store_true", help="measure and report, change nothing")
    a = ap.parse_args()

    import torch
    from stable_baselines3 import PPO
    from sumo.frozen_rms import freeze_obs_stats
    from sumo.obs_rescale import rescale

    sl = E.block_slices()
    blocks = [b for b in a.blocks.split(",") if b]
    static = [b for b in blocks if b in E.STATIC_OBS_BLOCKS]
    dynamic = [b for b in blocks if b not in E.STATIC_OBS_BLOCKS]
    want = np.zeros(E.OBS_DIM, bool)
    for b in blocks:
        want[sl[b]] = True
    mean, var, span = (np.full(E.OBS_DIM, np.nan) for _ in range(3))
    if static:
        print(f"static blocks {static}: {a.bodies} random pairs", flush=True)
        m, v, sp = design_static(a.bodies)
        for b in static:
            mean[sl[b]], var[sl[b]], span[sl[b]] = m[sl[b]], v[sl[b]], sp[sl[b]]
    data = None
    stages = [a.stage] + [s for s in a.rehearse.split(",") if s]
    if dynamic or not a.dry:
        if a.data:
            data = dict(np.load(a.data))
            print(f"recorded observations from {a.data}: {', '.join(data)}", flush=True)
        else:
            print(f"recording {len(stages)} stages x {a.steps} steps", flush=True)
            data = record(a.model, stages, a.stage, a.steps)
        m, v, sp = mix_stats(data, a.stage, a.run_share)
        for b in dynamic:
            mean[sl[b]], var[sl[b]], span[sl[b]] = m[sl[b]], v[sl[b]], sp[sl[b]]
    var = np.where(np.isnan(var), np.nan, np.maximum(var, (np.nan_to_num(span) / a.span_z) ** 2))
    from sumo.mirror import OBS, symmetrize_rms

    class _R:                          # (symmetrize the targets like the normalizer)
        pass
    r = _R()
    r.mean, r.var = np.nan_to_num(mean), np.nan_to_num(var)
    symmetrize_rms(r)
    mean = np.where(np.isnan(mean), np.nan, r.mean)
    var = np.where(np.isnan(var), np.nan, r.var)

    with open(a.model[:-4] + "_vecnormalize.pkl", "rb") as f:
        vn = pickle.load(f)
    old_m, old_s = vn.obs_rms.mean.copy(), np.sqrt(vn.obs_rms.var + 1e-8)
    new_s = np.sqrt(np.nan_to_num(var) + 1e-8)
    live = want & ~np.isnan(var) & (np.nan_to_num(var) > 1e-10)
    ratio = np.where(live, new_s / old_s, 1.0)
    off = np.where(live, np.abs(np.nan_to_num(mean) - old_m) / old_s, 0.0)
    move = live & ((ratio < a.min_ratio) | (ratio > 1.0 / a.min_ratio) | (off > 0.5))
    labels = list(OBS.labels)
    print(f"\n{'block':9s} {'cols':>4s} {'moved':>5s} {'dead':>4s}  std ratio new/old (median, min..max)")
    for b in blocks:
        s = sl[b]
        lv = live[s]
        rr = ratio[s][lv]
        print(f"{b:9s} {s.stop - s.start:4d} {int(move[s].sum()):5d} {int((want[s] & ~live[s]).sum()):4d}  "
              + (f"{np.median(rr):.3f} ({rr.min():.3f}..{rr.max():.3f})" if lv.any() else "-"))
    report = [{"col": int(k), "label": labels[k], "old_mean": float(old_m[k]), "old_std": float(old_s[k]),
               "new_mean": float(mean[k]), "new_std": float(new_s[k])} for k in np.flatnonzero(move)]
    if a.dry:
        for r_ in report:
            print(f"  {r_['col']:3d} {r_['label']:28s} {r_['old_mean']:+.3f} +- {r_['old_std']:.3f} -> "
                  f"{r_['new_mean']:+.3f} +- {r_['new_std']:.3f}")
        return

    cols = np.flatnonzero(move)
    frozen_static = np.concatenate([np.arange(sl[b].start, sl[b].stop) for b in E.STATIC_OBS_BLOCKS])
    X = np.concatenate(list(data.values()))[:: max(1, sum(len(d) for d in data.values()) // 20000)]
    for path in [a.model] + [p for p in a.also.split(",") if p]:
        vpath = path[:-4] + "_vecnormalize.pkl"
        with open(vpath, "rb") as f:
            vn = pickle.load(f)
        model = PPO.load(path, device="cpu")
        assert vn.__dict__.get("obs_layout") == E.OBS_LAYOUT, (path, vn.__dict__.get("obs_layout"))

        def run(model, rms):
            x = np.clip((X - rms.mean) / np.sqrt(rms.var + vn.epsilon), -vn.clip_obs, vn.clip_obs)
            clip = (np.abs((X - rms.mean) / np.sqrt(rms.var + vn.epsilon)) > vn.clip_obs).any(1)
            with torch.no_grad():
                t = torch.as_tensor(x, dtype=torch.float32)
                act = model.policy.get_distribution(t).distribution.mean.numpy()
                val = model.policy.predict_values(t).numpy().ravel()
            return act, val, clip

        a0, v0, c0 = run(model, vn.obs_rms)
        summary = rescale(model, vn.obs_rms, cols, mean[cols], var[cols], eps=vn.epsilon)
        vn.obs_rms = freeze_obs_stats(vn.obs_rms, E.FROZEN_OBS)
        vn.obs_rms.rescaled = time.strftime("%Y-%m-%d %H:%M")     # (train.py holds the static blocks from now on)
        a1, v1, c1 = run(model, vn.obs_rms)
        ok = ~(c0 | c1)
        da, dv = float(np.abs(a1 - a0)[ok].max()), float(np.abs(v1 - v0)[ok].max())
        print(f"\n{path}: {len(cols)} columns moved; frozen now {len(vn.obs_rms.frozen_cols)}; on {int(ok.sum())} "
              f"recorded steps (of {len(ok)}; {int((~ok).sum())} clipped before or after): max |action change| "
              f"{da:.2e}, max |value change| {dv:.2e}", flush=True)
        assert da < 1e-3 and dv < 1e-2 * max(1.0, float(np.abs(v0).max())), "the rescale changed the policy"
        for src, dst in ((path, path[:-4] + "_prerescale.zip"), (vpath, path[:-4] + "_prerescale_vecnormalize.pkl")):
            if not os.path.exists(dst):
                shutil.copy2(src, dst)
        write_weights(path, path[:-4] + "_tmp.zip", model)
        for k in ("venv", "class_attributes", "returns"):     # (VecNormalize.__getstate__ drops these;
            vn.__dict__.setdefault(k, None)                 # an unpickled one doesn't have them)
        with open(vpath + ".tmp", "wb") as f:
            pickle.dump(vn, f)
        os.replace(path[:-4] + "_tmp.zip", path)
        os.replace(vpath + ".tmp", vpath)
        with open(path[:-4] + "_rescale.json", "w") as f:
            json.dump({"blocks": blocks, "moved": report, "frozen_static": frozen_static.tolist(),
                       "max_action_change": da, "max_value_change": dv}, f, indent=1)
        print(f"  saved (originals: {os.path.basename(path)[:-4]}_prerescale.*)", flush=True)


if __name__ == "__main__":
    main()
