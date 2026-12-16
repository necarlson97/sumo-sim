"""A shikiri crouch that balances on the soles alone, per body.

The old fixed pose (stages.SHIKIRI_POSE: one set of joint angles for everyone)
can't: set_pose drops it onto its lowest point, which leaves the median body's
feet ~27 deg heels-up with the fists on the clay. Held by the joint PD with no
policy, four of the five eval bodies roll back onto the mawashi within ~1 s
(once the soles are flat the centre of mass is behind the heels) and the giant
tips forward onto its fists (~40% of its weight on them). Rising has to start
by catching that fall.

Here the pose is found in task space, the way a policy would ask for it, so the
wrestler's own IK (Wrestler.plan) makes the joint angles with the soles flat:

  feet     forward (fx), wider (fy), up (fz: how deep the hips go), toes out (yaw)
  pelvis   pitch (the PELVIS_PITCH_RANGE action)
  trunk    the head target swung forward about the pelvis by `lean`, gaze pitch
  fists    forward (hx), apart (hy), height (hz): just clear of the clay

`ShikiriSolver.solve(depth)` is a CMA-ES search (pycma) on a static measure
(scratch IK data, no physics): hips at `depth` x the neutral standing height,
both soles flat, the centre of mass over them (a little ahead of the ankles, as
sumo/posture.py's COM_AHEAD, inside the hull of both soles), fists 2-6 cm off
the clay, nothing else near it, no joint at a stop. `hold()` then checks it in
physics: posed, joint targets frozen, a few noisy starts (the stages' 0.03 rad),
3 s. scripts/shikiri_lab.py runs both over the walk lab's body grid and writes
data/shikiri_postures.json (lengths / k); `shikiri_pose(w)` gives any wrestler
the nearest grid body's joint angles and pelvis pitch for Wrestler.set_pose
(elbows bent further if its fists would reach the clay).

On the eval bodies, held by `hold` at HOLD_EFFORT over 8 noisy starts (5 s, no
policy): the old pose 0/40 (all onto the mawashi, chest or fists), this one 37/40;
the 42 roster wrestlers (with their tags) 333/336. Partial starts (alpha of the way
from standing) also improve: no touch in 5 s at alpha 0.25 / 0.5 / 0.75 in
25 / 33 / 39 of 40 starts, against 0 for the old pose at every alpha.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

import mujoco
import numpy as np

from . import baked
from .posture import ANKLE_MARGIN, COM_AHEAD, TOUCH, _ry

HAND_L, HAND_R, FOOT_L, FOOT_R, HEAD = range(5)
PITCH_MAX = 0.6
HAND_CLEAR = (0.04, 0.08)      # m: fists this far off the clay (they sink ~2 cm as the PD takes the load)
OTHER_CLEAR = 0.05             # m: anything else (knees, mawashi, forearms) at least this
# effort the hold check braces at (the action's A_EFFORT; reset_control's 0.6 is
# relaxed). At 0.6 the joint PD gives under a deep crouch: most bodies' best poses
# sank onto the mawashi or the fists within 5 s, at 1.0 most held (the giant's
# muscles are weakest for its weight). A wrestler about to spring is braced.
HOLD_EFFORT = 1.0
MARGIN = 0.03                  # m: centre of mass at least this far inside the soles' hull
KNEE_OUT = 0.03                # m: each knee at least this far further out than its fist's surface (the common
                               # shikiri: fists down in front between the knees; 2026-12-16, the user's call, after
                               # the new body's narrow hips left fists ~47 cm out beside knees ~12 cm out)

# statically balanced (hold(still=True)): after the settle, the hips sink less than this and the pelvis pitches
# less than this. Off balance, a frozen pose tips like an inverted pendulum (e-folding ~0.3 s), so a second
# after settling shows it; how long it would stand alone is the policy's business, not the pose's (2026-12-16).
CREEP_Z = 0.01                 # m
CREEP_PITCH = 0.03             # rad
REFINE_OK = 0.5                # refine stops at a candidate whose static cost is under this and holds every start

TABLE_PATH = baked.get("SUMO_SHIKIRI_TABLE") or \
    os.path.join(os.path.dirname(__file__), "..", "data", "shikiri_postures.json")



def girdle_of(w, d) -> dict:
    """The shoulder girdle's angles in d as set_pose's joint_angles keys ("girdle_elev_l", ...), {} without
    one (switched off: B's PAST body). The table keeps them beside joint_list's angles: the arms' IK leans on
    a protracted collarbone, and a start with it at rest put the fists ~15 cm wider (2026-12-16)."""
    from . import girdle
    if getattr(w, "g_qadr", None) is None or not w.girdle_on:
        return {}
    return {f"{n}_{s}": float(d.qpos[w.g_qadr[k][j]]) for k, s in enumerate("lr") for j, n in enumerate(girdle.NAMES)}


# parameter vector: name, lo, hi (lengths x k)
PARAMS = [("fx", -0.15, 0.45), ("fy", 0.0, 0.35), ("fz", 0.2, 0.75), ("yaw", 0.0, 0.6),
          ("pitch", 0.0, PITCH_MAX), ("lean", 0.0, 1.6), ("gaze", -0.8, 0.2),
          ("hx", 0.1, 0.8), ("hy", 0.1, 0.45), ("hz", -0.9, -0.2)]
NAMES = [p[0] for p in PARAMS]
LO = np.array([p[1] for p in PARAMS])
HI = np.array([p[2] for p in PARAMS])
LENGTHS = {"fx", "fy", "fz", "hx", "hy", "hz"}


@dataclass
class Shikiri:
    depth: float                    # hip height asked for (x neutral standing)
    params: dict                    # NAMES -> value (lengths in m for this body)
    q: dict = field(default_factory=dict)     # joint angles
    pitch: float = 0.0              # pelvis pitch for set_pose
    got: float = 0.0                # hip height reached (x neutral)
    margin: float = 0.0             # m, centre of mass inside the soles' hull
    com_ahead: float = 0.0          # m, centre of mass ahead of the ankles
    hand_clear: float = 0.0         # m, fists off the clay
    other_clear: float = 0.0        # m, lowest other non-sole geom off the clay
    knee_out: float = 0.0           # m, knees further out than the fists' outer surfaces (KNEE_OUT)
    cost: float = 0.0

    def as_dict(self, k: float = 1.0) -> dict:
        return {"depth": self.depth, "got": round(self.got, 3), "margin": round(self.margin, 3),
                "com_ahead": round(self.com_ahead, 3), "hand_clear": round(self.hand_clear, 3),
                "other_clear": round(self.other_clear, 3), "knee_out": round(self.knee_out, 3), "pitch": round(self.pitch, 3),
                "params": {n: round(v / k if n in LENGTHS else v, 4) for n, v in self.params.items()},
                "q": {n: round(v, 4) for n, v in self.q.items()}}


def _cross(a, b) -> float:
    return float(a[0] * b[1] - a[1] * b[0])


def _hull_margin(pts: np.ndarray, p: np.ndarray) -> float:
    """Signed distance of 2-D point p inside the convex hull of pts (+ = inside)."""
    pts = pts[np.lexsort((pts[:, 1], pts[:, 0]))]

    def half(ps):
        h = []
        for q in ps:
            while len(h) >= 2 and _cross(h[-1] - h[-2], q - h[-2]) <= 0:
                h.pop()
            h.append(q)
        return h
    hull = half(pts)[:-1] + half(pts[::-1])[:-1]          # counter-clockwise
    d = np.inf
    for a, b in zip(hull, hull[1:] + hull[:1]):
        e = b - a
        n = np.array([-e[1], e[0]]) / max(np.linalg.norm(e), 1e-9)   # inward normal (ccw)
        d = min(d, float((p - a) @ n))
    return d


class ShikiriSolver:
    """Static search for one wrestler (borrows its IK scratch data, restores its
    controller state afterwards)."""

    def __init__(self, w):
        self.w = w
        m = w.m
        self.sole = [int(g) for g in w.foot_geoms]
        self.hands = [int(g) for g in w.arm_geoms[:2]]
        self.others = [int(g) for g in w.geoms if int(g) not in self.sole and int(g) not in self.hands]
        self.ankles = [w.joint_names.index(f"ankle_flex_{s}") for s in ("l", "r")]
        self.knees = [int(w.jids[w.joint_names.index(f"knee_{s}")]) for s in ("l", "r")]
        self.hand_r = float(max(m.geom_rbound[g] if m.geom_type[g] != mujoco.mjtGeom.mjGEOM_SPHERE
                                else m.geom_size[g][0] for g in self.hands))
        self.ankle_hi = float(w.q_hi[self.ankles[0]])
        self.pel = w.b["pelvis"]
        self.feet = [w.b["foot_l"], w.b["foot_r"]]
        self.corners = []
        for g in self.sole:
            hx, hy, hz = m.geom_size[g]
            self.corners.append(np.array([[sx * hx, sy * hy, -hz] for sx in (-1, 1) for sy in (-1, 1)]))
        self.ref = None
        self.ref = self.measure(self.neutral())["height"]

    def neutral(self) -> dict:
        return {"fx": 0.0, "fy": 0.0, "fz": 0.0, "yaw": 0.0, "pitch": 0.0, "lean": 0.0, "gaze": 0.0,
                "hx": float(self.w.t_center[HAND_L, 0]), "hy": float(self.w.t_center[HAND_L, 1]),
                "hz": float(self.w.t_center[HAND_L, 2])}

    # ------------------------------------------------------------------ one pose
    def _targets(self, p: dict) -> np.ndarray:
        tc = self.w.t_center
        t = tc.copy()
        for i, s in ((FOOT_L, 1.0), (FOOT_R, -1.0)):
            t[i] = tc[i] + (p["fx"], s * p["fy"], p["fz"])
        t[HAND_L] = (p["hx"], p["hy"], p["hz"])
        t[HAND_R] = (p["hx"], -p["hy"], p["hz"])
        t[HEAD] = _ry(p["lean"]) @ tc[HEAD]
        return t

    def pose_q(self, p: dict, iters: int = 8) -> np.ndarray:
        """Joint angles the IK makes for parameters p (scratch data left posed)."""
        w = self.w
        saved = (w.targets_local.copy(), w.foot_rot.copy(), w.pelvis_pitch, w.q_des.copy(), w.twist, w.gaze.copy(), w.pelvis_roll)
        w.pelvis_roll = 0.0
        try:
            w.targets_local = self._targets(p)
            w.foot_rot = np.array([[p["yaw"], 0.0, 0.0], [-p["yaw"], 0.0, 0.0]])
            w.pelvis_pitch = p["pitch"]
            w.twist, w.gaze = 0.0, np.array([0.0, p["gaze"]])
            w.q_des = w.q_nom.copy()
            for _ in range(iters):
                w.plan(None)
            return w.q_des.copy()
        finally:
            (w.targets_local, w.foot_rot, w.pelvis_pitch, w.q_des, w.twist, w.gaze, w.pelvis_roll) = saved

    def measure(self, p: dict) -> dict:
        w, ik, m = self.w, self.w._ik, self.w.m
        q = self.pose_q(p)
        r = w.root_q
        h = 0.5 * p["pitch"]
        ik.qpos[r:r + 3] = 0.0
        ik.qpos[r + 3:r + 7] = (np.cos(h), 0.0, np.sin(h), 0.0)
        ik.qpos[w.qadr] = q
        mujoco.mj_kinematics(m, ik)
        mujoco.mj_comPos(m, ik)
        sole = np.concatenate([ik.geom_xpos[g] + c @ ik.geom_xmat[g].reshape(3, 3).T
                               for g, c in zip(self.sole, self.corners)])
        floor = float(sole[:, 2].min())
        lift = float(sole[:, 2].max() - floor)                  # 0 = both soles flat on the clay
        com = ik.subtree_com[self.pel]
        low = lambda gs: min(_geom_low(m, ik, g) for g in gs) - floor   # noqa: E731
        ankle_x = 0.5 * float(ik.xpos[self.feet[0]][0] + ik.xpos[self.feet[1]][0])
        pinned = float(np.sum(np.maximum(0.0, 0.05 - np.minimum(q - w.q_lo, w.q_hi - q))))
        reach = float(np.max(np.linalg.norm(ik.site_xpos[[w.site[e] for e in ("foot_l", "foot_r")]]
                                            - self._targets(p)[[FOOT_L, FOOT_R]], axis=1)))
        knee_y = min(abs(float(ik.xanchor[j][1])) for j in self.knees)        # (the pelvis is at y 0, yaw 0)
        hand_y = max(abs(float(ik.geom_xpos[g][1])) for g in self.hands)
        return {"q": q, "girdle": girdle_of(w, ik), "knee_out": knee_y - hand_y - self.hand_r, "height": -floor, "frac": -floor / self.ref if self.ref else 1.0, "lift": lift,
                "margin": _hull_margin(sole[:, :2], com[:2]), "com_ahead": float(com[0]) - ankle_x,
                "hand_clear": low(self.hands), "other_clear": low(self.others), "pinned": pinned,
                "ankle": float(max(q[self.ankles])), "reach": reach}

    def cost(self, r: dict, depth: float, com: bool = True) -> float:
        """Static cost; `com` False leaves out the centre of mass's preferred spot
        (refine lets the physics place it)."""
        k = self.w.k
        c = 40.0 * abs(r["frac"] - depth)
        c += 100.0 * max(0.0, r["lift"] - TOUCH)
        c += 60.0 * max(0.0, MARGIN * k - r["margin"])
        if com:
            c += 20.0 * abs(r["com_ahead"] - COM_AHEAD * k)
        lo, hi = HAND_CLEAR
        c += 40.0 * (max(0.0, lo - r["hand_clear"]) + max(0.0, r["hand_clear"] - hi))
        c += 40.0 * max(0.0, OTHER_CLEAR - r["other_clear"])
        c += 40.0 * max(0.0, KNEE_OUT - r["knee_out"])           # fists inside the knees
        c += 20.0 * max(0.0, r["ankle"] - (self.ankle_hi - ANKLE_MARGIN))
        c += 20.0 * max(0.0, r["reach"] - 0.01)
        c += 10.0 * r["pinned"]
        return c

    # ------------------------------------------------------------------ search
    def vec(self, p: dict) -> np.ndarray:
        k = self.w.k
        return np.array([p[n] / (k if n in LENGTHS else 1.0) for n in NAMES])

    def unvec(self, x: np.ndarray) -> dict:
        k = self.w.k
        x = np.clip(x, LO, HI)
        return {n: float(v) * (k if n in LENGTHS else 1.0) for n, v in zip(NAMES, x)}

    def solve(self, depth: float, start: dict | None = None, evals: int = 3000, seed: int = 0,
              verbose: bool = False) -> Shikiri:
        import cma
        x0 = self.vec(start) if start else 0.5 * (LO + HI)
        scale = HI - LO
        es = cma.CMAEvolutionStrategy((x0 - LO) / scale, 0.25 if start is None else 0.1,
                                      {"bounds": [0.0, 1.0], "maxfevals": evals, "seed": seed + 1,
                                       "verbose": -9, "tolfun": 1e-4})
        best = None
        while not es.stop():
            xs = es.ask()
            fs = []
            for u in xs:
                p = self.unvec(LO + np.asarray(u) * scale)
                r = self.measure(p)
                f = self.cost(r, depth)
                fs.append(f)
                if best is None or f < best[0]:
                    best = (f, p, r)
            es.tell(xs, fs)
            if verbose and es.countiter % 20 == 0:
                print(f"  it {es.countiter} evals {es.countevals} best {best[0]:.4f}", flush=True)
        f, p, r = best
        return self._make(depth, p, r, f)

    def _make(self, depth: float, p: dict, r: dict, f: float) -> Shikiri:
        return Shikiri(depth=depth, params=p, q={**dict(zip(self.w.joint_names, r["q"].tolist())), **r["girdle"]},
                       pitch=p["pitch"], got=r["frac"], margin=r["margin"], com_ahead=r["com_ahead"],
                       hand_clear=r["hand_clear"], other_clear=r["other_clear"], knee_out=r["knee_out"], cost=f)

    def refine(self, env, s: Shikiri, evals: int = 200, seconds: float = 2.0, seeds=(None, 0, 1, 2),
               seed: int = 0, verbose: bool = False, settle: float = 1.0) -> Shikiri:
        """The static solve sits near a cliff: the PD gives a few cm under the load,
        and a centre of mass a little ahead of the ankles (right when standing) ends
        up behind the heels in a crouch this deep. So search again from it with the
        physics in the loop: static cost + hold_cost over a few noisy starts."""
        import cma
        scale = HI - LO
        es = cma.CMAEvolutionStrategy((self.vec(s.params) - LO) / scale, 0.06,
                                      {"bounds": [0.0, 1.0], "maxfevals": evals, "seed": seed + 1,
                                       "verbose": -9, "tolfun": 0.0, "tolfunhist": 0.0, "tolx": 1e-4})
        best, done = None, False
        while not es.stop() and not done:
            xs = es.ask()
            fs = []
            for u in xs:
                p = self.unvec(LO + np.asarray(u) * scale)
                r = self.measure(p)
                f0 = self.cost(r, s.depth, com=False)
                cand = self._make(s.depth, p, r, f0)
                h = hold(env, cand, seconds, seeds, settle=settle, still=True) if f0 < 3.0 else None
                f = f0 + (hold_cost(h, seconds) if h is not None else 30.0)
                fs.append(f)
                if best is None or f < best[0]:
                    best = (f, cand)
                    # good enough: the static terms met and every start statically balanced (early stop)
                    done = done or (f0 < REFINE_OK and h["held"] == h["of"])
            es.tell(xs, fs)
            if verbose:
                print(f"  refine it {es.countiter} evals {es.countevals} best {best[0]:.3f}", flush=True)
        best[1].cost = best[0]
        return best[1]


def _geom_low(m, d, g) -> float:
    from .wrestler import geom_low
    return geom_low(m, d, g)


# ---------------------------------------------------------------- physics check
def hold(env, s: Shikiri, seconds: float = 5.0, seeds=(None, 0, 1, 2), noise: float = 0.03,
         effort: float | None = None, on_step=None, settle: float = 1.0, still: bool = False) -> dict:
    """Pose wrestler 0 of `env` in `s`, freeze its joint targets (no policy, no IK)
    and run `seconds`. Per start (None = no noise): did anything but the soles touch
    the clay, and how far the hips, pelvis pitch and centre of mass drifted.
    `on_step(seed, k, touched)` is called before each control step k (the lab's
    recorder) and once more after the last. `settle` s: when the creep (drift after the PD has taken
    the load) starts counting; `still`: a held start must also have crept under CREEP_Z / CREEP_PITCH
    (statically balanced, not just not yet fallen: the short checks the build uses)."""
    m, d, w = env.model, env.data, env.me
    plan = w.plan
    out = []
    try:
        w.plan = lambda _d: None
        for sd in seeds:
            env.reset(seed=0)
            rng = np.random.default_rng(sd) if sd is not None else None
            w.set_pose(d, s.q, pitch=s.pitch, noise=noise if rng is not None else 0.0, rng=rng)
            w.effort[:] = HOLD_EFFORT if effort is None else effort
            mujoco.mj_forward(m, d)
            pel = w.b["pelvis"]
            z0, c0 = float(d.xpos[pel][2]), d.subtree_com[pel].copy()
            p0 = _pitch(d, pel)
            names = {int(g) for g in w.geoms} - {int(g) for g in w.foot_geoms}
            touched, at = set(), None
            steps = int(round(seconds / env.dt))
            settle_k = int(round(settle / env.dt))
            for k in range(steps):
                if on_step is not None:
                    on_step(sd, k, touched)
                if k == settle_k:
                    mujoco.mj_forward(m, d)
                    z1, p1 = float(d.xpos[pel][2]), _pitch(d, pel)
                w.begin_step(d)
                for _ in range(env.cfg.frame_skip):
                    d.qfrc_applied[:] = 0.0
                    w.actuate(d, env.cfg.timestep)
                    mujoco.mj_step(m, d)
                    for i in range(d.ncon):
                        c = d.contact[i]
                        for a, b in ((c.geom1, c.geom2), (c.geom2, c.geom1)):
                            if b == env.floor and a in names:
                                if not touched:
                                    at = (k + 1) * env.dt
                                touched.add(m.geom(a).name)
                w.end_step(env.dt)
            if on_step is not None:
                on_step(sd, steps, touched)
            mujoco.mj_forward(m, d)
            mujoco.mj_subtreeVel(m, d)
            out.append({"seed": sd, "touched": sorted(touched), "at": at,
                        "dz": float(d.xpos[pel][2]) - z0, "dpitch": _pitch(d, pel) - p0,
                        "creep_z": float(d.xpos[pel][2]) - z1, "creep_pitch": _pitch(d, pel) - p1,
                        "v_end": float(np.linalg.norm(d.subtree_linvel[pel])),
                        "dcom": float(np.linalg.norm(d.subtree_com[pel][:2] - c0[:2]))})
    finally:
        w.plan = plan
    # held: nothing but the soles down, and only a slow drift after the first
    # second's settling (the PD gives a little under the load, then holds). The
    # joint targets are frozen at a middling effort, so this is a start a policy
    # can stay in without catching a fall, not one that would stand forever alone.
    ok = [not r["touched"] and abs(r["dpitch"]) < 0.15 and abs(r["dz"]) < 0.05 and r["v_end"] < 0.05
          and (not still or (abs(r["creep_z"]) < CREEP_Z and abs(r["creep_pitch"]) < CREEP_PITCH))
          for r in out]
    return {"held": sum(ok), "of": len(out), "runs": out}


def hold_cost(h: dict, seconds: float) -> float:
    """One number for a hold() result (mean over its starts): a touch costs 10 plus
    up to 10 more the sooner it came; then sag, tilt and creep."""
    cs = []
    for r in h["runs"]:
        c = 0.0
        if r["touched"]:
            c += 10.0 + 10.0 * (seconds - r["at"]) / seconds
        c += 20.0 * abs(r["creep_z"]) + 5.0 * abs(r["creep_pitch"]) + 10.0 * r["v_end"]
        c += 10.0 * abs(r["dz"]) + 2.0 * abs(r["dpitch"])
        cs.append(c)
    return float(np.mean(cs))


def _pitch(d, b) -> float:
    R = d.xmat[b].reshape(3, 3)
    return float(np.arcsin(np.clip(-R[2, 0], -1.0, 1.0)))


# ---------------------------------------------------------------- shared table
_TABLE: dict = {}
_CACHE: dict = {}


def _table():
    if "t" not in _TABLE:
        t = None
        if TABLE_PATH != "none" and os.path.exists(TABLE_PATH):
            with open(TABLE_PATH) as fh:
                t = json.load(fh)
        _TABLE["t"] = t
    return _TABLE["t"]


def shikiri_pose(w) -> tuple[dict, float] | None:
    """(joint angles, pelvis pitch) of wrestler w's shikiri: the nearest grid
    body's (log height and mass, each over the grid's spread), clipped to w's
    joint limits. None without a table (callers fall back to the old fixed pose).

    The grid body's joint angles, not its parameters re-solved through w's IK:
    the soles' flatness only depends on the angles and the pitch, and the IK
    re-solve found other configurations for tagged bodies (supple's wider joint
    ranges, ...) that fell. SUMO_SHIKIRI_IK=1 for the re-solve."""
    t = _table()
    if not t or not t.get("bodies"):
        return None
    key = (repr(w.body), repr(w.mods))
    if key not in _CACHE:
        bodies = t["bodies"]
        lh = np.log([b["height"] for b in bodies])
        lm = np.log([b["mass"] for b in bodies])
        sh, sm = max(float(np.ptp(lh)), 1e-6), max(float(np.ptp(lm)), 1e-6)
        d2 = ((lh - np.log(w.body.height)) / sh) ** 2 + ((lm - np.log(w.body.mass)) / sm) ** 2
        b = bodies[int(np.argmin(d2))]
        q = {n: float(np.clip(b["q"][n], w.q_lo[i], w.q_hi[i])) for i, n in enumerate(w.joint_names)}
        q.update({n: float(v) for n, v in b["q"].items() if n.startswith("girdle_")})   # (set_pose applies them)
        _CACHE[key] = (_lift_fists(w, q, float(b["pitch"])), float(b["pitch"]))
    return _CACHE[key]


def _lift_fists(w, q: dict, pitch: float) -> dict:
    """Bend the elbows (a little at a time) until the fists are HAND_CLEAR[0] off the
    clay: the grid body's angles on longer arms (long_reach) put them on it."""
    m, ik = w.m, w._ik
    sole = [int(g) for g in w.foot_geoms]
    hands = [int(g) for g in w.arm_geoms[:2]]
    elbows = [w.joint_names.index(f"elbow_{s}") for s in ("l", "r")]
    qv = np.array([q[n] for n in w.joint_names])
    r, h = w.root_q, 0.5 * pitch
    if getattr(w, "g_qadr", None) is not None:        # the girdle as set_pose will put it
        from . import girdle
        ik.qpos[w.g_qadr] = [[q.get(f"{n}_{s}", 0.0) if w.girdle_on else 0.0 for n in girdle.NAMES] for s in "lr"]
    for _ in range(30):
        ik.qpos[r:r + 3] = 0.0
        ik.qpos[r + 3:r + 7] = (np.cos(h), 0.0, np.sin(h), 0.0)
        ik.qpos[w.qadr] = qv
        mujoco.mj_kinematics(m, ik)
        floor = min(_geom_low(m, ik, g) for g in sole)       # (soles: their box bottoms)
        if min(_geom_low(m, ik, g) for g in hands) - floor >= HAND_CLEAR[0] or                 qv[elbows[0]] >= w.q_hi[elbows[0]] - 0.05:
            break
        qv[elbows] += 0.05
    return {**q, **dict(zip(w.joint_names, qv.tolist()))}
