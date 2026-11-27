"""Snapshots of a running SumoEnv: everything needed to carry on from a moment exactly
as if it had never stopped, for continuing a bout (the same or other policies at the
helm from there) and for branching several continuations off one moment.

    snap = snapshot(env)          # (SumoEnv.snapshot)
    ... env.step(...) ...
    restore(env, snap)            # back to that moment; restore again for another branch

A snapshot holds three things:

- MjData: all of it (mj_copyData), not just mj_getState's integration state. After
  mj_step the derived quantities (xpos, contacts, cfrc, ...) are still those of the
  step's start, and the env's Python reads them between steps (observe, the contact
  scan, the touch block), so an mj_forward on a restored qpos would not be the same
  bits. The warm start (qacc_warmstart) comes along with it.
- The model constants a stage changes for an episode (MODEL_FIELDS: Recover's and
  Locomotion's lowered gravity, geom friction / priority; sumo/human.py's joint damping and
  armature); everything else in the
  model is fixed at build.
- The env's Python state: a deep copy of its __dict__ (wrestlers' grips, muscles,
  last action and gait phase, controller targets, hit trackers; the stage's own
  state; strike, injury and finish trackers; the recording logs, so a restored env
  goes on recording one seamless replay; the RNG). Objects that hold no episode state
  or must stay shared are not copied (_shared): the model and every MjData (the
  wrestlers' IK scratch data included), the env itself (trackers point back at it),
  frozen policies (torch, read-only) and a renderer.

A snapshot belongs to the env's current build: restore() refuses one taken on another
model (a reset that rebuilt for other athletes). It is in memory only for now (a file
needs the build's athletes saved to rebuild first). scripts/snapshot_check.py checks
the round trip is bit-exact."""
from __future__ import annotations

import copy
from dataclasses import dataclass

import mujoco
import numpy as np

# model constants stages change per episode (grep for "env.model." assignments when adding one)
MODEL_FIELDS = (("opt", "gravity"), (None, "geom_friction"), (None, "geom_priority"),
                (None, "dof_damping"), (None, "dof_armature"))   # (the last two: sumo/human.py)
# env attributes never copied (rebuilt or not episode state)
_SKIP = ("_renderer",)


@dataclass
class Snapshot:
    model: object                 # the build it belongs to (identity checked on restore)
    data: mujoco.MjData
    consts: dict
    state: dict
    t: float                      # env.t, for messages


def _model_arr(m, owner, name):
    return getattr(getattr(m, owner) if owner else m, name)


def _shared(env, root: dict) -> dict:
    """deepcopy memo of everything in `root` that snapshots share rather than copy
    (see the docstring)."""
    from .opponent import FrozenPolicy
    keep = (mujoco.MjModel, mujoco.MjData, mujoco.Renderer, FrozenPolicy)
    memo = {id(env): env}
    seen = set()
    stack = [root]
    while stack:
        x = stack.pop()
        if id(x) in seen:
            continue
        seen.add(id(x))
        if isinstance(x, keep):
            memo[id(x)] = x
            continue
        if isinstance(x, (np.ndarray, str, bytes, int, float, bool, type(None))):
            continue
        if isinstance(x, dict):
            stack.extend(x.values())
        elif isinstance(x, (list, tuple, set, frozenset)):
            stack.extend(x)
        elif hasattr(x, "__dict__") and not isinstance(x, type):
            stack.append(vars(x))
    return memo


def snapshot(env) -> Snapshot:
    m = env.model
    data = mujoco.MjData(m)
    mujoco.mj_copyData(data, m, env.data)
    consts = {(o, n): _model_arr(m, o, n).copy() for o, n in MODEL_FIELDS}
    state = {k: v for k, v in vars(env).items() if k not in ("model", "data") + _SKIP}
    state = copy.deepcopy(state, _shared(env, state))
    return Snapshot(m, data, consts, state, float(env.t))


def restore(env, snap: Snapshot) -> None:
    """Put `env` back at the snapshot's moment. The snapshot is left untouched, so it
    can be restored again (each restore gets its own copy of the Python state)."""
    if env.model is not snap.model:
        raise ValueError(f"snapshot at t={snap.t:.3f} belongs to another build of the model "
                         "(the env was rebuilt since: other athletes or scene)")
    m = env.model
    mujoco.mj_copyData(env.data, m, snap.data)
    for (o, n), v in snap.consts.items():
        _model_arr(m, o, n)[:] = v
    state = copy.deepcopy(snap.state, _shared(env, snap.state))
    for k in [k for k in vars(env) if k not in ("model", "data") + _SKIP and k not in state]:
        delattr(env, k)           # (made after the snapshot)
    vars(env).update(state)
