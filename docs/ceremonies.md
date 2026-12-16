# Ceremonies: plan (the pose follower's stage is built, not yet trained)

Pre- and post-bout rituals, for filming. They have nothing to do with winning a
bout. They could be canned animations, but the point of the project is watching
a policy learn them, so they get trained like everything else: a **choreographer**
picks short sequences of poses and timings, and one **pose-following policy**, branched
off the ladder, follows them, dealing with locomotion and balance itself.

## What is seamless and what is a fade

A bout's film runs in three pieces, each one replay:

| piece | from | to | seam into the next |
|---|---|---|---|
| pre-bout | the wrestlers stepping onto the clay | both in shikiri on their marks | **seamless**: the fight policy takes the bodies over (`continuation.Bout.hand_over`) |
| bout | the shikiri | the decision | **seamless**: the play-on (below) |
| post-bout | the decision | the loser sitting, the winner standing | **fade out** |
| prize | (fade in) the winner squatting before the gyoji | taking the envelopes, bowing | its own replay / scene |

Getting up from the floor and climbing back onto the dohyo are research problems
of their own, so the film doesn't show them: it fades out once the bodies have
come to rest and fades in on the winner already in place for the kenshō. The prize
replay starts from a reset, not a continuation.

## The list

| ritual | when | what it takes | how hard |
|---|---|---|---|
| stand neutral | any | what `stand` already does | easy |
| stand, arms behind back | pre | a posture with the arms moved (`announcer_poses.gd` has `hands_behind`) | easy |
| bow | pre, prize | the centre of mass goes forward, so the pelvis has to go back (`announcer_poses.gd` has `bow`) | easy |
| smack the mawashi | pre | arms only, standing; the hit is an impact event, so it can get sound/fx | easy |
| clap | pre | hands together in front, standing or squatting | easy |
| tegatana o kiru | prize | three hand chops (left, right, centre), squatting | easy-moderate |
| take the prize money | prize | a reach plus a grip on a small prop (the envelopes on the gyoji's gunbai) | easy |
| chiri-chozu | pre | squat, rub the hands, open the arms palms up | easy-moderate |
| salt throw | pre | crouch to the bucket, hand to the salt, stand, turn, swing; the grip going 1 -> 0 is the release that starts the viewer's salt | easy-moderate |
| stretch | pre | a lunge or side bend held | easy-moderate |
| stand -> shikiri | pre (last) | the reverse of `shikiri_rise`, ending on `stages.shikiri_for`'s pose | moderate |
| **shiko** | pre | one leg raised high to the side and held, then stamped down, by bodies of up to 285 kg. No rung so far has had a foot off the clay except through the gait | **hard** |
| ride out a fall, to sitting | post | see "Post-bout" | moderate-hard |

## The policy: one pose follower

### The action already is a pose

The 36 actions are targets for the hands, feet and head in the heading frame
(`wrestler.TARGET_POS` / `TARGET_NEG`), pelvis pitch, gaze, grip, effort and hip
height. So a choreographer's pose is a point in the space the policy outputs, and
following a pose is close to "copy the command into the action", the policy adding
whatever balance needs. A hand-written reward for "a nice bow" tends to give a
strange-looking bow; a pose target doesn't.

### Command (a new block)

In at the rung that first fills it (`strategies.md` "When the inputs go in"; layout,
`observe` and mirror map per CLAUDE.md "What the policy sees of the opponent"):

- the clip's targets **now** and **~0.3-0.5 s ahead** (so "slowly raise" and "stamp
  down fast" are in the command, with no ritual id or phase);
- a **care mask** per target: which ones the clip sets. This is what leaves balance to
  the policy: in shiko the clip sets the lifted foot and the hands and leaves the
  pelvis, the standing foot and the head free; the policy has to find where they go.

Walking is the existing command (`C_GOAL` / `C_FACE`, `goto_facing`'s). The gait owns
the feet while walking, so the choreographer never asks for a clip on the feet and a
walk at once: while walking only the arms may follow a clip (a hand target on the way
over); during a clip the walk command is zero.

So one policy does every ritual, chaining is two clips joined with a blend, and a new
ritual is a new clip, not a new observation layout.

**Built (2026-12-12)** (`sumo/choreo.py`, env `POSE_OBS`, layout `v17_pose`): the pose is
written in the action's own units, the 27 `choreo.POSE_DIMS` (hand / foot / head targets,
the feet's turn, twist, gaze, pelvis pitch, grips), so it scales to every body as the action
does and copying it into the action is an identity. The care mask has 8 groups
(`choreo.GROUPS`: hand l / r, foot l / r, head with gaze, trunk (twist, pelvis pitch), grip
l / r). Both are shown now and 0.25 and 0.5 s ahead (`LOOKAHEAD`): 105 inputs. Hip height
goes through the height block and where to stand / face through `C_GOAL` / `C_FACE`, the
inputs crouch_walk and goto_facing taught. A `choreo.Sequence` is keyframes (a pose on some
groups, the time it is reached, how long the move into it takes, smoothstep; optional height,
goal and facing relative to the start); `Sequence.mirrored()` for the mirror check.

The layout is **not yet today's**: `OBS_LAYOUT` stays `v16_self_segs` unless
`$SUMO_OBS_LAYOUT=v17_pose`, so the live ladder (which re-reads the code every chunk) is
untouched until the switch lands between A/B verdicts. Training the branch doesn't need the
switch (`choreo.ps1` sets the variable); running it inside a bout does. At the switch: the default becomes
v17, the env var goes, the goldens are rewritten (every observation gains the zero block),
and the live line's next chunk widens with zero weights on the new inputs (behaviour
unchanged; `check_layouts.py` round-trips every layout into it).

### Training data: random sequences as well as authored clips

About half the episodes are **random reachable pose sequences** (random targets within
reach, random timings and masks, scaled per body), the other half the **authored clips**
perturbed (timing, amplitude, where in the ring). The random half makes it a general
pose follower rather than one that memorised eight clips; the authored clips are the
gate. New rituals then mostly work without retraining.

### Reward and losing

How closely each masked target is tracked (an exp kernel on the error, per effector),
plus the usual balance terms. Losing as usual (any non-sole touch), except where a clip
puts the hands down (the end of stand -> shikiri, the salt bucket).

Built (`stages.Choreo`): `alive` 0.2; tracking 1.0 x the mean over masked hands / feet / head
of exp(-(err / 0.1 m)^2) and exp(-(err / 0.3 m)^2), half each, err from the effector to where
the pose's target decodes (heading frame, as `Wrestler.set_action` decodes it, the gait's
offsets included); grips 0.2; hip height 0.3 (crouch_walk's sigma); standing near the start
spot facing the asked way 0.2; balance and head over the feet 0.1 each; the shared posture
costs. Twist, gaze, pelvis pitch and the feet's turn are not paid yet: imitation carries them.
Success: stayed up, and the mean tracking over steps with something masked is at least 0.6.
The wide kernel is there because the base policy, helped, holds its hands 0.1-0.3 m off the
targets (its arm effort low, the hands sagging): the narrow kernel alone paid ~0 there.

### Warm start by imitation

Through the hand-hold rather than a separate cloning pass: `hand_hold_prior` is the pose
itself on its masked dims, blended in at the hand-hold dial (full at difficulty 0, gone by
0.5) and declared "imitate" (`help_check.py` passes), so helped steps leave the pose as the
imitation target and the label ghosts show it. PPO then only learns what can't be copied:
staying up through the movement, effort, where the free parts go.

### Per body

Clips are in the action's units, so in the heading frame and scaled per body as the
action is (`TARGET_POS` / `TARGET_NEG` x the body's height and limbs). Shiko's lift is a
dial, `lift` (0.05 -> 1 of `choreo.SHIKO_Z`, the step out growing as its square root), so
difficulty 0 is lifting a foot a centimetre or two. **No shiko lab** (decided 2026-12-12):
the care mask leaves the pelvis and standing leg to the policy, so there is no per-body pose
to solve, and the hard part, a heavy body stamping from height, is dynamic, which a static
solve doesn't cover. If one body stalls at a lift the others climb past, a static check
(the shikiri lab's solve) answers "can't" versus "hasn't learned yet" then.

## Where it trains: a branch, not the ladder

A **branch run** rehearsing `goto_facing`, `recover` and `crouch_walk` so the walk, the
catch footstep and the crouch stay. It's a separate policy: the fight line never sees it,
so no interference and no capacity shared with it.

Its base is the multi-expert student **xF** (`runs/distil_v1/students/xF/latest.zip`), not
the `passed_goto_opponent` milestone: that one is from 2026-11-19, before the body was made
human (`body_tune.HUMAN`), and on the old MLP. xF is the current architecture (fresh
net, which can still learn new inputs: docs/capacity.md), on the human body, distilled from
the policy that had passed every rung up to drills_simple and held them (its retention:
docs/multi_expert.md). Base check (2026-12-12, 6 episodes per type): unhelped it never falls
and ignores the pose (tracking ~0.05, the block's weights zero); with the pose copied into
its action it falls in most shiko and random episodes, its balance not yet following the
moving limbs: what training has to add. **xF has lost goto_facing** (0 of 12, 11 stalled:
the rung was retired 2026-12-03 and left out of the distillation), whose goal and facing
inputs choreo uses (the place pay, the salt clip's turn): the recipe rehearses it, which
should reteach it; watch its rehearsal success in the first block. A training smoke run
(60k steps, 2026-12-12) ran end to end: xF widened into v17, the pose inputs measured as they
began to vary, imitation, mirror and per-type dials on.

`scripts\choreo.ps1 [-Steps 10e6] [-Run median_choreo]` trains a block (`train.py --stage
choreo`, from xF the first time, its own latest.zip after; the live recipe: imitate 1,
mirror 1, kl-lr 0.01, min-log-std ln 0.1, long-memory normalizers; dials `hand_hold=1:-1,
amp=0.3:1, lift=0.05:1, speed=0.5:1, body=1:1`, adapted per episode type); on the ladder's body: it loads
`runs/ab_queue/switches.json` as the ladder does, so the branch trains exactly the body the ladder does).

One stage, `choreo`, with difficulty dials rather than separate simple / advanced rungs:
clip speed, the shiko lift height and hold time, the crouch depth of a reach, the
authored clips' share. (Split into two rungs only if the dials don't carry it.) The
post-bout settle is a second rung on the same branch.

Training runs on the same 16 cores as the ladder: side by side each runs at about half
speed, so the branch gets the machine in blocks, between A/B verdicts, the ladder stopped.

## The choreographer

A director script (Python, like the `sumo/controls.py` adapters) and a
`continuation.Role` (`Ritual`): goal command, clip, goal, clip. Per wrestler it picks
a couple of short sequences from a pool (stretch, clap, shiko, salt throw, mawashi
slap, chiri-chozu), each a few poses with timings, and varies them a little each time.
The policy never has to learn the whole sequence. A typical pre-bout:

1. walk near the centre, face out;
2. shiko: raise the left foot slowly following its target, hold, stamp; the right;
3. walk to the corner, crouch by the salt bucket, hand to the salt (grip);
4. stand, turn to the ring, throw (grip release at hand speed);
5. slap the mawashi;
6. walk to the mark, face the opponent, stand -> shikiri.

Both wrestlers' rituals run in one `SumoEnv`, the choreographer keeping each on their
own half. At the shikiri `Bout.hand_over` gives both to the fight driver.

Props are visual: the salt bucket a prop (a static collider at most), the salt a viewer
effect started by the grip release, the mawashi slap an impact event (sound, fx).

### Risks at the pre-bout seam

- **Distribution shift**: the fight policy starts from where the ritual left the bodies,
  not from its own reset (distance, timing). Check by gating fights started from ritual
  ends against normal starts; if they suffer, place the last clip more exactly, or blend
  at the seam.
- **Body tune per side**: in training B runs on `body_tune.PAST`. Check what each side
  runs on in a two-policy bout before trusting the ritual policy on side B.

## Post-bout

### 1. The play-on (viewing only)

A bout replay can carry on past the decision, the fight policies still driving
(`env.play_on`), a few seconds, so the bodies bounce out of the ring and come to rest.
**Viewing only**: an option when building a replay, never in training, the gate or
honbasho results (it would only slow them down). The fight policies never trained past
a decision (episodes end at the touch), so after about a second a fallen body flails:
that's the case for handing over (2).

Built (2026-12-12): `BoutSpec.tail` (s past the decision; `bout._tail_replay` runs the bout
again from its seed through `continuation.Bout` and writes that replay, under the head line
of the bout to its decision, meta `"tail"`: `after`, `decided_t`), and
`scripts\bout_tails.py [--n 8] [--tail 4] [--policy P] [--pairs a:b,..]` records roster
bouts into `runs/bout_tails/<stamp>/` and prints the replay grid command. The viewer plays
past the result as it is.

First look (drills_advanced best, 4 s tails): in every decided bout the **winner went down
too**, following the loser over the bales; the two lay tangled below the dohyo, grips
still held, and had come about to rest by +4 s. So the settle rung is for both sides
far more often than "winners stand", its starts are often two bodies in a heap, and
the hand-over should let go of the grips.

### 2. The settle rung (on the pose branch)

At the decision `Bout.hand_over` gives each body to the pose follower with a `Settle`
role:

- **winner**: catch the balance if it can (recover's job), stand, walk back toward the
  mark, a bow;
- **loser** (and a winner who goes down too): ride out the fall, roll over if face down,
  then track a sitting clip (long-sitting, side-sitting) with a care mask. Then fade.

It trains **from real bout ends**: a bank of `env.snapshot()`s taken at decisions of
sumo-rung bouts, mixed with recover-style starts pushed past recoverable. Reward: low
head jolts and joint-limit excursions (`measure.py`'s signals), then tracking the
sitting clip.

### Canon

Measurements after the decision (falls off the dohyo, into the crowd) **don't count**
toward canon conditions (injuries, bruises, clay marks): only the bout to its decision
does. Revisit if it ever looks wrong.

## Estimates

Throughput was ~7.5M steps/hour (harder_perturbed, 5M per ~40 min; faster since the
perf work). Past rungs for scale: walk_forward ~7 h, strafe ~3 h, walk_perturbed ~28 h,
crouch_walk ~2.5 days.

- The easy and moderate rituals together, with the warm start: likely 10-30M steps,
  2-5 h per attempt. Building it (clips, the stage, the director, props in the viewer)
  costs more, a few days.
- Shiko: like walk_perturbed / crouch_walk, 1-3 days, with a real chance of getting stuck.
- The settle rung: unknown; riding out a fall is new, sitting is a clip.

About a week of calendar time for a first ritual policy without shiko.

## Order

1. ~~The post-bout play-on with the fight policies (viewing only)~~ (built 2026-12-12).
2. ~~Clip format, the command block with its care mask, the tracking reward, random
   sequences; the first clips~~ (built 2026-12-12: shiko, salt, clap, slap, bow,
   chiri-chozu, arms behind; their values are first guesses, to tune on watching them).
3. The first block of `choreo` training (`scripts\choreo.ps1`, which sets the layout
   itself) when the machine is free; shiko's lift and goto_facing's rehearsal the first
   things to watch.
4. The switch to layout v17 as today's, between A/B verdicts: needed before the
   choreographer drives a body inside a bout (the env makes today's layout only).
5. Tune the clips on replays (the choreo lab, below, first); props and fx in the viewer (salt, envelopes, the mawashi
   slap); the clip's pose drawn in the viewer (ghosts) on unhelped steps too.
6. The choreographer and `Ritual` role; pre-bout stitched into a `Bout`, the seam checked.
7. The settle rung from the bout-end snapshot bank; the `Settle` role.
8. The prize scene (fade in, envelopes, bow); a showcase adapter, so rituals can be
   called live.

## The choreo lab (watching the clips without a policy)

`scripts\choreo_lab.py --record` plays every clip (and `--random N` random sequences) on a
puppet that follows each pose exactly: the pose put into the action, decoded with the gait's
posture for the asked hip height, the wrestler's own IK run to convergence and set straight
into the joints, the pelvis placed (eased toward the asked spot and facing) and lowered until
a sole rests on the clay. No physics, so it shows timing and shape, not balance. Each frame
also records how far the IK fell short of every asked hand, foot and head, the hands' reach
clamp included. `res://choreo_lab.tscn` plays them (records them itself if there are none)
with the pose's exact targets as reach ghosts (only the parts it sets; a line from the part to
its ghost where the IK falls short) and a timeline: a lane per care group (coral where short by over 5 cm, grips dark while
closed), the keyframes and their moves, and the hip height.

First look (median body, lift 1, 2026-12-12): every clip asks past the body's reach.
`HANDS_ON_THIGHS` asks the hands ~1 m below the shoulders (45 cm past reach; it should rest
them on the thighs), the slap's belly and salt's bucket reach likewise, shiko's lifted foot
is 31 cm short of 0.58 m (the leg rises forward, knee up, not out to the side), and the bow's
head 32 cm. Retuning the clip values here comes before the first training block, so it
doesn't learn to chase targets it can't reach.

## Clips from video (motion capture)

Real footage gives what the authored clips lack: reach, timing and holds a body can do.
`sumo/choreo_mocap.py` turns a video-to-mocap tool's output into a `choreo.TrackSequence` (a
dense clip: pose values, care mask and hip height at 30 Hz, played by interpolation, saved as
`data/choreo_mocap/<name>.json`), retargeted by directions as `sumo/run_starts.py` fits its
starts: legs, arms and neck along the clip's bones over this body's lengths, the trunk's lean
and twist from the clip's chest frame (half the lean into the pelvis's pitch), hip height
against the clip's standing height; then into the action with the gait's offsets for that
height, clipped to -1..1, reporting how much was clipped (what the clip asks past the action's
range). A foot's group is on only while it is off the clay (plus 0.25 s), as in the authored
shiko, so the standing foot's balance stays the policy's (`--feet always` sets both).

```
.venv\Scripts\python.exe scripts\mocap_clip.py FILE.bvh --bones                 # joints found
.venv\Scripts\python.exe scripts\mocap_clip.py FILE.bvh --name shiko_mocap [--start S --end S] [--mirror] [--travel]
.venv\Scripts\python.exe scripts\choreo_lab.py --record --clips shiko --mocap data\choreo_mocap\shiko_mocap.json
```

FILE is a BVH (any rotation order, position channels on any joint, units and up axis its own;
names from Mixamo, SMPL / SMPL-X and Blender-style rigs are found, `--map point=joint,...` for
others) or an FBX's bones dumped by `scripts/mocap_dump.gd --all`. Not taken from the clip:
gaze (asked straight ahead), foot roll, grips. Where to stand is per clip: by default the clip
stays on its spot; `--travel` keeps its own path and turning (`TrackSequence.places`: the hip
midpoint's ground track scaled by this body's legs over the clip's, and the heading, from the
first frame's), which `place()` hands the stage as its moving goal and facing, as authored keys'
`goal` / `face` do; the choreo lab puts the puppet on that path, centred on the ring. With
fingertips in the file (`OPTIONAL` points: the middle finger's last joint) a hand whose fingertip
comes within 3 cm of the clip's clay (`HAND_TOUCH`) has its fist put on this body's clay (the
planted sole's level, from the feet's targets): the arm is scaled to the wrist, a hand's length up.
Tested without footage by `--synth OUT.bvh [--body B] [--yup]` (an authored clip played by the
puppet, written as a BVH) and `--check`: back on the same body the effectors land within
0.2-1.5 cm (median); the worst moments are where the source pose was itself past the action's
range (the puppet's lifted foot turned past FOOT_RANGE), which the report flags.

### The shiko pilot (2026-12-12)

Footage: Amita Sumo Dojo's "Shiko - leg lift" (youtu.be/YLvHesbDZUQ), split screen, side view left and
front view right, in sync; cut with yt-dlp + ffmpeg into `runs/mocap_video/YLvHesbDZUQ/` (gitignored;
`NOTES.md` there lists the clips: 81-89.5 s one lift, 154.5-173.5 s lifts both sides, no captions).

RGB MoCap is installed at `F:\tools\RGBMoCap` (`tools\git_bootstrap.ps1`, what install.cmd runs, ~13 GB of
runtimes; its Blender download is refused by blender.org to scripts, so the same zip, hash-checked, came
from the NLUUG mirror into `.setup\bootstrap-git\support-downloads\blender-4.5.0.zip`). GVHMR's weights
by `RGBMoCapCLI.cmd models download KEY` (yolo, person_reid, gvhmr, hmr2, vitpose, footmr,
vitpose_wholebody); YOLO's Google Drive copy hit its quota, so Ultralytics' v8.1.0 `yolov8x.pt` (the pinned
hash) via `models import yolo`; SMPL-X v1.1 (`models_smplx_v1_1.zip`, registration) via
`models import smplx ...SMPLX_NEUTRAL.npz` (not AMASS's `smplx_locked_head.tar.bz2`: the app only checks
the size). PVA-Net (HTD refinement, 3 GB on Google Drive) failed on quota: retry `models download pva`.
It runs beside the ladder on the 2070 (8 GB). All command line (PowerShell, in `F:\tools\RGBMoCap`):

```
.\RGBMoCapCLI.cmd reconstruct CLIP.mp4 --model gvhmr --project PROJ --camera static --no-htd --footmr --no-handflow --correction --mode flat --auto-floor --foot-lock --json
.\RGBMoCapCLI.cmd export PROJ --model gvhmr --format bvh --bvh-profile generic --output OUT.bvh --overwrite
.\RGBMoCapCLI.cmd preview PROJ --model gvhmr --output PREVIEW.mp4
```

Results (81-89 clip, median body):
- **Side view fails** for shiko: the lifted leg is the far one, hidden behind the body, and GVHMR keeps
  both feet down. Use the front view (or a three-quarter one) for anything moving sideways.
- **Front view works**: lift, hold and stamp, the hand pressing the standing knee and the lean all
  read right in the preview. `data/choreo_mocap/shiko_mocap.json`.
- What the real shiko asks past our action's range: hips down to **0.44** of standing (the action's
  floor is 0.6), the lifted foot out to **~2x** the foot target's outward range (ankle 1.2 m up,
  above the hips; the authored `SHIKO_Z` is 0.58 m), the feet's toe-out yaw past `FOOT_RANGE`
  (0.6 rad) half the time.
- On the puppet at the lift's peak the mocap shiko reaches its foot and hands (right hand 6 cm
  short) where the authored one misses hands by 24 / 45 cm and the foot by 31 cm. The head
  misses by 31 cm: the wrestler leans his trunk sideways over the standing leg, which the action
  can't ask (twist and pitch only).

Next: the second clip (both sides) and a mirrored copy; decide whether the action should
reach this far (a deeper hip floor, a wider foot box, more toe-out, a trunk roll) or the clip be
scaled into it; then a `CLIPS` entry for the track and the lift / speed dials on it.

### What the high shiko needs (2026-12-12)

The high shiko (the lifted ankle above the hips) is the one we want, so both the body and the policy
have to reach it. `scripts\mocap_reach.py FILE.bvh [--rot-weight W] [--wide joint=lo:hi,...] [--replay DIR]`
hands the clip's unclipped targets straight to the wrestler's IK (plan()'s solve, run to convergence,
two starts a frame) on four variants; median body, 81-89 front clip, the lifted (left) foot's worst miss:

| variant | lifted foot | head | what stops it |
|---|---|---|---|
| base | 99 cm | 31 cm | the IK solves with the pelvis level; hip abduction (57 deg) |
| pelvis rolled as the clip's | 46 cm | 2 cm | hip abduction, hip rotation (40 deg) |
| hips widened, pelvis level | 100 cm | 31 cm | without the roll the hip alone can't lift it |
| rolled + widened | 18 cm (0 with the feet's turn weighted 0.1) | 2 cm | the feet's toe-out against their place (below) |

The clip's pelvis rolls up to 57 deg (the trunk leans the same way: the head comes with it, no separate
lean needed). Rolled and widened, it uses hip abduction to 91 deg, hip rotation to 57 deg, flexion to 92 deg,
knees to 112 deg. So the body needs (1) the pelvis to roll, which is already free physically (it's the
root): only the IK's frame and the action can't ask for it, and (2) wider hips: abduction 1.0 -> 1.6 rad,
rotation +-0.7 -> +-1.0 rad. These are this rikishi's own (a measurement of a human); clinical norms are
lower (~45 deg each), sumo's matawari training is what makes the difference. The last 18 cm (deep squat
frames only) is plan()'s damped least squares weighing 1 rad of a foot's turn as 1 m of its place: asked
70 deg of toe-out, it gives up place; with the turn weighted 0.1 every frame lands.

What the live policy does near each limit (drills_advanced + its rehearsals, sampled, 768-1024 steps a
stage): it never acts past +-1 on the foot targets, the feet's yaw or the hip-height action, so widening
those is exact for it; it asks a hip height under 0.6 on <=0.1% of steps (recover, 0.59); its IK sits on
hip abduction's limit 0-5% of steps (pull, lift most) and rotation's 0-8%, while the body itself is at
those stops 0-0.2% / 1-7%. Pelvis pitch is pinned at -1 15-66% of the time (not needed for shiko: left alone).

**Recommended, in order** (the first two exact for the live policy, checked by the goldens):

1. **Pelvis roll as an action** (`A_ROLL`, 36 -> 37 wide, +-1.0 rad): plan() solves with the commanded
   pitch *and* roll, as the pitch already works (driving the legs to that shape with the feet planted is
   what rolls the pelvis); decoded, filtered and slewed like the pitch; its sign flips in the mirror;
   in the choreo pose's trunk group (layout `v17_pose` isn't live, so `N_POSE` 27 -> 28 is free). Older
   36-wide policies load with a zero output row for it (mean 0: no roll, exactly today's), the reverse of
   the 38 -> 36 slice; each MoE expert's head the same.
2. **Action caps past +-1** where the clip needs them, same scale (so +-1 means what it does now): feet up
   to +2.2 and outward to +1.8, the feet's yaw +-2.0 (69 deg); `HEIGHT_MIN` 0.6 -> 0.42 with
   `data/crouch_postures.json` given rows below 0.6 (appended; the rows above unchanged). The policy already
   outputs up to `ACTION_LIMIT` 4; set_action's `clip(a, -1, 1)` becomes per-dim caps (also hold_action,
   label ghosts, posture.py, the converter).
3. **Wider hips** (abduction 1.6, rotation +-1.0 rad): not exact (the IK's limit binds on up to 8% of
   drills_advanced steps), so through the A/B queue: phase 2 (cost to the rest, full recipe) and probation.
   Put the ranges in `BodyTune` so B's frozen policies keep `PAST`'s.
4. Not now: the IK's foot-turn weight (changes every solve; costs only the deep squat's last 18 cm).

Then convert the clip again with the new caps, check it in the choreo lab, and hold its peak pose under
physics (posed, PD at full effort, as the shikiri lab's refine) before training: whether the stance leg
can carry a 57 deg roll with the other leg 1.2 m up is strength and balance the puppet doesn't judge.

**Done (2026-12-12):**

1. `A_ROLL` (action 36, `PELVIS_ROLL_RANGE` 0.6 rad a unit, capped at +-1.7: ~58 deg; + lifts the left hip):
   plan() solves with the pelvis at `rotx(roll) @ roty(pitch)` (the old quaternion to the bit at roll 0),
   filtered and slewed with the pitch, negated in the mirror (`mirror.ACT`, check_mirror's state), in the
   choreo trunk group (`N_POSE` 28, `POSE_OBS` 108). posture / run_starts / shikiri hold it at 0 in their solves.
   The jerk cost keeps its mean over the 36 older dims (the roll's added at the same weight). 36-wide policies
   load with a zero row and their Adam moments carried (`train.py _carry_adam`); the new dim's noise starts at
   `NEW_ACTION_LOG_STD` (std 0.135, ~5 deg).
2. Per-dim caps (`wrestler.A_LO / A_HI`, `cap_action`): feet up 2.2 / out 1.8, the feet's yaw +-2, the roll
   +-1.7, the head sideways +-1.4 (the trunk over the stance leg asked -1.32), `HEIGHT_MIN` 0.42 (A_HEIGHT down
   to -1.45); the bound cost charges only past them. Only on the human body (`BodyTune.wide_caps`): the past
   body keeps +-1 and 0.6, because B's frozen policies ask past +-1 all the time (feet up to 2.9 in
   drills_simple) and relied on the clip. `data/crouch_postures.json` has rows 0.42-0.55 put in front
   (`build_crouch_table.py --extend --grid 5`; every body reaches 0.42 statically; the rows from 0.6 up
   byte for byte as before).
3. Wider hips: `body_tune.HIP_WIDE` (abduction -0.5..1.6, rotation +-1.0) in `HUMAN.ranges` behind
   `$SUMO_HIP_WIDE`, setting both the IK's clamp and MuJoCo's `jnt_range` (`SumoEnv.set_tune`, snapshotted);
   queued as the A/B `hip_wide` (phase 2 and probation, harm rule as envs_per_proc's). The live policy with
   it switched on goes past the old range on 13% (drills_advanced) to 60% (run) of steps.

Goldens: every step line is as before except where it should differ: the imitation rows and info 37
wide (exact once the roll column is cut, but for self-distillation's all-dims masks, which now cover the
roll), and A's own actions past +-1 now honoured (the pinned driver asks a foot yaw of 1.09 in run's
shikiri start, ...; exact with the caps put back). The replay digests were stale before (other work).

The clip converted again (`mocap_clip.py ... --name shiko_mocap`): nothing clipped but the lifted foot's
last 7 cm (up 2.27) and 2 deg of its yaw; the roll up to 57 deg within its cap. In the choreo lab with
`$SUMO_HIP_WIDE=1` the puppet does the high shiko: through the lift (2.4-6 s) the lifted foot lands within
3-12 cm of its target; misses of 15-25 cm are brief, while the hips drop fast. Not yet: holding the peak under
physics.

### Two views merged, and the footage in the lab (2026-12-14)

`mocap_clip.py FRONT.bvh --side SIDE.bvh [--lag auto|N]` (`choreo_mocap.fuse`): a monocular fit misjudges
depth along its camera's axis (the front view had the trunk 3-20 deg forward, the hips 15-26 cm behind the
ankles, the CoM behind the feet), so forward comes from the side fit, sideways and up from the front one, in
each fit's own median heading about its hip midpoint, scaled to the front's legs. `data/choreo_mocap/shiko_2view.json`
(lag 0: the same frames). The clip's own balance check (`choreo_mocap.balance`: its CoM and capture point against
its planted feet, 5 cm tolerance): out on 81% of frames from the front view alone, 17% merged (none with both
feet down; 2-9 cm on one foot, worst at lift-off and landing); the trunk now leans 21-53 deg forward.

The footage goes into the clip's info "video" (mocap_clip.py finds it beside the BVH, and the person's box
from RGB MoCap's `tracking.npz`); `choreo_lab.py --record` cuts it into frames round the person and the lab
shows each view beside the puppet on the clip's clock, life size (the box at the start as tall as the puppet
then, its bottom on the clay), facing where its camera stood: 1 / 2 look from the front / side, O overlays.

What the panels and a measure of the puppet's feet (`runs/choreo_lab_video/`) showed, shiko_2view, median body:
- The planted feet slide 5-7 m over the 9 s clip, though their targets wander only 0.8-1.9 m: about three quarters
  of it is the IK hopping between leg solutions. In the deep wide squat the leg's chain (hip flexion, abduction,
  rotation, knee: four joints for three coordinates) sits with the hip's rotation at its stop (0.8), and from one
  frame to the next the solve lands on another branch (abduction 0.1 -> 1.1, rotation 0.8 -> -0.4), the foot 13-19 cm
  off its target, on half the frames (2.1-2.4 s is the worst). Not the hip envelope (off: the same) nor too few
  iterations (12 a pass: the same). The cause: the IK solves a foot's place with hip flexion, abduction and knee and
  its turn with hip rotation and the ankle, each block as if the other's joints held still; where one can't be met
  the two undo each other. This is the body's own IK (`Wrestler.plan`), which training uses too.
- The fix, `BodyTune.leg_ik` behind `$SUMO_LEG_IK` (wrestler.py `LEG_TOL`): a plan that leaves a foot more than 3 cm
  off a target within 0.95 of the leg is solved again from the same start with each leg's six joints together (the
  place by hip and knee, the turn by the ankle and the leg's swing in what that leaves, joints at a stop held out of
  the step). On the shiko the planted feet shake 8-13 mm a frame (from 85-120) and slide 1.6-2.2 m (from 5-7; the
  rest is the pinned pelvis); what's left of the misses is the deep squats past the hip's flexion stop (2.2 rad),
  the retarget putting the trunk's lean into the pelvis's pitch. Untrained, on the live policy's gate episodes
  (runs/probe/leg_ik; scratch prototypes): solving every plan this way lost 67 episodes for 28 gained, re-solving
  every plan with a foot 3 cm off lost 62 for 34 (the policy had learned the old IK's way of falling short, past
  reach above all), and gated to reachable targets 46 gained vs 43 lost. About 0.2-0.3 ms a plan on average (0.68-0.75 -> 0.93-1.0 ms, two runs beside the A/B training; the
  check each plan, the re-solve on 3-15% of them). Its A/B is queued (runs/ab_queue/leg_ik: cost, then probation).
  `runs/choreo_lab_legik/` is the lab recorded with it on.
- The rest of the slide: the puppet pins the pelvis at the centre while the clip's hips travel over the standing
  foot (its planted foot's target spans 26 x 48 cm), and the planted feet's targets differ in height (the left
  ~6 cm over the right): the "one foot floating".

### The launch, and the encode's gait (2026-12-14)

Footage: Amita's Sumo Channel's "Suriashi" (youtu.be/Gp4Gmj-Lz8g), 137.75-140.65 s: one static side camera,
a crouch (half off frame at first, fingertips on the clay), the launch, ~1 s of drive, then suriashi out of
frame (`runs/mocap_video/Gp4Gmj-Lz8g/NOTES.md`). A side view is the right one for a run forward: the fit's
unsure axis is sideways. `data/choreo_mocap/launch_mocap.json` (`--travel`). A lone fit named `*_side.bvh`
labels its footage a side view (the lab's panel then stands behind the puppet, life size from the person's box, so
the wrestler on screen runs with it); the lab cuts footage at the fit's frame rate (a 59.94 fps video played at half
speed before).

The fit's own hips (clip leg 0.684 m): the launch (forward speed past 0.3 m/s) 0.9 s in; by +0.5 s 0.46 m
(0.66 leg), by +1 s 1.52 m, 2.5 m/s at the first second's peak, 2.7 at +1.2 s, the hips rising ~0.27 m out of the
crouch. The lunge's gate episodes cover ~0.2 m by 0.5 s and peak ~1.3 m/s (docs/running.md "The lunge").

What the puppet showed, and the fixes:
- **The head asked ~30 cm out along the trunk** (0.8-1.3 s): the encode's targets disagreed with the decode's.
  Every target carries the gait's posture offset for *its own* hip height, which eases toward the asked one at
  `HEIGHT_RATE` 0.3/s, and between 0.7 and 0.8 of standing the posture moves the head 0.37 m forward. `retarget`
  stepped the gait once per clip frame (1/30 s) with a 0.02 s step, its height at 0.6x the stage's pace, so
  encode and decode sat on different offsets. Now it steps every env.dt along the interpolated height as the
  stage and the puppet do: head p90 29 -> 3.5 cm, hands p90 7-12 -> 1.3 cm on this clip (shiko_2view: hands
  p50 2-3 -> 1 cm, frames past 5 cm 43 -> 31-34%; both shiko clips rebuilt).
- **The feet 15-20 cm off on half the frames**: the old IK's two blocks; with `$SUMO_LEG_IK` within 1.5 cm (p90).
- **The hands on the clay**: the fit's wrists sit 10-13 cm up while the fingertips touch; now the fists are put
  down (0.47 / 0.63 s). The old body's arm then falls 12-18 cm short of the clay at this crouch (hips 0.45 of
  standing): the human reaches it with the fingers, a hand's length past the wrist. The new body's long arms
  (`$SUMO_LONG_ARMS`, girdle) have the reach (overreach at most 2 cm), but its arm IK stops 14-28 cm out to the
  side of fists asked down and inward in front of the feet, and the hands sit 3-4 cm off elsewhere (the girdle
  moves the shoulders from where the retarget assumes them): to look at before the new body leans on clips.

### The hands on the body (2026-12-14)

The retarget places each hand off its shoulder by the clip's direction times this arm's length, blind to the
flesh, so a hand resting on a knee or a belt lands inside a thigh or belly thicker than the person filmed. On
shiko_2view (median body, `$SUMO_LEG_IK`) the hand targets sat inside a segment (the fist past `HAND_SINK` 1 cm
into it) on 76-80% of frames, p90 9-11 cm deep, at most 15.5 cm, all in the thighs; shiko_mocap 27% / 2%, at most
6.5 cm. `choreo_mocap.hands_on_body` (run by `mocap_clip.py` by default, `--no-hands-on` to skip; the report's
"hands_on_body") plays the clip on the lab's puppet, finds each stretch a hand's target spends inside (stretches
under `MERGE_GAP` 0.1 s apart joined) and moves it onto the surface, then writes the change back into the clip's
hand columns (two passes: the arm's IK moves a little with its target):
- Not the nearest surface point: that flips sides as the asked point crosses a limb's axis, as it does in the
  leg lift (the left hand goes into the lifted thigh at its back and comes out at its front).
- A stretch spent in one capsule (every one so far): the target rides the surface along the capsule where the
  asked point is, and round it at an angle that holds where the hand went in, follows the asked point's own
  angle while that is shallow (under half the radius deep), and over the last `EXIT_EASE` 0.3 s turns to where
  the hand comes out; at most `HAND_SLIDE` 2 m/s round it.
- Otherwise a proxy (haptics' god-object): from where the hand went in, carried with the segment it rests on, it
  walks 1 cm steps toward the asked point (drawn toward the exit point over the stretch), sliding along any
  surface it rests on and pushed back out of every segment, at most `HAND_SLIDE` a frame.
Afterwards (shiko_2view): p90 0.1-0.2 cm in, at most 0.4-1.5 cm; shiko_mocap at most 0.2 cm; launch_mocap had no
hand inside. Only the hand columns change. The clips are fixed for the body they were built on (median, today's
body); the new body's thicker thighs need a rebuild on it. `runs/choreo_lab_hands/` (with `_before`, and
`before_after_*.png`): in the deep squat the fists sit on top of the thighs by the knees, as in the footage,
rather than inside them.

Found on the way: with `$SUMO_LEG_IK` the puppet's legs still jump to another solution for a single frame now and
then (2-4 frames per shiko clip with a leg joint moving over 0.3 rad in one frame, against 43-44 without it). The
old two-block solve runs first and is kept when its foot lands within `LEG_TOL`; from the coupled solve's knees-out
pose (abduction 57 deg) it can wander, within that tolerance, to the knee-forward one (-2 deg), and the next frame
returns. A re-solve whenever the block solve swings a leg joint past ~0.3 rad in one plan would close it.

### Curves to edit a clip (2026-12-14)

A clip from video is a best guess; to correct it by hand, `mocap_clip.py` also writes
`data/choreo_mocap/<name>.curves.json` (`sumo/choreo_curves.py`): the retarget's layer, after the hands are
put on the body, as a few keys per group. The groups are the points one would move: each hand, each foot
(position, yaw, pitch) and the head in metres in the heading frame from the pelvis (x forward, y left, z
up), the trunk (the pelvis's pitch and roll, the trunk's twist) in radians, the asked hip height. A key is
`[t, [value per channel], [slope per channel, per second]]`, a cubic Hermite spline between keys; a
group's channels share their key times, so a key is one point to move. The care masks are kept as
stretches (`masks`), a travelling clip's path dense (`places`).

The fit is the decimation animation tools use (Blender's Decimate, Maya's Simplify Curve): keys every
third frame, each least-squares fitted (values and slopes) to every frame, then rounds of taking out the
keys whose removal costs least while every frame stays within the tolerance (1.5 cm, 2 deg, 0.01 of
standing; `TOL`). (Adding keys at the worst frame instead was greedy and not monotone: looser tolerances
sometimes needed more keys.) shiko_2view (8.4 s, 254 frames): 95 keys in all, 8-25 per group (the left hand
most), the left hand's one miss 1.9 cm at the leg IK's one-frame flip (1.52 s) the spline smooths over;
9 s to fit.

`scripts\choreo_curves.py NAME [--build [--check]]` prints the keys and fit, builds the clip back
(`<name>_keys.json`, through the retarget's own encode, `choreo_mocap.encode`), and checks it on the lab's
puppet against the dense clip: shiko_2view_keys' hands, feet and head land 0.5-0.7 cm from the dense clip's
(median; p95 1.2-2.5 cm), a few frames 4-7 cm (the dense clip's knee flip at 1.52 s; the left foot as it lifts,
2.26 s; the head about 2.6 s). The choreo lab ticks a keyed clip's keys as diamonds in each group's lane
(`runs/choreo_lab_curves/`). Edit the file by hand, set `"edited": true` (a new mocap_clip.py run then
writes `<name>.curves_mocap.json` beside it rather than over it) and build again.

Or edit in the lab: `-- --edit=NAME` (res://choreo_lab.tscn) starts `scripts\choreo_edit.py NAME --serve`
(port 8767; `--body` / `--wrestler` pass through), which loads the curves file, plays its clip on the
puppet and re-poses the whole clip after every edit (2-4 s for shiko_2view), answering with the replay, the
curves and the puppet's heading frame per frame. Click a diamond to select its key (the playhead jumps
there and pauses); a point key (a hand, foot or head) gets a coral ball at its target with the group's path
over the clip and its other keys as dots, and the ball drags in the plane facing the camera (Shift: up and
down only); drag a diamond sideways to move its key in time (snapped to frames, kept inside its
neighbours; the first and last stay put). The panel has the key's channels (cm, degrees, x standing) as
spin boxes, add (K: a key on the curve as it is at the playhead, nothing moves: within 0.15 mm), delete
(Del), flat / smooth slopes (F / S), undo (Ctrl+Z, 50 steps) and save (Ctrl+S: the curves with
`"edited": true`, the mocap fit kept the first time as `<name>.curves_mocap.json`, and `<name>_keys.json`).
The server sets the ladder's switches (`runs/ab_queue/switches.json`), so the puppet has the live body.
`choreo_edit.py NAME --try OPS.json` applies a list of ops without the lab; `--edit-ops=` /
`--select=group:i` do the same in the lab for stills (tested: a left hand key moved 35 cm up, the arm
reaches it 8 cm short).

**Grounded (2026-12-14).** In that first format every point was measured from the pelvis, so a foot planted
on the clay was a moving curve (the hips sink and rise 0.56-1.04 m and sway 40 cm in a shiko), and a foot
given two keys rode the hips. The curves are now grounded (`"frame": "ground"`): the hands, feet (and their
yaw) and head are points in a ground frame (the clay under the pelvis at the first frame, facing its way), and
the pelvis is a group of its own (x, y, z, yaw: the clip's hip path scaled to the body, its height the one that
stands the lower foot target on the clay; `choreo_mocap.ground_track`). The asked hip height is read off the
pelvis's height (over the standing one, plus `h_offset`, -0.036 for shiko_2view: the retarget's asked height
and the pelvis's agree to a correlation of 0.9995, within 0.024 of standing). `build` turns the points back
into what the policy sees, from the pelvis turned by its yaw (exact on the round trip), and keeps the pelvis's
track in the clip's info "pelvis", where the lab's puppet now stands its pelvis (rather than lowering it onto
the lower sole). On the puppet every part lands on its ground target (median 0-2 cm; p95 to 8 cm where the
left hand is past reach in the lift). The fit is 97 keys (the pelvis 11). In the ground frame the video's
planted right foot still skates 23 cm forward and turns 20 deg over the clip (the fit's drift): the editor's
**hold** (H: the key takes the one before's values, both slopes flat) pins it; with its middle keys deleted and
the last held it stays within 3 cm across, lifting up to 6 cm where the pelvis track stands higher than that leg
reaches (lower the pelvis keys there). `choreo_curves.py --check` judges a grounded clip against its ground
targets. The first-format file and the experiment saved into it are kept as
`shiko_2view.curves_v1_mocap.json` / `_v1_edited.json`. The edit server now re-poses in 4-7 s (the ladder's
leg IK and elbow swivel on).

**The heading and the IK disagree under pitch and roll together.** `Wrestler.plan` places the limbs with the
pelvis at rotx(roll) @ roty(pitch) under the heading (no yaw), but `Wrestler.heading` reads the heading's yaw
off the pelvis's forward axis, which a pelvis both pitched and rolled turns: in shiko_2view's leg lift (roll to
57 deg, pitch to 27) by up to 23 deg. So `targets_world`, the reach ghosts and whatever rewards measure through
them sit up to 23 deg round from where the IK sends the limbs (the lab flagged the lift's feet and head 20-31 cm
"short" that are within 6 cm). The choreo lab now measures in the IK's frame (the pelvis's own yaw, its hip
line's); the wrestler itself is unchanged (its heading feeds every stage's observation: a change wants goldens
and an A/B; small wherever roll or pitch is near 0, as in the bouts).

Next: edits kept as offsets from the mocap fit so they carry to another body.

The front fit `runs/mocap_video/YLvHesbDZUQ/shiko_081_front.bvh` was overwritten by mistake on 2026-12-14
and restored from its RGB MoCap project (`proj_081_front/gvhmr/motion.bvh`, which the export shifts by a
constant height, as the side's by 3.7 cm): the retarget from it is identical to the bit.

Two-wrestler moves (belt grips, lifts) are a harder case for these tools (occlusion, identity
swaps, interpenetration) and would be start states or statistics, not targets.
