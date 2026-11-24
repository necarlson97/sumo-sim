"""Mocap lab: the gait's targets played kinematically (no physics, "zero-g") on several bodies.

    python scripts/mocap_lab.py [--program ramp|clips|walk] [--bodies median,giant,...] [--out DIR]

For each body, the footstep generator (sumo/gait.py, with its run guide, data/run_guide.json)
is stepped through a speed program exactly as a policy's actions drive it (walk command,
sprint action), but the body is never simulated: every control step the hips are carried at the
asked velocity, the targets are solved by the wrestler's own IK (Wrestler.plan) and the joints set
straight to its answer, the lower sole put on the floor. So what plays is what the generator
asks for, on that body: if the feet slide on the floor, the guide's stride doesn't match the
speed; if a transition jerks, so would the targets a policy is given.

Programs (seconds from the start):
  ramp   stand 0.5; walk forward up to command 1 (~1 s); sprint 0 -> 1 over 4 s (walk -> jog ->
         run); hold 2 s; sprint back to 0 over 2 s; stop.
  clips  each clip's own speed held 3 s in turn (jogging, jog_forward, running): the guide
         unstretched (sx 1), for comparing with the clips themselves.
  walk   the walk alone (sprint 0) at half and full command, for comparison.

Writes one replay per body to runs/mocap_lab/<program>/<body>.json (meta "note": the program),
which res://mocap_lab.tscn plays side by side (it runs this script itself if the folder is empty).
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import mujoco
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from sumo import roster  # noqa: E402
from sumo.config import PopulationConfig  # noqa: E402
from sumo.gait import RunGuide, run_guide  # noqa: E402
from sumo.mathutil import clamp  # noqa: E402
from sumo.replay import export_replay  # noqa: E402
from sumo.wrestler import A_GAIT, A_SPRINT  # noqa: E402
from walk_lab import Walker, tuned_effort  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
POP = PopulationConfig()
DT = 0.02


def program(name: str, w) -> list[tuple[float, float, float]]:
    """(t, forward command, sprint) per control step."""
    out = []
    t = 0.0
    if name == "ramp":
        T = 0.5 + 1.0 + 4.0 + 2.0 + 2.0 + 1.5
        while t < T:
            fwd = float(clamp((t - 0.5) / 1.0, 0.0, 1.0)) if t < 9.5 else 0.0
            if t < 1.5:
                s = 0.0
            elif t < 5.5:
                s = (t - 1.5) / 4.0
            elif t < 7.5:
                s = 1.0
            elif t < 9.5:
                s = 1.0 - (t - 7.5) / 2.0
            else:
                s = 0.0
            out.append((t, fwd, s))
            t += DT
    elif name == "clips":
        g = run_guide()
        H = -float(w.t_center[2, 2]) + w.gait._hip_z(w)
        p = w.gait.p
        walk, run = p.v_fwd * w.k, p.v_run * np.sqrt(w.k)
        for sp in g.speed:
            v = float(sp) * np.sqrt(RunGuide.G * H)
            s = float(clamp((v - walk) / (run - walk), 0.0, 1.0))
            t0 = t
            while t < t0 + 3.0:
                out.append((t, 1.0, s))
                t += DT
    elif name == "walk":
        while t < 6.0:
            out.append((t, 0.0 if t < 0.5 else (0.5 if t < 3.0 else 1.0), 0.0))
            t += DT
    else:
        raise SystemExit(f"unknown program {name!r}")
    return out


def play(label: str, h_m: float, m_kg: float, prog: str, path: str, sets: dict):
    wk = Walker(label, h_m, m_kg, record=True)
    wk.gait.p.update(**sets)
    wk.effort = tuned_effort()
    env, w, d, m = wk.env, wk.w, wk.env.data, wk.env.model
    g = w.gait
    rq, rd = w.root_q, w.root_d
    yaw = 0.0
    xy = np.zeros(2)
    z0 = float(d.qpos[rq + 2])
    env.frames = []
    env.t, env.lead_t = 0.0, 0.0
    env._last_reward, env._last_terms = 0.0, {}
    env._record()
    slides, prev = [], [None, None]
    for t, fwd, s in program(prog, w):
        a = wk.action()
        a[A_GAIT.start] = fwd
        a[A_SPRINT] = g.sprint_action(s)
        # the body moves exactly as asked: the gait reads its velocity from the root
        v = g.velocity(g.cmd, w.k)
        d.qvel[:] = 0.0
        d.qvel[rd:rd + 2] = v
        mujoco.mj_forward(m, d)
        mujoco.mj_subtreeVel(m, d)        # (mj_forward leaves subtree_linvel, which the gait reads)
        env.raw_action = a.copy()
        w.set_action(a, DT, d)            # steps the gait: target_offset etc.
        w.plan(d)                         # the IK: q_des for those targets
        xy = xy + v * DT
        d.qpos[w.qadr] = w.q_des
        c, s_ = np.cos(0.5 * w.pelvis_pitch), np.sin(0.5 * w.pelvis_pitch)
        # the hip sway: the gait moves both feet sideways under the hips; a planted foot stays put
        # when the hips move instead (as they do in the simulation)
        sway = 0.5 * float(w.target_offset[2, 1] + w.target_offset[3, 1])
        d.qpos[rq:rq + 3] = (xy[0], xy[1] - sway, z0)
        d.qpos[rq + 3:rq + 7] = (c, 0.0, s_, 0.0)
        mujoco.mj_kinematics(m, d)
        soles = [float(d.site_xpos[w.site[f]][2]) for f in ("foot_l", "foot_r")]
        d.qpos[rq + 2] = z0 - min(soles)          # the lower sole on the floor
        mujoco.mj_forward(m, d)
        # foot slide: each foot's speed over the floor while its sole is on it (within 1 cm)
        for f in (0, 1):
            pf = d.site_xpos[w.site[("foot_l", "foot_r")[f]]].copy()
            down = pf[2] < 0.01 and not g.info["swing"][f]      # (a swing foot skims the floor as it lifts)
            if down and prev[f] is not None and v[0] > 0.3:
                slides.append(float(np.linalg.norm(pf[:2] - prev[f][:2])) / DT / v[0])
            prev[f] = pf if down else None
        env.t = t + DT
        env._record()
    meta = {"stage": "mocap lab", "wrestler": label, "note": f"{prog}: {label}", "program": prog}
    export_replay(env, env.frames, path, meta=meta)
    rel = np.array(slides or [0.0])
    print(f"{label:12s} -> {path}   stance foot slide / speed: median {np.median(rel):.2f}, 90% {np.quantile(rel, 0.9):.2f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--program", default="ramp", choices=("ramp", "clips", "walk"))
    ap.add_argument("--bodies", default="median,giant,tiny,tall_light,short_heavy")
    ap.add_argument("--out", default="")
    ap.add_argument("--set", nargs="*", default=[], help="gait params, e.g. guide_center=0")
    a = ap.parse_args()
    sets = {k: float(v) for k, v in (kv.split("=") for kv in a.set)}
    out = a.out or os.path.join(ROOT, "runs", "mocap_lab", a.program)
    os.makedirs(out, exist_ok=True)
    want = a.bodies.split(",")
    for i, (name, hz, wz) in enumerate(roster.eval_bodies(1.0)):
        if name not in want:
            continue
        h = roster.z_to_value(hz, POP.height_cm) / 100.0
        m = roster.z_to_value(wz, POP.weight_kg)
        label = f"{name} {h * 100:.0f}cm {m:.0f}kg"
        play(label, h, m, a.program, os.path.join(out, f"{i}_{name}.json"), sets)


if __name__ == "__main__":
    main()
