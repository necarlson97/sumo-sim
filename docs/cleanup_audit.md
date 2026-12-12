# Cleanup audit (2026-12-11): Phase 1 of the clean-up

Phases (agreed 2026-12-11): **0** a safety net (pytest, coverage, golden trajectories: done, `tests/README.md`),
**1** remove switches, orphans and duplication (this audit; in progress, see Progress below), **2** unit tests with
high coverage of the deterministic parts, **3** benchmark training, **4** optimize and confirm.

How to read the verdicts: **BAKE IN** = the live value becomes the only behaviour, the switch goes;
**DELETE** = the off-in-practice path goes (git keeps it); **FOLD** = a flag always passed with one value
becomes the default and stops being passed; **KEEP**; **ASK** = your call. Mark this file up (strike a
verdict, write yours) and I'll work from it.

The rule every change in Phase 1 follows: **the goldens stay green** (`pytest tests/test_golden.py`). A bake-in
at the live value, a deletion of an off path, a fold, a move or a merge changes no golden; if one does,
the change wasn't what it claimed. The two bugs below are the exception: fixing them changes behaviour on
purpose and rewrites their goldens in their own commit.

The ladder re-imports the code at every chunk, so Phase 1 commits land on main while it climbs only once
their goldens pass (every commit then provably leaves training as it was).

## Progress (2026-12-11)

- §0: the pull hint's wait is its own `pull_hold_wait` 0.5 s (no golden moved: the hint's wait never decided
  an episode in them); `$SUMO_NOISE_FEET` and `--z-boost` removed (`train.RETIRED_FLAGS` drops them from the
  running ladder's command lines).
- §1-§5 DELETE verdicts: done, but for ladder.py's `--no-body-dr` / `--noise-beta` and its redundant `--teacher`
  / `--rehearse-teacher`, which wait for a ladder restart (its gate workers re-import ladder.py from disk
  mid-climb). gate.py's fallback for records without "b" is kept (one line; old runs' records still read).
- Bake-ins: the eight `$SUMO_*` stage switches (§1) and `SUMO_GAIT_SET`'s torso_kp_jog 0.92
  (data/gait_params.json); `stages.SWITCHES` keeps the table so older runs replay with them off;
  `runs/ab_queue/switches.json` is empty. Stage flags (§2): `pull_runner`, `charge_runner`, `runner_far`,
  `dodge_gait_force` (one golden moved, drills_advanced.dodge.bottom: the old close start's unused draw went).
- Folds (§4): train.py defaults are now the ladder's `--n-envs 12`, `--torch-threads 4`, `--teacher`,
  `--rehearse-teacher` (`--no-teacher` / `--no-rehearse-teacher` turn them off). Kept as flags, against the
  verdict: the never-passed hyperparameters (`--n-epochs`, `--gate-temp`, `--moe-balance`, `--floor-coef`,
  `--mirror-vf`, `--distil-lr`, `--difficulty-step` / `-window`): they are the knobs an A/B arm passes, not
  old paths. `--no-best` stays a flag (one-off runs keep best.zip by return).
- §6 so far: `sumo/ladder_log.py` (the train lines, 7 readers), `sumo/runs.py` (live.py's run lookups, 16
  importers; `add_policy_args` / `policy_of`), `lower_priority` in `sumo/full_speed.py`; `$SUMO_POLICY_DIR`
  makes the goldens hermetic. Still to do: `make_rung_env` (needs the rung table out of ladder.py), copy_policy,
  the Godot launch helper, `--stage-set` parsing.
- §7: `sumo/stages/` is a package (base, standing, locomotion, run, goto, bout, drills, recovery, registry),
  every name re-exported; goldens unchanged. Not yet: Drills.evaluate per slot, SumoEnv's split.
- §8 (Phase 2): unit tests for the pipeline's decisions (`tests/test_gate.py`, `test_difficulty.py`,
  `test_teacher.py`, `test_ladder.py`, `test_symmetric_ppo.py`; 66 tests, ~25 s, tests/README.md). Coverage
  with them, the goldens, checks and the training golden (2026-12-11):

  | module | before | now |
  |---|---|---|
  | `gate.py` | 0% | 98.7% |
  | `difficulty.py` | 72% | 100% |
  | `teacher.py` | | 98.1% |
  | `symmetric_ppo.py` | 69% | 82.0% (the rest: `train()`'s distill / anchor / cost branches) |
  | `ladder.py` | 0% | 20.5% (rung bookkeeping; the climb loop, gate runs and regression spawn processes) |
  | `train.py` | 63% | 64.9% |
  | `worker_rollouts.py` | 72% | 76.4% |
  | env side | | env 95%, wrestler 96%, gait 93%, stages 85-97%, strategies 84% |

  Still at 0%: `train_info.py` (the panel's reader), `ab_queue.py`, `sumo/runs.py` (lookups over the real runs
  folder). Next for tests if wanted: ladder.py's chunk loop on a fake train.py, ab_queue's verdict rules.

---

## 0. Found along the way: two bugs, one no-op (decide first)

1. **`Drills.pull_give` is defined twice in one class** (`sumo/stages.py:3534` `pull_give = 0.5  # s`, then
   `:3676` `pull_give = 0.6  # 0: the old _overcommit`). The second wins, so the pull hint's timer at
   `:4804` (`env.t - self._hold_t0 >= self.pull_give`) waits **0.6 s, not the 0.5 s written**, and the give
   fraction is what the hint's timer reads. Verified. Fix: rename the timer `pull_hint_after = 0.5`
   (behaviour change: a golden update for pull episodes) or `= 0.6` (no change, just honest). **ASK: 0.5
   or 0.6?**
2. **`SUMO_NOISE_FEET=3` does nothing on the live ladder.** It's read only in `train._noise_cap`
   (`train.py:755`), which runs only with `--noise-shrink`, and the ladder runs `-NoiseShrink none` since
   the multi-expert switch-over (today). The pow3_feet_cost win it came with was under the noise cap.
   Verified. **ASK: delete it with the cap, or is the feet noise wanted back some other way?**
3. **`--z-boost 3.0` is a no-op on the multi-expert policy** (`train.py:1338` skips it for MoE; once-only
   anyway). DELETE the flag and the rung's `z_boost`.

## 1. Environment switches (`$SUMO_*`)

43 names read. The live ones are in `runs/ab_queue/switches.json`; old runs' switches are re-applied by
`live.py` through `stages.SWITCHES` / `apply_switches` (only viewer faithfulness depends on that: baking a
switch in shows old runs with the new behaviour; obs blocks are dropped for old layouts by `layout_map`).
`ab_queue.py`'s `EXTRA_SWITCHES` / `CLEARED` lists and `ladder_post_human.ps1` need the same edits.

| switch | what | live | history | verdict |
|---|---|---|---|---|
| EARLY_CUT | settled episodes end as timeouts (25% run on) | 1 | a fix 12-04, on since | **BAKE IN** |
| GOTO_CAPTURE | capture-shaping potential in goto stages | 1 | won O1 (+0.05) | **BAKE IN** (GotoOpponent) |
| RISE_PACE | 0.7 m/s rise-track label after shikiri | 0.7 | the shikiri_rise fix | **BAKE IN** |
| RUN_HEAD | Run's head cost on sustained jitter (1.5 s, 2.0) | 1.5,2.0 | won harm guard 12-06 | **BAKE IN** |
| RUN_TRACK_POW | tracking pay (1 - shortfall/asked)^3 | 3 | promoted 12-07 | **BAKE IN** |
| SELF_SEGS | own skeleton block (v16) | 1 | won twice, promoted 12-10 | **BAKE IN** |
| OPP_SEGS, REACH_OBS | opponent skeleton, per-hand reach (v15) | 1 | lost phase 1 (opp_sense), on by your call at the switch-over | **BAKE IN** (the live line) |
| GAIT_SET | gait param override for A/B arms | torso_kp_jog=0.92 | abH1 won | **BAKE** 0.92 into `data/gait_params.json`; **KEEP** the mechanism |
| NOISE_FEET | feet noise cap (see 0.2) | 3, no-op | | **ASK** |
| IMITATE_STD | imitation gap in noise stds | off | lost | **DELETE** |
| ELBOW_BEND | elbow free angle | off | lost twice | **DELETE** |
| RUN_STRETCH, RUN_PULL, RUN_SPRINT, RUN_ACCEL_PAY, RUN_LUNGE_PULL, RUN_LUNGE_LABEL, RUN_LUNGE | run-rung variants | off | each lost its A/B | **DELETE** (+ `Locomotion.track_free_over`, the `_pull_t0` fade, `pull_strength`; check strafe's pull first) |
| GOTO_WALK | goto_opponent walk-command episodes | off | lost (W1) | **DELETE** |
| GOTO_INTENT | intent label on GotoFacing (not in SWITCHES) | off | lost; stage retired | **DELETE** |
| TISSUE | pre-11-19 uniform tissue | off | unused since | **DELETE** |
| SHIKIRI_IK, CROUCH_TABLE | re-solve hook, alt crouch table | off | never set | **DELETE** |
| LIFT_FORM | lift form pay | off | parked with lift_script | **ASK** (with §2 lift_script) |
| HUMAN_STATE + ab_queue `CLEARED` (OPEN_LIMITS, TARGET_FILTER, PD_RAMP, OPEN_RAMP, OPEN_K, PD_K, TARGET_JITTER, TARGET_FIR) | set, never read | | removed from code in c1adc7a | **DELETE** the lists |
| SHIKIRI_TABLE, LEG_TEST, MUSCLE_TEST, MUSCLE_SAT, BENCH(_WARMUP, _ITERS), WRESTLER, SA_KEY | diagnostics / infrastructure | | documented tools | **KEEP** |

After this: 12 switches, all tools. Every baked one also leaves `tests/golden_switches.json`.

## 2. Stage flags acting as switches (`sumo/stages.py`)

| flag | live path | verdict |
|---|---|---|
| `Drills.pull_runner` (3668) | on (12-07) | **BAKE IN**; delete the old walker path |
| `pull_overcommit`, `overcommit_cp`, `_overcommit` (3538, 4009-4030) | dead while `pull_give > 0` | **DELETE** |
| `pull_give_mode` "grip", `pull_give_all` (3683, 3692) | unused variants | **DELETE** |
| `charge_runner`, `runner_far`, `dodge_gait_force` (3820-3837) | on | **BAKE IN** (snapshot_check sets charge_runner) |
| `DrillsAll.lift_script` + `lift_t_step`, `lift_wrap`, `lift_press`, `lift_lean_in`, `lift_lean_bal`, `lift_hips_fwd` (5150-5290, ~140 lines) | off: "until it wins helped" | **ASK** — parked experiment |
| `lift_assist_cap` (5148) | uncapped is live | **DELETE** the cap branch |
| `Locomotion.clock_ask` + `clock_v0/v1/top` (940) | off; lost 11-25 | **DELETE** |
| `GotoOpponent.walk_share` + `walk_*`, `_walk_ep` (3096) | off (GOTO_WALK) | **DELETE** |
| Drills `belt_*` off defaults, on in DrillsAll | inert in drills_simple | **BAKE IN** DrillsAll's (low value) |
| `self_distills`, `turn_label_carry`, `arm_label_carry`, `force_helped`, `strike_walk`, `moment_sized` | tools / live config | **KEEP** |

## 3. Retired and back-compat paths

| what | needed by | verdict |
|---|---|---|
| `OBS_LAYOUTS` v0..v16, `layout_of`, `_pad_action` | frozen B: stand_perturbed is **v0**, harder_perturbed v10, goto_opponent v12, run v14; milestones | **KEEP** (costs nothing; v0 is live) |
| `body_tune.PAST` | every frozen B | **KEEP** |
| `Run._ramp_s` / `set_dial("ramp")` | no run has a ramp dial | **DELETE** |
| `set_honest_label`, `--honest-label`, `--body-dr`, `--push-scale` aliases | no callers | **DELETE** |
| goto_facing: retired rung, `GotoFacing` (227 lines), still in rehearse lists, montage | montage, probe tools | **ASK**: drop it from the rehearse lists either way; keep the class for the montage, or delete it |
| `StaticOpponent` + `train.py --opponent` + ladder's `rung.get("opponent")` branches | nothing on the ladder | **ASK** (lean DELETE) |
| `LiftOnly` stage | lift_rl (today's experiment) | **ASK**: after the lift question closes |
| difficulty.py per-type fallback, ladder's `body_dr.json` / `push.json` fallbacks | archived runs resuming only | **DELETE** unless archived runs must resume |
| gate.py pre-11-24 records lacking "b" | old evals | **DELETE** |
| `measure.py` whole-file read for headless replays | the viewer | **KEEP** |
| `train_info.side_bars()` (always `[]`, human.py stub) | live.py calls it | **DELETE** |
| `docs/refactor/` (the 11-24 refactor's working notes, "delete once done") | | **DELETE** after moving anything still open here |

## 4. train.py and ladder.py flags

train.py has 77 flags. The ladder passes the same constants every chunk through three layers
(`ladder_switches.ps1` -> `ladder_post_human.ps1` -> ladder.py -> train.py).

- **FOLD** (always passed with one value; becomes the default): `--n-envs 12`, `--torch-threads 4`, `--teacher`,
  `--rehearse-teacher`, `--no-best`, `--mirror-ramp 2e6`, `--kl-lr 0.01` (ASK), `--caps 10` and `--min-log-std
  -2.303` (ASK: they're the multi-expert line's settings).
- **Constants, not flags** (never passed): `--floor-coef`, `--mirror-vf`, `--difficulty-step`,
  `--difficulty-window`, `--distil-lr`, `--gate-temp`, `--moe-balance`, `--n-epochs`.
- **DELETE**: `--opponent-pool`, `--cost-mode` (+ the `reward` cost path), `--z-boost`, `--lockstep` (+
  `sumo/cpu_rollouts.py`; ASK: the 11-20 perf baseline), `--noise-beta` (+ `sumo/colored_noise.py`, the worker
  noise path), the aliases above; ladder.py `--no-body-dr` (+ NO_BODY_DR threaded through job tuples),
  `--noise-beta`, `--rehearse-frac`.
- **ASK, the way back from the multi-expert switch-over**: `--noise-shrink` (+ `_noise_cap`), `--reset-stuck`
  (not ported to MoE), `--target-kl` / `--clip-range`. Proposal: keep until the switch-over has passed a rung,
  then delete; `pre-multi-expert` keeps them anyway.
- **KEEP**: everything the live line or a documented tool passes (stage, steps, run-name, init, rehearse*,
  imitate, z-gain, anchor, intent-label, trunk-floor, caps, wrestler, bodies, arch/experts/distil-*, input-lr,
  dials and difficulty-*, seed, save-every, lr, ent-coef, min-log-std, mirror, distill*, stage-set,
  allow-unimitated, obs-window/count, n-steps/minibatches, device).

Dead paths inside the trainer: `SymmetricPPO(sym_coef=1.0)` default undone by four `set_symmetry(0.0)`
calls (default 0 removes them); CAPS' spatial term (`caps_s`, `caps_sigma`, never on);
`worker_rollouts._FastActorCritic.__call__` / `predict_values` and the value-net build (unused: rollouts
take `.act`, values in one batch); ab_queue's `--human` regex and `human.json` copy.

## 5. scripts/ (62 files, 19k lines)

All 64 `sumo/` modules are imported by something; none is orphaned.

- **DELETE**: `strength_table.py`, `push_falls.py` (+ the `push_log` hook, stages.py:846), `label_fit.py`
  (concluded), ~510 lines. `lift_rig_table.py` -> a `--table` mode of `lift_rig.py`.
- **ASK, after the lift question closes**: `lift_capacity`, `lift_rl`, `lift_check`, `lift_farm_check`,
  `lift_rig` (~1,660 lines, all 12-08..12-11, in use).
- **ASK**: `distil_accept.py` (the migration is done; keep for future distillations?), `turn_probe.py` (lean
  delete), `warm_start_walk.py` (only for a fresh walk_forward climb), `report_card.py` (looks live but
  undocumented: keep and document?).
- **Stale defaults** (point at runs that moved; should go through `run_dirs.path`): strike_lab.py:47,
  leg_lab.py:165 (`runs/snap_da_20M`), lock_check.py:248, continue_bout.py:31 (`runs/_live/...` of passed rungs).
- **Stale references**: `step_apart.py` (live.py, train.py:1027, env.py:401, ladder_pid.py:99,
  train_info.py), `lift_probe.py` (CLAUDE.md, strategies.py), `distil_policy.py` (never written:
  moe_policy.py:19, multi_expert.md), `build_run_guide.py` / `mocap_lab.py` (running.md, locomotion.md).
  CLAUDE.md has two broken escapes: `scripts	une_gait_policy.py`, `scriptsar_islands.py`.

## 6. Duplication (DRY)

Ranked by how much they'd remove:

1. **"The env as the ladder's worker / gate sees it"**: wrestler env var, rung, opponent, athlete, body
   difficulty, dials at the rung's difficulty, per-type dials. Re-implemented in ~15 scripts (probe,
   lift_check, lift_farm_check, lift_rig, lock_check, tune_gait_policy, label_fit, strike_lab, gate_replays,
   capacity_check, live, report_card, montage, distil_accept) and 5 places in ladder.py. -> `sumo/rung_env.py`
   `make_rung_env(stage, wrestler, dials="gate"|"now", ...)`.
2. **Library code living in CLI scripts**: 16 scripts import `live.py` (`parse_run`, `current_ladder_run`,
   `run_info`, `lower_priority`), ~18 import `ladder.py`, and check_layouts / warm_start_walk import
   `load_init` / `widen_obs_rms` from train.py; train.py's frozen-teacher / silence / mask helpers
   (train.py:484-742) are library too. -> `sumo/runs.py` (run lookup, run_info, policy resolution) and
   `sumo/policy_io.py` (load_init, widen, frozen_teacher, copy_policy).
3. **Parsing ladder.log's train line**, seven ways (ab_queue, bench_train, capacity_check, report_card x2,
   live, train_info). -> `sumo/ladder_log.py`.
4. **Policy selection flags** (`--run/--which/--model` -> zip) in 7 scripts. -> `add_policy_args` /
   `resolve_policy`.
5. **Copying a policy zip + vecnormalize (+ rung_start.txt)** in 6 places. -> `copy_policy`.
6. Smaller: `--stage-set K=V` parsing (train.py, probe.py, two float-only copies); `rung_start.txt` ->
   `set_progress` (5 scripts); `wilson()` twice (+ gate.py's); the Godot exe path and launch in 6 scripts
   (-> `sumo/godot.py` with CLAUDE.md's deadline pattern); `lift_lab.body()` vs `roster.body_named`;
   background priority + `torch.set_num_threads(1)` (-> `full_speed.background()`); the frozen-teacher
   load done three times in train.py; six lazy `FrozenPolicy(find_policy(...))` blocks in stages.py.

## 7. Structure

- **`sumo/stages.py` is 5,888 lines; `Drills` alone is 1,700** (168 class-level tunables, `evaluate` 400
  lines, `opponent_action` 220). Proposal: a `sumo/stages/` package, one module per family (`base`,
  `locomotion`, `run`, `recover`, `goto`, `drills` with per-slot helpers, `bout`), `stages/__init__` re-exporting
  today's names so no import changes; then split `Drills.evaluate` per slot. Pure moves: goldens unchanged.
  78 dated history comments in stages.py ("until 2026-11-..") : keep the why, move the history to
  experiments.md where it's only history.
- **`SumoEnv` is 1,600 lines** in one class: observe (per block), step, recording. Split observation blocks
  into functions per block (they're already documented per block), recording into `sumo/recording.py`.
- **train.py is 1,443 lines** of which ~260 are library (above); after the folds its `main` shrinks a lot.

## 8. Coverage (what nothing exercises)

From the goldens, the check scripts and a 6k-step `train.py` chunk with the live rung's flags (workers
followed). The env side is well covered already: `wrestler` 97%, `env` 94%, `gait` 94%, `stages` 88%,
`strategies` 85%. The training side much less: `symmetric_ppo` 69%, `worker_rollouts` 72%, `train.py` 63%,
`difficulty` 72%, and **`ladder.py`, `gate.py` and `train_info.py` 0%**: the pipeline's decisions are
untested. That's Phase 2's main target (the gate's verdicts, difficulty steps, the ladder's state machine,
PPO's extra losses: anchor, distill, floor, cost critic were never reached in the probe chunk).

Never-executed code that confirms the verdicts above:

| never run | lines | matches |
|---|---|---|
| `DrillsAll._lift_prior`, `_lean_in`, `_wrap_holds` | ~145 | §2 lift_script (ASK) |
| `Drills._overcommit` (17 of 24) | | §2 DELETE |
| `Run._lunge_pull`, `Locomotion.pull` (11 of 14) | | §1 RUN_* DELETE |
| `GotoOpponent._walk_vel` | | §1 GOTO_WALK DELETE |
| `GotoFacing.intent_velocity` | | §1 GOTO_INTENT DELETE |
| `strategies.LegsWatch` (whole class), `SlotTracker._lift_form` | ~60 | leg slot: leg_lab only, not a rung (KEEP until the legs slot is built or dropped: ASK) |
| `train._noise_cap`, `ResetStuckCallback`, `_widen_moe`, `boost_input_lr` | ~120 | §4 ASK (the way back), `--input-lr` (KEEP, A/B tool) |
| `worker_rollouts._FastActorCritic.__call__` / `predict_values` / `_mlp` | | §4 DELETE |
| `SymmetricPPO._flat_batches`, `load_cost_critic` | | sumo rung only (KEEP; Phase 2 test) |
| `env.render`, `env.end_recording` | | render: ASK (any caller?); end_recording: continuation (KEEP) |
| whole modules: `cpu_rollouts`, `colored_noise` | | §4 DELETE |

(Whole modules at 0% that are tools, not training: world*, interview, honbasho, highlights, controls,
continuation, bout, tinkerer, milestones, distil, unit_reset, obs_rescale, ab. Not dead: just not reached by
these runs.)

The harness had one gap, found here: the run rung trains with an intent label on every worker, which the
goldens didn't set (`_intent_row` never ran). Cases now carry their rung's `intent_label`.

## Proposed order for Phase 1

1. The two bugs (§0), each its own commit with its golden update.
2. Pure deletions of lost / never-set paths (§1 DELETE, §2 DELETE, §3 DELETE, §4 DELETE, §5 DELETE): goldens
   unchanged.
3. Bake-ins at live values (§1, §2): goldens unchanged with `golden_switches.json` shrinking alongside.
4. Folds and constants (§4): the ladder's command line shortens; ab_queue copies it, so wait for the queue
   to be idle.
5. DRY helpers (§6), then the stages package split (§7): pure moves.
