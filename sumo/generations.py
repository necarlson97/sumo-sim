"""Self-play generations, as the viewer's stat card shows them.

The sumo rung climbs in generations (scripts/ladder.py: runs/<run>/champions/gen_NNN.zip):
the learner is the challenger, crowned the next generation if it beats the current
champion. A replay's meta "gen" says who is which, keyed by the wrestler's prefix:

    {"a_": {"gen": 13, "role": "challenger"}, "b_": {"gen": 12, "role": "champion"}}

role: "challenger" (the learner; gen is the one it would be crowned as), "champion" (the
newest champion), "former champion" (an older one: the crowning check against cycling),
"learner" (training, live.py) or "pool" (a training opponent from runs/<run>/pool, gen
None, "steps" its snapshot's step count).
"""
from __future__ import annotations

import glob
import os
import re


def gen_of(path: str) -> int | None:
    """The generation of a champion's file (gen_NNN.zip), None for any other policy."""
    m = re.fullmatch(r"gen_(\d+)\.zip", os.path.basename(path))
    return int(m.group(1)) if m else None


def newest(champions_dir: str) -> int | None:
    """The newest generation crowned in a champions folder, None if it has none."""
    gens = [gen_of(p) for p in glob.glob(os.path.join(champions_dir, "gen_*.zip"))]
    return max((g for g in gens if g is not None), default=None)


def match_meta(cand_east: bool, opp_path: str) -> dict:
    """Meta "gen" for a crowning match bout: the learner (east when `cand_east`) against
    the champion at `opp_path` (runs/<run>/champions/gen_NNN.zip)."""
    og = gen_of(opp_path)
    top = newest(os.path.dirname(opp_path))
    cand = {"gen": None if top is None else top + 1, "role": "challenger"}
    opp = {"gen": og, "role": "champion" if og is not None and og == top else "former champion"}
    return {"a_": cand, "b_": opp} if cand_east else {"a_": opp, "b_": cand}


def pool_meta(opponent_pool: str, opp_path: str | None) -> dict:
    """Meta "gen" for a training episode (wrestler A the learner) against a pool snapshot
    (runs/<run>/pool/opp_<steps>.zip)."""
    top = newest(os.path.join(os.path.dirname(os.path.normpath(opponent_pool)), "champions"))
    out = {"a_": {"gen": None if top is None else top + 1, "role": "learner"}}
    if opp_path:
        m = re.fullmatch(r"opp_(\d+)\.zip", os.path.basename(opp_path))
        out["b_"] = {"gen": gen_of(opp_path), "role": "pool", "steps": int(m.group(1)) if m else None}
    return out
