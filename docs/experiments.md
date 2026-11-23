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
