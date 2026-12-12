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

# Phase 3 re-measure (2026-12-11): the live rung, drills_advanced

Since the numbers above, training moved to two-wrestler drills (every main worker steps B through a frozen
policy), the multi-expert actor (8 experts, 2.2M actor weights), three more observation blocks (reach,
opp_segs, self_segs) and the imitation / CAPS / cost terms. Measured while the ladder trained alongside two
other training jobs (the machine oversubscribed), so absolute times are inflated; the shares hold.

**Throughput.** The live chunk runs at ~580 env-steps/s (TensorBoard `time/fps`), 10.5 s per 6144-step
iteration; the A/B arms on drills_advanced ran 560-720/s, the run rung's 170-850/s. (recover ran 2229-2367
on a quiet machine on 2026-11-20.) A clean number needs a quiet machine: `bench_train.py` with nothing else
training.

**The trainer** (py-spy, 90 s, main thread): rollouts 87% of its wall, almost all waiting on workers; the
PPO update 13%. Inside the update, `SymmetricPPO._first_layers` (the z-gain's column lookup, rebuilt every
minibatch with a `.cpu()` GPU sync) ~20% of it and `_imitate_pool` ~24%.

**A worker** (py-spy, 4 of 12): 72-75% playing, 19-23% waiting; a rehearsal worker on a lighter stage plays
49% and blocks 31% in `send` (its finished rollout waits for the trainer to read it: idle, not work). Of the
playing time: the env step ~76%, the learner's actor forward ~21% (the MoE, memory-bound at batch 1: each of
12 processes streams its ~9 MB of weights every step; the plain MLP was 10-15%).

**The env step**, per drills_advanced episode type (`scripts/bench_env.py record --type T` with the live
policy, then replayed exactly under cProfile; 8.3-10.9 ms a step under that load):

| block | share |
|---|---|
| `observe` (A; B's is inside B's turn) | 20-25% |
| B's turn (`drive_b`: B's observation, its frozen policy ~5%) | 14-18% |
| `begin_step` / `plan` (IK, both wrestlers) | 12-15% |
| `Gait.step` | ~11% where the gait runs |
| `evaluate` (rewards, strategies) | 8-10% |
| `mj_step` (4 substeps) | 4-5% |
| grips, actuate, knee stops, muscles | ~12% |

Within observe: `_reach_obs` 5%, `_balance_obs` 4.4%, `_touch_obs` 4.1%, `_segs` 4.0%, `_balance_points`
3.1%, `foot_pressure` 2.2%. Spread over all of it, numpy's per-call dispatch on 3-vectors: `np.cross` 3.6%
(8.9k calls), `norm` 3.0% (64k), `clip` 2.4% (43k), `moveaxis` 2.2% (np.cross's), `solve` 2.1%.

## Phase 4 targets (in order; each checked exact before measured)

1. **The update, exact** (~13% of wall): `_first_layers` once per update, not per minibatch; look at
   `_imitate_pool`. Checked by the training golden.
2. **Env Python, exact** (plan step 3, never done): scalar `math` for 3-vector `cross` / `norm` / `clip`
   (same IEEE operations, so bit-identical), then the observe blocks and the IK. Checked by
   `bench_env.py time` (every observation and reward) and the env goldens. Target ~25% off a step.
3. **Several envs per worker** (plan step 2's first half): 24 envs on 12 processes batches the actor forward
   (the weights streamed once for 2 steps) and evens the load (each process a mix of main and rehearsal
   envs). Changes no PPO semantics; needs a clean `bench_train.py` A/B.
4. B's frozen policy and observation: B's observation could skip blocks B's policy doesn't read.

## Phase 4 so far (2026-12-11)

- Done, bit-exact (0820f1f): `mathutil.norm` / `cross` / `clip` in place of numpy's 3-vector calls in the hot
  files (+6-12% env steps/s on drills_advanced: push 141.8 -> 158.8, pull 134.1 -> 142.2, lift 129.3 -> 141.7,
  HEAD vs new alternated, best of 3), and the z-gain lookup once per update. Goldens, checks, training golden
  unchanged.
- The env step's profile is now flat (largest self time: `plan` 5%, `mj_step` 5%, `observe` 4%): more exact
  micro-work gives a few % per function.
- The learner's actor at batch 1 is memory-bound: ~6.5 MB of weights read per call (`expert_in` 575 -> 2048
  alone 4.7 MB, ~0.33 ms), ~1 ms a call on the loaded machine. Per env step: batch 1 1.00 ms, batch 3 0.39,
  batch 4 0.36 (batch 2 hits a slow kernel path: 1.57). Batched rows differ from batch-1 rows by ~3e-7 (as the
  trainer's batched forward already does), harmless to PPO (the ratio uses the trainer's own forward).
  So several envs per worker (3-4) would cut the actor's ~21% of a worker's time by ~2.5x and even out
  the load; it changes n_steps per env (6144 / n_envs), so it needs a decision and a clean A/B.

### Several envs per worker process (2026-12-11)

`train.py --procs P` (sumo/worker_rollouts.py): P worker processes, each stepping n_envs / P envs together with
one batched actor call a step; env i in process i % P, so each process holds a mix of main and rehearsal envs.
With one env a process (the default) the code path is today's, bit for bit (training golden unchanged).
`bench_train.py` on the live drills_advanced line, ladder paused, nothing else training, alternated twice,
every layout ~6144 samples an update:

| layout | env-steps/s | rollout / update per iteration |
|---|---|---|
| 12 envs, 12 processes, 512 steps (today) | 773 / 777 | 6.6 s / 1.3 s |
| 36 envs, 12 processes, 171 steps | 896 / 896 (+15%) | 5.6 s / 1.3 s |
| 48 envs, 12 processes, 128 steps | 947 / 962 (+23%) | 5.1 s / 1.3 s |

Today the main workers were busy 65-69% of a rollout and the rehearsal ones 29-36% (they set nothing: the
slowest main worker ends it). With 4 envs a process the load evens out per process, and the actor is read
once for four steps. Not yet adopted: 128 steps an env is a shorter rollout per env (more episodes cut at a
rollout's end and bootstrapped by the critic), a training change, so it goes through the A/B queue's cost phase
first. The update is now ~20% of an iteration (1.3 s): the next target.
Adopted 2026-12-12: the envs_per_proc A/B (cost phase: pooled 72 gained / 85 lost, p 0.34; drills_advanced 7 / 4)
promoted `SUMO_ENVS_PER_PROC=4`, and its 4-chunk probation kept it (73 / 78, p 0.74). Ladder chunks went from
~2h00 to ~1h35 (rung checks and evals included).

### The PPO update (2026-12-12)

Profiled alone (a scratch harness: train.py on a copy of the live run up to its first update, then
`SymmetricPPO.train` replayed from a snapshot, timed, under cProfile and the torch profiler): 20 minibatches
took 1.8-2.1 s, with ~3400 CUDA syncs an update, each stopping the CPU until the GPU caught up, so kernels
never queued ahead. Where they came from, and the exact fixes (sumo/symmetric_ppo.py):

- Adam's step counts: a load maps them to the GPU, and Adam reads every one back each step (`_get_value`, 58
  a minibatch, ~0.7 s). `train()` moves them to the CPU (Adam's own default for a fresh optimizer).
- `torch.distributions` argument checks: a sync per distribution built (~0.55 s). Off during the update;
  a check after it raises on non-finite weights, which is what those checks stopped before.
- `.item()` per logged term per minibatch: kept on the device, read once after the update (approx KL as
  float32 arrays, as SB3's `.cpu().numpy()` gave them, so the KL-adaptive learning rate sees the same mean).
- Minibatches: SB3 copies each from numpy (a blocking copy each); the rollout goes to the device once an
  update and each epoch's permutation once, and minibatches are cut there.
- The imitation pool: the per-row writes of self rows' fixed dims (~600 small GPU writes) became one
  `th.where`; the per-row normalization reads precomputed mean / std.
- `_project_log_std`: its permutation index cached on the device.

Syncs an update: ~3400 -> ~120. Update time, same harness, ladder training beside it (so noisy): best
1.80 -> 1.17 s, median 2.07 -> 1.42-1.46 s. What remains is GPU work (matmuls ~0.55 s, the MoE's bmm
included): the update is now GPU-bound on the RTX 2070. Bit-exact on the CPU (training golden: same digest
as HEAD's code, `1a17388b2bf188c1`); on the GPU the update isn't reproducible even against itself (two runs
of one snapshot differ up to 2.8e-4 in a weight, new vs old code 3.3e-4).

Left, not exact: the symmetry loss recomputes the actor and critic on the minibatch evaluate_actions just
ran (~20% of the update's GPU work could be shared, but the sums' order changes, so it would need an A/B
for ~3% of wall time).

