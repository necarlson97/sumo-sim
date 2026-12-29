# Changing the live run: evolutionary operation, not serial A/Bs

Written 2026-12-28. This replaces the three-phase A/B process (`docs/ab_testing.md`, `scripts\ab_queue.py`) once the
A/Bs queued today have finished (see "Migration" at the bottom). Until then the queue runs as it is.

## Why change

The A/B queue trains its arms one after the other, on whatever code is on disk, with the ladder stopped, and after a
promotion holds the queue for a probation whose control is "the rollback point plus the old switches". So every other
training change waits: it can't land while arms train (the arms would see different code) or during probation (the
rollback point would stop being the control's future). One 5M arm is ~3 h at ~480 steps/s; an A/B with probation
holds everything for a day or more.

And the comparison answers less than it looks. Two questions hide in "is the change better?":

1. **Selection: which policy does the ladder continue from?** Two particular trained policies, compared on paired
   seeds: a precise, cheap answer. Promotion only needs this one.
2. **Attribution: does the change help in general?** Two recipes. The noise is the spread between training runs,
   which is large (two 5M arms of one recipe differ widely: `gait_exploration.md`), and one run per arm is a sample of
   one. No number of eval seeds fixes that.

The A/Bs answered (1) well and reported it as (2). Other fields with experiments too costly to run purely settled on
the same split:

- **Evolutionary Operation** (Box, 1957): the production line is never stopped to experiment; small deliberate changes
  run on the live process, evidence builds up cycle by cycle, each change small enough that a wrong one is cheap.
- **Statistical process control** (Shewhart, CUSUM, EWMA): watch a fixed measure against limits set beforehand and act
  on a shift, rather than testing each change.
- **Adaptive platform trials** (RECOVERY, I-SPY 2): arms share a control and stop early once clear; their lesson is
  to compare against **concurrent** controls only (a control from an earlier period is biased by drift).
- **Canary releases** (software): a change goes live, guardrails are watched, rollback is one step; **sequential
  tests** (mSPRT, always-valid p-values) allow continuous looks without inflating false alarms, and **CUPED** (Deng et
  al., 2013) removes per-unit noise using each unit's pre-change measure.
- **Population Based Training** (Jaderberg et al., 2017): concurrent runs, the weaker copying the stronger: selection,
  openly not attribution.

## The process

### Two ways in

- **Direct.** Most changes are code edits that land on the live run at the next save (`ab_queue.py restart-at-save`),
  with no switch. Each keeps a rollback point: the live snapshot (`latest.zip`, its `_vecnormalize.pkl`,
  `rung_start.txt`) at the save where it took effect, and its commit. The monitor (below) is its guard.
- **Fork.** A change risky enough to want a comparison (a body change, a new reward term others will build on) forks
  the live run into concurrent arms that differ only by the change's switch:
  - The arms train **at the same time**, each with half the worker processes (the same envs and samples per update,
    as game mode does), so together they commit and load the CPU about as one arm does now. The ladder makes the same
    progress as with serial arms: 6 h gives the winner 5M steps either way.
  - **Tweaks reach every arm.** Code edits made during a fork go to all arms at the same save step: the first arm to
    reach step N records the commit it restarts on, and the others restart on that same commit at N even if main has
    moved on. The arms then differ only by the switch, and the fork measures the change on today's code, the future
    the winner will face, interactions included.
  - **Decided by paired seeds on the fixed panel**, with a sequential rule written before the fork starts (a deadline
    and early stopping when the answer is clear), each arm's score adjusted by the fork's starting snapshot on the same
    seeds (CUPED: per-seed difficulty is a large share of the noise).
  - **The winner continues as the live run**, tweaks and all; the other arms are archived. Nothing is redone.
  - A fork may test several changes against one control (arms `c`, `x`, `y`, and `xy` when they may interact).
- **Behaviour check** (old phase 1, optional): before a fork, cheap run-only arms on the target episode type, scored by
  a measure that counts the behaviour even when the episode fails. Never promoted; it only filters out changes that
  don't bring about the behaviour at all.

### The monitor

A fixed eval panel (the same seeds and episode types every chunk) scores the live policy against the policy before
the most recent change on paired seeds. Its alarm is one-sided, with its false-alarm rate fixed beforehand, and
trend-aware: the run is meant to improve, so "worse than before the change" is the test, not a drop from a level. An
alarm means: revert the most recent changes and relaunch from their rollback point.

### Bake at decision: no switch outlives its decision

- A switch exists only while its fork runs. When a fork is decided, its switches are **baked in one commit**, tagged
  `bake: SUMO_X=V (fork NAME)`: the value made the code's, the env read, the losing branch and the `SWITCHES` entry
  deleted, goldens rewritten. A losing switch is deleted the same way.
- **The queue refuses to start a fork while any decided switch is unbaked**, and its status names what is due.
- **Undo after a bake comes from git**: `git revert` of the bake commit(s) and a relaunch from the rollback snapshot.
  Old runs replay from the commit in their `run_info.json`.
- **No audits and no repeat forks.** If a baked change falls under suspicion later, a one-off fork can test it with no
  switch: the control is HEAD, the variant HEAD with the bake reverted, both pinned to their commits, the branch
  deleted afterwards.
- **Experiment switches and tools are kept apart.** `ab_queue.SWITCHES` lists only switches of an open fork. Settings
  meant to stay (worker shape, where the dummies are) are arguments or config with a documented reason, not
  `$SUMO_*` switches in `switches.json`.

What this gives up: attribution lasts only while a fork runs. After the bake a change is part of the baseline. The
monitor still says whether the run got worse, which is what the ladder needs.

## The switches as of 2026-12-28

| Switch | Live value | Kind | What to do |
|---|---|---|---|
| `SUMO_BELT_LABEL_W` | unset (1) | open: A/B `belt_letgo` (running) | bake or delete when decided |
| `SUMO_BELT_LETGO_FLOOR` | unset (0) | open: A/B `belt_letgo` (running) | bake or delete when decided |
| `SUMO_STRIKE_PICK_GAP` | unset | open: A/B `strike_pick_gap` (queued) | bake or delete when decided |
| `SUMO_PULL_POWER` | unset | open: live item `pull_power` (queued) | bake or delete when judged |
| `SUMO_DRILL_HEAD_ALLOW` | 1.2 | bake debt: `head_scale_live` kept 2026-12-19 | bake 1.2 |
| `SUMO_DRILL_HEAD_SCALE` | 14 | bake debt: `head_scale_live` kept 2026-12-19 | bake 14 |
| `SUMO_LIFT_DROP` | 1 | bake debt: set by hand 2026-12-19, no A/B open | bake on |
| `SUMO_LIFT_REWARD` | 1 | bake debt: set by hand 2026-12-19, no A/B open | bake on |
| `SUMO_STRIKE_PAY_FULL` | 1 | bake debt: set by hand 2026-12-19, no A/B open | bake 1 |
| `SUMO_DUMMY_STILL` | `face,h` | bake debt: set by hand 2026-12-16, no A/B open | bake `face,h` |
| `SUMO_BELT_SIDE` | off | bake debt: lost `belt_side2_cost` / `belt_side4_cost` | delete the side grab (`sumo/belt_spots.py`, `Drills.belt_side`) |
| `SUMO_HIP_ABD_SHIFT` | off | bake debt: tried with the new body, never turned on | delete |
| `SUMO_STRIKE_STATUE` | off | bake debt: built 2026-12-19, never tested | delete (the user, 2026-12-28: git has it) |
| `SUMO_ENVS_PER_PROC` | 4 | tool (`envs_per_proc` kept 2026-12-11; only shapes worker processes) | a `train.py` argument, default 4; out of `switches.json` |
| `SUMO_DUMMY_DIR` | `runs\dummies\new_body` | tool (where B's dummies are; the code's default is the same folder) | keep the env override as a tool; drop it from `switches.json` and `SWITCHES` |
| `SUMO_GAIT_SET` | unset | tool (overrides gait parameters; its A/Bs all decided) | keep as a tool for gait work, or delete; out of `SWITCHES` |

Decided 2026-12-28: every switch on in the live run is baked as it is, with or without an A/B behind it; rollback is
git's job.

## Migration

**Precondition: the queue is empty.** Today that means `belt_letgo` (running), `strike_pick_gap` and
`pull_hands_pay` (queued) have finished, including any probation they start. Nothing below starts before then, and no
new A/B is queued in the meantime.

1. **Clear the bake debt** (table above): one bake commit per switch, goldens rewritten, the four open switches baked
   or deleted by their verdicts.
2. **Move the tools out**: `SUMO_ENVS_PER_PROC` to a `train.py` argument; `SUMO_DUMMY_DIR` and `SUMO_GAIT_SET` out
   of `SWITCHES` and `switches.json`, documented where they are read.
3. **Build the fork runner** in place of the A/B flow: concurrent arms with half the workers each, the
   restart-at-save request sent to every arm and held to one commit per save step, the winner continuing as the live
   run, sequential decision rules, the bake gate.
4. **Build the monitor**: the fixed panel each chunk, paired against the latest change's rollback point, the alarm's
   rate fixed beforehand.
5. **Remove the A/B code and docs**: the three phases, probation as it is now, `ARM_SERIAL`, the `*_decide.py`
   scripts, `docs/ab_testing.md`; and update CLAUDE.md, `docs/gait_exploration.md` and the memories that describe
   the queue.
