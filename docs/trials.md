# Changing training: trials

How a change to training (a reward term, a help, a dial, the dummy, the body, an observation block) goes in or
comes out, since 2026-12-28. Every change we aren't sure of is a **trial**: it goes on the live run behind a switch,
for a fixed number of ladder chunks, and a rule written beforehand says whether it helped, harmed, or did neither.
Harmed, the runner rolls it back, so the next trial starts clean; not harmed, the switch stays on and is set aside for
the session that asked, which bakes it, deletes it or extends it for another window. A switch lives only until then.

## What a trial can and can't tell you

A trial compares the live policy after the window with the live policy before it (the **rollback point**: the
snapshot the runner keeps when the switch goes on), on the same seeds. So it answers:

- **Does the live run carry on better with the change than without it?** Yes: two particular policies, paired seeds,
  precise. That is what deciding to keep a change needs.
- **Did it bring about the behaviour it was for?** Yes, if the rule measures that behaviour directly (below).
- **Did it hurt the rest?** Yes, as a guard on the rehearsed stages and the rung.

And it can't:

- **Say the change helps in general**, on another run or another rung. The noise there is the spread between training
  runs, and a trial is one run. A verdict is about this run.
- **Separate the change from the run's own drift.** No control trains alongside, so whatever ordinary training does in
  the window counts for the change. A helped test needs a bar training alone wouldn't clear in that time.
- **Pull apart two changes made in the same window.** Trials that touch the same thing queue behind each other
  (below), but code edits brought in by restart-at-save during a trial count toward its verdict too. Edits that don't
  touch what the trial measures are fine; an edit to the same behaviour waits, or becomes the next trial.
- **See small effects.** Variants flip 30-45% of paired seeds, so a 15-point difference needs ~128-150 paired seeds
  (`probe_stats.py` sizes it); 16 seeds only show ~35 points.

## Writing a trial

1. **The switch.** The change reads one `$SUMO_*` variable in the code it changes, off when unset, and the name goes
   in `ab_queue.SWITCHES` with a one-line comment. The comment beside the code says what it does and why (the probe
   that motivated it).
2. **The rule**, `probation.py` beside the spec, written before any results. It reads the results file
   (`sumo/ab.py`: `ab.load`, `ab.pooled`, `ab.flips`, `ab.paired`, `ab.worse`; rows `rollback` and `now`) and prints one
   JSON object with:
   - `keep`: not harmed (the runner keeps the live policy and the switch; `false` rolls both back);
   - `helped`: the behaviour cleared its bar (evidence for the session's choice, not an instruction to the runner);
   - `verdict` (`HARMED`, `HELPED` or `NOT HELPED`) and `why`, one line with the numbers.
3. **The spec**: `"phase": "live"`, the `switches`, `evals` (the rung and every rehearsed stage, for the guard),
   `probes` (scripts that write per-episode JSON, `{model}` and `{out}` filled in, run on both rows), and
   `"probation": {"chunks": N, "decide": "probation.py"}` (N 1 unless "How long a window" says otherwise, with its `"why"`), and `touches` (next section). `ab_queue.py check SPEC`
   validates it, `add SPEC` queues it.
4. **Tell whoever is waiting**: what the verdict will say and when (`ab_queue.py wait NAME --final`).

`runs/ab_queue/strike_pick_gap_trial/` and `runs/ab_queue/pull_power/` are worked examples.

### Trials side by side

Sessions queue their trials independently; the spec's `"touches"` says which can share the run. It lists what the
change acts on and what its rule measures: episode types (`"pull"`, `"strike"`, `"lift"`), a reward or help family,
`"body"`, `"obs"`, a rehearsed stage. Two open trials whose lists share no name run side by side, each with its own
window, rollback point and rule; a trial whose list overlaps an open trial's, or an earlier queued one's, waits for
it. A trial without `touches` overlaps everything and runs alone, and two-arm items (below) always do. Name an area
whenever the change could plausibly move it: a missed overlap mixes two verdicts, a spurious one only costs a wait.

Running beside each other, each trial is judged under today's switches with only its own taken back in the rollback
row, so the other's switch is on in both rows alike; the harm guard still sees the other's effect on the stages they
share, which is why anything that might show there belongs in `touches`. A trial rolled back (HARMED) discards the
chunks every other open trial trained since it went on, so their windows start again; one that went on after it gets
the restored policy as its rollback point. Trials start one at a time, each at the ladder's next checkpoint save (every 500k steps, ~15-20 min; `ab_queue.stop_at_save`: the ladder paused, its train.py stopped just after the save, the switches put on and the ladder relaunched on a fresh chunk, no steps lost), not after the running chunk ends (up to ~3.2 h; still the way when someone else holds `ladder_paused`). The window counts whole chunks from that relaunch.

The live viewer's training card shows each open trial on the run (`train_info.trial_bars`): its touches as chips, a butter
bar over its window and judging, the verdict's ETA and how many trials are queued (the list, and whom each waits for, in
its tooltip); after a verdict, a line in its colour until the switch is baked, deleted or extended. The gate block's head tags an
episode whose type a trial touches (`trial NAME`): its numbers may be moving with the switch.

### Which settings for which question

| Question | Measure | Episodes | Window |
|---|---|---|---|
| Does it bring about a behaviour (a swing close in, a pull that snaps, bent elbows)? | The behaviour itself, counted whether or not the episode then fails, on the target episode type, unhelped (`stroke_probe.py`, `lock_check.py`) | 100+ paired episodes, or per-stroke rates with a bootstrap over episodes | 1 chunk (below) |
| Does a failing type start winning? | That type's success, unhelped, gate dials (`pull_probe.py`) | 150+ paired episodes when the base rate is low | 1 chunk |
| Did it harm the rest? (every trial) | Rehearsed stages pooled at McNemar p < 0.01, the rung alone at p < 0.05, against the rollback point | The evals' own | The trial's |
| Is a body or cost change worth it on form alone? | The form measure (`body_audit.py`, `lock_check.py`), with the harm guard | As above | 2 chunks: a new regime falls more until it learns to catch itself |

- **Unhelped episodes only** for a helped test. A helped episode shows you the help, not what the policy learned.
- **A metric that can't be gamed**: a lunge into a fall isn't speed; a dive onto B isn't a lift.
- **A bar ordinary training won't clear alone** in the window: a minimum effect (+4 points, +0.05) as well as 2
  standard errors.
- **Longer windows cost nothing on the ladder** (it trains on either way) but hold back the next trial that
  touches the same thing. Pick the
  shortest window the behaviour needs.

### How long a window

**1 chunk by default.** A window over 1 chunk gives its reason in the spec (`"probation": {"chunks": 2, "why":
"..."}`; `ab_queue.py check` refuses one without). Measured 2026-12-30 over the 33 two-arm A/Bs (5-20M steps an arm,
the rung alone) and the first 6 trials:

- **Most changes did nothing measurable** (~20 of 33), and **the rest showed it early**: where an arm pulled ahead or
  fell behind, in training success or in the rung's difficulty, the gap was there by 1-2M of the rung's steps (about
  one chunk's share of the full recipe) and held or grew from there (self_segs_run2 +4 points by 2M and through 20M;
  launch_lunge, ik_cap, feet_noise, pow3_feet behind from the first 1M).
- **"Helps, but slowly" was not seen**: trackpow3 run to 10M changed nothing (+0.027 at 5M, +0.024 at 10M);
  self_segs_run to 10M stayed null, and its rerun passed by a fix to the inputs, not by running longer.
- **"Hurts first, then helps" came only from body, observation, control and noise changes**, and showed as a dip in
  the first chunk: new_body2 -7.6 points at 0-1M, -3.7, -0.8, +4.0 by 4-5M; elbow_swivel, leg_ik2, self_segs_cost,
  pow3_feet and feet_noise 4-12 points down at first, back to even by ~2M. Give those **2 chunks** up front.
- **The bigger risk is luck, not too few steps**: belt_side2 passed (+0.122); its cost phase harmed (p 0.0003); the
  replication on another seed leaned the other way, and the two pairs pooled were even. A longer window on one run
  doesn't fix that; a winner that matters is confirmed on fresh seeds (`probe_stats.py`).

**Extend** (`"extends"`) a NOT HELPED trial whose first window shows the dip-then-recover shape: behind or even, but
closing on the rollback point chunk by chunk. A flat null is deleted or baked on its own merits, not extended in hope.

## Verdicts

- **HARMED**: the runner archives the live run, puts the rollback point back and takes the switch off. The session
  that asked decides what next.
- **HELPED**: bake it in one commit, `bake: SUMO_X=V (trial NAME)`: the value becomes the code's, the environment read,
  the losing branch and the `SWITCHES` entry deleted, the goldens it changes rewritten (`tests/golden.py --update -k`),
  and the comment beside the code saying when and on what evidence. A later doubt is a `git revert` of that commit.
- **NOT HELPED** (not harmed, the bar not cleared): the switch stays on, set aside for the session that asked to talk
  over with the user (it may still be worth having: a small gain short of the bar, or a change the rest leans on).
  It chooses one:
  - **bake** it, as HELPED;
  - **delete** it: the switch comes off (`ab_queue.py switches SUMO_X=`) and its code is deleted in one commit; the
    live policy is kept. The idea is in git history;
  - **extend** it: a new trial with `"extends": "NAME"`, the same switches, its own window and rule, judged against
    the first trial's rollback point (so the verdict covers every chunk since the switch went on); it changes nothing
    on the ladder, and a HARMED verdict rolls back to that first point.

The runner only acts on `keep`. A set-aside switch doesn't hold the queue: later trials judge it on in both rows (it
is part of today's switches), and the card keeps its verdict line until it is baked, deleted or extended.

## The switches

`ab_queue.SWITCHES` lists only open trials' switches; `runs/ab_queue/switches.json` holds their live values
(`ab_queue.py switches [VAR=VALUE]`), which every process importing `sumo` and the ladder read. Settings meant to stay
are arguments or config, not switches: `train.py --envs-per-proc` (was `$SUMO_ENVS_PER_PROC`), `$SUMO_DUMMY_DIR` and
`$SUMO_GAIT_SET` (tools for other folders and gait work, read where they're used, not set by trials).

## When a trial isn't enough

Before-and-after can't judge a change the old policy can't be fairly compared against (a large body change, a new
observation the old policy never saw), or one whose effect would be lost in a window's drift. Then train the
alternatives side by side from the same snapshot and compare them on paired seeds. The queue's two-arm phases
(`"phase": "behaviour"` / `"cost"`) still do that, one arm after the other with the ladder stopped; use them only when
a trial can't answer, and say why in the spec.

## Why not A/B tests, and why not EVOP

Until 2026-12-28 every change went through a three-phase A/B (does it bring about the behaviour, what does it cost,
does it recover): arms trained one after the other with the ladder stopped, then a probation. Every other training
change waited, for a day or more, since anything landing mid-test would favour one arm. And the A/Bs answered less
than they seemed to: one run per arm compares two policies, not two recipes, so they settled which policy to continue
from and dressed it as "does the change help". A trial asks the first question directly and keeps the ladder moving.

Evolutionary Operation (Box, 1957) was the model considered next: deliberate small changes on the running process, in a
factorial pattern, each cycle carrying its own concurrent control. Trials share its spirit (never stop the line,
small changes, evidence built up as it runs) but not its design: we have one run and compare before with after, as a
staged rollout or a probation with a rule fixed in advance does. Concurrent controls would mean training a second run
alongside, which is what the two-arm phases above do when a trial can't answer.

The A/B process as it ran (`docs/ab_testing.md`) and the EVOP plan written on the way here (`docs/evop.md`) are in
commit 05f2e61; `git show 05f2e61:docs/ab_testing.md` reads the former.
