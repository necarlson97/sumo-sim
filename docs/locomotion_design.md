# Locomotion: one speed command (design draft, 2026-11-24)

Status: **draft for review, nothing built.** It replaces the sprint input (`A_SPRINT`,
docs/running.md) with one speed command, the way locomotion RL does it, before more patches
go onto the run rung.

## Why

The walk was built for the first walking rungs (Nov 11), which asked for 0.2-0.8 m/s, a
shuffle inside the ring. So the footstep generator's command +1 was set to 0.6 m/s (`GaitParams.v_fwd`), with a fixed
0.8 s stride period. Nothing physical chose that number.

To go faster without retraining the rungs above it, a second input was appended: the sprint
(`A_SPRINT`), which does two jobs on one number:
1. **speed**: at command +1, (1 - s) x 0.6 + s x 6.8 m/s;
2. **shape**: the run's own params (`*_run`) and the Mixamo clips' footstep paths
   (`run_guide`) blended in, fully by s = 0.25 (~2.2 m/s).

The two jobs can't be separated on one number. To ask for 1 m/s, the intent label had to bring in a quarter of the
mocap run's shape, which the scripted run falls out of in ~1 s on every grid body.
Two training runs (v1, v2) shrank the sprint back to 0. A hand-hold, a body-speed gate and a
label threshold all patched round that. This draft goes back to the design instead.

What already works: the policy reaches 1.8-2.5 m/s with the sprint at 0, on its own foot
targets over the generator's 0.6 m/s walk. On the run rung since the speed dial
was lowered (v3) it stays up in 24/32 standing starts at the training speeds (was 4/32).

## What the literature does

From memory (not re-searched): the broad pattern is solid, but check details before citing.

- **One velocity command over the full range, with a curriculum on the range.**
  legged_gym (Rudin et al. 2022), Rapid Locomotion (Margolis et al. 2022: Mini Cheetah to
  3.9 m/s, grid-adaptive command curriculum), humanoids (Radosavovic et al. 2024). The command
  is an observation; tracking reward exp(-err^2 / sigma). No separate run channel anywhere.
- **Gait from the objective, not from a switch.** Walk-to-run transitions emerge from
  minimising energy (Fu et al. 2021). A clock reward with a swing-ratio parameter gives walk,
  run and hop from one policy (Siekmann et al. 2021). A mocap style prior picks a natural gait
  per speed (AMP, Peng et al. 2021).
- **Gait as an input only to choose it at a given speed.** Walk These Ways (Margolis & Agrawal
  2022) gives frequency, duty factor, swing height and so on as commands. Styles, not a speed
  extension. Sumo has no need to pick a gait apart from speed.
- **A trajectory generator's frequency is the policy's (or scales with speed).** PMTG (Iscen
  et al. 2018) and the ANYmal terrain policy (Lee et al. 2020) use a periodic foot-trajectory
  generator like ours, but the policy outputs its frequency (and amplitude) beside the
  residuals, so the generator never caps the speed. Ours has a fixed period and a fixed speed
  per command: that is the cap.

## Our setup, mapped onto that

| piece | ours today | standard |
|---|---|---|
| the command (observation) | `C_VEL`, asked velocity, compressed past 1 m/s (`env.encode_vel`) | same: keep |
| curriculum on the range | the speed dial (from 20% since v3) | same: keep |
| policy -> generator speed | walk command `A_GAIT` in [-1, 1] -> 0.6 m/s; sprint for more | one command covering the range |
| generator cadence | fixed 0.8 s period (walk), `period_run` / clips (run) | frequency from speed, or a policy output |
| walk vs run shape | switched by the sprint, full by s = 0.25 | by speed (Froude ~0.5), or emergent |
| mocap | the run's footstep shape in the generator, plus a foot-guide reward | a style reward at most |

## Options

**A. Remap the walk command, retrain.** Command +1 means top speed, through a compressed map so
walking keeps its resolution: speed = `encode_vel`'s inverse of c x enc(v_top) (enc(0.6) = 0.6,
enc(6.8) = 2.9, so today's 0.6 m/s sits at c ~0.2, past the 0.1 dead zone). Every trained
policy's walk command then means something else: a re-climb of every rung that walks.

**B. Extend the walk command past 1, keep its meaning below.** The action space already allows
+-4 (`env.ACTION_LIMIT`); only the gait clips the command to [-1, 1]. Forward command c in
[1, C_TOP] maps on from 0.6 m/s to the top (compressed, as A). Below 1 nothing changes, so
trained policies walk exactly as now, apart from samples past 1 that the clip used to cut
(to be measured; the run rung's walk command learned to sit at 0.7-1.1). Unlike the sprint,
this extends a dim the policy already drives and already has a label for, not a new output
starting under a dead zone.

**C. A frequency output (PMTG-style).** Keep the command's meaning and add a cadence output. It
lifts the period cap but not the stride's, and it adds an output that has to be learned from 0:
the sprint's problem again.

**Recommended: B, with a speed-scheduled generator (below).** It is A's design (one speed
command, gait by speed) with A's carry-over problem gone: nothing below today's command +1
changes. If B turns out to change trained behaviour measurably, fall back to A and re-climb.

## The generator under B

As the command's speed rises past the walk:
- **Cadence and stride from data.** Stride period as a function of Froude speed, fitted to
  points we have: our walk (0.8 s at 0.6 m/s on the 1.80 m body) and the Mixamo clips (walking
  1.03 s at 1.80 m/s, jogging 0.87 s at 2.12, jog_forward 0.83 at 2.68, running 0.70 at 4.80;
  `build_run_guide.py`), checked against human cadence data. Stride length = speed x period.
  (Our 0.8 s walk is quicker than the clip walk: a short-stepped shuffle; the fit has to keep
  both.)
- **Walk to run by speed, not by an input.** The run's params come in across the walk-to-run
  speed: Froude ~0.43 from the clips (`Gait.walk_run_speed`, ~1.98 m/s on the median), ~0.5 in
  people. Below it the walk's shape; above, swing past 0.5 (flight) and the run's support gain.
- **Strides sized for the body's own speed** (`run_lead`, as now), so asking for 5 m/s from a
  standstill doesn't throw the feet out ahead.
- **The mocap shape leaves the generator** (`run_guide` 0). Open-loop clip shapes didn't stay up
  on any grid body, with or without the policy (docs/running.md). The clips stay as data for
  the cadence fit and, if the learnt run looks wrong, as a fading foot guide or AMP style prior.
- **Sprint retired.** `A_SPRINT` stays in the action vector (removing an index shifts the
  layout), always 0, unlabelled, ignored by the gait; mirror map unchanged.

## The reward

The run rung's reward stays (tracking, facing, footsteps, gait clock, lunge pay). Two changes:
- The intent label is the walk command for the asked speed over the whole range
  (`Gait.command_for` without its clip at 1), so there's one label on one dim.
- An energy term (the stamina model's effort cost, already planned in docs/running.md) so the
  walk-to-run choice the generator makes by speed is also what the reward prefers (Fu et al.).

## Migration

1. Build B in the gait with the extension off (C_TOP = 1): bit-identical, `snapshot_check.py`
   passes.
2. Measure how often trained policies' forward command exceeds 1 (walk rungs, goto, drills,
   run v3) on their own rungs; if rarely, turn the extension on and check every passed rung's
   gate score is unchanged (the ladder's forward check).
3. Fit the cadence schedule; walk_lab.py `--eval` at speeds 0.6, 1.0, 1.5, 2.0, 3.0 m/s on
   the grid bodies with the scripted generator. The bar is a scripted walk up to ~1.5 m/s that
   stays up on light and middle bodies. Past that the policy is expected to balance it, as
   it already balances 2 m/s.
4. Run rung: label on the walk command, sprint off, the speed dial as v3. Start from v3's latest.
   Fast checkup at the first chunk against v3 on matched seeds (probe.py at the training dials).
5. Leave the sprint-era code (hand-hold, body gate, sprint seed, `walk_run_speed` label
   threshold) in place but off until B passes step 4; then remove it in one change.

## Open questions

- Top speed: the speed dial runs to 100% of the Froude top (~6.8 m/s). The ring only allows
  ~3-4 m of run (4.55 m across), where a heavy body reaches ~4 m/s at most. The dodge's charging
  B needs ~2-4 m/s. Is the gate at 100% the right bar, or ~60%?
- Backward and sideways: same treatment (B on the other dims), or leave them at their walk caps?
- The lunge: unchanged (it pays body speed, whatever the gait). Does its launch need the
  generator's cadence to jump at once (the "ramp" question in docs/running.md)?
