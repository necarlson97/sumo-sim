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

## Order of work

1. **Move the shared pieces out of the lab:** the stone B (posture, brace, anchor), the grip help (paths, grip close,
   lean, test pull) and the balanced pull. They go into `stages/grip.py` and `grip_menu.py`. reach_lab then plays the
   stage's own help, so the lab and the rung can't drift apart.
2. **The `grip` block and layout `v18_grip`.** Checks: `check_layouts.py`, `check_mirror.py --stage grip`, and
   `snapshot_check.py --cases grip`.
3. **The stage:** types, starts, regrip starts, pay, win, help and labels. Goldens for its types (`golden.py --update
   -k grip`). `help_check.py` audit and `gap`.
4. **Probes before the ladder.**
   - Helped episodes win on every grip (`gap`).
   - Today's policy, unhelped, as the baseline.
   - Replays of each type for the user's eye.
5. **Into the ladder.** The ladder must be relaunched, because the rung list and the layout change. Wait for the open
   trials' verdicts first (pull_place, pull_posture, wrap_grip): they are judged on drills_advanced chunks, and a
   detour would stall them.
6. **Second pass:** hook_pelvis (reaching round B's hips to the belt's rear), and hook_chest against the lean.

## The user's answers (2026-12-30)

1. **The free share:** ~20 %.
2. **The gate's B:** the stone. The living dummy belongs to drills_advanced's episodes.
3. **wrists_each:** paid against its own pull. It should come out close to a belt hold, perhaps not as strong but not
   far off; that is what `SUMO_WRAP_GRIP` is for. The lab ran with it on (switches.json fills it), and wrists still
   carry a fifth of a belt hold. So the hold isn't the limit; the pull's direction is, along with A falling and the
   stone's arm giving. This is to look into before calibrating.
4. **Timing:** build after the open trials' verdicts.
