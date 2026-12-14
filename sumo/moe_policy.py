"""The multi-expert actor (docs/multi_expert.md): an SB3 ActorCriticPolicy whose action mean is a
gated blend of E small experts, the critic today's plain MLP.

    w   = softmax(gate(obs[gate_cols]) / temp)                 (B, E)
    m_e = expert_e(obs[expert_cols])                           (B, E, A)
    mean = sum_e w_e m_e                                       (B, A)

The gate reads every actor input; the experts read a subset (`expert_inputs`: block names, resolved
through env.block_slices, so "P" proprioception only as Won, Gopinath & Hodgins 2021, "PC" with the
command, "F" everything the actor sees). Both are LayerNorm + SiLU MLPs. The experts' first layer is
one nn.Linear(n_in, E * h) (so every tool that edits first-layer columns sees a plain Linear,
sumo/policy_net.py first_layers); the rest are batched einsums over stacked weights. Privileged inputs
(env.PRIV_OBS) are never in either column set, so there is nothing to mask.

`balance_loss()` is the last forward's KL of the batch's mean gate weight from uniform (collapse guard;
symmetric_ppo.py adds `moe_balance` x it). `last_weights` keeps that forward's weights for logging.

The critic is SB3's MlpExtractor value net under the same state-dict keys (`mlp_extractor.value_net.*`,
`value_net.*`), so a plain MLP policy's critic loads into it as is (scripts/distil_policy.py).
"""
from __future__ import annotations

import math

import numpy as np
import torch as th
import torch.nn.functional as F
from torch import nn
from stable_baselines3.common.policies import ActorCriticPolicy

# expert input sets by name (env block names; blocks missing from a layout are skipped)
EXPERT_INPUTS = {
    "P": ["self", "self_segs", "gait", "clock", "body", "height", "foot", "touch", "hand"],
    "PC": ["self", "self_segs", "gait", "clock", "body", "height", "foot", "touch", "hand", "cmd"],
    "F": None,      # every actor input
}

DEFAULTS = dict(experts=8, hidden=[256, 256], gate=[512, 256], temp=1.0, expert_inputs="P")


def resolve_cols(spec, layout=None) -> tuple[np.ndarray, np.ndarray]:
    """(gate columns, expert columns): observation indices, sorted. `spec` an EXPERT_INPUTS key or a
    list of block names."""
    from .env import block_slices
    sl = block_slices(layout) if layout else block_slices()
    actor = sl["priv"].start                       # (the layout's actor inputs: everything before priv)
    gate = np.arange(actor)
    names = EXPERT_INPUTS[spec] if isinstance(spec, str) else spec
    if names is None:
        return gate, gate.copy()
    cols = []
    for n in names:
        if n in sl:
            s = sl[n]
            cols.extend(range(*s.indices(10 ** 6)))
    cols = np.array(sorted(c for c in set(cols) if c < actor))
    return gate, cols


def _mlp(n_in, sizes, out):
    layers, d = [], n_in
    for h in sizes:
        layers += [nn.Linear(d, h), nn.LayerNorm(h), nn.SiLU()]
        d = h
    layers.append(nn.Linear(d, out))
    return nn.Sequential(*layers)


class MoEExtractor(nn.Module):
    """SB3 mlp_extractor: forward_actor -> the action mean (latent_dim_pi = n_actions, the policy's
    action_net is the identity), forward_critic -> today's value latent."""

    def __init__(self, feature_dim: int, n_actions: int, moe: dict, vf_arch, activation_fn):
        super().__init__()
        cfg = {**DEFAULTS, **(moe or {})}
        self.cfg = cfg
        gate_cols = np.asarray(cfg.get("gate_cols")) if cfg.get("gate_cols") is not None else None
        expert_cols = np.asarray(cfg.get("expert_cols")) if cfg.get("expert_cols") is not None else None
        if gate_cols is None or expert_cols is None:
            # (a policy saved before keep_cols: resolved for the layout its input width is, which a
            # load builds it at, not today's: the newest layout of that width)
            from .env import OBS_DIM, OBS_LAYOUTS, layout_dim
            layout = None if feature_dim == OBS_DIM else \
                [n for n in OBS_LAYOUTS if layout_dim(n) == feature_dim][-1]
            g, e = resolve_cols(cfg["expert_inputs"], layout)
            gate_cols = g if gate_cols is None else gate_cols
            expert_cols = e if expert_cols is None else expert_cols
        self.register_buffer("gate_cols", th.as_tensor(gate_cols, dtype=th.long))
        self.register_buffer("expert_cols", th.as_tensor(expert_cols, dtype=th.long))
        E, hs = int(cfg["experts"]), [int(h) for h in cfg["hidden"]]
        self.E, self.A, self.temp = E, int(n_actions), float(cfg["temp"])
        self.gate = _mlp(len(gate_cols), [int(h) for h in cfg["gate"]], E)
        self.expert_in = nn.Linear(len(expert_cols), E * hs[0])
        self.ln_g = nn.ParameterList([nn.Parameter(th.ones(E, h)) for h in hs])
        self.ln_b = nn.ParameterList([nn.Parameter(th.zeros(E, h)) for h in hs])
        self.w = nn.ParameterList([nn.Parameter(th.empty(E, a, b)) for a, b in zip(hs[:-1], hs[1:])])
        self.b = nn.ParameterList([nn.Parameter(th.zeros(E, b)) for b in hs[1:]])
        self.w_out = nn.Parameter(th.empty(E, hs[-1], self.A))
        self.b_out = nn.Parameter(th.zeros(E, self.A))
        self.hs = hs
        # the critic: SB3 MlpExtractor's value net, same keys
        layers, d = [], feature_dim
        for h in vf_arch:
            layers += [nn.Linear(d, h), activation_fn()]
            d = h
        self.value_net = nn.Sequential(*layers)
        self.latent_dim_pi, self.latent_dim_vf = self.A, d
        self.last_weights = None
        self.init_actor()

    def init_actor(self):
        """Orthogonal hidden weights (gain sqrt 2), small outputs (0.01) so the blend starts near zero
        and the gate near uniform. Called again after SB3's own init (which only touches nn.Linear)."""
        with th.no_grad():
            for m in list(self.gate) + [self.expert_in]:
                if isinstance(m, nn.Linear):
                    nn.init.orthogonal_(m.weight, gain=math.sqrt(2))
                    m.bias.zero_()
            nn.init.orthogonal_(self.gate[-1].weight, gain=0.01)
            for w in self.w:
                for e in range(self.E):
                    nn.init.orthogonal_(w[e], gain=math.sqrt(2))
            for e in range(self.E):
                nn.init.orthogonal_(self.w_out[e], gain=0.01)
            for p in list(self.ln_g):
                p.fill_(1.0)
            for p in list(self.ln_b) + list(self.b) + [self.b_out]:
                p.zero_()

    def weights(self, features: th.Tensor) -> th.Tensor:
        return th.softmax(self.gate(features[:, self.gate_cols]) / self.temp, dim=-1)

    def experts(self, features: th.Tensor) -> th.Tensor:
        """(B, E, A): every expert's mean action."""
        B = features.shape[0]
        h = self.expert_in(features[:, self.expert_cols]).view(B, self.E, self.hs[0])
        h = F.silu(F.layer_norm(h, (self.hs[0],)) * self.ln_g[0] + self.ln_b[0])
        for i, (w, b) in enumerate(zip(self.w, self.b)):
            h = th.einsum("beh,eho->beo", h, w) + b
            h = F.silu(F.layer_norm(h, (self.hs[i + 1],)) * self.ln_g[i + 1] + self.ln_b[i + 1])
        return th.einsum("beh,eha->bea", h, self.w_out) + self.b_out

    def forward_actor(self, features: th.Tensor) -> th.Tensor:
        w = self.weights(features)
        self.last_weights = w
        return th.einsum("be,bea->ba", w, self.experts(features))

    def forward_critic(self, features: th.Tensor) -> th.Tensor:
        return self.value_net(features)

    def forward(self, features: th.Tensor):
        return self.forward_actor(features), self.forward_critic(features)

    def balance_loss(self) -> th.Tensor:
        w = self.last_weights
        if w is None:
            return th.zeros(())
        p = w.mean(0).clamp_min(1e-8)
        return (p * (p * self.E).log()).sum()


class MoEPolicy(ActorCriticPolicy):
    """ActorCriticPolicy with MoEExtractor. `moe`: MoEExtractor config (DEFAULTS keys, plus resolved
    `gate_cols` / `expert_cols`, filled in at build so a saved policy keeps its columns)."""

    def __init__(self, *args, moe: dict | None = None, **kwargs):
        self.moe = dict(moe or {})
        super().__init__(*args, **kwargs)

    def _get_constructor_parameters(self):
        data = super()._get_constructor_parameters()
        data["moe"] = self.moe
        return data

    def _build_mlp_extractor(self) -> None:
        vf = self.net_arch["vf"] if isinstance(self.net_arch, dict) else list(self.net_arch)
        self.mlp_extractor = MoEExtractor(self.features_dim, int(self.action_space.shape[0]), self.moe, vf,
                                          self.activation_fn)
        self.moe = {**self.mlp_extractor.cfg, "gate_cols": self.mlp_extractor.gate_cols.tolist(),
                    "expert_cols": self.mlp_extractor.expert_cols.tolist()}

    def _build(self, lr_schedule) -> None:
        super()._build(lr_schedule)
        self.action_net = nn.Identity()
        self.mlp_extractor.init_actor()
        self.optimizer = self.optimizer_class(self.parameters(), lr=lr_schedule(1), **self.optimizer_kwargs)

    # plain-torch paths for the workers and frozen opponents (sumo/worker_rollouts.py, opponent.py):
    # SB3's predict / forward cost ~1 ms per call at batch 1, mostly overhead
    def fast_mean(self, obs: th.Tensor) -> th.Tensor:
        return self.mlp_extractor.forward_actor(obs)

    def fast_value(self, obs: th.Tensor) -> th.Tensor:
        return self.value_net(self.mlp_extractor.value_net(obs))


def keep_cols(model) -> None:
    """Put the resolved `gate_cols` / `expert_cols` into the algorithm's `policy_kwargs`, which is what
    `model.save` writes (not the policy's constructor parameters): without them a load re-resolved the
    columns from today's EXPERT_INPUTS and layout, and a changed layout failed in PPO.load before
    train.py's _widen_moe could move the weights."""
    if isinstance(getattr(model, "policy", None), MoEPolicy):
        model.policy_kwargs = {**model.policy_kwargs, "moe": dict(model.policy.moe)}


def policy_kwargs(moe: dict | None = None, log_std_init: float = -1.0) -> dict:
    """train.py's policy_kwargs for a fresh multi-expert policy (critic as today's)."""
    return dict(net_arch=dict(pi=[], vf=[512, 256, 128]), activation_fn=th.nn.ELU, log_std_init=log_std_init,
                moe={**DEFAULTS, **(moe or {})})
