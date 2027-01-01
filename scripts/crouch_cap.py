"""How low does the policy take each body when a ceiling comes down on its hips?

The ladder's policy plays crouch_walk's still episodes with its legs its own, while the
asked-for hip height (the observation's HEIGHT_OBS, the gait's h_cmd) is lowered on a slow
ramp, and the stage's downward press (CrouchWalk.press_down, at full strength) pushes the
pelvis down whenever it rides more than `pd_band` over that height: a ceiling that comes
down, never a lift. No shoves, no off-height cutoff, no goal changes. The episode ends when
the body falls (env's own test) or the ramp's hold ends.

Each body is played with today's box sole and, with --toes, with the lab's passive toe
hinge (body.TOES, docs/experiments.md "Toes"): the policy can't see the toe joint (it isn't
in joint_list), so it plays the toes blind.

  .venv\\Scripts\\python.exe scripts\\crouch_cap.py [--bodies median,giant,...] [--toes] [--floor 0.35]
      [--ramp 16] [--hold 4] [--seed S] [--which best|latest | --model Z] [--out DIR]

Replays: <out>/<body>_<box|toes>.json (meta "note": lowest hips held, when and how it ended),
for the replay grid. The printed table per body: the lowest pelvis height held (x standing,
while the press was under 0.3 M g, i.e. the hips' own), the lowest reached at all, the cap
when it fell (if it did), the peak ankle dorsiflexion and knee flexion, the heel's peak lift.
"""
from __future__ import annotations

import argparse
import glob
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import sumo  # noqa: F401  (full speed, switches)
import mujoco
import numpy as np

BODIES = "median,giant,tiny,tall_light,short_heavy"


def cap_at(t: float, a) -> float:
    """The asked-for height (x standing) at time t: held at 1 for a lead, ramped to the floor, held."""
    if t <= a.lead:
        return 1.0
    return float(max(a.floor, 1.0 - (1.0 - a.floor) * (t - a.lead) / a.ramp))


def play(name: str, toes: bool, policy, zp: str, a, out: str):
    from sumo import body, roster
    from sumo.env import SumoEnv
    from sumo.replay import export_replay
    from sumo.stages.locomotion import pelvis_height

    body.TOES = dict(body.TOE_DEFAULTS) if toes else None
    try:
        env = SumoEnv("crouch_walk", record=True, athletes=[roster.body_named(name)])
    finally:
        body.TOES = None
    st = env.stage
    if toes:                               # the toes count as feet: for the fall test and the feet's contact flags
        toe_g = np.array([env.model.geom(f"{env.me.p}toes_{s}").id for s in "lr"])
        st.allowed_floor = lambda e: toe_g
        scan = env._scan_contacts

        def scan_toes(dt=None, _scan=scan):
            out = _scan(dt)
            d = env.data
            g1, g2 = d.contact.geom1[:d.ncon], d.contact.geom2[:d.ncon]
            for k, g in enumerate(toe_g.tolist()):
                other = np.concatenate([g2[g1 == g], g1[g2 == g]])
                if any(env.is_ground[int(o)] for o in other):
                    env.me.foot_contact[k] = 1.0
            return out
        env._scan_contacts = scan_toes
    st.set_goal("still")
    st.push_share, st.change_prob, st.low_start, st.shikiri_share = 0.0, 0.0, 0.0, 0.0
    st.off_grace = 1e9
    st.press_down = 1.0
    st.max_time = a.lead + a.ramp + a.hold
    obs, _ = env.reset(seed=a.seed)
    st.pushing = False
    st.next_change = np.inf
    st.h_goal = st.h_now = 1.0
    w, m, d = env.me, env.model, env.data
    h0 = pelvis_height(w.k, w.mods)
    ji = {n: i for i, n in enumerate(w.joint_names)}
    heel_geoms = [m.geom(f"{w.p}foot_{s}").id for s in "lr"]
    mg = w.body.mass * 9.81
    low_own, low_any, dorsi, knee, heel, inv = 9.0, 9.0, -9.0, -9.0, 0.0, 0.0
    fell_at, fell_cap = None, None
    values = [policy.value(obs)]
    while True:
        c = cap_at(env.t + env.dt, a)
        st.h_goal = st.h_now = c           # (task_reward moves h_now toward h_goal: equal, it stays)
        obs, r, term, trunc, info = env.step(env.drive(0, policy, obs))
        values.append(policy.value(obs))
        z = float(d.xpos[w.b["pelvis"]][2]) / h0
        low_any = min(low_any, z)
        if st.press_now < 0.3 * mg and not term:
            low_own = min(low_own, z)
        q = d.qpos[w.qadr]
        if True:
            dorsi = max(dorsi, float(np.degrees(max(q[ji["ankle_flex_l"]], q[ji["ankle_flex_r"]]))))
            knee = max(knee, float(np.degrees(max(q[ji["knee_l"]], q[ji["knee_r"]]))))
            inv = max(inv, float(np.degrees(-min(q[ji["ankle_inv_l"]], q[ji["ankle_inv_r"]]))))   # (negative: inversion)
        for g in heel_geoms:               # the rear sole's lowest corner's height off the clay
            R = d.geom_xmat[g].reshape(3, 3)
            hs = m.geom_size[g]
            zs = [float(d.geom_xpos[g][2] + R[2] @ (np.array([sx, sy, sz]) * hs))
                  for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
            back = [float(d.geom_xpos[g][2] + R[2] @ (np.array([-1, sy, -1]) * hs)) for sy in (-1, 1)]
            heel = max(heel, min(back) - min(zs))
        if term or trunc:
            if term and not trunc:
                fell_at, fell_cap = env.t, c
            break
    how = f"fell at {fell_at:.1f}s, cap {fell_cap:.2f}" if fell_at is not None else "held to the end"
    tag = f"{name}_{'toes' if toes else 'box'}"
    note = f"{tag}: hips held {low_own:.2f} (reached {low_any:.2f}) x standing; {how}"
    meta = {"stage": "crouch_walk", "model": os.path.relpath(zp, ROOT), "seed": a.seed,
            "result": "fell" if fell_at is not None else "time limit", "success": fell_at is None,
            "goal_shown": "still", "note": note}
    export_replay(env, env.frames, os.path.join(out, tag + ".json"), meta, values=values)
    return dict(tag=tag, low_own=low_own, low_any=low_any, fell=fell_at, cap=fell_cap,
                dorsi=dorsi, knee=knee, heel=heel, inv=inv)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    from sumo.runs import add_policy_args, policy_of
    add_policy_args(ap, which="best")
    ap.add_argument("--bodies", default=BODIES)
    ap.add_argument("--toes", action="store_true", help="also play each body on the passive toe hinge")
    ap.add_argument("--floor", type=float, default=0.35, help="the cap's lowest (x standing pelvis height)")
    ap.add_argument("--lead", type=float, default=1.5, help="s standing before the cap comes down")
    ap.add_argument("--ramp", type=float, default=16.0, help="s from 1.0 to the floor")
    ap.add_argument("--hold", type=float, default=4.0, help="s at the floor")
    ap.add_argument("--seed", type=int, default=1000)
    ap.add_argument("--out", default=os.path.join(ROOT, "runs", "crouch_cap"))
    a = ap.parse_args()
    from sumo.full_speed import lower_priority
    lower_priority()
    import torch
    torch.set_num_threads(1)
    from sumo.opponent import FrozenPolicy
    run, zp = policy_of(a)
    policy = FrozenPolicy(zp)
    os.makedirs(a.out, exist_ok=True)
    for f in glob.glob(os.path.join(a.out, "*.json")):
        os.remove(f)
    print(f"{os.path.relpath(zp, ROOT)}  cap 1.0 -> {a.floor} over {a.ramp}s  -> {os.path.relpath(a.out, ROOT)}")
    print(f"{'':18s} {'held':>5s} {'reached':>7s} {'fell (cap)':>12s} {'dorsi':>6s} {'knee':>5s} {'heel cm':>7s} {'inv':>4s}")
    for name in a.bodies.split(","):
        for toes in ((False, True) if a.toes else (False,)):
            r = play(name, toes, policy, zp, a, a.out)
            fell = f"{r['fell']:.1f}s ({r['cap']:.2f})" if r["fell"] is not None else "-"
            print(f"{r['tag']:18s} {r['low_own']:5.2f} {r['low_any']:7.2f} {fell:>12s} {r['dorsi']:6.0f} "
                  f"{r['knee']:5.0f} {100 * r['heel']:7.1f} {r['inv']:4.0f}", flush=True)


if __name__ == "__main__":
    main()
