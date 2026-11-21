"""Give replays written before the measurements (sumo/measure.py) their head line,
or just print what a replay's measurements say.

    .venv\\Scripts\\python.exe scripts\\measure_replays.py DIR_OR_FILE... [--show] [--force]

Rewrites each replay without a head line in place (the same JSON, the
measurements now on the first line; an old replay has no "limit" / "head"
signals, so conditions on those can't be derived for it). --force re-measures
ones that have one; --show prints a summary instead of writing.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sumo import measure  # noqa: E402


def files(args):
    for a in args:
        if os.path.isdir(a):
            yield from sorted(glob.glob(os.path.join(a, "**", "*.json"), recursive=True))
        else:
            yield from sorted(glob.glob(a))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    done = 0
    for path in files(a.paths):
        has = measure.read_head(path) is not None
        if a.show:
            m = measure.pull(path)
            print(os.path.basename(path), m["t_end"], "s",
                  {w["prefix"]: {k: len(v) for k, v in w.items() if isinstance(v, list)} for w in m["wrestlers"]})
            continue
        if has and not a.force:
            continue
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        if "frames" not in data:
            continue          # not a replay (status files, ...)
        data.pop("head", None)
        tmp = path + ".tmp"
        measure.write_with_head(data, tmp)
        os.replace(tmp, path)
        done += 1
    if not a.show:
        print(f"measured {done} replays")


if __name__ == "__main__":
    main()
