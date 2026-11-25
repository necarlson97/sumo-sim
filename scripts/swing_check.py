"""Can a body swing its legs at a run's tempo? docs/experiments.md "How fast can the legs swing?"

The pelvis is held in the air and the Mixamo running clips' strides (sumo/run_starts.py, the
legs refit to the clip's knee and ankle positions) are played at a tempo f x the clip's own
cadence (Froude-scaled to the body). The stride length stays the clip's, so f also sets the
speed the stride would carry: v = f x the clip's speed on this body. Two checks:

  --need (default)  controller-free: the torque the ideal swing needs (inverse dynamics, the
                    stride as a periodic Fourier series) against what the muscles can give at
                    that angle and speed (Muscles.fresh_capacity, no fatigue); per joint, the
                    share of the stride where the need is over the capacity.
  --rig             the real chain: target slew -> IK -> joint PD -> muscles, full effort, jog
                    share 1; per joint, the lag and rms error against the ideal and the share
                    of physics steps where the PD asked past the muscles.
  --trace CLIP:F    one stride's hip, frame by frame: angle, speed, need, capacity, isometric.

--tendon S (comma-separated to sweep) puts a series-elastic element in the leg's sagittal joints,
stretching S rad at peak isometric torque; --parallel K a passive hip spring of K x body mass
N m/rad (see need_vs_cap). Neither helped the swing (docs/experiments.md, section 6).

Variants (--variant) patch sumo.config's LEG specs as configured now ("old": the body before the
2026-11-24 adoption) and sumo.muscles.HILL_K in this process (so
the PD stiffness derived from the peaks follows, as a real config change would) and, for the
rig, the foot-orientation slew: see VARIANTS. Bodies (--body): the eval bodies by name, or
human75 (1.80 m, 75 kg, the reference torques as written, the leanest build).

usage: .venv\\Scripts\\python.exe scripts\\swing_check.py [--need | --rig | --trace running:1.0]
           [--body median,giant,... | all] [--variant base,both,...] [--tempos 0.4,0.6,...]
           [--tendon 0,0.1,...] [--parallel K] [--out F.json]
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys

import mujoco
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sumo import config, muscles, roster          # noqa: E402
from sumo import run_starts as R                   # noqa: E402
from sumo import wrestler as W                     # noqa: E402

TEMPOS = [0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3]
JOINTS = ["hip_flex_l", "hip_flex_r", "knee_l", "knee_r", "ankle_flex_l", "ankle_flex_r"]
PARALLEL_REST = 0.35      # rad of hip flexion: --parallel's spring rest angle (~mid-swing)
TENDON_JOINTS = ("hip_flex", "knee", "ankle_flex")    # --tendon's series-elastic joints
HARM = 8            # Fourier harmonics kept for --need (the clip's frames are linearly interpolated)

# proposed values from the literature (docs/experiments.md): vmax above measured sprint joint
# speeds, sprinters' isometric flexion, plantarflexion for running's ~3 N m/kg at 3.5 m/s
VMAX = {"hip_flex": 18.0, "knee": 22.0, "ankle_flex": 20.0}
PEAKS = {"hip_flex": {"pos_peak": 200.0}, "knee": {"pos_peak": 160.0}, "ankle_flex": {"neg_peak": 235.0}}
# Variants patch the LEG specs as configured now. Since the 2026-11-24 adoption that is the "cand"
# body below; "old" is the body before it (what the docs' sections 1-6 call "base" / "as built").
OLD_LEG = {"hip_flex": {"vmax": 12.0, "pos_peak": 150.0}, "knee": {"vmax": 14.0, "pos_peak": 130.0},
           "ankle_flex": {"vmax": 10.0, "neg_peak": 170.0}}
VARIANTS = {
    "base": {},
    "old": {"vmax": {k: v["vmax"] for k, v in OLD_LEG.items()},
            "peaks": {k: {f: x for f, x in v.items() if f != "vmax"} for k, v in OLD_LEG.items()},
            "angle": W.ANGLE_SPEED},
    "speed": {"vmax": VMAX, "hill": 0.33},
    "strength": {"peaks": PEAKS},
    "both": {"vmax": VMAX, "hill": 0.33, "peaks": PEAKS},
    "both_foot": {"vmax": VMAX, "hill": 0.33, "peaks": PEAKS, "angle": 20.0},
    # the top of the measured athlete range at the hip (~300 N m extension, ~250 flexion at 75 kg)
    "athlete_hip": {"vmax": VMAX, "hill": 0.33,
                    "peaks": {**PEAKS, "hip_flex": {"pos_peak": 250.0, "neg_peak": 300.0}}},
    # effective joint vmax standing in for unmodelled tendon / stretch-shortening recoil
    "eff2": {"vmax": {"hip_flex": 36.0, "knee": 44.0, "ankle_flex": 40.0}, "hill": 0.33, "peaks": PEAKS},
    # no speed limit worth the name on the leg's sagittal joints (isometric strength alone): what
    # running's in-vivo hip power implies (Schache 2011: >= 3.8 N m/kg at >= 9.8 rad/s at 9 m/s)
    "flat": {"vmax": {"hip_flex": 200.0, "knee": 200.0, "ankle_flex": 200.0}, "hill": 0.33, "peaks": PEAKS},
    "flat_base": {"vmax": {"hip_flex": 200.0, "knee": 200.0, "ankle_flex": 200.0}},
    # the 2026-11-24 candidate: leg sagittal vmax x10 (the hip keeps ~0.78 of isometric at 10 rad/s, the
    # in-running bound), HILL_K as is (global), the measured peaks, the foot's slew 20 rad/s at a jog
    "cand": {"vmax": {"hip_flex": 120.0, "knee": 140.0, "ankle_flex": 100.0}, "peaks": PEAKS, "angle": 20.0},
    "eff3": {"vmax": {"hip_flex": 54.0, "knee": 66.0, "ankle_flex": 60.0}, "hill": 0.33, "peaks": PEAKS},
}
_ORIG_LEG = list(config.LEG)
_ORIG_HILL = muscles.HILL_K


def apply_variant(name: str) -> float:
    """Patch the leg specs and Hill curvature for `name`; returns the foot-orientation slew (rad/s)."""
    v = VARIANTS[name]
    config.LEG[:] = _ORIG_LEG
    for i, js in enumerate(config.LEG):
        ch = {}
        if js.name in v.get("vmax", {}):
            ch["vmax"] = v["vmax"][js.name]
        ch.update(v.get("peaks", {}).get(js.name, {}))
        if ch:
            config.LEG[i] = dataclasses.replace(js, **ch)
    muscles.HILL_K = v.get("hill", _ORIG_HILL)
    return float(v.get("angle", W.ANGLE_SPEED + W.RUN_FOOT_ANGLE_SPEED))     # (the rig runs at jog share 1)


def make_env(body: str):
    from sumo.env import SumoEnv
    env = SumoEnv("run")
    env.stage.force_type = "stand"
    if body == "human75":
        from sumo.athlete import Athlete
        ath = Athlete(name=body, body=config.BodyConfig(height=1.80, mass=75.0, strength_scale=1.0, build=0.0))
    else:
        hz, wz = {n: (a, b) for n, a, b in roster.eval_bodies(1.0)}[body]
        ath = roster.size_athlete(hz, wz, None, body)
    env.set_athletes([ath] + env.athletes[1:])
    env.reset(seed=0)
    if hasattr(env.me, "_run_start_body"):
        del env.me._run_start_body
    return env


def stride_period(w, c, f: float) -> float:
    return c["period_hat"] * np.sqrt(R._body(w).leg / R.G) / f


def ideal(w, c, u, q0):
    """The clip's pose at stride share u on this body: targets, foot rotations, pelvis pitch, joints."""
    pts, _ = R._frame(c, u, False)
    tt, fr, p, lean, kn, an = R._targets(w, c, pts, False)
    return tt, fr, p, R._legs(w, R._solve(w, tt, fr, p, q0), kn, an, fr, p)


def stride_series(w, c, T, n=120):
    """One stride's joint angles, speeds and accelerations (n samples, periodic Fourier fit)."""
    qs, ps = [], []
    q0 = w.q_nom.copy()
    for k in range(n):
        _, _, p, q0 = ideal(w, c, k / n, q0)
        qs.append(q0.copy())
        ps.append(p)
    F = np.fft.rfft(np.array(qs), axis=0)
    F[HARM + 1:] = 0.0
    wk = 2j * np.pi * np.arange(F.shape[0]) / T
    Q = np.fft.irfft(F, n, axis=0)
    QD = np.fft.irfft(F * wk[:, None], n, axis=0)
    QDD = np.fft.irfft(F * (wk ** 2)[:, None], n, axis=0)
    return Q, QD, QDD, ps


def held(w, d, p):
    d.qpos[w.root_q:w.root_q + 3] = (0.0, 0.0, 1.6)
    d.qpos[w.root_q + 3:w.root_q + 7] = (np.cos(0.5 * p), 0.0, np.sin(0.5 * p), 0.0)
    d.qvel[w.root_d:w.root_d + 6] = 0.0


def need_vs_cap(env, c, f, n=120, tendon=0.0, parallel=0.0):
    """Per joint (JOINTS), the share of the stride where the ideal swing's torque is past capacity,
    and per frame (need, capacity, isometric capacity) for every joint.

    `tendon` > 0 puts a linear series-elastic element (tendon plus aponeurosis, at the joint) in the
    leg's sagittal joints (TENDON_JOINTS): it stretches `tendon` rad at the joint's mean peak
    isometric torque, so k = mean peak / tendon (N m/rad). The muscle then sits at angle
    q_m = q + tau / k (either group: a pulling muscle's tendon lengthens, its fibres shorten by as
    much) and its Hill capacity is read at q_m and dq_m = dq + dtau / k: while the torque falls
    the tendon recoils and the fibres shorten slower than the joint moves (the swing's, and a
    stance's, stretch-shortening). Exact for a known trajectory: no dynamics to integrate.

    `parallel` > 0 adds a passive spring beside the hip's muscles: `parallel` x body mass N m/rad
    pulling toward PARALLEL_REST (rad of hip flexion), which the muscles no longer have to give."""
    w, m = env.me, env.model
    d = mujoco.MjData(m)
    T = stride_period(w, c, f)
    Q, QD, QDD, ps = stride_series(w, c, T, n)
    ji = [w.joint_names.index(j) for j in JOINTS]
    TAU = np.zeros((n, len(w.joint_names)))
    for k in range(n):
        d.qpos[:] = m.qpos0
        d.qvel[:] = 0.0
        d.qacc[:] = 0.0
        held(w, d, ps[k])
        d.qpos[w.qadr] = Q[k]
        d.qvel[w.dadr] = QD[k]
        d.qacc[w.dadr] = QDD[k]
        mujoco.mj_inverse(m, d)
        TAU[k] = d.qfrc_inverse[w.dadr]
    if parallel > 0.0:
        for side in "lr":
            i = w.joint_names.index(f"hip_flex_{side}")
            TAU[:, i] += parallel * w.body.mass * (Q[:, i] - PARALLEL_REST)
    QM, QDM = Q.copy(), QD.copy()
    if tendon > 0.0:
        wk = 2j * np.pi * np.arange(n // 2 + 1) / T
        TAUD = np.fft.irfft(np.fft.rfft(TAU, axis=0) * wk[:, None], n, axis=0)
        for name in TENDON_JOINTS:
            for side in "lr":
                i = w.joint_names.index(f"{name}_{side}")
                kt = float(w.muscles.peak[:, i].mean()) / tendon
                QM[:, i] = Q[:, i] + TAU[:, i] / kt
                QDM[:, i] = QD[:, i] + TAUD[:, i] / kt
    need, cap, iso = (np.zeros((n, len(ji))) for _ in range(3))
    for k in range(n):
        tau = TAU[k, ji]
        c_now, _ = w.muscles.fresh_capacity(QM[k], QDM[k])
        c_iso, _ = w.muscles.fresh_capacity(QM[k], np.zeros_like(QD[k]))
        row = np.where(tau >= 0, 0, 1)
        need[k] = tau
        cap[k] = c_now[row, ji]
        iso[k] = c_iso[row, ji]
    over = (np.abs(need) > cap).mean(axis=0)
    return T, {"over": dict(zip(JOINTS, over.tolist())),
               "peak_w": dict(zip(JOINTS, np.abs(QD[:, ji]).max(axis=0).tolist())),
               "peak_w_muscle": dict(zip(JOINTS, np.abs(QDM[:, ji]).max(axis=0).tolist()))}, (QM[:, ji], QDM[:, ji], need, cap, iso)


def rig(env, c, f, angle_speed, strides=4):
    """The real control chain on the held pelvis; per joint lag (ms), rms error (deg), amplitude
    kept, and share of physics steps where the PD asked past the muscles."""
    w, d, m = env.me, env.data, env.model
    T = stride_period(w, c, f)
    dt, h = env.dt, env.cfg.timestep
    ji = [w.joint_names.index(j) for j in JOINTS]
    tt, fr, p, q = ideal(w, c, 0.0, w.q_nom.copy())
    w.targets_local, w.foot_rot, w.pelvis_pitch = tt.copy(), fr.copy(), p
    w.twist, w.gaze, w.q_des = 0.0, np.zeros(2), q.copy()
    d.qpos[w.qadr] = q
    d.qvel[:] = 0.0
    held(w, d, p)
    mujoco.mj_forward(m, d)
    w.muscles.reset()
    w.gait.jog = 1.0
    w._ctrl_dt = dt
    n = int(round(strides * T / dt)) + 1
    Qa, Qi, SAT, ts = [], [], [], []
    q_id = q.copy()
    for k in range(n):
        t = (k + 1) * dt
        tt, fr, p, q_id = ideal(w, c, t / T, q_id)
        step = tt - w.targets_local
        nn = np.linalg.norm(step, axis=1, keepdims=True)
        lim = ((W.TARGET_SPEED + W.RUN_FOOT_SPEED * W.FEET_MASK) * dt)[:, None]
        w.targets_local = w.targets_local + step * np.minimum(1.0, lim / np.maximum(nn, 1e-9))
        da = angle_speed * dt
        w.foot_rot = w.foot_rot + np.clip(fr - w.foot_rot, -da, da)
        w.pelvis_pitch = float(w.pelvis_pitch + np.clip(p - w.pelvis_pitch, -W.ANGLE_SPEED * dt, W.ANGLE_SPEED * dt))
        w.effort = np.ones(5)
        w.gait.jog = 1.0
        w.begin_step(d)
        sat = np.zeros(len(ji))
        for _ in range(env.cfg.frame_skip):
            held(w, d, w.pelvis_pitch)
            mujoco.mj_forward(m, d)
            qq, qv = d.qpos[w.qadr], d.qvel[w.dadr]
            raw = (w._kp * (w.q_des - qq) - w._kd * qv + (w._kd * w.qd_des if w.qd_des is not None else 0.0)
                   + d.qfrc_bias[w.dadr] + w.tau_ff)
            sat += ((raw > w._tau_hi + 1e-6) | (raw < w._tau_lo - 1e-6))[ji]
            w.actuate(d, h)
            mujoco.mj_step(m, d)
        held(w, d, w.pelvis_pitch)
        mujoco.mj_forward(m, d)
        w.end_step(dt)
        w.muscles.joint_stamina[:] = 1.0          # no fatigue: capacity only
        w.muscles.body_stamina = 1.0
        ts.append(t)
        Qa.append(d.qpos[w.qadr][ji].copy())
        Qi.append(q_id[ji].copy())
        SAT.append(sat / env.cfg.frame_skip)
    ts, Qa, Qi, SAT = map(np.array, (ts, Qa, Qi, SAT))
    keep = ts > T                                   # after the first stride

    def lag(x, y):
        x, y = x - x.mean(), y - y.mean()
        best = (0, -1e18)
        for L in range(max(1, int(T / dt / 2))):
            cc = float(np.dot(x[:len(x) - L], y[L:]))
            if cc > best[1]:
                best = (L, cc)
        return best[0] * dt * 1000.0
    out = {}
    for j, nm in enumerate(JOINTS):
        qi, qa = Qi[keep, j], Qa[keep, j]
        out[nm] = {"lag_ms": lag(qi, qa), "sat": float(SAT[keep, j].mean()),
                   "err_deg": float(np.degrees(np.sqrt(np.mean((qa - qi) ** 2)))),
                   "amp": float(np.ptp(qa) / max(np.ptp(qi), 1e-9))}
    return T, out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--need", action="store_true")
    g.add_argument("--rig", action="store_true")
    g.add_argument("--trace", metavar="CLIP:F")
    ap.add_argument("--body", default="median", help="eval body names, human75, or all")
    ap.add_argument("--variant", default="base", help=",".join(VARIANTS))
    ap.add_argument("--tempos", default=",".join(map(str, TEMPOS)))
    ap.add_argument("--tendon", default="0", help="series-elastic stretch at peak isometric torque, rad (--need, --trace); "
                    "comma-separated to sweep")
    ap.add_argument("--parallel", type=float, default=0.0, help="passive hip spring, N m/rad per kg (--need)")
    ap.add_argument("--out", help="JSON of every row")
    a = ap.parse_args()
    bodies = [b for b, _, _ in roster.eval_bodies(1.0)] if a.body == "all" else a.body.split(",")
    tempos = [float(x) for x in a.tempos.split(",")]
    rows = []
    tendons = [float(x) for x in a.tendon.split(",")]
    for var, ten in [(v, t) for v in a.variant.split(",") for t in tendons]:
        angle = apply_variant(var)
        for body in bodies:
            env = make_env(body)
            w = env.me
            if a.trace:
                name, f = a.trace.split(":")
                c = next(x for x in R.clips() if x["name"] == name)
                T, _, (Q, QD, need, cap, iso) = need_vs_cap(env, c, float(f), tendon=ten)
                print(f"{var} tendon {ten} {body} {name} x{f}: {R.clip_speed(c, w) * float(f):.2f} m/s, stride {T * 1000:.0f} ms (hip_flex_l)")
                print(" frame  muscle angle deg  muscle speed rad/s  need N m  capacity N m  (isometric)")
                for k in range(0, len(Q), 4):
                    flag = "  <- over" if abs(need[k, 0]) > cap[k, 0] else ""
                    print(f"{k:6d} {np.degrees(Q[k, 0]):10.1f} {QD[k, 0]:12.1f} {need[k, 0]:9.0f} {cap[k, 0]:13.0f}  ({iso[k, 0]:5.0f}){flag}")
                continue
            for c in R.clips():
                v0 = R.clip_speed(c, w)
                for f in tempos:
                    row = {"variant": var, "body": body, "mass": w.body.mass, "clip": c["name"], "tempo": f, "v": f * v0}
                    if a.rig:
                        T, o = rig(env, c, f, angle)
                        hip = {k: float(np.mean([o["hip_flex_l"][k], o["hip_flex_r"][k]])) for k in ("lag_ms", "sat", "err_deg", "amp")}
                        row.update(stride_ms=T * 1000, joints=o, hip=hip)
                        print(f"{var:11s} {body:11s} {c['name']:11s} x{f:.1f} {f * v0:4.2f} m/s  stride {T * 1000:4.0f} ms  hip lag "
                              f"{hip['lag_ms']:4.0f} ms, at limit {100 * hip['sat']:3.0f}%, err {hip['err_deg']:4.1f} deg, amp {hip['amp']:.2f}", flush=True)
                    else:
                        T, o, _ = need_vs_cap(env, c, f, tendon=ten, parallel=a.parallel)
                        row.update(stride_ms=T * 1000, tendon=ten, **o)
                        ov = o["over"]
                        print(f"{var:11s} t{ten:<4} {body:11s} {c['name']:11s} x{f:.1f} {f * v0:4.2f} m/s  stride {T * 1000:4.0f} ms  "
                              f"need past capacity: hip {100 * max(ov['hip_flex_l'], ov['hip_flex_r']):3.0f}%  "
                              f"knee {100 * max(ov['knee_l'], ov['knee_r']):3.0f}%  ankle {100 * max(ov['ankle_flex_l'], ov['ankle_flex_r']):3.0f}%", flush=True)
                    rows.append(row)
    if a.out:
        with open(a.out, "w") as fh:
            json.dump(rows, fh, indent=1)


if __name__ == "__main__":
    main()
