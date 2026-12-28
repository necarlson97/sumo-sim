"""belt_letgo_cost, phase 2 (rule fixed 2026-12-27, before any results). x (phase 1's winner, its switches written in by
phase 1's decide.py) is promoted unless it does harm at equal steps on the full recipe:
  - every eval pooled: x worse than c at McNemar p < 0.01, or
  - drills_advanced alone: x worse than c at McNemar p < 0.05, or
  - the belt probe's `released` (paired by body / seed) below c's by more than 2 se (phase 1's gain lost under the
    full recipe).
Phase 1 showed the behaviour; no harm is the bar here."""
import json, sys
sys.path.insert(0, r"F:\godot\sumo-sim")
from sumo import ab
r = ab.load(sys.argv[1])
p = ab.pooled(r, "x", "c")
d = ab.flips(r, "drills_advanced", "x", "c")


def eps(row):
    return {(e["body"], e["seed"]): e for e in r["probes"]["belt"][row]["episodes"] if e["type"] == "belt"}


a, b = eps("x"), eps("c")
keys = sorted(set(a) & set(b))
pair = lambda m: ab.paired([a[k][m] for k in keys], [b[k][m] for k in keys])
rel, ok, share = pair("released"), pair("ok"), pair("share")
lost = rel["mean"] + 2 * rel["se"] < 0
win = not (ab.worse(p, 0.01) or ab.worse(d, 0.05) or lost)
why = (f"pooled {p['gained']} gained vs {p['lost']} lost, p {p['p']:.4f} (harm at p<0.01); drills_advanced "
       f"{d['gained']} vs {d['lost']}, p {d['p']:.4f} (harm at p<0.05); released {rel['mean']:+.2f} +- {rel['se']:.2f} "
       f"(harm if down > 2 se); belt ok {ok['mean']:+.3f}, share {share['mean']:+.3f}")
rows = [x for x in ("start", "c", "x") if x in r["evals"]["drills_advanced"]]
print(json.dumps({"winner": "x" if win else "c", "why": why, "pooled": p, "drills_advanced": d, "released": rel, "ok": ok,
                  "success": {ev: {x: r["evals"][ev][x]["success"] for x in rows} for ev in r["evals"]},
                  "per_stage": {ev: (f["gained"], f["lost"]) for ev, f in ((ev, ab.flips(r, ev, "x", "c")) for ev in r["evals"])}}))
