"""Bring stuck hidden units back to life without changing what the policy does (ReDo-style).

scripts/capacity_check.py found most of the policy's late hidden units pinned at ELU's
floor (output ~-1 on every observation, so almost no gradient gets through them): from
crouch_walk on, the actor's last hidden layer ran on 16 of its 128 units. A stuck unit
is a constant, so it can be taken out and given a fresh start in a function-preserving way:

1. its constant goes into the next layer: next.bias += next.W[:, j] * mean(h_j), and
   next.W[:, j] = 0, so the next layer sees (all but) what it saw before;
2. its incoming row is redrawn (orthogonal, as SB3 initialises), scaled so its
   pre-activation has unit std on the batch and its bias centres it at 0: in ELU's
   live region on these observations;
3. Adam's moments for those weights (the row, its bias, the zeroed column) are reset:
   momentum to 0, so stale momentum doesn't push the new unit straight back down, and
   the second moment to the rest of its tensor's mean (see _clear_adam).

Its outgoing weight starts at 0, so the unit changes nothing until training finds a
use for it; its outgoing weight gets gradient from the first update. The leftover change
is next.W[:, j] * (h_j - mean h_j), tiny for a unit that was stuck: check it with
scripts/unit_reset_check.py.

`obs` everywhere is the observation as the network sees it (VecNormalize'd). The actor's
first layer keeps zero weight on the privileged inputs (train.py mask_privileged).
"""
from __future__ import annotations

import numpy as np
import torch

STUCK_LEVEL = -0.99   # (capacity_check.py's level)
STUCK_SHARE = 1.0     # every sample: capacity_check's 99% also caught units that fire only in rare
                      # states (a run's fall), and resetting those moved its actions by up to 2.8


def _layers(policy):
    """Per net ("pi", "vf"): [(linear, next linear)] for each hidden layer, the last one's
    next being the head (action_net / value_net)."""
    mlp = policy.mlp_extractor
    out = {}
    for tag, net, head in (("pi", mlp.policy_net, policy.action_net), ("vf", mlp.value_net, policy.value_net)):
        lins = [m for m in net if isinstance(m, torch.nn.Linear)]
        out[tag] = [(lin, lins[k + 1] if k + 1 < len(lins) else head) for k, lin in enumerate(lins)]
    return out


def _act(policy):
    return policy.mlp_extractor.policy_net[1]      # (the MLP's activation, the same in both nets)


@torch.no_grad()
def activations(policy, obs) -> dict[str, list[torch.Tensor]]:
    """Each hidden layer's output on `obs`, per net."""
    x0 = torch.as_tensor(np.asarray(obs, np.float32))
    act = _act(policy)
    out = {}
    for tag, layers in _layers(policy).items():
        x, hs = x0, []
        for lin, _ in layers:
            x = act(lin(x))
            hs.append(x)
        out[tag] = hs
    return out


def stuck_units(policy, obs, level: float = STUCK_LEVEL, share: float = STUCK_SHARE) -> dict[str, list[np.ndarray]]:
    """Indices of the units under `level` on at least `share` of `obs`, per net and hidden layer."""
    return {tag: [np.flatnonzero(((h < level).float().mean(0) >= share).numpy()) for h in hs]
            for tag, hs in activations(policy, obs).items()}


def _clear_adam(optimizer, p: torch.Tensor, index, dim: int):
    if optimizer is None:
        return
    st = optimizer.state.get(p)
    if not st:
        return
    # The step count (bias correction) is per tensor, so zeroed moments aren't corrected:
    # m / sqrt(v) would then run 3-6x its usual size for hundreds of updates. So the
    # momentum starts at 0 and the second moment at the rest of the tensor's mean, which
    # makes the new entries' first steps smaller than usual, not larger.
    if "exp_avg" in st:
        st["exp_avg"].index_fill_(dim, index, 0.0)
    if "exp_avg_sq" in st:
        v = st["exp_avg_sq"]
        keep = torch.ones(v.shape[dim], dtype=torch.bool)
        keep[index] = False
        rest = v.index_select(dim, torch.nonzero(keep).flatten()) if keep.any() else v
        v.index_fill_(dim, index, float(rest.mean()))


@torch.no_grad()
def reset_units(policy, obs, stuck: dict | None = None, optimizer=None, seed: int = 0,
                actor_inputs: int | None = None, share: float = STUCK_SHARE) -> dict[str, list[int]]:
    """Reset the `stuck` units (default: stuck_units(policy, obs)) as the module docstring
    says; `optimizer` (Adam, e.g. policy.optimizer) gets their moments cleared. With
    `actor_inputs`, the actor's first layer keeps zero weight on inputs from there on.
    Returns how many units were reset, per net and layer."""
    if stuck is None:
        stuck = stuck_units(policy, obs, share=share)
    gen = torch.Generator().manual_seed(seed)
    act = _act(policy)
    x0 = torch.as_tensor(np.asarray(obs, np.float32))
    counts = {}
    for tag, layers in _layers(policy).items():
        x = x0                                  # this layer's input, after earlier resets
        counts[tag] = []
        for k, (lin, nxt) in enumerate(layers):
            idx = np.asarray(stuck[tag][k], dtype=np.int64)
            counts[tag].append(int(len(idx)))
            if len(idx):
                j = torch.as_tensor(idx)
                h = act(lin(x))
                m = h[:, j].mean(0)                                         # the constant it gave
                nxt.bias += nxt.weight[:, j] @ m                            # 1. folded into the next layer
                nxt.weight[:, j] = 0.0
                w = torch.empty(len(idx), lin.in_features)
                torch.nn.init.orthogonal_(w, gain=float(np.sqrt(2)), generator=gen)   # 2. fresh row
                if tag == "pi" and k == 0 and actor_inputs is not None:
                    w[:, actor_inputs:] = 0.0
                z = x @ w.T
                sd = z.std(0).clamp_min(1e-6)
                w /= sd[:, None]
                lin.weight[j] = w
                lin.bias[j] = -(z / sd).mean(0)
                _clear_adam(optimizer, lin.weight, j, 0)                    # 3. no stale momentum
                _clear_adam(optimizer, lin.bias, j, 0)
                _clear_adam(optimizer, nxt.weight, j, 1)
            x = act(lin(x))
    return counts
