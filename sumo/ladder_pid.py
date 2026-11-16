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
        json.dump({"pid": os.getpid(), "started": start_token(os.getpid()), "run": run}, f)
    os.replace(tmp, PATH)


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
