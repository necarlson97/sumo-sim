"""A frozen dummy in its own rung today, on the body it trained on (body_tune.PAST for the November ones):
does it still pass? Usage: dummy_own_rung.py STAGE N SEED [past|human]"""
import os, sys
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")); sys.path[:0] = [ROOT, os.path.join(ROOT, "scripts")]
import sumo
from sumo import opponent as O, difficulty as D
from sumo.body_tune import PAST, HUMAN
from rung_env import worker_env
stage, N, S = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]); tune = PAST if (sys.argv[4:] or ["past"])[0] == "past" else HUMAN
model = os.path.join(ROOT, "runs", f"median_{stage}", "best.zip")
env = worker_env(stage, "median", model, assisted=False)
pol = O.FrozenPolicy(model); ok = fell = 0
for i in range(N):
    obs, _ = env.reset(seed=S + i); env.set_tune(0, tune); obs = env.observe(0)
    while True:
        obs, r, term, trunc, info = env.step(env.drive(0, pol, obs))
        if term or trunc: break
    s = D.episode_success(stage, term, trunc, info); ok += bool(s); fell += bool(env.fell(0))
    print(f"seed {S+i} t {env.t:5.2f} success {bool(s)} fell {env.fell(0)}", flush=True)
print(f"{stage} on {tune.name}: success {ok}/{N}, fell {fell}/{N}")
