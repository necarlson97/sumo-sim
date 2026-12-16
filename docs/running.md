# Running: plan (partly built)

**2026-11-24: the sprint is gone.** Speed is now the forward walk command past +1 and the gait's
grounded jog (docs/locomotion.md); the sprint action, its hand-hold, label, seed and floor, the
Mixamo run guide and the mocap lab were removed. What follows is the history up to then (the
sprint-era sections are kept for their lessons, not as a description of the code).

Built until then: the gait's sprint input and run regime with the Mixamo run guide, the walk lab's sprint
controls, ghosts and run tuning, the mocap lab (kinematic playback), the policy's sprint action
(`A_SPRINT`), the `C_VEL` encoding with frozen statistics, the `run` stage and its ladder rung
(after recover; climbing since 2026-11-23), its lunge episodes (`Run`'s "lunge" type, below).
Not built yet: the tachiai drill.

Why run at all: getting off the mark fast is the tachiai, and a run feeds dodges,
goto walks across the ring and new fall-catching starts. Running is a well-solved RL
problem, so the plan leans on what worked elsewhere (below, "Sources").

## Decisions so far

- **A sprint action**, output by the policy and read by the gait as its sixth input
  (`Gait.step`), appended like the march was (`N_ACTIONS` 37 -> 38,
  `N_ACTIONS_PRE_SPRINT` = 37; `train.load_init` pads older policies with zero
  weights, so every trained policy keeps sprint 0 and walks exactly as now).
- **The asked speed stays in `C_VEL`**, no new input. To keep walking commands
  where trained policies know them: freeze `C_VEL`'s VecNormalize statistics (copy its
  mean and variance back after each update) and encode it unchanged up to walking
  pace (~1 m/s) and compressed above it (e.g. `1 + log(v)`), so 7 m/s reads ~3, not
  20 spreads out and clipped at 10.
- **Speeds scale by Froude number** (v^2 / g L, L the hip height), not by height. The
  anchor: an offensive lineman, ~1.93 m and ~142 kg, sprints ~7 m/s: Froude ~4.8. At the
  same Froude, 100% difficulty is ~6.75 m/s for the 1.80 m body and ~6.8 m/s for the
  184 cm median (`GaitParams.v_run` x sqrt(height / 1.80)); the dial runs past 1 to 1.5.
- **The rung sits after harder_perturbed, before goto_facing**, climbed as a detour
  (glossary "Worked on"): it starts from the newest policy and rehearses every rung
  above it, so nothing finished is lost; that pauses whatever rung is climbing.
- **No crouch running.** Standing height only (height input 0, 0); crouch_walk and
  harder_perturbed stay in the rehearsal list.

## The gait (built)

`sumo/gait.py` `GaitParams`: sprint s (0..1, slewed at `sprint_rate`) blends the run's
own params (`RUN_PARAMS`, `*_run`: period, swing, lift, crouch, sway, placement and
stance gains, support, pelvis levelling; plus `lean_run`, `pitch_run`) in by s x how
far the command points forward (`Gait.run_share`), and the forward speed at command +1
from `v_fwd` x k to `v_run` x sqrt(k). Run strides are sized for the body's own speed
(smoothed over `run_tau`) plus at most `run_lead` toward the asked one: sized for the
asked speed, they threw the feet out ahead of a body still at 0.5 m/s. While running,
two limits open by the run share (`sumo/wrestler.py`):

- **Feet's target slew** (`TARGET_SPEED` 2.5 m/s + `RUN_FOOT_SPEED` x run): a stance
  foot slides back under the hips at the body's own speed, so 2.5 m/s capped any gait.
- **The joint PD's velocity target** (`Wrestler.qd_des`, `RUN_PD_FF`): the PD damps
  with kd = 0.06 kp against the joints' own speed, ~1000 N m on a leg swinging at
  5 rad/s; while running it damps toward how fast its target moves instead.

Sprint 0 is bit-identical to the walk (checked against the code before it), and
`snapshot_check.py` passes. Walk lab: hold F (or the right trigger), the panel's RUN
section, `--cmd=1,0,0,1`; `walk_lab.py --eval --run` (`RUN_COMMANDS`, `RUN_STRESS`);
`tune_gait.py --space run` (merges only the run's keys).

**Where the scripted run stands** (2026-11-23): it doesn't run. The best tuned set at
3 m/s (`runs/tune_run_3ms.json`, CMA-ES, 26 min) stays up in 6 of 7 runs but moves
~1 m/s, a shuffle. Debugging foot tracking found the swing leg follows its target
within a control step, and three physical limits in the stance:

1. The stance knee lands bent (~1.2 rad) and pins at its extension capacity
   (~470-590 N m, ~3 N m/kg on the 160 kg median): the hips sink and the leg folds.
2. The hip sits on its 0.5 rad extension stop as the stance foot slides back under an
   upright pelvis, with almost no torque left there (`pitch_run` is for this).
3. Low-lift feet drag on knees locked straight, and the body topples forward over them.

Heavy runners that are weak for their weight run grounded (duty factor over 0.5, no
flight; elephants' "Groucho running"), on straighter legs with quick, short footsteps.
That is the regime to aim the generator at.

**The mocap run guide** (2026-11-23, later): Mixamo clips (the user's Locomotion Pack;
`assets/mocap/*.fbx`, gitignored) dumped by `scripts/mocap_dump.gd` (headless Godot,
runtime `FBXDocument`, tracks chained by hand) into `runs/mocap/`, and turned by
`scripts/build_run_guide.py` into `data/run_guide.json`: per clip, one stride's sole and
hand paths relative to the hip joints in hip-joint heights, Froude speed and period,
swing share, lean. jogging 2.1 m/s (swing 0.54, barely any flight), jog_forward 2.7 m/s
(0.63), running 4.8 m/s (0.68, 20 deg lean). `GaitParams.run_guide` (default 1) puts that
shape, timing, arm swing and lean in place of the cycloid by the run share, blended by
Froude speed and stretched to the stride (`RunGuide`); `guide_center` moves the stance
under the hips (the clips stand mostly behind them), `guide_catch` lands a foot ahead by
the capture point's offset. Result: **every grid body falls within ~2 s at 1.8 m/s and at
3 m/s, light ones too**, the same way as before: the centre of mass runs ahead of both
feet and the pelvis pitches over. Neither centring nor the catch changed that. The swing
hip's flexors are also at their capacity in 38% of swing steps on the 160 kg body (12% on
97 kg), so the swing leg trails at speed. Conclusion: an open-loop footstep shape, the
clips' included, doesn't hold a run up on these bodies; the balance has to come from a
closed loop, i.e. the policy. The guide stays as the shape and timing for the reward
(below).

**The guide, checked kinematically** (`scripts/mocap_lab.py`, `res://mocap_lab.tscn`): two
fixes after watching it. The contact window was 5% of hip height, which took in the foot still
coming down and moving forward, so the stance foot slid back at half the clip's speed (now 1.5%,
`CONTACT`), and strides stretch by the guide's own stance speed (`stance_speed_hat`). And the run's
shape came in only by the run share, linear in sprint up to 6.75 m/s, so a jog was 25% guide and
75% walk cycloid: now the shape is in fully by `run_shape_full` (0.25, ~2 m/s, Froude ~0.5)
while the speed stays linear. Planted-foot slide over speed: the walk 0.00, the clips at their own
speeds 0.08, the walk -> run -> stop ramp 0.12-0.17 (to ~0.9 inside the blend).

**What the generator is for**: a steady jog-level rhythm (the clock the reward reads)
and a prior the policy corrects, as the walk generator was (it tracked 0.78 before RL).
Top speed and the launch are the policy's to learn through its sprint action, not
the generator's. So: tune it until it holds a grounded jog (~2 m/s) on every grid
body, and stop there.

## The `run` rung

Stage `Run` (a `Locomotion`, own name), standing height, flat floor (`SceneSpec(1)`).

**Episodes**: 10 s, long enough to run 40-70 m at speed, ten times the ring.
Episode types, each with its own difficulty:

- `ramp` (2026-11-24): from standing or the shikiri crouch, the asked speed rises evenly
  from 0 to the dial's top over the `ramp` dial's time (5 s at difficulty 0, 1.4 s at 1,
  about a heavy body's start off a line), then holds it 3 s. A success also needs the
  hold's mean hips speed at 0.7 x the top. Its fall step logs the asked speed
  (`ramp_fall_v`, `ramp_fall_fr`), so where in the speed range the policy breaks shows
  directly. Why: the other types asked for a fixed 3 m/s^2 whatever the difficulty, and
  the speed dial began at 35% (~1.4 m/s), past what the walk holds, so difficulty 0 was
  already the hard part; the climb stalled at ~0.22 (chunks 1-7 of the re-climb,
  docs/refactor/plan.md). Now every type rises at top / ramp time, and the speed dial
  begins at 20% (~0.8 m/s, where the walk is reliable). First probe (latest.zip before
  any ramp training, median, 16 each): difficulty 0 16/16, 0.25 11/16 (the rest short of
  speed), 0.5 0/16 (falls ~1 s into holding ~2.5 m/s, or short of it), 1 0/16 (falls
  1-2.5 s into holding 4.1 m/s; its hold's hips speed ~0.3 x the top).
- `stand`: from standing, the speed asked rising at the type's rate (top / `ramp` time),
  then held or changed: speed up, ease off, **stop** (stopping from a run matters as
  much as starting: the ring's edge, the drills).
- `walking`: already walking at the episode's start (`walk_start`'s jump start),
  then asked to run.
- `running` (2026-11-24): mid-stride at speed from tick 0, a moment of a motion-captured run
  fitted to the body (`sumo/run_starts.py`, below), the start's speed held 5 s; a success
  needs the mean hips speed at 0.7 x it, as the ramp's.
- `shikiri`: from the shikiri crouch (`shikiri_for`), asked to run.
- `lunge` (below).

**Commands**: speeds drawn uniformly from 0 to the dial's top, with an extra share
near the top so the edge isn't rare (a simple form of Margolis et al.'s adaptive
command curriculum). The asked speed always sets the sprint input's label (intent
labels, `env.intent_label`; `Gait.command_for` extended to give (forward, sprint) for
a speed past the walk's).

**Reward**: the walk's (`Locomotion.task_reward`: tracking, body and feet; facing;
footsteps; the gait clock's contact / swing terms, whose swing share past 0.5 asks for
flight), plus an effort cost from the stamina model (minimising energy is what makes
the walk / run switch appear by itself at the right speed; Fu et al. 2021).

**Speed pay** (2026-11-24, `Run.speed_weight` 1.0): each step also pays the hips' speed
along the command, capped at the asked speed, over the body's 100% speed (with the hips
facing; not while asked to stand still, not in lunge episodes, which have their launch
pay). Why: tracking pays 1 - |v - asked| / asked, so a m/s is worth 1 / asked of it, a
quarter as much at 4 m/s asked as at 1, while a fall costs every later step's pay. The
policy settled into a safe lean-back walk at ~1.5 m/s and never pushed past it (ramp stuck
at difficulty ~0.26, gate success 0-0.01 for 15M steps). At the median's ramp at
difficulty 0.26 it adds ~0.23 a step against tracking's ~0.52.

**Running starts from motion capture (2026-11-24)**, reference state initialisation (Peng et
al. 2018, DeepMimic): the Mixamo clips (`assets/mocap/`, gitignored: jogging 2.1 m/s,
jog_forward 2.7, running 4.8) dumped by `scripts/mocap_dump.gd` (headless Godot) into
`runs/mocap/`, one stride each built into `data/run_starts.json` (`python -m sumo.run_starts
--build`: points relative to the hips in leg lengths, sole heights, swing windows, Froude
speed). A start: the clip nearest the drawn speed (played 0.4-1.3 x its own speed), a random
moment of it, mirrored half the time; legs, arms and head on this body's own lengths through its
IK, the lowest part on the clay (lifted in a flight); velocities from the same pose a moment
later (root moved on by the speed and kept over the lower foot sideways; the hips' rise and fall
from the clip). Knock knees fixed (19:47): the feet's yaw came from the clip's ankle -> toe
vectors, which turn 15-75 deg in (a quirk of the dump), and with no ankle yaw joint that is the
hip's rotation, so bent knees swung in; and a high back-kick wants more hip extension than a
wrestler has, which the foot-only IK met by twisting the leg sideways (hip rotation, abduction
and ankle inversion at their limits). 10% of jogging starts crossed the knees and 27% started
with the legs touching (40 starts), 13% of faster ones. Now the yaw follows the clip's knee plane
(none for a straight leg) and each leg is refit to the clip's knee and ankle positions as well
as the foot's orientation (`_legs`, within the joint ranges): 0 touching or knees in at either
speed, the knees 3-8 cm out of the hip-ankle line as in the clip. The gait's clock is set so the foot swinging is the clip's, its command, stride
speed and jog share to the speed's. Checked: the stance foot still (~0.1 m/s), IK within mm
(5-12 cm when the clip's back leg reaches further than ours), hips at the speed. The policy before
any of it: 8/16 at 0.9 m/s, 5/16 at 1.2, 0-1/16 at 1.5-2 (the swing leg stays behind its target,
the chest pitches over: its wall), the trunk lean made no difference (1 / 0.5 / 0 x the clip's:
1, 0, 0 of 16 at ~1.7 m/s). So starts begin at 0.9 x sqrt(k) m/s and the type's own difficulty
raises the top (5/24 at the rung's level when it was added).

**Lead-in running starts tried and dropped (2026-11-24)**: a `walking` start at running speed
needs something to drive the lead-in, and the scripted gait alone can't run. Lead-ins with
the walk command asking 1-3.5 m/s reach 0.5-0.75 m/s (it steps in place); towed by a
velocity-tracking force on the hips and chest it falls past 1.5 m/s (4/6 at 1.5, 6/6 from 2);
`walk_lab.py --eval --run` agrees (28/90 survive, 0.2-0.4 of the asked speed from 2 m/s).

**Dials**: `speed` (the top asked speed, from 50% to 100% of the Froude top, overshoot
to 150%), `push` (0 up, shoves as in walk_perturbed), and the lunge's own (below).

**Gate**: track >= ~0.5 at the dials' tops, falls low, `face_hips`, and the lunge's
launch metric.

**Retargeted 2026-11-26: a 2.5 m/s top, reached fast.** What the tachiai needs is getting up
to speed quickly, not a top speed; the gate's ramps were falling while holding ~4.15 m/s (the
gait's top, the old 100%) and the ramp type's difficulty sat at ~0.46 for ~50M steps. Now
(ladder.py's run rung, `stages.Run`):

| dial | 0 | 1 (the gate) | 1.5 |
|---|---|---|---|
| `speed` (x the gait's top) | 0.2, ~0.8 m/s | 0.6, ~2.5 m/s (median; 2.4 tiny, 2.65 giant) | 0.8, ~3.3 m/s (under the command's ceiling, so the overshoot is askable) |
| `accel` (m/s^2, every type's rise; replaces `ramp`, s from 0 to the top) | 0.5 | 3.0: 2.5 m/s in ~0.85 s | 4.25 (an OVERSHOOT dial) |
| `lunge` (m x k by 0.5 s) | 0.1 | 0.375 (= 3 m/s^2 held, the ramp's; was 0.6, ~4.8 m/s^2) | 0.375 |
| `push` | 0 | 0.6 | 0.9 |

Success: the ramp's hold at `ramp_ok` 0.9 x the top (was 0.7: ~2.25 m/s mean over the 3 s
hold); a running start's at `running_ok` 0.7 (as before); a lunge finished, the launch
distance, and the hips at `lunge_cross_ok` 0.9 x the asked top as they cross the line (still
running there: the launch test alone passes a big first step and a stumble, the line speed
alone a slow build over 2.4-3.8 m, which needs only 0.8-1.3 m/s^2). The gate's numbers are
unchanged (success 0.6, track 0.5, face_hips 0.8 on every eval body). Each type's difficulty
was carried over (difficulty.json): `running` x2 (same asked speed), `lunge` to the same
launch distance, `ramp` to 0.5 (~1.7 m/s top at ~1.75 m/s^2: its speed and acceleration
can't both be kept on one difficulty), the rest as they were (same shoves). First look,
best.zip of 2026-11-25 23:28 at the new gate dials (median, 4 each): ramps all up through
the 0.85 s rise and the 3 s hold, ending at ~0.75-0.8 x 2.46 m/s (none at the 0.9 mean), lunges and running
starts falling, stands fine.

**Rehearsal**: the usual rule (every earlier rung not contained in a later one) plus the
worked-on rungs above it; the teacher spreads the shares.

**v1 never sprinted (2026-11-23, runs/median_run_v1).** After 5M steps: success 0 on
every type, the sprint output untouched (row norm 0.02, bias 0, log_std -2, so always
under the 0.1 dead zone), the policy leaning to 1.5-2.6 m/s on the walk gait and
falling. These are the march's lessons again (docs/experiments.md "Stepping by step effort
alone"):
- A new output at zero under the dead zone gets no gradient. The label's trust region
  (`IMITATE_STEP`, 0.25 x std 0.135 = 0.034 a rollout) couldn't outpull PPO's "sprinting
  falls", and the anchor held it at 0.
- The policy holds its walk command **back** (-0.3 to -0.5) while asked to run forward
  (the drills' catch-step habit). Under the old run share (sprint x how far the command
  points forward) that zeroed the run whatever the sprint said: a seeded sprint at 0.5
  ran nothing.

v2's fixes:
- **Seeded sprint** (`sumo/sprint_seed.py`, train.py when a sprint-labelling stage
  starts from a policy whose sprint row is all zero): ridge on the last hidden layer to
  the intent sprint on run states and to `OFF` (-0.2) on rehearsal states. On
  drills_advanced: R^2 0.72-0.83, past the dead zone on 90% of the steps where a run is
  asked and 7% where it isn't. log_std -1.5. The fit is saved as `sprint_seed.npz` and
  also put on the anchor's frozen teacher, so rehearsal is anchored to "off", not to 0.
- **Label floor**: the sprint label's trust-region step is at least 0.15 a rollout
  (`symmetric_ppo.set_imitate_floor`, train.py `SPRINT_LABEL_STEP`).
- **The sprint runs forward by itself** (`Gait.run_share` is the sprint): the command's
  walk blends into the run straight ahead, and the gait is engaged by the run. This is
  the "mechanical, not more training" fix of the march's verdict. Sprint 0 is unchanged,
  and so is command +1.
- **Authority** (info `authority`, `run_share`): on steps with the run more than half
  in, the hips' forward speed over the velocity the gait asks for (march v6 learned its
  action and had authority 0).

Untrained, with the seeded sprint: run share 0.6-0.7 on stand / walking starts,
authority 0.3-0.9, still falling at ~1.5 s.

**v2 after its first chunk (5M).** Success 0, authority 1.03 (when the run engages, the
body keeps up), but the run share was only 0.11:
- The walk command learned its label (-0.4 -> +0.7..1.1). Its noise is large and walking
  forward is safe.
- The sprint went the other way: its row shrank (|w| 0.147 -> 0.118), acting ~0.12 where
  its label asked 0.46. PPO's "sprinting falls" outpulled a label at weight 0.5.
- The seed itself had undershot (ridge toward the middle: 0.36 for 0.46).
- The gait slewed the flickering action away (0.8/s).

Fixes, continuing the same run:
- The row refitted on the run's own states (`python -m sumo.sprint_seed PATH`,
  `reseed`): run states weigh 3x the rehearsal's, then the fit is calibrated to the labels
  (`RUN_WEIGHT`, mean 0.43 for 0.46).
- The sprint label at weight 1, a helped step's (`env.SPRINT_LABEL_WEIGHT`, per-dim
  `dim_scale` on intent rows); the walk command's stays at 0.5.
- `GaitParams.sprint_rate` 0.8 -> 2.0/s.

Traced: sprint 0.3-0.66 against labels 0.2-0.65, the run fully in by 0.4-0.6 s, falling
at ~1-1.4 s.

**Is the body the limit? (2026-11-23, no.)** Stronger legs (hip and knee extension x1.3,
plantarflexion x1.5) made the limits bind a third less often but didn't make the run policy run
faster or fall later; the scripted run falls even at x3 strength. The bottleneck is learning the
sprint. Data, the `SUMO_MUSCLE_TEST` / `SUMO_MUSCLE_SAT` hooks, and what would reopen the question:
docs/experiments.md "Is the body too weak to run?".

**The sprint label's weight never reached the trainer** (found 2026-11-23): `env.imitate_info`
dropped the intent row's `dim_scale`, so v2's "weight 1" sprint label trained at the walk's 0.5.
Fixed; a relaunch of the rung trains it at 1 for the first time.

**The sprint hand-hold (built, lost helped, off).** `Run` can set the sprint action all the way to
its intent label's in helped episodes (the hand-hold's chance at reset; `probe.py --helped on|off`),
imitated, the walk command's intent label beside it at intent_label's weight (`Run.imitation`). The
idea: PPO's "sprinting falls" can't push back on an overridden dim, and the rest of the policy gets
to meet the run's states. Probe on the run policy at ~12M (runs/snap_run_v2_12m, median body, seeds
3000-3031, 32 per type), helped / unhelped: falls at 2.1 / 3.0 s from a stand, 2.8 / 3.7 s walking,
1.7 / 2.3 s from shikiri, 1.0 / 1.4 s in the lunge; peak speed 1.6-1.75 against 2.0-2.45 m/s. It
loses everywhere, so it isn't imitated (docs/hand_holds.md step 3): the ladder's run rung has no
hand_hold dial. The help only says "sprint as asked"; the gait's run is fully in by sprint 0.25
(`run_shape_full`, ~2 m/s asked) whatever the body's speed, and the scripted run falls in ~1 s on
every grid body, so asking for it sooner just falls sooner.

**The run's shape gated by the body's own speed (tried, off).** `GaitParams.run_body_on` /
`run_body_full` (m/s, x sqrt(k); `run_body_full` 0 = off, the default): the shape is in no further
than the body's smoothed forward speed has gone from on to full, while the strides are still sized
for the body's speed plus `run_lead` by the sprint. With 1.0 / 2.2: the scripted run stays up 2-5 s
on the light and middle bodies (was ~1 s; the 285 kg ones still ~1.2 s), but its walk never gets
past ~0.7 m/s, so the run never engages. The run policy at ~12M (the same 32 seeds a type), helped
/ unhelped, falls at 2.1 / 3.2 s from a stand, 3.1 / 4.2 walking, 1.8 / 2.1 shikiri, 1.05 / 1.1
lunge; the helped episodes improve a little on the ungated gait (stand peak 1.6 -> 1.9 m/s) and
the unhelped ones are much as they were (the lunge falls sooner: 1.4 -> 1.1 s). The help still
loses everywhere. Every run episode, helped or not, falls within ~1-4 s: what's missing is
balance at speed, not the sprint or the gait's shape.

**v3: the speed dial from 20% (2026-11-23 23:06).** At difficulty 0 the asked top is ~1.4 m/s,
not ~3.4. In the next 10M steps training success rose from ~0.01 to 0.3-0.5 in every type, and at
the training dials (32 seeds) the policy stays up in 24/32 standing starts (was 4/32) and 31/32
lunges (was 20/32), though more carefully: peak speed 1.8 against 2.3 m/s. Its sprint fell further
(0.013).

**Where the walk gives way to the run, from the data (2026-11-24).** The sprint label was the gait's
speed mapping inverted, so it asked for a sprint from the generator's walk top (0.61 m/s) up, the
run's shape half in by 1.4 m/s: on the body card the sprint was "green" through nearly every run
episode. Now `Gait.sprint_for` asks for none below `Gait.walk_run_speed`, from the mocap clips
(`build_run_guide.py` writes `walk_run_hat` into data/run_guide.json): the walking clip runs at
1.80 m/s, Froude 0.36 (v / sqrt(g H), H the hip joints' height), the slowest run clip (jogging) at
2.12 m/s, Froude 0.50; halfway, in sqrt(Froude), is 0.653: 1.90 / 1.98 / 2.09 m/s on the
168 / 184 / 204 cm bodies (Froude 0.43, about the walk-run switch measured in people, ~0.5).
Between the generator's 0.6 m/s and there the policy walks faster on its own footsteps, as v3 is
learning to. Past it the label jumps to sprint ~0.22, the run's shape ~90% in: a gait switch.

**Pinned at today's level (2026-12-07).** After ~1.37B steps on the rung (2026-11-23 to 12-07; 1022.7M to
2395.8M) the gate sat at 0.02-0.12 and eight launch / speed A/Bs in two days had failed, so the gate was set to what
the policy does, to move on and come back with a new idea (the user's call). Where it got to, on the human body:

| | start (11-23 to 11-26, old body) | best (11-29 to 11-30) | 2026-12-07 | the old gate |
|---|---|---|---|---|
| hold, asked 2.5 m/s (while up) | 1.18-1.35 m/s | ~1.8 | ~1.96 (0.78 x top) | 2.25 (0.9 x top) |
| footstep | 0.36-0.45 m | | ~0.60 m | |
| lunge, by 0.5 s | 0.11 m (~0.9 m/s^2) | 0.27 m (~2.2) | 0.20 m (~1.6) | 0.386 m (3) |
| lunge, hips at the line | ~1.55 m/s | ~1.7 | ~2.0 | 2.25 |

What's known of why (docs/experiments.md, "The run's plateau" on): the launch is as fast as the CoM leads the centre of
pressure (r 0.82), and leaning further falls more; not the muscles (strain 0.35-0.5), friction, the command or the
cadence; the run is the policy's own foot offsets, which explore 1-4 cm. Helps that towed or paid for speed didn't
carry over unhelped or through rehearsal. Untried, for a return: shoves from behind in the hold or ramps from a running
start at the plateau (slowness made risky); a gait timed for the launch, not by the body's speed; smaller or colored
exploration noise judged trained; and the tachiai drill, where the launch is the whole task.

The gate now (`stages.Run`, ladder.py's run rung; scored `pinned-2026-12-07`):

| | was | now |
|---|---|---|
| `speed` top | 0.6 (2.5 m/s median) | 0.4 (1.67 m/s) |
| `accel` top | 3.0 m/s^2 | 1.6 |
| `lunge` top (`lunge_dist`, m x k by 0.5 s) | 0.375 | 0.15 |
| `lunge_cross_ok` (x top at the line) | 0.9 | 0.7 |
| `lunge_margin` (finish line inside the bales) | 0.35 m | 0.6 m |
| `push` top | 0.6 | 0.3 |

Judged beforehand on the 14:10 latest.zip (30 a body, `runs/probe/run_plateau/gate_at.py`): mean 0.745; median 0.90,
giant 0.70, tiny 0.77, tall_light 0.77, short_heavy 0.59; tracking 0.64, face_hips 0.96. At speed 0.45 / accel 1.8 it
was 0.64 with short_heavy 0.48. The heavy bodies and the lunge set it: lunge-only with no distance or line-speed test,
44% finish (short_heavy 20%), the rest fall or step out first; all three lunge checks loosened, 52%. difficulty.json was
rescaled so each type asks the same top speed as before (old: `difficulty_before_2026-12-07.json`); types past 1 train
harder than the gate (speed and accel overshoot), and the body dial goes to its top there.

**Raised a step on the new body (2026-12-16).** The run rung was reopened for the new body on 2026-12-15 (ladder.log
19:13; `MIN_STEPS`). After its first chunk, `runs/probe/run_newbody/gate_at.py` (30 a body) judged its best.zip beside
the 12-07 snapshot on the same settings: the old gate 0.18 (old body 0.07); speed 0.45 / accel 1.8 with the old lunge
checks 0.73 (0.61); with the pinned lunge checks 0.81, gate score 0.98 (0.64); the pinned gate 0.84 (0.75). The heavy
bodies gained most (short_heavy 0.59 -> 0.96 at the pinned gate) and the lunge (~0.6 -> ~0.92); tiny fell behind
(0.44 at speed 0.45, old checks) and tracking dropped (0.63 -> 0.53, its bar 0.5). After 20M on the new body at the
pinned dials, `raise_after.py` raised the gate to speed top 0.45 (1.88 m/s median), accel 1.8, push 0.35, lunge checks
as pinned, scored `raised-2026-12-16`, and rescaled difficulty.json the same way (old kept as
`difficulty_before_2026-12-16.json`); the last 5M of `MIN_STEPS` trained at the raised dials before the gate could pass.

**The lunge's label (2026-12-07, A/B queued before the pinned gate is judged).** The user saw lunges lift a foot while
both feet bore weight, lurch sideways and fall. The lunge asks the top from tick 0, so its intent label asks the gait's
jog from the shikiri crouch, and the gait lifts a swing foot on its clock whatever the load. Untrained
(`runs/probe/run_plateau/lunge_start.py`, 100 lunges each at the pinned gate): the policy already asks the label's 1.63
over the first 0.3 s and lifts a foot at 0.24 s with the hips 9 cm on (drift at 1 s 9 cm, giant 16); holding the command
at 0 for 0.25 / 0.5 s fell more (0.34 -> 0.53 / 0.75) and a foot still lifted by 0.42 s (the policy's own foot targets);
forcing the label changed little. `$SUMO_RUN_LUNGE_LABEL=ramp` (`Run.lunge_label_ramp`) ramps the label at the accel
dial as the other types' do; A/B `lunge_label_run2` (`runs/ab_queue/`; the first try trained the old dial ranges and was cancelled), phase 1 10M run-only, judged on lunge success.

## The launch phase (gait.py, 2026-12-05; off by default)

The tachiai is why the body runs at all, so getting up to speed fast is the point. The run gate's launch
reached ~1.4 m/s^2 of the 3 asked, and not for want of strength: leg strain 0.3-0.6 of capacity, friction far
off, but the CoM led the feet by only 0.1-0.2 of its height and the feet landed ahead of it
(docs/experiments.md "What holds the launch back"). The gait asked for that: every part of it (stride, period,
lean) is set by how fast the body goes now, so at the start of a run it asks for an upright walk with the feet
out in front.

The launch share (`Gait.launch`, 0..1): while the walk command asks past +1 (full by +1.2), the asked speed
(from the command as the policy sends it, before `cmd_rate`) over the body's smoothed speed, divided by
`launch_gap` x sqrt(k); faded out as the body's speed goes from half `launch_until` x sqrt(k) to all of it. By
that share the gait blends in:

| param | what | A/B value |
|---|---|---|
| `launch_gap` | m/s of shortfall for a full launch; 0 turns it all off | 0.8 |
| `launch_until` | m/s of body speed where the launch has handed over to the jog | 1.8 |
| `cmd_rate_launch` | /s the gait's own command may rise at (2 otherwise: 0.5 s to reach +1) | 6 |
| `period_launch`, `swing_launch`, `lift_launch`, `crouch_launch` | the launch's own cadence and shape (LAUNCH_PARAMS) | period 0.5, crouch 0.08 |
| `foot_x_launch` | m both feet's spots move (- = back) | -0.12 |
| `land_launch` | m ahead of the CoM the swing foot is aimed (latched at touchdown); NaN off | off |
| `lean_launch`, `pitch_launch` | rad more forward trunk lean (upright helper), pelvis pitch | off |

Set through `$SUMO_GAIT_SET` (train.py records it in run_info "gait_set", live.py applies a run's). It touches
nothing below +1, so the walks are as they were; in training the variable reaches B's gait too.

Untrained (the policy of 2026-12-05 on the gate's ramps, `runs/probe/open/launch_probe.py`, 28 standing and
32 shikiri starts, `runs/probe/launch/<tag>/`): from standing, the feet back plus the launch's cadence and
crouch reached 1.85 m/s at 1.2 s against 1.58 with falls about the same (0.29 vs 0.25); every variant fell more
from shikiri (0.78-0.97 vs 0.66), cadence alone included, which is the old policy's foot offsets fighting a
new gait. The lean (0.35-0.5 rad) fell more everywhere and, before `launch_until`, carried on into the cruise
as the old dive. Aiming the swing foot under the CoM (`land_launch`) did no better than the fixed set-back. So
the A/B (`runs/probe/open/launch_ab_run.ps1`, arms abL0 / abL1) trains with the feet back, cadence and crouch.
Trained 5M (2026-12-05) it lost: the gate's ramp hold 0.743 x the top against 0.738 without, below the 0.04 asked;
standing starts faster from 1.2 s (1.84 vs 1.61 m/s) but not in the first second, shikiri starts falling 0.78 vs
0.44 (docs/experiments.md "Fifth A/B"). Left in, off by default (`launch_gap` 0).

## The acceleration lean

Built 2026-12-05 after the launch phase lost (gait.py `accel_lean`, `accel_pitch`, `accel_feet`; off by default). A body
speeding up at a leans with its CoM ahead of its feet by height x a / g. The gait reads the asked acceleration off the
command: the smoothed rate of the asked speed (`accel_tau` 0.15 s), no more than closes the gap to the body's speed in
`accel_gap_tau` (0.4 s), capped at `accel_max` (4 m/s^2); `accel_rate=0` takes the gap's alone. Of the lean angle
atan(a / g), `accel_lean` x it goes on the trunk (the upright helper), `accel_pitch` x it on the pelvis; `accel_feet` x
height x a / g sets both feet back. It ends as the ask stops rising (0.83 s into the gate's ramp) or the body catches up.

Untrained, on the gate's ramps (60 per variant, the same seeds, the policy of 20:27; `runs/probe/open/accel_probe.sh`):

| variant | stand fell | v@0.5 | v@0.85 | v@1.2 | shikiri fell |
|---|---|---|---|---|---|
| off | 0.18 | 0.60 | 1.07 | 1.54 | 0.44 |
| trunk 1 | 0.32 | 0.59 | 1.10 | 1.50 | 0.59 |
| feet 1 | 0.71 | 0.59 | 1.22 | 1.86 | 0.75 |
| trunk, pelvis, feet 1 | 0.89 | 0.59 | 1.04 | 1.82 | 0.88 |
| all 0.5 | 0.54 | 0.67 | 0.99 | 1.76 | 0.66 |
| all 1, by the gap (`accel_rate=0`, `accel_until=1.8`) | 1.00 | 0.59 | 1.09 | 1.89 | 0.97 |

The feet set back give the speed (from 0.85 s), and the lean then carries on into a dive (42 deg of trunk by 1.2 s).
Nothing moves the first half second: the asked acceleration only builds from ~0.3 s, once the command leaves its dead
zone and the smoothing catches up, while the body's lead is already 0.10 m at 0.1 s (~1 m/s^2). Every variant fell far
more than the launch phase did untrained (0.29 against 0.25), and that one still lost trained, so this went no further
than the probe. A lean the gait imposes is one the policy's own footsteps, tuned without it, fight.

## The lunge (a `run` episode type)

Built 2026-11-23 as `stages.Run`'s "lunge" type (20% of episodes; its docstring has the
details), as planned below, with these choices:

- The launch pay is paid each step and a fall pays it all back (`Run.close_shaping`), each
  step's pay grown by 1 / gamma for every step since, so seen from the start a lunge that
  falls is worth exactly no launch pay. Denser than paying at the end, same incentive.
- Speed is the hips' (subtree) forward speed over v_run x sqrt(k), clipped to [-0.5, 1.5].
  The run's tracking still pays as well (asked at the speed dial's top from step 0, so
  it too pays for every bit faster); it is logged "lunge_track", so the gate's `track` is
  the other types'.
- Success (`task_ok`): up at the 2.5 s end and `lunge_dist` x k m covered by 0.5 s (dial
  `lunge`, 0.1 -> 0.6). Metrics: `lunge_d05` (and `_k`), `lunge_peak1` (and `_fr`, of the
  Froude speed), `lunge_t1m`, `lunge_pay`.
- After the launch: half keep running, half ease to a stop.
- The gait's ramp: `lunge_set` starts the generator's sprint at 1. Off: the run policy at
  5M steps fell a little sooner with it (1.3 s against 1.5 s on average, at the top speed)
  and peaked slower by 1 s (~1.0 against ~1.4 m/s at half the top). The policy's own
  footsteps launch, for now.
- Where it starts: the run policy at 5M covered 0.05-0.1 m by 0.5 s and fell within 2 s
  (it falls from the plain shikiri start too).

**Reworked 2026-11-25: a race to a finish line on a ring.** The lunge was asked to stop
on a clock (1.5 s, half the episodes), wherever it was, on a floor with no ring. A first
rework (commit 1d8217b) braked for the far bales along a 4 m/s^2 curve; it was dropped the same
day: getting up to speed is the point, and slowing down (catching yourself, a henka) belongs
to the tachiai rung, where the opponent stops you. Now (the docstring has the details):

- **Start**: the flat floor's drawn ring is real for lunges. The hips start `lunge_back`
  0.45-1.9 m behind the centre (fists at the shikiri-sen .. heels at the own bales), facing
  across: 2.2-3.7 m to the finish line, `lunge_margin` 0.35 m inside the far bales (so no foot
  need touch outside: lunges never teach that stepping out is fine). Touching outside before
  the line is out (`ring_out_loses`, off past it). The observation already carried the ring
  (centre, distance to the edge), even on the flat floor.
- **Command**: the top throughout; no stop.
- **Pay, minimum time**: per-step speed pay summed over a fixed distance is about the same
  whatever the speed (~distance / (v_top dt): 28-36 for 2.3-3 m), and the run's per-step pay
  (tracking, gait, guide, alive) would make a slower lunge worth more, so in lunges only the
  launch pay is paid (until the line, a guide) plus `lunge_bonus` 30 once the body has stayed up
  `lunge_tail` 0.3 s past the line; the episode then ends (terminated). Discounting (gamma 0.99
  at 50 Hz) makes a sooner finish worth more: ~15 per s of bonus. The posture costs still
  apply (the head cost is the big one, ~15 per s running, itself a time cost). A fall or out
  before the bonus pays all the launch pay back.
- **Success**: finished, and the 0.5 s distance as before (`episode_success` counts the
  terminated finish via info "lunge_finished"). Metrics: `lunge_cross_t`, `lunge_cross_v`
  (`_fr`), `lunge_avg_v`, `lunge_peak` (`_fr`), `lunge_run`, `lunge_left`.
- **Why it won't spill into other rungs**: the context is unique: the shikiri crouch with the
  top speed asked from step 0. No walk, crouch-walk or goto rung asks for anything near it, and
  rehearsal keeps them practised. Inside the run rung the ramp and running types ask the top
  too but ramp up or start mid-run; if they turn reckless, a stronger signal (asking lunges past
  the top, or a "charge" strategy code) is the next step.
- First look (the 2026-11-25 run policy, trained on the old lunge, speed dial 0.6, 8 seeds):
  3 finished (crossing at 2.3-2.7 s, 1.6-1.8 m/s, averaging 1.0-1.3 m/s), 4 fell, 1 went out
  sideways; none a success (0.14-0.17 m by 0.5 s against the dial's 0.6).

Getting off the mark as fast as possible: mostly training for the tachiai, and the
launch a run from a standstill then uses.

- **Start**: the shikiri crouch, command at full forward and full sprint from step 0;
  the hands may stay down by the usual `release_time` rule.
- **Length**: a 1.5 s launch window, then ~1 s more asked to keep running or to stop:
  2.5 s in all.
- **Reward**: the centre of mass's forward speed, divided by the body's Froude speed so
  every body earns alike. Not the run's tracking: a ramped command never pays for
  going faster than asked, and here faster is the point.
- **The dive**: the fastest way to cover a second is to fall forward. An episode
  succeeds only if the wrestler is still up at its end, and the launch window's pay is
  granted only then (paid at the end, or a terminal cost that cancels it), or PPO
  learns the dive from the early pay before the fall costs anything.
- **Exempt from shikiri_rise's leap and airborne costs** (`rise_speed_ok`,
  `airborne`): a real launch bounds. harder_perturbed's shikiri starts keep them; the
  command tells the two apart (shikiri + "stand at this height" there, shikiri + full
  sprint here).
- **Metrics**: distance by 0.5 s (about when contact comes at a bout's spacing,
  `Drills.shikiri_dist` 1.6-2.0 m), peak speed by 1 s, time to 1 m.
- **Difficulty**: the 0.5 s distance a success needs, then a longer stay-up window.
  No shoves.
- **The gait's ramp**: `sprint_rate` (0.8/s, 1.25 s to full) is far too slow for two
  or three footsteps of launch. Either the lunge runs a much faster ramp, or the
  generator only keeps the rhythm and the policy's own foot targets launch.

**A real launch to aim at (2026-12-14)**: a side-on clip of a wrestler's launch from the crouch, fitted from video
(docs/ceremonies.md "The launch, and the encode's gait"; `data/choreo_mocap/launch_mocap.json`, with its path):
0.46 m by 0.5 s after the launch and 1.5 m by 1 s, 2.5 m/s peak in the first second, against the gate's ~0.2 m and
~1.3 m/s. Candidate uses: start states from its moments (as `run_starts`), a fading reference.

## The tachiai drill (later)

An episode type in the drills (beside `pull_still`), on the drill dummy at a bout's
spacing: A in shikiri, B standing at first, later in shikiri too.

- **Reward**: what A does to B in the ~0.3 s after contact: B's change of momentum, or
  the peak contact force from A's body and arms (`sumo/measure.py` already records
  impacts and pushes); then forward drive for ~1 s.
- **Staying up**: A must stay up ~1.5 s after contact or nothing pays, or it learns
  the flying tackle (a big hit, then a fall).
- **The head**: a real tachiai is often head first, and head jolts are measured.
  Neither pay nor cost them at first; add a cost only if it turns into headbutting.
- **Difficulty**: B's strength and how hard it braces; later B charges too (the
  mutual tachiai, a step toward sumo).
- **Slots**: a good tachiai is how push and belt open. Once both work alone, a drill
  episode can chain them (tachiai, then the slot).

## Order of work

1. Gait: tune the run regime toward a grounded jog (swing share under 0.5, short
   quick footsteps, straighter stance legs, pelvis pitched forward) until every grid
   body holds ~2 m/s; then pick `v_run` for the speed the policy is told it asks for.
   (Tried, with the mocap guide too: no scripted run stays up. Proposed instead: the run
   guide as a fading reference reward, like the walk's foot guide, DeepMimic-style, with
   the generator giving only the clock, and the policy the balance.)
2. The sprint action (`A_SPRINT`, mirror map: maps to itself), `load_init` padding,
   the intent label for it; check every trained rung's gate is unchanged with it in.
3. `C_VEL`: the compressed encoding and frozen statistics; check walking rungs' gates
   unchanged.
4. Stage `Run` with its four episode types, dials and gate; probe its first chunk
   (fast checkups) before a full climb.
5. The tachiai drill, after the run rung passes.

## Sources

- Siekmann et al. 2021, periodic reward composition: walking, running and hopping from
  one reward by the swing share (the gait clock's terms here).
- Li et al. 2024, versatile bipedal locomotion on Cassie (400 m run, a standing long
  jump): dual-history inputs, running from a single policy.
- Margolis et al. 2022, rapid locomotion: grid-adaptive command curriculum (3.9 m/s
  Mini Cheetah).
- Fu et al. 2021: gaits and their switching emerge from minimising energy.
- Peng et al. 2018 / 2021 (DeepMimic reference-state starts, AMP style priors): a
  mocap run as a fading foot guide or style prior, if the policy's run looks wrong.
- Raibert's hoppers: footstep placement against the velocity error (`place_gain`).

**Leg muscles for running (2026-11-24).** The legs couldn't swing a run much past 2.3 m/s on any body
(nor could a 75 kg man on the same model): the joint-level Hill curve left 3-60 N m of the hip at running
joint speeds. Adopted: the sagittal leg joints' vmax x10 (an effective in-running curve, from running's
measured hip power), the measured flexion and plantarflexion peaks, and the feet's orientation slew
opening by the jog share. Swing ceiling now ~3.5 m/s. docs/experiments.md "How fast can the legs swing?";
`scripts/swing_check.py`.
