"""Print each joint's torque capacity across its range (the leverage curves),
plus how fast-shortening and fatigue reduce it. Sanity-check for config.py."""
from __future__ import annotations

import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sumo.body import joint_list  # noqa: E402
from sumo.config import BodyConfig, StaminaConfig  # noqa: E402
from sumo.muscles import MuscleModel  # noqa: E402

jl = joint_list()
mus = MuscleModel(jl, BodyConfig(), StaminaConfig())
print(f"{'joint':16s} {'dir':>4s}  " + "  ".join(f"{f:>5.0%}" for f in np.linspace(0, 1, 6)) + "   (of range)  N*m")
for i, (name, spec, _) in enumerate(jl):
    if name.endswith("_r"):
        continue
    qs = np.linspace(*spec.range, 6)
    for g, label in ((0, "+"), (1, "-")):
        caps = []
        for q in qs:
            qv = np.zeros(len(jl))
            qv[i] = q
            caps.append(mus.fresh_capacity(qv, np.zeros(len(jl)))[0][g, i])
        print(f"{name:16s} {label:>4s}  " + "  ".join(f"{c:5.0f}" for c in caps))

i = [n for n, _, _ in jl].index("elbow_l")
print("\nelbow flexion at 90 deg vs shortening speed (rad/s):")
for v in (0, 2, 5, 10, 15, -5):
    qd = np.zeros(len(jl))
    qd[i] = v
    qv = np.zeros(len(jl))
    qv[i] = 1.57
    print(f"  {v:+4d}: {mus.fresh_capacity(qv, qd)[0][0, i]:6.1f}")
