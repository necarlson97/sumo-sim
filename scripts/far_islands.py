"""The islands a venue sees on its horizon, from the seeded world map.

A stable's station (data/world/<seed>/world.json) sits on the map; a venue at sea
(Tide Hall, `oceaneers`) floats `--offshore` map units off it, out into the most
open water. From there this casts a ray every column round the compass over the
height field (fields.bin, channel 0, sea level 0), with the earth's curvature,
and paints each column front to back (a voxel-space horizon scan): every pixel
of land keeps how far it is and whether its slope faces the sun (a hard toon
split). The result is a panorama band that `godot_viewer/venues/parts/far_islands.gd`
wraps on a ring far out round the venue.

Map axes as world_map.gd's: x east, y south (down the image), so the map's north
is the viewer's -Z; azimuth is the compass bearing (0 north, 90 east).

Writes data/world/<seed>/far_islands_<stable>.png (RGBA8, `--width` columns over
the azimuths that hold land, rows elevation up; R distance 0 near .. 1 `--reach`,
G lit, B distance to the land's edge / `--aura-texels` (for the aura), A land coverage, supersampled so the viewer can cut a crisp
edge from it) and far_islands_<stable>.json (azimuth and elevation ranges, the
venue's map point, the scales).

    .venv\\Scripts\\python.exe scripts\\far_islands.py [--stable oceaneers] [--seed S]
        [--km-per-unit 300] [--height-m 5500] [--peak-power 1.35] [--offshore 0.06] [--preview]

`--summit` (Cyclone Hall, `wind_walkers`) stands the venue on the archipelago's
highest point instead, the eye at its height, with a sea of cloud at `--cloud-m`:
only land above it is drawn (the cloud hides the rest and anything behind it).
The summit's own massif (the land above the cloud joined to it, on the map's
grid) is left out: the venue builds its own summit cone, and at the map's
resolution the massif is 10-20 km across, which would ring the venue in land.
The json then also has `summit_m` (the eye's height) and `cloud_m`, which
summit_sky.gd reads so its cloud sea lies where the band's peaks meet it.

    .venv\Scripts\python.exe scripts\far_islands.py --stable wind_walkers --summit

The defaults (seed 22): Tide Hall floats ~22 km west of the Oceaneers' island, which
fills the east (bearings ~65-125) up to ~3.7 degrees, the far main island's peaks
peeking over it. Heights are exaggerated (z = height_m * h**peak_power, plus `--crag`
detail noise) so the islands read as peaked rather than as a low smooth hump.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
EARTH_M = 6_371_000.0


def load(seed: int):
    d = ROOT / "data" / "world" / str(seed)
    w = json.loads((d / "world.json").read_text(encoding="utf-8"))
    n = int(w["n"])
    f = np.frombuffer((d / "fields.bin").read_bytes(), "<f4").reshape(n, n, 4)
    return d, w, f[..., 0].astype(np.float64)


def sample(h: np.ndarray, x, y):
    """Bilinear height at map points (as world_map.gd height_at), sea off the map."""
    n = h.shape[0]
    fx = np.clip(x * n - 0.5, 0.0, n - 1.001)
    fy = np.clip(y * n - 0.5, 0.0, n - 1.001)
    ix = fx.astype(int)
    iy = fy.astype(int)
    ax = fx - ix
    ay = fy - iy
    a = h[iy, ix] * (1 - ax) + h[iy, ix + 1] * ax
    b = h[iy + 1, ix] * (1 - ax) + h[iy + 1, ix + 1] * ax
    v = a * (1 - ay) + b * ay
    off = (x < 0) | (x > 1) | (y < 0) | (y > 1)
    return np.where(off, -1.0, v)


def bearing(az_deg):
    a = np.radians(az_deg)
    return np.sin(a), -np.cos(a)          # map dx, dy (north is -y)


def venue_point(h, sx, sy, offshore):
    """Off the station into the most open water: the bearing whose sea run (past
    the station's own shore) is longest, then along it until `offshore` units
    clear of any land."""
    best, best_az = -1.0, 0.0
    steps = np.arange(1, 600) * 0.001
    for az in range(0, 360, 2):
        dx, dy = bearing(az)
        v = sample(h, sx + dx * steps, sy + dy * steps)
        sea = v <= 0
        if not sea.any():
            continue
        i0 = int(np.argmax(sea))
        land_after = np.nonzero(~sea[i0:])[0]
        run = (land_after[0] if land_after.size else sea.size - i0) * 0.001
        if run > best:
            best, best_az = run, az
    dx, dy = bearing(best_az)
    # clearance: distance to the nearest land pixel
    n = h.shape[0]
    ly, lx = np.nonzero(h > 0)
    lx = (lx + 0.5) / n
    ly = (ly + 0.5) / n
    for t in np.arange(0.0, 0.3, 0.0005):
        px, py = sx + dx * t, sy + dy * t
        if sample(h, np.array([px]), np.array([py]))[0] > 0:
            continue
        if np.min(np.hypot(lx - px, ly - py)) >= offshore:
            return px, py, best_az
    return sx + dx * offshore, sy + dy * offshore, best_az


def massif(h, vx, vy, args):
    """The map cells above the cloud joined to the venue's (4-connected), as a mask:
    above it as the crag noise could lift them, so no foothill of the massif
    pokes through on its own."""
    n = h.shape[0]
    z = args.height_m * np.clip(h, 0, None) ** args.peak_power
    up = z * (1.0 + args.crag) > args.cloud_m      # (what the crag noise could lift through the cloud goes too)
    seen = np.zeros_like(up)
    iy, ix = int(vy * n), int(vx * n)
    stack = [(iy, ix)]
    while stack:
        y, x = stack.pop()
        if y < 0 or x < 0 or y >= n or x >= n or seen[y, x] or not up[y, x]:
            continue
        seen[y, x] = True
        stack += [(y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)]
    # a cell's margin too, so the bilinear edge of the massif goes with it
    grow = seen.copy()
    grow[1:] |= seen[:-1]; grow[:-1] |= seen[1:]; grow[:, 1:] |= seen[:, :-1]; grow[:, :-1] |= seen[:, 1:]
    return grow


def scan(h, vx, vy, args, home=None):
    """Columns round the compass, rows elevation up from -below_deg to max_deg:
    (distance / reach, N.L, land) of the nearest land seen at each pixel."""
    m_per_unit = args.km_per_unit * 1000.0
    reach = args.reach_km * 1000.0
    cols = args.scan_cols
    res = args.scan_res
    e_lo = -args.below_deg
    rows = e_lo + (np.arange(int((args.max_deg - e_lo) / res)) + 0.5) * res
    az = (np.arange(cols) + 0.5) * 360.0 / cols
    d = np.geomspace(max(args.near_km * 1000.0, 50.0), reach, args.scan_steps)            # metres
    drop = d ** 2 / (2 * EARTH_M * args.refraction)
    sa, se = math.radians(args.sun_az), math.radians(args.sun_el)
    sun = (math.sin(sa) * math.cos(se), -math.cos(sa) * math.cos(se), math.sin(se))
    e = 0.5 / h.shape[0]
    hs = args.height_m * args.relief
    img = np.zeros((rows.size, cols, 3), np.float32)        # dist, lit, land
    rng = np.random.default_rng(args.noise_seed)
    crag = rng.uniform(-1, 1, (args.crag_cells, args.crag_cells))       # ridged detail the map is too coarse for
    crag2 = rng.uniform(-1, 1, (args.crag_cells * 3, args.crag_cells * 3))
    for c0 in range(0, cols, 256):
        dx, dy = bearing(az[c0:c0 + 256])
        X = vx + dx[:, None] * d[None, :] / m_per_unit
        Y = vy + dy[:, None] * d[None, :] / m_per_unit
        H = sample(h, X, Y)
        land = H > 0
        if not land.any():
            continue
        z = args.height_m * np.clip(H, 0, None) ** args.peak_power
        z *= 1.0 + args.crag * (sample(crag, X, Y) * 0.65 + sample(crag2, X, Y) * 0.35)
        if args.cloud_m is not None:
            # the cloud sea hides what's under it and anything behind it: it's
            # an opaque surface, but only the land over it is drawn; the
            # summit's own massif neither shows nor hides anything
            if home is not None:
                n = home.shape[0]
                hx = np.clip((X * n).astype(int), 0, n - 1)
                hy = np.clip((Y * n).astype(int), 0, n - 1)
                z = np.where(home[hy, hx], 0.0, z)
            land = land & (z > args.cloud_m)
            surf = np.maximum(z, args.cloud_m)
            el = np.degrees(np.arctan2(surf - drop - args.eye_m, d))
        else:
            el = np.where(land, np.degrees(np.arctan2(z - drop - args.eye_m, d)), -90.0)
        gx = (sample(h, X + e, Y) - sample(h, X - e, Y)) / (2 * e * m_per_unit)
        gy = (sample(h, X, Y + e) - sample(h, X, Y - e)) / (2 * e * m_per_unit)
        nx, ny = -gx * hs, -gy * hs                             # map x, map y; up is 1
        lit = (nx * sun[0] + ny * sun[1] + sun[2]) / np.sqrt(nx * nx + ny * ny + 1.0)
        cm = np.maximum.accumulate(el, axis=1)                  # what nearer land already hides
        for j in range(el.shape[0]):
            if not land[j].any():
                continue
            k = np.searchsorted(cm[j], rows)                    # the nearest land reaching each row
            ok = k < d.size
            ok[ok] = land[j, k[ok]]                             # (the cloud reached it first: nothing)
            kk = k[ok]
            img[ok, c0 + j, 0] = d[kk] / reach
            img[ok, c0 + j, 1] = lit[j, kk]
            img[ok, c0 + j, 2] = 1.0
    hit = np.nonzero(img[..., 2].max(1) > 0)[0]
    if hit.size == 0:
        raise SystemExit("no land in reach: raise --reach-km or --km-per-unit")
    top = float(rows[hit[-1]])
    keep = hit[-1] + 1 + 4 + args.aura_texels * args.ss       # headroom for the aura
    keep += (-keep) % args.ss
    return az, img[:keep], e_lo, res, top


def distance_to_land(cov, reach):
    """Each texel's distance (texels) to the land's edge (coverage 0.5), 0 on
    land, capped at `reach`: a brute-force distance transform over a disc."""
    land = cov >= 0.5
    best = np.full(cov.shape, float(reach))
    h, w = cov.shape
    pad = np.pad(land, reach, constant_values=False)
    for dy in range(-reach, reach + 1):
        for dx in range(-reach, reach + 1):
            r = math.hypot(dx, dy)
            if r >= reach:
                continue
            hit = pad[reach + dy:reach + dy + h, reach + dx:reach + dx + w]
            best = np.where(hit, np.minimum(best, r), best)
    # sub-texel: the edge sits where coverage crosses 0.5 (land texels next to
    # sky carry a part coverage), so pull the distance in by half a texel
    best = np.where(land, 0.0, np.maximum(best - 0.5, 0.0))
    return np.clip(best, 0.0, reach)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stable", default="oceaneers")
    ap.add_argument("--seed", type=int, default=0, help="0: data/world/canon.json's")
    ap.add_argument("--km-per-unit", type=float, default=300.0, help="map units to km")
    ap.add_argument("--height-m", type=float, default=5500.0, help="metres at height 1")
    ap.add_argument("--peak-power", type=float, default=1.35, help="z = height_m * h**power: >1 lifts the peaks over the lowland")
    ap.add_argument("--crag", type=float, default=0.3, help="detail noise on the heights, a share of each one")
    ap.add_argument("--crag-cells", type=int, default=300, help="the detail noise's grid across the map")
    ap.add_argument("--noise-seed", type=int, default=7)
    ap.add_argument("--aura-texels", type=int, default=16, help="the aura channel's reach (texels, 0.05 degrees each)")
    ap.add_argument("--max-deg", type=float, default=8.0, help="the scan's top")
    ap.add_argument("--relief", type=float, default=3.0, help="slope exaggeration for the light split")
    ap.add_argument("--offshore", type=float, default=0.06, help="map units clear of land")
    ap.add_argument("--reach-km", type=float, default=260.0)
    ap.add_argument("--eye-m", type=float, default=3.0)
    ap.add_argument("--refraction", type=float, default=1.17, help="effective earth radius factor")
    ap.add_argument("--below-deg", type=float, default=0.15)
    ap.add_argument("--sun-az", type=float, default=160.0)
    ap.add_argument("--sun-el", type=float, default=48.0)
    ap.add_argument("--lit-share", type=float, default=0.45, help="share of the land drawn lit (the toon split on N.L)")
    ap.add_argument("--scan-cols", type=int, default=28800)
    ap.add_argument("--scan-steps", type=int, default=2400)
    ap.add_argument("--scan-res", type=float, default=0.0125, help="degrees a scan row")
    ap.add_argument("--ss", type=int, default=4, help="supersampling into the png")
    ap.add_argument("--summit", action="store_true", help="the venue on the map's highest point, the eye at its height (Cyclone Hall)")
    ap.add_argument("--cloud-m", type=float, default=None, help="a cloud sea's top (m): only land above it shows (--summit: 5000)")
    ap.add_argument("--near-km", type=float, default=0.0, help="start the scan this far out")
    ap.add_argument("--preview", action="store_true", help="also a coloured preview png in runs/")
    args = ap.parse_args()

    seed = args.seed or int(json.loads((ROOT / "data/world/canon.json").read_text())["seed"])
    d, w, h = load(seed)
    st = next(s for s in w["stations"] if s["id"] == args.stable)
    if args.summit:
        # the highest point (as the scan's heights, crag and all), the eye on it
        n = h.shape[0]
        iy, ix = np.unravel_index(int(np.argmax(h)), h.shape)
        vx, vy, open_az = (ix + 0.5) / n, (iy + 0.5) / n, 0
        z0 = args.height_m * max(float(h[iy, ix]), 0.0) ** args.peak_power
        if args.cloud_m is None:
            args.cloud_m = 5000.0
        if args.below_deg == 0.15:
            args.below_deg = 4.0
        args.eye_m = z0 + args.eye_m
        home = massif(h, vx, vy, args)
    else:
        vx, vy, open_az = venue_point(h, st["x"], st["y"], args.offshore)
        home = None
    az, img, e_lo, res, top = scan(h, vx, vy, args, home)

    # crop to the azimuths with land (with a margin), keep the wrap simple
    has = img[..., 2].max(0) > 0
    cols = img.shape[1]
    idx = np.nonzero(has)[0]
    # the longest empty gap round the circle is where the crop opens
    gaps = np.diff(np.concatenate([idx, [idx[0] + cols]]))
    g = int(np.argmax(gaps))
    margin = 20 + args.aura_texels * args.ss
    start = (idx[(g + 1) % idx.size] - margin) % cols
    span = int(cols - gaps[g] + 1) + 2 * margin
    span += (-span) % args.ss
    take = (start + np.arange(span)) % cols
    band = img[:, take]
    cut = float(np.quantile(band[..., 1][band[..., 2] > 0], 1.0 - args.lit_share))
    lit = (band[..., 1] > cut).astype(float)
    ss = args.ss
    out = np.zeros((band.shape[0] // ss, span // ss, 4))
    for i in range(ss):
        for j in range(ss):
            sl = band[i::ss, j::ss][: out.shape[0], : out.shape[1]]
            ll = lit[i::ss, j::ss][: out.shape[0], : out.shape[1]]
            out[..., 0] += np.where(sl[..., 2] > 0, sl[..., 0], 0)
            out[..., 1] += ll * sl[..., 2]
            out[..., 3] += sl[..., 2]
    cov = out[..., 3] / (ss * ss)
    with np.errstate(invalid="ignore", divide="ignore"):
        dist = np.where(cov > 0, out[..., 0] / np.maximum(out[..., 3], 1e-9), 0)
        litc = np.where(cov > 0, out[..., 1] / np.maximum(out[..., 3], 1e-9), 0)
    # dilate distance / lit into empty pixels so bilinear edges don't drag in zeros
    m = cov > 0
    for arr in (dist, litc):
        a = np.where(m, arr, np.nan)
        for _ in range(3):
            pad = np.pad(a, 1, mode="edge")
            nb = np.stack([pad[:-2, 1:-1], pad[2:, 1:-1], pad[1:-1, :-2], pad[1:-1, 2:]])
            with np.errstate(all="ignore"):
                fill = np.nanmean(nb, 0)
            a = np.where(np.isnan(a), fill, a)
        arr[:] = np.nan_to_num(a)
    aura = distance_to_land(cov, args.aura_texels) / args.aura_texels
    rgba = np.stack([dist, litc, aura, cov], -1)
    rgba = np.flipud(rgba)                                       # row 0 at the top
    png = d / f"far_islands_{args.stable}.png"
    Image.fromarray(np.clip(rgba * 255 + 0.5, 0, 255).astype(np.uint8), "RGBA").save(png)
    step = 360.0 / cols
    meta = {
        "stable": args.stable, "seed": seed,
        "station": [st["x"], st["y"]], "venue": [round(vx, 5), round(vy, 5)], "open_bearing": open_az,
        "az_from": round(float(start * step), 4), "az_span": round(float(span * step), 4),
        "el_from": round(e_lo, 4), "el_span": round(float(band.shape[0] // ss * ss * res), 4),
        "el_top": round(top, 3), "aura_texels": args.aura_texels, "reach_km": args.reach_km,
        "km_per_unit": args.km_per_unit, "height_m": args.height_m, "peak_power": args.peak_power,
        "refraction": args.refraction,
    }
    if args.summit:
        meta.update({"summit_m": round(args.eye_m, 1), "cloud_m": args.cloud_m, "near_km": args.near_km})
    (d / f"far_islands_{args.stable}.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(meta))
    print("wrote", png, rgba.shape[1], "x", rgba.shape[0])
    if args.preview:
        sky = np.array([0.85, 0.88, 0.95])
        near = np.array([0.45, 0.62, 0.45])
        shade = np.array([0.35, 0.5, 0.42])
        k = rgba[..., 1:2] > 0.5
        base = np.where(k, near, shade)
        haze = np.clip(rgba[..., 0:1] * 1.4, 0, 0.9)
        col = base * (1 - haze) + sky * haze
        a = rgba[..., 3:4] > 0.5
        pic = np.where(a, col, sky)
        pass
        p = ROOT / "runs" / f"far_islands_{args.stable}_preview.png"
        Image.fromarray((pic * 255).astype(np.uint8)).save(p)
        print("preview", p)


if __name__ == "__main__":
    main()
