"""Can the body do the real lifts in data/body_feats.json? A static check, no controller.

For each feat the lifter (wrestler A's human body, at the lifter's height and weight) holds the lifted one (at theirs)
clear of the clay, pressed belly to belly. A search (CMA-ES) over the lifter's sagittal posture (pelvis pitch, hips,
knees, lumbar, thoracic; ankles set so the soles lie flat) and the lifted one's lean onto them and height off the clay
finds the posture asking least of the muscles, under:
  - the lifted one's body pressed onto the lifter's (trunks, bellies and thighs, at most `--press` m into each other)
    and its lowest point at least `--clear` m off the clay;
  - the lifter's hands able to reach the lifted one's belt (shoulder to belt within `REACH` x height);
  - the pair's centre of mass over the lifter's soles (inside them by `--margin` m).

Statics, exact for a symmetric sagittal posture: the lifted one at rest, supported only by the lifter, is held by a
single vertical force (its weight) along the vertical through its centre of mass, however it is split between hands and
belly; the clay's force on the lifter, half on each sole, acts under the pair's centre of mass. So each joint's torque is
the moment of everything on its far side (the limbs' and trunk's weight, the load, the clay) about its axis. The load
enters above the lumbar joint (the belly, the hands); the thoracic joint carries all of it if the hands bear it all,
none if the belly does: both are reported ("thoracic hands" / "thoracic belly"), the search judging the belly case.

Need / capacity per joint against the muscles' fresh isometric capacity at that angle (Muscles.fresh_capacity, still,
no fatigue). Over 1 means the body cannot hold that posture at all.

  python scripts/feat_check.py [--feat ID,..] [--gens 60] [--strength lumbar_flex=1.3,...] [--out runs/feat_check]
                               [--stance two|one]

`--stance one` (2026-12-24; the feats were walked, and a step stands on one leg): the same hold on the left leg
alone, the right foot lifted clear (`--swing-clear` m) with its hip and knee bent. The whole pair's weight then
comes down through the left sole, so the pair's centre of mass must be over it side to side too (inside its
half-width by `--margin-side`), and the frontal plane counts: the search also turns the stance hip in or out, rolls the
pelvis and leans the trunk sideways (lumbar and thoracic), the lifted one following the chest; the left ankle's flexion
and inversion keep the sole flat. Reported: the stance leg's hip flexion, hip abduction, knee, ankle flexion and
inversion, the lumbar's flexion and sideways bend, the thoracic. A held stance is stricter than a slow walk's, which
passes its centre of mass between the feet and never stops over one.

`--strength JOINT=K` multiplies a joint's peak torques (both directions), to size a stronger body; every joint named in
the table (lumbar_flex, thoracic_flex, hip_flex, knee, ankle_flex) is accepted.
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import sumo  # noqa: F401  (full speed, the ladder's switches)
import numpy as np
import mujoco

G = 9.81
REACH = 0.40          # x height: shoulder to a belt grip (shoulder to grip 0.67 m at 1.80 m, plus wrapping round)
JOINTS = ("lumbar_flex", "thoracic_flex", "hip_flex", "knee", "ankle_flex")
TRUNK = ("pelvis", "abdomen", "chest", "thigh_l", "thigh_r", "head")


def build(lifter, lifted):
    from sumo.athlete import Athlete, body_for
    from sumo.env import SumoEnv
    a = Athlete(name="lifter", body=body_for(lifter["height_cm"] / 100.0, lifter["weight_kg"]))
    b = Athlete(name="lifted", body=body_for(lifted["height_cm"] / 100.0, lifted["weight_kg"]))
    env = SumoEnv("drills_simple", athletes=[a, b])      # (carry resizes B to A)
    env.reset(seed=0)
    return env


class Feat:
    def __init__(self, env, press, clear, margin, strength):
        self.env, self.m, self.d = env, env.model, mujoco.MjData(env.model)
        self.A, self.B = env.me, env.opp
        self.press, self.clear, self.margin = press, clear, margin
        m, A, B = self.m, self.A, self.B
        self.mA = float(sum(m.body_mass[b] for b in A.body_ids))
        self.mB = float(sum(m.body_mass[b] for b in B.body_ids))
        self.H = A.body.height
        mu = A.muscles
        self.peak = mu.peak.copy()
        for k, v in strength.items():
            for i, n in enumerate(A.joint_names):
                if n == k or n.startswith(k + "_"):
                    self.peak[:, i] *= v
        self.mu = mu

        def geoms(w, parts):
            ids = {m.body(w.p + p).id for p in parts if mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, w.p + p) >= 0}
            return [g for g in range(m.ngeom) if m.geom_bodyid[g] in ids and m.geom_contype[g] | m.geom_conaffinity[g]]
        self.ga, self.gb = geoms(A, TRUNK), geoms(B, TRUNK + ("shin_l", "shin_r"))
        self.feet = [m.body(A.p + f"foot_{s}").id for s in "lr"]
        self.foot_geoms = [g for g in range(m.ngeom) if m.geom_bodyid[g] in self.feet]
        self.b_ids = list(B.body_ids)
        self.belt = int(B.mawashi_geom)
        self.sh = [m.body(A.p + f"upper_arm_{s}").id for s in "lr"]
        self.jid = {n: m.joint(A.p + n).id for n in
                    ["lumbar_flex", "thoracic_flex"] + [f"{j}_{s}" for j in ("hip_flex", "knee", "ankle_flex") for s in "lr"]}
        self.lumbar_body = m.body(A.p + "abdomen").id

    # ------------------------------------------------------------------ posing
    def pose_a(self, p, hip, knee, lumbar, thoracic, ankle=0.0):
        A, d, m = self.A, self.d, self.m
        q = dict(lumbar_flex=lumbar, thoracic_flex=thoracic)
        for s in "lr":
            q.update({f"hip_flex_{s}": hip, f"knee_{s}": knee, f"ankle_flex_{s}": ankle,
                      f"shoulder_flex_{s}": 1.1, f"elbow_{s}": 0.6})
        A.set_pose(d, q, xy=(0.0, 0.0), yaw=0.0, pitch=p)
        mujoco.mj_kinematics(m, d)

    def flat_feet(self, p, hip, knee, lumbar, thoracic):
        """Ankles so the soles lie flat (the foot's forward axis level), then the soles on the clay."""
        m, d = self.m, self.d

        def tilt(a):
            self.pose_a(p, hip, knee, lumbar, thoracic, a)
            return float(d.xmat[self.feet[0]].reshape(3, 3)[2, 0])
        a0, a1 = 0.0, 0.2
        t0, t1 = tilt(a0), tilt(a1)
        for _ in range(4):
            if abs(t1 - t0) < 1e-9:
                break
            a0, a1, t0 = a1, a1 - t1 * (a1 - a0) / (t1 - t0), t1
            t1 = tilt(a1)
        lo, hi = self.A.q_lo[self.A.joint_names.index("ankle_flex_l")], self.A.q_hi[self.A.joint_names.index("ankle_flex_l")]
        ok = lo - 1e-6 <= a1 <= hi + 1e-6
        self.pose_a(p, hip, knee, lumbar, thoracic, float(np.clip(a1, lo, hi)))
        self.rest(self.A, self.foot_geoms)
        return ok

    def rest(self, w, gs, z=0.0):
        from sumo.wrestler import geom_low
        m, d = self.m, self.d
        mujoco.mj_kinematics(m, d)
        low = min(geom_low(m, d, g) for g in gs)
        d.qpos[w.root_q + 2] += z - low
        mujoco.mj_kinematics(m, d)

    def place_b(self, theta, clear):
        """The lifted one upright in its rest pose, leaned `theta` toward the lifter, lowest point `clear` up,
        slid in along x until its trunk presses `press` into the lifter's. Returns False if it can't touch."""
        from sumo.wrestler import geom_low
        B, d, m = self.B, self.d, self.m
        qa = d.qpos.copy()

        def at(x):
            d.qpos[:] = qa
            B.set_pose(d, {}, xy=(x, 0.0), yaw=np.pi, pitch=theta)
            mujoco.mj_kinematics(m, d)
            low = min(geom_low(m, d, g) for g in range(m.ngeom) if m.geom_bodyid[g] in self.b_ids)
            d.qpos[B.root_q + 2] += clear - low
            mujoco.mj_kinematics(m, d)
            mujoco.mj_collision(m, d)
            return self.gap()
        lo, hi = 0.2, 2.5
        if at(hi) < 0:
            return False
        for _ in range(18):
            mid = 0.5 * (lo + hi)
            if at(mid) < -self.press:
                lo = mid
            else:
                hi = mid
        at(hi)
        return True

    def gap(self):
        m, d = self.m, self.d
        best = 10.0
        ft = np.zeros(6)
        for ga in self.ga:
            for gb in self.gb:
                best = min(best, mujoco.mj_geomDistance(m, d, ga, gb, 0.5, ft))
        return best

    # ------------------------------------------------------------------ statics
    def torques(self):
        """{joint: (need N m along its axis, capacity N m that way)}, thoracic as hands / belly, and the pair's CoP."""
        m, d = self.m, self.d
        mujoco.mj_comPos(m, d)
        A = self.A
        cb = d.subtree_com[self.B.b["pelvis"]].copy()
        ca = d.subtree_com[A.b["pelvis"]].copy()
        com = (self.mA * ca + self.mB * cb) / (self.mA + self.mB)
        W = (self.mA + self.mB) * G
        WB = self.mB * G
        q = d.qpos[A.qadr].copy()
        cap, _ = self.mu.fresh_capacity(q, np.zeros_like(q))
        cap = cap / self.mu.peak * self.peak           # --strength
        sole = {f: float(np.mean([d.geom_xpos[g][1] for g in self.foot_geoms if m.geom_bodyid[g] == f])) for f in self.feet}

        def subtree(body):
            out, stack = [], [body]
            while stack:
                b = stack.pop()
                out.append(b)
                stack += [c for c in range(m.nbody) if m.body_parentid[c] == b and c != b]
            return out

        def need(jname, load_on):
            j = self.jid[jname]
            p, a = d.xanchor[j], d.xaxis[j]
            bodies = subtree(m.jnt_bodyid[j])
            mom = 0.0
            for b in bodies:
                mom += float(np.cross(d.xipos[b] - p, (0, 0, -m.body_mass[b] * G)) @ a)
            if load_on:
                mom += float(np.cross(np.array([cb[0], cb[1], p[2]]) - p, (0, 0, -WB)) @ a)
            for f in self.feet:
                if f in bodies:
                    mom += float(np.cross(np.array([com[0], sole[f], 0.0]) - p, (0, 0, 0.5 * W)) @ a)
            tau = -mom
            i = A.joint_names.index(jname)
            return tau, float(cap[0, i] if tau >= 0 else cap[1, i])
        out = {"lumbar_flex": need("lumbar_flex", True),
               "thoracic hands": need("thoracic_flex", True), "thoracic belly": need("thoracic_flex", False)}
        for jn in ("hip_flex", "knee", "ankle_flex"):
            out[jn] = need(jn + "_l", False)     # (the load enters above: the leg side has the clay's force instead)
        return out, com

    def support(self, com):
        """How far the pair's centre of mass is inside the soles' fore-aft span (m; < 0 outside)."""
        from sumo.wrestler import geom_low  # noqa
        m, d = self.m, self.d
        xs = []
        for g in self.foot_geoms:
            r = d.geom_xmat[g].reshape(3, 3)
            hs = m.geom_size[g]
            for sx in (-1, 1):
                xs.append(float((d.geom_xpos[g] + r[:, 0] * sx * hs[0])[0]))
        return min(com[0] - min(xs), max(xs) - com[0])

    def reach(self):
        d = self.d
        belt = d.geom_xpos[self.belt]
        return max(float(np.linalg.norm(belt - d.xpos[s])) for s in self.sh) - REACH * self.H

    # ------------------------------------------------------------------ search
    BOUNDS = np.array([[-0.6, 0.4],    # pelvis pitch (rad, + forward)
                       [-0.3, 1.6],    # hip flex
                       [0.0, 1.6],     # knee
                       [-0.5, 0.6],    # lumbar flex
                       [-0.3, 0.4],    # thoracic flex
                       [-0.1, 0.5],    # lifted one's lean toward the lifter
                       [0.0, 0.25]])   # extra clearance over --clear

    def evaluate(self, x):
        x = np.clip(x, self.BOUNDS[:, 0], self.BOUNDS[:, 1])
        p, hip, knee, lum, tho, theta, extra = x
        pen = 0.0
        if not self.flat_feet(p, hip, knee, lum, tho):
            pen += 1.0
        if not self.place_b(theta, self.clear + extra):
            return 50.0, None
        t, com = self.torques()
        ratios = {k: abs(v[0]) / max(v[1], 1e-6) for k, v in t.items()}
        worst = max(v for k, v in ratios.items() if k != "thoracic hands")
        sup = self.support(com) - self.margin
        rch = self.reach()
        pen += 20.0 * max(0.0, -sup) + 20.0 * max(0.0, rch)
        ahead = float(com[0] - self.d.xanchor[self.jid["ankle_flex_l"]][0])
        if self.cop_ahead is not None:
            pen += 20.0 * max(0.0, self.cop_ahead - ahead)
        return worst + pen, dict(x=x.tolist(), ratios=ratios, torques={k: [round(v[0], 1), round(v[1], 1)] for k, v in t.items()},
                                 support=round(sup + self.margin, 3), cop_ahead_ankle=round(ahead, 3), reach_over=round(rch, 3), penalty=round(pen, 3))


class OneLeg(Feat):
    """The hold on the left leg alone (`--stance one`)."""
    BOUNDS = np.vstack([Feat.BOUNDS,
                        [[-0.35, 0.35],    # stance hip abduction (rad, + out)
                         [-0.3, 0.3],      # pelvis roll (rad)
                         [-0.4, 0.4],      # trunk sideways: lumbar_lat (thoracic_lat half of it)
                         [0.1, 0.9],       # swing hip flex over the stance's
                         [0.2, 1.4]]])     # swing knee over the stance's
    swing_clear = 0.03
    margin_side = 0.015

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        m, A = self.m, self.A
        for n in ("hip_abd_l", "ankle_inv_l", "lumbar_lat", "hip_abd_r"):
            self.jid[n] = m.joint(A.p + n).id
        self.stance = self.feet[0]
        self.stance_geoms = [g for g in self.foot_geoms if m.geom_bodyid[g] == self.stance]
        self.swing_geoms = [g for g in self.foot_geoms if m.geom_bodyid[g] == self.feet[1]]
        self.chest = m.body(A.p + "chest").id

    def pose_1(self, x, af, ai):
        p, hip, knee, lum, tho, theta, extra, abd, roll, lat, shf, skn = x
        A, d, m = self.A, self.d, self.m
        q = dict(lumbar_flex=lum, thoracic_flex=tho, lumbar_lat=lat, thoracic_lat=0.5 * lat,
                 hip_flex_l=hip, knee_l=knee, ankle_flex_l=af, hip_abd_l=abd, ankle_inv_l=ai,
                 hip_flex_r=hip + shf, knee_r=knee + skn, ankle_flex_r=0.0, hip_abd_r=0.0)
        for sd in "lr":
            q.update({f"shoulder_flex_{sd}": 1.1, f"elbow_{sd}": 0.6})
        qy, qp, qr, t, quat = (np.array([1.0, 0, 0, 0]), np.array([np.cos(p / 2), 0, np.sin(p / 2), 0]),
                               np.array([np.cos(roll / 2), np.sin(roll / 2), 0, 0]), np.zeros(4), np.zeros(4))
        mujoco.mju_mulQuat(t, qy, qp)
        mujoco.mju_mulQuat(quat, t, qr)
        A.set_pose(d, q, xy=(0.0, 0.0), pitch=p, quat=quat)
        mujoco.mj_kinematics(m, d)

    def flat_stance(self, x):
        """The stance ankle's flexion and inversion so its sole lies flat (two secant passes each), on the clay."""
        A, d = self.A, self.d
        lo = {n: A.q_lo[A.joint_names.index(n)] for n in ("ankle_flex_l", "ankle_inv_l")}
        hi = {n: A.q_hi[A.joint_names.index(n)] for n in ("ankle_flex_l", "ankle_inv_l")}
        af, ai = 0.0, 0.0

        def tilt(af, ai, k):
            self.pose_1(x, af, ai)
            return float(d.xmat[self.stance].reshape(3, 3)[2, k])
        for _ in range(3):
            for k in (0, 1):
                a0 = af if k == 0 else ai
                a1 = a0 + 0.1
                t0, t1 = tilt(*((a0, ai) if k == 0 else (af, a0)), k), tilt(*((a1, ai) if k == 0 else (af, a1)), k)
                for _ in range(3):
                    if abs(t1 - t0) < 1e-9:
                        break
                    a0, a1, t0 = a1, a1 - t1 * (a1 - a0) / (t1 - t0), t1
                    t1 = tilt(*((a1, ai) if k == 0 else (af, a1)), k)
                if k == 0:
                    af = a1
                else:
                    ai = a1
        ok = lo["ankle_flex_l"] - 1e-6 <= af <= hi["ankle_flex_l"] + 1e-6 and lo["ankle_inv_l"] - 1e-6 <= ai <= hi["ankle_inv_l"] + 1e-6
        self.pose_1(x, float(np.clip(af, lo["ankle_flex_l"], hi["ankle_flex_l"])),
                    float(np.clip(ai, lo["ankle_inv_l"], hi["ankle_inv_l"])))
        self.rest(self.A, self.stance_geoms)
        return ok

    def torques(self):
        m, d = self.m, self.d
        mujoco.mj_comPos(m, d)
        A = self.A
        cb = d.subtree_com[self.B.b["pelvis"]].copy()
        ca = d.subtree_com[A.b["pelvis"]].copy()
        com = (self.mA * ca + self.mB * cb) / (self.mA + self.mB)
        W, WB = (self.mA + self.mB) * G, self.mB * G
        q = d.qpos[A.qadr].copy()
        cap, _ = self.mu.fresh_capacity(q, np.zeros_like(q))
        cap = cap / self.mu.peak * self.peak

        def subtree(body):
            out, stack = [], [body]
            while stack:
                b = stack.pop()
                out.append(b)
                stack += [c for c in range(m.nbody) if m.body_parentid[c] == b and c != b]
            return out

        def need(jname, load_on):
            j = self.jid[jname]
            p, a = d.xanchor[j], d.xaxis[j]
            bodies = subtree(m.jnt_bodyid[j])
            mom = sum(float(np.cross(d.xipos[b] - p, (0, 0, -m.body_mass[b] * G)) @ a) for b in bodies)
            if load_on:
                mom += float(np.cross(np.array([cb[0], cb[1], p[2]]) - p, (0, 0, -WB)) @ a)
            if self.stance in bodies:          # the clay's whole force, under the pair's centre of mass
                mom += float(np.cross(np.array([com[0], com[1], 0.0]) - p, (0, 0, W)) @ a)
            tau = -mom
            i = A.joint_names.index(jname)
            return tau, float(cap[0, i] if tau >= 0 else cap[1, i])
        out = {"lumbar_flex": need("lumbar_flex", True), "lumbar_lat": need("lumbar_lat", True),
               "thoracic hands": need("thoracic_flex", True), "thoracic belly": need("thoracic_flex", False)}
        for jn in ("hip_flex_l", "hip_abd_l", "knee_l", "ankle_flex_l", "ankle_inv_l"):
            out[jn] = need(jn, False)
        return out, com

    def support(self, com):
        """How far the pair's centre of mass is inside the stance sole, fore-aft and side to side (m; < 0 outside),
        each less its margin; the smaller."""
        m, d = self.m, self.d
        g = self.stance_geoms[0]
        r, hs = d.geom_xmat[g].reshape(3, 3), m.geom_size[g]
        rel = (com - d.geom_xpos[g]) @ r
        fore = hs[0] - abs(rel[0]) - self.margin
        side = hs[1] - abs(rel[1]) - self.margin_side
        return min(fore, side), float(rel[1])

    def evaluate(self, x):
        from sumo.wrestler import geom_low
        x = np.clip(x, self.BOUNDS[:, 0], self.BOUNDS[:, 1])
        pen = 0.0
        if not self.flat_stance(x):
            pen += 1.0
        swing = min(geom_low(self.m, self.d, g) for g in self.swing_geoms)
        pen += 20.0 * max(0.0, self.swing_clear - swing)
        # the lifted one leaned onto the chest, slid sideways with it
        y_chest = float(self.d.xpos[self.chest][1])
        if not self.place_b(float(x[5]), self.clear + float(x[6])):
            return 50.0, None
        self.d.qpos[self.B.root_q + 1] += y_chest
        mujoco.mj_kinematics(self.m, self.d)
        t, com = self.torques()
        ratios = {k: abs(v[0]) / max(v[1], 1e-6) for k, v in t.items()}
        worst = max(v for k, v in ratios.items() if k != "thoracic hands")
        sup, side = self.support(com)
        rch = self.reach()
        pen += 20.0 * max(0.0, -sup) + 20.0 * max(0.0, rch)
        return worst + pen, dict(x=x.tolist(), ratios=ratios, torques={k: [round(v[0], 1), round(v[1], 1)] for k, v in t.items()},
                                 support=round(sup, 3), com_side=round(side, 3), swing_clear=round(swing, 3),
                                 reach_over=round(rch, 3), penalty=round(pen, 3))


def search(feat, gens, popsize, seed):
    import cma
    x0 = np.array([0.0, 0.5, 0.6, 0.0, 0.0, 0.15, 0.05])
    if isinstance(feat, OneLeg):
        x0 = np.concatenate([x0, [0.0, 0.0, 0.0, 0.4, 0.6]])
    sig = 0.25
    es = cma.CMAEvolutionStrategy(x0, sig, {"bounds": [feat.BOUNDS[:, 0].tolist(), feat.BOUNDS[:, 1].tolist()],
                                            "popsize": popsize, "seed": seed, "verbose": -9})
    best = (1e9, None)
    for _ in range(gens):
        xs = es.ask()
        fs = []
        for x in xs:
            f, info = feat.evaluate(np.asarray(x))
            fs.append(f)
            if f < best[0] and info is not None:
                best = (f, info)
        es.tell(xs, fs)
    return best


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--feat", default="", help="ids from data/body_feats.json (default: all)")
    ap.add_argument("--gens", type=int, default=None, help="CMA-ES generations (60 on two feet, 150 on one)")
    ap.add_argument("--popsize", type=int, default=16)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--press", type=float, default=0.03, help="m the trunks may press into each other (soft bellies)")
    ap.add_argument("--clear", type=float, default=0.05, help="m the lifted one's lowest point is off the clay, at least")
    ap.add_argument("--margin", type=float, default=0.03, help="m the pair's centre of mass is inside the soles, at least")
    ap.add_argument("--cop-ahead", type=float, default=None, help="m the pair's centre of mass must be ahead of the ankles")
    ap.add_argument("--strength", default="", help="JOINT=K,... peak torque multipliers (lumbar_flex=1.4)")
    ap.add_argument("--stance", choices=("two", "one"), default="two", help="both feet, or the left leg alone (a step)")
    ap.add_argument("--swing-clear", type=float, default=0.03, help="m the lifted foot is off the clay (--stance one)")
    ap.add_argument("--margin-side", type=float, default=0.015,
                    help="m the pair's centre of mass is inside the stance sole's half-width (--stance one)")
    ap.add_argument("--out", default=os.path.join(ROOT, "runs", "feat_check"))
    args = ap.parse_args()
    if args.gens is None:
        args.gens = 150 if args.stance == "one" else 60
    from sumo.full_speed import lower_priority
    lower_priority()
    feats = json.load(open(os.path.join(ROOT, "data", "body_feats.json")))["feats"]
    want = set(filter(None, args.feat.split(",")))
    strength = {k: float(v) for k, v in (kv.split("=") for kv in filter(None, args.strength.split(",")))}
    os.makedirs(args.out, exist_ok=True)
    tag = "_".join(f"{k}{v:g}" for k, v in sorted(strength.items())) or "base"
    if args.cop_ahead is not None:
        tag += f"_ahead{args.cop_ahead:g}"
    if args.stance == "one":
        tag += "_one_leg"
    rows = []
    for ft in feats:
        if want and ft["id"] not in want:
            continue
        env = build(ft["lifter"], ft["lifted"])
        if args.stance == "one":
            f = OneLeg(env, args.press, args.clear, args.margin, strength)
            f.swing_clear, f.margin_side = args.swing_clear, args.margin_side
        else:
            f = Feat(env, args.press, args.clear, args.margin, strength)
            f.cop_ahead = args.cop_ahead
        score, info = search(f, args.gens, args.popsize, args.seed)
        info.update(id=ft["id"], score=round(score, 3), lifter_kg=round(f.mA, 1), lifted_kg=round(f.mB, 1), strength=strength)
        rows.append(info)
        with open(os.path.join(args.out, f"{ft['id']}_{tag}.json"), "w") as fh:
            json.dump(info, fh, indent=1)
        r = info["ratios"]
        where = (f"CoM ahead of ankle {info['cop_ahead_ankle']:+.3f}" if "cop_ahead_ankle" in info
                 else f"CoM side {info['com_side']:+.3f}  swing foot {info['swing_clear']:.3f}")
        print(f"{ft['id']:28s} lifted/lifter {f.mB / f.mA:4.2f}  worst {score:5.2f}  "
              + "  ".join(f"{k} {v:4.2f}" for k, v in r.items())
              + f"  {where}  support {info['support']:+.3f}  reach over {info['reach_over']:+.3f}", flush=True)
        names = "pelvis, hip, knee, lumbar, thoracic, lean, clear+" + (
            ", hip abd, roll, trunk side, swing hip+, swing knee+" if args.stance == "one" else "")
        print(f"   posture ({names}):", [round(v, 2) for v in info["x"]],
              " torques N m (need, capacity):", info["torques"], flush=True)


if __name__ == "__main__":
    main()
