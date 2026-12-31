"""Climb the curriculum: train each stage from the previous stage's best policy,
rehearsing earlier stages, and only promote once an evaluation gate passes.
One invocation of this script is a "ladder climb" (docs/glossary.md).

  python scripts/ladder.py                     # resume from the first unfinished rung
  python scripts/ladder.py --from walk_forward # start (or restart) at a given rung
  python scripts/ladder.py --only stand_perturbed
  python scripts/ladder.py --eval shikiri_rise # just run that rung's gate

Each rung trains in chunks of `chunk` steps (continuing from its own latest.zip)
until its gate passes or `max_steps` is used up. A passed rung writes
runs/<stage>/PASSED (with the eval numbers), so re-running skips it.
Logs: runs/<stage>.log, summary: runs/ladder.log.

The last rung, sumo, is decided by bouts instead (see its LADDER comment): it
climbs in generations (runs/<run>/champions/gen_NNN.zip, state in
generations.json), its behaviour costs (head jolts, stamina drain) kept to budgets
as constraints. Specific wrestlers fine-tune from sumo.
"""
from __future__ import annotations

import argparse
import atexit
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
PY = sys.executable

from sumo import difficulty, gate, hang_watch, ladder_pid, milestones, run_dirs  # noqa: E402
from sumo.full_speed import opt_out  # noqa: E402

# explore_log_std: when the rung starts from the previous rung's policy, raise its
#       action noise to at least this log-std (a converged stand policy barely explores)
# ent_coef: PPO entropy bonus for every chunk of the rung
# mirror: weight of the mirror-symmetry loss (train.py --mirror, sumo/symmetric_ppo.py),
#       ramped in over the rung's first `mirror_ramp` steps (default 2M); default MIRROR
#       (MIRROR_BOUTS for the bout rungs), 0 = off
# gate: success = fraction of eval episodes counted as a success (see `success`)
#       metric = optional (info key, minimum mean) on top of that; also = more of them
#       (face_hips: hips kept to the commanded facing, so no turning round to walk)
# rehearse: earlier stages mixed into training (train.py --rehearse: a quarter of the
#       workers, each drawing one of them per episode, run as at the end of its own rung:
#       every dial at its top, no hand-hold). Opponent stages find their own B
#       (stages.find_policy), so they can be rehearsed too.
#       The rule: every earlier stage not contained in a later one or in the rung's own
#       stage. Contained: stand in stand_perturbed; walk_forward / walk_backward in
#       strafe's mix; walk_perturbed in crouch_walk, which is in harder_perturbed;
#       shikiri_rise in harder_perturbed's shikiri starts (and goto_opponent's and the
#       drills' own); drills_simple in drills_advanced (its slots are drills_advanced's too). Not contained
#       anywhere: stand_perturbed (the strongest shoves, 1.0, from a low start),
#       harder_perturbed (walking to a velocity command at a commanded hip height,
#       shoved: no bout fills those inputs, but the showcase does), goto_facing (the
#       only rung that fills C_GOAL), goto_opponent (a long walk to a target that moves
#       on its own), drills (the meaning of each strategy slot: sumo only ever asks
#       z = 0 until sumo_styles, so without them the slots would fade), and strafe
#       (full-speed walking at standing height, unshoved; kept through the goto rungs,
#       whose hand-hold walks on it, and left to harder_perturbed's strafe mode after).
#       A longer list spreads the same quarter of the workers thinner. (crouch_walk and
#       harder_perturbed keep their older lists, written before the shikiri starts.)
#       A rung also rehearses its policy's worked-on stages above it ("Lineage" below),
#       and the shares follow how much each is slipping (rehearse_teacher, default on).
# teacher: lean training toward the stage's episode types it is behind on (train.py
#       --teacher, sumo/teacher.py; default True, a no-op on a stage of one type).
#       The gate and the pundit score judge every type at its nominal share.
# Every rung trains with the mirror loss (MIRROR below): the walk_forward champion
# trained without it limped (right foot ~2x the footsteps of the left at half the length).
# the hand-hold dial (stages.Stage.hand_hold): full help at difficulty 0, gone by 0.5
HAND_HOLD = (1.0, -1.0)

LADDER = [
    dict(stage="stand", init=None, rehearse=[], chunk=2e6, max_steps=10e6, gate=0.9),
    dict(stage="shikiri_rise", rehearse=["stand"], chunk=3e6, max_steps=20e6, gate=0.8),
    dict(stage="stand_perturbed", rehearse=["shikiri_rise", "stand"], chunk=4e6, max_steps=25e6, gate=0.7),
    dict(stage="walk_forward", rehearse=["stand_perturbed", "shikiri_rise"], chunk=5e6, max_steps=40e6,
         gate=0.7, metric=("track", 0.5), also=[("face_hips", 0.8)], explore_log_std=-0.9, ent_coef=0.002),
    # forward walking is mixed into the stage itself (and rehearsed: it slipped without);
    # backward episodes are pulled backward, fading over rung steps 2M-20M
    dict(stage="walk_backward", rehearse=["walk_forward", "stand_perturbed", "shikiri_rise"], chunk=4e6,
         max_steps=40e6, gate=0.7, metric=("track", 0.5), also=[("face_hips", 0.8)], ent_coef=0.002),
    # like walk_backward: forward / backward / still mixed into the stage, strafe episodes aided
    dict(stage="strafe", rehearse=["walk_forward", "walk_backward", "stand_perturbed", "shikiri_rise"], chunk=4e6,
         max_steps=40e6, gate=0.7, metric=("track", 0.5), also=[("face_hips", 0.8)], ent_coef=0.002),
    # difficulty: pushes 0.4 -> 0.6 (see DIFFICULTY). Straight at 0.6 it stalled at ~0.3
    # success over 30M steps, nearly all falls under the long leans; at 0.4 it kept ~90% up
    dict(stage="walk_perturbed", rehearse=["strafe", "walk_forward", "walk_backward", "stand_perturbed",
                                          "shikiri_rise"],
         chunk=5e6, max_steps=50e6, gate=0.6, metric=("track", 0.4), difficulty=dict(push=(0.4, 0.6))),
    # walk_perturbed's mix at a commanded hip height (0.65 .. 1.03 x standing), judged on
    # the whole mix; height_hold: mean exp(-(height error / 0.06)^2) over the episode, and a
    # success must also keep its mean height error under 0.08. Difficulty: pushes, the
    # lowest goal (0.9 -> 0.65), the posture hand-hold (HAND_HOLD)
    # and the share of starts already at the goal height (1 -> 0); stages.CrouchWalk.
    # Without them it walked fine at 0.98 standing whatever height was asked for (30M steps).
    # press: the downward press on the pelvis (stages.CrouchWalk.press_down), full at
    # difficulty 0, gone by 2/3
    dict(stage="crouch_walk", rehearse=["walk_perturbed", "strafe", "walk_forward", "walk_backward",
                                        "stand_perturbed", "shikiri_rise"],
         chunk=5e6, max_steps=80e6, gate=0.6, metric=("track", 0.35), also=[("height_hold", 0.5)],
         ent_coef=0.002, difficulty=dict(push=(0.4, 0.6), depth=(0.9, 0.65), hand_hold=HAND_HOLD,
                                         low_start=(1.0, 0.0), press=(1.0, -0.5))),
    # crouch_walk with stronger shoves (0.6 -> 0.8) in 85% of episodes, and a higher
    # gate: 0.75 kept up on every body (a quarter of the episodes start in shikiri:
    # rise to the asked-for height and hold it, stages.CrouchWalk shikiri_share). 20 eval episodes per body: at 10, one body's
    # success has a standard error of ~0.13 around a 0.8 policy, so a good one would
    # fail on luck.
    dict(stage="harder_perturbed", rehearse=["crouch_walk", "strafe", "stand_perturbed", "shikiri_rise"],
         # max_steps 60M (was 40M; 2026-11-17: a ~9 h unattended ladder climb at ~43 min per chunk)
         chunk=5e6, max_steps=60e6, gate=0.75, metric=("track", 0.35), also=[("height_hold", 0.5)],
         eval_episodes=20, ent_coef=0.002, difficulty=dict(push=(0.6, 0.8))),
    # recover (stages.Recover, sumo/recover.py): starts off balance, within what a person
    # catches with a step or two, and stay up, from a crouch at an asked-for height:
    # "catch" (the body set falling about the feet, its extrapolated CoM up to `tip` x leg
    # length past the soles' edge), "angled" (leaned up to `angle` deg with hands and feet
    # moved up to `reach` m, let go from rest) and "pressed" (a sustained lean on the chest,
    # up to `lean` x body weight), backward-biased; catch's sideways starts are their own
    # type, "catch_side" (2026-11-20), with their own difficulty. Added 2026-11-20 below rungs already
    # trained (from the drills' falls: A going over backwards under B's weight), so it climbs
    # as a detour (glossary "Worked on"). v1 (40M steps, tipped / pressed only, still pay all
    # episode, k drawn from -0.3 up): 0.38 -> 0.46, never a catch footstep.
    dict(stage="recover", rehearse=["harder_perturbed", "strafe", "stand_perturbed"],
         # scored: the gate's episodes since catch_side split off (2026-11-20; catch's starts drawn
         # back / forward only), so best.zip is re-scored on them at its next keep_best
         chunk=5e6, max_steps=40e6, gate=0.6, eval_episodes=20, ent_coef=0.002, scored="catch-side-2026-11-20",
         # release: angled let go tipping, only past difficulty 1 (difficulty.OVERSHOOT; 2026-11-20:
         # angled reached 1.5 in its first chunk, its starts mostly resting inside the feet)
         # hand_hold: gravity lowered (Recover.grav_min at full help), full up to difficulty 0.5,
         # gone at 1 (2026-11-20: no catch footstep at ~30M steps; a slower fall let its late
         # steps land: 9 -> 15-16 of 24 hard catch starts survived)
         difficulty=dict(tip=(-0.1, 0.35), lean=(0.08, 0.3), angle=(10.0, 30.0), reach=(0.05, 0.3),
                         release=(-0.6, 0.0), hand_hold=(2.0, 0.0))),
    # run (stages.Run, docs/running.md, docs/locomotion.md): run forward at an asked speed up to
    # the body's 100% (the gait's top, ~4.1 m/s on the median: what the ring allows), from
    # standing, walking and shikiri starts, changed and stopped mid-episode, and the lunge. The
    # walk command past +1 asks the gait for the speed (its jog). Added 2026-11-23 below rungs
    # already trained, so it climbs as a detour; re-climbed from 2026-11-24 on the one speed
    # command (v1-v3 used the sprint action, retired).
    # intent_label: the walk command asking for the asked speed, labelled every step (env
    # _intent_row, imitation rows at this weight); trunk_floor: the trunk's effort pulled up to 0.3
    # where the policy sits under it (2026-11-28: it held 0.07, and forced to 0.3 the frozen policy
    # won 356 of 600 to 330; docs/hand_holds.md "Floors"); Run.guide_weight pays the feet for following
    # the gait while past a walk, fading over 10M-30M rung steps.
    # Dials (retargeted 2026-11-26: a 2.5 m/s top, reached fast; acceleration is what the tachiai
    # needs): speed 20% -> 60% of the gait's top (~0.8 -> 2.5 m/s on the median; 3.3 at 1.5; was
    # 20% -> 100%, ~4.15 m/s, where the gate's ramps fell), accel: m/s^2 every type's asked speed
    # rises at (0.5 -> 3, 4.25 at 1.5; was "ramp", 5 -> 1.4 s from 0 to the top), shoves from 0,
    # lunge: the m x k a lunge covers by 0.5 s for a success (0.375 at 1 = 3 m/s^2 held; was 0.6).
    # Success also asks the ramp's hold at 0.9 x the top (was 0.7) and a lunge's hips at 0.9 x the
    # top at the finish line (stages.Run ramp_ok, lunge_cross_ok); 2026-12-02: stand / walking / shikiri
    # hold a top-band segment (top_ok), running_ok 0.85 (stages.Run docstring). scored: so best.zip is
    # re-scored under these rules at its next keep_best.
    # shikiri_rise rehearsed from 2026-12-04: on the human body (H 1) every policy failed its gate
    # (today's 0.04, its own passed policy 0.00), so the regression check never called it forgotten
    # and nothing rehearsed it; on goto_opponent's gate 16 of 18 shikiri starts jumped clear of the
    # clay (hips up at ~2.2 m/s) and 15 fell within 1.5 s
    dict(stage="run", rehearse=["recover", "harder_perturbed", "strafe", "stand_perturbed", "shikiri_rise"],
         chunk=5e6, max_steps=60e6, gate=0.6, scored="raised-2026-12-16", metric=("track", 0.5), also=[("face_hips", 0.8)],
         eval_episodes=20, ent_coef=0.002, imitate=1.0, intent_label=0.5, trunk_floor=0.3,
         # pinned 2026-12-07 at the policy's level (docs/running.md "Pinned at today's level"; stages.Run has the
         # lunge's checks): was speed (0.2, 0.6), accel (0.5, 3.0), push (0.0, 0.6), lunge (0.1, 0.375)
         # raised 2026-12-16 on the new body (runs/probe/run_newbody: 0.81 at speed 0.45 / accel 1.8 after its first chunk):
         # was speed (0.2, 0.4), accel (0.5, 1.6), push (0.0, 0.3)
         difficulty=dict(speed=(0.2, 0.45), accel=(0.5, 1.8), push=(0.0, 0.35), lunge=(0.1, 0.15))),
    # goto_facing: walk to a point (C_GOAL) and face a given way (C_FACE); the only rung
    # that fills C_GOAL. goto_opponent: close in on wrestler B (the harder_perturbed
    # policy, standing or walking about at up to 0.3 m/s x `move`) from the opponent
    # inputs alone, as a bout gives them. Hand-holds: stages.GotoFacing, GotoOpponent
    # retired (2026-12-03): goto_facing was goto_opponent's stepping stone (the only stage filling
    # C_GOAL, which goto_opponent's goal distillation borrowed); nothing after goto_opponent uses it.
    # On the human body it fell to ~0.26 at its gate, holding the run rung's forward check, so a
    # retired rung is skipped by the climb, left out of every rung's rehearsal and forward / regression
    # checks, and never re-gated. Its run and policies stay for the tools (probe, gate_replays).
    dict(stage="goto_facing", rehearse=["recover", "harder_perturbed", "strafe", "stand_perturbed"], chunk=5e6,
         retired="2026-12-03",
         # metric: the share of steps on the spot (ok_dist, ok_face) after the deadline. Was
         # the episode's mean distance to the spot (<= 0.3 m), which counted the walk there
         # against it; success (stages.GotoFacing) now asks for settled by a deadline (2026-11-18)
         max_steps=30e6, gate=0.7, metric=("held", 0.8), difficulty=dict(hand_hold=HAND_HOLD)),
    dict(stage="goto_opponent", rehearse=["goto_facing", "recover", "harder_perturbed", "strafe", "stand_perturbed"],
         chunk=5e6, max_steps=30e6,
         # success: reach them (touching) by the deadline, or put them down or out, and stay up
         # (stages.GotoOpponent). Until 2026-11-18 evening: leaning (push >= 5% weight) for 80%
         # after the deadline, metric pressed >= 0.7; before that a 0.85 m stand-off.
         # distill: the hand-hold's goal episodes taught a walk the no-goal ones never used
         # (the goal flag tells them apart: ~90% wins with it, standing still without);
         # sumo/goal_distill.py pulls the no-goal action toward the policy's own with the
         # goal filled in, fading out over 15M steps
         # scored: the rules' tag; best.json from other rules is re-scored (keep_best)
         # eval_episodes 20 per body (was 10: the giant read 0.5 then 0.2, +-0.14 on luck alone)
         gate=0.6, distill=1.0, distill_fade=15e6, scored="reach-2026-11-18", eval_episodes=20,
         difficulty=dict(hand_hold=HAND_HOLD, move=(0.3, 1.0))),
    # strategy drills (stages.Drills, sumo/strategies.py, docs/strategies.md): B is the
    # stand_perturbed policy; the strategy code z asks for a slot, and only a win by that
    # slot's play counts ("own" episodes: z = 0, any win). Episode types are the slots, so
    # each gets its own difficulty. Dials: the hand-hold (closer start, nearer B's edge,
    # pull's step back once touching; no walk-at-them hint since 2026-11-19), B's `strength` (below ~0.8 it falls on its own), `style` (the
    # slot shaping, high -> a floor it keeps), `shikiri` (the share of episodes A starts
    # in shikiri at a bout's spacing, 0 -> 0.4; stages.ShikiriStart), `advance` (the share
    # of episodes B is goto_opponent's policy, walking in and leaning, 0.3 -> 0.5; pull
    # episodes at least the hand-hold's share). goto_opponent starts a fixed quarter of its
    # episodes in shikiri. A win pays win_bonus + the rest of the episode's top pay (since
    # 2026-11-19: before, stalling on them out-earned winning; the first run, archived as
    # _live/median_drills_push_v1, fell to 0.06 success by 25M steps).
    dict(stage="drills_simple", rehearse=["goto_opponent", "goto_facing", "recover", "harder_perturbed", "stand_perturbed"],
         # scored: the pass rules since 2026-11-20 (wins by elements: push / pull / belt,
         # the hatakikomi fix, relative winner_into); best.zip's 0.52 was from before them
         # (pull 0.85 on the old pelvis-yaw artifact), so it's re-scored on its next keep_best
         # imitate (2026-11-21, train.py --imitate): helped pull steps teach the help's arms,
         # walk and hips from unhelped inputs (stages.Drills.action_help): helped pull won 35
         # of 48, unhelped 4, and pull's difficulty sat at 0.3 for 7M steps
         # gate_b own_size (2026-12-17, the user's call, with drills_advanced's): probed on drills_advanced's
         # policy, the own-size dummy left one body short (tall_light .42) against two with the default
         # (giant .35, short_heavy .49), pull .44 against .21; so a fresh climb is nearer passing
         chunk=5e6, max_steps=40e6, gate=0.5, scored="own-size-b-2026-12-17", gate_b="own_size", imitate=1.0,
         difficulty=dict(hand_hold=HAND_HOLD, strength=(0.8, 1.0), style=(1.0, 0.3), shikiri=(0.0, 0.4),
                         advance=(0.3, 0.5))),
    # drills_advanced: drills_simple's slots plus belt, strike, dodge, lift (stages.DrillsAll).
    # pull also learns to pull down a standing B (reach, grip, yank them toward me): its own
    # episode type, "pull_still" (stages.DrillsAll.type_slots: strategy code pull, B never
    # advancing, its own difficulty), beside "pull" (B walking in); the pull shaping adds the
    # yank (stages.DrillsAll.pull_yank, strategies.SlotTracker._yank).
    # imitate: as drills_simple's, for pull and the new slots' arm help (stages.DrillsAll.action_help)
    # still_press (since 2026-11-23, stages.Drills.still_press): pull_still's B presses back into
    # A once touched in this share of episodes, tapered with pull_still's own difficulty (a
    # standing balance policy never puts its weight forward, so nothing could pull it down)
    # dodge_touch (since 2026-11-23, evening, stages.Drills.dodge_touch): a clean dodge's touch limit,
    # 1.5 s at dodge's difficulty 0 down to strategies.DODGE_TOUCH_MAX (0.5) at 1
    # z_gain (since 2026-11-23, train.py): the strategy inputs learn 4x as fast (z_boost, the new
    # slots' weak columns x3 once, went with the MLP actor). After 20M steps their first-layer weights were 0.17-0.28
    # against a typical input's 3.7 (push 1.2, pull 1.9) and every slot played the same knock-over
    # lift_apart, lift_b (since 2026-12-11, stages.DrillsAll.lift_apart): lift's start and dummy by its own
    # difficulty: the clinch (hands on the belt) up to 0.5, then drawn back to the episode's own start at 1;
    # B a braced statue up to 1/3, the drill's dummy in a growing share of episodes after, all of them at 1
    # push_press (since 2026-12-12, stages.Drills.push_press): past difficulty 1 only (difficulty.OVERSHOOT),
    # push's standing B presses back once touched, in a share rising from 0 at 1 to all at 1.5; belt_press the
    # same for belt's B, standing or advancing
    # pull_give (since 2026-12-16, stages.Drills.pull_give): pull's B gives to a pull (its forward-tip muscles weakened
    # once it overcommits and I'm not holding it up) by 0.6 at a pull type's difficulty 0, fading to none at 1 (the gate)
    # scored (2026-12-14): own's nominal share 0.2 -> 0.06 (stages.Drills.own_share), which weighs the pooled success
    # input_lr (train.py --input-lr, since 2026-12-14): the beat's first-layer weights step 10x, so strike's label and
    # rhythm pay can teach the arms to follow it (the policy's hand targets moved 0.03 over a whole beat; Drills.rhythm_w)
    # run (2026-12-16): drills_advanced forgot it once unrehearsed (2026-12-14, 1%), so it stays in the mix.
    # gate_b (2026-12-17): the gate's dummy the eval body's own size (gate_opponents); scored bumped with it
    # strike_statue (2026-12-19, stages.Drills.strike_statue_share, the user's call): strike's B the statue (its pose
    # held, staying down once its brace lets go) in all strike episodes at strike's difficulty 0, the dummy policy in a
    # growing share after, all of them at 1 (the gate)
    # lift_weight (2026-12-17, stages.DrillsAll.lift_b_weight, the user's call): lift's B held up to weigh 40 % of
    # themselves at lift's difficulty 0, all of it at 1; with it lift lost its brace and every statue stands on the
    # dummy's legs (lift_legs, from the start), so B catches itself and I pump again. Probe (unhelped, the clinch):
    # 18 of 48 won at 40 %, 3 at 60 %, 0 at 100 % (the braced statue: 0, 42 hangs to the stall)
    # lift_size (2026-12-26, stages.DrillsAll.lift_size, the user's call): lift's B sized against A, B's weight x 0.6-1.0
    # at lift's difficulty 0 widening to x 0.6-1.4 at 1 (heights x 1.0-1.06 to x 0.94-1.06), only pairs whose belt A's
    # hands reach in carry's start (redrawn up to 4 times, else the nearest miss). runs/probe/lift_bridge/grids
    # carry (2026-12-20, the user's call; stages.Carry, a rung before drills_advanced: balance and walk under a hung
    # load, so the lift has it to build on; this ladder climbed it as a detour, from drills_advanced's policy and
    # rehearsing it forward, a fresh climb from drills_simple's): hold a stone dummy off the clay by its belt (A starts holding it), walk it to the goal
    # and at the ring's edge let it go out: the lift's second half, which drills_advanced's lift fails (the legs tip
    # forward under the load). Dials (each episode type's own difficulty): the weight full by difficulty 0.5
    # (carry_weight 0 -> 1, then clipped); the release help carried out only in carry episodes, fading from full at
    # 0.75 to none at 1 (hand_hold 4 -> 0), its DAgger label always. Since 2026-12-24 (the user's split) a carry
    # episode always walks to the edge and lets go (walk-labelled), "hold" holds in place, and the goal dial
    # (carry_goal -2 -> 2: out once the weight was full) is gone: walking was never learned under it
    dict(stage="carry", rehearse=["goto_opponent", "recover", "harder_perturbed", "stand_perturbed", "run"],
         chunk=5e6, max_steps=40e6, gate=0.5, imitate=1.0,
         # carry_jolt (2026-12-20, the user's call: the holds well formed but fragile, a narrow stance): the dummy jolted
         # (shoves and sways on its bodies, sized by its weight now) from difficulty 0.2, all at 1 (the gate), carried on
         # past it (difficulty.OVERSHOOT) to ~1.6 at 1.5. Probe (latest policy, weight dial 0.3, 12 seeds): 12 / 10 / 8 pass
         # at 0 / 1 / 1.6, no grip torn
         # pickup (2026-12-22, the user's call; stages.Carry episode type, half the episodes): the carry's tilt start
         # lowered with difficulty toward B standing on the clay at 1 (pick_low 0 -> 1), apart from A past it (to 15 cm at
         # 1.5, training only); lift it and hold it there. The live policy at weight 0.48: no drop, holds 0.8-0.98 of it
         # from every height, never 3 cm up (no pass, as its carries)
         difficulty=dict(hand_hold=(4.0, 0.0), carry_weight=(0.0, 2.0), carry_jolt=(-0.25, 1.0),
                         pick_low=(0.0, 1.0))),
    dict(stage="drills_advanced", rehearse=["goto_opponent", "goto_facing", "recover", "harder_perturbed", "stand_perturbed", "run"],
         chunk=5e6, max_steps=60e6, gate=0.45, imitate=1.0, z_gain=4.0, scored="own-size-b-2026-12-17", gate_b="own_size",
         input_lr="beat=10",
         # 40 episodes per eval body (5 of each of the 8 types; the default 10 gave most types 1 a
         # body), 2026-12-27: best.zip's paired test, the teacher's gaps and the viewer's body x type
         # numbers all read this eval; ~3 min a chunk of ~3 h
         eval_episodes=40,
         difficulty=dict(hand_hold=HAND_HOLD, strength=(0.8, 1.0), style=(1.0, 0.3), shikiri=(0.0, 0.4),
                         advance=(0.3, 0.5), still_press=(1.0, 0.5), dodge_touch=(1.5, 0.5),
                         lift_apart=(-1.0, 1.0), lift_b=(-0.5, 1.0), push_press=(-2.0, 0.0),
                         belt_press=(-2.0, 0.0), pull_give=(0.6, 0.0), lift_weight=(0.4, 1.0),
                         strike_statue=(1.0, 0.0), lift_size=(0.0, 1.0),
                         # lift_regrip (2026-12-30, stages.DrillsAll.lift_regrip_share, $SUMO_LIFT_REGRIP): that
                         # share of lift episodes starts apart whatever lift's difficulty (left out of the adapter);
                         # inert with the switch off, 0 at the gate (the stage's own)
                         lift_regrip=(0.35, 0.35))),
    # self-play in generations (AlphaGo Zero's evaluator): after each chunk the
    # learner plays `bouts` against the current champion and becomes the next one
    # if it scores >= `win` (draws count half), and doesn't score under 0.5 against
    # the older champions (a check on rock-paper-scissors cycling). The rung is
    # done once `patience` chunks in a row crown nobody, or after `max_gens`
    # champions / max_steps. best.zip is always the current champion.
    # tinker: after each chunk the Tag Tinkerer (sumo/tinkerer.py; TinkerConfig fields)
    # plays a round of bouts between random tagged wrestlers with the learner's latest
    # policy and moves each tag's dependent effect towards even. It is frozen when
    # the rung passes (scripts/tinker.py --unfreeze to go on).
    # costs: behaviour costs as constraints (sumo/costs.py, docs/rl_techniques.md §15), kept out of
    # the reward with a critic of their own (train.py --cost-mode critic): the policy's advantage is
    # (A_task - weight x A_cost) / (1 + weight), A_task normalized, A_cost centred in the cost's own
    # units; after each chunk's match the weight (a Lagrange multiplier) goes
    # x `up` while the learner's rate per second is over `budget`, x `down` while under; a
    # candidate over budget and over the champion's own rate is not crowned. budget None: set at
    # the first match to `budget_frac` x the champion's rate (replace with a number once known)
    # drain: body stamina spent by the policy's own effort (costs._drain). It took over from the
    # economy rung (2026-11-30: sumo plus a stamina reward against sumo's final champion, passing
    # at <= 0.9 x its drain): budget 0.9 x generation 0's, so while over it each champion must
    # drain no more than the one it beat; w0 small, so strategy forms before the squeeze bites
    dict(stage="sumo", rehearse=["drills_advanced", "goto_opponent", "goto_facing", "recover", "harder_perturbed", "stand_perturbed"], chunk=10e6, max_steps=300e6,
         self_play=True, generations=dict(win=0.55, bouts=400, old_bouts=100, patience=3, max_gens=20),
         costs=dict(head=dict(budget=None, budget_frac=0.75, w0=0.5, w_min=0.02, w_max=10.0, up=1.5, down=0.7),
                    drain=dict(budget=None, budget_frac=0.9, w0=0.1, w_min=0.02, w_max=10.0, up=1.5, down=0.7)),
         tinker=dict(bouts=600),
         # highlights (sumo/highlights.py): every round's match and tinker bouts are written to a
         # scratch folder, the top `keep` of each category kept in runs/highlights/<run>/round_*,
         # the whole folder capped at `cap_gb` (least remarkable first). {} = the module's defaults
         highlights=dict(keep=6, cap_gb=30.0)),
]
# Mirror-symmetry loss weight per rung (a rung's own `mirror` key wins). Every
# task is left-right symmetric, and rehearsal mixes earlier stages into every
# chunk, so a rung without it would let one-sided habits creep back. The bout
# rungs get a lighter touch: a real rikishi favours a side (migi- / hidari-yotsu),
# which the policy can still learn keyed on the handedness input.
MIRROR = 1.0
MIRROR_BOUTS = 0.3
for _r in LADDER:
    _r.setdefault("mirror", MIRROR_BOUTS if _r.get("generations") else MIRROR)
BY_STAGE = {r["stage"]: r for r in LADDER}


def retired(stage: str) -> bool:
    """A rung taken out of the climb (its `retired` date): skipped, never rehearsed or checked."""
    return bool(BY_STAGE.get(stage, {}).get("retired"))

# DIFFICULTY: one number per rung, 0..1, that training adapts by itself
# (sumo/difficulty.py, train.py --dials): it rises while the rung's own training
# episodes succeed at DIFFICULTY_UP or more, holds above DIFFICULTY_DOWN, falls below
# that (never more than BACKSLIDE under its high-water mark). It drives the rung's
# dials, each moved linearly through its range: `body` (body randomization, below:
# BODY_DR start .. 1, on every body-randomized rung) and those in the rung's
# `difficulty` key (`push`: Pushes.push_scale, the strongest shove; others: Stage.DIALS). The gate is
# always judged with every dial at its top, so it passes only there. Kept in
# runs/<run>/difficulty.json. (docs/glossary.md)
BACKSLIDE = 0.2
# The rise and fall thresholds, apart from the gate. Until 2026-11-17 they were the
# gate and half of it (0.75 / 0.375 on harder_perturbed), and no episode type of
# harder_perturbed got there in 80M steps, though the deterministic gate eval at full
# difficulty scored about what training (sampled actions) did at 0: mastery at
# each difficulty is a higher bar than the gate, and learning signal (success x
# failure) is greatest near 0.5, where terrain curricula (Rudin et al. 2021) and
# goal curricula move on. The gate still asks for its rate at difficulty 1.
DIFFICULTY_UP = 0.5
DIFFICULTY_DOWN = 0.25
# A type that keeps passing at difficulty 1 goes on to this, training harder than it
# is judged: only push, recover's release and drills' push_press / belt_press / strength follow past 1 (difficulty.OVERSHOOT), e.g. harder_perturbed's
# (0.6, 0.8) to 0.9. From 2026-11-17, when every harder_perturbed type had reached 1 and
# the gate (0.75 on each body) was still short on three bodies.
DIFFICULTY_MAX = 1.5
# Each rung's learning rate adapts to keep PPO's updates near this approx KL
# (sumo/adaptive_lr.py, train.py --kl-lr; None: a fixed 3e-4). From 2026-11-17: at the
# fixed rate harder_perturbed ran at KL ~0.02, ~23% clipped, and its gate score was flat.
KL_TARGET = 0.01
# A chunk killed for making no progress (sumo/hang_watch.py) is run again this many times before the ladder stops.
HANG_RETRIES = 2
# Restart at save (2026-12-25): while this file exists (its text says why), the running chunk's train.py stops just
# after its next checkpoint save (every 500k steps, ~15-20 min) and the ladder runs the rest of the chunk (its steps
# left, the difficulty as training left it) on the code on disk then, waiting first while runs/ab_queue/ladder_paused
# exists. So a code change reaches training at the next save, losing no steps, not at the next chunk. Only train.py
# and what it imports reload: a change to ladder.py itself still needs the ladder relaunched.
# `scripts/ab_queue.py restart-at-save "why"` writes it; the ladder deletes it once honoured.
RESTART_AT_SAVE = os.path.join(ROOT, "runs", "ab_queue", "restart_at_save")
LADDER_PAUSED = os.path.join(ROOT, "runs", "ab_queue", "ladder_paused")
#
# Body randomization (domain randomization over the league's bodies, after
# OpenAI's Automatic Domain Randomization): every episode the learner is a
# made-up wrestler (roster.random_athlete), spread over a share of the league:
# the body difficulty, the `body` dial, from `start` to 1. The gate must hold on
# *every* one of roster.eval_bodies(1) (median, giant, tiny, tall-light,
# short-heavy; `episodes` each). Rehearsal workers are randomized too.
# Bout rungs train at 1. Off for a rung with body_dr=False, when climbing as a
# specific roster wrestler. Kept in
# runs/<run>/difficulty.json (older runs: body_dr.json).
BODY_DR = dict(start=0.5, episodes=10)


def log(msg: str):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}"
    print(line, flush=True)
    with open(os.path.join(ROOT, "runs", "ladder.log"), "a") as f:
        f.write(line + "\n")
    ladder_pid.beat()          # still moving (the viewer's hung icon: sumo/hang_watch.py stalled)


def run_name(stage):
    return f"{WRESTLER}_{stage}" if WRESTLER else stage


def run_dir(stage):
    """runs/_live/<run> while the rung is being climbed, runs/<run> once passed (sumo/run_dirs.py)."""
    return run_dirs.path(run_name(stage))


def best_of(stage):
    p = os.path.join(run_dir(stage), "best.zip")
    return p if os.path.exists(p) else None


success = difficulty.episode_success
NO_RESULT_TRIES = 4             # _episodes: runs of an eval episode while it ends with no result
NO_RESULT_RESEED = 1_000_000    # seed step between those runs (past every eval seed)


WRESTLER: str | None = None     # body to climb with ('median' or a roster id); None = default body
EVAL_EPISODES: int | None = None   # --episodes: overrides every gate's episode count


def body_dr_on(rung) -> bool:
    return rung.get("body_dr", True) and WRESTLER in (None, "median")


def dr_state_path(stage: str) -> str:
    return os.path.join(run_dir(stage), "body_dr.json")


def push_state_path(stage: str) -> str:
    return os.path.join(run_dir(stage), "push.json")


def _difficulty(path: str, start: float) -> float:
    """A difficulty kept in `path` (state files from before the rename say "scale" / "level")."""
    s = load_state(path, {"difficulty": start})
    return s.get("difficulty", s.get("scale", s.get("level", start)))


def dials(rung) -> dict:
    """The rung's difficulty dials, {name: (bottom, top)} (empty: no difficulty)."""
    if rung.get("generations"):
        return {}                  # bouts: bodies at 1 throughout, no adapting
    out = dict(rung.get("difficulty", {}))
    if body_dr_on(rung):
        out["body"] = (BODY_DR["start"], 1.0)
    return out


def rung_difficulty(rung) -> float:
    """The rung's difficulty now. A run from before adaptive difficulty starts
    from its old push / body state files (the lowest of the dials' places)."""
    st = difficulty.load(run_dir(rung["stage"]))
    if st:
        return st["difficulty"]
    places = []
    for name, path in (("push", push_state_path(rung["stage"])), ("body", dr_state_path(rung["stage"]))):
        lo_hi = dials(rung).get(name)
        if lo_hi and os.path.exists(path):
            lo, hi = lo_hi
            places.append(float(np.clip((_difficulty(path, lo) - lo) / (hi - lo), 0.0, 1.0)))
    return min(places) if places else 0.0


def dial_now(rung, name: str) -> float | None:
    d = dials(rung)
    return difficulty.dial_values(d, rung_difficulty(rung))[name] if name in d else None


def body_difficulty(rung) -> float | None:
    """The body difficulty the rung trains at now (None = off)."""
    if not body_dr_on(rung):
        return None
    if rung.get("generations"):
        return 1.0
    return dial_now(rung, "body")


def judged_at(rung) -> dict:
    """evaluate()'s arguments for the gate: every dial at its top, and the rung's
    `eval_episodes` (per eval body) if it sets them; `b_size` with the rung's gate_b "own_size"."""
    d = dials(rung)
    out = dict(body_difficulty=1.0 if "body" in d else body_difficulty(rung),
               push_difficulty=d["push"][1] if "push" in d else None)
    if rung.get("gate_b") == "own_size":
        out["b_size"] = True
    if rung.get("eval_episodes"):
        out["episodes"] = rung["eval_episodes"]
    if EVAL_EPISODES:
        out["episodes"] = EVAL_EPISODES
    return out


def judged_model(rung) -> str | None:
    """The policy the gate judges. With a difficulty, the newest (best.zip there is only
    the nearest miss so far, keep_best)."""
    st = rung["stage"]
    latest = os.path.join(run_dir(st), "latest.zip")
    if dials(rung) and os.path.exists(latest):
        return latest
    return best_of(st) or (latest if os.path.exists(latest) else None)


def type_schedule(types: dict[str, float], n: int) -> list[str | None]:
    """The episode type of each of `n` eval episodes: stratified, each type's count
    its nominal share of n (largest remainder, at least one each), in a fixed order
    so every policy meets the same episodes (eval_seeds)."""
    if len(types) < 2:
        return [None] * n
    n = max(n, len(types))
    exact = {t: w * n for t, w in types.items()}
    counts = {t: max(1, int(x)) for t, x in exact.items()}
    for t in sorted(types, key=lambda t: exact[t] - int(exact[t]), reverse=True):
        if sum(counts.values()) >= n:
            break
        counts[t] += 1
    return [t for t in types for _ in range(counts[t])]


def gate_schedule(types: dict[str, float], n: int, start: int = 0) -> list[str | None]:
    """The gate's episode types for episodes start .. start+n-1: the types in turn by episode number,
    so every prefix of a body's episodes (each batch of the sequential gate) is as even as it can be and
    each type's own floor (gate.type_verdicts) decides as fast as the others. Success still weighs the
    types at their nominal shares."""
    if len(types) < 2:
        return [None] * n
    order = list(types)
    return [order[(start + i) % len(order)] for i in range(n)]


def _episodes(env, pol, stage: str, seeds, setup=None, kinds=None, keep=(), body: str = "") -> dict:
    """Run one episode per seed (`setup(seed)` first, if given; of episode type
    kinds[i], if given) and summarise them (gate.summarize: success and mean info
    metrics weighted by the types' nominal shares, per-episode records for the metrics
    in `keep`)."""
    kinds = list(kinds or [None] * len(seeds))
    nominal = env.stage.episode_types() if any(kinds) else {}
    recs = []
    for seed0, kind in zip(seeds, kinds):
        # an episode that counts neither way (difficulty.no_result: dodge's B finishing itself) is
        # run again on another seed of the same type, up to NO_RESULT_TRIES times (the last kept),
        # so the batch's size and strata stay as planned (gate.paired lines evals up by them)
        for k_try in range(NO_RESULT_TRIES):
            seed = seed0 + NO_RESULT_RESEED * k_try
            if setup:
                setup(seed)
            env.stage.force_type = kind
            obs, _ = env.reset(seed=seed)
            vals = {}
            while True:
                obs, r, term, trunc, info = env.step(env.drive(0, pol, obs))
                for k, v in info.items():
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        vals.setdefault(k, []).append(v)
                if term or trunc:
                    break
            if not difficulty.no_result(info):
                break
        recs.append((kind, float(success(stage, term, trunc, info)),
                     {k: float(np.mean(v)) for k, v in vals.items()}))
    env.stage.force_type = None
    return gate.summarize(recs, nominal, keep, body)


# how eval episodes are seeded; kept in best.json and the regression baselines, which are
# re-measured when it changes. 1: seeds 10_000 + i on every eval body, so the bodies met
# the same shoves (scaled by mass) and each episode type was a few scenarios five times
# over: harder_perturbed's "still" was two long leans every body fell to, 0.0 in every
# eval, though ~0.6-0.7 on other seeds (2026-11-17). 2: each eval body its own seeds.
# 3 (2026-11-24): the sequential gate; a body's later batches go on after its first
# (episode i of body b is seed 10_000 + 1_000 b + i whatever the batch), and every batch
# is its own stratified type_schedule, so each prefix of batches is a stratified eval.
# (Not bumped 2026-12-10 for the no-result reruns, _episodes: only dodge episodes whose B finished
# itself changed, so drills_advanced baselines from before may count a few of those as failures.)
# 4 (2026-12-14): episodes drawn evenly over the types (gate_schedule) for each type's own floor.
EVAL_SEEDS = 4


def eval_seeds(n: int, body: int = 0, start: int = 0) -> list[int]:
    """The seeds of eval episodes start .. start+n-1 on eval body number `body` (the same
    for every policy)."""
    return [10_000 + 1_000 * body + start + i for i in range(n)]


def _model_run(model: str) -> str:
    return os.path.basename(os.path.dirname(os.path.abspath(model)))


def evaluate(stage: str, model: str, *a, **kw) -> dict:
    """_evaluate() marked as work for live.py / the viewer (ladder_pid.job; a no-op in pool workers)."""
    with ladder_pid.job("eval", f"{stage}: gate eval of {_model_run(model)}", runs=[_model_run(model)]):
        return _evaluate(stage, model, *a, **kw)


# A rung's `gate_b` "own_size" (drills_simple and drills_advanced since 2026-12-17, the user's call): its gate meets every eval
# body with a dummy (wrestler B) of that body's own size, default modifiers, rather than the default body
# (1.80 m, 130 kg, strength 1.5) for all. The drills test technique; whether a size should use a move is the
# sumo rung's question (strategy choice, the trait tinkerer). Training is unchanged (A and B drawn apart).
# Probe 2026-12-17 (30 seeds a cell, the gate's dials, push / belt / own pooled; default dummy -> own size):
# median 0.73 -> 0.60, giant 0.78 -> 0.58, short_heavy 0.83 -> 0.53, tall_light 0.64 -> 0.58, tiny 0.36 -> 0.68:
# the policy's technique is about even over the bodies, the default dummy's scores mostly the mass ratio.
def gate_opponents(rest: list, hz: float, wz: float, name: str, b_size: bool) -> list:
    """Wrestler B (and any after) for an eval body's gate episodes: `rest` (the env's own), or with `b_size`
    a default-modifier wrestler of the eval body's size."""
    if not b_size:
        return list(rest)      # (usually empty: B is then the default body, SumoEnv._resolve_athletes)
    from sumo import roster
    return [roster.size_athlete(hz, wz, name=f"b_{name}")] + list(rest[1:])


def _evaluate(stage: str, model: str, episodes: int | None = None, opponent: str | None = None,
              body_difficulty: float | None = None, push_difficulty: float | None = None,
              only: list[str] | None = None, start: int = 0, b_size: bool = False) -> dict:
    """One batch of the gate's episodes for `model` on `stage`: `episodes` (default 20),
    from episode number `start` (later batches of a sequential gate, gate_test). With a
    body randomization `body_difficulty`: `episodes` (default `BODY_DR['episodes']`) per
    eval body (seeded random tags and nuisance errors; `only`: just those bodies), the
    overall numbers plus each body's under 'bodies'. `b_size`: wrestler B the eval body's
    size too (gate_opponents)."""
    from sumo import roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    pol = FrozenPolicy(model)
    kw = {"opponent_path": opponent} if opponent else {}
    if push_difficulty is not None:
        kw["push_scale"] = push_difficulty
    athletes = None
    if WRESTLER:
        athletes = [roster.resolve_athlete(WRESTLER)]
    env = SumoEnv(stage, stage_kwargs=kw, athletes=athletes)
    if hasattr(env.stage, "full_shikiri_prob"):
        env.stage.full_shikiri_prob = 1.0      # judge the real task, not the eased starts
    for s in env.stages:
        s.judging = True                       # (Recover: the same evenly spread starts on every body)
    if getattr(env.stage, "mode_mix", None) and not getattr(env.stage, "judge_mix", False):
        # (the first mode is always the stage's own; crouch_walk is judged on its whole mix)
        env.stage.mode_mix = {next(iter(env.stage.mode_mix)): 1.0}   # judge the stage's own mode alone
    push = {"push_difficulty": push_difficulty} if push_difficulty is not None else {}
    types = env.stage.episode_types()     # stratified by episode type, evenly (gate_schedule)
    keep = tuple(k for k, _ in gate.gate_numbers(BY_STAGE.get(stage, {})))
    if body_difficulty is None:
        kinds = gate_schedule(types, episodes or 20, start)
        res = _episodes(env, pol, stage, eval_seeds(len(kinds), 0, start), kinds=kinds, keep=keep)
        return {**res, **push}
    per_body = episodes or BODY_DR["episodes"]
    kinds = gate_schedule(types, per_body, start)
    tags = roster.load_tags()
    rest = env.athletes[1:]
    bodies = {}
    for b, (name, hz, wz) in enumerate(roster.eval_bodies(body_difficulty)):
        if only is not None and name not in only:
            continue

        def setup(seed, hz=hz, wz=wz, name=name):
            real, shown = roster.random_mods(np.random.default_rng(seed), body_difficulty, tags, hz, wz)
            env.set_athletes([roster.size_athlete(hz, wz, real, name)] + gate_opponents(rest, hz, wz, name, b_size),
                             shown={0: shown})
        bodies[name] = _episodes(env, pol, stage, eval_seeds(len(kinds), b, start), setup, kinds, keep, name)
    return {**gate.combine_bodies(bodies), "body_difficulty": body_difficulty, "bodies": bodies, **push}


def rounded(x):
    if isinstance(x, dict):
        return {k: rounded(v) for k, v in x.items()}
    return round(x, 3) if isinstance(x, float) else x


def shown(x):
    """rounded(x) for the log: without the per-episode outcomes (per_ep)."""
    if isinstance(x, dict):
        return {k: shown(v) for k, v in x.items() if k != "per_ep"}
    return round(x, 3) if isinstance(x, float) else x


# Two evals of the same gate meet the same episodes (eval_seeds), so they compare
# paired: per episode, did one policy win where the other lost? A difference counts only
# when it is PAIRED_Z standard errors of the paired difference: on drills_simple two
# checkpoints flip 30-45% of the seeds against each other, so at 50 episodes that is
# about 0.18 of success, and a change of less is noise (2026-11-20).
PAIRED_Z = 2.0


paired = gate.paired


def lost_to(new: dict, old: dict, rung) -> tuple[bool, str]:
    """Has `new` forgotten what `old` had on `rung`'s gate? Paired: success lower by
    PAIRED_Z standard errors. Without per-episode outcomes, the old rule: gate score
    more than FORGOT under."""
    p = paired(new, old)
    if p is None:
        return gate_score(rung, new) < gate_score(rung, old) - FORGOT, "by gate score"
    diff, se = p
    return diff < -PAIRED_Z * se, f"paired {diff:+.2f} +- {se:.2f}"


def gate_verdict(rung, res, at_cap: bool = False) -> tuple[str, dict]:
    """The sequential gate's verdict on the episodes `res` has so far (gate.body_verdict on
    each eval body, gate.type_verdicts on each episode type pooled over them): 'pass' (every
    body and type decided above), 'miss' (one decided below) or 'open'; and each one's
    (verdict, reason), bodies by name, types as "type:<name>"."""
    bodies = res.get("bodies") or {"": res}
    z = gate.z_for(rung.get("gate_alpha", gate.ALPHA), len(bodies))
    each = {k: gate.body_verdict(rung, b, z, at_cap) for k, b in bodies.items()}
    each.update({f"type:{t}": v for t, v in gate.type_verdicts(rung, res, at_cap).items()})
    vs = [v for v, _ in each.values()]
    return ("miss" if "miss" in vs else "open" if "open" in vs else "pass"), each


def passes(rung, res) -> bool:
    """The gate on the episodes `res` has, without running more: decided above on every
    body, open ones by their point estimates (as at the cap)."""
    return gate_verdict(rung, res, at_cap=True)[0] == "pass"


def _first_batch(rung) -> int:
    at = judged_at(rung)
    return at.get("episodes") or (BODY_DR["episodes"] if at.get("body_difficulty") is not None else 20)


def _extend_one(job):
    """One body's next batch (a worker process: the ladder's globals passed in)."""
    global WRESTLER, EVAL_EPISODES
    stage, model, opponent, at, only, start, WRESTLER, EVAL_EPISODES = job
    if WRESTLER:
        os.environ["SUMO_WRESTLER"] = WRESTLER
    import torch
    torch.set_num_threads(1)
    return evaluate(stage, model, opponent=opponent, only=only, start=start, **at)


def _merge(res: dict, more: dict, nominal: dict) -> dict:
    """`res` with another batch's episodes appended (per body), summaries recomputed."""
    if "bodies" not in res:
        recs = gate.records(res) + gate.records(more)
        return {**res, **gate.summarize(recs, nominal, tuple(res["per_ep"].get("m", {})))}
    bodies = dict(res["bodies"])
    for name, b in more.get("bodies", {}).items():
        recs = gate.records(bodies[name]) + gate.records(b)
        bodies[name] = gate.summarize(recs, nominal, tuple(b["per_ep"].get("m", {})), name)
    extra = {k: v for k, v in res.items() if k in ("body_difficulty", "push_difficulty", "difficulty")}
    return {**gate.combine_bodies(bodies), **extra, "bodies": bodies}


def gate_test(rung, res, model: str, opponent: str | None = None) -> tuple[bool, dict]:
    """The sequential gate (docs/gate_test.md, sumo/gate.py) on `model`, from `res`, its
    first batch: undecided bodies run further batches (their totals doubling, in parallel)
    until each is decided or at gate.MAX_EPISODES. Returns (passed, the merged result)."""
    from concurrent.futures import ProcessPoolExecutor
    from sumo.stages import make_stage
    totals = gate.batch_totals(_first_batch(rung))
    at = judged_at(rung)
    nominal = make_stage(rung["stage"]).episode_types() or {}
    for i, total in enumerate(totals[:-1]):
        verdict, each = gate_verdict(rung, res)
        if verdict != "open":
            break
        size = totals[i + 1] - total
        if "bodies" in res:
            # open bodies run on; an open type runs every body on (each from its own count:
            # a body decided earlier may be a batch or more behind)
            type_open = any(v == "open" for k, (v, _) in each.items() if k.startswith("type:"))
            have = {k: len(b["per_ep"]["ok"]) for k, b in res["bodies"].items()}
            todo = [k for k in res["bodies"] if (type_open or each[k][0] == "open") and have[k] < totals[i + 1]]
            jobs = [(rung["stage"], model, opponent, {**at, "episodes": totals[i + 1] - have[k]}, [k], have[k],
                     WRESTLER, EVAL_EPISODES) for k in todo]
            with ProcessPoolExecutor(max_workers=max(1, min(len(jobs), eval_workers()))) as ex:
                for more in ex.map(_extend_one, jobs):
                    res = _merge(res, more, nominal)
        else:
            more = evaluate(rung["stage"], model, opponent=opponent, start=total, **{**at, "episodes": size})
            res = _merge(res, more, nominal)
    verdict, each = gate_verdict(rung, res, at_cap=True)
    decided, each_decided = gate_verdict(rung, res)
    early = ""
    if decided == "miss":
        # stopped once one row was decided below: the rows still open never got their
        # episodes, so show them open (their point estimates decide nothing)
        each = each_decided
        n_open = sum(v == "open" for v, _ in each.values())
        if n_open:
            early = f" (stopped early on a decided miss; {n_open} still open)"
    log(f"{rung['stage']}: gate {'PASSES' if verdict == 'pass' else 'not yet'}{early}: "
        + "; ".join(f"{k or 'eval'} {why}" if not k.startswith("type:") else f"{k} {v}: {why}"
                    for k, (v, why) in each.items()))
    return verdict == "pass", res


def judged_done(rung, res, model: str, opponent: str | None = None) -> tuple[bool, dict]:
    """Has the rung passed? The sequential gate from `res` (judged with every dial at its
    top: judged_at). A passed rung with a difficulty keeps the judged policy as its
    best.zip. Returns (passed, the result that decided)."""
    ok, res = gate_test(rung, res, model, opponent)
    if not ok:
        return False, res
    latest = os.path.join(run_dir(rung["stage"]), "latest.zip")
    if dials(rung) and os.path.exists(latest):
        copy_pair(latest, os.path.join(run_dir(rung["stage"]), "best.zip"))
    return True, res


def gate_ok(rung, res) -> bool:
    if rung.get("gate") is None:
        return False
    ok = res["success"] >= rung["gate"]
    metrics = ([rung["metric"]] if "metric" in rung else []) + rung.get("also", [])
    for key, thr in metrics:
        val = res.get(key)
        if val is None:
            return False
        ok &= (val >= thr) if thr >= 0 else (val <= -thr)   # negative threshold = "at most"
    return ok


def _gate_ratio(rung, res) -> float:
    """One result's worst gate number as a share of its threshold (>= 1: meets it)."""
    ratios = [res["success"] / rung["gate"]]
    metrics = ([rung["metric"]] if "metric" in rung else []) + rung.get("also", [])
    for key, thr in metrics:
        val = res.get(key)
        if val is None or thr == 0:
            continue
        ratios.append(val / thr if thr > 0 else -thr / max(val, 1e-6))
    return min(ratios)


def gate_score(rung, res) -> float:
    """How near the gate `res` is: the worst ratio (value / threshold) over the gate's
    numbers and, when body-randomized, every eval body. >= 1 passes (like `passes`)."""
    if "bodies" in res:
        return min(_gate_ratio(rung, b) for b in res["bodies"].values())
    return _gate_ratio(rung, res)


def pundit_score(rung, res) -> float:
    """The pundit's view of a policy (docs/glossary.md "Pundit score"): its gate eval's
    success (every dial at its top, every episode type at its nominal share, mean over
    the eval bodies), scaled down by how far the worst gate metric (track,
    height_hold, ...) falls short of its threshold. 0..1, comparable across chunks
    whatever training's difficulty or the teacher's shares were; best.zip goes by it."""
    ratios = [1.0]
    for key, thr in ([rung["metric"]] if "metric" in rung else []) + rung.get("also", []):
        val = res.get(key)
        if val is None or thr == 0:
            continue
        ratios.append(val / thr if thr > 0 else -thr / max(val, 1e-6))
    return float(res["success"]) * float(np.clip(min(ratios), 0.0, 1.0))


BEST_FILE = "best.json"


def note_judged(rung, res, model: str, what: str) -> None:
    """Keep `res`'s success per episode type and per eval body (an eval of the rung's policy:
    unhelped, every dial at its top) in the run's teacher.JUDGED_FILE, where the next chunk's
    teachers (episode-type and body) take their gaps from."""
    bodies = {k: round(float(b["success"]), 4) for k, b in (res.get("bodies") or {}).items()
              if b.get("success") is not None}
    if not res.get("types") and not bodies:
        return
    from sumo import teacher as teacher_mod
    st = {"types": {t: round(float(v), 4) for t, v in (res.get("types") or {}).items()}, "what": what,
          "model": model, "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    if bodies:
        st["bodies"] = bodies
    save_state(os.path.join(run_dir(rung["stage"]), teacher_mod.JUDGED_FILE), st)


def _fewest_per_body(res: dict) -> int:
    """The fewest per-episode outcomes any eval body has in `res` (0 without them)."""
    pe = res.get("per_ep") or {}
    if not pe.get("ok"):
        return 0
    counts: dict = {}
    for b in gate._bodies(pe):
        counts[b] = counts.get(b, 0) + 1
    return min(counts.values())


def keep_best(rung, res, used) -> None:
    """On a rung with a difficulty, best.zip is the policy with the highest pundit score
    (ties to the nearer gate: gate_score), checked after each chunk. Not best by
    training return, as train.py keeps it: with the difficulty moving (and the teacher
    leaning on some episode types), return is highest on the easy stretches. Kept in
    best.json. (Until 2026-11-16 it went by gate_score alone: the worst eval body, a
    min over five ~20-episode estimates, so largely the unluckiest body's draw.)

    latest.zip takes over only on a real gain: its pundit score above best's by PAIRED_Z
    standard errors of their paired success difference (same episodes: `paired`). Until
    2026-11-20 any higher score did, so best.zip swapped on chunk-to-chunk noise of ~0.1-0.2
    and best.json's score crept up on luck (the highest of several draws), which every
    later chunk then had to beat."""
    if not dials(rung):
        return
    d = run_dir(rung["stage"])
    latest = os.path.join(d, "latest.zip")
    if not os.path.exists(latest):
        return
    path = os.path.join(d, BEST_FILE)
    old = load_state(path, None)
    new = (round(pundit_score(rung, res), 4), round(gate_score(rung, res), 4))
    if old and "pundit_score" not in old and "eval" in old:    # a best.json from before the pundit
        old["pundit_score"] = round(pundit_score(rung, old["eval"]), 4)
    best = os.path.join(d, "best.zip")
    if (old and (old.get("seeds") != EVAL_SEEDS or old.get("scored") != rung.get("scored")
                 or paired(res, old.get("eval", {})) is None
                 or _fewest_per_body(old.get("eval", {})) < _fewest_per_body(res))
            and os.path.exists(best)):
        # scored on other episodes, or by other rules (the rung's `scored` tag, bumped when
        # its success or metrics change), or kept without its per-episode outcomes (before
        # 2026-11-20), or on fewer episodes than evals run now (a raised eval_episodes: the
        # pairing would use only the common prefix): not comparable, so score best.zip again now
        opp = best_of(rung["opponent"]) if rung.get("opponent") else None
        ev = evaluate(rung["stage"], best, opponent=opp, **judged_at(rung))
        was = old.get("pundit_score")
        old.update(pundit_score=round(pundit_score(rung, ev), 4), gate_score=round(gate_score(rung, ev), 4),
                   success=round(ev["success"], 4), eval=rounded(ev), seeds=EVAL_SEEDS,
                   scored=rung.get("scored"))
        save_state(path, old)
        log(f"{rung['stage']}: best.zip re-scored (eval seeds v{EVAL_SEEDS}, rules {rung.get('scored')}): pundit score "
            f"{old['pundit_score']:.3f} +- {ev.get('success_se', 0):.3f} (was {was}) {json.dumps(shown(ev))}")
    if old and os.path.exists(best):
        p = paired(res, old.get("eval", {}))
        if p is None:           # (can't be paired: the old rule)
            if (old.get("pundit_score", -1.0), old["gate_score"]) >= new:
                return
        else:
            diff, se = p
            gain = new[0] - old.get("pundit_score", -1.0)
            if gain <= PAIRED_Z * se:
                log(f"{rung['stage']}: best.zip kept (pundit score {new[0]:.3f} vs its {old['pundit_score']:.3f}: "
                    f"{gain:+.3f}, paired success {diff:+.2f} +- {se:.2f}; needs more than {PAIRED_Z * se:.2f})")
                return
    copy_pair(latest, os.path.join(d, "best.zip"))
    save_state(path, {"pundit_score": new[0], "gate_score": new[1], "success": round(res["success"], 4), "seeds": EVAL_SEEDS,
                      "scored": rung.get("scored"),
                      "steps": used, "difficulty": res.get("difficulty"), "eval": rounded(res)})
    log(f"{rung['stage']}: best.zip <- latest.zip (pundit score {new[0]:.3f} +- {res.get('success_se', 0):.3f}"
        + (f", was {old['pundit_score']:.3f}" if old else "") + f"; gate score {new[1]:.3f})")


REGRESSION_FILE = "regression.json"
BASELINE_FILE = "regression_baseline.json"
# gate score this far under the earlier rung's own policy: "forgotten", when the two evals
# can't be paired (lost_to; paired, they go by PAIRED_Z). At gate 0.5 one episode on the
# worst body moves the gate score by 0.2, so this flagged an unchanged policy ~37% of the time
FORGOT = 0.1


def _regress_one(job):
    """One earlier rung's gate on `model` (a worker process: the ladder's globals passed in)."""
    global WRESTLER, EVAL_EPISODES
    stage, model, WRESTLER, EVAL_EPISODES = job
    if WRESTLER:
        os.environ["SUMO_WRESTLER"] = WRESTLER
    import torch
    torch.set_num_threads(1)
    prev = BY_STAGE[stage]
    opp = best_of(prev["opponent"]) if prev.get("opponent") else None
    res = evaluate(stage, model, opponent=opp, **judged_at(prev))
    return res


def _baseline_key(stage: str) -> dict:
    """What a cached baseline was measured with (re-measured when any of it changes)."""
    own = best_of(stage)
    return {"model_mtime": os.path.getmtime(own), "seeds": EVAL_SEEDS, "per_ep": 2, **{k: v for k, v in judged_at(BY_STAGE[stage]).items()}}


def mark_forgotten(stage: str, by: str, model: str, res: dict, own: dict, rung: dict):
    """`stage` forgotten by `by`'s policy (regression): its forgotten.json, so the rungs
    above rehearse it (forgotten_stages)."""
    e = {"by": by, "model": model, "t": time.strftime("%Y-%m-%d %H:%M:%S"),
         "success": round(float(res["success"]), 3), "own_success": round(float(own["success"]), 3),
         "gate_score": round(gate_score(rung, res), 3), "own_gate_score": round(gate_score(rung, own), 3)}
    if "bodies" in res:
        e["bodies"] = {k: round(float(v["success"]), 3) for k, v in res["bodies"].items()}
    save_state(os.path.join(run_dir(stage), FORGOTTEN_FILE), e)


def mark_relearned(stage: str):
    """A forgotten rung that has just passed again (a detour back to it) keeps its mark, so the
    rungs above go on rehearsing it until their regression check finds it remembered (the rung
    above forgot it once without), but notes when and how well it passed: the mark's own
    numbers are from before (2026-12-16: run showed "forgotten, 1%" the morning it passed at 95%)."""
    path = os.path.join(run_dir(stage), FORGOTTEN_FILE)
    e = load_state(path, None)
    res = load_state(os.path.join(run_dir(stage), "PASSED"), {})
    if not e or "success" not in res:
        return
    e["relearned"] = {"t": time.strftime("%Y-%m-%d %H:%M:%S"), "success": round(float(res["success"]), 3)}
    save_state(path, e)
    log(f"{stage}: passed again after {e.get('by', '?')} forgot it: still rehearsed above until a regression "
        f"check finds it remembered")


def unmark_forgotten(stage: str, by: str):
    path = os.path.join(run_dir(stage), FORGOTTEN_FILE)
    if os.path.exists(path):
        os.remove(path)
        log(f"{by}: {stage} remembered again: no longer rehearsed for being forgotten")


def forgotten_stages(rung) -> dict[str, dict]:
    """The rungs below `rung` marked forgotten (their forgotten.json), in ladder order."""
    out = {}
    for r in LADDER[:LADDER.index(rung)]:
        if r.get("retired"):
            continue
        e = load_state(os.path.join(run_dir(r["stage"]), FORGOTTEN_FILE), None)
        if e and best_of(r["stage"]):
            out[r["stage"]] = e
    return out


def regression(rung) -> dict:
    """Log-only check after a rung passes: its best.zip on every earlier gated rung's
    gate, judged as that rung judges it now (judged_at: every dial at its top). Rehearsal
    trains on a few earlier stages, but nothing else re-checks them.

    The gate alone can mislead: an earlier rung may have passed under easier terms
    (before body randomization, say) or been promoted by hand, so its own policy may
    miss its gate today too. So each earlier rung's own best.zip is scored the same way
    (its baseline, cached in its run dir as regression_baseline.json), and a rung counts
    as forgotten when the new policy's success falls significantly under it (lost_to).
    Every evaluation runs in its own process; results go to runs/<run>/regression.json
    and ladder.log."""
    st = rung["stage"]
    model = best_of(st)
    if model is None:
        return {}
    earlier = [r for r in LADDER[:LADDER.index(rung)] if best_of(r["stage"]) and not r.get("retired")
               and r.get("gate") is not None and not r.get("generations")]
    if not earlier:
        return {}
    from concurrent.futures import ProcessPoolExecutor
    log(f"{st}: regression check of {model} on {', '.join(r['stage'] for r in earlier)}")
    base, todo = {}, []
    for r in earlier:
        cached = load_state(os.path.join(run_dir(r["stage"]), BASELINE_FILE), {})
        if cached.get("key") == _baseline_key(r["stage"]):
            base[r["stage"]] = cached["res"]
        else:
            todo.append(r["stage"])
    jobs = [(r["stage"], model) for r in earlier] + [(s, best_of(s)) for s in todo]
    with ladder_pid.job("eval", f"{st}: regression check on {', '.join(r['stage'] for r in earlier)}",
                        runs=[_model_run(model)]), ProcessPoolExecutor(max_workers=min(len(jobs), eval_workers())) as ex:
        results = list(ex.map(_regress_one, [(s, m, WRESTLER, EVAL_EPISODES) for s, m in jobs]))
    mine = dict(zip([r["stage"] for r in earlier], results[:len(earlier)]))
    for s, res in zip(todo, results[len(earlier):]):
        base[s] = res
        save_state(os.path.join(run_dir(s), BASELINE_FILE), {"key": _baseline_key(s), "res": rounded(res)})
    out, forgot = {}, []
    for r in earlier:
        res, b = mine[r["stage"]], base[r["stage"]]
        ok, score, own = passes(r, res), gate_score(r, res), gate_score(r, b)
        lost, how = lost_to(res, b, r)
        out[r["stage"]] = {"passes": ok, "gate_score": round(score, 3), "own_gate_score": round(own, 3),
                           "forgotten": lost, "forgotten_by": how, **shown(res), "own": shown(b)}
        worst = ""
        if "bodies" in res:
            name, wb = min(res["bodies"].items(), key=lambda kv: _gate_ratio(r, kv[1]))
            worst = f", worst body {name} {wb['success']:.2f}"
        verdict = "FORGOTTEN" if lost else ("ok" if ok else "below gate, as its own policy")
        log(f"{st}: regression {r['stage']}: {verdict} (success {res['success']:.2f} vs its own policy's "
            f"{b['success']:.2f}{worst}; gate score {score:.2f} vs {own:.2f}; {how})")
        if lost:
            forgot.append(r["stage"])
        mark_forgotten(r["stage"], st, model, res, b, r) if lost else unmark_forgotten(r["stage"], st)
    save_state(os.path.join(run_dir(st), REGRESSION_FILE), {"model": model, "rungs": out})
    log(f"{st}: regression: " + (f"forgotten: {', '.join(forgot)}" if forgot else "nothing forgotten"))
    return out


# ---------------------------------------------------------------------- lineage
# A rung's policy remembers which rungs it has worked on (runs/<run>/worked_on.json:
# WORKED_FILE), so a rung can be added below rungs already trained (a "detour": it
# starts from the most advanced policy, not the rung below's) and the ladder then
# climbs back up over them with that policy instead of their stale own:
#   seq        when the run's policy last changed, ladder-wide (the largest is the newest
#              policy; runs from before this record get their rung's index)
#   from       the run it was started from (or adopted)
#   worked_on  {stage: {passed, difficulty (0..1.5; 1.0 for a passed rung without one),
#              values / types: its dials then, overall and per episode type}}
# - A fresh rung starts from the newest policy anywhere on the ladder (the rung below's,
#   unless a detour was added below trained rungs), inheriting its worked_on.
# - A passed rung that a newer policy from below climbs back over is re-gated with that
#   policy (`regate`): kept if it still passes or has not significantly lost against its
#   own policy (regression's measure, lost_to); else reopened and trained
#   from the newer policy. An unpassed rung whose own policy is older adopts the newer.
# - Rehearse forward: a rung trains its rehearse list plus every worked-on stage above
#   it (its policy's future), those not yet passed at the difficulty they had got to
#   (train.py --rehearse-dials), on FORWARD_REHEARSE_FRAC of the workers. Its gate also
#   asks that none of them be forgotten (`forward_check`, against the starting policy).
# - Every rung's rehearsal leans toward the stages slipping (train.py --rehearse-teacher, on by
#   default, teacher.SlipTeacher), and its training toward the episode types it is behind on (--teacher).
# - Rehearse backward (2026-11-21): a rung the regression check finds forgotten gets a
#   forgotten.json in its run dir (who forgot it, its success then and its own policy's),
#   and every rung above it rehearses it too, whatever its rehearse list says, until a
#   later regression check finds it remembered again (the file is removed). The rehearsal
#   teacher is told each one's remembered level (its own policy's success, train.py
#   --rehearse-remember), so a stage forgotten before the run began counts as slipping
#   from the start rather than from whatever it first scores. Why: the rehearse lists
#   leave out stages "contained" in later ones (walk_perturbed in crouch_walk in
#   harder_perturbed), and recover's training took walk_perturbed from 0.8 to 0.12 while
#   rehearsing harder_perturbed, which slipped too; nothing then brought it back.
WORKED_FILE = "worked_on.json"
FORGOTTEN_FILE = "forgotten.json"
REMEMBER_FILE = "rehearse_remember.json"
REGATE_FILE = "regate.json"
FORWARD_FILE = "forward.json"
FORWARD_REHEARSE_FRAC = 0.4
# the anchor (train.py --anchor, sumo/symmetric_ppo.py) on rungs rehearsing forward: the
# rehearsal workers' actions held near the starting policy's. recover v1 forgot drills_simple
# (gate success 0.52 -> 0.24) within its first chunk without it
FORWARD_ANCHOR = 1.0


def _names() -> list[str]:
    return [r["stage"] for r in LADDER]


def has_policy(stage: str) -> bool:
    return judged_model(BY_STAGE[stage]) is not None


def stage_status(stage: str) -> dict:
    """What worked_on records about one stage now."""
    passed = os.path.exists(os.path.join(run_dir(stage), "PASSED"))
    st = difficulty.load(run_dir(stage)) or {}
    out = {"passed": passed}
    if st:
        out["difficulty"] = round(float(st["difficulty"]), 4)
        if st.get("values"):
            out["values"] = st["values"]
        if st.get("types"):
            out["types"] = {t: e.get("values") for t, e in st["types"].items() if e.get("values")}
    else:
        out["difficulty"] = 1.0 if passed else None
    return out


def worked_record(stage: str) -> dict | None:
    """runs/<run>/worked_on.json; for a run with a policy from before these records, one
    made up from the ladder (worked on every rung up to its own, seq its index)."""
    rec = load_state(os.path.join(run_dir(stage), WORKED_FILE), None)
    if rec or not has_policy(stage):
        return rec
    i = _names().index(stage)
    return {"seq": i, "from": None,
            "worked_on": {n: stage_status(n) for n in _names()[:i + 1] if has_policy(n)}}


def seq_of(stage: str) -> int:
    rec = worked_record(stage)
    return -1 if rec is None else int(rec["seq"])


def ensure_records():
    """Write the made-up records of runs from before lineage, once (their seqs then hold
    whatever rungs are added to the ladder later)."""
    for n in _names():
        if not os.path.exists(os.path.join(run_dir(n), WORKED_FILE)):
            rec = worked_record(n)
            if rec:
                save_state(os.path.join(run_dir(n), WORKED_FILE), rec)


def _next_seq() -> int:
    return max([seq_of(n) for n in _names()] + [-1]) + 1


def head() -> str | None:
    """The stage whose policy is the newest on the ladder."""
    have = [n for n in _names() if has_policy(n)]
    return max(have, key=seq_of) if have else None


def carried(rung) -> str | None:
    """The newest policy below `rung`: what a climb brings up to it."""
    below = [n for n in _names()[:_names().index(rung["stage"])] if has_policy(n) and not retired(n)]
    return max(below, key=seq_of) if below else None


def milestone_before(stage: str, init: str | None, src: str | None):
    """runs/milestones: the policy before it ever saw this rung (sumo/milestones.py;
    kept if already there, so only a rung's first fresh start writes it). Log-only."""
    if init is None:
        return
    try:
        d = milestones.save(WRESTLER, "before", stage, init, found="ladder, at the rung's first start",
                            from_stage=src)
        if d:
            log(f"{stage}: milestone before_{stage} <- {init}")
    except Exception as e:
        log(f"{stage}: milestone before_{stage} not saved ({e.__class__.__name__}: {e})")


def milestone_passed(rung):
    """runs/milestones: the passed policy and the one halfway through (sumo/milestones.py). Log-only."""
    st = rung["stage"]
    try:
        model = judged_model(rung) or best_of(st)
        if model:
            for d in milestones.on_passed(WRESTLER, st, run_dir(st), model):
                log(f"{st}: milestone {os.path.basename(d)} saved")
    except Exception as e:
        log(f"{st}: milestones at the pass not saved ({e.__class__.__name__}: {e})")


def note_worked(rung, src: str | None = None):
    """The rung's policy is about to change (a chunk of training, or adopting `src`'s):
    a new seq, its own status, and (when starting from another run) that run's worked_on."""
    st = rung["stage"]
    path = os.path.join(run_dir(st), WORKED_FILE)
    rec = load_state(path, None) or {"from": None, "worked_on": {}}
    if src and src != st:
        rec = {"from": run_name(src), "worked_on": dict((worked_record(src) or {}).get("worked_on", {}))}
    rec["seq"] = _next_seq() if seq_of(st) < 0 or seq_of(st) < max(seq_of(n) for n in _names()) else seq_of(st)
    rec["worked_on"][st] = stage_status(st)
    os.makedirs(run_dir(st), exist_ok=True)
    save_state(path, rec)


def refresh_worked(rung):
    """Update the rung's own entry (difficulty, passed) without a new seq."""
    st = rung["stage"]
    path = os.path.join(run_dir(st), WORKED_FILE)
    rec = load_state(path, None)
    if rec:
        rec["worked_on"][st] = stage_status(st)
        save_state(path, rec)


def forward_stages(rung) -> list[str]:
    """Worked-on stages above this rung (its policy's future), not already rehearsed."""
    names = _names()
    i = names.index(rung["stage"])
    rec = load_state(os.path.join(run_dir(rung["stage"]), WORKED_FILE), None) or {}
    return [s for s in rec.get("worked_on", {}) if s in BY_STAGE and names.index(s) > i
            and s not in rung.get("rehearse", [])
            and not BY_STAGE[s].get("generations") and not retired(s)]


def forward_dials(rung) -> dict:
    """{stage: {values, types}} for the forward stages not yet passed (as worked_on has them)."""
    rec = load_state(os.path.join(run_dir(rung["stage"]), WORKED_FILE), None) or {}
    out = {}
    for s in forward_stages(rung):
        e = rec["worked_on"][s]
        if not e.get("passed") and (e.get("values") or e.get("types")):
            out[s] = {k: e[k] for k in ("values", "types") if e.get(k)}
    return out


def adopt(rung, src: str):
    """The rung goes on from `src`'s policy (newer than its own): its latest.zip and
    best.zip become that policy (the old ones kept as <name>_before_<src>_N.zip, so the
    gate judges the new one whichever it looks at), best.json is dropped (re-picked)."""
    st = rung["stage"]
    model = judged_model(BY_STAGE[src])
    d = run_dir(st)
    k = 1
    while os.path.exists(os.path.join(d, f"latest_before_{src}_{k}.zip")) or             os.path.exists(os.path.join(d, f"best_before_{src}_{k}.zip")):
        k += 1
    for name in ("latest", "best"):
        if os.path.exists(os.path.join(d, f"{name}.zip")):
            copy_pair(os.path.join(d, f"{name}.zip"), os.path.join(d, f"{name}_before_{src}_{k}.zip"))
    copy_pair(model, os.path.join(d, "latest.zip"))
    if os.path.exists(os.path.join(d, "best.zip")):
        copy_pair(model, os.path.join(d, "best.zip"))
    bj = os.path.join(run_dir(st), BEST_FILE)
    if os.path.exists(bj):
        os.remove(bj)
    note_worked(rung, src)
    log(f"{st}: adopts {model} (newer than its own policy; worked on "
        f"{', '.join(worked_record(st)['worked_on'])})")


def _eval_many(stage_models: list[tuple[str, str]]) -> list[dict]:
    """Gate evals of (stage, model) pairs, each in its own process (as regression)."""
    from concurrent.futures import ProcessPoolExecutor
    with ladder_pid.job("eval", "gate evals: " + ", ".join(f"{s} ({_model_run(m)})" for s, m in stage_models),
                        runs=sorted({_model_run(m) for _, m in stage_models})), \
            ProcessPoolExecutor(max_workers=max(1, min(len(stage_models), eval_workers()))) as ex:
        return list(ex.map(_regress_one, [(s, m, WRESTLER, EVAL_EPISODES) for s, m in stage_models]))


def _own_baseline(stage: str) -> dict:
    """The rung's own best.zip on its gate (cached, as regression's baselines)."""
    path = os.path.join(run_dir(stage), BASELINE_FILE)
    cached = load_state(path, {})
    if cached.get("key") == _baseline_key(stage):
        return cached["res"]
    res = _eval_many([(stage, best_of(stage))])[0]
    save_state(path, {"key": _baseline_key(stage), "res": rounded(res)})
    return res


def regate(rung, src: str) -> bool:
    """A passed rung, climbed back over by `src`'s newer policy: does that still hold it?
    Yes if it passes the gate, or hasn't significantly lost against the rung's own
    policy (lost_to) (some old rungs passed on easier terms: regression). Kept in regate.json."""
    st = rung["stage"]
    model = judged_model(BY_STAGE[src])
    res = _eval_many([(st, model)])[0]
    own = _own_baseline(st) if best_of(st) else None
    score = gate_score(rung, res)
    own_score = gate_score(rung, own) if own else None
    how = ""
    gate_ok_, res_c = gate_test(rung, res, model)          # (the sequential gate)
    if gate_ok_:
        ok, res = True, res_c
    elif own is None:
        ok = False
    else:
        lost, how = lost_to(res, own, rung)
        ok = not lost
    save_state(os.path.join(run_dir(st), REGATE_FILE),
               {"src": run_name(src), "src_seq": seq_of(src), "model": model, "ok": ok,
                "gate_score": round(score, 3), "own_gate_score": None if own_score is None else round(own_score, 3),
                "eval": rounded(res)})
    log(f"{st}: re-gate with {model}: {'holds' if ok else 'LOST'} (success {res['success']:.2f}, gate score "
        f"{score:.2f}" + (f" vs its own policy's {own_score:.2f}" if own_score is not None else "")
        + (f"; {how}" if how else "") + ")")
    return ok


def forward_check(rung, model: str) -> tuple[bool, dict]:
    """The forward stages' gates on `model`, against the rung's starting policy's (measured
    once, before its first chunk: forward.json "baseline"). Forgotten: gate score more than
    significantly under the baseline's (lost_to: paired, same episodes). Each check is appended to forward.json "history" (the
    forgetting curve). True when nothing is forgotten (or there is nothing to check).
    Also "worse": significantly under the previous check's (forward.json "last", same episodes):
    forgetting since the last chunk, not since the rung began."""
    fwd = forward_stages(rung)
    if not fwd:
        return True, {}
    path = os.path.join(run_dir(rung["stage"]), FORWARD_FILE)
    state = load_state(path, {})
    base = state.get("baseline", {})
    # a baseline from before per-episode outcomes were kept: measured again (the starting
    # policy's file, if it's still there), so the check can pair the episodes
    again = [s for s in fwd if s in base and "per_ep" not in base[s]
             and state.get("baseline_model") and os.path.exists(state["baseline_model"])]
    jobs = [(s, model) for s in fwd] + [(s, state.get("baseline_model")) for s in again]
    got = _eval_many(jobs)
    res = dict(zip(fwd, got[:len(fwd)]))
    if again:
        base.update({s: rounded(v) for s, v in zip(again, got[len(fwd):])})
        state["baseline"] = base
    out, ok = {}, True
    last = state.get("last", {})
    for s in fwd:
        r = BY_STAGE[s]
        score = gate_score(r, res[s])
        b = gate_score(r, base[s]) if s in base else None
        lost, how = lost_to(res[s], base[s], r) if s in base else (False, "")
        ok &= not lost
        out[s] = {"success": round(res[s]["success"], 3), "gate_score": round(score, 3),
                  "baseline_gate_score": None if b is None else round(b, 3), "forgotten": lost,
                  "baseline_success": round(base[s]["success"], 3) if s in base else None, "by": how}
        if s in last:
            worse, how_l = lost_to(res[s], last[s], r)
            out[s].update(worse=worse, last_success=round(last[s]["success"], 3), by_last=how_l)
    state["last"] = {s: rounded(v) for s, v in res.items()}
    state.setdefault("history", []).append({"model": model, "t": time.strftime("%Y-%m-%d %H:%M:%S"),
                                            "stages": out})
    save_state(path, state)
    log(f"{rung['stage']}: forward check: " + "; ".join(
        f"{s} {'FORGOTTEN' if v['forgotten'] else 'ok'} (success {v['success']:.2f}"
        + (f" vs {v['baseline_success']:.2f} at the start, {v['by']}; gate score {v['gate_score']:.2f} vs "
           f"{v['baseline_gate_score']:.2f}" if v['baseline_gate_score'] is not None else
           f"; gate score {v['gate_score']:.2f}")
        + (f"; {'WORSE' if v['worse'] else 'vs'} {v['last_success']:.2f} last chunk, {v['by_last']}" if "worse" in v else "")
        + ")"
        for s, v in out.items()))
    return ok, out


def forward_baseline(rung, model: str):
    """Before a rung's first chunk: its starting policy on each forward stage's gate."""
    fwd = forward_stages(rung)
    path = os.path.join(run_dir(rung["stage"]), FORWARD_FILE)
    state = load_state(path, {})
    todo = [s for s in fwd if s not in state.get("baseline", {})]
    if not todo:
        return
    res = dict(zip(todo, _eval_many([(s, model) for s in todo])))
    state.setdefault("baseline", {}).update({s: rounded(v) for s, v in res.items()})
    state["baseline_model"] = model
    save_state(path, state)
    log(f"{rung['stage']}: forward baseline of {model}: " + ", ".join(
        f"{s} success {v['success']:.2f} (gate score {gate_score(BY_STAGE[s], v):.2f})" for s, v in res.items()))


def train_chunk(rung, steps: float, init: str, fresh: bool = False, extra: list[str] | None = None):
    st = rung["stage"]
    cmd = [PY, os.path.join(ROOT, "scripts", "train.py"), "--stage", st, "--run-name", run_name(st),
           "--steps", str(int(steps)), "--init", init]
    reh = [r for r in rung.get("rehearse", []) if best_of(r) and not retired(r)]
    lost = forgotten_stages(rung)
    reh += [r for r in lost if r not in reh]             # rehearse backward: the forgotten ones
    fwd = [r for r in forward_stages(rung) if r not in reh]
    if reh or fwd:
        cmd += ["--rehearse", ",".join(reh + fwd)]
        # the rehearsal teacher leans toward stages slipping from a remembered success: the
        # forgotten rungs below (regression), and the forward stages the last forward check
        # found forgotten, at their success before this rung (from 2026-11-24: until then the
        # forward ones had nothing to slip from and kept their base share, so the run rung's
        # v3 sat with goto_opponent forgotten chunk after chunk)
        remember = {s: e["own_success"] for s, e in lost.items()}
        hist = load_state(os.path.join(run_dir(st), FORWARD_FILE), {}).get("history") or []
        if hist:
            remember.update({s: v["baseline_success"] for s, v in hist[-1].get("stages", {}).items()
                             if v.get("forgotten") and v.get("baseline_success") is not None and s in reh + fwd})
        if remember:
            path = os.path.join(run_dir(st), REMEMBER_FILE)
            os.makedirs(run_dir(st), exist_ok=True)
            save_state(path, remember)
            cmd += ["--rehearse-remember", path]
    if fwd:
        cmd += ["--rehearse-frac", str(rung.get("forward_rehearse_frac", FORWARD_REHEARSE_FRAC)),
                "--anchor", str(rung.get("anchor", FORWARD_ANCHOR))]
        fd = forward_dials(rung)
        if fd:
            path = os.path.join(run_dir(st), "rehearse_dials.json")
            save_state(path, fd)
            cmd += ["--rehearse-dials", path]
    if rung.get("opponent"):
        opp = best_of(rung["opponent"])
        if opp:
            cmd += ["--opponent", opp]
    if rung.get("self_play"):
        cmd += ["--self-play"]
    floor = [v for v in (MIN_LOG_STD, rung.get("explore_log_std") if fresh else None) if v is not None]
    if floor:     # a rung's fresh-start raise and the every-chunk floor: the higher
        cmd += ["--min-log-std", str(max(floor))]
    if rung.get("ent_coef"):
        cmd += ["--ent-coef", str(rung["ent_coef"])]
    if KL_TARGET:
        cmd += ["--kl-lr", str(KL_TARGET)]
    if rung.get("mirror"):
        cmd += ["--mirror", str(rung["mirror"]), "--mirror-ramp", str(int(rung.get("mirror_ramp", 2e6)))]
    if rung.get("imitate"):
        cmd += ["--imitate", str(rung["imitate"])]
    if rung.get("z_gain"):
        cmd += ["--z-gain", str(rung["z_gain"])]
    if rung.get("input_lr"):
        cmd += ["--input-lr", str(rung["input_lr"])]
    if rung.get("intent_label"):
        cmd += ["--intent-label", str(rung["intent_label"])]
    if rung.get("trunk_floor"):
        cmd += ["--trunk-floor", str(rung["trunk_floor"])]
    if rung.get("distill"):
        cmd += ["--distill", str(rung["distill"]), "--distill-fade", str(int(rung.get("distill_fade", 0)))]
    if rung.get("generations"):
        cmd += ["--no-best"]       # best.zip is picked by matches, not by training return
    d = dials(rung)
    if d:
        up = min(DIFFICULTY_UP, rung.get("gate") or DIFFICULTY_UP)
        cmd += ["--dials", difficulty.format_dials(d), "--difficulty", str(rung_difficulty(rung)),
                "--difficulty-up", str(up), "--difficulty-down", str(min(DIFFICULTY_DOWN, up / 2)),
                "--backslide", str(BACKSLIDE), "--difficulty-max", str(DIFFICULTY_MAX),
                "--no-best"]       # best.zip: the judged policy, written when the rung passes
    else:
        body = body_difficulty(rung)
        if body:
            cmd += ["--body-difficulty", str(body)]
            os.makedirs(run_dir(st), exist_ok=True)
            save_state(dr_state_path(st), {"difficulty": body})   # also marks the run as randomized (live.py)
    cmd += (extra or []) + ADDITIONAL_ARGS + ["--restart-file", RESTART_AT_SAVE]
    # no chunk starts on code mid-edit: wait while the ladder is paused (2026-12-12: one imported half-edited code)
    if os.path.exists(LADDER_PAUSED):
        log(f"train {st}: waiting for runs/ab_queue/ladder_paused to go before starting the chunk")
        while os.path.exists(LADDER_PAUSED):
            ladder_pid.beat()
            time.sleep(10)
    if os.path.exists(RESTART_AT_SAVE):      # this start is on the code on disk already
        os.remove(RESTART_AT_SAVE)
    log(f"train {st}: {' '.join(cmd[2:])}")
    done_file = os.path.join(run_dir(st), "restart.json")      # (train.py RESTART_DONE)
    if os.path.exists(done_file):
        os.remove(done_file)
    # watched (sumo/hang_watch.py): a chunk with no progress for STALL_S (20 min) is killed with its workers and
    # run again from the same init, HANG_RETRIES times (2026-12-16: one sat blocked starting its workers for 5 h)
    for attempt in range(HANG_RETRIES + 1):
        try:
            with open(os.path.join(ROOT, "runs", f"{run_name(st)}.log"), "a") as f:
                hang_watch.run_watched(cmd, run_dir(st), on_poll=ladder_pid.beat,
                                       cwd=ROOT, stdout=f, stderr=subprocess.STDOUT)
            if os.path.exists(done_file):
                break                   # (the rest runs outside the hang retries: they would rerun this chunk)
            return
        except hang_watch.Hung as e:
            where = "; stacks in " + ", ".join(os.path.relpath(p, ROOT) for p in e.dumps) if e.dumps else \
                "; no stack dump (none written before the kill)"
            again = attempt < HANG_RETRIES
            log(f"NOTE: train {st} hung: {e}; killed{where}. "
                + (f"Running the chunk again from {os.path.basename(init)} ({attempt + 1}/{HANG_RETRIES})."
                   if again else "Giving up."))
            if not again:
                raise
    restart_rest(rung, steps, extra, done_file)


def restart_rest(rung, steps: float, extra: list[str] | None, done_file: str):
    """A chunk stopped at a save by RESTART_AT_SAVE: the rest of its steps from latest.zip, on the code on disk
    once runs/ab_queue/ladder_paused is gone."""
    st = rung["stage"]
    done = int(load_state(done_file, {}).get("steps_done", 0))
    os.remove(done_file)
    why = ""
    if os.path.exists(RESTART_AT_SAVE):
        with open(RESTART_AT_SAVE) as f:
            why = f.read().strip()
        os.remove(RESTART_AT_SAVE)
    left = int(steps) - done
    log(f"NOTE: train {st} stopped at a save for a restart ({why or 'no reason given'}): {done} of {int(steps)} "
        f"steps done" + (f", running the other {left} on the code on disk" if left > 0 else ", chunk complete"))
    if left > 0:
        train_chunk(rung, left, os.path.join(run_dir(st), "latest.zip"), False, extra)


# ---------------------------------------------------------------------- bout-decided rungs
def copy_pair(src_zip: str, dst_zip: str):
    """Copy a policy .zip and its _vecnormalize.pkl (if any)."""
    os.makedirs(os.path.dirname(dst_zip), exist_ok=True)
    shutil.copy(src_zip, dst_zip)
    vn = src_zip[:-4] + "_vecnormalize.pkl"
    if os.path.exists(vn):
        shutil.copy(vn, dst_zip[:-4] + "_vecnormalize.pkl")


def match(cand: str, opponents: list[str], bouts: int, seed: int = 0, highlights: dict | None = None) -> dict:
    """`cand` plays `bouts` sumo bouts, spread evenly over `opponents`, half of
    them from each side. Its score counts a draw as half a win; score_lb is the
    lower end of the score's 95% normal interval. drain / opp_drain: mean body
    stamina per second each side drained by its own effort. highlights: {"dir":
    scratch folder, "source": name, "bouts": list, "cand_gen": the candidate's
    generation if crowned} writes every bout's replay there and appends its entry
    (sumo/highlights.py)."""
    from sumo import generations
    from sumo.bout import BoutPool, BoutSpec
    ath = None
    if WRESTLER:
        from sumo import roster
        ath = roster.resolve_athlete(WRESTLER)
    specs = []
    for k in range(bouts):
        opp = opponents[k % len(opponents)]
        east = k % 2 == 0          # alternate sides: the candidate is wrestler A in half
        specs.append(BoutSpec(ath, ath, cand if east else opp, opp if east else cand,
                              seed=seed + k, meta={"cand": 0 if east else 1}))
        if highlights is not None:
            specs[-1].replay = os.path.join(highlights["dir"], f"{highlights['source']}_{k:04d}.json")
            specs[-1].replay_meta = {"stage": "sumo", "source": highlights["source"],
                                     "cand_side": "east" if east else "west", "opponent": os.path.basename(opp),
                                     "gen": generations.match_meta(east, opp)}
    with BoutPool(eval_workers()) as pool:
        results = pool.run_all(specs)
    if highlights is not None:
        highlights["bouts"] += highlight_entries(results, specs, highlights["source"], highlights.get("cand_gen"))
    pts, drain, opp_drain, fouls = [], [], [], 0
    costs, opp_costs = {}, {}
    for r in results:
        c = r.meta["cand"]
        pts.append(0.5 if r.winner is None else float(r.winner == c))
        drain.append(r.drain_rate[c])
        opp_drain.append(r.drain_rate[1 - c])
        fouls += r.how == "kinjite" and r.winner != c
        for k, v in r.costs[c].items():
            costs.setdefault(k, []).append(v)
        for k, v in r.costs[1 - c].items():
            opp_costs.setdefault(k, []).append(v)
    pts = np.array(pts)
    score = float(pts.mean())
    return {"score": score, "score_lb": score - 1.96 * float(pts.std()) / np.sqrt(len(pts)),
            "wins": int((pts == 1).sum()), "draws": int((pts == 0.5).sum()), "bouts": len(pts),
            "drain": float(np.mean(drain)), "opp_drain": float(np.mean(opp_drain)), "cand_fouls": fouls,
            # behaviour costs (sumo/costs.py), mean per second: the candidate's, then its opponents'
            **{f"cost_{k}": float(np.mean(v)) for k, v in costs.items()},
            **{f"opp_cost_{k}": float(np.mean(v)) for k, v in opp_costs.items()}}


def highlight_entries(results, specs, source: str, cand_gen: int | None = None) -> list[dict]:
    """sumo/highlights.py save_round's bout entries for a pool's results. throwback: the
    candidate (meta "cand") losing to an older champion, by the generations between."""
    out = []
    for k, (r, sp) in enumerate(zip(results, specs)):
        if not r.highlight or "error" in r.highlight:
            continue
        e = {"path": sp.replay, "source": source, "n": k, "f": r.highlight, "kimarite": r.kimarite}
        c = r.meta.get("cand")
        if cand_gen is not None and c is not None and r.winner == 1 - c:
            m = re.search(r"gen_(\d+)", os.path.basename(sp.west_policy if c == 0 else sp.east_policy))
            if m and cand_gen - int(m.group(1)) > 1:      # older than the champion it just played
                e["throwback"] = float(cand_gen - int(m.group(1)))
        out.append(e)
    return out


def save_highlights(rung, rnd: int, gen: int, crowned: bool, hl: dict, used: float):
    """Keep a round's highlights (sumo/highlights.py; the rung's "highlights" dict may set
    keep / cap_gb). A failure is logged, never fatal: highlights must not stop a climb."""
    try:
        from sumo import highlights
        opt = rung.get("highlights") or {}
        run = run_name(rung["stage"])
        out = highlights.round_dir(run, rnd, gen, crowned)
        for line in highlights.save_round(hl["bouts"], out, {"run": run, "round": rnd, "gen": gen,
                                                             "crowned": crowned, "steps": used},
                                          keep=opt.get("keep", highlights.KEEP),
                                          cap_gb=opt.get("cap_gb", highlights.CAP_GB)):
            log(f"{rung['stage']}: {line}")
    except Exception as e:
        log(f"{rung['stage']}: highlights failed: {e!r}")


def cost_rates(res: dict, prefix: str = "cost_") -> dict[str, float]:
    """A match result's behaviour-cost rates ({name: rate}), the candidate's or ("opp_cost_") its opponents'."""
    return {k[len(prefix):]: v for k, v in res.items() if k.startswith(prefix)}


def fmt(res: dict) -> str:
    return json.dumps({k: (round(v, 4) if isinstance(v, float) else v) for k, v in res.items()})


def load_state(path: str, default: dict) -> dict:
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return default


def save_state(path: str, state: dict):
    with open(path, "w") as f:
        json.dump(state, f, indent=1)


def champions(stage: str) -> list[str]:
    """That rung's champions, oldest first (runs/<run>/champions/gen_NNN.zip)."""
    return sorted(glob.glob(os.path.join(run_dir(stage), "champions", "gen_*.zip")))


def climb_generations(rung, prev_best: str | None):
    st, g = rung["stage"], rung["generations"]
    d = run_dir(st)
    os.makedirs(d, exist_ok=True)
    state_path = os.path.join(d, "generations.json")
    state = load_state(state_path, {"used": 0.0, "stale": 0, "history": []})
    if not champions(st):                    # generation 0: where the rung starts from
        if prev_best is None:
            raise SystemExit(f"{st}: nothing to start from (train the previous rung first)")
        copy_pair(prev_best, os.path.join(d, "champions", "gen_000.zip"))
        log(f"{st}: generation 0 = {prev_best}")
    # behaviour costs (sumo/costs.py, docs/rl_techniques.md §15): Lagrange multipliers kept
    # between chunks, crowning gated on their budgets
    lag = None
    if rung.get("costs"):
        from sumo.costs import Lagrangian, format_weights
        lag = Lagrangian.from_state(rung["costs"], state.get("costs"))
    while True:
        champs = champions(st)
        gen = len(champs) - 1
        if state["stale"] >= g["patience"]:
            why = f"no new champion in {g['patience']} chunks"
            break
        if gen >= g["max_gens"]:
            why = f"reached {g['max_gens']} generations"
            break
        if state["used"] >= rung["max_steps"]:
            why = f"used {rung['max_steps'] / 1e6:.0f}M steps"
            break
        latest = os.path.join(d, "latest.zip")
        fresh = not os.path.exists(latest)
        weights = lag.weights() if lag else {}
        extra = ["--cost-weights", format_weights(weights)] if weights else []
        train_chunk(rung, rung["chunk"], champs[-1] if fresh else latest, fresh, extra)
        state["used"] += rung["chunk"]
        seed = 1000 * len(state["history"])
        hl = None
        if rung.get("highlights") is not None:       # this round's bouts' replays, for its highlights
            from sumo import highlights
            hl = {"dir": highlights.scratch_dir(), "source": "match", "bouts": [], "cand_gen": gen + 1}
        res = match(latest, [champs[-1]], g["bouts"], seed, highlights=hl)
        ok = res["score"] >= g["win"]
        if ok and gen >= 1 and g.get("old_bouts"):      # and no worse than even against the older ones
            if hl is not None:
                hl["source"] = "old"
            old = match(latest, champs[:-1], g["old_bouts"], seed + 500, highlights=hl)
            res["old_score"] = old["score"]
            ok = old["score"] >= 0.5
        if lag:
            cand, champ = cost_rates(res), cost_rates(res, "opp_cost_")
            # relative budgets: a share of the champion's own rates when first measured (generation
            # 0's, unless costs were added to a rung already under way); kept from then on
            for note in lag.set_budgets(champ):
                log(f"{st}: {note}")
            fits, why = lag.gate(cand, champ)
            if ok and not fits:
                log(f"{st}: won the match but not crowned: {'; '.join(why)}")
            ok = ok and fits
            res["cost_weights"] = weights
            lag.update(cand)                 # the dual step, for the next chunk
            state["costs"] = lag.state()
        if ok:
            gen += 1
            copy_pair(latest, os.path.join(d, "champions", f"gen_{gen:03d}.zip"))
            state["stale"] = 0
        else:
            state["stale"] += 1
        copy_pair(champions(st)[-1], os.path.join(d, "best.zip"))
        state["history"].append({"used": state["used"], "gen": gen, "crowned": ok, **res})
        save_state(state_path, state)
        log(f"{st}: after {state['used'] / 1e6:.0f}M steps vs champion: {fmt(res)} -> "
            + (f"generation {gen} crowned" if ok else f"no new champion ({state['stale']}/{g['patience']})"))
        if hl is not None:
            hl["source"] = "tinker"
        tinker_round(rung, latest, hl)
        if hl is not None:
            save_highlights(rung, len(state["history"]), gen, ok, hl, state["used"])
    with open(os.path.join(d, "PASSED"), "w") as f:
        json.dump({"steps": state["used"], "generations": len(champions(st)) - 1, "why": why}, f, indent=1)
    log(f"{st}: done ({why}), champion generation {len(champions(st)) - 1} -> PASSED")
    milestone_passed(rung)
    if rung.get("tinker") is not None and WRESTLER in (None, "median"):
        from sumo import tinkerer
        log(tinkerer.set_frozen(True, f"{st} passed"))


def tinker_round(rung, policy: str, highlights: dict | None = None):
    """A Tag Tinkerer round with `policy` (sumo/tinkerer.py), if the rung has one
    and the Tinkerer isn't frozen. Only the median ladder tinkers: a specific
    wrestler's fine-tune takes the traits as they are."""
    if rung.get("tinker") is None or WRESTLER not in (None, "median"):
        return
    from sumo import tinkerer
    if tinkerer.frozen():
        return
    lines = tinkerer.run_round(policy, tinkerer.TinkerConfig(**rung["tinker"]), workers=eval_workers(),
                               highlights=highlights)
    for line in "\n".join(lines).split("\n"):
        log(line)


def climb(rung, prev_best: str | None):
    """Climb one rung. Its run directory sits in runs/_live (git-ignored) from the
    moment the rung is worked on until it passes; a stopped or crashed rung stays
    there, and is resumed from there."""
    st = rung["stage"]
    if rung.get("retired"):
        log(f"{st}: retired ({rung['retired']}), skipping")
        return
    climbed = False
    passed = os.path.exists(os.path.join(run_dir(st), "PASSED"))
    src = carried(rung)              # the newest policy below: is it newer than this rung's own?
    newer = src is not None and has_policy(st) and seq_of(src) > seq_of(st)
    if passed and newer and not rung.get("generations"):
        done = load_state(os.path.join(run_dir(st), REGATE_FILE), {})
        if done.get("src_seq") == seq_of(src) and done.get("src") == run_name(src):
            log(f"{st}: already passed, re-gated with {done['model']}: {'holds' if done['ok'] else 'lost'}")
            passed = done["ok"]
        else:
            passed = regate(rung, src)
        if not passed:              # reopen it, from the newer policy
            run_dirs.begin(run_name(st))
            os.remove(os.path.join(run_dir(st), "PASSED"))
            adopt(rung, src)
            newer = False
    elif passed:
        log(f"{st}: already passed, skipping")
    if not passed:
        run_dirs.begin(run_name(st))
        ladder_pid.write(run_name(st))
        if newer and os.path.exists(os.path.join(run_dir(st), "latest.zip")):
            adopt(rung, src)         # an unpassed rung with an older policy of its own
        _climb(rung, prev_best)      # returns only once PASSED is written
        refresh_worked(rung)
        mark_relearned(st)
        climbed = True
    if run_dirs.is_live(run_name(st)):
        run_dirs.finish(run_name(st))
        log(f"{st}: runs/_live/{run_name(st)} -> runs/{run_name(st)}")
    if climbed and not rung.get("generations"):
        try:
            regression(rung)
        except Exception as e:       # log-only: never stops the climb
            log(f"{st}: regression check failed ({e.__class__.__name__}: {e})")


# A rung's MIN_STEPS file (steps, by hand) makes it train that many steps before its gate may pass,
# the existing-policy check skipped: for a detour whose policy may already hold the gate but should
# adapt first (2026-12-15: the run rung reopened on the new body). Counted down per chunk, then removed.
MIN_STEPS_FILE = "MIN_STEPS"


def min_steps_file(st: str) -> str:
    return os.path.join(run_dir(st), MIN_STEPS_FILE)


def min_steps_left(st: str) -> float:
    with open(min_steps_file(st)) as f:
        return float(f.read().strip() or 0)


def min_steps_trained(st: str, steps: float):
    if not os.path.exists(min_steps_file(st)):
        return
    left = min_steps_left(st) - steps
    if left <= 0:
        os.remove(min_steps_file(st))
        log(f"{st}: {MIN_STEPS_FILE} trained off: the gate may pass")
    else:
        with open(min_steps_file(st), "w") as f:
            f.write(f"{left:.0f}\n")


def _climb(rung, prev_best: str | None):
    st = rung["stage"]
    passed = os.path.join(run_dir(st), "PASSED")
    if rung.get("generations"):
        return climb_generations(rung, prev_best)
    used = 0.0
    opp = best_of(rung["opponent"]) if rung.get("opponent") else None
    if os.path.exists(min_steps_file(st)):
        log(f"{st}: {min_steps_left(st) / 1e6:.0f}M steps to train before the gate can pass ({MIN_STEPS_FILE})")
    elif judged_model(rung):    # already has a policy (earlier run): maybe it's good enough
        res = evaluate(st, judged_model(rung), opponent=opp, **judged_at(rung))
        res["pundit_score"] = pundit_score(rung, res)
        log(f"{st}: existing policy eval {json.dumps(shown(res))}")
        note_judged(rung, res, judged_model(rung), "existing policy eval")
        keep_best(rung, res, "pre-existing")
        if gate_verdict(rung, res)[0] != "miss" and forward_check(rung, judged_model(rung))[0]:
            ok, res = judged_done(rung, res, judged_model(rung), opp)
            note_judged(rung, res, judged_model(rung), "gate")
            if ok:
                with open(passed, "w") as f:
                    json.dump({"steps": "pre-existing", **shown(res)}, f, indent=1)
                log(f"{st}: PASSED")
                milestone_passed(rung)
                return
    while used < rung["max_steps"]:
        latest = os.path.join(run_dir(st), "latest.zip")
        fresh = not os.path.exists(latest)
        init, src = (latest, None) if not fresh else (prev_best, None)
        if fresh:
            h = head()                     # the newest policy anywhere (a detour: one above this rung)
            if h is not None and h != st:
                init, src = judged_model(BY_STAGE[h]), h
                if init != prev_best:
                    log(f"{st}: starts from {init}, the newest policy on the ladder (not the rung below's)")
        if init is None:
            raise SystemExit(f"{st}: nothing to start from (train the previous rung first)")
        if fresh:
            milestone_before(st, init, src or (_names()[_names().index(st) - 1] if _names().index(st) else None))
        note_worked(rung, src)
        if forward_stages(rung):
            forward_baseline(rung, init)
        train_chunk(rung, rung["chunk"], init, fresh)
        refresh_worked(rung)
        used += rung["chunk"]
        min_steps_trained(st, rung["chunk"])
        opp = best_of(rung["opponent"]) if rung.get("opponent") else None
        res = evaluate(st, judged_model(rung) or latest, opponent=opp, **judged_at(rung))
        if dials(rung):
            res["difficulty"] = rung_difficulty(rung)    # where training has got to
        res["pundit_score"] = pundit_score(rung, res)
        log(f"{st}: after {used / 1e6:.0f}M steps eval {json.dumps(shown(res))}")
        note_judged(rung, res, judged_model(rung) or latest, f"after {used / 1e6:.0f}M steps")
        keep_best(rung, res, used)
        kept, fwd = forward_check(rung, judged_model(rung) or latest)    # (every chunk: the forgetting curve)
        if gate_verdict(rung, res)[0] == "miss":
            continue                 # decided on the first batch: no more episodes needed
        if os.path.exists(min_steps_file(st)):
            log(f"{st}: gate within reach, but {min_steps_left(st) / 1e6:.0f}M steps still to train ({MIN_STEPS_FILE})")
            continue
        if not kept:
            log(f"{st}: gate within reach, but a forward stage is forgotten: training on")
            continue
        ok, res = judged_done(rung, res, judged_model(rung) or latest, opp)
        note_judged(rung, res, judged_model(rung) or latest, "gate")
        if ok:
            with open(passed, "w") as f:
                json.dump({"steps": used, **shown(res)}, f, indent=1)
            log(f"{st}: PASSED")
            milestone_passed(rung)
            return
    log(f"{st}: gate not reached within {rung['max_steps'] / 1e6:.0f}M steps -- stopping for a human look")
    raise SystemExit(1)


ADDITIONAL_ARGS: list[str] = []
MIN_LOG_STD = None      # --min-log-std: the exploration noise's floor every chunk (docs/multi_expert.md)
N_WORKERS = 12          # bout-evaluation processes (= --n-envs)


def eval_workers() -> int:
    """Evaluation processes: N_WORKERS, or at most game mode's worker count while it is on (sumo/game_mode.py)."""
    from sumo import game_mode
    cap = game_mode.procs_cap()
    return N_WORKERS if cap is None else max(1, min(N_WORKERS, cap))


def main():
    opt_out()     # never parked on the E-cores, however it was launched (sumo/full_speed.py)
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="start", default=None, help="first rung to (re)train")
    ap.add_argument("--only", default=None, help="train just this rung")
    ap.add_argument("--eval", default=None, help="evaluate this rung's best.zip and exit")
    ap.add_argument("--regress", default=None,
                    help="run the regression check (every earlier rung's gate) on this rung's best.zip and exit")
    ap.add_argument("--episodes", type=int, default=None,
                    help="eval episodes (per eval body) for every gate this invocation runs (quick checks)")
    ap.add_argument("--wrestler", default=None,
                    help="climb with this body ('median' or a roster id); runs go to runs/<wrestler>_<stage>")
    ap.add_argument("--n-envs", default="12")
    ap.add_argument("--torch-threads", default="4")
    ap.add_argument("--noise-shrink", default=None,
                    help="train.py --noise-shrink for every chunk: action noise capped at the policy's std / K "
                         "(the cap kept in the run folder's noise_cap.json, so chunks don't shrink it again)")
    ap.add_argument("--min-log-std", type=float, default=None,
                    help="train.py --min-log-std for every chunk (with a rung's explore_log_std on its fresh start, "
                         "the higher): the multi-expert policy's sigma >= 0.1 is -2.303 (moe_learner_run)")
    ap.add_argument("--rehearse-frac", type=float, default=None,
                    help="share of the workers rehearsing on rungs that rehearse forward (FORWARD_REHEARSE_FRAC, "
                         "0.4; a rung's own forward_rehearse_frac still wins)")
    ap.add_argument("--caps", default=None,
                    help="train.py --caps T for every chunk: the mean action's step-to-step change "
                         "in the loss (sumo/symmetric_ppo.py set_caps)")
    args = ap.parse_args()
    global WRESTLER, N_WORKERS, EVAL_EPISODES, FORWARD_REHEARSE_FRAC, MIN_LOG_STD
    if args.min_log_std is not None:
        MIN_LOG_STD = args.min_log_std
        log(f"every chunk: --min-log-std {MIN_LOG_STD}")
    if args.rehearse_frac is not None:
        FORWARD_REHEARSE_FRAC = args.rehearse_frac
        log(f"rehearsing forward on {FORWARD_REHEARSE_FRAC} of the workers")
    WRESTLER = args.wrestler
    if WRESTLER:      # stages.find_policy: the opponent policies a stage looks up (B's)
        os.environ["SUMO_WRESTLER"] = WRESTLER
    EVAL_EPISODES = args.episodes
    N_WORKERS = int(args.n_envs)
    ADDITIONAL_ARGS.extend(["--n-envs", args.n_envs, "--torch-threads", args.torch_threads])
    for flag, v in (("--noise-shrink", args.noise_shrink), ("--caps", args.caps)):
        if v is not None:
            ADDITIONAL_ARGS.extend([flag, str(v)])
            log(f"every chunk: {flag} {v}")
    if WRESTLER:
        ADDITIONAL_ARGS.extend(["--wrestler", WRESTLER])
    os.makedirs(os.path.join(ROOT, "runs"), exist_ok=True)

    if args.regress:
        regression(BY_STAGE[args.regress])
        return
    if args.eval:
        rung = BY_STAGE[args.eval]
        if rung.get("generations"):     # bout rungs: best.zip vs the champion before it
            champs = champions(args.eval)
            opp = champs[-2] if len(champs) > 1 else None
            if opp is None or not best_of(args.eval):
                raise SystemExit(f"{args.eval}: nothing to match yet")
            print(f"{best_of(args.eval)} vs {opp}:\n{json.dumps(match(best_of(args.eval), [opp], 200), indent=1)}")
            return
        opp = best_of(rung["opponent"]) if rung.get("opponent") else None
        res = evaluate(args.eval, judged_model(rung), opponent=opp, **judged_at(rung))
        ok, res = gate_test(rung, res, judged_model(rung), opp)
        print(json.dumps(shown(res), indent=1), "\ngate passed:", ok)
        return

    # every rung's hand-hold against its imitation (stages.help_problems, docs/hand_holds.md),
    # before anything trains: a full action override without imitation teaches nothing
    from sumo.stages import help_problems
    bad = [p for r in LADDER for p in help_problems(r["stage"], float(r.get("imitate") or 0.0),
                                                    helped="hand_hold" in dials(r))]
    if bad:
        raise SystemExit("ladder: action help without its imitation:\n  " + "\n  ".join(bad))

    ensure_records()                # lineage: runs from before worked_on.json get theirs
    ladder_pid.write(None)          # live.py / the viewer: a ladder is running (sumo/ladder_pid.py)
    atexit.register(ladder_pid.remove)
    names = [r["stage"] for r in LADDER]
    first = names.index(args.only or args.start) if (args.only or args.start) else 0
    last = first + 1 if args.only else len(names)
    if args.start and not args.only:   # restarting at a rung re-opens it and everything above
        for n in names[first:]:
            p = os.path.join(run_dir(n), "PASSED")
            if os.path.exists(p):
                os.remove(p)
            for sp in (dr_state_path(n), push_state_path(n), os.path.join(run_dir(n), difficulty.STATE_FILE),
                       os.path.join(run_dir(n), BEST_FILE)):
                if os.path.exists(sp):                 # difficulty starts at 0 again, best is re-picked
                    os.remove(sp)
            # bout rungs keep their champions / multipliers, but get a fresh step budget and patience
            for s in ("generations.json",):
                sp = os.path.join(run_dir(n), s)
                if os.path.exists(sp):
                    state = load_state(sp, {})
                    state["used"], state["stale"] = 0.0, 0
                    save_state(sp, state)
    for i in range(first, last):
        prev = None
        for j in range(i - 1, -1, -1):        # nearest earlier rung with a policy
            if retired(names[j]):
                continue
            prev = best_of(names[j])
            if prev:
                break
        climb(LADDER[i], prev)


if __name__ == "__main__":
    main()
