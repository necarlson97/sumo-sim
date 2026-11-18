"""World map generator: a seeded volcanic archipelago (docs/world_map.md).

Numpy only. Everything is on an N x N grid over the unit square (x right,
y down, as an image), heights with sea level 0, the ocean floor near -0.5 and
the tallest summit near 1.

    world = generate(seed, n=256)

1. Landform: a hotspot chain. Volcanoes laid along a gently curved line, young
   at one end (tall, sharp, a caldera), old at the other (worn down and sunk),
   a few satellite cones on the main islands and some seamounts past the old
   end. Each cone is A * exp(-(r/R)^p) on a domain-warped distance, so its
   coast is irregular. An old cone's reef grows where its young shoreline was
   (Darwin's sequence: fringing reef, barrier reef with a lagoon, atoll).
2. Erosion: priority-flood (Barnes et al.) gives every land cell a receiver
   draining to the sea in one pass, flow accumulation follows, then implicit
   stream-power incision (Braun & Willett) cuts valleys, and a light thermal
   pass softens cliffs. Rivers are the cells above a flow threshold, traced
   to the sea as polylines.
3. Climate: a trade wind carries moisture off the sea, rains it out where the
   ground rises (windward slopes wet, lee in rain shadow), temperature falls
   with height, and the biome is a small Whittaker-style table.
"""
from __future__ import annotations

import heapq
import math
from collections import deque
from dataclasses import dataclass, field

import numpy as np

FLOOR = -0.5          # ocean floor away from the islands
MAIN_AREA = 0.012     # share of the map an island needs to count as a main island

# biome ids
DEEP, SHELF, SHALLOW, LAGOON, REEF = 0, 1, 2, 3, 4
BEACH, MANGROVE, JUNGLE, GRASS, SCRUB, HIGHLAND, ROCK, SNOW, LAVA = range(5, 14)
BIOME_NAMES = ["deep", "shelf", "shallow", "lagoon", "reef", "beach", "mangrove",
               "jungle", "grass", "scrub", "highland", "rock", "snow", "lava"]


# --- noise -------------------------------------------------------------------

class Noise:
    """Value noise on a wrapped random lattice, quintic-smoothed, with fBm."""

    def __init__(self, rng: np.random.Generator, size: int = 256):
        self.n = size
        self.g = (rng.random((size, size)) * 2.0 - 1.0).astype(np.float32)
        self.off = rng.random((12, 2)) * size

    def value(self, x, y):
        n = self.n
        xf, yf = np.floor(x), np.floor(y)
        fx, fy = x - xf, y - yf
        u = fx * fx * fx * (fx * (fx * 6 - 15) + 10)
        v = fy * fy * fy * (fy * (fy * 6 - 15) + 10)
        x0 = xf.astype(np.int64) % n
        y0 = yf.astype(np.int64) % n
        x1, y1 = (x0 + 1) % n, (y0 + 1) % n
        g = self.g
        a = g[y0, x0] + (g[y0, x1] - g[y0, x0]) * u
        b = g[y1, x0] + (g[y1, x1] - g[y1, x0]) * u
        return a + (b - a) * v

    def fbm(self, x, y, octaves=5, lac=2.0, gain=0.5):
        s, amp, tot, f = 0.0, 1.0, 0.0, 1.0
        for o in range(octaves):
            ox, oy = self.off[o]
            s = s + amp * self.value(x * f + ox, y * f + oy)
            tot += amp
            amp *= gain
            f *= lac
        return s / tot * 2.0      # value-noise fBm sits well inside +-1; stretch it

    def ridged(self, x, y, octaves=4):
        return 1.0 - np.abs(self.fbm(x, y, octaves))


# --- volcanoes ---------------------------------------------------------------

@dataclass
class Volcano:
    x: float
    y: float
    amp: float        # cone height above the ocean floor when young
    radius: float     # R of the profile exp(-(r/R)^p)
    p: float
    age: float        # 0 active .. 1 long dead and sunk
    sink: float       # how far it has subsided
    erode: float      # how much the summit is worn down (0..1)
    island: int       # which main volcano it belongs to (-1: a seamount)
    r_young: float = 0.0    # shoreline radius when young (where its reef grows)

    def shore_radius(self, peak: float) -> float:
        """Radius where a fresh cone of this shape and `peak` meets sea level."""
        a = peak - FLOOR
        return self.radius * math.log(a / -FLOOR) ** (1.0 / self.p)


def _profile_radius(r_shore: float, peak: float, p: float) -> float:
    a = peak - FLOOR
    return r_shore / math.log(a / -FLOOR) ** (1.0 / p)


def place_volcanoes(rng: np.random.Generator) -> list[Volcano]:
    k = int(rng.choice([3, 4, 4, 5]))
    ages = np.sort(np.clip(np.linspace(0.0, 0.9, k) + rng.uniform(-0.06, 0.06, k), 0.0, 1.0))
    peaks0 = rng.uniform(0.75, 1.0, k)            # summit when young
    # young shoreline radius: the young end is the big island (as Hawaii's)
    shores = rng.uniform(0.055, 0.11, k) * (1.25 - 0.45 * ages)
    gaps = rng.uniform(0.05, 0.1, k - 1)
    # spacing between neighbours: both young shores plus open water
    seg = [shores[i] + shores[i + 1] + gaps[i] for i in range(k - 1)]
    length = sum(seg)
    if length > 0.8:
        f = 0.8 / length
        shores *= f
        seg = [s * f for s in seg]
        length = 0.8
    theta = rng.uniform(0, 2 * math.pi)
    d = np.array([math.cos(theta), math.sin(theta)])
    nrm = np.array([-d[1], d[0]])
    bend = rng.uniform(-0.5, 0.5)
    centre = np.array([0.5, 0.5]) + rng.uniform(-0.04, 0.04, 2)
    s_at = np.concatenate([[0.0], np.cumsum(seg)])

    def chain_point(s):
        t = s / length - 0.5
        return centre + d * (s - length / 2) + nrm * (bend * (t * t - 0.25) * length * 0.6)

    # keep every island (shore and all) clear of the map's edge
    pts = np.array([chain_point(s) for s in s_at])
    lo = (pts - shores[:, None]).min(0)
    hi = (pts + shores[:, None]).max(0)
    centre = centre + np.clip(0.1 - lo, 0, None) - np.clip(hi - 0.9, 0, None)

    vols: list[Volcano] = []
    for i in range(k):
        age = float(ages[i])
        pos = chain_point(s_at[i]) + nrm * rng.uniform(-0.025, 0.025)
        p = rng.uniform(1.3, 1.8)
        peak0 = float(peaks0[i])
        r = _profile_radius(float(shores[i]), peak0, p)
        sink = 0.3 * age ** 1.3 * peak0
        v = Volcano(float(pos[0]), float(pos[1]), peak0 - FLOOR, r, p, age, sink,
                    erode=0.5 * age * peak0, island=i, r_young=float(shores[i]))
        vols.append(v)
        # a satellite cone on the same island, now and then
        if rng.random() < 0.55:
            ang = rng.uniform(0, 2 * math.pi)
            dist = rng.uniform(0.45, 0.85) * shores[i]
            sp = peak0 * rng.uniform(0.35, 0.65)
            ss = shores[i] * rng.uniform(0.35, 0.6)
            sp_p = rng.uniform(1.2, 1.7)
            vols.append(Volcano(float(pos[0] + math.cos(ang) * dist), float(pos[1] + math.sin(ang) * dist),
                                sp - FLOOR, _profile_radius(ss, sp, sp_p), sp_p,
                                min(1.0, age + 0.1), sink * 0.8, erode=0.5 * min(1.0, age + 0.1) * sp, island=i, r_young=ss))
    # seamounts: carry the chain on past its old end, plus a stray or two
    for j in range(int(rng.integers(2, 5))):
        if j < 2:
            s = length + (j + 1) * rng.uniform(0.09, 0.14)
            pos = chain_point(min(s, length * 1.6)) + nrm * rng.uniform(-0.06, 0.06)
        else:
            pos = rng.uniform(0.12, 0.88, 2)
        pos = np.clip(pos, 0.16, 0.84)
        peak0 = rng.uniform(0.35, 0.6)
        shore = rng.uniform(0.022, 0.045)
        p = rng.uniform(1.4, 1.9)
        sink = peak0 + rng.uniform(-0.04, 0.06)     # the summit ends up near sea level
        vols.append(Volcano(float(pos[0]), float(pos[1]), peak0 - FLOOR, _profile_radius(shore, peak0, p),
                            p, 1.0, sink, erode=0.0, island=-1, r_young=shore))
    return vols


# --- grid helpers ------------------------------------------------------------

def _blur(a: np.ndarray, passes: int = 1) -> np.ndarray:
    for _ in range(passes):
        a = (a + np.roll(a, 1, 0) + np.roll(a, -1, 0)) / 3.0
        a = (a + np.roll(a, 1, 1) + np.roll(a, -1, 1)) / 3.0
    return a


def _shift(a: np.ndarray, dx: float, dy: float) -> np.ndarray:
    """a sampled at (x - dx, y - dy), bilinear, wrapping."""
    ix, iy = math.floor(dx), math.floor(dy)
    fx, fy = dx - ix, dy - iy
    a0 = np.roll(np.roll(a, iy, 0), ix, 1)
    a1 = np.roll(a0, 1, 1)
    b0 = np.roll(a0, 1, 0)
    b1 = np.roll(b0, 1, 1)
    return (a0 * (1 - fx) + a1 * fx) * (1 - fy) + (b0 * (1 - fx) + b1 * fx) * fy


def label_islands(land: np.ndarray) -> tuple[np.ndarray, list[int]]:
    """4-connected components of `land`: label grid (-1 = sea) and each one's cell count."""
    n = land.shape[0]
    lab = np.full(land.shape, -1, np.int32)
    sizes = []
    for y0, x0 in zip(*np.nonzero(land)):
        if lab[y0, x0] >= 0:
            continue
        k = len(sizes)
        lab[y0, x0] = k
        q = deque([(y0, x0)])
        c = 0
        while q:
            y, x = q.popleft()
            c += 1
            for yy, xx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= yy < n and 0 <= xx < n and land[yy, xx] and lab[yy, xx] < 0:
                    lab[yy, xx] = k
                    q.append((yy, xx))
        sizes.append(c)
    return lab, sizes


_NB = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]
_ND = [math.sqrt(2), 1, math.sqrt(2), 1, 1, math.sqrt(2), 1, math.sqrt(2)]


def drainage(h: np.ndarray, eps: float = 1e-5):
    """Priority-flood from the coast inward over land (h > 0).

    Returns (order, recv, dist): land cells (flat indices) in the order they
    were reached, lowest outlets first; each one's receiver (the cell it drains
    to, an ocean cell for coastal ones); and the step length to it in cells.
    Pits are filled implicitly: a cell's receiver is always earlier in `order`.
    """
    n = h.shape[0]
    flat = h.ravel()
    land = flat > 0
    done = ~land.copy()
    recv = np.full(n * n, -1, np.int64)
    dist = np.ones(n * n)
    level = flat.copy()
    heap: list = []
    ys, xs = np.nonzero(h > 0)
    for y, x in zip(ys.tolist(), xs.tolist()):
        i = y * n + x
        best = None
        for (dy, dx), dd in zip(_NB, _ND):
            yy, xx = y + dy, x + dx
            if not (0 <= yy < n and 0 <= xx < n):
                best = (-1, 1.0)
                break
            j = yy * n + xx
            if not land[j] and (best is None or flat[j] < flat[best[0]]):
                best = (j, dd)
        if best is not None:
            done[i] = True
            recv[i] = best[0]
            dist[i] = best[1]
            heapq.heappush(heap, (flat[i], i))
    order = []
    while heap:
        z, i = heapq.heappop(heap)
        order.append(i)
        y, x = divmod(i, n)
        for (dy, dx), dd in zip(_NB, _ND):
            yy, xx = y + dy, x + dx
            if 0 <= yy < n and 0 <= xx < n:
                j = yy * n + xx
                if not done[j]:
                    done[j] = True
                    recv[j] = i
                    dist[j] = dd
                    level[j] = max(flat[j], z + eps)
                    heapq.heappush(heap, (level[j], j))
    return np.array(order, np.int64), recv, dist


def accumulate(order: np.ndarray, recv: np.ndarray, size: int) -> np.ndarray:
    area = np.ones(size)
    for i in order[::-1].tolist():
        r = recv[i]
        if r >= 0:
            area[r] += area[i]
    return area


# --- the world ---------------------------------------------------------------

@dataclass
class World:
    seed: int
    n: int
    height: np.ndarray            # (n, n) sea level 0
    moisture: np.ndarray          # 0..1
    temperature: np.ndarray       # ~0..1
    biome: np.ndarray             # biome ids
    reef: np.ndarray              # 0..1 reef crest strength
    lagoon: np.ndarray            # bool, sheltered water inside a reef
    lava: np.ndarray              # 0..1 caldera glow on active cones
    flow: np.ndarray              # drainage area (cells), land only
    rivers: list = field(default_factory=list)      # [[(x, y, flow), ...], ...] map units
    volcanoes: list = field(default_factory=list)
    wind: float = 0.0             # direction the wind blows toward (radians)
    islands: np.ndarray | None = None
    island_sizes: list = field(default_factory=list)
    edge_clear: bool = True       # no land, reef or shallows near the map's edge

    @property
    def main_islands(self) -> int:
        return sum(1 for s in self.island_sizes if s >= MAIN_AREA * self.n * self.n)

    @property
    def land_fraction(self) -> float:
        return float((self.height > 0).mean())

    def ok(self) -> bool:
        return 3 <= self.main_islands <= 4 and 0.07 <= self.land_fraction <= 0.3 and self.edge_clear


def landform(rng, noise: Noise, n: int, vols: list[Volcano]):
    c = (np.arange(n) + 0.5) / n
    X, Y = np.meshgrid(c, c)
    # warped coordinates: coasts and contours bend in big soft blobs
    wx = X + 0.035 * noise.fbm(X * 5 + 11, Y * 5, 4) + 0.012 * noise.fbm(X * 17, Y * 17 + 5, 3)
    wy = Y + 0.035 * noise.fbm(X * 5, Y * 5 + 23, 4) + 0.012 * noise.fbm(X * 17 + 9, Y * 17, 3)
    h = np.full((n, n), FLOOR)
    reef = np.zeros((n, n))
    lagoon = np.zeros((n, n), bool)
    lava = np.zeros((n, n))
    for v in vols:
        r = np.hypot(wx - v.x, wy - v.y)
        s = np.exp(-(r / v.radius) ** v.p)
        cone = v.amp * s - v.erode * s ** 3 - v.sink * s ** 0.35
        if v.age < 0.3 and v.island >= 0:
            # caldera: a flat-floored bowl in the summit
            cr = 0.16 * v.radius
            bowl = np.clip((cr - r) / (0.35 * cr), 0.0, 1.0)
            bowl = bowl * bowl * (3 - 2 * bowl)
            cone = cone - 0.09 * (1 - v.age / 0.3) * bowl
            lava = np.maximum(lava, bowl * (1 - v.age / 0.3) * (r < cr * 0.8))
        h = h + cone
    # spurs and roughness, stronger on the land and the slopes
    lift = np.clip((h + 0.25) / 0.6, 0.0, 1.0)
    h = h + lift * (0.05 * noise.fbm(X * 9, Y * 9, 5) + 0.04 * (noise.ridged(X * 14 + 3, Y * 14, 4) - 0.6))
    # reefs grow where an old cone's young shoreline was
    for v in vols:
        if v.age < 0.25:
            continue
        r = np.hypot(wx - v.x, wy - v.y)
        rr = v.r_young * (1.0 + 0.04 * noise.fbm(X * 30 + v.x * 50, Y * 30, 2))
        w = 0.006 + 0.004 * v.age
        crest = np.exp(-((r - rr) / w) ** 2) * min(1.0, (v.age - 0.25) / 0.25)
        crest = crest * np.clip(0.7 + 1.2 * noise.fbm(X * 40 + v.y * 50, Y * 40, 3), 0.0, 1.0)
        reef = np.maximum(reef, crest)
        inside = (r < rr) & (h < 0)
        lagoon |= inside & ((v.island < 0) | (v.age > 0.8))
    # Lagoon floors, reef flats and motu are blended in by soft weights, not
    # clamped: a hard clamp leaves cliffs in the seabed that the renderers read
    # as coastlines, and stair-stepped edges.
    lag = _blur(lagoon.astype(float), 2)
    h = h + (np.maximum(h, -0.06 + 0.02 * noise.fbm(X * 20, Y * 20, 2)) - h) * lag
    flat = np.clip((reef - 0.25) / 0.3, 0.0, 1.0)
    flat = flat * flat * (3 - 2 * flat)
    h = h + (np.maximum(h, -0.012) - h) * flat
    # motu: the reef breaks the surface in a few spots
    motu = np.clip((reef - 0.5) / 0.2, 0.0, 1.0) * np.clip((noise.fbm(X * 55 + 7, Y * 55, 2) - 0.3) / 0.15, 0.0, 1.0)
    h = h + (np.maximum(h, 0.006) - h) * motu
    lagoon = lag > 0.5
    # keep the map's edge open sea
    edge = np.minimum(np.minimum(X, 1 - X), np.minimum(Y, 1 - Y))
    h = np.where(edge < 0.06, np.minimum(h, FLOOR + (h - FLOOR) * (edge / 0.06) ** 2), h)
    return h, reef, lagoon, lava


def erode(h: np.ndarray, iters: int = 4, k: float = 0.03, m: float = 0.5):
    """Implicit stream-power incision, then a light thermal (talus) pass."""
    n = h.shape[0]
    scale = (256.0 / n)             # results independent of the grid size
    flat = h.ravel().copy()
    land0 = flat > 0
    for _ in range(iters):
        order, recv, dist = drainage(flat.reshape(n, n))
        area = accumulate(order, recv, n * n) * scale * scale
        F = k * area ** m / (dist * scale)
        for i in order.tolist():
            r = recv[i]
            hr = max(flat[r], 0.0) if r >= 0 else 0.0
            f = F[i]
            flat[i] = (flat[i] + f * hr) / (1.0 + f)
        flat = np.where(land0, np.maximum(flat, 0.003), flat)
    h = flat.reshape(n, n)
    # thermal: slopes past the talus angle slump toward their neighbours' mean
    talus = 0.035 * scale
    for _ in range(3):
        nb = (np.roll(h, 1, 0) + np.roll(h, -1, 0) + np.roll(h, 1, 1) + np.roll(h, -1, 1)) / 4
        steep = np.clip((h - nb - talus) / talus, 0.0, 1.0)
        h = h + (nb - h) * 0.5 * steep
    return h


def trace_rivers(h: np.ndarray, threshold: float):
    n = h.shape[0]
    order, recv, dist = drainage(h)
    area = accumulate(order, recv, n * n)
    land = h.ravel() > 0
    flow = np.where(land, area, 0.0).reshape(n, n)
    big = land & (area >= threshold)
    has_donor = np.zeros(n * n, bool)
    for i in np.nonzero(big)[0].tolist():
        if recv[i] >= 0:
            has_donor[recv[i]] = True
    sources = np.nonzero(big & ~has_donor)[0]
    sources = sources[np.argsort(-area[sources])]
    seen = np.zeros(n * n, bool)
    rivers = []
    for s in sources.tolist():
        path = []
        i = s
        while True:
            y, x = divmod(i, n)
            path.append(((x + 0.5) / n, (y + 0.5) / n, float(area[i])))
            if seen[i] or not land[i]:
                break
            seen[i] = True
            r = recv[i]
            if r < 0:
                break
            i = r
        if len(path) >= 3:
            rivers.append(path)
    return rivers, flow


def climate(h: np.ndarray, wind: float, noise: Noise):
    """Moisture carried on the wind (rained out on rising ground) and temperature."""
    n = h.shape[0]
    land = h > 0
    hl = np.maximum(h, 0.0)
    dx, dy = math.cos(wind), math.sin(wind)
    rise = np.maximum(hl - _shift(hl, dx * 2, dy * 2), 0.0) * (n / 256.0)
    q = np.ones((n, n))
    rain = np.zeros((n, n))
    for _ in range(int(n * 1.3)):
        q = _shift(q, dx, dy)
        rain = q * (0.012 + 1.6 * rise) * land
        q = np.where(land, q - rain, q + (1.0 - q) * 0.08)
        q = np.clip(q, 0.0, 1.0)
        # the map's border is open ocean upwind
        q[0, :] = q[-1, :] = 1.0
        q[:, 0] = q[:, -1] = 1.0
    rain = _blur(rain, 3)
    c = (np.arange(n) + 0.5) / n
    X, Y = np.meshgrid(c, c)
    moist = rain / (np.percentile(rain[land], 90) + 1e-9) if land.any() else rain
    moist = 0.15 + 0.85 * moist + 0.08 * noise.fbm(X * 6 + 40, Y * 6, 3)
    moist = np.clip(moist, 0.0, 1.0)
    temp = 0.9 - 0.12 * Y - 0.85 * hl + 0.03 * noise.fbm(X * 4, Y * 4 + 60, 2)
    return moist, temp


def classify(h, moist, temp, slope, reef, lagoon, lava, coast_dist):
    land = h > 0
    b = np.full(h.shape, DEEP, np.int8)
    b[h > -0.28] = SHELF
    b[h > -0.07] = SHALLOW
    b[lagoon & ~land] = LAGOON
    b[(reef > 0.45) & ~land] = REEF
    sel = [
        lava > 0.3,
        temp < 0.2,
        (h > 0.78) | (slope > 1.6) | ((h > 0.55) & (moist < 0.3)),
        h < 0.012,
        (h < 0.05) & (moist > 0.45) & (coast_dist < 0.025) & (temp > 0.6),
        (h > 0.28) & (moist > 0.4),
        moist > 0.55,
        moist > 0.28,
    ]
    ids = [LAVA, SNOW, ROCK, BEACH, MANGROVE, HIGHLAND, JUNGLE, GRASS]
    lb = np.select(sel, ids, SCRUB).astype(np.int8)
    return np.where(land, lb, b)


def coast_distance(land: np.ndarray, steps: int = 24) -> np.ndarray:
    """Rough distance (map units) from each cell to the nearest coast, both ways."""
    n = land.shape[0]
    d = np.full(land.shape, steps, float)
    for mask in (land, ~land):
        cur = mask.copy()
        grown = np.zeros_like(mask)
        for s in range(1, steps + 1):
            nb = cur | np.roll(cur, 1, 0) | np.roll(cur, -1, 0) | np.roll(cur, 1, 1) | np.roll(cur, -1, 1)
            if s % 2 == 0:   # alternate 8-connected steps: an octagonal (near round) distance
                nb |= np.roll(np.roll(cur, 1, 0), 1, 1) | np.roll(np.roll(cur, 1, 0), -1, 1) \
                    | np.roll(np.roll(cur, -1, 0), 1, 1) | np.roll(np.roll(cur, -1, 0), -1, 1)
            new = nb & ~cur & ~mask
            d[new & ~grown] = s
            grown |= new
            cur = nb
    return d / n


def generate(seed: int, n: int = 256, erosion_iters: int = 4) -> World:
    rng = np.random.default_rng(seed)
    noise = Noise(rng)
    vols = place_volcanoes(rng)
    h, reef, lagoon, lava = landform(rng, noise, n, vols)
    h = erode(h, erosion_iters)
    rivers, flow = trace_rivers(h, threshold=0.0009 * n * n)
    wind = float(rng.uniform(0, 2 * math.pi))
    moist, temp = climate(h, wind, noise)
    # rivers water their banks
    moist = np.clip(moist + 0.25 * np.clip(_blur((flow > 0.0012 * n * n).astype(float), 2) * 3, 0, 1), 0, 1)
    gy, gx = np.gradient(h, 1.0 / n)
    slope = np.hypot(gx, gy) * 0.08
    land = h > 0
    cd = coast_distance(land)
    biome = classify(h, moist, temp, slope, reef, lagoon, lava, cd)
    lab, sizes = label_islands(land)
    b = max(2, int(0.04 * n))
    near = (h > -0.07) | lagoon | (reef > 0.35)
    clear = not (near[:b].any() or near[-b:].any() or near[:, :b].any() or near[:, -b:].any())
    return World(seed, n, h, moist, temp, biome, reef, lagoon & ~land, lava, flow, rivers, vols,
                 wind, lab, sizes, clear)
