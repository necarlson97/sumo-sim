"""Build the backward-walk foot guide from a passed forward walker.

  python scripts/build_walk_guide.py [--model runs/median_walk_forward/best.zip] [--wrestler median]

Records the forward policy at several speeds and averages each foot's position
relative to the hips (gravity-aligned heading frame) per bin of the gait clock.
The guide is built from the *right* foot alone (the forward walker limps: its
left foot barely lifts), the left foot following the same path half a stride
later, mirrored side to side. Then the forward-back axis is flipped about the
foot's mean, which turns "lift behind, swing forward, land ahead" into "lift
ahead, swing back, land behind", and the mean is moved under the hips (the
neutral standing spot) instead of copying the forward walk's lean.

Writes data/walk_guide.json: per phase bin, right foot (x, y, z) in metres
relative to the pelvis for a 1.80 m body, the right foot's swing being the
clock's (0.5, 1) half. Locomotion stages scale it by body height and the stride
by the commanded speed (see Locomotion.guide_*).
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

NB = 24
SPEEDS = (0.2, 0.3, 0.4, 0.5, 0.6)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=os.path.join(ROOT, "runs", "median_walk_forward", "best.zip"))
    ap.add_argument("--wrestler", default="median")
    ap.add_argument("--episodes", type=int, default=8)
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "walk_guide.json"))
    args = ap.parse_args()

    from sumo import roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy

    pol = FrozenPolicy(args.model)
    env = SumoEnv("walk_forward", athletes=[roster.resolve_athlete(args.wrestler)])
    st, w = env.stage, env.me
    st.start_mix = (1.0, 0.0, 0.0)
    samples = [[] for _ in range(NB)]
    vel = []
    for v in SPEEDS:
        st.speed = (v, v)
        for ep in range(args.episodes):
            obs, _ = env.reset(seed=ep)
            rec = []
            while True:
                obs, _, term, trunc, _ = env.step(env.drive(0, pol, obs))
                if env.t > 3.0:           # skip the start-up
                    o, Rh, _ = w.heading(env.data)
                    rec.append((st._phase(env), (env.data.site_xpos[w.site["foot_r"]] - o) @ Rh,
                                (env.data.subtree_linvel[w.b["pelvis"]] @ Rh)[0]))
                if term or trunc:
                    break
            if trunc and not term:        # walks that didn't end in a fall
                for ph, p, vx in rec:
                    samples[int(ph * NB) % NB].append(p)
                    vel.append(vx)
    fwd = np.array([np.mean(s, axis=0) for s in samples])            # (NB, 3) right foot, forward walk
    sd = np.array([np.std(s, axis=0) for s in samples])
    fwd = (np.roll(fwd, 1, 0) + 2 * fwd + np.roll(fwd, -1, 0)) / 4    # light circular smoothing
    k = w.k                                                            # body height / 1.80
    center = w.t_center[3] / k                                         # neutral right-foot spot
    back = fwd / k
    back[:, 0] = center[0] - (back[:, 0] - back[:, 0].mean())          # flip forward-back about the mean
    back[:, 1] = back[:, 1] - back[:, 1].mean() + center[1]
    stance_z = back[:, 2].min()
    back[:, 2] = center[2] + (back[:, 2] - stance_z)                   # sole on the clay at stance
    walked = float(np.mean(vel))
    out = {"bins": NB, "foot_r": np.round(back, 4).tolist(), "speed": round(walked, 3),
           "source": os.path.relpath(args.model, ROOT).replace("\\", "/"),
           "note": "right foot rel. pelvis (heading frame, m, 1.80 m body) per clock bin; "
                   "left = right half a stride later, y mirrored"}
    with open(args.out, "w") as f:
        json.dump(out, f, indent=1)
    print(f"forward walk speed {walked:.2f} m/s; spread per bin (m) x {sd[:, 0].mean():.3f} "
          f"y {sd[:, 1].mean():.3f} z {sd[:, 2].mean():.3f}")
    print(f"guide: x {back[:, 0].min():+.3f}..{back[:, 0].max():+.3f}, lift {back[:, 2].max() - back[:, 2].min():.3f} m"
          f" -> {os.path.relpath(args.out, ROOT)}")


if __name__ == "__main__":
    main()
