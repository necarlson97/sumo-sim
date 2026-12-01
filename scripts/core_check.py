"""Which cores does a launch land on? A CPU-bound stand-in for the rollout workers.

On the i5-12600KF (Windows 10) logical CPUs 0-11 are the 6 P-cores (hyperthreaded) and
12-15 the 4 E-cores. Windows throttles processes it judges to be background work (EcoQoS /
power throttling) and parks them on the E-cores; `sumo/full_speed.py` opts a process out, and importing
sumo calls it (sumo/__init__.py). Findings: docs/cpu_cores.md.
This starts N worker processes (spawn, like SubprocVecEnv) that each spin a pure-Python
loop for S seconds, sampling `GetCurrentProcessorNumber` as they go, and prints the
iterations per second and the share of samples spent on E-cores. Compare launches:

    .venv\\Scripts\\python.exe scripts\\core_check.py               # opt out (as training does)
    .venv\\Scripts\\python.exe scripts\\core_check.py --no-opt-out  # what an un-opted script gets

`--force-eco` turns EcoQoS on in each worker first: what a throttled launch looks like
(with the opt-out after it, whether opting out undoes it).
`--json PATH` appends the result as one line (for lining up several launches).
"""
from __future__ import annotations

import argparse
import ctypes
import json
import multiprocessing as mp
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

E_CORES = set(range(12, 16))


def _cpu() -> int:
    return ctypes.windll.kernel32.GetCurrentProcessorNumber() if sys.platform == "win32" else -1


def _force_eco() -> bool:
    """Turn EcoQoS ON for this process: what Windows does to work it judges background."""
    from ctypes import wintypes

    class _State(ctypes.Structure):
        _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG),
                    ("StateMask", wintypes.ULONG)]
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    s = _State(1, 1, 1)
    return bool(k32.SetProcessInformation(k32.GetCurrentProcess(), 4, ctypes.byref(s), ctypes.sizeof(s)))


def _worker(seconds: float, opt: bool, q, eco: bool = False) -> None:
    if eco:
        _force_eco()
    if opt:
        import sumo  # noqa: F401  (importing sumo opts out, sumo/__init__.py)
    n, cpus = 0, []
    t0 = time.perf_counter()
    end = t0 + seconds
    nxt = t0
    while True:
        for _ in range(20000):
            n += 1
        t = time.perf_counter()
        if t >= nxt:
            cpus.append(_cpu())
            nxt = t + 0.02
            if t >= end:
                break
    q.put((n / (t - t0), cpus))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--seconds", type=float, default=20.0)
    ap.add_argument("--no-opt-out", action="store_true")
    ap.add_argument("--force-eco", action="store_true",
                    help="turn EcoQoS on in every worker first (then opt out unless --no-opt-out)")
    ap.add_argument("--label", default="")
    ap.add_argument("--json", default="")
    a = ap.parse_args()
    opt = not a.no_opt_out
    if opt:
        import sumo  # noqa: F401
    ctx = mp.get_context("spawn")
    q = ctx.Queue()
    ps = [ctx.Process(target=_worker, args=(a.seconds, opt, q, a.force_eco)) for _ in range(a.workers)]
    for p in ps:
        p.start()
    res = [q.get(timeout=a.seconds + 60) for _ in ps]     # a crashed worker fails, not hangs
    for p in ps:
        p.join()
    rates = [r for r, _ in res]
    cpus = [c for _, cs in res for c in cs]
    e_share = sum(c in E_CORES for c in cpus) / max(1, len(cpus))
    hist = {c: cpus.count(c) for c in sorted(set(cpus))}
    out = {"label": a.label, "opt_out": opt, "force_eco": a.force_eco, "workers": a.workers,
           "total_Mit_s": round(sum(rates) / 1e6, 1),
           "per_worker_Mit_s": [round(r / 1e6, 1) for r in sorted(rates)],
           "e_core_share": round(e_share, 3), "cpu_hist": hist}
    print(json.dumps(out))
    if a.json:
        with open(a.json, "a") as f:
            f.write(json.dumps(out) + "\n")


if __name__ == "__main__":
    main()
