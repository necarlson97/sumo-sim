# The hip's envelope: a range of motion that depends on where the leg is

Design, 2026-12-13. Built the same day behind `$SUMO_HIP_ENVELOPE` (`sumo/hip_envelope.py`); results of checks 1–4 below. Its A/B
(`runs/ab_queue/hip_envelope`) promoted it (pooled 79 gained vs 58 lost) and probation kept it (78 vs 60;
drills_advanced 8 vs 3); baked in 2026-12-14: on for wrestler A's body (`body_tune.HUMAN`) in every stage, so a
fresh ladder climb from the first rung trains with it. Wrestler B (`PAST`, frozen policies) stays without. This follows from the wide-hips A/B (`runs/ab_queue/hip_wide`, rolled
back after probation). It replaces the plan to widen the hips on a schedule, whose first step was the sweep in
`scripts/hip_sweep.py`.

## What we found

- **Opening the hips cost balance, not the shiko's range itself.** The A/B opened hip_abd to 1.6 rad and
  hip_rot to ±1.0 rad (`body_tune.HIP_WIDE`). Its probation lost 55 to 102 seeds, all on the balance
  stages (recover 0.53 → 0.37, crouch_walk 0.64 → 0.43). An untrained sweep of the live policy
  (`hip_sweep.py`, `runs/probe/hip_sweep/report.txt`) put all the cost on rotation:
  - abduction opened alone: 9 gained / 13 lost;
  - rotation opened alone: 19 / 31;
  - the cost appears by half width.
- **The rotation stop was holding the stance leg.** With the stop open but the IK still clamping at the old
  range, the hips still went up to 0.27 rad past it. That's load, not asking. The stop's own constraint torque
  (`hip_sweep.py --stops`, `runs/probe/hip_sweep/stops_report.txt`) settles it:
  - the load sits on the external-rotation end (toes out; `hip_rot` lo, checked on the model);
  - in 42–100% of a stage's episodes;
  - 62–96% of it on the stance leg;
  - median 36–68 N m, p90 131–256, p99 255–531, max 1285;
  - the policy's own motor pushes into it for 0–3% of that.

  The hip rotators' peak is 60 N m. Without the stop, the loaded leg twists out and the wrestler falls.
- **The shiko needs the range only where the leg is.** The mocap shiko on the puppet (`data/choreo_mocap/shiko_mocap.json`,
  IK unclamped):
  - the lifted leg at its top: flexion 73°, abduction 83°, rotation −57° (external);
  - the stance leg stays inside the old ±40°.

## What a human hip does

van Arkel et al. 2015 ([J Biomech 48:3803](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC4655836/)) measured
8 cadaver hips. They applied 5 N m in each rotation, across the whole range of flexion and ab/adduction:

- **The slack (un-resisted) rotation range depends on position.**
  - Up to 50±10° in total in mid-flexion with neutral ab/adduction.
  - Near zero towards full extension, deep flexion and high ab/adduction.
  - 44±15° more at 60° flexion than in extension.
- **The slack range shifts.**
  - With neutral or high adduction: towards internal rotation in extension, external rotation in flexion,
    linearly with flexion.
  - With high abduction: most external at mid-flexion, a parabola. That is the shiko's leg.
- **Stiffness past slack:** 0.8±0.3 N m/deg at 5 N m, greater where the slack range is greater.
- **Where the range ends.** Beyond the capsule, the end of range is bone and labrum (impingement). The capsule
  engages to keep the hip from it. Clinical ranges, with skin and muscle on, are wider than the capsule's
  slack range.

How stiff is the end itself?
- The capsule alone is soft at our loads. At its measured stiffness it would need tens of degrees to carry
  the 200–500 N m our stop carried.
- In a person, that load is carried by the rotator muscles (ordinary adults' external rotation about 50 N m,
  internal 65 N m, [dynamometer data](https://pmc.ncbi.nlm.nih.gov/articles/PMC8179216/table/table-2)) and,
  at the true end, by the bony stop.
- So a hard, load-bearing end where we had it (±40° in extension) is human. What's not human is that end
  sitting in the same place whatever the leg's position.
- Chen & Franklin's 2025 meta-analysis of in vivo joint moments found no passive hip rotation datasets at all
  (their Table 2). There's no in vivo curve to fit, so the design leans on the cadaver envelope and clinical
  ranges.

## The design

Three parts, each a human fact. Wrestler A's body only (`BodyTune` field `hip_envelope`, HUMAN). B's PAST
body keeps today's fixed ranges, so its frozen policies are unchanged.

### 1. The hard end moves with the leg (implicit, MuJoCo's joint limit)

For each hip, the hip_rot and hip_abd limits are a function of that hip's flexion f and abduction a. A new
module, `sumo/hip_envelope.py`, works them out; Supple scales them as `joint_range` does now.

- **External rotation:**
  - end = 0.70 + 0.30 · g(f) · h(a) rad;
  - g(f): a bump, 0 at f ≤ 0, 1 at f = 70°, 0.5 by 120°;
  - h(a): 0 at a ≤ 20°, rising to 1 at a ≥ 70° (moved up from 0–60° by check 1, below);
  - so 40° standing, opening to 57° flexed and abducted (the shiko's top), and no further.
- **Internal rotation:**
  - end = 0.70 + 0.10 · g(f) · (1 − h(a));
  - a little more in flexion with neutral abduction, as the paper shows;
  - unchanged in abduction.
- **Abduction:**
  - end = 1.00 + 0.60 · g'(f);
  - g'(f) rising from 0 at f ≤ 0 to 1 at f ≥ 60°;
  - so 57° standing and 92° flexed (matawari and the shiko's 83°).
  - Abduction opened alone cost nothing in the sweep, so this is the low-risk half.
- **The model:** MuJoCo's `jnt_range` for these joints is set every physics step from the current qpos,
  in `Wrestler.actuate`, before `mj_step`. It stays a constraint, solved implicitly, so a stiff end is stable
  at 5 ms. An explicit spring that stiff would not be: about 20 000 N m/rad against a swing leg's ~0.08 kg m²
  of rotational inertia gives kd·dt/I well past 2; `docs/body_pipeline.md` "armature" has the same problem.
- **The ratchet:** the end may close only as fast as the joint follows. If the leg extends while turned out,
  the end stops at the current angle, and the capsule torque (part 2) brings the leg in.
  - Without the ratchet, MuJoCo would see a sudden violation and kick the leg.
  - The ratchet state lives on the wrestler, so `snapshot.py` carries it. `jnt_range` is already in
    `MODEL_FIELDS`.
- **The IK's clamp** (`Wrestler.q_lo / q_hi`) uses the same functions at the planned flexion and abduction.
  So an action can ask for the shiko's rotation only with the leg flexed and abducted.

### 2. The capsule's soft toe region (explicit, small)

- **Torque:** over the last 0.20 rad before each end, a torque rising to about 25 N m at the end. The fitted
  form is τ = k1 (exp(k2 Δ) − 1), with 0.8 N m/deg at 5 N m (k2 ≈ 9.2 /rad).
- **It's weak by design.** The capsule tells the leg it's near the end; it doesn't carry the stance leg.
  The hard end (1) and the rotators (the policy) do that.
- **Stability:** its peak stiffness is about 230 N m/rad: kd·dt/I ≈ 0.2 at 5 ms on the swing leg, stable
  explicitly.
- **Where it goes:** into `qfrc_applied` beside the grips' forces. It's a body stage in
  `docs/body_pipeline.md`, with van Arkel as the source.

### 3. The stretch pain (a cost, your proposal)

- **Units,** one per hip and side, in `Stage.posture_terms`:
  - the capsule torque over its 25 N m peak;
  - plus the hard end's constraint torque over `LOCK_TAU` × mass scale, capped as `lock_units` caps the knee's.
- **Its weight starts at 0** and is raised like the locks' (`docs/body_pipeline.md` "locks").
- **What it does:** walking and standing pay to stay off the end, and a shiko pays because the move is worth
  more. It reads the same curve as part 2, so stiffness and pain share one source.
- **Why the stop term matters:** the stance-leg load the stop carried (median ~60 N m) costs something.
  The policy then has a reason to brace with its own rotators or place its feet differently, which nothing
  asks of it today.

### What else changes

- **Injuries** (`sumo/injuries.py JointLoads`) cache `jnt_range` at construction. They must read the live
  range, so "past the end" means past the moving hard end. The energy measure is unchanged.
- **Goldens:** A's hips change wherever the leg is flexed or abducted. Rewrite them in the same commit.
- **`body_tune.HIP_WIDE` and `$SUMO_HIP_WIDE` are removed.** The envelope replaces them.
- **`ab_queue.SWITCHES`:** the new switch for the A/B, `$SUMO_HIP_ENVELOPE`, until it's baked in (2026-12-14: done).

## Checks before any training

1. **Where the stance leg leans on the stop.** Add flexion and abduction to `hip_sweep.py --stops`' rows.
   Then evaluate how far the envelope would open at each loaded stop hit. Crouch_walk's deep stance is the
   one to watch.
   - Most hits should open by under 0.05 rad.
   - If deep crouch steps open more, narrow g(f) or tie the opening to the leg being unloaded. The
     capsule-and-bone geometry doesn't know about load, though, so prefer narrowing the shape.
2. **Untrained sweep row** `envelope` on the five balance stages, against `base`.
   - Expect about even, not both100's 19 / 35.
   - The same for the stop's torque: the stance leg should still be held.
3. **The shiko on the puppet** with the envelope's IK clamp. The lifted leg should reach its 57° and 83°.
4. `snapshot_check.py`, `help_check.py`, `check_mirror.py --stage drills_advanced`, the quick tests.

## Check 1's result (2026-12-13)

`hip_sweep.py --stops` now logs each stop hit's hip flexion and abduction. `runs/probe/hip_sweep/envelope_check.txt`
has the full report, with the first shape of h(a) (0 at 0°, 1 at 60°).

- **Where the stance leg loads the external-rotation stop:**
  - flexion p10–p90 from about −20° to +47°, abduction about 0° to 33°;
  - walking and standing near extension (flexion p90 0–14°);
  - crouch_walk and harder_perturbed deeper (p90 about 46°).
- **With h starting at 0°**, crouch_walk and harder_perturbed would have opened by 0.05 rad or more under
  35% and 25% of their stop torque (p90 0.067 rad). That is a fifth of the A/B's 0.30, but it lands on the
  same loaded leg.
- **With h starting at 20° of abduction** (1 by 70°), the torque that sees an opening of 0.05 rad or more
  drops sharply. The shiko's leg (73° flexion, 83° abduction) still opens the full 0.30.

  | stage | p90 opening (rad) | max | torque share opened ≥ 0.05 |
  |---|---|---|---|
  | recover | 0.003 | 0.085 | 0.01 |
  | crouch_walk | 0.009 | 0.041 | 0.00 |
  | harder_perturbed | 0.006 | 0.135 | 0.03 |
  | walk_perturbed | 0.000 | 0.124 | 0.00 |
  | stand_perturbed | 0.000 | 0.005 | 0.00 |

  For comparison, the sweep's both25 row opened 0.075 rad everywhere and cost 18 / 24 seeds (p 0.44).
- **The 20° start is a fit to our policy's stance, not a measured human number.** It still agrees with the
  paper: the slack range shifts external with abduction and flexion together, and is near zero in extension.
- **Abduction's opening (g'(f)) would reach loaded stops** in harder_perturbed: 39% of its abduction-stop
  torque at about 75° of flexion. But abduction opened alone cost nothing in the sweep, so it's left as is.

## Checks 2–4 (2026-12-13, built)

- **Build notes.** The capsule zone is 0.40 rad, not 0.20: with a 25 N m peak, 0.8 N m/deg at 5 N m only fits
  a zone that wide (K1 6.32, K2 4.0 /rad). The capsule acts on the ends the envelope moves (rotation's two,
  abduction's upper), not on adduction's, which would have started pushing 6° into adduction.
- **Check 2, untrained sweep** (`hip_sweep.py --rows envelope`):

  | row | gained / lost | p |
  |---|---|---|
  | envelope | 27 / 26 | 1.00 |
  | both100 (the rolled-back A/B's hips) | 19 / 35 | 0.04 |

  Per stage: recover 0.47 vs 0.45, crouch_walk 0.44 vs 0.46, harder_perturbed 0.50 vs 0.45,
  walk_perturbed 0.48 vs 0.54, stand_perturbed 0.34 vs 0.38.
- **Check 3, the shiko on the puppet** (IK through the envelope's clamp): the lifted leg reaches 85° of
  abduction and 56° of external rotation. Unclamped it reaches 83° / 57°; with the old fixed range, 57° / 40°.
  The foot is 8 cm short at the top, as with the fully opened hips (`runs/choreo_lab_envelope/`).
- **Check 4:**
  - `snapshot_check.py` ok with the switch on;
  - `help_check.py` ok;
  - quick tests 88 passed;
  - `check_mirror.py --stage drills_advanced`'s observation ok. It now swaps the ratchet and the model's
    hip ends. Its one-step rollout drift is the same as without the switch, and was there before.
  - The goldens with the switch off are unchanged. The four step-level differences, in drills_advanced
    lift and strike, are there without these edits too: others' uncommitted work.

## Rollout

- **A/B through the queue**, cost phase plus probation, as hip_wide was. There's no phase 1, since no rung
  asks for a high foot yet.
- **The pain weight goes in as a second item** once the envelope holds. It's a cost the policy has to learn
  around, so it gets its own probation.
- **If the envelope itself loses,** ease it in with one factor s (0 → 1) scaling every opening in part 1,
  on a pacer. That's the schedule designed before, now with a single factor.

## Open questions

- **Are the shape's constants right?** The bump's peak at 70°, the 0.30 and 0.10, and abduction's 60°
  rise are judged from the paper's text, its figures' captions and the clinical ranges. Its figures (3–6)
  have the per-position numbers, but they were behind a captcha. Worth fitting to them if anyone can open
  the PDF.
- **Is 60 N m right for the hip rotators of a 160 kg sumo?** Ordinary adults measure 50–68 N m. If sumo are
  stronger, raising the peak (`body_tune.HUMAN.peak`) is the other human fact the stance leg would lean on.
