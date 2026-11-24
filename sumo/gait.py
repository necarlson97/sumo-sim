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

from .body import pelvis_height
from .mathutil import clamp, clip
from .posture import table_chest, table_posture

HEIGHT_RATE = 0.3       # /s (x standing height): how fast the hip height follows the one asked for
PARAMS_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "gait_params.json")
RUN_GUIDE_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "run_guide.json")

LEG_JOINTS = ("hip_flex", "hip_abd", "hip_rot", "knee")   # not the ankles: the sole spreads that load
FOOT_L, FOOT_R, HEAD = 2, 3, 4      # effector rows in Wrestler.targets_local
# params the forward and backward walks each have their own of (*_fwd, *_back)
DIR_PARAMS = ("period", "swing", "lift", "crouch", "sway", "place_gain", "stance_kv")
# params the crouched walk has its own of (*_low), blended in by how far the hips
# are below standing (Gait.height); lean_low is extra, on top of the rest
LOW_PARAMS = ("period", "swing", "lift", "crouch", "foot_x", "width", "sway", "place_gain", "stance_kv", "torso_kp", "upright_kp",
              "ankle_kp", "ankle_bias", "heel_kp")
# params the run has its own of (*_run), blended in by sprint x forward (Gait.step)
RUN_PARAMS = ("period", "swing", "lift", "crouch", "sway", "place_gain", "stance_kv", "support_gain", "torso_kp")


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
    touch_sync: bool = False         # a foot landing late in its swing ends the swing
    touch_early: float = 0.6         # share of the swing after which a touchdown counts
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
    # by ankle_bias + ankle_kp x (feet ahead of the centre of mass, m), capped at
    # ankle_max -- the ankle strategy. Off (0) by default.
    ankle_kp: float = 0.0            # rad per m
    ankle_bias: float = 0.0          # rad
    ankle_max: float = 0.4           # rad
    # heel lift: a standing foot whose ankle comes within heel_margin of its
    # dorsiflexion limit pitches toes-down by heel_kp x (how far in), up to
    # heel_max -- so late stance rolls onto the ball of the foot instead of
    # asking the ankle for more dorsiflexion than it has (a crouch starts near
    # that limit, and the weak dorsiflexors can't hold it). Off (0) by default.
    heel_kp: float = 0.0             # rad of pitch per rad into the margin
    heel_margin: float = 0.1         # rad
    heel_max: float = 0.6            # rad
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
    ankle_bias_low: float = float("nan")
    heel_kp_low: float = float("nan")
    lean_low: float = 0.0            # rad of extra forward trunk lean at low_at and below (+ = forward)
    # running (the sprint input, Gait.step's sixth): sprint s in [0, 1], slewed at
    # sprint_rate, blends the run's own params (RUN_PARAMS, `*_run`) in by s (whatever the
    # command, Gait.run_share), and the forward speed at command +1 from v_fwd x k to
    # v_run x sqrt(k) (a run's speed scales with the Froude number, v^2 / g L, not with
    # height as a walk's stride does). v_run: an offensive lineman (~1.93 m, hips ~1.05 m
    # up) sprints ~7 m/s, Froude ~4.8; the same Froude on the 1.80 m body (hips 0.98 m).
    # swing past 0.5 is a run: both feet are up for 2 x (swing - 0.5) of each stride.
    # support_gain_run past 1: the stance leg pushes more than body weight, which is
    # what puts the body into the air. Sprint 0 changes nothing at all.
    v_run: float = 6.75              # m/s at command +1, sprint 1 (1.80 m body)
    # /s: how fast the sprint itself may change. 0.8 until 2026-11-23: a policy's sprint that
    # flickered round its label never built up (run v2: action 0.2-0.3 -> the gait's ~0.1)
    sprint_rate: float = 2.0
    # the run share (sprint x forward) by which the run's shape is in fully: the speed rises
    # linearly with the sprint to v_run, but a walk turns into a run at Froude ~0.5 (~2 m/s here,
    # sprint ~0.25), not by a 25% run in a 75% walk at a jog
    run_shape_full: float = 0.25
    # ... and only as the body itself speeds up: the run's shape (as above) is in no further than
    # the body's own forward speed (v_run_body) has gone from run_body_on to run_body_full m/s
    # (1.80 m body, x sqrt(k)); below that a sprint is the walk, its strides sized for the body's
    # speed plus run_lead. Without it a sprint from a standstill switched to the run's shape by
    # ~0.1 s, which the scripted run fell out of in ~1 s on every body (2026-11-23). 0: off
    run_body_on: float = 1.0
    run_body_full: float = 0.0       # (2.2 tried 2026-11-23: docs/running.md; off)
    # a run's strides are sized for the body's own forward speed (smoothed over run_tau)
    # plus at most run_lead toward the commanded one, not for the command itself: a
    # stride sized for 6 m/s at 0.5 m/s throws the feet out ahead and the body falls
    # back over them. Placing the feet a little short of the neutral point is what
    # tips the body forward into speed (Raibert); blended in by the run share.
    run_lead: float = 1.0            # m/s
    run_tau: float = 0.15            # s
    period_run: float = 0.6
    swing_run: float = 0.68
    lift_run: float = 0.22
    crouch_run: float = 0.05
    sway_run: float = 0.02
    place_gain_run: float = 0.08
    stance_kv_run: float = 0.05
    support_gain_run: float = 2.0
    torso_kp_run: float = 1.5
    lean_run: float = 0.2            # rad of extra forward trunk lean at full sprint (+ = forward)
    # rad of forward pelvis pitch at full sprint (the IK's commanded pitch): the hip's
    # extension stops at 0.5 rad, and a stance foot sliding back under an upright pelvis
    # ran into it with no torque left; pitching the pelvis forward gives the trailing leg room
    pitch_run: float = 0.0
    # the run guide (data/run_guide.json, scripts/build_run_guide.py: Mixamo jog / run clips):
    # this share of a run's footstep shape, timing (period, swing), arm swing and lean comes
    # from the clips (blended by Froude speed, the stride stretched to the speed asked),
    # the rest from the *_run params and the cycloid. 0: the cycloid alone
    run_guide: float = 1.0
    guide_stretch: float = 1.5       # most a clip's stride is stretched (x) past its own speed
    guide_arms: float = 1.0          # x the clips' arm swing
    guide_center: float = 1.0        # share of the clips' stance offset (behind the hips) taken out
    guide_x: float = 0.0             # m (1.80 m body) the whole foot path is moved forward
    # catch: a guided swing foot lands further ahead by this x how far the centre of mass is
    # ahead of the hips plus its speed over sqrt(g / hip height) (the capture point's offset)
    # beyond the stride's own; latched at touchdown like the Raibert shift
    guide_catch: float = 0.0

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

    def running(self, r: float) -> "GaitParams":
        """These params with the run's own (`*_run`) blended in by r in [0, 1].
        r = 0 returns self unchanged."""
        return self._blend(RUN_PARAMS, r, "_run")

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
        (scripts/tune_gait.py writes it)."""
        p = cls()
        if os.path.exists(path):
            with open(path) as fh:
                p.update(**json.load(fh).get("params", {}))
        return p


# m: the hip-joint height the run guide's clips are scaled to on the 1.80 m body
# (scripts/build_run_guide.py H_M)
GUIDE_HIP = 0.92


class RunGuide:
    """The run's footstep shapes from data/run_guide.json (scripts/build_run_guide.py has the
    format): clips sorted by Froude speed, blended between the two around a speed."""
    G = 9.81

    def __init__(self, path: str = RUN_GUIDE_PATH):
        with open(path) as fh:
            doc = json.load(fh)
        self.walk_lean = float(doc.get("walk_lean", 0.0))
        # where the clips' walk gives way to their run (speed_hat; None in older guides)
        self.walk_run_hat = doc.get("walk_run_hat")
        cl = sorted(doc["clips"], key=lambda c: c["speed_hat"])
        self.speed = np.array([c["speed_hat"] for c in cl])
        # what strides are stretched by: the guide's own stance speed (build_run_guide.py), so a
        # planted foot stays put at any speed; the clip's root speed for older guides
        self.stance_speed = np.array([c.get("stance_speed_hat", c["speed_hat"]) for c in cl])
        self.period = np.array([c["period_hat"] for c in cl])
        self.swing = np.array([c["swing"] for c in cl])
        self.lean = np.array([c["lean"] for c in cl])
        self.sw = np.array([c["foot_swing"] for c in cl])       # (clips, n, 3) over the swing, ends included
        self.st = np.array([c["foot_stance"] for c in cl])      # (clips, n, 3) over the stance, end excluded
        self.hand = np.array([c["hand"] for c in cl])           # (clips, n, 3) over the stride, end excluded
        # each foot's sideways spot (H) round which its path wanders: the stance's mean
        self.y0 = self.st[:, :, 1].mean(axis=1)
        # and its fore-aft one: the stance's mean, put under the hips (GaitParams.guide_center).
        # The clips' stance runs mostly behind the hips (the jog lands 0.07 H ahead and pushes
        # off 0.37 H behind), which an animated body leaning 13-20 deg gets away with; ours,
        # nearer upright, tipped over its feet every time
        self.x0 = self.st[:, :, 0].mean(axis=1)
        n = self.sw.shape[1]
        self.u_sw = np.linspace(0.0, 1.0, n)
        self.u_st = np.linspace(0.0, 1.0, self.st.shape[1], endpoint=False)
        self.u_h = np.linspace(0.0, 1.0, self.hand.shape[1], endpoint=False)

    def at(self, speed_hat: float, stretch_max: float) -> dict:
        """The guide blended for a Froude speed: timing, shapes, and `sx`, how far its stride
        is stretched (below the slowest clip's speed it shrinks toward marching on the spot)."""
        sp = self.speed
        j = int(np.clip(np.searchsorted(sp, speed_hat), 1, len(sp) - 1)) if len(sp) > 1 else 0
        if len(sp) == 1:
            a, i0, i1 = 0.0, 0, 0
        else:
            i0, i1 = j - 1, j
            a = float(np.clip((speed_hat - sp[i0]) / (sp[i1] - sp[i0]), 0.0, 1.0))
        mix = lambda x: (1.0 - a) * x[i0] + a * x[i1]
        clip_speed = float(mix(self.stance_speed))
        return {"period_hat": float(mix(self.period)), "swing": float(mix(self.swing)), "lean": float(mix(self.lean)),
                "sw": mix(self.sw), "st": mix(self.st), "hand": mix(self.hand), "y0": float(mix(self.y0)),
                "x0": float(mix(self.x0)),
                "sx": float(np.clip(speed_hat / max(clip_speed, 1e-6), 0.0, stretch_max))}

    @staticmethod
    def sample(path: np.ndarray, u_grid: np.ndarray, s: float, cyclic: bool) -> np.ndarray:
        if cyclic:
            s = s % 1.0
            u = np.append(u_grid, 1.0)
            path = np.vstack([path, path[:1]])
        else:
            u = u_grid
        return np.array([np.interp(s, u, path[:, j]) for j in range(3)])


_RUN_GUIDE: list = []


def run_guide() -> RunGuide | None:
    """The run guide, loaded once (None without data/run_guide.json)."""
    if not _RUN_GUIDE:
        _RUN_GUIDE.append(RunGuide() if os.path.exists(RUN_GUIDE_PATH) else None)
    return _RUN_GUIDE[0]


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
    # How far the marching is the march action's alone (wrestler.A_MARCH), 0..1: how far
    # the generator is engaged is this x march + (1 - this) x max(|cmd| / lift_full, march),
    # and the stride and turn per footstep shrink with that by this share, so at 1 the walk
    # command only sets direction and speed and does nothing while the march is 0. 0: the
    # gait as before 2026-11-22 (the command marches by itself). It belongs to the policy driving
    # the wrestler (its VecNormalize pickle's `march_apart`, env.SumoEnv.march_apart), not
    # to an episode, so reset() leaves it. scripts/step_apart.py moves a policy to 1.
    march_apart: float = 0.0
    # the sprint input (0..1), slewed at GaitParams.sprint_rate; see GaitParams.v_run
    sprint: float = 0.0
    v_run_body: float = 0.0           # forward body speed, smoothed (GaitParams.run_tau)
    run: float = 0.0                  # the run share this step (run_share; wrestler.RUN_FOOT_SPEED)

    def reset(self, phase: float = 0.0):
        self.phase = phase
        self.cmd = np.zeros(3)
        self.march = 0.0          # march (wrestler.A_MARCH), slewed as the walk command
        self.sprint = 0.0
        self.v_run_body = 0.0
        self.run = 0.0
        self.h_cmd, self.posture, self._posture_h = 1.0, None, 1.0
        self.latch = np.zeros((2, 2))
        self.prev_tilt = np.zeros(2)
        self.height = float("nan")
        self.info = {}

    def velocity(self, cmd: np.ndarray, k: float, sprint: float | None = None) -> np.ndarray:
        """Planar velocity (heading frame, m/s) a (forward, left[, turn]) command asks for,
        at `sprint` (None: the generator's own, slewed): the command's walk, blended by the run
        share toward the run's v_run straight ahead (at command +1: (1 - s) v_fwd + s v_run)."""
        p = self.p
        v = np.array([cmd[0] * (p.v_fwd if cmd[0] >= 0 else p.v_back), cmd[1] * p.v_lat]) * k
        r = self.run_share(cmd, sprint)
        if r > 0.0:
            v[0] = (1.0 - r) * v[0] + r * p.v_run * np.sqrt(k)
            v[1] *= 1.0 - r
        return v

    def run_share(self, cmd: np.ndarray, sprint: float | None = None) -> float:
        """How much of the run (GaitParams *_run, v_run) applies: the sprint, whatever the
        command. (Until 2026-11-23 it was sprint x how far the command pointed forward, so a
        policy holding its walk command back, as the drills taught it to for the catch steps
        (docs/experiments.md, the march), never ran however it sprinted: the run rung's seeded
        sprint at 0.5 left the run share at 0. The sprint is a run forward; the command steers.)"""
        s = self.sprint if sprint is None else float(sprint)
        return s if s > 0.0 else 0.0

    def command_for(self, v: np.ndarray, k: float) -> np.ndarray:
        """The (forward, left) walk command, as the policy outputs it (before `dead_zone`),
        whose `velocity` is planar velocity `v` (heading frame, m/s); clipped to [-1, 1]."""
        p = self.p
        want = np.array([v[0] / ((p.v_fwd if v[0] >= 0 else p.v_back) * k), v[1] / (p.v_lat * k)])
        want = clip(want, -1.0, 1.0)
        dz = p.dead_zone
        return np.where(np.abs(want) > 0.0, np.sign(want) * (dz + np.abs(want) * (1.0 - dz)), 0.0)

    def sprint_for(self, v: np.ndarray, k: float) -> float:
        """The sprint (0..1, after the dead zone) that, with the forward command at +1, asks for
        planar velocity `v`'s forward part: 0 up to the walk's top (v_fwd), 1 at v_run. Below
        `walk_run_speed` it is 0 all the same: the body walks there, faster than the generator's
        walk on the policy's own footsteps (until 2026-11-24 a sprint was asked from 0.61 m/s, the
        run's shape half in by 1.4 m/s)."""
        p = self.p
        walk, run = p.v_fwd * k, p.v_run * np.sqrt(k)
        if v[0] <= max(walk, self.walk_run_speed(k)):
            return 0.0
        return float(clamp((v[0] - walk) / max(run - walk, 1e-6), 0.0, 1.0))

    @staticmethod
    def walk_run_speed(k: float) -> float:
        """m/s where a walk gives way to a run for a body of height scale k: the run guide's
        walk_run_hat (halfway between the mocap walking clip, Froude 0.36, and the slowest run
        clip, jogging, 0.50; scripts/build_run_guide.py) x sqrt(g x the guide's hip-joint
        height, GUIDE_HIP x k). ~1.96 m/s on the 1.80 m body. 0 without a guide."""
        g = run_guide()
        hat = g.walk_run_hat if g is not None else None
        return float(hat * np.sqrt(RunGuide.G * GUIDE_HIP * k)) if hat else 0.0

    def sprint_action(self, s: float) -> float:
        """The sprint action (wrestler.A_SPRINT) for sprint s: past the dead zone, or 0."""
        dz = self.p.dead_zone
        return dz + s * (1.0 - dz) if s > 0.0 else 0.0

    def turn_rate(self, cmd: np.ndarray) -> float:
        """Yaw rate (rad/s, + = to the left) the command asks for."""
        return float(cmd[2]) * self.p.v_turn if len(cmd) > 2 else 0.0

    @staticmethod
    def dead_zone(c: np.ndarray, dz: float) -> np.ndarray:
        """Zero within +-dz, then rescaled so +-1 still means full."""
        if dz <= 0.0:
            return c
        return np.sign(c) * clip((np.abs(c) - dz) / (1.0 - dz), 0.0, 1.0)

    def step(self, w, d, dt: float, cmd) -> dict:
        """Advance one control step: set w.target_offset, w.foot_yaw_offset,
        w.foot_pitch_offset, w.pelvis_pitch_offset, w.gaze_pitch_offset and w.tau_ff.
        `cmd` = (forward, left, turn) in [-1, 1] (turn optional), then optionally the
        hip height (x neutral standing; 1 when absent), then optionally a march in
        [0, 1] (wrestler.A_MARCH: the marching engaged at least that far whatever the
        walk command, which then sets only direction and speed; absent or 0: by the
        walk command's size alone), then optionally a sprint in [0, 1] (GaitParams.v_run:
        the run blended in; absent or 0: walking only)."""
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
        want[:len(c_in)] = self.dead_zone(c_in, p.dead_zone)
        self.cmd = self.cmd + clip(want - self.cmd, -p.cmd_rate * dt, p.cmd_rate * dt)
        march_want = float(self.dead_zone(np.array([c_all[4]]), p.dead_zone)[0]) if len(c_all) > 4 else 0.0
        self.march += float(clamp(march_want - self.march, -p.cmd_rate * dt, p.cmd_rate * dt))
        sprint_want = float(clamp(c_all[5], 0.0, 1.0)) if len(c_all) > 5 else 0.0
        self.sprint += float(clamp(sprint_want - self.sprint, -p.sprint_rate * dt, p.sprint_rate * dt))
        fwd = float(clamp(self.cmd[0] / p.lift_full, 0.0, 1.0))       # how much this is a forward walk
        back = float(clamp(-self.cmd[0] / p.lift_full, 0.0, 1.0))     # or a backward one
        pel = w.b["pelvis"]
        z = float(d.xpos[pel][2]) / pelvis_height(w.k, w.mods)
        a_h = min(1.0, dt / self.p.height_tau) if self.p.height_tau > 0.0 else 1.0
        self.height = z if self.height != self.height else self.height + a_h * (z - self.height)
        low = self.p.low_share(self.height)
        # the run's shape (its params, guide, lean, pitch, the wrestler's opened limits) is in
        # fully by run_shape_full of the run share; the speed asked (velocity) stays linear in it
        run_lin = self.run_share(self.cmd)
        lead = float(clamp(run_lin / self.p.run_shape_full, 0.0, 1.0)) if run_lin > 0.0 else 0.0
        run = lead
        if run > 0.0 and self.p.run_body_full > 0.0:    # (the shape waits for the body's own speed)
            sk = np.sqrt(k)
            on, full = self.p.run_body_on * sk, self.p.run_body_full * sk
            run = min(run, float(clamp((self.v_run_body - on) / max(full - on, 1e-6), 0.0, 1.0)))
        self.run = run
        base = self.p
        gd, H, hip_z = None, 0.0, 0.0
        guide = run_guide() if run > 0.0 and base.run_guide > 0.0 else None
        if guide is not None:
            # the guide at the speed the strides are being sized for (as below: the body's
            # own, leading toward the asked), its timing and lean into the *_run params
            hip_z = self._hip_z(w)
            H = -float(w.t_center[FOOT_L, 2]) + hip_z            # hip joints' height over the soles
            vb = self.v_run_body
            va = float(self.velocity(self.cmd, k)[0])
            v_est = max(0.0, vb + float(clamp(va - vb, -base.run_lead, base.run_lead)))
            gd = guide.at(v_est / np.sqrt(RunGuide.G * H), base.guide_stretch)
            g = base.run_guide
            base = copy.copy(base)
            base.period_run = (1.0 - g) * base.period_run + g * gd["period_hat"] * np.sqrt(H / RunGuide.G)
            base.swing_run = (1.0 - g) * base.swing_run + g * gd["swing"]
            base.lean_run = (1.0 - g) * base.lean_run + g * (gd["lean"] - guide.walk_lean)
        gw = run * self.p.run_guide if gd is not None else 0.0
        if run > 0.0:                    # (the run is forward whatever the command)
            fwd, back = max(fwd, run), back * (1.0 - run)
        p = base.directional(fwd, "_fwd").directional(back, "_back").lowered(low).running(run)
        v = self.velocity(self.cmd, k)
        omega = self.turn_rate(self.cmd)
        self.phase = (self.phase + dt / p.period) % 1.0
        stance_t = p.period * (1.0 - p.swing)
        # how far the generator is engaged: 0 on a zero command (nothing at all is
        # added then, so a policy that never uses it is untouched), 1 from lift_full on;
        # the command's share fades with `march_apart`, leaving the march's
        # (blended, not max((1 - a) |cmd| / lift_full, march): under a max the march
        # did nothing while the command's share was bigger, so it got no gradient and the
        # policy kept marching by saturating the command, step_apart_v1 2026-11-22; here
        # it always counts, by `apart` at least, and at 0 the gait is as before)
        apart = float(clamp(self.march_apart, 0.0, 1.0))
        by_cmd = float(np.linalg.norm(self.cmd)) / p.lift_full
        engaged = float(clamp(apart * self.march + (1.0 - apart) * max(by_cmd, self.march), 0.0, 1.0))
        engaged = max(engaged, run)                        # (a run engages it whatever the command)
        stride_k = 1.0 - apart + apart * engaged           # no marching, no stride (march_apart)
        S = v * stance_t * stride_k                        # stride vector (xy)
        turn = omega * stance_t * stride_k                 # stride angle (rad)
        helper_k = 1.0 if p.helpers_idle else engaged     # helpers' strength
        # a swing foot that lands late in its swing ends the swing there: the clock
        # jumps to that foot's touchdown (both feet keep their half-stride offset)
        if p.touch_sync and engaged > 0.0:
            for i in range(2):
                u = (self.phase + 0.5 * i) % 1.0
                if u < p.swing and u > p.touch_early * p.swing and w.foot_contact[i] > 0:
                    self.phase = (self.phase + p.swing - u) % 1.0
                    break
        h = p.lift * k * engaged

        o, Rh, _ = w.heading(d)
        v_body = (d.subtree_linvel[pel] @ Rh)[:2]
        v_asked = v
        if run > 0.0 or self.sprint > 0.0:
            a_r = min(1.0, dt / p.run_tau) if p.run_tau > 0.0 else 1.0
            self.v_run_body += a_r * (float(v_body[0]) - self.v_run_body)
        if lead > 0.0:
            # strides for the body's own speed, leading it toward the command by run_lead (by the
            # sprint, not the run's shape: a sprint still in the walk's shape strides so too)
            vb = self.v_run_body
            v = v.copy()
            v[0] = (1.0 - lead) * v[0] + lead * (vb + float(clamp(v[0] - vb, -p.run_lead, p.run_lead)))
            S = v * stance_t * stride_k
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
                self.latch[i] = shift
                xy = xy + c * shift
                z = h * np.sin(np.pi * s)
                swinging[i] = True
                if gw > 0.0:
                    gxy, gz = self._guide_foot(w, i, gd, RunGuide.sample(gd["sw"], run_guide().u_sw, s, False),
                                               H, hip_z, p)
                    if p.guide_catch:
                        com = ((d.subtree_com[pel] - o) @ Rh)
                        cv = (d.subtree_linvel[pel] @ Rh)[0]
                        cap = float(com[0]) + float(cv - v[0]) * np.sqrt(H / RunGuide.G)
                        catch = np.array([p.guide_catch * max(0.0, cap), 0.0])
                        self.latch[i] = self.latch[i] + catch
                        gxy = gxy + c * catch
                    xy = (1.0 - gw) * xy + gw * (gxy + c * shift)
                    z = (1.0 - gw) * z + gw * gz
            else:
                s = (u - p.swing) / (1.0 - p.swing)
                xy = S / 2 - S * s + (1.0 - s) * self.latch[i] + hold
                if gw > 0.0:
                    gxy, gz = self._guide_foot(w, i, gd, RunGuide.sample(gd["st"], run_guide().u_st, s, False),
                                               H, hip_z, p)
                    xy = (1.0 - gw) * xy + gw * (gxy + (1.0 - s) * self.latch[i] + hold)
                yaw[i] = turn / 2 - turn * s
                z = gw * gz if gw > 0.0 else 0.0
            off[FOOT_L + i, :2] = xy
            off[FOOT_L + i, 2] = z + p.crouch * k * engaged
        if gw > 0.0 and p.guide_arms:
            # arm swing: each hand about its own spot by the clip's path (the left hand's at
            # the left foot's clock, the right's half a stride on, mirrored), as wide as the stride
            amp = gw * p.guide_arms * H * min(1.0, gd["sx"])
            for i in range(2):
                hd = RunGuide.sample(gd["hand"], run_guide().u_h, self.phase + 0.5 * i, True) * amp
                off[i] += np.array([hd[0], hd[1] if i == 0 else -hd[1], hd[2]])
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
            lean = ref + back * p.lean_back + fwd * p.lean_fwd + low * p.lean_low + run * p.lean_run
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
        if (p.ankle_kp or p.ankle_bias or p.heel_kp) and helper_k > 0.0:
            com_x = float(((d.subtree_com[pel] - o) @ Rh)[0])
            for i, f in enumerate(("foot_l", "foot_r")):
                if not swinging[i]:
                    fx = float(((d.site_xpos[w.site[f]] - o) @ Rh)[0])
                    a_ = float(clamp(p.ankle_bias + p.ankle_kp * (fx - com_x), -p.ankle_max, p.ankle_max))
                    j = w.ankle_flex_idx[i]
                    into = float(d.qpos[w.qadr[j]]) - (float(w.q_hi[j]) - p.heel_margin)
                    heel = min(p.heel_max, p.heel_kp * max(0.0, into))
                    pitch[i] = helper_k * (a_ - heel)
        if post is not None:               # the hip height's posture, whatever the walk
            off = off + post.offset
            pitch = pitch + post.foot_pitch
        w.target_offset = off
        w.foot_yaw_offset = yaw
        w.foot_pitch_offset = pitch
        w.pelvis_pitch_offset = (post.pitch if post is not None else 0.0) + run * p.pitch_run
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
                     "sprint": self.sprint, "run": run, "run_speed": run_lin, "guide": gw,
                     "guide_sx": gd["sx"] if gd is not None else 0.0}
        return self.info

    @staticmethod
    def _hip_z(w) -> float:
        """The hip joints' height relative to the pelvis origin (the heading frame's), m."""
        z = getattr(w, "_hip_joint_z", None)
        if z is None:
            z = w._hip_joint_z = float(w.m.body_pos[w.m.body(w.p + "thigh_l").id][2])
        return z

    @staticmethod
    def _guide_foot(w, i: int, gd: dict, g: np.ndarray, H: float, hip_z: float, p=None):
        """Foot i's offset (xy, z) putting its sole where the guide's point g (left foot,
        hip-joint heights from the hip joints) puts it on this body: forward stretched to the
        stride (gd sx), sideways about its own neutral spot, mirrored for the right foot."""
        tc = w.t_center[FOOT_L + i]
        y = (g[1] - gd["y0"]) * H * (1.0 if i == 0 else -1.0)
        x = (g[0] - (p.guide_center * gd["x0"] if p is not None else 0.0)) * H * gd["sx"]
        if p is not None:
            x += p.guide_x * w.k
        return np.array([x - (tc[0] if p is None else 0.0), y]), hip_z + g[2] * H - tc[2]

    @staticmethod
    def _thigh_gap(w) -> float:
        """Foot spacing at which the thighs would just touch (heavy builds have thick
        thighs), plus a little room."""
        g = getattr(w, "_thigh_gap", None)
        if g is None:
            g = w._thigh_gap = 2.0 * float(w.m.geom_size[w.m.geom(w.p + "thigh_l").id][0]) + 0.03 * w.k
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
