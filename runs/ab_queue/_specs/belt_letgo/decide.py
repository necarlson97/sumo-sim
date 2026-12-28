"""belt_letgo, phase 1 (rule fixed 2026-12-27, before any results). Three arms train 5M on drills_advanced alone (no
rehearsal) from the live run: c (control), w (belt's label weight 4, SUMO_BELT_LABEL_W=4), f (the let-go carried out in
half of unhelped belt episodes, SUMO_BELT_LETGO_FLOOR=0.5). The behaviour: A letting go of a hold on B's flesh by
itself, unhelped, in drills_advanced's belt episodes as the gate draws them (scripts/belt_probe.py --types belt, 40 per
eval body, 200 paired by body / seed; `released`: holds off the belt the hand opened, not slipped or torn).
An arm X passes when, against c,
  - `released` per episode is up by more than 2 standard errors of the paired difference, and
  - belt `ok` (the drill's success) is not below c's by more than 2 se, and
  - drills_advanced's success is not worse than c's at McNemar p < 0.01.
Of the arms that pass, the winner is the one with the larger belt `ok` gain over c (a tie: w, the smaller change); none
passing, c. The winner's switches are written into phase 2's arm x (next/spec.json) before the queue reads it.
Reported, not judged: share, flesh, regrip, ever, t_belt, per body."""
import json, os, sys
sys.path.insert(0, r"F:\godot\sumo-sim")
from sumo import ab
r = ab.load(sys.argv[1])
SW = {"w": {"SUMO_BELT_LABEL_W": "4"}, "f": {"SUMO_BELT_LETGO_FLOOR": "0.5"}}


def eps(row):
    return {(e["body"], e["seed"]): e for e in r["probes"]["belt"][row]["episodes"] if e["type"] == "belt"}


rows = [x for x in ("start", "c", "w", "f") if x in r["probes"]["belt"]]
E = {row: eps(row) for row in rows}
res, passed, whys = {}, [], []
for x in ("w", "f"):
    keys = sorted(set(E[x]) & set(E["c"]))
    pair = lambda m, kk: ab.paired([E[x][k][m] for k in kk], [E["c"][k][m] for k in kk])
    rel, ok, share, flesh = (pair(m, keys) for m in ("released", "ok", "share", "flesh"))
    d = ab.flips(r, "drills_advanced", x, "c")
    good = rel["mean"] > 2 * rel["se"] and not ok["mean"] + 2 * ok["se"] < 0 and not ab.worse(d, 0.01)
    by_body = {b: {m: round(pair(m, [k for k in keys if k[0] == b])["mean"], 3) for m in ("released", "ok", "share")}
               for b in sorted({k[0] for k in keys})}
    res[x] = {"pass": good, "released": rel, "ok": ok, "share": share, "flesh": flesh, "drills_advanced": d, "by_body": by_body}
    if good:
        passed.append(x)
    whys.append(f"{x}: released {rel['mean']:+.2f} +- {rel['se']:.2f} (needs > 2 se), belt ok {ok['mean']:+.3f} +- "
                f"{ok['se']:.3f} ({ok['gained']} gained, {ok['lost']} lost; fails if down > 2 se), share {share['mean']:+.3f}, "
                f"drills_advanced {d['gained']} vs {d['lost']} p {d['p']:.4f} (fails if worse at p<0.01) -> "
                f"{'pass' if good else 'no'}")
win = max(passed, key=lambda x: (res[x]["ok"]["mean"], x == "w")) if passed else "c"
if win != "c":
    p = os.path.join(os.path.dirname(os.path.abspath(sys.argv[1])), "next", "spec.json")
    if os.path.exists(p):
        nxt = json.load(open(p, encoding="utf-8"))
        nxt["arms"]["x"]["switches"] = SW[win]
        nxt["question"] = nxt["question"].replace("arm x,", f"arm x = phase 1's {win} {SW[win]},", 1)
        json.dump(nxt, open(p, "w", encoding="utf-8"), indent=1)
means = {row: {m: round(sum(e[m] for e in E[row].values()) / len(E[row]), 3)
               for m in ("ok", "released", "regrip", "share", "flesh", "ever", "t_belt")
               if all(m in e for e in E[row].values())} for row in rows}
print(json.dumps({"winner": win, "why": "; ".join(whys), "arms": res, "means": means}))
