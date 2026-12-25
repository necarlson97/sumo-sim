# Training montage

For teaching: show what the wrestler could do at each point of its training by
asking any past policy to do any rung's task. "This is the policy just after it
learned to stand, asked to do the run rung's lunge."

## The scene

`res://training_montage.tscn` (`training_montage.gd`):

```powershell
& "F:\Program Files (x86)\SteamLibrary\steamapps\common\Godot Engine\godot.windows.opt.tools.64.exe" --screen 0 --path F:\godot\sumo-sim\godot_viewer res://training_montage.tscn -- --tick=passed_stand --task=run:lunge
```

- A row of round-cornered boxes along the bottom, one per ladder rung.
- **Bottom tick: the task.** It sits under a box, at one of that rung's episode types
  (`Stage.episode_types()`; "all" for a stage with one kind), and runs down into the border
  round the whole screen, whose tab names it.
- **Top tick: the policy.** A curve joins it to the bottom of wrestler A's body card, under which
  a label names it, its step count and the body it ran on. It sits in the gap before a box (the
  policy before it ever saw that rung), on the box's middle (halfway through it) or in the gap
  after (as it passed); born before the first box; an event (`humanized`, `new_body`) inside its
  rung's box at its milestone's `at`, named by its `label`. When the policy that passed a rung is the
  one the next rung started from (the usual case), the gap has one mark for both names; a
  detour gives a gap two (recover: passed harder_perturbed, then before recover, which started
  from drills_simple).
- Marks coloured by outcome (green pass, coral fail, hollow not recorded): under the boxes,
  how the chosen policy does at every task; over them, how every policy does at the chosen
  task. Sliding the top tick along a row of coral that turns green is the moment it learned.
- A "?" over the head, with "never heard: ...", from the moment the task moves an input this
  policy never saw move: one its layout lacks, one its normalizer saw constant (variance ~0),
  or the opponent for a policy trained without one (`FrozenPolicy.blind` feeds it zeros there).
  Not hearing the ask is a different failure from not managing it.
- Situations as chips under the task tab (typical, then the extremes, below), each with a dot
  for how the chosen policy does there; the marks follow the chosen situation (each task keeps
  its own).
- Keys: ← → task, Q E (or , .) policy, ↑ ↓ (or W S) situation, click a mark or chip to jump
  there, Space pause, R restart, `[ ]` speed, C the card, drag orbit, wheel zoom.
  `--tick=KEY --task=STAGE[:TYPE] --situation=N` start there; `--shot=F:\abs\out.png [--at=S]` saves a still; `--cards=none`.
- It re-reads the index every few seconds, so a batch being recorded fills in as it goes.

## Episodes are recorded ahead

`scripts/montage.py [--all | --screen [--seeds N] | --pick | --record] [--procs 4] [--only-stage S]
[--only-tick K] [--stale]` (docstring has the details) writes
`runs/montage/<wrestler>/<tick>/<stage>__<type>_s<seed>.json[.gz]` and `index.json`. Ticks with the
same weights share one folder (later names are aliases). Every cell runs at the gate's dials, no
hand-hold, the median body. Opponent rungs use the opponent the rung uses (`stages.find_policy`,
which moves while the ladder trains). It is idempotent: it records only what is missing; delete a
replay or a tick's folder to have it made again. Each replay's meta "montage" keeps its recipe
(policy, opponent and body hashes, A's tune, generator version), the "?" inputs and its asks.

### Situations: the extremes

Each task has a few **situations**, seeds every policy plays, so moving between policies still
shows the same situation: typical (seed 1, the first batch), then the hardest draws the rung hands
out at its gate dials. What counts as hard is `ASK_DIMS` per stage, read from outside the stage
by `Asks` (bigger = harder): the hardest shove and longest lean (`Pushes.push_log`, in body
weights), the fastest asked walk (`v_cmd`) and deepest asked crouch (`h_goal`), recover's tip and
its speed (`tip_drawn`, `tip_speed`) and press (`lean_w`), the run's target speed (`v_target`) and
the lunge's distance (`_x0`), goto_facing's goal distance, and for the opponent rungs, which draw
nothing at reset, the hardest contact B made (the touch block's force on A). stand and
shikiri_rise draw nothing, so they keep only typical.

1. `--screen`: each task's `--seeds` seeds (150) played once, no replays, by a **reference policy**
   that survives it (pushes come every 1-3 s, so a policy that falls at once never draws one):
   from the first batch's typical episode, one that passed it, the rung's own first, else the one
   that lasted longest. Kept in `screen/<stage>__<type>.json`.
2. `--pick`: per ask dimension (in `ASK_DIMS` order, skipped if it never varies), among the top tenth
   of the draws, the hardest the reference passed and the hardest it failed, so each extreme shows
   both; at most 4 past typical. Written to `situations.json` (label, seed, value, rank of N).
3. `--record`: every situation for every policy; past typical gzipped (~1 MB to ~0.15 MB),
   which the scene unzips itself (`decompress_dynamic`) into `load_replay_data`.

`--all` does the three in turn. A re-pick with new label wording keeps the same seeds.

First full batch, 2026-12-06: 28 distinct policies × 50 tasks = 1,400 episodes, ~25 min on 4
processes beside the ladder.

**Which body.** Wrestler A runs today on the human body (`body_tune.HUMAN`, since the
humanization of 2026-11-26 to 12-04). Every milestone so far was saved before it, and on the
human body they all fell within a second or two (4 passes in the first 636 cells). So a policy
saved before 2026-11-26 runs on `body_tune.PAST`, the body it learned on, which B already
uses for frozen policies: then passed_stand stands 4 of 4 and passed_drills_simple wins 2 of 4
pushes, against 0 on the human body. PAST is only the nearest kept body: the changes before it
still show (passed_walk_forward, from 2026-11-11, still falls walking). Accepted: once the ladder
and sumo work, a second wrestler climbs the whole ladder from scratch on a settled body, and its
history makes the final montage.

Since 2026-12-22 no old body is kept in the code for the montage (`body_tune.PAST` is gone):
`montage.py BODIES` names each tick's body era by when its policy was saved (`past` before
2026-11-26, `human` until the new body went on the ladder 2026-12-15 19:12, `new` since: girths,
cone limbs, ..., soft bellies and the belly's knee after), and records only ticks of the last
era; the others are listed as "not recorded here". Cells recorded before stay as they are, and
a policy from an older era that still needs cells is recorded from a throwaway checkout of an old
commit (`git worktree add --detach <scratch> <commit>`, `MILESTONES` and the model's relpath
pointed at the live repo, `runs/montage` a junction to the live one; record by `--only-tick`,
then rerun at HEAD so index.json is today's). On 2026-12-22 `humanized`, `mid_run` and
`passed_run` were recorded so from 55beba3 (the commit that recorded the first batch: body hash
`b597ea73e542`, the same as that batch's human-tune cells); `new_body` and `before_carry` and
later ticks record at HEAD on today's body. Which cells to redo after the next body change is
picked by hand (move their files aside), not tracked.

## Milestones (built)

`runs/milestones/<wrestler>/<kind>_<stage>/policy.zip` (+ `policy_vecnormalize.pkl`,
`milestone.json`: source, how it was found, steps, commit), `sumo/milestones.py`. Kinds:
`before` (before it ever saw the rung), `mid` (halfway), `passed` (what the gate passed).
Written once, never overwritten. Events (`milestones.EVENTS`, saved by hand, folder named by
the event alone, `stage` the rung it happened on, `at` its place in the box, `label`):
`humanized` (2026-12-03, the run rung's policy once the human schedule reached 1.0) and
`new_body` (`runs/median_run/best.zip`, the run rung's pass on the new body, 2026-12-16).

- `ladder.py` writes `before` at a rung's first fresh start and `passed` + `mid` at the pass
  (log-only: a failure never stops a climb). A ladder already running picks this up when
  it restarts; until then `scripts/milestones.py --extract` fills them in.
- `scripts/milestones.py [--extract [--dry]]` lists them, and fills in missing ones by
  following the line of folders that leads to today's policy. Rungs were re-run many times,
  some attempts thrown away and started again: a run folder's first checkpoint is written
  before the first update, so its weights are what it started from, and matching them finds
  the parent. Where a rung warm-started a new actor on the carried critic (walk_forward,
  walk_backward), only the critic matches, and the carried policy is the `before`.
  `passed` is what the next rung up first started from, so on the line `passed_N` is
  `before_{N+1}`.

First extraction, 2026-12-01: 39 milestones, 307 MB, every passed rung linked. Points to
know:

- stand has no `mid` (it kept no checkpoints) and no `before` (born: a fresh network,
  made by the driver on request).
- `passed_drills_simple` comes from after the recover detour, so it has trained recover:
  it is what drills_advanced really started from.
- recover is a detour (started from drills_simple, after goto_*): no rung above started
  from it, so its `passed` is the policy the ladder judges now.
- `mid_drills_simple` lies 83% of the way: that rung's middle checkpoints are gone.
- Only the folders' checkpoints make extraction possible. Prune them only after the rung's
  milestones exist.
