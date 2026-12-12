"""A rung's dummy B alone: episodes as training runs them, A moved 1.8 m from B (left standing on its own
policy, play_on so its fall ends nothing), B judged over T s: falls, how far it drifts. FLAT=0 feeds the
dummies' flat inputs as before 2026-12-11 (opponent.FrozenPolicy.flat_inputs).
Usage: dummy_alone.py STAGE[:goal] N SEED [T]"""
import os, sys, collections
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")); sys.path[:0] = [ROOT, os.path.join(ROOT, "scripts")]
import numpy as np, mujoco
import sumo
from sumo import opponent as O
O.FrozenPolicy.flat_inputs = os.environ.get("FLAT", "1") == "1"
from rung_env import worker_env
spec, N, S = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]); T = float(sys.argv[4]) if len(sys.argv) > 4 else 10.0
stage, _, goal = spec.partition(":")
model = os.path.join(ROOT, "runs", "probe", "snap_dodge", "latest.zip")
env = worker_env(stage, "median", model)
if goal: env.stage.set_goal(goal)
SUB = os.environ.get("STAND_BY")           # e.g. run: the standing dummy replaced by that rung's best, blind, on HUMAN
if SUB:
    from sumo.stages import find_policy
    from sumo.body_tune import HUMAN
    sub = O.FrozenPolicy(find_policy(SUB)); sub.blind = True
A = O.FrozenPolicy(model)
rows = []
for i in range(N):
    obs, _ = env.reset(seed=S + i); env.play_on = True
    st = env.stage
    if SUB and not getattr(st, "_advancing", False) and not getattr(st, "_charging", False):
        st._policy = sub; env.set_tune(1, HUMAN); obs = env.observe(0)
    kind = "advancing" if getattr(st, "_advancing", False) else ("charging" if getattr(st, "_charging", False) else "standing")
    d = env.data
    bp0 = d.xpos[env.opp.b["pelvis"]][:2].copy(); ap = d.xpos[env.me.b["pelvis"]][:2]
    u = ap - bp0; u = u / max(np.linalg.norm(u), 1e-6)
    q = env.me.root_q
    if kind != "advancing":           # (an advancing B walks at A: leave A where it is)
        d.qpos[q:q + 2] = bp0 + 6.0 * u   # parked outside the ring, on a zero action (play_on: its ring-out ends nothing)
        d.qvel[env.me.root_d:env.me.root_d + 6] = 0; mujoco.mj_forward(env.model, d); obs = env.observe(0)
    how = "up"
    while env.t < T:
        obs, *_ = env.step(np.zeros(env.action_space.shape) if kind != "advancing" else env.drive(0, A, obs))
        if env.fell(1): how = "fell"; break
        if env.events["out_of_ring"][1]: how = "out"; break
        if kind != "advancing" and np.linalg.norm(d.xpos[env.me.b["pelvis"]][:2] - d.xpos[env.opp.b["pelvis"]][:2]) < 1.5: how = "A near"; break
    drift = float(np.linalg.norm(d.xpos[env.opp.b["pelvis"]][:2] - bp0))
    pol = os.path.basename(os.path.dirname(getattr(st._policy, "path", "") or "")) if kind == "standing" else kind
    rows.append((kind, how, env.t, drift))
    print(f"seed {S+i} {kind:9s} {pol:26s} {how:4s} t {env.t:5.2f} drift {drift:.2f}", flush=True)
for k in sorted({r[0] for r in rows}):
    rr = [r for r in rows if r[0] == k]
    print(f"{k}: {len(rr)}  fell {sum(r[1]=='fell' for r in rr)}  out {sum(r[1]=='out' for r in rr)}  "
          f"median drift {np.median([r[3] for r in rr]):.2f} m")
