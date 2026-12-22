r"""Hybrid lift search: the policy keeps its legs (feet, walk, ankles: its balance), a plan owns the
arms, the crouch and the trunk; CMA-ES searches the plan, scored on clean lifts over a ladder of B's
weights. Why (2026-12-18): no scripted plan with A fully scripted ever lifted clean (the lift lab's
best flipped B over backwards, its carried share counting the topple), and hand-tuning a standing
body is what RL is for; so the policy balances and the search finds the arms' and hips' timing.

The plan is drills_advanced's lift pump (`DrillsAll._lift_prior`, its knobs as stage attributes):
from both my hands on their belt, cycles of pull (hands up and in, trunk back), sink, stand. Its
hands, head, pelvis pitch, effort and grip replace the policy's; its walk and feet are left to the
policy; the hip height either replaces the policy's action (`--height action`) or becomes the
hip-height command the policy sees and follows (`--height command`, crouch_walk's).

A clean lift (per step, CLEAN_S in a row): B's ground force 0, B's trunk under B_TIP deg, A on its
feet only, A's trunk under UPRIGHT deg, and A balanced enough to recover: the pair's capture point (B
weighted by the weight they bear) no more than OUT_MAX m outside A's support polygon (BALANCE "recover",
from scripts/recover_probe.py; "static": no further than OVER m past A's front foot centre).

  .venv\Scripts\python.exe scripts\lift_hybrid.py --track [--height command|action] [--weight 0.46] [--n 8]
      the default pump, the policy on the legs: asked vs reached hip height while holding, and the clean rule
  .venv\Scripts\python.exe scripts\lift_hybrid.py --search NAME [--height command] [--gens 30] [--procs 6]
      [--weights 0.3,0.45,0.6,0.8,1.0] [--seeds 2] -> runs/lift_hybrid/NAME/ (log.jsonl, best.json)
  .venv\Scripts\python.exe scripts\lift_hybrid.py --record NAME [--n 4]   best plan's replays per weight

Score: per weight, lightest first, the share of seeds lifted clean plus PART x the best clean run's share
of CLEAN_S (mean over seeds); stops after a weight with nothing clean and no run over a tenth of CLEAN_S.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

CLEAN_S, UPRIGHT, OVER, B_TIP, PART = 0.25, 45.0, 0.10, float(os.environ.get("LIFT_B_TIP", 30.0)), 0.3
# balance: "balanced enough to recover" (the user, 2026-12-18), from scripts/recover_probe.py lift_v1 (1566 states,
# 64 episodes): the pair's capture point against A's support polygon predicted the policy's recovery best (AUC 0.88,
# best cut 0.095 m with the grips let go, 0.144 m carrying on; held-out 84-85 % vs a 75-79 % base rate). OUT_MAX between
# them. BALANCE "static" is median_v1 / v2's test (OVER m past the front foot's centre along A -> B)
OUT_MAX = float(os.environ.get("LIFT_OUT_MAX", 0.12))
# the drop (2026-12-19 overnight): median_v3's clean lifts kept the belt, so B's fall pulled A down on top; the ideal
# lets go once the lift is clean and stays up. DROP_S of play after the release, UP its weight in the score
DROP_S, UP = 1.5, 1.0
# when A lets go. "clean": after CLEAN_S of clean lift (median_v4-v7). "gone" (the user, 2026-12-19): once B is past
# recovering on their own (their capture point, velocity in, more than B_GONE m behind their own feet, away from me),
# provided they have been off the clay LIFT_AIR s first (a lift, not a push over); then A must stay up DROP_S
RELEASE = os.environ.get("LIFT_RELEASE", "clean")
B_GONE, LIFT_AIR = 0.03, 0.1
UP_HIP, UP_LEAN = 0.6, 60.0
# the drop's own knobs (not the stage's): drop_wait s more of clean lift before letting go; drop_hold > 0.5: the plan
# holds A's pelvis pitch at drop_pitch and asks the hips to drop_h x standing through the drop (else all the policy's)
DROP_DEFAULT = {"drop_wait": 0.0, "drop_hold": 0.5, "drop_pitch": 0.0, "drop_h": 1.0}      # "up" through the drop: hips over 0.6 of standing, trunk within 60 deg of upright
BALANCE = "recover"
DEFAULT_MODEL = os.path.join(ROOT, "runs", "probe", "lift_fix_chunk1", "snap", "latest.zip")
# the clinch start at lift's curriculum bottom (as the 17:33 baseline), the dummy a statue on its own legs
PINS = {"hand_hold": 0.8, "strength": 0.82, "style": 0.93, "shikiri": 0.04, "advance": 0.32,
        "still_press": 0.95, "dodge_touch": 1.4, "lift_apart": -0.8, "lift_b": -0.5, "push_press": -1.8,
        "belt_press": -1.8, "pull_give": 0.54}
# (median_v1 ran pull_in to 0.25, arm_up 0.15, arm_in 0.15: its best sat at those tops; lift_pitch's -1 is the action's cap)
# knob: (lo, hi); everything else of the pump at its default (lift_t_step 0, lift_hips_fwd 0: the feet are the policy's)
SPACE = {
    "lift_t_pull": (0.15, 0.6), "lift_pull_in": (0.0, 0.6), "lift_arm_up": (0.0, 0.45), "lift_arm_in": (0.0, 0.25),
    "lift_sink_h": (0.65, 0.95), "lift_t_sink": (0.15, 0.6), "lift_rise_h": (0.9, 1.1), "lift_t_stand": (0.15, 0.7),
    "lift_pitch": (-1.0, 0.3), "lift_lean_back": (0.0, 0.3), "lift_bal": (0.0, 0.25),
    "drop_wait": (0.0, 0.4), "drop_hold": (0.0, 1.0), "drop_pitch": (-1.0, 0.5), "drop_h": (0.8, 1.05),
}
# the trunk leans back as a whole (2026-12-19, LIFT_HEAD=follow): median_v6's pelvis tilted back ~30 deg but the plan
# held the head target where it was, so the IK bent the lower back ~35 deg forward and the trunk stayed upright. With
# it on, the head target turns about my pelvis with the plan's pitch (`lift_head_follow` of it, centred: y 0) and
# `lift_head_arch` rad further (an arch: the lower back extending), in place of `lift_lean_back`
HEAD = os.environ.get("LIFT_HEAD", "")
HEAD_DEFAULT = {"lift_head_follow": 1.0, "lift_head_arch": 0.15}
if HEAD == "follow":
    SPACE.update({"lift_head_follow": (0.0, 1.5), "lift_head_arch": (0.0, 0.6)})
    SPACE["lift_pull_in"] = (0.0, 0.8)
# the helpful statue (LIFT_HUG=N newtons, 2026-12-19, the user's: B "more a helpful statue" for now): B hugs me, a
# horizontal pull of N between the chests (equal and opposite: internal, as B's arms round me would be), so B's trunk
# stays on my chest rather than folding back off my hands; off once I let go
HUG = float(os.environ.get("LIFT_HUG", 0.0))
# stepping in (LIFT_STEP=1, 2026-12-19): with the trunk back and B hugged, the runs still broke on the pair's capture
# point ahead of my toes (my feet left ~0.6 m back by the policy: a plank leaning on B). The plan then takes the walk
# command's forward part: lift_walk x (the pair's capture point outside my feet / STEP_CP, to 1), toward B
STEP = os.environ.get("LIFT_STEP", "") not in ("", "0")
STEP_CP = 0.05
# the feet held (LIFT_FEET=hold, 2026-12-19): with the trunk back, the policy left its feet ~0.6 m back and the legs
# tilted forward under it (v10's search turned head-follow off for it). The plan then owns each foot target's fore-aft
# part, ramped with the lean from where it was to lift_feet_x m ahead of my pelvis (heading frame; the gait's own
# offsets cancelled), the rest (sideways, height, turn, the gait's timing) the policy's
FEET = os.environ.get("LIFT_FEET", "")
if FEET == "hold":
    SPACE["lift_feet_x"] = (-0.3, 0.25)
    HEAD_DEFAULT["lift_feet_x"] = 0.0
# the lean steered by the pair's balance (LIFT_LEAN=pair, 2026-12-19): A drifted onto B from ~0.3 s in every plan, and
# the pelvis pitch is already at its cap (-1), so a fixed lean can't answer it. The head target then turns back
# about my pelvis (as LIFT_HEAD=follow, which this implies) by lift_arch_max x a share s in 0..1.5, s rising at
# lift_lean_gain per s per m while the pair's capture point is past lift_cp_ref m ahead of my feet's middle
# (toward B), falling as it comes back
LEAN = os.environ.get("LIFT_LEAN", "")
if LEAN == "pair":
    HEAD = "follow"
    SPACE.update({"lift_head_follow": (0.0, 1.5), "lift_lean_gain": (0.0, 20.0), "lift_cp_ref": (-0.15, 0.1),
                  "lift_arch_max": (0.0, 0.8)})
    SPACE.pop("lift_head_arch", None)
    HEAD_DEFAULT.update({"lift_lean_gain": 5.0, "lift_cp_ref": -0.05, "lift_arch_max": 0.4})
# balance credit (LIFT_BAL_SCORE=1, 2026-12-19): with nothing clean, every plan scored alike and CMA-ES had nothing to
# follow. Per episode `bal`: over the steps B is off the clay, the mean of 1 - (the pair's capture point past A's
# feet beyond OUT_MAX) / BAL_SPAN, from 0 to 1; the score adds BAL x its mean per weight
BAL_SCORE = os.environ.get("LIFT_BAL_SCORE", "") not in ("", "0")
BAL, BAL_SPAN = 0.5, 0.3
if STEP:
    SPACE["lift_walk"] = (0.0, 0.8)
    HEAD_DEFAULT["lift_walk"] = 0.3
FIXED = {"lift_cycles": 4, "lift_t_hold": 0.3, "lift_t_step": 0.0, "lift_hips_fwd": 0.0, "lift_wrap": 0.0,
         "lift_lean_bal": 0.0, "lift_sink_more": 0.0,
         # the drill's air wins end an episode 0.15-0.3 s into a lift, before a clean run can show (median_v1's
         # validation: 0.24 and 0.20 s runs cut off so): off here, the episode runs on until B lands or time
         "lift_win_air": 99.0, "lift_win_off": 99.0}

_W = {}


def knobs_of(x):
    import numpy as np
    x = np.clip(np.asarray(x, float), 0.0, 1.0)
    return {k: round(float(lo + (hi - lo) * v), 4) for (k, (lo, hi)), v in zip(SPACE.items(), x)}


def x_of(knobs):
    return [min(max((knobs[k] - lo) / (hi - lo), 0.0), 1.0) for k, (lo, hi) in SPACE.items()]


def default_knobs():
    from sumo.stages.drills import DrillsAll
    return {k: float(DROP_DEFAULT[k] if k in DROP_DEFAULT else HEAD_DEFAULT[k] if k in HEAD_DEFAULT
                     else getattr(DrillsAll, k)) for k in SPACE}


def make_env(model, record=False, bodies=None):
    import sumo  # noqa: F401
    import torch
    torch.set_num_threads(1)
    from sumo.opponent import FrozenPolicy
    from rung_env import worker_env
    if os.environ.get("LIFT_PITCH_RANGE"):   # (research only: what a wider pelvis pitch would give the lift)
        import sumo.wrestler as W
        W.PELVIS_PITCH_RANGE = float(os.environ["LIFT_PITCH_RANGE"])
    env = worker_env("drills_advanced", "median", model, assisted=True, body=False, pinned=dict(PINS),
                     record=record, full_shikiri=True)
    env.stage.set_goal("lift")
    env.stage.force_helped = False
    env.stage.lift_script = 0.0          # the stage's own label off: the plan is run here
    if HUG > 0.0:
        _hug_patch(env)
    if bodies:                           # "A:B": lift_lab's eval body names or pNN, lifter : lifted
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        from lift_lab import body
        a, b = bodies.split(":")
        env.set_athletes([body(a), body(b)])
    return env, FrozenPolicy(model)


def _hug_patch(env):
    """B hugs me (HUG): each physics step, a horizontal pull of HUG N on B's chest toward mine and its opposite
    on mine, while env.hug_on."""
    import numpy as np
    import mujoco
    st = env.stage
    perturb0 = st.perturb
    env.hug_on = True

    def perturb(e, h):
        perturb0(e, h)
        if not getattr(e, "hug_on", False):
            return
        m, d, A, B = e.model, e.data, e.me, e.opp
        ca, cb = A.b["chest"], B.b["chest"]
        v = (d.xipos[ca] - d.xipos[cb])[:2]
        n = float(np.linalg.norm(v))
        if n < 1e-6:
            return
        f = np.array([v[0] / n * HUG, v[1] / n * HUG, 0.0])
        mujoco.mj_applyFT(m, d, f, np.zeros(3), d.xipos[cb].copy(), cb, d.qfrc_applied)
        mujoco.mj_applyFT(m, d, -f, np.zeros(3), d.xipos[ca].copy(), ca, d.qfrc_applied)
    st.perturb = perturb


def _head_follow(env, prior, knobs):
    """LIFT_HEAD=follow: the head target turned about my pelvis by the plan's pitch x lift_head_follow plus
    lift_head_arch (back), centred, from where it was as the plan began."""
    import numpy as np
    from sumo.wrestler import A_PELVIS, A_TARGETS, PELVIS_PITCH_RANGE
    st, w = env.stage, env.me
    h0 = st._lift_head0
    if h0 is None or np.isnan(prior[A_PELVIS]):
        return
    pitch = float(st.lift_pitch)
    lean = float(prior[A_PELVIS]) / pitch if pitch != 0.0 else 1.0
    phi = -float(prior[A_PELVIS]) * PELVIS_PITCH_RANGE * float(knobs.get("lift_head_follow", 1.0)) \
        + float(knobs.get("lift_head_arch", 0.0)) * lean          # back, rad
    c, s_ = np.cos(phi), np.sin(phi)
    x, z = float(h0[0]), float(h0[2])
    local = np.array([x * c - z * s_, 0.0, x * s_ + z * c])
    t0 = A_TARGETS.start
    prior[t0 + 12:t0 + 15] = st._target_action(w, 4, local)


def _feet_hold(env, prior, knobs, feet0):
    """LIFT_FEET=hold: the foot targets' fore-aft from feet0 (their x as the plan began) to lift_feet_x, by the lean."""
    import numpy as np
    from sumo.wrestler import A_PELVIS, A_TARGETS
    st, w = env.stage, env.me
    pitch = float(st.lift_pitch)
    lean = min(max(float(prior[A_PELVIS]) / pitch, 0.0), 1.0) if pitch != 0.0 and not np.isnan(prior[A_PELVIS]) else 1.0
    t0 = A_TARGETS.start
    for i in range(2):
        e = 2 + i
        x = (1.0 - lean) * feet0[i] + lean * float(knobs.get("lift_feet_x", 0.0))
        off = x - float(w.t_center[e][0]) - float(w.target_offset[e][0])
        prior[t0 + 6 + 3 * i] = float(np.clip(off / w.t_pos[e][0] if off >= 0 else off / w.t_neg[e][0], -1.0, 1.0))


def episode(env, pol, knobs, weight, seed, height="command", until=3.5, drop=None):
    """One lift episode under the plan; per-step measures (see the docstring). drop (s, default DROP_S; 0 off):
    once the lift is clean, A lets go of the belt (grips -1, everything else the policy's) and the episode plays
    on (env.play_on) that long; "up": A touched the floor with nothing but its feet all the while."""
    drop = DROP_S if drop is None else drop
    import numpy as np
    from sumo.strategies import ground_force
    from sumo.body import pelvis_height
    from sumo.wrestler import A_GAIT, A_HEIGHT, A_TARGETS, HEIGHT_RANGE
    st = env.stage
    for k, v in {**FIXED, **knobs}.items():
        if not k.startswith("drop_") and k not in HEAD_DEFAULT and hasattr(st, k):
            setattr(st, k, type(getattr(st, k))(v))
    dk = {**DROP_DEFAULT, **{k: v for k, v in knobs.items() if k.startswith("drop_")}}
    obs, _ = env.reset(seed=seed)
    st._helped = False
    st.lift_b_weight = float(weight)
    d, A, B = env.data, env.me, env.opp
    a_feet = set(int(g) for g in A.foot_geoms)
    a_rest = set(np.asarray(A.geoms).tolist()) - a_feet
    b_geoms = set(np.asarray(B.geoms).tolist())
    stand = pelvis_height(A.k, A.mods)
    t0 = A_TARGETS.start
    run = best = air = 0.0
    clean_t = None
    track = []                                     # (asked, reached) hip height x standing while the plan runs
    plan_on = 0.0
    a_h0 = float(st._a_h)
    env.play_on = drop > 0
    env.hug_on = HUG > 0.0
    release_t = None
    up = None
    low, bent = 9.0, 0.0
    gone_max, air_pre = -9.0, None
    cp_out = 0.0
    bal_sum, bal_n = 0.0, 0
    feet0 = None
    cp_mid, lean_s = 0.0, 0.0
    mids = []                                      # A's CoM past the middle of its feet, toward B, while B is up
    from sumo.wrestler import A_GRIP, A_PELVIS
    while True:
        a = np.array(env.drive(0, pol, obs), dtype=float)
        if release_t is not None:
            env.hug_on = False
            a[A_GRIP] = -1.0
            if dk["drop_hold"] > 0.5:            # the plan keeps the trunk and asks the hips up through the drop
                a[A_PELVIS] = dk["drop_pitch"]
                a[A_HEIGHT] = (dk["drop_h"] - float(A.height_base)) / HEIGHT_RANGE
            obs, r, term, trunc, info = env.step(a.astype(np.float32))
            ch2 = d.xpos[A.b["chest"]] - d.xpos[A.b["pelvis"]]
            lean2 = float(np.degrees(np.arccos(np.clip(ch2[2] / max(np.linalg.norm(ch2), 1e-9), -1, 1))))
            hip2 = float(d.xpos[A.b["pelvis"]][2]) / stand
            low = min(low, hip2); bent = max(bent, lean2)
            if env.fell(0) or hip2 < UP_HIP or lean2 > UP_LEAN:   # (lying on B is down too, not only the floor)
                up = False
            if env.t >= release_t + drop:
                if up is None:
                    up = True
                break
            continue
        prior = st._lift_prior(env, a)
        if prior is not None:
            plan_on += env.dt
            if LEAN == "pair":
                lean_s = min(max(lean_s + env.dt * float(knobs["lift_lean_gain"]) * (cp_mid - float(knobs["lift_cp_ref"])),
                                 0.0), 1.5)
                _head_follow(env, prior, {**knobs, "lift_head_arch": float(knobs["lift_arch_max"]) * lean_s})
            elif HEAD == "follow":
                _head_follow(env, prior, knobs)
            prior[A_GAIT] = np.nan                 # the walk: the policy's
            if STEP:
                prior[A_GAIT.start] = float(knobs.get("lift_walk", 0.3)) * min(max(cp_out / STEP_CP, 0.0), 1.0)
            prior[t0 + 6:t0 + 12] = np.nan         # the feet: the policy's
            if FEET == "hold":
                if feet0 is None:
                    o_, Rh_, _ = A.heading(d)
                    feet0 = [float(((d.site_xpos[A.site[e]] - o_) @ Rh_)[0]) for e in ("foot_l", "foot_r")]
                _feet_hold(env, prior, knobs, feet0)
            asked = float(A.height_base) + HEIGHT_RANGE * float(prior[A_HEIGHT])
            if height == "command":
                st._a_h = float(np.clip(asked, 0.42, 1.05))   # height_obs sends it while under 1
                prior[A_HEIGHT] = np.nan
            keep = ~np.isnan(prior)
            a[keep] = prior[keep]
            track.append((asked, float(d.xpos[A.b["pelvis"]][2]) / stand))
        elif height == "command" and plan_on == 0.0:
            st._a_h = a_h0
        obs, r, term, trunc, info = env.step(a.astype(np.float32))
        ca = d.subtree_com[A.b["pelvis"]]; cb = d.subtree_com[B.b["pelvis"]]
        va = d.subtree_linvel[A.b["pelvis"]]; vb = d.subtree_linvel[B.b["pelvis"]]
        ma = A.body.mass
        mb = B.body.mass * max(1.0 - float(st._lighten_now) / (B.body.mass * 9.81), 0.0)
        u = (cb - ca)[:2]; u = u / max(np.linalg.norm(u), 1e-6)
        fa = [d.geom_xpos[int(g)] for g in A.foot_geoms]
        front = max(float(f[:2] @ u) for f in fa)
        pc = (ma * ca + mb * cb) / (ma + mb); pv = (ma * va + mb * vb) / (ma + mb)
        om = np.sqrt(9.81 / max(pc[2] - min(f[2] for f in fa), 0.3))
        cp_mid = float((pc[:2] + pv[:2] / om - 0.5 * (fa[0][:2] + fa[1][:2])) @ u)
        if BALANCE == "recover":
            import recover_probe
            cp_out = float(recover_probe.features(env)["pair_cp_out"])
            over = cp_out <= OUT_MAX
        else:
            over = float((pc[:2] + pv[:2] / om) @ u) - front <= OVER
        ch = d.xpos[A.b["chest"]] - d.xpos[A.b["pelvis"]]
        lean = float(np.degrees(np.arccos(np.clip(ch[2] / max(np.linalg.norm(ch), 1e-9), -1, 1))))
        bc = d.xpos[B.b["chest"]] - d.xpos[B.b["pelvis"]]
        btip = float(np.degrees(np.arccos(np.clip(bc[2] / max(np.linalg.norm(bc), 1e-9), -1, 1))))
        is_air = ground_force(env, b_geoms) <= 0.0
        air += env.dt * is_air
        if is_air:
            mids.append(float((ca[:2] - 0.5 * (fa[0][:2] + fa[1][:2])) @ u))
        if is_air and BALANCE == "recover":
            bal_sum += min(max(1.0 - max(cp_out - OUT_MAX, 0.0) / BAL_SPAN, 0.0), 1.0)
            bal_n += 1
        if RELEASE == "gone":
            gone = b_back(env)
            gone_max = max(gone_max, gone)
            if drop > 0 and release_t is None and air >= LIFT_AIR and gone > B_GONE:
                release_t = env.t
                air_pre = air
        planted = ground_force(env, a_rest) <= 0.0 and ground_force(env, a_feet) > 0.0
        if is_air and btip < B_TIP and planted and lean < UPRIGHT and over:
            run += env.dt
            if run >= CLEAN_S and clean_t is None:
                clean_t = round(env.t, 2)
            if RELEASE == "clean" and drop > 0 and clean_t is not None and release_t is None and \
                    run >= CLEAN_S + dk["drop_wait"]:
                release_t = env.t
        else:
            run = 0.0
            if RELEASE == "clean" and drop > 0 and clean_t is not None and release_t is None:
                release_t = env.t              # (the clean run broke before drop_wait: let go now)
        best = max(best, run)
        if release_t is None and (term or trunc or env.t >= until):
            break
    fell_way = None
    if env.fell(0):                                # which way A went down: + toward B
        ca = d.subtree_com[A.b["pelvis"]]; cb = d.subtree_com[B.b["pelvis"]]
        u = (cb - ca)[:2]; u = u / max(np.linalg.norm(u), 1e-6)
        fa = [d.geom_xpos[int(g)] for g in A.foot_geoms]
        fell_way = round(float((ca[:2] - 0.5 * (fa[0][:2] + fa[1][:2])) @ u), 3)
    how = info.get("kimarite") or ("stall" if info.get("stall") else
                                   "fell" if info.get("loss") else ("time" if trunc else "ended"))
    tr = np.array(track) if track else np.zeros((0, 2))
    if env.play_on:
        env.end_recording()
        env.play_on = False
    return dict(seed=seed, weight=weight, clean=clean_t is not None, clean_t=clean_t, best_run=round(best, 3),
                up=up, b_down=bool(env.fell(1)), released=release_t is not None,
                release_at=round(release_t, 2) if release_t else None, air_pre=round(air_pre, 2) if air_pre else None,
                b_back_max=round(gone_max, 3),
                drop_win=bool(release_t is not None and up and env.fell(1)), up_hip_min=round(low, 3) if release_t else None,
                up_lean_max=round(bent, 1) if release_t else None,
                a_mid=round(float(np.median(mids)), 3) if mids else None, fell_way=fell_way,
                air=round(air, 2), bal=round(bal_sum / bal_n, 3) if bal_n else 0.0, how=how, t=round(env.t, 2), plan_s=round(plan_on, 2),
                rise=round(float(st.tracker.rise_peak), 3),
                track_err=round(float(np.mean(np.abs(tr[:, 1] - tr[:, 0]))), 3) if len(tr) else None,
                asked_min=round(float(tr[:, 0].min()), 3) if len(tr) else None,
                reached_min=round(float(tr[:, 1].min()), 3) if len(tr) else None,
                asked_max_after=round(float(tr[int(tr[:, 0].argmin()):, 0].max()), 3) if len(tr) else None,
                reached_max_after=round(float(tr[int(tr[:, 0].argmin()):, 1].max()), 3) if len(tr) else None)


def score(rows_by_w):
    if RELEASE == "gone":
        return score_gone(rows_by_w)
    """per weight: clean share + PART x partial runs, and with the drop on, + UP x the share clean and still up"""
    s = 0.0
    for rows in rows_by_w:
        s += sum(r["clean"] for r in rows) / len(rows) + PART * sum(min(r["best_run"] / CLEAN_S, 1.0) for r in rows) / len(rows)
        s += UP * sum(bool(r.get("up")) for r in rows) / len(rows)
        if BAL_SCORE:
            s += BAL * sum(r.get("bal", 0.0) for r in rows) / len(rows)
    return s


def score_gone(rows_by_w):
    """per weight: share of drop wins (lifted, let go once B is gone, A up, B down) + 0.3 x share let go (lifted and
    gone) + PART x mean air time on the way (to LIFT_AIR x 2.5)"""
    s = 0.0
    for rows in rows_by_w:
        n = len(rows)
        s += sum(r["drop_win"] for r in rows) / n + 0.3 * sum(r["released"] for r in rows) / n
        s += PART * sum(min((r["air_pre"] if r["released"] else min(r["air"], LIFT_AIR)) / (2.5 * LIFT_AIR), 1.0)
                        for r in rows) / n
    return s


def b_back(env):
    """How far B's capture point (their own CoM and velocity) is behind their own feet, away from me (m; < 0: not)."""
    import numpy as np
    import recover_probe as RP
    d, A, B = env.data, env.me, env.opp
    ca, cb, vb = d.subtree_com[A.b["pelvis"]], d.subtree_com[B.b["pelvis"]], d.subtree_linvel[B.b["pelvis"]]
    u = (cb - ca)[:2]; u = u / max(np.linalg.norm(u), 1e-6)
    corners = [c for f in B.foot_geoms for c in RP._sole_corners(env, int(f))]
    floor = min(float(d.geom_xpos[int(f)][2]) for f in B.foot_geoms) - 0.03
    om = np.sqrt(9.81 / max(float(cb[2]) - floor, 0.3))
    cp = cb[:2] + vb[:2] / om
    return float(cp @ u) - max(float(np.asarray(c) @ u) for c in corners)


def _init(model, height, bodies=None):
    from sumo.full_speed import lower_priority
    lower_priority()
    _W["env"], _W["pol"] = make_env(model, bodies=bodies)
    _W["height"] = height


def _eval(job):
    knobs, weights, seeds = job
    out = []
    for w in weights:
        rows = [episode(_W["env"], _W["pol"], knobs, w, s, _W["height"]) for s in seeds]
        out.append(rows)
        if RELEASE == "gone":
            if not any(r["released"] for r in rows) and max(r["air"] for r in rows) < 0.25 * LIFT_AIR:
                break
        elif not any(r["clean"] for r in rows) and max(r["best_run"] for r in rows) < 0.1 * CLEAN_S and \
                not (BAL_SCORE and max(r["air"] for r in rows) > 0.1):
            break
    return score(out), out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--height", choices=["command", "action"], default="command")
    ap.add_argument("--track", action="store_true")
    ap.add_argument("--search", default=None, metavar="NAME")
    ap.add_argument("--record", default=None, metavar="NAME")
    ap.add_argument("--weight", type=float, default=0.46)
    ap.add_argument("--weights", default="0.3,0.45,0.6,0.8,1.0")
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--seed0", type=int, default=7000)
    ap.add_argument("--seeds", type=int, default=2)
    ap.add_argument("--gens", type=int, default=30)
    ap.add_argument("--pop", type=int, default=12)
    ap.add_argument("--sigma", type=float, default=0.25)
    ap.add_argument("--procs", type=int, default=6)
    ap.add_argument("--warm", default=None, metavar="NAME", help="--search: start from that search's best.json")
    ap.add_argument("--release", choices=["clean", "gone"], default=None, help="when A lets go (default RELEASE)")
    ap.add_argument("--out-max", type=float, default=None, help="the balance cut (default OUT_MAX)")
    ap.add_argument("--bodies", default=None, help="lifter:lifted, lift_lab names or pNN (default: median both)")
    ap.add_argument("--plan", default=None, metavar="NAME", help="--record: that search's best plan (default: NAME's own)")
    ap.add_argument("--set", default="", help="--track: knobs, e.g. lift_bal=1,lift_sink_h=0.7")
    args = ap.parse_args()
    global RELEASE, OUT_MAX
    if args.release:
        RELEASE = args.release
        os.environ["LIFT_RELEASE"] = args.release
    if args.out_max is not None:
        OUT_MAX = args.out_max
        os.environ["LIFT_OUT_MAX"] = str(args.out_max)    # (spawned search workers)
    import numpy as np
    import sumo  # noqa: F401

    if args.track:
        env, pol = make_env(args.model, bodies=args.bodies)
        k = default_knobs()
        k.update({kk: float(v) for kk, v in (p.split("=") for p in args.set.split(",") if p)})
        for i in range(args.n):
            print(json.dumps(episode(env, pol, k, args.weight, args.seed0 + i, args.height)), flush=True)
        return

    weights = [float(w) for w in args.weights.split(",")]
    if args.record:
        out = os.path.join(ROOT, "runs", "lift_hybrid", args.record)
        best = json.load(open(os.path.join(ROOT, "runs", "lift_hybrid", args.plan or args.record, "best.json")))
        env, pol = make_env(args.model, record=True, bodies=args.bodies)
        from sumo.replay import export_replay
        rdir = os.path.join(out, "replays")
        os.makedirs(rdir, exist_ok=True)
        for w in weights:
            for i in range(args.n):
                r = episode(env, pol, best["knobs"], w, args.seed0 + 500 + i, best.get("height", args.height))
                ok = r["drop_win"] if RELEASE == "gone" else r["clean"]
                name = f"w{int(round(w * 100)):03d}_s{args.seed0 + 500 + i}_{'pass' if ok else 'fail'}_{r['how']}.json"
                export_replay(env, env.frames, os.path.join(rdir, name),
                              {"stage": "drills_advanced", "success": ok, "seed": r["seed"],
                               "note": f"hybrid lift, B at {w:.0%}: {r['how']}, clean {r['clean_t']}, best run "
                                       f"{r['best_run']} s, let go at {r['release_at']}, A up {r['up']}"})
                print(json.dumps(r), flush=True)
        return

    if args.search:
        import cma
        import multiprocessing as mp
        out = os.path.join(ROOT, "runs", "lift_hybrid", args.search)
        os.makedirs(out, exist_ok=True)
        log = open(os.path.join(out, "log.jsonl"), "a")
        seeds = [args.seed0 + i for i in range(args.seeds)]
        x0 = x_of({**default_knobs(), **json.load(open(os.path.join(ROOT, "runs", "lift_hybrid", args.warm, "best.json")))["knobs"]}) \
            if args.warm else x_of(default_knobs())
        es = cma.CMAEvolutionStrategy(x0, args.sigma, {"bounds": [0, 1], "popsize": args.pop, "seed": 1,
                                                        "verb_disp": 0})
        best = None
        bp = os.path.join(out, "best.json")
        with mp.get_context("spawn").Pool(args.procs, initializer=_init, initargs=(args.model, args.height, args.bodies)) as pool:
            base_s, base_rows = pool.apply(_eval, ((default_knobs(), weights, seeds),))
            print(f"default pump: score {base_s:.3f}", flush=True)
            log.write(json.dumps({"gen": -1, "score": base_s, "knobs": default_knobs(), "rows": base_rows}) + "\n")
            for g in range(args.gens):
                t0 = time.time()
                xs = es.ask()
                ks = [knobs_of(x) for x in xs]
                res = pool.map(_eval, [(k, weights, seeds) for k in ks])
                es.tell(xs, [-s for s, _ in res])
                for k, (s, rows) in zip(ks, res):
                    log.write(json.dumps({"gen": g, "score": s, "knobs": k, "rows": rows}) + "\n")
                    if best is None or s > best["score"]:
                        best = {"score": s, "knobs": k, "rows": rows, "gen": g, "height": args.height,
                                "model": args.model, "weights": weights, "seeds": seeds}
                        json.dump(best, open(bp, "w"), indent=1)
                log.flush()
                top = max(s for s, _ in res)
                cleanw = [max((w for w, rows in zip(weights, best["rows"]) if any(r["clean"] for r in rows)), default=0)]
                print(f"gen {g}: best {top:.3f} (all-time {best['score']:.3f}, clean up to B at {cleanw[0]:.0%}) "
                      f"{time.time() - t0:.0f} s", flush=True)
        return
    ap.print_help()


if __name__ == "__main__":
    main()
