"""Toe lab: does a passive toe hinge let the bodies crouch heel-up, where the box sole can't?

    .venv\\Scripts\\python.exe scripts\\toe_lab.py [--bodies median,giant,tiny] [--heights 0.7,0.6,0.5,0.4]
        [--k 0.2] [--seconds 5] [--record DIR]

For each body and hip height (x standing), a heel-up crouch is found kinematically: toes flat on the clay, the heel
raised, the pelvis pitched so the toes lie level, the feet together at the standing stance, the centre of mass over
the ball of the foot (where the hinge's spring balances the
load: k alpha / (W / 2) ahead of the hinge, inside the toes), the trunk as upright as that allows.
That pose is then held in physics with the joint targets frozen (no policy, no IK; shikiri.py's hold, HOLD_EFFORT),
from 4 starts (one exact, three with noise), twice: on the prototype's split foot (sumo/body.py TOES) and on today's
box sole, which stands on its front edge. Per run: held (nothing but the feet down, little drift), how long until
something else touched, the hips' sag and the centre of mass's drift. `--k` sets the hinge's spring (N m/rad per kg).
docs/experiments.md "Toes: can the bodies crouch heel-up?" has the findings.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import mujoco  # noqa: E402
import numpy as np  # noqa: E402

import sumo  # noqa: E402,F401
from sumo import body, roster  # noqa: E402
from sumo.env import SumoEnv  # noqa: E402
from sumo.shikiri import HOLD_EFFORT  # noqa: E402

MARGIN = 0.01        # m the centre of mass keeps inside the ball's support
HEEL_MIN = 0.03      # m: the heel at least this far up (a real heel-up crouch, not a flat foot tipped)
# the balance loop (hold's `balance`): the ankles' targets move with the centre of mass's offset from the support's
# middle (rad/m) and its speed (rad per m/s), an ankle strategy a policy could learn; the feet at full effort
BAL_K, BAL_D, BAL_CAP = 4.0, 0.8, 0.5
BAL_EFFORT = 1.0     # every effector's effort under the loop (the knees sagged 10 deg at HOLD_EFFORT heel-up)


def make_env(name: str, toes: dict | None):
    body.TOES = toes
    try:
        env = SumoEnv(stage="stand", athletes=[roster.body_named(name)])
        env.reset(seed=0)
    finally:
        body.TOES = None
    return env


class Kin:
    """Kinematics of one body on the split foot: heel-up crouches."""

    def __init__(self, env):
        self.env, self.w, self.m = env, env.me, env.model
        self.d = mujoco.MjData(self.m)
        w = self.w
        self.j = {n: i for i, n in enumerate(w.joint_names)}
        self.q0 = np.array(w.q_nom, dtype=float)
        for n, i in self.j.items():
            if not n.startswith(("shoulder", "elbow")):
                self.q0[i] = 0.0
        self.toe_q = [self.m.jnt_qposadr[self.m.joint(f"a_toe_{s}").id] for s in "lr"]
        self.rear = [self.m.geom(f"a_foot_{s}").id for s in "lr"]
        self.toes = [self.m.geom(f"a_toes_{s}").id for s in "lr"]
        self.hip_z0 = None
        self.hip_z0 = self.pose({}, 0.0)["hip"]

    def _set(self, q, pitch, alpha):
        m, d, r = self.m, self.d, self.w.root_q
        d.qpos[:] = m.qpos0
        d.qpos[r:r + 3] = 0.0
        d.qpos[r + 3:r + 7] = (np.cos(pitch / 2), 0.0, np.sin(pitch / 2), 0.0)
        d.qpos[self.w.qadr] = q
        d.qpos[self.toe_q] = alpha
        mujoco.mj_kinematics(m, d)

    def _corners(self, g, bottom=True):
        m, d = self.m, self.d
        R, s = d.geom_xmat[g].reshape(3, 3), m.geom_size[g]
        c = np.array([[a, b, -1.0] for a in (-1, 1) for b in (-1, 1)]) * s
        return d.geom_xpos[g] + c @ R.T

    def pose(self, set_q: dict, alpha: float) -> dict:
        """Joints `set_q` (both legs alike), toes extended `alpha` rad, the pelvis pitched so the toes lie level."""
        q = self.q0.copy()
        for n, v in set_q.items():
            q[self.j[n]] = v
        self._set(q, 0.0, alpha)
        R = self.d.geom_xmat[self.toes[0]].reshape(3, 3)
        pitch = -float(np.arctan2(-R[2, 0], R[0, 0]))
        self._set(q, pitch, alpha)
        R = self.d.geom_xmat[self.toes[0]].reshape(3, 3)
        if abs(R[2, 0]) > 1e-3:
            pitch += 2 * float(np.arcsin(np.clip(R[2, 0], -1, 1)))
            self._set(q, pitch, alpha)
        mujoco.mj_comPos(self.m, self.d)
        toes = np.concatenate([self._corners(g) for g in self.toes])
        rear = np.concatenate([self._corners(g) for g in self.rear])
        floor = toes[:, 2].min()
        back = rear[rear[:, 0] < rear[:, 0].mean()]
        heel = float(back[:, 2].min() - floor)          # the heel (the rear foot's back corners) over the clay
        front = rear[rear[:, 0] > rear[:, 0].mean()]    # (its front corners: the ball, on the clay with the toes)
        x0, x1 = float(front[:, 0].min()), float(toes[:, 0].max())   # support: the ball (rear foot's front) to the toe tips
        com = self.d.subtree_com[self.w.b["pelvis"]]
        # where the toes' spring holds the heel up: each foot's load (half the weight) that far ahead of its hinge
        # balances the spring's torque k alpha (d = k alpha / (W / 2)); nearer the hinge the heel drops, further the
        # toes extend until it's there (or they run out)
        hinge = float(np.mean([self.d.xpos[self.m.body(f"a_toe_{s}").id][0] for s in "lr"]))
        kj = float(self.m.jnt_stiffness[self.m.joint("a_toe_l").id])
        W = float(self.m.body_subtreemass[self.w.b["pelvis"]]) * 9.81
        spot = hinge + kj * alpha / (0.5 * W)
        hipz = 0.5 * sum(self.d.xanchor[self.m.joint(f"a_hip_flex_{s}").id][2] for s in "lr") - floor
        up = self.d.xmat[self.w.b["chest"]].reshape(3, 3)[:, 2]
        return {"hip": hipz, "frac": hipz / self.hip_z0 if self.hip_z0 else 1.0, "pitch": pitch, "q": q,
                "alpha": alpha, "com_in": min(com[0] - x0, x1 - com[0]), "com_mid": abs(com[0] - spot), "spot_in": x1 - spot,
                "heel": heel, "lean": float(np.degrees(np.arctan2(up[0], up[2])))}


def find_crouch(K: Kin, frac: float, tol: float = 0.02):
    """The heel-up crouch nearest hip height `frac` (within tol): centre of mass over the ball, nearest its middle, the
    trunk as upright as that allows, the heel at least 1 cm up."""
    w = K.w
    hi = lambda n: w.q_hi[K.j[n]]      # noqa: E731
    lo = lambda n: w.q_lo[K.j[n]]      # noqa: E731
    best = None
    for knee in np.arange(0.3, hi("knee_l") + 1e-9, 0.05):
        for ank in np.arange(lo("ankle_flex_l"), hi("ankle_flex_l") + 1e-9, 0.05):
            for alpha in np.arange(0.2, 1.2 + 1e-9, 0.05):
                legs = {"knee_l": knee, "knee_r": knee, "ankle_flex_l": ank, "ankle_flex_r": ank}
                r0 = K.pose(legs, alpha)
                if abs(r0["frac"] - frac) > tol or r0["heel"] < HEEL_MIN:
                    continue
                for hip in np.arange(0.0, hi("hip_flex_l") + 1e-9, 0.1):
                    for sp in (0.0, 0.5, 1.0):
                        qs = {**legs, "hip_flex_l": hip, "hip_flex_r": hip, "lumbar_flex": sp * hi("lumbar_flex"),
                              "thoracic_flex": sp * hi("thoracic_flex"),
                              "shoulder_flex_l": 1.2, "shoulder_flex_r": 1.2}
                        r = K.pose(qs, alpha)
                        if r["com_in"] < MARGIN or r["spot_in"] < MARGIN:
                            continue
                        cost = r["com_mid"] + 0.002 * abs(r["lean"])
                        if best is None or cost < best[0]:
                            best = (cost, r)
    return None if best is None else best[1]


def support_x(m, d, w):
    """(back, front) x of the feet's support under the clay-touching parts: the lowest geom corners within 5 mm."""
    pts = []
    for g in [int(x) for x in w.foot_geoms] + [m.geom(f"a_toes_{s}").id for s in "lr" if mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, "a_toes_l") >= 0]:
        R, sz = d.geom_xmat[g].reshape(3, 3), m.geom_size[g]
        c = np.array([[a, b, cc] for a in (-1, 1) for b in (-1, 1) for cc in (-1, 1)]) * sz
        pts.append(d.geom_xpos[g] + c @ R.T)
    P = np.concatenate(pts)
    low = P[P[:, 2] < P[:, 2].min() + 0.005]
    return float(low[:, 0].min()), float(low[:, 0].max())


def hold(env, q: np.ndarray, pitch: float, alpha: float, seconds: float, seeds=(None, 0, 1, 2), noise: float = 0.03,
         record=None, balance: bool = True):
    """shikiri.hold on either foot: the pose (toes at alpha if there are toes), joint targets frozen. Per start: what
    else touched the clay and when, the hips' sag, the centre of mass's drift, the end speed."""
    m, d, w = env.model, env.data, env.me
    toe_j = [j for j in range(m.njnt) if m.joint(j).name.startswith("a_toe_")]
    feet = {int(g) for g in w.foot_geoms} | {m.geom(f"a_toes_{s}").id for s in "lr" if toe_j}
    others = {int(g) for g in w.geoms} - feet
    qd = {n: float(v) for n, v in zip(w.joint_names, q)}
    plan, out = w.plan, []
    try:
        w.plan = lambda _d: None
        for sd in seeds:
            env.reset(seed=0)
            for j in toe_j:
                d.qpos[m.jnt_qposadr[j]] = alpha
            rng = np.random.default_rng(sd) if sd is not None else None
            w.set_pose(d, qd, pitch=pitch, noise=noise if rng is not None else 0.0, rng=rng)
            w.effort[:] = HOLD_EFFORT
            mujoco.mj_forward(m, d)
            pel = w.b["pelvis"]
            z0, c0 = float(d.xpos[pel][2]), d.subtree_com[pel].copy()
            touched, at, frames = set(), None, []
            ank = [w.joint_names.index(f"ankle_flex_{s}") for s in "lr"]
            q_ank = w.q_des[ank].copy()
            if balance:
                w.effort[:] = BAL_EFFORT
                x0s, x1s = support_x(m, d, w)
                ref = float(d.subtree_com[pel][0]) - 0.5 * (x0s + x1s)     # where the pose put it over the support
            for k in range(int(round(seconds / env.dt))):
                if balance:                   # the ankle strategy: targets move with the centre of mass's offset
                    mujoco.mj_subtreeVel(m, d)
                    x0s, x1s = support_x(m, d, w)
                    err = float(d.subtree_com[pel][0]) - 0.5 * (x0s + x1s) - ref
                    u = float(np.clip(BAL_K * err + BAL_D * d.subtree_linvel[pel][0], -BAL_CAP, BAL_CAP))
                    w.q_des[ank] = np.clip(q_ank - u, w.q_lo[ank], w.q_hi[ank])
                w.begin_step(d)
                for _ in range(env.cfg.frame_skip):
                    d.qfrc_applied[:] = 0.0
                    w.actuate(d, env.cfg.timestep)
                    mujoco.mj_step(m, d)
                    for i in range(d.ncon):
                        c = d.contact[i]
                        for a, b in ((c.geom1, c.geom2), (c.geom2, c.geom1)):
                            if b == env.floor and a in others:
                                if not touched:
                                    at = (k + 1) * env.dt
                                touched.add(m.geom(a).name[2:])
                w.end_step(env.dt)
                if record is not None:
                    frames.append(d.qpos.copy())
            mujoco.mj_forward(m, d)
            mujoco.mj_subtreeVel(m, d)
            r = {"seed": sd, "touched": sorted(touched), "at": at, "dz": float(d.xpos[pel][2]) - z0,
                 "dcom": float(np.linalg.norm(d.subtree_com[pel][:2] - c0[:2])),
                 "v_end": float(np.linalg.norm(d.subtree_linvel[pel]))}
            r["held"] = not touched and abs(r["dz"]) < 0.05 and r["v_end"] < 0.05
            out.append(r)
            if record is not None:
                record(sd, frames)
    finally:
        w.plan = plan
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bodies", default="tiny,median,giant")
    ap.add_argument("--heights", default="0.7,0.6,0.5,0.4")
    ap.add_argument("--k", type=float, default=0.2, help="the toe hinge's spring, N m/rad per kg of body")
    ap.add_argument("--c", type=float, default=0.02, help="its damping, N m s/rad per kg")
    ap.add_argument("--seconds", type=float, default=5.0)
    ap.add_argument("--frozen", action="store_true", help="no balance loop: the joint targets frozen")
    ap.add_argument("--out", default=os.path.join("runs", "toe_lab", "results.json"))
    a = ap.parse_args()
    toes = {"k": a.k, "c": a.c}
    rows = []
    print("body         height  knee ankle  toes  hip  lean   heel | toes: held, first touch        | box sole: held, first touch")
    for name in a.bodies.split(","):
        env_t, env_b = make_env(name, toes), make_env(name, None)
        K = Kin(env_t)
        for frac in [float(x) for x in a.heights.split(",")]:
            p = find_crouch(K, frac)
            if p is None:
                print(f"{name:12s} {frac:.2f}   no heel-up crouch with the centre of mass over the ball")
                continue
            q, dq = p["q"], {n: float(np.degrees(p["q"][K.j[n]])) for n in ("knee_l", "ankle_flex_l", "hip_flex_l")}
            res = {}
            for tag, env in (("toes", env_t), ("box", env_b)):
                res[tag] = hold(env, q, p["pitch"], p["alpha"], a.seconds, balance=not a.frozen)

            def summ(rs):
                held = sum(r["held"] for r in rs)
                ats = [r["at"] for r in rs if r["at"] is not None]
                what = sorted({t for r in rs for t in r["touched"]})
                return (f"{held}/{len(rs)}, " + (f"{min(ats):.2f} s {','.join(what)[:22]}" if ats else "none")).ljust(30)
            print(f"{name:12s} {p['frac']:.2f}  {dq['knee_l']:5.0f} {dq['ankle_flex_l']:5.0f} {np.degrees(p['alpha']):5.0f}"
                  f" {dq['hip_flex_l']:4.0f} {p['lean']:5.0f} {100 * p['heel']:4.1f}cm | {summ(res['toes'])} | {summ(res['box'])}",
                  flush=True)
            rows.append({"body": name, "frac": p["frac"], "alpha": p["alpha"], "pitch": p["pitch"],
                         "q": dict(zip(K.w.joint_names, map(float, q))), "lean": p["lean"], "heel": p["heel"], **res})
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w") as fh:
        json.dump({"toes": toes, "rows": rows}, fh, indent=1)
    print("wrote", a.out)


if __name__ == "__main__":
    main()
