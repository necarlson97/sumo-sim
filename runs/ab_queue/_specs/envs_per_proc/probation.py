"""envs_per_proc probation (rule fixed 2026-12-11 ~23:40): after 4 ladder chunks with SUMO_ENVS_PER_PROC=4, keep it unless
  - every eval pooled is worse than the rollback point at McNemar p < 0.01, or
  - drills_advanced alone is worse than the rollback point at McNemar p < 0.05.
(No control trains alongside, so the ladder's own drift counts for the change; docs/ab_testing.md.)"""
import json, sys
sys.path.insert(0, r"F:\godot\sumo-sim")
from sumo import ab
r = ab.load(sys.argv[1])
p = ab.pooled(r, "now", "rollback")
d = ab.flips(r, "drills_advanced", "now", "rollback")
harm = ab.worse(p, 0.01) or ab.worse(d, 0.05)
print(json.dumps({"keep": not harm,
                  "why": (f"pooled {p['gained']} vs {p['lost']} (p {p['p']:.4f}); drills_advanced {d['gained']} vs "
                          f"{d['lost']} (p {d['p']:.4f})"),
                  "pooled": p, "drills_advanced": d}))
