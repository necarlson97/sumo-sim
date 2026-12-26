"""Game mode: let a game run beside training (sumo/game_mode.py has what it changes).

    .venv\\Scripts\\python.exe scripts\\game_mode.py on [--procs 6] [--close-viewer]
    .venv\\Scripts\\python.exe scripts\\game_mode.py off
    .venv\\Scripts\\python.exe scripts\\game_mode.py status

`on`: every running `.venv` process (ladder, train.py and its workers, live.py, A/B arms, probes) to below normal
priority at once; train.py down to `--procs` worker processes from its next checkpoint save (~15-20 min; a restart at
save is asked for); `--close-viewer` closes the live viewer (Godot with `--live`), which shares the GPU with the game.
Turn it on before starting the game. `off` undoes all of it (the worker count back at the next save). Both write a
NOTE in runs/ladder.log, so steps/s with and without can be compared later (`status` prints the newest).
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from sumo import game_mode as gm  # noqa: E402

VENV = os.path.normcase(os.path.join(ROOT, ".venv") + os.sep)
LADDER_LOG = os.path.join(ROOT, "runs", "ladder.log")
RESTART_AT_SAVE = os.path.join(ROOT, "runs", "ab_queue", "restart_at_save")   # (ladder.py RESTART_AT_SAVE)
NO_WINDOW = 0x08000000


def processes() -> list[dict]:
    ps = ("Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name,ExecutablePath,CommandLine "
          "| ConvertTo-Json -Compress")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                         creationflags=NO_WINDOW).stdout
    rows = json.loads(out or "[]")
    return rows if isinstance(rows, list) else [rows]


def venv_pids(rows: list[dict]) -> list[int]:
    """The project's .venv processes: run from it, or started by one (a venv's python.exe is a launcher whose child
    runs the base interpreter; multiprocessing workers go the same way). This script and its launcher left out."""
    kids: dict[int, list[int]] = {}
    for r in rows:
        kids.setdefault(r["ParentProcessId"], []).append(r["ProcessId"])
    seeds = [r["ProcessId"] for r in rows if os.path.normcase(r.get("ExecutablePath") or "").startswith(VENV)]
    found, todo = set(), list(seeds)
    while todo:
        p = todo.pop()
        if p not in found:
            found.add(p)
            todo += kids.get(p, [])
    me = os.getpid()
    parent = {r["ProcessId"]: r["ParentProcessId"] for r in rows}
    mine = {me, parent.get(me)}
    return sorted(p for p in found if p not in mine)


def note(msg: str) -> None:
    with open(LADDER_LOG, "a", encoding="utf-8") as f:
        f.write(f"{gm.stamp()}  NOTE: {msg}\n")
    print("NOTE:", msg)


def restart_at_save(why: str) -> None:
    with open(RESTART_AT_SAVE, "w") as f:
        f.write(why + "\n")


def newest_speed() -> str | None:
    """The newest 'N steps/s' line of the newest training log."""
    logs = sorted(glob.glob(os.path.join(ROOT, "runs", "*.log")), key=os.path.getmtime, reverse=True)
    for path in logs:
        if os.path.basename(path) == "ladder.log":
            continue
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 200_000))
            tail = f.read().decode("utf-8", "replace").splitlines()
        for line in reversed(tail):
            m = re.search(r"(\d+) steps/s", line)
            if m:
                return f"{m.group(1)} steps/s ({os.path.basename(path)})"
    return None


def cmd_on(a) -> None:
    if gm.state() is not None:
        print("game mode is already on; lowering any process started since")
    rows = processes()
    lowered = []
    for pid in venv_pids(rows):
        if gm.get_priority(pid) == gm.NORMAL and gm.set_priority(pid, gm.BELOW_NORMAL):
            lowered.append([pid, gm.creation_time(pid)])
    old = gm.state() or {}
    gm.write_flag({"since": old.get("since", gm.stamp()), "procs": a.procs,
                   "lowered": old.get("lowered", []) + lowered})
    print(f"{len(lowered)} processes lowered to below normal priority")
    if a.close_viewer:
        for r in rows:
            if (r.get("Name") or "").lower().startswith("godot") and "--live" in (r.get("CommandLine") or ""):
                subprocess.run(["taskkill", "/PID", str(r["ProcessId"])], capture_output=True, creationflags=NO_WINDOW)
                print("closed the live viewer, pid", r["ProcessId"])
    if not old:
        restart_at_save(f"game mode on: at most {a.procs} worker processes")
        note(f"game mode on (scripts/game_mode.py): .venv processes below normal priority, train.py at most "
             f"{a.procs} worker processes from the next save. Last speed: {newest_speed()}")
    print("worker count drops at the next checkpoint save (~15-20 min); priority already has")


def cmd_off(a) -> None:
    s = gm.state()
    if s is None:
        print("game mode is off")
        return
    back = [tuple(x) for x in s.get("lowered", [])]
    try:
        with open(gm.PIDS) as f:
            back += [tuple(int(v) if v != "None" else None for v in ln.split()) for ln in f if ln.strip()]
    except FileNotFoundError:
        pass
    os.remove(gm.FLAG)               # first: nothing imported from here on lowers itself
    n = 0
    for pid, ct in back:
        if ct is not None and gm.creation_time(pid) != ct:
            continue                 # gone, or its pid reused
        if gm.get_priority(pid) == gm.BELOW_NORMAL and gm.set_priority(pid, gm.NORMAL):
            n += 1
    if os.path.exists(gm.PIDS):
        os.remove(gm.PIDS)
    print(f"{n} processes back to normal priority")
    restart_at_save("game mode off: the full worker count again")
    note(f"game mode off (on since {s.get('since')}). Last speed: {newest_speed()}")
    print("full worker count returns at the next checkpoint save (~15-20 min)")


def cmd_status(a) -> None:
    s = gm.state()
    print("game mode:", "off" if s is None else f"on since {s.get('since')}, at most {s.get('procs') or gm.PROCS} "
          "worker processes")
    pids = venv_pids(processes())
    by: dict[str, int] = {}
    for p in pids:
        c = gm.get_priority(p)
        name = {gm.NORMAL: "normal", gm.BELOW_NORMAL: "below normal"}.get(c, hex(c) if c else "?")
        by[name] = by.get(name, 0) + 1
    print(".venv processes by priority:", by or "none")
    print("newest speed:", newest_speed())


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("on")
    p.add_argument("--procs", type=int, default=gm.PROCS, help="worker processes a chunk keeps (default 6)")
    p.add_argument("--close-viewer", action="store_true", help="close the live viewer (Godot --live)")
    p.set_defaults(fn=cmd_on)
    sp.add_parser("off").set_defaults(fn=cmd_off)
    sp.add_parser("status").set_defaults(fn=cmd_status)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
