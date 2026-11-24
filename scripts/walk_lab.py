"""Walk lab: the programmatic step cycle (sumo/gait.py) driving wrestlers with no
policy at all, so the cycle can be made to walk on its own before RL gets it.

    python scripts/walk_lab.py --eval [--grid 3] [--set lift=0.06 place=0 ...]
    python scripts/walk_lab.py --serve [--grid 3] [--port 8765]
    python scripts/walk_lab.py --eval --run [--grid 3]     # past the walk: the jog

--run evaluates RUN_COMMANDS (forward commands past +1: the gait's speed range, sumo/gait.py
GaitParams.c_top, docs/locomotion.md) and RUN_STRESS instead of the walks.

--eval runs every body in the grid through a fixed set of commands (forward,
back, sideways, diagonals, stop) and prints how each one went: survived, speed
along the command vs asked, sideways drift, heading drift, hip height.

--serve runs the same walkers live for godot_viewer/walk_lab.tscn: it sends the
bodies once, then a frame per control step (50 Hz, real time), and takes
commands, gait parameter changes and resets back. The scene starts this itself
if nothing is listening.

Bodies: a grid over height x weight at the population's (min, quarter, median,
quarter, max) points (`--grid 5`), or min / median / max (`--grid 3`), or just
the median (`--grid 1`). Quarter points are half way to the extremes on the
lopsided population scale (sumo/roster.py z_to_value).
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor

import mujoco
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sumo import roster  # noqa: E402
from sumo.athlete import Athlete, body_for  # noqa: E402
from sumo.config import PopulationConfig  # noqa: E402
from sumo.env import SumoEnv  # noqa: E402
from sumo.gait import PARAMS_PATH, Gait, GaitParams  # noqa: E402
from sumo.gait import HEIGHT_RATE  # noqa: E402
from sumo.replay import _pos, _quat, export_replay  # noqa: E402
from sumo.wrestler import A_EFFORT, A_GAIT, A_HEIGHT, N_ACTIONS, height_action  # noqa: E402


def _wire(x):
    """`x` made safe for the viewer's JSON parser, which rejects NaN / inf: such
    floats are dropped from dicts (a NaN gait param means "unset", and the
    panel falls back to its own default) and become 0 in lists."""
    if isinstance(x, dict):
        return {k: _wire(v) for k, v in x.items() if not (isinstance(v, float) and not np.isfinite(v))}
    if isinstance(x, (list, tuple)):
        return [_wire(v) if not (isinstance(v, float) and not np.isfinite(v)) else 0.0 for v in x]
    return x

POP = PopulationConfig()
SPACING = 2.2                 # m between grid cells
SETTLE = 1.0                  # s standing before a command starts (eval)
EFFORT = {"hands": 0.3, "feet": 0.7, "head": 0.6}


def tuned_effort() -> dict:
    """EFFORT, with the feet's from data/gait_params.json (tune_gait.py searches it too)."""
    e = dict(EFFORT)
    if os.path.exists(PARAMS_PATH):
        with open(PARAMS_PATH) as fh:
            e["feet"] = float(json.load(fh).get("params", {}).get("feet_effort", e["feet"]))
    return e


# (forward, left, turn): + turn = to the left
COMMANDS = [("forward", (1, 0, 0)), ("half fwd", (0.5, 0, 0)), ("back", (-1, 0, 0)), ("half back", (-0.5, 0, 0)),
            ("left", (0, 1, 0)),
            ("right", (0, -1, 0)), ("fwd-right", (0.7, -0.7, 0)), ("back-left", (-0.7, 0.7, 0)),
            ("turn left", (0, 0, 1)), ("turn right", (0, 0, -1)), ("fwd+turn", (0.7, 0, 0.6)), ("still", (0, 0, 0))]
# past the walk: forward commands over +1 (named by the speed they ask of the 1.80 m body:
# 0.6 m/s at +1, then GaitParams.v_ext = 1.4 m/s a unit; the command slews at cmd_rate, so
# they take ~1 s to get going; tracking is measured over the last 60% as for walks)
RUN_COMMANDS = [("1.0 m/s", (1.29, 0, 0)), ("1.5 m/s", (1.64, 0, 0)), ("2.0 m/s", (2.0, 0, 0)),
                ("3.0 m/s", (2.71, 0, 0)), ("top", (3.5, 0, 0)), ("2.0+turn", (2.0, 0, 0.4)),
                ("2.0-right", (2.0, -0.3, 0))]
# judged on staying up only: jog then stop; fast, ease and back up; jog shoved sideways
RUN_STRESS = [("jog-stop", {"schedule": [(0.0, (2.0, 0, 0)), (4.0, (0, 0, 0))]}),
              ("fast-ease", {"schedule": [(0.0, (2.71, 0, 0)), (3.0, (1.3, 0, 0)), (5.0, (2.71, 0, 0))]}),
              ("jog-shoved", {"schedule": [(0.0, (2.0, 0, 0))], "shoves": [(4.0, (0.0, 0.2))]})]
# harder runs, judged on staying up only: the command changing every 1.5 s, and a
# forward walk shoved sideways then from behind (x body weight for 0.15 s)
STRESS = [("mixed", {"schedule": [(0.0, (1, 0, 0)), (1.5, (0, 1, 0.5)), (3.0, (-0.7, -0.7, 0)),
                                   (4.5, (0.5, 0.5, -0.7)), (6.0, (0, 0, 0)), (7.0, (-1, 0, 0))]}),
          ("shoved", {"schedule": [(0.0, (0.7, 0, 0))], "shoves": [(3.0, (0.0, 0.2)), (5.5, (0.2, 0.0))]})]


def grid_sizes(n: int) -> list[tuple[str, float, float, int, int]]:
    """(label, height m, weight kg, row, col) per grid cell; rows = height, cols = weight."""
    zs = {1: [0.0], 3: [-3.0, 0.0, 3.0], 5: [-3.0, -1.5, 0.0, 1.5, 3.0]}[n]
    out = []
    for r, hz in enumerate(zs):
        for c, wz in enumerate(zs):
            h = roster.z_to_value(hz, POP.height_cm)
            m = roster.z_to_value(wz, POP.weight_kg)
            out.append((f"{h:.0f} cm {m:.0f} kg", h / 100.0, m, r, c))
    return out


class Walker:
    """One wrestler alone on a flat floor, walked by the gait generator."""

    def __init__(self, label: str, height: float, mass: float, home=(0.0, 0.0), params: GaitParams | None = None,
                 record: bool = False):
        self.label, self.height, self.mass = label, height, mass
        self.athlete = Athlete(name=label, body=body_for(height, mass))
        self.env = SumoEnv("stand", athletes=[self.athlete], record=record)
        self.env.reset(seed=0)
        self.w = self.env.me
        self.home = np.array(home, dtype=float)
        # the wrestler's own generator (driven through the action, as by a policy),
        # with the lab's parameters, which the panel edits live
        self.gait = self.w.gait
        self.gait.p = params or GaitParams.load()
        self.effort = dict(EFFORT)
        self.falls = 0
        self.push = None           # (force xy world N, seconds left)
        # hip height (x neutral standing height): the slider, sent as the action's hip
        # height (A_HEIGHT), the gait's fourth input, exactly as a policy sends it.
        # The gait ramps to it (gait.HEIGHT_RATE) and adds the shared crouch posture
        # (sumo/posture.py table_posture); 1 = the neutral stance
        self.height_cmd = 1.0
        # the viewer's RUN control (its "sprint" message, 0..1): a forward command reaches
        # 1 + this x (c_top - 1) at full stick, the gait's speed range past the walk
        self.sprint = 0.0
        self.reset(self.home)

    def reset(self, xy, yaw: float = 0.0):
        env, w = self.env, self.w
        w.set_pose(env.data, xy=tuple(xy), yaw=yaw)
        mujoco.mj_forward(env.model, env.data)
        mujoco.mj_subtreeVel(env.model, env.data)
        self.gait.reset()          # every reset starts from the neutral stance and ramps
        self.t = 0.0
        self.z0 = float(env.data.xpos[w.b["pelvis"]][2])
        self.yaw0 = yaw
        self.fallen_at = None
        self.v_smooth = np.zeros(2)
        self.turn_smooth = 0.0
        self.prev_yaw = yaw

    def action(self) -> np.ndarray:
        a = np.zeros(N_ACTIONS)
        e = self.effort
        a[A_EFFORT] = 2.0 * np.array([e["hands"], e["hands"], e["feet"], e["feet"], e["head"]]) - 1.0
        a[A_HEIGHT] = height_action(self.height_cmd)
        return a

    @property
    def height_now(self) -> float:
        """The hip height the gait has ramped to so far (x standing)."""
        return self.gait.h_cmd

    @property
    def posture(self):
        return self.gait.posture

    def fallen(self) -> bool:
        d, w = self.env.data, self.w
        return self.env.fell(0) or d.xpos[w.b["pelvis"]][2] < (min(1.0, self.height_now) - 0.4) * self.z0

    def step(self, cmd):
        """One control step with walk command `cmd` (forward, left[, turn]), sent the
        way a policy sends it: as the action's walk slots."""
        env, w, d = self.env, self.w, self.env.data
        a = self.action()
        c_all = np.asarray(cmd, dtype=float).ravel()
        if self.fallen_at is None:
            c = c_all[:3].copy()
            if self.sprint > 0.0 and c[0] > 0.0:
                c[0] *= 1.0 + self.sprint * (self.gait.p.c_top - 1.0)
            a[A_GAIT.start:A_GAIT.start + len(c)] = c
        pel = w.b["pelvis"]
        if self.push is not None:
            d.xfrc_applied[pel, :2] = self.push[0]
        env.step(a)
        info = self.gait.info
        if self.push is not None:
            self.push = (self.push[0], self.push[1] - env.dt)
            if self.push[1] <= 0.0:
                self.push = None
                d.xfrc_applied[pel, :3] = 0.0
        self.t += env.dt
        if self.fallen_at is None and self.fallen():
            self.fallen_at = self.t
        a = min(1.0, env.dt / 0.5)
        self.v_smooth += a * (np.asarray(info.get("v_body", np.zeros(2))) - self.v_smooth)
        yaw = self.w.heading(d)[2]
        self.turn_rate = float(_wrap(yaw - self.prev_yaw)) / env.dt
        self.prev_yaw = yaw
        self.turn_smooth += a * (self.turn_rate - self.turn_smooth)
        return info

    def metrics(self) -> dict:
        d, w = self.env.data, self.w
        o_, Rh, yaw = w.heading(d)
        up = d.xmat[w.b["chest"]].reshape(3, 3)[:, 2]
        g = self.gait.info or {}
        mus = w.muscles
        return {"v": [round(float(x), 3) for x in self.v_smooth],
                "v_cmd": [round(float(x), 3) for x in g.get("v_cmd", np.zeros(2))],
                "height": round(float(d.xpos[w.b["pelvis"]][2] / self.z0), 3),
                "height_cmd": round(float(self.height_now), 3),
                "sprint": round(float(self.sprint), 3), "run": round(float(g.get("jog", 0.0)), 3),
                "tilt": round(float(np.degrees(np.arccos(np.clip(up[2], -1, 1)))), 1),
                "yaw": round(float(np.degrees(_wrap(yaw - self.yaw0))), 1),
                "turn": round(float(self.turn_smooth), 3), "turn_cmd": round(float(g.get("turn", 0.0)), 3),
                "phase": round(float(g.get("phase", 0.0)), 3),
                "swing": [bool(s) for s in g.get("swing", [False, False])],
                "contact": [bool(c) for c in w.foot_contact],
                "effort": round(float(mus.avg_effort), 3),
                "stamina": round(float(mus.body_stamina), 3),
                "fallen": self.fallen_at is not None, "falls": self.falls,
                # for the viewer's ground arrows: smoothed and commanded velocity, world (viewer axes)
                "vel_w": _pos([*(Rh[:2, :2] @ self.v_smooth), 0.0]),
                "cmd_w": _pos([*(Rh[:2, :2] @ np.asarray(g.get("v_cmd", np.zeros(2)))), 0.0]),
                # where the gait sends each hand and foot (its targets, the lab's own action adding
                # nothing), world, viewer axes: the viewer's ghosts
                "ghost": [_pos(o_ + Rh @ (w.t_center[e] + w.target_offset[e])) for e in range(4)],
                "guide": round(float(g.get("guide", 0.0)), 3)}

    def shove(self, f_heading, seconds: float = 0.15):
        """Push the hips with `f_heading` (x body weight, heading frame) for a moment."""
        _, Rh, _ = self.w.heading(self.env.data)
        weight = self.w.body.mass * 9.81
        self.push = (Rh[:2, :2] @ (np.asarray(f_heading, float) * weight), seconds)

    def frame(self) -> dict:
        """Body poses in the viewer's coordinates (sumo/replay.py)."""
        d = self.env.data
        return {"p": [_pos(p) for p in d.xpos[1:]], "q": [_quat(q) for q in d.xquat[1:]]}

    def geometry(self) -> dict:
        """Bodies and geoms in the replay format, as museum_bodies.py exports them."""
        env, d = self.env, self.env.data
        frame = np.concatenate([[0.0], d.xpos[1:].ravel(), d.xquat[1:].ravel()])
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "x.json")
            export_replay(env, [frame], path)
            with open(path) as fh:
                data = json.load(fh)
        return {"bodies": data["bodies"], "geoms": data["geoms"]}


def _wrap(a):
    return (a + np.pi) % (2 * np.pi) - np.pi


# ---------------------------------------------------------------------- eval
def run_one(job) -> dict:
    label, h, m, cmd_name, cmd, params, seconds = job[:7]
    height = job[7] if len(job) > 7 else 1.0
    p = GaitParams.load()
    p.update(**params)
    wk = Walker(label, h, m, params=p)
    wk.effort = tuned_effort()
    if "feet_effort" in params:
        wk.effort["feet"] = float(params["feet_effort"])
    wk.height_cmd = height
    settle = settle_time(height)
    k = wk.w.k
    vs, ys, ts, hs = [], [], [], []
    n = int((settle + seconds) / wk.env.dt)
    plan = cmd if isinstance(cmd, dict) else None
    shoves = list(plan.get("shoves", [])) if plan else []
    for i in range(n):
        if plan:
            c = (0.0, 0.0, 0.0, 0.0)
            for t0, ci in plan["schedule"]:
                if wk.t >= settle + t0:
                    c = ci
            if shoves and wk.t >= settle + shoves[0][0]:
                wk.shove(shoves.pop(0)[1])
        else:
            c = cmd if wk.t >= settle else (0.0, 0.0, 0.0, 0.0)
        info = wk.step(c)
        if wk.fallen_at is not None:
            break
        if wk.t > settle + seconds * 0.4:
            vs.append(info["v_body"])
            ys.append(wk.metrics()["yaw"])
            ts.append(wk.turn_rate)
            hs.append(wk.metrics()["height"])
    out = {"body": label, "cmd": cmd_name, "fell": wk.fallen_at, "seconds": seconds, "track": None, "side": None,
           "yaw": None, "height": float(np.mean(hs)) if hs else wk.metrics()["height"], "height_cmd": height,
           "stress": plan is not None}
    if wk.fallen_at is not None:
        out["fell"] = wk.fallen_at - settle      # from the command's start (< 0: while crouching)
    if plan:
        return out
    v_cmd = wk.gait.velocity(np.asarray(cmd, float), k)
    w_cmd = wk.gait.turn_rate(np.asarray(cmd, float))
    if vs and wk.fallen_at is None:
        v = np.mean(vs, axis=0)
        sp = float(np.linalg.norm(v_cmd))
        if sp < 1e-6 and abs(w_cmd) > 1e-6:                       # turning on the spot
            out["track"] = float(np.mean(ts) / w_cmd)               # 1 = right yaw rate
            out["side"] = float(np.linalg.norm(v))                  # m/s wandering meanwhile
        elif sp > 1e-6:
            u = v_cmd / sp
            out["track"] = float(v @ u / sp)                       # 1 = right speed along the command
            out["side"] = float(abs(v @ np.array([-u[1], u[0]])))   # m/s off to the side
        else:
            out["track"] = None
            out["side"] = float(np.linalg.norm(v))                 # drift while standing
        out["yaw"] = float(np.ptp(ys)) if ys else 0.0
        out["turned"] = float(np.mean(ts)) if ts else 0.0
    return out


def settle_time(height: float) -> float:
    """Seconds standing before the command starts: SETTLE, plus the time to reach `height`."""
    return SETTLE + (abs(1.0 - height) / HEIGHT_RATE + 0.5 if height != 1.0 else 0.0)


def evaluate(grid: int, params: dict, seconds: float, workers: int, only: list[str] | None,
             heights=(1.0,), run: bool = False):
    res = []
    for hgt in heights:
        if len(heights) > 1 or hgt != 1.0:
            print(f"\n=== hip height {hgt:.2f} x standing ===")
        res += _evaluate(grid, params, seconds, workers, only, hgt, run)
    if len(heights) > 1:
        print("\nby height:  survived   mean track   hip height held (x standing, surviving runs)")
        for hgt in heights:
            r = [x for x in res if x["height_cmd"] == hgt]
            ok = [x for x in r if x["fell"] is None]
            tr = [x["track"] for x in ok if x["track"] is not None]
            hs = [x["height"] for x in ok]
            print(f"  {hgt:5.2f}    {len(ok):3d}/{len(r):<3d}   {np.mean(tr) if tr else float('nan'):6.2f}"
                  f"      {np.mean(hs) if hs else float('nan'):.3f}")
    return res


def _evaluate(grid: int, params: dict, seconds: float, workers: int, only: list[str] | None, height: float,
              run: bool = False):
    cmds = RUN_COMMANDS + RUN_STRESS if run else COMMANDS + STRESS
    jobs = [(lbl, h, m, name, cmd, params, seconds, height) for lbl, h, m, _, _ in grid_sizes(grid)
            for name, cmd in cmds if not only or name in only]
    t0 = time.time()
    if workers > 1:
        with ProcessPoolExecutor(workers) as ex:
            res = list(ex.map(run_one, jobs))
    else:
        res = [run_one(j) for j in jobs]
    names = [c for c, _ in cmds if not only or c in only]
    bodies = list(dict.fromkeys(r["body"] for r in res))
    print(f"{'':18s}" + "".join(f"{n:>12s}" for n in names))
    for b in bodies:
        row = f"{b:18s}"
        for n in names:
            r = next(x for x in res if x["body"] == b and x["cmd"] == n)
            if r["fell"] is not None:
                cell = f"FELL {r['fell']:.1f}s"
            elif r["stress"]:
                cell = "ok"
            elif r["track"] is None:
                cell = f"drift {r['side']:.2f}"
            else:
                cell = f"{r['track']:.2f}/{r['side']:.2f}"
            row += f"{cell:>12s}"
        print(row)
    ok = [r for r in res if r["fell"] is None]
    tr = [r["track"] for r in ok if r["track"] is not None]
    print(f"\nsurvived {len(ok)}/{len(res)}   mean track {np.mean(tr) if tr else float('nan'):.2f}"
          f"   (cells: speed along command / asked, then m/s sideways; FELL = s after the command"
          f" started, < 0 = before)   {time.time() - t0:.0f}s")
    return res


def record(cell: int, grid: int, params: dict, cmd, seconds: float, path: str, height: float = 1.0):
    """One walker, one command, saved as a replay for the main viewer (--replay=)."""
    lbl, h, m, _, _ = grid_sizes(grid)[cell]
    p = GaitParams.load()
    p.update(**params)
    wk = Walker(lbl, h, m, params=p, record=True)
    wk.effort = tuned_effort()
    if "feet_effort" in params:
        wk.effort["feet"] = float(params["feet_effort"])
    wk.height_cmd = height
    settle = settle_time(height)
    wk.env.frames = []
    wk.env._record()
    n = int((settle + seconds) / wk.env.dt)
    for _ in range(n):
        wk.step(cmd if wk.t >= settle else (0.0, 0.0, 0.0, 0.0))
        if wk.fallen_at is not None and wk.t > wk.fallen_at + 1.0:
            break
    export_replay(wk.env, wk.env.frames, path, meta={"stage": "walk lab", "wrestler": lbl})
    print(f"{lbl} cmd {cmd}: {'fell at %.2fs' % wk.fallen_at if wk.fallen_at else 'walked'} -> {path}")


# ---------------------------------------------------------------------- server
class Lab:
    """The grid of walkers, all taking the same command. `cells` limits it to some
    grid cells (one ParallelLab shard)."""

    def __init__(self, grid: int, params: GaitParams, cells: list[int] | None = None):
        self.params = params
        self.grid = grid
        sizes = grid_sizes(grid)
        n = max(r for *_, r, _ in sizes) + 1
        self.walkers = []
        for i, (lbl, h, m, r, c) in enumerate(sizes):
            if cells is not None and i not in cells:
                continue
            home = ((c - (n - 1) / 2) * SPACING, ((n - 1) / 2 - r) * SPACING)
            wk = Walker(lbl, h, m, home, params)
            wk.effort = tuned_effort()
            wk.cell = (r, c)
            self.walkers.append(wk)
        self.cmd = np.zeros(3)
        self.auto_reset = 1.5     # s after a fall

    def setup_msg(self) -> dict:
        return {"type": "setup", "dt": self.walkers[0].env.dt, "params": self.params.as_dict(),
                "effort": self.walkers[0].effort, "height": self.walkers[0].height_cmd,
                "walkers": [{"label": wk.label, "height": wk.height, "mass": wk.mass, "cell": wk.cell,
                             "home": _pos([*wk.home, 0.0]), **wk.geometry()} for wk in self.walkers]}

    def centre(self) -> np.ndarray:
        up = [wk for wk in self.walkers if wk.fallen_at is None] or self.walkers
        return np.mean([wk.env.data.xpos[wk.w.b["pelvis"]][:2] - wk.home for wk in up], axis=0)

    def reset(self, which=None, keep_place=True):
        c = self.centre() if keep_place else np.zeros(2)
        for wk in self.walkers:
            if which is None or wk is which:
                wk.reset(wk.home + c)
                if which is None:
                    wk.falls = 0

    def handle(self, msg: dict):
        if "cmd" in msg:
            c = np.clip(np.array(msg["cmd"], dtype=float).ravel()[:3], -1, 1)
            c[0] = float(np.clip(msg["cmd"][0], -1, GaitParams.c_top))     # (forward: the speed range)
            self.cmd = np.zeros(3)
            self.cmd[:len(c)] = c
        if "params" in msg:
            self.params.update(**msg["params"])
        if "effort" in msg:
            for wk in self.walkers:
                wk.effort.update({k: float(v) for k, v in msg["effort"].items() if k in wk.effort})
        if "height" in msg:
            for wk in self.walkers:
                wk.height_cmd = float(np.clip(msg["height"], 0.5, 1.1))
        if "sprint" in msg:
            for wk in self.walkers:
                wk.sprint = float(np.clip(msg["sprint"], 0.0, 1.0))
        if msg.get("reset"):
            self.reset(keep_place=msg.get("keep_place", False))
        if "push" in msg:
            for wk in self.walkers:
                if wk.fallen_at is None:
                    wk.shove(msg["push"])

    def tick(self) -> dict:
        for wk in self.walkers:
            wk.step(self.cmd)
            if wk.fallen_at is not None and wk.t - wk.fallen_at > self.auto_reset:
                falls = wk.falls + 1
                self.reset(wk)
                wk.falls = falls
        return {"type": "frame", "t": round(self.walkers[0].t, 3), "cmd": self.cmd.tolist(),
                "walkers": [{**wk.frame(), "m": wk.metrics()} for wk in self.walkers]}


def _shard_main(conn, grid: int, params: dict, cells: list[int]):
    p = GaitParams()
    p.update(**params)
    lab = Lab(grid, p, cells)
    conn.send(lab.setup_msg()["walkers"])
    while True:
        msgs = conn.recv()
        if msgs is None:
            return
        for m in msgs:
            lab.handle(m)
        conn.send(lab.tick()["walkers"])


class ParallelLab:
    """Lab's interface, with the walkers split over `procs` worker processes
    (round robin over the grid), each stepping its share every tick."""

    def __init__(self, grid: int, params: GaitParams, procs: int):
        import multiprocessing as mp
        self.params, self.grid = params, grid
        n = len(grid_sizes(grid))
        procs = max(1, min(procs, n))
        self.cells = [list(range(i, n, procs)) for i in range(procs)]
        self.conns, self.procs = [], []
        for cells in self.cells:
            a, b = mp.Pipe()
            pr = mp.Process(target=_shard_main, args=(b, grid, params.as_dict(), cells), daemon=True)
            pr.start()
            self.conns.append(a)
            self.procs.append(pr)
        self.walkers_setup = [None] * n
        for cells, c in zip(self.cells, self.conns):
            for i, w in zip(cells, c.recv()):
                self.walkers_setup[i] = w
        self.cmd = np.zeros(3)
        self.height = 1.0
        self.pending: list[dict] = []
        self.t = 0.0
        self.dt = None

    def setup_msg(self) -> dict:
        return {"type": "setup", "dt": 0.02, "params": self.params.as_dict(), "effort": tuned_effort(),
                "height": self.height, "walkers": self.walkers_setup}

    def handle(self, msg: dict):
        if "cmd" in msg:
            c = np.clip(np.array(msg["cmd"], dtype=float).ravel()[:3], -1, 1)
            c[0] = float(np.clip(msg["cmd"][0], -1, GaitParams.c_top))     # (forward: the speed range)
            self.cmd = np.zeros(3)
            self.cmd[:len(c)] = c
        if "params" in msg:
            self.params.update(**msg["params"])
        if "height" in msg:
            self.height = float(np.clip(msg["height"], 0.5, 1.1))
        self.pending.append(msg)

    def reset(self, which=None, keep_place=True):
        self.pending.append({"reset": True, "keep_place": keep_place})

    def tick(self) -> dict:
        msgs = self.pending + [{"cmd": self.cmd.tolist()}]
        self.pending = []
        for c in self.conns:
            c.send(msgs)
        out = [None] * len(self.walkers_setup)
        for cells, c in zip(self.cells, self.conns):
            for i, w in zip(cells, c.recv()):
                out[i] = w
        self.t += 0.02
        return {"type": "frame", "t": round(self.t, 3), "cmd": self.cmd.tolist(), "walkers": out}

    def close(self):
        for c in self.conns:
            try:
                c.send(None)
            except (BrokenPipeError, OSError):
                pass
        for pr in self.procs:
            pr.join(timeout=2)


def make_lab(grid: int, params: GaitParams, procs: int):
    return ParallelLab(grid, params, procs) if procs > 1 and grid > 1 else Lab(grid, params)


def serve(grid: int, port: int, params: GaitParams, once: bool = False, procs: int = 1):
    lab = make_lab(grid, params, procs)
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", port))
    srv.listen(1)
    print(f"walk lab: {len(lab.setup_msg()['walkers'])} walkers, listening on 127.0.0.1:{port}", flush=True)
    while True:
        conn, _ = srv.accept()
        conn.setblocking(False)
        print("viewer connected", flush=True)
        lab.reset(keep_place=False)
        buf = b""
        try:
            conn.sendall((json.dumps(_wire(lab.setup_msg()), separators=(",", ":"), allow_nan=False) + "\n").encode())
            dt = 0.02
            next_t = time.perf_counter()
            while True:
                try:
                    chunk = conn.recv(65536)
                    if chunk == b"":
                        raise ConnectionResetError
                    buf += chunk
                except BlockingIOError:
                    pass
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    if line.strip():
                        msg = json.loads(line)
                        if msg.get("quit"):
                            conn.close()
                            if hasattr(lab, "close"):
                                lab.close()
                            return
                        if "grid" in msg and int(msg["grid"]) != lab.grid:
                            cmd = lab.cmd
                            hgt = lab.height if hasattr(lab, "height") else lab.walkers[0].height_cmd
                            if hasattr(lab, "close"):
                                lab.close()
                            lab = make_lab(int(msg["grid"]), params, procs)
                            lab.cmd = cmd
                            lab.handle({"height": hgt})
                            conn.setblocking(True)
                            conn.sendall((json.dumps(_wire(lab.setup_msg()), separators=(",", ":"), allow_nan=False) + "\n").encode())
                            conn.setblocking(False)
                            next_t = time.perf_counter()
                        lab.handle(msg)
                frame = lab.tick()
                conn.setblocking(True)
                conn.sendall((json.dumps(_wire(frame), separators=(",", ":"), allow_nan=False) + "\n").encode())
                conn.setblocking(False)
                next_t += dt
                lag = next_t - time.perf_counter()
                if lag > 0:
                    time.sleep(lag)
                elif lag < -0.5:          # can't keep up: run slow rather than spiral
                    next_t = time.perf_counter()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, OSError):
            try:
                print("viewer disconnected", flush=True)
            except OSError:
                pass
            if once:
                if hasattr(lab, "close"):
                    lab.close()
                return


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--eval", action="store_true")
    ap.add_argument("--serve", action="store_true")
    ap.add_argument("--grid", type=int, default=3, choices=(1, 3, 5))
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--seconds", type=float, default=8.0)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--only", default="", help="comma-separated command names (eval)")
    ap.add_argument("--record", default="", help="save one walk as a replay to this path")
    ap.add_argument("--cmd", default="1,0", help="forward,left[,turn] for --record (forward up to c_top)")
    ap.add_argument("--run", action="store_true", help="--eval: the runs (RUN_COMMANDS, RUN_STRESS)")
    ap.add_argument("--cell", type=int, default=0, help="grid cell for --record")
    ap.add_argument("--procs", type=int, default=max(1, min(5, (os.cpu_count() or 2) // 3)),
                    help="--serve: worker processes the walkers are split over")
    ap.add_argument("--once", action="store_true", help="--serve: exit when the viewer disconnects")
    ap.add_argument("--set", nargs="*", default=[], help="gait params, e.g. lift=0.06 place=0")
    ap.add_argument("--height", default="1", help="hip height x standing: a comma list for --eval, else one value")
    args = ap.parse_args()
    heights = [float(x) for x in args.height.split(",")]
    params = {}
    for kv in args.set:
        k, v = kv.split("=")
        params[k] = float(v)
    if args.record:
        record(args.cell, args.grid, params, tuple(float(x) for x in args.cmd.split(",")), args.seconds, args.record,
               heights[0])
    elif args.serve:
        p = GaitParams.load()
        p.update(**params)
        serve(args.grid, args.port, p, args.once, args.procs)
    else:
        evaluate(args.grid, params, args.seconds, args.workers, [s for s in args.only.split(",") if s] or None,
                 heights, args.run)


if __name__ == "__main__":
    main()
