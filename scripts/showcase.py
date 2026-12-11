"""Policy showcase: a trained policy driven live by a person, for
godot_viewer/policy_showcase.tscn (keys, gamepad or on-screen controls).

    python scripts/showcase.py --serve [--mode play|rung] [--run median_crouch_walk] [--which best] [--stage NAME] [--port 8766]
    python scripts/showcase.py --check [--mode ...] [--run ...] [--which ...] [--stage ...]
    python scripts/showcase.py --list

Two modes. "play" (the default): the policy driven like a game character, whatever
its rung (sumo/controls.py PlayControls: twin stick, camera-relative walk, sprint,
crouch, face the camera's way), in crouch_walk, whose command carries a velocity, a
facing and a hip height; for any policy that trained crouch_walk (its own rung or
rehearsed). "rung": the policy in a stage it trained on, asked what that stage asks.

Which policy: --run / --which, by default the ladder's current rung (best.zip, or
latest.zip before there is one), as scripts/live.py picks it. The viewer can
switch to any run's best or latest weights, and to any stage the policy
trained on (its own rung, or one it rehearsed), live.

What a person can ask for depends on the stage the policy runs in, not on the
policy: sumo/controls.py has one adapter per stage family (nothing / walk +
turn / walk + turn + hip height) that sends the viewer a schema of its
controls and writes the inputs into the stage's command. The policy sees them
where training put them; stages the policy never trained on aren't offered.

The wrestler is the run's own body. It runs at real time (50 Hz control). A
fall resets after 1.5 s; weights that change on disk (latest.zip every 250k
training steps) are picked up without a reset.

--serve: the scene starts this itself (.venv, --log runs/showcase_server.log) if
nothing is listening on the port, and stops it on exit; scripts/showcase.ps1 runs
both with the server in the terminal, so its output shows there. Protocol, one JSON object per line:
  server -> viewer  {"type": "setup", "replay": a one-frame replay (sumo/replay.py,
                    for the viewer's bodies, faces, ground), "controls": schema,
                    "policy": {...}, "stages": [...], "policies": [...]}
                    {"type": "frame", "t", "p", "q", "m": readouts}
                    {"type": "policy", ...} when the weights reload
  viewer -> server  {"inputs": {id: value}}, {"shove": [fwd, left]} (x body
                    weight, 0.15 s, heading frame), {"reset": true},
                    {"load": {"run", "which", "stage"}}, {"quit": true}
--check: a scripted drive (stand, walk each way, turn, crouch, ...) headless,
printing how each part went, e.g. after a new rung, before showing it off.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import socket
import sys
import tempfile
import time

# --log PATH: everything this prints, tracebacks included, goes to PATH (the scene starts
# the server with no console and shows the log's last line if it exits). First, so an
# import error is caught too.
if "--log" in sys.argv[:-1]:
    _log = open(sys.argv[sys.argv.index("--log") + 1], "w", buffering=1, encoding="utf-8")
    sys.stdout = sys.stderr = _log

import numpy as np  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from sumo import run_dirs  # noqa: E402
from sumo.body import pelvis_height  # noqa: E402
from sumo.controls import PlayControls, controls_for  # noqa: E402
from sumo.replay import _pos, _quat, export_replay  # noqa: E402
from sumo.runs import current_ladder_run, parse_ok, run_info, run_spec  # noqa: E402

RESET_AFTER = 1.5          # s after a fall
PLAY_STAGE = "crouch_walk"  # play mode's stage: velocity, facing and hip height all in its command
MODES = ("play", "rung")
SHOVE_TIME = 0.15          # s


def list_policies() -> list[dict]:
    """Every run's best / latest weights: live runs first, then newest first."""
    out = []
    for z in glob.glob(os.path.join(run_dirs.RUNS, "*", "*.zip")) + glob.glob(os.path.join(run_dirs.LIVE, "*", "*.zip")):
        which = os.path.splitext(os.path.basename(z))[0]
        run = os.path.basename(os.path.dirname(z))
        if which not in ("best", "latest") or not parse_ok(run):
            continue
        wrestler, stage, _ = run_spec(run)     # (one-offs by their run_info.json)
        mt = os.path.getmtime(z)
        out.append({"run": run, "which": which, "stage": stage, "wrestler": wrestler or "median",
                    "live": run_dirs.is_live(run), "saved": time.strftime("%Y-%m-%d %H:%M", time.localtime(mt)),
                    "mtime": mt})
    out.sort(key=lambda p: (not p["live"], -p["mtime"]))
    return out


def default_policy() -> tuple[str, str]:
    run = current_ladder_run()
    if run and parse_ok(run):
        d = run_dirs.path(run)
        for which in ("best", "latest"):
            if os.path.exists(os.path.join(d, which + ".zip")):
                return run, which
    pol = list_policies()
    if not pol:
        raise SystemExit("no trained policies under runs/")
    return pol[0]["run"], pol[0]["which"]


def stages_for(stage: str, run: str | None = None) -> list[str]:
    """The stages a policy of `stage`'s rung trained on: its own, then what it rehearsed
    (the run's run_info.json, which has the whole list, else the ladder rung's own)."""
    import ladder
    info = run_info(run) if run else None
    if info and info.get("rehearse"):
        rehearsed = [s for s in str(info["rehearse"]).split(",") if s]
    else:
        rehearsed = ladder.BY_STAGE.get(stage, {}).get("rehearse", [])
    return [stage] + [s for s in rehearsed if s != stage]


class Session:
    """One policy driving one wrestler in one stage, with a person's inputs."""

    def __init__(self, run: str, which: str = "best", stage: str | None = None, mode: str = "play"):
        from sumo import roster
        from sumo.env import SumoEnv
        from sumo.opponent import FrozenPolicy
        from sumo.wrestler import gait_params
        self.run, self.which = run, which
        self.wrestler, self.own_stage, _ = run_spec(run)
        trained = stages_for(self.own_stage, self.run)
        self.mode_note = ""
        if mode == "play" and PLAY_STAGE not in trained:
            self.mode_note = f"play mode needs a policy that trained {PLAY_STAGE}: showing its rung"
            mode = "rung"
        self.mode = mode
        if mode == "play":
            self.stage_name = PLAY_STAGE
        else:
            self.stage_name = stage if stage in trained else self.own_stage
        self.zip = os.path.join(run_dirs.path(run), which + ".zip")
        if not os.path.exists(self.zip):
            raise FileNotFoundError(self.zip)
        self.policy = FrozenPolicy(self.zip)
        self.mtime = os.path.getmtime(self.zip)
        self._FrozenPolicy = FrozenPolicy
        athletes = [roster.resolve_athlete(self.wrestler)] if self.wrestler else None
        self.env = SumoEnv(self.stage_name, athletes=athletes)
        p = gait_params(reload=True)
        for w in self.env.wrestlers:
            w.gait.p = p
        self.dials = self._own_dials() if mode == "rung" else {}
        if mode == "play":
            self.sprint_top, rate, decel = self._sprint()
            self.controls = PlayControls(self.env.stage, self.env, self.sprint_top, rate, decel)
        else:
            self.sprint_top = None
            self.controls = controls_for(self.env.stage, self.env)
        self.falls = 0
        self.shove = None          # (force world N, s left)
        self.check_t = 0.0
        self.reset()

    def _own_dials(self) -> dict:
        """In its own stage, the run's dials where its training has got to (run_info.json
        and difficulty.json, as live.py shows a run): the speeds, depths and shoves it
        trains at now, so the controls' ranges are those. The run's own body either way, and
        no hand-hold: the showcase is the policy alone."""
        from sumo import difficulty as difficulty_mod
        info = run_info(self.run) if self.stage_name == self.own_stage else None
        dials = difficulty_mod.parse_dials((info or {}).get("dials") or "")
        if not dials:
            return {}
        state = difficulty_mod.load(run_dirs.path(self.run)) or {}
        vals = difficulty_mod.dial_values(dials, float(state.get("difficulty", 0.0)))
        vals = {k: v for k, v in vals.items() if k not in ("body", "hand_hold")}
        if vals:
            self.env.set_dials(vals)
        st = self.env.stage
        return {k: round(float(getattr(st, a)), 3) for k, a in st.DIALS.items() if hasattr(st, a)}

    def _sprint(self) -> tuple[float | None, float, float]:
        """Play mode's sprint: the run rung's top speed for this body, and its rise rate
        and deceleration (m/s^2), at the run's dials where its training has got to if this
        is the run's own policy, at full if it only rehearsed it; top None (the walk's)
        if it never trained to run."""
        from sumo.stages import Run
        if "run" not in stages_for(self.own_stage, self.run):
            return None, 1.0, Run.decel
        from sumo import difficulty as difficulty_mod
        run = Run()
        info = run_info(self.run) if self.own_stage == "run" else None
        dials = difficulty_mod.parse_dials((info or {}).get("dials") or "")
        if dials:
            state = difficulty_mod.load(run_dirs.path(self.run)) or {}
            vals = difficulty_mod.dial_values(dials, float(state.get("difficulty", 0.0)))
            for k in ("speed", "accel"):
                if k in vals:
                    run.set_dial(k, vals[k])
        return float(run.top_speed(self.env)), float(run.rise_rate(self.env)), float(run.decel)

    # ------------------------------------------------------------------ episode
    def reset(self):
        env = self.env
        self.controls.prepare(env)
        self.obs, _ = env.reset(seed=int(time.time() * 1000) % 1_000_000)
        self.controls.begin(env)
        self.obs = env.observe(0)
        self.fallen_at = None
        self.v_smooth = np.zeros(2)
        w = env.me
        self.z_ref = pelvis_height(w.k, w.mods)

    def handle(self, msg: dict):
        if "inputs" in msg and isinstance(msg["inputs"], dict):
            self.controls.set_inputs(msg["inputs"])
        if "shove" in msg:
            self.push(msg["shove"])
        if msg.get("reset"):
            self.reset()

    def push(self, f_heading, seconds: float = SHOVE_TIME):
        """Shove the hips with `f_heading` (x body weight, heading frame: forward, left)."""
        if self.fallen_at is not None:
            return
        w = self.env.me
        _, Rh, _ = w.heading(self.env.data)
        f = np.asarray(list(f_heading)[:2], float) * w.body.mass * 9.81
        self.shove = (Rh[:2, :2] @ f, seconds)

    def step(self):
        env, d, w = self.env, self.env.data, self.env.me
        self.controls.apply(env)
        self.obs = env.observe(0)            # the command as just set
        pel = w.b["pelvis"]
        if self.shove is not None:
            d.xfrc_applied[pel, :2] = self.shove[0]
        a = self.controls.shape_action(env, env.drive(0, self.policy, self.obs))
        self.obs, _, term, _, info = env.step(a)
        if self.shove is not None:
            left = self.shove[1] - env.dt
            self.shove = (self.shove[0], left) if left > 0 else None
            if self.shove is None:
                d.xfrc_applied[pel, :3] = 0.0
        # the stage's verdict (it knows what may touch the clay: shikiri_rise's fists)
        if self.fallen_at is None and info.get("fell"):
            self.fallen_at = env.t
            self.falls += 1
        a = min(1.0, env.dt / 0.5)
        _, Rh, _ = w.heading(d)
        v = Rh[:2, :2].T @ d.subtree_linvel[pel][:2]
        self.v_smooth += a * (v - self.v_smooth)
        if self.fallen_at is not None and env.t - self.fallen_at > RESET_AFTER:
            self.reset()

    def reload_if_changed(self) -> bool:
        """New weights on disk (training saved): load them in place. True if it did."""
        try:
            mt = os.path.getmtime(self.zip)
        except OSError:
            return False
        if mt == self.mtime:
            return False
        try:
            self.policy = self._FrozenPolicy(self.zip)
        except Exception:                   # caught mid-save: next time
            return False
        self.mtime = mt
        return True

    # ------------------------------------------------------------------ messages
    def policy_info(self) -> dict:
        from sumo.train_info import _num_timesteps
        try:
            steps = int(_num_timesteps(self.zip))
        except Exception:
            steps = None
        return {"run": self.run, "which": self.which, "stage": self.stage_name, "own_stage": self.own_stage,
                "mode": self.mode, "sprint_top": self.sprint_top,
                "wrestler": self.wrestler or "median", "live": run_dirs.is_live(self.run), "dials": self.dials,
                "saved": time.strftime("%Y-%m-%d %H:%M", time.localtime(self.mtime)), "steps": steps}

    def setup_msg(self) -> dict:
        """A fresh episode, and the setup for it (its first frame recorded, so the
        replay carries the faces too)."""
        env = self.env
        env.record = True
        self.reset()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "x.json")
            export_replay(env, env.frames, path, meta={"stage": self.stage_name, "showcase": True,
                                                       "model": os.path.relpath(self.zip, ROOT)})
            with open(path) as fh:
                replay = json.load(fh)
        env.record = False
        env.frames = []
        return {"type": "setup", "dt": env.dt, "replay": replay, "controls": self.controls.schema(),
                "inputs": self.controls.inputs, "policy": self.policy_info(),
                "stages": stages_for(self.own_stage, self.run), "policies": list_policies(), "mode": self.mode,
                "modes": list(MODES) if PLAY_STAGE in stages_for(self.own_stage, self.run) else ["rung"]}

    def frame(self) -> dict:
        env, d, w = self.env, self.env.data, self.env.me
        _, Rh, yaw = w.heading(d)
        up = d.xmat[w.b["chest"]].reshape(3, 3)[:, 2]
        st = self.controls.status(env)
        v_cmd = np.asarray(st.get("v_cmd", [0.0, 0.0]), float)
        cmd_w = st["v_cmd_w"] if "v_cmd_w" in st else Rh[:2, :2] @ v_cmd
        m = {"height": round(float(d.xpos[w.b["pelvis"]][2] / self.z_ref), 3),
             "tilt": round(float(np.degrees(np.arccos(np.clip(up[2], -1, 1)))), 1),
             "v": [round(float(x), 3) for x in self.v_smooth],
             "fallen": self.fallen_at is not None, "falls": self.falls,
             "effort": round(float(w.muscles.avg_effort), 3), "stamina": round(float(w.muscles.body_stamina), 3),
             "vel_w": _pos([*(Rh[:2, :2] @ self.v_smooth), 0.0]), "cmd_w": _pos([*cmd_w, 0.0]),
             "pelvis": _pos(d.xpos[w.b["pelvis"]]), **st}
        return {"type": "frame", "t": round(env.t, 3), "p": [_pos(p) for p in d.xpos[1:]],
                "q": [_quat(q) for q in d.xquat[1:]], "m": m}


def _wire(x):
    """`x` made safe for the viewer's JSON parser, which rejects NaN / inf (the
    lifted time limit is one): such floats become None."""
    if isinstance(x, dict):
        return {k: _wire(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_wire(v) for v in x]
    if isinstance(x, float) and not np.isfinite(x):
        return None
    return x


def _send(conn, obj):
    conn.setblocking(True)
    conn.sendall((json.dumps(_wire(obj), separators=(",", ":"), allow_nan=False) + "\n").encode())
    conn.setblocking(False)


def serve(run: str, which: str, stage: str | None, port: int, once: bool, mode: str = "play"):
    import torch
    torch.set_num_threads(1)
    ses = Session(run, which, stage, mode)
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", port))
    srv.listen(1)
    if ses.mode_note:
        print(ses.mode_note, flush=True)
    print(f"showcase: {ses.run} {ses.which} in {ses.stage_name} ({ses.mode}), listening on 127.0.0.1:{port}", flush=True)
    while True:
        conn, _ = srv.accept()
        print("viewer connected", flush=True)
        buf = b""
        try:
            _send(conn, ses.setup_msg())
            if ses.mode_note:
                _send(conn, {"type": "note", "text": ses.mode_note})
            dt = ses.env.dt
            next_t = time.perf_counter()
            last_check = time.time()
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
                    if not line.strip():
                        continue
                    msg = json.loads(line)
                    if msg.get("quit"):
                        conn.close()
                        return
                    if isinstance(msg.get("load"), dict):
                        L = msg["load"]
                        try:
                            new = Session(L.get("run", ses.run), L.get("which", ses.which), L.get("stage"),
                                          L.get("mode", ses.mode))
                        except Exception as e:      # keep the old one running
                            _send(conn, {"type": "note", "text": f"couldn't load: {e.__class__.__name__}: {e}"})
                        else:
                            new.controls.set_inputs({k: v for k, v in ses.controls.inputs.items()
                                                     if k == "height"})
                            ses = new
                            print(f"loaded {ses.run} {ses.which} in {ses.stage_name} ({ses.mode})", flush=True)
                            _send(conn, ses.setup_msg())
                            if ses.mode_note:
                                _send(conn, {"type": "note", "text": ses.mode_note})
                            next_t = time.perf_counter()
                        continue
                    ses.handle(msg)
                ses.step()
                _send(conn, ses.frame())
                if time.time() - last_check > 3.0:
                    last_check = time.time()
                    if ses.reload_if_changed():
                        print(f"{time.strftime('%H:%M:%S')}  reloaded {ses.zip}", flush=True)
                        _send(conn, {"type": "policy", **ses.policy_info()})
                next_t += dt
                lag = next_t - time.perf_counter()
                if lag > 0:
                    time.sleep(lag)
                elif lag < -0.5:          # can't keep up: run slow rather than spiral
                    next_t = time.perf_counter()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, OSError):
            print("viewer disconnected", flush=True)
            if once:
                return


# ---------------------------------------------------------------------- check
# (seconds, inputs) per part; each part's inputs hold for its length
DRIVE = [("stand", 2.0, {}), ("forward", 4.0, {"move": [1, 0]}), ("half forward", 3.0, {"move": [0.5, 0]}),
         ("back", 4.0, {"move": [-1, 0]}), ("left", 3.0, {"move": [0, 1]}), ("right", 3.0, {"move": [0, -1]}),
         ("turn left", 4.0, {"turn": 1}), ("turn right", 4.0, {"turn": -1}),
         ("fwd + turn", 4.0, {"move": [1, 0], "turn": 0.6}), ("crouch 0.8", 4.0, {"height": 0.8}),
         ("crouch walk", 4.0, {"move": [0.8, 0], "height": 0.8}), ("deep 0.7", 4.0, {"height": 0.7}),
         ("rise", 3.0, {"height": 1.0}), ("still", 2.0, {})]


# play mode: (name, seconds, inputs); "cam" is the camera's yaw relative to the wrestler's
# facing at the start (degrees), so "back" with the camera turned round walks backward
PLAY_DRIVE = [("stand", 2.0, {}), ("forward", 4.0, {"move": [1, 0]}),
              ("cam behind: back", 4.0, {"move": [1, 0], "cam": 180}),
              ("strafe left", 3.0, {"move": [0, 1]}), ("strafe right", 3.0, {"move": [0, -1]}),
              ("sprint", 4.0, {"move": [1, 0], "sprint": True}),
              ("sprint, cam left", 4.0, {"move": [1, 0], "sprint": True, "cam": 90}),
              ("walk on", 2.0, {"move": [1, 0], "cam": 90}),
              ("face cam right", 4.0, {"face": True, "cam": -90}),
              ("crouch", 4.0, {"crouch": True}), ("crouch walk", 4.0, {"crouch": True, "move": [1, 0], "cam": -90}),
              ("crouch 0.85", 3.0, {"crouch": True, "height": 0.85}),
              ("sprint from crouch", 4.0, {"crouch": True, "move": [1, 0], "sprint": True, "cam": -90}),
              ("stand up", 3.0, {}), ("still", 2.0, {})]


def check_play(ses: "Session"):
    """Drive play mode through PLAY_DRIVE, printing how each part went."""
    c = ses.controls
    print(f"{ses.run} {ses.which}, play mode in {ses.stage_name}; sprint top {c.tops()['sprint']:.2f} m/s, "
          f"rising {c.sprint_rate:.2f} m/s^2")
    print(f"{'part':20s} {'asked m/s':>11s} {'got m/s':>11s} {'face err':>9s} {'turned deg/s':>13s} "
          f"{'hips':>11s}  result")
    yaw0 = ses.env.stage.face_yaw
    for name, secs, inp in PLAY_DRIVE:
        base = {"move": [0, 0], "sprint": False, "face": False, "crouch": False,
                "height": float(ses.env.stage.depth_min)}
        cam = yaw0 + np.radians(inp.get("cam", 0.0))
        ses.controls.set_inputs({**base, **{k: v for k, v in inp.items() if k != "cam"}, "cam": cam})
        falls0 = ses.falls
        vs, hs, yaws = [], [], []
        n = int(secs / ses.env.dt)
        for i in range(n):
            ses.step()
            if ses.fallen_at is not None:
                continue
            if i > n // 3:
                vs.append(ses.v_smooth.copy())
                hs.append(ses.frame()["m"]["height"])
                yaws.append(ses.env.me.heading(ses.env.data)[2])
        st = ses.controls.status(ses.env)
        asked = st["v_cmd"]
        got = np.mean(vs, axis=0) if vs else [np.nan, np.nan]
        turn = np.degrees(np.mean(np.diff(np.unwrap(yaws)))) / ses.env.dt if len(yaws) > 2 else np.nan
        hip = f"{np.mean(hs):.2f}/{st['h_goal']:.2f}" if hs else "-"
        res = "FELL" if ses.falls > falls0 else "ok"
        print(f"{name:20s} {asked[0]:+5.2f},{asked[1]:+5.2f} {got[0]:+5.2f},{got[1]:+5.2f} {st['face_err']:9.0f} "
              f"{turn:13.1f} {hip:>11s}  {res}")
        if ses.falls > falls0:
            ses.reset()
            yaw0 = ses.env.stage.face_yaw
    print(f"falls {ses.falls}")


def check(run: str, which: str, stage: str | None, mode: str = "play"):
    ses = Session(run, which, stage, mode)
    if ses.mode_note:
        print(ses.mode_note)
    if ses.mode == "play":
        return check_play(ses)
    known = {c["id"] for c in ses.controls.schema()}
    print(f"{ses.run} {ses.which} in {ses.stage_name}; controls: {', '.join(known) or 'none'}")
    if ses.dials:
        print("dials (its training now): " + ", ".join(f"{k} {v:g}" for k, v in ses.dials.items()))
    print(f"{'part':14s} {'asked m/s':>11s} {'got m/s':>11s} {'turned deg/s':>13s} {'hips':>11s}  result")
    for name, secs, inp in DRIVE:
        if any(k not in known for k in inp):
            continue
        base = {"move": [0, 0], "turn": 0}
        ses.controls.set_inputs({**base, **inp})
        falls0 = ses.falls
        vs, hs, yaws = [], [], []
        n = int(secs / ses.env.dt)
        for i in range(n):
            ses.step()
            if ses.fallen_at is not None:
                continue
            if i > n // 3:
                vs.append(ses.v_smooth.copy())
                hs.append(ses.frame()["m"]["height"])
                yaws.append(ses.env.me.heading(ses.env.data)[2])
        st = ses.controls.status(ses.env)
        asked = st.get("v_cmd", [0, 0])
        got = np.mean(vs, axis=0) if vs else [np.nan, np.nan]
        turn = np.degrees(np.mean(np.diff(np.unwrap(yaws)))) / ses.env.dt if len(yaws) > 2 else np.nan
        hip = f"{np.mean(hs):.2f}/{st['h_goal']:.2f}" if hs and "h_goal" in st else (f"{np.mean(hs):.2f}" if hs else "-")
        res = "FELL" if ses.falls > falls0 else "ok"
        print(f"{name:14s} {asked[0]:+5.2f},{asked[1]:+5.2f} {got[0]:+5.2f},{got[1]:+5.2f} {turn:13.1f} {hip:>11s}  {res}")
        if ses.falls > falls0:
            ses.reset()
    print(f"falls {ses.falls}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--serve", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--run", default=None, help="run folder (default: the ladder's current rung)")
    ap.add_argument("--which", default=None, choices=["best", "latest"])
    ap.add_argument("--stage", default=None, help="rung mode: the stage to run the policy in (its own, or one it rehearsed)")
    ap.add_argument("--mode", default="play", choices=MODES,
                    help="play: driven like a game character (default); rung: what its stage asks")
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--log", default=None, help="write all output (tracebacks too) to this file")
    ap.add_argument("--once", action="store_true", help="--serve: exit when the viewer disconnects")
    args = ap.parse_args()
    if args.list:
        for p in list_policies():
            print(f"{p['run']:32s} {p['which']:7s} {p['saved']}{'  (live)' if p['live'] else ''}")
        return
    run, which = default_policy() if not args.run else (args.run, args.which or "best")
    which = args.which or which
    if args.check:
        check(run, which, args.stage, args.mode)
    else:
        serve(run, which, args.stage, args.port, args.once, args.mode)


if __name__ == "__main__":
    main()
