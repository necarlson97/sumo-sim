"""Does carry's lift transfer to drills' lift? One factor at a time (2026-12-26).

The carry rung's `pickup` episode is a lift: B standing on the clay, belly to belly, A's hands latched on its belt,
lift it and hold it (the carry gate passed 128 of 135 at full weight). drills_advanced's `lift` episode, with the same
policy, won 0 of 10 at its gate. This plays one frozen policy, unhelped, on the same seeds, in variants that start from
each end and move single factors toward the other, so the step where lifting collapses names what to change:

  carry side (stage carry, type pickup, top dials, no help, no jolts):
    c_base       as the carry gate plays it
    c_inputs     drills' lift inputs (no goal / facing command, strategy slot "lift")
    c_th90 / c_th60 / c_front
                 the grips moved round the belt from carry's 120 deg toward its front (theta 0, phi 0 is
                 drills' spot: the belt's front face near its end)
  drills side (stage drills_advanced, type lift, the clinch, the statue, no help):
    d_base       the clinch against the statue on the dummy's legs, at full weight
    d_light      ... B at 41 % of its weight (lift's training dial now)
    d_inputs     carry's inputs (goal under my feet, facing B; no strategy slot)
    d_rear       the clinch's hands on carry's rear spot (theta 120, phi 30)
    d_stone      B the stone dummy (every joint locked at the start, no anchor)
    d_own        B A's own size (carry's b_own_size: A's height, A's weight up to BMI 43)
    d_all        rear + stone + own + inputs
    c_slot       carry's command with the "lift" slot shown too
    d_cmd        rear + own + carry's command, the "lift" slot kept
    d_no_rear / d_no_stone / d_no_own / d_no_inputs
                 d_all less one

Each episode is judged by the stage's own success and by one common measure: B "up" while my hands hold its belt
and B's support (the clay, my feet and shins) bears under 5 % of B's weight now; the longest such run (air_s),
lifted = air_s >= 0.5 s, held = air_s >= 1.5 s; B's centre of mass's peak rise; A down. Episodes are cut at --cap s.

  .venv\\Scripts\\python.exe scripts\\lift_bridge.py --model runs\\probe\\lift_bridge\\policy.zip --n 40 --procs 6
  .venv\\Scripts\\python.exe scripts\\lift_bridge.py --only c_base,d_rear --n 8 --replays 2

Approach helps probed and dropped (2026-12-27, best.zip 06:13, lift's dials at difficulty 0.62, gap `lift_apart` 0.5;
the stage code was never committed): a sticky belt whatever the hand-hold gripped 31 of 32 but on the belt's front,
35-54 cm off the spot, and A pushed B down (3 lifts); a latch only within 0.1-0.25 m of the rear spot seldom fired
(7-17 of 32, no lifts); the hands taken round B to the spots, carried out, got both grips 2-7 of 32 (B's arms in the
way: carry's start poses them up). runs/probe/lift_bridge/{snap,spot,reach,reach2}_0614.

Out: runs/probe/lift_bridge/<name>/results.json and a table; --replays K records the first K seeds of each variant
into <name>/<variant>/ for the replay grid.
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

CARRY = dict(stage="carry", goal="pickup", dials=dict(hand_hold=0.0, carry_weight=1.0, carry_jolt=0.0, pick_low=1.0))
DRILL = dict(stage="drills_advanced", goal="lift",
             dials=dict(hand_hold=-1.0, lift_apart=0.0, lift_b=0.0, lift_weight=1.0))
VARIANTS = {
    "c_base": (CARRY, ()),
    "c_inputs": (CARRY, ("inputs",)),
    "c_th90": (CARRY, ("th90",)),
    "c_th60": (CARRY, ("th60",)),
    "c_front": (CARRY, ("front",)),
    "d_base": (DRILL, ()),
    "d_light": (DRILL, ("light",)),
    "d_inputs": (DRILL, ("inputs",)),
    "d_rear": (DRILL, ("rear",)),
    "d_stone": (DRILL, ("stone",)),
    "d_own": (DRILL, ("own",)),
    "d_all": (DRILL, ("rear", "stone", "own", "inputs")),
    "c_slot": (CARRY, ("slot",)),
    "d_cmd": (DRILL, ("rear", "own", "cmd")),
    "d_no_rear": (DRILL, ("stone", "own", "inputs")),
    "d_no_stone": (DRILL, ("rear", "own", "inputs")),
    "d_no_own": (DRILL, ("rear", "stone", "inputs")),
    "d_no_inputs": (DRILL, ("rear", "stone", "own")),
}
# grids (--grid; drills' lift on this code, 2026-12-26): B sized against A (size=HR,WR: B's height and weight x A's),
# the start (the clinch; carry's own IK start, `carry_start`; close in with the hands free, `noclinch`; drawn half way
# back, `apart=0.5`; the walk-in, `apart=1`), and the stall rule on / off (`nostall`)
SIZE_H, SIZE_W = (0.94, 1.0, 1.06), (0.6, 0.8, 1.0, 1.2, 1.4)
GRIDS = {
    "size": {f"z_h{h:.2f}_w{w:.1f}": (DRILL, ("nostall", f"size={h},{w}")) for h in SIZE_H for w in SIZE_W},
    "start": {"s_clinch": (DRILL, ("nostall", "size=1,1")),
              "s_carry": (DRILL, ("nostall", "size=1,1", "carry_start")),
              "s_free": (DRILL, ("nostall", "size=1,1", "noclinch")),
              "s_apart50": (DRILL, ("nostall", "size=1,1", "apart=0.5")),
              "s_walk": (DRILL, ("nostall", "size=1,1", "apart=1"))},
    "stall": {"t_stall": (DRILL, ("size=1,1",)), "t_nostall": (DRILL, ("nostall", "size=1,1"))},
}
GRIDS["new"] = {"n_top": (DRILL, ()), "n_size0": (DRILL, ("lsize=0",)), "n_nostall": (DRILL, ("nostall",)),
                "n_walk": (DRILL, ("apart=1",))}
_NOW = "d=lift_apart:0.24/lift_b:0.43/lift_weight:0.77/lift_size:0.62/strength:0.924"   # lift's dials at 0.62 (2026-12-27)
GRIDS["wall"] = {"w_now": (DRILL, (_NOW,)), "w_clinch": (DRILL, (_NOW + "/lift_apart:0",)),
                 "w_statue": (DRILL, (_NOW + "/lift_b:0",)), "w_light": (DRILL, (_NOW + "/lift_weight:0.6",)),
                 "w_small": (DRILL, (_NOW + "/lift_size:0",)), "w_apart50": (DRILL, (_NOW + "/lift_apart:0.5",))}
GRIDS["hands"] = {f"h_{cm:02d}": (DRILL, (_NOW + "/lift_apart:0.25", f"hb={cm / 100}")) for cm in (0, 1, 2, 5, 10, 20, 40)}
GRIDS["apart2"] = {f"b_{a}": (DRILL, (_NOW + f"/lift_apart:{a}", "hbon")) for a in ("0.45", "0.5", "0.6", "0.75")}
GRIDS["fine"] = {f"f_{mm}mm": (DRILL, (_NOW + "/lift_apart:0.25", f"hb={mm / 1000}")) for mm in (0.2, 1, 3, 6)}
_HALF = "d=lift_apart:0.4/lift_b:0.55/lift_weight:0.82/lift_size:0.7/strength:0.94"   # lift's dials at 0.70 (2026-12-27 17:50)
GRIDS["half"] = {f"x_{a}": (DRILL, (_HALF + f"/lift_apart:{a}",)) for a in ("0", "0.3", "0.4", "0.45", "0.5")}
# (on the cosine curve over 0.75, f781f1a: lift_apart 0.38 / 0.49 / 0.75 start the hands 51% / 73% / all the way back)
GRIDS["grule"] = {f"{k}_{p}": (DRILL, (_HALF + f"/lift_apart:{a}", *fs))
                  for p, a in (("51", "0.38"), ("73", "0.49"), ("100", "0.75"))
                  for k, fs in (("none", ()), ("gfree", ("gfree",)), ("g08", ("grule=0.08",)), ("g15", ("grule=0.15",)))}
for _g in GRIDS.values():
    VARIANTS.update(_g)
UP_SHARE = 0.05          # B's support under this share of its weight: up
LIFTED_S, HELD_S = 0.5, 1.5


def _param(factors, key):
    """The value of a `key=...` factor, None without one."""
    for f in factors:
        if f.startswith(key + "="):
            return f.split("=", 1)[1]
    return None


def _size_b(hr: float, wr: float):
    """B sized x (hr, wr) A's height and weight: the env's own-size B (`b_own_size`, no BMI cap) rescaled."""
    import sumo.roster as R
    if not hasattr(R, "_bridge_orig"):
        R._bridge_orig = R.size_athlete

    def sized(hz, wz, mods=None, name="random", handedness=0.0):
        if name == "b_own":
            hz = R.value_to_z(R.z_to_value(hz, R.POP.height_cm) * hr, R.POP.height_cm)
            wz = R.value_to_z(R.z_to_value(wz, R.POP.weight_kg) * wr, R.POP.weight_kg)
        return R._bridge_orig(hz, wz, mods, name, handedness)
    R.size_athlete = sized


def _carry_clinch(st, env):
    """`carry_start`: the clinch posed as carry's pickup start (Carry._tilt_build at low 1: B upright on the clay,
    slid in until the bodies press, A's hands by its IK to the belt spot, carry's thetas in order), the hands latched
    where they reach, the slot tracker built again for the new places."""
    import numpy as np
    from sumo.stages.carry import Carry
    A, B, d, m = env.me, env.opp, env.data, env.model
    cs = Carry()
    cs._w, cs._clear = 1.0, 0.0
    cs._mb = float(sum(m.body_mass[b] for b in B.body_ids))
    c = d.xpos[A.b["pelvis"]][:2].copy()
    u = d.xpos[B.b["pelvis"]][:2] - c
    yaw = float(np.arctan2(u[1], u[0]))
    best = None
    for th in Carry.TILT_THETAS:
        got = cs._tilt_build(env, c, yaw, th, 0.0, 1.0)
        if best is None or got["miss"] < best[0]:
            best = (got["miss"], th)
        if got["miss"] <= cs.tilt_tol:
            break
    if best[1] != th:
        cs._tilt_build(env, c, yaw, best[1], 0.0, 1.0)
    g = int(B.mawashi_geom)
    body = int(m.geom_bodyid[g])
    for h in range(2):
        A.grips[h].reset()
        if A._hand_off(d, h, body, 0.05) <= 0.03:
            A.latch(d, h, env.grippable[0][g])
    st.tracker = type(st.tracker)(env, st.slot or "own", yank=st.pull_yank, gamma=st.gamma,
                                  legs=st.ep_type in st.legs_types, free_lean=st._free_lean())


def _build(base: dict, factors: tuple, model: str):
    import numpy as np
    from rung_env import worker_env
    from sumo.env import CMD_DIM
    from sumo.stages.base import C_FACE, C_GOAL
    from sumo.stages.carry import Carry
    from sumo.strategies import one_hot

    dials = dict(base["dials"])
    if "light" in factors:
        dials["lift_weight"] = 0.412
    if _param(factors, "lsize") is not None:
        dials["lift_size"] = float(_param(factors, "lsize"))
    if _param(factors, "apart") is not None:
        dials["lift_apart"] = float(_param(factors, "apart"))
    if _param(factors, "d") is not None:         # d=name:v/name:v, any dials
        for kv in _param(factors, "d").split("/"):
            k, v = kv.split(":")
            dials[k] = float(v)
    env = worker_env(base["stage"], "median", model, assisted=False, body=False, pinned=dials, record=False,
                     full_shikiri=True)
    env.set_body_difficulty(1.0)                 # (the rungs' top body draw, both sides alike)
    st = env.stage
    if "hbon" in factors:                        # lift's hands-back start by the dial
        st.lift_hands_back = True
    if _param(factors, "hb") is not None:        # lift's hands-back start, the hands this many m back (arms "f")
        st.lift_hands_back = True
        st.lift_hands_m = float(_param(factors, "hb"))
    st.set_goal(base["goal"])
    if base["stage"] == "drills_advanced":
        st.force_helped = "helped" in factors
    carry_side = base["stage"] == "carry"

    if "th90" in factors or "th60" in factors or "front" in factors:
        th = 90.0 if "th90" in factors else 60.0 if "th60" in factors else 0.0
        st.TILT_THETAS = (th,)
        if "front" in factors:
            st.spot_phi = 0.0
        st._pick.clear()
        st._pick = _NoCache()                    # (every episode tries this spot only)

    if "slot" in factors:                        # carry's command, and the "lift" slot beside it
        st.strategy_obs = lambda env_, i: one_hot("lift") if i == 0 else np.zeros(len(one_hot(None)))
    if "inputs" in factors or "cmd" in factors:
        if carry_side:                           # drills' lift: no command for me, the "lift" slot
            def command_obs(env_, i, _orig=st.command_obs):
                return _orig(env_, i) if i != 0 else np.zeros(CMD_DIM)
            st.command_obs = command_obs
            st.strategy_obs = lambda env_, i: one_hot("lift") if i == 0 else np.zeros(len(one_hot(None)))
        else:                                    # carry's: the goal under my feet (where I stood), facing B
            def command_obs(env_, i, _orig=st.command_obs):
                if i != 0:
                    return _orig(env_, i)
                c = np.zeros(CMD_DIM)
                c[C_GOAL] = (*env_.heading_xy(0, [*st._bridge_goal, 0.0])[:2], 1.0)
                f = env_.heading_xy(0, env_.data.xpos[env_.me.b["pelvis"]] + np.array([*st._bridge_face, 0.0]))[:2]
                c[C_FACE] = (*(f / max(float(np.linalg.norm(f)), 1e-6)), 1.0)
                return c
            st.command_obs = command_obs
            if "inputs" in factors:              # ("cmd": the "lift" slot kept)
                st.strategy_obs = lambda env_, i: np.zeros(len(one_hot(None)))

    if "own" in factors:
        st.b_own_size = Carry.b_own_size

    if "rear" in factors:
        def clinch_spots(env_):
            rh = float(env_.model.geom_size[env_.me.hand_geoms[0]][0])
            return Carry._spots(None, env_, np.radians(Carry.spot_theta),
                                np.radians(Carry.spot_phi), rh)
        st._clinch_spots = clinch_spots

    if "stone" in factors:
        st.lift_legs = 0.0
        st.lift_anchor = 0.0

    if _param(factors, "size") is not None:
        hr, wr = (float(x) for x in _param(factors, "size").split(","))
        st.b_own_size = 1e9
        _size_b(hr, wr)
    if "nostall" in factors:
        st.lift_stall_after = 1e6
    if "noclinch" in factors:
        st._clinch = lambda env_: None
    if "carry_start" in factors:
        st._clinch = lambda env_: _carry_clinch(st, env_)

    orig_reset = st.reset

    def reset(env_, rng, _orig=orig_reset):
        _orig(env_, rng)
        d = env_.data
        st._bridge_goal = d.xpos[env_.me.b["pelvis"]][:2].copy()
        u = (d.xpos[env_.opp.b["pelvis"]] - d.xpos[env_.me.b["pelvis"]])[:2]
        st._bridge_face = u / max(float(np.linalg.norm(u)), 1e-6)
        if "stone" in factors:                   # carry's stone: B's joints locked where they stand
            import dataclasses
            B, m = env_.opp, env_.model
            env_.set_tune(1, dataclasses.replace(B.tune))
            for j, jid in enumerate(B.jids):
                q = float(d.qpos[B.qadr[j]])
                m.jnt_range[jid] = (q - Carry.lock_slack, q + Carry.lock_slack)
    st.reset = reset
    return env


class _NoCache(dict):
    """A `_pick` cache that never keeps anything."""
    def __setitem__(self, k, v):
        pass

    def __contains__(self, k):
        return False


def _weight_now(env) -> float:
    """B's weight now (N): its mass's, less a stage's lightening (carry's `_w`, drills' `lift_b_weight`)."""
    m, B, st = env.model, env.opp, env.stage
    mg = float(sum(m.body_mass[b] for b in B.body_ids)) * 9.81
    if hasattr(st, "_w") and st.name == "carry":
        return st._w * mg
    if getattr(st, "ep_type", None) == "lift":
        return float(min(max(getattr(st, "lift_b_weight", 1.0), 0.0), 1.0)) * mg
    return mg


def _support(env, b_geoms: set, under: set) -> float:
    """Vertical force (N) on B's geoms from the clay and from my feet and shins (`under`)."""
    import mujoco
    import numpy as np
    d = env.data
    n = d.ncon
    if n == 0:
        return 0.0
    f6 = np.zeros(6)
    total = 0.0
    g1, g2 = d.contact.geom1[:n].tolist(), d.contact.geom2[:n].tolist()
    ground = env.is_ground
    for ci in range(n):
        a, b = g1[ci], g2[ci]
        if (a in b_geoms and (ground[b] or b in under)) or (b in b_geoms and (ground[a] or a in under)):
            mujoco.mj_contactForce(env.model, d, ci, f6)
            total += abs(float((d.contact.frame[ci].reshape(3, 3).T @ f6[:3])[2]))
    return total


def run_chunk(job: dict) -> list[dict]:
    import sumo  # noqa: F401  (full speed, the ladder's switches)
    from sumo.full_speed import lower_priority
    lower_priority()
    import torch
    torch.set_num_threads(1)
    import numpy as np
    from sumo import difficulty as difficulty_mod
    from sumo.opponent import FrozenPolicy

    variant, seeds, model, cap, rec_dir = job["variant"], job["seeds"], job["model"], job["cap"], job.get("rec_dir")
    base, factors = VARIANTS[variant]
    env = _build(base, factors, model)
    if rec_dir:
        env.record = True
    policy = FrozenPolicy(model)
    g_r = None if _param(factors, "grule") is None else float(_param(factors, "grule"))
    stage = env.stage.name
    m = env.model
    out = []
    for s in seeds:
        obs, _ = env.reset(seed=s)
        A, B = env.me, env.opp
        b_geoms = {int(g) for g in B.geoms}
        under = {m.geom(A.p + n).id for n in ("foot_l", "foot_r", "shin_l", "shin_r")}
        belt = int(m.geom_bodyid[B.mawashi_geom])
        z0 = float(env.data.subtree_com[B.b["pelvis"]][2])
        held0 = sum(int(g.active and g.body == belt) for g in A.grips[:2])
        run = best = total = rise = 0.0
        t_grip = 0.0 if held0 == 2 else None      # s: both hands first on the belt
        spot_off = None                           # m: the hands' mean distance from lift's spots then
        t_hold = None                             # s: the first up-run reached HELD_S
        spots_of = getattr(env.stage, "_hand_spots", None) if stage != "carry" else None

        def off_now():
            if spots_of is None:
                return None
            hs = np.array([env.data.site_xpos[A.site[h]] for h in ("hand_l", "hand_r")])
            return float(np.linalg.norm(spots_of(env) - hs, axis=1).mean())
        if t_grip is not None:
            spot_off = off_now()
        t_prev = env.t
        off_s = 0.0                               # s: a hand held something off the belt
        off_act = []                              # the policy's grip action on those hands
        releases = 0                              # off-belt holds that let go (the label's ask)
        was_off = [False, False]
        term = trunc = False
        info = {}
        while True:
            a = env.drive(0, policy, obs)
            from sumo.wrestler import A_GRIP
            for h in range(2):
                g = A.grips[h]
                if g.active and g.body != belt:
                    off_act.append(float(a[A_GRIP.start + h]))
            if g_r is not None or "gfree" in factors:   # the grip rule carried out on the grip dims
                a = _grip_rule(env, a, A, belt, spots_of, g_r)
            obs, r, term, trunc, info = env.step(a)
            step = env.t - t_prev
            t_prev = env.t
            n_held = sum(int(g.active and g.body == belt) for g in A.grips[:2])
            for h in range(2):
                g = A.grips[h]
                now_off = bool(g.active and g.body != belt)
                if now_off:
                    off_s += step
                elif was_off[h] and not g.active:
                    releases += 1
                was_off[h] = now_off
            held = n_held > 0
            if t_grip is None and n_held == 2:
                t_grip, spot_off = env.t, off_now()
            share = _support(env, b_geoms, under) / max(_weight_now(env), 1e-6)
            if held and share < UP_SHARE:
                run += step
                total += step
                best = max(best, run)
                if t_hold is None and run >= HELD_S:
                    t_hold = env.t
            else:
                run = 0.0
            rise = max(rise, float(env.data.subtree_com[B.b["pelvis"]][2]) - z0)
            if term or trunc or env.t >= cap:
                break
        ended = term or trunc
        success = bool(difficulty_mod.episode_success(stage, term, trunc, info)) if ended else False
        row = dict(variant=variant, seed=s, t=round(env.t, 2), air_s=round(best, 2), air_total=round(total, 2),
                   lifted=best >= LIFTED_S, held=best >= HELD_S, rise=round(rise, 3), grips0=held0,
                   a_down=bool(env.fell(0, env.stage.allowed_floor(env))), success=success,
                   how=info.get("kimarite") or ("stall" if info.get("stall") else "dropped" if info.get("dropped") else
                                               "fell" if info.get("loss") or info.get("fell") else
                                               "time" if trunc else "ended" if ended else "cap"),
                   a_kg=round(A.body.mass, 1), b_kg=round(B.body.mass, 1), w=round(_weight_now(env) / 9.81, 1),
                   a_m=round(A.body.height, 3), b_m=round(B.body.height, 3),
                   t_grip=None if t_grip is None else round(t_grip, 2),
                   spot_off=None if spot_off is None else round(spot_off, 3),
                   t_hold=None if t_hold is None else round(t_hold, 2),
                   stall_after_lift=bool(info.get("stall")) and best >= LIFTED_S,
                   let=bool(getattr(env.stage, "_lift_let", False)),
                   b_out=bool(env.events["out_of_ring"][1]),
                   off_s=round(off_s, 2), releases=releases,
                   off_act=None if not off_act else round(float(np.mean(off_act)), 3),
                   off_open=None if not off_act else round(float(np.mean(np.array(off_act) < -0.8)), 3))
        if getattr(env.stage, "_start", None) and stage == "carry":
            row["theta"] = env.stage._start.get("theta")
        out.append(row)
        if rec_dir:
            from sumo.replay import export_replay
            os.makedirs(rec_dir, exist_ok=True)
            name = f"{variant}_s{s}_{'lift' if row['lifted'] else 'nolift'}_{row['how']}.json"
            meta = {"stage": stage, "model": os.path.relpath(model, ROOT), "seed": s, "success": row["lifted"],
                    "note": f"{variant} seed {s}: air {row['air_s']} s, rise {row['rise']} m, {row['how']}"}
            export_replay(env, env.frames, os.path.join(rec_dir, name), meta)
    return out


def _grip_rule(env, a, A, belt, spots_of, r):
    """The grip label being weighed for lift (2026-12-27), carried out: each hand open until within `r` m of its
    spot (`grule=R`; then closed), and any hold on them off the mawashi opened (`gfree`: that alone, the policy's
    own grip otherwise). Left to the policy once lift's let-go is on (`_lift_let`)."""
    import numpy as np
    from sumo.wrestler import A_GRIP
    if getattr(env.stage, "_lift_let", False):
        return a
    a = np.array(a, dtype=float, copy=True)
    sp = spots_of(env) if (r is not None and spots_of is not None) else None
    for h in range(2):
        g = A.grips[h]
        if g.active and g.body != belt:
            a[A_GRIP.start + h] = -1.0
        elif sp is not None and not g.active:
            near = np.linalg.norm(env.data.site_xpos[A.site[("hand_l", "hand_r")[h]]] - sp[h]) < r
            a[A_GRIP.start + h] = 1.0 if near else -1.0
    return a


def table(rows: list[dict], order: list[str]) -> str:
    lines = [f"{'variant':10s} {'n':>3s} {'lifted':>7s} {'held':>6s} {'success':>8s} {'A down':>7s} {'let go':>7s} {'B out':>6s} "
             f"{'air s':>6s} {'rise cm':>8s} {'grips0':>6s} {'grip':>6s} {'t_grip':>6s} {'spot cm':>7s} {'B/A kg':>6s}  how"]
    for v in order:
        rs = [r for r in rows if r["variant"] == v]
        if not rs:
            continue
        n = len(rs)
        hows = {}
        for r in rs:
            hows[r["how"]] = hows.get(r["how"], 0) + 1
        mean = lambda k: sum(float(r[k]) for r in rs) / n

        def mean_of(k, scale=1.0):
            vs = [float(r[k]) for r in rs if r.get(k) is not None]
            return f"{scale * sum(vs) / len(vs):.2f}" if vs else "-"
        gripped = sum(r.get("t_grip") is not None for r in rs)
        ratio = sum(r["b_kg"] / r["a_kg"] for r in rs) / n
        lines.append(f"{v:10s} {n:3d} {sum(r['lifted'] for r in rs):3d}/{n:<3d} {sum(r['held'] for r in rs):2d}/{n:<3d} "
                     f"{sum(r['success'] for r in rs):3d}/{n:<3d} {sum(r['a_down'] for r in rs):3d}/{n:<3d} "
                     f"{sum(r.get('let', False) for r in rs):3d}/{n:<3d} {sum(r.get('b_out', False) for r in rs):2d}/{n:<3d} "
                     f"{mean('air_s'):6.2f} {100 * mean('rise'):8.1f} {mean('grips0'):6.2f} {gripped:3d}/{n:<2d} "
                     f"{mean_of('t_grip'):>6s} {mean_of('spot_off', 100):>7s} {ratio:6.2f}  "
                     + ", ".join(f"{k} {c}" for k, c in sorted(hows.items(), key=lambda x: -x[1])))
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default=os.path.join(ROOT, "runs", "median_carry", "latest.zip"))
    ap.add_argument("--only", default="", help="variants, comma-separated (default: all but the grids')")
    ap.add_argument("--grid", default="", help="grids to run: " + ", ".join(GRIDS))
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--seed", type=int, default=7000)
    ap.add_argument("--cap", type=float, default=8.0, help="s an episode runs at most")
    ap.add_argument("--procs", type=int, default=6)
    ap.add_argument("--chunk", type=int, default=10, help="seeds per job")
    ap.add_argument("--replays", type=int, default=0, help="record the first K seeds of each variant")
    ap.add_argument("--name", default="run")
    args = ap.parse_args()

    gridded = {v for g in GRIDS.values() for v in g}
    order = [v for v in args.only.split(",") if v] if args.only else []
    for g in filter(None, args.grid.split(",")):
        order += [v for v in GRIDS[g] if v not in order]
    if not order:
        order = [v for v in VARIANTS if v not in gridded]
    for v in order:
        if v not in VARIANTS:
            sys.exit(f"unknown variant {v}: {', '.join(VARIANTS)}")
    out = os.path.join(ROOT, "runs", "probe", "lift_bridge", args.name)
    os.makedirs(out, exist_ok=True)
    model = os.path.abspath(args.model)
    jobs = []
    for v in order:
        seeds = list(range(args.seed, args.seed + args.n))
        if args.replays:
            jobs.append(dict(variant=v, seeds=seeds[:args.replays], model=model, cap=args.cap,
                             rec_dir=os.path.join(out, v)))
            seeds = seeds[args.replays:]
        for i in range(0, len(seeds), args.chunk):
            jobs.append(dict(variant=v, seeds=seeds[i:i + args.chunk], model=model, cap=args.cap))
    print(f"{model}  {len(order)} variants x {args.n} seeds from {args.seed}  -> {os.path.relpath(out, ROOT)}", flush=True)
    t0 = time.time()
    rows = []
    if args.procs <= 1:
        for j in jobs:
            rows += run_chunk(j)
            print(f"  {j['variant']} {len(rows)} episodes, {time.time() - t0:.0f} s", flush=True)
    else:
        import multiprocessing as mp
        with mp.get_context("spawn").Pool(args.procs) as pool:
            for got in pool.imap_unordered(run_chunk, jobs):
                rows += got
                print(f"  {got[0]['variant'] if got else '?'} done: {len(rows)} episodes, {time.time() - t0:.0f} s",
                      flush=True)
    rows.sort(key=lambda r: (order.index(r["variant"]), r["seed"]))
    with open(os.path.join(out, "results.json"), "w") as f:
        json.dump(dict(model=model, args=vars(args), rows=rows), f, indent=1)
    t = table(rows, order)
    with open(os.path.join(out, "table.txt"), "w") as f:
        f.write(t + "\n")
    print(t)


if __name__ == "__main__":
    main()
