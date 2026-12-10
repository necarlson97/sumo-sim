"""One way in to the policy network's parts, whatever its architecture (docs/multi_expert.md).

Tools that edit first-layer columns (privileged mask, rescaling, input learning rates, silencing
unseen inputs), run the actor fast, or look at hidden units go through here instead of reaching into
SB3's `mlp_extractor.policy_net` / `action_net`, so they work on both the plain MLP (MlpPolicy) and
the multi-expert actor (sumo/moe_policy.py MoEPolicy).

first_layers(policy) -> [(linear, obs_cols, role)]: every Linear that reads observation columns
directly, with `obs_cols[j]` the observation index its input column j reads, and role "pi" / "vf".
"""
from __future__ import annotations

import numpy as np


def is_moe(policy) -> bool:
    return hasattr(policy, "mlp_extractor") and hasattr(policy.mlp_extractor, "expert_cols")


def first_layers(policy, roles=("pi", "vf")) -> list:
    ex = policy.mlp_extractor
    out = []
    if is_moe(policy):
        if "pi" in roles:
            out.append((ex.gate[0], ex.gate_cols.cpu().numpy(), "pi"))
            out.append((ex.expert_in, ex.expert_cols.cpu().numpy(), "pi"))
        if "vf" in roles:
            lin = ex.value_net[0]
            out.append((lin, np.arange(lin.in_features), "vf"))
        return out
    for role, net in (("pi", ex.policy_net), ("vf", ex.value_net)):
        if role in roles and len(net):
            lin = net[0]
            out.append((lin, np.arange(lin.in_features), role))
    return out


def positions(layer_cols: np.ndarray, obs_cols) -> tuple[np.ndarray, np.ndarray]:
    """(positions in the layer's input, the obs columns they read) for the obs columns the layer reads."""
    obs_cols = np.asarray(obs_cols, dtype=int)
    at = {int(c): j for j, c in enumerate(layer_cols)}
    keep = [(at[int(c)], int(c)) for c in obs_cols if int(c) in at]
    if not keep:
        return np.zeros(0, int), np.zeros(0, int)
    p, c = zip(*keep)
    return np.asarray(p), np.asarray(c)


def actor_mean(policy, obs):
    """The deterministic action (before the box clip) as plain torch ops."""
    if hasattr(policy, "fast_mean"):
        return policy.fast_mean(obs)
    return policy.action_net(policy.mlp_extractor.forward_actor(obs))


def value(policy, obs):
    if hasattr(policy, "fast_value"):
        return policy.fast_value(obs)
    return policy.value_net(policy.mlp_extractor.forward_critic(obs))


def actor_params(policy) -> list:
    """Every actor parameter (for gradient diagnostics), log_std included."""
    if is_moe(policy):
        return [p for k, p in policy.named_parameters()
                if not k.startswith(("mlp_extractor.value_net", "value_net"))]
    return list(policy.mlp_extractor.policy_net.parameters()) + list(policy.action_net.parameters()) + [policy.log_std]


def critic_params(policy) -> list:
    return list(policy.mlp_extractor.value_net.parameters()) + list(policy.value_net.parameters())


def describe(policy) -> dict:
    """The architecture, for run_info.json."""
    if is_moe(policy):
        c = dict(policy.mlp_extractor.cfg)
        c.pop("gate_cols", None)
        c.pop("expert_cols", None)
        return {"arch": "moe", **c, "expert_input_count": int(len(policy.mlp_extractor.expert_cols))}
    ex = policy.mlp_extractor
    return {"arch": "mlp", "pi": [m.out_features for m in ex.policy_net if hasattr(m, "out_features")],
            "vf": [m.out_features for m in ex.value_net if hasattr(m, "out_features")],
            "activation": type(ex.policy_net[1]).__name__ if len(ex.policy_net) > 1 else None}
