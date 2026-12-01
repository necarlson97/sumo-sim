# Training montage

For teaching: show what the wrestler could do at each point of its training by
asking any past policy to do any rung's task. "This is the policy just after it
learned to stand, asked to do the run rung's lunge."

## The scene (planned, not built)

- A row of round-cornered boxes along the bottom, one per ladder rung.
- **Bottom tick: the task.** It sits under a box, at one of that rung's episode types
  (`Stage.episode_types()`), and joins a border running round the whole screen: what is
  being asked.
- **Top tick: the policy.** A curved connector to the bottom of the wrestler's card. It sits
  in the gap before a box (the policy before it ever saw that rung), on top of the box's
  middle (halfway through it), or in the gap after (passed). Before the first box: born.
- A "?" over the wrestler's head when the task asks for a command input the policy has
  never had (a stand policy asked to walk: the walk command is zeros to it, `FrozenPolicy`'s
  layout map knows which inputs are missing). Not being able to hear the ask is a different
  thing from not being able to do it.
- Opponent rungs use the opponent the rung normally uses (`stages.find_policy`).
- One fixed seed per episode type, the same for every policy, so sliding the top tick
  shows each generation handling the same situation.

## Episodes are recorded ahead (planned)

About 40 policies × ~35 task slots ≈ 1,400 episodes at one seed, ~4-5 s each to record:
well under an hour on a few processes; ~0.5 GB of JSON (much less gzipped). The scene only
picks replays, so no Python at show time.

The driver (`scripts/montage.py`, to write) is idempotent: it lists what the scene wants
(milestone × stage × type × seed), what it can make (which milestones exist), and records what
is missing. Each replay keeps a recipe key in its meta: the policy file's hash, stage / type /
seed, a hash of the body (compiled model plus muscle and gait constants) and a generator
version. `--stale` lists replays made on another body than today's; delete a replay to have it
made again.

Every replay is recorded on today's body. Old policies trained on older bodies, so some will
look worse than they were. Accepted for now: once the ladder and sumo work, a second wrestler
climbs the whole ladder from scratch on a settled body, and its history makes the final
montage. Replaying old policies on their own bodies (a clone of the repo at each milestone's
commit) stays an option.

## Milestones (built)

`runs/milestones/<wrestler>/<kind>_<stage>/policy.zip` (+ `policy_vecnormalize.pkl`,
`milestone.json`: source, how it was found, steps, commit), `sumo/milestones.py`. Kinds:
`before` (before it ever saw the rung), `mid` (halfway), `passed` (what the gate passed).
Written once, never overwritten.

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
