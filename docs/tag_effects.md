# Tag effects: independent / dependent

Each tag (`data/tags/<id>.json`) has two effects:

- **Independent**: what the tag *means*. Set by hand. The Tag Tinkerer
  (`sumo/tinkerer.py`) never touches it.
- **Dependent**: a related secondary effect on a *different* stat. The Tinkerer moves its
  value within its `range` (either sign) to bring the tag towards balance. It must not be
  the independent stat turned back down, or the Tinkerer could undo what the tag means.

Values are fractions: +0.15 is +15%. Every effect is phrased so a positive value helps
the owner. The ranges below are first guesses; a dependent pinned at an end of its range
is reported as a WALL in `runs/ladder.log`.

## Size tags and handedness

| Tag | Independent | Dependent (start, range) | Notes |
|---|---|---|---|
| height_* (5) | the body's height | strength, all joints (0, −0.5..+1) | The size *is* the trait. height_medium is the Tinkerer's baseline and isn't tuned. |
| weight_* (5) | the body's mass and build | stamina_capacity (0, −0.5..+1) | Heavy means a bigger body to feed. weight_medium is the baseline. |
| handedness | dominant shoulder + elbow +5% | off arm (−0.05, −0.2..+0.05) | Every right- or left-handed wrestler has it. Computed from `handedness` in `Modifiers.joint_strength`, so the mirror stays exact. |

## Special tags

| Tag | Independent | Dependent (start, range) | Reads as | Notes |
|---|---|---|---|---|
| Barrel Core | strength_core +15% | suppleness (0, ±0.3) | strong but stiff trunk | Mirror pair with Supple. |
| Supple | suppleness +20% | strength_core (0, ±0.3) | loose, not stiff | Mirror pair with Barrel Core. |
| Buff Arms | strength_arms +15% | strength_legs (0, ±0.3) | skipped leg day | Mirror pair with Buff Legs. |
| Buff Legs | strength_legs +12% | strength_arms (0, ±0.3) | all legs | Mirror pair with Buff Arms. |
| Iron Grip | grip_strength +20% | foot_friction (0, ±0.4) | focused on fingers, not toes | Its dependent is Calloused Feet's independent (one way). |
| Calloused Hands | hand_friction +50% | pain_tolerance (0, ±0.5) | rough palms, but cracked and aching | Stamina lost to every blow / pain_tolerance; stacks with the toughnesses. |
| Sweaty | grip_resist +25% | hand_friction (0, ±0.4) | slippery to hold, and slippery hands | |
| Calloused Feet | foot_friction +25% | foot_feel (0, −0.6..0) | thick soles, less feel | Sensory (below). |
| Deep Lungs | recovery +30% | start_stamina (0, −0.4..0) | slow to get going, never runs out | Start stamina can't go above full, so one-sided. |
| Intimidating Glare | opponent_start_stamina +12% | start_stamina (0, −0.4..0) | spends himself on the stare-down | May net out to a plain stamina difference between the two. |
| Explosive | muscle_speed +12% | stamina_capacity (0, ±0.4) | burns hot | |
| Twitchy | twitch +40% (activation speed, vmax × √) | joint_endurance (−0.155, ±0.5) | quick, but tires quickly | Was one dial; the start value is the joint fatigue it used to bring (1.4^0.5). Overlaps Explosive on purpose. |
| Diesel | diesel +10% (strength from 4 s on) | tachiai_strength (−0.133, −0.4..+0.2) | slow to warm up | Was one dial; the start value is its old tachiai strength (1.1^−1.5). |
| Thick Skull | head_toughness +50% | twitch (0, ±0.3) | slow on the uptake | |
| Thick Hide | body_toughness +40% | touch_feel (0, −0.6..0) | doesn't feel much at all | Numbness. Sensory (below). |
| Long Reach | arm_length +8% | strength_arms (0, ±0.3) | lanky | The physics already lengthens the lever; the dependent tunes how much more that costs. |
| Leggy | leg_length +6% | strength_legs (0, ±0.3) | lanky | |
| Low Centre | low_centre +25% | leg_length (0, ±0.1) | stumpy | Visible on the body. Pulls against Leggy if both are rolled. |

## Sensory dependents (`foot_feel`, `touch_feel`)

A feel f below 1 adds Gaussian noise to inputs, std = scale × (1/f − 1)
(`athlete.FEEL_NOISE`: foot loads 0.3 and centres of pressure 0.05 m for foot_feel;
the six force-felt inputs of the touch block 0.3 for touch_feel). At 1 or above nothing
is drawn.

- **They only cut one way.** No wrestler has baseline noise, so these dependents can only
  hurt and their ranges stop at 0. A WALL at 0 means the independent effect is too weak.
- **The policy sees the level.** Like every Modifier, the feel values are in the
  observation (env.LATE_OBS), so a numb wrestler can learn to trust touch less.
- **Mirror:** the noise is part of the observation the mirror loss mirrors, so training
  is unaffected. `check_mirror.py`'s bodies have full feel, so nothing is drawn there.

## New Modifiers fields

`start_stamina`, `pain_tolerance`, `foot_feel`, `touch_feel`, `joint_endurance`,
`tachiai_strength`, `dominant_arm`, `off_arm` (`athlete.LATE_FIELDS`): one observation
block, last of the actor's inputs. Older policies load with zero weights on it.

## Open questions

1. **Mirror pairs** (Barrel/Supple, Buff Arms/Legs): a wrestler rolled with both halves
   partly cancels out. Ban the combination or accept it (accepted for now).
2. **Intimidating Glare** may net out to a plain stamina difference.
3. **Leggy and Low Centre** pull against each other through leg_length.
