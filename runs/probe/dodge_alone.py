"""The dodge charger alone: drills_advanced dodge episodes as training runs them, but A moved off B's
line (1.6 m to the side of the ring centre, standing on stand_perturbed's policy). Does B's runner reach
the bales and step out, or fall on its own? Usage: dodge_alone.py N SEED [stage_set k=v,...]"""
import os, sys, collections
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")); sys.path[:0] = [ROOT, os.path.join(ROOT, "scripts")]
import numpy as np, mujoco
import sumo
from sumo import run_dirs, roster, difficulty as difficulty_mod
from sumo.env import SumoEnv
from sumo.opponent import FrozenPolicy
from sumo.stages import find_policy
import ladder
os.environ["SUMO_WRESTLER"] = "median"; ladder.WRESTLER = "median"
stage = "drills_advanced"; rung = ladder.BY_STAGE[stage]
env = SumoEnv(stage, record=False, athletes=[roster.resolve_athlete("median")])
env.set_body_difficulty(ladder.body_difficulty(rung))
d = {k: v for k, v in ladder.dials(rung).items() if k != "body"}
env.set_dials(difficulty_mod.dial_values(d, ladder.rung_difficulty(rung)))
per = (difficulty_mod.load(ladder.run_dir(stage)) or {}).get("types")
env.set_type_dials({t: {k: v for k, v in e.get("values", {}).items()} for t, e in per.items()} if per else None)
env.set_progress(10**10)
env.stage.set_goal("dodge")
for kv in filter(None, (sys.argv[3] if len(sys.argv) > 3 else "").split(",")):
    k, v = kv.split("="); old = getattr(env.stage, k); setattr(env.stage, k, type(old)(v))
stand = FrozenPolicy(find_policy("stand_perturbed"))
N, S = int(sys.argv[1]), int(sys.argv[2])
if os.environ.get("BLIND") == "1":
    env.stage._runner_policy = FrozenPolicy(find_policy("run")); env.stage._runner_policy.blind = True
    print("runner blind to the opponent")
rows = []
for i in range(N):
    obs, _ = env.reset(seed=S + i); env.play_on = True
    st = env.stage
    b_from, line, a_start, aim = st._charge_rec
    side = np.array([-line[1], line[0]])
    a_xy = 1.6 * side if np.dot(a_start, side) >= 0 else -1.6 * side
    q = env.me.root_q
    env.data.qpos[q:q + 2] = a_xy
    env.data.qvel[env.me.root_d:env.me.root_d + 6] = 0
    mujoco.mj_forward(env.model, env.data)
    obs = env.observe(0)
    pz0 = float(env.data.xpos[env.opp.b["pelvis"]][2])
    rmax, how, t_end = 0.0, "time", None
    while True:
        obs, r, term, trunc, info = env.step(env.drive(0, stand, obs))
        bp = env.data.xpos[env.opp.b["pelvis"]]
        rmax = max(rmax, float(np.linalg.norm(bp[:2])))
        if env.events["out_of_ring"][1]: how = "B out"; break
        if env.fell(1): how = "B fell"; break
        if env.t > 8.0: how = "time"; break
    # B's progress along its line from its start
    prog = float(np.dot(env.data.xpos[env.opp.b["pelvis"]][:2] - b_from, line))
    rows.append((st._runner or "walker", info.get("body_region", env.stage.__dict__.get("_region", "?")), how, env.t, rmax, prog))
    print(f"seed {S+i}  {st._runner or 'walker':6s} v {st._charge_top:.2f}  {how:10s} t {env.t:5.2f}  B r max {rmax:.2f}/{env.cfg.ring_radius:.2f}  along {prog:.2f}", flush=True)
c = collections.Counter((k, h) for k, _, h, *_ in rows)
for k in sorted({r[0] for r in rows}):
    n = sum(1 for r in rows if r[0] == k)
    print(k, n, {h: c[(k, h)] for h in ("B out", "B fell", "time") if c[(k, h)]})
