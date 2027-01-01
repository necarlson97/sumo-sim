# The grip rung (design, 2026-12-30)

Status: **design, not built.** The user's idea (2026-12-30): a rung that teaches grips for their own sake, before they
are needed inside pull, lift and bouts:

- A is cued with a grip (belt anywhere, belt at the lift spots, a wrist each, both hands on one wrist, a hug, hooks)
- A learns to let go and regrab when it holds the wrong place
- A is paid for the most pull it can exert through the grip

Why: in drills_advanced the clean grips are rare. The live policy's hands are on nothing half the time
(runs/reach_lab/base), so pull's and lift's holds are learned only by accident. The reach lab
(`scripts/reach_lab.py`, `sumo/grip_menu.py`) scripted every grip against a still B first, to check that each can be
taken and to measure what it carries. This design builds on that.

## What the reach lab found

`runs/reach_lab/grips2`, `hooks_grip` and (the hooks' second pass) `hooks2`. Setup: a stand start, the stone B, A held in place until placed, the
policy's legs, n = 2 per body and posture. "Balanced" pull counts only while A's own XCoM is inside A's own feet: A
would stay up were B to let go.

| grip | placed | balanced pull, median (× A's weight) | state |
|---|---|---|---|
| belt_any | 60–100 % | 470–1240 N (0.3–0.9) | ready |
| belt_lift | 50–60 % (own, arms_up, upright) | 570–960 N (0.4–0.55) | ready |
| wrists_each | 50–100 % | 60–210 N (0.05–0.2); A often falls | ready, weakest |
| wrist_two | 40–50 % (arms_up, reach only) | ~400 N vs reach (0.2) | ready, those postures |
| hug | 30–50 % | 120–630 N (0.1–0.45) | ready |
| hook_pelvis | 10–40 % (own, arms_up, upright) | 130–510 N (0.05–0.4), holds ~0.1 s | weak: one hand can't get round B's hips to the belt's rear |
| hook_head | 40–80 % (all five) | 200–560 N (0.1–0.3) | ready (hooks2) |
| hook_chest | 10–50 % | 120–770 N (0.1–0.7); lean ~20 N | ready but lean (hooks2) |

What the hooks' second pass changed (`hooks2`): hook_chest goes round B's upper arm, over it where it lies on the
chest's side and under it where it's held off (`grip_menu._round_arm`), at the shoulder blades' height. The elbows
swing out and up while hooking (`A_SWIVEL` 0.8). hook_head's first point sits out past A's own chest; it used to aim
the hands into A, which jammed them between the two bodies. Its last point is on the head's low back, since there is
no neck geom. A hook's test pull goes in along the hand's inward normal, toward the part's axis, from where the hand
was placed, with no lean back and no sink. Leaning or sinking took the hands past their reach, round B's sides and
off: hook_chest pulled 880 N without them and 150 N with. The settle keeps A's hands in a guard in front of B's
chest; the policy's own reach had left a hook's hand under B's arm, behind it.

The scripts were not tuned to be good. They only have to be good enough to serve as a help (the policy must outgrow
them, with its own legs, trunk and timing) and to calibrate each grip's pay.

## The stage: `stages.Grip`

A new `OpponentStage` (`sumo/stages/grip.py`), not a DrillsAll slot, so that drills_advanced is untouched.
It reuses:

- `grip_menu` (paths, `hand_ok`)
- `pull_place` (`hand_forces`, `pull_of`)
- `recover.xcom_k` (balance)
- drills' `_brace` / `_anchor` (moved to a shared place, not copied)
- lift_regrip's place→label pattern (see "Letting go and regrabbing")

**B, the stone.** B's pose is held with hands open (`hold_action`, grip −1). B's posture is its grip's own (one of
pull's postures or the lab's "reach", both hands far forward at the belly: "B's posture per type" below), jittered, and
set in full at the start. B is
braced upright and anchored (drills' brace with `spread`, strike's anchor). It hardly moves or falls, so a grip's pull
is measured against a fixed body.

The guard against learning to hang off a body that can't fall: pull counts only while A is balanced. A's own
falls end the episode as a loss, as in the drills.

**The start.** Face to face, the gap between the trunks' fronts set by the difficulty: from the grip's own gap
(`reach_lab.GAP`, chest to chest for a hug) out to `grip_apart` (about 1 m, walk in first).

The lab held A's pelvis in place while reaching. The rung does not: the policy's legs must stay close themselves.
That is part of what is taught.

**The phases of an episode** (one clock, `max_time` about 6 s):

1. **Reach.** Hands to the cued grip.
2. **Placed.** Both hands on the grip's region (`hand_ok`) for 0.2 s, with the wrapping grips at their path's
   innermost point.
3. **Pull.** From placed on, pull through the grip. The pay rewards the most balanced pull.

## The cue: an observation block

There is a new block `grip` (one-hot, K = 10): the 8 grips and 2 spare. All zero
means "no grip asked". The new layout is `v18_grip`: `v16_self_segs` plus `grip`, before `priv` / `opp_priv` (`env.py`
convention). It has a mirror entry `b.same("grip", K)` because no grip names a side; wrist_two's arm is picked by the
situation, the forearm reaching furthest toward A.

The strategy block's one free index can't hold 8+ grips, and widening `env.STRAT_K` is a layout change anyway.

What older policies and other stages see:

- Policies that never saw the block get zeros (`FrozenPolicy.flat`).
- The live policy's first layer gets zero weights for it (`silence_flat_inputs`), so switching the layout on moves
  nothing.
- Every other stage observes zeros.

Inside drills_advanced and bouts the cue is zero for now: the situation picks the hold, as the user chose for reach
types on 2026-12-30. A strategy layer could set it later.

**Not only when cued.** To keep a grip from firing only when cued, a share of the rung's episodes (`free`, ~20 %) have
the cue at zero and pay whichever grip A takes: its pull against that grip's own calibration, so the easy belt doesn't
win by default. drills_advanced rehearsed in the mix checks it the other way round.

## Episode types

One per grip (`belt_any`, `belt_lift`, `wrists_each`, `wrist_two`, `hug`, `hook_head`, `hook_chest`, `hook_pelvis`),
plus `free` (~20 % of episodes, no cue: any grip pays), plus `regrip`.
Each has its own difficulty, as the drills' types do.

**B's posture per type: one per grip** (the user, 2026-12-30). Each grip has the one posture of the stone B that
invites it, the same for every pairing, so B's posture is what shows the policy when a grip is worth trying (the
situational use drills_advanced and bouts need; there is no cue in a bout). Kept in data/pair_pose_edits.json's
"grip_postures" (`grip_menu.posture_of`, `grip_poses.gd posture_of`), set with the Pairs tab's posture picker. First
picks, from the reach lab's scripted grips (the posture with the most firm holds) and the user's lean for the head hook:

| grip | posture | lab: placed / firm (of 10) |
|---|---|---|
| belt_any | upright | 10 / 10 |
| belt_lift | arms_up | 6 / 4 |
| wrists_each | arms_up | 10 / 2 |
| wrist_two | reach | 5 / 2 |
| hug | upright | 5 / 0 |
| hook_head | lean (the user's; the lab's scripted path placed 4 / 0 there, its best was reach 6 / 6) | |
| hook_chest | arms_up | 4 / 3 |
| hook_pelvis | upright | 10 / 1 (of 30) |

Each episode draws B round its grip's posture with **jitter** (the posture's targets each moved a little, its lean and
arm height and stance width), so the policy learns the kind of body position, not one exact pose. `free` episodes
draw a posture from the grips' and pay whichever grip A takes.

**No off-posture episodes, for now.** Cueing a grip in a posture where it can't be taken teaches that the cue doesn't
pay and pushes A into the over-reaching and falling we don't want to teach; that is worse than the policy reading
the posture and paying the cue little mind. If it turns out to ignore the cue (the check: the same posture with the
cue swapped, does A's grip follow the cue?), off-posture episodes can come back drawn only from grip x posture pairs
the reach lab finds firm (`reach_lab.py` over all postures: a feasibility table, no labelling by hand).

**regrip.** A starts already holding a wrong place, while the cue names another grip:

- a belt grip off its spot
- a wrist when the cue asks for the belt
- the belt when the cue asks for a hug

It generalises lift_regrip's `_misgrip`, which samples belt points, to any wrong grip from the menu: IK, set the arm,
latch the hands within 3 cm. With some probability one hand already holds the right place. The type's share sits on
its own dial (`grip_regrip`), as `lift_regrip_share` does.

## Pay

Per step. The shaping terms are potentials, so they can't be farmed.

1. **Standing.** Upright and facing B (the drills' `stand` / `face`). A fall or stepping out is a loss.
2. **Route.** A potential on each hand's progress along its grip's path: the waypoint index plus closeness to the next
   point, `exp(-d / scale)`. This is what carries a hand round B's side and in across the back, which a potential on
   the final spot alone would not (it pulls the hand straight through B's flank).
3. **On the grip.** Per hand on the region (`hand_on` × hands ok), small: a hold is worth having for what it carries,
   not for itself.
4. **Pull.**
   - The balanced pull, in A's weights, against the grip's calibrated pull: `min(pull_w / cal[grip], 1.5)`. It is paid
     only while both hands are on the grip and A is balanced.
   - `cal[grip]` is the scripted median from the lab, per grip, taken on A's own body class (A-weights already scale
     it).
   - Peaks pay too (the best 0.3 s): "maximize the pull you can exert", and the yanks pull_power pays for.
5. **Wrong holds.** A hold off the cued grip's region costs a little per step. In regrip episodes, letting go of it
   pays once.

**Win** (the episode ends): placed, both hands on for ≥ `hold_s` (0.7 s unbroken), and a balanced pull of at least
`bar × cal[grip]`. **Loss:** A down or out, or the clock runs out.

## Help (imitated)

The lab's script, carried out through `Stage.apply_help` in helped episodes, with `src="grip"`. The hand-hold dial
fades it, and DAgger labels it on unhelped steps (`label_types`). It is declared `"imitate"` for every type.

What the script drives:

- each hand's target along its grip's path
- arm effort up
- the grip closing at the path's innermost point on touching the region
- the lean-in and sink for the deep grips (`LEAN_IN`)
- once placed, the whole-body test pull (the yank lab's)
- in regrip episodes, the grip opening on the wrong hold (lift_regrip's place→label with hysteresis, `_regrip_grip`)

The legs are never helped.

**Choosing from what the policy observes** (docs/hand_holds.md). The help's waypoint must be readable from the
observation, not hidden script state. So the waypoint is chosen from where the hand is now (the nearest point along
the path, moving forward only), not from a timer. The cue and B's posture are in the observation (`grip`, `opp_segs`).

Before any training:

- `help_check.py gap` must show the helped episodes winning.
- The audit (`help_check.py`) must pass.

## Gate

Judged at every dial's top (`judged_at`):

- the farthest start
- no help
- every type (`free` judged on the best grip)
- the stone B in its grip's posture, jittered
- eval bodies, `gate_b="own_size"`

The pass is the win above. `gate` is about 0.4 to start, since the lab's scripts themselves place only 30–60 %.
Per-type results are logged (`metric` / `also`) so a weak grip shows, not only the mean.

**Why the stone at the gate is fine here:** the user, 2026-12-30: "in-bout we expect the posture to be different
anyway". The rung teaches taking and using a grip; fighting a resisting opponent is drills_advanced's job and then
self-play's.

## In the ladder

A detour rung before drills_advanced:

```python
dict(stage="grip", rehearse=["drills_advanced", "goto_opponent", "recover", "harder_perturbed",
     "stand_perturbed", "run"], chunk=5e6, max_steps=40e6, gate=0.4, imitate=1.0, gate_b="own_size",
     difficulty=dict(hand_hold=HAND_HOLD, grip_apart=(0.0, 1.0), grip_regrip=(0.1, 0.3), grip_bar=(0.3, 0.6)))
```

It climbs from today's policy, then the ladder returns to drills_advanced, as the carry detour did. The rungs above
are re-gated, and drills_advanced is rehearsed throughout so it isn't forgotten.

## Posed ground truth (2026-12-30)

Hand-tuning the scripted paths kept guessing A's body (gap, lean, sink, elbows) one number at a time. So each grip's
target is now posed: the pose library's Pairs tab has a Grip entry per grip (`grip_poses.gd`). The user poses median
against median against the stone B, which is shown exactly as the sim holds it in the grip's posture. The pose carries to
the other 24 pairings (hands as reaches onto B's parts, A's place as the gap between the bellies), and the user fixes
the pairings that look wrong. The export (`data/grip_poses_solved.json`) gives the lab and the rung, per grip, pairing
(B in the grip's posture), where A's hands, elbows and body go:
- the help's targets (A driven to the pose, the paths' last points and the elbows from it);
- the pay's closeness to the posed hands;
- the imitation labels.

The reach lab stays as the physics check: does that pose, reached, hold and carry a balanced pull.

## Roadmap (the user, 2026-12-30)

1. **Check the posed grips.** A pose that can't happen in the sim teaches the help to aim somewhere unreachable.
   - Overlap: some press of soft parts into soft parts is right (bellies and chests squash: docs/soft_belly.md), but
     no hard segment may cut through another (a forearm through a thigh, a knee into the other's belly, an arm
     through one's own trunk). Per grip x pairing, the worst overlap of each pair of parts, judged against what the
     parts' softness allows; the tab marks the pairings that fail and says which parts. A's own body and A against B.
   - Reach: each posed hand on its target (the IK didn't fall short), the feet on the clay.
   - Then the physics (built 2026-12-30: `scripts\grip_poses.py --check [--grips g,..] [--pairs A:B,..] [--record]`,
     ~1 min for all 200, `runs/grip_poses/physics_check.json`, replays in `runs/grip_poses/physics/<grip>/` for the
     replay grid): each exported pose set in MuJoCo by A's own IK (B settled 0.6 s into the grip's posture first, as
     on the stone frames), held 1 s on its targets with A's pelvis propped (held on fixed targets without its policy A
     sags: the prop carries ~half its weight), grips closing at their posed spots. OK: no contact past the viewer's
     allowances, every asked hand holding its posed part, A up; "plush": failing only on a hard part <= 6.5 cm into a
     belly or chest (a squeeze; median ~450 N). Whether the hold carries a balanced pull is the rung's own measure,
     not this check's.
     First run (2026-12-30, the poses as they stood while the user re-posed; elbows by their swivel, below): ok +
     plush of 25: belt_any 23 + 2, wrists_each 21 + 0, hook_head 17 + 1, wrist_two 16 + 2, hug 11 + 5, belt_lift
     10 + 8, hook_chest 10 + 1, hook_pelvis 6 + 2. The sim's IK aims hands, feet and head only: left alone it hung the
     elbows 5-33 cm off the posed ones (the arm through B where the pose went round), so each elbow's swivel
     (A_SWIVEL, what the help will drive) is searched to put it where posed (2-5 cm now, a few still 9-26). Knees still
     miss 4-18 cm (the hooks' deepest).
     What the physics says of the allowances (every contact's depth against its force over the hold's second half):
     depth is force here (each part's solref / solimp), so an allowance is a force budget. Hard into hard: ~180 N
     under 1 cm, ~380 N at 1-2, ~2 kN at 3-4 (ALLOW_HARD 1.5 cm ~ 300-400 N). A hard part into the other's belly or
     chest: ~200 N at 3-4 cm, ~290 at 4-5, ~420 at 5-6.5, then 1.1-1.7 kN past 6.5 (the tissue bottoming out), so
     ALLOW_HALF's 4 cm is strict there. Into one's own belly it is stiffer (the arm presses the trunk it hangs from):
     ~490 N at 4-5 cm, ~800 at 5-6. Belly into belly: ~400 N at 4-5, ~800 at 5-6.5, ~1 kN at 6.5-8, ~1.5 kN at 8-12
     (ALLOW_SOFT's 8 cm ~ 1 kN, as docs/soft_belly.md's 6.1 cm at 1 kN). Hands: on a hard part never past 2 cm held
     (a hand posed 3-10 cm into the belt is pushed to its surface, pressing 400-580 N), on a belly up to 5 cm at ~200 N.
     So (2026-12-30) the allowances, in both checks: a hard part or a hand into the other's belly or chest 6 cm (was 4),
     into one's own 4 cm, a hand into a hard part 3 cm (was the hand's radius + 1 cm, ~6.6), soft into soft 8 cm and
     hard into hard 1.5 cm kept. With them and the elbows' swivel: ok of 25: belt_any 23, wrists_each 21, hook_head
     18, belt_lift 17, wrist_two 16, hug 15, hook_chest 11, hook_pelvis 8.
     In the Pairs tab a handle turns coral when a limb it moves is past its allowance (an arm's: elbow and hand;
     a leg's: knee and foot; the chest and head: the head; the belly and belt: the pelvis), and the A body / B body / B posture pickers dot
     each option green or red (that option's pose checked on hidden figures, one a frame, cached by the grip's edits;
     tooltip: what), the button red when the pose shown fails.
     The posed hands didn't use the collarbone (the viewer's reach was a two-bone solve from the shoulder at rest,
     where the sim carries the shoulder toward a far target first): now they do (`_girdle`), and the pairings with a
     hand short of its target went 24 -> 10 of 200, the worst miss 26 -> 16 cm (hook_chest, hook_pelvis: past even
     the girdle's reach, A must stand closer).
     A protraction rhythm by the hand's direction (girdle.py `PROT_K`, baked at 0.4 on 2026-12-31, chosen by posing
     with it; the sim, training and the pose lab all use it) brings
     the shoulder forward as the arm swings forward and across the chest, so a hug's or a hook's forearms could clear
     B's back without a value of the policy's own: K 0.22 moves it 3.4 cm on a level reach straight ahead, 5 at the
     midline, 7 across, nothing hanging. The pose lab follows the same rule (`--girdle-prot=K` to try another), the
     export carries each pose's collarbones, and the check compares them with the sim's: within 0.6 deg on average
     (p95 1.2; the max 8 where the trunks differ). Measured on the poses of 2026-12-30 (K 0 -> 0.22): ok 130 -> 132 of
     200, the arms' depth into B much the same (hook_chest 3.5 cm mean, 12 max; hook_pelvis 3.5 -> 3.0, 7.6 -> 7.1;
     hug 2.0 -> 2.1). 4-5 cm of shoulder is small beside arms posed 10-20 cm inside B's belly: those are the poses',
     to be re-posed with the rhythm on (`--girdle-prot=0.22`) to see whether it then suffices.
     Belly into belly grows with the pair's weight (`SOFT_HEAVY`, both sides: 8 cm up to a mean of 150 kg, 11 cm from
     225 kg): the live policy's carry episodes (24, random bodies, 2026-12-31) pressed bellies to a typical 3-6 cm and
     6-8 cm at the most at ~120-160 kg, 8-10 cm at ~190, 10-11 cm with A 230-277 kg against 150-175 kg, at 1-3.5 kN;
     never past 11.3 cm. Posed deeper, the sim pushes the pair apart to that.
     **The check after the bake** (2026-12-31, the user's poses at 0.4): until then the check ran the sim at K 0 against
     poses made at 0.4. With both at 0.4 the sim's collarbones match the lab's within ~2 deg, and the check asks a hand
     posed on B to grip from the first step (it had asked only once the hand was within 8 cm of its spot, so a hand
     placed short stayed open); per hand it records when the grip latched, drops and wrong-part latches. 25 of 40 pass.
     Every remaining "placed short" (3-10 cm, hands, feet and head alike) is the whole of A standing higher than posed:
     in a deep crouch (hook_chest knees ~100-116 deg) the flat foot needs more than the ankle's 40 deg dorsiflexion
     stop, the sim's heel lifts and the body rises. The pose lab now holds the ankle to that range too (posed_wrestler.gd
     `_ankle_stop`, config.py's `ankle_flex` -0.80 .. 0.70 rad): a flat foot past the stop is turned back to it, heel up,
     and the check flags it (foot handle coral) once its toes sink more than 1 cm into the clay (`ANKLE_SINK_TOL`). The
     sink is how much higher the sim stands the body: giant hook_chest 11 cm in the lab, 10 in the physics check.
     **Trial ankle_dorsi** (2026-12-31): 40 deg is about the healthy adult mean (weight-bearing lunge test), not an
     athlete's ~45-50, so the stop went to 0.82 rad (47 deg) on the live run (body_tune.HUMAN.ranges; baked
     2027-01-01, pooled 81 gained vs 72 lost, p 0.52; the pose lab's stop with it). Shin lean in the 40 exported poses: 23 past 40 deg, 18
     past 45, 9 past 50, 5 past 55 (hook_chest, hook_head, hug, to 67 deg on giant): those a person holds heels up on the
     balls of the feet, which the box sole can't (the toe segment, a later question).
     **Like with like for now** (2026-12-31, `grip_poses.gd LIKE_WITH_LIKE`): posing every body against every other (25
     pairings a grip) proved too much, so a grip is posed, checked and exported for A and B the same body (5); the B
     picker follows A, `grip_poses.py --check` defaults to A:A. The rung then draws B as A's body while it learns from
     these poses. First check on them (with the scaled belly allowance): belt_any 5/5, wrists_each 5/5, hug 4,
     hook_head 3, wrist_two 3, belt_lift 2, hook_chest 2, hook_pelvis 1 of 5.
     And the sim keeps no posed overlap: parts are pushed apart to where the force balances (hard into hard placed
     10+ cm in ends 0.3 cm in): what fails is a part thrown out on the wrong side, or a grip off its part.
     The stone frames were wrong until then: `--build` had sized A, not B, so every B was the 1.80 m 130 kg default
     body drawn at its part positions (fixed; stones rebuilt).
2. **Build the grip rung** (`stages/grip.py`), an official rung. What it must teach, each its own start or pay:
   - **closing in** to grip range from apart (the `grip_apart` dial: from the grip's own gap out to a few steps),
     facing and balanced, before the hands go: a potential on the distance to the pose's stance;
   - **getting the grip**: the hands along the path to the posed spots and closing there (route potential, on-grip);
   - **letting go and moving it** when a hand holds the wrong place (`regrip` starts: a wrong hold to start, pay for
     letting go of it once, and for the right place after);
   - **using it**: a balanced pull along B's facing against the grip's calibration, peaks included;
   - with the posed poses as the help's targets (A's stance, lean, sink, hands and elbows), imitated, faded by the
     hand-hold dial, DAgger labels on unhelped steps.
   Pieces: the shared stone B, help and balanced pull moved out of the lab into the stage (the lab then plays the
   stage's help, so they can't drift); the `grip` cue block (layout `v18_grip`, mirror map, snapshot); pay, win,
   gate; goldens; `help_check.py` audit and gap; probes (helped wins on every grip, today's policy unhelped, replays).
3. **Start the training detour**: the rung before drills_advanced, climbed from today's policy, drills_advanced and the
   lower stages rehearsed, then back to drills_advanced (as the carry detour did). The ladder is relaunched (new rung
   and layout).
4. **Save the trial queue for after.** Trials are judged on drills_advanced chunks, so none runs during the detour: the
   open one finishes or is set aside to restart its window after, the queued ones (trunk_brace, pull_place,
   pull_posture, ...) wait, and the runner starts them again when the ladder is back on drills_advanced.
5. **Use the grips in carry and drills_advanced early**, not after the rung is passed: the grip menu's paths and posed
   targets as the arm help for drills_advanced's pull / pull_still and carry's belt lift (its `belt_lift` grip), the
   cue block filled where a stage implies a grip, the posed hands as their imitation labels. Wired in behind switches as
   trials, so each is judged as soon as the detour returns.

## The user's answers (2026-12-30)

1. **The free share:** ~20 %.
2. **The gate's B:** the stone. The living dummy belongs to drills_advanced's episodes.
3. **wrists_each:** paid against its own pull. It should come out close to a belt hold, perhaps not as strong but not
   far off; that is what `SUMO_WRAP_GRIP` is for. The lab ran with it on (switches.json fills it), and wrists still
   carry a fifth of a belt hold. So the hold isn't the limit; the pull's direction is, along with A falling and the
   stone's arm giving. This is to look into before calibrating.
4. **Timing:** build after the open trials' verdicts. Revised the same day: build now; only the detour waits on the
   queue (roadmap step 4).
