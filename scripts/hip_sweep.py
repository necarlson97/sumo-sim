"""How much does opening the hips cost an untrained policy, and which part of it? (docs/body_pipeline.md,
the wide hips' ease-in plan, step 0; the hip_wide A/B lost balance stages on probation, runs/ab_queue/hip_wide.)

Plays one policy, untrained, through the gate's episodes (scripts/gate_replays.py's loop: ladder.evaluate's
seeds, eval bodies and types, every dial at its top) with wrestler A's hips opened part of the way from
config's spec toward body_tune.HIP_WIDE, split two ways:

  clamp  the IK's clamp (Wrestler.q_lo / q_hi): what an action can ask of the hips
  stop   MuJoCo's joint range: where the leg can physically go

each a share 0..1 per joint (hip_abd, hip_rot). Rows are patched in each worker process (body_tune.HUMAN
replaced, SumoEnv.set_tune wrapped), so nothing on disk changes and the ladder can run beside it.

  .venv\\Scripts\\python.exe scripts\\hip_sweep.py --model runs\\probe\\hip_sweep\\model\\latest.zip
  .venv\\Scripts\\python.exe scripts\\hip_sweep.py --report
  .venv\\Scripts\\python.exe scripts\\hip_sweep.py --record --pairs 2      (flipped episodes for the replay grid)

Files: runs/probe/hip_sweep/<row>__<stage>.json (per-episode verdicts, and how far A's hips went past the
old range: share of steps past it by over 0.02 rad, 99th-percentile excess and max, per joint);
grid/<stage>_<body>_<NN>_<a|b>_<row>_<pass|fail>.json with --record.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

OUT = os.path.join(ROOT, "runs", "probe", "hip_sweep")
STAGES = ["recover", "crouch_walk", "harder_perturbed", "walk_perturbed", "stand_perturbed"]
JOINTS = ("hip_abd", "hip_rot")
HIP_WIDE = {"hip_abd": (-0.50, 1.60), "hip_rot": (-1.00, 1.00)}   # (the rolled-back A/B's, body_tune's until 2026-12-13)
PAST_BY = 0.02          # rad past the old range before a step counts as past it


def _row(name, clamp, stop):
    return {"name": name, "clamp": dict(zip(JOINTS, clamp)), "stop": dict(zip(JOINTS, stop))}


ROWS = [
    _row("base", (0, 0), (0, 0)),
    _row("both25", (0.25, 0.25), (0.25, 0.25)),
    _row("both50", (0.5, 0.5), (0.5, 0.5)),
    _row("both75", (0.75, 0.75), (0.75, 0.75)),
    _row("both100", (1, 1), (1, 1)),           # the A/B's arm h
    _row("abd100", (1, 0), (1, 0)),
    _row("rot100", (0, 1), (0, 1)),
    _row("stop100", (0, 0), (1, 1)),           # the stop opened, the IK still clamping at the old range
    dict(_row("envelope", (0, 0), (0, 0)), envelope=True),   # sumo/hip_envelope.py (docs/hip_envelope.md)
]
BY_NAME = {r["name"]: r for r in ROWS}


def _lerp_range(old, f, joint):
    wide = HIP_WIDE[joint]
    return (old[0] + f * (wide[0] - old[0]), old[1] + f * (wide[1] - old[1]))


def apply_row(row):
    """Patch this process for `row` (before any SumoEnv is built)."""
    import dataclasses
    from sumo import body_tune, config
    from sumo import env as envmod
    from sumo import wrestler as wmod
    from sumo.athlete import joint_range
    os.environ.pop("SUMO_HIP_WIDE", None)
    spec = {s.name: s.range for s in config.LEG}
    clamp = {j: _lerp_range(spec[j], f, j) for j, f in row["clamp"].items() if f}
    stop = {j: _lerp_range(spec[j], f, j) for j, f in row["stop"].items()}
    tune = dataclasses.replace(body_tune.HUMAN, ranges=clamp, hip_envelope=bool(row.get("envelope")))
    body_tune.HUMAN = tune
    wmod.HUMAN = tune
    orig = envmod.SumoEnv.set_tune

    def set_tune(self, i, t):
        orig(self, i, t)
        if t is not tune:
            return
        w, m = self.wrestlers[i], self.model
        for j, s in enumerate(w.specs):
            if s.name in stop:
                m.jnt_range[w.jids[j]] = joint_range(s.name, stop[s.name], w.mods)
    envmod.SumoEnv.set_tune = set_tune
    return spec


def play(stage_name, model, row, wrestler="median", only=None, record_dir=None, tag="", stops=False):
    """The gate's episodes on `stage_name` under `row`; `only`: {(body, index)} to play (others skipped)."""
    spec = apply_row(row)
    os.environ["SUMO_WRESTLER"] = wrestler
    import numpy as np
    import torch
    torch.set_num_threads(1)
    import ladder
    from gate_replays import note
    from sumo import roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    ladder.WRESTLER = wrestler
    rung = ladder.BY_STAGE[stage_name]
    at = ladder.judged_at(rung)
    n = at.get("episodes") or ladder.BODY_DR["episodes"]
    pol = FrozenPolicy(model)
    kw = {"push_scale": at["push_difficulty"]} if at.get("push_difficulty") is not None else {}
    if rung.get("opponent"):
        kw["opponent_path"] = ladder.best_of(rung["opponent"])
    env = SumoEnv(stage_name, stage_kwargs=kw, record=record_dir is not None,
                  athletes=[roster.resolve_athlete(wrestler)])
    st = env.stage
    for s in env.stages:
        s.judging = True
    if hasattr(st, "full_shikiri_prob"):
        st.full_shikiri_prob = 1.0
    if getattr(st, "mode_mix", None) and not getattr(st, "judge_mix", False):
        st.mode_mix = {next(iter(st.mode_mix)): 1.0}
    stop_acc = _hook_stops(env) if stops else None
    kinds = ladder.type_schedule(st.episode_types(), n)
    tags = roster.load_tags()
    rest = env.athletes[1:]
    body_d = at.get("body_difficulty") or 1.0
    eps = []
    for b, (name, hz, wz) in enumerate(roster.eval_bodies(body_d)):
        for i, (seed, kind) in enumerate(zip(ladder.eval_seeds(len(kinds), b), kinds)):
            if only is not None and (name, i) not in only:
                continue
            real, shown = roster.random_mods(np.random.default_rng(seed), body_d, tags, hz, wz)
            env.set_athletes([roster.size_athlete(hz, wz, real, name)]
                             + ladder.gate_opponents(rest, hz, wz, name, at.get("b_size", False)), shown={0: shown})
            st.force_type = kind
            obs, _ = env.reset(seed=seed)
            w = env.wrestlers[0]
            cols = {j: [k for k, s in enumerate(w.specs) if s.name == j] for j in JOINTS}
            past = {j: [] for j in JOINTS}
            values = [pol.value(obs)] if record_dir else None
            stop_rows = []
            if stop_acc is not None:
                stop_acc.clear()
            while True:
                obs, r, term, trunc, info = env.step(env.drive(0, pol, obs))
                if stop_acc is not None:
                    stop_rows += _stop_step(env, w, stop_acc)
                q = env.data.qpos[w.qadr]
                for j in JOINTS:
                    lo, hi = spec[j]
                    x = q[cols[j]]
                    past[j].append(float(np.max(np.maximum(x - hi, lo - x))))
                if values is not None:
                    values.append(pol.value(obs))
                if term or trunc:
                    break
            ok = bool(ladder.success(stage_name, term, trunc, info))
            hips = {}
            for j in JOINTS:
                e = np.maximum(np.array(past[j]), 0.0)
                hips[j] = {"share": round(float(np.mean(e > PAST_BY)), 4),
                           "p99": round(float(np.percentile(e, 99)), 4), "max": round(float(e.max()), 4)}
            label = note(st, ok)
            eps.append({"body": name, "i": i, "seed": int(seed), "type": st.ep_type, "ok": ok,
                        "note": label, "steps": len(past[JOINTS[0]]), "hips": hips,
                        "mass": round(float(env.model.body_mass[w.body_ids].sum()), 1)})
            if stop_acc is not None:
                eps[-1]["stops"] = stop_rows
            if record_dir:
                from sumo.replay import export_replay
                os.makedirs(record_dir, exist_ok=True)
                path = os.path.join(record_dir, f"{stage_name}_{name}_{i:02d}_{tag}_{'pass' if ok else 'fail'}.json")
                export_replay(env, env.frames, path, {"stage": stage_name, "model": model, "episode": i,
                                                      "seed": int(seed), "body": name, "success": ok,
                                                      "result": "time limit" if trunc else "fell",
                                                      "note": f"{row['name']}  {label}"}, values=values)
    return eps


def _hook_stops(env):
    """Accumulate the hip joints' limit-constraint force on wrestler A per control step (JointLoads.substep
    wrapped, as scripts/lock_check.py does for the knees): key (joint, side, end) -> [f*h, own*h], `own`
    the joint's own motor pushing into the stop, the rest load from outside (body weight, the opponent)."""
    import mujoco
    import numpy as np
    from sumo.injuries import JointLoads
    env.track_joints = True
    m = env.model
    w = env.wrestlers[0]
    hj = {}
    for s in "lr":
        for j in JOINTS:
            jid = m.joint(w.p + f"{j}_{s}").id
            hj[jid] = (j, s, int(m.jnt_qposadr[jid]), int(m.jnt_dofadr[jid]))
    acc = {}
    LIMIT = mujoco.mjtConstraint.mjCNSTR_LIMIT_JOINT

    def substep(self, d, h, _orig=JointLoads.substep):
        _orig(self, d, h)
        n = d.nefc
        if n == 0:
            return
        for r in np.flatnonzero(d.efc_type[:n] == LIMIT):
            jid = int(d.efc_id[r])
            if jid not in hj:
                continue
            f = float(d.efc_force[r])
            if f <= 0.0:
                continue
            j, s, qa, da = hj[jid]
            lo, hi = m.jnt_range[jid]
            q = float(d.qpos[qa])
            end = "lo" if q < 0.5 * (lo + hi) else "hi"
            into = -1.0 if end == "lo" else 1.0
            own = min(f, max(0.0, into * float(d.qfrc_actuator[da])))
            a = acc.setdefault((j, s, end), [0.0, 0.0])
            a[0] += f * h
            a[1] += own * h
    JointLoads.substep = substep
    return acc


def _stop_step(env, w, acc):
    """This control step's stop rows: [joint, side, end, mean torque N m, own N m, stance 0/1, hip flexion,
    hip abduction] (the side's, rad, at the step's end)."""
    out = []
    q = env.data.qpos
    for (j, s, end), (fh, oh) in acc.items():
        if fh <= 0.0:
            continue
        k = "lr".index(s)
        fa = [round(float(q[w.qadr[w.joint_names.index(f"hip_{x}_{s}")]]), 3) for x in ("flex", "abd")]
        out.append([j, s, end, round(fh / env.dt, 2), round(oh / env.dt, 2), int(w.foot_contact[k] > 0)] + fa)
    acc.clear()
    return out


def _smooth(x):
    import numpy as np
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


def env_g(f):
    """docs/hip_envelope.md's g(f): 0 at f <= 0, 1 at 70 deg, 0.5 by 120 deg (f in rad)."""
    import numpy as np
    d = np.degrees(f)
    return np.where(d <= 70.0, _smooth(d / 70.0), 1.0 - 0.5 * _smooth((d - 70.0) / 50.0))


def env_h(a):
    """h(a): 0 at a <= 0, 1 at a >= 60 deg."""
    import numpy as np
    return _smooth(np.degrees(a) / 60.0)


def env_gp(f):
    """g'(f): abduction's, 0 at f <= 0, 1 at f >= 60 deg."""
    import numpy as np
    return _smooth(np.degrees(f) / 60.0)


def envelope_report(stages, row="base"):
    """Check 1 of docs/hip_envelope.md: at every loaded stop hit, how far the envelope would open there."""
    import numpy as np
    lines = ["Where the hips lean on their stops, and how far docs/hip_envelope.md's envelope would open there",
             "(loaded: stance leg, stop torque > 5 N m; opening in rad; torque-weighted shares)", ""]
    for s in stages:
        p = os.path.join(OUT, f"stops_{row}__{s}.json")
        if not os.path.exists(p):
            continue
        eps = json.load(open(p))["episodes"]
        lines.append(s)
        for j, end, name in (("hip_rot", "lo", "external rotation"), ("hip_rot", "hi", "internal rotation"),
                             ("hip_abd", "hi", "abduction")):
            rows = np.array([r[3:8] for e in eps for r in e["stops"]
                             if r[0] == j and r[2] == end and r[5] and r[3] > 5.0 and len(r) >= 8], float)
            if len(rows) == 0:
                lines.append(f"  {name}: no loaded hits")
                continue
            tau, f, a = rows[:, 0], rows[:, 3], rows[:, 4]
            if name == "external rotation":
                op = 0.30 * env_g(f) * env_h(a)
            elif name == "internal rotation":
                op = 0.10 * env_g(f) * (1.0 - env_h(a))
            else:
                op = 0.60 * env_gp(f)
            wsh = lambda m: float(tau[m].sum() / tau.sum())
            fd, ad = np.degrees(f), np.degrees(a)
            lines.append(f"  {name}: {len(rows)} loaded steps; flexion p10/50/90 {np.percentile(fd, 10):.0f}/"
                         f"{np.percentile(fd, 50):.0f}/{np.percentile(fd, 90):.0f} deg, abduction "
                         f"{np.percentile(ad, 10):.0f}/{np.percentile(ad, 50):.0f}/{np.percentile(ad, 90):.0f} deg")
            lines.append(f"    opening p50 {np.percentile(op, 50):.3f}, p90 {np.percentile(op, 90):.3f}, max {op.max():.3f}; "
                         f"torque share opened < 0.02: {wsh(op < 0.02):.2f}, < 0.05: {wsh(op < 0.05):.2f}, "
                         f">= 0.10: {wsh(op >= 0.10):.2f}")
        lines.append("")
    return "\n".join(lines)


def stop_report(stages, row="base"):
    """What the hip stops carried under `row` (stops measured with --stops)."""
    import numpy as np
    lines = [f"Hip stops' torque under {row} (wrestler A; per control step on the stop, both sides pooled)", ""]
    for s in stages:
        p = os.path.join(OUT, f"stops_{row}__{s}.json")
        if not os.path.exists(p):
            continue
        res = json.load(open(p))
        eps = res["episodes"]
        n_steps = sum(e["steps"] for e in eps)
        lines.append(f"{s}  ({len(eps)} episodes, {n_steps} control steps, success {res['success']:.2f})")
        for j in JOINTS:
            for end in ("lo", "hi"):
                rows = [r for e in eps for r in e["stops"] if r[0] == j and r[2] == end]
                if not rows:
                    lines.append(f"  {j} {end}: never on the stop")
                    continue
                tau = np.array([r[3] for r in rows])
                own = np.array([r[4] for r in rows])
                st = np.array([r[5] for r in rows])
                big = tau > 5.0
                ep_on = sum(1 for e in eps if any(r[0] == j and r[2] == end and r[3] > 5.0 for r in e["stops"]))
                lines.append(f"  {j} {end}: on it {len(rows) / (2 * n_steps):.3f} of leg-steps "
                             f"(>5 N m {big.sum() / (2 * n_steps):.3f}; {ep_on}/{len(eps)} episodes); "
                             f"torque mean {tau.mean():.0f}, p50 {np.percentile(tau, 50):.0f}, p90 {np.percentile(tau, 90):.0f}, "
                             f"p99 {np.percentile(tau, 99):.0f}, max {tau.max():.0f} N m; own motor {own.sum() / max(tau.sum(), 1e-9):.2f} of it; "
                             f"stance {st[big].mean() if big.any() else float('nan'):.2f} of the >5 N m steps")
        # failures vs passes: stop torque time integral per episode (hip_rot)
        def imp(e):
            return sum(r[3] for r in e["stops"] if r[0] == "hip_rot") * 0.02
        okv = [imp(e) for e in eps if e["ok"]]
        bad = [imp(e) for e in eps if not e["ok"]]
        if okv and bad:
            lines.append(f"  hip_rot stop impulse per episode (N m s): passed mean {np.mean(okv):.1f}, failed {np.mean(bad):.1f}")
        lines.append("")
    return "\n".join(lines)


def _stops_job(a):
    stage, model, row, wrestler, out = a
    try:
        import psutil
        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if os.name == "nt" else 10)
    except Exception:
        pass
    import sumo  # noqa: F401
    eps = play(stage, model, row, wrestler, stops=True)
    res = {"stage": stage, "row": row, "model": model,
           "success": round(sum(e["ok"] for e in eps) / max(len(eps), 1), 4), "episodes": eps}
    with open(out, "w") as f:
        json.dump(res, f)
    return stage, row["name"], res["success"]


def _job(a):
    stage, model, row, wrestler, out = a
    try:
        import psutil
        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if os.name == "nt" else 10)
    except Exception:
        pass
    import sumo  # noqa: F401  (full speed: off the E-cores)
    eps = play(stage, model, row, wrestler)
    res = {"stage": stage, "row": row, "model": model,
           "success": round(sum(e["ok"] for e in eps) / max(len(eps), 1), 4), "episodes": eps}
    with open(out, "w") as f:
        json.dump(res, f, indent=1)
    return stage, row["name"], res["success"]


def load(stage, row):
    p = os.path.join(OUT, f"{row}__{stage}.json")
    return json.load(open(p)) if os.path.exists(p) else None


def mcnemar(g, l):
    from math import comb
    n = g + l
    if n == 0:
        return 1.0
    k = min(g, l)
    return min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)


def report(rows, stages):
    lines = []
    head = f"{'row':10s}" + "".join(f"{s[:16]:>18s}" for s in stages) + f"{'pooled g/l':>14s}{'p':>9s}"
    lines.append(head)
    for r in rows:
        cells, G, L = [], 0, 0
        for s in stages:
            base, me = load(s, "base"), load(s, r)
            if not me or not base:
                cells.append(f"{'-':>18s}")
                continue
            a = [e["ok"] for e in base["episodes"]]
            b = [e["ok"] for e in me["episodes"]]
            g = sum(1 for x, y in zip(a, b) if y and not x)
            l = sum(1 for x, y in zip(a, b) if x and not y)
            G, L = G + g, L + l
            cells.append(f"{me['success']:>9.2f} {g:>3d}/{l:<4d}")
        lines.append(f"{r:10s}" + "".join(cells) + f"{G:>8d}/{L:<5d}{mcnemar(G, L):>9.4f}")
    lines.append("")
    lines.append("A's hips past the old range (share of steps past by 0.02 rad / p99 excess, rad; mean over episodes):")
    lines.append(f"{'row':10s}" + "".join(f"{s[:16]:>18s}" for s in stages))
    for j in JOINTS:
        lines.append(f"  {j}")
        for r in rows:
            cells = []
            for s in stages:
                me = load(s, r)
                if not me:
                    cells.append(f"{'-':>18s}")
                    continue
                eps = me["episodes"]
                sh = sum(e["hips"][j]["share"] for e in eps) / len(eps)
                p99 = sum(e["hips"][j]["p99"] for e in eps) / len(eps)
                cells.append(f"{sh:>11.3f} {p99:>5.2f} ")
            lines.append(f"{r:10s}" + "".join(cells))
    # what the flipped episodes looked like at full width: hips in the ones lost vs the ones kept
    lines.append("")
    lines.append("both100: hips in episodes lost (base pass -> fail) vs kept passing (share past, hip_abd / hip_rot):")
    for s in stages:
        base, me = load(s, "base"), load(s, "both100")
        if not me or not base:
            continue
        lost = [e for a, e in zip(base["episodes"], me["episodes"]) if a["ok"] and not e["ok"]]
        kept = [e for a, e in zip(base["episodes"], me["episodes"]) if a["ok"] and e["ok"]]

        def m(es, j):
            return sum(e["hips"][j]["share"] for e in es) / len(es) if es else float("nan")
        lines.append(f"  {s:18s} lost {len(lost):3d}: {m(lost, 'hip_abd'):.3f} / {m(lost, 'hip_rot'):.3f}   "
                     f"kept {len(kept):3d}: {m(kept, 'hip_abd'):.3f} / {m(kept, 'hip_rot'):.3f}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default=os.path.join(OUT, "model", "latest.zip"))
    ap.add_argument("--wrestler", default="median")
    ap.add_argument("--stages", default=",".join(STAGES))
    ap.add_argument("--rows", default=",".join(r["name"] for r in ROWS))
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--record", action="store_true", help="replays of episodes base passed and --vs failed")
    ap.add_argument("--vs", default="both100")
    ap.add_argument("--pairs", type=int, default=2, help="per stage, with --record")
    ap.add_argument("--stops", action="store_true", help="measure what the hip stops carry (base row)")
    args = ap.parse_args()
    stages = args.stages.split(",")
    rows = args.rows.split(",")
    os.makedirs(OUT, exist_ok=True)
    if args.report:
        txt = report(rows, stages)
        print(txt)
        open(os.path.join(OUT, "report.txt"), "w").write(txt + "\n")
        return
    if args.stops:
        from concurrent.futures import ProcessPoolExecutor
        jobs = [(s, args.model, BY_NAME["base"], args.wrestler, os.path.join(OUT, f"stops_base__{s}.json"))
                for s in stages if not os.path.exists(os.path.join(OUT, f"stops_base__{s}.json"))]
        with ProcessPoolExecutor(max_workers=args.workers, max_tasks_per_child=1) as ex:
            for s, r, succ in ex.map(_stops_job, jobs):
                print(f"  {s:18s} success {succ:.3f}", flush=True)
        txt = stop_report(stages)
        print(txt)
        open(os.path.join(OUT, "stops_report.txt"), "w").write(txt + "\n")
        txt = envelope_report(stages)
        print(txt)
        open(os.path.join(OUT, "envelope_check.txt"), "w").write(txt + "\n")
        return
    if args.record:
        import random
        gd = os.path.join(OUT, "grid")
        os.makedirs(gd, exist_ok=True)
        for old in glob.glob(os.path.join(gd, "*.json")):
            os.remove(old)
        from concurrent.futures import ProcessPoolExecutor
        jobs = []
        for s in stages:
            base, me = load(s, "base"), load(s, args.vs)
            flips = [(e["body"], e["i"]) for a, e in zip(base["episodes"], me["episodes"]) if a["ok"] and not e["ok"]]
            pick = set(random.Random(1).sample(flips, min(args.pairs, len(flips))))
            jobs += [(s, args.model, "base", "a", pick, gd, args.wrestler),
                     (s, args.model, args.vs, "b", pick, gd, args.wrestler)]
        with ProcessPoolExecutor(max_workers=args.workers, max_tasks_per_child=1) as ex:
            for r in ex.map(_record_job, jobs):
                print(r, flush=True)
        print(f"replays in {gd}")
        return
    from concurrent.futures import ProcessPoolExecutor
    jobs = []
    for s in stages:
        for r in rows:
            out = os.path.join(OUT, f"{r}__{s}.json")
            if not os.path.exists(out):
                jobs.append((s, args.model, BY_NAME[r], args.wrestler, out))
    print(f"{len(jobs)} jobs, {args.workers} at a time", flush=True)
    with ProcessPoolExecutor(max_workers=args.workers, max_tasks_per_child=1) as ex:
        for s, r, succ in ex.map(_job, jobs):
            print(f"  {s:18s} {r:10s} success {succ:.3f}", flush=True)
    txt = report(rows, stages)
    print(txt)
    open(os.path.join(OUT, "report.txt"), "w").write(txt + "\n")


def _record_job(a):
    stage, model, row, ab, pick, gd, wrestler = a
    try:
        import psutil
        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if os.name == "nt" else 10)
    except Exception:
        pass
    import sumo  # noqa: F401
    eps = play(stage, model, BY_NAME[row], wrestler, only=pick, record_dir=gd, tag=f"{ab}_{row}")
    return f"{stage} {row}: " + ", ".join(f"{e['body']} {e['i']} {'pass' if e['ok'] else 'fail'}" for e in eps)


if __name__ == "__main__":
    main()
