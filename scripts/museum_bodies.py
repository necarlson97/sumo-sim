"""Export every roster wrestler's body, standing in the neutral pose, for the
kimarite museum (godot_viewer/kimarite_museum.gd).

    python scripts/museum_bodies.py            # -> data/museum_bodies.json
    python scripts/museum_bodies.py --out F    # -> F (beside, under a new body's switches)

Each entry is that wrestler alone in the replay format the viewer already reads
(sumo/replay.py): "bodies", "geoms" and one frame "p" / "q", with prefix "a_",
plus the face the viewer draws. The museum pairs any two of them up and poses
them itself, so this only needs re-running when the roster or the body model
changes.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

import mujoco
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sumo import roster  # noqa: E402
from sumo.env import SumoEnv  # noqa: E402
from sumo.replay import export_replay  # noqa: E402

OUT = os.path.join(os.path.dirname(__file__), "..", "data", "museum_bodies.json")
if "--out" in sys.argv:          # write beside (a body change: docs/body_change_checklist.md)
    OUT = sys.argv[sys.argv.index("--out") + 1]


def one(athlete) -> dict:
    env = SumoEnv("stand", athletes=[athlete])
    m, d = env.model, env.data
    mujoco.mj_resetData(m, d)
    mujoco.mj_forward(m, d)
    frame = np.concatenate([[0.0], d.xpos[1:].ravel(), d.xquat[1:].ravel()])
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "x.json")
        export_replay(env, [frame], path)
        with open(path) as fh:
            data = json.load(fh)
    env.close()
    # keep the wrestler's own bodies only (the stage may add a box or targets)
    keep = [i for i, b in enumerate(data["bodies"]) if b.startswith("a_")]
    remap = {old: new for new, old in enumerate(keep)}
    f0 = data["frames"][0]
    face = athlete.face
    return {
        "bodies": [data["bodies"][i] for i in keep],
        "geoms": [{**g, "body": remap[g["body"]]} for g in data["geoms"] if g["body"] in remap],
        "p": [f0["p"][i] for i in keep], "q": [f0["q"][i] for i in keep],
        "face": {"name": athlete.name, "eyes": face[0] if face else None, "mouth": face[1] if face else None},
    }


def main():
    tags, stables = roster.load_tags(), roster.load_stables()
    out = {}
    for wid, w in sorted(roster.load_wrestlers().items()):
        e = one(roster.athlete(w, tags, stables))
        e["face"]["shikona"] = w.get("shikona", wid)
        out[wid] = e
        print(wid)
    with open(OUT, "w") as fh:
        json.dump({"wrestlers": out}, fh, separators=(",", ":"))
    print(f"wrote {len(out)} wrestlers to {os.path.normpath(OUT)}")


if __name__ == "__main__":
    main()
