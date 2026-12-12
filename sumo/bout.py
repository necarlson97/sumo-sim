"""Run sumo bouts between two given athletes, each driven by its own frozen policy.

Bouts use the `sumo` stage (both start in shikiri; a non-sole floor touch or
stepping out loses). A bout that reaches the time limit, or where both go down
in the same step, is a draw.

`BoutPool` runs many bouts in parallel worker processes. Each worker keeps one
env (rebuilt per matchup) and caches loaded policies by path.
"""
from __future__ import annotations

import multiprocessing as mp
import os
from dataclasses import dataclass, field

from .athlete import Athlete
from .kimarite import classify
from .training import MP_START


@dataclass
class BoutSpec:
    east: Athlete
    west: Athlete
    east_policy: str            # path to a .zip (with its _vecnormalize.pkl)
    west_policy: str
    seed: int = 0
    replay: str | None = None   # write a Godot replay here
    meta: dict = field(default_factory=dict)   # passed back untouched
    replay_meta: dict = field(default_factory=dict)   # extra meta for the replay (any JSON)
    # joint areas each side has wrapped from earlier injuries (conditions.History.wrapped), for the replay
    wraps: tuple[list, list] = ([], [])
    # viewing only: s the replay plays on past the decision, the fight policies still driving
    # (continuation.Bout; docs/ceremonies.md "Post-bout"). The result, measurements and
    # highlights stay the bout's to its decision (canon ignores what comes after); costs a
    # second run of the bout, so leave it 0 in training, the gate and honbasho results.
    tail: float = 0.0


@dataclass
class BoutResult:
    winner: int | None          # 0 east, 1 west, None draw
    seconds: float
    how: str                    # "fell", "out", "kinjite" (punch foul), "both", "time"
    meta: dict
    kimarite: str | None = None  # the winning technique (see kimarite.py), None for a draw
    finish: dict = field(default_factory=dict)   # the features it was named from
    # body stamina each side drained by its own effort (impacts excluded), per second
    drain_rate: tuple[float, float] = (0.0, 0.0)
    # each side's joint injuries in this bout (injuries.JointLoads.injuries)
    injuries: tuple[list, list] = ([], [])
    # each side's strikes landed (sumo/strikes.py): {"n": count, "smack": summed smacking force, N}
    strikes: tuple[dict, dict] = ({"n": 0, "smack": 0.0}, {"n": 0, "smack": 0.0})
    # the bout's measurements (sumo/measure.py), whether or not a replay was written
    measure: dict = field(default_factory=dict)
    # each side's behaviour costs, mean signal per second ({name: rate}; sumo/costs.py)
    costs: tuple[dict, dict] = ({}, {})
    # the bout's highlight values (sumo/highlights.py features), for picking a round's highlights
    highlight: dict = field(default_factory=dict)


def strike_totals(env, i: int) -> dict:
    ev = env.strikes[i].events if env.strikes else []
    return {"n": len(ev), "smack": round(sum(e["smack"] for e in ev), 1)}


def run_bout(env, policies, spec: BoutSpec) -> BoutResult:
    """`env` must be a two-wrestler SumoEnv on the sumo stage."""
    env.set_athletes([spec.east, spec.west])
    env.record = True      # always: the measurements need the recording (the file only if spec.replay)
    env.track_joints = True
    obs, _ = env.reset(seed=spec.seed)
    env.stage._policy = policies[1]           # the stage drives wrestler B
    info, term = {}, False
    while True:
        obs, _, term, trunc, info = env.step(env.drive(0, policies[0], obs))
        if term or trunc:
            break
    if info.get("win"):
        winner = 0
    elif info.get("loss"):
        winner = 1
    else:
        winner = None
    loser = None if winner is None else 1 - winner
    if not term:
        how = "time"
    elif winner is None:
        how = "both"
    elif env.fouled(loser):
        how = "kinjite"
    else:
        how = "out" if env.events["out_of_ring"][loser] else "fell"
    if how == "kinjite":      # a foul loss is recorded as hansoku, not a technique
        foul = env.strikes[loser].foul
        kimarite, finish = "hansoku", {"foul": "punch", "peak": foul["peak"], "smack": foul["smack"], "speed": foul["speed"],
                                       "part": foul["part"], "hand": foul["hand"]}
    else:
        kimarite, finish = classify(env, winner)
    injuries = tuple(env.joint_loads.injuries(i) for i in range(2))
    from .measure import measure, write_with_head
    from .replay import build_replay
    # stamina drained per second (highlights' "drain"; kept in the meta for sumo/interview.py)
    drain = tuple(w.muscles.effort_drained / max(env.t, env.dt) for w in env.wrestlers)
    meta = {"east": spec.east.name, "west": spec.west.name, "winner": winner, "how": how,
            "kimarite": kimarite, "finish": finish,
            "wraps": {"east": list(spec.wraps[0]), "west": list(spec.wraps[1])},
            "injuries": {"east": injuries[0], "west": injuries[1]},
            "drain": [round(float(d), 6) for d in drain],
            **{k: v for k, v in spec.meta.items() if isinstance(v, (str, int, float))},
            **spec.replay_meta}
    data = build_replay(env, env.frames, meta, props=())          # a real bout: both wrestlers are themselves
    head = measure(data)
    strikes = tuple(strike_totals(env, i) for i in range(2))
    meter = getattr(env.stage, "cost_meter", None)
    costs = tuple(meter.rates(i) for i in range(2)) if meter is not None else ({}, {})
    seconds = round(env.t, 2)      # (before a tail's second run moves env.t)
    if spec.replay:
        shown = data
        if spec.tail > 0:
            shown = _tail_replay(env, policies, spec, meta, winner)
        os.makedirs(os.path.dirname(spec.replay) or ".", exist_ok=True)
        write_with_head(shown, spec.replay, head)      # (the head: the bout to its decision)
    try:
        from .highlights import features
        hl = features(data, head, winner, how, drain, tuple(float(w.body.mass) for w in env.wrestlers))
    except Exception as e:    # never lose a bout over a highlight value
        hl = {"error": repr(e)}
    return BoutResult(winner, seconds, how, spec.meta, kimarite, finish, drain, injuries, strikes, head,
                      costs, hl)


def _tail_replay(env, policies, spec: BoutSpec, meta: dict, winner) -> dict:
    """The bout again from its seed, played on `spec.tail` s past the decision with the same
    policies (continuation.Bout, which matches run_bout's loop to the bit up to the decision:
    scripts/continue_bout.py --check). Called after the bout's own results are taken."""
    from .continuation import Bout, Driver
    from .replay import build_replay
    obs, _ = env.reset(seed=spec.seed)
    env.stage._policy = policies[1]
    bout = Bout(env, Driver("fight", policies[0]), Driver("fight", policies[1]), after=spec.tail, obs=obs)
    while not bout.done:
        bout.step()
    bout.end()
    tail = {"after": spec.tail, "decided_t": round(bout._decided_t, 3) if bout.decided else None}
    if bout.winner != winner:          # (shouldn't happen: the same seed and policies)
        tail["mismatch"] = f"played on: winner {bout.winner}, bout: {winner}"
    return build_replay(env, env.frames, {**meta, **bout.meta(), "tail": tail}, props=())


# ---------------------------------------------------------------------- workers
_env = None
_policies: dict = {}


def _init_worker():
    import torch
    torch.set_num_threads(1)


def _policy(path):
    from .opponent import FrozenPolicy
    if path not in _policies:
        _policies[path] = FrozenPolicy(path)
    return _policies[path]


def _work(spec: BoutSpec) -> BoutResult:
    global _env
    if _env is None:
        from .env import SumoEnv
        _env = SumoEnv("sumo")
    return run_bout(_env, (_policy(spec.east_policy), _policy(spec.west_policy)), spec)


class BoutPool:
    def __init__(self, workers: int = 8):
        self.pool = mp.get_context(MP_START).Pool(workers, initializer=_init_worker)

    def run(self, specs: list[BoutSpec]):
        """Yield results in completion order."""
        yield from self.pool.imap_unordered(_work, specs)

    def run_all(self, specs: list[BoutSpec]) -> list[BoutResult]:
        """Results in the same order as specs."""
        return self.pool.map(_work, specs)

    def close(self):
        self.pool.close()
        self.pool.join()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

