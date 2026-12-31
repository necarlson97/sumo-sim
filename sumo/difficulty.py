"""Difficulty: one number per rung, from 0 to 1, that training turns up (and, when
the learner struggles, back down) by itself. See docs/glossary.md.

A rung's difficulty drives its *dials*, each a range it moves through linearly:
  push   the stage's Pushes.push_scale: the strongest shove (each shove is still
         drawn anywhere below it), e.g. (0.4, 0.6)
  body   body randomization's share of the league (SumoEnv.set_body_difficulty),
         e.g. (0.5, 1.0)
  hand_hold  the stage's hand-hold (Stage.hand_hold: help that fades), 1 -> -1 on
         the ladder, so gone by difficulty 0.5
  ...    any other dial the stage takes (Stage.DIALS: crouch_walk's depth and
         low_start); a range may run downwards
At difficulty 0 each dial sits at the low end of its range, at 1 at the top.

Past 1 (`top`, train.py --difficulty-max; the ladder's DIFFICULTY_MAX): a type
that keeps passing at 1 goes on, training harder than it is judged. Only the
OVERSHOOT dials follow it, carried on along their line (push: (0.6, 0.8) at 1.5 is
0.9; recover's release, -0.6 -> 0, only starts at 1: 0.3 at 1.5; run's speed and accel; drills' push_press and
belt_press, -2 -> 0, only start at 1: all of push's standing Bs / belt's Bs pressing back at 1.5; drills'
strength, since 2026-12-16: B's muscles 0.8 -> 1 carried on to 1.1 at 1.5, headroom we may never need or beat; carry's jolts, since 2026-12-20: 0 at 0.2, all at 1, ~1.6 at 1.5); the rest stay at their top (body randomization can't draw more than the whole
league, a hand-hold more than gone). The gate is still judged at 1.

Adapting (`Adapter`, run by train.py's DifficultyCallback), in the spirit of
OpenAI's Automatic Domain Randomization and legged_gym's terrain curriculum:
training episodes of the rung's own stage are judged as the ladder judges eval
episodes (`episode_success`). Once `window` of them have finished since the last
change (episodes begun before it don't count), their success share decides:
  >= up          difficulty + step
  < down         difficulty - step, but never below high_water - backslide
  in between     hold
A stage with several episode types (Stage.episode_types) has a difficulty per type
(`TypedAdapter`): each type's own episodes, `window` at a time, move its own
difficulty by the rule above, and each episode runs at the dials of the type it is
(SumoEnv draws the type before the body: SumoEnv.set_type_dials). So a type the
policy has mastered keeps getting harder while one it still struggles with stays
easier. The rung's difficulty is then the types' nominal-weighted mean: what the
ladder logs and the training panel's staircase shows; rehearsal workers run at it.
The ladder sets up and down (DIFFICULTY_UP / _DOWN in ladder.py). The state, with its
history for the training panel, is kept in runs/<run>/difficulty.json: "difficulty",
"high_water", "history" are the rung's (mean); "types" holds each type's
{"difficulty", "high_water", "history"}.

Setting it by hand (since 2026-12-12): a change to what a type is judged by (strike's
win rule) can leave its difficulty, and the high water that floors it, earned under the
old rule. `scripts/difficulty.py set RUN TYPE D [--high-water H]` writes
runs/<run>/difficulty_request.json (`request`); training picks it up at the next rollout
(train.py's DifficultyCallback, `take_request`), or the next chunk's start if none is
running, sets those adapters (high water to D unless given: the floor follows) and
logs it to difficulty_requests.jsonl beside it. No need to stop the ladder.
"""
from __future__ import annotations

import json
import os

from . import run_dirs

STATE_FILE = "difficulty.json"
REQUEST_FILE = "difficulty_request.json"     # a hand-set difficulty waiting for training (module docstring)
REQUEST_LOG = "difficulty_requests.jsonl"    # the ones applied
ALL = "*"                                    # a request for every type (or an untyped rung)
OVERSHOOT = {"push", "release", "speed", "accel", "push_press", "belt_press", "strength", "carry_jolt"}          # dials carried on past difficulty 1 (module docstring)


def episode_success(stage: str, term: bool, trunc: bool, info: dict) -> bool:
    """What one episode counts as for the gate (docs/glossary.md "Success")."""
    if stage in ("static_opponent", "sumo") or stage.startswith("drills"):
        return bool(info.get("win"))
    if "task_ok" in info:              # the stage's own test of the task (goto: got there)
        # (goto_opponent: putting B down or out ends it early, and is a success too; so does
        # finishing a run's lunge)
        return bool(info["task_ok"] and ((trunc and not term) or info.get("win") or info.get("lunge_finished")))
    if "height_err_mean" in info:      # crouch_walk: and held the asked-for height (not harder_perturbed)
        from .stages import STAGES, CrouchWalk
        err = getattr(STAGES.get(stage), "success_err", CrouchWalk.success_err)
        return bool(trunc and not term and info["height_err_mean"] <= err)
    return trunc and not term          # survived to the time limit


def no_result(info: dict) -> bool:
    """An episode that counts neither way (since 2026-12-10): dodge's B finishing itself
    before it got to me (stages.Drills.evaluate's "hiwaza"). The difficulty adapter and
    the teachers leave it out; the gate (ladder._episodes) runs another seed in its place.
    And (since 2026-12-30) an episode played off its type's dials ("off_dial": drills' lift regrip starts, drawn
    apart whatever lift's difficulty), whose result says nothing about the dials."""
    return bool(info.get("hiwaza")) or bool(info.get("off_dial"))


def dial_values(dials: dict, difficulty: float) -> dict[str, float]:
    """Each dial's value at this difficulty: {name: lo + (hi - lo) x difficulty}, past 1
    for the OVERSHOOT dials only (the rest hold at hi)."""
    return {k: round(lo + (hi - lo) * (difficulty if k in OVERSHOOT else min(difficulty, 1.0)), 4)
            for k, (lo, hi) in dials.items()}


# dials renamed since: old name -> new (runs started before still pass the old one)
DIAL_RENAMED: dict[str, str] = {}


def parse_dials(text: str) -> dict:
    """'push=0.4:0.6,body=0.5:1' -> {'push': (0.4, 0.6), 'body': (0.5, 1.0)}."""
    out = {}
    for part in filter(None, text.split(",")):
        name, rng = part.split("=")
        lo, hi = rng.split(":")
        name = name.strip()
        name = DIAL_RENAMED.get(name, name)
        out[name] = (float(lo), float(hi))
    return out


def format_dials(dials: dict) -> str:
    return ",".join(f"{k}={lo}:{hi}" for k, (lo, hi) in dials.items())


def load(run_dir: str) -> dict | None:
    p = os.path.join(run_dir, STATE_FILE)
    if not os.path.exists(p):
        return None
    with open(p) as f:
        state = json.load(f)
    if isinstance(state.get("types"), dict):     # old slot names (strategies.LEGACY) read as today's
        from .strategies import renamed
        state["types"] = {renamed(k): v for k, v in state["types"].items()}
    return state


def save(run_dir: str, state: dict):
    p = os.path.join(run_dir, STATE_FILE)
    tmp = p + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=1)
    run_dirs.replace(tmp, p)


def request(run_dir: str, sets: dict[str, dict]) -> dict:
    """Ask training to set difficulties: {type (or ALL): {"difficulty": D[, "high_water": H]}},
    merged into any request still waiting. Returns the whole waiting request."""
    p = os.path.join(run_dir, REQUEST_FILE)
    waiting = {}
    if os.path.exists(p):
        with open(p) as f:
            waiting = json.load(f)
    waiting.update(sets)
    tmp = p + ".tmp"
    with open(tmp, "w") as f:
        json.dump(waiting, f, indent=1)
    run_dirs.replace(tmp, p)
    return waiting


def take_request(run_dir: str) -> dict | None:
    """The waiting request, removed from the run (None if there is none)."""
    p = os.path.join(run_dir, REQUEST_FILE)
    if not os.path.exists(p):
        return None
    try:                                  # (request() writes it whole by replace: read it, then remove)
        with open(p) as f:
            req = json.load(f)
        os.remove(p)
    except (OSError, ValueError) as e:
        print(f"difficulty request in {run_dir} unreadable, left alone: {e}")
        return None
    return req


def apply_request(adapter, req: dict) -> dict:
    """Set `adapter` (Adapter or TypedAdapter) as `req` asks. Returns {key: (difficulty,
    high_water)} of what was set; key None for an untyped adapter. Unknown types are skipped."""
    subs = adapter.by if isinstance(adapter, TypedAdapter) else {None: adapter}
    done = {}
    for key, want in req.items():
        targets = list(subs) if key == ALL or (key is not None and None in subs) else [key]
        for t in targets:
            if t not in subs:
                print(f"difficulty request: no type {key!r} here (types: {', '.join(map(str, subs))})")
                continue
            subs[t].set(float(want["difficulty"]), want.get("high_water"))
            done[t] = (subs[t].difficulty, subs[t].high_water)
    return done


class Adapter:
    """The difficulty and its rule (module docstring)."""

    def __init__(self, difficulty: float, high_water: float | None = None, up: float = 0.6,
                 down: float = 0.3, step: float = 0.02, window: int = 60, backslide: float = 0.2,
                 types: dict[str, float] | None = None, top: float = 1.0):
        self.types = types or {}      # {episode type: nominal share}; {} = plain success share
        self.difficulty = float(difficulty)
        self.high_water = max(self.difficulty, float(high_water if high_water is not None else difficulty))
        self.up, self.down, self.step, self.window, self.backslide = up, down, step, window, backslide
        self.top = top                # the most it rises to (past 1: training harder than the gate)
        self.results: list[tuple[bool, str | None]] = []

    def set(self, difficulty: float, high_water: float | None = None):
        """By hand (`request`): the difficulty, the high water (to the difficulty unless
        given, so the floor follows it down), and a fresh window."""
        self.difficulty = round(min(max(float(difficulty), 0.0), self.top), 4)
        self.high_water = max(self.difficulty, float(high_water if high_water is not None else self.difficulty))
        self.results = []

    @property
    def floor(self) -> float:
        return round(max(0.0, self.high_water - self.backslide), 4)

    def rate(self) -> float:
        """The window's success share, nominal-weighted over episode types if any."""
        by: dict = {}
        for ok, kind in self.results:
            by.setdefault(kind if kind in self.types else None, []).append(ok)
        if not self.types or None in by:
            return sum(ok for ok, _ in self.results) / len(self.results)
        w = sum(self.types[k] for k in by)
        return sum(self.types[k] * sum(v) / len(v) for k, v in by.items()) / w

    def add(self, ok: bool, kind: str | None = None) -> float | None:
        """One finished episode (begun at the current difficulty) of episode type
        `kind`. Returns the success share that decided a change, when the
        difficulty changed."""
        self.results.append((bool(ok), kind))
        if len(self.results) < self.window:
            return None
        rate = self.rate()
        self.results = []
        if rate >= self.up and self.difficulty < self.top:
            new = min(self.top, self.difficulty + self.step)
        elif rate < self.down and self.difficulty > self.floor:
            new = max(self.floor, self.difficulty - self.step)
        else:
            return None            # hold: a fresh window starts
        self.difficulty = round(new, 4)
        self.high_water = max(self.high_water, self.difficulty)
        return rate


class TypedAdapter:
    """One Adapter per episode type (module docstring): `add` routes each finished
    episode to its type's. `difficulty` / `high_water` are the nominal-weighted means."""

    def __init__(self, types: dict[str, float], start: dict[str, tuple[float, float | None]],
                 **rule):
        tot = sum(types.values())
        self.types = {t: w / tot for t, w in types.items()}
        self.by = {t: Adapter(*start.get(t, (0.0, None)), **rule) for t in self.types}
        any_ = next(iter(self.by.values()))
        self.up, self.down, self.window = any_.up, any_.down, any_.window

    @classmethod
    def from_state(cls, types: dict[str, float], state: dict, default: float, **rule) -> "TypedAdapter":
        """From a difficulty.json: each type's own if it has one, else the rung's
        (a run from before per-type difficulty: every type starts where it was)."""
        per = state.get("types", {})
        d0, hw0 = state.get("difficulty", default), state.get("high_water")
        return cls(types, {t: (per[t]["difficulty"], per[t].get("high_water")) if t in per else (d0, hw0)
                           for t in types}, **rule)

    def _mean(self, attr: str) -> float:
        return round(sum(w * getattr(self.by[t], attr) for t, w in self.types.items()), 4)

    @property
    def difficulty(self) -> float:
        return self._mean("difficulty")

    @property
    def high_water(self) -> float:
        return self._mean("high_water")

    def of(self, kind: str) -> float:
        return self.by[kind].difficulty

    def add(self, ok: bool, kind: str | None = None) -> float | None:
        """One finished episode of type `kind` (begun at that type's current
        difficulty). Returns the success share that decided a change of that type's
        difficulty, when it changed; episodes of no known type are ignored."""
        if kind not in self.by:
            return None
        return self.by[kind].add(ok)
