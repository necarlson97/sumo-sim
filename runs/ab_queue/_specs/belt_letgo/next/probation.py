"""belt_letgo_cost probation (rule fixed 2026-12-27, before any results): after 4 ladder chunks with phase 1's winner,
keep it unless
  - every eval pooled is worse than the rollback point at McNemar p < 0.01, or
  - drills_advanced alone is worse than the rollback point at McNemar p < 0.05, or
  - the belt probe's `released` (belt episodes, paired by body / seed) is below the rollback point's by more than 2 se.
(No control trains alongside, so the ladder's own drift counts for the change; docs/ab_testing.md.)"""
import json, sys
sys.path.insert(0, r"F:\godot\sumo-sim")
from sumo import ab
r = ab.load(sys.argv[1])
p = ab.pooled(r, "now", "rollback")
d = ab.flips(r, "drills_advanced", "now", "rollback")


def eps(row):
    return {(e["body"], e["seed"]): e for e in r["probes"]["belt"][row]["episodes"] if e["type"] == "belt"}


a, b = eps("now"), eps("rollback")
keys = sorted(set(a) & set(b))
rel = ab.paired([a[k]["released"] for k in keys], [b[k]["released"] for k in keys])
ok = ab.paired([a[k]["ok"] for k in keys], [b[k]["ok"] for k in keys])
harm = ab.worse(p, 0.01) or ab.worse(d, 0.05) or rel["mean"] + 2 * rel["se"] < 0
print(json.dumps({"keep": not harm,
                  "why": (f"pooled {p['gained']} vs {p['lost']} (p {p['p']:.4f}); drills_advanced {d['gained']} vs "
                          f"{d['lost']} (p {d['p']:.4f}); released {rel['mean']:+.2f} +- {rel['se']:.2f}; belt ok {ok['mean']:+.3f}"),
                  "pooled": p, "drills_advanced": d, "released": rel}))
