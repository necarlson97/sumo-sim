"""How much do the policies lean on their knee and elbow stops? (locked joints)

Runs a policy's episodes in several stages (wrestler A, the gate's dials: the stage's
defaults, the run's own body) and watches the joint-limit constraint rows of A's knees
and elbows every physics substep, the way sumo/injuries.py JointLoads does. Per stage
and joint kind (both sides pooled), per control step:

  near3 / near8   share of steps within 3 / 8 degrees of straight (the stop at 0)
  stop            share of steps the limit constraint pushes back (the joint is on its stop)
  tau             mean limit torque while on the stop (N m), split into
  own / out       the part balancing the joint's own motor driving into the stop vs the
                  load from outside (body weight, momentum, the opponent: what a locked
                  joint carries instead of muscle)
  p95             95th percentile of the limit torque over the steps on the stop
Knees also: the same three shares while that leg is loaded (stance: its foot's floor
force over 20% of body weight), and at touchdown (the foot going from under 5% to over
5% of body weight): the knee's angle then, the share landing within 3 / 8 degrees of
straight, and the peak outside limit torque over the next 0.1 s.
Then what sumo/human.py's "locks" cost (`lock_units`) would charge a step on average at its
goal weights, and the share of steps it charges anything; and how far the hands are asked past
the arm's reach (Wrestler.overreach), where the IK holds the arm straight whatever the action does.

  .venv\\Scripts\\python.exe scripts\\lock_check.py [--model Z | --model zero] [--stages a,b] [--n 6] [--seed 1000]
      [--wrestler median] [--procs 6] [--json OUT]

Stages run in parallel processes (below-normal priority, beside training).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

DEFAULT_STAGES = ("stand_perturbed,walk_perturbed,crouch_walk,run,recover,shikiri_rise,"
                  "goto_opponent,drills_simple,drills_advanced")
KINDS = ("knee", "elbow")


def run_stage(stage: str, model: str, n: int, seed: int, wrestler: str) -> dict:
    from live import lower_priority
    lower_priority()
    import torch
    torch.set_num_threads(1)
    import mujoco
    import numpy as np
    os.environ["SUMO_WRESTLER"] = wrestler
    import ladder
    ladder.WRESTLER = wrestler
    from sumo import human as _human, roster
    from sumo.env import SumoEnv
    from sumo.injuries import JointLoads
    from sumo.opponent import FrozenPolicy
    _human.use_state(wrestler)

    rung = ladder.BY_STAGE.get(stage, {})
    kw = {}
    if rung.get("opponent"):
        opp = ladder.best_of(rung["opponent"])
        if opp:
            kw["opponent_path"] = opp
    env = SumoEnv(stage, stage_kwargs=kw, athletes=[roster.resolve_athlete(wrestler)])
    env.track_joints = True
    env.set_body_difficulty(0.0)
    if model == "zero":           # the gait and the default targets alone
        policy = lambda obs: np.zeros(env.action_space.shape, np.float32)   # noqa: E731
    else:
        policy = FrozenPolicy(model)

    m = env.model
    w = env.wrestlers[0]
    jids = {k: [m.joint(w.p + f"{k}_{s}").id for s in "lr"] for k in KINDS}
    jkind = {j: (k, si) for k in KINDS for si, j in enumerate(jids[k])}
    dof = {j: int(m.jnt_dofadr[j]) for j in jkind}
    qadr = {j: int(m.jnt_qposadr[j]) for j in jkind}
    lo = {j: float(m.jnt_range[j, 0]) for j in jkind}
    foot_body = [m.body(w.p + f"foot_{s}").id for s in "lr"]
    own_bodies = set(w.body_ids) if hasattr(w, "body_ids") else set()
    weight = float(sum(m.body_mass[b] for b in own_bodies)) * 9.81 if own_bodies else None

    acc = {}          # joint id -> [sum f*h, sum own*h, sum out*h]
    clock = [0.0]

    def substep(self, d, h, _orig=JointLoads.substep):
        _orig(self, d, h)
        clock[0] += h
        nefc = d.nefc
        if nefc == 0:
            return
        rows = np.flatnonzero(d.efc_type[:nefc] == mujoco.mjtConstraint.mjCNSTR_LIMIT_JOINT)
        for r in rows:
            j = int(d.efc_id[r])
            if j not in jkind:
                continue
            f = float(d.efc_force[r])
            if f <= 0.0:
                continue
            q = float(d.qpos[qadr[j]])
            if q > lo[j] + 1.3:                              # the straight stop (0) only, not the folded one
                continue
            own = min(f, max(0.0, -float(d.qfrc_actuator[dof[j]])))
            a = acc.setdefault(j, [0.0, 0.0, 0.0])
            a[0] += f * h
            a[1] += own * h
            a[2] += (f - own) * h
    JointLoads.substep = substep

    fz = np.zeros(6)

    def overreach_now():
        """Wrestler.plan's overreach, worked out here when the cost is off (H under the locks window)."""
        ik = w._ik
        S, E = ik.xanchor[w.arm_jid[:, 0]], ik.xanchor[w.arm_jid[:, 1]]
        H = ik.site_xpos[[w.site["hand_l"], w.site["hand_r"]]]
        L = np.linalg.norm(E - S, axis=1) + np.linalg.norm(H - E, axis=1)
        return np.maximum(np.linalg.norm(w.targets_cmd[:2] - S, axis=1) - L, 0.0)

    def foot_loads(d):
        out = [0.0, 0.0]
        for c_i in range(d.ncon):
            c = d.contact[c_i]
            b1, b2 = int(m.geom_bodyid[c.geom1]), int(m.geom_bodyid[c.geom2])
            for k, fb in enumerate(foot_body):
                if fb in (b1, b2):
                    other = b2 if b1 == fb else b1
                    if other in own_bodies:
                        continue
                    if m.body_rootid[other] != 0:      # the floor and the dohyo only, not the opponent
                        continue
                    mujoco.mj_contactForce(m, d, c_i, fz)
                    out[k] += abs(float(fz[0]))
        return out

    # per kind: list of per-step rows (angle deg, tau, own, out, loaded)
    steps = {k: [] for k in KINDS}
    touch = []        # (knee deg at touchdown, peak outside torque over the next 0.1 s)
    pending = []      # [joint, steps left, peak]
    reach = []        # each step's asked overreach (m), both hands (Wrestler.overreach, measured below if off)
    n_steps = 0
    for e in range(n):
        obs, _ = env.reset(seed=seed + e)
        if weight is None:
            own_bodies = set(range(m.nbody))
        prev_load = foot_loads(env.data)
        pending.clear()
        while True:
            acc.clear()
            clock[0] = 0.0
            obs, r, term, trunc, info = env.step(env.drive(0, policy, obs))
            n_steps += 1
            d = env.data
            reach.append(w.overreach.copy() if w.hb is not None and w.hb.lock_reach_w > 0.0 else overreach_now())
            T = max(clock[0], 1e-9)
            loads = foot_loads(d)
            W = weight or 1.0
            for k in KINDS:
                for si, j in enumerate(jids[k]):
                    a = acc.get(j, [0.0, 0.0, 0.0])
                    ang = float(np.degrees(d.qpos[qadr[j]] - lo[j]))
                    loaded = (loads[si] > 0.2 * W) if k == "knee" else False
                    steps[k].append((ang, a[0] / T, a[1] / T, a[2] / T, loaded))
            for p in pending:
                a = acc.get(p[0], [0.0, 0.0, 0.0])
                p[2] = max(p[2], a[2] / T)
                p[1] -= 1
            for p in [p for p in pending if p[1] <= 0]:
                touch.append((p[3], p[2]))
                pending.remove(p)
            for si, j in enumerate(jids["knee"]):
                if prev_load[si] < 0.05 * W <= loads[si]:
                    a = acc.get(j, [0.0, 0.0, 0.0])
                    pending.append([j, 5, a[2] / T, float(np.degrees(d.qpos[qadr[j]] - lo[j]))])
            prev_load = loads
            if term or trunc:
                break
        for p in pending:
            touch.append((p[3], p[2]))

    out = {"stage": stage, "steps": n_steps, "episodes": n, "weight_N": round(weight or 0.0)}
    from sumo import human        # what the "locks" cost charges at its goal weights (rows: l, r per step)
    kt = np.array([r[1] for r in steps["knee"]]).reshape(-1, 2)
    ea = np.radians(np.array([r[0] for r in steps["elbow"]])).reshape(-1, 2)
    ku = np.array([human.lock_units(a, [1.0, 1.0], w.mass_scale)[0] for a in kt])
    eu = np.array([human.lock_units([0.0, 0.0], a, w.mass_scale)[1] for a in ea])
    out["cost"] = {"knee": float(ku.mean()) * human.LOCK_KNEE_GOAL, "elbow": float(eu.mean()) * human.LOCK_ELBOW_GOAL,
                   "knee_on": float(np.mean(ku > 0)), "elbow_on": float(np.mean(eu > 0)),
                   "knee_max": float(ku.max(initial=0.0)) * human.LOCK_KNEE_GOAL}
    ra = np.array(reach).reshape(-1)
    out["reach"] = {"past": float(np.mean(ra > 0)), "median_cm": float(np.median(ra) * 100),
                    "p90_cm": float(np.percentile(ra, 90) * 100),
                    "cost": float(np.mean(ra)) * 2 / human.LOCK_REACH * human.LOCK_REACH_GOAL}
    for k in KINDS:
        s = np.array([r[:4] for r in steps[k]]) if steps[k] else np.zeros((0, 4))
        loaded = np.array([r[4] for r in steps[k]], bool)
        on = s[:, 1] > 0.0

        def shares(mask):
            if not mask.any():
                return None
            ss, oo = s[mask], on[mask]
            return {"near3": float(np.mean(ss[:, 0] < 3.0)), "near8": float(np.mean(ss[:, 0] < 8.0)),
                    "stop": float(np.mean(oo))}
        row = {"all": shares(np.ones(len(s), bool))}
        if on.any():
            row.update(tau=float(s[on, 1].mean()), own=float(s[on, 2].mean()), out=float(s[on, 3].mean()),
                       p95=float(np.percentile(s[on, 1], 95)), angle_med=float(np.median(s[:, 0])))
        else:
            row.update(angle_med=float(np.median(s[:, 0])) if len(s) else None)
        if k == "knee":
            row["stance"] = shares(loaded)
            row["stance_share"] = float(loaded.mean()) if len(loaded) else 0.0
            if touch:
                t = np.array(touch)
                row["touch"] = {"n": len(t), "angle_med": float(np.median(t[:, 0])),
                                "near3": float(np.mean(t[:, 0] < 3.0)), "near8": float(np.mean(t[:, 0] < 8.0)),
                                "out_peak_mean": float(t[:, 1].mean()), "out_peak_p95": float(np.percentile(t[:, 1], 95))}
        out[k] = row
    return out


def fmt(r: dict) -> str:
    lines = [f"{r['stage']}  ({r['episodes']} episodes, {r['steps']} steps, body weight {r['weight_N']} N)"]
    for k in KINDS:
        x = r[k]
        a = x["all"]
        s = f"  {k:5s} all     near3 {a['near3']:.2f}  near8 {a['near8']:.2f}  stop {a['stop']:.2f}  median {x['angle_med']:.0f} deg"
        if "tau" in x:
            s += f"  | on stop: tau {x['tau']:.0f} N m (own {x['own']:.0f}, out {x['out']:.0f}), p95 {x['p95']:.0f}"
        lines.append(s)
        if k == "knee":
            st = x.get("stance")
            if st:
                lines.append(f"        stance  near3 {st['near3']:.2f}  near8 {st['near8']:.2f}  stop {st['stop']:.2f}"
                             f"  (loaded {x['stance_share']:.2f} of leg-steps)")
            t = x.get("touch")
            if t:
                lines.append(f"        touchdown n {t['n']}  median {t['angle_med']:.0f} deg  near3 {t['near3']:.2f}"
                             f"  near8 {t['near8']:.2f}  outside limit torque next 0.1 s: mean {t['out_peak_mean']:.0f},"
                             f" p95 {t['out_peak_p95']:.0f} N m")
    c = r.get("cost")
    if c:
        lines.append(f"  locks cost at its goal: knees {c['knee']:.4f} a step (charged {c['knee_on']:.2f} of steps, "
                     f"max {c['knee_max']:.3f}), elbows {c['elbow']:.4f} a step (charged {c['elbow_on']:.2f})")
    x = r.get("reach")
    if x:
        lines.append(f"  hands asked past reach {x['past']:.2f} of hand-steps, median {x['median_cm']:.0f} cm, p90 "
                     f"{x['p90_cm']:.0f} cm; reach cost at its goal {x['cost']:.4f} a step")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default=os.path.join(ROOT, "runs", "_live", "median_rise", "latest.zip"))
    ap.add_argument("--stages", default=DEFAULT_STAGES)
    ap.add_argument("--n", type=int, default=6)
    ap.add_argument("--seed", type=int, default=1000)
    ap.add_argument("--wrestler", default="median")
    ap.add_argument("--procs", type=int, default=6)
    ap.add_argument("--json", default=None)
    args = ap.parse_args()
    import sumo  # noqa: F401  (full speed: off the E-cores)
    stages = [s for s in args.stages.split(",") if s]
    model = args.model if args.model == "zero" else os.path.abspath(args.model)
    print(f"{os.path.relpath(model, ROOT) if model != 'zero' else 'zero action'}  wrestler {args.wrestler}  {args.n} episodes a stage", flush=True)
    results = []
    with ProcessPoolExecutor(max_workers=min(args.procs, len(stages))) as ex:
        futs = {ex.submit(run_stage, s, model, args.n, args.seed, args.wrestler): s for s in stages}
        for f in futs:
            try:
                r = f.result()
            except Exception as e:            # one stage's setup failing shouldn't lose the rest
                print(f"{futs[f]}: failed: {e!r}", flush=True)
                continue
            results.append(r)
            print(fmt(r), flush=True)
    if args.json:
        with open(args.json, "w") as f:
            json.dump(results, f, indent=1)


if __name__ == "__main__":
    main()
