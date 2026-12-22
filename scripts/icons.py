"""The icons from Google Drawings: the Drive folder sumo-sim/icons (subfolders strategies, stables) rendered into
assets/icons/, assets/icons/strategy/ and assets/stables/, and sumo-sim/body hair into assets/body_hair/ (the
styles; its "single hair" is assets/icons/single hair.png), one PNG per drawing at the drawing's page size (720 or
1080 px), in the drawing's own colours (#b7b7b7 the tinted body, white / #999999 outlines, ...).

Rendering is resvg (pip resvg-py) on Drive's own SVG export, with one rule laid over it, the corporate-Memphis
look: every stroked line has round ends (Drawings exports them flat, so a line's end needed a circle placed on it by
hand; those circles are now redundant, and --circles lists them). Joins are already round, and corners are the
drawing's own (Drawings' rounding tools). Reference prints embedded in a drawing (<image>, hidden in the export) are
left out. Otherwise a render matches Drive's PNG export, which is what the icons were before this script, to the
edges' anti-aliasing (mean alpha within 1/255).

    .venv\\Scripts\\python.exe scripts\\icons.py --pull            # fetch the changed drawings, render them
    .venv\\Scripts\\python.exe scripts\\icons.py --pull --all      # fetch every drawing again
    .venv\\Scripts\\python.exe scripts\\icons.py [NAME ...]        # render (all, or names / folder prefixes) from runs/icons/src
    .venv\\Scripts\\python.exe scripts\\icons.py --check           # what the round ends change: runs/icons/compare.png
    .venv\\Scripts\\python.exe scripts\\icons.py --circles         # the hand-placed end circles the round ends made redundant
    .venv\\Scripts\\python.exe scripts\\icons.py --watch [--every 20]   # pull and render as drawings change on Drive

NAME is the drawing's path in the folder ("whoosh", "stables/volcanics", "strategies/", "body hair/"). A drawing new
on Drive is rendered to its folder's assets directory under its own name (spaces kept: the viewer looks icons up by
it); AS writes a few under other names, SKIP lists the drawings that aren't icons (sheets, scratch). The pull runs in .venv-voice (the Drive client,
scripts/drive_drawings.py); it keeps runs/icons/src/<name>.svg, Drive's own <name>.png beside it (what --check
compares against) and manifest.json (each drawing's modifiedTime, so --pull fetches only what changed).
"""
from __future__ import annotations

import argparse
import glob
import io
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "runs", "icons", "src")
MANIFEST = os.path.join(SRC, "manifest.json")
DRIVE_FOLDERS = {"icons": "", "body hair": "body hair/"}   # Drive folder under sumo-sim -> its drawings' path prefix
OUT = {"": "assets/icons", "strategies": "assets/icons/strategy", "stables": "assets/stables",   # folder -> assets
       "body hair": "assets/body_hair"}
AS = {                            # drawings written under another name
    "strategies/sprint": "assets/icons/sprint.png",
    "body hair/single hair": "assets/icons/single hair.png",
    **{f"body hair/body hair {s}": f"assets/body_hair/{s}.png" for s in ("curly", "straight", "stubble", "wavy")},
}
SKIP = {
    "sumo icons",                 # a sheet of drafts
    "strategies/little guys",     # a sheet of the strategy figures
    "strategies/meditate",        # meditate-1 .. -4 are the ones used
}


def out_path(rel: str) -> str | None:
    if rel in SKIP:
        return None
    if rel in AS:
        return os.path.join(ROOT, AS[rel])
    sub, name = os.path.split(rel)
    return os.path.join(ROOT, OUT[sub], name + ".png") if sub in OUT else None


def sources() -> list[str]:
    """Every pulled drawing, as its path in the folder."""
    fs = glob.glob(os.path.join(SRC, "**", "*.svg"), recursive=True)
    return sorted(os.path.relpath(f, SRC)[:-4].replace("\\", "/") for f in fs)


def pick(names: list[str]) -> list[str]:
    allr = [r for r in sources() if out_path(r)]
    if not names:
        return allr
    got = [r for r in allr if any(r == n or (n.endswith("/") and r.startswith(n)) for n in names)]
    missing = [n for n in names if not any(r == n or (n.endswith("/") and r.startswith(n)) for r in allr)]
    if missing:
        sys.exit(f"not pulled (or in SKIP): {', '.join(missing)}; pulled: {', '.join(allr)}")
    return got


# ------------------------------------------------------------------ pull

def pull(every: bool = False, only: str = "") -> list[str]:
    """Fetch the drawings changed since the last pull (all with `every`), whose path starts with `only`. Returns them."""
    os.makedirs(SRC, exist_ok=True)
    code = f"""
import json, os, sys; sys.path.insert(0, 'scripts')
import drive_drawings as dd
d = dd.drive()
src, man = {SRC!r}, {MANIFEST!r}
seen = json.load(open(man)) if os.path.exists(man) else {{}}
got = {{}}
for name, prefix in {DRIVE_FOLDERS!r}.items():
    got.update({{prefix + rel: g for rel, g in dd.drawings(d, dd.folder(d, name)).items()}})
for rel, g in sorted(got.items()):
    if not rel.startswith({only!r}) or (not {every!r} and seen.get(rel) == g['modifiedTime']
                                        and os.path.exists(os.path.join(src, rel + '.svg'))): continue
    os.makedirs(os.path.dirname(os.path.join(src, rel)), exist_ok=True)
    open(os.path.join(src, rel + '.svg'), 'wb').write(dd.export(d, g, 'image/svg+xml'))
    open(os.path.join(src, rel + '.png'), 'wb').write(dd.export(d, g, 'image/png'))
    seen[rel] = g['modifiedTime']
    print('PULLED\t' + rel, flush=True)
for rel in sorted(set(seen) - set(got)): print('! gone from Drive:', rel, '(its icon is kept)')
json.dump(seen, open(man, 'w'), indent=1, sort_keys=True)
"""
    py = os.path.join(ROOT, ".venv-voice", "Scripts", "python.exe")
    r = subprocess.run([py, "-c", code], cwd=ROOT, capture_output=True, text=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=False)
    sys.stdout.write("".join(ln + "\n" for ln in r.stdout.splitlines() if not ln.startswith("PULLED\t")))
    if r.returncode:
        sys.exit(r.stderr.strip() or f"pull failed ({r.returncode})")
    return [ln.split("\t")[1] for ln in r.stdout.splitlines() if ln.startswith("PULLED\t")]


# ------------------------------------------------------------------ render

def prepared(rel: str) -> str:
    """The drawing's SVG with the house rules: round ends on every stroke, no reference prints."""
    svg = Path(SRC, rel + ".svg").read_text(encoding="utf-8")
    svg = re.sub(r"<image\b[^>]*?(/>|>.*?</image>)", "", svg, flags=re.DOTALL)
    return re.sub(r'stroke-linecap="\w+"', 'stroke-linecap="round"', svg)


def render(rel: str, round_ends: bool = True) -> bytes:
    import resvg_py
    svg = prepared(rel) if round_ends else Path(SRC, rel + ".svg").read_text(encoding="utf-8")
    return bytes(resvg_py.svg_to_bytes(svg_string=svg))


def alpha(png: bytes | str) -> np.ndarray:
    im = Image.open(io.BytesIO(png) if isinstance(png, bytes) else png).convert("RGBA")
    return np.asarray(im)[..., 3].astype(np.float32)


def build(rels: list[str]) -> None:
    for rel in rels:
        dest = out_path(rel)
        png = render(rel)
        old = alpha(dest) if os.path.exists(dest) else None
        new = alpha(png)
        if old is not None and old.shape == new.shape and Path(dest).read_bytes() == png:
            continue
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        Path(dest).write_bytes(png)
        what = "new" if old is None else ("resized" if old.shape != new.shape else
                                          f"{int((np.abs(old - new) > 64).sum())} px changed")
        print(f"  {rel:30s} -> {os.path.relpath(dest, ROOT)}  ({new.shape[1]} px, {what})")


# ------------------------------------------------------------------ check

def check(rels: list[str], min_px: int = 200) -> None:
    """Per drawing, the pixels the round ends change against Drive's own export; a sheet of those that change."""
    rows = []
    for rel in rels:
        ref_path = os.path.join(SRC, rel + ".png")
        if not os.path.exists(ref_path):
            continue
        ref = alpha(ref_path)
        new_png = render(rel)
        new = alpha(new_png)
        if new.shape != ref.shape:
            print(f"  {rel:30s} size {new.shape} vs Drive's {ref.shape}")
            continue
        plain = alpha(render(rel, round_ends=False))
        print(f"  {rel:30s} as drawn vs Drive's export: mean alpha off {np.abs(plain - ref).mean():4.2f} (edges)   "
              f"round ends change {int((np.abs(new - plain) > 64).sum()):5d} px")
        if (np.abs(new - plain) > 64).sum() >= min_px:
            rows.append((rel, ref_path, new_png, new - ref))
    if not rows:
        print("no drawing changes by more than", min_px, "px")
        return
    S, pad = 300, 22
    sheet = Image.new("RGB", (3 * S, len(rows) * (S + pad)), (58, 66, 86))
    dr = ImageDraw.Draw(sheet)
    for i, (rel, ref_path, new_png, diff) in enumerate(rows):
        y = i * (S + pad)
        for j, im in enumerate([Image.open(ref_path), Image.open(io.BytesIO(new_png))]):
            im = im.convert("RGBA").resize((S, S), Image.LANCZOS)
            sheet.paste(im, (j * S, y + pad), im)
        rgb = np.zeros(diff.shape + (3,), np.uint8)
        rgb[diff > 0] = (120, 230, 160)        # added by the round ends: mint
        rgb[diff < 0] = (240, 110, 100)        # taken away: coral
        m = Image.fromarray(rgb).resize((S, S), Image.LANCZOS)
        sheet.paste(m, (2 * S, y + pad), Image.fromarray((np.abs(diff) > 32).astype(np.uint8) * 255).resize((S, S)))
        dr.text((4, y + 4), f"{rel}: Drive's export | rendered | added (mint) / removed (coral)", fill=(255, 255, 255))
    out = os.path.join(ROOT, "runs", "icons", "compare.png")
    sheet.save(out)
    print(f"{len(rows)} changed, sheet: {out}")


# ------------------------------------------------------------------ redundant end circles

def _subpaths(d: str) -> list[list[tuple[float, float]]]:
    """An SVG path's subpaths as polylines (Drawings writes m / l / c / z)."""
    toks = re.findall(r"[a-zA-Z]|-?\d*\.?\d+(?:[eE][-+]?\d+)?", d)
    i, cur, start, cmd, subs = 0, (0.0, 0.0), (0.0, 0.0), "", []
    while i < len(toks):
        if toks[i].isalpha():
            cmd = toks[i]
            i += 1
            if cmd in "zZ":
                subs[-1].append(start)
                cur = start
                continue
        ox, oy = cur if cmd.islower() else (0.0, 0.0)
        c = cmd.lower()
        n = {"m": 2, "l": 2, "c": 6}[c]
        a = [float(t) for t in toks[i:i + n]]
        i += n
        cur = (ox + a[-2], oy + a[-1])
        if c == "m":
            start = cur
            subs.append([cur])
            cmd = "l" if cmd == "m" else "L"
        else:
            subs[-1].append(cur)
    return subs


def circles(rels: list[str]) -> None:
    """Filled circles on the page sitting on a stroked line's open end, no wider than the line: the hand-made round
    ends."""
    total = 0
    for rel in rels:
        svg = Path(SRC, rel + ".svg").read_text(encoding="utf-8")
        ends, discs = [], []
        vb = [float(x) for x in re.search(r'viewBox="([^"]+)"', svg).group(1).split()]
        for tag in re.findall(r"<path\b[^>]*>", svg):
            d = re.search(r' d="([^"]+)"', tag)
            if not d:
                continue
            w = re.search(r'stroke-width="([\d.]+)"', tag)
            if 'stroke="#' in tag and w and "z" not in d.group(1).lower():
                for sp in _subpaths(d.group(1)):
                    ends += [(sp[0], float(w.group(1)) / 2), (sp[-1], float(w.group(1)) / 2)]
            elif re.search(r'fill="#[0-9a-f]+"(?! fill-opacity="0)', tag) and re.fullmatch(
                    r"[mM]c{4}z", "".join(re.findall("[a-zA-Z]", d.group(1)))):
                p = np.array(_subpaths(d.group(1))[0])
                (x0, y0), (x1, y1) = p.min(0), p.max(0)
                if abs((x1 - x0) - (y1 - y0)) < 0.1 * (x1 - x0):
                    discs.append((((x0 + x1) / 2, (y0 + y1) / 2), (x1 - x0) / 2))
        hits = [(c, r) for c, r in discs if vb[0] <= c[0] <= vb[0] + vb[2] and vb[1] <= c[1] <= vb[1] + vb[3]
                and any(math.dist(c, e) < 0.35 * h and r < 1.15 * h for e, h in ends)]
        if hits:
            total += len(hits)
            print(f"  {rel:30s} {len(hits)} end circle(s): " + ", ".join(f"({c[0]:.0f}, {c[1]:.0f}) r {r:.0f}"
                                                                        for c, r in hits))
    print(total, "redundant end circles" + ("; safe to delete in Drive" if total else ""))


# ------------------------------------------------------------------ main

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("names", nargs="*", help="drawings to render (path in the folder; 'strategies/' for a folder)")
    ap.add_argument("--pull", action="store_true", help="fetch the drawings changed on Drive first, render those")
    ap.add_argument("--all", action="store_true", help="--pull: fetch every drawing, render every icon")
    ap.add_argument("--check", action="store_true", help="compare against Drive's exports: runs/icons/compare.png")
    ap.add_argument("--circles", action="store_true", help="list the hand-placed end circles now redundant")
    ap.add_argument("--watch", action="store_true", help="pull and render as drawings change (Ctrl+C stops)")
    ap.add_argument("--every", type=float, default=20, help="--watch: seconds between looks at Drive")
    args = ap.parse_args()
    if args.watch:
        print("watching sumo-sim/icons on Drive; Ctrl+C stops")
        while True:
            got = [r for r in pull() if out_path(r)]
            if got:
                print(time.strftime("%H:%M:%S"), "changed:", ", ".join(got))
                build(got)
            time.sleep(args.every)
    if args.pull:
        got = pull(every=args.all)
        print(f"pulled {len(got)} drawing(s)")
        rels = pick(args.names) if (args.all or args.names) else [r for r in got if out_path(r)]
    else:
        rels = pick(args.names)
    if args.check:
        check(rels)
    elif args.circles:
        circles(rels)
    else:
        build(rels)


if __name__ == "__main__":
    main()
