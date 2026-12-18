"""Face features (eyes, mouths) drawn as curves in Google Drawings: the Drive folder sumo-sim/ukiyo-e's
`eyes` and `mouths` drawings (and any `faces*` test sheet), pulled by `ukiyoe.py --pull` (the SVG, plus a PDF read for the box names into
`<name>.labels.json`: the SVG export turns text into letter outlines).

The sheet's conventions:
  - each feature sits in a box (a thin black rectangle) named by a text inside it; everything in the box is that
    feature's
  - black lines are ink; their widths are relative (a lid drawn 3x the others stays 3x, whatever the target's weight)
  - the one filled circle in an eye's box is its pupil (centre and radius); a box without one is an eye drawn shut
    (closed_soft, closed_hard: no white) or without a pupil (hollow: its largest closed region is the white)
  - a box's name is its art id, slugged (`slug`: "Closed soft" is closed_soft); the run lists the assets/<kind>/ art
    not drawn yet
  - the eye white is the region the pupil sits in, closed by the ink and by white lines (never drawn)
  - fills and lines are painted in the drawing's order (a later shape covers earlier lines); in a mouth, filled
    shapes are painted in their colour (black: the ink, the dark inside an open
    mouth; white: teeth; ...), the lines over them; no pupil, no white
  - a box named "todo" is skipped (one still to draw)
  - raster images are references (ignored)

A pupil (iris and pupil in one) moves anywhere its centre stays in the white (`Feature.room`), and is drawn masked by
the white: the lids cover part of it, as they cover a real iris looking about, so a pupil taller than its eye is
always cut a little. Every line end tapers (abutting ends too, for now).

    .venv\\Scripts\\python.exe scripts\\ukiyoe_faces.py [--drawing eyes|mouths] [--out runs/ukiyoe/faces]

writes a preview sheet: each feature as drawn (export), at a fine and a heavy line weight, and its pupil looking
round the white.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(__file__))
from ukiyoe import SRC, TAPER_TIP, Regions, _dedupe, dilate, flatten, hex_rgb  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOX_W = 2.5          # page units: a stroke this thin, closed and axis aligned, is a feature's box
TAPER_K = 3.0        # a line end tapers over this many of its line's widths (at most 35% of the line)
RES = 4              # raster pixels per page unit, for the whites
TARGETS = {          # line weight per use: the drawing's widths times this
    "ukiyoe": 1.2,   # the portraits (at ART_SIZE), the user's pick from a grid (runs/ukiyoe/faces/try): 2.2 clogs a squint
    "replay": 2.4,   # not used yet (the 3D faces are still the PNG art)
}


class Feature:
    def __init__(self, name: str, box: np.ndarray):
        self.name = name
        self.key = slug(name)                  # the art id it stands for (assets/<kind>/<id>.png, slugged)
        self.box = box                         # x0, y0, x1, y1
        self.ink: list[np.ndarray] = []
        self.width: list[float] = []
        self.walls: list[np.ndarray] = []      # white lines: close the white, never drawn
        self.pupil: tuple[np.ndarray, float] | None = None
        self.ink_order: list[int] = []         # each line's place in the drawing order
        self.solid: list = []                  # a mouth's filled shapes: (outline, rgb 0..1, place in the drawing order)
        self.white: np.ndarray | None = None   # bool raster over the box (RES per unit)
        self.room: np.ndarray | None = None    # where the pupil's centre may go
        self.free: set = set()
        self.problems: list[str] = []

    def inside(self, p: np.ndarray) -> bool:
        x0, y0, x1, y1 = self.box
        c = p.mean(0)
        return x0 <= c[0] <= x1 and y0 <= c[1] <= y1


def slug(name: str) -> str:
    """A box name or an art file's as one id: "Closed soft", "closed_soft", "half-lidded", "less wide" alike."""
    return re.sub(r"[\s_-]+", "_", name.strip().lower())


def coverage(feats, kind: str) -> tuple[list[str], list[str]]:
    """The art in assets/<kind>/ with no box yet, and boxes naming no art there."""
    art = set()
    for sub in ("", "rhubarb") if kind == "mouths" else ("",):   # the lip-sync shapes: assets/mouths/rhubarb/
        d = os.path.join(ROOT, "assets", kind, sub)
        art |= {slug(os.path.splitext(n)[0]) for n in os.listdir(d) if n.endswith(".png")}
    have = {f.key for f in feats}
    return sorted(art - have), sorted(have - art)


def parse(name: str) -> tuple[list[Feature], tuple[float, float]]:
    eyes = name.split("_")[0] in ("eyes", "faces")   # mouths, noses, eyebrows: no pupils, fills in their colour
    src = open(os.path.join(SRC, name + ".svg"), encoding="utf-8").read()
    vb = [float(x) for x in re.search(r'viewBox="([^"]+)"', src).group(1).split()]
    labels = json.load(open(os.path.join(SRC, name + ".labels.json"), encoding="utf-8"))
    boxes, ink, walls, blobs = [], [], [], []
    for n, tag in enumerate(re.findall(r"<path [^>]*>", src)):   # n: the drawing order (later on top)
        m = re.search(r' d="([^"]+)"', tag)
        if not m:
            continue
        stroke = re.search(r'stroke="(#[0-9a-fA-F]{6})"', tag)
        fill = re.search(r'fill="(#[0-9a-fA-F]{6})"', tag)
        fill_op = re.search(r'fill-opacity="([\d.]+)"', tag)
        try:
            subs = [_dedupe(np.array(s)) for s in flatten(m.group(1))]
        except ValueError:                     # letter outlines (quadratics): the names, read from the PDF instead
            continue
        subs = [s for s in subs if len(s) >= 2 and 0 <= s[:, 0].mean() <= vb[2] and 0 <= s[:, 1].mean() <= vb[3]]
        if not subs:
            continue
        if stroke:
            col = hex_rgb(stroke.group(1))
            w = float((re.search(r'stroke-width="([\d.]+)"', tag) or [0, 1])[1])
            for s in subs:
                closed = np.linalg.norm(s[0] - s[-1]) < 1e-3
                rect = closed and len(s) <= 6 and np.all((np.abs(np.diff(s, axis=0)) < 1e-3).any(1))
                if (col < 0.25).all():
                    (boxes if rect and w <= BOX_W else ink).append(s if rect and w <= BOX_W else (s, w, n))
                elif (col > 0.9).all():
                    walls.append((s, w))
        elif 'fill-rule="nonzero"' in tag:
            continue                           # letter outlines without curves ("l", "I"): shapes are evenodd
        elif fill and (not fill_op or float(fill_op.group(1)) > 0.5):
            blobs += [(s, hex_rgb(fill.group(1)), n) for s in subs]
    feats = []
    for b in boxes:
        x0, y0 = b.min(0)
        x1, y1 = b.max(0)
        names = [t for t, x, y in labels if x0 <= x <= x1 and y0 <= y <= y1]
        if [n.lower() for n in names] == ["todo"]:
            continue                           # a box still to draw (its reference beside it)
        f = Feature(" ".join(names) if names else f"unnamed_{len(feats)}", np.array([x0, y0, x1, y1]))
        if len(names) != 1:
            f.problems.append(f"{len(names)} names in the box")
        feats.append(f)
    for s, w, n in ink:
        f = next((f for f in feats if f.inside(s)), None)
        if f:
            f.ink.append(s)
            f.width.append(w)
            f.ink_order.append(n)
    for s, w in walls:
        f = next((f for f in feats if f.inside(s)), None)
        if f:
            f.walls.append(s)
    for s, rgb, n in blobs:
        f = next((f for f in feats if f.inside(s)), None)
        if f is None:
            continue
        if not eyes:
            f.solid.append((s, rgb, n))
            continue
        if not (rgb < 0.25).all():
            continue
        c = s.mean(0)
        r = float(np.linalg.norm(s - c, axis=1).mean())
        if f.pupil is not None:
            f.problems.append("more than one filled shape: the last is the pupil")
        f.pupil = (c, r)
    for f in feats:
        ends(f)
        whites(f, eyes)
    feats.sort(key=lambda f: (f.box[0] // 50, f.box[1]))
    for f in feats:
        if sum(g.key == f.key for g in feats) > 1:
            f.problems.append(f"{f.key} names more than one box")
    return feats, (vb[2], vb[3])


def ends(f: Feature) -> None:
    """Which line ends taper: all of them for now (a line running into another too). If abutting ends should
    sometimes keep their width, the rule goes here."""
    f.free = {(i, e) for i, p in enumerate(f.ink) if not closed(p) for e in (0, -1)}


def closed(p: np.ndarray) -> bool:
    """A loop (an outline round a filled shape): no ends, drawn at full width all round."""
    return len(p) > 2 and np.linalg.norm(p[0] - p[-1]) < 1e-3


def raster_lines(f: Feature, lines, widths, k: float = 1.0) -> np.ndarray:
    x0, y0, x1, y1 = f.box
    W, H = int((x1 - x0) * RES) + 1, int((y1 - y0) * RES) + 1
    im = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(im)
    for p, w in zip(lines, widths):
        q = [((x - x0) * RES, (y - y0) * RES) for x, y in p]
        d.line(q, fill=255, width=max(1, int(round(w * k * RES))), joint="curve")
        for a in (q[0], q[-1]):
            r = w * k * RES / 2
            d.ellipse((a[0] - r, a[1] - r, a[0] + r, a[1] + r), fill=255)
    return np.asarray(im) > 127


WHITE_MIN = 0.03     # an eye without a pupil (hollow): its largest closed region is the white if it is this share of
                     # the box or more (a shut eye's lids close none, or only slivers)


def whites(f: Feature, eye: bool = True) -> None:
    """The white: the region round the pupil's centre, walled by the ink (as drawn) and the white lines. An eye
    without a pupil (hollow) takes its largest closed region, if big enough; a shut eye has none."""
    if not eye:
        return
    wall = raster_lines(f, f.ink + f.walls, f.width + [1.0] * len(f.walls))
    free = ~wall
    if f.pupil is None:
        reg = Regions(free)
        ids = reg.ids
        edge = set(np.unique(np.r_[ids[0], ids[-1], ids[:, 0], ids[:, -1]]).tolist())
        area = np.bincount(ids.ravel())
        best = max((i for i in range(1, len(area)) if i not in edge), key=lambda i: area[i], default=None)
        if best is None or area[best] < WHITE_MIN * ids.size:
            return
        ys, xs = np.nonzero(ids == best)
        seed = (int(xs[0]), int(ys[0]))
    else:
        c, r = f.pupil
        seed = tuple(((c - f.box[:2]) * RES).astype(int))
        if wall[seed[1], seed[0]]:
            f.problems.append("the pupil's centre is on a line")
            return
    # flood fill (scanline)
    H, W = free.shape
    mask = np.zeros_like(free)
    stack = [seed]
    while stack:
        x, y = stack.pop()
        if mask[y, x] or not free[y, x]:
            continue
        xa = x
        while xa > 0 and free[y, xa - 1] and not mask[y, xa - 1]:
            xa -= 1
        xb = x
        while xb < W - 1 and free[y, xb + 1] and not mask[y, xb + 1]:
            xb += 1
        mask[y, xa:xb + 1] = True
        for yy in (y - 1, y + 1):
            if 0 <= yy < H:
                row = free[yy, xa:xb + 1] & ~mask[yy, xa:xb + 1]
                xs = np.flatnonzero(row & ~np.r_[False, row[:-1]])
                stack += [(xa + int(i), yy) for i in xs]
    if mask[0].any() or mask[-1].any() or mask[:, 0].any() or mask[:, -1].any():
        f.problems.append("the white reaches the box's edge: close it (ink or a white line)")
    # the white runs on under the ink (never past it), so a fill drawn under the lines leaves no gap
    f.white = mask | (dilate(mask, int(math.ceil(max(f.width) * RES / 2)) + 1) & raster_lines(f, f.ink, f.width))
    f.room = mask                            # the pupil's centre: anywhere in the white


def stroke(p: np.ndarray, width: float, free0: bool, free1: bool) -> np.ndarray:
    """A tapered stroke round polyline p (ukiyoe.stroke_polygon's, without the brush swell)."""
    seg = np.linalg.norm(np.diff(p, axis=0), axis=1)
    s = np.r_[0, np.cumsum(seg)]
    L = s[-1]
    taper = min(TAPER_K * width, 0.35 * L)
    w = np.full(len(p), width)
    for free, d in ((free0, s), (free1, L - s)):
        if free:
            u = np.clip(d / max(taper, 1e-6), 0, 1)
            w *= TAPER_TIP + (1 - TAPER_TIP) * np.sin(u * math.pi / 2) ** 0.8
    tang = np.gradient(p, axis=0)
    tang /= np.maximum(np.linalg.norm(tang, axis=1, keepdims=True), 1e-9)
    nrm = np.stack([-tang[:, 1], tang[:, 0]], 1)
    return np.concatenate([p + nrm * (w / 2)[:, None], (p - nrm * (w / 2)[:, None])[::-1]])


def render(f: Feature, k: float, gaze=None, px: float = 3, debug: bool = False, rgba: bool = False,
           down: float = 0.0) -> Image.Image:
    """The feature at line weight k (times the drawing's widths), px pixels per page unit; gaze: the pupil's centre
    offset (page units) from where it was drawn, held inside its room; down: the pupil moved that share of the way
    to the white's bottom below it (a downward look). rgba: black ink and white on a clear ground (the art the
    portraits lay on the face, ukiyoe.py), else on paper."""
    x0, y0, x1, y1 = f.box
    W, H = int((x1 - x0) * px), int((y1 - y0) * px)
    paper = (236, 226, 208)
    inkc, whitec = ((0, 0, 0, 255), (255, 255, 255, 255)) if rgba else ((20, 16, 14), (255, 255, 255))
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0)) if rgba else Image.new("RGB", (W, H), paper)
    if f.white is not None:
        wm = Image.fromarray((f.white * 255).astype(np.uint8)).resize((W, H), Image.BILINEAR)
        img.paste(whitec, (0, 0), wm)
    if f.pupil is not None:
        c, r = f.pupil
        if down and f.room is not None:
            col = f.room[:, int(np.clip(round((c[0] - x0) * RES), 0, f.room.shape[1] - 1))]
            ys = np.flatnonzero(col)
            if len(ys):
                c = np.array([c[0], c[1] + down * max(0.0, ys.max() / RES + y0 - c[1])])
        if gaze is not None:
            c = clamp(f, c + np.asarray(gaze, float))
        pm = Image.new("L", (W, H), 0)
        ImageDraw.Draw(pm).ellipse(((c[0] - r - x0) * px, (c[1] - r - y0) * px, (c[0] + r - x0) * px, (c[1] + r - y0) * px), fill=255)
        wm = Image.fromarray((f.white * 255).astype(np.uint8)).resize((W, H), Image.BILINEAR) if f.white is not None else pm
        img.paste(inkc, (0, 0), Image.fromarray(np.minimum(np.asarray(pm), np.asarray(wm))))
    if debug and f.room is not None:
        rm = Image.fromarray((f.room * 255).astype(np.uint8)).resize((W, H), Image.NEAREST)
        img.paste((120, 200, 160), (0, 0), rm.point(lambda v: 90 if v > 127 else 0))
    ss = 3
    # fills and lines in the drawing's order, so a shape drawn later covers the lines under it (a tongue over the
    # mouth's outline, teeth over the tongue's); runs of lines share one mask
    items = sorted([(n, 0, i) for i, n in enumerate(f.ink_order)] + [(n, 1, j) for j, (_, _, n) in enumerate(f.solid)])
    big, d = None, None

    def flush():
        nonlocal big, d
        if big is not None:
            img.paste(inkc, (0, 0), big.resize((W, H), Image.LANCZOS))
        big, d = None, None

    for _, kind, i in items:
        if kind == 1:
            flush()
            p, rgb, _ = f.solid[i]
            m = Image.new("L", (W * ss, H * ss), 0)
            ImageDraw.Draw(m).polygon([((x - x0) * px * ss, (y - y0) * px * ss) for x, y in p], fill=255)
            col = inkc if (rgb < 0.25).all() else tuple(int(v * 255) for v in rgb) + ((255,) if rgba else ())
            img.paste(col, (0, 0), m.resize((W, H), Image.LANCZOS))
            continue
        if big is None:
            big = Image.new("L", (W * ss, H * ss), 0)
            d = ImageDraw.Draw(big)
        p, w = f.ink[i], f.width[i]
        if closed(p):                          # round joins: a polygon offset folds at a sharp tip
            q = [((x - x0) * px * ss, (y - y0) * px * ss) for x, y in p]
            r = w * k * px * ss / 2
            d.line(q, fill=255, width=max(1, int(round(2 * r))))
            for a in q:
                d.ellipse((a[0] - r, a[1] - r, a[0] + r, a[1] + r), fill=255)
            continue
        poly = stroke(p, w * k, (i, 0) in f.free, (i, -1) in f.free)
        d.polygon([((x - x0) * px * ss, (y - y0) * px * ss) for x, y in poly], fill=255)
    flush()
    if debug:
        dd = ImageDraw.Draw(img)
        for p in f.walls:
            dd.line([((x - x0) * px, (y - y0) * px) for x, y in p], fill=(220, 60, 60), width=1)
        for i, p in enumerate(f.ink):
            for e in (0, -1):
                q = (p[e] - f.box[:2]) * px
                col = (230, 40, 40) if (i, e) in f.free else (40, 160, 60)
                dd.ellipse((q[0] - 3, q[1] - 3, q[0] + 3, q[1] + 3), outline=col)
    return img


def clamp(f: Feature, c: np.ndarray) -> np.ndarray:
    """The nearest allowed pupil centre to c."""
    if f.room is None:
        return c
    ys, xs = np.nonzero(f.room)
    pts = np.stack([xs, ys], 1) / RES + f.box[:2]
    q = (np.round((c - f.box[:2]) * RES)).astype(int)
    if 0 <= q[1] < f.room.shape[0] and 0 <= q[0] < f.room.shape[1] and f.room[q[1], q[0]]:
        return c
    return pts[np.argmin(((pts - c) ** 2).sum(1))]


def sheet(feats, name: str, out: str) -> str:
    ref = os.path.join(SRC, name + ".png")
    refim = Image.open(ref).convert("RGB") if os.path.exists(ref) else None
    px = 2
    dirs = [None, (-1, 0), (1, 0), (0, -1), (0, 1)]
    looks = any(f.pupil for f in feats)
    cols = ["as drawn (export)", "checks: ends (red tapered)" + (", pupil room (green)" if looks else ""), "ukiyo-e weight"] + (["look " + n for n in ("left", "right", "up", "down")] if looks else []) + ["replay weight"]
    cw = max(int((f.box[2] - f.box[0]) * px) for f in feats)
    ch = max(int((f.box[3] - f.box[1]) * px) for f in feats)
    S = Image.new("RGB", (len(cols) * (cw + 8) + 8, len(feats) * (ch + 26) + 30), "white")
    d = ImageDraw.Draw(S)
    for j, c in enumerate(cols):
        d.text((8 + j * (cw + 8), 8), c, fill="black")
    for i, f in enumerate(feats):
        y = 30 + i * (ch + 26)
        d.text((8, y), f.name + ("   ! " + "; ".join(f.problems) if f.problems else ""), fill=(200, 0, 0) if f.problems else "black")
        y += 14
        tiles = []
        if refim is not None:
            sx = refim.width / SIZE[0]
            tiles.append(refim.crop(tuple(int(v * sx) for v in f.box)).resize((int((f.box[2] - f.box[0]) * px), int((f.box[3] - f.box[1]) * px))))
        else:
            tiles.append(None)
        tiles.append(render(f, 1.0, px=px, debug=True))
        tiles.append(render(f, TARGETS["ukiyoe"], px=px))
        for g in dirs[1:] if looks else []:
            tiles.append(render(f, TARGETS["ukiyoe"], gaze=np.array(g) * 1e3, px=px) if f.pupil else None)
        tiles.append(render(f, TARGETS["replay"], px=px))
        for j, t in enumerate(tiles):
            if t is not None:
                S.paste(t, (8 + j * (cw + 8), y))
    path = os.path.join(out, name + "_sheet.png")
    S.save(path)
    return path


SIZE = (0.0, 0.0)

# ------------------------------------------------------------------ the portraits' face art (ukiyoe.py)

ART_SCALE = {"eyes": 1.55, "mouths": 2.0}   # the 3D art's px (its 720 frame) per drawing unit: the median over the
                                            # features both have, so the portraits keep their sizes; one per sheet,
                                            # so the drawn features keep theirs relative to each other
ART_SIZE = 1.0                              # the portraits' features this much bigger than the 3D art's: the
                                            # narrow ukiyo-e eyes read small at its size
ART_RES = 3.0                               # rendered this many times finer than the art's px
_SHEETS: dict = {}


def sheet_feature(kind: str, name: str):
    """The drawn feature for art `name` ("less wide", "closed_soft", ...) from the kind's sheet, or None."""
    if kind not in _SHEETS:
        try:
            _SHEETS[kind] = {f.key: f for f in parse(kind)[0]} if os.path.exists(os.path.join(SRC, kind + ".svg")) else {}
        except Exception as e:                 # a sheet that won't parse: the 3D art stands in
            print(f"! {kind} sheet: {e}")
            _SHEETS[kind] = {}
    return _SHEETS[kind].get(slug(name))


def feature_art(kind: str, name: str, weight: float | None = None, down: float = 0.0):
    """(RGBA float array, its px per 3D art px) for the drawn feature, or None if it isn't drawn."""
    f = sheet_feature(kind, name)
    if f is None:
        return None
    im = render(f, TARGETS["ukiyoe"] if weight is None else weight, px=ART_SCALE[kind] * ART_SIZE * ART_RES, rgba=True,
                down=down)
    return np.asarray(im).astype(float) / 255, ART_RES


# ------------------------------------------------------------------ noses and brows (ukiyoe.py), 2D only
# the `noses` sheet: one box per build and angle ("Md tq": lt / md / hv, tq three-quarter, fr front, tqb three-quarter
# from below; a three-quarter nose drawn for a face turned to the screen's right), the `eyebrows` sheet one brow per
# build ("median"), drawn for the screen-left eye (its inner end, the hook, on the right; brow_art mirrors it)
BUILD = {"light": "lt", "median": "md", "heavy": "hv"}
PLACE_RES = 4.0      # art px per page unit for the noses and brows (placed straight in image px, not the 3D art's)

# a brow's expression: (raise, tilt, arch): raised by that share of the eye's width, turned tilt degrees with the
# inner end up (worry; negative: down, a scowl), bent up in its middle by arch of its half length. The eyes' style
# sets it, the personality adds to it, and each wrestler gets a little of their own (BROW_JITTER, seeded by id)
BROW_EYES = {
    "wide": (0.10, 0, 0.04), "less_wide": (0.05, 0, 0.02), "tired_wide": (0.08, 10, 0.0),
    "beady": (0.0, 0, 0.0), "thin_beady": (0.0, -3, 0.0), "tired_beady": (0.02, 9, 0.0),
    "squint": (-0.07, -8, 0.0), "small_squint": (-0.05, -6, 0.0), "tired_squint": (-0.03, 7, 0.0),
    "glare": (-0.10, -18, -0.02), "half_lidded": (-0.04, 0, -0.03), "hollow": (0.06, 12, 0.0),
    "gyoji": (0.0, 0, 0.0), "closed_soft": (0.0, 4, 0.0), "closed_hard": (-0.08, -10, 0.0),
}
BROW_PERSONALITY = {   # (raise, tilt, arch, cock): cock raises the screen-left brow alone by that share
    "grump": (-0.04, -9, 0.0, 0.0), "worrier": (0.05, 13, 0.0, 0.0), "submissive": (0.04, 9, 0.0, 0.0),
    "showman": (0.03, -4, 0.02, 0.10), "philosopher": (0.02, 0, 0.03, 0.05), "stoic": (-0.02, 0, -0.03, 0.0),
}
BROW_JITTER = (0.03, 4.0, 0.02)


def brow_look(eyes: str, personality: str | None, wid: str | None) -> tuple[float, float, float, float]:
    """(raise, tilt, arch, cock) for a face: its eyes' style, plus its personality's, plus its own jitter."""
    r, t, a = BROW_EYES.get(slug(eyes), (0.0, 0.0, 0.0))
    pr, pt, pa, cock = BROW_PERSONALITY.get(personality or "", (0.0, 0.0, 0.0, 0.0))
    rng = np.random.default_rng([ord(ch) for ch in wid or "-"])
    jr, jt, ja = (rng.uniform(-1, 1, 3) * BROW_JITTER) if wid else (0.0, 0.0, 0.0)
    return r + pr + jr, t + pt + jt, a + pa + ja, cock


def _moved(f: Feature, fn) -> Feature:
    """A copy of f with every point through fn, its box grown round them."""
    import copy
    g = copy.copy(f)
    g.ink = [fn(p) for p in f.ink]
    g.solid = [(fn(p), rgb, n) for p, rgb, n in f.solid]
    pts = np.concatenate(g.ink + [p for p, _, _ in g.solid])
    m = 4 * max(f.width or [4.0])
    g.box = np.r_[pts.min(0) - m, pts.max(0) + m]
    g.white = g.room = None
    return g


def ink_extent(f: Feature) -> np.ndarray:
    """The feature's lines and fills' (width, height), page units."""
    pts = np.concatenate(f.ink + [p for p, _, _ in f.solid])
    return pts.max(0) - pts.min(0)


def nose_art(build: str, angle: str, weight: float | None = None, nose_set: str | None = None):
    """(RGBA, art px per page unit, (the ink's top point x, y in art px, its height in page units), (its base's centre
    x, y in art px)) or None: lines black, the skin shape drawn under them (a white fill) white. The top point is the bridge's top (the topmost ink; the middle of the tops of a front
    nose's two bridge strokes); the base is the bottom quarter of its height (tip and wings), centred across."""
    # a wrestler's own nose set (the file's "nose": thin, hog, boxer: boxes named "<set> <angle>"), else the build's
    f = (nose_set and sheet_feature("noses", f"{slug(nose_set)}_{angle}")) \
        or sheet_feature("noses", f"{BUILD.get(build, 'md')}_{angle}") or sheet_feature("noses", f"md_{angle}")
    if f is None:
        return None
    # the lines' (and dark fills') shape alone: the white skin shape under them doesn't move the bridge or base
    pts = np.concatenate(f.ink + [p for p, rgb, _ in f.solid if not (rgb > 0.9).all()])
    ext = pts.max(0) - pts.min(0)
    y0 = pts[:, 1].min()
    near = pts[pts[:, 1] < y0 + 0.12 * ext[1]]        # the tops of the bridge's strokes
    tops = [p[np.argmin(p[:, 1])] for p in f.ink if p[:, 1].min() < y0 + 0.12 * ext[1]]
    tx = float(np.mean([t[0] for t in tops])) if len(tops) else float(near[:, 0].mean())
    base = pts[pts[:, 1] > pts[:, 1].max() - 0.25 * ext[1]]
    bx, by = (base[:, 0].min() + base[:, 0].max()) / 2, base[:, 1].mean()
    im = render(f, TARGETS["ukiyoe"] if weight is None else weight, px=PLACE_RES, rgba=True)
    return (np.asarray(im).astype(float) / 255, PLACE_RES,
            ((tx - f.box[0]) * PLACE_RES, (y0 - f.box[1]) * PLACE_RES, float(ext[1])),
            ((bx - f.box[0]) * PLACE_RES, (by - f.box[1]) * PLACE_RES))


def brow_art(build: str, tilt: float, arch: float, weight: float | None = None):
    """(RGBA, art px per page unit, the brow's width in page units) or None: the build's brow turned and bent."""
    f = sheet_feature("eyebrows", build) or sheet_feature("eyebrows", "median")
    if f is None:
        return None
    pts = np.concatenate(f.ink + [p for p, _, _ in f.solid])
    c = (pts.min(0) + pts.max(0)) / 2
    L = (pts.max(0) - pts.min(0))[0] / 2
    th = math.radians(tilt)
    R = np.array([[math.cos(th), -math.sin(th)], [math.sin(th), math.cos(th)]])

    def fn(p):
        q = (p - c) * [-1, 1]                          # mirrored: now for the screen-right eye, inner end on the left
        u = q[:, 0] / L
        q = q - np.c_[np.zeros(len(q)), arch * L * (1 - np.clip(u, -1, 1) ** 2)]
        return q @ R.T + c
    g = _moved(f, fn)
    im = render(g, TARGETS["ukiyoe"] if weight is None else weight, px=PLACE_RES, rgba=True)
    q = np.concatenate(g.ink + [p for p, _, _ in g.solid])
    inner = q[np.argmin(q[:, 0])]                      # the inner end: the leftmost ink
    body = q[q[:, 0] < inner[0] + 1.5 * L * 0.8]       # the brow but its outer tail (which curls up anyway)
    drop = float(body[:, 1].max() - inner[1])           # how far it runs below its inner end, page units
    return (np.asarray(im).astype(float) / 255, PLACE_RES, float(2 * L),
            ((inner[0] - g.box[0]) * PLACE_RES, (inner[1] - g.box[1]) * PLACE_RES), drop)


def main() -> None:
    global SIZE
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--drawing", default="eyes", help="eyes, mouths (or any faces* sheet)")
    ap.add_argument("--out", default=os.path.join(ROOT, "runs", "ukiyoe", "faces"))
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    feats, SIZE = parse(args.drawing)
    for f in feats:
        p = (f"pupil r {f.pupil[1]:.1f}" if f.pupil else f"{len(f.solid)} filled" if f.solid
         else "no pupil, a white" if f.white is not None else "no pupil")
        ws = sorted(set(f.width))
        print(f"{f.key:16} {len(f.ink)} lines (widths {', '.join(f'{w:g}' for w in ws)}), {len(f.walls)} white, {p}, "
              f"{len(f.free)} ends tapered" + "".join(f"\n  ! {q}" for q in f.problems))
    kind = {"eyes": "eyes", "mouths": "mouths"}.get(args.drawing.split("_")[0])
    if kind:
        todo, extra = coverage(feats, kind)
        print(f"assets/{kind}: {len(feats) - len(extra)} drawn (todo boxes left out)" + (f"; not drawn yet: {', '.join(todo)}" if todo else "; all drawn")
              + (f"; no such art: {', '.join(extra)}" if extra else ""))
    print("wrote", sheet(feats, args.drawing, args.out))


if __name__ == "__main__":
    main()
