"""Walks and runs on the lab's passive toe hinge (body.TOES), beside today's box sole, to look at.

The ladder's policy plays crouch_walk's forward / backward / strafe episodes and the run rung's
running ones, as the gate plays them (the stages' own dials, no shoves), once on the box foot and
once on the toes, same seed. The policy can't see the toe joint; the toes count as feet for the
fall test and the feet's contact flags (as scripts/crouch_cap.py).

  .venv\\Scripts\\python.exe scripts\\toe_walk.py [--bodies median,giant] [--seconds 10] [--seed S] [--out DIR]

Replays: <out>/<body>_<type>_<box|toes>.json, for the replay grid.
"""
from __future__ import annotations

import argparse
import glob
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import sumo  # noqa: F401
import numpy as np

CASES = [("crouch_walk", "forward"), ("crouch_walk", "backward"), ("crouch_walk", "strafe"), ("run", "running")]


def toes_as_feet(env):
    toe_g = np.array([env.model.geom(f"{env.me.p}toes_{s}").id for s in "lr"])
    base = env.stage.allowed_floor
    env.stage.allowed_floor = lambda e: toe_g if base(e) is None else np.concatenate([base(e), toe_g])
    scan = env._scan_contacts

    def scan_toes(dt=None):
        out = scan(dt)
        d = env.data
        g1, g2 = d.contact.geom1[:d.ncon], d.contact.geom2[:d.ncon]
        for k, g in enumerate(toe_g.tolist()):
            other = np.concatenate([g2[g1 == g], g1[g2 == g]])
            if any(env.is_ground[int(o)] for o in other):
                env.me.foot_contact[k] = 1.0
        return out
    env._scan_contacts = scan_toes


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    from sumo.runs import add_policy_args, policy_of
    add_policy_args(ap, which="best")
    ap.add_argument("--bodies", default="median,giant")
    ap.add_argument("--seconds", type=float, default=10.0)
    ap.add_argument("--seed", type=int, default=1000)
    ap.add_argument("--out", default=os.path.join(ROOT, "runs", "toe_walk"))
    a = ap.parse_args()
    from sumo.full_speed import lower_priority
    lower_priority()
    import torch
    torch.set_num_threads(1)
    from sumo import body, roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    from sumo.replay import export_replay
    _, zp = policy_of(a)
    policy = FrozenPolicy(zp)
    os.makedirs(a.out, exist_ok=True)
    for f in glob.glob(os.path.join(a.out, "*.json")):
        os.remove(f)
    for name in a.bodies.split(","):
        for stage, goal in CASES:
            for toes in (False, True):
                body.TOES = dict(body.TOE_DEFAULTS) if toes else None
                try:
                    env = SumoEnv(stage, record=True, athletes=[roster.body_named(name)])
                finally:
                    body.TOES = None
                st = env.stage
                st.set_goal(goal)
                if hasattr(st, "push_share"):
                    st.push_share = 0.0
                st.max_time = min(st.max_time, a.seconds)
                if toes:
                    toes_as_feet(env)
                obs, _ = env.reset(seed=a.seed)
                if hasattr(st, "pushing"):
                    st.pushing = False
                values = [policy.value(obs)]
                while True:
                    obs, r, term, trunc, info = env.step(env.drive(0, policy, obs))
                    values.append(policy.value(obs))
                    if term or trunc:
                        break
                fell = bool(term and not trunc)
                tag = f"{name}_{goal}_{'toes' if toes else 'box'}"
                note = f"{tag}: {'fell at %.1fs' % env.t if fell else 'up at %.0fs' % env.t}"
                meta = {"stage": stage, "model": os.path.relpath(zp, ROOT), "seed": a.seed, "goal_shown": goal,
                        "result": "fell" if fell else "time limit", "success": not fell, "note": note}
                export_replay(env, env.frames, os.path.join(a.out, tag + ".json"), meta, values=values)
                print(note, flush=True)


if __name__ == "__main__":
    main()
