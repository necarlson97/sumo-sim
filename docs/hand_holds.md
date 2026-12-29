# Writing a hand-hold

A hand-hold (`docs/glossary.md`) makes a rung's task easier early and fades with the
difficulty dial `hand_hold` (1 → -1: full at difficulty 0, gone by 0.5, never at the
gate). This page is the rule book for writing one so that the policy really learns
from it. `docs/rl_techniques.md` §5 lists the hand-holds there are.

## The trap: helped wins teach nothing

PPO's update is built on the log-probability of the action the policy **sampled**
(`env.raw_action`), weighted by how much better than expected the outcome was.
If a helper replaces some of that action before the physics sees it, the outcome no
longer depends on what the policy sampled in those dims. Their advantage is
uncorrelated with the sample: on average no gradient, just noise. However often
the helped episodes win, the overridden actions learn nothing from the wins.

Measured 2026-11-21 on drills_simple: helped pull won 35 of 48, unhelped pull 4 of
48, and pull's difficulty sat at 0.3 for 7M steps. The policy had learned "the help
wins", not the move.

What does still learn in a helped episode:
- dims the helper left alone get correct credit (e.g. the legs, given good arms);
- a **blend** `(1-k)·policy + k·help` still gives the policy's sample `1-k` of the
  say, so it learns, more slowly, and fully once the dial takes `k` to 0. That's how
  crouch_walk passed with its hip-height help.

So a help that overrides **all the way** needs a second channel: **imitation**.

## Imitation

On every helped step of an imitated help, the stage leaves a target (`Stage.imitation`):
the help's action on the dims it set (`mask`), and the inputs an unhelped episode
would show where the help put cues. `train.py --imitate W` (the rung's `imitate`) adds
`W · |policy mean − target|²` over the masked dims to the PPO loss
(`symmetric_ppo.set_imitate`), with a trust region: each update moves the mean at
most `IMITATE_STEP` (¼) of the action noise's std toward the target. This is the
auxiliary behaviour-cloning term of DAPG (Rajeswaran et al. 2018) and DQfD (Hester
et al. 2018), and kickstarting's (Schmitt et al. 2018), restricted to the helped steps.

Two rules for the target:
1. **Learn from inputs the policy will have.** If the help also steers through an
   input (a velocity hint in the command block, an asked-for hip height), the target
   re-expresses the action for the unhelped input and swaps that input back into the
   observation (`inputs`), so the policy doesn't learn to wait for the hint. Drills
   does this for the walk command and the hips (`Drills.imitation`).
2. **Imitate only what the help set.** The mask is the help's dims; the rest stays PPO's.

And two for the help itself:
3. **The opponent is the same, helped or not.** The help acts for A; it doesn't change
   what B does. A help that also makes B easier (weaker, charging) teaches a move that
   works only on that B. If the episode type needs a particular dummy, give it that dummy
   in every episode of the type (pull's overcommitting B: `Drills._overcommit`).
   Until 2026-11-22 only helped pull weakened B. The help won 29 of 48 against that B
   and 2 of 48 against one that never weakens, so the helped wins were the weak B's.
4. **Choose by what the policy can see.** Where the help's response depends on the
   situation (pull: B walking in or standing), the script picks it from observable state
   (B's measured motion, `Drills._b_coming`), not from the drawn type or other hidden
   state, so its target is a function of the observation the policy learns from.
   The same goes for timing: a help that follows a clock must show it. strike's thrusts
   run on a 3 Hz beat, which A sees as its own input (`env.BEAT_OBS`, `Stage.beat_obs`) in
   every strike episode; until 2026-11-23 it was hidden. Don't reuse an input that meant
   something else: in the gait clock's place the policy stepped to the beat (A falls 3 -> 18
   of 60 in strike_lab).

## The declaration: `Stage.action_help`

Every stage says, per episode type (`"*"` for any), what its action help is:

| kind | meaning | needs |
|---|---|---|
| `"imitate"` | overridden, imitated | the rung's `imitate` (train.py `--imitate`) |
| `"blend"` | `(1-k)` blend fading with the dial | nothing (it still learns, slower) |
| `"unimitated: WHY"` | overridden, deliberately not imitated | the reason, with its evidence |

Today:

| stage | type | help | kind |
|---|---|---|---|
| crouch_walk, harder_perturbed | all | hip height toward the asked-for height | blend |
| goto_opponent | all | gaze toward their head | blend |
| recover | all | none on the action (lowered gravity) | – |
| drills_simple | pull | none on the action (cues: hints self-distilled, `Drills.self_distills`); since 2026-11-23 its arm script labels every pull step within reach, helped or not, never carried out (`Drills.arm_label_types`: the arm dims "fixed" on the cue row, the rest the frozen teacher's) | imitate (labels only) |
| drills_simple | push, own | none on the action (`no_arm_help_types`; see below) | – |
| drills_advanced | as drills_simple, plus strike | arms | imitate |
| drills_advanced | pull | as drills_simple, but no arm label since 2026-12-08 (`DrillsAll.arm_label_types` empty: carried out it lost against the resisting runner, 8 wins / 62 A falls against 12 / 48; docs/experiments.md "Pull's turn") | imitate (cues self-distilled) |
| drills_advanced | lift | none on the action: a close start, the sticky belt and the lift assist (below) | – |
| drills_advanced | belt | none on the action: the sticky belt (`Drills.belt_snap`, below); its arm script labels every step (`label_only_types`; with `belt_side` round the belt's side, below) | imitate (labels only) |
| drills_advanced | dodge | the strafe cue (since 2026-12-07, `Drills.dodge_strafe`; probes in docs/experiments.md "Dodge: the strafe cue"; `dodge_clear` 1.0 m since 2026-12-08, past the aim below): A's walk input asks a 0.35 m/s side-step (and `dodge_back` 0.35 m/s back) off B's line until A is 1.0 m off it or B came level, self-distilled as pull's cues with the walk command dims pinned to the gait's command for it (source "strafe"; `dodge_gait_force` also carries them out), unhelped steps labelled; the let-go (`Drills._let_go`): hands open and holding nothing once A has touched B 0.3 s in all, unhelped steps labelled; and the world's: B's charge aimed beside A, `hh_aim`, from close and already moving, `hh_charge_dist` (not with the runner since 2026-12-08, `runner_far`: it starts `charge_dist` away from rest), with A's back near its bales, `hh_dodge_edge` | imitate |
| drills_advanced | pull_still | none on the action (a brake cue in the inputs, `Drills.still_brake`, self-distilled with pull's cues; since 2026-12-08 a turn label too, `Drills._turn_label`: twist and gait turn toward B's side while holding, never carried out; unhelped steps labelled, so declared "imitate" as the label guard asks); since 2026-12-13 the yank (`Drills.yank_types`): each hand holding B draws in toward A and down at full effort for the first 0.3 s of every 0.7 s on a beat A sees (`yank_beat`, `env.BEAT_OBS`, as strike's), carried out in helped episodes, labelled in unhelped ones; and a world help, the pull assist (`DrillsAll.pull_assist`): each hold's pull on B toward A matched K x more at its anchor, K = 4 x the hand-hold (helped 11 of 96 against 3 unhelped; probes in the code's comment) | imitate |
| run | - | none (the sprint hand-hold of 2026-11-23 lost helped and was removed with the sprint, 2026-11-24); the walk command's intent label (env `_intent_row`) labels every step | - |
| run (and its rehearsals) | all | none on the action; the trunk's effort floor (below, "Floors") pulls the policy's mean up to 0.3 on every state | - (a floor, not a help) |

Help that isn't on the action needs no declaration, as PPO's credit is right there:
an easier world (recover's lower gravity, nearer starts, dodge's charge aimed beside A and starting close, already moving),
and input hints (but see rule 1 if a hint ends up in an imitation target). Not forces
on the body: see the next section.

## Don't: springs on the body

Don't help with a spring on the wrestler's body: an upright spring on the pelvis, a lift
under the hips (`Locomotion.assist`, "training wheels"), or a guide pulling the hips or
centre of mass toward a spot. Don't rebuild one under another name either ("hip-hold",
guide, leash). The credit is "right", but what it teaches is wrong: the wrestler hangs on
the spring and kicks about to rotate itself, and the wins come from the force, with
nonsense actions under it. `Locomotion.assist` is kept only for crouch_walk's opening
second (and held longer there, the wrestler hung off the lift); its code carries the same warning.

Evidence (2026-11-23, drills_advanced dodge, 20M snapshot, gate dials, seeds 6000-6023): a
damped spring on A's centre of mass toward a spot 0.9 m off B's line (capped at 0.3 x
A's weight) plus the upright spring "won" 18/24 against 4/48 unhelped, and the replays showed A
hanging on it. Rejected. A brief, small hold might still have a use somewhere, but
argue for it with replays first, and not this one.

## A world help instead: the sticky belt

Before overriding an action, ask whether the policy already does nearly the right thing.
If it does, an easier world can close the gap, and PPO's credit stays right: no imitation,
no hidden clock to copy, nothing to do in states only the help reaches.

drills_advanced's belt (since 2026-11-23). The arm help won 5 of 10 helped, but the policy's
own walk-in knocked B over before the hands reached the belt, and only imitation carried the
wins. Unhelped (20M snapshot, 15 gate episodes) the policy already gripped B (forearms, arms,
belly by 0.5-1 s), a hand came within 10 cm of the mawashi in 12 of 14 failures, and a hand
on the belt then won 7 of 8: its charge finishes as yoritaoshi. The gap was a few cm of aim.

So in belt episodes a closing hand within `belt_snap` (0.2 m) x the hand-hold of B's mawashi
latches onto it as if touching it, a hold on their flesh there moves to it, and a hold on
the belt tears only that radius further out than a belt hold's own reach
(`Wrestler.grip_snap`, `Drills.snap_types`); at hand-hold 0, touching it is needed again and
holds tear as ever.

Probes, 20M snapshot:
- Gate dials, seeds 6000-6031, latching only: 0 / 6 / 10 cm / 10 cm moving flesh holds: 1 /
  8 / 10 / 12 of 32 wins, no seed lost.
- Full hand-hold, seeds 7000-7063: 9 cm latching only 47/64. Of its 17 losses 8 held their belly
  or chest 10-17 cm off the belt, and 6 held the belt 0.2-0.3 s and tore off (the hold latched
  at its own reach's edge). Tearing only past the radius: 55/64; with 15 cm 60/64, 20 cm 61/64.
  Holding nothing but the belt (no flesh holds) did worse, 42/64.
- Fresh seeds 8000-8127: 15 cm 117/128, 20 cm 124/128 (A fell 3, one tsukiotoshi).

`--stage-set belt_snap=M` tries others (the longer hold was a switch, `belt_hold`, until 2026-11-24).

A world help still needs the move to carry over, and this one didn't. After ~10M steps with it
(13:25 snapshot, seeds 8000-8127): 109/128 at hand-hold 1, 10/128 at hand-hold 0, 7/128 at the
gate (the 20M snapshot: 11). Unhelped hands were no nearer the belt (gate: median closest 8.6
cm, against 5.7; flesh held in 97% of episodes). A hand closing anywhere near the belt won
helped and grabbed their belly unhelped, so nothing taught the aim, and the dial shrank the
radius until wins dried up (belt's difficulty stalled at ~0.4, a 3-5 cm radius).

So belt's arm script now labels every belt step, helped or not, and is never carried out
(`Drills.label_only_types`, declared "imitate"): hand targets to the belt's sides, the arms'
effort, and each hand's grip closed only within `label_grip_near` (5 cm) of their mawashi or
holding it, open farther out (`_belt_label_grip`), so the label doesn't teach closing on their
belly on the way in. Labelled: ~96% of steps at hand-hold 1, ~59% at 0 (the rest are past
`hand_help_dist`). Watch `train/imitate_gap_label` and the hand-hold 0 / gate win rates.

Belt stalled there (gate ~0.25 for days). A probe (live latest, 2026-12-08, gate dials, unhelped,
seeds 9100-9163) won 10 of 64: an advancing B (goto_opponent) walked A back 1-2.7 m and over in 21 of
39, a standing B (stand_perturbed) went over off-slot in 13 of 25, and 6 stood holding B's belly to
time up (+369 return, more than any win: belly holds paid hands-on and touching kept the stall clock
away). And no helped episode ever let go: the sticky belt moved every near flesh hold onto the belt.
So, since 2026-12-08 (`DrillsAll` `belt_*`, switches on `Drills`):
- **the let-go** (`belt_letgo`): in helped belt episodes a hand holding them off the mawashi, farther
  than the sticky belt's radius, opens (grip carried out through `apply_help`, imitated, "letgo").
  Helped, training dials: 14 -> 22 of 64 (+9 / -1, p 0.02). Belt labels at weight 1.
- belt's stall clock (`belt_stall_after` 5 s from first touch or the last belt hold) and hands-on pay
  only for belt holds (`belt_hands_only`).
- B: harder_perturbed standing (`belt_stand_stage`), and an advancing B stops and stands once touched
  (`belt_adv_stop`): 10 -> 20 of 64 at the gate (A falls 25 -> 6, p 0.04). Standing B still goes over
  in about half of its episodes: the walk-in shoves it over whatever stand policy it runs.

**The side grab** (`Drills.belt_side`, `$SUMO_BELT_SIDE`, 2026-12-14; lost belt_side2_cost and belt_side4_cost, deleted 2026-12-28 with `sumo/belt_spots.py`: git history).
The label's spot was the front of the mawashi's end on the line toward A. On a big belly that spot is
inside B's abdomen (a hand sphere there, B upright: giant 12-15 cm in, short_heavy 4-6, median 1-2), and
B's own arms held forward cover the front on any body; the side and rear side (120-150 degrees round
from the front) were clear on every eval body. With the switch each hand's spot is picked every step
round the belt on its side (0-150 degrees, at the axis height or 30 degrees up), clear of B's other
colliders where they are now, the most frontal reachable one, kept while still clear (30 degrees of
hysteresis); the label goes `WIDE` (15 cm) out to the side first while the straight path runs through B.
The grip label opens any hold off the belt however near, the let-go opens every such hold, and the
sticky belt only latches free hands (`grip_snap`'s fifth item `move` false: a flesh hold is no longer
moved onto the belt for the policy, so helped episodes let go and go round). The hands-on shaping
follows the new spots. Untrained check (live latest 2026-12-14 23:4x, gate dials, unhelped, the label
carried out as an oracle, `belt_label_carry`, 96 paired seeds 9000-9095): 62 -> 81 wins (+22 / -3);
B of 190 kg and up 14 -> 27 of 36; share of hand-steps holding flesh 0.13 -> 0.02. The spots chosen
(each hand's median over its episode): 0 degrees in 27%, 90-120 in 46%. Against B on the new body (2026-12-16;
B's thighs, shins and forearms cones, read as `CONE_SPLIT` capsules each) the front had only 1-2 cm to spare and
shut whenever B moved, so at the first `CLEAR` (1 cm) the label sent hands ~120 degrees round: 64 -> 73 of 120
(each eval body as A, 24 seeds, B the gate's standing dummy). `CLEAR` -2 cm (the hand may sink 2 cm into B's
flesh at the spot) brings the aim back to ~30 degrees: 64 -> 83 (+32 / -13), every body up, belt share up on
every body, flesh 0.07-0.15 -> 0.01-0.02.

drills_advanced's lift (since 2026-11-23) is the same idea taken further. Its arm help (the lift
lab's plan, imitated) won 0 of 10 helped: both hands held the belt in 1 of 10, the policy's walk-in
having B down 0.4-0.9 s after the first hand caught, and the plan needs ~1.4 s from there. A
scripted plan was brittle anyway: the lab's best median-on-median plan scored 0.63 when found and
0.24 a few days later. Now, in helped lift episodes (`DrillsAll.lift_*`):
- **close start** (`DrillsAll._close_start`): belly to belly, 0-6 cm between the trunks' fronts, so there is
  no walk-in; from there the policy closes its own hands on the belt (~0.2 s in);
- **sticky belt** (`snap_types` includes lift), as belt's;
- **lift assist** (`lift_assist`): each hold's upward pull on B is matched by K x it more, at its
  anchor (K = `lift_assist` x the hand-hold). It amplifies what the policy does, so no lift, no
  assist, and PPO's credit stays right. K 4 (2 until 2026-12-08, raised with the brace);
- **its gate** (`DrillsAll._gate`, `lift_gate_v`): the assist fades out while I walk at them (my root's speed toward
  their pelvis 0.1 to 0.35 m/s), until they have been carried 0.6 of their weight (the honest
  `lift_share` since 2026-12-08: a fall held by the belt used to open it); then it is on
  for the rest of the episode, walking them out included. Without it the policy (under the
  ladder's dials) walked at them from 0.2 s, carried 0.02, and the full assist made the lift on
  the way; a faded one didn't (B driven over, unlifted): helped, ungated, 27 / 8 / 0 of 32 at
  hand-hold 1 / 0.5 / 0.25. Gated, 15 of 32 at full help: the walk-first wins are gone, so the
  wins left all lifted first. A gate that let go when they sank back under 0.25 / 0.1 carried
  won 10 / 13 (the share dips between holds just as the walk starts), none at all 6.
- **B's brace** (`DrillsAll._brace`, `lift_brace`, since 2026-12-08): a damped spring on B's pelvis
  righting B once their centre of mass leans past 0.1 rad from their feet, 4 x M g N m per rad x the
  hand-hold. It is on the opponent, not the wrestler, so this isn't the springs-on-the-body mistake
  below: there is no spring for A to hang on, only a B that stays up, and A leaning its weight on
  that B costs as much as carrying them pays (strategies `LIFT_LEAN`). Why: with the honest
  `lift_share` (2026-12-08) lift fell to difficulty 0 and won 0 of 24 helped (latest 09:26, seeds
  7000-7023), B driven over as yoritaoshi 0.9-1.5 s in, before any lift. Wins of 16 helped (seeds
  7000-7015) at brace / K: 1 / 2: 1; 2 / 2: 2; 4 / 2: 4 (B up, A carrying 0.5-0.7 of them to time
  up); 2 / 3: 6; 4 / 3: 7; 4 / 4: 12 (5 tsuriotoshi, 4 tsuridashi, 1 A lost).
  **Its window** (since 2026-12-08, `lift_brace_time`): full until 1.5 s after my first hold on their
  mawashi (at most 2.5 s into the episode), fading out over 0.25 s. Held all episode it kept a farm
  open: B held part-carried to time up (helped, 15:2x policy, seeds 7000-7011: 4 of 12 timed out at
  90-130 carry pay each; by force source half of it the assist's, a quarter A's chest and forearms
  pressing up into the braced B, a quarter A's grips; brace off, 6 pay in all). The brace adds no
  vertical force (a torque), so it can't pay by itself; it kept B up while the rest paid. With the
  window and the assist out of the share (strategies.md "The honest share") no episode timed out
  (0 of 16; B over as yoritaoshi 2.4-3.7 s in). `scripts/lift_farm_check.py` checks that no stall
  pays more than a win, from any state (the endless win rest, Drills.evaluate).
- **the assist's cap** (`lift_assist_cap`, since 2026-12-08): my holds' net upward pull plus the
  assist lift at most 1 x B's weight. Uncapped at K 4 the assist alone pushed 2.3 x B's weight and
  threw B (pelvis 0.4 -> 1.5 m, feet 0.86 m up). Capped, the help wins nothing (0 of 24 helped on
  the 14:4x policy; 1.3 x: 0 of 12; 1.6 x: 4 of 12, none a lift; uncapped 7 of 24, thrown): the
  policy's own net pull on B is <= 0 in every setting, so an assist that amplifies it has nothing
  to amplify. Open: a help that teaches the pull itself.
  **Revisited the same day, and removed** (`lift_assist_cap` 0): the "launch" was misread, the
  replay's frames being Godot's axes (y up): B was driven ~1.1 m back, with two real partial lifts
  (feet 11-14 cm off the clay). With the brace's window (b4944a0), helped, 16:02 policy, seeds
  7000-7015: cap 1: 0 of 16; 1.6: 0; 2.5: 2; none: 8 (all tsuriotoshi, B off the clay 0.54 s on
  average, centre of mass up 3 cm, 11 cm at most, A never down); seeds 8000-8015 uncapped: 6. The
  assist amplifies each hold's upward force step by step, and the holds' force swings sign from step
  to step, so it lifts even when my net pull is ~0; lift's pay counts only my own share, and the
  help fades with the hand-hold. An assist on the averaged net pull would be the honest one, and wins
  nothing yet.
- **the lift script** (`DrillsAll.lift_script`, off; since 2026-12-08): an imitated sink-and-rise
  (hips to 0.8, then up to 1.05 with the walk stopped, hands drawn in and up, full effort) plus
  form pay (strategies `LIFT_SINK`, `LIFT_LEGS`, `$SUMO_LIFT_FORM=1`). It got the policy pulling up
  on its own (net pull 0.10-0.19 of B's weight, from <= 0) but won 0-2 of 12 helped in every
  variant. `scripts/lift_rig.py` (the script alone, forces averaged over physics substeps) found:
  hand targets put on B's belt each step let the arms straighten down after it as A rose (fixed:
  held in A's own frame from the rise); the holds' force swings from -0.6 to +0.8 of B's weight step
  to step (the sampled `g.force` and the one-substep raw carried share read ~+1.3 and +-1: noise);
  and under B, A's hips reach 0.83-0.92 of standing against 1.05 asked, with the **ankles and
  shoulders** at capacity, not the knees or hips. B's centre of mass rose at most 2.5 cm in any
  variant, a lean back (pelvis pitch -0.6, head 0.15-0.3 m back) included. Open: whether those
  limits are human (docs/body_pipeline.md) or a technical stage's.
Probe (20M snapshot, helped, every lift episode): with the belt's sticky holds tearing only the
snap radius further out (belt's change, same day), K 0 / 1 / 1.5 / 2 won 0 / 13 / 15 / 15 of 16
(seeds 7000-7015), and K 2 on fresh seeds 46 of 48 (8000-8047; 19 tsuriotoshi, the rest
yoritaoshi carrying `LIFT_ASSIST`, A never fell). Before that change, K 1 won 5 of 16 (the holds
came off as the policy leaned in and drove B over backwards), and without the close start 0 of 16
(the old arm help: 0 of 10). Tried and dropped: a scripted lead-in reaching for the belt before the
handover (held in place, a heavy body's hands stopped 25-30 cm short, round its own belly, latching
in 0-4 of 12 starts for every eval body but tiny); a back-stop pushing my pelvis back once my centre
of mass was 10 cm ahead of my feet (5 and 3 of 16, against 5); the assist matching each hold's whole
pull, toward me too, not only its lift (0 of 16).

## The guards

- **`ladder.py`** checks every rung at start (`stages.help_problems`): a stage
  declaring an `"imitate"` help on a rung with a `hand_hold` dial and no `imitate`
  stops the ladder before anything trains. So does a declaration that isn't one of
  the three kinds.
- **`train.py`** runs the same check (pass `--allow-unimitated` for an A/B of the
  imitation itself).
- **`scripts/help_check.py`** (audit) runs every stage that has action help at
  hand-hold 1 and 0.5, each episode type, and fails on a step that changed the
  policy's action without going through `Stage.apply_help`, on an undeclared type,
  an imitated help whose target doesn't cover what it changed, or a "blend" that
  took over all the way. Run it after writing or changing a help.

## Writing one, step by step

1. **Write the helper** as `hand_hold_prior(env, a)` returning the help's action,
   NaN where it leaves the policy alone. Carry it out only through
   `Stage.apply_help(env, a, prior, k)` (`full=True` for all the way); the base
   `shape_action` does that for you with `k = hand_hold_level`.
2. **Declare it** in `action_help` for each episode type it acts in.
3. **Does it work at all?** Before training on it, force it on and check it wins:
   `scripts\help_check.py gap --goal G --model F:\snap\policy.zip` runs
   `probe.py` helped / unhelped / at the gate on the same seeds and pairs them
   (`probe_stats.py`). Look at a few helped replays in the viewer (`--clean`).
   A help that can't win helped is a bad script, and imitating it teaches a bad move.
4. **If it overrides all the way, imitate it**: `"imitate"`, the rung's `imitate=1.0`,
   and, if it steers through inputs or asked-for heights, extend `imitation()` to
   re-express those (rule 1).
5. **Check**: `scripts\help_check.py` (audit) passes; `scripts\snapshot_check.py`
   if stage state changed.
6. **Watch it work**: TensorBoard `train/imitate_gap` (the mean's gap to the help, in
   noise stds, on the help's dims) shrinking, `train/imitate_share` (helped steps'
   share of the rollout), and `help_check.py gap` after a chunk: the unhelped and gate
   win rates closing on the helped one. If the helped gap closes and the unhelped rate
   doesn't move, label unhelped steps too (below).

## Leaving one unimitated, or retiring it

`"unimitated: WHY"` is fine when the evidence says the policy already does the move
without the help; write the evidence into the reason. If the help also does no
better than the policy, retire it instead. push and "own" drill episodes did that on
2026-11-22 (best.zip, seeds 5000-5047, `help_check.py gap`): push helped won 37/48,
unhelped 36/48 (McNemar p = 1.0), and the helped episodes fell more (10 vs 4); "own"
helped 36/48, unhelped 40/48, falls 12 vs 7. Their arm help is off since
(`Drills.no_arm_help_types`); their helped episodes keep the rest of the hand-hold.

## Labelling unhelped steps (DAgger)

Imitating helped steps only teaches the move in the states the help steered the policy
into. On its own, the policy reaches other states (in pull: walking in and pushing), and
nothing there says what the arms should do. The helpers are scripts, so they can label
those states too (DAgger, Ross et al. 2011): in a `Stage.label_types` episode type
(declared "imitate"), every unhelped step runs the help's script without carrying it out
(`Stage.label_help`) and leaves its action as an imitation target, weighted by
`label_weight` (0.5) against a helped step's 1. The script's state must not leak into
the episode: Drills reads it only in helped episodes, and gives the labels' pull-side
coin its own generator. Steps where the help has nothing to say (drills: beyond
`hand_help_dist`) get no label. The guards refuse labels without `imitate`.

Since 2026-11-22 drills label pull: helped pull was imitated to within 0.3-0.4 noise
stds, yet unhelped pull won 3 of 48. About 85% of an unhelped pull episode's steps get a
label. Watch `train/imitate_gap_label` (the gap on labelled steps, in stds) beside
`train/imitate_gap`, and `train/imitate_label_share`. Use labels only for a help that
wins (`help_check.py gap`) and is the move you want in every state it labels.

A label can cover part of a help (`Stage.label_grip_only`: the grip alone). From 2026-11-23
drills_advanced labelled strike's grip alone: open hands wherever the help would act, and the
thrusts' timing left to the policy. With the help faded, every blow the policy landed was a fist (73
of 73 in 20 gate episodes, several over 300 N on the chest), so none counted. On 2026-12-08 the
policy still threw only fists (41 of 41) and no thrusts, at 0 wins of 24 unhelped against 16-17
helped, so strike now labels the help's whole arm action: hand targets on the beat A sees
(`env.BEAT_OBS`), effort, open grip (10 dims, weight 0.5). The legs stay the policy's.
Watch `train/imitate_gap_label`: if the gap doesn't close, the shared net may be holding the
fists for belt and push. It didn't close: after 3.5M steps the policy's grip on strike's
labelled steps was +0.08 against -1 and the thrust dims hadn't moved (`imitate_gap_label` 6.2 stds
start to end), so strike's labels now weigh as much as a helped step (`Stage.label_weights`,
`{"strike": 1.0}`). Rows from `label_help` carry `"label"`, so symmetric_ppo still counts them in
`imitate_gap_label`, not `imitate_gap`, whatever their weight.

## Several valid moves: show evenly, teach what worked

Where the help knows several valid ways to do the move (strike's strokes, `Drills.strike_kinds`: the
swing, harite, and the straight jab), it shouldn't teach one route through them or an average of
them: the policy is to learn which work for it when. Since 2026-12-14 (strike):
- Every row carries each way's action (`"alts"`, per group of dims `"alt_groups"`: strike's hands).
- A helped episode carries out one way per hand per stroke, picked at random as its wind-up
  starts, so each gets shown whatever the policy leans to. Each stroke has an id (`"strokes"`,
  `"shown"`). Once it lands a counted blow (`strategies.strike_counts`), or the hand's next wind-up
  starts, its outcome goes out on that step's row (`"stroke_done"`). The trainer imitates the shown
  stroke's dims at `IMITATE_HIT` (1) if it landed and `IMITATE_MISS` (0.1) if not, or if its outcome
  hasn't arrived by the rollout's end (`SymmetricPPO._stroke_weights`). Watch
  `train/imitate_landed`, the share of shown rows whose stroke landed.
- An unhelped label row is imitated, per group, toward whichever way is nearest the policy's own
  mean (`_pick_alts`), so it refines the stroke the policy chose. Watch `train/imitate_alt0`, the
  share of those picks that were the first way (strike: the swing).

Nearest alone, tried first, kept the policy on the jab it leant to: on the live snapshot it picked
the jab for 70% of strokes, so the swing was never taught.

## Floors

A floor isn't a help: nothing is carried out and no script judges the state. It says one thing
is never right, and leaves everything above it to PPO. `train.py --trunk-floor E` (ladder rung
`trunk_floor`; `SymmetricPPO.set_floor`, marked "# floor") adds, on every minibatch state, a
one-sided squared gap pulling the policy's mean on the trunk's effort action up wherever it is
under E (each step's target at most `IMITATE_STEP` of the noise's std above the mean); a mean at
or over the floor feels nothing. Watch `train/floor_gap` (the mean shortfall, action units) and
`train/floor_share` (states under it).

Why the trunk, 2026-11-28: the run policy held the trunk's effort (the head effector: lumbar,
thoracic, neck) at 0.05-0.09 in every stage and at every H, never raising it for a push
(`runs/probe/human/effort_probe.py`), while the passive damping that had braced the spine for free
was being taken away (`sumo/human.py` passive). Forced on the frozen policy at H 0.299 (150
episodes a stage, same seeds, `trunk_probe.py`): its own 330 of 600, 0.3 356 (crouch_walk 80 ->
98, run 46 -> 55, walk_backward 144 -> 143), 0.6 355 (crouch_walk 105 but run 45, walk_backward
138), 0.9 337. So 0.3, where nothing lost. A state-by-state effort label was passed over: the
best effort for a state is hard to script, and the legs' and arms' the policy already chooses.
In the 60k-step smoke test the mean reached the floor in ~15 updates, 29% of states still just under.
Stiffness costs no stamina yet (docs/body_pipeline.md "Not in v1": a co-contraction cost), which
is what would pull the other way, toward relaxing.

## Not done yet

- **A Q-filter** (Nair et al. 2018): imitate only where the help's action looks
  better than the policy's, so imitation can't cap the policy at the script's skill.
  The trust region and the dial's fade do part of this today.
