# Reward audit: drills_advanced (and drills_simple, the rehearsed stages), 2026-12-19

The question for each of drills_advanced's episode types (push, pull, pull_still, belt, strike, dodge, lift, own) is
whether what the drill tries to teach pays enough to matter next to the per-step costs and the endings. It was
measured on episodes, not read off the code: the live policy played each type as training plays it and as the gate
judges it, and every reward term was summed per episode.

The strike session asked for this audit after finding a perfect blow paid +0.30 while head jitter cost about −0.17 a step.
Since then it has put `$SUMO_DRILL_HEAD_ALLOW=2.0` and `$SUMO_STRIKE_PAY_FULL=1` into `runs/ab_queue/switches.json`
(11:22, commit 2de50fd). Some gate batches here ran before that change and some after, on the same seeds. A reward
change doesn't change what a frozen policy does, so those pairs show exactly what the two switches change in the sums.
The pull/pull_still reward has its own investigation ("Pull/pull-still gate performance"). This report gives its
measurements and doesn't repeat that work.

## Summary (ranked findings)

1. **Lift pays the policy to drive B over, not to lift.** Lift has no standing pay (`hold_unpaid_slots`), so every
   step there is net cost. "progress" (B's pelvis toward the edge) is still paid in lift and is the largest positive
   term at the gate: +10.2 an episode, 36% of everything. Knocking B over ends the episode at 0 (off-slot,
   `off_slot_rest` 0). At the gate, 11 of 16 episodes end that way, each netting +3.6. The 5 that fall net −33. The lift
   shaping itself is ≤ 0 in all 16 gate episodes: −0.6 an episode, 14 of 16 never holding the belt. Staying in the
   drill costs, and ending it by driving pays.
2. **Lift's help is what lift's reward punishes hardest.** In helped training episodes the scripted help's "sink" and
   "stand" phases hang A's weight on B. B's ground force sits 0.3–0.7 of B's weight above that weight, and the lean cost
   (`LIFT_LEAN` 0.8 × style 0.9) charges −0.2 to −0.4 a step for it. 4 of 9 helped lifts score −23 to −54 on the
   slot's shaping, as much as a loss (−30) or more. Unhelped ones score +1 to +8. So the imitation label and the reward pull opposite
   ways on the same steps.
3. **The head cost was a flat tax, saturated at its cap.** The per-step raw cost is `min((acc / 5)², 4)`, so it stops
   growing at 10 m/s². In push, belt, own, strike and lift, the median head acceleration is 13.5–15.5 m/s² and 68–75% of
   steps sit at the cap. The new body's walk alone runs ~13 m/s²: the run rung measured 12.9 here, standing still
   (stand_perturbed) 2.1. At `head_allow` 0.5 this cost −0.13 to −0.19 a step: as much as the standing pay
   (0.13–0.15) and 1.3–3× the slot shaping. At allowance 2.0 (live since 11:22) it drops to −0.001 to −0.033 a step in
   every type but strike (−0.062). The cap is still below the walk's median, so the cost still can't tell a
   walking head from a violently jolted one: it has no gradient against real jolts.
4. **Strike's target barely pays, and the win is out of reach.** Before the switches, all blow pay came to +0.66 an
   episode against −47 of head cost, and living netted −0.064 a step. After them: blows +2.2, head −15, living
   +0.066 a step. A win still needs 3 open blows of ≥ 300 N before B goes over. The policy lands 1.1 an episode
   (of 21 open-hand contacts), so every gate episode is a loss (−30), 7 of 16 by the 4 s no-blow stall. Striking doesn't
   shake the head more than the rest of the episode does (13.1 vs 12.2 m/s² median), so the head cost doesn't punish
   the blow itself.
5. **Pull / pull_still: holding pays the most of any type, and the pull itself pays nothing that lasts.** Living pay
   is the highest of all types, 0.29–0.30 a step (hands on 0.13–0.14 of it). The slot's shaping (lean and yank
   potentials) nets −0.25 / −0.17 an episode at the gate, and "back" pays +0.6 to +3.6. Losing episodes collect
   1.2–2.5× the living pay that wins do before the −50 loss. With the head cost at allowance 2.0, a pull episode that
   holds and then falls now nets about 0 (+0.5 an episode; pull_still −1.3). This agrees with the pull session's
   reading (tip potential flicker, the yank a potential that nets zero, touching is what pays) and adds the term
   shares.
6. **The style dial fades events and steps alike, and the prize with them.** At style 0.3 a once-off event
   (a blow, a yank) pays 30% of its weight, the same fade as a term paid every step. The win's value also contains
   `style × shape_max`: lift's win is worth 205 at training's style 0.9 and 115 at the gate's 0.3, pull's 215–229
   against 135.
7. **The horizon is 2 s.** γ 0.99 at 50 Hz: a reward 1 s ahead counts ×0.61, 2 s ×0.37, 3 s ×0.22. Strike's three
   blows and lift's 1 s stay-up window (`lift_drop`) put the prize 2–4 s past the act that earns it.
8. **Healthy: push, belt, dodge, own.** In each, the target is paid per step at or above the (post-switch) costs,
   and the win (115–144) is reached 8–14 times in 16 at the gate. Push and own also pay +40 for an off-slot finish
   (`off_slot_kept`), 29% of a win.
9. **A reading trap.** Potential-shaped terms (hand_reach, pull's tip, the yank, their `shaping_end` close) sum to
   less than zero over an episode by construction: Σ(γΦ′ − Φ) = −Φ₀ − (1 − γ)ΣΦ. Judge them by their discounted
   sums (column "disc/ep"), as PPO sees them, never by undiscounted totals or the shape of a reward graph.

Ranked proposals are at the end.

## Method and commands

- Policy: a copy of `runs/_live/median_drills_advanced/latest.zip` (with `_vecnormalize.pkl` and `rung_start.txt`)
  taken 2026-12-19 10:55, at `runs/reward_audit/snap/`. Switches: importing `sumo` loads
  `runs/ab_queue/switches.json`.
- Tool: `scripts/reward_audit.py` (new; reads the reward, changes nothing). It plays episodes as `probe.py` does
  (`rung_env.worker_env`: training's dials and per-type difficulty, or the gate's with `--unassisted`, shikiri starts all
  the way down). Each step it records `env._last_terms`, the raw head cost and acceleration, the slot shaping (the
  "style" term) and the tracker's lift share and yank. Results go to `runs/reward_audit/*.json`, one record per
  episode.
- 16 episodes per type, seeds 11000–11015, at training's dials and at the gate's. The rehearsed stages and
  drills_simple got 12 episodes each at the gate's dials (rehearsal plays curricula finished).

```powershell
.venv\Scripts\python.exe scripts\reward_audit.py --model runs\reward_audit\snap\latest.zip --goal strike --n 16
.venv\Scripts\python.exe scripts\reward_audit.py --model runs\reward_audit\snap\latest.zip --goal strike --n 16 --unassisted
.venv\Scripts\python.exe scripts\reward_audit.py --model runs\reward_audit\snap\latest.zip --stage goto_opponent --n 12 --unassisted --out runs\reward_audit\rehearse_goto_opponent_-.json
.venv\Scripts\python.exe scripts\reward_audit.py --report runs\reward_audit\drills_advanced_*_gate.json
```

Training's per-type difficulties when the snapshot was taken (`difficulty.json`):
- push, belt, strike: 1.3; dodge, own: 1.5. All five train at their dials' tops, style 0.3, no hand-hold.
- pull 0.24, pull_still 0.10, lift 0.14: style 0.83 / 0.93 / 0.90, helped in about half the episodes.

**Batch timing: which reward each batch measured.**
- **Training as it runs today:** the train-dial batches and the first gate batches ran with both switches off
  (`head_allow` 0.5, strike's blow pay faded). That is what ik_cap's phase-1 arms train on, and the ladder until
  phase 2.
- **From ik_cap's phase 2 on:** the gate batches of all eight types were re-run with `$SUMO_DRILL_HEAD_ALLOW=2.0` and
  `$SUMO_STRIKE_PAY_FULL=1` set (from switches.json), on the same seeds. The off-switch copies of belt, own and
  pull_still are in `runs/reward_audit/allow05/`; for the other five, the "0.5" columns quote the first run.
- Tables marked "0.5" or "2.0" say which.
- To get either case on purpose, set both variables in the environment before the probe: empty for today's
  training, or the values above.

## How a drill's reward is built (what the numbers below are made of)

Per step (`Drills.evaluate`, `Stage.posture_terms`; dt 0.02 s):

| term | what | size a step |
|---|---|---|
| task | alive 0.1 + facing 0.1, from first touch (dodge: always; lift: never) | ≤ 0.2 |
| hands_on | 0.1 a hand touching them (belt: on the belt; dodge, strike, lift: none) | ≤ 0.2 |
| low | the low stance, in the share of episodes that ask it, × style | ≤ 0.09 at style 0.3 |
| progress | 0.4 × their pelvis toward the edge (rate; pull: a tip potential), every slot but strike | ≤ 0.4 |
| hand_reach | potential: hands toward their spots on B | small, closes at 0 |
| style | the slot's shaping (`SlotTracker.step`) × the style dial | slot's own |
| head | −0.1 × max(0, 1.5 s average of min((acc/5)², 4) − head_allow) | 0 to −0.35 |
| cocon, effort, lock_*, jerk, bound | posture costs | ~−0.03 together |

Endings:
- **win:** 10 + full pay / (1 − γ). Full pay is 1.05–2.2 a step, so a win is worth 115–230 at the moment it happens.
- **loss:** −(10 + the rest of the episode at stay pay), so −30 where no hands-on pay is due (strike, dodge, lift), else −50.
- **off-slot finish:** 0 (push and own: the rest of the stay pay, +40).
- **strike, a non-win, non-loss end:** also gives back its standing pay (`stand_back_slots`).

## Across the types (gate dials, allowance 2.0, 16 episodes each)

Per step, means over all steps:

| type | pass / lost / other | length s | living pay (task+low+hands) | slot shaping | head (0.5 → 2.0) | other costs | return/ep |
|---|---|---|---|---|---|---|---|
| push | 8 / 3 / 5 | 3.0 | 0.247 | +0.050 | −0.144 → −0.033 | −0.031 | 114.6 |
| belt | 8 / 3 / 5 | 2.6 | 0.179 | +0.072 | −0.129 → −0.026 | −0.034 | 88.9 |
| own | 14 / 2 / 0 | 2.6 | 0.243 | 0 | −0.125 → −0.022 | −0.031 | 146.8 |
| dodge | 14 / 0 / 2 | 4.0 | 0.177 | +0.084 | −0.063 → −0.001 | −0.027 | 161.6 |
| strike | 0 / 16 / 0 | 4.9 | 0.157 | +0.009 (0.003 faded) | −0.192 → −0.062 | −0.029 | −12.0 (−45.5 before) |
| pull | 1 / 14 / 1 | 4.3 | 0.302 | −0.001 | −0.103 → −0.005 | −0.028 | 11.6 |
| pull_still | 0 / 13 / 3 | 4.2 | 0.286 | −0.001 | −0.095 → −0.007 | −0.028 | 3.0 |
| lift | 0 / 5 / 11 | 2.5 | 0 | −0.005 | −0.128 → −0.025 | −0.032 | −7.9 |

Training dials (allowance 0.5 throughout):

| type | pass / lost / other | style | helped | living pay | slot shaping | head | return/ep |
|---|---|---|---|---|---|---|---|
| push | 10 / 4 / 2 | 0.30 | 0 | 0.233 | +0.046 | −0.133 | 102.8 |
| belt | 9 / 3 / 4 | 0.30 | 0 | 0.191 | +0.083 | −0.135 | 89.0 |
| own | 11 / 5 / 0 | 0.30 | 0 | 0.243 | 0 | −0.138 | 98.5 |
| dodge | 10 / 3 / 3 | 0.30 | 0 | 0.179 | +0.079 | −0.065 | 113.4 |
| strike | 1 / 15 / 0 | 0.30 | 0 | 0.147 | +0.003 | −0.184 | −35.5 |
| pull | 6 / 10 / 0 | 0.83 | 8 | 0.353 | −0.006 | −0.119 | 82.6 |
| pull_still | 6 / 7 / 3 | 0.93 | 10 | 0.284 | +0.004 | −0.083 | 82.5 |
| lift | 0 / 6 / 10 | 0.90 | 9 | 0 | −0.084 | −0.088 | −23.0 |

### The head cost: floor per type

Head acceleration (m/s², at the head site, per 0.02 s step), gate dials; steps over the raw cost's cap (10 m/s²):

| type / stage | p10 | p50 | p90 | at the cap | 1.5 s average of the raw cost |
|---|---|---|---|---|---|
| stand_perturbed (standing) | 0.9 | 2.1 | 10.7 | 9% | — |
| harder_perturbed | 2.1 | 4.8 | 11.6 | 16% | — |
| recover | 4.4 | 8.5 | 20.2 | 36% | — |
| run (rung) | 5.9 | 12.9 | 24.0 | 59% | 1.95 |
| goto_opponent | 5.5 | 12.4 | 28.2 | 60% | (per step) |
| dodge | 3.0 | 6.4 | 14.2 | 22% | 1.12 |
| pull | 3.8 | 8.0 | 15.2 | 31% | 1.51 |
| pull_still | 3.4 | 8.0 | 18.1 | 35% | 1.46 |
| own | 6.3 | 13.5 | 26.1 | 68% | 1.71 |
| strike | 6.3 | 13.5 | 25.6 | 68% | 2.32 |
| push | 6.5 | 14.0 | 26.3 | 69% | 1.84 |
| belt | 6.4 | 14.2 | 28.7 | 69% | 1.71 |
| lift | 7.1 | 15.5 | 30.6 | 75% | 1.74 |

- The types where A walks in and drives (push, belt, own, strike, lift) sit at the walk's level. Those where A mostly
  stands, or steps aside (dodge, the pulls), sit lower.
- **Strike's blows:** within 0.3 s of a paid blow the median is 13.1 m/s², against 12.2 elsewhere in strike's
  episodes (1831 / 2100 steps).
- **The IK swing:** with `$SUMO_IK_CAP=0.05` (untrained, same seeds) push's median goes 14.0 → 15.4 and strike's
  13.5 → 13.8. The IK error cap doesn't lower the floor, at least before training on it
  (`runs/reward_audit/ikcap_*_gate.json`).

## Per type

### push (healthy)

- **Target: the press**, `tanh(push / 0.6 W) × style`. It pays ≤ 0.30 a step: 0.10 a step on the 50% of steps it pays,
  +7.5 an episode at the gate. hands_on adds 0.2 a step while pressing, and progress +15.6 in a win.
- **Against the costs:** at allowance 0.5 the head took −0.144 a step, more than a typical press step (0.10). At 2.0
  it takes −0.033.
- **Endings:** a win pays 138 (8/16). An off-slot finish keeps the rest of the stay pay, +40 (5/16: hikiotoshi,
  tsukidashi...). A loss is −50.
- **Verdict:** the press pays well above the costs now, and the win is reachable.

### belt (healthy)

- **Target: a belt grip**, 0.5 a hand (+0.25 inside) × style. That is 0.15 a hand a step, 0.45 for two inside grips,
  paid on 25% of steps at the gate (+9.3 an episode), plus hands_on 0.1 a hand on the belt.
- **Against the costs:** one grip outpaid even the old head tax (0.13). The win pays 136 (8/16).
- **Off-slot finishes (5/16)** end at 0 having collected +5.8 of progress. That isn't a farm (they net +16.9 against a
  win's +184).
- **Verdict:** sound.

### dodge (healthy)

- **Target:** stepping off their line pays up to 0.3 a step (60% of steps, +16.7 an episode at the gate). Closing in and
  long touches cost.
- **Head:** dodge has the lowest floor of the drills (6.4 m/s² median); at allowance 2.0 its cost is nil.
- **Endings:** 14/16 wins at 117.6.
- **Verdict:** sound.

### own (healthy by construction)

- No slot shaping. Living pay 0.243 a step and the win (137, 14/16) carry it.

### strike (target too small, win out of reach; the strike session's)

Gate, same 16 seeds, before and after the switches:

| per episode | allowance 0.5, blow pay faded | allowance 2.0, `STRIKE_PAY_FULL` 1 |
|---|---|---|
| blow pay (style term) | +0.66 | +2.20 |
| rhythm | +3.31 | +3.31 |
| standing (task) | +37.8 | +37.8 |
| head | −47.1 | −15.1 |
| cocon + effort + locks | −7.1 | −7.1 |
| outcome | −30.0 | −30.0 |
| return | −45.5 | −12.0 |
| living net a step | −0.064 | +0.066 |

- **What A lands:** 21 open-hand strikes an episode, 1.1 of them ≥ 300 N (`hit_blows`). A win takes 3 before B goes
  over (`STRIKE_WIN_BLOWS`). One full blow pays 1.0 now, about 16 steps of strike's remaining head cost.
- **Endings:** every gate episode is a loss: 9 A down or out, 7 the 4 s no-blow stall. The stall is a loss, −30
  whatever the timing.
- **Striking doesn't shake the head** (see "The head cost: floor per type"). The extra head cost strike carries over
  push (2.32 vs 1.84 averaged) is the whole episode's, not the blows'.
- Left to the strike session (its switches went live at 11:22): what's left is reaching 3 hard blows. Its pay still
  only matters if the policy can get there inside the 2 s horizon (finding 7).

### pull and pull_still (the pull session's; measurements only)

- **Gate:** pull 1/16, pull_still 0/16.
- **The slot's shaping** nets about zero. Pull, gate: +8.9 an episode positive and −9.2 negative, max step +1.3 /
  −1.4. Training at style 0.83: ±26 an episode, steps of ±4.2.
- **Progress (the tip potential)** sums −4.3 / −4.4, and its close (`shaping_end`) −9.1 / −5.5. Discounted, they're
  +0.7 / +0.5 and −1.0 / −0.6 (finding 9).
- **What does pay** is touching and standing. Living pay is 0.30 a step, hands_on +29 an episode.
- **Losing pull episodes earn more living pay than winning ones.** Pull at the gate: lost +68 (task + low + hands)
  against the one win's +31. Pull at training dials: lost +94, win +58. pull_still at training: lost +64, win +42.
  The −50 loss then claws it back. With allowance 2.0 a pull loss nets +0.5 an episode; a pull_still loss −1.3.
- The new stall rule (4 s without a fresh pull is a loss) is what now stops a hold from paying. It doesn't make a pull
  pay.
- These agree with the pull session's reading. Its two changes (low-passing the free share, `pull_free_tau`; pay for
  moving B, `pull_move_w`) target exactly the "slot shaping nets zero, touching pays" split measured here.
- **Code these numbers predate.** Every pull / pull_still batch here ran before e5df107 (11:43: `pull_free_tau` 0.3,
  `pull_move_w` 10) and 328394b (16:17: `pull_runner_share` 0.5, half of pull's B goto_opponent's leaning dummy).
  They include 112658d (the pull stall). To see what those changes did to the split above, re-run
  `scripts\reward_audit.py --goal pull` and `--goal pull_still` on the same seeds (11000-11015) at today's commit.

### lift (drowned and inverted)

Gate (allowance 2.0):

| ending | n | progress | lift shaping | head | outcome | return |
|---|---|---|---|---|---|---|
| off-slot (B knocked over: tsukitaoshi, tsukidashi, oshitaoshi, yoritaoshi, sukuinage, hikiotoshi) | 11 | +11.3 | −0.52 | −2.4 | 0 | +3.6 |
| A lost | 5 | +7.7 | −0.75 | −4.6 | −30 | −33.1 |

- **At the gate:**
  - 14 of 16 episodes never held the belt; the honest lift share peaked at 0.02–0.23 (`lift_share_peak`).
  - The lift shaping was never positive. The belt grip pays nothing in lift (`hold_unpaid_slots` takes `belt_pay`
    back), the carry pays 0.8 × share × style (≤ 0.24 a step at the gate), and the lean costs 0.8 × lean × style.
- **Per step:**
  - Living pay is 0 by design (standing pay in lift paid a stall, `hold_unpaid_slots` since 2026-12-13).
  - The costs still run at −0.057 a step (−0.16 at allowance 0.5).
  - Progress, B toward the edge, is still paid in lift: +10.2 an episode, the largest positive term (36%).
  - So staying costs, driving pays, and knocking B over ends it at 0.
- **Training's unhelped episodes** (style 0.9) do lift: belt held, share 0.3–0.5, shaping +1 to +8. They end by
  yoritaoshi in about 1.2 s, an off-slot 0. The drop rule asks A to stay up 1 s after a lift finish.
- **Training's helped episodes:** the slot's shaping comes to +4 to −54 an episode (4 of 9 at −23 to −54). Probed per
  phase of the lift script (a one-off probe, 6 helped episodes, below):

  | script phase | steps | lean (× B's weight) | slot shaping a phase |
  |---|---|---|---|
  | pull (reach, grip) | 15–30 | 0.00–0.33 | −6 to +4.5 |
  | sink | 45–86 | 0.31–0.43 | −7 to −22 |
  | stand | 34–60 | 0.51–0.70 | −13 to −26 |

  The help's sink and stand phases hang A's weight on B (B's ground force up to 1.7 × their weight). The lean cost then
  charges the imitated action −0.2 to −0.4 a step, more than a loss over the episode.
- **Verdict:** the lift isn't paid enough to matter at the gate. What is paid (progress, the end of the cost stream)
  teaches driving B over. The help teaches a posture that the reward charges for.

### drills_simple (same code as drills_advanced's push and pull; gate dials, allowance 2.0, 12 episodes)

- push: 9 pass / 1 lost, return +126, the same split as drills_advanced's push.
- pull (no yank, `off_slot_rest` 1): 6 pass / 2 lost / 4 other or time.
  - Slot shaping nets −0.04 an episode; living pay is hands_on +41 and task +51.
  - Head is −26 an episode: this batch kept allowance 0.5, as drills_simple has no switch run of its own here.
  - The pull session's finding holds here too: touching pays, the pull doesn't.

### The rehearsed stages (gate dials, 12 episodes, per-step head cost: no window or allowance)

| stage | pass | head share of the return | head a step | the pay a step it sits against |
|---|---|---|---|---|
| stand_perturbed | 6/12 (6 time) | 4.5% | −0.06 | task 1.33 |
| harder_perturbed | 4/12 (4 time) | 6.7% | −0.12 | height + track + gait ~1.35 |
| recover | 6/12 (6 time) | 4.6% | −0.09 | height + track ~1.6 |
| run | 6/12 (8 time) | 3.5% (window 1.5 s, allowance 2.0) | −0.04 | speed + track + gait ~0.7 |
| goto_opponent | 10/12 | 14.1% | −0.30 | task 0.48, win 105 |

In the rehearsed stages the head cost is small next to their pay, except in goto_opponent. There it pays per step with
no window: −43 an episode against task's +69, 60% of steps at the cap. goto_opponent passes 10/12, so nothing is
drowned. It is the one place left where the per-step cost runs at the walking floor's full price.

## Proposed changes (ranked)

1. **Lift: stop paying the drive, and stop making the drill's end a relief.**
   - **(a)** Add lift to `no_progress_slots`, or pay progress in lift only while carrying past `LIFT_FLOOR`. Today it is
     36% of lift's gate reward and rewards the opposite of a lift.
   - **(b)** Make leaving the drill early no better than staying. Either charge an off-slot finish in lift the costs
     still to come (as `stand_back_slots` charges strike), or pay a small standing amount in lift that just covers the
     posture costs (~0.06 a step now) without paying a stall.
   - Probe untrained on the gate seeds, as here: the off-slot episodes' return should drop below the staying ones'.
   - Counterfactual from this audit's gate episodes, (a) alone: the off-slot endings go from +3.6 to −7.7 an episode
     (discounted +0.6 → −3.3), the losses from −33.1 to −40.9. Knocking B over then no longer pays. Staying still
     earns nothing either until the lift pays something at the gate, so (a) wants (b) or a lift-paying start
     (the help) beside it.
2. **Lift's help vs its lean cost.**
   - The script's sink and stand phases are charged −0.2 to −0.4 a step for leaning on B. Either the script should
     carry B on the way up (the stand phase as a lift, not a hang: check with `scripts\lift_check.py` and the weight
     gauges), or the lean read should leave out the steps where the help moves A.
   - The second needs the care `docs/hand_holds.md` asks for. The help's action is imitated, so the reward on those
     steps should agree with it.
3. **Head cost: the cap, once the allowance has settled.** `head_allow` belongs to the strike session (its
   `$SUMO_DRILL_HEAD_ALLOW` 2.0, from ik_cap's phase 2). It measured the same floor from frames: running-average medians
   strike 2.19, push 2.09, lift 2.12, belt 2.02, own 1.96, pull 1.46, pull_still 1.40, dodge 1.00, run 2.17,
   stand_perturbed 0.34. The raw cost before the first touch is already 2.5–2.9 in strike, push, own and belt, so the
   floor is the new body's walk. This audit's numbers agree (table "The head cost: floor per type").
   - What's left after the allowance: the raw cost still caps at 10 m/s², below the walk's median (13–15 m/s² in the
     driving drills), so 68–75% of steps sit on the cap.
   - A later step, after that switch: raise `head_jitter_scale` for the drills, e.g. to 14 (the cap at 28 m/s², about
     p90), with the allowance moved to the same walking floor in the new units (about 0.9–1.2). A smooth walk then
     costs nothing and the jolts over it are charged by size.
   - The same for goto_opponent, the only rehearsed stage where the per-step cost runs at the floor's full price:
     give it the window and allowance the run rung has.
   - Replayed offline on this audit's gate episodes (each step's head acceleration through the cost's formula,
     the 1.5 s window kept):

     | per step | now (scale 5, allowance 2.0) | scale 14, allowance 0.9 | scale 14, allowance 1.2 | steps capped at scale 14 |
     |---|---|---|---|---|
     | push | −0.034 | −0.014 | −0.008 | 10% |
     | belt | −0.027 | −0.014 | −0.007 | 13% |
     | own | −0.022 | −0.008 | −0.002 | 8% |
     | strike | −0.062 | −0.013 | −0.004 | 6% |
     | lift | −0.026 | −0.014 | −0.006 | 14% |
     | dodge, pull, pull_still | ≤ −0.007 | ≤ −0.001 | 0 | 1–2% |

     Rescaled, the cost tracks how hard the jolts are instead of sitting on the cap, and on average it is smaller
     still. `head_jitter_weight` can then be set for how much a jolt should cost. Today a step's cost can't tell a
     15 m/s² walk from a 30 m/s² slam.
   - Needs an A/B (it changes every type's reward), after the strike session's switches have settled.
4. **Strike: the win's 3-blow bar against what the policy lands (1.1 hard blows an episode).** Not the blow pay or the
   head allowance (the strike session's): with both switches set, what stands between the policy and a win is the bar
   itself. A
   curriculum dial on `STRIKE_WIN_BLOWS` (1 → 3), or on `STRIKE_HIT`, would give the win back a gradient. Today every
   strike episode is a −30 loss whatever happens in it.
5. **Pull / pull_still: as the pull session proposes** (smoothed free share; pay for moving B while pulling). One more
   measured point for it: hands_on (0.1 a hand a step) is the largest per-step pay in pull. Gating it on the hold doing
   something (a pull within the last N s, as the stall rule already reads it) would stop paying the hold the stall
   then punishes.
6. **The style fade: fade event pays less than per-step pays, and keep the prize fixed.**
   - Strike's blow pay is the strike session's (`$SUMO_STRIKE_PAY_FULL`, unfaded from ik_cap's phase 2); noted here
     only as the precedent. The yank and lift's carry are still faded with the per-step terms. A floor for those
     event pays (e.g. 0.6 rather than 0.3) would be the same idea applied to them.
   - The win's value shrinks with style through `_full_pay`: 205 → 115 for lift as it graduates. A win worth the same
     at every difficulty would keep the outcome from losing weight just as the shaping does.
7. **The horizon (a question, not a proposal yet).** γ 0.99 at 50 Hz sees 2 s. Strike's three blows and lift's lift
   plus 1 s stay-up are 2–4 s acts; a win at their end counts ×0.2–0.4 from where they start. Worth keeping in mind
   when a type's shaping is faded hard: the win can't stand in for it from 3 s away.
8. **Viewer / logs:** show the discounted sum beside potential terms, or plot the potential Φ rather than its
   difference, so the reading trap of finding 9 doesn't recur.

Not proposed: the posture costs other than the head (cocon, effort, locks: −0.03 a step together, 1–5% of any
type's return) are small everywhere.

## Files

- `scripts/reward_audit.py`: the tool.
- `runs/reward_audit/drills_advanced_<type>_<train|gate>.json`: the batches. The gate batches are now at allowance
  2.0; belt / own / pull_still at 0.5 are in `allow05/`.
- `runs/reward_audit/rehearse_<stage>_-.json`, `rehearse_drills_simple_<push|pull>.json`, `ikcap_<push|strike>_gate.json`.
- The per-phase lift probe was a one-off script (helped lift, seeds 11001, 11003, 11004, 11015, 11020, 11021). Its
  numbers are in the lift table above.
