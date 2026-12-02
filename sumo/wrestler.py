"""One simulated rikishi: index bookkeeping, target-based controller, grip.

The policy never commands joints directly. Each control step it sets:

  * a position target for each end effector (hands, feet, head), expressed in
    the wrestler's *heading frame* (origin at the waist root, gravity-aligned,
    rotated by the pelvis yaw),
  * an effort level per effector (how hard to pursue that target),
  * grip strength per hand,
  * torso twist, gaze direction (yaw/pitch), foot orientation, pelvis pitch,
  * a walk command (forward, left, turn) for the footstep generator in sumo/gait.py,
    whose foot motion is added on top of the foot targets,
  * a hip height (A_HEIGHT), the walk lab's height slider: the gait generator's
    fourth input. It adds the shared crouch posture for that height on top of the
    targets, pelvis, foot and gaze pitch, and leans the trunk to match. It is
    relative to `height_base`, the height a stage asks for (crouch_walk's; 1 = the
    neutral stance everywhere else): 0 = "as asked", so a policy that leaves it at
    0 crouches to the asked-for height with the shared posture, and one that never
    gets asked is untouched.

Once per control step, damped-least-squares IK turns those targets into desired
joint angles (relative to the current pelvis tilt). Every physics step a joint
PD (stiffness scaled by effort) produces desired torques, and the muscle model
clips them to what the joints can physically produce, so reaching with a
straight arm or pushing from a deep squat is naturally weaker.
"""
from __future__ import annotations

import copy
import os
from dataclasses import replace

import mujoco
import numpy as np

from .athlete import TWITCH_VMAX_POW, Athlete, joint_range
from .body import EFFECTORS, SIDES, joint_list
from .config import SimConfig
from .gait import PARAMS_PATH, Gait, GaitParams
from .mathutil import clamp, clip
from .muscles import MuscleModel, _sat_count

N_ACTIONS = 36
N_ACTIONS_PRE_GAIT = 32     # policies saved before the walk command (see train.load_init)
N_ACTIONS_PRE_HEIGHT = 35   # ... and before the hip height
A_TARGETS = slice(0, 15)
A_EFFORT = slice(15, 20)
A_GRIP = slice(20, 22)
A_TWIST = 22
A_GAZE = slice(23, 25)
A_FOOT = (slice(25, 28), slice(28, 31))
A_PELVIS = 31
A_GAIT = slice(32, 35)      # walk command: forward (-1 .. GaitParams.c_top: past +1 a jog), left, turn (sumo/gait.py)
A_HEIGHT = 35               # hip height: base + HEIGHT_RANGE x this (x neutral standing), 0 = as asked
# (2026-11-24: the march, 36, and the sprint, 37, are gone; docs/locomotion.md. Their history:
# docs/experiments.md "Step effort apart from the walk command", docs/running.md)
HEIGHT_RANGE = 0.4
HEIGHT_MIN, HEIGHT_MAX = 0.6, 1.05     # the posture table's span (data/crouch_postures.json)
# (Until 2026-11-15 the base was always 1: crouch_walk's policy then sat at +0.35, past
# the 1.05 clamp, whatever height was asked, and never moved the gait's posture; it
# crouched with the foot targets instead. Relative to the asked-for height, 0 crouches.)


def height_of(x: float, base: float = 1.0) -> float:
    """The hip height (x neutral standing) an A_HEIGHT action value asks for, on top of
    `base` (the stage's asked-for height, Wrestler.height_base)."""
    return float(min(HEIGHT_MAX, max(HEIGHT_MIN, float(base) + HEIGHT_RANGE * float(x))))


def height_action(h: float, base: float = 1.0) -> float:
    """The A_HEIGHT action value that asks for hip height `h` over `base` (inverse of height_of)."""
    return float(min(1.0, max(-1.0, (float(h) - float(base)) / HEIGHT_RANGE)))

_GAIT_PARAMS: GaitParams | None = None
_GAIT_MTIME: float | None = None


def gait_params(reload: bool = False) -> GaitParams:
    """The tuned step-cycle parameters (data/gait_params.json), read once per process.
    reload=True re-reads them if the file changed since (the live viewer, which runs
    for days); a file caught mid-write keeps the previous set."""
    global _GAIT_PARAMS, _GAIT_MTIME
    try:
        mtime = os.path.getmtime(PARAMS_PATH)
    except OSError:
        mtime = None
    if _GAIT_PARAMS is None or (reload and mtime != _GAIT_MTIME):
        try:
            _GAIT_PARAMS, _GAIT_MTIME = GaitParams.load(), mtime
        except (OSError, ValueError):
            if _GAIT_PARAMS is None:
                _GAIT_PARAMS = GaitParams()
    return _GAIT_PARAMS

# Target ranges in the heading frame, centred on where each effector sits in the
# neutral pose (so action 0 = "hold neutral stance"). Asymmetric per axis: how far
# action +1 / -1 moves the target, for a 1.80 m body (scaled by height). Axes are
# (forward, outward, up) -- y is mirrored so + means "away from the midline".
# Sized to reach the whole sumo repertoire: fists on the clay, deep shikiri
# crouch (feet 0.65 m up toward the hips), shiko stance, head down at chest level.
TARGET_POS = {   # reach for action +1: forward, outward, up
    "hand": np.array([0.75, 0.60, 0.90]), "foot": np.array([0.50, 0.45, 0.65]),
    "head": np.array([0.75, 0.40, 0.10]),
}
TARGET_NEG = {   # reach for action -1: backward, inward, down
    "hand": np.array([0.60, 0.60, 0.95]), "foot": np.array([0.50, 0.25, 0.10]),
    "head": np.array([0.35, 0.40, 0.65]),
}


# Joint PD: stiffness = KP_PER_PEAK * (peak torque) per radian at full effort,
# so a ~0.25 rad error asks for the joint's full strength. Effort scales it down.
KP_PER_PEAK = 4.0
KD_RATIO = 0.06            # kd = KD_RATIO * kp  (seconds)
EFFORT_FLOOR = 0.2         # stiffness fraction at effort 0
# Effort is neural drive: it also caps force, at this fraction of what the
# muscles can give (at effort 0) rising linearly to all of it (at effort 1).
# Without this, big target errors saturate every joint regardless of effort
# and the policy can't ask for a gentle movement (rising from shikiri launched
# the body into the air at any effort).
DRIVE_FLOOR = 0.15


def _reflex_test() -> dict | None:
    """Test-only (2026-12-01): SUMO_REFLEX="b=0.03,f=6,delay=0.025,groups=legs" adds a stretch
    reflex to the joint PD: tau += b x kp x (v_ref - qd(t - delay)) on the joints of `groups`
    (legs, spine, neck, arms; "+"-joined, or all). Its gain follows kp (effort), as a reflex's
    gain follows background activation; `v_ref` is the intended joint velocity (q_des's
    finite difference over each control step) through a one-pole low-pass at f Hz, so it
    resists deviations from the planned motion and not the motion itself (Feldman's lambda
    model: a voluntary move shifts the reflex's threshold); f=0 damps toward rest. The delay
    is the spinal loop's (short-latency 20-60 ms). Unset: nothing changes."""
    raw = os.environ.get("SUMO_REFLEX", "")
    if not raw:
        return None
    kv = dict(item.split("=") for item in raw.split(",") if item)
    return {"b": float(kv.get("b", 0.03)), "f": float(kv.get("f", 6.0)), "delay": float(kv.get("delay", 0.025)),
            "groups": kv.get("groups", "legs")}


REFLEX = _reflex_test()


def _spinal_test() -> dict | None:
    """Test-only (2026-12-01, the "spinal cord" layer): SUMO_SPINAL="c=0.06,f=6,groups=legs" damps each
    joint of `groups` toward the policy's smoothed intended velocity, -b (qd - v_ref), with b = c x kp at
    this control step's effort (a reflex's gain follows activation). The -b qd half is MuJoCo joint
    damping (dof_damping, integrated implicitly by implicitfast: no delay, stable at any b); the +b v_ref
    half a generalized force (qfrc_applied), outside the muscle limits like the damping, so the two cancel
    whenever the joint moves as intended and a fast intended move meets nothing. v_ref: q_des's
    finite difference over each control step through a one-pole low-pass at f Hz (0: damp toward rest).
    ref=intent is that; ref=hp takes v_ref from the joint's own speed through the low-pass, updated every
    physics step: -b x the high-passed speed, a passive damper (no energy in) that leaves motion slower
    than f alone and damps chatter, slaps and buckling (intent's v_ref ran ~180 N m of drive past the
    muscles' capacity, the policy's joints following its intent only at correlation 0.48); ref=rest
    is plain implicit damping. Wrestler A only (B's frozen policies never trained with it). Unset: nothing changes."""
    raw = os.environ.get("SUMO_SPINAL", "")
    if not raw:
        return None
    kv = dict(item.split("=") for item in raw.split(",") if item)
    return {"c": float(kv.get("c", 0.06)), "f": float(kv.get("f", 6.0)), "groups": kv.get("groups", "legs"),
            "ref": kv.get("ref", "intent")}


SPINAL = _spinal_test()
# Max speed at which targets can move (the policy's commands are slew-limited so a
# jump in the action doesn't teleport the IK solution). m/s for hands/feet/head.
TARGET_SPEED = np.array([4.0, 4.0, 2.5, 2.5, 1.5])
# extra m/s the feet's targets may move at the jog (x the gait's jog share, Gait.jog): a
# stance foot slides back under the hips at the body's own speed, so 2.5 m/s capped any
# gait at about that (the swing foot, coming through at up to ~2x it, well under)
RUN_FOOT_SPEED = 20.0
FEET_MASK = np.array([0.0, 0.0, 1.0, 1.0, 0.0])
RUN_PD_FF = 1.0               # x the joint PD's velocity target at the jog (Wrestler.qd_des)
# Open limits (A/B 2026-11-26, docs/experiments.md "What holds the ramp at ~1.35 m/s?"):
# SUMO_OPEN_LIMITS=1 opens what the jog opens whatever the gait is doing, so a walk command near
# +1 isn't held to smoothing limits no person has: the hands' and feet's target slew at
# OPEN_TARGET_SPEED (a punch's hand ~8-10 m/s, a sprinter's swing foot ~2x the body), the feet's
# orientation slew at its jog top, the joint PD's velocity target in full (RUN_PD_FF). The
# jitter that the slew smoothed is priced instead (Stage.posture_terms "jitter", SUMO_TARGET_JITTER).
# (or a comma list of the parts: slew, angle, pd)
_OPEN = os.environ.get("SUMO_OPEN_LIMITS", "")
_OPEN_PARTS = {"slew", "angle", "pd"} if _OPEN in ("1", "all") else set(x for x in _OPEN.split(",") if x and x != "0")
OPEN_LIMITS = "slew" in _OPEN_PARTS
OPEN_ANGLE = "angle" in _OPEN_PARTS
OPEN_PD = "pd" in _OPEN_PARTS
OPEN_TARGET_SPEED = np.array([15.0, 15.0, 15.0, 15.0, 1.5])
# Target filter (2026-11-26, docs/experiments.md "Opening the slew"): SUMO_TARGET_FILTER=HZ runs the
# hands' and feet's asked targets through two first-order low-pass poles at HZ in place of their speed
# cap (kept only as a safety stop, OPEN_TARGET_SPEED): a fast smooth move passes a few tens of ms late
# at nearly full speed, a step-to-step alternation is cut (+-10 cm -> +-3 cm at 10 Hz). 0 / unset: off.
# "FROM:TO" (Hz) instead: the cutoff moves FROM -> TO with OPEN_K (the cap opening with it, by
# SUMO_OPEN_LIMITS=slew), so the big moves are always smoothed by one or the other; the cap is then
# not opened outright (the ramped A/B, 2026-11-26). 25 Hz at 50 Hz control is ~1 ms of lag.
_TF = os.environ.get("SUMO_TARGET_FILTER", "0") or "0"
TARGET_FILTER_RAMP = tuple(float(x) for x in _TF.split(":")) if ":" in _TF else None
TARGET_FILTER = TARGET_FILTER_RAMP[0] if TARGET_FILTER_RAMP else float(_TF)
# SUMO_TARGET_FIR=2 | 3 instead: each asked target averaged over the last 2 control steps (10 ms late,
# a step-to-step alternation gone) or 1-2-1 over 3 (20 ms): no lag worth the name on a small correction,
# which the 6 Hz filter's ~50 ms broke untrained (stand 10/12 -> 1/12 under shoves).
TARGET_FIR = int(os.environ.get("SUMO_TARGET_FIR", "0") or 0)
LIMB_ROWS = np.array([True, True, True, True, False])[:, None]
# how far open, 0..1: 1 unless SUMO_OPEN_RAMP="DELAY,SPAN" (training steps from the run's first
# set_progress) eases it in (SumoEnv.set_progress sets it in every worker, rehearsal ones too).
# Opened at once, the 2026-11-26 run policy fell in ~1.4 s everywhere: its foot commands' jitter,
# smoothed by the slew, went straight to the IK and the PD's velocity target.
OPEN_K = 0.0 if os.environ.get("SUMO_OPEN_RAMP") else float(os.environ.get("SUMO_OPEN_K", "") or 1.0)   # (SUMO_OPEN_K: judge at a given opening)
# The PD's velocity target on its own schedule (OPEN_PD, after the slew; 2026-11-26):
# SUMO_PD_RAMP="FROM,TO" in rung steps (train.py's set_progress count, so it carries across the
# ladder's chunks, each its own process) eases OPEN_PD_K 0 -> 1; SUMO_PD_K judges at a given share.
# Processes that never get set_progress (the ladder's evals) judge at SUMO_PD_K, else fully open.
OPEN_PD_K = float(os.environ.get("SUMO_PD_K", "") or 1.0)
PD_SCHEDULED = bool(os.environ.get("SUMO_PD_RAMP") or os.environ.get("SUMO_PD_K"))
ANGLE_SPEED = 6.0          # rad/s for gaze / foot orientation / twist / pelvis pitch
# extra rad/s the feet's orientation may turn at the jog (x Gait.jog): a running foot pitches at up
# to ~9 rad/s (the Mixamo clips at 4.5 m/s; sprinters' ankles ~18), and 6 put the ankle's target half
# a stride behind (docs/experiments.md "How fast can the legs swing?")
RUN_FOOT_ANGLE_SPEED = 14.0
IK_ITERS = 4
IK_DAMPING = 0.05
IK_MAX_STEP = 0.15         # rad per joint per iteration: keeps DLS from jumping near singularities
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


_I1, _I2 = np.array([1, 2, 0]), np.array([2, 0, 1])   # (arrays: a list index is converted on every call)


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
        self.k = 0.0               # N/m, this hold's spring (GripConfig reach)
        self.c = 0.0               # N*s/m, its damping
        self.reach = 0.0           # m, the stretch at which a full-strength hold slips
        self.lift = 0.0            # m, the anchor's height above the held body's skin at the latch
        self.local = np.zeros(3)
        self.cooldown = 0.0
        self.prev_stretch = None
        self.force = np.zeros(3)
        self.stamina = 1.0
        self.slid = 0.0            # m the anchor has slipped, in total (for replays)
        self.pull = np.zeros(3)    # m, world: hand minus anchor while held (for the replay's skin)
        self.ended = None          # "release" / "break" when a hold just ended (a reader clears it);
                                   # "moved" (the sticky belt took it), "refused" (grip_allow let it go)
        # the sticky belt's part in this hold (Wrestler.grip_snap), for replays: 0 none, 1 latched
        # by the snap (the hand wasn't touching it) or moved there, 2 held past where a hold without
        # the snap would have torn
        self.sticky = 0
        self.snapped = False       # latched / moved by the snap

    @property
    def active(self) -> bool:
        return self.body >= 0


class Wrestler:
    def __init__(self, model: mujoco.MjModel, prefix: str, cfg: SimConfig, athlete: Athlete | None = None):
        m = model
        self.m, self.p, self.cfg = m, prefix, cfg
        self.athlete = athlete or Athlete(body=cfg.body)
        self.body, self.mods = self.athlete.body, self.athlete.mods
        mods = self.mods
        # a training dial on this wrestler's holding force (x the cap; SumoEnv.reset
        # puts it back to 1 each episode, a stage may lower it): a weaker hold slips sooner
        self.grip_scale = 1.0
        # a helper's say over what this wrestler's hands may hold: None, anything; else
        # only these geoms (opponent's), and a hold on any other body lets go (a stage's
        # arm help: Drills.shape_action). SumoEnv.reset puts it back to None
        self.grip_allow: set[int] | None = None
        # a hand-hold's "sticky" target (Drills.belt_snap): (geoms, their body, radius m, hold)
        # or None. A closing hand within the radius of that body latches onto it as if touching
        # it, and one holding something else there moves its hold to it (update_grips); with
        # `hold` true a hold on it tears only the radius further out. SumoEnv.reset puts it back to None
        self.grip_snap: tuple | None = None
        self.k = self.body.height / 1.80
        self.mass_scale = self.body.mass / 75.0

        jl = joint_list()
        self.joint_names = [n for n, _, _ in jl]
        self.specs = [s for _, s, _ in jl]
        self.ankle_flex_idx = [self.joint_names.index(f"ankle_flex_{s}") for s in ("l", "r")]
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
        self.chest_geom = m.geom(prefix + "chest").id
        self.arm_geoms = np.array([m.geom(prefix + n).id for n in
                                   ("hand_l", "hand_r", "forearm_l", "forearm_r")])

        self.q_nom = np.array([s.nominal for s in self.specs])

        # target boxes (heading frame), per effector, centred on the neutral pose
        tmp = mujoco.MjData(m)
        # upright and unrotated: the full quaternion, since qpos0 holds the spawn
        # yaw (wrestler B faces the other way; setting only w left it 90 deg off)
        tmp.qpos[self.root_q + 3:self.root_q + 7] = (1.0, 0.0, 0.0, 0.0)
        tmp.qpos[self.qadr] = self.q_nom
        mujoco.mj_kinematics(m, tmp)
        pel = tmp.xpos[self.b["pelvis"]]
        self.t_center = np.array([tmp.site_xpos[self.site[e]] - pel for e in EFFECTORS])
        # target box sizes follow the limb they move (Long Reach / Leggy)
        limb = {"hand": mods.arm_length, "foot": mods.leg_length, "head": 1.0}
        self.t_pos = np.array([TARGET_POS[e.split("_")[0]] * self.k * limb[e.split("_")[0]] for e in EFFECTORS])
        self.t_neg = np.array([TARGET_NEG[e.split("_")[0]] * self.k * limb[e.split("_")[0]] for e in EFFECTORS])
        self.mirror_y = np.array([1.0, -1.0, 1.0, -1.0, 1.0])

        peak = np.maximum([s.pos_peak for s in self.specs], [s.neg_peak for s in self.specs])
        strength = np.array(mods.joint_strength(self.joint_names, self.athlete.handedness))
        self.kp_full = KP_PER_PEAK * peak * self.body.strength_scale * strength
        ranges = [joint_range(n, s.range, mods) for n, s in zip(self.joint_names, self.specs)]   # Supple
        self.q_lo = np.array([r[0] for r in ranges])
        self.q_hi = np.array([r[1] for r in ranges])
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
        # Jacobians are written straight into one flat buffer (a (3, nv) view per
        # task) whose extra last element stays 0, and each task's (3, 4) block is
        # gathered with one precomputed index: the padded slots (dof nv) read that 0.
        size = 8 * 3 * nv
        self._jac_flat = np.zeros(size + 1)
        self._link_jac_views()
        task, row = np.arange(8)[:, None, None], np.arange(3)[None, :, None]
        dof = self._ik_dofs[:, None, :]
        self._ik_take = np.where(dof < nv, task * 3 * nv + row * nv + dof, size)    # (8, 3, 4)
        self._eye_lam = IK_DAMPING ** 2 * np.eye(3)

        # trait modifiers: a bigger stamina pool drains slower, toughness raises the
        # force an impact needs to drain it all, joint endurance slows joint fatigue
        fatigue = 1.0 / mods.joint_endurance
        stamina = replace(cfg.stamina, body_drain=cfg.stamina.body_drain / mods.stamina_capacity,
                          body_recover=cfg.stamina.body_recover * mods.recovery,
                          joint_recover=cfg.stamina.joint_recover * mods.recovery,
                          joint_iso_drain=cfg.stamina.joint_iso_drain * fatigue,
                          joint_power_drain=cfg.stamina.joint_power_drain * fatigue)
        self.hit_cfg = replace(cfg.hits, full_drain_head=cfg.hits.full_drain_head * mods.head_toughness,
                               full_drain_torso=cfg.hits.full_drain_torso * mods.body_toughness,
                               full_drain_limb=cfg.hits.full_drain_limb * mods.body_toughness)
        self.muscles = MuscleModel(jl, self.body, stamina, strength,
                                   mods.muscle_speed * mods.twitch ** TWITCH_VMAX_POW,
                                   activation_speed=mods.twitch, diesel=mods.diesel,
                                   tachiai=mods.tachiai_strength)
        self.grips = [Grip(cfg.grip), Grip(cfg.grip)]
        self.base_kp_full = self.kp_full.copy()
        self.hb = None                           # sumo/human.py's HumanBody (set_human); None: as built
        self.ik_step = IK_MAX_STEP
        self._jacp = np.zeros((3, m.nv))
        self._jacr = np.zeros((3, m.nv))
        self.gait = Gait(gait_params())
        self.reset_control()

    def _link_jac_views(self):
        """_jac_buf: one (3, nv) view into _jac_flat per IK task (mj_jac* write there)."""
        nv = self.m.nv
        self._jac_buf = [self._jac_flat[k * 3 * nv:(k + 1) * 3 * nv].reshape(3, nv) for k in range(8)]

    def __deepcopy__(self, memo):
        """A plain deep copy, then the Jacobian views re-made: deepcopy turns views into
        separate arrays, and the copy's IK would read a _jac_flat nothing writes to."""
        new = self.__class__.__new__(self.__class__)
        memo[id(self)] = new
        for k, v in self.__dict__.items():
            setattr(new, k, copy.deepcopy(v, memo))
        new._link_jac_views()
        return new

    # ------------------------------------------------------------------
    def reset_control(self):
        self.action = np.zeros(N_ACTIONS)
        self.targets_local = self.t_center.copy()
        self.targets_cmd = self.targets_local.copy()
        self._tf1, self._tf2 = self.targets_local.copy(), self.targets_local.copy()
        self._af1 = self._af2 = self._hf1 = self._hf2 = None   # (the angles' and head's filter, sumo/human.py)
        # added to the decoded effector targets before the slew limit (heading
        # frame, m): how a gait generator (sumo/gait.py) moves the feet on top of
        # whatever the policy asks for
        self.target_offset = np.zeros((5, 3))
        # extra joint torque added to the PD every physics step (before the muscle
        # limits), e.g. sumo/gait.py's stance-leg weight support
        self.tau_ff = np.zeros(len(self.specs))
        self.foot_yaw_offset = np.zeros(2)      # rad, added to each foot's yaw target (turning)
        self.foot_pitch_offset = np.zeros(2)    # rad, added to each foot's pitch target (gait's ankle helper)
        self.gait_cmd = np.zeros(3)
        self.height_cmd = 1.0                   # hip height asked for (A_HEIGHT), x neutral standing
        self.height_base = 1.0                  # what A_HEIGHT = 0 means (a stage's asked-for height)
        self.pelvis_pitch_offset = 0.0          # rad, from the gait (the hip height's posture)
        self.gaze_pitch_offset = 0.0            # rad, likewise
        self.gait.reset()
        self.effort = np.full(5, 0.6)
        self.grip_cmd = np.zeros(2)
        self.twist = 0.0
        self.gaze = np.zeros(2)
        self.gaze_cmd = np.zeros(2)              # (asked, before the slew: the replay's reach ghosts)
        self.foot_rot = np.zeros((2, 3))
        self.foot_rot_cmd = np.zeros((2, 3))     # (asked, before the slew: the replay's reach ghosts)
        self.pelvis_pitch = 0.0
        self.foot_contact = np.zeros(2)
        self.q_des = self.q_nom.copy()
        # the joint PD's velocity target while running (None otherwise: it damps toward
        # standing still, as it always has): run share x how fast q_des moved over the
        # last control step. The PD's damping (KD_RATIO x kp) against the joints' own
        # speed braked a leg swinging at 5 rad/s with ~1000 N m, so no run got past ~1 m/s
        self.qd_des = None
        self._ctrl_dt = 0.0
        self._rx_buf = None          # (REFLEX: the joints' speeds over the last delay, a ring)
        self._rx_vref = None
        self._sp_vref = None         # (SPINAL: the smoothed intended joint velocity)
        self._sp_b = None
        self.hit_baseline = np.zeros(3)
        self.hit_peak = np.zeros(3)
        self.hit_speed = np.zeros(3)     # m/s, each open impact's closing speed so far
        self.hit_approach = np.zeros(3)  # m/s, recent closing speed per region (decaying max)
        # (region, smacking force N, stamina drained); smacking force under bruise_force
        # drains nothing (a lean or a brush, not a blow)
        self.hits: list[tuple[str, float, float]] = []
        self.hit_detail: list[tuple[float, float]] = []   # per hit: (raw peak N, closing speed m/s)
        self.impact_onset = False   # an impact event began this physics step
        # ripples (HitConfig.ripple_force): the same, from a lower floor, for the replay's skin
        self.rip_peak = np.zeros(3)
        self.rip_speed = np.zeros(3)
        self.ripples: list[tuple[str, float, float, float]] = []   # (region, smacking force, raw peak, speed)
        self.ripple_onset = False
        self.muscles.reset()
        for g in self.grips:
            g.reset()

    def hold_action(self) -> np.ndarray:
        """The action that keeps every current target where it is (inverse of set_action)."""
        a = np.zeros(N_ACTIONS)
        off = self.targets_local - self.t_center - self.target_offset
        off[:, 1] *= self.mirror_y
        a[A_TARGETS] = np.where(off >= 0, off / self.t_pos, off / self.t_neg).ravel()
        a[A_EFFORT] = 2.0 * self.effort - 1.0
        a[A_GRIP] = 2.0 * self.grip_cmd - 1.0
        a[A_TWIST] = self.twist / TWIST_RANGE
        a[A_GAZE] = self.gaze / GAZE_RANGE
        for i, (side, s) in enumerate(SIDES):
            y, p, r = self.foot_rot[i]
            y -= self.foot_yaw_offset[i]
            a[A_FOOT[i]] = np.array([s * y, p, s * r]) / FOOT_RANGE
        a[A_PELVIS] = (self.pelvis_pitch - self.pelvis_pitch_offset) / PELVIS_PITCH_RANGE
        a[A_GAZE.start + 1] -= self.gaze_pitch_offset / GAZE_RANGE[1]
        a[A_GAIT] = self.gait_cmd
        a[A_HEIGHT] = height_action(self.height_cmd, self.height_base)
        a = np.clip(a, -1.0, 1.0)
        a[A_GAIT.start] = self.gait_cmd[0]
        return a

    def set_action(self, a: np.ndarray, dt: float | None = None, d: mujoco.MjData | None = None):
        """Decode a policy action. With `dt`, targets slew toward the command at
        TARGET_SPEED / ANGLE_SPEED; without, they jump (used on reset). With `d`
        too, the walk command first steps the gait generator, which sets
        target_offset / foot_yaw_offset / tau_ff for this step. A short action
        (from a policy saved before the walk command) is padded with zeros."""
        a = np.asarray(a, dtype=float)
        if a.shape[0] < N_ACTIONS:
            a = np.concatenate([a, np.zeros(N_ACTIONS - a.shape[0])])
        fwd = float(clamp(a[A_GAIT.start], -1.0, self.gait.p.c_top))   # (the forward command's speed range)
        a = clip(a, -1.0, 1.0)
        a[A_GAIT.start] = fwd
        self.action = a
        self.gait_cmd = a[A_GAIT].copy()
        self.height_cmd = height_of(a[A_HEIGHT], self.height_base)
        if d is not None and dt is not None:     # the gait's inputs: the walk command, the hip height
            self._ctrl_dt = dt
            self.gait.step(self, d, dt, np.append(self.gait_cmd, self.height_cmd))
        t = a[A_TARGETS].reshape(5, 3)
        off = np.where(t >= 0, t * self.t_pos, t * self.t_neg)
        off[:, 1] *= self.mirror_y      # +y means "outward" for both sides
        new_t = self.t_center + off + self.target_offset
        foot_rot = np.zeros((2, 3))
        for i, (side, s) in enumerate(SIDES):
            r = a[A_FOOT[i]] * FOOT_RANGE
            foot_rot[i] = (s * r[0] + self.foot_yaw_offset[i], r[1] + self.foot_pitch_offset[i], s * r[2])   # yaw/roll mirrored: + = toes out
        twist, gaze, pitch = a[A_TWIST] * TWIST_RANGE, a[A_GAZE] * GAZE_RANGE, a[A_PELVIS] * PELVIS_PITCH_RANGE
        gaze = gaze + np.array([0.0, self.gaze_pitch_offset])
        pitch = pitch + self.pelvis_pitch_offset
        self.targets_cmd = new_t.copy()          # (asked, before the slew: the jitter cost reads it)
        self.foot_rot_cmd = foot_rot.copy()
        self.gaze_cmd = np.array(gaze, dtype=float)
        if self.hb is not None:                  # sumo/human.py's schedule: its filter and slews
            new_t, foot_rot, twist, gaze, pitch = self._human_targets(new_t, foot_rot, twist, gaze, pitch, dt)
        elif TARGET_FIR:                           # (_tf1, _tf2: the last two asked targets)
            if dt is not None:
                x1, x2 = self._tf1, self._tf2
                f = 0.5 * (new_t + x1) if TARGET_FIR == 2 else 0.25 * (new_t + 2.0 * x1 + x2)
                self._tf1, self._tf2 = new_t.copy(), x1
                new_t = np.where(LIMB_ROWS, f, new_t)
            else:
                self._tf1, self._tf2 = new_t.copy(), new_t.copy()
        elif TARGET_FILTER > 0.0:
            if dt is None:
                self._tf1, self._tf2 = new_t.copy(), new_t.copy()
            else:
                fc = TARGET_FILTER
                if TARGET_FILTER_RAMP:
                    fc = TARGET_FILTER_RAMP[0] + OPEN_K * (TARGET_FILTER_RAMP[1] - TARGET_FILTER_RAMP[0])
                al = 1.0 - np.exp(-2.0 * np.pi * fc * dt)
                self._tf1 = self._tf1 + al * (new_t - self._tf1)
                self._tf2 = self._tf2 + al * (self._tf1 - self._tf2)
                new_t = np.where(LIMB_ROWS, self._tf2, new_t)
        if dt is not None and self.hb is None:
            step = new_t - self.targets_local
            n = np.linalg.norm(step, axis=1, keepdims=True)
            jog = self.gait.jog
            lim = (TARGET_SPEED + RUN_FOOT_SPEED * jog * FEET_MASK) if jog > 0.0 else TARGET_SPEED
            if OPEN_LIMITS:
                lim = np.maximum(lim, TARGET_SPEED + OPEN_K * (OPEN_TARGET_SPEED - TARGET_SPEED))
            if (TARGET_FILTER > 0.0 and not TARGET_FILTER_RAMP) or TARGET_FIR:
                lim = np.maximum(lim, OPEN_TARGET_SPEED)
            lim = lim * dt
            lim = lim[:, None]
            new_t = self.targets_local + step * np.minimum(1.0, lim / np.maximum(n, 1e-9))
            da = ANGLE_SPEED * dt
            df = (ANGLE_SPEED + RUN_FOOT_ANGLE_SPEED * (max(jog, OPEN_K) if OPEN_ANGLE else jog)) * dt
            foot_rot = self.foot_rot + clip(foot_rot - self.foot_rot, -df, df)
            twist = self.twist + clamp(twist - self.twist, -da, da)
            gaze = self.gaze + clip(gaze - self.gaze, -da, da)
            pitch = self.pelvis_pitch + clamp(pitch - self.pelvis_pitch, -da, da)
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

    def reach_ghosts(self, d) -> tuple[np.ndarray, np.ndarray]:
        """Where the hands, feet and head are asked to be this step (targets_cmd, foot_rot_cmd,
        gaze_cmd: the policy's action plus the gait's offsets, before the slew limit), as each
        one's geom would sit there: (centres (5, 3) world: hand_l, hand_r, foot_l, foot_r, head;
        the feet bodies' and the head body's quaternions (3, 4) world, MuJoCo wxyz: foot_l,
        foot_r, head, the head's +x the asked gaze). For the replay's reach ghosts."""
        if not hasattr(self, "_reach_geom_off"):
            m, p = self.m, self.p
            # each foot's sole box centre from its site, in the foot body's frame (the hands'
            # site is their sphere's centre)
            self._reach_geom_off = np.array([m.geom_pos[m.geom(p + f"foot_{s}").id] - m.site_pos[self.site[f"foot_{s}"]]
                                             for s, _ in SIDES])
        o, Rh, _ = self.heading(d)
        at = o + self.targets_cmd[:5] @ Rh.T     # (the head's site is its sphere's centre)
        quats = np.zeros((3, 4))
        for i in range(2):
            fy, fp, fr = self.foot_rot_cmd[i]
            R = Rh @ rotz(fy) @ roty(-fp) @ rotx(fr)
            at[2 + i] = at[2 + i] + R @ self._reach_geom_off[i]
            mujoco.mju_mat2Quat(quats[i], R.ravel())
        R = Rh @ rotz(self.gaze_cmd[0]) @ roty(-self.gaze_cmd[1])     # (as plan()'s head target)
        mujoco.mju_mat2Quat(quats[2], R.ravel())
        return at, quats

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
        for _ in range(IK_ITERS):
            ik.qpos[self.qadr] = q[:-1]
            mujoco.mj_kinematics(m, ik)
            mujoco.mj_comPos(m, ik)          # jacobians need cdof / subtree_com
            for k, sid in enumerate(sites):
                mujoco.mj_jacSite(m, ik, self._jac_buf[k], None, sid)
            for k, bid in enumerate(bodies):
                mujoco.mj_jacBody(m, ik, None, self._jac_buf[5 + k], bid)
            J = self._jac_flat[self._ik_take]                                # (8, 3, 4)
            err = np.empty((8, 3))
            err[:5] = self.targets_local - ik.site_xpos[sites]
            err[5:] = orientation_error(ik.xmat[bodies].reshape(3, 3, 3), R_des)
            JT = np.swapaxes(J, 1, 2)
            x = np.linalg.solve(J @ JT + self._eye_lam, err[..., None])
            # (np.minimum / np.maximum: what np.clip computes, without its dispatch cost)
            q[self._ik_loc] += np.minimum(np.maximum((JT @ x)[..., 0], -self.ik_step), self.ik_step)
            q[-1] = 0.0
            qj = q[:-1]
            np.minimum(np.maximum(qj, self.q_lo, out=qj), self.q_hi, out=qj)
        self.q_des = q[:-1].copy()

    def set_human(self, hb):
        """Run on sumo/human.py's HumanBody `hb` (None: the body as built): its filter, slews,
        IK step, PD gains and velocity target here, its muscle values in MuscleModel.set_human,
        the PD's stiffness following the peaks."""
        self.hb = hb
        self.ik_step = IK_MAX_STEP if hb is None else hb.ik_step
        self.muscles.set_human(hb)
        mu = self.muscles
        self.kp_full = self.base_kp_full * (mu.peak.max(axis=0) / mu.base_peak.max(axis=0))

    def _human_targets(self, new_t, foot_rot, twist, gaze, pitch, dt):
        """set_action's filter and slews under the schedule (self.hb): the hands' and feet's
        targets through two poles at hb.filter_hz, the head's and the angles' at hb.aux_hz
        (None: unfiltered), then the slews at hb.target_speed (the feet's opened further by the
        jog, as always) and hb.angle_speed."""
        hb = self.hb
        ang = np.concatenate([np.ravel(foot_rot), [twist], np.ravel(gaze), [pitch]])
        if dt is None or self._af1 is None:
            self._af1, self._af2 = ang.copy(), ang.copy()
        if dt is None:
            self._tf1, self._tf2 = new_t.copy(), new_t.copy()
            self._hf1 = self._hf2 = None
            return new_t, foot_rot, twist, gaze, pitch
        al = 1.0 - np.exp(-2.0 * np.pi * hb.filter_hz * dt)
        self._tf1 = self._tf1 + al * (new_t - self._tf1)
        self._tf2 = self._tf2 + al * (self._tf1 - self._tf2)
        if hb.aux_hz is None:
            new_t = np.where(LIMB_ROWS, self._tf2, new_t)
            self._af1, self._af2 = ang.copy(), ang.copy()
        else:
            ax = 1.0 - np.exp(-2.0 * np.pi * hb.aux_hz * dt)
            if self._hf1 is None:
                self._hf1, self._hf2 = new_t[4].copy(), new_t[4].copy()
            self._hf1 = self._hf1 + ax * (new_t[4] - self._hf1)
            self._hf2 = self._hf2 + ax * (self._hf1 - self._hf2)
            new_t = np.where(LIMB_ROWS, self._tf2, new_t)
            new_t[4] = self._hf2
            self._af1 = self._af1 + ax * (ang - self._af1)
            self._af2 = self._af2 + ax * (self._af1 - self._af2)
            ang = self._af2
            foot_rot = ang[:6].reshape(2, 3)
            twist, gaze, pitch = float(ang[6]), ang[7:9].copy(), float(ang[9])
        step = new_t - self.targets_local
        n = np.linalg.norm(step, axis=1, keepdims=True)
        jog = self.gait.jog
        lim = np.maximum(hb.target_speed, TARGET_SPEED + RUN_FOOT_SPEED * jog * FEET_MASK) * dt
        new_t = self.targets_local + step * np.minimum(1.0, lim[:, None] / np.maximum(n, 1e-9))
        da = hb.angle_speed * dt
        df = (hb.angle_speed + RUN_FOOT_ANGLE_SPEED * jog) * dt
        foot_rot = self.foot_rot + clip(foot_rot - self.foot_rot, -df, df)
        twist = self.twist + clamp(twist - self.twist, -da, da)
        gaze = self.gaze + clip(gaze - self.gaze, -da, da)
        pitch = self.pelvis_pitch + clamp(pitch - self.pelvis_pitch, -da, da)
        return new_t, foot_rot, twist, gaze, pitch

    def compute_torque(self, d: mujoco.MjData) -> np.ndarray:
        """Desired joint torques: joint PD + feed-forward, with stiffness and force
        both scaled by effort (the muscle model then applies its own limits).
        Gains and limits come from begin_step (they hold for the control step)."""
        q = d.qpos[self.qadr]
        qd = d.qvel[self.dadr]
        tau = self._kp * (self.q_des - q) - self._kd * qd
        if self.qd_des is not None:
            tau += self._kd * self.qd_des
        if REFLEX is not None and self._rx_buf is not None:
            tau += self._reflex_torque(qd)
        tau += d.qfrc_bias[self.dadr]            # gravity/coriolis internal model
        tau += self.tau_ff
        if self.muscles._sat is not None:
            _sat_count(self.muscles._sat, tau, self._tau_hi, self._tau_lo, self._drive, self.muscles._conc)
        return np.minimum(np.maximum(tau, self._tau_lo), self._tau_hi)

    def begin_step(self, d: mujoco.MjData):
        """Once per control step: IK for the new targets, refresh muscle limits,
        and the PD gains and force limits compute_torque uses on every physics
        step until the next one (effort and muscle capacity are per control step)."""
        if self.hb is not None:                  # (sumo/human.py: the velocity target's share outside the jog)
            jog = max(self.gait.jog, self.hb.vel_share)
        else:
            jog = max(self.gait.jog, OPEN_PD_K if PD_SCHEDULED else OPEN_K) if OPEN_PD else self.gait.jog
        q_prev = self.q_des if jog > 0.0 and self._ctrl_dt > 0.0 and RUN_PD_FF else None
        q_before = self.q_des.copy() if (REFLEX is not None or SPINAL is not None) else None
        self.plan(d)
        self.qd_des = RUN_PD_FF * jog * (self.q_des - q_prev) / self._ctrl_dt if q_prev is not None else None
        if REFLEX is not None:
            self._reflex_begin(d, q_before)
        self.muscles.begin_step(d.qpos[self.qadr], d.qvel[self.dadr])
        effort = self.effort[self.joint_effort_src]
        ef, kdr = (EFFORT_FLOOR, KD_RATIO) if self.hb is None else (self.hb.effort_floor, self.hb.kd_ratio)
        self._kp = self.kp_full * (ef + (1.0 - ef) * effort)
        self._kd = kdr * self._kp
        drive = DRIVE_FLOOR + (1.0 - DRIVE_FLOOR) * effort
        self._drive = drive
        cap = self.muscles._cap
        self._tau_lo, self._tau_hi = -cap[1] * drive, cap[0] * drive
        if SPINAL is not None and getattr(self, "_sp_on", False):
            self._spinal_begin(d, q_before)

    def _spinal_begin(self, d, q_before):
        """SPINAL: this control step's damping b (onto the model's joint damping, over the episode's
        base) and the intended velocity's low-pass."""
        if not hasattr(self, "_sp_mask"):
            from . import config
            sets = {"spine": config.SPINE, "neck": config.NECK, "arms": config.ARM, "legs": config.LEG}
            want = SPINAL["groups"].split("+")
            names = {sp.name for w in want if w != "all" for sp in sets[w]}
            self._sp_mask = np.array([1.0 if "all" in want or sp.name in names else 0.0 for sp in self.specs])
        if getattr(self, "_sp_base", None) is None:
            self._sp_base = self.m.dof_damping[self.dadr].copy()
        self._sp_b = SPINAL["c"] * self._kp * self._sp_mask
        self.m.dof_damping[self.dadr] = self._sp_base + self._sp_b
        if SPINAL["ref"] != "intent":            # (hp: v_ref follows the joint in actuate; rest: zero)
            if self._sp_vref is None:
                self._sp_vref = d.qvel[self.dadr].copy() if SPINAL["ref"] == "hp" else np.zeros(len(self.specs))
            return
        v = np.zeros(len(self.specs))
        if SPINAL["f"] > 0 and self._ctrl_dt > 0 and q_before is not None and self._sp_vref is not None:
            v = (self.q_des - q_before) / self._ctrl_dt
        if self._sp_vref is None or SPINAL["f"] <= 0:
            self._sp_vref = np.zeros(len(self.specs))
        else:
            a = 1.0 - np.exp(-2 * np.pi * SPINAL["f"] * self._ctrl_dt)
            self._sp_vref = self._sp_vref + a * (v - self._sp_vref)
        self._sp_b = SPINAL["c"] * self._kp * self._sp_mask
        self.m.dof_damping[self.dadr] = self._sp_base + self._sp_b

    def _reflex_begin(self, d, q_before):
        """REFLEX: the intended velocity's low-pass for this control step, the joint mask."""
        if not hasattr(self, "_rx_mask"):
            g = REFLEX["groups"]
            want = set(g.split("+"))
            spine = {s.name for s in __import__("sumo.config", fromlist=["SPINE"]).SPINE}
            neck = {s.name for s in __import__("sumo.config", fromlist=["NECK"]).NECK}
            arm = {s.name for s in __import__("sumo.config", fromlist=["ARM"]).ARM}
            leg = {s.name for s in __import__("sumo.config", fromlist=["LEG"]).LEG}
            sets = {"spine": spine, "neck": neck, "arms": arm, "legs": leg}
            self._rx_mask = np.array([1.0 if g == "all" or any(sp.name in sets[w] for w in want) else 0.0
                                      for sp in self.specs])
        v = np.zeros(len(self.specs))
        if REFLEX["f"] > 0 and self._ctrl_dt > 0 and self._rx_vref is not None:
            v = (self.q_des - q_before) / self._ctrl_dt
        if self._rx_vref is None or REFLEX["f"] <= 0:
            self._rx_vref = np.zeros(len(self.specs))
        else:
            a = 1.0 - np.exp(-2 * np.pi * REFLEX["f"] * self._ctrl_dt)
            self._rx_vref = self._rx_vref + a * (v - self._rx_vref)
        n = max(1, int(round(REFLEX["delay"] / self.m.opt.timestep)))
        if self._rx_buf is None or len(self._rx_buf) != n:
            self._rx_buf = np.tile(d.qvel[self.dadr], (n, 1))
            self._rx_i = 0
        self._rx_b = REFLEX["b"] * self._kp_reflex_base(d) * self._rx_mask

    def _kp_reflex_base(self, d):
        effort = self.effort[self.joint_effort_src]
        ef = EFFORT_FLOOR if self.hb is None else self.hb.effort_floor
        return self.kp_full * (ef + (1.0 - ef) * effort)

    def _reflex_torque(self, qd):
        buf = self._rx_buf
        old = buf[self._rx_i].copy()                 # qd from `delay` ago
        buf[self._rx_i] = qd
        self._rx_i = (self._rx_i + 1) % len(buf)
        return self._rx_b * (self._rx_vref - old)

    def actuate(self, d: mujoco.MjData, dt: float):
        """Every physics step: PD toward q_des, limited by the muscles."""
        d.ctrl[self.act] = self.muscles.torque(self.compute_torque(d), dt)
        if self._sp_b is not None:
            if SPINAL["ref"] == "hp":                # the joint's own speed through the low-pass
                a = 1.0 - np.exp(-2 * np.pi * SPINAL["f"] * dt)
                self._sp_vref += a * (d.qvel[self.dadr] - self._sp_vref)
            d.qfrc_applied[self.dadr] += self._sp_b * self._sp_vref

    def end_step(self, dt: float):
        self.muscles.end_step(dt, self.grip_cmd)

    # ------------------------------------------------------------------
    def update_grips(self, d: mujoco.MjData, touching: list[set[int]],
                     grippable: dict[int, tuple[int, float, float, float]], dt: float):
        """Latch / hold / slip / release each hand. `touching[h]` = geoms hand h touches,
        `grippable` maps geom -> (body, max holding force at grip=1, that material's
        force before the holder's grip_resist, reach: GripConfig.reach_*).

        Applies forces into d.qfrc_applied (caller zeroes it each physics step).
        """
        cfg = self.cfg.grip
        if not grippable and not (self.grips[0].active or self.grips[1].active):
            self._grip_fatigue(dt)      # nothing to hold, but a clenched fist still tires
            return
        body_f = self.muscles.body_factor()
        allow = self.grip_allow
        allow_bodies = None if allow is None else {grippable[x][0] for x in allow if x in grippable}
        snap = self.grip_snap
        if snap is not None and (snap[2] <= 0.0 or (allow is not None and not (snap[0] & allow))):
            snap = None
        if snap is not None:
            touching = [set(t) for t in touching]
        for h, g in enumerate(self.grips):
            cmd = self.grip_cmd[h]
            g.cooldown = max(0.0, g.cooldown - dt)
            hand_body = self.b["forearm_l" if h == 0 else "forearm_r"]
            p_h = d.site_xpos[self.site[EFFECTORS[h]]]
            if (snap is not None and cmd > cfg.engage_threshold and g.body != snap[1]
                    and (g.active or g.cooldown <= 0.0)
                    and self._hand_off(d, h, snap[1], snap[2]) <= snap[2]):
                was_on = bool(touching[h] & snap[0])
                touching[h] |= snap[0]           # sticky: as if touching it
                if g.active:                     # a hold on something else moves there
                    g.body = -1
                    g.force[:] = 0.0
                    g.ended = "moved"
                    was_on = False
                snapping = not was_on
            else:
                snapping = False
            if not g.active:
                g.force[:] = 0.0
                if cmd > cfg.engage_threshold and g.cooldown <= 0.0:
                    # prefer the strongest hold among the things this hand touches
                    options = [grippable[x] for x in touching[h] if x in grippable and (allow is None or x in allow)]
                    if options:
                        g.body, g.max_force, base, g.reach = max(options, key=lambda o: o[1])
                        g.k = base * self.body.strength_scale / 1.5 / g.reach
                        g.c = cfg.damping_per_sqrt_k * float(np.sqrt(g.k))
                        R = d.xmat[g.body].reshape(3, 3)
                        g.local = R.T @ (p_h - d.xpos[g.body])
                        g.lift = self._skin(d, g.body, p_h)[0]
                        g.prev_stretch = None
                        g.snapped = snapping and snap is not None and g.body == snap[1]
            elif cmd < cfg.release_threshold or (allow_bodies is not None and g.body not in allow_bodies):
                g.ended = "release" if cmd < cfg.release_threshold else "refused"
                g.body = -1
                g.force[:] = 0.0
            if not g.active:
                g.sticky, g.snapped = 0, False
            if g.active:
                R = d.xmat[g.body].reshape(3, 3)
                p_a = d.xpos[g.body] + R @ g.local
                stretch = p_a - p_h
                dist = float(np.linalg.norm(stretch))
                # (a hold on the sticky target tears only the snap's radius further out)
                extra = snap[2] if snap is not None and snap[3] and g.body == snap[1] else 0.0
                off = g.reach + cfg.off_margin + extra
                hoff = None if dist > cfg.break_distance + extra else self._hand_off(d, h, g.body, off)
                if hoff is None or hoff > off:
                    g.body, g.cooldown = -1, cfg.regrip_delay
                    g.force[:] = 0.0
                    g.ended = "break"
                    g.sticky, g.snapped = 0, False
                else:
                    g.sticky = 0 if extra <= 0.0 else (
                        2 if dist > cfg.break_distance or hoff > off - extra else 1 if g.snapped else 0)
                    rate = np.zeros(3) if g.prev_stretch is None else (stretch - g.prev_stretch) / dt
                    g.prev_stretch = stretch.copy()
                    F = g.k * stretch + g.c * rate
                    cap = cmd * g.max_force * self.body.strength_scale / 1.5 * self.mods.grip_strength * \
                        self.grip_scale * (0.35 + 0.65 * g.stamina) * body_f
                    fn = float(np.linalg.norm(F))
                    if fn > cap:
                        # slip: anchor slides toward the hand so the spring sits at the cap
                        F *= cap / fn
                        if dist > 1e-6:
                            new_a = self._keep_lift(d, g, p_h + stretch * min(1.0, cap / max(g.k * dist, 1e-6)))
                            g.slid += float(np.linalg.norm(new_a - p_a))
                            g.local = R.T @ (new_a - d.xpos[g.body])
                    g.force[:] = F
                    g.pull[:] = p_h - (d.xpos[g.body] + R @ g.local)
                    mujoco.mj_applyFT(self.m, d, F, np.zeros(3), p_h, hand_body, d.qfrc_applied)
                    mujoco.mj_applyFT(self.m, d, -F, np.zeros(3), p_a, g.body, d.qfrc_applied)
        self._grip_fatigue(dt)

    def _body_geoms(self, body: int) -> np.ndarray:
        cache = self.__dict__.setdefault("_body_geom_cache", {})
        if body not in cache:
            cache[body] = np.flatnonzero(self.m.geom_bodyid == body)
        return cache[body]

    def _hand_off(self, d: mujoco.MjData, h: int, body: int, limit: float) -> float:
        """How far (m) hand h's collider is from the nearest collider of `body`
        (0 or less while touching; capped just past `limit`)."""
        cap = limit + 0.01
        hand = int(self.hand_geoms[h])
        return min((mujoco.mj_geomDistance(self.m, d, hand, int(g), cap, None) for g in self._body_geoms(body)),
                   default=cap)

    def _skin(self, d: mujoco.MjData, body: int, p: np.ndarray) -> tuple[float, np.ndarray]:
        """Signed distance (m, + outside) from point `p` to the nearest collider
        surface of `body`, and the outward normal there. Spheres, capsules and
        boxes (all a wrestler's grippable colliders are)."""
        best, n_best = np.inf, np.array([0.0, 0.0, 1.0])
        for gi in self._body_geoms(body):
            t, size = self.m.geom_type[gi], self.m.geom_size[gi]
            c, R = d.geom_xpos[gi], d.geom_xmat[gi].reshape(3, 3)
            if t == mujoco.mjtGeom.mjGEOM_BOX:
                q = R.T @ (p - c)
                out = np.abs(q) - size
                if np.any(out > 0):
                    e = np.maximum(out, 0.0) * np.sign(q)
                    sd = float(np.linalg.norm(e))
                    n = R @ (e / max(sd, 1e-9))
                else:
                    a = int(np.argmax(out))
                    sd = float(out[a])
                    n = R[:, a] * (1.0 if q[a] >= 0 else -1.0)
            else:
                if t == mujoco.mjtGeom.mjGEOM_CAPSULE:
                    ax = R[:, 2]
                    c = c + ax * float(np.clip((p - c) @ ax, -size[1], size[1]))
                elif t != mujoco.mjtGeom.mjGEOM_SPHERE:
                    continue
                v = p - c
                r = float(np.linalg.norm(v))
                sd = r - float(size[0])
                n = v / r if r > 1e-9 else np.array([0.0, 0.0, 1.0])
            if sd < best:
                best, n_best = sd, n
        return best, n_best

    def _keep_lift(self, d: mujoco.MjData, g: Grip, a: np.ndarray) -> np.ndarray:
        """A slipped anchor `a` put back at the height above the held body's skin
        it was latched at: slipping slides it along the skin toward the hand, and
        never lifts it off into the air (or sinks it in)."""
        sd, n = self._skin(d, g.body, a)
        return a if not np.isfinite(sd) else a - n * (sd - g.lift)

    def _grip_fatigue(self, dt: float):
        """Grip stamina: the joints' fast-fatigue law, on the held force's share of
        the hold's max, or a fraction of the squeeze command if that is more."""
        sc, empty = self.muscles.cfg, self.cfg.grip.empty_squeeze
        for h, g in enumerate(self.grips):
            held = min(1.0, float(np.linalg.norm(g.force)) / g.max_force) if g.active and g.max_force > 0 else 0.0
            e = max(held, empty * float(clamp(self.grip_cmd[h], 0.0, 1.0)))
            g.stamina = float(clamp(g.stamina + dt * (sc.joint_recover * (1 - g.stamina) * (1 - e)
                                                         - sc.joint_iso_drain * 1.5 * e * e), 0.0, 1.0))

    # ------------------------------------------------------------------ impacts
    def take_contact_forces(self, region_force: np.ndarray, dt: float, region_speed: np.ndarray | None = None):
        """Feed this physics step's external contact force per region (head, torso,
        limbs), and the fastest closing speed of a contact on each. Spikes above a
        slow running average are impact events. Each one's size is its smacking
        force (HitConfig.smack: peak x min(1, closing speed / smack_speed)): the rigid
        colliders give big force spikes for any touch, where flesh's peak grows with
        the speed it meets at, so leans and brushes come to little. It drains body
        stamina once, when it ends."""
        hc = self.hit_cfg
        spike = region_force - self.hit_baseline
        self.hit_baseline += (region_force - self.hit_baseline) * min(1.0, dt / hc.baseline_tau)
        # closing speed, held briefly: the contact slows them as the force builds
        self.hit_approach *= np.exp(-dt / hc.smack_hold)
        if region_speed is not None:
            np.maximum(self.hit_approach, region_speed, out=self.hit_approach)
        self.impact_onset = False
        for r in range(3):
            if spike[r] > hc.bruise_force:
                self.impact_onset |= self.hit_peak[r] == 0.0
                self.hit_peak[r] = max(self.hit_peak[r], spike[r])
                self.hit_speed[r] = max(self.hit_speed[r], self.hit_approach[r])
            elif self.hit_peak[r] > 0.0:      # event over: apply it
                region = ("head", "torso", "limb")[r]
                smack = hc.smack(self.hit_peak[r], self.hit_speed[r])
                full = (hc.full_drain_head, hc.full_drain_torso, hc.full_drain_limb)[r]
                drain = min(1.0, max(0.0, smack - hc.bruise_force) / (full - hc.bruise_force)
                            / (self.mods.stamina_capacity * self.mods.pain_tolerance))
                self.muscles.body_stamina = max(0.0, self.muscles.body_stamina - drain)
                self.hits.append((region, float(smack), float(drain)))
                self.hit_detail.append((float(self.hit_peak[r]), float(self.hit_speed[r])))
                self.hit_peak[r] = 0.0
                self.hit_speed[r] = 0.0
        self.ripple_onset = False
        for r in range(3):
            if spike[r] > hc.ripple_force:
                self.ripple_onset |= self.rip_peak[r] == 0.0
                self.rip_peak[r] = max(self.rip_peak[r], spike[r])
                self.rip_speed[r] = max(self.rip_speed[r], self.hit_approach[r])
            elif self.rip_peak[r] > 0.0:
                smack = self.rip_peak[r] * min(1.0, self.rip_speed[r] / hc.smack_speed)
                self.ripples.append((("head", "torso", "limb")[r], float(smack),
                                     float(self.rip_peak[r]), float(self.rip_speed[r])))
                self.rip_peak[r] = 0.0
                self.rip_speed[r] = 0.0

    def bruise_size(self, region: str, peak: float) -> float:
        """How big a bruise an impact of `peak` N (smacking force) on `region` leaves, 0..1: 0 at
        bruise_force (the smallest that bruises), 1 at the region's full-drain
        force (this wrestler's toughness included). The viewer draws it from
        about a nipple to about a fist (godot_viewer/wounds.gd)."""
        hc = self.hit_cfg
        full = {"head": hc.full_drain_head, "torso": hc.full_drain_torso, "limb": hc.full_drain_limb}[region]
        return float(clamp((peak - hc.bruise_force) / (full - hc.bruise_force), 0.0, 1.0))

    def release_grips(self):
        for g in self.grips:
            g.body = -1
            g.force[:] = 0.0

    # ------------------------------------------------------------------
    def set_pose(self, d: mujoco.MjData, joint_angles: dict[str, float] | None = None,
                 xy=(0.0, 0.0), yaw: float = 0.0, pitch: float = 0.0, noise: float = 0.0, rng=None,
                 quat=None):
        """Place the wrestler at (xy, yaw) with given joint angles and pelvis pitch,
        resting on the floor, and point all controller targets at that pose. `quat`
        (w, x, y, z) sets the pelvis's whole orientation instead of yaw and pitch
        (the controller's pelvis pitch is still `pitch`): recover's leaned starts."""
        q = self.q_nom.copy()
        for n, v in (joint_angles or {}).items():
            q[self.joint_names.index(n)] = v
        if noise and rng is not None:
            q += rng.uniform(-noise, noise, size=q.shape)
        d.qpos[self.qadr] = np.clip(q, self.q_lo, self.q_hi)
        r = self.root_q
        d.qpos[r:r + 3] = (xy[0], xy[1], 2.0)
        qy = np.array([np.cos(yaw / 2), 0, 0, np.sin(yaw / 2)])
        qp = np.array([np.cos(pitch / 2), 0, np.sin(pitch / 2), 0])
        if quat is None:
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
        self.targets_cmd = self.targets_local.copy()
        self._tf1, self._tf2 = self.targets_local.copy(), self.targets_local.copy()
        self._af1 = self._af2 = self._hf1 = self._hf2 = None   # (the angles' and head's filter, sumo/human.py)
        self.q_des = d.qpos[self.qadr].copy()
        self.qd_des = None
        self.pelvis_pitch = float(pitch)
        self.twist = float(self.q_des[self.twist_i])
        # orientations as yaw/pitch/roll in the heading frame (R = Rz(y) Ry(-p) Rx(r))
        for i, (side, _) in enumerate(SIDES):
            R = Rh.T @ d.xmat[self.b[f"foot_{side}"]].reshape(3, 3)
            self.foot_rot[i] = (np.arctan2(R[1, 0], R[0, 0]), np.arcsin(np.clip(R[2, 0], -1, 1)),
                                np.arctan2(R[2, 1], R[2, 2]))
        self.foot_rot_cmd = self.foot_rot.copy()
        R = Rh.T @ d.xmat[self.b["head"]].reshape(3, 3)
        self.gaze = np.array([np.arctan2(R[1, 0], R[0, 0]), np.arcsin(np.clip(R[2, 0], -1, 1))])
        self.gaze_cmd = self.gaze.copy()


def geom_low(m, d, g) -> float:
    """Lowest world z of a box / capsule / sphere geom."""
    R = d.geom_xmat[g].reshape(3, 3)
    z, size, t = d.geom_xpos[g][2], m.geom_size[g], m.geom_type[g]
    if t == mujoco.mjtGeom.mjGEOM_BOX:
        return float(z - np.abs(R[2, :]) @ size)
    if t == mujoco.mjtGeom.mjGEOM_CAPSULE:
        return float(z - abs(R[2, 2]) * size[1] - size[0])
    return float(z - size[0])
