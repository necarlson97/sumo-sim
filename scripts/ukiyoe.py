"""Ukiyo-e portraits from a 2D line drawing, fitted to each wrestler's body (spike).

The drawings live in the Google Drive folder sumo-sim/ukiyo-e (Google Drawings), traced over a
reference print. Drawing conventions (see docs/ukiyoe.md):

    black line, width W     ink line, weight W; free ends taper, ends that meet a line stay full
    red polyline            a bone chain, its vertices the joints: the spine (pelvis -> chest ->
                            neck -> head), each arm (shoulder -> elbow -> wrist -> knuckles) and
                            each leg (hip -> knee -> ankle -> toe); told apart by position, either
                            direction
    blue line               a fill boundary, never printed
    yellow / green oval     an eye / the mouth: the face art is laid on it (EYE_CANON / MOUTH_CANON)
    small filled circle     a region seed: a preset colour picks a material (MATERIALS: magenta or
                            orange skin, cyan mawashi, black hair, white background); any other
                            colour is a region printed in that colour (light grey salt)
    anything else           ignored (the reference image, and anything off the page: spare copies)

A pose comes in up to three drawings, <pose>_light, <pose>_median and <pose>_heavy, each drawn for one
roster body (TEMPLATE_BODIES: the lightest, the median, the heaviest wrestler). Each wrestler is fitted
from the template nearest their weight, so no body is stretched further than halfway to the next one.

Every point of the drawing is skinned to the bones (weights by distance in units of each bone's
own half width, measured off the ink). A wrestler's drawing scales lengths by height and each
bone's widths by its girth for its weight per height (body.py's BUILD_LEAN / BUILD_MASSIVE against the template's body); arms
and legs move out with the shoulders and hips. Then the ink is drawn as tapered strokes, and the
colour blocks are flood-filled from the ink (each free end bridged to a line within 2 CLOSE), each
printed slightly off register.

    .venv\\Scripts\\python.exe scripts\\ukiyoe.py [--pull] [--drawing salt | salt_median]
        [--wrestlers extremes | all | id,id] [--seed [VARIANT:]X,Y=material ...] [--scale 3]

--pull fetches every drawing in the Drive folder as SVG into runs/ukiyoe/src/ (through .venv-voice,
which has the Drive client). --drawing names a pose (its templates) or one drawing. Writes
runs/ukiyoe/<pose>/: <wrestler>.png, sheet.png (each labelled with its template), check_<variant>.png
(bones, the skinning's dominant bone per point, ends: green snapped, blue joined, red free).

--export [--wrestlers all|id,..] [--procs 6] writes the Godot portrait's pictures (ukiyoe_portrait.gd) instead:
data/ukiyoe/<id>.png (each wrestler in their personality's pose, POSE_FOR, on a clear background) and
data/ukiyoe/meta.json; the background is drawn in Godot (ukiyoe_bg.gd / ukiyoe_bg.gdshader).

--gyoji top|all|ID,.. [--drawing POSE] draws gyoji (data/gyoji.json; top: today's four most senior) from Drive's
ukiyo-e/gyoji drawings (no bones, drawn at GYOJI_CM; seeds: cyan robe, blue its secondary shade, orange skin, red
gunbai; unseeded regions robe) into runs/ukiyoe/gyoji/<pose>/, or with --export data/ukiyoe/gyoji/ (docs/ukiyoe.md
"Gyoji").

The replay's look pass is printed in (look_grade, flush_core): skin and robes deepen toward the feet, a wrestler's
skin flushes toward the hands and feet; --look K scales both (0 off, to compare).
"""
from __future__ import annotations

import argparse
import colorsys
import glob
import json
import math
import itertools
import os
import re
import subprocess
import sys
import time
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import sumo  # noqa: E402,F401  (full-speed cores, OpenBLAS threads)
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter, ImageFont  # noqa: E402

from sumo.body import BUILD_LEAN, BUILD_MASSIVE  # noqa: E402
from sumo.config import PopulationConfig  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
SRC = os.path.join(ROOT, "runs", "ukiyoe", "src")
OUT = os.path.join(ROOT, "runs", "ukiyoe")
DRIVE_FOLDER = "ukiyo-e"

INK_W = 1.5          # drawing units, a width-1 line
TAPER = 14.0         # drawing units, a free end's taper (at most 35% of the line)
TAPER_TIP = 0.12     # share of the width left at a free end's tip
SNAP = 3.0           # drawing units: an end this near another line is moved onto it
JOINED = 0.75        # drawing units: an end this near another line counts as meeting it
CLOSE = 4.0          # drawing units: a free end bridges a gap up to twice this to the nearest line, for the fills
LINE_SMOOTH = 3.0    # cm of standing height: an ink line's bone weights smoothed along it (Gaussian sigma; Skin)
SHARP = 6.0          # skinning: weight ~ (distance / half width) ** -SHARP
# the head zone (Skin): an ellipse round the cranium circle, in its radii: half width across, half length down the
# head's axis, its centre this far down from the circle's (to take in the jaw and chin); all head inside, none past
# the last (that many times the ellipse), a blend between
HEAD_ZONE = (1.3, 1.6, 0.25, 1.3)
REACH = 15.0         # skinning: drawing units, the most a bone's pull spreads past its flesh per unit
ROOT_SHORT = 0.75    # a 4-point limb chain whose end bone is under this share of the other end's: that end is the hand / foot
MIN_BONE = 8         # bone points closer than this (a doubled click) merge
PAD = 0.15           # share of the drawing's width (each side) and height (on top) added round the page
FACE_YAW = 0.45      # rad, how far the drawn heads turn toward the viewer's right (three-quarter-ish)
FACE_PITCH = 0.12    # rad, nodding down
FACE_HALF = 0.78     # the face art's half width in head radii (face.gd HALF_SIZE is 0.7; a little bigger on these heads)
FACE_DROP = 0.12     # head radii the face sits below the cranium circle's centre
EYE_CANON = (230.0, 115.0)     # art px the oval's width / height stand for: the image-left eye's opening
MOUTH_CANON = (250.0, 120.0)   # a small mouth's
EYE_SCALE = 1.4                # the eyes drawn this much bigger than their ovals (the ovals give placement and
MOUTH_SCALE = 1.2              # relative size between drawings), the mouth this much
FACE_FIT_TOL = 0.12  # head radii: a ray's hit this far off the circle (an ear, the jaw) is left out of the fit
MISREG = 0.5         # drawing units, each colour block's register offset

PAPER = "#efe5cf"
INK = "#26211d"
BG = "#c9ccc4"
ANON_DARK = 0.72      # the unknown figure's face in shadow: how far toward the ink
ANON_END = 0.12       # where the shadow ends, a share of the way from the chin (0) to the crown (1)
ANON_FADE = 0.48      # how far above that it is at full strength (a share of chin to crown)
UNKNOWN = {"id": "unknown", "shikona": "Unknown", "height_cm": 183.5, "weight_kg": 155.6, "ukiyoe_pose": "humble",
           "anon": True}     # the anonymous portrait (ukiyoe_portrait.gd UNKNOWN): the median body, humble, faceless
MEMPHIS_SKIN = ["#ffc98b", "#ffab8a", "#f78f9b", "#e48dc6", "#b896ea",
                "#8fa2f2", "#6fb6e6", "#5fc4c0", "#6fc79a"]          # Style.MEMPHIS_SKIN
SKIN_TO_PAPER = 0.35  # the Memphis skin mixed this far toward the paper
BELT_TO_PAPER = 0.10
# a seed's fill colour (as drawn) -> material; the nearest one wins
MATERIALS = [("mawashi", "#00ffff"), ("hair", "#000000"), ("bg", "#ffffff"), ("skin", "#ff00ff"),
             ("skin", "#ff9900")]
BASE = ["bg", "skin", "mawashi", "hair"]   # label order; seeds of other colours follow, as "#rrggbb"

# the body each template of a pose is drawn for (roster wrestlers: lightest, median, heaviest)
TEMPLATE_BODIES = {"light": (180.0, 131.7),       # bulging_iguana
                   "median": (183.5, 155.6),      # the roster's median
                   "heavy": (188.5, 235.6)}       # gilded_throne

# how tall each pose stands (head top to ground) as a share of standing height: each drawing is put on
# UNIT_PER_CM by it, so a pose can be drawn at any size on any page; a pose not listed stands tall (1.0)
POSE_STAND = {"salt": 1.0, "crouched": 0.65, "philosopher": 1.0, "chiri": 0.70, "humble": 0.96, "flex": 0.70, "thinking": 1.0,
              "rushing": 0.75, "stargazing": 1.0, "crossed": 1.0, "nauseous": 0.60, "rigid": 1.0, "ceremonial": 0.68,
              "flex_light": 0.88}   # a template in a posture of its own: its own share
# a pose whose head is bowed: (squash, gaze): the face art's height times squash (foreshortened), the pupils moved
# gaze of the way down to the bottom of the eye's white (looking down)
POSE_FACE = {"humble": (0.8, 0.85)}
UNIT_PER_CM = 3.0       # drawing units per cm of standing height, once a drawing is normalised
STAND_PER_BONE = 1.233  # standing height / (leg + spine bone length), from the salt templates: a cross-check
BG_GROW = 4.0           # a background seed's region may grow this much over its area as drawn, else (a pocket of
                        # air a heavier body closed, its seed now in the body) the seed is dropped
BONE_TOL = 0.10         # only (the bones are clicked loosely, +-5%): warn past this share off the pose's
CANVAS = (1080, 1440)   # the portraits' size, every wrestler on one scale and ground
GROUND_AT = 0.96        # the ground line, as a share of the canvas height down
TALLEST_AT = 0.90       # the roster's tallest wrestler, standing, reaches this share of the canvas height
HEIGHT_TOL = 0.03       # warn when a figure's measured height is off what it should be by more than this

# gyoji (data/gyoji.json; sumo/gyoji.py): drawings in Drive's ukiyo-e/gyoji (runs/ukiyoe/src/gyoji/), no bones: drawn
# once at GYOJI_CM, no body fitting. Seeds: cyan the robe, blue its secondary shade (the viewer's pattern colour,
# gyoji.robe_shades), orange skin, red the gunbai, black hair (an eboshi); a region with no seed is robe
GYOJI_DIR = "gyoji"
GYOJI_POSE = "hold_forward"   # the default (--gyoji without --drawing), and any seat's whose pose isn't drawn yet
# the top four's poses by seat (the export's, without --drawing): each stands off a corner of the crowd banzuke
# (ukiyoe_crowd.gd CORNERS: seat 0 front right, 1 front left, 2 back right, 3 back left), mirrored there to face in
GYOJI_SEAT_POSES = ["hold_forward", "start_wide", "hold_up", "start_horizontal"]
GYOJI_FACING: dict[str, int] = {}     # a pose's facing (-1 screen left, 1 right), where the figure's reach misleads
GYOJI_CM = 168.0              # every gyoji's standing height
GYOJI_STAND = {"hold_forward": 1.0, "start_wide": 0.70, "hold_up": 0.79, "start_horizontal": 0.74}   # POSE_STAND for gyoji poses (crouches: by
# their cranium against hold_forward's, drawn at one head size)
GYOJI_NOSE = "thin"           # every gyoji's nose set (ukiyoe_faces.py)
SLIVER = 3                    # px: an unseeded region no wider than twice this may take its neighbours' material
POCKET_CM2 = 12.0             # a gyoji's unseeded region smaller than this takes the material it borders most
GYOJI_TOP = 4                 # --gyoji top: today's most senior four
GYOJI_EXPORT = os.path.join(ROOT, "data", "ukiyoe", "gyoji")

# girth key per bone segment: spine (pelvis->chest, chest->neck, neck->head), arm, leg
SPINE_KEYS = ["abdomen", "chest", None]
ARM_KEYS = ["upper_arm", "forearm", None]
LEG_KEYS = ["thigh", "shin", "foot"]


# ------------------------------------------------------------------ colour

def hex_rgb(h: str) -> np.ndarray:
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], float) / 255


# The replay's look pass (look.gdshaderinc): each figure deepens toward its bottom in OKLab (the gradient) and a
# wrestler's skin turns pinker toward the hands and feet (the flush). Read from project.godot's look_* globals, so the
# portraits follow the viewer's tuning; printed only on these blocks (the gyoji's pattern, drawn in Godot, follows the
# same gradient in ukiyoe_figure.gdshader)
GRADED = ("skin", "robe", "robe2")
# Style.FLUSH_CORE: how far out a limb's bone runs, root to end, per segment (upper arm / thigh, forearm / shin,
# hand / foot); past the last segment's end it keeps rising to 1 by FLUSH_PAST of that segment's length
FLUSH_CORE = [(0.0, 0.45), (0.45, 0.9), (1.0, 1.0)]
FLUSH_PAST = 0.22
# drawing units: for the flush alone the lines are this much thicker, closing gaps up to twice this (the fills close
# only a free end's, CLOSE's), so a fist drawn in open strokes still bounds its flush; the print keeps the gaps
FLUSH_CLOSE = float(os.environ.get("UKIYOE_FLUSH_CLOSE", "8"))
FLUSH_OVER = 0.6     # a limb's part hides the parts behind it inside this share of its half width (flush_core),
                     # easing back to its edge
FLUSH_SHARE = 0.2    # a bone counts in a region (flush_core) when this share of its length runs through it


def _look_globals() -> dict[str, list[float]]:
    out = {"look_grad": [-0.04, 0.12, -0.07, 1.6], "look_grad_k": [1.5],
           "look_flush": [0.025, 0.006, -0.008, 1.5], "look_flush_k": [1.0]}
    try:
        txt = open(os.path.join(ROOT, "godot_viewer", "project.godot"), encoding="utf-8").read()
    except OSError:
        return out
    for k in out:
        m = re.search(rf'^{k}=\{{\s*"type":\s*"\w+",\s*"value":\s*(?:Vector4\()?([-\d.,\s]+)\)?\s*\}}', txt, re.M)
        if m:
            out[k] = [float(v) for v in m.group(1).split(",") if v.strip()]
    return out


LOOK = _look_globals()
LOOK_K = float(os.environ.get("UKIYOE_LOOK", "1"))    # --look: both scaled (0 off), to compare


def srgb_to_linear(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


_M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929], [0.2119034982, 0.6806995451, 0.1073969566],
                [0.0883024619, 0.2817188376, 0.6299787005]])
_M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468], [1.9779984951, -2.4285922050, 0.4505937099],
                [0.0259040371, 0.7827717876, -0.8086757660]])


def oklab(rgb: np.ndarray) -> np.ndarray:
    """sRGB (..., 3) -> OKLab (look_oklab, from sRGB)."""
    return np.cbrt(srgb_to_linear(rgb) @ _M1.T) @ _M2.T


def from_oklab(lab: np.ndarray) -> np.ndarray:
    return linear_to_srgb((np.asarray(lab) @ np.linalg.inv(_M2).T) ** 3 @ np.linalg.inv(_M1).T)


def look_grade(rgb: np.ndarray, t: np.ndarray, core: np.ndarray | None = None) -> np.ndarray:
    """sRGB colours (..., 3) as the look pass would leave them: t (...) how far down the figure (0 its top, 1 its
    bottom), core (...) how far out toward a hand or foot (the flush), or None."""
    g, gk = LOOK["look_grad"], LOOK["look_grad_k"][0] * LOOK_K
    lab = oklab(rgb)
    k = gk * np.clip(t, 0, 1) ** g[3]
    turn = g[2] * k
    c, s = np.cos(turn), np.sin(turn)
    a, b = lab[..., 1].copy(), lab[..., 2].copy()
    lab[..., 1] = (c * a - s * b) * (1 + g[1] * k)
    lab[..., 2] = (s * a + c * b) * (1 + g[1] * k)
    lab[..., 0] += g[0] * k
    if core is not None:
        f, fk = LOOK["look_flush"], LOOK["look_flush_k"][0] * LOOK_K
        kf = fk * np.clip(core, 0, 1) ** f[3]
        lab[..., 0] += f[2] * kf
        lab[..., 1] += f[0] * kf
        lab[..., 2] += f[1] * kf
    return from_oklab(lab)


def mix(a, b, t):
    return np.asarray(a) * (1 - t) + np.asarray(b) * t


def memphis_t(c) -> float:
    """Style.memphis_t: where a skin colour sits along the Memphis skin gradient (its nearest point), 0..1."""
    best, best_t = 1e9, 0.5
    for i in range(len(MEMPHIS_SKIN) - 1):
        a, b = hex_rgb(MEMPHIS_SKIN[i]), hex_rgb(MEMPHIS_SKIN[i + 1])
        ab, ac = b - a, np.asarray(c) - a
        u = float(np.clip(ac @ ab / max(ab @ ab, 1e-9), 0, 1))
        d = float(((ac - ab * u) ** 2).sum())
        if d < best:
            best, best_t = d, (i + u) / (len(MEMPHIS_SKIN) - 1)
    return best_t


def memphis_skin(t: float) -> np.ndarray:
    x = float(np.clip(t, 0, 1)) * (len(MEMPHIS_SKIN) - 1)
    i = min(int(x), len(MEMPHIS_SKIN) - 2)
    return mix(hex_rgb(MEMPHIS_SKIN[i]), hex_rgb(MEMPHIS_SKIN[i + 1]), x - i)


def complement(skin) -> np.ndarray:
    """Style.complement: the mawashi for a skin."""
    h, s, v = colorsys.rgb_to_hsv(*skin)
    return np.array(colorsys.hsv_to_rgb((h + 0.5) % 1.0, 0.62, 0.66))


# --lines: hue-matched shades of our own, a point on the mix from black (0) to the colour they match (1)
LINE_MIX = 0.16         # outlines and face art: near black, in their owner's hue
HAIR_MIX = 0.50         # body hair: halfway, lighter than the outlines, in the skin's hue
LINES = ("all", "hair", "dark")  # all (the default): outlines and hair shaded; hair: the hair alone; dark: all in INK


def shade(c, t: float) -> np.ndarray:
    """Black mixed toward colour c by t (sRGB): its hue, and as saturated relative to its brightness, never more
    vivid than c."""
    return np.asarray(c, float) * t


def looks(w: dict | None) -> dict:
    """The materials' colours, the face's art ids, and (for the brows) the wrestler's id and personality."""
    out = _looks(w)
    out["id"] = (w or {}).get("id")
    try:
        from sumo.interview import personality_of
        out["personality"] = personality_of(w) if w and not w.get("anon") else None
    except Exception:
        out["personality"] = None
    return out


def _looks(w: dict | None) -> dict[str, np.ndarray]:
    paper = hex_rgb(PAPER)
    if (w or {}).get("gyoji"):                  # a gyoji (gyoji_entry): their own colours, the robe's pattern shade
        from sumo.gyoji import robe_shades
        skin, robe, gunbai = hex_rgb(w["skin"]), hex_rgb(w["robe"]), hex_rgb(w["gunbai"])
        robe2 = np.array(robe_shades(skin, robe)["pat_top"])
        return {"skin": mix(skin, paper, SKIN_TO_PAPER), "robe": mix(robe, paper, BELT_TO_PAPER),
                "robe2": mix(robe2, paper, BELT_TO_PAPER), "gunbai": mix(gunbai, paper, BELT_TO_PAPER),
                "skin_3d": skin, "robe_3d": robe, "robe2_3d": robe2, "gunbai_3d": gunbai,
                "hair": hex_rgb(INK), "bg": hex_rgb(BG), "eyes": w.get("eyes") or "gyoji",
                "mouth": w.get("mouth") or "gyoji", "nose": GYOJI_NOSE}
    rgb = (w or {}).get("skin_rgb") or hex_rgb(MEMPHIS_SKIN[1])
    skin = memphis_skin(memphis_t(rgb))
    # what a wrestler's file doesn't know is the unknown's (a prior wrestler, data/wrestlers/prior/):
    # no skin_rgb, the dummy's greys; no eyes or mouth, the face in shadow
    if w and not w.get("skin_rgb") and not w.get("anon"):
        lum = float(skin @ [0.2126, 0.7152, 0.0722])
        grey = np.full(3, lum)
        faceless = not (w.get("eyes") or w.get("mouth"))
        return {"skin": mix(grey, paper, SKIN_TO_PAPER), "mawashi": mix(grey * 0.45, paper, BELT_TO_PAPER),
                "skin_3d": grey, "mawashi_3d": grey * 0.45, "hair": hex_rgb(INK), "bg": hex_rgb(BG),
                "anon": faceless, "eyes": w.get("eyes") or "beady", "mouth": w.get("mouth") or "flat"}
    if (w or {}).get("anon"):                   # a drill dummy's greys (style.gd recolor's props): the skin's
        lum = float(skin @ [0.2126, 0.7152, 0.0722])   # luminance as a grey, the belt that darkened by 0.55
        grey = np.full(3, lum)
        return {"skin": mix(grey, paper, SKIN_TO_PAPER), "mawashi": mix(grey * 0.45, paper, BELT_TO_PAPER),
                "skin_3d": grey, "mawashi_3d": grey * 0.45, "hair": hex_rgb(INK), "bg": hex_rgb(BG),
                "anon": True, "eyes": "beady", "mouth": "flat"}
    return {"skin": mix(skin, paper, SKIN_TO_PAPER), "mawashi": mix(complement(skin), paper, BELT_TO_PAPER),
            "skin_3d": skin, "mawashi_3d": complement(skin),     # unpapered, for --lines' hues
            "hair": hex_rgb(INK), "bg": hex_rgb(BG),
            "eyes": (w or {}).get("eyes") or "beady", "mouth": (w or {}).get("mouth") or "flat",
            "nose": (w or {}).get("nose")}         # a nose set of its own (thin, hog, boxer), else the build's


# ------------------------------------------------------------------ the face

_ART: dict[str, np.ndarray] = {}
FACES = os.environ.get("UKIYOE_FACES", "sheet")   # sheet: the eyes / mouths drawings (ukiyoe_faces.py), the 3D art
                                                  # where a feature isn't drawn; art: the 3D art alone (--faces)


def feature(kind: str, name: str, down: float = 0.0) -> tuple[np.ndarray, float]:
    """(art, its px per 3D art px) for an eye or mouth: drawn on the face sheet, else the 3D art."""
    if FACES == "sheet":
        import ukiyoe_faces                     # imports this module: not at the top
        got = ukiyoe_faces.feature_art(kind, name, down=down)
        if got is not None:
            return got
    art = face_art(kind, name)
    return (look_down(art, down) if down else art), 1.0


def face_art(kind: str, name: str) -> np.ndarray:
    """assets/<kind>/<name>.png as float RGBA (720 x 720, the 3D face's frame); missing art: face.gd's fallback."""
    key = f"{kind}/{name}"
    if key not in _ART:
        f = os.path.join(ROOT, "assets", kind, name + ".png")
        if not os.path.exists(f):
            f = os.path.join(ROOT, "assets", kind, {"eyes": "beady", "mouths": "flat"}[kind] + ".png")
        _ART[key] = np.asarray(Image.open(f).convert("RGBA")).astype(float) / 255
    return _ART[key]


def look_down(art: np.ndarray, k: float) -> np.ndarray:
    """Eye art with its pupils (dark blobs wholly inside the white) moved k of the way to the white's bottom: a
    downward gaze. A pupil touching the outline (under a lid) stays where it is."""
    key = (id(art), k)
    if key in _GAZE:
        return _GAZE[key]
    a = art[..., 3] > 0.5
    lum = art[..., :3].mean(-1)
    dark = a & (lum < 0.5)
    out_ = np.pad(~a, 1, constant_values=True)
    near_out = (out_[:-2, 1:-1] | out_[2:, 1:-1] | out_[1:-1, :-2] | out_[1:-1, 2:])
    reg = Regions(dark)
    touching = set(np.unique(reg.ids[near_out & dark]).tolist())
    res = art.copy()
    inside = a & (lum > 0.5)                    # the white
    for i in range(1, int(reg.ids.max()) + 1):
        if i in touching:
            continue
        pm = reg.ids == i
        for _ in range(2):                      # its anti-aliased rim
            pm = pm | (np.roll(pm, 1, 0) | np.roll(pm, -1, 0) | np.roll(pm, 1, 1) | np.roll(pm, -1, 1)) & a & (lum < 0.95)
        room = inside | pm
        dy = 0
        while dy < 300 and room[np.roll(pm, dy + 1, 0)].all() and not np.roll(pm, dy + 1, 0)[-1].any():
            dy += 1
        d = int(round(k * dy))
        if d <= 0:
            continue
        res[pm] = [1.0, 1.0, 1.0, 1.0]
        tgt = np.roll(pm, d, 0)
        res[tgt] = art[np.roll(tgt, -d, 0)]
    _GAZE[key] = res
    return res


_GAZE: dict = {}


def face_layers(eyes: str, mouth: str) -> np.ndarray:
    """The whole face as one RGBA frame: the mouth, the image-left eye (the wrestler's right) and it mirrored."""
    out = np.zeros((720, 720, 4))
    e = face_art("eyes", eyes)
    for layer in (face_art("mouths", mouth), e, e[:, ::-1]):
        a = layer[..., 3:4]
        out[..., :3] = layer[..., :3] * a + out[..., :3] * (1 - a)
        out[..., 3:4] = a + out[..., 3:4] * (1 - a)
    return out


def sample(art: np.ndarray, u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Bilinear RGBA at art pixel (u, v) (inside 0..718)."""
    i, j = np.floor(v).astype(int), np.floor(u).astype(int)
    fv, fu = (v - i)[:, None], (u - j)[:, None]
    return (art[i, j] * (1 - fu) * (1 - fv) + art[i, j + 1] * fu * (1 - fv)
            + art[i + 1, j] * (1 - fu) * fv + art[i + 1, j + 1] * fu * fv)


def lay(img: np.ndarray, at: tuple, smp: np.ndarray, ink=None, light=None) -> None:
    """Art samples over img at the index `at`: black in INK (or `ink`), white in the paper (or `light`: a colour, or
    an image the size of img, as the skin with its grain)."""
    lum = smp[:, :3].mean(1, keepdims=True)
    lit = hex_rgb(PAPER) if light is None else np.asarray(light)[at] if np.ndim(light) == 3 else np.asarray(light)
    col = (hex_rgb(INK) if ink is None else np.asarray(ink)) * (1 - lum) + lit * lum
    a = smp[:, 3:4]
    img[at] = img[at] * (1 - a) + col * a


def paint_feature(img: np.ndarray, art: np.ndarray, oval: np.ndarray, canon: tuple, k: float, ink=None,
                  res: float = 1.0, anchor=None, light=None) -> None:
    """One piece of face art (an eye or the mouth: the 3D art's whole 720 frame, or a drawn feature) laid on the
    drawn oval (centre, x axis ends, y axis ends, in image pixels): the art's centre of area (alpha-weighted) on the
    oval's centre, and `canon` (width, height in 3D art px; res of art's px each) spanning the oval's axes times k."""
    alpha = art[..., 3]
    tot = alpha.sum()
    if tot <= 0:
        return
    AH, AW = alpha.shape
    yy0, xx0 = np.mgrid[0:AH, 0:AW]
    ac = np.array([(alpha * (xx0 + 0.5)).sum(), (alpha * (yy0 + 0.5)).sum()]) / tot if anchor is None \
        else np.asarray(anchor, float)          # anchor: this art px on the oval's centre instead
    c = oval[0]
    M = k * np.stack([(oval[1] - oval[2]) / (canon[0] * res), (oval[3] - oval[4]) / (canon[1] * res)], 1)   # art px -> image px
    Mi = np.linalg.inv(M)
    corners = np.array([[0, 0], [AW, 0], [0, AH], [AW, AH]], float) - ac
    ext = corners @ M.T + c
    H, W = img.shape[:2]
    x0, y0 = np.clip(np.floor(ext.min(0)).astype(int), 0, [W, H])
    x1, y1 = np.clip(np.ceil(ext.max(0)).astype(int) + 1, 0, [W, H])
    if x1 <= x0 or y1 <= y0:
        return
    yy, xx = np.mgrid[y0:y1, x0:x1]
    q = (np.stack([xx + 0.5, yy + 0.5], -1) - c) @ Mi.T + ac - 0.5
    u, v = q[..., 0], q[..., 1]
    ok = (u > 0) & (u < AW - 2) & (v > 0) & (v < AH - 2)
    if ok.any():
        yi, xi = np.where(ok)
        lay(img, (yi + y0, xi + x0), sample(art, u[ok], v[ok]), ink, light)


NOSE_TOP = 1.0       # the nose's top (the bridge's top, where the brows' inner ends sit) this many of the eyes'
                     # painted half heights over the line between their centres
NOSE_BOTTOM = 0.68   # its bottom this share of the way from that line to the mouth's centre
NOSE_SKEW = 0.5      # how far its base is sheared toward over the mouth's centre (0: square to the eyes' line, 1: over it)
NOSE_TURN = 0.10     # head radii the eyes' midpoint sits off the head's centre, sideways, for a three-quarter nose
BROW_GAP = 0.10      # a brow's inner end this share of its eye's painted width out from the bridge's top
BROW_DIP = 0.35      # how far a brow may run below the bridge's top, in eye half heights (then it is lifted)
BROW_W = 1.58        # a brow as wide as this share of its eye's painted width (ukiyo-e brows run long: out, not in)
# a pose's nose angle (fr, tq, tqb) where the head's turn alone doesn't say: tqb (from below) for thinking's and salt's raised heads
POSE_NOSE = {"thinking": "tqb", "salt": "tqb", "stargazing": "tqb", "crossed": "tqb"}
NOSE_FORCE = None    # an angle for every nose (tests)
FAR_EYE_LOG = False  # print hide_far_eye's measures (tests)
FAR_EYE_HIDE = 0.7   # the far eye hidden whole when the face's outline is nearer it than this share of its reach
                     # (crossed, stargazing ~0.54; salt's, which shows, 0.9)
BOX_BRIDGE = 0.12    # with a nose box, the brows' inner ends hang from its top edge's middle this share of its height
                     # down (about where the sheet's noses start), whichever nose is drawn in it
BROW_RAISE = 0.10    # every brow raised this share of its eye's painted width (over brow_look's own raise)
MOUTH_DROP = 0.07    # the drawn mouth oval moved down the face this share of its distance below the eyes' line


def hide_far_eye(img, art, at, anchor, M, eyes, eye_marks, lines=None, scale=1.0) -> None:
    """A turned nose hides the far eye on its near side: wherever the far eye was painted (eye_marks: per eye, the
    image before it and where it changed it) on the near side of the nose's profile line, the image goes back to
    before it. All in the nose art's own frame (`at`: image px of art px `anchor`, M: art px -> image px), so it holds
    for any turn or tilt of the head: the profile is each art row's furthest ink toward the art's right (the side a
    three-quarter nose faces; flipped art arrives flipped), carried on up from its top row and down from its bottom,
    and the far eye is the one further toward that side. A far eye whose reach that way passes the drawing's next line
    out past it (`lines`, drawing units, `scale` image px each: the face's outline) by FAR_EYE_HIDE is hidden whole: a head turned so
    far that the nose meets its own outline hides the far eye behind the bridge (crossed, stargazing). One drawn
    partly off the head (the gyoji's hold_up) is left to the portrait's clip to the figure."""
    if not eye_marks or len(eyes) != 2:
        return
    a = art[..., 3]
    ink_px = (a > 0.5) & (art[..., :3].max(-1) < 0.35)
    rows = np.where(ink_px.any(1))[0]
    if not len(rows):
        return
    ridge = np.full(art.shape[0], np.nan)
    for r in rows:
        ridge[r] = np.where(ink_px[r])[0].max()
    ys = np.arange(art.shape[0])
    ridge = np.interp(ys, rows, ridge[rows])            # gaps filled, carried past the ends
    Mi = np.linalg.inv(M)
    to_art = lambda p: (np.asarray(p, float) - at) @ Mi.T + anchor
    far = int(np.argmax([to_art(o[0])[0] for o in eyes]))
    before, mark = eye_marks[far]
    yi, xi = np.where(mark)
    if not len(yi):
        return
    if lines is not None:
        d = M[:, 0] / (np.linalg.norm(M[:, 0]) + 1e-9)    # the way the nose faces, in the image
        c = np.asarray(eyes[far][0], float)
        reach = float(((np.stack([xi + 0.5, yi + 0.5], 1) - c) @ d).max())
        S = np.array([np.stack([a, b], 0) for p in lines for a, b in zip(p[:-1], p[1:])])
        edge = ray_hit(c / scale, d, S) * scale
        if FAR_EYE_LOG:
            print(f"    far eye reaches {reach:.1f} px, the outline {edge:.1f} px out")
        if edge < FAR_EYE_HIDE * reach:
            img[yi, xi] = before[yi, xi]
            return
    q = to_art(np.stack([xi + 0.5, yi + 0.5], 1))
    r = np.clip(np.round(q[:, 1]).astype(int), 0, art.shape[0] - 1)
    near = q[:, 0] < ridge[r]
    img[yi[near], xi[near]] = before[yi[near], xi[near]]


def nose_and_brows(img, dr, lines, joints, pad, eyes, mouth, colours, scale, ink, box=None, skin=None,
                   eye_marks=None) -> None:
    """The 2D portraits' nose (from the noses sheet: the build's, at the head's angle) from the top of the eyes down
    close to the mouth, its bridge's top between the eyes; a brow over each eye (the eyebrows sheet's build, posed by
    brow_look), its inner end at the bridge's top, running out. The nose's white shape (drawn under its lines on the
    sheet) is painted in `skin` (an image, the skin with its grain), covering the eyes where it overlaps them."""
    import ukiyoe_faces as uf
    # one eye (a face turned nearly side on, the far eye hidden behind the nose) needs the nose box: the nose a
    # three-quarter one in it, turned away from the eye, and the one brow over that eye
    one = len(eyes) == 1 and box is not None
    if len(eyes) != 2 and not one:
        return
    pose, build = dr.name.rsplit("_", 1) if "_" in dr.name else (dr.name, "median")
    build = build if build in uf.BUILD else "median"
    eye_h = np.mean([np.linalg.norm(o[3] - o[0]) for o in eyes]) * EYE_SCALE    # painted half height
    if one:
        ex = (box[1] - box[2]) / (np.linalg.norm(box[1] - box[2]) + 1e-9)      # the box's own axes
        ey = np.array([-ex[1], ex[0]])
        eye_side = 1 if float((eyes[0][0] - box[0]) @ ex) > 0 else -1         # the eye's side of the nose
        turn = -eye_side                                                       # the face looks past the nose
        top = box[0]
    else:
        e0, e1 = eyes[0][0], eyes[1][0]
        ex = (e1 - e0) / (np.linalg.norm(e1 - e0) + 1e-9)
        ey = np.array([-ex[1], ex[0]])
        mid = (e0 + e1) / 2
        top = mid - ey * eye_h * NOSE_TOP                                      # the bridge's top
        hc, R = head_circle(lines, joints["spine"][-1] + pad, joints["spine"][-2] + pad)
        turn = float((mid - hc * scale) @ ex) / (R * scale)
    if mouth is not None or box is not None:
        angle = NOSE_FORCE or POSE_NOSE.get(pose) or ("tq" if one or abs(turn) > NOSE_TURN else "fr")
        got = uf.nose_art(build, angle, nose_set=colours.get("nose"))
        if got is not None:
            art, res, (tx, ty, h), (bx, by) = got      # art px: the bridge's top, the base's centre; page units: height
            if angle != "fr" and turn < 0:
                art, tx, bx = art[:, ::-1], art.shape[1] - tx, art.shape[1] - bx
        if got is not None and box is not None:
            # the drawing's nose box: the sheet's box (the whole art) laid on it, the nose as drawn in its box
            AH, AW = art.shape[:2]
            M = np.stack([(box[1] - box[2]) / AW, (box[3] - box[4]) / AH], 1)     # art px -> image px
            if angle != "fr" and not one:
                hide_far_eye(img, art, box[0], np.array([AW / 2, AH / 2]), M, eyes, eye_marks, lines, scale)
            paint_feature(img, art, np.array([box[0], box[0] + M[:, 0] / 2, box[0] - M[:, 0] / 2, box[0] + M[:, 1] / 2,
                                              box[0] - M[:, 1] / 2]), (1.0, 1.0), 1.0, ink, 1.0, (AW / 2, AH / 2), skin)
        elif got is not None:
            bottom = float((mouth[0] - mid) @ ey) * NOSE_BOTTOM
            s = (bottom + eye_h * NOSE_TOP) / h / res   # image px per art px
            # sheared so the base sits over the mouth's centre: the nose runs along the face's own axis (bridge
            # between the eyes, base over the mouth), not square to the eye line, which a turned head bends
            dx, dy = bx - tx, by - ty
            over = float((mouth[0] - top) @ ex)
            want = ex * (dx * s + NOSE_SKEW * (over - dx * s)) + ey * dy * s
            col_y = (want - ex * dx * s) / dy
            M = np.stack([ex * s, col_y], 1)
            if angle != "fr":
                hide_far_eye(img, art, top, np.array([tx, ty]), M, eyes, eye_marks, lines, scale)
            paint_feature(img, art, np.array([top, top + M[:, 0] / 2, top - M[:, 0] / 2, top + M[:, 1] / 2,
                                              top - M[:, 1] / 2]), (1.0, 1.0), 1.0, ink, 1.0, (tx, ty), skin)
    if box is not None:
        top = box[4] + (box[3] - box[4]) * BOX_BRIDGE   # the box alone places the brows, not the nose in it
    raise_, tilt, arch, cock = uf.brow_look(colours.get("eyes", "beady"), colours.get("personality"), colours.get("id"))
    got = uf.brow_art(build, tilt, arch)
    if got is None:
        return
    art, res, bw, (ix, iy), drop = got                  # the inner end's art px (drawn for the screen-right eye)
    for i, o in enumerate(eyes):
        w = 2 * float(np.linalg.norm(o[1] - o[0])) * EYE_SCALE
        side = 1 if i == 1 else -1
        if one:
            side, i = eye_side, (1 if eye_side > 0 else 2)     # its own side's brow, no cock
        # never down over the eye: a brow whose body runs further below its inner end than BROW_DIP eye half
        # heights (a worried one, inner end up) is lifted by the rest
        lift = max(0.0, drop * BROW_W * w / bw - BROW_DIP * eye_h)
        at = top + ex * side * BROW_GAP * w - ey * ((BROW_RAISE + raise_ + (cock if i == 0 else 0.0)) * w + lift)
        a, ax = (art, ix) if i == 1 else (art[:, ::-1], art.shape[1] - ix)
        paint_at(img, a, res, at, ex, BROW_W * w / bw, ink, (ax, iy))


def paint_at(img, art, res, c, ex, s, ink=None, anchor=None) -> None:
    """Art (res art px per page unit) with its centre of ink (or `anchor`, art px) on c, s image px per page unit,
    its x along ex."""
    ex = ex / (np.linalg.norm(ex) + 1e-9)
    ey = np.array([-ex[1], ex[0]])
    h = s / 2
    paint_feature(img, art, np.array([c, c + ex * h, c - ex * h, c + ey * h, c - ey * h]), (1.0, 1.0), 1.0, ink, res,
                  anchor)


def head_shadow(img: np.ndarray, open_: np.ndarray, c: np.ndarray, R: float, up: np.ndarray) -> None:
    """The head darkened toward ink, an anonymous figure's face in shadow. The head is the region (between the
    lines, `open_`) under its circle's centre, with the small regions round it (ears); along the head's own axis
    (`up`: neck to crown, so a bowed head is shaded as it is turned) the shadow is full (ANON_DARK) from the crown
    down to ANON_END + ANON_FADE of the way from the chin, then fades out over ANON_FADE. The lines stay ink."""
    u = np.asarray(up, float)
    u = u / (np.linalg.norm(u) + 1e-9)
    x0, x1 = int(max(c[0] - 1.6 * R, 0)), int(min(c[0] + 1.6 * R, img.shape[1]))
    y0, y1 = int(max(c[1] - 1.6 * R, 0)), int(min(c[1] + 1.6 * R, img.shape[0]))
    reg = Regions(open_[y0:y1, x0:x1])
    ids = reg.ids
    head = ids[int(c[1]) - y0, int(c[0]) - x0]
    if head == 0:
        return
    yy, xx = np.mgrid[y0:y1, x0:x1]
    t = (xx - c[0]) * u[0] + (yy - c[1]) * u[1]
    hm = ids == head
    lo, hi = float(t[hm].min()), float(t[hm].max())     # chin, crown
    size = np.bincount(ids.ravel())
    keep = np.zeros(len(size), bool)
    keep[head] = True
    for g in range(1, len(size)):               # the ears: small regions whose middle is beside the head
        m = ids == g
        if g != head and size[g] < 0.25 * size[head] and not (m[0].any() or m[-1].any() or m[:, 0].any() or m[:, -1].any()):
            mid = np.array([xx[m].mean(), yy[m].mean()])
            keep[g] = np.linalg.norm(mid - c) < 1.3 * R
    q = (t - lo) / max(hi - lo, 1e-6)           # 0 the chin, 1 the crown
    k = np.clip((q - ANON_END) / ANON_FADE, 0, 1)
    k = k * k * (3 - 2 * k) * keep[ids]
    sub = img[y0:y1, x0:x1]
    img[y0:y1, x0:x1] = sub * (1 - ANON_DARK * k[..., None]) + hex_rgb(INK) * (ANON_DARK * k[..., None])


def head_circle(lines: list[np.ndarray], top: np.ndarray, neck: np.ndarray) -> tuple[np.ndarray, float]:
    """The cranium as a circle: rays from the head bone's top joint to the ink over the half away from the
    neck, a least-squares circle through the hits, refitted without the ones far off it (an ear)."""
    S = np.array([np.stack([a, b], 0) for p in lines for a, b in zip(p[:-1], p[1:])])
    up = (top - neck) / np.linalg.norm(top - neck)
    base = math.atan2(up[1], up[0])
    hits = []
    for t in np.linspace(-1.75, 1.75, 41):
        r = np.array([math.cos(base + t), math.sin(base + t)])
        h = ray_hit(top, r, S)
        if h < 400:
            hits.append(top + r * h)
    P = np.array(hits)
    keep = np.ones(len(P), bool)
    for _ in range(3):
        A = np.c_[2 * P[keep], np.ones(keep.sum())]
        sol, *_ = np.linalg.lstsq(A, (P[keep] ** 2).sum(1), rcond=None)
        c = sol[:2]
        R = math.sqrt(sol[2] + c @ c)
        keep = np.abs(np.linalg.norm(P - c, axis=1) - R) < FACE_FIT_TOL * R
    return c, R


def paint_face(img: np.ndarray, face: np.ndarray, c: np.ndarray, R: float, yaw: float, pitch: float,
               ink=None) -> None:
    """The face frame painted on a sphere (centre c, radius R, in pixels) turned `yaw` toward the viewer's right
    and `pitch` down, seen straight on: as face.gd lays it on the 3D head (HALF_SIZE 0.7 radii), so the far eye
    foreshortens. Black is drawn in INK, white in the paper."""
    H, W = img.shape[:2]
    x0, x1 = max(int(c[0] - R), 0), min(int(c[0] + R) + 1, W)
    y0, y1 = max(int(c[1] - R), 0), min(int(c[1] + R) + 1, H)
    yy, xx = np.mgrid[y0:y1, x0:x1]
    x, y = (xx + 0.5 - c[0]) / R, (yy + 0.5 - c[1]) / R
    rr = x * x + y * y
    inside = rr < 1
    z = np.sqrt(np.clip(1 - rr, 0, 1))
    cy, sy, cp, sp = math.cos(yaw), math.sin(yaw), math.cos(pitch), math.sin(pitch)
    xh, zh = x * cy - z * sy, x * sy + z * cy                 # undo the turn
    yh, zh = y * cp - zh * sp, y * sp + zh * cp               # and the nod
    yh = yh - FACE_DROP
    u = (xh / FACE_HALF + 1) * 360 - 0.5
    v = (yh / FACE_HALF + 1) * 360 - 0.5
    ok = inside & (zh > 0) & (u > 0) & (u < 718) & (v > 0) & (v < 718)
    if not ok.any():
        return
    yi, xi = np.where(ok)
    lay(img, (yi + y0, xi + x0), sample(face, u[ok], v[ok]), ink)


# ------------------------------------------------------------------ drawing

def pull(only: str = "") -> None:
    """Every Google Drawing in the Drive folder sumo-sim/ukiyo-e and its subfolders (or those whose name starts with
    `only`), as SVG into runs/ukiyoe/src/: the face sheets at the top, wrestlers/<pose> flat as <pose>, gyoji/<pose>
    as gyoji/<pose>."""
    code = f"""
import sys; sys.path.insert(0, 'scripts')
import voiceover as v
import drive_drawings as dd
d = dd.drive()
import os
newest = dd.drawings(d, dd.folder(d, '{DRIVE_FOLDER}'), recurse=True, key=lambda n: v.slug(n).replace('-', '_'))
for rel, g in sorted(newest.items()):
    sub, _, name = rel.rpartition('/')
    sub = sub if sub.startswith('gyoji') else ''          # wrestlers/<pose> lands flat; gyoji/<pose> keeps its folder
    name = (sub + '/' if sub else '') + name
    if not name.startswith({only!r}) and not rel.startswith({only!r}): continue
    os.makedirs(os.path.dirname(r'{SRC}/' + name), exist_ok=True)
    data = dd.export(d, g, 'image/svg+xml')
    open(r'{SRC}/' + name + '.svg', 'wb').write(data)
    if name.split('_')[0] in ('faces', 'eyes', 'mouths', 'noses', 'nose', 'eyebrows', 'brows'):  # face sheets (ukiyoe_faces.py): the box names, which the SVG turns into
        import io, json                       # letter outlines, from the PDF; the PNG to compare against
        from pypdf import PdfReader
        pdf = dd.export(d, g, 'application/pdf')
        page = PdfReader(io.BytesIO(pdf)).pages[0]
        W, H = float(page.mediabox.width), float(page.mediabox.height)
        import re
        k = float(re.search(rb'viewBox="[\\d.]+ [\\d.]+ ([\\d.]+)', data).group(1)) / W
        out = []
        def visit(text, cm, tm, fd, fs):
            if text.strip():
                x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
                y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
                out.append((text.strip(), x * k, (H - y) * k))
        page.extract_text(visitor_text=visit)
        json.dump(out, open(r'{SRC}/' + name + '.labels.json', 'w', encoding='utf-8'), indent=0)
        open(r'{SRC}/' + name + '.png', 'wb').write(dd.export(d, g, 'image/png'))
    print('pulled', name, g['modifiedTime'])
"""
    os.makedirs(SRC, exist_ok=True)
    py = os.path.join(ROOT, ".venv-voice", "Scripts", "python.exe")
    subprocess.run([py, "-c", code], cwd=ROOT, check=True)


def flatten(d: str, per_curve: int = 16) -> list[list[tuple[float, float]]]:
    """An SVG path's subpaths as polylines (Google Drawings writes m / l / c / z, relative or absolute)."""
    toks = re.findall(r"[a-zA-Z]|-?\d*\.?\d+(?:[eE][-+]?\d+)?", d)
    i, cur, start, cmd = 0, (0.0, 0.0), (0.0, 0.0), None
    subs: list[list[tuple[float, float]]] = []

    def num():
        nonlocal i
        i += 1
        return float(toks[i - 1])

    while i < len(toks):
        if re.match("[a-zA-Z]", toks[i]):
            cmd = toks[i]
            i += 1
            if cmd in "zZ":
                subs[-1].append(start)
                cur = start
                continue
        rel = cmd.islower()
        ox, oy = cur if rel else (0.0, 0.0)
        c = cmd.lower()
        if c == "m":
            cur = (ox + num(), oy + num())
            start = cur
            subs.append([cur])
            cmd = "l" if rel else "L"
        elif c == "l":
            cur = (ox + num(), oy + num())
            subs[-1].append(cur)
        elif c == "c":
            a = [num() for _ in range(6)]
            p0 = np.array(cur)
            p1, p2, p3 = (np.array([ox + a[j], oy + a[j + 1]]) for j in (0, 2, 4))
            for k in range(1, per_curve + 1):
                t = k / per_curve
                u = 1 - t
                q = u ** 3 * p0 + 3 * u * u * t * p1 + 3 * u * t * t * p2 + t ** 3 * p3
                subs[-1].append((float(q[0]), float(q[1])))
            cur = (float(p3[0]), float(p3[1]))
        else:
            raise ValueError(f"path command {cmd!r} not handled")
    return subs


def _dedupe(p: np.ndarray) -> np.ndarray:
    keep = np.r_[True, np.linalg.norm(np.diff(p, axis=0), axis=1) > 1e-6]
    return p[keep]


class Drawing:
    def __init__(self, path: str, stand_cm: float | None = None, gyoji: bool = False):
        """stand_cm: how tall the figure as drawn should be (its body's height times the pose's share);
        given, every coordinate is scaled to UNIT_PER_CM (`norm`), so the page size doesn't matter. gyoji: a gyoji
        drawing (no bones; seeds read as gyoji_material; a region with no seed is robe)."""
        src = open(path, encoding="utf-8").read()
        self.name = os.path.splitext(os.path.basename(path))[0]
        vb = [float(x) for x in re.search(r'viewBox="([^"]+)"', src).group(1).split()]
        self.size = (vb[2], vb[3])
        self.ink: list[np.ndarray] = []
        self.weight: list[float] = []
        self.walls: list[np.ndarray] = []
        bones: list[np.ndarray] = []
        self.seeds: list[tuple[np.ndarray, str]] = []
        seed_r: list[float] = []
        self.ovals: list[tuple[str, np.ndarray]] = []     # ("eye" | "mouth" | "nose", 5 points: centre, x axis ends,
                                                          # y axis ends; a nose's: its placement box's half sides)
        self.hair: list[np.ndarray] = []                  # body hair patches (light purple fills), outlines
        self.cover: list[np.ndarray] = []                 # cover patches (orange fills bigger than a seed): skin in
                                                          # front of the face (nauseous's hand), the features under it hidden
        for tag in re.findall(r"<path [^>]*>", src):
            m = re.search(r' d="([^"]+)"', tag)
            if not m:
                continue
            stroke = re.search(r'stroke="(#[0-9a-fA-F]{6})"', tag)
            fill = re.search(r'fill="(#[0-9a-fA-F]{6})"', tag)
            fill_op = re.search(r'fill-opacity="([\d.]+)"', tag)
            try:
                subs = [_dedupe(np.array(s)) for s in flatten(m.group(1))]
            except ValueError:                  # a text label's letters (curves we don't read): not part of the figure
                continue
            # only what is on the page: spare copies parked off it are left out
            subs = [s for s in subs if len(s) >= 2 and 0 <= s[:, 0].mean() <= vb[2] and 0 <= s[:, 1].mean() <= vb[3]]
            if not subs:
                continue
            if fill and hair_zone(hex_rgb(fill.group(1))):
                self.hair += [s for s in subs if len(s) >= 3]
                continue
            if fill and cover_zone(hex_rgb(fill.group(1))) and \
                    np.ptp(np.concatenate(subs), axis=0).max() >= 25 and (not fill_op or float(fill_op.group(1)) > 0.5):
                self.cover += [s for s in subs if len(s) >= 3]
                continue
            guide = feature_kind(hex_rgb((stroke or fill).group(1))) if (stroke or fill) else None
            if guide == "nose":                 # light green: a nose placement box (and the nose traced in it, left out)
                box = nose_box(subs)
                if box is not None:
                    self.ovals.append(("nose", box))
                continue
            if guide:
                self.ovals.append((guide, oval_points(np.concatenate(subs))))
            elif stroke:
                col = hex_rgb(stroke.group(1))
                width = float((re.search(r'stroke-width="([\d.]+)"', tag) or [0, 1])[1])
                if (col < 0.25).all():
                    self.ink += subs
                    self.weight += [width] * len(subs)
                elif col[0] > 0.7 and col[1] < 0.3 and col[2] < 0.3:
                    bones += subs
                elif col[2] > 0.7 and col[0] < 0.3 and col[1] < 0.5:
                    self.walls += subs
            elif fill and (not fill_op or float(fill_op.group(1)) > 0.5):
                # a small filled shape is a seed
                pts = np.concatenate(subs)
                if np.ptp(pts, axis=0).max() < 25:
                    self.seeds.append((pts.mean(0), nearest_material(hex_rgb(fill.group(1)))))
                    seed_r.append(np.ptp(pts, axis=0).max() / 2)
        if gyoji:
            self.seeds = [(a, gyoji_material(m)) for a, m in self.seeds]
        self.default_fill = "robe" if gyoji else "skin"   # what a region with no seed is
        # a material seed drawn with an outline: the outline (every point on the seed's own circle) is the seed's,
        # not ink; a seed of its own colour, a salt grain, keeps its outline: it is printed. Short lines that only
        # pass near a seed are ink.
        def outline(p):
            return any(np.abs(np.linalg.norm(p - a, axis=1) - r).max() < max(1.0, 0.35 * r)
                       for (a, m), r in zip(self.seeds, seed_r) if not m.startswith("#"))
        keep = [not outline(p) for p in self.ink]
        self.ink = [p for p, k in zip(self.ink, keep) if k]
        self.weight = [w for w, k in zip(self.weight, keep) if k]
        self.norm = 1.0
        if stand_cm:
            ys = np.concatenate(self.ink)[:, 1]
            k = self.norm = UNIT_PER_CM * stand_cm / float(ys.max() - ys.min())
            self.ink = [p * k for p in self.ink]
            self.walls = [p * k for p in self.walls]
            bones = [p * k for p in bones]
            self.seeds = [(a * k, m) for a, m in self.seeds]
            self.ovals = [(g, o * k) for g, o in self.ovals]
            self.hair = [p * k for p in self.hair]
            self.cover = [p * k for p in self.cover]
            self.size = (self.size[0] * k, self.size[1] * k)
        self.snap_ends()
        self.ground = max(float(p[:, 1].max()) for p in self.ink)
        if gyoji:                               # no bones: a head axis from the face (head_circle's rays, the face)
            self.chains = {"spine": face_axis(self.ovals)}
            self.centre = float(np.concatenate(self.ink)[:, 0].mean())
            self.radii = {}
        else:
            self.chains = name_chains([merge_clicks(b) for b in bones])
            self.centre = float(self.chains["spine"][0][0])
            self.radii = self.bone_radii()

    def bone_share(self) -> float:
        """The figure's height (head top to ground) as a share of standing height, judged from the
        skeleton: legs (hip to ankle) plus spine, times STAND_PER_BONE. Loose: a cross-check."""
        seg = lambda c: np.linalg.norm(np.diff(c, axis=0), axis=1)
        legs = np.mean([seg(self.chains[n])[:2].sum() for n in ("leg_l", "leg_r")])
        top = min(float(p[:, 1].min()) for p in self.ink)
        return (self.ground - top) / (STAND_PER_BONE * (legs + seg(self.chains["spine"]).sum()))

    def snap_ends(self) -> None:
        """Ends within SNAP of another line move onto it; each end is then free or joined. A joined
        end remembers where (line, segment, fraction), so a posed body keeps it there."""
        self.ends = []           # (line, which end, state)
        self.attach = {}         # (line, which end) -> (other line, segment, fraction)
        for i, p in enumerate(self.ink):
            for e in (0, -1):
                best, at = 1e9, None
                for j, q in enumerate(self.ink):
                    if j == i:
                        continue
                    d, k, u = nearest_seg(q, p[e])
                    if d < best:
                        best, at = d, (j, k, u)
                # an end meeting its own line far along it (a loop) also counts
                half = len(p) // 2
                own_far = p[half:] if e == 0 else p[:half]
                if len(own_far) >= 2 and np.linalg.norm(p[0] - p[-1]) < SNAP:
                    d, k, u = nearest_seg(own_far, p[e])
                    if d < best:
                        best, at = d, (i, k + (half if e == 0 else 0), u)
                if best < SNAP:
                    j, k, u = at
                    q = self.ink[j]
                    p[e] = q[k] + (q[k + 1] - q[k]) * u
                    self.attach[(i, e)] = at
                    state = "joined" if best < JOINED else "snapped"
                else:
                    state = "free"
                self.ends.append((i, e, state))
        self.free = {(i, e) for i, e, s in self.ends if s == "free"}

    def pin_ends(self, lines: list[np.ndarray]) -> list[np.ndarray]:
        """Posed lines with each joined end put back on its spot on the line it met."""
        lines = [p.copy() for p in lines]
        for (i, e), (j, k, u) in self.attach.items():
            q = lines[j]
            lines[i][e] = q[k] + (q[k + 1] - q[k]) * u
        return lines

    def bone_segments(self) -> list[tuple[str, int, np.ndarray, np.ndarray]]:
        return [(name, k, c[k], c[k + 1]) for name, c in self.chains.items() for k in range(len(c) - 1)]

    def bone_radii(self) -> dict[tuple[str, int], float]:
        """Each bone segment's half width: rays square to it out to the nearest ink, median."""
        segs = [np.stack([a, b], 0) for p in self.ink for a, b in zip(p[:-1], p[1:])]
        S = np.array(segs)                                   # (M, 2, 2)
        out = {}
        for name, k, a, b in self.bone_segments():
            v = (b - a) / np.linalg.norm(b - a)
            n = np.array([-v[1], v[0]])
            hits = []
            for t in (0.25, 0.4, 0.55, 0.7):
                o = a + (b - a) * t
                for sgn in (1, -1):
                    h = ray_hit(o, n * sgn, S)
                    if h < 250:
                        hits.append(h)
            out[(name, k)] = float(np.median(hits)) if hits else 30.0
        return out


def hair_zone(c: np.ndarray) -> bool:
    """Light purple (Google's #ead1dc and near it): a body hair patch."""
    return bool(c.min() > 0.7 and c[0] > 0.85 and c[2] > 0.78 and c[1] < min(c[0], c[2]) - 0.04)


def cover_zone(c: np.ndarray) -> bool:
    """Orange (Google's #ff9900 and near it), filled bigger than a seed: a cover patch."""
    return bool(c[0] > 0.85 and 0.4 < c[1] < 0.8 and c[2] < 0.3)


def feature_kind(c: np.ndarray) -> str | None:
    """Yellow: an eye's oval; green: the mouth's; light green (Google's #b6d7a8 and near it): the nose's box."""
    if c[0] > 0.8 and c[1] > 0.8 and c[2] < 0.3:
        return "eye"
    if c[0] < 0.3 and c[1] > 0.7 and c[2] < 0.3:
        return "mouth"
    if c.min() > 0.5 and c[1] > c[0] + 0.08 and c[1] > c[2] + 0.08:
        return "nose"
    return None


def nose_box(subs: list[np.ndarray]) -> np.ndarray | None:
    """A nose placement box (a closed four-cornered outline; anything else in its colour, the nose traced in it, is
    not) as centre and half sides: the more level side pointing right, the other down. The box stands where the
    noses sheet's box (every nose's the same size) goes, its nose drawn in it as on the sheet."""
    for q in subs:
        q = q[:-1] if len(q) == 5 and np.allclose(q[0], q[-1], atol=0.5) else q
        if len(q) != 4:
            continue
        c = q.mean(0)
        a, b = (q[1] - q[0]) / 2, (q[3] - q[0]) / 2
        ex, ey = (a, b) if abs(a[0]) * np.linalg.norm(b) >= abs(b[0]) * np.linalg.norm(a) else (b, a)
        ex = ex if ex[0] >= 0 else -ex
        ey = ey if ey[1] >= 0 else -ey
        return np.array([c, c + ex, c - ex, c + ey, c - ey])
    return None


def oval_points(P: np.ndarray) -> np.ndarray:
    """An oval outline as its centre and the ends of its two half axes (the more level one first, pointing
    right; the other pointing down), from the outline's spread (a point evenly round an ellipse has
    variance half the half axis squared along it)."""
    c = P.mean(0)
    lam, vec = np.linalg.eigh(np.cov((P - c).T))
    axes = [vec[:, i] * math.sqrt(2 * max(lam[i], 1e-9)) for i in (0, 1)]
    axes.sort(key=lambda a: -abs(a[0]) / np.linalg.norm(a))
    ex, ey = axes
    ex = ex if ex[0] >= 0 else -ex
    ey = ey if ey[1] >= 0 else -ey
    return np.array([c, c + ex, c - ex, c + ey, c - ey])


def merge_clicks(poly: np.ndarray, near: float = 5 * UNIT_PER_CM) -> np.ndarray:
    """A bone chain without vertices clicked twice: one closer than `near` (5 cm) to the last kept is dropped
    (an end vertex is kept, its near neighbour dropped instead)."""
    keep = [poly[0]]
    for q in poly[1:]:
        if np.linalg.norm(q - keep[-1]) >= near:
            keep.append(q)
    if np.linalg.norm(poly[-1] - keep[-1]) > 0:
        keep[-1 if len(keep) > 1 else len(keep):] = [poly[-1]]
    return np.array(keep)


def nearest_material(c: np.ndarray) -> str:
    """A preset's material if the colour is (all but) exactly it, else the colour itself."""
    name, d = min(((m, float(np.abs(hex_rgb(h) - c).max())) for m, h in MATERIALS), key=lambda x: x[1])
    return name if d < 0.02 else "#" + "".join(f"{round(v * 255):02x}" for v in c)


def gyoji_material(m: str) -> str:
    """A gyoji drawing's seed material: cyan (mawashi's) the robe, blue its secondary shade, red the gunbai; skin,
    hair and background as a wrestler's."""
    if m == "mawashi":
        return "robe"
    if m.startswith("#"):
        c = hex_rgb(m)
        if c[2] > 0.6 and c[0] < 0.5:
            return "robe2"
        if c[0] > 0.7 and c[1] < 0.3 and c[2] < 0.3:
            return "gunbai"
    return m


def face_axis(ovals) -> np.ndarray:
    """A boneless drawing's head "bone" [neck, top] from its face: the top at the eyes' midpoint (inside the cranium,
    where head_circle casts its rays from), the neck two eye-to-mouth lengths below it along the face's axis."""
    eyes = [o[0] for k, o in ovals if k == "eye"]
    mouth = next((o[0] for k, o in ovals if k == "mouth"), None)
    if not eyes:
        raise SystemExit("a gyoji drawing needs its eye ovals (they place the head)")
    mid = np.mean(eyes, axis=0)
    if mouth is not None:
        down = mouth - mid
    elif len(eyes) == 2:
        e = eyes[1] - eyes[0]
        down = np.array([-e[1], e[0]]) * (1 if e[0] >= 0 else -1)
    else:
        down = np.array([0.0, 20.0])
    return np.array([mid + 2 * down, mid])


def nearest_on(poly: np.ndarray, x: np.ndarray) -> tuple[float, np.ndarray]:
    a, b = poly[:-1], poly[1:]
    ab = b - a
    t = np.clip(((x - a) * ab).sum(1) / np.maximum((ab * ab).sum(1), 1e-12), 0, 1)
    q = a + ab * t[:, None]
    d = np.linalg.norm(q - x, axis=1)
    j = int(d.argmin())
    return float(d[j]), q[j].copy()


def nearest_seg(poly: np.ndarray, x: np.ndarray) -> tuple[float, int, float]:
    """Distance from x to polyline poly, and where: segment index and fraction along it."""
    a, b = poly[:-1], poly[1:]
    ab = b - a
    t = np.clip(((x - a) * ab).sum(1) / np.maximum((ab * ab).sum(1), 1e-12), 0, 1)
    d = np.linalg.norm(a + ab * t[:, None] - x, axis=1)
    k = int(d.argmin())
    return float(d[k]), k, float(t[k])


def ray_hit(o: np.ndarray, r: np.ndarray, S: np.ndarray) -> float:
    """Distance along ray o + s r to the nearest of segments S (M, 2, 2)."""
    p, q = S[:, 0], S[:, 1]
    e = q - p
    den = r[0] * e[:, 1] - r[1] * e[:, 0]
    ok = np.abs(den) > 1e-9
    w = p - o
    s = (w[:, 0] * e[:, 1] - w[:, 1] * e[:, 0]) / np.where(ok, den, 1)
    u = (w[:, 0] * r[1] - w[:, 1] * r[0]) / np.where(ok, den, 1)
    good = ok & (s > 1.0) & (u >= 0) & (u <= 1)
    return float(s[good].min()) if good.any() else 1e9


JOIN_SLACK = 0.25    # a position reading of the bone chains stands unless another joins better by this share of the figure


def _join_cost(spine, arms, legs, size: float) -> float:
    """How badly a reading of the chains joins up (figure units): the legs' nearer ends from the spine's pelvis end,
    the arms' from its upper part (chest to head), the head below the pelvis, a leg running up; the better spine end."""
    def seg_dist(q, a, c):
        t = np.clip((q - a) @ (c - a) / max((c - a) @ (c - a), 1e-9), 0, 1)
        return float(np.linalg.norm(q - (a + t * (c - a))))
    best = None
    for sp in (spine, spine[::-1]):
        pelvis, head = sp[0], sp[-1]
        cost = 0.0 if head[1] < pelvis[1] else size
        for b in legs:
            near, far = (b[0], b[-1]) if np.linalg.norm(b[0] - pelvis) <= np.linalg.norm(b[-1] - pelvis) else (b[-1], b[0])
            cost += float(np.linalg.norm(near - pelvis)) + (0.0 if far[1] > near[1] else size / 2)
        upper = sp[max(1, len(sp) - 3):]
        for b in arms:
            cost += min(min(seg_dist(q, a, c) for a, c in zip(upper[:-1], upper[1:])) for q in (b[0], b[-1]))
        best = cost if best is None else min(best, cost)
    return best


def name_chains(bones: list[np.ndarray]) -> dict[str, np.ndarray]:
    """The five red chains: spine, arms, legs; screen left / right ("_l" is the figure's right side, drawn on the left).
    Each starts at its root (limbs: the end away from a clearly shorter hand / foot bone, else their higher end). By position first: the spine nearest the middle, the arms
    higher. That misreads a pose with both arms reaching to one side (ceremonial: a leg came out its spine), so the
    reading is checked against how the chains join (`_join_cost`: the legs' roots at the spine's pelvis end, the arms'
    by its chest and neck, the head up) and, if another reading joins far better, that one is taken. Four chains: an
    arm wholly hidden (crossed's far arm, behind the body) is left out, and stands in as the drawn arm mirrored across
    the spine."""
    if len(bones) not in (4, 5):
        raise SystemExit(f"expected 5 red bone chains (spine, 2 arms, 2 legs; 4 with a hidden arm), "
                         f"found {len(bones)}")
    size = float(max(np.ptp(np.concatenate(bones), axis=0)))
    mid = float(np.mean([b[:, 0].mean() for b in bones]))
    order = sorted(range(len(bones)), key=lambda i: abs(bones[i][:, 0].mean() - mid))
    s0, lim = order[0], sorted(order[1:], key=lambda i: bones[i][:, 1].mean())
    na = len(bones) - 3
    by_place = (s0, lim[:na], lim[na:])
    readings = [(i, [r for r in rest if r not in legs], list(legs))
                for i in range(len(bones)) for rest in [[j for j in range(len(bones)) if j != i]]
                for legs in itertools.combinations(rest, 2)]
    cost = lambda r: _join_cost(bones[r[0]], [bones[j] for j in r[1]], [bones[j] for j in r[2]], size)
    best = min(readings, key=cost)
    si, ai, li = by_place if cost(by_place) <= cost(best) + JOIN_SLACK * size else best
    spine = bones[si]
    if spine[0, 1] < spine[-1, 1]:
        spine = spine[::-1]                                 # pelvis first
    def root(b):                                            # shoulder / hip first
        if len(b) >= 4:                                     # the hand / foot is the clearly shorter end bone (a hand
            a, z = np.linalg.norm(b[1] - b[0]), np.linalg.norm(b[-1] - b[-2])   # raised to the chin is higher than
            if min(a, z) < ROOT_SHORT * max(a, z):          # its shoulder: thinking)
                return b if z < a else b[::-1]
        return b if b[0, 1] <= b[-1, 1] else b[::-1]        # else the higher end
    arms, legs = [root(bones[j]) for j in ai], [root(bones[j]) for j in li]
    if len(arms) == 1:                                      # the hidden arm: the drawn one mirrored
        arm = arms[0].copy()
        arm[:, 0] = 2.0 * spine[:, 0].mean() - arm[:, 0]
        arms = [arms[0], arm]
    out = {"spine": spine}
    sx = spine[:, 0].mean()
    for kind, pair in (("arm", arms), ("leg", legs)):
        sides = ["l" if b[:, 0].mean() < sx else "r" for b in pair]
        if sides[0] == sides[1]:                            # both one side of the spine: by their roots
            sides = ["l", "r"] if pair[0][0][0] < pair[1][0][0] else ["r", "l"]
        for b, side in zip(pair, sides):
            out[f"{kind}_{side}"] = b
    for k, c in out.items():
        # a point within MIN_BONE of the one before is a doubled click, not a bone
        keep = [c[0]]
        for q in c[1:]:
            if np.linalg.norm(q - keep[-1]) >= MIN_BONE:
                keep.append(q)
        out[k] = np.array(keep) if len(keep) >= 2 else c[[0, -1]]
    if len(out) != 5:
        raise SystemExit("couldn't tell the bone chains apart (two arms, two legs either side of the spine)")
    return out


# ------------------------------------------------------------------ skinning

class Skin:
    """Each point's place along / across every bone segment, and its weights."""

    def __init__(self, dr: Drawing, pts: np.ndarray, runs=()):
        """runs: (start, end) index ranges of pts that are one ink line each: their weights are smoothed along it."""
        self.segs = dr.bone_segments()
        n = len(self.segs)
        self.t = np.zeros((len(pts), n))
        self.s = np.zeros((len(pts), n))
        dn = np.zeros((len(pts), n))
        for j, (name, k, a, b) in enumerate(self.segs):
            ab = b - a
            L2 = float(ab @ ab)
            t = ((pts - a) @ ab) / L2
            nrm = np.array([-ab[1], ab[0]]) / math.sqrt(L2)
            self.t[:, j] = t
            self.s[:, j] = (pts - a) @ nrm
            q = a + np.clip(t, 0, 1)[:, None] * ab
            # in units of the bone's half width inside its flesh; outside it, from its surface in
            # units of at most REACH, so a fat bone's pull doesn't reach far (the thumb by the hip
            # goes with the hand, not the pelvis). Past a joint the flesh thins to the thinner bone's
            # over that bone's half width (the collarbones just over the neck joint go with the chest,
            # the ears further up with the head)
            r0 = dr.radii[(name, k)]
            L = math.sqrt(L2)
            r = np.full(len(pts), r0)
            for nb, past in ((dr.radii.get((name, k - 1), r0), -t * L), (dr.radii.get((name, k + 1), r0), (t - 1) * L)):
                rn = min(r0, nb)
                r = np.where(past > 0, r0 + (rn - r0) * np.clip(past / rn, 0, 1), r)
            d = np.linalg.norm(pts - q, axis=1)
            dn[:, j] = np.where(d < r, d / r, 1 + (d - r) / np.minimum(r, REACH))
        w = (dn + 0.05) ** -SHARP
        w = w / w.sum(1, keepdims=True)
        # along an ink line the weights change over LINE_SMOOTH, not at a point: a forearm's top edge across the
        # chest had its first stretch on the trunk, which a heavy body widens far more than the forearm, so that
        # stretch slid out past the rest and the line folded back into a hook (ceremonial)
        sig = LINE_SMOOTH * UNIT_PER_CM
        for a, b in runs if sig else ():
            if b - a < 3:
                continue
            q = pts[a:b]
            arc = np.r_[0, np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))]
            k = np.exp(-0.5 * ((arc[:, None] - arc[None]) / sig) ** 2)
            w[a:b] = (k @ w[a:b]) / k.sum(1, keepdims=True)
        # the head zone: the cranium, ears, jaw and chin go with the head bone alone, and nothing far beside it
        # does (a tall light body's arms narrow while its head doesn't: a jaw half on the upper arm was dragged
        # off the face, chiri; the upper trapezius on the head stayed up as the shoulder under it came in, flex)
        jh = next(j for j, (name, k, _, _) in enumerate(self.segs) if name == "spine" and k == len(dr.chains["spine"]) - 2)
        top, neck = dr.chains["spine"][-1], dr.chains["spine"][-2]
        hc, R = head_circle(dr.ink, top, neck)
        down = (neck - top) / np.linalg.norm(neck - top)
        rel = pts - (hc + down * HEAD_ZONE[2] * R)
        ax, lat = rel @ down, rel @ np.array([-down[1], down[0]])
        q = np.sqrt((lat / (HEAD_ZONE[0] * R)) ** 2 + (ax / (HEAD_ZONE[1] * R)) ** 2)
        a = np.clip((HEAD_ZONE[3] - q) / (HEAD_ZONE[3] - 1.0), 0, 1)[:, None]
        rest = w.copy()
        rest[:, jh] = 0
        rest_sum = rest.sum(1, keepdims=True)
        rest = np.where(rest_sum > 1e-12, rest / np.maximum(rest_sum, 1e-12), w)
        own = np.zeros_like(w)
        own[:, jh] = 1
        self.w = a * own + (1 - a) * rest

    def apply(self, joints: dict[str, np.ndarray], widths: dict[tuple[str, int], float]) -> np.ndarray:
        out = 0
        for j, (name, k, a0, b0) in enumerate(self.segs):
            a, b = joints[name][k], joints[name][k + 1]
            ab = b - a
            nrm = np.array([-ab[1], ab[0]]) / np.linalg.norm(ab)
            t = self.t[:, j:j + 1]
            if name.startswith("arm") and k == 0:
                # the shoulder's flesh past the upper arm's top (deltoid, upper trapezius) is that arm's flesh
                # too: it comes in toward the joint as the arm slims, not only across the bone
                slim = widths[(name, k)] / (np.linalg.norm(ab) / np.linalg.norm(b0 - a0))
                t = np.where(t < 0, t * slim, t)
            p = a + t * ab + (self.s[:, j:j + 1] * widths[(name, k)]) * nrm
            out = out + self.w[:, j:j + 1] * p
        return out


class Rigid:
    """A boneless drawing's "skin": every point stays where it is drawn (a gyoji; no body fitting)."""

    def __init__(self, dr: Drawing, pts: np.ndarray):
        self.segs = dr.bone_segments()
        self.pts = pts
        self.w = np.ones((len(pts), 1))

    def apply(self, joints=None, widths=None) -> np.ndarray:
        return self.pts.copy()


GIRTH_CORE = ("mawashi", "abdomen", "thigh")     # the parts whose mean width follows weight per height
# the soft parts that factor narrows; chest, shoulders, hips and feet are the frame, which a thin body keeps
# (narrowing the chest under the neck's full width kinked the trapezius lines into lumps beside the head)
GIRTH_SOFT = ("mawashi", "abdomen", "thigh", "upper_arm", "forearm", "shin")


def girth(build: float) -> dict[str, float]:
    t = float(np.clip(build, 0, 1))
    return {k: (1 - t) * BUILD_LEAN[k] + t * BUILD_MASSIVE[k] for k in BUILD_LEAN}


def body_pose(dr: Drawing, height_cm: float, weight_kg: float, ref=TEMPLATE_BODIES["median"], unit: float = 1.0):
    """Joints and per-bone width scales for a body, the drawing being the reference body `ref`; `unit`
    scales the whole figure (templates drawn at different sizes put on one scale)."""
    lo, _, hi = PopulationConfig().weight_kg
    # the build's shape (where the weight goes) at the weight this body's build would have at the template's
    # height; then one factor brings the trunk's mean width to the width a body of this weight and height has
    # against the template's, sqrt((m / h) / (m0 / h0)): a tall light body's curves come in toward the bones
    w_eff = weight_kg * (ref[0] / height_cm) ** 2
    g, g0 = girth((w_eff - lo) / (hi - lo)), girth((ref[1] - lo) / (hi - lo))
    ratio = {k: g[k] / g0[k] for k in g}
    k = height_cm / ref[0] * unit
    want = math.sqrt((weight_kg / height_cm) / (ref[1] / ref[0]))
    have = height_cm / ref[0] * float(np.mean([ratio[c] for c in GIRTH_CORE]))
    ratio = {c: r * (want / have if c in GIRTH_SOFT else 1.0) for c, r in ratio.items()}
    origin = np.array([dr.centre, dr.ground])
    sc = lambda p: origin + (p - origin) * k
    joints = {"spine": sc(dr.chains["spine"])}
    pelvis_x = joints["spine"][0, 0]
    for name, spacing in (("arm_l", "shoulder_spacing"), ("arm_r", "shoulder_spacing"),
                          ("leg_l", "hip_spacing"), ("leg_r", "hip_spacing")):
        c = sc(dr.chains[name])
        root = c[0].copy()
        root[0] = pelvis_x + (root[0] - pelvis_x) * ratio[spacing]
        joints[name] = c + (root - c[0])
    widths = {}
    for name, chain in dr.chains.items():
        keys = SPINE_KEYS if name == "spine" else ARM_KEYS if name.startswith("arm") else LEG_KEYS
        for i in range(len(chain) - 1):
            key = keys[min(i, len(keys) - 1)]       # a chain with more points: the last key goes on
            widths[(name, i)] = k * (ratio[key] if key else 1.0)
    return joints, widths


# ------------------------------------------------------------------ rendering

def stroke_polygon(p: np.ndarray, width: float, free0: bool, free1: bool, rng) -> np.ndarray:
    """A tapered stroke round polyline p: full width where it meets a line, tapering at free ends."""
    seg = np.linalg.norm(np.diff(p, axis=0), axis=1)
    s = np.r_[0, np.cumsum(seg)]
    L = s[-1]
    taper = min(TAPER, 0.35 * L)
    w = np.full(len(p), width)
    for free, d in ((free0, s), (free1, L - s)):
        if free:
            u = np.clip(d / taper, 0, 1)
            w *= TAPER_TIP + (1 - TAPER_TIP) * np.sin(u * math.pi / 2) ** 0.8
    # a slow swell along the line, as a brush's pressure
    ph = rng.uniform(0, 2 * math.pi, 2)
    w *= 1 + 0.08 * np.sin(s / 23 + ph[0]) + 0.05 * np.sin(s / 9 + ph[1])
    tang = np.gradient(p, axis=0)
    tang /= np.maximum(np.linalg.norm(tang, axis=1, keepdims=True), 1e-9)
    nrm = np.stack([-tang[:, 1], tang[:, 0]], 1)
    left, right = p + nrm * (w / 2)[:, None], p - nrm * (w / 2)[:, None]
    cap0 = [p[0] - tang[0] * w[0] / 2] if not free0 else []
    cap1 = [p[-1] + tang[-1] * w[-1] / 2] if not free1 else []
    return np.concatenate([left, np.array(cap1).reshape(-1, 2), right[::-1], np.array(cap0).reshape(-1, 2)])


def dilate(mask: np.ndarray, r: int) -> np.ndarray:
    """Square dilation by r pixels (doubling shifts)."""
    out = mask.copy()
    for axis in (0, 1):
        done = 0
        while done < r:
            step = min(max(done, 1), r - done)
            a = out.copy()
            if axis == 0:
                a[step:] |= out[:-step]
                a[:-step] |= out[step:]
            else:
                a[:, step:] |= out[:, :-step]
                a[:, :-step] |= out[:, step:]
            out = a
            done += step
    return out


def grow_into(ids: np.ndarray, room: np.ndarray, steps: int) -> np.ndarray:
    """Labels grown back out (4-neighbours, `steps` pixels at most) over the unlabelled pixels of room: the regions
    found inside thickened lines given their pixels under the thickening back, no region crossing a real line. What
    no region reaches (a piece the thickening swallowed whole) becomes regions of its own."""
    ids = ids.copy()
    for _ in range(steps):
        changed = False
        for sh in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nb = np.roll(ids, sh, axis=(0, 1))
            take = (ids == 0) & room & (nb > 0)
            if take.any():
                ids[take] = nb[take]
                changed = True
        if not changed:
            break
    left = room & (ids == 0)
    if left.any():
        rest = Regions(left).ids
        ids[left] = rest[left] + ids.max()
    return ids


def box_mean(a: np.ndarray, r: int) -> np.ndarray:
    """The mean over a (2r+1)^2 box round each pixel (zero padded), by cumulative sums."""
    for axis in (0, 1):
        c = np.cumsum(np.pad(a, [(r + 1, r) if ax == axis else (0, 0) for ax in (0, 1)]), axis=axis)
        a = (np.take(c, range(2 * r + 1, c.shape[axis]), axis=axis) - np.take(c, range(0, c.shape[axis] - 2 * r - 1),
                                                                                   axis=axis))
    return a / (2 * r + 1) ** 2


def soften_seams(core: np.ndarray, ys: np.ndarray, xs: np.ndarray, fine: np.ndarray, coarse: np.ndarray,
                 ink: np.ndarray, R: int) -> np.ndarray:
    """The flush smoothed across the seams the thickened lines leave inside a gap (two fine regions meeting where
    no line is drawn: a straight front), within R of them and within the drawn region, never across a line."""
    H, W = fine.shape
    open_ = ~dilate(ink, 2)
    seam = np.zeros((H, W), bool)
    for sh in ((1, 0), (0, 1)):
        nb = np.roll(fine, sh, axis=(0, 1))
        seam |= (fine != nb) & (fine > 0) & (nb > 0) & open_
    if not seam.any():
        return core
    band = dilate(seam, R)
    C = np.zeros((H, W))
    C[ys, xs] = core
    out = C.copy()
    rr = max(R // 2, 1)
    for g in np.unique(coarse[band & (coarse > 0)]):
        m = coarse == g
        yy, xx = np.nonzero(m)
        y0, y1, x0, x1 = max(yy.min() - 2 * rr, 0), yy.max() + 2 * rr + 1, max(xx.min() - 2 * rr, 0), xx.max() + 2 * rr + 1
        mm = m[y0:y1, x0:x1].astype(float)
        num, den = C[y0:y1, x0:x1] * mm, mm
        for _ in range(2):                          # two boxes: near a Gaussian, the region's own pixels only
            num, den = box_mean(num, rr), box_mean(den, rr)
        sm = num / np.maximum(den, 1e-9)
        sel = band[y0:y1, x0:x1] & m[y0:y1, x0:x1]
        out[y0:y1, x0:x1][sel] = sm[sel]
    return out[ys, xs]


def bridges(lines: list[np.ndarray], free: set, close: float = CLOSE) -> list[np.ndarray]:
    """For each free end, a segment to the nearest line within 2 close (its own line only well
    along it): the gaps the fills close, as a paint program's "close gaps" does."""
    out = []
    for i, p in enumerate(lines):
        seg = np.linalg.norm(np.diff(p, axis=0), axis=1)
        s = np.r_[0, np.cumsum(seg)]
        for e in (0, -1):
            if (i, e) not in free:
                continue
            end = p[e]
            far = (s > 3 * close) if e == 0 else (s < s[-1] - 3 * close)
            best, at = 2 * close, None
            for j, q in enumerate(lines):
                if j == i:
                    q = p[far]
                if len(q) < 2:
                    continue
                d, x = nearest_on(q, end)
                if d < best:
                    best, at = d, x
            if at is not None:
                out.append(np.stack([end, at]))
    return out


def leak_point(mask: np.ndarray, a: tuple, b: tuple) -> tuple | None:
    """The narrowest point (fewest clear pixels around it) on a shortest path from a to b in mask."""
    ys, xs = np.nonzero(mask)
    y0, x0 = ys.min(), xs.min()
    m = mask[y0:ys.max() + 1, x0:xs.max() + 1]
    dist = np.full(m.shape, -1, np.int32)
    ax, ay, bx, by = a[0] - x0, a[1] - y0, b[0] - x0, b[1] - y0
    dist[ay, ax] = 0
    front = np.zeros_like(m)
    front[ay, ax] = True
    n = 0
    while dist[by, bx] < 0 and front.any():
        n += 1
        grown = front.copy()
        grown[1:] |= front[:-1]
        grown[:-1] |= front[1:]
        grown[:, 1:] |= front[:, :-1]
        grown[:, :-1] |= front[:, 1:]
        front = grown & m & (dist < 0)
        dist[front] = n
    if dist[by, bx] < 0:
        return None
    path, (y, x) = [], (by, bx)
    while dist[y, x] > 0:
        path.append((y, x))
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            yy, xx = y + dy, x + dx
            if 0 <= yy < m.shape[0] and 0 <= xx < m.shape[1] and dist[yy, xx] == dist[y, x] - 1:
                y, x = yy, xx
                break
    best, at = 1e9, None
    for y, x in path[3:-3]:
        win = m[max(y - 8, 0):y + 9, max(x - 8, 0):x + 9]
        c = int(win.sum())
        if c < best:
            best, at = c, (x + x0, y + y0)
    return at


class Regions:
    """The 4-connected regions of a mask's True pixels, labelled in one pass: each row's runs found
    with numpy, runs overlapping the row above joined (union-find over runs, not pixels). `ids` per
    pixel (0 off the mask, 1..n in order of each region's first pixel, row by row); per region its
    first pixel (`first_x`, `first_y`) and bounding box (`y0`, `y1`, `x0`, `x1`, inclusive)."""

    def __init__(self, mask: np.ndarray):
        H, W = mask.shape
        f = np.zeros((H, W + 2), np.int8)
        f[:, 1:-1] = mask
        d = np.diff(f, axis=1)
        rr, s = np.nonzero(d == 1)              # run starts, row-major
        _, e = np.nonzero(d == -1)              # run ends (exclusive), paired with the starts
        n = len(rr)
        K = W + 1
        gs, ge = rr * K + s, rr * K + e
        # runs in the row above overlapping each run: s_a < e_b and e_a > s_b
        up = rr - 1
        lo = np.searchsorted(ge, up * K + s, "right")
        hi = np.searchsorted(gs, up * K + e, "left")
        cnt = np.maximum(hi - lo, 0)
        b = np.repeat(np.arange(n), cnt)
        a = np.repeat(lo, cnt) + (np.arange(cnt.sum()) - np.repeat(np.cumsum(cnt) - cnt, cnt))
        parent = list(range(n))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        for i, j in zip(a.tolist(), b.tolist()):
            ri, rj = find(i), find(j)
            if ri != rj:
                parent[max(ri, rj)] = min(ri, rj)   # the root is the region's first run
        root = np.array([find(i) for i in range(n)], np.int64) if n else np.zeros(0, np.int64)
        firsts = np.flatnonzero(root == np.arange(n))     # in raster order already
        rid = np.zeros(n, np.int64)
        rid[firsts] = np.arange(1, len(firsts) + 1)
        run_id = rid[root]
        self.n = len(firsts)
        ln = e - s
        ids = np.zeros(H * W, np.int32)
        if n:
            pos = np.repeat(rr * W + s - (np.cumsum(ln) - ln), ln) + np.arange(ln.sum())
            ids[pos] = np.repeat(run_id, ln)
        self.ids = ids.reshape(H, W)
        self.first_x, self.first_y = np.r_[0, s[firsts]], np.r_[0, rr[firsts]]
        big = np.iinfo(np.int64).max
        self.y0, self.x0 = np.full(self.n + 1, big), np.full(self.n + 1, big)
        self.y1, self.x1 = np.full(self.n + 1, -1), np.full(self.n + 1, -1)
        np.minimum.at(self.y0, run_id, rr)
        np.maximum.at(self.y1, run_id, rr)
        np.minimum.at(self.x0, run_id, s)
        np.maximum.at(self.x1, run_id, e - 1)


def fills(ink: Image.Image, walls: Image.Image, bridge: Image.Image, seeds: list[tuple[np.ndarray, str]],
          names: list[str], problems: list[str], scale: float, leaks: list | None = None,
          origin=(0.0, 0.0), caps: list | None = None, areas: list | None = None, default: str = "skin") -> np.ndarray:
    """Labels per pixel, indices into names (BASE, then the drawing's own colours). Regions are
    bounded by the ink, the blue boundaries and the bridges; a region with no seed is `default` (skin; a gyoji's
    robe), unless a bridge cut it off a seeded region of another material (mawashi, hair, salt, ...: then that).
    Every region is found once (`Regions`) and coloured whole: a value per region, BARRIER on lines.
    caps: per seed, the most pixels its region may have for a background seed to count (a pocket of air
    that a heavier body closed is skin); areas: filled with each seed's region's pixels."""
    br = np.asarray(bridge) > 127
    barrier = dilate((np.asarray(ink) > 127) | br, 1) | (np.asarray(walls) > 127)
    H, W = barrier.shape
    reg = Regions(~barrier)
    ids = reg.ids
    FREE, BGV, BARRIER = 0, 10, 255
    col = np.zeros(reg.n + 1, np.int32)          # each region's value: FREE, BGV, or 10 + 10 * label
    edge = np.r_[ids[0, ::7], ids[H - 1, ::7], ids[::7, 0], ids[::7, W - 1]]
    col[edge[edge > 0]] = BGV                     # open to the page edge: background
    R = 6
    spots, sidx = [], []                        # (pixel, material, seed position, region) per seed; its index
    for si, (at, mat) in enumerate(seeds):
        x, y = int(round(at[0])), int(round(at[1]))
        if not (0 <= x < W and 0 <= y < H):
            continue
        if barrier[y, x]:                       # on a line: the nearest open pixel
            x0, y0 = max(x - R, 0), max(y - R, 0)
            yy, xx = np.nonzero(~barrier[y0:y + R, x0:x + R])
            if not len(xx):
                problems.append(f"seed {mat} at ({(at[0] - origin[0]) / scale:.0f},{(at[1] - origin[1]) / scale:.0f}) is buried in lines")
                continue
            j = int(((xx + x0 - x) ** 2 + (yy + y0 - y) ** 2).argmin())
            x, y = int(xx[j]) + x0, int(yy[j]) + y0
        spots.append(((x, y), mat, at, int(ids[y, x])))
        sidx.append(si)
    size = np.bincount(ids.ravel(), minlength=reg.n + 1) if caps is not None or areas is not None else None
    if areas is not None:
        areas[:] = [None] * len(seeds)
        for (_, _, _, g), si in zip(spots, sidx):
            areas[si] = int(size[g])
    if caps is not None:                        # a pocket of air a heavier body closed: no longer background
        keep = [not (m == "bg" and si < len(caps) and caps[si] is not None and size[g] > caps[si])
                for (_, m, _, g), si in zip(spots, sidx)]
        spots = [sp for sp, k in zip(spots, keep) if k]
    # seeds of two materials in one region: a gap leaks between them; find its narrowest point
    groups: dict[int, list] = {}
    for sp in spots:
        groups.setdefault(sp[3], []).append(sp)
    for g, members in groups.items():
        bg = col[g] == BGV
        mats = {m for _, m, _, _ in members} | ({"bg"} if bg else set())
        if len(mats) < 2:
            continue
        first = members[0]
        other = next((m for m in members if m[1] != first[1]), None)
        if other:
            b_at, b_mat = other[0], other[1]
        else:                                   # the first background pixel, row by row
            fb = (col[1:] == BGV).nonzero()[0]
            ys, xs = np.nonzero(np.isin(ids, fb + 1)) if len(fb) else ([0], [0])
            b_at, b_mat = (int(xs[0]), int(ys[0])), "the page edge"
        at = leak_point(ids == g, first[0], b_at) if leaks is not None else None   # slow: the drawing only
        problems.append(f"seeds {first[1]} at ({(first[2][0] - origin[0]) / scale:.0f},{(first[2][1] - origin[1]) / scale:.0f}) and {b_mat}"
                        + (f" at ({(other[2][0] - origin[0]) / scale:.0f},{(other[2][1] - origin[1]) / scale:.0f})" if other else "")
                        + " share a region: it leaks" + (f" near ({(at[0] - origin[0]) / scale:.0f},{(at[1] - origin[1]) / scale:.0f})" if at else ""))
        if at is not None and leaks is not None:
            leaks.append((np.array(at) - origin) / scale)
    edge_bg = col == BGV
    for (x, y), mat, at, g in spots:
        if edge_bg[g] and mat != "bg":
            problems.append(f"seed {mat} at ({(at[0] - origin[0]) / scale:.0f},{(at[1] - origin[1]) / scale:.0f}) is in a region open to the page edge: a gap leaks")
        col[g] = 10 + 10 * names.index(mat)     # the last seed in a region wins
    # unseeded regions, in order of their first pixel: across a bridge from a mawashi / hair region, that,
    # if it outvotes the skin across bridges (votes counted on what is coloured so far); else skin
    near_bridge = dilate(br, 4)
    dv = 10 + 10 * names.index(default)
    # a sliver with no seed whose only neighbours through the lines' guard (never across a line or a bridge) are of
    # one material other than skin: a piece of that region two lines cut off where they come within the guard of
    # each other (the belt where the belly line meets the thigh's, ceremonial: on a heavy body, and as drawn)
    passable = barrier & ~(np.asarray(ink) > 127) & ~(np.asarray(walls) > 127) & ~dilate(br, 1)
    touch = {}                                  # sliver -> the regions it reaches through the guard
    for g in np.flatnonzero(col[1:] == FREE) + 1:
        y0, y1 = max(reg.y0[g] - SLIVER - 1, 0), reg.y1[g] + SLIVER + 2
        x0, x1 = max(reg.x0[g] - SLIVER - 1, 0), reg.x1[g] + SLIVER + 2
        sub = ids[y0:y1, x0:x1]
        own = sub == g
        if (~dilate(~own, SLIVER) & own).any():         # something in it more than SLIVER px from its edge: not thin
            continue
        reach = own.copy()
        pas = passable[y0:y1, x0:x1]
        for _ in range(SLIVER):
            reach |= dilate(reach, 1) & pas
        touch[g] = np.unique(sub[dilate(reach, 1) & (sub > 0) & ~own])
    skin_v = 10 + 10 * names.index("skin")
    changed = True
    while changed:                              # a chain of slivers (a channel's diagonal steps) takes it in turn
        changed = False
        for g, nbs in touch.items():
            if col[g] != FREE:
                continue
            got = col[nbs]
            got = np.unique(got[~((got == FREE) & np.isin(nbs, list(touch)))])   # slivers not yet decided: no vote
            got = np.where(got == FREE, dv, got)                                 # other unseeded: the default
            if len(got) == 1 and got[0] not in (BGV, dv, skin_v):
                col[g] = int(got[0])
                changed = True
    for g in np.flatnonzero(col[1:] == FREE) + 1:
        y0, y1 = max(reg.y0[g] - 6, 0), reg.y1[g] + 7
        x0, x1 = max(reg.x0[g] - 6, 0), reg.x1[g] + 7
        nb = near_bridge[y0:y1, x0:x1]
        c = dv
        if nb.any():
            sub = ids[y0:y1, x0:x1]
            ring = dilate(sub == g, 5) & nb
            got = np.where(sub[ring] > 0, col[sub[ring]], BARRIER)
            votes = {10 + 10 * i: int((got == 10 + 10 * i).sum()) for i in range(1, len(names))
                     if names[i] not in ("bg", "skin", default)}
            if votes:
                best = max(votes, key=votes.get)
                if votes[best] > int((got == dv).sum()):
                    c = best
        col[g] = c
    if default != "skin":                       # a gyoji: small pockets with no seed (between toes, by an ear, a
        size = np.bincount(ids.ravel(), minlength=reg.n + 1)    # fingertip) take what they border most, not robe
        small = POCKET_CM2 * (scale * UNIT_PER_CM) ** 2
        seeded = {sp[3] for sp in spots}
        for g in sorted(np.flatnonzero((size[1:] < small) & (col[1:] == dv)) + 1, key=lambda g: -size[g]):
            if g in seeded:
                continue
            y0, y1 = max(reg.y0[g] - 14, 0), reg.y1[g] + 15
            x0, x1 = max(reg.x0[g] - 14, 0), reg.x1[g] + 15
            sub = ids[y0:y1, x0:x1]
            ring = dilate(sub == g, 12) & (sub != g) & (sub > 0)   # across the line round it
            got = col[sub[ring]]
            got = got[(got != BGV) & (got != FREE)]
            if len(got):
                vals, n = np.unique(got, return_counts=True)
                col[g] = int(vals[n.argmax()])
    col[0] = BARRIER
    a = col[ids]
    lab = np.where(a == BARRIER, -1, a // 10 - 1)
    # first along the paper the lines leave open (the guard round each line, bridges), never across a line: two
    # lines a heavier body brought within the guard of each other closed the belt's channel between them, which
    # then grew in from the skin across the lines (Gilded Throne's ceremonial)
    solid = (np.asarray(ink) > 127) | (np.asarray(walls) > 127)
    P = np.full((H + 2, W + 2), -2, lab.dtype)
    P[1:-1, 1:-1] = lab
    pend = np.flatnonzero(((lab < 0) & ~solid).ravel())
    pend = (pend // W + 1) * (W + 2) + pend % W + 1
    flat = P.ravel()
    for _ in range(4 * max(H, W)):
        got = np.full(len(pend), -1, lab.dtype)
        for off in (1, -1, W + 2, -(W + 2)):
            nb = flat[pend + off]
            got = np.where((got < 0) & (nb >= 0), nb, got)
        took = got >= 0
        if not took.any():
            break
        flat[pend[took]] = got[took]
        pend = pend[~took]
    lab = P[1:-1, 1:-1].copy()
    # then in under the lines
    for _ in range(64):
        changed = False
        for sh in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nb = np.roll(lab, sh, axis=(0, 1))
            take = (lab < 0) & (nb >= 0)
            if take.any():
                lab[take] = nb[take]
                changed = True
        if not changed:
            break
    lab[lab < 0] = 1
    return lab


def materials(dr: "Drawing", extra) -> list[str]:
    """Label order: BASE, then every other colour the seeds name (and the drawing's default fill), sorted."""
    return BASE + sorted(({m for _, m in dr.seeds + list(extra)} | {dr.default_fill}) - set(BASE))


# ------------------------------------------------------------------ body hair

# per style (the roster's "body_hair", assets/body_hair): cm for a hair's length and the spacing of their roots,
# width a share of an outline's (INK_W: the hairs as thick as the bodywork's lines)
HAIR = {"straight": {"length": 2.2, "spacing": 1.14, "width": 1.0},
        "wavy": {"length": 2.4, "spacing": 1.27, "width": 1.0},
        "curly": {"length": 2.3, "spacing": 1.47, "width": 1.0},
        "stubble": {"length": 0.4, "spacing": 0.73, "width": 1.0}}
HAIR_EDGE = 0.15        # the chance of a root at a patch's edge; 1 from HAIR_CORE (of the deepest point's depth) in
HAIR_CORE = 0.6
HAIR_FULL = 5.0         # cm deep: a patch this deep (a chest) fades over HAIR_CORE of it; a smaller one (a tuft by
                        # the belt) over that share times its depth / HAIR_FULL, so it fills nearly to its edge
HAIR_CLEAR = 2.0        # render px a hair keeps from the outlines
HAIR_KEEP = 0.4         # a hair meeting an outline is cut there, kept if this share of its length is left


def inside(poly: np.ndarray, pts: np.ndarray) -> np.ndarray:
    """Even-odd rule, pts (n, 2) against a closed polygon."""
    a, b = poly, np.roll(poly, -1, axis=0)
    x, y = pts[:, :1], pts[:, 1:]
    cross = ((a[:, 1] > y) != (b[:, 1] > y)) & \
        (x < (b[:, 0] - a[:, 0]) * (y - a[:, 1]) / np.where(b[:, 1] == a[:, 1], 1e-9, b[:, 1] - a[:, 1]) + a[:, 0])
    return cross.sum(1) % 2 == 1


def edge_dist(poly: np.ndarray, pts: np.ndarray) -> np.ndarray:
    a, b = poly, np.roll(poly, -1, axis=0)
    ab = b - a
    t = np.clip(((pts[:, None] - a) * ab).sum(2) / np.maximum((ab * ab).sum(1), 1e-9), 0, 1)
    return np.linalg.norm(pts[:, None] - (a + t[..., None] * ab), axis=2).min(1)


def hair_strokes(poly: np.ndarray, style: str, rng, trail: bool = False) -> list[np.ndarray]:
    """Hairs over a posed patch (drawing units): roots on a jittered grid, many in the middle and few toward the
    edge; each grows away from the patch's centre (a trail, below the belly's middle: downward, drawn in a little),
    in the style's shape."""
    h = HAIR.get(style, HAIR["straight"])
    L, sp = h["length"] * UNIT_PER_CM, h["spacing"] * UNIT_PER_CM
    lo, hi = poly.min(0), poly.max(0)
    gx, gy = np.meshgrid(np.arange(lo[0], hi[0], sp), np.arange(lo[1], hi[1], sp * 0.87))
    gx = gx + (np.arange(gx.shape[0])[:, None] % 2) * sp / 2               # staggered rows
    roots = np.stack([gx.ravel(), gy.ravel()], 1) + rng.uniform(-0.35, 0.35, (gx.size, 2)) * sp
    roots = roots[inside(poly, roots)]
    if not len(roots):
        return []
    depth = edge_dist(poly, roots)
    dmax = max(depth.max(), 1e-6)
    t = np.clip(depth / (HAIR_CORE * dmax * min(1.0, dmax / (HAIR_FULL * UNIT_PER_CM))), 0, 1)
    roots = roots[rng.random(len(roots)) < HAIR_EDGE + (1 - HAIR_EDGE) * t * t * (3 - 2 * t)]
    c = poly.mean(0)
    w = hi[0] - lo[0]
    out = []
    for r in roots:
        v = r - c
        if trail:            # down, drawn in a little toward the trail's middle line
            d = np.array([-0.35 * v[0] / max(w / 2, 1e-6), 1.0])
        else:                # out from the middle, leaning down
            d = v / max(np.linalg.norm(v), 1e-6) + np.array([0.0, 0.45])
        ang = math.atan2(d[1], d[0]) + rng.normal(0, 0.25)
        d = np.array([math.cos(ang), math.sin(ang)])
        n = np.array([-d[1], d[0]])
        l = L * rng.uniform(0.7, 1.2)
        tt = np.linspace(0, 1, 12)[:, None]
        if style == "wavy":
            q = r + d * l * tt + n * 0.13 * l * np.sin(2 * math.pi * 1.1 * tt + rng.uniform(0, 2 * math.pi))
        elif style == "curly":            # an open hook, curling tighter as it goes
            turn = rng.uniform(0.9, 1.5) * math.pi * rng.choice([-1, 1])
            th = ang + turn * tt[:, 0]
            step = l / len(th) * (1.15 - 0.5 * tt[:, 0])
            q = r + np.cumsum(np.stack([np.cos(th), np.sin(th)], 1) * step[:, None], 0)
        elif style == "stubble":
            q = r + d * l * np.linspace(0, 1, 3)[:, None]
        else:
            q = r + d * l * tt + n * rng.uniform(-0.15, 0.15) * l * tt ** 2
        out.append(q)
    return out


def hair_layer(polys, style: str, lab: np.ndarray, skin_code: int, ink: Image.Image, scale: float, ss: int,
               rng, belly_y: float) -> Image.Image:
    """The hairs as ink coverage (W x H), each kept only if it lies wholly on skin, clear of the outlines."""
    H, W = lab.shape
    clear = ~dilate(np.asarray(ink) > 60, int(math.ceil(HAIR_CLEAR))) & (lab == skin_code)
    layer = Image.new("L", (W * ss, H * ss), 0)
    d = ImageDraw.Draw(layer)
    width = INK_W * HAIR.get(style, HAIR["straight"])["width"]
    for poly in polys:
        for q in hair_strokes(poly, style, rng, trail=float(poly[:, 1].mean()) > belly_y):
            # cut where it first meets an outline (or leaves the skin): hairs run up to a line, not over it
            seg = np.linalg.norm(np.diff(q, axis=0), axis=1)
            s_ = np.concatenate([[0], np.cumsum(seg)])
            if s_[-1] <= 0:
                continue
            fine = np.linspace(0, s_[-1], 32)
            qf = np.stack([np.interp(fine, s_, q[:, 0]), np.interp(fine, s_, q[:, 1])], 1)
            px = np.round(qf * scale).astype(int)
            ok = (px[:, 0] >= 0) & (px[:, 1] >= 0) & (px[:, 0] < W) & (px[:, 1] < H)
            ok[ok] = clear[px[ok, 1], px[ok, 0]]
            k = len(ok) if ok.all() else int(np.argmin(ok))
            if k < len(ok):
                if fine[max(k - 1, 0)] < HAIR_KEEP * s_[-1]:
                    continue
                q = qf[:k]
            d.polygon([tuple(v) for v in stroke_polygon(q, width, True, True, rng) * scale * ss], fill=255)
    return layer.resize((W, H), Image.LANCZOS)


LINE_SIDE = 4.0         # render px either side of a line where its two regions are read
LINE_TURN = 0.3         # rad: a line turning less than this is too straight to say which side it wraps


def line_owners(lines, lab: np.ndarray, names: list[str], scale: float) -> list[int]:
    """Each line's owner (a label), whose hue it takes: the region on both its
    sides; between two, the side it curves round (a contour wraps the body in front: the belly's lower edge over
    the belt is the belly's); too straight to tell, the skin. Background never owns a line."""
    H, W = lab.shape
    skin = names.index("skin")
    out = []
    for p in lines:
        q = p * scale
        if len(q) < 2:
            out.append(skin)
            continue
        t = np.gradient(q, axis=0)
        t /= np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-9)
        n = np.stack([-t[:, 1], t[:, 0]], 1)
        sides = []
        for sgn in (1, -1):
            sp = np.round(q + sgn * n * LINE_SIDE).astype(int)
            ok = (sp[:, 0] >= 0) & (sp[:, 0] < W) & (sp[:, 1] >= 0) & (sp[:, 1] < H)
            v = lab[sp[ok, 1], sp[ok, 0]]
            v = v[v > 0]                                   # 0: the background
            sides.append(int(np.bincount(v).argmax()) if len(v) else None)
        a, b = sides
        if a is None or b is None or a == b:
            out.append(a if a is not None else b if b is not None else skin)
            continue
        turn = float((t[:-1, 0] * t[1:, 1] - t[:-1, 1] * t[1:, 0]).sum())   # > 0: bending toward +n (a's side)
        out.append(a if turn > LINE_TURN else b if turn < -LINE_TURN else skin if skin in (a, b) else a)
    return out


def flush_core(dr: Drawing, pose, pad, scale: float, ys: np.ndarray, xs: np.ndarray,
               region_map: np.ndarray | None = None, parent_map: np.ndarray | None = None) -> np.ndarray | None:
    """Each pixel (ys, xs: render px) its flush core (FLUSH_CORE): how far out along the posed limbs it lies, blended
    over the bone segments by the skinning's own weights (Skin: distance in units of each bone's half width inside
    its flesh, from its surface in units of at most REACH outside it; spine segments core 0), so an arm runs into
    the chest smoothly. The drawing's lines stop it: in a region the lines enclose (`region_map`, render px, 0 on a
    line) only the bones that run through that region count, so a fist doesn't glow onto the belly it rests on; a
    region no bone runs through (a finger, a muscle's bulge) takes those of the wider region it lies in (`parent_map`:
    the regions as the fills close gaps, where the flush closes wider ones), else them all. None for a drawing
    without limbs."""
    joints, widths = pose
    if not dr.radii or not any(n.startswith(("arm", "leg")) for n in joints):
        return None
    p = np.stack([xs, ys], 1).astype(float) / scale - pad
    segs = [(name, k, joints[name][k], joints[name][k + 1]) for name in joints for k in range(len(joints[name]) - 1)]
    def through(rmap):                               # allow[region, seg]: the regions each bone runs through
        H, W = rmap.shape
        allow = np.zeros((int(rmap.max()) + 1, len(segs)), bool)
        for j, (_, _, a, b) in enumerate(segs):
            L = np.linalg.norm(b - a) * scale
            q = ((a + pad)[None] + np.linspace(0, 1, max(int(L / 2), 2))[:, None] * (b - a)[None]) * scale
            qi = np.round(q).astype(int)
            ok = (qi[:, 0] >= 0) & (qi[:, 0] < W) & (qi[:, 1] >= 0) & (qi[:, 1] < H)
            r = rmap[qi[ok, 1], qi[ok, 0]]
            r = r[r > 0]
            if len(r):                              # a fair share of it: the spine clipping a forearm's region
                cnt = np.bincount(r, minlength=len(allow))      # at the neck doesn't count
                allow[:, j] = cnt >= FLUSH_SHARE * len(r)
        for j in range(len(segs) - 1, 0, -1):       # and toward the root: a shin through it brings its thigh,
            if segs[j][1]:                           # so the flush rises along the limb, not from the knee
                allow[:, j - 1] |= allow[:, j]
        allow[0] = True                              # lines: every bone
        return allow

    rid = None
    if region_map is not None:
        rid = region_map[ys, xs]
        allow = through(region_map)
        none = ~allow.any(1)
        if parent_map is not None and none.any():   # no bone runs through: the wider region's
            up = through(parent_map)
            up[~up.any(1)] = True
            par = np.zeros(len(allow), int)
            par[region_map[ys, xs]] = parent_map[ys, xs]
            allow[none] = up[par[none]]
        allow[~allow.any(1)] = True                  # still none: every bone
    ws, vs, inside = {}, {}, {}
    for j, (name, k, a, b) in enumerate(segs):
        ab = b - a
        L2 = float(ab @ ab)
        if L2 < 1e-9:
            continue
        t = ((p - a) @ ab) / L2
        d = np.linalg.norm(p - (a + np.clip(t, 0, 1)[:, None] * ab), axis=1)
        r = max(dr.radii.get((name, k), 1.0) * widths.get((name, k), 1.0), 1e-6)
        dn = np.where(d < r, d / r, 1 + (d - r) / min(r, REACH))
        w = (dn + 0.05) ** -SHARP
        if rid is not None:
            w = w * allow[rid, j]
        v = np.zeros(len(p))
        if name.startswith(("arm", "leg")):
            c0, c1 = FLUSH_CORE[min(k, len(FLUSH_CORE) - 1)]
            v = c0 + (c1 - c0) * np.clip(t, 0, 1)
            if k == len(joints[name]) - 2:           # past the chain's end: on toward the fingertips / toes
                v = np.maximum(v, np.clip(c1 + (1 - c1) * (t - 1) / FLUSH_PAST, c1, 1))
            # inside its flesh a limb's part is drawn over what lies behind it (a folded forearm over its upper arm,
            # a hand over the chest), which the skin weights can't see: there it is its own core. A part's core
            # agrees with its neighbour's at the joint, so nothing steps there
            e = np.clip((dn - FLUSH_OVER) / (1 - FLUSH_OVER), 0, 1)
            on = e * e * (3 - 2 * e)                 # gone inside FLUSH_OVER of its half width, back at its edge
            inside[j] = on if rid is None else np.where(allow[rid, j], on, 1.0)
        ws[j], vs[j] = w, v
    core = sum(ws[j] * vs[j] for j in ws) / np.maximum(sum(ws.values()), 1e-300)
    for j in sorted(inside):                         # root to end along each limb: the nearer part last
        core = core * inside[j] + vs[j] * (1 - inside[j])
    return core


def render(dr: Drawing, skin_pts: Skin, pose, colours: dict, scale: float, rng, seeds_extra,
           problems: list[str], leaks: list | None = None, frame=None, hair: str | None = None,
           lines_mode: str = "all", alpha: bool = False, masks: dict | None = None) -> Image.Image:
    """alpha: RGBA, the background region clear (but for the figure's outer line, and blocks misregistered
    over it). frame: (W, H, offset): that many pixels, the drawing moved by offset (drawing units); else the
    page with a margin round it, so a taller body's outstretched fist stays on it. hair: a body hair style,
    drawn over the drawing's hair patches (their points skinned after the ovals'). lines_mode: LINES: "dark" every
    line in INK (ukiyo-e's own), "hair" the body hair in the replays' tone, "all" the outlines and face too. masks: a
    dict to fill with "robe" (a gyoji's main robe block, an L image: 255 on it, the lines over it taken out), for the
    viewer's robe pattern."""
    joints, widths = pose
    if frame:
        pad = np.asarray(frame[2], float)
    else:
        pad = np.array([PAD * dr.size[0], PAD * dr.size[1]])
    allpts = skin_pts.apply(joints, widths) + pad
    counts = np.cumsum([0] + [len(p) for p in dr.ink] + [len(p) for p in dr.walls] + [1] * len(dr.seeds + seeds_extra))
    lines = dr.pin_ends([allpts[counts[i]:counts[i + 1]] for i in range(len(dr.ink))])
    walls = [allpts[counts[len(dr.ink) + i]:counts[len(dr.ink) + i + 1]] for i in range(len(dr.walls))]
    seed_at = allpts[counts[len(dr.ink) + len(dr.walls)]:counts[-1]]
    ovals = [(kind, allpts[counts[-1] + 5 * i:counts[-1] + 5 * i + 5]) for i, (kind, _) in enumerate(dr.ovals)]
    seeds = [(seed_at[i] * scale, m) for i, (_, m) in enumerate(dr.seeds + seeds_extra)]

    W, H = frame[:2] if frame else (int((dr.size[0] + 2 * pad[0]) * scale), int((dr.size[1] + pad[1]) * scale))
    ss = 3                                                        # supersampling for the ink
    ink = Image.new("L", (W * ss, H * ss), 0)
    d = ImageDraw.Draw(ink)
    for i, p in enumerate(lines):
        poly = stroke_polygon(p, INK_W * dr.weight[i], (i, 0) in dr.free, (i, -1) in dr.free, rng)
        d.polygon([tuple(q) for q in poly * scale * ss], fill=255)
    ink_hi = ink
    ink = ink.resize((W, H), Image.LANCZOS)
    wall = Image.new("L", (W, H), 0)
    dw = ImageDraw.Draw(wall)
    for p in walls:
        dw.line([tuple(q) for q in p * scale], fill=255, width=max(1, int(scale)))
    bridge = Image.new("L", (W, H), 0)
    db = ImageDraw.Draw(bridge)
    for p in bridges(lines, dr.free):
        db.line([tuple(q) for q in p * scale], fill=255, width=max(1, int(round(scale))))
    names = materials(dr, seeds_extra)
    drawn = getattr(dr, "seed_area", None)      # each seed's region as drawn (drawing units^2), once measured
    caps = [None if a is None else a * scale ** 2 * BG_GROW for a in drawn] if drawn else None
    areas = [] if leaks is not None else None   # as drawn (load_pose): measure them
    lab = fills(ink.point(lambda v: 255 if v > 60 else 0), wall, bridge, seeds, names, problems, scale, leaks,
                pad * scale, caps, areas, dr.default_fill)
    if areas is not None:
        dr.seed_area = [None if a is None else a / scale ** 2 for a in areas]

    paper = hex_rgb(PAPER)
    yy, xx = np.mgrid[0:H, 0:W]
    grain = 1 + 0.025 * np.sin(xx * 0.9 + np.sin(yy * 0.05) * 3) * np.sin(yy * 0.13) \
        + 0.02 * (rng.random((H, W)) - 0.5)
    img = np.ones((H, W, 3)) * paper
    bgc = names.index("bg") if "bg" in names else -1
    cover = np.zeros((H, W), bool)                  # printed by a block other than the background's
    src = np.full((H, W), -1)                       # which block printed each pixel last
    for code, mat in enumerate(names):
        m = lab == code
        if not m.any():
            continue
        off = rng.normal(0, MISREG * scale, 2).round().astype(int)
        # the block where it belongs and where the offset put it (a printer's trap), so the offset
        # leaves no paper slivers; later blocks print over earlier ones
        m = m | np.roll(m, tuple(off), axis=(0, 1))
        img[m] = colours[mat] if mat in colours else hex_rgb(mat)
        src[m] = code
        if code != bgc:
            cover |= m
    # the look pass: down the figure (its printed top to its foot) and, on a wrestler's skin, out along the limbs
    rows = np.nonzero((cover | (np.asarray(ink) > 60)).any(1))[0]
    top, bottom = (rows.min(), rows.max()) if len(rows) else (0, H - 1)
    skin_field = None
    for mat in GRADED:
        if mat not in names or mat not in colours:
            continue
        m = src == names.index(mat)
        ys, xs = np.nonzero(m)
        if not len(ys):
            continue
        t = (ys - top) / max(bottom - top, 1)
        core = None
        if mat == "skin":                           # the drawn regions, bounded as fills() bounds them
            barrier = dilate((np.asarray(ink) > 127) | (np.asarray(bridge) > 127), 1) | (np.asarray(wall) > 127)
            free = m & ~barrier
            fine = Regions(free).ids
            coarse = Regions(free).ids
            R = int(round(FLUSH_CLOSE * scale))
            if R > 1:                               # the lines thickened for the flush alone: gaps under 2 FLUSH_CLOSE
                fine = grow_into(Regions(free & ~dilate(np.asarray(ink) > 127, R)).ids, free, 6 * R)   # closed
            core = flush_core(dr, pose, pad, scale, ys, xs, fine, coarse)
            if core is not None and R > 1:
                core = soften_seams(core, ys, xs, fine, coarse, np.asarray(ink) > 127, R)
        img[ys, xs] = look_grade(np.broadcast_to(colours[mat], (len(ys), 3)), t, core)
        if mat == "skin":                           # the nose's fill (on the head: no flush)
            skin_field = look_grade(np.broadcast_to(colours[mat], (H, 3)),
                                    (np.arange(H) - top) / max(bottom - top, 1))[:, None, :]
    if not alpha:                                   # an export's paper grain is the viewer's (ukiyoe_figure.gdshader)
        img *= grain[..., None]
    skin3 = colours.get("skin_3d", colours["skin"])
    fink = shade(skin3, LINE_MIX) if lines_mode == "all" else None
    if colours.get("anon"):                     # no face: the head in shadow
        c, R = head_circle(lines, joints["spine"][-1] + pad, joints["spine"][-2] + pad)
        head_shadow(img, (lab != bgc) & (np.asarray(ink) < 100), c * scale, R * scale,
                    joints["spine"][-1] - joints["spine"][-2])
    elif ovals:
        before = img.copy()                     # the cover patches put back over the features (below)
        eyes = sorted([o for k, o in ovals if k == "eye"], key=lambda o: o[0][0])
        squash, gaze = POSE_FACE.get(dr.name.rsplit("_", 1)[0], (1.0, 0.0))

        def bowed(o):                           # the oval's height times squash, about its centre
            o = o.copy()
            o[3:5] = o[0] + (o[3:5] - o[0]) * squash
            return o
        art, res = feature("eyes", colours["eyes"], gaze)
        eye_marks = []                          # per eye: the image before it, where it painted (hide_far_eye)
        for i, o in enumerate(eyes):
            # the art's eye is the image-left one, on the screen left; the screen-right eye is it mirrored
            pre = img.copy()
            paint_feature(img, art if i == 0 else art[:, ::-1], bowed(o) * scale, EYE_CANON, EYE_SCALE, fink, res)
            eye_marks.append((pre, (img != pre).any(-1)))
        mouths = [o for k, o in ovals if k == "mouth"]
        if len(eyes) == 2 and MOUTH_DROP:       # down the face, square to the eyes' line
            e0, e1 = eyes[0][0], eyes[1][0]
            ey = np.array([-(e1 - e0)[1], (e1 - e0)[0]]) / (np.linalg.norm(e1 - e0) + 1e-9)
            mouths = [o + ey * float((o[0] - (e0 + e1) / 2) @ ey) * MOUTH_DROP for o in mouths]
        art, res = feature("mouths", colours["mouth"])
        for o in mouths:
            paint_feature(img, art, bowed(o) * scale, MOUTH_CANON, MOUTH_SCALE, fink, res)
        if FACES == "sheet":
            nose_and_brows(img, dr, lines, joints, pad, [bowed(o) * scale for o in eyes],
                           bowed(mouths[0]) * scale if mouths else None, colours, scale, fink,
                           next((o * scale for k, o in ovals if k == "nose"), None),
                           np.broadcast_to(skin_field if skin_field is not None else np.asarray(colours["skin"]),
                                           (H, W, 3)) * (grain[..., None] if not alpha else 1.0),
                           eye_marks)
        if dr.cover:                            # skin in front of the face: what the features painted there goes
            i = counts[-1] + 5 * len(dr.ovals) + sum(len(p) for p in dr.hair)
            cov = Image.new("L", (W, H), 0)
            dc = ImageDraw.Draw(cov)
            for p in dr.cover:
                dc.polygon([tuple(q) for q in allpts[i:i + len(p)] * scale], fill=255)
                i += len(p)
            m = np.asarray(cov) > 0
            img[m] = before[m]
        off = (lab == bgc) & (np.asarray(ink) < 100)    # off the figure (a far eye's brow past the head): goes
        img[off] = before[off]
    else:
        c, R = head_circle(lines, joints["spine"][-1] + pad, joints["spine"][-2] + pad)
        paint_face(img, face_layers(colours["eyes"], colours["mouth"]), c * scale, R * scale, FACE_YAW, FACE_PITCH,
                   fink)
    a = np.asarray(ink).astype(float) / 255
    a_line, line_rgb = a.copy(), np.broadcast_to(hex_rgb(INK), (H, W, 3))
    if lines_mode == "all":                     # each line a near-black shade of its owner
        own = Image.new("L", (W * ss, H * ss), 0)
        do = ImageDraw.Draw(own)
        for i, (p, o) in enumerate(zip(lines, line_owners(lines, lab, names, scale))):
            poly = stroke_polygon(p, INK_W * dr.weight[i] * 1.6, True, True, np.random.default_rng(0))
            do.polygon([tuple(q) for q in poly * scale * ss], fill=o + 1)
        own = own.resize((W, H), Image.NEAREST)
        own = np.where(np.asarray(own) > 0, np.asarray(own), np.asarray(own.filter(ImageFilter.MaxFilter(5))))
        three = {m: colours[m + "_3d"] for m in names if m + "_3d" in colours} | {"skin": skin3}
        base = lambda m: three.get(m, colours.get(m, hex_rgb(m) if m.startswith("#") else hex_rgb(INK)))
        table = np.array([hex_rgb(INK)] + [shade(base(m), LINE_MIX) for m in names])
        img = img * (1 - a[..., None]) + table[own] * a[..., None]
        line_rgb = table[own]
        a = np.zeros_like(a)
    hl = None
    if hair and dr.hair:
        i = counts[-1] + 5 * len(dr.ovals)
        polys = []
        for p in dr.hair:
            polys.append(allpts[i:i + len(p)])
            i += len(p)
        sp = joints["spine"] + pad                     # a patch centred below the abdomen bone's middle: a trail
        hl = np.asarray(hair_layer(polys, hair, lab, names.index("skin"), ink, scale, ss, rng,
                                   float(sp[0][1] + sp[1][1]) / 2)).astype(float) / 255
        if lines_mode == "dark":
            a, hl = np.maximum(a, hl), None
    a = a[..., None]
    img = img * (1 - a) + hex_rgb(INK) * a
    if hl is not None:                          # the body hair a lighter shade of the skin
        img = img * (1 - hl[..., None]) + shade(skin3, HAIR_MIX) * hl[..., None]
    if masks is not None and "robe" in names:
        m = (lab == names.index("robe")) * (1 - a_line)
        masks["robe"] = Image.fromarray((np.clip(m, 0, 1) * 255).round().astype(np.uint8), "L")
    if alpha:
        out = (lab == bgc) & ~cover                 # the background: clear, but for the lines' edge over it
        img[out] = line_rgb[out]
        rgba = np.concatenate([np.clip(img, 0, 1), np.where(out, a_line, 1.0)[..., None]], axis=2)
        return Image.fromarray((rgba * 255).round().astype(np.uint8), "RGBA"), lab
    return Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8)), lab


CHECK_TINT = {"robe": "#2aa6a6", "robe2": "#4a86e8", "gunbai": "#d03030"}   # a gyoji's materials in the check


def check_image(dr: Drawing, skin: Skin, scale: float, lab: np.ndarray, names: list[str],
                leaks: list = ()) -> Image.Image:
    """Bones, each point's dominant bone, line ends, seeds, and the fills (faint) of the drawing as
    drawn; magenta segments are the bridges the fills closed gaps with (a wrong one: move the line
    end, or draw a blue boundary)."""
    W, H = int(dr.size[0] * scale), int(dr.size[1] * scale)
    tint = np.array([[214, 220, 226], [255, 226, 205], [200, 238, 240], [150, 150, 150]]
                    + [list((mix(hex_rgb(m) if m.startswith("#") else hex_rgb(CHECK_TINT.get(m, "#888888")),
                                 np.ones(3), 0.4) * 255).astype(int)) for m in names[4:]], np.uint8)
    img = Image.fromarray(tint[lab])
    d = ImageDraw.Draw(img)
    cols = {}
    hues = np.linspace(0, 1, len(skin.segs), endpoint=False)
    for j, h in enumerate(hues):
        cols[j] = tuple(int(255 * c) for c in colorsys.hsv_to_rgb(h, 0.85, 0.85))
    pts = np.concatenate(dr.ink)
    dom = skin.w[:len(pts)].argmax(1)
    for q, j in zip(pts * scale, dom):
        d.ellipse((q[0] - 1.5, q[1] - 1.5, q[0] + 1.5, q[1] + 1.5), fill=cols[j])
    for j, (name, k, a, b) in enumerate(skin.segs):
        d.line([tuple(a * scale), tuple(b * scale)], fill=cols[j], width=3)
    for kind, o in dr.ovals:
        ring = [o[0] + (o[1] - o[0]) * math.cos(t) + (o[3] - o[0]) * math.sin(t) for t in np.linspace(0, 2 * math.pi, 33)]
        d.line([tuple(q * scale) for q in ring], fill=(230, 200, 0) if kind == "eye" else (0, 170, 0), width=2)
        for e in (a, b):
            d.ellipse((e[0] * scale - 4, e[1] * scale - 4, e[0] * scale + 4, e[1] * scale + 4), outline="black")
        m = (a + b) / 2 * scale
        d.text((m[0] + 6, m[1]), f"{name}.{k}" + (f" r{dr.radii[(name, k)]:.0f}" if (name, k) in dr.radii else ""),
               fill="black")
    state_col = {"free": (220, 0, 0), "snapped": (0, 170, 0), "joined": (40, 90, 255)}
    for i, e, s in dr.ends:
        q = dr.ink[i][e] * scale
        d.ellipse((q[0] - 5, q[1] - 5, q[0] + 5, q[1] + 5), outline=state_col[s], width=2)
    for b in bridges(dr.ink, dr.free):
        d.line([tuple(q) for q in b * scale], fill=(230, 0, 200), width=3)
    for q in leaks:                             # where a region holding two materials' seeds leaks
        q = q * scale
        d.ellipse((q[0] - 22, q[1] - 22, q[0] + 22, q[1] + 22), outline=(255, 120, 0), width=5)
    for at, m in dr.seeds:
        q = at * scale
        d.rectangle((q[0] - 6, q[1] - 6, q[0] + 6, q[1] + 6), outline="black", width=2)
        d.text((q[0] + 8, q[1] - 6), m, fill="black")
    return img


# ------------------------------------------------------------------ roster

def roster() -> list[dict]:
    return [json.load(open(f, encoding="utf-8")) for f in sorted(glob.glob(os.path.join(ROOT, "data", "wrestlers", "*.json")))]


def prior() -> list[dict]:
    """The prior wrestlers (data/wrestlers/prior/: the stablemasters), what their files don't know
    filled in from the unknown's (UNKNOWN: the median body; their pose from their personality, else humble)."""
    out = []
    for f in sorted(glob.glob(os.path.join(ROOT, "data", "wrestlers", "prior", "*.json"))):
        w = json.load(open(f, encoding="utf-8"))
        out.append({"height_cm": UNKNOWN["height_cm"], "weight_kg": UNKNOWN["weight_kg"],
                    **({} if w.get("personality") else {"ukiyoe_pose": UNKNOWN["ukiyoe_pose"]}), **w})
    return out


def pick(spec: str) -> list[dict]:
    r = roster()
    if spec == "all":
        return r
    if spec == "extremes":
        bmi = lambda w: w["weight_kg"] / (w["height_cm"] / 100) ** 2
        chosen = [min(r, key=lambda w: w["height_cm"]), max(r, key=lambda w: w["height_cm"]),
                  min(r, key=bmi), sorted(r, key=bmi)[len(r) // 2], max(r, key=lambda w: w["weight_kg"])]
        out = []
        for w in chosen:
            if w not in out:
                out.append(w)
        return out
    ids = spec.split(",")
    by = {w["id"]: w for w in r + prior()} | {"unknown": UNKNOWN}
    return [by[i] for i in ids]


def templates(name: str) -> dict[str, str]:
    """variant -> drawing name: a pose's templates, or the one drawing named (as its median)."""
    found = {v: f"{name}_{v}" for v in TEMPLATE_BODIES if os.path.exists(os.path.join(SRC, f"{name}_{v}.svg"))}
    if found:
        return found
    m = re.match(r"(.+)_(" + "|".join(TEMPLATE_BODIES) + ")$", name)
    return {m.group(2) if m else "median": name}


def nearest_template(variants, weight_kg: float) -> str:
    return min(variants, key=lambda v: abs(TEMPLATE_BODIES[v][1] - weight_kg))


# the pose each personality's portrait stands in (data/personalities.json, sumo/interview.py personality_of); a
# personality whose pose isn't drawn yet stands in FALLBACK_POSE. A wrestler file's "ukiyoe_pose" picks one by hand
# (the personalities' second poses, drawn at the median body only, go to median-weight wrestlers that way, spread so
# each drawing is shared by as few as can be; "pose" is the stat card's, poses.gd)
POSE_FOR = {"grump": "salt", "worrier": "crouched", "philosopher": "thinking", "stoic": "chiri",
            "submissive": "humble", "showman": "flex"}
FALLBACK_POSE = "salt"
EXPORT = os.path.join(ROOT, "data", "ukiyoe")


def pose_for(w: dict) -> str:
    if w.get("ukiyoe_pose"):
        return w["ukiyoe_pose"]
    from sumo.interview import personality_of
    p = POSE_FOR.get(personality_of(w), FALLBACK_POSE)
    return p if templates(p) and os.path.exists(os.path.join(SRC, next(iter(templates(p).values())) + ".svg")) \
        else FALLBACK_POSE


def load_pose(pose: str, seeds=(), scale: float = 3.0, out: str | None = None, verbose: bool = True) -> dict:
    """A pose's templates, normalised and skinned: {loaded: variant -> (drawing, skin, extra seeds, units per cm
    as drawn), share, per_cm}. `out`: write each template's check image there."""
    say = print if verbose else (lambda *a, **k: None)
    tpl = templates(pose)
    say(f"{pose}: templates " + ", ".join(f"{v} ({n}, drawn for {TEMPLATE_BODIES[v][0]:.0f} cm "
                                          f"{TEMPLATE_BODIES[v][1]:.0f} kg)" for v, n in tpl.items()))
    share = POSE_STAND.get(pose.rsplit("_", 1)[0] if pose not in POSE_STAND else pose)
    if share is None:
        print(f"  ! {pose} not in POSE_STAND: taken as standing tall (1.0)")
        share = 1.0
    loaded, shares = {}, {}
    for v, name in tpl.items():
        sv = POSE_STAND.get(name, share)        # a template drawn in a posture of its own may have its own share
        shares[v] = sv
        try:
            dr = Drawing(os.path.join(SRC, name + ".svg"), stand_cm=TEMPLATE_BODIES[v][0] * sv)
        except (ValueError, SystemExit) as e:  # unfinished (no bones yet): the pose goes on without it
            print(f"  ! {name} skipped: {e}")
            continue
        extra = []
        for s in seeds:
            sk, _, rest = s.rpartition(":")
            if sk and sk != v:
                continue
            xy, mat = rest.split("=")
            extra.append((np.array([float(c) for c in xy.split(",")]) * dr.norm, mat))
        pts = np.concatenate(dr.ink + dr.walls + [a[None] for a, _ in dr.seeds + extra] + [o for _, o in dr.ovals] + dr.hair
                             + dr.cover)
        lens = np.cumsum([0] + [len(p) for p in dr.ink])
        skin = Skin(dr, pts, list(zip(lens[:-1], lens[1:])))
        n_free = sum(1 for *_, st in dr.ends if st == "free")
        n_snap = sum(1 for *_, st in dr.ends if st == "snapped")
        say(f"{name}: {len(dr.ink)} ink lines, {len(dr.walls)} boundary lines, {len(dr.seeds)} seeds, "
            f"{sum(k == 'eye' for k, _ in dr.ovals)} eye / {sum(k == 'mouth' for k, _ in dr.ovals)} mouth ovals, {len(dr.hair)} hair patches, {len(dr.cover)} cover patches "
            f"(+{len(extra)} given); ends {n_free} free, {n_snap} snapped, {len(dr.ends) - n_free - n_snap} joined")
        say("  bone half widths:", ", ".join(f"{n}.{k} {r:.0f}" for (n, k), r in dr.radii.items()))
        bs = dr.bone_share()
        say(f"  stands {sv:.0%} of standing height (POSE_STAND); the bones say {bs:.0%}"
            + (f"\n  ! the bones disagree by more than {BONE_TOL:.0%}: is the pose's share right, or the drawing's height?"
               if abs(bs - sv) > BONE_TOL else ""))
        mats = materials(dr, extra)
        if "mawashi" not in {m for _, m in dr.seeds + extra}:
            print("  ! no mawashi seed: the belt prints as skin (add a small cyan circle in it)")
        problems: list[str] = []
        leaks: list = []
        ref = TEMPLATE_BODIES[v]
        _, lab = render(dr, skin, body_pose(dr, *ref, ref=ref), looks(None), scale, np.random.default_rng(0),
                        extra, problems, leaks)
        if out:
            ox, oy = int(round(PAD * dr.size[0] * scale)), int(round(PAD * dr.size[1] * scale))
            lab = lab[oy:oy + int(dr.size[1] * scale), ox:ox + int(dr.size[0] * scale)]
            check_image(dr, skin, scale, lab, mats, leaks).save(os.path.join(out, f"check_{v}.png"))
        if problems or verbose:
            print(f"  {name} as drawn:" + ("".join(f"\n    ! {p}" for p in problems) or " no leaks"))
        top = min(float(p[:, 1].min()) for p in dr.ink)
        loaded[v] = (dr, skin, extra, (dr.ground - top) / ref[0])     # drawing units per cm, as drawn
    return {"loaded": loaded, "share": share, "shares": shares}


def load_gyoji(pose: str, scale: float = 3.0, out: str | None = None, verbose: bool = True) -> dict:
    """A gyoji pose (runs/ukiyoe/src/gyoji/<pose>.svg), normalised to GYOJI_CM and not skinned (Rigid), in
    load_pose's shape (one template, "median"). `out`: its check image there."""
    say = print if verbose else (lambda *a, **k: None)
    share = GYOJI_STAND.get(pose)
    if share is None:
        print(f"  ! {pose} not in GYOJI_STAND: taken as standing tall (1.0)")
        share = 1.0
    dr = Drawing(os.path.join(SRC, GYOJI_DIR, pose + ".svg"), stand_cm=GYOJI_CM * share, gyoji=True)
    pts = np.concatenate(dr.ink + dr.walls + [a[None] for a, _ in dr.seeds] + [o for _, o in dr.ovals] + dr.hair
                         + dr.cover)
    skin = Rigid(dr, pts)
    n_free = sum(1 for *_, st in dr.ends if st == "free")
    say(f"gyoji/{pose}: {len(dr.ink)} ink lines, {len(dr.walls)} boundary lines, {len(dr.seeds)} seeds ("
        + ", ".join(f"{m} {n}" for m, n in sorted({m: sum(1 for _, x in dr.seeds if x == m) for _, m in dr.seeds}.items()))
        + f"), {sum(k == 'eye' for k, _ in dr.ovals)} eye / {sum(k == 'mouth' for k, _ in dr.ovals)} mouth ovals, "
        f"{sum(k == 'nose' for k, _ in dr.ovals)} nose box; ends {n_free} free")
    problems: list[str] = []
    leaks: list = []
    _, lab = render(dr, skin, (dr.chains, {}), looks(gyoji_entry(load_gyoji_file()[0], 0)), scale,
                    np.random.default_rng(0), [], problems, leaks)
    if out:
        ox, oy = int(round(PAD * dr.size[0] * scale)), int(round(PAD * dr.size[1] * scale))
        lab = lab[oy:oy + int(dr.size[1] * scale), ox:ox + int(dr.size[0] * scale)]
        check_image(dr, skin, scale, lab, materials(dr, []), leaks).save(os.path.join(out, "check_median.png"))
    if problems or verbose:
        print(f"  {pose} as drawn:" + ("".join(f"\n    ! {p}" for p in problems) or " no leaks"))
    top = min(float(p[:, 1].min()) for p in dr.ink)
    return {"loaded": {"median": (dr, skin, [], (dr.ground - top) / GYOJI_CM)}, "share": share,
            "shares": {"median": share}}


def load_gyoji_file() -> list[dict]:
    from sumo import gyoji
    return gyoji.load()


def gyoji_entry(g: dict, seat: int) -> dict:
    """A data/gyoji.json entry as portrait() takes a wrestler: GYOJI_CM tall, `gyoji` set (looks() dresses them),
    their seat (-1: not serving today)."""
    return {**g, "gyoji": True, "seat": seat, "shikona": g.get("name", g["id"]), "height_cm": GYOJI_CM,
            "weight_kg": TEMPLATE_BODIES["median"][1]}


def pick_gyoji(spec: str) -> list[dict]:
    """top: today's GYOJI_TOP most senior (canon today); all: everyone in data/gyoji.json; or ids."""
    from sumo import canon_time, gyoji
    today = gyoji.active(canon_time.Calendar().today())
    seat = {g["id"]: i for i, g in enumerate(today)}
    if spec == "top":
        chosen = today[:GYOJI_TOP]
    elif spec == "all":
        chosen = gyoji.load()
    else:
        by = {g["id"]: g for g in gyoji.load()}
        chosen = [by[i] for i in spec.split(",")]
    return [gyoji_entry(g, seat.get(g["id"], -1)) for g in chosen]


def gyoji_pose_for(seat: int) -> str:
    """The seat's pose (GYOJI_SEAT_POSES), GYOJI_POSE where none is set or its drawing isn't pulled yet."""
    pose = GYOJI_SEAT_POSES[seat] if 0 <= seat < len(GYOJI_SEAT_POSES) else GYOJI_POSE
    if not os.path.exists(os.path.join(SRC, GYOJI_DIR, pose + ".svg")):
        print(f"  ! gyoji/{pose} not drawn yet (or not pulled): seat {seat} in {GYOJI_POSE}")
        return GYOJI_POSE
    return pose


def export_gyoji(args, pose: str | None) -> None:
    """--export --gyoji: data/ukiyoe/gyoji/<id>.png (clear background, as the wrestlers' export), <id>_robe.png (the
    main robe block, lines taken out: where ukiyoe_figure.gdshader lays the rank's pattern) and meta.json
    (canvas as data/ukiyoe/meta.json's; per gyoji the pose, seat, height, the figure's box, head and chin, and
    "faces": -1 screen left, 1 right, GYOJI_FACING's or the way the figure reaches past its head). pose: everyone's,
    else each seat's (gyoji_pose_for)."""
    os.makedirs(GYOJI_EXPORT, exist_ok=True)
    cv = canvas(args.size, args.scale)
    loaded: dict = {}
    path = os.path.join(GYOJI_EXPORT, "meta.json")
    meta = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
    meta.update({"size": list(cv["size"]), "px_per_cm": cv["px_cm"], "ground": cv["ground"]})
    meta.setdefault("gyoji", {})
    for g in pick_gyoji(args.gyoji):
        g_pose = pose or gyoji_pose_for(g["seat"])
        if g_pose not in loaded:
            loaded[g_pose] = load_gyoji(g_pose, args.scale, verbose=False)
        masks: dict = {}
        img, v, got, problems, head = portrait(g, loaded[g_pose], cv, None, args.lines, alpha=True, whole=True,
                                               masks=masks)
        img.save(os.path.join(GYOJI_EXPORT, f"{g['id']}.png"), optimize=True)
        if "robe" in masks:                             # where the viewer lays the rank's robe pattern
            masks["robe"].save(os.path.join(GYOJI_EXPORT, f"{g['id']}_robe.png"), optimize=True)
        x0 = (img.size[0] - cv["size"][0]) // 2
        a = np.asarray(img)[..., 3]
        cols, rows = np.where(a.max(0) > 128)[0], np.where(a.max(1) > 128)[0]
        fig = [int(cols.min()) - x0, int(rows.min()), int(cols.max()) - x0, int(rows.max())]
        faces = GYOJI_FACING.get(g_pose, -1 if head[0] > (fig[0] + fig[2]) / 2 else 1)
        meta["gyoji"][g["id"]] = {"pose": g_pose, "seat": g["seat"], "stands_cm": round(got, 1), "frame": [x0, 0],
                                  "figure": fig, "faces": faces,
                                  "head": [round(q, 1) for q in head[:3]], "chin": [round(q, 1) for q in head[3:]]}
        print(f"  {g['id']:<18} seat {g['seat']:>2}  {g_pose}, faces {'left' if faces < 0 else 'right'}, stands "
              f"{got:5.1f} cm" + "".join(f"\n    ! {p}" for p in problems))
    meta["gyoji"] = dict(sorted(meta["gyoji"].items()))
    json.dump(meta, open(path, "w", encoding="utf-8"), indent=1)
    print("wrote", os.path.relpath(GYOJI_EXPORT, ROOT))


def canvas(size: str, scale: float) -> dict:
    """The portraits' canvas: one scale and ground for the whole roster."""
    CW, CH = (int(v) for v in size.lower().split("x"))
    px_cm = TALLEST_AT * CH / max(w["height_cm"] for w in roster())      # one scale for the whole roster
    f = px_cm / (scale * UNIT_PER_CM)                                   # drawn big, then shrunk by this
    return {"size": (CW, CH), "ground": GROUND_AT * CH, "px_cm": px_cm, "f": f, "scale": scale,
            "drawn": (int(round(CW / f)), int(round(CH / f)))}


def portrait(w: dict, P: dict, cv: dict, hair: str | None = None, lines: str = "all", alpha: bool = False,
             whole: bool = False, masks: dict | None = None):
    """Wrestler `w` in pose P (load_pose) on canvas cv: (image, template variant, cm it stands, problems, head
    [x, y, r, chin x, chin y] in the canvas's px). alpha: RGBA, the background clear (the figure's outer line and
    misregistered blocks kept). whole: a figure wider than the canvas comes whole, on an image that much wider, the
    canvas in its middle (the same margin either side: see frame_x); else the canvas alone, the frame cutting it."""
    v = nearest_template(P["loaded"], w["weight_kg"])
    dr, skin, extra, own = P["loaded"][v]
    problems: list[str] = []
    rng = np.random.default_rng(zlib.crc32(w["id"].encode()))   # hash() changes every process
    # every drawing is normalised (UNIT_PER_CM per cm of its body standing), so its own scale is the canvas's
    rigid = isinstance(skin, Rigid)             # a gyoji: drawn as it is, at the height it was normalised to
    pose_j = (dr.chains, {}) if rigid else body_pose(dr, w["height_cm"], w["weight_kg"], ref=TEMPLATE_BODIES[v])
    joints = pose_j[0]
    (CW, CH), (RW, RH), scale, f = cv["size"], cv["drawn"], cv["scale"], cv["f"]
    if rigid:                                   # the ink within 5 cm of the ground: the feet
        ink_pts = np.concatenate(dr.ink)
        feet_x = float(ink_pts[ink_pts[:, 1] > dr.ground - 5 * UNIT_PER_CM, 0].mean())
    else:
        feet_x = np.mean([joints[n][min(2, len(joints[n]) - 1)][0] for n in ("leg_l", "leg_r")])
    offset = (RW / 2 / scale - feet_x, cv["ground"] / f / scale - dr.ground)   # feet centred, on the ground
    pts = skin.apply(*pose_j) + np.asarray(offset)
    # a figure wider than the canvas (ceremonial's outstretched arm on a heavy body) is drawn whole on a wider page
    # and cropped, so the frame cuts the limb as a print's would: drawn on the canvas alone, the cut limb's inside
    # met the page edge and printed as background
    xs = pts[:, 0] * scale
    M = int(np.ceil(max(0.0, -xs.min(), xs.max() - RW))) + (int(8 * scale) if xs.min() < 0 or xs.max() > RW else 0)
    img, _ = render(dr, skin, pose_j, looks(w), scale, rng, extra, problems, masks=masks,
                    frame=(RW + 2 * M, RH, (offset[0] + M / scale, offset[1])),
                    hair=w.get("body_hair") or hair, lines_mode=lines, alpha=alpha)
    def fit(im):                                        # the picture (and any mask) onto the canvas
        if M and whole:                                 # the canvas's own scale on the wider page
            return im.resize((CW + 2 * frame_x(M, CW, RW), CH), Image.LANCZOS)
        return (im.crop((M, 0, M + RW, RH)) if M else im).resize((CW, CH), Image.LANCZOS)
    img = fit(img)
    for k in list(masks or {}):
        masks[k] = fit(masks[k])
    # the head on the canvas (the crowd banzuke keeps heads uncovered), as render() poses the lines
    counts = np.cumsum([0] + [len(p) for p in dr.ink])
    lines = dr.pin_ends([pts[counts[i]:counts[i + 1]] for i in range(len(dr.ink))])
    top, neck = joints["spine"][-1] + offset, joints["spine"][-2] + offset
    hc, hr = head_circle(lines, top, neck)
    # the chin: from the cranium's centre down the head's axis to the first line (the jaw), so the crowd keeps
    # the face clear too, not just the cranium (a heavy jaw hangs ~2 radii below its centre)
    down = (neck - top) / np.linalg.norm(neck - top)
    S = np.array([np.stack([a, b], 0) for p in lines for a, b in zip(p[:-1], p[1:])])
    chin = hc + down * min(ray_hit(hc, down, S), 3.0 * hr)
    k = scale * CW / RW
    head = [float(hc[0] * k), float(hc[1] * k), float(hr * k), float(chin[0] * k), float(chin[1] * k)]
    if w.get("handedness") == "left":
        img = img.transpose(Image.FLIP_LEFT_RIGHT)          # left-handers face the other way, for variety
        for k in list(masks or {}):
            masks[k] = masks[k].transpose(Image.FLIP_LEFT_RIGHT)
        head[0] = CW - head[0]
        head[3] = CW - head[3]
    # the check: the figure's height on the canvas against its body's
    a = np.asarray(img).astype(int)
    x0 = (img.size[0] - CW) // 2                        # the canvas's left edge on a whole figure's page
    a = a[:, x0:x0 + CW]
    fig = a[..., 3] > 128 if alpha else np.abs(a - np.median(a[:3].reshape(-1, 3), 0)).sum(2) > 60   # off the bg
    rows = np.where(fig.any(1))[0]
    got = (cv["ground"] - rows.min()) / cv["px_cm"] if len(rows) else 0.0
    want = w["height_cm"] * P["shares"][v]
    off = got / want - 1
    if abs(off) > HEIGHT_TOL:
        problems.append(f"stands {got:.0f} cm on the canvas, {off:+.0%} off its {want:.0f} cm")
    cut = [d for d, hit in (("top", rows.min() < 2 if len(rows) else False),) if hit]
    cols = np.where(fig.any(0))[0]
    if cut:
        problems.append("runs off the canvas (" + ", ".join(cut) + ")")
    if len(cols) and (cols.min() < 2 or cols.max() > CW - 3):
        problems.append(f"wider than the canvas: {x0} px a side past it, whole in the export" if whole else
                        "cropped by the canvas's side (drawn whole, the frame cuts it)")
    return img, v, got, problems, head


def frame_x(M: int, CW: int, RW: int) -> int:
    """A whole figure's margin either side of the canvas, in the canvas's px, for M drawn px."""
    return int(round(M * CW / RW))


_POSES: dict = {}


def _export_one(job) -> tuple[str, dict, str]:
    """One wrestler's export (a worker process: poses loaded once per process)."""
    w, args = job
    t0 = time.time()
    cv = canvas(args.size, args.scale)
    pose = pose_for(w)
    if pose not in _POSES:
        _POSES[pose] = load_pose(pose, args.seed, args.scale, verbose=False)
    img, v, got, problems, head = portrait(w, _POSES[pose], cv, args.hair, args.lines, alpha=True, whole=True)
    img.save(os.path.join(EXPORT, f"{w['id']}.png"), optimize=True)
    x0 = (img.size[0] - cv["size"][0]) // 2             # the canvas's left edge in the picture (a whole figure's)
    a = np.asarray(img)[..., 3]
    cols, rows = np.where(a.max(0) > 128)[0], np.where(a.max(1) > 128)[0]
    entry = {"pose": pose, "template": v, "stands_cm": round(got, 1), "frame": [x0, 0],
             "figure": [int(cols.min()) - x0, int(rows.min()), int(cols.max()) - x0, int(rows.max())],
             "head": [round(v, 1) for v in head[:3]], "chin": [round(v, 1) for v in head[3:]]}
    line = (f"  {w['id']:<18} {pose:<11} from {v:<6} stands {got:5.1f} cm  {time.time() - t0:.1f} s"
            + "".join(f"\n    ! {p}" for p in problems))
    return w["id"], entry, line


def export(args) -> None:
    """--export: every wrestler's portrait for Godot (ukiyoe_portrait.gd): data/ukiyoe/<id>.png, the figure in
    their personality's pose (POSE_FOR) on a clear background, without the paper grain (the
    background and the print's texture are Godot's: ukiyoe_bg.gd, ukiyoe_print.gdshaderinc); data/ukiyoe/meta.json (canvas, px per cm, ground, and
    per wrestler the pose, template, height on the canvas, the figure's box, head and chin, all in the canvas's px, and
    "frame": where the canvas's top left sits in their picture). A figure wider than the canvas is exported whole, its
    picture wider by the same margin either side (frame [margin, 0]); what to do with it (crop at the canvas, shift
    it, keep it whole) is the Godot side's choice: ukiyoe_portrait.gd `figure_image`. --procs workers."""
    from multiprocessing import Pool
    os.makedirs(EXPORT, exist_ok=True)
    cv = canvas(args.size, args.scale)
    meta = {"size": list(cv["size"]), "px_per_cm": cv["px_cm"], "ground": cv["ground"], "wrestlers": {}}
    who = pick(args.wrestlers if args.wrestlers != "extremes" else "all")
    if args.wrestlers in ("all", "extremes"):
        who = who + prior() + [UNKNOWN]         # the prior wrestlers and the anonymous portrait go with every full export
    with Pool(max(1, min(args.procs, len(who)))) as pool:
        for wid, entry, line in pool.imap_unordered(_export_one, [(w, args) for w in who]):
            meta["wrestlers"][wid] = entry
            print(line, flush=True)
    path = os.path.join(EXPORT, "meta.json")
    if os.path.exists(path) and len(who) < len(roster()) + len(prior()) + 1:     # a partial export keeps the others
        old = json.load(open(path, encoding="utf-8"))
        meta["wrestlers"] = {**old.get("wrestlers", {}), **meta["wrestlers"]}
    meta["wrestlers"] = dict(sorted(meta["wrestlers"].items()))
    json.dump(meta, open(path, "w", encoding="utf-8"), indent=1)
    print("wrote", os.path.relpath(EXPORT, ROOT))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pull", action="store_true", help="fetch the Drive drawings first")
    ap.add_argument("--drawing", default="salt", help="a pose (its _light / _median / _heavy) or one drawing")
    ap.add_argument("--wrestlers", default="extremes")
    ap.add_argument("--seed", action="append", default=[],
                    help="[VARIANT:]X,Y=material, in drawing units (extra seeds; no variant: every template)")
    ap.add_argument("--scale", type=float, default=3.0, help="pixels per drawing unit, drawn at (then shrunk)")
    ap.add_argument("--hair", default=None, help="a body hair style for everyone without one (to try the styles)")
    ap.add_argument("--lines", choices=LINES, default="all",
                    help="dark: every line in ink (ukiyo-e's own); hair: body hair a shade of the skin (HAIR_MIX); "
                         "all: outlines and face too, near-black shades of what they outline (LINE_MIX)")
    ap.add_argument("--line-mix", type=float, default=None,
                    help=f"--lines all: the outlines, from black (0) to their owner's colour (1) ({LINE_MIX})")
    ap.add_argument("--hair-mix", type=float, default=None,
                    help=f"--lines hair / all: the hair, from black (0) to the skin (1) ({HAIR_MIX})")
    ap.add_argument("--size", default=f"{CANVAS[0]}x{CANVAS[1]}", help="the portraits' WxH")
    ap.add_argument("--export", action="store_true",
                    help="write every wrestler (or --wrestlers) in their personality's pose, clear background, and "
                         "their background, to data/ukiyoe/ for Godot")
    ap.add_argument("--procs", type=int, default=6, help="--export: worker processes")
    ap.add_argument("--gyoji", default=None, metavar="top|all|ID,..",
                    help="gyoji instead of wrestlers (data/gyoji.json; top: today's four most senior), in --drawing's "
                         f"gyoji pose (default {GYOJI_POSE}); runs/ukiyoe/gyoji/<pose>/, or with --export data/ukiyoe/gyoji/")
    ap.add_argument("--faces", choices=("sheet", "art"), default=None,
                    help="eyes and mouths from the drawn face sheets (ukiyoe_faces.py; the default, the 3D art where "
                         "one isn't drawn) or the 3D art alone")
    ap.add_argument("--look", type=float, default=None,
                    help="the replay's look pass (gradient down the figure, the flush toward hands and feet) times K; "
                         "0 off, to compare")
    args = ap.parse_args()
    g = globals()
    if args.look is not None:
        g["LOOK_K"] = args.look
        os.environ["UKIYOE_LOOK"] = str(args.look)
    if args.faces:
        g["FACES"] = os.environ["UKIYOE_FACES"] = args.faces
    for name, v in (("LINE_MIX", args.line_mix), ("HAIR_MIX", args.hair_mix)):
        if v is not None:
            g[name] = v
    if args.pull:
        pull()
    gyoji_pose = None
    if args.gyoji:
        gyoji_pose = GYOJI_POSE if args.drawing == ap.get_default("drawing") else args.drawing.removeprefix("gyoji/")
    if args.export:
        if args.gyoji:          # each seat's own pose unless --drawing names one
            export_gyoji(args, None if args.drawing == ap.get_default("drawing") else gyoji_pose)
        else:
            export(args)
        return
    pose = args.drawing
    out = os.path.join(OUT, GYOJI_DIR, gyoji_pose) if gyoji_pose else os.path.join(OUT, pose)
    os.makedirs(out, exist_ok=True)
    P = load_gyoji(gyoji_pose, args.scale, out) if gyoji_pose else load_pose(pose, args.seed, args.scale, out)
    share = P["share"]
    cv = canvas(args.size, args.scale)
    CW, CH = cv["size"]
    ground_px, px_cm = cv["ground"], cv["px_cm"]
    print(f"  canvas {CW}x{CH}: {px_cm:.2f} px per cm, ground {ground_px:.0f} px down; drawn at "
          f"{cv['drawn'][0]}x{cv['drawn'][1]}")
    tiles = []
    for w in (pick_gyoji(args.gyoji) if gyoji_pose else pick(args.wrestlers)):
        t0 = time.time()
        img, v, got, problems, _ = portrait(w, P, cv, args.hair, args.lines)
        img.save(os.path.join(out, f"{w['id']}.png"))
        tiles.append((w, v, img, got))
        off = got / (w["height_cm"] * P["shares"][v]) - 1
        print(f"  {w['id']:<18} {w['height_cm']:.0f} cm {w['weight_kg']:.0f} kg  from {v:<6} stands {got:5.1f} cm"
              f" ({off:+.1%})  {time.time() - t0:.1f} s" + "".join(f"\n    ! {p}" for p in problems))
    # the sheet: side by side on the canvases' one scale and ground, each cropped to its figure, ruled every 10 cm
    crops = []
    for w, v, img, got in tiles:
        a = np.asarray(img).astype(int)
        cols = np.where((np.abs(a - np.median(a[:3].reshape(-1, 3), 0)).sum(2) > 60).any(0))[0]
        x0, x1 = (max(cols.min() - 20, 0), min(cols.max() + 20, img.width)) if len(cols) else (0, img.width)
        crops.append((w, v, img.crop((x0, 0, x1, img.height)), got))
    rule = 90
    sheet = Image.new("RGB", (rule + sum(c.width for _, _, c, _ in crops), CH + 50), PAPER)
    sheet.paste(Image.new("RGB", (rule, CH), PAPER), (0, 0))
    x = rule
    for w, v, c, got in crops:
        sheet.paste(c, (x, 0))
        x += c.width
    d = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=16)
    for cm in range(0, int(ground_px / px_cm) + 1, 10):
        y = ground_px - cm * px_cm
        d.line([(0, y), (sheet.width, y)], fill=(150, 150, 150) if cm % 50 else (90, 90, 90), width=1)
        if cm % 50 == 0:
            d.text((6, y - 18), f"{cm} cm", fill=INK, font=font)
    x = rule
    for w, v, c, got in crops:
        y = ground_px - w["height_cm"] * P["shares"][v] * px_cm       # where its head should reach
        d.line([(x + 6, y), (x + c.width - 6, y)], fill=(200, 40, 40), width=2)
        d.text((x + 6, CH + 4), f"{w['shikona']}  {w['height_cm']:.0f} cm" + (f"  seat {w['seat']}" if w.get("gyoji")
               else f"  {w['weight_kg']:.0f} kg"), fill=INK, font=font)
        d.text((x + 6, CH + 24), f"from {v}, stands {got:.0f} cm", fill=INK, font=font)
        x += c.width
    sheet.save(os.path.join(out, "sheet.png"))
    print("wrote", os.path.relpath(out, ROOT))


if __name__ == "__main__":
    main()
