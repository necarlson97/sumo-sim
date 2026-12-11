"""Opt this process out of Windows power throttling (EcoQoS).

Windows treats a process started from a windowless or background shell as background
work and throttles it: on a hybrid CPU (the i5-12600KF: logical CPUs 12-15 are E-cores)
it parks such processes on the efficiency cores. On 2026-11-22 a ladder resumed that way
ran every rollout worker on the 4 E-cores at ~365 steps/s instead of ~1,230 while the
P-cores idled. Importing sumo calls `opt_out()` (sumo/__init__.py), so every script and
spawned worker that imports it runs unthrottled however it was launched; ladder.py, train.py
and the env workers (sumo/training.py) also call it explicitly. Measurements and how to check
a running job: docs/cpu_cores.md, scripts/core_check.py.
A no-op off Windows or where the call isn't available.
"""
from __future__ import annotations

import os
import sys

_PROCESS_POWER_THROTTLING = 4             # PROCESS_INFORMATION_CLASS ProcessPowerThrottling
_EXECUTION_SPEED = 0x1                    # PROCESS_POWER_THROTTLING_EXECUTION_SPEED
_done = False


def opt_out() -> bool:
    """Ask Windows to never throttle this process's execution speed. True if it took."""
    global _done
    if _done or sys.platform != "win32":
        return _done
    try:
        import ctypes
        from ctypes import wintypes

        class _State(ctypes.Structure):
            _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG),
                        ("StateMask", wintypes.ULONG)]

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k32.SetProcessInformation.restype = wintypes.BOOL
        # ControlMask names the policy we take charge of; StateMask 0 = throttling off.
        s = _State(1, _EXECUTION_SPEED, 0)
        _done = bool(k32.SetProcessInformation(k32.GetCurrentProcess(), _PROCESS_POWER_THROTTLING,
                                               ctypes.byref(s), ctypes.sizeof(s)))
    except (OSError, AttributeError):
        _done = False
    return _done


if __name__ == "__main__":
    print("power throttling off:", opt_out())


def lower_priority() -> None:
    """Run below normal priority so training keeps the CPU (best effort, any OS)."""
    try:
        if hasattr(os, "nice"):
            os.nice(10)
        elif sys.platform == "win32":
            import ctypes
            from ctypes import wintypes
            BELOW_NORMAL_PRIORITY_CLASS = 0x4000
            k32 = ctypes.windll.kernel32
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            k32.SetPriorityClass.argtypes = (wintypes.HANDLE, wintypes.DWORD)
            k32.SetPriorityClass(k32.GetCurrentProcess(), BELOW_NORMAL_PRIORITY_CLASS)
    except (OSError, AttributeError):
        pass
