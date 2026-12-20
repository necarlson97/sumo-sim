# Glossary

The training words this project uses, and what each one means in the code. When a
word could mean two things, the one listed here is the one to use.

## The ladder

**Stage**: a *task*, as a class in `sumo/stages/` (`Stand`, `WalkForward`,
`Sumo`, ...). It sets up the scene, the command the policy sees, the reward, and
when an episode ends. It knows nothing about training.

**Rung**: one entry of `LADDER` in `scripts/ladder.py`: a stage plus a training
recipe (which stages to rehearse, chunk size, step budget, mirror weight,
difficulties) and its gate. Today each rung has its own stage, so a rung is named
after its stage, but they are different things: a second rung could train the
same stage with another recipe.

**Ladder**: the ordered list of rungs. **Curriculum** is the list of stages
(`CURRICULUM`).

**Ladder climb**: one invocation of `scripts/ladder.py`. It resumes at the first
unfinished rung and works up, rung by rung, until a rung runs out of steps or the
last one passes. Climbs can be stopped and resumed. `runs/ladder.log` records
every climb.

**Run**: one training lineage and its directory, `runs/<run>/` (or
`runs/_live/<run>/` while it is being trained; `sumo/run_dirs.py`). It holds the
checkpoints, `best.zip`, `latest.zip`, TensorBoard logs and the state files below.
A rung's run is named `<wrestler>_<stage>` (e.g. `median_walk_forward`). A run
doesn't need the ladder: `train.py --run-name X` trains outside it. An archived,
stopped run is renamed `runs/<run>_vN`.

**Chunk**: one `train.py` call within a rung (the rung's `chunk`, e.g. 5M steps),
continuing from the run's `latest.zip`. The gate is checked after every chunk.

**Gate**: the test a rung must pass to be done: the evaluation episodes'
**success** share against the rung's `gate`, plus any `metric` / `also`
conditions. Under body randomization it must hold on every eval body (the opponent: the default body, 1.80 m
130 kg, or with the rung's `gate_b` "own_size" one of the eval body's own size, drills_simple and
drills_advanced since 2026-12-17, `ladder.gate_opponents`). A sequential
test (`sumo/gate.py`, docs/gate_test.md, since 2026-11-24): each body's episodes run in
batches whose totals double (10, 20, 40, 80) until every gate number's interval is on one
side of its line, or the cap, where the point estimate decides (`ladder.gate_test`). Each
**episode type** must also clear the rung's gate on its own (`gate.TYPE_GATE`), pooled over the bodies,
tested the same way (since 2026-12-14). A passed rung writes `runs/<run>/PASSED`. (Not the gait's **engaged**, its name before
2026-11-22.)

**Success**: what one evaluation episode counts as (`ladder.success`). This
depends on the stage:
- most stages: *survived* to the time limit (truncated, not terminated);
- `recover`: survived its 6 s, from a start already off balance ("catch": set
  falling, its extrapolated centre of mass up to the `tip` dial x leg length past the
  soles; "catch_side": the same, sideways, its own type with its own difficulty;
  "angled": leaned up to the `angle` dial with hands and feet moved up to `reach`,
  let go from rest, or past difficulty 1 already tipping, up to the `release` dial;
  "pressed": a lean on the chest up to the `lean` dial x body weight;
  `sumo/recover.py`);
- `crouch_walk`: survived and held the asked-for hip height (mean height error at
  most `success_err`); `harder_perturbed` drops that and only asks it to survive;
- `goto_facing`: survived, never stalled (further than 0.3 m and not 0.1 m nearer over 3 s
  ends the episode), and settled on the spot (within 0.3 m, chest within 25° of the asked
  facing) by its deadline, 1.5 s + start distance / 0.5 m/s, then held there for at least
  90% of the rest (`task_ok`; until 2026-11-18: the hips' mean distance at most 0.3 m);
- `goto_opponent`: survived, and either put the opponent down or out (`win`), or reached them
  (touching) by its deadline, 1.5 s + starting gap / 0.5 m/s (`task_ok`; earlier on 2026-11-18:
  leaning on them, push >= 5% of its weight, for 80% of the rest; before that, over the last 3 s
  held a 0.85 m stand-off from them);
- `drills_simple`, `drills_advanced`: won by the asked-for strategy slot's play (`win`; "own" episodes: any win
  they didn't lose on their own), without falling or going out;
- `carry`: holding the stone dummy (A starts gripping it), held it off the clay (over 95% of its weight)
  within 0.2 m of the goal for 1.5 s, or, with the goal at the ring's edge, let it go out (`win`);
  dropped or fallen fails (`stages.Carry`);
- `mannequin_*` (retired): felled or pushed out the mannequin as commanded (`win`), without falling or going out;
- `box_*` (retired): finished the task without falling or going out;
- bout stages (`static_opponent`, `sumo`): won.

**Track**: a *velocity-tracking score* for the walking stages, from -1 to 1 per
step: 1 = the commanded speed in the commanded direction, 0 = standing still,
below 0 = the wrong way. The gate averages it over each episode, then over
episodes. It is not a completion rate.

**Rehearsal**: a share of the parallel envs (`train.py --rehearse-frac`, 25%)
run earlier stages while a rung trains, so the policy doesn't forget them. Each
rehearsal env draws one stage from the rung's list every episode, and runs it as at
the end of its own rung (training aids off, its curriculum finished). Which stages:
see the comment above `LADDER` in `scripts/ladder.py`. The **rehearsal teacher**
(`teacher.SlipTeacher`, `train.py --rehearse-teacher`, on for every rung;
`runs/<run>/rehearse_teacher.json`) shares the episodes out by how much each stage is
slipping: its success below its own high-water mark, plus the size of its learning
progress (Matiisen et al. 2017), within half to three times an even share.
**Rehearsing backward**: a rung the regression check finds **forgotten** gets a
`forgotten.json` in its run dir, and every rung above it adds it to its rehearsal
list until a later regression check finds it remembered (the file is removed). The
rehearsal teacher counts it slipping from its own policy's success, the level it once
had (`train.py --rehearse-remember`), not from its first scores in the run. The
training panel marks it ⚠ in the ladder climb and in the REHEARSAL MIX card.

**Worked on**, **lineage**: each run records which rungs its policy has trained on
(`runs/<run>/worked_on.json`: each one's difficulty then, 1.0 for a passed rung
without one, and its dials), where it came from, and a `seq` saying how new the policy
is. That lets a rung be added below rungs already trained (a **detour**):
- it starts from the newest policy on the ladder, not the rung below's, and inherits
  its worked-on list;
- it **rehearses forward**: every worked-on stage above it is rehearsed too, the
  unpassed ones at the difficulty they had got to, on 40% of the workers;
- its gate also asks that none of those is **forgotten** (success significantly
  under the starting policy's on the same episodes: see **Paired**;
  `runs/<run>/forward.json` has the curve).

Climbing back up, a passed rung is **re-gated** with the newer policy
(`runs/<run>/regate.json`). If that fails it is reopened and trained from the newer
policy, and an unpassed rung **adopts** it (its own kept as `latest_before_<stage>_N.zip`).
From scratch none of this happens: the newest policy is always the rung below's.

**Difficulty**: one number per rung, 0 to 1, that training adapts by itself
(`sumo/difficulty.py`, `train.py --dials`, `runs/<run>/difficulty.json`). Every
`window` (60) of the rung's own training episodes that began at the current
difficulty, their success share decides: at least 0.5 (`DIFFICULTY_UP` in
`ladder.py`, or the gate if lower), +0.02; below 0.25 (`DIFFICULTY_DOWN`), -0.02, but never more than the **backslide** limit (0.2) under its
**high-water mark**; in between, hold. These are training episodes (sampled
actions, at the difficulty they ran at), not the gate eval or the pundit score.
The gate is always judged with the difficulty at 1, so the rung passes only there.
Training may go past 1, to `DIFFICULTY_MAX` (1.5, `train.py --difficulty-max`):
a type that keeps passing at 1 trains harder than it is judged. Only the push
dial follows past 1 (`difficulty.OVERSHOOT`, along its line: harder_perturbed's
0.6 -> 0.8 reaches 0.9 at 1.5); the other dials stay at their top.
(Until 2026-11-17 the thresholds were the gate and half of it: 0.75 on
harder_perturbed, a mastery bar no episode type reached in 80M steps.) (This follows OpenAI's Automatic
Domain Randomization and the terrain curricula of legged-robot training.)

**Episode type**: one of the kinds of episode a stage mixes, each at a
*nominal share* (`Stage.episode_types`): the modes of a walking stage's
`mode_mix` (forward, backward, strafe, still) and, in `harder_perturbed`, shikiri
starts (`shikiri_share`, 0.25; the modes share the rest). A stage of one kind has
none. The last step's info names the episode's type (`ep_type`). On a stage with
episode types, each type has a **difficulty of its own** (`difficulty.TypedAdapter`):
its own episodes, `window` at a time, move it by the rule above, and each episode
runs at its type's dials (SumoEnv draws the type before the body), so a type the
policy has mastered keeps getting harder while one it struggles with stays easier.
The rung's difficulty is then the types' nominal-weighted mean (what the ladder
logs; rehearsal workers run at it). The gate still judges every type at 1.

**Strategy code** (`z`), **slot**: what a drill or bout asks the policy to play, a
one-hot over `env.STRAT_K` (8) slots at the end of the actor's inputs; all zero =
"your call", which every stage before the drills sees. **Named slots** (push,
strike, belt, dodge, pull, lift; until 2026-11-23 named for sumo styles: oshi, tsuppari,
yotsu, henka, hiki, tsuri, which still read as these through `strategies.LEGACY`) have a meaning, a shaping reward and a group of
finishes (`sumo/strategies.py`); the rest are free slots, unused until the
discriminator (`docs/strategies.md`). In the drills each slot (and "own", z = 0) is
an episode type.

**Henka**, **inashi**, **hiwaza**: a finish of the opponent's own (untouched: fumidashi,
koshikudake, tsukite) is a **hiwaza**, nobody's win, unless they first **got to me**: came level
with me, my start or where I stood in the last 0.5 s while I was off their line
(`SlotTracker.reached`, docs/strategies.md "Drill rungs"). After that it is a dodge: a **henka** if
they got to me at the tachiai, an **inashi** if later in the bout. Neither is a kimarite: the
finish keeps its own name.

**Teacher**: leans a rung's training toward the episode types it is behind on
(`sumo/teacher.py`, `train.py --teacher`, on for every ladder rung unless it sets
`teacher=False`; `runs/<run>/teacher.json`). Every 100 of the rung's own training
episodes, each type's share becomes its nominal share x (1 + 2 x how far its
success trails the nominal-weighted mean; a type ahead of the mean is cut the same way),
kept within half to twice the nominal share, moved halfway there. The success it goes
by is the ladder's latest eval of the rung's policy (unhelped, every dial at its top;
`runs/<run>/pundit_eval.json`, written after each eval and read at each chunk's start),
else the type's training success. A type that is failing in training and not improving
(success under 0.05, no learning progress) gets no boost and is left out of the mean.
Only sampling changes: rehearsal
workers, the difficulty, the gate and the pundit score all see the nominal shares.
The viewer's training panel charts the shares over the run (EPISODE MIX), and
live mode's number keys pick one episode type to watch (`Stage.goals()`).
On body-randomized rungs a second one, the **body teacher**, does the same for
wrestler A's size: the height x weight plane is split into **body regions**, one
per eval body (each size goes to the nearest: `roster.body_region`), at their
natural shares of the size draws (`roster.region_shares`: median ~56%, the other
four ~10-12% each), and its shares pick each training episode's region
(`runs/<run>/body_teacher.json`, the panel's BODY MIX).

**Learning rate**: on ladder rungs it adapts (`sumo/adaptive_lr.py`, `train.py
--kl-lr`, `KL_TARGET` 0.01 in `ladder.py`): after each PPO update, divided by 1.5
if the update's approximate KL was over twice the target, times 1.5 if under half,
within 1e-5 .. 1e-3, carried between chunks in `runs/<run>/lr.json`. Outside the
ladder, a fixed `--lr` (3e-4).

**Pundit score**: how good a policy is on its rung, unmoved by the difficulty or
the teacher: its gate eval's success (every dial at its top, each episode type
stratified at its nominal share, the same seeded episodes for every policy, mean
over the eval bodies), scaled down by the worst gate metric short of its
threshold (`ladder.pundit_score`), 0..1, logged after every chunk with its
standard error (`success_se`). On a rung with a difficulty, `best.zip` is the
policy with the highest pundit score, and a newer one replaces it only by a
significant margin (**Paired**).

**Paired**: two gate evals meet the same seeded episodes, so they are compared
episode by episode (`ladder.paired`): the success difference and its standard
error from the episodes where one won and the other lost. A difference counts
only beyond `PAIRED_Z` (2) standard errors, about 0.18 of success at 50
episodes on drills_simple; a smaller one is noise. Used for `best.zip` and for
**forgotten** (forward check, re-gate, regression; `ladder.lost_to`). Evals
keep each episode's outcome in `per_ep` for this.

**Dial**: one thing the difficulty turns, moved linearly through its range as
the difficulty goes 0 -> 1:
- **body** (every body-randomized rung, `BODY_DR`): the share of the league that
  body randomization draws from (0 = the median wrestler, 1 = everyone),
  0.5 -> 1. "Body difficulty" in `--body-difficulty` / `set_body_difficulty` is
  this dial's value.
- **push** (a rung's `difficulty=dict(push=(lo, hi))`): the strongest shove, the
  stage's `Pushes.push_scale` (each shove is still drawn anywhere below it),
  e.g. 0.4 -> 0.6. Push dials apply only to the rung's own stage, not rehearsals.
- **hand_hold** (`HAND_HOLD` in `ladder.py`, 1 -> -1): the rung's hand-hold (below).
- any other a stage takes (`Stage.DIALS`), e.g. crouch_walk's **depth** (the
  lowest height goal) and **low_start** (share of starts already at the goal
  height). A range may run downwards. Stage dials apply only to the rung's own stage.

**Hand-hold**: help that makes a rung's task easier early and fades as the
difficulty rises (`Stage.hand_hold`, a dial run 1 -> -1, so 1 = full help, and it
is gone by difficulty 0.5; the gate never has it). Each stage has its own kind:
crouch_walk blends the feet heights and pelvis pitch toward a crouch posture and
holds the hips near the asked height (training wheels plus a press), only as an
opening help (full for the first 1 s of an episode, gone by 2 s: `Stage.hh_time`,
`hh_fade`; other stages help all episode); goto_facing
gets a velocity hint (the velocity-command inputs ask for a walk at the spot, scaled
by the hand-hold); goto_opponent starts nearer the opponent, with its gaze blended
toward their head, and in a share of episodes equal to the hand-hold a spot inside
them as goto_facing's goal, with its facing command turned to them; the drills start nearer, with the pair shifted toward
the bales behind the opponent and a velocity hint at them (backward, for pull, once
touching), and in a share of episodes equal to the hand-hold the hands put all the way
onto their spots on the opponent (a part-way blend left them short); their `strength` dial, apart from the hand-hold, sets the opponent's
muscles, and `style` the strategy shaping; recover lowers gravity (to half at full help, its
dial run 2 -> 0, so full to difficulty 0.5 and gone at 1), so a fall plays out slower and a
late catch footstep still lands. Action help goes
through `Stage.hand_hold_prior` (blended in by `shape_action`; the policy's own
action stays `env.raw_action`).

**Helped imitation**: PPO credits the policy's own sampled action, which a drill's arm
help overrides, so helped wins alone taught the move nothing (helped pull won 35 of 48,
unhelped 4). On helped steps of a help declared "imitate" (`Stage.action_help`: pull;
drills_advanced's belt, strike, lift too), `train.py --imitate`
(the rung's `imitate`) adds a term pulling the policy's mean action toward what the help
did (arms, and the walk command and hips it steered through the velocity hint and asked
height), from the inputs an unhelped episode shows (no hint, the unhelped height ask),
each update no more than a quarter of the action noise's std from where it was
(`symmetric_ppo.IMITATE_STEP`). TensorBoard: `train/imitate`, `imitate_share`, `imitate_gap`.
Every action help is declared "imitate", "blend" or "unimitated: why"; ladder.py and
train.py refuse an imitated help without `imitate`, and `scripts/help_check.py` audits them.
Rules and how to write one: `docs/hand_holds.md`.

(Before adaptive difficulty, each dial was raised a notch per gate pass and kept
in `body_dr.json` / `push.json`, saying `level` / `scale` in older files. A run
with those files starts its difficulty from them.)

**Aid / assist**: the aid is strafe's pull along the command, which *fades out* over
the rung's steps on a fixed schedule, not a gate (`aid_level` in `Locomotion`; `guide_scale`
is the run's). It is off in gate evaluations. Not a difficulty. The assist (`Locomotion.assist`,
training wheels on the pelvis) now comes only with crouch_walk's hand-hold (its
`assist_level`); the walk rungs' own fading ramp of it was never on and went 2026-11-24. Don't use
the training wheels, or any spring on the body, for new help: the wrestler hangs on it
(docs/hand_holds.md "Don't: springs on the body").

**Eval bodies**: the five fixed bodies the gate is judged on at a given body
difficulty (`roster.eval_bodies`): median, giant, tiny, tall_light, short_heavy.
Each has its own fixed seeds (`ladder.eval_seeds`), so the bodies meet different
shoves; with shared seeds (before 2026-11-17) an episode type was a few scenarios
repeated on every body. `best.json` notes the seeding (`EVAL_SEEDS`), and a best
scored on another is re-scored before it is compared.

## Time

**Episode**: one go from `reset()` until it is terminated (fell, finished,
lost) or truncated (time limit). A **bout** is an episode of a bout stage.

**Step**: one policy decision, `env.step(action)`: `frame_skip` (4) physics
steps, 1/50 s. A 30 s episode is about 1500 steps. Budgets such as `chunk`,
`max_steps`, `--steps` and "rung steps" (a ramp's `(2e6, 20e6)`) count steps
summed over all parallel envs, i.e. SB3 timesteps. Use "physics step" for
MuJoCo's own `mj_step`.

**Footstep**: a foot lifting and landing (`footstep_reward`, `footstep_min`,
the footstep generator in `sumo/gait.py`). Never just "step".

**Engaged**: how far the gait generator is running its footsteps (clock, lift, sway and
helpers), 0..1 (`Gait.info["engaged"]`, the last observation input): the walk command's size
against `lift_full`. A separate **march** action (36) that engaged it apart from the command,
and the **sprint** (37) that asked for a run, were removed 2026-11-24 (docs/locomotion.md):
speed is the forward walk command alone, past +1 a jog (`Gait.jog`, the **jog share**).

**Catch footstep**: a footstep that stops a fall, landing where the XCoM will be
(recover's planned one: `recover.FootstepPlan`, the `footstep_plan` /
`footstep_bonus` terms). Its foot is the **swing foot** while it is in the air.

**Stride**: two footsteps, one gait period. **Phase** means only the stride
phase (the gait clock in the command, `C_CLOCK`). Don't use it for parts of
training.

**Sim keys**: what the league sim numbers its events by: basho N, day D (playoffs
are day 16, 17, ...), the Kth bout that day (its index, 0-based). Never changed
after the fact.

**Canon time**: when something happened in the league's story: a date (year 0 is
the league's first, negative years before it) and a slot within the day. It is
not stored with events: the hand-edited `data/canon/calendar.json` maps sim keys
to it (`sumo/canon_time.py`, `godot_viewer/canon_time.gd`), so moving, omitting
or reordering basho, days and bouts is an edit there. An **instant** is (day
number, slot); a query "at" an instant counts only what happened strictly before
it.

**Measurements**: a bout's sparse record of what its bodies went through
(`sumo/measure.py`), on its replay's first line and in its honbasho bout entry.
The only stored source for injuries and marks.

**Condition**: an injury, bruise, rash, clay mark, ... as a definition in
`data/canon/conditions.json`, derived from measurements whenever asked (never
stored). An **onset** is one condition starting in one bout; it is **active** until
its end day.

## Self-play

**Generation / champion**: in `sumo`, each chunk the learner plays the current
champion. If it scores well enough, it becomes the next champion,
`champions/gen_NNN.zip`. **Pool**: past policy snapshots used as opponents.

## Traits

**Tag**: a trait in `data/tags/` (a height or weight bucket, a special tag like
Sweaty, or handedness). **Independent effect**: what a tag means, set by hand.
**Dependent effect**: its secondary effect on another stat, which the Tinkerer tunes
within its range (`docs/tag_effects.md`).

**Tag Tinkerer**: `sumo/tinkerer.py`, which keeps tags close to even during the
`sumo` rung. A **tinker round** (after each chunk) is a batch of bouts between random
tagged test wrestlers and one regression that moves each dependent value. A **WALL**
is a dependent pinned at an end of its range for several rounds. **Frozen**: no more
rounds (from when the sumo rung passes; `scripts/tinker.py --unfreeze`).

## Files in a run

**best.zip / latest.zip**: `latest` is the newest weights (where a chunk resumes
from). `best` is the highest mean *training return* on the rung's own stage (in
bout rungs, the current champion). On a rung with a difficulty it is picked by
the pundit score instead, after each chunk, kept in `best.json`: `latest` takes
over only if its pundit score is higher by more than `PAIRED_Z` paired standard
errors (**Paired**); training return would favour the stretches where the
difficulty had slid back.

**regression.json**: after a rung passes, its `best.zip` is run through every
earlier rung's gate, log-only (`ladder.py --regress STAGE` runs it by hand).

**PASSED**: the gate's numbers once the rung has passed.
