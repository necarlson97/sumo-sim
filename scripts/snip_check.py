"""Render a viewer snip again and compare it with what the window showed.

A snip (F8 in the replay viewer, godot_viewer/snip.gd) is a folder in runs/snips/
with region.png (the region as shown), snip.json (replay, clock, camera, look)
and cmd.txt. This renders the same region with `--snip=` into shot.png beside them
and diffs the two: mean absolute difference, the share of pixels off by more than
--tol (any channel, 0-255), and compare.png (shown | rendered | difference x4).

    .venv\\Scripts\\python.exe scripts\\snip_check.py [SNIP_DIR] [--tol 24] [VIEWER FLAGS...]

SNIP_DIR defaults to the newest snip. Any other flag (e.g. --outlines=screen) goes
to the viewer for the render: a variant to compare against the snip, saved as
shot_variant.png / compare_variant.png, the difference showing what it changes.
--no-render compares an existing shot.png. Exits 1 when the sizes differ or more
than --max-share of the pixels are off (default 1%).

Godot is launched directly (not through Git Bash, where it hangs: CLAUDE.md), on
--screen 0, with a deadline.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
GODOT = r"F:\Program Files (x86)\SteamLibrary\steamapps\common\Godot Engine\godot.windows.opt.tools.64.exe"


def newest_snip() -> Path:
    snips = sorted(p for p in (ROOT / "runs" / "snips").glob("*") if (p / "snip.json").exists())
    if not snips:
        sys.exit("no snips in runs/snips (F8 in the replay viewer makes one)")
    return snips[-1]


def render(snip: Path, extra: list, godot: str, timeout: float, out_name: str) -> Path:
    state = json.loads((snip / "snip.json").read_text(encoding="utf-8"))
    out = snip / out_name
    if out.exists():
        out.unlink()
    cmd = [godot, "--screen", "0", "--path", str(ROOT / "godot_viewer"), "--",
           f"--snip={snip / 'snip.json'}", f"--shot={out}"] + list(state.get("args", [])) + extra
    log = snip / (Path(out_name).stem + "_log.txt")
    with open(log, "w", encoding="utf-8") as f:
        try:
            subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, timeout=timeout)
        except subprocess.TimeoutExpired:
            sys.exit(f"render timed out after {timeout:.0f} s (log: {log})")
    if not out.exists():
        sys.exit(f"no {out_name} written (log: {log})")
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        if "WARNING" in line or "ERROR" in line:
            print("  godot:", line.strip())
    return out


def compare(shown: Path, rendered: Path, tol: int, out: Path) -> tuple:
    a = np.asarray(Image.open(shown).convert("RGB"), dtype=np.int16)
    b = np.asarray(Image.open(rendered).convert("RGB"), dtype=np.int16)
    if a.shape != b.shape:
        return None, None, f"sizes differ: shown {a.shape[1]}x{a.shape[0]}, rendered {b.shape[1]}x{b.shape[0]}"
    d = np.abs(a - b)
    mean = float(d.mean())
    share = float((d.max(axis=2) > tol).mean())
    diff = np.clip(d * 4, 0, 255).astype(np.uint8)
    h, w = a.shape[:2]
    sheet = Image.new("RGB", (w * 3 + 20, h), "white")
    sheet.paste(Image.fromarray(a.astype(np.uint8)), (0, 0))
    sheet.paste(Image.fromarray(b.astype(np.uint8)), (w + 10, 0))
    sheet.paste(Image.fromarray(diff), (2 * w + 20, 0))
    sheet.save(out)
    return mean, share, ""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("snip", nargs="?", help="a runs/snips/<stamp> folder (default: the newest)")
    ap.add_argument("--tol", type=int, default=24, help="a pixel is off past this difference in any channel")
    ap.add_argument("--max-share", type=float, default=0.01, help="exit 1 past this share of pixels off")
    ap.add_argument("--no-render", action="store_true", help="compare the shot already there")
    ap.add_argument("--godot", default=GODOT)
    ap.add_argument("--timeout", type=float, default=180.0)
    args, extra = ap.parse_known_args()     # flags it doesn't know go to the viewer
    snip = Path(args.snip) if args.snip else newest_snip()
    name = "shot_variant.png" if extra else "shot.png"
    shot = snip / name if args.no_render else render(snip, extra, args.godot, args.timeout, name)
    mean, share, err = compare(snip / "region.png", shot, args.tol,
                               snip / ("compare_variant.png" if extra else "compare.png"))
    if err:
        print(f"{snip.name}: {err}")
        return 1
    ok = share <= args.max_share
    print(f"{snip.name}: mean |diff| {mean:.2f}, {100 * share:.2f}% of pixels off by > {args.tol}"
          f"  ->  {'match' if ok else 'DIFFERENT'}  ({snip / ('compare_variant.png' if extra else 'compare.png')})")
    return 0 if ok or extra else 1


if __name__ == "__main__":
    sys.exit(main())
