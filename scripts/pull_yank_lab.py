"""A's yank lab (no training): can A pull a leaning, full-strength B down past it with its whole body and stay on
its feet, how small a catch step does that take, and when A falls, why?

The other half of pull_calib.py (2026-12-29): there a full-strength B, leaning in on goto_opponent's presser (~40% of
its weight on A), went down to a 0.3 s yank of ~900-1200 N tilted 30 deg down. A first version of this lab found A's
scripted whole-body yank reached that (~780 N median, past 1000 N often) but A fell in every case, 0.7-1 s in, doing
nothing included: A started from a kinematic pin that had been carrying B's lean. This version:

  setup (once per seed): pull_still at the gate's dials (no give, B at full strength), B the presser walking in and
  leaning on A; A pinned as a wall (pull_calib.Wall) while its hands go to B's mawashi (a sticky belt, `grip_snap`);
  once both hold and B presses, the EASE: A's legs, trunk and balance are the live policy's (`--model`, its hands
  still sent to the belt) and the pin becomes a horizontal spring on A's pelvis fading to nothing over `--ease` s,
  then `--settle` s alone. A seed where A can't stand against B's lean on its own counts as "fell in ease". Then a
  snapshot.
  the yank (each plan, every seed from its snapshot): the policy keeps driving A, and the plan overrides: over `rise`
  s the hands' targets pulled `arm_in` m toward A, `arm_down` m down and `arm_side` m sideways (B steered past A's
  side rather than onto it), the hip height `sink` m lower, the head `lean` m back, the trunk twisted `twist`
  (A_TWIST); from `step_at` s for `step_s` s the walk command back `back` (the catch step), sideways `side` and
  turning `turn`. Effort and grip full. Watched `--watch` s.

Measured per play: the holds' best 0.3 s pull along 30 deg below horizontal toward A while A is up; B down, A down,
A out; and for each A fall its CAUSE: B's contact force on A over the 0.5 s before it (impulse, in A's body-weight
seconds, and how much of it pressed A down), B's centre of mass over A's feet then (B landing on A), whether B was
already down, and which way A fell (back along the pull line or to the side). "crushed": B pressing on A then
(impulse >= 0.15 A-weight s) with B down by A's fall + 0.3 s; "own": the rest.

Modes:
  --search: CMA-ES over the knobs on `--seeds` seeds, the score B down with A up (and the pull), then the best plan,
     its catch step scaled down (back x 1, 0.5, 0.25, 0), its sideways parts zeroed (straight in line) and nothing
     at all on `--check` fresh seeds.
  --plans: hand plans on `--check` seeds (the first lab's best, it with a step to the side, with a twist, ...).

  .venv\\Scripts\\python.exe scripts\\pull_yank_lab.py --search|--plans [--seeds 6] [--gens 14] [--pop 12]
      [--procs 6] [--check 16] [--model ZIP] [--out runs\\probe\\pull_yank\\NAME]
"""
import argparse
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

# knob: (low, high)
KNOBS = {"arm_in": (0.0, 0.45), "arm_down": (0.0, 0.45), "arm_side": (-0.4, 0.4), "sink": (0.0, 0.3),
         "lean": (0.0, 0.45), "twist": (-1.0, 1.0), "back": (0.0, 1.0), "side": (-1.0, 1.0), "turn": (-1.0, 1.0),
         "step_at": (0.0, 0.4), "step_s": (0.2, 1.2), "rise": (0.05, 0.4)}
NAMES = list(KNOBS)
ZERO = {n: 0.0 for n in NAMES} | {"step_s": 0.2, "rise": 0.2}
# the first lab's best (2026-12-29, pinned start), in line
FIRST = ZERO | {"arm_in": 0.389, "arm_down": 0.406, "sink": 0.299, "lean": 0.353, "back": 0.304, "step_at": 0.058,
                "step_s": 1.192, "rise": 0.18}
DOWN = np.radians(30.0)
WATCH = 2.5
CRUSH = 0.15          # B's contact impulse on A over the 0.5 s before A fell, in A-weight seconds

_W = {}
_A = {"model": None, "ease": 1.0, "settle": 0.5, "b_after": "stop", "moment": "real", "hold": 0.2}


def _setup():
    import pull_calib as pc
    import sumo  # noqa: F401
    from sumo.full_speed import lower_priority
    lower_priority()
    import torch
    torch.set_num_threads(1)
    from rung_env import worker_env
    env = worker_env(pc.STAGE, pc.WRESTLER, _A["model"], assisted=False, body=True, pinned={"shikiri": 0.0})
    env.stage.set_goal("pull_still")
    env.stage.force_helped = False
    env.stage.pull_give = 0.0
    pc._env = env
    return env


class Ease:
    """Per substep: the pin (pull_calib.Wall) while `pin`; after it a horizontal spring on A's pelvis toward where it
    was pinned, its strength `k` (1 .. 0) set by the caller."""

    def __init__(self, wall):
        self.wall = wall
        self.k = 0.0
        self.x0 = None
        self.support = np.zeros(3)

    def install(self):
        self.wall.env.stage.__dict__.pop("perturb", None)
        self.wall.env.stage.perturb = self

    def __call__(self, env, dt):
        self.wall(env, dt)
        d, pa = env.data, self.wall.pa
        self.support = np.zeros(3)
        if not self.wall.on and self.k > 0.0 and self.x0 is not None:
            m = 150.0
            f = -self.k * (6000.0 * (d.xpos[pa][:2] - self.x0) + 2.0 * 0.8 * np.sqrt(6000.0 * m) * d.cvel[pa][3:5])
            d.xfrc_applied[pa, :2] = f
            self.support[:2] = f


def _belt_hands(env, a, u=None):
    """a's hands to B's belt either side of its middle, effort and grip full (u: an offset added to both, world m)."""
    from sumo.wrestler import A_EFFORT, A_GRIP, A_TARGETS
    d, m, A, B = env.data, env.model, env.me, env.opp
    belt = int(B.mawashi_geom)
    o, Rh, _ = A.heading(d)
    c = d.geom_xpos[belt]
    ax = d.geom_xmat[belt].reshape(3, 3)[:, 2]
    w = c[:2] - o[:2]
    w = np.array([*(w / max(np.linalg.norm(w), 1e-6)), 0.0])
    left = np.array([-w[1], w[0], 0.0])
    r = float(m.geom_size[belt][0])
    for h, s in enumerate((1.0, -1.0)):
        p = c + s * 0.12 * np.sign(left @ ax) * ax - r * w
        if u is not None:
            p = p + u
        _target(A, d, a, h, p)
        a[A_EFFORT.start + h] = 1.0
        a[A_GRIP.start + h] = 1.0


def _target(A, d, a, h, p):
    from sumo.wrestler import A_TARGETS
    o, Rh, _ = A.heading(d)
    off = (p - o) @ Rh - A.t_center[h] - A.target_offset[h]
    if h < 4:
        off[1] *= A.mirror_y[h]
    a[A_TARGETS.start + 3 * h:A_TARGETS.start + 3 * h + 3] = np.clip(
        np.where(off >= 0, off / A.t_pos[h], off / A.t_neg[h]), -1, 1)


def _snap_for(seed):
    """Set up seed's moment (B leaning on A, both hands on B's belt, A standing on its own) and snapshot it."""
    import pull_calib as pc
    from sumo.opponent import FrozenPolicy
    from sumo.stages.bout import find_policy
    env = pc._env or _setup()
    st = env.stage
    env.reset(seed=seed)
    env.play_on = True
    wall = pc.Wall(env)
    ease = Ease(wall)
    ease.install()
    if getattr(st, "_adv_policy", None) is None:
        st._adv_policy = FrozenPolicy(find_policy(st.advance_stage))
    st._pull_run, st._advancing = False, True
    d, m, A, B = env.data, env.model, env.me, env.opp
    belt = int(B.mawashi_geom)
    A.grip_snap = ({belt}, int(m.geom_bodyid[belt]), 0.2, True, True)
    pol = _W["pol"]
    t_touch = t_held = t_free = None
    sup = []
    while env.t < 18.0:
        if wall.on:
            a = A.hold_action()
        else:
            a = pol(env.observe(0))
        if t_touch is not None:
            _belt_hands(env, a)
        if t_free is not None:
            s = env.t - t_free
            ease.k = max(0.0, 1.0 - s / _A["ease"])
            if s >= _A["ease"] + _A["settle"]:
                break
            if s >= _A["ease"] - 0.3:
                sup.append(float(np.linalg.norm(ease.support)))
        env.step(a, opp_action=st.drive_b(env, st._adv_policy))
        if env.fell(1):
            return None, "B fell in setup"
        if env.fell(0) or env.events["out_of_ring"][0]:
            return None, "fell in ease" if t_free is not None else "A fell pinned"
        if t_touch is None and pc._touching(env):
            t_touch = env.t
        both = all(g.active and g.body in B.body_ids for g in A.grips[:2])
        if t_free is None:
            if both and t_held is None:
                t_held = env.t
            if not both:
                t_held = None
            if t_held is not None and env.t >= max(t_held, t_touch) + 1.0:
                wall.on = False          # the pin becomes the fading spring
                ease.x0 = d.xpos[wall.pa][:2].copy()
                ease.k = 1.0
                t_free = env.t
    else:
        return None, "no hold" if t_touch is not None else "never touched"
    ease.k = 0.0
    lean, push, to_a = pc._b_state(env)
    bm = float(sum(m.body_mass[b] for b in B.body_ids))
    am = float(sum(m.body_mass[b] for b in A.body_ids))
    held = all(g.active and g.body in B.body_ids for g in A.grips[:2])
    info = {"seed": seed, "b_lean": round(lean, 3), "b_push_w": round(push / (bm * 9.81), 3),
            "a_mass": round(am, 1), "b_mass": round(bm, 1), "held": held}
    return (env.snapshot(), ease, to_a, info), None


def _snap_real(seed):
    """seed's moment from a real pull_still episode at the gate's dials: the live policy as A, the stage's own B (the
    runner, no give); the first moment both A's hands have held B for `--hold` s with both up. Snapshot it."""
    import pull_calib as pc
    env = pc._env or _setup()
    env.reset(seed=seed)
    env.play_on = True
    d, m, A, B = env.data, env.model, env.me, env.opp
    pol = _W["pol"]
    t_held = None
    while env.t < 12.0:
        env.step(pol(env.observe(0)))
        if env.fell(1) or env.events["out_of_ring"][1]:
            return None, "B lost before a hold"
        if env.fell(0) or env.events["out_of_ring"][0]:
            return None, "A lost before a hold"
        both = all(g.active and g.body in B.body_ids for g in A.grips[:2])
        if not both:
            t_held = None
        elif t_held is None:
            t_held = env.t
        elif env.t >= t_held + _A["hold"]:
            break
    else:
        return None, "never held with both"
    lean, push, to_a = pc._b_state(env)
    bm = float(sum(m.body_mass[b] for b in B.body_ids))
    am = float(sum(m.body_mass[b] for b in A.body_ids))
    belt = int(m.geom_bodyid[int(B.mawashi_geom)])
    info = {"seed": seed, "t": round(env.t, 2), "b_lean": round(lean, 3), "b_push_w": round(push / (bm * 9.81), 3),
            "a_mass": round(am, 1), "b_mass": round(bm, 1),
            "on_belt": sum(g.body == belt for g in A.grips[:2]),
            "gap": round(float(np.linalg.norm(d.xpos[A.b["pelvis"]][:2] - d.xpos[B.b["pelvis"]][:2])), 2)}
    return (env.snapshot(), None, to_a, info), None


def _init(model, ease_s, settle, b_after, moment, hold):
    from sumo.opponent import FrozenPolicy
    _A.update(model=model, ease=ease_s, settle=settle, b_after=b_after, moment=moment, hold=hold)
    env = _setup()
    st = env.stage
    st._load_runner()
    _W["pol"] = FrozenPolicy(model)
    _W["seed"], _W["rec"] = None, None


def _moment(seed):
    """seed's moment, set up again unless it is this worker's last (a body-randomized reset rebuilds the model, so a
    worker keeps one seed's snapshot at a time)."""
    if _W.get("seed") != seed:
        _W["rec"], _W["err"] = (_snap_real if _A["moment"] == "real" else _snap_for)(seed)
        _W["seed"] = seed
    return _W["rec"], _W["err"]


def _b_on_a(env):
    """B's contact force on A now (world N)."""
    import mujoco
    d, m = env.data, env.model
    a, b = set(env.me.geoms.tolist()), set(env.opp.geoms.tolist())
    f6 = np.zeros(6)
    tot = np.zeros(3)
    for ci in range(d.ncon):
        c = d.contact[ci]
        g1, g2 = int(c.geom1), int(c.geom2)
        if g1 in b and g2 in a:
            sign = 1.0           # (the force geom1 puts on geom2, along the normal from 1 to 2)
        elif g1 in a and g2 in b:
            sign = -1.0
        else:
            continue
        mujoco.mj_contactForce(m, d, ci, f6)
        tot += sign * (c.frame.reshape(3, 3).T @ f6[:3])
    return tot


PLACE_MAX = 2.5      # s, the most the hands get to reach their placement
CLOSE_TO = {"belt": 0.6, "wrist": 0.75, "hook": 0.5}   # m pelvis to pelvis A walks in to while placing
PLACE_HOLD = 0.2     # s placed before the yank starts


def _place_spots(env, place):
    """(2, 3) world targets for A's hands (l, r) and the geoms that count as placed, or None for "none"."""
    d, m, A, B = env.data, env.model, env.me, env.opp
    t = d.xpos[B.b["pelvis"]][:2] - d.xpos[A.b["pelvis"]][:2]
    t = t / max(float(np.linalg.norm(t)), 1e-6)
    u = np.array([t[0], t[1], 0.0])              # A -> B
    left = np.array([-t[1], t[0], 0.0])          # A's left
    hr = float(m.geom_size[A.hand_geoms[0]][0])
    if place == "belt":
        g = int(B.mawashi_geom)
        c, ax, r = d.geom_xpos[g], d.geom_xmat[g].reshape(3, 3)[:, 2], float(m.geom_size[g][0])
        sg = np.sign(left @ ax) or 1.0
        half = float(m.geom_size[g][1])     # (the sides of the hips: the front is behind the belly, which the
        return np.array([c + s * sg * (0.85 * half + r) * ax for s in (1.0, -1.0)]), {g}   # hands slide down)
    if place == "wrist":                         # each hand to the forearm on its side, near the hand end
        out, geoms = [], set()
        for h, side in enumerate((1.0, -1.0)):
            best = None
            for nm in ("b_forearm_l", "b_forearm_r"):
                g = int(m.geom(nm).id)
                c = d.geom_xpos[g]
                if best is None or side * (c - d.xpos[A.b["pelvis"]]) @ left > side * (best[1] - d.xpos[A.b["pelvis"]]) @ left:
                    best = (g, c.copy())
            g = best[0]
            ax = d.geom_xmat[g].reshape(3, 3)[:, 2]
            half = float(m.geom_size[g][1])
            hb = d.xpos[int(m.geom_bodyid[int(m.geom("b_hand_" + m.geom(g).name[-1]).id)])]
            e = best[1] + half * ax if (best[1] + half * ax - hb) @ (best[1] + half * ax - hb) < \
                (best[1] - half * ax - hb) @ (best[1] - half * ax - hb) else best[1] - half * ax
            p = best[1] + 0.7 * (e - best[1])
            out.append(p - (float(m.geom_size[g][0]) + hr) * u)
            geoms.add(g)
        return np.array(out), geoms
    if place == "hook":                          # on top of each shoulder, a little behind its middle
        g = int(B.chest_geom)
        c, ax = d.geom_xpos[g], d.geom_xmat[g].reshape(3, 3)[:, 2]
        r, half = float(m.geom_size[g][0]), float(m.geom_size[g][1])
        sg = np.sign(left @ ax) or 1.0
        return np.array([c + s * 0.8 * half * sg * ax + 0.3 * r * u + np.array([0, 0, r + hr])
                         for s in (1.0, -1.0)]), {g, int(m.geom("b_head").id)}
    return None, set()


def _placed(env, place, geoms):
    A, B, d = env.me, env.opp, env.data
    if place in ("belt", "wrist"):
        return all(g.active and any(int(env.model.geom_bodyid[x]) == g.body for x in geoms) for g in A.grips[:2])
    if place == "hook":                          # both hands touching B's back half above the belt
        bp = d.xpos[B.b["pelvis"]]
        t = bp[:2] - d.xpos[A.b["pelvis"]][:2]
        n = 0
        for h in range(2):
            hp = d.site_xpos[A.site["hand_" + "lr"[h]]]
            touching = any(int(c.geom1) == A.hand_geoms[h] and int(c.geom2) in B.geoms or
                           int(c.geom2) == A.hand_geoms[h] and int(c.geom1) in B.geoms for c in d.contact[:d.ncon])
            n += touching and hp[2] > bp[2] + 0.35          # on the shoulders (over the chest's top), not the front
        return n == 2
    return True


def _place(env, pol, place):
    """Drive the hands to `place` (the policy doing the rest, the stage's B): (placed, seconds taken), or (None, t)
    when someone went down first."""
    if place in (None, "none"):
        return True, 0.0
    from sumo.wrestler import A_EFFORT, A_GAIT, A_GRIP
    d, A = env.data, env.me
    t0, t_ok = env.t, None
    A.grip_allow = None
    spots, geoms = _place_spots(env, place)
    for g in A.grips[:2]:                # let go of what the policy held (a chest hold) to reach the new spot
        g.reset()
    ok = False
    while env.t < t0 + PLACE_MAX:
        spots, _ = _place_spots(env, place)
        a = np.array(pol(env.observe(0)), float)
        for h in range(2):
            _target(A, d, a, h, spots[h])
            a[A_EFFORT.start + h] = 1.0
            near = np.linalg.norm(d.site_xpos[A.site["hand_" + "lr"[h]]] - spots[h]) < 0.06
            held = A.grips[h].active
            a[A_GRIP.start + h] = 1.0 if place != "hook" and (near or held) else 0.0
            if held and not any(int(env.model.geom_bodyid[x]) == A.grips[h].body for x in geoms):
                A.grips[h].reset()       # (a hold on the wrong part: let go)
        gap = float(np.linalg.norm(d.xpos[A.b["pelvis"]][:2] - d.xpos[env.opp.b["pelvis"]][:2]))
        a[A_GAIT.start:A_GAIT.start + 3] = (float(np.clip(2.0 * (gap - CLOSE_TO[place]), -0.5, 1.0)), 0.0, 0.0)
        env.step(a)
        if env.fell(0) or env.fell(1) or env.events["out_of_ring"][0] or env.events["out_of_ring"][1]:
            A.grip_allow = None
            return None, round(env.t - t0, 2)
        if _placed(env, place, geoms):
            t_ok = env.t if t_ok is None else t_ok
            if env.t >= t_ok + PLACE_HOLD:
                ok = True
                break
        else:
            t_ok = None
    A.grip_allow = None
    _W["miss"] = [round(float(np.linalg.norm(d.site_xpos[A.site["hand_" + "lr"[h]]] - spots[h])), 2) for h in range(2)]
    return ok, round(env.t - t0, 2)


def _hands_on_b(env):
    """The force A's hands put on B (world N): their holds' pull and their contact pushes."""
    import mujoco
    d, m, A, B = env.data, env.model, env.me, env.opp
    f = np.zeros(3)
    for g in A.grips[:2]:
        if g.active and g.body in B.body_ids:
            f -= np.asarray(g.force, float)
    hands = set(int(x) for x in A.hand_geoms[:2])
    bg = set(B.geoms.tolist())
    f6 = np.zeros(6)
    for ci in range(d.ncon):
        c = d.contact[ci]
        g1, g2 = int(c.geom1), int(c.geom2)
        if g1 in hands and g2 in bg:
            sign = 1.0                   # (the force geom1 puts on geom2)
        elif g2 in hands and g1 in bg:
            sign = -1.0
        else:
            continue
        mujoco.mj_contactForce(m, d, ci, f6)
        f += sign * (c.frame.reshape(3, 3).T @ f6[:3])
    return f


def _play(rec, x, place="none"):
    """One yank from a seed's moment: its measures."""
    import pull_calib as pc
    from sumo.wrestler import A_GAIT, A_HEIGHT, A_TWIST, HEIGHT_RANGE
    snap, ease, to_a, info = rec
    env = pc._env
    env.restore(snap)
    env.play_on = True
    if ease is not None:
        ease.install()
        ease.wall.on, ease.k = False, 0.0
    st = env.stage
    d, A, B = env.data, env.me, env.opp
    pol = _W["pol"]
    k = dict(zip(NAMES, x))
    placed, t_place = _place(env, pol, place)
    if placed is None:                           # (A or B down while placing)
        return {"seed": info["seed"], "place": place, "placed": False, "place_lost": True, "best": 0.0,
                "a_fell": True, "a_out": False, "t_a_fell": 0.0, "b_fell": False, "b_out": False, "t_b_fell": None,
                "won": False, "imp": 0.0, "imp_down": 0.0, "b_over_back": 0.0, "b_over_side": 0.0, "b_com_z": 0.0,
                "fall_back": 0.0, "b_first": False, "cause": "placing"}
    grip_on = 0.0 if place == "hook" else 1.0
    lat_ = d.xpos[B.b["pelvis"]][:2] - d.xpos[A.b["pelvis"]][:2]
    to_a = -lat_ / max(float(np.linalg.norm(lat_)), 1e-6)     # (B -> A again, after the placing)
    u3 = np.array([to_a[0], to_a[1], 0.0])       # B -> A
    lat = np.array([-to_a[1], to_a[0], 0.0])     # A's left, facing B... (signed by the knob)
    hands0 = [d.site_xpos[A.site["hand_" + s]].copy() for s in "lr"]
    head0 = d.site_xpos[A.site["head"]].copy()
    am = info["a_mass"] * 9.81
    t0 = env.t
    if ease is not None and _A["b_after"] == "stop":       # B tries to stop once the yank starts: the runner, from its speed toward A down to 0
        vb = d.subtree_linvel[B.b["pelvis"]][:2]
        st._charge_v = max(0.0, float(vb @ to_a))
        st._pull_run, st._advancing = True, False
    pulls, rows = [], []
    a_fell = b_fell = a_out = b_out = False
    t_af = t_bf = None
    ft = np.array([np.cos(DOWN) * to_a[0], np.cos(DOWN) * to_a[1], -np.sin(DOWN)])
    while env.t < t0 + WATCH:
        s = env.t - t0
        ramp = min(1.0, s / k["rise"])
        a = np.array(pol(env.observe(0)), float)
        h0 = a[A_HEIGHT]
        for h in range(2):
            p = hands0[h] + ramp * (k["arm_in"] * u3 + k["arm_side"] * lat - np.array([0, 0, k["arm_down"]]))
            _target(A, d, a, h, p)
            a[15 + h] = 1.0
            a[20 + h] = grip_on
        if k["lean"] > 0.0:
            _target(A, d, a, 4, head0 + ramp * k["lean"] * u3)
        a[A_HEIGHT] = float(np.clip(h0 - ramp * k["sink"] / HEIGHT_RANGE, -1.45, 1))
        if k["twist"] != 0.0:
            a[A_TWIST] = ramp * k["twist"]
        if k["step_at"] <= s < k["step_at"] + k["step_s"]:
            a[A_GAIT.start:A_GAIT.start + 3] = (-k["back"], k["side"], k["turn"])
        if ease is None:                  # the stage's own B
            b_act = None
        elif _A["b_after"] == "stop":
            step = st.charge_accel * env.dt
            st._charge_v = float(np.clip(0.0, st._charge_v - step, st._charge_v + step))
            b_act = st.drive_b(env, st._runner_policy)
        else:
            b_act = st.drive_b(env, st._adv_policy)
        env.step(a) if b_act is None else env.step(a, opp_action=b_act)
        f = _hands_on_b(env)
        fb = _b_on_a(env)
        ca = d.subtree_com[A.b["pelvis"]].copy()
        cb = d.subtree_com[B.b["pelvis"]].copy()
        fa = 0.5 * (d.site_xpos[A.site["foot_l"]] + d.site_xpos[A.site["foot_r"]])
        rows.append((env.t - t0, fb, ca, cb, fa, d.subtree_linvel[A.b["pelvis"]].copy()))
        if not b_fell and env.fell(1):
            b_fell, t_bf = True, round(env.t - t0, 2)
        b_out = b_out or bool(env.events["out_of_ring"][1])
        if not a_fell and (env.fell(0) or env.events["out_of_ring"][0]):
            a_fell, t_af = True, round(env.t - t0, 2)
            a_out = not env.fell(0)
        if not a_fell:            # (only what A pulled on its feet: a fall's drag is no yank)
            pulls.append(float(f @ ft))
    P = np.array(pulls) if pulls else np.zeros(1)
    w = min(len(P), max(1, int(round(0.3 / env.dt))))
    best = float(np.convolve(P, np.ones(w) / w, "valid").max())
    out = {"seed": info["seed"], "place": place, "placed": placed, "t_place": t_place,
           "miss": _W.get("miss") if place != "none" else None, "best": round(best, 1), "a_fell": a_fell, "a_out": a_out, "t_a_fell": t_af,
           "b_fell": b_fell, "b_out": b_out, "t_b_fell": t_bf, "won": bool((b_fell or b_out) and not a_fell)}
    if a_fell:
        T = np.array([r[0] for r in rows])
        i = int(np.searchsorted(T, t_af - 1e-9))
        j0 = int(np.searchsorted(T, t_af - 0.5))
        F = np.array([r[1] for r in rows[j0:i + 1]])
        imp = float(np.linalg.norm(F, axis=1).sum() * env.dt / am)
        imp_down = float(np.clip(-F[:, 2], 0, None).sum() * env.dt / am)
        _, _, ca, cb, fa, va = rows[i]
        rel = (cb - fa)[:2]
        vh = va[:2]
        sp = float(np.linalg.norm(vh))
        out.update({"imp": round(imp, 3), "imp_down": round(imp_down, 3),
                    "b_over_back": round(float(rel @ to_a), 3),          # B's CoM past A's feet, toward A's back
                    "b_over_side": round(float(abs(rel @ lat[:2])), 3),
                    "b_com_z": round(float(cb[2]), 3),
                    "fall_back": round(float(vh @ to_a) / max(sp, 1e-6), 2),   # 1 straight back along the pull, 0 sideways
                    "b_first": bool(b_fell and t_bf <= t_af + 0.3)})
        out["cause"] = "crushed" if imp >= CRUSH and out["b_first"] else "own"
    return out


def _eval_seed(args):
    """One seed, every plan in xs: a list per plan ([] when the seed's setup failed), and the setup's note."""
    seed, xs = args
    rec, err = _moment(seed)
    if rec is None:
        return [[] for _ in xs], {"seed": seed, "err": err}
    return [[_play(rec, x, pl)] for pl, x in xs], rec[3]


def _run(pool, xs, seeds):
    """Every plan on every seed: per plan its rows, and the seeds' setup notes."""
    per_seed = pool.map(_eval_seed, [(s, xs) for s in seeds], chunksize=1)
    return [[r for rows, _ in per_seed for r in rows[i]] for i in range(len(xs))], [n for _, n in per_seed]


def _score(rows):
    if not rows:
        return 0.0
    return float(np.mean([1000.0 * r["won"] + r["best"] * (0.25 if r["a_fell"] else 1.0) for r in rows]))


def _decode(z):
    z = np.clip(np.asarray(z, float), 0.0, 1.0)
    return np.array([lo + zi * (hi - lo) for zi, (lo, hi) in zip(z, KNOBS.values())])


def _vec(plan):
    return np.array([plan[n] for n in NAMES], float)


def _summary(rows):
    if not rows:
        return "no seeds"
    up = [r for r in rows if not r["a_fell"]]
    falls = [r for r in rows if r["a_fell"]]
    pl = [r for r in rows if r.get("place", "none") != "none"]
    s = (f"placed {sum(bool(r['placed']) for r in pl):2d}/{len(pl):2d} (t p50 {np.median([r.get('t_place', 0) for r in pl]):.2f}, "
         f"miss p50 {np.median([max(r.get('miss') or [0]) for r in pl]):.2f} m)  " if pl else "")
    s += (f"n {len(rows):2d}  WON {sum(r['won'] for r in rows):2d}  A up {len(up):2d}  B down/out "
         f"{sum(r['b_fell'] or r['b_out'] for r in rows):2d}  pull p50 {np.median([r['best'] for r in rows]):4.0f}")
    if falls:
        cr = [r for r in falls if r["cause"] == "crushed"]
        s += (f"  | A falls: crushed {len(cr)}, own {len(falls) - len(cr)}, out {sum(r['a_out'] for r in falls)}; "
              f"t p50 {np.median([r['t_a_fell'] for r in falls]):.2f}  impulse p50 "
              f"{np.median([r['imp'] for r in falls]):.2f} (down {np.median([r['imp_down'] for r in falls]):.2f})  "
              f"B over A's feet p50 {np.median([r['b_over_back'] for r in falls]):+.2f} back, "
              f"{np.median([r['b_over_side'] for r in falls]):.2f} side  fall dir back-share p50 "
              f"{np.median([r['fall_back'] for r in falls]):+.2f}  B down first {sum(r['b_first'] for r in falls)}")
    return s


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--search", action="store_true")
    ap.add_argument("--plans", action="store_true")
    ap.add_argument("--placements", action="store_true",
                    help="the hands first moved to B's belt, a wrist or over their back (a hook), then plans from there")
    ap.add_argument("--place", default="none", choices=("none", "belt", "wrist", "hook"), help="--search's placement")
    ap.add_argument("--wrap", type=int, default=1, help="$SUMO_WRAP_GRIP for the lab (wrist holds to 900 N)")
    ap.add_argument("--seeds", type=int, default=6)
    ap.add_argument("--seed0", type=int, default=9000)
    ap.add_argument("--gens", type=int, default=14)
    ap.add_argument("--pop", type=int, default=12)
    ap.add_argument("--procs", type=int, default=6)
    ap.add_argument("--check", type=int, default=16, help="fresh seeds the plans play on")
    ap.add_argument("--ease", type=float, default=1.0)
    ap.add_argument("--settle", type=float, default=0.5)
    ap.add_argument("--hold", type=float, default=0.2, help="real moment: s both hands have held B")
    ap.add_argument("--moment", choices=("real", "pinned"), default="real",
                    help="real: a pull_still episode's first two-hand hold (the live policy, the stage's B); pinned: "
                         "the presser on a pinned A, eased off (the second version)")
    ap.add_argument("--b-after", choices=("stop", "presser"), default="stop",
                    help="B once the yank starts: the runner stopping from its speed (pull_calib's presser_stop), or the presser walking on")
    ap.add_argument("--model", default=os.path.join(ROOT, "runs", "probe", "pull_yank", "policy_1229", "latest.zip"))
    ap.add_argument("--out", default=os.path.join(ROOT, "runs", "probe", "pull_yank", "eased"))
    a = ap.parse_args()
    import multiprocessing as mp
    os.environ["SUMO_WRAP_GRIP"] = str(a.wrap)       # (before the workers import sumo)
    os.makedirs(a.out, exist_ok=True)
    seeds = list(range(a.seed0, a.seed0 + a.seeds))
    check = list(range(a.seed0 + 500, a.seed0 + 500 + a.check))
    t0 = time.time()
    ctx = mp.get_context("spawn")
    log = open(os.path.join(a.out, "log.txt"), "a")
    initargs = (a.model, a.ease, a.settle, a.b_after, a.moment, a.hold)

    def say(s):
        print(s, flush=True)
        log.write(s + "\n")
        log.flush()

    def table(plans, seeds_):
        with ctx.Pool(a.procs, initializer=_init, initargs=initargs) as pool:
            res, notes = _run(pool, [(p.get("place", "none"), _vec(p)) for p in plans.values()], seeds_)
        bad = [n for n in notes if "err" in n]
        ok = [n for n in notes if "err" not in n]
        say(f"moments: {len(ok)} of {len(notes)}"
            + (f"  (at t p50 {np.median([n.get('t', 0) for n in ok]):.1f} s, B lean p50 {np.median([n['b_lean'] for n in ok]):.2f} m, press p50 "
               f"{np.median([n['b_push_w'] for n in ok]):.2f} of B's weight, both on the belt "
               f"{sum(n.get('on_belt', 0) == 2 for n in ok)}, gap p50 {np.median([n.get('gap', 0) for n in ok]):.2f} m)" if ok else "")
            + (f"; failed: " + ", ".join(f"{n['seed']} {n['err']}" for n in bad) if bad else ""))
        for (name, _), rows in zip(plans.items(), res):
            say(f"  {name:18s} " + _summary(rows))
        return res, notes

    say(f"--- {time.strftime('%Y-%m-%d %H:%M')}  wrap grip {a.wrap}, moment {a.moment} (hold {a.hold} s), ease {a.ease} s, settle {a.settle} s, B after: {a.b_after}, model {a.model}")
    out = {}
    if a.plans or a.placements:
        if a.placements:
            plans = {}
            for pl in ("none", "belt", "wrist", "hook"):
                plans[f"{pl}: nothing"] = ZERO | {"place": pl}
                plans[f"{pl}: yank"] = FIRST | {"place": pl}
                if pl == "hook":         # pressing down on their back, then stepping back out of their way
                    plans[f"{pl}: press down"] = ZERO | {"place": pl, "arm_down": 0.45, "arm_in": 0.2, "sink": 0.2,
                                                         "back": 0.4, "step_at": 0.1, "step_s": 0.8, "rise": 0.15}
                    plans[f"{pl}: down aside"] = ZERO | {"place": pl, "arm_down": 0.45, "arm_in": 0.2, "sink": 0.2,
                                                         "side": 0.8, "turn": 0.6, "step_at": 0.1, "step_s": 0.8,
                                                         "rise": 0.15}
            res, notes = table(plans, check)
            out["placements"] = {n: {"plan": p, "rows": r} for (n, p), r in zip(plans.items(), res)}
            out["setups"] = notes
        plans = None if not a.plans else {"nothing": ZERO, "first lab's best": FIRST,
                 "+ side step": FIRST | {"side": 0.8},
                 "+ turn": FIRST | {"turn": 0.8},
                 "+ twist": FIRST | {"twist": 0.8},
                 "+ pull aside": FIRST | {"arm_side": 0.3},
                 "+ all aside": FIRST | {"side": 0.8, "turn": 0.6, "twist": 0.8, "arm_side": 0.3},
                 "no catch step": FIRST | {"back": 0.0},
                 "aside, no step": FIRST | {"back": 0.0, "side": 0.8, "turn": 0.6, "twist": 0.8, "arm_side": 0.3}}
        if plans:
            res, notes = table(plans, check)
            out["plans"] = {n: {"plan": p, "rows": r} for (n, p), r in zip(plans.items(), res)}
            out["setups"] = notes
    if a.search:
        import cma
        with ctx.Pool(a.procs, initializer=_init, initargs=initargs) as pool:
            es = cma.CMAEvolutionStrategy([0.5] * len(NAMES), 0.25, {"popsize": a.pop, "bounds": [0, 1], "seed": 1,
                                                                        "verbose": -9})
            best = (-1.0, None, None)
            for gen in range(a.gens):
                zs = es.ask()
                res, _ = _run(pool, [(a.place, _decode(z)) for z in zs], seeds)
                scores = [_score(r) for r in res]
                es.tell(zs, [-s for s in scores])
                i = int(np.argmax(scores))
                if scores[i] > best[0]:
                    best = (scores[i], _decode(zs[i]), res[i])
                say(f"gen {gen:2d}  best {max(scores):6.0f}  mean {np.mean(scores):6.0f}  so far {best[0]:6.0f}  "
                    f"won {sum(r['won'] for r in best[2])}/{len(best[2])}  ({time.time() - t0:.0f} s)")
        bp = dict(zip(NAMES, [round(float(v), 3) for v in best[1]]))
        say("best plan: " + json.dumps(bp))
        say("  search seeds: " + _summary(best[2]))
        plans = {"best": bp,
                 "catch x0.5": bp | {"back": bp["back"] * 0.5},
                 "catch x0.25": bp | {"back": bp["back"] * 0.25},
                 "no catch step": bp | {"back": 0.0},
                 "in line": bp | {"side": 0.0, "turn": 0.0, "twist": 0.0, "arm_side": 0.0},
                 "nothing": ZERO}
        res, notes = table(plans, check)
        out["search"] = {"best": bp, "score": best[0], "search_rows": best[2],
                         "check": {n: {"plan": p, "rows": r} for (n, p), r in zip(plans.items(), res)}}
    with open(os.path.join(a.out, "result.json"), "w") as f:
        json.dump(out, f, indent=1)
    say(f"({time.time() - t0:.0f} s) -> {os.path.relpath(a.out, ROOT)}")


if __name__ == "__main__":
    main()
