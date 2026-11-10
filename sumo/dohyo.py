"""The dohyo's shape, shared with the Godot viewer through data/dohyo.json.

The clay top is a square at height 0 with sloped sides down to the floor; the
ring of straw bales (tawara) is sunk to half its height with its inner edge at
`ring_radius`, and a square of bales runs along the top's edge. The viewer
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
RING_SEGMENTS = 64        # capsules approximating the ring of bales


@dataclass(frozen=True)
class DohyoShape:
    ring_radius: float
    bale_radius: float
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
    rc = ring_radius + b
    a = np.linspace(0, 2 * np.pi, RING_SEGMENTS + 1)
    g += [f'<geom name="bale_{i}" type="capsule" size="{b:.5g}" {straw} '
          f'fromto="{_v(rc * np.cos(a[i]), rc * np.sin(a[i]), 0, rc * np.cos(a[i + 1]), rc * np.sin(a[i + 1]), 0)}"/>'
          for i in range(RING_SEGMENTS)]
    e = T - s.edge_bale_inset
    for k, (x0, y0, x1, y1) in enumerate(((-e, e, e, e), (-e, -e, e, -e), (e, -e, e, e), (-e, -e, -e, e))):
        g.append(f'<geom name="edge_bale_{k}" type="capsule" size="{b:.5g}" {straw} fromto="{_v(x0, y0, 0, x1, y1, 0)}"/>')
    return "\n    ".join(g)
