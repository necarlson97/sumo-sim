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

## Is the run wall the walk/run switch? (2026-11-25): yes, and the gait's jog isn't worth using

**Question.** The ramp's training difficulty sat at ~0.46 (asked top ~2.4 m/s on the median, a pass
holding ~1.7) for ~45M steps. Is the policy stuck at the walk/run switch, and should flight be asked
for sooner?

**Tools.** `runs/probe/flight/` (scripts in `scripts/`): gate episodes (40 a body, median and giant,
same seeds) from a copy of the run's latest.zip (15:27) as is (`base`), under
`SUMO_GAIT_SET=v_fly0=1.6,v_fly1=3.0,swing_fly=0.65` (`fly`), and with the walk command set to its
intent label every step (`forced`, `forced_jog.py`); `terms_by_speed.py` (reward terms, walk command,
feet down by hips speed; a foot is down within 1.5 cm), `head_vs_flight.py`; `walk_lab.py --eval --run`
(no policy) in `walk_lab_run.txt`.

**1. It walks.** At 2-2.5 m/s both feet are down 20-25% of the time and both up ~1-2% (a run has no
double support); almost nothing past 2.5 m/s.

**2. The gait's flight never engages.** The policy's walk command averages ~0.9 at every speed (asked
2.7-3.8 m/s, its label ~2.3 at 2.4 m/s); the jog, and the flight in it, start past +1. Moving
`v_fly0` changed nothing untrained (identical passes, flight and time on feet). The clock reward and
touchdown bonus read the gait's own swing share, so a run of the policy's own legs isn't paid for its
flight, and below the jog a footstep with both feet up counts as a hop.

**3. The jog is worse than what the policy does.** Forced to the label: 0/80 passes (free 9/80), falls
sooner in every type (ramp 2.6 vs 2.8 s, running starts 0.7 vs 1.1 s, stand 2.4 vs 5.0 s), never past
2.5 m/s, double support up to 0.45-0.48, no flight. The scripted jog alone: 35/90 grid cells up, those
at 0.1-0.4 of the asked speed from 2 m/s. The policy is right to keep the command near +1.

**4. The reward barely prices energy.** Per step at 1-3 m/s: effort -0.013, against track 0.35-0.42
and speed pay 0.25-0.46. So nothing makes a fast walk dear (Fu et al. 2021's switch needs the energy
cost to matter), and the calves' speed limit that ends a fast walk in people (Neptune & Sasaki 2005)
went with the 2026-11-24 x10 vmax. The head cost (-0.24 to -0.29 a step, a little more near a
flight) looked like a charge on running too; measured, it isn't: "Is the head cost a tax on
speed?", below.

**Verdict.** Forcing the jog by speed (as considered) would repeat the sprint hand-hold and the
body-speed gating, which lost. The levers are incentives the policy can meet with its own legs: a
gait clock reward and touchdown bonus run from the asked speed rather than the generator's state, an
effort cost that matters, or a style reward from the running clips (AMP). Siekmann et al. 2021
(periodic reward composition) back the first only in part: their gait is set by an exogenous clock
in the reward, with no generator ("without using a motion capture dataset or reference
trajectories"), but speed is a separate command and the swing ratio is held fixed or randomised, never
tied to speed; tying it to the asked speed is ours, from human running (the share of a stride each
foot is down falls with speed). Nothing changed.

## Is the head cost a tax on speed? (2026-11-25): barely; the head jolts ~1 g at every speed

**Question.** The head-steadiness cost (`Stage.posture_terms`: per control step `-0.1 x min((a /
5 m/s^2)^2, 4)`, a the head site's acceleration from its velocity a step apart, so capped at -0.4
from 10 m/s^2) reads raw acceleration. A run's bounce is about 1 g, and in flight the head falls at
9.8 m/s^2, so it looked like a flat charge on running fast ("Is the run wall the walk/run switch?"
lists a head cost that doesn't charge a run's bounce as a lever). Would reading the head relative to
the chest, so the whole body's bob and a flight's fall cost nothing, lift the speed wall?

**First look** (40 run gate replays from the morning's policy, ~6,000 steps, terms by hips speed):
the cost was -0.21 to -0.26 a step below 2 m/s and -0.29 to -0.35 above, at the cap on 24-38% of
steps below 2 m/s and 50-75% above. That read as a tax of the same size as the speed pay. It
overstated it: the slow bins are mostly episode starts (shikiri, ramp) and the moments before falls.

**Measured** (`runs/probe/headcost/`, the run's latest.zip, 12 episodes, same seeds, so the same
trajectories): `head_check.py` scored the head term both ways (relative: the head site's velocity
minus the chest body's, differenced a step apart, behind a temporary `SUMO_HEAD_REL` on `Run`);
`head_parts.py` split the acceleration. Medians, m/s^2 (the cap is reached at 10):

| hips m/s | 0 | 0.5 | 1.0 | 1.5 | 2.0 | 2.5 |
|---|---|---|---|---|---|---|
| head | 12.3 | 8.3 | 8.9 | 11.0 | 12.0 | 17.5 |
| chest | 9.6 | 5.6 | 6.7 | 7.6 | 9.8 | 16.7 |
| head relative to chest | 9.5 | 7.2 | 8.3 | 9.6 | 9.9 | 16.4 |
| head, vertical / horizontal | 7.9 / 6.8 | 4.0 / 6.3 | 4.5 / 5.9 | 5.0 / 8.1 | 6.8 / 7.6 | 11.3 / 8.8 |
| head, 3-step velocity means | 10.3 | 6.9 | 6.8 | 9.0 | 9.6 | 11.9 |
| head term, absolute | -0.32 | -0.26 | -0.28 | -0.31 | -0.31 | -0.34 |
| head term, relative to chest | -0.28 | -0.22 | -0.26 | -0.28 | -0.28 | -0.33 |

**Findings.**
- The head jolts at about 1 g at every speed, walking at 0.5 m/s included, as much side to side as
  up and down. Most of it is the head moving on the trunk, not the body's bob, and it isn't
  step-to-step noise (a 3-step average barely lowers it).
- So the cost is close to a constant -0.25 to -0.35 a step. From 1 to 2.5 m/s it grows by ~0.07 a
  step, while the speed pay grows by ~0.36 (0.24 per m/s on the median): a mild brake, not the wall.
- Reading it relative to the chest takes ~0.03 off at every speed. Not worth an A/B; the switch was
  reverted without training.
- Near its cap everywhere, the cost gives almost no gradient toward a steady head on any rung. The
  policy has lived with a ~1 g head since the walk rungs.

**Verdict.** Not a lever for the run. A head cost that teaches a steady head would need a scale
that isn't saturated by ordinary walking (`head_jitter_scale` 5 m/s^2 against a typical 7-12), or
an allowance near today's level. The windowed form the drills use (`head_window` 1.5 s, `head_allow`
0.5) alone wouldn't do it: at 7-12 m/s^2 the per-step cost is ~2-6 before the cap, and its 1.5 s
average stays far above 0.5, still near the ceiling. The scale is the knob. That changes every
rung's reward and is a look question, not a speed one. Nothing changed.

## Does paying for flight make it run? (2026-11-25): no; it falls sooner

**Question.** "Is the run wall the walk/run switch?" found the gait clock's rewards read the
generator's own swing share, so with the walk command near +1 they paid a fast walk and docked a
run's flight as hops. Paid for flight however the legs make it, does the policy start to run?

**Built.** `stages.Locomotion.clock_ask` (off by default; `--stage-set clock_ask=1,clock_v0=..,
clock_v1=..,clock_top=..`): `clock_swing` gives the clock's stance / swing windows and the touchdown
bonus the larger of the gait's swing share and the asked speed's, 0.5 at `clock_v0` x sqrt(k) m/s
rising evenly to `clock_top` by `clock_v1`, so a footstep with both feet up counts as a run's. The
policy's actions don't change, so a paired probe (same snapshot and seeds) changes only the pay.

**A/B** (runs/probe/clock; arms from median_run at 1112.7M, the ladder's arguments, 12 envs; gate
episodes 40 a body, median and giant, same seeds; flight = both feet over 1.5 cm):

| at 5M | control | weak (1.8 -> 3.0 m/s, top 0.6) | strong (1.5 -> 2.5, top 0.62, contact_weight 0.6) |
|---|---|---|---|
| clock ask at the trained ~2.3 m/s | none | ~8% of the stride in the air | ~19% |
| paid, the policy's fast walk vs a run | | ~0.04 a step | ~0.1 |
| gate passes, median / giant | 7 / 5 | 4 / 3 | 5 / 0 |
| flight / double support, 2-2.5 m/s | 1.1% / 0.22 | 1.6% / 0.25 | 0.6% / 0.25 |
| steps at 2.5-3 m/s (double support) | 63 (0.21) | 73 (0.18) | 152 (0.07) |
| on feet: ramp / running / stand | 3.1 / 1.1 / 6.0 s | 3.1 / 1.2 / 5.3 s | 2.8 / 0.95 / 4.4 s |
| training ramp difficulty | 0.44 | 0.46 | 0.48 |

Paired, the strong arm passed none the control failed and failed 7 it passed (p ~0.016). The strong
arm tried a run's footfalls more often at the top end (more steps at 2.5-3 m/s, less double support
there) and fell sooner for it; between 2 and 2.5 m/s it walked as before.

**Verdict.** Paying for flight doesn't make a run while the body can't stay up through one: every
arm falls within ~1-3 s whatever it is asked, as the march, sprint and gating tries found (docs/running.md:
"what's missing is balance at speed"). The control was promoted (median_run_v6 archived);
`clock_ask` stays in the code, off. Next to look at: why the running starts (mid-stride from motion
capture) fall within ~1 s: what gives way in the first flight.

## What holds the ramp at ~1.35 m/s? (2026-11-26): short quick steps; nothing untrained lifts it

**Question.** After the 2026-11-26 retarget (2.5 m/s top, accel dial, `ramp_ok` 0.9) the run rung
trained 55M steps with gate success flat at 0.19-0.30: ramp 0 and lunge ~0 at the gate in every eval,
and the ramp's training difficulty slid 0.48 -> 0.40 (a 1.5 m/s top at 1.5 m/s^2 on the median).
What limits it?

**Tools.** `runs/probe/ramp/` (scripts in `scripts/`): `ramp_rec.py` plays ramp episodes only, gate
judging, eval bodies, 8 seeds each (7000+), from a copy of latest.zip at 08:41 (`snap/`), logging per
step hips speed, walk command and label, foot loads, gait state, trunk pitch, capture point, the feet's
target slew, and (`SUMO_MUSCLE_SAT`) muscle limits; replays beside each log. `--foot-speed` patches
the feet's `TARGET_SPEED`; `--stride-body C` patches the gait to size strides for the body's speed
from walk command C up, without the jog below +1. `ramp_stats.py`, `foot_gap.py`.

**1. A ceiling, not a fall.** Asked top 1.5 / 1.9 / 2.25 / 2.5 m/s (accel 1.5): hips over the hold
1.35 / 1.32 / 1.26 / 1.18 m/s, peaks ~1.4-1.8 whatever is asked; passes 24/40, 0, 0, 0; falls 0 / 2 /
9 / 9. Asked for more, it goes slower. At 3 m/s^2 (the gate's) 14 fall. Every body alike (giant worst).

**2. It speeds up by cadence, not stride.** Steps a second 3.0 -> 3.5 and step length 0.45 -> 0.36 m
as the ask rises 1.5 -> 2.5 (people at 1.3 m/s: ~1.9 steps/s, ~0.7 m). The capture point sits
0.4-0.5 m ahead of the centre of pressure throughout: always falling forward, caught by quick short
steps. Double support 0.12-0.13, flight 0.01-0.04. The walk command stays 0.95-1.15 (label 1.6-2.3),
so the gait sizes its strides for its own ~0.6-0.85 m/s.

**3. The feet's target slew cap (2.5 m/s, opened only by the jog) binds 75-95% of control steps, but
it is filtering, not holding the run back.** The policy asks for foot targets ~10 cm from where they
are in every direction, stance as much as swing (forward lag in swing only +3 to +6 cm). Raised
untrained to 6 m/s: 0/40 at 1.5 m/s (from 24/40), steps 5 a second, 0.23 m long; at 2.5, 22 falls (9).

**4. Muscles bind at strength, not speed.** 25-45% of physics steps at capacity (ankle, hip
rotation / extension / abduction, knee), almost none shortening fast: the PD's big target errors,
consistent with 3.

**5. Strides sized for the body's speed below the jog** (`--stride-body 0.8` / `0.5`): 18/40 at 1.5 m/s
(24), and at 2.5 more falls (17 against 9), steps 5 a second. Forcing the command to its label: 36/40 fall
(as 2026-11-25's `forced`).

**Verdict.** The policy's fast walk is a local optimum it is tuned to: every untrained change to the
chain around it (slew, stride sizing, the jog) makes it worse, so none of these probes can say whether
the change would help once trained. What they agree on: past ~1.35 m/s it gets faster only by
stepping quicker and shorter, never longer, with its foot commands noisy enough that the slew cap is
its smoothing. Next, if any: a trained A/B of one of them (a jitter cost on the feet's targets with the
cap raised, or body-sized strides), or a ramp the policy can meet (training difficulty is already
below the gate's 2.5 m/s by 1 m/s).

## Opening the slew with a jitter cost (2026-11-26): it fell apart as the limits opened

**Question.** The limits the jog opens (hands' and feet's target slew, the feet's orientation slew,
the joint PD's velocity target) hold every walk-command-near-+1 move to speeds no person is held to
(a punch's hand ~8-10 m/s against the 4 m/s cap). Open them always and price the jitter they smoothed?

**Change** (switches, off by default): `SUMO_OPEN_LIMITS` (`sumo/wrestler.py`: `1`, or parts
`slew,angle,pd`; hands' and feet's slew 15 m/s, the angle slew and the PD's velocity target as at the
jog), `SUMO_OPEN_RAMP=DELAY,SPAN` (eased in by training steps, `OPEN_K`; `SUMO_OPEN_K` judges at an
opening), `SUMO_TARGET_JITTER=W` (`sumo/stages.py` posture_terms "jitter": W x mean over hands and
feet of min((a / 100 m/s^2)^2, 25), a = the asked target's second difference).

**Untrained** (ramp, 1.5 m/s top, median / tiny / giant x 8): nothing opened 15/24; the angle slew
alone 12/24; the target slew alone 0/24 (18 falls); the PD's velocity target alone 0/24 (10); all
0/20 (20). The policy's asked targets accelerate at a median ~550 m/s^2 (feet, running), ~1000 in
drills_advanced, ~200-300 (hands): far past a person's moves, smoothed by the slew.

**Trained** (from median_run at the 60M stop, 10M steps planned, `runs/probe/open/`): opened at
once, episodes fell to ~70 steps (from ~300) everywhere, rehearsals included (stopped,
`runs/_archive/ab_open_on_at_once`). Eased in (jitter cost from the start, closed for 1M steps, then
opening evenly over 5M): fine while closed, then episodes fell to ~80 steps by 4M. At 5M, gate 40 a
body on median / giant, same seeds: 0/80 (at its 0.8 opening and fully open) against the control's
20/80; asked targets ~3x jerkier than the control's (feet 1800 vs 530 m/s^2, hands ~600 vs ~175).
Stopped (`runs/_archive/ab_open_on_eased`).

**Why.** The cost was capped at 500 m/s^2 per effector, so where the policy was (past it) it had no
gradient toward smoother commands, and at its cap (-0.25 a step) with the falls it made ending
episodes early pay. The opening outran what the cost could teach.

**Verdict.** Opening the limits needs the jitter gone first, and a capped cost can't do that. Not
tried: an uncapped (Huber / linear) cost, held until the jitter is near human before anything opens;
or a low-pass filter on the asked targets in place of the speed cap (passes a fast, smooth move,
stops the 25 Hz alternation), which can be judged untrained first.

**Filters in place of the cap (untrained, same 60M policy, 2026-11-26).** `SUMO_TARGET_FILTER=HZ`
(two low-pass poles on the hands' and feet's asked targets, the cap kept at 15 m/s as a safety stop)
and `SUMO_TARGET_FIR=2|3` (each target averaged over the last 2 steps, or 1-2-1 over 3: the step-to-step
alternation gone, 10 / 20 ms late). Ramp at 1.5 m/s (median / tiny / giant x 8; as is 15/24): 6 Hz
12/24, 10 Hz 3/24, 15 Hz 1/24, FIR 2 and 3 0/24; 6 Hz plus the PD's velocity target 0/23. At 2.5 m/s
asked the 6 Hz filter held 1.65 m/s (as is 1.24; the first past the ~1.35 ceiling) but fell in 12 of 23
(9 of 24). Gate (40 a body, median / giant, same seeds): as is 25/80, 6 Hz 6/80 (stand 10/12 -> 1/12,
walking 7/8 -> 0/8 under shoves), FIR 2 and 3 0/80.

The less a replacement smooths large moves, the worse it does: FIR, which only removes the
alternation, passes the policy's big one-step target jumps (which the cap spread over several steps)
almost whole and fails everything; the 6 Hz filter, which slows big moves as the cap does but delays
small corrections ~50 ms too, keeps some. The policy leans on the cap's exact dynamics, so no untrained
swap can say what a trained one would do. The PD's velocity target fails with any of them.

**Cap to filter, ramped (2026-11-26, `runs/probe/open/train_ramp_on.ps1`).** From the 60M run policy,
10M steps: the hands' and feet's caps opening 2.5 / 4 -> 15 m/s while a two-pole low-pass on them
tightens 25 -> 8 Hz (`SUMO_OPEN_LIMITS=slew`, `SUMO_TARGET_FILTER=25:8`, `SUMO_OPEN_RAMP=5e5,6e6`;
untrained, its start 19/80 at the gate against 25/80, halfway 1/80), with the jitter cost made linear
and uncapped (0.03 x mean max(0, a - 300) / 100). At 5M, against the control's 5M on the same seeds:
gate 8/80 fully open (4/80 at its 0.75 opening) vs 20/80, stand under shoves 2/12 vs 9/12; but the
ramp at a 1.5 m/s top passed 32/40 (hips 1.50 m/s) vs 10/40 (1.26), and at 2.5 m/s held 1.61 m/s
(0.88), falling in 28/40 (20).

**The jitter cost taxed exploration.** Training reward fell from ~220 to ~-60 from 0.6M steps, before
the cap had opened much. The cost read the actions training samples: their noise (std ~0.48) alone
makes the asked targets jerk ~1800-3300 m/s^2 median (the deterministic policy ~200-550), so it was a
~0.6-a-step charge the policy could only dodge by falling sooner. The first arm (`ab_open_on`) had the
same flaw. A jitter pressure belongs on the policy's mean output, in the loss (CAPS, Mysore et al.
2021), not in the reward. Stopped (`runs/_archive/ab_ramp_on_jitter`); relaunched without the cost as
`runs/_live/ab_ramp_nj`.

**Without the jitter cost (`runs/_live/ab_ramp_nj`, `runs/probe/open/train_ramp_nj.ps1`).** The same
ramp, no cost. Training reward slid 270 -> ~100 while the cap opened (to 6.5M), then climbed back to
~160-180 (control ~250), episodes back to ~270 steps. At 10M against the control's 10M, same seeds,
fully open:

| | control 10M | ramp_nj 10M |
|---|---|---|
| gate (median / giant x 40) | 25/80 | 14/80 (paired: 14 control-only, 3 ramp-only) |
| stand / walking under shoves | 10/12, 8/8 | 3/12, 3/8 |
| running starts | 4/16 | 5/16 |
| ramp 1.5 m/s top: passes, hips | 14/40, 1.26 m/s | 31/40, 1.44 |
| ramp 2.5 m/s top: hips, falls | 0.96, 12/40 | 1.62, 18/39 |
| at 2.5: walk command, jog share, double support, flight | 1.22, 0.26, 0.15, 0.06 | 1.49, 0.61, 0.06, 0.17 |
| asked-target jitter, running (feet / hands, median) | 600 / 210 m/s^2 | 430 / 180 |

With the cap gone the policy uses the gait's jog (command past +1, jog share 0.61), double support
drops and flight appears: a run, for the first time. Its commands are smoother than the control's.
What it lost is recovering from shoves; still well below the control at 10M, though training is
climbing back. Not tried yet: the PD's velocity target (the brake toward standing still on every fast
joint), the likeliest thing still holding back quick catch steps.

**Switches removed (2026-12-01).** `sumo/human.py`'s schedule took these over (its filter, slews and the PD's
velocity share), and the ladder never set them again: `SUMO_OPEN_LIMITS`, `SUMO_OPEN_RAMP`, `SUMO_OPEN_K`,
`SUMO_PD_RAMP`, `SUMO_PD_K`, `SUMO_TARGET_FILTER`, `SUMO_TARGET_FIR` and `SUMO_TARGET_JITTER` are gone
(seeded episodes at H none / 0.3 / 0.587 matched to the bit before and after). The code as tested is
in commit 2327cfd's tree (`git show 2327cfd:sumo/wrestler.py`).

## Training through the late human schedule (2026-12-01): noise / 4, CAPS 10, and it was the damping

**Setting.** The run rung on `sumo/human.py`'s schedule past `gains` (H 0.569-0.613). Run success slid
from ~0.37 (H ~0.41) to 0.23-0.27, goto_opponent and goto_facing were marked FORGOTTEN, and the human
level crawled. Each fix below was A/B'd the same way: `runs/probe/open/make_arm.py` copies the live run into
5M arms at a held level (`--human-hold`), the ladder's own args otherwise; the gates are paired on the same
episodes (`ladder._regress_one`; `runs/probe/human/diag/diag5.py`-`diag10.py`, results in `diag/out/`).

**Exploration noise / 4** (`train.py --noise-shrink 4`, `NoiseCapCallback`: each action dim's log-std held
under its value at the start minus ln 4, mean std 0.48 -> 0.12). At H 0.569 the policy fell in every
sampled balance episode at its own noise. Gates: no difference past 2 se (noise / 4 ahead on 5 of 7). Sampled
at its own noise, it succeeded 0.13-0.23 on goto_facing / crouch_walk / walk_perturbed where the control
got 0.00. Adopted: training's episodes teach something again.

**CAPS** (`train.py --caps T`, `sumo/symmetric_ppo.py set_caps`: the mean action's squared step-to-step
change in the loss). The policy's foot targets alternate every control step (mean-squared change
0.09-0.15, lag-1 autocorrelation -0.5 to -0.67; `diag/dither.py`). Caps 2: crouch_walk +0.23 +- 0.08,
goto_facing +0.12 +- 0.07, the rest ~0, but the dither barely moved, so it was too light. Caps 10 against caps 2: the foot
targets 15-30% smoother. A 50-seed gate read walk_perturbed -0.18 +- 0.07, but it **didn't replicate** on 200 fresh
seeds (gate batches 10-49, `diag6.py`, McNemar p 0.54 / 0.30). Adopted caps 10. Lesson: confirm a single-gate
difference on fresh seeds before acting on it; out of seven gates, one will look like that by chance.

**Cocontraction's cost wasn't it.** H 0.58 and 0.613 differ only in that factor's weight (0 vs 0.0165), so
no switch was needed: two arms held there (`--human-spread 0` in both, so the lower one doesn't dip into
`gains`). No cost minus cost: every gate within noise, both ways (crouch_walk +0.14, p 0.07; walk_perturbed
-0.10, p 0.27). Neither arm beat its start. Nor did the cost relax the policy (`diag/tension.py`): it holds
its hands and feet at effort 0.8-0.99, over the free 0.3 on every step, with or without the cost; only the trunk
sits low (~0.25).

**The damping was.** With effort pinned near 1, `gains`' lower effort floor barely touches the
policy, but its KD_RATIO 0.06 -> 0.03 halves every joint's damping. Untrained, at H 0.613, wrestler A's
KD_RATIO overridden (`diag10.py`; `sumo.human.body_at` patched in the gate's process, B untouched): 0.045
lifted every gate (run 0.24 -> 0.36, goto_opponent 0.46 -> 0.64, walk_perturbed 0.58 -> 0.68; 80 vs 34
flips, p < 0.001), 0.06 about the same, 0.09 too much. After ~90M steps at 0.03, the policy still did
better on the old value: it had never adapted. goto_opponent's "forgotten" was the body changing under it,
not forgetting (0.64 against its pre-schedule 0.66). The spinal layer's goto_opponent +0.20 (below) was
the same effect in another form. Fix (`docs/body_pipeline.md` "The schedule"): `gains` now ends at 0.045, and a
new factor `damping` (H 0.90-1.00) takes it to the unchanged 0.03 goal last, behind the filter. The run
rung's first eval on it: 0.37.

**Lessons.** (1) When a rung slides, first probe the **current policy, untrained, with each recent body
change undone one at a time**. That takes 15 minutes, against a 5M-step training A/B per guess (three such A/Bs here
came before it). (2) A factor can move the body further than the policy can follow, with nothing to flag it:
the pacer kept judging success relative to references taken on the moving body. (3) Training-side fixes
(noise, smoothness) help the policy learn, but they can't stand in for a body value it can't use.

## A spinal layer under the policy? (2026-12-01): smoother, but it can't catch a shove; removed

**Question.** The run rung's policy dithers: its foot targets alternate step to step (lag-1
autocorrelation -0.5 to -0.66, `runs/probe/human/diag/dither.py`), and the legs chatter and buckle.
Could a fixed "spinal cord" layer under the policy (reflexes, damping) take the
stability and smoothing off it, while leaving the fast moves it chooses (running, striking) possible?
CAPS (`train.py --caps 10`, the mean action's squared step-to-step change in the loss) had already cut
the foot-target dither ~60% and was on the ladder; this is the body-side half.

**Stretch reflex, untrained** (`SUMO_REFLEX`, the 1844.9M-ish run policy at H 0.587, 30 episodes a gate,
`runs/probe/human/diag/rx_*.txt`): tau += b x kp x (v_ref - qd 25 ms ago) on the legs, v_ref the
intended joint velocity through a 6 Hz low-pass. It cost every gate (goto_facing 0.47 -> 0.03 at 6 Hz,
0.27 at 3 Hz, walk_perturbed 0.40 -> 0.07 / 0.30) and made the joints jerkier. Toward rest (plain
delayed damping) it was about neutral.

**Spinal damping, untrained** (`SUMO_SPINAL`, `diag7.py`, `out/sp_*`): -b (qd - v_ref), b = c x kp at
effort, the -b qd half as MuJoCo joint damping (implicit, no delay), the b v_ref half a generalized
force. With v_ref the policy's smoothed intent it was a superhuman servo: b v_ref ran ~180 N m past the
muscles' 133, because the joints follow the intent only at correlation 0.48. It cost every gate. With v_ref the
joint's own speed through the 6 Hz low-pass (a passive high-pass damper, no energy in), it was about free at
c 0.015 and cost ~0.1 at c 0.03.

**Trained A/B** (5M each from 1844.9M, H 0.587 held, noise/4, caps 10; `runs/probe/open/make_arm.py`,
gates paired, `diag8.py`, `out/spAB_*`; the spinal arm judged with the layer on). Spinal (c 0.03 hp)
minus control: goto_opponent +0.20 (28 vs 8 flips, p 0.001), harder_perturbed -0.10 (3 vs 13, p 0.02),
goto_facing -0.18 (p 0.09), walk_perturbed -0.14 (p 0.12), crouch_walk -0.08, run and drills_advanced
+0.01. The dither fell 24-37% (all targets' mean-squared step change, goto_facing 0.0076 -> 0.0048,
walk_perturbed 0.0054 -> 0.0041, run 0.0044 -> 0.0034).

**Verdict.** A passive damper slows the quick corrective footsteps a shove needs as much as the
chatter, so the perturbed gates pay, and the smoother look isn't worth that. The control went on
(runs/ladder.log 2026-12-01 19:20). Both switches are removed; `git cherry-pick 03732f3` brings back
the code as tested (SUMO_REFLEX came in with 4617b37, and both go out together). Not tried: damping
that only acts above the policy's control rate (it chatters at 25 Hz, one control step), which would
leave a 5-10 Hz catch step alone.

## What keeps the run slow on the human body? (2026-12-03): the jog's own short strides

**Question.** At H 1.0 the run rung's own difficulties sat at ~0.3 and its gate at 0.00-0.03. Why do
its episodes fail at the difficulty they train at?

**Probes** (`runs/probe/run_h1/`, the humanized policy `runs/milestones/median/humanized/`, 24 seeds a
type from 100, training's dials and per-type difficulty; analysis scripts were scratch):
- How they fail: ramp 9 pass / 2 fell / 13 up but slow, stand 10 / 1 / 13, shikiri 8 / 2 / 14, walking
  5 / 8 / 11, running 11 / 10 / 3, lunge 2 / 16 / 6. The up-but-slow ones hold ~0.78 of the asked speed
  (needed 0.85-0.9) at asked tops of only 1.1-1.4 m/s.
- The head cost: -0.22 to -0.28 a step at every speed, as 2026-11-25 found; not the brake. (A windowed
  default for every rung was written and reverted before any training.)
- The policy asks for the speed: its walk command asks the gait for 1.01-1.04 x the asked speed in
  passing and slow episodes alike. The body follows 0.86-0.94 of it in passes, 0.74-0.77 in slow ones.
  Cadence is the same (3.2-3.8 footsteps a second); strides are shorter (0.26-0.31 m vs 0.31-0.34 m).
- Per touchdown, how far ahead of the pelvis the swing foot gets at its peak: the gait's plan, the
  policy's target (plan + its offset), after the human filter and slews, actual. The policy follows the
  plan within ~0.01 m; the foot lands 0.02-0.04 m short of its target in both groups. Only the plan
  differs (0.22-0.25 m slow vs 0.26-0.28 m passing), all of it the gait's landing correction
  (`place_gain` x (v_body - v), -0.03 in slow episodes, ~0 in passes): it lands the foot short to tip a
  slow body forward, and the body never speeds up. Hip height and jog share are alike in both.
- `stride_lead` in data/gait_params.json is 0.203 m/s (the code's default 1.0): past the walk, strides
  are sized for the body's own speed plus at most 0.2 m/s, so a slow body gets short strides.

**The scripted gait alone on the human body** (`walk_lab.py --eval --run`): 35/90 at H 0, 0/90 at H 1.0
(falls 1.6-4 s at every command). Each factor alone through the schedule, walk lab's 1 m/s, 2 m/s and
jog-stop on the 3x3 grid (H 0 through the schedule, which adds the 8 Hz target filter: 3/27): passive,
gains and damping each 0/27; the rest 2-6/27. Feet effort 0.9 / 1.0 doesn't help. The body holds
together only under the policy's control now, so tune_gait.py can't tune the jog on it.

**Tool.** `scripts/tune_gait_policy.py`: CMA-ES over tune_gait.py's JOG_SPACE, every candidate scored by
the frozen policy's run episodes (success + the hold's hips speed / asked). Deterministic but chaotic:
float-rounding the params flipped 1 of 4 episodes, so 60 episodes a candidate and `--validate` on fresh
seeds. Caveat from 2026-11-26 ("What holds the ramp"): every untrained change around this policy made it
worse, so a frozen policy favours today's gait; a winner wants a trained A/B before it is adopted.

## Why does goto_opponent launch from shikiri? (2026-12-04): the human body's open target slew

**Question.** After 40M steps on the run rung at H 1.0 (gate 0.01-0.03), goto_opponent was FORGOTTEN
every chunk (0.37-0.45 against 0.66), its wrestler shot up out of the shikiri crouch, stumbled, and never
used the directional gait. Why, and what would fix it?

**Directional gait.** goto_opponent's command was all zeros with no intent label, so nothing asked for
the walk. `SUMO_GOTO_WALK=S` (`stages.GotoOpponent` walk episodes: share S ask for the walk toward B
inside a 0.5 / 0.3 / 0.3 m/s ellipse once the hands are off the clay, with its intent label and gait
clock) was A/B'd (below) and lost.

**The launch** (full-shikiri starts, scratch scripts `rise_measure.py`, `rise_trace.py`, `pace_check.py`):
- Every policy tried, and a zero action, rises at 1.7-2.4 m/s and leaves the clay for ~24 steps. Their
  rise is "command the standing pose at once". On the old body the feet's 2.5 m/s target slew paced that
  into a rise; at H 1 `target_speed` is 15 m/s behind an 18 Hz filter, so the stand goes through at once.
- shikiri_rise's own gate at H 1 was 0.00, and 0.04 on the run rung's policy: learned on the old body,
  never retrained, rehearsed at ~5% on the run rung.
- Holding the feet's height targets to a track extending at most 0.7 m/s (scripted, no training) kept
  0.78 of rises up against 0.18 without.

**Fixes built** (switches recorded in `run_info.json` "switches", so `live.py` plays what training ran):
- Rise pace label (`Stage.rise_pace`, `SUMO_RISE_PACE=0.7`): for 1.5 s after a shikiri start, steps whose
  height targets outrun that track are labelled toward it (an imitation row, `pace_row`), weight 1.0.
- Early cut (`Stage.early_cut`, `SUMO_EARLY_CUT=1`, training only): shikiri_rise ends 3 s after hands off,
  pelvis >= 0.85 and slower than 0.2 m/s; goto_opponent 2 s after first touching B. A cut is a timeout,
  bootstrapped by the critic, so nothing is lost from the return; 25% run to max_time, judged episodes
  never cut. The height bar started at 0.95, but survivors stand at 0.87-0.95, so nothing was cut.
- `SUMO_GOTO_CAPTURE=1` (goto stages' capture switch), and the run rung rehearses shikiri_rise.

**shikiri_rise retrained at H 1** (`runs/probe/open/rise_h1.py`, `runs/median_rise`: shikiri_rise as its
own stage, every run-rung stage rehearsed, 3M chunks; cut from chunk 2, pace label from chunk 8 at weight
0.5, then 1.0 from 12). Gates:

| chunk | shikiri_rise | goto_opponent | stand_perturbed |
|---|---|---|---|
| 0 | 0.04 | 0.46 | 0.20 |
| 7 (no label) | 0.18 | 0.42 | 0.12 |
| 10 (label 0.5) | 0.24 | 0.52 | 0.10 |
| 13 (label 1.0) | 0.54 | 0.47 | 0.02 |
| 14 (end) | 0.40 | 0.36 | 0.02 |

At label weight 0.5 the launch only slowed 2.36 -> 2.17 m/s (up at 5 s 0.03 -> 0.33); at 1.0 the gate
roughly doubled. Its rehearsal success on the run rung since: 0.69-0.79 (training's noisy episodes).
stand_perturbed's gate fell 0.20 -> 0.02, but its rehearsal success had sat at 0.00-0.10 all through
the run rung before the retrain, so the 0.20 was mostly luck.

**Walk-command A/B** (`runs/probe/open/goto_walk_ab.py`, from the retrain's end, goto_opponent as its own
stage 5M steps, W0 as is, W1 `SUMO_GOTO_WALK=0.5`; paired gates, report `goto_walk_ab_report.txt`):
goto_opponent judged without the command (as bouts run it) W0 0.34, W1 0.29 (-0.05 +- 0.06, 13/18);
with the command 0.37 / 0.42; pooled over 10 stages W1 - W0 -0.016 +- 0.016 (p 0.38), drills_simple
-0.14, crouch_walk +0.14. The command didn't help, so W0 went on to the run rung (old run
`runs/median_run_v11`).

**Left open.** goto_opponent is no better than before (0.34 at the restart, against 0.66 when the run
rung started); the run gate stays at 0.00-0.02 at asked tops to 2.5 m/s (2026-12-03's short strides).

## Is the run rung paid to go past its plateau? (2026-12-04): no; a stretch-ask A/B

**Question.** The run gate sits at 0.00-0.02 with the ramp holding ~1.3 m/s against the gate's 2.5. Is
this the PPO (critic, KL, exploration) or what training asks for and pays?

**Read** (runs/_live/median_run's tb, 15M steps of the run rung at H 1.0-1.08, and its difficulty.json):
- The PPO is healthy: explained variance 0.95, value loss ~0.04 (normalized), approx KL 0.016 against the
  0.01 target (learning rate at its 1e-5 floor since ~1265M steps, the KL in band there), clip fraction 0.15.
- Exploration is pinned: every one of the 36 action dims sits at its `--noise-shrink 4` cap (std mean 0.12,
  entropy flat), so the entropy term and the gradient both push against it. The feet's target dims explore
  0.5-2 cm (std 0.008-0.045 x their 0.5 / 0.45 / 0.65 m reach); the walk command, std 0.27, is the only real
  stride exploration. At std 0.12 a KL step moves the mean ~4x less than at the old 0.48.
- **Training never asks past the plateau.** Every type's difficulty had slid to ~0.2-0.38, so with `--dials
  speed=0.2:0.6` the asked top is ~1.36 m/s (ramp, accel 1.3) to 1.46 (running starts), and the speed pay
  stops at the asked speed (`Run.task_reward`: `clamp(along, 0, v_now)`): ~80% of episodes pay nothing for
  going faster than ~1.4 m/s. Tracking is linear (half the asked speed earns half), so the slow, safe gait
  earns about half the most a step pays with almost no falls.

**Built.** `stages.Run.stretch_share` (`$SUMO_RUN_STRETCH=SHARE`, a stage switch, off by default; recorded in
run_info): that share of the ramp episodes training draws (never a forced type: evals and gates) ask
`stretch_top` 0.6 x the body's 100% (the gate's 2.5 m/s on the median) at the ramp's own accel dial, the speed
pay running on to that top. Their ep_type is "stretch", which the difficulty controller and the type teacher
skip. Off, no extra draw, so seeded episodes are as before.

**A/B** (`runs/probe/open/stretch_ab_run.ps1`, unattended: arms abS0 / abS1 at `SUMO_RUN_STRETCH=0.5` from
latest.zip, 5M each with the ladder's switches; `stretch_ab_gates.py` paired gates plus "ramp_easy", ramp
episodes only at the 2.5 m/s top but training's 1.3 m/s^2; `stretch_decide.py`, its rule fixed before the
results: S1 only if ramp_easy's hold speed rises >= 0.05 x the top with its success not down, the run gate not
down and the other stages pooled not significantly worse; the winner continues on the ladder). Results
(`runs/probe/open/stretch_ab_report.txt`, 2026-12-04 22:15): **no, S0 continued.** ramp_easy's hold speed
start 0.54 / S0 0.63 / S1 0.59 x the top (none succeeded: nothing holds 2.5 m/s yet); the run gate 0.02 / 0.04
/ 0.03; shikiri_rise 0.38 / 0.70 / 0.46 (S1 vs S0 3 / 15 flips); the other stages pooled S1 vs S0 48 / 64 flips,
p 0.16. Paying for speed the body doesn't reach yet didn't pull the hold up; plain training did (+0.09 x the
top in 5M). Ramp falls come at ~2.4 m/s asked whichever policy: the fast phase is where it breaks.

**Second A/B: tracking's shape (2026-12-05).** `Locomotion.track_power` (Run's `$SUMO_RUN_TRACK_POW=P`, a
stage switch, 1 = linear, off): short of the asked speed the paid tracking is (1 - shortfall / asked) ** P, so
at P 2 the plateau's ~0.55 of the asked speed pays 0.30 of tracking's 0.8 a step, not 0.55; above the asked
speed and sideways drift as before; info "track" stays linear, so gates compare. Off, rewards are identical
(checked). `runs/probe/open/trackpow_ab_run.ps1`: arms abT0 / abT1 (P 2), otherwise as the stretch A/B, same
gates, same decision rule (`trackpow_decide.py`). Results (`runs/probe/open/trackpow_ab_report.txt`, 2026-12-05
02:01): **T1 won, just.** ramp_easy's hold speed start 0.63 / T0 0.63 / T1 0.68 x the top (+0.052, the bar 0.05;
~1.69 m/s against 1.56), the run gate's hold 0.68 / 0.66 / 0.70, its success 0.01 / 0.02 / 0.02 (nothing holds 2.5
m/s yet); crouch_walk 0.27 / 0.33 / 0.53 (T1 vs T0 12 / 3 flips) but goto_opponent 0.14 / 0.36 / 0.20 (4 / 20; its
reward is untouched by the switch, so interference), pooled 57 / 59, p 0.93. The ladder continues on T1 with the
switch (ladder_switches.ps1 sets it). Watch goto_opponent's rehearsal.
After 50M more steps (2026-12-05 09:20): every run type's difficulty climbed (ramp 0.34 -> 0.54, asked
~1.39 -> 1.73 m/s; running 0.48 -> 0.66), but the gate didn't move (hold 0.68-0.74 x the top, success 0.02-0.05);
goto_opponent's rehearsal steady at ~0.33 (the gate's drop looks like noise).

**Third A/B: towed ramps (2026-12-05).** `Run.pull_spec` (`$SUMO_RUN_PULL="SHARE[,K[,FULL,GONE]]"`, off by
default): that share of training's ramps ask the gate's top (as a stretch ask) with Locomotion's pull on (strafe
trained with it): at the centre of mass toward a point running at the asked speed, growing with the lag (full at
0.4 m), never holding back, at most K x 0.07 x M g; full for FULL M steps of each training process, gone by GONE,
then no towed episodes, so a chunk's end and its gates are unhelped. ep_type "pulled" (controller and teacher skip
it); the critic sees the pull (privileged block, as a push). The assisted-overspeed idea (Yu, Turk & Liu 2018). This
is the kind of force `docs/hand_holds.md` "Don't: springs on the body" warns of; chosen anyway (the user, 2026-12-05):
a pull forward along the run can't be hung on the way an upright spring or a guide to a spot can, at 0.07 g it holds
up a ~4 degree lean at most, and the unhelped gates would show a towed gait. `runs/probe/open/pull_ab_run.ps1`:
arms abU0 / abU1 (`SUMO_RUN_PULL=0.5`, defaults 1, 2, 4), both with `SUMO_RUN_TRACK_POW=2`, same gates and rule
(`pull_decide.py`). Results (`runs/probe/open/pull_ab_report.txt`, 2026-12-05 11:33): **no, U0 continued.**
ramp_easy's hold start 0.707 / U0 0.695 / U1 0.704 x the top: towing didn't make it faster unhelped; the run gate
0.04 / 0.05 / 0.01 (U1 vs U0 0 / 4 flips). The other stages pooled went U1's way, 82 / 43 flips (p 0.001;
shikiri_rise 0.20 vs 0.48), but the pull touches only the run rung's towed ramps and U0 had slipped against the start
(43 / 61), so most of that reads as the spread between two 5M arms of the same recipe (the stretch A/B's shikiri_rise
swung 0.70 / 0.46 the other way): a rule judging rehearsals on one pair of arms is noisy. Three tries on the
plateau, and only squared tracking moved the hold (~+0.05 x the top, kept); the hold sits at ~0.70 x 2.49 m/s with
falls at the 2.4-2.5 m/s asked top. Next: watch the gate's ramp failures (gate_replays.py) to see what breaks there.

**What breaks at 2.5 m/s (2026-12-05, `gate_replays.py --stage run` on a copy of latest, 30 ramp episodes, 5 bodies;
pelvis traces from the replays).** None pass; 12 fall, 18 are too slow. Two separate gaps:
- *The launch.* The gate asks 0 -> 2.49 m/s at 3 m/s^2 (top at 0.83 s); the body averages 1.1 m/s at 0.75 s and
  1.4 at 1 s (~1.4 m/s^2), reaching its cruise ~1.5 s into the 3 s hold. With `ramp_ok` 0.9 (a 2.24 m/s mean over
  the hold) even a perfect 2.5 cruise after that launch would fail.
- *The cruise.* It settles at ~1.9-2.1 m/s (mean over the hold). Almost every episode touches 2.4-3.0 m/s at some
  point, but the stills (median 01, side) show how: short shuffling steps with heavy foot slides, then the trunk folds
  forward (chest-pelvis lean 20 -> 55-76 deg), the trailing leg stays behind and the speed comes from the dive; the
  falls are that. Cadence ~3.2 footsteps/s, the gait's jog (`period_jog` 0.645 s: 3.1/s), at ~0.6 m a footstep; 2.5
  m/s at that cadence needs ~0.8 m (the gait asks steps for body speed + `stride_lead` 0.53, ~0.78 m at 1.9 m/s).
  The feet's target slew (`RUN_FOOT_SPEED` 20 m/s) isn't what limits it. So the steps fall short of the gait's, and
  when the body goes faster the feet don't get out in front: speed past ~2 m/s is a fall in progress, as the user's
  hunch had it.
- *Asked, not reached.* The reach rows (the asked foot targets, 173 touchdowns in the 30 replays): the asked step at
  touchdown is 0.52 m and the landed one 0.57; the feet land where they're asked, a little past. Split live (the gate's
  ramp, 4 per eval body, 145 touchdowns past 1.2 s, the same snapshot): the gait puts the swing foot's target 0.35 m
  ahead of the hips, the policy's own offset takes 0.10 m off that on every body (0.24 asked, 0.31 landed), and its
  walk command sits at 2.00 (p10-p90 1.91-2.12; the gait reads it as ~2.0 m/s) while the intent label asks 2.33 for the
  2.46 m/s top (`Gait.command_for`; no clip: the space runs to 4). So the policy itself asks for the shorter stride
  through both channels it has, and the legs deliver it. The feet's target dims explore almost nothing (`--noise-shrink
  4` caps: std 0.8-4.5 cm), the walk command std 0.27.
- *Forcing the stride (`runs/probe/open/stride_force.py`, the gate's ramps, 12 per eval body, paired seeds).*
  As the policy: 0 pass, 50% fall, hold 0.63 x top, step 0.61 m, command 2.04. Walk command forced to the label
  (2.33): hold 0.63, step 0.62, falls 62% (15 new falls, 8 avoided): the asked command doesn't lengthen the
  footsteps (the gait sizes them by the body's speed plus `stride_lead`), it only costs falls. The feet's forward
  offsets zeroed (the gait's spot): step 0.36, hold 0.32, falls 68%; with the command too, 70%. So the policy's foot
  offsets are not a mere pull-back: the gait alone doesn't run this body (as "the scripted gait alone no longer
  stands"), the run is the policy's own foot placement, and that is the channel exploring 1-4 cm. The towed grid
  (the user, 2026-12-05) had two episodes with visibly longer, steady strides (tall_light 2, median 1), so longer
  ones are within its reach. Next by this reading: more exploration on the feet's target dims for the run rung.

**Fourth A/B: the feet's target noise x 3 (2026-12-05 14:26).** `$SUMO_NOISE_FEET=K` (train.py `_noise_feet`):
the noise cap on the six feet target dims raised by ln K and their std lifted to it (forward std 1.4 -> 4.1 cm of
placement), on every worker (one policy std; the rehearsed stages too). `runs/probe/open/feetnoise_ab_run.ps1`: arms
abF0 / abF1 (K 3), both with squared tracking, the same gates and rule. The lessons of this whole investigation, as a
method for the next gait: `docs/gait_exploration.md`.
**Result: F0** (decided unattended 15:47, `runs/probe/open/feetnoise_ab_report.txt`). ramp_easy's hold 0.695 (F0) vs
0.714 (F1) x top, +0.02 against the +0.05 asked; the run gate 0.05 / 0.05, hold 0.754 / 0.735; the other stages pooled
46 vs 70 flips against F1 (p 0.03: goto_opponent 0.32 -> 0.16, walk_perturbed 0.80 -> 0.66, shikiri_rise up 0.30 ->
0.44). Three times the feet's exploration didn't find longer footsteps in 5M and cost the rehearsed walks. Not applied.
F0 came out identical to the noise-cap A/B's N0 in every gate number (the same start, recipe and seeds): training here
is deterministic, so a control arm from the same start can be reused rather than trained again, and the spread between
arms is a chaotic divergence from any change, not seed noise.

**What holds the launch back (2026-12-05, `runs/probe/open/launch_probe.py` on a copy of latest, the gate's ramps, 12
per eval body: 28 from standing, 32 from shikiri; every control step of the first 2 s).** The tachiai is what the run is
for, so the launch is the point, not a gate detail to ease. It is asked, not limited:
- *Not the muscles, not the floor.* Leg joints' strain (mean torque over the muscle's capacity now) sits at 0.3-0.6
  through the launch, never near 1; the feet's effort at 0.9-1.0; the ground's horizontal force is 0.1-0.2 of the
  vertical (friction far off). From shikiri the first 0.1 s reaches ~5 m/s^2 (vertical force 2.4 mg, strain 0.6-0.8):
  the body can push.
- *The posture.* Standing starts: the CoM leads the centre of pressure by only 0.08-0.2 of its height over the first
  second, and the acceleration follows it (a ~ g x lead / height: 1-2 m/s^2; 3 m/s^2 needs ~0.3). The chest-pelvis
  lean is ~0 for 0.4 s and grows with the speed (to 20 deg at 1.2 s), the opposite of a sprint start, which leans
  most while speeding up. From shikiri: a burst to 0.8 m/s in 0.1 s, then the body stands up (lean 63 -> 30 deg) and
  the speed stalls at ~0.8 m/s for half a second: the rise from the crouch throws the tachiai's momentum away.
- *The footsteps.* Standing: the 1st at 0.25 s and 5 cm (a weight shift), the 2nd at 0.70 s (0.29 m), then 0.5-0.7 m
  at ~0.35 s apart, the walk's rhythm. From the 3rd the feet land 0.13-0.28 m ahead of the CoM, braking while it
  should be driving; a sprint start lands them under or behind it.
- *The gait asks for exactly this.* Its foot spot is 0.15-0.29 m ahead of the CoM from the 2nd footstep on, its period
  is the walk's (0.78 s a stride) until the body's speed nears `v_jog`, and its lean comes in by the body's speed
  (`lean_run`). Every part of the gait is indexed by how fast the body goes now, so at the start of a launch it asks
  for an upright walk with the feet out in front, and the policy is paid to follow it (the gait clock's terms,
  `guide_weight` 0.5 past the walk's speed, the intent label). The policy already sets its feet 0.05-0.15 m further
  back than the gait asks (the "pull-back" read earlier as timid is the right way for a launch), but not enough.
  So the gait has no launch: nothing in it asks for the lean, the quick short footsteps under the CoM, or staying low
  out of shikiri that a fast start needs.

**Fifth A/B: the gait's launch phase (2026-12-05 18:23).** Built from the reading above (gait.py `launch_gap`
and its params, docs/running.md "The launch phase"): while the command asks for more speed than the body has,
the gait blends in a quicker cadence (0.5 s strides), 8 cm more crouch and both feet 12 cm further back, the
gait's own command rising at 6 /s rather than 2. Untrained, standing starts reached 1.85 m/s at 1.2 s against
1.58 at the same falls, and shikiri starts fell more (0.78-0.84 vs 0.66). Arms abL0 / abL1
(`runs/probe/open/launch_ab_run.ps1`), rule fixed beforehand (`launch_decide.py`): L1 only if the run gate's
ramp hold speed (after its 3 m/s^2 rise) is up >= 0.04 x the top, the gate's success not down and the other
stages pooled not significantly worse; the launch probe runs on both arms for the record.

Result (19:39): **L0**, not faster at the gate. Run gate ramp hold 0.738 (L0) vs 0.743 (L1) x the top, success
0.03 both; ramp_easy hold 0.719 vs 0.713. The start snapshot held 0.803, so 5M more training lowered the gate's hold
in both arms. Other stages pooled L1 vs L0 73 vs 54 flips (p 0.11): shikiri_rise 0.06 -> 0.32 and recover +0.13,
walk_perturbed -0.16 and crouch_walk -0.08, the arm-to-arm spread this page warns of. The launch probe (60 gate ramps
per arm, each on its own gait):

| arm | start | fell | v@0.5 | v@0.85 | v@1.2 | v@1.8 | hold |
|---|---|---|---|---|---|---|---|
| L0 | stand | 0.29 | 0.57 | 1.07 | 1.61 | 1.85 | 0.48 |
| L1 | stand | 0.39 | 0.53 | 0.85 | 1.84 | 1.99 | 0.45 |
| L0 | shikiri | 0.44 | 0.71 | 1.03 | 1.48 | 1.43 | 0.38 |
| L1 | shikiri | 0.78 | 0.99 | 0.96 | 1.40 | 1.91 | 0.16 |

Training kept the untrained picture: the launch gait is faster from 1.2 s on but no faster in the first second (the
gate's 3 m/s^2 is 1.5 m/s at 0.5 s), and 5M steps didn't teach the policy to keep its feet from shikiri (fell 0.78 vs
0.44). Quicker steps, lower hips and feet set back don't by themselves make the early push harder; what the first
half second lacks is still the CoM's lead over the feet.

**The acceleration lean, untrained (2026-12-05 20:30).** A lean sized to the asked acceleration (atan(a/g) on trunk and
pelvis, feet back by height x a / g; docs/running.md "The acceleration lean" has the table). Feet back: speed at 1.2 s
1.54 -> 1.86 m/s, standing falls 0.18 -> 0.71; trunk alone no faster, falls 0.32; all at half 0.54; none moved the
speed at 0.5 s. Not A/B'd: far more harm untrained than the launch phase, which lost trained.

### Why does the lunge stall? (2026-12-05)

The run rung's lunge (a race from shikiri to a finish line; its success wants 0.375 x k m by 0.5 s, a held 3 m/s^2) is
the drill for the launch, but its training difficulty has sat at 0.27-0.39 for ~1.3B steps (now 0.273: 0.175 m by
0.5 s and a top of 0.31 of the Froude speed asked) while every other run type climbed past 0.4.
`runs/probe/open/lunge_probe.py MODEL train|gate N` runs lunges as training runs them (the rung's dials, the lunge's own
dial values, randomized bodies) or as the gate does, and splits each episode's outcome, checks and pay. On the policy of
20:27 (120 training lunges, 60 gate):

| outcome (training) | share | ends at | return | head cost | launch pay | paid back | bonus |
|---|---|---|---|---|---|---|---|
| success | 34% | 2.8 s | +14 | -44 | +33 | 0 | +30 |
| fell before the line | 41% | 1.55 s | -49 | -28 | +18 | -26 | 0 |
| out of the ring before the line | 16% | 2.6 s | -85 | -43 | +32 | -59 | 0 |
| finished, a check failed (d05 short) | 9% | 3.4 s | +12 | -49 | +37 | 0 | +30 |

- **The launch isn't what fails at training difficulty.** 80% cover the asked 0.18 m by 0.5 s (mean 0.24). Falls and
  outs (57%) hold success at 0.34, under what the difficulty controller needs to climb.
- **The policy has one launch, whatever is asked.** 0.24 m by 0.5 s asked 1.29 m/s, 0.25 m asked 2.5 m/s (the gate needs
  0.386); the speed in the first 0.5 s is the same to the cm/s. At the gate 67% fall and none pass.
- **The finish line is a trap for a running finish.** The out-of-ring lunges were within 0-0.5 m of the line, a foot's
  site at 2.13-2.25 m from the centre (the ring 2.27 m; the toe reaches past it), hips drifting 0.4-1.7 m sideways
  off the lunge's line. `lunge_margin` (0.35 m inside the bales) is less than a running foot reaches ahead of the
  hips, and the sideways drift shrinks it further. It's the worst outcome (-85): the launch pay comes back grown by
  1 / gamma per step, and the longer and faster the run, the likelier.
- **The head cost is a flat time tax.** `Stage.posture_terms` "head" ((head acc / 5 m/s^2)^2, capped at 4, x 0.1) costs
  ~-15/s through every lunge, about all the launch pay. Over the run's ramp, walking and stand episodes
  (`runs/probe/open/head_speed.py`) it's -0.19 a step standing still (29% of steps at its cap), -0.28 to -0.31 from
  0.3 to 2.2 m/s, -0.37 past 2.2 (79% at the cap): the measure's floor is already near the cap, so it says little about
  the head and taxes time, a little more at speed. drills_simple met the same in 2026-11 and got `head_window` /
  `head_allow` (sustained jitter only); the run has neither.

**Next, by this reading.** A tracking kernel that pays little for being slow; noise /2 or pink noise judged
trained (`--noise-beta` was only judged untrained, where more noise always falls more); shoves from behind in
the ramp hold, or ramps from a running start at the plateau speed, so slowness is the risky choice.

## The run's plateau: what isn't it? (2026-12-06)

The run gate had held at 0.02-0.05 for three days, ramp_hold_fr at 0.72-0.75 since 2026-12-05 11:00 (the gate needs
0.9, and a 3 m/s^2 launch where the body manages ~1.4). One night of CPU spent ruling things out. Scripts are in
`runs/probe/open/` (A/B arms via `make_arm.py`, gates paired by episode, McNemar on the pooled flips).

### Is the gait's trunk helper holding the run back? No

`Gait.step` doesn't only add to the foot targets. It also leans the pelvis (`pelvis_pitch_offset`) and the gaze,
adds the upright helper to the head target (row 4), and feeds `tau_ff`: `support_torque` plus `torso_torque`, a PD
on the pelvis pitch (mostly the policy's own `w.pelvis_pitch`) with K = `torso_kp*` x weight x pelvis height, through
the stance hips, added after the joint PD and before the muscles clip to capacity.

**Measured over the run gate's ramp episodes** (48 episodes, the 2026-12-05 policy):

- The torso helper asks the stance hip flexors for ~840-890 Nm against ~265 Nm of capacity, past it 77-79% of the
  time while running. The PD's own ask is ~470-590 Nm.
- It fights the PD on about half the steps.
- The pelvis is commanded to -27 deg and sits at -12 to -15.
- The upright helper's head offset is at its cap 52-61% of the time.

So the helper saturates the stance hips.

**Softening it, untrained**, made no difference to speed. Every setting reached the same speeds: accel 1.16-1.23 m/s
against 1.88 asked, cruise ~1.95. Fall counts moved within noise.

| setting | ramp fell / 48 | hold_fr | hip torque past capacity (running) |
|---|---|---|---|
| now | 23 | 0.746 | 77% |
| `torso_kp_jog` 0.92 | 17 | 0.664 | 50-55% |
| `torso_kp_jog` 0.3 | 29 | 0.619 | 28-40% |
| `torso_kd` 0.5 | 20 | 0.699 | 42-44% |

**Trained, as a 5M A/B** (abH0 now, abH1 `SUMO_GAIT_SET=torso_kp_jog=0.92`; `torso_ab_report.txt`):

- Run gate: 0.03 against 0.05.
- ramp_hold_fr: 0.728 against 0.700. Not faster.
- H1 won the pooled harm guard, 76 against 52 flips (p 0.04): shikiri_rise +0.20, crouch_walk +0.14, stand_perturbed
  +0.10.

The rule picked H0. The user promoted H1 by hand (2026-12-06 00:17; `ladder_switches.ps1` sets the GAIT_SET).

### Is it interference, plasticity, or the head cost? None of them (round 1)

Four 5M arms from one start, all with the softer helper (`night1_run.ps1`, `night1_report.txt`):

| arm | change | run gate | ramp_hold_fr | top_hold_fr |
|---|---|---|---|---|
| R0 | control | 0.06 | 0.745 | 0.654 |
| R1 | run only: no rehearsal, no anchor | 0.06 | 0.746 | 0.655 |
| R2 | `--reset-stuck` | 0.04 | 0.761 | 0.687 |
| R3 | `SUMO_RUN_HEAD=1.5,2.0`: the head cost on sustained jitter only | 0.05 | 0.739 | 0.660 |

The start was 0.04 / 0.746.

- **Not interference.** R1, with nothing rehearsed, is the run rung's ceiling without the other stages pulling, and it
  matched the control on every run number (while crouch_walk lost 0.16).
- **Not plasticity loss.** Reviving stuck units each chunk (R2) moved nothing past noise, as in docs/capacity.md.
- **Not the head cost's time tax.** R3 didn't speed up.
- R2 and R3 won the pooled harm guards against R0: 80/52 (p 0.02) and 79/39 (p < 0.001). Most of that is goto_opponent,
  where the control fell 0.21 below the start: an unlucky control more than a gain.

### Why the mocap stride label was dropped

The plan was a label from the running clips' strides. It was set aside before it was built. The open-loop clip guide
(docs/running.md) fell on every body within ~2 s, and a walk_guide reference was tried and removed earlier, so
imitating clip strides isn't a stable thing to label toward.

### The lunge's finish line, untrained

`SUMO_RUN_LUNGE=MARGIN` (`Run.lunge_margin_set`, a stage switch, off by default) moves the lunge's finish line in from
the bales. It changes the gate's line too, so A/Bs judge every arm at the stage's 0.35. Training lunges
(`lunge_probe_tag.py`, 120 each, the live policy):

| margin | success | time up before the line | ring-out payback | return |
|---|---|---|---|---|
| 0.35 m | 0.53 | 22 | -13.5 | -10.6 |
| 0.8 m | 0.67 | 2 | -4.0 | +3.8 |

The head cost (-39 to -41 a lunge) still outweighs the launch pay (+27 to +31).

### Round 2: the head window helps the other stages, not the run

Three 12M arms from the live latest.zip (`night2_run.ps1`, gates `night2_gates.py`, which also judges the run's lunge
episodes alone; `night2_report.txt`):

| arm | change | run gate | ramp_hold_fr | lunge d05 (needs 0.386) | lunge cross_v |
|---|---|---|---|---|---|
| start | | 0.04 | 0.740 | 0.190 | 1.93 |
| S0 | control | 0.06 | 0.752 | 0.191 | 1.98 |
| S1 | `SUMO_RUN_HEAD=1.5,2.0` | 0.04 | 0.738 | 0.186 | 2.09 |
| S2 | S1 plus `SUMO_RUN_LUNGE=0.8` | 0.05 | 0.742 | 0.193 | 2.07 |

- **12M moved no run number.** The launch (0.19 m by 0.5 s, half the gate's) and the ramp hold are where they were.
  The lunge's training finish line didn't move the gate's lunges either.
- **The head window wins the harm guard again.** S1 beat S0 on the pooled flips, 78 against 46 (p 0.005): shikiri_rise
  0.70 against 0.28 (21 flips to 0), walk_perturbed +0.14, goto_opponent +0.08. Round 1's R3 also won (79/39). That's
  two rounds out of two.
- **The lunge line cost that back.** S2 lost to S1, 45 against 82 (p 0.001).

**Reading.** Nothing tried overnight changes how fast the body launches or holds speed: the gait's trunk helper,
interference, stuck units, the head cost and the lunge's finish line. What's left is the body and its gait at speed:
"short quick steps" (2026-11-26) and the jog's short strides (2026-12-03). The head window was promoted for its own sake
(abS1 into the live run by hand, 2026-12-06 09:21; `ladder_switches.ps1` sets `SUMO_RUN_HEAD=1.5,2.0`).

## Re-reading the run A/Bs for behaviour (2026-12-06)

Every run A/B since 2026-12-04 was read again with `docs/ab_testing.md` (removed 2026-12-28 for `docs/trials.md`; `git show 05f2e61:docs/ab_testing.md`)'s phase 1 question: did the change move the
behaviour it aimed at, whatever it cost the other stages? Two readings, both from data already on disk.

**The hold speed per eval body** (`runs/probe/open/perbody_reread.py`: arm minus control, each of the 5 eval bodies,
mean +- se, bodies up). `ramp_hold_fr` averages each episode's hold steps while it is still up, so a fall doesn't pull it
down. The arm-to-arm spread of changes that did nothing (night rounds, pull, torso, launch) is about +-0.015 on
ramp_easy and +-0.02 on the run gate. That is the null to beat, not the per-body se, which only measures the eval.

| A/B | ramp_easy hold | run gate hold | read |
|---|---|---|---|
| tracking power 2 (T1, kept) | +0.052 +- 0.017 (4/5) | +0.045 +- 0.024 (4/5) | real, ~3 x the null |
| **free elbow 45 deg (E1, not kept)** | (not run) | **+0.048 +- 0.016 (4/5)** | as big as T1; judged only on elbow bend |
| feet noise x3 (F1) | +0.019 +- 0.004 (5/5) | -0.019 +- 0.026 | small, near the null |
| towed ramps (U1) | +0.010 +- 0.019 | -0.023 +- 0.021 | nothing |
| launch phase (L1) | -0.005 +- 0.013 | +0.005 +- 0.003 | nothing on the hold (see below) |
| stretch asks (S1) | -0.042 +- 0.014 (0/5) | -0.019 +- 0.031 | slower |
| head window (R3 / night 2 S1, promoted) | -0.037 +- 0.011 (0/5) / -0.015 +- 0.007 (1/5) | -0.007 / -0.016 | slower, twice |

E1 vs its own start: 0.730 -> 0.765 at the run gate, E0 0.716. The elbow cost's free angle may have let the arms swing in
the run; lock_check's median bend didn't move, so whatever changed isn't the elbows' resting bend. Not measured yet.

**The launch phase from shikiri** (`runs/probe/launch/arm_abL0|L1/results.json`, 32 shikiri ramps each): the pelvis's
distance at 0.5 s, all / upright episodes only: L0 0.343 / 0.331 m, L1 0.376 / 0.379 m (the lunge asks 0.386). The
upright ones gained too, so it isn't a dive. Falls 14 -> 25 of 32, at a median 1.3 s, after the launch, where the gait's
launch phase hands over to the cruise. The launch A/B was judged on the ramp's hold speed, which the launch phase barely
touches. Read for its own behaviour, it made the early launch faster and cost falls in the handover, the pattern phase 3
exists for.

**Candidates for re-evaluation, most promising first:**
1. **The free elbow (`SUMO_ELBOW_BEND=45`) for run speed.** The largest unexplained gain on file, as big as the one change
   kept, and a switch to turn on. Phase 1: run-only arms, ramp_easy at 30 episodes per body, and a probe of the arms' swing
   (shoulder and elbow range over a stride) to find what changed.
2. **The launch phase (L1's `SUMO_GAIT_SET`) for the lunge.** Phase 1 on the lunge and shikiri ramps: the lunge's d05 and the
   distance at 0.5 / 1.0 s, falls recorded and not judged, 10-15M steps, since its falls are the handover it has to learn.
3. **The acceleration lean, trained.** Never trained: untrained, feet back sped the 1.2 s speed 1.54 -> 1.86 m/s and fell
   0.18 -> 0.71, which is what untrained changes do here. Phase 1, perhaps at half strength (all at half: falls 0.54).
4. **Tracking power 3.** P 2 is the one kept speed gain; the dose above it is untried and is one switch value.
5. **Feet noise x3, longer.** Consistent across bodies but near the null; an exploration change may need longer than 5M
   to show. A stride-length probe would say more than the hold. The pair N0 / F1 is exact (N0 = F0 bit for bit).

Not worth another run as they were: towed ramps (unhelped, nothing), stretch asks (slower), the lunge's finish line,
`--reset-stuck`, run-only training, the softer trunk helper (no speed either way). The head window, promoted for the other
stages, made the ramp hold slower in both rounds (-0.037, -0.015). Small, but in the wrong direction for the run.

**Phase 1 result, the free elbow (2026-12-06, `runs/ab_queue/elbow45_run`):** failed. Run-only 5M arms from the
same snapshot: ramp_easy hold 0.724 (e) vs 0.743 (c) x top, 2/5 bodies up (the rule asked +0.03 on 4/5); run gate
hold 0.752 vs 0.751; median elbow bend on the run 24.9 vs 25.2 deg. The switch reached the arm (run_info) but neither
bent the elbows nor sped the run, so E1's +0.048 was the arm-to-arm spread.

**Phase 1 result, the launch phase (2026-12-06, `runs/ab_queue/launch_lunge`):** failed. Run-only 10M arms from the
same snapshot: lunge distance by 0.5 s 0.143 m (l) vs 0.195 m (c), 1/5 bodies up (the rule asked +0.02 m on 4/5);
lunge speed at the cross 1.90 vs 2.08 m/s; shikiri ramp hold 0.569 vs 0.600 x top; run gate hold 0.736 vs 0.762,
success 0.04 vs 0.06. Untrained, the launch gait covered more ground from shikiri (0.376 vs 0.343 m); trained, it
lunged slower. Its lunges failed 90-95% of the time through training, so the lunge difficulty slid (0.31 -> 0.27
against the control's 0.35 -> 0.31) and the policy learned to survive the handover to the cruise rather than to push.

**Phase 1 result, tracking power 3 (2026-12-06, `runs/ab_queue/trackpow3_run`):** failed narrowly. Run-only 5M arms:
ramp_easy hold 0.770 (p) vs 0.743 (c) x top, +0.027 on 5/5 bodies (+0.010 to +0.060; the rule asked +0.03 on 4/5);
run gate hold +0.004; the speed probe's footsteps (1.2-2.0 s, gate ramps) 0.597 vs 0.557 m, longer on 5/5 bodies;
launch speed 1.28 vs 1.26 m/s; falls 0.45 both. The control matched the elbow A/B's control (0.743) exactly: same
snapshot, same recipe, so training stays deterministic and a shared control can be reused. The closest miss so far, and
the only change that lengthened the footsteps.

**Phase 1 result, the acceleration lean trained (2026-12-06, `runs/ab_queue/accel_lean_run`):** failed. Run-only 10M
arms, half strength: launch speed (0.85-1.2 s, gate ramps) 1.316 (a) vs 1.292 (c) m/s, +0.022 with 3/5 bodies up
(giant -0.09, tall_light -0.05; the rule asked +0.10 on 4/5); footsteps 0.617 vs 0.560 m; falls 0.41 vs 0.34;
ramp_easy hold -0.015; run gate hold 0.721 vs 0.762. Untrained it gained +0.22 m/s at 1.2 s; trained, the policy
gave most of it back, as with the launch phase. Its 10M control matched the launch A/B's (run gate hold 0.762).

**Phase 1 result, feet noise x 3 at 10M (2026-12-06, `runs/ab_queue/feet_noise_run`):** failed on its own measure.
Footsteps (1.2-2.0 s, gate ramps) 0.595 (f) vs 0.560 (c) m, but longer on only 2/5 bodies (giant +0.21, median +0.07,
the rest -0.04 to 0; the rule asked +0.03 m on 4/5). Yet ramp_easy hold was up +0.029 x top on 5/5 (+0.001 to +0.059),
as big as tracking power 3's: the cruise got faster without the footsteps the rule looked for. Falls 0.45 vs 0.34,
launch speed even, run gate hold 0.747 vs 0.762. Training dipped early (ramp difficulty 0.52 -> 0.42) and recovered to
0.50-0.54 by 7.5M. Its control is the lean A/B's (same 10M recipe, identical numbers).

**Phase 1 rerun, tracking power 3 at 10M (2026-12-06, `runs/ab_queue/trackpow3_10m`):** failed again, narrowly: ramp_easy hold 0.758 (p) vs 0.733 (c), +0.024 x top, up on 4/5 bodies (the rule asked +0.03 on 4/5). At 5M it was +0.027 on 5/5, so twice the training didn't grow the gain. Elsewhere the same direction: run gate hold 0.793 vs 0.762 (+0.032), launch speed 1.321 vs 1.292 m/s, footsteps 0.603 vs 0.560 m, but falls 0.41 vs 0.34 (probe) and gate success 0.05 vs 0.06. A steady small speed gain bought with more falls; not promoted.

**Overnight queue (2026-12-06, the user's call).** Power 3 and the feet's noise x 3 each missed phase 1 twice by a
little, in the same direction both times, so they go to phase 2 together (`pow3_feet_cost`: 5M full-recipe arms, a
rule that only guards against the pair being slower together or harming the other stages, then 4 chunks' probation).
Behind it, three phase 1 A/Bs aimed at the launch, which alone fails the run gate (3 m/s^2 asked, ~1.4 reached).
Training's ramps rise at the accel dial on the shared difficulty, ~1.85 m/s^2 at ramp difficulty 0.54 (not 1.3: that
was ramp_easy's setting), so the gate's 3 m/s^2 launch is seldom asked. New switches in `stages.Run`, off by default:
`SUMO_RUN_SPRINT=SHARE[,ACCEL]` (sprint ramps: the gate's accel to the ramp's own top), `SUMO_RUN_ACCEL_PAY=K` (while
a ramp's ask rises, K x the hips' speed paid up to the top, and no tracking mark-down for running ahead) and
`SUMO_RUN_LUNGE_PULL=SHARE[,K[,FULL,GONE[,WINDOW]]]` (towed lunges: a pull toward a pacer at 3 m/s^2 for the first
1.2 s, K x 0.07 g, faded out per process). Each 5M, run-only, judged on the unhelped launch speed: +0.10 m/s on 4/5
bodies, as the acceleration lean was. Each pass queues its phase 2 (5M full recipe, launch +0.05 m/s on 3/5, no harm) and probation right after it.

**Overnight results (2026-12-07, `runs/ab_queue/`).**
- *Power 3 + feet noise x 3, phase 2:* promoted. ramp_easy hold +0.031 x top on 5/5 bodies (the two together beat either
  alone); other stages pooled 59 / 59. Launch speed 1.300 vs 1.236 m/s, falls 0.47 vs 0.26 (speed probe). Probation
  (4 chunks): KEPT, hold +0.082 over the rollback point; the other stages pooled 51 gained / 77 lost (p 0.027, under the
  rule's 0.01 bar, but the direction to watch). Live run archived before it as `runs/median_run_v20`.
- On the new base the run gate stood at 0.12 success / 0.816 hold (control arms), from 0.06 / 0.762 the day before.
- *Sprint ramps:* fail. Launch -0.016 m/s (2/5), ramp_easy hold -0.064.
- *Launch pay x 2:* fail, the closest. Launch +0.063 m/s (3/5: tall_light +0.20, short_heavy +0.12, giant +0.10, median
  -0.08, tiny -0.02), falls 0.42 vs 0.56, but ramp_easy hold -0.037 and gate success 0.07 vs 0.12.
- *Towed lunges:* fail. Launch -0.032 m/s (2/5), hold -0.037: as with towed ramps, the help didn't carry over.

**Why launch pay helped only some bodies (2026-12-07, `runs/probe/open/launch_compare.py` on `launch_probe.py` runs of
the accel_pay arms, `runs/probe/launch/accelpay_c|p`, the gate's ramps, 30 per body, same seeds).**
- The launch speed is the CoM's forward lead over the centre of pressure (per height, 0.2-1.0 s): per episode the
  change in launch speed follows the change in lead at r = 0.82 (142 pairs). Where the pay sped the launch it leaned the
  body further ahead: tall_light lead +0.045 +- 0.010, speed +0.20 +- 0.07 m/s; short_heavy +0.021, +0.12 +- 0.05;
  giant +0.016, +0.10 +- 0.07. On median and tiny it leaned a little less (-0.015, -0.008) and was slower (-0.08 +- 0.05,
  -0.02 +- 0.04), but fell far less (median 0.50 -> 0.23, tiny 0.57 -> 0.40): there it bought staying up, not speed.
- In the control, more lead fell more (lead terciles: falls 0.48 / 0.56 / 0.64); with the pay the top tercile fell 0.38.
  The pay taught leaning further without falling as much, unevenly by body.
- Cadence didn't move: ~2.9 touchdowns in the first 1.2 s on every body, both arms (the gait clock's jog rhythm). The
  gains came only through longer footsteps (tall_light 0.26 -> 0.36 m, short_heavy 0.31 -> 0.38, giant 0.22 -> 0.29).
- The muscles aren't the limit: mean strain per leg joint 0.35-0.5 over the launch.
- Read with care: one pair of arms, and a change sets off a chaotic divergence between arms; the per-body split may
  partly be this pair's, not the bodies'.

**Forcing a quicker launch cadence (2026-12-07, `runs/probe/open/cadence_run.sh`: the live policy untrained, the gait's
launch blend with only its cadence changed, `launch_gap=0.8,launch_until=1.8,cmd_rate_launch=2,period_launch=P`, the
gate's ramps, 30 per body, same seeds; `runs/probe/launch/cad_*`).** It doesn't speed the launch. Touchdowns in the first
1.2 s rose with the cadence (2.7 -> 3.5 / 3.8 / 4.4 at P 0.55 / 0.48 / 0.42, against the jog's 0.645), but footsteps
shortened more than that (0.32 -> 0.29 / 0.24 / 0.19 m), the CoM's lead fell, and the launch got slower on every body,
the more so the quicker (all bodies -0.03 to -0.31 m/s). It was steadier: standing starts fell 0.30-0.32 against 0.52,
and their hold rose 0.355 -> 0.55-0.58. Untrained, the policy's foot offsets are tuned to the jog rhythm, so this is weak
evidence against cadence trained; but with launch pay's result it points one way: the launch is as fast as the CoM leads
the feet, and a quicker cadence by itself pulls the feet under the body and the lead back.

**Launch pay, phase 2 (2026-12-07, `runs/ab_queue/accel_pay_run_cost`, the user's call after phase 1's near miss):**
failed, clearly. On the full recipe the launch was slower, not faster: -0.070 m/s, 0/5 bodies up (tiny -0.22, tall_light
-0.08, the rest -0.03 to 0), falls 0.45 vs 0.37 (speed probe), run gate success 0.06 vs 0.09; the other stages even (58 /
57). Phase 1's lean-for-speed on three bodies didn't survive rehearsal. Not promoted.

## The run rung's review: pinned at today's level (2026-12-07)

After ~1.37B steps the run gate (2.5 m/s, 3 m/s^2) sat at 0.02-0.12. Progress since the rung began: the hold at 2.5 m/s
asked 1.18-1.35 -> ~1.96 m/s (footsteps 0.4 -> 0.6 m); the lunge's 0.5 s distance 0.11 -> 0.27 (mid-humanization) ->
0.20 m now, 0.386 asked. Today's policy judged at candidate gates (`runs/probe/run_plateau/gate_at.py`, 30 a body):

| speed / accel / lunge (checks) | mean | worst body | lunge type |
|---|---|---|---|
| 0.6 / 3.0 / 0.375 (as it was) | 0.07 | 0.03 | 0.00 |
| 0.45 / 1.8 / 0.20 | 0.61 | 0.46 giant | 0.25 |
| 0.45 / 1.8 / 0.15, line 0.7 x top, 0.6 m in | 0.64 | 0.48 short_heavy | 0.50 |
| 0.43 / 1.95 / same loosened | 0.64 | 0.50 short_heavy | 0.75 |
| **0.40 / 1.6 / same loosened (pinned)** | **0.75** | **0.59 short_heavy** | 0.60 |

The lunge fails on falls and outs, not its tests: lunge-only with no distance or line-speed test 0.44 (short_heavy 0.20).
The gate was pinned at the last row (docs/running.md "Pinned at today's level").


## Dodge: the strafe cue (2026-12-07)

The idea: B comes on, A is told to strafe until it is out of the way, and imitates that. Built as
`Drills.dodge_strafe` (stages.py; off by default): in helped dodge episodes A's walk input (C_VEL) asks a
side-step straight off B's line on A's side of it (and `dodge_back` m/s back along it) while B is short of A
along its line and A is under `dodge_clear` 0.6 m off it; imitated as pull's cues are (`_cue_row`, the
policy's own answer to the cue from the free inputs) with the walk command's forward / left pinned to the
gait's command for that velocity (source "strafe"); unhelped dodge steps labelled. Probe: drills_advanced
latest copied at 22:07 (`runs/probe/snap_dodge_1207/`), goal dodge, rung dials but hand_hold 0 (no aim beside
A, the far start), help forced on, seeds 6000-6047 (`runs/probe/dodge_strafe/<arm>`):

| arm | wins / 48 | A fell | B down untouched < 4 s | A's mean closing (m/s) |
|---|---|---|---|---|
| no help | 0 | 2 | 4 | |
| old help (hand_hold 1: aim 1 m aside, close start, edge) | 24 | 2 | 1 | 0.20 |
| side-step 0.35 m/s | 2 | 14 | | 0.4-0.7 |
| side-step, gait forced | 4 | 9 | | 0.41 |
| + back 0.2 | 4 | 13 | | 0.16 |
| + back 0.35 | 5 | 15 | 12 | 0.07 |
| + back 0.35, gait forced | 8 | 16 | 8 | 0.10 |

- The cue moves A sideways (0.48 m off B's line at 2 s against 0.17 unhelped) but alone not away: A still
  walked ~1 m at B in the first 2 s, with the walk command pinned to no forward too (the rest of the action
  walks it in: goto_opponent's habit). Adding the back component fixes the closing.
- What's left is mostly the dummy: once A is out of its way, B (harder_perturbed's policy on a fixed world
  velocity, closing only ~0.25 m/s for a 0.5-0.8 m/s ask) falls over on its own within 4 s in 8-12 of 48,
  a hiwaza, not a dodge; the old help hid that by starting B close and already moving. And A falls in
  15-16 of 48 stepping aside and back (6-8 of them in the first 3 s).
- Next: a dummy that walks, runs or lunges on along its line without falling (the run rung's policy, on
  `body_tune.HUMAN`), then this cue again.

### The runner dummy (2026-12-07, later)

`Drills.charge_runner`: B is the run rung's policy (`runs/median_run/best.zip`, 20:27)
on its own body (`body_tune.HUMAN` for the episode, `SumoEnv.set_tune`, joint damping included and snapshotted),
asked as Run asks, one of walk 0.4 (0.5-0.8 m/s at 1.6 m/s^2) / run 0.4 (0.7-1 x Run.speed_top x B's 100%:
1.2-1.7 m/s on the median) / lunge 0.2 (from shikiri, the top at once). Same snapshot, goal dodge, 96 seeds
from 7000 (`runs/probe/dodge_runner/`; reruns of a seed differ a little: 5 vs 7, 32 vs 29 wins):

| arm | wins / 96 | A lost | walk | run | lunge (B down untouched) |
|---|---|---|---|---|---|
| runner, no help (hand_hold 0) | 5-7 | 26 | 0/41 | 5/38 | 0/17 (4) |
| runner, strafe cue (+ back, gait forced), hand_hold 0 | 29-32 | 31-39 | 8/41 | 20/38 | 4/17 (6) |
| runner, old help (hand_hold 1, no cue) | 59-64 | 10-15 | 12/42 | 38/41 | 9/13 (0) |
| old walking B, strafe cue, hand_hold 0 | 19 | 35 | | | |

- The runner keeps its line: B down untouched only in lunges (the run rung's lunge is its weak type: its
  gate sat at 0.02-0.12), none to 2 in walks and runs, against 8-12 of 48 for the old walker.
- The strafe cue now wins a run charge about half the time; a walking charge is the hard one (A waits ~3 s
  and falls in 21 of 41 stepping away), as it is for the old help (12 of 42).

Both went in on the ladder without an A/B (2026-12-07, late): dodge's gate sat at 0 on every body, so there was
nothing to protect. The cue lives beside the old help: at dodge's hand-hold (0.96 then) B is still aimed ~1 m
aside, the cue acting once that aim drops under `dodge_clear` and labelling unhelped steps meanwhile.

### The runner's start: far, and the cue past the aim (2026-12-08)

The user, watching the live viewer: B spawned right in front of A, no time to strafe even at dodge's low
difficulty. It was the hand-hold's close start (`hh_charge_dist` 0.8-1.0 m blended in by the hand-hold, B's root
given k x its charge velocity), built for the old walker against an A that charged it: at dodge's hand-hold 0.72
B started ~1.35 m away (centres) already moving and came within 0.9 m ~0.6 s in, in unhelped episodes too. After
8 chunks with the runner and cue dodge's own difficulty had gone 0.02 -> 0.14 in ~3M steps and sat at 0.12-0.14
for 35M; unhelped dodge 0/5 at every eval. `Drills.runner_far`: the runner starts `charge_dist` (2.2-2.8 m) from
rest at any hand-hold (B within 0.9 m after ~1.6 s running, ~2.2 s walking). The aim stays (0.72 m then), which
sat outside the cue's 0.6 m: so `dodge_clear` 0.6 -> 1.0. Probe: drills_advanced latest 2026-12-08 09:41,
dodge's own difficulty, seeds 7000-7047 (`runs/probe/dodge_far/`):

| arm | wins / 48 | A lost | walk / run / lunge | touch past 0.5 s | A closing on B |
|---|---|---|---|---|---|
| close start, helped (before) | 19 | 6 | 3 / 13 / 3 | 28 | -0.11 m/s |
| far, helped | 9 | 17 | 2 / 5 / 2 | 26 | +0.29 |
| close + clear 1.0, helped | 22 | 13 | 6 / 14 / 2 | 21 | -0.23 |
| **far + clear 1.0, helped** (in) | 17 | 15 | 5 / 9 / 3 | 10 | +0.11 |
| close start, unhelped | 14 | 2 | 1 / 8 / 5 | 36 | -0.02 |
| far, unhelped | 2 | 11 | 0 / 2 / 0 | 43 | +0.31 |

- Given time, the policy walked at B (the other drills' habit) and fell in the collision; the close start had
  hidden it, and the gate starts far (no hand-hold), so training never practised the gate's start.
- With the cue reaching past the aim, far nearly matches the close start's helped wins (17 vs 19) with far
  cleaner dodges (touch past the limit 10 vs 28). Went in without an A/B (dodge still failing).

### The runner dummy sees no opponent (2026-12-11)

The user, watching: the dodge dummy kept failing to run out of the ring. With A moved 1.6 m off B's line (so
only the dummy is judged; `runs/probe/dodge_alone.py`, 40 seeds from 9100, drills_advanced's training dials)
the runner reached the bales in walk 6/13, run 9/21, lunge 0/6, falling on its own in the rest; in its own
rung's gate episodes it still passes 32/40, as when it passed. The run rung trains alone, but the runner's
normalizer (2.4e9 samples, long memory) remembers earlier rungs' opponents: OPP_PRESENT mean 0.09, some
opponent columns at sd 0.02. FrozenPolicy blanks the opponent only when that mean is exactly 0, so in dodge
and pull the runner saw A through inputs it had not trained to run with. Fed no opponent (`FrozenPolicy.blind`):
walk 13/13, run 21/21, lunge 2/6 to the bales.

`Drills.runner_blind` (on): the runner is blind to A in dodge and pull, as in its own rung. Probe on a snapshot
of the promoted multi-expert latest.zip (2026-12-11, copied in `runs/probe/snap_dodge/`), training's dials, the same 64 seeds from 9300 each,
`runs/probe/runner_blind/`):

| goal | wins seeing A / blind | A lost | endings |
|---|---|---|---|
| dodge | 21 / **45** (+27 / -3 seeds, McNemar p < 0.001) | 7 / 5 | |
| pull | 4 / 6 | 43 / 29 | time limit 9 / 22 |
| pull_still | 14 / 8 (+5 / -11, p 0.21) | 25 / 7 | time limit 3 / 24, hikiotoshi wins 8 / 3 |

- In pull the seeing runner collapsed: onto A (A lost 43 and 25) or into free pull-downs. Blind, it stays up, and
  more episodes run to the time limit. pull_still's lower win count is fewer free wins, not a weaker A.
- Went in on the ladder without an A/B (dodge's gate at 0; the dummy, not the learner, changed). Goldens
  `drills_advanced.{dodge,pull,pull_still}.{bottom,top}` rewritten for it.

The other dummies, checked the same day (`runs/probe/dummy_inputs.py`: each dummy's normalized inputs as a rung
feeds them, counted past 4 sd and at the clip by block, against the dummy in its own rung; it flags the seeing
runner's opponent and touch blocks, 3.3 and 1.3 inputs a step past 4 sd):
- goto_opponent's (advancing and pressing B, trained with an opponent) and harder_perturbed's (goto_opponent's B,
  the sturdy belt B; blinded by FrozenPolicy) sit within what they see in their own rungs.
- stand_perturbed (2026-11-10) and harder_perturbed trained before stamina and grips varied: body stamina, grip
  stamina (1.0) and grip active (0) had training sd ~2e-6, so today's dips (0.999) reach them clipped at -10.
  Feeding such flat inputs their training value instead changed nothing measurable: alone (`dummy_alone.py`,
  A parked outside the ring on a zero action, 10 s) standing B fell 1/13 either way, harder_perturbed 2 vs 1 of 24,
  drift ~0.1 m. Not adopted.
- In real episodes (`untouched.py`, the promoted line, drills_advanced 64 + drills_simple 48) B went down before
  A touched it once in 112 (the runner, before the blind fix).
- Pitfall: an "alone" test must park A on a zero action. Moved away but still driven by the live policy, A walked
  back and shoved B (B "fell" 18-20/20 with 1-2 m of drift), which read as the dummies rotting.

## Pull's dummy: the runner, and giving to a pull (2026-12-07)

The user saw pull's B fall on its own or fall back too easily, and asked for one that resists a push but
not a pull. That B was goto_opponent's 2026-11-21 policy on PAST walking in (pull_still: stand_perturbed's of
2026-11-10, pressing with goto_opponent's), with `_overcommit` taking 40% off every muscle whenever its capture
point led its feet toward A after any touch, even while A was holding it up. Untrained probe
(`runs/probe/pull_b/pull_b_probe.py`: drills_advanced latest at 22:58 copied, ladder dials, seeds 7000-7095,
96 paired each; B's fall split untouched / unpulled (A's grips never pulled it toward A past 0.1 x its
weight) / pulled, and forward or back). Wins (+ / - seeds against old), A lost:

| arm | pull unhelped | pull helped | pull_still |
|---|---|---|---|
| old | 23, A lost 51 | 33, 52 | 17, 11 |
| runner (`pull_runner`, old trigger) | **36 (+29/-16)**, 44 | 30 (+17/-20), 58 | **37 (+30/-10)**, 36 |
| grip trigger, old B (`pull_give` 0.6) | 16, 63 | 28, 63 | 15, 15 |
| runner + grip trigger 0.6 at 0.25 x weight | 9, 78 | 13, 79 | 12, 73 |
| runner + grip trigger at 0.1 / 0.08 x weight | 15 / 11 | 16 / 9 | 14 / 15 |
| runner + unsupported, all muscles 0.4 | 18, 63 | 18, 74 | 15, 65 |
| runner + unsupported, forward-tip muscles 0.6 | 19, 70 | 20, 69 | 22, 63 |

- The runner (the run rung's policy on HUMAN, asked to walk at A at 0.4-0.7 m/s, facing A; pull_still asked
  0 until it presses) is the better dummy for this policy: unhelped wins up 13 and 20, no untouched falls (old
  pull_still: 3), and in pull_still B's falls are no longer mostly backward (old 48 of 58 back, runner 28 of 53).
  It presses for real: A lost 11 -> 36 in pull_still.
- Every trigger that keeps B strong while A holds it up ("grip": A's grips pulling B toward A; "unsupported":
  B committed forward with A's contact push under 0.1 x its weight) cut wins to 9-22 and A lost to 63-79. Grip
  pulls are weak (median peak 0.1 x B's weight) and the wins are mostly hand contact and stepping away
  (hikiotoshi with no grip pull). Today's pull leans on B collapsing while A is still under it, which is the
  "falls on its own" the user saw. A resisting B is the honest drill, but too hard to start from here.
- Not in the ladder: every switch is off by default (`pull_runner`, `pull_give`, `pull_give_mode`,
  `pull_give_all`). Replays: `runs/probe/pull_b/replays/<arm>_<goal>_<helped>/` (12 each).

### On, and pull's pay fitted to it (2026-12-07, late)

The user's call: the runner with the resist-push trigger ("unsupported", forward-tip muscles at 0.6) is on
(`pull_runner`, `pull_give`, `pull_give_mode` defaults), no A/B (the pull type sat at ~0.1). Then the pay
(`runs/probe/pull_b/pay_probe.py`, 64 paired seeds, pull / pull_still unhelped, against the new dummy):

- The outcome pay is big enough: discounted returns are 30-42 for a win, -1 to -4 for a loss, 8 for standing on B
  to the time limit, which against a runner walking A out few episodes reach (5-7 of 64).
- The lean potential paid B's whole lean: its own walk-in before contact (taken back on contact), and leaning on A
  while A held it up, which the dummy now never gives to. Now (`pull_free_lean` 0.2, SlotTracker `free_lean`) it
  counts from first touch only, x (1 - A's contact push on B less A's grips' pull / (0.2 x B's weight)). As a
  potential it nets to ~0 per episode whatever happens (a check by outcome can't show it), but it now pays
  bringing about the state the dummy gives in.
- Progress (B's chest tipping toward A, 0.4 x its rate a step: 20 x the tip's change, never closed) paid A-lost
  episodes more than wins (6.3 vs 4.2 in pull). Scaling only its gains by the free share taxed the jitter (-11 an
  episode); it is now a closed potential, Phi = `PULL_TIP_PHI` (20) x the tip x the free share. Wins minus losses
  stays at ~33 (returns: wins 26.5 / 39.5, A lost -6.3 / -4.0, time 6.9 / 7.1).

### Standoffs, and stepping back paid (2026-12-08)

Pull still sat near 0 in the evals over the following chunks. Two live pull_still replays (saved 09:35 and 09:37)
showed A walking to 0.6-0.7 m from B and standing there for 18 s, with B standing too (a pull_still B presses
only once touched). One never touched B (return -60). The other brushed it once by 2 s, which turned on the
from-first-touch stand pay, and banked +208 standing (task 144, low 83). Trying lost 63-70% of pull episodes
against the resisting dummy, so waiting out the clock beat a likely loss.

- **Stall** (`Drills.stall_after` 4 s, every drill but dodge): 4 s without touching B (> 20 N, from the start or
  the last touch) ends the episode as a loss, with the loss's pay (`info["stall"]`). Like goto's "stalled". In
  deterministic play on the 09:41 policy (48 seeds each of pull and pull_still, unhelped) no episode stalled;
  the standoffs come from sampled play.
- **Stepping back** (`pull_back_w` 5 per metre, `pull_back_cap` 1 m, term "back", not scaled by style): pull pays
  for A's movement away from B while B comes on (SlotTracker `back_step`), times the free share, with a hand on
  B. Before it all of pull's shaping was potentials (lean, tip, yank), which net to nothing over an episode, so
  only the win paid for stepping back. On the same probe, at 3 per metre, A-lost episodes collected more of it
  (1.7-2.1) than wins (0.5-1.3): A backs off and then falls or steps out (falls in ~70% of losses, at 2-5 s).
  It is a hint toward the move; a loss still costs ~50.
- Still open: time-outs where A keeps hold of B earn a discounted 9-13 (hands-on and stand pay) against 21-40
  for a win and -1 to -2.5 for a loss. The type difficulties are stepping down (pull 1.44 -> 1.30, pull_still
  0.70 -> 0.56), which weakens B and brings the hand-hold back.

## Strike: knocked over and leaned on (2026-12-08)

The user saw good-ish strikes while the help was on, but unhelped strike episodes mostly
leaned in and pushed the dummy over, and a few stood still until time ran out.

Probe (live drills_advanced latest, copied to `runs/probe/strike_snap/`; gate dials, unhelped,
seeds 7000-7023, `runs/probe/strike_now/`): 0 wins, 4 A falls, 19 knock-overs (oshitaoshi,
tsukitaoshi, yoritaoshi at 2.2-3.4 s), 1 time up. What paid them:
- the knock-overs: progress +8 to +10 each (a rate, B toward the edge, by any means, never
  taken back when the finish is off-slot), every other term about 0 net; a fall costs 30;
- the time up: low stance +74 (task +91) while A leaned on B chest first for 15 s. Touching
  kept the stall rule (4 s without a touch) away, and the long-touch cost is for hands only;
- the blows: all 41 of A's strikes were fists (mostly belly, mawashi, thighs), paying nothing,
  and an open blow would have paid ~0.08 (8 x the stamina it drained).

Changed (strike only): no progress pay (`Drills.no_progress_slots`; the win still pays the rest
at full); the stall clock runs from my last open blow of 100 N on head / trunk / upper arms
(`Drills.blow_stall_slots`, `strategies.STRIKE_STALL_MIN`); each open blow pays 1 x min(1,
smack / 300 N) while balanced (capped 1.5/s), each fist strike on them costs 0.5 x the same
share (`STRIKE_PAY`, `STRIKE_FIST`).

Same snapshot and seeds after (behaviour unchanged, the pay is what moved): unhelped
(`runs/probe/strike_fix_off/`) progress 0, the fists' cost -0.1 to -0.8 an episode, task still
+5 to +15 for a knock-over (the stand pay from first touch); helped (`runs/probe/strike_fix_on/`)
17 wins of 24, 5 A falls, every blow open, open blows paying +0.3 to +0.7 an episode at the
gate's style (0.3). Still to watch: a knock-over keeps its stand pay (~+10 against -30 for a
fall), so whether training moves off it is the first chunks' question.

Then (same day, the user's call) a strike finish that doesn't fit also takes back the episode's
standing pay (alive, face, the low stance), grown by 1 / gamma a step so it nets nothing
discounted (`Drills.stand_back_slots`, `_stand_owed`). Same snapshot and seeds: unhelped
(`runs/probe/strike_fix2_off/`) knock-overs now return -13 to -42 (outcome -7 to -32), falls -35
to -45, nothing positive; helped (`runs/probe/strike_fix2_on/`) 16 wins of 24 returning +95 to
+124. The knock-over is still ~15 better than a fall (the posture costs are the same either way),
but no longer pays.

Then strike's DAgger label became the help's whole arm action (hand targets on the beat, effort,
open grip; `DrillsAll.label_grip_only` emptied), not the grip alone: the policy's own timing, which
the grip-only label left it, never showed up (no thrusts, all fists). Checked on 4 unhelped episodes
(`runs/probe/strike_label/`): 24-115 labelled steps each, dims 0-5 (hand targets), 15-16 (effort),
20-21 (grip), weight 0.5, src "label". Not yet trained: the first chunks' `train/imitate_gap_label`
and an unhelped probe on seeds 7000-7023 say whether it takes.

### After a chunk: nothing moved; graded pay, label at weight 1 (2026-12-08, later)

The 14:41 snapshot (3.5M steps on the changes above; the chunk was cut short by a ladder restart), same 24
seeds, gate dials:

| | before | after 3.5M steps |
|---|---|---|
| unhelped open / fist blows | 0 / 66 | 0 / 63 |
| helped wins (open blows) | 17 (100) | 20 (123) |

On the 2,028 labelled unhelped steps the policy's grip was +0.08 (was +0.12) against the label's -1 and the
thrust dims -0.07 (was -0.10) against +0.46; `imitate_gap_label` 6.2 stds at the chunk's start and end. Why:
a blow is open only under grip command 0.2 (action -0.6) and the hand sat at 0.54, about 17 noise stds
(0.04) away, so no try ever landed an open blow and the new pay and cost never varied between tries; and the
label, at weight 0.5 and a trust region of 0.25 stds a rollout, lost to every type wanting a closed hand.
Changed, in place: the pay and cost graded by openness (`strategies.STRIKE_OPEN`, `STRIKE_FIST` 0.5 -> 1.5;
a 0.54 fist nets -0.05 a full blow, ~3 more per unit of command opened) and strike's label at weight 1
(`Stage.label_weights`). The same snapshot under it: blows at command 0.51-0.64, unhelped returns -15 to
-72, helped wins 19 of 24. To check after a chunk: the grip on labelled steps (the probe's replays: train "imitate"
label rows against "action") and open blows unhelped on seeds 7000-7023.

### Imitation has barely pulled since the noise shrink (2026-12-08, evening)

Two million steps into the first chunk with strike's label at weight 1 (the 17:30 checkpoint, same 24 seeds):
unhelped strike still 0 open blows to 58 fists, the grip action on labelled steps +0.05 (from +0.10) against
the label's -1, thrust dims unmoved. Not the label being outvoted: the imitation term as a whole. Its target is
clipped to `IMITATE_STEP` (0.25) noise stds from the mean, and its loss is the squared gap in action units, so
both scale with the std: since `--noise-shrink 4` (2026-12-01) took the std from 0.37 to 0.038, `train/imitate`
fell from ~5e-3 to ~5e-5 and has sat there, while PPO's own pull on the mean grew as 1/std. The label gap jumped
from ~0.8 to ~4.6 stds at the shrink and hasn't fallen in any chunk since: every imitated help and label after
2026-12-01 has had little effect.

`$SUMO_IMITATE_STD=REF` (symmetric_ppo.py) measures the gap in noise stds, x REF^2: at 0.37 the term pulls as it
did when tuned, at any noise. Three rollouts from the same checkpoint: `train/imitate` ~5e-3 against ~5e-5,
approx KL settling as fast as the control's (0.02 vs 0.07 by the third). Queued as `imitate_std` (A/B queue,
`runs/ab_queue/_specs/imitate_std/`): phase 1 drills_advanced only, 5M a side, judged on 64 unhelped strike
episodes (`runs/probe/open/strike_open.py`: open-blow episodes +8, or the grip's gap to the label 0.3 smaller);
phase 2 the full recipe with a harm guard on the rung and the rehearsed stages; probation 4 chunks.

Phase 1 failed (21:30): after 5M a side, 0 open-blow episodes of 64 in every row (start, c, s); the grip's gap
to the label 1.03 (start), 1.03 (c), 0.98 (s), thrust dims 2 and 5 a few hundredths closer in s; drills_advanced
5 gained / 4 lost. The switch did tighten the helped rows (`imitate_gap` 4.38 -> 3.70 stds in s, flat in c) at
the same approx KL (0.02), but labels hardly moved in either arm. A second brake: the KL-adaptive learning rate
(`--kl-lr 0.01`) has sat at its 1e-5 floor since the shrink (lr.json; approx KL ~0.02, over its target), and at
std 0.038 any move of the mean costs ~100x the KL it did, so every update is a small, budgeted step whatever the
loss weights. Not yet told apart: that budget, or strike's states not being told apart from belt / lift / pull's
(which want the grip closed).

Told apart offline the same night (the s arm's policy; a scratch script, `grip_fit.py`: unhelped strike's label
rows, 12 episodes, and unhelped belt / lift / pull states, 6 each; Adam on the strike label alone, 1024 rows a step,
no PPO, no trust region):
- **Not the budget.** At the ladder's lr 1e-5 the grip reaches the label (-1) in ~600 steps, at 1e-4 in ~100.
- **Not the net.** Fitted alone, belt's grip opened with strike's (-0.96 vs -1.00 by 2000 steps, lift -0.86, pull
  -0.50), but with belt / lift / pull's actions held where they were (a squared-gap anchor on all dims), strike's
  grip still went to -0.97 and thrust to +0.40, while belt's ended at 0.00 (from +0.02), lift +0.07 (+0.09),
  pull +0.30 (+0.30). The strategy one-hot (`Drills.strategy_obs`) is enough to tell them apart.
- **The label teaches the move.** That fitted policy, unhelped, 32 strike seeds (7000-7031): open-hand blows in
  15 episodes (43 open, 66 fists), **11 wins**; the s arm as it was: 0 open in 32, 0 wins (108 fists). Its grip
  on its own labelled states sat at -0.47 (it meets states the fit never saw), thrust +0.25.
(Both probes ran on another session's uncommitted env / stage edits, a new observation layout mapped through
FrozenPolicy's columns; fine for this comparison, both under the same code.)
So the brake is how training applies the label: a target clipped to 0.25 std (0.0095) per rollout, ~20 Adam steps,
inside a sum with PPO and every other row, undone between rollouts. The fitted policy is
`runs/probe/strike_fit/latest.zip` (only belt / lift / pull anchored; not checked on push, dodge, own or the
rehearsed stages).

`scripts\label_fit.py` (2026-12-08, night) does it properly: `fit` on a snapshot of the live policy (16 unhelped strike
episodes' label rows, every other drill type and the four rehearsed stages anchored, 6 episodes each, all mirrored;
2000 Adam steps at 1e-5), `check` against that snapshot under a rule fixed first. Held-out grip +0.00 -> -0.94, anchor
drift 0.01-0.03 action units. Check: unhelped strike (32 seeds) open-blow episodes 13 vs 0, 41 open / 77 fist blows
vs 0 / 136, 6 wins vs 0; on-policy labelled grip -0.46, thrust +0.20. Gates (fit vs base): drills_advanced 0.26 vs
0.32 (7 gained / 10 lost), goto_opponent 0.40 / 0.41, recover 0.43 / 0.48 (3 / 8), harder_perturbed 0.27 / 0.24,
stand_perturbed 0.12 / 0.22 (2 / 7); pooled rehearsals 29 / 37, p 0.39. Passes the rule (nothing worse at p < 0.05),
but every balance stage but harder_perturbed leans down. In `runs/label_fit/strike/`; not put in the live run.

Refit, anchors x3 (`--anchor 32.4 --steps 3000`, same snapshot, `runs/label_fit/strike_a3/`): grip -0.97, drift
0.007-0.016. Check passes again: open-blow episodes 11 vs 0, 36 open / 118 fist blows, 7 wins vs 0. recover (0.49 vs 0.48)
and harder_perturbed (0.24 / 0.24) now hold, stand_perturbed 0.14 vs 0.22 (2 / 6), goto_opponent 0.37 / 0.41 (15 / 19),
drills_advanced 0.20 vs 0.32 (4 / 9). By drill type (5 gate episodes each), in both fits: push 3 -> 0 / 1, belt
3 -> 1; the rest even. The open hand likely leaks into push and belt where the grip matters (contact states the
unhelped anchor episodes rarely reach); 5 episodes a type can't tell yet.

### pull_still's press as a creep (2026-12-08)

Making B the runner (above) also turned pull_still's press (`still_press`: B stands until touched, then presses in)
into the runner's walk-in at 0.4-0.7 m/s, so a pressing pull_still played out much like pull once touched, and
touching was what set B walking into A. `pull_creep` asks the pressing B for 0.5-1 x that speed instead. Probe on
the 09:41 policy, 96 paired seeds (7000+), every pull_still B pressing, wins counted as pull kimarite:

| B's press | unhelped wins (A lost, time) | helped wins (A lost) | unhelped flips vs walk-in |
|---|---|---|---|
| walk-in 0.4-0.7 m/s | 18 (58, 10) | 36 (53) | |
| creep 0.05-0.1 | 25 (41, 2) | 39 (49) | +18 / -11 |
| creep 0.1-0.2 (adopted) | 40 (34, 2) | 43 (46) | +29 / -7 |
| creep 0.15-0.3 | 37 (36, 5) | 46 (45) | +26 / -7 |

The wins are mostly hikiotoshi (26 of 40 at 0.2, unhelped). B now falls backward more (33 of 96 unhelped at 0.2,
15 with the walk-in): it leans in too little to give, and slides off the pull. Not wins, but A stays up.

## Pull's turn: how hard can we ask for it? (2026-12-08)

The question: pull and pull_still should twist B down, A turning as it pulls. Nothing paid a turn
(pull's pay is all along the line between us: lean, yank, tip), and the only turn asked for was pull's
C_FACE cue (`pull_turn` 0.4 rad toward B's side, walking-in pull only), self-distilled, so the policy
could learn no more turn than its own answer to that cue. pull_still had no turn at all.

**In a vacuum** (`scripts/turn_probe.py`, drills_advanced latest, median, crouch_walk, 12 seeds, no
falls in 504 episodes; `runs/turn_probe/`): with the pull's legs (back 0.3, strafe 0.2 m/s), degrees
turned the asked way, hips 1.0 / 0.85:

| asked | hips at 0.5 s | hips at 1.5 s | chest at 0.5 s | chest at 1.5 s |
|---|---|---|---|---|
| nothing | 0 / 5 | 1 / 8 | 1 / 1 | 10 / 7 |
| facing 0.4 rad (pull's cue) | 3 / 10 | 25 / 40 | 8 / 12 | 28 / 46 |
| facing 0.8 rad | 10 / 12 | 38 / 49 | 13 / 16 | 43 / 57 |
| A_TWIST full | -4 / 2 | -9 / 0 | 19 / 28 | 16 / 26 |
| A_GAIT turn full | -1 / 5 | 20 / 24 | 1 / 2 | 24 / 22 |
| gait turn + facing 0.4 | 4 / 10 | 62 / 56 | 6 / 9 | 69 / 59 |
| twist + gait + facing 0.4 | 1 / 8 | 38 / 54 | 28 / 34 | 65 / 76 |

The facing turns the body at ~17-27 deg/s, so in the pull's 0.5 s little; the twist is the fast channel
(the chest, not the hips); the gait turn with the facing turns the whole body furthest, slowly at first.

**Carried out in the drill** (the turn label, `Drills._turn_label`: twist and gait turn at full toward
`_pull_side` while a hand holds them, until the hips turn 90 deg; `--stage-set turn_label_carry=1`,
the same snapshot, gate dials, unhelped, seeds 9000-9095, `runs/probe/turn_oracle/`):

| type | arm | wins | A fell |
|---|---|---|---|
| pull_still | as is | 24 | 0 |
| pull_still | twist + gait turn | 32 (p 0.15) | 0 |
| pull | as is | 12 | 48 |
| pull | twist + gait turn | 12 | 61 |
| pull | twist alone | 10 | 52 |
| pull | gait turn alone | 17 (p 0.36) | 62 |

Kept: the label (imitated, never carried out) on pull_still only (`DrillsAll.turn_label_types`). In
pull, against a B coming on, the turning steps bring A down; its twist-downs didn't rise either way.

**The chest alone, with the arms** (the user's question: turn the chest and arms to dump B's weight to the
side, leaving the legs to resist B's push; `--stage-set arm_label_carry=1` carries pull's arm label out,
`turn_label_types=pull` puts the turn label back on pull for the probe, `pull_gait_turn_label=0` the twist
alone; same snapshot and seeds):

| pull arm | wins | A fell |
|---|---|---|
| as is | 12 | 48 |
| arm label carried out | 8 | 62 |
| arm label + twist carried out | 10 (+6 / -4 seeds against arms alone, p 0.75) | 64 |

The twist adds nothing measurable to the arms. More telling: pull's arm label itself, carried out, now
loses (8 wins against 12, falls 48 -> 62). Its 66 of 96 against 25 (2026-11-23) was against the old dummy,
which collapsed while A held it up; against the resisting runner (2026-12-07) the scripted pull-down (hands
to the front-top of the shoulders, down 0.35 m and across 0.35 m at full effort) brings A down. The arm label
is still live on pull (`arm_label_types`), imitated on every pull step within reach.

Kept: pull's arm label off in drills_advanced from 2026-12-08 (`DrillsAll.arm_label_types = ()`, the
user's call, no A/B since pull sat at ~0.1); pull keeps its cues and their self-distillation.

## Can every body lift? The static capacity check (2026-12-10)

The question: can every body lift all but the largest opponents, to the 80th weight percentile, even
tired? The lift rig's median-on-median lift sank with ankles, knees and hips at their limits, fresh or
tired (`runs/probe/lift_fresh_n7002`). Is the body the limit, or the control?

`scripts\lift_capacity.py` answers it without a controller: A posed by its own IK (crouch, pelvis pitch,
lean, stance, where the trunks meet, where the hands hold the belt; searched), B rigid, a share of B's
weight carried through the hands and A's trunk (pushing along its surface normal, friction to `--mu`),
inverse dynamics for A's own weight, the feet taking the rest (plus equal and opposite sideways friction
and torsion from the clay, within the soles' friction), each joint's need against its isometric
capacity (the HUMAN tune, body stamina's factor, a 10% margin for accelerating B), the grip's cap as
Wrestler computes it, the centre of pressure on the soles, the two pairs of feet not overlapping until
B is 8 cm up. Two modes: s* (the largest share A can hold) and `--need-at 1.0` (k: the multiplier on
every muscle the best posture needs to hold B wholly off the clay; < 1 means strength to spare).

**Retracted (same day): the first tables placed B partly inside A.** B was set against A by each
trunk's front at one height; the bellies above and below it overlapped, and so did the legs: 12-23 cm in
every best posture (`runs/lift_capacity/old_overlapping/`). Those tables said every body but tiny held
p80 at 60% stamina; they were wrong. B is now placed by collision (pushed away until the bodies, A's
arms aside, overlap by `--touch` at most), and the load goes through that touch's own point and normal.

With honest spacing (`runs/lift_capacity/honest_t*.json`, replays in `replays_touch0.01/` and
`replays_touch0.06/`), B's centre of mass sits 0.36-0.48 m ahead of A's (two bellies between them), the
pair's centre of mass lands past A's toes unless A leans far back, and k against p80 at 60% stamina comes
out 1.3-3.9 for every body (a 6 cm belly squash helps little). But the search's best postures are not
lifts: A crouches with hips back and leans in, head against B's chest, B upright, the touch (often A's
head or chest) carrying half or more of B's weight by friction. The search is also unsteady (cells move
2x between runs). So no strength conclusion yet. To make it a lift test: require the load on A's trunk
(belly or chest, not the head), A's hips forward of its shoulders (arched back), and allow a staggered
stance (one foot between B's).

With that form required (`--need-at`, the default now: the touch trunk to trunk, A's hips ahead of
its shoulders, a staggered stance, each foot's own wrench solved; legs, and a gripping forearm on B's
belt, may squash 5 cm; `runs/lift_capacity/form_*.json`, replays `replays_form/`), k against p80 at
60% stamina is 2.7-8.5, and median, p75, tall_light (2 cm) and giant (both) found no posture at all;
the upper back's extensors bind nearly everywhere. Still not a lift: A squats deep under an upright
B, the hands carry most of B (the touch -4% to 55%), and the upper back holds it. The search over IK
targets (crouch, pitch, head, stance) does not reach the posture a tsuri is: standing fairly tall,
back arched, B leaning onto A's belly. The kimarite museum's authored `tsuridashi` (kimarite_poses.gd:
the winner at 0.82 of height, feet staggered 0.15 / -0.30, bowed back 12 deg, the loser 28 cm up and
leaning 18 deg onto them) is that posture; evaluating it statically per body is the next step if this
route continues. Until then this check gives no strength answer either way.

Optimistic: slow (isometric), the best posture found, no balance control needed. Pessimistic: joint limits
carry nothing, no step, B a statue, a symmetric stance (no foot stepped between B's).
## Is the light body behind on push, belt and own? (2026-12-17)

The drills_advanced policy of 2026-12-17 07:35, on the gate's dials and setup (`judging`, the eval bodies' seeded
modifiers), 30 seeds a cell, against the gate's dummy then (the default body: 1.80 m, 130 kg, strength 1.5,
lighter than every eval body but tiny and tall_light) and against a dummy the eval body's own size:

| body (kg) | push: default / own size | belt | own | pooled |
|---|---|---|---|---|
| median (160) | 27 / 24 | 14 / 12 | 25 / 18 | 0.73 / 0.60 |
| giant (285) | 25 / 19 | 15 / 12 | 30 / 21 | 0.78 / 0.58 |
| short_heavy (202) | 29 / 20 | 18 / 8 | 28 / 20 | 0.83 / 0.53 |
| tall_light (139) | 20 / 20 | 14 / 13 | 24 / 19 | 0.64 / 0.58 |
| tiny (97) | 8 / 23 | 6 / 14 | 18 / 24 | 0.36 / 0.68 |

Only tiny was behind, and against its own size it was the best body: the technique is about even over the
bodies and the default dummy's scores were mostly the mass ratio. So the drills_advanced gate now meets each eval
body with a dummy of its own size (rung `gate_b` "own_size", `ladder.gate_opponents`, the user's call): the drills
test technique, and whether a body should use a move is the sumo rung's question (strategy choice, the trait
tinkerer). Training is unchanged (A and B drawn apart over the league). drills_simple got the same gate (48
episodes a body, its push / pull / own): on drills_advanced's policy, the default dummy left giant .35, short_heavy
.49 and pull .21 short; the own-size one only tall_light .42, pull .44 (pull most: giant 0 -> .44, short_heavy .06
-> .50). So a fresh climb (bootstrap) is nearer passing it. median_run's policy, which the ladder re-gates it with,
fails it with either dummy (0.23-0.51 a body): the re-gate holds only because drills_simple's own best.zip scores 0
today, and nothing passes its real gate at today's B (new body, still dummies), pull the blocker. The heavier bodies' bar rises (short_heavy's belt 8/30).

## Why can't strike's help win on the new body? (2026-12-19)

The strike gate sat at 0 from the new body's swap (2026-12-16). A hand-hold teaches only if it wins helped
(docs/hand_holds.md), and strike's no longer does. The live policy of 2026-12-19 02:19 (`runs/probe/strike_snap8`),
helped, at the gate's dials (`probe.py --goal strike --unassisted --helped on --seed 9300`, 30 episodes each):

| B | wins | A fell | B's pelvis moved | episodes reaching 3 counted blows |
|---|---|---|---|---|
| new body, its dummy (live today) | 1 | 26 | 0.15 m | 7 |
| old body, the same dummy policy | 14 | 16 | 0.71 m | 18 |
| new body, no soft belly | 1 | | 0.19 m | 15 |
| new body as a statue (`stand_statue`) | 6 | | 0.11 m | 6 |
| old body as a statue | 9 | | 0.22 m | 15 |
| new body, no brace or anchor (`strike_brace=0`) | 1 | 15 (14 B over unstruck) | 1.45 m | |

- **B stands too well.** Strike's B is braced and anchored until A lands `STRIKE_WIN_BLOWS` (3) counted blows. On
  the new body far fewer episodes get there. Blows smack about half as hard (B's chest 350 N against 509, belly
  209 against 439, median), and the soft belly is part of it. Once released, a statue falls: every statue episode
  that reached 3 won. The new-body dummy policy rights itself: 1 win out of the 15 no-soft-belly episodes that
  reached 3. The counting rule isn't what limits it: `STRIKE_HIT` 150-300 N or `STRIKE_TRAVEL` 0.1-0.3 m moves
  those counts by 1-3 of 30.
- **A falls first.** Helped A goes down by 3 s in 20 of 30 episodes, unhelped in 13 of 60. It falls forward onto B,
  head on their chest, feet skidding back (`runs/probe/strike_statue_new/shots/ep03_sheet.png`). Its posture in
  strike is push's: feet back (x -0.47 / -0.34), head forward (+0.67), pelvis pitched (-0.68).
- **None of the help's settings change this:**
  - beat `thrust_hz` 0.8-1.5, `strike_kinds` swing / jab / both, `thrust_depth` 0.15-0.45, `thrust_back` 0.2-0.45,
    `strike_walk` 0-0.4, with or without the IK cap: 1-6 wins of 30
    (`runs/strike_lab/nb2_nocap`, `nb2_cap`, `nb2_beat`, `nb2_still_arms`);
  - arms held still at B's surface: 1 of 30;
  - a spacing walk cue (hold the pelvis 0.75 / 0.9 m off; the policy didn't back off with its hands on B): 1-3;
  - a neutral stance carried out (feet, head target, pelvis at 0): 0-1.

  Whenever the help has the arms, A falls. The likely reason: its push stance leans on B through its own hands.
- The per-step pay doesn't reward staying up. The head cost (allowance 0.5 under the new body's walking floor of
  ~2.0) cancelled the standing pay. A full blow paid +0.3 (`style` 0.3). Both changed through switches from ik_cap's
  phase 2 on (`$SUMO_DRILL_HEAD_ALLOW=2.0`, `$SUMO_STRIKE_PAY_FULL=1`, 2de50fd).

Built behind a switch, off: `$SUMO_STRIKE_STATUE` makes strike's standing B the statue. A statue falls once its
brace lets go. This makes the gate's B a statue too. Unhelped, today's policy wins 0 of 30 against either B (statue:
14 fell, 16 stalled; dummy: 10 fell, 20 stalled), so the statue alone doesn't lower the gate's bar.

Measured and then taken out (rule: docs/hand_holds.md "Don't: springs on the body"): B's strike brace on A's own
pelvis in helped episodes. From first touch (all episode, it held the walk in back), with the statue, the help won
19 of 30 (13 tsukitaoshi; `runs/probe/strike_abrace_statue_touch`). Against the dummy policy it won 4: B pulled A
down. That says what the help lacks is A's balance while its arms are taken. It is not a help to adopt: the
wrestler would learn to hang on the spring. Something within the rules that keeps helped A up is still open. A
neutral stance carried out with the arms (feet under the hips, no walk, head target and pelvis at 0, hips as asked
or lowered by half) made it worse against the statue: 0 and 1 of 30, every other episode a fall. The policy's own
leg actions are what keep it up at all (`runs/probe/strike_stance_statue_h*`).

Why the statue wins (helped, the 6 seeds it won against the dummy's 1, `runs/probe/statue_vs_dummy`, pairs side by
side for the replay grid): it doesn't make A strike better, it stays down. Past the third counted blow its tilt
runs to 64-93° and it is shoved ~1 m over (tsukitaoshi); the dummy rights itself (seed 28: 5 counted blows, B's
tilt peaking at 42°), pulls A down (seeds 4, 8: hikiotoshi, hatakikomi), or outlasts A, who falls before the third
blow (25, 26). So the statue goes in as a curriculum, not at the gate: dial `strike_statue`
(`Drills.strike_statue_share`, ladder 1 -> 0), all statue at strike's difficulty 0, the dummy at 1. Strike's own
difficulty is at 1.3 on the live run (12-19), so it bites only once strike's difficulty drops below 1. Pinned at 1
(helped, seeds 9300+): 3 of 30 won, B's tilt and motion the switch's to the decimal (the share's draw moves the
episodes' later randomness, so not the same 6 seeds).

## How low can the bodies squat? (2026-12-31)

`scripts\squat_depth.py --ik` (no balance): feet set, soles flat, hips kept over the feet, the pelvis lowered through
the wrestler's own IK until a joint stops it (`--free` solves the leg directly from several seeds, knees out / in /
koshiwari, as a check on the IK: same answers). Hip height as a share of standing; the five eval bodies within 0.02.

| stance | ankle stop 40 deg | 47 deg | what stops it |
|---|---|---|---|
| narrow (0.26 H, toes 25 deg out) | 0.70 (knee 96) | 0.60 (knee 110) | dorsiflexion; unlimited: 0.32 at the knee stop, needing 63 deg |
| narrow, hips 5% H back | 0.51 | 0.26-0.42 | dorsiflexion; at 7.5-10% H back full depth whatever the ankle |
| wide (0.45-0.55 H), toes 60-75 deg out | 0.36-0.45 | same | hip rotation's 40 deg internal end, eversion's 23 deg; 90 deg out: abduction's 92 deg end |

A person squats heels-flat to full depth (knee 150-160 deg, hip ~0.25-0.3 of standing; Hemmerich et al. 2006) and
heels-up to full depth whatever the ankle. So: sumo's wide stance is as deep as a person's (a koshiwari with thighs
level is ~0.55 on these bodies); the gap is the narrow crouch (the 47 deg trial ankle_dorsi narrows it) and above all
heel-up crouching, which the box sole can't do. The hip's internal-rotation end sits near the flex-abd-rot chain's
singularity at 50-90 deg of abduction, so it may not be the human end: unchecked against van Arkel's data. Balance
variants (the same script without `--ik`) showed the sim lets thighs pass into the belly (body.py `_excludes`) and
calves into thighs, so depth there was set by the soft-tissue cap chosen, not by the body.

## Toes: can the bodies crouch heel-up? (2026-12-31, prototype)

**Removed the next day; the code is at commit 6589746** (`git show 6589746 -- sumo/body.py scripts/toe_lab.py
scripts/toe_walk.py scripts/crouch_cap.py`: `body.TOES` and `_foot_xml`, the heel-up crouch lab, walks / runs on toes,
and crouch_cap's `--toes`; toes counted as feet there by patching `allowed_floor` and `_scan_contacts`). Played blind by
today's policy (the toe joint isn't observed): walks and the run start stayed up as on the box (`toe_walk.py`, median and
giant); the lowered ceiling took the bodies about as low, the giant worse (0.51 vs 0.37, heel 23 cm up). Picking it up
again: a toe flexor driven with the ankle's plantarflexion first, then the toe angle in the observation and training.

`sumo/body.py TOES` (None everywhere; `scripts\toe_lab.py` sets it): the box sole split at the ball (73% of its
length) into a rear foot and the toes on a passive hinge, spring to flat and damper, no motor, not in joint_list, the
sole's outline, bottom and mass unchanged (goldens pass with it off). What the lab found:

- **The physics of standing on the ball with a passive hinge.** The heel stays up only where each foot's load sits
  ahead of its hinge by d = k alpha / (W / 2), the spring's torque over the load; nearer, the spring flattens the foot
  (the first poses, centre of mass mid-toe: toes 57 -> 5 deg in 0.1 s, heel down). At k 0.2 N m/rad per kg (32 on the
  median) a 50 deg heel lift balances the centre of mass mid-toe, and the centre of pressure moves only ~4 cm per
  radian of toe extension: the ankle steers it only by changing the heel's height. The box sole heel-up is this with
  k 0 and no toes (a pivot on its front edge, no range at all).
- **Held in physics, it fell either way**: heel-up crouches at 0.72 / 0.55 / 0.44 of standing, joint targets frozen
  or under a hand-written ankle loop (the ankles' targets moving with the centre of mass's offset and speed; it holds
  plain standing), full effort, gains 0-20: 0 of 4 starts held on toes or on the box, down in 0.7-1.7 s, forward. The
  knees sag ~10 deg under frozen targets heel-up, and 4 cm of centre-of-pressure travel per radian is little to steer
  with. This doesn't say toes can't work: a policy is a far better balance controller than this loop. It says a
  passive hinge gives the ankle little to steer with.
- **A person's toes aren't passive when up on them**: flexor hallucis longus and the long toe flexors press the toes
  into the ground, moving the centre of pressure along them directly; FHL also plantarflexes the ankle, so the two
  work together. The candidate with no new action: a toe-flexor torque driven with the ankle's plantarflexion (its
  activation or torque), on top of the spring.
