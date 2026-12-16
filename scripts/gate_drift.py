"""Gate drift: has a multi-expert policy's gate moved far enough since its atlas that the atlas's captions
are stale? (scripts/expert_atlas.py, docs/multi_expert.md "When to re-atlas")

  .venv\\Scripts\\python.exe scripts\\gate_drift.py                          # the ladder's latest vs the newest atlas
  .venv\\Scripts\\python.exe scripts\\gate_drift.py --atlas runs\\atlas\\live_20261212 --model F:\\snap\\latest.zip
  .venv\\Scripts\\python.exe scripts\\gate_drift.py --models a.zip,b.zip,...   # a history, one line each
  .venv\\Scripts\\python.exe scripts\\gate_drift.py --checkpoints runs\\_live\\median_drills_advanced\\checkpoints --stride 4

The atlas keeps a bank of raw observations (`bank.npz`, every 8th step of its episodes; `expert_atlas.py
--bank DIR` plays an older atlas's episodes again for one). Each policy's gate is run over the bank, with
that policy's own normalizer: one batched forward pass, no simulation, seconds. Against the atlas's own
policy (`DIR/policy.zip`), per expert:

  share     its mean weight as a share of the even 1/E (the atlas's "share"), then and now
  r         identity: the correlation over the bank's states of its weight then and now (does it still
            rise and fall in the same situations?)
  like      the old expert its weights now correlate with best, when that isn't itself by MARGIN: it
            has taken over another's role (a swap)

and overall the mean Jensen-Shannon divergence of the weights (bits, 0..1), the share of states whose
leading expert is the same, and the divergence per stage / episode type (where the gate moved).

Re-atlas (exit 1) when any expert with a share past SHARE_FLOOR has r below R_MIN, has swapped, or
has had its share change by more than SHARE_RATIO either way. The bank is the states the atlas's policy
visited: right for "does expert k still mean what we wrote", blind to states the policy has only started
reaching since (a new rung or rehearsed stage: re-atlas on those events anyway). Every result is appended
to `DIR/drift.jsonl`.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

import sumo  # noqa: E402,F401  (full speed, one BLAS thread)
import numpy as np  # noqa: E402

R_MIN = 0.8            # identity correlation below which an expert's caption is suspect
MARGIN = 0.05          # another old expert correlating better than itself by this much: a swap
SHARE_RATIO = 1.5      # share up or down by more than this
SHARE_FLOOR = 0.25     # (of even) experts carrying less than this are listed but don't trigger
BATCH = 4096


def newest_atlas() -> str:
    banks = glob.glob(os.path.join(ROOT, "runs", "atlas", "*", "bank.npz"))
    if not banks:
        raise SystemExit("no atlas has a bank.npz: run expert_atlas.py (it keeps one), or "
                         "expert_atlas.py --bank runs\\atlas\\<name> for an older atlas")
    return os.path.dirname(max(banks, key=os.path.getmtime))


def load_bank(atlas: str) -> dict:
    from sumo.env import OBS_LAYOUT, layout_map, layout_dim
    b = np.load(os.path.join(atlas, "bank.npz"))
    obs, layout = b["obs"], str(b["layout"])
    if layout != OBS_LAYOUT:                       # into today's layout, which FrozenPolicy reads
        cols = layout_map(layout)
        have = cols >= 0
        now = np.zeros((len(obs), layout_dim(OBS_LAYOUT)), np.float32)
        now[:, cols[have]] = obs[:, have]
        obs = now
    return {"obs": obs, "stage": b["stage"], "type": b["type"], "step": b["step"], "layout": layout,
            "replayed": bool(b["replayed"]) if "replayed" in b.files else True}


def gate_weights(zp: str, obs: np.ndarray) -> np.ndarray:
    """(N, E): the policy's gate on every bank observation."""
    import torch
    from sumo.opponent import FrozenPolicy
    pol = FrozenPolicy(zp)
    ext = pol.model.policy.mlp_extractor
    if not hasattr(ext, "weights"):
        raise SystemExit(f"{zp}: not a multi-expert policy (no gate)")
    out = []
    with torch.no_grad():
        for i in range(0, len(obs), BATCH):
            x = torch.from_numpy(pol._norm(obs[i:i + BATCH]))
            out.append(ext.weights(x).numpy())   # as fast_mean: Flatten is the identity here
    return np.concatenate(out).astype(np.float64)


def _jsd(p: np.ndarray, q: np.ndarray) -> np.ndarray:
    """Per row, in bits."""
    eps = 1e-12
    m = 0.5 * (p + q)
    kl = lambda a, b: np.sum(a * (np.log2(a + eps) - np.log2(b + eps)), axis=1)
    return 0.5 * kl(p, m) + 0.5 * kl(q, m)


def _corr(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """(E, E): correlation of a's column i with b's column j."""
    a = (a - a.mean(0)) / np.maximum(a.std(0), 1e-12)
    b = (b - b.mean(0)) / np.maximum(b.std(0), 1e-12)
    return a.T @ b / len(a)


def compare(W0: np.ndarray, W1: np.ndarray, bank: dict) -> dict:
    E = W0.shape[1]
    s0, s1 = W0.mean(0) * E, W1.mean(0) * E
    C = _corr(W0, W1)                              # old i x new j
    js = _jsd(W0, W1)
    experts, why = [], []
    for k in range(E):
        r = float(C[k, k])
        j = int(np.argmax(np.where(s0 >= SHARE_FLOOR, C[:, k], -np.inf)))   # roles worth taking over
        like = j + 1 if j != k and C[j, k] > r + MARGIN else None
        ratio = float(s1[k] / max(s0[k], 1e-9))
        big = max(s0[k], s1[k]) >= SHARE_FLOOR
        flags = []
        if big and r < R_MIN:
            flags.append(f"r {r:.2f}")
        if big and like:
            flags.append(f"now like {like}")
        if big and not (1 / SHARE_RATIO <= ratio <= SHARE_RATIO):
            flags.append(f"share x{ratio:.2f}")
        if flags:
            why.append(f"expert {k + 1}: " + ", ".join(flags))
        experts.append({"expert": k + 1, "share_then": round(float(s0[k]), 3), "share_now": round(float(s1[k]), 3),
                        "r": round(r, 3), "like": like, "like_r": round(float(C[j, k]), 3) if like else None,
                        "flags": flags})
    groups = {}
    for st, ty in sorted(set(zip(bank["stage"].tolist(), bank["type"].tolist()))):
        m = (bank["stage"] == st) & (bank["type"] == ty)
        groups[f"{st}:{ty}" if ty not in ("-", "None", st) else st] = round(float(js[m].mean()), 4)
    return {"jsd": round(float(js.mean()), 4), "jsd_p90": round(float(np.quantile(js, 0.9)), 4),
            "same_lead": round(float((W0.argmax(1) == W1.argmax(1)).mean()), 3),
            "r_min": round(float(np.diag(C).min()), 3), "experts": experts, "groups": groups,
            "reatlas": bool(why), "why": why}


def _step_of(zp: str) -> int | None:
    m = re.search(r"step_(\d+)\.zip$", zp)
    return int(m.group(1)) if m else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    from sumo.runs import add_policy_args, policy_of
    add_policy_args(ap)
    ap.add_argument("--atlas", default=None, help="atlas folder with bank.npz (default: the newest)")
    ap.add_argument("--models", default=None, help="comma-separated policy zips: a line each, oldest first")
    ap.add_argument("--checkpoints", default=None, metavar="DIR", help="every step_*.zip in DIR, by step")
    ap.add_argument("--stride", type=int, default=1, help="with --checkpoints, every Nth (the last always)")
    ap.add_argument("--detail", action="store_true", help="per expert and per stage / type for every model")
    ap.add_argument("--no-log", action="store_true", help="don't append to the atlas's drift.jsonl")
    args = ap.parse_args()

    atlas = os.path.abspath(args.atlas) if args.atlas else newest_atlas()
    if args.models:
        models = [os.path.abspath(m) for m in args.models.split(",") if m]
    elif args.checkpoints:
        cks = sorted(glob.glob(os.path.join(args.checkpoints, "step_*.zip")), key=lambda p: _step_of(p) or 0)
        models = cks[::args.stride] + ([cks[-1]] if cks and (len(cks) - 1) % args.stride else [])
    else:
        models = [policy_of(args)[1]]
    t0 = time.time()
    bank = load_bank(atlas)
    W0 = gate_weights(os.path.join(atlas, "policy.zip"), bank["obs"])
    print(f"{os.path.relpath(atlas, ROOT)}: bank of {len(W0)} states ({bank['layout']}), {W0.shape[1]} experts")
    steps = os.path.join(atlas, "steps.npz")
    if os.path.exists(steps) and not bank["replayed"]:   # a bank made with the atlas reproduces its recorded weights
        dw = float(np.abs(np.load(steps)["W"][bank["step"]] - W0).max())
        print(f"  reference check: atlas policy on the bank vs steps.npz, max |dw| {dw:.1e}"
              f"{'' if dw < 1e-4 else ' (MISMATCH: the bank and steps.npz disagree)'}")
    detail = args.detail or len(models) == 1
    print(f"\n{'model':54} {'JSD':>6} {'p90':>6} {'lead=':>6} {'r min':>6}  verdict")
    rows = []
    for zp in models:
        res = compare(W0, gate_weights(zp, bank["obs"]), bank)
        name = os.path.relpath(zp, ROOT)
        name = name if len(name) <= 54 else "..." + name[-51:]
        print(f"{name:54} {res['jsd']:6.3f} {res['jsd_p90']:6.3f} {res['same_lead']:6.2f} {res['r_min']:6.2f}  "
              f"{'RE-ATLAS: ' + '; '.join(res['why']) if res['reatlas'] else 'ok'}", flush=True)
        if detail:
            print(f"    {'expert':>6} {'share then':>10} {'now':>6} {'r':>6}  like")
            for e in res["experts"]:
                like = f"{e['like']} (r {e['like_r']:.2f})" if e["like"] else ""
                print(f"    {e['expert']:6d} {e['share_then']:10.2f} {e['share_now']:6.2f} {e['r']:6.2f}  {like}")
            print("    JSD by stage / type: " + ", ".join(f"{g} {v:.3f}" for g, v in
                                                       sorted(res["groups"].items(), key=lambda kv: -kv[1])))
        mt = os.path.getmtime(zp)
        rows.append({"model": os.path.relpath(zp, ROOT), "step": _step_of(zp),
                     "model_time": time.strftime("%Y-%m-%d %H:%M", time.localtime(mt)),
                     "checked": time.strftime("%Y-%m-%d %H:%M"), **res})
    if not args.no_log:
        with open(os.path.join(atlas, "drift.jsonl"), "a", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
    print(f"\n({time.time() - t0:.0f} s; re-atlas when an expert past share {SHARE_FLOOR} has r < {R_MIN}, "
          f"swaps, or its share moves past x{SHARE_RATIO})")
    sys.exit(1 if rows and rows[-1]["reatlas"] else 0)


if __name__ == "__main__":
    main()
