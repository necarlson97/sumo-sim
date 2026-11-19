"""Names and label paths for the world map (docs/world_map.md).

    labels = place_labels(world, net)     # world.json "labels"

Names. Each main island (and any smaller one with a stable) is a modifier and
a noun plus 島 (jima): 火亀島 Hikamejima, in English "Fire Turtle" (each word is
(reading, kanji, English)). The youngest (the active volcano) takes a fire
modifier, the oldest a sea creature. The sea is a word plus 灘 (nada, an open
sea), with its own English ("Gale Sea"). All seeded by the world; each label
also carries its romaji `reading`.

Each label has two paths: the English (`path`, cap height `size`) and the
kanji (`kanji_path`, `kanji_size`) on the other side: over and under each
island, the sea's in the top and bottom halves of the map.

Paths. An island's name runs along a gentle curve round its silhouette, well
out to sea: the island's outline in polar form about its centroid (the
furthest land per angle), lifted to a smooth envelope that never dips into the
land, plus PAD. The stretch of that curve the name needs is tried centred at
every 10 degrees over the north side (the kanji: the south); the chosen one stays
in open water, clear of other islands, the stables, the subway, the map's edge
and the labels placed before it. It is
ordered west to east so the letters stand upright (an arch above, a smile
below). The sea's name is a shallow arc inside the map's square (less MARGIN),
as far as it can be from any land and the island names.

Sizes are cap heights in map units; paths are [[x, y], ...] in map units.
"""
from __future__ import annotations

import math

import numpy as np

from sumo import worldgen as wg

ISLAND_SIZE = 0.016          # cap height of an island's name
SEA_SIZE = 0.015
PAD = 0.085                  # the curve's distance outside the island
MARGIN = 0.08                # the sea's name keeps this far inside the map's square
MARGIN_SOUTH = 0.16          # ... more at the bottom: the live view's tilted camera sees to y ~0.91
SEA_BEND = 0.012             # its arc's rise
ISLAND_ADVANCE = 0.95        # average letter advance, in cap heights (bold, spaced)
SEA_ADVANCE = 1.5            # widely spaced
KANJI_SIZE = 0.026           # a kanji's height (they stand taller than capitals)
KANJI_ADVANCE = 1.2          # per kanji, in its height
SEA_KANJI_SIZE = 0.032
SEA_KANJI_ADVANCE = 1.9      # widely spaced

# (reading, kanji, English). An island's name is a modifier and a noun, e.g.
# 火亀島 Hikamejima, "Fire Turtle"; no word is used twice on one map.
MODIFIERS = [("hoshi", "星", "Star"), ("tsuki", "月", "Moon"), ("kaze", "風", "Wind"), ("kumo", "雲", "Cloud"),
             ("kiri", "霧", "Mist"), ("yuki", "雪", "Snow"), ("kin", "金", "Golden"), ("shiro", "白", "White"),
             ("ao", "青", "Blue"), ("aka", "赤", "Red"), ("kuro", "黒", "Black"), ("haru", "春", "Spring"),
             ("aki", "秋", "Autumn"), ("hana", "花", "Flower"), ("kasumi", "霞", "Haze"), ("nami", "波", "Wave"),
             ("inazuma", "稲妻", "Thunder"), ("asahi", "旭", "Dawn"), ("yoru", "夜", "Night"), ("niji", "虹", "Rainbow")]
FIRE = [("hi", "火", "Fire"), ("homura", "焔", "Flame"), ("kemuri", "煙", "Smoke"), ("hai", "灰", "Ash"),
        ("oki", "熾", "Ember")]
NOUNS = [("game", "亀", "Turtle"), ("tsuru", "鶴", "Crane"), ("gitsune", "狐", "Fox"), ("tatsu", "竜", "Dragon"),
         ("tora", "虎", "Tiger"), ("taka", "鷹", "Hawk"), ("matsu", "松", "Pine"), ("take", "竹", "Bamboo"),
         ("ume", "梅", "Plum"), ("zakura", "桜", "Cherry"), ("botaru", "蛍", "Firefly"), ("gaeru", "蛙", "Frog"),
         ("jika", "鹿", "Deer"), ("zaru", "猿", "Monkey"), ("garasu", "烏", "Crow"), ("goi", "鯉", "Carp"),
         ("tsubaki", "椿", "Camellia"), ("mine", "峰", "Peak"), ("mori", "森", "Forest"), ("ishi", "石", "Stone")]
SEA_NOUNS = [("sango", "珊瑚", "Coral"), ("gai", "貝", "Shell"), ("shio", "潮", "Tide"), ("game", "亀", "Turtle"),
             ("uzu", "渦", "Whirlpool"), ("dako", "蛸", "Octopus"), ("gani", "蟹", "Crab")]
# the sea: (reading, kanji, English) + 灘 (nada, an open sea)
SEA_WORDS = [("kujira", "鯨", "Whale Sea"), ("hayate", "疾風", "Gale Sea"), ("ryugu", "竜宮", "Dragon Palace Sea"),
             ("tamamo", "玉藻", "Kelp Sea"), ("shiosai", "潮騒", "Murmuring Sea"), ("nagi", "凪", "Calm Sea"),
             ("kagami", "鏡", "Mirror Sea"), ("wadatsumi", "綿津見", "Sea God's Sea")]


def _island_name(mod, noun):
    return {"name": f"{mod[2]} {noun[2]}", "reading": (mod[0] + noun[0] + "jima").capitalize(),
            "kanji": mod[1] + noun[1] + "島"}


def names(w: wg.World, rng, stations=()) -> tuple[list, dict]:
    """A name per main island, and per smaller one with a stable on it, and the sea's."""
    n = w.n
    main = [k for k, s in enumerate(w.island_sizes) if s >= wg.MAIN_AREA * n * n]
    for x, y in stations:
        k = int(w.islands[min(n - 1, int(y * n)), min(n - 1, int(x * n))])
        if k >= 0 and k not in main:
            main.append(k)
    # age of each island: its main volcano's (the cone nearest its centroid)
    ages = {}
    for k in main:
        ys, xs = np.nonzero(w.islands == k)
        cx, cy = (xs.mean() + 0.5) / n, (ys.mean() + 0.5) / n
        v = min((v for v in w.volcanoes if v.island >= 0), key=lambda v: math.hypot(v.x - cx, v.y - cy))
        ages[k] = v.age
    by_age = sorted(main, key=lambda k: ages[k])
    used = set()
    out = {}

    def pick(pool, fallback):
        free = [wd for wd in pool if wd[1] not in used] or [wd for wd in fallback if wd[1] not in used]
        wd = free[int(rng.integers(len(free)))]
        used.add(wd[1])
        return wd

    for i, k in enumerate(by_age):
        # the youngest (the active volcano) takes a fire word, the oldest a sea creature
        mod = pick(FIRE, MODIFIERS) if i == 0 else pick(MODIFIERS, FIRE)
        oldest = i == len(by_age) - 1 and ages[k] > 0.6
        noun = pick(SEA_NOUNS, NOUNS) if oldest else pick(NOUNS, SEA_NOUNS)
        out[k] = _island_name(mod, noun)
    r, kj, en = SEA_WORDS[int(rng.integers(len(SEA_WORDS)))]
    sea = {"name": en, "reading": r.capitalize() + "-nada", "kanji": kj + "灘"}
    return [(k, out[k]) for k in main], sea


def _envelope(w: wg.World, k: int, bins: int = 120):
    """The island's outline about its centroid as radius per angle, lifted to a
    smooth envelope that stays outside every bit of it."""
    n = w.n
    ys, xs = np.nonzero(w.islands == k)
    px, py = (xs + 0.5) / n, (ys + 0.5) / n
    cx, cy = px.mean(), py.mean()
    ang = np.arctan2(py - cy, px - cx)
    rad = np.hypot(px - cx, py - cy)
    b = ((ang + math.pi) / (2 * math.pi) * bins).astype(int) % bins
    r = np.zeros(bins)
    np.maximum.at(r, b, rad)
    # empty bins (thin islands): neighbours' values
    for _ in range(bins):
        z = r == 0
        if not z.any():
            break
        r[z] = np.maximum(np.roll(r, 1), np.roll(r, -1))[z]
    env = r.copy()
    kernel = np.exp(-0.5 * (np.arange(-12, 13) / 8.0) ** 2)
    kernel /= kernel.sum()
    for _ in range(6):
        sm = np.convolve(np.concatenate([env[-12:], env, env[:12]]), kernel, mode="same")[12:-12]
        env = np.maximum(sm, r)
    sm = np.convolve(np.concatenate([env[-12:], env, env[:12]]), kernel, mode="same")[12:-12]
    env = np.maximum(sm, env)
    angles = (np.arange(bins) + 0.5) / bins * 2 * math.pi - math.pi
    return (cx, cy), angles, env + PAD


def _arc_on(centre, angles, radius, theta_c, length):
    """Points along the envelope centred at angle theta_c spanning `length`."""
    bins = len(angles)
    cx, cy = centre

    def pt(th):
        i = (th + math.pi) / (2 * math.pi) * bins - 0.5
        i0 = int(math.floor(i)) % bins
        f = i - math.floor(i)
        r = radius[i0] * (1 - f) + radius[(i0 + 1) % bins] * f
        return cx + math.cos(th) * r, cy + math.sin(th) * r

    step = 0.01
    pts = [pt(theta_c)]
    for sgn in (1, -1):
        acc, th, prev = 0.0, theta_c, pts[0]
        side = []
        while acc < length / 2 and abs(th - theta_c) < math.pi * 0.9:
            th += sgn * step
            p = pt(th)
            acc += math.hypot(p[0] - prev[0], p[1] - prev[1])
            prev = p
            side.append(p)
        pts = pts + side if sgn > 0 else side[::-1] + pts
    return pts


def _clearance(pts, land_other, stations, rails, n, others=()):
    bad = 0.0
    for x, y in pts:
        for ox, oy in others:
            if math.hypot(x - ox, y - oy) < 0.035:
                bad += 3
                break
        if not (0.05 < x < 0.95 and 0.05 < y < 0.95):
            bad += 5
            continue
        i, j = min(n - 1, int(y * n)), min(n - 1, int(x * n))
        if land_other[i, j]:
            bad += 3
        for sx, sy in stations:
            if math.hypot(x - sx, y - sy) < 0.06:
                bad += 2
        for rx, ry in rails:
            if math.hypot(x - rx, y - ry) < 0.014:
                bad += 0.5
    return bad / max(len(pts), 1)


def _westward_first(pts):
    return pts if pts[0][0] <= pts[-1][0] else pts[::-1]


def place_labels(w: wg.World, net, seed_offset: int = 23) -> dict:
    rng = np.random.default_rng(w.seed + seed_offset)
    n = w.n
    island_names, sea = names(w, rng, net.points)
    land = w.height > 0
    stations = list(net.points)
    rails = [p for path in net.schematic.values() for p in path]
    # rails sampled finer for the clearance test
    fine = []
    for path in net.schematic.values():
        for a, b in zip(path[:-1], path[1:]):
            steps = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) / 0.01))
            fine += [(a[0] + (b[0] - a[0]) * t / steps, a[1] + (b[1] - a[1]) * t / steps) for t in range(steps)]
    rails = fine or rails
    near_land = land.copy()
    for _ in range(max(1, int(0.015 * n))):   # a margin round all land
        near_land = near_land | np.roll(near_land, 1, 0) | np.roll(near_land, -1, 0) | \
            np.roll(near_land, 1, 1) | np.roll(near_land, -1, 1)

    islands = []
    placed = []                                # earlier labels' points

    def arc_round(k_centre, angles, radius, length, lo_deg, hi_deg):
        """The clearest stretch of the island's curve centred between lo and hi degrees."""
        best = None
        for deg in range(lo_deg, hi_deg + 1, 10):
            th = math.radians(deg)
            pts = _arc_on(k_centre, angles, radius, th, length)
            score = _clearance(pts, near_land, stations, rails, n, placed)
            score += 0.004 * abs(deg - (lo_deg + hi_deg) / 2) / 10   # nearest the middle, all else equal
            cx_, cy_ = pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1]
            score += 0.6 * max(0.0, abs(math.atan2(abs(cy_), abs(cx_) + 1e-9)) - math.radians(30))
            if best is None or score < best[0]:
                best = (score, pts)
        pts = _westward_first(best[1])
        placed.extend(pts)
        return [[round(x, 4), round(y, 4)] for x, y in pts[::2]]

    for k, nm in island_names:
        centre, angles, radius = _envelope(w, k)
        # the English name arches over the island (north: y down, -90 degrees),
        # the kanji smile under it
        en = arc_round(centre, angles, radius, len(nm["name"]) * ISLAND_ADVANCE * ISLAND_SIZE, -165, -15)
        kj = arc_round(centre, angles, radius, len(nm["kanji"]) * KANJI_ADVANCE * KANJI_SIZE, 15, 165)
        islands.append({**nm, "size": ISLAND_SIZE, "path": en, "kanji_size": KANJI_SIZE, "kanji_path": kj})

    # the sea: shallow arcs inside the map's square (less MARGIN), each as far
    # from any land and the island names as it can get (the candidate whose
    # nearest point to them is furthest): the English in the top half, the
    # kanji in the bottom half
    cd = wg.coast_distance(land, steps=n // 2)
    label_pts = np.array(placed) if placed else np.zeros((0, 2))
    t = np.linspace(-0.5, 0.5, 25)

    def sea_arc(length, size, y_lo, y_hi):
        best = None
        for my in np.arange(y_lo + size, y_hi - size, 0.01):
            for mx in np.arange(MARGIN + length / 2, 1 - MARGIN - length / 2, 0.01):
                bend = SEA_BEND * (1 if my < 0.5 else -1)     # an arch up top, a smile below
                xs = mx + t * length
                ys = my - bend * (1 - 4 * t * t)
                ii = np.clip((ys * n).astype(int), 0, n - 1)
                jj = np.clip((xs * n).astype(int), 0, n - 1)
                clear = cd[ii, jj].min()
                if len(label_pts):
                    d = np.hypot(xs[:, None] - label_pts[None, :, 0], ys[:, None] - label_pts[None, :, 1]).min()
                    clear = min(clear, d)
                if best is None or clear > best[0]:
                    best = (clear, list(zip(xs, ys)))
        return [[round(x, 4), round(y, 4)] for x, y in best[1]]

    sea_label = {**sea, "size": SEA_SIZE,
                 "path": sea_arc(len(sea["name"]) * SEA_ADVANCE * SEA_SIZE, SEA_SIZE, MARGIN, 0.5),
                 "kanji_size": SEA_KANJI_SIZE,
                 "kanji_path": sea_arc(len(sea["kanji"]) * SEA_KANJI_ADVANCE * SEA_KANJI_SIZE, SEA_KANJI_SIZE,
                                       0.5, 1 - MARGIN_SOUTH)}
    return {"islands": islands, "sea": sea_label}
