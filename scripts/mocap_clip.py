"""Choreo clips from motion capture (sumo/choreo_mocap.py; docs/ceremonies.md "Clips from video").

  .venv\\Scripts\\python.exe scripts\\mocap_clip.py FILE.bvh|FILE.json [--name shiko_mocap] [--start S --end S]
        [--map point=joint,...] [--smooth 0.04] [--feet lifted|always] [--groups hand_l,hand_r,foot_l,foot_r,head,trunk]
        [--body median | --wrestler ID] [--mirror] [--out data\\choreo_mocap] [--side SIDE.bvh [--lag auto|N]]
        [--video FRONT.mp4] [--side-video SIDE.mp4] [--travel] [--no-hands-on] [--no-curves]
  .venv\\Scripts\\python.exe scripts\\mocap_clip.py FILE --bones          # the file's joints and the points found
  .venv\\Scripts\\python.exe scripts\\mocap_clip.py --synth OUT.bvh [--clip shiko] [--body giant] [--yup]

FILE is a BVH (RGB MoCap's "Generic" export, or any) or scripts/mocap_dump.gd's JSON of an FBX
(`--all` keeps every bone). Writes data/choreo_mocap/<name>.json and prints what the retarget
asked past the action's range on this body; then watch it beside the authored clips:

  .venv\\Scripts\\python.exe scripts\\choreo_lab.py --record --clips shiko --mocap data\\choreo_mocap\\shiko_mocap.json

Hand targets that land inside this body (a hand on a knee, in a thicker thigh than the person
filmed) are put on its surface (`choreo_mocap.hands_on_body`, played on the choreo lab's puppet;
the report's "hands_on_body"); `--no-hands-on` leaves them.

It also writes `<name>.curves.json`: the clip as a few keys per point to edit by hand
(sumo/choreo_curves.py; scripts/choreo_curves.py builds the clip back from it); an edited one
(`"edited": true`) is left alone and the fresh fit goes to `<name>.curves_mocap.json`.

`--side` merges a second, side-on fit of the same take (choreo_mocap.fuse): a fit is unsure
along its camera's axis, so forward comes from the side view, sideways and up from FILE (front on).

The footage each fit came from goes into the clip's info "video" (front, side: path, the fit's
frame rate, the video time at the clip's start, and the person's box from RGB MoCap's tracking),
for the choreo lab's video panels: `--video` / `--side-video` name it, else it is found beside the
BVH (`<prefix>*_<view>.mp4` for `<prefix>_<view>.bvh`, or the RGB MoCap project whose input it is).

`--synth` writes a BVH of an authored clip played by the choreo lab's puppet (every joint with
position and rotation channels, Mixamo names, metres; `--yup` turns it y up), to test this path
without footage: converting it back on the same body should land the effectors within a few cm
(`--check` does that and prints the per-effector error).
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
from sumo import choreo_mocap as cm  # noqa: E402
from sumo.env import SumoEnv  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "choreo_mocap")


def _video(bvh: str, given: str, view: str, fps: float, t0: float) -> dict | None:
    """The footage a fit came from (module docstring), or None: {path, view, fps, t0, box}, box the
    person's in pixels (RGB MoCap's tracking.npz: per frame x0, y0, x1, y1, from the clip's start)."""
    import glob
    path = given
    folder = os.path.dirname(os.path.abspath(bvh))
    if not path:
        stem = os.path.splitext(os.path.basename(bvh))[0]
        for v in ("front", "side"):
            if stem.endswith("_" + v):
                hits = [h for h in glob.glob(os.path.join(folder, stem[:-len(v) - 1] + f"*_{v}.mp4"))
                        if "preview" not in os.path.basename(h)]
                if len(hits) == 1:
                    path = hits[0]
    box = None
    for pj in glob.glob(os.path.join(folder, "*", "project.json")):     # RGB MoCap's projects
        try:
            with open(pj) as fh:
                src = json.load(fh)["source"]["path"]
        except (OSError, KeyError, ValueError):
            continue
        if path and os.path.normcase(os.path.abspath(src)) != os.path.normcase(os.path.abspath(path)):
            continue
        if not path:
            continue
        tr = os.path.join(os.path.dirname(pj), "gvhmr", "tracking.npz")
        if os.path.exists(tr):
            box = np.load(tr)["boxes"][int(round(t0 * fps)):].round(1).tolist()
    if not path or not os.path.exists(path):
        return None
    return {"path": os.path.abspath(path), "view": view, "fps": fps, "t0": round(t0, 4), "box": box}


def _env(args):
    from sumo import roster as R
    if getattr(args, "wrestler", ""):
        wd = R.load_wrestlers()[args.wrestler]
        return SumoEnv("choreo", athletes=[R.athlete(wd, R.load_tags())])
    return SumoEnv("choreo", athletes=[R.body_named(args.body)])


def _points(path, overrides, anim=None):
    J, ftime = cm.read_any(path, anim)
    names = cm.find_points(J, overrides)
    P = {}
    for p, j in names.items():
        P[p] = 0.5 * (J[names["hip_l"]] + J[names["hip_r"]]) if j is None else J[j]
    return cm.to_zup(P), ftime, names, J


# ---------------------------------------------------------------------- synthetic BVH
# (name, parent, body or ("site", name) / ("toe", side))
SYNTH = [("Hips", None, "pelvis"), ("Spine", "Hips", "abdomen"), ("Spine1", "Spine", "chest"),
         ("Neck", "Spine1", "head"), ("Head", "Neck", ("site", "head")),
         ("LeftArm", "Spine1", "upper_arm_l"), ("LeftForeArm", "LeftArm", "forearm_l"), ("LeftHand", "LeftForeArm", ("site", "hand_l")),
         ("RightArm", "Spine1", "upper_arm_r"), ("RightForeArm", "RightArm", "forearm_r"), ("RightHand", "RightForeArm", ("site", "hand_r")),
         ("LeftUpLeg", "Hips", "thigh_l"), ("LeftLeg", "LeftUpLeg", "shin_l"), ("LeftFoot", "LeftLeg", "foot_l"), ("LeftToeBase", "LeftFoot", ("toe", "l")),
         ("RightUpLeg", "Hips", "thigh_r"), ("RightLeg", "RightUpLeg", "shin_r"), ("RightFoot", "RightLeg", "foot_r"), ("RightToeBase", "RightFoot", ("toe", "r"))]


def _zxy(R):
    """Angles (deg) a, b, c with R = Rz(a) Rx(b) Ry(c)."""
    b = np.arcsin(np.clip(R[2, 1], -1, 1))
    a = np.arctan2(-R[0, 1], R[1, 1])
    c = np.arctan2(-R[2, 0], R[2, 2])
    return np.degrees([a, b, c])


def synth(args):
    from importlib import util
    spec = util.spec_from_file_location("choreo_lab", os.path.join(ROOT, "scripts", "choreo_lab.py"))
    lab = util.module_from_spec(spec)
    spec.loader.exec_module(lab)
    env = _env(args)
    m, w = env.model, env.me
    env.reset(seed=0)
    seq = cg.clip(args.clip, 1.0, 1.0, first="l")
    frames, _ = lab.puppet(env, seq, 2.5, 0.6)
    M = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], dtype=float) if args.yup else np.eye(3)   # (z up -> y up)
    rows = []
    for fr in frames:
        nb = m.nbody - 1
        xpos = np.asarray(fr[1:1 + 3 * nb]).reshape(nb, 3)
        xquat = np.asarray(fr[1 + 3 * nb:1 + 7 * nb]).reshape(nb, 4)
        G = {}
        for name, par, src in SYNTH:
            if isinstance(src, str):
                bid = m.body(w.p + src).id
                R = np.zeros(9)
                mujoco.mju_quat2Mat(R, xquat[bid - 1])
                G[name] = (R.reshape(3, 3), xpos[bid - 1])
            else:
                Rp, pp = G[par]
                if src[0] == "site":
                    sid = w.site[src[1]]
                    G[name] = (Rp, pp + Rp @ m.site_pos[sid])
                else:
                    g = m.geom(w.p + f"foot_{src[1]}").id
                    h = m.geom_size[g]
                    G[name] = (Rp, pp + Rp @ (m.geom_pos[g] + np.array([h[0], 0.0, -h[2]])))
        row = []
        for name, par, _ in SYNTH:
            R, p = G[name]
            R, p = M @ R @ M.T, M @ p
            if par is None:
                Rl, pl = R, p
            else:
                Rp, pp = G[par]
                Rp, pp = M @ Rp @ M.T, M @ pp
                Rl, pl = Rp.T @ R, Rp.T @ (p - pp)
            row += list(pl) + list(_zxy(Rl))
        rows.append(row)
    lines = ["HIERARCHY"]
    depth = {}

    def kids(par):
        return [s for s in SYNTH if s[1] == par]

    def emit(node, ind):
        name, par, _ = node
        lines.append("  " * ind + ("ROOT " if par is None else "JOINT ") + name)
        lines.append("  " * ind + "{")
        lines.append("  " * (ind + 1) + "OFFSET 0 0 0")
        lines.append("  " * (ind + 1) + "CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation")
        for k in kids(name):
            emit(k, ind + 1)
        lines.append("  " * ind + "}")
    emit(SYNTH[0], 0)
    lines += ["MOTION", f"Frames: {len(rows)}", f"Frame Time: {env.dt:.6f}"]
    lines += [" ".join(f"{x:.5f}" for x in r) for r in rows]
    with open(args.synth, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"wrote {args.synth}: {len(rows)} frames of {args.clip} on {args.body}{' (y up)' if args.yup else ''}")
    del depth


# ---------------------------------------------------------------------- convert
def convert(args):
    overrides = dict(kv.split("=", 1) for kv in args.map.split(",")) if args.map else None
    P, ftime, names, J = _points(args.file, overrides, args.anim or None)
    fused = None
    if args.side:                                  # a second fit of the same take, side on: merged
        S, ftime_s, _, _ = _points(args.side, overrides, args.anim or None)
        assert abs(ftime_s - ftime) < 1e-6, "the two fits' frame times differ"
        P, fused = cm.fuse(P, S, None if args.lag == "auto" else int(args.lag))
        print("merged views:", fused)
    if args.bones:
        print("joints:", ", ".join(sorted(J)))
        print("points:", json.dumps(names, indent=1))
        return
    env = _env(args)
    name = args.name or os.path.splitext(os.path.basename(args.file))[0]
    seq, rep = cm.retarget(P, ftime, env, args.smooth, args.feet, tuple(args.groups.split(",")),
                           args.start, args.end if args.end > 0 else None, name, args.travel)
    if args.mirror:
        seq = seq.mirrored()
        seq.name = name
    if fused:
        rep["views"] = fused
    if not args.no_hands_on:                       # hand targets inside the body put on it (up to two passes)
        lab = _lab()
        pose = lambda e, s: lab.puppet(e, s, 2.5, 0.6)       # noqa: E731
        found = cm.hands_on_body(env, seq, pose)
        if max(v["deepest_cm"] for v in found.values()) > 0:
            cm.hands_on_body(env, seq, pose)
        left = cm.hands_on_body(env, seq, pose, apply=False)
        rep["hands_on_body"] = {h: {"inside_share": v["inside_share"], "p90_cm": v["p90_cm"], "deepest_cm": v["deepest_cm"],
                                    "moved_cm": v["moved_cm"], "after_p90_cm": left[h]["p90_cm"],
                                    "after_deepest_cm": left[h]["deepest_cm"]} for h, v in found.items()}
    lag = fused["lag"] if fused else 0
    video = {}
    # FILE's footage is the front view, unless it is a lone side-on fit (`<prefix>_side.bvh`, no --side)
    lone_side = not args.side and os.path.splitext(os.path.basename(args.file))[0].lower().endswith("_side")
    for view, bvh, given, skip in (("side" if lone_side else "front", args.file, args.video, max(0, -lag)),
                                   ("side", args.side, args.side_video, max(0, lag))):
        v = _video(bvh, given, view, 1.0 / ftime, args.start + skip * ftime) if bvh else None
        if v:
            video[view] = v
    seq.info = {"source": os.path.abspath(args.file), "side": os.path.abspath(args.side) if args.side else None,
                "points": names, "body": args.wrestler or args.body,
                "smooth": args.smooth, "feet": args.feet, "report": rep, "video": video}
    os.makedirs(args.out, exist_ok=True)
    path = os.path.join(args.out, name + ".json")
    seq.save(path)
    print(json.dumps(rep, indent=1))
    print(f"wrote {path}")
    if not args.no_curves and getattr(seq, "raw", None) is None:
        print("no curves file: the layer isn't mirrored (--mirror)")
    elif not args.no_curves:                       # the curves to edit it by (sumo/choreo_curves.py)
        from sumo import choreo_curves as cc
        curves = cc.from_clip(seq, seq.raw)
        cpath = cc.save(curves, args.out)
        print(f"wrote {cpath}: " + ", ".join(f"{g} {r['keys']}" for g, r in curves["fit"].items()) + " keys"
              + ("" if cpath.endswith(".curves.json") else "  (the edited curves file left as it is)"))
    if args.check:
        check(args, env, seq)


def _lab():
    """scripts/choreo_lab.py as a module (its puppet)."""
    from importlib import util
    spec = util.spec_from_file_location("choreo_lab", os.path.join(ROOT, "scripts", "choreo_lab.py"))
    lab = util.module_from_spec(spec)
    spec.loader.exec_module(lab)
    return lab


def check(args, env, seq):
    """The round trip on a --synth file: the puppet's effectors playing the converted clip
    against the source clip's, per effector (cm, median / 95th percentile)."""
    from importlib import util
    spec = util.spec_from_file_location("choreo_lab", os.path.join(ROOT, "scripts", "choreo_lab.py"))
    lab = util.module_from_spec(spec)
    spec.loader.exec_module(lab)
    w, m = env.me, env.model
    out = []
    for s in (cg.clip(args.clip, 1.0, 1.0, first="l"), seq):
        env.reset(seed=0)
        lab.puppet(env, s, 2.5, 0.6)
        env.reset(seed=0)
        frames, _ = lab.puppet(env, s, 2.5, 0.6)
        sites = []
        for fr in frames:
            nb = m.nbody - 1
            xpos = np.asarray(fr[1:1 + 3 * nb]).reshape(nb, 3)
            xquat = np.asarray(fr[1 + 3 * nb:1 + 7 * nb]).reshape(nb, 4)
            row = []
            for e in ("hand_l", "hand_r", "foot_l", "foot_r", "head"):
                sid = w.site[e]
                bid = m.site_bodyid[sid]
                R = np.zeros(9)
                mujoco.mju_quat2Mat(R, xquat[bid - 1])
                row.append(xpos[bid - 1] + R.reshape(3, 3) @ m.site_pos[sid])
            pel = xpos[w.b["pelvis"] - 1]
            sites.append(np.array(row) - np.array([pel[0], pel[1], 0.0]))
        out.append(np.array(sites))
    n = min(len(out[0]), len(out[1]))
    err = np.linalg.norm(out[0][:n] - out[1][:n], axis=2) * 100
    for k, e in enumerate(("hand_l", "hand_r", "foot_l", "foot_r", "head")):
        print(f"{e:7s} median {np.median(err[:, k]):5.1f} cm   p95 {np.percentile(err[:, k], 95):5.1f} cm   max {err[:, k].max():5.1f} cm")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", nargs="?")
    ap.add_argument("--name", default="")
    ap.add_argument("--side", default="", help="a side-on fit of the same take: forward from it, the rest from FILE")
    ap.add_argument("--lag", default="auto", help="(--side) frames the side fit runs behind FILE's; auto: by the hips")
    ap.add_argument("--video", default="", help="the footage FILE was fitted on (default: found beside it)")
    ap.add_argument("--side-video", default="", help="the footage --side was fitted on (default: found beside it)")
    ap.add_argument("--anim", default="", help="(dump JSON) which animation; default the longest")
    ap.add_argument("--map", default="", help="point=joint,... for names the aliases miss")
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--end", type=float, default=0.0)
    ap.add_argument("--smooth", type=float, default=0.04, help="s, Gaussian sigma (0 off)")
    ap.add_argument("--feet", default="lifted", choices=["lifted", "always"])
    ap.add_argument("--groups", default="hand_l,hand_r,foot_l,foot_r,head,trunk")
    ap.add_argument("--body", default="median")
    ap.add_argument("--wrestler", default="")
    ap.add_argument("--mirror", action="store_true", help="left / right swapped")
    ap.add_argument("--no-curves", action="store_true", help="no <name>.curves.json (sumo/choreo_curves.py)")
    ap.add_argument("--no-hands-on", action="store_true",
                    help="leave hand targets inside the body where the fit put them (choreo_mocap.hands_on_body)")
    ap.add_argument("--travel", action="store_true",
                    help="keep the clip's own path and turning (TrackSequence.places), not its spot")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--bones", action="store_true")
    ap.add_argument("--synth", default="", help="write a BVH of --clip played by the puppet here")
    ap.add_argument("--clip", default="shiko")
    ap.add_argument("--yup", action="store_true")
    ap.add_argument("--check", action="store_true", help="(a --synth file) the round trip's error")
    args = ap.parse_args()
    if args.synth:
        synth(args)
    elif args.file:
        convert(args)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
