"""Strike lab: which strike help lands blows for our bodies. Runs drills_advanced "strike"
episodes with the help forced on (Drills._helped), at the gate's dials, on the eval bodies,
for a grid of the help's settings (stages.Drills `thrust_*`, `strike_swing`, `swing_*`, `strike_walk`, `strike_range` (LO~HI~SPEED), `hh_dist`),
and scores each setting on what the strike win reads: the counted blows (strategies STRIKE_HIT by the arm, wound up
STRIKE_TRAVEL, since 2026-12-13), how far the open blows travelled, the gaps between counted blows, and wins. The
base setting is the stage's own (until 2026-12-13 the 2 Hz thrusts from before 2026-11-23). "none" in a grid is None.

  .venv\\Scripts\\python.exe scripts\\strike_lab.py --search [--set core] [--seeds 6] [--procs 6]
  .venv\\Scripts\\python.exe scripts\\strike_lab.py --search --grid "thrust_back=0.1,0.3;thrust_depth=0.3" --seed0 9000
  .venv\\Scripts\\python.exe scripts\\strike_lab.py --record [--set core] [--top 3] [--seeds 2]
  .venv\\Scripts\\python.exe scripts\\strike_lab.py --show [--set core]

--dummy picks B: "rung" (the rung's mix: stand_perturbed, or goto_opponent's policy walking
in, which held A by its grips 59-94% of the time in strike_lab's first recordings), "still"
(stand_perturbed only), "limp" (still, its arms slack and holding nothing), to see the help's
mechanics on their own; a help still has to win against the rung's B (docs/hand_holds.md rule 3).

The help's settings: the thrusts alternate on the beat (`thrust_hz` on episode time; the base
setting, the help before 2026-11-23 at 2 Hz, always runs too), each hand `thrust_depth` m into them
and `thrust_back` m short between, `strike_walk` the walk in while striking. (A "state" mode, each
hand driving and reloading by its place and touch, lost to the clock everywhere and was removed
2026-11-24, with the raised / narrowed spots `strike_up` / `strike_spread`; in git before then.)
Each setting runs the same
seeds and bodies, so settings pair up by seed (scripts/probe_stats.py's sizing: ~150 paired
seeds for a 15-point difference; a search of a few seeds a body only ranks them roughly,
so confirm the pick on fresh seeds, --seed0).

Files: runs/strike_lab/<set>/results.json (per setting: totals and per body; --search merges
into it), runs/strike_lab/<set>/replays/<setting>/<body>_<seed>_<pass|fail>.json and index.json
(--record), which res://strike_lab.tscn plays.
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
import sys
from multiprocessing import Pool

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

STAGE = "drills_advanced"
from sumo import run_dirs  # noqa: E402
DEFAULT_MODEL = os.path.join(run_dirs.path("median_drills_advanced"), "best.zip")
DEFAULT_GRID = "thrust_back=0.1,0.2,0.3;thrust_depth=0.15,0.3,0.45;strike_walk=0.4,0.8"
CLOCK = {}                       # the base setting alone
BLOW = 300.0                     # strategies.STRIKE_BLOW


def _fmt(v) -> str:
    return "~".join(str(x) for x in v) if isinstance(v, (tuple, list)) else str(v)


def setting_name(s: dict) -> str:
    # ("clock": the name from when a "state" mode ran beside it; older results' settings carry
    # a "thrust_mode" key, left out of the name)
    return "clock" + "".join(f"_{k}{_fmt(v)}" for k, v in sorted(s.items()) if k != "thrust_mode")


def parse_grid(text: str) -> list[dict]:
    axes = []
    for part in filter(None, text.split(";")):
        k, vs = part.split("=")
        axes.append([(k.strip(), _num(v)) for v in vs.split(",")])
    return [dict(c) for c in itertools.product(*axes)]


def _num(v: str):
    """A number, a range "LO~HI" (a tuple, e.g. hh_dist=1.1~1.6), else the string."""
    v = v.strip()
    if "~" in v:
        return tuple(float(x) for x in v.split("~"))
    if v.lower() == "none":
        return None
    try:
        return float(v)
    except ValueError:
        pass
    if "+" in v:                # a tuple of names, e.g. strike_kinds=swing+jab (one: "swing+")
        return tuple(x for x in v.split("+") if x)
    return v


_env = _pol = _bodies = None
_b_size = False             # the rung's gate dummy at the eval body's size (ladder.gate_opponents)
_dummy = "rung"
DUMMIES = ("rung", "still", "limp")


def _limp(stage, env):
    """B's arms slack (hand effort and grip at their lowest) and holding nothing; its legs
    stand_perturbed's, as `still`."""
    from sumo.wrestler import A_EFFORT, A_GRIP
    a = np.asarray(type(stage).opponent_action(stage, env), dtype=float).copy()
    a[A_EFFORT.start:A_EFFORT.start + 2] = -1.0
    a[A_GRIP] = -1.0
    env.opp.grip_allow = set()
    return a


def _init(model: str, dummy: str = "rung", difficulty: float | None = None):
    global _env, _pol, _bodies, _dummy, _b_size
    _dummy = dummy
    try:
        import psutil
        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if os.name == "nt" else 10)
    except Exception:
        pass
    os.environ["SUMO_WRESTLER"] = "median"
    import torch
    torch.set_num_threads(1)
    import ladder
    from sumo import roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    ladder.WRESTLER = "median"
    rung = ladder.BY_STAGE[STAGE]
    kw = {}
    if rung.get("opponent"):
        kw["opponent_path"] = ladder.best_of(rung["opponent"])
    _env = SumoEnv(STAGE, stage_kwargs=kw, record=True, athletes=[roster.resolve_athlete("median")])
    for s in _env.stages:
        s.judging = True
    if hasattr(_env.stage, "full_shikiri_prob"):
        _env.stage.full_shikiri_prob = 1.0
    _pol = FrozenPolicy(model)
    if difficulty is not None:           # the rung's dials at this difficulty (0: the help's start)
        from sumo import difficulty as difficulty_mod
        _env.set_dials(difficulty_mod.dial_values({k: v for k, v in ladder.dials(rung).items() if k != "body"},
                                                  difficulty))
    if dummy == "limp":
        st = _env.stage
        st.opponent_action = lambda env: _limp(st, env)
    at = ladder.judged_at(rung)
    _b_size = bool(at.get("b_size", False))
    _bodies = (at.get("body_difficulty") or 1.0, {n: (hz, wz) for n, hz, wz in roster.eval_bodies(at.get("body_difficulty") or 1.0)})


def _episode(job):
    """One helped strike episode: (setting, body, seed, replay path or None) -> metrics."""
    setting, body, seed, path = job
    import numpy as np
    import ladder
    from sumo import roster
    env, st = _env, _env.stage
    body_d, bodies = _bodies
    hz, wz = bodies[body]
    real, shown = roster.random_mods(np.random.default_rng(seed), body_d, roster.load_tags(), hz, wz)
    env.set_athletes([roster.size_athlete(hz, wz, real, body)]
                     + ladder.gate_opponents(env.athletes[1:], hz, wz, body, _b_size), shown={0: shown})
    # the base: the stage's own settings now (until 2026-12-13 the 2 Hz thrusts from before 2026-11-23)
    base = {k: getattr(type(st), k) for k in ("thrust_back", "thrust_depth", "strike_walk", "thrust_hz", "hh_dist",
                                              "strike_swing", "swing_out", "swing_fwd", "swing_up", "swing_side",
                                              "swing_depth", "swing_head_reach", "strike_kinds", "strike_range")}
    for k, v in {**base, **setting}.items():
        if k == "thrust_mode":       # (older results' settings)
            continue
        setattr(st, k, tuple(v) if isinstance(v, list) else v)
    st.force_type = "strike"
    obs, _ = env.reset(seed=seed)
    st._helped = True
    if _dummy in ("still", "limp"):      # B standing (stand_perturbed's policy), never walking in
        st._advancing = False
    values = [_pol.value(obs)] if path else None
    while True:
        obs, r, term, trunc, info = env.step(env.drive(0, _pol, obs))
        if path:
            values.append(_pol.value(obs))
        if term or trunc:
            break
    ok = bool(ladder.success(STAGE, term, trunc, info))
    ev = env.strikes[0].events if env.strikes else []
    on = [e for e in ev if e.get("region") in ("head", "torso")]
    opn = [float(e["smack"]) for e in on if not e.get("fist")]
    res = {"setting": setting_name(setting), "body": body, "seed": seed, "win": ok,
           "advancing": bool(st._advancing), "shikiri": bool(getattr(st, "_shikiri", False)),
           "lost": bool(info.get("loss")), "kimarite": info.get("kimarite"), "t": round(float(env.t), 2),
           "open": len(opn), "fist": sum(1 for e in on if e.get("fist")), "hard": sum(s >= BLOW for s in opn),
           "arm_hard": sum(1 for e in ev if not e.get("fist") and e["smack"] >= BLOW
                           and str(e.get("part", "")).startswith(("upper_arm", "forearm", "hand"))),
           "max_smack": round(max(opn, default=0.0)), "first_hard": next((round(float(e["t1"]), 2) for e in on
                                                                           if not e.get("fist") and e["smack"] >= BLOW), None),
           "drained": round(float(info.get("drained", 0.0) or 0.0), 3)}
    # the win's blows (since 2026-12-13): STRIKE_HIT by the arm, wound up STRIKE_TRAVEL (strategies)
    hits = [float(h) for h in getattr(st.tracker, "_hits", ())]
    res["hits"] = len(hits)
    res["hit_gaps"] = [round(b - a, 3) for a, b in zip(hits, hits[1:])]
    res["travels"] = [round(float(e.get("travel", 0.0)), 3) for e in ev if not e.get("fist")
                      and (e.get("region") in ("head", "torso")) and e.get("part") != "mawashi"]
    if path:
        from sumo.replay import export_replay
        os.makedirs(os.path.dirname(path), exist_ok=True)
        export_replay(env, env.frames, path, {"stage": STAGE, "eval_body": body, "seed": seed, "success": ok,
                                              "setting": setting, "note": f"{res['setting']}  {body}  "
                                              f"{'PASS' if ok else 'FAIL'}  {res['hits']} counted blows  hardest {res['max_smack']} N"},
                      values=values)
        res["file"] = os.path.basename(path)
    return res


def summarize(rows: list[dict]) -> dict:
    n = len(rows)
    blows = sum(r["open"] for r in rows)
    out = {"n": n, "wins": sum(r["win"] for r in rows), "lost": sum(r["lost"] for r in rows),
           "with_hard": sum(r["hard"] > 0 for r in rows), "open_blows": blows,
           "hard_share": round(sum(r["hard"] for r in rows) / blows, 3) if blows else 0.0,
           "median_max": float(sorted(r["max_smack"] for r in rows)[n // 2]) if n else 0.0,
           "fist": sum(r["fist"] for r in rows), "arm_hard": sum(r.get("arm_hard", 0) for r in rows)}
    if rows and "hits" in rows[0]:
        from sumo.strategies import STRIKE_TRAVEL
        tr = sorted(x for r in rows for x in r.get("travels", []))
        gaps = sorted(x for r in rows for x in r["hit_gaps"])
        out["hits3"] = sum(r["hits"] >= 3 for r in rows)
        out["hits"] = sum(r["hits"] for r in rows)
        out["travel_med"] = tr[len(tr) // 2] if tr else 0.0
        out["travel_share"] = round(sum(x >= STRIKE_TRAVEL for x in tr) / len(tr), 3) if tr else 0.0
        out["gap_med"] = gaps[len(gaps) // 2] if gaps else None
        out["t_med"] = sorted(r["t"] for r in rows)[n // 2]
    adv = [r for r in rows if r.get("advancing")]
    if adv:                          # B walking in vs standing (older results lack the flag)
        out["adv"] = [sum(r["win"] for r in adv), len(adv)]
        out["still"] = [sum(r["win"] for r in rows if not r.get("advancing")), n - len(adv)]
    return out


def table(results: dict):
    if any("hits3" in r["all"] for r in results.values()):     # the counted blows' columns (since 2026-12-13)
        print(f"{'setting':60s} {'wins':>7s} {'3 hits':>7s} {'hits':>5s} {'wound%':>7s} {'travel':>7s} {'gap s':>6s} {'t':>5s} {'lost':>5s}")
        for name, r in sorted(results.items(), key=lambda kv: (-kv[1]["all"]["wins"], -kv[1]["all"].get("hits3", 0))):
            a = r["all"]
            if "hits3" not in a:
                continue
            print(f"{name:60s} {a['wins']:>3d}/{a['n']:<3d} {a['hits3']:>7d} {a['hits']:>5d} {100 * a['travel_share']:>6.0f}% "
                  f"{a['travel_med']:>7.2f} {a['gap_med'] if a['gap_med'] is not None else '-':>6} {a['t_med']:>5} {a['lost']:>5d}  "
                  + " ".join(f"{b} {v['wins']}/{v['n']}" for b, v in sorted(r["bodies"].items())))
        return
    print(f"{'setting':34s} {'wins':>8s} {'A lost':>7s} {'hard>0':>7s} {'hard%':>6s} {'med max':>8s} {'blows':>6s}")
    for name, r in sorted(results.items(), key=lambda kv: (-kv[1]["all"]["wins"], -kv[1]["all"]["with_hard"])):
        a = r["all"]
        print(f"{name:34s} {a['wins']:>3d}/{a['n']:<4d} {a['lost']:>7d} {a['with_hard']:>7d} "
              f"{100 * a['hard_share']:>5.0f}% {a['median_max']:>8.0f} {a['open_blows']:>6d}  arm-hard {a.get('arm_hard', '-')}  "
              + (f"B advancing {a['adv'][0]}/{a['adv'][1]}, standing {a['still'][0]}/{a['still'][1]}   " if "adv" in a else "")
              + " ".join(f"{b} {v['wins']}/{v['n']}" for b, v in sorted(r["bodies"].items())))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--search", action="store_true")
    ap.add_argument("--record", action="store_true")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--set", default="core")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--grid", default=DEFAULT_GRID, help="k=v,v;k=v,... (the base setting always runs too)")
    ap.add_argument("--bodies", default=None, help="eval bodies (default: all)")
    ap.add_argument("--seeds", type=int, default=6, help="per body")
    ap.add_argument("--seed0", type=int, default=7000)
    ap.add_argument("--top", type=int, default=3, help="--record: the best settings (and clock)")
    ap.add_argument("--settings", default=None, help="--record: setting names, comma-separated")
    ap.add_argument("--procs", type=int, default=6)
    ap.add_argument("--dummy", default="rung", choices=DUMMIES,
                    help="B: the rung's mix (stand_perturbed, or goto_opponent's walking in), still "
                         "(stand_perturbed only), limp (still, arms slack, holding nothing)")
    ap.add_argument("--difficulty", type=float, default=None,
                    help="the rung's dials at this difficulty (0: full hand-hold, nearest start, weakest B; "
                         "default: the gate's, every dial at its top)")
    args = ap.parse_args()

    out = os.path.join(ROOT, "runs", "strike_lab", args.set)
    os.makedirs(out, exist_ok=True)
    res_path = os.path.join(out, "results.json")
    results = json.load(open(res_path)) if os.path.exists(res_path) else {}
    if args.show:
        table(results)
        return
    from sumo import roster
    bodies = [n for n, _, _ in roster.eval_bodies(1.0)]
    if args.bodies:
        bodies = [b for b in bodies if b in args.bodies.split(",")]
    seeds = [args.seed0 + i for i in range(args.seeds)]

    if args.search:
        settings = [CLOCK] + parse_grid(args.grid)
        jobs = [(s, b, sd, None) for s in settings for b in bodies for sd in seeds]
        print(f"{len(settings)} settings x {len(bodies)} bodies x {len(seeds)} seeds = {len(jobs)} episodes, "
              f"{args.procs} procs -> {out}", flush=True)
        rows = []
        with Pool(args.procs, initializer=_init, initargs=(args.model, args.dummy, args.difficulty)) as pool:
            for i, r in enumerate(pool.imap_unordered(_episode, jobs, chunksize=2)):
                rows.append(r)
                if (i + 1) % 25 == 0:
                    print(f"  {i + 1}/{len(jobs)}", flush=True)
        for s in settings:
            name = setting_name(s)
            mine = [r for r in rows if r["setting"] == name]
            results[name] = {"setting": s, "model": args.model, "dummy": args.dummy, "difficulty": args.difficulty, "seeds": seeds, "all": summarize(mine),
                             "bodies": {b: summarize([r for r in mine if r["body"] == b]) for b in bodies},
                             "episodes": mine}
        with open(res_path, "w") as f:
            json.dump(results, f, indent=1)
        table(results)

    if args.record:
        if args.settings:
            names = args.settings.split(",")
        else:
            ranked = sorted((n for n in results if n != "clock"),
                            key=lambda n: (-results[n]["all"]["wins"], -results[n]["all"]["with_hard"]))
            names = ["clock"] + ranked[:args.top]
        settings = [results[n]["setting"] if n in results else CLOCK for n in names]
        rdir = os.path.join(out, "replays")
        import shutil
        if os.path.isdir(rdir):          # the folder holds this recording only
            shutil.rmtree(rdir)
        jobs = [(s, b, sd, os.path.join(rdir, setting_name(s), f"{b}_{sd}_PLACE.json"))
                for s in settings for b in bodies for sd in seeds]
        print(f"recording {len(jobs)} replays of {', '.join(names)} -> {rdir}", flush=True)
        rows = []
        with Pool(args.procs, initializer=_init, initargs=(args.model, args.dummy, args.difficulty)) as pool:
            for r in pool.imap_unordered(_episode, jobs, chunksize=1):
                rows.append(r)
        index = {"model": args.model, "settings": names, "bodies": bodies, "seeds": seeds, "episodes": []}
        for r in sorted(rows, key=lambda r: (names.index(r["setting"]), r["body"], r["seed"])):
            d = os.path.join(rdir, r["setting"])
            final = r["file"].replace("PLACE", "pass" if r["win"] else "fail")
            os.replace(os.path.join(d, r["file"]), os.path.join(d, final))
            r["file"] = f"{r['setting']}/{final}"
            index["episodes"].append(r)
        with open(os.path.join(rdir, "index.json"), "w") as f:
            json.dump(index, f, indent=1)
        print(f"index: {os.path.join(rdir, 'index.json')}")


if __name__ == "__main__":
    main()
