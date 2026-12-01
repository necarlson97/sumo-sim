# RL techniques used in training

A tour of every technique the training uses, as of 2026-11-17: what each one is,
how it is built here, why it was added, and where the code lives. Words such as
*rung*, *chunk*, *gate*, *difficulty* and *episode type* are used as
`docs/glossary.md` defines them. `docs/experiments.md` lists ideas that were
tried and dropped.

Contents:

1. [The base learner: PPO](#1-the-base-learner-ppo)
2. [The ladder (curriculum of rungs)](#2-the-ladder)
3. [Adaptive difficulty, per episode type](#3-adaptive-difficulty)
4. [The teacher (episode-type sampling)](#4-the-teacher)
5. [Hand-holds and training aids](#5-hand-holds-and-training-aids)
6. [Mirror-symmetry loss](#6-mirror-symmetry-loss)
7. [KL-adaptive learning rate](#7-kl-adaptive-learning-rate)
8. [Asymmetric actor-critic (privileged critic)](#8-asymmetric-actor-critic)
9. [Body randomization and a universal policy](#9-body-randomization)
10. [The subconscious walk](#10-the-subconscious-walk)
11. [Reward design](#11-reward-design)
12. [Network surgery between rungs](#12-network-surgery-between-rungs)
13. [Judging policies: gates, pundit score, regression](#13-judging-policies)
14. [Strategy codes and drills](#14-strategy-codes-and-drills)
15. [Self-play in generations, and behaviour costs](#15-self-play-and-behaviour-costs)
16. [References](#16-references)

---

## 1. The base learner: PPO

Stable-Baselines3 PPO (`scripts/train.py`), with a few mixins layered on it:

| setting | value |
|---|---|
| networks | separate actor and critic MLPs, 512-256-128, ELU |
| action noise | state-independent Gaussian, `log_std_init` -1.0 |
| rollout | 512 steps x 12 envs per update, 4 minibatches, 5 epochs |
| discount | γ 0.99, GAE λ 0.95 |
| clipping | ratio 0.2, gradient norm 0.5, `target_kl` 0.03 (early stop of an update) |
| learning rate | KL-adaptive on the ladder (§7); 3e-4 fixed outside it |
| entropy bonus | 0.002 on the walking rungs, else 0 |
| normalization | `VecNormalize` on observations (clip ±10) and rewards |

The algorithm class is put together per run: `PPO`, plus `SymmetricPPO` when a
mirror weight is set (§6), plus `CpuRollouts` (`sumo/cpu_rollouts.py`: rollouts use
a CPU copy of the policy, since for one observation per worker the GPU round trip
costs more than the math; the update stays on the GPU), plus `AdaptiveLR` (§7).

Rehearsal workers, rung-specific dials and callbacks all live around this core;
nothing replaces PPO itself.

## 2. The ladder

`scripts/ladder.py`. A **curriculum** of stages, each trained as a **rung**: a
stage plus a recipe (rehearsal list, chunk size, step budget, mirror weight,
difficulty dials) and a **gate**. Today's rungs:

stand → shikiri_rise → stand_perturbed → walk_forward → walk_backward → strafe →
walk_perturbed → crouch_walk → harder_perturbed → goto_facing → goto_opponent →
drills_simple → drills_advanced → sumo (self-play).

How a rung is climbed:

- **Warm start from the rung below.** A rung's first chunk starts from the
  previous rung's `best.zip`; later chunks continue from the rung's own
  `latest.zip`. Every stage shares one observation and action layout, so a single
  network carries through the whole ladder (layout changes are handled by network
  surgery, §12).
- **Chunks and gates.** Training runs in chunks (2–10M steps); after each, the
  gate is evaluated on deterministic episodes at full difficulty. Pass → `PASSED`,
  move up. Out of `max_steps` → the climb stops "for a human look" rather than
  climbing on a weak policy.
- **Rehearsal** (against catastrophic forgetting). A quarter of the parallel
  envs (`--rehearse-frac` 0.25) run earlier stages, each drawing one stage from the
  rung's list per episode, run as at the end of its own rung (dials at the top,
  no hand-hold). The list follows a rule: every earlier stage that isn't contained
  in a later one or in the rung's own stage (the long comment above `LADDER`).
  Rehearsal earned its place twice: forward walking slipped while learning
  backward, and the strategy slots would fade during plain sumo without drills
  rehearsed.
- **Fresh exploration on a new skill.** A converged policy barely explores, so a
  rung can raise the action noise to a floor when it starts
  (`explore_log_std`, `train.py --min-log-std`; walk_forward uses -0.9) and add an
  entropy bonus.
- **Run bookkeeping.** A rung's run lives in `runs/_live/<run>` while being
  climbed, then moves to `runs/<run>`; `runs/ladder.log` records every chunk,
  eval and the human NOTEs explaining each change.

The design follows the usual staged curricula of legged robotics: skills that
each make the next one learnable (stand, rise, recover, walk, crouch, approach,
engage), rather than throwing the policy straight into bouts.

## 3. Adaptive difficulty

`sumo/difficulty.py`, `train.py --dials`, `runs/<run>/difficulty.json`. After
OpenAI's Automatic Domain Randomization and the terrain curriculum of legged_gym
(Rudin et al. 2021).

Each rung has one number, the **difficulty**, 0 to 1. It drives the rung's
**dials**, each moved linearly through a range as the difficulty goes 0 → 1:

| dial | what it turns | example |
|---|---|---|
| `body` | share of the league body randomization draws from (§9) | 0.5 → 1 |
| `push` | the strongest shove (`Pushes.push_scale`) | walk_perturbed 0.4 → 0.6 |
| `hand_hold` | fading help (§5), 1 → -1, gone by 0.5 | crouch_walk, goto, drills |
| stage dials | anything a stage declares in `Stage.DIALS` | crouch_walk `depth` 0.9 → 0.65, `low_start`, `press`; drills `strength`, `style`, `shikiri` |

**The rule** (`Adapter`). Training episodes of the rung's own stage are judged as
the gate judges eval episodes (`episode_success`). Every `window` (60) episodes
that *began at the current difficulty*:

- success ≥ 0.5 (`DIFFICULTY_UP`) → +0.02
- success < 0.25 (`DIFFICULTY_DOWN`) → -0.02, but never more than 0.2 (the
  **backslide**) under its high-water mark
- in between → hold

The gate is always judged with every dial at its top, so a rung passes only at
difficulty 1.

**Per-episode-type difficulty** (`TypedAdapter`). A stage that mixes episode
types (forward / backward / strafe / still walks, shikiri starts, strategy
slots) gives **each type its own difficulty**, moved by its own episodes. The env
draws the type *before* the body and dials (`SumoEnv.set_type_dials`), so each
episode runs at its own type's settings. A mastered type keeps getting harder
while a struggling one stays easier. The rung's difficulty is the types'
nominal-weighted mean (what the ladder logs and rehearsal runs at).

Lessons that shaped it (from `runs/ladder.log`):

- *Fixed-difficulty steps stall.* walk_perturbed straight at push 0.6 stalled at
  ~0.3 success for 30M steps, nearly all falls under the long leans, while at 0.4
  it kept ~90% up. So the push became a dial, ramped 0.4 → 0.6.
- *One shared difficulty starved the mix.* On harder_perturbed every type crept
  up but the mean never crossed the threshold, so the difficulty never left 0 in
  40M steps. Per-type difficulty fixed that.
- *Thresholds are not the gate.* Until 2026-11-17 the rise threshold was the
  gate (0.75) and the fall threshold half of it. No type reached 0.75 in 80M
  steps: mastery at *every* difficulty is a higher bar than the gate's at one.
  Learning signal (success x failure) peaks near 0.5, where terrain curricula
  move on, so the thresholds became 0.5 / 0.25.

## 4. The teacher

`sumo/teacher.py`, `train.py --teacher` (on for every ladder rung),
`runs/<run>/teacher.json`. After Teacher-Student Curriculum Learning (Matiisen et
al. 2017) and ALP-GMM (Portelas et al. 2019).

Difficulty decides *how hard* each episode type is; the teacher decides *how
often* each is drawn. Every 100 of the rung's training episodes:

```
gap_t    = max(0, nominal-weighted mean success - success_t)
target_t = nominal_t x (1 + 2 x gap_t), kept within [0.5, 2] x nominal_t
share_t <- halfway from share_t to target_t
```

`success_t` is a fast EMA (~50 episodes) of that type's success. **Learning
progress guard:** a type under 5% success whose fast EMA isn't at least 0.02
over its slow EMA (~250 episodes) gets *no* boost. More samples of a task with
no gradient yet only take samples away from the rest. That is the
"sample by learning progress, not by failure" lesson of ALP-GMM.

Only sampling changes. The difficulty, the gate, the pundit score and rehearsal
all use the nominal shares, so oversampling a type can't move any of them by
itself. The viewer's training panel charts the shares (EPISODE MIX).

**The body teacher** (2026-11-19) is a second `Teacher` on body-randomized rungs,
same rule and limits, whose "types" are body regions: the (unscaled) height x
weight plane split by the nearest eval body (`roster.body_region`), nominal shares
the regions' natural shares of `random_size_z`'s draws. Its shares go to the rung's
workers (`SumoEnv.set_body_weights`), which draw A's region first, then a size by
`random_size_z` until one lands in it, so the spread inside a region is unchanged.
Each episode's region comes back as info `body_region`. The gate still judges the
five eval bodies alike. Why: the gate needs every eval body, and on goto_opponent the
giant (the far corner of the size plane, rarely drawn) was the one holding it back.
State in `runs/<run>/body_teacher.json`, charted as BODY MIX.

## 5. Hand-holds and training aids

Help that makes a task learnable early and is gone before the gate. There are
two kinds, distinguished by what turns them down.

### Hand-holds (faded by the difficulty)

`Stage.hand_hold`, a dial run 1 → -1, so full help at difficulty 0 and none from
0.5 on. Each stage has its own kind:

- **Action help** (`Stage.hand_hold_prior`, carried out by `Stage.apply_help`): a
  scripted helper proposes an action (NaN in the slots it leaves alone), and the
  executed action is `(1-k)·policy + k·prior`, or the prior outright. PPO still
  trains on the policy's own output (`env.raw_action`), so dims overridden all the
  way learn nothing from helped wins: those helps are imitated (helped imitation,
  `train.py --imitate`), and every help is declared in `Stage.action_help`
  ("imitate", "blend", "unimitated: why"; rules in `docs/hand_holds.md`, checked by
  ladder.py, train.py and `scripts/help_check.py`). crouch_walk blends the hip-height
  action toward the asked-for height; goto rungs add a velocity hint toward the goal
  and blend the gaze; drills, in a hand-hold share of episodes, put the hands all the
  way onto a spot on the opponent once within 1.2 m (pull their shoulders, strike
  their chest, belt the mawashi; none in push, "own" and dodge, which the
  policy wins without it, nor in lift, which has a close start and a lift assist
  matching its own pull instead), imitated in pull and the drills_advanced slots (pull's
  unhelped steps labelled with the help's arms too, DAgger: `Stage.label_types`), and
  hint only pull's step back once touching (no walk-at-them hint since
  2026-11-19: goto_opponent taught finding the opponent from its inputs alone,
  and a hand-hold that tells episodes apart by an input splits the policy).
- **Easier setups**: goto_opponent and the drills start nearer the opponent,
  the drills with the pair shifted toward the bales behind the opponent, and
  pull drills with the opponent advancing (goto_opponent's policy) in at least
  the hand-hold's share of episodes.
- **Opening help only** (`hh_time`, `hh_fade`): crouch_walk's help is full for
  the first 1 s of an episode and gone by 2 s. Held all episode, the wrestler
  learned to hang off the lift.

### Training aids (faded by rung steps)

Set by `Stage.set_progress` from the steps trained on the rung. Never present
in ladder evals.

- **Training wheels** (`assist_*`, Yu, Turk & Liu 2018). **Don't use for new help**
  (docs/hand_holds.md "Don't: springs on the body": the wrestler hangs on it and kicks
  about to rotate; kept only for crouch_walk's opening second). A spring-damper on the
  pelvis that only engages past a 0.35 rad lean, so a normal gait feels nothing
  and only a fall gets caught. No push along the walk: tracking is still earned
  by the legs.
- **Pull + light gravity** (`aid_*`): a capped horizontal leash toward a point
  moving at the commanded velocity, used for strafing.
- **Downward press** (crouch_walk, dial `press`): a push straight down on the
  pelvis while it is over the asked-for height, never a lift, with a per-step
  cost. Without it the policy stood at ~0.97 of its height whatever was asked
  (98% of steps), so it never visited the low stances it needed to learn. The
  cost makes crouching on its own cheaper than being pushed.
- **Walking starts** (`Locomotion.walk_start`; jump-start RL, Uchendu et al.
  2023). In a share of episodes the gait generator alone walks the wrestler at the
  commanded velocity for 0.6–2 s inside `reset`, then hands over mid-stride. None
  of those steps reach PPO. The share falls 70% → 15% over the rung's first 20M
  steps. (They replaced kicked "stagger"/"swing" reference-state starts: a
  frozen pose plus a shove isn't a real walk.)
- **Foot guide** (`guide_*`): a reference-motion reward on the feet only, from
  `data/walk_guide.json`, faded out between 10M and 30M rung steps so the policy
  settles into its own gait.
- **Head-steadiness ramp** (`head_ramp`): the head-jitter cost ramps in from 2M
  to 15M rung steps, since early stepping is anything but smooth.

### Early termination as shaping

crouch_walk's **off-height cutoff** ends an episode once the hips stay 0.07 off
the asked-for height for 3 s. The height reward alone (raised 0.4 → 1.0) never
got the policy off standing tall, because standing tall was safe and well paid.
The cutoff removed that option. (harder_perturbed later dropped it again to let
its per-type difficulties climb; it keeps the height reward and the gate's
height_hold test.)

## 6. Mirror-symmetry loss

`sumo/symmetric_ppo.py`, maps in `sumo/mirror.py`, test in
`scripts/check_mirror.py`. After Yu, Turk & Liu 2018, "Learning Symmetric and
Low-Energy Locomotion".

**Why.** The walk_forward champion trained without it limped: the right foot
took ~2x the footsteps of the left at half the length. Every task is left-right
symmetric, so rather than adding per-gait reward terms, the policy is asked to be
symmetric directly.

**The loss**, added to PPO's on every minibatch:

```
L_sym = w · ( mean |μ(M_o s) − M_a μ(s)|²  +  0.5 · mean (V(M_o s) − V(s))² )
```

`μ` is the actor's mean action, `V` the critic. `M_o` and `M_a` are the
observation and action mirror maps: **signed permutations**, each its own
inverse. They swap left and right parts, negate lateral components (heading-frame
y, and x/z of angular velocities, which are pseudovectors), negate centre joints
about x or z, negate the walk command's left and turn, and shift the gait clock
by half a stride ((sin, cos) → (−sin, −cos)). Gradients flow through both halves.

Details that make it exact:

- **Symmetric normalization.** The loss works on normalized observations, which
  is only correct if `VecNormalize`'s statistics are mirror-symmetric.
  `symmetrize_rms` replaces them with the mixture of the stats and their mirror
  image before every update, so `norm(M_o x) = M_o norm(x)`.
- **Symmetric noise.** The state-independent `log_std` is projected onto its
  mirror-symmetric part after every optimizer step.
- **Ramp-in.** The weight ramps in linearly over 2M steps from the run's first
  chunk that used it (`mirror_start.txt`), so a policy warm-started from an
  asymmetric one isn't yanked into symmetry at once.
- **Verified against the physics.** `check_mirror.py` runs a mirrored copy of an
  episode and checks it steps bit-for-bit as the mirror image of the original,
  rewards included. With `--model` it measures how one-sided a policy is.

**Weights.** 1.0 on every rung (rehearsal mixes earlier stages into every chunk,
so a rung without it would let one-sided habits creep back), 0.3 on the bout
rungs. A real rikishi favours a side (migi- / hidari-yotsu), so the last
observation pair is **handedness** (own, opponent's), which the mirror negates. A
lefty is exactly a mirrored righty, and a symmetric policy can still favour a
side, keyed on that input.

**Goal self-distillation** rides in the same `train()` (`sumo/goal_distill.py`,
`train.py --distill W --distill-fade N`, the ladder's `distill=` on goto_opponent).
That rung's hand-hold gives the goal command in whole episodes, which the goal's
valid flag tells apart: the policy walked in and won ~90% with it and stood still
without (2026-11-18). So on every sample with an opponent and no goal, the mean
action is pulled toward the same network's mean action on that sample with the goal
filled in from the opponent block (the hand-hold's spot, facing them), teacher side
without gradient: `L = w · mean (μ(s) − sg[μ(s + goal)])²`, `w` fading to 0 over N
steps from `distill_start.txt`. A privileged-teacher distillation (Chen et al. 2019,
Lee et al. 2020; Haarnoja et al. 2024's KL to its skill teachers) where the teacher
costs nothing: it is the policy itself, given the hand-hold's input.

## 7. KL-adaptive learning rate

`sumo/adaptive_lr.py`, `train.py --kl-lr 0.01` (`KL_TARGET` in `ladder.py`),
`runs/<run>/lr.json`. This is rsl_rl's "adaptive" schedule (legged_gym and the ETH
locomotion work built on it), applied per update rather than per minibatch.

After each PPO update, using the update's mean approximate KL between old and
new policy:

- KL > 2 × target → lr ÷ 1.5
- KL < ½ × target → lr × 1.5
- clamped to [1e-5, 1e-3]; carried between chunks in `lr.json`

**Why.** At a fixed 3e-4, harder_perturbed's updates ran at KL ~0.02 with ~23% of
samples clipped, and its full-difficulty gate score sat at ~0.49 for 45M steps
while the difficulty climbed to 0.52. Updates that coarse keep a policy at
good-enough without letting it make the small corrections that holding off a
shove needs. A smoke run settled near 6e-5. In the chunks after the switch, the
pundit score rose from 0.65 to 0.72 (`runs/ladder.log`, 2026-11-17). That is a
before/after observation, not a controlled comparison.

It sits beside SB3's own `target_kl` (0.03), which stops an update's epochs early
when one minibatch overshoots. The adaptive rate keeps updates from getting there
in the first place.

## 8. Asymmetric actor-critic

`train.py mask_privileged`, `env.PRIV_OBS`, `Stage.privileged_obs`. After Pinto et
al. 2018.

The last observation inputs are for the critic only:

- the push being applied right now (force / body weight, point, time left, on);
- the hidden body-randomization errors (friction, strength, muscle speed, §9).

The actor's first layer has zero weights on those columns and a gradient hook
that masks them, so Adam never moves them. The deployed policy can never depend
on anything a bout won't show it. The critic, meanwhile, can tell "that went badly
because I was shoved" from "that went badly because of my action", which gives
lower-variance advantages on the push rungs. In bout rungs the same block could
carry the opponent's hidden state (centralized training, decentralized
execution).

## 9. Body randomization

`BODY_DR` in `ladder.py`, `roster.random_athlete`, `train.py --body-difficulty`.
Domain randomization over the league, in the spirit of Automatic Domain
Randomization, with the body shown to the policy as in Yu et al.'s "universal
policies".

Each episode the learner is a made-up wrestler: a height and weight from the
league's distribution plus two special tags, spread over a share of the league
(the `body` dial, 0.5 → 1 with the difficulty). The policy **sees** its own height
and weight z, its tags' modifiers and the opponent's size, so it can learn a style
per body rather than one cautious average. On top come small **hidden** errors in
friction, strength and muscle speed that it never sees (the critic does, §8): true
domain randomization for robustness.

The gate must hold on **every** one of five fixed eval bodies (median, giant,
tiny, tall_light, short_heavy), each with its own seeds. Shared seeds made every
body meet the same shoves, so one unlucky pair of long leans zeroed a whole
episode type.

Per-body precomputed starts follow the same idea. The shikiri crouch
(`sumo/shikiri.py`, `data/shikiri_postures.json`) and the crouch postures
(`sumo/posture.py`, `data/crouch_postures.json`) are solved per grid body, and
each episode takes the nearest body's. One averaged pose was "nobody's posture":
the old fixed shikiri pose rolled back onto the mawashi within a second on every
eval body.

## 10. The subconscious walk

`sumo/gait.py`, `scripts/walk_lab.py`, `scripts/tune_gait.py`,
`scripts/warm_start_walk.py`. The idea is Policies Modulating Trajectory
Generators (Iscen et al. 2018) and Lee et al. 2020's foot trajectory generator.
Walking isn't what we're here to teach, so the policy gets a walking routine it
can *call on*, the way a person walks without thinking about each step, while it
attends to the wrestling.

### The generator

Four action numbers (forward/back, left/right, turn, hip height) drive a
programmatic **step cycle** whose foot motion is *added* to the policy's own foot
targets, never replacing them. Swing feet follow a cycloid; the stride is linear
in the commanded velocity, so commands mix (half forward + half right is the true
diagonal); turning swings each foot's spot round the hips. A dead zone of ±0.1
keeps action noise from starting a walk.

Balance helpers make the cycle walk on its own across body sizes: stance-leg
weight support (−JᵀF feed-forward torque), SIMBICON-style torso PD through the
stance hips, Raibert foot placement, stance-foot feedback (ankle/hip strategy),
swing feet aimed through the actual pelvis tilt, and an upright chest. **All of
them scale with the walk command's size and are fully off at zero**, so a policy
that never moves its walk command runs on exactly the controller it was trained
on.

Forward and backward walks each have their own parameter set (`*_fwd`,
`*_back`), blended by command direction, and a crouched set (`*_low`) blends in
by the measured hip height.

### Tuning it without RL

The cycle is an optimization problem of its own, solved before any policy uses
it. `tune_gait.py` scores a parameter set by walking a grid of bodies (no policy)
through a table of commands plus stress runs (command changes, shoves): 2 × share
of the run upright, plus tracking if it never fell. Modes: **CMA-ES** (pycma, with
BIPOP restarts), a **Latin-hypercube screen** with a parameter-importance report
that seeds CMA-ES starts, **rescore** (does the cheap fidelity's ranking hold at
full fidelity?) and one-parameter **probes**. Directional sub-spaces
(`--space fwd` / `back`) retune one walk while leaving every other walk as it was.

The walk lab (`walk_lab.tscn`) shows the same grid live, steerable and shovable,
with every helper switchable.

### Handing it to the policy

The first walk_forward run, starting from a widened stand_perturbed policy, stood
still for 5M steps: noise on an action it had never used didn't add up to a walk.
Three things fixed that:

1. **Imitation warm start** (kickstarting / behaviour cloning, then DAgger;
   Schmitt et al. 2018, Ross et al. 2011). Before PPO, the actor is fitted to an
   expert: while walking, the walk lab controller with walk command = commanded
   velocity / max speed; otherwise the original policy with a zero walk command.
   Two pitfalls:
   - *Copycat*: the last walk command is in the observation, so plain cloning
     learns "keep walking if I was walking" and never starts. Those inputs are
     shuffled across the dataset, which forces the walk to be read off the
     velocity command.
   - *Drift*: cloned on the expert's states alone, the policy slid back into its
     old stance within half a second. DAgger rounds roll out the fitted policy
     itself and have the expert label the states it reaches.
2. **Walking starts** (§5): the generator walks for the first 0.6–2 s, then
   hands over mid-stride.
3. **Mixed commands keep the mapping honest.** Trained on forward walks alone,
   the policy asked for a forward walk whatever it was told (96% of steps when
   told to walk backward). walk_forward now mixes in still and backward episodes,
   and walk_backward restarted from a refresher warm start.

The same pattern carried the **hip height**: first a crouch from the policy's
own foot targets (which it never managed), then a hip-height action, then hip
height moved *into* the generator with per-body crouch postures added on top,
and finally made relative to the asked-for height so a neutral action means
"crouch as asked" and the policy only corrects.

### What was rejected

A **march-in-place** generator (one march number, direction taken from the
body's own velocity) was A/B-tested against the directional walker on
walk_perturbed and crouch_walk. It tied on the plateaued rung and lost on the
one still learning, and it wasn't faster in wall-clock time either. The
directional walker stays (`docs/experiments.md`).

## 11. Reward design

Shared by every stage (`Stage.posture_terms`):

- small costs for muscle effort, action jerk and head acceleration;
- **action-bound slack**: the policy may output ±4 while the body uses ±1, and
  every stage charges `0.05 · Σ(excess)²`. Without that slack PPO's Gaussian
  means drift past the clip, where they get no gradient, and the policy freezes
  into bang-bang control. That is what stalled the first shikiri_rise runs (74%
  of action means pinned). Training logs a `sat` column so drift shows early.
- falling (any non-sole touch) or, from the opponent stages on, ring-out ends
  the episode with a fixed penalty.

Locomotion (`Locomotion`):

- **velocity tracking split between body and feet**: half the body's velocity,
  half the smoothed midpoint of the feet. Leaning or falling moves the body but
  not the feet, so it only earns half;
- **footstep (air-time) bonus** at touchdown (legged_gym's "feet air time"),
  paid only for a swing that carried the foot ≥ 5 cm along the command (no kicking
  a leg back to push the body forward);
- **periodic gait rewards** (Siekmann et al.): feet on the clay in stance and off
  it in swing, by the generator's own clock;
- posture and facing terms scaled by how well it's tracking, so standing still
  can't farm them.

Others: crouch_walk's height reward is two Gaussian kernels (a wide one so
standing tall feels a partial crouch pay off, a narrow one for holding it);
**pushes are sized by tipping moment**, not raw force, so a shove is equally hard
on the head as on the hips (`Pushes`; with raw force, upper-body leans caused
~45% of falls); drills pay small per-slot **strategy shaping** scaled by the
`style` dial (§14).

**A win must out-earn staying.** Any stage that pays per step and ends on a win
must pay the win at least what the rest of the episode would have earned, or the
policy learns not to finish: at 50 Hz and gamma 0.99 a 0.4-a-step stream is worth
~35 against a win bonus of 10. goto_opponent and the drills end a win with
`win_bonus` plus the top per-step pay for the remaining steps, discounted
(`GotoOpponent._full_pay`, `Drills._full_pay`). The first drills_simple run (then called drills_push), without
that, went from 0.28 to 0.06 success over 25M steps, standing on the opponent with
its hands on until time ran out.

## 12. Network surgery between rungs

One network climbs the whole ladder, but the observation and action layouts grew
along the way (gait clock, walk command, hip height, touch block, strategy code).
`train.py load_init` rebuilds an older policy at today's sizes **without changing
its behaviour** (function-preserving growth, in the spirit of Net2Net):

- new inputs: zero first-layer weights (`obs_columns` maps old to new);
- new outputs: zero weights and bias (a walk command of 0 keeps the generator
  off), with a small log-std of -2 so their noise stays mostly inside the dead zone;
- `VecNormalize` stats padded (`widen_obs_rms`); inputs that never varied before
  get unit scale instead of a divide-by-zero that would clip them to ±10;
- **silencing unseen inputs** (`silence_unseen_opponent`): a policy that has
  never had an opponent has random, never-trained first-layer weights on every
  opponent input (a constant zero input gets no gradient). They are zeroed, actor
  and critic, so the inputs start silent and are learned from there.

A widened `stand`, `shikiri_rise` or `stand_perturbed` policy gives bit-identical
actions and the same gate scores as the original. Occasionally one output is
reset by hand when it has drifted somewhere useless: the hip-height output sat
past its clamp with no signal, and was re-initialized with a bias picked from a
quick sweep (`runs/ladder.log`, 2026-11-15).

## 13. Judging policies

- **Gate**: the eval episodes' success share at full difficulty, plus any metric
  conditions (`track`, `height_hold`, `face_hips`, `goal_dist`), on every eval
  body. Episode types are **stratified** at their nominal shares
  (`type_schedule`), with fixed seeds per body, so every policy meets the same
  episodes.
- **Pundit score** (`ladder.pundit_score`): the gate eval's success scaled down by
  the worst metric short of its threshold, 0..1, logged with its standard error.
  On a rung with a difficulty, `best.zip` is the policy with the highest pundit
  score, not the highest training return: with the difficulty moving and the
  teacher reweighting, return is highest on the easy stretches. (It used to be
  the worst body's gate ratio, which was mostly the unluckiest body's draw.) A
  best scored on other seeds, or without per-episode outcomes, is re-scored
  before it is compared.
- **Paired comparisons** (`ladder.paired`, since 2026-11-20): every policy meets
  the same episodes, so two evals are compared episode by episode, with the
  standard error of the difference from the episodes where they disagree. A
  newer policy replaces `best.zip`, and a stage counts as **forgotten**, only past
  `PAIRED_Z` = 2 standard errors. On drills_simple two checkpoints flip 30-45% of
  the seeds, so at 50 episodes that is ~0.18 of success. Before, any higher
  score replaced best (its stored score crept up on luck), and "forgotten" was a
  flat 0.1 of gate score, half an episode on the worst body, which flagged an
  unchanged policy ~37% of the time.
- **Eval size from the noise**: harder_perturbed evaluates 20 episodes per body,
  because at 10 one body's success has a standard error of ~0.13 around a 0.8
  policy, and a good one would fail on luck.
- **Regression check** (`regression.json`): after a rung passes, its `best.zip`
  is run through every earlier rung's gate, log-only, to catch forgetting that
  rehearsal missed.

## 14. Strategy codes and drills

`sumo/strategies.py`, `stages.Drills`, `docs/strategies.md` (the full plan).
After AlphaStar's strategy statistic `z`; DIAYN and PSRO are planned for later.

The actor gets a one-hot **strategy code** `z` over 8 slots: 5 named (push,
strike, belt, dodge, pull) and 3 free; all zeros means "your call". The drill
rungs ask for a slot each episode against a standing opponent, and only a win **by
that slot's play** counts. The finish is named by the kimarite classifier
(`sumo/kimarite.py`) and must fall in the slot's group. Each slot has a small
shaping reward (steady hand force for push, stamina-draining strikes for
strike, belt grips for belt, ...), paid only for the slot being played so the
slots are pushed apart, and scaled by the `style` dial down to a floor it keeps
(at 0, the slots collapse back to one answer). Each slot is an episode type, so
the teacher and per-type difficulty follow each one on its own. The mirror maps
leave `z` unchanged: a strategy has no side.

Not built yet: a discriminator to give the free slots distinct styles, `sumo`
with styles, and a per-wrestler tactics bandit.

## 15. Self-play and behaviour costs

**sumo** (`climb_generations`): self-play in **generations**, as in AlphaGo
Zero's evaluator. The learner trains against a pool of its own past snapshots,
sampled with an exponential bias toward recent ones but keeping old ones for
robustness (`OpponentStage`). After each chunk it plays 400 bouts against the
current champion and is crowned the next generation if it scores ≥ 0.55 (draws
half), **and** doesn't score under 0.5 against the older champions. That second
test guards against rock-paper-scissors cycling. The rung ends after 3 chunks in
a row crown nobody, or 20 generations.

Until 2026-11-30 an **economy** rung followed sumo: sumo plus a small stamina
reward against sumo's final champion, its weight adapted to hold even with it, and
passing at ≤ 0.9 of the champion's stamina drain. It was folded into sumo as the
**drain** cost (below): the policy already pays for effort on every rung
(`Stage.posture_terms`) and the bout prices fatigue, so the economy reward was
nearly a rescaled copy of a signal it had, while a separate rung risked washing out
techniques after the last generation. As a cost, economy applies from the first
generation, softly at first, and tightens as the generations go.

Sumo hasn't been climbed yet.

### Behaviour costs across self-play

**The question.** Self-play judges a policy only by its bouts, but some behaviours
matter whether or not they change the win rate. A jerked head is the first example:
it hurts the wrestler and looks wrong, and might never cost a bout. How do these stay
priced once the opponent is the policy itself?

**What the literature does.** Self-play doesn't need a win-only reward. The opponent
is frozen, so the learner is still plain PPO on a per-step reward, and that reward
can hold more than the outcome. Win rate is the only signal for **selection** (who is
crowned, who joins the pool), not for **learning**. That is how the physically
simulated competitive work does it:

- Bansal et al. 2017 ("Emergent Complexity via Multi-Agent Competition", which has
  MuJoCo sumo) add dense shaping to the outcome, annealed away. They annealed because
  theirs only helped exploration. A behaviour meant to stay is never annealed.
- Won, Gopinath & Hodgins 2021 (two-player boxing and fencing) keep the style through
  self-play with a pretrained motor prior and imitation-style terms.
- Haarnoja et al. 2024 (bipedal robot soccer) keep regularisers (upright, joint
  torque) in the self-play stage, plus a KL term toward skill teachers. That KL is
  the literature's version of our rehearsal workers and anchor.
- Liu et al. 2022 (humanoid football) evolve the shaping weights with
  population-based training, selecting on wins.
- AlphaStar (Vinyals et al. 2019) pays pseudo-rewards beside win / loss, each with
  **its own value head**.

**Why not a fixed weight.** Self-play keeps raising the pressure to win, so a fixed
penalty drifts. Either winning outgrows it and it is ignored, or it is too heavy
and the policy turns passive. The standard answer is constrained RL (Altman's CMDPs;
Ray et al. 2019, Safety Gym; Stooke et al. 2020, PID Lagrangian): a behaviour is a
**cost with a budget**, and its weight is a Lagrange multiplier that rises while
the learner is over budget and falls while it is under. The win rate is optimised
subject to the budgets.

**Why not a debuff.** Turning a head jolt into a concussion that weakens the
wrestler makes the world true and can't be reward-hacked. As a training signal it
is weak, though. The cost reaches the learner only as a small shift in win
probability seconds later, so it is learned slowly, and only as far as it costs
bouts. The opponent also learns to *cause* it, which is a different goal from not
doing it to yourself. It suits the canon (conditions are already derived from the
measurements, `sumo/conditions.py`) on top of the explicit cost, not in its place.

**What we do** (`sumo/costs.py`, ladder.py rung key `costs`):

1. **Costs are metered on every bout step, for both wrestlers**
   (`stages.OpponentStage._pay_costs`, `costs.CostMeter`). Each one in `COSTS` is a
   per-step signal >= 0. The priced ones reach A through their own critic (below),
   and at an episode's end info carries A's rate per second (`cost_<name>`, also in
   the replay's result and train.py's progress line). Bouts hand back both sides' rates
   (`BoutResult.costs`), so the ladder's matches measure them.
2. **The weights are Lagrange multipliers** (`costs.Lagrangian`, kept in the rung's
   `generations.json` under "costs"). After each chunk's match a weight goes x `up`
   while the learner's measured rate is over budget and x `down` while it is under,
   within [`w_min`, `w_max`]. This is multiplicative, so it needs no feel for the
   scale. train.py takes them as `--cost-weights head=0.5,drain=0.1`.
3. **Crowning is gated** (`Lagrangian.gate`). A candidate that wins its match is
   crowned only within every budget, or, while the budget is still out of reach, no
   worse than the champion it beat. Otherwise the opponent pool would fill with the
   behaviour being priced, and the generations could drift away from the budget.
4. **Budgets** are numbers, or None with `budget_frac`. Then the budget is set at the
   rung's first match to that share of the champion's own rate (generation 0's),
   and kept. Replace it with a number once real sumo bouts have shown what a
   reasonable rate is.
5. **Rehearsal stays.** The drill and balance stages keep running on the rehearsal
   workers, with the anchor, as the soccer paper's teacher KL does. That keeps the
   drilled skills from washing out (`docs/strategies.md`).

**The head cost.** The posture cost (`Stage.posture_terms`) prices head acceleration
from 5 m/s² and saturates at 10, which a bout's ordinary shoving passes all the time.
The bout cost ignores the first `HEAD_FLOOR` (15 m/s²), is 1 at `HEAD_FLOOR + HEAD_SCALE`
(40 m/s², where `measure.py` starts logging a jolt) and caps at 4. So it tells a snap
of the head from a busy bout. On a stage that prices "head", it replaces the posture
cost's head term, so the head isn't paid for twice. It can't tell who caused a jolt:
being struck in the head costs too, so it also prices leaving the head open. That
makes the game slightly non-zero-sum. With frozen opponents that is harmless, and
crowning stays honest because it is judged on bouts plus the budget, never on summed
shaped return.

**The drain cost** (`costs._drain`, since 2026-11-30; it replaced the economy rung).
Body stamina spent by the wrestler's own effort (`muscles.end_step`: whole-body average
effort past the rest level, grip squeeze in at its share; impacts taken don't count),
as a share of that body's all-out rate, so 0 resting and 1 all-out on every muscle,
alike for every body. Budget `budget_frac` 0.9 of generation 0's rate: while a
generation is over it, crowning asks it to drain no more than the champion it beat,
so each champion is at least as economical as the last until the budget is met.
`w0` is small (0.1 against the head's 0.5) so early generations form their strategy
with effort priced only by `posture_terms` and fatigue; the multiplier climbs while
the learner stays over budget. It doesn't replace posture_terms' effort term, which
keeps working on the rehearsal stages.

**A critic per cost** (`symmetric_ppo.py set_costs`, train.py `--cost-mode critic`,
the default). If the costs were paid in the reward, they would share the one critic
with the outcome's ±10. Its error on who wins is far bigger than any head jolt, so
the cost's part of the advantage would be lost in that noise, and its weight would
follow the outcome's variance through the reward and advantage normalisation. So
the priced costs stay out of the reward and get a value network of their own, as in
PPO-Lagrangian (Ray et al. 2019; AlphaStar and van Seijen et al. 2017's Hybrid Reward
Architecture split the critic the same way):

- **The stage** leaves the cost out of the reward and puts each step's signals in
  info `cost_signal` (`costs.priced` order). Rehearsal workers have none, so they
  count as 0.
- **The cost critic** is a separate MLP (obs → 256 → 128 → one output per cost, ELU)
  with its own Adam, starting at 0 everywhere. It is not part of the policy: it is
  saved beside the zip as `<base>_costcritic.pt` (latest and best only, not
  checkpoints or pool snapshots), so opponents, bouts, `capacity_check` and every
  other loader of policies are unchanged. A chunk resumed from latest.zip takes its
  sidecar; one starting from a champion starts a fresh one.
- **The rollout replay** (`worker_rollouts.py`) values the rollout with it, bootstraps
  timeouts with it as SB3 does the task's, and runs the same GAE per cost.
- **Each minibatch's advantage** is
  `(A_task_normalised − Σ λ_k (A_k − mean A_k)) / (1 + Σ λ_k)`. The costs' advantages
  are centred but not scaled. Scaling them to unit variance would blow up a
  near-silent cost's critic noise. So λ prices one unit of cost advantage against
  one std of the task's: the defaults are `w0` 0.5 in [0.02, 10], about 10x what
  `--cost-mode reward` wants. The `1 + Σλ` keeps the step size steady as λ grows.
- **Its loss** is the MSE on the cost returns, plus the mirror loss's critic share
  when that is on.
- **TensorBoard** logs `train/cost_value_loss`, `train/cost_ev_<name>` (the cost
  critic's explained variance) and `train/cost_lambda_<name>`.

`--cost-mode reward` pays `weight x signal` in the reward instead (terms
`cost_<name>`), for an A/B. A 2-worker smoke run, 2026-11-26: cost value loss 0.16 →
0.04, explained variance 0 → 0.1 over a few rollouts, the task critic's unchanged
(0.85), and a resumed chunk took the saved critic.

**Adding a cost**: a signal function and an entry in `COSTS`, then a rule under the
rung's `costs`. Candidates: energy past a joint's stop (self-injury, `injuries.py`,
needs `env.track_joints`), kinjite near-misses, stepping on the opponent's feet.

**Not done yet:**

- **PID multipliers** (Stooke et al. 2020), if the multiplicative step oscillates
  across the budget.
- **finetune_roster.py** (per-wrestler sumo fine-tunes) doesn't pass the multipliers
  yet.

## 16. References

| technique | source |
|---|---|
| PPO | Schulman et al. 2017 |
| Mirror-symmetry loss, training wheels | Yu, Turk & Liu 2018, "Learning Symmetric and Low-Energy Locomotion" |
| Adaptive difficulty | OpenAI et al. 2019 (Automatic Domain Randomization); Rudin et al. 2021 (legged_gym terrain curriculum) |
| KL-adaptive learning rate | rsl_rl / legged_gym (Rudin et al. 2021) |
| Teacher by learning progress | Matiisen et al. 2017 (TSCL); Portelas et al. 2019 (ALP-GMM) |
| Asymmetric actor-critic | Pinto et al. 2018 |
| Universal policy over body parameters | Yu, Tan, Liu & Turk 2017 |
| Trajectory generator under the policy | Iscen et al. 2018 (PMTG); Lee et al. 2020 |
| Raibert foot placement, SIMBICON torso control | Raibert 1986; Yin, Loken & van de Panne 2007 |
| Capture point (balance inputs) | Pratt et al. 2006 |
| Kickstarting / behaviour cloning | Schmitt et al. 2018; Rajeswaran et al. 2018 |
| DAgger | Ross, Gordon & Bagnell 2011 |
| Helped imitation (BC term on the hand-hold's steps) | Rajeswaran et al. 2018 (DAPG); Hester et al. 2018 (DQfD); Nair et al. 2018 (Q-filter, not used) |
| Jump-start RL (walking starts) | Uchendu et al. 2023 |
| Periodic reward composition | Siekmann et al. 2021 |
| Function-preserving network growth | Chen, Goodfellow & Shlens 2016 (Net2Net) |
| Strategy statistic `z`, league | Vinyals et al. 2019 (AlphaStar) |
| Generational champions | Silver et al. 2017 (AlphaGo Zero) |
| Shaping kept beside the outcome in self-play | Bansal et al. 2017; Won, Gopinath & Hodgins 2021; Liu et al. 2022; Haarnoja et al. 2024 |
| Behaviour costs as Lagrangian constraints | Altman 1999 (CMDPs); Ray et al. 2019 (Safety Gym); Stooke et al. 2020 (PID Lagrangian) |
| A critic per cost, PPO-Lagrangian advantages | Ray et al. 2019; Vinyals et al. 2019 (AlphaStar); van Seijen et al. 2017 (HRA) |
| CMA-ES (gait tuning) | Hansen 2016; pycma |
