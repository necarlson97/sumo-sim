"""Write data/stars.json and data/stars_index.png: the real night sky's stars for the
venues' skies.

The source is d3-celestial's stars.6.json (the HYG database's stars to magnitude 6,
J2000; BSD licence, HYG CC BY-SA), downloaded once into runs/stars/ unless `--src`
points at a copy. Out: {"source", "mag_limit", "stars": [[ra_deg, dec_deg, mag, bv],
...]}, brightest first. The index is an octahedral map of the equatorial sphere (z the
north celestial pole, x toward ra 0, y ra 90; `N` texels across): each texel names the
two brightest stars within reach (`reach()`) of any part of it (RGBA8: (R*256+G) - 1 and
(B*256+A) - 1, -1 none), so the shader reads one texel, not a neighbourhood, and the
map's folds can't cut a star. godot_viewer/venues/sky_catalogue.gd loads both for
sky_stars.gdshaderinc; the venue's sun time / date / latitude turn the sky (venue.gd
`sky_frame()`).

    .venv\\Scripts\\python.exe scripts\\star_catalogue.py [--mag 6.0] [--src PATH]
"""

import argparse
import json
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
N = 512             # index texels across (~0.4 deg)
# how far round a star its texels go (disc + bloom): REACH_K of its radius as night_sky.gd
# draws it by default (star_mags, real_size), never under REACH_MIN (a sub-pixel star is
# drawn a pixel wide); a much bigger real_size wants these raised (glows cut off)
STAR_MAGS = (5.5, -1.0, 1.3)
REAL_SIZE = (0.0008, 0.0048)
REACH_K = 3.5
REACH_MIN = 0.006
URL = "https://raw.githubusercontent.com/ofrohn/d3-celestial/master/data/stars.6.json"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mag", type=float, default=6.0, help="faintest magnitude kept")
    ap.add_argument("--src", type=Path, help="a local stars.6.json (else downloaded)")
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "stars.json")
    a = ap.parse_args()

    src = a.src
    if src is None:
        src = ROOT / "runs" / "stars" / "stars.6.json"
        if not src.exists():
            src.parent.mkdir(parents=True, exist_ok=True)
            print(f"downloading {URL}")
            urllib.request.urlretrieve(URL, src)
    feats = json.loads(src.read_text())["features"]

    stars = []
    for f in feats:
        p = f["properties"]
        mag = float(p["mag"])
        if mag > a.mag:
            continue
        try:
            bv = float(p.get("bv", "0.6"))
        except (TypeError, ValueError):
            bv = 0.6
        ra, dec = f["geometry"]["coordinates"]
        stars.append([round(float(ra) % 360.0, 4), round(float(dec), 4), round(mag, 2), round(bv, 2)])
    stars.sort(key=lambda s: s[2])

    out = {
        "source": "d3-celestial stars.6.json (HYG database, J2000): ra/dec degrees, V magnitude, B-V",
        "mag_limit": a.mag,
        "stars": stars,
    }
    a.out.write_text(json.dumps(out, separators=(",", ":")))
    print(f"{len(stars)} stars to magnitude {a.mag} -> {a.out}")
    index(stars, a.out.with_name("stars_index.png"))


def oct_decode(p: np.ndarray) -> np.ndarray:
    """Octahedral map coords (-1..1, shape (..., 2)) to unit directions."""
    x, y = p[..., 0], p[..., 1]
    z = 1.0 - np.abs(x) - np.abs(y)
    fx = np.where(z < 0, (1.0 - np.abs(y)) * np.where(x >= 0, 1.0, -1.0), x)
    fy = np.where(z < 0, (1.0 - np.abs(x)) * np.where(y >= 0, 1.0, -1.0), y)
    v = np.stack([fx, fy, z], -1)
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


def reach(mag: np.ndarray) -> np.ndarray:
    lo, hi, pw = STAR_MAGS
    b = np.clip((lo - mag) / (lo - hi), 0, 1) ** pw
    return np.maximum(REACH_MIN, REACH_K * (REAL_SIZE[0] + (REAL_SIZE[1] - REAL_SIZE[0]) * b))


def index(stars: list, out: Path) -> None:
    ra = np.radians([s[0] for s in stars])
    dec = np.radians([s[1] for s in stars])
    S = np.stack([np.cos(dec) * np.cos(ra), np.cos(dec) * np.sin(ra), np.sin(dec)], -1)
    g = (np.arange(N) + 0.5) / N * 2.0 - 1.0
    P = np.stack(np.meshgrid(g, g, indexing="xy"), -1)          # [v, u] -> (x, y)
    C = oct_decode(P)
    h = 1.0 / N
    rad = np.zeros((N, N))
    for dx in (-h, h):                       # the texel's reach: its centre to its farthest corner
        for dy in (-h, h):
            K = oct_decode(np.clip(P + [dx, dy], -1, 1))
            rad = np.maximum(rad, np.arccos(np.clip((C * K).sum(-1), -1, 1)))
    reach_s = reach(np.array([s[2] for s in stars]))
    rad = rad.reshape(-1)
    cos_lim = np.cos(reach_s.max() + rad)
    C = C.reshape(-1, 3)
    texels, owners = [], []
    for i in range(0, N * N, 8192):
        dots = C[i:i + 8192] @ S.T
        t, s = np.nonzero(dots > cos_lim[i:i + 8192, None])
        keep = np.arccos(np.clip(dots[t, s], -1, 1)) < reach_s[s] + rad[t + i]
        t, s = t[keep], s[keep]
        texels.append(t + i)
        owners.append(s)
    texels = np.concatenate(texels)
    owners = np.concatenate(owners)
    order = np.argsort(owners, kind="stable")
    texels, owners = texels[order], owners[order]
    starts = np.searchsorted(owners, np.arange(len(stars) + 1))
    # brightest first; a star whose texels already hold two brighter ones is left out
    # everywhere (a faint third within ~1 deg), not drawn cut off where it doesn't fit
    first = np.full(N * N, -1)
    second = np.full(N * N, -1)
    dropped = 0
    shown_dropped = 0
    for si in range(len(stars)):
        ts = texels[starts[si]:starts[si + 1]]
        if (second[ts] >= 0).any():
            dropped += 1
            shown_dropped += stars[si][2] <= 5.5
            continue
        free = first[ts] < 0
        first[ts[free]] = si
        second[ts[~free]] = si
    print(f"{dropped} faint stars left out (two brighter ones within reach), {shown_dropped} of them to magnitude 5.5")
    a, b = first + 1, second + 1
    img = np.stack([a >> 8, a & 255, b >> 8, b & 255], -1).astype(np.uint8).reshape(N, N, 4)
    Image.fromarray(img, "RGBA").save(out, optimize=True)
    print(f"index {N}x{N}: {np.count_nonzero(first >= 0)} texels hold a star, {np.count_nonzero(second >= 0)} two -> {out}")


if __name__ == "__main__":
    main()
