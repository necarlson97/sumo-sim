# Hand-hold / helper audit, every training rung (read-only, 2026-11-24)

Sources read: docs/hand_holds.md, scripts/ladder.py LADDER, sumo/stages.py (Stage, Locomotion,
CrouchWalk, HarderPerturbed, Run, GotoFacing/GotoGaze, OpponentStage, GotoOpponent, Drills,
DrillsAll, Recover), sumo/recover.py, sumo/goal_distill.py, sumo/env.py (step, _intent_row),
sumo/symmetric_ppo.py (set_imitate, _imitate_pool), scripts/train.py (imitate/distill/cues
wiring), scripts/help_check.py, runs/ladder.log NOTEs, docs/experiments.md, docs/running.md,
runs/_live/*/difficulty.json and rehearse_dials.json. Static audit run:
`help_check.py --policy runs/_live/median_drills_advanced/best.zip` (results at the end).

Conventions: "dial" = the difficulty dial; HAND_HOLD = (1, -1): full at difficulty 0, gone by
0.5, never at the gate (gate judges every dial at its top). "Rung steps" = set_progress ramps
(training only; ladder evals never call set_progress, rehearsal workers are set past every ramp).

---------------------------------------------------------------------------------------------
## 1. Per-rung inventory

### stand / shikiri_rise / stand_perturbed (passed)
- No action help, no forces. shikiri_rise: reference-state init (half full shikiri, half part
  way) - a start-state curriculum, permanent, gate included (gate = its own starts). Pushes are
  the task, not a help. Intent label (env._intent_row: walk command toward C_VEL=0) applies when
  a rung runs with --intent-label (only the run rung), i.e. in run-rung rehearsal of these.

### walk_forward / walk_backward / strafe / walk_perturbed (passed)
| help | kind | fade | overrides? | declared | at gate |
|---|---|---|---|---|---|
| walking starts (generator walks the start, policy not acting) `Locomotion.walk_start` | start state | rung steps, 0.7 -> 0.15 over 20M; **never to 0** in training (15% floor) | no (lead-in, not policy steps) | n/a | no (evals start standing) |
| training pull toward a moving point (`aid_modes`, `pull_max` 0.07 Mg) | **physical force on the CoM** | rung steps 2M-20M (aid_ramp) | no | not declared (forces need none per doc, but "Don't: springs" section) | no |
| light gravity (`gravity_min`) | world | aid_ramp | no | n/a | no; **off (1.0)** |
| training wheels `Locomotion.assist` (pelvis tilt spring + hip lift) | physical force | assist_ramp 3M-15M | no | n/a | no; `assist_modes` empty on every walk stage: only reached via crouch_walk's hand-hold |
| foot guide reward (`guide_modes`, walk_guide.json) | reward hint | guide_ramp 10M-30M | no | n/a | **dead: guide_modes empty everywhere** |
| command-led episodes (`command_led`, walk command set to the request) | action override (A_GAIT fwd/left) full | none (a share) | yes, full | "unimitated: ..." (Locomotion.action_help["command_led"]) | 0 on the ladder; only step_apart.py --stage-set |
| imitation warm start of the walk command (scripts/warm_start_walk.py, BC + DAgger) | pre-training | one-off | n/a | n/a | n/a |
Notes: aid is only on `Strafe` (`aid_modes=("strafe",)`). The ladder.py comment on walk_backward
("backward episodes are pulled backward, fading over rung steps 2M-20M") is stale: WalkBackward has
no aid_modes ("No pull"). These rung-step ramps are a second fade system beside the dials.

### crouch_walk (passed)
| help | kind | fade | overrides? | declared | evidence |
|---|---|---|---|---|---|
| hip-height posture help (`hand_hold_prior` A_HEIGHT -> asked height + hold_kp x sag) | action blend | HAND_HOLD, and within an episode full 1 s, gone by 2 s (hh_time/hh_fade) | blend k (1.0 at hh 1, t<1 s) | "blend" (all types) | passed this way (2026-11); help_check: blend OK |
| training wheels (`Locomotion.assist` tilt spring + lift from assist_sag) | **physical force** | with the hand-hold level (same 1 s / 2 s window) | no | not in action_help (doc's one sanctioned exception) | NOTE 2026-11-14 00:43: held all episode "the wrestler hung off the pelvis lift" -> limited to opening |
| hand-hold press (down force when hips over the asked height, cap 0.5 Mg) | **physical force** | same window | no | not declared | |
| `press_down` (dial "press" 1 -> -0.5, gone at difficulty 2/3), all episode, never lifts, costs reward | physical force + matching cost | dial | no | not declared | NOTE 2026-11-15 00:16 (hips never left ~0.97 without it) |
| low starts (lead-in crouch to goal, `low_start` 1 -> 0) | start state | dial | no | n/a | |
| walking starts | start state | rung steps (15% floor) | no | n/a | |
Gate: all off (hand_hold -1, press -0.5, low_start 0). Two separate down-press implementations
(hand-hold press via `assist_drop`/`press_max`, and `press_down` via `pd_*`) in the same perturb.

### harder_perturbed (passed)
Inherits all CrouchWalk help code but the rung has no hand_hold/press dial -> class defaults 0:
inert. `walk_start=(0,0)`. help_check still runs it with hand_hold forced 1 (reports "blend
height") - harmless but noise. Shikiri starts are a permanent episode type (gate included).

### recover (passed by hand 2026-11-21, gate 0.638)
| help | kind | fade | overrides? | declared | evidence |
|---|---|---|---|---|---|
| lowered gravity to `grav_min` 0.5 g (`hand_hold` dial 2 -> 0: full to difficulty 0.5, gone at 1) | world | dial | no | `action_help = {}` (correct) | recover.py: 9/24 survive at 1 g, 15/24 at 0.5 g (17:23 policy). Never produced a catch footstep; rung passed by hand |
| free_time (2 s of still / height pay held at full) | reward shaping | none, permanent (gate too) | no | n/a | NOTE 2026-11-20 19:45 |
| capture potential (XCoM shaping) | potential shaping | permanent | no | n/a | 16 -> 20/112 hard starts |
| FootstepPlan reward | shaping | **off** (footstep_plan 0) | | | "changed nothing" (20M + 5M) |
| Rescue (foot snapped in) | action+physics override | diagnostic only (`rescue` 0) | yes | not declared; guarded only by convention | |
| assist / posture help | | explicitly zeroed (assist_level 0, hand_hold_prior None) | | | |
Bug risk: gravity is MuJoCo model state. Recover.reset and Locomotion.reset set it; Stage.reset,
GotoFacing.reset, Stand/ShikiriRise/StandPerturbed do not. In a multi-stage worker on the same
scene (SceneSpec(1)), a helped recover episode followed by a goto_facing/stand episode inherits the
lowered gravity (env._build only rebuilds on a scene change). Today harmless (recover is rehearsed
at its top, hand_hold 0 -> 1 g), but latent if recover is ever rehearsed forward below difficulty 1.

### run (current rung; difficulty ~0.07, success ~0.01 at 10M)
| help | kind | fade | overrides? | declared | evidence |
|---|---|---|---|---|---|
| sprint hand-hold (`Run.hand_hold_prior`: A_SPRINT set to its intent label, full) | action override + imitation (walk label beside it) | would be hand_hold, but **the rung has no hand_hold dial -> never on** | yes, full | "imitate" (`{"*": "imitate"}`) | docs/running.md: lost helped in every type (falls 2.1 vs 3.0 s stand, etc.). Code left in, switched off |
| intent labels, walk command + sprint (`env._intent_row`, intent_label 0.5, sprint at SPRINT_LABEL_WEIGHT 1 via dim_scale; trust-region floor SPRINT_LABEL_STEP 0.15) | DAgger-like label every step, not carried out | none | no | not an action_help (labels need no declaration; help_problems only checks label_types) | run v1/v2: PPO shrank the sprint row under the label each time (NOTEs 18:45, 19:50, 21:03); dim_scale was dropped until 23:05 |
| sprint row seeded by ridge regression (`sprint_seed.py`), same row on the anchor teacher | init | one-off | n/a | n/a | held ~1M steps then shrank (21:03) |
| run guide reward (feet near gait targets while past walk speed) | reward hint | rung steps 10M-30M | no | n/a | |
| walking starts for the "walking" type | episode type (permanent, gate too) | none | no | n/a | |
| lunge launch pay + fall payback | reward | permanent | | | |
Evidence of odd behaviour: policy leans to 1.5-2.6 m/s on the walk gait and falls (v1); sprint
0.013, authority 0.17 at 10M (ladder.log 00:49). goto_opponent flagged FORGOTTEN in the forward
check (0.65 -> 0.48/0.55).
**Run-rung rehearsal carries other rungs' helps:** drills_advanced is rehearsed forward at its own
unfinished dials (rehearse_dials.json: dodge hand_hold 1.0, lift 0.72, strike 0.32, belt 0.16), so
dodge let-go overrides, lift assist forces, sticky belt and strike/belt/dodge labels all run inside
the run rung, and their imitation rows reach the trainer (ImitateCallback takes every worker's
info["imitate"]).
**Self-distillation teacher bug (HIGH):** pull / pull_still steps in rehearsed drills_simple /
drills_advanced leave help_mode "cues" self rows (`_cue_row`, "self": True) on every unhelped step
with a cue. train.py picks the frozen cues teacher only when the *rung's* stage has help_mode
"cues" (`getattr(STAGES[args.stage], "help_mode")`); for `run` it is None, so `set_imitate` gets
no teacher and `_imitate_pool` falls back to `teach = self.policy` (the live network). That is
exactly goal_distill v1's collapse ("the live network as its own teacher ... learned to ignore the
goal inputs"; NOTE 2026-11-18 22:38: goto_facing return 529 -> 20). Here the cheapest fix for the
loss is to stop listening to C_VEL / C_FACE cues - the same inputs the walking and goto rungs use.
Plausibly contributes to the goto_opponent / goto_facing slips flagged in the run's forward checks.
Check TensorBoard `train/imitate_self_share` on median_run to confirm rows are arriving.

### goto_facing (passed)
- Velocity hint in C_VEL toward the spot (`hint_local`, hh_speed 0.5 x hand_hold, slowing inside
  hh_slow). Input hint, HAND_HOLD, off at gate; no override, no declaration needed. Not distilled
  (no re-expression into unhelped inputs; rule 1 says only an imitation target must).
- Potential shaping toward spot/facing, stall ending: permanent reward structure.
- goto_gaze (not on the ladder): gaze blend "blend", fine.

### goto_opponent (passed 2026-11-21 on a 40-episode retest)
| help | kind | fade | overrides? | declared | evidence |
|---|---|---|---|---|---|
| gaze toward their head (`_gaze_prior`) | action blend | HAND_HOLD | blend (k=1 at hh 1: a full override early) | "blend" | help_check: 100% of steps helped at hh 1 and 0.5, gaze only |
| closer start (hh_dist 1.0-1.4 vs 1.4-3.0) | start state | HAND_HOLD | no | n/a | |
| goal episodes: stand-off spot in C_GOAL + C_FACE to B, whole episodes with chance k | input hint | HAND_HOLD | no | n/a | **goal-flag split**: NOTE 2026-11-18 21:28 - with goal 11/12 wins, without it stood still 12/12 |
| goal self-distillation (goal_distill.py: no-goal opponent samples -> frozen teacher with goal filled in) | distillation loss | distill 1.0, fade 15M from first distilled step | no | rung key `distill` | v1 live teacher collapsed (22:38); frozen teacher version passed |
| B blind policy, `move` dial 0.3 -> 1 | dummy | dial | | | |
Notes: the hand-hold goal flag is the cleanest example of rule 1 being broken by an *input* help
(the valid flag told helped from unhelped). goal_distill is a hand-rolled duplicate of what Drills
now does with `_cue_row` + frozen teacher (see section 3). goal_distill also applies its mask to
*any* sample with an opponent and no goal - harmless now (only this rung sets --distill).

### drills_simple (passed 2026-11-23)
Episode types push / pull / own. Per-episode `_helped` with chance k (HAND_HOLD).
| help | type | kind | overrides? | declared | evidence |
|---|---|---|---|---|---|
| closer start, pair shifted toward B's bales (not for pull: pull_centred) | all | start state | no | n/a | |
| arm help (hands to spots, press, effort) | push, own | **off** (`no_arm_help_types`) | - | - | retired 2026-11-22: push helped 37/48 vs unhelped 36/48, more falls |
| push walk hint (C_VEL into B x press_level) | push helped | input hint | no | n/a, not distilled (imitate_walk False) | |
| pull cues (walk back / strafe hint C_VEL, turn C_FACE) | pull helped | input cue, self-distilled (help_mode "cues", frozen chunk-init teacher), unhelped steps labelled (DAgger) | no | "imitate" | experiments.md: unassisted pull 12 -> 27/128 in 2.5M (p 0.001) |
| pull arm label (`arm_label`, help's arm dims on every pull step within reach, never carried out) | pull | label | no | "imitate" (labels) | oracle "arms" 66/96 vs 25/96 |
| B weakens over its toes (`overcommit_always`, pull_overcommit 0.4) | pull, helped or not | **dummy change at the gate too** | no | rule 3 compliant (same B) | 29/48 vs 2/48 without it |
| pull: B always advancing (`pull_advance` 1) | pull | dummy | | | |
| strength 0.8 -> 1, style shaping 1 -> 0.3 (floor, never 0), shikiri share, advance share | all | dials | | | style shaping stays at the gate by design |
| oracle pieces (`Drills.oracle`, walk/arms/hips/turn/...) | diagnostic | writes the action **outside apply_help** | yes | not declared; nothing stops --stage-set oracle=... in train.py | |
| switched-off code: `recover` (balance-first), `edge_pivot`, `pull_feet`, `hand_yield`, `pull_pre_side`, `pull_give_side`, `pull_charge_speed`, `imitate_walk`, `imitate_hips`, `dodge_hint`, pull_mode "slap", help_mode "full" for pull, `pull_height` (only with full) | | off | | | each with a probe note |

### drills_advanced (training paused; per-type difficulty: push/pull/own 1.5, pull_still 0.76, belt 0.42, strike 0.34, lift 0.14, dodge 0.0)
| type | help | kind | overrides? | declared | evidence / state |
|---|---|---|---|---|---|
| pull | as drills_simple + yank shaping | | | imitate | passed level |
| pull_still | brake cue (C_VEL back within 1 m, back from first touch), self-distilled; B presses back (`still_press` dial 1 -> **0.5 at the gate**) | input cue + dummy | no | "imitate" (label guard) | cue 30/48 at gate dials, 41/48 training dials; hand_hold now -0.52 (off). Doc table says "–", code says imitate: consistent in substance |
| belt | sticky belt (`grip_snap` within 0.2 m x k, holds tear only past the radius) | **world help (grip physics)** | no | n/a | 124/128 helped (fresh seeds) but after ~10M: hh1 109/128, hh0 10/128, gate 7/128: did not carry over; difficulty stalled ~0.4 (hand_hold 0.16 = 3 cm radius) |
| belt | arm script as label on every step, never carried out (`label_only_types`), grip label closed only within 5 cm | label | no | "imitate" | since 2026-11-23 14:04; no result logged yet |
| belt, lift (helped) | **walk hint into B once a hand holds the mawashi** (walk_slots) | input hint | no | **not in hand_holds.md table** | undocumented for belt/lift |
| strike | arm help: thrusts on a 3 Hz beat (BEAT_OBS visible every strike episode), open hands, full effort, grip_allow none | action override, full | yes | "imitate"; unhelped steps labelled **grip only** | strike_lab: helped 52/60 (d0), 50/60 (gate dials). Unhelped 73/73 blows fists -> grip label. Helped vs unhelped transfer unmeasured |
| strike | walk hint (strike_walk/push_walk), B always standing (`standing_types`) | input + dummy | no | n/a | |
| dodge | world help: B's line aimed `hh_aim` 1.0 m x k beside A, close start (0.8-1.0 m) already moving, A's back to its bales | world | no | n/a | full 13/48 vs none 4/48 (p 0.035) |
| dodge | let-go: hands open, grip_allow empty after 0.3 s touch | action override (A_GRIP) + **grip physics (grip_allow) not imitable** | yes | "imitate", unhelped labelled | let-go 21 vs 16 clean dodges at 2.0 s limit |
| dodge | `dodge_touch` dial 1.5 -> 0.5 s (eased success rule) | success criterion | | | |
| dodge | **difficulty 0.0, hand_hold 1.0: the full help never fades** - 13/48 at full help is below the step-up, so it stays at difficulty 0 | | | | docs: "a wider aim is the knob" |
| lift | close start belly-to-belly, sticky belt, **lift assist: upward force on B = K x each hold's lift (K = 2 x k), gated off while A walks in until 0.6 carried** | start + world + **physical force on B's body** | no | removed from action_help (correct), documented in hand_holds.md | 46/48 helped at full (fresh seeds); hh 0.5/0.25 ungated 8/32, 0/32; unhelped unknown. lift at difficulty 0.14 (hand_hold 0.72) |
| lift | old lift-lab arm plan (`lift_sink`, `lift_up`... in hand_hold_prior) | **dead code**: lift in no_arm_help_types | | | won 0/10 helped |
| leg_grab | types_off | | | | |
| all | z_gain 4 / z_boost 3 on strategy inputs, off_slot_rest 0, no hands-on pay in dodge/strike, long-touch cost in strike | training/reward | | | |

### sumo / economy (not reached)
No hand-hold dials. OpponentStage's `hh_edge` start shift reads hand_hold_level (0 at default) -
inert. Rehearse drills_advanced at top (no help); --imitate not set, so label rows are dropped.

---------------------------------------------------------------------------------------------
## 2. Flags

### Helps that never fade to zero by the gate (or are present at the gate)
- drills pull / pull_still: B weakened over its toes (`overcommit_always`) in every pull-slot
  episode, gate included - a dummy property, rule-3 compliant, but it means gate pull wins are
  against a B that folds once over its toes.
- pull_still: `still_press` 0.5 at the gate (half the gate's B press back).
- drills `style` shaping floor 0.3 and recover's `free_time` / capture shaping: reward hints kept
  at the gate by design.
- Walking starts' 15% floor (walk rungs, crouch_walk): never fades in training (not at the gate).
- dodge: hand_hold stuck at 1.0 (difficulty 0.0) - in practice never fades.
- Nothing action-overriding is active at any gate (all gated on k > 0 or `_helped`).

### Physical forces not in any declaration
action_help only covers the action, and hand_holds.md says forces need none but should not be
used. Inventory: Locomotion.pull (strafe, rung steps), Locomotion.assist (crouch_walk opening),
CrouchWalk hand-hold press, CrouchWalk press_down, DrillsAll lift assist (on B). Also world-physics
changes: Recover gravity, sticky belt `grip_snap`, `grip_allow` restrictions (helped arm help and
dodge let-go: physics constraints the imitation can't represent), B muscle weakening
(`_overcommit`), dodge B's initial velocity. help_check audits only actions, so none of these is
checked anywhere; there is no "world help" registry. The lift assist is a force on B conditioned on
A's pull - arguably a rule-3 violation (B is lighter when helped) and the doc's "springs" warning
applied to B; its own evidence is helped-only.

### Helps left in code but switched off
Run sprint hand-hold; Locomotion assist_modes / guide_modes / gravity_min (empty / 1.0 on every
stage); command_led (step_apart only); Recover Rescue and FootstepPlan; Drills recover,
edge_pivot, pull_feet, hand_yield, pull_pre_side, pull_give_side, pull_charge_speed, dodge_hint,
imitate_walk, imitate_hips, pull_mode "slap", help_mode "full" for pull and pull_height (only with
"full"), hh_charge_slow; DrillsAll lift arm plan in hand_hold_prior; thrust_mode "state";
CrouchWalk hold_slots ("unused"); oracle pieces.

### Inconsistent implementations of the same idea (unify)
1. **Privileged-input hints + their distillation** - four mechanisms: GotoFacing C_VEL hint (no
   distillation), GotoOpponent goal episodes + goal_distill.py (its own loss, frozen at first
   distill, fade 15M), Drills pull/pull_still cues + `_cue_row` (imitation rows, frozen per-chunk
   init teacher, IMITATE_STEP trust region, DAgger labels), Drills push/strike/belt/lift walk
   hints (no distillation at all). One "cue" API (stage returns cued vs free command; trainer
   distils from a frozen teacher it always owns) would cover them and fix the teacher bug.
2. **Who supplies the self-distillation teacher**: decided from the rung's stage class, not from
   the rows that arrive (bug above). Rows should carry it, or the trainer should always hold a
   frozen teacher whenever any worker can emit self rows.
3. **Per-episode "helped" coin**: Drills `_helped`, Run `_helped`, GotoOpponent `_goal_ep`, each
   `rng < k` at reset; `force_helped` exists for Drills (via getattr) and Run but not
   GotoOpponent; Drills keeps a separate label RNG, others don't.
4. **Fades**: difficulty dials (hand_hold, press, low_start, still_press, dodge_touch) vs rung-step
   ramps (aid_ramp, assist_ramp, guide_ramp, walk_start_ramp, head_ramp, run guide_ramp) vs
   within-episode (hh_time/hh_fade) vs per-type dials. Rung-step fades ignore whether the policy
   learned.
5. **Down presses / lifts on the pelvis**: two press implementations in CrouchWalk.perturb plus
   Locomotion.assist lift; lift assist on B separately.
6. **Gravity**: Locomotion.gravity_min (via aid, off) and Recover.grav_min (via hand_hold), set on
   the shared model in reset; non-Locomotion stages never restore it.
7. **Labels**: Stage.label_types/label_help, label_grip_only, label_only_types, arm_label_types /
   _with_arm_label, let-go labels in _let_go, env intent rows (walk + sprint, own weight and
   dim_scale), and help_problems only validates label_types (intent rows bypass the guard).

### Docs / tooling drift
- help_check.py `dim_names` has a "march" group but **no sprint group** (A_SPRINT 37): sprint
  overrides print as "-". The run rows in the audit showed 46-100% helped steps with "-" changed.
- help_check's default `--policy runs/_live/median_drills_simple/best.zip` no longer exists (crashes
  out of the box; needed --policy).
- help_check never exercises command_led (0 by default) nor the oracle path; it can't see forces.
- hand_holds.md table: lacks belt/lift/strike walk hints; dodge row still accurate; run row
  accurate (off). ladder.py comment on walk_backward's pull is stale.
- hand_holds.md "The trap" premise is satisfied by every active override today (imitate on).

### What the sprint / march removal touches
- stages.Run: hand_hold_prior / shape_action / imitation / action_help {"*": "imitate"},
  `labels_sprint`, `lunge_set` (gait sprint), `info["sprint"]`, authority / run_share metrics.
- env.py: `_intent_row` sprint branch, SPRINT_LABEL_WEIGHT, dim_scale; `march_apart` plumbing
  (env.march_apart, march_apart_dial, drive(), set_dials "march_apart"/"step_apart").
- train.py: SPRINT_LABEL_STEP / set_imitate_floor, sprint_seed fit/apply (also onto the anchor
  teacher), --march-apart, anchor-free "gait" group.
- symmetric_ppo.py: imitate_floor (only user is the sprint), dim_scale handling.
- sumo/sprint_seed.py, sumo/opponent.FrozenPolicy.march_apart, Stage.drive_b / opponent_action
  setting env.march_apart[1], OpponentStage.opponent_action.
- wrestler.py N_ACTIONS 38 (A_MARCH 36, A_SPRINT 37): every imitation mask, `_cue_row`
  (N_ACTIONS), mirror.py labels, help_check dim_names "march" group, frozen cue/anchor teachers
  and B policies of the old width.
- Locomotion.command_led + action_help["command_led"] and Stage.gait_honest (step_apart
  experiment), Drills.imitate_walk comments.
- docs/hand_holds.md run row, docs/running.md sprint hand-hold section.
- The walk-command intent label (non-sprint) survives the removal and should be kept.

---------------------------------------------------------------------------------------------
## 3. Prioritized fix list

1. **Self-distillation teacher in non-drills rungs** (HIGH, affects the running run rung): give
   the trainer a frozen teacher whenever any worker can emit "self" rows (the chunk's --init, as
   drills does), or drop self rows in rungs whose stage isn't the cue stage. Then check
   `train/imitate_self_share` on median_run and re-probe goto_opponent / goto_facing / drills pull.
2. **Dodge stuck at full hand-hold** (difficulty 0.0): full help wins 13/48, under the step-up, so
   the dial can't move; widen `hh_aim` or rethink dodge before more drills_advanced steps.
3. **Belt / lift transfer**: belt's sticky belt didn't carry (hh0 10/128); the label-only arm
   script has no result yet - run `help_check.py gap --goal belt` after a chunk. Lift: measure
   unhelped / hh 0 wins before trusting the assist (force on B; rule-3 risk).
4. **Unify cue hints** (goal_distill, Drills cues, goto_facing hint, walk hints) behind one API
   with a trainer-owned frozen teacher; declare input hints per type (incl. belt/lift/strike walk
   hints) in hand_holds.md.
5. **World-help registry**: list forces / physics changes per stage (pull, assist, presses, lift
   assist, gravity, grip_snap, grip_allow, B weakening) with their dial, so help_check can assert
   they are zero at gate dials.
6. **Gravity leak**: restore the model's gravity in Stage.reset (or SumoEnv.reset) for every stage.
7. **help_check fixes**: add the sprint group (or drop with the removal), fix the default policy
   path, exercise command_led.
8. **Prune dead help code** (lift arm plan, guide_modes, assist_modes outside crouch_walk,
   Rescue/FootstepPlan if not wanted, Drills switched-off knobs, sprint hand-hold) - most of it
   goes with the sprint/march removal; keep probe notes in docs/experiments.md.
9. Stale comments: ladder.py walk_backward pull; hand_holds.md table gaps.

---------------------------------------------------------------------------------------------
## 4. Static audit result (help_check.py --policy runs/_live/median_drills_advanced/best.zip)

Exit 0: "all action help declared, imitated where declared". Out of the box it crashes (default
policy path runs/_live/median_drills_simple/best.zip is gone).
- walk_* / walk_perturbed / recover / drills push, pull, own, pull_still, belt, lift: 0% of steps
  changed (pull's help is cues and labels; belt label-only; lift world help only).
- crouch_walk, harder_perturbed: blend on `height`, k 0.75 at hh 1, 0.38 at 0.5 (harder_perturbed
  only because the audit forces hand_hold; its rung has no dial).
- run: 46-100% of steps "helped" at k 1.00, "imitate", dims changed "-": the override is on the
  sprint, which dim_names can't name (no sprint group). Inert on the ladder (no hand_hold dial).
- goto_opponent / goto_gaze: gaze blend, 100% of steps, k 1.0 / 0.5.
- drills_advanced strike: 79% of steps, imitate, hand targets + effort + grip.
- drills_advanced dodge: 78% of steps, imitate, grip (the let-go).
The audit covers actions only: none of the forces / world helps in section 2 are checked.
