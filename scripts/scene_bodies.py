"""Bodies for posed scenes that aren't roster wrestlers (the stare-down, ...).

    python scripts/scene_bodies.py            # -> data/scene_bodies.json

Each entry is museum_bodies.py's (the wrestler alone, standing, in the replay
format) plus "scene": true, built under the new-body switches (flesh-density girth,
long arms, dropped shoulders) unless the environment already sets them. The pose
library (pose_library.gd) lists them beside the roster, and a poses.gd pose named
"scene_<id>" is that body's (picking the pose there shows it on its body).
"""
from __future__ import annotations

import json
import os
import sys

for var in ("SUMO_DENSITY_GIRTH", "SUMO_LONG_ARMS", "SUMO_SHOULDER_DROP"):
    os.environ.setdefault(var, "1")

HERE = os.path.dirname(__file__)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import museum_bodies  # noqa: E402
from sumo import roster  # noqa: E402

OUT = os.path.join(HERE, "..", "data", "scene_bodies.json")

# id: height cm, weight kg, skin rgb, (eyes, mouth), display name
BODIES = {
    # after the shikiri stare-down photo: 1.81 m 287 kg crouched over his knees,
    # 1.86 m 127 kg arched forward with his fists down (stare_down.tscn)
    "stare_heavy": (181, 287, [0.42, 0.29, 0.21], ("half_lidded", "flat frown"), "Stare (heavy)"),
    "stare_lean": (186, 127, [0.52, 0.37, 0.28], ("squint", "flat"), "Stare (lean)"),
}


def main():
    tags = roster.load_tags()
    out = {}
    for wid, (h, w, skin, face, name) in BODIES.items():
        e = museum_bodies.one(roster.make_athlete(wid, h, w, [], tags, skin, None, face))
        e["face"]["shikona"] = name
        e["scene"] = True
        out[wid] = e
        print(wid, h, "cm", w, "kg")
    with open(OUT, "w") as fh:
        json.dump({"wrestlers": out}, fh, separators=(",", ":"))
    print(f"wrote {len(out)} bodies to {os.path.normpath(OUT)}")


if __name__ == "__main__":
    main()
