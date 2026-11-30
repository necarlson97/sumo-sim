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

The reset copy has not been trained from: as of 2026-11-30 no live policy was reset, and train.py
doesn't call `unit_reset`.

## Wiring it into training (planned, not built)

- **Where:** a `train.py --reset-stuck` callback. Over the chunk's first N rollouts (8 rollouts of
  512 x 12 workers = ~49k steps, rehearsal workers included) it keeps an "ever fired" mask per unit
  from each rollout buffer's observations (already VecNormalize'd), then resets the units that
  never fired, once per chunk (every 5 M steps: ReDo's cadence).
- **Guard:** before the reset, keep the state dicts; after it, measure KL(old || new) on the last
  rollout's observations; past 0.03 on any step, roll back and reset only the units whose zeroed
  column moves the output least, or skip this chunk. Log the counts and the KL to TensorBoard and
  ladder.log.
- **Cost:** a forward pass of ~6k observations per rollout while the mask fills, and one reset:
  milliseconds against a rollout's tens of seconds, well under 0.1% of a chunk. The real cost is
  the A/B to judge it: two arms from the same copied snapshot with the ladder's own train line, 1-2
  chunks each (a chunk of the run rung takes ~40-60 min), with the ladder stopped or each arm at
  half speed.
- **Reading the A/B:** the run rung's own progress, the forward / regression checks of the
  rehearsed stages (`probe_stats.py` on ~128 paired seeds), and in `capacity_check` how much of
  `action_net`'s weight norm sits on revived units. srank jumps straight after a reset whether or
  not the head uses the new units, so it is not the measure. If nothing improves, 16 features were
  enough and the bottleneck is elsewhere: a useful answer too.
- **Interactions:** the anchor / distill / mirror losses compare outputs, which a reset leaves
  alone; the privileged-input mask is a gradient hook on the first layer's weight tensor, kept
  since the reset writes in place (and a reset first-layer row keeps zero weight there); the
  KL-adaptive learning rate brakes the first updates if the new units move the policy fast.
- **If units die again within a chunk or two**, the reset treats a symptom: something drives
  pre-activations negative (learning rate, the anchor, `kl_lr` swings). That needs its own look, or
  a different activation (SiLU, or LayerNorm before ELU) on the next fresh ladder.
