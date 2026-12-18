"""Test the mirror maps (sumo/mirror.py) against the simulation, and measure how
mirror-consistent a policy is.

  python scripts/check_mirror.py                         # map tests, random actions
  python scripts/check_mirror.py --model runs/median_walk_forward/best.zip --stage walk_forward
  python scripts/check_mirror.py --model ... --asym-only  # just the policy's asymmetry

Tests:
  1. kinematics: a random pose and its mirror image (root reflected, joints by
     mirror.JOINTS) put every effector at the reflection of its partner's spot.
  2. observation: a running episode copied and mirrored (physics, wrestler and
     stage state) observes OBS(the original's observation).
  3. dynamics: both copies then step on, one with actions a, the other with
     ACT(a); their observations should stay mirror images (they drift apart
     slowly: contact solving is not exactly mirror-symmetric). Wrestler B's frozen
     policy isn't mirror-symmetric, so the mirror copy's B is driven with the mirror
     of the original B's action (its stage still runs opponent_action, for its state),
     rather than choosing its own; before 2026-12-18 that difference swamped every
     two-wrestler stage from the first step. Judged over the first DYN_STEPS steps
     (under DYN_TOL); an episode ending before MIN_COMPARE steps is tried again on the
     next seed.
With --handed, wrestler A is right-handed (data/tags/handedness.json: a stronger
right arm); its mirror image is then a lefty with the stronger left arm.
With --model, also the policy's asymmetry over its own episodes:
  |pi(OBS(s)) - ACT(pi(s))| per action, and per-foot step stats.
"""
from __future__ import annotations

import argparse
import copy
import os
import sys
from dataclasses import replace

import mujoco
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sumo.body import EFFECTORS  # noqa: E402
from sumo.env import SumoEnv  # noqa: E402
from sumo.mirror import ACT, EFF_PERM, JOINTS, M3, OBS, partner  # noqa: E402

M = M3
ENV_KW: dict = {}      # SumoEnv kwargs (--wrestler)


def mirror_root(qpos, qvel, q0, d0):
    """Free joint reflected in the world's xz plane: position y negates, the
    rotation R -> M R M (quaternion (w, -x, y, -z)); linear velocity (world) y
    negates, angular velocity (body frame) x and z negate."""
    qpos[q0 + 1] *= -1
    qpos[q0 + 4] *= -1
    qpos[q0 + 6] *= -1
    qvel[d0 + 1] *= -1
    qvel[d0 + 3] *= -1
    qvel[d0 + 5] *= -1


def _swap_rows(a):
    return a[::-1].copy()


def _yflip(a):
    a = np.array(a, dtype=float)
    a[..., 1] *= -1
    return a


def mirror_wrestler(w, d):
    """Mirror one wrestler in place: physics state in `d`, then its controller."""
    mirror_root(d.qpos, d.qvel, w.root_q, w.root_d)
    d.qpos[w.qadr] = JOINTS(d.qpos[w.qadr].copy())
    d.qvel[w.dadr] = JOINTS(d.qvel[w.dadr].copy())
    # the torques and forces in force: mj_forward (contact forces, so foot loads) uses them
    d.ctrl[w.act] = JOINTS(np.asarray(d.ctrl[w.act]).copy())
    mirror_root(np.zeros(d.qpos.shape), d.qfrc_applied, 0, w.root_d)    # (a generalized force mirrors as a velocity)
    d.qfrc_applied[w.dadr] = JOINTS(np.asarray(d.qfrc_applied[w.dadr]).copy())
    neg = JOINTS.sign < 0

    def joints2(a):        # (2, n) per +q / -q muscle group: a negated joint swaps groups
        a = a[:, JOINTS.perm].copy()
        a[:, neg] = a[::-1, neg]
        return a

    w.targets_local = _yflip(w.targets_local[EFF_PERM])
    w.target_offset = _yflip(w.target_offset[EFF_PERM])
    w.tau_ff = JOINTS(w.tau_ff)
    w.q_des = JOINTS(w.q_des)
    w.foot_yaw_offset = -_swap_rows(w.foot_yaw_offset)
    fr = _swap_rows(w.foot_rot)
    fr[:, 0] *= -1
    fr[:, 2] *= -1
    w.foot_rot = fr
    # set_action's filter states and the commanded (unfiltered) targets (before 2026-12-16 left out: the copy's
    # targets slewed from the original's, ~1.5 cm off by the first IK)
    for k in ("_tf1", "_tf2", "targets_cmd"):
        if getattr(w, k, None) is not None:
            setattr(w, k, _yflip(getattr(w, k)[EFF_PERM]))
    for k in ("_hf1", "_hf2"):
        if getattr(w, k, None) is not None:
            setattr(w, k, _yflip(getattr(w, k)))
    if getattr(w, "foot_rot_cmd", None) is not None:
        frc = _swap_rows(w.foot_rot_cmd)
        frc[:, 0] *= -1
        frc[:, 2] *= -1
        w.foot_rot_cmd = frc
    for k in ("_af1", "_af2"):         # (foot_rot (2, 3), twist, gaze (2), pitch, roll, swivel (2)), as _filter_targets
        v = getattr(w, k, None)
        if v is not None:
            fr_ = _swap_rows(v[:6].reshape(2, 3))
            fr_[:, 0] *= -1
            fr_[:, 2] *= -1
            setattr(w, k, np.concatenate([fr_.ravel(), [-v[6]], [-v[7], v[8]], [v[9], -v[10]], v[11:13][::-1]]))
    if getattr(w, "shoulder", None) is not None:     # the last plan's shoulders (targets' frame), per side
        w.shoulder = _yflip(_swap_rows(w.shoulder))
    w.action = ACT(w.action)
    w.gait_cmd = w.gait_cmd * np.array([1.0, -1.0, -1.0])
    w.effort = w.effort[EFF_PERM]
    w.grip_cmd = _swap_rows(w.grip_cmd)
    w.twist = -w.twist
    w.pelvis_roll = -w.pelvis_roll
    w.swivel = w.swivel[::-1].copy()
    if getattr(w, "hip_env", None) is not None and w.hip_env.held is not None:   # (the hips' envelope's ratchet, per side)
        w.hip_env.held = w.hip_env.held[::-1]
        for sd, held in zip(w.hip_env.sides, w.hip_env.held):    # (and the ends it set in the model)
            for j in (0, 1):
                w.m.jnt_range[sd["jid"][j]] = held[2 * j:2 * j + 2]
    if getattr(w, "g_qadr", None) is not None:   # the shoulder girdle (sumo/girdle.py): its axes mirror per side,
        for a, idx in ((d.qpos, w.g_qadr), (d.qvel, w.g_dadr), (d.ctrl, w.g_act)):   # so the sides just swap
            a[idx] = np.asarray(a[idx])[::-1].copy()
        w.girdle_des = _swap_rows(w.girdle_des)
        if w._chest_pose is not None:
            M = np.diag([1.0, -1.0, 1.0])
            w._chest_pose = (_yflip(w._chest_pose[0]), M @ w._chest_pose[1] @ M)
    w.gaze = w.gaze * np.array([-1.0, 1.0])
    w.foot_contact = _swap_rows(w.foot_contact)
    w.grips = w.grips[::-1]
    mus = w.muscles
    if w.athlete.handedness != 0:      # a righty's mirror image is a lefty: the arm strengths swap
        mus.peak = joints2(mus.peak)
        mus.effort_w = joints2(mus.effort_w)
        w.kp_full = w.kp_full[JOINTS.perm].copy()
        w.athlete = replace(w.athlete, handedness=-w.athlete.handedness)
    mus.tau = JOINTS(mus.tau)
    mus.act = joints2(mus.act)         # the +q / -q groups' activations (split muscles; before 2026-12-16 left out:
    mus.strain = mus.strain[JOINTS.perm].copy()   # the copy then diverged from its first substep, 0.2-5 rad/s)
    mus.joint_stamina = joints2(mus.joint_stamina)
    mus.effort = joints2(mus.effort)
    if getattr(mus, "_cap", None) is not None:
        mus._cap = joints2(mus._cap)
    g = w.gait
    g.phase = (g.phase + 0.5) % 1.0
    g.cmd = g.cmd * np.array([1.0, -1.0, -1.0])
    g.latch = _yflip(_swap_rows(g.latch))
    g.prev_tilt = _yflip(g.prev_tilt)


def mirror_stage(st):
    """The stage's world-frame state a walk stage keeps (goal, facing, assists)."""
    cw = dict(st.cmd_world)
    if "vel" in cw:
        cw["vel"] = _yflip(cw["vel"])       # heading frame (forward, left)
    if "face_yaw" in cw:
        cw["face_yaw"] = -cw["face_yaw"]
    for k in ("goal", "gaze"):
        if k in cw:
            cw[k] = _yflip(cw[k])
    st.cmd_world = cw
    for k in ("v_cmd", "v_world", "u_cmd", "pull_at", "goal"):
        if isinstance(getattr(st, k, None), np.ndarray):
            setattr(st, k, _yflip(getattr(st, k)))
    for k in ("feet_mid", "feet_vel", "_off0", "_off_prev", "_b_vel",   # world xy (goto_opponent: B's walk;
              "_charge_vel"):                                            # drills' dodge: B's charge)
        if isinstance(getattr(st, k, None), np.ndarray):
            setattr(st, k, _yflip(getattr(st, k)))
    for k in ("feet_prev", "lift_at"):              # per foot, world xy
        if isinstance(getattr(st, k, None), np.ndarray):
            setattr(st, k, _yflip(_swap_rows(getattr(st, k))))
    if getattr(st, "_charge_rec", None) is not None:   # dodge: (B's start, its line, A's start, world xy; the aim's
        b0, line, a0, aim_off = st._charge_rec          # offset beside A, signed to A's left)
        st._charge_rec = (_yflip(b0), _yflip(line), _yflip(a0), -aim_off)
    if isinstance(getattr(st, "_pull_side", None), float):   # pull: +1 with B on my left
        st._pull_side = -st._pull_side
    tr = getattr(st, "tracker", None)
    for k in ("line", "_start", "_their_prev"):          # drills' SlotTracker: world xy
        if isinstance(getattr(tr, k, None), np.ndarray):
            setattr(tr, k, _yflip(getattr(tr, k)))
    if isinstance(getattr(st, "air", None), np.ndarray):
        st.air = _swap_rows(st.air)
    if isinstance(getattr(st, "target", None), dict):
        st.target = {k: (_yflip(v) if isinstance(v, np.ndarray) and v.shape[-1] in (2, 3) else v)
                     for k, v in st.target.items()}
    if isinstance(getattr(st, "_prev_action", None), np.ndarray):
        st._prev_action = ACT(st._prev_action)
    if isinstance(getattr(st, "face_yaw", None), float):
        st.face_yaw = -st.face_yaw
    if hasattr(st, "lead"):                # drills: the beat's lead hand (strike / yank: its mirror is the other hand)
        st.lead = 1 - st.lead
    if hasattr(st, "seq") and hasattr(st.seq, "mirrored"):     # choreo: the choreography, its start spot / heading
        st.seq = st.seq.mirrored()
        st.o, st.yaw0 = _yflip(st.o), -st.yaw0


DYN_STEPS, DYN_TOL, MIN_COMPARE = 10, 1e-3, 25


def mirrored_copy(env: SumoEnv, mirror: bool = True) -> SumoEnv:
    """A deep copy of `env`, mirrored (or not: the baseline). Also brings the
    original's derived quantities up to date (after mj_step they lag the state
    by one physics step), so call observe() again on both."""
    mujoco.mj_forward(env.model, env.data)
    mujoco.mj_subtreeVel(env.model, env.data)
    m = copy.deepcopy(env)
    if not mirror:
        return m
    d = m.data
    for w in m.wrestlers:
        mirror_wrestler(w, d)
        for g in w.grips:            # a hold: the partner body, its local point reflected
            if g.active:
                name = m.model.body(g.body).name
                g.body = m.model.body(name[:2] + partner(name[2:])).id if name[:2] in ("a_", "b_") else g.body
                g.local, g.force = _yflip(g.local), _yflip(g.force)
    m._feel = _yflip(m._feel)        # touch: world force vectors
    m._built_for = [w.athlete for w in m.wrestlers]     # (handedness negated above)
    m.athletes = list(m._built_for)
    m._body_obs = [m._body_block(i) for i in range(len(m.wrestlers))]
    m._opp_obs = [m._opp_blocks(i) for i in range(len(m.wrestlers))]
    m.head_vel = [M @ v for v in m.head_vel]
    mirror_stage(m.stage)
    mujoco.mj_forward(m.model, d)
    mujoco.mj_subtreeVel(m.model, d)
    return m


def worst(err: np.ndarray, labels, n=4) -> str:
    idx = np.argsort(err)[::-1][:n]
    return ", ".join(f"{labels[i]}={err[i]:.2g}" for i in idx if err[i] > 0)


# ---------------------------------------------------------------------- tests
def test_kinematics(n=20, seed=0) -> float:
    env = SumoEnv("stand")
    w, m, d = env.me, env.model, env.data
    assert list(w.joint_names) == list(JOINTS.labels), "joint order differs from joint_list()"
    rng = np.random.default_rng(seed)
    d2 = mujoco.MjData(m)
    err = 0.0
    for _ in range(n):
        d.qpos[:] = m.qpos0
        d.qpos[w.root_q:w.root_q + 3] = rng.normal(0, 0.5, 3)
        quat = rng.normal(size=4)
        d.qpos[w.root_q + 3:w.root_q + 7] = quat / np.linalg.norm(quat)
        d.qpos[w.qadr] = rng.uniform(w.q_lo, w.q_hi)
        d2.qpos[:] = d.qpos
        d2.qvel[:] = 0
        mirror_root(d2.qpos, d2.qvel, w.root_q, w.root_d)
        d2.qpos[w.qadr] = JOINTS(d.qpos[w.qadr].copy())
        mujoco.mj_kinematics(m, d)
        mujoco.mj_kinematics(m, d2)
        for e, name in enumerate(EFFECTORS):
            p = d.site_xpos[w.site[name]]
            q = d2.site_xpos[w.site[EFFECTORS[EFF_PERM[e]]]]
            err = max(err, float(np.abs(M @ p - q).max()))
    print(f"kinematics: max effector mismatch {err:.2e} m over {n} random poses "
          f"({'ok' if err < 1e-6 else 'FAIL'})")
    return err


def run_pair(stage: str, policy, warm: int, steps: int, seed: int):
    """Observation and dynamics tests on one episode."""
    env = SumoEnv(stage, **ENV_KW)
    env.set_progress(10 ** 9)         # stage assists (pulls, low gravity) faded out
    obs, _ = env.reset(seed=seed)
    rng = np.random.default_rng(seed)
    act = (lambda o: policy(o)) if policy else (lambda o: np.clip(rng.normal(0, 0.3, ACT.perm.shape), -1, 1))
    for _ in range(warm):
        obs, *_ = env.step(act(obs))
    twin = mirrored_copy(env, mirror=False)
    mir = mirrored_copy(env)
    from sumo.env import _pad_action
    b_act = {}
    orig_b, mir_b = env.stage.opponent_action, mir.stage.opponent_action

    def rec_b(e):                          # the original B's action, as the env pads it
        b_act["a"] = _pad_action(orig_b(e))
        return b_act["a"]

    def mirrored_b(e):                     # the mirror copy's B plays its mirror (its stage's state still steps)
        mir_b(e)
        return ACT(b_act["a"])
    env.stage.opponent_action, mir.stage.opponent_action = rec_b, mirrored_b
    obs = env.observe(0)
    o2 = mir.observe(0)
    e0 = np.abs(o2 - OBS(obs))
    ok = e0.max() < 1e-4
    print(f"observation ({stage}, after {warm} steps): max mismatch {e0.max():.2e} "
          f"({'ok' if ok else 'FAIL: ' + worst(e0, OBS.labels, 8)})")
    errs = []
    for t in range(steps):
        a = act(obs)
        obs, r1, term1, trunc1, _ = env.step(a)
        o2, r2, term2, trunc2, _ = mir.step(ACT(a))
        o3, *_ = twin.step(a)
        e = np.abs(o2 - OBS(obs))
        errs.append((e.max(), worst(e, OBS.labels, 3), r1, r2, np.abs(o3 - obs).max()))
        if term1 or term2 or trunc1 or trunc2:
            break
    for t in (0, 1, 4, 9, 24, 49, 99, 199):
        if t < len(errs):
            m_, w_, r1, r2, tw = errs[t]
            print(f"  step {t + 1:4d}: max obs mismatch {m_:.2e} (unmirrored twin {tw:.1e})"
                  f"  reward {r1:+.3f} vs {r2:+.3f}  ({w_})")
    if len(errs) >= MIN_COMPARE:
        dyn = max(e[0] for e in errs[:DYN_STEPS])
        print(f"dynamics: max mismatch over the first {DYN_STEPS} steps {dyn:.2e} "
              f"({'ok' if dyn < DYN_TOL else 'FAIL'}; {len(errs)} steps compared)")
    else:
        print(f"dynamics: the episode ended after {len(errs)} steps, too few to judge (< {MIN_COMPARE})")
    return e0.max(), errs


def policy_asymmetry(stage: str, policy, episodes: int, seed: int):
    """|pi(OBS(s)) - ACT(pi(s))| over the policy's own states, and per-foot gait stats."""
    env = SumoEnv(stage, **ENV_KW)
    env.set_progress(10 ** 9)
    diffs, scale = [], []
    stance = np.zeros(2)
    footstep_len = [[], []]
    for ep in range(episodes):
        obs, _ = env.reset(seed=seed + ep)
        prev_c = env.me.foot_contact.copy()
        lift_at = [None, None]
        done = False
        while not done:
            a = policy(obs)
            am = policy(OBS(obs))
            diffs.append(np.abs(np.clip(am, -1, 1) - np.clip(ACT(a), -1, 1)))
            scale.append(np.abs(np.clip(a, -1, 1)))
            obs, _, term, trunc, _ = env.step(a)
            done = term or trunc
            c = env.me.foot_contact
            stance += c > 0
            for i, f in enumerate(("foot_l", "foot_r")):
                p = env.data.site_xpos[env.me.site[f]][:2].copy()
                if prev_c[i] > 0 and c[i] == 0:
                    lift_at[i] = p
                elif prev_c[i] == 0 and c[i] > 0 and lift_at[i] is not None:
                    footstep_len[i].append(float(np.linalg.norm(p - lift_at[i])))
                    lift_at[i] = None
            prev_c = c.copy()
    diffs, scale = np.array(diffs), np.array(scale)
    mean_d = diffs.mean(0)
    print(f"policy asymmetry on {stage} ({episodes} episodes, {len(diffs)} steps): "
          f"mean |pi(Ms) - M pi(s)| = {mean_d.mean():.3f}  (mean |a| = {scale.mean():.3f})")
    print("  most asymmetric actions:", worst(mean_d, ACT.labels, 6))
    tot = stance.sum()
    print(f"  stance share  left {stance[0] / max(tot, 1):.3f}  right {stance[1] / max(tot, 1):.3f}")
    for i, f in enumerate(("left", "right")):
        s = footstep_len[i]
        print(f"  {f:5s} footsteps: {len(s):4d}, mean length {np.mean(s) if s else 0:.3f} m")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="walk_forward")
    ap.add_argument("--model", default=None)
    ap.add_argument("--warm", type=int, default=60, help="steps before the copy is mirrored")
    ap.add_argument("--steps", type=int, default=200)
    ap.add_argument("--episodes", type=int, default=4)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--asym-only", action="store_true")
    ap.add_argument("--wrestler", default="median", help="body: 'median', a wrestler id, or 'default'")
    ap.add_argument("--handed", action="store_true", help="make wrestler A right-handed (arm strength split)")
    args = ap.parse_args()
    if args.wrestler != "default":
        from sumo.roster import resolve_athlete
        ENV_KW["athletes"] = [resolve_athlete(args.wrestler)]
    if args.handed:
        from sumo import roster
        from sumo.athlete import Athlete
        a = (ENV_KW.get("athletes") or [Athlete()])[0]
        h = roster.load_tags()[roster.HANDEDNESS_TAG]
        ENV_KW["athletes"] = [replace(a, handedness=1.0, mods=roster.apply_tag(a.mods, h))]
    policy = None
    if args.model:
        from sumo.opponent import FrozenPolicy
        policy = FrozenPolicy(args.model)
    if not args.asym_only:
        test_kinematics()
        # a seed whose episode lasts long enough to compare (random actions topple most drill episodes within
        # the default warm-up: then shorter ones)
        tries = [(w, args.seed + k) for w in (args.warm, args.warm // 4, 5) for k in range(4)]
        for warm, seed in tries:
            _, errs = run_pair(args.stage, policy, warm, args.steps, seed)
            if len(errs) >= MIN_COMPARE:
                break
    if policy:
        policy_asymmetry(args.stage, policy, args.episodes, args.seed)


if __name__ == "__main__":
    main()
