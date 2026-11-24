"""Build data/run_guide.json, the run's footstep shapes, from Mixamo clips.

    python scripts/build_run_guide.py [--clips jogging,jog_forward,running] [--n 24] [--show]

Reads runs/mocap/<clip>.json (scripts/mocap_dump.gd, from assets/mocap/<clip>.fbx). For
each clip, one stride from the left foot's lift-off, in the generator's own terms
(sumo/gait.py): the left foot swings for u in [0, swing) and stands for the rest; the
right foot is the same half a stride later (both feet averaged, the right mirrored).
Positions are of the sole's centre (ankle and toe base, dropped to the clay by their own
heights when standing), relative to the hip joints' midpoint, in a gravity-aligned frame
(x forward, y left, z up), in units of hip-joint height H, so any body scales them by its
own. Speed and stride period are Froude-normalised: speed / sqrt(g H), period x sqrt(g / H).

Per clip: speed_hat, period_hat, swing (the share of the stride a foot is off the clay),
foot_swing / foot_stance (n points each over that part, left foot), hand (n points over the
whole stride, left hand, relative to its mean: the arm swing), lean (rad, hips -> head,
forward +), bob (hip height's swing about its mean, n points over the stride).
"""
from __future__ import annotations

import argparse
import json
import os

import numpy as np

ROOT = os.path.join(os.path.dirname(__file__), "..")
OUT = os.path.join(ROOT, "data", "run_guide.json")
G = 9.81
CONTACT = 0.015         # x H: a sole this close to the floor is down (at 0.05 the window took in the foot still
                        # coming down and moving forward, and the stance foot slid back at half the clip's speed)
H_M = 0.92              # (sumo/gait.py GUIDE_HIP) m: a clip's hip-joint height taken as the 1.80 m body's (Mixamo units are arbitrary)


def load(name: str):
    with open(os.path.join(ROOT, "runs", "mocap", name + ".json")) as fh:
        a = json.load(fh)["anims"]["mixamo_com"]
    fr = a["frames"]
    P = {b: np.array([f[b] for f in fr], float) for b in fr[0]}
    # Mixamo: y up, z forward; lateral +x is the character's left (checked below)
    left_x = np.sign(np.mean(P["LeftUpLeg"][:, 0] - P["RightUpLeg"][:, 0]))
    def to_ours(v):          # -> x forward, y left, z up
        return np.stack([v[..., 2], left_x * v[..., 0], v[..., 1]], axis=-1)
    P = {b: to_ours(v) for b, v in P.items()}
    return P, float(a["length"])


def sole(P, side: str, floor: float):
    """The sole's centre per frame: ankle / toe base midway, its height the lower of the two
    above their own lowest (so a flat foot sits on the clay and a toe-off is on the toe)."""
    a, t = P[side + "Foot"], P[side + "ToeBase"]
    s = 0.5 * (a + t)
    za = a[:, 2] - a[:, 2].min()
    zt = t[:, 2] - t[:, 2].min()
    s[:, 2] = floor + np.minimum(za, zt)
    return s


def cyc_interp(t_src, v_src, t_new, period):
    """Linear interpolation of v_src (rows) at t_new, wrapping at `period`."""
    t_src = np.concatenate([t_src - period, t_src, t_src + period])
    v_src = np.concatenate([v_src, v_src, v_src])
    return np.stack([np.interp(t_new, t_src, v_src[:, j]) for j in range(v_src.shape[1])], axis=1)


def clip_guide(name: str, n: int) -> dict:
    P, length = load(name)
    nf = len(P["Hips"])
    dt = length / (nf - 1)
    floor = min(P["LeftToeBase"][:, 2].min(), P["RightToeBase"][:, 2].min())
    hip = 0.5 * (P["LeftUpLeg"] + P["RightUpLeg"])
    H = float(np.mean(hip[:, 2]) - floor)
    t = np.arange(nf) * dt
    root = hip[-1, :2] - hip[0, :2]
    speed = float(np.linalg.norm(root) / length) * H_M / H        # m/s, for hips H_M up
    feet = {s: sole(P, s, floor) for s in ("Left", "Right")}
    down = {s: (feet[s][:, 2] - floor) < CONTACT * H for s in feet}
    # one stride from a left lift-off; a one-stride clip wraps (its last frame is its first)
    cyc = nf - 1
    d = down["Left"][:cyc]
    offs = [i for i in range(cyc) if d[i - 1] and not d[i]]
    if not offs:
        raise SystemExit(f"{name}: no left lift-off found")
    lifts = offs
    if len(lifts) >= 2:                       # several strides: the first whole one
        t0, t1 = t[lifts[0]], t[lifts[1]]
    else:
        t0, t1 = t[lifts[0]], t[lifts[0]] + cyc * dt
    period = t1 - t0
    out = {"name": name, "H_units": H}
    foot_sw, foot_st, swings, hands, bobs = [], [], [], [], []
    for side, sgn, shift in (("Left", 1.0, 0.0), ("Right", -1.0, 0.5)):
        rel = (feet[side] - hip) / H
        rel[:, 1] *= sgn                      # mirror the right foot onto the left
        # this foot's lift-off and touchdown within [t0 + shift period, + period)
        a = t0 + shift * period
        u = np.linspace(0, 1, 400, endpoint=False)
        tt = a + u * period
        dd = cyc_interp(t[:cyc], down[side][:cyc, None].astype(float), tt % (cyc * dt), cyc * dt)[:, 0] > 0.5
        # first sample down after being up = touchdown; lift-off at the start (nearest)
        up = ~dd
        k_lo = int(np.argmax(up))             # first up sample
        k_td = k_lo + int(np.argmax(dd[k_lo:]))
        swing = (k_td - k_lo) / 400.0
        lo = tt[k_lo]
        sw_t = lo + np.linspace(0, swing * period, n)
        st_t = lo + swing * period + np.linspace(0, (1 - swing) * period, n, endpoint=False)
        R = rel[:cyc]
        foot_sw.append(cyc_interp(t[:cyc], R, sw_t % (cyc * dt), cyc * dt))
        foot_st.append(cyc_interp(t[:cyc], R, st_t % (cyc * dt), cyc * dt))
        swings.append(swing)
        hand = (P[side + "Hand"] - hip) / H
        hand[:, 1] *= sgn
        whole = a + np.linspace(0, period, n, endpoint=False)
        h = cyc_interp(t[:cyc], hand[:cyc], whole % (cyc * dt), cyc * dt)
        hands.append(h - h.mean(axis=0))
        bobs.append(cyc_interp(t[:cyc], (hip[:cyc, 2:3] - floor) / H, whole % (cyc * dt), cyc * dt)[:, 0])
    head = np.mean(P["Head"] - hip, axis=0)
    out.update({
        "speed": speed, "period": period,
        "speed_hat": speed / np.sqrt(G * H_M), "period_hat": period * np.sqrt(G / H_M),
        "swing": float(np.mean(swings)), "swing_lr": swings,
        "foot_swing": np.round(np.mean(foot_sw, axis=0), 4).tolist(),
        "foot_stance": np.round(np.mean(foot_st, axis=0), 4).tolist(),
        "hand": np.round(np.mean(hands, axis=0), 4).tolist(),
        "bob": np.round(np.mean(bobs, axis=0) - np.mean(bobs), 4).tolist(),
        "lean": float(np.arctan2(head[0], head[2])),
    })
    # the speed the guide's own stance foot moves back under the hips at (its span over the
    # stance's time), which the gait stretches strides by: a little under the clip's root speed,
    # the contact window's ends being slower
    st = np.array(out["foot_stance"])
    span = float(st[0, 0] - st[-1, 0]) * (len(st) / max(len(st) - 1, 1))
    out["stance_speed_hat"] = span * H_M / max((1.0 - out["swing"]) * period, 1e-6) / np.sqrt(G * H_M)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clips", default="jogging,jog_forward,running")
    ap.add_argument("--n", type=int, default=24)
    ap.add_argument("--show", action="store_true")
    a = ap.parse_args()
    clips = [clip_guide(c, a.n) for c in a.clips.split(",")]
    clips.sort(key=lambda c: c["speed_hat"])
    walk = None
    if os.path.exists(os.path.join(ROOT, "runs", "mocap", "walking.json")):
        walk = clip_guide("walking", a.n)
    for c in clips + ([walk] if walk else []):
        st = np.array(c["foot_stance"])
        sw = np.array(c["foot_swing"])
        print(f"{c['name']:12s} v {c['speed']:.2f} (hat {c['speed_hat']:.2f})  period {c['period']:.2f} s (hat {c['period_hat']:.2f})"
              f"  swing {c['swing']:.2f} {np.round(c['swing_lr'], 2)}  lean {np.degrees(c['lean']):+.1f} deg"
              f"  stance x {st[0, 0]:+.2f} -> {st[-1, 0]:+.2f}  swing peak z {sw[:, 2].max():+.2f} (H)"
              f"  hand x range {np.ptp(np.array(c['hand'])[:, 0]):.2f}  bob {np.ptp(c['bob']):.3f}")
    doc = {"how": "scripts/build_run_guide.py --clips " + a.clips, "units": "hip-joint heights (H); x fwd, y left, z up",
           "walk_lean": walk["lean"] if walk else 0.0, "clips": clips}
    if walk:
        # where a walk gives way to a run, in speed_hat (v / sqrt(g H)): halfway between the walking
        # clip and the slowest run clip (Gait.sprint_for asks no sprint below it)
        doc["walk_hat"] = walk["speed_hat"]
        doc["walk_run_hat"] = 0.5 * (walk["speed_hat"] + clips[0]["speed_hat"])
        print(f"walk -> run at speed_hat {doc['walk_run_hat']:.3f} (Froude {doc['walk_run_hat'] ** 2:.3f},"
              f" {doc['walk_run_hat'] * np.sqrt(G * H_M):.2f} m/s on the 1.80 m body)")
    if not a.show:
        with open(OUT, "w") as fh:
            json.dump(doc, fh, indent=1)
        print("->", OUT)


if __name__ == "__main__":
    main()
