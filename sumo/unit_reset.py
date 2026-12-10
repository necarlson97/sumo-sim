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
    from .policy_net import is_moe
    if is_moe(policy):
        raise NotImplementedError("unit_reset: the multi-expert actor isn't supported yet (docs/multi_expert.md "
                                  "\"Parked\": port it per expert once an expert has stuck units)")
    mlp = policy.mlp_extractor
    out = {}
    for tag, net, head in (("pi", mlp.policy_net, policy.action_net), ("vf", mlp.value_net, policy.value_net)):
        lins = [m for m in net if isinstance(m, torch.nn.Linear)]
        out[tag] = [(lin, lins[k + 1] if k + 1 < len(lins) else head) for k, lin in enumerate(lins)]
    return out


def _act(policy):
    return policy.mlp_extractor.policy_net[1]      # (the MLP's activation, the same in both nets)


def _device(policy):
    return policy.action_net.weight.device


def _obs(policy, obs) -> torch.Tensor:
    return torch.as_tensor(np.asarray(obs, np.float32) if not torch.is_tensor(obs) else obs,
                           dtype=torch.float32, device=_device(policy))


@torch.no_grad()
def activations(policy, obs) -> dict[str, list[torch.Tensor]]:
    """Each hidden layer's output on `obs`, per net."""
    x0 = _obs(policy, obs)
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
    return {tag: [np.flatnonzero(((h < level).float().mean(0) >= share).cpu().numpy()) for h in hs]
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
        keep = torch.ones(v.shape[dim], dtype=torch.bool, device=v.device)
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
    x0 = _obs(policy, obs)
    dev = x0.device
    counts = {}
    for tag, layers in _layers(policy).items():
        x = x0                                  # this layer's input, after earlier resets
        counts[tag] = []
        for k, (lin, nxt) in enumerate(layers):
            idx = np.asarray(stuck[tag][k], dtype=np.int64)
            counts[tag].append(int(len(idx)))
            if len(idx):
                j = torch.as_tensor(idx, device=dev)
                h = act(lin(x))
                m = h[:, j].mean(0)                                         # the constant it gave
                nxt.bias += nxt.weight[:, j] @ m                            # 1. folded into the next layer
                nxt.weight[:, j] = 0.0
                w = torch.empty(len(idx), lin.in_features)
                torch.nn.init.orthogonal_(w, gain=float(np.sqrt(2)), generator=gen)   # 2. fresh row
                if tag == "pi" and k == 0 and actor_inputs is not None:
                    w[:, actor_inputs:] = 0.0
                w = w.to(dev)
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


class FireTracker:
    """Which hidden units have ever fired (output at or above STUCK_LEVEL) over the observations
    shown to it, rollout by rollout: the never-fired ones are the reset's candidates. A unit
    silent on one rollout (~6k steps) can still fire in a rare state (unit_reset_check found one
    silent on 12k steps that moved a run step by KL 0.29), so `settled` waits until the
    never-fired set has stopped shrinking."""

    def __init__(self):
        self.fired = None                # {net: [bool array per layer]}
        self.counts: list[int] = []      # never-fired total after each update

    def update(self, policy, obs):
        acts = activations(policy, obs)
        now = {t: [(h >= STUCK_LEVEL).any(0).cpu().numpy() for h in hs] for t, hs in acts.items()}
        if self.fired is None:
            self.fired = now
        else:
            self.fired = {t: [a | b for a, b in zip(self.fired[t], now[t])] for t in now}
        self.counts.append(self.n_never())

    def never(self) -> dict[str, list[np.ndarray]]:
        return {t: [np.flatnonzero(~f) for f in fs] for t, fs in (self.fired or {}).items()}

    def n_never(self) -> int:
        return int(sum(len(i) for ls in self.never().values() for i in ls))

    def settled(self, quiet: int) -> bool:
        """The never-fired count unchanged over the last `quiet` updates."""
        return len(self.counts) > quiet and len(set(self.counts[-quiet - 1:])) == 1


@torch.no_grad()
def _outputs(policy, x):
    dist = policy.get_distribution(x).distribution
    return dist.mean.clone(), dist.stddev.clone(), policy.predict_values(x)[:, 0].clone()


def guarded_reset(policy, obs, stuck: dict, optimizer=None, seed: int = 0, actor_inputs: int | None = None,
                  max_kl: float = 0.03) -> dict:
    """reset_units, then KL(old || new) of the action distribution on `obs`: past `max_kl` on any
    sample, everything (weights and Adam's state) goes back as it was. Returns the counts, the
    largest / mean KL, the largest value change and whether it was rolled back."""
    import copy
    x = _obs(policy, obs)
    keep = copy.deepcopy(policy.state_dict())
    opt_keep = copy.deepcopy(optimizer.state_dict()) if optimizer is not None else None
    mu0, sd0, v0 = _outputs(policy, x)
    counts = reset_units(policy, x, stuck=stuck, optimizer=optimizer, seed=seed, actor_inputs=actor_inputs)
    mu1, _, v1 = _outputs(policy, x)
    kl = ((mu1 - mu0) ** 2 / (2 * sd0 ** 2)).sum(1)
    rep = {"counts": counts, "kl_max": float(kl.max()), "kl_mean": float(kl.mean()),
           "dv_max": float((v1 - v0).abs().max()), "rolled_back": False}
    if rep["kl_max"] > max_kl:
        policy.load_state_dict(keep)
        if optimizer is not None:
            optimizer.load_state_dict(opt_keep)
        rep["rolled_back"] = True
    return rep


def head_share(policy, reset: dict) -> dict[str, float]:
    """How much of each head's weight norm (action_net / value_net) sits on the last hidden
    layer's units in `reset` ({net: [indices per layer]}): 0 right after a reset; growing as
    training puts the revived units to use."""
    out = {}
    for tag, head in (("pi", policy.action_net), ("vf", policy.value_net)):
        idx = list(reset.get(tag, [[]])[-1])
        w = head.weight.detach()
        tot = float((w ** 2).sum())
        out[tag] = float((w[:, idx] ** 2).sum()) / tot if idx and tot > 0 else 0.0
    return out
