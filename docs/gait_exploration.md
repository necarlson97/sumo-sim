# Gait exploration: how to find out why a gait stalls

Written 2026-12-05, after the run rung sat at ~1.75 m/s for a gate asking 2.5 m/s. It took three
A/Bs aimed at the wrong cause before a few hours of looking found the right one. This page is the
order of questions that would have got there first, with the tools for each. The raw results are in
`docs/experiments.md` ("Is the run rung paid to go past its plateau?" and what follows it).

## The short version

1. **Check the learner is healthy and what it can explore** (minutes). Read the PPO numbers and the
   noise caps before touching any reward.
2. **Check what training asks for and pays for** (minutes). A curriculum that slid down, or pay capped
   at the asked value, means nothing pays past the plateau.
3. **Watch the gate's failures and split them up** (an hour). Separate the launch from the cruise, and
   find what happens at the speed it can't hold.
4. **Ask "asked, or reached?"** (an hour). Compare what the policy asks the body to do with what the
   body does, and split the ask into the gait's part and the policy's own.
5. **Force the alternative and see if it holds** (minutes). Override the suspect channel and measure
   falls and speed on paired seeds.
6. **Only then A/B a training change**, aimed at what steps 3-5 found.

On the run rung, steps 3-5 found that the policy's own foot placement *is* the run. The gait alone
doesn't run the body, and those foot dims explored 1-4 cm under the noise cap. Steps 1-2 had found
real problems too (the curriculum ceiling, linear tracking), but fixing them barely moved the gate.

## 1. Is the learner healthy, and what can it explore?

`runs/_live/<run>/tb` (or the chunk logs). Look at:
- **Explained variance and value loss.** On the run rung: 0.95 and ~0.04, so the critic is fine.
- **KL against its target, and the learning rate.** KL-adaptive LR at its floor with KL in band is
  fine: updates aren't blowing up or stalling.
- **Clip fraction:** ~0.15 is normal.
- **Every action dim's std against its cap** (`<run>/noise_cap.json`, `--noise-shrink`). Convert to
  physical units: a foot target's std x its reach (`TARGET_POS`, 0.5 / 0.45 / 0.65 m) gives cm of
  placement it tries. The run's feet tried 0.8-4.5 cm. A move needing 15-20 cm longer footsteps is
  very slow to find that way.

A healthy PPO with pinned, tiny exploration points to *what* it explores, not *how* it learns.

## 2. What does training ask for, and what does it pay for?

- `<run>/difficulty.json`: each episode type's difficulty and the dials it maps to. On the run rung
  every type had slid to ~0.2-0.38, so training asked ~1.36 m/s while the gate asked 2.5.
- The reward's caps. The run's speed pay stops at the asked speed (`clamp(along, 0, v_now)`), so with
  the ask at the plateau, nothing paid for going past it.
- The tracking kernel's shape. Linear tracking pays half for half speed, so a safe, slow gait earns a
  good living.

What we tried, and what it showed:

| change | result |
|---|---|
| stretch asks: a share of ramps ask the gate's top, outside the difficulty controller (`SUMO_RUN_STRETCH`) | lost: hold speed down, other stages down. Paying for speed it can't reach yet didn't pull it up |
| squared tracking below the ask (`SUMO_RUN_TRACK_POW=2`) | won narrowly (+0.05 x top). It lifted every type's training difficulty (asks 1.39 -> 1.73 m/s) but not the gate. Kept |
| towed ramps: a fading pull toward a pacer at the gate's top (`SUMO_RUN_PULL`) | lost: helped speed didn't carry over unhelped |
| the feet's target noise x 3 (`SUMO_NOISE_FEET=3`), from step 5's finding | lost: ramp_easy hold +0.02 x top, rehearsed walks down (p 0.03) |

Lesson: a reward or help can't buy a movement the policy can't make stably. Steps 3-5 say which one
you're in.

## 3. Watch the gate's failures, and split them

`scripts\gate_replays.py --stage run --model <copied snapshot>` records the gate's episodes exactly as
judged (2.5 min for 100). Then read the replays' frames (pelvis, chest, feet positions; `p` per body,
y up) for each failing episode:
- **Speed against time**, averaged over episodes in 0.25 s bins, beside the ask. This separated two
  gaps on the run rung:
  - *the launch*: the gate's 3 m/s^2 against the body's ~1.4;
  - *the cruise*: ~2.0 m/s held, against 2.5 asked.
  
  With `ramp_ok` 0.9 over the hold, the launch alone fails the gate.
- **Peak speed and how it ends.** Almost every episode touched 2.4-3.0 m/s. The falls came after that,
  with the chest-pelvis lean growing from 20 to 55-76 degrees and the hips dropping.
- **Cadence and footstep length** (touchdowns where a foot's height crosses down). On the run rung:
  3.2 footsteps/s, the gait's jog rhythm, at 0.6 m. 2.5 m/s at that rhythm needs 0.8 m.
- **Stills** (`--clean --at=A..B:9 --view=side --stamp --sheet`) to see what the numbers mean: short
  shuffling footsteps, foot-slide dust, then the trunk folding forward into a dive. So the speed past
  ~2 m/s was a fall in progress.

The replay grid (`res://replay_grid.tscn`) is worth a look by eye too. The user spotted towed episodes
with visibly longer, steady strides, which told us longer strides were within reach.

**The launch, phase by phase** (`runs/probe/open/launch_probe.py`: each control step of the first 2 s of the gate's
ramps). Three checks tell asked from limited: each leg joint's strain (`MuscleModel.strain`, mean torque over the
capacity now; near 1 means the muscles bind), the ground's horizontal over vertical force (near the friction
coefficient means the floor binds), and the CoM's forward lead over the centre of pressure over its height (the
acceleration follows g x that ratio). On the run rung strain sat at 0.3-0.6, friction far off, and the lead small:
the posture held it back, and the gait asked for that posture (see experiments.md "What holds the launch back").
Read the gait's terms by what they're indexed on: a gait timed and shaped by the body's current speed asks for a walk
at the start of a launch.

## 4. Asked, or reached?

A short footstep can be the policy asking for it or the leg failing to get there. The fixes differ:
training or the gait in the first case, the body (`docs/body_pipeline.md`, `scripts\swing_check.py`)
in the second.
- **Asked vs landed.** The replay's `reach` rows are the asked targets (hands, feet, head; before the
  slew). Compare each swing foot's asked spot at touchdown with where it landed. On the run rung:
  asked 0.52 m footsteps, landed 0.57. The legs deliver.
- **Whose ask?** The foot target is `t_center + policy offset + gait offset`
  (`Wrestler.set_action`). Run the gate's episodes live and log, at each touchdown:
  - the gait's spot (`t_center + target_offset`) and the policy's offset (the action's A_TARGETS row
    x `t_pos` / `t_neg`);
  - the walk command against the intent label (`env.intent_command`, `Gait.command_for`).
  
  On the run rung the gait put the foot 0.35 m ahead and the policy took 0.10 off it. The command sat
  at 2.0 while the label asked 2.33.
- **Rule out a clip** before reading meaning into a value that sits suspiciously still (the command
  sat at almost exactly 2.0 on every body). The action space runs to +-4 (`env.ACTION_LIMIT`), so it
  was the policy's choice.

## 5. Force the alternative and see whether it holds

`runs/probe/open/stride_force.py` runs the gate's ramp episodes (paired seeds) under drivers that
override one channel. Its results:

| driver | fell | hold (x top) | footstep |
|---|---|---|---|
| the policy as it is | 50% | 0.63 | 0.61 m |
| walk command forced to the label | 62% | 0.63 | 0.62 m |
| the feet's forward offsets zeroed (the gait's spot) | 68% | 0.32 | 0.36 m |

What this showed:
- **The command isn't the lever.** Forcing it didn't lengthen the footsteps, because the gait sizes
  them by the body's own speed plus `stride_lead`. It only cost falls.
- **The policy's foot offsets are the run, not a timid correction to it.** Without them the stride
  and the speed halved. The gait alone doesn't run this body, as noted in CLAUDE.md under the human
  body.

So the channel that matters is the one exploring least. That pointed at exploration on the feet's
target dims (`SUMO_NOISE_FEET`, train.py `_noise_feet`).

Pitfall: zeroing a channel removes everything it does, not just the part you suspected. A 10 cm
pull-back read at touchdown was part of an offset the stance phase depends on.

## Running A/Bs on this ladder: what we learned

Since 2026-12-28 a change goes in as a trial on the live run (`docs/trials.md`); the lessons below came from the
A/Bs that preceded it (their process: `git show 05f2e61:docs/ab_testing.md`) and still hold for any comparison.

- **Fix the decision rule before the results.** Every A/B here had a decide script written beforehand
  (`*_decide.py`) and a pipeline that promotes the winner and relaunches the ladder unattended
  (`runs/probe/open/*_ab_run.ps1`, built on `make_arm.py`).
- **Use a metric aimed at the question.** "ramp_easy" (ramp episodes at the gate's top but training's
  1.3 m/s^2) measured cruise speed without the gate's launch deciding it. Gate success sat near 0
  throughout and said nothing.
- **Two 5M arms of the same recipe differ a lot on rehearsed stages.** shikiri_rise swung 0.70 / 0.46
  between arms one A/B and 0.20 / 0.48 the next; goto_opponent 0.36 / 0.20. A change that only
  touches the run rung "winning" the other stages at p 0.001 was mostly that spread. Judge the
  rehearsed stages as a guard against harm, not as evidence for a run-rung change.
- **Training is deterministic from the same start.** The feet-noise A/B's control arm (F0) matched the noise-cap
  A/B's (N0) in every gate number: same snapshot, same recipe, same seeds. A control trained from the same start can be
  reused instead of trained again, and the spread above comes from any change setting off a chaotic divergence, not from
  seed noise.
- **One A/B at a time on the ladder** (since 2026-12-06 the queue, `scripts\ab_queue.py`, sees to that:
  `docs/ab_testing.md` (removed 2026-12-28 for `docs/trials.md`; `git show 05f2e61:docs/ab_testing.md`)). Every pipeline stops the ladder, copies the live run and later
  promotes into it, and each skips its promotion if it finds training running. Two at once (the
  noise-cap and feet-noise A/Bs, 2026-12-05) left one's verdict unapplied. Check
  `Get-Content runs\ladder.log -Tail 5` for a running A/B's NOTE first.
- **Hidden background, never an external window.** Closing an external PowerShell window killed a
  ladder worker once. Launch with `Start-Process -WindowStyle Hidden` (or the internal terminal), and
  write output to files.
- **An arm trains on the ladder's last `train` line** (`ab_queue.ladder_train_line`), dials included. After a rung's
  dial ranges change in ladder.py, that line is stale until the ladder has relaunched and trained a chunk: pass the new
  `--dials` in every arm's `args` (train.py keeps the last). 2026-12-07: lunge_label_run's arms trained the run's old
  ranges on a rescaled difficulty (asking ~2.7 m/s at ~3.4 m/s^2) for 3.8M steps before it showed (training success ~0).
- **The queue stops the ladder by command line** (`ladder_pids`: anything matching `ladder\.py`): name no wrapper
  script `*ladder.py`, or the runner kills its own parent and dies with it.
- **Probe on a copied snapshot** (`latest.zip`, its `_vecnormalize.pkl`, `rung_start.txt`).
  `latest.zip` changes under the ladder.

## Tools used

| question | tool |
|---|---|
| the gate's episodes as judged | `scripts\gate_replays.py --stage S --model Z` |
| stills of a moment | the viewer's `--clean --at= --view= --stamp --sheet` (CLAUDE.md, diagnosis stills) |
| several episodes side by side | `res://replay_grid.tscn -- --dir=` or `--replays=a,b,...` |
| asked targets | replay `reach` rows; `--reach=1` in the viewer shows them as ghosts |
| the gait's part vs the policy's | a live loop logging `t_center + target_offset` and the action's A_TARGETS offset |
| forcing a channel | `runs/probe/open/stride_force.py` (copy and change the drivers) |
| towed / helped episodes to watch | `runs/probe/open/towed_replays.py` |
| what limits a swing physically | `scripts\swing_check.py` (`--need`, `--rig`) |
| capacity and stuck units | `scripts\capacity_check.py` (`docs/capacity.md`) |
