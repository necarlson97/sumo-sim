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
swing did worse than no help, so both were removed (2026-11-24; FootstepPlan and the Rescue diagnostic
are in git before then, commit e07f945, with footstep_plan.gd's ground marker) and the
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
from .sole import sole_frame, sole_half_of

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
        c, R, half = sole_frame(m, d, g)            # (a rounded sole as its box)
        sx, sy = half[:2]
        for a in (-1, 1):
            for b in (-1, 1):
                corners.append((c + R[:, 0] * a * sx + R[:, 1] * b * sy)[:2])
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
    ground = min(float(sole_frame(m, d, g)[0][2] - sole_half_of(m, g)[2]) for g in w.foot_geoms)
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
