"""The `recover` stage (stages.Recover): get back to balance from a start already off it.

Measured on drills_simple (2026-11-19, scripts/probe.py --trips): A's falls were rarely
trips over B's legs; most were A going over backwards with B's weight on it, its feet
hemmed in. So every episode here starts with A's balance already lost, within what a
person catches with a footstep or two, and A must not fall: harder_perturbed's still mode
(a velocity command of zero, an asked-for hip height, its rewards), from a low start at
that height, then one of three episode types:

  catch    the whole body set falling about the feet (a rigid-body angular velocity about
           a horizontal axis through the support's centre, so the soles barely move),
           sized by the extrapolated centre of mass (XCoM, Hof et al. 2005: com + v / w0,
           w0 = sqrt(g / com height)): it lands k x leg length (the standing pelvis
           height) past the edge of the support polygon. Past ~0.5 leg length a single
           footstep no longer catches it (Hof 2007; Pai & Patton 1997's feasible region); the
           top here, `tip_k` 0.35, adds ~1.8 m/s to the CoM, a hard shove's worth.
  angled   a lean-and-release (the human balance studies' test: people catch a released
           lean of ~20-30 deg with one footstep): the body leaned rigidly about its feet up
           to `angle_max` deg, hands moved up to `reach_max` m any way and feet along the
           clay (the policy's own IK), legs bent so both soles lie flat at one height, let
           go from rest (`angled`: a start that can't be laid out validly is redrawn
           smaller). Even at 30 deg the resting CoM stays within ~0.15 leg length of the
           soles' edge (the flat soles bend the legs back under it; 2026-11-20, 24 starts:
           k -0.19 / -0.05 / 0.06 at 10 / 50 / 90%): gentler than catch, a smooth spread
           of likely recoverable poses. Past difficulty 1 (`release`) they are let go
           tipping toward the lean instead of from rest (`release`, as catch's tip): the
           gate never sees it, training goes on harder once the gate's starts are easy.
  catch_side  catch's sideways starts (SIDE_DIRS), their own type with their own
           difficulty; catch keeps the back and forward ones (FALL_DIRS). See "Sideways".
  pressed  a sustained lean on the chest, as an opponent leaning in (`lean_force` x the
           body's weight at most, from LEAN_LO of it, LEAN_DUR s, pressing down a little:
           LEAN_DOWN), from a little sway the same way (LEAN_TIP: XCoM still inside the
           feet). harder_perturbed's sustained leans reach ~0.12 x body weight.

Directions are drawn backward-biased (DIRS: shares and spreads about back, either side,
forward, in the heading frame), as the drills' falls were. A success is surviving the
episode (`max_time`, short: the recovery is the first second or two, then hold). For the
first `free_time` s the still command's pay for keeping still is held at full whatever
the body does, so a catch footstep costs nothing (v1 paid it all episode and never stepped:
it leaned at the hips against every tip and toppled the other way). The hip height's pay is
held at full too (2026-11-20, with the hand-hold: it was about half of all the pay in the
first 1.5 s, and a footstep that drops the hips 0.1 x standing lost ~0.6 of its 1 a step, for
a survival paid seconds later and only if the footstep worked; the policies braced and skidded,
hips at height), then faded back in over `height_back` s. No random shoves
(push_share 0); the critic sees the lean through the push block.

Capture shaping (2026-11-20): the gate broken down by start (200 episodes at ~16M steps)
showed every start whose XCoM stays inside the feet survived (catch k < 0: 29/30;
pressed up to 0.1 x weight: 20/20) and nearly every one needing a footstep lost (catch k
0.1-0.35: 2/30; pressed 0.15 and up: 1/30): no catch footstep had been found, survival
6 s later the only signal for one. So a potential-based term (Ng, Harada & Russell
1999, as goto_facing's: gamma Phi' - Phi, leaving the best policy unchanged) on the
XCoM's distance past the feet now (`xcom_k`, Hof's capture-point view of balance):
Phi = `cap_phi` x exp(-max(0, k) / `cap_scale`), so bringing it back over the feet, by a
footstep or otherwise, pays as it happens. Phi is positive and bounded: standing inside costs
(1 - gamma) x cap_phi a step, and a fall gives up what is left of it.

Hand-hold (2026-11-20): at ~30M steps, with the shaping, still no catch footstep (the same
breakdown: 20/112 of the starts needing a footstep survived, 16 before). Watching them
(runs/probe/recover_catch): falls forward never lifted a foot, falls back stepped late
(~0.4-0.6 s) and short, and the hard starts it did survive it skidded out of, feet
sliding a metre in a deep crouch. A scripted footstep through the foot targets couldn't lift
a loaded foot (shortening the leg sank the hips; 3/24 survived against 9/24 without), nor
did steering the walk command toward the XCoM help much (11/24). Lowering gravity does:
the fall plays out slower, so the policy's own late footstep lands in time (24 starts at
k -0.04..0.19, 17:23's policy: 9 survived at full gravity, 15 at 0.5 g, 16 at 0.7 g, the
falls lasting longer: mean time up 3.0 -> 4.6 / 4.3 s). So the hand-hold dial lowers
gravity, to `grav_min` x at full help (Recover.reset, after Locomotion.reset's own),
and xcom / tip use the gravity now (`gravity`). It fades with the difficulty, gone by 1
(the gate's), so the footstep it buys time for has to get quicker as it fades.

Sideways (2026-11-20): of 96 catch starts (17:23's policy, k 0.04-0.32), sideways ones
survived 0/27 against back 19/44 and forward 14/25, yet with a footstep snapped in at once
(Rescue) 22/27 survived (25/27 with the body's spin stopped too): the most recoverable,
not the least. The policy had no sideways catch footstep (the unloaded far foot lifts and
swings up as the body rolls over the loaded near one; some turn and go over backwards).
Pooled with back and forward under one catch difficulty (~0.8, set by what those
manage), sideways starts failed every time, so nothing built on them. As `catch_side`
they get their own difficulty, started low (0.3), with the gravity hand-hold it brings.
The gate's mix is unchanged: catch's 0.35 nominal share split 0.245 / 0.105, as DIRS
splits it (per body: 5 catch, 2 catch_side in 20).

Planned footsteps (2026-11-21): with a footstep teleported in (Rescue) most catch starts survive
(back / forward, 96: 33 -> 67, 90 with the spin stopped and the hips moved), but no helper
that moved the foot there for the policy came near (Rescue's docstring): the missing piece is
the weight shift that frees the swing foot. So the plan became a reward instead (FootstepPlan,
Recover.footstep_plan): which foot, and the spot re-aimed at where the XCoM will be when it lands,
paid as the foot heads there, once when it lifts and on landing by how near.
It changed nothing (20M steps at its first size, 5M at three times it: the same 96 starts
kept up 48 -> 45 / 49, footsteps no nearer the spot), and a scripted weight shift before a helped
swing did worse than no help (Rescue's docstring), so it is off (Recover.footstep_plan 0) and the
rung was passed by hand (2026-11-21, gate success 0.64, the worst body short on its 2
sideways starts): the hard catch footsteps are left to the drills and bouts.

Training draws catch's k in a band under the dial (CATCH_BAND) and angled's lean from
half the dial to it, so success at a difficulty means the hard starts are being caught
(v1 drew k from TIP_LO up: the starts inside the feet alone gave the 50% the difficulty
rises on, and the dial reached its top in one chunk with no catch learned). The gate
(Stage.judging) spreads each over its whole range instead, the same starts on every body.

Dials (class defaults are the tops, what the gate judges):
  tip     catch's k (x leg length); the ladder runs it -0.1 -> 0.35
  angle   angled's largest lean (deg); 10 -> 30
  reach   angled's largest hand / foot move (m); 0.05 -> 0.3
  release angled's largest added tip past the resting CoM (x leg length, drawn 0 up to
          it; under 0: none); -0.6 -> 0, so nothing up to difficulty 1, and carried on
          past it (difficulty.OVERSHOOT): 0.3 at 1.5
  lean    pressed's force (x body weight); 0.08 -> LEAN_TOP
  hand_hold  gravity x (1 - (1 - grav_min) x it, clamped 0..1); 2 -> 0, so full help to
          difficulty 0.5, none at 1

Calibration (2026-11-20, median body, 20 starts per level, harder_perturbed's best /
drills_simple's latest; catch at a fixed k, pressed at a fixed force):
  catch   k -1 (no tip) 18/15, -0.2 19/17, 0 7/8, 0.1 1/3, 0.2 and up 0/0 of 20
  pressed 0.03 16/16, 0.06 16/14, 0.1 10/10, 0.15 4/2, 0.2 1/0, 0.3 0/0 of 20
(the untipped failures are the low start's handover, as in harder_perturbed).
"""
from __future__ import annotations

import mujoco
import numpy as np

from .body import pelvis_height
from .shaping import Potential

G = 9.81
TIP_LO = -0.3           # the smallest overshoot judged (x leg length; under 0: XCoM inside the feet)
CATCH_BAND = 0.25       # training draws catch's k from this far under the dial up to it
LEAN_LO = 0.03          # x body weight
LEAN_TOP = 0.3
LEAN_DUR = (0.6, 2.0)   # s
LEAN_TIP = (-0.6, -0.2)  # the pressed type's tip: some sway, its XCoM still inside the feet
LEAN_DOWN = 0.3         # the lean's downward component (of its horizontal one)
# (share, centre angle in the heading frame (0 = forward, pi/2 = left), half-spread)
DIRS = [(0.45, np.pi, 0.6), (0.15, np.pi / 2, 0.5), (0.15, -np.pi / 2, 0.5), (0.25, 0.0, 0.6)]
SIDE_DIRS = DIRS[1:3]   # catch_side's
FALL_DIRS = [DIRS[0], DIRS[3]]   # catch's: back and forward


def dirs_for(kind: str | None) -> list:
    """The directions an episode type is drawn from (shares, centre, spread; heading frame)."""
    return {"catch": FALL_DIRS, "catch_side": SIDE_DIRS}.get(kind, DIRS)


def gravity(env) -> float:
    """g now (m/s^2): the model's, lowered by the hand-hold (Recover.grav_min)."""
    return float(-env.model.opt.gravity[2])


def support(env, w=None, geoms=None) -> tuple[np.ndarray, list[np.ndarray]]:
    """(centre of the support (world xy), the corners of both soles (world xy)); `geoms`:
    only these foot geoms."""
    m, d = env.model, env.data
    w = w or env.me
    corners = []
    for g in (w.foot_geoms if geoms is None else geoms):
        R = d.geom_xmat[g].reshape(3, 3)
        sx, sy = m.geom_size[g][:2]
        for a in (-1, 1):
            for b in (-1, 1):
                corners.append((d.geom_xpos[g] + R[:, 0] * a * sx + R[:, 1] * b * sy)[:2])
    return np.mean(corners, axis=0), corners


def tip(env, u: np.ndarray, k: float, w=None) -> float:
    """Set the body rotating about the support's centre so its XCoM lands k x leg length
    past the support's edge along u (world xy, unit), on top of whatever it is doing.
    Returns the CoM speed added (m/s)."""
    m, d = env.model, env.data
    w = w or env.me
    mujoco.mj_forward(m, d)
    root = int(m.jnt_bodyid[m.joint(w.p + "root").id])
    centre, corners = support(env, w)
    edge = max(float((c - centre) @ u) for c in corners)
    com = d.subtree_com[root].copy()
    ground = min(float(d.geom_xpos[g][2] - m.geom_size[g][2]) for g in w.foot_geoms)
    h = max(0.3, float(com[2] - ground))
    w0 = np.sqrt(gravity(env) / h)
    mujoco.mj_subtreeVel(m, d)                         # (mj_forward doesn't refresh subtree_linvel)
    v_now = float(d.subtree_linvel[root][:2] @ u)
    want = edge + k * pelvis_height(w.k, w.mods)        # XCoM's distance from the centre along u
    speed = max(0.0, (want - float((com[:2] - centre) @ u)) * w0 - v_now)
    axis = np.cross([0.0, 0.0, 1.0], [u[0], u[1], 0.0])  # rotating about it moves the CoM along u
    omega = axis * speed / h
    P = np.array([centre[0], centre[1], ground])
    r = w.root_d
    d.qvel[r:r + 3] += np.cross(omega, d.xpos[root] - P)
    d.qvel[r + 3:r + 6] += d.xmat[root].reshape(3, 3).T @ omega   # (free joints: angular in the body frame)
    mujoco.mj_forward(m, d)
    return speed


def xcom(env, w=None, spin: float = 0.0) -> dict:
    """The extrapolated CoM (Hof: com + v / w0) against the feet on the clay now: {"k": how
    far it is past their edge, x leg length (under 0: inside), along its own direction from
    their centre, "x": it (world xy), "u": that direction, "centre", "ground", "feet": the
    foot geoms counted, "leg": leg length}. A foot counts while its sole is within CAP_LIFT
    of the lower one's, so a foot swinging out to catch the fall counts as it reaches, not
    only once it lands. `spin` (0..1) adds that share of the body's rotation about its own CoM
    (the flywheel capture point, Pratt et al. 2006: stopping an angular momentum L takes a
    torque whose reaction moves the CoM as if it had L x z / (M h) more velocity), "spin_v"
    being that velocity (world xy) at full share."""
    m, d = env.model, env.data
    w = w or env.me
    from .wrestler import geom_low
    root = int(m.jnt_bodyid[m.joint(w.p + "root").id])
    lows = {int(g): geom_low(m, d, g) for g in w.foot_geoms}
    ground = min(lows.values())
    feet = [g for g, z in lows.items() if z <= ground + CAP_LIFT]
    centre, corners = support(env, w, feet)
    com = d.subtree_com[root]
    h = max(0.3, float(com[2] - ground))
    mujoco.mj_subtreeVel(m, d)                         # (mj_forward / mj_step don't refresh subtree_linvel)
    spin_v = np.cross(d.subtree_angmom[root], [0.0, 0.0, 1.0])[:2] / (float(m.body_subtreemass[root]) * h)
    x = com[:2] + (d.subtree_linvel[root][:2] + spin * spin_v) / np.sqrt(gravity(env) / h)
    off = x - centre
    n = float(np.linalg.norm(off))
    u = off / n if n > 1e-6 else np.array([1.0, 0.0])
    edge = max(float((c - centre) @ u) for c in corners)
    leg = pelvis_height(w.k, w.mods)
    return dict(k=(n - edge) / leg, x=x, u=u, centre=centre, ground=ground, feet=feet, lows=lows, leg=leg,
                spin_v=spin_v)


def xcom_k(env, w=None) -> float:
    """xcom's k: how far the XCoM is past the edge of the feet on the clay now, x leg length."""
    return xcom(env, w)["k"]


def aim(env, X: dict, t_left: float, margin: float, predict: bool = True) -> np.ndarray:
    """Where a catch footstep should land (world xy, the sole's centre): the XCoM (`xcom`'s X) when
    the foot comes down `t_left` s from now (`predict`: the linear inverted pendulum's divergence
    from the support's edge, x e^(w0 t_left); else the XCoM now), plus `margin` x leg length on
    along the fall, pulled in to 0.9 x leg length from the CoM if it is further."""
    m, d, w = env.model, env.data, env.me
    root = int(m.jnt_bodyid[m.joint(w.p + "root").id])
    x = X["x"]
    if predict and t_left > 0.0:
        _, corners = support(env, w, X["feet"])
        edge = max(corners, key=lambda c: float((c - X["centre"]) @ X["u"]))
        h = max(0.3, float(d.subtree_com[root][2] - X["ground"]))
        x = edge + (x - edge) * float(np.exp(np.sqrt(gravity(env) / h) * t_left))
    spot = x + margin * X["leg"] * X["u"]
    hip = d.subtree_com[root][:2]
    off = spot - hip
    n = float(np.linalg.norm(off))
    reach = 0.9 * X["leg"]
    return hip + off * reach / n if n > reach else spot


class FootstepPlan:
    """The planned-footstep reward (Recover, 2026-11-21): the rescue's plan of a catch footstep as a
    guide the policy is paid to follow, not a move made for it. Teleporting a foot to `aim`'s
    spot kept 67 of 96 back / forward catch starts up (90 with the spin stopped and the hips
    moved too) against the policy's 33, but every way of moving the foot there for it (a
    string, a paired string, a stronger leg) did worse than the snap, as none took the weight
    off the swing foot first. So the where and when come from the plan and the how (the
    weight shift, the swing) is left to the policy, with the gravity hand-hold's time.

    When the XCoM goes `trigger` x leg length past the feet with no plan open, one is made: the
    foot to step with (the nearer to the spot, unless it stepped last and the other is within
    `prefer` x as near) and its spot (`aim` for a `swing` s footstep, plus `margin`), re-aimed every
    control step until the foot lands (the time left counted from its lift). Pay:
      * shaping, potential-based (gamma Phi' - Phi, as the capture term), Phi = `weight` x
        exp(-the swing sole's distance from the spot / `sigma`) while a plan is open, 0
        otherwise, so moving the foot toward the spot pays as it happens, and the plan's
        shaping sums to nothing over its whole life;
      * on landing (down again after at least `air_min` s up) within `near` m of the spot,
        `lift` (the weight shift that freed the foot is the hard part) plus `land` x
        exp(-the distance / `sigma`); the plan closed either way.
    (v0 paid `lift` as the foot left the clay: a toppling body's feet leave it too, and on
    17:23's policy the failures earned as much as the survivors, 4.3 vs 4.5 an episode. Paid
    at a near landing: 0.7 vs 4.9 (at lift 2, land 6; doubled since, as a survival-length
    episode returns ~550, ~3 a control step). The survivors' own footsteps landed a median 0.28 m from the
    spot, the failures' 1.0 m: runs/probe/plan_check, 96 back / forward catch starts.)
    At weight 4, lift 4, land 12 nothing changed in 20M steps of training (the same 96 starts:
    48 kept up before, 45 after, first footsteps 0.33 / 0.31 m from the spot, median; a good footstep
    earned ~16 against a survived episode's ~550), so tripled (2026-11-21).
    A plan whose foot hasn't lifted in `patience` s is dropped (the next plan then prefers the
    other foot); one whose XCoM is back inside by `release_k` before a lift too. Up to `max_n`
    plans an episode. `log`: per plan (t, foot, k at the plan, "land" / "drop", miss m).
    `shown`: the plan as the last update left it, for the replay's ground marker (`row`)."""

    # `row`'s states: waiting for the lift, in the air, closed this step by a paid landing,
    # an unpaid one (past `near`), dropped
    WAIT, AIR, LAND, MISS, DROP = range(5)

    def __init__(self, trigger=0.05, release_k=-0.05, swing=0.3, margin=0.05, sigma=0.2,
                 weight=12.0, lift=12.0, land=36.0, near=0.45, air_min=0.05, patience=0.6, max_n=4,
                 prefer=1.5, gamma=0.99):
        self.trigger, self.release_k, self.swing, self.margin, self.sigma = trigger, release_k, swing, margin, sigma
        self.weight, self.lift, self.land, self.near, self.air_min = weight, lift, land, near, air_min
        self.patience, self.max_n, self.prefer, self.gamma = patience, max_n, prefer, gamma
        self.plan = None
        self.last = None
        self.n = 0
        self.phi = Potential(gamma, start=0.0)
        self.log = []
        self.shown = None

    def row(self) -> list | None:
        """The plan now, for the replay (env.footstep_plan_log): [foot (0 left, 1 right), spot x, y
        (world m), state (WAIT .. DROP), miss m, bonus paid]; a closing step keeps its plan's
        last spot. None: no plan open and none closed this step."""
        return self.shown

    def _sole(self, env, i) -> np.ndarray:
        return env.data.geom_xpos[int(env.me.foot_geoms[i])][:2]

    def _close(self, how, miss, t):
        P = self.plan
        self.log.append((round(P["t0"], 2), "lr"[P["i"]], round(P["k0"], 3), how, round(miss, 3)))
        self.last, self.plan = P["i"], None

    def update(self, env, t: float) -> tuple[float, float]:
        """One control step, `t` s into the episode: (shaping, bonus)."""
        X = xcom(env)
        fc = env.me.foot_contact > 0
        bonus = 0.0
        self.shown = None
        P = self.plan
        if P is None and X["k"] > self.trigger and self.n < self.max_n:
            spot = aim(env, X, self.swing, self.margin)
            dist = [float(np.linalg.norm(spot - self._sole(env, j))) for j in range(2)]
            i = int(np.argmin(dist))
            if self.last is not None and i == self.last and dist[1 - i] < self.prefer * dist[i]:
                i = 1 - i
            P = self.plan = dict(i=i, t0=t, k0=float(X["k"]), spot=spot, air=0.0, lifted=False)
            self.n += 1
        if P is not None:
            i = P["i"]
            if not fc[i]:
                P["air"] += env.dt
                if not P["lifted"] and P["air"] >= self.air_min:
                    P["lifted"] = True
            t_left = max(0.0, self.swing - P["air"]) if P["lifted"] else self.swing
            P["spot"] = aim(env, X, t_left, self.margin)
            miss = float(np.linalg.norm(P["spot"] - self._sole(env, i)))
            state = self.AIR if P["lifted"] else self.WAIT
            if fc[i]:
                if P["lifted"]:
                    if miss < self.near:
                        bonus += self.lift + self.land * float(np.exp(-miss / self.sigma))
                    state = self.LAND if miss < self.near else self.MISS
                    self._close("land", miss, t)
                else:
                    P["air"] = 0.0           # (a flicker of air isn't a lift)
                    state = self.WAIT
                    if t - P["t0"] >= self.patience or X["k"] < self.release_k:
                        state = self.DROP
                        self._close("drop", miss, t)
            self.shown = [i, float(P["spot"][0]), float(P["spot"][1]), state, miss, bonus]
        phi = 0.0 if self.plan is None else self.weight * float(np.exp(-miss / self.sigma))
        shaping = self.phi.step(env, phi)
        return shaping, bonus


class Rescue:
    """A diagnostic super power, never on in training (Recover.rescue, 0 by default; try it with
    probe.py --stage-set rescue=1): is a start recoverable if a catch footstep lands at once? When
    the XCoM is `trigger` (x leg length) past the feet, `delay` s after it first is, a foot is
    snapped down beyond it: that leg's joints solved (damped least squares on the real body) so
    the sole lies flat on the clay, its centre `margin` x leg length past the XCoM along the
    fall, and its joint speeds set so the foot arrives still. A spot the leg can't reach (the
    sole's centre off by more than `land_tol`) is pulled back toward the hips in `back_off`
    shares of the way until it can; a foot is never left in the air (no landing: no snap,
    logged). The other foot from the last one snapped goes, unless the nearer foot is much
    nearer (`prefer`). After a snap the foot is held there (its target the planted spot,
    `effort` on both feet) until the XCoM is back inside by `release_k` for `settle` s, or
    `hold` s at most; and whenever the XCoM goes past the feet (the new one counted) by
    `trigger` again, at least `gap` s after the last, the next snap comes. Up to `max_n`.
    `log`: per snap (t, foot, k, spot's share of the asked distance reached, miss m, joints
    at a limit in the first, unreachable try). `spin` 1 also stops the body's rotation about
    its CoM at each snap (its CoM velocity kept), a test of whether that rotation is what
    carries a caught body on over the new foot.

    `swing` > 0 (s) is the footstep made real but helped: nothing is snapped. The foot is pulled on
    a string (an outside force on it, a spring-damper toward a point moving on a lifted arc,
    `lift` m high, from where it stood to the spot over `swing` s, at most `pull` x body
    weight; `pair`: with the opposite force on the pelvis, so the pull is an inner one, a
    stronger hip, and adds no momentum: an outside pull toward the spot pushed the whole
    body into the fall and did worse than no help), its target and both feet's effort set to follow, while the rest is the
    simulation's. The spot is re-aimed until 70% of the way, at where the XCoM will be when
    the foot lands (`predict`: the linear inverted pendulum's divergence from the support's
    edge, x e^(w0 t) for the time left), plus `margin`. Once down (or 1.6 x `swing` s) it is
    held like a snapped one. `drive` > 0 replaces the string with stronger leg muscles: extra
    joint torques (inner, like the muscles', so no momentum from outside) on the swing
    leg, up to `drive` x each joint's peak, a stiff PD along a path in joint angles from where
    the leg is to the snap's IK solution for the spot (re-solved until 70% of the way), the
    knee bent `knee_lift` rad and the hip `hip_lift` more mid-swing to clear the clay; that
    foot's own effort drops to its floor meanwhile so the policy's PD doesn't fight it.
    Tried as helpers (2026-11-21, 96 back / forward catch starts, 17:23's policy, which alone
    keeps 33 up; the snap with no extras 67, with spin and hips 90): the outside string 19-36
    (pushes the body into the fall), the paired one 42-52 (its footsteps 14 cm off the spot,
    median), the joint drive 1-6 (the swing leg still carries weight: driving it drags or
    folds it). What a snap skips is getting the weight off the swing foot first. Not
    so (2026-11-21, the same starts): with the weight shift first (`shift`, the paired string's
    0.1 s swing after it) the swing foot was freed (load left ~0 of body weight, in 0.06 s
    at 1 x weight; 28% of first footsteps were already unloaded) and landed 22 cm from the spot
    (median), yet only 27-28 survived, under the policy alone: a real swing, however freed,
    arrives too late or too hard; the snap's edge is its instant, still arrival.
    `shift` > 0 puts a weight shift before the string's swing: the stance leg's joints pushed
    by inner torques (tau = -J^T F on that leg's joints, J its sole's Jacobian: the clay then
    pushes the body with F, `shift` x body weight, from the CoM toward the stance foot) until
    the swing foot carries under `unload` x body weight (its contact forces) or `shift_max`
    s; only then does the swing start (log: the shift's length and the load it left).
    `log`: per footstep (t it began, foot, k then, landed share 1.0,
    distance from the spot at landing m, [])."""

    LEG = ("hip_flex", "hip_abd", "hip_rot", "knee", "ankle_flex", "ankle_inv")

    def __init__(self, trigger=0.05, delay=0.0, margin=0.05, hold=1.5, settle=0.3, release_k=-0.05,
                 effort=1.0, max_n=4, gap=0.2, land_tol=0.02, back_off=0.1, prefer=1.5, spin=0,
                 max_qd=20.0, flat=0.3, rise=0.0, body=0,
                 swing=0.0, pull=1.0, lift=0.08, predict=1, pair=1,
                 drive=0.0, knee_lift=0.7, hip_lift=0.2, floor=1,
                 shift=0.0, shift_max=0.25, unload=0.2):
        self.trigger, self.delay, self.margin = trigger, delay, margin
        self.hold, self.settle, self.release_k, self.effort, self.max_n = hold, settle, release_k, effort, max_n
        self.gap, self.land_tol, self.back_off, self.prefer = gap, land_tol, back_off, prefer
        self.spin, self.max_qd, self.flat, self.rise, self.body = spin, max_qd, flat, rise, body
        self.swing, self.pull, self.lift, self.predict, self.pair = swing, pull, lift, predict, pair
        self.drive, self.knee_lift, self.hip_lift, self.floor = drive, knee_lift, hip_lift, floor
        self.shift, self.shift_max, self.unload = shift, shift_max, unload
        self.string = None         # swing mode: the footstep being pulled ({i, t0, d0, start, spot, ...})
        self.pull_log = []         # swing mode: per substep, the string's force (N) while pulling
        self.log = []
        self.jumps = []            # what each snap itself did (CoM shift, velocity change along the fall, k)
        self.foot = None           # held foot
        self.last = None           # last snapped foot
        self.since = None          # when the XCoM first went past `trigger`
        self.t_snap, self.t_in = -1e9, 0.0

    def _leg(self, env, i):
        m, w = env.model, env.me
        side = ("l", "r")[i]
        js = [m.joint(w.p + f"{n}_{side}").id for n in self.LEG]
        return np.array([m.jnt_qposadr[j] for j in js]), np.array([m.jnt_dofadr[j] for j in js]), js

    def _solve(self, env, i, spot_xy, ground):
        """IK on a scratch copy: foot i's sole centre over spot_xy, its lowest point on the clay,
        turned flat with weight `flat` (under 1: a tilted landing, heel or edge first, allowed).
        With `body`, the hips' height and the other leg move too, that foot held where it is.
        Returns (qpos, miss m, the swing leg's joints at a limit)."""
        from .wrestler import geom_low, orientation_error, rotz
        m, d, w = env.model, env.data, env.me
        qa, da, js = self._leg(env, i)
        qa_v, da_v, lo, hi = list(qa), list(da), [m.jnt_range[j][0] for j in js], [m.jnt_range[j][1] for j in js]
        g, go = int(w.foot_geoms[i]), int(w.foot_geoms[1 - i])
        fb, fbo = int(m.geom_bodyid[g]), int(m.geom_bodyid[go])
        if self.body:
            q2, d2, j2 = self._leg(env, 1 - i)
            qa_v += list(q2) + [w.root_q + 2]                 # the hips up or down only (moving them
            da_v += list(d2) + [w.root_d + 2]                 # along would carry the CoM into the fall)
            lo += [m.jnt_range[j][0] for j in j2] + [-np.inf]
            hi += [m.jnt_range[j][1] for j in j2] + [np.inf]
        qa_v, da_v, lo, hi = np.array(qa_v), np.array(da_v), np.array(lo), np.array(hi)
        target = np.array([spot_xy[0], spot_xy[1]])
        _, Rh, _ = w.heading(d)
        R_des = rotz(float(np.arctan2(Rh[1, 0], Rh[0, 0])))
        keep_p, keep_R = d.geom_xpos[go].copy(), d.xmat[fbo].reshape(3, 3).copy()
        sc = mujoco.MjData(m)
        sc.qpos[:] = d.qpos
        jp, jr = np.zeros((3, m.nv)), np.zeros((3, m.nv))
        jp2, jr2 = np.zeros((3, m.nv)), np.zeros((3, m.nv))
        for _ in range(100):
            mujoco.mj_kinematics(m, sc)
            mujoco.mj_comPos(m, sc)
            mujoco.mj_jacGeom(m, sc, jp, None, g)
            mujoco.mj_jacBody(m, sc, None, jr, fb)
            pos = sc.geom_xpos[g]
            err = [target[0] - pos[0], target[1] - pos[1], (ground + 0.002) - geom_low(m, sc, g),
                   *(self.flat * orientation_error(sc.xmat[fb].reshape(3, 3), R_des))]
            rows = [jp[:, da_v], self.flat * jr[:, da_v]]
            if self.body:                                     # the stance foot stays put
                mujoco.mj_jacGeom(m, sc, jp2, None, go)
                mujoco.mj_jacBody(m, sc, None, jr2, fbo)
                err += [*(keep_p - sc.geom_xpos[go]), *orientation_error(sc.xmat[fbo].reshape(3, 3), keep_R)]
                rows += [jp2[:, da_v], jr2[:, da_v]]
            J, e = np.vstack(rows), np.array(err)
            dq = J.T @ np.linalg.solve(J @ J.T + 1e-3 * np.eye(len(e)), e)
            sc.qpos[qa_v] = np.clip(sc.qpos[qa_v] + np.clip(dq, -0.2, 0.2), lo, hi)
        mujoco.mj_kinematics(m, sc)
        miss = float(np.linalg.norm([*(target - sc.geom_xpos[g][:2]), (ground + 0.002) - geom_low(m, sc, g)]))
        if self.body:
            miss = max(miss, float(np.linalg.norm(keep_p - sc.geom_xpos[go])))
        q = sc.qpos.copy()
        at = [n + ("-" if v - x < y - v else "+") for n, v, x, y in zip(self.LEG, q[qa], lo, hi)
              if min(v - x, y - v) < np.radians(1.0)]
        return q, miss, at

    def _stop_foot(self, env, i):
        """Leg joint speeds so foot i is still (cancelling what the rest of the body gives it)."""
        m, d, w = env.model, env.data, env.me
        _, da, _ = self._leg(env, i)
        g = int(w.foot_geoms[i])
        jp, jr = np.zeros((3, m.nv)), np.zeros((3, m.nv))
        mujoco.mj_jacGeom(m, d, jp, None, g)
        mujoco.mj_jacBody(m, d, None, jr, int(m.geom_bodyid[g]))
        J = np.vstack([jp, jr])
        v = d.qvel.copy()
        v[da] = 0.0
        qd = np.linalg.lstsq(J[:, da], -(J @ v), rcond=1e-3)[0]
        d.qvel[da] = np.clip(qd, -self.max_qd, self.max_qd)
        mujoco.mj_forward(m, d)

    def _momenta(self, env):
        m, d, w = env.model, env.data, env.me
        root = int(m.jnt_bodyid[m.joint(w.p + "root").id])
        mujoco.mj_subtreeVel(m, d)
        return d.subtree_linvel[root].copy(), d.subtree_angmom[root].copy()

    def _cancel_spin(self, env):
        """Root velocities changed so the body's angular momentum about its CoM is 0 and its
        CoM velocity is what it was (both linear in the root's 6 velocities: solved directly)."""
        m, d, w = env.model, env.data, env.me
        r = w.root_d
        v0, L0 = self._momenta(env)
        base = d.qvel[r:r + 6].copy()
        A = np.zeros((6, 6))
        for j in range(6):
            d.qvel[r:r + 6] = base
            d.qvel[r + j] += 1.0
            mujoco.mj_forward(m, d)
            v, L = self._momenta(env)
            A[:3, j], A[3:, j] = v - v0, L - L0
        d.qvel[r:r + 6] = base + np.linalg.solve(A, np.concatenate([np.zeros(3), -L0]))
        mujoco.mj_forward(m, d)

    def _apply(self, env, i, q):
        m, d, w = env.model, env.data, env.me
        d.qpos[:] = q
        mujoco.mj_forward(m, d)
        self._stop_foot(env, i)
        if self.spin:
            for _ in range(3):                      # (each re-stop of the foot moves the momenta a little)
                self._cancel_spin(env)
                self._stop_foot(env, i)
        o, Rh, _ = w.heading(d)        # the policy's target for that foot jumps with it
        w.targets_local[2 + i] = Rh.T @ (d.site_xpos[w.site[("foot_l", "foot_r")[i]]] - o)

    def _snap(self, env, X, t):
        m, d, w = env.model, env.data, env.me
        root = int(m.jnt_bodyid[m.joint(w.p + "root").id])
        hip = d.subtree_com[root][:2].copy()
        want = X["x"] + self.margin * X["leg"] * X["u"]
        feet = [d.geom_xpos[int(g)][:2] for g in w.foot_geoms]
        dist = [float(np.linalg.norm(want - f)) for f in feet]
        order = [int(np.argmin(dist)), int(np.argmax(dist))]
        if self.last is not None and order[0] == self.last and dist[1 - self.last] < self.prefer * dist[self.last]:
            order = order[::-1]                       # alternate feet unless the other is far worse
        first_at = None
        for i in order:
            share = 1.0
            while share > 0.0:
                spot = hip + share * (want - hip)
                q, miss, at = self._solve(env, i, spot, X["ground"])
                if first_at is None:
                    first_at = at
                if miss <= self.land_tol:
                    root = int(m.jnt_bodyid[m.joint(w.p + "root").id])
                    mujoco.mj_subtreeVel(m, d)
                    c0, v0 = d.subtree_com[root].copy(), d.subtree_linvel[root].copy()
                    axis = np.array([-X["u"][1], X["u"][0], 0.0])          # tipping toward u: rotation about this
                    Mtot = float(m.body_subtreemass[root])
                    hcom = max(0.3, float(c0[2] - X["ground"]))
                    spin0 = float(d.subtree_angmom[root] @ axis) / (Mtot * hcom)
                    self._apply(env, i, q)
                    X1 = xcom(env, w)
                    u = X["u"]
                    self.jumps.append(dict(t=round(t, 2), dcom=round(float((d.subtree_com[root] - c0)[:2] @ u), 3),
                                           dv=round(float((d.subtree_linvel[root] - v0)[:2] @ u), 3),
                                           k0=round(X["k"], 3), k1=round(X1["k"], 3), spin=round(spin0, 3)))
                    self.log.append((round(t, 2), "lr"[i], round(X["k"], 3), round(share, 2), round(miss, 3), first_at))
                    return i
                share = round(share - self.back_off, 3)
        self.log.append((round(t, 2), "-", round(X["k"], 3), 0.0, None, first_at))
        return None

    def _aim(self, env, X, t_left):
        """Where the footstep should land: the XCoM now, or (predict) when the foot comes down."""
        return aim(env, X, t_left, self.margin, bool(self.predict))

    def _path(self, S, s):
        """The string's point and velocity at swing share s."""
        sc = float(np.clip(s, 0.0, 1.0))
        r = float(np.clip((sc - 0.1) / 0.8, 0.0, 1.0))
        sm = r * r * (3 - 2 * r)
        dsm = (6 * r * (1 - r) / 0.8) if 0.0 < r < 1.0 else 0.0
        xy = S["start"][:2] + (S["spot"] - S["start"][:2]) * sm
        z = S["z0"] + self.lift * np.sin(np.pi * sc)
        T = self.swing
        v = np.array([*((S["spot"] - S["start"][:2]) * dsm / T), self.lift * np.pi * np.cos(np.pi * sc) / T if s < 1 else 0.0])
        return np.array([xy[0], xy[1], z]), v

    def _load(self, env, i) -> float:
        """N on foot i's sole from the clay (its contacts' normal forces)."""
        m, d, w = env.model, env.data, env.me
        g = int(w.foot_geoms[i])
        f6, total = np.zeros(6), 0.0
        for c in range(d.ncon):
            con = d.contact[c]
            if con.geom1 == g or con.geom2 == g:
                mujoco.mj_contactForce(m, d, c, f6)
                total += abs(float(f6[0]))
        return total

    def _push(self, env, S):
        """The weight shift's torques on the stance leg this substep."""
        m, d, w = env.model, env.data, env.me
        j = 1 - S["i"]
        gj = int(w.foot_geoms[j])
        root = int(m.jnt_bodyid[m.joint(w.p + "root").id])
        u = d.geom_xpos[gj][:2] - d.subtree_com[root][:2]
        n = float(np.linalg.norm(u))
        if n < 1e-6:
            return
        F = np.array([*(u / n), 0.0]) * self.shift * S["M"] * gravity(env)
        _, da, _ = self._leg(env, j)
        jp = np.zeros((3, m.nv))
        mujoco.mj_jacGeom(m, d, jp, None, gj)
        d.qfrc_applied[da] += -jp[:, da].T @ F

    def substep(self, env):
        """Each physics substep (Recover.perturb): the string's pull on the swing foot."""
        S = self.string
        if S is None:
            return
        m, d, w = env.model, env.data, env.me
        g = int(w.foot_geoms[S["i"]])
        fb = int(m.geom_bodyid[g])
        if S["phase"] == "shift":
            load = self._load(env, S["i"])
            if load < self.unload * S["M"] * gravity(env) or float(d.time) - S["ts0"] >= self.shift_max:
                S["phase"], S["d0"], S["start"] = "swing", float(d.time), d.geom_xpos[g].copy()
                S["shift_t"], S["load"] = float(d.time) - S["ts0"], load / (S["M"] * gravity(env))
            else:
                self._push(env, S)
                return
        s = (float(d.time) - S["d0"]) / self.swing
        if self.drive > 0.0:
            Q = self.string_q
            sc = float(np.clip(s, 0.0, 1.0))
            sm, dsm = sc * sc * (3 - 2 * sc), 6 * sc * (1 - sc) / self.swing
            bump = np.zeros(len(Q["qa"]))
            bump[self.LEG.index("knee")] = self.knee_lift
            bump[self.LEG.index("hip_flex")] = self.hip_lift
            q_t = Q["q0"] + (Q["q1"] - Q["q0"]) * sm + bump * np.sin(np.pi * sc)
            qd_t = (Q["q1"] - Q["q0"]) * dsm + bump * np.pi * np.cos(np.pi * sc) / self.swing * (sc < 1.0)
            cap = self.drive * Q["peak"]
            kp = cap / 0.1                                   # full extra torque 0.1 rad off the path
            tau = kp * (q_t - d.qpos[Q["qa"]]) + 0.05 * kp * (qd_t - d.qvel[Q["da"]])
            d.qfrc_applied[Q["da"]] += np.clip(tau, -cap, cap)
            S["fmax"] = max(S["fmax"], float(np.max(np.abs(tau) / Q["peak"])))
            return
        p_des, v_des = self._path(S, s)
        vel = np.zeros(6)
        mujoco.mj_objectVelocity(m, d, mujoco.mjtObj.mjOBJ_GEOM, g, vel, 0)
        f = S["kp"] * (p_des - d.geom_xpos[g]) + S["kd"] * (v_des - vel[3:])
        n = float(np.linalg.norm(f))
        if n > S["cap"]:
            f *= S["cap"] / n
        d.xfrc_applied[fb, :3] = f
        if self.pair:                 # its reaction on the pelvis: an inner force (a stronger hip), no push from outside
            d.xfrc_applied[w.b["pelvis"], :3] = -f
        S["fmax"] = max(S["fmax"], float(np.linalg.norm(f)))

    def _end_string(self, env, t):
        m, d, w = env.model, env.data, env.me
        S = self.string
        g = int(w.foot_geoms[S["i"]])
        d.xfrc_applied[int(m.geom_bodyid[g]), :3] = 0.0
        if self.pair:
            d.xfrc_applied[w.b["pelvis"], :3] = 0.0
        miss = float(np.linalg.norm(d.geom_xpos[g][:2] - S["spot"]))
        self.log.append((round(S["t0"], 2), "lr"[S["i"]], round(S["k0"], 3), 1.0, round(miss, 3), [], round(S["fmax"], 0),
                         round(S["shift_t"], 3), round(S["load"], 2)))
        self.string = None
        self.foot, self.last, self.t_snap, self.t_in = S["i"], S["i"], t, 0.0

    def _start_string(self, env, X, t):
        from .wrestler import geom_low
        m, d, w = env.model, env.data, env.me
        feet = [d.geom_xpos[int(g)][:2] for g in w.foot_geoms]
        want = self._aim(env, X, self.swing)
        dist = [float(np.linalg.norm(want - f)) for f in feet]
        i = int(np.argmin(dist))
        if self.last is not None and i == self.last and dist[1 - i] < self.prefer * dist[i]:
            i = 1 - i
        g = int(w.foot_geoms[i])
        thigh = int(m.body(w.p + ("thigh_l", "thigh_r")[i]).id)
        M = float(m.body_subtreemass[int(m.jnt_bodyid[m.joint(w.p + "root").id])])
        cap = self.pull * M * gravity(env)
        kp = cap / 0.05
        if self.drive > 0.0:
            qa, da, _ = self._leg(env, i)
            q_star, _, _ = self._solve(env, i, want, X["ground"])
            peak = w.kp_full / 4.0                       # (wrestler.KP_PER_PEAK: kp_full = 4 x peak torque)
            jidx = [list(w.dadr).index(x) for x in da]
            self.string_q = dict(qa=qa, da=da, q0=d.qpos[qa].copy(), q1=q_star[qa].copy(), peak=peak[jidx])
        self.string = dict(i=i, t0=t if self.shift <= 0.0 else None, d0=float(d.time), ts0=float(d.time),
                           phase="swing" if self.shift <= 0.0 else "shift", shift_t=0.0, load=-1.0, M=M,
                           start=d.geom_xpos[g].copy(), spot=want,
                           z0=X["ground"] + float(m.geom_size[g][2]) + 0.002 + float(d.geom_xpos[g][2] - geom_low(m, d, g) - m.geom_size[g][2]),
                           kp=kp, kd=2.0 * np.sqrt(kp * float(m.body_subtreemass[thigh])), cap=cap, k0=X["k"], fmax=0.0)

    def _target(self, w, d, e, p_world):
        """The action values putting effector e's target at a world point."""
        o, Rh, _ = w.heading(d)
        off = Rh.T @ (p_world - o) - w.t_center[e] - w.target_offset[e]
        off[1] *= w.mirror_y[e]
        return np.clip(np.where(off >= 0, off / w.t_pos[e], off / w.t_neg[e]), -1.0, 1.0)

    def act(self, env, a, t):
        from .wrestler import A_EFFORT, A_TARGETS, geom_low
        d, w = env.data, env.me
        X = xcom(env, w)
        if self.string is not None and self.string["phase"] == "shift":
            a = np.array(a, dtype=float)
            a[A_EFFORT.start + 2] = a[A_EFFORT.start + 3] = 2.0 * self.effort - 1.0
            return a
        if self.string is not None:                      # swing mode: pulling a foot over
            S = self.string
            if S["t0"] is None:
                S["t0"] = t
            s = (t - S["t0"]) / self.swing
            if s < 0.7:
                S["spot"] = self._aim(env, X, (1.0 - s) * self.swing)
                if self.drive > 0.0:
                    self.string_q["q1"] = self._solve(env, S["i"], S["spot"], X["ground"])[0][self.string_q["qa"]]
            g = int(w.foot_geoms[S["i"]])
            other = int(w.foot_geoms[1 - S["i"]])
            down = geom_low(env.model, d, g) <= geom_low(env.model, d, other) + 0.02
            if s >= 1.0 and down or s >= 1.6:
                self._end_string(env, t)
            else:
                e = 2 + S["i"]
                a = np.array(a, dtype=float)
                if self.drive > 0.0:
                    a[A_EFFORT.start + e] = -1.0 if self.floor else 2.0 * self.effort - 1.0   # (floor: its own PD let go)
                    a[A_EFFORT.start + 2 + (1 - S["i"])] = 2.0 * self.effort - 1.0
                    return a
                site_off = d.site_xpos[w.site[("foot_l", "foot_r")[S["i"]]]] - d.geom_xpos[g]
                a[A_TARGETS.start + 3 * e:A_TARGETS.start + 3 * e + 3] = self._target(w, d, e, self._path(S, s)[0] + site_off)
                a[A_EFFORT.start + 2] = a[A_EFFORT.start + 3] = 2.0 * self.effort - 1.0
                return a
        if self.foot is not None:                        # holding: done once back inside a while
            self.t_in = self.t_in + env.dt if X["k"] < self.release_k else 0.0
            if self.t_in >= self.settle or t - self.t_snap >= self.hold:
                self.foot = None
        if X["k"] > self.trigger and len(self.log) < self.max_n and t - self.t_snap >= self.gap:
            self.since = t if self.since is None else self.since
            if t - self.since >= self.delay:
                if self.swing > 0.0:
                    self._start_string(env, X, t)
                    self.since, self.foot = None, None
                    return self.act(env, a, t)
                i = self._snap(env, X, t)
                self.t_snap, self.since = t, None
                if i is not None:
                    self.foot, self.last, self.t_in = i, i, 0.0
        elif X["k"] <= self.trigger:
            self.since = None
        if self.foot is None:
            return a
        i = self.foot
        e = 2 + i
        o, Rh, _ = w.heading(d)
        p = Rh.T @ (d.site_xpos[w.site[("foot_l", "foot_r")[i]]] - o)    # stay planted where it is
        off = p - w.t_center[e] - w.target_offset[e]
        off[1] *= w.mirror_y[e]
        a = np.array(a, dtype=float)
        a[A_TARGETS.start + 3 * e:A_TARGETS.start + 3 * e + 3] = np.clip(
            np.where(off >= 0, off / w.t_pos[e], off / w.t_neg[e]), -1.0, 1.0)
        a[A_EFFORT.start + 2] = a[A_EFFORT.start + 3] = 2.0 * self.effort - 1.0
        if self.rise > 0.0:            # and ask for the hips up to `rise` x standing, so the legs can reach
            from .wrestler import A_HEIGHT, height_action
            a[A_HEIGHT] = max(float(a[A_HEIGHT]), height_action(self.rise, w.height_base))
        return a


def release(env, u: np.ndarray, extra: float, w=None) -> tuple[float, float]:
    """An angled start let go already tipping toward u: the body set rotating about the
    support (`tip`) so its XCoM lands `extra` x leg length further past the soles' edge
    along u than the resting CoM is. Returns (the XCoM's k, the CoM speed added)."""
    m, d = env.model, env.data
    w = w or env.me
    mujoco.mj_forward(m, d)
    root = int(m.jnt_bodyid[m.joint(w.p + "root").id])
    centre, corners = support(env, w)
    edge = max(float((c - centre) @ u) for c in corners)
    k_rest = (float((d.subtree_com[root][:2] - centre) @ u) - edge) / pelvis_height(w.k, w.mods)
    k = min(k_rest + extra, RELEASE_K_MAX)
    return k, tip(env, u, k, w)


# irrational steps (Kronecker / golden-ratio sequences): episode i's u_j = frac(0.5 + i x STEPS[j])
# spreads every draw evenly over 0..1 for any run of episodes, and differently for each draw
STEPS = (0.6180339887, 0.7548776662, 0.5698402910, 0.4142135624, 0.7320508076)


def quantiles(i: int | None, rng) -> np.ndarray:
    """The five 0..1 draws of a start (direction, its spread, k or the lean force, the lean's
    duration, the lean's sway): random in training (i None), else episode i's evenly spread
    ones, the same on every eval body."""
    if i is None:
        return rng.random(len(STEPS))
    return np.array([(0.5 + i * s) % 1.0 for s in STEPS])



# ---------------------------------------------------------------------- angled
ANGLE_LO = 5.0          # deg: the smallest lean drawn
REACH_LO = 0.0          # m
SOLE_TILT_OK = 3.0      # deg: a start whose soles can't be laid flat to within this is redrawn
SOLE_GAP_OK = 0.01      # m: and both soles within this of the clay
# past difficulty 1 (the `release` dial, difficulty.OVERSHOOT): angled starts are let go
# tipping, their XCoM up to `release` x leg length further out than the resting CoM, never
# past RELEASE_K_MAX (catch's top, a hard shove's worth). At 1 and below (the gate) none
RELEASE_K_MAX = 0.35
# capture shaping (Recover.task_reward): potential cap_phi x exp(-max(0, k) / cap_scale)
# on the XCoM's k now (xcom_k), so a footstep that brings it back over the feet pays at once
CAP_LIFT = 0.08          # m: a foot this far above the lower one's sole still counts
ANGLED_K_MAX = 0.35     # a start whose resting CoM is further past the soles' edge (x leg length) is redrawn
SELF_PEN_OK = 0.01      # m: a start whose parts overlap (not neighbours) more than this is redrawn
PLAN_ITERS = 12         # IK passes for the moved hands and feet (Wrestler.plan, warm-started)
LEG_ITERS = 5           # leg-straightening passes after the lean


def _rot(axis: np.ndarray, ang: float) -> np.ndarray:
    """Quaternion (w, x, y, z) of a rotation by ang about the unit axis."""
    return np.array([np.cos(ang / 2), *(np.sin(ang / 2) * axis)])


def _sole_err(env, w) -> np.ndarray:
    """Each sole's tilt as the world x, y of its up axis (0, 0 = flat), stacked (4,)."""
    d = env.data
    return np.concatenate([d.xmat[w.b[f"foot_{s}"]].reshape(3, 3)[:2, 2] for s in ("l", "r")])


def _leg_err(env, w) -> np.ndarray:
    """Both soles' tilt (_sole_err) and how much higher the left sole's lowest point is
    than the right's: all 0 when both lie flat on the clay at once."""
    from .wrestler import geom_low
    gl, gr = (geom_low(env.model, env.data, int(g)) for g in w.foot_geoms)
    return np.append(_sole_err(env, w), gl - gr)


def overshoot(env, w=None) -> tuple[float, np.ndarray]:
    """(k, u): how far the CoM, at rest, is past the support's edge along its own
    direction from the support's centre, x leg length (under 0: inside), and that direction."""
    m, d = env.model, env.data
    w = w or env.me
    root = int(m.jnt_bodyid[m.joint(w.p + "root").id])
    centre, corners = support(env, w)
    off = d.subtree_com[root][:2] - centre
    n = float(np.linalg.norm(off))
    u = off / n if n > 1e-6 else np.array([1.0, 0.0])
    edge = max(float((c - centre) @ u) for c in corners)
    return (n - edge) / pelvis_height(w.k, w.mods), u


def angled(env, u: np.ndarray, theta: float, reach: float, rng, tries: int = 8) -> dict:
    """Re-pose the wrestler (standing, at handover) leaned `theta` (rad) toward u (world xy,
    unit) as a rigid body about its feet, with each hand target moved up to `reach` m in
    any direction and each foot up to `reach` m along the clay (Wrestler.plan, the policy's
    own IK), the ankles turned so both soles lie flat, and let go from rest. A start is
    valid when both soles lie flat on the clay (SOLE_TILT_OK, SOLE_GAP_OK), nothing else is
    lowest, no two parts overlap (SELF_PEN_OK), and the resting CoM is at most ANGLED_K_MAX
    past the soles' edge; else it is redrawn with the lean and reach shrunk (x 0.85, x 0.8).
    Returns {theta, reach, k, tries, valid}; an invalid last try is left as the plain start."""
    m, d, w = env.model, env.data, env.me
    r = w.root_q
    base_q = d.qpos[w.qadr].copy()
    base_quat = d.qpos[r + 3:r + 7].copy()
    xy = d.qpos[r:r + 2].copy()
    o, Rh, _ = w.heading(d)
    from .wrestler import EFFECTORS
    t0 = np.array([(d.site_xpos[w.site[e]] - o) @ Rh for e in EFFECTORS])
    pitch = float(w.pelvis_pitch)
    names = list(w.joint_names)
    legs = np.array([names.index(f"{j}_{s}") for s in ("l", "r")
                     for j in ("hip_flex", "hip_abd", "knee", "ankle_flex", "ankle_inv")])
    axis = np.cross([0.0, 0.0, 1.0], [u[0], u[1], 0.0])
    axis /= np.linalg.norm(axis)
    rejects = []                     # why each redrawn try was turned down
    for k in range(tries):
        offs = np.zeros((len(EFFECTORS), 3))
        for i, e in enumerate(EFFECTORS):
            if e.startswith("hand"):
                v = rng.normal(size=3)
            elif e.startswith("foot"):
                v = np.array([*rng.normal(size=2), 0.0])
            else:
                continue
            offs[i] = v / max(np.linalg.norm(v), 1e-9) * rng.uniform(REACH_LO, reach)
        w.q_des = base_q.copy()
        w.targets_local = t0 + offs
        w.pelvis_pitch = pitch
        for _ in range(PLAN_ITERS):
            w.plan(d)
        q = w.q_des.copy()
        quat = np.zeros(4)
        mujoco.mju_mulQuat(quat, _rot(axis, theta), base_quat)

        def place(qq):
            w.set_pose(d, dict(zip(names, qq)), xy=xy, pitch=pitch, quat=quat)
            mujoco.mj_forward(m, d)
        # bend both legs (hips, knees, ankles) until the soles lie flat at one height:
        # Gauss-Newton on finite differences, the smallest change that does it
        for _ in range(LEG_ITERS):
            place(q)
            err = _leg_err(env, w)
            if np.max(np.abs(err)) < 1e-3:
                break
            J = np.zeros((len(err), len(legs)))
            for c, idx in enumerate(legs):
                qq = q.copy()
                qq[idx] += 1e-3
                place(qq)
                J[:, c] = (_leg_err(env, w) - err) / 1e-3
            step = np.linalg.lstsq(J, -err, rcond=None)[0]
            q[legs] = np.clip(q[legs] + np.clip(step, -0.2, 0.2), w.q_lo[legs], w.q_hi[legs])
        place(q)
        tilt = np.degrees(np.arcsin(np.clip(np.max(np.abs(_sole_err(env, w))), 0.0, 1.0)))
        from .wrestler import geom_low
        lows = {int(g): geom_low(m, d, g) for g in w.geoms}
        lowest = min(lows, key=lows.get)
        gaps = [lows[int(g)] - lows[lowest] for g in w.foot_geoms]
        pen = 0.0
        for c in d.contact[:d.ncon]:
            b1, b2 = int(m.geom_bodyid[c.geom1]), int(m.geom_bodyid[c.geom2])
            if c.geom1 in w.geoms and c.geom2 in w.geoms and m.body_parentid[b1] != b2 and m.body_parentid[b2] != b1:
                pen = max(pen, -float(c.dist))
        kk, _ = overshoot(env, w)
        valid = (tilt <= SOLE_TILT_OK and lowest in w.foot_geoms and max(gaps) <= SOLE_GAP_OK
                 and pen <= SELF_PEN_OK and kk <= ANGLED_K_MAX)
        why = [n for n, bad in (("tilt %.1f" % tilt, tilt > SOLE_TILT_OK),
                                ("lowest %s" % m.geom(lowest).name[len(w.p):], lowest not in w.foot_geoms),
                                ("gap %.3f" % max(gaps), max(gaps) > SOLE_GAP_OK),
                                ("overlap %.3f" % pen, pen > SELF_PEN_OK), ("k %.2f" % kk, kk > ANGLED_K_MAX)) if bad]
        if valid:
            return {"theta": theta, "reach": reach, "k": kk, "tries": k + 1, "valid": True, "why": rejects}
        rejects.append(", ".join(why))
        theta, reach = theta * 0.85, reach * 0.8
    w.set_pose(d, dict(zip(names, base_q)), xy=xy, pitch=pitch, quat=base_quat)
    mujoco.mj_forward(m, d)
    return {"theta": 0.0, "reach": 0.0, "k": overshoot(env, w)[0], "tries": tries, "valid": False, "why": rejects}
