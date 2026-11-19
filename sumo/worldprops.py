"""Little things on the world map (docs/world_map.md, the live view's flourishes).

    props = scatter(world, net)    # JSON-ready, written into world.json "props"

trees    [[x, y, kind, scale], ...] by biome, jittered-grid (Poisson-like)
         spacing: round lollipop trees in jungle and grass, pines in the
         highlands, palms on beaches and mangrove, bushes in scrub; none on
         rivers or right by a stable's dot
houses   [[x, y, turn, scale, colour], ...] a small cluster round each stable
torii    [[x, y, turn], ...] one gate on each main island's shore, facing the sea
boats    [{a: [x, y], b: [x, y], speed}, ...] sailing to and fro over open water
whales   [[x, y], ...] spots in deep water where a whale surfaces now and then
Positions in map units (0..1, y down); turns in radians about up.
"""
from __future__ import annotations

import math

import numpy as np

from sumo import worldgen as wg

TREE_SPACING = 0.0085
# biome -> (kind, density)
TREES = {
    wg.JUNGLE: ("round", 0.9), wg.GRASS: ("round", 0.3), wg.HIGHLAND: ("pine", 0.75),
    wg.MANGROVE: ("palm", 0.7), wg.BEACH: ("palm", 0.12), wg.SCRUB: ("bush", 0.15),
    wg.ROCK: ("pine", 0.03),
}
HOUSE_COLOURS = 6


def _at(a: np.ndarray, x: float, y: float):
    n = a.shape[0]
    return a[min(n - 1, max(0, int(y * n))), min(n - 1, max(0, int(x * n)))]


def scatter(w: wg.World, net, seed_offset: int = 11) -> dict:
    rng = np.random.default_rng(w.seed + seed_offset)
    n = w.n
    h = w.height
    land = h > 0
    cd = wg.coast_distance(land)
    gy, gx = np.gradient(h, 1.0 / n)
    slope = np.hypot(gx, gy) * 0.08
    river = w.flow > 0.0009 * n * n
    stations = list(net.points)

    def near_station(x, y, r):
        return any(math.hypot(x - sx, y - sy) < r for sx, sy in stations)

    houses = []
    for sx, sy in stations:
        placed = []
        want = int(rng.integers(5, 9))
        for _ in range(80):
            if len(placed) >= want:
                break
            a = rng.uniform(0, 2 * math.pi)
            r = rng.uniform(0.022, 0.05)
            x, y = sx + math.cos(a) * r, sy + math.sin(a) * r
            if not (0 < x < 1 and 0 < y < 1) or not _at(land, x, y) or _at(h, x, y) > 0.45:
                continue
            if _at(slope, x, y) > 0.9 or _at(river, x, y):
                continue
            if any(math.hypot(x - px, y - py) < 0.008 for px, py in placed):
                continue
            placed.append((x, y))
            houses.append([round(x, 4), round(y, 4), round(rng.uniform(0, math.pi), 3),
                           round(rng.uniform(0.85, 1.2), 3), int(rng.integers(HOUSE_COLOURS))])


    trees = []
    k = int(1.0 / TREE_SPACING)
    for j in range(k):
        for i in range(k):
            x = (i + rng.uniform(0.1, 0.9)) * TREE_SPACING
            y = (j + rng.uniform(0.1, 0.9)) * TREE_SPACING
            if not _at(land, x, y) or _at(river, x, y):
                continue
            kind_d = TREES.get(int(_at(w.biome, x, y)))
            if kind_d is None or rng.random() > kind_d[1] or near_station(x, y, 0.02):
                continue
            if any(abs(x - hx) < 0.009 and abs(y - hy) < 0.009 for hx, hy, *_ in houses):
                continue
            s = rng.uniform(0.8, 1.25) * (1.15 if kind_d[0] == "round" and _at(w.biome, x, y) == wg.JUNGLE else 1.0)
            trees.append([round(x, 4), round(y, 4), kind_d[0], round(s, 3)])

    torii = []
    big = [k for k, s in enumerate(w.island_sizes) if s >= wg.MAIN_AREA * n * n]
    for isl in big:
        ys, xs = np.nonzero((w.islands == isl) & (cd < 0.01) & (h < 0.08) & (h > 0.012))
        if len(ys) == 0:
            continue
        for _ in range(40):
            c = int(rng.integers(len(ys)))
            x, y = (xs[c] + 0.5) / n, (ys[c] + 0.5) / n
            if near_station(x, y, 0.03):
                continue
            # face downhill: the sea
            turn = math.atan2(-_at(gy, x, y), -_at(gx, x, y))
            torii.append([round(x, 4), round(y, 4), round(turn, 3)])
            break

    def open_water(x, y):
        return -_at(h, x, y) > 0.03 and _at(cd, x, y) > 0.012 and 0.08 < x < 0.92 and 0.08 < y < 0.92

    boats = []
    for _ in range(400):
        if len(boats) >= 4:
            break
        ax, ay = rng.uniform(0.1, 0.9, 2)
        a = rng.uniform(0, 2 * math.pi)
        L = rng.uniform(0.12, 0.3)
        bx, by = ax + math.cos(a) * L, ay + math.sin(a) * L
        if all(open_water(ax + (bx - ax) * t, ay + (by - ay) * t) for t in np.linspace(0, 1, 24)):
            if all(math.hypot(ax - b["a"][0], ay - b["a"][1]) > 0.15 for b in boats):
                boats.append({"a": [round(ax, 4), round(ay, 4)], "b": [round(bx, 4), round(by, 4)],
                              "speed": round(rng.uniform(0.008, 0.014), 4)})

    whales = []
    for _ in range(400):
        if len(whales) >= 2:
            break
        x, y = rng.uniform(0.12, 0.88, 2)
        if -_at(h, x, y) > 0.38 and _at(cd, x, y) > 0.06 and all(math.hypot(x - a, y - b) > 0.3 for a, b in whales):
            whales.append([round(x, 4), round(y, 4)])

    return {"trees": trees, "houses": houses, "torii": torii, "boats": boats, "whales": whales}
