"""The grip poses' bodies and stone dummy, for the pose library's Pairs tab (pair_editor.gd "Grip" entries).

    python scripts/grip_poses.py --build          # -> data/grip_bodies.json, data/grip_stones.json
    python scripts/grip_poses.py --show           # what data/grip_poses_solved.json holds (the editor's export)

The grip rung (docs/grip_rung.md) cues A with a grip on a stone B. Its help and pay need, per grip and body
pairing, where A's hands go on B and how A's body stands to put them there. The user poses that in the Pairs
tab: median against median per grip, laid onto every other pairing (A's hands as reaches onto B's parts, A's
place as the gap between the two bellies), then tweaked where a pairing looks wrong.

--build writes what the editor needs from the sim:
  data/grip_bodies.json  the eval bodies (roster.eval_bodies at difficulty 1) as museum_bodies.py's entries,
                         each with "grip": {"front": m from the pelvis axis to the belly's front, "pelvis_y": m}
  data/grip_stones.json  the stone B (reach_lab.py's: posture held, braced, anchored) per body and posture,
                         settled 0.6 s against a standing A: each part's [pos(3), quat(4)] in B's heading frame
                         (viewer axes: +x forward, +y up, -z left), which posed_wrestler.gd's "frame" spec takes.
The editor's export (Export button / --grip-export) writes data/grip_poses_solved.json: per grip, pairing and
posture, A's posed hands, elbows, feet, head and pelvis in B's heading frame, for reach_lab.py to drive A to.

--check [--grips g,..] [--pairs A:B,..] [--hold S] [--record]: the physics check (docs/grip_rung.md roadmap step 1).
Each exported pose played in MuJoCo: B the stone in the grip's posture (reach_lab._stone), A in the pairing's body,
its joints set by its own IK to the posed hands, feet and head (pelvis at the posed spot, leaning as posed; the
export's ankle and neck points moved to the sim's sole and head sites), then held `--hold` s on those targets (full
effort, re-aimed through the gait's offsets), a hand posed on B asking to grip from the first step (as the policy
would; a grip latched onto another part than its posed one let go and counted),
A's pelvis propped in place and turn by a capped spring (`_prop`: held on fixed targets without its policy A sags;
the prop's force is reported as a share of A's weight, ~0.5 typical). Per pose: the
contacts past the viewer check's allowances (soft into soft 8 cm, a hard part or hand into the other's belly 6 cm, into
one's own 4 cm, a hand into a hard part 3 cm, hard 1.5 cm) at the start and held (the worst over the hold's second half), A's own parts the same, each effector's miss,
the grips held, the prop's mean force as a share of A's weight, A down. OK: nothing past its allowance held, every
asked hand holding its posed part, A up; "plush": failing only on a hard part <= PLUSH into a belly or chest (a squeeze
the soft tissue takes). B settles into its posture first (SETTLE), as on the stone frames. -> runs/grip_poses/physics_check.json;
`--record` writes each play's replay to runs/grip_poses/physics/<grip>/ for the replay grid.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE, ROOT]

import sumo  # noqa: E402,F401

BODIES_OUT = os.path.join(ROOT, "data", "grip_bodies.json")
STONES_OUT = os.path.join(ROOT, "data", "grip_stones.json")
SOLVED = os.path.join(ROOT, "data", "grip_poses_solved.json")
FACE = ("default", "neutral")     # (eyes, mouth): the eval bodies have no roster face
SETTLE = 0.6                       # s the stone settles before its frame is taken
TRUNK = ("abdomen", "mawashi", "chest")


def _bodies():
    import mujoco
    import museum_bodies
    from sumo import roster
    from sumo.env import SumoEnv
    out = {}
    for name, hz, wz in roster.eval_bodies(1.0):
        ath = roster.size_athlete(hz, wz, name=name)
        e = museum_bodies.one(ath)
        e["face"] = {"name": name, "eyes": None, "mouth": None, "shikona": name.replace("_", " ").title()}
        env = SumoEnv("stand", athletes=[ath])
        m, d = env.model, env.data
        mujoco.mj_resetData(m, d)
        mujoco.mj_forward(m, d)
        pel = d.xpos[m.body("a_pelvis").id]
        front = max(float(d.geom_xpos[m.geom("a_" + g).id][0] - pel[0] + m.geom_size[m.geom("a_" + g).id][0])
                    for g in TRUNK)
        e["grip"] = {"front": round(front, 4), "pelvis_y": round(float(pel[2]), 4),
                     "height": round(ath.body.height, 3), "mass": round(ath.body.mass, 1)}
        env.close()
        out[name] = e
        print(f"{name}: front {front:.3f} m, pelvis {pel[2]:.3f} m")
    return out


def _stone_frames(job):
    name, hz, wz, postures = job
    sys.path[:0] = [HERE, ROOT]
    import sumo  # noqa: F401
    import reach_lab as rl
    import mujoco
    from sumo import roster
    from sumo.env import SumoEnv
    from sumo.replay import _pos, _quat
    from sumo.stages.drills import Drills
    Drills.POSTURE_DIMS["reach"] = rl.REACH_DIMS
    Drills.pull_postures = dict(Drills.pull_postures, reach=0.0)
    env = SumoEnv("drills_advanced", athletes=[roster.resolve_athlete("median")])
    a_ath = env.athletes[0]
    out = {}
    for posture in postures:
        env.set_athletes([a_ath, roster.size_athlete(hz, wz, name=name)])     # (B is the body: athletes[1])
        st = env.stage
        st.force_helped = False
        st.force_type = "pull"
        st.pull_posture, st._pull_posture = True, posture
        rl._stone(st, posture)
        env.reset(seed=10000)
        env.play_on = True
        rl._stand(env, 0.3)
        A, B, d, m = env.me, env.opp, env.data, env.model
        while env.t < SETTLE - 1e-9:
            env.step(A.hold_action())
        o, R, _ = B.heading(d)
        o = np.array([o[0], o[1], 0.0])
        parts = {}
        for bid in B.body_ids:
            bname = m.body(int(bid)).name
            part = bname.split("_", 1)[1]
            p = R.T @ (d.xpos[bid] - o)
            ql = np.zeros(4)
            mujoco.mju_mat2Quat(ql, (R.T @ d.xmat[bid].reshape(3, 3)).ravel())     # w, x, y, z
            parts[part] = _pos(p) + _quat(ql)
        out[posture] = parts
    env.close()
    return name, out


SOFT = ("abdomen", "chest")
# (pair_editor.gd's, read off this check's own depth-against-force: docs/grip_rung.md roadmap 1)
ALLOW_SOFT, ALLOW_HALF, ALLOW_OWN, ALLOW_HAND, ALLOW_HARD = 0.08, 0.06, 0.04, 0.03, 0.015      # m
SOFT_HEAVY = (150.0, 225.0, 0.11)   # soft into soft grows with the pair's mean kg from 150 to 225, to 0.11 m (carry
                                    # episodes, 2026-12-31: bellies at 6-8 cm ~150 kg, 10-11 cm at 230-277 kg)
REACH_TOL = 0.03          # m an effector may miss its posed point (judged at placement: the IK's reach)
HOLD_EFFORT = 0.6         # the hold's effort, every limb: the wrestler's standing default (Wrestler.effort at reset).
                          # (Held at full effort until 2026-12-31 the arms hauled A in on the stone, toward targets a
                          # little inside B's surface, and lifted A's feet: a pull the check isn't for. How hard to
                          # pull is the rung's to learn.)
FOOT_UP_S = 0.25          # s a foot off the clay, unbroken: recorded ("foot_up"), not judged. A held on fixed targets
                          # without its policy can't stand in a crouch: the prop carries 60-90 % of its weight and at
                          # ~0.8 s the legs kick out under B (2026-12-31; pinning the pelvis instead was worse: a rigid
                          # A can't give where it presses into B, its hands slid 20-40 cm). So the hold is short
                          # (HOLD_S), long enough for the grips to latch and the contacts to settle.
HOLD_S = 0.4              # s
PLUSH = 0.065             # m: a hard part this deep in a belly or chest is a squeeze (the belly gives 6.1 cm at 1 kN
                          # belly to belly, docs/soft_belly.md): a pose failing on such contacts alone is "plush"
CHECK_OUT = os.path.join(ROOT, "runs", "grip_poses", "physics_check.json")
EFFS = ("hand_l", "hand_r", "foot_l", "foot_r", "head")      # the sim's effectors, in A_TARGETS order


def _part(m, bid):
    return m.body(int(bid)).name.split("_", 1)[1]


def _gpart(m, g):
    """A geom's part name as the viewer's (the hand and mawashi are geoms of the forearm and pelvis bodies)."""
    nm = m.geom(g).name
    return nm.split("_", 1)[1] if nm[:2] in ("a_", "b_") else _part(m, m.geom_bodyid[g])


def soft_allow(ma, mb):
    """Soft into soft for a pair weighing ma and mb kg (pair_editor.gd soft_allow)."""
    k = min(max((0.5 * (ma + mb) - SOFT_HEAVY[0]) / (SOFT_HEAVY[1] - SOFT_HEAVY[0]), 0.0), 1.0)
    return ALLOW_SOFT + (SOFT_HEAVY[2] - ALLOW_SOFT) * k


def _pair_allow(pa, pb, own=False, soft=ALLOW_SOFT):
    ka, kb = (p[:-2] if p.endswith(("_l", "_r")) else p for p in (pa, pb))
    sa, sb = ka in SOFT, kb in SOFT
    if sa and sb:
        return soft
    if sa or sb:
        return ALLOW_OWN if own else ALLOW_HALF
    return ALLOW_HAND if "hand" in (ka, kb) else ALLOW_HARD


def _lean(env):
    """m A's centre of mass ahead of its feet's midpoint, along A's facing: how far the pose leans on B."""
    m, d, A = env.model, env.data, env.me
    _, Rh, _ = A.heading(d)
    mid = 0.5 * (d.site_xpos[A.site["foot_l"]] + d.site_xpos[A.site["foot_r"]])
    return float((d.subtree_com[A.b["pelvis"]] - mid)[:2] @ Rh[:2, 0])


def _feet_load(env):
    """The share of A's weight its feet put on the ground."""
    import mujoco
    m, d, A = env.model, env.data, env.me
    feet = {m.geom(A.p + "foot_l").id, m.geom(A.p + "foot_r").id}
    f6, tot = np.zeros(6), 0.0
    for i in range(d.ncon):
        c = d.contact[i]
        g1, g2 = int(c.geom1), int(c.geom2)
        if (g1 in feet and m.geom_bodyid[g2] == 0) or (g2 in feet and m.geom_bodyid[g1] == 0):
            mujoco.mj_contactForce(m, d, i, f6)
            tot += abs(float(f6[0]))
    return tot / (A.body.mass * 9.81)


def _feet_on_clay(env):
    """[left, right]: each of A's feet touching the ground (any contact of a foot geom with the world body)."""
    m, d, A = env.model, env.data, env.me
    feet = {m.geom(A.p + "foot_l").id: 0, m.geom(A.p + "foot_r").id: 1}
    on = [False, False]
    for i in range(d.ncon):
        c = d.contact[i]
        for g, o in ((int(c.geom1), int(c.geom2)), (int(c.geom2), int(c.geom1))):
            if g in feet and m.geom_bodyid[o] == 0:
                on[feet[g]] = True
    return on


def _contacts(env):
    """{(who, A part, other part): [depth m, allowance m, normal N]} of A against B ("B") and A's own ("A")."""
    import mujoco
    m, d, A, B = env.model, env.data, env.me, env.opp
    a_ids, b_ids = set(int(x) for x in A.body_ids), set(int(x) for x in B.body_ids)
    out = {}
    f6 = np.zeros(6)
    soft = soft_allow(*(float(sum(m.body_mass[b] for b in w.body_ids)) for w in (A, B)))
    for i in range(d.ncon):
        c = d.contact[i]
        g1, g2 = int(c.geom1), int(c.geom2)
        b1, b2 = int(m.geom_bodyid[g1]), int(m.geom_bodyid[g2])
        if b1 in a_ids and b2 in b_ids:
            ga, gb, who = g1, g2, "B"
        elif b2 in a_ids and b1 in b_ids:
            ga, gb, who = g2, g1, "B"
        elif b1 in a_ids and b2 in a_ids:
            ga, gb, who = g1, g2, "A"
        else:
            continue
        pa, pb = _gpart(m, ga), _gpart(m, gb)
        if who == "A" and pa > pb:
            ga, gb, pa, pb = gb, ga, pb, pa
        mujoco.mj_contactForce(m, d, i, f6)
        depth = max(0.0, -float(c.dist))
        key = (who, pa, pb)
        r = out.setdefault(key, [0.0, _pair_allow(pa, pb, who == "A", soft), 0.0])
        r[0] = max(r[0], depth)
        r[2] += abs(float(f6[0]))
    return out


def _place(env, entry, a_pelvis_y):
    """A placed in the exported pose: its joints from its own IK to the posed effectors. -> (targets world (5, 3),
    pelvis world xy, the action holding the pose)."""
    import mujoco
    from sumo.wrestler import A_HEIGHT, A_PELVIS, A_SWIVEL, A_TARGETS, PELVIS_PITCH_RANGE, height_action, rotz
    A, B, d, m = env.me, env.opp, env.data, env.model
    o, R, byaw = B.heading(d)
    o = np.array([o[0], o[1], 0.0])
    pts = entry["points"]

    def world(v):
        return o + R @ np.array([v[0], -v[2], v[1]])
    pel = world(pts["pelvis"])
    yaw = byaw + np.pi
    pitch = float(np.radians(entry["spec"].get("lean", 0.0)))
    tw = np.array([world(pts[e]) for e in EFFS])
    Rh = rotz(yaw)
    # (the export's points are the parts' origins, the ankle and the neck; the sim aims its sites, the sole and the
    # head's centre: each moved by its site's offset, the feet level and turned with A, the head along the neck line)
    for i, e in ((2, "foot_l"), (3, "foot_r")):
        tw[i] = tw[i] + Rh @ m.site_pos[A.site[e]]
    up = world(pts["head"]) - world(pts["chest"])
    up /= max(float(np.linalg.norm(up)), 1e-6)
    fw = Rh[:, 0] - (Rh[:, 0] @ up) * up
    fw /= max(float(np.linalg.norm(fw)), 1e-6)
    so = m.site_pos[A.site["head"]]
    tw[4] = tw[4] + so[0] * fw + so[2] * up
    a = A.hold_action()
    a[A_PELVIS] = float(np.clip(pitch / PELVIS_PITCH_RANGE, -1, 1))
    a[A_HEIGHT] = height_action(float(pts["pelvis"][1]) / a_pelvis_y, A.height_base)

    def aim():
        for h in range(5):
            off = (tw[h] - pel) @ Rh - A.t_center[h] - A.target_offset[h]
            off[1] *= A.mirror_y[h]
            a[A_TARGETS.start + 3 * h:A_TARGETS.start + 3 * h + 3] = np.clip(
                np.where(off >= 0, off / A.t_pos[h], off / A.t_neg[h]), -1, 1)
    A.set_pose(d, xy=pel[:2], yaw=yaw, pitch=pitch)
    aim()
    for _ in range(30):              # (the IK is warm-started: let it converge on the posed targets)
        A.set_action(a)
        A.plan(d)
    # each elbow's swivel (A_SWIVEL) picked to put it where the pose has it: the IK aims only hands, feet and head,
    # and left alone hung the elbows 5-33 cm off the posed ones, the arm through B where the pose went round
    el = [(world(pts[f"elbow_{s_}"]) - pel) @ Rh for s_ in "lr"]
    fb = [A.b[f"forearm_{s_}"] for s_ in "lr"]
    q_keep = A.q_des.copy()
    for h in range(2):
        best = None
        for sv in np.linspace(-1.0, 1.0, 17):
            A.q_des = q_keep.copy()
            a[A_SWIVEL.start + h] = sv
            for _ in range(8):
                A.set_action(a)
                A.plan(d)
            miss = float(np.linalg.norm(A._ik.xpos[fb[h]] - el[h]))
            if best is None or miss < best[0]:
                best = (miss, sv)
        a[A_SWIVEL.start + h] = best[1]
    A.q_des = q_keep
    for _ in range(30):
        A.set_action(a)
        A.plan(d)
    ang = dict(zip(A.joint_names, A.q_des))
    if A.g_qadr is not None and A.girdle_on:
        from sumo import girdle
        for i, s_ in enumerate("lr"):
            for j, n in enumerate(girdle.NAMES):
                ang[f"{n}_{s_}"] = float(A.girdle_des[i][j])
    A.set_pose(d, ang, xy=pel[:2], yaw=yaw, pitch=pitch)
    aim()
    A.set_action(a)
    mujoco.mj_forward(m, d)
    return tw, aim, a


PROP_K = 15.0             # x M g per m: the pelvis prop's spring
PROP_KR = 1.5             # x M g x 1 m per rad: its turning spring
PROP_CAP = 3.0            # x M g (x M g x 1 m): its most
PROP_DAMP = 0.3           # its damping, no more than this share of the pelvis's own mass (inertia) per physics step
                          # (it acts on the pelvis alone, the rest hung on joints: sized for the whole body it rang)


def _prop(env, x0, q0, out):
    """A's pelvis held at x0 / q0 by a damped spring (critically damped on A's mass, capped): the check is of the
    pose's geometry, and A held on fixed targets without its policy sags. Its force and torque, as shares of M g
    (x 1 m), appended to `out`."""
    import mujoco
    d, m, A = env.data, env.model, env.me
    pel = A.b["pelvis"]
    M = float(sum(m.body_mass[b] for b in A.body_ids))
    mg = M * 9.81
    k = PROP_K * mg
    h = m.opt.timestep
    c = min(2.0 * 0.7 * np.sqrt(k * M), PROP_DAMP * m.body_mass[pel] / h)
    v6 = np.zeros(6)
    mujoco.mj_objectVelocity(m, d, mujoco.mjtObj.mjOBJ_BODY, pel, v6, 0)     # (world frame: angular, linear)
    f = k * (x0 - d.xpos[pel]) - c * v6[3:]
    nf = float(np.linalg.norm(f))
    if nf > PROP_CAP * mg:
        f *= PROP_CAP * mg / nf
    qe = np.zeros(3)
    qi = np.zeros(4)
    mujoco.mju_negQuat(qi, d.xquat[pel])
    qd = np.zeros(4)
    mujoco.mju_mulQuat(qd, q0, qi)
    mujoco.mju_quat2Vel(qe, qd, 1.0)                     # (world axis x angle, from now to q0)
    w = v6[:3]
    kr = PROP_KR * mg
    t = kr * qe - PROP_DAMP * float(m.body_inertia[pel].min()) / h * w
    nt = float(np.linalg.norm(t))
    if nt > PROP_CAP * mg:
        t *= PROP_CAP * mg / nt
    mujoco.mj_applyFT(m, d, f, t, d.xpos[pel], pel, d.qfrc_applied)
    out.append((float(np.linalg.norm(f)) / mg, float(np.linalg.norm(t)) / mg))


def _check_pairing(job):
    """One pairing's poses (every grip asked): their checks."""
    a_name, b_name, grips, hold, record = job
    sys.path[:0] = [HERE, ROOT]
    import sumo  # noqa: F401
    try:
        import psutil
        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    except Exception:
        pass
    import reach_lab as rl
    import mujoco
    from sumo import grip_menu as gm
    from sumo import roster
    from sumo.env import SumoEnv
    from sumo.replay import export_replay
    from sumo.stages.drills import Drills
    from sumo.wrestler import A_EFFORT, A_GRIP
    Drills.POSTURE_DIMS["reach"] = rl.REACH_DIMS
    Drills.pull_postures = dict(Drills.pull_postures, reach=0.0)
    bodies = {n: (hz, wz) for n, hz, wz in roster.eval_bodies(1.0)}
    info = json.load(open(BODIES_OUT))["wrestlers"]
    solved = json.load(open(SOLVED))["grips"]
    env = SumoEnv("drills_advanced", athletes=[roster.resolve_athlete("median")], record=record)
    env.set_athletes([roster.size_athlete(*bodies[a_name], name=a_name),
                      roster.size_athlete(*bodies[b_name], name=b_name)])
    out = {}
    for grip in grips:
        posture = gm.posture_of(grip)
        key = f"{a_name}:{b_name}@{posture}"
        entry = solved.get(grip, {}).get(key)
        if entry is None:
            out[grip] = {"pair": key, "missing": True}
            continue
        st = env.stage
        st.force_helped = False
        st.force_type = "pull"
        st.pull_posture, st._pull_posture = True, posture
        rl._stone(st, posture)
        env.reset(seed=10000)
        env.play_on = True
        rl._stand(env, 0.3)
        A, B, d, m = env.me, env.opp, env.data, env.model
        while env.t < SETTLE - 1e-9:     # (B takes its posture first, as the stone frames the poses were made on)
            env.step(A.hold_action())
        tw, aim, a = _place(env, entry, info[a_name]["grip"]["pelvis_y"])
        # (the collarbones the sim's IK gave the posed hands, (elev, prot) degrees, beside the pose lab's: the two must
        # follow one rule, sumo/girdle.py solve and posed_wrestler.gd _girdle)
        clav = {"sim": {f"clavicle_{s_}": [round(float(np.degrees(v)), 2) for v in env.me.girdle_des[i]]
                        for i, s_ in enumerate("lr")}, "viewer": entry.get("clavicle", {})}
        x0, q0 = d.xpos[A.b["pelvis"]].copy(), d.xquat[A.b["pelvis"]].copy()
        props = []
        lean = _lean(env)
        feet_load = []
        stone = st.perturb

        def perturb(env_, dt, stone=stone):
            stone(env_, dt)
            _prop(env_, x0, q0, props)
        st.perturb = perturb
        start = _contacts(env)
        miss0 = {e: round(float(np.linalg.norm(d.site_xpos[A.site[e]] - tw[i])), 3) for i, e in enumerate(EFFS)}
        rch = [entry["spec"]["reach"].get("hand_" + s_, [None, None]) for s_ in "lr"]
        on_b = [r_[0] == "opp" for r_ in rch]
        want = [m.body("b_" + ("pelvis" if r_[1] == "mawashi" else r_[1])).id if r_[0] == "opp" else None
                for r_ in rch]
        env._lab_a_at = None
        b0 = d.xipos[B.b["pelvis"]][:2].copy()
        worst, a_down = {}, None
        up_run, foot_up = [0.0, 0.0], [None, None]
        wrong, dropped, first, was = [0, 0], [0, 0], [None, None], [False, False]
        t0 = env.t
        while env.t < t0 + hold - 1e-9:
            aim()                    # (re-aimed through the gait's offsets as they move)
            a[A_EFFORT] = 2.0 * HOLD_EFFORT - 1.0
            for h in range(2):          # (a hand posed on B asks to grip all along, as the policy would; a grip that
                g = A.grips[h]          # latched onto another part than its posed one is let go, and counted)
                if g.active and g.body != want[h]:
                    g.reset()
                    wrong[h] += 1
                a[A_GRIP.start + h] = 1.0 if on_b[h] else -1.0
            env.step(a)
            for h in range(2):
                g = A.grips[h]
                if was[h] and not g.active:
                    dropped[h] += 1
                if g.active and first[h] is None:
                    first[h] = round(env.t - t0, 2)
                was[h] = bool(g.active)
            if env.t >= t0 + 0.5 * hold:
                for k, v in _contacts(env).items():
                    w = worst.setdefault(k, [0.0, v[1], 0.0, 0])
                    w[0] = max(w[0], v[0])
                    w[2] += v[2]
                    w[3] += 1
            if a_down is None and rl._down(env, 0):
                a_down = round(env.t - t0, 2)
            on = _feet_on_clay(env)
            feet_load.append(_feet_load(env))
            for k in range(2):
                up_run[k] = 0.0 if on[k] else up_run[k] + env.dt
                if up_run[k] >= FOOT_UP_S and foot_up[k] is None:
                    foot_up[k] = round(env.t - t0, 2)
        miss = {e: round(float(np.linalg.norm(d.site_xpos[A.site[e]] - tw[i])), 3) for i, e in enumerate(EFFS)}
        grips_on = [bool(g.active and g.body in B.body_ids) for g in A.grips[:2]]
        grip_on_part = [_part(m, g.body) if g.active and g.body in B.body_ids else None for g in A.grips[:2]]

        def over(cs, late):
            rows = []
            for (who, pa, pb), v in cs.items():
                if v[0] > v[1]:
                    rows.append({"who": who, "a": pa, "b": pb, "depth": round(v[0], 3), "allow": round(v[1], 3),
                                 "force": round(v[2] / (v[3] if late else 1), 0)})
            return sorted(rows, key=lambda r: r["allow"] - r["depth"])
        def every(cs, late):
            return [[who, pa, pb, round(v[0], 4), round(v[2] / (v[3] if late else 1), 0)]
                    for (who, pa, pb), v in cs.items()]
        r = {"pair": key, "contacts_start": every({k: v + [1] for k, v in start.items()}, False),
             "contacts_held": every(worst, True), "start": over({k: v + [1] for k, v in start.items()}, False), "held": over(worst, True),
             "miss_start": miss0, "miss_held": miss, "grips": grips_on, "grip_on": grip_on_part,
             "grips_asked": on_b, "legs": round(float(np.mean(feet_load)), 3), "lean": round(lean, 3),
             "prop": round(float(np.mean([p[0] for p in props])), 3),
             "a_down": a_down,
             "b_moved": round(float(np.linalg.norm(d.xipos[B.b["pelvis"]][:2] - b0)), 3), "clavicle": clav,
             "foot_up": foot_up, "grip_first": first, "grip_dropped": dropped, "grip_wrong": wrong,
             "reach_short": [e for e in ("hand_l", "hand_r") if miss0[e] > REACH_TOL]}
        stands = a_down is None     # (a foot coming up is recorded, not judged: standing is the policy's job)
        r["ok"] = (not r["held"] and all(g or not w for g, w in zip(grips_on, on_b)) and stands
                   and not r["reach_short"])
        r["plush"] = (not r["ok"] and all(g or not w for g, w in zip(grips_on, on_b)) and stands
                      and not r["reach_short"]
                      and all(x["who"] == "B" and ((x["a"] in SOFT) != (x["b"] in SOFT)) and x["depth"] <= PLUSH
                          for x in r["held"]))
        out[grip] = r
        if record:
            env.end_recording()
            dirp = os.path.join(ROOT, "runs", "grip_poses", "physics", grip)
            os.makedirs(dirp, exist_ok=True)
            note = (f"{grip} {key}: {'OK' if r['ok'] else 'FAIL'}; held over: "
                    + (", ".join(f"{x['a']}>{x['b']} {100 * x['depth']:.0f}cm" for x in r["held"][:3]) or "none")
                    + f"; legs carry {r['legs']:.2f} Mg, lean {100 * r['lean']:.0f} cm; grips {grips_on}")
            export_replay(env, env.frames, os.path.join(dirp, f"{a_name}_{b_name}.json"),
                          {"note": note, "success": r["ok"]})
    env.close()
    return a_name, b_name, out


def build(procs: int):
    import multiprocessing as mp
    import reach_lab as rl
    from sumo import roster
    bodies = _bodies()
    with open(BODIES_OUT, "w") as fh:
        json.dump({"wrestlers": bodies}, fh, separators=(",", ":"))
    print("wrote", os.path.relpath(BODIES_OUT, ROOT))
    jobs = [(n, hz, wz, list(rl.POSTURES)) for n, hz, wz in roster.eval_bodies(1.0)]
    with mp.get_context("spawn").Pool(min(procs, len(jobs))) as pool:
        stones = dict(pool.map(_stone_frames, jobs))
    with open(STONES_OUT, "w") as fh:
        json.dump({"postures": list(rl.POSTURES), "settle": SETTLE, "stones": stones}, fh, separators=(",", ":"))
    print("wrote", os.path.relpath(STONES_OUT, ROOT))


def check(grips, pairs, hold, record, procs):
    import multiprocessing as mp
    from sumo import grip_menu as gm
    from sumo import roster
    names = [n for n, _, _ in roster.eval_bodies(1.0)]
    solved = json.load(open(SOLVED))["grips"]
    grips = grips or list(solved)
    pairs = pairs or [(a, a) for a in names]        # like with like for now (grip_poses.gd LIKE_WITH_LIKE)
    jobs = [(a, b, grips, hold, record) for a, b in pairs]
    with mp.get_context("spawn").Pool(min(procs, len(jobs))) as pool:
        res = pool.map(_check_pairing, jobs)
    by = {g: {} for g in grips}
    for a, b, out in res:
        for g, r in out.items():
            by[g][f"{a}:{b}"] = r
    os.makedirs(os.path.dirname(CHECK_OUT), exist_ok=True)
    with open(CHECK_OUT, "w") as fh:
        json.dump({"hold": hold, "grips": by}, fh, indent=1)
    for g, rows in by.items():
        ok = sum(1 for r in rows.values() if r.get("ok"))
        pl = sum(1 for r in rows.values() if r.get("plush"))
        print(f"\n{g} ({gm.posture_of(g)}): {ok} / {len(rows)} ok, {pl} more plush (only a hard part <= "
              f"{100 * PLUSH:.1f} cm into B's belly)")
        for k, r in rows.items():
            if r.get("missing"):
                print(f"  {k}: not exported")
                continue
            if r["ok"] or r["plush"]:
                continue
            bits = [f"{x['who']} {x['a']}>{x['b']} {100 * x['depth']:.0f}/{100 * x['allow']:.0f}cm {x['force']:.0f}N"
                    for x in r["held"][:3]]
            hm = max(r["miss_held"][e] for e in ("hand_l", "hand_r"))
            if hm > 0.1:
                bits.append(f"hands slid {100 * hm:.0f}cm")
            if not all(gg or not w for gg, w in zip(r["grips"], r["grips_asked"])):
                bits.append(f"grips {r['grips']} on {r['grip_on']} (latched at {r.get('grip_first')} s, "
                            f"dropped {r.get('grip_dropped')}, wrong part {r.get('grip_wrong')})")
            if r["a_down"] is not None:
                bits.append(f"A down {r['a_down']}s")
            if r.get("reach_short"):
                bits.append("placed short: " + ", ".join(f"{e} {100 * r['miss_start'][e]:.0f}cm" for e in r["reach_short"]))
            if r["start"] and r["start"][0]["depth"] > 0.08:
                x = r["start"][0]
                bits.append(f"placed {x['who']} {x['a']}>{x['b']} {100 * x['depth']:.0f}cm")
            print(f"  {k}: prop {r["prop"]:.2f} Mg, lean {100 * r["lean"]:.0f} cm  " + "; ".join(bits))
    print("wrote", os.path.relpath(CHECK_OUT, ROOT))


def show():
    if not os.path.exists(SOLVED):
        raise SystemExit(f"no {os.path.relpath(SOLVED, ROOT)}: export from the Pairs tab's Grip entries first")
    s = json.load(open(SOLVED))
    for grip, by in s["grips"].items():
        print(f"{grip}: {len(by)} pairing x posture poses")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--procs", type=int, default=5)
    ap.add_argument("--check", action="store_true", help="the physics check of the exported poses")
    ap.add_argument("--grips", default="", help="comma list (default: every exported grip)")
    ap.add_argument("--pairs", default="", help="A:B,.. (default: like with like, A:A for each body)")
    ap.add_argument("--hold", type=float, default=HOLD_S, help="s the pose is held (judged over its second half)")
    ap.add_argument("--record", action="store_true")
    a = ap.parse_args()
    if a.check:
        check([g for g in a.grips.split(",") if g], [tuple(p.split(":")) for p in a.pairs.split(",") if p],
              a.hold, a.record, a.procs)
    if a.build:
        build(a.procs)
    if a.show:
        show()


if __name__ == "__main__":
    main()
