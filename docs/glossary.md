# Glossary

The training words this project uses, and what each one means in the code. When a
word could mean two things, the one listed here is the one to use.

## The ladder

**Stage**: a *task*, as a class in `sumo/stages.py` (`Stand`, `WalkForward`,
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

**Gate**: the test a rung must pass to be done. It is the evaluation episodes'
**success** share against the rung's `gate`, plus any `metric` / `also`
conditions (`gate_ok`). Under body randomization it must hold on every eval body.
A passed rung writes `runs/<run>/PASSED`.

**Success**: what one evaluation episode counts as (`ladder.success`). This
depends on the stage:
- most stages: *survived* to the time limit (truncated, not terminated);
- `box_*`: finished the task without falling or going out;
- bout stages (`static_opponent`, `sumo`, `economy`): won.

**Track**: a *velocity-tracking score* for the walking stages, from -1 to 1 per
step: 1 = the commanded speed in the commanded direction, 0 = standing still,
below 0 = the wrong way. The gate averages it over each episode, then over
episodes. It is not a completion rate.

**Rehearsal**: a share of the parallel envs (`train.py --rehearse-frac`, 25%)
run earlier stages while a rung trains, so the policy doesn't forget them.

**Difficulty**: one number per rung, 0 to 1, that training adapts by itself
(`sumo/difficulty.py`, `train.py --dials`, `runs/<run>/difficulty.json`). Every
`window` (60) of the rung's own training episodes that began at the current
difficulty, their success share decides: at least the gate, +0.02; below half
the gate, -0.02, but never more than the **backslide** limit (0.2) under its
**high-water mark**; in between, hold. The gate is always judged with the
difficulty at 1, so the rung passes only there. (This follows OpenAI's Automatic
Domain Randomization and the terrain curricula of legged-robot training.)

**Dial**: one thing the difficulty turns, moved linearly through its range as
the difficulty goes 0 -> 1:
- **body** (every body-randomized rung, `BODY_DR`): the share of the league that
  body randomization draws from (0 = the median wrestler, 1 = everyone),
  0.5 -> 1. "Body difficulty" in `--body-difficulty` / `set_body_difficulty` is
  this dial's value.
- **push** (a rung's `difficulty=dict(push=(lo, hi))`): the strongest shove, the
  stage's `Pushes.push_scale` (each shove is still drawn anywhere below it),
  e.g. 0.4 -> 0.6. Push dials apply only to the rung's own stage, not rehearsals.

(Before adaptive difficulty, each dial was raised a notch per gate pass and kept
in `body_dr.json` / `push.json`, saying `level` / `scale` in older files. A run
with those files starts its difficulty from them.)

**Assist / aid**: training wheels that *fade out* over a rung's steps on a
fixed schedule, not a gate (`assist_level`, `aid_level`, `guide_scale` in
`Locomotion`). They are off in gate evaluations. Not a difficulty.

**Eval bodies**: the five fixed bodies the gate is judged on at a given body
difficulty (`roster.eval_bodies`): median, giant, tiny, tall_light, short_heavy.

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

**Stride**: two footsteps, one gait period. **Phase** means only the stride
phase (the gait clock in the command, `C_CLOCK`). Don't use it for parts of
training.

## Self-play

**Generation / champion**: in `sumo`, each chunk the learner plays the current
champion. If it scores well enough, it becomes the next champion,
`champions/gen_NNN.zip`. **Pool**: past policy snapshots used as opponents.

## Files in a run

**best.zip / latest.zip**: `latest` is the newest weights (where a chunk resumes
from). `best` is the highest mean *training return* on the rung's own stage (in
bout rungs, the current champion). It is not picked by the gate.

**PASSED**: the gate's numbers once the rung has passed.
