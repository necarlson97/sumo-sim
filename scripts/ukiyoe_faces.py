"""Face features (eyes, mouths) drawn as curves in Google Drawings: the Drive folder sumo-sim/ukiyo-e's
`eyes` and `mouths` drawings (and any `faces*` test sheet), pulled by `ukiyoe.py --pull` (the SVG, plus a PDF read for the box names into
`<name>.labels.json`: the SVG export turns text into letter outlines).

The sheet's conventions:
  - each feature sits in a box (a thin black rectangle) named by a text inside it; everything in the box is that
    feature's
  - black lines are ink; their widths are relative (a lid drawn 3x the others stays 3x, whatever the target's weight)
  - the one filled circle in an eye's box is its pupil (centre and radius); a box without one is an eye drawn shut
    (closed_soft, closed_hard) or without a pupil (hollow)
  - a box's name is its art id, slugged (`slug`: "Closed soft" is closed_soft); the run lists the assets/<kind>/ art
    not drawn yet
  - the eye white is the region the pupil sits in, closed by the ink and by white lines (never drawn)
  - in a mouth, filled black shapes are solid ink (the dark inside an open mouth); no pupil, no white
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
from ukiyoe import SRC, TAPER_TIP, _dedupe, dilate, flatten, hex_rgb  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOX_W = 1.5          # page units: a stroke this thin, closed and axis aligned, is a feature's box
TAPER_K = 3.0        # a line end tapers over this many of its line's widths (at most 35% of the line)
RES = 4              # raster pixels per page unit, for the whites
TARGETS = {          # line weight per use: the drawing's widths times this
    "ukiyoe": 0.7,
    "replay": 1.6,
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
        self.solid: list[np.ndarray] = []      # a mouth's filled shapes: solid ink (the dark inside an open mouth)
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
    art = {slug(os.path.splitext(n)[0]) for n in os.listdir(os.path.join(ROOT, "assets", kind)) if n.endswith(".png")}
    have = {f.key for f in feats}
    return sorted(art - have), sorted(have - art)


def parse(name: str) -> tuple[list[Feature], tuple[float, float]]:
    eyes = not name.startswith("mouths")
    src = open(os.path.join(SRC, name + ".svg"), encoding="utf-8").read()
    vb = [float(x) for x in re.search(r'viewBox="([^"]+)"', src).group(1).split()]
    labels = json.load(open(os.path.join(SRC, name + ".labels.json"), encoding="utf-8"))
    boxes, ink, walls, blobs = [], [], [], []
    for tag in re.findall(r"<path [^>]*>", src):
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
                    (boxes if rect and w <= BOX_W else ink).append(s if rect and w <= BOX_W else (s, w))
                elif (col > 0.9).all():
                    walls.append((s, w))
        elif fill and (not fill_op or float(fill_op.group(1)) > 0.5) and (hex_rgb(fill.group(1)) < 0.25).all():
            blobs += subs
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
    for s, w in ink:
        f = next((f for f in feats if f.inside(s)), None)
        if f:
            f.ink.append(s)
            f.width.append(w)
    for s, w in walls:
        f = next((f for f in feats if f.inside(s)), None)
        if f:
            f.walls.append(s)
    for s in blobs:
        f = next((f for f in feats if f.inside(s)), None)
        if f is None:
            continue
        if not eyes:
            f.solid.append(s)
            continue
        c = s.mean(0)
        r = float(np.linalg.norm(s - c, axis=1).mean())
        if f.pupil is not None:
            f.problems.append("more than one filled shape: the last is the pupil")
        f.pupil = (c, r)
    for f in feats:
        ends(f)
        whites(f)
    feats.sort(key=lambda f: (f.box[0] // 50, f.box[1]))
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


def whites(f: Feature) -> None:
    """The white: the region round the pupil's centre, walled by the ink (as drawn) and the white lines."""
    if f.pupil is None:
        return
    wall = raster_lines(f, f.ink + f.walls, f.width + [1.0] * len(f.walls))
    c, r = f.pupil
    seed = tuple(((c - f.box[:2]) * RES).astype(int))
    free = ~wall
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


def render(f: Feature, k: float, gaze=None, px: int = 3, debug: bool = False) -> Image.Image:
    """The feature at line weight k (times the drawing's widths), px pixels per page unit; gaze: the pupil's centre
    offset (page units) from where it was drawn, held inside its room."""
    x0, y0, x1, y1 = f.box
    W, H = int((x1 - x0) * px), int((y1 - y0) * px)
    paper = (236, 226, 208)
    img = Image.new("RGB", (W, H), paper)
    if f.white is not None:
        wm = Image.fromarray((f.white * 255).astype(np.uint8)).resize((W, H), Image.BILINEAR)
        img.paste((255, 255, 255), (0, 0), wm)
    if f.pupil is not None:
        c, r = f.pupil
        if gaze is not None:
            c = clamp(f, c + np.asarray(gaze, float))
        pm = Image.new("L", (W, H), 0)
        ImageDraw.Draw(pm).ellipse(((c[0] - r - x0) * px, (c[1] - r - y0) * px, (c[0] + r - x0) * px, (c[1] + r - y0) * px), fill=255)
        wm = Image.fromarray((f.white * 255).astype(np.uint8)).resize((W, H), Image.BILINEAR) if f.white is not None else pm
        img.paste((20, 16, 14), (0, 0), Image.fromarray(np.minimum(np.asarray(pm), np.asarray(wm))))
    if debug and f.room is not None:
        rm = Image.fromarray((f.room * 255).astype(np.uint8)).resize((W, H), Image.NEAREST)
        img.paste((120, 200, 160), (0, 0), rm.point(lambda v: 90 if v > 127 else 0))
    ss = 3
    big = Image.new("L", (W * ss, H * ss), 0)
    d = ImageDraw.Draw(big)
    for p in f.solid:
        d.polygon([((x - x0) * px * ss, (y - y0) * px * ss) for x, y in p], fill=255)
    for i, (p, w) in enumerate(zip(f.ink, f.width)):
        if closed(p):                          # round joins: a polygon offset folds at a sharp tip
            q = [((x - x0) * px * ss, (y - y0) * px * ss) for x, y in p]
            r = w * k * px * ss / 2
            d.line(q, fill=255, width=max(1, int(round(2 * r))))
            for a in q:
                d.ellipse((a[0] - r, a[1] - r, a[0] + r, a[1] + r), fill=255)
            continue
        poly = stroke(p, w * k, (i, 0) in f.free, (i, -1) in f.free)
        d.polygon([((x - x0) * px * ss, (y - y0) * px * ss) for x, y in poly], fill=255)
    ink = big.resize((W, H), Image.LANCZOS)
    img.paste((20, 16, 14), (0, 0), ink)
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


def main() -> None:
    global SIZE
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--drawing", default="eyes", help="eyes, mouths (or any faces* sheet)")
    ap.add_argument("--out", default=os.path.join(ROOT, "runs", "ukiyoe", "faces"))
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    feats, SIZE = parse(args.drawing)
    for f in feats:
        p = f"pupil r {f.pupil[1]:.1f}" if f.pupil else f"{len(f.solid)} filled" if f.solid else "no pupil"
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
