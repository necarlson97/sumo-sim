# Where training time goes, and the plan to speed it up (2026-11-20)

Measured on the i5-12600KF (6 P + 4 E cores, 16 threads) + RTX 2070, on the live ladder
climb at `recover` (12 workers: 7 on `recover`, 5 rehearsing six stages; `--torch-threads 4`,
PPO update on cuda, rollouts on a CPU copy of the policy). Live numbers are py-spy samples
of the running trainer and workers. Per-function numbers come from a worker's env run
alone, driven by `latest.zip`, while the ladder ran, so absolute times are inflated a
little but the shares hold.

## The budget

| where | share | notes |
|---|---|---|
| rollouts | ~91% of trainer wall | 1485 env-steps/s; a 6144-step rollout takes ~3.8 s, ~7.4 ms per vec step |
| PPO update | ~9% | GPU; not worth touching |
| eval + forward check | ~3 min per ~57 min chunk | already in parallel processes |

Within a rollout, nothing is busy most of the time:

- **Trainer main thread: 76% of its wall time is spent waiting on workers** (`SubprocVecEnv.step_wait`
  → pipe recv). Its own work is ~1.8 ms per vec step: policy forward ~0.6 ms, then
  VecNormalize/VecMonitor, pickling, the rollout buffer, callbacks.
- **Each worker: 65-67% idle** (CPU 0.28-0.40 cores each), waiting for the trainer to send
  the next action.
- Both sides wait because the loop is lockstep with stragglers. Each vec step waits
  for the **slowest** of 12 workers, and their costs differ a lot:

  | env step (alone, live policy) | ms | of which MuJoCo |
  |---|---|---|
  | recover (solo) | 1.9 | 0.19 |
  | strafe / goto_facing / harder_perturbed (solo) | 1.6-2.1 | 0.18 |
  | goto_opponent (two wrestlers + B's policy) | 4.3 | 0.36 |
  | drills_simple (two wrestlers + B's policy) | 4.9-6.4 | 0.39 |
  | a recover reset (lead-in, IK placement) | 34 mean, 113 max | ~0 |

  The rehearsal workers that draw a two-wrestler stage set the pace. Everyone else
  idles, and a reset stalls all 12.
- **The trainer burns 3 cores spinning.** Its 3 torch/OpenMP pool threads have ~1595 s of
  CPU each over the trainer's first ~28 min (busy-waiting), though they only serve a 12-row forward
  pass. Whole-machine CPU use is ~55%.

### Inside an env step: ~90% is our own Python, ~7-10% is MuJoCo

Solo (`recover`, 1.86 ms):

| block | ms | % |
|---|---|---|
| `Wrestler.set_action` (decodes the action, runs `Gait.step`) | 0.46 | 25 |
| `Wrestler.begin_step` (`plan`: 4 IK iterations of mj_kinematics + mj_comPos + 8 jacobians + small solves; muscle limits) | 0.40 | 21 |
| `observe` | 0.23 | 12 |
| `mj_step` ×4 | 0.19 | 10 |
| `stage.evaluate` (rewards) | 0.17 | 9 |
| `_scan_contacts` (5× per step, Python loop over contacts) | 0.14 | 8 |
| actuate / perturb / end_step / grips | 0.22 | 12 |

Two wrestlers (`drills_simple`, 5.6 ms) is the same with everything doubled, plus
`opponent_action` at 1.2 ms (B's `observe(1)` plus an **SB3 `model.predict` at ~260 µs**:
a plain numpy forward of the same actor takes ~50 µs; `set_training_mode` alone is ~5% of
the step), `_scan_contacts` at 0.75 ms, grips at 0.36 ms and `_pull_geoms` at 0.28 ms per call.

None of it is one hot function. It is thousands of small numpy calls on 3-vectors
(`np.cross`, `norm`, `clip`, `solve` on 3×3s, `np.array`), about 1 µs of dispatch each.

## What this means

1. The biggest lever isn't making anything faster. It's **not waiting**: balance the
   workers and overlap the trainer's work with theirs. If the CPU work in a vec step (~29 ms
   over 12 workers) were spread evenly, a vec step would cost ~2.5 ms of env time instead
   of ~5.6 ms of waiting.
2. Next is the env's Python. MuJoCo is cheap here, so a GPU simulator or a different
   physics engine would speed up the 10% that isn't slow.
3. The PPO update and evals are small; leave them for now.

## Plan (in order; each step measured before the next)

**0. A benchmark to measure against.** `scripts/bench_train.py`: builds the rung's
real worker set (main + rehearsal, as train.py does), runs N rollouts with the live policy,
and reports env-steps/s, main-thread wait %, per-worker busy %, and update time. It needs
the ladder paused for clean numbers (run it A/B in one sitting). Env-side changes are
checked for exactness with the existing `scripts/bench_env.py record/time` (it replays
actions and compares every obs and reward).

**1. Quick wins, no change in behaviour** (hours):
- Rollout policy on 1 torch thread (or `OMP_WAIT_POLICY=PASSIVE`): frees ~3 cores the workers share.
- `FrozenPolicy.__call__`: a cached numpy (or raw torch) actor forward instead of SB3
  `predict`. Speeds up opponents in rehearsal workers (the stragglers), evals, gates,
  probes and bouts. Must match `predict(deterministic=True)` to float tolerance.
- `torch.distributions.Distribution.set_default_validate_args(False)` in the trainer
  (`Distribution.__init__` was ~9% of the trainer's own CPU).
- Cache `_pull_geoms` and similar per-episode lookups.

**2. End the lockstep stall** (the big one, ~1-2 days):
- A custom VecEnv with **several envs per worker process** (e.g. 24 envs on 12 procs,
  `n_steps` 512 → 256 so the batch stays 6144). Each proc holds a **mix** of main and
  rehearsal envs, so every proc carries a similar average load and variance shrinks with
  more envs per proc. Rehearsal identity moves from worker index to env index (the anchor,
  the teacher callbacks and `env_method(..., indices=)` already address envs by index).
- **Double-buffered collection** in `CpuRollouts.collect_rollouts`: compute the actions for
  half A while half B steps, then the other way round. The trainer's ~1.8 ms overlaps env
  time. PPO semantics are unchanged (every env still acts on the current policy).
- Observations and actions through shared memory instead of pickled pipe messages.
- Expected: vec-step time from ~7.4 ms toward max(trainer ~1.5 ms, balanced env ~3 ms), so
  **roughly 1.8-2.5× env-steps/s** with no env code changed. Estimated; step 0 measures it.

**3. Env Python hot spots, exact** (a few days, verified with `bench_env time`):
- `plan` IK: fewer binding calls per iteration (one `mj_jac` per effector, jacobians reused
  across iterations, or analytic leg IK seeded by the last solution).
- `_scan_contacts`: vectorize over `d.contact.geom` / `efc` arrays instead of a Python loop
  per contact, run 5× per step.
- `Gait.step`, `observe`, `orientation_error`, rewards: scalar `math` on 3-vectors in
  place of numpy dispatch; preallocated buffers.
- Target: solo step 1.9 → ~1.0 ms, two-wrestler ~5.6 → ~3 ms.

**4. Only if env time still dominates after 2-3: native per-substep loop.** Port the inner
`frame_skip` loop (contacts, grips, PD + muscles, `mj_step`) and the IK to C++ (nanobind) or
Rust (pyo3). They work on the same `MjModel`/`MjData` through `model._address` / `data._address`
(available in our mujoco 4.0.1) and link the pip wheel's mujoco library, leaving Python one call
per control step, with rewards and stages still in Python. The Python version stays as the
reference for exactness tests. Potential: step ~0.5 ms. Cost: a native build on Windows and
Ubuntu, and two copies of that logic to keep in sync.

**Not recommended now:** MJX / MuJoCo Warp (GPU, thousands of envs). It would mean rewriting
`stages.py` (3300 lines of rewards and stage logic), the controller and the muscles as batched
JAX/Warp kernels; JAX has no GPU support on native Windows (the Ubuntu machines would be the
place). The same goes for async frameworks (Sample Factory, EnvPool): they need C++ envs or
change PPO's on-policy batches, and step 2 gets most of their gain inside SB3.

## Results so far (2026-11-20)

Measured with `scripts/bench_train.py --stage recover --src runs/_live/median_recover_v2`
(the ladder's exact `train recover` arguments, 8 iterations after 1 warm-up, ladder
stopped). Repeat runs of one setup agree within ~3%.

| change | env-steps/s | |
|---|---|---|
| baseline (SB3 lockstep loop) | 1330 | trainer waits on workers 85% of a rollout; workers 32% busy |
| `--torch-threads 1` | 1280 | no gain: the spinning threads weren't starving anyone. Not adopted |
| fast `FrozenPolicy` (bit-identical to `predict`, 2.5× faster) + `_pull_geoms` cache + vectorized `_hands_touching` | 1354 | +8% (+2% vs a matched instrumented baseline of 1250) |
| `Distribution` validate_args off | 1311 | within noise. Not adopted (keeps the NaN checks) |
| **worker rollouts** (`sumo/worker_rollouts.py`): each worker plays its whole 512-step rollout with a CPU policy copy | 1735 | no per-step wait at all; replay in the trainer takes 0.06 s |
| + bare-torch actor-critic in the workers (bit-identical to SB3's forward) | 2001 | |
| + workers run only the actor; the trainer values the whole rollout in one GPU batch | **2229-2367** | **+68-78% over baseline** |

Worker rollouts are now train.py's default (`--lockstep` brings back SB3's loop). Within a
rollout the observations are normalized with the stats from its start, and callbacks that
change the envs take effect from the next rollout. A 12-iteration A/B from the same policy
matched within noise: approx KL 0.0122 / 0.0114, clip fraction 0.154 / 0.142, value loss
0.048 / 0.0475, explained variance 0.971 / 0.972, entropy -10.01 / -9.99.

Where the time goes now (per iteration ~2.75 s): rollout ~2.35 s, update ~0.4 s. A mean
worker is ~58% busy in env steps and the slowest ~75%. The rollout ends with the unluckiest
rehearsal worker, the one that drew the most two-wrestler episodes (its fast steps are as
fast as anyone's, so this isn't core placement). Inside a worker, the actor forward is still
~10-15% of a step: the MLPs are memory-bound when 12 processes each stream their own copy
of the weights.

Next, in order of expected gain:
1. Env Python (plan step 3): it is now ~80% of all rollout time, and making two-wrestler
   steps cheaper also shrinks the slowest-worker gap.
2. Balance rehearsal load: e.g. draw main vs rehearsal per episode on every worker (same
   40% share; the anchor and teachers would then key on the episode's stage, not the
   worker index), so no worker carries all the heavy stages.
3. The PPO update (~15% of wall now): 20 minibatches at ~20 ms each is slow for this
   network size; profile the symmetry / anchor losses.

## Raw material

Scripts and profiles from this investigation (scratchpad, not in the repo): `steptimes.py`
(per-stage step and reset times, mj share), `blocks.py` (step split into blocks),
`polbench.py` (policy inference paths), py-spy captures of the trainer and workers.
To re-sample a live worker: `py-spy record --pid <pid> --idle --format raw` (py-spy is now
in `.venv`).
