"""Editable curves for a clip from video (docs/ceremonies.md "Curves to edit a clip"): the retarget's
layer (sumo/choreo_mocap.py: the hands, feet and head as points in the heading frame from the pelvis, the
feet's yaw and pitch, the trunk's pitch / roll / twist, the asked hip height) fitted with as few keys as
keep every frame within a tolerance, saved as `data/choreo_mocap/<name>.curves.json`, a file to edit by
hand (and later in the choreo lab); `build` turns it back into a clip (`<name>_keys`) through the same
encode as the retarget's.

The fit, per group (the channels of one point share their key times, so a key is a point to move):
a cubic Hermite spline through keys at clip frames, each key a value and a slope per channel, fitted by
least squares to every frame; starting from a key every third frame, the keys whose removal costs
least (measured in each channel's tolerance) are taken out, a batch at a time, while every frame stays
within it (where the dense start already misses, a one-frame spike, no worse than that). This is the
error-driven key reduction animation tools use (Maya's Simplify Curve, Blender's Decimate; Schneider's
"An Algorithm for Automatically Fitting Digitized Curves", Graphics Gems 1990, the 2D cousin).

Grounded (`"frame": "ground"`, every file from_clip writes since 2026-12-14): the hands, feet and head are
points in the ground frame G (the clay under the pelvis origin at the first frame, x its facing, y left, z
up), the feet's yaw too, and the pelvis has a group of its own, `pelvis` (x, y, z, yaw in G: the clip's hip
path, its height the one that stands the lower foot on the clay, choreo_mocap.ground_track). So a planted
foot is two equal keys with flat slopes, whatever the hips do. The hip height asked is the pelvis's height
over the standing one (`z_stand`) plus `h_offset` (the retarget's asked height, fitted: the two agree to
0.9995). `build` turns it back into what the policy sees, every point from the pelvis turned by its yaw
(the frame Wrestler.plan's IK places the limbs in), and keeps the
pelvis's track in the clip's info "pelvis", where the lab's puppet stands it. A file without "frame" is the
first format, every point from the pelvis (a `height` group for the hip height).

The file (JSON): name, rate, frames, the clip it came from, `tol`; `groups`: per group its channels,
units and `keys`: [t, [value per channel], [slope per channel, per second]]; `masks`: per care group
the stretches it is on, [[t0, t1], ...]; `places` (a clip that travels, kept dense for now), `info`
(the clip's, its footage included). `"edited": true` marks a file someone has changed: mocap_clip.py
then leaves it and writes `<name>.curves_mocap.json` beside it.
"""
from __future__ import annotations

import json
import os

import numpy as np

from . import choreo as cg

# group -> (channels, unit); "targets" rows: hand_l 0, hand_r 1, foot_l 2, foot_r 3, head 4
GROUPS = {
    "hand_l": (("x", "y", "z"), "m"),
    "hand_r": (("x", "y", "z"), "m"),
    "foot_l": (("x", "y", "z", "yaw", "pitch"), ("m", "m", "m", "rad", "rad")),
    "foot_r": (("x", "y", "z", "yaw", "pitch"), ("m", "m", "m", "rad", "rad")),
    "head": (("x", "y", "z"), "m"),
    "trunk": (("pitch", "roll", "twist"), "rad"),
    "height": (("h",), "x standing"),
    "pelvis": (("x", "y", "z", "yaw"), ("m", "m", "m", "rad")),
}
POINTS = ("hand_l", "hand_r", "foot_l", "foot_r", "head")
TOL = {"m": 0.015, "rad": 0.035, "x standing": 0.01}   # each channel's tolerance by unit (1.5 cm, 2 deg)


def _units(g):
    ch, u = GROUPS[g]
    return list(u) if isinstance(u, tuple) else [u] * len(ch)


def layer_groups(layer: dict) -> dict:
    """The retarget's layer (choreo_mocap.retarget's seq.raw) as each group's (n, channels) array."""
    T, F = layer["targets"], layer["foot_rot"]
    return {"hand_l": T[:, 0], "hand_r": T[:, 1],
            "foot_l": np.concatenate([T[:, 2], F[:, 0, :2]], axis=1),
            "foot_r": np.concatenate([T[:, 3], F[:, 1, :2]], axis=1),
            "head": T[:, 4],
            "trunk": np.stack([layer["pitch"], layer["roll"], layer["twist"]], axis=1),
            "height": np.asarray(layer["h_asked"], dtype=float)[:, None]}


def groups_layer(Y: dict) -> dict:
    """layer_groups' inverse (the feet's roll 0)."""
    n = len(Y["height"])
    T = np.stack([Y["hand_l"], Y["hand_r"], Y["foot_l"][:, :3], Y["foot_r"][:, :3], Y["head"]], axis=1)
    F = np.zeros((n, 2, 3))
    F[:, 0, :2], F[:, 1, :2] = Y["foot_l"][:, 3:5], Y["foot_r"][:, 3:5]
    return {"targets": T, "foot_rot": F, "pitch": Y["trunk"][:, 0], "roll": Y["trunk"][:, 1],
            "twist": Y["trunk"][:, 2], "h_asked": Y["height"][:, 0]}


def _rz(a):
    c, s_ = np.cos(a), np.sin(a)
    return np.array([[c, -s_, 0.0], [s_, c, 0.0], [0.0, 0.0, 1.0]])


def layer_groups_ground(layer: dict) -> tuple[dict, float]:
    """The retarget's layer as grounded groups (module docstring), and h_offset."""
    T, F, P = layer["targets"], layer["foot_rot"], np.asarray(layer["pelvis_g"], dtype=float)
    n = len(T)
    G = np.array([P[i, :3] + T[i] @ _rz(P[i, 3]).T for i in range(n)])     # the clip's own facing (its world)
    Y = {g: G[:, k] for k, g in enumerate(POINTS)}
    for k, g in ((0, "foot_l"), (1, "foot_r")):
        Y[g] = np.concatenate([G[:, 2 + k], (F[:, k, 0] + P[:, 3])[:, None], F[:, k, 1:2]], axis=1)
    Y["trunk"] = np.stack([layer["pitch"], layer["roll"], layer["twist"]], axis=1)
    Y["pelvis"] = P
    h_off = float(np.median(np.asarray(layer["h_asked"]) - P[:, 2] / float(layer["z_stand"])))
    return Y, h_off


def ground_layer(Y: dict, z_stand: float, h_off: float) -> dict:
    """Grounded groups (evaluated) as the layer encode takes, from the pelvis in its heading frame."""
    from .wrestler import height_of
    P = Y["pelvis"]
    n = len(P)
    psi = P[:, 3]        # (the frame the IK places the limbs in: the pelvis's own turn, Wrestler.plan; not
    #                      Wrestler.heading's yaw, which pitch and roll together move, up to 23 deg in a shiko lift)
    G = np.stack([Y[g][:, :3] for g in POINTS], axis=1)
    T = np.array([(G[i] - P[i, :3]) @ _rz(psi[i]) for i in range(n)])
    F = np.zeros((n, 2, 3))
    for k, g in ((0, "foot_l"), (1, "foot_r")):
        F[:, k, 0] = (Y[g][:, 3] - psi + np.pi) % (2 * np.pi) - np.pi
        F[:, k, 1] = Y[g][:, 4]
    h = np.array([height_of(0.0, float(z) / z_stand + h_off) for z in P[:, 2]])
    return {"targets": T, "foot_rot": F, "pitch": Y["trunk"][:, 0], "roll": Y["trunk"][:, 1],
            "twist": Y["trunk"][:, 2], "h_asked": h}


# ---------------------------------------------------------------------- the spline
def _basis(t: np.ndarray, knots: np.ndarray) -> np.ndarray:
    """The design matrix (len(t), 2 x len(knots)): column 2j the value at knot j, 2j + 1 its slope."""
    B = np.zeros((len(t), 2 * len(knots)))
    j = np.clip(np.searchsorted(knots, t, side="right") - 1, 0, len(knots) - 2)
    h = knots[j + 1] - knots[j]
    u = (t - knots[j]) / h
    u2, u3 = u * u, u * u * u
    rows = np.arange(len(t))
    B[rows, 2 * j] = 2 * u3 - 3 * u2 + 1
    B[rows, 2 * j + 1] = (u3 - 2 * u2 + u) * h
    B[rows, 2 * j + 2] = -2 * u3 + 3 * u2
    B[rows, 2 * j + 3] = (u3 - u2) * h
    return B


def evaluate(keys: list, t: np.ndarray) -> np.ndarray:
    """A group's keys ([t, values, slopes], ...) at times t: (len(t), channels)."""
    kt = np.array([k[0] for k in keys], dtype=float)
    X = np.zeros((2 * len(keys), len(keys[0][1])))
    for j, k in enumerate(keys):
        X[2 * j], X[2 * j + 1] = k[1], k[2]
    if len(keys) == 1:
        return np.repeat(X[:1], len(t), axis=0)
    return _basis(np.clip(t, kt[0], kt[-1]), kt) @ X


def fit(t: np.ndarray, Y: np.ndarray, tol: np.ndarray, start_every: int = 3) -> tuple[list, dict]:
    """The fewest-key Hermite spline through Y (n, channels) at times t with every frame within `tol`
    per channel (module docstring): (keys, {"keys", "worst": the largest error over its tolerance}).
    Decimation: keys every `start_every` frames, then rounds of taking out the keys whose removal
    costs least (each alone within tolerance, none next to another taken out that round: a batch, kept
    if the whole still is, else the single cheapest), until none can go."""
    n = len(t)

    def solve(idx):
        B = _basis(t, t[idx])
        X = np.linalg.lstsq(B, Y, rcond=None)[0]
        return X, float((np.abs(B @ X - Y) / tol).max())

    idx = sorted(set(range(0, n, start_every)) | {n - 1})
    X, worst = solve(idx)
    while len(idx) > 2:
        cost = [(solve(idx[:j] + idx[j + 1:])[1], j) for j in range(1, len(idx) - 1)]
        ok = sorted(c for c in cost if c[0] <= max(1.0, worst))
        if not ok:
            break
        taken, near = [], set()
        for c, j in ok[:max(1, len(idx) // 4)]:
            if j not in near:
                taken.append(j)
                near |= {j - 1, j, j + 1}
        trial = [i for k, i in enumerate(idx) if k not in taken]
        Xt, wt = solve(trial)
        if wt > max(1.0, worst):
            j = ok[0][1]
            trial = idx[:j] + idx[j + 1:]
            Xt, wt = solve(trial)
        idx, X, worst = trial, Xt, wt
    keys = [[round(float(t[i]), 4), np.round(X[2 * j], 5).tolist(), np.round(X[2 * j + 1], 5).tolist()]
            for j, i in enumerate(idx)]
    return keys, {"keys": len(idx), "worst": round(worst, 3)}


def _stretches(on: np.ndarray, rate: float) -> list:
    out, i = [], 0
    while i < len(on):
        if on[i]:
            j = i
            while j + 1 < len(on) and on[j + 1]:
                j += 1
            out.append([round(i / rate, 4), round(j / rate, 4)])
            i = j
        i += 1
    return out


# ---------------------------------------------------------------------- the file
def from_clip(seq: "cg.TrackSequence", layer: dict, tol: dict | None = None) -> dict:
    """A curves file (module docstring) for a retargeted clip and its layer (seq.raw)."""
    tol = {**TOL, **(tol or {})}
    n = len(seq.vals)
    t = np.arange(n) / seq.rate
    groups, report = {}, {}
    ground = "pelvis_g" in layer
    extra = {}
    if ground:
        Ys, h_off = layer_groups_ground(layer)
        extra = {"frame": "ground", "z_stand": round(float(layer["z_stand"]), 5), "h_offset": round(h_off, 5),
                 "travel": seq.places is not None}
    else:
        Ys = layer_groups(layer)
    for g, Y in Ys.items():
        u = _units(g)
        keys, rep = fit(t, Y, np.array([tol[x] for x in u]))
        groups[g] = {"channels": list(GROUPS[g][0]), "units": u, "keys": keys}
        report[g] = rep
    info = {k: v for k, v in (seq.info or {}).items() if k != "report"}
    return {"name": seq.name, "from": seq.name, "rate": seq.rate, "frames": n, "edited": False, **extra,
            "tol": tol, "fit": report, "groups": groups,
            "masks": {g: _stretches(seq.masks[:, i] > 0.5, seq.rate) for i, g in enumerate(cg.GROUP_NAMES)},
            "places": None if ground or seq.places is None else np.round(seq.places, 4).tolist(),
            "info": info}


def curves_path(name: str, folder: str) -> str:
    return os.path.join(folder, f"{name}.curves.json")


def save(curves: dict, folder: str) -> str:
    """Write `<name>.curves.json`, or `<name>.curves_mocap.json` beside an edited one. The path written."""
    path = curves_path(curves["name"], folder)
    if os.path.exists(path):
        with open(path) as fh:
            if json.load(fh).get("edited"):
                path = os.path.join(folder, f"{curves['name']}.curves_mocap.json")
    with open(path, "w") as fh:
        json.dump(curves, fh, indent=1)
    return path


def load(path: str) -> dict:
    with open(path) as fh:
        return json.load(fh)


def build(env, curves: dict, name: str | None = None) -> "cg.TrackSequence":
    """The clip a curves file describes (choreo_mocap.encode on env's wrestler A): its keys evaluated at
    every frame, the masks from its stretches; info "keys" per group the key times (the choreo lab's
    timeline)."""
    from .choreo_mocap import encode
    n, rate = int(curves["frames"]), float(curves["rate"])
    t = np.arange(n) / rate
    Y = {g: evaluate(c["keys"], t) for g, c in curves["groups"].items()}
    ground = curves.get("frame") == "ground"
    L = ground_layer(Y, float(curves["z_stand"]), float(curves["h_offset"])) if ground else groups_layer(Y)
    vals, _ = encode(env, t, L["targets"], L["foot_rot"], L["twist"], L["pitch"], L["roll"], L["h_asked"])
    masks = np.zeros((n, cg.N_GROUPS))
    for i, g in enumerate(cg.GROUP_NAMES):
        for a, b in curves["masks"].get(g, []):
            masks[int(round(a * rate)):int(round(b * rate)) + 1, i] = 1.0
    info = dict(curves.get("info") or {})
    info["keys"] = {g: [k[0] for k in c["keys"]] for g, c in curves["groups"].items()}
    info["curves"] = curves["name"]
    places = curves.get("places")
    if ground:
        P = Y["pelvis"]
        info["pelvis"] = np.round(P, 5).tolist()          # (the lab's puppet stands its pelvis there)
        if curves.get("travel"):
            places = np.column_stack([P[:, :2], P[:, 3]])
    seq = cg.TrackSequence(vals, masks, L["h_asked"], rate, name or f"{curves['name']}_keys", info=info,
                           places=places)
    seq.raw = L
    return seq
