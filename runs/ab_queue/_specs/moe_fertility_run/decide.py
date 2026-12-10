"""moe_fertility_run, phase 1 (rule fixed 2026-12-10 02:45, before any results; docs/multi_expert.md phase 5).
An arm "learns faster" than another if ramp_hard's hold is up >= 0.03 x the top on at least 4 of 5 bodies, or
lunge_hard's d05 is up >= 0.02 m on at least 4 of 5 bodies (self_segs_run2's bars). Retention guard: an arm whose
run gate success or recover success is down more than 0.15 from the start row is not picked.
x wins if it learns faster than c (and the verdict says whether it also beats m: structure, not freshness); else m
wins if it learns faster than c (freshness was what mattered); else c."""
import json, sys
sys.path.insert(0, r"F:\godot\sumo-sim")
from sumo import ab

r = ab.load(sys.argv[1])
rows = ("start", "c", "m", "x")


def faster(a, b):
    h = ab.by_body(r, "ramp_hard", a, b, "ramp_hold_fr")
    l = ab.by_body(r, "lunge_hard", a, b, "lunge_d05")
    ok = (h["mean"] >= 0.03 and h["up"] >= 4) or (l["mean"] >= 0.02 and l["up"] >= 4)
    return ok, f"hold {h['mean']:+.3f} ({h['up']}/{h['n']} up), d05 {l['mean']:+.3f} m ({l['up']}/{l['n']} up)"


def kept(a):
    ok = all(r["evals"][e][a]["success"] >= r["evals"][e]["start"]["success"] - 0.15 for e in ("run", "recover"))
    return ok


xc, xc_why = faster("x", "c")
mc, mc_why = faster("m", "c")
xm, xm_why = faster("x", "m")
if xc and kept("x"):
    win = "x"
elif mc and kept("m"):
    win = "m"
else:
    win = "c"
why = (f"x vs c: {xc_why} -> {'faster' if xc else 'no'}; m vs c: {mc_why} -> {'faster' if mc else 'no'}; "
       f"x vs m: {xm_why} -> {'faster' if xm else 'no'}; kept skills x {kept('x')}, m {kept('m')}")
print(json.dumps({"winner": win, "why": why,
                  "ramp_hard_hold": {a: r["evals"]["ramp_hard"][a].get("ramp_hold_fr") for a in rows},
                  "lunge_hard_d05": {a: r["evals"]["lunge_hard"][a].get("lunge_d05") for a in rows},
                  "run_gate_success": {a: r["evals"]["run"][a]["success"] for a in rows},
                  "recover_success": {a: r["evals"]["recover"][a]["success"] for a in rows}}))
