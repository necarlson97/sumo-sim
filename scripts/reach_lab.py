"""The reach lab (no training): can A take each grip of the grip menu (sumo/grip_menu.py: belt anywhere, belt behind the
hips, a hand on each wrist, both on one wrist, a hug round the belly, hooks behind the head, on the shoulder blades and
behind the hips) against each dummy posture, and what pull does each carry while A keeps its balance? The scripted
grips are the feasibility check, the help and the calibration for a grip rung (the user, 2026-12-30: cue a grip, teach
letting go and regrabbing, pay the most pull a grip can exert).

Per eval body (the gate's, as pull_probe.py), per posture (pull_posture's own / arms_up / lean / upright, and the lab's
"reach": both hands far forward at the belly), per seed, per plan:

  start stand (default)  A and B face to face, each grip's GAP m between the trunks' fronts; B takes its posture over
                         SETTLE s (A the policy), A's pelvis held where it stood (`_hold_a`, until placed; --free-a off)
  start moment           the live policy plays until A is within --gap of B, then a snapshot every plan plays from
  dummy stone (default)  B's pose held, hands open, braced upright and anchored (`_stone`: drills' brace and anchor)
  dummy statue           lift's statue with its legs (arms held, the rest the standing dummy): falls under A's reach often
  dummy rung             pull's dummies (the runner or the leaner) in the posture

  own   the policy alone (where its hands go now)
  GRIP  each of grip_menu.NAMES: the hands driven along the grip's path (waypoints round B, `slots`; a waypoint passed
        within WP_NEAR or after WP_T), the grip closing on the last stretch when on the grip's region (`hand_ok`) or
        near its spot (hook_pelvis open: pressing only); A leaning in and sinking for the deep grips (LEAN_IN)

The policy keeps everything the script doesn't (legs, trunk). Placed: both hands at their path's last point (in across B's back, for the wrapping grips) and on the grip's
region (contact or hold, `grip_menu.hand_ok`: its parts, behind the named part where it asks) for PLACED_S s, within
--reach s. Once placed, the
test pull (pull_yank_lab's whole-body yank, its first lab's best without the catch step): over PULL_RISE s each hand's
target drawn PULL_IN m along B's facing and PULL_DOWN m down from its spot, the head PULL_LEAN m back and the hips
PULL_SINK m lower, full effort, held to the end. Measured per play: placed and when; over --hold s the time both hands
were on the grip, the longest unbroken run, the hands' pull on B while on it (pull_place.pull_of: along B's facing plus
down; mean and best 0.3 s, N and in A's weights) and the same counted only while balanced (A's own XCoM inside A's own
feet, recover.xcom_k <= 0: A would stay up were B to let go; a hang off the stone scores nothing); A down, B down.

FIRM (a candidate pass): placed, both on >= --firm-s s unbroken, a balanced mean pull of at least --firm-w x A's
weight, A up to the end.

    .venv\\Scripts\\python.exe scripts\\reach_lab.py [--n 2] [--types pull] [--postures own,arms_up,lean,upright,reach | grip]
        [--plans own,belt_any,...] [--start stand|moment] [--dummy stone|statue|rung] [--free-a] [--model ZIP]
        [--procs 5] [--record N] [--out runs\\reach_lab\\NAME]

`--record N` writes each body's first N seeds' plays as replays (`<out>/replays/<plan>_<posture>_<body>_<type>_<seed>
_<firm|placed|missed>.json`, meta "note"), for the replay grid (`--match=hug_*.json`, ...)."""
import argparse
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(0, ROOT)
from sumo.grip_menu import NAMES as GRIP_NAMES  # noqa: E402

POSTURES = ("own", "arms_up", "lean", "upright", "reach")
# "reach" (the lab's, 2026-12-30, the user: a dummy reaching forward makes the wrist easier): both hands far forward
# at the belly's height
REACH_DIMS = {0: 1.0, 1: -0.2, 2: 0.35, 3: 1.0, 4: -0.2, 5: 0.35}
GAP = {"belt_any": 0.15, "belt_lift": 0.05, "wrists_each": 0.35, "wrist_two": 0.35, "hug": 0.03, "hook_head": 0.12,
       "hook_chest": 0.08, "hook_pelvis": 0.05, "own": 0.15}   # m between the trunks' fronts (the stand start)
# A's posture while reaching (the deep grips): (pelvis pitch action, forward; hips lowered, m). The spots behind B sit
# 0.73-0.9 m from the shoulder against a 0.68 m arm (median on median): the chest leans in and the hips sink
LEAN_IN = {"belt_lift": (0.6, 0.15), "hook_pelvis": (0.6, 0.15), "hug": (0.5, 0.1), "hook_chest": (0.4, 0.0),
           "hook_head": (0.0, -0.1)}
SETTLE = 0.4           # s B taking its posture (A the policy) before the reach (the stand start)
WP_NEAR = 0.07         # m: a hand moves on to its next waypoint this near it
WP_T = 0.6             # s: or after this long at one
GRIP_NEAR = 0.06       # m: a hand's grip closes this near its spot (or on its region)
PLACED_S = 0.2         # s both on the grip before the test pull
# the test pull: pull_yank_lab's FIRST plan without its catch step (its whole-body yank, ~780 N median from a belt hold)
PULL_IN, PULL_DOWN, PULL_SINK, PULL_LEAN, PULL_RISE = 0.39, 0.41, 0.3, 0.35, 0.18
# the test pull's downward part per grip (m; else PULL_DOWN): a hand hooked behind the hips or round the belly is
# dragged off the bottom by a downward pull (runs/reach_lab/grips_in2 hook_pelvis sheet), so those pull in only
HOOK_PART = {"hook_chest": "chest", "hook_head": "head", "hook_pelvis": "mawashi"}   # hooks pull along the hand's
# inward normal on this part (toward its axis), from where the hand was placed: straight along B's facing slid them
# round B's sides and off
PULL_BODY = {"hook_chest": (0.0, 0.0), "hook_head": (0.0, 0.0)}   # (lean, sink) in the
# test pull: a hook pulls with its arms, the body kept in (leaning back or sinking took the hands past their reach,
# round B's sides and off: hook_chest 880 N without, 150 with)
SWIVEL = {"hook_chest": 0.8, "hook_head": 0.8}   # the elbows swung out and up (A_SWIVEL) to wrap round B's arms / head
PULL_DOWN_BY = {"belt_lift": 0.0, "hook_pelvis": 0.0, "hook_chest": 0.1}      # (the hug pulled 5x more with it: kept)
AFTER = 1.0            # s watched after the hold


def _target(A, d, a, h, p):
    from sumo.wrestler import A_TARGETS
    o, Rh, _ = A.heading(d)
    off = (p - o) @ Rh - A.t_center[h] - A.target_offset[h]
    off[1] *= A.mirror_y[h]
    a[A_TARGETS.start + 3 * h:A_TARGETS.start + 3 * h + 3] = np.clip(
        np.where(off >= 0, off / A.t_pos[h], off / A.t_neg[h]), -1, 1)


def gm_grips():
    from sumo import grip_menu as gm
    return gm.GRIPS


def _guard(env, a):
    """A's hands up in front of B's chest, apart, open (the settle's)."""
    from sumo import grip_menu as gm
    from sumo.wrestler import A_GRIP
    d, A = env.data, env.me
    c, ax, r, h = gm._cap(env, "chest")
    s_ = gm._lat(ax)
    for h_, sg in ((0, 1.0), (1, -1.0)):
        p = [c + (r + 0.2) * gm.fwd(env) + k * 0.2 * s_ - 0.05 * gm.UP for k in (1.0, -1.0)]
        hand = d.site_xpos[A.site["hand_" + "lr"[h_]]]
        _target(A, d, a, h_, min(p, key=lambda q: float(np.linalg.norm(q - hand))))
        a[A_GRIP.start + h_] = -1.0


def _gap(env):
    d = env.data
    return float(np.linalg.norm(d.xpos[env.me.b["pelvis"]][:2] - d.xpos[env.opp.b["pelvis"]][:2]))


def _down(env, i):
    return bool(env.fell(i) or env.events["out_of_ring"][i])


def _moment(env, pol, gap_at):
    """Play the policy from reset to the moment A comes into reach: (snapshot, None) or (None, why)."""
    while env.t < 8.0:
        env.step(np.array(pol(env.observe(0)), float))
        if _down(env, 1):
            return None, "B down before reach"
        if _down(env, 0):
            return None, "A down before reach"
        if _gap(env) <= gap_at:
            return env.snapshot(), None
    return None, "never in reach"


def _stand(env, gap):
    """The stand start: A and B moved face to face along the line between them, `gap` m between their trunks' fronts,
    standing (`DrillsAll._front`)."""
    import mujoco
    from sumo.stages.drills import DrillsAll
    A, B, d, m = env.me, env.opp, env.data, env.model
    pa, pb = d.xpos[A.b["pelvis"]][:2].copy(), d.xpos[B.b["pelvis"]][:2].copy()
    u = pb - pa
    u /= max(float(np.linalg.norm(u)), 1e-6)
    mid = 0.5 * (pa + pb)
    yaw = float(np.arctan2(u[1], u[0]))

    def place(sep):
        A.set_pose(d, xy=mid - 0.5 * sep * u, yaw=yaw)
        B.set_pose(d, xy=mid + 0.5 * sep * u, yaw=yaw + np.pi)
        mujoco.mj_forward(m, d)
        mujoco.mj_subtreeVel(m, d)

    place(1.5)
    place(DrillsAll._front(env, A, u) + DrillsAll._front(env, B, -u) + gap)


def _statue(st, posture):
    """B as lift's statue with its legs (`DrillsAll.opponent_action`, `lift_legs`): its arms held where they were, hands
    open, never grabbing back; everything else the drills' standing dummy (stand_perturbed's policy, standing still facing
    A), so B stands its ground and catches itself with its own feet. `posture`'s targets set over it in full from the
    start (lean too: no ramp). (A statue held whole topples in ~2.5 s on the human body, A untouched.)"""
    from sumo.env import _pad_action
    from sumo.stages.drills import Drills, DrillsAll
    from sumo.wrestler import A_GRIP

    def act(env):
        a = env.opp.hold_action()
        a[A_GRIP] = -1.0
        p = _pad_action(super(Drills, st).opponent_action(env))     # (the standing dummy)
        a = np.where(DrillsAll._arm_dims(), a, p)
        dims = REACH_DIMS if posture == "reach" else st.POSTURE_DIMS.get(posture) or {}
        for i, v in dims.items():
            a[i] = v
        return a
    st.opponent_action = act


STONE_LEAN = (0.6, 1.2)    # rad: the stone statue's brace full below, none past (`DrillsAll._brace`)
STONE_CAP = 3.0            # x M g N m: its most righting torque
STONE_SLACK = 0.03         # m: its anchor's slack (`DrillsAll._anchor`, strike's spring, 4 x M g a metre)


def _stone(st, posture):
    """B as a stone statue: its whole pose held (hands open, `posture`'s arm and trunk targets set in full), braced
    upright (`DrillsAll._brace`, spread over every body: the lift / strike brace, full level, `STONE_LEAN`,
    `STONE_CAP`) and anchored where it was placed (`_anchor`, `STONE_SLACK`): it hardly falls or moves, so a grip's
    pull is measured against a fixed body. A hang off it scores nothing: the lab's pull counts only while A's own XCoM
    is inside A's own feet ("balanced"). (A pelvis pinned by a stiff spring of its own blew up in contact.)"""
    from sumo.wrestler import A_GRIP

    def act(env):
        a = env.opp.hold_action()
        a[A_GRIP] = -1.0
        dims = REACH_DIMS if posture == "reach" else st.POSTURE_DIMS.get(posture) or {}
        for i, v in dims.items():
            a[i] = v
        return a
    st.opponent_action = act
    st.strike_anchor_slack = STONE_SLACK
    st._anchor_at = None
    orig = type(st).perturb.__get__(st)       # (the class's: a stage kept across plays isn't wrapped again and again)

    def perturb(env, dt):
        orig(env, dt)
        st._brace(env, level=1.0, lean_range=STONE_LEAN, cap=STONE_CAP, spread=True)
        st._anchor(env, 1.0)
        at = getattr(env, "_lab_a_at", None)
        if at is not None:
            _hold_a(env, at)
    st.perturb = perturb


def _hold_a(env, at):
    """A's pelvis held near `at` (world xy) while the hands reach (`--hold-a`): strike's anchor (`DrillsAll._anchor`)
    on A, past STONE_SLACK, 4 x M g a metre, capped 1.5 M g. The policy's legs back A away from a close start (gap
    0.85 -> 1.35 m in 1.5 s), so the spots behind B left the arms' reach; let go once the grip is placed."""
    import mujoco
    d, m, A = env.data, env.model, env.me
    pelvis = A.b["pelvis"]
    off = d.xipos[pelvis][:2] - at
    dist = float(np.linalg.norm(off))
    if dist <= STONE_SLACK:
        return
    u = off / dist
    mg = A.body.mass * 9.81
    v = d.subtree_linvel[pelvis][:2]
    f = min(4.0 * mg * ((dist - STONE_SLACK) + 0.15 * max(float(v @ u), 0.0)), 1.5 * mg)
    mujoco.mj_applyFT(m, d, np.array([-u[0] * f, -u[1] * f, 0.0]), np.zeros(3), d.xipos[pelvis], pelvis, d.qfrc_applied)


def _play(env, pol, plan, a_hold, reach_s, settle=0.0, hold_a=False):
    """One plan from the start (the stand start's settle first): its measures. `hold_a`: A's pelvis held where it
    stands (`_hold_a`) through the settle and the reach, until placed."""
    from sumo import grip_menu as gm
    from sumo import pull_place as pp
    from sumo.recover import xcom_k
    from sumo.wrestler import A_EFFORT, A_GRIP, A_HEIGHT, A_PELVIS, A_SWIVEL, HEIGHT_RANGE
    d, A = env.data, env.me
    env._lab_a_at = d.xipos[A.b["pelvis"]][:2].copy() if hold_a else None
    while env.t < settle - 1e-9:      # (the policy keeps A: held on its own targets the human body sags and steps back;
        a = np.array(pol(env.observe(0)), float)      # its hands kept up in front of B's chest, a guard: its own reach
        if plan in gm_grips():                          # left them anywhere, a hook's under B's arm behind it)
            _guard(env, a)
        env.step(a)
    head0 = None
    w_a = float(sum(env.model.body_mass[b] for b in A.body_ids)) * 9.81
    grip = plan if plan in gm.GRIPS else None
    t0 = env.t
    pair = None
    arm = gm.reach_arm(env) if grip == "wrist_two" else None
    if grip is not None:
        for g in A.grips[:2]:          # (let go of what the policy held)
            g.reset()
        paths = gm.slots(env, grip, arm)
        hp = [d.site_xpos[A.site["hand_" + s]] for s in "lr"]
        straight = np.linalg.norm(hp[0] - paths[0][0]) + np.linalg.norm(hp[1] - paths[1][0])
        cross = np.linalg.norm(hp[0] - paths[1][0]) + np.linalg.norm(hp[1] - paths[0][0])
        pair = [0, 1] if straight <= cross else [1, 0]
    wi, wt = [0, 0], [t0, t0]           # each hand's waypoint, since
    t_on = None
    t_placed = None
    on_both = on_any = 0.0
    run = best_run = 0.0
    pulls, bals = [], []
    a_down = b_down = None
    classes = {k: 0.0 for k in pp.CLASSES + ("none",)}
    miss = None
    bal_t = 0.0
    while True:
        if grip is None or t_placed is not None:
            if env.t >= (t_placed if t_placed is not None else t0) + a_hold + AFTER:
                break
        elif env.t > t0 + reach_s:
            break                       # (never placed)
        a = np.array(pol(env.observe(0)), float)
        if grip is not None:
            paths = gm.slots(env, grip, arm)
            spec = gm.GRIPS[grip]
            _, on_now = pp.hand_forces(env)
            for h in range(2):
                path = paths[pair[h]]
                hand = d.site_xpos[A.site["hand_" + "lr"[h]]]
                if wi[h] < len(path) - 1 and (np.linalg.norm(hand - path[wi[h]]) < WP_NEAR or env.t - wt[h] > WP_T):
                    wi[h] += 1
                    wt[h] = env.t
                spot = path[wi[h]]
                last = wi[h] == len(path) - 1
                if t_placed is not None:   # the test pull: drawn along B's facing and down from the spot
                    k = min(1.0, (env.t - t_placed) / PULL_RISE)
                    way = PULL_IN * gm.fwd(env)
                    if plan in HOOK_PART:  # (a hook: in along its normal from where the hand was placed)
                        c, ax, _, hh = gm._cap(env, HOOK_PART[plan])
                        n = c + np.clip((hand0[h] - c) @ ax, -hh, hh) * ax - hand0[h]
                        n[2] = 0.0
                        way = PULL_IN * n / max(float(np.linalg.norm(n)), 1e-6)
                        spot = hand0[h]
                    spot = spot + k * (way - np.array([0.0, 0.0, PULL_DOWN_BY.get(plan, PULL_DOWN)]))
                _target(A, d, a, h, spot)
                a[A_EFFORT.start + h] = 1.0
                g = A.grips[h]
                ok = gm.hand_ok(env, grip, h, on_now[h], arm)
                if g.active and g.body in env.opp.body_ids and last and not ok and t_placed is None:
                    g.reset()           # (a hold off the grip's region: let go)
                near = np.linalg.norm(hand - path[-1]) < GRIP_NEAR
                close = (spec["grip"] == "close" and last        # (a hook closes only at its point: on the region
                         and (near or g.active or (ok and plan not in HOOK_PART)))   # anywhere, hook_pelvis held
                # its hands at the belt's back corners and they never slid on to the rear)
                a[A_GRIP.start + h] = 1.0 if close else -1.0
            if plan in SWIVEL:
                a[A_SWIVEL] = SWIVEL[plan]
            if t_placed is None and plan in LEAN_IN:       # (leaning in and sinking to reach round B)
                lean, sink = LEAN_IN[plan]
                k = min(1.0, (env.t - t0) / 0.3)
                a[A_PELVIS] = max(float(a[A_PELVIS]), k * lean)
                a[A_HEIGHT] = float(np.clip(a[A_HEIGHT] - k * sink / HEIGHT_RANGE, -1.45, 1.0))
            if t_placed is not None:
                k = min(1.0, (env.t - t_placed) / PULL_RISE)
                lean, sink = PULL_BODY.get(plan, (PULL_LEAN, PULL_SINK))
                _target(A, d, a, 4, head0 + k * lean * gm.fwd(env))      # (the head back, along B's facing)
                a[A_HEIGHT] = float(np.clip(a[A_HEIGHT] - k * sink / HEIGHT_RANGE, -1.45, 1.0))
        env.step(a)
        F, on = pp.hand_forces(env)
        c = [pp.classify(env, h, on[h]) for h in (0, 1)]
        for k in c:
            classes[k] += 0.5 * env.dt
        if a_down is None and _down(env, 0):
            a_down = round(env.t - t0, 2)
        if b_down is None and _down(env, 1):
            b_down = round(env.t - t0, 2)
        if grip is not None:
            oks = [gm.hand_ok(env, grip, h, on[h], arm) for h in (0, 1)]
        else:
            oks = [k in pp.AIMED for k in c]
        if grip is not None and t_placed is None:
            if a_down is not None or b_down is not None:
                break                   # (someone went down while reaching: not placed, no miss)
            at_end = all(wi[h] == len(paths[pair[h]]) - 1 for h in range(2))     # (come in across the back first)
            t_on = (t_on if t_on is not None else env.t) if all(oks) and at_end else None
            if t_on is not None and env.t >= t_on + PLACED_S:
                t_placed = env.t
                env._lab_a_at = None
                head0 = d.site_xpos[A.site["head"]].copy()
                hand0 = [d.site_xpos[A.site["hand_" + "lr"[h]]].copy() for h in range(2)]
                miss = None
            if t_placed is None and env.t > t0 + reach_s - env.dt * 1.5:
                paths = gm.slots(env, grip, arm)
                miss = [round(float(np.linalg.norm(d.site_xpos[A.site["hand_" + "lr"[h]]] - paths[pair[h]][-1])), 2)
                        for h in range(2)]
            continue
        if env.t > (t_placed or t0) + a_hold:
            continue                    # (the watch after the hold: only falls)
        if all(oks):
            on_both += env.dt
            run += env.dt
            best_run = max(best_run, run)
        else:
            run = 0.0
        if any(oks):
            on_any += env.dt
        p = pp.pull_of(F, pp.fwd(env), 1.0)
        pull = float(sum(p[h] for h in range(2) if oks[h])) if a_down is None else 0.0
        bal = xcom_k(env, A) <= 0.0     # (A would stay up were B to let go: its own XCoM inside its own feet)
        bal_t += env.dt * bal
        pulls.append(pull)
        bals.append(pull if bal else 0.0)
    w = max(1, int(round(0.3 / env.dt)))

    def best_of(x):
        x = np.array(x) if x else np.zeros(1)
        return float(np.convolve(x, np.ones(min(w, len(x))) / min(w, len(x)), "valid").max()), float(x.mean())
    env._lab_a_at = None
    best, mean = best_of(pulls)
    bbest, bmean = best_of(bals)
    tot = sum(classes.values()) or 1.0
    return {"plan": plan, "placed": grip is None or t_placed is not None,
            "t_place": None if t_placed is None or grip is None else round(t_placed - t0, 2), "miss": miss,
            "on_both": round(on_both, 2), "on_any": round(on_any, 2), "run": round(best_run, 2),
            "pull_mean": round(mean, 1), "pull_best": round(best, 1),
            "pull_mean_w": round(mean / w_a, 3), "pull_best_w": round(best / w_a, 3),
            "bal_mean": round(bmean, 1), "bal_best": round(bbest, 1), "bal_mean_w": round(bmean / w_a, 3),
            "bal_best_w": round(bbest / w_a, 3), "bal_share": round(bal_t / max(len(pulls) * env.dt, 1e-9), 2),
            "a_down": a_down, "b_down": b_down, "a_weight": round(w_a, 0),
            "classes": {k: round(v / tot, 3) for k, v in classes.items() if v > 0}}


def _body(job):
    (b, name, hz, wz, model, n, wrestler, types, postures, plans, gap_at, a_hold, reach_s, rec_n, out, start,
     dummy, hold_a) = job
    sys.path[:0] = [os.path.join(ROOT, "scripts"), ROOT]
    import sumo  # noqa: F401
    import torch
    torch.set_num_threads(1)
    import ladder
    from sumo import roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    from sumo.replay import export_replay
    from sumo.stages.drills import Drills
    ladder.WRESTLER = wrestler
    from sumo import grip_menu as gm
    own_posture = postures == ["grip"]                 # each grip only in its own posture (gm.posture_of)
    if own_posture:
        postures = list(POSTURES)
    Drills.POSTURE_DIMS["reach"] = REACH_DIMS          # (this worker only: the lab's posture for the rung dummy)
    Drills.pull_postures = dict(Drills.pull_postures, reach=0.0)
    pol = FrozenPolicy(model)
    env = SumoEnv("drills_advanced", athletes=[roster.resolve_athlete(wrestler)], record=rec_n > 0)
    tags = roster.load_tags()
    rest = env.athletes[1:]
    rows = []

    def setup(typ, posture, seed, rec):
        real, shown = roster.random_mods(np.random.default_rng(seed), 1.0, tags, hz, wz)
        env.set_athletes([roster.size_athlete(hz, wz, real, name)] + rest, shown={0: shown})
        env.record = rec
        for x in env.stages:     # (set_athletes rebuilds the stages: set them each time)
            x.judging = True
        st = env.stage
        st.force_helped = False
        st.force_type = typ
        st.pull_posture, st._pull_posture = True, posture
        if dummy == "statue":
            _statue(st, posture)
        elif dummy == "stone":
            _stone(st, posture)
        env.reset(seed=seed)
        if hasattr(st, "_helped"):
            st._helped = False
        env.play_on = True

    def save(r, posture, plan, typ, seed):
        tag = "firm" if _firm(r, 0.7, 0.1) else ("placed" if r["placed"] else "missed")
        note = (f"{posture} / {plan}: placed {r['t_place']} s, both on {r['on_both']} s (run {r['run']}), pull mean "
                f"{r['pull_mean']:.0f} N best {r['pull_best']:.0f} N, balanced {r['bal_mean']:.0f} / {r['bal_best']:.0f} "
                f"N, A down {r['a_down']}, B down {r['b_down']}")
        os.makedirs(os.path.join(out, "replays"), exist_ok=True)
        env.end_recording()
        export_replay(env, env.frames, os.path.join(out, "replays", f"{plan}_{posture}_{name}_{typ}_{seed}_{tag}.json"),
                      {"note": note, "success": tag == "firm"})

    for typ in types:
        for posture in postures:
            for i, seed in enumerate(ladder.eval_seeds(n, b)):
                base = {"body": name, "type": typ, "posture": posture, "seed": int(seed)}
                rec = rec_n > 0 and i < rec_n
                if start == "stand":
                    for plan in plans:
                        if own_posture and plan in gm.GRIPS and gm.posture_of(plan) != posture:
                            continue           # (--postures grip: each grip in its own posture only)
                        setup(typ, posture, seed, rec)
                        _stand(env, GAP.get(plan, 0.15))
                        r = base | _play(env, pol, plan, a_hold, reach_s, SETTLE, hold_a and dummy == "stone")
                        rows.append(r)
                        if rec:
                            save(r, posture, plan, typ, seed)
                    continue
                setup(typ, posture, seed, rec)
                snap, why = _moment(env, pol, gap_at)
                if snap is None:
                    rows.append(base | {"err": why})
                    continue
                for plan in plans:
                    if own_posture and plan in gm.GRIPS and gm.posture_of(plan) != posture:
                        continue
                    env.restore(snap)
                    env.play_on = True
                    r = base | _play(env, pol, plan, a_hold, reach_s)
                    rows.append(r)
                    if env.record:
                        save(r, posture, plan, typ, seed)
    return rows


def _firm(r, firm_s, firm_w) -> bool:
    return bool(r.get("placed") and r["run"] >= firm_s and r["bal_mean_w"] >= firm_w and r["a_down"] is None)


def _line(rows, firm_s, firm_w):
    ok = [r for r in rows if "err" not in r]
    if not ok:
        return "no moments"
    pl = [r for r in ok if r["placed"]]
    med = lambda k, rs: float(np.median([r[k] for r in rs])) if rs else float("nan")
    tp = [r["t_place"] for r in pl if r["t_place"] is not None]
    ms = [max(r["miss"]) for r in ok if r.get("miss")]
    return (f"n {len(ok):3d}  placed {len(pl):3d} ({np.median(tp) if tp else float('nan'):.2f} s; missed by p50 "
            f"{np.median(ms) if ms else float('nan'):.2f} m)  run p50 {med('run', pl):.2f} s  "
            f"pull p50 {med('pull_mean', pl):4.0f} N best {med('pull_best', pl):4.0f}  "
            f"balanced p50 {med('bal_mean', pl):4.0f} N ({med('bal_mean_w', pl):.2f} w) best {med('bal_best', pl):4.0f} "
            f"({med('bal_best_w', pl):.2f} w), bal {med('bal_share', pl):.2f}  "
            f"A down {sum(r['a_down'] is not None for r in ok):3d}  B down {sum(r['b_down'] is not None for r in ok):3d} "
            f"(lost reaching {sum(not r['placed'] and (r['a_down'] is not None or r['b_down'] is not None) for r in ok)})  "
            f"FIRM {sum(_firm(r, firm_s, firm_w) for r in ok):3d}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n", type=int, default=3, help="seeds per eval body, type and posture")
    ap.add_argument("--types", default="pull")
    ap.add_argument("--postures", default=",".join(POSTURES),
                    help="B's postures, or 'grip': each grip in its own one (grip_menu.posture_of, the rung's)")
    ap.add_argument("--plans", default="own," + ",".join(GRIP_NAMES))
    ap.add_argument("--start", default="stand", choices=("stand", "moment"),
                    help="stand: the pair placed face to face at each grip's GAP, both held SETTLE s; moment: the live "
                         "policy plays until A is within --gap")
    ap.add_argument("--free-a", action="store_true",
                    help="the stand start without A held while reaching (`_hold_a`; stone only): the policy's legs alone")
    ap.add_argument("--dummy", default="stone", choices=("stone", "statue", "rung"),
                    help="stone: B's pose held and its pelvis pinned (`_stone`); statue: lift's statue with its legs (arms held, hands open, the rest the standing dummy), its posture's "
                         "targets set in full; rung: pull's dummies")
    ap.add_argument("--gap", type=float, default=0.8, help="m pelvis to pelvis: A in reach")
    ap.add_argument("--hold", type=float, default=1.5, help="s the hold is watched (the test pull)")
    ap.add_argument("--reach", type=float, default=4.0, help="s a plan gets to place both hands")
    ap.add_argument("--firm-s", type=float, default=0.7)
    ap.add_argument("--firm-w", type=float, default=0.1)
    ap.add_argument("--model", default=os.path.join(ROOT, "runs", "probe", "pull_yank", "policy_1229", "latest.zip"))
    ap.add_argument("--wrestler", default=os.environ.get("SUMO_WRESTLER") or "median")
    ap.add_argument("--procs", type=int, default=5)
    ap.add_argument("--record", type=int, default=0, help="seeds per body whose plays are written as replays")
    ap.add_argument("--out", default=os.path.join(ROOT, "runs", "reach_lab", "base"))
    a = ap.parse_args()
    sys.path.insert(0, ROOT)
    import sumo  # noqa: F401
    from sumo import roster
    import multiprocessing as mp
    os.makedirs(a.out, exist_ok=True)
    types, postures, plans = a.types.split(","), a.postures.split(","), a.plans.split(",")
    jobs = [(b, name, hz, wz, a.model, a.n, a.wrestler, types, postures, plans, a.gap, a.hold, a.reach, a.record, a.out, a.start,
             a.dummy, not a.free_a)
            for b, (name, hz, wz) in enumerate(roster.eval_bodies(1.0))]
    t0 = time.time()
    with mp.get_context("spawn").Pool(min(a.procs, len(jobs)), maxtasksperchild=1) as pool:
        rows = [r for part in pool.map(_body, jobs) for r in part]
    log = open(os.path.join(a.out, "log.txt"), "a")

    def say(s):
        print(s, flush=True)
        log.write(s + "\n")

    say(f"--- {time.strftime('%Y-%m-%d %H:%M')}  model {a.model}, start {a.start}, dummy {a.dummy}, n {a.n}, "
        f"hold {a.hold}, reach {a.reach}, FIRM: run >= {a.firm_s} s, balanced mean pull >= {a.firm_w} A-weights, A up  "
        f"({time.time() - t0:.0f} s)")
    errs = [r for r in rows if "err" in r]
    if errs:
        say(f"moments missed: {len(errs)} ({', '.join(sorted(set(r['err'] for r in errs)))})")
    for posture in postures:
        say(f"{posture}:")
        for plan in plans:
            say(f"  {plan:12s} " + _line([r for r in rows if r["posture"] == posture and r.get("plan") == plan],
                                        a.firm_s, a.firm_w))
    say("by body (all postures):")
    for name in sorted({r["body"] for r in rows}):
        say(f"  {name}: " + "  ".join(
            f"{plan} {sum(_firm(r, a.firm_s, a.firm_w) for r in rows if r['body'] == name and r.get('plan') == plan)}"
            f"/{sum(1 for r in rows if r['body'] == name and r.get('plan') == plan)}" for plan in plans))
    own = [r for r in rows if r.get("plan") == "own"]
    if own:
        tot = {}
        for r in own:
            for k, v in r["classes"].items():
                tot[k] = tot.get(k, 0.0) + v
        s = sum(tot.values()) or 1.0
        say("own: hand time by class " + ", ".join(f"{k} {v / s:.2f}" for k, v in sorted(tot.items(), key=lambda kv: -kv[1])))
    with open(os.path.join(a.out, "result.json"), "w") as f:
        json.dump({"args": vars(a), "rows": rows}, f, indent=1)
    say(f"-> {os.path.relpath(a.out, ROOT)}")


if __name__ == "__main__":
    main()
