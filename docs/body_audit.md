# The body against the human form (audit, 2026-12-15)

`scripts\body_audit.py` measures a body standing straight (joints at 0, arms in their rest pose) and writes
`runs\body_audit\<name>.json`; run it under the switches of the body you want measured. **c** is the candidate
new body (`SUMO_DENSITY_GIRTH=1 SUMO_LONG_ARMS=1 SUMO_GIRDLE=1 SUMO_SHOULDER_DROP=1`, the solved rest arm), **t** is
today's (every switch off). H is the height measured off the model (sole to the top of the head); lengths are
shares of H unless they're in m. The bodies are `human75` (1.78 m, 75 kg, an average man, which should land on the
textbook shares), the grid's lightest (168/97), median (184/160), Akebono (204/230) and Konishiki (184/285), and the
median with each body-shape trait.

References: Drillis & Contini 1966 and Winter's *Biomechanics* segment shares; de Leva 1996 male mass shares; AAOS
ranges of motion. Values marked ~ are from memory to within a few percent, not checked against a source table.
Where sumo differs from the average man (fat on the trunk, matawari hips), the sumo value is what we aim for.

## Height, volume, mass

| | human75 | lightest | median | Akebono | Konishiki |
|---|---|---|---|---|---|
| H measured (stated) | 1.770 (1.78) | 1.671 (1.68) | 1.830 (1.84) | 2.029 (2.04) | 1.830 (1.84) |
| volume L, c / t | 81 / 129 | 100 / 108 | 166 / 206 | 242 / 410 | 294 / 398 |
| density kg/L, c / t | 0.93 / 0.58 | 0.97 / 0.90 | 0.96 / 0.78 | 0.95 / 0.56 | 0.97 / 0.72 |

Human whole-body density is ~1.02-1.06 kg/L; a sumo wrestler at ~25% fat is ~1.03. The candidate builds each part
at `RHO` 1.0, but its union still comes out 3-7% bulkier than that. Today's body sits at 0.56-0.90.
Every body stands ~1 cm under its stated height. That's the head sphere's top against the crown, which is fine.

## Joint heights (share of H)

| | human ~ | c (all five bodies) | t |
|---|---|---|---|
| ankle | 0.039 | 0.045 | 0.045 |
| knee | 0.285 | 0.279 | 0.279 |
| hip joint | ~0.50-0.52 (trochanter 0.530) | 0.520 | 0.520 |
| CoM | 0.55-0.57 | 0.545-0.559 | 0.550 |
| wrist, hanging | 0.485 | 0.494-0.527 | 0.559 |
| elbow, hanging | 0.630 | 0.624-0.659 | 0.674 |
| shoulder joint | ~0.80-0.81 (acromion 0.818) | 0.810 | 0.838 |
| chin | 0.870 | 0.877 | 0.877 |

The drop and the longer arms bring the shoulder, elbow and wrist onto the human values. In the heaviest bodies the
elbow and wrist ride up a little because the arm hangs out round the belly.

## Segments, breadths, spans

| (share of H) | human ~ | c | t |
|---|---|---|---|
| upper arm (shoulder-elbow) | 0.186 | 0.189 | 0.168 |
| forearm (elbow-wrist) | 0.146 | 0.139 | 0.123 |
| wrist to grip centre | ~0.05 | 0.044 | 0.039 |
| thigh (hip-knee) | 0.245 | 0.240 | 0.240 |
| shank (knee-ankle) | 0.246 | 0.235 | 0.235 |
| foot length | 0.152 | 0.145 | 0.145 |
| foot width | 0.055 | 0.068-0.077 | same |
| shoulder joints apart | ~0.20 (biacromial 0.259) | 0.19 / 0.23 / 0.24 / 0.24 / 0.29 | 0.30-0.44 |
| hip joints apart | **~0.10** | 0.14 / 0.15 / 0.16 / 0.16 / 0.20 | 0.14-0.19 |
| arm span, fingertips | 1.00-1.05 | ~1.06-1.15 (fist span 1.00-1.10) | ~1.08-1.22 |
| side split (both hips at their 92° end) | full matawari ~1.2 | 1.18-1.24 | same |

Hands are a sphere, so the fingertip span is estimated as the fist span plus ~0.05 H. The heavy bodies' wide
shoulders still add to their span, but much less than today's.

## Girths (m, the trunk taped without the arms; limbs are the capsule's circumference)

| | human75 (an average man ~) | median c / t | Konishiki c / t |
|---|---|---|---|
| chest | 0.98 (1.00) | 1.35 / 1.61 | 1.82 / 2.15 |
| waist (navel) | 0.98 (0.90) | 1.46 / 1.63 | 2.01 / 2.38 |
| hips | 1.06 (1.00) | 1.41 / 1.55 | 1.80 / 2.16 |
| upper arm | 0.27 (0.32) | 0.43 / 0.48 | 0.59 / 0.60 |
| forearm | 0.23 (0.28) | 0.29 / 0.36 | 0.36 / 0.42 |
| thigh | 0.52 (0.55) | 0.73 / 0.73 | 0.94 / 0.98 |
| calf | 0.31 (0.38) | 0.37 / 0.44 | 0.43 / 0.52 |

A capsule has the same girth all along, so it reads under a limb's widest point (a real calf or forearm tapers from
a bulge). The candidate's calves and forearms come out ~15-20% under a real one's widest girth.

## Mass layout

Candidate human75 against de Leva: head 6.8% (6.9), trunk 44.5 (43.5), upper arm 2.7 (2.7), forearm with hand 2.2
(2.2), thigh 13.9 (14.2), shank 4.3 (4.3), foot 1.3 (1.4). They match. On heavy bodies the extra mass goes 52 / 33 / 15 (forearms raised 2026-12-15; this table is from before)
to trunk / legs / arms, and the head, feet and hands keep their size: a 5.8 kg head on the median (today's: 10.9),
5.8 kg on Konishiki (19.5). Today's body scaled every part with the mass.

## Ranges of motion (degrees)

| joint | model | human norm ~ | note |
|---|---|---|---|
| lumbar + thoracic flexion / extension | 80 / 46 | 80 / 30-40 | ok |
| lumbar + thoracic side bend | 40 | 30-35 | ok |
| lumbar twist | ±29 | ±30-45 (spine total) | ok |
| neck flex / ext | 52 / **46** | 45-50 / **70-85** | short on extension |
| neck side / twist | **34** / 69 | **45** / 70-80 | side bend short |
| shoulder flex / ext | 172 / 57 | 180 / 50-60 | the girdle adds the rest |
| shoulder abd / add | 160 / 17 | 180 / 30 | ok with the girdle |
| shoulder rotation | ±69 | int 70 / **ext 90** | external short |
| elbow | 0-149 | 0-145 (+5 hyperext) | ok |
| hip flex / ext | 126 / 29 | 120 / 20-30 | ok |
| hip abd / add | 92 (moving envelope) / 29 | 45 untrained, ~90 sumo / 30 | matawari, deliberate |
| hip rotation | -57 .. 46 (envelope) | 40-45 each way | ok |
| knee | 0-149 | 0-140 | ok |
| ankle dorsi / plantar | 40 / 46 | 20 (sumo squat ~35-40) / 50 | ok for a deep squat |
| ankle inv / ev | ±23 | 35 / 15-20 | ok |

There is no wrist or toes. The neck and head nod are one joint.

## Traits

| median + | H measured | what changes | against the human |
|---|---|---|---|
| Leggy (leg 1.06) | **1.882 (+4.2 cm over stated)** | leg 0.533 H, CoM 0.562 | Changes the height, not the proportion. The card's height is then wrong. |
| Low Centre (1.25) | 1.830 | pelvis + thigh mass +12%, CoM -1 cm | fine |
| Low Centre, stumpy (+ leg 0.9) | **1.743 (-9.7 cm)** | leg 0.496 H | The same height problem, the other way. |
| Long Reach (arm 1.08) | 1.830 | grip span 1.05, fingertips ~1.16 H | Stacks on ARM_K 1.13. A 1.16 ape index is very rare (~1.05-1.10 is a long-armed athlete). |
| Supple (1.2) | 1.830 | spine, neck, hips x1.2 | **Hip abduction to 110° each (a 220° split)**, past any human. The spine and neck stay plausible. |

## What could be tweaked

1. **Leggy and stumpy Low Centre change the height.** `pelvis_height` adds 0.85k·(leg−1), so a leggy wrestler
   stands ~4 cm over their stated height and a stumpy one ~10 cm under. To make it a proportion: shrink the trunk,
   neck and head by the same amount (or scale k so H holds). Small for Leggy, real for the stumpy dependent.
2. **Supple's hip abduction.** Cap its hip_abd stretch at the envelope's matawari end (~92°). Leave the spine and
   neck at x1.2.
3. **Long Reach on long arms.** Now that the base arm is human (ARM_K), +0.08 lands at a ~1.16 ape index. +0.04-0.05
   would keep it in the long-armed athletes' range.
4. **Hip joints are wide:** 0.14-0.20 H apart against ~0.10 H in a human. Fat doesn't move the hip joints, though
   it does keep heavy thighs apart. This is a wide stance base the policy has always stood on. Changing it would be
   felt in every balance stage, so it's a known departure unless we decide otherwise.
5. **Density ~3-7% low.** The union holds more volume than `RHO` 1.0 asks. Raising `RHO` to ~1.03 (sumo) would bring
   it to the human value and shrink the girths ~3%. Cosmetic for physics, since masses are unchanged.
6. **Neck extension (46° vs 70-85°) and side bend (34° vs 45°).** In a deep crouch with the trunk forward
   (shikiri, the clinch), seeing the opponent needs extension.
7. **Shoulder external rotation** ±69° against 90°. Minor.
8. **Shank ~5% short and foot ~5% short;** the ankle sits a little high to make up. Minor.
9. **Capsule limbs** read thin at the calf and forearm against a real limb's bulge. That's the shape; it only matters
   for the look and for contact at those spots.

## Decided (2026-12-15)

1. Built: `$SUMO_KEEP_HEIGHT` (`body.length_scale`). With a leg trait, every length but the legs' shrinks (or grows)
   by `MODEL_HEIGHT / (MODEL_HEIGHT + 0.85 (leg - 1))`, so the measured height holds: median + Leggy is 1.830 m
   (1.882 before), stumpy Low Centre 1.830 (1.743). Leggy's legs are then 0.56 H against 0.55, a proportion rather
   than a height. The whole rest of the body scales, not the trunk alone: one scale, so every k-based place
   (IK targets, tables, the girth solve) stays consistent.
2. Supple's 110° hip abduction stays: acrobats reach it, and it isn't expected to give much advantage.
3. Long Reach stays at +0.08. The fingertip spans above add a textbook hand to the model's wrists, and the textbook
   shares make 1.07 H the same way, so they read ~0.05 high. Calibrated to the average man at 1.00, the candidate is
   about 1.05 on the median (the sumo shoulders) and 1.11 with Long Reach, which is Jon Jones (2.15 m reach at
   1.93 m). Michael Phelps is 1.04; Sonny Liston, 1.15, is the extreme. Konishiki + Long Reach is ~1.16.
4. Density at 1.0, as is. 5. Hip spacing, as is.
5b. (2026-12-15, after the tapered-limb looks) Built: `$SUMO_HIP_NARROW`. The wide hips hid the belt behind heavy
   thighs; a longer belt looked disproportionate. Hip joints at 0.10 H apart, the feet kept at the old spacing by the
   neutral hip abduction (3-6°), own thigh-thigh contact off (a 1 cm gap between the thigh tops would need knees wider
   than the hips, 77 cm on the median, and still touch near the knee). Look checked only (runs/body_grid/taper/stance_*.png).
6. Built: `$SUMO_NECK_EXT` (`body_tune.HUMAN.ranges`, wrestler A only): neck_flex -1.40 .. 0.90 rad (80° extension).
7. Forearms, and the thighs and shins with them: built, `$SUMO_CONE_LIMBS` (see "Tapered limbs" below). The mass
   split stays open.

## Tapered limbs

(2026-12-15) `$SUMO_CONE_LIMBS` (`sumo/limb_shape.py`, off; "1" wrestler A, "both" B too) makes thighs, shins and
forearms straight round cones (convex meshes in MuJoCo, a `<numeric>` per geom holding the cone, read by the reach
observation, grips' skin, the bruise ray, `geom_low`, glyph and the replay export, which sends a capsule of the mean
radius plus a lathe "profile" the viewer draws). Radii: forearm elbow = upper arm, wrist from ANSUR II; shin knee =
ANSUR calf, ankle = ANSUR ankle; thigh knee = shin knee, hip end 1.21 x ANSUR thigh capped 1 cm inside the belt's side.
Chosen by look over a tapered-look-only variant and a thigh sized by ANSUR alone (runs/body_grid/taper/,
runs/body_grid/cones/front.png). Masses: shins and forearms weigh their cone at 1.0 kg/L, the trunk
(pelvis, abdomen, chest) taking up the difference; thighs keep the girth model's mass, since 45-64% of a thigh cone lies
inside the pelvis and belly colliders. Per side, shin 3.4 -> 3.7 kg (lightest), 4.7 -> 5.8 (median), 6.6 -> 9.6
(Konishiki); forearm 1.8 -> 1.65, 3.2 -> 2.9, 6.4 -> 5.7; trunk -0.4, -1.6, -4.6 kg. The leg's swing inertia about the
hip rises 5% (lightest), 11% (median), 20% (Konishiki). The gait's thigh gap uses the capsule radius
it replaced, so foot spacing is unchanged.

| body (candidate switches) | thigh girth hip -> knee | shin knee -> ankle | forearm elbow -> wrist |
|---|---|---|---|
| lightest 168 cm 97 kg | 82 -> 42 cm | 42 -> 24 | 34 -> 18 |
| median 184 cm 160 kg | 103 -> 50 | 50 -> 27 | 43 -> 20 |
| Akebono 204 cm 230 kg | 119 -> 57 | 57 -> 30 | 50 -> 22 |
| Konishiki 184 cm 285 kg | 137 -> 64 | 64 -> 32 | 59 -> 23 |

Checks: the 24 x 6 mesh lies within 2.7 mm of the analytic cone (mean 1.0); env step +5% (5.3 -> 5.6 ms);
check_mirror and snapshot_check pass. Not A/B'd.
