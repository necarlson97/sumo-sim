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
    rest = env.athletes[1:]
    out = {}
    for posture in postures:
        env.set_athletes([roster.size_athlete(hz, wz, name=name)] + rest)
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
    a = ap.parse_args()
    if a.build:
        build(a.procs)
    if a.show:
        show()


if __name__ == "__main__":
    main()
