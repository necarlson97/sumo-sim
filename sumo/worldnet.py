"""Stables and the subway on a generated archipelago (docs/world_map.md, steps 6-7).

    sites = place_stables(world, stables)          # {stable id: (x, y)} map units
    net = build_subway(world, sites)                # Subway: edges, lines, routes

Stables. Every land cell gets a habitability score (as O'Leary's city
placement): near the coast, on a river, gentle slope, low ground. Each stable
adds its own taste (AFFINITY: the Volcanics on the active volcano's flank,
Oceaneers by the reef, ...). The best few spots per stable are candidates, and
a coordinate descent picks one each, trading score against crowding (stables
closer than SPACING) and more than MAX_PER_ISLAND on one island.

Subway. A terrain cost per cell (slope and height on land, a heavy price per
cell of water, so crossings stay short), Dijkstra from each station, a Gabriel
graph of the stations, its cheapest spanning tree plus a loop or two where
the tree makes a long detour. The edges are grouped into lines (longest
uncovered path first, at most 4 legs, so a long trunk splits into lines
meeting at an interchange), each given a metro colour. Each edge's geographic path
is simplified and snapped to 8 directions (Beck's octilinear style), the bend
of every snapped leg put wherever the terrain is cheaper.
"""
from __future__ import annotations

import heapq
import itertools
import math
from dataclasses import dataclass, field

import numpy as np

from sumo import worldgen as wg

SPACING = 0.13          # stables closer than this (map units) crowd each other
MAX_PER_ISLAND = 3
LINE_COLOURS = [("red", "e8505b"), ("blue", "3d7bd9"), ("green", "3fae6a"),
                ("orange", "f2994a"), ("purple", "9b6bd6"), ("yellow", "e8c547")]


def _norm(a: np.ndarray, land: np.ndarray) -> np.ndarray:
    v = a[land]
    if v.size == 0:
        return a
    lo, hi = np.percentile(v, 2), np.percentile(v, 98)
    return np.clip((a - lo) / (hi - lo + 1e-9), 0.0, 1.0)


def _band(a, lo, hi, soft):
    return np.clip((a - lo + soft) / soft, 0, 1) * np.clip((hi - a + soft) / soft, 0, 1)


def _upwind_open(w: wg.World, reach: float = 0.05) -> np.ndarray:
    """1 where the ground looks straight out to sea against the wind (exposed)."""
    n = w.n
    sea = (w.height <= 0).astype(float)
    acc = np.zeros_like(sea)
    dx, dy = -math.cos(w.wind), -math.sin(w.wind)
    steps = max(2, int(reach * n))
    for s in range(1, steps + 1):
        acc += wg._shift(sea, -dx * s, -dy * s)
    return acc / steps


def fields(w: wg.World) -> dict:
    n = w.n
    h = w.height
    land = h > 0
    gy, gx = np.gradient(h, 1.0 / n)
    slope = np.hypot(gx, gy) * 0.08
    cd = wg.coast_distance(land)
    flow = np.log1p(w.flow)
    blur_r = max(1, int(n / 128))
    young = [v for v in w.volcanoes if v.age < 0.3 and v.island >= 0]
    c = (np.arange(n) + 0.5) / n
    X, Y = np.meshgrid(c, c)
    d_young = np.full((n, n), 9.0)
    for v in young:
        d_young = np.minimum(d_young, np.hypot(X - v.x, Y - v.y))
    big = int(np.argmax(w.island_sizes)) if w.island_sizes else -1
    isl = w.islands
    size = np.zeros((n, n))
    for k, s in enumerate(w.island_sizes):
        size[isl == k] = s / (n * n)
    return dict(h=h, land=land, slope=slope, cd=cd, flow=flow, X=X, Y=Y, d_young=d_young,
                big=(isl == big), size=size, blur=blur_r,
                reef_near=wg._blur(np.maximum(w.reef, w.lagoon.astype(float)), 4 * blur_r),
                mouth=wg._blur(np.where(cd < 0.02, w.flow, 0.0), 2 * blur_r),
                rough=wg._blur(slope, 3 * blur_r), exposed=_upwind_open(w))


def habitability(w: wg.World, f: dict) -> np.ndarray:
    coast = np.exp(-(f["cd"] / 0.03) ** 2)
    river = _norm(f["flow"], f["land"])
    flat = 1 - np.clip(f["slope"] / 0.8, 0, 1)
    low = 1 - np.clip(f["h"] / 0.5, 0, 1)
    s = 1.0 * coast + 0.8 * river + 0.6 * flat + 0.5 * low
    ok = f["land"] & (f["h"] > 0.012) & (f["h"] < 0.8) & (w.lava < 0.1) & (f["size"] > 0.002)
    return np.where(ok, s / 2.9, -1.0)


def affinity(stable_id: str, w: wg.World, f: dict) -> np.ndarray:
    land = f["land"]
    m, t, h = w.moisture, w.temperature, f["h"]
    a = {
        "volcanics": np.exp(-(f["d_young"] / 0.07) ** 2) * _band(h, 0.12, 0.6, 0.1),
        "oceaneers": np.exp(-(f["cd"] / 0.012) ** 2) * (0.4 + _norm(f["reef_near"], land))
                      * (1.2 - np.clip(f["size"] / 0.05, 0, 1) * 0.4),
        "wind_walkers": f["exposed"] * _band(h, 0.15, 0.55, 0.1) + 0.3 * _norm(f["rough"], land),
        "ancient_lizards": _norm(m, land) * _norm(t, land) * (1 - np.clip(h / 0.15, 0, 1)),
        "lost_spirits": _norm(m, land) * _band(h, 0.28, 0.6, 0.08)
                         * np.clip(f["cd"] / 0.05, 0, 1),
        "royal_bloods": _norm(np.log1p(f["mouth"]), land) * (0.6 + 0.4 * f["big"])
                         * (1 - np.clip(f["slope"] / 0.6, 0, 1)),
        "angular_solids": _norm(f["rough"], land) * (1.2 - _norm(m, land)) * _band(h, 0.08, 0.55, 0.1),
    }.get(stable_id)
    if a is None:
        return np.zeros_like(h)
    return _norm(a, land)


def _peaks(score: np.ndarray, count: int, radius: int) -> list[tuple[int, int, float]]:
    """The `count` best cells, none within `radius` cells of a better one."""
    s = score.copy()
    n = s.shape[0]
    out = []
    flat = np.argsort(-s, axis=None)
    taken = np.zeros_like(s, bool)
    for i in flat.tolist():
        y, x = divmod(i, n)
        if s[y, x] <= 0:
            break
        if taken[y, x]:
            continue
        out.append((y, x, float(s[y, x])))
        taken[max(0, y - radius):y + radius + 1, max(0, x - radius):x + radius + 1] = True
        if len(out) >= count:
            break
    return out


def place_stables(w: wg.World, stable_ids: list[str], fld: dict | None = None) -> dict:
    f = fld or fields(w)
    n = w.n
    hab = habitability(w, f)
    cands = {}
    for sid in stable_ids:
        sc = np.where(hab > 0, 0.6 * hab + 1.0 * affinity(sid, w, f), -1.0)
        cands[sid] = _peaks(sc, 40, max(2, int(0.02 * n)))
    ids = [s for s in stable_ids if cands[s]]

    def pos(sid, k):
        y, x, _ = cands[sid][k]
        return (x + 0.5) / n, (y + 0.5) / n, int(w.islands[y, x])

    def total(choice):
        s = sum(cands[sid][k][2] for sid, k in choice.items())
        ps = [pos(sid, k) for sid, k in choice.items()]
        for a, b in itertools.combinations(ps, 2):
            d = math.hypot(a[0] - b[0], a[1] - b[1])
            if d < SPACING:
                s -= 3.0 * (1 - d / SPACING)
        per = {}
        for p in ps:
            per[p[2]] = per.get(p[2], 0) + 1
        s -= sum(max(0, c - MAX_PER_ISLAND) for c in per.values()) * 1.5
        return s

    choice = {sid: 0 for sid in ids}
    for _ in range(12):
        changed = False
        for sid in ids:
            best_k, best = choice[sid], total(choice)
            for k in range(len(cands[sid])):
                choice[sid] = k
                v = total(choice)
                if v > best + 1e-9:
                    best_k, best = k, v
            if best_k != choice[sid]:
                changed = True
            choice[sid] = best_k
        if not changed:
            break
    return {sid: pos(sid, k)[:2] for sid, k in choice.items()}


# --- subway ------------------------------------------------------------------

def cost_grid(w: wg.World, f: dict) -> np.ndarray:
    h = w.height
    land = h > 0
    c_land = 1.0 + 8.0 * np.clip(f["slope"], 0, 2) + 2.5 * np.maximum(h, 0)
    c_sea = np.where(h > -0.07, 9.0, np.where(h > -0.28, 13.0, 18.0))
    return np.where(land, c_land, c_sea)


def dijkstra(cost: np.ndarray, start: tuple[int, int]):
    n = cost.shape[0]
    dist = np.full(n * n, np.inf)
    parent = np.full(n * n, -1, np.int64)
    flat = cost.ravel()
    s = start[0] * n + start[1]
    dist[s] = 0.0
    heap = [(0.0, s)]
    while heap:
        d, i = heapq.heappop(heap)
        if d > dist[i]:
            continue
        y, x = divmod(i, n)
        for (dy, dx), dd in zip(wg._NB, wg._ND):
            yy, xx = y + dy, x + dx
            if 0 <= yy < n and 0 <= xx < n:
                j = yy * n + xx
                nd = d + dd * 0.5 * (flat[i] + flat[j])
                if nd < dist[j]:
                    dist[j] = nd
                    parent[j] = i
                    heapq.heappush(heap, (nd, j))
    return dist, parent


def _path(parent, n, start: int, goal: int) -> list[tuple[float, float]]:
    out = []
    i = goal
    while i >= 0:
        y, x = divmod(i, n)
        out.append(((x + 0.5) / n, (y + 0.5) / n))
        if i == start:
            break
        i = parent[i]
    return out[::-1]


def _gabriel(pts: list) -> list[tuple[int, int]]:
    out = []
    for i, j in itertools.combinations(range(len(pts)), 2):
        mx, my = (pts[i][0] + pts[j][0]) / 2, (pts[i][1] + pts[j][1]) / 2
        r2 = ((pts[i][0] - pts[j][0]) ** 2 + (pts[i][1] - pts[j][1]) ** 2) / 4
        if all((pts[k][0] - mx) ** 2 + (pts[k][1] - my) ** 2 >= r2
               for k in range(len(pts)) if k not in (i, j)):
            out.append((i, j))
    return out


def _dp(pts, tol):
    """Douglas-Peucker simplification."""
    if len(pts) < 3:
        return list(pts)
    a, b = np.array(pts[0]), np.array(pts[-1])
    ab = b - a
    L = np.linalg.norm(ab) + 1e-12
    P = np.array(pts)
    d = np.abs(ab[0] * (P[:, 1] - a[1]) - ab[1] * (P[:, 0] - a[0])) / L
    k = int(np.argmax(d))
    if d[k] <= tol:
        return [pts[0], pts[-1]]
    return _dp(pts[:k + 1], tol)[:-1] + _dp(pts[k:], tol)


def _line_cost(cost, n, a, b, samples=12):
    s = 0.0
    for t in np.linspace(0, 1, samples):
        x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
        s += cost[min(n - 1, int(y * n)), min(n - 1, int(x * n))]
    return s * math.hypot(b[0] - a[0], b[1] - a[1]) / samples


def octilinear(path, cost, tol=0.012):
    """Simplify, then turn each leg into a straight run plus a 45-degree run,
    bending on whichever side the terrain is cheaper."""
    n = cost.shape[0]
    pts = _dp(path, tol)
    out = [pts[0]]
    for a, b in zip(pts[:-1], pts[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        dg = min(abs(dx), abs(dy))
        diag = (math.copysign(dg, dx), math.copysign(dg, dy))
        if abs(dx) > abs(dy):
            straight = (dx - diag[0], 0.0)
        else:
            straight = (0.0, dy - diag[1])
        m1 = (a[0] + diag[0], a[1] + diag[1])          # diagonal first
        m2 = (a[0] + straight[0], a[1] + straight[1])  # straight first
        c1 = _line_cost(cost, n, a, m1) + _line_cost(cost, n, m1, b)
        c2 = _line_cost(cost, n, a, m2) + _line_cost(cost, n, m2, b)
        m = m1 if c1 <= c2 else m2
        if math.hypot(m[0] - a[0], m[1] - a[1]) > 1e-4 and math.hypot(b[0] - m[0], b[1] - m[1]) > 1e-4:
            out.append(m)
        out.append(b)
    # merge collinear runs
    merged = [out[0]]
    for p in out[1:]:
        if len(merged) >= 2:
            a, b = merged[-2], merged[-1]
            d1 = (b[0] - a[0], b[1] - a[1])
            d2 = (p[0] - b[0], p[1] - b[1])
            if abs(d1[0] * d2[1] - d1[1] * d2[0]) < 1e-9 and d1[0] * d2[0] + d1[1] * d2[1] > 0:
                merged[-1] = p
                continue
        merged.append(p)
    return merged


@dataclass
class Subway:
    stations: list                 # stable ids, index = station
    points: list                   # (x, y) per station
    edges: list                    # [(i, j)]
    edge_cost: dict                # (i, j) -> route cost
    geo: dict                      # (i, j) -> geographic path [(x, y)], from i to j
    schematic: dict                # (i, j) -> octilinear path, from i to j
    lines: list = field(default_factory=list)   # [{name, colour, stations: [i...]}]

    def _key(self, i, j):
        return (i, j) if (i, j) in self.schematic else (j, i)

    def leg(self, i, j, schematic=True) -> list:
        k = self._key(i, j)
        p = (self.schematic if schematic else self.geo)[k]
        return p if k == (i, j) else p[::-1]

    def route(self, a: int, b: int) -> list[int]:
        """Stations along the cheapest ride from a to b."""
        adj = {}
        for (i, j) in self.edges:
            c = self.edge_cost[(i, j)]
            adj.setdefault(i, []).append((j, c))
            adj.setdefault(j, []).append((i, c))
        dist = {a: 0.0}
        prev = {}
        heap = [(0.0, a)]
        while heap:
            d, i = heapq.heappop(heap)
            if i == b:
                break
            if d > dist.get(i, math.inf):
                continue
            for j, c in adj.get(i, []):
                if d + c < dist.get(j, math.inf):
                    dist[j] = d + c
                    prev[j] = i
                    heapq.heappush(heap, (d + c, j))
        out = [b]
        while out[-1] != a:
            out.append(prev[out[-1]])
        return out[::-1]


def _group_lines(edges, cost, rng, max_edges: int = 4) -> list[list[int]]:
    left = set(edges)
    lines = []
    while left:
        adj = {}
        for (i, j) in left:
            adj.setdefault(i, []).append(j)
            adj.setdefault(j, []).append(i)
        best, best_c = None, -1.0

        def dfs(path, used, c):
            nonlocal best, best_c
            if c > best_c:
                best, best_c = list(path), c
            if len(path) > max_edges:
                return
            for j in adj.get(path[-1], []):
                e = (min(path[-1], j), max(path[-1], j))
                if e not in used:
                    used.add(e)
                    path.append(j)
                    dfs(path, used, c + cost[e])
                    path.pop()
                    used.remove(e)

        for s in adj:
            dfs([s], set(), 0.0)
        lines.append(best)
        for a, b in zip(best[:-1], best[1:]):
            left.discard((min(a, b), max(a, b)))
    return lines


def build_subway(w: wg.World, sites: dict, fld: dict | None = None, extra_ratio: float = 1.35,
                 max_extra: int = 3) -> Subway:
    f = fld or fields(w)
    n = w.n
    cost = cost_grid(w, f)
    ids = list(sites)
    pts = [sites[s] for s in ids]
    cells = [(min(n - 1, int(p[1] * n)), min(n - 1, int(p[0] * n))) for p in pts]
    runs = [dijkstra(cost, c) for c in cells]
    flat_idx = [c[0] * n + c[1] for c in cells]
    gab = _gabriel(pts)
    ecost = {(i, j): float(runs[i][0][flat_idx[j]]) for i, j in gab}
    # cheapest spanning tree (Kruskal)
    parent = list(range(len(ids)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    tree = []
    for e in sorted(gab, key=lambda e: ecost[e]):
        ra, rb = find(e[0]), find(e[1])
        if ra != rb:
            parent[ra] = rb
            tree.append(e)
    edges = list(tree)
    # loops where the tree makes a long detour
    tmp = Subway(ids, pts, edges, ecost, {e: [] for e in edges}, {e: [] for e in edges})
    def ride(a, b):
        r = tmp.route(a, b)
        return sum(ecost[(min(x, y), max(x, y))] for x, y in zip(r[:-1], r[1:]))
    extra = sorted(((ride(i, j) / ecost[(i, j)], (i, j)) for (i, j) in gab if (i, j) not in tree), reverse=True)
    for ratio, e in extra[:max_extra]:
        if ratio > extra_ratio:
            edges.append(e)
    geo, sch = {}, {}
    for (i, j) in edges:
        p = _path(runs[i][1], n, flat_idx[i], flat_idx[j])
        p[0], p[-1] = pts[i], pts[j]
        geo[(i, j)] = p
        sch[(i, j)] = octilinear(p, cost)
    net = Subway(ids, pts, edges, ecost, geo, sch)
    rng = np.random.default_rng(w.seed + 7)
    order = rng.permutation(len(LINE_COLOURS))
    for k, st in enumerate(_group_lines(edges, ecost, rng)):
        name, hexc = LINE_COLOURS[order[k % len(order)]]
        net.lines.append({"name": name, "colour": hexc, "stations": st})
    return net
