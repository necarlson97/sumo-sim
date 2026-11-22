# Writing a hand-hold

A hand-hold (`docs/glossary.md`) makes a rung's task easier early and fades with the
difficulty dial `hand_hold` (1 → -1: full at difficulty 0, gone by 0.5, never at the
gate). This page is the rule book for writing one so that the policy really learns
from it. `docs/rl_techniques.md` §5 lists the hand-holds there are.

## The trap: helped wins teach nothing

PPO's update is built on the log-probability of the action the policy **sampled**
(`env.raw_action`), weighted by how much better than expected the outcome was.
If a helper replaces some of that action before the physics sees it, the outcome no
longer depends on what the policy sampled in those dims. Their advantage is
uncorrelated with the sample: on average no gradient, just noise. However often
the helped episodes win, the overridden actions learn nothing from the wins.

Measured 2026-11-21 on drills_simple: helped hiki won 35 of 48, unhelped hiki 4 of
48, and hiki's difficulty sat at 0.3 for 7M steps. The policy had learned "the help
wins", not the move.

What does still learn in a helped episode:
- dims the helper left alone get correct credit (e.g. the legs, given good arms);
- a **blend** `(1-k)·policy + k·help` still gives the policy's sample `1-k` of the
  say, so it learns, more slowly, and fully once the dial takes `k` to 0. That's how
  crouch_walk passed with its hip-height help.

So a help that overrides **all the way** needs a second channel: **imitation**.

## Imitation

On every helped step of an imitated help, the stage leaves a target (`Stage.imitation`):
the help's action on the dims it set (`mask`), and the inputs an unhelped episode
would show where the help put cues. `train.py --imitate W` (the rung's `imitate`) adds
`W · |policy mean − target|²` over the masked dims to the PPO loss
(`symmetric_ppo.set_imitate`), with a trust region: each update moves the mean at
most `IMITATE_STEP` (¼) of the action noise's std toward the target. This is the
auxiliary behaviour-cloning term of DAPG (Rajeswaran et al. 2018) and DQfD (Hester
et al. 2018), and kickstarting's (Schmitt et al. 2018), restricted to the helped steps.

Two rules for the target:
1. **Learn from inputs the policy will have.** If the help also steers through an
   input (a velocity hint in the command block, an asked-for hip height), the target
   re-expresses the action for the unhelped input and swaps that input back into the
   observation (`inputs`), so the policy doesn't learn to wait for the hint. Drills
   does this for the walk command and the hips (`Drills.imitation`).
2. **Imitate only what the help set.** The mask is the help's dims; the rest stays PPO's.

And two for the help itself:
3. **The opponent is the same, helped or not.** The help acts for A; it doesn't change
   what B does. A help that also makes B easier (weaker, charging) teaches a move that
   works only on that B. If the episode type needs a particular dummy, give it that dummy
   in every episode of the type (hiki's overcommitting B: `Drills.overcommit_always`).
   Until 2026-11-22 only helped hiki weakened B. The help won 29 of 48 against that B
   and 2 of 48 against one that never weakens, so the helped wins were the weak B's.
4. **Choose by what the policy can see.** Where the help's response depends on the
   situation (hiki: B walking in or standing), the script picks it from observable state
   (B's measured motion, `Drills._b_coming`), not from the drawn type or other hidden
   state, so its target is a function of the observation the policy learns from.

## The declaration: `Stage.action_help`

Every stage says, per episode type (`"*"` for any), what its action help is:

| kind | meaning | needs |
|---|---|---|
| `"imitate"` | overridden, imitated | the rung's `imitate` (train.py `--imitate`) |
| `"blend"` | `(1-k)` blend fading with the dial | nothing (it still learns, slower) |
| `"unimitated: WHY"` | overridden, deliberately not imitated | the reason, with its evidence |

Today:

| stage | type | help | kind |
|---|---|---|---|
| crouch_walk, harder_perturbed | all | hip height toward the asked-for height | blend |
| goto_opponent, goto_gaze | all | gaze toward their head / the point | blend |
| recover | all | none on the action (lowered gravity) | – |
| drills_simple | hiki | arms (targets, effort, grip), walk + hips via hint | imitate |
| drills_simple | oshi, own | none on the action (`no_arm_help_types`; see below) | – |
| drills_advanced | as drills_simple, plus yotsu, tsuppari, tsuri | arms (+ tsuri's hips, pelvis) | imitate |
| drills_advanced | henka, hiki_still | none on the action (hiki_still: no help tried wins it yet) | – |

Help that isn't on the action needs no declaration, as PPO's credit is right there:
forces on the body (training wheels, `assist`), an easier world (recover's lower
gravity, nearer starts), and input hints (but see rule 1 if a hint ends up in an
imitation target).

## The guards

- **`ladder.py`** checks every rung at start (`stages.help_problems`): a stage
  declaring an `"imitate"` help on a rung with a `hand_hold` dial and no `imitate`
  stops the ladder before anything trains. So does a declaration that isn't one of
  the three kinds.
- **`train.py`** runs the same check (pass `--allow-unimitated` for an A/B of the
  imitation itself).
- **`scripts/help_check.py`** (audit) runs every stage that has action help at
  hand-hold 1 and 0.5, each episode type, and fails on a step that changed the
  policy's action without going through `Stage.apply_help`, on an undeclared type,
  an imitated help whose target doesn't cover what it changed, or a "blend" that
  took over all the way. Run it after writing or changing a help.

## Writing one, step by step

1. **Write the helper** as `hand_hold_prior(env, a)` returning the help's action,
   NaN where it leaves the policy alone. Carry it out only through
   `Stage.apply_help(env, a, prior, k)` (`full=True` for all the way); the base
   `shape_action` does that for you with `k = hand_hold_level`.
2. **Declare it** in `action_help` for each episode type it acts in.
3. **Does it work at all?** Before training on it, force it on and check it wins:
   `scripts\help_check.py gap --goal G --model F:\snap\policy.zip` runs
   `probe.py` helped / unhelped / at the gate on the same seeds and pairs them
   (`probe_stats.py`). Look at a few helped replays in the viewer (`--clean`).
   A help that can't win helped is a bad script, and imitating it teaches a bad move.
4. **If it overrides all the way, imitate it**: `"imitate"`, the rung's `imitate=1.0`,
   and, if it steers through inputs or asked-for heights, extend `imitation()` to
   re-express those (rule 1).
5. **Check**: `scripts\help_check.py` (audit) passes; `scripts\snapshot_check.py`
   if stage state changed.
6. **Watch it work**: TensorBoard `train/imitate_gap` (the mean's gap to the help, in
   noise stds, on the help's dims) shrinking, `train/imitate_share` (helped steps'
   share of the rollout), and `help_check.py gap` after a chunk: the unhelped and gate
   win rates closing on the helped one. If the helped gap closes and the unhelped rate
   doesn't move, label unhelped steps too (below).

## Leaving one unimitated, or retiring it

`"unimitated: WHY"` is fine when the evidence says the policy already does the move
without the help; write the evidence into the reason. If the help also does no
better than the policy, retire it instead. oshi and "own" drill episodes did that on
2026-11-22 (best.zip, seeds 5000-5047, `help_check.py gap`): oshi helped won 37/48,
unhelped 36/48 (McNemar p = 1.0), and the helped episodes fell more (10 vs 4); "own"
helped 36/48, unhelped 40/48, falls 12 vs 7. Their arm help is off since
(`Drills.no_arm_help_types`); their helped episodes keep the rest of the hand-hold.

## Labelling unhelped steps (DAgger)

Imitating helped steps only teaches the move in the states the help steered the policy
into. On its own, the policy reaches other states (in hiki: walking in and pushing), and
nothing there says what the arms should do. The helpers are scripts, so they can label
those states too (DAgger, Ross et al. 2011): in a `Stage.label_types` episode type
(declared "imitate"), every unhelped step runs the help's script without carrying it out
(`Stage.label_help`) and leaves its action as an imitation target, weighted by
`label_weight` (0.5) against a helped step's 1. The script's state must not leak into
the episode: Drills reads it only in helped episodes, and gives the labels' pull-side
coin its own generator. Steps where the help has nothing to say (drills: beyond
`hand_help_dist`) get no label. The guards refuse labels without `imitate`.

Since 2026-11-22 drills label hiki: helped hiki was imitated to within 0.3-0.4 noise
stds, yet unhelped hiki won 3 of 48. About 85% of an unhelped hiki episode's steps get a
label. Watch `train/imitate_gap_label` (the gap on labelled steps, in stds) beside
`train/imitate_gap`, and `train/imitate_label_share`. Use labels only for a help that
wins (`help_check.py gap`) and is the move you want in every state it labels.

## Not done yet

- **A Q-filter** (Nair et al. 2018): imitate only where the help's action looks
  better than the policy's, so imitation can't cap the policy at the script's skill.
  The trust region and the dial's fade do part of this today.
