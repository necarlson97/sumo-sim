"""Ukiyo-e portrait backgrounds: a bokashi sky in the stable's hue, stylised clouds, a brushed ground.

Built like a woodblock print, all in 2D (numpy + PIL), seeded off the wrestler so each portrait has
its own clouds:

    paper   warm cream with fibre speckle (the clouds are paper left bare)
    sky     one block printed with a bokashi: ink dense at the top, wiped to nothing at SKY_FADE of
            the height; ink colour from the stable's hue (data/stables/<id>.json "hue", a turn) at
            SKY_INK lightness / chroma in OKLab, laid over the paper multiplicatively (inks stack)
    clouds  kumo: 2-4 tiers of long rounded bars (capsules) stacked and offset, smooth-unioned, so
            the sky reaches in between tiers as tongues with round tips; usually one entering from
            each side, part-cut by the block edge
    ground  2-3 dry-brush strokes along the bottom: gently humped tops, ends breaking into
            horizontal streaks
    print   every block stops short of the paper's edge by a rough margin (MARGIN), its edge
            nicked by fine noise; the baren's rubbing leaves curly paper-coloured worms and a
            faint weave in the ink

    .venv\\Scripts\\python.exe scripts\\ukiyoe_bg.py [--wrestlers extremes|all|id,..]
        [--size 1122x1402] [--seed N]

Writes runs/ukiyoe/bg/<wrestler>.png and sheet.png (next to reference.webp, the print it imitates).
`background(w, (W, H))` is what the portrait script calls.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.join(os.path.dirname(__file__), "..")
OUT = os.path.join(ROOT, "runs", "ukiyoe", "bg")

PAPER = (226, 194, 151)          # sRGB, measured off the reference's bare paper
SKY_INK = (0.34, 0.062)          # OKLab lightness, chroma of the sky ink at full strength
SKY_FADE = 0.83                  # share of the height where the sky's bokashi has wiped to nothing
SKY_CURVE = 1.7                  # the bokashi: ink 1 - t ** SKY_CURVE (t = 1 at SKY_FADE): holds, then wipes
GROUND_INK = (0.50, 0.035, 65)   # OKLab lightness, chroma, hue (degrees): a warm grey
EDGE_RAG = 3.0                   # px (at 1122 wide): the fine ragged fibre of the block's edge
MARGIN = 0.013                   # share of the short side: bare paper round every block
EDGE_ROUGH = 0.0045              # share of the short side: how far the block edge wanders
WORMS = 0.28                     # how much the baren's curly worms lift the ink
WORMS_DARK = 0.18                # and how much ink pools along the others
CLOUD_CLOSE = 0.35               # cloud smoothing: the closing disc's radius, in tier half heights
CLOUD_RAG = 5.0                  # px (at 1122 wide): the disc the cloud's ragged edge is cut from (bigger: rougher)
SS = 2                           # cloud supersampling
PAPER_GRAIN = 0.12               # the squiggles darkening bare paper (the clouds)
WEAVE = 0.17                    # the faint grid in the ink


# ------------------------------------------------------------------ colour

def srgb_to_lin(c):
    c = np.asarray(c, float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def lin_to_srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def oklab_to_lin(L, a, b):
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b
    l, m, s = l_ ** 3, m_ ** 3, s_ ** 3
    return np.array([4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
                     -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
                     -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s])


def lin_to_oklab(c):
    r, g, b = c
    l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    l, m, s = np.cbrt(l), np.cbrt(m), np.cbrt(s)
    return np.array([0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
                     1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
                     0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s])


def oklch(L, C, hue_rad):
    return np.clip(oklab_to_lin(L, C * math.cos(hue_rad), C * math.sin(hue_rad)), 0, 1)


def stable_hue_rad(turn: float) -> float:
    """The OKLab hue of the stable's hue turn (an HSV hue, as Style.gd reads it)."""
    import colorsys
    rgb = srgb_to_lin(colorsys.hsv_to_rgb(turn % 1.0, 0.8, 0.9))
    lab = lin_to_oklab(rgb)
    return math.atan2(lab[2], lab[1])


# ------------------------------------------------------------------ noise

def value_noise(H: int, W: int, cell: float, rng) -> np.ndarray:
    """Smooth noise in 0..1 with features about `cell` pixels across (a bicubic-upsampled grid)."""
    gh, gw = int(H / cell) + 4, int(W / cell) + 4
    g = rng.random((gh, gw)).astype(np.float32)
    img = Image.fromarray(g, "F").resize((int(gw * cell), int(gh * cell)), Image.BICUBIC)
    ox, oy = int(rng.integers(0, int(cell) + 1)), int(rng.integers(0, int(cell) + 1))
    return np.clip(np.asarray(img)[oy:oy + H, ox:ox + W], 0, 1)


def fbm(H, W, cell, rng, octaves=3):
    out, amp, tot = np.zeros((H, W), np.float32), 1.0, 0.0
    for _ in range(octaves):
        out += amp * value_noise(H, W, max(cell, 1.5), rng)
        tot += amp
        amp *= 0.5
        cell /= 2
    return out / tot


def noise_1d(n: int, cell: float, rng) -> np.ndarray:
    return value_noise(1, n, cell, rng)[0] * 2 - 1


# ------------------------------------------------------------------ the print's texture

def squiggles(H, W, rng, scale) -> np.ndarray:
    """The baren's grain: a dense field of tiny curly worms, -1 (paper showing through) .. +1 (ink pooled)."""
    def curls(cell, k, width):
        # contour lines of smooth noise, drawn `width` px wide everywhere (distance to the contour is about
        # |sin(k n)| / (k |grad n|)), so flat spots don't fill in as blobs
        n = value_noise(H, W, cell, rng)
        gy, gx = np.gradient(n)
        dist = np.abs(np.sin(n * k)) / (k * np.hypot(gx, gy) + 1e-6)
        return np.clip(1 - dist / width, 0, 1)
    return curls(5 * scale, 20.0, 0.8 * scale) * 0.8 - curls(5 * scale, 20.0, 0.9 * scale)


def baren(H, W, rng, scale) -> np.ndarray:
    """Ink coverage left by the baren (can pass 1 where ink pooled): the worms and a faint weave."""
    sq = squiggles(H, W, rng, scale)
    yy, xx = np.mgrid[0:H, 0:W]
    p = 11.25 * scale
    weave = (0.5 + 0.5 * np.sin(xx * 2 * np.pi / p)) * (0.6 + 0.4 * np.sin(yy * 2 * np.pi / p))
    patchy = value_noise(H, W, 30 * scale, rng)                         # the rubbing was uneven
    cov = 1 + np.where(sq < 0, WORMS * (0.6 + 0.8 * patchy), WORMS_DARK) * sq - WEAVE * weave
    return np.clip(cov, 0, 1.5)


def block_edge(H, W, rng, scale) -> np.ndarray:
    """1 inside the printed area, a rough margin of bare paper round it."""
    s = min(H, W)
    m, r = MARGIN * s, EDGE_ROUGH * s
    yy, xx = np.mgrid[0:H, 0:W]
    inside = np.ones((H, W), bool)
    for axis, n, other in ((0, W, H), (1, H, W)):
        for far in (False, True):
            wob = m + r * (0.45 * noise_1d(n, 140 * scale, rng) + 0.35 * noise_1d(n, 28 * scale, rng)) \
                + EDGE_RAG * scale * (0.6 * noise_1d(n, 5 * scale, rng) + 0.4 * noise_1d(n, 2 * scale, rng))
            # the odd chip out of the block's edge: a small rounded bite, not a one-pixel scratch
            half = max(int(3 * scale), 2)
            bump = np.sqrt(np.clip(1 - (np.arange(-half, half + 1) / half) ** 2, 0, 1))
            chips = np.convolve((rng.random(n) < 0.002) * rng.uniform(0.5, 1.2, n), bump, mode="same")
            wob = wob + np.minimum(chips, 2.0) * r
            if axis == 0:
                v = yy if not far else (H - 1 - yy)
                inside &= v > wob[None, :]
            else:
                v = xx if not far else (W - 1 - xx)
                inside &= v > wob[:, None]
    return inside.astype(np.float32)


# ------------------------------------------------------------------ shapes

def capsule_sdf(px, py, a, b, r):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    t = np.clip(((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy + 1e-9), 0, 1)
    return np.hypot(px - ax - t * dx, py - ay - t * dy) - r


def smin(a, b, k):
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0, 1)
    return b + (a - b) * h - k * h * (1 - h)


def cone_sdf(px, py, a, b, ra, rb):
    """A rounded cone from a (radius ra) to b (radius rb); approximate, fine for gentle tapers."""
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    t = np.clip(((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy + 1e-9), 0, 1)
    return np.hypot(px - ax - t * dx, py - ay - t * dy) - (ra + (rb - ra) * t)


def lens_sdf(px, py, c, a, b, tip=1.5):
    """A horizontal lens: an ellipse (half length a, half height b) sharpened toward its ends (`tip` < 2);
    roughly a distance in pixels near its edge."""
    q = (np.abs(px - c[0]) / a) ** tip + (np.abs(py - c[1]) / b) ** 2
    return (np.sqrt(q) - 1) * b


def cloud_mask(H, W, rng, scale, side: str, y_centre: float, r: float) -> np.ndarray:
    """One kumo: 3-6 lenses of mixed sizes stacked so they only just overlap, each offset sideways from the last,
    some with a smaller lens running on past their tip; joined by a closing (the smoothing: wedges of sky
    between them end round), then its edge roughened like the block's. "left" / "right" root it past that edge
    of the block (the tiers reaching in), "free" floats it."""
    n = int(rng.integers(3, 7))
    bs = r * rng.uniform(0.5, 1.1, n) * (3.5 / n) ** 0.5  # each tier's half height (more tiers: smaller ones)
    ys = np.zeros(n)
    for k in range(1, n):
        ys[k] = ys[k - 1] + (bs[k - 1] + bs[k]) * rng.uniform(0.72, 0.9)   # just overlapping
    ys += y_centre - ys.mean()
    reach = rng.uniform(2.5, 10, n) * r * (0.5 + bs / r) / 1.3            # smaller lenses reach less far
    reach[rng.integers(0, n)] *= 1.3                      # one tier reaches furthest
    parts = []                                            # (centre, half length, half height, tip)
    d = 1 if side == "left" else -1
    root = -0.01 * W if side == "left" else 1.01 * W
    cx = W * rng.uniform(0.25, 0.75)
    for k in range(n):
        tip = rng.uniform(1.2, 1.55)
        if side == "free":
            half = reach[k] * 0.45
            c = cx + rng.uniform(-0.35, 0.35) * reach[k]
            ends = [(c - half, -1), (c + half, 1)]
        else:
            tip_x = root + d * reach[k]
            half = reach[k] * rng.uniform(0.6, 0.75)      # its far end out at tip_x, its near end past the edge
            c = tip_x - d * half
            ends = [(tip_x, d)]
        parts.append(((c, ys[k]), half, bs[k], tip))
        for end_x, e in ends:                             # sometimes a smaller lens runs on past the tip
            if rng.random() < 0.35:
                b2 = bs[k] * rng.uniform(0.45, 0.75)
                a2 = b2 * rng.uniform(2.0, 4.0)
                parts.append(((end_x + e * a2 * rng.uniform(0.55, 0.8), ys[k] + rng.uniform(-0.4, 0.4) * bs[k]),
                              a2, b2, rng.uniform(1.2, 1.55)))
    pad = 2 * r + CLOUD_RAG * scale * 3
    x0 = int(max(min(p[0][0] - p[1] for p in parts) - pad, 0))
    x1 = int(min(max(p[0][0] + p[1] for p in parts) + pad, W))
    y0 = int(max(min(p[0][1] - p[2] for p in parts) - pad, 0))
    y1 = int(min(max(p[0][1] + p[2] for p in parts) + pad, H))
    mask = np.zeros((H, W), np.float32)
    if x1 <= x0 or y1 <= y0:
        return mask
    # worked at SS x the resolution, so the hard edges come out antialiased
    h, w = y1 - y0, x1 - x0
    py, px = (np.mgrid[0:h * SS, 0:w * SS].astype(np.float32) + 0.5) / SS - 0.5
    py += y0
    px += x0
    dist = None
    for c, a, b, tip in parts:
        di = lens_sdf(px, py, c, a, b, tip)
        dist = di if dist is None else np.minimum(dist, di)
    # the smoothing: a closing (grow by a disc, shrink back) joins the lenses and fills any indent narrower than
    # the disc, leaving a round end where it stops, as the ink outlines' opening rounds thin parts
    solid = closing(dist < 0, CLOUD_CLOSE * r * SS)
    # then a cut edge, not a compass line: the shape's edge moved in and out by ragged noise at two scales
    # (the block edge's look), by thresholding a disc average of it off its middle
    rad = CLOUD_RAG * scale * SS
    soft = _disc_mean(solid, rad)
    rag = (0.5 * value_noise(h * SS, w * SS, 30 * scale * SS, rng) + 0.3 * value_noise(h * SS, w * SS, 6 * scale * SS, rng)
           + 0.2 * value_noise(h * SS, w * SS, 2 * scale * SS, rng)) - 0.5
    cut = soft > 0.5 + 0.8 * rag
    m = cut.reshape(h, SS, w, SS).mean((1, 3))
    # a tip pinched off by the roughening would leave a stray dot: keep only the cloud's main piece
    mask[y0:y1, x0:x1] = m * _largest(m > 0.5)
    return mask


def _disc_mean(b: np.ndarray, rad: float) -> np.ndarray:
    """The share of a disc of radius `rad` (px) round each pixel that boolean image b covers, by FFT."""
    k = int(math.ceil(rad))
    yy, xx = np.mgrid[-k:k + 1, -k:k + 1]
    disc = (xx * xx + yy * yy <= rad * rad).astype(np.float32)
    H, W = b.shape
    fh, fw = H + 2 * k + 1, W + 2 * k + 1
    conv = np.fft.irfft2(np.fft.rfft2(b.astype(np.float32), (fh, fw)) * np.fft.rfft2(disc, (fh, fw)), (fh, fw))
    return conv[k:k + H, k:k + W] / disc.sum()


def _disc_hits(b: np.ndarray, rad: float) -> np.ndarray:
    """Where a disc of radius `rad` centred there covers any of boolean image b (a dilation)."""
    k = int(math.ceil(rad))
    area = float((np.mgrid[-k:k + 1, -k:k + 1] ** 2).sum(0).__le__(rad * rad).sum())
    return _disc_mean(b, rad) * area > 0.5


def closing(b: np.ndarray, rad: float) -> np.ndarray:
    """Morphological closing of boolean image b by a disc: gaps and indents narrower than 2 rad fill in."""
    if rad < 1:
        return b
    k = int(math.ceil(rad)) + 1
    pad = np.pad(b, k, mode="edge")                       # what runs off the crop carries on, not stops
    grown = _disc_hits(pad, rad)
    return ~_disc_hits(~grown, rad)[k:-k, k:-k]


def _largest(b: np.ndarray) -> np.ndarray:
    """The largest 4-connected piece of boolean image b, grown 1 px to keep its antialiased rim."""
    H, W = b.shape
    lab = np.zeros((H, W), np.int32)
    best, best_n, cur = 0, 0, 0
    for y0, x0 in zip(*np.nonzero(b)):
        if lab[y0, x0]:
            continue
        cur += 1
        stack, n = [(y0, x0)], 0
        lab[y0, x0] = cur
        while stack:
            y, x = stack.pop()
            n += 1
            for yy, xx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                if 0 <= yy < H and 0 <= xx < W and b[yy, xx] and not lab[yy, xx]:
                    lab[yy, xx] = cur
                    stack.append((yy, xx))
        if n > best_n:
            best, best_n = cur, n
    keep = lab == best
    grown = keep.copy()
    grown[1:] |= keep[:-1]; grown[:-1] |= keep[1:]; grown[:, 1:] |= keep[:, :-1]; grown[:, :-1] |= keep[:, 1:]
    return grown.astype(np.float32)


def ground_mask(H, W, rng, scale) -> np.ndarray:
    """2-3 overlapping strokes along the bottom: each a low lens, humped on top and running out to a point at
    each end, with dry-brush slivers at the ends and the odd paper streak through it."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    mask = np.zeros((H, W), np.float32)
    fibre = np.asarray(Image.fromarray(value_noise(H, W // 12 + 2, 1.0, rng), "F").resize((W, H), Image.BILINEAR))
    n = int(rng.integers(2, 4))
    # where strokes hand over, kept apart so no stroke is a short stub
    cuts = (np.array([rng.uniform(0.35, 0.65)]) if n == 2 else np.array([rng.uniform(0.28, 0.4), rng.uniform(0.6, 0.72)])) * W
    edges = [-0.02 * W, *cuts, 1.02 * W]
    bottom = H * 0.992 + noise_1d(W, 40 * scale, rng)[None, :] * H * 0.003
    for i in range(n):
        a = edges[i] - rng.uniform(0.04, 0.14) * W
        b = edges[i + 1] + rng.uniform(0.04, 0.14) * W
        thick = H * rng.uniform(0.08, 0.10)
        peak = rng.uniform(0.35, 0.65)
        u = (xx - a) / (b - a)
        # a hump peaking at `peak`, running down to the bottom at both ends
        v = np.where(u < peak, (peak - u) / peak, (u - peak) / (1 - peak))     # 0 at the peak, 1 at the ends
        dome = np.sqrt(np.clip(1 - v ** 2, 0, 1)) ** 0.8
        top = bottom - thick * dome + noise_1d(W, 300 * scale, rng)[None, :] * H * 0.004
        body = (yy > top) & (yy < bottom) & (u > 0) & (u < 1)
        mask = np.maximum(mask, body.astype(np.float32))
        # dry slivers flicking out past each end, along the top
        for end, dirn in ((a, -1), (b, 1)):
            for _ in range(int(rng.integers(1, 4))):
                y = bottom.mean() - thick * rng.uniform(0.05, 0.4)
                ln = W * rng.uniform(0.02, 0.07)
                x_in = end - dirn * W * rng.uniform(0.0, 0.08)
                xa, xb = sorted((x_in, x_in + dirn * ln))
                w = H * rng.uniform(0.002, 0.005)
                sl = capsule_sdf(xx, yy, (xa, y), (xb, y + dirn * rng.uniform(-1, 1) * w), w)
                mask = np.maximum(mask, np.clip(0.5 - sl, 0, 1))
    # paper left bare where the brush skipped: a thin streak or two, mostly low
    for _ in range(int(rng.integers(1, 3))):
        y = H * rng.uniform(0.96, 0.985)
        xa = W * rng.uniform(0.3, 0.6)
        sl = cone_sdf(xx, yy, (xa, y), (xa + W * rng.uniform(0.04, 0.09), y + H * 0.001), H * 0.0022, H * 0.0006)
        mask = np.minimum(mask, np.clip(sl + 0.5, 0, 1))
    return mask * (0.75 + 0.25 * (fibre > 0.3))


# ------------------------------------------------------------------ the whole background

def wrestler_seed(w: dict | None, extra: int = 0) -> int:
    key = (w or {}).get("id", "none") + f"/{extra}"
    return int.from_bytes(hashlib.sha256(key.encode()).digest()[:4], "little")


def stable_hue(w: dict | None) -> float:
    sid = (w or {}).get("stable")
    f = os.path.join(ROOT, "data", "stables", f"{sid}.json")
    if sid and os.path.exists(f):
        return float(json.load(open(f, encoding="utf-8")).get("hue", 0.6))
    return 0.6


def background(w: dict | None, size=(1122, 1402), seed: int = 0) -> Image.Image:
    """The background for wrestler `w` (a roster dict), size (W, H); `seed` varies it."""
    W, H = size
    rng = np.random.default_rng(wrestler_seed(w, seed))
    scale = min(W, H) / 1122
    paper = srgb_to_lin(np.array(PAPER) / 255)
    img = np.ones((H, W, 3), np.float32) * paper
    # paper fibre
    img *= (1 + 0.035 * (fbm(H, W, 3 * scale, rng, 2) - 0.5) + 0.02 * (rng.random((H, W)) - 0.5)
            - PAPER_GRAIN * np.clip(squiggles(H, W, rng, scale), 0, 1))[..., None]

    # sky: bokashi from the top, clouds left bare
    sky_ink = oklch(*SKY_INK, stable_hue_rad(stable_hue(w)))
    transmit = np.clip(sky_ink / paper, 0.02, 1)                      # what a full layer of ink lets through
    t = np.clip(np.arange(H) / (SKY_FADE * H), 0, 1)
    dens = 1 - t ** SKY_CURVE
    # the bokashi's wipe isn't ruler-straight: its fade wanders a little across the block
    dens = np.clip(dens[:, None] + (value_noise(H, W, 260 * scale, rng) - 0.5) * 0.10 * np.sin(np.pi * t)[:, None],
                   0, 1)
    clouds = np.zeros((H, W), np.float32)
    sides = ["left", "right"]
    rng.shuffle(sides)
    plan = [(sides[0], rng.uniform(0.30, 0.45)), (sides[1], rng.uniform(0.50, 0.62))]
    if rng.random() < 0.3:
        plan.append(("free", rng.uniform(0.12, 0.22)))
    for side, yc in plan:
        clouds = np.maximum(clouds, cloud_mask(H, W, rng, scale, side, yc * H, H * rng.uniform(0.020, 0.026)))
    edge = block_edge(H, W, rng, scale)
    sky_cov = dens * (1 - clouds) * edge * baren(H, W, rng, scale)
    img *= transmit[None, None, :] ** sky_cov[..., None]

    # ground: its own block, over the sky
    g_ink = oklch(GROUND_INK[0], GROUND_INK[1], math.radians(GROUND_INK[2]))
    g_transmit = np.clip(g_ink / paper, 0.02, 1)
    g_cov = ground_mask(H, W, rng, scale) * block_edge(H, W, rng, scale) * baren(H, W, rng, scale)
    img *= g_transmit[None, None, :] ** g_cov[..., None]
    return Image.fromarray((lin_to_srgb(img) * 255).round().astype(np.uint8))


# ------------------------------------------------------------------ CLI

def main() -> None:
    sys.path.insert(0, os.path.dirname(__file__))
    from ukiyoe import pick
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--wrestlers", default="extremes")
    ap.add_argument("--size", default="1122x1402")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    W, H = (int(v) for v in args.size.split("x"))
    os.makedirs(OUT, exist_ok=True)
    tiles = []
    for w in pick(args.wrestlers):
        img = background(w, (W, H), args.seed)
        img.save(os.path.join(OUT, f"{w['id']}.png"))
        tiles.append((w, img))
        print(f"  {w['id']:<22} {w.get('stable', '?')}")
    ref = os.path.join(OUT, "reference.webp")
    if os.path.exists(ref):
        tiles.insert(0, ({"shikona": "reference"}, Image.open(ref).convert("RGB").resize((W, H))))
    k = 0.4
    tw, th = int(W * k), int(H * k)
    sheet = Image.new("RGB", (tw * len(tiles), th + 30), (245, 240, 230))
    d = ImageDraw.Draw(sheet)
    for i, (w, img) in enumerate(tiles):
        sheet.paste(img.resize((tw, th), Image.LANCZOS), (i * tw, 0))
        d.text((i * tw + 6, th + 4), f"{w.get('shikona', w.get('id'))}  {w.get('stable', '')}", fill=(40, 35, 30),
               font=ImageFont.load_default(size=16))
    sheet.save(os.path.join(OUT, "sheet.png"))
    print("wrote", os.path.relpath(OUT, ROOT))


if __name__ == "__main__":
    main()
