"""The control and muscle values a wrestler's body runs on (docs/body_pipeline.md).

`HUMAN` is the human sumo athlete's body: both wrestlers (B since 2026-12-16, its dummies trained on it;
the 2026-11-26 body B kept until then, `PAST`, is in git history). It was reached gradually by a schedule
that moved the trained policy from the body of 2026-11-26 to this one, a factor at a time (2026-11-26 to
2026-12-04; `sumo/human.py` and its pacer in git history before its removal, docs/body_pipeline.md "The
schedule", docs/experiments.md). `Wrestler.set_tune` applies one.

Values left as they were on 2026-11-26 because changing them limits no human movement or broke the
policy (armature, the PD's velocity target outside the jog, the torque-angle floor): docs/body_pipeline.md
"Deferred".
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class BodyTune:
    name: str
    target_speed: tuple                 # m/s: hands, feet, head (the slew; the jog opens the feet further)
    filter_hz: float                    # the hands' and feet's targets: a two-pole filter's cutoff
    aux_hz: float | None                # the head's and the angles' (None: unfiltered)
    angle_speed: float                  # rad/s: foot angles, twist, gaze, pelvis pitch
    ik_step: float                      # rad per joint per IK iteration
    kd_ratio: float                     # s: the PD's kd / kp
    effort_floor: float                 # the PD's stiffness share at effort 0
    act_rise: float                     # x the wrestler's own activation time constant
    act_fall: float                     # ... and deactivation
    vmax: dict = field(default_factory=dict)    # joint -> top speed, in place of config's spec (x the wrestler's own)
    peak: dict = field(default_factory=dict)    # joint -> (pos, neg) peak torque, N m, the 75 kg man's
    damping: bool = False               # the joints' MuJoCo damping by group (joint_damping) in place of body.py's 3
    # the hands' asked targets clamped to within the arm's reach less this (m; None: unclamped), from the
    # shoulder (Wrestler.set_action): a target past reach locks the elbow straight, and the policy's
    # exploration noise there moves nothing, so it parked its hands ~15 cm out (2026-12-05: neither a
    # cost on the overreach nor one on straight elbows brought them in; docs/body_pipeline.md "The reach clamp")
    reach_inset: float | None = None
    # joint -> (lo, hi) rad, its range of motion in place of config's spec (before Supple widens it); the
    # joints' MuJoCo range and the IK's clamp both (SumoEnv.set_tune)
    ranges: dict = field(default_factory=dict)
    # the hip's envelope (sumo/hip_envelope.py, docs/hip_envelope.md): hip_rot's and hip_abd's ends moving with the
    # hip's flexion and abduction, the capsule's toe torque before them, the stretch pain's units
    hip_envelope: bool = False
    # the action's per-dim caps past +-1 and the hip height down to 0.42 (wrestler.A_LO / A_HI, HEIGHT_MIN;
    # 2026-12-12, the high shiko). Off: +-1 and 0.6, as every policy before it was clipped (the past body's)
    wide_caps: bool = False
    # the elbows' swivel (wrestler.A_SWIVEL, SWIVEL_RANGE; 2026-12-14): the IK pulls each elbow toward the asked
    # swivel in its arm's nullspace. Off: the swivel dims do nothing and the IK is as before, to the bit
    elbow_swivel: bool = False
    # the legs solved coupled where the IK left a reachable foot off its target (Wrestler.plan, LEG_TOL; 2026-12-14):
    # each leg's six joints together, the foot placed by the hip and knee, turned by the ankle and the leg's swing.
    # Off: the IK is as before, to the bit
    leg_ik: bool = False
    # an arm folded onto its elbow's stop and left more than ARM_TOL off its hand's target is solved again from forward-folded
    # starts (Wrestler._arm_reseed; 2026-12-16): the girdle's lift held such arms at their stops. Off: the IK as before, to the bit
    arm_reseed: bool = False
    # the shoulder girdle placed from the hands' targets (sumo/girdle.py; 2026-12-14), where the body has one
    # (body.py builds it into every wrestler). Off: held at rest, the body as without it
    girdle: bool = False
    # the trunk joints' (lumbar, thoracic) PD: (stiffness x, damping x on top of kd_ratio x the raised stiffness). At
    # (1, 1) the trunk was a 1.9-2.3 Hz spring with a damping ratio ~0.2 under its 63 kg (full effort), wobbling 5-9 deg
    # round its own targets with the arms still; people's measure ~2.5 Hz (extension) to ~4.4 Hz (side-bending) at a
    # ratio ~0.3-0.5 (system identification: Moorhouse & Granata 2005; docs/body_pipeline.md "The trunk's servo")
    trunk_servo: tuple = (1.0, 1.0)


# The hip's envelope (2026-12-13, docs/hip_envelope.md) in place of one wider range: opening the hips everywhere
# for the high shiko (hip_abd to 1.6, hip_rot to +-1.0) was rolled back after probation (runs/ab_queue/hip_wide: the
# rotation stop had been holding the stance leg); its A/B (runs/ab_queue/hip_envelope) kept it (2026-12-14).
# The elbows' swivel, the legs' coupled solve and the shoulder girdle (2026-12-14), the arms' re-seed and the neck's
# extension to 80 deg (2026-12-15, docs/body_audit.md: a human's is 70-85; 46 before, short of seeing the opponent
# from a deep crouch) came with the new body (2026-12-16). The trunk's servo (2026-12-20): an untrained check helped
# every stage it touched (runs/probe/trunk_probe.json).
HUMAN = BodyTune(
    "human", target_speed=(15.0, 15.0, 15.0, 15.0, 15.0), filter_hz=18.0, aux_hz=18.0,
    angle_speed=30.0, ik_step=0.4,
    kd_ratio=0.03,                      # (0.06 -> 0.045 with the gains, -> 0.03 last, behind the filter)
    effort_floor=0.05,
    act_rise=0.4, act_fall=1.5,         # 30 ms -> 12 ms up, 45 ms down
    vmax={"shoulder_flex": 30.0, "shoulder_abd": 30.0, "shoulder_rot": 120.0, "elbow": 50.0,
          "lumbar_flex": 20.0, "lumbar_lat": 20.0, "lumbar_twist": 25.0,
          "thoracic_flex": 20.0, "thoracic_lat": 20.0,
          "neck_flex": 15.0, "neck_lat": 15.0, "neck_twist": 15.0},
    peak={"elbow": (90.0, 70.0), "shoulder_abd": (85.0, 110.0)},
    damping=True,
    reach_inset=0.005,
    hip_envelope=True,
    wide_caps=True,
    elbow_swivel=True,
    leg_ik=True,
    girdle=True,
    arm_reseed=True,
    trunk_servo=(2.0, 1.6),
    ranges={"neck_flex": (-1.40, 0.90),
            # $SUMO_ANKLE_DORSI (rad; trial ankle_dorsi, 2026-12-31): the ankle's dorsiflexion stop, config.py's 0.70
            # (40 deg, about the healthy adult mean in the weight-bearing lunge test) raised toward an athlete's
            # ~45-50 deg. 23 of the 40 posed grips ask a flat foot for more than 40 deg (shins leaning 41-67 deg), so
            # the sim lifts the heel and stands the body up to 11 cm higher (docs/grip_rung.md "The check after the
            # bake"); 47 deg clears the shallower ones. Past ~50 a person comes up on the balls of the feet, which the
            # box sole can't do (a toe segment, not more range).
            **({"ankle_flex": (-0.80, float(os.environ["SUMO_ANKLE_DORSI"]))}
               if os.environ.get("SUMO_ANKLE_DORSI") else {}),
            # $SUMO_ANKLE_INV (rad; trial ankle_inv, planned 2026-12-31): the ankle's inversion stop (the sole turned
            # in: ankle_inv's low end, mirrored, positive being eversion), config.py's 0.40 (23 deg) opened toward the
            # human ~30-35 deg; eversion keeps its 23 (human ~15-20, and the missing midfoot's roll onto the foot's
            # inner edge stands in there)
            **({"ankle_inv": (-float(os.environ["SUMO_ANKLE_INV"]), 0.40)}
               if os.environ.get("SUMO_ANKLE_INV") else {})},
)

# the joints' MuJoCo damping (N m s/rad) under `damping`: big joints, the small ones (shoulders,
# elbows, neck), and the ankles, which keep body.py's 3
DAMP_BIG, DAMP_SMALL, DAMP_ANKLE = 1.0, 0.3, 3.0
SMALL_JOINTS = ("shoulder", "elbow", "neck")


def joint_damping(joint_name: str) -> float:
    """The ankles keep theirs: a human ankle in stance damps ~0.03 N m s/rad per kg (Rouse et al.
    2014), ~5 for these bodies, and on the foot's light inertia MuJoCo's implicit damping is what
    keeps the stiff PD from chattering once activation is fast (runs/probe/human/hold.py)."""
    if joint_name.startswith("ankle"):
        return DAMP_ANKLE
    return DAMP_SMALL if joint_name.startswith(SMALL_JOINTS) else DAMP_BIG
