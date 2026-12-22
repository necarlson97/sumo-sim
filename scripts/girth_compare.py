"""Real wrestlers' photos beside our bodies at their height and weight (res://girth_compare.tscn).

    python scripts/girth_compare.py            # -> data/girth_compare.json

Each entry: the photo (assets/girth_photos/<id>.jpg, Wikimedia Commons; credits.json has artist and
licence), its landmarks (fractions of the photo: the top of the head, without the topknot; the floor,
or where it's out of frame a knee or nipple line at KNEE / NIPPLE of the height; the body's centre line),
the wrestler's height and weight at about the photo's date, and two bodies built for that size: "new",
the code's own body (sumo/baked.py's values, with the ladder's other switches) and "old", every baked
switch at its value before, each museum_bodies.py's export (standing, the replay format). The bodies are built in a child
process per variant, since the switches are read when sumo is imported.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
OUT = os.path.join(ROOT, "data", "girth_compare.json")
SWITCHES = os.path.join(ROOT, "runs", "ab_queue", "switches.json")
# landmark heights as shares of standing height: the knee's middle, and the nipple line (0.70 measured on
# this set's full-length photos: Hakuho 0.705, Asashoryu 0.709, Kakuryu 0.69; sumo chests sit lower than
# the general population's ~0.72)
KNEE, NIPPLE = 0.27, 0.70

# id: name, height cm, weight kg (about the photo's date), note, landmarks {top, floor | knee | nipple, cx}
WRESTLERS = {
    "enho": ("Enhō", 168, 99, "shortest, lightest modern makuuchi", {"top": 0.055, "nipple": 0.335, "cx": 0.48}),
    "harumafuji": ("Harumafuji", 185, 130, "May 2009; knees bent", {"top": 0.075, "floor": 0.945, "cx": 0.52}),
    "kakuryu": ("Kakuryū", 186, 135, "May 2009", {"top": 0.06, "floor": 0.975, "cx": 0.43}),
    "asashoryu": ("Asashōryū", 184, 150, "May 2009", {"top": 0.035, "floor": 0.945, "cx": 0.50}),
    "hakuho": ("Hakuhō", 192, 155, "May 2009", {"top": 0.055, "floor": 0.97, "cx": 0.50}),
    "kotoshogiku": ("Kotoshōgiku", 180, 165, "May 2009; head tilted back", {"top": 0.185, "floor": 0.955, "cx": 0.50}),
    "ura": ("Ura", 176, 145, "Jan 2022", {"top": 0.07, "knee": 0.80, "cx": 0.52}),
    "takakeisho": ("Takakeishō", 175, 165, "2017", {"top": 0.04, "floor": 0.965, "cx": 0.48}),
    "mitakeumi": ("Mitakeumi", 180, 172, "Jan 2022", {"top": 0.055, "knee": 0.80, "cx": 0.47}),
    "baruto": ("Baruto", 198, 187, "Sep 2011", {"top": 0.035, "nipple": 0.36, "cx": 0.52}),
    "ichinojo": ("Ichinojō", 192, 215, "Nov 2017; head bowed", {"top": 0.075, "nipple": 0.405, "cx": 0.48}),
    "akebono": ("Akebono", 203, 225, "1990s; tallest", {"top": 0.06, "floor": 0.955, "cx": 0.50}),
    "konishiki": ("Konishiki", 184, 285, "1990s; heaviest (body_audit's Konishiki)", {"top": 0.045, "floor": 0.925, "cx": 0.50}),
}
# Side-on photos (a fourth panel: the photo turned to face the profile, the profile over it). `back`: the rear of
# the belt across the photo, lined up with the body's (the belt capsule's radius behind the pelvis); `flip` when
# the wrestler faces right. Konishiki's walks with his head bowed and knees bent, so his head-to-floor is short of
# his height: `top` is put where it makes his belt's top 0.63 of his height over the floor, as in the front photo
# (belt top 0.37 there; here 0.40, floor 0.965), and his bent legs still make him look a little big.
SIDE = {
    "konishiki": {"photo": "girth_photos/konishiki_side.jpg", "top": 0.068, "floor": 0.965, "back": 0.06,
                  "flip": True, "note": "walking, head bowed: scaled by the belt's height"},
    "takakeisho": {"photo": "girth_photos/takakeisho_side.jpg", "top": 0.10, "floor": 0.875, "back": 0.29,
                   "flip": True, "note": "standing, near profile"},
    "mitakeumi": {"photo": "girth_photos/mitakeumi_side.jpg", "top": 0.09, "floor": 0.93, "back": 0.875,
                  "flip": False, "note": "three-quarter view from low down: depth and scale rough"},
}


def floor_of(lm: dict) -> float:
    """The floor's height in the photo (a fraction, may be past 1) from whichever landmark it has."""
    if "floor" in lm:
        return lm["floor"]
    frac, y = (KNEE, lm["knee"]) if "knee" in lm else (NIPPLE, lm["nipple"])
    return lm["top"] + (y - lm["top"]) / (1.0 - frac)


def build(variant: str):
    """In a child process: every wrestler's body under this process's switches, as JSON on stdout."""
    sys.path.insert(0, HERE)
    sys.path.insert(0, ROOT)
    import museum_bodies
    from sumo import roster
    tags = roster.load_tags()
    out = {}
    for wid, (name, h, w, *_rest) in WRESTLERS.items():
        e = museum_bodies.one(roster.make_athlete(wid, h, w, [], tags, [0.80, 0.62, 0.50], None,
                                                  ("squint", "flat")))
        e["face"]["shikona"] = name
        out[wid] = e
    sys.stdout.write(json.dumps(out, separators=(",", ":")))


# `--deep K[,LIFT]` (repeatable): extra variants, the new body under $SUMO_BELLY_DEPTH=K[,LIFT]
DEEP = [sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == "--deep"]


def main():
    with open(SWITCHES) as fh:
        live = json.load(fh)
    # the new body: the code's (no baked switch set here, whatever this shell has), and the old one, every baked
    # switch at its value before (sumo/baked.py)
    sys.path.insert(0, ROOT)
    from sumo.baked import BAKED
    base = {k: v for k, v in os.environ.items() if k not in BAKED}
    live = {k: v for k, v in live.items() if k not in BAKED}
    envs = {"new": {**base, **live, "SUMO_SWITCHES_FIXED": "1"},
            "old": {**base, **live, "SUMO_SWITCHES_FIXED": "1", **{k: (v[1] or "0") for k, v in BAKED.items()}}}
    for spec in DEEP:     # candidates: the new body with a deeper belly ($SUMO_BELLY_DEPTH=K[,LIFT])
        envs[f"deep {spec}"] = {**envs["new"], "SUMO_BELLY_DEPTH": spec}
    bodies = {}
    for variant, env in envs.items():
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "--build", variant], env=env,
                           capture_output=True, text=True, cwd=ROOT)
        if r.returncode:
            raise SystemExit(r.stderr[-3000:])
        bodies[variant] = json.loads(r.stdout.strip().splitlines()[-1])
        print(variant, "bodies built")
    with open(os.path.join(ROOT, "assets", "girth_photos", "credits.json"), encoding="utf-8") as fh:
        credits = json.load(fh)
    out = {}
    for wid, (name, h, w, note, lm) in WRESTLERS.items():
        c = credits[wid]
        out[wid] = {"name": name, "height": h / 100.0, "weight": w, "note": note, "photo": f"girth_photos/{wid}.jpg",
                    "top": lm["top"], "floor": round(floor_of(lm), 4), "cx": lm["cx"],
                    "credit": f"{c['artist']}, {c['license']}" + ("" if "source" in c else " (Wikimedia Commons)"),
                    **({"side": {**SIDE[wid], "credit": f"{credits[wid + '_side']['artist']}, "
                                                        f"{credits[wid + '_side']['license']}"}} if wid in SIDE else {}),
                    **{v: bodies[v][wid] for v in envs}}
        print(f"{wid:12s} {h} cm {w} kg  floor at {out[wid]['floor']:.3f} of the photo")
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump({"variants": list(envs), "wrestlers": out}, fh, separators=(",", ":"), ensure_ascii=False)
    print(f"wrote {len(out)} to {os.path.normpath(OUT)}")


if __name__ == "__main__":
    if "--build" in sys.argv:
        build(sys.argv[sys.argv.index("--build") + 1])
    else:
        main()
