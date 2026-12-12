"""Per dodge replay: B's charge, when each pelvis dropped (fell), B's furthest reach toward the bales, first contact."""
import json, glob, sys, numpy as np
for p in sorted(glob.glob(sys.argv[1] + "/*.json")):
    d = json.loads(open(p).read())
    names = d["bodies"]; ia, ib = names.index("a_pelvis"), names.index("b_pelvis")
    R = d["ring_radius"]
    P = np.array([f["p"] for f in d["frames"]]); T = np.array([f["t"] for f in d["frames"]])
    za, zb = P[:, ia, 1], P[:, ib, 1]          # y up
    xa, xb = P[:, ia][:, [0, 2]], P[:, ib][:, [0, 2]]
    def fell(z):
        k = np.flatnonzero(z < 0.55 * z[:5].mean()); return T[k[0]] if len(k) else None
    rb = np.linalg.norm(xb, axis=1)
    ch = d["drill_help"].get("charge", {})
    sep = np.linalg.norm(xa - xb, axis=1); close = np.flatnonzero(sep < 0.6)
    print(f"{p.split(chr(92))[-1].split('/')[-1][:34]:34s} {ch.get('kind','?'):5s} v{ch.get('speed',0):.2f} "
          f"helped {d['drill_help'].get('helped')!s:5s} A fell {fell(za)!s:5s} B fell {fell(zb)!s:5s} "
          f"B r max {rb.max():.2f}/{R:.2f} B r end {rb[-1]:.2f} close@ {T[close[0]] if len(close) else None} end {T[-1]:.2f} "
          f"{d['result'].get('body_region')}")
