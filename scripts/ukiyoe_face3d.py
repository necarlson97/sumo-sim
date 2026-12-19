"""The drawn faces (Drive `eyes`, `mouths`, `eyebrows`: ukiyoe_faces.py) for the 3D replay faces (face.gd with
`--faces=ukiyoe`), a trial: written to assets/ukiyoe_face/, beside the 3D art, which they don't replace.

    .venv\\Scripts\\python.exe scripts\\ukiyoe_face3d.py [--weight 1.6]

Every eye and mouth lands in the 3D art's 720 x 720 face frame where that art's own feature sits (its alpha centre;
an eye without 3D art takes beady's), at ukiyoe_faces.ART_SCALE (the drawn features' size against the 3D art's), so
face.gd lays them on its patches as it lays the art:
  eyes/<id>.png    R the lines, G the white, B the pupil's room (where its centre may go), A lines or white; drawn
                   for the image-left eye (the wrestler's right), as the 3D art is; the pupil itself is drawn by the
                   shader (face_ukiyoe.gdshader) from faces.json, masked by the white, under the lines
  mouths/<id>.png  the mouth as drawn: black lines and dark fills, white teeth, its coloured fills
  noses/<key>.png  a front nose (the noses sheet's `fr` boxes: per build, lt_fr / md_fr / hv_fr, and the sets, thin_fr
                   ...) placed as the portraits place it: its bridge's top between the eyes at the top of beady's eye
                   (NOSE_TOP), its bottom NOSE_BOTTOM of the way down to flat's mouth; lines black, its skin shape white
  brows/<build>.png  a brow as drawn on its own small canvas (the image-left eye's: inner end on the right), which
                   the shader turns, bends and raises about its inner end
faces.json: per eye its pupil (centre, radius, frame px) and its room's outline (to hold the pupil in) and its top edge, per brow its
inner end, length and underside (its own px; face_ukiyoe.gd brow_clear keeps it over the eye), where the brows sit in the frame, and per wrestler (roster and prior) their brow's
build and resting look (ukiyoe_faces.brow_look: raise, tilt, arch, cock), and their nose (their own set's, else
their build's).
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ukiyoe  # noqa: E402
import ukiyoe_faces as uf  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets", "ukiyoe_face")
FRAME = 720
SS = 2                      # rendered this many times finer, then shrunk to the frame
BROW_PX = 4.0               # a brow's own px per page unit
WEIGHT = 1.6               # line weight: the portraits' 1.2 a little heavier, the faces being small on screen (2.4 clogs)
# where the brows sit, in the frame, as the portraits place them (ukiyoe.py nose_and_brows) for an eye the 3D art's
# size (EYE_CANON 230 x 115 frame px): the inner end BROW_GAP of the eye's width out from the face's middle, over the
# bridge's top (NOSE_TOP eye half heights over the eyes' line) by BROW_RAISE of the width
EYE_W, EYE_HH = ukiyoe.EYE_CANON[0], ukiyoe.EYE_CANON[1] / 2


def centre(rgba: np.ndarray) -> np.ndarray:
    a = rgba[..., 3]
    yy, xx = np.mgrid[0:a.shape[0], 0:a.shape[1]]
    return np.array([(a * (xx + 0.5)).sum(), (a * (yy + 0.5)).sum()]) / max(a.sum(), 1e-9)


def art_centre(kind: str, key: str) -> np.ndarray:
    f = os.path.join(ROOT, "assets", kind, key.replace("_", " ") + ".png")
    if not os.path.exists(f):
        f = os.path.join(ROOT, "assets", kind, key + ".png")
    if not os.path.exists(f):
        f = os.path.join(ROOT, "assets", kind, {"eyes": "beady", "mouths": "flat"}[kind] + ".png")
    return centre(np.asarray(Image.open(f).convert("RGBA")).astype(float) / 255)


def into_frame(layers: list[Image.Image], src_c: np.ndarray, dst_c: np.ndarray) -> list[np.ndarray]:
    """Each layer (same size, SS px per frame px) pasted on an SS-fine frame with its point src_c on dst_c (frame
    px), then shrunk to the frame: float arrays."""
    out = []
    off = np.round(dst_c * SS - src_c).astype(int)
    for im in layers:
        big = Image.new(im.mode, (FRAME * SS, FRAME * SS), 0)
        big.paste(im, (int(off[0]), int(off[1])))
        out.append(np.asarray(big.resize((FRAME, FRAME), Image.LANCZOS)).astype(float) / 255)
    return out, off


def export_eye(f, weight: float) -> dict:
    px = uf.ART_SCALE["eyes"] * SS
    whole = uf.render(f, weight, px=px, rgba=True)                 # as the portraits see it: places it
    c = centre(np.asarray(whole).astype(float) / 255)
    g = copy.copy(f)
    g.white, g.pupil = None, None
    ink = uf.render(g, weight, px=px, rgba=True).split()[3]          # the lines alone: their coverage
    W, H = whole.size
    def mask(m):
        return Image.fromarray(((m if m is not None else np.zeros((1, 1), bool)) * 255).astype(np.uint8)).resize((W, H), Image.BILINEAR)
    white = mask(f.white)
    room = mask(f.room).point(lambda v: 255 if v > 127 else 0)
    dst = art_centre("eyes", f.key)
    (ink_a, white_a, room_a), off = into_frame([ink, white, room], c, dst)
    rgba = np.stack([ink_a, white_a, room_a, np.maximum(ink_a, white_a)], -1)
    Image.fromarray((rgba * 255).round().astype(np.uint8), "RGBA").save(os.path.join(OUT, "eyes", f.key + ".png"))
    to_frame = lambda p: ((np.asarray(p, float) - f.box[:2]) * px + off) / SS
    info = {}
    if f.pupil is not None:
        pc, r = f.pupil
        info["pupil"] = [*map(float, to_frame(pc)), float(r * px / SS)]
    if f.room is not None and f.room.any():
        ring = f.room & ~(np.roll(f.room, 1, 0) & np.roll(f.room, -1, 0) & np.roll(f.room, 1, 1) & np.roll(f.room, -1, 1))
        ys, xs = np.nonzero(ring)
        pts = np.stack([xs + 0.5, ys + 0.5], 1) / uf.RES + f.box[:2]
        q = to_frame(pts)
        keep = np.unique(np.round(q / 3).astype(int), axis=0, return_index=True)[1]   # ~3 px apart
        info["room"] = np.round(q[np.sort(keep)], 1).tolist()
    info["top"] = outline(rgba[..., 3], top=True)
    return info


def outline(alpha: np.ndarray, top: bool, x0: int = 0, x1: int | None = None, step: int = 6) -> list:
    """[x, y] every `step` px across x0..x1: the topmost (or bottom-most) y where `alpha` is over half, for the brows'
    clearance over the eyes (face_ukiyoe.gd brow_clear)."""
    out = []
    for x in range(max(0, x0), min(alpha.shape[1], x1 if x1 is not None else alpha.shape[1]), step):
        ys = np.nonzero(alpha[:, x] > 0.5)[0]
        if ys.size:
            out.append([x, int(ys[0] if top else ys[-1])])
    return out


def export_mouth(f, weight: float) -> None:
    px = uf.ART_SCALE["mouths"] * SS
    whole = uf.render(f, weight, px=px, rgba=True)
    c = centre(np.asarray(whole).astype(float) / 255)
    (arr,), _ = into_frame([whole], c, art_centre("mouths", f.key))
    Image.fromarray((arr * 255).round().astype(np.uint8), "RGBA").save(os.path.join(OUT, "mouths", f.key + ".png"))


def export_brow(build: str, weight: float) -> dict | None:
    f = uf.sheet_feature("eyebrows", build)
    if f is None:
        return None
    im = uf.render(f, weight, px=BROW_PX, rgba=True)                 # as drawn: the image-left eye's brow
    a = np.asarray(im).astype(float) / 255
    pts = np.concatenate(f.ink + [p for p, _, _ in f.solid])
    inner = pts[np.argmax(pts[:, 0])]                                 # the inner end: the rightmost ink
    outer = pts[np.argmin(pts[:, 0])]
    Image.fromarray((a * 255).round().astype(np.uint8), "RGBA").save(os.path.join(OUT, "brows", build + ".png"))
    ix, length = (inner[0] - f.box[0]) * BROW_PX, (inner[0] - outer[0]) * BROW_PX
    ink = a[..., 3] * (1.0 - a[..., :3].mean(-1))                      # as the shader draws it
    return {"inner": ((inner - f.box[:2]) * BROW_PX).round(1).tolist(), "size": list(im.size),
            "length": float(length), "bottom": outline(ink, False, int(ix - length) - 2, int(ix) + 3, max(1, int(length / 32)))}


def export_nose(key: str, weight: float) -> bool:
    """The nose box `key` ("md_fr") in the frame, as the portraits place a front nose (ukiyoe.py nose_and_brows)."""
    build, angle = key.rsplit("_", 1)
    got = uf.nose_art(build, angle, weight=weight, nose_set=build) if uf.sheet_feature("noses", key) else None
    if got is None:
        return False
    art, res, (tx, ty, h), _ = got
    ec, mc = art_centre("eyes", "beady"), art_centre("mouths", "flat")
    top = ec[1] - EYE_HH * ukiyoe.NOSE_TOP
    bottom = ec[1] + (mc[1] - ec[1]) * ukiyoe.NOSE_BOTTOM
    s = (bottom - top) / (h * res) * SS               # SS-fine frame px per art px
    im = Image.fromarray((art * 255).round().astype(np.uint8), "RGBA")
    im = im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))), Image.LANCZOS)
    (arr,), _ = into_frame([im], np.array([tx, ty]) * s, np.array([FRAME / 2, top]))
    # centred on the face by its whole shape: the anchor (the bridge's top) is off the middle on some drawings
    xs = np.nonzero(arr[..., 3].max(axis=0) > 0.15)[0]
    if xs.size:
        arr = np.roll(arr, round(FRAME / 2 - (xs[0] + xs[-1] + 1) / 2), axis=1)
    Image.fromarray((arr * 255).round().astype(np.uint8), "RGBA").save(os.path.join(OUT, "noses", key + ".png"))
    return True


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--weight", type=float, default=WEIGHT, help="line weight (the drawing's widths times)")
    args = ap.parse_args()
    for d in ("eyes", "mouths", "brows", "noses"):
        os.makedirs(os.path.join(OUT, d), exist_ok=True)
    meta = {"frame": FRAME, "eyes": {}, "mouths": [], "brows": {}, "noses": [], "wrestlers": {}}
    eyes, _ = uf.parse("eyes")
    for f in eyes:
        meta["eyes"][f.key] = export_eye(f, args.weight)
        print(f"eye   {f.key:14} " + ("pupil r %.1f" % meta["eyes"][f.key]["pupil"][2] if "pupil" in meta["eyes"][f.key] else "shut"))
    mouths, _ = uf.parse("mouths")
    for f in mouths:
        export_mouth(f, args.weight)
        meta["mouths"].append(f.key)
    print(f"mouths: {', '.join(meta['mouths'])}")
    for build in ukiyoe.TEMPLATE_BODIES:
        got = export_brow(build, args.weight)
        if got:
            meta["brows"][build] = got
    print(f"brows: {', '.join(meta['brows'])}")
    for f in uf.parse("noses")[0]:
        if f.key.endswith("_fr") and export_nose(f.key, args.weight):
            meta["noses"].append(f.key)
    print(f"noses: {', '.join(meta['noses'])}")
    # the brows' place in the frame (the image-left one; the other mirrored): over an eye centred where beady's is
    ec = art_centre("eyes", "beady")
    top = ec[1] - EYE_HH * ukiyoe.NOSE_TOP
    meta["brow_place"] = {"inner": [FRAME / 2 - ukiyoe.BROW_GAP * EYE_W, top - ukiyoe.BROW_RAISE * EYE_W],
                          "eye_w": EYE_W}
    from sumo.interview import load_personalities, personality_of
    table = load_personalities()
    for w in ukiyoe.roster() + ukiyoe.prior():
        build = ukiyoe.nearest_template(ukiyoe.TEMPLATE_BODIES, w.get("weight_kg", 155.6))
        pers = personality_of(w, table)
        look = uf.brow_look(w.get("eyes") or "beady", pers, w["id"])
        own = uf.slug(w["nose"]) + "_fr" if w.get("nose") else ""
        nose = own if own in meta["noses"] else uf.BUILD.get(build, "md") + "_fr"
        meta["wrestlers"][w["id"]] = {"build": build, "personality": pers, "nose": nose,
                                      "brow": [round(float(v), 4) for v in look]}
    json.dump(meta, open(os.path.join(OUT, "faces.json"), "w"), indent=1)
    print("wrote", OUT, f"({len(meta['wrestlers'])} wrestlers)")


if __name__ == "__main__":
    main()
