# After a body change: what to regenerate

Many tables, plans, poses and constants were built or tuned on the body as it was. After a change to the body
(`sumo/body.py`, `sumo/body_density.py`, `sumo/girdle.py`, `sumo/body_tune.py`, segment lengths, masses, joint ranges,
the resting pose) go down this list. Written 2026-12-15 for the new body (flesh-density girth, long arms, girdle,
shoulder drop, IK-solved resting arm); keep it current when something new is built from the body.

Rules that hold for every item:

- **Build under the change's switches.** While a body change is on trial it lives behind its `$SUMO_*` switches
  (`ab_queue.py switches` lists the ladder's; an arm's are in its spec), and every tool below runs with them set. A
  table built without them describes the body as it was.
- **Write beside, swap after.** Write new tables next to the old (`data/shikiri_postures_<name>.json`) and point a
  trial switch at them, so the body as it was keeps working until the bake.
- **Bake by deleting.** Once decided, the switch's value becomes the code's and the switch goes: its env read, the
  losing branch, its `ab_queue.SWITCHES` entry, the old table (the new one renamed over it), all in one commit with
  the goldens rewritten. Older runs then play on today's body; one is replayed exactly by checking out its
  run_info.json "commit".
- **Wrestler B** is built as A (`body_tune.HUMAN`), its frozen policies in `runs/dummies/new_body`. A change to the
  body changes B's too: check the drills' dummies still do their job (section 8).
- **Judge by numbers and stills**, not by the tool finishing: each item says what to compare.

Each item can go to its own session; they don't share files except where noted.

## 1. Tables built from the body (rebuild)

| what | file | rebuild | judge by |
|---|---|---|---|
| Shikiri crouch per body | `data/shikiri_postures.json` | `scripts\shikiri_lab.py --build` (docstring: `--grid`, `--depths`) | `--check --roster`: crouches held of 376 (today's body 347; new body on the old table 247, rebuilt 303); `res://shikiri_lab.tscn` |
| Crouch postures (posture.py's static postures at hip heights) | `data/crouch_postures.json` | `scripts\build_crouch_table.py` (docstring) | its own checks; crouch_walk untrained, paired seeds |
| Museum bodies (every viewer scene that poses roster bodies: kimarite museum, banzuke posters, dohyo-iri, interview, versus, hair / hit labs, pose library) | `data/museum_bodies.json` | `scripts\museum_bodies.py` | the scenes' stills (section 5) |
| Gait parameters (walk, back walk, jog) | `data/gait_params.json` | `scripts\tune_gait.py` (scripted gait), `scripts\tune_gait_policy.py` (the jog with the policy in the loop; `--validate`, `--write`) | `walk_lab.py --eval`; the run rung untrained; A/B a retune before adopting it |

## 2. Fitted at run time (verify, nothing to rebuild)

| what | where | verify |
|---|---|---|
| Running starts (mocap strides fitted to each body's lengths) | `sumo/run_starts.py` `pose_state` | starts on the eval bodies: hands and arms not inside the belly, feet on the clay; run rung untrained |
| Choreo clips from video (retargeted by directions) and their curves | `sumo/choreo_mocap.py`, `data/choreo_mocap/` | `choreo_lab.py --record` on the eval bodies; the lab's IK-shortfall track; re-run `mocap_clip.py` if hands now land inside the body (`hands_on_body`) |
| Belt drill's side-grab spots | `sumo/belt_spots.py` (from B's mawashi and A's reach) | `belt_probe.py` before / after |
| Carry drill's start (A's IK hands on the stone dummy's belt; the dummy's BMI cap) | `stages.Carry` `_place`, `TRIALS`, `b_lean`, `b_own_size` (BMI 43: the heaviest dummy a heavy A's arms got round, 2026-12-20) | `SumoEnv("carry")` resets at body difficulty 1: info `start_shift` / `start_cut` near 0 on every pair (a fatter belly may need a lower cap or other trials) |
| Hand-target box centre, reach clamp | `Wrestler.t_center` (from `q_nom`), `BodyTune.reach_inset` | `lock_check.py`; hands' rest in the body grid |
| Resting arm | `body_density.rest_arm` / `rest_abduction` (`Wrestler.q_nom`) | the body grid stills (section 6) |

## 3. Scripted plans and helps searched on the body (re-search)

| what | output | re-search | judge by |
|---|---|---|---|
| Belt lift (the lift drill's plan prior, `Drills._plan_prior`) | `runs/lift_lab/<set>/best.json` (`fixed_statue*` feeds the drill) | `scripts\lift_lab.py --search --set S [--warm ...]`, then `--record` | carried share and time off the clay vs the old set; `res://lift_lab.tscn` |
| Leg hook / thigh grab and their sticky helps | `runs/leg_lab/<set>/best.json` | `scripts\leg_lab.py --search`, `--levels` | wins at help 1 / 0.5 / 0 vs the old plans |
| Strike help settings (`Drills.thrust_*`, `strike_walk`, `hh_dist`) | `runs/strike_lab/<set>/results.json` | `scripts\strike_lab.py --search` on the current settings | wins, A falls, blows on B's arms vs before; drills.py comments record the old numbers |
| Hand-holds in general | `Stage.apply_help` targets in body units | `scripts\help_check.py gap --goal G --model <snapshot>`, and the audit `help_check.py` | helped wins hold |

## 4. Costs and limits tuned on the body (re-check)

| what | where | re-check |
|---|---|---|
| Locked joints / held tension (elbows "hung straight" is measured against the rest pose) | `stages.base` `LOCK_*`, `COCON_W` | `scripts\lock_check.py --model Z` before / after: a bent resting elbow must not read as locked or newly paid |
| Muscle capacity against the limbs' new masses | `sumo/muscles.py`, `config.LEG` / `ARM` | `scripts\swing_check.py --need --body all`; `$SUMO_MUSCLE_SAT` on a gate eval |
| Hip envelope, stops | `sumo/hip_envelope.py` | `scripts\hip_sweep.py --stops` |
| Grip reach (where holds slip) | `GripConfig.reach_*` | grips per episode in drills_advanced belt / lift, belt_probe |
| Collision excludes (pairs that start inside each other) | `body.py _excludes` | contacts at rest in the stand pose: none between a wrestler's own parts except where wanted |

## 5. Viewer (Godot)

Regenerate `data/museum_bodies.json` first (section 1); then stills of:

- stat-card portrait poses (`poses.gd`, pose library `--mode=roster`): hands placed by IK on roster bodies, so a
  longer arm or lower shoulder moves them; re-save poses that now reach through the belly
- kimarite museum `--sheet` (`kimarite_poses.gd`), and `--audit=F:\abs\a.json` read by `scripts\museum_audit.py`
  (limbs short of their targets, bodies cutting into each other); run it on the old export too
  (`--bodies=`, from git) and compare: most flags are loose contacts the poses always had
  (the museum swings arms out of bodies itself, `posed_wrestler.gd clear()`; `--no-clear` to see the poses raw)
  and the pose library's Pairs tab edits on top (`data/pair_pose_edits.json`): reaches hold onto the new bodies, but
  free limbs' joint angles and moved spots were set by eye on the old ones; check those entries (• in its list)
- kesho-mawashi and its fringe (`kesho_mawashi.gd`, sized from the body), makuuchi dohyo-iri `--shot`
- body hair patches (`body_hair.gd`, on back and upper-arm geoms), wraps (`wraps.gd`), skin jiggle zones (`skin.gd`)
- picture banzuke, versus `--mode=stand`, interview (posed waist-up)
- the training montage's replays (`scripts\montage.py --all`) play post-humanization policies on today's `HUMAN`
  body: after a body change they re-record on it (pre-humanization policies on today's body too: the old one is in
  git history)

## 6. Checks and tests

- Against the human form: `scripts\body_audit.py --out runs\body_audit\NAME.json` under the new switches, and
  compare it with `docs/body_audit.md`'s tables (heights, segments, spans, girths, mass shares, ranges, traits).
- Identity: with the switches off the model is byte-identical to before (hash every eval body's `wrestler_xml`,
  both prefixes, against HEAD: `git archive HEAD sumo data` into a scratch dir, `PYTHONPATH` there).
- `scripts\check_mirror.py --stage drills_advanced` with the switches on (the step-1 mismatch it prints is B's
  unmirrored motion and shows with every switch off too).
- `scripts\snapshot_check.py` (new state such as the girdle's must snapshot).
- Feats: the real lifts in `data/body_feats.json` (docs/body_pipeline.md "Feats the body must manage") must stay
  within the muscles' capacity at the lifter's and lifted one's sizes: `scripts\feat_check.py` (each feat's worst
  joint ratio in its best posture, under 1; 2026-12-22: 0.41-0.97), and held still in that posture A must carry all of
  B for a second (`runs/probe/feat_replays/feat_start_fixed`).
- Body grid: standing replays of the five reference bodies before / after (`runs/body_grid/`, the replay grid
  `--cols=5 --page=10`, front / three-quarter / side).
- Untrained paired evals on the stages that feel the body most (run, drills_simple, walk_perturbed,
  harder_perturbed, drills_advanced): `runs/probe/new_body_split/run.py` is the pattern (one row per switch, the
  trained arm back on the old body, B's girth apart).
- Goldens: rewrite at the bake (`tests/golden.py --update`), saying why, in the bake's commit.

## 7. Bringing the policy onto it

A big body change under a trained policy is eased in (docs/body_pipeline.md "The schedule"; the girth was once
blended in halfway) when it costs the policy; measure first which parts do (untrained, paired, leave one out:
`runs/probe/new_body_factors/run.py`, `analyze.py`). The new body (2026-12-15): phase 2 of its A/B failed on harm,
but the leave-one-out found nothing worth ramping (full new body vs old pooled over five gate stages -0.9 +- 0.9
points; narrow hips +3.3 and the neck +2.5 help, girth trades the run, -13, for the drills, +6), so every switch went
on at full and the run rung was reopened as a detour from drills_advanced's policy (`runs/ladder.log` 19:13), held to
train 20M steps before its gate may pass (`MIN_STEPS` in the rung's run dir, scripts/ladder.py), then re-gating
upward. Baked 2026-12-22 (the rules at the top): the
switches deleted, the tables swapped in, docs/body_pipeline.md updated.

## The new body's bake (2026-12-16)

Baked once the run rung and drills_simple had passed on it (the user's call: drills_advanced was still in flux on the
old body, so it was no yardstick): `sumo/baked.py` held each former switch's value, now the code's (unset or empty:
the new body; "0" off), and its value before, which `runs.run_env` filled in for older runs' replays (deleted
2026-12-22 with the switches, section 8). Checked: every
eval body built and stepped bit for bit the same as under the switches, and the old values the same as the code before
with nothing set; goldens rewritten on it. Done before the bake: section 1's tables (crouch, newbody3 shikiri, museum);
section 2's run starts (hands and forearms kept 5 mm outside the body); section 3's lab re-searches
(`runs/body_change/labs/`: strike's best setting held only 43 vs 38 of 80 on fresh seeds, not adopted; lift and leg
plans re-searched, the drill uses neither); section 5's stills (`runs/body_change/stills/`); section 6's mirror (two
test bugs and the yank beat fixed) and snapshot checks; section 4 in `runs/body_change/checks/sec4/`. Found and left
open: with the girdle on, the elbows' swivel leaves a tightly folded arm's hand 16 cm off its target
(`tests/test_elbow_swivel.py`, xfail); the resting upper arm presses up to 2 cm into the heaviest bellies, as
`body_density.rest_arm` intends. Section 2's choreo clips (`runs/body_change/choreo/`, `measure.py`, `table.txt`: tiny / median / giant, old body
against new): the three clips from video had been built on the old body (arm 0.603 m) and on the new one sent the head 41 cm
and a hand 35-48 cm off in the shiko's crouch (the head from the new crouch table, the hand from the elbows' swivel); rebuilt
on the new body (`mocap_clip.py`, shiko_2view's keys from its curves) and `hands_on_body` now counts the cone limbs (it
skipped them: hands sank into the thighs unseen), the hands' targets now sit 0-4 cm in (12 cm at most, giant shiko_2view's
left hand) and the feet land closer than on the old body; shiko_2view's head within 4-9 cm. Left: the front-only
`shiko_mocap`'s head misses 26-53 cm in its deep crouch (its fit leans the trunk 3-20 deg, the new crouch table 66 deg at
that depth; the merged shiko_2view is the clip to use); the built-in clips' hand targets overshoot reach 5-10 cm more
(their pose units scale with the longer arm's box) and chiri's hands sit inside a quarter of the time (3-8 cm). No stage
trains on the video clips yet. The belt spots are another session's (B on the new body).

## Soft bellies' bake (2026-12-19)

`$SUMO_SOFT_BELLY` (belly and chest contacts as soft as each body's fat, `body_density.soft_tissue`) and its shikiri
table (`data/shikiri_postures_soft.json`, the four heaviest grid bodies rebuilt) baked after a
4-chunk probation on the ladder (docs/soft_belly.md). A later body change that moves the belly's or chest's capsules, the
body's mass split or `EXTRA_SHARE` changes their softness too (it is read off them): re-check the shikiri table's heavy
cells and the lift lab.

## The belly's knee (2026-12-20)

`$SUMO_BELLY_RMAX` 0.275,0.3 (`body_density.belly_deepen`), baked straight away (the user's call:
a small change, only the heaviest bodies). A capsule's depth is its height, so the deepest bellies (BELLY_DEPTH 1.2)
rose past the chest: Konishiki's (184 cm, 285 kg) 0.67 m deep, its top over his chest's axis (res://girth_compare.tscn,
his side photo). Past a radius of 0.275 m (at 1.80 m) the belly grows at 0.3 of its rate, bending smoothly (a parabola over ±1.7 cm, `_smooth_max0`, exactly zero clear of it;
and the half length's stop eased the same way, so the depth has no kink in weight or height); its back, width and bottom
kept. Depths: Konishiki 0.666 -> 0.593, giant (204 / 285) 0.657 -> 0.633, short_heavy 0.568 -> 0.541, hard_whale 0.602 ->
0.574, gilded_throne 0.608 -> 0.583; Takakeisho, Ichinojo, Akebono and everyone at BMI 60 and under untouched
(`tests/test_belly_knee.py`). Tried first and dropped: a hard ceiling (every body past BMI ~75 at a height the same
depth), an ellipsoid with its height eased (+9% MuJoCo step, +2% env step; the knee made it unnecessary).
Downstream: masses and BMI unchanged (segment masses come from height and weight alone); the belly's centre of mass
moves back (Konishiki's abdomen ~4 cm, the whole body's under 1 cm), its fat layer thicker so its contact a little softer
(solref 0.229 -> 0.24), the resting arms 1.5 deg less abducted. Rebuilt: the shikiri table's heavy cells
(now `data/shikiri_postures.json`, its "how"): roster 302 / 376 held against 291 without the knee, the giant 5 -> 8.
Not rebuilt: the crouch table (posture.py's grid search doesn't reproduce its own heavy rows on the unchanged body, off
by up to 0.6 rad of lean, so a rebuild would be noise). Regenerated: museum, scene and girth-check bodies.

## 8. Wrestler B and the old body

**Done 2026-12-16 / 2026-12-22.** B's frozen policies were swapped for new-body ones (`runs/dummies/new_body`) on
2026-12-16 and B built as A; on 2026-12-22 `PAST`, `$SUMO_B_NEW_BODY` and every baked body switch were deleted
(goldens: the new code's defaults matched the old code under `SUMO_B_NEW_BODY=1` on all 109). What follows is how it
was planned.

B (drills' dummies, frozen stage opponents, the self-play pool) kept `body_tune.PAST` while its frozen policies were
ones that learned on it. Once the policy is back to its old level on the new body (drills_advanced as before), swap
B's frozen policies for new-body ones the policy learned, give B the new body (`$SUMO_GIRTH_B`, the shoulder drop's
`both`, `$SUMO_CONE_LIMBS=both`, the girdle unheld), check each drill's dummy still does its job (a drill judged
before / after on paired seeds), and then remove `PAST` from training. What still reads `PAST` then is history:
pre-humanization milestones and the montage's replays of them; keep the body definition for those or let them go.

After B's swap (the user's call, 2026-12-16): re-record the training montage (`scripts\montage.py --all`; its
post-humanization replays play on today's body and B's dummies), so it shows the new body throughout.
