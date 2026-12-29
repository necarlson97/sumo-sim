# Migration to a multi-expert actor (design, 2026-12-09)

The plan for replacing the actor's plain MLP (512-256-128 ELU, SB3 `MlpPolicy`) with a mixture of experts, and for
moving the live policy onto it. Background: `docs/capacity.md` (why the net learns slowly, the Won et al. comparison, the
distillation plan this builds on). Not built yet; this is what to build and how to judge it.

## Decisions and status (2026-12-10)

Decided with the user before building:
- **Inputs:** every student sees its own body segments (`self_segs`) from the start. The fresh net doesn't
  share the old net's trouble learning new inputs (`self_segs_run2` passed once the weights could grow).
  `opp_segs` and `reach` follow in the first chunk that trains on contact. The students' first-layer weights on
  them were still random (zero inputs get no gradient), so train.py now silences never-varied inputs on `--init`
  and measures their scale from the first rollout they vary in (`silence_flat_inputs`, `MeasureSilencedCallback`;
  checked on xF: no change with the switches off, none in the first actions with them on, gradient flowing).
  Decided 2026-12-10: both switches go on (`ab_queue.py switches SUMO_OPP_SEGS=1 SUMO_REACH_OBS=1`) at the
  switch-over (phase 6), when the ladder resumes on drills_advanced; not in moe_fertility_run / moe_learner_run,
  which test on the run rung.
- **Normalizer:** fresh, with a long memory. Each student measures its own input statistics from the distillation's
  states (windowed to ~1e7 samples there, `train.py --obs-window`, `sumo/frozen_rms.py`). Training it on with that
  window failed (2026-12-11, moe_fertility_drills): in one 12M-step rung the stats re-measured themselves from the
  rung's mix (median input scale +34%, the 90th percentile mean shift 0.42 sd; the teacher's, counted over 2.5B
  samples, didn't move) and x lost recover (0.49 to 0.08) and harder_perturbed (0.31 to 0.04). Its weights hadn't
  forgotten: its end weights with its start normalizer scored recover 0.41 and harder_perturbed 0.24, level with c;
  its start weights with the end normalizer collapsed (`runs/probe/norm_swap/`). So a student trains on with
  `--obs-window 1e9 --obs-count 1e9` (`frozen_rms.trusted`: counted as 1e9 samples, so a rung moves it ~1%; saved
  with it, so later chunks keep it) and stale stats still fade over the ladder.
  Held columns (the asked speed) keep the teacher's values. Reward scale is the teacher's.
- **Noise:** re-picked by test, not copied blindly. Students start at the teacher's log-std. `moe_learner_run`
  tests a wider floor (σ ≥ 0.1, no 4x cap) against it.
- **Updates:** both bigger batches and bigger steps. A bigger batch gives a less noisy gradient, which is what
  justifies a bigger step. Tested together on top of the noise arm in `moe_learner_run` (nb: 49k samples per
  update in 8 minibatches, KL target 0.02), since KL per step depends on the noise.

Built (commits 7a8ce6e, 2f001bf and after):
- **`sumo/policy_net.py`:** every tool reaches the actor through it. Bit-exact on the MLP.
- **`sumo/moe_policy.py`:** the multi-expert policy. `train.py --arch moe` and its options; `--n-steps`,
  `--minibatches`, `--n-epochs`; `--obs-window`.
- **`sumo/distil.py`:** `train.py --distil-from` / `--distil-also`. Several students share one run's states
  and take turns driving.
- **`scripts/distil_accept.py`:** phase 4's gates.
- **`ab_queue.py`:** per-arm `init_from` / `drop_args` / `drop`, `keep_rehearse`, and `runs/ab_queue/ladder_paused`.

The M student is `--arch moe --experts 1 --expert-hidden 512,256,128 --expert-inputs F`: a LayerNorm + SiLU MLP of
today's shape, with an idle one-output gate.

**Running:** `distil_v1`: the live policy into xP (main), m, xF and xPC, 30M steps, over drills_advanced plus all 13
other passed rungs (`runs/probe/open/distil_v1.sh`). Then `distil_accept.py`, then the queued A/Bs
`moe_fertility_run` and `moe_learner_run` (`runs/ab_queue/_specs/`; their rules are written).

**Results so far:**
- `moe_fertility_run` (run rung, 2026-12-10): c (the teacher) won. x beat m on hold but not by the bar; x kept its
  skills, m didn't. Every arm sat at kl-lr's 1e-5 floor.
- `moe_learner_run` (from xF, 2026-12-11): n (σ ≥ 0.1, no 4x cap) won: ramp_hard hold 0.674 against x's 0.571, run
  gate 0.71 against 0.32. nb's bigger batches added nothing over n.
- `moe_fertility_drills` (drills_advanced, teacher vs xF, both on n): c won. x +0.027 ± 0.028 on drills_advanced,
  but lost recover and harder_perturbed to its windowed normalizer (above).
- `moe_fertility_drills2` (2026-12-11): the same test with the student's normalizer on the long memory; rule
  unchanged. c won by the rule: x +0.040 ± 0.027 on drills_advanced (39 gained, 27 lost of 300; the bar +0.05 at
  2 se). Retention held: recover 0.488 (c 0.419), harder_perturbed 0.287 (c 0.263), goto_opponent 0.41 (c 0.31),
  drills_simple 0.44 (c 0.40), run 0.07 (c 0.12); pooled 65 gained / 48 lost against c. c's numbers matched the
  first drills test exactly (training and evals are deterministic).

**Decided 2026-12-11: switch to xF anyway** (the user's call, over the rule's verdict). xF is level with or ahead
of the teacher on five of six evals; it is the architecture fresh bootstrap runs use, and its fresh net can still
learn new inputs (opp_segs, reach), which the old net struggles with (docs/capacity.md). The ladder resumes on
drills_advanced from `moe_fertility_drills2`'s x arm (12M steps past xF), with `--min-log-std -2.303` every chunk
and no noise cap (`ladder.py --min-log-std`; `ladder_switches.ps1`), the normalizer's long memory saved with it,
and `SUMO_OPP_SEGS=1 SUMO_REACH_OBS=1`. The teacher's line is archived as it was.

Reviewed before the switch-over (2026-12-11), and fixed:
- On resume the new inputs would never have been measured: the x arm's `--init` had reset them to variance 1 and
  `--obs-count` kept it there, so `flat` missed them. train.py now also measures inputs whose first-layer weights
  are all zero at mean 0 (`silent_inputs`).
- Frozen teachers (goal distill, anchor, self-distilled cues) were loaded raw: a switched-on input reached them
  divided by ~1e-4 through random weights. Now `frozen_teacher` silences them as `--init` does.
- `--obs-count` pinned the fresh reward normalizer too (`--init` never loads it): the x arm of
  `moe_fertility_drills2` trained on rewards scaled ~8x c's (return variance 23 against 1435). Now it applies to
  the observation normalizer only. So on promotion the critic's output is scaled by sqrt(23.1 / 1434.8) to the
  ladder's settled reward scale.
- A saved multi-expert zip didn't keep its gate / expert columns (SB3 saves the algorithm's `policy_kwargs`, not
  the policy's constructor parameters), so a changed layout failed to load. `moe_policy.keep_cols` saves them.
- Found while promoting: every student arm of the three multi-expert A/Bs (moe_fertility_run's m and x,
  moe_learner_run's x / n / nb, both moe_fertility_drills' x) started from the student's own step count (30M)
  under the teacher line's `rung_start.txt` / `mirror_start.txt` (~1e9). So for their whole 12M steps the mirror
  loss's ramp never began (coefficient 0), and the locomotion curricula (`Locomotion.set_progress`) sat at the rung's
  start: guides and aid fully on, no head-steadiness cost. The teacher arms trained with all of those finished. So
  the student-vs-teacher verdicts compare different recipes as well as different nets; the learner test's arms
  (all students) share the confound. `ab_queue.py` init_from now puts the arm's zip on the source's step count
  (`set_zip_steps`), and the promoted line carries the teacher arm's count (2527657632), so its rung progress
  (1.55e9) and mirror ramp continue the teacher line's.

**Seeing the gate (2026-12-12).** Replays now record the gate's weights per step (replay "gate") and the viewer draws
them (`godot_viewer/gate_view.gd`: a stacked band per wrestler and a dial; CLAUDE.md "Gate view"). First reading, the
live policy on 6 drills_advanced probe episodes (`runs/probe/gate_test/`): the gate is soft. The top weight averages
0.23-0.30 (even: 0.125), entropy 1.81-1.95 of ln 8 = 2.08, the summed |Δw| ~0.04-0.07 a step, the top expert changing
5-37 times an episode. The episode types lean on different mixes (pull on 7 and 3, dodge on 8 and 3, push / belt /
strike on 2 and 5). So far it is a blend that shifts rather than a switch between experts. What each expert goes with
(contact, gait phase, falling, body) is the next question: an atlas over a larger probe batch.

**When to re-atlas (2026-12-16).** An atlas's captions say what each expert goes with; training moves that.
`scripts/gate_drift.py` measures how far: the atlas keeps a bank of raw observations (`bank.npz`, every 8th step,
~12k states, ~17 MB), and a later policy's gate is run over the same states with its own normalizer (one batched
pass, ~2 s a policy, no simulation). Per expert: its **share** then and now, its **identity** `r` (the correlation of
its weight then vs now across the bank: does it still rise and fall in the same situations?), and whether it now
correlates better with another (loaded) old expert than with itself (a **swap**); overall the mean JSD and where it
moved by stage / episode type. It says RE-ATLAS (exit 1) when an expert past a quarter of the even share has r < 0.8,
swaps, or its share moves past x1.5.

First calibration, the 12-12 atlas (`runs/atlas/live_20261212`, its bank played again on today's body) against the
lineage since:

| policy | JSD | same lead | r min | flagged |
|---|---|---|---|---|
| the atlas's own | 0 | 1.00 | 1.00 | |
| v14 (12-12 23:15) | 0.011 | 0.78 | 0.80 | |
| v15 (12-13) | 0.016 | 0.65 | 0.78 | 6 |
| v16 / v17 (12-14) | 0.019 | 0.64 | 0.74 | 6, 8 |
| live, 12-14 to 12-15 | 0.018-0.020 | 0.61-0.66 | 0.72-0.79 | one or two of 4, 5, 8 |
| live, 12-16 (new body) | 0.023 | 0.56 | 0.60 | 2, 4, 5, 7, 8 |

One checkpoint apart (500k steps) is r ≥ 0.996 (JSD ~0.0003); four apart r ≥ 0.988. Shares hardly moved (0.69-1.32
of even then, 0.75-1.32 now; none past x1.5) and nothing swapped: the experts keep their loads and drift in *where*
they fire, so identity is the measure that moves. On the live ladder it crossed 0.8 within about a day of training,
and the body's move to the new one (12-16) was the biggest single step (0.74-0.79 to 0.60). The JSD moved most on the
rung's own belt, lift and strike types, least on stand_perturbed. So: check drift whenever (seconds), re-atlas
when it flags or on the events (a body change, a rung passed, a new rehearsed stage, new experts).

Checked against a fresh atlas (`runs/atlas/live_20261216`, same seeds; it also has the run rung, now rehearsed): per
expert, the similarity of its two profiles (feature correlations, peak profile, weight by the groups both have)
against its drift r. Pearson 0.82 over the 8 experts, so r tracks how much an expert's atlas changed:

| expert | r | profile similarity | 12-12 draft | 12-16 draft |
|---|---|---|---|---|
| 1 | 0.93 | 0.80 | moving fast, turning, airborne / one foot | turning, moving fast, hips low |
| 3 | 0.91 | 0.85 | turned away, far from them, low effort | the same |
| 6 | 0.88 | 0.64 | moving fast, high effort, late | hips low, hands on them, close (stand_perturbed 44%) |
| 5 | 0.80 | 0.57 | high effort, helped, moving fast | moving fast, leaning far, high effort |
| 7 | 0.78 | 0.50 | the start, high effort, moving fast | moving fast, airborne / one foot, turning |
| 2 | 0.77 | 0.68 | high effort, moving fast, airborne / one foot | high effort, moving fast, late |
| 4 | 0.68 | 0.30 | gripping, standing tall | leaning far, far from them, hips low |
| 8 | 0.60 | 0.47 | hands on them, close, in contact (lift 74%) | in contact, hands on them, close (no type leads) |

The one plainly stale caption (4, its peak profile reversed) is the flagged one with the lowest r but one; 8 at the
lowest kept *what* it goes with and changed *where* (it left the lift drill). 6 changed caption unflagged at 0.88,
but much of its new profile is stand_perturbed, which this atlas weighs differently. So r < 0.8 stays the trigger;
treat 0.8-0.9 as "glance at the drafts". The atlas's own seed noise (12 episodes a job) is not measured yet.

Cost: an atlas plays 150-290 episodes (48-85k steps): ~3 min on 6 processes with the cores free, 14 min for the
12-16 one beside the ladder and an A/B, 45 min for the 12-12 bank's replay when a 6-worker gate eval ran too
(below-normal priority yields to all of them).

## Goals and non-goals

**What we want from it:**
- **Fertility.** It should learn new rungs and inputs faster than today's net, which has dead units, a stale normalizer
  and Adam state built up over ~2.4e9 samples.
- **Less interference.** One stage's training should overwrite less of another's.
- **Room to grow.** A new skill should be able to get an expert of its own without disturbing the rest.
- **Smooth transitions between strategies.** The gate re-blends the experts every step, so a switch from one strategy
  to another is a continuous move, not a jump between policies.

**Non-goals:**
- Mocap tracking. A style reward from mocap (AMP) is a separate, later question with its own doc.
- One expert per skill. Won's experts are basis functions, not skills. We don't label experts, and the rungs stay as
  they are.
- Changing the critic. It stays a plain MLP and is copied across exactly.

## Two rules: bootstrappable, and the migration is one-off

1. **Bootstrappable.** Someone who clones the repo, deletes our policies and runs `ladder.py` from the first rung gets a
   multi-expert policy trained from scratch. Once the bootstrap check below passes, the multi-expert actor becomes
   train.py's default for a fresh run. The ladder never runs a distillation step.
2. **The migration is one-off.** Our live policy is moved onto the new actor by distillation, once, so it starts from
   the most fertile place rather than retraining from the first rung. Humanization worked the same way: new users start
   on the human body, not the old one we started on. The distillation tool stays in the repo, but as a generic
   "distil a policy into another architecture" script for future migrations (`scripts/distil_policy.py`), not as a
   ladder step. `ladder.log` gets a NOTE, and the policy before the migration is kept (see "Returning to before").

## The architecture

```
obs (603) ──► VecNormalize ──┬──► gate: LN-MLP on the actor's 575 inputs ──► E weights w_t (softmax / T)
                             │
                             └──► expert inputs (a block subset) ──► E experts, each LN-MLP ──► E means m_e (36)
                                                                                        mean = Σ w_e m_e
critic: today's 512-256-128 ELU on all 603 (privileged included), copied as is
log_std: shared, state-independent, copied as is
```

- **Experts.** E = 8 to start, each 2 × 256, LayerNorm + SiLU, outputting the 36 action means. They are computed in one
  batched einsum (weights stacked `[E, in, out]`), not in a Python loop, so acting in the workers stays cheap. Their
  output layers start small, as SB3 initializes `action_net`.
- **Gate.** 575 → 512 → 256 → E, LayerNorm + SiLU, then a softmax with temperature T. Won used unnormalised,
  bounded weights; softmax keeps the blend convex, which makes it easy to read. An option to try, not a decision.
- **What the experts see.** This is the one real design question, so it is settled by measurement during
  distillation (phase 3), not decided here.
  - Option P (Won's): proprioception only: `self`, `self_segs`, `gait`, `clock`, `body`, `height`, `foot`, `touch`,
    `hand`.
  - Option F: everything the actor sees.
  - Option P+C: proprioception plus the command (`cmd`). Without mocap the motor prior argument for P is weaker, and
    eight blend weights may be too narrow a channel for all the variation the opponent causes in a 36-wide action
    while in contact.

  The measure is the KL to the teacher per stage after distillation, especially on contact stages
  (`drills_advanced`, `sumo`). Expert inputs are stored as block names and resolved through `env.block_slices`, so
  layout changes widen them the way `load_init` widens first layers today.
- **Smoothing.** None in v1. Our action filters (CAPS, the slews) already smooth the output. We measure gate chatter
  (mean |Δw| per step, and switches per second of the top expert) and add smoothing only if it shows. Smoothing would
  mean previous weights as an input (stored in the rollout buffer) or a recurrent gate, and SB3's PPO doesn't
  backpropagate through time.
- **Collapse.** If one expert ends up doing everything, the bases stop being bases. Two defences:
  - A load-balancing term: KL of the batch's mean weight from uniform, small coefficient, on by default.
  - Usage per expert per stage in TensorBoard and in `capacity_check`.
- **Size.** ~1.5 M actor parameters (8 × ~0.18 M experts plus a ~0.4 M gate), against 0.48 M now. A 2 × 128 expert
  variant (~0.7 M) is the same-size comparison. capacity.md's benchmark puts a 2.5 M LayerNorm net at ~1.7x the
  acting cost on the CPU and ~3.5x the update cost on the GPU, which is ~15-25% slower training overall. The real
  number is measured in phase 2.

Implementation: `sumo/moe_policy.py`, a subclass of SB3's `ActorCriticPolicy` that overrides `_build_mlp_extractor` and
`action_net` (the experts' heads are the action layer). Mirror loss, imitation, DAgger labels, the anchor, CAPS and
floors all act on the mean action, so `SymmetricPPO` needs no change. The `log_std` projection is unchanged.

## What touches the actor today

Each of these reaches into `mlp_extractor.policy_net` / `action_net` directly:

| where | what it assumes | under the new actor |
|---|---|---|
| `train.py` `mask_privileged` | first layer, columns past 575 zeroed | gate's first layer; experts never see `priv` |
| `train.py` `boost_input_lr`, `silence_unseen_opponent`; `symmetric_ppo._first_layers` (`set_input_gain`) | first-layer weights by observation column | every first layer reading that column (gate and/or experts) |
| `train.py` `load_init` (layout widening, action widening) | first layers by in-width; `action_net` by out-width | via expert / gate input maps; each expert head widened alike |
| `sumo/obs_rescale.py` | first layers | as above (rescaling must stay exactly action-neutral) |
| `sumo/unit_reset.py`, `scripts/unit_reset_check.py`, `scripts/capacity_check.py` | one hidden stack, ELU, `action_net` as head | per expert and gate; stuck test for SiLU (near-zero output and gradient, not "-1") |
| `sumo/worker_rollouts.py` `_FastActorCritic`, `sumo/opponent.py` `_fast_actor` | plain Linear/activation chain (else falls back to SB3, ~3x slower) | a fast path for the new actor too: these are a large share of a worker's step |
| `scripts/milestones.py`, `scripts/montage.py` | state-dict key names | key on the architecture |
| `scripts/warm_start_walk.py` | `forward_actor` | legacy; left on the MLP |

**Step one is a refactor:** a `sumo/policy_net.py` interface that every caller above goes through:
- `first_layers(policy)` → (weight, observation columns) pairs
- `hidden_stacks(policy)` → (name, layers, head) for unit tools
- `fast_actor(policy)` / `fast_actor_critic(policy)`
- `widen(state, old_layout, new_layout)`

It is done on the MLP first and must be bit-exact before the new actor exists. Old zips (milestones, frozen opponents,
the montage's pre-humanization policies) stay MLPs for good, so everything keeps loading both.

## Phases

### 0. Freeze the pre-migration state (after the running A/Bs)

- **Code.** Commit everything, then make a branch `pre-multi-expert` at that commit. main carries on.
- **Policies.** `runs/_live/` is gitignored, so the branch alone doesn't hold the live policy. Copy the live run's
  `latest.*`, `best.*`, `difficulty.json`, `rung_start.txt`, `run_info.json` and teacher files into
  `runs/pre_multi_expert/` and commit that folder's zips (allowed by the existing `runs/*/latest.zip` pattern). Also
  copy runs/median_run_rescaled, which the run rung's A/Bs start from.
- **The plasticity_run verdict (decided 2026-12-09: no arm passed).** The widened settings (k: `--kl-lr 0.1
  --target-kl 0.3 --clip-range 0.5`) only took the rate to 2.25e-5, ~2x, and gained nothing; the reset-only arm
  crashed and was never tested (capacity.md, "The trust region since the noise cap"). So phase 5 has no proven PPO
  setting to take: its arms run the ladder's (`--kl-lr 0.01`), and the trust region stays an open risk (see
  "Parked: the learner's own brakes" below). A fresh net under the 1e-5 floor may learn as slowly as the old one.

### 1. The refactor (bit-exact)

`sumo/policy_net.py` as above, on today's MLP. Checks:
- `snapshot_check.py`
- the same actions from `FrozenPolicy`, fast and slow paths
- one train chunk at a fixed seed with identical weights after it
- `rescale_inputs.py --dry` and `unit_reset_check.py` giving the same numbers as before
- `help_check.py`, `check_layouts.py`, `check_mirror.py`

Dev: ~0.5 day.

### 2. The multi-expert actor

- `sumo/moe_policy.py`, the fast paths, `--arch mlp|moe` plus `--experts E`, `--expert-inputs P|F|PC` and
  `--gate-temp T` in train.py. The architecture is recorded in `run_info.json`.
- TensorBoard gets each expert's mean weight overall and per stage, the gate's entropy, and |Δw| per step.
- `capacity_check` reports the same per expert.
- Measure acting and update time against the MLP with the ladder idle.

Dev: ~1 day.

### 3. Distillation (the migration itself, and the pilot)

`scripts/distil_policy.py --teacher Z --arch moe [...] --out DIR`:
- **States.** Every stage the live policy knows (the climbing rung plus its rehearsal set), each at the difficulty its
  rehearsal workers use, sampled in the rehearsal teacher's shares, with each stage's episode types.
- **Who drives.** DAgger: the teacher first, then the student with a probability rising to 1, the teacher labelling
  every state. The student's own mistakes get labels too. Falls and recoveries come from `recover` and `rise`'s own
  starts, so rare states aren't left to chance.
- **Loss.** The KL to the teacher under its σ: Σ (Δμ / σ)² / 2 per dimension. This is PPO's own measure, so a 0.01
  distillation KL means "one update's worth". The load-balancing term is added. The critic, `log_std` and VecNormalize
  are copied, not distilled.
- **Students, distilled side by side from the same states.** These tell apart what the fresh net does and what the
  structure does:
  - **M**: today's shape, made fresh with LayerNorm + SiLU. This is the plasticity control.
  - **X-P**, **X-F**, **X-PC**: multi-expert, the three expert-input options.
  - **X-2x**: if X falls short on any gate, a 2 × 256 / E = 12 variant (capacity: a gap only the bigger one closes).
- **Stopping.** Held-out KL per stage under 0.01, and flat. Expect 2-5 M states a stage, ~4-8 h in all (capacity.md).

Dev: ~1 day. Compute: ~6-10 h for four students sharing the teacher's labels.

### 4. Acceptance: does it keep what the teacher can do?

Write the bar before the numbers:
- **Every gated rung.** The student's gate score is not below the teacher's by more than 5 points, paired seeds (~128
  a rung, `probe_stats.py`).
- **Rare states, checked separately.** Fall recovery, rise, lunge, the run's ramps, and grips in drills_advanced: the
  places where the unit reset broke.
- **The whole loop.** A look at replays in the replay grid (`--cols=2`, student beside teacher, same seeds).

A student that fails is either distilled further or dropped. Pick by phase 5, not by the closest fit.

Compute: ~2-3 h a student.

### 5. Fertility: does it learn better than the teacher?

This is the reason for the migration. It runs through the A/B queue, with its rules written first
(`docs/ab_testing.md` (removed 2026-12-28 for `docs/trials.md`; `git show 05f2e61:docs/ab_testing.md`)).

| arm | what |
|---|---|
| c | the teacher (today's policy), plasticity_run's PPO settings |
| m | student M (fresh, same shape) |
| x | the best multi-expert student |

All three arms train on two held-out tasks, 20 M steps each:
- **The run rung at the hard dials.** It is stuck, and has rules (ramp_hard, lunge_hard) and bodies ready.
- **The climbing rung** (drills_advanced or whatever is live).

The rehearsal mix is on, so interference counts. Read it as:
- x vs c: is it worth it?
- x vs m: is it the structure, or just being fresh?
- m beating c while x matches m: fresh is what mattered. Keep the plain fresh net, and the experts are a later choice.

Compute: 3 arms × 2 tasks × 20 M, about 12-15 h.

### 6. Switch over

- The winner becomes the live policy. `ladder.log` gets a NOTE and a milestone `migrated_<arch>`.
- The old live run is archived as `_vN`.
- The ladder resumes on the climbing rung with probation: a deadline and a rollback point (`runs/pre_multi_expert/`),
  as phase 3 promotions have.
- If `x` won, `--arch moe` becomes the default for fresh runs once the bootstrap check (phase 7) passes. Until then
  fresh runs stay MLP, and the default records which.

### 7. The bootstrap check

A fresh multi-expert actor from the first rung (stand, then the rungs after it), against a fresh MLP, same seeds and
budget. The bar is that it reaches each gate in at most 1.25x the MLP's steps. This can run in parallel with phase 5
on spare cores, at lower priority. If it fails, fresh runs keep the MLP until it is fixed (the gate temperature and
balance term are the usual causes). The migrated live policy doesn't depend on it.

Compute: a few hours a rung, first 3-4 rungs.

## Afterwards (not in this migration)

- **Growing.** A new skill gets new experts: a new head whose gate logit starts at -∞ (bias -10), so nothing changes
  until training raises it. This answers plasticity loss without a migration, and is the reason to prefer experts over
  just a wider net.
- **Switching strategies mid-bout.** strategies.md §4: re-draw `z` with a small chance per second in training. This
  matters more for between-strategy fluidity than the architecture does. The gate is what makes the switch smooth
  once it is trained.
- **Style from mocap.** An AMP discriminator reward on locomotion and stances where free clips exist (CMU; Mixamo
  within its terms), A/B-able as one more reward term.

## Parked: the learner's own brakes (2026-12-09)

Two tests were set aside for this migration. They're written down here because neither is fully settled by it, and
both are the way back if the migration fails.

- **The unit reset alone (`--reset-stuck`, c vs r, 10 M on the run rung from `runs/median_run_rescaled`).**
  `plasticity_run`'s r arm crashed (GPU memory, four arms at once) and was never judged; the spec in
  `runs/ab_queue/_specs/plasticity_run/` with only arms c and r re-runs it. *Under the migration:* mostly moot at
  first, since a distilled student starts with no stuck units. It comes back later: the MLP's last layer died over
  weeks of rungs (capacity.md), and experts trained on narrow stage mixes can die the same way. Once an expert
  has stuck units (`capacity_check.py` per expert, the phase 1 tooling), this is the test to run, with
  `unit_reset.py` ported to experts.
- **A trust region that really matches the pre-noise-cap step.** k's 2x proved nothing either way; matching the
  step from before 2026-12-01 in action units needs ~10x (approx KL ~0.1 per update on run, ~1 on drills_advanced).
  *Under the migration:* not moot. PPO's KL and clip are in noise stds whatever the net, so the experts face the
  same 1e-5 floor. If phase 5 shows m ≈ c (fresh learns no faster), this is the first thing to test, before
  blaming the structure; if the migration is dropped, it's the next A/B on the MLP.

If the migration fails and the MLP stays: re-queue the reset-only arm, then the stronger trust region, each as a
phase-1 A/B on the run rung with the `self_segs_run2` bars (capacity.md "Lessons so far").

## Returning to before

`git switch pre-multi-expert` restores the code. `runs/pre_multi_expert/` holds the policy, its normalizer and the
ladder state to resume from. Milestones taken before the migration are MLPs and load on either branch. Ones taken after
load only on main.

## Cost and risks

**Dev:** ~3-4 days (refactor 0.5, actor 1, distiller 1, checks and tooling 0.5-1).

**Compute:**

| phase | time |
|---|---|
| distillation | ~6-10 h |
| acceptance | ~6-10 h |
| fertility A/B | ~12-15 h |
| bootstrap, alongside | — |

So about two to three days of the machine, during which the ladder doesn't climb.

**Risks:**
- **Rare states the gates sample thinly.** Covered by the separate checks and DAgger.
- **Slower acting.** Measured in phase 2, with the batched einsum and a fast path.
- **Collapse or chatter in the gate.** Logged from the first step, with a balance term.
- **Eight weights too narrow for contact.** Decided by X-P vs X-F vs X-PC.
- **The fresh net learns no faster.** That would show in phase 5 as m ≈ c, and would point back at the trust region
  rather than at the net.
- **Two architectures in the tooling for good.** Contained by `sumo/policy_net.py`.
