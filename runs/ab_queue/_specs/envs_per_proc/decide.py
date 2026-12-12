"""envs_per_proc, phase 2 (rule fixed 2026-12-11 ~23:40, before any results). p (4 envs per worker process) is
promoted unless it does harm at equal steps:
  - every eval pooled: p worse than c at McNemar p < 0.01, or
  - drills_advanced alone: p worse than c at McNemar p < 0.05.
Its speed (+23% env-steps/s, docs/perf_plan.md) was measured beforehand, so no harm is the whole bar."""
import json, sys
sys.path.insert(0, r"F:\godot\sumo-sim")
from sumo import ab
r = ab.load(sys.argv[1])
p = ab.pooled(r, "p", "c")
d = ab.flips(r, "drills_advanced", "p", "c")
harm_all, harm_d = ab.worse(p, 0.01), ab.worse(d, 0.05)
win = not (harm_all or harm_d)
why = (f"pooled {p['gained']} gained vs {p['lost']} lost, p {p['p']:.4f} (harm at p<0.01); drills_advanced "
       f"{d['gained']} vs {d['lost']}, p {d['p']:.4f} (harm at p<0.05)")
rows = ("start", "c", "p")
per = {ev: ab.flips(r, ev, "p", "c") for ev in r["evals"]}
print(json.dumps({"winner": "p" if win else "c", "why": why, "pooled": p, "drills_advanced": d,
                  "success": {ev: {a: r["evals"][ev][a]["success"] for a in rows} for ev in r["evals"]},
                  "per_stage": {ev: (f["gained"], f["lost"]) for ev, f in per.items()}}))
