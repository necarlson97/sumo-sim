"""Edit a clip's curves in the choreo lab (docs/ceremonies.md "Curves to edit a clip"): the server
res://choreo_lab.tscn talks to with `-- --edit=NAME` (it starts this itself when nothing listens).

  .venv\\Scripts\\python.exe scripts\\choreo_edit.py --serve NAME [--port 8767] [--once]
        [--body median | --wrestler ID] [--folder data\\choreo_mocap] [--out runs\\choreo_edit]
  .venv\\Scripts\\python.exe scripts\\choreo_edit.py --try NAME OPS.json    (apply ops, print, no socket)

It loads `<folder>/<NAME>.curves.json` (sumo/choreo_curves.py), builds the clip from it and plays it on
the lab's puppet (scripts/choreo_lab.py puppet), writing the replay into `<out>/<NAME>/` with an
index.json (the lab's format; the clip's footage cut there once). Every edit re-poses the whole clip
(~2 s) and answers with the replay's path, the curves and the puppet's heading frame per frame (origin
x y z and yaw, MuJoCo world: what a point key's values are measured in), one JSON line each way:

  {"op": "load"}                                       (the first answer comes unasked)
  {"op": "set", "group": G, "i": I, "values": [...], "slopes": [...], "t": S}   (any of the three)
  {"op": "add", "group": G, "t": S}       a key on the curve as it is (value and slope there: nothing moves)
  {"op": "delete", "group": G, "i": I}    (not the first or last key)
  {"op": "flat" | "smooth", "group": G, "i": I}   slopes 0 / the neighbours' (Catmull-Rom)
  {"op": "hold", "group": G, "i": I}      the key takes the one before's values, both flat: held still between
                                          (a planted foot, a hand at rest: in grounded curves, still on the clay)
  {"op": "undo"}
  {"op": "save"}     writes the curves (`"edited": true`; the mocap fit kept as <NAME>.curves_mocap.json the
                     first time) and their clip, <NAME>_keys.json, beside them
  {"op": "quit"}

Answers: {"type": "built", "file", "curves": {group: keys}, "heading": [[x, y, z, yaw], ...] per puppet
frame, "frame" ("ground": the points' values are in the ground frame, whose origin is "ground_o" [x, y] in
the world, facing +x; else from the pelvis), "dirty", "edited", "undo": steps, "msg", "select": [G, I] after
an add} or {"type": "error", "msg"}.
A key's time is moved to the nearest clip frame and kept a frame inside its neighbours; the first and
last keys stay put. The puppet's body is the ladder's: runs/ab_queue/switches.json's $SUMO_* switches are
set (unless the environment sets them already).
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import socket
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_SW = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runs", "ab_queue", "switches.json")
if os.path.exists(_SW):                 # the ladder's body (its $SUMO_* switches; the environment's own win)
    with open(_SW) as _fh:
        for _k, _v in json.load(_fh).items():
            os.environ.setdefault(_k, str(_v))
import sumo  # noqa: E402,F401  (full speed on Windows)
import mujoco  # noqa: E402

from sumo import choreo_curves as cc  # noqa: E402
from sumo.env import SumoEnv  # noqa: E402
from sumo.replay import build_replay  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDER = os.path.join(ROOT, "data", "choreo_mocap")
OUT = os.path.join(ROOT, "runs", "choreo_edit")
UNDO = 50


def _lab():
    from importlib import util
    spec = util.spec_from_file_location("choreo_lab", os.path.join(ROOT, "scripts", "choreo_lab.py"))
    lab = util.module_from_spec(spec)
    spec.loader.exec_module(lab)
    return lab


class Editor:
    def __init__(self, name: str, args):
        self.name, self.folder = name, args.folder
        self.path = cc.curves_path(name, args.folder)
        self.curves = cc.load(self.path)
        self.history: list = []
        self.dirty = False
        self.lab = _lab()
        ath, self.who = self.lab._athlete(args)
        self.env = SumoEnv("choreo", athletes=[ath])
        self.out = os.path.join(args.out, name)
        os.makedirs(self.out, exist_ok=True)
        self.video = None

    # ------------------------------------------------------------------ edits
    def _keys(self, g):
        if g not in self.curves["groups"]:
            raise ValueError(f"no group {g}")
        return self.curves["groups"][g]["keys"]

    def _snap(self, keys, i, t):
        rate = float(self.curves["rate"])
        f = round(float(t) * rate)
        lo = round(keys[i - 1][0] * rate) + 1 if i > 0 else 0
        hi = round(keys[i + 1][0] * rate) - 1 if i + 1 < len(keys) else int(self.curves["frames"]) - 1
        return round(min(max(f, lo), hi) / rate, 4)

    def apply(self, op: dict) -> dict:
        """One edit (module docstring); extra answer fields."""
        kind = op.get("op")
        if kind in ("load", None):
            return {}
        if kind == "undo":
            if not self.history:
                return {"msg": "nothing to undo"}
            self.curves = self.history.pop()
            self.dirty = True
            return {"msg": "undone"}
        if kind == "save":
            return self.save()
        g = op.get("group")
        keys = self._keys(g)
        before = copy.deepcopy(self.curves)
        extra = {}
        if kind == "set":
            i = int(op["i"])
            k = keys[i]
            if "values" in op:
                k[1] = [round(float(x), 5) for x in op["values"]]
            if "slopes" in op:
                k[2] = [round(float(x), 5) for x in op["slopes"]]
            if "t" in op and 0 < i < len(keys) - 1:
                k[0] = self._snap(keys, i, op["t"])
        elif kind == "add":
            rate = float(self.curves["rate"])
            t = round(round(float(op["t"]) * rate) / rate, 4)
            if any(abs(k[0] - t) < 0.5 / rate for k in keys):
                return {"msg": f"{g} has a key at {t:.2f} s already",
                        "select": [g, [round(k[0] * rate) for k in keys].index(round(t * rate))]}
            if not keys[0][0] < t < keys[-1][0]:
                return {"msg": "a new key goes between the first and last"}
            h = 0.5 / rate
            ys = cc.evaluate(keys, np.array([t, t - h, t + h]))
            i = int(np.searchsorted([k[0] for k in keys], t))
            keys.insert(i, [t, np.round(ys[0], 5).tolist(), np.round((ys[2] - ys[1]) / (2 * h), 5).tolist()])
            extra = {"select": [g, i], "msg": f"key added to {g} at {t:.2f} s"}
        elif kind == "delete":
            i = int(op["i"])
            if i == 0 or i == len(keys) - 1:
                return {"msg": "the first and last keys stay"}
            keys.pop(i)
            extra = {"select": [g, i - 1], "msg": f"key {i + 1} of {g} deleted"}
        elif kind == "flat":
            i = int(op["i"])
            keys[i][2] = [0.0] * len(keys[i][2])
        elif kind == "hold":
            i = int(op["i"])
            if i == 0:
                return {"msg": "the first key has none before it to hold"}
            keys[i][1] = list(keys[i - 1][1])
            keys[i][2] = [0.0] * len(keys[i][2])
            keys[i - 1][2] = [0.0] * len(keys[i - 1][2])
            extra = {"msg": f"{g} held from {keys[i - 1][0]:.2f} to {keys[i][0]:.2f} s"}
        elif kind == "smooth":
            i = int(op["i"])
            a, b = keys[max(0, i - 1)], keys[min(len(keys) - 1, i + 1)]
            if b[0] > a[0]:
                keys[i][2] = np.round((np.array(b[1]) - np.array(a[1])) / (b[0] - a[0]), 5).tolist()
        else:
            raise ValueError(f"unknown op {kind}")
        self.history = (self.history + [before])[-UNDO:]
        self.dirty = True
        return extra

    def save(self) -> dict:
        if not self.curves.get("edited"):
            keep = os.path.join(self.folder, f"{self.name}.curves_mocap.json")
            if not os.path.exists(keep) and os.path.exists(self.path):
                with open(self.path) as fh, open(keep, "w") as out:
                    out.write(fh.read())
        self.curves["edited"] = True
        with open(self.path, "w") as fh:
            json.dump(self.curves, fh, indent=1)
        seq = cc.build(self.env, self.curves)
        clip = os.path.join(self.folder, seq.name + ".json")
        seq.save(clip)
        self.dirty = False
        return {"msg": f"saved {os.path.basename(self.path)} and {os.path.basename(clip)}"}

    # ------------------------------------------------------------------ the replay
    def build(self) -> dict:
        lab, env = self.lab, self.env
        seq = cc.build(env, self.curves)
        env.reset(seed=0)
        frames, meta = lab.puppet(env, seq, 2.5, 0.6)
        if self.video is None:
            self.video = lab.video_frames(seq.info, self.out, seq.name, float(seq.length)) if seq.info.get("video") else {}
        if self.video:
            meta["video"] = self.video
        meta["curve_keys"] = seq.info["keys"]
        note = f"{seq.name} · editing · puppet · {self.who}"
        data = build_replay(env, frames, {"note": note, "choreo": meta, "choreo_lab": True})
        data["result"] = None
        data.pop("target", None)
        fn = f"{seq.name}.json"
        tmp = os.path.join(self.out, fn + ".tmp")
        with open(tmp, "w") as f:
            json.dump(data, f, separators=(",", ":"), default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o))
        os.replace(tmp, os.path.join(self.out, fn))
        with open(os.path.join(self.out, "index.json"), "w") as f:
            json.dump({"type": "choreo_lab", "who": self.who, "lift": 1, "speed": 1, "edit": self.name,
                       "clips": [{"file": fn, "name": seq.name, "length": meta["length"], "keys": len(meta["keys"])}]},
                      f, indent=1)
        # the frame per puppet frame the IK places the limbs in (the pelvis, its own yaw: rotz(yaw) @ rotx(roll) @
        # roty(pitch), whose y axis, the hip line, is level with it; not Wrestler.heading's yaw)
        m, pb = env.model, env.me.b["pelvis"]
        nb = m.nbody - 1
        heading = []
        for fr in frames:
            p = fr[1 + 3 * (pb - 1):1 + 3 * pb]
            q = fr[1 + 3 * nb + 4 * (pb - 1):1 + 3 * nb + 4 * pb]
            R = np.zeros(9)
            mujoco.mju_quat2Mat(R, np.asarray(q, dtype=float))
            heading.append([round(float(p[0]), 5), round(float(p[1]), 5), round(float(p[2]), 5),
                            round(float(np.arctan2(-R[1], R[4])), 5)])     # (the pelvis's own yaw: its hip line's)
        return {"file": os.path.join(self.out, fn).replace("\\", "/"), "heading": heading,
                "frame": self.curves.get("frame", "pelvis"), "ground_o": np.round(env.stage.o, 5).tolist()}

    def answer(self, op: dict) -> dict:
        t0 = time.perf_counter()
        try:
            extra = self.apply(op)
            res = {"type": "built", **self.build(), **extra}
        except Exception as e:      # (a bad op: say so, keep serving)
            import traceback
            traceback.print_exc()
            return {"type": "error", "msg": f"{type(e).__name__}: {e}"}
        res.update({"curves": {g: c["keys"] for g, c in self.curves["groups"].items()},
                    "units": {g: c["units"] for g, c in self.curves["groups"].items()},
                    "channels": {g: c["channels"] for g, c in self.curves["groups"].items()},
                    "dirty": self.dirty, "edited": bool(self.curves.get("edited")), "undo": len(self.history),
                    "rate": self.curves["rate"]})
        res.setdefault("msg", "")
        print(f"{op.get('op')} {op.get('group', '')} {op.get('i', '')}  {time.perf_counter() - t0:.1f} s  {res['msg']}",
              flush=True)
        return res


def serve(ed: Editor, port: int, once: bool):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", port))
    srv.listen(1)
    print(f"choreo edit: {ed.name}, listening on 127.0.0.1:{port}", flush=True)
    while True:
        conn, _ = srv.accept()
        print("lab connected", flush=True)
        buf = b""
        try:
            conn.sendall((json.dumps(ed.answer({"op": "load"}), separators=(",", ":")) + "\n").encode())
            while True:
                chunk = conn.recv(65536)
                if not chunk:
                    raise ConnectionResetError
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    if not line.strip():
                        continue
                    op = json.loads(line)
                    if op.get("op") == "quit":
                        conn.close()
                        return
                    conn.sendall((json.dumps(ed.answer(op), separators=(",", ":")) + "\n").encode())
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, OSError):
            print("lab disconnected", flush=True)
            if once:
                return


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name")
    ap.add_argument("ops", nargs="?", help="--try: a JSON file of ops (a list)")
    ap.add_argument("--serve", action="store_true")
    ap.add_argument("--try", dest="try_", action="store_true")
    ap.add_argument("--port", type=int, default=8767)
    ap.add_argument("--once", action="store_true", help="--serve: exit when the lab disconnects")
    ap.add_argument("--body", default="median")
    ap.add_argument("--wrestler", default="")
    ap.add_argument("--folder", default=FOLDER)
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()
    ed = Editor(args.name, args)
    if args.serve:
        serve(ed, args.port, args.once)
    elif args.try_:
        with open(args.ops) as fh:
            ops = json.load(fh)
        for op in [{"op": "load"}] + ops:
            r = ed.answer(op)
            print(json.dumps({k: v for k, v in r.items() if k not in ("curves", "heading", "units", "channels")}))
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
