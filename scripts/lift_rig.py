r"""Can the body lift B the way drills_advanced's lift script asks? The script alone, no policy.

  .venv\Scripts\python.exe scripts\lift_rig.py [--seeds 7000,7001] [--mode pure|policy] [--stage-set ATTR=V ...]
                                                  [--every 4] [--tune past|human]

A helped lift episode (close start, sticky belt, assist and brace as the rung's dials have them) with
DrillsAll.lift_script on. Until both my hands hold their mawashi the frozen policy drives (it closes on
the belt in ~0.2 s); from then `--mode pure` drives with a zero action under the script (the shared
crouch posture at the script's hip height, every other target neutral), `policy` keeps the policy under
it. Per sampled step: the script's clock, asked vs reached hip height (x standing), their pelvis and
centre of mass height (m, from the start of the script), the raw carried share, the assist (N), their
trunk's fold (deg from upright, pelvis to chest), and my joints' strain (mean torque / capacity this
step) at hips, knees, ankles, lower back, shoulders, elbows; past 0.95 the muscle binds.
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default=os.path.join(ROOT, "runs", "probe", "lift_check_snap3", "latest.zip"))
    ap.add_argument("--seeds", default="7000,7001,7002")
    ap.add_argument("--mode", choices=["pure", "policy"], default="pure")
    ap.add_argument("--stage-set", action="append", default=[], metavar="ATTR=V")
    ap.add_argument("--every", type=int, default=4)
    ap.add_argument("--until", type=float, default=2.5, help="s after the script starts")
    ap.add_argument("--quiet", action="store_true", help="only each seed's summary")
    ap.add_argument("--out", default=None, help="save each seed's replay here (replay grid: --dir=)")
    ap.add_argument("--grip-scale", type=float, default=None, help="my holds' strength x this (Wrestler.grip_scale)")
    ap.add_argument("--pin-feet", action="store_true", help="rig only: hold my feet where they were as the script started (a spring)")
    ap.add_argument("--pin-k", type=float, default=30000.0, help="--pin-feet's spring, N/m")
    ap.add_argument("--weld-feet", action="store_true",
                    help="rig only: weld my feet to the clay (position and angle) as the script starts: a MuJoCo constraint, no spring")
    ap.add_argument("--pin-rot", type=float, default=None, help="--pin-feet's turning spring, N m/rad (default pin-k / 100)")
    ap.add_argument("--fresh", action="store_true",
                    help="rig only: my body stamina held at 1 (impacts drain it; at 0.2 my muscles give 0.52 of their strength)")
    ap.add_argument("--b-open", action="store_true", help="rig only: their hands never grip (grip action -1)")
    ap.add_argument("--pair", default=None, help="LIFTER:LIFTED bodies (eval body names or pNN); default: the rung's random draw")
    ap.add_argument("--json", default=None, help="append each seed's classified summary (one JSON per line)")
    ap.add_argument("--phases", action="store_true", help="a line per pump phase (DrillsAll.lift_phase)")
    ap.add_argument("--label", default="", help="name for this variant in the replays' file names and notes")
    args = ap.parse_args()

    import json
    import numpy as np
    import sumo  # noqa: F401
    from sumo.full_speed import lower_priority
    lower_priority()
    from sumo import difficulty as difficulty_mod, roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    from sumo.wrestler import N_ACTIONS
    import ladder
    from sumo.runs import parse_run

    stage, run = "drills_advanced", "median_drills_advanced"
    wrestler, _ = parse_run(run)
    os.environ["SUMO_WRESTLER"] = wrestler
    ladder.WRESTLER = wrestler
    rung = ladder.BY_STAGE[stage]
    if args.weld_feet:            # two welds (my feet to the world), off until the script starts
        import sumo.env as env_mod
        _scene_xml = env_mod.scene_xml

        def scene_xml(*a, **k):
            xml = _scene_xml(*a, **k)
            welds = "".join(f'<weld name="rig_{f}" body1="a_{f}" active="false"/>' for f in ("foot_l", "foot_r"))
            i = xml.rindex("</mujoco>")
            return xml[:i] + f"<equality>{welds}</equality>" + xml[i:]
        env_mod.scene_xml = scene_xml
    if args.pair:                 # both bodies fixed: eval bodies by name or pNN (scripts/lift_lab.py body())
        from lift_lab import body as lab_body
        lifter, lifted = args.pair.split(":")
        env = SumoEnv(stage, record=bool(args.out), athletes=[lab_body(lifter), lab_body(lifted)])
    else:
        env = SumoEnv(stage, record=bool(args.out), athletes=[roster.resolve_athlete(wrestler)])
    pol = FrozenPolicy(args.model)
    env.set_body_difficulty(0.0 if args.pair else ladder.body_difficulty(rung))
    d0 = {k: v for k, v in ladder.dials(rung).items() if k != "body"}
    env.set_dials(difficulty_mod.dial_values(d0, ladder.rung_difficulty(rung)))
    per = (difficulty_mod.load(ladder.run_dir(stage)) or {}).get("types")
    env.set_type_dials({t: {k: v for k, v in e.get("values", {}).items() if not (args.pair and k == "body")}
                        for t, e in per.items()} if per else None)       # (--pair: no body draw per type)
    st = env.stage
    st.set_goal("lift")
    st.force_helped = True
    st.lift_script = 1.0
    for kv in args.stage_set:
        k, v = kv.split("=", 1)
        try:
            v = float(v)
        except ValueError:
            pass                  # (a string setting, e.g. lift_legs_from=start)
        setattr(st, k, v)
    names = env.me.muscles.names
    from sumo.strategies import ground_force
    acc = {"pull": 0.0, "feet": 0.0, "a_ground": 0.0, "n": 0}
    _perturb = st.perturb

    pin = {"at": None, "max": 0.0}

    def pin_feet(e):              # --pin-feet: my feet held where they were when the script started
        if st._lift_t0 is None:
            pin["at"] = None
            return
        d_ = e.data
        if pin["at"] is None:
            pin["at"] = {f: (d_.xpos[e.me.b[f]].copy(), d_.xquat[e.me.b[f]].copy()) for f in ("foot_l", "foot_r")}
        k, c, kr = args.pin_k, 2.0 * np.sqrt(args.pin_k * 3.0), (args.pin_rot if args.pin_rot is not None else args.pin_k / 100.0)
        cr = 2.0 * np.sqrt(kr * 0.05)      # critical-ish for a foot (~0.05 kg m2 about the ankle line)
        import mujoco
        for f, (p0, q0) in pin["at"].items():
            b = e.me.b[f]
            vel = np.zeros(6)
            mujoco.mj_objectVelocity(e.model, d_, mujoco.mjtObj.mjOBJ_BODY, b, vel, 0)
            off = p0 - d_.xpos[b]
            pin["max"] = max(pin["max"], float(np.linalg.norm(off)))
            dq = np.zeros(3)
            qi = np.zeros(4)
            mujoco.mju_negQuat(qi, d_.xquat[b])
            qe = np.zeros(4)
            mujoco.mju_mulQuat(qe, q0, qi)
            mujoco.mju_quat2Vel(dq, qe, 1.0)
            F = k * off - c * vel[3:]
            T = kr * dq - cr * vel[:3]
            mujoco.mj_applyFT(e.model, d_, F, T, d_.xpos[b].copy(), b, d_.qfrc_applied)

    def weld_feet(e):             # --weld-feet: on at the feet's pose as the script starts, off before it
        import mujoco
        m_, d_ = e.model, e.data
        ids = [mujoco.mj_name2id(m_, mujoco.mjtObj.mjOBJ_EQUALITY, f"rig_{f}") for f in ("foot_l", "foot_r")]
        if st._lift_t0 is None:
            pin["at"] = None
            d_.eq_active[ids] = 0
            return
        if pin["at"] is None:
            pin["at"] = {}
            for f, i in zip(("foot_l", "foot_r"), ids):
                b = e.me.b[f]
                p, q = d_.xpos[b].copy(), d_.xquat[b].copy()
                pin["at"][f] = (p, q)
                qc = np.zeros(4)
                mujoco.mju_negQuat(qc, q)
                m_.eq_data[i, 0:3] = p                     # anchor (body2 = the world's frame): where the foot is now
                m_.eq_data[i, 3:6] = 0.0                   # the point on the foot (its frame) held there: its origin
                m_.eq_data[i, 6:10] = qc                   # foot quat x this = the world's: the foot's angle now
                m_.eq_data[i, 10] = 1.0                    # torquescale
                d_.eq_active[i] = 1
        for f, (p0, _) in pin["at"].items():
            pin["max"] = max(pin["max"], float(np.linalg.norm(p0 - d_.xpos[e.me.b[f]])))

    def perturb(e, h):            # per physics substep: my holds' pull on them, their feet's load
        _perturb(e, h)
        if args.fresh:
            e.me.muscles.body_stamina = 1.0
        if args.weld_feet:
            weld_feet(e)
        elif args.pin_feet:
            pin_feet(e)
        acc["pull"] -= sum(float(g.force[2]) for g in e.me.grips if g.active and g.body in e.opp.body_ids)
        acc["feet"] += ground_force(e, set(np.asarray(e.opp.geoms).tolist()))
        acc["a_ground"] += ground_force(e, set(np.asarray(e.me.geoms).tolist()))
        acc["n"] += 1
    st.perturb = perturb
    if args.b_open:               # their hands stay open: their grips only muddy what my lift does
        from sumo.wrestler import A_GRIP
        _opp_action = st.opponent_action

        def opponent_action(e):
            a = np.array(_opp_action(e), dtype=np.float64, copy=True)
            a[A_GRIP] = -1.0
            return a
        st.opponent_action = opponent_action
    groups = {"hip": ["hip_flex"], "knee": ["knee"], "ankle": ["ankle_flex"], "back": ["lumbar_flex", "thoracic_flex"],
              "shoulder": ["shoulder_flex"], "elbow": ["elbow"]}
    idx = {g: [i for i, n in enumerate(names) if n in ns] for g, ns in groups.items()}
    for seed in [int(s) for s in args.seeds.split(",")]:
        obs, _ = env.reset(seed=seed)
        st._helped = True
        if args.grip_scale is not None:
            env.me.grip_scale = args.grip_scale
        A, B, d = env.me, env.opp, env.data
        stand = None
        z0 = None
        print(f"\nseed {seed}  B {B.body.mass:.0f} kg  A {A.body.mass:.0f} kg   (t: script clock; hips x standing asked/reached; "
              f"B pelvis / COM rise m; raw share; assist N; B fold deg; strain hip knee ankle back shoulder elbow)")
        k = 0
        phases = []                  # [label, t0, rows]
        prev_g = [(g.active and g.body in B.body_ids, float(np.linalg.norm(g.force)), float(np.linalg.norm(g.pull)))
                  for g in A.grips]
        grip_log = []
        off_run, off_best = 0.0, 0.0
        carry_win, carry_best = [], 0.0        # my feet's load past my own weight, share of theirs (0.2 s mean)
        bound_bal, bal_max, bal_min, b_lean_max, cycles_done = 0.0, 0.0, 0.0, 0.0, 0
        first_tip = None
        peak_com, peak_hip, sat = -9.0, 0.0, {g: 0 for g in groups}
        n_s = 0
        while True:
            a = env.drive(0, pol, obs)
            if args.mode == "pure" and st._lift_t0 is not None:
                a = np.zeros(N_ACTIONS)
            vz_prev = float(env.data.subtree_linvel[env.opp.b["pelvis"]][2])
            vza_prev = float(env.data.subtree_linvel[env.me.b["pelvis"]][2])
            acc.update(pull=0.0, feet=0.0, a_ground=0.0, n=0)
            obs, r, term, trunc, info = env.step(a)
            k += 1
            avg_pull = acc["pull"] / max(acc["n"], 1)
            avg_feet = acc["feet"] / max(acc["n"], 1)
            az = (float(env.data.subtree_linvel[env.opp.b["pelvis"]][2]) - vz_prev) / env.dt
            aza = (float(env.data.subtree_linvel[env.me.b["pelvis"]][2]) - vza_prev) / env.dt
            if stand is None:
                stand = float(d.xpos[A.b["pelvis"]][2]) / max(A.height_cmd, 1e-6)
            if st._lift_t0 is None:
                if term or trunc:
                    break
                continue
            s = env.t - st._lift_t0
            if z0 is None:
                z0 = (float(d.xpos[B.b["pelvis"]][2]), float(d.subtree_com[B.b["pelvis"]][2]))
            for h_i, g in enumerate(A.grips):
                now = g.active and g.body in B.body_ids
                if prev_g[h_i][0] and not now:
                    grip_log.append(f"{env.t:.2f} {'LR'[h_i]} off (last |F| {prev_g[h_i][1]:.0f} N, stretch {prev_g[h_i][2] * 100:.1f} cm)")
                prev_g[h_i] = (now, float(np.linalg.norm(g.force)), float(np.linalg.norm(g.pull)))
            belt_held = any(g.active and g.body == int(env.model.geom_bodyid[B.mawashi_geom]) for g in A.grips)
            b_off = ground_force(env, set(np.asarray(B.geoms).tolist())) <= 0.0 and                 float(d.subtree_linvel[B.b["pelvis"]][2]) > -0.3
            off_run = off_run + env.dt if (b_off and belt_held) else 0.0
            off_best = max(off_best, off_run)
            ph = getattr(st, "lift_phase", "")
            if ph:
                mA_, wB_ = A.body.mass, B.body.mass * 9.81
                carry_win.append((acc["a_ground"] / max(acc["n"], 1) - mA_ * (9.81 + aza)) / wB_)
                carry_win = carry_win[-10:]
                if len(carry_win) == 10:
                    carry_best = max(carry_best, float(np.mean(carry_win)))
                bal = float(getattr(st, "lift_balance", 0.0))
                leg = max(A.muscles.strain[i] for g_ in ("hip", "knee", "ankle") for i in idx[g_])
                if leg >= 0.95 and abs(bal) <= 0.12:
                    bound_bal += env.dt
                bal_max, bal_min = max(bal_max, bal), min(bal_min, bal)
                b_lean_max = max(b_lean_max, abs(float(getattr(st, "b_lean", 0.0))))
                if first_tip is None and (abs(bal) > 0.3 or abs(float(getattr(st, "b_lean", 0.0))) > 0.5):
                    first_tip = ("A_fwd" if bal > 0.3 else "A_back" if bal < -0.3 else "B_fall")
                cyc = int(ph.split()[0]) if ph[0].isdigit() else 0
                if "stand" in ph:
                    cycles_done = max(cycles_done, cyc)
            u = d.subtree_com[B.b["pelvis"]][:2] - d.subtree_com[A.b["pelvis"]][:2]
            u = u / max(float(np.linalg.norm(u)), 1e-6)
            ach = d.xpos[A.b["chest"]] - d.xpos[A.b["pelvis"]]
            lean_back = float(np.degrees(np.arctan2(-(ach[:2] @ u), ach[2])))       # my trunk tipped away from them
            bch = d.xpos[B.b["chest"]] - d.xpos[B.b["pelvis"]]
            bfold = float(np.degrees(np.arctan2(-(bch[:2] @ u), bch[2])))           # their trunk tipped toward me
            row = dict(pull=avg_pull / (B.body.mass * 9.81), feet=avg_feet / (B.body.mass * 9.81),
                       hip=float(d.xpos[A.b["pelvis"]][2]) / stand, lean=lean_back, fold=bfold,
                       bz=float(d.subtree_com[B.b["pelvis"]][2]), bx=float(d.subtree_com[B.b["pelvis"]][:2] @ u),
                       ax=float(d.subtree_com[A.b["pelvis"]][:2] @ u),
                       push=float(getattr(st, "lift_lean_now", 0.0)) / (B.body.mass * 9.81),
                       ls=float(getattr(st, "_lean_share", 0.0)),
                       sk=float(max(A.muscles.strain[i] for i in idx["knee"])), sh=float(max(A.muscles.strain[i] for i in idx["hip"])),
                       sa=float(max(A.muscles.strain[i] for i in idx["ankle"])),
                       blean=float(np.degrees(getattr(st, "b_lean", 0.0))), bal=float(getattr(st, "lift_balance", 0.0)),
                       feetB=float((d.subtree_com[B.b["pelvis"]][:2]
                                    - 0.5 * (d.geom_xpos[int(A.foot_geoms[0])][:2] + d.geom_xpos[int(A.foot_geoms[1])][:2])) @ u))
            if ph and (not phases or phases[-1][0] != ph):
                phases.append([ph, env.t, []])
            if ph:
                phases[-1][2].append(row)
            sv = A.muscles.strain
            n_s += 1
            for g in groups:
                sat[g] += max(sv[i] for i in idx[g]) > 0.95
            peak_com = max(peak_com, float(d.subtree_com[B.b["pelvis"]][2]) - z0[1])
            peak_hip = max(peak_hip, float(d.xpos[A.b["pelvis"]][2]) / stand)
            if k % args.every == 0 and not args.quiet and not args.phases:
                ch = d.xpos[B.b["chest"]] - d.xpos[B.b["pelvis"]]
                fold = float(np.degrees(np.arccos(np.clip(ch[2] / max(np.linalg.norm(ch), 1e-6), -1, 1))))
                sv = A.muscles.strain
                strain = " ".join(f"{max(sv[i] for i in idx[g]):.2f}" for g in groups)
                pull = -sum(float(g.force[2]) for g in A.grips if g.active and g.body in B.body_ids)
                wB = B.body.mass * 9.81
                gB = st.tracker._their_geoms
                from sumo.strategies import ground_force
                on_feet = ground_force(env, gB) / wB
                import mujoco
                Ag, Bg = set(np.asarray(A.geoms).tolist()), set(np.asarray(B.geoms).tolist())
                f6 = np.zeros(6)
                body_z = 0.0
                parts = {}
                for ci in range(d.ncon):
                    c = d.contact[ci]
                    g1, g2 = int(c.geom1), int(c.geom2)
                    if (g1 in Ag and g2 in Bg) or (g1 in Bg and g2 in Ag):
                        mujoco.mj_contactForce(env.model, d, ci, f6)
                        fw = c.frame.reshape(3, 3).T @ f6[:3]      # on geom2, world
                        fz = float(fw[2]) if g2 in Bg else -float(fw[2])
                        body_z += fz
                        key = env.model.geom(g1 if g1 in Ag else g2).name + ">" + env.model.geom(g2 if g2 in Bg else g1).name
                        parts[key] = parts.get(key, 0.0) + fz
                bgrip = sum(float(g.force[2]) for g in B.grips if g.active and g.body in A.body_ids)
                top = sorted(parts.items(), key=lambda kv: kv[1])[:2]
                extra = f" bodyZ {body_z / wB:+.2f} Bgrip {bgrip / wB:+.2f} " + ",".join(f"{k}{v / wB:+.2f}" for k, v in top)
                held = "".join("H" if (g.active and g.body in B.body_ids) else "." for g in A.grips)
                print(f"  {s:5.2f} {held} avg pull {avg_pull / wB:+.2f} feet {avg_feet / wB:4.2f} m(a+g) {(B.body.mass * (az + 9.81)) / wB:+.2f} |"
                      f" last pull {pull / wB:+.2f} feet {on_feet:4.2f}{extra}  hips {A.height_cmd:.2f}/{float(d.xpos[A.b['pelvis']][2]) / stand:.2f}  "
                      f"B {float(d.xpos[B.b['pelvis']][2]) - z0[0]:+.3f}/{float(d.subtree_com[B.b['pelvis']][2]) - z0[1]:+.3f}  "
                      f"raw {st.tracker._lift_raw:+.2f}  assist {st._assist_now:5.0f}  fold {fold:4.0f}  strain {strain}")
            if term or trunc or s > args.until:
                if args.phases:
                    print("    phase      t0    pull  feet   hips (start>end)  my lean  B fold  B toward me  B up    my feet>B  push  B lean  my bal  max strain knee/hip/ankle  lean share")
                    for lab, t0p, rows in phases:
                        if not rows:
                            continue
                        a0, a1 = rows[0], rows[-1]
                        gap0, gap1 = a0["bx"] - a0["ax"], a1["bx"] - a1["ax"]
                        print(f"    {lab:9s} {t0p:5.2f}  {np.mean([r['pull'] for r in rows]):+.2f}  {np.mean([r['feet'] for r in rows]):4.2f}"
                              f"   {a0['hip']:.2f} > {a1['hip']:.2f}       {a1['lean']:+5.0f}   {a1['fold']:+5.0f}"
                              f"    {gap0 - gap1:+.3f}     {a1['bz'] - z0[1]:+.3f}   {a0['feetB']:.2f}>{a1['feetB']:.2f}  {np.mean([r['push'] for r in rows]):+.2f}  {a1['blean']:+5.0f}  {a1['bal']:+.2f}  "
                              f"{max(r['sk'] for r in rows):.2f}/{max(r['sh'] for r in rows):.2f}/{max(r['sa'] for r in rows):.2f}  {a1['ls']:+.2f}")
                    for line in grip_log:
                        print("    grip " + line)
                    print(f"    B's longest feet-off while held: {off_best:.2f} s (tsuri needs {0.25})")
                print(f"  end {env.t:.2f} s  {info.get('kimarite') or ('A_lost' if info.get('loss') else '')}  "
                      f"B COM peak rise {peak_com:+.3f} m  my hips peak {peak_hip:.2f}  bound (share of steps) "
                      + " ".join(f"{g} {sat[g] / max(n_s, 1):.2f}" for g in groups))
                break
        success = bool(difficulty_mod.episode_success(stage, term, trunc, info)) if (term or trunc) else False
        lifted = success or (carry_best >= 0.6 and off_best >= 0.1)
        if lifted:
            kind = "lift"
        elif bound_bal >= 0.25:
            kind = "overload"
        elif first_tip is not None:
            kind = "tip_" + first_tip
        else:
            kind = "other"
        summary = dict(seed=seed, label=args.label, kind=kind, success=success,
                       end=info.get("kimarite") or ("A_lost" if info.get("loss") else ("cut" if not (term or trunc) else "time")),
                       t=round(env.t, 2), carry_legs=round(carry_best, 3), b_off=round(off_best, 2),
                       bound_balanced_s=round(bound_bal, 2), bal_max=round(bal_max, 2), bal_min=round(bal_min, 2),
                       b_lean_max=round(b_lean_max, 2), cycles=cycles_done, grip_snaps=len(grip_log),
                       b_rise=round(peak_com, 3), b_air=round(float(st.tracker.t_air), 2), catches=int(getattr(st, "_catches", 0)),
                       a_body=f"{A.athlete.name} {A.body.mass:.0f}kg", b_body=f"{B.athlete.name} {B.body.mass:.0f}kg")
        if args.pin_feet or args.weld_feet:
            summary["pin_drift_m"] = round(pin["max"], 3)
            pin["max"], pin["at"] = 0.0, None
        print("  RESULT " + json.dumps(summary))
        if args.json:
            with open(args.json, "a") as fh:
                fh.write(json.dumps(summary) + "\n")
        if args.out:
            from sumo.replay import export_replay
            os.makedirs(args.out, exist_ok=True)
            end = info.get("kimarite") or ("A_lost" if info.get("loss") else "time")
            ended = bool(term or trunc)
            tag = f"{args.label}_" if args.label else ""
            sets = " ".join(args.stage_set) or "defaults"
            note = (f"lift rig {args.mode} {args.label or ''} seed {seed}: {end}; B COM rise {peak_com:+.3f} m, "
                    f"my hips peak {peak_hip:.2f} ({sets})")
            export_replay(env, env.frames, os.path.join(args.out, f"{tag}s{seed}_{end}.json"),
                          {"stage": stage, "seed": seed, "goal_shown": "lift", "note": note,
                           **({"success": bool(difficulty_mod.episode_success(stage, term, trunc, info))} if ended else {}),
                           "lift_phases": [[lab, round(t0p, 3)] for lab, t0p, _ in phases]})   # (no verdict: the rig stops at --until)


if __name__ == "__main__":
    main()
