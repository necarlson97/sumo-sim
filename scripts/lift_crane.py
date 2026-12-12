"""The crane test (2026-12-11; docs/experiments.md "Can every body lift?"): with A's hands on B's belt, replace
part of A with an ideal actuator and see whether B comes off the clay, to find which link stops a lift.

Stage `lift_only` (B a statue, braced, hands open; belly to belly), A holding its pose (Wrestler.hold_action), arms slack (least effort),
with both grips closed; the sticky belt latches the hands onto B's mawashi. Then an upward force F on each of
A's forearms rises from 0 to `--top` x B's weight over `--ramp` s:
  world  the force comes from outside (a crane on A's hands): tests the grips and the contact geometry only
  body   the same force pushes A's pelvis down (an ideal arms-and-back): A's legs and balance carry B, as in a lift
Per mode one line every `--every` s: F (x B's weight), B's feet's load (x B's weight), how far B's centre of mass
has risen, both holds (on / slid cm), their upward pull, A's feet's load; then when B's feet first unloaded.

  .venv\\Scripts\\python.exe scripts\\lift_crane.py [--bodies p75,p85] [--modes world,body] [--strength 1]
      [--top 1.6] [--ramp 3] [--seed 1] [--replays DIR]
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bodies", default="p75,p85")
    ap.add_argument("--modes", default="world,body")
    ap.add_argument("--strength", type=float, default=1.0)
    ap.add_argument("--top", type=float, default=1.6, help="x B's weight, both hands together")
    ap.add_argument("--ramp", type=float, default=3.0)
    ap.add_argument("--latch", type=float, default=3.0, help="at most this long for the hands to take the belt")
    ap.add_argument("--latch-policy", default=os.path.join(ROOT, "runs", "lift_only_k1_f0", "latest.zip"),
                    help="drives A until both hands hold B's belt (a lift_only bench policy), then A holds its pose")
    ap.add_argument("--settle", type=float, default=1.0, help="the crane starts no sooner (the bodies settle)")
    ap.add_argument("--every", type=float, default=0.25)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--replays", default=None, help="write a replay per mode into this folder")
    args = ap.parse_args()

    from sumo.full_speed import lower_priority
    lower_priority()
    import numpy as np
    from sumo import roster
    from sumo.env import SumoEnv
    from sumo.strategies import ground_force
    from sumo.wrestler import A_EFFORT, A_GRIP
    from sumo.opponent import FrozenPolicy
    latcher = FrozenPolicy(os.path.abspath(args.latch_policy))

    names = args.bodies.split(",")
    for mode in args.modes.split(","):
        env = SumoEnv("lift_only", record=bool(args.replays), athletes=[roster.body_named(n) for n in names])
        env.stage.a_strength = args.strength
        obs, _ = env.reset(seed=args.seed)
        A, B = env.wrestlers[0], env.wrestlers[1]
        m, d = env.model, env.data
        belt_body = int(m.geom_bodyid[B.mawashi_geom])
        A.grip_snap = ({int(B.mawashi_geom)}, belt_body, 0.25, True)
        W = B.body.mass * 9.81
        WA = A.body.mass * 9.81
        arms = [A.b["forearm_l"], A.b["forearm_r"]]
        pelvis = A.b["pelvis"]
        com0 = float(d.subtree_com[B.b["pelvis"]][2])
        print(f"== {mode}: {names[0]} ({A.body.mass:.0f} kg) lifting {names[1]} ({B.body.mass:.0f} kg), "
              f"strength x{args.strength:g}, up to {args.top:g} x B's weight over {args.ramp:g} s", flush=True)
        print("     t     F   B feet   B up cm   holds (slid cm)        pull up   A feet", flush=True)
        t_off, next_print, peak_up, fell = None, 0.0, 0.0, None
        t_hold = None                     # when both hands held the belt (the crane starts then)
        while t_hold is None or env.t < t_hold + args.ramp + 1.0:
            both = all(g.active and g.body == belt_body for g in A.grips)
            if t_hold is None and ((both and env.t >= args.settle) or env.t >= args.latch):
                t_hold = env.t
                com0 = float(d.subtree_com[B.b["pelvis"]][2])
                print(f"  -- {'both hands on the belt' if both else 'no full belt hold by ' + format(args.latch, 'g') + ' s'} "
                      f"at {env.t:.2f} s: crane from here", flush=True)
            if t_hold is None:
                a = env.drive(0, latcher, obs)
            else:
                a = A.hold_action()
                a[A_GRIP] = 1.0
                a[A_EFFORT.start:A_EFFORT.start + 2] = -1.0   # arms slack: the crane is the arms (hands' efforts)
            ts = -1.0 if t_hold is None else env.t - t_hold
            F = 0.0 if ts <= 0 else min(ts / args.ramp, 1.0) * args.top * W
            for b in arms:
                d.xfrc_applied[b, :3] = (0.0, 0.0, F / 2.0)
            d.xfrc_applied[pelvis, :3] = (0.0, 0.0, -F if mode == "body" else 0.0)
            obs, r, term, trunc, info = env.step(a)
            bf = ground_force(env, set(int(g) for g in B.foot_geoms)) / W
            af = ground_force(env, set(int(g) for g in A.foot_geoms)) / WA
            up = float(d.subtree_com[B.b["pelvis"]][2]) - com0
            peak_up = max(peak_up, up)
            if ts > 0 and t_off is None and bf < 0.05:
                t_off = ts
            holds = "  ".join(("on " if g.active and g.body == belt_body else "on*" if g.active else "-- ")
                              + f"{100 * g.slid:4.1f}" for g in A.grips)
            pull = sum(float(-g.force[2]) for g in A.grips if g.active) / W   # (force on the hand; B gets -it)
            if env.t >= next_print - 1e-9:
                next_print += args.every
                print(f"  {env.t:4.2f}  {F / W:4.2f}   {bf:5.2f}    {100 * up:5.1f}    {holds}   {pull:5.2f}   "
                      f"{af:5.2f}", flush=True)
            if term or trunc:
                fell = info.get("kimarite") or ("A fell" if info.get("loss") else "ended")
                break
        for b in arms + [pelvis]:
            d.xfrc_applied[b, :3] = 0.0
        print(f"  -> B's feet unloaded (< 5%) {'at F ' + format(t_off / args.ramp * args.top, '.2f') + ' x weight' if t_off is not None else 'never'}; "
              f"B's centre of mass up {100 * peak_up:.1f} cm at most; ended: {fell or 'held to the end'}", flush=True)
        if args.replays:
            from sumo.replay import export_replay
            os.makedirs(args.replays, exist_ok=True)
            path = os.path.join(args.replays, f"crane_{mode}_{names[0]}_{names[1]}_x{args.strength:g}.json")
            export_replay(env, env.frames, path, {"stage": "lift_only", "note": f"crane {mode}: {names[0]} lifting "
                                                  f"{names[1]}, x{args.strength:g}, up {100 * peak_up:.0f} cm"})
            print(f"  replay {path}", flush=True)


if __name__ == "__main__":
    main()
