"""Every frozen dummy's inputs as a rung feeds them: per dummy, the normalized inputs (before the clip)
that sit far outside what it trained on (|z| > 4, and at the clip, 10), by observation block. A dummy
fed inputs it never trained on (the runner seeing A, 2026-12-11) shows up here.
Usage: dummy_inputs.py MODEL STAGE[:goal] ... [--n N] [--set k=v,...]"""
import os, sys, argparse, collections
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path[:0] = [ROOT, os.path.join(ROOT, "scripts")]
import numpy as np
import sumo
from sumo import env as E
from sumo import opponent as O

ap = argparse.ArgumentParser()
ap.add_argument("model"); ap.add_argument("stages", nargs="+")
ap.add_argument("--n", type=int, default=24); ap.add_argument("--seed", type=int, default=9500)
ap.add_argument("--set", default="")
ap.add_argument("--all", action="store_true", help="log the driver (A) too: a dummy in its own rung, the baseline")
a = ap.parse_args()
model = os.path.abspath(a.model)

stats = collections.defaultdict(lambda: {"steps": 0, "z4": None, "z10": None})
P = {}
orig = O.FrozenPolicy._norm
def logged(self, obs):
    if (a.all or os.path.abspath(self.path) != model) and self.obs_rms is not None and obs.ndim == 1:
        x = obs
        if self.blind:
            x = x.copy(); x[..., E.OPPONENT_COLUMNS] = 0.0
        cols = self.columns
        if cols is not None:
            have = cols >= 0; old = np.zeros(len(cols)); old[have] = x[cols[have]]; x = old
        z = np.abs((x - self.obs_rms.mean) / np.sqrt(self.obs_rms.var + self.eps))
        P[os.path.relpath(self.path, ROOT)] = self
        s = stats[(CUR, os.path.relpath(self.path, ROOT), self.layout, self.blind)]
        if s["z4"] is None: s["z4"], s["z10"] = np.zeros(len(z)), np.zeros(len(z))
        s["steps"] += 1; s["z4"] += z > 4; s["z10"] += z >= 10
    return orig(self, obs)
O.FrozenPolicy._norm = logged

from rung_env import worker_env
A = O.FrozenPolicy(model)
for spec in a.stages:
    stage, _, goal = spec.partition(":")
    CUR = spec
    env = worker_env(stage, "median", model)
    if goal: env.stage.set_goal(goal)
    for kv in filter(None, a.set.split(",")):
        k, v = kv.split("="); old = getattr(env.stage, k)
        setattr(env.stage, k, v.lower() in ("1", "true", "on") if isinstance(old, bool) else type(old)(v))
    for i in range(a.n):
        obs, _ = env.reset(seed=a.seed + i)
        while True:
            obs, r, term, trunc, info = env.step(env.drive(0, A, obs))
            if term or trunc: break
    print(f"{spec}: {a.n} episodes", flush=True)

for (spec, path, layout, blind), s in sorted(stats.items()):
    names = []
    for b, sl in E.block_slices(layout).items():
        names += [b] * (sl.stop - sl.start)
    n = s["steps"]
    by4, by10 = collections.Counter(), collections.Counter()
    for j in range(len(s["z4"])):
        by4[names[j]] += s["z4"][j]; by10[names[j]] += s["z10"][j]
    worst = sorted(((v / n, b) for b, v in by4.items() if v), reverse=True)[:6]
    print(f"\n{spec}  dummy {path} ({layout}, blind {blind}), {n} steps")
    print("  inputs past 4 sd per step, by block: " + (", ".join(f"{b} {v:.2f}" for v, b in worst) or "none"))
    cols = sorted(range(len(s["z4"])), key=lambda j: -s["z4"][j])[:8]
    print("  worst columns (block[i]: share past 4 sd, at clip, mean, sd): " + "; ".join(
        f"{names[j]}[{j - E.block_slices(layout)[names[j]].start}] {s['z4'][j]/n:.2f} {s['z10'][j]/n:.2f} "
        f"{P[path].obs_rms.mean[j]:.3g} {np.sqrt(P[path].obs_rms.var[j]):.2g}" for j in cols if s["z4"][j]))
    w10 = sorted(((v / n, b) for b, v in by10.items() if v), reverse=True)[:6]
    print("  at the clip (10 sd):                  " + (", ".join(f"{b} {v:.2f}" for v, b in w10) or "none"))
