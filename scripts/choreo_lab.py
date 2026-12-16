"""The choreo lab: the pose follower's choreography (sumo/choreo.py) played by a puppet, for
judging the clips' timing and shapes before (and apart from) any policy.

The puppet follows each pose exactly: every frame the pose is put into the action (its
masked dims; the rest neutral), decoded as Wrestler.set_action does with the gait's posture for
the asked hip height, solved by the wrestler's own IK (Wrestler.plan, run to convergence) and
set straight into the joints. No physics: the pelvis is placed at the asked spot and hip pitch,
turned toward the asked facing (eased, `--turn` rad/s, and walked there at `--walk` m/s, since
the sequence asks a new facing all at once), and lowered until its lower sole rests on the clay; a
clip built from grounded curves (sumo/choreo_curves.py) stands its pelvis on their pelvis track instead.
So balance, momentum and reach are not judged; what a policy makes of it is the stage's
business. The pose's exact targets are the replay's reach ghosts (reach_ghosts.gd;
only the parts the pose sets: the rest are hidden), so a hand past reach shows where it was
sent. Grips only show in the HUD, and so does how far the IK fell short of each
asked hand, foot and head (a pose past the body's reach).

  .venv\\Scripts\\python.exe scripts\\choreo_lab.py --record [--clips shiko,salt,...] [--random 2]
        [--lift 1] [--speed 1] [--wrestler ID | --body median|giant|tiny|pNN] [--out DIR]
        [--mocap data\\choreo_mocap\\shiko_mocap.json,...]   (clips from video: scripts\\mocap_clip.py)
  .venv\\Scripts\\python.exe scripts\\choreo_lab.py --list

writes one replay per clip (and per random sequence) into runs/choreo_lab/ (default) with an
index.json, each replay's meta "choreo" holding the keyframes (t, move, groups, height, goal,
face) and per frame the care mask and grips, for res://choreo_lab.tscn's timeline. The scene
records them itself when the folder has no index.

A clip from video whose info names its footage (mocap_clip.py: info "video") gets that footage
beside the replays, cropped round the person and cut into frames (ffmpeg, `video/<clip>_<view>/`),
and meta "choreo" "video": per view the folder, frame count and rate, the video time at the
clip's start, and where the person stands in the frames (box, the clay line), with the puppet's
own height at the start ("top"), so the scene can stand each view life size behind the puppet.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sumo  # noqa: E402,F401  (full speed on Windows)
import mujoco  # noqa: E402

from sumo import choreo as cg  # noqa: E402
from sumo.env import SumoEnv  # noqa: E402
from sumo.replay import build_replay  # noqa: E402
from sumo.wrestler import rotz, EFFECTORS, A_GAIT, A_TARGETS, A_GRIP, A_HEIGHT, N_ACTIONS, height_of  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "runs", "choreo_lab")
IK_PASSES = 6          # Wrestler.plan calls a frame (each IK_ITERS, warm-started)


def _athlete(args):
    from sumo import roster as R
    if args.wrestler:
        tags = R.load_tags()
        wd = R.load_wrestlers()[args.wrestler]
        return R.athlete(wd, tags), wd.get("shikona", args.wrestler)
    return R.body_named(args.body), args.body


def _sole_bottom(env) -> float:
    """The lowest point of wrestler A's two sole boxes (world z)."""
    m, d, w = env.model, env.data, env.me
    low = np.inf
    for s in ("l", "r"):
        g = m.geom(w.p + f"foot_{s}").id
        R = d.geom_xmat[g].reshape(3, 3)
        h = m.geom_size[g]
        for sx in (-1, 1):
            for sy in (-1, 1):
                for sz in (-1, 1):
                    low = min(low, float((d.geom_xpos[g] + R @ (h * np.array([sx, sy, sz])))[2]))
    return low


def _head_top(env) -> float:
    """The top of wrestler A's head (world z)."""
    m, d, w = env.model, env.data, env.me
    g = m.geom(w.p + "head").id
    return float(d.geom_xpos[g][2] + m.geom_rbound[g])


VIDEO_H = 480          # px, the frames' height as cut
VIDEO_PAD = 0.12       # of the person's box, kept round it


def video_frames(info: dict, out: str, name: str, length: float) -> dict:
    """Cut each view of a clip's footage (info "video") into frames under out/video/ (module
    docstring); {view: meta}. Footage that is missing or can't be cut is left out."""
    import shutil
    import subprocess
    res = {}
    ff = shutil.which("ffmpeg")
    for view, v in (info.get("video") or {}).items():
        if not ff or not os.path.exists(v["path"]):
            print(f"  {name} {view}: no footage ({v['path']}) or no ffmpeg", flush=True)
            continue
        fps, t0 = float(v["fps"]), float(v["t0"])
        n = int(np.ceil(length * fps)) + 1
        box = np.array(v["box"][:n]) if v.get("box") else None
        if box is not None:                    # a fixed crop round everywhere the person goes
            w, h = float(np.median(box[:, 2] - box[:, 0])), float(np.median(box[:, 3] - box[:, 1]))
            x0, y0 = box[:, 0].min() - VIDEO_PAD * w, box[:, 1].min() - VIDEO_PAD * h
            x1, y1 = box[:, 2].max() + VIDEO_PAD * w, box[:, 3].max() + VIDEO_PAD * h
        else:
            x0 = y0 = 0.0
            x1 = y1 = 1e9
        probe = subprocess.run([ff.replace("ffmpeg", "ffprobe") if os.path.exists(ff.replace("ffmpeg", "ffprobe")) else "ffprobe",
                                "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                                "-of", "csv=p=0", v["path"]], capture_output=True, text=True)
        try:
            W, H = (int(x) for x in probe.stdout.strip().split(","))
        except ValueError:
            print(f"  {name} {view}: can't read {v['path']}", flush=True)
            continue
        x0, y0 = int(max(0, x0)) // 2 * 2, int(max(0, y0)) // 2 * 2
        x1, y1 = int(min(W, x1)) // 2 * 2, int(min(H, y1)) // 2 * 2
        sub = f"{name}_{view}"
        folder = os.path.join(out, "video", sub)
        os.makedirs(folder, exist_ok=True)
        for f in os.listdir(folder):
            os.remove(os.path.join(folder, f))
        scale = VIDEO_H / (y1 - y0)
        cmd = [ff, "-v", "error", "-ss", f"{t0:.4f}", "-i", v["path"], "-frames:v", str(n),
               "-vf", f"fps={fps:.6f},crop={x1 - x0}:{y1 - y0}:{x0}:{y0},scale=-2:{VIDEO_H}", "-vsync", "0",
               "-q:v", "3", os.path.join(folder, "%04d.jpg")]
        r = subprocess.run(cmd, capture_output=True, text=True)
        got = len([f for f in os.listdir(folder) if f.endswith(".jpg")])
        if r.returncode != 0 or got == 0:
            print(f"  {name} {view}: ffmpeg failed: {r.stderr.strip()[:300]}", flush=True)
            continue
        meta = {"dir": f"video/{sub}", "frames": got, "fps": fps, "size": [round((x1 - x0) * scale), VIDEO_H]}
        if box is not None:                    # the person in the cut frames' pixels
            b = (box - [x0, y0, x0, y0]) * scale
            meta["box0"] = np.round(b[0], 1).tolist()                       # at the clip's start
            meta["clay"] = round(float(np.percentile(b[:, 3], 90)), 1)      # (the feet's line: the box's bottom)
            meta["cx"] = round(float(np.median(0.5 * (b[:, 0] + b[:, 2]))), 1)
        res[view] = meta
        print(f"  {name} {view}: {got} frames", flush=True)
    return res


def _wrap(a: float) -> float:
    return float((a + np.pi) % (2 * np.pi) - np.pi)


def puppet(env, seq: cg.Sequence, turn: float, walk: float, all_groups: bool = True) -> tuple[list, dict]:
    """Play `seq` on env's wrestler A as a puppet (module docstring): (frames, meta "choreo").
    A clip from video (TrackSequence) carries every group's values, cared for or not: with
    `all_groups` the puppet takes them all (the clip's own stance on its planted feet, which go
    with its pelvis roll and pitch), not the gait's for the groups the mask leaves free."""
    dense = all_groups and isinstance(seq, cg.TrackSequence)
    st, w, m, d = env.stage, env.me, env.model, env.data
    st.seq, st.max_time = seq, float(seq.length)
    st.o, st.yaw0 = np.zeros(2), 0.0                     # at the centre, facing +x (the lab's camera knows where)
    if getattr(seq, "places", None) is not None:         # a clip that travels: its path centred on the ring
        st.o = -0.5 * (seq.places[:, :2].min(axis=0) + seq.places[:, :2].max(axis=0))
    st.cmd_world = {"goal": st.o.copy(), "face_yaw": 0.0}   # (reset's, at its random spot: moved with it)
    track = None                                         # grounded curves' pelvis (choreo_curves.build): stood on it
    if isinstance(seq, cg.TrackSequence) and seq.info.get("pelvis"):
        track = np.asarray(seq.info["pelvis"], dtype=float)
        track[:, 3] = np.unwrap(track[:, 3])
    dt = env.dt
    r = w.root_q
    pos = np.array(st.o, dtype=float)
    yaw = float(st.yaw0)
    frames, masks, grips, heights, short, reach = [], [], [], [], [], []
    n = int(round(seq.length / dt)) + 1
    for k in range(n):
        t = k * dt
        env.t = t
        st._update_commands(env)
        w.height_base = st.h_now
        v, mask = seq.pose(t)
        a = np.zeros(N_ACTIONS)
        for g, on in zip(cg.GROUP_NAMES, mask):
            if on or (dense and g.startswith("foot")):
                cols = cg.GROUPS[g]
                a[cg.POSE_DIMS[cols]] = v[cols]
        a[A_HEIGHT] = 0.0                                  # the asked height itself (height_base)
        if k > 0:                                          # the gait's posture for that height (target_offset, ...)
            w.gait.step(w, d, dt, np.append(a[A_GAIT], height_of(0.0, st.h_now)))
        w.set_action(a)                                    # no dt: the targets exactly, unfiltered
        # the pose's own targets for the ghosts: set_action's decode without its reach clamp
        tt = a[A_TARGETS].reshape(5, 3)
        off = np.where(tt >= 0, tt * w.t_pos, tt * w.t_neg)
        off[:, 1] *= w.mirror_y
        exact = w.t_center + off + w.target_offset
        for _ in range(IK_PASSES):
            w.plan(d)
        # where the pelvis stands and faces: eased toward the asked spot and facing; a clip that
        # travels (TrackSequence.places) is put on its own path
        goal = np.asarray(st.cmd_world["goal"], dtype=float)
        if track is not None:
            x = min(t * seq.rate, len(track) - 1.0)
            i0 = int(x)
            i1 = min(i0 + 1, len(track) - 1)
            pt = track[i0] + (x - i0) * (track[i1] - track[i0])
            pos, yaw = np.asarray(st.o, dtype=float) + pt[:2], float(pt[3])
        elif getattr(seq, "places", None) is not None:
            pos, yaw = goal.copy(), float(st.cmd_world["face_yaw"])
        else:
            step = goal - pos
            dist = float(np.linalg.norm(step))
            if dist > 1e-9:
                pos = pos + step * min(1.0, walk * dt / dist)
            dy = _wrap(float(st.cmd_world["face_yaw"]) - yaw)
            yaw += float(np.clip(dy, -turn * dt, turn * dt)) if k > 0 else 0.0
            if k == 0:
                yaw = float(st.cmd_world["face_yaw"])
        qy = np.array([np.cos(yaw / 2), 0.0, 0.0, np.sin(yaw / 2)])
        h, g = 0.5 * w.pelvis_pitch, 0.5 * w.pelvis_roll        # (as plan(): rotx(roll) @ roty(pitch))
        qp = np.array([np.cos(g) * np.cos(h), np.sin(g) * np.cos(h), np.cos(g) * np.sin(h), np.sin(g) * np.sin(h)])
        q = np.zeros(4)
        mujoco.mju_mulQuat(q, qy, qp)
        d.qpos[w.qadr] = w.q_des
        d.qpos[r:r + 2] = pos
        d.qpos[r + 2] = 2.0
        d.qpos[r + 3:r + 7] = q
        d.qvel[:] = 0.0
        mujoco.mj_kinematics(m, d)
        d.qpos[r + 2] = float(pt[2]) if track is not None else 2.0 - _sole_bottom(env)   # the track's, else lower sole on the clay
        mujoco.mj_forward(m, d)
        # the frame the IK placed the limbs in (Wrestler.plan: the pelvis's own yaw, its roll and pitch under
        # it), for the ghosts and the misses below; Wrestler.heading reads its yaw off the pelvis's forward
        # axis, which roll and pitch together turn (23 deg in a shiko's leg lift)
        w.heading = (lambda dd, _y=yaw: (dd.xpos[w.b["pelvis"]].copy(), rotz(_y), _y))
        frames.append(np.concatenate([[t], d.xpos[1:].ravel(), d.xquat[1:].ravel()]))
        if k == 0:
            top0 = _head_top(env)
        # the reach ghosts (replay "reach", reach_ghosts.gd) at the pose's exact targets: effort 1
        # on the parts the pose sets, -1 (not drawn) on the rest
        w.targets_cmd = exact
        at, quats = w.reach_ghosts(d)
        reach.append(np.concatenate([at.ravel(), quats.ravel(), [1.0 if mask[gi] else -1.0 for gi in range(5)]]))
        masks.append([int(x) for x in mask])
        grips.append([round(float(0.5 * (a[A_GRIP.start + i] + 1.0)) if mask[cg.GROUP_NAMES.index(f"grip_{s}")] else -1, 2)
                      for i, s in enumerate(("l", "r"))])
        heights.append(round(float(st.h_now), 3))
        # how far the IK fell short of each asked effector (cm; -1: not asked): the pose past reach
        miss = np.linalg.norm(w.targets_world(d) - d.site_xpos[[w.site[e] for e in EFFECTORS]], axis=1)
        miss[:2] += w.overreach                            # (the hands' targets past reach, clamped in by set_action)
        short.append([round(100 * float(x), 1) if mask[gi] else -1 for x, gi in zip(miss, (0, 1, 2, 3, 4))])
    del w.heading                                          # (back to the class's)
    keys = [{"t": round(key.t, 3), "move": round(key.move, 3), "groups": sorted(key.pose),
             "height": key.height, "goal": None if key.goal is None else list(key.goal),
             "face": None if key.face is None else round(float(key.face), 3)} for key in seq.keys]
    meta = {"name": seq.name, "length": round(float(seq.length), 3), "keys": keys,
            "groups": list(cg.GROUP_NAMES), "mask": masks, "grip": grips, "height": heights,
            "short": short, "effectors": list(EFFECTORS), "top": round(top0, 3)}
    env.reach_log = [reach] + [[np.concatenate([np.zeros(27), -np.ones(5)])] * len(reach)
                               for _ in env.wrestlers[1:]]
    return frames, meta


def record(args):
    ath, who = _athlete(args)
    os.makedirs(args.out, exist_ok=True)
    env = SumoEnv("choreo", athletes=[ath])
    rng = np.random.default_rng(args.seed)
    seqs = []
    for name in (args.clips.split(",") if args.clips else list(cg.CLIPS)):
        seqs.append(cg.clip(name, args.lift, args.speed, first=args.first))
    for path in filter(None, args.mocap.split(",")):
        seqs.append(cg.TrackSequence.load(path))          # (lift / speed don't apply: the clip as captured)
    for i in range(args.random if args.random is not None else (0 if args.mocap else 2)):
        s = cg.random_sequence(rng, 1.0, args.lift, args.speed, 10.0)
        s.name = f"random_{i + 1}"
        seqs.append(s)
    index = []
    for seq in seqs:
        env.reset(seed=args.seed)
        frames, meta = puppet(env, seq, args.turn, args.walk)
        note = f"{seq.name} · puppet · lift {args.lift:g} speed {args.speed:g} · {who}"
        if isinstance(seq, cg.TrackSequence) and seq.info.get("video"):
            meta["video"] = video_frames(seq.info, args.out, seq.name, float(seq.length))
        if isinstance(seq, cg.TrackSequence) and seq.info.get("keys"):     # a clip built from curves: its keys
            meta["curve_keys"] = seq.info["keys"]
        data = build_replay(env, frames, {"note": note, "choreo": meta, "choreo_lab": True})
        data["result"] = None
        data.pop("target", None)                           # (the stage's goal marks: the puppet is placed, not steered)
        fn = f"{seq.name}.json"
        with open(os.path.join(args.out, fn), "w") as f:
            json.dump(data, f, separators=(",", ":"), default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o))
        index.append({"file": fn, "name": seq.name, "length": meta["length"], "keys": len(meta["keys"])})
        print(f"{seq.name:14s} {meta['length']:5.1f} s  {len(meta['keys'])} keys", flush=True)
    with open(os.path.join(args.out, "index.json"), "w") as f:
        json.dump({"type": "choreo_lab", "who": who, "lift": args.lift, "speed": args.speed, "clips": index}, f, indent=1)
    print(f"wrote {len(index)} to {args.out}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--record", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--clips", default="", help="comma-separated (default: every clip)")
    ap.add_argument("--random", type=int, default=None, help="random sequences to add (default 2, none with --mocap)")
    ap.add_argument("--first", default="l", choices=["l", "r"], help="the side a clip starts with")
    ap.add_argument("--lift", type=float, default=1.0)
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--wrestler", default="")
    ap.add_argument("--body", default="median")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--turn", type=float, default=2.5, help="rad/s the puppet turns to a new facing")
    ap.add_argument("--walk", type=float, default=0.6, help="m/s it walks to a new spot")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--mocap", default="", help="comma-separated TrackSequence JSONs (scripts/mocap_clip.py)")
    args = ap.parse_args()
    if args.list:
        for n, (_, t) in cg.CLIPS.items():
            print(f"{n:12s} ({t}) {cg.clip(n, args.lift, args.speed, 'l').length:.1f} s")
        return
    if args.record:
        record(args)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
