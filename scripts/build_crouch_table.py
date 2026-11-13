r"""Build data/crouch_postures.json: sumo/posture.py's static postures at hip heights
0.60 .. 1.05 x standing, solved on three bodies of the walk lab's grid (light-short,
median, heavy-tall), lengths divided by each body's scale k and averaged. The solve is a
coarse grid search, so neighbouring heights can jump (one body leans its trunk at 0.8,
another not until 0.7); averaging over bodies smooths that, and the trunk lean is then
made to only grow as the hips drop.

  .venv\Scripts\python.exe scripts\build_crouch_table.py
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


def main():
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
    with open(TABLE_PATH, "w") as fh:
        json.dump(out, fh, indent=1)
    for r in rows:
        print(f"{r['frac']:.2f}: chest {r['chest']:+.3f} pitch {r['pitch']:+.3f} feet {np.round(r['offset'][2], 3)}")


if __name__ == "__main__":
    main()
