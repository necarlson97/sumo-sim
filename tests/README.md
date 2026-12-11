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
