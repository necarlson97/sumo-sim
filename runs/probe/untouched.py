"""Real episodes of a drill rung (training's view): how often B goes down before A ever touched it,
and how those episodes were scored. Usage: untouched.py STAGE N SEED"""
import os, sys, collections
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")); sys.path[:0] = [ROOT, os.path.join(ROOT, "scripts")]
import sumo
from sumo import opponent as O, difficulty as D
from rung_env import worker_env
stage, N, S = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
model = os.path.join(ROOT, "runs", "probe", "snap_dodge", "latest.zip")
env = worker_env(stage, "median", model); A = O.FrozenPolicy(model)
c = collections.Counter()
for i in range(N):
    obs, _ = env.reset(seed=S + i); st = env.stage
    kind = st.ep_type if hasattr(st, "ep_type") else "?"
    who = "advancing" if getattr(st, "_advancing", False) else ("runner" if getattr(st, "_charging", False) or getattr(st, "_pull_run", False) else "standing")
    touched_before = None
    while True:
        obs, r, term, trunc, info = env.step(env.drive(0, A, obs))
        if env.fell(1) and touched_before is None:
            touched_before = st.tracker.t_contact > 0.0
        if term or trunc: break
    s = bool(D.episode_success(stage, term, trunc, info))
    tag = "B down untouched" if touched_before is False else ("B down touched" if touched_before else "B stayed up")
    c[(who, tag, s)] += 1
    print(f"seed {S+i} {kind:10s} {who:9s} {tag:17s} success {s}", flush=True)
for (who, tag, s), n in sorted(c.items()):
    print(f"{who:9s} {tag:17s} success {s!s:5s} {n}")
