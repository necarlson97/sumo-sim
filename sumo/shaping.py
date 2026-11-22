"""Potential-based reward shaping that ends properly.

Ng, Harada & Russell (1999): paying F = gamma Phi(s') - Phi(s) leaves the best policy
unchanged, provided the terminal state's Phi is 0 (or a constant). Every potential
here is positive near what the rung wants (Phi up to 30 standing at B in goto_opponent),
so standing there pays (gamma - 1) Phi a step, a cost the approach was paid for in
advance. Before 2026-11-21 an episode that ended (a fall, a win, a drill's outcome, a
stall) never paid back the last Phi: the ending step paid gamma Phi' - Phi as any other,
or nothing at all where task_reward was skipped (a fall). Ending an episode then saved
the cost of standing close for ever after: a fall right by B in goto_opponent cost the
fall penalty (10) minus ~30 of shaping saved, so falling (or winning) once close was
paid for. The fix: on a terminal step (not a time-limit truncation, which PPO
bootstraps through) the env asks the stage to close its potentials, and each pays the
difference to a terminal Phi of 0: -gamma Phi' if it was stepped this step (its Phi'
is the ending state's), else -Phi (its last state, the step that ended skipped it).

Over any episode that ends, the shaping then sums to -Phi(start) (discounted), whatever
the policy did.
"""
from __future__ import annotations


class Potential:
    """One shaping potential: step(env, phi) returns gamma phi - (last phi), 0 on the
    first step (or from `start` if given); close(env) returns the terminal correction
    and forgets the last phi."""

    def __init__(self, gamma: float = 0.99, start: float | None = None):
        self.gamma = float(gamma)
        self.prev = start
        self._at = None              # env.t of the last step()

    def step(self, env, phi: float) -> float:
        f = 0.0 if self.prev is None else self.gamma * phi - self.prev
        self.prev, self._at = float(phi), env.t
        return f

    def close(self, env) -> float:
        if self.prev is None:
            return 0.0
        f = -self.gamma * self.prev if self._at == env.t else -self.prev
        self.prev, self._at = None, None
        return f


def find(*owners) -> list[Potential]:
    """The Potentials among the owners' attributes, and their attributes' (one level
    down: a stage's tracker or step plan)."""
    out, seen = [], set()
    for o in owners:
        for v in list(vars(o).values()):
            for p in [v, *(vars(v).values() if hasattr(v, "__dict__") and not isinstance(v, type) else ())]:
                if isinstance(p, Potential) and id(p) not in seen:
                    seen.add(id(p))
                    out.append(p)
    return out


def close_all(env, *owners) -> float:
    """The terminal correction of every Potential the owners hold (see the docstring)."""
    return sum(p.close(env) for p in find(*owners))
