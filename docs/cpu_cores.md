# CPU cores: launching training on the Windows box

The Windows machine is an i5-12600KF on Windows 10: logical CPUs 0-11 are the 6 P-cores
(hyperthreaded), 12-15 the 4 E-cores. Windows 10 has no hybrid-aware scheduler (Thread
Director is Windows 11), so it spreads threads over all 16 CPUs, except for processes under
**power throttling (EcoQoS)**, which it parks on the E-cores.

## The rule

**Launch however is convenient.** Every script that imports `sumo` opts itself out of power
throttling at import (`sumo/__init__.py` calls `sumo/full_speed.py opt_out()`), and so does
every SubprocVecEnv worker, since spawned workers import `sumo` to unpickle their env.
ladder.py, train.py and `sumo/training.py` also call it explicitly (harmless twice). A
background tool shell, a hidden `Start-Process`, the user's terminal: all run at full speed.
Don't pin affinity.

A new script that doesn't import `sumo` and does heavy work should `import sumo` (or call
`opt_out()`) first.

## What was measured (2026-12-01)

`scripts/core_check.py`: 12 spawned workers (as SubprocVecEnv) spinning a pure-Python loop
for 15 s, each sampling `GetCurrentProcessorNumber`; total throughput and the share of
samples on E-cores. Machine otherwise idle (Discord, a browser).

| launch | opt-out | M it/s | on E-cores |
|---|---|---|---|
| PowerShell tool, foreground | no / yes | 298 / 285 | 17% / 17% |
| Git Bash tool, `run_in_background` | no / yes | 291 / 287 | 17% / 18% |
| `Start-Process` Normal / Minimized / Hidden window | no | 291 / 299 / 292 | 16-18% |
| same, Balanced power plan (Hidden, Normal) | no | 292, 294 | 16-17% |
| **EcoQoS forced on** in each worker | no | **102** | **100%** |
| EcoQoS forced on, then `import sumo` | yes | 287 | 17% |
| pinned to P-cores (`start /affinity FFF`), 12 workers | yes | 263 | 0% |
| pinned to P-cores, 16 workers | yes | 265 | 0% |
| all CPUs, 16 workers | yes | 346 | 25% |

Read:

- **EcoQoS is the whole problem, and it costs 2.9x** (102 vs ~290), matching 2026-11-22's
  ladder (~365 env steps/s instead of ~1,230, every worker on CPUs 12-15). The opt-out undoes
  it completely, even after EcoQoS was set on the process.
- **No launch path tried today gets throttled by Windows**, background shell and hidden
  window included, on either power plan. What triggered it on 11-22 wasn't reproduced; the
  likeliest is inheritance from the launching app's own state at the time (a process inherits
  its parent's throttling). Since it can't be predicted, every process opts out instead.
- **Pinning to the P-cores is slower** (263 vs ~290 for 12 workers): the E-cores add real
  throughput, and 12 workers on 12 hyperthreads share 6 physical cores. Leave affinity alone.
  More workers than 12 still gain on this loop (346 at 16); whether the env does is for
  `scripts/bench_train.py` (MuJoCo is more memory-bound than this loop).
- The normal 16-18% E-core share is just the spread of 12 workers over 16 CPUs.

Caveat: the stand-in is a pure-Python loop, not MuJoCo; the ratios between launches, not the
absolute numbers, are what carry over.

## Checking a running job

Windows 10 can't read a process's throttling state back (`GetProcessInformation` with
`ProcessPowerThrottling` fails with error 87; Windows 11 only), so look at per-core load:

```powershell
(Get-Counter '\Processor(*)\% Processor Time' -SampleInterval 2).CounterSamples | Sort-Object InstanceName | Format-Table InstanceName, CookedValue
```

Training throttled looks like CPUs 12-15 at 100% and 0-11 near idle, with a chunk ETA ~3x
too long. To re-check a launch method:

```powershell
.venv\Scripts\python.exe scripts\core_check.py --no-opt-out
```

(`--force-eco` shows the throttled case; without `--no-opt-out` it checks the opt-out; `--json PATH`
appends a line per run.)

## Memory: numpy's thread buffers (2026-12-14)

Both arms of the leg_ik A/B died ~2 h in with MuJoCo "Could not allocate memory": Windows' commit
limit (RAM + pagefile, 116 GB) ran out, with two arms of 13 processes at ~26 GB committed each
beside other jobs. Measured in a fresh worker-like process (private = committed, ws = in RAM):

| step | private | ws |
|---|---|---|
| `import numpy` | +492 MB | +13 MB |
| `import torch` | +717 MB | +457 MB |
| 4 drills_advanced envs built (B's frozen policies) | +423 MB | +170 MB |
| 3000 steps each | +185 MB, then flat | +87 MB |

numpy's share is OpenBLAS reserving buffers for 16 threads, which nothing uses. `sumo/__init__.py`
sets `OPENBLAS_NUM_THREADS=1` (setdefault) before numpy loads, and spawned workers inherit it: numpy's
import drops to ~10 MB committed, ~12.5 GB over an A/B. drills_advanced and recover stepped
bit-identically with 16 or 1 threads, at the same speed (within the run-to-run noise of a loaded machine).
torch's ~720 MB is mostly its DLLs (the thread variables only take ~0 off it); the workers need it.

## Game mode (2026-12-26)

To play a game while the ladder trains: `.venv\Scripts\python.exe scripts\game_mode.py on --close-viewer` before
starting it, `off` after (`sumo/game_mode.py` docstring has the details). What made a game a slideshow beside full
training (measured that day): 15.3 GB of RAM in 20 training processes (5.5 GB free, against the game's 16 GB
minimum), the GPU 80% busy (PPO updates plus the live viewer), and 12 workers at normal priority over all 16 threads.
Game mode answers each: below normal priority for every `.venv` process, 6 worker processes instead of 12 (~1 GB
of RAM each fewer, the same envs and samples per update), the live viewer closed. Expected cost: training at roughly
40-60% of its speed while the game runs (an estimate; the NOTE lines on/off carry the steps/s to check it against).

