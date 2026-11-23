"""The dohyo's shape, shared with the Godot viewer through data/dohyo.json.

The clay top is a square at height 0 with sloped sides down to the floor; the
ring of straw bales (tawara) is sunk to half its height with its inner edge at
`ring_radius`, and a square of bales runs along the top's edge. The ring is
`ring_bales` equal bales (20, as on a real dohyo); the four on the axes, the
tokudawara at the compass points, are set `tokudawara_out` (one bale's width)
further out, leaving a gap in the circle in front of each. As in the rules, the
bales are in: a wrestler is out only on touching the ground beyond their outer
edge (`out_past`), so a little further out at the tokudawara. The viewer
(godot_viewer/dohyo_shape.gd) reads the same file, so change the shape there,
not here.

`xml(ring_radius)` gives the MuJoCo geoms for stages that wrestle on the dohyo
(SceneSpec.dohyo); the others keep a flat floor plane at height 0.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass

import numpy as np

PATH = os.path.join(os.path.dirname(__file__), "..", "data", "dohyo.json")
SEGMENTS_PER_BALE = 3     # straight capsules approximating each curved ring bale


@dataclass(frozen=True)
class DohyoShape:
    ring_radius: float
    bale_radius: float
    ring_bales: float
    tokudawara_out: float
    clay_top_half: float
    clay_base_half: float
    clay_height: float
    edge_bale_inset: float

    @classmethod
    def load(cls, path: str = PATH) -> "DohyoShape":
        with open(path) as f:
            d = json.load(f)
        return cls(**{k: float(d[k]) for k in cls.__dataclass_fields__})


SHAPE = DohyoShape.load()


def tokudawara_half_angle(s: DohyoShape = SHAPE) -> float:
    """Half the angle one ring bale spans: within this of an axis is a tokudawara."""
    return np.pi / s.ring_bales


def ring_bales(ring_radius: float, s: DohyoShape = SHAPE):
    """Each ring bale as (centre angle, half span, radius of its centre line, tokudawara?),
    the first on +x; tokudawara on the four axes."""
    n = int(round(s.ring_bales))
    assert n % 4 == 0, "ring_bales must put a bale on each axis"
    half = np.pi / n
    out = []
    for k in range(n):
        toku = k % (n // 4) == 0
        out.append((2 * half * k, half, ring_radius + s.bale_radius + (s.tokudawara_out if toku else 0.0), toku))
    return out


def out_past(x, y, ring_radius: float, s: DohyoShape = SHAPE):
    """Whether ground at (x, y) (arrays) lies past the ring's bales, i.e. is out:
    beyond their outer edge, further out in front of the tokudawara."""
    ax, ay = np.abs(x), np.abs(y)
    toku = np.minimum(ax, ay) < np.tan(tokudawara_half_angle(s)) * np.maximum(ax, ay)
    r = ring_radius + 2.0 * s.bale_radius + np.where(toku, s.tokudawara_out, 0.0)
    return x * x + y * y > r * r


def _v(*xs) -> str:
    return " ".join(f"{x:.5g}" for x in xs)


def assets_xml(s: DohyoShape = SHAPE) -> str:
    """One convex wedge per side for the slopes: from the top's edge down to the
    foot's edge. With the clay box under the top they tile the mound exactly."""
    T, B, H = s.clay_top_half, s.clay_base_half, s.clay_height
    out = []
    for k in range(4):
        c, sn = np.cos(k * np.pi / 2), np.sin(k * np.pi / 2)
        pts = []
        for (x, y, z) in ((T, -T, 0), (T, T, 0), (B, -B, -H), (B, B, -H), (T, -T, -H), (T, T, -H)):
            pts += [c * x - sn * y, sn * x + c * y, z]
        out.append(f'<mesh name="clay_slope_{k}" vertex="{_v(*pts)}"/>')
    return "\n    ".join(out)


def worldbody_xml(ring_radius: float, s: DohyoShape = SHAPE) -> str:
    """Floor at the mound's foot (named "floor"), clay top, slopes, ring of bales
    ("bale_<i>") and the square of bales along the top's edge ("edge_bale_<k>").
    `ring_radius` is SimConfig's (normally the shape's own)."""
    T, H, b = s.clay_top_half, s.clay_height, s.bale_radius
    clay = 'material="clay" friction="1.0 0.02 0.005"'
    straw = 'rgba="0.86 0.78 0.55 1" friction="1.0 0.02 0.005"'
    g = [f'<geom name="floor" type="plane" pos="0 0 {-H:.5g}" size="8 8 0.1" {clay}/>',
         f'<geom name="clay" type="box" pos="0 0 {-H / 2:.5g}" size="{_v(T, T, H / 2)}" {clay}/>']
    g += [f'<geom name="clay_slope_{k}" type="mesh" mesh="clay_slope_{k}" {clay}/>' for k in range(4)]
    i = 0
    for (c, half, rc, _) in ring_bales(ring_radius, s):
        a = np.linspace(c - half, c + half, SEGMENTS_PER_BALE + 1)
        for j in range(SEGMENTS_PER_BALE):
            g.append(f'<geom name="bale_{i}" type="capsule" size="{b:.5g}" {straw} '
                     f'fromto="{_v(rc * np.cos(a[j]), rc * np.sin(a[j]), 0, rc * np.cos(a[j + 1]), rc * np.sin(a[j + 1]), 0)}"/>')
            i += 1
    e = T - s.edge_bale_inset
    for k, (x0, y0, x1, y1) in enumerate(((-e, e, e, e), (-e, -e, e, -e), (e, -e, e, e), (-e, -e, -e, e))):
        g.append(f'<geom name="edge_bale_{k}" type="capsule" size="{b:.5g}" {straw} fromto="{_v(x0, y0, 0, x1, y1, 0)}"/>')
    return "\n    ".join(g)
