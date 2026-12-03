"""Check the observation layouts (env.OBS_LAYOUTS) round-trip: run after any change
to the observation (a new or retired block, a new layout).

  python scripts/check_layouts.py              # structure + every saved layout found under runs/
  python scripts/check_layouts.py --quick      # structure only (no policies loaded)

1. Structure: every layout's blocks exist, untagged layouts differ in size,
   layout_map is one-to-one onto today's columns for the blocks both have, and
   the mirror map (sumo/mirror.py) and SumoEnv.observe match today's size.
2. Tag: a VecNormalize saved by train.py carries `obs_layout`, and it survives a
   save / load.
3. Policies: for one saved policy per layout found under runs/ (best.zip /
   latest.zip, newest first), on observations from today's env (a bout stage, so
   the opponent inputs are live): the policy as an opponent (opponent.FrozenPolicy)
   and as train.py --init rebuilds it (load_init + widen_obs_rms) give the same
   actions.
"""
from __future__ import annotations

import argparse
import glob
import os
import pickle
import sys
import tempfile

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from sumo import env as E  # noqa: E402


def check_structure():
    today = E.block_slices()
    for name, blocks in E.OBS_LAYOUTS.items():
        assert all(b in E.OBS_BLOCKS for b in blocks), (name, blocks)
        assert len(set(blocks)) == len(blocks), name
        m = E.layout_map(name)
        assert len(m) == E.layout_dim(name)
        hit = m[m >= 0]
        assert len(set(hit.tolist())) == len(hit), f"{name}: two columns map to one"
        for b, s in E.block_slices(name).items():
            if b in today:
                assert np.array_equal(m[s], np.arange(today[b].start, today[b].stop)), (name, b)
            else:
                assert (m[s] == -1).all(), (name, b)
        if name in E.UNTAGGED_LAYOUTS:
            assert E.layout_of(E.layout_dim(name)) == name
    from sumo import mirror
    assert len(mirror.OBS.perm) == E.OBS_DIM
    env = E.SumoEnv("goto_opponent")
    env.reset(seed=0)
    assert env.observe(0).shape == (E.OBS_DIM,)
    print(f"structure ok: {len(E.OBS_LAYOUTS)} layouts, today {E.OBS_LAYOUT} ({E.OBS_DIM} inputs)")


def check_tag():
    from stable_baselines3.common.vec_env import DummyVecEnv, VecNormalize
    vn = VecNormalize(DummyVecEnv([lambda: E.SumoEnv("stand")]))
    vn.obs_layout = E.OBS_LAYOUT
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "x_vecnormalize.pkl")
        vn.save(p)
        with open(p, "rb") as f:
            back = pickle.load(f)
    assert back.__dict__.get("obs_layout") == E.OBS_LAYOUT
    vn.close()
    print("tag ok: obs_layout survives a VecNormalize save")


def saved_policies() -> dict[str, str]:
    """One policy per layout found under runs/ (newest first): layout -> zip."""
    found = {}
    pats = [os.path.join(ROOT, "runs", "**", n) for n in ("best.zip", "latest.zip")]
    paths = sorted({p for pat in pats for p in glob.glob(pat, recursive=True)}, key=os.path.getmtime, reverse=True)
    for p in paths:
        vn = p[:-4] + "_vecnormalize.pkl"
        if not os.path.exists(vn):
            continue
        with open(vn, "rb") as f:
            v = pickle.load(f)
        try:
            layout = E.layout_of(v.obs_rms.mean.shape[0], v.__dict__.get("obs_layout"))
        except (ValueError, AssertionError):
            continue
        found.setdefault(layout, p)
    return found


def real_obs(n: int = 64) -> np.ndarray:
    """Observations of A in a bout stage (opponent inputs live), random actions."""
    env = E.SumoEnv("goto_opponent")
    rng = np.random.default_rng(0)
    out = []
    env.reset(seed=1)
    while len(out) < n:
        _, _, term, trunc, _ = env.step(rng.uniform(-0.3, 0.3, env.action_space.shape))
        out.append(env.observe(0))
        if term or trunc:
            env.reset(seed=len(out))
    return np.array(out)


def check_policies():
    import torch
    from stable_baselines3 import PPO
    from stable_baselines3.common.vec_env import DummyVecEnv, VecNormalize
    from sumo.opponent import FrozenPolicy
    from train import load_init, widen_obs_rms
    obs = real_obs()
    venv = VecNormalize(DummyVecEnv([lambda: E.SumoEnv("goto_opponent")]), training=False)
    found = saved_policies()
    if not found:
        print("policies: none found under runs/")
        return
    for layout, p in sorted(found.items(), key=lambda kv: E.layout_dim(kv[0])):
        fp = FrozenPolicy(p)
        with torch.no_grad():       # mean actions (predict's clipping to each one's bounds aside)
            a_frozen = fp.model.policy.get_distribution(torch.as_tensor(fp._norm(obs))).distribution.mean.numpy()
        model = load_init(p, venv, dict(device="cpu", verbose=0), PPO)
        with open(p[:-4] + "_vecnormalize.pkl", "rb") as f:
            v = pickle.load(f)
        rms = widen_obs_rms(v)
        x = np.clip((obs - rms.mean) / np.sqrt(rms.var + v.epsilon), -v.clip_obs, v.clip_obs).astype(np.float32)
        if fp.blind:            # (FrozenPolicy feeds a never-opponent policy zeros there; train.py silences them)
            x[:, E.OPPONENT_COLUMNS] = ((0.0 - rms.mean) / np.sqrt(rms.var + v.epsilon))[E.OPPONENT_COLUMNS]
        with torch.no_grad():
            a_init = model.policy.get_distribution(torch.as_tensor(x)).distribution.mean.numpy()
        n_a = min(a_frozen.shape[1], a_init.shape[1])     # (a longer action loses its last dims: env._pad_action)
        gap = float(np.abs(a_init[:, :n_a] - a_frozen[:, :n_a]).max())
        print(f"  {layout:12s} {E.layout_dim(layout):4d} inputs  {os.path.relpath(p, ROOT)}: "
              f"FrozenPolicy vs load_init max |da| {gap:.2e}")
        assert gap < 1e-4, (layout, p, gap)
    print(f"policies ok: {len(found)} layouts")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args()
    check_structure()
    check_tag()
    if not args.quick:
        check_policies()


if __name__ == "__main__":
    main()
