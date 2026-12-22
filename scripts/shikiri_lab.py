r"""The shikiri lab: a balanced shikiri crouch per body (sumo/shikiri.py).

Build data/shikiri_postures.json over the walk lab's body grid: per body, a static
CMA-ES solve then a physics-in-the-loop refine at each depth, a hold check on
unseen noisy starts (statically balanced: shikiri.hold `still`), the deepest first, stopping at the first
that holds; each body starts from its nearest finished neighbour's solves, saved as each finishes.

  .venv\Scripts\python.exe scripts\shikiri_lab.py --build [--grid 5] [--depths 0.45,0.5,0.55] [--procs 4]

After a body change, --from OLD_TABLE first holds each cell's old crouch on today's body and keeps it unchanged
if it holds as well as when it was built, within one (or PASS of 8), so a trained policy keeps the same starts where they still
work; the others are re-solved seeded from their own old solves, keeping whichever holds more (each body's "from"):

  .venv\Scripts\python.exe scripts\shikiri_lab.py --build --from data\shikiri_postures_soft.json --out data\new.json

Check the table (or the old fixed pose, --old) on the eval bodies, and with
--roster on every roster wrestler, through the same path the stages use
(stages.shikiri_for):

  .venv\Scripts\python.exe scripts\shikiri_lab.py --check [--roster] [--old] [--effort 1.0]

Record every roster wrestler (--eval: the eval bodies instead) holding the table's
pose and the old one, for the viewer (res://shikiri_lab.tscn, which runs this
itself when it has no recording):

  .venv\Scripts\python.exe scripts\shikiri_lab.py --record runs\shikiri_lab.json [--eval] [--seconds 6] [--min-mass KG]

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

from sumo.athlete import Athlete, body_for  # noqa: E402
from sumo.env import SumoEnv  # noqa: E402
from sumo import shikiri as S  # noqa: E402

VERIFY = (None, 10, 11, 12, 13, 14, 15, 16)    # starts the refine never saw
PASS = 7                                       # of 8
VERIFY_SECONDS = 2.0       # each verify start's length: statically balanced (shikiri.hold still) after...
# --from: an unchanged body's entry holds within one of its built count from run to run (the table's angles are
# rounded to 1e-4 rad and the noisy starts are chaotic: 2026-12-20, 3 of 25 unchanged cells one short)
KEEP_SLACK = 1
SETTLE = 1.0               # ...the first SETTLE s, while the PD takes the load (at 0.5 s it still rebounds ~2 cm)


def _env(height: float, mass: float, name: str = "lab"):
    env = SumoEnv("shikiri_rise", athletes=[Athlete(name=name, body=body_for(height, mass))])
    env.reset(seed=0)
    return env


def solve_body(height: float, mass: float, depths: list[float], label: str = "", verbose: bool = True,
               seeds: dict | None = None) -> dict:
    """The deepest of `depths` this body holds: tried deepest first, stopping at the first that passes
    (PASS of the VERIFY starts statically balanced over VERIFY_SECONDS). `seeds`: depth -> a solved
    neighbour's params (lengths / k), where the static solve starts instead of the box's middle."""
    env = _env(height, mass, label or "lab")
    w = env.me
    sv = S.ShikiriSolver(w)
    tried = []
    for dp in sorted(depths):
        t = time.time()
        seed = (seeds or {}).get(dp)
        st = sv.solve(dp, start=sv.unvec(S.np.array([seed[n] for n in S.NAMES])) if seed else None)
        sh = sv.refine(env, st)
        h = S.hold(env, sh, seconds=VERIFY_SECONDS, seeds=VERIFY, settle=SETTLE, still=True)
        tried.append((sh, h))
        if verbose:
            print(f"  {label} depth {dp}: got {sh.got:.3f} cost {sh.cost:.2f} held {h['held']}/{h['of']} "
                  f"knee_out {sh.knee_out:+.3f}{' (seeded)' if seed else ''} ({time.time() - t:.0f} s)", flush=True)
        if h["held"] >= PASS:
            break
    passing = [x for x in tried if x[1]["held"] >= PASS]
    sh, h = min(passing, key=lambda x: x[0].got) if passing else max(tried, key=lambda x: (x[1]["held"], -x[0].got))
    out = {"label": label, "height": height, "mass": mass, "held": h["held"], "of": h["of"], **sh.as_dict(w.k),
           "tried": [{"depth": s.depth, "got": round(s.got, 3), "held": hh["held"], "cost": round(s.cost, 3),
                      "params": s.as_dict(w.k)["params"]} for s, hh in tried]}
    return out


def _solve_cell(args):
    (lbl, h, m, _, _), depths, seeds = args
    b = solve_body(h, m, depths, lbl, seeds=seeds)
    print(f"solved {lbl}: depth {b['depth']} held {b['held']}/{b['of']}", flush=True)
    return b


def hold_entry(height: float, mass: float, b: dict, label: str = "lab") -> dict:
    """A table entry's crouch (its joint angles and pitch) held on today's body, as the build's verify holds a solve."""
    env = _env(height, mass, label)
    return S.hold(env, S.Shikiri(depth=b["depth"], params={}, q=b["q"], pitch=b["pitch"]),
                  seconds=VERIFY_SECONDS, seeds=VERIFY, settle=SETTLE, still=True)


def _keep_or_solve(args):
    """--from: the old table's entry held on today's body first; kept as it was if it holds as well as it did when
    built, within KEEP_SLACK (or reaches PASS), else the cell re-solved, seeded from its own old solves, and the new
    one kept only if it holds more."""
    (lbl, h, m, _, _), depths, prior = args
    now = hold_entry(h, m, prior, lbl)["held"]
    if now >= min(PASS, prior["held"] - KEEP_SLACK):
        print(f"kept {lbl}: depth {prior['depth']} held {now}/{len(VERIFY)} (built {prior['held']})", flush=True)
        return {**prior, "held": now, "from": f"kept (held {prior['held']} when built)"}
    seeds = {t["depth"]: t["params"] for t in prior.get("tried", ()) if "params" in t}
    b = solve_body(h, m, depths, lbl, seeds=seeds)
    if b["held"] <= now:
        print(f"kept {lbl}: re-solve held {b['held']}, the old {now}/{len(VERIFY)}", flush=True)
        return {**prior, "held": now, "from": f"kept, re-solve held {b['held']} (held {prior['held']} when built)"}
    print(f"re-solved {lbl}: depth {b['depth']} held {b['held']}/{b['of']} (the old {now}, {prior['held']} when built)",
          flush=True)
    return {**b, "from": f"re-solved: the old held {now} (held {prior['held']} when built)"}


def build(grid: int, depths: list[float], procs: int, path: str, prior_path: str | None = None):
    """Every grid body, `procs` at a time, the middle of the grid first and outward, each starting from
    the nearest finished body's solves (per depth). Each finished body is saved to <path>.partial.json
    at once, and a rerun picks up from there. With `prior_path` (--from, after a body change) each cell first
    holds that table's entry on today's body and keeps it if it still holds (_keep_or_solve)."""
    import walk_lab as L
    from multiprocessing import Pool
    cells = L.grid_sizes(grid)
    mid = (len({c[3] for c in cells}) - 1) / 2
    queue = sorted(cells, key=lambda c: (max(abs(c[3] - mid), abs(c[4] - mid)), abs(c[3] - mid) + abs(c[4] - mid)))
    prior = {}
    if prior_path:
        with open(prior_path) as fh:
            prior = {b["label"]: b for b in json.load(fh)["bodies"]}
    partial = path + ".partial.json"
    done = {}                                    # label -> (cell, body)
    if os.path.exists(partial):
        with open(partial) as fh:
            old = json.load(fh)
        if old.get("depths") == depths:
            by = {c[0]: c for c in cells}
            done = {b["label"]: (by[b["label"]], b) for b in old["bodies"] if b["label"] in by}
            print(f"resuming: {len(done)} bodies done", flush=True)
    queue = [c for c in queue if c[0] not in done]

    def seeds_for(c):
        out = {}
        near = sorted(done.values(), key=lambda x: (x[0][3] - c[3]) ** 2 + (x[0][4] - c[4]) ** 2)
        for dp in depths:
            for _, b in near:
                hit = next((t for t in b["tried"] if t["depth"] == dp and "params" in t), None)
                if hit:
                    out[dp] = hit["params"]
                    break
        return out

    def save():
        with open(partial + ".tmp", "w") as fh:
            json.dump({"depths": depths, "bodies": [b for _, b in done.values()]}, fh, indent=1)
        os.replace(partial + ".tmp", partial)

    with Pool(procs) as pool:
        running = {}
        while queue or running:
            while queue and len(running) < procs:
                c = queue.pop(0)
                if c[0] in prior:
                    running[c[0]] = (c, pool.apply_async(_keep_or_solve, ((c, depths, prior[c[0]]),)))
                else:
                    running[c[0]] = (c, pool.apply_async(_solve_cell, ((c, depths, seeds_for(c)),)))
            time.sleep(1.0)
            for lbl in [k for k, (_, r) in running.items() if r.ready()]:
                c, r = running.pop(lbl)
                done[lbl] = (c, r.get())
                save()
    bodies = [done[c[0]][1] for c in cells]
    out = {"how": f"scripts/shikiri_lab.py --build --grid {grid} --depths {','.join(map(str, depths))} "
                  f"(hold at effort {S.HOLD_EFFORT}, pass {PASS}/{len(VERIFY)} statically balanced over "
                  f"{VERIFY_SECONDS} s, settle {SETTLE} s; deepest first, neighbour-seeded)",
           "bodies": bodies}
    if prior:
        kept = [b["label"] for b in bodies if b.get("from", "").startswith("kept")]
        out["how"] += (f"; --from {os.path.basename(prior_path)}: kept where it still held "
                       f"({len(kept)} of {len(bodies)}), the rest re-solved (each body's \"from\")")
    with open(path, "w") as fh:
        json.dump(out, fh, indent=1)
    os.remove(partial)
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


def record(path: str, eval_only: bool, seconds: float, min_mass: float = 0.0):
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
    cases = [c for c in cases if c[2].body.mass >= min_mass]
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
    ap.add_argument("--depths", default="0.45,0.5,0.55")
    ap.add_argument("--procs", type=int, default=4)
    ap.add_argument("--out", default=S.TABLE_PATH)
    ap.add_argument("--from", dest="prior", help="--build after a body change: keep this table's entries that still hold")
    ap.add_argument("--roster", action="store_true")
    ap.add_argument("--old", action="store_true", help="check the old fixed SHIKIRI_POSE instead")
    ap.add_argument("--effort", type=float, default=None)
    ap.add_argument("--body", help="H,M: one body (m, kg)")
    ap.add_argument("--depth", type=float, default=0.6)
    ap.add_argument("--record", help="write a recording for the viewer")
    ap.add_argument("--eval", action="store_true", help="--record the eval bodies, not the roster")
    ap.add_argument("--seconds", type=float, default=6.0)
    ap.add_argument("--min-mass", type=float, default=0.0, help="--record only the wrestlers this heavy and up (kg)")
    a = ap.parse_args()
    depths = [float(x) for x in a.depths.split(",")]
    if a.record:
        record(a.record, a.eval, a.seconds, a.min_mass)
    elif a.build:
        build(a.grid, depths, a.procs, a.out, a.prior)
    elif a.check:
        check(a.roster, a.old, a.effort)
    elif a.body:
        h, m = (float(x) for x in a.body.split(","))
        print(json.dumps(solve_body(h, m, [a.depth], "body"), indent=1))
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
