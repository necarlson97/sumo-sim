"""Does a venue's overall lightness match the bare dohyo's?

Renders the same camera shots of a venue and of the bare dohyo, both empty
(the replay viewer's --empty: no wrestlers, gyoji, sagari, icons or UI; the
venue keeps its crowd), and compares their OKLab lightness: the mean, and the
band the middle 90% of pixels fall in. docs/venues.md: a venue should sit at
the bare dohyo's value, its colours in a thin, light band.

    .venv\\Scripts\\python.exe scripts\\venue_value.py [--venue royal_bloods]
        [--views default,wide,low,high,far,throne] [--hue H] [--no-render]

Writes runs/venues/value/<venue>_<view>.png and bare_<view>.png, and a sheet,
runs/venues/value/<venue>_sheet.png: each view's venue | bare pair with its
numbers, plus a lightness histogram of each. Prints a table; the last line is
the venue's mean difference over all views (aim for |dL| < 0.03).
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
GODOT = os.environ.get(
    "GODOT", r"F:\Program Files (x86)\SteamLibrary\steamapps\common\Godot Engine\godot.windows.opt.tools.64.exe")
REPLAY = ROOT / "replays" / "crowd_knock_test.json"
OUT = ROOT / "runs" / "venues" / "value"

# name: viewer camera args (yaw / pitch radians, dist m, look target)
VIEWS = {
    "default": [],
    "wide": ["--dist=11", "--pitch=-0.3", "--yaw=0.6"],
    "low": ["--dist=6.5", "--pitch=0.05", "--yaw=2.3", "--look=0,1.2,0"],
    "high": ["--dist=14", "--pitch=-0.9", "--yaw=0.9"],
    "far": ["--dist=20", "--pitch=-0.35", "--yaw=-0.3"],
    "throne": ["--dist=5", "--pitch=-0.15", "--yaw=0.25", "--look=0,1.2,-6.5"],
}


def render(venue: str, view: str, path: Path, extra: list) -> subprocess.Popen:
    screen = ["--screen", "0"] if os.name == "nt" else []   # off the main monitor on Windows
    args = [GODOT, *screen, "--path", str(ROOT / "godot_viewer"), "--", f"--replay={REPLAY}", f"--venue={venue}",
            "--empty", "--at=0.5", f"--shot={path}", "--cutaway"] + VIEWS[view] + extra   # (the views were set with the walls cut away)
    return subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def oklab_l(img: Image.Image) -> np.ndarray:
    """OKLab lightness (0..1) of every pixel."""
    c = np.asarray(img.convert("RGB"), dtype=np.float64) / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    r, g, b = lin[..., 0], lin[..., 1], lin[..., 2]
    l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    return 0.2104542553 * np.cbrt(l) + 0.7936177850 * np.cbrt(m) - 0.0040720468 * np.cbrt(s)


def stats(L: np.ndarray) -> dict:
    p5, p50, p95 = np.percentile(L, [5, 50, 95])
    return {"mean": L.mean(), "p5": p5, "p50": p50, "p95": p95, "band": p95 - p5}


def histogram(L: np.ndarray, w: int, h: int, color) -> Image.Image:
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    counts, _ = np.histogram(L, bins=w // 2, range=(0, 1))
    counts = counts / max(counts.max(), 1)
    for i, c in enumerate(counts):
        d.rectangle((2 * i, h - int(c * (h - 4)), 2 * i + 1, h), fill=color)
    for x in (0.25, 0.5, 0.75):
        d.line((x * w, 0, x * w, h), fill=(200, 200, 200))
    return im


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--venue", default="royal_bloods")
    ap.add_argument("--views", default=",".join(VIEWS))
    ap.add_argument("--hue", type=float, default=None, help="try the venue in another stable's hue (HSV, 0..1)")
    ap.add_argument("--fog", default=None, help="BEGIN,END,AMOUNT: try the venue with other fog (m, m, 0..1)")
    ap.add_argument("--tag", default="", help="added to the venue's file names (keeps variants apart)")
    ap.add_argument("--no-render", action="store_true", help="measure the last renders again")
    a = ap.parse_args()
    views = [v for v in a.views.split(",") if v]
    OUT.mkdir(parents=True, exist_ok=True)
    extra = [f"--venue-hue={a.hue}"] if a.hue is not None else []
    if a.fog:
        extra.append(f"--venue-fog={a.fog}")
    name = a.venue + (f"_{a.tag}" if a.tag else "")
    if not a.no_render:
        procs = []
        for v in views:
            procs.append(render(a.venue, v, OUT / f"{name}_{v}.png", extra))
            procs.append(render("none", v, OUT / f"bare_{v}.png", []))
        for p in procs:
            p.wait()
    tw, th = 480, 270
    sheet = Image.new("RGB", (2 * tw, len(views) * (th + 60)), "white")
    d = ImageDraw.Draw(sheet)
    print(f"{'view':8} {'venue L':>8} {'bare L':>8} {'dL':>7}   {'venue p5..p95':>14} {'bare p5..p95':>14}")
    diffs = []
    for i, v in enumerate(views):
        vi, bi = Image.open(OUT / f"{name}_{v}.png"), Image.open(OUT / f"bare_{v}.png")
        Lv, Lb = oklab_l(vi), oklab_l(bi)
        sv, sb = stats(Lv), stats(Lb)
        dl = sv["mean"] - sb["mean"]
        diffs.append(dl)
        print(f"{v:8} {sv['mean']:8.3f} {sb['mean']:8.3f} {dl:+7.3f}   {sv['p5']:6.3f}..{sv['p95']:.3f}  {sb['p5']:6.3f}..{sb['p95']:.3f}")
        y = i * (th + 60)
        sheet.paste(vi.resize((tw, th)), (0, y))
        sheet.paste(bi.resize((tw, th)), (tw, y))
        sheet.paste(histogram(Lv, tw, 36, (120, 70, 160)), (0, y + th + 2))
        sheet.paste(histogram(Lb, tw, 36, (90, 90, 90)), (tw, y + th + 2))
        d.text((4, y + th + 42), f"{v}: venue L {sv['mean']:.3f} (p5 {sv['p5']:.2f}, p95 {sv['p95']:.2f})   dL {dl:+.3f}", fill="black")
        d.text((tw + 4, y + th + 42), f"bare L {sb['mean']:.3f} (p5 {sb['p5']:.2f}, p95 {sb['p95']:.2f})", fill="black")
    sheet.save(OUT / f"{name}_sheet.png")
    print(f"mean dL {np.mean(diffs):+.3f}  (worst {max(diffs, key=abs):+.3f})  sheet: {OUT / (name + '_sheet.png')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
