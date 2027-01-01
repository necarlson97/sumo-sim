# The body's pipeline, and the way to a human one

From the policy's action to the body in the world, every stage that can shape or limit a
movement, what it is now, what a human (a top sumo athlete where we can say) has, and the
schedule that moved the trained policy from the one to the other.

**Now (2026-12-04):** the schedule reached its end (H 1.08) and was taken out of the code. The
human body is baked in: `sumo/body_tune.py` `HUMAN` (filter, slews, IK step, PD gains, muscle top
speeds and peaks, activation, joint damping) for every wrestler A, `PAST` (the 2026-11-26 body)
for wrestler B, whose frozen policies learned on it (until 2026-12-16: B is built as A since, and `PAST` was deleted
2026-12-22); the cocontraction and locks costs are plain
`Stage.posture_terms` terms with constant weights (`stages.COCON_W`, `LOCK_*`, `lock_units`).
Baked values matched the schedule at H 1.08 to float rounding (8 stages, the live policy, step by
step). The sections below on the schedule, its pacing and its code are its history: `sumo/human.py`,
`train.py --human`, `ladder.py`'s brake and `runs/_live/<wrestler>_human.json` are in git before
that date.

**The new body (2026-12-16):** girth from mass at flesh density, a deeper belly, 1 cm of belt cloth, the arm's human length, a collarbone (the girdle), shoulders dropped, hips narrowed, tapered limbs, the stated height kept, the neck to 80 deg, the elbows' swivel and the legs' coupled IK, with the crouch and shikiri tables built on it, are baked in for both wrestlers (B since its swap, 2026-12-16). Since 2026-12-22 the switches that brought them in are gone from the code (docs/body_change_checklist.md, the rules at its top): older runs play on today's body, and one is replayed exactly by checking out its run_info.json "commit".

**The rule** (2026-11-26):
- Where we can, match a human sumo athlete: the model must manage anything one can.
- Where the sim has a technical stage with no human counterpart (a slew, a filter, IK, solver
  damping), it must never be what limits a movement a human could make. The old target slew
  failed this (`docs/experiments.md` "What holds the ramp at ~1.35 m/s?", "Opening the slew").
- Lowering a limit with a special case ("open the PD only while jogging") is a patch, not this.

Values are for the 75 kg reference man (`sumo/config.py`), scaled per wrestler by
`strength_scale`. Source tags: [FT] full text read, [Abs] abstract only, [Snip] search snippet
only, est. our estimate. Gathered 2026-11-26 by research agents; check an [Abs] / [Snip]
before leaning on it.

## The reach clamp (2026-12-05)

Wrestler A's hand targets are clamped to within the arm's reach less `BodyTune.reach_inset` (5 mm on
`HUMAN`), measured from the shoulder as the last IK pass left it (`Wrestler.set_action`). Why: a target past reach gives a dead straight elbow whatever the action does, and there
the policy's exploration noise (~11-13 cm a hand a step per axis) moves nothing. The H 1.08 policy hung its
hands ~20 cm past reach standing, walking and rising, elbows within 3 deg of straight 70-95% of the time.
A cost on straight elbows moved nothing (no nearby action was cheaper); a cost on the overreach, at 0.02 a
unit of 0.2 m and with the hands' dims out of `--anchor`, brought them to ~15 cm and stalled
(`runs/probe/lock/reach_*.txt`). Raising no reward term held them there: pulled into reach before the noise,
the frozen policy lost ~60-150 return a stand / walk episode and fell sooner (the noise now shook the arms);
clamped after the noise (outward noise lands on the edge of reach, so the arm stays quiet) it kept its return
within noise (32 seeds a stage), elbows bent ~30 deg, within 3 deg of straight 2-13% of the time. A passive
elbow (a flexing torque near extension, as tissue gives a relaxed human arm) didn't help: the arms are held
stiff (effort ~0.8), so the PD pinned the elbow straight anyway. `Wrestler.overreach` still measures how far
the policy asks past reach, before the clamp (`scripts\lock_check.py`).

## The elbows' swivel (2026-12-14)

An arm's IK chain has 4 joints (shoulder flexion, abduction, rotation, elbow) for its hand's 3 coordinates,
so the elbow is free to turn about the shoulder-hand line, and nothing chose where: the damped least squares
(warm-started, no nullspace term) left it wherever its path had put it. In strikes the elbows rose over the
shoulders on 26-47% of strokes, an odd IK branch with the abduction at 2.55 rad on one helper. The policy now
asks each elbow's swivel (`wrestler.A_SWIVEL`, dims 37-38, `SWIVEL_RANGE` 1.2 rad a unit, caps +-2 on the human
body): 0 is down from the line, tilted `SWIVEL_OUT` (0.3) toward its own side, the relaxed arm; + turns the elbow
out and up, - in. `Wrestler._swivel_step` moves it there in the nullspace of the hand's Jacobian, `SWIVEL_GAIN`
(0.5) of the elbow's error an iteration, so the hand's target is met as before (to within 5 mm in
`tests/test_elbow_swivel.py`). A step that would push a joint at its limit further in is dropped: the clamp
took it out of the nullspace and the hand missed by up to 20 cm. So the shoulder's rotation range (+-1.2 rad)
bounds the swivel: with the hand high and back, the elbow can't hang down. `BodyTune.elbow_swivel` switches
it on (`HUMAN`, on since the new body's bake, 2026-12-16); off, the dims do nothing and the IK is as before
to the bit. Policies saved 37 wide load with zero rows for the two dims: elbows
down. Untrained, on the live policy (snapshot 2026-12-13, so every swivel 0): in helped strikes the elbows sat over
the shoulders 17% of wind-up steps against 32% and 32% of drive steps against 41%; strike_lab won 18 of 30 against
17, with 101 counted blows against 87 (median travel 0.27 m against 0.17); the drills_advanced gate's episodes
(144 seeds, unassisted) won 53 either way, 14 seeds gained and 14 lost.

## The arms' re-seed (2026-12-16)

With the girdle on, a hand asked up past the face folds its arm onto two stops as the target passes close by the
shoulder (elbow 2.6, shoulder flex -1.0: the arm swung back), and the girdle's lift toward the hand keeps the target
too near for the IK's gradient ever to swing the arm forward again: the hand stays ~16 cm off a target it can reach,
for good, at any swivel (without the girdle the distance grows back and the arm escapes). `runs/swivel_bug/` has it
with the pelvis pinned (replays e / f / g: girdle on, off, on with the re-seed; `record.py --pin | --reseed`).
`BodyTune.arm_reseed` (`Wrestler._arm_reseed`, after the plan): an arm with its elbow within `ARM_FOLD_EDGE` of the
stop and its hand more than `ARM_TOL` (3 cm) off is solved again, its four joints alone, from each of `ARM_SEEDS`
(forward folds and an arm up), and of the solves that reach the target the one nearest the planned arm is kept;
none reaching, the plan stands. Keeping any solve that came nearer reshuffled arms whose target lay inside the folded
arm's reach and switched between far-apart solves plan to plan (82 re-seeds in one episode). It fires on ~0.2-0.5%
of the live policy's plans, ~0.3% of the run time. Untrained (drills_advanced snapshot 2026-12-16, the gates of nine
stages, 650 paired episodes, `runs/probe/arm_reseed`): 2 gained, none lost, 169 episodes re-seeded. Baked in the same
day without an A/B (`BodyTune.arm_reseed`, on in `HUMAN`, both wrestlers).

## The IK's error cap (2026-12-20)

`Wrestler.plan`'s damped least squares caps each effector's position error at `wrestler.IK_CAP` (5 cm) per pass
before solving (clamped-error DLS); the targets themselves are unchanged. The policy asks the head 30-50 cm past where
the trunk's joints can put it on most steps. Uncapped, each of the four passes swung the trunk ~0.4 rad one way and
the next pass back, and the arms, solved for the shoulders the trunk had just moved, ended ~10 cm off their targets on
every step (strike and push alike; capped: 2-3 cm; `scripts\ik_probe.py`). Its phase-1 A/B (runs/ab_queue/ik_cap)
cut the IK's miss by 6.9 cm but lost drills_advanced 0 vs 12: the policy had used the uncapped solver's trunk
see-saw for its strike wind-ups. The user chose to continue from the capped arm rather than ease it in (swapped in as
the live policy 2026-12-19, the old one archived as `runs/median_drills_advanced_v19`); drills_advanced's eval went
0.30 -> 0.39 over the next chunks and the head cap's probation on top of it was kept. Baked in 2026-12-20
(`wrestler.IK_CAP`), on both wrestlers.

## The trunk's servo (2026-12-20)

Chasing why strikes look slow and their reach ghosts sit far from the hands (live policy, 2026-12-19 after a chunk under
`$SUMO_IK_CAP`): the asked hand -> slewed target was 1 cm, the IK's miss 3 cm, but the real hand ~30 cm off, two thirds
of it the trunk not where its joint targets put it (lumbar / thoracic 6-12 deg off, up to ~30). An arm rig (the policy's
recorded joint targets played back with A's pelvis pinned, feet clear, B away; scratch scripts, results in
`runs/probe/arm_rig_fixed/`, `runs/probe/trunk_servo_rig/`) showed the trunk wobbling 5-9 deg round its own slowly moving
targets with the arms held still and few joints at their force cap: at full effort its PD made a 1.9-2.3 Hz spring with
a damping ratio ~0.2 under the 63 kg above it (`kp` 4 x peak / rad, `kd_ratio` 0.03 s: the limbs' measured values, never
checked for the trunk). People's trunks by system identification: ~2.5 Hz in extension at a ratio ~0.5 (effective
stiffness ~4.8 kN/m on ~20 kg, damping ~314 N s/m: Moorhouse & Granata 2005 [Abs]; CDC-hosted reliability study [FT]),
~4.4 Hz side-bending standing (~15 kN/m; recurrent-LBP study's controls, 2009 [Abs]). Arm strength x2, arm damping x3 and
smoothing the policy's targets each closed little; the trunk's damping did most.

`BodyTune.trunk_servo` (stiffness x, damping x on top of `kd_ratio` x the raised stiffness) on the lumbar and thoracic
joints (`Wrestler.set_tune`: `kp_full`, `_kd_k`): `HUMAN` (2, 1.6), ~2.7-3.2 Hz at a ratio ~0.45 (the body before, (1, 1)). In the
rig the trunk's error 11 -> 7 deg, the hand's gap from the trunk 15 -> 11 cm. Untrained (`runs/probe/trunk_probe.json`,
the 2026-12-19 policy, 120 gate-like episodes a stage, paired): drills_advanced 0.33 -> 0.39 (17 gained, 9 lost), run
0.62 -> 0.70 (23 / 13), recover 0.66 -> 0.66 (7 / 7), pooled 47 / 29 (p 0.05); damping x2.2 alone pooled 42 / 24.
Baked in without an A/B (the user's call: no harm untrained): `HUMAN.trunk_servo`. Nothing built from the body needs rebuilding (docs/body_change_checklist.md): the
posture tables are static and a stiffer, better damped trunk only holds them better.

**The trunk's effort** (2026-12-29; braced by the hands' effort since 2026-12-31, trial trunk_brace; after the heading's yaw below: what keeps the trunk off its plan). The trunk's joints
(lumbar, thoracic) take their effort from the head's (`joint_effort_src` 4, as the neck), so the head's effort sets the
trunk's stiffness (`effort_floor` 0.05 + the rest x effort) and its force cap (`DRIVE_FLOOR` 0.15 + 0.85 x effort). The
policy keeps it low: p50 0.35 in drills_advanced (dodge 0.18, strike 0.38, lift 0.90), 0.20 in the run, 0.00 in
harder_perturbed. At least one trunk joint then sits at that cap on 80-94% of steps, and the trunk stays p50 8-13 deg
(worst joint) off its plan even with its targets still: not a slow follow, a weak one. It moves the hands p50 12 cm
(p95 33) in drills, the biggest part of their error (the tilt above ~8, the IK's miss ~4.5).
(Frozen live policy of 09:18; scratch `tilt/trunk_probe.py`, `trunk/`.)

Two fixes tried untrained (same seeds; the six evals below; the policy's own effort untouched, only what the trunk
and neck are driven at):
- **brace**: the trunk at the greatest of the head's and the hands' efforts (the arms working brace the trunk they ride
  on). Trunk error halved (worst joint p50 8.5 -> 5.0 deg with targets still; each joint p95 13-22 -> 7-13), the hands'
  trunk-made error p50 11.9 -> 6.2 cm, p95 33 -> 22.
- **tone**: the trunk at least 0.5. Hands' trunk-made error p50 9.2 cm.

| eval | base | brace (gained / lost) | tone (gained / lost) | trunk-only brace |
|---|---|---|---|---|
| drills_advanced | 0.50 | 0.50 (22 / 24) | 0.52 (21 / 21) | 0.49 (20 / 24) |
| run | 0.80 | 0.81 (7 / 7) | 0.79 (8 / 8) | 0.82 (7 / 5) |
| drills_simple | 0.67 | 0.66 (8 / 8) | 0.63 (6 / 10) | 0.75 (8 / 6) |
| harder_perturbed | 0.80 | 0.84 (11 / 6) | 0.84 (9 / 3) | 0.80 (7 / 6) |
| recover | 0.71 | 0.76 (7 / 2) | 0.76 (8 / 3) | 0.75 (5 / 2) |
| stand_perturbed | 0.58 | 0.72 (13 / 6) | 0.68 (10 / 5) | 0.78 (12 / 2, p 0.01) |
| pooled | | 68 / 53, p 0.20 | 62 / 50, p 0.30 | 59 / 45, p 0.20 |

None harms untrained; the balance stages lean up under both, strike under brace (8 / 4 of 25). brace is the one worth
a trial: it fixes the mechanism twice as well, and it is the human pattern (the trunk braced when the arms push or reach),
where tone stiffens a trunk the policy chose to relax. A stiffer trunk spends more of its joints' stamina, which the
evals include.

Why the policy doesn't stiffen it itself (same seeds, per-step reward terms, `trunk/terms_probe.py`):
- **The steady-head cost pays it to stay soft.** A stiff trunk carries the footsteps' and contacts' jolts up to the head:
  under brace the head term (head acceleration) goes -0.0052 -> -0.0088 a step in drills, -0.118 -> -0.164 in
  harder_perturbed, where it is the largest cost there is. Bracing the trunk alone, the neck left at its own effort, gives
  most of that (-0.0095, -0.147): it is the trunk, not the neck. Held tension (`cocon`) adds ~0.004 a step for 0.35 -> 0.8.
- **What it would gain is diffuse and later**: hands nearer their targets pay only through outcomes, in some types.
  The total per step did come out higher under brace (drills 0.33 -> 0.41, noisy; harder_perturbed 1.409 -> 1.421), so
  the low effort looks like a local optimum, not the best the policy could do.
- **It can't explore its way there**: every action's noise sits at the floor (std 0.10, `--min-log-std -2.303`), +-0.05
  of effort; reaching 0.7 from 0.35 means drifting against a cost paid every step.
- **One dial for trunk, neck and twist**: a person braces the trunk and steadies the head with the neck separately (the
  vestibulocollic reflex); here stiffening the trunk is the head's effort, which the head cost reads.

The trial (the user's call 2026-12-29: the trunk-only brace, the neck kept on the head's own effort; its evals in the
table's last column): `$SUMO_TRUNK_BRACE` (`wrestler.TRUNK_BRACE`, `Wrestler.brace_i`: lumbar and thoracic flex / lat at
max(head, hand_l, hand_r) effort, both wrestlers), queued 2026-12-29 as `runs/ab_queue/trunk_brace` after heading_hip
(both act on everything, so each runs alone), the same rule as heading_hip's: harmed rolls back, otherwise bake.

**Verdict** (2026-12-31 02:03, `runs/ab_queue/trunk_brace`, a 2-chunk window): HELPED, baked the same day
(`Wrestler.begin_step` braces the trunk always; the switch is gone). Against the rollback point
(`runs/median_drills_advanced_v27`), the same seeds: pooled 68 gained vs 55 lost (p 0.28); harder_perturbed 9 / 1
(p 0.02), recover 7 / 0 (p 0.016), stand_perturbed 7 / 4, drills_simple 8 / 5, goto_opponent 11 / 13, run 3 / 8 (p 0.23);
drills_advanced 19 / 23 (p 0.64), its strike type 2 / 7 (p 0.18) and the precision types pooled 5 / 10: the balance
stages gained as the frozen evals said, the hands' precision didn't (yet). The rung's difficulty climbed 0.024 in the
window against 0.005 over as many steps before, its chunk eval 0.53 -> 0.61; value loss 0.22 in the first 5 updates
(0.04 before), 0.04 after; KL and std unchanged.

## The heading's yaw (2026-12-28: measured; trial heading_hip HELPED, baked 2026-12-29)

`Wrestler.heading` reads the yaw off the pelvis's forward axis, `atan2(R[1,0], R[0,0])`. `Wrestler.plan`'s IK puts
the pelvis at `rotx(roll) @ roty(pitch)` under the heading with no yaw, so the limbs land in `Rz(yaw) Rx(roll) Ry(pitch)`,
whose yaw is the hip line's, `atan2(-R[0,1], R[1,1])` (exact for any pitch and roll; the forward axis's is off by about
roll x tan(pitch)). Found on shiko_2view's leg lift (roll to 57 deg, pitch to 27: 23 deg apart); the choreo lab's
puppet already measures in the IK's frame.

**How far apart in training** (the live drills_advanced latest of 2026-12-27, copied; every step of A, and B where it is
a wrestler; steps with the pelvis tilted under 60 deg, which drops only falls: there neither yaw means anything;
`runs/probe/heading_gap/`, `heading_gap.py`, `an.py`):

| stage | p50 | p95 | p99 | > 2 deg | > 5 deg | > 10 deg |
|---|---|---|---|---|---|---|
| drills_advanced (A) | 0.8 | 5.6 | 10.6 | 23% | 6.1% | 1.2% |
| drills_advanced (B, the dummies) | 1.4 | 7.8 | 16.1 | 36% | 9.9% | 3.4% |
| drills_simple (A) | 1.4 | 4.9 | 11.1 | 32% | 4.8% | 1.3% |
| goto_opponent (A) | 1.1 | 6.9 | 23.0 | 31% | 9.1% | 2.9% |
| harder_perturbed (A) | 0.6 | 3.9 | 6.8 | 20% | 2.4% | 0.5% |
| recover (A) | 0.9 | 5.4 | 15.8 | 29% | 6.0% | 2.0% |
| run (A) | 0.9 | 3.8 | 10.1 | 18% | 2.9% | 1.0% |
| stand_perturbed (A) | 1.5 | 5.0 | 7.3 | 39% | 4.9% | 0.4% |

So not small in the bouts either: the pelvis rides pitched (tilt 20-45 deg on 60% of steps: a crouch) and any roll
then turns the forward axis. By type the worst are pull_still (15% of steps over 5 deg), lift (8%), strike and push
(7%), belt (5%), recover's catch_side (71%: a sideways fall); dodge (0%), lunge and running (0%) the least. By tilt:
under 10 deg the gap stays under 1 deg; 20-30 deg p95 4 deg; 30-45 deg p95 6 deg, max 19. At a hand ~0.6 m out, 5 deg is
5 cm round the pelvis.

**Which yaw the limbs follow** (`heading_gap3.py`: the realized yaw, the best z turn of the pelvis's R times the IK's
commanded `Rx(roll) Ry(pitch)` transposed: where the limbs land relative to their targets if the joints reach the IK's
angles). Against it the hip line is far closer than the forward axis:

| stage | forward axis p50 / p95, > 2 deg | hip line p50 / p95, > 2 deg |
|---|---|---|
| drills_advanced | 0.97 / 5.2, 23% | 0.19 / 2.8, 7.4% |
| harder_perturbed | 1.04 / 5.4, 31% | 0.26 / 1.5, 2.4% |
| recover | 1.37 / 7.1, 36% | 0.23 / 1.7, 4.4% |
| run | 1.00 / 3.9, 24% | 0.17 / 1.7, 4.3% |

What's left is the pelvis's tilt not being the commanded one (residual rotation p50 7-9 deg, p95 19-33 deg): the IK
assumes the commanded pitch and roll, the body seldom holds them. No yaw can fix that part; it is a bigger, separate
mismatch between where the policy aims and where the limbs go, looked at below ("The pelvis's tilt").

**The pelvis's tilt** (2026-12-29; the live drills_advanced latest of 09:18, A only, steps under 60 deg of tilt;
`runs/probe/heading_gap/tilt_probe.py`, `tilt_an.py`, `tilt_patch.py`; the hand split in the session's scratch). The IK
plans the whole body as if the pelvis held the commanded tilt; the legs driven to that plan are all that turns it there.
How far off it is (the pelvis's up in its own frame, actual vs commanded):

| stage | p50 | p95 | actual pitch - commanded, mean (+ = less forward) |
|---|---|---|---|
| drills_advanced | 8.1 | 28.9 | +2.2 (push +7.5) |
| harder_perturbed | 6.2 | 19.0 | +3.7 |
| run | 9.5 | 27.2 | +8.4 |
| recover | 6.7 | 23.3 | +2.0 |
| stand_perturbed | 2.9 | 16.3 | -0.2 |

Split through the loaded foot (`R = R_foot P(q)^T`): the leg joints off their plan account for p50 9-14 deg (the knees
bent 4-11 deg more than planned on average, under load), and the planted foot not taking the tilt the IK planned for it
for p50 7-11 deg, which is the policy's own foot pitch / roll action (asked p50 8-15 deg on a foot that stays flat: it
uses foot tilt on a planted foot as ankle torque, a fair use of the action). The IK itself reaches its foot targets (miss
p50 under 2 deg). The two partly cancel, hence the smaller total.

What it costs the hands (drills_advanced; the hand's error against `targets_local`, heading frame): whole p50 22 cm,
p95 60. Of that the tilt is p50 8 cm (p95 28), the IK's miss 4.5 cm, and the joints not at their plan the most: the trunk's
joints alone move the hands p50 16 cm (p95 38), the arms' joints are p50 10-23 deg off theirs. So the tilt is a third of
the hands' error at most, the trunk's lag the larger part.

Tried on the frozen policy (same seeds, 80 drills episodes, 40 harder_perturbed): the hands and head solved for the
pelvis's actual tilt, the feet's targets turned with it (the legs' plan unchanged, checked to 1e-13 deg): hands' error p50
22.1 -> 20.3 cm, p95 60 -> 53, but the tilt grew (p50 8.1 -> 10.0, p95 29 -> 34; the trunk, aimed by the head, leans
against the tilt and its reaction pushes the pelvis further). Only the hands (their targets turned into the commanded
frame, trunk and head as before): p50 22.1 -> 21.4, p95 60 -> 57, tilt p50 9.3. harder_perturbed unchanged. Not worth a
trial on its own: the trunk's lag is the bigger target. The hands-only variant is the safe form if it is wanted later
(a few lines in `plan`; `tilt_patch.apply_hands`).

**The callers** (54 calls; what the hip line would change in each):
- Observation (`env.observe`, `env.py` ~1452, ~1762 and `heading_xy` ~1828; `stages/base.py command_obs` via `_yaw_of`;
  the stages' `privileged_obs`: standing, carry): everything the policy sees of itself, the opponent, the goal and the
  facing command turns by the gap. A trained policy has learnt the forward-axis frame, so the switch moves its inputs by
  ~1 deg typically, 5-10 deg on the worst steps.
- The action's decode (`Wrestler.targets_world`, `label_ghosts`, `reach_ghosts`, the reset at ~1450): targets, the
  replay's reach and label ghosts. With the hip line they sit where the IK sends the limbs (the ghosts drawn up to 23 deg
  round from the IK's aim in rituals, ~5 deg on 6% of drill steps).
- Helps and labels that place limbs in the heading frame (drills: `_yank_prior`, `hand_hold_prior`, `_lift_prior`,
  `_plan_prior`, `_hands_back`, `_clinch`, `_dodge_strafe`, `_turn_label`; carry `_place`, `_lean_build`, `_tilt_build`,
  `_walk_label`; `recover.py` ~325; `belt_spots.py`; `bout._gaze_prior`; `gait.py` ~433, ~736): today their hand and
  foot targets land rotated by the gap from where they meant; the teacher's labels would get more accurate.
- Rewards and facing (`_yaw_of`: `base.py` facing command ~431, drills' opponent commands ~1407-1535, bout ~401,
  continuation, controls; `run.py task_reward`, `locomotion.balance`, `choreo.tracking`, `standing.perturb`,
  `recovery.reset`, `run_starts`): facing errors and body-frame speeds move by the gap; their gates' thresholds are tens
  of degrees, so little.
- Kimarite (`kimarite.py` ~166, ~195): which side of the loser's midline a grip or trip is; a bout's naming at the margin.
- Tools (showcase, `ik_probe`, `turn_probe`, `lift_hybrid`): follow the switch.
One plus: the forward axis's yaw is undefined as the pelvis pitches toward 90 deg (bowing in, falling forward), which a
crouching sumo does far more than rolling toward 90 deg, where the hip line's is undefined.

**Goldens**: with the hip line patched in (`runs/probe/heading_gap/golden_hip.py`, in-process, no file changed) all 103
cases differ, from the first step's observation on (unpatched: all 103 ok). Expected: any tilt changes the digest.

**Recommendation**: a trial (docs/trials.md), the user's call 2026-12-28: the gap matters well outside rituals (a
quarter of drill steps over 2 deg), and the hip line is the IK's own frame, so observation, helps, labels and ghosts
would agree with where the limbs go. That is worth having on its own merit, so the trial asks only whether the run can
go on learning under it. The spec is `runs/ab_queue/_specs/heading_hip/` (`spec.json`, `"phase": "live"`, no
`touches`: it acts on everything, so it runs alone; `probation.py`): after 4 chunks HARMED (roll back) if the evals
pooled are worse than the rollback point at p < 0.01 or drills_advanced at p < 0.05, otherwise HELPED (bake), with no
NOT HELPED. Reported beside the verdict: per eval and per drills_advanced type (the precision types belt / strike / lift
/ pull_still pooled), the rung's chunk evals in the window against as many before, its difficulty climb over the
window's steps against the same steps before, and the learner's explained variance, value loss, KL and std (first 5
updates, the rest, before). Tried on pull_power's live window, the learner rows caught that switch-on: value loss 0.23
in the first 5 updates, 0.06 before, 0.05 after. The switch was `$SUMO_HEADING_HIP`.

**Verdict** (2026-12-29 21:22, `runs/ab_queue/heading_hip`): HELPED, baked the same evening (`Wrestler.heading` takes
the hip line; the switch is gone). Against the rollback point (`runs/median_drills_advanced_v23`), the same seeds: pooled
88 gained vs 61 lost (p 0.03); drills_advanced 30 / 20 (p 0.20), drills_simple 14 / 3 (p 0.013), stand_perturbed 12 / 6,
goto_opponent 10 / 7, run 7 / 12 (p 0.36), the rest even. The rung's difficulty climbed 0.041 in the window against
0.060 over as many steps before; the learner's value loss rose in the first 5 updates (0.22, 0.05 before) and settled at
once (0.05); std and KL unchanged.

**The drop at switch-on** (2026-12-28, `drop.json` there): the live policy of 19:41, frozen, on the trial's 10 evals with
the hip-line yaw off and on, the same seeds. Nothing dropped: pooled 54 gained vs 50 lost (McNemar p 0.77). Per eval
(off -> on, gained / lost): drills_advanced 0.50 -> 0.55 (19 / 14 of 200), run 0.89 -> 0.89 (3 / 6), goto_opponent 0.89 ->
0.86 (5 / 8), drills_simple 0.68 -> 0.64 (4 / 7), crouch_walk 0.93 -> 0.99 (2 / 0), harder_perturbed 0.82 -> 0.87 (9 / 4),
recover 0.81 -> 0.80 (4 / 5), stand_perturbed 0.58 -> 0.62 (7 / 5), shikiri_rise and walk_perturbed unchanged. In
drills_advanced only push moved past chance, upward (0.44 -> 0.76, 10 / 2 of 25, p 0.04: one type of 8, so a hint at
most); strike 0.76 -> 0.64 (1 / 4) and own 0.88 -> 0.76 (2 / 5) went the other way, within chance. The policy
carries over to the new frame unharmed, so the window starts from no dip: a harm verdict would mean training under the
new frame went wrong, not the switch itself.

## The ankle's range (2026-12-31)

Two joints per ankle (config.py): `ankle_flex` (positive dorsiflexion, toes up) and `ankle_inv` (mirrored; positive is
eversion, the sole turned out, so inversion is its low end). The foot's toe-in / toe-out is the hip's rotation; the
box sole has no toe joint and no midfoot. Against a person (the human column is textbook ranges, from memory, not
checked against a source here):

| motion | ours | human | notes |
|---|---|---|---|
| dorsiflexion | 47 deg (0.82 rad; was 40, 0.70, until trial ankle_dorsi baked 2027-01-01: pooled 81 gained vs 72 lost, p 0.52) | ~40 healthy, 45-50 athletes (weight-bearing lunge test) | the pose lab's grips ask 41-67 for 23 of 40 poses (docs/grip_rung.md) |
| plantarflexion | 46 (0.80) | 40-55 (50 textbook) | fine |
| inversion | 35 (0.61; was 23, 0.40, until trial ankle_inv baked 2027-01-01: pooled 76 gained vs 83 lost, p 0.63) | 30-35 | the policy's deep squat sat on the 23 stop (below) |
| eversion | 23 (0.40) | 15-20 | kept: the missing midfoot's roll onto the foot's inner edge stands in for it |
| toes (MTP) | none | 60-90 extension | a passive toe hinge was prototyped and removed (docs/experiments.md "Toes") |
| torque, dorsi / plantar | 45 / 235 N m | ~42 / 122-200 (median-man isometric) | plantar on the strong side |

What the squat tests said (docs/experiments.md "How low can the bodies squat?"):
- **By IK, hips over the feet**, the narrow crouch stops on dorsiflexion: hip height 0.70 of standing at 40 deg, 0.60
  at 47; hips 7.5-10% of height back, full depth whatever the ankle. The wide stance (toes 45-90 deg out) stops on
  eversion and the hip's rotation / abduction ends at 0.36-0.53, not on dorsiflexion.
- **The policy itself** (`scripts\crouch_cap.py`: the ladder's policy in crouch_walk, a press-backed ceiling lowered
  from 1.0 to 0.35 over 16 s) takes every eval body to 0.36-0.45 with the hips back and the trunk folded: 0.37-0.43 at
  40 deg, about the same at 47 (the stop matters for reaching forward onto an opponent, not this still squat). Its
  squat pressed the inversion stop (23-25 deg used, at the stop); at 35 it used 28-36 deg, depth unchanged.

## The pipeline (policy 50 Hz, physics 200 Hz)

| # | Stage | Now | Human | Kind |
|---|---|---|---|---|
| 1 | Action ranges: hand / foot reach (`t_pos`, `t_neg`), `FOOT_RANGE`, `TWIST_RANGE`, `GAZE_RANGE`, `PELVIS_PITCH_RANGE`, `PELVIS_ROLL_RANGE` (2026-12-12), hip height (0.42-1.05), walk command top `c_top` 3.5; per-dim caps past +-1 on the human body (`A_LO / A_HI`, `BodyTune.wide_caps`) | | the body's reach | technical: must not limit (the high shiko's audited 2026-12-12, docs/ceremonies.md) |
| 2 | Gait generator (`sumo/gait.py`): target offsets, foot yaw / pitch, `tau_ff`, the jog share | | none (a scaffold) | technical |
| 3 | Hands' and feet's target filter (two poles) | 8 Hz | none as such; content of human moves is under ~13 Hz (below) | technical: 8 Hz takes ~30% off a 100 ms punch's peak speed |
| 4 | Target slews | hands / feet 15 m/s (opened 2026-11-26); head 1.5 m/s; foot angle, twist, gaze, pelvis pitch 6 rad/s (feet +14 x jog) | none | technical: head and angle slews still limit |
| 5 | IK (the elbows' swivel in the arms' nullspace, `BodyTune.elbow_swivel`, above) | 4 iterations a control step, 0.15 rad per joint per iteration (30 rad/s) | none | technical: under a pro's elbow (33 rad/s) |
| 6 | Joint PD: `kp` = 4 x peak / rad, `kd` = 0.06 s x `kp`, velocity target `qd_des` only by the jog share | | a reference moving along the planned path, resisted deviations, modest stiffness (below) | human-like in form; values not; the zero velocity target outside the jog kept (deferred 2026-11-30): a 60 ms lag (30 after `gains`) that caps neither force nor speed, where the obvious velocity target differentiates the policy's target dither (Deferred, below) |
| 7 | Effort: `kp` floor `EFFORT_FLOOR` 0.2, force cap floor `DRIVE_FLOOR` 0.15 | | co-contraction, neural drive | human in form; floor 5-8x a relaxed human's stiffness; held tension priced from `cocontraction` (H 0.58-0.66), free before |
| 8 | Internal model: gravity / Coriolis compensation, gait `tau_ff` | | the brain's internal model | fine |
| 9 | Activation (first order) | 30 ms rise and fall | 10-15 ms rise, 40-50 ms fall | human goal |
| 10 | Isometric peaks per joint and direction | `JointSpec` | measured (below) | human goal |
| 11 | Torque-angle (Gaussian, floor `LENGTH_FLOOR` 0.25) | | measured; ends of range 0.14-0.2 | human goal |
| 12 | Torque-velocity (Hill, `HILL_K` 0.45) | legs vmax 120 / 140 / 100 (an effective curve, 2026-11-24); arms 15-20; spine 6-8; neck 8 rad/s | sport joint speeds (below) | human goal; arms, spine, neck far short |
| 13 | Eccentric boost | +50% | +20-40% mean, athletes to +50-80% | fine |
| 14 | Stamina (joint and body) | `StaminaConfig` | | separate question |
| 15 | Joint ranges, soft limits | `JointSpec.range`, `solreflimit`; `BodyTune.ranges` overrides (hips `HIP_WIDE` behind `$SUMO_HIP_WIDE`, A/B `hip_wide` 2026-12-12) | adult norms; a rikishi's high shiko: hip abduction ~90 deg, rotation ~57 deg (docs/ceremonies.md) | human goal (hips audited 2026-12-12) |
| 16 | MuJoCo passive joint damping | 3 N m s/rad, every joint | relaxed knee / elbow ~0.15-0.25; a 150 kg body est. 0.3-1 big joints, <=0.1 small | technical where it exceeds human: braking ~100 N m on a 33 rad/s elbow |
| 17 | MuJoCo armature | 0.05 kg m^2, every joint | none (numerical) | technical, kept: weighs only on the light joints (swing-foot ankle +209% / +586%), where it keeps the explicit joint PD stable; limits no human movement (Deferred, below) |
| 18 | Missing: tendons (series elasticity), passive muscle stiffness | none | half the arm's throwing power is elastic (Roach 2013) | an effective vmax stands in |
| 19 | Sensing delay | none (one control step) | spinal reflex 40-60 ms, postural 60-120 ms, visual 150-200 ms | in our favour; adding it is a choice (open) |
| 20 | Strength scaling | (mass x height)^0.85 | follows fat-free mass; sumo weaker per kg than other heavy athletes (Kanehisa 1997, 1998); longer fascicles (+44% VL, Kearns 2000) | open: needs a roster change |
| 21 | Holds (`GripConfig`): mawashi 1500 N per hand at grip 1 for strength 1.5 (1000 until 2026-12-08), flesh 180 N, slipping past 8.5 / 6 cm | | hook grip on a cloth belt: near a strap-less deadlift's ~1200-1500 N per hand, an elite farmer's walk's ~1500-1700 (ballpark, unsourced) | human goal, near its top |

## Human values, by stage

### Control (stages 3-7, 16)

- **The PD's analogue.** During a move a person holds a reference travelling along the planned
  path: a hand pushed off its path returns to it, "a moving attractor point" (Won & Hogan 1995
  [Abs]); fast moves are braked by an antagonist burst that is part of the command (triphasic
  EMG, Hallett, Shahani & Young 1975 [Abs]); in fast moves the virtual trajectory is N-shaped,
  overshooting and coming back (Latash & Gottlieb 1991 [Abs]). So the honest PD is
  `kp (q_ref - q) + kd (qd_ref - qd)` with `qd_ref` the planned (filtered) target's velocity at
  all times: what the jog does now, everywhere. Damping toward rest is the artefact.
- **Stiffness** scales with torque: elbow 10.2 N m/rad + 3.11 x torque, shoulder 6.6 + 3.03 x
  torque (Franklin & Milner 2003 [FT]); ankle linear in torque (Weiss, Kearney & Hunter 1986
  [Abs]). So ~3 x T_max per rad at maximum (ours: 4, slightly stiff) and ~0.1-0.15 x T_max per
  rad relaxed (ours at effort 0: 0.8, 5-8x).
- **Damping.** Elbow damping ratio 0.1-0.5, barely changed by effort (Xu & Hollerbach 1998
  [FT]); arm endpoint damping ratio consistent across conditions (Perreault, Kirsch & Crago 2004
  [Abs]); ankle in stance B ~0.03 N m s/rad/kg (Rouse et al. 2014 [Abs]). B/K ~0.005-0.03 s
  (est.); ours 0.06 s.
- **Passive damping.** Knee pendulum B ~0.16 N m s/rad (Valle et al. 2006 [FT]); whole lower
  limb 2.24, upper 0.39 (Milan thesis [Snip]); elbow 0.22 (TU Delft [Snip]).
- **Bandwidth.** Fastest finger tapping 6.5 Hz [Snip]; physiological tremor 7-11 Hz [Snip];
  punch motion capture keeps content under ~12 Hz (Piorkowski, Lees & Barton 2011 [FT]). A
  0.5 m minimum-jerk reach in 100 ms through our two-pole filter (est.): 8 Hz 9.4 -> 6.5 m/s
  peak and 60 ms late; 15 Hz 8.1; 25 Hz 8.8. 99% of its velocity energy is under 13 Hz (9 Hz at
  150 ms). The policy's Nyquist is 25 Hz.
- **Hand and foot speeds.** Punch contact speeds 8-9.3 m/s, hooks to 11-12 (Piorkowski 2011
  [FT]; Walilko, Viano & Bir 2005 [Snip]; Whiting et al. 1988 [Abs] 6.6-12.5); peak hand
  acceleration in a 100-150 ms straight est. 150-300 m/s^2 (IMU means 66-94, [Snip]); sprint
  swing foot relative to the hip est. 10-12 m/s.
- **Latencies.** Short-latency stretch reflex 20-60 ms, long-latency 50-100 ms, postural ~90-100
  ms, electromechanical delay ~10-50 ms (Nordez et al. 2009 [Abs] 11.6 ms evoked).

### Muscles (stages 9-13)

Anderson, Madigan & Nussbaum 2007 [FT] fits each lower-limb direction in our form (young active
men, 75 kg x 1.75 m): isometric hip ext / flex 207 / 145, knee 210 / 112, ankle PF / DF 122 / 42
N m; knee extension's vmax ~20 rad/s, K 0.33 (dynamometers top out at 8.7 rad/s and understate
sport). Holzbaur et al. 2007 [FT]: elbow flex / ext 80 / 61, shoulder abd / add 74 / 94, wrist
26 / 14. Neck ext / flex / lat / twist 52 / 30 / 36 / 15 (Vasavada, Li & Delp 2001 [Abs]);
trunk twist 91 (McGill 1991 [Abs]).

Joint speeds in sport, rad/s:

| | measured | source | ours |
|---|---|---|---|
| shoulder internal rotation, pitching | 115, to ~157 | Fleisig et al. 2017 [FT]; Roach et al. 2013 [FT] | 15 |
| elbow extension, pitching / straight punch | 40-42 / 22-41 (pro 33) | same; Boira Bernabeu 2016 [Abs] | 20 |
| upper trunk / pelvis rotation (world), pitching | 19 / 10 | Fleisig 2017 [FT] | spine 6-8 |
| thigh in stance at 10 m/s | ~10 (mean) | Clark, Meng & Stearne 2020 [FT] | hip 120 (effective) |
| knee extension, late swing | ~20 | [Snip] | 140 (effective) |

Roach 2013: elastic energy stored in arm cocking supplies about half the rotation's power, and
"the triceps alone are not powering" the elbow's 2434 deg/s. So an effective vmax standing in
for tendons is as justified for the arms as for the legs.

Activation: 10 / 40 ms (Zajac 1989, OpenSim's defaults), 15 / 50 ms (Thelen 2003). Eccentric:
1.2-1.4x isometric voluntary, athletes higher (Hahn 2018 [FT]). Torque-angle ends of range:
knee extension 0.14 at full extension, plantarflexion 0.17 plantarflexed, hip extension 0.20
hyperextended (Anderson 2007).

### Feats the body must manage (lifts, 2026-12-22)

Real lifts the human body must be strong enough for, whether or not a policy ever learns them (`data/body_feats.json`
has the figures and sources; each confirmed a full lift from video): built at the lifter's height and weight against the lifted one's, the body's muscles must
be able to hold the lift in its best posture for the time given.

| bout | lifter | lifted | lifted / lifter | what |
|---|---|---|---|---|
| Haru 2015 d15, yorikiri | Tochinoshin 191.5 cm, 162 kg | Gagamaru 185 cm, 199 kg | 1.23 | full lift, walked out |
| Natsu 2026 d13, tsuridashi | Wakatakakage 183 cm, ~137 kg | Tobizaru 173 cm, 135 kg | 0.99 | brief, high |
| Nagoya 2010 d14, tsuridashi | Tochinoshin 191.5 cm, 159 kg | Yoshikaze 178 cm, 139 kg | 0.87 | carried ~3 s |
| Hatsu 2020 d13, ashitori | Enho 168 cm, 99 kg | Abi 185 cm, ~152 kg | 1.54 | full lift ~1 s (recorded as a leg pick) |

Measured against them (2026-12-22, `runs/probe/torque_need`): the carry rung's tilt start, a 119 kg A holding a same-size B
on the belly at full weight, needed 1.4-2.3x the spine's and hips' extension capacity (lumbar 349, thoracic 209, hip 312 N m
each on the median; B's centre of mass 0.38-0.56 m before A's lumbar, ~480-830 N m). Published strong heavy athletes:
trunk extension ~450-600 N m (rugby forwards 452 at ~93 kg, Doran & Naidoo 2021 [FT]; judoka 460 at 75 kg, Barbado et al.
2016 [FT]; untrained men 241 at 78.5 kg, Anders et al. 2026 [FT]), L4/L5 moments in maximal lifts ~790-990 N m (strongmen
792 in a tire flip, McGill et al. 2009 [FT]; powerlifters 988 group mean, Cholewicki, McGill & Norman 1991 [Abs]); hip
extension 0.161 x weight x height isometric (Anderson 2007 [FT], ~338 N m at 119 kg x 1.80 m).

**The check** (`scripts/feat_check.py [--feat ID] [--strength JOINT=K] [--cop-ahead M]`): statics of each feat's pair,
B resting on A alone; a CMA-ES search over A's posture (pelvis, hips, knees, spine, soles flat; B's tilt and height)
for the least worst joint ratio (need / capacity), the centre of mass kept over the soles and the hands within reach of
the belt (`runs/feat_check/`). Today's body manages all four (worst ratio, the lumbar's: 0.41-0.97) leaning back: pelvis
at the action's end (-0.6 rad), spine extended, hips straight, knees 0.6-1.2, B tipped 0.3-0.5 onto the chest. A
stronger trunk extension (lumbar x1.3, thoracic x1.8; tried behind a switch, deleted) wasn't needed: held still in that posture,
today's back carries all of B for a second and more in every pair (`runs/probe/feat_replays/feat_start_fixed/old_back`),
and untrained it cost walk_perturbed, stand_perturbed and drills_simple 10-17 points (`runs/probe/trunk_ext/log.txt`).
**What held the posture back** was the action's reach: the head 0.46-0.64 m behind its neutral spot (head target
action -1.4 to -1.7, -1 reaching ~0.36 m) and the gaze 1.1-1.5 up; clipped, the IK folded the lumbar into flexion
(-0.2 -> +0.9 rad) to bring the head to the clipped target, so the held lean collapsed in 0.2 s. The caps
now open them (`wrestler.A_LO[12]` -2, `A_HI[24]` 1.75), and `Carry.start_lean` starts half the carry episodes in
that posture, the knees solved for balance (both baked 2026-12-22 after a chunk on the ladder: carried 0.538 -> 0.556,
belly 0.145 -> 0.170, drills_advanced within its noise; untrained, the head's reach moved no rung). Held still on the
rung's own pairs at full weight:
all of B held a median 1.3 s, 9 of 12 a second or more, against 0.17 s and none from the tilt start
(`runs/probe/lean_start/`).

**On one leg** (`feat_check.py --stance one`, 2026-12-24): the feats were walked, and a step stands on one leg, so the
same hold on the left leg alone, the right foot lifted clear: the whole pair through one sole, its centre of mass over
that sole side to side as well, the search also turning the stance hip, rolling the pelvis and leaning the trunk
sideways. Today's body manages all four (worst ratio 0.83-0.93; two feet 0.41-0.97), with ~10% to spare and everything
near its limit at once: lumbar extension 0.83-0.90, the stance knee 0.79-0.93, hip extension 0.61-0.90, hip abduction
0.27-0.89, ankle 0.05-0.90 (Gagamaru: lumbar 0.90, knee, ankle and hip abduction 0.89). A held stance is stricter than a
slow walk's, which never stops its centre of mass over one foot. Its search is noisier (12 dimensions; 60 generations
found 1.07 and 1.44 for Gagamaru and Abi where 150 from two seeds found 0.83-0.90): `--gens` 150 by default there.

## The schedule: from the trained body to the human one (done; removed 2026-12-04)

One level, **H** from 0 (the body the live policy trained on, 2026-11-26: hands' and feet's slew
15 m/s behind an 8 Hz filter, velocity target only by the jog) to 1 (the human body), then on to
`TOP` (1.08) for costs that move the trained habits toward a human's on that body. Each
factor below has its own window of H and lerps across it, in an order chosen so the factors that
only add capability come first and the ones that remove a crutch the policy leans on come last,
each alone in its window (so a drop in success points at one factor).

| window of H | factor (decisions) | past (H at the window's start) | goal |
|---|---|---|---|
| 0.00-0.08 | `reach` (8): vmax shoulder flex / abd 15 -> 30, rotation 15 -> 120, elbow 20 -> 50, spine 6 / 8 -> 20 / 25, neck 8 -> 15; elbow 75 / 55 -> 90 / 70, shoulder abd / add 70 / 100 -> 85 / 110 N m | as now | sport speeds with an effective (tendon) curve; trained-level arm strength |
| 0.08-0.16 | `technical` (8): head slew 1.5 -> 15 m/s, angle slews 6 -> 30 rad/s (behind a two-pole filter eased in from 50 to 18 Hz), IK step 0.15 -> 0.4 rad | as now | never the limit |
| 0.16-0.24 | `activation` (8): 30 / 30 -> 12 / 45 ms rise / fall | 30 / 30 | 12 / 45 |
| 0.24-0.30 | `passive` (10): joint damping 3 -> 1 N m s/rad (legs, spine; the ankles keep 3) / 0.3 (arms, neck), geometric (each step cuts the same fraction; linear until 2026-11-28, whose last step 0.298 -> 0.30 failed three times) | 3 | measured human passive damping; at 3 the damping alone caps an unloaded elbow at ~12 rad/s and shoulder rotation at ~10 (punches ~25-35) and gives 9-51% of all braking for free (`brake_probe.py`) |
| 0.30-0.58 | `gains` (16, 0.60-0.74 until 2026-11-30): `KD_RATIO` 0.06 -> 0.045 s (to 0.03 until 2026-12-02; the rest is `damping`), `EFFORT_FLOOR` 0.2 -> 0.05 | 0.06, 0.2 | human B/K, relaxed stiffness |
| 0.58-0.66 | `cocontraction` (6, added 2026-12-01): held tension's cost `cocon` 0 -> 0.04 a step per unit of mean effort over 0.3 | 0 (stiffness free) | a muscle pays to co-contract; relaxed by default, braced by choice |
| 0.66-0.90 | `filter` (24; 0.66-1.00 until 2026-12-02, 0.58-1.00 2026-11-30, 0.74-1.00 before): hands' and feet's cutoff 8 -> 18 Hz | 8 Hz | over every human move's content, under Nyquist |
| 0.90-1.00 | `damping` (8, split out of `gains` 2026-12-02): `KD_RATIO` 0.045 -> 0.03 s | 0.045 | human B/K (~0.005-0.03 s; damping ratio 0.1-0.5 at our stiffness and the knee's inertia is ~0.005-0.02). Last, behind the filter: ~90M steps at 0.03 after gains and the policy still did better untrained at 0.045 (run 0.24 -> 0.36, goto_opponent 0.46 -> 0.64, every gate up, 80 vs 34 flips; 0.09 too much; `runs/probe/human/diag/diag10.py`) |
| 1.00-1.08 | `locks` (6, added 2026-12-04 at H 1): locked joints cost (`Stage.posture_terms` "lock_knee" / "lock_elbow", now `stages.lock_units`): per knee, its straight stop's constraint torque over 50 N m x mass / 75 kg, capped at 3, weight 0 -> 0.05; per elbow, (1 - angle / 8 deg)^2, weight 0 -> 0.01; per hand (added 2026-12-05), its asked target's distance past the arm's reach (`Wrestler.overreach`) over 0.2 m, weight 0 -> 0.005 (0.02 since 2026-12-04, with the hands' dims left out of the anchor: train.py `ANCHOR_FREE`) | 0 (a stop carrying the load is free: the effort cost reads muscle torque) | knees and elbows short of straight unless a move needs it. The H 1 policy (`scripts/lock_check.py`, `runs/probe/lock/`) landed ~1 in 8 of recover's and the run's footsteps on a straight knee (the stop then up to ~160 N m) and hung its elbows within 3 deg of straight 70-95% of the time in every stage but recover; zero actions hold both at ~20 deg. At the goal it averages ~1-2% of recover's and the run's reward a step (peaks 0.15 at a locked landing). The elbow cost alone moved nothing over its first chunks: the hands were asked 18-21 cm past reach standing, walking and rising (8-9 cm in goto and the drills), where the IK holds the arm straight whatever the action does, so no nearby action was cheaper; the overreach cost is the `bound` cost's case in task space (a clamp would only repeat what the IK already does). At 0.005 it moved nothing in ~6M steps either (`runs/probe/lock/reach_2040.txt` vs `reach_2236.txt`: ~20 cm still), with the run's `--anchor` pulling every action dim, the hands' included, toward the starting policy on the rehearsal workers; at 0.02 out of the anchor ~20 -> ~15 cm and stalled. The hand cost was removed 2026-12-05 for the reach clamp ("The reach clamp" above), which does more than the IK did: it clamps after the exploration noise, so the noise lands on a bent elbow |

A factor's step is its window's width over its decisions, so it takes at least that many
(~180k steps each): 100 in all, ~18M steps if nothing ever holds (~100 / 18M while velocity was
scheduled).

**Deferred** (written, `only=` probes them, out of the schedule):
- `velocity` (from 2026-11-30; scheduled 0.30-0.60, 50 decisions, from 2026-11-26): the PD's
  velocity target outside the jog, 0 -> 1; the jog's own share stays as trained. It broke the rung
  once (2026-11-26, opened over 6M steps by the clock, episodes halved, no recovery in 9M), and on
  the schedule H stalled at 0.34-0.36 (share ~0.15-0.2) for a day. Why (runs/probe/human/
  `ik_trace.py`, `dither_split.py`, `vel_probe.py`, `vel_stats.py`, at the 2026-11-29 23:30 policy,
  200 paired seeds): its form, `(q_des - q_prev) / ctrl_dt`, differentiates the policy's own foot
  targets, which alternate every control step (raw 10-13 m/s RMS, lag-1 autocorrelation -0.5 to
  -0.7; the gait's offsets are smooth, ~40 m/s^2, and the IK solved to convergence asks the same).
  At share 0.5 that is ~410 N m on the knees (about their strength), the legs alone carrying it
  (spine, neck and arms: no cost), and success down 0.35-0.67 a stage. The gait's planned velocity
  through the IK in its place is gentler (0.5: +0.02 to -0.12; knees ~100 N m) but costs 0.13-0.44
  at 1.0, and on the run rung it does worse at any share (at the jog's share -0.09, 0.5 -0.20, 1.0
  -0.39), which loses only -0.045 +- 0.06 with no velocity target at all. Without it the PD trails a
  moving target by kd/kp, 60 ms now and 30 ms after `gains`: a delay, not a cap on force or speed
  (the muscle limit is on the whole command, so a target led far enough reaches it); what it costs
  is the target's meaning (the gait's planned feet land late, the policy's targets carry a lead).
  To revisit: smooth the policy's targets first (a CAPS-style loss on its mean action), then use the
  filtered target's own velocity.
- (`passive` was here until 2026-11-27: its chatter with fast activation turned out to be the
  one-filter activation's peak hold, below; with the pair it holds still, so it is scheduled.)
- `armature` (from 2026-11-29; scheduled 0.30-0.36, 0.05 -> 0.01, for a day): kept at 0.05 as a
  technical stage that limits no human movement. Measured on the median body standing (mass
  matrix diagonal), it only weighs on the light joints: the swing foot's ankle flexion +209% and
  inversion +586% of their own inertia, shoulder rotation +180%, neck twist +89%, elbows +36%,
  hip rotation and neck ~+22%; hips' flexion / abduction, knees, shoulders' flexion / abduction
  and spine under 6%. There it keeps the joint PD stable: computed in Python and held through each
  5 ms step, its damping is explicit, unstable past kd x dt / I ~ 2, and the ankle flexion sits
  at 7 with 0.05, 15 with 0.01 (inversion 1.5 -> 4.7, shoulder rotation 1.7 -> 3.4). At 0.05 the
  ankle still swings the foot 0.5 rad in ~40 ms on 50 N m (its peak ~430), servos at ~24 Hz at
  full effort (11 at the floor), and in stance the foot moves the whole body. The window was slow
  going (0.300 -> 0.333 in ~25M, footwork forgetting). To reach 0.01, move the joint PD into
  MuJoCo's actuators (kv integrated implicitly).
- `angle_floor`: `LENGTH_FLOOR` 0.25 -> 0.15 changed nothing on 144 episodes: the floor only
  binds at the shoulders' extremes. Our Gaussian torque-angle curves are broader than Anderson
  2007's; the widths are what to match, not the floor.

**Each episode** draws its own h from [H - 0.05, H] (clipped at 0), so the policy sees a spread
just behind the frontier, never past it. Only wrestler A's body follows it: B is driven by
frozen policies (drill dummies, earlier rungs' bests), so B stays at H = 0 until those are
retrained.

**Pacing** (train.py `HumanCallback`, `human.Pacer`): H moves only by success, like difficulty, but on a signal
difficulty doesn't move: the rehearsed stages (beaten rungs at fixed dials). Each rehearsed
stage's success rate is kept over its last episodes; the reference is its rate over its first
150 episodes (`ref_episodes`, several windows; until 2026-11-27 one window's 20-40, which drew
references up to 0.26 too high, so R averaged 0.77 on an unchanged body and H never climbed).
Every window, R = the episodes-weighted mean of (rate / reference), each capped at 1.2:
- R >= 0.85 (0.9 until 2026-11-29: R sat at 0.80-0.90 a few steps into each window), the rung's own difficulty hasn't fallen since H last moved and no ups are held: H += step;
- else hold. H never moves down (hold-only since 2026-11-30, `Pacer.backslide` False).

Until 2026-11-30 it also backslid: R < 0.75 (or the rung's difficulty 0.03 under its high water since
the last down move) took a step down, floored at its high water - 5 steps, ups held 2; R < 0.6 (or the
rung 0.06 under) went back to the factor's window start, ups held 4. At one level R swings ~0.5-1.1
between windows, so this mostly turned noise into a random walk round R ~0.8 (overnight 2026-11-29:
0.342 -> 0.360 -> 0.342 -> 0.354, then one window at R 0.49 back to 0.300, the window's start), taking
the policy away from the body it was learning. A step is small and the domain smooth: a policy failing
somewhat more still sees plenty of success to learn from, and a factor it can't learn (the velocity
target's dither, 2026-11-30) shows as a hold with R sliding instead of hiding in the hunting.
`backslide=True` restores it.
A decision reads 600 rehearsal episodes; a stage counts once it has 40, its reference is complete
and at least 0.1. Episodes begun before H last moved don't count. (300 / 20 and holds of 3 / 6 until
2026-11-28: at one level R swung 0.62-1.10 between windows, single stages 0.03-0.41, and H wandered
0.275 <-> 0.300 on the noise; twice the window cuts R's noise by ~0.7.)

**Judged on deterministic episodes** (`train.py --human-judge det`, `ladder.py --human-judge det`;
2026-11-30). By default R reads the rehearsing workers' own episodes, which play sampled actions:
the policy's mean plus its exploration noise (std ~0.48, the hands 0.65-0.79). With `det`, every
worker also holds a judge env on the rehearsed stages (`sumo/worker_rollouts.py` `set_judge`) and
plays it `--judge-steps` (64) steps a rollout with the mean action, off the books (nothing of it
reaches the buffer; ~12.5% more work a worker); its finished episodes at exactly H feed the pacer at
each rollout's end. A decision then reads 150 episodes, a stage counts from 8, references average 50
(`Pacer.JUDGED`: deterministic rates are higher and steadier). Each judge keeps its own references
(state "judge", the other's under "refs_by"), so a switch retakes them at the level it switches at.
Why: at the 2026-11-30 stall (H 0.4115, 45 holds, R 0.34-0.72) the deterministic policy had lost
almost nothing to `gains` (crouch_walk 0.77, goto_facing 0.43, walk_perturbed 0.70, harder_perturbed
0.49; holding KD_RATIO at 0.06: +0.00 / +0.01 / +0.12 / +0.06), while the same policy with training's
noise succeeded 0.05 / 0.01 / 0.03 / 0.01, and +0.32 / +0.26 / +0.21 / +0.12 with KD_RATIO held
(`runs/probe/human/gains_probe.py`, modes s / sr; 150 paired seeds). Lower damping hurts the noisy
episodes 2-3x more than the policy: R had come to measure the body's tolerance of exploration noise.
That is also a training problem (95% of rehearsal episodes falling teach little), which the
colored noise below is for; judging alone would let H run ahead of what training can still learn from.

**Late-schedule training (2026-12-01).** The ladder now trains with exploration noise / 4 (`--noise-shrink 4`)
and CAPS 10 (`--caps 10`), and the sliding run rung turned out to be `gains`' damping, now split into its own last
factor; docs/experiments.md "Training through the late human schedule" has the A/Bs and lessons.

**Colored exploration noise** (2026-11-30, removed 2026-12-11: it fell more untrained; git has `sumo/colored_noise.py`): each
worker's noise correlated in time, power spectrum 1/f^B, the same N(0, std) per step (so PPO's
log-probabilities are unchanged), a fresh sequence per episode. White noise at the policy's std made
the asked hand targets jerk ~4000 m/s^2 (the mean action ~200-360), energy a less damped body can't
soak up; correlated noise keeps the spread for exploring but moves its power to low frequencies.
B 0.5 (Hollenstein et al. 2024, "Colored noise in PPO": best for PPO, white and pink both worse) cuts
the step-to-step change of the noise ~20%, B 1 (pink) ~53%. **Untrained it is worse, not better**
(the same snapshot, 150 paired seeds, `gains_probe.py` cur_c05 / cur_c10 vs cur_s): success under
noise crouch_walk 0.05 -> 0.01 / 0.00, goto_facing 0.01 -> 0.00 / 0.00, walk_perturbed 0.03 -> 0.01 /
0.00, harder_perturbed 0.01 -> 0.00 / 0.00, episodes 25-40% shorter. At the same per-step std the
correlated noise is a sustained drift (more low-frequency power) the policy hasn't learned to counter:
what fells the noisy episodes is the noise's size, not its frequency. So it isn't on the ladder
(2026-11-30); a policy trained under it might learn to counter a drift it can see, untested. The
lever the probe points to is a smaller std.

**The ladder's brake** (ladder.py `human_brake`): after each chunk, a forward stage significantly
worse than at the previous chunk's check (paired, same episodes: forward_check's "worse", against
forward.json "last") or the rung's eval significantly under its champion's (paired) holds ups 8 decisions (4 x settle; until 2026-11-30 it also sent H to its factor's
window start), but only if H climbed at least 0.03 (`BRAKE_RISE`) past its
high water during that chunk (climbing back over ground already held, 0.24 -> 0.282 under 0.298 on
2026-11-27, braked it before). Not "forgotten" (against the rung's start): the run rung forgets goto_facing to ~0.40
from 0.58 at H 0 too, and on 2026-11-27 that braked a 0.02 climb, then a 0.03 one with goto_facing
where it had been all morning. H, its high water, references and history live
in a ladder-wide file (`runs/_live/<wrestler>_human.json`), so they carry across chunks and rungs.

**Judging.** Ladder evals, forward checks, probes and the live viewer read H from that file and
run at it (no spread), so a gate is judged on the body it trained on. At H = 1 the body is the
goal and the schedule is done; then the rung's gates are the usual ones.

**Not in v1** (each needs a decision or more evidence): sensing delay (stage 19); strength by
fat-free mass and fascicle length (20); joint ranges (15) and action ranges (1) audited against
norms; ankle plantarflexion 235 vs measured 122-200 (thin); fading the gait scaffold (2).
(A co-contraction cost (7) was here until 2026-12-01, now the `cocontraction` factor, below.)
Stiffness was free: stamina drains by the torque produced
(`muscles.end_step`) and the agonist / antagonist pair applies only the net torque, so effort
(kp) costs nothing while a joint is on target. The 2026-11-28 policy holds arm effort at 0.91 and
leg effort at 0.77-0.87 all the time, and its trunk at 0.05-0.08 (`runs/probe/human/effort_probe.py`:
no reactive bracing on harder_perturbed's pushes, legs +0.03-0.07 over 0.8 s, arms and trunk flat).
A relaxed human sits at a fraction of that stiffness and pays metabolically to tense up. The
human version: drain stamina by co-contraction (effort x kp, held), as its own factor beside
`gains`, which lowers the relaxed floor (left out while passive was the wall: it makes the
body harder, not easier).

**Co-contraction** (2026-12-01, factor `cocontraction`, H 0.58-0.66): `Stage.posture_terms` "cocon" =
-W x the mean over the five effectors (hands, feet, head / trunk) of max(0, effort - 0.3), W 0 -> 0.04
(`human.COCON_GOAL`, `COCON_FREE`). On the effort action itself, so a stiff joint on target pays; linear,
so the noise on a sampled effort adds nothing on average (unlike the jitter cost, which charged the
noise); equal per effector, as fatigue and discomfort rather than calories (weighted by muscle mass, as
the torque term is, the arms would be nearly free again); 0.3 free (resting tone, and the run rung's
`--trunk-floor`). Sized on the 2026-11-30 policy (`runs/probe/human/cocon_scale.py`, H 0.4115): its
tension (hands 0.92-0.95, legs 0.71-0.99, trunk 0.24-0.30) has 0.42-0.53 over 0.3, so -0.017 to -0.021 a
step at the goal, 1-4% of the rehearsed stages' reward a step and about twice the torque term (-0.007 to
-0.011). Why it's worth having: holding both hands at 0.5 costs that policy nothing (stand_perturbed
+0.01, harder_perturbed -0.03, walk_perturbed -0.01, crouch_walk -0.02, goto_facing +0.08, 150 paired
seeds each, all +-0.03-0.04; `gains_probe.py` a05) and lowers arm jitter ~20%; at 0.2 the walking stages
lose ~0.11 (walk_perturbed, crouch_walk; a02), so some tone does work there and the cost leaves room for
it. After `gains`, which lowers the relaxed floor that makes relaxing mean something. Not in it: stamina
drain from held tension (episodes are 10-30 s; the reward is the lever); the legs untested (they work
harder: 0.93-0.99 walking; the pacer holds if cheaper tension costs success there).

## Running it (history: removed 2026-12-04)

- **Code.** `sumo/human.py` (factors, `body_at`, `Pacer`, the state file); `Wrestler.set_human`
  (filter, slews, IK step, PD gains, velocity target, the PD stiffness following the peaks) and
  `MuscleModel.set_human` (vmax, peaks, activation rise / fall, length floor);
  `SumoEnv.set_human(level, spread, only)` (the per-episode draw, A's joint damping and
  armature; `snapshot.MODEL_FIELDS` carries those two); `train.py --human FILE
  [--human-spread S] [--human-hold]` (`HumanCallback`).
- **Never set, nothing changes.** H = 0 reproduces the 2026-11-26 live body bit for bit (that
  body was SUMO_OPEN_LIMITS=slew, SUMO_TARGET_FILTER=8: the run, stand_perturbed and
  drills_advanced episodes compared step by step), and with no schedule the body is as built
  (the SUMO_* switches still apply).
- **Starting.** `.venv\Scripts\python.exe -m sumo.human --start median` writes
  `runs/_live/median_human.json` at level 0; ladder.py picks it up at its next start
  (`human.use_state`: SUMO_HUMAN_STATE for its evals and pools, `--human` to each chunk). The
  first decision windows take the references (150 episodes a stage). `--show median` prints the state, `--set median L`
  moves the level by hand, `--table` prints every factor's values at a few levels.
- **Watching.** Each decision prints in `runs/<run>.log` as `human body up / down / hold: level
  ... R ...  | stage rates`. live.py and probe.py run at the current level.
- **Probes.** `env.set_human(1.0, 0.0, "velocity")` puts one factor alone at its goal;
  `runs/probe/human/factor_probe.py CONFIG N` runs the snapshot policy that way on six stages.

## What the untrained probes said (2026-11-26)

The run policy at 1228.7M steps (`runs/probe/human/snap`), 24 episodes a stage (seeds 20000+),
each factor alone at its goal (`factor_probe.py`), successes:

| | stand_pert. | walk_pert. | harder_pert. | run | drills_simple | drills_adv. | all |
|---|---|---|---|---|---|---|---|
| H = 0 (the live body) | 4 | 15 | 11 | 8 | 5 | 4 | 47 |
| reach | 1 | 13 | 9 | 8 | 5 | 5 | 41 |
| technical | 3 | 16 | 10 | 9 | 6 | 5 | 49 |
| activation | 2 | 0 | 4 | 2 | 2 | 2 | 12 |
| passive | 3 | 12 | 7 | 8 | 4 | 5 | 39 |
| velocity | 0 | 0 | 1 | 7 | 0 | 0 | 8 |
| gains | 2 | 6 | 7 | 1 | 5 | 3 | 24 |
| filter | 0 | 0 | 0 | 2 | 2 | 1 | 5 |
| angle_floor | as H = 0, to the bit | | | | | | 47 |
| all at the goal | 0 (~1 s) | 0 | 0 | 0 | 0 | 0 | 0 |

- `reach`, `technical` and `passive` cost little untrained; `activation`, `velocity` and the
  `filter` cost the most: the policy leans on the lags and smoothing it trained with. Those
  are what the pacing is for.
- "All at the goal" fell within a second everywhere, with joints at ~78 rad/s from H 0.34 on.
  Not the policy: a fixed pose held with no policy (`hold.py`, rms of the physics-step
  velocity's second difference at full effort) jitters 3-7 rad/s at the ankles once
  activation is fast and any joint damping is lowered, against ~0 for every other combination.
  A per-joint stable PD (Tan, Liu & Turk 2011, on the mass matrix's diagonal) halved it but
  added jitter on its own, so it was taken out; `passive` was deferred instead.
- With `passive` out, the v1 set held still at full effort (<= 0.4 rad/s), and its levels
  untrained on walk_perturbed shorten episodes from ~750 steps (H 0-0.08) to ~300 (0.24) and
  ~60-100 (0.4 on): falls, the policy's to learn.
- 2026-11-27: the first live climb stalled at H 0.21-0.23 (activation 3/4 there) for ~32M steps
  while the run rung fell from 0.25 to 0.05 success. The cause was the model, not the human
  speeds: activation was one filter per joint switching between rise and fall time, which acts
  as a peak hold on an oscillating target (slow to reverse, quick to grow). Untrained, five
  stages x 24 (`act_probe.py`): H 0 50 / 120, rise alone 46, fall alone 44, both in one filter
  17, both as an agonist / antagonist pair (each group its own activation, torque their
  difference) 54. `MuscleModel.torque` now uses the pair whenever rise and fall differ (equal:
  the one filter, as before, to the bit). The chatter blamed on activation + `passive` above
  was the same thing: with the pair, `hold.py` at full effort is <= 0.01 rad/s for both.
- H = 0 reproduces the 2026-11-26 live body bit for bit (wrestler B included, which stays at
  H = 0), and snapshots restore bit-exact with the schedule on (`snapshot_check.py` at H 0.5).
