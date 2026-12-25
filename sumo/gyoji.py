"""The gyoji (referees): who is senior, and who referees which bout.

data/gyoji.json lists them with a `debut` (canon date) and, once they leave, a
`retired` date. Rank is never stored: the gyoji active at a day, earliest debut
first (ties in file order), hold seats 0, 1, 2, ...; seats 0-1 are tate, 2-4
sanyaku, the rest makuuchi (`rank_of`). A retirement moves everyone below up.

A day's bouts go out by prestige, as in real sumo, where the senior tate
referees the day's last (top) bout: the bouts ordered by the better-placed
wrestler's banzuke place (then the other's), the two tate take one each from the
top, and the rest are shared out evenly among the others in blocks down the
order, the more junior taking any extra (`assign`). Honbasho replays carry the
id in meta "gyoji" and each bout entry has "gyoji". Training replays (any replay
not from a honbasho: drills, rungs, self-play, probes) get theirs from the lowest
rank up (`for_training`, a list in meta "gyoji", one per gyoji the viewer draws:
the gyoji and a jolting stage's staff gyoji): the makuuchi gyoji serving on canon
today first, then the sanyaku, then the tate, so a league with one or two gyoji
still names them. Only a gyoji left over (nobody serving, or one serving and two
needed) is the viewer's anonymous one.

The seat also dresses them in the viewer (godot_viewer/gyoji_dress.gd, the twin
of this file's ranks): the robe's pattern bolder the higher the seat, the
gunbai's rim in the rank's tassel colours; `robe_shades` is the twin of its
pattern colours (the ukiyo-e portraits' secondary shade, scripts/ukiyoe.py).
"""
from __future__ import annotations

import json
import math
import os

from . import canon_time, okhsl

PATH = os.path.join(canon_time.DATA_DIR, "gyoji.json")
TATE = 2              # seats 0 .. TATE - 1
SANYAKU = 3           # the next SANYAKU seats
# robe patterns by boldness (gyoji_dress.gd PATTERNS, robe_pattern.gdshaderinc):
# seat 0 the boldest, solid for no seat (training's anonymous gyoji)
PATTERNS = ("solid", "small_dots", "triangles", "chevrons", "squiggles", "large_dots",
            "seigaiha", "ichimatsu", "confetti")


# the pattern's colour (gyoji_dress.gd look(): pat_dl, pat_turn, CONFETTI_STEP)
PAT_DL = 0.09           # OK lightness between the robe and its pattern (lighter on a dark robe, darker on a light one)
PAT_TURN = 0.06         # turns of hue the pattern drifts, head to toe, toward the tertiary
CONFETTI_STEP = 1.4


def tertiary(skin, robe) -> float:
    """The hue (OK, turns) furthest from skin and robe (gyoji_dress.gd tertiary)."""
    hs, hr = okhsl.to_okhsl(skin)[0], okhsl.to_okhsl(robe)[0]
    x = math.cos(2 * math.pi * hs) + math.cos(2 * math.pi * hr)
    y = math.sin(2 * math.pi * hs) + math.sin(2 * math.pi * hr)
    h = math.atan2(y, x) / (2 * math.pi) + 0.5 if math.hypot(x, y) > 0.3 else hr + 0.25
    return h % 1.0


def robe_shades(skin, robe) -> dict:
    """The robe pattern's colours as the viewer draws them (gyoji_dress.gd look(), whatever the seat's pattern):
    "pat_top" at the head, "pat_bottom" at the feet, "pat_alt" confetti's bolder shade; sRGB 0..1 tuples."""
    h, s, l = okhsl.to_okhsl(robe)
    up = 1.0 if l < 0.6 else -1.0
    toward = (tertiary(skin, robe) - h + 0.5) % 1.0 - 0.5
    lp = min(max(l + up * PAT_DL, 0.05), 0.95)
    return {"pat_top": okhsl.from_okhsl(h, s, lp),
            "pat_bottom": okhsl.from_okhsl((h + math.copysign(min(abs(toward), PAT_TURN), toward)) % 1.0, s, lp),
            "pat_alt": okhsl.from_okhsl(h, s, min(max(l + up * PAT_DL * CONFETTI_STEP, 0.05), 0.95))}


def load(path: str | None = None) -> list[dict]:
    with open(path or PATH, encoding="utf-8") as f:
        return json.load(f)["gyoji"]


def active(day: int, gyoji: list[dict] | None = None) -> list[dict]:
    """The gyoji serving on day number `day`, most senior first."""
    gyoji = load() if gyoji is None else gyoji
    on = [(canon_time.parse(g["debut"]), i, g) for i, g in enumerate(gyoji)
          if canon_time.parse(g["debut"]) <= day
          and ("retired" not in g or canon_time.parse(g["retired"]) > day)]
    return [g for _, _, g in sorted(on, key=lambda x: x[:2])]


def rank_of(seat: int) -> str:
    if seat < 0:
        return ""
    return "tate" if seat < TATE else "sanyaku" if seat < TATE + SANYAKU else "makuuchi"


def pattern_of(seat: int) -> str:
    if seat < 0:
        return PATTERNS[0]
    return PATTERNS[max(len(PATTERNS) - 1 - seat, 1)]


def assign(n_bouts: int, n_gyoji: int) -> list[int]:
    """The seat refereeing each of `n_bouts` bouts listed most prestigious first."""
    if n_gyoji <= 0:
        return [-1] * n_bouts
    counts = [0] * n_gyoji
    left = n_bouts
    for s in range(min(TATE, n_gyoji)):
        if left:
            counts[s], left = 1, left - 1
    rest = list(range(min(TATE, n_gyoji), n_gyoji))
    if left and not rest:
        rest = list(range(n_gyoji))
    if left:
        base, extra = divmod(left, len(rest))
        for j, s in enumerate(rest):
            # (an extra bout goes to the most junior; a short day's few to the most senior)
            counts[s] += base + (1 if (j >= len(rest) - extra if base else j < extra) else 0)
    seats = []
    for s, c in enumerate(counts):
        seats += [s] * c
    return seats


def for_training(day: int | None = None, rng=None, gyoji: list[dict] | None = None, n: int = 1) -> list[str]:
    """Up to `n` gyoji ids for a training episode, from the lowest rank up: the ranks serving on day number
    `day` (canon today when None) taken makuuchi, sanyaku, tate, each shuffled, so the first comes from the
    lowest rank there is and a rank higher is only reached once it runs out; [] if nobody serves."""
    import random
    if day is None:
        day = canon_time.Calendar().today()
    on = active(day, gyoji)
    rng = rng or random
    out: list[str] = []
    for rank in ("makuuchi", "sanyaku", "tate"):
        tier = [g["id"] for s, g in enumerate(on) if rank_of(s) == rank]
        rng.shuffle(tier)
        out += tier
    return out[:n]


TRAINING_GYOJI = 2      # gyoji a training replay names: the gyoji, and the staff gyoji a jolting stage adds (gyoji.gd which = 1)


_training_pool: tuple | None = None     # (read at (time.monotonic), today, data.json's gyoji), for replay writers
TRAINING_REREAD = 600.0                 # s: a long-lived writer (live.py) re-reads the calendar and file this often


def training_meta(meta: dict, key: int = 0) -> dict:
    """`meta` with training gyoji added as a list, "gyoji": [id, ...] (for_training's TRAINING_GYOJI, the viewer's
    gyoji in order; drawn by `key`, e.g. a hash of the episode, so the same episode always gets the same ones),
    unless it names some or is a honbasho bout's (one id, a string)."""
    global _training_pool
    if "gyoji" in meta or "basho" in meta:
        return meta
    import time
    try:
        if _training_pool is None or time.monotonic() - _training_pool[0] > TRAINING_REREAD:
            _training_pool = (time.monotonic(), canon_time.Calendar().today(), load())
        import random
        ids = for_training(_training_pool[1], random.Random(key), _training_pool[2], TRAINING_GYOJI)
    except (OSError, ValueError, KeyError):
        return meta
    return {**meta, "gyoji": ids} if ids else meta


def for_bouts(pairs: list[tuple[str, str]], order: list[str], day: int,
              gyoji: list[dict] | None = None) -> list[str | None]:
    """Each bout's gyoji id (None if nobody is serving), for `pairs` (in their
    own order) on banzuke `order`, on day number `day`."""
    on = active(day, gyoji)
    place = {w: i for i, w in enumerate(order)}
    far = len(order)
    keys = [sorted((place.get(e, far), place.get(w, far))) for e, w in pairs]
    by_prestige = sorted(range(len(pairs)), key=lambda i: (keys[i], i))
    seats = assign(len(pairs), len(on))
    out: list[str | None] = [None] * len(pairs)
    for i, s in zip(by_prestige, seats):
        out[i] = on[s]["id"] if s >= 0 else None
    return out
