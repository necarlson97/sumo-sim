"""Lift lab: the best scripted belt lift (tsuri) for each pair of bodies, found by
CMA-ES, recorded as replays for the viewer (`res://lift_lab.tscn`).

A scripted lifter (A) starts chest to chest with the drill dummy (B: the
stand_perturbed policy, as in the `drills_advanced` rung) and runs a fixed plan shaped by
the knobs below: reach for the belt at (grip_y, grip_wrap, grip_z), sink by `sink`
while taking it, then over `lift_time` raise the hands by `rise` and pull them in
by `pull`, drive the hips to `height_end`, tilt the pelvis by `pitch` and lean the
head back by `lean_back` (the belly under them, the spine taking the load).

Score: how much of B's weight A carries (`strategies.SlotTracker` `carried`:
Newton on B's whole body, so B's own fall reads 0), the mean over the best 1 s,
plus the time B spends off the clay held up (capped at 1 s), less 0.3 if A falls.
`--goal over` scores the drill's own win instead (raise them, they land first, not on their feet:
DrillsAll's `lift_win_*`), plus 0.5 x their rise (to 15 cm) and 0.3 x how much weight came off their feet,
plus 0.5 x the hands' share on the belt from the gather's end (a win holding no belt, under 0.25, counts 0.3
not 1), less 0.5 if A falls; every result names what the hands held ("NO BELT (arm 0.89)"); `--drill` makes B the rung's unhelped lift statue (braced, anchored, no assist) with
the drill's end rules (stall included).

    .venv\\Scripts\\python.exe scripts\\lift_lab.py --search [--set core] [--pairs core|diag|all|A:B,..] [--gens 20] [--procs 6]
    .venv\\Scripts\\python.exe scripts\\lift_lab.py --record          # replays of the best found
    .venv\\Scripts\\python.exe scripts\\lift_lab.py --show A:B        # print one pair's run, step by step

Bodies: the eval bodies by name (median, giant, tiny, tall_light, short_heavy), or
`pNN`: height and weight both at the league's NNth percentile (p0 is tiny, p100 giant,
p50 median). Pair lists: `core` (the default) lifts with p10 and p90 against p0 and
p75, lifts that should work for most wrestlers without chasing the 3-sigma extremes;
`diag` / `all` use the eval bodies.

Each `--set NAME` (default core) is its own folder, runs/lift_lab/<NAME>/ (the eval-body
search is the `extremes` set). Writes `runs/lift_lab/<set>/best.json` (per pair: knobs, score, carried peak and air
time; merged, so searches of different pairs add up) and, with --record,
`<lifter>__<lifted>.json` replays (meta "lift_lab": the knobs and
the per-frame carried share) plus `index.json` there, for the viewer.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# The ladder's body by default: its $SUMO_* switches (runs/ab_queue/switches.json), read before any sumo
# import since body modules read them at import; a variable already set in the environment wins.
_SW = os.path.join(ROOT, "runs", "ab_queue", "switches.json")
if os.path.exists(_SW):
    with open(_SW) as _fh:
        for _k, _v in json.load(_fh).items():
            os.environ.setdefault(_k, str(_v))

OUT =os.path.join(ROOT, "runs", "lift_lab", "core")
BEST = os.path.join(OUT, "best.json")


def use_set(name: str):
    global OUT, BEST
    OUT = os.path.join(ROOT, "runs", "lift_lab", name)
    BEST = os.path.join(OUT, "best.json")
SECONDS = 4.0

# name: (lo, hi, start)
KNOBS = {
    "gap": (-0.15, 0.15, 0.03),     # m between the trunks at the start, past touching (`_place`; before 2026-12-14 past both belts' radii);
                                    # < 0 (2026-12-16): starts them pressed belly to belly, that far into each other
    "grip_y": (0.0, 1.0, 0.8),      # along the belt's front, centre (0) to the side (1)
    "grip_wrap": (0.0, 2.2, 0.6),   # rad round the belt's side toward its back
    "grip_z": (-0.08, 0.08, 0.0),   # m up the belt
    "sink": (-1.0, 0.3, -0.5),      # hip height action while taking the belt
    "t_gather": (0.4, 1.5, 0.9),    # s before the lift starts
    "rise": (0.0, 0.8, 0.35),       # m the hands rise over the lift (to 0.6 until 2026-12-17: the plans sat at it)
    "pull": (-0.1, 0.35, 0.1),      # m the hands come in toward my chest
    "lift_time": (0.3, 2.0, 1.0),   # s the lift takes
    "pitch": (-1.0, 1.0, -0.6),     # pelvis pitch action at the top (< 0 tilts back)
    "height_end": (-0.5, 1.0, 0.8), # hip height action at the top
    "lean_back": (0.0, 0.6, 0.15),  # m the head target goes back at the top (0.4 until 2026-12-14: the `over` plans sat at it)
    "reach_pitch": (0.0, 1.0, 0.0), # pelvis pitch action while gathering (> 0 tips forward: shoulders over the belly to reach
                                    # the belt), easing into `pitch` over the lift (2026-12-14: p90 fell ~20 cm short)
    "thrust": (0.0, 0.3, 0.0),      # m the feet targets go back under me over the lift (2026-12-17): the hips driven forward
                                    # over the feet, my belly under theirs as the fulcrum (a tsuri's hip thrust)
}
NAMES = list(KNOBS)
LO = np.array([KNOBS[k][0] for k in NAMES])
HI = np.array([KNOBS[k][1] for k in NAMES])
START = np.array([KNOBS[k][2] for k in NAMES])


def to_knobs(u) -> dict:
    """CMA's unit cube (0..1 per knob) -> knob values."""
    return {k: float(v) for k, v in zip(NAMES, LO + np.clip(u, 0.0, 1.0) * (HI - LO))}


def to_unit(knobs: dict) -> np.ndarray:
    """(knobs a plan lacks, from before they existed, take their START)"""
    return (np.array([knobs.get(k, KNOBS[k][2]) for k in NAMES]) - LO) / (HI - LO)


def bodies() -> dict:
    from sumo import roster as R
    return {n: R.size_athlete(hz, wz, name=n) for n, hz, wz in R.eval_bodies(1.0)}


def body(name: str):
    """An eval body by name, or `pNN`: both height and weight at the NNth percentile."""
    from statistics import NormalDist
    from sumo import roster as R
    if name in bodies():
        return bodies()[name]
    if not (name.startswith("p") and name[1:].isdigit()):
        raise SystemExit(f"unknown body {name!r}: an eval body or pNN")
    p, zm = int(name[1:]) / 100.0, R.POP.z_max
    z = -zm if p <= 0 else zm if p >= 1 else max(-zm, min(zm, NormalDist().inv_cdf(p)))
    return R.size_athlete(z, z, name=name)


def pairs_for(spec: str) -> list[tuple[str, str]]:
    names = [n for n in bodies()]
    if spec == "core":
        return [(a, b) for a in ("p10", "p90") for b in ("p0", "p75")]
    if spec == "all":
        return [(a, b) for a in names for b in names]
    if spec == "diag":
        return ([(n, n) for n in names] + [("tiny", "median"), ("median", "giant"), ("tiny", "giant"),
                                           ("median", "tiny"), ("giant", "median")])
    return [tuple(p.split(":")) for p in spec.split(",")]


class Lift:
    """One pair in one env: run a plan, score it, optionally record it."""

    def __init__(self, lifter: str, lifted: str, record: bool = False, opts: dict | None = None):
        from sumo.env import SumoEnv
        from sumo.stages import Drills, DrillsAll
        from sumo.wrestler import A_GRIP
        self.names = (lifter, lifted)
        self.opts = opts = dict(opts or {})
        self.env = SumoEnv("drills_advanced", athletes=[body(lifter), body(lifted)], record=record)
        lab = self
        drill = bool(opts.get("drill"))
        # --drill: B is drills_advanced's lift statue exactly as unhelped training has it (DrillsAll: braced,
        # anchored, no assist, no script) and the episode ends by the drill's own rules (`lift_win_*`, stall)
        Base = DrillsAll if drill else Drills

        class LiftStage(Base):
            name = "lift_lab"
            slots = ("lift",)
            own_share = 0.0
            shikiri_share = advance_share = hand_hold = 0.0
            strength = 1.0
            if drill:
                lift_active, lift_apart, lift_script, lift_plan = 0.0, 1.0, 0.0, None
                force_helped = False

            def draw_type(self, rng):
                return "lift"

            def reset(self, env, rng):
                super().reset(env, rng)
                lab._place(env)

            def opponent_action(self, env):
                # --dummy statue: B holds its standing pose, hands open (nothing of its own to muddy
                # the lift); policy: the drill dummy as the rung has it
                if lab.opts.get("dummy", "policy") == "statue" and not drill:
                    a = env.opp.hold_action()
                    a[A_GRIP] = -1.0
                    return a
                return super().opponent_action(env)

        st = LiftStage()
        for key, val in (opts.get("stage_set") or {}).items():   # --stage-set attr=value (a try-out on the stage)
            setattr(st, key, type(getattr(st, key))(val) if not isinstance(getattr(st, key), bool) else val in ("1", "true", "True"))
        self.env.stages, self.env.stage = [st], st
        k = float(opts.get("plush", 1.0))
        if k != 1.0:
            # --plush K (2026-12-16, try-out, not the body's): both wrestlers' belly and chest contacts K times as soft
            # (timeconst x K) and K times as deep before they firm up (solimp width x K), so trunks can press into
            # each other; a contact mixes its two geoms' values, so belly on belly gets all of it
            m = self.env.model
            for w in self.env.wrestlers:
                for part in ("abdomen", "chest"):
                    g = m.geom(w.p + part).id
                    m.geom_solref[g, 0] *= k
                    m.geom_solimp[g, 2] *= k
        self._fat_base = None
        m = self.env.model
        trunk = ("abdomen", "chest", "mawashi")
        self._trunks = [set(m.geom(w.p + n).id for n in trunk) for w in self.env.wrestlers]
        self.knobs = dict(zip(NAMES, START))

    def _fat_numbers(self) -> dict:
        """Per wrestler and FAT_PARTS part: (fat layer m, effective contact mass kg toward the other one)."""
        env = self.env
        m, d = env.model, env.data
        out = {}
        for i, w in enumerate(env.wrestlers):
            o = env.wrestlers[1 - i]
            u = d.xpos[o.b["pelvis"]] - d.xpos[w.b["pelvis"]]
            u[2] = 0.0
            u /= max(np.linalg.norm(u), 1e-9)
            h = fat_layer(m, w)
            out[w.p] = {part: (h[part], contact_mass(m, d, w, part, u)) for part in FAT_PARTS}
        return out

    def _fat_soften(self):
        """--fat-soft: each wrestler's belly and chest solref / solimp from their fat layer (see FAT_RHO's note),
        set from the tissue table's values (kept on first use) at each placement."""
        m = self.env.model
        if self._fat_base is None:
            self._fat_base = {g: (m.geom_solref[g].copy(), m.geom_solimp[g].copy())
                              for w in self.env.wrestlers for g in (m.geom(w.p + p).id for p in FAT_PARTS)}
        ref = _fat_ref()["a_"]
        nums = self._fat_numbers()
        self.fat_info = {}
        for w in self.env.wrestlers:
            for part in FAT_PARTS:
                g = m.geom(w.p + part).id
                (h, me), (h0, m0) = nums[w.p][part], ref[part]
                s_ = h / h0
                sr, si = self._fat_base[g]
                m.geom_solref[g, 0] = max(0.01, sr[0] * float(np.sqrt(s_ * me / m0)))
                m.geom_solimp[g, 2] = max(0.004, si[2] * s_)
                self.fat_info[w.p + part] = {"fat_cm": round(100 * h, 1), "mass": round(me, 1), "s": round(s_, 2),
                                             "tc": round(float(m.geom_solref[g, 0]), 4), "width": round(float(m.geom_solimp[g, 2]), 4)}

    def _place(self, env):
        A, B, d, m = env.me, env.opp, env.data, env.model
        ra = float(m.geom_size[m.geom(A.p + "mawashi").id][0])
        rb = float(m.geom_size[m.geom(B.p + "mawashi").id][0])
        sep = ra + rb + self.knobs["gap"]
        k = float(self.opts.get("strength", 1.0))
        if k != 1.0:
            # --strength K: A's muscles (peaks, and the PD's stiffness that follows them) and grip x K,
            # B untouched: how strong the lifter must be, through the real control chain. Set from the
            # tune's values each episode (the tune is applied once, at the env's build)
            if not hasattr(self, "_a_peak"):
                self._a_peak, self._a_kp = A.muscles.peak.copy(), A.kp_full.copy()
            A.muscles.peak = self._a_peak * k
            A.muscles.effort_w = A.muscles.peak / A.muscles.peak.sum()
            A.kp_full = self._a_kp * k
        A.grip_scale = k
        # placed by contact (2026-12-14): the belts' radii put heavy bodies' bellies inside each other (p90's
        # wider than its belt), which burst them apart at any gap under ~0.2, so the search parked `gap` at its top.
        # Now the trunks are pushed apart until no A-B contact is deeper than 1 cm, then `gap` is added
        import mujoco
        ga, gb = set(int(g) for g in A.geoms), set(int(g) for g in B.geoms)
        base = ra + rb - 0.15
        for _ in range(60):
            A.set_pose(d, xy=(-0.5 * base, 0.0), yaw=0.0)
            B.set_pose(d, xy=(0.5 * base, 0.0), yaw=np.pi)
            mujoco.mj_forward(m, d)
            deep = any(c.dist < -0.01 and ((c.geom1 in ga and c.geom2 in gb) or (c.geom1 in gb and c.geom2 in ga))
                       for c in d.contact[:d.ncon])
            if not deep:
                break
            base += 0.01
        sep = base + self.knobs["gap"]
        self.touch_sep = base
        if self.opts.get("fat_soft"):
            A.set_pose(d, xy=(-0.5 * base, 0.0), yaw=0.0)
            B.set_pose(d, xy=(0.5 * base, 0.0), yaw=np.pi)
            mujoco.mj_forward(m, d)
            self._fat_soften()
        A.set_pose(d, xy=(-0.5 * sep, 0.0), yaw=0.0)
        B.set_pose(d, xy=(0.5 * sep, 0.0), yaw=np.pi)

    def action(self, t: float) -> np.ndarray:
        from sumo.wrestler import A_EFFORT, A_GRIP, A_HEIGHT, A_PELVIS
        k, env = self.knobs, self.env
        d, A, B, m = env.data, env.me, env.opp, env.model
        o, Rh, _ = A.heading(d)
        gid = m.geom(B.p + "mawashi").id
        rad, half = float(m.geom_size[gid][0]), float(m.geom_size[gid][1])
        Rb = d.xmat[B.b["pelvis"]].reshape(3, 3)
        pb = d.xpos[B.b["pelvis"]]
        lift = float(np.clip((t - k["t_gather"]) / k["lift_time"], 0.0, 1.0))
        toward = o - pb
        toward[2] = 0.0
        toward /= max(np.linalg.norm(toward), 1e-6)
        tg = A.targets_local.copy()
        w = k["grip_wrap"]
        for h, s in ((0, 1.0), (1, -1.0)):      # my left hand to their right side (they face me)
            if self.latched is not None:
                p = self.latched[h]
            else:
                local = np.array([0.85 * rad * np.cos(w), -s * (k["grip_y"] * half + 0.85 * rad * np.sin(w)),
                                  -0.02 + k["grip_z"]])
                p = pb + Rb @ local
            p = p + lift * (np.array([0.0, 0.0, k["rise"]]) + k["pull"] * toward)
            tg[h] = (p - o) @ Rh
        if self.head0 is None:
            self.head0 = A.targets_local[4].copy()
        tg[4] = self.head0 + lift * np.array([-k["lean_back"], 0.0, 0.0])
        if self.feet0 is None:
            self.feet0 = A.targets_local[2:4].copy()
        tg[2:4] = self.feet0 + lift * np.array([-k.get("thrust", 0.0), 0.0, 0.0])
        saved = A.targets_local
        A.targets_local = tg
        a = A.hold_action()
        A.targets_local = saved
        a[A_EFFORT] = 1.0
        a[A_GRIP] = 1.0 if t > 0.2 else -1.0
        a[A_HEIGHT] = k["sink"] + lift * (k["height_end"] - k["sink"])
        a[A_PELVIS] = k.get("reach_pitch", 0.0) * (1.0 - lift) + k["pitch"] * lift
        return a

    def run(self, knobs: dict, seconds: float = SECONDS, verbose: bool = False, seed: int = 0) -> dict:
        self.knobs = dict(knobs)
        env = self.env
        env.reset(seed=seed)
        self.latched, self.head0, self.feet0 = None, None, None
        A, tr = env.me, env.stage.tracker
        carried, air, a_fell, b_fell, kim = [], [], False, False, None
        from sumo.strategies import ground_force
        B = env.opp
        b_feet = set(int(g) for g in B.foot_geoms)
        mg_b = B.body.mass * 9.81
        feet_load, success = [], False
        # what each hand holds (kimarite's PARTS by B's body), counted from the gather's end (t_gather), when the
        # lift starts: 2026-12-15, p90 lifting p0 on the new body won nothing holding B's upper arms, and nothing
        # in the score told the search it had missed the belt
        from sumo.kimarite import PARTS, _part
        m = env.model
        part_of = {}
        held = {}                                   # part name (or "none") -> hand-steps
        lift_steps = 0
        press = 0.0                                 # m, the deepest trunk-into-trunk contact (A's belly, chest or belt in B's)
        ta, tb = self._trunks
        for _ in range(int(seconds / env.dt)):
            if self.latched is None and all(g.active for g in A.grips):
                self.latched = np.array([env.data.site_xpos[A.site[s]].copy() for s in ("hand_l", "hand_r")])
            t_air = tr.t_air
            _, _, term, trunc, info = env.step(self.action(env.t))
            carried.append(tr.carried)
            air.append(tr.t_air > t_air)
            feet_load.append(ground_force(env, b_feet) / mg_b)
            dd = env.data
            for c in dd.contact[:dd.ncon]:
                if (c.geom1 in ta and c.geom2 in tb) or (c.geom1 in tb and c.geom2 in ta):
                    press = max(press, -float(c.dist))
            if env.t >= self.knobs["t_gather"]:
                lift_steps += 1
                for g in A.grips[:2]:
                    if g.active and g.body >= 0:
                        if g.body not in part_of:
                            nm = m.body(g.body).name
                            k_ = _part(nm[len(B.p):]) if nm.startswith(B.p) else -1
                            part_of[g.body] = PARTS[k_] if k_ >= 0 else "other"
                        name = part_of[g.body]
                    else:
                        name = "none"
                    held[name] = held.get(name, 0) + 1
            if verbose and len(carried) % 10 == 0:
                print(f"  t={env.t:4.2f} carried={tr.carried:5.2f} grips={sum(g.active for g in A.grips)} "
                      f"air={tr.t_air:.2f}")
            if term or trunc:
                a_fell, b_fell = bool(info.get("loss")), info.get("win") is not None and not info.get("loss")
                kim = info.get("kimarite")
                if self.opts.get("drill"):
                    from sumo import difficulty as difficulty_mod
                    success = bool(difficulty_mod.episode_success("drills_advanced", term, trunc, info))
                break
        c = np.array(carried)
        n1 = int(round(1.0 / env.dt))
        best1 = float(np.convolve(c, np.ones(n1) / n1, "valid").max()) if len(c) >= n1 else float(c.mean())
        air_s = float(tr.t_air)
        score = best1 + min(air_s, 1.0) - (0.3 if a_fell else 0.0)
        # unweighting: 1 - the least share of their weight on their feet over any 0.3 s (mean)
        n3 = max(1, int(round(0.3 / env.dt)))
        fl = np.array(feet_load) if feet_load else np.ones(1)
        unweight = float(np.clip(1.0 - (np.convolve(fl, np.ones(n3) / n3, "valid").min() if len(fl) >= n3 else fl.mean()), 0.0, 1.0))
        rise = float(tr.rise_peak)
        hand_steps = max(2 * lift_steps, 1)
        holds = {k_: round(v / hand_steps, 3) for k_, v in sorted(held.items(), key=lambda kv: -kv[1])}
        belt = float(holds.get("mawashi", 0.0))     # share of hand-steps on the belt through the lift
        if self.opts.get("goal") == "over":
            # --goal over (2026-12-14, the user's aim for lift): take their weight off their feet, raise them,
            # and have them land first (not on their feet): the drill's win (B down within lift_win_within s of a
            # lift_win_rise raise, or lifted off the clay), each part of the way paid so the search has a slope
            # + 0.5 x the belt share (both hands on it all lift long: 0.5), and a win only counts as one with a
            # hand on the belt (belt >= 0.25): the lift the drill teaches is by the mawashi
            won = success and belt >= 0.25
            score = ((1.0 if won else 0.3 if success else 0.0) + 0.5 * min(rise, 0.15) / 0.15 + 0.3 * unweight
                     + 0.5 * belt - (0.5 if a_fell else 0.0))
        return {"score": round(score, 4), "success": success, "rise": round(rise, 3), "unweight": round(unweight, 3), "belt": round(belt, 3), "holds": holds, "press": round(press, 3), "carried_1s": round(best1, 3), "carried_peak": round(float(c.max()), 3),
                "air_s": round(air_s, 3), "a_fell": a_fell, "b_fell": b_fell, "kimarite": kim,
                "carried": [round(float(x), 3) for x in c], "air": air, "t_end": round(env.t, 3)}


def _holds_txt(r: dict) -> str:
    """'belt 0.92' or, missing it, 'NO BELT (upper arm 0.89)': what the hands held through the lift."""
    h = r.get("holds")
    if h is None:
        return "holds ?"
    top = ", ".join(f"{k} {v:.2f}" for k, v in h.items() if k not in ("mawashi", "none"))
    if r.get("belt", 0.0) >= 0.25:
        return f"belt {r['belt']:.2f}" + (f" ({top})" if top else "")
    return f"NO BELT ({top or 'nothing held'})"


# ---------------------------------------------------------------------- fat-scaled softness (prototype)
# MuJoCo's contact force is mass-normalised: at rest a contact r deep holds F = k r d / ((1 - d) A), k from
# solref (1 / (dmax tc zeta)^2), A the contact's inverse effective mass. One solref for everyone therefore makes a
# heavy body's belly stiffer in N per cm, while real fat goes the other way: a thicker layer gives more for the same
# push. --fat-soft (2026-12-16, try-out) sets each wrestler's belly and chest contacts from their fat layer: depth
# for a given force scales with the layer's thickness h (the same strain at the same stress), relative to the
# median body, whose softness stays the tissue table's. So with s = h / h_median and m the segment's effective
# mass at the contact (1 / A): width x s and timeconst x sqrt(s m / m_median).
FAT_RHO = 900.0        # kg/m^3
LEAN_FAT = 0.12        # body fat share of the athletic man under the extra mass (body_density.LEAN_BMI)
FAT_PARTS = ("abdomen", "chest")
_FAT_REF = {}


def fat_layer(m, w) -> dict:
    """m of fat over each FAT_PARTS capsule of wrestler `w`: body_density's extra mass on that segment (fat) plus
    the lean man's LEAN_FAT share of its lean mass, as an outer shell of the capsule's volume."""
    from sumo import body_density as bd
    from sumo.body import MASS_FRAC
    H, M = w.body.height, w.body.mass
    lean = min(M, bd.LEAN_BMI * H ** 2)
    out = {}
    for part in FAT_PARTS:
        fat = (M - lean) * bd.EXTRA_SHARE.get(part, 0.0) + LEAN_FAT * lean * MASS_FRAC[part]
        g = m.geom(w.p + part).id
        r, hl = float(m.geom_size[g][0]), float(m.geom_size[g][1])
        L = 2.0 * hl + 4.0 / 3.0 * r                       # length of the cylinder with the capsule's volume
        v = fat / FAT_RHO
        out[part] = r - float(np.sqrt(max(r * r - v / (np.pi * L), (0.3 * r) ** 2)))
    return out


def contact_mass(m, d, w, part: str, toward: np.ndarray) -> float:
    """kg: the effective mass of wrestler `w` pushed at its `part` geom's surface point facing `toward` (unit,
    world) along that direction: 1 / (J M^-1 J^T) for that body alone."""
    import mujoco
    g = m.geom(w.p + part).id
    b = int(m.geom_bodyid[g])
    p = d.geom_xpos[g] + toward * float(m.geom_size[g][0])
    jacp = np.zeros((3, m.nv))
    mujoco.mj_jac(m, d, jacp, None, p, b)
    J = toward @ jacp
    x = np.zeros(m.nv)
    mujoco.mj_solveM(m, d, x.reshape(1, -1), J.reshape(1, -1))
    return 1.0 / float(J @ x)


def _fat_ref() -> dict:
    """The median body's fat layers and contact masses (a median-median pair placed touching), cached."""
    if not _FAT_REF:
        lab = Lift("median", "median", opts={"drill": True, "dummy": "statue"})
        lab.env.reset(seed=0)
        lab._place(lab.env)
        import mujoco
        mujoco.mj_forward(lab.env.model, lab.env.data)
        _FAT_REF.update(lab._fat_numbers())
    return _FAT_REF


# ---------------------------------------------------------------------- search
def _search_pair(args):
    lifter, lifted, gens, pop, seed, x0, opts = args
    import cma
    lab = Lift(lifter, lifted, opts=opts)
    best = {"score": -9.0}
    t0 = time.time()
    es = cma.CMAEvolutionStrategy(np.clip(x0, 0.02, 0.98), 0.25,
                                  {"bounds": [0.0, 1.0], "popsize": pop, "seed": seed, "verbose": -9})
    for g in range(gens):
        xs = es.ask()
        fs = []
        for x in xs:
            k = to_knobs(x)
            r = lab.run(k)
            n_s = int(opts.get("seeds", 1))
            if n_s > 1:
                # --seeds N (2026-12-17): the plan's score is its mean over starts 0..N-1 (one start flatters a lucky plan);
                # the rest of the result is start 0's, "wins" counts the starts won
                rs = [r] + [lab.run(k, seed=sd) for sd in range(1, n_s)]
                r = {**r, "score": round(float(np.mean([x["score"] for x in rs])), 4),
                     "wins": sum(bool(x["success"]) for x in rs), "score_min": round(min(x["score"] for x in rs), 4)}
            fs.append(-r["score"])
            if r["score"] > best["score"]:
                best = {**{kk: v for kk, v in r.items() if kk not in ("carried", "air")}, "knobs": k}
        es.tell(xs, fs)
        if es.stop():
            break
    best["evals"] = es.countevals
    best["minutes"] = round((time.time() - t0) / 60, 1)
    return lifter, lifted, best


def search(pairs, gens: int, pop: int, procs: int, warm: str | None = None, opts: dict | None = None):
    """`warm`: another set whose best plan (top score) starts every pair's search,
    else the hand-written START."""
    from multiprocessing import Pool
    os.makedirs(OUT, exist_ok=True)
    table = json.load(open(BEST)) if os.path.exists(BEST) else {}
    x0 = to_unit(dict(zip(NAMES, START)))
    if warm:
        other = json.load(open(os.path.join(ROOT, "runs", "lift_lab", warm, "best.json")))
        key = max(other, key=lambda k: other[k]["score"])
        x0 = to_unit(other[key]["knobs"])
        print(f"warm start: {warm} {key} (score {other[key]['score']:.2f})", flush=True)
    seed0 = int((opts or {}).get("cma_seed", 1))
    x0s = {}
    if warm and (opts or {}).get("warm_own"):
        # --warm-own: each pair starts from its own plan in the warm set where it has one
        x0s = {tuple(k.split(":")): to_unit(v["knobs"]) for k, v in other.items()}
    jobs = [(a, b, gens, pop, seed0 + i, x0s.get((a, b), x0), opts or {}) for i, (a, b) in enumerate(pairs)]
    print(f"searching {len(jobs)} pairs, {gens} generations x {pop}, {procs} processes", flush=True)
    with Pool(procs) as pool:
        for a, b, best in pool.imap_unordered(_search_pair, jobs):
            key = f"{a}:{b}"
            old = table.get(key)
            if old is None or best["score"] >= old["score"]:
                table[key] = best
            print(f"{a:>12} lifts {b:<12} score {best['score']:5.2f}  won {best.get('success')}  rise {best.get('rise')}  "
                  f"{'wins %d/%d  ' % (best['wins'], (opts or {}).get('seeds', 1)) if 'wins' in best else ''}unweight {best.get('unweight')}  press {best.get('press', 0):.3f}  {_holds_txt(best)}  carried 1s {best['carried_1s']:4.2f}  "
                  f"peak {best['carried_peak']:4.2f}  air {best['air_s']:4.2f}s  "
                  f"{'A fell ' if best['a_fell'] else ''}{best['kimarite'] or ''}  ({best['minutes']} min)", flush=True)
            with open(BEST + ".tmp", "w") as fh:
                json.dump(table, fh, indent=1)
            os.replace(BEST + ".tmp", BEST)


# ---------------------------------------------------------------------- record
def record(pairs=None, opts: dict | None = None):
    from sumo.replay import export_replay
    table = json.load(open(BEST))
    keys = [f"{a}:{b}" for a, b in pairs] if pairs else list(table)
    index = []
    for key in keys:
        if key not in table:
            continue
        a, b = key.split(":")
        best = table[key]
        lab = Lift(a, b, record=True, opts=opts)
        r = lab.run(best["knobs"])
        env = lab.env
        # the replay's frames: one at reset, then one per step
        carried = [0.0] + r["carried"]
        air = [False] + r["air"]
        name = f"{a}__{b}.json"
        meta = {"stage": "lift lab", "note": f"{a} lifts {b}: carried 1 s {r['carried_1s']:.2f}, peak {r['carried_peak']:.2f}, "
                f"B off the clay {r['air_s']:.2f} s{' (A fell)' if r['a_fell'] else ''}; {_holds_txt(r)}; {opts or {}}",
                **({"success": bool(r["air_s"] >= 0.3 and not r["a_fell"])}),
                "lift_lab": {"opts": opts or {}, "lifter": a, "lifted": b, "knobs": best["knobs"],
                                                   "score": r["score"], "carried": carried, "air": air,
                                                   "carried_1s": r["carried_1s"], "air_s": r["air_s"],
                                                   "masses": [env.me.body.mass, env.opp.body.mass]}}
        export_replay(env, env.frames, os.path.join(OUT, name), meta=meta)
        index.append({"file": name, "lifter": a, "lifted": b, "score": r["score"], "carried_1s": r["carried_1s"],
                      "carried_peak": r["carried_peak"], "air_s": r["air_s"], "a_fell": r["a_fell"],
                      "kimarite": r["kimarite"], "belt": r["belt"], "holds": r["holds"], "masses": [round(env.me.body.mass), round(env.opp.body.mass)]})
        print(f"recorded {name}: score {r['score']:.2f} (search said {best['score']:.2f}), {_holds_txt(r)}", flush=True)
    index.sort(key=lambda e: (e["lifter"], e["lifted"]))
    with open(os.path.join(OUT, "index.json"), "w") as fh:
        json.dump({"type": "lift_lab", "pairs": index}, fh, indent=1)
    print("wrote", os.path.join(OUT, "index.json"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--search", action="store_true")
    ap.add_argument("--record", action="store_true")
    ap.add_argument("--show", help="A:B: run the best (or starting) plan for one pair, step by step")
    ap.add_argument("--set", default="core", help="results folder under runs/lift_lab (extremes: the eval bodies)")
    ap.add_argument("--pairs", default=None, help="core, diag, all, or lifter:lifted,... (default: core)")
    ap.add_argument("--warm", help="start from the best plan of this set (e.g. extremes)")
    ap.add_argument("--gens", type=int, default=20)
    ap.add_argument("--pop", type=int, default=12)
    ap.add_argument("--procs", type=int, default=6)
    ap.add_argument("--strength", type=float, default=1.0, help="A's muscles, PD stiffness and grip x this")
    ap.add_argument("--dummy", default="policy", choices=["policy", "statue"],
                    help="B: the drill dummy's policy, or a statue holding its standing pose, hands open")
    ap.add_argument("--drill", action="store_true",
                    help="B as drills_advanced's unhelped lift statue (braced, anchored, no assist) and the drill's own end rules")
    ap.add_argument("--plush", type=float, default=1.0,
                    help="both wrestlers' belly and chest contacts this many times as soft and as deep (try-out)")
    ap.add_argument("--fat-soft", action="store_true",
                    help="each wrestler's belly and chest contacts as soft as their fat layer (the median's: the tissue table's)")
    ap.add_argument("--cma-seed", type=int, default=1, help="the search's first seed (pair i gets this + i)")
    ap.add_argument("--stage-set", default="", help="attr=value,... set on the stage (e.g. brace_spread=0)")
    ap.add_argument("--seeds", type=int, default=1, help="score each plan on this many starts (mean)")
    ap.add_argument("--warm-own", action="store_true", help="with --warm: each pair from its own plan there, if it has one")
    ap.add_argument("--goal", default="carry", choices=["carry", "over"],
                    help="carry: carried share + air time (the old score); over: the drill's win (raise them, they land "
                         "first; 0.3 only without a hand on the belt) + 0.5 x rise / 15 cm + 0.3 x unweighting + 0.5 x the "
                         "hands' share on the belt through the lift - 0.5 if I fall")
    a = ap.parse_args()
    use_set(a.set)
    opts = {"strength": a.strength, "dummy": a.dummy, "drill": a.drill, "goal": a.goal, **({"plush": a.plush} if a.plush != 1.0 else {}),
            **({"fat_soft": True} if a.fat_soft else {}),
            **({"seeds": a.seeds} if a.seeds > 1 else {}), **({"warm_own": True} if a.warm_own else {}),
            **({"cma_seed": a.cma_seed} if a.cma_seed != 1 else {}),
            **({"stage_set": dict(kv.split("=", 1) for kv in a.stage_set.split(","))} if a.stage_set else {})}
    if a.search:
        search(pairs_for(a.pairs or "core"), a.gens, a.pop, a.procs, a.warm, opts)
    if a.record:
        record(pairs_for(a.pairs) if a.pairs else None, opts)
    if a.show:
        l, b = a.show.split(":")
        table = json.load(open(BEST)) if os.path.exists(BEST) else {}
        knobs = table.get(a.show, {}).get("knobs", dict(zip(NAMES, START)))
        r = Lift(l, b, opts=opts).run(knobs, verbose=True)
        print({k: v for k, v in r.items() if k not in ("carried", "air")})


if __name__ == "__main__":
    main()
