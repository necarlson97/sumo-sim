"""The crowd banzuke: the whole roster as one ukiyo-e mass (spike, all 2D, Python only).

After the Meiji group prints of a whole banzuke (docs/ukiyoe.md): every wrestler drawn by scripts/ukiyoe.py
(the pose's template nearest their weight), packed into one rectangle in rows, top ranks in the front row at the
bottom and the rest stacked up behind, each row jittered off any grid. Bodies may hide each other; heads may not:
figures are placed front to back, each moved about its spot until its head and its name box land on paper that
no figure already placed (in front of it) covers, then drawn back to front.

Names: a small box in a pale tint of the stable's hue on the shoulder away from the face, the shikona kanji stacked
in it; along the top the same boxes in rank order, each with the English name under it, a word a column, letters
stacked, at most HEADER_STACK times the box's height.

    .venv\\Scripts\\python.exe scripts\\ukiyoe_crowd.py [--drawing salt] [--per-row 6] [--seed 1]
        [--refresh] [--procs 6]

Figures are rendered once per wrestler into runs/ukiyoe/crowd/<pose>/figures/ (an RGBA cutout and its head),
again only when the drawings, ukiyoe.py or the wrestler's file change, or with --refresh. Writes
runs/ukiyoe/crowd/<pose>/crowd.png.
"""
from __future__ import annotations

import argparse
import colorsys
import json
import math
import os
import sys
import time
from multiprocessing import Pool

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(__file__))
import ukiyoe as U  # noqa: E402

ROOT = U.ROOT
OUT = os.path.join(ROOT, "runs", "ukiyoe", "crowd")
FONT_KANJI = os.path.join(ROOT, "godot_viewer", "fonts", "YujiSyuku-Regular.ttf")
FONT_LATIN = FONT_KANJI                # Yuji Syuku's Latin, as the English banzuke

FIG_SCALE = 1.2        # pixels per drawing unit for the crowd's figures
RENDER_SCALE = 3.0     # rendered at the portraits' scale, then shrunk (lower, gaps in the drawing open and fills leak)
ROW_STEP = 0.30        # rows rise by this share of a front figure's height (about head and shoulders)
DEPTH_SHRINK = 0.97    # each row back is this much smaller
SLOT = 0.58            # figures in a row this share of a figure's width apart
JITTER = (0.22, 0.25)  # a figure's spot wanders up to this share of the slot (x) / row step (y) either way
HEAD_GUARD = 1.12      # the head kept clear out to this many head radii
TAG_W = 0.78           # name box width, head radii
TAG_CHAR = 0.68        # name box height per kanji, head radii
TAG_AT = (-0.80, 0.15) # name box's top right corner from the head's centre, head radii (the face turns right)
HEADER_STACK = 4.0     # the English under a header box: at most this many box heights
ENG_COL_GAP = 0.15     # the gap between one name's two English columns, in letter sizes (names stand apart)
ENG_BOLD = 0.045       # the English's bold: an ink stroke this share of the letter size
FRAME = 40             # px of paper round the mass
INK = U.hex_rgb(U.INK)


def stable_tint(stable: str) -> tuple:
    """A pale tint of the stable's hue (the name boxes)."""
    try:
        hue = json.load(open(os.path.join(ROOT, "data", "stables", stable + ".json"), encoding="utf-8"))["hue"]
    except (OSError, KeyError):
        hue = 0.1
    r, g, b = colorsys.hls_to_rgb(hue, 0.86, 0.55)
    return tuple(int(round(v * 255)) for v in (r, g, b))


def rank_key(w: dict) -> tuple:
    r = w.get("rank")
    if not r:
        return (9, 99, True, w["id"])
    return ("YOSKM".index(r[0]), int(r[1:-1]), r[-1] == "W", w["id"])


# ------------------------------------------------------------------ figures (one worker per process)

_T: dict = {}


def _load(pose: str) -> None:
    """The pose's templates, as ukiyoe.main loads them."""
    tpl = U.templates(pose)
    loaded = {}
    for v, name in tpl.items():
        dr = U.Drawing(os.path.join(U.SRC, name + ".svg"))
        pts = np.concatenate(dr.ink + dr.walls + [a[None] for a, _ in dr.seeds] + [o for _, o in dr.ovals])
        skin = U.Skin(dr, pts)
        top = min(float(p[:, 1].min()) for p in dr.ink)
        loaded[v] = (dr, skin, (dr.ground - top) / U.TEMPLATE_BODIES[v][0])
    _T["pose"], _T["loaded"] = pose, loaded
    _T["per_cm"] = loaded.get("median", next(iter(loaded.values())))[2]


def _figure(args) -> tuple[str, float]:
    w, png, meta = args
    t0 = time.time()
    v = U.nearest_template(_T["loaded"], w["weight_kg"])
    dr, skin, own = _T["loaded"][v]
    pose = U.body_pose(dr, w["height_cm"], w["weight_kg"], ref=U.TEMPLATE_BODIES[v], unit=_T["per_cm"] / own)
    s = RENDER_SCALE
    img, lab = U.render(dr, skin, pose, U.looks(w), s, np.random.default_rng(abs(hash(w["id"])) % 2 ** 32), [], [])
    # the head, from the posed lines as render() poses them
    joints, widths = pose
    pad = np.array([U.PAD * dr.size[0], U.PAD * dr.size[1]])
    allpts = skin.apply(joints, widths) + pad
    counts = np.cumsum([0] + [len(p) for p in dr.ink])
    lines = dr.pin_ends([allpts[counts[i]:counts[i + 1]] for i in range(len(dr.ink))])
    c, R = U.head_circle(lines, joints["spine"][-1] + pad, joints["spine"][-2] + pad)
    # the cutout: everything filled, plus the outline's outer half (dark pixels just outside), by darkness
    a = np.asarray(img).astype(float) / 255
    body = lab != 0
    lum = a.mean(2)
    paper = U.hex_rgb(U.PAPER).mean()
    ink_a = np.clip((paper - lum) / (paper - INK.mean()), 0, 1)
    alpha = np.where(body, 1.0, np.where(U.dilate(body, int(math.ceil(3 * s))), ink_a, 0.0))
    ys, xs = np.where(alpha > 0.02)
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    rgba = np.dstack([np.asarray(img)[y0:y1, x0:x1], (alpha[y0:y1, x0:x1] * 255).astype(np.uint8)])
    k = FIG_SCALE / RENDER_SCALE
    fig = Image.fromarray(rgba, "RGBA")
    # shrink with premultiplied alpha, so the cut edge doesn't pick up the paper round it
    _shrink(fig, k).save(png)
    json.dump({"template": v, "head": [(c[0] * s - x0) * k, (c[1] * s - y0) * k, R * s * k],
               "ground": ((dr.ground + pad[1]) * s - y0) * k, "centre": ((dr.centre + pad[0]) * s - x0) * k},
              open(meta, "w"))
    return w["id"], time.time() - t0


def _shrink(im: Image.Image, k: float) -> Image.Image:
    a = np.asarray(im).astype(float) / 255
    pm = Image.fromarray((np.dstack([a[..., :3] * a[..., 3:], a[..., 3]]) * 255).round().astype(np.uint8), "RGBA")
    pm = pm.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    b = np.asarray(pm).astype(float) / 255
    rgb = b[..., :3] / np.maximum(b[..., 3:], 1e-6)
    return Image.fromarray((np.dstack([np.clip(rgb, 0, 1), b[..., 3]]) * 255).round().astype(np.uint8), "RGBA")


def figures(pose: str, roster: list[dict], refresh: bool, procs: int) -> dict[str, tuple[Image.Image, dict]]:
    out = os.path.join(OUT, pose, "figures")
    os.makedirs(out, exist_ok=True)
    srcs = [os.path.join(U.SRC, n + ".svg") for n in U.templates(pose).values()]
    stamp = max(os.path.getmtime(p) for p in srcs + [U.__file__])     # not this file: layout edits keep figures
    todo = []
    for w in roster:
        png, meta = os.path.join(out, w["id"] + ".png"), os.path.join(out, w["id"] + ".json")
        wf = os.path.join(ROOT, "data", "wrestlers", w["id"] + ".json")
        if refresh or not os.path.exists(meta) or os.path.getmtime(meta) < max(stamp, os.path.getmtime(wf)):
            todo.append((w, png, meta))
    if todo:
        print(f"rendering {len(todo)} figures on {min(procs, len(todo))} processes")
        t0 = time.time()
        with Pool(min(procs, len(todo)), initializer=_load, initargs=(pose,)) as pool:
            for wid, dt in pool.imap_unordered(_figure, todo):
                print(f"  {wid:<22} {dt:.1f} s")
        print(f"  {time.time() - t0:.0f} s")
    return {w["id"]: (Image.open(os.path.join(out, w["id"] + ".png")).convert("RGBA"),
                      json.load(open(os.path.join(out, w["id"] + ".json")))) for w in roster}


# ------------------------------------------------------------------ name boxes

def kanji_box(text: str, tint: tuple, w: int, char_h: int) -> Image.Image:
    """The shikona kanji stacked in a pale box with an ink rule round it."""
    n = max(len(text), 1)
    h = char_h * n + int(char_h * 0.35)
    box = Image.new("RGBA", (w, h), tint + (255,))
    d = ImageDraw.Draw(box)
    d.rectangle([0, 0, w - 1, h - 1], outline=tuple(int(v * 255) for v in INK) + (255,), width=max(1, w // 22))
    font = ImageFont.truetype(FONT_KANJI, int(min(w * 0.78, char_h * 0.92)))
    y = int(char_h * 0.18)
    for ch in text:
        l, t, r, b = d.textbbox((0, 0), ch, font=font)
        d.text(((w - (r - l)) / 2 - l, y + (char_h - (b - t)) / 2 - t), ch, font=font, fill=U.INK)
        y += char_h
    return box


def name_columns(name: str) -> list[str]:
    """The English name's words as at most two columns: three or more words join (a space between) where the two
    columns come out most even."""
    words = name.upper().replace("-", " ").split()
    if len(words) <= 2:
        return words
    best = min(range(1, len(words)), key=lambda k: max(len(" ".join(words[:k])), len(" ".join(words[k:]))))
    return [" ".join(words[:best]), " ".join(words[best:])]


def english_stack(name: str, w: int, max_h: int) -> Image.Image:
    """The English name in at most two columns side by side (left to right), letters stacked, bold (an ink
    stroke round each letter, as Yuji Syuku has no bold); the columns close together (ENG_COL_GAP of a letter),
    the size chosen so the longest column fits max_h and both fit w."""
    cols = name_columns(name)
    longest = max(len(c) for c in cols)
    pitch = 1.0                                              # letter pitch down a column, in sizes
    size = max(6, min(int(max_h / (longest * pitch)), int(w / (len(cols) + ENG_COL_GAP * (len(cols) - 1)))))
    font = ImageFont.truetype(FONT_LATIN, size)
    stroke = max(1, round(size * ENG_BOLD))
    col_w = size * (1 + ENG_COL_GAP)
    img = Image.new("RGBA", (w, int(size * pitch * longest) + 2 * stroke + 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x0 = w / 2 - col_w * (len(cols) - 1) / 2
    for i, col in enumerate(cols):
        x = x0 + i * col_w
        for j, ch in enumerate(col):
            if ch == " ":
                continue
            l, t, r, b = d.textbbox((0, 0), ch, font=font)
            d.text((x - (r - l) / 2 - l, stroke + j * size * pitch - t + (size - (b - t)) / 2), ch, font=font,
                   fill=U.INK, stroke_width=stroke, stroke_fill=U.INK)
    return img


# ------------------------------------------------------------------ the crowd

def crowd(pose: str, per_row: int, seed: int, refresh: bool, procs: int) -> None:
    roster = sorted(U.roster(), key=rank_key)
    figs = figures(pose, roster, refresh, procs)
    rng = np.random.default_rng(seed)
    fig_h = float(np.median([m["ground"] for _, m in figs.values()]))
    fig_w = float(np.median([im.width for im, _ in figs.values()]))
    rows = [roster[i:i + per_row] for i in range(0, len(roster), per_row)]
    slot = SLOT * fig_w
    width = int(slot * per_row + fig_w * 0.2)
    M = int(fig_w)                                           # working margin: the edge figures stay whole
    row_step = ROW_STEP * fig_h
    # the canvas: the front row's feet at the bottom, the back row's heads near the top
    H = int(fig_h + row_step * (len(rows) - 1) + fig_h * 0.15)
    W = width + 2 * M
    covered = np.zeros((H, W), bool)
    placed = []                                              # front to back
    for ri, row in enumerate(rows):
        k = DEPTH_SHRINK ** ri
        ground = H - fig_h * 0.04 - row_step * ri
        # odd rows sit half a slot over, and short rows are centred
        x_first = M + width / 2 - slot * (len(row) - 1) / 2 + (slot * 0.5 if ri % 2 else 0) * (len(row) == per_row)
        order = sorted(range(len(row)), key=lambda i: abs(i - (len(row) - 1) / 2))   # middle out
        for i in order:
            w = row[i]
            im, m = figs[w["id"]]
            hx, hy, hr = (v * k for v in m["head"])
            gx, gy = m["centre"] * k, m["ground"] * k
            n = max(len(w.get("shikona_kanji") or "?"), 1)
            tag_w, tag_h = TAG_W * hr, TAG_CHAR * hr * n + 0.35 * TAG_CHAR * hr
            best = None
            for attempt in range(300):
                spread = 1 + attempt / 60                    # widen the search the longer it fails
                dx = rng.uniform(-1, 1) * JITTER[0] * slot * spread
                dy = rng.uniform(-1, 1) * JITTER[1] * row_step * spread
                ox = x_first + i * slot + dx - gx            # the cutout's top left
                oy = ground + dy - gy
                c = (ox + hx, oy + hy)
                tx1, ty0 = c[0] + TAG_AT[0] * hr, c[1] + TAG_AT[1] * hr
                if c[1] - hr * HEAD_GUARD < 0 or not (M <= c[0] < M + width):
                    continue
                g = hr * HEAD_GUARD
                wx0, wy0 = max(int(min(c[0] - g, tx1 - tag_w)), 0), max(int(c[1] - g), 0)
                wx1, wy1 = min(int(c[0] + g) + 1, W), min(int(max(c[1] + g, ty0 + tag_h)) + 1, H)
                win = covered[wy0:wy1, wx0:wx1]
                yy, xx = np.ogrid[wy0:wy1, wx0:wx1]
                need = ((xx - c[0]) ** 2 + (yy - c[1]) ** 2 <= g * g) | \
                    ((xx >= tx1 - tag_w) & (xx < tx1) & (yy >= ty0) & (yy < ty0 + tag_h))
                clash = int((win & need).sum())
                score = clash * 10 + math.hypot(dx / slot, dy / row_step)
                if best is None or score < best[0]:
                    best = (score, ox, oy, c, (tx1 - tag_w, ty0))
                if clash == 0 and attempt > 20:
                    break
            score, ox, oy, c, tag_at = best
            if score >= 10:
                print(f"  ! {w['id']}: head or name box partly covered ({int(score // 10)} px)")
            sim = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
            a = np.asarray(sim)[..., 3] > 128
            x0, y0 = int(round(ox)), int(round(oy))
            ys, xs = np.nonzero(a)
            ys, xs = ys + y0, xs + x0
            ok = (ys >= 0) & (ys < H) & (xs >= 0) & (xs < W)
            covered[ys[ok], xs[ok]] = True
            placed.append((w, sim, (x0, y0), c, hr, tag_at, (int(tag_w), int(TAG_CHAR * hr))))
    # draw back to front on paper, then the name boxes (which nothing covers)
    paper = Image.new("RGBA", (W, H), U.PAPER)
    for w, sim, at, *_ in reversed(placed):
        paper.alpha_composite(sim, at) if at[0] >= 0 and at[1] >= 0 else paper.alpha_composite(
            sim.crop((max(-at[0], 0), max(-at[1], 0), sim.width, sim.height)), (max(at[0], 0), max(at[1], 0)))
    for w, sim, at, c, hr, tag_at, (tw, ch) in placed:
        box = kanji_box(w.get("shikona_kanji") or "?", stable_tint(w["stable"]), tw, ch)
        paper.alpha_composite(box, (int(tag_at[0]), int(tag_at[1])))
    top_head = min(c[1] - hr * HEAD_GUARD for _, _, _, c, hr, _, _ in placed)
    cols_used = np.nonzero(covered.any(0))[0]
    mass = paper.crop((int(cols_used.min()), max(int(top_head) - FRAME, 0), int(cols_used.max()) + 1, H))
    width, H = mass.size

    # the header: every name box in rank order, the English under each
    col = width / len(roster)
    hb_w = int(col * 0.78)
    hb_ch = int(hb_w / TAG_W * TAG_CHAR)
    boxes = [kanji_box(w.get("shikona_kanji") or "?", stable_tint(w["stable"]), hb_w, hb_ch) for w in roster]
    box_h = max(b.height for b in boxes)
    stacks = [english_stack(w["shikona"], hb_w, int(HEADER_STACK * b.height)) for w, b in zip(roster, boxes)]
    head_h = max(b.height + 8 + s.height for b, s in zip(boxes, stacks)) + 16
    sheet = Image.new("RGBA", (width + 2 * FRAME, head_h + H + 3 * FRAME), U.PAPER)
    for i, (b, s) in enumerate(zip(boxes, stacks)):
        x = FRAME + int((i + 0.5) * col - hb_w / 2)
        sheet.alpha_composite(b, (x, FRAME))
        sheet.alpha_composite(s, (FRAME + int((i + 0.5) * col - s.width / 2), FRAME + b.height + 8))
    top = FRAME * 2 + head_h
    sheet.paste(mass, (FRAME, top))
    out = os.path.join(OUT, pose)
    sheet.convert("RGB").save(os.path.join(out, "crowd.png"))
    print("wrote", os.path.relpath(os.path.join(out, "crowd.png"), ROOT), sheet.size)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--drawing", default="salt", help="the pose (its templates)")
    ap.add_argument("--per-row", type=int, default=6)
    ap.add_argument("--seed", type=int, default=1, help="the jitter's seed")
    ap.add_argument("--refresh", action="store_true", help="render every figure again")
    ap.add_argument("--procs", type=int, default=6)
    args = ap.parse_args()
    crowd(args.drawing, args.per_row, args.seed, args.refresh, args.procs)


if __name__ == "__main__":
    main()
