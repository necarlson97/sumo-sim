# Strategies: plan (partly built)

Built: the strategy block (`env.STRAT_K` = 8: 6 named + 2 free; lift took a free slot), the named slots'
shaping, finishes and descriptors (`sumo/strategies.py`), and the **drill rungs**
that first fill `z` (`drills_simple`, `drills_advanced`; `stages.Drills`, below). Not built
yet: the discriminator and free slots, `sumo_styles`, the bandit, set-backs, the
per-career style vector (section 2). Built since: the opponent body block (section 2).

One shared policy for every wrestler. It can be asked for a **strategy** (push,
belt, dodge, ...). A small per-wrestler **tactics bandit** picks the strategy for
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
dodge goes is up to the policy (handedness, ring position).

**Drill rungs** (built; after goto_opponent, before `sumo`): the slots on a
standing opponent (the stand_perturbed policy, blind to A, at a `strength` dial
0.8 -> 1; below ~0.8 it falls on its own), or, in an `advance` share of episodes
(0.3 -> 0.5; pull at least the hand-hold's share), an advancing one
(goto_opponent's policy: it walks in and leans, giving pull the forward weight to
pull and push a push to meet). Each episode type is a slot or "own", or a
slot against its own dummy (`Drills.type_slots`): the strategy code is a bucket
(pull), the opponent's behaviour picks the move within it, and the policy refines
it into sub-strategies from what it sees.
In "pull" episodes B always walks in: pull pulls someone who comes on (twist and
strafe them down past me). In every pull episode B overcommits: once A's hand has been on
them and their weight goes over their toes, their muscles drop (`pull_overcommit`), a
committed opponent who can't catch himself (`Drills._overcommit`). `drills_advanced` adds "pull_still" (strategy code pull,
B standing, its own difficulty), so pull also learns to pull down a standing B:
reach, grip, walk back and yank them toward me (until 2026-11-22 a `pull_advance`
dial, 1 -> 0.5, mixed the two in one type). Since 2026-11-23 its B leans in: in a `still_press`
share of pull_still episodes (ladder dial 1 -> 0.5 with pull_still's own difficulty; the gate at 0.5)
B stands until first touched, then presses back with goto_opponent's policy. A standing balance
policy never commits its weight forward: pulled, it leans back and falls away from A when the hold
goes, so no help won (0-1 of 24 with the brake cue). Probe (20M snapshot, gate dials otherwise,
seeds 6000-6023): B always pressing, helped 16 of 24 pull wins (hikiotoshi / hatakikomi), unhelped
7; at 0.5, helped 5, unhelped 4. Its help is a brake cue in the inputs (`Drills.still_brake`). Since 2026-12-08
pull_still also has a turn label (`Drills._turn_label`, `turn_label_types`): from the first hold, the
torso twist and the footstep generator's turn toward B's side as imitation targets (never carried
out) until A's hips have turned `pull_turn_max` (90 deg). Until then the turn reached the policy only
through pull's C_FACE cue (`pull_turn` 0.4 rad), self-distilled, and `scripts/turn_probe.py` found that
cue turns the hips 3-10 deg in the pull's 0.5 s (the twist action: the chest 19-28 deg). Carried out
(the oracle, gate dials, 96 seeds) it took pull_still 24 -> 32 wins (p 0.15, no falls); in pull it won
nothing more and A fell more (48 -> 61, the gait turn's doing), so pull keeps the facing cue alone. pull_still's pull shaping is the lean
potential + `pull_yank` (0.6) x the yank. The lean potential (both rungs; since
2026-11-19) is gamma Phi' - Phi with Phi = `PULL_PHI` (5) x their capture point's
distance past the middle of their feet toward me, full at `PULL_REACH` (0.4 m): it
pays the forward lean brought about and takes it back if lost, so it cannot be farmed.
It replaced pull (my speed back x theirs on, paid per step) + 0.5 x off feet: in
drills_simple A fell in 14 of 15 pull episodes, half the episode's style earned in the
last second, by running backward into the fall. The yank (`SlotTracker._yank`) is the
horizontal force my active grips (belt or flesh) pull them toward me with,
tanh(F / (`YANK_FORCE` 0.3 x my weight)). It pays as soon as I grip and pull, before
they move; the lean potential only pays once they come forward, which a standing B
never does on its own. Since 2026-11-23 the yank is a potential too (`YANK_PHI` 2 x the
yank x its weight): it pays the pull coming on and takes it back when it goes, so holding
a standing B still earns nothing from it (paid per step, up to 0.6, it paid pull_still
probes for holding B the whole 20 s). Probe
(2026-11-19, median body, scripted A):
- A reaching for the mawashi, then walking back or dragged back, held B with the
  yank at 0.4-0.98 (x 0.6 = up to ~0.6 a step).
- A standing B pulled at the chest toward A (0.3-0.6 x its weight for 1.5 s, no
  grip) fell in 13 of 16 episodes, 12 of them classified as a pull finish
  (tsukiotoshi, hikiotoshi, once kotenage; the other was okuritaoshi). It
  stepped 0.1-0.8 m toward A but didn't catch itself. Hiki wins were more common
  at `strength` 0.8 (7/8) than at 1.0 (5/8).
- goto_opponent's policy as A never grips (hands stay 30+ cm from B). It knocks
  the standing B down chest-first (oshitaoshi) in ~3 s, which doesn't fit pull.
Only a win by the slot's play counts, judged by what the finish involved, not its
kimarite name (since 2026-11-19, `strategies.elements` / `SlotTracker.fits`): **push**
(B going down or out moving away from A), **pull** (B still coming forward along its own
facing, or onto A, while A isn't driving into B's front: A backing off, turning or
stepping aside; `kimarite.features` `loser_fwd`, `loser_away`, `winner_into`; since
2026-11-23 also B down onto its front without being driven back, however A moved at the
end, `kimarite.onto_front`: a twisting pull often ends with A stepping in after B; and since
2026-11-23 a twist-down, `strategies.TWIST_DOWNS` kotenage / tsukiotoshi / katasukashi, that isn't
a push by push's own test, `SlotTracker.pushed`: a pressing B swung down by the arm drops to its
knees with its hips sliding away, which the speeds read as no pull), **belt**
(a hand on B's mawashi into the finish). push and strike need push, pull pull, belt
belt; belt holds don't void push or pull, and one finish can fit more than one slot.
The drills teach the pillars (pushing, pulling, the belt, dodging), not names: the
name-based groups had a pelvis-yaw artifact count backward push-overs as pull (pull
climbed to 1.5 on them), then failed pull-downs where A had stepped aside, because
"toward A" was judged from where A ended up. The name is still logged.
Before 2026-11-19 a win needed a finish in the slot's group (`strategies.FINISHES`,
from `kimarite.classify`); on top of that strike still needs `STRIKE_DRAIN` of their stamina
taken by open-hand blows, or one open-hand blow of `STRIKE_BLOW` (300 N smack) in the
second before they tipped or went down (since 2026-11-19: B went down after 2-4 hard
blows, having lost 0.01-0.04), on their head, trunk or, since 2026-11-23, upper arms
(`STRIKE_ARMS`; not forearms or hands, a guard; only this single-blow test counts the
arm: the drain and the per-blow shaping are head / trunk only and drain the head ~3x per N,
so arm < trunk < head still pays). Since 2026-12-12 strike instead needs `STRIKE_WIN_BLOWS`
(3) open-hand blows of `STRIKE_HIT` (150 N) by their `arm_smack` (`strikes.py`: the hand's speed
relative to A's own chest, so the body running in adds nothing) on head, trunk or upper arms, not
the mawashi, landed before B went over; its pay is graded by `arm_smack` too. The one-blow test let
A run in hands (or head) first and knock the dummy over in one collision: 15 of 24 unhelped gate
episodes won that way (live snapshot, seeds 7000-7023), 1 of 24 under the new rule, while the
helped thrusts still won 16 of 24. Since 2026-12-13 a blow counts only if the hand was drawn
back `STRIKE_DRAW` (0.15 m) toward A's chest since that hand's last strike (`strikes.py` `draw`;
its pay grows with the draw up to that), and strike's dummy is braced until those blows are in
(`stages.Drills.strike_brace`: lift's righting brace with a wider lean range and cap, plus an
anchor holding B's pelvis near where it stood), then let go for A's finish. Most blows after
the first had been contact chatter during one shove (0.00-0.05 m drawn, 0.02-0.09 s apart, so
12 of 24 unhelped episodes counted 3), and B went over from the first shove helped or not.
With both (same snapshot and seeds): helped 17 of 24 won, blows ~0.3 s apart; unhelped 1 of 24,
most ending as stalls. Later on 2026-12-13 the draw gave way to the hand's `travel` (`strikes.py`: how far
it came, in A's chest frame, since its last strike), at least `STRIKE_TRAVEL` (0.3 m; real strikes travel
~0.4-0.8 m), and `STRIKE_HIT` rose to 300 N: what's wanted is big, thunderous hits. The straight
thrusts' pull back got caught between A's belly and B's chest (only 17% of helped strokes counted under
the draw, 4% on the giant, whose hand got back only to 0.54 m from its chest), so the help now swings
(harite, `Drills.strike_swing`): each hand winds up out to its own side, clear of the belly, and sweeps
in at the side of B's head (or chest), at 1.5 Hz (`thrust_hz`). strike_lab (live latest, helped, 30
episodes): 35% of the swing's strokes counted, ~0.8 m of travel and a median ~600 N, 23 of 30 won;
the 3 Hz thrusts counted 18% at 0.3 m. Since 2026-12-14 the help offers both strokes (`strike_kinds`),
the policy to learn which work for it when: helped episodes show them at random per hand per stroke,
and the trainer imitates each shown stroke in full if it landed, at a tenth if not (docs/hand_holds.md
"Several valid moves"). strike_lab (live snapshot, helped, 30 episodes): 17 of 30 won with both shown,
16 of 30 with the swing alone. Since 2026-12-14 a blow's pay grows with the square of its travel's share of `STRIKE_TRAVEL` (`STRIKE_DRAW_POW`), not in proportion: unhelped (live latest, difficulty 0.49, 40 episodes) the policy patted ~14 times an episode (median travel 0.08 m), the pats paid as much as its real strokes. (A dial on the blows a win takes, 1 while the help faded, ran for a day and was removed: the difficulty climbed 0.43 -> 0.95 on it in 2M steps but the policy learnt nothing it lacked; 120 paired seeds at 0.95, sampled: 44 wins before it, 36 after, p 0.28, and 0 of 40 either way played as the gate plays it, deterministic, its strokes' mean travelling ~0.09 m.) Strike's DAgger label (unhelped steps imitate the help's arms, nearest stroke) weighs 4 since then, not 1: its targets swing ~3x the policy's and sit ~3.3 of its stds off on every labelled step, unmoved in a week. It still didn't move them (the 23:00 checkpoint at difficulty 0.75, folded by the beat: the label's forward target swings 0.22 <-> 0.9 with it, the policy's sits at ~0.75 throughout, the beat explaining 1-3% of its hands' movement against the label's 70%; sweeping the beat input moved its targets 0.03), so since 2026-12-14 strike also pays the rhythm itself (`Drills.rhythm_w` 0.05 a step, unhelped, near B: each hand's speed toward B while the beat drives it in, away while it pulls back, clipped at 1 m/s, against it as much below; the help's strokes earn 0.42/s at 0.03, the held arms 0.11/s), the beat's first-layer weights step 10x (ladder `input_lr` "beat=10"), and strike's difficulty was set back to 0 (the help back on). It climbed again (to 1.0 and 1.5 in the new body's two arms) on sampled wins, 30-50% of unhelped strike episodes with noise on the actions, while the gate's deterministic episodes won 0-2 of 10: the mean held the arms out still and the noise struck. CAPS taxes exactly the mean's step-to-step change (~0.0009 x 10 a batch against imitation's whole ~0.0008; a beat-following stroke would add about imitation's pull again), so since 2026-12-15 strike episodes leave the hand targets and the elbows' swivel out of it (`Drills.strike_caps_free`, `Stage.caps_free`, info "caps_free", `SymmetricPPO.note_caps_free`); the feet and every other type keep it. By 2026-12-18 16:02 the hands followed the beat (forward swing over a beat 0.18 / 0.21, was 0.04-0.07; the beat input's effect 0.15, was 0.03), a third of the label's 0.53, ~0.28 off it while the trust region let each update move 0.25 sd (~0.03), and strike still 0/10: since then strike's hand targets imitate with 3x the trust region (`Drills.strike_imitate_step`, the row's "step", `SymmetricPPO._step_scale`). Push also needs the hands to have done the pushing,
`PUSH_HAND` (0.15) x my weight of force from my hands and forearms on their head,
trunk or arms, on average over the `PUSH_WINDOW` (1 s) up to the last moment they
touched me (not the finish, so a backward fall's airtime isn't averaged in; until
2026-11-19 hands alone, on trunk/head alone, up to the finish), or a shove that tipped
them: that push, averaged over `PUSH_SHOVE_DT` (0.1 s), peaking at `PUSH_SHOVE` (0.12) x
my weight in the 1 s (to 0.2 s after) before their capture point went `PUSH_TIP` (0.25 m) past the
middle of their feet away from me, at any time, or before they went down (pelvis under
`PUSH_UP`, 0.8, of its start height: a shoved B can buckle without leaning that far)
(since 2026-11-19: drills_simple's B tipped ~1 s into
contact from one shove of 13-37% of my weight and took 1-1.5 s more to land, so the
1 s mean read 3-8% and no push won). classify calls a chest-first push-out oshidashi too,
and the first drills_simple run (then drills_push) won push 45% with `hands_body_share` 0), paid `win_bonus` plus the rest of the episode's top
per-step pay (so finishing never earns less than leaning on them until time runs
out, which the first run learned instead); any other finish ends the episode with
the rest paid at the stand-on-them rate, neither prize nor loss (in `drills_advanced`, since
2026-11-23, nothing more but in push and own: that rest made knocking B over chest first the
safe answer to every slot; and the strategy inputs train 4x as fast there, `train.py --z-gain`), and
a fall they took on their own (fumidashi, koshikudake, tsukite) counts for no one. "On their
own" (`kimarite.name`, untouched) since 2026-11-23: under `NO_CONTACT` (20 N) mean contact over
the last second, *and* never `TOUCH_PEAK` (100 N, a 0.25 s mean) over the 1.5 s kept, *and* no
grip of the winner's in the last second. The last second alone called a pull-down B's own fall
whenever the puller had let go ~0.5 s before B landed.
`drills_simple` has push and pull (no grips needed), `drills_advanced` adds belt and
strike and dodge. In dodge episodes B charges: a walking rung's policy
(`charge_stage`, harder_perturbed) told to walk a fixed world direction, toward A
at the start and never re-aimed (goto_opponent's policy would follow the dodge),
at `charge_speed` (0.5-0.8 m/s), from `charge_dist` (2.2-2.8 m) apart so it is up
to speed when it arrives. Any finish of B's once it **got to A** counts, its own
step-out or fall included (the `SELF_INFLICTED` ones that void other slots' wins). Since
2026-12-07 "got to A" (`SlotTracker.reached`, tracked in every episode) is: B's pelvis came level,
along its line, with A's, with A's start, or with any spot A stood on in the last 0.5 s
(`DODGE_TRAIL`, about B's reaction time), the spot within 1.2 m of B's line (`DODGE_NEAR`: the
hand-hold aims B 1 m beside A) and A 0.35 m or more off it (`DODGE_BESIDE`). An untouched finish
before that is a hiwaza (fumidashi, koshikudake, tsukite: nobody's); after it, a dodge. At the
tachiai (before the first touch or within 1 s of it, `TACHIAI_S`) B's line is the charge's and the
dodge is a **henka**; later it is B's own direction of travel, at 0.3 m/s or more (`DODGE_COMMIT`),
with A holding no grip, and the dodge an **inashi** (descriptors `dodge_henka`, `dodge_inashi`).
This replaced "passed" (B's pelvis beyond A's current one) and "turned aside" (`DODGE_FIN_*`,
2026-11-23 to 2026-12-07). Same 48 seeds on a copy of the live policy: at hand-hold 1, 17 wins
against the old rule's 18, the one lost a thrust-down before B came level (the old "turned
aside"), 38 henka + 3 inashi reached; at the gate 0 wins either way. Judged on the charge line
with no speed bar, 7 gate clinches "came level" 2-10 s in; hence B's own direction and the bar
after the tachiai (at the tachiai a bar would drop real dodges: B came level at 0.04-1.0 m/s,
mostly after brushing A). Either way only a clean dodge
counts (since the same day, after the replays showed those wins were A driving B over): touching B
0.5 s at most in all and A's mean speed toward B while it came on 0.3 m/s at most
(`DODGE_TOUCH_MAX`, `DODGE_CLOSE_MAX`; the same 48 seeds: 0 wins). The touch limit is eased at low
difficulty (`Drills.dodge_touch`, the ladder's `dodge_touch` dial: 1.5 s at dodge's difficulty 0, 0.5 s
from 1). A brief touch is free, a long one
costs (`DODGE_TOUCH_*`: 0.5 a step touching past 0.3 s in all), and dodge pays no hands-on (Drills'
reach potential and per-hand pay: they paid the grab). Progress is B carrying
on along its line once past A. lift (lifting, below) is in `drills_advanced` too. Hand-hold (since 2026-11-23): B's charge
aimed beside A (`hh_aim`, 1 m at full hand-hold), A's back near its bales (`hh_dodge_edge`, 0.6 m in, so
B is out soon after passing), and B starting close and already moving (`hh_charge_dist` 0.8-1.0 m apart,
its root given its charge velocity), all scaled by the dial; the same B, nothing on A's action or inputs.
Every cue tried (aside, back + aside, diagonal hints, goto_facing's goal spot, with training wheels or not)
toppled A on its own before contact, as A charges ~0.8-1.4 m/s at B whatever it's told; a spring guiding A
aside is rejected (docs/hand_holds.md "Don't: springs on the body"). The close start stops the charge (A
closes at ~0.1-0.3 m/s; clean dodges 3-4/24 against 0/48 from `charge_dist`, the rest mostly A holding
on to B for 1-3 s, which the touch cost and no hands-on pay are for). Since the same evening dodge
has an imitated action help too, the let-go (`Drills._let_go`): in helped episodes, once A has touched B
0.3 s in all, its hands open and hold nothing (unhelped steps labelled). With the close start B got past
A or was turned aside in 36-41 of 48 (13:23 latest), but A's touch ran to a median 1.9 s (arms and body,
not only grips); clean dodges at a 0.5 / 1.0 / 1.5 s touch limit: 4 / 6 / 11 alone, 3 / 11 / 16 with the
let-go (A lost 12 -> 7), hence the eased limit. Since 2026-12-07 a strafe cue too (`Drills.dodge_strafe`; docs/experiments.md "Dodge: the strafe cue"):
in helped dodge A's walk input asks a 0.35 m/s side-step (and 0.35 m/s back, `dodge_back`) straight off B's line, on A's side of it,
while B is still short of A along it and A is under 1.0 m off it (`dodge_clear`, 0.6 until 2026-12-08; state, not a clock), and
the row imitated is pull's self-distillation (the policy's own answer to the cue, from the free inputs) with
the walk command dims pinned to the gait's command for that side-step; unhelped dodge steps get it as a
label. Unlike the 2026-11-23 hints it is imitated, and the policy has the strafe rung and the run rung
behind it. And since then B is the run rung's policy (`Drills.charge_runner`: walk, run or lunge along
the same fixed line, on the human body for the episode, from `charge_dist` at rest at any hand-hold, `runner_far`; the old walking B with it off); docs/experiments.md "The runner dummy". In bouts (`sumo_styles`) dodge meets a real charge. The drill's own `C_BOX`-style task one-hot is gone: the slot *is*
the task, so what the drills teach is asked for in a bout through the same inputs. Every slot is paid for getting the hands on them (since 2026-11-19): potential shaping per hand toward a spot (push / own: their chest, pull: on top of their shoulders, belt / lift: their mawashi) and 0.1 a step per hand touching or gripping, with the hand-hold moving the hand targets all the way there in a hand-hold share of episodes (part way left them short); what the hands then do (push, pull, grip, strike) is the slot's. The per-step standing pay (alive 0.1, facing 0.1, the low stance's) starts only at A's first touch (since 2026-11-23; dodge is exempt). Before that, standing off out-earned trying: in pull_still a standoff was worth ~20 discounted, against ~45 for a win and ~0 for an attempt that knocked B over, with about a third of attempts winning, so 2-3 of 24 episodes never reached B.

The help per slot (`Drills._helped` episodes, all the way, since 2026-11-19): the hands go to the slot's spot (push / own / strike: their chest; pull: on top of their shoulders; belt / lift: their mawashi, lift on its sides) and may hold only that collider (`Wrestler.grip_allow`; strike and pull nothing, open handed). Then the slot's play: push presses in until the hands push 0.6 x my weight, easing off as my own capture point goes behind my feet; strike swings the hands in turn (since 2026-12-13: wound up out to the side, in at the side of their head; before, straight thrusts) to a beat A sees in every strike episode, helped or not (its own input, `env.BEAT_OBS`, since 2026-11-23; before, the help's clock was hidden; shown in the gait clock's input instead, the policy stepped to it and fell) (1.5 Hz since 2026-12-13; 3 Hz, 2 Hz until 2026-11-23; 0.3 m in, 0.3 m short; 0.15 m short until 2026-11-23, and since then strike's B always stands, `DrillsAll.standing_types`: advancing, it gripped A 59-94% of the time and the help won 5 of 30 against it, 22 of 30 against a standing B; `scripts/strike_lab.py` A/Bs the help against the rung's B, a standing one or one with slack arms); belt closed the hands on the belt (until 2026-11-23; since then belt has no arm help but the sticky belt, a closing hand within `belt_snap` (0.2 m) x the hand-hold of their mawashi latching onto it and the hold tearing only that much further out; 124/128 at full hand-hold: docs/hand_holds.md); lift closed them, sank, then lifted (`scripts/lift_lab.py`'s plan; until 2026-11-23: it won 0 of 10 helped, the hands rarely both on the belt before B went down; since then lift has no arm help but a close start, the sticky belt and a lift assist that matches the policy's own upward pull on the belt: docs/hand_holds.md); pull slaps down (hatakikomi: open hands pressing 0.2 m down on their shoulders, full effort) while stepping straight back at 0.3 m/s; dodge has none on A (its hand-hold aims B beside A). The legs follow through the walk hint (push, strike, belt once on the belt, lift once carrying half their weight). Full-help probe (drills_simple latest, 12 episodes each): push 11 wins, strike 9, belt 5, own 7; lift 0 (carries at most ~0.37), dodge 0 (A falls: the untrained policy runs in). pull: holding the belt of an advancing B and backing off, 0 wins and 11-12 falls in 12; the slap-down, 4 wins and 26 falls / step-outs in 48 (unhelped: 1 win, 3 falls, the rest oshitaoshi); stepping aside as well, capping the step back, or slapping only once they lean in all did no better.

Since 2026-11-20 pull's help is a gripping pull-down (the slap-down, and the switch between
them, removed 2026-11-24): the hands close on the front-top of their shoulders (holding only their
chest or upper arms), A's hips were asked low (0.85, until the help became cues, 2026-11-23) and A
gives ground from first touch; once a hand touches them and they come on (or 0.5 s later), the hands pull down and
across while A strafes away from their side and turns (only while holding, and not while their
weight is on me), never walking out over the bales. The help's falls were a race (A walking
back under their weight until one went down; A followed the walk hint at 94% of its speed),
so the dummy is made an early opponent who over-commits: once the pull is on and their
capture point is 0.1 m past their toes toward me, their muscles drop by `pull_overcommit`
(0.4), never on contact alone. Paired probes (one policy snapshot, 128 seeds each, fresh
seeds for the final check): plain pull 41% wins / 58 A falls, with the over-commit 72% / 8;
push with its help on 77%. Tried and dropped (each against the then-best on the same seeds):
a sidestep before contact, a shorter or slower step back (wins became push finishes), a
balance-first gate, softer or firmer arms, a harder or softer pull, a charging B, a weaker B
(it folds at a touch). Probe sizing for this rung: flips between variants run 30-45% of seeds,
so ~150 paired seeds detect a 15-point difference, ~85 a 20-point one (`scripts/probe_stats.py`).

**Named slots** (first draft; the per-bout descriptors are computed from things the
touch block and `kimarite.FinishTracker` already measure):

| slot  | per-step shaping | per-bout descriptor (diagnostics, gate) |
|-------|------------------|------------------------------------------|
| push  | steady push from hands / forearms on the opponent's head, trunk or arms (the strike baseline, not spikes); small cost for holding the mawashi | share of contact time hands-on-body vs. on the belt; `hand_push`, mean hand + forearm push on head / trunk / arms over the second before they last touched me (x own weight) |
| strike | each open-hand strike on their head, trunk or upper arms, paid by its smacking force when it ends, fists costing (see below); in the drills no hands-on pay and a cost on a long hand contact (`Drills.long_touch_*`: 0.1 a step past 0.5 s without a break; helped thrusts' contacts ran 0.02-0.5 s, the policy's shoves 0.6-1.8 s) | open-hand strikes landed per second that drained, tsukidashi/tsukitaoshi share |
| belt | at least one hand holding their mawashi (more for both, inside grip) | share of time with a belt grip |
| dodge | lateral offset off their line of travel while they are still coming at me (each step until they pass, so early pays most), less a cost on my speed toward them past 0.2 m/s (full at 0.8 m/s; since 2026-11-23: aside, back, or a little forward is free, charging in is not), and 0.5 a step touching them past 0.3 s of touch in all | `dodge_side`: \|lateral offset\| at first contact (or as they pass); `dodge_close`: my mean speed toward them while they came on; `dodge_touch`: s touching them |
| pull  | moving backward while they move forward and their capture point leaves their feet; in `drills_advanced`, the larger of that and the yank (my grips pulling them toward me) | backward distance in the last second, hatakikomi/hikiotoshi share |
| lift | per belt grip a little; with a belt grip, the honest share of their weight I carry (`lift_share`, past a 0.1 floor); a bonus while they are off the clay, carried, not dropping; less a cost on my weight hung on them (`lift_lean`) | `carried_peak`, `lift_share_peak`, `lift_lean`, `lift_s` (s held off the clay) |

- **lift (lifting by the belt)**. The signal is the share of their weight I carry,
  by Newton on their whole body: `carried = (m g + m a_z - F_ground) / (m g)`,
  smoothed ~0.1 s (`SlotTracker._carry`). Only I can hold them up besides the
  ground, so this is exactly my upward force on them, from grips, belly or anything.
  Their foot loads alone would mislead: a fall unloads the soles too (in the probe,
  ground 0.16 of their weight while carrying 0.40 as they toppled), but reads 0 here.
  Partial lifts pay from the start: taking weight off their soles takes away their
  grip on the clay, which helps any belt finish. A win: tsuridashi / tsuriotoshi
  (`kimarite.LIFT`: 0.25 s off the floor on the belt), or a yorikiri / yoritaoshi
  made while carrying 0.3 of their weight over the last second.
  `scripts/lift_probe.py` checked it is in reach: a scripted two-hand belt lift,
  wherever both grips latched, carried 0.3-0.65 of their weight for 0.5 s and the
  grips alone pulled up to ~2x it, but never got them cleanly airborne. The lift lab
  (`scripts/lift_lab.py`, CMA-ES over the plan) then found real lifts: median lifts tiny
  91% over 1 s and holds them off the clay 0.52 s (tsuriotoshi), tiny lifts tiny 71%
  (0.12 s off), equal bodies 63-73%, tiny lifts median 61%. The giant and short_heavy
  as lifters found nothing (8-26%): the plan's hands don't get round their own bellies.
  The best plans sink deep, take the belt at its sides, then tilt the pelvis and lean
  the head right back while driving the hips up (the belly under them). The carried
  share stays the main pay; the airborne bonus rewards the rare full lift.
  **The honest share** (`lift_share`, since 2026-12-08): pay, the win's 0.3 and the assist's gate
  read it, not `carried`. A free fall reads 0 by Newton, but a fall held up by my belt grip
  reads as carried, and so does B toppling against me as I walk in: the live policy (2026-12-07)
  walked standing B over backwards, never lifting, and was paid more each step as they fell
  (`scripts/lift_check.py`: most of the old carried pay came while B's centre of mass dropped).
  The share counts the raw carried share only while their centre of mass isn't dropping
  (`LIFT_DROP`: full above -0.1 m/s, none below -0.3) and, until it has reached 0.6 once,
  while my centre of mass isn't driving at them (`LIFT_DRIVE` 0.1-0.35 m/s, the assist gate's;
  walking them out after a lift, tsuridashi, still counts), nor while their centre of mass
  rises (`LIFT_RISE` 0.05-0.15 m/s) or their feet are off the clay (since the same evening: a
  lift walked out as yorikiri read ~0 and failed), averaged over 0.4 s.
  The share is **my own** (since 2026-12-08): the raw share less the stage's lift assist
  (`DrillsAll._assist_now` / their weight), which is help, not my lift; the lean and the form pay
  read it too. Half the carry pay of helped episodes had been the assist's (214 of 418, seeds
  7000-7011). `carried` (the diagnostic, Newton on their body) still includes it.
  **The other sign** (`lift_lean`, `LIFT_LEAN`, same day): my weight on them costs as their
  weight on me pays. Only I touch them besides the clay, so their ground force past their
  weight is my weight hung on them, the same number as my feet bearing less than my own:
  "take their weight onto your feet" and "carry them" are one measure. The probe found my
  feet bearing less than my own weight in 19 of 23 helped holds (down to -0.29 of theirs):
  leaning on them. Averaged over 0.4 s past the 0.1 floor, 0.8 a step at full, held or not;
  a footstep costs nothing of itself. Lighter opponents carry far more (tiny: 0.5-0.65); if the rung stalls on
  lift, an opponent-mass dial (light first) is the next lever.

- **strike (open-hand strikes)**, kept apart from push: push is a steady push,
  strike is a run of separate blows. `strikes.StrikeTracker` already tells the
  two apart (spikes over each hand's running average), and the impact model
  (`Wrestler.take_contact_forces`) already turns a blow into the victim's stamina
  drain.
  - Payment (since 2026-12-08): when one of my open-hand strike events on their
    head, trunk or upper arms ends, `STRIKE_PAY` (1) x its smacking force over
    `STRIKE_BLOW` (300 N, capped at 1). Until then it paid the stamina the impact
    drained (x8), ~0.08 a blow: too little to be seen.
  - Open hand only: each `fist` strike on them costs `STRIKE_FIST` x the same
    share (a fist to the head is already the punch kinjite, a loss). The live
    policy's unhelped blows were all fists (41 of 41, 2026-12-08).
  - Graded by how open the hand was (`STRIKE_OPEN`, 2026-12-08, later): openness o
    runs from 1 at grip command 0.2 (`fist_grip`) to 0 at 1; a blow on their head,
    trunk or upper arms pays share x (1 x o - 1.5 x (1 - o)), anywhere else costs
    share x 1.5 x (1 - o). The 0.2 line alone gave PPO nothing: the policy's hand sat
    at command 0.54, about 17 noise stds from an open blow, so its tries never
    differed. A fist there nets about -0.05 a full blow; more open pays ~3 per unit.
  - In the drills, strike's stall clock (`Drills.blow_stall_slots`) runs from my
    last open blow of `STRIKE_STALL_MIN` (100 N), not my last touch, and strike pays
    no progress (`Drills.no_progress_slots`), and a finish that doesn't fit takes back the standing pay (`Drills.stand_back_slots`): docs/experiments.md "Strike: knocked
    over and leaned on".
  - Paid only while I keep my own balance (the existing balance term above a
    floor), so flailing doesn't pay. Capped per second.
  - Only in strike bouts. Draining the opponent is not rewarded in general:
    every slot would drift toward slapping, and the win reward already credits a
    tired opponent through the critic.
  - No new input needed: the opponent block already has their body stamina (a
    landed blow shows up as a drop), and `feel` has the force I take. If the
    rhythm comes out poor, a candidate input is the time since my last landed
    strike and what it drained.
  - Later variant: harite, a single slap to the face at the tachiai, as a tachiai
    option with dodge.
- The shaping is small next to `win_bonus` and is turned by a new **style** dial
  (`Stage.DIALS`): it starts high and falls to a floor, never to 0. AlphaStar kept
  its strategy pseudo-reward on throughout; with it gone, slots collapse back to one
  answer.
- Shaping counts only for the slot being played, so the slots are pushed apart.

**Attacks on the legs (planned; `scripts/leg_lab.py`)**. Grouped by what does the work, not by
what is attacked: a slot is one motor program the strategy code picks (its one-hot is a few
inputs among ~400, and drills_advanced's new slots' first-layer weights were ~1/15 of a typical
input's after 20M steps), so a slot spanning two programs would leave the code and the situation
to pick between them. Two homes:
- **offensive_legs** (slot index 6, the first free slot; `strategies.SLOTS`): my legs against
  theirs, standing on one leg while the other works. Learnt, not imitated: the leg lab found no
  script for it (below: a scripted body falls on one leg against a moving B, and a foot target laid
  over the policy rarely lands), so it is built up as a skill first, then its two attacks. The plan
  (2026-11-23; not built yet):
  - **one_leg**, its own short rung after drills_advanced (rehearsed by every rung after it), with
    the offensive_legs strategy code: lifting a leg is the slot's base move, so z selects that
    program and no new input is needed (which foot is the policy's; the mirror loss treats both
    alike). Close start, face to face, against the **leaning dummy**: pull_still's pressing B (it
    stands until first touched, then goto_opponent's policy leans and walks in: `still_press`,
    `Drills._pressing_b`) held by a soft tether on its pelvis that caps how far it can advance past
    where it first touched, so its forward weight bears on me but it can't drive me back (left
    free, the advancing B walked the leg lab's scripted A over in ~1.7 s). A lean dial can raise
    the share of its weight on me. Paid per step, capped: the lifted foot clear of the clay (~5
    cm), the other foot planted the whole time (no hop: it never leaves the clay), trunk upright
    and still touching them; success: the foot up `one_leg_hold` (~1.5 s) in all; a fall costs as
    ever. Guards against the cheats a bare airtime pay invites: hopping, stamping (short lifts),
    falling slowly. Hand-hold: a gentle lift on the raised foot, fading with the dial (a force on
    the body: the credit stays the policy's, as crouch_walk's).
  - **kick** and **hook**, two episode types of offensive_legs in the next rung (`drills_adept`,
    with harder versions of the other drills), from one_leg's start and dummy. kick (ketaguri):
    shaped by my lifted leg's smacking force on their legs only (the impact measurements' smack,
    their leg parts); hook (kake): by the force my leg pulls their leg toward me with (contact force
    on their shin from my shin / foot along them -> me), as a potential so holding still pays
    nothing (as pull's yank). Both won by the legs rule. The world helps the leg lab built, the
    sliding foot (`Slide`, aimed beside the ankle for kick, behind the shin for hook) and the eased
    foot (`Ease`), fade with the dial. Sweep is dropped: a hard kick at the ankle from outside is
    one, and the legs rule judges them alike.
  - Order: the tethered leaning dummy, checked that it holds its lean against a standing A without
    toppling; one_leg's stage and reward; a probe of how far the 20M policy already lifts a foot
    against it (how much hand-hold one_leg needs).
- **leg grab** (ashitori / komatasukui): an episode type of **lift** (`leg_grab`, playing slot lift):
  the same low entry, two hands closing on a part of them and raising it, and the same help
  mechanism (`grip_snap`, as the sticky belt and lift's own): the sticky thigh. Not pull: pull draws
  them forward onto their face, the grab's wins put them on their back. Not its own slot: that would
  take the last free slot from the discriminator. Its win is the legs rule below, not lift's carried
  share (`Drills.legs_types`: the episode types judged by `LegsWatch`).
Both are judged by the legs rule, broader than kimarite's names (which call none of the lab's
trips: yoritaoshi, oshitaoshi, tsukitaoshi). Helps are sticky contacts, not overridden actions
(docs/hand_holds.md "A world help instead"). Built (`strategies.LegsWatch`, LEGS_*; `SlotTracker`
with slot offensive_legs or `legs=True` uses it, the leg lab judges by it): B down or out (not on its own: SELF_INFLICTED) after I worked
on one of their legs (my leg or foot on it with 50 N, or a hand holding it) while its foot still
bore weight (half its share or more), within 1 s of the finish, that foot then carrying 0.3 of
its share or less over the last 0.5 s; or a kimarite trip name. Any leg and any way of working on
it, so sweeps, knee blocks and leg grabs count as well as hooks. Not a belt or push finish with a
leg in the way: over the last 0.5 s no hand of mine on their mawashi, and my hands' push under
push's own thresholds (PUSH_HAND mean, PUSH_SHOVE peak). Checks (2026-11-23): the 20M
drills_advanced policy's own / push / belt / lift episodes, which never go for a leg, pass 2 of
58 finishes (without the "still bore weight" part 5 of 58: legs tangling as a pushed B fell). The
leg lab at full help / off: grab 21 / 0 of 48, hook 6 / 3 (the help-off 3: p90 on p10, feet
tangling with no belt or push). The belt / push test took the lab's hook passes from 11 to 6 (all
of median's and p10 on p75's were the clinch's belt drive or hands on their belly toppling them
over a blocked foot) and the grab's from 26 to 21; the p90 on p10 hook is a real sweep.
Re-searched under the rule (the plan may now let go of the belt, `let_go`, or not hold it,
`hold`): p90 on p10 8 / 3 of 16 (help on / off), median and p10 on p75 0. The clinch start can't
host a hook: with the hook left out, the belt clinch alone toppled the standing dummy in 1.1-1.8 s
(yoritaoshi, every seed), and open hands chest to chest in ~1.5 s (oshitaoshi; p10 against p75,
A fell instead). A hook drill needs an opponent that holds up in contact, e.g. the advancing
dummy (goto_opponent's policy, as pull's) met a step apart: hooking one who comes on.
Tried (`leg_lab.py --move hookin`: started 0.3-1.2 m apart, the swing once B is `near`, A may give
ground after the hook, grip or not): the scripted A fell in 16 of 16 at every pair and level (help
1 / 0.75 / 0), B never down; left alone it is walked over in ~1.7 s. A fixed-pose script on one
leg can't take an advancing B's weight: the hook against one who comes on needs a body that keeps
its balance, i.e. the policy with the hook laid over it, not a script.
The policy-plus-overlay lab (`leg_lab.py --move kick|sweep|hookp|overlay`, 2026-11-23): A is the 20M
drills_advanced policy (`LEG_POLICY`, z = 0), the plan only sets its attacking foot's target once
the advancing B is `near` (bodies meet at ~0.75 m pelvis to pelvis), the sliding foot aimed per
type (`OVERLAY`). First try, plans searched under the legs rule, 16 fresh seeds: 0-1 of 16 for every
move and pair, help on and off alike (kick p90 on p10 1 / 1, the rest 0); B went down only as the
policy's own push-overs (p90 on p10) or not at all, and A fell 4-9 of 16 for p10 against p75. Help
on and off played the same episodes: the overlaid foot target barely moved the foot, as the gait
(the policy's walk) steps it through `target_offset` and the policy's own targets; the slide never
reached B's leg. Next: hold the gait off the attacking foot while the overlay runs (stance on the
other leg), then search again.
Second try (the walk held off while the overlay runs: A_GAIT 0, A_MARCH -1, so the gait adds
nothing and the foot is the plan's; a `reel_side` knob draws it across their stance as a sweep
does; `runs/leg_lab/overlay2`): the foot now reaches B's shin and help on / off differ, but on 16
fresh seeds the legs rule passed 3 of 144 at full help (kick 0, sweep 2, hook 1) and 2 with it off;
plans fitting 2 of 4 on their search seeds kept 0-1. B went down as the policy's own push-overs or
not at all. Two likely causes: the sliding foot moves A's foot, not theirs, and a foot pressed on
a loaded leg barely moves it; and the rule's "worked on while its foot bore weight" rules out
sweeping a foot as it lifts to step, which is what a sweep is. Not tried yet: a sweep type whose
rule counts work on the stepping foot, a help acting on the contact (their swept foot's grip on
the clay eased while my foot presses it), longer searches on more seeds.
Third try, the eased foot (`leg_lab.py` `Ease`, `LEG_EASE*`: while my attacking shin or foot presses
their attacked shin or foot with 20 N, and 0.2 s after, that foot's friction x (1 - 0.8 x level)
with its contact priority raised so its own friction counts; `runs/leg_lab/overlay3`): 2 of 144 at
full help, 3 with it off. The searched plans touched B's leg in 0-1 of 8 fresh episodes each (the
slide and the ease engaged as rarely): their 2-of-4 search scores were lucky seeds. A foot target
aimed at B's ankle over a policy whose approach differs every episode doesn't land, so a scripted
demonstration of kick / sweep / hook isn't to be had this way. What's left for offensive_legs is
learning it: the two world helps (slide, ease) plus a potential paying my attacking foot's
nearness to their leg, and PPO finding the move (no script to imitate). Until then the leg grab
(lift's leg_grab, 21 / 0 of 48 with / without the sticky thigh) is the legs work to drill.
Leg lab, 2026-11-23 (16 fresh seeds per best plan, help 1 / 0.5 / 0):
- grab: the sticky thigh (`grip_snap`: a closing hand latches, and a hold elsewhere moves to the
  thigh, within the radius; the hold as strong as a belt grip) at 20 cm: 13 / 0 / 0 (median),
  11 / 2 / 0 (p90 on p10), 4 / 4 / 0 (p10 on p75); at 9 cm 2 / 8 / 7 at full. It makes the hold
  (16 of 16 against 0-4) and keeps A up (A fell 0-3 against 6-10). A walk-in that kept going
  until the hands held bumped B over (oshitaoshi) first.
- hook: the sliding foot (`Slide`: once A's shin or foot is within 20 cm of B's attacked lower leg,
  a force on A's foot, capped at 0.3 x A's weight, draws it round behind B's shin, on the side it is
  already on; on A only) with plans searched for it: 8 / 2 / 0 (p90 on p10: the foot got behind in
  16 / 9 / 0 of 16), 9 / 4 / 4 (p10 on p75; its help-off 4 are feet tangled in the clinch's push,
  the hook never made), 3 / 0 / 0 (median). The earlier leg latch (a capped spring holding A's
  shin to B's shin once wrapped behind) added nothing measurable: 0 / 0 / 0, 2 / 4 / 4, 1 / 0 / 2,
  the foot reaching the hook in 0, 9 and 3 of 16. (A first count needing the latch on at the
  finish read 8 / 1 / 0: help off could never count.) A first plan driving by the clock found B
  toppled by the clinch's push (yoritaoshi), so the drive now waits for the hook.
- Fading a help (wins of 16 for median / p10 on p75 / p90 on p10). Each help has two parts, a
  reach (the thigh snap's, the slide's) and a strength (the thigh hold's, the slide's force).
  At level 0.5 with one part halved and the other full: grab, reach halved 3 / 9 / 9, strength
  halved 5 / 10 / 10 (full 13 / 4 / 11); hook, reach halved 0 / 8 / 9, force halved 2 / 6 / 2 (full
  3 / 9 / 8). Both halved, 0 / 4 / 2 for each move. Taking one part all the way out failed: the
  grab with flesh's 180 N hold 0 / 1 / 0 (A falls), the hook without the slide's reach 0 / 4 / 0.
  So `leg_lab.py`'s schedule (`LEG_FADE` "staged"): the part the move needs least halves first
  (level 1 -> 0.75; grab: strength, hook: reach), then the other halves (0.75 -> 0.5), then both
  fade together (0.5 -> 0). The scripted plans hold up to about 0.75 and are lost by 0.5. A dial on
  a drill should go slowly from there, where the policy has to need less help than a fixed script.

**Low stance** (built 2026-11-19, in rung `drills_advanced`): staying low (*koshi wo otosu*;
getting under them, *moguru*) is a modifier on any slot, not a slot, since push
from below and a sunk lift are both better for it. No new input: A's hip-height
command (`height_obs`, the one crouch_walk taught; `Wrestler.height_base` follows it,
so the height action stays relative to it) asks for `low_height` (0.78-0.9) x
standing in `low_share` (0.3) of episodes, any slot or own; 0 everywhere else, which
means "your own height". Paid `low_pay` (0.3) x style a step: half for the pelvis at
or under the asked-for height (`low_band` 0.05 above it fades out), half while
touching them for being under them (my pelvis / standing `low_under_margin` 0.05
below theirs / their standing). Added to `_full_pay`, so a win still pays at least
staying in contact. Wins count by the slot's own finishes. Descriptors: `low_hip`,
`low_under` (share of touching steps under them) in low episodes, `under` in the
others. Probe (drills_simple best at 10M, drills, 5 + 5 episodes): asked 0.81-0.87 it
already holds 0.82-0.88 and is under them 0.49-0.80 of touching steps, against
0-0.21 (once 0.59) unasked. A drills opponent never punishes a low stance; in bouts
the counter is the slap-down (pull), so in `sumo_styles` the bandit picks (slot,
height) and the opponent's height command goes in the privileged block.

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

**Rung `sumo_styles`**: after `sumo` (with sumo's behaviour costs). Stage `Sumo` plus `z`:
- Opponents: sumo's champions plus this rung's own pool. Opponents that have the
  strategy block get their own random `z`, so the league is varied for free.
- The opponent's `z` goes in the privileged block (critic only). A dodge should
  surprise the actor, but the critic predicts better knowing it.
- Gate: even with the sumo champion at `z = 0`. Each named slot's descriptor above
  its threshold when asked for. Each slot's win rate against the champion above a
  floor (~0.35), so no slot is a throwaway. The discriminator's accuracy on free
  slots above chance by a margin.
- Later, if one slot dominates: exploiter runs (AlphaStar league) that train only
  to beat the current learner, added to its pool.

## 2. Telling wrestlers apart in one policy

Goal (decided 2026-12-03): each wrestler fights in a style of their own, without
spending training on it, and a wrestler new to the roster (a recruit replacing a
retiree) is at full strength from their first bout, both piloting their own body and
facing everyone else. Stablemates never meet in a honbasho (`honbasho.py`
`schedule_day`), so there is no stable-specific training.

**The rule:** everything the policy conditions on is a feature a newcomer has too
(body, modifiers, a style drawn at birth). No wrestler ID, no learned per-wrestler
embedding (a recruit's would be untrained), no per-wrestler copies of the policy.

### What the actor sees of each wrestler

Own: height and weight z, the log of all 27 own `Modifiers` (the body block's
`MOD_FIELDS`, the trait block's `TRAIT_FIELDS`, the late block's `LATE_FIELDS`), and
handedness. The opponent: height and weight z, handedness, and their body block (below). The
tags reach the policy only as these effects, never as labels. Keep it that way: a
new combination of tags, or a Tag Tinkerer move, is just new numbers, not an unseen
label.

**Opponent body block** (built 2026-12-03, layout `v14_opp_body`): the log of the
opponent's modifiers. This is what makes trait-aware counter-play learnable ("don't
belt an Iron Grip", "don't trade stamina with a Diesel"), and since it is built on
features it carries over to recruits.
- Actor (`opp_body`, the last of its inputs): the 20 public ones,
  `athlete.OPP_PUBLIC_FIELDS`, what scouting would tell: strength by area, muscle
  speed, grip and grip resistance, friction, the glare, toughness, low centre, reach,
  leg length, suppleness, twitch, diesel, tachiai strength, dominant and off arm.
- Critic only (`opp_priv`, after `priv`): the 7 private ones,
  `athlete.OPP_PRIVATE_FIELDS`: stamina capacity, recovery, start stamina, pain
  tolerance, foot and touch feel, joint endurance.
- Both as shown (`SumoEnv._shown`), so body randomization's hidden errors stay hidden;
  zeros without an opponent. In `OPPONENT_COLUMNS` (`silence_unseen_opponent`, a
  blind `FrozenPolicy`); `load_init` widens older policies with zero weights on them;
  mirror map `same` (the arms are dominant / off, which handedness flips).
- Later: a noisy scouting report (the `shown` mechanism), their visible injuries
  (wraps) and their stamina.

### Staying general

Bout bodies stay randomized over the whole league (`body` at difficulty 1) for good,
not narrowed to the roster, and the gate's eval bodies stay off-roster percentiles.
That keeps a dark horse from beating policies that never met a body like theirs, and
a recruit from failing to pilot their own.

### Where individuality comes from

Two levels, both handed to a recruit on day one, neither costing env steps:

1. **Per bout: the tactics bandit** (section 3). Its prior comes from the
   wrestler's personality (`data/personalities.json`) and their record moves it.
   Build this first.
2. **Per career: a style vector `s`** (planned, if the bandit's individuality is too
   thin, e.g. every wrestler asked for "push" pushes the same way). A few constant
   numbers in the actor's input, drawn once when a wrestler is created and stored in
   their data file.
   - Training draws a fresh `s` for each side every bout, from the same prior, so a
     recruit's `s` is always one the policy has trained on.
   - It needs a reason to matter: a discriminator guesses `s` from the bout's
     descriptors (kimarite, `SlotTracker.descriptors`, contact and grip patterns) and
     pays a small bonus for a right guess (DIAYN; as a population, ADAP, Derek &
     Isola 2021). Pay it only once the win rate is adequate, so style costs a little
     win rate, set by its weight, and no extra episodes.
   - The opponent's `s`: critic only, as with `z`.
   - The Tag Tinkerer draws random `s` too, so styles aren't confounded with tags.

### Measuring how individual they are

Hold the body fixed and vary the style (or the bandit's prior). Compare the bouts'
fingerprints (kimarite, highlight categories, strategy descriptors) by
Jensen-Shannon distance, or use the discriminator's accuracy above chance (its
confusion matrix gives pairwise distances). Comparing two wrestlers on their own
bodies measures the bodies, not the styles. Across styles, a payoff table whose
cycles survive (Balduzzi et al. 2019) shows strategies that differ, not just
stronger and weaker versions of one.

### Not chosen

- **One fine-tuned copy per wrestler** (`scripts/finetune_roster.py`, train.py
  `--opponent-wrestlers` and the wrestler files' "policy", removed 2026-12-03; honbasho
  now runs everyone on one `--policy`). Each copy gets 1/42 of the data,
  forgets other bodies and rarer opponents, and a recruit meets 41 specialists.
  Measured differences would be mostly noise at any affordable budget.
- **Small per-wrestler adapters** tied to the shared policy by a KL penalty: the
  fallback if real per-wrestler weights are ever wanted. A recruit starts with an
  empty adapter, which is the shared policy itself.
- **Biasing who trains against whom** (e.g. by stable): it changes what the policy
  is good at, not what it does against a given opponent, so it adds no style.

## 3. The tactics bandit (`sumo/tactics.py`, new)

Outside the policy. It runs in `honbasho` (and in any bout that wants it). It
picks one arm per wrestler per bout: the K slots plus "your call". `BoutSpec`
carries the pick to the env. The bout result and the replay meta record it, so the
viewer and the announcer can say "tried a dodge".

Per wrestler (in their data file):

```json
"tactics": {"prior": {"push": 0.3, "strike": 0.15, "belt": 0.35, "pull": 0.1, "dodge": 0.03, "own": 0.07},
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

The split stays this way under the multi-expert actor (docs/multi_expert.md): the bandit chooses on
coarse, slow features across bouts (records, rivalries, personality), and the policy executes against
the opponent's actual body (from the switch-over it sees their every segment and, per hand, the
nearest surface: `opp_segs`, `reach`). The gate's weights are not a strategy and can't stand in for
the bandit: the experts are basis functions, unlabelled and spread evenly after distillation, and a
policy left to choose (`z = 0`) converges on one best response per body pair, the sameness the
bandit's personality is there to break.

Seed before any basho: `scripts/style_matrix.py` (new) runs bouts of arm × arm
across eval-body pairs. That gives a payoff table, the PSRO meta-game. It seeds
the global level and is the best single diagnostic for whether the strategies are
real.

Optional flavour: rank etiquette, e.g. a yokozuna's dodge prior near zero, and a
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
  watch for a charge or a dodge". The policy can learn to read it.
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
- Risk: the policy ignores `z`. It is K inputs among ~600 into the first layer.
  Watch per-slot descriptors and discriminator accuracy from the first chunk.
  The multi-expert actor (docs/multi_expert.md) already half-answers the old
  fallback (feeding `z` into every hidden layer by FiLM or concatenation): the
  gate reads `z` and routes on it, and with expert inputs "F" (xF, the chosen
  student) every expert reads it too. If the slots still stay the same, push the
  gate harder before writing network code: `train.py --input-lr strat=K` on `z`'s
  columns, or a gate that reads `z` at a larger scale.

## Order of work

0. Done: strategy block, named slots' shaping / finishes / descriptors, the style
   dial, the drill rungs (`drills_simple`, `drills_advanced`).
1. On the `sumo` rung (which sees `z = 0`, "your call"): log the per-bout
   descriptors (`SlotTracker.descriptors`) and the kimarite histogram at each
   generation. This shows what strategies emerge without help, and whether the
   drilled slots survive self-play.
2. Done: the opponent body block (2026-12-03). To do: the per-side set-back dial on
   `sumo`.
3. Rung `sumo_styles` (the drills' slots, plus dodge, in bouts), the opponent's
   `z` in the privileged block.
4. Discriminator and free slots.
5. `style_matrix.py` and `tactics.py` (priors from personality), wired into
   `honbasho`.
6. `z` in replay meta, the viewer and the announcer.
7. If the bandit's individuality proves too thin: the per-career style vector `s`
   (section 2), sharing step 4's discriminator.

Later, not needed for the drills: kimarite by score rather than ordered rules. Each
kimarite gets a score from the finish's features (smacking force near the end, both
bodies' velocities, grips, leg hooks, fall direction, ...) and the best score names it,
so near-misses and ties show up (the ordered rules hand them to whichever rule comes
first). Until then the names are labels only.
