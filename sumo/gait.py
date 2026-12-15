"""A programmatic footstep cycle the feet can follow, and a few balance helpers.

The policy (or the walk lab, scripts/walk_lab.py) asks for a walk with numbers in
[-1, 1]: forward / backward, left / right and turn, and for a hip height (x neutral
standing; the lab's height slider, the action's A_HEIGHT). `Gait` turns them into
an offset for each foot target (heading frame, relative to the hips), which
`Wrestler.target_offset` adds on top of whatever the action asks for. It never
replaces the action's own foot targets, so a policy can still correct, brace or
override any footstep.

The hip height moves toward the asked-for one at HEIGHT_RATE; the shared crouch
posture for it (sumo/posture.py table_posture) goes into the offsets (effector
targets, foot pitch) and into Wrestler.pelvis_pitch_offset / gaze_pitch_offset,
and its trunk lean is what the upright helper holds. Lab and policy share it.

Shape of one stride (period T, two footsteps; left foot's phase u = clock, right's
half a stride later):

    swing   u in [0, swing):   foot lifts (h sin), travels -S/2 -> +S/2 along a cycloid
    stance  u in [swing, 1):   foot flat, slides +S/2 -> -S/2 under the hips at -v

S = v * T * (1 - swing) is the stride *vector*, so the generator is linear in the
commanded velocity: half forward plus half right is the true diagonal. Feet lift
only while walking (h grows with |command|), so a zero command stands still.

While walking the hips drop by `crouch` (straight legs lock the IK's knee) and
sway over the standing foot. Lateral footsteps squeeze the stance every other footstep
(the trailing foot closes in); both feet are pushed outward by just enough that
they never come closer than `min_width`, nor than the thighs need, nor cross.

Balance helpers (each switchable, so the lab can show how far the plain cycle
gets on its own; see `GaitParams` and README "Walk lab"):

  * support: each standing leg gets the hip/knee torque that carries its share
    of body weight (-J^T F, into `Wrestler.tau_ff`);
  * torso: a PD torque levelling the pelvis, through the standing hips;
  * level_swing: swing feet aimed through the pelvis' actual tilt;
  * place (Raibert): the swing foot lands further along by gain x (body velocity
    - commanded velocity), latched at touchdown and unwound over the stance;
  * stance: standing feet slide with the velocity error, pushing the hips back;
  * upright: the head target leans against the chest's tilt.

Sizes are for a 1.80 m body and scale with height (`Wrestler.k`). The tuned
values live in data/gait_params.json (scripts/tune_gait.py); GaitParams.load()
reads them.
"""
from __future__ import annotations

import copy
import json
import os
from dataclasses import dataclass, field, fields

import mujoco
import numpy as np

from . import limb_shape
from .body import pelvis_height
from .mathutil import clamp, clip, norm
from .posture import table_chest, table_posture

HEIGHT_RATE = 0.3       # /s (x standing height): how fast the hip height follows the one asked for
PARAMS_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "gait_params.json")

LEG_JOINTS = ("hip_flex", "hip_abd", "hip_rot", "knee")   # not the ankles: the sole spreads that load
FOOT_L, FOOT_R, HEAD = 2, 3, 4      # effector rows in Wrestler.targets_local
# params the forward and backward walks each have their own of (*_fwd, *_back)
DIR_PARAMS = ("period", "swing", "lift", "crouch", "sway", "place_gain", "stance_kv")
# params the crouched walk has its own of (*_low), blended in by how far the hips
# are below standing (Gait.height); lean_low is extra, on top of the rest
LOW_PARAMS = ("period", "swing", "lift", "crouch", "foot_x", "width", "sway", "place_gain", "stance_kv", "torso_kp", "upright_kp",
              "ankle_kp")
# params the jog past the walk's top speed has its own of (*_jog), blended in by stride speed (Gait.step)
JOG_PARAMS = ("period", "swing", "lift", "crouch", "sway", "place_gain", "stance_kv", "support_gain", "torso_kp")
# params the launch has its own of (*_launch), blended in by the launch share (Gait.step, GaitParams.launch_gap)
LAUNCH_PARAMS = ("period", "swing", "lift", "crouch")


@dataclass
class GaitParams:
    period: float = 0.8              # s per stride (two footsteps)
    swing: float = 0.4               # fraction of the stride each foot spends in the air
    v_fwd: float = 0.6               # m/s at command +1 forward (1.80 m body)
    v_back: float = 0.4              # m/s at command -1 (backward)
    v_lat: float = 0.35              # m/s at command +-1 sideways
    v_turn: float = 1.0              # rad/s at command +-1 turn (+ = left)
    dead_zone: float = 0.1           # |command| below this counts as zero (policy noise starts no walk)
    lift: float = 0.08               # m swing height at full command
    lift_full: float = 0.25          # |command| at which the lift reaches full height
    min_width: float = 0.20          # m between foot centres, never less (nor less than the thighs need)
    crouch: float = 0.0              # m both feet drawn up (hips lowered) while walking
    foot_x: float = 0.0              # m both feet shifted along the heading (+ = forward), i.e. the
                                     # hips the other way over them; 0 standing, see foot_x_low
    width: float = 0.0               # m each foot set out sideways beyond the neutral stance (1.80 m
                                     # body); 0 standing, see width_low (a crouch on a wider base)
    sway: float = 0.07               # m the hips shift over the stance foot (feet shifted the other way),
                                     # for a 0.14 m half-stance; scaled by each body's own
    sway_lead: float = 0.05          # stride fraction the sway runs ahead of mid-swing
    cmd_rate: float = 2.0            # /s: how fast the command itself may change
    # (tried: a foot landing late in its swing ending the swing, `touch_sync`: roughly neutral,
    # never on; removed 2026-11-24, in git before then)
    # the balance helpers scale with how engaged the generator is: 0 on a zero
    # command, so it changes nothing for a policy that doesn't use it. True keeps
    # them on at a standstill too.
    helpers_idle: bool = False
    # balance helpers
    place: bool = True
    place_gain: float = 0.12         # s: touchdown shift per m/s of velocity error (forward)
    place_gain_lat: float = 0.3      # s: the same sideways (~ 1/omega of the body as a pendulum)
    place_max: float = 0.25          # m
    # stance feedback: stance feet shift by gain x (body velocity error) and, while
    # standing, by gain x (centre of mass ahead of the feet); with the foot planted
    # that pushes the hips back toward balance (the ankle/hip strategy)
    stance: bool = True
    stance_kv: float = 0.10          # s
    stance_kp: float = 0.8
    stance_max: float = 0.12         # m
    level_swing: bool = True         # aim swing feet through the pelvis' actual tilt
    upright: bool = True
    upright_kp: float = 1.0          # head shift per (head height x tilt), so 1 = undo the tilt
    upright_kd: float = 0.15         # s
    upright_max: float = 0.25        # m
    # ankle: standing feet pitch (+ = toes up, so the ankle pulls the shin forward)
    # by ankle_kp x (feet ahead of the centre of mass, m), capped at ankle_max -- the
    # ankle strategy. Off (0) by default (the crouch's ankle_kp_low is tuned). (A constant
    # bias, `ankle_bias`, and a heel lift near the dorsiflexion limit, `heel_kp`, were never
    # tuned away from 0; removed 2026-11-24, in git before then)
    ankle_kp: float = 0.0            # rad per m
    ankle_max: float = 0.4           # rad
    # pelvis held level by the stance hips (SIMBICON's torso control): a PD torque
    # on the pelvis toward upright, delivered through each stance hip by its share
    torso: bool = True
    torso_kp: float = 1.5            # x (body weight x hip height) N m per rad
    torso_kd: float = 0.08           # s
    support: bool = True
    support_gain: float = 1.0        # x body weight carried by stance-leg feed-forward torque
    # walking forward and walking backward each have their own cadence and footstep
    # shape (DIR_PARAMS), blended in by how far the command points that way: 0
    # sideways or turning on the spot, 1 from +-lift_full on. NaN = the shared
    # value above, which strafing and turning use.
    period_fwd: float = float("nan")
    swing_fwd: float = float("nan")
    lift_fwd: float = float("nan")
    crouch_fwd: float = float("nan")
    sway_fwd: float = float("nan")
    place_gain_fwd: float = float("nan")
    stance_kv_fwd: float = float("nan")
    lean_fwd: float = 0.0            # rad of extra trunk lean the upright helper holds walking forward (+ = forward)
    period_back: float = float("nan")
    swing_back: float = float("nan")
    lift_back: float = float("nan")
    crouch_back: float = float("nan")
    sway_back: float = float("nan")
    place_gain_back: float = float("nan")
    stance_kv_back: float = float("nan")
    lean_back: float = 0.0           # rad of extra trunk lean the upright helper holds walking back (+ = forward)
    # walking crouched has its own (LOW_PARAMS), blended in by Gait.height, the
    # pelvis height x neutral standing (smoothed over height_tau): 0 from low_top
    # up, all of it from low_at down. Measured, not commanded, so it follows
    # whatever height the policy holds. NaN = the value above (no change).
    low_top: float = 0.88            # under the everyday walk's own dip (~0.90-0.92 walking forward)
    low_at: float = 0.7
    height_tau: float = 0.3          # s
    period_low: float = float("nan")
    swing_low: float = float("nan")
    lift_low: float = float("nan")
    crouch_low: float = float("nan")  # the walk's own hip drop, stacked on a crouch (0 = none)
    foot_x_low: float = float("nan")  # feet back (-) under the hips in a crouch, whose posture sets them ahead
    width_low: float = float("nan")   # each foot out (+) in a crouch: a wider base, hips lowered by the splay
    sway_low: float = float("nan")
    place_gain_low: float = float("nan")
    stance_kv_low: float = float("nan")
    torso_kp_low: float = float("nan")
    upright_kp_low: float = float("nan")
    ankle_kp_low: float = float("nan")
    lean_low: float = 0.0            # rad of extra forward trunk lean at low_at and below (+ = forward)
    # Past the walk: one speed command (docs/locomotion.md). The forward command goes on past
    # +1 up to c_top, each unit past 1 asking v_ext x sqrt(k) m/s more (a run's speed scales
    # with the Froude number, v^2 / g L, not with height as a walk's stride does): ~4.1 m/s at
    # c_top on the 1.80 m body, about what the 4.55 m ring allows. Below +1 nothing changes.
    c_top: float = 3.5
    v_ext: float = 1.4               # m/s per command unit past +1 (1.80 m body)
    # Past +1 the strides are sized for the body's own forward speed (smoothed over
    # stride_tau) plus at most stride_lead toward the asked one, not for the command: a
    # stride sized for 4 m/s at 0.5 m/s throws the feet out ahead and the body falls back
    # over them; feet placed a little short of the neutral point tip it forward into speed
    # (Raibert). Blended in over the first unit past +1.
    stride_lead: float = 1.0         # m/s
    stride_tau: float = 0.15         # s
    # ... and the walk's cadence and shape turn into a grounded jog's (JOG_PARAMS, `*_jog`)
    # as that stride speed goes from the walk's top (v_fwd x k) to v_jog x sqrt(k) (Froude
    # ~0.45 on the 1.80 m body, where people break into a run). Grounded: swing under 0.5,
    # never both feet up. Heavy runners weak for their weight run so (elephants' "Groucho
    # running": duty factor over 0.5, straighter legs, quick short footsteps); a flight
    # phase and the Mixamo clips' run shape fell within ~1-2 s on every body, scripted or
    # under a policy (docs/running.md), back when the run was a separate sprint action.
    # Faster than v_jog the stride lengthens at that cadence, and flight comes in by speed
    # (swing_fly, below).
    v_jog: float = 2.0               # m/s (1.80 m body)
    period_jog: float = 0.6
    swing_jog: float = 0.45
    lift_jog: float = 0.12
    crouch_jog: float = 0.05
    sway_jog: float = 0.04
    place_gain_jog: float = 0.1
    stance_kv_jog: float = 0.05
    support_gain_jog: float = 1.2
    torso_kp_jog: float = 1.5
    lean_jog: float = 0.12           # rad of extra forward trunk lean at the jog (+ = forward)
    # rad of forward pelvis pitch at the jog (the IK's commanded pitch): the hip's extension
    # stops at 0.5 rad, and a stance foot sliding back under an upright pelvis runs into it
    # with no torque left; pitching the pelvis forward gives the trailing leg room
    pitch_jog: float = 0.0
    # ... and past v_fly0 x sqrt(k) of stride speed (Froude ~0.4, 1.8 m/s on the 1.80 m body)
    # the swing share rises evenly to swing_fly by v_fly1 x sqrt(k) (about the top): past 0.5
    # both feet are up for (swing - 0.5) of each stride, a run's flight (0.62 at a 0.82 s
    # stride: ~0.1 s, as people's at 4 m/s). The gait clock's reward (stages.Locomotion
    # stance_weights) and its touchdown bonus follow the same share. 0: off (grounded at
    # every speed; the gait until 2026-11-24).
    swing_fly: float = 0.0
    # ... and the trunk lean the upright helper holds turns forward with the body's own
    # (smoothed) forward speed: lean_run rad more, blended in from the walk's top (v_fwd x k)
    # to v_jog x sqrt(k), whatever the command (a policy at speed often asks for less than +1).
    # The walk's lean_fwd (~10 deg back) suits a walk and fights a run's forward lean
    # (docs/refactor/plan.md, "Diagnosis of the ~1.5 m/s wall"). 0: off.
    lean_run: float = 0.0
    v_fly0: float = 1.8              # m/s (1.80 m body)
    v_fly1: float = 4.1
    # The launch (2026-12-05; docs/running.md "The launch phase"): everything above is indexed by
    # the body's own speed, so at the start of a run it asks for an upright walk with the feet out
    # in front, which brakes. While the command asks past the walk (+1; full by +1.2) for more than
    # the body's smoothed speed, the launch share = (asked - body) / (launch_gap x sqrt(k)), up to
    # 1 (the command as asked, before cmd_rate, which rises to cmd_rate_launch with it), blends in a
    # sprint start's shape: the launch's own cadence and crouch (LAUNCH_PARAMS, `*_launch`), the
    # trunk leaning lean_launch rad further forward, the pelvis pitched pitch_launch, and both
    # feet's spots foot_x_launch x k further back, and the swing foot aimed land_launch x k
    # ahead of the CoM (under it, not out in front; latched at touchdown as the landing shift). As the body
    # catches up, or passes launch_until, the share fades and the jog takes over. launch_gap 0: off (the gait until then).
    launch_gap: float = 0.0          # m/s (1.80 m body)
    cmd_rate_launch: float = 2.0     # /s
    launch_until: float = 0.0        # m/s (1.80 m body) of body speed where the launch has ended (half that: full); 0: no fade
    period_launch: float = float("nan")
    swing_launch: float = float("nan")
    lift_launch: float = float("nan")
    crouch_launch: float = float("nan")
    lean_launch: float = 0.0         # rad (+ = forward)
    pitch_launch: float = 0.0        # rad of forward pelvis pitch
    foot_x_launch: float = 0.0       # m (1.80 m body; - = back)
    land_launch: float = float("nan")  # m (1.80 m body): the swing foot lands this far ahead of the CoM, by the share; NaN: off
    # The acceleration lean (2026-12-05; docs/running.md "The acceleration lean"): a body speeding up at a
    # leans with its CoM g / a ahead of its feet (a = g x lead / height). While the command asks to speed up
    # (forward, past its own dead zone) the gait asks for that lean, sized for the asked acceleration a_ask:
    # the smoothed rate of the asked speed (velocity(want), before cmd_rate; accel_tau), and no more than the
    # gap to the body's speed closes in accel_gap_tau, capped at accel_max (accel_rate 0: the gap's alone).
    # It ends as the ask stops rising or the body catches up, and fades out by accel_until like launch_until.
    # Of the lean angle atan(a_ask / g): accel_lean x it on the trunk (the upright helper), accel_pitch x it
    # on the pelvis; and both feet set back by accel_feet x the CoM's height x a_ask / g. All 0: off.
    accel_lean: float = 0.0
    accel_pitch: float = 0.0
    accel_feet: float = 0.0
    accel_tau: float = 0.15          # s
    accel_gap_tau: float = 0.4       # s
    accel_rate: float = 1.0          # 1: a_ask is the ask's rate (gap-capped); 0: the gap's alone
    accel_max: float = 4.0           # m/s^2
    accel_until: float = 0.0         # m/s (1.80 m body), as launch_until; 0: no fade

    def update(self, **kw):
        names = {f.name: f.type for f in fields(self)}
        for k, v in kw.items():
            if k in names:
                setattr(self, k, bool(v) if isinstance(getattr(self, k), bool) else float(v))

    def as_dict(self) -> dict:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    def directional(self, b: float, suffix: str) -> "GaitParams":
        """These params with one direction's own (`*_fwd` / `*_back`) blended in
        by b in [0, 1]. b = 0 returns self unchanged."""
        return self._blend(DIR_PARAMS, b, suffix)

    def lowered(self, c: float) -> "GaitParams":
        """These params with the crouched walk's own (`*_low`) blended in by c in
        [0, 1]. c = 0 returns self unchanged."""
        return self._blend(LOW_PARAMS, c, "_low")

    def jogging(self, j: float) -> "GaitParams":
        """These params with the jog's own (`*_jog`) blended in by j in [0, 1].
        j = 0 returns self unchanged."""
        return self._blend(JOG_PARAMS, j, "_jog")

    def launching(self, s: float) -> "GaitParams":
        """These params with the launch's own (`*_launch`) blended in by s in [0, 1].
        s = 0 returns self unchanged."""
        return self._blend(LAUNCH_PARAMS, s, "_launch")

    def low_share(self, height: float) -> float:
        """How much of the crouched walk's params a hip height (x standing) gets."""
        return float(clamp((self.low_top - height) / (self.low_top - self.low_at), 0.0, 1.0))

    def _blend(self, names, b: float, suffix: str) -> "GaitParams":
        if b <= 0.0:
            return self
        q = copy.copy(self)      # (dataclasses.replace re-runs __init__ over every field: ~5x slower)
        for name in names:
            v = getattr(self, name + suffix)
            if v == v:                   # not NaN
                setattr(q, name, (1.0 - b) * getattr(self, name) + b * v)
        return q

    @classmethod
    def load(cls, path: str = PARAMS_PATH) -> "GaitParams":
        """Defaults, overridden by the tuned set in data/gait_params.json if there is one
        (scripts/tune_gait.py writes it), then any in $SUMO_GAIT_SET ("lean_run=0.3,...")."""
        p = cls()
        if os.path.exists(path):
            with open(path) as fh:
                p.update(**json.load(fh).get("params", {}))
        over = os.environ.get("SUMO_GAIT_SET", "")       # "name=value,...": an A/B's gait, its
        if over:                                          # workers and evals inheriting it
            p.update(**{k: float(v) for k, v in (kv.split("=") for kv in over.split(",") if kv)})
        return p


def _cycloid(s: float) -> float:
    """0 -> 1 with zero velocity at both ends."""
    return s - np.sin(2 * np.pi * s) / (2 * np.pi)


@dataclass
class Gait:
    p: GaitParams = field(default_factory=GaitParams)
    phase: float = 0.0
    cmd: np.ndarray = field(default_factory=lambda: np.zeros(3))     # rate-limited (forward, left, turn)
    latch: np.ndarray = field(default_factory=lambda: np.zeros((2, 2)))  # per foot, landing shift (xy)
    prev_tilt: np.ndarray = field(default_factory=lambda: np.zeros(2))
    info: dict = field(default_factory=dict)
    # forward chest tilt (rad) the upright helper should hold instead of vertical:
    # a crouch leans the trunk forward on purpose (sumo/posture.py). 0 = vertical.
    # None: the shared posture table's lean (posture.table_chest) at the measured
    # height, times the crouched walk's share (0 at low_top and above, so the
    # everyday walk never sees it): what a policy's crouch gets. The walk lab sets
    # it from the posture it plays.
    lean_ref: float | None = None
    # pelvis height x neutral standing, smoothed (GaitParams.height_tau); NaN until
    # the first step. Picks how much of the crouched walk's params apply.
    height: float = float("nan")
    # the hip height asked for, rate-limited (HEIGHT_RATE), and its posture (None at 1)
    h_cmd: float = 1.0
    posture: object = None
    _posture_h: float = 1.0
    v_body_s: float = 0.0             # forward body speed, smoothed (GaitParams.stride_tau)
    jog: float = 0.0                  # the jog share this step (wrestler.RUN_FOOT_SPEED)
    launch: float = 0.0               # the launch share this step (GaitParams.launch_gap)
    a_ask: float = 0.0                # the acceleration lean's asked acceleration this step, m/s^2
    a_rate_s: float = 0.0             # the asked speed's rate, smoothed (accel_tau)
    v_want_prev: float = float("nan")

    def reset(self, phase: float = 0.0):
        self.phase = phase
        self.cmd = np.zeros(3)
        self.v_body_s = 0.0
        self.jog = 0.0
        self.launch = 0.0
        self.a_ask, self.a_rate_s, self.v_want_prev = 0.0, 0.0, float("nan")
        self.swing_now = self.p.swing    # this step's swing share (the clock reward reads it)
        self.h_cmd, self.posture, self._posture_h = 1.0, None, 1.0
        self.latch = np.zeros((2, 2))
        self.prev_tilt = np.zeros(2)
        self.height = float("nan")
        self.info = {}

    def velocity(self, cmd: np.ndarray, k: float) -> np.ndarray:
        """Planar velocity (heading frame, m/s) a (forward, left[, turn]) command asks for:
        v_fwd x k per unit forward up to +1, then v_ext x sqrt(k) per unit on to c_top."""
        p = self.p
        c = float(cmd[0])
        vx = c * p.v_fwd * k if c <= 1.0 else p.v_fwd * k + (c - 1.0) * p.v_ext * np.sqrt(k)
        if c < 0.0:
            vx = c * p.v_back * k
        return np.array([vx, cmd[1] * p.v_lat * k])

    def top_speed(self, k: float) -> float:
        """The fastest forward speed the command asks for (at c_top), m/s."""
        return float(self.velocity(np.array([self.p.c_top, 0.0]), k)[0])

    def command_for(self, v: np.ndarray, k: float) -> np.ndarray:
        """The (forward, left) walk command, as the policy outputs it (before `dead_zone`),
        whose `velocity` is planar velocity `v` (heading frame, m/s): forward up to c_top,
        the rest clipped to [-1, 1]."""
        p = self.p
        walk = p.v_fwd * k
        if v[0] > walk:
            fwd = min(p.c_top, 1.0 + (v[0] - walk) / (p.v_ext * np.sqrt(k)))
        else:
            fwd = float(clamp(v[0] / ((p.v_fwd if v[0] >= 0 else p.v_back) * k), -1.0, 1.0))
        lat = float(clamp(v[1] / (p.v_lat * k), -1.0, 1.0))
        dz = p.dead_zone
        out = np.array([fwd, lat])
        small = np.abs(out) <= 1.0
        return np.where(small & (out != 0.0), np.sign(out) * (dz + np.abs(out) * (1.0 - dz)), out)

    def turn_rate(self, cmd: np.ndarray) -> float:
        """Yaw rate (rad/s, + = to the left) the command asks for."""
        return float(cmd[2]) * self.p.v_turn if len(cmd) > 2 else 0.0

    @staticmethod
    def dead_zone(c: np.ndarray, dz: float) -> np.ndarray:
        """Zero within +-dz, then rescaled so +-1 still means 1; past 1 (the forward
        command's speed range) unchanged."""
        if dz <= 0.0:
            return c
        a = np.abs(c)
        return np.where(a > 1.0, c, np.sign(c) * clip((a - dz) / (1.0 - dz), 0.0, 1.0))

    def step(self, w, d, dt: float, cmd) -> dict:
        """Advance one control step: set w.target_offset, w.foot_yaw_offset,
        w.foot_pitch_offset, w.pelvis_pitch_offset, w.gaze_pitch_offset and w.tau_ff.
        `cmd` = (forward, left, turn) (forward in [-1, c_top], the others in [-1, 1]; turn
        optional), then optionally the hip height (x neutral standing; 1 when absent)."""
        p, k = self.p, w.k
        c_all = np.asarray(cmd, dtype=float).ravel()
        h_want = float(c_all[3]) if len(c_all) > 3 else 1.0
        self.h_cmd += float(clamp(h_want - self.h_cmd, -HEIGHT_RATE * dt, HEIGHT_RATE * dt))
        hq = round(self.h_cmd * 200.0) / 200.0          # the posture, cached per 0.005
        if hq != self._posture_h:
            self._posture_h, self.posture = hq, (None if hq == 1.0 else table_posture(w, hq))
        post = self.posture
        want = np.zeros(3)
        c_in = clip(np.asarray(cmd, dtype=float).ravel()[:3], -1.0, 1.0)
        c_in[0] = float(clamp(float(c_all[0]), -1.0, p.c_top))
        want[:len(c_in)] = self.dead_zone(c_in, p.dead_zone)
        pel = w.b["pelvis"]
        o, Rh, _ = w.heading(d)
        v_body = (d.subtree_linvel[pel] @ Rh)[:2]
        a_s = min(1.0, dt / p.stride_tau) if p.stride_tau > 0.0 else 1.0
        self.v_body_s += a_s * (float(v_body[0]) - self.v_body_s)
        # the launch share, from the command asked (before its rate limit: the gait's own command
        # takes 0.5 s to reach +1) once it asks past the walk, against the body's speed
        launch = 0.0
        if p.launch_gap > 0.0 and want[0] > 1.0:
            v_want = float(self.velocity(want, k)[0])
            rk = np.sqrt(k)
            launch = float(clamp(want[0] - 1.0, 0.0, 0.2) / 0.2)                 * float(clamp((v_want - self.v_body_s) / (p.launch_gap * rk), 0.0, 1.0))
            if p.launch_until > 0.0:     # handing over to the jog: full to half launch_until, none from it
                launch *= float(clamp(2.0 - 2.0 * self.v_body_s / (p.launch_until * rk), 0.0, 1.0))
        self.launch = launch
        # the acceleration lean's asked acceleration (GaitParams.accel_lean)
        a_ask = 0.0
        if p.accel_lean or p.accel_pitch or p.accel_feet:
            v_want = float(self.velocity(want, k)[0]) if want[0] > 0.0 else 0.0
            if self.v_want_prev == self.v_want_prev:
                a_t = min(1.0, dt / p.accel_tau) if p.accel_tau > 0.0 else 1.0
                self.a_rate_s += a_t * ((v_want - self.v_want_prev) / dt - self.a_rate_s)
            self.v_want_prev = v_want
            a_ask = (v_want - self.v_body_s) / max(p.accel_gap_tau, 1e-6)
            if p.accel_rate > 0.0:
                a_ask = min(a_ask, self.a_rate_s)
            a_ask = float(clamp(a_ask, 0.0, p.accel_max))
            if p.accel_until > 0.0:
                a_ask *= float(clamp(2.0 - 2.0 * self.v_body_s / (p.accel_until * np.sqrt(k)), 0.0, 1.0))
        self.a_ask = a_ask
        th_a = float(np.arctan2(a_ask, 9.81))         # the lean angle that acceleration takes
        rate = p.cmd_rate + launch * max(p.cmd_rate_launch - p.cmd_rate, 0.0)
        self.cmd = self.cmd + clip(want - self.cmd, -rate * dt, rate * dt)
        fwd = float(clamp(self.cmd[0] / p.lift_full, 0.0, 1.0))       # how much this is a forward walk
        back = float(clamp(-self.cmd[0] / p.lift_full, 0.0, 1.0))     # or a backward one
        z = float(d.xpos[pel][2]) / pelvis_height(w.k, w.mods)
        a_h = min(1.0, dt / self.p.height_tau) if self.p.height_tau > 0.0 else 1.0
        self.height = z if self.height != self.height else self.height + a_h * (z - self.height)
        low = self.p.low_share(self.height)
        v_asked = self.velocity(self.cmd, k)
        v = v_asked
        # past +1: strides sized for the body's own speed, leading it toward the asked by
        # stride_lead (blended in over the first unit past +1), and the jog's cadence and
        # shape by that stride speed
        lead = float(clamp(self.cmd[0] - 1.0, 0.0, 1.0))
        jog = 0.0
        if lead > 0.0:
            vb = self.v_body_s
            v = v.copy()
            v[0] = (1.0 - lead) * v[0] + lead * (vb + float(clamp(v[0] - vb, -p.stride_lead, p.stride_lead)))
            walk, top = p.v_fwd * k, p.v_jog * np.sqrt(k)
            jog = float(clamp((v[0] - walk) / max(top - walk, 1e-6), 0.0, 1.0))
        self.jog = jog
        if jog > 0.0 or launch > 0.0:    # (the jog and the launch are forward)
            fwd, back = max(fwd, jog, launch), back * (1.0 - max(jog, launch))
        p = p.directional(fwd, "_fwd").directional(back, "_back").lowered(low).jogging(jog).launching(launch)
        if p.swing_fly > 0.0 and jog > 0.0:          # the run's flight, by stride speed
            rk = np.sqrt(k)
            f = float(clamp((v[0] / rk - p.v_fly0) / max(p.v_fly1 - p.v_fly0, 1e-6), 0.0, 1.0))
            if f > 0.0:
                p = copy.copy(p)
                p.swing = p.swing + f * (p.swing_fly - p.swing)
        self.swing_now = p.swing
        omega = self.turn_rate(self.cmd)
        self.phase = (self.phase + dt / p.period) % 1.0
        stance_t = p.period * (1.0 - p.swing)
        # how far the generator is engaged: 0 on a zero command (nothing at all is
        # added then, so a policy that never uses it is untouched), 1 from lift_full on
        engaged = float(clamp(float(norm(self.cmd)) / p.lift_full, 0.0, 1.0))
        S = v * stance_t                                   # stride vector (xy)
        turn = omega * stance_t                            # stride angle (rad)
        helper_k = 1.0 if p.helpers_idle else engaged     # helpers' strength
        h = p.lift * k * engaged

        err = v_body - v
        shift = np.zeros(2)
        if p.place:
            shift = helper_k * clip(np.array([p.place_gain, p.place_gain_lat]) * err, -p.place_max * k, p.place_max * k)
        hold = np.zeros(2)
        if p.stance:
            com = ((d.subtree_com[pel] - o) @ Rh)[:2]
            feet = np.array([((d.site_xpos[w.site[f]] - o) @ Rh)[:2] for f in ("foot_l", "foot_r")])
            hold = p.stance_kv * err + p.stance_kp * (1.0 - engaged) * (com - feet.mean(axis=0))
            hold = helper_k * clip(hold, -p.stance_max * k, p.stance_max * k)

        off = np.zeros((5, 3))
        yaw = np.zeros(2)
        swinging = [False, False]
        # standing still with the helpers on (helpers_idle): both feet are stance
        # feet, whatever the clock says (else the support torque would load each
        # leg alone in turn and level_swing re-aim a planted foot); a landing shift
        # left from the last footstep fades out
        idle = engaged == 0.0 and helper_k > 0.0
        if idle:
            self.latch *= max(0.0, 1.0 - dt / 0.2)
        land_x = None                    # a launch's landing spot, heading frame: under the CoM
        if launch > 0.0 and p.land_launch == p.land_launch:
            land_x = float(((d.subtree_com[pel] - o) @ Rh)[0]) + p.land_launch * k
        for i, u in enumerate((self.phase, (self.phase + 0.5) % 1.0)):
            if idle:
                xy = self.latch[i] + hold
                z = 0.0
            elif u < p.swing:
                s = u / p.swing
                c = _cycloid(s)
                xy = -S / 2 + S * c
                yaw[i] = -turn / 2 + turn * c
                # the landing shift grows in over the swing; latched at touchdown
                sh = shift
                if land_x is not None:   # (a launch: toward land_x, by the launch share)
                    sh = shift.copy()
                    sh[0] += launch * (land_x - (w.t_center[FOOT_L + i, 0] + S[0] / 2 + shift[0]))
                self.latch[i] = sh
                xy = xy + c * sh
                z = h * np.sin(np.pi * s)
                swinging[i] = True
            else:
                s = (u - p.swing) / (1.0 - p.swing)
                xy = S / 2 - S * s + (1.0 - s) * self.latch[i] + hold
                yaw[i] = turn / 2 - turn * s
                z = 0.0
            off[FOOT_L + i, :2] = xy
            off[FOOT_L + i, 2] = z + p.crouch * k * engaged
        if p.width:                                        # a wider stance (crouched: width_low)
            off[FOOT_L, 1] += helper_k * p.width * k
            off[FOOT_R, 1] -= helper_k * p.width * k
        # turning: each foot's spot swings round the hips by its stride angle, and
        # the foot turns with it (a standing foot turns back as the hips turn on)
        for i in range(2):
            if yaw[i] != 0.0:
                base = w.t_center[FOOT_L + i, :2] + off[FOOT_L + i, :2]
                cy, sy = np.cos(yaw[i]), np.sin(yaw[i])
                off[FOOT_L + i, :2] = np.array([cy * base[0] - sy * base[1], sy * base[0] + cy * base[1]]) \
                    - w.t_center[FOOT_L + i, :2]
        # weight shift: hips over the stance foot by mid-swing (left swings around
        # u = swing / 2, so the feet move left = hips move right then)
        # (scaled by this body's own half-stance, 0.14 m on the default body)
        half = float(w.t_center[FOOT_L, 1])
        sway = p.sway * (half / 0.14) * engaged * np.cos(2 * np.pi * (self.phase + p.sway_lead - p.swing / 2))
        off[FOOT_L, 1] += sway
        off[FOOT_R, 1] += sway
        # keep the feet apart (and uncrossed): widen both by what's missing
        if engaged > 0.0:
            yl = w.t_center[FOOT_L, 1] + off[FOOT_L, 1]
            yr = w.t_center[FOOT_R, 1] + off[FOOT_R, 1]
            gap = max(p.min_width * k, self._thigh_gap(w)) - (yl - yr)
            if gap > 0.0:
                off[FOOT_L, 1] += gap / 2
                off[FOOT_R, 1] -= gap / 2
        if p.foot_x:
            off[FOOT_L, 0] += helper_k * p.foot_x * k
            off[FOOT_R, 0] += helper_k * p.foot_x * k
        if launch > 0.0 and p.foot_x_launch:      # a launch's footsteps under the CoM
            off[FOOT_L, 0] += launch * p.foot_x_launch * k
            off[FOOT_R, 0] += launch * p.foot_x_launch * k
        if a_ask > 0.0 and p.accel_feet:          # the acceleration lean's feet behind the CoM
            hc = float(d.subtree_com[pel][2]) - float(min(d.site_xpos[w.site["foot_l"]][2], d.site_xpos[w.site["foot_r"]][2]))
            off[FOOT_L, 0] -= p.accel_feet * hc * a_ask / 9.81
            off[FOOT_R, 0] -= p.accel_feet * hc * a_ask / 9.81

        # upright: lean the head target against the chest's tilt
        tilt = np.zeros(2)
        if p.upright:
            up = d.xmat[w.b["chest"]].reshape(3, 3)[:, 2] @ Rh      # chest's up axis, heading frame
            tilt = up[:2]                                          # + x: leaning forward
            if self.lean_ref is not None:
                ref = self.lean_ref
            elif post is not None:            # the asked-for crouch's own lean
                ref = post.chest
            else:                             # a crouch the policy made itself
                ref = low * table_chest(self.height)
            lean = ref + back * p.lean_back + fwd * p.lean_fwd + low * p.lean_low + jog * p.lean_jog + launch * p.lean_launch + p.accel_lean * th_a
            if p.lean_run:
                walk = p.v_fwd * k
                lean += p.lean_run * float(clamp((self.v_body_s - walk) / max(p.v_jog * np.sqrt(k) - walk, 1e-6), 0.0, 1.0))
            if lean:
                tilt = tilt - np.array([np.sin(lean), 0.0])
            rate = (tilt - self.prev_tilt) / dt
            hh = float(w.t_center[HEAD, 2])
            off[HEAD, :2] = helper_k * clip(-(p.upright_kp * hh * tilt + p.upright_kd * hh * rate),
                                          -p.upright_max * k, p.upright_max * k)
        self.prev_tilt = tilt
        # the IK places feet as if the hips were level (at the commanded pitch); a
        # swinging foot is aimed through the hips' actual tilt instead, so it lands
        # where it was sent even while the pelvis rolls
        if p.level_swing and helper_k > 0.0:
            c, s_ = np.cos(w.pelvis_pitch), np.sin(w.pelvis_pitch)
            R_ik = np.array([[c, 0.0, s_], [0.0, 1.0, 0.0], [-s_, 0.0, c]])
            R_tilt = Rh.T @ d.xmat[pel].reshape(3, 3) @ R_ik.T        # actual vs assumed, heading frame
            for i in range(2):
                if swinging[i]:
                    aim = w.t_center[FOOT_L + i] + off[FOOT_L + i]
                    off[FOOT_L + i] += helper_k * (R_tilt.T @ aim - aim)
        pitch = np.zeros(2)
        if p.ankle_kp and helper_k > 0.0:
            com_x = float(((d.subtree_com[pel] - o) @ Rh)[0])
            for i, f in enumerate(("foot_l", "foot_r")):
                if not swinging[i]:
                    fx = float(((d.site_xpos[w.site[f]] - o) @ Rh)[0])
                    pitch[i] = helper_k * float(clamp(p.ankle_kp * (fx - com_x), -p.ankle_max, p.ankle_max))
        if post is not None:               # the hip height's posture, whatever the walk
            off = off + post.offset
            pitch = pitch + post.foot_pitch
        w.target_offset = off
        w.foot_yaw_offset = yaw
        w.foot_pitch_offset = pitch
        w.pelvis_pitch_offset = (post.pitch if post is not None else 0.0) + jog * p.pitch_jog + launch * p.pitch_launch + p.accel_pitch * th_a
        w.gaze_pitch_offset = post.gaze if post is not None else 0.0
        shares = self._shares(w, d, swinging)
        tau = np.zeros_like(w.tau_ff)
        if helper_k > 0.0:
            if p.support:
                tau += support_torque(w, d, shares, p.support_gain)
            if p.torso:
                tau += torso_torque(w, d, shares, p.torso_kp, p.torso_kd)
            tau *= helper_k
        w.tau_ff = tau
        self.info = {"phase": self.phase, "cmd": self.cmd.copy(), "v_cmd": v_asked, "v_stride": v, "turn": omega, "v_body": v_body,
                     "swing": swinging, "lift": h, "shift": shift, "engaged": engaged, "fwd": fwd, "back": back,
                     "height": self.height, "low": low, "h_cmd": self.h_cmd,
                     "lead": lead, "jog": jog, "launch": launch, "a_ask": a_ask}
        return self.info

    @staticmethod
    def _thigh_gap(w) -> float:
        """Foot spacing at which the thighs would just touch (heavy builds have thick
        thighs), plus a little room."""
        g = getattr(w, "_thigh_gap", None)
        if g is None:
            gid = w.m.geom(w.p + "thigh_l").id
            c = limb_shape.cone(w.m, gid)            # a tapered thigh: the capsule radius it replaced (same gait)
            g = w._thigh_gap = 2.0 * (c[4] if c else float(w.m.geom_size[gid][0])) + 0.03 * w.k
        return g

    def _shares(self, w, d, swinging) -> np.ndarray:
        """Fraction of body weight each foot should carry: none on a swinging or
        airborne foot; otherwise split by where the centre of mass sits between them."""
        on = np.array([w.foot_contact[i] > 0 and not swinging[i] for i in range(2)], dtype=float)
        if on.sum() == 0:
            return np.zeros(2)
        if on.sum() == 1:
            return on
        a = d.site_xpos[w.site["foot_l"]][:2]
        b = d.site_xpos[w.site["foot_r"]][:2]
        c = d.subtree_com[w.b["pelvis"]][:2]
        ab = b - a
        t = float(clamp((c - a) @ ab / max(ab @ ab, 1e-9), 0.0, 1.0))   # 0 = over the left foot
        return np.array([1.0 - t, t])


def support_torque(w, d, shares: np.ndarray, gain: float = 1.0) -> np.ndarray:
    """Joint torques (Wrestler.tau_ff) that make each stance foot push down with its
    share of body weight: -J^T F, F the floor's upward push on that foot, acting
    on the sole right under the centre of mass (clamped to the sole). The PD's
    gravity term only holds the limbs up as if hanging in the air; this carries
    the rest of the weight, so a stance leg needn't sag into its PD error first.
    Hips and knees only: the ankles keep doing their own balancing."""
    m = w.m
    cache = getattr(w, "_support_cache", None)
    if cache is None:
        legs = []
        for i, side in enumerate(("l", "r")):
            loc = np.array([w.joint_names.index(f"{j}_{side}") for j in LEG_JOINTS])
            g = int(w.foot_geoms[i])
            legs.append((loc, w.dadr[loc], g, int(m.geom_bodyid[g]), m.geom_size[g].copy()))
        cache = w._support_cache = (legs, np.zeros((3, m.nv)))
    legs, jac = cache
    weight = float(m.body_subtreemass[w.b["pelvis"]]) * -float(m.opt.gravity[2])
    com = d.subtree_com[w.b["pelvis"]]
    tau = np.zeros(len(w.specs))
    for (loc, dofs, geom, body, half), share in zip(legs, shares):
        if share <= 0.0:
            continue
        R = d.geom_xmat[geom].reshape(3, 3)
        c = d.geom_xpos[geom]
        local = R.T @ (com - c)
        local[:2] = clip(local[:2], -half[:2], half[:2])
        local[2] = -half[2]                                    # on the sole
        mujoco.mj_jac(m, d, jac, None, c + R @ local, body)
        F = np.array([0.0, 0.0, share * weight * gain])
        tau[loc] = -(jac[:, dofs].T @ F)
    return tau


def _rot_error(R: np.ndarray, R_des: np.ndarray) -> np.ndarray:
    """0.5 * sum over columns k of R[:, k] x R_des[:, k]: the small-angle rotation
    taking R toward R_des. Written out (np.cross costs ~15 us a call; this is
    the same arithmetic, term for term)."""
    a, b = R.tolist(), R_des.tolist()
    out = [0.0, 0.0, 0.0]
    for i, j, k in ((0, 1, 2), (1, 2, 0), (2, 0, 1)):
        out[i] = (((a[j][0] * b[k][0] - a[k][0] * b[j][0])
                   + (a[j][1] * b[k][1] - a[k][1] * b[j][1]))
                  + (a[j][2] * b[k][2] - a[k][2] * b[j][2]))
    return 0.5 * np.array(out)


def torso_torque(w, d, shares: np.ndarray, kp: float, kd: float) -> np.ndarray:
    """Stance-hip torques that turn the pelvis toward level (zero roll, the
    commanded pitch): a PD torque on the pelvis, split between the stance legs by
    their weight share and solved onto each hip's three joints."""
    m = w.m
    pel = w.b["pelvis"]
    R = d.xmat[pel].reshape(3, 3)
    _, Rh, _ = w.heading(d)
    # desired pelvis frame: heading yaw, commanded pitch, no roll
    c, s = np.cos(w.pelvis_pitch), np.sin(w.pelvis_pitch)
    R_des = Rh @ np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])
    err = _rot_error(R, R_des)
    err[2] = 0.0                                        # leave yaw alone
    omega = d.cvel[pel][:3].copy()
    omega[2] = 0.0
    weight = float(m.body_subtreemass[pel]) * -float(m.opt.gravity[2])
    K = kp * weight * float(d.xpos[pel][2])
    t_pel = K * err - kd * K * omega                    # world torque wanted on the pelvis
    tau = np.zeros(len(w.specs))
    for (jids, dofs), share in zip((w.hip_l, w.hip_r), shares):
        if share <= 0.0:
            continue
        A = d.xaxis[jids].T                             # columns: joint axes (world)
        # a hip joint torque t_j pushes the pelvis by -t_j * axis
        tj = np.linalg.lstsq(-A, share * t_pel, rcond=None)[0]
        loc = [w.dof_to_local[int(x)] for x in dofs]
        tau[loc] = tj
    return tau
