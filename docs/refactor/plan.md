# The Nov 2026 refactor: plan and log

Working notes for the refactor started 2026-11-24 (overnight, unattended until ~9am). Delete
this folder once everything here is done or moved into the permanent docs. Audits made at
the start: `audit_orphans.md` (dead code, flags, layout, renames), `audit_helpers.md` (every
rung's hand-holds against docs/hand_holds.md), `research_gait.md` (locomotion literature).

## Decisions (the user's, 2026-11-24 before the night)

- Retired inputs and outputs are removed from the layout, not left as dead dims; trained
  policies are carried over by slicing their weights.
- The run's top speed is ring-limited, ~4 m/s, Froude-scaled per body (not 6.8 m/s).
- harder_perturbed (0.75) and recover (0.6), both passed by hand before, keep their
  thresholds; the new sequential gate decides. If they stall again: document and hand-pass
  with evidence.
- Overnight: OK to stop, archive and relaunch the ladder.

## The two questions asked

1. *Preserving the policy through the rungs.* The detour machinery as it is: the new
   layout's policy is the old one with its last two action rows dropped (`train.load_init`
   does it on load), and the march and sprint it loses were never used off the run rung
   (measured: docs/locomotion.md). The forward command past +1 is the only behaviour change,
   and only the run rung ever asked for it. So the rungs below run keep their policies;
   the run rung re-climbs on the new gait; rungs above it are forward-checked as before.
2. *Gates skipped rather than fixed.* Two were passed by hand: harder_perturbed (0.75 per
   body; median 0.69, tiny 0.69, short_heavy 0.70 for 50M steps) and recover (0.6; only the
   giant's sideways catch starts short). goto_facing was extended by hand once (short_heavy's
   end distance 0.32 m vs 0.3). All three are exactly where the old min-over-bodies rule
   missed good policies most (at true 0.8 on every body it passed 71% of checks; now 94%).
   Re-gated under the sequential gate on 2026-11-24 (80 episodes per body, their own best.zip):
   - harder_perturbed (0.75): median 0.68, giant 0.73, tiny 0.75, tall_light 0.75, short_heavy
     0.67 - honestly just short, not unlucky. The hand pass let through a policy ~0.05 under.
   - recover (0.6): median 0.55, giant 0.60, tiny 0.59, tall_light 0.59, short_heavy 0.64 - at
     the line on every body (a coin flip), so the hand pass was reasonable.
   - goto_facing (0.7, held 0.8): median 0.76, giant 0.69, tiny 0.72, tall_light 0.74,
     short_heavy 0.76 (held 0.94-0.98 everywhere) - passes on four bodies, the giant 0.01 under:
     at the line, as its 11-21 pass was.
   Neither threshold was changed (your call); both rungs stay passed. If they should re-climb
   to an honest pass, say so: they would climb as detours under the run rung.

## Done

- **Sequential gate** (docs/gate_test.md, `sumo/gate.py`): Wilson / normal intervals,
  Bonferroni over bodies, batches doubling to 80 per body in parallel, paired comparisons
  on the common prefix. Smoke-tested on stand_perturbed (decided a miss at n=10).
- **One speed command** (docs/locomotion.md): `A_SPRINT`, `A_MARCH` and everything behind
  them removed (gait, wrestler, env, stages, train, symmetric_ppo, opponent, mirror,
  help_check, live, leg_lab, check_mirror, walk_lab, tune_gait `--space jog`); the
  `Run` stage's sprint hand-hold, sprint label, sprint seed, label floor, per-dim label
  weights, `command_led`, `gait_honest`, `--march-apart`, `--anchor-free`; the run guide
  (mocap) code and data. Deleted scripts: step_apart, imitate_walk_ab, sprint_seed,
  build_run_guide, mocap_dump.gd, mocap_lab (.py/.gd/.tscn), lift_probe.
- **Self-distillation teacher fix** (audit_helpers.md, its top finding): rehearsed drills'
  cue rows on a rung whose own stage isn't in cues mode (the run rung) were distilled
  toward the *live* policy, the setup that collapsed goal_distill v1. train.py now loads
  the frozen teacher whenever any rehearsed stage uses cues. May explain some of the run
  rung's "goto_opponent FORGOTTEN" forward checks.
- help_check.py: default policy path follows run_dirs (it crashed as shipped).
- The stat card's sprint chevron shows the forward command past +1 on new replays.
- Walk lab: the server passes forward commands up to c_top (it clipped to 1), the panel's
  JOG section edits the jog params, F / right trigger / the run slider take the command
  toward c_top (`--cmd=2,0` asks 2 m/s directly). Checked with a 3x3 still at 2 m/s.
- runs/ tidied: 119 archived run folders and 56 loose experiment files moved to
  runs/_archive/ (index in its README.md; nothing deleted). Note: git tracks only
  runs/<name>/best|latest*, so archived runs drop out of the next commit's tree (they stay in
  history). runs/_archive/median_run_v3 is the sprint-era run rung.
- Noise-aware checks, audited: the gate (now sequential), best.zip swaps and forgetting
  (paired, PAIRED_Z), help_check gap and probe comparisons (probe_stats: Wilson, McNemar,
  seeds needed) are noise-aware; walk_lab / tune_gait / snapshot_check are deterministic.
  Fixed-seed labs (leg_lab --levels, strike_lab) print raw counts: pipe them through
  probe_stats-style intervals if they ever decide something.
- A bug found and fixed in the new gate on its first real use: metrics an episode never
  reported came back as NaN when batches merged (goto_facing's `held`), failing every body;
  fixed in gate.records / body_verdict. The ladder process started before the fix (02:27)
  still has the old code until it restarts; it only matters for a pass decision on a rung
  with such a metric (not run).

## The jog tune (2026-11-24)

`tune_gait.py --space jog` (CMA-ES, 22 min, 525 evals, stopped when its restarts collapsed):
score 0.69 -> 1.57; survives 18 of 54 (9 bodies x 1.0 / 1.5 / 2.0 m/s, a turn, a stop, a shove)
against 0 of 54 with the hand-set defaults, track 0.54 where it survives. Its set (in
data/gait_params.json): period_jog 0.82 (slower, not quicker), swing 0.50, lift 0.20, crouch
0.10, no sway, place_gain 0.17, support_gain 0.51, torso_kp 2.0, stride_lead 0.2 (strides track
the body's own speed, barely leading it: the speed has to come from the policy), stride_tau
0.49, v_jog 1.94. Short of the bar (scripted ~1.5 m/s on light and middle bodies); the run rung
starts on it anyway, as the policy already balanced 2 m/s over the 0.6 m/s walk. Log:
runs/tune_jog_v1.log.

## The run rung re-climb (live log: runs/ladder.log)

- 02:27 started from v3's latest (existing-policy eval at the new 4.1 m/s top: success 0.03,
  track 0.29).
- Chunk 1 (5M steps): training difficulty 0 -> 0.149 (v3 managed 0.006 in its first 5M and
  0.049 by 10M: the speed command climbs ~25x faster than the sprint did); the gate eval at the
  dials' tops is flat (success 0.02, track 0.25), as expected that early.
- Chunk 2: difficulty 0.149 -> 0.213; gate success 0.05, track 0.27. Forward check: goto_opponent
  FORGOTTEN (0.50 vs the pre-run policy's 0.65), inherited: v3's own checks had it at 0.48-0.55,
  and this climb starts from v3. drills_simple -0.14 +- 0.07 (just inside). Watch these.
- Chunk 3: difficulty 0.213 -> 0.249 (slowing); gate success 0.03, track 0.29; drills_simple now
  forgotten too (0.30 vs 0.50). Cause found: the rehearsal teacher leaned toward stages slipping
  from a remembered success, and only regression's forgotten rungs had one; the forward stages
  kept their base share (~7%) however far they slipped. Changed (ladder.train_chunk): the
  forward stages the last forward check found forgotten are remembered at their pre-rung gate
  success too. Ladder restarted 04:36 to pick it up (and env.reset's gravity). Check: do
  goto_opponent and drills_simple come back over the next chunks? If not, the anchor (1.0) or
  the rehearsal share (0.4) are the next levers.
- Chunk 4 (after the 04:36 restart): difficulty slid back 0.249 -> 0.223; gate success 0.04,
  track 0.28. drills_simple came back (0.42 vs 0.50: ok); goto_opponent worse (0.44 vs 0.65),
  its rehearsal share only 0.07 -> 0.09 for a slip of 0.15 (teacher.SLIP_GAIN).
  Probe of that policy at the training dials (runs/probe/run_jog_c4, deterministic, 24 seeds
  each): standing starts 15/24, walking starts 16/24, every failure a fall (none fell short on
  speed). Training's sampled success sits ~0.35, under DIFFICULTY_UP 0.5, so the difficulty
  holds: exploration noise costs falls, as on harder_perturbed. Not changed overnight. Levers
  for you: lower the run rung's ent_coef / action noise, or DIFFICULTY_UP for this rung; a
  stronger SLIP_GAIN (or a floor share) for forgotten forward stages; and whether the jog
  prior helps at all (an A/B with v_jog / stride_lead set so the generator stays the walk past +1).
- Chunk 5: difficulty 0.239, gate success 0.04, track 0.315 (slowly up from 0.29). Forward:
  goto_opponent still forgotten (0.50), drills_simple back under (0.32 vs 0.50): oscillating.
  Left running unchanged from here (the remaining levers above are tuning calls for you).
- Chunks 6-7 (06:41, 07:22): difficulty 0.212, 0.219; gate success 0.05, 0.03; track 0.30,
  0.31: flat. jog_share stays ~0.003 (the policy never gets the stride speed up to where the
  jog params come in). Forward check at 07:24: everything ok for the first time
  (goto_opponent 0.56 vs 0.65, drills_simple 0.46 vs 0.50), so the remember fix holds the
  older stages; the run rung itself is what's stuck.
- 08:53 (with you): stopped mid-chunk 8 and added stages.Run's "ramp" episode type (asked speed
  rising evenly 0 -> top over the "ramp" dial, 5 s -> 1.4 s, then held 3 s; success also needs the
  hold's hips speed >= 0.7 x top; logs ramp_fall_v / ramp_fall_fr / ramp_hold_fr), every type's
  rise rate now top / ramp time (was a fixed 3 m/s^2), speed dial floor 0.35 -> 0.2. Shares ramp
  .35, stand .2, walking .15, shikiri .15, lunge .15; ramp starts at difficulty 0 (difficulty.json
  edited, old copy difficulty_before_ramp.json). snapshot_check has a "ramp" case (ok). Probe
  numbers in docs/running.md. The gate now includes ramp episodes at full dials (4.1 m/s in
  1.4 s, held 3 s at 0.7 x): check that's the bar you want. Restarted from latest.zip.
- Flight by speed (with you, ~09:40): GaitParams.swing_fly / v_fly0 / v_fly1, the gait clock's
  stance windows and the touchdown bonus following Gait.swing_now (docs/locomotion.md "Flight by
  speed"). Off-path checks: snapshot_check ramp ok; paired ramp probe (16 x difficulty 0.5 / 0.75
  / 1) and walk_lab --eval --run identical on and off. Found while checking: the policy asks the
  gait for at most ~1.3-2.0 m/s (forward command 1.2-1.7) while the ramp asks for 3.3, the body
  reaches ~1.2-1.5 m/s, and just before falling the policy drops its command under 1; so flight
  (from 1.8 m/s of stride speed) had not engaged yet. Switched on in data/gait_params.json at
  the next chunk boundary by a watcher (NOTE in ladder.log). Check: does `jog_share` / body speed
  ever get past 1.8 m/s? If the ramp stalls below it, lowering v_fly0 is the lever.
- Diagnosis of the ~1.5 m/s wall (with you, ~11:30; latest.zip after 10M ramp steps, median, the
  rung's own per-type dials; runs/probe/lean_{ramp,stand}.json, replays runs/probe/diag_stand,
  side-view sheets in its shots/). Every fall is forward: chest lean climbs from ~15-30 deg to 40-58
  deg in the last 0.3 s, COM 0.4-0.75 m ahead of the feet. In each, the policy's walk command is
  under +1 for most of the last 0.8 s (25-41 of 41 steps) while the body moves 1.0-2.0 m/s; over
  all steps faster than 1 m/s the command is under +1 in ~40%. Below +1 the generator sizes strides
  for the command (<= 0.6 m/s), not the body's speed, so cutting the command at speed plants the
  feet short and behind: the "re-enters its walk" you saw is literally the generator's walk, and it
  trips it. Leaning forward does speed it up (ramp: dv over the next 0.5 s +0.06 at <5 deg, +0.12
  m/s at >25 deg), and past ~25 deg it cuts the command. Separately the upright helper holds a
  trunk lean of fwd x lean_fwd (-0.18 rad) + jog x lean_jog (-0.02): ~11 deg back at every forward
  speed, pulling against the forward lean a run needs. Stills: short shuffling footsteps, rear
  foot trailing, the swing foot never getting out ahead. Candidate fixes (not made): strides sized
  for the body's speed below +1 too whenever the body outruns the command (a catch step; the walk
  untouched below its own top), and a lean target rising forward with speed.
  Paired probe of the catch step (same policy, median, the rung's per-type dials, 128 seeds per
  type; runs/probe/catch2, catch4): with the jog's cadence following the stride speed it was far
  worse (stand success 0.65 -> 0.18, ramp 0.93 -> 0.34; 63 and 78 seeds flipped to a loss, 3 and
  2 to a win); the stride length alone changed nothing (stand 83 -> 85 / 128, ramp 119 -> 116,
  McNemar p 0.81 / 0.65). So the short strides are not what drops it: the policy's own foot
  targets decide where its feet land, and cutting the command reads as its reaction to pitching
  forward, not the cause. Code removed. A frozen policy can't fairly test a change to the gait
  under it (it is co-adapted: the cadence change alone broke it), so the lean target is only
  testable by training.
  Lean A/B (started ~12:40): GaitParams.lean_run (the upright helper's trunk lean turning lean_run
  rad forward by the body's smoothed speed, from the walk's top to v_jog x sqrt(k), whatever the
  command; 0 = off, the default) and $SUMO_GAIT_SET (an A/B's gait override, inherited by a
  run's workers). Arm B, runs/_live/median_run_leanB: the ladder's own train command from the
  same chunk-start state, lean_run 0.3 (net ~+6 deg forward at >= 2 m/s against ~-10 deg now),
  10M steps in one invocation (the ladder does two 5M chunks with a forward check between).
  Arm A: the ladder's next two chunks. One seed each, so read it on the ramp's difficulty climb
  and a paired probe of both final policies on the same seeds and dials (each under its own
  gait), not on small gaps.
  Lean A/B result (14:46): no difference. Both arms ended where they began (ramp 0.26; B wobbled
  0.22-0.28; stand 0.48 vs 0.44). Paired probe, 128 seeds, median body, the same dials
  (runs/probe/lean, policies in runs/probe/leanA_model / leanB_model): ramp at difficulty 0.26
  (top 1.7 m/s) 118 vs 119 / 128 (9 / 10 flips, McNemar p 1.0), B's peak hips speed +0.09 m/s
  but 7 falls against 0; ramp at 0.4 (top 2.2 m/s) 4 vs 3 / 128, falls 73 vs 54, peak 1.90 vs
  1.83 m/s; stand at 0.46 79 vs 79 / 128. lean_run stays 0 (off). The wall is the incentive,
  not the gait's trunk lean: tracking pays 1 - |v - v_asked| / v_asked, so each m/s is worth
  1 / v_asked (0.2 a step per m/s at 4 m/s asked, 0.8 at 1) while a fall costs every later
  step, and the policy never visits fast states except by accelerating through the wobbly
  1.5-2 m/s band. Next candidates (2026-11-24 talk): flying starts at the asked speed (reference
  state initialisation); pay for speed in absolute m/s up to the asked speed (as the lunge's);
  a lenient lag termination on the ramp (rolling ~1 s under ~50% of the asked, past the walk's
  speed only). Not a push force on the body (docs/hand_holds.md).
  Speed pay (15:00): Run.speed_weight 1.0 (docs/running.md "Speed pay"), on from the chunk
  after 14:41. Running starts (`walking` lead-ins at speed) dropped: the scripted gait alone
  steps in place (0.5-0.75 m/s asked 1-3.5) and falls past 1.5 m/s even towed.
  Running starts from motion capture instead (15:30, docs/running.md): Run's "running" type
  (0.2 of episodes), sumo/run_starts.py + data/run_starts.json from the Mixamo clips. On from the
  chunk after 15:22 (that chunk: speed pay only). The ladder process (since 08:57) evaluates with
  its own old copy of the stage, so its evals and gate leave the running type out until restarted.
- 03:10 ladder restarted by hand ~2 min into chunk 2 to pick up the merged cleanup, the gate fix
  and the every-chunk forward check (NOTE in the log).

## For you to check (retroactive verification)

- [ ] The jog tune's result (`runs/tune_jog_v1.log`, data/gait_params.json "jog") and
      `walk_lab.py --eval --run` - is the scripted jog a good enough prior? Watch it in the
      walk lab (F / right trigger = forward command toward c_top).
- [ ] The run rung re-climb (runs/ladder.log NOTEs from 2026-11-24): first-chunk checkup
      against v3 on matched seeds.
- [ ] The gate's new log lines read well and the extra episodes cost what's expected.
- [ ] c_top 3.5 / v_ext 1.4 (4.1 m/s top on the median, ~3.8 tiny, ~4.3 giant).
- [ ] Speed dial 35% -> 100% (1.4 m/s asked at difficulty 0, as v3's start).
- [ ] The early rungs' own policies no longer pass their own gates under today's env (e.g.
      stand_perturbed's best.zip: 0.12, logged since 11-21). A from-scratch climb is the only
      real test of reproducibility; worth a run on the second machine.

## Left to do (from the audits, by priority)

1. Re-gate harder_perturbed, recover and goto_facing under the sequential gate once the
   run rung is going (`ladder.py --eval STAGE --wrestler median`; ~minutes each).
2. Hand-holds (audit_helpers.md fix list): dodge stuck at difficulty 0 with full help
   winning 13/48 (widen the aim); measure belt and lift transfer with `help_check.py gap`
   before trusting the lift's upward assist on B; one mechanism for input hints and their
   distillation (four today); a registry of physical / world helps that help_check asserts
   are off at the gate. (Gravity is now restored on every reset, env.reset: done 2026-11-24.)
3. Dead code: **done** (2026-11-24, ~1,100 lines). Recover's FootstepPlan and Rescue;
   Locomotion's stagger / swing starts, walk guide, gait_period, gravity_min, the assist mode
   ramp (the spring crouch_walk uses stays); CrouchWalk hold_slots; GotoGaze; Drills' dead
   help features (oracle, edge_pivot, recover, dodge_hint, thrust "state", slap, pull_charge,
   imitate_walk / imitate_hips, the lift arm plan, grip / pull_advance dials, ...) and
   always-on switches made unconditional (`help_mode` -> `Drills.self_distills`); gait
   touch_sync / heel lift / ankle_bias; train.py --shared-difficulty / --act-on-device,
   ladder.py --seed-from. The Drills / gait part was done by a subagent in a worktree
   (branch `refactor-cleanup-scratch`, 3 commits) and checked bit-exact against the code
   before it: 180 seeded episodes (drills_simple, every drills_advanced type, crouch_walk,
   strafe; helped and unhelped) identical in reward, observation, info, imitation row and
   final state; snapshot_check and help_check pass. Kept on purpose: the env-var lab hooks
   (SUMO_MUSCLE_TEST / SUMO_MUSCLE_SAT, free when unset, for the open "is it leg strength?"
   question; SUMO_SHIKIRI_IK, SUMO_CROUCH_TABLE, SUMO_TISSUE=uniform), --push-difficulty
   (the dials set it), StaticOpponent (still named in difficulty.py and the panel),
   Drills.hh_speed (replays read it). Rung keys read but never set (audit section 3) remain.
4. Renames worth doing now (audit_orphans.md section 6): the five "teacher"s (type mix,
   rehearsal mix, body mix, anchor, self-distillation); Drills / DrillsAll ->
   DrillsSimple / DrillsAdvanced; Locomotion.mode -> ep_type; ACT_PRE_GAIT. Glossary to match
   ("Marching" entry, "Gate").
5. Godot: walk_lab.gd's RUN panel comment and run-guide ghosts, speed_readout.gd's top,
   footstep_plan.gd (with FootstepPlan), the IMI "sprint" ring index.
6. runs/ tidy: archived runs (`*_vN`, `*_aborted`, A/B folders, probes) into runs/_archive/
   by date, with an index; nothing deleted.
