# sumo-sim

Physically simulated sumo wrestlers trained with reinforcement learning.

* **Physics:** MuJoCo. Each wrestler is a 15-body capsule/sphere/box humanoid with 28 hinge joints.
* **Learning:** Stable-Baselines3 PPO. Runs headless across many processes, with checkpoints and tensorboard logs.
* **Viewing:** a small Godot 4.3 project (`godot_viewer/`) replays recorded episodes. MuJoCo's own viewer works for live debugging.

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install torch --index-url https://download.pytorch.org/whl/cpu   # or CUDA build on the 2070 box
.venv/bin/pip install -r requirements.txt
```

## Everyday commands

```bash
# train a stage (headless, 10 worker processes)
.venv/bin/python scripts/train.py --stage stand --steps 30e6

# continue with the next stage, starting from the previous one's policy
.venv/bin/python scripts/train.py --stage shikiri_rise --init runs/stand/best.zip

# opponent stages
.venv/bin/python scripts/train.py --stage static_opponent --init runs/goto_gaze/best.zip \
    --opponent runs/stand_perturbed/best.zip
.venv/bin/python scripts/train.py --stage sumo --init runs/static_opponent/best.zip --self-play

# progress
.venv/bin/tensorboard --logdir runs

# evaluate / record a replay for Godot / watch live in MuJoCo
.venv/bin/python scripts/watch.py --model runs/stand/best.zip --stage stand --episodes 5
.venv/bin/python scripts/watch.py --model runs/stand/best.zip --stage stand --replay replays/stand.json
.venv/bin/python scripts/watch.py --model runs/stand/best.zip --stage stand --viewer

# open the newest replay in Godot (or open godot_viewer/ in the editor and press F5)
gd-godot-engine-snapcraft --path godot_viewer
gd-godot-engine-snapcraft --path godot_viewer -- --replay=$PWD/replays/stand.json

# print the strength-vs-angle tables
.venv/bin/python scripts/strength_table.py
```

Each run writes `runs/<name>/{latest,best}.zip`, each with a matching `_vecnormalize.pkl`. A model must always be loaded with its pkl. `checkpoints/` holds periodic snapshots, and `pool/` holds self-play opponents.

## Layout

| file | what |
|---|---|
| `sumo/config.py` | Body size/mass, the **strength table** (peak torques, best angles, speeds), and stamina and grip constants. Most tuning happens here. |
| `sumo/body.py` | Generates the MJCF for the wrestler(s), the dohyo, and the optional box. |
| `sumo/muscles.py` | Torque limits by angle (leverage) and by speed (Hill force-velocity), activation lag, and two-tier stamina. |
| `sumo/wrestler.py` | Decodes actions, runs IK + joint PD, and handles grip. |
| `sumo/env.py` | The Gymnasium env: observations, contacts, and win/loss events. |
| `sumo/stages.py` | The curriculum: per-stage reset, command, reward, perturbations, and opponent. |
| `sumo/opponent.py` | Loads a frozen policy to drive wrestler B. |
| `sumo/replay.py` | Exports replay JSON for Godot (converts z-up to y-up). |
| `scripts/` | `train.py`, `watch.py`, `strength_table.py` |
| `godot_viewer/` | Replay viewer. Space pauses, arrows step, +/- change speed, O loads the next file, mouse orbits. |

## How a wrestler is controlled

**Action (32 floats in [-1, 1])**. All positions are in the wrestler's *heading frame*: the origin is at the waist root, the frame is gravity-aligned, and it is rotated by the pelvis yaw.

| slice | meaning |
|---|---|
| 0-14 | Position targets for the left hand, right hand, left foot, right foot, and head. Each sits in a box centred on the neutral stance, so action 0 means "stand neutral". The y axis is mirrored so that + means outward on both sides. |
| 15-19 | Effort per effector. This scales joint stiffness. |
| 20-21 | Grip for each hand, from 0 (open) to 1 (max force). |
| 22 | Torso twist |
| 23-24 | Gaze yaw and pitch |
| 25-30 | Foot yaw/pitch/roll for each foot, relative to the heading frame. "Flat on the floor" is 0. |
| 31 | Pelvis pitch (forward lean) |

Targets are slew-limited (hands 4 m/s, feet 2.5 m/s, head 1.5 m/s), so a sudden change in the action can't teleport a limb.

**Low-level pipeline**:
1. Once per 50 Hz control step, damped-least-squares IK solves joint angles that put each effector at its target. It also aligns the head and feet with their commanded orientations. The IK assumes the pelvis is at its *commanded* tilt, so when the feet are planted, the legs hold the pelvis at that tilt.
2. On every 200 Hz physics step, a joint PD loop pulls toward those angles, with stiffness scaled by effort, plus gravity feed-forward. The muscle model then clips the result.

I first tried pure Jacobian-transpose "virtual springs". They can't support body weight near straight knees, because the Jacobian becomes singular there.

**Muscle model** (`muscles.py`): each joint has two antagonist groups. The torque a group can produce is:

```
peak × strength_scale × f_length(angle) × f_velocity(speed) × joint_stamina × body_stamina
```

* `f_length` is a Gaussian around the angle where the group is strongest, floored at 25%. It produces the leverage effect you asked for. The elbow flexors manage about 59 N·m with the arm straight vs 112 N·m at 90°. Knee extensors manage about 190 N·m near straight vs 390 N·m at about 60° of bend. Run `strength_table.py` to see every joint.
* `f_velocity` is a Hill curve: a group is weaker while it shortens fast and up to 1.5× stronger while it is being stretched (eccentric).
* Activation lag of about 30 ms, so force can't appear instantly.
* Peak torques are literature values for a 75 kg adult, scaled by `strength_scale` (1.5 for the default 130 kg, 1.80 m rikishi).

**Stamina** (constants in `StaminaConfig`):
* **Joint stamina** is tracked per muscle group (56 values). It drains with `effort²` (holding hard) plus `effort × shortening speed` (bursty work), and refills in about 3 s when that group relaxes. At 0, the group keeps 35% of its strength.
* **Body stamina** is a single bar. It drains when average whole-body effort is above a resting level and refills very slowly (about 4 minutes from empty). It scales every joint's limit down to 40% as it empties.
* Grip has its own fast stamina per hand.

**Grip**: when grip > 0.3 and a hand is touching something grippable (the other wrestler or the box), the hand latches on with a force-limited spring. The limit is grip × 700 N, scaled by strength and stamina. If the hand is pulled harder than that, the anchor slides. If it is stretched more than 12 cm, the grip breaks and the hand can't re-grip for 0.3 s.

**Observation (269 floats, the same layout in every stage)**. Absent things are zero-filled with a "present" flag, so a policy can be carried from stage to stage.
* **Self:** pelvis height, tilt and velocity; joint angles and velocities; each effector's position, velocity and *target − actual*; centre of mass position and velocity; foot contacts and support centre; chest and face directions; body/joint/grip stamina; grip state; previous action; ring centre and distance to the edge.
* **Opponent:** waist position and velocity, facing, tilt, hand/foot/head positions, centre of mass, distance to the edge, whether they grip you, and their visible fatigue.
* **Box:** position, velocity, orientation, spin, and distance to the edge.
* **Command (16):** velocity, goal position, facing, gaze point, box mode, and a fight flag. Plus the fraction of time remaining.

Joint angles and velocities are included alongside the target-based quantities because they make learning much easier. They're one block in `env.observe` if you want to try without them.

## Curriculum (`sumo/stages.py`)

| # | stage | start | goal |
|---|---|---|---|
| 1 | `stand` | upright | Stay up for 30 s with only the soles touching. |
| 2 | `shikiri_rise` | shikiri crouch, fists down | Rise and hold. Fists may touch for the first 2 s. |
| 3 | `stand_perturbed` | low crouch | Stand and survive random short shoves and long pushes on random bodies. |
| 4 | `walk_forward` | upright | Track a forward speed with the chest facing forward. |
| 5 | `walk_backward` | | Same, backward. |
| 6 | `strafe` | | Same, sideways (random direction). |
| 7 | `goto_facing` | | Reach a goal point with the chest facing a given direction. |
| 8 | `goto_gaze` | | Reach a goal point while looking at a 3-D point. |
| 9 | `box_push_over` | 90 kg box in front | Topple it onto its back. |
| 10 | `box_pull_over` | | Topple it onto its face. Needs grip. |
| 11 | `box_mixed` | | Commanded per episode: push over, pull over, or push out of the ring. |
| 12 | `static_opponent` | facing a frozen stage-3 policy | Make it lose (non-sole touch or ring-out). Small penalty for not facing them. |
| 13 | `sumo` | both in shikiri | Self-play against a pool of past snapshots. |

You listed "push the box onto its back" twice, so it's a single stage here.

Losing, in every stage: any non-sole body part touches the floor. From the box stages on, touching the floor outside the 4.55 m ring also loses.

## Results so far

**Stage 1 (`stand`) is trained.** The run used 12 workers for about 15 minutes, 2M steps.

| steps | mean episode length (of 1500) |
|---|---|
| 250k | 114 |
| 1M | 911 |
| 2M | 1467 |

The deterministic policy stands for the full 30 s in 6/6 evaluation episodes. The policy is in `runs/stand/best.zip`, and a replay is in `replays/stand.json`. The next step is `--stage shikiri_rise --init runs/stand/best.zip`.

## Performance and scaling

* **Current speed.** About 1,100 env steps/s per process for one wrestler and about 580 for two. With 10 workers on the laptop that's about 2,000 steps/s including PPO updates. Python is the bottleneck, not MuJoCo.
* **Speeding up on the same CPU.** Move `Wrestler.plan`/`compute_torque` and the muscle model to numba or C. Their math is plain vector algebra.
* **The GPU path (2070).** Port the env to MJX/JAX, with the IK done as a few batched Jacobian iterations. That allows thousands of parallel envs, but it's a separate port.

## Known limitations / next steps

* Action 0 holds the neutral stance, but it's an unstable "statue": with no balance feedback it tips over after a few seconds. Balancing is the policy's job.
* The box and opponent stages are implemented but have not been trained yet. Their reward weights are first guesses.
* Self-play uses a snapshot pool sampled with a bias toward recent snapshots. There's no Elo tracking yet.
* The ankle dorsiflexion limit is 0.5 rad, which is realistic. Deep crouches therefore need a forward trunk lean, or the wrestler tips backward.
