"""Behaviour costs on the bout rungs: constrained RL across self-play.

Self-play judges a policy by its bouts alone (who gets crowned, who joins the
opponent pool), but the learner is still trained on a per-step reward, and nothing
stops that reward from holding more than the outcome. A behaviour we want kept
(or avoided) whatever it does to the win rate is a **cost**: a per-step signal,
>= 0, metered for both wrestlers, with a **budget** (the most it may average per
second of bout). docs/rl_techniques.md §15 "Behaviour costs" has the why.

Each cost here is one entry in COSTS. The bout stages (stages.OpponentStage)
meter every one of them for both wrestlers in every episode (`CostMeter`), and
those with a weight (train.py --cost-weights, `Lagrangian.weights`) are paid by
wrestler A. By default (train.py --cost-mode critic) they stay out of the reward:
each step's signals go in info["cost_signal"], a cost critic of their own values
them (sumo/symmetric_ppo.py set_costs) and the weights mix the costs' advantages
into the policy's, PPO-Lagrangian style. With --cost-mode reward they are paid
in the reward instead: reward -= weight x signal, the terms' "cost_<name>". At
an episode's end info carries A's rate per second, "cost_<name>", and
bout.run_bout hands back both sides' rates (BoutResult.costs), which is how the
ladder measures them in its matches.

The weights are **Lagrange multipliers**, one per cost, kept between chunks by
the ladder (`Lagrangian`, its state in the rung's generations.json): after each
chunk's match a multiplier rises (x `up`) while the learner's measured rate is
over budget and falls (x `down`) while it is under, within [w_min, w_max]
(multiplicative, so it needs no feel for the scale).
Crowning is gated too (`gate`): a candidate is crowned only within every
budget, or (while no one is yet) no worse than the champion it beat, so the
generations can only walk toward the budget, never drift away from it.

A budget can be a number, or None with `budget_frac`: then it is set at the
rung's first match to that share of the champion's own rate (generation 0's),
and kept. With the gate, a budget under generation 0's rate tightens the cost
over the generations: each champion no worse than the one it beat, until the
budget is met. (Until 2026-11-30 an `economy` rung after sumo did this for body
stamina, against sumo's final champion; it is the "drain" cost now.)

"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import numpy as np


@dataclass(frozen=True)
class CostSpec:
    name: str
    signal: Callable          # (env, i) -> float >= 0, wrestler i's cost this control step
    doc: str = ""


# ------------------------------------------------------------------ the costs
# head: jolting your own head. The posture cost (stages.Stage.posture_terms) prices
# every head acceleration from 5 m/s^2 and saturates at 10, which a bout's ordinary
# shoving passes all the time; this one ignores the first HEAD_FLOOR and saturates
# only at HEAD_FLOOR + 2 x HEAD_SCALE, so it tells a snap of the head (a jolt:
# env.HEAD_LIN_FLOOR, 40, is where measure.py starts logging) from a busy bout.
# It can't tell who caused a jolt: being struck in the head costs too, so it also
# prices leaving the head open (the game turns slightly non-zero-sum; harmless with
# frozen opponents, and the crowning test stays on bouts plus the budget).
HEAD_FLOOR = 15.0     # m/s^2
HEAD_SCALE = 25.0     # m/s^2: 1 at HEAD_FLOOR + HEAD_SCALE
HEAD_CAP = 4.0


def _head(env, i: int) -> float:
    x = max(0.0, env.head_acc[i] - HEAD_FLOOR) / HEAD_SCALE
    return min(x * x, HEAD_CAP)


# drain: body stamina spent by your own effort (sumo/muscles.py end_step: whole-body
# average effort past body_rest_level drains it, grip squeeze counted at grip_body_share;
# impacts taken don't count). As a share of the wrestler's own all-out rate, so 1 at full
# effort on every muscle and 0 at or under the rest level, the same for every body (a
# low-capacity body drains its stamina faster, but that's priced by the bout itself: its
# muscles weaken). Fatigue already costs a wasteful wrestler late in a 60 s bout, and
# posture_terms charges effort on every rung; this is the constraint that each champion
# be no more wasteful than the last (it replaced the economy rung, 2026-11-30).


def _drain(env, i: int) -> float:
    m = env.wrestlers[i].muscles
    return max(0.0, -m.d_body) / m.cfg.body_drain


COSTS: dict[str, CostSpec] = {
    "head": CostSpec("head", _head, "head acceleration past HEAD_FLOOR, squared in HEAD_SCALEs, capped"),
    "drain": CostSpec("drain", _drain, "body stamina drained by own effort, a share of all-out (0..1)"),
}


def priced(weights: dict[str, float]) -> list[str]:
    """The priced costs in their one fixed order (COSTS'): the cost critic's outputs and
    info["cost_signal"]'s entries."""
    return [k for k in COSTS if k in weights]


def parse_weights(s: str | None) -> dict[str, float]:
    """'head=0.2,other=0.1' -> {name: weight}; unknown names refused."""
    out = {}
    for kv in filter(None, (s or "").split(",")):
        k, v = kv.split("=", 1)
        k = k.strip()
        if k not in COSTS:
            raise ValueError(f"no cost {k!r} (sumo/costs.py COSTS: {', '.join(COSTS)})")
        out[k] = float(v)
    return out


def format_weights(w: dict[str, float]) -> str:
    return ",".join(f"{k}={v:.6g}" for k, v in w.items())


# ------------------------------------------------------------------ metering
class CostMeter:
    """Every cost's running total for each wrestler over one episode."""

    def __init__(self, n: int = 2):
        self.n = n
        self.reset()

    def reset(self):
        self.total = {k: [0.0] * self.n for k in COSTS}
        self.t = 0.0

    def step(self, env) -> dict[str, list[float]]:
        """This control step's signals ({name: [per wrestler]}), added to the totals."""
        now = {}
        for k, c in COSTS.items():
            row = [float(c.signal(env, i)) for i in range(min(self.n, len(env.wrestlers)))]
            for i, v in enumerate(row):
                self.total[k][i] += v * env.dt
            now[k] = row
        self.t += env.dt
        return now

    def rates(self, i: int) -> dict[str, float]:
        """Wrestler i's mean signal per second of this episode so far."""
        return {k: self.total[k][i] / max(self.t, 1e-9) for k in COSTS}


# ------------------------------------------------------------------ the multipliers
@dataclass
class CostRule:
    """One cost's constraint on a rung (ladder.py rung key `costs`)."""
    budget: float | None = None   # most mean signal per second; None: budget_frac x gen 0's
    budget_frac: float = 0.75
    # (the scale for the cost critic, train.py --cost-mode critic: a weight prices a unit of
    # cost advantage against a std of the task's; --cost-mode reward wants ~10x smaller)
    w0: float = 0.5
    w_min: float = 0.02
    w_max: float = 10.0
    up: float = 1.5
    down: float = 0.7


@dataclass
class Lagrangian:
    """The multipliers and budgets of a rung's costs, kept between chunks."""
    rules: dict[str, CostRule]
    weight: dict[str, float] = field(default_factory=dict)
    budget: dict[str, float | None] = field(default_factory=dict)

    @classmethod
    def from_state(cls, rules: dict[str, dict], state: dict | None) -> "Lagrangian":
        rs = {k: CostRule(**v) for k, v in rules.items()}
        for k in rs:
            if k not in COSTS:
                raise ValueError(f"rung cost {k!r} is not in sumo/costs.py COSTS")
        state = state or {}
        lg = cls(rs)
        for k, r in rs.items():
            lg.weight[k] = float(state.get("weight", {}).get(k, r.w0))
            b = state.get("budget", {}).get(k)
            lg.budget[k] = float(b) if b is not None else r.budget
        return lg

    def state(self) -> dict:
        return {"weight": dict(self.weight), "budget": dict(self.budget)}

    def weights(self) -> dict[str, float]:
        return dict(self.weight)

    def set_budgets(self, gen0_rates: dict[str, float]) -> list[str]:
        """Fill the relative budgets (None) from the champion's measured rates: at the
        rung's first match generation 0's. Once set, a budget is kept."""
        notes = []
        for k, r in self.rules.items():
            if self.budget[k] is None and k in gen0_rates:
                self.budget[k] = r.budget_frac * gen0_rates[k]
                notes.append(f"{k} budget {self.budget[k]:.4g} ({r.budget_frac:g} x generation 0's {gen0_rates[k]:.4g})")
        return notes

    def update(self, rates: dict[str, float]) -> dict[str, float]:
        """One dual step from the learner's measured rates: over budget, weight x up;
        under, x down. Returns the new weights."""
        for k, r in self.rules.items():
            b = self.budget.get(k)
            if b is None or k not in rates:
                continue
            w = self.weight[k] * (r.up if rates[k] > b else r.down)
            self.weight[k] = float(np.clip(w, r.w_min, r.w_max))
        return self.weights()

    def gate(self, cand: dict[str, float], champ: dict[str, float]) -> tuple[bool, list[str]]:
        """May a candidate with these rates be crowned over a champion with those?
        Within budget, or no worse than the champion (while the budget is still
        out of reach). Returns (ok, reasons it isn't)."""
        why = []
        for k in self.rules:
            b, c = self.budget.get(k), cand.get(k)
            if c is None:
                continue
            ceiling = max(b if b is not None else -np.inf, champ.get(k, np.inf) if b is not None else np.inf)
            if c > ceiling:
                why.append(f"{k} {c:.4g} over budget {b:.4g} and champion's {champ.get(k, float('nan')):.4g}")
        return not why, why
