# A/B testing a training change: three phases

**Being replaced** (2026-12-28) by `docs/evop.md`: concurrent forks, bake at decision, a monitor. This process
runs until the A/Bs queued today have finished, then its code and this file go.

Written 2026-12-06. Every A/B so far was one round: two 5M arms trained with the ladder's full recipe
(rehearsals, anchor, teacher), then the gates on every stage, then a rule mixing the target metric with
"no stage significantly worse". That one round tried to answer three questions at once, and could
answer none of them well:

- **The target behaviour got a minority of the budget.** With `--rehearse-frac 0.4`, 40% of the arm's
  steps went to other stages, and the eval spread its episodes over ten stages too.
- **The rehearsal numbers were mostly noise.** Two 5M arms of the same recipe differ widely on
  rehearsed stages (`gait_exploration.md` "Running A/Bs on this ladder"). Training is deterministic,
  so any change sets off a chaotic divergence there, whatever it does.
- **A change that asks for something new costs falls at first.** A policy pushed into a new regime
  (faster, a new posture) falls more until it learns to catch itself there. After 5M steps, "more
  falls" can't tell a change that hurts from one that hasn't settled yet.

So split it into three phases, each with its own question, budget and rule. Write every phase's rule
down before its results, as before (a `*_decide.py`).

## Phase 1: does it bring about the behaviour?

- **Train for the target only.** Both arms drop rehearsals and the anchor (`strip_rehearse.py`), so
  every step goes to the rung's own episodes. If the change touches one episode type, both arms can
  train on that type alone too. The control arm always gets the same recipe as the variant, so the
  comparison stays fair.
- **Evaluate the target only, with many seeds.** Use all the eval budget on the episode type the change
  aims at (e.g. ramp_easy), ~128+ paired seeds, not ten stages at 30 each.
- **Measure the behaviour, not success.** Pick a metric that counts the behaviour whether or not the
  episode then fails: speed reached before a fall or the end, stride rate, elbow bend. "Faster but
  falls more" is a pass here, not a mixed result. The metric must not be easy to game: a forward lunge
  into a fall isn't speed.
- **Unhelped episodes only.** A helped episode shows you the help, not what the policy learned. The
  towed-ramp A/B (`experiments.md`, 2026-12-05) went 2 m/s while towed, but its unhelped hold was flat
  (0.704 vs 0.695 x the top). Read unhelped episodes from partway through the chunk, once the help has
  faded, not only the gate at the end.
- **Never promoted.** Run-only arms have forgotten rehearsals, so they're never promoted. A pass sends
  the change to phase 2. A fail is the result: the change doesn't bring about the behaviour, and a
  longer run won't fix that.

## Phase 2: what does it cost the rest?

- Arms on the ladder's full recipe (rehearsals on), from the live run as it stands.
- The rule only guards against harm: the rehearsed stages pooled not significantly worse
  (McNemar), with thresholds wide enough for the arm-to-arm spread. Read phase 1's behaviour metric
  again here to check it survives with rehearsals on.
- Falls on the target episode type are expected in this phase. They aren't a reason to fail the
  change, unless they are wiping out the behaviour metric.
- A pass promotes the change, on probation (phase 3).

## Phase 3: does it recover?

- **Promote with a rollback point.** Keep the live run's snapshot from before the change
  (`latest.zip`, its `_vecnormalize.pkl`, `rung_start.txt`), and let the ladder train on with the change.
  Training is deterministic from the same start, so the rollback point plus the old switches is the
  control's future too. No control needs training alongside.
- **A deadline and a trend, fixed beforehand.** For example: by chunk N, the target episode type's
  falls are back within X of the rollback point's, and the behaviour metric is still ahead of it,
  paired seeds against the rollback snapshot. Without a deadline, "it'll recover with more training"
  can never be shown wrong.
- **Fail: roll back.** Archive the live run (`_vN` and a NOTE in ladder.log, as usual), put the
  rollback point back as the live run, and restore the old switches.
- The cost is ladder time spent on a change that may be rolled back. Phase 1 is cheap and should rule
  most ideas out before they get here.

## The queue: `scripts\ab_queue.py`

A/Bs are queued and run one after another on the ladder's live run (the module docstring has the spec
format and every command). Any session can queue one and wait for its own result; the runner takes
them in order, stops the ladder (after its chunk, by default), trains the arms, evaluates, runs the
decide script, promotes or not, and relaunches the ladder when the queue is empty.

```powershell
.venv\Scripts\python.exe scripts\ab_queue.py check F:\path\elbow\spec.json
.venv\Scripts\python.exe scripts\ab_queue.py add F:\path\elbow\spec.json
.venv\Scripts\python.exe scripts\ab_queue.py status
.venv\Scripts\python.exe scripts\ab_queue.py wait elbow45
```

`add` starts the runner if none is up (detached, log in `runs/ab_queue/runner.log`). A session that
wants to hear the verdict runs `wait NAME` in the background: it exits when the A/B is decided
(`--final`: once its probation is judged), printing status.json. `run --dry` prints what the next A/B
would do (train lines, switches, evals) without touching anything.

The arms train one after the other, in the spec's order (`ARM_SERIAL`, since 2026-12-18): two side by side
ran at ~239 steps/s each against ~481 for one alone (the CPU is the limit), so nothing finished sooner, while each
arm commits ~22 GB and two of them beside Godot ran Windows out of commit (soft_belly2's arms both died at
01:21 on 12-18, "low virtual memory" in the System log). Training counts steps, so the order changes no result.

An arm whose train.py crashes is run again from its own `latest.zip` (saved every 500k steps) for the
steps it has left, before the next arm starts (`ARM_RETRIES` 2 times, a NOTE in ladder.log each, the
log appended to `train_<arm>.txt`, status.json "resumed"); only if it saved past its last start, so an
error that recurs at startup still fails the A/B. One that exits with an error after saving all its
steps (dying at close) counts as trained. Before 2026-12-17 a crash failed the A/B and threw away both
arms (rollout workers dying in ntdll, 0xc000070a; their stacks now go to `<arm>/hang/worker_<pid>.txt`).

A phase-1 spec can train on a past rung rather than the ladder's (`"from_run": {"stage": "run", "dir":
"runs/median_run", "drop": ["difficulty.json"]}`: that stage's last train line, arms from that folder's
policy, `drop` restarting its curriculum at `--difficulty`); it can never promote. The runner loads
`ab_queue.py` once and keeps that code until the queue empties, so a spec using a new option must not be
queued behind a runner started before the option existed: it would run the spec with the old code.

A failed A/B counts as having stopped the ladder, so the runner relaunches it once the queue empties (before
2026-12-18 one that stopped it and then failed left it idle: 4 h after soft_belly). A change can also go on probation
without arms (`soft_belly_live`, 2026-12-18): a status.json in state "probation" with its rollback snapshot, when the
user promotes a change on other grounds. Since 2026-12-19 that is queued like an A/B: a spec with `"phase": "live"`,
its `switches` and a `probation` (`evals`, no arms, no `decide`; `head_scale_live`) waits its turn, then goes on after
the ladder's running chunk with the live run copied as the rollback point, and the runner judges it after its chunks.
`add --when-idle` waits for the queue and its runner to finish first (a running runner keeps the code it started with,
so it couldn't run a spec using a newer option).

Why one at a time, in order, and not in parallel:
- **CPU.** Two A/Bs at once each take twice as long; nothing finishes sooner.
- **Promotion.** Each A/B starts from the live run as the one before left it, so a later A/B tests its
  change on top of an earlier winner. Two started from the same run would each promote over the other.
- **Probation blocks the queue.** While a promoted change is on probation, the queue waits: an A/B
  run on top of it would be built on a change that may still be rolled back.

**Switches live in one file, `runs/ab_queue/switches.json`.** `ladder_switches.ps1` reads it (through
`ab_queue.py switches --env`), every arm starts from it plus its own changes, a promotion writes the
winner's switches into it, and a rollback takes this A/B's changes back out. Change it by hand with
`ab_queue.py switches VAR=VALUE` (empty value: off); `switches_history.jsonl` has every change. A
switch the queue doesn't know (not in `ab_queue.SWITCHES`) is refused: add it there
first. The A/B pipelines in `runs/probe/open/` still edit the old way; the runner waits while one runs,
but don't start new ones.

### A spec and its rules

A phase 1 spec, with its phase 2 queued on a pass:

```json
{"name": "elbow45", "phase": "behaviour", "stage": "run",
 "question": "does a free elbow up to 45 deg bend the elbows while running?",
 "control": "c", "arms": {"c": {}, "e": {"switches": {"SUMO_ELBOW_BEND": "45"}}},
 "steps": 5000000,
 "evals": [{"name": "run", "stage": "run", "episodes": 30}],
 "probes": [{"name": "lock", "cmd": ["scripts/lock_check.py", "--model", "{model}", "--stages", "run",
             "--n", "20", "--procs", "4", "--json", "{out}"]}],
 "decide": "decide.py", "next": "cost.json"}
```

`cost.json` is the same with `"phase": "cost"`, the full set of evals (every rehearsed stage), its own
decide script, and `"probation": {"chunks": 4, "decide": "probation.py"}`. Its evals are the ones the
probation re-runs, unless it lists its own.

A decide script gets `results.json` and prints one JSON object. Rows are `start`, then the arms
(probation: `rollback` and `now`). `sumo/ab.py` has the paired statistics:

```python
import json, sys
sys.path.insert(0, r"F:\godot\sumo-sim")
from sumo import ab
r = ab.load(sys.argv[1])
bend = {a: r["probes"]["lock"][a][0]["elbow"]["angle_med"] for a in ("c", "e")}   # lock_check's run row
win = bend["e"] - bend["c"] >= 8.0
print(json.dumps({"winner": "e" if win else "c", "why": "bent 8 deg more" if win else "not bent more",
                  "bend": bend}))
```

Phase 2's rule: `ab.pooled(r, "e", "c", skip=("ramp_easy",))` and `ab.worse(...)` for the harm
guard. Probation's: `ab.flips(r, "run", "now", "rollback")` and `{"keep": ..., "why": ...}`. Per-episode
behaviour numbers (not just success) are `ab.values(r, ev, row, key)`: `"ok"` or any of the stage's
per-episode gate numbers (`per_ep["m"]`: track, face_hips, ...). A metric the gate doesn't keep per
episode needs a probe.

## Arms and seeds

- Sizing, as `probe_stats.py`: variants flip 30-45% of seeds, so a 15-point difference needs ~128-150
  paired seeds. Confirm a winner on fresh seeds if several variants were tried on the same ones.
- One A/B at a time on the ladder (see "Running A/Bs on this ladder" in `gait_exploration.md` for why
  and the other lessons).
