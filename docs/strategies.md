# Strategies: plan (partly built)

Built: the strategy block (`env.STRAT_K` = 8: 5 named + 3 free), the named slots'
shaping, finishes and descriptors (`sumo/strategies.py`), and the **drill rungs**
that first fill `z` (`drills_push`, `drills`; `stages.Drills`, below). Not built
yet: the discriminator and free slots, `sumo_styles`, the bandit, set-backs.

One shared policy for every wrestler. It can be asked for a **strategy** (oshi,
yotsu, henka, ...). A small per-wrestler **tactics bandit** picks the strategy for
each bout, from the wrestler's personality and what it knows about the opponent.
Background: AlphaStar's strategy statistic `z` and league, DIAYN for the free
slots, and PSRO's meta-game for the bandit's payoff table.

Words: `z` is the **strategy code** a drill's or bout's policy is given. A **slot**
is one value of it. **Named slots** have a meaning and a shaping reward. **Free
slots** only have to look different from the other slots. `z = 0` (all zeros)
means "your call" and is what every stage before the drills sees.

## When the inputs go in

New observation blocks go in at the rung that first fills them, not before.
`load_init` already widens an older policy with zero weights on new inputs
(`obs_columns`, `widen_obs_rms`). An input that is constant zero gets no gradient
either way. So adding a block early buys nothing, and costs one more layout to map.
Two cautions:
- Fix the number of slots, `K`, before the strategy rung starts. Changing it
  mid-rung is another layout change. Pick it generously (5 named + 3 free): a slot
  never drawn costs nothing.
- The body and trait inputs are already in (`_body_block`). They belong there from
  the first rung, because balance and gait depend on mass and height.

## 1. Named and free slots

**Strategy block** (actor; appended after the touch block, before `PRIV_OBS`;
built): a one-hot `z` over K slots, constant for the episode and set at `reset`
(`Stage.strategy_obs`). All zeros in every stage before the drills, in the drills'
"own" episodes (20%), and in a share of bouts (`z_free_frac`, ~20%), so "your call"
stays a strong default. Mirror map: `same`. A strategy has no side: which way a
henka goes is up to the policy (handedness, ring position).

**Drill rungs** (built; after goto_opponent, before `sumo`): the slots on a
standing opponent (the stand_perturbed policy, blind to A, at a `strength` dial
0.8 -> 1; below ~0.8 it falls on its own). Each episode type is a slot or "own".
Only a win by the slot's play counts: a finish in its group (`strategies.FINISHES`,
from `kimarite.classify`; tsuppari also needs `TSUPPARI_DRAIN` of their stamina
taken by open-hand blows); any other finish ends the episode with nothing won, and
a fall they took on their own (fumidashi, koshikudake, tsukite) counts for no one.
`drills_push` has oshi and hiki (no grips needed), `drills` adds yotsu and
tsuppari. henka has no drill: it needs a charging opponent, so it waits for
`sumo_styles`. The drill's own `C_BOX`-style task one-hot is gone: the slot *is*
the task, so what the drills teach is asked for in a bout through the same inputs.

**Named slots** (first draft; the per-bout descriptors are computed from things the
touch block and `kimarite.FinishTracker` already measure):

| slot  | per-step shaping | per-bout descriptor (diagnostics, gate) |
|-------|------------------|------------------------------------------|
| oshi  | steady hand force on the opponent's trunk/head (the strike baseline, not spikes); small cost for holding the mawashi | share of contact time hands-on-body vs. on the belt |
| tsuppari | each open-hand strike that drains their stamina, paid when it ends (see below) | open-hand strikes landed per second that drained, tsukidashi/tsukitaoshi share |
| yotsu | at least one hand holding their mawashi (more for both, inside grip) | share of time with a belt grip |
| henka | at the tachiai (first ~0.6 s): lateral offset from the line between the pair, while they come forward | \|lateral offset\| at first contact |
| hiki  | moving backward while they move forward and their capture point leaves their feet | backward distance in the last second, hatakikomi/hikiotoshi share |

- **tsuppari (open-hand strikes)**, kept apart from oshi: oshi is a steady push,
  tsuppari is a run of separate blows. `strikes.StrikeTracker` already tells the
  two apart (spikes over each hand's running average), and the impact model
  (`Wrestler.take_contact_forces`) already turns a blow into the victim's stamina
  drain.
  - Payment: when one of my strike events ends, the reward is the opponent's
    stamina drain from the impact it overlapped with. "Solid" means the same thing
    the stamina model means: spikes below `bruise_force` (500 N) drain nothing and
    so pay nothing, which rules out fast light tapping.
  - Open hand only: `fist` strikes pay nothing (a fist to the head is already the
    punch kinjite, a loss).
  - Paid only while I keep my own balance (the existing balance term above a
    floor), so flailing doesn't pay. Capped per second.
  - Only in tsuppari bouts. Draining the opponent is not rewarded in general:
    every slot would drift toward slapping, and the win reward already credits a
    tired opponent through the critic.
  - No new input needed: the opponent block already has their body stamina (a
    landed blow shows up as a drop), and `feel` has the force I take. If the
    rhythm comes out poor, a candidate input is the time since my last landed
    strike and what it drained.
  - Later variant: harite, a single slap to the face at the tachiai, as a tachiai
    option with henka.
- The shaping is small next to `win_bonus` and is turned by a new **style** dial
  (`Stage.DIALS`): it starts high and falls to a floor, never to 0. AlphaStar kept
  its strategy pseudo-reward on throughout; with it gone, slots collapse back to one
  answer.
- Shaping counts only for the slot being played, so the slots are pushed apart.

**Free slots**: a discriminator `q(z | features)` over all K slots. Free-slot
bouts earn `w_disc * (log q(z|s) - log 1/K)` per step. Training it on the named
slots too pushes the free slots away from them, not just from each other.
- Features are *strategic*, and mirror-invariant so they don't fight the mirror
  loss: distance and bearing to the opponent, \|lateral offset\|, grip flags,
  each wrestler's speed along the line, both distances to the edge, time since the
  tachiai. Never joint angles, or the slots end up differing by arm pose.
- Where it runs: the main process trains it from features the env puts in `info`
  and saves it every rollout. The workers reload it, the way they reload opponents
  from the pool. This avoids rewriting SB3's rollout buffer after collection.

**Rung `sumo_styles`**: after `sumo`, before `economy` (so economy trains with `z`
too). Stage `Sumo` plus `z`:
- Opponents: sumo's champions plus this rung's own pool. Opponents that have the
  strategy block get their own random `z`, so the league is varied for free.
- The opponent's `z` goes in the privileged block (critic only). A henka should
  surprise the actor, but the critic predicts better knowing it.
- Gate: even with the sumo champion at `z = 0`. Each named slot's descriptor above
  its threshold when asked for. Each slot's win rate against the champion above a
  floor (~0.35), so no slot is a throwaway. The discriminator's accuracy on free
  slots above chance by a margin.
- Later, if one slot dominates: exploiter runs (AlphaStar league) that train only
  to beat the current learner, added to its pool.

## 2. Telling wrestlers apart in one policy

Already in the actor: own height and weight z, log of own modifiers and traits
(low_centre, arm_length, leg_length, suppleness, twitch, diesel), handedness of
both wrestlers, and the opponent's height and weight z.

To add, at `sumo` or `sumo_styles`: an **opponent body block** with the log of the
opponent's modifiers and traits. Add its columns to `OPPONENT_COLUMNS` so
`silence_unseen_opponent` covers it. Mirror map: `same`. This is what a wrestler
would know from scouting. Later candidates: their visible injuries (wraps) and
their stamina.

No wrestler ID and no learned per-wrestler embedding. The policy stays general to
new recruits and aging bodies. Personality lives in the bandit, not the network.
Per-wrestler specialization, if wanted, goes through `finetune_roster.py` from the
`sumo_styles` policy, still drawing `z` uniformly so no slot collapses.

## 3. The tactics bandit (`sumo/tactics.py`, new)

Outside the policy. It runs in `honbasho` (and in any bout that wants it). It
picks one arm per wrestler per bout: the K slots plus "your call". `BoutSpec`
carries the pick to the env. The bout result and the replay meta record it, so the
viewer and the announcer can say "tried a henka".

Per wrestler (in their data file):

```json
"tactics": {"prior": {"oshi": 0.3, "tsuppari": 0.15, "yotsu": 0.35, "hiki": 0.1, "henka": 0.03, "own": 0.07},
            "stubbornness": 0.5}
```

Choice: Thompson sampling. For each arm, draw a win rate θ from its Beta
posterior, then pick the arm with the largest `θ + stubbornness * log prior`. A
stubborn wrestler keeps their style even when it loses. A henka-averse one henkas
only when the evidence is strong.

Win-rate posterior per arm, pooled across three levels (hierarchical shrinkage):
1. global: the arm against everyone;
2. opponent kind: a bucket of Δweight and Δheight sign × the opponent's most
   frequent arm;
3. head-to-head against this opponent (rivalries).

Upgrade path: linear Thompson sampling on opponent features (Δheight, Δweight,
their traits, their arm frequencies).

Seed before any basho: `scripts/style_matrix.py` (new) runs bouts of arm × arm
across eval-body pairs. That gives a payoff table, the PSRO meta-game. It seeds
the global level and is the best single diagnostic for whether the strategies are
real.

Optional flavour: rank etiquette, e.g. a yokozuna's henka prior near zero, and a
penalty against a lower-ranked opponent.

### Starting distance (set-back)

Where each wrestler crouches is an env setting, as start positions already are
(`OpponentStage.reset`). The bandit chooses it; the policy never does.
- **Rule:** fists no closer than their shikiri-sen (70 cm apart). Each side picks
  its own **set-back** behind the line, 0 to ~0.6 m. Today's start (`sep` 0.8-1.0 m
  from the centre, the same for both, at a random angle) becomes "line position
  plus each side's own set-back".
- **No new input:** the policy already sees the gap and its distance to the edge.
  The opponent's set-back is a tell, as it is in real sumo: "they've stood back,
  watch for a charge or a henka". The policy can learn to read it.
- **Training:** each side's set-back is drawn on its own, broadly, with no link
  to `z`, so the policy can fight from any start the bandit might pick. Bring it in
  on `sumo` as a dial (range 0 -> full). It needs neither `z` nor the bandit, and it
  stops the policy overfitting to one start distance.
- **Bandit:** an arm is (slot, set-back bin), with bins at the line, half back,
  and full back. The prior factors as `prior(slot) * prior(set-back | slot)` (a
  wrestler who henkas from the line vs. one who stands back to charge). Win rates
  are pooled over set-backs for the same slot, so a new pair borrows its slot's
  record. `style_matrix.py` runs the same grid.
- Which pairs work is left to the payoff table, not written into training.

## 4. Awareness of `z`

- Own `z`: actor input, fixed for the bout.
- Opponent's `z`: critic only.
- Switching mid-bout (plan B when the grip fails): later. Training would re-draw
  `z` with a small chance per second, so the policy learns transitions. A bout-time
  trigger (a lost grip, near the edge) would then switch.
- Risk: the policy ignores `z`. It is K inputs among ~400 into the first layer,
  starting at zero weight. Watch per-slot descriptors and discriminator accuracy
  from the first chunk. If the slots stay the same, feed `z` into every hidden
  layer as well (a custom SB3 policy with concatenation or FiLM). This is the one
  place custom network code may be needed.

## Order of work

0. Done: strategy block, named slots' shaping / finishes / descriptors, the style
   dial, the drill rungs (`drills_push`, `drills`).
1. On the `sumo` rung (which sees `z = 0`, "your call"): log the per-bout
   descriptors (`SlotTracker.descriptors`) and the kimarite histogram at each
   generation. This shows what strategies emerge without help, and whether the
   drilled slots survive self-play.
2. Opponent body block (with `sumo` or `sumo_styles`), and the per-side set-back
   dial on `sumo`.
3. Rung `sumo_styles` (the drills' slots, plus henka, in bouts), the opponent's
   `z` in the privileged block.
4. Discriminator and free slots.
5. `style_matrix.py` and `tactics.py`, wired into `honbasho`.
6. `z` in replay meta, the viewer and the announcer.
