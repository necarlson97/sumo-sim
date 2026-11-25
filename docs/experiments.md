# Experiments tried and dropped

Ideas that were built, measured and rejected, so they aren't tried again blind.

## March-in-place gait (2026-11-15/16): the walker won

**Idea.** Replace the directional subconscious walk (`sumo/gait.py`: forward/back/
strafe velocities, `*_fwd`/`*_back` parameter sets, turn rate) with a march in
place driven by one *step effort* in [0, 1] (0 = stand, 1 = full stepping). The
gait took everything else from the body: stride, place and stance followed the
pelvis velocity low-passed with a time constant `v_tau`, not a commanded one, and
there was no turning. The hope was that a much simpler subconscious gait would make
the policy learn faster.

**Build.** A temporary `SUMO_GAIT=march` switch on a `march-gait` branch: the walk
command's size became the step effort (direction ignored), with its own parameter
file. It was tuned with `tune_gait.py` (a Latin-hypercube screen, then CMA-ES with
BIPOP restarts) for survival only, not for standing still. The search covered
28 parameters, every eval body and hip heights 1 / 0.9 / 0.8, over walk lab runs
at efforts 1, .5, .2 and 0, an effort ramp, and shoves of 0.15–0.3 body weight.
Bounds kept it human: period 0.63–1.2 s, lift ≥ 8 cm. The tuned set survived
234 of 243 runs (the seed set: 187). It ended with a 0.86 s period and 16 cm lift
(at the upper bound). Clearance scaled with effort: 11 / 6 / 3 cm at 1 / .5 / .2.
It drifted about 1 m per 5 s standing (0.1–0.7 m crouched), and `v_tau` came out
at 2.3 s.

**Test.** Both arms started from the same policy, with the walk outputs tied
into the step effort. Each trained 10M steps with the ladder's own flags for the
stage and got the ladder's gate eval (every dial at its top, 20 episodes per eval
body) every 2.5M. Cells are gate score / success / track:

| walk_perturbed (from its passed best.zip) | 0M | 2.5M | 5M | 7.5M | 10M |
|---|---|---|---|---|---|
| march s0 | 1.00/0.69/0.63 | 0.75/0.61/0.67 | 1.08/0.82/0.69 | 1.00/0.70/0.65 | 0.92/0.66/0.68 |
| march s1 | 1.00/0.69/0.63 | 1.08/0.79/0.68 | 1.08/0.72/0.70 | 1.00/0.65/0.68 | 1.00/0.74/0.70 |
| walk s0 | 1.08/0.83/0.70 | 0.92/0.68/0.71 | 1.00/0.68/0.72 | 0.92/0.68/0.73 | 0.92/0.64/0.68 |
| walk s1 | 1.08/0.83/0.70 | 0.75/0.69/0.74 | 0.92/0.70/0.72 | 0.58/0.61/0.73 | 0.92/0.68/0.70 |

| crouch_walk (from a mid-rung latest.zip, difficulty 0.78) | 0M | 2.5M | 5M | 7.5M | 10M |
|---|---|---|---|---|---|
| march | 0.92/0.58/0.49 | 0.75/0.58/0.57 | 1.08/0.69/0.58 | 0.83/0.62/0.57 | 0.50/0.48/0.58 |
| walk | 1.08/0.72/0.55 | 0.83/0.61/0.59 | 1.00/0.70/0.62 | 0.58/0.52/0.60 | 0.83/0.62/0.59 |

**Result.** On walk_perturbed it was a tie, within noise; that rung had already
plateaued, so it couldn't show learning speed. On crouch_walk, a rung still being
learned, the walker led:
- Its training difficulty reached the top (0.98) by 2.8M steps. The marcher was
  at 0.92 then and reached 1.0 only at about 7M.
- It tracked slightly better at every checkpoint after the start.
- Training speed was the same for both gaits (about 1,090 steps/s side by side),
  so the simpler gait doesn't train faster in wall-clock time either.

Verdict: no gain from the marcher, so the directional walker stays. The code
(march mode, tuned parameters, tuning space, the `march_ab.py` driver) is kept
only on the remote branch `march-gait` (commit 33ea735).

**Caveat.** crouch_walk had one effective run per arm. The seed 1 arms came out
bit-identical to seed 0 because `scripts/train.py` `load_init` drops `seed` when
it loads a checkpoint, and SB3 then re-seeds from the seed saved in it. So
`--seed` is ignored on any resumed run, ladder chunks included.

## Step effort apart from the walk command (2026-11-22): rhythm dropped, step adopted

*Renamed since (docs/glossary.md "Marching"): the step effort is now the **march**
(`A_STEP` -> `A_MARCH`), `step_apart` is `march_apart`, the gait's gate is how far it is
**engaged** (`lift_gate` -> `lift_full`). The text below keeps the names of the time.*

**Why.** In every drill the policy held a small *backward* walk command, never a
forward one, just to keep the gait stepping (catch steps). It walked wherever its lean
took it, so the command's sign meant nothing. Measured on unhelped hiki and oshi, the
command's sign agreed with the pelvis' motion on 21-23% of the steps where both moved.
That left a help or reward through the command with no lever.

**Build.** `SUMO_STEP` (wrestler.py `STEP_MODE`, action 36 `A_STEP`, gait.py's optional
5th input): a step effort that opens the gait's gate by itself, so the gate is
max(|cmd| / lift_gate, effort).
- **step** (`SUMO_STEP=1`): the walk command still sets direction and speed.
- **rhythm** (`SUMO_STEP=rhythm`, env.py `_rhythm`): the command is carried out as 0
  and its size becomes step effort, so the gait steps in place, aiming at standing.
  Unlike the march above, its placement aims at 0 m/s, not at the body's own velocity.
- Older policies widen with the new output at 0, so they behave the same until they
  learn to use it.

**Test.** `scripts/step_ab.py` (removed with the switch; in commit b88234a): three arms from the same drills_simple latest.zip, 5M
steps each with the ladder's flags. Then `probe.py --unassisted`, 128 paired seeds
(5000-) per drill, wins (A fell):

| arm | hiki | oshi | hiki cmd back / step effort |
|---|---|---|---|
| walk (today's gait) | 14 (18) | 88 (19) | 99.5% of steps / - |
| step | 16 (11) | 87 (14) | 23% / 0.09 |
| rhythm | 8 (32) | 86 (17) | - / 0.02 |

- **Win rates.** step vs walk: hiki +10/-8 seeds (p 0.82), oshi +15/-16 (p 1.0).
  rhythm vs walk: hiki +4/-10 (p 0.18), oshi +17/-19.
- **Rhythm falls.** Rhythm fell in hiki nearly twice as often as walk. Its small gate
  eval dropped from 0.52 to 0.38 success between 2.5M and 5M.
- **The gate eval misled.** The 50-episode gate eval had step ahead at 0.8 vs 0.6;
  that was noise.

**Verdict.**
- **Rhythm is dropped.** As with the march, taking direction out of the gait costs
  balance.
- **Step ties on wins and falls less.** It moved its stepping onto the effort and let
  the command shrink, but the command still doesn't follow the motion (agrees 24%).
  Its value would be letting a help or a light command-agrees-with-motion term steer
  the command without switching off the stepping. That is untested.
- **Adopted 2026-11-22.** The step effort is now always on (`A_STEP`, 37 actions), and
  the `SUMO_STEP` switch and rhythm are gone. Older policies widen as above.

## Stepping by step effort alone: the step_apart migration (2026-11-22/23): parked

**Why.** After the step effort was adopted the ladder policy still didn't use it (mean
0.002 in the drills after 5M steps; the step A/B's own arm had got to 0.09, but the ladder
resumed from the policy before it). The gate was max(|cmd| / lift_gate, effort): a "back"
command of ~-0.15 already held it at ~0.6, so step effort under that changed nothing, and
the 0.1 dead zone hid small tries too. There was no reason to switch and next to no
gradient to find one.

**Build.** `Gait.step_apart` (per wrestler, 0..1): the command's share of the gate is
(1 - step_apart) x |cmd| / lift_gate, and the stride and turn per footstep shrink with the
gate by that share. At 1 the command only sets direction and speed, and with no step
effort the gait adds nothing. It belongs to the policy: train.py pickles it with the
VecNormalize stats (`step_apart`: a "step_apart" dial's top, else `--step-apart`, else the
init's), `FrozenPolicy.step_apart` reads it, `SumoEnv.drive(i, policy, obs)` and the stages'
B policies (`Stage.drive_b`) put it on the wrestler they drive. Policies from before have
none: 0, the old gait, so B's dummies, the walk lab and old policies are unchanged.
`train.py --anchor-free gait` leaves the walk command and step effort out of the anchor.

**The run.** `scripts/step_apart.py`, a one-off, not a ladder rung (a ladder climbed from
scratch would train on step_apart 1 from the first walking rung and need no fade):
walk_perturbed with a "step_apart" dial 0 -> 1 on the difficulty (with push and body),
rehearsing walk_perturbed's list plus every rung above it to drills_simple (that one at its
own difficulty) on 40% of the workers, anchored except the gait. Done when the
difficulty has reached 1, walk_perturbed's gate passes and no rung from stand to
drills_simple is forgotten against the start (ladder.lost_to). Checks per chunk in
`runs/step_apart/checks.jsonl`.

**Found while building it.** The gait isn't what walks this policy. With step_apart 1 and
no step effort (gate 0, no lift), the 17:45 drills_simple policy still walked forward at
0.68 m/s on walk_forward, on its own foot-target actions and lean; with the gait fully on
and the command at -0.5 (back), it still walked forward at 0.73. The gait adds lift, sway
and placed catch steps on top of a walk the policy makes itself, so the command never
steered it, and taking stepping off the command won't by itself make the policy walk where
the command says.

Then paired replays (`runs/gait_off/`, same policy and seeds, gait as it runs vs fully off:
step_apart 1 and step effort 0, so no lift, sway, catch steps or helper torques; 6 seeds
each, so rough): walk_forward 6/6 vs 5/6, walk_backward 6/6 vs 3/6 (3 falls), strafe 6/6
vs 4/6 (2 falls), stand_perturbed 1/6 vs 1/6, drills hiki 0/6 vs 0/6, oshi 5/6 vs 5/6. The
policy walks forward and fights on its own legs; the gait carries backward and sideways
balance.

**Runs v1-v6** (runs/step_apart_v1..v6, a NOTE each in runs/ladder.log):
- v1: step effort never learned (the max() gate hid it; the policy saturated the command
  back instead). v2: gate blended, the march head seeded from the old gate (ridge, R^2 0.93).
- v2-v4: an honesty reward was too weak (0.015 a step), then labels from the body's motion
  followed the sway (v3) and a shove's drift (v4, which also zeroes the catch-step error).
- v5: **intent labels**, the command asking the gait for the stage's requested velocity
  (`Stage.intent_velocity`, `train.py --intent-label`). v6: plus command-led episodes (the
  request hidden, handed over as the walk command) and an **authority** check in the gate
  (on `stand`, the share of a pinned walk command's velocity the body achieves; need 0.5).
- v6 at 5M: nothing forgotten (walk_forward 0.74 -> 0.90, goto_opponent 0.42 -> 0.53),
  march 0.60 agreeing with stepping 97%, but **authority 0.0** (start 0.044). On `stand` it
  doesn't march; with march pinned on it marches in place, its foot targets holding position.

**Verdict.** Parked 2026-11-23. The walk command can't be made an instruction by RL on top of
a gait this weak: the policy's own foot targets walk it. Meanwhile the hiki work (below) found
the instruction channel already exists: the stage's command *inputs* (C_VEL, C_FACE), which
the policy follows strongly when shown. The walk command outputs stay (they aim the catch
steps; taking direction out of the gait cost balance every time). If a later drill needs the
command itself obeyed, the fix is mechanical (march plus a command carrying a stride whatever
the foot targets say), not more training. The plumbing (`march_apart`, intent labels,
command_led, authority) is kept, off by default.

## Imitating hiki's legs, and an oracle in place of training (2026-11-22): legs aren't the lever, arms are

**Why.** Unhelped hiki (drills_simple, B walking in) keeps walking in and pushing B over:
on contact it closes on B at ~0.37 m/s with its walk command held slightly back (-0.15),
step effort ~0. The help's legs (the give-ground / strafe hint) were never imitated, only
its arms.

**A/B (stopped).** `scripts/imitate_walk_ab.py`: from drills_simple latest.zip (17:45), base
vs `Drills.imitate_walk` (the walk command imitated toward `Gait.command_for` the hint,
~-0.47 while giving ground; `walk_target` "hint"), ladder flags. Stopped at ~3M steps an arm
(snapshots runs/imitate_walk_ab/snap_*): the walk arm closed on B slower (0.24 vs 0.37 m/s)
but won no more, unassisted hiki on 128 paired seeds (5000-): base 17, walk 13 (+7/-11, p 0.48).

**Oracle.** `Drills.oracle` (probe only, `--stage-set oracle=walk|arms|both`): in unhelped
`label_types` episodes the labels are carried out as if imitation were perfect; nothing
else of the help (no hint input, grip limits, turn or hips). Same policy (17:45), unassisted
hiki, seeds 5000-5127, wins (A fell), top finishes:

| oracle | wins | A fell | vs none |
|---|---|---|---|
| none | 12 (15) | | oshitaoshi 35, oshidashi 15, tsukidashi 14 |
| walk | 15 (21) | +7/-4, p 0.55 | oshitaoshi 34 |
| arms | 27 (39) | +18/-3, p 0.001 | hikiotoshi 20 |
| both | 15 (62) | +10/-7, p 0.63 | oshitaoshi 32 |

**Verdict.**
- **The walk command isn't the lever.** Carried out perfectly it changes nothing; A still
  pushes B over (the lean and arms do the pushing, not the command). `imitate_walk` stays off.
- **The arms are.** The arm labels carried out exactly more than double the wins, so the
  imitation that "matches within 0.3-0.4 noise stds" still misses what matters in them.
- **Walking back while pulling drops A** (62 falls with both). The help wins 29/48 with more
  than these two: the hips asked to 0.85 (`pull_height`), the turn, grips on chest / arms only,
  and the hint in the inputs. Which of those carry the win is untested.

**A harder-to-push B (same day).** Does a B that A can't push back leave hiki as the only
way to win? `strength` may now go past 1 in probes (B's muscles over their full; the
ladder's dial stops at 1). Same policy and seeds, unassisted hiki:

| B strength | policy: wins / A fell / pushes | arms oracle: wins / A fell / pushes |
|---|---|---|
| 1.0 | 12 / 15 / 89 | 27 / 39 / 49 |
| 1.5 | 7 / 36 / 72 | 5 / 83 / 29 |
| 2.5 | 3 / 47 / 68 | 2 / 84 / 32 |

(pushes: oshitaoshi, oshidashi, tsukidashi, tsukitaoshi, yorikiri, yoritaoshi, kimedashi.)
Policy 2.5 vs 1.0: +3/-12, p 0.035; arms 1.5 vs 1.0: +2/-24, p < 0.001.
- **No.** A stronger B bears A down: falls triple, and the arms oracle's hiki gain is gone.
- **B stays pushable.** At 2.5x muscles A still pushes it over in half the episodes, so what
  makes this B pushable is how it walks in (balance, posture), not its strength.

**The help's other pieces (same day).** `Drills.oracle` now takes a list (`+`-joined):
walk, arms, hips (the policy's own A_HEIGHT offset on `pull_height` 0.85), turn (toward the
pull's facing at `oracle_turn_k` 2/s, while strafing), grips (chest and upper arms only), cues
(the hints shown in the inputs, the actions left alone). Same policy and seeds:

| oracle | wins | A fell | pushes | vs arms |
|---|---|---|---|---|
| none | 12 | 15 | 89 | |
| hips | 15 | 18 | 82 | |
| arms | 27 | 39 | 49 | |
| arms+hips | 26 | 43 | 49 | +12/-13 |
| arms+turn | 23 | 43 | 54 | +6/-10 |
| arms+grips | 22 | 47 | 45 | +7/-12 |
| arms+hips+turn+grips | 28 | 38 | 44 | +15/-14 |
| all five | 25 | 38 | 46 | +15/-17 |

- **Only the arms matter** of the pieces carried out as actions: every mix sits at ~20% wins
  and ~40 falls. Hips, turn, grip limits and the walk command each add nothing.

**The hints in the inputs (same day): the policy already knows the hiki.** Same seeds:

| | wins (at) | A fell | pushes | vs none |
|---|---|---|---|---|
| none | 12 (8.8 s) | 15 | 89 | |
| the real help (`--helped on`) | 80 (3.9 s) | 28 | 13 | +70/-2 |
| cues: hints in the inputs only, every action the policy's own | 71 (4.3 s) | 24 | 18 | +61/-2 |
| arms+grips+hips+cues | 84 (4.0 s) | 28 | 9 | +73/-1 |

cues vs the real help: +16/-25, p 0.21.
- **The help's wins are the hints.** Told through C_VEL / C_FACE to give ground and turn as B
  comes on, the policy pulls B down by itself, in ~4 s: before the pushes would have ended
  it (4.5-6 s). Without them it walks in and pushes. Arms carried out perfectly add little
  once the cues are there (84 vs 71).
- **So what training has to teach is to act unprompted as it does when prompted.** The arm
  imitation and the walk command imitation each copied one slice of that; the response to
  the hint is the whole body's (no single action carried out reproduces it).

## Self-distilling hiki from its own cues (2026-11-22/23): adopted

**Build.** `Drills.help_mode = "cues"`: helped hiki shows only the help's cues in the inputs
(`_apply_cues`: walk hint, the pull's facing) and carries out the policy's own actions; each
step with a cue leaves a self-distillation row (`_cue_row`): helped steps, the student sees
the unprompted inputs; unhelped hiki steps (DAgger, `label_weight`), the teacher sees the cued
ones. The target (symmetric_ppo `set_imitate(teacher=...)`) is a frozen copy of the chunk's
starting policy (train.py loads `--init`) on the cued view, all 37 actions, under the usual
`IMITATE_STEP` trust region. PPO's helped hiki is on-policy now (nothing overridden).

**Test.** `scripts/imitate_walk_ab.py --arm cues`, the ladder's flags from the 17:45 policy,
one 2.5M chunk; `probe.py --unassisted`, seeds 5000-5127:

| | hiki wins (A fell, pushes, time) | oshi wins (A fell) |
|---|---|---|
| start (17:45) | 12 (15, 89, 8) | 93 (17) |
| base arm, ~3M | 17 (25, 73, 10) | 80 (29) |
| cues arm, 2.5M | **27** (14, 56, 22) | 82 (16) |

hiki cues vs start +17/-2 (p 0.001), vs base +15/-5 (p 0.041). oshi cues vs base +16/-14
(p 0.86); both lost ~10 points against the start (base p 0.035), so training drift, not the cues.
Gait check (16 hiki): on contact A closes on B at 0.08 m/s (start 0.37, base 0.37).
- **It works, and fast.** In 2.5M steps it got as far as perfect arms did (27), without the
  extra falls; the cues oracle (71) is the ceiling it is heading for.
- More time-ups (22): A stops pushing in and holds before it has a pull for every start.

**Adopted 2026-11-23.** `help_mode = "cues"` is the class default (every hiki-slot type, so
drills_advanced's hiki_still too, untested there); the ladder's runs/_live/median_drills_simple
was seeded with this arm's 2.5M policy (the 17:45 files kept as `*_before_cues`). Each chunk's
starting policy is the frozen teacher, so the teacher refreshes every 5M. Other slots keep the
full help: oshi's and henka's are already only hints in the inputs, and yotsu / tsuppari / tsuri
have no cues oracle yet (worth one before drills_advanced). Note `probe.py --helped on` on hiki
now means the cues, not the scripted help.

## Is the body too weak to run? (2026-11-23): no, the sprint's learning is

(Revised by "How fast can the legs swing?" (2026-11-24) below: asked for running speeds, the muscles' speed side does bind.)

**Question.** The run rung (docs/running.md) wasn't running, and the scripted run fell on every
body. An offensive lineman of ~140-160 kg sprints ~7 m/s, so if our 160 kg bodies can't, is that
the muscle model's fault? If so, change the body before training more.

**The leg muscles as built** (`sumo/config.py` `LEG`, peak isometric torques for a 75 kg man, x
`strength_scale` 1.5 at 130 kg / 1.80 m, x (mass ratio x height ratio)^0.85 per body; Hill
curve `HILL_K` 0.45, so a joint shortening at half its vmax keeps ~24% of its torque). For the
160 kg / 184 cm median (scale ~1.82):

| | peak | per kg | vmax |
|---|---|---|---|
| hip extension | 456 N m | 2.9 | 12 rad/s |
| knee extension | 474 N m | 3.0 | 14 rad/s |
| ankle plantarflexion | 310 N m | 1.9 | 10 rad/s |

The suspicion was the ankle (human running asks roughly 2.5-3.5 N m/kg of it) and the vmax values
(sprinting swings hips ~12-15 rad/s, knees and ankles ~15-20); hip and knee looked human. Those
human figures are from memory of the literature, not checked against a source.

**Tools** (left in the code, env vars only, off by default):
- `SUMO_MUSCLE_TEST="plantar=K,extend=K,vmax=K,all=K"` (`sumo/muscles.py` `_muscle_test`):
  scales plantarflexion's peak, hip and knee extension's peaks, the leg's sagittal vmax (hip_flex,
  knee, ankle_flex), or every peak. Capacity only: the joint PD's stiffness (`Wrestler.kp_full`,
  from the spec's peaks) is unchanged, so a trained policy acts the same until a limit binds.
  Inherited by spawned workers, so it works with walk_lab, probe.py and train.py.
- `SUMO_MUSCLE_SAT=path.json` (`_sat_count`, called from `Wrestler.compute_torque`): per joint
  name (both sides summed, so divide by 2 for a per-leg share) and direction, the physics steps
  where the drive was over 0.9 and the PD's torque asked past the drive-scaled capacity, and
  those also shortening past half vmax. Written at process exit.

**1. The scripted run** (`walk_lab.py --eval --run`, 9 grid bodies x 7 run commands, no policy):

| muscles | result |
|---|---|
| as built | 63/63 fall, 1.0-1.4 s |
| plantar x1.5, vmax x1.5 | 63/63 fall, 0.8-1.3 s |
| all x3, vmax x3 | 63/63 fall, 0.9-2.0 s |
| as built, `run_guide=0` | 63/63 fall, 1.0-1.7 s |
| all x3, vmax x3, `run_guide=0` | 63/63 fall, 1.4-4.0 s |

Traced on 184 cm / 160 kg: as built the hips sink from the start (height 1.0 -> 0.84 by 0.6 s,
fallen at 1.0 s, at 1.15 m/s); at x3 the height holds 0.9-1.0 but it still falls, sometimes
moving backward at 1-2 m/s. Strength causes the sink, not the fall: open-loop footsteps can't
balance a run on any body (as the mocap guide's tests already said). So the scripted run can't
judge the body. Side note: "run" and "jog" fall identically, because the run's shape is fully in
from sprint 0.25 (`run_shape_full`) and strides are sized from the body's own speed plus
`run_lead`, so the asked speed hardly matters in the first second.

**2. The trained run policy on stronger bodies** (`runs/snap_run_v2_10m`, `probe.py --median`,
24 seeds a type, same seeds per row group; none of these stayed up unless shown):

| | falls at (mean) | distance at 1 s | peak speed mean (max) |
|---|---|---|---|
| stand, as built | 3.03 s | 0.41 m | 2.39 (2.93) m/s |
| stand, plantar x1.5 vmax x1.5 | 3.31 s | 0.42 m | 2.47 (3.15) |
| stand, all x3 vmax x3 | 2.12 s | 0.57 m | 2.43 (3.07) |
| lunge, as built | 1.42 s | 0.93 m | 2.04 (2.61) |
| lunge, plantar x1.5 vmax x1.5 | 1.57 s (1 up) | 0.80 m | 1.84 (2.85) |
| lunge, all x3 vmax x3 | 1.34 s | 0.80 m | 1.69 (2.52) |
| shikiri, as built | 2.10 s | 0.82 m | 2.10 (2.71) |
| shikiri, plantar x1.5 vmax x1.5 | 2.17 s | 0.79 m | 1.96 (3.09) |
| shikiri, all x3 vmax x3 | 1.72 s | 0.56 m | 1.74 (2.66) |

A policy trained on one body doesn't use a stronger one (x3 is worse, presumably because the same
PD targets now throw the body harder).
Expected; it only rules out "the policy is already pressing against the limits and would go
faster with them lifted".

**3. Where the limits bind** (same policy and seeds, `SUMO_MUSCLE_SAT`, per leg, share of steps at
full drive with the muscle at its capacity; includes the falls themselves, so an upper bound):

| | hip ext | knee ext | ankle plantar | at a limit and past half vmax (per joint, both legs, both directions) |
|---|---|---|---|---|
| stand, as built | 18% | 12% | 7% | 2-4% |
| stand, plantar x1.5 vmax x1.5 | 17% | 11% | 4% | 0-1% |
| lunge, as built | 23% | 19% | 13% | 3-7% |
| lunge, plantar x1.5 vmax x1.5 | 19% | 17% | 8% | 1-2% |
| walking start, as built | 14% | 10% | 6% | 2-3% |

So vmax is not the limit (it binds on a few percent of steps), and the ankle only partly. Hip and
knee extension run out most, per kg in the human range but used to the full. Flexion sides bind
too (per leg: hip flexion ~10-13%, knee flexion ~6-9%, dorsiflexion ~15-21% with its 45 N m peak), mostly
the balance corrections of a body that is falling.

**4. A/B: training on stronger legs** (`runs/ab_body_base`, `runs/ab_body_strong`, launcher
`runs/ab_body/run_arm.ps1`): both arms continue the run rung from the same policy (live
median_run at its 21:03 stop, ~12M steps on the rung), the ladder's exact flags, seed 7, 12 envs;
strong = `extend=1.3,plantar=1.5` (on the median, scale ~1.82: hip extension 456 -> 593 N m,
knee extension 474 -> 616, plantarflexion 310 -> 465). Stopped at ~3.5M steps each (no difference worth the rest;
snapshots `runs/ab_body/snap_base`, `snap_strong`). Training-log success stayed 0-4% per type on
both. Probe, 32 seeds a type, median body (`runs/probe/ab_body`):

| | up | falls at | distance at 1 s | distance at 2 s (of those up) | peak speed mean (max) |
|---|---|---|---|---|---|
| stand, base | 0 | 3.44 s | 0.44 m | 1.63 (30) | 2.53 (3.17) |
| stand, strong | 1 | 3.62 s | 0.44 m | 1.49 (27) | 2.50 (3.14) |
| lunge, base | 0 | 1.76 s | 1.02 m | 2.62 (6) | 2.31 (2.94) |
| lunge, strong | 3 | 1.96 s | 0.92 m | 2.27 (16) | 2.18 (2.78) |
| shikiri, base | 1 | 2.42 s | 0.90 m | 2.35 (10) | 2.29 (2.91) |
| shikiri, strong | 1 | 2.38 s | 0.80 m | 1.84 (15) | 2.14 (2.96) |

Limits binding, per leg: stand hip / knee / ankle extension 19 / 11 / 7% (base) vs 13 / 8 / 4%
(strong); lunge 24 / 18 / 11% vs 18 / 12 / 6%.

- **Stronger legs do what they should mechanically**: the limits bind a third less often.
- **They don't make it run**: no faster, a little later to fall in the lunge (3 of 32 up against 0),
  slightly less ground covered. All within noise at 32 seeds.
- Both arms gained a little over the starting policy (stand falls 3.0 -> 3.4 s, lunge peak 2.0 ->
  2.3 m/s): the extra training, the same on either body.

**Verdict.** Leg strength is not what holds the run back; the sprint's learning is (PPO keeps
shrinking the sprint because sprinting falls; docs/running.md, the 21:03 ladder NOTE). The body
stays as built for now. Stronger legs or tendon elasticity (none modelled: real running gets
much of its push from springy tendons) may still be right for realism later, but they are not a
shortcut to a run.

**What would reopen it.** A policy that runs (sprints, stays up past 3 s) but tops out early,
with `SUMO_MUSCLE_SAT` showing extension limits on most stance steps of the steady run rather than
in the falls; then repeat the A/B from that policy. Limits of this test: the median body only in
the probes, one seed per arm, 3.5M steps, and saturation counted over whole episodes including
falling.

## How fast can the legs swing? (2026-11-24): about 2.3 m/s, and the joint Hill curve sets it (tendons don't help)

**Question.** The run rung stalls near 1.5 m/s. Does anything between an action and the joints
limit how fast a foot or hand can get somewhere, and how do those limits compare with what a
run needs? Then: are the limits' values measured human ones, and what would human-athlete values
allow?

**Tool.** `scripts/swing_check.py` (its docstring has the usage). The pelvis is held in the air and
the Mixamo running clips' strides (jogging, jog_forward, running: `sumo/run_starts.py`, legs refit
to the clip's knee and ankle positions) are played at a tempo f x the clip's own cadence,
Froude-scaled to the body. Stride length stays the clip's, so f also sets the speed: v = f x the
clip's speed on this body (jogging ~2.0, jog_forward ~2.6, running ~4.5 m/s on the median at f 1).
- `--rig` feeds them through the real chain (target slew -> IK -> joint PD -> muscles, full effort,
  jog share 1) and measures lag and error against the ideal.
- `--need` drops the controller: the torque the ideal swing needs (inverse dynamics, the stride as
  a periodic Fourier series) against what the muscles can give at that angle and speed.
- `--trace CLIP:F` prints one stride's hip frame by frame.
- `--variant` tries other muscle values in-process (the PD stiffness follows the peaks, as a real
  config change would); `--body human75` is a 1.80 m / 75 kg man on the reference torques.

Swing only: no stance, no balance, no pelvis motion.

**The limits in the chain, and where their values came from.** Every muscle and slew value was in
the initial commit (2026-11-09) with no recorded source; the 2026-11-23 entry above calls its human
comparisons "from memory". The only later changes: the hip and knee strength-angle curve shapes
(f9e28ef, same day), and `RUN_FOOT_SPEED` / `RUN_PD_FF` (5a9de91, 2026-11-23).

| limit | value | stated purpose |
|---|---|---|
| `TARGET_SPEED` (hands, feet, head) | 4, 2.5, 1.5 m/s | smoothing: "so a jump in the action doesn't teleport the IK solution" |
| `RUN_FOOT_SPEED` | +20 m/s x `Gait.jog`, feet only | a stance foot's target slides back at the body's speed, so 2.5 m/s capped any gait |
| `ANGLE_SPEED` | 6 rad/s: foot orientation, pelvis pitch, twist, gaze | smoothing |
| IK | 4 iterations a control step, 0.15 rad per joint per iteration | never bound here |
| joint PD | kp = 4 x peak per rad, kd = 0.06 s x kp; `qd_des` x jog | controller |
| activation | 30 ms | (OpenSim's defaults: 10-15 ms on, 40-50 ms off) |
| peaks, 75 kg man | hip flex / ext 150 / 250, knee 130 / 260, ankle dorsi / plantar 45 / 170 N m | "reference (75 kg) torques", x strength_scale |
| vmax | hip 12, knee 14, ankle 10 rad/s (arms 15-20, spine 6-8) | none given |
| `HILL_K` | 0.45 | "fits isokinetic data better than the single-fibre 0.25" |

`Gait.jog` (the jog share) is not per rung: every step it is 0 at forward commands up to +1, and
past +1 it rises with the stride speed from the walk's top (0.6 x k m/s) to `v_jog` (2.0 x sqrt k).
Only the run rung trains past +1, but the rule is the same everywhere.

**1. The real chain** (`--rig`, median body, each clip at its own tempo):

| | 2.0 m/s (jogging) | 2.6 (jog_forward) | 4.5 (running) |
|---|---|---|---|
| hip: lag / rms error / steps at the muscles' limit | 30 ms / 10 deg / 38% | 130 ms / 23 deg / 67% | 200 ms / 42 deg / 85% |
| knee rms error | 5 deg | 7 deg | 16 deg |
| ankle rms error | 9 deg | 5 deg | 31 deg (the foot pitch slew: see 5) |
| feet vs the clip, rms | 16-18 cm | 46-53 cm | 43-60 cm |

Hands and head stay within 5-16 cm and the slew never holds them back; IK misses the feet by
2-5 cm. The knee keeps up even at its limit: the thigh carries its swing.

**2. Cadence sweep: the fastest speed each body's hip can swing** (`--rig`, tempo 0.4-1.3 x each
clip's; lag under 40 ms and rms error under 12 deg, 80 ms / 20 deg in brackets):

| body | kg / cm | ceiling, m/s |
|---|---|---|
| tiny | 97 / 168 | 2.15 (2.59) |
| tall_light | 139 / 197 | 2.34 (2.80) |
| median | 160 / 184 | 2.26 (2.71) |
| short_heavy | 202 / 173 | 2.19 (2.63) |
| giant | 285 / 204 | 2.37 (2.85) |

Every clip shape tops out at about the same speed (jogging at its own tempo, jog_forward at 0.8,
the long-striding running clip at 0.5): a longer stride lets the cadence drop but needs a bigger,
faster hip swing (43 -> 86 deg), and the two cancel. Heavy bodies are no worse at swinging: leg
mass is 19.5% of the body on all of them, and hip flexion over leg inertia (straight leg) runs
34-52 rad/s^2 against roughly 59 for a 75 kg man (de Leva's segment table, approximate). So their
trouble keeping up must be in stance.

**3. The body, not the controller** (`--need`). The ideal swing's own torque need is past the
median's capacity on 13-22% of the stride at 1.8-2.0 m/s and 52% at 4.5: the same ceiling as the
rig. And **a 75 kg, 1.80 m man** (`--body human75`) does no better: hip past capacity on 19% of the
stride at 2.0 m/s, 29% at 2.6, 51% at 4.5. Real men that size run 4.5 m/s easily, so the limit is
in the muscle model, not sumo leg mass.

Which part (`--trace running:1.0 --body human75`): through the stride the hip needs 100-210 N m,
within its isometric capacity (115-250) nearly everywhere. The shortfall is the speed side: moving
at 4-11 rad/s, the Hill curve leaves 3-60 N m (at 8.4 rad/s it needs 146, has 143 isometric, gives 17).

**4. What the measurements say** (sources read by research agents on 2026-11-24; paywalled or
blocked ones left out).

Joint speeds in running, rad/s (Kivi et al. 2001, ISBS, treadmill sprinting at 6.3-9.9 m/s,
60 Hz video; Miyashiro et al. 2019, Front Sports Act Living 1:37, 79 sprinters at 9.9 m/s):

| | measured peak | our vmax (torque reaches 0) |
|---|---|---|
| hip flexion (swing) | 9.6 at 6.3 m/s - 12.7 at 9.9 m/s | 12 |
| hip extension | 10.9 swing, 14.8 support leg | 12 |
| knee flexion / extension (swing) | 18.9 / 20.3 | 14 |
| ankle plantarflexion | 17.6 (13.9-21.6) | 10 |

Isometric torque for a 75 kg man, N m (Anderson, Madigan & Nussbaum 2007, J Biomech 40:3105,
7 young active men; sprinters: Miller et al. 2021, MSSE, abstract only, +48% hip extension, +40%
hip flexion, +49% knee flexion over untrained; Morin et al. 2015, Front Physiol 6:404, isokinetic
hip extension 2.55 N m/kg at 120 deg/s):

| | ours | young active | athletes |
|---|---|---|---|
| hip extension | 250 | 201 | ~300 |
| hip flexion | 150 | 141 | ~200 |
| knee extension | 260 | 203 | rugby forwards ~296 (speed not given) |
| knee flexion | 130 | 109 | ~160 |
| plantarflexion | 170 | 119 (knee bent: understated) | - |
| dorsiflexion | 45 | 41 | - |

Running's peak joint moments, N m/kg (Schache et al. 2011, MSSE 43:1260, Table 1; 8 runners of
~73 kg) against the median's isometric capacity:

| | 3.5 m/s | 5.0 | 7.0 | 9.0 | ours (median) |
|---|---|---|---|---|---|
| hip extension, initial stance | 2.0 | 3.0 | 3.2 | 4.1 | 2.8 |
| hip flexion, initial swing | 1.1 | 1.7 | 2.6 | 4.3 | 1.7 |
| knee extension, midstance | 3.1 | 3.5 | 3.6 | 3.6 | 3.0 |
| plantarflexion, midstance | 2.9 | 3.6 | 3.8 | 4.0 | 1.9 |

Joint torque-velocity: Anderson 2007's fit (dynamometer, isometric up to ~8.7 rad/s) puts knee
extension's zero at ~20 rad/s and knee flexion's at ~27, both with K ~0.33; plantarflexion never
reaches 0 (floor ~0.19 of isometric); the hip fits come out nearly linear with zeros at 6.5-9 rad/s,
below measured sprint hip speeds, so probably a limit of the standing test. Muscle-model defaults
in OpenSim's source: fibre vmax 10 optimal lengths/s, activation 10-15 ms, deactivation 40-50 ms.
Joint speeds can outrun fibre speeds through tendons: Dorn, Schache & Pandy 2012 (J Exp Biol
215:1944) find soleus shortening at only 37% of its vmax in a sprint. Our model has no tendon.

Heavy athletes: college linemen of 129 kg reach 6.9 m/s (Martin et al. 2026, Scand J Med Sci
Sports). Sumo wrestlers are weaker per kg of body mass than untrained men (Kanehisa et al. 1997,
1998, abstracts), as our (mass x height)^0.85 strength scaling has it, and have longer fascicles
(Kearns et al. 2000), which favour speed. No sprint data for sumo wrestlers. Overweight
recreational runners choose slower speeds and a lower cadence (Zdziarski et al. 2016, PM&R).

So vmax is below the joint speeds sprinters reach and still produce torque at; hip and knee
extension are athlete-level, hip flexion, knee flexion and dorsiflexion untrained-level; and
plantarflexion is short of running's needs even at 3.5 m/s.

**5. Measured values tried** (`--variant`). Proposed from 4: vmax hip / knee / ankle 18 / 22 / 20,
`HILL_K` 0.33, hip flexion 200, knee flexion 160, plantarflexion 235 N m (75 kg man).

| variant | rig ceiling (as in 2): tiny / tall_light / median / short_heavy / giant | median at 4.5 m/s: hip / knee / ankle need past capacity |
|---|---|---|
| base | 2.15 / 2.34 / 2.26 / 2.19 / 2.37 | 52 / 12 / 21% |
| speed (vmax, K) | 2.59 / 2.34 / 2.71 / 2.63 / 2.37 | 51 / 8 / 4% |
| strength (peaks) | 2.59 / 2.80 / 2.71 / 2.63 / 2.45 | 46 / 11 / 20% |
| both | 2.59 / 2.80 / 2.71 / 2.63 / 2.45 | 42 / 6 / 4% |
| athlete_hip (both, hip flexion / extension 250 / 300) | (`--need`, 15% bar: +0.4 m/s on tiny, short_heavy, giant) | 36 / 6 / 4% |
| eff2 (effective vmax 36 / 44 / 40) | (`--need`: hip past on 9-17% at 3.6-3.8 m/s) | 34% hip |
| eff3 (54 / 66 / 60) | (`--need`: hip past on 3-5% at 3.6-3.8 m/s) | 30% hip |

Measured human-athlete values buy ~0.4-0.5 m/s of swing. A flatter curve, an effective joint
vmax standing in for the tendon and stretch-shortening recoil that real legs run on and ours
lack, gets ~3.6 m/s; even then the running clip at its full tempo stays ~30% past.

**The foot's orientation slew is a separate, clean limit.** `ANGLE_SPEED` is 6 rad/s; a running
foot's pitch needs up to 9.3 rad/s at 4.5 m/s, and under the cap the IK's ankle target lags 340 ms
(half a stride: out of phase). At 20 rad/s (`both_foot`) the median's ankle error falls 9.3 -> 1.5
deg at 2.0 m/s and 36.8 -> 11.8 deg at 4.5. Opening it by the jog share, as `RUN_FOOT_SPEED` does,
would leave walking's smoothing untouched.

**Verdict.**
- The legs can't swing a run much past 2.3 m/s on any body. The run rung's top (~4.1 m/s on the
  median) is out of the swing's reach, and the policy's ~1.5 m/s stall isn't far below the ceiling.
- The binding element is the joint-level Hill curve: the needs are within isometric strength, and
  the torque left at running joint speeds is far too small. A 75 kg man on the same model can't
  swing a 2.6 m/s jog either.
- Measured athlete values (vmax above sprint joint speeds, sprinters' flexion, more
  plantarflexion) are justified by the sources and worth adopting, but buy only ~0.5 m/s.
- Human running speeds need what the model lacks. Elastic elements at a joint don't supply it
  (6, below); running's measured hip power says the in-running joint curve is nearly flat, so an
  effective leg curve calibrated to that is the measured route (6).
- Changing peaks changes every rung's body (the PD stiffness follows the peaks), and a trained
  policy didn't use a stronger body before (the 2026-11-23 entry), so expect relearning.
- This revises the 2026-11-23 entry's "vmax is not the limit": that measured a policy that never
  asked for running speeds; asked for them, the speed side is the limit.

**Limits of this test.** Swing only: stance (where the heavy bodies' deficit likely is), balance and
the pelvis's own motion (rotation and bounce, which help a real swing) aren't in it. The clips are
a slim actor's kinematics, Froude-scaled. The pass bars are a choice, so both are shown. Tempo steps
of 0.1 make the ceilings coarse (~0.2-0.45 m/s apart).

**6. Prototype: a tendon, then a passive spring** (`--need --tendon S`, `--parallel K`).

A series-elastic element per leg sagittal joint (hip flex, knee, ankle flex), linear, stretching S
rad at the joint's mean peak isometric torque (k = mean peak / S): the muscle sits at q + tau / k
and its Hill capacity is read at that angle and at dq + dtau / k. For a known trajectory this is
exact, no dynamics to integrate. Result on the 75 kg man, running at 4.5 m/s: hip past capacity
51% (rigid), 51 / 50 / 46 / 51% at S = 0.05 / 0.1 / 0.2 / 0.3 rad, and 50-53% even at an
unrealistic 0.5-1.2 rad; jogging and jog_forward the same. Why: in a free swing the torque runs
opposite to the angle (tau ~ -I w^2 q), so a series spring cuts the muscle's own excursion only
by I w^2 / k; with I w^2 ~150-250 N m/rad for the leg at a run's cadence, realistic tendons
(several times stiffer) barely move it. So the measured tendon stiffness doesn't matter here, and
it wasn't looked up.

A parallel passive hip spring (`--parallel K`, K x body mass N m/rad toward 20 deg of flexion,
standing in for the hip's passive tissues storing energy at each turnaround): 51% -> 43 / 41 / 45 /
47% at K = 0.5 / 1 / 2 / 3 N m/rad per kg. The shortfall falls mid-swing at high joint speed
(`--trace`), not at the turnarounds where a spring stores energy.

**What the in-running data say instead.** Schache 2011's Table 1 also gives peak hip power in
terminal swing: 41.1 W/kg at 9 m/s against a peak moment of 4.18 N m/kg. At that instant the hip
moves at >= 41.1 / 4.18 = 9.8 rad/s, and the swing hip peaks at ~10.9 rad/s (Kivi 2001), so the
moment there is >= 41.1 / 10.9 = 3.8 N m/kg: about a sprinter's isometric hip extension, at a joint
speed where our curve leaves 4% of isometric (17% with the proposed values). In a running leg
the joint-level curve is nearly flat to ~10 rad/s; the mechanisms (two-joint muscles moving power
between knee and hip, stretch-shortening potentiation, the pelvis's motion) are outside a
one-joint torque model, which is why isolated dynamometer curves (4) don't carry over.

So, a flat curve (`flat`: leg sagittal vmax 200 rad/s, i.e. isometric strength alone; `flat_base`
keeps today's peaks): the fastest speed with the hip past capacity on at most 5% of the stride
(15% in brackets):

| | human75 | tiny | tall_light | median | short_heavy | giant |
|---|---|---|---|---|---|---|
| flat_base | 3.12 (3.57) | 3.02 (3.45) | 3.27 (3.74) | 3.16 (3.61) | 3.06 (3.50) | 3.32 (3.32) |
| flat (+ proposed peaks) | 4.02 (4.02) | 3.45 (3.88) | 3.74 (4.20) | 3.61 (4.06) | 3.50 (3.50) | 3.80 (3.80) |

What's left is isometric hip strength against this test's demand, and the demand runs high: the
75 kg man's terminal-swing hip extension need at 4.5 m/s is ~208 N m (2.8 N m/kg) against
Schache's measured 1.41 N m/kg at 5 m/s (the held pelvis and the actor's style), so these
ceilings are on the low side.

**7. A candidate body, checked and adopted** (2026-11-24; in `sumo/config.py` LEG and `sumo/wrestler.py` `RUN_FOOT_ANGLE_SPEED` since 23:21).

The values (`swing_check.py --variant cand`; `SUMO_LEG_TEST` carries them into any process, see
`sumo/config.py _leg_test`):
- leg sagittal vmax x10: hip 120, knee 140, ankle 100 rad/s. The hip keeps 0.78 of isometric
  at 10 rad/s (the in-running bound above); knee 0.67 at 20, ankle 0.59 at 17.6 (their sprint
  peaks). `HILL_K` stays 0.45: it is global, and arms and spine aren't in question.
- hip flexion 200, knee flexion 160, plantarflexion 235 N m (75 kg man, as in 5). The PD
  stiffness follows max(pos, neg): unchanged at hip and knee, +38% at the ankle.
- the foot's orientation slew 20 rad/s at a full jog (`RUN_FOOT_ANGLE_SPEED` 14 x `Gait.jog` on top of
  `ANGLE_SPEED`'s 6; walking unchanged; the checks below on the rungs don't involve it).

Swing ceilings (m/s):

| | need, 5% / 15% bar | rig, 40 ms 12 deg / 80 ms 20 deg | as built (rig) |
|---|---|---|---|
| human75 | 3.57 / 4.02 | - | - |
| tiny | 3.45 / 3.88 | 3.02 / 3.45 | 2.15 / 2.59 |
| tall_light | 3.74 / 4.20 | 2.95 / 3.74 | 2.34 / 2.80 |
| median | 3.61 / 3.61 | 3.16 / 3.61 | 2.26 / 2.71 |
| short_heavy | 3.50 / 3.50 | 3.06 / 3.06 | 2.19 / 2.63 |
| giant | 3.80 / 3.80 | 2.85 / 3.32 | 2.37 / 2.85 |

On the median the jogging strides now track with no lag (jogging 2.0 m/s: 0 ms, 5 deg, 8% at the
limit; jog_forward 2.6: 0 ms, 6 deg, 12%); the 4.5 m/s running stride still lags 110 ms.

Stance budget: capacity per kg at the best angle (hip extension moving at 4 rad/s, knee
extension and plantarflexion isometric, where their stance peaks fall) against Schache's peak
stance moments scaled by height / 1.75 m (dynamically similar running), at 3.5 / 5.0 m/s:

| | hip extension | knee extension | plantarflexion |
|---|---|---|---|
| need (median's height) | 2.1 / 3.1 | 3.3 / 3.7 | 3.1 / 3.7 |
| median as built | 1.1 | 3.0 | 1.9 |
| median candidate | 2.6 | 3.0 | 2.7 |
| giant candidate (need 2.4 / 3.4, 3.6 / 4.1, 3.4 / 4.1) | 2.6 | 3.0 | 2.7 |
| human75 candidate | 3.0 | 3.5 | 3.1 |

Hip extension now covers 3.5 m/s on every body; knee extension and plantarflexion fall ~10-20%
short on the sumo bodies (the (mass x height)^0.85 scaling). Schache's runners had a flight
phase; a grounded jog (our gait's, and heavy runners') lowers the peaks, and eccentric work
(up to 1.5x) covers the absorbing half.

Every rung the run rehearses, judged as the ladder judges it (`ladder._regress_one`, its gate
episodes, eval bodies, same seeds), on a snapshot of the run's policy at 22:42 (`runs/probe/legs_snap`,
results `runs/probe/legs_gates`), as built vs the candidate:

| rung | success as built / candidate | paired difference (flips up / down) | gate score |
|---|---|---|---|
| recover | 0.55 / 0.58 | +0.03 +- 0.03 (5 / 2) | 0.83 / 0.83 |
| harder_perturbed | 0.41 / 0.41 | +0.00 +- 0.04 (9 / 9) | 0.36 / 0.45 |
| strafe | 0.68 / 0.42 | **-0.26 +- 0.07 (2 / 15)** | 0.57 / 0.29 |
| stand_perturbed | 0.24 / 0.26 | +0.02 +- 0.06 | 0.14 / 0.14 |
| walk_backward | 0.80 / 0.86 | +0.06 +- 0.05 | 0.14 / 0.59 |
| walk_perturbed | 0.64 / 0.72 | +0.08 +- 0.07 | 0.83 / 0.83 |
| crouch_walk | 0.71 / 0.76 | +0.04 +- 0.06 | 0.62 / 0.61 |
| goto_facing | 0.44 / 0.44 | +0.00 +- 0.07 | 0.29 / 0.14 |
| goto_opponent | 0.48 / 0.59 | **+0.11 +- 0.05 (20 / 9)** | 0.33 / 0.67 |
| drills_simple | 0.36 / 0.34 | -0.02 +- 0.06 | 0.40 / 0.40 |
| drills_advanced | 0.15 / 0.13 | -0.02 +- 0.03 | 0.22 / 0.22 |
| run | 0.03 / 0.02 | -0.01 +- 0.01 | 0.00 / 0.00 |

The policy, untrained on the new body, keeps nearly everything: only strafe drops (tracking
0.37 -> 0.31, falling no more), and goto_opponent improves. The run itself gets worse with no
retraining: tracking 0.39 -> 0.28, speed pay 0.31 -> 0.22, ramp hold 0.58 -> 0.41, hips facing
0.94 -> 0.85. That is a policy tuned to slow legs now driving fast ones (the same throw-it-harder
effect as the 2026-11-23 A/B), and the gains the body allows have to be learned.

**Adopted 2026-11-24 23:21.** The ladder was stopped, the run rung archived as
`runs/_archive/median_run_v4` (ladder.log NOTE), and restarted: the run rung starts over at
difficulty 0 from the ladder's newest policy (`median_drills_advanced/latest.zip`), rehearsing the
earlier rungs on the new body. `swing_check.py`'s variants now patch this body ("old" is the one
before; sections 1-6's "base" / "as built"). To watch: strafe in the rehearsal and regression
checks, and the run's speed, ramp and running difficulties. A flatter curve speeds every leg
motion, tachiai and wrestling included, not just the run.

**What would reopen it.** The run stalling again below ~3 m/s with the swing check clear: then it's
stance (knee extension and plantarflexion, 10-20% short on the sumo bodies above) or learning.

## Do the heavy bodies fall for lack of strength? (2026-11-25): no, not with this policy

**Question.** 55M steps into the run rung on the new legs, the ramp's training difficulty had
climbed to 0.48 (the old body stalled near 0.34), but the gate's heavy bodies almost never passed
(giant 0-5%, short_heavy 0-7%). Watching their falls, some looked like an overstrained thigh at the
moment balance went: a swing leg that couldn't get through, a toe strike, a fall. Is strength what
the heavy bodies lack?

**Tools.** Episodes recorded exactly as the gate judges them (`scripts/gate_replays.py --episodes
100`, same seeds for every variant) from a copy of the run's best.zip (`runs/probe/run_snap_0825`).
Strain is the replay's per-joint "strain" (`MuscleModel.strain`: mean applied torque over what the
muscles can give at that angle, speed and fatigue; it reads past 100% when the capacity drops faster
than the 30 ms activation lets the torque fall, so >= 100% means "at or past the limit"). Variants
raise capacity only (`SUMO_MUSCLE_TEST`, which leaves the PD stiffness alone, so the trained
policy's targets act the same until a limit binds); `SUMO_MUSCLE_SAT` counts, per joint and
direction, the physics steps whose PD demand passed the limit. The analysis scripts are kept beside
their data in `runs/probe/strength/scripts/` (`onset_strain.py`, `sat_by_body.py`,
`strength_cmp.py`, `ankle_probe.py`); results in `runs/probe/run_sat`, `runs/probe/strength`,
`runs/probe/ankle`.

**1. Strain at the loss of balance.** The loss of balance is taken as the last low point of the
chest's lean before it passes 40° for good; strain over the 0.3 s before it is compared with the
same episode's earlier strides. In 19 heavy-body falls (gate replays plus one saved live replay),
the hip flexion joint was at its limit in 8% of frames earlier and 9% just before (paired +1 +- 2
points). Toe-first landings do cluster before falls (66% of landings in the 0.45 s before, against
20% earlier), but only 16% of them followed a swing whose hip was at its limit, and earlier in the
runs a limited swing was followed by a toe-first landing *less* often (10%) than an unlimited one
(21%). Strain after the loss of balance (the rescue) wasn't counted.

**2. How often each body runs at its limits.** Running frames (ramp and running starts) up to 0.3
s before any loss of balance, share at the limit by speed:

| body | speed m/s | hip flex stance / swing | hip abd stance / swing | knee stance | ankle stance | any leg joint, stance |
|---|---|---|---|---|---|---|
| median | 1.0-1.5 | 8% / 1% | 11% / 7% | 2% | 11% | 29% |
| median | 1.5-2.0 | 8% / 1% | 13% / 7% | 1% | 7% | 24% |
| short_heavy | 1.5-2.0 | 22% / 1% | 15% / 9% | 1% | 11% | 40% |
| giant | 1.0-1.5 | 11% / 1% | 11% / 5% | 8% | 13% | 37% |
| giant | 1.5-2.0 | 18% / 1% | 13% / 14% | 4% | 7% | 37% |
| tall_light | 1.5-2.0 | 12% / 3% | 10% / 7% | 2% | 8% | 26% |

The swing is clear on every body (hip flexion at its limit in at most 3% of swing frames: the
2026-11-24 legs fixed it). The heavy bodies are at a stance limit more often at the same speed
(37-40% against 24-29%), mostly the stance hip; `SUMO_MUSCLE_SAT` says hip *extension* (25-28% of
physics steps) and knee extension (20-24%). Almost no gate frames run past 2.5 m/s on any body.

**3. More extensor strength.** Same 100 seeds per body, capacity only:

| body | variant | passes | ramp: on feet (paired change, s) | running starts: on feet (paired) | stance at a limit |
|---|---|---|---|---|---|
| giant | base | 5 | 3.22 | 0.84 | 38% |
| | hip + knee ext x1.3 | 5 | +0.12 +- 0.15 | +0.04 +- 0.02 | 35% |
| | + plantarflexion x1.3 | 4 | -0.08 +- 0.15 | +0.27 +- 0.20 | 34% |
| | all muscles x1.3 | 5 | -0.02 +- 0.21 | +0.26 +- 0.20 | 28% |
| short_heavy | base | 7 | 2.80 | 1.70 | 33% |
| | hip + knee ext x1.3 | 9 | **+0.35 +- 0.13** | -0.01 +- 0.03 | 24% |
| | + plantarflexion x1.3 | 8 | +0.22 +- 0.17 | -0.33 +- 0.25 | 25% |
| | all muscles x1.3 | 10 | +0.23 +- 0.16 | -0.05 +- 0.16 | 21% |
| median | base | 7 | 2.97 | 1.19 | 29% |
| | hip + knee ext x1.3 | 11 | +0.19 +- 0.22 | +0.32 +- 0.22 | 22% |
| | + plantarflexion x1.3 | 7 | +0.03 +- 0.23 | +0.30 +- 0.29 | 22% |
| | all muscles x1.3 | 9 | +0.29 +- 0.22 | +0.39 +- 0.22 | 18% |

The limits bind less (hip extension past its limit 27% -> 19-21% of steps, knee extension 20-24% ->
11-15%), but survival barely moves: only short_heavy's ramp gains clearly, and the giant gains
nothing even with every muscle 30% stronger. Pass counts move within noise. Running starts die in
1-2 s whatever the strength.

**4. The ankle's dorsiflexors.** `SUMO_MUSCLE_SAT` showed the biggest share of all: dorsiflexion
demand past its limit in 36-47% of physics steps on every body. Split by phase (`ankle_probe.py`,
50 ramp / running-start episodes per body) and with the dorsiflexors doubled (45 -> 90 N m):

| body | dorsi limit stance / swing | toe-first landings | toe-first after a limited / unlimited late swing | ankle lag at toe-first contact | passes / 50 | ramp / running-start on feet |
|---|---|---|---|---|---|---|
| median | 51% / 40% | 41% | 57% / 32% | +0.16 rad | 1 | 2.97 / 1.19 s |
| median, dorsi x2 | 36% / 26% | 33% | 60% / 25% | +0.05 | 3 | 3.01 / 1.45 |
| short_heavy | 52% / 42% | 39% | 54% / 30% | +0.16 | 5 | 2.80 / 1.70 |
| short_heavy, dorsi x2 | 35% / 28% | 43% | 66% / 36% | +0.05 | 4 | 2.62 / 1.55 |
| giant | 55% / 48% | 40% | 51% / 30% | +0.23 | 1 | 3.22 / 0.84 |
| giant, dorsi x2 | 39% / 33% | 43% | 61% / 34% | +0.08 | 1 | 3.29 / 0.93 |

(Lag: the ankle's target minus its angle at contact, + = more toe-down than asked.) A late swing at
the limit is followed by a toe-first landing nearly twice as often, and at base the feet land 6-13°
more toe-down than the policy asks. Doubling the dorsiflexors lets the ankle reach its target (lag
down by half or more) but leaves about 40% of landings toe-first and survival where it was: the toe
strikes are mostly what the policy aims for, or how the body arrives, not the muscle failing to lift
the toes. Much of the "at the limit" share is the PD: its stiffness is 4 x the joint's larger peak
(plantarflexion's 235 N m), so a 3° shortfall asks more than 45 N m of the dorsiflexors, and even
90 N m binds a third of the time. 45 N m is within measured human dorsiflexor strength; left as is.

**Conclusion.** Neither 30% more extensor capacity nor double the dorsiflexors gets this policy to
the gate meaningfully more often, on the heavy bodies or the median. The heavy bodies do run nearer
their stance limits, but the falls are coordination (and the ladder's ramp difficulty was still
climbing). Nothing changed.

**What would reopen it.** A policy *trained* on stronger legs might use the strength differently;
this tested only whether strength rescues the current one. If the ramp difficulty stalls again with
the heavy bodies behind, the training A/B (a chunk or two on `SUMO_LEG_TEST` / `SUMO_MUSCLE_TEST`
legs from the same snapshot, gate on the same seeds) is the next test. Also open: the PD stiffness
set by a joint's stronger side saturates its weak side (the ankle's dorsiflexors, hip abduction at
18-29%); a per-direction stiffness would change every policy's feel, so not lightly.

## Box sole or a rounded one? (2026-11-25): the box; the rounded sole is removed

**Question.** The sole is a box (26 x 11 x 7 cm on the median). Tipped forward it stands on its
front edge, a hinge through two corners, where a human's toes would bend and keep a forefoot patch
flat. Does that shape hold the run back, and would rounding the edges (what the viewer has always
drawn) help?

**Contacts on the box first** (`contact_probe.py`, 50 gate ramp / running-start episodes per body,
the run's best.zip): friction isn't short anywhere. The toe edge carries 13-16% of loaded foot-steps
at a median 0.25-0.29 of mu, and is over 0.8 of mu in 3-7%. What stood out was a **single corner**
of the box: 35-40% of loaded foot-steps, the most friction used (median 0.41-0.45, p90 0.77-0.85)
and the most sliding. The sole's real friction x1.5 (the policy shown its usual trait) cut the
friction used by a third but barely changed sliding or survival.

**The rounded sole** (commit 79c1335, `SUMO_SOLE_ROUND=K`): every edge and corner rounded to K x
the sole's half-thickness inside the same outer box, as a convex mesh. MuJoCo 4 collides it with
the floor and the clay at 4 contacts when flat, at about a box's cost, and training ran as fast
(1,350-1,390 steps/s against 1,300-1,370 side by side). MuJoCo turns a mesh geom to its inertia
axes, so everything that reads the sole as a box went through `sumo/sole.py` `sole_frame`; replays
carried the radius for the viewer. With the switch off it was bit-identical to the box.

**Untrained** (the box-trained snapshot on every rung's gate, same seeds, paired): 0.8 and 0.4
both cost the run (0.08 -> 0.01-0.02) and harder_perturbed (-0.11 to -0.13), helped strafe
(+0.18 to +0.30); 0.4 was the gentler (goto_opponent flat, drills_simple +0.18).

**Trained** (A/B: two arms from the run's latest, 70M steps on the rung, 10M more each with the
ladder's own arguments, box vs 0.4; then every gate on its own sole, same seeds):

| rung | box arm | rounded arm | rounded - box (paired) |
|---|---|---|---|
| run | 0.09 | 0.06 | -0.03 +- 0.03 |
| drills_advanced | 0.10 | 0.20 | +0.10 +- 0.05 |
| strafe | 0.68 | 0.76 | +0.08 +- 0.07 |
| stand_perturbed | 0.16 | 0.22 | +0.06 +- 0.03 |
| walk_perturbed | 0.72 | 0.62 | -0.10 +- 0.07 |
| goto_facing | 0.44 | 0.38 | -0.06 +- 0.07 |
| others (9) | | | within +-0.04 |

Training difficulty agreed: the box arm took the ramp to a new high of 0.52, the rounded arm
slipped to 0.42-0.44. Run tracking 0.42 vs 0.40, speed pay 0.31 vs 0.31.

The rounded sole did what was hoped of its contacts: toe-edge stance 33-35% of loaded foot-steps
against 17-19%, single corners 22-23% against 32-38%, corners sliding less. But time on feet on the
ramp was shorter on every body (2.3-2.6 s against 2.5-3.3 s). Rolling onto the toe edge more didn't
turn into running faster or longer for this policy.

**Decision.** The box arm was promoted into `median_run` (its 10M steps count) and the rounded sole
removed (reverting 79c1335) to keep experimental switches out of the code. To try it again: `git
cherry-pick 79c1335` (or revert the revert). Scripts and data: `runs/probe/strength/scripts/`
(`contact_probe.py` needs `sumo/sole.py` from that commit), `runs/probe/contact`, `runs/probe/sole`.

**What would reopen it.** The edge mattered (the policy used it twice as much once it rolled), so
a foot that keeps a forefoot patch on the clay, a jointed toe or a rocker under the forefoot, is the
next thing to try if running stalls with the heavy bodies' falls starting at the feet.
