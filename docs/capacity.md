# Is the policy full? Capacity, stuck units and resets

One policy (a 512-256-128 ELU MLP for the actor, the same for the critic, `train.py`) is
asked to keep every rung from stand to sumo. This is how to tell whether it is running
out of room, what was found, and the tool for the one problem found so far.

## Three things that look like "overloaded"

| what | symptom | fix |
|---|---|---|
| **interference**: stages' gradients pull shared weights opposite ways | a seesaw in the ladder log (the rung gains as rehearsed stages slip, and back); negative gradient cosines between stages | rehearsal mix, stage inputs, gradient surgery; width helps little |
| **plasticity loss**: units die / saturate, the representation collapses | stuck units climbing rung by rung, falling effective rank, a snapshot learning a fresh task slower than a new net | reset the units (below), or another activation on a fresh ladder; width does not help |
| **capacity**: the function can't fit at this width | none of the above, but specialists beat the generalist and a wider distilled student beats a same-size one | a wider net, distilled from the current one |

In deep RL the first two are much more common than the third. Measure before widening.

## The tools

**`scripts/capacity_check.py`** plays a snapshot through the rung's own stage and every stage it
rehearses (as train.py's workers build them: the rung's dials for its own, finished rungs or
`rehearse_dials.json` for the rest; read off ladder.log's last train line), 2048 steps each with the
policy's own action noise, and reports per hidden layer and per stage:

- **stuck** units: ELU output under -0.99 on 99% of steps (pinned at ELU's floor, almost no
  gradient through them). With ELU this is the count that matters: ReDo's "dead" score stays 0,
  since a unit stuck at -1 has |activation| 1. **flat**: std under 5% of the layer's mean std.
- **shared / private**: units that vary in every stage / in exactly one.
- **srank**: effective rank (Kumar et al. 2021: fewest singular values holding 99% of their sum,
  features centred) of each layer, pooled and per stage. The last actor layer's is the number of
  features the action head reads.
- **critic explained variance** per stage, on GAE returns from those rollouts.
- **gradient cosines** between stages' policy (and value) gradients, the PPO surrogate at ratio 1.
  The diagonal is a stage's two halves: the noise floor. At 2048 steps it runs -0.5..0.5, so the
  pairs aren't readable there; use `--steps 16384` with a few `--stages` to read interference.

Reports land in `runs/capacity/`; `--history` puts them in one table, a line per snapshot.
`--model` takes a copied snapshot (with `_vecnormalize.pkl` beside it), `--run` still picks the stages.
For a trend over the ladder use one fixed stage set for every snapshot (the 2026-11-24 trend used
`--stages stand_perturbed,walk_forward,strafe,crouch_walk --steps 1024` on each rung's best.zip).

**`sumo/unit_reset.py`** brings stuck units back without changing what the policy does
(ReDo-style): the unit's constant is folded into the next layer's bias and its outgoing weights
zeroed, its incoming row redrawn (orthogonal) and scaled / centred to unit-std pre-activation on
the batch, and Adam's moments for those entries reset (momentum 0, second moment the rest of the
tensor's mean: zeroing it too made the new entries step 3-6x their usual size for hundreds of
updates, since Adam's bias correction is per tensor). Only units stuck on *every* sample are reset:
the 99% test also catches units that fire only in rare states (a run's fall), and resetting those
moved run's actions by up to 2.8.

**`scripts/unit_reset_check.py`** resets a copy on half of each stage's steps and compares mean
actions and values with the original on the other half: it fails on KL(old || new) over 0.03 on any
step (PPO's target_kl, one update's worth), mean KL over 1e-4, or a value change over 0.01
(normalised units). It saves the copy (default `runs/unit_reset/`) for training from.

## Findings

### The actor's last layer has read 16 features since crouch_walk (2026-11-24)

Each rung's best.zip on the same four stages, last actor layer (128 units):

| snapshot | M steps | stuck | srank |
|---|---|---|---|
| stand_perturbed | 53 | 18 | 83 |
| walk_forward | 73 | 33 | 86 |
| walk_backward | 114 | 74 | 38 |
| strafe | 127 | 75 | 46 |
| walk_perturbed | 214 | 107 | 25 |
| crouch_walk ... drills_simple, run | 426 ... 1107 | 112 | 15-16 |

Everything since crouch_walk (recover, the gotos, the drills, run) was learned through 16 live
units in the last layer. The critic is healthier (last layer rank ~50-60, explained variance
0.86-0.99 per stage, stand_perturbed 0.64). Plasticity loss, not width.

### Six days on it has not recovered, and the middle layer keeps dying (2026-11-30)

The run rung's latest.zip, all 12 stages, 2048 steps each:

| | 2026-11-24 (1106 M) | 2026-11-30 (1681 M) |
|---|---|---|
| actor layer 1 stuck (of 256) | 158 | 181 |
| actor layer 2 stuck (of 128) | 112 | 112 |
| actor last-layer srank | 16 | 16-17 |
| critic layer 2 stuck (of 128) | 60 | 46 |
| critic last-layer srank | 62 | 70 |

575 M more steps of training, no unit came back and 23 more middle units went. The critic is
slowly gaining.

### The reset is near-exact, but not always within the gate

| | 2026-11-24 (1106 M) | 2026-11-30 (1681 M) |
|---|---|---|
| units reset: actor 1 / 2, critic 1 / 2 | 74 / 108 / 13 / 29 | 92 / 110 / 15 / 22 |
| actor last-layer stuck after (held out) | 2 | 0 |
| mean KL on held-out steps | 1e-6 | 2e-5 |
| worst step's KL | 0.012 (run) | **0.29** (run) |
| check | pass | **fail** |

Both times every stage but run moved by nothing that matters (worst KL under 2e-3). On 2026-11-30
one held-out run step moved by 0.29: a unit silent on all ~12k fit steps fired there. So "stuck on
every sample" of a 12k batch is still not proof a unit is constant, and run's states (the mocap
starts, falls) are where it fails. Any reset in training needs more steps to judge from and a guard
(below).

The reset copy has not been trained from: as of 2026-11-30 no live policy was reset.

### The first A/B: revived units stay alive, the head barely uses them, the gates don't move (2026-11-30)

Two arms from the run rung's latest (1,689 M steps, after the 25 M eval), the ladder's own train line,
H held at 0.377 on copies of the human state, 5 M steps each side by side (~1 h); arm R with
`--reset-stuck`. It reset at the 40-rollout cap (~245 k steps): actor 0 / 12 / 99, critic 0 / 2 / 15,
KL max 5e-7. Then every rung's gate on the start and both arms at H 0.377, same episodes
(`runs/probe/unit_reset/`: `after_ab.sh`, `paired.py`, `paired.txt`):

| rung | start | control | reset | reset - control (paired) |
|---|---|---|---|---|
| walk_backward | 0.84 | 0.88 | 0.96 | +0.08 +- 0.04 |
| drills_simple | 0.50 | 0.48 | 0.58 | +0.10 +- 0.07 |
| shikiri_rise | 0.26 | 0.44 | 0.34 | -0.10 +- 0.09 |
| drills_advanced | 0.25 | 0.24 | 0.19 | -0.08 +- 0.07 |
| stand_perturbed | 0.34 | 0.40 | 0.34 | -0.06 +- 0.06 |
| run | 0.33 | 0.31 | 0.30 | -0.01 +- 0.03 |
| the other 9 | | | | within +-0.04 |

Fifteen rungs, one at 2 se either way: as chance would give. No gate difference after 5 M steps.

Inside the net (capacity_check, 12 stages, end of each arm):

| | control | reset |
|---|---|---|
| actor last layer stuck (of 128) | 112 | 13 |
| actor last-layer srank | 17 | 101 |
| actor middle layer stuck (of 256) | 130 | 122 |
| critic last layer stuck | 52 | 34 |
| revived units' share of action_net's weight (squared norm) | - | 1.1% |

So the revived units did not die again over 4.75 M steps (the reset isn't undone by whatever killed
them), and they carry varied features, but the action head has put only 1.1% of its weight on them:
the policy still acts through its 16. Their outgoing weights start at 0 and grow only as fast as the
gradient through them asks, under the KL-adaptive learning rate. Whether more time lets the head
recruit them, and whether that then shows in the gates, this A/B is too short to say.

## In training: `train.py --reset-stuck` (built 2026-11-30, not yet on the ladder)

- **What it does** (`ResetStuckCallback`): once a chunk. Every rollout's observations (512 x the
  workers, rehearsal included, already VecNormalize'd) update `unit_reset.FireTracker`, which units
  have ever fired. Once at least 8 rollouts are in (~49k steps at 12 workers) and the never-fired
  set hasn't shrunk for 4 rollouts (or 40 have passed), the never-fired units are reset at that
  rollout's end (its advantages already computed), before the update, by `guarded_reset`: KL(old ||
  new) on that rollout's observations past `--reset-stuck-max-kl` (0.03) on any step rolls weights
  and Adam's state back. Waiting for the set to settle is the answer to the 2026-11-30 failure: a
  unit silent for one batch can still fire in a rare state.
- **Logs:** a `unit reset done / ROLLED BACK` line in the run log (counts per layer, KL, the
  never-fired count rollout by rollout), TensorBoard `reset/*`, and `<run>/unit_reset.json` (each
  reset's counts, KL, the units' indices, and at the chunk's end `head_share_at_end`: the share of
  `action_net` / `value_net`'s squared weight norm on the revived last-layer units, 0 at the reset).
- **Not with `--lockstep`** (refused): its rollouts run on a CPU copy of the policy. The ladder
  doesn't use it. Patching `model.train` instead was tried and broke `model.save` (SB3 pickles it).
- **Cost:** a forward pass of ~6k observations per rollout until the reset, and the reset itself:
  milliseconds against a rollout's tens of seconds.
- **Dry run (2026-11-30, today's run snapshot, 4 workers, 80k steps):** the never-fired count fell
  349 -> 154 over 40 rollouts of 2048 steps and never held still for 4, so it reset at the 40-rollout
  cap: actor 0 / 29 / 104, critic 0 / 6 / 15, KL max 4e-5, nothing rolled back, saves fine. So most
  of the actor's middle "stuck" units (181 at capacity_check's 99%) fire now and then: rare, not
  dead; the last layer's ~104 are silent over 80k steps. The count still creeping down means some
  reset units would have fired in states not yet seen; there the policy changes, which no guard
  can measure ahead. At 12 workers a rollout is 3x longer, so the cap is ~250k steps (5% of a chunk).
- **Judging it (the A/B):** two arms from the same copied snapshot with the ladder's own train line,
  both on the same body (the human body is fixed since 2026-12-04; before, `--human` on a copy of
  `<wrestler>_human.json` each with `--human-hold`); one adds `--reset-stuck`. 1-2
  chunks each (a run-rung chunk ~40-60 min), the ladder stopped or overnight. Read: the run rung's
  own progress, the rehearsed stages (`probe_stats.py` on ~128 paired seeds), `head_share_at_end`
  and `capacity_check`. srank jumps at a reset whether or not the head uses the new units, so it is
  not the measure. If nothing improves, 16 features were enough and the bottleneck is elsewhere.
- **During humanization:** not on the live run mid-window (a reset would muddle which factor moved
  the pacer's R); a winner goes in at a chunk boundary, best at a factor window's start.
- **Interactions:** the anchor / distill / mirror losses compare outputs, which a reset leaves
  alone; the privileged-input mask is a gradient hook on the first layer's weight tensor, kept
  since the reset writes in place (and a reset first-layer row keeps zero weight there); the
  KL-adaptive learning rate brakes the first updates if the new units move the policy fast.
- **If units die again within a chunk or two**, the reset treats a symptom: something drives
  pre-activations negative (learning rate, the anchor, `kl_lr` swings). That needs its own look, or
  a different activation (SiLU, or LayerNorm before ELU) on the next fresh ladder.

## New inputs on an old net: two brakes (2026-12-09)

The opponent and own-skeleton A/Bs (`opp_sense`, `self_segs_run`, `docs/ab_testing.md` (removed 2026-12-28 for `docs/trials.md`; `git show 05f2e61:docs/ab_testing.md`)) both failed phase 1, and
neither could have passed: after 5-10 M steps the first layer's weight on the new blocks was ~0.02 per input
(`runs/probe/open/input_weights.py MODEL OUT`), against 1-15 on the blocks the policy leans on (hands 1.4, the older
opponent block `opp_body` 0.22). Two causes, both general:

- **Placeholder scale.** VecNormalize's stats average ~2.4e9 samples, so a block added late keeps
  `widen_obs_rms`'s mean 0 / variance 1 for good. `self_segs` reached the net at ~1/5 of its real scale (median
  std ratio 0.18). `scripts/rescale_inputs.py --blocks B` fixes it without changing the policy; a policy saved in an
  older layout must first be rebuilt at today's (`runs/probe/open/widen_snapshot.py RUN/latest.zip`).
- **The trust region.** KL between old and new policy goes as (change in mean / noise std)^2, so since
  `--noise-shrink 4` (2026-12-01; std 0.12 on run, 0.038 on drills_advanced) a given change in what the policy does
  costs ~10-100x the KL it did. `--kl-lr 0.01` answered by taking the learning rate to its 1e-5 floor, where every
  update still spends its budget (approx KL ~0.012 on run). Every weight learns slowly, not only new ones; the same
  brake weakened imitation (`docs/experiments.md`, 2026-12-08). See "The trust region since the noise cap" below.

`train.py --input-lr BLOCK=K` gives a block's first-layer weights K times the optimizer's step (the step is scaled
after Adam, which would cancel a scaled gradient). Smoke runs of 300 k steps on run from the rescaled snapshot, 6
workers: per-input weight 0.008 / 0.070 / 0.165 at K = 1 / 10 / 30, approx KL 0.024 / 0.027 / 0.040. K = 10 is in
`self_segs_run2`, whose rule also needs the weight to reach 0.2 before it says anything about the inputs.

**With both brakes off, the input that "failed" helps (`self_segs_run2`, decided 2026-12-09 15:37).** Same question,
bars and bodies as `self_segs_run`, 20 M steps per arm on the run rung, both arms from the rescaled snapshot with
`--input-lr self_segs=10`. The variant's weight reached 0.385 at 10 M and 0.521 at 20 M (last try: 0.02), and it
passed both bars on every body:

| | start | c | s |
|---|---|---|---|
| ramp_hard hold (x the top) | 0.715 | 0.713 | **0.776** (+0.062, 5/5 bodies up) |
| lunge_hard distance by 0.5 s (m) | 0.209 | 0.202 | **0.226** (+0.024, 5/5) |
| run gate success / hold | 0.75 / 0.99 | 0.76 / 1.01 | 0.83 / 1.10 |
| ramp_hard / lunge_hard success | 0 / 0 | 0.007 / 0 | 0.013 / 0 |

So the first verdict was about the brakes, not the inputs. The control barely moved in 20 M steps (0.715 to
0.713; `plasticity_run`'s control, same start and recipe bar `--input-lr`, reached 0.741 in 10 M, so arm-to-arm spread
is ~0.03 and s's lead over the best control is ~0.035): the run rung's plateau. The hard episodes still don't succeed: the gain is in
how far and fast, not yet in passing. One wrinkle: the control's self_segs weights grew too (0.19). Its inputs are
zero, but after the rescale they are normalised as `(0 - mean) / std`, a constant, so those columns act as an extra
bias, trained at 10x. Harmless to the comparison (both arms have it), but a switched-off block isn't silent once
rescaled. Phase 2 (`self_segs_cost`, on drills_advanced's full recipe, the live run's self_segs rescaled first) is
queued after `plasticity_run`.

## How big a net? Lessons from Won, Gopinath & Hodgins 2021

Their boxing / fencing policies (SIGGRAPH 2021; read from the paper and its Table 1) against ours:

| | Won et al. | ours |
|---|---|---|
| actor | mixture of experts: a **motor decoder** of 8 (boxing) / 4 (fencing) experts, each 2 x 64 ReLU on the **body state only**, blended every control step by weights from a **task encoder** on the whole observation (boxing: 2-layer LSTM 128 + 128; fencing: 2 x 128), smoothed in time | one MLP 512-256-128 ELU |
| size | ~0.75 M (boxing, mostly the LSTM) | ~0.48 M actor, 0.95 M with the critic |
| observation | 623: every joint's position, orientation, velocities in the facing frame; opponent's parts relative to me, their gloves to my upper body, their targets to my gloves | 603 (575 to the actor; v16 with self_segs / opp_segs on comes close to theirs) |
| action | 51 (target posture), 30 Hz control, 480 Hz sim | 36 (task-space targets through IK) |
| prior | ~3 min of CMU boxing mocap (mirrored): the decoder is pre-trained by imitation and reused, so every action is a blend of 8 motion bases; then fine-tuned end to end, alternating with encoder-only phases | none (RL from scratch; mocap only for run starts) |
| tasks per net | one sport, one net per player | every rung, many episode types, varied bodies |
| PPO | fixed lr 1e-5, **150 000 samples an update**, minibatch 2000, 20 epochs | KL-adaptive lr (at 1e-5), **6144 samples an update**, minibatch 1536, 5 epochs |
| budget | imitation 2e8 samples (~1 day), competition 5-7e8 boxing (4-5 days), 2-3e8 fencing; 12 machines x 2 Xeons | ~2.4e9 samples on one net, the whole ladder |

What it says:
- **A small net suffices when a prior shapes the action space.** Their experts never learn tactics: they are a
  motor vocabulary from mocap, and the competitive stage mostly learns blend weights. Our one MLP learns motor
  control, balance, gaits and tactics for every rung and body through a last layer with 16 live units: our function
  is bigger than theirs, and our usable net much smaller than its nominal size.
- **Their updates average ~25x more samples** at the same learning rate. Samples per update is a knob we haven't
  tried for slow learning.
- **Memory where tactics need it:** boxing got an LSTM, fencing (bouts ~5 s) didn't.

What sets the size, weakest predictor first:
1. input and output widths (only the first and last layers);
2. how many distinct behaviours one net must hold (stages x episode types x body regimes the gates ask for);
3. precision (balance near a fall tells nearby states apart; the noise std is a rough scale);
4. memory (history the task needs);
5. **measured:** a distillation width sweep. Distil today's policy into fresh LayerNorm nets at, say, 256 / 512 /
   1024 width on the same data and plot each stage's copy error (in the teacher's noise stds) against width; take the
   knee and about 2x headroom (RL learns better with spare width). Recent RL scaling work (SimBa, BRO, 2024) found
   width helps only with LayerNorm and residual connections; plain MLPs got worse wider.

## Distilling into a fresh net: when, cost, tradeoffs (plan, 2026-12-09)

**When.** Width is the answer only once the other two causes are ruled out: plasticity (a fresh net learns a held-out
task faster than the snapshot) and interference (negative gradient cosines at 16 k steps). The capacity test is the
transition itself: distil into a same-size and a 2x wider LayerNorm student; it is capacity if only the wider one
matches the teacher on every gate. Stronger: fine-tune a specialist per stage until each beats the generalist, distil
them all; capacity if only the wider student keeps every specialist's skill. Switch only on paired gates (~128 seeds a
rung, non-inferiority bar written first) plus separate checks of rare states (falls, recoveries, lunges: where the
unit reset broke). DAgger distillation (the student drives, the teacher labels) covers the student's own mistakes.

**Cost.** Code ~1 day: a custom SB3 policy (MlpPolicy has no LayerNorm) importable wherever a zip loads
(`FrozenPolicy`, live.py, the showcase, probes, milestones, the montage), a DAgger distiller over the stage mix, and the
ELU-assuming tools (`capacity_check`'s stuck test, `unit_reset`). Compute ~4-8 h (2-5 M steps a rung over ~15 rungs,
no exploration, critic distilled or refitted) plus ~2 h of gates; 1.5x for two students; then an RL fine-tune on the
full recipe (students usually land at 90-100% of the teacher). Running cost, measured with the ladder training
alongside (rough): one update (20 minibatches of 1536) on the GPU 0.34 s now, 1.2 s at 1024-512-256 LayerNorm + SiLU,
1.9 s at 1024 x 3; acting a rollout (512 steps x 12) on the CPU 0.18 s now, 0.30 s at 1024-512-256. Against a ~5 s
rollout cycle that MuJoCo dominates, ~15-25% slower training for a 2x wider net (estimate).

**Tradeoffs.** For: fixes plasticity at its root (dead units, stale normalizers, Adam state), clears layout cruft,
makes width a measurement, and new inputs start in a net that can learn them. Against: ~1.5-2.5 days before the
ladder is back where it was, a risk to rare-state skills the gates sample thinly, a heavier loop if wider, old zips
and frozen opponents on the old architecture for good, and it does **not** lift the trust-region brake above: fix
that first, or the fresh net learns as slowly. Middle path: plasticity injection (Nikishin et al. 2023), the old net
frozen plus a fresh one whose output starts at exactly zero: no transition, ~2x the running cost, the old dead units
bypassed rather than revived.

Order: (1) the trust region (`plasticity_run`, below); (2) if plateaus persist, a distillation pilot on 3-4 rungs (stand, run,
drills_advanced, recover) into a same-size and a 2x LayerNorm student, judged on gate fit and on learning a held-out
task against the old snapshot; (3) the full distillation if the pilot says so. The fresh net is also the moment to
choose the actor's structure (a mixture of experts, for example). That migration is designed in `docs/multi_expert.md` (it folds the pilot in as its students).

## The trust region since the noise cap (2026-12-09)

PPO's KL and its ratio clip are both measured in noise stds. Since `--noise-shrink 4` (2026-12-01) cut the action
noise to 0.12 on the run rung (0.038 on drills_advanced), any move of the action mean costs ~10-100x the KL it did, so
the KL-adaptive rate (`--kl-lr 0.01`) sits at its 1e-5 floor with each update's KL already in band: every weight learns
slowly, whatever the losses ask.

"Measure the KL at a reference std" comes down to a higher KL target, but that alone doesn't work: the clip binds.
Smoke runs from the run policy (400 k steps, 12 workers, same snapshot):

| | rate | KL per update | samples clipped |
|---|---|---|---|
| the ladder's (`--kl-lr 0.01`, clip 0.2) | 1e-5 | 0.017 | 18% |
| `--kl-lr 0.03 --target-kl 0.09` (3x) | 1.5e-5 | ~0.02 | (KL already in the wider band at the floor: hardly moves) |
| `--kl-lr 0.1 --target-kl 0.3` | rose to 5e-5 | 0.12 | 48% (the clip binds) |
| same, `--clip-range 0.5` | 1-1.5e-5 | 0.08 | 11% |

The last is ~5x the KL per update (~2x the mean's step) with fewer samples clipped. `--target-kl` (PPO's early stop
at 1.5x it) and `--clip-range` are train.py options (defaults 0.03, 0.2: the ladder unchanged). Matching the
pre-shrink step in action units would need KL ~0.1 on run (0.01 x (0.37 / 0.12)^2) and ~1 on drills_advanced, so a
setting found on one rung doesn't carry to another as is.

**Being judged:** `plasticity_run` (A/B queue, `runs/ab_queue/_specs/plasticity_run/`): four arms on the run rung from
the rescaled run policy, 10 M steps each: c, k (the last row above), r (`--reset-stuck`), kr. k vs c, r vs c, kr vs k,
on self_segs_run's bars (hard ramps' hold +0.03 x the top, or the lunge +0.02 m by 0.5 s, on 4 of 5 bodies).
`runs/probe/open/learner_probe.py MODEL OUT` reports each row's final rate, stuck units per layer, effective rank and
the reset's head share.

**Decided 2026-12-09 18:58: no arm passed, but the test was weaker than meant.**

| | start | c | k | r | kr |
|---|---|---|---|---|---|
| ramp_hard hold (x top) | 0.715 | 0.741 | 0.735 | (void) | 0.751 |
| lunge_hard d05 (m) | 0.209 | 0.212 | 0.216 | (void) | 0.194 |
| run gate success / hold | 0.75 / 0.99 | 0.75 / 1.04 | 0.73 / 1.06 | (void) | 0.67 / 1.07 |
| learning rate at the end | | 1e-5 | 2.25e-5 | | 2.25e-5 |
| stuck units pi1 / pi2 (of 256 / 128) | 179 / 12 | 159 / 12 | 167 / 13 | | 142 / 3 |

- **k barely widened anything.** Its rate ended at 2.25e-5, ~2x the control's, so the mean moved ~2x faster at most.
  Nothing changed on the bars (hold -0.006, d05 +0.004). Read as: a 2x faster mean doesn't lift the plateau; it
  says nothing about the ~10x that matching the pre-shrink step would take (KL ~0.1-1 *per update*, not as target).
- **r never ran:** train.py died loading the start policy (CUDA out of memory with four arms at once), and the runner
  judged the untouched start policy (`ab_queue.py` now fails an A/B with a crashed arm).
  **Parked, not dropped:** the re-run (c vs r) waits for the multi-expert migration; `docs/multi_expert.md` "Parked:
  the learner's own brakes" has when it matters again and the stronger trust-region test that goes with it.
- **kr:** the reset worked mechanically (actor 29 + 10 units revived, KL 1e-5, pi2's stuck units 12 to 3, pi1's
  effective rank 67 to 101), but the revived units carry 0.5% of the head's weight after 10 M steps, and the arm was
  mixed against k (hold +0.016 on 4/5 bodies, d05 -0.023 on 0/5).
- Compare `self_segs_run2`: s ended 0.776 against these controls' 0.713-0.741, past the arm-to-arm spread, which no
  learner change here reached. On this rung the learner's speed (at 2x) is not the main limit; what the policy can see
  is at least as much of one.

**Stuck units depend on the stage mix.** On the run stage alone the run policy's last actor layer has 12 stuck units
of 128 (effective rank 102), against 112 counted over 12 stages: units silent in one stage's states fire in another's.
Judge a reset on the rung it runs on.

## Stale normalizers on the live run (2026-12-09)

`rescale_inputs.py --dry` on the live drills_advanced policy, every block, its own mix (drills_advanced and its four
rehearsals): most blocks within a few % (median std ratio ~1), but the opponent block's velocity columns were divided
by a std of ~30 where they vary by ~0.5, its spin by ~250 against 2-3, so **the opponent's motion reached the net at
~1/60 and ~1/100 of its scale** (stats likely from the MuJoCo 4.0.0 blow-ups, which averaging over ~2.4e9 samples
never forgets). Rescaled in place (`--blocks opp,self,touch,foot,strat`: 85 columns, max action change 8e-7;
`latest_prerescale.*` kept; ladder.log NOTE). cmd, clock and gait were left: their spread depends on how much walking
and running the mix holds, and this rung's has almost none, so their stats would fit the wrong mix. Rescaling
changes no action but does change how fast those columns learn from here.

## Lessons so far (2026-12-09)

1. **Check a new input is learned before judging it.** A failed A/B of new inputs says nothing unless their weights
   grew (`input_weights.py`); put the precondition in the rule (`self_segs_run2`).
2. **Rescale every new block before training on it,** and re-check old blocks now and then with `--dry`: running
   stats over billions of samples freeze, including bad ones.
3. **The noise cap set the whole net's learning speed.** Shrinking exploration noise also shrinks PPO's trust region
   (KL and clip in noise units); fix both together or the floor rate holds everything.
4. **Count stuck units on the stage being trained,** not the ladder's mix.
5. **Width last:** a fresh, wider net learns no faster under the same trust region (the distillation plan above).
6. **A null result under a brake is no result.** `self_segs_run` "failed" and `self_segs_run2` passed on every body
   with the same inputs; the difference was only that the weights could grow. Before dropping an idea that failed
   since 2026-12-01 (the noise cap), ask whether the policy could have learned anything in that run (the new block's
   weights, `input_weights.py`).
7. **The plateau isn't only the task.** Given something new it can use and room to learn it, the run policy gained
   3.5-6% of the top speed in 20 M steps; a ~2x faster learner alone (`plasticity_run` k) gained nothing.
8. **Identical controls differ by ~0.03 x top on ramp_hard after 10-20 M** (0.713 vs 0.741). Bars under that are
   noise; the 4-of-5-bodies rule is what keeps them honest.

**For the multi-expert rewrite** (`docs/multi_expert.md`), start from these: every block normalised from the mix it
will train on (and re-checked after distillation, whose data sets the stats afresh); the trust region chosen per rung
in action units, not left to the noise std; `input_weights.py` as a standing check on any new block; stuck units
counted per expert on the stages it serves. Whatever `plasticity_run` and `self_segs_cost` decide goes here too.
