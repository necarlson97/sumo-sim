"""Game mode: training steps aside so a game can run on this PC (2026-12-26).

While `runs/ab_queue/game_mode` exists (JSON: when it went on, `procs`, the processes it lowered):

- every process of the project's `.venv` runs at below normal priority: `scripts/game_mode.py on` lowers the ones
  running, and importing `sumo` lowers any started since (`lower_if_on`, from `sumo/__init__.py`; spawned workers
  import it too), so a game at normal priority always comes first and training takes what it leaves;
- train.py plays its envs in at most `procs` worker processes (6 by default; `procs_for`): the same envs and samples
  per update, so learning per step is unchanged, only slower, and ~1 GB of RAM a process fewer. It reaches a running
  chunk at its next checkpoint save (`game_mode.py on` asks for a restart at save);
- the ladder's evaluation pools use at most `procs` processes too (ladder.py `eval_workers`, once the ladder runs a
  ladder.py with it).

`scripts/game_mode.py off` deletes the flag, puts back the priority of every process it (or an import) lowered, and
asks for a restart at save so the full worker count returns. Processes lowered by an import during game mode go back
to normal, even one that would have lowered itself later (probe.py and friends call `full_speed.lower_priority`
after importing sumo): a probe started while gaming runs at normal priority after `off`.
"""
from __future__ import annotations

import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FLAG = os.path.join(ROOT, "runs", "ab_queue", "game_mode")
PIDS = FLAG + "_pids.txt"            # pid, creation time: processes an import lowered (put back by `off`)
PROCS = 6                            # worker processes a chunk keeps while gaming

NORMAL = 0x20
BELOW_NORMAL = 0x4000
_QUERY = 0x1000                      # PROCESS_QUERY_LIMITED_INFORMATION
_SET = 0x0200                        # PROCESS_SET_INFORMATION


def state() -> dict | None:
    """The flag's contents while game mode is on, else None."""
    try:
        with open(FLAG) as f:
            return json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {}                    # on, but unreadable: defaults


def procs_cap() -> int | None:
    s = state()
    if s is None:
        return None
    return int(s.get("procs") or PROCS)


def procs_for(n_envs: int, procs: int | None) -> int | None:
    """train.py's worker processes under game mode: at most the flag's `procs`, splitting the envs evenly and never
    2 to a process (a slow torch path at batch 2, train.py --procs), so 12 envs go 3 a process in 4, 48 go 8 in 6.
    `procs` unchanged when game mode is off or it is already few enough."""
    cap = procs_cap()
    now = procs or n_envs
    if cap is None or now <= cap:
        return procs
    for p in range(cap, 0, -1):
        if n_envs % p == 0 and n_envs // p != 2:
            return p
    return procs


# --- priority (Windows; a no-op elsewhere) ---

def _k32():
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k.OpenProcess.restype = wintypes.HANDLE
    k.GetPriorityClass.argtypes = (wintypes.HANDLE,)
    k.GetPriorityClass.restype = wintypes.DWORD
    k.SetPriorityClass.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    k.SetPriorityClass.restype = wintypes.BOOL
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    k.GetCurrentProcessId.restype = wintypes.DWORD
    return k


def get_priority(pid: int) -> int | None:
    if sys.platform != "win32":
        return None
    k = _k32()
    h = k.OpenProcess(_QUERY, False, pid)
    if not h:
        return None
    try:
        return k.GetPriorityClass(h) or None
    finally:
        k.CloseHandle(h)


def set_priority(pid: int, cls: int) -> bool:
    if sys.platform != "win32":
        return False
    k = _k32()
    h = k.OpenProcess(_SET | _QUERY, False, pid)
    if not h:
        return False
    try:
        return bool(k.SetPriorityClass(h, cls))
    finally:
        k.CloseHandle(h)


def creation_time(pid: int) -> int | None:
    """The process's creation time (FILETIME ticks), to tell a pid from a later process reusing it."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes
    k = _k32()
    k.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(ctypes.c_ulonglong),) * 4
    h = k.OpenProcess(_QUERY, False, pid)
    if not h:
        return None
    try:
        t = [ctypes.c_ulonglong() for _ in range(4)]
        if not k.GetProcessTimes(h, *[ctypes.byref(x) for x in t]):
            return None
        return t[0].value
    finally:
        k.CloseHandle(h)


def parents() -> dict[int, int]:
    """Every process's parent pid (a Toolhelp snapshot)."""
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_char * 260)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    k.Process32First.argtypes = k.Process32Next.argtypes = (wintypes.HANDLE, ctypes.POINTER(Entry))
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    snap = k.CreateToolhelp32Snapshot(0x2, 0)          # TH32CS_SNAPPROCESS
    out = {}
    try:
        e = Entry()
        e.dwSize = ctypes.sizeof(Entry)
        ok = k.Process32First(snap, ctypes.byref(e))
        while ok:
            out[e.th32ProcessID] = e.th32ParentProcessID
            ok = k.Process32Next(snap, ctypes.byref(e))
    finally:
        k.CloseHandle(snap)
    return out


def lowered_pids() -> set[int]:
    """Processes game mode lowered: by `on` (the flag's list) or on import (PIDS)."""
    out = {int(p) for p, _ in (state() or {}).get("lowered", [])}
    try:
        with open(PIDS) as f:
            out |= {int(ln.split()[0]) for ln in f if ln.strip()}
    except FileNotFoundError:
        pass
    return out


def _note(pid: int) -> None:
    with open(PIDS, "a") as f:
        f.write(f"{pid} {creation_time(pid)}\n")


def lower_if_on() -> None:
    """Called on importing sumo: under game mode, drop this process to below normal (if it was normal) and note it,
    so `off` puts it back. A process already below normal because a lowered process started it (the priority class
    is inherited: train.py from a lowered ladder, its workers, through a venv launcher or two) is noted too, so
    `off` puts it back as well (2026-12-26: an eval worker the ladder started during game mode stayed below normal).
    One below normal for its own reasons (live.py lowers itself, then starts children) isn't. Never raises."""
    try:
        if sys.platform != "win32" or not os.path.exists(FLAG):
            return
        pid = os.getpid()
        cls = get_priority(pid)
        if cls == BELOW_NORMAL:
            mine, up, p = lowered_pids(), parents(), pid
            for _ in range(5):                       # self, launcher, parent, its launcher, ...
                p = up.get(p)
                if not p:
                    return
                if p in mine:
                    _note(pid)
                    return
            return
        if cls != NORMAL or not set_priority(pid, BELOW_NORMAL):
            return
        _note(pid)
    except Exception:                # noqa: BLE001 (importing sumo must never fail over this)
        pass


def write_flag(d: dict) -> None:
    os.makedirs(os.path.dirname(FLAG), exist_ok=True)
    tmp = FLAG + ".tmp"
    with open(tmp, "w") as f:
        json.dump(d, f, indent=1)
    os.replace(tmp, FLAG)


def stamp() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")
