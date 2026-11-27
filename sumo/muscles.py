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


def _muscle_test(specs, peak, vmax):
    """Test-only: SUMO_MUSCLE_TEST="plantar=1.5,extend=1.3,vmax=1.4,all=1" scales the ankle's plantarflexors'
    peak (row 1 of ankle_flex) and the leg's sagittal joints' vmax (hip_flex, knee,
    ankle_flex) in place. Capacity only: the joint PD's stiffness (Wrestler.kp_full) is
    left as it was, so a trained policy's targets act the same until a limit binds."""
    import os
    raw = os.environ.get("SUMO_MUSCLE_TEST", "")
    if not raw:
        return
    k = {a: float(b) for a, b in (p.split("=") for p in raw.split(",") if p)}
    peak *= k.get("all", 1.0)
    for i, s in enumerate(specs):
        if s.name == "ankle_flex":
            peak[1, i] *= k.get("plantar", 1.0)
        if s.name in ("hip_flex", "knee"):          # their -q group extends
            peak[1, i] *= k.get("extend", 1.0)
        if s.name in ("hip_flex", "knee", "ankle_flex"):
            vmax[i] *= k.get("vmax", 1.0)


_SAT = []


def _sat_register(names, n):
    """Test-only: SUMO_MUSCLE_SAT=path.json counts, per joint and direction, the physics
    steps whose desired torque passed the muscle's capacity (and those also shortening
    past half vmax), written at exit summed over every wrestler."""
    import os
    path = os.environ.get("SUMO_MUSCLE_SAT", "")
    if not path:
        return None
    if not _SAT:
        import atexit
        atexit.register(_sat_dump, path)
    rec = {"names": names, "n": 0, "sat": np.zeros((2, n)), "fast": np.zeros((2, n))}
    _SAT.append(rec)
    return rec


def _sat_count(rec, tau_raw, hi, lo, drive, conc):
    """tau_raw: the PD's torque before the drive-scaled muscle limits [lo, hi]. "sat"
    counts steps at the limit with drive near full (the muscle's own capacity binds),
    "fast" those also shortening past half vmax."""
    rec["n"] += 1
    full = drive > 0.9
    s = np.stack([(tau_raw > hi) & full, (tau_raw < lo) & full])
    rec["sat"] += s
    rec["fast"] += s & (conc > 0.5)


def _sat_dump(path):
    import json
    out = {}
    for r in _SAT:
        for i, nm in enumerate(r["names"]):
            o = out.setdefault(nm, {"n": 0, "pos": 0.0, "neg": 0.0, "pos_fast": 0.0, "neg_fast": 0.0})
            o["n"] += r["n"]
            o["pos"] += r["sat"][0, i]; o["neg"] += r["sat"][1, i]
            o["pos_fast"] += r["fast"][0, i]; o["neg_fast"] += r["fast"][1, i]
    with open(path, "w") as fh:
        json.dump(out, fh, indent=1)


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
        _muscle_test(specs, self.peak, self.vmax)
        self._sat = _sat_register([sp.name for sp in specs], self.n)
        self.act_tau = ACTIVATION_TAU / activation_speed
        self.act_fall = self.act_tau          # deactivation (sumo/human.py splits them; equal: as before)
        self.length_floor = LENGTH_FLOOR
        # the built values, for sumo/human.py's schedule to scale from (set_human)
        self.names = [s.name for s in specs]
        self.base_vmax, self.base_peak = self.vmax.copy(), self.peak.copy()
        self.base_act_tau = self.act_tau
        self.diesel = float(diesel)
        self.tachiai = float(tachiai)
        self.cfg = stamina
        # weights for averaging effort into body-stamina drain (big muscles dominate)
        self.effort_w = self.peak / self.peak.sum()
        self.reset()

    def set_human(self, hb):
        """Scale from the built values to sumo/human.py's HumanBody `hb` (None: the built ones)."""
        from . import human
        self.vmax, self.peak = self.base_vmax.copy(), self.base_peak.copy()
        self.act_tau = self.act_fall = self.base_act_tau
        self.length_floor = LENGTH_FLOOR
        self.effort_w = self.peak / self.peak.sum()
        if hb is None:
            return
        from .config import ARM, LEG, NECK, SPINE
        spec = {s.name: s for s in SPINE + NECK + ARM + LEG}
        r = hb.vmax_goal_share
        for j, name in enumerate(self.names):
            if r > 0.0 and name in human.VMAX_GOAL:
                self.vmax[j] = self.base_vmax[j] * human.lerp(1.0, human.VMAX_GOAL[name] / spec[name].vmax, r)
            if r > 0.0 and name in human.PEAK_GOAL:
                for row, goal in enumerate(human.PEAK_GOAL[name]):
                    was = spec[name].pos_peak if row == 0 else spec[name].neg_peak
                    self.peak[row, j] = self.base_peak[row, j] * human.lerp(1.0, goal / was, r)
        self.act_tau = self.base_act_tau * hb.act_rise
        self.act_fall = self.base_act_tau * hb.act_fall
        self.length_floor = hb.length_floor
        self.effort_w = self.peak / self.peak.sum()
        self.act = np.stack([np.maximum(self.tau, 0.0), np.maximum(-self.tau, 0.0)])

    def reset(self, body_stamina: float = 1.0, joint_stamina: float = 1.0):
        self.tau = np.zeros(self.n)
        self.act = np.zeros((2, self.n))      # the +q / -q groups' activations (as torque), when split
        self.joint_stamina = np.full((2, self.n), float(joint_stamina))
        self.body_stamina = float(body_stamina)
        self.effort = np.zeros((2, self.n))    # last effort per group, 0..1
        # last control step's strain per joint: its mean applied torque over what its
        # muscles can give right now (cap: angle, speed and fatigue), the more strained
        # group's; 1 = at the limit (or effort's drive share of it at less than full effort)
        self.strain = np.zeros(self.n)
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
        f_len = np.maximum(self.length_floor, np.exp(-((q[None, :] - self.opt) / self.width) ** 2))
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
        if self.act_fall == self.act_tau:
            self.tau += (target - self.tau) * min(1.0, dt / self.act_tau)
        else:
            # an agonist / antagonist pair: the +q and -q groups each activate (act_tau) and
            # relax (act_fall) on their own, the torque their difference, so a reversal is one
            # group relaxing while the other rises. (One filter with a rise / fall switch acted as
            # a peak hold: it chattered and cost the run rung most of its success, 2026-11-27.)
            for row, t in enumerate((np.maximum(target, 0.0), np.maximum(-target, 0.0))):
                a = self.act[row]
                a += (t - a) * np.minimum(1.0, dt / np.where(t > a, self.act_tau, self.act_fall))
            self.tau = self.act[0] - self.act[1]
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
        self.strain = (mean / np.maximum(self._cap, 1e-6)).max(axis=0)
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
