"""Give some observation inputs a new normalization without changing what the policy does.

VecNormalize's running stats average over every sample since the first rung (~2e9 by the
run rung), so an input block added later (train.py widen_obs_rms: mean 0, variance 1) keeps
those placeholder stats for good, and reaches the network at its raw size: the log of a
modifier, std ~0.04, came in at ~1/25 of a normal input's scale (2026-12-03). Fixing that by
just changing the stats would change the policy's behaviour; this changes both together:

    x_n = (x - m0) / s0  ->  x_n' = (x - m1) / s1,   x_n = (s1 x_n' + m1 - m0) / s0

so each first layer (actor and critic) gets W' = W s1 / s0 on the column and b' = b + W (m1 - m0)
/ s0, and the function is the same (up to the +-clip, where the old stats clipped). Adam's
moments for W follow the gradient's scale (s0 / s1, squared for the second), so the next
updates are what they would have been. scripts/rescale_inputs.py runs it on a policy file.
"""
from __future__ import annotations

import numpy as np


def first_layers(model):
    """The actor's and critic's first Linear layers (SB3 MlpPolicy, separate nets)."""
    ext = model.policy.mlp_extractor
    return [ext.policy_net[0], ext.value_net[0]]


def rescale(model, obs_rms, cols, new_mean, new_var, eps: float = 1e-8) -> dict:
    """Move inputs `cols` to `new_mean` / `new_var` in `obs_rms` (in place) and compensate in
    `model`'s first layers and optimizer state, so the policy and value are unchanged.
    Returns a summary (per column old / new mean and std)."""
    import torch
    cols = np.asarray(cols, dtype=int)
    m0, s0 = obs_rms.mean[cols].copy(), np.sqrt(obs_rms.var[cols] + eps)
    m1, s1 = np.asarray(new_mean, float), np.sqrt(np.asarray(new_var, float) + eps)
    k = torch.as_tensor(s1 / s0, dtype=torch.float32)                 # weight factor per column
    shift = torch.as_tensor((m1 - m0) / s0, dtype=torch.float32)      # bias change per unit weight
    c = torch.as_tensor(cols)
    opt = model.policy.optimizer
    with torch.no_grad():
        for layer in first_layers(model):
            W, b = layer.weight, layer.bias
            b += W[:, c] @ shift
            W[:, c] *= k
            st = opt.state.get(W, {})
            if "exp_avg" in st:
                st["exp_avg"][:, c] /= k
                st["exp_avg_sq"][:, c] /= k * k
    obs_rms.mean[cols], obs_rms.var[cols] = m1, np.asarray(new_var, float)
    if hasattr(obs_rms, "frozen_cols"):        # (FrozenColsRMS: its held values follow)
        at = {int(j): i for i, j in enumerate(obs_rms.frozen_cols)}
        for i, j in enumerate(cols):
            if int(j) in at:
                obs_rms.frozen_mean[at[int(j)]], obs_rms.frozen_var[at[int(j)]] = m1[i], new_var[i]
    return {"cols": cols.tolist(), "old_mean": m0.tolist(), "old_std": s0.tolist(),
            "new_mean": m1.tolist(), "new_std": s1.tolist()}
