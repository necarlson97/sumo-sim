# Soft bellies

Wrestlers' bellies and chests should give like a sumo wrestler's: several cm when two press together, more on the
heavier bodies. Begun 2026-12-17, out of the lift drill's work (belly-to-belly pressing is part of a real tsuri),
but wanted for realism whatever lift does.

## Why the body needs it

MuJoCo's contact force is mass-normalised. At rest a contact r deep holds

    F = k r / R,   k = 1 / (dmax^2 timeconst^2 dampratio^2),   R = (1 - d(r)) / d(r) x A

with d(r) the `solimp` ramp (dmin at first touch to dmax once r reaches `width`) and A the contact's inverse effective
mass. Checked against a 150 kg sphere on a plane: the simulator runs 2-20 % deeper (friction pyramids), closest under
hard loads. A live contact's stiffness and give are `data.efc_KBIP[i, 0]` and `data.efc_R[i]`.

So one `solref` per tissue (`body.TISSUE`) makes a heavy body's belly *stiffer* in N per cm, because more mass sits
behind the contact. Real fat goes the other way. And the table's values are judgement calls tuned for blows: two
median bellies pressed at 1 kN give 1.7 cm between them.

## What the data says (2026-12-17)

- **Fat thickness.** Abe et al.'s sumo B-mode ultrasound equation, body density = 1.088 - 0.00036 x (nine-site sum, mm),
  run backwards through Siri: 30 % body fat ~18 mm a site, 40 % ~24 mm; the abdomen typically 1.5-2x the mean
  (assumed: the per-site table wasn't found), so **3-5 cm** of belly fat. CT of sumo: little visceral fat
  (visceral : subcutaneous ~0.25), much subcutaneous. The body's own estimate (body_density's extra mass laid as a
  shell, plus 12 % fat on the lean man: 3.1 cm on p0 to 5.2 cm on p100) agrees.
- **Abdomen stiffness.** Trosseille et al. 2002 (cadavers, seatbelt): 12.9 kN/m, 765 N s/m. Ramachandra et al. 2016
  (belt at 4 m/s): 2.8-4.7 kN at 110-177 mm. A broad belly contact (2-4x a belt's area) and a braced, muscular wall
  are stiffer: **~25-60 kN/m a belly, 12-30 kN/m two in series, 3-8 cm combined at 1 kN**, and giving 10 cm or more
  under hard loads: the give is the whole abdomen, not only the fat.
- **Chest.** Static thoracic stiffness (Lobdell) ~26 kN/m, about twice the abdomen's: the chest gets half the
  belly's give.

Sources: Abe et al. (Semantic Scholar 721e56fd), JSSM 2006 combat sports issue, Trosseille et al. 2002 (PubMed
17096219), Ramachandra et al. 2016 (SAE 2016-22-0004), Hardy et al. 2001 (SAE 2001-22-0001).

## The model

`$SUMO_SOFT_BELLY` (`body_density.soft_tissue`, applied in `body.wrestler_xml`): each wrestler's belly and chest
`solref` / `solimp` from their own fat layer h and their contact mass m (~0.38 x body mass at the belly's front,
measured), so that depth for a given force follows the fat:

- the median body is set to the data's middle: two median bellies **~6 cm at 1 kN** (lift lab `--plush 2.5`), firming
  at the abdomen's depth (`width` ~10 cm) rather than the fat's;
- every other body: `width` x h / h_median, `timeconst` x sqrt(h / h_median x m / m_median) (the mass scaling cancelled);
- the chest the same way at half the belly's give.

## Roadmap

| # | Step | Status |
|---|---|---|
| 1 | The switch: per-wrestler belly and chest softness from fat, A (and B when `$SUMO_B_NEW_BODY` or "both"; off: the XML unchanged). On the median: belly-to-belly 6.1 cm at 1 kN, chest 3.5 cm; on a pressed lift start it holds the same 7.3 cm press as `--plush 2.5`, stable | live 2026-12-18, baked 2026-12-19 (step 10) |
| 2 | Lift lab runs the real body by default (reads `runs/ab_queue/switches.json`); `--plush` / `--fat-soft` stay as try-out dials until the bake, then go | done |
| 3 | Untrained checks (`docs/body_change_checklist.md`): blow peaks, bruises and ripples (same tissue table); pushing (yorikiri / oshi on paired seeds); `rest_arm`'s press into the belly, shikiri and crouch tables; `snapshot_check.py`; goldens rewritten for the cases it changes | done but the goldens, rewritten at the bake (below) |
| 4 | Viewer: bellies 5-10 cm into each other must read as squash, not clipping: a sustained press-dent in `skin.gd` from the contact depth | done (below) |
| 5 | A/B through the queue: phase 1 drills_advanced unhelped (belt reach, clinch, lift), phase 2 the full recipe's cost; promotable on human accuracy if not too punishing | **failed phase 1** 2026-12-18 (`runs/ab_queue/soft_belly3`; soft_belly and soft_belly2 died of the machine running out of commit, not the switch): belt + lift reach s - c -0.072 +- 0.028 (49 gained, 78 lost of 400, 2.6 se; the rule failed it past 2 se), by body giant +0.03, median -0.09, short_heavy -0.16, tall_light -0.06, tiny -0.08; drills_advanced 5 vs 6 (p 1.0). Not promoted; the rules: phase 1 passes unless reach down > 2 se or drills_advanced worse at p<0.01 |
| 6 | Decision (the user, 2026-12-18): live without more A/Bs. Soft bellies are a realism and look upgrade that justifies itself unless obviously harmful, and probed on and off the switch moves no policy's belt reach (below) | decided |
| 7 | Last untrained checks with the switch on: `check_mirror.py --stage drills_advanced` (contact parameters are per geom, mirrored pairs must match) and `lock_check.py --model <live>` before / after (the arms press the softer trunk ~30% less: no new locked-elbow pay) | done 2026-12-18 (`runs/probe/soft_belly/step7/`): mirror: kinematics and observation exact, on as off (the step-1 mismatch is B's unmirrored motion, 2.9 on vs 3.4 off); locks on a copy of the live policy, 30 episodes each: drills_advanced elbows near straight 0.29 vs 0.30, cost 0.0051 vs 0.0054 a step, drills_simple 0.28 vs 0.25, 0.0049 vs 0.0044; knees on their stop under 1% of steps either way (6-episode runs had shown 0.48 vs 0.16 on the elbows: chance) |
| 8 | Go live: the ladder stopped (it was: idle since 11:43, below), the live run copied without checkpoints / tb as the rollback point `runs/median_drills_advanced_pre_soft_belly`, `SUMO_SOFT_BELLY=1` and `SUMO_SHIKIRI_TABLE` = `data/shikiri_postures_soft.json` in `runs/ab_queue/switches.json` (B soft too, through `$SUMO_B_NEW_BODY`), a NOTE in ladder.log, relaunched | done 2026-12-18 15:58; the first chunk's run_info.json records both |
| 9 | Watch 4 chunks for obvious harm, judged by the A/B queue as a probation (`runs/ab_queue/soft_belly_live`: no arms, the item put straight on probation): after 4 chunks the live policy against the rollback point on the paired gate episodes of drills_advanced and the 9 rehearsed / earlier stages, plus the belt probe; kept unless every stage pooled is worse at McNemar p < 0.01 or drills_advanced alone at p < 0.05 (`probation.py`, written 2026-12-17 before any results); otherwise the queue rolls back the run and the switches itself. (The first plan, against the 4 chunks before, had no baseline: the gate's rules changed 2026-12-17, B at each eval body's own size.) Physics blow-ups are watched by hand (MUJOCO_LOG.TXT, NaN resets) | kept 2026-12-19 05:46: pooled 111 gained vs 91 lost (p 0.18), drills_advanced 8 vs 4 (p 0.39); belt probe ever 0.26 -> 0.34, ok 0.15 -> 0.24, press on the own trunk 583 -> 404 N; MuJoCo instability warnings 5 in the 8 h after going live, 6 in the 16 h before (none since) |
| 10 | Bake (`sumo/baked.py`, as the new body's, 2026-12-16): `SUMO_SOFT_BELLY` ("1", "0") and `SUMO_SHIKIRI_TABLE`'s value now the soft table (runs record their table, so older runs keep theirs); both out of `runs/ab_queue/switches.json` and `ab_queue.SWITCHES`; goldens rewritten (`tests/golden.py --update`, the bake's commit says why); lift_lab's `--plush` / `--fat-soft` dropped; CLAUDE.md and docs/body_change_checklist.md note it. The variable stays readable as the baked ones do ("0" off), so runs before the bake replay on their own bodies; that is all that is left of the switch | done 2026-12-19. `ab_queue.SWITCHES` keeps both, as it does the new body's baked switches (an arm may still set "0"; the queue clears what it lists). Goldens: all 105 changed from the first step, solo stages too (at rest the belly already touches the own hanging upper arm, `body_density.rest_arm`), and with the old values pinned they were all as before |
| 11 | Follows B's swap (body_change_checklist.md section 8): B is soft through `$SUMO_B_NEW_BODY` today; when that is baked or B's body changes, soft follows it with no switch of its own | done 2026-12-22: B built as A, `$SUMO_B_NEW_BODY` and the baked switches deleted (soft tissue always on, both wrestlers) |

Open, not blocking: the giant's shikiri cell holds 5 of 8 (8 on newbody3) and Deep Wave 4 of 8 (7); p90 lifters' belt reach is a separate problem.

**Why phase 1 failed (2026-12-18, `runs/probe/soft_belly/cross/`).** Each policy probed with the switch on and off (the same 400 paired episodes, the A/B's own switches): soft bellies change no policy's belt reach (start +0.003 +- 0.026, control arm +0.005 +- 0.030, soft arm +0.018 +- 0.026). The difference is in what the arms learned: the control arm's policy reaches 0.320 against the start's 0.263, the soft arm's 0.230 with the switch off and 0.247 on (s - c with both off: -0.090 +- 0.030). So the bodies don't keep the hands off the belt; the soft arm's 5M steps didn't learn the reach the control's did. One training pair can't tell the switch's effect on learning from run-to-run drift (belt_side2 and its cost phase reversed the same measure, which is what belt_side3/4_cost replicate). The 15 short_heavy belt seeds the soft arm lost, both arms, paired by seed: `runs/probe/soft_belly/flips_pairs/` (`belt_probe.py --only --record`).



## Lift lab findings so far

- Belly pressing: at today's softness a pair started 4-8 cm pressed bursts apart; at 2-3x softer they hold.
- The baked body can lift median lifting median (every arm of a one-change-off bisect won, 3-8 cm): an earlier loss
  was a one-start search's luck. The p90 lifters fail even at 1.5x strength (plan shape or geometry, not muscle).
- A hip thrust (`thrust` knob: the feet's targets go back as the lift rises) wins median lifting median on all 3
  starts (6.8 cm rise; `runs/lift_lab/over_thrust/`).

## Untrained checks (step 3, 2026-12-17)

Everything on the ladder's switches, B soft too (`$SUMO_B_NEW_BODY`); files in `runs/probe/soft_belly/`.

- **Identity:** with the switch off, every eval body's XML (and p10, p90; both prefixes) hashes the same as HEAD's.
- **Snapshots:** `snapshot_check.py` ok with it on (sumo, recover).
- **The policy, untrained** (`run.py`, the live drills_advanced latest.zip copied, gate episodes, paired):

  | stage | off | on | gained / lost | McNemar p |
  |---|---|---|---|---|
  | drills_advanced | 21/50 | 17/50 | 2 / 6 | 0.29 |
  | drills_simple | 29/50 | 28/50 | 7 / 8 | 1.0 |
  | harder_perturbed | 66/100 | 63/100 | 6 / 9 | 0.61 |
  | run | 69/100 | 74/100 | 13 / 8 | 0.38 |
  | walk_perturbed | 45/50 | 47/50 | 4 / 2 | 0.69 |

  Nothing significant. drills_advanced's loss sits in push (9 -> 6 of 10) and dodge (10 -> 8): the one to watch in the A/B.
- **Blows** (`impacts.py`, 48 probe episodes a side, same seeds): blows taken on belly / chest 83 -> 32, their p90
  smacking force 3.3 -> 1.9 kN, mean bruise 0.11 -> 0.06; blows elsewhere about the same (300 -> 249, p90 2.2 -> 2.0 kN).
  Soft trunks take hits as pushes, as flesh should; bruises and ripples follow the smacking force, so they shrink there too.
- **Resting arm** (stand, zero action, 3 s): the arm presses into its own trunk with half the force or less
  (median 565 -> 320 N) and sinks further on the heavy bodies (p100 1.8 -> 4.4 cm, short_heavy 1.5 -> 3.1 cm,
  median 1.8 -> 1.3 cm).
- **Shikiri table** (`shikiri_lab.py --check --roster`, `shikiri_cells.py`: holds per grid cell): on newbody3 held
  279 -> 272 of 376, all the loss in four heavy cells (1.84 / 1.94 / 2.04 m at 222 kg, 2.04 m 285 kg; the giant 8/8 ->
  3/8, its belly on its thighs). Those four re-solved under the switch, the other 21 kept as they were (seeded through
  the build's `.partial.json`): `data/shikiri_postures_soft.json`. None of the four reached the build's 7/8 (5-6 of 8,
  its fallback: best held). On it the roster holds 291 of 376, more than today's body on newbody3 (279): 194 cm 222 kg
  8 -> 13 of 24, 184 cm 222 kg 49 -> 52 of 56; the giant 8 -> 5 of 8 is the one cell still behind. The A/B's arm sets
  `$SUMO_SHIKIRI_TABLE` to it.
- **Crouch table** not checked: posture.py's static solve doesn't settle contacts; crouch_walk feels it through the run
  and walk evals above.

## Viewer squash (step 4, 2026-12-17)

`skin.gd` `_squashes` / `skin.gdshaderinc` `skin_squash`: each frame, every overlap between a wrestler's belly or chest
capsule and another capsule (the other wrestler's, via `Skin.link`; its own arms and hands only where `body.py
_excludes` lets them collide) flattens the skin in the vertex shader. Two soft parts meet on a shared plane halfway
through their overlap (each Skin works out the same plane, so the faces coincide); a firm part (arm, head, belt, thigh
of the other) is pressed in with its own shape. The skin within a band (2.5 x the depth, 4 cm at least) round the press
swells out by up to 0.6 x the depth, about the pressed cap's volume. It is read off the posed bodies, so it works on
every replay, old ones too. `--squash=0` turns it off to compare. Stills: `runs/probe/soft_belly/squash/` (`cmp_bb_*`:
10.5 cm belly to belly at a pressed lift start, `cmp_cb_*`: 10 cm chest into belly; left off, right on); `deepest.py`
finds a folder's deepest overlaps.
