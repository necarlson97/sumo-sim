"""A clip's editable curves (sumo/choreo_curves.py; docs/ceremonies.md "Curves to edit a clip").

  .venv\\Scripts\\python.exe scripts\\choreo_curves.py NAME                 # its keys and fit, per group
  .venv\\Scripts\\python.exe scripts\\choreo_curves.py NAME --build [--check] [--body median | --wrestler ID]

NAME is a clip in data/choreo_mocap (mocap_clip.py writes `<NAME>.curves.json` beside it). `--build`
turns the curves back into a clip, `<NAME>_keys.json` (the choreo lab lists it beside the dense one,
the keys ticked on its timeline); `--check` plays both on the lab's puppet and prints how far the
keyed clip's hands, feet and head land from the dense one's (cm, median / 95th percentile / most).
Edit the curves file by hand (a key: [t, [value per channel], [slope per channel, per second]]; points
in metres in the heading frame from the pelvis, x forward, y left, z up; angles in radians), set
`"edited": true` so a new mocap_clip.py run leaves it, and build again.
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
from sumo import choreo_curves as cc  # noqa: E402
from sumo.env import SumoEnv  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDER = os.path.join(ROOT, "data", "choreo_mocap")


def _lab():
    from importlib import util
    spec = util.spec_from_file_location("choreo_lab", os.path.join(ROOT, "scripts", "choreo_lab.py"))
    lab = util.module_from_spec(spec)
    spec.loader.exec_module(lab)
    return lab


def _env(args):
    from sumo import roster as R
    if args.wrestler:
        wd = R.load_wrestlers()[args.wrestler]
        return SumoEnv("choreo", athletes=[R.athlete(wd, R.load_tags())])
    return SumoEnv("choreo", athletes=[R.body_named(args.body)])


def report(curves: dict):
    n, rate = curves["frames"], curves["rate"]
    total = 0
    print(f"{curves['name']}: {n} frames at {rate:g} Hz ({(n - 1) / rate:.2f} s){'  (edited)' if curves.get('edited') else ''}")
    for g, c in curves["groups"].items():
        k = len(c["keys"])
        total += k
        fit = curves.get("fit", {}).get(g, {})
        print(f"  {g:7s} {k:3d} keys  ({', '.join(c['channels'])})  worst {fit.get('worst', '?')} x tolerance"
              f"  at {', '.join(f'{x[0]:.2f}' for x in c['keys'][:12])}{' ...' if k > 12 else ''}")
    print(f"  {total} keys in all; tolerance {curves['tol']}")


def sites(env, seq, lab):
    """The puppet's hands, feet and head (n, 5, 3) playing seq, from the pelvis's ground point."""
    m, w = env.model, env.me
    env.reset(seed=0)
    frames, _ = lab.puppet(env, seq, 2.5, 0.6)
    nb = m.nbody - 1
    out = []
    for fr in frames:
        xpos = np.asarray(fr[1:1 + 3 * nb]).reshape(nb, 3)
        xquat = np.asarray(fr[1 + 3 * nb:1 + 7 * nb]).reshape(nb, 4)
        row = []
        for e in ("hand_l", "hand_r", "foot_l", "foot_r", "head"):
            sid = w.site[e]
            bid = m.site_bodyid[sid]
            R = np.zeros(9)
            mujoco.mju_quat2Mat(R, xquat[bid - 1])
            row.append(xpos[bid - 1] + R.reshape(3, 3) @ m.site_pos[sid])
        out.append(np.array(row))
    return np.array(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name")
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--body", default="median")
    ap.add_argument("--wrestler", default="")
    ap.add_argument("--folder", default=FOLDER)
    args = ap.parse_args()
    curves = cc.load(cc.curves_path(args.name, args.folder))
    report(curves)
    if not args.build:
        return
    env = _env(args)
    seq = cc.build(env, curves)
    path = os.path.join(args.folder, seq.name + ".json")
    seq.save(path)
    print(f"wrote {path}")
    if args.check and curves.get("frame") == "ground":
        # grounded: the puppet stands its pelvis on the curves' track, so each part is judged against its
        # own target on the ground (what it misses is past reach, or the IK)
        lab = _lab()
        b = sites(env, seq, lab)
        t = np.minimum(np.arange(len(b)) * env.dt, (len(seq.vals) - 1) / seq.rate)
        print("the keyed clip on the puppet against its ground targets (cm: median / p95 / most):")
        for i, e in enumerate(cc.POINTS):
            g = cc.evaluate(curves["groups"][e]["keys"], t)[:, :3]
            err = np.linalg.norm(b[:, i] - g, axis=1) * 100
            print(f"  {e:7s} {np.median(err):5.1f} {np.percentile(err, 95):5.1f} {err.max():5.1f}")
    elif args.check:
        lab = _lab()
        dense = cg.TrackSequence.load(os.path.join(args.folder, args.name + ".json"))
        a, b = sites(env, dense, lab), sites(env, seq, lab)
        k = min(len(a), len(b))
        err = np.linalg.norm(a[:k] - b[:k], axis=2) * 100
        print("the keyed clip on the puppet against the dense one (cm: median / p95 / most):")
        for i, e in enumerate(("hand_l", "hand_r", "foot_l", "foot_r", "head")):
            print(f"  {e:7s} {np.median(err[:, i]):5.1f} {np.percentile(err[:, i], 95):5.1f} {err[:, i].max():5.1f}")


if __name__ == "__main__":
    main()
