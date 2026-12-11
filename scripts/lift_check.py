"""How hard does the policy lift? drills_advanced lift episodes, measured step by step.

  .venv\\Scripts\\python.exe scripts\\lift_check.py --n 24 --helped on  [--model Z] [--seed 7000] [--out DIR]
  .venv\\Scripts\\python.exe scripts\\lift_check.py --n 24 --helped off --unassisted
  ... --stage-set lift_brace=2   tries another stage setting for the probe (repeatable)

Episodes run as probe.py runs them (the ladder's dials and lift's own difficulty; --unassisted the
gate's), forced to the lift type. Per episode, over the steps both of my hands hold their mawashi
("held"), as shares of B's weight unless said:
  pull     my grips' own net upward pull on B (no assist)
  assist   the stage's lift assist (DrillsAll.perturb), and `gate` the share of it let through
  v_in     my centre of mass's speed toward theirs, m/s
  take     my feet's ground force beyond my own weight (what of B's weight came onto my feet)
  2feet    share of held steps with both my feet bearing over 10% of my weight
  carried  (peak) strategies' Newton measure; share (peak) the honest `lift_share` lift now pays on
  lean     mean share of my weight on them (`lift_lean`), lean_c its cost summed (LIFT_LEAN)
  B_up / B_air  their centre of mass's highest rise over its start while I held them (m), and s with no foot
           on the clay (one physics substep's contacts per step), held
  sink_s / legs_s  strategies' lift form (LIFT_SINK, LIFT_LEGS); rise: my pelvis's biggest rise off its low, m
  pay_old / pay_new  lift's carried pay summed over the episode (LIFT_CARRY x rescaled share x held, before
           style), and drop_old: the old pay earned while B's centre of mass dropped faster than 0.1 m/s
Writes <out>/lift_check.json (every episode's row) and the replays.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default=None, help="policy zip (default: the ladder's drills_advanced latest)")
    ap.add_argument("--n", type=int, default=24)
    ap.add_argument("--seed", type=int, default=7000)
    ap.add_argument("--helped", choices=["on", "off"], default=None)
    ap.add_argument("--unassisted", action="store_true")
    ap.add_argument("--out", default=None)
    ap.add_argument("--stage-set", action="append", default=[], metavar="ATTR=V",
                    help="set a stage attribute (float) for the probe, e.g. lift_brace=2")
    args = ap.parse_args()

    from sumo.full_speed import lower_priority
    lower_priority()
    import torch
    torch.set_num_threads(1)
    import numpy as np
    from sumo import difficulty as difficulty_mod
    from sumo import roster, run_dirs, strategies as st
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    from sumo.replay import export_replay
    import ladder
    from sumo.runs import parse_run

    stage = "drills_advanced"
    run = "median_drills_advanced"
    zp = os.path.abspath(args.model) if args.model else os.path.join(run_dirs.path(run), "latest.zip")
    wrestler, _ = parse_run(run)
    if wrestler:
        os.environ["SUMO_WRESTLER"] = wrestler
    ladder.WRESTLER = wrestler
    rung = ladder.BY_STAGE.get(stage, {})
    env = SumoEnv(stage, record=True, athletes=[roster.resolve_athlete(wrestler)] if wrestler else None)
    policy = FrozenPolicy(zp)
    env.set_body_difficulty(ladder.body_difficulty(rung))
    if not args.unassisted:
        d = {k: v for k, v in ladder.dials(rung).items() if k != "body"}
        env.set_dials(difficulty_mod.dial_values(d, ladder.rung_difficulty(rung)))
        per = (difficulty_mod.load(ladder.run_dir(stage)) or {}).get("types")
        env.set_type_dials({t: dict(e.get("values", {})) for t, e in per.items()} if per else None)
        try:
            from sumo.train_info import _num_timesteps
            with open(os.path.join(os.path.dirname(zp), "rung_start.txt")) as f:
                env.set_progress(max(0, _num_timesteps(zp) - int(f.read().strip())))
        except (OSError, TypeError, ValueError):
            pass
    env.stage.set_goal("lift")
    for kv in args.stage_set:
        k, v = kv.split("=", 1)
        setattr(env.stage, k, float(v))
    if args.helped is not None:
        env.stage.force_helped = args.helped == "on"
    out = args.out or os.path.join(ROOT, "runs", "probe", f"lift_check_{args.helped or 'mix'}")
    os.makedirs(out, exist_ok=True)
    print(f"{os.path.relpath(zp, ROOT)}  lift  helped {args.helped or 'drawn'}  -> {os.path.relpath(out, ROOT)}", flush=True)

    rows = []
    hdr = ("seed", "help", "adv", "end", "t", "held_s", "pull", "assist", "gate", "v_in", "take", "2feet",
           "carried", "share", "pay_old", "pay_new", "drop_old", "lean", "lean_c", "sink_s", "legs_s", "rise", "B_up", "B_air")
    print(" ".join(f"{h:>8s}" for h in hdr), flush=True)
    for i in range(args.n):
        seed = args.seed + i
        obs, _ = env.reset(seed=seed)
        if args.helped is not None:
            env.stage._helped = args.helped == "on"
        A, B, d, m = env.me, env.opp, env.data, env.model
        mA = float(sum(m.body_mass[b] for b in A.body_ids))
        wB = float(sum(m.body_mass[b] for b in B.body_ids)) * 9.81
        wA = mA * 9.81
        a_feet = [{int(A.foot_geoms[0])}, {int(A.foot_geoms[1])}]
        acc = {k: [] for k in ("pull", "assist", "gate", "v_in", "take", "two")}
        pay_old = pay_new = drop_old = lean_cost = 0.0
        values = [policy.value(obs)]
        prev_vz = None
        z0 = float(d.xpos[A.b["pelvis"]][2])
        zlo = z0
        rise_max = 0.0
        b_geoms = set(np.asarray(B.geoms).tolist())
        bz0 = float(d.subtree_com[B.b["pelvis"]][2])
        b_up, b_air = 0.0, 0.0
        while True:
            obs, r, term, trunc, info = env.step(env.drive(0, policy, obs))
            values.append(policy.value(obs))
            tr = env.stage.tracker
            belt = [g.active and g.body in B.body_ids and m.geom_bodyid[B.mawashi_geom] == g.body for g in A.grips]
            held = any(belt)
            lean_cost += st.LIFT_LEAN * max(0.0, tr.lift_lean - st.LIFT_FLOOR) / (1 - st.LIFT_FLOOR)
            if held:
                pay_old += st.LIFT_CARRY * max(0.0, tr.carried - st.LIFT_FLOOR) / (1 - st.LIFT_FLOOR)
                pay_new += st.LIFT_CARRY * max(0.0, tr.lift_share - st.LIFT_FLOOR) / (1 - st.LIFT_FLOOR)
                vz = float(d.subtree_linvel[B.b["pelvis"]][2])
                if vz < -0.1:
                    drop_old += st.LIFT_CARRY * max(0.0, tr.carried - st.LIFT_FLOOR) / (1 - st.LIFT_FLOOR)
            if all(belt):
                pull = -sum(float(g.force[2]) for g in A.grips if g.active and g.body in B.body_ids)
                u = (d.subtree_com[B.b["pelvis"]] - d.subtree_com[A.b["pelvis"]])[:2]
                u = u / max(float(np.linalg.norm(u)), 1e-6)
                vz_a = float(d.subtree_linvel[A.b["pelvis"]][2])
                az_a = 0.0 if prev_vz is None else (vz_a - prev_vz) / env.dt
                feet = [st.ground_force(env, s) for s in a_feet]
                ground = st.ground_force(env, set(np.asarray(A.geoms).tolist()))
                acc["pull"].append(pull / wB)
                acc["assist"].append(float(getattr(env.stage, "_assist_now", 0.0)) / wB)
                acc["gate"].append(env.stage._gate(env) if getattr(env.stage, "_assist_k", 0.0) > 0 else 0.0)
                acc["v_in"].append(float(d.subtree_linvel[A.b["pelvis"]][:2] @ u))
                acc["take"].append((ground - wA - mA * az_a) / wB)
                acc["two"].append(float(min(feet) > 0.1 * wA))
            prev_vz = float(d.subtree_linvel[A.b["pelvis"]][2])
            z = float(d.xpos[A.b["pelvis"]][2])
            zlo = min(zlo, z)
            rise_max = max(rise_max, z - zlo)
            if held:
                b_up = max(b_up, float(d.subtree_com[B.b["pelvis"]][2]) - bz0)
                if st.ground_force(env, b_geoms) <= 0.0:
                    b_air += env.dt
            if term or trunc:
                break
        mean = {k: (float(np.mean(v)) if v else float("nan")) for k, v in acc.items()}
        end = info.get("kimarite") or ("A_lost" if info.get("loss") else ("time" if trunc else "ended"))
        success = difficulty_mod.episode_success(stage, term, trunc, info)
        row = dict(seed=seed, helped=bool(env.stage._helped), advancing=bool(info.get("advancing")), end=end,
                   success=bool(success), t=round(env.t, 2), held_s=round(len(acc["pull"]) * env.dt, 2),
                   **{k: round(v, 3) for k, v in mean.items()},
                   carried_peak=info.get("carried_peak"), share_peak=info.get("lift_share_peak"),
                   pay_old=round(pay_old, 1), pay_new=round(pay_new, 1), drop_old=round(drop_old, 1),
                   lean=info.get("lift_lean"), lean_cost=round(lean_cost, 1),
                   sink_s=info.get("lift_sink_s"), legs_s=info.get("lift_legs_s"),
                   sink_m=round(z0 - zlo, 3), rise_m=round(rise_max, 3), b_up=round(b_up, 3), b_air=round(b_air, 2))
        rows.append(row)
        name = f"lift_{i:02d}_{'pass' if success else 'fail'}_{end}.json"
        export_replay(env, env.frames, os.path.join(out, name),
                      {"stage": stage, "model": os.path.relpath(zp, ROOT), "seed": seed, "success": bool(success),
                       "goal_shown": "lift", "note": f"lift{' helped' if row['helped'] else ''} seed {seed}: {end}"},
                      values=values)
        vals = (seed, int(row["helped"]), int(row["advancing"]), end[:8], row["t"], row["held_s"], mean["pull"],
                mean["assist"], mean["gate"], mean["v_in"], mean["take"], mean["two"], row["carried_peak"],
                row["share_peak"], row["pay_old"], row["pay_new"], row["drop_old"], row["lean"], row["lean_cost"],
                row["sink_s"], row["legs_s"], row["rise_m"], row["b_up"], row["b_air"])
        print(" ".join(f"{v:8.2f}" if isinstance(v, float) else f"{v!s:>8s}" for v in vals), flush=True)
    with open(os.path.join(out, "lift_check.json"), "w") as f:
        json.dump(rows, f, indent=1)
    n = len(rows)
    print(f"{sum(r['success'] for r in rows)} wins, {sum(r['end'] == 'A_lost' for r in rows)} A lost, of {n}; "
          f"pay old {sum(r['pay_old'] for r in rows):.0f} new {sum(r['pay_new'] for r in rows):.0f}, "
          f"old while B dropped {sum(r['drop_old'] for r in rows):.0f}, lean cost {sum(r['lean_cost'] for r in rows):.0f}")


if __name__ == "__main__":
    main()
