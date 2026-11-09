"""Gymnasium environment: one learning wrestler (A), optional box or opponent (B).

Observation and action layouts are identical for every curriculum stage, so a
policy trained on one stage can be loaded straight into the next (absent
objects are zero-filled with a `present` flag).

This module deliberately does not import torch / SB3, so vectorised worker
processes stay small. Frozen opponent policies are loaded lazily.
"""
from __future__ import annotations

import gymnasium as gym
import mujoco
import numpy as np

from .body import EFFECTORS, scene_xml
from .config import SimConfig
from .wrestler import N_ACTIONS, Wrestler

CMD_DIM = 16
SELF_DIM = 198
OPP_DIM = 37
BOX_DIM = 17
OBS_DIM = SELF_DIM + OPP_DIM + BOX_DIM + CMD_DIM + 1


class SumoEnv(gym.Env):
    metadata = {"render_modes": ["rgb_array"], "render_fps": 50}

    def __init__(self, stage: str = "stand", sim_cfg: SimConfig | None = None,
                 stage_kwargs: dict | None = None, record: bool = False,
                 render_mode: str | None = None):
        from .stages import make_stage
        self.cfg = sim_cfg or SimConfig()
        self.stage = make_stage(stage, **(stage_kwargs or {}))
        spec = self.stage.scene
        self.model = mujoco.MjModel.from_xml_string(scene_xml(self.cfg, spec))
        self.data = mujoco.MjData(self.model)
        m = self.model
        self.wrestlers = [Wrestler(m, "a_", self.cfg)]
        if spec.n_wrestlers > 1:
            self.wrestlers.append(Wrestler(m, "b_", self.cfg))
        self.me = self.wrestlers[0]
        self.opp = self.wrestlers[1] if len(self.wrestlers) > 1 else None
        self.floor = m.geom("floor").id
        self.box_body = m.body("box").id if spec.box else -1
        self.box_geom = m.geom("box").id if spec.box else -1
        self.box_root_q = m.jnt_qposadr[m.joint("box_root").id] if spec.box else -1
        # geom -> owning wrestler index (-1 = world / box)
        self.geom_owner = np.full(m.ngeom, -1)
        for i, w in enumerate(self.wrestlers):
            self.geom_owner[w.geoms] = i
        # what each wrestler's hands may grab, as geom -> (body, max hold force):
        # the opponent's mawashi (wrapped-finger grip), the rest of them (flesh), the box
        gc = self.cfg.grip
        self.grippable = []
        for i, w in enumerate(self.wrestlers):
            g = {}
            for j, o in enumerate(self.wrestlers):
                if j != i:
                    for x in o.geoms:
                        f = gc.max_force_mawashi if x == o.mawashi_geom else gc.max_force_flesh
                        g[int(x)] = (int(m.geom_bodyid[x]), f)
            if self.box_geom >= 0:
                g[self.box_geom] = (self.box_body, gc.max_force_box)
            self.grippable.append(g)
        self._f6 = np.zeros(6)

        self.dt = self.cfg.timestep * self.cfg.frame_skip
        self.action_space = gym.spaces.Box(-1.0, 1.0, (N_ACTIONS,), np.float32)
        self.observation_space = gym.spaces.Box(-np.inf, np.inf, (OBS_DIM,), np.float32)
        self.render_mode = render_mode
        self._renderer = None
        self.record = record
        self.frames: list[np.ndarray] = []
        self.t = 0.0
        self.rng = np.random.default_rng()
        self.command = [np.zeros(CMD_DIM), np.zeros(CMD_DIM)]
        self._vel = np.zeros(6)

    # ------------------------------------------------------------------ gym API
    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        if seed is not None:
            self.rng = np.random.default_rng(seed)
        mujoco.mj_resetData(self.model, self.data)
        self.t = 0.0
        self.frames = []
        self.events = self._empty_events()
        self.stage.reset(self, self.rng)
        mujoco.mj_forward(self.model, self.data)
        mujoco.mj_subtreeVel(self.model, self.data)
        self._scan_contacts()
        self.head_vel = [self._site_vel(w.site["head"]) for w in self.wrestlers]
        self.head_acc = [0.0 for _ in self.wrestlers]
        if self.record:
            self._record()
        return self.observe(0), {}

    def step(self, action):
        m, d = self.model, self.data
        self.me.set_action(action, self.dt)
        if self.opp is not None:
            self.opp.set_action(self.stage.opponent_action(self), self.dt)
        for w in self.wrestlers:
            w.begin_step(d)
        self.events = self._empty_events()
        h = self.cfg.timestep
        for _ in range(self.cfg.frame_skip):
            d.qfrc_applied[:] = 0.0
            touching = self._scan_contacts(h)
            for i, w in enumerate(self.wrestlers):
                w.update_grips(d, touching[i], self.grippable[i], h)
                w.actuate(d, h)
            self.stage.perturb(self, h)
            mujoco.mj_step(m, d)
        self._scan_contacts()
        for w in self.wrestlers:
            w.end_step(self.dt)
        mujoco.mj_subtreeVel(m, d)
        for i, w in enumerate(self.wrestlers):      # head acceleration, for the steadiness penalty
            v = self._site_vel(w.site["head"])
            self.head_acc[i] = float(np.linalg.norm(v - self.head_vel[i])) / self.dt
            self.head_vel[i] = v
        self.t += self.dt
        reward, terminated, info = self.stage.evaluate(self)
        truncated = (not terminated) and self.t >= self.stage.max_time - 1e-6
        if self.record:
            self._record()
        return self.observe(0), float(reward), bool(terminated), bool(truncated), info

    # ------------------------------------------------------------------ contacts
    def _empty_events(self):
        n = len(self.wrestlers)
        return {"floor_geoms": [set() for _ in range(n)],    # own geoms that touched the floor
                "out_of_ring": [False] * n,                   # touched floor outside the dohyo
                "box_out": False}

    def _scan_contacts(self, dt: float | None = None):
        """Accumulate floor-touch events, refresh each wrestler's foot-contact flags,
        and return per-wrestler hand-touch sets. With `dt` (once per physics step),
        also feed external contact forces per body region to the impact model."""
        d = self.data
        n = d.ncon
        touching = [[set(), set()] for _ in self.wrestlers]
        for w in self.wrestlers:
            w.foot_contact[:] = 0.0
        region_force = [np.zeros(3) for _ in self.wrestlers]
        if n == 0:
            if dt is not None:
                for w, rf in zip(self.wrestlers, region_force):
                    w.take_contact_forces(rf, dt)
            return touching
        g1 = d.contact.geom1[:n]
        g2 = d.contact.geom2[:n]
        pos = d.contact.pos[:n]
        R2 = self.cfg.ring_radius ** 2
        ev = self.events
        for ci, (a, b, p) in enumerate(zip(g1, g2, pos)):
            if a == self.floor or b == self.floor:
                other = b if a == self.floor else a
                owner = self.geom_owner[other]
                outside = p[0] * p[0] + p[1] * p[1] > R2
                if owner >= 0:
                    ev["floor_geoms"][owner].add(int(other))
                    fg = self.wrestlers[owner].foot_geoms
                    if other == fg[0]:
                        self.wrestlers[owner].foot_contact[0] = 1.0
                    elif other == fg[1]:
                        self.wrestlers[owner].foot_contact[1] = 1.0
                    if outside:
                        ev["out_of_ring"][owner] = True
                elif other == self.box_geom and outside:
                    ev["box_out"] = True
                continue
            oa, ob = self.geom_owner[a], self.geom_owner[b]
            if oa < 0 and ob < 0:
                continue
            if dt is not None and oa != ob:      # opponent or box contact: possible impact
                mujoco.mj_contactForce(self.model, d, ci, self._f6)
                fn = abs(self._f6[0])
                if oa >= 0:
                    region_force[oa][self.wrestlers[oa].geom_region[int(a)]] += fn
                if ob >= 0:
                    region_force[ob][self.wrestlers[ob].geom_region[int(b)]] += fn
            for i, w in enumerate(self.wrestlers):
                for h in range(2):
                    hg = w.hand_geoms[h]
                    if a == hg:
                        touching[i][h].add(int(b))
                    elif b == hg:
                        touching[i][h].add(int(a))
        if dt is not None:
            for w, rf in zip(self.wrestlers, region_force):
                w.take_contact_forces(rf, dt)
        return touching

    def fell(self, i: int, allowed: np.ndarray | None = None) -> bool:
        """Did wrestler i touch the floor with anything but its feet (or `allowed`)?"""
        w = self.wrestlers[i]
        ok = w.foot_geoms if allowed is None else np.concatenate([w.foot_geoms, allowed])
        return any(g not in ok for g in self.events["floor_geoms"][i])

    # ------------------------------------------------------------------ observations
    def observe(self, i: int) -> np.ndarray:
        m, d = self.model, self.data
        w = self.wrestlers[i]
        o, Rh, yaw = w.heading(d)

        def hp(p):   # world point -> heading frame
            return (p - o) @ Rh

        def hv(v):   # world vector -> heading frame
            return v @ Rh

        pel = w.b["pelvis"]
        R_pel = d.xmat[pel].reshape(3, 3)
        rq, rd = w.root_q, w.root_d
        eff_pos = np.array([hp(d.site_xpos[w.site[e]]) for e in EFFECTORS])
        eff_vel = np.array([hv(self._site_vel(w.site[e])) for e in EFFECTORS])
        fc = w.foot_contact
        if fc.sum() > 0:
            feet = np.array([d.site_xpos[w.site["foot_l"]], d.site_xpos[w.site["foot_r"]]])
            support = hp((fc[:, None] * feet).sum(0) / fc.sum())
        else:
            support = np.zeros(3)
        chest_fwd = d.xmat[w.b["chest"]].reshape(3, 3)[:, 0]
        head_fwd = d.xmat[w.b["head"]].reshape(3, 3)[:, 0]
        mus = w.muscles
        R = self.cfg.ring_radius
        parts = [
            [o[2]], -R_pel[2, :], hv(d.qvel[rd:rd + 3]), d.qvel[rd + 3:rd + 6],
            d.qpos[w.qadr], 0.1 * d.qvel[w.dadr],
            eff_pos.ravel(), 0.3 * eff_vel.ravel(), (w.targets_local - eff_pos).ravel(),
            hp(d.subtree_com[pel]), hv(d.subtree_linvel[pel]),
            fc, support, hv(chest_fwd), hv(head_fwd),
            [mus.body_stamina], mus.joint_stamina.min(axis=0), [g.stamina for g in w.grips],
            [float(g.active) for g in w.grips], w.grip_cmd, w.action,
            hp(np.array([0.0, 0.0, o[2]]))[:2], [R - np.hypot(o[0], o[1])],
        ]
        self_obs = np.concatenate([np.asarray(p, dtype=float).ravel() for p in parts])

        opp_obs = np.zeros(OPP_DIM)
        if len(self.wrestlers) > 1:
            u = self.wrestlers[1 - i]
            up = u.b["pelvis"]
            Ru = d.xmat[up].reshape(3, 3)
            ufwd = hv(Ru[:, 0])
            parts = [
                [1.0], hp(d.xpos[up]), hv(d.qvel[u.root_d:u.root_d + 3]),
                ufwd[:2] / max(np.linalg.norm(ufwd[:2]), 1e-6), -Ru[2, :],
                np.array([hp(d.site_xpos[u.site[e]]) for e in EFFECTORS]).ravel(),
                hp(d.subtree_com[up]), hv(d.subtree_linvel[up]),
                [R - np.hypot(*d.xpos[up][:2])],
                [float(g.active and g.body in w.body_ids) for g in u.grips],
                [u.muscles.body_stamina],
            ]
            opp_obs = np.concatenate([np.asarray(p, dtype=float).ravel() for p in parts])

        box_obs = np.zeros(BOX_DIM)
        if self.box_body >= 0:
            b = self.box_body
            Rb = d.xmat[b].reshape(3, 3)
            vel = self._body_vel(b)
            box_obs = np.concatenate([[1.0], hp(d.xpos[b]), hv(vel[3:]), hv(Rb[:, 2]), hv(Rb[:, 0]),
                                      hv(vel[:3]), [R - np.hypot(*d.xpos[b][:2])]])

        cmd = self.stage.command_obs(self, i)
        t_left = [max(0.0, 1.0 - self.t / self.stage.max_time)]
        obs = np.concatenate([self_obs, opp_obs, box_obs, cmd, t_left]).astype(np.float32)
        return obs

    def _site_vel(self, site: int) -> np.ndarray:
        res = np.zeros(6)
        mujoco.mj_objectVelocity(self.model, self.data, mujoco.mjtObj.mjOBJ_SITE, site, res, 0)
        return res[3:]

    def _body_vel(self, body: int) -> np.ndarray:
        res = np.zeros(6)
        mujoco.mj_objectVelocity(self.model, self.data, mujoco.mjtObj.mjOBJ_BODY, body, res, 0)
        return res   # [angular(3), linear(3)] world frame

    # ------------------------------------------------------------------ helpers for stages
    def heading_xy(self, i: int, p_world: np.ndarray) -> np.ndarray:
        o, Rh, _ = self.wrestlers[i].heading(self.data)
        return ((np.asarray(p_world, float) - o) @ Rh)

    def set_box(self, xy, yaw: float):
        hz = self.model.geom_size[self.box_geom][2]
        r = self.box_root_q
        self.data.qpos[r:r + 3] = (xy[0], xy[1], hz + 0.001)
        self.data.qpos[r + 3:r + 7] = (np.cos(yaw / 2), 0, 0, np.sin(yaw / 2))

    # ------------------------------------------------------------------ recording / render
    def _record(self):
        d = self.data
        self.frames.append(np.concatenate([[self.t], d.xpos[1:].ravel(), d.xquat[1:].ravel()]))

    def render(self):
        if self._renderer is None:
            self._renderer = mujoco.Renderer(self.model, 480, 640)
        cam = mujoco.MjvCamera()
        cam.lookat[:] = self.data.xpos[self.me.b["pelvis"]]
        cam.distance, cam.azimuth, cam.elevation = 4.0, 120.0, -15.0
        self._renderer.update_scene(self.data, cam)
        return self._renderer.render()

    def close(self):
        if self._renderer is not None:
            self._renderer.close()
            self._renderer = None
