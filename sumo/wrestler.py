"""One simulated rikishi: index bookkeeping, target-based controller, grip.

The policy never commands joints directly. Each control step it sets:

  * a position target for each end effector (hands, feet, head), expressed in
    the wrestler's *heading frame* (origin at the waist root, gravity-aligned,
    rotated by the pelvis yaw),
  * an effort level per effector (how hard to pursue that target),
  * grip strength per hand,
  * torso twist, gaze direction (yaw/pitch), foot orientation, pelvis pitch.

Once per control step, damped-least-squares IK turns those targets into desired
joint angles (relative to the current pelvis tilt). Every physics step a joint
PD (stiffness scaled by effort) produces desired torques, and the muscle model
clips them to what the joints can physically produce, so reaching with a
straight arm or pushing from a deep squat is naturally weaker.
"""
from __future__ import annotations

import mujoco
import numpy as np

from .body import EFFECTORS, SIDES, joint_list
from .config import SimConfig
from .muscles import MuscleModel

N_ACTIONS = 32
A_TARGETS = slice(0, 15)
A_EFFORT = slice(15, 20)
A_GRIP = slice(20, 22)
A_TWIST = 22
A_GAZE = slice(23, 25)
A_FOOT = (slice(25, 28), slice(28, 31))
A_PELVIS = 31

# Target boxes in the heading frame are centred on where each effector sits in
# the neutral pose (so action 0 = "hold neutral stance"); half-range per axis for
# a 1.80 m body, scaled by height.
TARGET_HALF = {
    "hand": np.array([0.65, 0.55, 0.85]), "foot": np.array([0.50, 0.30, 0.25]),
    "head": np.array([0.45, 0.35, 0.25]),
}


# Joint PD: stiffness = KP_PER_PEAK * (peak torque) per radian at full effort,
# so a ~0.25 rad error asks for the joint's full strength. Effort scales it down.
KP_PER_PEAK = 4.0
KD_RATIO = 0.06            # kd = KD_RATIO * kp  (seconds)
EFFORT_FLOOR = 0.2         # stiffness fraction at effort 0
# Max speed at which targets can move (the policy's commands are slew-limited so a
# jump in the action doesn't teleport the IK solution). m/s for hands/feet/head.
TARGET_SPEED = np.array([4.0, 4.0, 2.5, 2.5, 1.5])
ANGLE_SPEED = 6.0          # rad/s for gaze / foot orientation / twist / pelvis pitch
IK_ITERS = 4
IK_DAMPING = 0.05
GAZE_RANGE = np.array([1.2, 0.8])         # yaw, pitch (rad)
FOOT_RANGE = np.array([0.6, 0.5, 0.35])   # yaw, pitch, roll (rad)
TWIST_RANGE = 0.5
PELVIS_PITCH_RANGE = 0.6                # forward/back pelvis tilt target (rad)


def rotz(a: float) -> np.ndarray:
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def roty(a: float) -> np.ndarray:
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])


def rotx(a: float) -> np.ndarray:
    c, s = np.cos(a), np.sin(a)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]])


_I1, _I2 = [1, 2, 0], [2, 0, 1]


def orientation_error(R_cur: np.ndarray, R_des: np.ndarray) -> np.ndarray:
    """Small-angle rotation vector taking R_cur toward R_des. Works on (..., 3, 3)."""
    a = np.swapaxes(R_cur, -1, -2)    # rows = column vectors
    b = np.swapaxes(R_des, -1, -2)
    cross = a[..., _I1] * b[..., _I2] - a[..., _I2] * b[..., _I1]
    return 0.5 * cross.sum(axis=-2)


class Grip:
    """A hand latches onto whatever grippable body it touches, as a force-limited spring."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.reset()

    def reset(self):
        self.body = -1
        self.max_force = 0.0       # N at grip=1, depends on what was grabbed (mawashi/flesh/box)
        self.local = np.zeros(3)
        self.cooldown = 0.0
        self.prev_stretch = None
        self.force = np.zeros(3)
        self.stamina = 1.0

    @property
    def active(self) -> bool:
        return self.body >= 0


class Wrestler:
    def __init__(self, model: mujoco.MjModel, prefix: str, cfg: SimConfig):
        m = model
        self.m, self.p, self.cfg = m, prefix, cfg
        self.k = cfg.body.height / 1.80
        self.mass_scale = cfg.body.mass / 75.0

        jl = joint_list()
        self.joint_names = [n for n, _, _ in jl]
        self.specs = [s for _, s, _ in jl]
        jids = [m.joint(prefix + n).id for n in self.joint_names]
        self.qadr = np.array([m.jnt_qposadr[j] for j in jids])
        self.dadr = np.array([m.jnt_dofadr[j] for j in jids])
        self.act = np.array([m.actuator(prefix + n).id for n in self.joint_names])
        root = m.joint(prefix + "root").id
        self.root_q = m.jnt_qposadr[root]
        self.root_d = m.jnt_dofadr[root]
        idx = {n: i for i, n in enumerate(self.joint_names)}

        def chain(*names):
            return self.dadr[[idx[n] for n in names]]

        self.chains = {
            "hand_l": chain("shoulder_flex_l", "shoulder_abd_l", "shoulder_rot_l", "elbow_l"),
            "hand_r": chain("shoulder_flex_r", "shoulder_abd_r", "shoulder_rot_r", "elbow_r"),
            "foot_l": chain("hip_flex_l", "hip_abd_l", "knee_l"),
            "foot_r": chain("hip_flex_r", "hip_abd_r", "knee_r"),
            "head": chain("lumbar_flex", "lumbar_lat", "thoracic_flex", "thoracic_lat"),
        }
        self.rot_chains = {
            "gaze": chain("neck_flex", "neck_lat", "neck_twist"),
            "foot_l": chain("hip_rot_l", "ankle_flex_l", "ankle_inv_l"),
            "foot_r": chain("hip_rot_r", "ankle_flex_r", "ankle_inv_r"),
        }
        self.site = {e: m.site(prefix + e).id for e in EFFECTORS}
        self.waist_site = m.site(prefix + "waist").id
        self.face_site = m.site(prefix + "face").id
        self.b = {n: m.body(prefix + n).id for n in
                  ("pelvis", "chest", "head", "foot_l", "foot_r", "forearm_l", "forearm_r")}
        self.twist_i = idx["lumbar_twist"]
        hips = [[f"hip_flex_{s}", f"hip_abd_{s}", f"hip_rot_{s}"] for s in ("l", "r")]
        self.hip_l, self.hip_r = [(np.array(jids)[[idx[n] for n in h]], chain(*h)) for h in hips]
        # map dof address -> local joint index for scattering torques
        self.dof_to_local = {d: i for i, d in enumerate(self.dadr)}
        self.chain_local = {k: np.array([self.dof_to_local[d] for d in v]) for k, v in self.chains.items()}
        self.rot_local = {k: np.array([self.dof_to_local[d] for d in v]) for k, v in self.rot_chains.items()}

        body_ids = [i for i in range(m.nbody) if m.body(i).name.startswith(prefix)]
        self.body_ids = np.array(body_ids)
        self.geoms = np.array([g for g in range(m.ngeom) if m.geom_bodyid[g] in body_ids])
        self.foot_geoms = np.array([m.geom(prefix + "foot_l").id, m.geom(prefix + "foot_r").id])
        self.hand_geoms = np.array([m.geom(prefix + "hand_l").id, m.geom(prefix + "hand_r").id])
        # impact regions: 0 head, 1 torso (incl. mawashi), 2 limbs
        torso = {m.geom(prefix + n).id for n in ("mawashi", "abdomen", "chest")}
        self.geom_region = {int(g): 0 if g == m.geom(prefix + "head").id else 1 if g in torso else 2
                            for g in self.geoms}
        self.mawashi_geom = m.geom(prefix + "mawashi").id
        self.arm_geoms = np.array([m.geom(prefix + n).id for n in
                                   ("hand_l", "hand_r", "forearm_l", "forearm_r")])

        self.q_nom = np.array([s.nominal for s in self.specs])

        # target boxes (heading frame), per effector, centred on the neutral pose
        tmp = mujoco.MjData(m)
        tmp.qpos[self.root_q + 3] = 1.0
        tmp.qpos[self.qadr] = self.q_nom
        mujoco.mj_kinematics(m, tmp)
        pel = tmp.xpos[self.b["pelvis"]]
        self.t_center = np.array([tmp.site_xpos[self.site[e]] - pel for e in EFFECTORS])
        self.t_half = np.array([TARGET_HALF[e.split("_")[0]] * self.k for e in EFFECTORS])
        self.mirror_y = np.array([1.0, -1.0, 1.0, -1.0, 1.0])

        peak = np.maximum([s.pos_peak for s in self.specs], [s.neg_peak for s in self.specs])
        self.kp_full = KP_PER_PEAK * peak * cfg.body.strength_scale
        self.q_lo = np.array([s.range[0] for s in self.specs])
        self.q_hi = np.array([s.range[1] for s in self.specs])
        # which effector's effort drives each joint
        self.joint_effort_src = np.zeros(len(self.specs), dtype=int)
        for e_i, e in enumerate(EFFECTORS):
            self.joint_effort_src[self.chain_local[e]] = e_i
        for key, e_i in (("foot_l", 2), ("foot_r", 3), ("gaze", 4)):
            self.joint_effort_src[self.rot_local[key]] = e_i
        self.joint_effort_src[self.twist_i] = 4
        self._ik = mujoco.MjData(m)
        # IK tasks: 5 position (sites) + 3 orientation (bodies), dof lists padded to 4
        # with a dummy index pointing at an all-zero Jacobian column / scratch q slot.
        nv, nj = m.nv, len(self.specs)
        chains = [self.chains[e] for e in EFFECTORS] + [self.rot_chains[k] for k in ("gaze", "foot_l", "foot_r")]
        locs = [self.chain_local[e] for e in EFFECTORS] + [self.rot_local[k] for k in ("gaze", "foot_l", "foot_r")]
        self._ik_dofs = np.array([np.pad(c, (0, 4 - len(c)), constant_values=nv) for c in chains])
        self._ik_loc = np.array([np.pad(c, (0, 4 - len(c)), constant_values=nj) for c in locs])
        self._ik_rot_bodies = [self.b["head"], self.b["foot_l"], self.b["foot_r"]]
        self._jac_buf = [np.zeros((3, nv)) for _ in range(8)]
        self._eye_lam = IK_DAMPING ** 2 * np.eye(3)

        self.muscles = MuscleModel(jl, cfg.body, cfg.stamina)
        self.grips = [Grip(cfg.grip), Grip(cfg.grip)]
        self._jacp = np.zeros((3, m.nv))
        self._jacr = np.zeros((3, m.nv))
        self.reset_control()

    # ------------------------------------------------------------------
    def reset_control(self):
        self.action = np.zeros(N_ACTIONS)
        self.targets_local = self.t_center.copy()
        self.effort = np.full(5, 0.6)
        self.grip_cmd = np.zeros(2)
        self.twist = 0.0
        self.gaze = np.zeros(2)
        self.foot_rot = np.zeros((2, 3))
        self.pelvis_pitch = 0.0
        self.foot_contact = np.zeros(2)
        self.q_des = self.q_nom.copy()
        self.hit_baseline = np.zeros(3)
        self.hit_peak = np.zeros(3)
        self.hits: list[tuple[str, float, float]] = []   # (region, peak N, stamina drained)
        self.muscles.reset()
        for g in self.grips:
            g.reset()

    def set_action(self, a: np.ndarray, dt: float | None = None):
        """Decode a policy action. With `dt`, targets slew toward the command at
        TARGET_SPEED / ANGLE_SPEED; without, they jump (used on reset)."""
        a = np.clip(np.asarray(a, dtype=float), -1.0, 1.0)
        self.action = a
        t = a[A_TARGETS].reshape(5, 3).copy()
        t[:, 1] *= self.mirror_y        # +y means "outward" for both sides
        new_t = self.t_center + t * self.t_half
        foot_rot = np.zeros((2, 3))
        for i, (side, s) in enumerate(SIDES):
            r = a[A_FOOT[i]] * FOOT_RANGE
            foot_rot[i] = (s * r[0], r[1], s * r[2])   # yaw/roll mirrored: + = toes out
        twist, gaze, pitch = a[A_TWIST] * TWIST_RANGE, a[A_GAZE] * GAZE_RANGE, a[A_PELVIS] * PELVIS_PITCH_RANGE
        if dt is not None:
            step = new_t - self.targets_local
            n = np.linalg.norm(step, axis=1, keepdims=True)
            lim = (TARGET_SPEED * dt)[:, None]
            new_t = self.targets_local + step * np.minimum(1.0, lim / np.maximum(n, 1e-9))
            da = ANGLE_SPEED * dt
            foot_rot = self.foot_rot + np.clip(foot_rot - self.foot_rot, -da, da)
            twist = self.twist + np.clip(twist - self.twist, -da, da)
            gaze = self.gaze + np.clip(gaze - self.gaze, -da, da)
            pitch = self.pelvis_pitch + np.clip(pitch - self.pelvis_pitch, -da, da)
        self.targets_local, self.foot_rot = new_t, foot_rot
        self.twist, self.gaze, self.pelvis_pitch = float(twist), gaze, float(pitch)
        self.effort = 0.5 * (a[A_EFFORT] + 1.0)
        self.grip_cmd = 0.5 * (a[A_GRIP] + 1.0)

    # ------------------------------------------------------------------
    def heading(self, d: mujoco.MjData) -> tuple[np.ndarray, np.ndarray, float]:
        """(origin, R_heading, yaw): gravity-aligned frame at the waist root."""
        R = d.xmat[self.b["pelvis"]].reshape(3, 3)
        yaw = float(np.arctan2(R[1, 0], R[0, 0]))
        return d.xpos[self.b["pelvis"]].copy(), rotz(yaw), yaw

    def targets_world(self, d) -> np.ndarray:
        o, Rh, _ = self.heading(d)
        return o + self.targets_local @ Rh.T

    def plan(self, d: mujoco.MjData):
        """IK: effector targets (heading frame) -> desired joint angles self.q_des.

        Solved on a scratch copy where the pelvis sits at the origin with the
        *commanded* pitch (zero roll, no yaw), so scratch world == heading frame.
        With feet planted, driving the legs to this shape is what rotates the
        pelvis to the commanded tilt. Warm-started, so a few iterations suffice.
        """
        m, ik = self.m, self._ik
        h = 0.5 * self.pelvis_pitch
        r = self.root_q
        ik.qpos[r:r + 3] = 0.0
        ik.qpos[r + 3:r + 7] = (np.cos(h), 0.0, np.sin(h), 0.0)
        q = np.append(self.q_des, 0.0)            # last slot = dummy for padding
        q[self.twist_i] = self.twist
        R_des = np.stack([rotz(self.gaze[0]) @ roty(-self.gaze[1])] +
                         [rotz(fy) @ roty(-fp) @ rotx(fr) for fy, fp, fr in self.foot_rot])
        sites = [self.site[e] for e in EFFECTORS]
        bodies = self._ik_rot_bodies
        rows = np.arange(8)[:, None, None]
        cols = np.arange(3)[None, :, None]
        for _ in range(IK_ITERS):
            ik.qpos[self.qadr] = q[:-1]
            mujoco.mj_kinematics(m, ik)
            mujoco.mj_comPos(m, ik)          # jacobians need cdof / subtree_com
            for k, sid in enumerate(sites):
                mujoco.mj_jacSite(m, ik, self._jac_buf[k], None, sid)
            for k, bid in enumerate(bodies):
                mujoco.mj_jacBody(m, ik, None, self._jac_buf[5 + k], bid)
            Jfull = np.concatenate([np.stack(self._jac_buf), np.zeros((8, 3, 1))], axis=2)
            J = Jfull[rows, cols, self._ik_dofs[:, None, :]]                 # (8, 3, 4)
            err = np.empty((8, 3))
            err[:5] = self.targets_local - ik.site_xpos[sites]
            err[5:] = orientation_error(ik.xmat[bodies].reshape(3, 3, 3), R_des)
            JT = np.swapaxes(J, 1, 2)
            x = np.linalg.solve(J @ JT + self._eye_lam, err[..., None])
            q[self._ik_loc] += (JT @ x)[..., 0]
            q[-1] = 0.0
            np.clip(q[:-1], self.q_lo, self.q_hi, out=q[:-1])
        self.q_des = q[:-1].copy()

    def compute_torque(self, d: mujoco.MjData) -> np.ndarray:
        """Desired joint torques (before muscle limits): joint PD + feed-forward."""
        q = d.qpos[self.qadr]
        qd = d.qvel[self.dadr]
        eff = EFFORT_FLOOR + (1.0 - EFFORT_FLOOR) * self.effort[self.joint_effort_src]
        kp = self.kp_full * eff
        tau = kp * (self.q_des - q) - KD_RATIO * kp * qd
        tau += d.qfrc_bias[self.dadr]            # gravity/coriolis internal model
        return tau

    def begin_step(self, d: mujoco.MjData):
        """Once per control step: IK for the new targets, refresh muscle limits."""
        self.plan(d)
        self.muscles.begin_step(d.qpos[self.qadr], d.qvel[self.dadr])

    def actuate(self, d: mujoco.MjData, dt: float):
        """Every physics step: PD toward q_des, limited by the muscles."""
        d.ctrl[self.act] = self.muscles.torque(self.compute_torque(d), dt)

    def end_step(self, dt: float):
        self.muscles.end_step(dt)

    # ------------------------------------------------------------------
    def update_grips(self, d: mujoco.MjData, touching: list[set[int]],
                     grippable: dict[int, tuple[int, float]], dt: float):
        """Latch / hold / slip / release each hand. `touching[h]` = geoms hand h touches,
        `grippable` maps geom -> (body, max holding force at grip=1).

        Applies forces into d.qfrc_applied (caller zeroes it each physics step).
        """
        if not grippable and not (self.grips[0].active or self.grips[1].active):
            return
        cfg = self.cfg.grip
        body_f = self.muscles.body_factor()
        for h, g in enumerate(self.grips):
            cmd = self.grip_cmd[h]
            g.cooldown = max(0.0, g.cooldown - dt)
            hand_body = self.b["forearm_l" if h == 0 else "forearm_r"]
            p_h = d.site_xpos[self.site[EFFECTORS[h]]]
            if not g.active:
                g.force[:] = 0.0
                if cmd > cfg.engage_threshold and g.cooldown <= 0.0:
                    # prefer the strongest hold among the things this hand touches
                    options = [grippable[x] for x in touching[h] if x in grippable]
                    if options:
                        g.body, g.max_force = max(options, key=lambda o: o[1])
                        R = d.xmat[g.body].reshape(3, 3)
                        g.local = R.T @ (p_h - d.xpos[g.body])
                        g.prev_stretch = None
            elif cmd < cfg.release_threshold:
                g.body = -1
                g.force[:] = 0.0
            if g.active:
                R = d.xmat[g.body].reshape(3, 3)
                p_a = d.xpos[g.body] + R @ g.local
                stretch = p_a - p_h
                dist = float(np.linalg.norm(stretch))
                if dist > cfg.break_distance:
                    g.body, g.cooldown = -1, cfg.regrip_delay
                    g.force[:] = 0.0
                else:
                    rate = np.zeros(3) if g.prev_stretch is None else (stretch - g.prev_stretch) / dt
                    g.prev_stretch = stretch.copy()
                    F = cfg.stiffness * stretch + cfg.damping * rate
                    cap = cmd * g.max_force * self.cfg.body.strength_scale / 1.5 * \
                        (0.35 + 0.65 * g.stamina) * body_f
                    fn = float(np.linalg.norm(F))
                    if fn > cap:
                        # slip: anchor slides toward the hand so the spring sits at the cap
                        F *= cap / fn
                        if dist > 1e-6:
                            new_a = p_h + stretch * min(1.0, cap / max(cfg.stiffness * dist, 1e-6))
                            g.local = R.T @ (new_a - d.xpos[g.body])
                    g.force[:] = F
                    mujoco.mj_applyFT(self.m, d, F, np.zeros(3), p_h, hand_body, d.qfrc_applied)
                    mujoco.mj_applyFT(self.m, d, -F, np.zeros(3), p_a, g.body, d.qfrc_applied)
            # grip stamina: same fast-fatigue law as joints
            e = min(1.0, float(np.linalg.norm(g.force)) / g.max_force) if g.active else 0.0
            sc = self.cfg.stamina
            g.stamina = float(np.clip(g.stamina + dt * (sc.joint_recover * (1 - g.stamina) * (1 - e)
                                                         - sc.joint_iso_drain * 1.5 * e * e), 0.0, 1.0))

    # ------------------------------------------------------------------ impacts
    def take_contact_forces(self, region_force: np.ndarray, dt: float):
        """Feed this physics step's external contact force per region (head, torso,
        limbs). Spikes above a slow running average are impacts. Each impact
        event drains body stamina once, by its peak, when it ends."""
        hc = self.cfg.hits
        spike = region_force - self.hit_baseline
        self.hit_baseline += (region_force - self.hit_baseline) * min(1.0, dt / hc.baseline_tau)
        for r in range(3):
            if spike[r] > hc.bruise_force:
                self.hit_peak[r] = max(self.hit_peak[r], spike[r])
            elif self.hit_peak[r] > 0.0:      # event over: apply it
                full = (hc.full_drain_head, hc.full_drain_torso, hc.full_drain_limb)[r]
                drain = min(1.0, (self.hit_peak[r] - hc.bruise_force) / (full - hc.bruise_force))
                self.muscles.body_stamina = max(0.0, self.muscles.body_stamina - drain)
                self.hits.append((("head", "torso", "limb")[r], float(self.hit_peak[r]), float(drain)))
                self.hit_peak[r] = 0.0

    def release_grips(self):
        for g in self.grips:
            g.body = -1
            g.force[:] = 0.0

    # ------------------------------------------------------------------
    def set_pose(self, d: mujoco.MjData, joint_angles: dict[str, float] | None = None,
                 xy=(0.0, 0.0), yaw: float = 0.0, pitch: float = 0.0, noise: float = 0.0, rng=None):
        """Place the wrestler at (xy, yaw) with given joint angles and pelvis pitch,
        resting on the floor, and point all controller targets at that pose."""
        q = self.q_nom.copy()
        for n, v in (joint_angles or {}).items():
            q[self.joint_names.index(n)] = v
        if noise and rng is not None:
            q += rng.uniform(-noise, noise, size=q.shape)
        lo = np.array([s.range[0] for s in self.specs])
        hi = np.array([s.range[1] for s in self.specs])
        d.qpos[self.qadr] = np.clip(q, lo, hi)
        r = self.root_q
        d.qpos[r:r + 3] = (xy[0], xy[1], 2.0)
        qy = np.array([np.cos(yaw / 2), 0, 0, np.sin(yaw / 2)])
        qp = np.array([np.cos(pitch / 2), 0, np.sin(pitch / 2), 0])
        quat = np.zeros(4)
        mujoco.mju_mulQuat(quat, qy, qp)
        d.qpos[r + 3:r + 7] = quat
        d.qvel[self.root_d:self.root_d + 6] = 0.0
        d.qvel[self.dadr] = 0.0
        mujoco.mj_kinematics(self.m, d)
        # lowest point of any of our geoms (approx via AABB of geom spheres)
        low = min(geom_low(self.m, d, g) for g in self.geoms)
        d.qpos[r + 2] -= low - 0.001
        mujoco.mj_kinematics(self.m, d)
        self.reset_control()
        # controller state = current pose, so nothing jumps on the first step
        o, Rh, _ = self.heading(d)
        self.targets_local = np.array([(d.site_xpos[self.site[e]] - o) @ Rh for e in EFFECTORS])
        self.q_des = d.qpos[self.qadr].copy()
        self.pelvis_pitch = float(pitch)
        self.twist = float(self.q_des[self.twist_i])


def geom_low(m, d, g) -> float:
    """Lowest world z of a box / capsule / sphere geom."""
    R = d.geom_xmat[g].reshape(3, 3)
    z, size, t = d.geom_xpos[g][2], m.geom_size[g], m.geom_type[g]
    if t == mujoco.mjtGeom.mjGEOM_BOX:
        return float(z - np.abs(R[2, :]) @ size)
    if t == mujoco.mjtGeom.mjGEOM_CAPSULE:
        return float(z - abs(R[2, 2]) * size[1] - size[0])
    return float(z - size[0])
