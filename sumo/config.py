"""Tunable physical constants: body proportions, strength tables, stamina, grip.

Strength numbers are peak isometric joint torques (N*m) for a ~75 kg adult male,
compiled from the usual biomechanics references (Anderson et al. 2007 for the
lower limb, Haering et al. 2019 / Holzbaur et al. 2005 for the upper limb, trunk
values from isokinetic dynamometry studies). They are scaled by
`BodyConfig.strength_scale` for a heavier, stronger rikishi.

Angles are radians. Every joint has two muscle groups (one per direction), each
with its own peak torque and the joint angle where it is strongest. Strength
falls off with a Gaussian of width `width` away from that angle, floored at
`LENGTH_FLOOR`. This is the "leverage" effect: e.g. elbow flexors at full
extension produce roughly half their peak torque.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .dohyo import SHAPE as DOHYO


@dataclass
class BodyConfig:
    height: float = 1.80          # m; segment lengths scale linearly with this
    mass: float = 130.0           # kg; total body mass
    strength_scale: float = 1.5   # multiplier on reference (75 kg) torques
    girth: float = 1.25           # multiplier on trunk/limb radii (sumo build)
    build: float | None = None    # 0 = leanest .. 1 = most massive rikishi: per-segment radii
                                  # interpolated between BUILD_LEAN and BUILD_MASSIVE (body.py)
                                  # instead of the uniform `girth`


@dataclass(frozen=True)
class JointSpec:
    name: str
    axis: tuple[float, float, float]   # local axis for the LEFT side (mirrored for right)
    range: tuple[float, float]
    pos_peak: float      # N*m, muscle group acting in +q direction
    neg_peak: float      # N*m, muscle group acting in -q direction
    pos_opt: float       # angle where +q group is strongest
    neg_opt: float       # angle where -q group is strongest
    width: float         # Gaussian width of the strength-angle curve
    vmax: float          # rad/s, max unloaded shortening velocity
    mirror: bool = False  # flip axis sign on the right side (abduction / rotation)
    nominal: float = 0.0  # neutral standing angle (posture controller target)


# Sign conventions (body faces +x, left is +y, z up):
#   *_flex positive = flexion (limb forward / trunk bends forward / knee bends)
#   *_abd  positive = abduction (limb away from midline)
#   *_rot  positive = internal rotation
#   ankle_flex positive = dorsiflexion (toes up)
SPINE = [
    JointSpec("lumbar_flex",   (0, 1, 0),  (-0.50, 0.90), 180, 250, 0.2, 0.3, 1.2, 6.0),
    JointSpec("lumbar_lat",    (1, 0, 0),  (-0.40, 0.40), 150, 150, 0.0, 0.0, 0.8, 6.0),
    JointSpec("lumbar_twist",  (0, 0, 1),  (-0.50, 0.50),  90,  90, 0.0, 0.0, 1.0, 8.0),
    JointSpec("thoracic_flex", (0, 1, 0),  (-0.30, 0.50), 120, 150, 0.1, 0.1, 0.8, 6.0),
    JointSpec("thoracic_lat",  (1, 0, 0),  (-0.30, 0.30), 100, 100, 0.0, 0.0, 0.8, 6.0),
]
NECK = [
    JointSpec("neck_flex",  (0, 1, 0), (-0.80, 0.90), 40, 50, 0.2, 0.0, 1.0, 8.0),
    JointSpec("neck_lat",   (1, 0, 0), (-0.60, 0.60), 35, 35, 0.0, 0.0, 1.0, 8.0),
    JointSpec("neck_twist", (0, 0, 1), (-1.20, 1.20), 25, 25, 0.0, 0.0, 1.5, 8.0),
]
ARM = [
    JointSpec("shoulder_flex", (0, -1, 0), (-1.00, 3.00),  80,  90, 0.3, 1.2, 1.8, 15.0),
    JointSpec("shoulder_abd",  (1, 0, 0),  (-0.30, 2.80),  70, 100, 0.3, 1.2, 1.8, 15.0, mirror=True, nominal=0.2),
    JointSpec("shoulder_rot",  (0, 0, -1), (-1.20, 1.20),  60,  40, 0.0, 0.0, 1.2, 15.0, mirror=True),
    JointSpec("elbow",         (0, -1, 0), ( 0.00, 2.60),  75,  55, 1.6, 1.4, 2.0, 20.0, nominal=0.3),
]
# Before raising leg strength or vmax to make running easier: docs/experiments.md "Is the body
# too weak to run?" (2026-11-23) tested it (x1.3 hip/knee extension, x1.5 plantarflexion, up to
# x3 everything) and found no faster or steadier run; SUMO_MUSCLE_TEST tries values without editing here.
# But the swing alone tops out near 2.3 m/s on every body, set by the Hill curve at running joint
# speeds, and these values' human sources: docs/experiments.md "How fast can the legs swing?"
# (2026-11-24); scripts/swing_check.py tries others (--variant).
LEG = [
    # 2026-11-24 (docs/experiments.md "How fast can the legs swing?" section 7): the sagittal leg
    # joints' vmax x10 (an effective, in-running curve: the hip keeps ~0.78 of isometric at 10 rad/s,
    # as running's measured hip power needs; dynamometer fits put it at 12-27 rad/s), and hip
    # flexion 150 -> 200, knee flexion 130 -> 160, plantarflexion 170 -> 235 (sprinters' isometric,
    # running's ~3 N m/kg at 3.5 m/s)
    JointSpec("hip_flex",   (0, -1, 0), (-0.50, 2.20), 200, 250, 0.6, 1.4, 1.8, 120.0, nominal=0.15),
    JointSpec("hip_abd",    (1, 0, 0),  (-0.50, 1.00), 140, 150, 0.0, 0.3, 1.0, 12.0, mirror=True),
    JointSpec("hip_rot",    (0, 0, -1), (-0.70, 0.70),  60,  60, 0.0, 0.0, 1.2, 12.0, mirror=True),
    JointSpec("knee",       (0, 1, 0),  ( 0.00, 2.60), 160, 260, 0.8, 1.2, 1.6, 140.0, nominal=0.3),
    # dorsiflexion to 0.7 rad (40 deg): a knee-bent, weight-bearing ankle (lunge test
    # ~35-45 deg in healthy adults), which a heels-down deep crouch needs; at 0.5 the
    # centre of mass can't get over the feet in one, even at full hip flexion
    JointSpec("ankle_flex", (0, -1, 0), (-0.80, 0.70),  45, 235, 0.0, 0.1, 0.9, 100.0, nominal=0.15),
    JointSpec("ankle_inv",  (1, 0, 0),  (-0.40, 0.40),  40,  40, 0.0, 0.0, 0.8, 10.0, mirror=True),
]


def _leg_test():
    """Test-only: SUMO_LEG_TEST="hip_flex.vmax=120,knee.pos_peak=160,..." replaces those LEG spec
    fields (any JointSpec field, numbers) in this process and its spawned workers, so a candidate
    body can be judged without editing LEG (the PD stiffness follows the peaks, as an edit
    would). Unset: nothing changes."""
    import dataclasses
    import os
    raw = os.environ.get("SUMO_LEG_TEST", "")
    for item in (p for p in raw.split(",") if p):
        key, val = item.split("=")
        joint, field_ = key.split(".")
        i = next(i for i, js in enumerate(LEG) if js.name == joint)
        LEG[i] = dataclasses.replace(LEG[i], **{field_: float(val)})


_leg_test()

LENGTH_FLOOR = 0.25          # minimum fraction of peak torque at extreme angles
ECCENTRIC_BOOST = 0.5        # extra torque fraction when muscle is lengthening fast
ACTIVATION_TAU = 0.03        # s, muscle activation time constant (torque low-pass)
HILL_K = 0.45                # force-velocity curvature at the joint level (fits isokinetic data
                             # better than the single-fibre 0.25: ~50% torque at 1/4 vmax)


@dataclass
class StaminaConfig:
    # --- joint (per muscle group) stamina: fast drain, fast recovery ---
    joint_iso_drain: float = 0.08    # /s at 100% isometric effort
    joint_power_drain: float = 0.30  # /s at 100% effort AND max velocity (bursty work)
    joint_recover: float = 0.30      # /s * (1 - stamina) when relaxed
    joint_floor: float = 0.35        # torque fraction left when joint stamina is 0
    # --- whole body stamina: slow drain, very slow recovery ---
    body_drain: float = 0.03         # /s at 100% average effort over all muscles
    body_rest_level: float = 0.08    # average effort below which the body recovers
    body_recover: float = 0.004      # /s (~4 minutes to refill from empty)
    body_floor: float = 0.40         # torque fraction left when body stamina is 0
    # The hands' finger flexors, as a share of the whole-body effort average that
    # drains body stamina. Charged by the squeeze *command* (neural drive), so a
    # fist clenched on nothing costs as much as one clenched on a belt.
    grip_body_share: float = 0.05


@dataclass
class GripConfig:
    # Holding force per hand at grip=1, for a body with strength_scale 1.5 (scales with it).
    # Mawashi: fingers wrapped around a thick cloth belt (a hook grip), limited by
    #   finger-flexor strength rather than friction. Strong adults hang their body
    #   weight (~800-900 N) from one hand on a bar, and a rikishi on a belt is a bit more.
    #   1500 N since 2026-12-08 (1000 before): the rig's lifts tore the right hand's hold at 540-1410 N
    #   (scripts/lift_rig.py). Ballpark (from memory, not yet sourced): a heavy deadlift without straps
    #   puts ~1200-1500 N on each hand, an elite farmer's walk ~1500-1700 N per hand for seconds; a
    #   heavyweight's hook grip on a wrapped cloth belt sits near that top. Lower it if it proves too much
    max_force_mawashi: float = 1500.0
    # Flesh: no wrap, so the hold is friction. Squeeze (~500 N for a strong grip)
    #   times the friction of sweaty skin (mu ~0.3-0.4) gives ~150-200 N.
    max_force_flesh: float = 180.0
    # Wrap (Wrestler._wrap_option; baked 2026-12-30 from trial wrap_grip: unhelped pull + pull_still +0.087
    #   +- 0.023 over the rollback point, 42 seeds gained vs 14 lost of 320, p 0.0002; no harm pooled or on
    #   drills_advanced): fingers closing round a limb thin enough to
    #   encircle (a wrist, an ankle) hold as a hook does, not by friction. At the hand, the limb's local
    #   radius over the hand collider's radius: up to `wrap_full` the full `max_force_wrap` (a big hand's
    #   thumb meets its fingers round ~20-24 cm, a 3.2-3.8 cm radius: ~0.65 of the 5.6 cm hand ball), fading
    #   to flesh's hold by `wrap_none` (the hand round half the limb, at best a C). Under the belt's 1500:
    #   a held wrist can twist out through the thumb's gap. Ballpark (unsourced), like the belt's. On the
    #   eval bodies that is the forearm's wrist half and the shin's ankle end; never the upper arm, thigh or head.
    max_force_wrap: float = 900.0
    wrap_full: float = 0.65
    wrap_none: float = 1.2
    # Reach: the hand<->anchor stretch at which a full-strength hold (grip 1, fresh,
    # this hand's own max force, before the opponent's grip_resist) slips. Each
    # hold's spring is that force / reach, so every body pulls skin and belt as far
    # at its hardest, and weaker holds (a lighter squeeze, a tired hand, a sweaty
    # opponent) slip short of it. Skin and fat slide a long way over the muscle;
    # the belt's cloth gives less for the force it carries.
    reach_flesh: float = 0.06        # m
    reach_mawashi: float = 0.085     # m
    # N*s/m per sqrt(N/m) of the hold's spring (300 N*s/m on a 15000 N/m one), so
    # every hold is damped alike whatever its stiffness
    damping_per_sqrt_k: float = 2.45
    engage_threshold: float = 0.3    # grip value needed to latch onto something touched
    release_threshold: float = 0.1   # grip value below which the hand lets go
    break_distance: float = 0.12     # m; anchor torn away beyond this stretch
    # m; a hold also ends (as a break) once the hand is further than its reach plus
    # this off the held body's skin. Slipping keeps the anchor at the height it was
    # latched at above the skin (wrestler._keep_lift), so that only happens if the
    # anchor lands somewhere odd: a safety, not the usual way a hold ends.
    off_margin: float = 0.01
    regrip_delay: float = 0.3        # s after a break before the hand can latch again
    # A hand's own fatigue effort is max(held force / max hold, empty_squeeze * grip),
    # so squeezing an empty fist tires the hand too, just less than a hard hold.
    empty_squeeze: float = 0.5


@dataclass
class HitConfig:
    """Impacts from the opponent (or the box) drain body stamina.

    An impact's size is the contact force *spike* on a body region: the force
    above that region's slow running average. So a sudden blow counts, but a
    steady chest-to-chest push doesn't keep draining. For each impact event,
    the drained stamina is (smack - bruise_force) / (full_drain - bruise_force),
    clipped to [0, 1], smack the spike's smacking force (smack_speed, below):

      bruise_force  ~ the smallest blunt impact that leaves a bruise
      full_drain    ~ the force that "flattens" a person when it lands there.
                      Head: an elite boxer's punch averages ~3.4 kN (Walilko
                      et al. 2005), so ~4 kN to the face is a knockout. The
                      torso and limbs need much more.
    These are judgement-call baselines, not measured thresholds.

    Calibration (body.TISSUE, probed with a free fist / impactor on a passive body):
    Walilko's elite punch (2.9 kg effective at 9.14 m/s, 3.4 kN measured) reads
    2.7 kN in the sim, so the head's thresholds are the real-world ones x 0.8
    (4 kN -> 3.2 kN). A passive whole-body charge at 2-3 m/s closing puts
    1.6-2.5 kN on the torso and a fist kick-like blow 2 kN on a thigh, at or under
    real-world figures, so torso and limb stay in real units. A head-on head clash
    at 2 m/s closing reads ~1.4 kN, about a third of body stamina.
    """
    bruise_force: float = 500.0
    full_drain_head: float = 3200.0
    full_drain_torso: float = 10000.0
    full_drain_limb: float = 16000.0
    baseline_tau: float = 0.2        # s, running average that separates pushes from blows
    # An impact's size is its smacking force: the spike's peak x min(1, v / smack_speed),
    # v the closing speed (along the normal, at the contact) its contacts on that region meet at,
    # weighted by their force (since 2026-12-09; the fastest contact before), its highest during the spike. Flesh is a spring: its peak force grows linearly with the speed it
    # is met at, where the rigid colliders spike for any touch. smack_speed: a committed
    # tachiai (each ~1 m/s), at and above which the spike counts in full.
    smack_speed: float = 2.0         # m/s
    smack_hold: float = 0.02         # s: closing speed is held (decaying) this long, as the
                                     # contact slows them while the force builds
    # Ripples: the same events measured from a lower floor, only for the replay's skin
    # (godot_viewer/skin.gd); they drain nothing and never reach Wrestler.hits.
    ripple_force: float = 150.0      # N: a spike above this opens one
    ripple_min: float = 40.0         # N: smacking force below which it isn't logged
    # Hand strikes on the opponent (sumo/strikes.py), measured the same way: the
    # hand's contact force on them above its own running average.
    strike_min: float = 200.0        # N: smaller spikes aren't logged as strikes
    fist_grip: float = 0.2           # grip command above which the hand is a closed fist
    # Punch kinjite: a closed fist landing on the opponent's head with at least this
    # smacking force loses the bout (whatever the victim's toughness). Its speed is the
    # fist's own toward the head, so walking face-first into a raised fist isn't one.
    # The viewer's daze spiral starts at the same smack (event_icons.gd DAZE_SMACK), so
    # a foul always reads as a blow that dazes. Until 2026-11-19 the midpoint of
    # bruise_force and full_drain_head, 1850 N.
    punch_foul: float = 800.0        # N

    def smack(self, peak: float, speed: float) -> float:
        """Smacking force (N): a contact force spike's `peak` scaled by the speed
        (m/s) it was met at, min(1, speed / smack_speed); see smack_speed."""
        return peak * min(1.0, max(0.0, speed) / self.smack_speed)


@dataclass
class SimConfig:
    timestep: float = 0.005          # physics step
    frame_skip: int = 4              # physics steps per policy step -> 50 Hz control
    ring_radius: float = DOHYO.ring_radius   # 2.275: the ring is 4.55 m across (data/dohyo.json)
    body: BodyConfig = field(default_factory=BodyConfig)
    stamina: StaminaConfig = field(default_factory=StaminaConfig)
    grip: GripConfig = field(default_factory=GripConfig)
    hits: HitConfig = field(default_factory=HitConfig)
    # reward: penalty on head acceleration (m/s^2), encourages a steady head
    head_jitter_weight: float = 0.1
    head_jitter_scale: float = 5.0


@dataclass(frozen=True)
class PopulationConfig:
    """Body sizes of modern-era (1990-) makuuchi rikishi, as (min, median, max).

    Approximate public figures: shortest Enho (168 cm), tallest Akebono (204 cm),
    lightest Mainoumi (~97 kg), heaviest Konishiki (~285 kg); medians from recent
    banzuke (~184 cm, ~160 kg). Wrestlers are drawn from a bell curve truncated at
    +/- z_max standard deviations, with z_max mapped onto min / max. Below the
    median the curve is squeezed toward min and above it stretched toward max,
    so the distribution is lopsided the way the real one is.
    """
    height_cm: tuple[float, float, float] = (168.0, 184.0, 204.0)
    weight_kg: tuple[float, float, float] = (97.0, 160.0, 285.0)
    correlation: float = 0.5      # tall rikishi tend to be heavy
    z_max: float = 3.0


# How a body's strength and girth follow its size, relative to the BodyConfig
# defaults (1.80 m, 130 kg, strength 1.5, girth 1.25). Holding up a body takes
# torque ~ mass * height; an exponent below 1 makes giants a little weaker for
# their size and small men a little stronger for theirs.
STRENGTH_SIZE_EXP = 0.85
