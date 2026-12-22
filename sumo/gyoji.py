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
id in meta "gyoji" and each bout entry has "gyoji"; training and self-play have
none, and the viewer draws its anonymous gyoji for them.

The seat also dresses them in the viewer (godot_viewer/gyoji_dress.gd, the twin
of this file's ranks): the robe's pattern bolder the higher the seat, the
gunbai's rim in the rank's tassel colours.
"""
from __future__ import annotations

import json
import os

from . import canon_time

PATH = os.path.join(canon_time.DATA_DIR, "gyoji.json")
TATE = 2              # seats 0 .. TATE - 1
SANYAKU = 3           # the next SANYAKU seats
# robe patterns by boldness (gyoji_dress.gd PATTERNS, robe_pattern.gdshaderinc):
# seat 0 the boldest, solid for no seat (training's anonymous gyoji)
PATTERNS = ("solid", "small_dots", "triangles", "chevrons", "squiggles", "large_dots",
            "seigaiha", "ichimatsu", "confetti")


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
