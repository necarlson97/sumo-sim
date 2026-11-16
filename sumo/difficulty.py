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

Adapting (`Adapter`, run by train.py's DifficultyCallback), in the spirit of
OpenAI's Automatic Domain Randomization and legged_gym's terrain curriculum:
training episodes of the rung's own stage are judged as the ladder judges eval
episodes (`episode_success`). Once `window` of them have finished since the last
change (episodes begun before it don't count), their success share decides:
  >= up          difficulty + step
  < down         difficulty - step, but never below high_water - backslide
  in between     hold
A stage with several episode types (Stage.episode_types) is judged on their
nominal mix: the window's success share per type, weighted by its nominal share
(over the types the window has), so the teacher (sumo/teacher.py) sampling a hard
type more doesn't read as the rung getting harder.
The ladder sets up = the rung's gate and down = half of it. The state, with its
history for the training panel, is kept in runs/<run>/difficulty.json.
"""
from __future__ import annotations

import json
import os

STATE_FILE = "difficulty.json"


def episode_success(stage: str, term: bool, trunc: bool, info: dict) -> bool:
    """What one episode counts as for the gate (docs/glossary.md "Success")."""
    if stage in ("static_opponent", "sumo", "economy") or stage.startswith("mannequin_"):
        return bool(info.get("win"))
    if stage.startswith("box_"):
        return term and not info.get("fell") and not info.get("out")
    if "task_ok" in info:              # the stage's own test of the task (goto: got there)
        return bool(trunc and not term and info["task_ok"])
    if "height_err_mean" in info:      # crouch_walk: and held the asked-for height
        from .stages import CrouchWalk
        return bool(trunc and not term and info["height_err_mean"] <= CrouchWalk.success_err)
    return trunc and not term          # survived to the time limit


def dial_values(dials: dict, difficulty: float) -> dict[str, float]:
    """Each dial's value at this difficulty: {name: lo + (hi - lo) x difficulty}."""
    return {k: round(lo + (hi - lo) * difficulty, 4) for k, (lo, hi) in dials.items()}


def parse_dials(text: str) -> dict:
    """'push=0.4:0.6,body=0.5:1' -> {'push': (0.4, 0.6), 'body': (0.5, 1.0)}."""
    out = {}
    for part in filter(None, text.split(",")):
        name, rng = part.split("=")
        lo, hi = rng.split(":")
        out[name.strip()] = (float(lo), float(hi))
    return out


def format_dials(dials: dict) -> str:
    return ",".join(f"{k}={lo}:{hi}" for k, (lo, hi) in dials.items())


def load(run_dir: str) -> dict | None:
    p = os.path.join(run_dir, STATE_FILE)
    if not os.path.exists(p):
        return None
    with open(p) as f:
        return json.load(f)


def save(run_dir: str, state: dict):
    p = os.path.join(run_dir, STATE_FILE)
    tmp = p + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=1)
    os.replace(tmp, p)


class Adapter:
    """The difficulty and its rule (module docstring)."""

    def __init__(self, difficulty: float, high_water: float | None = None, up: float = 0.6,
                 down: float = 0.3, step: float = 0.02, window: int = 60, backslide: float = 0.2,
                 types: dict[str, float] | None = None):
        self.types = types or {}      # {episode type: nominal share}; {} = plain success share
        self.difficulty = float(difficulty)
        self.high_water = max(self.difficulty, float(high_water if high_water is not None else difficulty))
        self.up, self.down, self.step, self.window, self.backslide = up, down, step, window, backslide
        self.results: list[tuple[bool, str | None]] = []

    @property
    def floor(self) -> float:
        return max(0.0, self.high_water - self.backslide)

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
        if rate >= self.up and self.difficulty < 1.0:
            new = min(1.0, self.difficulty + self.step)
        elif rate < self.down and self.difficulty > self.floor:
            new = max(self.floor, self.difficulty - self.step)
        else:
            return None            # hold: a fresh window starts
        self.difficulty = round(new, 4)
        self.high_water = max(self.high_water, self.difficulty)
        return rate
