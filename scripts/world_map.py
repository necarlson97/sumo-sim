"""World map lab: generate seeded archipelagos (sumo/worldgen.py) and pick one.

A quick flat Memphis render of each world (the real look is the Godot scene,
docs/world_map.md): pastel biomes, terraces, a two-tone lilac hillshade,
banded bathymetry with coast echo lines, a flat drop shadow under the land,
reefs, rivers and a soft ink coastline.

    .venv\\Scripts\\python.exe scripts\\world_map.py --sheet 24 [--start 0] [--all]
        contact sheet of the first 24 seeds that pass the filters (3-4 main
        islands, a sane land share), from seed --start: runs/world/sheet.png
    .venv\\Scripts\\python.exe scripts\\world_map.py --seed 17 [--size 384] [--px 1024]
        one world, larger: runs/world/seed_17.png
"""
from __future__ import annotations

import argparse
import colorsys
import json
import math
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sumo import worldgen as wg  # noqa: E402
from sumo import worldnet as wn  # noqa: E402
from sumo import worldprops as wp  # noqa: E402
from sumo import worldlabels as wl  # noqa: E402


def _hex(s: str) -> np.ndarray:
    s = s.lstrip("#")
    return np.array([int(s[i:i + 2], 16) / 255.0 for i in (0, 2, 4)])


INK = _hex("2e2f45")
PAPER = _hex("fbf8f3")
SHADE = np.array([0.74, 0.72, 0.86])

BIOME_RGB = {
    wg.BEACH: "ffe6b0", wg.MANGROVE: "7cc9a4", wg.JUNGLE: "68c493", wg.GRASS: "b8e08e",
    wg.SCRUB: "ffd29c", wg.HIGHLAND: "5fb0a6", wg.ROCK: "c6b6d9", wg.SNOW: "fbf8f3",
    wg.LAVA: "ff8a6b",
}
# ocean colour by depth (-height): (depth, colour)
OCEAN = [(0.0, "c8f2ec"), (0.04, "afe0f2"), (0.12, "a3c8f7"), (0.26, "93b0ee"), (0.45, "8396e0")]
LAGOON_RGB = _hex("bff3e6")
REEF_RGB = _hex("f2fbf7")
RIVER_RGB = _hex("9fd0f5")


def _up(a: np.ndarray, px: int) -> np.ndarray:
    return np.asarray(Image.fromarray(a.astype(np.float32), "F").resize((px, px), Image.BICUBIC))


def _smooth(a, t0, t1):
    t = np.clip((a - t0) / (t1 - t0), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def _biome_colours(b: np.ndarray) -> np.ndarray:
    out = np.zeros(b.shape + (3,))
    for k, c in BIOME_RGB.items():
        out[b == k] = _hex(c)
    return out


def _chaikin(pts, rounds=2):
    for _ in range(rounds):
        if len(pts) < 3:
            return pts
        out = [pts[0]]
        for a, b in zip(pts[:-1], pts[1:]):
            out.append((0.75 * a[0] + 0.25 * b[0], 0.75 * a[1] + 0.25 * b[1], a[2]))
            out.append((0.25 * a[0] + 0.75 * b[0], 0.25 * a[1] + 0.75 * b[1], b[2]))
        out.append(pts[-1])
        pts = out
    return pts


def render(w: wg.World, px: int = 512) -> Image.Image:
    n = w.n
    H = _up(w.height, px)
    M = _up(w.moisture, px)
    T = _up(w.temperature, px)
    R = _up(w.reef, px)
    L = _up(w.lagoon.astype(float), px) > 0.5
    V = _up(w.lava, px)
    land = H > 0
    gy, gx = np.gradient(H, 1.0 / px)
    slope = np.hypot(gx, gy) * 0.08
    cd = _up(wg._blur(wg.coast_distance(w.height > 0), 3), px)
    b = wg.classify(H, M, T, slope, R, L, V, cd)

    # --- land: biome fill, terraces, two-tone hillshade
    col = _biome_colours(b)
    step = 0.13
    band = np.floor(np.maximum(H, 0) / step)
    frac = np.maximum(H, 0) / step - band
    col = col + (PAPER - col) * np.clip(band * 0.07, 0, 0.35)[..., None]      # paler as it climbs
    col = col * (0.95 + 0.07 * frac)[..., None]                               # soft gradient per terrace
    edge = (frac < 0.06) & (band > 0)
    col[edge] *= 0.93
    zs = 2.2
    nx, ny, nz = -gx * zs, -gy * zs, np.ones_like(H)
    ln = np.sqrt(nx * nx + ny * ny + nz * nz)
    sun = np.array([-0.55, -0.6, 0.58])
    sun = sun / np.linalg.norm(sun)
    d = (nx * sun[0] + ny * sun[1] + nz * sun[2]) / ln
    shade = _smooth(-d, -0.62, -0.5)                  # hard-ish toon step
    col = col * (1 - 0.6 * shade[..., None] * (1 - SHADE))
    lit = _smooth(d, 0.9, 0.97)
    col = col + (1 - col) * 0.12 * lit[..., None]

    # --- ocean: banded depth, lagoons, reefs, echo lines, drop shadow
    depth = np.maximum(-H, 0)
    stops = [s for s, _ in OCEAN]
    cols = [_hex(c) for _, c in OCEAN]
    idx = np.clip(np.searchsorted(stops, depth) - 1, 0, len(stops) - 2)
    lo = np.array(stops)[idx]
    hi = np.array(stops)[idx + 1]
    t = np.clip((depth - lo) / (hi - lo), 0, 1)
    t = 0.25 * _smooth(t, 0.0, 1.0) + 0.75 * _smooth(t, 0.85, 1.0)   # posterized, soft band edges
    ca = np.array(cols)[idx]
    cb = np.array(cols)[idx + 1]
    sea = ca + (cb - ca) * t[..., None]
    sea[L] = LAGOON_RGB
    sea = sea + (REEF_RGB - sea) * _smooth(R, 0.35, 0.6)[..., None]
    dist = cd * px / 512.0 * 512        # map units -> 'px at 512'
    for k, ring in enumerate((0.012, 0.024, 0.04)):
        lw = 0.0018
        a = _smooth(-np.abs(cd - ring), -lw, -lw * 0.3) * (0.55 - 0.15 * k)
        sea = sea + (1 - sea) * a[..., None]
    off = max(1, int(round(px * 0.007)))
    shadow = np.roll(np.roll(land, off, 0), off, 1) & ~land
    sea[shadow] = sea[shadow] * (1 - 0.35 * (1 - SHADE))
    out = np.where(land[..., None], col, sea)

    # --- soft ink coastline: about 1.2 px wide from the height's own gradient
    g = np.hypot(gx, gy) / px + 1e-6
    cdist = np.abs(H) / g
    ink = _smooth(-cdist, -1.4, -0.4) * 0.75
    out = out + (INK - out) * ink[..., None]

    img = Image.fromarray((np.clip(out, 0, 1) * 255).astype(np.uint8), "RGB")
    # --- rivers
    dr = ImageDraw.Draw(img)
    s = px
    for path in w.rivers:
        pts = _chaikin(path)
        for a, b2 in zip(pts[:-1], pts[1:]):
            wdt = max(1, int(round(math.sqrt(a[2] / (n * n)) * px * 0.06)))
            dr.line([(a[0] * s, a[1] * s), (b2[0] * s, b2[1] * s)], fill=tuple(int(c * 255) for c in RIVER_RGB),
                    width=wdt, joint="curve")
    return img


def load_stables() -> list[dict]:
    """The stables in id order (as banzuke_data.load_stables)."""
    out = [json.loads(f.read_text(encoding="utf-8")) for f in (ROOT / "data" / "stables").glob("*.json")]
    return sorted(out, key=lambda st: st["id"])


def stable_rgb(st: dict) -> tuple:
    return tuple(int(c * 255) for c in colorsys.hsv_to_rgb(st.get("hue", 0.0), 0.62, 0.93))


def _tint(hexc: str, t: float) -> tuple:
    c = _hex(hexc)
    return tuple(int(v * 255) for v in c + (1 - c) * t)


def _round_corners(pts, radius=0.018, steps=6):
    """Fixed-radius fillets at each bend (a metro map's tight, even corners)."""
    if len(pts) < 3:
        return list(pts)
    out = [pts[0]]
    for a, b, c in zip(pts[:-2], pts[1:-1], pts[2:]):
        la = math.hypot(b[0] - a[0], b[1] - a[1])
        lc = math.hypot(c[0] - b[0], c[1] - b[1])
        r = min(radius, 0.45 * la, 0.45 * lc)
        if r < 1e-6:
            out.append(b)
            continue
        p0 = (b[0] + (a[0] - b[0]) * r / la, b[1] + (a[1] - b[1]) * r / la)
        p2 = (b[0] + (c[0] - b[0]) * r / lc, b[1] + (c[1] - b[1]) * r / lc)
        for k in range(steps + 1):
            t = k / steps
            out.append(((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * b[0] + t * t * p2[0],
                        (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * b[1] + t * t * p2[1]))
    out.append(pts[-1])
    return out


def _offset(pts, d):
    """Polyline moved sideways by d (left of travel), mitred per vertex."""
    if d == 0 or len(pts) < 2:
        return pts
    P = np.array(pts, float)
    seg = np.diff(P, axis=0)
    seg /= np.linalg.norm(seg, axis=1, keepdims=True) + 1e-12
    nrm = np.stack([-seg[:, 1], seg[:, 0]], 1)
    vn = np.zeros_like(P)
    vn[:-1] += nrm
    vn[1:] += nrm
    vn /= np.linalg.norm(vn, axis=1, keepdims=True) + 1e-12
    cos_half = np.ones(len(P))
    cos_half[1:-1] = np.maximum(0.5, (vn[1:-1] * nrm[:-1]).sum(1))
    return [tuple(v) for v in P + vn * (d / cos_half)[:, None]]


def overlay(img: Image.Image, w: wg.World, net: wn.Subway, stables: list[dict], host: str | None = None,
            ss: int = 3) -> Image.Image:
    """The subway (near-white tints of each line's colour), the host's visitors'
    rides traced in their stables' hues, and the stable dots."""
    px = img.size[0]
    S = px * ss
    lay = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    by_id = {st["id"]: st for st in stables}
    lw = px * 0.0075 * ss
    sh = px * 0.003 * ss

    def P(pts):
        return [(x * S, y * S) for x, y in pts]

    def poly(pts, fill, width):
        d.line(pts, fill=fill, width=int(round(width)), joint="curve")
        r = width / 2
        for x, y in (pts[0], pts[-1]):
            d.ellipse([x - r, y - r, x + r, y + r], fill=fill)

    line_paths = []
    for ln in net.lines:
        st = ln["stations"]
        pts = []
        for a, b in zip(st[:-1], st[1:]):
            leg = net.leg(a, b)
            pts += leg if not pts else leg[1:]
        line_paths.append((ln, P(_round_corners(pts))))
    for ln, pts in line_paths:      # flat Memphis shadow
        poly([(x + sh, y + sh) for x, y in pts], (46, 47, 69, 50), lw)
    for ln, pts in line_paths:
        poly(pts, _tint(ln["colour"], 0.72) + (255,), lw)

    if host in net.stations:
        h = net.stations.index(host)
        use = {}
        for v in range(len(net.stations)):
            if v == h:
                continue
            r = net.route(v, h)
            for a, b in zip(r[:-1], r[1:]):
                use.setdefault((min(a, b), max(a, b)), []).append(v)
        tw = lw * 0.62
        for (a, b), vs in use.items():
            leg = _round_corners(net.leg(a, b))
            for k, v in enumerate(sorted(vs)):
                off = (k - (len(vs) - 1) / 2) * tw / S
                poly(P(_offset(leg, off)), stable_rgb(by_id[net.stations[v]]) + (255,), tw * 0.95)
        hx, hy = net.points[h]
        c = stable_rgb(by_id[host])
        for k in range(4):
            r = (0.03 + 0.017 * k) * S
            d.ellipse([hx * S - r, hy * S - r, hx * S + r, hy * S + r], outline=c + (200 - 45 * k,),
                      width=int(0.004 * S))

    for sid, (x, y) in zip(net.stations, net.points):
        st = by_id.get(sid, {"hue": 0.0})
        r = px * 0.021 * ss
        cx, cy = x * S, y * S
        d.ellipse([cx - r + sh, cy - r + sh, cx + r + sh, cy + r + sh], fill=(46, 47, 69, 70))
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(251, 248, 243, 255))
        ri = r * 0.8
        d.ellipse([cx - ri, cy - ri, cx + ri, cy + ri], fill=stable_rgb(st) + (255,))
        f = ROOT / "assets" / "stables" / f"{sid}.png"
        if f.exists():
            size = int(ri * 1.35)
            a = Image.open(f).convert("RGBA").getchannel("A").resize((size, size), Image.LANCZOS)
            lay.paste(Image.new("RGBA", a.size, (251, 248, 243, 255)), (int(cx - size / 2), int(cy - size / 2)), a)
    lay = lay.resize((px, px), Image.LANCZOS)
    out = img.convert("RGBA")
    out.alpha_composite(lay)
    return out.convert("RGB")


def world_with_net(seed, size, stables):
    w = wg.generate(seed, size)
    f = wn.fields(w)
    sites = wn.place_stables(w, [st["id"] for st in stables], f)
    return w, sites, wn.build_subway(w, sites, f)


def _font(size):
    for f in ("C:/Windows/Fonts/arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default()


def _one(args):
    seed, size, px, keep_all = args
    w = wg.generate(seed, size)
    if not keep_all and not w.ok():
        return seed, None, w.main_islands, w.land_fraction
    stables = load_stables()
    f = wn.fields(w)
    net = wn.build_subway(w, wn.place_stables(w, [st["id"] for st in stables], f), f)
    return seed, overlay(render(w, px), w, net, stables), w.main_islands, w.land_fraction


def sheet(count, start, size, px, keep_all, out: Path, cols=6):
    found = []
    seed = start
    t0 = time.time()
    with ProcessPoolExecutor() as ex:
        while len(found) < count:
            batch = [(s, size, px, keep_all) for s in range(seed, seed + 16)]
            seed += 16
            for s, img, k, lf in ex.map(_one, batch):
                tag = "ok" if img is not None and not keep_all or keep_all and 3 <= k <= 4 else "--"
                print(f"seed {s:5d}  main islands {k}  land {lf:.2f}  {tag}", flush=True)
                if img is not None and len(found) < count:
                    found.append((s, img, k, lf))
    rows = math.ceil(len(found) / cols)
    pad, lab = 10, 26
    W = cols * (px + pad) + pad
    Hh = rows * (px + pad + lab) + pad
    canvas = Image.new("RGB", (W, Hh), tuple(int(c * 255) for c in PAPER))
    d = ImageDraw.Draw(canvas)
    f = _font(18)
    for i, (s, img, k, lf) in enumerate(found):
        x = pad + (i % cols) * (px + pad)
        y = pad + (i // cols) * (px + pad + lab)
        canvas.paste(img, (x, y))
        d.text((x + 2, y + px + 3), f"seed {s}   {k} islands   land {lf:.0%}", fill=tuple(int(c * 255) for c in INK), font=f)
    out.mkdir(parents=True, exist_ok=True)
    canvas.save(out / "sheet.png")
    print(f"{len(found)} worlds in {time.time() - t0:.1f}s -> {out / 'sheet.png'}")


def coast_steepness(h: np.ndarray, span: int = 3, passes: int = 30) -> np.ndarray:
    """How steeply the land meets the sea (height per map unit), per cell,
    averaged along the coast over several cells (a normalized blur of the
    slope over the cells either side of the shoreline). The viewer's coast ink
    is on where this passes a threshold, so it must change slowly along a
    coast: per pixel the slope is noisy and the ink broke into flickering bits."""
    n = h.shape[0]
    gx = np.roll(h, -span, 1) - np.roll(h, span, 1)
    gy = np.roll(h, -span, 0) - np.roll(h, span, 0)
    slope = np.hypot(gx, gy) / (2 * span / n)
    land = h >= 0
    shore = np.zeros_like(land)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            shore |= np.roll(np.roll(land, dy, 0), dx, 1) != land
    m = shore.astype(float)
    return wg._blur(slope * m, passes) / np.maximum(wg._blur(m, passes), 1e-6)


def export(seed: int, size: int = 384, canon: bool = False, river_px: int = 1024) -> Path:
    """Write data/world/<seed>/ for the viewer (godot_viewer/world_map.gd):

    fields.bin  n x n x 4 float32 (little-endian, row-major, y down): height,
                moisture, temperature, coast distance (map units, both ways)
    extra.bin   n x n x 4 float32: reef crest, lagoon, lava, coast steepness
                (coast_steepness: where the coast ink is drawn)
    rivers.png  river_px square, white rivers on black
    world.json  seed, n, wind, stations [{id, x, y}], edges [{a, b, cost,
                path: filleted octilinear [[x, y], ...] from a to b}], lines
                [{name, colour, stations}], volcanoes [{x, y, age, active}],
                props (sumo/worldprops.py: trees, houses, torii, boats, whales),
                labels (sumo/worldlabels.py: island and sea names, curved paths)
    and data/world/canon.json {"seed": S} with --canon (or if there is none).
    """
    stables = load_stables()
    w, sites, net = world_with_net(seed, size, stables)
    out = ROOT / "data" / "world" / str(seed)
    out.mkdir(parents=True, exist_ok=True)
    cd = wg._blur(wg.coast_distance(w.height > 0), 3)
    a = np.stack([w.height, w.moisture, w.temperature, cd], -1).astype("<f4")
    b = np.stack([w.reef, wg._blur(w.lagoon.astype(float), 2), w.lava, coast_steepness(w.height)], -1).astype("<f4")
    (out / "fields.bin").write_bytes(a.tobytes())
    (out / "extra.bin").write_bytes(b.tobytes())
    ss = 2
    riv = Image.new("L", (river_px * ss, river_px * ss), 0)
    dr = ImageDraw.Draw(riv)
    S = river_px * ss
    n = w.n
    for path in w.rivers:
        pts = _chaikin(path)
        for p, q in zip(pts[:-1], pts[1:]):
            wdt = max(ss, int(round(math.sqrt(p[2] / (n * n)) * S * 0.05)))
            dr.line([(p[0] * S, p[1] * S), (q[0] * S, q[1] * S)], fill=255, width=wdt, joint="curve")
    riv.resize((river_px, river_px), Image.LANCZOS).save(out / "rivers.png")
    r6 = lambda v: round(float(v), 5)
    data = {
        "seed": seed, "n": n, "wind": r6(w.wind),
        "stations": [{"id": sid, "x": r6(x), "y": r6(y)} for sid, (x, y) in zip(net.stations, net.points)],
        "edges": [{"a": i, "b": j, "cost": r6(net.edge_cost[(i, j)]),
                   "path": [[r6(x), r6(y)] for x, y in _round_corners(net.schematic[(i, j)])]}
                  for (i, j) in net.edges],
        "lines": net.lines,
        "volcanoes": [{"x": r6(v.x), "y": r6(v.y), "age": r6(v.age), "active": bool(v.age < 0.3 and v.island >= 0)}
                      for v in w.volcanoes],
        "main_islands": w.main_islands,
        "props": wp.scatter(w, net),
        "labels": wl.place_labels(w, net),
    }
    (out / "world.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
    cp = ROOT / "data" / "world" / "canon.json"
    if canon or not cp.exists():
        cp.write_text(json.dumps({"seed": seed}) + "\n", encoding="utf-8")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sheet", type=int, help="contact sheet of this many passing seeds")
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--all", action="store_true", help="sheet: keep seeds that fail the filters too")
    ap.add_argument("--seed", type=int, help="render one seed large")
    ap.add_argument("--size", type=int, default=None, help="grid cells per side (256 sheet, 384 single)")
    ap.add_argument("--px", type=int, default=None, help="render size (300 sheet, 1024 single)")
    ap.add_argument("--host", default=None, help="single: trace every visitor's ride to this stable")
    ap.add_argument("--export", type=int, default=None, help="write data/world/<seed>/ for the viewer")
    ap.add_argument("--canon", action="store_true", help="export: make this seed data/world/canon.json")
    ap.add_argument("--out", type=Path, default=ROOT / "runs" / "world")
    a = ap.parse_args()
    if a.export is not None:
        p = export(a.export, a.size or 384, a.canon)
        print(f"seed {a.export} -> {p}" + ("  (canon)" if a.canon else ""))
    elif a.sheet:
        sheet(a.sheet, a.start, a.size or 256, a.px or 300, a.all, a.out)
    elif a.seed is not None:
        t0 = time.time()
        stables = load_stables()
        w, sites, net = world_with_net(a.seed, a.size or 384, stables)
        t1 = time.time()
        img = overlay(render(w, a.px or 1024), w, net, stables, a.host)
        a.out.mkdir(parents=True, exist_ok=True)
        p = a.out / (f"seed_{a.seed}_{a.host}.png" if a.host else f"seed_{a.seed}.png")
        img.save(p)
        for sid, (x, y) in sites.items():
            cy, cx = min(w.n - 1, int(y * w.n)), min(w.n - 1, int(x * w.n))
            print(f"  {sid:16s} island {w.islands[cy, cx]:2d}  {wg.BIOME_NAMES[w.biome[cy, cx]]:9s} "
                  f"height {w.height[cy, cx]:.2f}")
        for ln in net.lines:
            print(f"  {ln['name']:7s} line: " + " - ".join(net.stations[i] for i in ln["stations"]))
        print(f"seed {a.seed}: {w.main_islands} main islands, land {w.land_fraction:.2f}, "
              f"{len(w.rivers)} rivers  (gen {t1 - t0:.1f}s, render {time.time() - t1:.1f}s) -> {p}")
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
