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
  `--human` on a copy of `<wrestler>_human.json` each (train.py writes that file even with
  `--human-hold`) and `--human-hold`, so both face the same body; one adds `--reset-stuck`. 1-2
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
