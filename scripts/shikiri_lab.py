r"""The shikiri lab: a balanced shikiri crouch per body (sumo/shikiri.py).

Build data/shikiri_postures.json over the walk lab's body grid: per body, a static
CMA-ES solve then a physics-in-the-loop refine at each depth, a hold check on
unseen noisy starts, and the lowest depth that holds (most of the 8 starts) kept.

  .venv\Scripts\python.exe scripts\shikiri_lab.py --build [--grid 5] [--depths 0.55,0.6,0.65] [--procs 4]

Check the table (or the old fixed pose, --old) on the eval bodies, and with
--roster on every roster wrestler, through the same path the stages use
(stages.shikiri_for):

  .venv\Scripts\python.exe scripts\shikiri_lab.py --check [--roster] [--old] [--effort 1.0]

Record every roster wrestler (--eval: the eval bodies instead) holding the table's
pose and the old one, for the viewer (res://shikiri_lab.tscn, which runs this
itself when it has no recording):

  .venv\Scripts\python.exe scripts\shikiri_lab.py --record runs\shikiri_lab.json [--eval] [--seconds 6]

One body, one depth, for probing (height m, mass kg):

  .venv\Scripts\python.exe scripts\shikiri_lab.py --body 1.84,160 --depth 0.6
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np  # noqa: E402

from sumo.athlete import Athlete, body_for  # noqa: E402
from sumo.env import SumoEnv  # noqa: E402
from sumo import shikiri as S  # noqa: E402

VERIFY = (None, 10, 11, 12, 13, 14, 15, 16)    # starts the refine never saw
PASS = 7                                       # of 8


def _env(height: float, mass: float, name: str = "lab"):
    env = SumoEnv("shikiri_rise", athletes=[Athlete(name=name, body=body_for(height, mass))])
    env.reset(seed=0)
    return env


def solve_body(height: float, mass: float, depths: list[float], label: str = "", verbose: bool = True) -> dict:
    env = _env(height, mass, label or "lab")
    w = env.me
    sv = S.ShikiriSolver(w)
    tried = []
    for dp in depths:
        t = time.time()
        st = sv.solve(dp)
        sh = sv.refine(env, st)
        h = S.hold(env, sh, seeds=VERIFY)
        tried.append((sh, h))
        if verbose:
            print(f"  {label} depth {dp}: got {sh.got:.3f} cost {sh.cost:.2f} held {h['held']}/{h['of']} "
                  f"({time.time() - t:.0f} s)", flush=True)
    passing = [x for x in tried if x[1]["held"] >= PASS]
    sh, h = min(passing, key=lambda x: x[0].got) if passing else max(tried, key=lambda x: (x[1]["held"], -x[0].got))
    out = {"label": label, "height": height, "mass": mass, "held": h["held"], "of": h["of"], **sh.as_dict(w.k),
           "tried": [{"depth": s.depth, "got": round(s.got, 3), "held": hh["held"], "cost": round(s.cost, 3)}
                     for s, hh in tried]}
    return out


def _solve_cell(args):
    (lbl, h, m, _, _), depths = args
    b = solve_body(h, m, depths, lbl)
    print(f"solved {lbl}: depth {b['depth']} held {b['held']}/{b['of']}", flush=True)
    return b


def build(grid: int, depths: list[float], procs: int, path: str):
    import walk_lab as L
    from multiprocessing import Pool
    cells = L.grid_sizes(grid)
    with Pool(procs) as pool:
        bodies = pool.map(_solve_cell, [(c, depths) for c in cells], chunksize=1)
    out = {"how": f"scripts/shikiri_lab.py --build --grid {grid} --depths {','.join(map(str, depths))} "
                  f"(hold at effort {S.HOLD_EFFORT}, pass {PASS}/{len(VERIFY)})",
           "bodies": bodies}
    with open(path, "w") as fh:
        json.dump(out, fh, indent=1)
    print("wrote", path)
    for b in bodies:
        print(f"  {b['label']:>16}: depth {b['depth']} (got {b['got']}) held {b['held']}/{b['of']}")


def check(roster: bool, old: bool, effort: float | None):
    from sumo import roster as R
    from sumo.stages import SHIKIRI_PITCH, SHIKIRI_POSE, shikiri_for
    cases = [(n, R.size_athlete(hz, wz, name=n)) for n, hz, wz in R.eval_bodies(1.0)]
    if roster:
        tags = R.load_tags()
        cases += [(wid, R.athlete(wd, tags)) for wid, wd in R.load_wrestlers().items()]
    tot = 0
    for name, ath in cases:
        env = SumoEnv("shikiri_rise", athletes=[ath])
        env.reset(seed=0)
        q, pitch = (SHIKIRI_POSE, SHIKIRI_PITCH) if old else shikiri_for(env.me)
        h = S.hold(env, S.Shikiri(depth=0.0, params={}, q=q, pitch=pitch), seeds=VERIFY, effort=effort)
        tot += h["held"]
        touch = [(r["seed"], r["touched"][:2], r["at"]) for r in h["runs"] if r["touched"]]
        print(f"{name:>22} {ath.body.height * 100:.0f} cm {ath.body.mass:.0f} kg: held {h['held']}/{h['of']}"
              f"  sag {min(r['dz'] for r in h['runs']):+.3f}  tilt {max(abs(r['dpitch']) for r in h['runs']):.2f}",
              touch[:3] if touch else "", flush=True)
    print(f"total held {tot}/{len(cases) * len(VERIFY)}")


def record(path: str, eval_only: bool, seconds: float):
    """Each wrestler's noise-free start under both poses, frames at ~25 /s, and its
    held count over the 8 checked starts, as the viewer reads it."""
    import mujoco
    import walk_lab as L
    from sumo import roster as R
    from sumo.replay import _pos, _quat
    from sumo.stages import SHIKIRI_PITCH, SHIKIRI_POSE, shikiri_for
    if eval_only:
        cases = [(n, n, R.size_athlete(hz, wz, name=n), None, None) for n, hz, wz in R.eval_bodies(1.0)]
    else:
        tags, stables = R.load_tags(), R.load_stables()
        cases = [(wd.get("shikona", wid), wid, R.athlete(wd, tags), wd.get("skin_rgb"),
                  stables.get(wd.get("stable"), {}).get("belt_rgb"))
                 for wid, wd in R.load_wrestlers().items()]
    cases.sort(key=lambda c: (c[2].body.mass, c[2].body.height))
    out = []
    for name, wid, ath, skin, belt in cases:
        env = SumoEnv("shikiri_rise", athletes=[ath])
        env.reset(seed=0)
        wk = L.Walker.__new__(L.Walker)          # borrow its geometry export
        wk.env = env
        geo = wk.geometry()
        every = max(1, int(round(0.04 / env.dt)))
        runs = {}
        for kind in ("new", "old"):
            q, pitch = shikiri_for(env.me) if kind == "new" else (SHIKIRI_POSE, SHIKIRI_PITCH)
            frames, down = [], []

            def grab(sd, k, touched, frames=frames, down=down):
                if sd is None and k % every == 0:
                    d = env.data
                    mujoco.mj_kinematics(env.model, d)
                    frames.append({"p": [_pos(x) for x in d.xpos[1:]], "q": [_quat(x) for x in d.xquat[1:]]})
                    down.append(bool(touched))
            h = S.hold(env, S.Shikiri(depth=0.0, params={}, q=q, pitch=pitch), seconds=seconds,
                       seeds=VERIFY, on_step=grab)
            first = h["runs"][0]
            runs[kind] = {"frames": frames, "down": down, "held": h["held"], "of": h["of"],
                          "touched": first["touched"], "at": first["at"]}
        out.append({"name": name, "id": wid, "height": ath.body.height, "mass": ath.body.mass,
                    "skin": skin, "belt": belt, **geo, "runs": runs})
        print(f"{name:>22}: new {runs['new']['held']}/8  old {runs['old']['held']}/8", flush=True)
    data = {"type": "shikiri_lab", "dt": every * env.dt, "seconds": seconds,
            "effort": S.HOLD_EFFORT, "table": os.path.basename(S.TABLE_PATH), "wrestlers": out}
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path + ".tmp", "w") as fh:
        json.dump(data, fh, separators=(",", ":"))
    os.replace(path + ".tmp", path)
    print("wrote", path)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--grid", type=int, default=5)
    ap.add_argument("--depths", default="0.55,0.6,0.65")
    ap.add_argument("--procs", type=int, default=4)
    ap.add_argument("--out", default=S.TABLE_PATH)
    ap.add_argument("--roster", action="store_true")
    ap.add_argument("--old", action="store_true", help="check the old fixed SHIKIRI_POSE instead")
    ap.add_argument("--effort", type=float, default=None)
    ap.add_argument("--body", help="H,M: one body (m, kg)")
    ap.add_argument("--depth", type=float, default=0.6)
    ap.add_argument("--record", help="write a recording for the viewer")
    ap.add_argument("--eval", action="store_true", help="--record the eval bodies, not the roster")
    ap.add_argument("--seconds", type=float, default=6.0)
    a = ap.parse_args()
    depths = [float(x) for x in a.depths.split(",")]
    if a.record:
        record(a.record, a.eval, a.seconds)
    elif a.build:
        build(a.grid, depths, a.procs, a.out)
    elif a.check:
        check(a.roster, a.old, a.effort)
    elif a.body:
        h, m = (float(x) for x in a.body.split(","))
        print(json.dumps(solve_body(h, m, [a.depth], "body"), indent=1))
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
