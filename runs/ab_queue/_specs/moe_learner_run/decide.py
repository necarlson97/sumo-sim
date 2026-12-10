"""moe_learner_run, phase 1 (rule fixed 2026-12-10 02:55, before any results). Bars as moe_fertility_run: an arm
"learns faster" than another if ramp_hard's hold is up >= 0.03 x the top on 4 of 5 bodies, or lunge_hard's d05 up
>= 0.02 m on 4 of 5; retention guard: run gate and recover success not down more than 0.15 from the start row.
nb wins if it learns faster than n (batch and step add to the noise) and than x; else n wins if it learns faster
than x; else x. Evaluations are deterministic (the mean action), so wider training noise is judged on what it
taught, not on noisier play."""
import json, sys
sys.path.insert(0, r"F:\godot\sumo-sim")
from sumo import ab

r = ab.load(sys.argv[1])
rows = ("start", "x", "n", "nb")


def faster(a, b):
    h = ab.by_body(r, "ramp_hard", a, b, "ramp_hold_fr")
    l = ab.by_body(r, "lunge_hard", a, b, "lunge_d05")
    ok = (h["mean"] >= 0.03 and h["up"] >= 4) or (l["mean"] >= 0.02 and l["up"] >= 4)
    return ok, f"hold {h['mean']:+.3f} ({h['up']}/{h['n']} up), d05 {l['mean']:+.3f} m ({l['up']}/{l['n']} up)"


def kept(a):
    return all(r["evals"][e][a]["success"] >= r["evals"][e]["start"]["success"] - 0.15 for e in ("run", "recover"))


nx, nx_why = faster("n", "x")
bn, bn_why = faster("nb", "n")
bx, bx_why = faster("nb", "x")
if bn and bx and kept("nb"):
    win = "nb"
elif nx and kept("n"):
    win = "n"
else:
    win = "x"
why = (f"n vs x: {nx_why} -> {'faster' if nx else 'no'}; nb vs n: {bn_why} -> {'faster' if bn else 'no'}; "
       f"nb vs x: {bx_why} -> {'faster' if bx else 'no'}; kept n {kept('n')}, nb {kept('nb')}")
print(json.dumps({"winner": win, "why": why,
                  "ramp_hard_hold": {a: r["evals"]["ramp_hard"][a].get("ramp_hold_fr") for a in rows},
                  "lunge_hard_d05": {a: r["evals"]["lunge_hard"][a].get("lunge_d05") for a in rows},
                  "run_gate_success": {a: r["evals"]["run"][a]["success"] for a in rows},
                  "recover_success": {a: r["evals"]["recover"][a]["success"] for a in rows}}))
