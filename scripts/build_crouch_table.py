r"""Build data/crouch_postures.json: sumo/posture.py's static postures at hip heights
0.60 .. 1.05 x standing, solved on three bodies of the walk lab's grid (light-short,
median, heavy-tall), lengths divided by each body's scale k and averaged. The solve is a
coarse grid search, so neighbouring heights can jump (one body leans its trunk at 0.8,
another not until 0.7); averaging over bodies smooths that, and the trunk lean is then
made to only grow as the hips drop.

  .venv\Scripts\python.exe scripts\build_crouch_table.py

With --grid N (3 or 5: the walk lab's body grid) it instead adds "per_body": every
grid body's own solves, lengths / k, not averaged (the file's averaged "rows" are
kept, for table_chest). table_posture gives each wrestler the nearest grid body's
postures: averaged, the bodies' different solves made a posture that was nobody's
(median body at 0.8: feet 3.4 cm, pelvis 0.12 rad, trunk lean 0.28 rad off its own),
and the lab's crouched walk fell far more on it (0.85: 1 of 126 runs up against 39
on each body's own solve).

  .venv\Scripts\python.exe scripts\build_crouch_table.py --grid 5

With --extend it solves only the heights below the table's lowest (FRACS_LOW: 0.42 .. 0.55,
added 2026-12-12 when HEIGHT_MIN went from 0.6 to 0.42 for the high shiko) for the averaged
rows and every per_body body, and puts them in front, every existing row left as it was (so
policies at 0.6 and up see the same postures to the bit).

  .venv\Scripts\python.exe scripts\build_crouch_table.py --extend --grid 5
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import walk_lab as L  # noqa: E402
from sumo.posture import TABLE_PATH, PostureSolver  # noqa: E402

FRACS = [round(x, 3) for x in np.arange(0.60, 1.0501, 0.05)]
FRACS_LOW = [0.42, 0.45, 0.50, 0.55]


def _row(p, k, f):
    return {"frac": f, "got": round(float(p.got), 4), "offset": (p.offset / k).round(4).tolist(),
            "pitch": round(float(p.pitch), 4), "chest": round(float(p.chest), 4),
            "gaze": round(float(p.gaze), 4), "foot_pitch": round(float(p.foot_pitch), 4)}


def _solve_body(cell, fracs=None):
    lbl, h, m, _, _ = cell
    wk = L.Walker(lbl, h, m)
    s, k = PostureSolver(wk.w), wk.w.k
    rows = [_row(s.solve(f), k, f) for f in (FRACS if fracs is None else fracs)]
    print("solved", lbl, flush=True)
    return {"label": lbl, "height": h, "mass": m, "rows": rows}


def _solve_low(cell):
    return _solve_body(cell, FRACS_LOW)


def _lean_grows(new_rows, old_rows):
    """The trunk lean only grows as the hips drop: each new row's at least the one above it."""
    lean = min(old_rows, key=lambda r: r["frac"])["chest"]
    for r in sorted(new_rows, key=lambda r: -r["frac"]):
        lean = r["chest"] = max(lean, r["chest"])


def extend(n: int, procs: int, path: str):
    from multiprocessing import Pool
    with open(path if os.path.exists(path) else TABLE_PATH) as fh:     # (--out: built beside, step by step)
        out = json.load(fh)
    low = min(r["frac"] for r in out["rows"])
    fracs = [f for f in FRACS_LOW if f < low - 1e-9]
    if not fracs:
        print(f"the table already starts at {low}")
        return
    cells = L.grid_sizes(3)[::4]       # the averaged rows' bodies, as main()
    grid = L.grid_sizes(n) if n else []
    with Pool(procs) as pool:
        solved = pool.map(_solve_low, cells + grid)
    avg, per = solved[:len(cells)], solved[len(cells):]
    rows = []
    for i, f in enumerate(FRACS_LOW):
        rs = [b["rows"][i] for b in avg]
        rows.append({"frac": f, "got": float(np.mean([r["got"] for r in rs])),
                     "offset": np.mean([r["offset"] for r in rs], axis=0).round(4).tolist(),
                     **{k: float(np.mean([r[k] for r in rs])) for k in ("pitch", "chest", "gaze", "foot_pitch")}})
    rows = [r for r in rows if r["frac"] in fracs]
    _lean_grows(rows, out["rows"])
    out["rows"] = rows + out["rows"]
    if out.get("per_body"):
        if not grid:
            raise SystemExit("the table has per_body solves: pass --grid N to extend them too")
        by = {(b["height"], b["mass"]): b for b in per}
        for b in out["per_body"]:
            add = [r for r in by[(b["height"], b["mass"])]["rows"] if r["frac"] in fracs]
            b["rows"] = add + b["rows"]
    out["extended"] = f"scripts/build_crouch_table.py --extend: rows {fracs} added 2026-12-12, the rest unchanged"
    with open(path, "w") as fh:
        json.dump(out, fh, indent=1)
    for r in rows:
        print(f"{r['frac']:.2f}: chest {r['chest']:+.3f} pitch {r['pitch']:+.3f} feet {np.round(r['offset'][2], 3)}")
    print(f"-> {path}")


def per_body(n: int, procs: int, path: str):
    from multiprocessing import Pool
    cells = L.grid_sizes(n)
    with Pool(procs) as pool:
        bodies = pool.map(_solve_body, cells)
    with open(path if os.path.exists(path) else TABLE_PATH) as fh:     # (--out: built beside, step by step)
        out = json.load(fh)
    out["per_body"] = bodies
    out["per_body_how"] = f"scripts/build_crouch_table.py --grid {n} (each body's own solves, lengths / k)"
    with open(path, "w") as fh:
        json.dump(out, fh, indent=1)
    print(f"{len(bodies)} bodies -> {path}")


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--grid", type=int, choices=(3, 5), help="add per-body solves over this body grid")
    ap.add_argument("--procs", type=int, default=4)
    ap.add_argument("--out", default=TABLE_PATH, help="where to write (default: the table itself)")
    ap.add_argument("--extend", action="store_true", help="add only the heights under the table's lowest")
    args = ap.parse_args()
    if args.extend:
        return extend(args.grid, args.procs, args.out)
    if args.grid:
        return per_body(args.grid, args.procs, args.out)
    cells = L.grid_sizes(3)[::4]       # (168 cm 97 kg, 184 cm 160 kg, 204 cm 285 kg)
    per = []
    for lbl, h, m, _, _ in cells:
        wk = L.Walker(lbl, h, m)
        s, k = PostureSolver(wk.w), wk.w.k
        per.append([(s.solve(f), k) for f in FRACS])
        print("solved", lbl, flush=True)
    rows = []
    for i, f in enumerate(FRACS):
        ps = [p for p, _ in (b[i] for b in per)]
        ks = [k for _, k in (b[i] for b in per)]
        rows.append({"frac": f, "got": float(np.mean([p.got for p in ps])),
                     "offset": np.mean([p.offset / k for p, k in zip(ps, ks)], axis=0).round(4).tolist(),
                     "pitch": float(np.mean([p.pitch for p in ps])), "chest": float(np.mean([p.chest for p in ps])),
                     "gaze": float(np.mean([p.gaze for p in ps])),
                     "foot_pitch": float(np.mean([p.foot_pitch for p in ps]))})
    lean = 0.0                          # trunk lean only grows as the hips drop (below standing)
    for r in sorted((r for r in rows if r["frac"] < 1.0), key=lambda r: -r["frac"]):
        lean = r["chest"] = max(lean, r["chest"])
    out = {"bodies": [c[0] for c in cells], "rows": rows,
           "how": "scripts/build_crouch_table.py (sumo/posture.py solves, averaged, lengths / k)"}
    with open(args.out, "w") as fh:
        json.dump(out, fh, indent=1)
    for r in rows:
        print(f"{r['frac']:.2f}: chest {r['chest']:+.3f} pitch {r['pitch']:+.3f} feet {np.round(r['offset'][2], 3)}")


if __name__ == "__main__":
    main()
