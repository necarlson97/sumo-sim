"""Does a distilled student keep what its teacher can do? (docs/multi_expert.md phase 4)

Every passed rung's gate (as the ladder judges it: ladder._regress_one, every dial at its top, the same
episodes for every policy) on the teacher and each student, then per rung and student: the gate score,
success, and the paired success difference against the teacher (same seeds; ladder.paired) with its
standard error. A student is accepted on a rung when it passes the gate, or hasn't lost more than
--margin of success against the teacher by PAIRED_Z standard errors (the bar written before the
numbers: docs/multi_expert.md "Acceptance").

    .venv\\Scripts\\python.exe scripts\\distil_accept.py --models teacher=runs\\pre_multi_expert\\latest.zip,
        xP=runs\\distil_v1\\latest.zip,m=runs\\distil_v1\\students\\m\\latest.zip [--stages a,b] [--episodes N]
        [--out runs\\distil_v1\\accept.json]

Run with the ladder's $SUMO_* switches set (runs/ab_queue/switches.json), as the policies trained with them.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import sumo  # noqa: E402,F401  (full speed: docs/cpu_cores.md)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", required=True, help="NAME=ZIP,... the first is the teacher")
    ap.add_argument("--stages", default="", help="default: every passed, unretired rung, plus drills_advanced")
    ap.add_argument("--episodes", type=int, default=0, help="per eval body (0: the ladder's)")
    ap.add_argument("--margin", type=float, default=0.05, help="success a student may lose against the teacher")
    ap.add_argument("--wrestler", default="median")
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    import ladder as L
    L.WRESTLER = a.wrestler
    L.N_WORKERS = a.workers
    if a.episodes:
        L.EVAL_EPISODES = a.episodes
    models = dict(p.split("=", 1) for p in a.models.split(","))
    names = list(models)
    teacher = names[0]
    if a.stages:
        stages = a.stages.split(",")
    else:
        stages = [r["stage"] for r in L.LADDER if not L.retired(r["stage"])
                  and os.path.exists(os.path.join(L.run_dir(r["stage"]), "PASSED"))]
        if "drills_advanced" not in stages:
            stages.append("drills_advanced")
    jobs = [(st, models[n]) for st in stages for n in names]
    print(f"{len(jobs)} gate evals: {len(stages)} rungs x {len(names)} policies", flush=True)
    res = L._eval_many(jobs)
    out = {"models": models, "margin": a.margin, "rungs": {}}
    k = 0
    for st in stages:
        rung = L.BY_STAGE[st]
        row = {}
        for n in names:
            r = res[k]
            k += 1
            row[n] = {"success": round(float(r["success"]), 3), "gate_score": round(float(L.gate_score(rung, r)), 3),
                      "passes": bool(L.gate_score(rung, r) >= 1.0), "res": L.shown(r), "per_ep": r.get("per_ep")}
        t = res[k - len(names)]
        for i, n in enumerate(names[1:], start=1):
            r = res[k - len(names) + i]
            p = L.paired(r, t)
            if p is None:
                diff, se = row[n]["success"] - row[teacher]["success"], None
            else:
                diff, se = p
            lost = diff < -a.margin and (se is None or diff + a.margin < -L.PAIRED_Z * se)
            row[n]["vs_teacher"] = {"diff": round(float(diff), 3), "se": None if se is None else round(float(se), 3)}
            row[n]["accepted"] = bool(row[n]["passes"] or not lost)
        out["rungs"][st] = row
    w = max(len(s) for s in stages) + 2
    print("\n" + "rung".ljust(w) + "".join(n.rjust(22) for n in names))
    for st, row in out["rungs"].items():
        cells = []
        for n in names:
            c = row[n]
            s = f"{c['success']:.2f} ({c['gate_score']:.2f})"
            if n != teacher:
                v = c["vs_teacher"]
                s += f" {v['diff']:+.2f}{'' if c['accepted'] else '!'}"
            cells.append(s.rjust(22))
        print(st.ljust(w) + "".join(cells))
    for n in names[1:]:
        bad = [st for st, row in out["rungs"].items() if not row[n]["accepted"]]
        out.setdefault("verdict", {})[n] = {"accepted": not bad, "lost": bad}
        print(f"{n}: {'ACCEPTED on every rung' if not bad else 'lost ' + ', '.join(bad)}")
    print("(success (gate score) paired diff vs the teacher; ! = lost by the bar)")
    if a.out:
        with open(a.out, "w") as f:
            json.dump(out, f, indent=1)


if __name__ == "__main__":
    main()
