"""The new body's switches, baked in (2026-12-16; soft bellies 2026-12-19, docs/soft_belly.md; the belly's knee 2026-12-20; docs/body_change_checklist.md, docs/body_pipeline.md).

Each was an import-time `$SUMO_*` switch, off unless set; the new body (every one at the value below) trained
through the run rung and drills_simple, so its values are now the code's: unset means today's value, and the
variable still turns it off ("0") or to another value, so older runs replay on the body they trained on.
`runs.run_env` fills in, for a run whose record predates one, its value before (`before`); `runs.env_now`
records every baked one's value now, "0" included. {var: (value now, value before)}.

Not baked: `$SUMO_DUMMY_DIR` (B's dummies pinned to pre-new-body copies until B's swap, checklist section 8) and
the A/B queue's own (`$SUMO_ENVS_PER_PROC`, `$SUMO_BELT_SIDE`, `$SUMO_GAIT_SET`, `$SUMO_HIP_ABD_SHIFT`).
"""
import os

_DATA = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data"))

BAKED = {
    "SUMO_DENSITY_GIRTH": ("1", "0"),            # body_density.BLEND: parts sized from their mass at flesh density
    "SUMO_GIRTH_B": ("0", None),                 # B's girth apart (B keeps the PAST body); before: see `before`
    "SUMO_LONG_ARMS": ("1", "0"),                # body_density.ARM_K, both wrestlers
    "SUMO_SHOULDER_DROP": ("1", "0"),            # body_density.shoulder_z, A only
    "SUMO_HIP_NARROW": ("1", "0"),               # body_density.HIP_HALF
    "SUMO_BELLY_DEPTH": ("1.2", "0"),            # body_density.BELLY_DEPTH, A only
    "SUMO_BELLY_RMAX": ("0.275,0.3", "0"),       # body_density.BELLY_RMAX: the belly's knee, the deepest eased (2026-12-20)
    "SUMO_KEEP_HEIGHT": ("1", "0"),              # body.length_scale
    "SUMO_BELT_CLOTH": ("1,0.01", "0"),          # body.belt_cloth, A only, 1 cm
    "SUMO_CONE_LIMBS": ("1", "0"),               # limb_shape, A only
    "SUMO_GIRDLE": ("1", "0"),                   # girdle.py, body_tune.HUMAN.girdle
    "SUMO_ELBOW_SWIVEL": ("1", "0"),             # body_tune.HUMAN.elbow_swivel
    "SUMO_LEG_IK": ("1", "0"),                   # body_tune.HUMAN.leg_ik
    "SUMO_NECK_EXT": ("1", "0"),                 # body_tune.HUMAN ranges: the neck to 80 deg
    "SUMO_TRUNK_SERVO": ("2,1.6", "0"),          # body_tune.HUMAN.trunk_servo: the trunk joints' PD stiffness x2, damping x1.6 more (2026-12-20)
    "SUMO_IK_CAP": ("0.05", "0"),                # wrestler.IK_CAP: each effector's IK error capped per pass, m (2026-12-20)
    "SUMO_ARM_RESEED": ("1", "0"),               # body_tune.HUMAN.arm_reseed (baked on its own 2026-12-16, no trial)
    "SUMO_SOFT_BELLY": ("1", "0"),               # body_density.soft_belly: belly and chest as soft as their fat (2026-12-19)
    # the belly knee's table since 2026-12-20 (soft from 2026-12-19, newbody3 from 2026-12-16: those runs record theirs)
    "SUMO_SHIKIRI_TABLE": (os.path.join(_DATA, "shikiri_postures_slope.json"),
                           os.path.join(_DATA, "shikiri_postures.json")),
    "SUMO_CROUCH_TABLE": (os.path.join(_DATA, "crouch_postures_new_body.json"),
                          os.path.join(_DATA, "crouch_postures.json")),
}

# the ladder set $SUMO_GIRTH_B=0 from the new body's start (runs/ladder.log 2026-12-15 19:13), but records then
# left "0" out; the new-body A/B arms before it ran with B's girth following A's
GIRTH_B_FROM = "2026-12-15 19:13"
# baked before its var was among the recorded switches (ab_queue.SWITCHES): a run (re)started since then lacks it in its
# record but trained with today's value (the trunk's servo, commit c3dfdbd)
RECORDED_FROM = {"SUMO_TRUNK_SERVO": "2026-12-20 01:01:48"}


def get(var: str) -> str:
    """The switch's value in this process: the environment's, unset or "" today's ("0" turns it off). ("" is how
    the A/B queue and ladder_switches.ps1 clear a switch they don't set: that now means today's body.)"""
    return os.environ.get(var, "") or BAKED[var][0]


def before(var: str, rec: dict, started: str | None = None) -> str:
    """`var`'s value for a run whose record `rec` (its other switches, baked ones filled in) lacks it."""
    if var == "SUMO_GIRTH_B":
        girth = rec.get("SUMO_DENSITY_GIRTH", "0")
        return "0" if girth in ("", "0") or (started or "") >= GIRTH_B_FROM else girth
    if var in RECORDED_FROM and (started or "") >= RECORDED_FROM[var]:
        return BAKED[var][0]
    return BAKED[var][1]
