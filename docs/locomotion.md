# Locomotion: one speed command (built 2026-11-24)

The walk command's forward number asks the footstep generator (`sumo/gait.py`) for a speed,
from a walk up to the ring's top speed. There is no separate run input: the sprint action
(`A_SPRINT`) and the march (`A_MARCH`) are gone, and the action vector is 36 wide.

## The command

| forward command | asks for (1.80 m body) | how |
|---|---|---|
| -1 .. +1 | -v_back .. v_fwd (0.6 m/s) | the walk, unchanged since the walk rungs |
| +1 .. c_top (3.5) | 0.6 + 1.4 (c - 1) m/s, x sqrt(k) past +1 | the walk turning into a grounded jog |

`GaitParams.c_top`, `v_ext`: ~4.1 m/s at the top on the median body, about what the 4.55 m
ring allows (a charge from the far edge). Past +1 the speed scales with sqrt(height), the
Froude number, as a run does; below it with height, as a walk's stride does. `Gait.velocity`,
`Gait.command_for` (the intent label's inverse), `Gait.top_speed`.

The action space allows +-4 (`env.ACTION_LIMIT`); the wrestler clips every action to [-1, 1]
except the forward command, which it clips to [-1, c_top], and the excess-action cost
(`Stage.posture_terms` "bound") charges that one only past those.

## The generator past +1

- **Strides for the body's own speed.** Past +1 the stride is sized for the body's forward
  speed (smoothed over `stride_tau`) plus at most `stride_lead` toward the asked one, blended
  in over the first unit past +1. A stride sized for 4 m/s at 0.5 m/s throws the feet out
  ahead and the body falls back over them.
- **The jog by speed.** The jog's own params (`JOG_PARAMS`, `*_jog`: period, swing, lift,
  crouch, sway, placement and stance gains, support, pelvis levelling; plus `lean_jog`,
  `pitch_jog`) blend in as that stride speed goes from the walk's top to `v_jog` x sqrt(k).
  Grounded: swing under 0.5, never both feet up.
- **Flight by speed** (2026-11-24). Past `v_fly0` x sqrt(k) of stride speed (1.8 m/s, Froude
  ~0.4) the swing share rises evenly to `swing_fly` (0.62) by `v_fly1` x sqrt(k) (4.1 m/s):
  past 0.5 both feet are up for (swing - 0.5) of a stride, ~0.1 s at the top, as people's at
  4 m/s. The rewards follow the same share (`Gait.swing_now`), with no jump anywhere:
  `Locomotion.stance_weights` shrinks each foot's stance window to 1 - swing and shifts the
  clock to line up with the generator's, so both feet "should swing" around the crossings;
  `footstep_reward` counts a run's footstep whole (time in flight included, if the other foot
  landed during the swing; a two-footed hop still pays nothing) with `air_max` grown by the
  flight. Below `v_fly0` bit for bit as before. `swing_fly` 0 turns it off. Why: the gait clock
  scored a flight phase -1 on the foot that "should" stand, and the touchdown bonus reset a
  swing's time whenever both feet were up, so both rewards forbade running exactly where
  walking runs out (~2 m/s). On since chunk 2 of the ramp re-climb; when it went on neither
  the policy nor the scripted gait got the body past ~1.5 m/s, so it had not yet engaged.
- **The wrestler's limits** open by the jog share (`Gait.jog`): the feet's target slew
  (`RUN_FOOT_SPEED`: a stance foot slides back at the body's own speed) and the PD's velocity
  target (`RUN_PD_FF`).
- **Below +1, bit for bit the walk.** Checked by measurement before removing the old inputs:
  on the mainline policies (median_run v3 latest, 4 seeds x 300 steps per stage) the march
  action was never above 0.1 on run, drills_simple, goto_opponent, harder_perturbed or recover,
  and the forward command never past 1 except on the run rung (54% of its steps, p95 1.63),
  which is re-climbed. Old 38-wide policies lose their last two outputs (`train.load_init`,
  `env._pad_action`, `opponent.FrozenPolicy`); no saved file was rewritten.

## Why (what was learned)

- The generator was built for the walking rungs (0.2-0.8 m/s): command +1 = 0.6 m/s at a
  fixed 0.8 s stride. The **scripted** walk holds ~0.75 m/s on light and middle bodies and
  falls past ~0.9 (walk lab, 2026-11-24, `v_ext` sweeps). That was the "0.8 m/s cap".
- The sprint put speed and the run's shape on one number. To ask for 1 m/s its label had to
  bring in a quarter of the mocap run's shape, which the scripted run fell out of in ~1 s on
  every body. PPO shrank the sprint row to 0 twice (run v1, v2) and a hand-hold lost helped
  (docs/running.md). Meanwhile the policy reached 1.8-2.5 m/s with the sprint at 0, on its
  own foot targets over the 0.6 m/s walk.
- No open-loop footstep shape holds a run up on these bodies (stance knee at its capacity on
  heavy bodies, the hip on its extension stop, the Mixamo clips' shapes included): the
  balance at speed is the policy's. The generator's job past the walk is a rhythm and a
  prior the policy corrects, not a run that stands on its own.
- Literature (docs/refactor/research_gait.md, sources there): one velocity command over the
  full range with a curriculum on the range (legged_gym, Rapid Locomotion; uniform sampling
  to the top speed from the start fails); cadence roughly flat with speed while stride length
  carries it (people: stride frequency rises only ~1.25 -> 1.5 Hz from a fast walk to 4 m/s);
  the schedule fed by measured speed plus a lead, not the command (Lee et al. 2020 restart
  their clock on measured speed). Our walk is already quick (0.8 s, f* ~0.39 against people's
  ~0.23), so the jog shortens the period only a little.
- The Mixamo clips and their pipeline (`build_run_guide.py`, `mocap_dump.gd`, the mocap lab,
  `data/run_guide.json`) were removed with the sprint; they are in git before 2026-11-24
  (commit e07f945) if a style prior (AMP) is ever wanted.

## Tuning

`scripts\tune_gait.py --space jog` (CMA-ES over JOG_SPACE on walk_lab's 1.0 / 1.5 / 2.0 m/s,
a turn, a stop and a shove; `--track-weight 2`). Untuned defaults fell on every grid body at
every speed past ~0.9 m/s. The bar (a prior good enough for RL): a scripted jog to ~1.5 m/s
that stays up on light and middle bodies; past that the policy balances it, as it already
balanced 2 m/s. `walk_lab.py --eval --run` shows where it stands. See docs/refactor/plan.md
for this round's result.

## Open questions

- Backward and sideways stay at their walk caps (v_back, v_lat): sumo has no use for a fast
  retreat yet.
- An energy term (the stamina model's effort cost) so the reward also prefers the jog the
  generator picks by speed (Fu et al. 2021) - not built.
- The lunge pays body speed over the body's 100% speed, now the gait's top (~4.1 m/s) instead
  of the old Froude top (~6.8): its per-step pay is ~1.65x what v1-v3 saw.
