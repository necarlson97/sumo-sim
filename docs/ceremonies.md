# Ceremonies: plan (not built)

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

### Warm start by imitation

As `scripts/warm_start_walk.py` does for the walk command: clone "copy the command's
targets into the action" first, through the imitation machinery (`Stage.action_help`
with "imitate", so the label ghosts show it; docs/hand_holds.md). PPO then only learns
what can't be copied: staying up through the movement, effort, where the free parts go.

### Per body

Clips are in the heading frame, scaled per body as `shikiri_for` scales the shikiri
pose. Shiko's lift height and stance width come per body from a **shiko lab** like the
shikiri lab (`shikiri_lab.py`): a static solve for a pose each body can hold on one
foot, so heavy bodies get a lower shiko (as heavy rikishi do), then a physics check.
The same check flags authored keyframes no body can hold before any training.

## Where it trains: a branch, not the ladder

A **branch run** from the policy as it passed `goto_opponent`, just before the drills
(`runs/milestones/<wrestler>/passed_goto_opponent/`, or a newer live snapshot that still
holds `goto_opponent`), rehearsing `goto_facing`, `recover` and `crouch_walk` so the walk,
the catch footstep and the crouch stay. It's a separate policy: the fight line never sees
it, so no interference and no capacity shared with it.

One stage, `choreo`, with difficulty dials rather than separate simple / advanced rungs:
clip speed, the shiko lift height and hold time, the crouch depth of a reach, the
authored clips' share. (Split into two rungs only if the dials don't carry it.) The
post-bout settle is a second rung on the same branch.

Training runs beside the ladder on the same 16 cores: side by side each runs at about
half speed.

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

1. The post-bout play-on with the fight policies (viewing only): see what bouts' ends
   look like and how much the settle rung matters.
2. Shiko prototype (the shiko lab, one-leg balance, its difficulty) on the branch.
3. Clip format, the command block with its care mask, the tracking reward, random
   sequences; a few clips (stand, arms behind, bow, stand -> shikiri).
4. Warm start, then PPO on `choreo` from the `goto_opponent` milestone.
5. The rest of the clips (keyframes saved from the pose library, `pose_library.tscn`);
   props and fx in the viewer (salt, envelopes, the mawashi slap).
6. The choreographer and `Ritual` role; pre-bout stitched into a `Bout`, the seam checked.
7. The settle rung from the bout-end snapshot bank; the `Settle` role.
8. The prize scene (fade in, envelopes, bow); a showcase adapter, so rituals can be
   called live.
