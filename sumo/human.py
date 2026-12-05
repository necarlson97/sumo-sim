"""The human-body schedule (docs/body_pipeline.md "The schedule").

One level H, 0 = the body the 2026-11-26 policy trained on (the hands' and feet's target slew
open to 15 m/s behind an 8 Hz two-pole filter, the PD's velocity target only by the jog share (deferred),
everything else as `sumo/config.py` / `sumo/wrestler.py` have it), 1 = the human body. Past 1
(to `TOP`), costs that move the trained habits toward a human's on that body ("locks"). Each
factor owns a window of H and lerps across it; `body_at(h)` resolves every value at h.

- `HumanBody`: the resolved values; `Wrestler.set_human` and `SumoEnv._apply_human` take them.
- `SumoEnv.set_human(level, spread)`: the following episodes each draw h from
  [level - spread, level] (clipped at 0) and run at it, both wrestlers alike. Never set: the
  body is exactly as before (no schedule: wrestler.py's own slews).
- `Pacer`: train.py's rule for moving H by the rehearsed stages' success.
- The state (level, high water, references, history) lives in `state_path(wrestler)`, shared
  by every rung and chunk of a ladder; ladder evals, live.py and probe.py read its level.
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field

import numpy as np

# name, window of H, decisions it takes at least (its step is width / n)
FACTORS = [
    ("reach", 0.00, 0.08, 8),
    ("technical", 0.08, 0.16, 8),
    ("activation", 0.16, 0.24, 8),
    ("passive", 0.24, 0.30, 10),     # back 2026-11-27: its chatter was the one-filter activation's
    ("gains", 0.30, 0.58, 16),       # (0.60-0.74 behind velocity's window until 2026-11-30: same decisions)
    #   (its KD_RATIO 0.06 -> 0.045 since 2026-12-02; the rest of the way, 0.045 -> 0.03, is "damping" below)
    # tension held costs: Stage.posture_terms "cocon", -W x mean over the effectors of max(0, effort -
    # COCON_FREE), W 0 -> COCON_GOAL. Added 2026-12-01: stiffness was free (the effort cost reads the
    # torque produced), so the policy held its arms at effort ~0.93 everywhere though 0.5 costs it
    # nothing (runs/probe/human/gains_probe.py a05 / a02); after gains, which lowers the relaxed floor
    ("cocontraction", 0.58, 0.66, 6),
    ("filter", 0.66, 0.90, 24),      # (0.66-1.00 until 2026-12-02, 0.58-1.00 2026-11-30, 0.74-1.00 before; not begun)
    # the joints' damping ratio, KD_RATIO 0.045 -> 0.03 s, split out of gains 2026-12-02: ~90M steps at
    # 0.03 after gains and the policy still did better on more (untrained, H 0.613: 0.045 lifted every gate,
    # run 0.24 -> 0.36, goto_opponent 0.46 -> 0.64, 80 vs 34 flips; 0.09 too much; runs/probe/human/diag/
    # diag10.py). Lower damping hurts training's noisy episodes 2-3x more than the policy (docs/body_pipeline.md
    # "Pacing"), so it goes last, behind the filter, with the most training on smooth targets behind it.
    ("damping", 0.90, 1.00, 8),
    # past the human body (added 2026-12-04, when H had reached 1): locked joints cost, Stage.posture_terms
    # "lock_knee" / "lock_elbow" (`lock_units`). The H 1 policy (scripts/lock_check.py,
    # runs/probe/lock/baseline_rise_c14.txt) landed ~1 in 8 of recover's and the run's footsteps on a
    # straight knee, the stop then taking up to ~160 N m, and hung its elbows within 3 deg of straight
    # 70-95% of the time in every stage but recover (zero actions hold both at ~20 deg). The effort cost
    # reads muscle torque, so a stop carrying the load was free.
    ("locks", 1.00, 1.08, 6),
]
TOP = FACTORS[-1][2]                 # the schedule's end: the pacer climbs to here
# factors written but out of the schedule (docs/body_pipeline.md "Deferred"): at their past
# whatever H is; `only=` still probes them
DEFERRED = [
    ("angle_floor", 0.0, 1.0, 8),    # the floor barely binds: our torque-angle curves are broad
    # MuJoCo armature, kept at 0.05 since 2026-11-29: a technical stage that limits no human movement.
    # It only weighs on the light joints (the swing foot's ankle +209% / +586%, shoulder rotation
    # +180%, neck twist, elbows; under 6% on hips, knees, spine), where it keeps our explicit joint PD
    # stable (kd * dt / I: ankle flex 7 at 0.05, 15 at 0.01; ~2 is the line), and an ankle at 0.05
    # still swings the foot 0.5 rad in ~40 ms on 50 N m. Its window (0.30-0.36, 20 steps) stalled
    # the pacer at ~a third (footwork). To reach 0.01, move the PD into MuJoCo actuators (implicit kv).
    ("armature", 0.0, 1.0, 20),
    # The PD's velocity target outside the jog, deferred 2026-11-30 (scheduled 0.30-0.60, 50 decisions,
    # 2026-11-26 to 2026-11-30); the jog's own share stays as trained. Its form, the finite-differenced
    # IK output, differentiates the policy's own 25 Hz foot-target dither (raw 10-13 m/s RMS, lag-1
    # autocorrelation -0.7; the gait's offsets and the IK are smooth): at share 0.5, ~410 N m of knee
    # torque and an untrained policy's success down 0.35-0.67 a stage. H stalled at 0.34-0.36 (share
    # ~0.15-0.2) for a day. The gait's planned velocity through the IK in its place is gentler (0.5:
    # -0.0 to -0.12) but costs 0.13-0.44 at 1.0 and hurts the run rung at any share, which loses only
    # -0.045 +- 0.06 without any velocity target (runs/probe/human/vel_probe.py, vel_stats.py). Without
    # it the PD trails a moving target by kd/kp (60 ms, 30 ms after gains), a delay that caps neither
    # force nor speed. To revisit: smooth the policy's targets first (a CAPS-style loss), then the
    # filtered target's own velocity.
    ("velocity", 0.0, 1.0, 50),
]

# reach: vmax multipliers and peak torques (pos, neg; N m, the 75 kg man's) at the goal
VMAX_GOAL = {"shoulder_flex": 30.0, "shoulder_abd": 30.0, "shoulder_rot": 120.0, "elbow": 50.0,
             "lumbar_flex": 20.0, "lumbar_lat": 20.0, "lumbar_twist": 25.0,
             "thoracic_flex": 20.0, "thoracic_lat": 20.0,
             "neck_flex": 15.0, "neck_lat": 15.0, "neck_twist": 15.0}
PEAK_GOAL = {"elbow": (90.0, 70.0), "shoulder_abd": (85.0, 110.0)}
# passive: MuJoCo joint damping (N m s/rad) at the goal, by joint group; armature: its own factor
DAMP_PAST, DAMP_BIG, DAMP_SMALL = 3.0, 1.0, 0.3
ARM_PAST, ARM_GOAL = 0.05, 0.01
SMALL_JOINTS = ("shoulder", "elbow", "neck")
# cocontraction: the cost's weight at the goal (per step, per unit of mean effort over the free level;
# ~-0.02 a step at the 2026-11-30 policy's tension, 1-4% of the rehearsed stages' reward per step,
# about twice the torque-based effort term) and the effort it leaves free (resting tone; the run
# rung's --trunk-floor 0.3, so the two don't pull against each other)
COCON_GOAL, COCON_FREE = 0.04, 0.3
# locks: knees, the straight stop's constraint torque over LOCK_TAU x mass / 75 kg (~107 N m on the 160 kg
# median), capped at LOCK_CAP, a unit per knee: ~1 for a stance knee on its stop, ~1.5 for the H 1 run's
# hard locked landings (p95 157 N m); elbows, (1 - angle / LOCK_ELBOW_FREE)^2 inside the last 8 deg, 1 an
# elbow dead straight (a brief touch at the end of a thrust costs little, an arm hung straight all along
# does). Weights at the goal per unit a step: both elbows straight cost 0.02, the cocontraction cost's
# goal; a locked stance knee 0.05
LOCK_TAU, LOCK_CAP, LOCK_ELBOW_FREE = 50.0, 3.0, math.radians(8.0)
LOCK_KNEE_GOAL, LOCK_ELBOW_GOAL = 0.05, 0.01
# ... and the hands' asked overreach (Wrestler.overreach: a target's distance past the arm's reach, a unit
# per LOCK_REACH m, linear, summed over both hands; added 2026-12-05). The elbow cost alone moved nothing in
# its first chunks: the H 1 policy asked its hands 18-21 cm past reach standing, walking and rising (8-9 cm in
# goto and the drills), where the IK holds the arm straight whatever the action does, so no nearby action
# was cheaper (the `bound` cost's case, in task space). 0.005 a unit: today's ~19 cm costs ~0.005 a step a
# hand, half the elbow cost's share; raise it if the hands don't come in within a chunk or two
LOCK_REACH, LOCK_REACH_GOAL = 0.2, 0.005


def lock_units(knee_tau, elbow_angle, mass_scale: float, overreach=(0.0, 0.0)) -> tuple[float, float, float]:
    """The locks cost's units before its weights: (knees, elbows, reach), each summed over both sides.
    knee_tau: N m on each knee's straight stop (averaged over the control step); elbow_angle: rad
    from straight; overreach: m each hand's asked target lies past reach."""
    k = np.minimum(np.asarray(knee_tau, float) / (LOCK_TAU * mass_scale), LOCK_CAP)
    e = np.maximum(1.0 - np.asarray(elbow_angle, float) / LOCK_ELBOW_FREE, 0.0) ** 2
    r = np.maximum(np.asarray(overreach, float), 0.0) / LOCK_REACH
    return float(np.sum(np.maximum(k, 0.0))), float(np.sum(e)), float(np.sum(r))


def lerp(a, b, t):
    return a + (b - a) * t


def glerp(a, b, t):
    """Geometric: every step of t cuts the same fraction (passive's damping and armature, which span
    10x; a linear lerp left the last steps cutting the most: 0.39 -> 0.3 on the arms in passive's last)."""
    if a <= 0.0 or b <= 0.0:
        return lerp(a, b, t)
    return a * (b / a) ** t


def levels(h: float) -> dict[str, float]:
    """Each factor's share at h (0 its past, 1 its goal); the deferred ones 0."""
    lv = {n: float(np.clip((h - a) / (b - a), 0.0, 1.0)) for n, a, b, _ in FACTORS}
    lv.update({n: 0.0 for n, _, _, _ in DEFERRED})
    return lv


def factor_at(h: float) -> tuple[str, float]:
    """The factor whose window h is in, and its step (width / decisions)."""
    for n, a, b, k in FACTORS:
        if h < b - 1e-9:
            return n, (b - a) / k
    n, a, b, k = FACTORS[-1]
    return n, (b - a) / k


@dataclass
class HumanBody:
    h: float
    lv: dict
    target_speed: np.ndarray            # m/s, hands, feet, head (the slew's base; the jog adds to the feet)
    filter_hz: float                    # the hands' and feet's two-pole cutoff
    aux_hz: float | None                # the head's and the angles' (None: unfiltered, as before)
    angle_speed: float                  # rad/s: foot angles, twist, gaze, pelvis pitch
    ik_step: float                      # rad per joint per IK iteration
    vel_share: float                    # the PD's velocity target outside the jog (the jog share's floor)
    kd_ratio: float
    effort_floor: float
    vmax_goal_share: float              # reach: 0..1 toward VMAX_GOAL / PEAK_GOAL
    act_rise: float                     # x the wrestler's own activation time
    act_fall: float
    length_floor: float
    damp_share: float                   # passive: 0..1 toward DAMP_BIG / DAMP_SMALL
    arm_share: float                    # armature: 0..1 toward ARM_GOAL
    cocon_w: float = 0.0                # cocontraction: the held-tension cost's weight (Stage.posture_terms)
    lock_knee_w: float = 0.0            # locks: the locked-knee and straight-elbow costs' weights (lock_units)
    lock_elbow_w: float = 0.0
    lock_reach_w: float = 0.0           # ... and the hands' asked overreach (Wrestler.overreach)


def body_at(h: float, only: str | None = None) -> HumanBody:
    """Every value at h; `only`: that factor alone at its share of h, the others at their past."""
    lv = levels(h)
    if only:
        if only not in lv:
            raise ValueError(f"no factor {only!r}: {list(lv)}")
        share = float(np.clip(h, 0.0, 1.0)) if any(n == only for n, *_ in DEFERRED) else lv[only]
        lv = {k: (share if k == only else 0.0) for k in lv}
    t = lv["technical"]
    head = lerp(1.5, 15.0, t)
    return HumanBody(
        h=float(h), lv=lv,
        target_speed=np.array([15.0, 15.0, 15.0, 15.0, head]),
        filter_hz=lerp(8.0, 18.0, lv["filter"]),
        aux_hz=None if t <= 0.0 else math.exp(lerp(math.log(50.0), math.log(18.0), t)),
        angle_speed=lerp(6.0, 30.0, t),
        ik_step=lerp(0.15, 0.4, t),
        vel_share=lv["velocity"],
        kd_ratio=lerp(0.06, 0.045, lv["gains"]) + lerp(0.0, -0.015, lv["damping"]),
        effort_floor=lerp(0.2, 0.05, lv["gains"]),
        vmax_goal_share=lv["reach"],
        act_rise=lerp(1.0, 0.4, lv["activation"]),      # 30 -> 12 ms
        act_fall=lerp(1.0, 1.5, lv["activation"]),      # 30 -> 45 ms
        length_floor=lerp(0.25, 0.15, lv["angle_floor"]),
        damp_share=lv["passive"],
        arm_share=lv["armature"],
        cocon_w=COCON_GOAL * lv["cocontraction"],
        lock_knee_w=LOCK_KNEE_GOAL * lv["locks"],
        lock_elbow_w=LOCK_ELBOW_GOAL * lv["locks"],
        lock_reach_w=LOCK_REACH_GOAL * lv["locks"],
    )


def damping_goal(joint_name: str) -> float:
    """The ankles keep theirs: a human ankle in stance damps ~0.03 N m s/rad per kg (Rouse et al.
    2014), ~5 for these bodies, and on the foot's light inertia MuJoCo's implicit damping is what
    keeps the stiff PD from chattering once activation is fast (runs/probe/human/hold.py)."""
    if joint_name.startswith("ankle"):
        return DAMP_PAST
    return DAMP_SMALL if joint_name.startswith(SMALL_JOINTS) else DAMP_BIG


# ---------------------------------------------------------------------------------------
# state file

def state_path(wrestler: str) -> str:
    from . import run_dirs
    return os.path.join(run_dirs.LIVE, f"{wrestler}_human.json")


def load(path: str) -> dict | None:
    if not path or not os.path.exists(path):
        return None
    with open(path) as f:
        return json.load(f)


def save(path: str, state: dict):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=1)
    os.replace(tmp, path)


def use_state(wrestler: str | None) -> str | None:
    """Point this process's SumoEnvs (and the processes it starts) at a ladder wrestler's
    schedule state, if it has one: SUMO_HUMAN_STATE, read by SumoEnv at construction."""
    p = state_path(wrestler) if wrestler else None
    if p and os.path.exists(p):
        os.environ["SUMO_HUMAN_STATE"] = p
        return p
    return None


def level_of(path_or_wrestler: str | None) -> float | None:
    """The schedule's level from its file (a path, or a ladder wrestler's name); None if none."""
    if not path_or_wrestler:
        return None
    p = path_or_wrestler if path_or_wrestler.endswith(".json") else state_path(path_or_wrestler)
    st = load(p)
    return None if st is None else float(st["level"])


# ---------------------------------------------------------------------------------------
# pacing

@dataclass
class Pacer:
    """H moves by the rehearsed stages' success (docs/body_pipeline.md "Pacing").

    `add(stage, ok)` per finished rehearsal episode begun at the current level; `decide(rung)`
    once `ready()`: +1 / -1 / 0 step, given the rung's own difficulty now. A stage's reference is
    its rate over its first `ref_episodes` episodes (several decision windows: one window's 20-40
    episodes a stage drew references up to 0.26 too high on 2026-11-27, R then averaging 0.77 at
    an unchanged body); a stage counts in R once its reference is complete.

    Brakes (2026-11-27, after a night bouncing 0.21 <-> 0.23 while the run rung lost most of its
    success): the rung's difficulty is judged against its high water since the last down move
    (`rung_ref`), not only since the last move; a down move holds ups for `settle` decisions;
    a hard fall (R under `hard`, or the rung `2 x rung_slack` under its reference) goes back to
    the start of the factor's window (or a step below it, at the start) and holds `2 x settle`;
    and the ladder's chunk evals can `brake()` it too (forgotten forward stages, the rung's
    eval significantly worse than its champion's).

    Hold-only (2026-11-30, `backslide` False, the default): none of that moves the level down.
    Under `up` it holds; a hard fall or a brake holds too (a brake still holds ups). Why: at one
    level R swings ~0.5-1.1 between windows, so the down moves mostly turned noise into a random
    walk round R ~0.8 (overnight 2026-11-29: 0.342 -> 0.360 -> 0.342 -> 0.354, then one window at
    R 0.49 back to the window's start, 0.300), taking the policy away from the body it had to
    learn. A step is small and the domain smooth, so a policy failing somewhat more still sees
    plenty of success to learn from; and a factor it can't learn (the velocity target's dither,
    2026-11-30) shows as a hold with R sliding, not hidden in hunting. `backslide=True` restores
    the rules above.

    Judged (2026-11-30, `judge` "det", train.py --human-judge det): the success read is the
    judge envs' deterministic episodes (the policy's mean action), not the rehearsing workers'
    sampled ones. At the stall (H 0.41, gains lowering the damping) the sampled episodes'
    success had fallen to 1-6% on crouch_walk / goto_facing / walk_perturbed / harder_perturbed
    while the deterministic policy kept 0.43-0.77, nearly what it had with the damping held
    (runs/probe/human/gains_probe.py): R had come to measure the body's tolerance of exploration
    noise. Deterministic rates are higher and steadier, so a decision reads fewer episodes
    (`JUDGED`). Each judge keeps its own references (`state` "judge", the other's under
    "refs_by"), so a switch retakes them at the level it switches at."""
    JUDGED = {"per_decision": 150, "min_stage": 8, "ref_episodes": 50}   # (judge "det")
    level: float = 0.0
    high_water: float = 0.0
    refs: dict = field(default_factory=dict)
    ref_n: dict = field(default_factory=dict)    # episodes in each reference so far
    history: list = field(default_factory=list)
    per_decision: int = 600            # rehearsal episodes a decision reads (300 until 2026-11-28: R swung
                                       # 0.62-1.10 at one level, H bouncing 0.275 <-> 0.300 on noise)
    min_stage: int = 40                # a stage's episodes before it counts
    ref_episodes: int = 150            # a stage's episodes its reference averages
    up: float = 0.85                   # (0.9 until 2026-11-29: armature and velocity both sat at R
                                       # ~0.80-0.90 a few steps in, ups only on lucky draws, ~1 net step a chunk)
    down: float = 0.75
    cap: float = 1.2
    backslide_steps: int = 5
    hard: float = 0.6
    rung_slack: float = 0.03
    settle: int = 2                    # (3 until the window doubled: holds now last ~1.3x as long)
    backslide: bool = False            # (True until 2026-11-30: down moves, hard falls and brakes lowered H)
    judge: str = "sampled"             # what R reads: "sampled" (training's own episodes) or "det"
    refs_by: dict = field(default_factory=dict)   # the other judge's references, kept for a switch back
    rung_at_move: float | None = None
    rung_ref: float | None = None
    hold_ups: int = 0
    _res: dict = field(default_factory=dict)

    @classmethod
    def from_state(cls, st: dict | None, **kw) -> "Pacer":
        if kw.get("judge") == "det":
            kw = {**cls.JUDGED, **kw}
        p = cls(**kw)
        if st:
            p.level, p.high_water = float(st["level"]), float(st.get("high_water", st["level"]))
            p.history = list(st.get("history", []))
            p.refs_by = {k: dict(v) for k, v in st.get("refs_by", {}).items()}
            refs, ref_n = dict(st.get("refs", {})), dict(st.get("ref_n", {s: p.ref_episodes for s in st.get("refs", {})}))
            was = st.get("judge", "sampled")
            if was != p.judge:              # another judge's references: kept aside, this one's back if it had some
                if refs:
                    p.refs_by[was] = {"refs": refs, "ref_n": ref_n}
                mine = p.refs_by.pop(p.judge, {})
                refs, ref_n = dict(mine.get("refs", {})), dict(mine.get("ref_n", {}))
            p.refs, p.ref_n = refs, ref_n
            p.rung_ref, p.hold_ups = st.get("rung_ref"), int(st.get("hold_ups", 0))
        return p

    def state(self) -> dict:
        return {"level": round(self.level, 6), "high_water": round(self.high_water, 6),
                "judge": self.judge, "refs": self.refs, "ref_n": self.ref_n, "refs_by": self.refs_by,
                "history": self.history, "rung_ref": self.rung_ref, "hold_ups": self.hold_ups,
                "levels": {k: round(v, 3) for k, v in levels(self.level).items()}}

    def add(self, stage: str, ok: bool):
        self._res.setdefault(stage, []).append(bool(ok))

    def n(self) -> int:
        return sum(len(v) for v in self._res.values())

    def ready(self) -> bool:
        return self.n() >= self.per_decision

    def ratio(self) -> tuple[float | None, dict]:
        rates = {s: float(np.mean(v)) for s, v in self._res.items() if len(v) >= self.min_stage}
        if not self.refs:
            return None, rates
        num = den = 0.0
        for s, r in rates.items():
            ref = self.refs.get(s)
            if ref is None or ref < 0.1 or self.ref_n.get(s, 0) < self.ref_episodes:
                continue                       # (too few successes to read a ratio from, or still taking it)
            k = len(self._res[s])
            num += k * min(r / ref, self.cap)
            den += k
        return (num / den if den else None), rates

    def decide(self, rung_difficulty: float | None) -> tuple[int, float | None, dict]:
        """After ready(): the move (+1 up, -1 down, 0 hold, 2 references still being taken), R and
        the rates. Clears the window."""
        R, rates = self.ratio()
        counts = {s: len(v) for s, v in self._res.items()}
        self._res = {}
        rd = rung_difficulty
        for st, r in rates.items():         # references still being taken: an episode-weighted running mean
            k0 = self.ref_n.get(st, 0)
            if k0 < self.ref_episodes:
                k = counts[st]
                self.refs[st] = round((self.refs.get(st, 0.0) * k0 + r * k) / (k0 + k), 4)
                self.ref_n[st] = k0 + k
        if R is None and not any(k >= self.ref_episodes for k in self.ref_n.values()):
            self.rung_at_move = self.rung_ref = rd     # (no reference complete yet)
            return 2, None, rates
        if rd is not None and (self.rung_ref is None or rd > self.rung_ref):
            self.rung_ref = rd               # (its high water since the last down move)
        dipped = rd is not None and self.rung_at_move is not None and rd < self.rung_at_move - 1e-6
        under = 0.0 if rd is None or self.rung_ref is None else self.rung_ref - rd
        _, step = factor_at(self.level)
        held = self.hold_ups > 0
        self.hold_ups = max(0, self.hold_ups - 1)
        if not self.backslide:
            if R is not None and R >= self.up and not dipped and not held and self.level < TOP:
                self.level = min(TOP, self.level + step)
                self.high_water = max(self.high_water, self.level)
                self.rung_at_move = rd
                return 1, R, rates
            return 0, R, rates
        if (R is not None and R < self.hard) or under > 2 * self.rung_slack + 1e-9:
            new = self.window_start(self.level)
            if new > self.level - 1e-9:
                new = max(0.0, self.level - step)
            move = -1 if new < self.level - 1e-9 else 0
            self.level, self.hold_ups = new, 2 * self.settle
        elif (R is not None and R < self.down) or under > self.rung_slack + 1e-9:
            floor = max(0.0, self.high_water - self.backslide_steps * factor_at(self.high_water)[1])
            new = min(self.level, max(floor, self.level - step))    # (never up to the floor)
            move = -1 if new < self.level - 1e-9 else 0
            self.level, self.hold_ups = new, self.settle
        elif R is not None and R >= self.up and not dipped and not held and self.level < TOP:
            self.level = min(TOP, self.level + step)
            move = 1
        else:
            move = 0
        self.high_water = max(self.high_water, self.level)
        if move:
            self.rung_at_move = rd
        if move == -1:
            self.rung_ref = rd               # judged afresh from here
        return move, R, rates

    @staticmethod
    def window_start(h: float) -> float:
        """The start of the window of the factor h is in."""
        for n, a, b, k in FACTORS:
            if h < b - 1e-9:
                return a
        return FACTORS[-1][1]

    def brake(self, why: str, hold: int | None = None) -> float:
        """The ladder's chunk evals say the policy is losing ground: back to the start of the
        factor's window (a step below if already there), ups held. Returns the new level.
        Hold-only (`backslide` False): the level stays, ups held."""
        if not self.backslide:
            self.hold_ups = 4 * self.settle if hold is None else hold
            self.rung_ref = self.rung_at_move = None
            self.history.append([f"held: {why}", round(self.level, 6)])
            return self.level
        new = self.window_start(self.level)
        if new > self.level - 1e-9:
            new = max(0.0, self.level - factor_at(self.level)[1])
        self.level = new
        self.hold_ups = 4 * self.settle if hold is None else hold
        self.rung_ref = self.rung_at_move = None
        self.history.append([f"brake: {why}", round(new, 6)])
        return new


def progress_bar(path: str) -> dict | None:
    """The schedule as a side bar under the live viewer's chunk / budget bars
    (`train_info.side_bars`): the level as the fill, a tick at each factor's window.
    None once the level reaches the schedule's end (TOP): nothing left to show."""
    st = load(path)
    if st is None:
        return None
    h = float(st["level"])
    if h >= TOP - 1e-9:
        return None
    name, _ = factor_at(h)
    lv = levels(h)
    done = [n for n, *_ in FACTORS if lv[n] >= 1.0]
    to_go = [n for n, *_ in FACTORS if lv[n] < 1.0 and n != name]
    win = next((a, b) for n, a, b, _ in FACTORS if n == name)
    tip = (f"Humanization (sumo/human.py, docs/body_pipeline.md): body level H {h:.3f} of {TOP:g} (1: the human body) "
           f"(high water {float(st.get('high_water', h)):.3f}).\n"
           f"Now: {name} {int(100 * lv[name])}% (its window {win[0]:.2f}-{win[1]:.2f}).\n"
           + (f"Done: {', '.join(done)}.\n" if done else "")
           + (f"Still to go: {', '.join(to_go)}.\n" if to_go else ""))
    moves = [e for e in st.get("history", []) if isinstance(e[0], (int, float))]
    if len(moves) >= 2:
        last = next((i for i in range(len(moves) - 1, 0, -1) if moves[i][1] != moves[i - 1][1]), None)
        if last is not None:
            tip += (f"Last moved {moves[last - 1][1]:.3f} -> {moves[last][1]:.3f} "
                    f"at {moves[last][0] / 1e6:.0f}M steps.\n")
    tip += "The pacer moves it by the rehearsed stages' success, one step a decision."
    return {"key": "human", "frac": h / TOP, "color": "mint", "tip": tip,
            "ticks": [b / TOP for _, _, b, _ in FACTORS[:-1]]}


def main():
    """python -m sumo.human --show WRESTLER | --start WRESTLER | --set WRESTLER LEVEL | --table"""
    import argparse
    ap = argparse.ArgumentParser(description=main.__doc__)
    ap.add_argument("--show", metavar="WRESTLER")
    ap.add_argument("--start", metavar="WRESTLER", help="begin the schedule at level 0 (the ladder picks it up "
                                                        "at its next start)")
    ap.add_argument("--set", nargs=2, metavar=("WRESTLER", "LEVEL"), help="move the level by hand (keeps references)")
    ap.add_argument("--table", action="store_true", help="every factor's values at a few levels")
    a = ap.parse_args()
    if a.table:
        for h in (0.0, 0.08, 0.16, 0.24, 0.4, 0.56, 0.72, 0.86, 1.0, 1.04, TOP):
            b = body_at(h)
            print(f"h {h:.2f}: head {b.target_speed[4]:.1f} m/s, filter {b.filter_hz:.1f} Hz, aux "
                  f"{'-' if b.aux_hz is None else f'{b.aux_hz:.0f} Hz'}, angles {b.angle_speed:.0f} rad/s, "
                  f"IK {b.ik_step:.2f}, vel {b.vel_share:.2f}, kd {b.kd_ratio:.3f}, floor {b.effort_floor:.2f}, "
                  f"reach {b.vmax_goal_share:.2f}, act x{b.act_rise:.2f}/x{b.act_fall:.2f}, len {b.length_floor:.2f}, "
                  f"passive {b.damp_share:.2f} armature {b.arm_share:.2f} cocon {b.cocon_w:.3f}, "
                  f"locks {b.lock_knee_w:.3f} / {b.lock_elbow_w:.3f} / {b.lock_reach_w:.3f}")
    if a.start:
        p = state_path(a.start)
        if os.path.exists(p):
            raise SystemExit(f"{p} exists (level {level_of(p):.3f}); --set moves it")
        save(p, Pacer().state())
        print(f"{p}: level 0 (the ladder picks it up at its next start)")
    if a.set:
        p = state_path(a.set[0])
        pc = Pacer.from_state(load(p))
        pc.level = float(a.set[1])
        pc.high_water = max(pc.high_water, pc.level)
        pc.history.append(["by hand", pc.level])
        save(p, pc.state())
        print(f"{p}: level {pc.level:.3f}")
    if a.show:
        st = load(state_path(a.show))
        print(json.dumps(st, indent=1) if st else f"no schedule for {a.show}")


if __name__ == "__main__":
    main()
