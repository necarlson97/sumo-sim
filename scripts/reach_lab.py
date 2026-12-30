"""The reach lab (no training): can A win each of pull's holds (belt, wrist, hook) against each of the dummy's postures,
on its feet and at full strength, and does the hold carry a pull? The feasibility check before reach episode types
(docs/strategies.md, memory "pull arm-help reaches"; the user, 2026-12-30: types picked by the situation, inside
drills_advanced, a hook judged by its contact force).

Per eval body (the gate's, as pull_probe.py), per type (pull, pull_still), per posture (pull_posture's own / arms_up /
lean / upright, forced on the stage, full strength, no give), per seed: the live policy plays the episode until A comes
into reach (pelvises `--gap` m apart: in reach without a step), then a snapshot. From it each plan plays `--hold` s and a second more:

  own        the policy alone (where its hands go now)
  belt       both hands to the belt's sides (pull_place.menu_spots), grip closing within 6 cm of it or on
             touching the belt anywhere
  wrist      both hands to B's wrists (the forearms' outsides near the hands), grip as belt's
  hook       both hands over the shoulders' tops (a little behind), grip open: contact alone
  hook_grip  the same, grip as belt's

A scripted plan drives the hands (targets, effort, grip); the policy does everything else, legs included (with
`--walk` A also walks in to its placement's distance, CLOSE, on the scripted gait: that tipped A over backwards under
the pull_still policy's lean-back, and the human body doesn't stand on the gait alone). Hands are paired to the two spots by distance, and a hold on the
wrong class is let go. Placed: both hands on the plan's class (pull_place.classify) for 0.2 s, within `--reach` s.
Once placed, the test pull (pull_yank_lab's whole-body yank, its
first lab's best without the catch step): over 0.18 s each hand's target drawn `PULL_IN` m along B's facing and
`PULL_DOWN` m down from its spot, the head `PULL_LEAN` m back and the hips `PULL_SINK` m lower, full effort, held to
the end. Measured per play: placed and when; over the hold, the time each hand was
on the class (both, either), the longest unbroken run with both, the hands' pull on B while on it (pull_place.pull_of:
along B's facing plus down; mean and best 0.3 s, N and in A's weights); A down or out (by when), B down or out.

FIRM (a candidate for the reach types' pass, printed with the counts it gives): placed, both hands on for >= `--firm-s`
s unbroken, a mean pull while on of at least `--firm-w` x A's weight, A up to the end.

    .venv\\Scripts\\python.exe scripts\\reach_lab.py [--n 3] [--types pull,pull_still] [--postures own,arms_up,lean,upright]
        [--plans own,belt,wrist,hook,hook_grip] [--model ZIP] [--procs 5] [--record N] [--out runs\\reach_lab\\NAME]

`--record N` writes each body's first N seeds' plays as replays (`<out>/replays/<posture>_<plan>_<body>_<type>_<seed>
_<firm|placed|missed>.json`, meta "note"), for the replay grid (`--match=*_wrist_*.json`, ...)."""
import argparse
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

POSTURES = ("own", "arms_up", "lean", "upright")
PLANS = ("own", "belt", "wrist", "hook", "hook_grip")
CLASS = {"belt": "belt", "wrist": "wrist", "hook": "hook", "hook_grip": "hook"}
SPOTS = {"belt": (0, 1), "wrist": (2, 3), "hook": (4, 5), "hook_grip": (4, 5)}     # pull_place.menu_spots rows
CLOSE = {"belt": 0.55, "wrist": 0.8, "hook": 0.5, "hook_grip": 0.5}                 # m pelvis to pelvis A walks in to
GRIP_NEAR = 0.06       # m: a hand's grip closes this near its spot (or holding the class)
PLACED_S = 0.2         # s both on the class before the test pull
# the test pull: pull_yank_lab's FIRST plan without its catch step (its whole-body yank, ~780 N median from a belt hold)
PULL_IN, PULL_DOWN, PULL_SINK, PULL_LEAN, PULL_RISE = 0.39, 0.41, 0.3, 0.35, 0.18
AFTER = 1.0            # s watched after the hold


def _target(A, d, a, h, p):
    from sumo.wrestler import A_TARGETS
    o, Rh, _ = A.heading(d)
    off = (p - o) @ Rh - A.t_center[h] - A.target_offset[h]
    off[1] *= A.mirror_y[h]
    a[A_TARGETS.start + 3 * h:A_TARGETS.start + 3 * h + 3] = np.clip(
        np.where(off >= 0, off / A.t_pos[h], off / A.t_neg[h]), -1, 1)


def _gap(env):
    d = env.data
    return float(np.linalg.norm(d.xpos[env.me.b["pelvis"]][:2] - d.xpos[env.opp.b["pelvis"]][:2]))


def _down(env, i):
    return bool(env.fell(i) or env.events["out_of_ring"][i])


def _moment(env, pol, gap_at):
    """Play the policy from reset to the moment A comes into reach: (snapshot, None) or (None, why)."""
    while env.t < 8.0:
        env.step(np.array(pol(env.observe(0)), float))
        if _down(env, 1):
            return None, "B down before reach"
        if _down(env, 0):
            return None, "A down before reach"
        if _gap(env) <= gap_at:
            return env.snapshot(), None
    return None, "never in reach"


def _play(env, pol, plan, a_hold, reach_s, walk=False):
    """One plan from the restored moment: its measures."""
    from sumo import pull_place as pp
    from sumo.wrestler import A_EFFORT, A_GAIT, A_GRIP, A_HEIGHT, A_TARGETS, HEIGHT_RANGE
    d, A = env.data, env.me
    head0 = None
    w_a = float(sum(env.model.body_mass[b] for b in A.body_ids)) * 9.81
    cls = CLASS.get(plan)
    t0 = env.t
    pair = None
    if cls is not None:
        for g in A.grips[:2]:          # (let go of what the policy held, to reach the spot)
            g.reset()
        sp = pp.menu_spots(env)[list(SPOTS[plan])]
        hp = [d.site_xpos[A.site["hand_" + s]] for s in "lr"]
        straight = np.linalg.norm(hp[0] - sp[0]) + np.linalg.norm(hp[1] - sp[1])
        cross = np.linalg.norm(hp[0] - sp[1]) + np.linalg.norm(hp[1] - sp[0])
        pair = list(SPOTS[plan]) if straight <= cross else list(SPOTS[plan])[::-1]
    t_on = None                         # both on the class since
    t_placed = None
    on_both = on_any = 0.0
    run = best_run = 0.0
    pulls = []
    a_down = b_down = None
    classes = {k: 0.0 for k in pp.CLASSES + ("none",)}
    miss = None
    while env.t < (t_placed if t_placed is not None else t0) + (a_hold + AFTER if cls is None or t_placed is not None
                                                                   else reach_s + env.dt):
        if t_placed is None and cls is not None and env.t > t0 + reach_s:
            break                       # (never placed)
        a = np.array(pol(env.observe(0)), float)
        if cls is not None:
            spots = pp.menu_spots(env)[pair]
            if t_placed is not None:     # the test pull: drawn along B's facing and down from the spot
                k = min(1.0, (env.t - t_placed) / PULL_RISE)
                spots = spots + k * (PULL_IN * pp.fwd(env) - np.array([0.0, 0.0, PULL_DOWN]))
                _target(A, d, a, 4, head0 + k * PULL_LEAN * pp.fwd(env))      # (the head back, along B's facing)
                a[A_HEIGHT] = float(np.clip(a[A_HEIGHT] - k * PULL_SINK / HEIGHT_RANGE, -1.45, 1.0))
            _, on_now = pp.hand_forces(env)
            for h in range(2):
                _target(A, d, a, h, spots[h])
                a[A_EFFORT.start + h] = 1.0
                near = float(np.linalg.norm(d.site_xpos[A.site["hand_" + "lr"[h]]] - pp.menu_spots(env)[pair[h]]))
                g = A.grips[h]
                if g.active and g.body in env.opp.body_ids and pp.classify(env, h, ("body", int(g.body))) != cls:
                    g.reset()           # (a hold on the wrong class: let go)
                touching = pp.classify(env, h, on_now[h]) == cls      # (on the class anywhere: the belt's front, ...)
                close = plan != "hook" and (near < GRIP_NEAR or touching or g.active)
                a[A_GRIP.start + h] = 1.0 if close else -1.0
            if t_placed is None and walk:   # walking in on the scripted gait (the policy's feet back off in pull_still)
                a[A_GAIT.start:A_GAIT.start + 3] = (float(np.clip(2.0 * (_gap(env) - CLOSE[plan]), -0.5, 1.0)), 0.0, 0.0)
                a[A_TARGETS.start + 6:A_TARGETS.start + 12] = 0.0
        env.step(a)
        F, on = pp.hand_forces(env)
        c = [pp.classify(env, h, on[h]) for h in (0, 1)]
        for k in c:
            classes[k] += 0.5 * env.dt
        if a_down is None and _down(env, 0):
            a_down = round(env.t - t0, 2)
        if b_down is None and _down(env, 1):
            b_down = round(env.t - t0, 2)
        want = cls if cls is not None else None
        both = want is not None and c[0] == want and c[1] == want
        if cls is not None and t_placed is None and (a_down is not None or b_down is not None):
            break                       # (someone went down while reaching: not placed, no miss)
        if cls is not None and t_placed is None:
            t_on = (t_on if t_on is not None else env.t) if both else None
            if t_on is not None and env.t >= t_on + PLACED_S:
                t_placed = env.t
                head0 = d.site_xpos[A.site["head"]].copy()
                miss = None
            if t_placed is None and env.t > t0 + reach_s - env.dt * 1.5:
                miss = [round(float(np.linalg.norm(d.site_xpos[A.site["hand_" + "lr"[h]]] - pp.menu_spots(env)[pair[h]])), 2)
                        for h in range(2)]
            continue
        # the hold (own: from the moment, judged on wherever its hands are)
        if env.t > (t_placed or t0) + a_hold:
            continue                    # (the watch after the hold: only falls)
        if cls is None:
            ok = [k in pp.AIMED for k in c]
        else:
            ok = [k == cls for k in c]
        if all(ok):
            on_both += env.dt
            run += env.dt
            best_run = max(best_run, run)
        else:
            run = 0.0
        if any(ok):
            on_any += env.dt
        p = pp.pull_of(F, pp.fwd(env), 1.0)
        pulls.append(float(sum(p[h] for h in range(2) if ok[h])) if a_down is None else 0.0)
    P = np.array(pulls) if pulls else np.zeros(1)
    w = min(len(P), max(1, int(round(0.3 / env.dt))))
    best = float(np.convolve(P, np.ones(w) / w, "valid").max())
    tot = sum(classes.values()) or 1.0
    return {"plan": plan, "placed": cls is None or t_placed is not None,
            "t_place": None if t_placed is None or cls is None else round(t_placed - t0, 2), "miss": miss,
            "on_both": round(on_both, 2), "on_any": round(on_any, 2), "run": round(best_run, 2),
            "pull_mean": round(float(P.mean()), 1), "pull_best": round(best, 1),
            "pull_mean_w": round(float(P.mean()) / w_a, 3), "pull_best_w": round(best / w_a, 3),
            "a_down": a_down, "b_down": b_down, "a_weight": round(w_a, 0),
            "classes": {k: round(v / tot, 3) for k, v in classes.items() if v > 0}}


def _body(job):
    b, name, hz, wz, model, n, wrestler, types, postures, plans, gap_at, a_hold, reach_s, rec_n, out, walk = job
    sys.path[:0] = [os.path.join(ROOT, "scripts"), ROOT]
    import sumo  # noqa: F401
    import torch
    torch.set_num_threads(1)
    import ladder
    from sumo import roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    from sumo.replay import export_replay
    ladder.WRESTLER = wrestler
    pol = FrozenPolicy(model)
    env = SumoEnv("drills_advanced", athletes=[roster.resolve_athlete(wrestler)], record=rec_n > 0)
    tags = roster.load_tags()
    rest = env.athletes[1:]
    rows = []
    for typ in types:
        for posture in postures:
            for i, seed in enumerate(ladder.eval_seeds(n, b)):
                real, shown = roster.random_mods(np.random.default_rng(seed), 1.0, tags, hz, wz)
                env.set_athletes([roster.size_athlete(hz, wz, real, name)] + rest, shown={0: shown})
                env.record = rec_n > 0 and i < rec_n
                for x in env.stages:     # (set_athletes rebuilds the stages: set them each time)
                    x.judging = True
                st = env.stage
                st.force_helped = False
                st.force_type = typ
                st.pull_posture, st._pull_posture = True, posture
                env.reset(seed=seed)
                if hasattr(st, "_helped"):
                    st._helped = False
                env.play_on = True
                snap, why = _moment(env, pol, gap_at)
                base = {"body": name, "type": typ, "posture": posture, "seed": int(seed)}
                if snap is None:
                    rows.append(base | {"err": why})
                    continue
                for plan in plans:
                    env.restore(snap)
                    env.play_on = True
                    r = base | _play(env, pol, plan, a_hold, reach_s, walk)
                    rows.append(r)
                    if env.record:
                        env.end_recording()
                        tag = "firm" if _firm(r, 0.7, 0.25) else ("placed" if r["placed"] else "missed")
                        note = (f"{posture} / {plan}: placed {r['t_place']} s, both on {r['on_both']} s (run {r['run']}), "
                                f"pull mean {r['pull_mean']:.0f} N best {r['pull_best']:.0f} N, A down {r['a_down']}, "
                                f"B down {r['b_down']}")
                        os.makedirs(os.path.join(out, "replays"), exist_ok=True)
                        export_replay(env, env.frames, os.path.join(
                            out, "replays", f"{posture}_{plan}_{name}_{typ}_{seed}_{tag}.json"),
                            {"note": note, "success": tag == "firm"})
    return rows


def _firm(r, firm_s, firm_w) -> bool:
    return bool(r.get("placed") and r["run"] >= firm_s and r["pull_mean_w"] >= firm_w and r["a_down"] is None)


def _line(rows, firm_s, firm_w):
    ok = [r for r in rows if "err" not in r]
    if not ok:
        return "no moments"
    pl = [r for r in ok if r["placed"]]
    med = lambda k, rs: float(np.median([r[k] for r in rs])) if rs else float("nan")
    tp = [r["t_place"] for r in pl if r["t_place"] is not None]
    ms = [max(r["miss"]) for r in ok if r.get("miss")]
    return (f"n {len(ok):3d}  placed {len(pl):3d} ({np.median(tp) if tp else float('nan'):.2f} s; missed by p50 "
            f"{np.median(ms) if ms else float('nan'):.2f} m)  "
            f"both on p50 {med('on_both', pl):.2f} s, run {med('run', pl):.2f}  "
            f"pull mean p50 {med('pull_mean', pl):4.0f} N ({med('pull_mean_w', pl):.2f} w), best {med('pull_best', pl):4.0f}  "
            f"A down {sum(r['a_down'] is not None for r in ok):3d}  B down {sum(r['b_down'] is not None for r in ok):3d} "
            f"(lost reaching {sum(not r['placed'] and (r['a_down'] is not None or r['b_down'] is not None) for r in ok)})  "
            f"FIRM {sum(_firm(r, firm_s, firm_w) for r in ok):3d}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n", type=int, default=3, help="seeds per eval body, type and posture")
    ap.add_argument("--types", default="pull,pull_still")
    ap.add_argument("--postures", default=",".join(POSTURES))
    ap.add_argument("--plans", default=",".join(PLANS))
    ap.add_argument("--walk", action="store_true",
                    help="while reaching, A walks in on the scripted gait (feet offsets zeroed, walk command to CLOSE): "
                         "tipped A over backwards under the pull_still policy's lean-back (2026-12-30)")
    ap.add_argument("--gap", type=float, default=0.8, help="m pelvis to pelvis: A in reach")
    ap.add_argument("--hold", type=float, default=1.5, help="s the hold is watched (the test pull)")
    ap.add_argument("--reach", type=float, default=2.0, help="s a plan gets to place both hands")
    ap.add_argument("--firm-s", type=float, default=0.7)
    ap.add_argument("--firm-w", type=float, default=0.25)
    ap.add_argument("--model", default=os.path.join(ROOT, "runs", "probe", "pull_yank", "policy_1229", "latest.zip"))
    ap.add_argument("--wrestler", default=os.environ.get("SUMO_WRESTLER") or "median")
    ap.add_argument("--procs", type=int, default=5)
    ap.add_argument("--record", type=int, default=0, help="seeds per body whose plays are written as replays")
    ap.add_argument("--out", default=os.path.join(ROOT, "runs", "reach_lab", "base"))
    a = ap.parse_args()
    sys.path.insert(0, ROOT)
    import sumo  # noqa: F401
    from sumo import roster
    import multiprocessing as mp
    os.makedirs(a.out, exist_ok=True)
    types, postures, plans = a.types.split(","), a.postures.split(","), a.plans.split(",")
    jobs = [(b, name, hz, wz, a.model, a.n, a.wrestler, types, postures, plans, a.gap, a.hold, a.reach, a.record, a.out, a.walk)
            for b, (name, hz, wz) in enumerate(roster.eval_bodies(1.0))]
    t0 = time.time()
    with mp.get_context("spawn").Pool(min(a.procs, len(jobs)), maxtasksperchild=1) as pool:
        rows = [r for part in pool.map(_body, jobs) for r in part]
    log = open(os.path.join(a.out, "log.txt"), "a")

    def say(s):
        print(s, flush=True)
        log.write(s + "\n")

    say(f"--- {time.strftime('%Y-%m-%d %H:%M')}  model {a.model}, n {a.n}, gap {a.gap}, hold {a.hold}, reach {a.reach}, "
        f"FIRM: run >= {a.firm_s} s, mean pull >= {a.firm_w} A-weights, A up  ({time.time() - t0:.0f} s)")
    errs = [r for r in rows if "err" in r]
    if errs:
        say(f"moments missed: {len(errs)} ({', '.join(sorted(set(r['err'] for r in errs)))})")
    for posture in postures:
        say(f"{posture}:")
        for plan in plans:
            say(f"  {plan:10s} " + _line([r for r in rows if r["posture"] == posture and r.get("plan") == plan],
                                        a.firm_s, a.firm_w))
    say("by body (all postures):")
    for name in sorted({r["body"] for r in rows}):
        say(f"  {name}: " + "  ".join(
            f"{plan} {sum(_firm(r, a.firm_s, a.firm_w) for r in rows if r['body'] == name and r.get('plan') == plan)}"
            f"/{sum(1 for r in rows if r['body'] == name and r.get('plan') == plan)}" for plan in plans))
    own = [r for r in rows if r.get("plan") == "own"]
    if own:
        tot = {}
        for r in own:
            for k, v in r["classes"].items():
                tot[k] = tot.get(k, 0.0) + v
        s = sum(tot.values()) or 1.0
        say("own: hand time by class " + ", ".join(f"{k} {v / s:.2f}" for k, v in sorted(tot.items(), key=lambda kv: -kv[1])))
    with open(os.path.join(a.out, "result.json"), "w") as f:
        json.dump({"args": vars(a), "rows": rows}, f, indent=1)
    say(f"-> {os.path.relpath(a.out, ROOT)}")


if __name__ == "__main__":
    main()
