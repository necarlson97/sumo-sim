"""The hip's envelope: rotation and abduction limits that move with where the leg is (docs/hip_envelope.md).

A human hip's capsule lets it rotate freely over a range that depends on its flexion and ab/adduction
(van Arkel et al. 2015, J Biomech 48:3803): near zero with the hip straight, widest in mid-flexion, shifted
toward external rotation when the hip is flexed and abducted (the shiko's lifted leg). One fixed range
(config's +-0.7 rad of rotation, 1.0 of abduction) either held the stance leg (as the old stop did: median ~60
N m, p90 ~200, on the loaded leg's external-rotation end) or let the shiko's leg turn out (57 deg flexed and
abducted), not both: opening it for the shiko cost the balance stages (runs/ab_queue/hip_wide).

Three parts, for a body whose BodyTune has `hip_envelope` (wrestler A's HUMAN, every stage, since 2026-12-14):

1. The hard end moves with the leg: MuJoCo's jnt_range for hip_rot and hip_abd is set every physics step from
   that hip's flexion and abduction (`ends`), a constraint solved implicitly, so a stiff end stays stable at
   5 ms. An end closes only as fast as the joint follows (`HipEnvelope.substep`'s ratchet): a leg that
   straightens while turned out isn't kicked by a sudden violation; the capsule torque brings it in.
2. The capsule's toe region: over the last ZONE rad before each end the envelope moves (rotation's two,
   abduction's upper; adduction's end is config's, untouched), tau = K1 (exp(K2 d) - 1), d the depth
   into the zone, up to PEAK N m at the end (0.8 N m/deg at 5 N m, the paper's stiffness). Explicit
   (qfrc_applied), weak by design: it tells the leg it's near the end, the end and the rotators carry it.
3. The stretch pain's units (`pain_units`): the capsule torque over PEAK, plus the hard end's constraint
   torque over LOCK_TAU x mass scale, capped as the knee's lock cost is; weighted by
   stages.base.HIP_PAIN_W (0 until its own A/B).

The IK's clamp uses the same ends at the planned flexion and abduction (`clamp_ik`), so an action can ask
for the shiko's rotation only with the leg flexed and abducted. Sides: hip_rot's lo end is external
rotation (toes out) and hip_abd's hi end abduction on both legs (the joints are mirrored).
"""
from __future__ import annotations

import math

import numpy as np

JOINTS = ("hip_rot", "hip_abd")

# opening of each end over config's spec range (rad, before Supple)
ER_OPEN = 0.30          # external rotation: 0.70 -> 1.00 flexed and abducted (the shiko's top, 73 / 83 deg)
IR_OPEN = 0.10          # internal rotation: a little in flexion with neutral abduction
ABD_OPEN = 0.60         # abduction: 1.00 -> 1.60 flexed (matawari; the shiko's 83 deg)

# g(f): flexion's share of the rotation opening, 0 at f <= 0, 1 at G_PEAK, (1 - G_TAIL) by G_PEAK + G_FALL
G_PEAK, G_FALL, G_TAIL = math.radians(70.0), math.radians(50.0), 0.5
# h(a): abduction's, 0 at a <= H_FROM, 1 at a >= H_FROM + H_SPAN (from 20 deg, check 1 of the design:
# the stance leg loads the stop at up to ~30 deg of abduction, and from 0 deg it opened under 25-35% of the
# crouch's stop torque)
H_FROM, H_SPAN = math.radians(20.0), math.radians(50.0)
# g'(f): abduction's own opening, 0 at f <= 0, 1 at f >= GP_FULL
GP_FULL = math.radians(60.0)

# the capsule's toe region: tau(d) = K1 (exp(K2 d) - 1), d into the last ZONE rad, PEAK at the end;
# 0.8 N m/deg at 5 N m (K2 (5 + K1) = 45.8 N m/rad), the cadaver capsule's stiffness past slack
ZONE, PEAK, K2 = 0.40, 25.0, 4.0
K1 = PEAK / (math.exp(K2 * ZONE) - 1.0)
OVER = 0.15             # depth past the end (held there by the ratchet) the capsule keeps rising for

def _smooth(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3.0 - 2.0 * x)


def g(f: float) -> float:
    if f <= G_PEAK:
        return _smooth(f / G_PEAK)
    return 1.0 - G_TAIL * _smooth((f - G_PEAK) / G_FALL)


def h(a: float) -> float:
    return _smooth((a - H_FROM) / H_SPAN)


def gp(f: float) -> float:
    return _smooth(f / GP_FULL)


def ends(flex: float, abd: float, rot0: tuple, abd0: tuple) -> tuple[float, float, float, float]:
    """(rot lo, rot hi, abd lo, abd hi) at this flexion and abduction, from the spec ranges rot0 / abd0."""
    gf, ha = g(flex), h(abd)
    return (rot0[0] - ER_OPEN * gf * ha, rot0[1] + IR_OPEN * gf * (1.0 - ha),
            abd0[0], abd0[1] + ABD_OPEN * gp(flex))


def outer(rot0: tuple, abd0: tuple) -> dict:
    """The widest each end gets: {joint: (lo, hi)} before Supple."""
    return {"hip_rot": (rot0[0] - ER_OPEN, rot0[1] + IR_OPEN), "hip_abd": (abd0[0], abd0[1] + ABD_OPEN)}


def capsule(depth: float) -> float:
    """The capsule's torque (N m, >= 0) at `depth` rad into its toe zone."""
    if depth <= 0.0:
        return 0.0
    return K1 * (math.exp(K2 * min(depth, ZONE + OVER)) - 1.0)


class HipEnvelope:
    """One wrestler's hips under the envelope (Wrestler.hip_env, made by Wrestler.set_tune)."""

    def __init__(self, w):
        m = w.m
        self.w = w
        names = w.joint_names
        spec = {s.name: s.range for s in w.specs}
        self.rot0, self.abd0 = spec["hip_rot"], spec["hip_abd"]
        # Supple's scale per side (athlete.joint_range: both ends x suppleness for the hip)
        from .athlete import joint_range
        self.scale = float(joint_range("hip_rot_l", (1.0, 1.0), w.mods)[1])
        self.sides = []
        for s in "lr":
            jr, ja = m.joint(w.p + f"hip_rot_{s}").id, m.joint(w.p + f"hip_abd_{s}").id
            self.sides.append({
                "i_flex": names.index(f"hip_flex_{s}"), "i_abd": names.index(f"hip_abd_{s}"),
                "i_rot": names.index(f"hip_rot_{s}"),
                "jid": (jr, ja), "dof": (int(m.jnt_dofadr[jr]), int(m.jnt_dofadr[ja])),
                "q": (int(m.jnt_qposadr[jr]), int(m.jnt_qposadr[ja])),
                "q_flex": int(w.qadr[names.index(f"hip_flex_{s}")]),
            })
        self.shifts = [np.array([0.0, 0.0, 0.0, float(w.abd_shift[k])]) for k in range(2)]   # ($SUMO_HIP_ABD_SHIFT)
        self.reset()

    def reset(self):
        self.held = None                 # per side: [rot lo, rot hi, abd lo, abd hi] the ratchet holds
        self.begin_step()

    def begin_step(self):
        """Zero the stretch pain's per-control-step sums (SumoEnv.step, before the physics steps)."""
        self.cap_sum = np.zeros((2, 2))    # side, joint: capsule torque x share of the step
        self.stop_sum = np.zeros((2, 2))   # side, joint: the hard end's constraint torque x share
        self._n = 0

    def target(self, flex: float, abd: float, k: int = 0) -> np.ndarray:
        """Side k's ends (k: 0 left, 1 right; the abduction end opened by Wrestler.abd_shift)."""
        return self.scale * np.array(ends(flex, abd, self.rot0, self.abd0)) + self.shifts[k]

    def clamp_ik(self, qj: np.ndarray):
        """The IK's clamp for both hips at its planned flexion and abduction (in place)."""
        for k, sd in enumerate(self.sides):
            lo_r, hi_r, lo_a, hi_a = self.target(float(qj[sd["i_flex"]]), float(qj[sd["i_abd"]]), k)
            i = sd["i_abd"]
            qj[i] = min(max(qj[i], lo_a), hi_a)
            # (rotation from the abduction just clamped: the planned leg's own envelope)
            lo_r, hi_r, _, _ = self.target(float(qj[sd["i_flex"]]), float(qj[i]), k)
            i = sd["i_rot"]
            qj[i] = min(max(qj[i], lo_r), hi_r)

    def substep(self, m, d, share: float):
        """Before each mj_step (Wrestler.actuate): the hard ends into jnt_range (ratcheted), the capsule's
        torque into qfrc_applied, and the pain's sums (the last physics step's constraint torque on the ends)."""
        n = d.nefc
        lim = None
        if n:
            import mujoco
            lim = np.flatnonzero(d.efc_type[:n] == mujoco.mjtConstraint.mjCNSTR_LIMIT_JOINT)
        if self.held is None:
            self.held = [None, None]
        for k, sd in enumerate(self.sides):
            t = self.target(float(d.qpos[sd["q_flex"]]), float(d.qpos[sd["q"][1]]), k)
            qr, qa = float(d.qpos[sd["q"][0]]), float(d.qpos[sd["q"][1]])
            q2 = (qr, qr, qa, qa)
            prev = self.held[k]
            held = np.empty(4)
            for e in range(4):
                # an end opens at once; it closes no further than the joint (past the target, the end stays
                # where the joint is, or was, whichever is nearer the target)
                was = q2[e] if prev is None else prev[e]
                if e % 2 == 0:                                   # a lower end
                    held[e] = min(t[e], max(was, q2[e]))
                else:                                            # an upper end
                    held[e] = max(t[e], min(was, q2[e]))
            self.held[k] = held
            for j in (0, 1):
                m.jnt_range[sd["jid"][j]] = (held[2 * j], held[2 * j + 1])
                q = q2[2 * j]
                lo, hi = t[2 * j], t[2 * j + 1]
                tau = capsule(q - (hi - ZONE)) - (capsule((lo + ZONE) - q) if j == 0 else 0.0)   # (not adduction's end)
                d.qfrc_applied[sd["dof"][j]] -= tau
                self.cap_sum[k, j] += share * abs(tau)
            if lim is not None:
                for r in lim:
                    jid = int(d.efc_id[r])
                    if jid in sd["jid"] and d.efc_force[r] > 0.0:
                        self.stop_sum[k, sd["jid"].index(jid)] += share * float(d.efc_force[r])

    def pain_units(self, mass_scale: float, lock_tau: float, cap: float) -> float:
        """This control step's stretch pain: per hip joint and side, capsule torque / PEAK plus the hard
        end's torque / (lock_tau x mass_scale), capped at `cap`."""
        stop = np.minimum(self.stop_sum / (lock_tau * mass_scale), cap)
        return float(np.sum(self.cap_sum / PEAK) + np.sum(stop))
