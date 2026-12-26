"""Restart the live viewer's processes from outside its window: live.py, the Godot viewer, or both.

    .venv\\Scripts\\python.exe scripts\\live_restart.py [live|viewer|both] [--timeout S]

scripts\\live.ps1 (the supervisor in the user's terminal) watches `replays/live_restart.txt`: this writes the
request there and waits for the supervisor's answer in `replays/live_restart.done` (what it restarted, with the
new pids). Exit 0 once answered; 1 if no answer came in --timeout s (no live.ps1 running, or one started before
2026-12-26, which doesn't read requests: restart it once by hand), with the live processes it can see.

`live` after editing code live.py imports (stages, env, replay: its replays are recorded with the code it loaded),
`viewer` after editing godot_viewer/ files, `both` for both. Deliberately no `import sumo` (a tiny client; nothing
heavy runs here).
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQ = ROOT / "replays" / "live_restart.txt"
DONE = ROOT / "replays" / "live_restart.done"


def live_processes() -> str:
    """The live.ps1 / live.py / --live viewer processes running now (for the timeout's message)."""
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'live\\.ps1|live\\.py|-- --live' } | "
          "ForEach-Object { '{0} {1}' -f $_.ProcessId, $_.CommandLine }")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                             timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError) as e:
        return f"(couldn't list processes: {e})"
    return out.strip() or "(none)"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("what", nargs="?", default="both", choices=("live", "viewer", "both"))
    ap.add_argument("--timeout", type=float, default=10.0, help="s to wait for live.ps1's answer")
    a = ap.parse_args()
    REQ.parent.mkdir(parents=True, exist_ok=True)
    before = DONE.stat().st_mtime_ns if DONE.exists() else None
    REQ.write_text(a.what + "\n", encoding="ascii")
    end = time.monotonic() + a.timeout
    while time.monotonic() < end:
        if DONE.exists() and DONE.stat().st_mtime_ns != before and not REQ.exists():
            time.sleep(0.05)       # (let the write finish)
            print(DONE.read_text(encoding="ascii", errors="replace").strip())
            return 0
        time.sleep(0.1)
    if REQ.exists():
        REQ.unlink()               # (don't leave it for a supervisor started later to act on)
    print(f"no answer from live.ps1 in {a.timeout:g} s: is it running (and started after 2026-12-26)?\n"
          f"live processes:\n{live_processes()}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
