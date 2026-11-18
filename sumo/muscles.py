"""Hill-type joint torque limits plus the two-tier stamina system.

Each actuated joint has two antagonistic muscle groups (+q and -q direction).
The torque a group can produce right now is

    cap = peak * strength_scale
              * f_length(q)       angle dependence (leverage / sarcomere length)
              * f_velocity(qdot)  Hill curve: weaker when shortening fast,
                                  stronger when being stretched (eccentric)
              * joint_factor      per-group fast fatigue ("joint stamina")
              * body_factor       whole-body slow fatigue ("body stamina")

The controller's desired torque is clipped to [-cap_neg, +cap_pos] and passed
through a first-order activation filter (muscles can't switch force instantly).
Capacities and stamina are updated at control rate (50 Hz), clipping and
activation at physics rate.
Everything is vectorised over the joints of one wrestler.
"""
from __future__ import annotations

import numpy as np

from .athlete import diesel_factor
from .mathutil import clip
from .config import (ACTIVATION_TAU, ECCENTRIC_BOOST, HILL_K, LENGTH_FLOOR,
                     BodyConfig, JointSpec, StaminaConfig)


class MuscleModel:
    def __init__(self, joints: list[tuple[str, JointSpec, float]], body: BodyConfig,
                 stamina: StaminaConfig, strength_mult=1.0, speed_mult: float = 1.0,
                 activation_speed: float = 1.0, diesel: float = 1.0, tachiai: float = 1.0):
        """`strength_mult` (scalar or per joint), `speed_mult`, `activation_speed`
        (Twitchy), `diesel` and `tachiai` (strength that changes over the bout, see
        athlete.diesel_factor) come from the wrestler's trait modifiers."""
        specs = [s for _, s, _ in joints]
        self.n = len(specs)
        scale = body.strength_scale * np.asarray(strength_mult, float)
        # shape (2, n): row 0 = +q group, row 1 = -q group
        self.peak = scale * np.array([[s.pos_peak for s in specs], [s.neg_peak for s in specs]], float)
        self.opt = np.array([[s.pos_opt for s in specs], [s.neg_opt for s in specs]], float)
        self.width = np.array([s.width for s in specs], float)
        self.vmax = speed_mult * np.array([s.vmax for s in specs], float)
        self.act_tau = ACTIVATION_TAU / activation_speed
        self.diesel = float(diesel)
        self.tachiai = float(tachiai)
        self.cfg = stamina
        # weights for averaging effort into body-stamina drain (big muscles dominate)
        self.effort_w = self.peak / self.peak.sum()
        self.reset()

    def reset(self, body_stamina: float = 1.0, joint_stamina: float = 1.0):
        self.tau = np.zeros(self.n)
        self.joint_stamina = np.full((2, self.n), float(joint_stamina))
        self.body_stamina = float(body_stamina)
        self.effort = np.zeros((2, self.n))    # last effort per group, 0..1
        self.avg_effort = 0.0
        # body stamina change from effort alone (impacts excluded): last control
        # step's rate (/s, + recovering, - draining), and the total drained so far
        self.d_body = 0.0
        self.effort_drained = 0.0
        self.t = 0.0                           # s since reset (the bout clock Diesel ramps on)

    # ------------------------------------------------------------------
    def body_factor(self) -> float:
        c = self.cfg
        return c.body_floor + (1.0 - c.body_floor) * self.body_stamina

    def fresh_capacity(self, q: np.ndarray, qd: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Capacity (2, n) from length + velocity only, and concentric speed (2, n)."""
        f_len = np.maximum(LENGTH_FLOOR, np.exp(-((q[None, :] - self.opt) / self.width) ** 2))
        # + group shortens when qd > 0, - group shortens when qd < 0
        v = np.stack([qd, -qd]) / self.vmax                      # >0 concentric, <0 eccentric
        conc = clip(v, 0.0, 1.0)
        f_conc = (1.0 - conc) / (1.0 + conc / HILL_K)
        f_ecc = 1.0 + ECCENTRIC_BOOST * np.tanh(3.0 * np.maximum(-v, 0.0))
        f_vel = np.where(v >= 0, f_conc, f_ecc)
        return self.peak * f_len * f_vel * diesel_factor(self.diesel, self.tachiai, self.t), conc

    def capacity(self, q, qd):
        fresh, conc = self.fresh_capacity(q, qd)
        c = self.cfg
        jf = c.joint_floor + (1.0 - c.joint_floor) * self.joint_stamina
        return fresh * jf * self.body_factor(), fresh, conc

    # The muscle state is split by rate: capacities and stamina update once per
    # control step (begin/end), the activation filter + clipping every physics step.
    def begin_step(self, q: np.ndarray, qd: np.ndarray):
        self._cap, self._fresh, self._conc = self.capacity(q, qd)
        self._tau_abs_pos = np.zeros(self.n)
        self._tau_abs_neg = np.zeros(self.n)
        self._substeps = 0

    def torque(self, tau_des: np.ndarray, dt: float) -> np.ndarray:
        """Clip desired torque to the current limits and pass it through activation."""
        cap = self._cap
        target = np.minimum(np.maximum(tau_des, -cap[1]), cap[0])
        self.tau += (target - self.tau) * min(1.0, dt / self.act_tau)
        self._tau_abs_pos += np.maximum(self.tau, 0.0)
        self._tau_abs_neg += np.maximum(-self.tau, 0.0)
        self._substeps += 1
        return self.tau

    def end_step(self, dt: float, grip_cmd=(0.0, 0.0)):
        """Update joint and body stamina from the effort over the last control step.
        `grip_cmd` (per hand, 0..1) is the hands' squeeze, isometric effort that
        counts toward body stamina with weight cfg.grip_body_share."""
        n = max(self._substeps, 1)
        mean = np.stack([self._tau_abs_pos, self._tau_abs_neg]) / n
        e = np.minimum(mean / np.maximum(self._fresh, 1e-6), 1.0)
        self.effort = e
        conc = self._conc
        c = self.cfg
        drain = c.joint_iso_drain * e ** 2 + c.joint_power_drain * e * conc
        recover = c.joint_recover * (1.0 - self.joint_stamina) * (1.0 - e)
        self.joint_stamina = np.minimum(np.maximum(self.joint_stamina + (recover - drain) * dt, 0.0), 1.0)

        avg = float(np.sum(self.effort_w * (0.5 * e ** 2 + 0.5 * e * conc)))
        g = clip(np.asarray(grip_cmd, float), 0.0, 1.0)
        avg = (1.0 - c.grip_body_share) * avg + c.grip_body_share * float(np.mean(0.5 * g ** 2))
        self.avg_effort = avg
        if avg < c.body_rest_level:
            d_body = c.body_recover * (1.0 - avg / c.body_rest_level)
        else:
            d_body = -c.body_drain * (avg - c.body_rest_level) / (1.0 - c.body_rest_level)
        self.d_body = d_body
        self.effort_drained += max(0.0, -d_body) * dt
        self.body_stamina = min(1.0, max(0.0, self.body_stamina + d_body * dt))
        self.t += dt
