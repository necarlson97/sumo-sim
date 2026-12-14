# A noise-aware gate (built 2026-11-24)

Status: **built** (`sumo/gate.py`, `scripts/ladder.py` `gate_test` / `gate_verdict`). The
re-test (`confirm_gate`, `near_gate`, `RETEST_BAND`, `RETEST_EPISODES`) is gone. The first
batch is the rung's per-body count (10, or `eval_episodes`), then the totals double to
`gate.MAX_EPISODES` (80): 10, 20, 40, 80 or 20, 40, 80. Eval seeds are v3 (`EVAL_SEEDS`), so
best.json and the regression baselines are re-scored once. A chunk whose first batch is
already a decided miss runs no more episodes (the forward check still runs every chunk). Simulated with the real functions
(4000 trials, 5 bodies, gate 0.7): pass rates 1.00 / 0.94 / 0.53 / 0.05 / 0.00 at true
0.9 / 0.8 / 0.75 / 0.7 / one body 0.55, matching the table below. Logged as one line per
gate: each body's verdict, n and interval.

**Per-type floors (2026-12-14).** drills_advanced passed with every body's interval straddling
0.45 at the cap (point estimates 0.48-0.55) and strike and lift at 0 of ~47 each: the stratified
success let push (0.95) and own (0.94) carry them. Now every episode type also has its own floor,
`gate.TYPE_GATE`: the rung's own gate, so each drill must reach the rung's bar, not only their average
(a floor of 0.2 was tried first for an hour; a rung's `type_gate` sets a number, None turns it off), tested on its success
pooled over the bodies (per body a type gets only 6-16 of 80 episodes at nominal shares, too few to
decide anything), one-sided Wilson at z = Phi^-1(1 - alpha / n_types), decided like a body (an open
type runs another batch on every body, each from its own count; at the cap the point estimate).
The gate's episodes go to the types in turn by episode number (`ladder.gate_schedule`), so every
prefix is even and a type at 0 wins is a decided miss by 0/26 pooled, the 40-episode batch; success
still weighs the types at their nominal shares. Eval seeds v4 (`EVAL_SEEDS`). Logged after the
bodies as `type:<name> wins/n = p [lo,hi]`. Passed rungs are re-gated under it only when they come up
(a newer policy below): at their passes drills_simple's pull (0.45 vs 0.5), harder_perturbed's backward
(0.55) and still (0.70 vs 0.75), recover's catch_side (0.40) and pressed (0.50 vs 0.6) and run's lunge
(0.57 vs 0.6) were under their gates.

## The problem

The ladder already treats its evals as noisy in two places: forgetting (`lost_to`) and
the best.zip swap (`keep_best`) both use the paired difference beyond `PAIRED_Z`
standard errors (since 2026-11-20). The **gate** doesn't. `passes` / `gate_ok` compare a
point estimate per eval body with the threshold, and every body has to clear it. On 10
episodes per body (`BODY_DR["episodes"]`) that is about ±0.15 per body, and taking the
min over five bodies pulls the result low. `confirm_gate` patches this: a gate score in
`RETEST_BAND` (0.8-1.25) means a re-test on `RETEST_EPISODES` (40) per body, and the
re-test decides. That makes it a two-stage test with hand-tuned cut-offs.
`_episodes` already computes `success_se`, but nothing reads it.

How the current rule does at a 0.7 gate, 5 bodies (simulated, 4000 trials each; "eps" is
the mean episode count over all bodies):

| true success per body | passes | eps |
|---|---|---|
| all 0.9 | 0.99 | 167 |
| all 0.8 | 0.71 | 177 |
| all 0.75 | 0.30 | 150 |
| all 0.7 (exactly at the gate) | 0.05 | 118 |
| one 0.55, the rest 0.85 | 0.04 | 123 |
| all 0.6 | 0.00 | 64 |
| all 0.4 | 0.00 | 50 |

A policy that is clearly good (all 0.8) still misses 29% of its checks, and every miss
costs another chunk. A clearly good policy at 0.9 still gets re-tested most of the time:
the band's top is 1.25 × 0.7 = 0.875, so any body at 8/10 or less sends it to a re-test.

## Proposal: one sequential test for every gate

For each eval body (or the whole eval, if the rung isn't body-randomized), run episodes
in batches of **10, 10, 20, 40** (10, 20, 40, 80 in total). After each batch, compute
each gate number's interval:

- **success**: Wilson interval at a one-sided z of `Φ⁻¹(1 − α / n_bodies)`. The α is
  Bonferroni-split over the bodies because the gate needs all of them to pass.
- **metrics** (`metric`, `also`): a t interval on the per-episode values, at the same z.
  See "What has to change" below.

What a body's interval says:

- **Wholly above the threshold**: the body is decided as a pass and runs no more
  episodes.
- **Wholly below**: the body is decided as a miss, and so is the whole gate. Skip the
  other bodies.
- **Straddling at the cap** (80 episodes): fall back to the point estimate, as now. At
  that point the policy is within ~±0.1 of the line, and the error doesn't matter much.

Each rung can set **`gate_alpha`** (default 0.05). A loose gate gets a larger α, which
answers sooner. The cap (`GATE_MAX_EPISODES`) is the other knob: it sets how close to
the line the test stops caring.

Simulated the same way as the table above:

| true success per body | passes, α 0.05 | eps | passes, α 0.2 | eps |
|---|---|---|---|---|
| all 0.9 | 1.00 | 200 | 1.00 | 127 |
| all 0.8 | **0.95** | 349 | **0.91** | 283 |
| all 0.75 | 0.50 | 295 | 0.49 | 262 |
| all 0.7 | 0.06 | 165 | 0.05 | 151 |
| one 0.55, the rest 0.85 | **0.00** | 55 | 0.01 | 44 |
| all 0.6 | 0.00 | 69 | 0.00 | 58 |
| all 0.4 | 0.00 | 22 | 0.00 | 16 |

What changes:

- **Fewer missed passes.** All 0.8 goes from 71% to 91-95%. A missed pass costs a whole
  chunk of training, while the extra episodes cost ~1.2 s each (the current re-test is
  ~4 min for 200), so around 3 minutes on a borderline check.
- **Fewer weak bodies slipping through.** The one-weak-body case goes from 4% to about 0%.
- **No dearer far from the gate.** Most chunks are well short of the gate. The simulation
  stops those after 10 episodes on the first failing body (22 episodes against 50 now),
  but pairing needs the first batch on every body (see "What has to change" 3), which
  makes it 50, the same as now.
- **Exactly at the line, a coin flip either way.** That is the indifference zone the cap
  defines, and it's no worse than now.

The new rule replaces `passes` (where it decides), `confirm_gate`, `near_gate`,
`RETEST_BAND` and `RETEST_EPISODES`. The gate score and pundit score stay as they are,
reported from all the episodes that ran.

## What has to change

1. **Batches have to stack.** `type_schedule` groups episodes by type (all of type 1,
   then type 2, ...). So the first 10 of a 40-episode schedule aren't the 10-episode
   schedule, and the current re-test ("the same seeds and more") reassigns episode types
   to seeds. Instead, make each batch its own stratified `type_schedule(types, size)` on
   fresh seeds (`eval_seeds` offset by the episodes so far). That keeps every prefix of
   batches stratified, and every policy meets the same episodes in the same order.
2. **Store per-episode metric values** in `per_ep` (today it has only `ok`, `w`, `s`), so
   the metrics can get intervals, and `paired` could compare them later.
3. **Pair on the common prefix.** Two evals of one gate can now differ in length.
   `paired` (used by `lost_to` and `keep_best`) should compare each body's shared leading
   batches instead of returning None when the lengths differ. For that, the first batch
   always runs on every body, even after another body's miss. That's cheap (10 episodes
   each, in parallel; see 4), and every eval then shares at least that much. The early
   stop on a miss applies only from the second batch on, which raises the far-below-gate
   cost in the table from ~22 to ~50 episodes, the same as now.
4. **Run the bodies in parallel.** `evaluate` runs them one after another. Batches per
   body fit `_eval_many`'s process pool: run the first batch on every body in parallel,
   then the next batch on the bodies still undecided, and so on.
5. **Logging.** The `gate met narrowly ... re-tested` line becomes one line per gate:
   each body's verdict, n, and interval.
6. **Glossary.** Update **Gate** and drop the re-test wording. **Re-gate** and
   **regression** call the same function, so they follow along.

## Not changing

- The paired checks (`PAIRED_Z`, forgetting, best.zip). They already account for noise
  and answer a different question: "is A worse than B?", not "is A above the line?".
- The threshold values in `stages` / the rung table. Today's thresholds were set against
  a noisy rule, but by design a policy truly at the gate passes about half the time under
  both rules. The shift is in the tails, which is what we want.
- Adaptive difficulty. It reads training's success, not the gate eval.

## Open questions

- **Bonferroni or the exact joint rate?** With five bodies Bonferroni is close enough. A
  rung with many strata would want something better. (The per-type floors are pooled over the
  bodies, a separate Bonferroni family over the types.)
- **Gates on metrics only.** A rung with `gate: None` never passes now. Leave it that way.
- **Should the cap scale with the gate?** The Wilson half-width at 80 episodes is about
  0.07 at p 0.9 and about 0.10 at p 0.6, so a fixed cap is looser for low gates. That's
  probably fine.
- Validate on the ladder's logs before switching. Replay past gate evals' `per_ep` under
  both rules and see which passes would have moved, and by how many chunks.
