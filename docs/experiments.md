# Experiments tried and dropped

Ideas that were built, measured and rejected, so they aren't tried again blind.

## March-in-place gait (2026-11-15/16): the walker won

**Idea.** Replace the directional subconscious walk (`sumo/gait.py`: forward/back/
strafe velocities, `*_fwd`/`*_back` parameter sets, turn rate) with a march in
place driven by one *step effort* in [0, 1] (0 = stand, 1 = full stepping). The
gait took everything else from the body: stride, place and stance followed the
pelvis velocity low-passed with a time constant `v_tau`, not a commanded one, and
there was no turning. The hope was that a much simpler subconscious gait would make
the policy learn faster.

**Build.** A temporary `SUMO_GAIT=march` switch on a `march-gait` branch: the walk
command's size became the step effort (direction ignored), with its own parameter
file. It was tuned with `tune_gait.py` (a Latin-hypercube screen, then CMA-ES with
BIPOP restarts) for survival only, not for standing still. The search covered
28 parameters, every eval body and hip heights 1 / 0.9 / 0.8, over walk lab runs
at efforts 1, .5, .2 and 0, an effort ramp, and shoves of 0.15–0.3 body weight.
Bounds kept it human: period 0.63–1.2 s, lift ≥ 8 cm. The tuned set survived
234 of 243 runs (the seed set: 187). It ended with a 0.86 s period and 16 cm lift
(at the upper bound). Clearance scaled with effort: 11 / 6 / 3 cm at 1 / .5 / .2.
It drifted about 1 m per 5 s standing (0.1–0.7 m crouched), and `v_tau` came out
at 2.3 s.

**Test.** Both arms started from the same policy, with the walk outputs tied
into the step effort. Each trained 10M steps with the ladder's own flags for the
stage and got the ladder's gate eval (every dial at its top, 20 episodes per eval
body) every 2.5M. Cells are gate score / success / track:

| walk_perturbed (from its passed best.zip) | 0M | 2.5M | 5M | 7.5M | 10M |
|---|---|---|---|---|---|
| march s0 | 1.00/0.69/0.63 | 0.75/0.61/0.67 | 1.08/0.82/0.69 | 1.00/0.70/0.65 | 0.92/0.66/0.68 |
| march s1 | 1.00/0.69/0.63 | 1.08/0.79/0.68 | 1.08/0.72/0.70 | 1.00/0.65/0.68 | 1.00/0.74/0.70 |
| walk s0 | 1.08/0.83/0.70 | 0.92/0.68/0.71 | 1.00/0.68/0.72 | 0.92/0.68/0.73 | 0.92/0.64/0.68 |
| walk s1 | 1.08/0.83/0.70 | 0.75/0.69/0.74 | 0.92/0.70/0.72 | 0.58/0.61/0.73 | 0.92/0.68/0.70 |

| crouch_walk (from a mid-rung latest.zip, difficulty 0.78) | 0M | 2.5M | 5M | 7.5M | 10M |
|---|---|---|---|---|---|
| march | 0.92/0.58/0.49 | 0.75/0.58/0.57 | 1.08/0.69/0.58 | 0.83/0.62/0.57 | 0.50/0.48/0.58 |
| walk | 1.08/0.72/0.55 | 0.83/0.61/0.59 | 1.00/0.70/0.62 | 0.58/0.52/0.60 | 0.83/0.62/0.59 |

**Result.** On walk_perturbed it was a tie, within noise; that rung had already
plateaued, so it couldn't show learning speed. On crouch_walk, a rung still being
learned, the walker led:
- Its training difficulty reached the top (0.98) by 2.8M steps. The marcher was
  at 0.92 then and reached 1.0 only at about 7M.
- It tracked slightly better at every checkpoint after the start.
- Training speed was the same for both gaits (about 1,090 steps/s side by side),
  so the simpler gait doesn't train faster in wall-clock time either.

Verdict: no gain from the marcher, so the directional walker stays. The code
(march mode, tuned parameters, tuning space, the `march_ab.py` driver) is kept
only on the remote branch `march-gait` (commit 33ea735).

**Caveat.** crouch_walk had one effective run per arm. The seed 1 arms came out
bit-identical to seed 0 because `scripts/train.py` `load_init` drops `seed` when
it loads a checkpoint, and SB3 then re-seeds from the seed saved in it. So
`--seed` is ignored on any resumed run, ladder chunks included.

## Step effort apart from the walk command (2026-11-22): rhythm dropped, step tied

**Why.** In every drill the policy held a small *backward* walk command, never a
forward one, just to keep the gait stepping (catch steps). It walked wherever its lean
took it, so the command's sign meant nothing. Measured on unhelped hiki and oshi, the
command's sign agreed with the pelvis' motion on 21-23% of the steps where both moved.
That left a help or reward through the command with no lever.

**Build.** `SUMO_STEP` (wrestler.py `STEP_MODE`, action 36 `A_STEP`, gait.py's optional
5th input): a step effort that opens the gait's gate by itself, so the gate is
max(|cmd| / lift_gate, effort).
- **step** (`SUMO_STEP=1`): the walk command still sets direction and speed.
- **rhythm** (`SUMO_STEP=rhythm`, env.py `_rhythm`): the command is carried out as 0
  and its size becomes step effort, so the gait steps in place, aiming at standing.
  Unlike the march above, its placement aims at 0 m/s, not at the body's own velocity.
- Older policies widen with the new output at 0, so they behave the same until they
  learn to use it.

**Test.** `scripts/step_ab.py`: three arms from the same drills_simple latest.zip, 5M
steps each with the ladder's flags. Then `probe.py --unassisted`, 128 paired seeds
(5000-) per drill, wins (A fell):

| arm | hiki | oshi | hiki cmd back / step effort |
|---|---|---|---|
| walk (today's gait) | 14 (18) | 88 (19) | 99.5% of steps / - |
| step | 16 (11) | 87 (14) | 23% / 0.09 |
| rhythm | 8 (32) | 86 (17) | - / 0.02 |

- **Win rates.** step vs walk: hiki +10/-8 seeds (p 0.82), oshi +15/-16 (p 1.0).
  rhythm vs walk: hiki +4/-10 (p 0.18), oshi +17/-19.
- **Rhythm falls.** Rhythm fell in hiki nearly twice as often as walk. Its small gate
  eval dropped from 0.52 to 0.38 success between 2.5M and 5M.
- **The gate eval misled.** The 50-episode gate eval had step ahead at 0.8 vs 0.6;
  that was noise.

**Verdict.**
- **Rhythm is dropped.** As with the march, taking direction out of the gait costs
  balance.
- **Step ties on wins and falls less.** It moved its stepping onto the effort and let
  the command shrink, but the command still doesn't follow the motion (agrees 24%).
  Its value would be letting a help or a light command-agrees-with-motion term steer
  the command without switching off the stepping. That is untested.
