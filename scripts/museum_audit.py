"""Check the kimarite museum's poses (godot_viewer/kimarite_poses.gd) on today's bodies.

    godot ... res://kimarite_museum.tscn -- --audit=F:\\abs\\audit.json [--only=a,b] [--pair=ID,ID]
    python scripts/museum_audit.py F:\\abs\\audit.json [--reach 0.03] [--cut 0.04] [--all]

The museum's audit mode poses every kimarite and writes each drawn geom's world transform and
mesh, and each reach (an IK limb onto a target: the opponent's belt, the clay, ...) with where
the limb ended. This reads it and lists, per kimarite:

  reach  a limb that ended further than --reach (m) from its target (out of reach, or the
         target moved after it was placed)
  cut    two geoms cutting into each other deeper than --cut (m): the winner's into the
         loser's, or one wrestler's limb into their own trunk or other leg. Depth is how far
         the deepest vertex of one mesh lies inside the other's convex hull (every drawn geom
         is convex: capsules, spheres, boxes, the limbs' lathed cones).
  clay   a body part more than 3 cm below the clay

A hand on a belt is meant to press in a little; bellies pressing each other are soft in the
replays (skin squash) but not here, so read the cut list with that in mind.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict

import numpy as np

ARMS = ("upper_arm", "forearm", "hand")
TRUNK = ("mawashi", "abdomen", "chest")


def side(kind: str) -> str:
    return kind[-1] if kind[-2:] in ("_l", "_r") else ""


def self_pairs(kinds: list[str]) -> list[tuple[str, str]]:
    """Own-body pairs worth checking: an arm into the trunk, head, legs or other arm; a
    lower leg into the other leg. Joint neighbours (upper arm / chest, thigh / belt) touch
    by construction and are left out."""
    out = []
    for a in kinds:
        for b in kinds:
            if a >= b:
                continue
            for x, y in ((a, b), (b, a)):
                if x.startswith(("forearm", "hand")) and (y in TRUNK or y == "head"
                        or y.startswith(("thigh", "shin", "foot"))
                        or (y.startswith(ARMS) and side(y) != side(x))):
                    out.append((x, y))
                    break
                if x.startswith("upper_arm") and (y == "abdomen" or y == "mawashi"
                        or y.startswith(("thigh",)) or (y.startswith(ARMS) and side(y) != side(x))):
                    out.append((x, y))
                    break
                if x.startswith(("shin", "foot")) and y.startswith(("thigh", "shin", "foot")) and side(y) != side(x):
                    out.append((x, y))
                    break
    return out


class Geom:
    """A drawn geom in world space: its mesh's triangles (Mesh.get_faces, three rows each)."""

    def __init__(self, faces: np.ndarray, xf: list):
        b = np.array(xf[:3]).T          # columns: basis x, y, z
        self.tri = faces @ b.T + np.array(xf[3])
        self.v = np.unique(np.round(self.tri, 5), axis=0)
        self.lo, self.hi = self.v.min(0), self.v.max(0)
        self._hull = None

    @property
    def hull(self):
        """Face planes (n, d) with n . x + d <= 0 inside: the mesh is convex, so its own
        triangles are its hull's faces, turned to face away from the centre."""
        if self._hull is None:
            t = self.tri.reshape(-1, 3, 3)
            n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
            ln = np.linalg.norm(n, axis=1)
            keep = ln > 1e-10
            t, n = t[keep], n[keep] / ln[keep, None]
            c = self.v.mean(0)
            flip = np.einsum("ij,ij->i", n, t[:, 0] - c) < 0
            n[flip] *= -1
            d = -np.einsum("ij,ij->i", n, t[:, 0])
            # a quad's two triangles share a plane: keep one
            eq = np.unique(np.round(np.hstack([n, d[:, None]]), 4), axis=0)
            self._hull = eq.astype(np.float32)
        return self._hull

    def depth_of(self, pts: np.ndarray) -> float:
        """How deep the deepest of `pts` lies inside this hull (0: none inside)."""
        pts = pts[np.all((pts >= self.lo) & (pts <= self.hi), axis=1)]     # only those in its box
        if len(pts) == 0:
            return 0.0
        eq = self.hull
        d = pts.astype(np.float32) @ eq[:, :3].T + eq[:, 3]        # signed distance to each face plane
        inside = -d.max(1)                      # > 0 inside, by the nearest face
        return float(max(0.0, inside.max()))


def cut(a: Geom, b: Geom) -> float:
    if np.any(a.hi < b.lo) or np.any(b.hi < a.lo):
        return 0.0
    return max(b.depth_of(a.v), a.depth_of(b.v))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("audit")
    ap.add_argument("--reach", type=float, default=0.03)
    ap.add_argument("--cut", type=float, default=0.04)
    ap.add_argument("--all", action="store_true", help="list every kimarite, flagged or not")
    args = ap.parse_args()
    data = json.load(open(args.audit))
    meshes = {k: np.array(v, float) for k, v in data["meshes"].items()}
    pw, pl = data["prefix"]["W"], data["prefix"]["L"]
    print(f"pair: {data['pair'][0]} (winner) vs {data['pair'][1]}\n")
    tally = defaultdict(int)
    flagged = 0
    for pose in data["poses"]:
        g = {k: Geom(meshes[k], xf) for k, xf in pose["geoms"].items()}
        W = {k[len(pw):]: v for k, v in g.items() if k.startswith(pw)}
        L = {k[len(pl):]: v for k, v in g.items() if k.startswith(pl)}
        lines = []
        for r in pose["reach"]:
            err = float(np.linalg.norm(np.subtract(r["want"], r["got"])))
            if err > args.reach:
                lines.append(f"  reach {r['who']} {r['eff']:7s} {err * 100:5.1f} cm short of {' '.join(r['target'])}")
                tally["reach"] += 1
        for a in sorted(W):
            for b in sorted(L):
                d = cut(W[a], L[b])
                if d > args.cut:
                    lines.append(f"  cut   W {a} / L {b}: {d * 100:.1f} cm")
                    tally["cut"] += 1
        for who, body in (("W", W), ("L", L)):
            for a, b in self_pairs(sorted(body)):
                d = cut(body[a], body[b])
                if d > args.cut:
                    lines.append(f"  cut   {who} {a} into own {b}: {d * 100:.1f} cm")
                    tally["self"] += 1
            for k, v in body.items():
                if v.lo[1] < -0.03:
                    lines.append(f"  clay  {who} {k} {-v.lo[1] * 100:.1f} cm under")
                    tally["clay"] += 1
        if lines or args.all:
            flagged += bool(lines)
            print(pose["id"] + ("" if lines else "  ok"))
            print("\n".join(lines))
    print(f"\n{flagged} of {len(data['poses'])} kimarite flagged; "
          + ", ".join(f"{k} {v}" for k, v in tally.items()))


if __name__ == "__main__":
    main()
