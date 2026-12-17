"""Is a ladder climb running right now? By its process, not by file times.

ladder.py writes runs/_live/ladder.pid.json when it starts climbing ({"pid",
"started", "run"}: "run" = the rung it's on, updated as it moves up) and removes it
on a clean exit. running() reads the file and checks that the process is still
alive, so a ladder killed outright (no clean exit) counts as stopped at once.
"started" is the process's own start time as the OS reports it, so a later process
that happens to reuse the pid isn't taken for the ladder.

No psutil: Windows through kernel32 (ctypes), Linux through /proc.
"""
from __future__ import annotations

import json
import os
import sys
import time

from sumo import run_dirs

PATH = os.path.join(run_dirs.LIVE, "ladder.pid.json")


def start_token(pid: int) -> int | None:
    """The process's start time in the OS's own units, or None if no such process
    is running. Only ever compared with another start_token() of the same pid."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.windll.kernel32
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        k32.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
        k32.CloseHandle.argtypes = (wintypes.HANDLE,)
        h = k32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        try:
            code = wintypes.DWORD()
            if not k32.GetExitCodeProcess(h, ctypes.byref(code)) or code.value != 259:   # STILL_ACTIVE
                return None
            t = [wintypes.FILETIME() for _ in range(4)]
            if not k32.GetProcessTimes(h, *(ctypes.byref(x) for x in t)):
                return None
            return (t[0].dwHighDateTime << 32) | t[0].dwLowDateTime
        finally:
            k32.CloseHandle(h)
    try:
        with open(f"/proc/{pid}/stat") as f:
            stat = f.read()
        fields = stat[stat.rindex(")") + 2:].split()
        return None if fields[0] in ("Z", "X") else int(fields[19])   # state; starttime (field 22)
    except (OSError, ValueError, IndexError):
        pass
    try:                       # no /proc (macOS): alive or not, no reuse check
        os.kill(pid, 0)
        return 0
    except OSError:
        return None


def write(run: str | None) -> None:
    """Record this process as the running ladder, on rung run `run`."""
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    tmp = PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"pid": os.getpid(), "started": start_token(os.getpid()), "run": run, "beat": time.time()}, f)
    os.replace(tmp, PATH)


def beat() -> None:
    """This ladder is still moving (each log line, and while it watches a chunk): "beat" in its file, which
    sumo/hang_watch.py stalled() reads for the viewer's hung icon."""
    try:
        with open(PATH) as f:
            d = json.load(f)
        if d.get("pid") != os.getpid():
            return
        d["beat"] = time.time()
        tmp = PATH + ".tmp"
        with open(tmp, "w") as f:
            json.dump(d, f)
        os.replace(tmp, PATH)
    except (OSError, ValueError):
        pass


def last_beat() -> float | None:
    """The running ladder's last beat (time.time()), None without one."""
    try:
        with open(PATH) as f:
            b = json.load(f).get("beat")
        return float(b) if b is not None else None
    except (OSError, ValueError, TypeError):
        return None


def remove() -> None:
    try:
        with open(PATH) as f:
            if json.load(f).get("pid") != os.getpid():
                return             # another ladder's
        os.remove(PATH)
    except (OSError, ValueError):
        pass


def running() -> str | None:
    """The run the ladder is climbing, if a ladder process is alive; else None
    ("" if it's alive but hasn't reached a rung yet)."""
    try:
        with open(PATH) as f:
            d = json.load(f)
        pid = int(d["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    tok = start_token(pid)
    if tok is None or (d.get("started") is not None and tok != 0 and tok != d["started"]):
        return None
    return d.get("run") or ""


# ---------------------------------------------------------------------- trainers
# Any train.py process, ladder or not: runs/<run>/train_pid.json ({"pid", "started"}),
# written when it starts and removed on a clean exit, so live.py can tell the viewer
# which runs are training right now (a one-off like scripts/step_apart.py's too).
TRAINER_FILE = "train_pid.json"


def write_trainer(run_dir: str) -> None:
    """Record this process as training the run in `run_dir`, until it exits."""
    import atexit
    path = os.path.join(run_dir, TRAINER_FILE)
    os.makedirs(run_dir, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"pid": os.getpid(), "started": start_token(os.getpid())}, f)
    os.replace(tmp, path)

    def remove():
        try:
            with open(path) as f:
                if json.load(f).get("pid") == os.getpid():
                    os.remove(path)
        except (OSError, ValueError):
            pass
    atexit.register(remove)


def trainer_alive(run_dir: str) -> bool:
    """A train.py process is training the run in `run_dir` now (its train_pid.json, and
    the process still alive with the same start time)."""
    try:
        with open(os.path.join(run_dir, TRAINER_FILE)) as f:
            d = json.load(f)
        pid = int(d["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return False
    tok = start_token(pid)
    return tok is not None and (d.get("started") is None or tok == 0 or tok == d["started"])


def training_runs() -> list[str]:
    """Every run (folder name, in runs/ or runs/_live/) a train.py process is training now."""
    import glob
    out = []
    found = glob.glob(os.path.join(run_dirs.RUNS, "*", TRAINER_FILE))
    found += glob.glob(os.path.join(run_dirs.LIVE, "*", TRAINER_FILE))
    for f in found:
        d = os.path.dirname(f)
        if trainer_alive(d):
            out.append(os.path.basename(d))
    return sorted(set(out))


# ---------------------------------------------------------------------- other jobs
# Work with no train.py and no ladder behind it that live.py should still report (the
# viewer's header icon: "evaluating" rather than "nothing running"): the A/B queue's evals,
# probes and decisions, the ladder's gate evals between chunks, probe.py batches.
# runs/_live/jobs/<pid>_<n>.json ({"pid", "started", "kind", "what", "runs", "since"}),
# written on entering job() and removed on leaving it (a killed process's file is dropped by
# the next jobs() that finds the process gone).
JOBS = os.path.join(run_dirs.LIVE, "jobs")
_job_n = 0


class Job:
    """job()'s handle: update(what=...) rewrites the line the viewer shows (e.g. progress)."""

    def __init__(self, path: str, d: dict):
        self.path, self.d = path, d

    def update(self, **kw) -> None:
        self.d.update(kw)
        self._write()

    def _write(self) -> None:
        tmp = self.path + ".tmp"
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(tmp, "w") as f:
                json.dump(self.d, f)
            os.replace(tmp, self.path)
        except OSError:
            pass                  # a nicety: never stop the work for it

    def remove(self) -> None:
        try:
            os.remove(self.path)
        except OSError:
            pass


class job:
    """`with job("ab", "A/B x: evals", runs=[...]) as j:` marks this process busy with that
    work until the block ends. A no-op in a pool worker (multiprocessing child): the parent
    that farmed the work out registers it once."""

    def __init__(self, kind: str, what: str, runs=()):
        self.kind, self.what, self.runs = kind, what, list(runs)
        self.j = None

    def __enter__(self) -> Job:
        global _job_n
        import multiprocessing
        import time
        if multiprocessing.parent_process() is not None:
            return Job(os.devnull, {})
        _job_n += 1
        self.j = Job(os.path.join(JOBS, f"{os.getpid()}_{_job_n}.json"),
                     {"pid": os.getpid(), "started": start_token(os.getpid()), "kind": self.kind,
                      "what": self.what, "runs": self.runs, "since": time.strftime("%H:%M")})
        self.j._write()
        return self.j

    def __exit__(self, *exc) -> None:
        if self.j:
            self.j.remove()


def jobs() -> list[dict]:
    """Every job() a live process is in now, oldest first ({"kind", "what", "runs", "since", "pid"})."""
    import glob
    out = []
    for f in glob.glob(os.path.join(JOBS, "*.json")):
        try:
            with open(f) as fh:
                d = json.load(fh)
            pid = int(d["pid"])
        except (OSError, ValueError, KeyError, TypeError):
            continue              # (caught mid-write)
        tok = start_token(pid)
        if tok is None or (d.get("started") is not None and tok != 0 and tok != d["started"]):
            try:
                os.remove(f)      # its process is gone
            except OSError:
                pass
            continue
        out.append({k: d.get(k) for k in ("kind", "what", "runs", "since", "pid")})
    return sorted(out, key=lambda d: (d["since"] or "", d["pid"]))


# ---------------------------------------------------------------------- A/B arms
def ab_arms() -> dict[str, dict]:
    """The A/B queue's running A/B's arms (scripts/ab_queue.py run_ab: runs/ab_queue/<name>/status.json
    "running", its arms' runs named <run>_<name>_<arm>): {arm run: {"ab", "arm", "control", "run"}}, "run" the
    ladder run the arms came from (paused meanwhile). Whether they train now is training_runs()'s to say (a
    runner that died leaves "running" until the next one marks it interrupted)."""
    import glob
    out = {}
    for f in glob.glob(os.path.join(run_dirs.RUNS, "ab_queue", "*", "status.json")):
        try:
            with open(f) as fh:
                st = json.load(fh)
            if st.get("state") != "running" or not st.get("run"):
                continue
            with open(os.path.join(os.path.dirname(f), "spec.json")) as fh:
                spec = json.load(fh)
            name = spec["name"]
            for arm in spec.get("arms") or {}:
                out[f"{st['run']}_{name}_{arm}"] = {"ab": name, "arm": arm, "control": arm == spec.get("control"),
                                                   "phase": spec.get("phase"), "run": st["run"]}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue              # (caught mid-write)
    return out
