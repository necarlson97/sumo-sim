"""Pull calibration (no training): how far must a full-strength B lean in before a yank it can't step out of puts it down?

The plan in the 2026-12-29 discussion: pull / pull_still's give (`pull_give`, B's forward-tip muscles weakened) goes,
and B instead commits forward on its own body by a dial, at the gate as little as still lets a good yank win. This
measures the B side of that, at the gate's dials (B at full strength, no give):

  1. B (the pull runner: the run rung's policy, as in pull_still) walks in at 0.3 m/s to A, who is a wall (A's held
     pose, its root pinned where it stood); from first touch B is asked `--press` m/s into A, for `--hold` s.
  2. The yank: A vanishes (moved far off, its holds dropped: B loses the support it leant on, as when a puller steps
     back) and B's pelvis (the belt) is pulled toward where A stood by F newtons for `--yank-s` s, tilted `--down` deg
     below horizontal. F 0 is the unpulled check (A just stepping away: a henka).
  3. B is watched for `--watch` s: down (anything but a foot on the floor) or out (a foot past the ring).

Each (press, seed) runs once to the yank, snapshots, and branches every (F, down) from the same moment. Per press it
prints B's lean before the yank (capture point past the feet toward A, as Drills._give_to_pull measures it) and its
press on A, then B's fall share by F and angle: the fall threshold is the smallest yank that puts B down, and the gate
lean is the least press at which a good yank (what A can deliver standing: measured apart) wins while F 0 doesn't.

  .venv\\Scripts\\python.exe scripts\\pull_calib.py [--press 0,0.2,0.5,0.8,1.2] [--forces 0,300,600,900,1200,1800]
      [--down 0,30] [--seeds 8] [--seed0 9000] [--procs 6] [--out runs\\probe\\pull_calib\\NAME]
"""
import argparse
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

STAGE, WRESTLER = "drills_advanced", "median"
APPROACH = 0.3          # m/s, B's walk in before first touch

_env = None


def _setup():
    global _env
    import sumo  # noqa: F401  (full speed, switches)
    from sumo.full_speed import lower_priority
    lower_priority()
    import torch
    torch.set_num_threads(1)
    from rung_env import worker_env
    env = worker_env(STAGE, WRESTLER, None, assisted=False, body=True, pinned={"shikiri": 0.0})
    env.stage.set_goal("pull_still")
    env.stage.force_helped = False
    env.stage.pull_give = 0.0
    _env = env
    return env


class Wall:
    """Per substep (wrapping the stage's perturb): A's pelvis held where it stood, then after the yank starts the
    yank's force on B's pelvis."""

    def __init__(self, env):
        self.env = env
        m, d = env.model, env.data
        self.pa = env.me.b["pelvis"]
        self.pb = env.opp.b["pelvis"]
        self.qa = m.jnt_qposadr[m.body_jntadr[self.pa]]
        self.va = m.jnt_dofadr[m.body_jntadr[self.pa]]
        self.root0 = d.qpos[self.qa:self.qa + 7].copy()
        self.on = True
        self.yank = None          # (force vector, t_end)
        self.install()

    def install(self):
        """(again after env.restore: the snapshot brings back its own copy of the stage)"""
        self.env.stage.__dict__.pop("perturb", None)
        self.env.stage.perturb = self

    def __call__(self, env, dt):
        type(env.stage).perturb(env.stage, env, dt)
        d = env.data
        d.xfrc_applied[self.pa] = 0.0
        d.xfrc_applied[self.pb] = 0.0
        if self.on:              # A's root pinned where it stood (a kinematic wall: stable at any press)
            d.qpos[self.qa:self.qa + 7] = self.root0
            d.qvel[self.va:self.va + 6] = 0.0
        if self.yank is not None and d.time < self.yank[1]:
            d.xfrc_applied[self.pb, :3] = self.yank[0]


def _b_state(env):
    """B's lean (capture point past its feet's middle toward A, m) and A's contact push on B along A -> B (N)."""
    from numpy.linalg import norm
    d, B = env.data, env.opp
    u = d.xpos[B.b["pelvis"]][:2] - d.xpos[env.me.b["pelvis"]][:2]
    u = u / max(float(norm(u)), 1e-6)
    com = d.subtree_com[B.b["pelvis"]]
    cp = com[:2] + d.subtree_linvel[B.b["pelvis"]][:2] / np.sqrt(9.81 / max(float(com[2]), 0.3))
    mid = 0.5 * (d.site_xpos[B.site["foot_l"]] + d.site_xpos[B.site["foot_r"]])[:2]
    lean = float((cp - mid) @ -u)
    push = float(env.stage._push_on_b(env, u))
    return lean, push, -u


def _touching(env):
    d, m = env.data, env.model
    a, b = set(env.me.geoms.tolist()), set(env.opp.geoms.tolist())
    for c in d.contact[:d.ncon]:
        g1, g2 = int(c.geom1), int(c.geom2)
        if (g1 in a and g2 in b) or (g1 in b and g2 in a):
            return True
    return False


def run_case(job):
    """One (press, seed): walk in, press, snapshot, then every (F, down) branch."""
    press, seed, forces, downs, a = job
    env = _env or _setup()
    st = env.stage
    env.reset(seed=seed)
    env.play_on = True
    wall = Wall(env)
    if not st._pull_run and a.dummy == "runner":
        return {"press": press, "seed": seed, "error": "B is not the runner"}
    dt = env.dt
    t_touch = None
    lean_hist, push_hist = [], []
    hold = env.me.hold_action()
    t_end = 14.0
    presser = a.dummy == "presser"
    if presser and getattr(st, "_adv_policy", None) is None:
        from sumo.opponent import FrozenPolicy
        from sumo.stages.bout import find_policy
        st._adv_policy = FrozenPolicy(find_policy(st.advance_stage))
    if presser:              # (its command then all zero, as goto_opponent's own episodes)
        st._pull_run, st._advancing = False, True
    while env.t < t_end:
        if presser:          # goto_opponent's policy: its command all zero, it finds A and leans and walks in
            b_act = st.drive_b(env, st._adv_policy)
        else:
            top = APPROACH if t_touch is None else press
            step = st.charge_accel * dt
            st._charge_v = float(np.clip(top, st._charge_v - step, st._charge_v + step))
            b_act = st.drive_b(env, st._runner_policy)
        env.step(hold, opp_action=b_act)
        if env.fell(1):
            return {"press": press, "seed": seed, "error": "B fell before the yank"}
        if t_touch is None and _touching(env):
            t_touch = env.t
        if t_touch is not None:
            lean, push, _ = _b_state(env)
            if env.t > t_touch + a.hold - 0.3:
                lean_hist.append(lean)
                push_hist.append(push)
            if env.t >= t_touch + a.hold:
                break
    if t_touch is None:
        return {"press": press, "seed": seed, "error": "never touched"}
    lean0, push0, to_a = _b_state(env)
    bm = float(sum(env.model.body_mass[b] for b in env.opp.body_ids))
    am = float(sum(env.model.body_mass[b] for b in env.me.body_ids))
    pb = env.data.xpos[env.opp.b["pelvis"]][:2]
    proj = float(pb @ to_a)
    edge = float(-proj + np.sqrt(max(proj * proj - (pb @ pb - env.cfg.ring_radius ** 2), 0.0)))   # B to the ring along to_a
    snap = env.snapshot()
    m = env.model
    root = m.jnt_qposadr[m.body_jntadr[wall.pa]]
    vroot = m.jnt_dofadr[m.body_jntadr[wall.pa]]
    out = []
    for F in forces:
        for dn in downs:
            env.restore(snap)
            env.play_on = True
            wall.install()
            st = env.stage
            if presser and a.after == "runner":    # B tries to stop: the runner, from its speed toward A down to 0
                vb = env.data.subtree_linvel[env.opp.b["pelvis"]][:2]
                st._charge_v = max(0.0, float(vb @ to_a))
                st._pull_run, st._advancing = True, False
            d = env.data
            # A vanishes: far off, still, holds dropped; the wall spring off
            wall.on = False
            for w in (env.me, env.opp):
                for g in w.grips:
                    if g.body in (env.opp.body_ids if w is env.me else env.me.body_ids):
                        g.reset()
            d.qpos[root:root + 2] += 40.0
            d.qvel[vroot:vroot + 6] = 0.0
            th = np.radians(dn)
            fvec = F * np.array([np.cos(th) * to_a[0], np.cos(th) * to_a[1], -np.sin(th)])
            wall.yank = (fvec, d.time + a.yank_s)
            t0 = env.t
            down = out_ring = False
            t_fall = None
            ring = env.cfg.ring_radius
            while env.t < t0 + a.watch:
                if presser and a.after == "presser":
                    b_act = st.drive_b(env, st._adv_policy)
                else:
                    step = st.charge_accel * dt
                    st._charge_v = float(np.clip(0.0, st._charge_v - step, st._charge_v + step))
                    b_act = st.drive_b(env, st._runner_policy)
                env.step(env.me.hold_action(), opp_action=b_act)
                if env.fell(1):
                    down, t_fall = True, env.t - t0
                    break
                feet = [d.site_xpos[env.opp.site[s]][:2] for s in ("foot_l", "foot_r")]
                if max(float(np.linalg.norm(f)) for f in feet) > ring:
                    out_ring, t_fall = True, env.t - t0
                    break
            out.append({"F": F, "down_deg": dn, "impulse": round(F * a.yank_s, 1), "down": down, "out": out_ring,
                        "t": None if t_fall is None else round(t_fall, 2)})
        wall.yank = None
    return {"press": press, "seed": seed, "t_touch": round(t_touch, 2), "lean": round(lean0, 3),
            "lean_mean": round(float(np.mean(lean_hist)), 3), "push": round(float(np.mean(push_hist)), 1),
            "edge": round(edge, 2), "b_mass": round(bm, 1), "a_mass": round(am, 1), "b_weight_share": round(float(np.mean(push_hist)) / (bm * 9.81), 3),
            "branches": out}


def _init():
    _setup()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--press", default="0,0.2,0.5,0.8,1.2")
    ap.add_argument("--forces", default="0,300,600,900,1200,1800")
    ap.add_argument("--down", default="0,30")
    ap.add_argument("--seeds", type=int, default=8)
    ap.add_argument("--seed0", type=int, default=9000)
    ap.add_argument("--hold", type=float, default=1.0, help="s pressing before the yank")
    ap.add_argument("--yank-s", type=float, default=0.3)
    ap.add_argument("--watch", type=float, default=2.5)
    ap.add_argument("--procs", type=int, default=6)
    ap.add_argument("--dummy", choices=("runner", "presser"), default="runner",
                    help="B: the pull runner asked --press m/s, or goto_opponent's presser (--press then only labels rows)")
    ap.add_argument("--after", choices=("runner", "presser"), default="runner",
                    help="the presser's B once A vanishes: the runner stopping from its speed, or the presser walking on")
    ap.add_argument("--out", default=os.path.join(ROOT, "runs", "probe", "pull_calib", "base"))
    a = ap.parse_args()
    presses = [float(x) for x in a.press.split(",")]
    forces = [float(x) for x in a.forces.split(",")]
    downs = [float(x) for x in a.down.split(",")]
    jobs = [(p, a.seed0 + s, forces, downs, a) for p in presses for s in range(a.seeds)]
    os.makedirs(a.out, exist_ok=True)
    t0 = time.time()
    if a.procs > 1:
        import multiprocessing as mp
        with mp.get_context("spawn").Pool(a.procs, initializer=_init) as pool:
            rows = pool.map(run_case, jobs, chunksize=1)
    else:
        rows = [run_case(j) for j in jobs]
    with open(os.path.join(a.out, "results.json"), "w") as f:
        json.dump({"args": {k: v for k, v in vars(a).items()}, "rows": rows}, f, indent=1)
    report(rows, forces, downs, a)
    print(f"({time.time() - t0:.0f} s) -> {os.path.relpath(a.out, ROOT)}")


def report(rows, forces, downs, a):
    errs = [r for r in rows if "error" in r]
    for r in errs:
        print(f"  press {r['press']} seed {r['seed']}: {r['error']}")
    ok = [r for r in rows if "error" not in r]
    presses = sorted({r["press"] for r in ok})
    head = "  ".join(f"{int(F):>5}" for F in forces)
    for dn in downs:
        print(f"\nB down + out after the yank (of n), {dn:.0f} deg down, {a.yank_s} s (F N; impulse = F x {a.yank_s} s):")
        print(f"press m/s  lean m  push %W   n  | {head}")
        for p in presses:
            rs = [r for r in ok if r["press"] == p]
            cells = []
            for F in forces:
                hits = [b for r in rs for b in r["branches"] if b["F"] == F and b["down_deg"] == dn]
                dn_k, out_k = sum(b["down"] for b in hits), sum(b["out"] for b in hits)
                cells.append(f"{dn_k:>2}+{out_k:<2}")
            lean = np.mean([r["lean_mean"] for r in rs])
            push = 100 * np.mean([r["b_weight_share"] for r in rs])
            print(f"{p:>9.2f}  {lean:>6.3f}  {push:>6.0f}  {len(rs):>2}  | " + "  ".join(cells))
    outs = sum(b["out"] for r in ok for b in r["branches"])
    print(f"\n(of the falls, {outs} were out of the ring rather than down; B's pelvis to the ring along the yank: "
          f"median {np.median([r['edge'] for r in ok]):.2f} m)")


if __name__ == "__main__":
    main()
