"""Hang watch: progress beats from train.py, stack dumps when it stops moving, and a watchdog for the ladder.

2026-12-16: a ladder chunk's train.py printed "workers: ..." at 12:13 and then nothing for five hours (it was
blocked starting its worker processes, `RolloutVecEnv.__init__`'s first Pipe.recv(), which has no timeout), and
nothing noticed: its process was alive, so the ladder waited and the viewer showed "training". Three pieces:

- `Beat` (train.py): `<run>/heartbeat.json` ({"pid", "t", "phase", "steps"}) rewritten as the chunk moves on
  (startup phases, then every rollout step, at most every `EVERY` s). The beat comes from the main thread's own
  progress, never a timer thread, so a stuck main thread stops it.
  It also arms `faulthandler.dump_traceback_later`, re-armed on each beat: if no beat comes for `DUMP_S`, every
  thread's Python stack goes to `<run>/hang/train_<pid>.txt` (the "where"; the process keeps running).
- `worker_guard()` (sumo/worker_rollouts.py's workers, which inherit `$SUMO_HANG_DIR` from train.py): each command
  a worker runs is armed the same way (`WORKER_DUMP_S`), so a worker stuck inside one (building its envs, a step)
  leaves `hang/worker_<pid>.txt` too.
- `run_watched()` (ladder.py's train_chunk): runs train.py and kills its process tree once the beat is
  `STALL_S` old (default 20 min; `$SUMO_STALL_S`), raising `Hung` (the ladder notes it and runs the chunk again).

Both files also take a fatal crash's Python stacks (`faulthandler.enable`, every thread): on 2026-12-17 rollout
workers died in ntdll with 0xc000070a (STATUS_THREADPOOL_HANDLE_EXCEPTION: a thread-pool wait on a closed handle; three
workers of two A/B arms in one second at 15:29, two of one arm at 17:22) and left nothing to say where.

`stalled()` is what live.py reports to the viewer (live_status.json "stalled": the header's hung icon), from
`WARN_S` (10 min) on: the run's trainer alive but its beat that old, or a ladder alive whose own beat
(ladder_pid.beat(), each log line and while it watches a chunk) is `LADDER_WARN_S` old with no chunk running.

Normal beats: ~every rollout (~20 s on drills_advanced); a PPO update ~30 s; startup (envs, load, first rollout)
~2 min. Nothing in a chunk should go 10 min without one.
"""
from __future__ import annotations

import faulthandler
import json
import os
import subprocess
import sys
import time

BEAT_FILE = "heartbeat.json"
HANG_DIR = "hang"
EVERY = 15.0                                              # s between heartbeat.json writes
DUMP_S = float(os.environ.get("SUMO_HANG_DUMP_S") or 900)     # train.py: no beat this long -> stacks dumped
WORKER_DUMP_S = float(os.environ.get("SUMO_WORKER_DUMP_S") or 600)   # a worker's one command this long -> dumped
STALL_S = float(os.environ.get("SUMO_STALL_S") or 1200)  # ladder: no beat this long -> killed, chunk run again
WARN_S = 600.0                                           # viewer: no beat this long -> "hung"
LADDER_WARN_S = 1800.0                                   # viewer: a ladder with no log line / chunk this long


def _write_json(path: str, d: dict) -> None:
    tmp = path + f".{os.getpid()}.tmp"
    try:
        with open(tmp, "w") as f:
            json.dump(d, f)
        os.replace(tmp, path)
    except OSError:
        pass                   # a nicety: never stop training for it


def _drop_empty(d: str) -> None:
    """Remove empty dump files in `d` (left by processes that exited or were killed without hanging), and `d`
    itself if that empties it."""
    try:
        for n in os.listdir(d):
            p = os.path.join(d, n)
            try:
                if os.path.getsize(p) == 0:
                    os.remove(p)
            except OSError:
                pass
        if not os.listdir(d):
            os.rmdir(d)
    except OSError:
        pass


class Beat:
    """train.py's heartbeat. `beat(phase, steps)` from the main thread as it moves on; `close()` at a clean end."""

    def __init__(self, run_dir: str):
        self.path = os.path.join(run_dir, BEAT_FILE)
        self.dir = os.path.join(run_dir, HANG_DIR)
        _drop_empty(self.dir)
        os.makedirs(self.dir, exist_ok=True)
        os.environ["SUMO_HANG_DIR"] = self.dir    # spawned workers inherit it (worker_guard)
        self.dump = open(os.path.join(self.dir, f"train_{os.getpid()}.txt"), "w")
        faulthandler.enable(file=self.dump, all_threads=True)    # a fatal crash's stacks too
        self.last = 0.0
        self.phase = ""
        self.beat("start", force=True)

    def beat(self, phase: str | None = None, steps: int | None = None, force: bool = False) -> None:
        now = time.time()
        if phase is not None and phase != self.phase:
            self.phase, force = phase, True
        if not force and now - self.last < EVERY:
            return
        self.last = now
        faulthandler.dump_traceback_later(DUMP_S, repeat=False, file=self.dump, exit=False)
        d = {"pid": os.getpid(), "t": now, "phase": self.phase}
        if steps is not None:
            d["steps"] = int(steps)
        _write_json(self.path, d)

    def close(self) -> None:
        faulthandler.cancel_dump_traceback_later()
        self.beat("done", force=True)
        faulthandler.cancel_dump_traceback_later()
        faulthandler.disable()
        try:
            self.dump.close()
        except OSError:
            pass
        _drop_empty(self.dir)


def beat_callback(beat: Beat):
    """An SB3 callback beating once a step (throttled to EVERY), at each rollout's start and end."""
    from stable_baselines3.common.callbacks import BaseCallback

    class _BeatCallback(BaseCallback):
        def _on_rollout_start(self) -> None:
            beat.beat("rollout", self.num_timesteps)

        def _on_step(self) -> bool:
            beat.beat("rollout", self.num_timesteps)
            return True

        def _on_rollout_end(self) -> None:
            beat.beat("update", self.num_timesteps)    # the PPO update comes next

    return _BeatCallback()


class worker_guard:
    """In a rollout worker: `with guard:` round each command dumps this process's stacks to
    `$SUMO_HANG_DIR/worker_<pid>.txt` if the command runs past WORKER_DUMP_S. A no-op without the variable."""

    def __init__(self):
        d = os.environ.get("SUMO_HANG_DIR")
        self.f = None
        if d and os.path.isdir(d):
            try:
                self.f = open(os.path.join(d, f"worker_{os.getpid()}.txt"), "w")
            except OSError:
                self.f = None
        if self.f is not None:
            faulthandler.enable(file=self.f, all_threads=True)    # a fatal crash's stacks too

    def busy(self) -> None:
        """A command starts: armed."""
        if self.f is not None:
            faulthandler.dump_traceback_later(WORKER_DUMP_S, repeat=False, file=self.f, exit=False)

    def idle(self) -> None:
        """Waiting for the next command (as long as the parent likes): disarmed."""
        if self.f is not None:
            faulthandler.cancel_dump_traceback_later()

    def __enter__(self):
        self.busy()
        return self

    def __exit__(self, *exc):
        self.idle()
        return False

    def close(self) -> None:
        if self.f is None:
            return
        faulthandler.cancel_dump_traceback_later()
        faulthandler.disable()
        path = self.f.name
        try:
            self.f.close()
            if os.path.getsize(path) == 0:
                os.remove(path)
        except OSError:
            pass
        self.f = None


def read_beat(run_dir: str) -> dict | None:
    try:
        with open(os.path.join(run_dir, BEAT_FILE)) as f:
            d = json.load(f)
        return d if isinstance(d, dict) and "t" in d else None
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------------- the ladder's watchdog
class Hung(RuntimeError):
    """train.py made no progress for `age` s (last beat `phase`) and was killed; `dumps`: its stack files."""

    def __init__(self, phase: str, age: float, dumps: list[str]):
        self.phase, self.age, self.dumps = phase, age, dumps
        super().__init__(f"no progress for {age / 60:.0f} min (last: {phase or 'never beat'})")


def kill_tree(proc: subprocess.Popen) -> None:
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        import signal
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            proc.kill()
    try:
        proc.wait(timeout=60)
    except subprocess.TimeoutExpired:
        pass


def dumps_in(run_dir: str) -> list[str]:
    """The non-empty stack dumps in `run_dir`/hang."""
    d = os.path.join(run_dir, HANG_DIR)
    try:
        return sorted(os.path.join(d, n) for n in os.listdir(d) if os.path.getsize(os.path.join(d, n)) > 0)
    except OSError:
        return []


def run_watched(cmd: list[str], run_dir: str, stall_s: float = STALL_S, poll: float = 10.0, on_poll=None,
                **popen) -> int:
    """subprocess.run(cmd, check=True) for a train.py writing its beat into `run_dir`, killing its process tree
    and raising Hung once the beat (or, before the first, the launch) is `stall_s` old. `on_poll()` each poll
    (the ladder's own beat)."""
    t0 = time.time()
    if sys.platform != "win32":
        popen.setdefault("start_new_session", True)    # killpg takes the workers too
    proc = subprocess.Popen(cmd, **popen)
    # the newest beat seen so far, kept across polls: a read can fail (on Windows, open while train.py's
    # os.replace swaps the file in) and that must not count as "never beat". 2026-12-24 21:49: one failed read
    # 122 min into a healthy carry chunk took its age from the launch and killed it.
    seen = None
    try:
        while True:
            try:
                code = proc.wait(timeout=poll)
                break
            except subprocess.TimeoutExpired:
                pass
            if on_poll:
                on_poll()
            b = read_beat(run_dir)
            if b and b.get("pid") is not None and float(b["t"]) >= t0 - 5 and \
                    (seen is None or float(b["t"]) >= float(seen["t"])):
                seen = b
            age = time.time() - (float(seen["t"]) if seen else t0)
            if age > stall_s:
                time.sleep(2)                  # (a dump the stall's own watchdog may be writing)
                b = read_beat(run_dir)         # one last look: a beat may have just landed
                if b and b.get("pid") is not None and float(b["t"]) >= t0 - 5 and \
                        time.time() - float(b["t"]) <= stall_s:
                    seen = b
                    continue
                kill_tree(proc)
                raise Hung(str(seen.get("phase", "")) if seen else "", age, dumps_in(run_dir))
    except BaseException:
        if proc.poll() is None:
            kill_tree(proc)
        raise
    if code:
        raise subprocess.CalledProcessError(code, cmd)
    return code


# ---------------------------------------------------------------------- what the viewer hears
def stalled(training_runs: list[str], ladder_run: str | None) -> list[dict]:
    """Runs whose trainer is alive but silent past WARN_S, and a ladder silent past LADDER_WARN_S with no chunk
    running: [{"run", "phase", "since"}] ("since": the last beat's time, for the viewer to count from)."""
    from sumo import ladder_pid, run_dirs
    out = []
    now = time.time()
    for run in training_runs:
        for base in (run_dirs.LIVE, run_dirs.RUNS):
            d = os.path.join(base, run)
            if os.path.exists(os.path.join(d, ladder_pid.TRAINER_FILE)):
                b = read_beat(d)
                if b is None:
                    break                      # a trainer from before beats (or none yet): can't tell
                try:
                    with open(os.path.join(d, ladder_pid.TRAINER_FILE)) as f:
                        pid = json.load(f).get("pid")
                except (OSError, ValueError):
                    pid = None
                if b.get("pid") != pid:
                    break                      # the beat is an earlier chunk's: this one hasn't beaten yet
                if now - float(b["t"]) > WARN_S:
                    out.append({"run": run, "phase": str(b.get("phase", "")), "since": float(b["t"])})
                break
    if ladder_run is not None and not any(r == ladder_run for r in training_runs):
        t = ladder_pid.last_beat()
        if t is not None and now - t > LADDER_WARN_S:
            out.append({"run": ladder_run or "ladder", "phase": "ladder", "since": t})
    return out
