"""A SumoEnv for a ladder rung as its training workers see it now: the rung's opponent, the
wrestler's body (randomized as the run trains it), the dials at the rung's difficulty, each episode
type's own dials (difficulty.json), and the run's progress into the rung (rung_start.txt).

For the tools that replay what training does (probe.py, lift_check.py, lift_farm_check.py,
tune_gait_policy.py). The gate's view (every dial at its top, judge mode) is ladder.evaluate's.
"""
from __future__ import annotations

import os


def worker_env(stage: str, wrestler: str | None, model: str | None = None, *, assisted: bool = True,
               body: bool = True, pinned: dict | None = None, record: bool = False,
               full_shikiri: bool = False):
    """`stage`'s rung env for `wrestler` (None: the default body).

    assisted: the dials at the rung's difficulty and per type (False: the stage's own, the tops);
    body: the body randomized as the run trains it (only if it does); pinned: dial values set on top,
    for every type; model: the policy zip whose rung_start.txt gives the progress (Stage.set_progress);
    full_shikiri: shikiri starts all the way down (as the gate)."""
    if wrestler:
        os.environ["SUMO_WRESTLER"] = wrestler        # (stages.find_policy: B's policy)
    import ladder
    from sumo import difficulty as difficulty_mod
    from sumo import roster
    from sumo.env import SumoEnv
    ladder.WRESTLER = wrestler
    rung = ladder.BY_STAGE.get(stage, {})
    kw = {}
    if rung.get("opponent"):
        opp = ladder.best_of(rung["opponent"])
        if opp:
            kw["opponent_path"] = opp
    env = SumoEnv(stage, stage_kwargs=kw, record=record,
                  athletes=[roster.resolve_athlete(wrestler)] if wrestler else None)
    if full_shikiri and hasattr(env.stage, "full_shikiri_prob"):
        env.stage.full_shikiri_prob = 1.0

    pinned = dict(pinned or {})
    randomized = os.path.exists(ladder.dr_state_path(stage)) or \
        os.path.exists(os.path.join(ladder.run_dir(stage), "difficulty.json"))
    body_d = ladder.body_difficulty(rung) if rung and body and randomized else None
    env.set_body_difficulty(body_d or 0.0)
    if rung and assisted:
        d = {k: v for k, v in ladder.dials(rung).items() if k != "body"}
        if d:
            env.set_dials(difficulty_mod.dial_values(d, ladder.rung_difficulty(rung)))
    if pinned:
        env.set_dials(pinned)
    per = (difficulty_mod.load(ladder.run_dir(stage)) or {}).get("types") if assisted else None
    env.set_type_dials({t: {**{k: v for k, v in e.get("values", {}).items() if k != "body" or body_d},
                            **pinned} for t, e in per.items()} if per else None)
    if assisted and model:
        set_progress_from(env, model)
    return env


def set_progress_from(env, model: str) -> None:
    """The env's progress into the rung: `model`'s timesteps past its rung_start.txt (if both are there)."""
    from sumo.train_info import _num_timesteps
    try:
        with open(os.path.join(os.path.dirname(model), "rung_start.txt")) as f:
            env.set_progress(max(0, _num_timesteps(model) - int(f.read().strip())))
    except (OSError, TypeError, ValueError):
        pass
