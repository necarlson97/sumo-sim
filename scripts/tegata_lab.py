"""Tegata lab: a palm print from a hand built of capsules and rounded boxes.

The hand lies palm down on the paper (z = 0 is the paper, z up). It is a signed
distance field: 3 capsules per finger, 2 for the thumb, 4 rounded boxes for the
pads at the finger bases, one for the heel (hypothenar) and one for the thumb's
ball (thenar), smoothly unioned. Parts sit at different heights, like a real
relaxed hand: fingertips and the thenar touch first, the palm's hollow last.

Blobby edges come from `Noise`, seeded per wrestler, applied to the field
rather than to each 2D slice: a smooth sideways warp of the paper (every edge
bends in big soft blobs, but the hand's parts stay whole) plus a gentle pressure
field that lifts or sinks the underside (some pads print fuller). Both depend on
x, y only, so the depth bands bend together and stay nested. Plain additive
noise in the distance doesn't work: the print is a grazing slice, so a small
change in distance moves its edges a long way and breaks the hand into islands.

Lab sheets (--out, default runs/tegata/):
  slices.png  MRI-like cross-sections of the hand at rising heights z
  prints.png  the print left when the hand is pressed d mm into soft paper
              (everything whose underside is below z = d)
  bands.png   the print as flat depth bands, outlined round the outside
  noise.png   one print at rising warp amplitudes
  bodies.png  the roster's shortest / tallest / leanest / ... wrestlers' prints

Each wrestler's hand follows their body (`Body.of`): its size and length with
height, its width and finger / pad thickness with BMI, and how deep it presses
(the band depths) with weight, all exaggerated so prints read apart. Left-handers' prints are mirrored.

    .venv\\Scripts\\python.exe scripts\\tegata_lab.py [--out DIR] [--res MM] [--seed S] [--warp MM]

Export for the viewer (tegata.gd draws the card, tegata.gdshader the print):
    .venv\\Scripts\\python.exe scripts\\tegata_lab.py --export [--wrestler ID,...]
writes data/tegata/<id>.png, one per roster wrestler: each of R, G, B is the
2D signed distance (mm) to one band's edge (DEPTHS: the deepest press first, so
R is the widest band), 128 at the edge, below inside, RANGE_MM at 0 / 255. A is the widest
band's mask, so the file reads as a white print on transparent when opened.
data/tegata/meta.json has the mm per pixel, range and depths.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import zlib
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

# --- the hand (millimetres) -------------------------------------------------

# finger: base x, base y, splay angle (deg from +y), segment lengths, radii at
# the joints (base, PIP, DIP, tip), heights of those joint centres above the
# paper (minus radius: how far that joint's underside floats)
FINGERS = {
    "index":  (-27.0, 0.0, -8.0, (40, 24, 20), (9.5, 8.8, 8.0, 7.5), (4.0, 2.0, 0.8, 0.0)),
    "middle": (-9.0,  3.0, -2.0, (44, 28, 22), (9.8, 9.0, 8.2, 7.6), (4.5, 2.2, 0.8, 0.0)),
    "ring":   (9.0,   1.0,  4.0, (41, 27, 21), (9.3, 8.6, 7.8, 7.2), (4.2, 2.0, 0.8, 0.0)),
    "pinky":  (25.0, -6.0, 12.0, (32, 20, 18), (8.2, 7.6, 7.0, 6.5), (3.5, 1.6, 0.6, 0.0)),
}
# thumb: three joint points (x, y), radii, underside float
THUMB = (((-40.0, -42.0), (-62.0, -14.0), (-74.0, 8.0)),
         (11.5, 10.0, 8.5), (3.0, 1.0, 0.2))

@dataclass
class RBox:
    cx: float; cy: float; ang: float      # centre, rotation about z (deg)
    hx: float; hy: float; hz: float       # half sizes
    rr: float                             # corner rounding
    floor: float                          # height of its underside

PADS = [  # under the finger bases
    RBox(-27, -8, -8, 10.0, 7.0, 6.0, 5.0, 1.2),
    RBox(-9, -6, -2, 10.0, 7.0, 6.0, 5.0, 1.0),
    RBox(9, -7, 4, 9.5, 7.0, 6.0, 5.0, 1.1),
    RBox(25, -13, 12, 8.5, 6.5, 6.0, 4.5, 1.5),
]
HEEL = RBox(18, -50, 6, 15.5, 27.0, 8.0, 10.0, 0.6)
THENAR = RBox(-24, -44, -28, 15.5, 24.0, 9.0, 11.0, 0.0)

SMOOTH = 3.0  # smooth-union radius (mm)
WARP_MM = 0.5  # how far the noise pushes edges sideways (mm)


def capsule(px, py, pz, a, b, ra, rb):
    """Exact distance to a capsule from a to b whose radius goes ra -> rb
    (Inigo Quilez's round cone)."""
    ax, ay, az = a; bx, by, bz = b
    bax, bay, baz = bx - ax, by - ay, bz - az
    l2 = bax * bax + bay * bay + baz * baz
    rr = ra - rb
    a2 = l2 - rr * rr
    il2 = 1.0 / l2
    pax, pay, paz = px - ax, py - ay, pz - az
    y = pax * bax + pay * bay + paz * baz
    z = y - l2
    qx, qy, qz = pax * l2 - bax * y, pay * l2 - bay * y, paz * l2 - baz * y
    x2 = qx * qx + qy * qy + qz * qz
    y2, z2 = y * y * l2, z * z * l2
    k = math.copysign(1.0, rr) * rr * rr * x2
    d_b = np.sqrt(x2 + z2) * il2 - rb
    d_a = np.sqrt(x2 + y2) * il2 - ra
    d_s = (np.sqrt(x2 * a2 * il2) + y * rr) * il2 - ra
    return np.where(np.sign(z) * a2 * z2 > k, d_b, np.where(np.sign(y) * a2 * y2 < k, d_a, d_s))


def rbox(px, py, pz, b: RBox):
    c, s = math.cos(math.radians(b.ang)), math.sin(math.radians(b.ang))
    lx, ly = px - b.cx, py - b.cy
    qx = np.abs(c * lx + s * ly) - (b.hx - b.rr)
    qy = np.abs(-s * lx + c * ly) - (b.hy - b.rr)
    qz = np.abs(pz - (b.floor + b.hz)) - (b.hz - b.rr)
    out = np.sqrt(np.maximum(qx, 0) ** 2 + np.maximum(qy, 0) ** 2 + np.maximum(qz, 0) ** 2)
    return out + np.minimum(np.maximum(np.maximum(qx, qy), qz), 0) - b.rr


def smin(a, b, k=SMOOTH):
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0, 1)
    return b + (a - b) * h - k * h * (1 - h)


def _cap(a, b, ra, rb):
    r = max(ra, rb)
    box = (min(a[0], b[0]) - r, max(a[0], b[0]) + r, min(a[1], b[1]) - r, max(a[1], b[1]) + r,
           min(a[2] - ra, b[2] - rb))
    return (lambda x, y, z: capsule(x, y, z, a, b, ra, rb)), box


def _box(b: RBox):
    r = math.hypot(b.hx, b.hy)
    return (lambda x, y, z: rbox(x, y, z, b)), (b.cx - r, b.cx + r, b.cy - r, b.cy + r, b.floor)


@dataclass
class Body:
    """How a wrestler's size shapes their hand and print, exaggerated past real
    hands so the roster's prints read apart at a glance:
    size    scales the whole hand (taller: bigger hands)
    length  stretches it further along the fingers (taller: longer, narrower)
    fat     widens everything across and thickens fingers and pads (higher BMI)
    press   scales the band depths (heavier: presses deeper, prints fuller)"""
    size: float = 1.0
    length: float = 1.0
    fat: float = 1.0
    press: float = 1.0

    REF_HEIGHT_CM = 185.0
    REF_BMI = 49.0
    REF_WEIGHT_KG = 165.0

    @classmethod
    def of(cls, w: dict) -> "Body":
        h, kg = float(w["height_cm"]), float(w["weight_kg"])
        bmi = kg / (h / 100.0) ** 2
        t = h / cls.REF_HEIGHT_CM
        return cls(size=t, length=t ** 2.0,
                   fat=bmi / cls.REF_BMI,
                   press=(kg / cls.REF_WEIGHT_KG) ** 1.5)


def parts(body: Body = Body()):
    """Yield (name, fn(px,py,pz) -> distance, (x0, x1, y0, y1, underside z))
    for the hand of `body`."""
    S = body.size
    L, F = body.length * S, body.fat * S      # along the fingers, across the hand
    R = body.fat * S                          # finger / pad thickness

    def pt(x, y, z):
        return (x * F, y * L, z)

    for name, (bx, by, ang, lens, radii, floats) in FINGERS.items():
        dx, dy = math.sin(math.radians(ang)), math.cos(math.radians(ang))
        pts, d = [], 0.0
        for i in range(4):
            pts.append(pt(bx + dx * d, by + dy * d, radii[i] * R + floats[i]))
            if i < 3:
                d += lens[i]
        for i in range(3):
            yield (f"{name}{i}", *_cap(pts[i], pts[i + 1], radii[i] * R, radii[i + 1] * R))
    (p0, p1, p2), radii, floats = THUMB
    tp = [pt(p[0], p[1], r * R + f) for p, r, f in zip((p0, p1, p2), radii, floats)]
    for i in range(2):
        yield (f"thumb{i}", *_cap(tp[i], tp[i + 1], radii[i] * R, radii[i + 1] * R))

    def scaled(b: RBox) -> RBox:
        return RBox(b.cx * F, b.cy * L, b.ang, b.hx * F, b.hy * L, b.hz * R, b.rr * R, b.floor)

    for i, b in enumerate(PADS):
        yield (f"pad{i}", *_box(scaled(b)))
    yield ("heel", *_box(scaled(HEEL)))
    yield ("thenar", *_box(scaled(THENAR)))


class Blobs:
    """Smooth, large-scale 2D noise: a sum of plane waves in random directions
    with wavelengths WAVES mm, scaled to roughly unit spread."""
    WAVES = (35.0, 90.0)
    N = 10

    def __init__(self, rng: np.random.Generator, amp: float):
        ang = rng.uniform(0, 2 * math.pi, self.N)
        lam = np.exp(rng.uniform(*np.log(self.WAVES), self.N))
        self.kx, self.ky = np.cos(ang) * 2 * math.pi / lam, np.sin(ang) * 2 * math.pi / lam
        self.phase = rng.uniform(0, 2 * math.pi, self.N)
        self.amp = amp * math.sqrt(2.0 / self.N)

    def __call__(self, x, y):
        out = np.zeros_like(x)
        for kx, ky, ph in zip(self.kx, self.ky, self.phase):
            out += np.sin(kx * x + ky * y + ph)
        return out * self.amp


class Noise:
    """A wrestler's hand-made wobble, in two parts that keep the print whole:
    - a domain warp: the paper is pushed sideways by up to ~warp mm by a smooth
      2D field, so every edge bends in big soft blobs while the hand's parts,
      and the bands' nesting, stay as they are;
    - pressure: a smooth field that lifts or sinks the underside by ~pressure
      mm, so some pads print fuller and some fainter.
    Both depend on x, y only: every depth band bends the same way."""

    def __init__(self, seed: int, warp: float = WARP_MM, pressure: float = 0.35):
        rng = np.random.default_rng(seed)
        self.wx, self.wy = Blobs(rng, warp), Blobs(rng, warp)
        self.press = Blobs(rng, pressure)

    def warp(self, x, y):
        return x + self.wx(x, y), y + self.wy(x, y)


class Field:
    """The hand's distance field over one grid (flattened), parts culled to the
    pixels near them."""

    BIG = 1e3

    def __init__(self, gx, gy, noise: Noise | None = None, body: Body = Body()):
        self.shape = gx.shape
        x, y = gx.ravel(), gy.ravel()
        if noise is not None:
            x, y = noise.warp(x, y)
        self.x, self.y = x, y
        self.press = noise.press(gx.ravel(), gy.ravel()) if noise is not None else 0.0
        m = SMOOTH + 1.0
        self.parts = []
        for _, f, (x0, x1, y0, y1, zlo) in parts(body):
            idx = np.flatnonzero((x > x0 - m) & (x < x1 + m) & (y > y0 - m) & (y < y1 + m))
            self.parts.append((f, idx, zlo))

    def at(self, z):
        """Distance at height z (no pressure): flat array."""
        d = np.full(self.x.shape, self.BIG)
        for f, idx, zlo in self.parts:
            if zlo > z + SMOOTH or idx.size == 0:
                continue
            v = f(self.x[idx], self.y[idx], z)
            d[idx] = smin(d[idx], v)
        return d


def hand_sdf(x, y, z, body: Body = Body()):
    d = None
    for _, f, _ in parts(body):
        v = f(x, y, z)
        d = v if d is None else smin(d, v)
    return d


# --- sampling -----------------------------------------------------------------

# room for the biggest, longest, fattest hands, centred on (-24, 15) mm (the
# viewer centres the print image there, so keep that centre if this changes)
X0, X1, Y0, Y1 = -144.0, 96.0, -118.0, 148.0


def grid(res):
    xs = np.arange(X0, X1, res)
    ys = np.arange(Y1, Y0, -res)          # image rows top to bottom = +y down
    return np.meshgrid(xs, ys)


def slice_mask(gx, gy, z, noise=None):
    f = Field(gx, gy, noise)
    return (f.at(z) + f.press).reshape(f.shape) < 0


def underside(gx, gy, noise=None, zmax=10.0, dz=0.25, body: Body = Body()):
    """Height of the hand's underside over each point (inf where none below
    zmax), found by marching up in dz steps and interpolating the crossing,
    then raised or sunk by the noise's pressure. Shifted so the lowest point
    touches the paper."""
    f = Field(gx, gy, noise, body)
    bottom = np.full(f.x.shape, np.inf)
    prev = None
    for z in np.arange(0.0, zmax, dz):
        d = f.at(z)
        hit = np.isinf(bottom) & (d < 0)
        if prev is None:
            bottom[hit] = z
        else:
            frac = np.clip(prev / np.maximum(prev - d, 1e-9), 0, 1)
            bottom = np.where(hit, z - dz + dz * frac, bottom)
        prev = d
    bottom = bottom + f.press
    return (bottom - bottom[np.isfinite(bottom)].min()).reshape(f.shape)


def _shift(a, dy, dx, fill):
    """a moved by (dy, dx) pixels, `fill` where nothing moved in."""
    out = np.full_like(a, fill)
    h, w = a.shape
    if abs(dy) >= h or abs(dx) >= w:
        return out
    ys, yd = (slice(0, h - dy), slice(dy, h)) if dy >= 0 else (slice(-dy, h), slice(0, h + dy))
    xs, xd = (slice(0, w - dx), slice(dx, w)) if dx >= 0 else (slice(-dx, w), slice(0, w + dx))
    out[yd, xd] = a[ys, xs]
    return out


def edt(seeds):
    """Distance (pixels) from each pixel to the nearest True pixel of `seeds`,
    by jump flooding (plus a final step-1 pass)."""
    h, w = seeds.shape
    yy, xx = np.mgrid[0:h, 0:w]
    far = 10 ** 6
    sy = np.where(seeds, yy, far)
    sx = np.where(seeds, xx, far)
    step = 1 << int(math.ceil(math.log2(max(h, w)))) - 1
    steps = []
    while step >= 1:
        steps.append(step)
        step //= 2
    for step in steps + [1]:
        best = (sy - yy) ** 2 + (sx - xx) ** 2
        for dy in (-step, 0, step):
            for dx in (-step, 0, step):
                if dy == dx == 0:
                    continue
                cy, cx = _shift(sy, dy, dx, far), _shift(sx, dy, dx, far)
                d = (cy - yy) ** 2 + (cx - xx) ** 2
                better = d < best
                sy, sx, best = np.where(better, cy, sy), np.where(better, cx, sx), np.minimum(d, best)
    return np.sqrt(best.astype(np.float64))


def signed_distance(mask, res):
    """2D signed distance (mm) to the mask's edge: negative inside."""
    if not mask.any():
        return np.full(mask.shape, 1e3)
    return (np.where(mask, -(edt(~mask) - 0.5), edt(mask) - 0.5)) * res


# --- drawing ------------------------------------------------------------------

PAPER = (244, 236, 220)
INK = (38, 42, 74)          # navy outline
COLOURS = [(236, 104, 90), (244, 184, 64), (64, 170, 160), (150, 120, 200)]


def mask_img(m):
    return Image.fromarray((m * 255).astype(np.uint8), "L")


def outlined(mask, fill, outline_px, size, offset=(0, 0)):
    """An RGBA layer: mask filled with `fill`, ringed by a thick INK outline."""
    m = mask_img(mask)
    grown = m.filter(ImageFilter.MaxFilter(outline_px * 2 + 1))
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    layer.paste(INK + (255,), offset, grown)
    layer.paste(fill + (255,), (offset[0], offset[1]), m)
    return layer


def panel(img, label):
    out = Image.new("RGB", (img.width, img.height + 22), PAPER)
    out.paste(img, (0, 22))
    ImageDraw.Draw(out).text((8, 4), label, fill=INK)
    return out


def sheet(panels, cols):
    w, h = panels[0].size
    rows = (len(panels) + cols - 1) // cols
    out = Image.new("RGB", (cols * w + (cols + 1) * 10, rows * h + (rows + 1) * 10), (210, 200, 185))
    for i, p in enumerate(panels):
        out.paste(p, (10 + (i % cols) * (w + 10), 10 + (i // cols) * (h + 10)))
    return out


def band_sheet(bottom, size, opx, label, shift=0, press=1.0):
    """The print as outlined depth bands, widest first, each colour moved a
    little (`shift` px) like a misregistered riso print."""
    bg = Image.new("RGBA", size, PAPER + (255,))
    for i, (d, col) in enumerate(zip(DEPTHS, (COLOURS[2], COLOURS[1], COLOURS[0]))):
        off = (shift * (i - 1), -shift * (i - 1) // 2)
        bg.alpha_composite(outlined(bottom < d * press, col, opx if i == 0 else 0, size, off))
    return panel(bg.convert("RGB"), label)


# --- export ---------------------------------------------------------------------

DEPTHS = (5.0, 2.5, 1.0)     # press depth (mm) of each band, widest first: R, G, B
RANGE_MM = 12.0              # signed distance stored over -RANGE_MM .. +RANGE_MM
EXPORT_RES = 0.4             # mm per pixel
ROOT = Path(__file__).resolve().parents[1]


def seed_for(wrestler_id: str) -> int:
    return zlib.crc32(wrestler_id.encode("utf-8"))


def export_one(wrestler_id: str, out_dir: str, res: float = EXPORT_RES, warp: float = WARP_MM) -> str:
    w = json.loads((ROOT / "data" / "wrestlers" / f"{wrestler_id}.json").read_text(encoding="utf-8"))
    body = Body.of(w)
    gx, gy = grid(res)
    bottom = underside(gx, gy, Noise(seed_for(wrestler_id), warp), body=body)
    if w.get("handedness") == "left":   # the hand is a right one: mirror it
        bottom = bottom[:, ::-1]
    rgba = np.zeros(gx.shape + (4,), np.uint8)
    for c, d in enumerate(DEPTHS):
        sd = signed_distance(bottom < d * body.press, res)
        rgba[..., c] = np.clip(np.round(128 + sd / RANGE_MM * 127), 0, 255).astype(np.uint8)
    rgba[..., 3] = np.where(bottom < DEPTHS[0] * body.press, 255, 0)
    path = Path(out_dir) / f"{wrestler_id}.png"
    Image.fromarray(rgba, "RGBA").save(path)
    return str(path)


def export(ids, out_dir: Path, workers: int):
    out_dir.mkdir(parents=True, exist_ok=True)
    gx, _ = grid(EXPORT_RES)
    (out_dir / "meta.json").write_text(json.dumps({
        "mm_per_px": EXPORT_RES, "range_mm": RANGE_MM, "depths_mm": list(DEPTHS),
        "size_px": [gx.shape[1], gx.shape[0]], "warp_mm": WARP_MM,
    }, indent=2) + "\n", encoding="utf-8")
    with ProcessPoolExecutor(workers) as pool:
        for path in pool.map(export_one, ids, [str(out_dir)] * len(ids)):
            print("wrote", path)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=None, help="lab sheets: runs/tegata; --export: data/tegata")
    ap.add_argument("--res", type=float, default=0.5, help="mm per pixel (lab sheets)")
    ap.add_argument("--seed", default="ashen_mountain", help="noise seed: a wrestler id or any text")
    ap.add_argument("--warp", type=float, default=WARP_MM, help="noise warp amplitude (mm)")
    ap.add_argument("--export", action="store_true", help="write data/tegata/<id>.png for the roster")
    ap.add_argument("--wrestler", default="", help="comma-separated ids to export (default: all)")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    args = ap.parse_args()

    if args.export:
        ids = [i for i in args.wrestler.split(",") if i] or sorted(
            p.stem for p in (ROOT / "data" / "wrestlers").glob("*.json"))
        export(ids, Path(args.out or ROOT / "data" / "tegata"), args.workers)
        return

    out = Path(args.out or ROOT / "runs" / "tegata"); out.mkdir(parents=True, exist_ok=True)
    gx, gy = grid(args.res)
    size = (gx.shape[1], gx.shape[0])
    opx = max(2, int(round(1.6 / args.res)))   # outline ~1.6 mm
    noise = Noise(seed_for(args.seed), args.warp) if args.warp > 0 else None

    # MRI slices
    zs = [0.5, 1.0, 1.5, 2.5, 3.5, 5, 7, 9, 11, 13, 15, 18]
    panels = []
    for z in zs:
        bg = Image.new("RGBA", size, PAPER + (255,))
        bg.alpha_composite(outlined(slice_mask(gx, gy, z, noise), COLOURS[0], opx, size))
        panels.append(panel(bg.convert("RGB"), f"slice z = {z} mm"))
    sheet(panels, 6).save(out / "slices.png")

    # pressed prints
    bottom = underside(gx, gy, noise)
    panels = []
    for d in [0.3, 0.8, 1.3, 2.0, 3.0, 4.5, 6.0, 9.0]:
        bg = Image.new("RGBA", size, PAPER + (255,))
        bg.alpha_composite(outlined(bottom < d, INK, 0, size))
        panels.append(panel(bg.convert("RGB"), f"pressed {d} mm"))
    sheet(panels, 4).save(out / "prints.png")

    # bands for a few wrestlers' seeds
    panels = []
    for sid in ["ashen_mountain", "scaled_crocodile", "basking_dragon"]:
        b = underside(gx, gy, Noise(seed_for(sid), args.warp))
        panels.append(band_sheet(b, size, opx, sid, shift=3))
    sheet(panels, 3).save(out / "bands.png")

    # one seed at rising amplitude
    panels = []
    for amp in [0.0, 0.5, 1.5, 2.5, 4.0]:
        b = underside(gx, gy, Noise(seed_for(args.seed), amp) if amp else None)
        panels.append(band_sheet(b, size, opx, f"warp {amp} mm"))
    sheet(panels, 5).save(out / "noise.png")

    # the roster's extremes of size
    ws = [json.loads(f.read_text(encoding="utf-8")) for f in (ROOT / "data" / "wrestlers").glob("*.json")]
    bmi = lambda w: w["weight_kg"] / (w["height_cm"] / 100) ** 2
    picks = {"shortest": min(ws, key=lambda w: w["height_cm"]), "tallest": max(ws, key=lambda w: w["height_cm"]),
             "lowest BMI": min(ws, key=bmi), "highest BMI": max(ws, key=bmi),
             "lightest": min(ws, key=lambda w: w["weight_kg"]), "heaviest": max(ws, key=lambda w: w["weight_kg"])}
    panels = []
    for what, w in picks.items():
        body = Body.of(w)
        b = underside(gx, gy, Noise(seed_for(w["id"]), args.warp), body=body)
        panels.append(band_sheet(b, size, opx, f"{what}: {w['height_cm']:.0f} cm {w['weight_kg']:.0f} kg "
                                 f"S{body.size:.2f} L{body.length:.2f} F{body.fat:.2f} P{body.press:.2f}", press=body.press))
    sheet(panels, 6).save(out / "bodies.png")
    print("wrote", *(out / n for n in ("slices.png", "prints.png", "bands.png", "noise.png", "bodies.png")))


if __name__ == "__main__":
    main()
