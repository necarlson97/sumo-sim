"""Self-distillation of goal-following into the opponent inputs (goto_opponent).

goto_facing taught the policy to walk to a spot given in the goal command (C_GOAL,
C_FACE). goto_opponent wants the same walk with no goal, the target read from the
opponent block alone, as in a bout. Its hand-hold gives the goal in whole episodes,
and those are told apart by the goal's valid flag, so the walk never carried over:
with the goal the policy wins ~90% of episodes, without it it stood still
(2026-11-18, ladder.log).

So the teacher is the policy as it was when distillation began (a frozen copy, saved
in the run as distill_teacher.zip with its own normalizer), shown the goal
goto_opponent's hand-hold would give (GotoOpponent._spot: `stand_off` m short of their
pelvis, facing them); the student is the training policy on the real input. On every
minibatch sample that has an opponent and no goal, the loss pulls the student's mean
action toward the teacher's (a privileged teacher -> student distillation, as Chen et
al. 2019 "Learning by Cheating", Lee et al. 2020, Haarnoja et al. 2024 with its KL to
the teacher policies):

  L_distill = coef * mean over those samples, and action dims, of (mu(s) - mu_T(s + goal))^2

The teacher must be frozen. The first version (2026-11-18) used the live network,
gradient stopped, as its own teacher: the cheapest way to close the gap was then
to stop listening to the goal inputs at all, which teacher and student both did,
and in ~4M steps goto_facing's return fell from ~530 to ~20 (it no longer went to
its goal) and the balance went with it (falls on every stage).

The goal is built from the sample's own (normalized) observation: their pelvis in my
heading frame is in the opponent block, so nothing new rides in the rollout buffer.
Rungs without an opponent (the rehearsals) have no such samples.
"""
from __future__ import annotations

import torch as th

from .env import BOX_DIM, OPP_DIM, OPP_PRESENT, SELF_DIM

CMD0 = SELF_DIM + OPP_DIM + BOX_DIM          # the command block's first column
GOAL = slice(CMD0 + 2, CMD0 + 5)             # stages.C_GOAL: x, y, valid
FACE = slice(CMD0 + 5, CMD0 + 8)             # stages.C_FACE: cos, sin, valid
OPP_XY = slice(SELF_DIM + 1, SELF_DIM + 3)   # their pelvis, my heading frame (env.observe)


def with_goal(raw: th.Tensor, stand_off: float) -> tuple[th.Tensor, th.Tensor]:
    """(raw observations with the goal and facing commands filled in from the opponent
    block, mask of the samples it applies to: an opponent present, no goal given)."""
    present = raw[:, OPP_PRESENT] > 0.5
    no_goal = raw[:, GOAL.stop - 1] < 0.5
    rel = raw[:, OPP_XY]
    dist = th.linalg.norm(rel, dim=1, keepdim=True).clamp_min(1e-6)
    u = rel / dist
    one = th.ones_like(dist)
    out = raw.clone()
    out[:, GOAL] = th.cat([rel - stand_off * u, one], dim=1)
    out[:, FACE] = th.cat([u, one], dim=1)
    return out, present & no_goal
