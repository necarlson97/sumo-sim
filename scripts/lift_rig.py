"""Can the body lift B the way drills_advanced's lift script asks? The script alone, no policy.

  .venv\\Scripts\python.exe scripts\lift_rig.py [--seeds 7000,7001] [--mode pure|policy] [--stage-set ATTR=V ...]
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
    ap.add_argument("--label", default="", help="name for this variant in the replays' file names and notes")
    args = ap.parse_args()

    import numpy as np
    import sumo  # noqa: F401
    from sumo import difficulty as difficulty_mod, roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    from sumo.wrestler import N_ACTIONS
    import ladder
    from live import parse_run

    stage, run = "drills_advanced", "median_drills_advanced"
    wrestler, _ = parse_run(run)
    os.environ["SUMO_WRESTLER"] = wrestler
    ladder.WRESTLER = wrestler
    rung = ladder.BY_STAGE[stage]
    env = SumoEnv(stage, record=bool(args.out), athletes=[roster.resolve_athlete(wrestler)])
    pol = FrozenPolicy(args.model)
    env.set_body_difficulty(ladder.body_difficulty(rung))
    d0 = {k: v for k, v in ladder.dials(rung).items() if k != "body"}
    env.set_dials(difficulty_mod.dial_values(d0, ladder.rung_difficulty(rung)))
    per = (difficulty_mod.load(ladder.run_dir(stage)) or {}).get("types")
    env.set_type_dials({t: dict(e.get("values", {})) for t, e in per.items()} if per else None)
    st = env.stage
    st.set_goal("lift")
    st.force_helped = True
    st.lift_script = 1.0
    for kv in args.stage_set:
        k, v = kv.split("=", 1)
        setattr(st, k, float(v))
    names = env.me.muscles.names
    from sumo.strategies import ground_force
    acc = {"pull": 0.0, "feet": 0.0, "n": 0}
    _perturb = st.perturb

    def perturb(e, h):            # per physics substep: my holds' pull on them, their feet's load
        _perturb(e, h)
        acc["pull"] -= sum(float(g.force[2]) for g in e.me.grips if g.active and g.body in e.opp.body_ids)
        acc["feet"] += ground_force(e, set(np.asarray(e.opp.geoms).tolist()))
        acc["n"] += 1
    st.perturb = perturb
    groups = {"hip": ["hip_flex"], "knee": ["knee"], "ankle": ["ankle_flex"], "back": ["lumbar_flex", "thoracic_flex"],
              "shoulder": ["shoulder_flex"], "elbow": ["elbow"]}
    idx = {g: [i for i, n in enumerate(names) if n in ns] for g, ns in groups.items()}
    for seed in [int(s) for s in args.seeds.split(",")]:
        obs, _ = env.reset(seed=seed)
        st._helped = True
        A, B, d = env.me, env.opp, env.data
        stand = None
        z0 = None
        print(f"\nseed {seed}  B {B.body.mass:.0f} kg  A {A.body.mass:.0f} kg   (t: script clock; hips x standing asked/reached; "
              f"B pelvis / COM rise m; raw share; assist N; B fold deg; strain hip knee ankle back shoulder elbow)")
        k = 0
        peak_com, peak_hip, sat = -9.0, 0.0, {g: 0 for g in groups}
        n_s = 0
        while True:
            a = env.drive(0, pol, obs)
            if args.mode == "pure" and st._lift_t0 is not None:
                a = np.zeros(N_ACTIONS)
            vz_prev = float(env.data.subtree_linvel[env.opp.b["pelvis"]][2])
            acc.update(pull=0.0, feet=0.0, n=0)
            obs, r, term, trunc, info = env.step(a)
            k += 1
            avg_pull = acc["pull"] / max(acc["n"], 1)
            avg_feet = acc["feet"] / max(acc["n"], 1)
            az = (float(env.data.subtree_linvel[env.opp.b["pelvis"]][2]) - vz_prev) / env.dt
            if stand is None:
                stand = float(d.xpos[A.b["pelvis"]][2]) / max(A.height_cmd, 1e-6)
            if st._lift_t0 is None:
                if term or trunc:
                    break
                continue
            s = env.t - st._lift_t0
            if z0 is None:
                z0 = (float(d.xpos[B.b["pelvis"]][2]), float(d.subtree_com[B.b["pelvis"]][2]))
            sv = A.muscles.strain
            n_s += 1
            for g in groups:
                sat[g] += max(sv[i] for i in idx[g]) > 0.95
            peak_com = max(peak_com, float(d.subtree_com[B.b["pelvis"]][2]) - z0[1])
            peak_hip = max(peak_hip, float(d.xpos[A.b["pelvis"]][2]) / stand)
            if k % args.every == 0 and not args.quiet:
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
                print(f"  end {env.t:.2f} s  {info.get('kimarite') or ('A_lost' if info.get('loss') else '')}  "
                      f"B COM peak rise {peak_com:+.3f} m  my hips peak {peak_hip:.2f}  bound (share of steps) "
                      + " ".join(f"{g} {sat[g] / max(n_s, 1):.2f}" for g in groups))
                break
        if args.out:
            from sumo.replay import export_replay
            os.makedirs(args.out, exist_ok=True)
            end = info.get("kimarite") or ("A_lost" if info.get("loss") else "time")
            tag = f"{args.label}_" if args.label else ""
            sets = " ".join(args.stage_set) or "defaults"
            note = (f"lift rig {args.mode} {args.label or ''} seed {seed}: {end}; B COM rise {peak_com:+.3f} m, "
                    f"my hips peak {peak_hip:.2f} ({sets})")
            export_replay(env, env.frames, os.path.join(args.out, f"{tag}s{seed}_{end}.json"),
                          {"stage": stage, "seed": seed, "goal_shown": "lift", "note": note})   # (no verdict: the rig stops at --until)


if __name__ == "__main__":
    main()
