# Tests

```powershell
.venv\Scripts\python.exe -m pytest -m "not slow and not golden"     # quick: seconds to a minute
.venv\Scripts\python.exe -m pytest                                  # everything: ~10 min
.venv\Scripts\python.exe -m pytest tests\test_golden.py -k drills   # one family of goldens
```

Every test runs under the pinned `$SUMO_*` switches (`golden_switches.json`, set by
`conftest.py` before `sumo` is imported), whatever the shell has set.

## Golden trajectories (`golden.py`, `test_golden.py`)

The training environment's behaviour, step for step: every stage x episode type x the rung's
bottom and top dials (104 cases, 3 s each from seed 7), driven by a pinned policy against pinned
opponents. Each step's observation, reward, ending, info and imitation target is digested into
`golden/<platform>/<case>.json`.

- A change meant to change **nothing** (cleanup, removing a switch at the value the live run uses,
  an optimization) must leave every golden passing.
- A change meant to change behaviour rewrites the goldens it touches in the same commit, and the
  commit says why: `.venv\Scripts\python.exe tests\golden.py --update -k <case id part>`.
- A failure names the first step that differs and which part of it (observation, reward, ending,
  info, imitation target, the recorded replay, or the episode ending at another step).

The policies live in `tests/.pinned/` (gitignored, 10-30 MB each): `golden.py --pin` copies
today's (the drills_advanced rung's best.zip drives A, and B on the sumo stage; the
stand_perturbed, harder_perturbed, goto_opponent and run best.zips are the B's stages look up).
Every golden records the pins' sha256; re-pinning means `--update` for everything. On another
machine, pin and write goldens there (they're per platform: MuJoCo and torch needn't round alike).

Changing the live switches (`runs/ab_queue/switches.json`) doesn't touch the goldens. Copy them
into `golden_switches.json` and `--update` when you want the goldens to follow.

## Unit tests

The training pipeline's decisions, each on small made-up inputs (seconds in all):

| file | covers |
|---|---|
| `test_gate.py` | `sumo/gate.py`: batch schedule, Bonferroni z, Wilson bounds, a body's pass / miss / open verdict (at the cap too, "at most" metrics, missing metrics), summarize's type weighting, records, pairing |
| `test_difficulty.py` | `sumo/difficulty.py`: dial values and overshoot, the Adapter's steps / hold / backslide floor / top, rate weighting, the per-type adapter, state round trips, episode success / no result |
| `test_teacher.py` | `sumo/teacher.py`: share clipping, the type teacher's boost (none for a hopeless type), easing, history thinning, state reuse; the rehearsal teacher's slip, remembered floor, lean, old-state restart |
| `test_ladder.py` | `scripts/ladder.py`'s rung bookkeeping (run folders redirected to tmp): dials, the difficulty now (old state files too), how the gate judges, which policy, eval type schedules, forgotten and forward stages |
| `test_mathutil.py` | `sumo/mathutil.py`'s hot-path `norm` / `cross` / `clip`: bit-identical to numpy's |
| `test_worker_rollouts.py` | `RolloutVecEnv` with several envs a process: index-routed calls, seeds, steps and rollouts reach the right env and come back in env order |
| `test_symmetric_ppo.py` | `sumo/symmetric_ppo.py`'s extra losses on a tiny policy over the real sizes: mirror loss, log_std projection, ramps, floor, CAPS pairs, anchor (free dims), imitation's pool and trust region, label weights, the cost critic's save / load |

## Check scripts (`test_checks.py`)

The project's own `scripts/*_check.py` / `check_*.py`, run as by hand: canon (Python and Godot agree),
observation layouts, mirror maps per stage, and (slow) snapshot / restore bit-exactness and the
action-help audit.

## Coverage

```powershell
.venv\Scripts\python.exe -m coverage run -m pytest
.venv\Scripts\python.exe -m coverage combine
.venv\Scripts\python.exe -m coverage html        # runs/coverage/html/index.html
```

`.coveragerc` follows subprocesses (the check scripts, train.py's workers).
