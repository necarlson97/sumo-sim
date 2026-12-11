"""moe_fertility_drills (and its rerun moe_fertility_drills2, same rule), phase 1 (rule fixed 2026-12-10 ~19:40, before any results; docs/multi_expert.md phase 5b).
x (the xF student) learns faster than c (its teacher) if, on drills_advanced at the gate's dials (60 episodes per
eval body, 300 paired by seed), its success is up >= 0.05 against c's with the paired difference over 2 standard
errors. Retention guard: x is not picked if its success on any of drills_simple, goto_opponent, recover,
harder_perturbed or run is down more than 0.15 from the start row, or if its success flips against c, pooled over
those five, are significantly worse (McNemar p < 0.01). Else c. The verdict also reports per drill type."""
import json, sys
sys.path.insert(0, r"F:\godot\sumo-sim")
from sumo import ab

r = ab.load(sys.argv[1])
rows = ("start", "c", "x")
KEEP = ("drills_simple", "goto_opponent", "recover", "harder_perturbed", "run")
f = ab.flips(r, "drills_advanced", "x", "c")
faster = f["mean"] >= 0.05 and f["mean"] > 2 * f["se"]
drops = {e: round(r["evals"][e]["x"]["success"] - r["evals"][e]["start"]["success"], 3) for e in KEEP}
pool = ab.pooled(r, "x", "c", evals=KEEP)
kept = all(v >= -0.15 for v in drops.values()) and not ab.worse(pool, 0.01)
win = "x" if faster and kept else "c"
why = (f"drills_advanced x vs c {f['mean']:+.3f} +- {f['se']:.3f} ({f['gained']} gained, {f['lost']} lost of {f['n']}; "
       f"needs +0.05 and 2 se) -> {'faster' if faster else 'no'}; retention x vs start {drops}, pooled vs c "
       f"{pool['gained']} gained / {pool['lost']} lost p {pool['p']:.3g} -> {'kept' if kept else 'lost'}")
print(json.dumps({"winner": win, "why": why,
                  "drills_advanced_success": {a: r["evals"]["drills_advanced"][a]["success"] for a in rows},
                  "drills_advanced_types": {a: r["evals"]["drills_advanced"][a].get("types") for a in rows},
                  "retention": {e: {a: r["evals"][e][a]["success"] for a in rows} for e in KEEP}}))
