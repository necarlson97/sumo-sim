"""A bout's measurements: everything later questions are derived from.

Injuries, bruises, the clay's marks, ... are not stored anywhere. They are
derived, whenever asked, from each bout's measurements, the canon calendar
(sumo/canon_time.py) and the condition definitions (data/canon/conditions.json,
sumo/conditions.py). Change a definition, move a bout or add a new condition and
every answer follows. Only what was measured can be asked about, so this records
generously: sparse peaks above low floors, never injury thresholds.

`measure(data)` builds the block from a replay's data (sumo/replay.py
build_replay: the dict a replay file holds), so it works the same on a bout just
fought and on any replay file written before this existed (`pull(path)`). The
block is kept in two places:
  * the replay file's first line, `{"head":{...},` then the rest of the replay on
    the second line (still one JSON object): `read_head(path)` reads only that
    line (godot_viewer/measurements.gd does the same);
  * a honbasho bout's entry in its basho result file ("measure"), whether or not
    a replay was saved (sumo/honbasho.py).

The block (positions in the replay's Godot axes, y up; times in s on the replay
clock; body / part names without the wrestler's prefix):
  v          MEASURE_VERSION
  t_end      the bout's length
  stage, result ({t, truncated, win, loss, success, ...: the replay's}),
  meta       the replay meta's basho, day, index, east, west, winner, how, kimarite, ...
  wrestlers  one per wrestler, in the replay's order (a bout: east, west):
    prefix, name
    limit    joints driven past their stop, an entry per excursion from
             injuries.LOG_FLOOR: {t, joint, area, energy (J), torque (N·m), over_deg}
    head     head jolts (env._note_head): {t, lin (m/s^2), ang (rad/s^2)}
    impacts  blows taken: {t, part (struck), local, dir (unit, from the struck
             part's geom centre to the spot, in that part's frame: forward +x, up
             +y, left -z), region, by (attacker index), with (their part), peak
             (smacking N), raw_peak, speed, bruise (0..1); one still under way
             when the replay ended is unsized: those 0, and open true}
    pushes   outside pushes past bruise_force: {t0, t1, part, hit (local), bruise}
    strikes  hand strikes this wrestler landed (sumo/strikes.py rows)
    grips    holds this wrestler made: {t0, t1, hand, held (opponent part), on
             ("belt" / "skin"), peak (force share), slip_mm (summed)}
    thuds    ground impacts: {t, part, at (world), smack (N)}
    touches  floor touches: {t, part, at, kind, outside}
    slides   foot slides over the clay: {t0, t1, foot, peak (most load x speed:
             body weights x m/s), samples [[t, at, vel, load], ...]} (worked out
             as godot_viewer/event_icons.gd _add_foot_slides does)
A signal the replay didn't record (an old replay: no limit / head) is absent,
not empty, so conditions can tell "none happened" from "not measured".
"""
from __future__ import annotations

import json

import numpy as np

MEASURE_VERSION = 1
HEAD_PREFIX = '{"head":'
META_KEYS = ("basho", "day", "index", "bout", "east", "west", "winner", "how", "kimarite", "stage", "goal",
             "episode", "body", "venue")

FOOT_SLIDE_SPEED = 0.3    # m/s (event_icons.gd FOOT_SLIDE_SPEED)
FOOT_GROUND = 0.015       # m   (event_icons.gd FOOT_GROUND)
SLIDE_MERGE, SLIDE_LEAST = 0.1, 0.08


def _r(v, k=3):
    return [round(float(x), k) for x in v]


def _quat_mat(q) -> np.ndarray:
    """Godot Quaternion(x, y, z, w) -> 3x3 rotation, columns the basis axes."""
    x, y, z, w = (float(c) for c in q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def _spans(n: int, on, dt: float, merge: float = 0.0, least: float = 0.0) -> list[list[int]]:
    """[first, end) frame ranges where on[f]; shorter gaps than `merge` s bridged,
    shorter spans than `least` s dropped (event_icons.gd _spans)."""
    out, start = [], -1
    for f in range(n + 1):
        o = f < n and on[f]
        if o and start < 0:
            start = f
        elif not o and start >= 0:
            if out and (start - out[-1][1]) * dt < merge:
                out[-1][1] = f
            else:
                out.append([start, f])
            start = -1
    return [s for s in out if (s[1] - s[0]) * dt >= least]


def foot_slides(data: dict, prefix: str) -> list:
    """One wrestler's foot slides, as event_icons.gd _add_foot_slides."""
    frames, dt = data.get("frames", []), float(data["dt"])
    n = len(frames)
    if n < 5:
        return []
    index = {name: i for i, name in enumerate(data["bodies"])}
    geoms = {g["name"]: g for g in data["geoms"]}
    feet = next((f.get("feet", []) for f in data.get("faces", []) if f.get("prefix") == prefix), [])
    out = []
    for k, side in enumerate("lr"):
        name = f"{prefix}foot_{side}"
        if name not in geoms or name not in index:
            continue
        body = index[name]
        at = np.array(geoms[name]["pos"], float)
        half = np.array(geoms[name]["size"], float) * 0.5
        mats = [_quat_mat(fr["q"][body]) for fr in frames]
        centre = np.array([m @ at + np.array(fr["p"][body], float) for m, fr in zip(mats, frames)])
        low = np.array([c[1] - abs(m[1, 0]) * half[0] - abs(m[1, 1]) * half[1] - abs(m[1, 2]) * half[2]
                        for c, m in zip(centre, mats)])
        ground = float(low.min())
        vel = np.zeros((n, 3))
        for f in range(n):
            a, z = max(f - 2, 0), min(f + 2, n - 1)
            d = (centre[z] - centre[a]) / ((z - a) * dt)
            if low[f] - ground < FOOT_GROUND:
                vel[f] = (d[0], 0.0, d[2])
        speed = np.linalg.norm(vel, axis=1)
        for s0, s1 in _spans(n, speed > FOOT_SLIDE_SPEED, dt, SLIDE_MERGE, SLIDE_LEAST):
            samples = []
            for f in range(s0, s1):
                v = vel[f]
                if speed[f] < 1e-4:
                    continue
                fwd = v / speed[f]
                bx, bz = mats[f][:, 0], mats[f][:, 2]
                reach = (abs(bx / np.linalg.norm(bx) @ fwd) * half[0] + abs(bz / np.linalg.norm(bz) @ fwd) * half[2])
                load = float(feet[f][3 * k]) if f < len(feet) and len(feet[f]) >= 6 else 0.5
                samples.append([round(f * dt, 3), _r(centre[f] + fwd * reach), _r(v), round(load, 3)])
            if samples:
                out.append({"t0": samples[0][0], "t1": samples[-1][0], "foot": side,
                            "peak": round(max(x[3] * float(np.linalg.norm(x[2])) for x in samples), 3),
                            "samples": samples})
    return sorted(out, key=lambda x: x["t0"])


def _grip_spans(rows: list, fields: list, bodies: list, prefix: str, dt: float) -> list:
    """The holds in a wrestler's per-frame grip rows (replay "grips")."""
    k = len(fields)
    fi = {f: i for i, f in enumerate(fields)}
    out = []
    for h, hand in enumerate("lr"):
        cur = None
        for f, row in enumerate(rows + [None]):
            held = int(row[h * k + fi["body"]]) if row is not None and len(row) >= 2 * k else -1
            if cur is not None and held != cur["_b"]:
                cur["t1"] = round(f * dt, 3)
                del cur["_b"]
                out.append(cur)
                cur = None
            if held >= 0 and cur is None:
                part = str(bodies[held]) if held < len(bodies) else str(held)
                cur = {"t0": round(f * dt, 3), "hand": hand, "held": part[2:] if part[1:2] == "_" else part,
                       "on": "belt" if part.endswith("pelvis") else "skin", "peak": 0.0, "slip_mm": 0.0, "_b": held}
            if cur is not None:
                cur["peak"] = round(max(cur["peak"], float(row[h * k + fi["force"]])), 3)
                cur["slip_mm"] = round(cur["slip_mm"] + float(row[h * k + fi["slip_mm"]]), 1)
    return sorted(out, key=lambda g: g["t0"])


def _strip(name: str, prefix: str) -> str:
    return name[len(prefix):] if name.startswith(prefix) else name


def measure(data: dict) -> dict:
    """The measurement block of a replay's data (see the module docstring)."""
    from .injuries import area_of
    bodies = data.get("bodies", [])
    dt = float(data.get("dt", 0.02))
    frames = data.get("frames", [])
    t_end = float(frames[-1]["t"]) if frames else float((data.get("result") or {}).get("t", 0.0))
    meta = data.get("meta", {}) or {}
    prefixes = [e["prefix"] for e in data.get("events", [])] or \
               [f["prefix"] for f in data.get("faces", [])]
    names = {f["prefix"]: f.get("name") for f in data.get("faces", [])}
    signals = data.get("signals")
    out_w = []
    for i, p in enumerate(prefixes):
        ev = next((e for e in data.get("events", []) if e["prefix"] == p), {})
        bname = lambda b: _strip(str(bodies[b]), p) if 0 <= int(b) < len(bodies) else str(b)  # noqa: E731
        geoms = {g["name"]: g for g in data.get("geoms", [])}

        def spot_dir(part, local):
            g = geoms.get(p + part)
            if g is None or local is None:
                return [0.0, 0.0, 0.0]      # (always a list, so expressions can index it)
            d = np.asarray(local, float) - np.asarray(g["pos"], float)
            n = float(np.linalg.norm(d))
            return _r(d / n, 4) if n > 1e-9 else [0.0, 0.0, 0.0]
        w = {"prefix": p, "name": names.get(p)}
        if signals is not None and i < len(signals.get("limit", [])):
            w["limit"] = [{**e, "area": area_of(e["joint"])} for e in signals["limit"][i]]
        if signals is not None and i < len(signals.get("head", [])):
            w["head"] = list(signals["head"][i])
        if ev:
            w["impacts"] = [{"t": e["t"], "part": bname(e["body"]), "local": e["local"],
                             "dir": spot_dir(bname(e["body"]), e["local"]), "region": e.get("region"),
                             "by": e.get("by"), "with": e.get("with"),
                             **{k: (e.get(k) if e.get(k) is not None else 0.0)
                                for k in ("peak", "raw_peak", "speed", "bruise")},
                             **({"open": True} if e.get("peak") is None else {})}
                            for e in ev.get("impacts", [])]
            w["strikes"] = [{k: v for k, v in s.items()} for s in ev.get("hand_strikes", [])]
            w["grips"] = _grip_spans(ev.get("grips", []), data.get("grip_fields", []), bodies, p, dt)
            w["thuds"] = [{"t": e["t"], "part": e["part"], "at": e["at"], "smack": e["smack"]}
                          for e in ev.get("thuds", [])]
            w["touches"] = list(ev.get("touches", []))
        w["pushes"] = [{"t0": e["t0"], "t1": e["t1"], "part": bname(e["body"]), "hit": e["hit"], "bruise": e["bruise"]}
                       for e in data.get("pushes", []) if "hit" in e and str(bodies[e["body"]]).startswith(p)]
        if frames:
            w["slides"] = foot_slides(data, p)
        out_w.append(w)
    res = data.get("result") or {}
    return {"v": MEASURE_VERSION, "t_end": round(t_end, 3), "stage": meta.get("stage"),
            "result": {k: v for k, v in res.items() if isinstance(v, (bool, int, float, str)) or v is None},
            "meta": {k: meta[k] for k in META_KEYS if k in meta}, "wrestlers": out_w}


# ---------------------------------------------------------------------- files
def write_with_head(data: dict, path: str, head: dict | None = None):
    """Write replay data with its measurement block on the first line."""
    head = measure(data) if head is None else head
    body = json.dumps(data, separators=(",", ":"))
    with open(path, "w", newline="\n") as fh:
        fh.write(HEAD_PREFIX + json.dumps(head, separators=(",", ":")) + ",\n" + body[1:])


def read_head(path: str) -> dict | None:
    """A replay file's measurement block from its first line only; None if it
    has none (an older replay: see pull)."""
    with open(path, encoding="utf-8") as fh:
        line = fh.readline()
    if not line.startswith(HEAD_PREFIX):
        return None
    return json.loads(line[len(HEAD_PREFIX):].rstrip().rstrip(","))


def pull(path: str) -> dict:
    """A replay file's measurement block: its head line, else measured from the
    whole file (older replays; limit / head signals absent then)."""
    head = read_head(path)
    if head is not None:
        return head
    with open(path, encoding="utf-8") as fh:
        return measure(json.load(fh))
