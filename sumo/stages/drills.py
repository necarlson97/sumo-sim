"""sumo.stages.drills: the strategy drills: Drills (the slots, their helps and judging), DrillsAll, LiftOnly."""
from __future__ import annotations

import os

import mujoco
import numpy as np

from .. import limb_shape
from ..body import pelvis_height
from ..env import BEAT_OBS, CMD_DIM, HEIGHT_OBS, STRAT_K, tag_src
from ..mathutil import clamp, clip, cross, norm
from ..shaping import Potential
from ..strategies import STRIKE_WIN_BLOWS
from ..wrestler import A_GAIT, A_HEIGHT, A_PELVIS, HEIGHT_MAX, HEIGHT_MIN, HEIGHT_RANGE, height_action
from .base import C_CLOCK, C_FACE, C_VEL, PULL_TIP_PHI, Stage, _wrap, _yaw_of, balance_reward, shikiri_for
from .run import Run
from .bout import OpponentStage, ShikiriStart, _face_and_gaze, _toward, find_policy


class Drills(ShikiriStart, OpponentStage):
    """Strategy drills (docs/strategies.md): the episode's strategy slot is the
    strategy code `z` (Stage.strategy_obs; all zero in "own" episodes: "your call"),
    and the win has to come from that slot's play: a finish (kimarite.classify) in
    its group (strategies.FINISHES; strike: also enough of their stamina taken by
    open-hand blows; push: also the hands doing the pushing, `PUSH_HAND` x my weight
    on their trunk / head over the last `PUSH_WINDOW` s, or a shove of `PUSH_SHOVE` x my
    weight before they tipped (strategies.SlotTracker.shove); dodge: any finish of theirs,
    their own step-out or fall included, once they have passed me). Any other finish of theirs ends the episode with nothing won;
    falling, stepping out or a punch foul loses `win_bonus` and the rest of the episode's
    stay pay (`_stay_pay`, discounted: what standing on them would have earned). Per step: the slot's
    shaping (strategies.SlotTracker) x the `style` dial, plus progress (them toward
    the edge; for pull, them tipping toward me), hands on them (`hand_*`: each hand
    shaped toward its spot on them, paid a step per hand on them), facing. Nothing
    pays own balance (since 2026-11-19): losing it costs only if it loses the bout.

    B is the stand_perturbed policy (blind to A: it stands, keeps its balance and
    steps to save itself, as it learned against shoves), or in `advance_share` of
    episodes (a dial) goto_opponent's (it walks at A and leans in, as a real
    opponent comes on: the forward weight pull needs, and a push must meet), at
    `strength` x its muscles. In dodge episodes (rung `drills_advanced`) B charges: the run
    rung's policy (`runner_stage`) told to walk, run or lunge along a fixed world line, toward A
    at the start and never re-aimed (goto_opponent's would follow A's dodge), from
    `charge_dist` apart from rest so it is up to speed when it arrives. A
    sidestep lets it carry on and step out; touching it is not penalized (a nudge as
    it passes helps). dodge's progress is B carrying on along its line once past A.

    Endings: a win that fits the slot pays `win_bonus` plus full pay with no end
    (`_full_pay` per step, discounted; until 2026-12-08 only to max_time, less than a
    time-up's bootstrapped stall in the last ~5 s), so finishing is
    never worse than staying in contact (before 2026-11-19 a win paid only
    `win_bonus` and ended a stream of ~0.4 a step worth ~35 at gamma 0.99: the
    policy learned to lean on them until time ran out). Any other finish of theirs
    pays the rest of the episode at `_stay_pay` (standing on them, facing, no
    style or progress) x `off_slot_rest`: neither a prize nor a loss (drills_advanced: nothing
    more, but in push and own).
    Starts face to face, `far_dist` apart (pelvis to pelvis), or in `shikiri_share`
    of episodes (a dial) with A in shikiri at a bout's spacing (`shikiri_dist`, as
    OpponentStage places a bout's pair), B standing (ShikiriStart).

    Dials: `strength` (B's muscles, weak -> full), `style` (the shaping, high -> its
    floor, never 0: with it gone, slots collapse back to one answer), the hand-hold
    (a closer start, the pair shifted toward the bales behind B; every slot: in a hand-hold
    share of episodes, the slot played all the way (`_helped`: hands onto their spots once
    near, holding only there, and the slot's play: push's press, strike's thrusts, lift's
    lift, the walk-in, pull's step back then let go and aside); B always advancing in pull
    episodes ("pull_still" is the standing B); dodge: B's charge aimed `hh_aim`
    m beside A at full hand-hold, A's back near its bales, the strafe cue and the let-go). Episode types are the slots (and "own"), so the
    teacher and the per-type difficulty follow each slot on its own.

    Removed 2026-11-24 (in git before then), each off or one value since its probe: the
    slap-down pull (`pull_mode` "slap"), strike's state-machine thrusts (`thrust_mode` "state":
    8-20 wins in 60 against the clock's 27), the scripted full pull help (`help_mode` "full"
    and its hips asked low, `pull_height`), a balance-first pause of the help (`recover`: fewer
    wins), the edge pivot (~5 points at best), dodge's step-aside hint (toppled A), pull's
    sidesteps, feet, room, charge and step-back time, the arms giving way (`hand_yield`), the
    walk / hips imitation (`imitate_walk`: pull at the gate 0-0.1 after 35M steps), the probe
    oracle (perfect imitation of the help's pieces: the arms won 66 of 96 against 25, which
    the arm label now teaches), lift's scripted arm plan (0 of 10 helped) and the `grip` and
    `pull_advance` dials (never moved)."""
    name = "drills_simple"
    max_time = 20.0
    opponent_stage = "stand_perturbed"
    slots = ("push", "pull")
    # episodes with no slot asked (type "own": the policy's own choice); under any slot's share since
    # 2026-12-14 (was 0.2, the largest type on drills_advanced, though the one it wins most)
    own_share = 0.06
    DIALS = {**Stage.DIALS, "strength": "strength", "style": "style", "shikiri": "shikiri_share",
             "advance": "advance_share", "still_press": "still_press", "dodge_touch": "dodge_touch",
             "push_press": "push_press", "belt_press": "belt_press", "pull_give": "pull_give",
             "strike_statue": "strike_statue_share"}
    strength = 1.0
    # head cost on sustained jitter only (Stage.head_window). Probe 2026-11-19: the per-step
    # cost took -5 to -6.7/s (as much as hands on paid, +2 to +8.4/s), and drills_simple's
    # best then jittered all through (per-step cost averaging 1.0-1.3, standing or falling,
    # 90th percentile 2.3-4); the allowance is a calm head's (~0.5), so that still costs
    head_window = 1.5
    # the head cost's scale (14 m/s^2, baked 2026-12-28 from head_scale_live; the config's 5 before) and allowance (1.2,
    # 0.5 before). At 5 the cap (4, at 10 m/s^2) sat under the new body's walk (13-15 m/s^2), so 68-75% of the driving
    # drills' steps paid the cap and a smooth walk cost as much as a slam; at 14 the cap is at 28 m/s^2 (~p90) and a jolt
    # is charged by its size. The allowance in those units is the walk's floor (the walk alone ran the 1.5 s average at
    # ~2.0-2.2 at the old scale, so 0.5 taxed every step ~-0.15): every type's cost a step comes out lower than at
    # 5 / 2.0 (docs/reward_audit.md, the head cost).
    head_acc_scale = 14.0
    head_allow = 1.2
    # strike's blows paid K x their pay, not faded by `style` (baked 2026-12-28 at 1; 0 before, faded: at the rung's top
    # 0.3 a full wound-up blow paid +0.3 against an episode's standing pay of ~35 and outcome 30)
    strike_pay_full = 1.0
    style = 0.3
    shikiri_share = 0.4
    advance_stage = "goto_opponent"  # B's policy in advancing episodes (find_policy)
    advance_share = 0.5
    # pull episodes: B always advancing (pull is pulling the one who comes on); pulling a
    # standing B (reach, grip, yank them over) is drills_advanced's "pull_still" (and `pull_yank`)
    # hands on them (every slot; since 2026-11-19): each hand's spot on B (`_hand_spots`:
    # their chest, or mawashi (`spot_parts`), pull on their shoulders, `hand_spread` m either side), paid
    # by potential shaping (gamma Phi' - Phi, Phi = `hand_phi` x exp(-dist / `hand_scale`)
    # per hand) and `hand_on` a step per hand touching or gripping them; the hand-hold
    # blends the hand target actions toward the spots within `hand_help_dist`
    hand_spread = 0.15               # m, each hand's spot either side of B's midline (A's left / right)
    hand_phi = 2.0
    hand_scale = 0.3                 # m
    hand_on = 0.1                    # per hand, a step
    hand_help_dist = 1.2             # m, pelvis to pelvis: the hand-hold's arm help starts
    # the arm help moves the hand targets all the way to the spots (`hand_help` 1 until it went,
    # 2026-11-24). Probe 2026-11-19 with the spots at B's chest body origin (~0.2 m inside them):
    # all the way, hands on 0.49 of steps but A fell in 8 of 12; 0.5, 0.28 and 1 fall; none,
    # 0.15. Short of 1 the hands fall back as B nears (the blend stops a share of the gap
    # short), so the spots are now on B's surface
    # The slot's help is all or nothing per episode: on in a hand-hold share of episodes
    # (`_helped`, drawn at reset), off in the rest; on, it plays the slot all the way:
    # the arm help (hands onto their spots, the press, effort) and the slot's hint
    # (hint_local). Probe 2026-11-19, push at the ladder's hand-hold 0.72 blended part way:
    # hands 0.53 m from their spots, touching 4% of near steps, 0 wins in 12; all the way,
    # 46%, 12 of 12. The rest of the hand-hold (closer start, room behind, B slower in
    # dodge) still fades with the dial
    _helped = False
    # per slot, B's collider the hands are sent to (`_hand_spots`, also the hands-on
    # shaping's), and while the arm help guides them the only one they may hold
    # (Wrestler.grip_allow: a hand meeting the mawashi on its way to the chest held on
    # there, a belt finish, not push's). strike strikes with open hands: holds nothing.
    # dodge gets no arm help (it dodges); nor, since 2026-11-22, push and "own" (episode types,
    # `no_arm_help_types`): the policy had learnt them, and the help only made them fall more
    # (best.zip seeds 5000-5047: push helped 37/48 wins, unhelped 36/48, falls 10 vs 4; own
    # helped 36/48, unhelped 40/48, falls 12 vs 7). Their helped episodes keep the rest (push's
    # walk hint, the nearer start)
    spot_parts = {"belt": "mawashi", "lift": "mawashi"}   # else "chest" (pull: on top of it)
    no_grip_slots = ("strike",)
    no_arm_help_types = ("dodge", "push", "own")
    # the sticky belt (`snap_types`, rung drills_advanced's belt): in every episode of those
    # types a closing hand of mine within `belt_snap` x the hand-hold (0..1) m of their mawashi
    # latches onto it, a hold on their flesh there moves to it, and a hold on it
    # tears only that much further out than a belt hold's own reach (Wrestler.grip_snap). A
    # world help, not on the action: the wins are the policy's own reach and grip. Gone at
    # hand-hold 0. Probes at full hand-hold (20M snapshot, docs/hand_holds.md): 0.09 m without
    # the longer hold (then `belt_hold`, on since) won 47/64 (seeds 7000-): 6 of its 17 losses held the belt 0.2-0.3 s and tore
    # off; with it 55/64, 0.15 m 60/64, 0.2 m 61/64; fresh seeds 8000-8127: 0.15 m 117/128,
    # 0.2 m 124/128 (A fell 3). Holding nothing but the belt (no flesh holds) did worse: 42/64
    snap_types: tuple = ()
    belt_snap = 0.2                  # m at full hand-hold
    hand_press = 0.02                # m, the spots this far into B's surface (a light touch)
    # (the spots are held within each hand target's range. Tried: the arm help giving way as B
    # closed in, its spots stepped back by B's speed toward A, `hand_yield`: 0.5 / 1.0 s changed
    # nothing, probe 2026-11-19; removed 2026-11-24, in git before then)
    # the arm help pushes, in `press_slots`: while a hand is on them its spots sink into B
    # by `_press` m, which climbs (`press_rate` m/s at full shortfall, up to `press_max`)
    # until my hands + forearms push `push_goal` x my weight (the kimarite tracker's
    # "push", what push's win and shaping read), and eases off as my own capture point goes
    # behind the middle of my feet (away from B: the push sending me back), from
    # `press_back` (0, 1) m: none at the first, the goal gone at the second; the arms'
    # effort rises with it (a deep target on a slack arm barely pushes). Touching alone
    # pushed ~2% of my weight, short of `PUSH_HAND` (15%) for a push win
    # the arms' effort while the arm help guides them (every slot). Probe 2026-11-19
    # (drills_simple best, push): the policy's own ~0.1 left the hands 23-37 cm under
    # their chest spots, on B's hands, forearm and mawashi; full effort, 2-15 cm
    hand_effort = 0.6
    press_slots = ("push",)
    # and the legs follow (hint_local): pushing alone, B gave way after the first shove
    # (18% of my weight) and contact broke with my arms at full reach. Also belt / lift
    # once a hand holds their mawashi (yorikiri: walk them out on the belt), and strike
    push_walk = 0.4                  # m/s at full balance (press_level)
    push_walk_keep = 1.0             # s after they last touched me
    walk_slots = ("push", "strike", "belt", "lift")
    # strike: the hands thrust in turn, each spot sunk `thrust_depth` m into them for
    # half of each `thrust_hz` cycle (antiphase), `thrust_back` m short the other half, open handed (grip action at -1) and
    # at full effort, so each thrust is a strike (strikes.StrikeTracker: a force spike)
    # 3 since 2026-11-23 (scripts/strike_lab.py, help forced, 60 starts each, B standing, reload 0.3):
    # at the hand-hold's start (difficulty 0) 52 wins against 2 Hz's 44 (10 seeds won only at 3 Hz,
    # 2 only at 2 Hz): the weakened B fell to the first contact before a 300 N blow at 2 Hz; at the
    # gate's dials 50 against 52
    # The beat runs on episode time, so A sees it: its own input, env.BEAT_OBS (beat_obs, since
    # 2026-11-23; docs/hand_holds.md rule 4). In A's gait clock input (C_CLOCK) it failed (strike_lab,
    # 20M snapshot, same 60 starts): gate 37 wins and 18 A falls against 55 and 3, d0 48 against 56:
    # the policy reads that input as its stride clock (crouch_walk's gait) and stepped to it.
    # 1.5 Hz since 2026-12-13, with the swing (below): a wind-up out to the side needs the time (strike_lab, live
    # latest, helped, 20 episodes, 0.3 m travel rule: counted strokes 26% at 3 Hz, 36% at 2, 44% at 1.5, 51% at 1;
    # 1.5 hit hardest, a median ~600 N, and won most, 17 of 20)
    thrust_hz = 1.5
    # (strike's spots tried raised up their chest or narrowed, `strike_up` / `strike_spread`,
    # strike_lab 2026-11-23: no better, B's arms cover it all; removed 2026-11-24, in git before then)
    thrust_depth = 0.3               # m into them on the thrust
    # m short of their surface between thrusts (room to gather speed). 0.3 since 2026-11-23
    # (scripts/strike_lab.py, help forced, gate dials, 30 starts each, B standing / arms slack):
    # 20 / 27 wins against 0.15's 18 / 24, the share of open blows over 300 N 56 / 61% against 44 / 48%
    thrust_back = 0.3
    # (tried: thrusts switched by each hand's place and touch rather than the clock, `thrust_mode`
    # "state", strike_lab 2026-11-23: every setting 8-20 wins in 60 against the clock's 27; what
    # decides a helped strike is the start, B standing. Removed 2026-11-24, in git before then)
    strike_walk = None               # m/s, strike's walk in while striking (None: push_walk)
    # `$SUMO_STRIKE_RANGE` "LO,HI,SPEED" (2026-12-29, trial strike_range; off: unset, the walk in while touching): from
    # first contact strike's help walks A in past HI m (pelvis to pelvis, horizontal), holds between, and steps back
    # (off the bales, `_off_edge`) under LO, at SPEED m/s x my balance (`press_level`); the legs' cue rows carry it to
    # unhelped steps too. Why (live latest 2026-12-29, strike episodes from first touch, 120 unhelped / helped,
    # runs/probe/strike_range/): A spent 64% of the time with the pelvises under 0.6 m, where strokes land least
    # (stroke_probe: jabs 11% under 0.45 m, 20% at 0.6-0.8, 35-40% past 1 m), walking itself in (A toward B +0.09-0.67
    # m/s at every range, B backing off); the help walked it in too (push_walk while touching). Asked to back off
    # (0.9-1.1 m, 0.8 m/s, helped) A still walked in at +0.31 m/s with B not holding it: the policy never followed a
    # backward cue while striking, so a helped strike_lab grid couldn't show the range's worth (wins 55-63 of 120
    # everywhere); training on the cue is the test
    strike_range = tuple(float(x) for x in os.environ["SUMO_STRIKE_RANGE"].split(",")) \
        if os.environ.get("SUMO_STRIKE_RANGE") else None
    # strike's swing (harite, since 2026-12-13; `strike_swing` False: the straight thrusts above): each hand winds up
    # out to its own side (`swing_out` m beside its shoulder, `swing_fwd` m ahead, `swing_up` m up), clear of my belly,
    # and sweeps in and across at the side of their head (`swing_side` x its radius toward that hand), `swing_depth` m
    # through; at their chest's side when the head is past `swing_head_reach` x the arm's reach. The thrusts' pull
    # back got caught between my belly and their chest (giant: 4% of strokes counted); strike_lab (live latest,
    # helped, 30 episodes, strategies.STRIKE_TRAVEL 0.3 m, STRIKE_HIT 300 N): the swing counted 35% of its strokes
    # and won 23 of 30; a narrower, lower wind-up (out 0.35, up -0.25, ahead 0.2) kept the elbows lower (over the
    # shoulder on 30% of strokes against 44%) but counted 25% and won 15
    # Since 2026-12-13 (later) strike's help offers its strokes side by side (`strike_kinds`: "swing", the
    # harite above; "jab", the straight thrusts), all valid, the policy to learn which work for it when. A helped
    # episode shows them evenly: per hand, as each stroke's wind-up starts, one at random (the episode's own
    # stream, `_strike_rng`). Each stroke has an id; once it lands a counted blow (strategies.strike_counts) or
    # the hand's next wind-up starts, its outcome goes out on that step's row ("stroke_done"), and the trainer
    # imitates what was shown, weighted by how it went (symmetric_ppo IMITATE_HIT / IMITATE_MISS): a stroke
    # that missed is not taught. Every row also carries each stroke's arm action ("alts"): an unhelped label
    # row is imitated toward whichever the policy's own mean is nearest, never pulled to an average of two.
    # (Nearest alone, tried first, left the policy on the jab it leant to: 70% of its picks.)
    # `strike_swing` False: the jab alone (the help before 2026-12-13)
    strike_swing = True
    strike_kinds = ("swing", "jab")
    _strike_rng = None
    _stroke_seq = 0                  # stroke ids, never reused in a worker (the trainer keys outcomes by them)
    _stroke_id = None                # per hand: its stroke now
    _stroke_t0 = None                # per hand: when that stroke's wind-up started
    _stroke_hit = None               # per hand: that stroke has landed
    _stroke_done = None              # outcomes not yet out on a row: [id, landed]
    _stroke_seen = 0                 # strike events already looked at
    _strike_pick = None              # per hand: its stroke now (index in strike_kinds)
    _strike_forced = None            # per hand: that stroke was picked by `strike_pick_gap` (its label offers it alone)
    # (GAP, BAND) m (since 2026-12-29, baked from trial strike_pick_gap_trial; None off, for probes): each wind-up's
    # stroke picked by the pelvises' gap (horizontal) as it starts, for the help and for the label alike: the swing
    # under GAP - BAND, the jab over GAP + BAND, as before between (helped at random, a label the stroke nearest the
    # policy's own). Why: unhelped, the policy jabbed ~92% of its strokes, 41% of them with the pelvises under 0.6 m
    # apart, where they landed 7% (27% from 0.9-1.2 m); the label, nearest the policy's own, called those jabs too. The
    # help's own strokes there: the swing landed 25%, the jab 15%; from 0.8 m the jab 35-45% against the swing's 27-37%
    # (copy of drills_advanced latest 2026-12-27, gate dials, 150 unhelped + 60 helped per stroke, same seeds). The
    # trial (2 chunks, 2026-12-29): close-in strokes landed no more often (-1.3 pts +- 2.0), nothing harmed, but the
    # policy's close-in swings went from 2% of its strokes landing 3% to 7% landing 14%, level with its jabs there
    # (stroke_probe.py, 240 strike episodes each, runs/probe/stroke_swing/): kept to teach the swing.
    strike_pick_gap = (0.7, 0.1)
    _strike_drive = None             # per hand: driving on the last step (a wind-up's start picks)
    _strike_alts = None              # this step's arm action per stroke (Drills.imitation's "alts")
    # strike's rhythm pay (since 2026-12-14), unhelped strike episodes within `hand_help_dist` of B: each hand's speed
    # toward B (horizontal) while the beat drives it in, away from B while it pulls back (left in while the beat's
    # sin > 0, right while < 0: strike_beat, the help's clock), clipped to `rhythm_v` m/s, `rhythm_w` a step at full
    # (both hands), against it as much below. Still arms earn 0, jitter averages 0. Why: the label (weight 4) never
    # moved the deterministic policy, whose arms sat held out ~0.75 forward whatever the beat (label: 0.22 <-> 0.9;
    # the beat explained 1-3% of its hands' movement, 70% of the label's; sweeping the beat input moved its hand
    # targets 0.03): PPO pays for the motion itself now. Not in helped episodes (the help moves the arms).
    # Scored on the 23:00 checkpoint (eval bodies, 12 episodes each, at 0.03): the help's strokes earned 0.42/s near B,
    # the policy's held arms 0.11/s (full: 1.5/s); 0.05 so that gap is ~1.5 a strike episode beside the win's 10
    rhythm_w = 0.05
    rhythm_v = 1.0
    _rhythm_prev = None              # the hands' spots a step ago (rhythm pay)
    # strike's elbows (since 2026-12-14): the help asks each elbow's swivel (wrestler.A_SWIVEL, action units: 0 hangs it
    # down a little out, + out and up, - in) at `strike_swivel` while it strikes, and it's in the label; None leaves it
    # to the policy. The swivel moves the elbow little (helped, 23 starts' worth of arm-steps near B: asked -1.2 rad ->
    # elbow 15 cm under the shoulder, +1.2 -> 10 cm; the policy's own sat at ~0); what raised the elbows was the
    # wind-up, the hand out at shoulder height. So the wind-up is lower and closer since then (`swing_up` 0.05 -> -0.1,
    # `swing_out` 0.5 -> 0.35). Helped, the 23:00 checkpoint, eval bodies x 12 seeds: elbow over the shoulder on 23% of
    # arm-steps near B before (37 / 60 wins), 16-17% after (41 / 60; 43 / 60 on fresh seeds); the swivel at -0.5
    # changed nothing more (16%), the sweep held at chest height little (18 against 20%)
    # strike's arms free of CAPS (since 2026-12-15; Stage.caps_free): with noise on its actions the
    # policy won 30-50% of unhelped strike episodes in training, with its mean (the gate) 0-20%: its
    # mean held the arms out still and the noise struck. CAPS taxes exactly the mean's step-to-step
    # change, ~0.0009 x 10 a batch against imitation's whole ~0.0008, and a beat-following stroke
    # (label swing 0.67 at 1.5 Hz) would add about as much as imitation's pull. So on strike episodes
    # the hand targets and the elbows' swivel are left out of it; the feet (its reason, the 25 Hz
    # dither) and every other type keep it.
    strike_caps_free = (0, 1, 2, 3, 4, 5, 37, 38)
    # strike's hand targets imitated with a wider trust region (since 2026-12-18; the row's "step",
    # symmetric_ppo.IMITATE_STEP x this): with CAPS off the arms the 12-18 16:02 checkpoint followed the beat at
    # last (hand-forward swing over a beat 0.18 / 0.21, was 0.04-0.07; beat input's effect 0.15, was 0.03) but at a
    # third of the label's 0.53, mean |label - mean| 0.28 against 0.25 sd (~0.03) a step; strike still 0/10
    strike_imitate_step = 3.0
    strike_swivel = 0.0
    swing_out = 0.35
    swing_fwd = 0.1
    swing_up = -0.1
    swing_side = 0.7
    swing_depth = 0.25
    swing_head_reach = 0.85
    # lift: the hands on the belt's sides (`lift_spread` of its half length: the hands-on
    # shaping's spots); the walk-in only once carrying `lift_walk` of their weight (before that
    # it made yoritaoshi). (lift_lab's scripted arm plan as a help won 0 of 10 helped; lift's help
    # is DrillsAll's close start, sticky belt and lift assist. Removed 2026-11-24, in git before then)
    lift_spread = 0.8
    lift_walk = 0.5
    # (pull was a slap-down, hatakikomi, until 2026-11-19: 4 wins and 26 falls in 48 with full
    # help. Removed 2026-11-24, in git before then)
    # pull (since 2026-11-19): a pull-down to the side.
    # The hands, closed, go onto the front-top of their shoulders (`_hand_spots`: the chest
    # capsule's front surface raised `pull_up` x its radius) at `hand_effort`, holding only their
    # chest or upper arms (`_pull_geoms`). Once a hand holds (`_pull_t0`), with B coming on: A
    # strafes away from the side B is on (`_pull_side`, B's pelvis left / right of my heading,
    # drawn at random within `pull_centre` m) at `pull_strafe` m/s and back at `pull_back`, turns
    # `pull_turn` rad toward B's side (C_FACE: the arms swing them across me; negative turns away),
    # and over `pull_time` s the hands pull `pull_down` m down and `pull_across` m toward B's
    # side (toward me too, 0.25 m, pulled them onto me), at full effort: they come on past where I was and go down.
    # Before the pull, from contact, the legs give ground at `pull_back` (a zero hint left the
    # policy's push charge on: A drove B backward over the ring in 11 of 12). Probe 2026-11-19
    # (latest.zip, full help, 12 seeds each): these values 6 wins (hatakikomi / hikiotoshi), 6 A
    # falls (B comes on chest to chest and bears A down); strafe 0.3: 4, 0.55: 4, 0.7: 3; turning
    # away instead of toward ~ the same; shifted toward B's bales (not centred, as other slots' starts): 3 wins, 6 falls
    pull_up = 0.6
    pull_centre = 0.05               # m
    pull_strafe = 0.2                # m/s
    pull_back = 0.3                  # m/s
    pull_turn = 0.4                  # rad
    pull_time = 0.5                  # s
    pull_down = 0.35                 # m
    pull_across = 0.35               # m
    pull_come = 0.2                  # m/s
    # pull's turn label (since 2026-12-08): while a hand of mine holds them and the pull is on (pull: from
    # `_pull_t0`; pull_still, `turn_label_types` beyond `arm_label_types`: from the first hold), the
    # torso twist (A_TWIST) and the footstep generator's turn (A_GAIT's third) toward B's side
    # (`_pull_side`, as the C_FACE cue turns) are imitation targets of their own, never carried out,
    # helped or not, until my hips have turned `pull_turn_max` rad from where the label began. Why:
    # the turn reached the policy only through C_FACE, self-distilled, so no stronger than its own
    # answer to it, and in a vacuum (scripts/turn_probe.py, 2026-12-08, drills_advanced latest, median,
    # pull's legs, 12 seeds) the 0.4 rad facing turned the hips 3-10 deg in the pull's 0.5 s; the twist
    # forced turned the chest 19-28 deg in 0.5 s, the gait turn + facing turned the hips 56-62 deg in
    # 1.5 s, no falls. 0: off. `turn_label_carry` (probes only: probe.py --stage-set turn_label_carry=1)
    # carries the label out, the perfect-imitation oracle
    pull_twist_label = 1.0           # A_TWIST target x side (1: the full TWIST_RANGE, 0.5 rad)
    pull_gait_turn_label = 1.0       # A_GAIT turn target x side (x GaitParams.v_turn)
    pull_turn_max = 1.57             # rad
    turn_label_types: tuple = ("pull",)
    turn_label_carry = 0.0
    arm_label_carry = 0.0            # (probes only: pull's arm label carried out, as turn_label_carry)
    belt_label_carry = 0.0           # (probes only: belt's arm and grip label carried out)
    # the yank (`yank_types`, DrillsAll: pull_still, since 2026-12-13): each hand that holds them, and only
    # it, yanks on a beat: while the yank beat (`yank_beat`, `yank_hz` on episode time, A's beat input in
    # every such episode, as strike's) is in its first `yank_duty`, its target goes `yank_in` m toward me and
    # `yank_down` m down from where the hand is, at full effort, closed; the rest of the beat and hands not
    # holding are the policy's (pull's arm script reached for their shoulders and shoved them over). Carried
    # out in helped episodes (imitated), a label in unhelped ones. With the pull assist (`pull_assist`)
    yank_types: tuple = ()
    yank_hz = 1.0 / 0.7
    # the yank's beat at half `yank_hz` (2026-12-16): both held hands yank together, so the mirror image yanks at
    # the same moment, but the beat input's mirror map (sumo/mirror.py "beat", made for strike's alternating
    # hands) shifts it by half a period; at half the rate that half period is one whole yank, the same moment.
    # Before, mirror training taught the mirrored state that its yank was half a beat off.
    # The beat's lead hand (2026-12-18): 0 left, 1 right. Both beats' phases (strike_beat, yank_beat) run half a turn on
    # when the right leads, so strike's right hand goes in while the left would have. The beat input's mirror map
    # (sumo/mirror.py "beat": sin, cos negated) is then exactly flipping the lead, a state the episode can really be in,
    # which check_mirror's mirror copy takes on (`mirror_stage`); before, a left-first drill had no mirror image in the
    # env and the map stood for one. Always 0 in training, so nothing the policy sees or does changed.
    lead = 0
    yank_duty = 0.3 / 0.7
    yank_in, yank_down = 0.3, 0.15   # m
    # the hikiotoshi yank (`$SUMO_PULL_HIKI`=1, since 2026-12-29, a trial on top of pull_power; off: unset). The gate
    # probe of pull_power's 4 chunks (runs/probe/pull_diag/v_*, 32 + 32 unhelped, its rollback point vs after): A learnt
    # to pull down (pull_still 7 -> 42 N at the median, pull 1 -> 48 N) but never snapped (no counted pull's rise past
    # SNAP_MIN) and peaked at 353 N (the one real pull_still win: 900 N, 99 N down). So, during the yank:
    # - the held hands' target `hiki_in` m toward me and `hiki_down` m down (yank_in / yank_down's 0.3 / 0.15): a
    #   farther target in the same time, a faster and harder arm (the slew and the PD go as fast as they can)
    # - the snap's score starting at `pull_snap_min` x my weight of rise (strategies SNAP_MIN 0.15): the half snaps
    #   A makes pay a little, a slow pull (~0.05) nothing
    # imitated as the yank is (helped: carried out; unhelped: a label). A footstep back and aside during the yank (the
    # walk command, A_GAIT forward / left, as a label) was tried and dropped: carried out it felled A in 10-14 of 16
    # helped pull_still episodes (on the beat or held, back or aside), against 3-4 with the arms alone
    # (runs/probe/pull_diag/hv_*, live latest 2026-12-29, seeds 9000+, gate dials; arms alone 1 win of 16, the
    # yank as before 1 of 32)
    _pull_hiki = os.environ.get("SUMO_PULL_HIKI", "") not in ("", "0")
    # pull's direction (`_pull_dir`; baked 2026-12-30 from trial pull_hiki, was `$SUMO_PULL_FACING`): what pays and
    # what the yank label asks is B going forward along their own facing (their heading's forward axis), not toward
    # me: the lean potential, the yank, the held-up share (strategies SlotTracker `facing`), the hands' pull pay
    # (`_pulling_hands`) and the yank / stance label (`_yank_prior`, `_stance`). The user's call (2026-12-29): "get
    # the dummy to fall forward, rather than being pushed backward"; toward me paid against a sidestep or a twist
    # that sends them past me. Facing me it is the same direction.
    # pull's placements (`$SUMO_PULL_PLACE`=1, since 2026-12-29, trial pull_place; off: unset). At the gate's moment
    # (scripts/pull_yank_lab.py, the live policy vs the stage's B, 2026-12-29) A grabs B's chest, now and then an upper
    # arm or the head, almost never the belt: a chest hold slips at 180 N a hand while downing a full-strength B took
    # ~900-1200 N, and pushing on B's back or shoulders paid nothing (only holds counted). So (sumo/pull_place.py):
    # - the hands' pull pay (`pull_hands_pulling`, `_pulling_hands`) takes every hand's force on B, its hold's pull and
    #   its contacts' push, along B's facing (`_pull_dir`) plus down, wherever the hand is: a hook on a shoulder blade
    #   pushing them forward or a hand on top of a shoulder pushing down pays as a pull does
    # - the reach potential (`hand_phi`) pays nearing the nearest of a menu of spots (pull_place.menu_spots: the belt's
    #   sides, the wrists, the shoulders' tops and blades, the back of the head), not the front of the chest; closed at
    #   the end as before, so it nets nothing over an episode. The arm help's spots (`_hand_spots`, pull only) stay
    # - the back pay (`pull_back_w`) off: it paid A stepping away from B along the line between them, against a
    #   sidestep or a turn that sends B forward past A
    # With pull_power's pay on (hands-on by the pull, the snap, the twist) whatever its own switch says.
    _pull_place = os.environ.get("SUMO_PULL_PLACE", "") not in ("", "0")
    pull_place = _pull_place
    # pull's dummy postures (`$SUMO_PULL_POSTURE`, since 2026-12-30, trial pull_posture; off: unset). The runner's own
    # arms hang or reach at A's chest, so the spots pull_place pays (belt, wrists, hooks) are rarely offered: each pull
    # and pull_still episode draws one of `pull_postures` (shares), and B's action dims for it are set over the
    # runner's own (`_pull_posture`), full strength, no give (a posture, not a help: the gate's B draws them too):
    # - "own": the runner's arms as they are
    # - "arms_up": both hands forward at chest height (oshi's hands): the wrists in front of A, for a wrist hold
    # - "lean": over the first `posture_ramp` s of touching, bent forward at the hips (pelvis pitch), head forward and
    #   down, hips lower: B's back, shoulder blades and the back of its head offered to a hook
    # - "upright": hips tall, trunk a little back, hands out to the sides at the waist: the belt open
    # Each posture's targets are action units (body-scaled by the runner's own reach): {dim: value}. A value
    # "SUMO_PULL_POSTURE=NAME" forces one posture (probes).
    _pull_posture = os.environ.get("SUMO_PULL_POSTURE", "")
    pull_posture = _pull_posture not in ("", "0")
    pull_postures = {"own": 0.25, "arms_up": 0.25, "lean": 0.25, "upright": 0.25}
    posture_ramp = 0.3               # s
    POSTURE_DIMS = {
        "arms_up": {0: 0.6, 1: -0.15, 2: 0.7, 3: 0.6, 4: -0.15, 5: 0.7},
        "lean": {A_PELVIS: 0.6, 12: 0.4, 14: -0.3, A_HEIGHT: -0.3},
        "upright": {A_PELVIS: -0.5, A_HEIGHT: 0.3, 0: -0.1, 1: 0.9, 2: 0.3, 3: -0.1, 4: 0.9, 5: 0.3},
    }
    _posture = None
    hiki_in = 0.4 if _pull_hiki else 0.0            # m (0: yank_in / yank_down as before)
    hiki_down = 0.4 if _pull_hiki else 0.0          # m
    pull_snap_min = 0.06 if _pull_hiki else 0.15    # x my weight (strategies SNAP_MIN)
    # the wrist reach (`_wrist_prior`, yank_types; probes only for now, 2026-12-29: a hand
    # closed round their wrist holds ~900 N, not the chest's 180): until a hand holds them, the hands go to their
    # wrists (1: each to the one facing it; 2: both to the wrist on the pull's side, `_pull_side`), closed, held to
    # their forearms, then the yank as usual. 0 off.
    hiki_wrist = 0
    # the stance under the yank (`_yank_prior`; probes only for now, 2026-12-29): with strong holds (the belt, a
    # wrapped wrist) A pulls under 500 N and falls in 5-7 of 16 helped pull_still episodes, its balance the limit, not
    # the hold. While it yanks: hips `stance_sink` m under the asked height (A_HEIGHT) and the head target
    # `stance_lean` m back from where it is (away from them), so the pull leans on my weight. `stance_hold`: all the
    # while a hand holds them, not only the beat's yank. 0 off.
    stance_sink = 0.0
    stance_lean = 0.0
    stance_hold = False
    wrist_back = 0.05                # m, the spot up the forearm from its wrist end
    _turn_yaw0 = None
    # the hand-hold's start is in the middle for pull (not shifted toward B's bales).
    # Probe 2026-11-23 (13:25 snapshot, gate dials, unhelped pull, seeds 9000-9095): base 25/96 wins;
    # the start shifted 0.6 m toward B (more room behind A) 40 (p 0.011); giving less ground 33-38;
    # the help's arms carried out (perfect imitation, the probe oracle) 66 (p < 0.001), and with the
    # pull started sooner (pull_hold_wait 0.1, pull_come 0.1) 66 again: the arms are the gap, not the timing
    # (until 2026-12-11 this was also named `pull_give`, which the give fraction below overrode: it waited 0.6 s)
    pull_hold_wait = 0.5             # s
    # the strafe and turn only while holding them; A steps back all through the pull (shorter:
    # worse, probe 2026-11-20: 0.6 s 17% wins, 0.3 s 9%, against 34%). (Also tried: helped pull's B
    # the charging walker re-aimed at me; removed 2026-11-24 with the other unused knobs)
    _now = 0.0                       # s: env.t at this step's evaluate (`_fits`)
    _weak_now = False                # B weakened this step (for the replay's "drill_help" rows)
    _weak_share = 0.0                # ... by this share of strength (the row's "weak")
    _beat = None                     # helped strike this step: (drive (2,), the hands' spots before the thrust (2, 3))
    _charge_rec = None               # dodge: (B's start, its line, A's start, the aim's offset beside A), world xy
    # the help answers B's motion (since 2026-11-22): from contact it
    # gives ground at `pull_back` only while B comes on (`_b_coming`), else holds still; the
    # pull, once started, is "strafe" (as above: step back and aside, turn, pull across) if B
    # was coming on then, else "back": walk straight back at `still_back` m/s, the hands
    # pulling `still_pull_down` m down and `still_pull_in` m toward me (a still B pulled
    # over its toes). Off: always "strafe". Probe 2026-11-22 (as above): on 29/48, off 25/48
    # (+4 / -0 seeds, McNemar p 0.125)
    still_back = 0.4                 # m/s
    # (tried 2026-11-22: a walk hint slowing A to 0.1-0.2 m/s from 1.4-1.8 m out before
    # contact with a standing B: the policy's walk-in still reached 1.1 m/s and drove B
    # back ~1 m and over, 0 of 48 pull wins either way)
    # pull_still's help, a brake cue (since 2026-11-23; a cue: the policy answers it its own
    # way, self-distilled): within `still_brake_dist` m (pelvis to pelvis) before contact the walk
    # hint says back at `still_brake` m/s, so A arrives at arm's length instead of falling onto B;
    # from first touch, back at `still_back`. 0: off (the pull machinery's hints, which a standing B
    # never set going: hand_hold_prior skips `no_arm_help_types`). The policy walks by its lean, not
    # its walk command: forcing the command (a probe oracle) left A closing at 0.67 m/s as with no
    # help; the cue in the inputs slowed it to 0.51 and cut B knocked over from 18 to 7 of 24, and in
    # 8 more B was drawn over its toes and folded forward (then judged tsukite: kimarite TOUCH_PEAK).
    # Probe 2026-11-23 (snap of latest at 20M, gate dials, seeds 6000-6023, help forced)
    still_brake = 0.3                # m/s
    # pull_still's B leaning in (dial "still_press", since 2026-11-23): in this share of pull_still
    # episodes B stands (stand_perturbed) until we first touch, then presses back into me with
    # advance_stage's policy (goto_opponent: it leans and walks in), the forward weight a pull
    # needs. A standing balance policy never commits forward: pulled, it leans back, and
    # falls away from me when the hold goes (pull_still probes 2026-11-23, brake cue on: 14 of 24
    # down backward at 0.9-1.7 m/s, A's push 0 N in 10 of them; 0-1 pull wins). The same B
    # helped or not (docs/hand_holds.md rule 3); the ladder tapers the share with pull_still's
    # own difficulty
    still_press = 0.0
    # push's standing B the same way (dial "push_press", since 2026-12-12; only past difficulty 1,
    # difficulty.OVERSHOOT): in this share of push episodes whose B stands, it switches to
    # advance_stage's policy once touched and presses back. Why: a standing balance policy never puts
    # its weight forward, so a push walked it back and over in ~2 s whichever one stood there.
    # Probe (live latest 09:1x, push, gate dials, unhelped, seeds 9000-9127): standing B won 54 of 59,
    # A fell 1; harder_perturbed standing 55 / 2; pressing 45 / 13 (all push 81 -> 72 wins, +1 / -10, p 0.012)
    push_press = 0.0
    # belt's B the same way (dial "belt_press", since 2026-12-12; only past difficulty 1, difficulty.OVERSHOOT):
    # in this share of belt episodes B, standing or advancing, switches to advance_stage's policy once touched
    # and presses back (rather than belt_stand_stage's standing policy and belt_adv_stop's halt). Probe (live
    # latest 09:1x, belt, gate dials, unhelped, seeds 9000-9127): 60 -> 29 wins (+6 / -37, p < 0.001), A fell
    # 3 -> 32. (pull got no such dial: the same probe won 5% of pull, and B giving nothing to the pull,
    # pull_give 0, 2%: p 0.38)
    belt_press = 0.0
    _pressing_b = False
    still_brake_dist = 1.0           # m
    # after first touch: walk back at still_back. Probe 2026-11-23 (20M snapshot, B always pressing,
    # help forced): the cue as is won 30 of 48 at the gate's dials, 41 of 48 (85%) at the rung's
    # training dials (B at 0.8 strength, nearer start); walking back only until B came on, then pull's
    # strafing cues, 15 of 24 (as is: 15); the scripted gripping pull-down 21 of 48: its reaching arms
    # shove B away. still_back 0.25 / 0.6: 14 / 12 of 24; still_brake_dist 0.85 / 1.2: 15 / 17;
    # pull_overcommit 0.5: 15 (all within the 24-seed noise). (Those options removed 2026-11-24)
    still_pull_down = 0.2            # m
    still_pull_in = 0.3              # m
    _pull_kind = None
    # DAgger labels (Stage.label_types): unhelped pull steps run the help's script without
    # acting on it (its state is read only in helped episodes, but for the pull side's coin,
    # `_label_rng`, kept off the episode's stream) and leave its arms as a label. Since
    # 2026-11-22: helped pull imitated to within ~0.3-0.4 noise stds, unhelped pull still 3/48
    label_types = ("pull",)
    # of label_types: labelled on every step, helped or not, and never carried out (belt: its
    # help is the sticky belt, a world help; the arm script only labels), the grip label closed
    # only within `label_grip_near` m of their mawashi (`_belt_label_grip`)
    label_only_types: tuple = ()
    label_grip_near = 0.05           # m
    _label_rng = None
    pull_lean = 0.3                  # x my weight on my upper body from theirs: no strafe / turn
    pull_edge = 0.7                  # m: this near the bales the hint walks no further out
    # (tried 2026-11-23, an edge pivot: near the bales with them on me, the walk hint along the
    # bales and the facing turned toward their side: as a cue the policy ignored it (26 vs 28
    # wins in 96), carried out (perfect imitation) 30-31 against 25, B's weight still carried A
    # out. Removed 2026-11-24, in git before then)
    _pull_t0 = None
    _hold_t0 = None
    _pull_side = 0.0                 # +1: B on my left (pulled down on my left, me stepping right)
    push_goal = 0.6                  # x my weight (strategies.PUSH_FORCE: push's shaping pays in full)
    press_rate = 0.5                 # m/s
    press_max = 0.2                  # m into B
    press_back = (0.0, 0.1)          # m, my capture point behind the middle of my feet
    _press = 0.0
    press_level = 1.0                # this step's balance share of push_goal (1: pushing in full)
    # pull's yank (strategies.SlotTracker._yank: my grips pulling them toward me),
    # weight <= 1. 0 here: drills_simple's pull shaping is pull + off feet alone
    pull_yank = 0.0
    gamma = 0.99                   # train.py's PPO gamma (the win's pay for the rest)
    shape_max = 1.5                  # the most a slot's shaping pays a step (push 1; pull's potential pays its
                                     # changes, not a rate, plus the yank's <= 1)
    # a finish of theirs that doesn't fit the slot: the rest of the episode at `_stay_pay` x this
    # (types in `off_slot_kept` always 1). 1 here: neither prize nor loss. drills_advanced: 0
    off_slot_rest = 1.0
    # the per-step standing pay (alive 0.1, face 0.1, the low stance's) only once A has first touched B
    # (any drill but dodge, since 2026-11-23). Before it, a standoff out-earned trying: pull_still probe
    # (latest at 25M, seeds 6000-6023) had 2-3 of 24 never reaching B, 2-3 more holding to time up,
    # discounted return ~17-29 standing off vs ~45 a win and ~0-15 an attempt that knocked B over
    # (off-slot, paid 0), with ~35% of attempts winning. Until touch only the hand-reach potential
    # and the win draw A in
    # no hands-on pay (`hand_on`) in these slots: dodge (since 2026-11-23: it paid the grab that
    # spoils it) and strike (since 2026-11-23, late: it paid up to 10/s for leaning on B against
    # the blows' 1.5/s cap, and at difficulty 0.77 the policy shoved B over with its hands on for
    # 0.7-1.8 s at a time, every blow a fist: 73 of 73 in 20 unhelped gate episodes)
    no_hands_pay_slots = ("dodge", "strike")
    # strike: a cost on a long hand contact, `long_touch_w` a step once my hands have been on them
    # (either, without a break) longer than `long_touch_grace` s; a break with both off restarts
    # it, so a run of strikes costs nothing. The helped thrusts' hand contacts ran
    # 0.02-0.5 s (20 gate episodes, 20M snapshot), the policy's shoves 0.6-1.8 s
    long_touch_slots = ("strike",)
    long_touch_grace = 0.5           # s
    long_touch_w = 0.1               # a step (5/s at 50 Hz; hands-on paid up to 0.2 a step)
    _hand_run = 0.0
    off_slot_kept: tuple = ()
    _advancing = False
    _adv_policy = None
    # pull's B rebuilt (on since 2026-12-07, late, the user's call: docs/experiments.md "Pull's dummy";
    # runs/probe/pull_b): the user saw the old one fall on its own or fall back too easily. That B was
    # goto_opponent's 2026-11-21 policy on PAST walking in (pull_still: stand_perturbed's of 2026-11-10,
    # pressing with goto_opponent's), weakened in full whenever its capture point led its
    # feet after any touch, which a walker's does anyway, even with A holding it up.
    # In every pull-slot episode B is the run rung's policy (`runner_stage`) on body_tune.HUMAN,
    # asked to walk at my pelvis at `pull_walk` m/s (rising at charge_accel), facing me; pull_still's B is
    # asked 0 (standing) until it presses (`_pressing_b`, from first touch). `pull_give` > 0 replaces the
    # capture point trigger: B resists a push, gives to a pull. It takes up to
    # `pull_give` (low-passed at `pull_give_tau`) off only the muscles that hold off a forward tip
    # (`GIVE_JOINTS`' -q groups: plantarflexion, hip, lumbar and thoracic extension; knees left alone:
    # weak knees fold, koshikudake). Untrained probe (96 paired seeds): old B 23 / 33 / 17 wins (pull,
    # helped pull, pull_still), the runner with the old trigger 36 / 30 / 37, the runner with this 19 / 20 /
    # 22: today's pull leaned on B collapsing while A still held it up
    # pull_still's press as a creep (probe 2026-12-08): the pressing B asked for 0.5-1 x `pull_creep` m/s
    # after first touch rather than pull_walk, so pull_still stays a standing B leaning in, not a walk-in. 0: pull_walk
    # Probe (latest 09:41, 96 paired seeds 7000+, still_press 1, unhelped / helped, wins = pull kimarite): walk-in
    # 18 / 36, creep 0.1 25 / 39, 0.2 40 / 43, 0.3 37 / 46; at 0.2 unhelped +29 / -7 seeds against the walk-in,
    # A lost 58 -> 34, standing off to time 10 -> 2
    pull_creep = 0.2                 # m/s (the B asked 0.1-0.2)
    pull_walk = (0.4, 0.7)           # m/s
    # a dial on drills_advanced (since 2026-12-16, the user's call: ladder 0.6 -> 0, DrillsAll's 0, the gate's): the
    # give fades with each pull type's difficulty and is gone at 1, so the gate's B holds itself up as it would
    pull_give = 0.6
    pull_give_tau = 0.15             # s
    # B gives when committed forward (capture point `overcommit_cp` m past its feet toward me, after first touch)
    # while my push on it (contacts along me -> B, less my grips' pull) is under `pull_give_push` x its weight: I
    # gave way or pulled, rather than held it up. (Giving with my grips' pull instead, "grip" mode, probed weak:
    # 9-15 / 9-16 / 12-15 wins.)
    overcommit_cp = 0.1              # m
    pull_give_push = 0.1
    # pull's lean potential (strategies.SlotTracker free_lean, since 2026-12-07 with this dummy) only on the lean
    # I don't hold up: from first touch, x (1 - my push / (pull_free_lean x B's weight)), the same measure the
    # dummy gives to (none at all from pull_give_push x 2). Before it the potential paid B's whole lean: its own
    # walk-in before contact (taken back on contact), and leaning on me while I held it up, which pays the dummy
    # nothing now. Measured on the old shaping (64 paired seeds, pull / pull_still unhelped): it paid the losses
    # as much as the wins (style -0.8 / -1.9 in A-lost episodes, -0.6 / -0.7 in wins). 0: B's whole lean
    pull_free_lean = 0.2
    # pull's reward noise (probe 2026-12-19, runs/probe/pull_reward): the free share above flips 0 <-> 1 step to step
    # as my contact push on their shoulders flickers about pull_free_lean x their weight, so the tip potential
    # (PULL_TIP_PHI 20) jumped up to +16 / -19 a step: per-step sd 1.9 against 0.16 for the yank and lean, 71 such
    # steps a median episode, wins summing it negative. `pull_free_tau` s low-passes the share (0: off).
    # And a pull paid nothing that lasted (the yank and the lean are potentials): `pull_move_w` a metre their capture
    # point rises toward me while my grips pull (strategies.SlotTracker._moved; yank_now >= YANK_REARM), x the free
    # share, up to `pull_move_cap` m an episode: a pull that moves them pays, a yank that leaves them standing doesn't
    # pull's B the runner (True, since 2026-12-07), or (False, probes only for now) goto_opponent's dummy walking in
    # as push's advancing B: a B that leans into the walk, for the pull to have forward weight to take.
    # `pull_runner_share` of pull's episodes (not pull_still's) keep the runner, the rest goto_opponent's dummy
    # (DrillsAll 0.5 since 2026-12-19, runs/probe/pull_leanb: at the gate's full strength the runner won 2-4 of 48
    # helped or not, every help tried; the leaning B 8 unhelped, 11 helped with the yank, real hikiotoshi; it
    # also drives A back to the bales far more, 35-40 falls of 48, the half it costs)
    pull_runner = True
    pull_runner_share = 1.0
    pull_free_tau = 0.0              # s
    pull_move_w = 0.0                # per metre
    pull_move_cap = 1.0              # m
    _move_paid = 0.0
    # pull's power (`$SUMO_PULL_POWER`=1, since 2026-12-28, live item pull_power; off: unset). Gate probe 2026-12-28 (copy
    # of latest, 32 + 32 unhelped gate episodes, every hold's 3-D force logged; runs/probe/pull_diag/x_*): holding B, A
    # pulled them down 9 N (pull_still) and -1 N (pull) at the median, turned them with 35-42 N m at its p90, peaked at
    # ~300 N and snapped (300 N up within 0.2 s) never; the one real pull_still win pulled down 99 N, peaked 900 N and
    # snapped 0.3 a second. None of the three was paid: the yank and the counted pulls took the level force alone, the
    # yank is a potential (a snap pays what a slow pull to its peak pays), nothing paid turning them. So:
    # - `pull_down_w`: my grips' downward pull on them counts in the pull force (the yank, counted pulls, hands-on below)
    # - `pull_snap_w`: each counted pull's snap (strategies SNAP_*: the force's rise over 0.15 s) pays K x its score
    #   x the free share, each later one in the episode `pull_snap_decay` x the last (10 snaps: ~13 at most)
    # - `pull_twist_w`: per J of positive work my grips do turning them (strategies SlotTracker._twist) x the free
    #   share, up to `pull_twist_cap` an episode: pays turning them, by trunk and arms or by turning round, not the twist
    # - `pull_hands_pulling` K: a hand earns its hands-on pay (`hand_on`)
    # only while it pulls them toward me, in proportion: clip(its grip's pull toward me (and down) / (K x my weight),
    # 0, 1) (K 0.0825: a counted pull's per-hand share, YANK_PULSE at both hands). Why: pull and pull_still sat at
    # 0-0.2 at the gate, A holding B with both hands at 20-60 N of pull (pushing 20-50% of the hold) until the stall
    # rule ended it; holding paid +40 a stall, ~187 a 20 s time-up. Re-scored on 32 + 32 gate episodes (copy of
    # latest 2026-12-28, runs/probe/pull_diag): with all four on, a stall +11 -> -7 (pull_still), +11 -> -2 (pull), wins about unchanged; forcing the grip
    # shut (no more pull, A falling more) ruled out the grip's strength. Put live without arms (the user's call: a
    # failing rung), queued behind belt_letgo so no A/B's arms run with it half on
    _pull_power = os.environ.get("SUMO_PULL_POWER", "") not in ("", "0") or _pull_place
    pull_hands_pulling = 0.0825 if _pull_power else 0.0
    pull_down_w = 1.0 if _pull_power else 0.0
    pull_snap_w = 4.0 if _pull_power else 0.0
    pull_snap_decay = 0.7
    pull_twist_w = 0.025 if _pull_power else 0.0     # per J (a 45 deg turn against 200 N m: ~4)
    pull_twist_cap = 5.0
    _snap_paid = 0
    _twist_paid = 0.0
    # pull: stepping back from them once my hands are on (since 2026-12-08): `pull_back_w` per metre I move
    # away while they come on (strategies.SlotTracker back_step), x the free share (none while I hold them up),
    # only with a hand on them, the first `pull_back_cap` m of an episode; not scaled by style. Before it pull's
    # shaping was all potentials (lean, tip, yank: nothing net over an episode), so nothing but the win paid
    # stepping back, and against the resisting dummy the policy walked into B and shoved it over
    pull_back_w = 0.0 if _pull_place else 5.0     # per metre (PULL_PHI's half a win_bonus for a metre)
    pull_back_cap = 1.0              # m
    _back_paid = 0.0
    # no touching, no episode (since 2026-12-08; not dodge): `stall_after` s without touching them, from the
    # start or the last touch (SlotTracker t_last_touch, > 20 N), ends the episode as a loss ("stall", the
    # loss's pay). The stand pay from first touch let a brush buy a standoff: a pull_still replay (live,
    # 09:37) touched once by 2 s, then stood 0.7 m off to time up for +208 (task 144, low 83), while
    # trying lost 63-70% of pull episodes against the resisting dummy; another never touched (-60) but
    # still out-earned a likely loss. 0: off
    stall_after = 4.0                # s
    stall_exempt = ("dodge",)
    # the pull stall (since 2026-12-12; episode types in `pull_stall_types`): once I've touched them, `pull_stall_after`
    # s without a fresh pull (strategies.SlotTracker t_last_pull: my grips' yank rising past YANK_PULSE from under
    # YANK_REARM), from my first touch or my last pull, whichever is later, stalls too, as strike's clock runs from its
    # blows. Why: holding them restarted the touch clock every step, and the yank is a potential (a held or repeated pull
    # nets nothing), so holding a standing B to time up paid best. Probe (live latest 2026-12-12 ~09:45, pull_still,
    # gate dials, unhelped, seeds 9000-9047): 0 wins, 16 held to time up (+43 to +381, median ~290: hands on 90-95%,
    # the hands' stretch toward me -2 to +2.5 cm all bout, no pulls), 21 knocked B over off-slot (~0 to +170), 11 fell.
    # One pull every few seconds keeps it off, so it asks for repeated effort, not a constant one. 0: off
    pull_stall_types: tuple = ()
    pull_stall_after = 0.0           # s
    # belt's stall clock (`belt_stall_after` s, 0: off): once I've touched them, from my first touch or my
    # last hold on their mawashi, whichever is later, so holding their belly or arms to time up stalls too
    # (touching alone kept the touch clock away: a belt probe's time-up held their belly all 20 s for +369)
    belt_stall_after = 0.0           # s
    # belt pays hands-on (`hand_on` a hand, a step) only for a hand holding their mawashi (1: on), not for
    # any touch: a belly hold earned 0.2 a step with both hands, the same as the belt's touch pay
    belt_hands_only = 0
    # belt's let-go (`belt_letgo`, 1: on): in helped belt episodes a hand holding them anywhere but the
    # mawashi, farther from it than the sticky belt's radius (nearer, the sticky belt moves the hold), opens
    # (its grip dim carried out and imitated). The sticky belt moved every near flesh hold for the policy,
    # so no helped episode ever let go and grabbed again
    belt_letgo = 0
    _letgo = False                   # (this episode carries the let-go out: helped ones)
    # lift's drop (2026-12-19, baked 2026-12-28; runs/lift_hybrid/OVERNIGHT.md): the drill
    # teaches lift, let go, stay up. A lift finish (B down or out, `_fits`) no longer ends the episode, nor does the
    # air time alone (`_lifted`): A has to stay up `lift_drop_s` more (only feet on the clay, hips over
    # `lift_drop_hip` x standing, trunk within `lift_drop_lean` deg; lying on B is down too), else it is a loss. And
    # the lift script lets go (grips -1, carried out helped, a label unhelped) once B is past recovering: lifted
    # (`_b_lifted`) and their own capture point more than `lift_drop_gone` m behind their own feet, away from me.
    # Why: after the share fix (fafcf8f) the policy won lift 46-48 of 48 by diving onto B (trunk 60-84 deg, no legs);
    # the hybrid search found arm plans that lift, but after letting go the policy walks after B and falls on them
    # (1 of 24 up, runs/lift_hybrid/v6_gone): staying up has to be paid
    # the stay-up window closed (2026-12-26, the user's call): the win is decided at B's bout-ending touch, as in real
    # sumo; stepping out or landing on B after it no longer loses. It was added against the dive onto B, which the win's
    # air time (`lift_win_air`, by my holds' honest share) and carry's lift posture now keep out. A 0 window also drops
    # its stand-up test at the touch and the stay-up pay. 1.0 s before
    lift_drop_s = 0.0                # s
    # lift's reward fixes (2026-12-19, baked 2026-12-28; docs/reward_audit.md "lift"): the audit found
    # lift paying the drive (progress, B toward the edge: 36% of lift's gate reward) and an early off-slot finish ending
    # the cost stream at 0, so knocking B over beat staying; and the help's sink hanging me on B, which the lean cost
    # charged on the very steps it was imitated. So: progress pays in lift only by the share of B's weight I carry
    # past the floor (a carry-out still pays, a push doesn't); a lift episode ending without a win is charged
    # `lift_off_cost` a step for the rest of the episode (the posture costs staying would have paid, ~0.06 a step);
    # the drop's stay-up window pays the standing pay (so staying up is paid as it happens, not only 1 s on); and the
    # script's sink holds the hands where they are (no pull on the belt while I sink) and its stand leans back and lifts
    # with the arms more (DrillsAll's lift_pitch / lift_lean_back / lift_arm_up)
    lift_off_cost = 0.06
    lift_drop_hip = 0.6
    lift_drop_lean = 60.0            # deg
    lift_drop_gone = 0.03            # m
    _drop_down_t = None
    _stay_fell = False               # (lift's drop) A went down in the stay-up window (help_row's "stay")
    _drop_kim = None
    _drop_gone_t = None
    # the standing dummies told to stand still (2026-12-16, baked 2026-12-28 as "face,h"): B's
    # command in the episodes it stands in (push, strike, pull_still, own, the belt's sturdy stand) was all zero,
    # which stand_perturbed's own dummy read as "stand" but a dummy that has learned drills reads as an own
    # episode, "your call", and fights. So: C_VEL 0 and facing A, Locomotion's still command, and the asked hip
    # height at standing (1.0), as crouch_walk asks it. Advancing, the runner: as before.
    # the standing dummy's arms give once touched (`stand_give`, probe 2026-12-16; as pull_give gives to a pull): from
    # first touch, while B is a standing dummy (`_b_stands`), its arm muscles and its grips' hold lose `stand_give`
    # of their strength, so a dummy that has learned to fight can't throw or drag A down; legs and trunk keep the
    # drill's strength, so it still stands and resists a push.
    stand_give = 0.0
    # probe only (2026-12-16): the standing dummy as a statue (its pose held, hands open, as lift's), to tell B's body
    # from its policy
    stand_statue = False
    # strike's statue share (dial "strike_statue", since 2026-12-19; the user's call): in this share of strike
    # episodes B is the statue (`stand_statue`: its pose held, hands open) in place of its dummy policy, drawn per
    # episode. The ladder runs it 1 -> 0, so all statue at strike's difficulty 0 and the dummy at the gate. Why: on
    # the new body the dummy righted itself once its brace let go (after my 3rd counted blow) or pulled me down,
    # so helped strike won 1 of 30; the statue, which stays down, 6 of 30 (docs/experiments.md "Why can't
    # strike's help win on the new body?")
    strike_statue_share = 0.0
    _statue_ep = False
    # belt's B: `belt_stand_stage` (a stage name, "": the stage's own opponent, stand_perturbed) stands in
    # the standing belt episodes, and with `belt_adv_stop` (1: on) an advancing B stops walking once we
    # have touched and stands with it (no stage: the stage's own). stand_perturbed's B went over within
    # 2-3 s in 8 of 12 standing episodes, and goto_opponent's walked A back 1-2.7 m and over in 16 of 20
    belt_stand_stage = ""
    belt_adv_stop = 0
    _sturdy_policy = None
    # strike's stall clock runs from my last open-hand blow (strategies.STRIKE_STALL_MIN smack on their head /
    # trunk / upper arms), not my last touch (since 2026-12-08), and strike pays no progress (`no_progress_slots`:
    # its win already pays the rest at full). Probe (live latest, gate dials, unhelped, seeds 7000-7023): 19 of 24
    # walked in and knocked B over for +8-10 of progress (off-slot, nothing taken back), and the one that reached
    # time up leaned on B in a low-stance episode for +74 low pay (+91 task): touching kept the stall away
    blow_stall_slots = ("strike",)
    no_progress_slots = ("strike",)
    # and a finish of theirs that doesn't fit strike (knocked over without the blows doing it) takes back
    # the standing pay (alive, face, the low stance) earned in the episode, grown by 1 / gamma a step
    # (`_stand_owed`), so it nets nothing discounted (since 2026-12-08). With progress gone, the knock-overs
    # above still kept +5 to +15 of it against -30 for a fall: the safe answer
    stand_back_slots = ("strike",)
    # `hold_unpaid_slots` (DrillsAll: lift, since 2026-12-13): no standing pay (alive, face, the low stance),
    # no hands-on pay and none of the tracker's belt pay (`belt_pay`): nothing for holding on. (Paying them and
    # taking them back on any end but a win, grown by 1 / gamma, was tried first: a lift failing after 6-8 s
    # owed 400-1000 at its last step, past the reward normalizer's clip, 10 x its std of ~41)
    hold_unpaid_slots: tuple = ()
    _stand_owed = 0.0
    GIVE_JOINTS = ("ankle_flex", "hip_flex", "lumbar_flex", "thoracic_flex")
    _pull_run = False                # this episode's B is the runner
    _pull_v_top = 0.0
    _give = 0.0                      # 0..1, the low-passed pull
    _b_weight = 1.0
    far_dist = (1.1, 1.6)
    shikiri_dist = (1.6, 2.0)
    hh_shikiri_dist = (1.3, 1.5)
    hh_dist = (0.85, 0.95)
    hh_speed = 0.3                   # m/s, the replay's hint arrow at full (Stage.hh_speed)
    # (tried 2026-11-22: pull's foot targets drawn under the hips, `pull_feet`: helped pull 107/128
    # at 0 against 92 at 1 (p 0.017): the lean carries B's weight in the pull. Removed 2026-11-24)
    # dodge: B charges along a fixed world line (toward A at the start, never re-aimed); until
    # 2026-12-07 a walking rung's policy (harder_perturbed's) given that velocity command, now the runner below
    charge_speed = (0.5, 0.8)        # m/s, the runner's walk
    # dodge's hand-hold (since 2026-11-23): B's line aimed `hh_aim` x hand-hold m beside A's start
    # (a side drawn per episode), the same B at the same speed; and (since the same evening) A's back
    # near its bales (`hh_dodge_edge`); no hint, no slower B. Nothing on A's action or inputs, so every win is the policy's
    # own. Probe 2026-11-23 (drills_advanced 20M snapshot, gate dials, seeds 5000-5011): B aimed
    # 1.0 m aside 5/12 wins (4 A lost), 0.7 m 2/12; every cue tried toppled A on its own before
    # contact (aside / back + aside / diagonal hints, goto_facing's goal spot, with or without
    # training wheels: 0-3/12, 6-12 A lost), the old help (aside hint from 1.6 m, B slowed 0.4,
    # pair shifted toward A's bales) 0/10. A charges ~1.4 m/s at B whatever it's told, and
    # stepping off that line drops it: an aim beside A lets that charge meet B side-on as it passes.
    # Fresh seeds 6000-6047 (same snapshot, gate dials but the hand-hold): full 13/48 wins (13 A lost),
    # half 5/48, none 4/48 (full vs none +12/-3, McNemar p 0.035). If full help stays short of the
    # teacher's step up, a wider aim is the knob
    hh_aim = 1.0                     # m at full hand-hold
    hh_dodge_edge = 0.6              # m: A's pelvis this far inside its bales at full hand-hold (the pair shifted that way)
    # (2026-11-23 to 2026-12-08: the old walking B started 0.8-1.0 m off at full hand-hold, already
    # moving; from charge_dist A charged it at ~0.8 m/s whatever it was paid, and most dodges failed on A
    # grabbing B for 1-3 s: hence no hands-on pay in dodge, and strategies.DODGE_TOUCH_* charging a long touch)
    # and (since 2026-11-23, evening) the let-go (`_let_go`, imitated): in helped episodes, once A
    # has touched B strategies.DODGE_TOUCH_GRACE s in all, its hands open and hold nothing. With the
    # close start B got past A or was turned aside in 36-41 of 48, but A's touch ran to a median
    # 1.9 s (arms and body too), so 4 counted. Probe (drills_advanced latest at 13:23, full hand-hold,
    # seeds 6000-6047) as clean dodges with the touch limit at 0.5 / 1.0 / 1.5 / 2.0 s: policy alone
    # 4 / 6 / 11 / 16, let-go 3 / 11 / 16 / 21, A lost 12 -> 7
    # the clean dodge's touch limit (s, the `dodge_touch` dial: eased at low difficulty, as the let-go
    # alone doesn't bring the touch down to strategies.DODGE_TOUCH_MAX); never under that
    dodge_touch = 0.5
    # and (since 2026-12-07) the strafe: in helped dodge episodes A's walk input (C_VEL) asks for a
    # side-step at `dodge_strafe` m/s (strafe trained 0.1-0.5) straight off B's line, away from it on
    # the side A already is (`_dodge_side`), while B's pelvis is still short of mine along its line and
    # mine is under `dodge_clear` m off it: no clock, it resumes if A drifts back in. A cue, as pull's
    # (`_cue_row`: a self-distillation row, the policy's own answer to "strafe" imitated from the
    # free inputs), with the walk command dims (A_GAIT forward, left) pinned to the gait's command
    # for that velocity (the intent label's, Gait.command_for); unhelped dodge steps get the same row
    # as a DAgger label. Helped episodes also carry those two dims out
    # (the scripted gait strafes whatever the policy asks), and `dodge_back` m/s back along B's line
    # comes with the side-step. `dodge_strafe` 0: off. On since 2026-12-07 (late, with the runner, no
    # A/B: the dodge gate sat at 0); with `hh_aim` the cue acts only once the hand-hold's aim beside A
    # drops under `dodge_clear`, and labels unhelped steps meanwhile. Probe
    # 2026-12-07 (drills_advanced latest at 22:07, helped, hand-hold 0 so no aim and the far start,
    # seeds 6000-6047; docs/experiments.md "Dodge: the strafe cue"): side-step alone 2/48 (A still
    # walked 1 m at B in 2 s, mean closing 0.4-0.7 m/s), + back 0.2 4/48, 0.35 5/48, 0.35 with the gait
    # forced 8/48 (closing 0.07-0.16), no help 0/48, the old help (aim + close start) 24/48. What's
    # left: B's walk falls over on its own once A is out of its way (12/48 untouched before 4 s,
    # against 4/48 unhelped), and A falls stepping away (15-16/48)
    dodge_strafe = 0.35              # m/s (GaitParams.v_lat, the walk command's full side-step)
    # (2026-12-08) 1.0, was 0.6 (strategies.DODGE_SIDE): with the runner's far start the cue
    # must act past the hand-hold's aim (hh_aim x 0.72 = 0.72 m at dodge's difficulty then), or A, given
    # time, walked at B (closing +0.3 m/s) and fell in the collision. Probe (drills_advanced latest
    # 2026-12-08 09:41, dodge's own difficulty, helped, seeds 7000-7047): close start 19/48 wins (6 A lost),
    # far 9/48 (17), far + clear 1.0 17/48 (15) with touches past the limit 10 vs 21; unhelped far 2/48
    dodge_clear = 1.0                # m off B's line: the side-step's goal
    dodge_back = 0.35                # m/s along B's line, away from B, with the side-step (give ground)
    # (since 2026-12-10) with my pelvis within `dodge_edge` m of the bales the cue's part toward them is
    # taken out and it steps along them at `dodge_strafe` m/s at least, the way nearest the side-step: the
    # back step aimed A at its own bales (the hand-hold starts A `hh_dodge_edge` 0.6 m inside them), and
    # within 0.5 m of them the cue asked 0.47 of its 0.49 m/s outward (24 helped episodes, 2026-12-10), so
    # helped and labelled steps walked A out. Taking that part out alone left ~0.14 m/s: standing at the edge
    dodge_edge = 0.5
    _dodge_sign = 0.0
    charge_dist = (2.2, 2.8)       # m apart at the start, so B is up to speed when it arrives
    # the runner (since 2026-12-07, late, no A/B: the dodge gate sat at 0): B is the run rung's policy (`runner_stage`) on its
    # own body (body_tune.HUMAN for the episode, SumoEnv.set_tune), asked as Run asks (C_VEL along its
    # fixed line in its heading frame, C_FACE the line's yaw, the gait clock, its own height), one of
    # `charge_kinds` per episode: "walk" (the asked speed rising at `charge_accel` to `charge_speed`),
    # "run" (to `run_speed` x Run.speed_top x B's 100% speed, Gait.top_speed: 1.2-1.7 m/s on the median)
    # and "lunge" (from the shikiri crouch, stages.shikiri_for, that top asked from the first tick, as
    # Run's lunge). Why: the walking policy B had (harder_perturbed's, on PAST) closed at ~0.25 m/s for
    # a 0.5-0.8 m/s ask and fell over untouched within 4 s in 8-12 of 48 once A stepped out of its way
    # (docs/experiments.md "Dodge: the strafe cue")
    # (2026-12-08) the runner starts `charge_dist` apart at any hand-hold, from rest (lunge: its crouch),
    # not 0.8-1.0 m and already moving: that close start was for the old walker against an A that
    # charged it; with the runner at 1.2-1.7 m/s it reached A ~0.5 s in, no time to strafe. The aim
    # (hh_aim) and the strafe cue stay the hand-hold
    runner_stage = "run"
    charge_kinds = {"walk": 0.4, "run": 0.4, "lunge": 0.2}
    charge_accel = 1.6               # m/s^2 (Run.accel, the rung's pinned gate)
    run_speed = (0.7, 1.0)           # x Run.speed_top x B's 100% speed
    _runner = None                   # this dodge episode's kind ("walk", "run", "lunge"), else None
    _runner_policy = None
    # (since 2026-12-11) the runner is fed no opponent (FrozenPolicy.blind), as in its own rung: the run rung
    # trains alone, but its normalizer still remembers earlier rungs' opponents (OPP_PRESENT mean 0.09, so
    # FrozenPolicy's own test, a mean of exactly 0, missed it), and seeing A tripped it. Charging with A moved
    # off its line (40 seeds, docs/experiments.md "The runner dummy sees no opponent"): to the bales walk 6/13,
    # run 9/21, lunge 0/6 seeing A; 13/13, 21/21, 2/6 blind. False: it sees A, as before
    runner_blind = True
    _charge_v = 0.0                  # m/s: B's asked speed now (the runner)
    _charge_top = 0.0                # m/s: what it rises to
    _charging = False
    _charge_vel = None               # B's world velocity command (dodge)
    # low stance (docs/strategies.md "Low stance"): a modifier on any slot, not a slot. In
    # `low_share` of episodes A's hip-height command (height_obs, the one crouch_walk
    # taught; Wrestler.height_base follows it) asks for `low_height` x standing all
    # episode, and `low_pay` x style a step pays: `low_track` share for the pelvis at or
    # under the asked-for height, the rest while touching them for being under them (my
    # pelvis / standing at least `low_under_margin` below theirs / their standing).
    # Wins still count by the slot's own finishes. 0 in drills_simple: off.
    low_share = 0.0
    low_height = (0.78, 0.9)
    low_pay = 0.3
    low_track = 0.5
    low_band = 0.05                  # x standing, the tracking term's width above the asked-for height
    low_under_margin = 0.05
    _low = False
    _a_h = 1.0
    _a_h_free = 1.0                  # the hip height asked of an unhelped episode (the low stance's, or 1)
    # helped imitation (2026-11-21, train.py --imitate, symmetric_ppo.set_imitate): the help
    # replaces the arms' actions outright and steers the legs and hips through inputs (C_VEL
    # hint, asked-for height, not imitated), but PPO credits the policy's own sampled action, so helped wins
    # taught the arms nothing and the legs only "follow the hint": helped pull won 35 of 48,
    # unhelped 4 (probe 2026-11-21, drills_simple latest). In these slots each helped step
    # leaves `_imitate` (SumoEnv.step puts it in info["imitate"]): the action carried out, which of its dims
    # the help set, and the inputs an unhelped episode would show in place of the help's
    # cues, so the policy learns the move from inputs it will have without the help.
    # Which slots' help is imitated: `action_help` (Stage; docs/hand_holds.md). Every episode
    # type whose arm help overrides (all but `no_arm_help_types`) must be listed
    action_help = {
        "pull": "imitate",
    }
    slot: str | None = None
    # episode types besides the slots' own, each playing a slot (its strategy code) against
    # its own dummy, splitting the slot's share: {type: slot}. "pull" is B walking in,
    # "pull_still" (drills_advanced) B standing (`still_types`: never advancing)
    type_slots: dict = {}
    still_types = ("pull_still",)
    # episode types judged by the legs rule (strategies.LegsWatch, SlotTracker `legs`) in place of
    # their slot's own (lift's leg_grab; docs/strategies.md "Attacks on the legs")
    legs_types: tuple = ()
    # episode types left out of the mix (episode_types) until turned on, e.g. one still being built;
    # a forced goal (set_goal, probe.py --goal) still plays them
    types_off: tuple = ()
    # episode types whose B never walks in (whatever `advance_share`), besides `still_types`;
    # unlike those, nothing else about the episode changes (no brake, no nearer start)
    standing_types: tuple = ()

    def episode_types(self):
        share = (1.0 - self.own_share) / len(self.slots)
        out = {}
        for s in self.slots:
            ts = [s] + [t for t, of in self.type_slots.items() if of == s and t not in self.types_off]
            for t in ts:
                out[t] = share / len(ts)
        out["own"] = self.own_share
        return out

    def strategy_obs(self, env, i):
        from ..strategies import one_hot
        return one_hot(self.slot) if i == 0 else np.zeros(STRAT_K)

    def asks_strategy(self, env, i):
        return i == 0

    def hint_local(self, env, force: bool = False):
        """The slot's legs (C_VEL, heading frame), in helped episodes (`_helped`; or with
        `force`, in any: the cues' self-distillation row), all the way. pull: from contact,
        give ground while they come on, then the pull's step back (and strafe); pull_still:
        the brake cue. dodge: the strafe (`_dodge_strafe`). `walk_slots` (push, strike; belt, lift once a hand
        holds their mawashi), within `push_walk_keep` s of touching them: walk into them
        at `push_walk` x my balance (`press_level`), so the push follows B as they give
        way. No hint walks A at them before contact: goto_opponent taught it to find them
        from the opponent inputs alone (until 2026-11-19 a walk-at-them hint out to 0.95 m)."""
        if not (self._helped or force) or self.slot is None:
            return None
        if self.slot == "dodge":
            return self._dodge_strafe(env)
        tr = self.tracker
        g = env.heading_xy(0, env.data.xpos[env.opp.b["pelvis"]])[:2]
        dist = float(norm(g))
        g = g / max(dist, 1e-6)
        side = np.array([-g[1], g[0]])
        if self.ep_type in self.still_types and self.still_brake > 0.0:
            # pull_still's brake: back as I come within reach, then walk back from first touch
            if tr.t_contact <= 0.0:
                return -self.still_brake * g if dist < self.still_brake_dist else None
            return self._off_edge(env, -self.still_back * g)
        if tr.t_contact <= 0.0:
            return None
        if self.slot == "pull":
            if self._pull_kind == "back":
                return self._off_edge(env, -self.still_back * g)
            if self._pull_t0 is None and not self._b_coming(env):
                return np.zeros(2)         # B still: hold on, no ground given
            if self._pull_t0 is None or not self._pull_strafing(env):
                v = -self.pull_back * g    # give ground (a zero hint while touching them didn't stop the
            else:                          # push charge); the strafe only on a hold, them not on me
                v = -self.pull_back * g - self._pull_side * self.pull_strafe * side
            return self._off_edge(env, v)
        if self.slot == "strike" and self.strike_range is not None:
            lo, hi, speed = self.strike_range
            walk = speed * self.press_level
            if dist > hi:
                return walk * g
            if dist < lo:
                return self._off_edge(env, -walk * g)
            return np.zeros(2)
        if self.slot not in self.walk_slots:
            return None
        if self.spot_parts.get(self.slot) == "mawashi" and not self._on_belt(env):
            return None
        if self.slot == "lift" and tr.lift_share < self.lift_walk:
            return None
        if tr.t_last_touch is None or env.t - tr.t_last_touch > self.push_walk_keep:
            return None
        walk = self.strike_walk if self.slot == "strike" and self.strike_walk is not None else self.push_walk
        return walk * self.press_level * g

    def _dodge_strafe(self, env) -> np.ndarray | None:
        """dodge's strafe cue (`dodge_strafe`, heading frame, m/s), or None: B's line (the
        tracker's) through B's pelvis now; while B is still short of me along it and I'm under
        `dodge_clear` m off it, a side-step straight off it, on my side of it (`_dodge_side`)."""
        line = self.tracker.line
        if self.dodge_strafe <= 0.0 or line is None:
            return None
        d = env.data
        me = d.xpos[env.me.b["pelvis"]][:2]
        rel = me - d.xpos[env.opp.b["pelvis"]][:2]
        u = np.asarray(line, dtype=float)
        n = np.array([-u[1], u[0]])
        if float(rel @ u) <= 0.0:                   # B came level with me or past: nothing to step from
            return None
        off = float(rel @ n)
        s = self._dodge_side(off)
        if s * off >= self.dodge_clear:
            return None
        w = s * self.dodge_strafe * n + self.dodge_back * u          # world
        r = float(norm(me))
        if env.cfg.ring_radius - r <= self.dodge_edge and r > 1e-6:  # at my bales: along them, never out
            o = me / r
            w = w - max(0.0, float(w @ o)) * o
            t = np.array([-o[1], o[0]])
            side = float(t @ (s * n)) or float(t @ w) or 1.0
            t = t * np.sign(side)                                    # the bales' way nearest my side-step
            along = float(w @ t)
            w = w + (max(along, self.dodge_strafe) - along) * t      # a full side-step's speed along them
        _, Rh, _ = env.me.heading(d)
        v = Rh.T @ np.array([*w, 0.0])
        return v[:2]

    def _dodge_side(self, off: float) -> float:
        """The side I strafe to, chosen once an episode: the side of B's line I'm on, at
        random within 5 cm of it (the label's stream in unhelped episodes)."""
        if self._dodge_sign == 0.0:
            self._dodge_sign = (float(np.sign(off)) if abs(off) > 0.05
                                else float(self._pull_rng.choice([-1.0, 1.0])))
        return self._dodge_sign

    def _weaken_b(self, env):
        """B's strength this step: in pull episodes it gives to the pull (_give_to_pull); in the others it
        stays at the drill's strength (set at reset)."""
        self._weak_now = False
        self._weak_share = 0.0
        if self.slot == "pull" and self.pull_give > 0.0:
            self._give_to_pull(env)
        elif self.stand_give > 0.0 and self.tracker.t_contact > 0.0 and self._b_stands():
            m, B = env.opp.muscles, env.opp
            cols = getattr(m, "_arm_cols", None)
            if cols is None:
                cols = m._arm_cols = np.array([n.startswith(("shoulder", "elbow")) for n in m.names])
            peak = m._peak_full * max(float(self.strength), 0.05)
            peak[:, cols] *= 1.0 - self.stand_give
            m.peak, B.grip_scale = peak, 1.0 - self.stand_give
            self._weak_now = True
            self._weak_share = float(self.stand_give)

    def _give_to_pull(self, env):
        """`pull_give`: B's muscles that hold off a forward tip lose up to pull_give of their
        strength as my grips pull B toward me (the low-passed pull, `_give`); the rest, and all
        of them under a push, at the drill's strength."""
        d, B = env.data, env.opp
        u = d.xpos[B.b["pelvis"]][:2] - d.xpos[env.me.b["pelvis"]][:2]
        u = u / max(float(norm(u)), 1e-6)
        ids = B.body_ids
        f = sum(float(g.force[:2] @ u) for g in env.me.grips if g.active and g.body in ids)
        # committed forward (capture point past its feet toward me) with my push holding it up under
        # pull_give_push x its weight (contacts along me -> B, less my grips' pull)
        push = self._push_on_b(env, u) - f
        com = d.subtree_com[B.b["pelvis"]]
        cp = com[:2] + d.subtree_linvel[B.b["pelvis"]][:2] / np.sqrt(9.81 / max(float(com[2]), 0.3))
        mid = 0.5 * (d.site_xpos[B.site["foot_l"]] + d.site_xpos[B.site["foot_r"]])[:2]
        lean = float((cp - mid) @ -u)
        target = float(self.tracker.t_contact > 0.0 and lean > self.overcommit_cp
                       and push < self.pull_give_push * self._b_weight)
        self._give += (target - self._give) * env.dt / (self.pull_give_tau + env.dt)
        m = B.muscles
        peak = m._peak_full * max(float(self.strength), 0.05)
        if self._give > 1e-3:
            cols = getattr(m, "_give_cols", None)
            if cols is None:
                cols = m._give_cols = np.array([n in self.GIVE_JOINTS for n in m.names])
            peak = peak.copy()
            peak[1, cols] *= 1.0 - self.pull_give * self._give
            self._weak_now = self._give > 0.2
            self._weak_share = float(self.pull_give * self._give)
        m.peak = peak

    def _push_on_b(self, env, u) -> float:
        """N: my bodies' contact force on B along `u` (me -> B, horizontal)."""
        from ..strategies import contact_push
        return contact_push(env, *self._geom_sets(env), u)

    def _free_lean(self) -> float:
        """The pull slot's `pull_free_lean` for its tracker (0 in other slots)."""
        return float(self.pull_free_lean) if self.slot == "pull" else 0.0

    def _geom_sets(self, env):
        gs = getattr(self, "_gsets", None)
        if gs is None or gs[0] != id(env):
            gs = self._gsets = (id(env), set(env.me.geoms.tolist()), set(env.opp.geoms.tolist()))
        return gs[1], gs[2]

    def help_row(self, env):
        """This frame's helpers, for the replay's "drill_help" rows (only keys that acted):
        "sticky" [l, r] (the sticky belt's part in each hold: Grip.sticky), "lift" (N, the lift
        assist's push up on B: DrillsAll), "beat" (helped strike's thrust clock: [drive_l,
        drive_r, spot_l, spot_r], the spots world, before the thrust), "brace" (B's brace, DrillsAll._brace: [armed
        share, its push / its cap] and, while it pushes, the way it pushes B's centre of mass [x, y], world:
        back over the feet), "weak" (B weakened
        over its toes, _give_to_pull: the share of strength taken off its giving muscles, from 0.01;
        replays before 2026-12-16 have 1 while it was over a fifth of the way), and on every frame of a lift episode "carry" (shares of
        B's weight, strategies.SlotTracker._carry: [carried, all held up off their feet, assist
        included, smoothed; lift_share, my honest share; my own raw share this step; the
        assist's], for the viewer's weight gauges, weight_gauge.gd), and on a pull-slot episode's frames
        while a hand holds them "pull" ([hand_l, hand_r, dir, yank, pulls]: each hand null, or [my pull on
        them toward me, N (minus the grip's force on my hand along B -> me, as the yank and the pull assist
        measure it; negative: pushing), the pull assist's, N, the hold's anchor, world, and the hold's whole force on
        them, N, world xyz (minus the grip's force on my hand: the arrows' direction, from 2026-12-29)]; dir B -> me, world
        xy, unit; the tracker's yank, 0..1, and its count of fresh pulls (strategies.YANK_PULSE), for the
        viewer's pull arrows, drill_help.gd)."""
        row = {}
        st = [int(getattr(g, "sticky", 0)) for g in env.me.grips]
        if any(st):
            row["sticky"] = st
        lift = float(getattr(self, "_assist_now", 0.0))
        if lift > 0.0:
            row["lift"] = round(lift, 1)
        br = getattr(self, "_brace_now", None)
        if br is not None:
            # (the way it pushes B's centre of mass, back over the feet: n's horizontal turn, n = lean x up)
            row["brace"] = [round(float(br[0]), 3), round(float(br[1]), 3)] + (
                [round(float(br[2][1]), 3), round(float(-br[2][0]), 3)] if br[2] is not None else [])
        if self._beat is not None:
            drive, spots = self._beat
            row["beat"] = [int(drive[0]), int(drive[1]), spots[0].tolist(), spots[1].tolist()]
        if self._weak_share >= 0.01:
            row["weak"] = round(self._weak_share, 3)
        if self.slot == "pull":
            pull = self._pull_row(env)
            if pull is not None:
                row["pull"] = pull
        if self.ep_type == "lift":
            tr = self.tracker
            mg = max(float(getattr(tr, "_their_mass", 0.0)) * 9.81 - self._lighten_now, 1e-6)   # (the weight they have)
            row["carry"] = [round(float(tr.carried), 3), round(float(tr.lift_share), 3),
                            round(float(tr._lift_raw), 3), round(lift / mg, 3)]
            row.update(self._lift_marks(env, mg, lift))
        return row or None

    def _lift_marks(self, env, mg: float, assist: float) -> dict:
        """help_row's lift extras for the viewer's carry marks (godot_viewer/carry_marks.gd, weight_gauge.gd), as the
        carry rung writes them (sumo/load_share.py): "kg" [kg of B I bear honestly (lift_share x the weight they
        have), 0], "belly" [the share of their weight my trunk holds up], "legs" [kg they rest on my shins and feet,
        where (world xyz)] from 0.5 kg (lift counts that as carried: carry's `legs_ground` doesn't), "bal" (the pair's
        and my own extrapolated centre of mass, no soles' hull, the pair bearing what neither the clay nor
        the assist holds up of them, legs included) and, once B is down (lift's drop), "stay" [the stay-up window's
        share run, 1 if I went down in it]."""
        from ..load_share import bal_row, low_leg_geoms, trunk_geoms, up_force
        from ..strategies import ground_force
        A, B, tr = env.me, env.opp, self.tracker
        theirs = set(np.asarray(B.geoms).tolist())
        if getattr(self, "_mark_geoms", None) is None:
            self._mark_geoms = (trunk_geoms(env, A), low_leg_geoms(env, A))
        trunk, low = self._mark_geoms
        out = {"kg": [round(float(clip(tr.lift_share, 0.0, 1.0)) * mg / 9.81, 1), 0.0],
               "belly": [round(up_force(env, trunk, theirs) / mg, 3)]}
        legs, at = up_force(env, low, theirs, where=True)
        if at is not None and legs / 9.81 > 0.5:
            out["legs"] = [round(legs / 9.81, 1), *[round(float(v), 4) for v in at]]
        borne = float(clip(mg - ground_force(env, theirs) - assist, 0.0, mg))
        out["bal"] = bal_row(env, A, B, borne, soles=False)
        if self._drop_down_t is not None:
            out["stay"] = [round(min((env.t - self._drop_down_t) / max(self.lift_drop_s, 1e-9), 1.0), 3), int(self._stay_fell)]
        return out

    def _pull_row(self, env):
        """help_row's "pull" (see there), or None: no hand holds them."""
        d, A, B = env.data, env.me, env.opp
        u = d.xpos[A.b["pelvis"]][:2] - d.xpos[B.b["pelvis"]][:2]
        u = u / max(float(norm(u)), 1e-6)
        assist = getattr(self, "_pull_hand", (0.0, 0.0))
        hands = []
        for i, g in enumerate(A.grips[:2]):
            if not (g.active and g.body in B.body_ids):
                hands.append(None)
                continue
            p = d.xpos[g.body] + d.xmat[g.body].reshape(3, 3) @ g.local
            hands.append([round(-float(g.force[:2] @ u), 1), round(float(assist[i]), 1),
                          [round(float(x), 4) for x in p], [round(-float(x), 1) for x in g.force]])
        if all(h is None for h in hands):
            return None
        tr = self.tracker
        return [*hands, [round(float(u[0]), 4), round(float(u[1]), 4)],
                round(float(getattr(tr, "yank_now", 0.0)), 3), int(getattr(tr, "pulls", 0))]

    def help_meta(self, env):
        """The replay's "drill_help" besides its rows: helped (did any help act on the episode:
        the slot's help drawn on, `_helped`, a hold the sticky belt made or kept, or dodge's aim
        beside A), type (the episode type), b_head, b_pelvis, knees (B's head and shin bodies), b_weight
        (N), strength (the `strength` dial, B's muscles' share, only under 1: the viewer's flex
        gauge, flex_gauge.gd), and for dodge charge (world xy: B's start "from", its line "dir", A's start, the
        aim's offset beside A, m, signed, "kind": the runner's walk / run / lunge or "walker", the old
        walking B, and "speed": what B is asked to reach, m/s), and for a lift episode "carry" {kind "lift", b_kg: B's
        own mass, w: the share of it they weigh (`lift_b_weight`), stay_s: the stay-up window (lift's drop; 0: none)}
        for the carry marks beside its rows (_lift_marks; weight_gauge.gd keeps its lift gauges for "kind" "lift")."""
        m, B = env.model, env.opp
        rows = getattr(env, "help_log", [])
        acted = any(r is not None and ("sticky" in r or "lift" in r or "beat" in r) for r in rows)
        rec = self._charge_rec
        out = {"helped": bool(self._helped or self._letgo or acted or (rec is not None and rec[3] != 0.0)),
               "type": self.ep_type,
               "b_head": int(B.b["head"]),
               "b_pelvis": int(B.b["pelvis"]),
               "a_head": int(env.me.b["head"]),
               "knees": [int(m.body(B.p + f"shin_{s}").id) for s in "lr"],
               "b_weight": round(float(m.body_subtreemass[B.b["pelvis"]]) * 9.81, 1)}
        if float(self.strength) < 1.0:
            out["strength"] = round(float(self.strength), 3)
        if rec is not None:
            out["charge"] = {"from": rec[0].tolist(), "dir": rec[1].tolist(), "a_start": rec[2].tolist(),
                             "aim": round(float(rec[3]), 3), "kind": self._runner,
                             "speed": round(float(self._charge_top), 3)}
        if self.ep_type == "lift":
            out["carry"] = {"kind": "lift", "b_kg": round(float(m.body_subtreemass[B.b["pelvis"]]), 1),
                            "w": round(float(clip(getattr(self, "lift_b_weight", 1.0), 0.0, 1.0)), 3),
                            "stay_s": float(self.lift_drop_s)}
        return out

    def _b_coming(self, env) -> bool:
        """B's pelvis closing on mine at `pull_come` m/s or more (their own motion: what the
        policy can see of them too)."""
        d = env.data
        u = _toward(env, 0, d.xpos[env.opp.b["pelvis"]])
        return float(d.subtree_linvel[env.opp.b["pelvis"]][:2] @ -u) >= self.pull_come

    def _choose_pull_side(self, env):
        """Once an episode: `_pull_side`, +1 with B's pelvis to my left (I step right and
        pull them down on my left), at random within `pull_centre` m of straight ahead."""
        if self._pull_side == 0.0:
            y = float(env.heading_xy(0, env.data.xpos[env.opp.b["pelvis"]])[1])
            self._pull_side = float(np.sign(y)) if abs(y) > self.pull_centre else                 float(self._pull_rng.choice([-1.0, 1.0]))

    def _pull_strafing(self, env) -> bool:
        """The pull's strafe and turn go only while a hand of mine holds them (pulling on a
        touch dragged nothing and A wandered off) and they aren't leaning on me: their
        contact on my trunk, head and arms (kimarite.FinishTracker "pair", legs left out)
        under `pull_lean` x my weight (strafing under it tangled our legs and they bore me
        down). `pull_lean` <= 0 switches that off."""
        if not any(g.active for g in env.me.grips):
            return False
        if self.pull_lean > 0.0:
            from ..kimarite import ARM, HAND, HEAD, MAWASHI, TORSO
            fr = env.finish.frames[-1] if env.finish is not None and env.finish.frames else None
            if fr is not None:
                upper = [HEAD, TORSO, MAWASHI, ARM, HAND]
                load = float(np.asarray(fr["pair"])[np.ix_(upper, upper)].sum())
                if load > self.pull_lean * env.me.body.mass * 9.81:
                    return False
        return True

    def _off_edge(self, env, v):
        """A heading-frame walk hint with its part toward the bales taken out while my
        pelvis is within `pull_edge` m of them (backing away walked A out over the edge)."""
        d = env.data
        p = d.xpos[env.me.b["pelvis"]][:2]
        r = float(norm(p))
        if env.cfg.ring_radius - r > self.pull_edge or r < 1e-6:
            return v
        out = env.heading_xy(0, np.array([*(p * (1.0 + 1.0 / r)), d.xpos[env.me.b["pelvis"]][2]]))[:2]
        out = out / max(float(norm(out)), 1e-6)          # outward, in my heading frame
        return v - max(0.0, float(v @ out)) * out

    def _on_belt(self, env) -> bool:
        """A hand of mine holds their mawashi."""
        body = int(env.model.geom_bodyid[env.opp.mawashi_geom])
        return any(g.active and g.body == body for g in env.me.grips)

    def command_obs(self, env, i):
        c = super().command_obs(env, i)
        if i == 0:
            self._apply_cues(env, c)
        return c

    def beat_obs(self, env, i):
        if i == 0 and self.slot == "strike":
            return self.strike_beat(env)
        if i == 0 and self.ep_type in self.yank_types:
            return self.yank_beat(env)
        return np.zeros(BEAT_OBS)

    def strike_beat(self, env) -> np.ndarray:
        """strike's beat (env.BEAT_OBS), sin, cos of the thrust phase (`thrust_hz` on episode
        time): A's in every strike episode, helped or not (since 2026-11-23), so the helped
        thrusts (left hand in while sin > 0, right while sin < 0, hand_hold_prior) are a function
        of what the policy sees (docs/hand_holds.md rule 4)."""
        ph = 2.0 * np.pi * self.thrust_hz * env.t + np.pi * self.lead
        return np.array([np.sin(ph), np.cos(ph)])

    def _apply_cues(self, env, c, force: bool = False) -> bool:
        """The help's cues written into command `c` (in place): the walk hint (C_VEL) and, in
        pull's strafing pull, the facing (C_FACE: toward B's side, relative to facing B now,
        so it keeps turning with them). In helped episodes, or any with `force`. True if a
        cue was written."""
        v = self.hint_local(env, force=force)
        if v is not None:
            c[C_VEL] = v
        if ((self._helped or force) and self.slot == "pull" and self._pull_t0 is not None
                and self._pull_kind != "back" and self._pull_strafing(env)):
            g = env.heading_xy(0, env.data.xpos[env.opp.b["pelvis"]])[:2]
            dy = float(np.arctan2(g[1], g[0])) + self._pull_side * self.pull_turn
            c[C_FACE] = (np.cos(dy), np.sin(dy), 1.0)
            return True
        return v is not None

    def _pull_geoms(self, env) -> set:
        """B's geoms a pulling hand may hold: their chest and upper arms."""
        m, p = env.model, env.opp.p
        key = (id(m), p, env.opp.chest_geom)      # (name lookups cost ~0.1 ms: once per model)
        if getattr(self, "_pull_key", None) != key:
            self._pull_key = key
            self._pull_set = {env.opp.chest_geom} | {m.geom(p + "upper_arm_" + s).id for s in "lr"}
        return set(self._pull_set)

    # pull's help is its cues (since 2026-11-23): helped pull shows only the help's cues in the
    # inputs (`_apply_cues`: the walk hint, the pull's facing) and carries out the policy's own
    # actions, all of them (no arm override, grip limits or hips asked low). Probe 2026-11-22
    # (drills_simple 17:45, 128 seeds): the cues alone won 71, the full scripted help 80 (removed
    # 2026-11-24, in git before then), no help 12 (docs/experiments.md). What's imitated is then the
    # policy itself: `_cue_row` leaves a self-distillation row (the trainer's target: a frozen
    # copy of the policy on the cued observation, symmetric_ppo set_imitate's teacher) on
    # every step with a cue, helped (student: the free inputs) or unhelped (DAgger, at
    # `label_weight`; teacher: the cued inputs), all actions. Adopted 2026-11-23: one 2.5M
    # chunk took unassisted pull 12 -> 27 of 128 (p 0.001) with no more falls. It covers every
    # pull-slot type, so drills_advanced's pull_still too. Other slots' help is the arm help
    # (belt, strike, lift) or only a hint in the inputs (push, dodge)
    # (train.py loads the frozen self-distillation teacher for a rung whose stage, or any
    # rehearsed stage, has this)
    self_distills = True
    # pull's arms labelled too (since 2026-11-23): every pull step within reach (hand_hold_prior's
    # `hand_help_dist`), helped or not, has the help's arm actions as imitation targets, never
    # carried out, beside the cues' self-distillation (which never shows the arm move). Probe
    # 2026-11-23 (13:25 snapshot, gate dials, unhelped pull, seeds 9000-9095): the help's arms
    # carried out (perfect imitation, a probe oracle) won 66 of 96 against 25
    arm_label_types: tuple = ("pull",)

    def _cue_row(self, env):
        """This step's self-distillation row (pull's cues), or None (no cue now)."""
        from ..wrestler import N_ACTIONS
        free = super().command_obs(env, 0)          # what an unhelped episode shows
        cued = free.copy()
        if not self._apply_cues(env, cued, force=True) or np.allclose(cued, free):
            return None
        main = slice(0, C_CLOCK.start)              # the obs "cmd" block (the clock is a block of its own)
        if self._helped:
            ins, t_ins, w = {"cmd": (main, free[main])}, {}, 1.0
        else:
            ins, t_ins, w = {}, {"cmd": (main, cued[main])}, float(self.label_weight)
        return tag_src({"action": np.zeros(N_ACTIONS, np.float32), "mask": np.ones(N_ACTIONS, bool), "inputs": ins,
                        "teacher_inputs": t_ins, "self": True, "weight": w}, "cue")

    def shape_action(self, env, a):
        """The arm help (`_helped` episodes): the hand target and effort actions (and
        strike's grip) replaced by hand_hold_prior's, all the way (not Stage's
        hand_hold_level blend), the hands holding only their spot's collider (none for
        `no_grip_slots`). The replay's control icon
        (`steering`) also shows while a hint is on. The hip-height action is relative to
        the asked-for height (as crouch_walk's)."""
        env.me.height_base = self._a_h
        self.steering = 0.0
        self._beat = None
        label = self.ep_type in self.label_types and (not self._helped or self.ep_type in self.label_only_types)
        prior = self.hand_hold_prior(env, a) if (self._helped or label) else None
        self._weaken_b(env)
        if self.slot == "pull" and (self._helped or label):
            # the help's state ran (hand_hold_prior: the pull's timing, side) for the cues only
            env.me.grip_allow = None
            self._imitate = self._cue_row(env)
            lab = prior if self.ep_type in self.arm_label_types and prior is not None else None
            turn = self._turn_label(env)
            if turn is not None:
                lab = turn if lab is None else np.where(np.isnan(turn), lab, turn)
            yank = self._yank_prior(env, a)
            if yank is None:
                yank = self._wrist_prior(env, a)
            if yank is not None:
                lab = yank if lab is None else np.where(np.isnan(yank), lab, yank)
            if lab is not None:
                self._imitate = self._with_arm_label(env, a, lab, self._imitate, turn)
            if self._helped and yank is not None:
                row = self._imitate          # (the yank's dims are on it, from _with_arm_label)
                a = self.apply_help(env, a, yank, 1.0, full=True, src="arm")
                self._imitate = row
            if self._helped and self.hint_local(env) is not None:
                self.steering = 1.0
            if self.arm_label_carry and self.ep_type in self.arm_label_types and prior is not None:
                a = np.array(a, dtype=float)           # (the probe's oracle only: the arm label carried out)
                on = ~np.isnan(prior)
                a[on] = prior[on]
            if turn is not None and self.turn_label_carry:     # (the probe's oracle only)
                a = np.array(a, dtype=float)
                on = ~np.isnan(turn)
                a[on] = turn[on]
            return a
        out = a
        if label:                        # unhelped (or label-only): the help's arms as a label only
            src = "label"
            if prior is not None and self.ep_type in self.label_only_types:
                prior = self._belt_label_grip(env, prior)
                src = "belt"
            if prior is not None and self.ep_type in self.label_grip_only:
                from ..wrestler import A_GRIP
                grip = prior[A_GRIP].copy()
                prior = np.full_like(prior, np.nan)
                prior[A_GRIP] = grip
                src = "grip"
            self.label_help(env, a, prior, src)
            if self.belt_label_carry and src == "belt" and prior is not None:
                out = np.array(a, dtype=float)       # (the probe's oracle only: belt's label carried out)
                on = ~np.isnan(prior)
                out[on] = prior[on]
            prior = None
        if prior is None:
            env.me.grip_allow = None
        else:
            if self.slot in self.no_grip_slots:
                env.me.grip_allow = set()
            else:
                env.me.grip_allow = {self._spot_geom(env)}
            # all the way: a part-way blend leaves the hands short of them
            out = self.apply_help(env, a, prior, 1.0, full=True)
        out = self._let_go(env, out, label)
        out = self._belt_letgo(env, out)
        if self.hint_local(env) is not None:
            self.steering = 1.0
        return out

    def yank_beat(self, env) -> np.ndarray:
        """The yank's beat (env.BEAT_OBS), sin, cos of `yank_hz` on episode time (at half its rate: the mirror's beat)."""
        ph = np.pi * self.yank_hz * env.t + np.pi * self.lead
        return np.array([np.sin(ph), np.cos(ph)])

    def _yank_prior(self, env, a):
        """The yank now (`yank_types`; NaN but the holding hands' targets, effort and grip), or None:
        no hand holds them, or the beat is past its yank."""
        from ..wrestler import A_EFFORT, A_GRIP, A_TARGETS
        if self.ep_type not in self.yank_types:
            return None
        d, w, B = env.data, env.me, env.opp
        held = [g.active and g.body in B.body_ids for g in w.grips]
        if not any(held):
            return None
        on_beat = (self.yank_hz * env.t) % 1.0 < self.yank_duty
        if not on_beat and not (self.stance_hold and (self.stance_sink or self.stance_lean)):
            return None
        prior = np.full(len(a), np.nan)
        if self.stance_sink or self.stance_lean:
            self._stance(env, prior)
        if not on_beat:
            return prior
        u = -self._pull_dir(env)              # (the hands go the other way: toward me, or along their facing)
        u3 = np.array([u[0], u[1], 0.0])
        o, Rh, _ = w.heading(d)
        t0 = A_TARGETS.start
        for h in range(2):
            if not held[h]:
                continue
            y_in, y_down = (self.hiki_in, self.hiki_down) if self.hiki_in > 0.0 else (self.yank_in, self.yank_down)
            p = d.site_xpos[w.site["hand_" + "lr"[h]]] - y_in * u3 - np.array([0.0, 0.0, y_down])
            off = (p - o) @ Rh - w.t_center[h] - w.target_offset[h]
            off[1] *= w.mirror_y[h]
            prior[t0 + 3 * h:t0 + 3 * h + 3] = np.clip(np.where(off >= 0, off / w.t_pos[h], off / w.t_neg[h]), -1.0, 1.0)
            prior[A_EFFORT.start + h] = 1.0
            prior[A_GRIP.start + h] = 1.0
        return prior

    def _stance(self, env, prior):
        """The stance under the yank into `prior`: A_HEIGHT `stance_sink` under the asked height, the head target
        `stance_lean` back from the head (away from them)."""
        from ..wrestler import A_HEIGHT, A_TARGETS
        d, w = env.data, env.me
        if self.stance_sink:
            prior[A_HEIGHT] = float(clip(-self.stance_sink / HEIGHT_RANGE, -1.0, 1.0))
        if self.stance_lean:
            u = -self._pull_dir(env)
            p = d.site_xpos[w.site["head"]] - self.stance_lean * np.array([u[0], u[1], 0.0])
            o, Rh, _ = w.heading(d)
            off = (p - o) @ Rh - w.t_center[4] - w.target_offset[4]
            k = A_TARGETS.start + 12
            prior[k:k + 3] = np.clip(np.where(off >= 0, off / w.t_pos[4], off / w.t_neg[4]), -1.0, 1.0)

    def _wrist_prior(self, env, a):
        """The wrist reach now (`hiki_wrist`, yank_types; NaN but the hand targets, effort and grip), with
        my grips kept to their forearms, or None: off, or a hand already holds them (the yank's turn)."""
        from ..wrestler import A_EFFORT, A_GRIP, A_TARGETS
        if not self.hiki_wrist or self.ep_type not in self.yank_types:
            return None
        d, w, B, m = env.data, env.me, env.opp, env.model
        if any(g.active and g.body in B.body_ids for g in w.grips):
            return None
        fore = [m.geom(B.p + "forearm_" + s).id for s in "lr"]
        env.me.grip_allow = set(fore)
        spots = []
        for g in fore:
            a0, b0, _, _ = limb_shape.ends(m, d, g)
            ax = b0 - a0
            spots.append(b0 - self.wrist_back * ax / max(float(norm(ax)), 1e-9))
        if self.hiki_wrist == 2:
            self._choose_pull_side(env)
            yl = [float(env.heading_xy(0, s)[1]) for s in spots]
            s = spots[int(np.argmax(yl))] if self._pull_side > 0 else spots[int(np.argmin(yl))]
            spots = [s, s]
        else:                       # my left hand to the wrist on my left (their right), mine right to theirs left
            yl = [float(env.heading_xy(0, s)[1]) for s in spots]
            if yl[0] < yl[1]:
                spots = spots[::-1]
        o, Rh, _ = w.heading(d)
        prior = np.full(len(a), np.nan)
        prior[A_TARGETS.start:A_TARGETS.start + 6] = self._spot_actions(w, o, Rh, np.array(spots), a).ravel()
        e = a[A_EFFORT.start:A_EFFORT.start + 2]
        prior[A_EFFORT.start:A_EFFORT.start + 2] = np.maximum(e, 2.0 * self.hand_effort - 1.0)
        prior[A_GRIP] = 1.0
        return prior

    def _with_arm_label(self, env, a, prior, row, turn=None):
        """pull's arm label (`arm_label_types`) and turn label (`_turn_label`, `turn`: its
        dims) added to this step's imitation row: the help's arm dims (hand targets, effort,
        grip) and the turn's (`prior`'s non-NaN) as targets of their own, on a cue row as its
        "fixed" dims (the rest still the frozen teacher's), else a row of their own (helped:
        weight 1, from the unhelped inputs; unhelped: a DAgger label)."""
        dims = ~np.isnan(prior)
        if not dims.any():
            return row
        turns = np.zeros_like(dims) if turn is None else ~np.isnan(turn)
        arms = dims & ~turns
        if row is not None:
            row = dict(row)
            act = np.array(row["action"], dtype=np.float32, copy=True)
            act[dims] = clip(prior[dims], -1.0, 1.0)
            row["action"], row["fixed"] = act, dims
        else:
            row = self.imitation(env, prior, a)
            row["action"] = np.asarray(row["action"]).astype(np.float32)
            row["weight"] = 1.0 if self._helped else float(self.label_weight)
        if arms.any():
            row = tag_src(row, "arm", arms)
        if turns.any():
            row = tag_src(row, "turn", turns)
        return row

    def _turn_label(self, env) -> np.ndarray | None:
        """pull's turn label now (NaN but A_TWIST and A_GAIT's turn), or None: in
        `turn_label_types` episodes, while a hand of mine holds them, the pull on (pull:
        `_pull_t0`; `still_types`: from the hold), toward `_pull_side` (drawn here if the
        pull hasn't), until my hips have turned `pull_turn_max` rad that way since it began."""
        from ..wrestler import A_TWIST, N_ACTIONS
        if self.ep_type not in self.turn_label_types or not (self.pull_twist_label or self.pull_gait_turn_label):
            return None
        if not any(g.active for g in env.me.grips):
            return None
        if self._pull_t0 is None and self.ep_type not in self.still_types:
            return None
        if self._pull_side == 0.0:
            self._choose_pull_side(env)
        yaw = _yaw_of(env.me, env.data)
        if self._turn_yaw0 is None:
            self._turn_yaw0 = yaw
        if self._pull_side * _wrap(yaw - self._turn_yaw0) >= self.pull_turn_max:
            return None
        out = np.full(N_ACTIONS, np.nan)
        if self.pull_twist_label:
            out[A_TWIST] = self._pull_side * float(self.pull_twist_label)
        if self.pull_gait_turn_label:
            out[A_GAIT.start + 2] = self._pull_side * float(self.pull_gait_turn_label)
        return out

    def _belt_label_grip(self, env, prior):
        """A label-only type's grip label (belt): each hand closed within `label_grip_near` m of
        their mawashi (or holding it), open farther out, so the label doesn't teach a hand that
        closes on their belly or arms on its way to the belt."""
        from ..wrestler import A_GRIP
        w = env.me
        body = int(env.model.geom_bodyid[env.opp.mawashi_geom])
        prior = prior.copy()
        for h, g in enumerate(w.grips):
            near = g.body == body or w._hand_off(env.data, h, body, self.label_grip_near) <= self.label_grip_near
            prior[A_GRIP.start + h] = 1.0 if near else -1.0
        return prior

    def _let_go(self, env, out, label: bool):
        """dodge's help on the action: the let-go (once I've touched them
        strategies.DODGE_TOUCH_GRACE s in all, the hands open, A_GRIP, and hold nothing,
        grip_allow empty) and the strafe cue's row (`dodge_strafe`: `_cue_row`, the walk
        command dims pinned to the gait's command for the cue, Gait.command_for, and the
        let-go's open hands pinned too when it acts). Helped episodes carry the let-go out
        (and the walk command), `label_types` ones' unhelped steps
        only label them; the rest is the policy's."""
        from ..strategies import DODGE_TOUCH_GRACE
        from ..wrestler import A_GAIT, A_GRIP
        if self.slot != "dodge" or not (self._helped or label):
            return out
        prior = np.full_like(out, np.nan)
        if self.tracker.t_contact > DODGE_TOUCH_GRACE:
            prior[A_GRIP] = -1.0
        row, gait = None, None
        cue = self._dodge_strafe(env)
        if cue is not None:
            row = self._cue_row(env)
            gait = env.me.gait.command_for(np.asarray(cue, dtype=float), env.me.k)
        letgo = not np.isnan(prior).all()
        if row is None:                      # (no cue now: the let-go alone, as before)
            if not letgo:
                return out
            if not self._helped:
                self.label_help(env, out, prior, "letgo")
                return out
            env.me.grip_allow = set()
            return self.apply_help(env, out, prior, 1.0, full=True, src="letgo")
        pin = np.zeros(len(out), dtype=bool)
        act = np.array(row["action"], dtype=np.float32, copy=True)
        g = slice(A_GAIT.start, A_GAIT.start + 2)     # (forward, left: the turn is left to the policy)
        act[g] = clip(gait, -1.0, 1.0)
        pin[g] = True
        if letgo:
            act[A_GRIP] = -1.0
            pin[A_GRIP] = True
        if self._helped:
            prior[g] = act[g]
            if not np.isnan(prior).all():
                if letgo:
                    env.me.grip_allow = set()
                out = self.apply_help(env, out, prior, 1.0, full=True, src="strafe")
        row = dict(row, action=act, fixed=pin)
        gpin = np.zeros_like(pin)
        gpin[g] = True
        row = tag_src(row, "strafe", gpin)
        if letgo:
            row = tag_src(row, "letgo", pin & ~gpin)
        self._imitate = row          # (apply_help's own row replaced: this one's inputs are the free ones)
        return out

    # (tried until 2026-11-22: also imitating what the help steers through inputs, the walk command
    # while a leg hint steered it and the hips while asked low, `imitate_walk` / `imitate_hips`:
    # after 35M steps of drills_simple pull at the gate sat at 0-0.1, and unhelped pull fell in 23 of
    # 48 (10 before); an A/B of the walk alone closed on B slower and won no more. Removed
    # 2026-11-24, in git before then)
    def imitation(self, env, prior, out) -> dict:
        """Stage's (the arm help's dims), with "inputs" the command's C_VEL and the height
        input as an unhelped episode shows them."""
        imi = super().imitation(env, prior, out)
        target, mask = imi["action"], imi["mask"]
        free_cmd = super().command_obs(env, 0)[C_VEL]          # (Drills' own adds the hint)
        free_h = np.array([self._a_h_free - 1.0, 1.0]) if self._low else np.zeros(HEIGHT_OBS)
        row = {"action": target, "mask": mask,
               "inputs": {"cmd": (C_VEL, free_cmd), "height": (slice(0, HEIGHT_OBS), free_h)}}
        if self.slot == "strike" and self._strike_alts is not None:
            # every stroke's arm action, the trainer imitating whichever is nearest (see `strike_kinds`)
            from ..wrestler import A_TARGETS
            t0 = A_TARGETS.start
            row["alts"] = [np.clip(np.where(mask, np.nan_to_num(alt), target), -1.0, 1.0) for alt in self._strike_alts]
            row["alt_groups"] = [list(range(t0, t0 + 3)), list(range(t0 + 3, t0 + 6))]
            row["strokes"] = [[int(self._stroke_id[h]), int(self._strike_pick[h])] for h in (0, 1)]
            row["shown"] = bool(self._helped)
            if self.strike_imitate_step != 1.0:
                row["step"] = (list(range(t0, t0 + 6)), float(self.strike_imitate_step))
        return row

    def opponent_command(self, env, i):
        """dodge: B's fixed world velocity, in B's heading frame each step, and its
        gait clock (as goto_opponent drives its walking B)."""
        c = np.zeros(CMD_DIM)
        if self._pull_run:                       # pull's runner: Run's command, at my pelvis, facing me
            d = env.data
            yaw = _yaw_of(env.opp, d)
            g = d.xpos[env.me.b["pelvis"]][:2] - d.xpos[env.opp.b["pelvis"]][:2]
            g = g / max(float(norm(g)), 1e-6)
            v = g * self._charge_v
            cy, sy = np.cos(yaw), np.sin(yaw)
            dy = _wrap(float(np.arctan2(g[1], g[0])) - yaw)
            c[C_FACE] = (np.cos(dy), np.sin(dy), 1.0)
            c[C_VEL] = (cy * v[0] + sy * v[1], -sy * v[0] + cy * v[1])
            ph = 2 * np.pi * env.opp.gait.phase
            c[C_CLOCK] = (np.sin(ph), np.cos(ph))
            return c
        if self._b_stands():   # stand still, facing me
            g = env.data.xpos[env.me.b["pelvis"]][:2] - env.data.xpos[env.opp.b["pelvis"]][:2]
            dy = _wrap(float(np.arctan2(g[1], g[0])) - _yaw_of(env.opp, env.data))
            c[C_FACE] = (np.cos(dy), np.sin(dy), 1.0)
            return c
        if self._charging:
            yaw = _yaw_of(env.opp, env.data)
            cy, sy = np.cos(yaw), np.sin(yaw)
            v = self._charge_vel
            v = v / max(float(norm(v)), 1e-9) * self._charge_v      # Run's command: the asked speed
            dy = _wrap(float(np.arctan2(self._charge_vel[1], self._charge_vel[0])) - yaw)   # now, facing along the line
            c[C_FACE] = (np.cos(dy), np.sin(dy), 1.0)
            c[C_VEL] = (cy * v[0] + sy * v[1], -sy * v[0] + cy * v[1])     # world -> B's heading
            ph = 2 * np.pi * env.opp.gait.phase
            c[C_CLOCK] = (np.sin(ph), np.cos(ph))
        return c

    def height_obs(self, env, i):
        if i == 1 and self._charging:
            return np.zeros(HEIGHT_OBS)
        if i == 1 and self._b_stands():
            return np.array([0.0, 1.0])
        if i == 0 and (self._low or self._a_h < 1.0):
            return np.array([self._a_h - 1.0, 1.0])
        return super().height_obs(env, i)

    def _hip_ratio(self, env, w) -> float:
        """Pelvis height / its neutral standing height."""
        return float(env.data.xpos[w.b["pelvis"]][2]) / pelvis_height(w.k, w.mods)

    def _low_terms(self, env, info) -> float:
        """The low stance's shaping (before x style) and its descriptors: `low_hip`
        (pelvis / standing) and `low_under` (share of touching steps under them) in low
        episodes, `under` in the others (the same measure, for comparison)."""
        mine, theirs = self._hip_ratio(env, env.me), self._hip_ratio(env, env.opp)
        touching = bool(self.tracker.touching)
        under = touching and mine <= theirs - self.low_under_margin
        if touching:
            self._touch_steps += 1
            self._under_steps += under
        key = "low_under" if self._low else "under"
        if self._touch_steps:
            info[key] = self._under_steps / self._touch_steps
        if not self._low:
            return 0.0
        info["low_hip"] = mine
        over = max(0.0, mine - self._a_h)
        track = float(np.exp(-(over / self.low_band) ** 2))
        return self.low_pay * (self.low_track * track + (1.0 - self.low_track) * float(under))

    def reset(self, env, rng):
        from ..strategies import DODGE_TOUCH_MAX, SlotTracker
        self._maybe_load_opponent(rng)
        self._episodes += 1
        kind = self.draw_type(rng)
        self.ep_type = kind
        self.slot = None if kind == "own" else self.type_slots.get(kind, kind)
        d = env.data
        k = self.hand_hold_level()
        self._helped = bool(k > 0.0 and rng.random() < k)
        if getattr(self, "force_helped", None) is not None:   # (probe.py --helped: set before the
            self._helped = bool(self.force_helped)            # reset, so reset-time helps follow it)
        self._letgo = self._helped
        self._pull_t0, self._hold_t0, self._pull_side = None, None, 0.0
        self._pull_kind, self._turn_yaw0 = None, None
        self._weak_now, self._weak_share, self._beat, self._charge_rec = False, 0.0, None, None
        self._strike_pick, self._strike_drive, self._strike_alts = None, None, None
        self._rhythm_prev = None
        self._stroke_id, self._stroke_t0, self._stroke_hit, self._stroke_done, self._stroke_seen = None, None, None, [], 0
        if kind == "strike":
            self._strike_rng = np.random.default_rng(int(rng.integers(2 ** 32)))
        self._dodge_sign = 0.0
        self._pull_rng = rng
        if not self._helped and kind in self.label_types:     # (the label's script: not the episode's stream)
            if self._label_rng is None:
                self._label_rng = np.random.default_rng(0x1ABE1)
            self._pull_rng = self._label_rng
        shikiri = self._draw_shikiri(rng)
        far, near = (self.shikiri_dist, self.hh_shikiri_dist) if shikiri else (self.far_dist, self.hh_dist)
        sep = (1.0 - k) * rng.uniform(*far) + k * rng.uniform(*near)
        charge = self.slot == "dodge"
        if charge:                      # far apart at any hand-hold (which aims B beside A, below)
            sep = rng.uniform(*self.charge_dist)
        a = rng.uniform(-np.pi, np.pi)
        u = np.array([np.cos(a), np.sin(a)])
        shift = k * max(0.0, env.cfg.ring_radius - self.hh_edge - 0.5 * sep) * u
        if self.slot == "pull":         # no edge behind B
            shift = 0.0 * u
        if charge:                      # A's back toward its bales, `hh_dodge_edge` m inside at full hand-hold:
            # B, once past A, is out within a step or two, so a brief touch as it goes by is
            # close in time to its ring-out (a dodge, not a drive)
            shift = -k * max(0.0, env.cfg.ring_radius - self.hh_dodge_edge - 0.5 * sep) * u
        c = shift + rng.uniform(-0.2, 0.2, 2)
        self._start_pose(env, rng, c - 0.5 * sep * u, a, shikiri)
        b_yaw = a + np.pi + rng.uniform(-0.3, 0.3)
        env.opp.set_pose(d, xy=c + 0.5 * sep * u, yaw=b_yaw, noise=0.02, rng=rng)
        self._runner = None
        if charge:
            names = list(self.charge_kinds)
            p = np.array([self.charge_kinds[n] for n in names], dtype=float)
            self._runner = names[rng.choice(len(names), p=p / p.sum())]
            from ..body_tune import HUMAN
            env.set_tune(1, HUMAN)
            if self._runner == "lunge":      # B in its shikiri crouch (Run's lunge start)
                q, pitch = shikiri_for(env.opp)
                env.opp.set_pose(d, q, xy=c + 0.5 * sep * u, yaw=b_yaw, pitch=pitch, noise=0.02, rng=rng)
                mujoco.mj_forward(env.model, d)
                h = float(d.xpos[env.opp.b["pelvis"]][2]) / pelvis_height(env.opp.k, env.opp.mods)
                env.opp.gait.h_cmd = float(clamp(h, HEIGHT_MIN, HEIGHT_MAX))
        self._pull_run, self._give, self._back_paid = False, 0.0, 0.0
        self._move_paid = 0.0
        runner = self.slot == "pull" and self.pull_runner
        if runner and self.pull_runner_share < 1.0 and self.ep_type not in self.still_types:
            runner = bool(rng.random() < self.pull_runner_share)
        self.pull_leaner = self.slot == "pull" and not runner
        self._posture = None
        if self.slot == "pull" and self.pull_posture:      # (no draw when off: the gate's rng unchanged)
            if self._pull_posture in self.pull_postures:
                self._posture = self._pull_posture
            else:
                names = list(self.pull_postures)
                p = np.array([self.pull_postures[n] for n in names], dtype=float)
                self._posture = names[rng.choice(len(names), p=p / p.sum())]
        if runner:                                           # pull's B the runner
            self._load_runner()
            if self._runner_policy is not None:
                from ..body_tune import HUMAN
                env.set_tune(1, HUMAN)
                self._pull_run = True
                creep = self.pull_creep > 0.0 and self.ep_type in self.still_types
                self._pull_v_top = float(rng.uniform(0.5 * self.pull_creep, self.pull_creep) if creep
                                         else rng.uniform(*self.pull_walk))
                self._charge_v = 0.0
        self._b_weight = float(sum(env.model.body_mass[b] for b in env.opp.body_ids)) * 9.81
        m = env.opp.muscles
        if getattr(m, "_peak_tune", None) != env.opp.tune.name:   # (B's full muscles on this episode's tune)
            m._peak_full, m._peak_tune = m.peak.copy(), env.opp.tune.name
        # over 1 (probes only: the dial tops out at 1) B is stronger than its full muscles
        m.peak = m._peak_full * max(float(self.strength), 0.05)
        env.opp.grip_scale = 1.0        # (stand_give lowers it once touched)
        env.me.grip_scale = 1.0         # (A's holds at their full cap: the `grip` dial, never moved, went 2026-11-24)
        self.tracker = SlotTracker(env, self.slot or "own", yank=self.pull_yank, gamma=self.gamma,
                                   legs=kind in self.legs_types, free_lean=self._free_lean())
        self.tracker.touch_max = max(DODGE_TOUCH_MAX, float(self.dodge_touch))
        if self.slot == "pull":
            self.tracker.free_tau = float(self.pull_free_tau)
            self.tracker.pull_down = float(self.pull_down_w)
            self.tracker.snap_on = self.pull_snap_w > 0.0
            self.tracker.snap_min = float(self.pull_snap_min)
            self.tracker.twist_on = self.pull_twist_w > 0.0
            self.tracker.facing = True
        self._snap_paid, self._twist_paid = 0, 0.0
        self._statue_ep = False
        if self.slot == "strike" and float(self.strike_statue_share) > 0.0:     # (no draw at 0: the gate's rng unchanged)
            self._statue_ep = bool(rng.random() < float(self.strike_statue_share))
        if self.ep_type in self.snap_types and self.belt_snap > 0.0 and k > 0.0:   # the sticky belt
            g = int(env.opp.mawashi_geom)
            env.me.grip_snap = ({g}, int(env.model.geom_bodyid[g]), self.belt_snap * min(k, 1.0), True, True)
        self.cmd_world = {}
        self._prev = None
        self._hand_phi = Potential(self.gamma)
        self._tip_phi = Potential(self.gamma)     # pull: their free tip (pull_free_lean)
        self._head_avg = 0.0
        self._press, self.press_level = 0.0, 1.0
        self._hands_on_steps, self._steps = 0, 0
        self._low = bool(self.low_share > 0.0 and rng.random() < self.low_share)
        self._a_h = float(rng.uniform(*self.low_height)) if self._low else 1.0
        self._a_h_free = self._a_h
        env.me.height_base = self._a_h
        self._touch_steps, self._under_steps = 0, 0
        self._hand_run = 0.0
        self._stand_owed = 0.0
        share = float(clamp(self.advance_share, 0.0, 1.0))
        if kind in self.still_types or kind in self.standing_types:    # B standing
            share = 0.0
        elif self.slot == "pull":       # pull needs their forward weight: B always advancing
            share = 1.0
        self._advancing = bool(rng.random() < share) and not charge
        if self._advancing and self._adv_policy is None:
            from ..opponent import FrozenPolicy
            path = find_policy(self.advance_stage)
            self._adv_policy = FrozenPolicy(path) if path else None
        self._advancing = self._advancing and self._adv_policy is not None
        # pull_still: in `still_press` of episodes B presses back once touched (_b_presses)
        self._pressing_b = False
        press = self.still_press if kind in self.still_types else (getattr(self, "lift_press", 0.0) if kind == "lift" else 0.0)
        if kind == "push" and not self._advancing:
            press = self.push_press
        elif kind == "belt":
            press = self.belt_press
        if press > 0.0:
            self._pressing_b = bool(rng.random() < float(clamp(press, 0.0, 1.0)))
            if self._pressing_b and self._adv_policy is None:
                from ..opponent import FrozenPolicy
                path = find_policy(self.advance_stage)
                self._adv_policy = FrozenPolicy(path) if path else None
            self._pressing_b = self._pressing_b and self._adv_policy is not None
        self._charging = False
        env.opp.height_base = 1.0
        if charge:
            self._load_runner()
            self._charging = self._runner_policy is not None
            speed = rng.uniform(*self.charge_speed)
            if self._runner in ("run", "lunge"):
                top = Run.speed_top * env.opp.gait.top_speed(env.opp.k)
                speed = top if self._runner == "lunge" else rng.uniform(*self.run_speed) * top
            self._charge_top = speed
            self._charge_v = speed if self._runner == "lunge" else 0.0
            line = -u                                 # B's start toward A's, kept all episode
            aim_off = 0.0
            if k > 0.0 and self.hh_aim > 0.0:         # the hand-hold: aimed beside A (no draw at the gate)
                aim_off = k * self.hh_aim * (1.0 if rng.random() < 0.5 else -1.0)
                aim = (c - 0.5 * sep * u) + aim_off * np.array([-u[1], u[0]])
                line = aim - (c + 0.5 * sep * u)
                line = line / norm(line)
            self._charge_rec = (c + 0.5 * sep * u, line.copy(), c - 0.5 * sep * u, aim_off)
            self._charge_vel = line * speed
            self.tracker.line = line

    def _load_runner(self):
        """The runner dummy's frozen policy (the run rung's best), once; blind to A with `runner_blind`."""
        if self._runner_policy is None:
            from ..opponent import FrozenPolicy
            path = find_policy(self.runner_stage)
            self._runner_policy = FrozenPolicy(path) if path else None
        if self._runner_policy is not None:
            self._runner_policy.blind = bool(self.runner_blind)

    def opponent_action(self, env):
        """B: goto_opponent's policy in advancing episodes (its command all zero, as in
        its own no-goal episodes: it finds A from the opponent inputs), else
        stand_perturbed's; in dodge episodes the runner charging (opponent_command)."""
        if (self.stand_statue or (self.slot == "strike" and self._statue_ep)) and self._b_stands():
            from ..wrestler import A_GRIP
            a = env.opp.hold_action()
            a[A_GRIP] = -1.0
            return a
        if self._charging:
            if self._runner != "lunge":     # the asked speed rising at charge_accel
                self._charge_v = min(self._charge_top, self._charge_v + self.charge_accel * env.dt)
            return self.drive_b(env, self._runner_policy)
        if self._pull_run:                       # pull's runner: at me at pull_walk, or standing until it presses
            on = self._advancing or (self._pressing_b and self.tracker.t_contact > 0.0)
            top = self._pull_v_top if on else 0.0
            step = self.charge_accel * env.dt
            self._charge_v = float(clip(top, self._charge_v - step, self._charge_v + step))
            return self._posed(env, self.drive_b(env, self._runner_policy))
        if self.slot == "belt" and not (self._pressing_b and self.tracker.t_contact > 0.0) and (not self._advancing or (self.belt_adv_stop and self.tracker.t_contact > 0.0)):
            if self.belt_stand_stage:
                if self._sturdy_policy is None:
                    from ..opponent import FrozenPolicy
                    path = find_policy(self.belt_stand_stage)
                    self._sturdy_policy = FrozenPolicy(path) if path else False
                if self._sturdy_policy:
                    return self.drive_b(env, self._sturdy_policy)
            return super().opponent_action(env)
        if self._advancing or (self._pressing_b and self.tracker.t_contact > 0.0):
            return self._posed(env, self.drive_b(env, self._adv_policy))
        return self._posed(env, super().opponent_action(env))

    def _posed(self, env, a) -> np.ndarray:
        """B's action `a` with this episode's pull posture (`pull_postures`, POSTURE_DIMS) set over its own dims, the
        runner's or (pull's other half, `pull_runner_share`) goto_opponent's leaning dummy's; "lean" ramps in over the
        first `posture_ramp` s of touching. (Until 2026-12-30 only the runner's: the leaner drew a posture it never
        took.) `_posture` is None off pull and with the switch off."""
        dims = self.POSTURE_DIMS.get(self._posture)
        if not dims:
            return a
        w = 1.0
        if self._posture == "lean":
            w = float(clip(self.tracker.t_contact / max(self.posture_ramp, 1e-6), 0.0, 1.0))   # (s touched so far)
            if w <= 0.0:
                return a
        a = np.array(a, dtype=float)
        for i, v in dims.items():
            a[i] = (1.0 - w) * a[i] + w * v
        return a

    def _b_stands(self) -> bool:
        """B is one of the standing dummies this step (opponent_action's stand_perturbed or the belt's sturdy
        stand): not charging, not pull's runner, not advancing on me or pressing (goto_opponent's policy)."""
        if self._charging or self._pull_run:
            return False
        pressing = self._pressing_b and self.tracker.t_contact > 0.0
        if self.slot == "belt" and not pressing:
            return not self._advancing or (self.belt_adv_stop and self.tracker.t_contact > 0.0)
        return not (self._advancing or pressing)

    def _spot_geom(self, env) -> int:
        """B's geom the hands are sent to (`spot_parts`): their mawashi or chest."""
        return env.opp.mawashi_geom if self.spot_parts.get(self.slot) == "mawashi" else env.opp.chest_geom

    def _hand_spots(self, env) -> np.ndarray:
        """(2, 3) world: where each of A's hand centres (l, r) should go on B: their
        chest (push, own, ...) or mawashi (`spot_parts`). On the capsule's axis
        `hand_spread` m to A's left / right of B's midline (held within the capsule),
        then stepped back toward A by the capsule's radius and the hand's, less
        `hand_press`: a hand there just touches B's surface, not inside them. pull: raised
        `pull_up` x the capsule's radius (the front-top of their shoulders)."""
        d, m = env.data, env.model
        g = self._spot_geom(env)
        c = d.geom_xpos[g].copy()
        axis = d.geom_xmat[g].reshape(3, 3)[:, 2]            # capsule axis (B's left-right)
        half = float(m.geom_size[g][1])
        t = _toward(env, 0, c)
        u = np.array([t[0], t[1], 0.0])
        left = np.array([-t[1], t[0], 0.0])
        back = float(m.geom_size[g][0] + m.geom_size[env.me.hand_geoms[0]][0]) - self.hand_press
        out = []
        spread = self.lift_spread * half if self.slot == "lift" else self.hand_spread
        for s in (spread, -spread):
            along = float(clip(s * (left @ axis), -half, half))
            if self.slot == "pull":
                r = float(m.geom_size[g][0])
                out.append(c + along * axis - back * u + np.array([0.0, 0.0, self.pull_up * r]))
            else:
                out.append(c + along * axis - back * u)
        return np.array(out)

    def _belt_holds(self, env) -> np.ndarray:
        """(2,) bool: each of A's hands holding B's mawashi."""
        body = int(env.model.geom_bodyid[env.opp.mawashi_geom])
        return np.array([g.active and g.body == body for g in env.me.grips[:2]], dtype=bool)

    def _belt_letgo(self, env, out):
        """belt's let-go (`belt_letgo`): in helped belt episodes each hand holding them off the
        mawashi, farther than the sticky belt's radius from it, opens (A_GRIP, through apply_help)."""
        from ..wrestler import A_GRIP
        if not (self.belt_letgo and self._letgo and self.slot == "belt"):
            return out
        w = env.me
        body = int(env.model.geom_bodyid[env.opp.mawashi_geom])
        r = self.belt_snap * min(max(self.hand_hold_level(), 0.0), 1.0) if self.ep_type in self.snap_types else 0.0
        prior = np.full(len(out), np.nan)
        for h, g in enumerate(w.grips[:2]):
            if g.active and g.body != body and w._hand_off(env.data, h, body, r) > r:
                prior[A_GRIP.start + h] = -1.0
        if np.isnan(prior).all():
            return out
        return self.apply_help(env, out, prior, 1.0, full=True, src="letgo")

    def _pull_dir(self, env) -> np.ndarray:
        """(2,) world: the way pull pulls B: their facing, the forward axis of their heading frame."""
        return env.opp.heading(env.data)[1][:2, 0].copy()

    def _pulling_hands(self, env) -> np.ndarray:
        """(2,) 0..1: each hand's hands-on share under `pull_hands_pulling`: its grip's horizontal pull on them
        along their facing (as help_row's "pull") over K x my weight, clipped; 0 for a
        hand not holding them. With `pull_place`: every hand's force on them, hold and contact (pull_place)."""
        d, A, B = env.data, env.me, env.opp
        u = self._pull_dir(env)
        full = self.pull_hands_pulling * A.body.mass * 9.81
        if self.pull_place:
            from .. import pull_place as pp
            F, _ = pp.hand_forces(env)
            return clip(pp.pull_of(F, np.array([u[0], u[1], 0.0]), self.pull_down_w) / full, 0.0, 1.0)
        out = np.zeros(2)
        for i, g in enumerate(A.grips[:2]):
            if g.active and g.body in B.body_ids:
                f = -float(g.force[:2] @ u) + self.pull_down_w * float(g.force[2])
                out[i] = float(clip(f / full, 0.0, 1.0))
        return out

    def _hands_touching(self, env) -> np.ndarray:
        """(2,) bool: each of A's hands touching B (any contact) or gripping them."""
        d, me, op = env.data, env.me, env.opp
        on = np.zeros(2, dtype=bool)
        hg = me.hand_geoms
        n = d.ncon
        if n:       # (all contacts at once: a Python loop over d.contact cost ~0.1 ms)
            g1, g2 = d.contact.geom1[:n], d.contact.geom2[:n]
            in1, in2 = np.isin(g1, op.geoms), np.isin(g2, op.geoms)
            for h in (0, 1):
                on[h] = bool(np.any(((g1 == hg[h]) & in2) | ((g2 == hg[h]) & in1)))
        fr = env.finish.frames[-1] if env.finish is not None and env.finish.frames else None
        if fr is not None:
            for h, g in enumerate(fr["grips"][0][:2]):
                on[h] |= g[0] >= 0
        return on

    _off_dial = False                # this episode isn't played at its type's dials (DrillsAll's lift regrip)

    def _grip_reach(self, env) -> float | None:
        """A slot's own grip shaping this step (DrillsAll: lift's regrip), None: none."""
        return None

    def hand_hold_prior(self, env, a):
        """Within `hand_help_dist`: the hand target actions (A_TARGETS rows hand_l,
        hand_r) all the way to each hand's spot (_hand_spots), moved by the slot's play:
        push's press, strike's thrusts, pull's pull; the arms' effort; strike's grip open,
        pull's and the belt's closed. Everything else the policy's own. None (no arm help):
        `no_arm_help_types`, or farther than `hand_help_dist`."""
        from ..wrestler import A_GRIP, A_TARGETS
        d, w = env.data, env.me
        u = _toward(env, 0, d.xpos[env.opp.b["pelvis"]])
        self._update_balance(env, u)
        gap = float(norm(d.xpos[env.opp.b["pelvis"]][:2] - d.xpos[w.b["pelvis"]][:2]))
        if gap > self.hand_help_dist or self.ep_type in self.no_arm_help_types:
            return None
        o, Rh, _ = w.heading(d)
        prior = np.full_like(a, np.nan)
        t0 = A_TARGETS.start
        u3 = np.array([u[0], u[1], 0.0])
        spots = self._hand_spots(env) + self._update_press(env, u) * u3
        acts = {}                      # (strike: each stroke's hand target actions)
        if self.slot == "strike":      # each hand in turn, half a cycle in
            s = self.strike_beat(env)[0]          # the beat A sees (beat_obs)
            drive = np.array([s, -s]) > 0.0
            if self._helped:
                self._beat = (np.asarray(drive, dtype=bool).copy(), spots.copy())
            kinds = {}
            for kind in self._kinds():
                if kind == "swing":
                    kinds[kind] = self._swing_spots(env, drive, u3)
                else:
                    kinds[kind] = spots + np.where(drive, self.thrust_depth, -self.thrust_back)[:, None] * u3
            acts = {kind: self._spot_actions(w, o, Rh, sp, a) for kind, sp in kinds.items()}
            pick = self._strike_choose(env, drive, acts, a)
            spots = np.array([kinds[self._kinds()[pick[h]]][h] for h in (0, 1)])
            prior[A_GRIP] = -1.0         # open hands
            if self.strike_swivel is not None:
                from ..wrestler import A_SWIVEL
                prior[A_SWIVEL] = float(self.strike_swivel)
        pull = 0.0
        if self.slot == "pull":        # closed hands; once holding, the pull
            prior[A_GRIP] = 1.0
            # the pull starts from a hand on them (touching or holding) once they come on (B's
            # speed toward me at least `pull_come` m/s), or `pull_hold_wait` s after that first touch
            # (until 2026-11-19 from the first grip, waiting up to 1 s: A gave ground for 3 s
            # and walked itself out over the bales)
            if self._hold_t0 is None and (any(gr.active for gr in w.grips) or self._hands_touching(env).any()):
                self._hold_t0 = env.t
            coming = self._b_coming(env)
            if self._pull_t0 is None and self._hold_t0 is not None and (
                    coming or env.t - self._hold_t0 >= self.pull_hold_wait):
                self._pull_t0 = env.t
                self._pull_kind = "strafe" if coming else "back"
                self._choose_pull_side(env)
            if self._pull_t0 is not None:
                pull = float(clip((env.t - self._pull_t0) / self.pull_time, 0.0, 1.0))
                left3 = np.array([-u[1], u[0], 0.0])
                if self._pull_kind == "back":
                    spots = spots + pull * (np.array([0.0, 0.0, -self.still_pull_down]) - self.still_pull_in * u3)
                else:
                    spots = spots + pull * (np.array([0.0, 0.0, -self.pull_down])
                                            + self._pull_side * self.pull_across * left3)
        if self.spot_parts.get(self.slot) == "mawashi":
            prior[A_GRIP] = 1.0          # closed: grip_allow keeps it to the belt
        prior[t0:t0 + 6] = self._spot_actions(w, o, Rh, spots, a).ravel()
        # the arms' effort (A_EFFORT hand_l, hand_r; effort = (a + 1) / 2): at least
        # `hand_effort`, so the arms hold the spots up against gravity, and toward full by
        # the press's share of its top x the balance share (a deep target on a slack arm
        # barely pushes)
        from ..wrestler import A_EFFORT
        k = min(self._press / self.press_max, 1.0) * self.press_level
        if self.slot in ("strike", "belt"):   # strikes and holds: full
            k = self.press_level
        if self.slot == "pull":          # reaching: hand_effort; pulling: full
            k = pull
        goal = 2.0 * (self.hand_effort + (1.0 - self.hand_effort) * k) - 1.0
        e = a[A_EFFORT.start:A_EFFORT.start + 2]
        prior[A_EFFORT.start:A_EFFORT.start + 2] = np.maximum(e, goal)
        self._strike_alts = None
        if self.slot == "strike" and len(acts) > 1:
            self._strike_alts = []
            kinds = self._kinds()
            for kind in kinds:
                alt = prior.copy()
                arms = acts[kind].copy()
                for h in (0, 1):          # a hand whose stroke the gap picked: that stroke in every alt
                    if self._strike_forced is not None and self._strike_forced[h]:
                        arms[h] = acts[kinds[pick[h]]][h]
                alt[t0:t0 + 6] = arms.ravel()
                self._strike_alts.append(alt)
        return prior

    def _kinds(self) -> tuple:
        """strike's strokes on offer (`strike_kinds`; "a+b" from a lab grid), the jab alone without `strike_swing`."""
        k = self.strike_kinds
        k = tuple(k.split("+")) if isinstance(k, str) else tuple(k)
        return k if self.strike_swing else ("jab",)

    @staticmethod
    def _spot_actions(w, o, Rh, spots, a) -> np.ndarray:
        """(2, 3): the hand target actions (A_TARGETS rows hand_l, hand_r) that put each hand at its spot
        (world), clipped to +-1."""
        from ..wrestler import A_TARGETS
        t0 = A_TARGETS.start
        out = np.empty((2, 3))
        for h, p in enumerate(spots):
            off = (p - o) @ Rh - w.t_center[h] - w.target_offset[h]
            off[1] *= w.mirror_y[h]
            spot = np.clip(np.where(off >= 0, off / w.t_pos[h], off / w.t_neg[h]), -1.0, 1.0)
            own = a[t0 + 3 * h:t0 + 3 * h + 3]
            out[h] = own + (spot - own)   # (all the way; the form kept from a share's blend)
        return out

    def _strike_choose(self, env, drive, acts: dict, a) -> list:
        """strike's stroke per hand (index in `_kinds()`): kept through a stroke, picked again as each wind-up
        starts (and at the first step), a new stroke id each time (the last one's outcome noted, a miss if it
        never landed): helped, at random; a label, the stroke whose arm action now is nearest the policy's own
        (`a`); with `strike_pick_gap`, by the pelvises' gap outside its band (`_strike_forced`)."""
        from ..wrestler import A_TARGETS
        kinds = self._kinds()
        prev = self._strike_drive
        if self._strike_pick is None:
            self._strike_pick, self._stroke_id, self._stroke_t0 = [0, 0], [None, None], [0.0, 0.0]
            self._stroke_hit = [False, False]
            self._strike_forced = [False, False]
        for h in (0, 1):
            if prev is None or (prev[h] and not drive[h]):
                if self._stroke_id[h] is not None and not self._stroke_hit[h]:
                    self._stroke_done.append([self._stroke_id[h], False])
                self._stroke_hit[h] = False
                self._stroke_seq += 1
                self._stroke_id[h], self._stroke_t0[h] = self._stroke_seq, float(env.t)
                if len(kinds) > 1:
                    if self._helped and self._strike_rng is not None:
                        j = int(self._strike_rng.integers(len(kinds)))
                    else:
                        own = np.asarray(a[A_TARGETS.start + 3 * h:A_TARGETS.start + 3 * h + 3], dtype=float)
                        j = int(np.argmin([float(np.sum(np.abs(acts[k][h] - own))) for k in kinds]))
                    forced = self._gap_pick(env, kinds)
                    self._strike_forced[h] = forced is not None
                    self._strike_pick[h] = j if forced is None else forced
        self._strike_drive = np.asarray(drive, dtype=bool).copy()
        return self._strike_pick

    def _gap_pick(self, env, kinds) -> int | None:
        """`strike_pick_gap`: the stroke (index in `kinds`) the pelvises' gap calls for, None inside the band (or off)."""
        if self.strike_pick_gap is None or "swing" not in kinds or "jab" not in kinds:
            return None
        gap, band = self.strike_pick_gap
        d = env.data
        g = float(np.linalg.norm((d.xpos[env.me.b["pelvis"]] - d.xpos[env.opp.b["pelvis"]])[:2]))
        if g < gap - band:
            return kinds.index("swing")
        if g > gap + band:
            return kinds.index("jab")
        return None

    def _strokes_note(self, env):
        """strike: a stroke that landed a counted blow (strategies.strike_counts, by that hand since its wind-up
        started) is done, landed; the outcomes so far go out on this step's imitation row ("stroke_done")."""
        from ..strategies import strike_counts
        if not env.strikes or self._stroke_id is None:
            return
        ev = env.strikes[0].events
        for e in ev[self._stroke_seen:]:
            h = "lr".index(e["hand"])
            sid = self._stroke_id[h]
            if sid is None:
                continue
            if not self._stroke_hit[h] and e["t0"] >= self._stroke_t0[h] - 1e-6 and strike_counts(e):
                self._stroke_done.append([sid, True])
                self._stroke_hit[h] = True       # (done; its rows keep its id, the next wind-up opens the next)
        self._stroke_seen = len(ev)
        if self._stroke_done and self._imitate is not None:
            self._imitate["stroke_done"] = self._stroke_done
            self._stroke_done = []

    def _swing_spots(self, env, drive, u3) -> np.ndarray:
        """strike's swing (`strike_swing`): (2, 3) world, each hand's spot: wound up out to its own side, or
        (driving) through the side of their head, or of their chest when the head is out of reach."""
        d, m, w, B = env.data, env.model, env.me, env.opp
        left3 = np.array([-u3[1], u3[0], 0.0])
        up = np.array([0.0, 0.0, 1.0])
        rh = float(m.geom_size[w.hand_geoms[0]][0])
        out = []
        for h, (n, side) in enumerate((("upper_arm_l", 1.0), ("upper_arm_r", -1.0))):
            sh = d.xpos[m.body(w.p + n).id]
            if not drive[h]:
                out.append(sh + side * self.swing_out * left3 + self.swing_fwd * u3 + self.swing_up * up)
                continue
            tgt = None
            for part in ("head", "chest"):
                g = m.geom(B.p + part).id
                r = float(m.geom_size[g][0])
                p = d.geom_xpos[g] - (r + rh) * u3 + side * self.swing_side * r * left3
                if part == "chest" or float(norm(p - sh)) <= self.swing_head_reach * float(w.arm_reach[h]):
                    tgt = p
                    break
            across = 0.8 * u3 - 0.6 * side * left3          # the sweep: in, and across toward their middle
            out.append(tgt + self.swing_depth * across)
        return np.array(out)

    def _update_balance(self, env, u):
        """`press_level`: 1 while my capture point is over my feet, easing to 0 as it
        goes `press_back` behind them (away from B: my own push sending me back)."""
        d, w = env.data, env.me
        com = d.subtree_com[w.b["pelvis"]]
        cp = com[:2] + d.subtree_linvel[w.b["pelvis"]][:2] / np.sqrt(9.81 / max(float(com[2]), 0.3))
        mid = 0.5 * (d.site_xpos[w.site["foot_l"]] + d.site_xpos[w.site["foot_r"]])[:2]
        back = -float((cp - mid) @ u)                          # > 0: behind my feet, away from B
        lo, hi = self.press_back
        self.press_level = float(clip((hi - back) / max(hi - lo, 1e-6), 0.0, 1.0))

    def _update_press(self, env, u) -> float:
        """Step the arm help's press (m into B; see `push_goal`) and return it. 0 outside
        `press_slots`; eases back to 0 while no hand is on them."""
        if self.slot not in self.press_slots:
            self._press = 0.0
            return 0.0
        w, dt = env.me, env.dt
        if not self._hands_touching(env).any():
            self._press = max(0.0, self._press - self.press_rate * dt)
            return self._press
        fr = env.finish.frames[-1] if env.finish is not None and env.finish.frames else None
        push = 0.0 if fr is None else float(fr["push"][0].sum()) / (w.body.mass * 9.81)
        goal = self.push_goal * self.press_level
        err = float(clip((goal - push) / self.push_goal, -1.0, 1.0))
        self._press = float(clip(self._press + self.press_rate * dt * err, 0.0, self.press_max))
        return self._press

    def _full_pay(self) -> float:
        """The most one step pays (every term at its top: alive, progress, hands on, face, style)."""
        low = self.low_pay if self._low else 0.0
        return 0.1 + 0.4 + self._hands_pay() + 0.1 + float(clamp(self.style, 0.0, 2.0)) * (self.shape_max + low)

    def _stay_pay(self) -> float:
        """A step standing on them, both hands on, facing: alive, hands on, face."""
        return 0.1 + self._hands_pay() + 0.1

    def _hands_pay(self) -> float:
        """Both hands on them, a step (none in dodge: evaluate pays no hands-on there)."""
        return 0.0 if self.slot in self.no_hands_pay_slots or self.slot in self.hold_unpaid_slots else 2 * self.hand_on

    def _rest(self, env, per_step: float) -> float:
        """`per_step` for the rest of the episode, discounted."""
        n = max(0, int(round(min(self.max_time - env.t, 1e6) / env.dt)))   # (showcase: max_time inf)
        return per_step * (1.0 - self.gamma ** n) / (1.0 - self.gamma)

    def _progress_score(self, env) -> float:
        d, B = env.data, env.opp
        if self.slot == "pull":       # tipping toward me (their chest's forward axis going down)
            return -float(d.xmat[B.b["chest"]].reshape(3, 3)[2, 0])
        if self.slot == "dodge":      # once they got to me: them carrying on along their line
            if not self.tracker.reached or self.tracker.line is None:
                return None
            return float(d.xpos[B.b["pelvis"]][:2] @ self.tracker.line) / env.cfg.ring_radius
        return float(np.hypot(*d.xpos[B.b["pelvis"]][:2])) / env.cfg.ring_radius

    def _stalled(self, env) -> bool:
        """No touch for `stall_after` s (blows: no blow); belt: no hold for `belt_stall_after` s; pull_stall_types: no pull for `pull_stall_after` s."""
        last = self.tracker.t_last_blow if self.slot in self.blow_stall_slots else self.tracker.t_last_touch
        stalled = env.t - (0.0 if last is None else last) > self.stall_after
        first = self.tracker.t_first_touch
        if self.ep_type in self.pull_stall_types and self.pull_stall_after > 0.0 and first is not None:
            pulled = self.tracker.t_last_pull
            stalled = stalled or env.t - max(first, -1.0 if pulled is None else pulled) > self.pull_stall_after
        if self.slot == "belt" and self.belt_stall_after > 0.0 and first is not None:
            held = self.tracker.t_last_belt
            since = max(first, -1.0 if held is None else held)
            stalled = stalled or env.t - since > self.belt_stall_after
        return stalled

    def caps_free(self, env):
        return self.strike_caps_free if self.slot == "strike" and self.strike_caps_free else None

    def _rhythm(self, env) -> float:
        """strike's rhythm pay this step (`rhythm_w`, `rhythm_v`): the hands moving in and out with the beat."""
        d, w = env.data, env.me
        now = np.array([d.site_xpos[w.site[h]] for h in ("hand_l", "hand_r")])
        prev, self._rhythm_prev = self._rhythm_prev, now
        if prev is None or self._helped or self.rhythm_w <= 0.0:
            return 0.0
        gap = float(norm(d.xpos[env.opp.b["pelvis"]][:2] - d.xpos[w.b["pelvis"]][:2]))
        if gap > self.hand_help_dist:
            return 0.0
        u = _toward(env, 0, d.xpos[env.opp.b["pelvis"]])
        s = self.strike_beat(env)[0]
        sign = np.where(np.array([s, -s]) > 0.0, 1.0, -1.0)
        v = (now - prev)[:, :2] @ u / env.dt
        return self.rhythm_w * float(np.mean(clip(sign * v / self.rhythm_v, -1.0, 1.0)))

    def _lifted(self) -> bool:
        """Has this episode's goal been met short of B down or out (DrillsAll's lift)?"""
        return False

    def _fits(self, kim, feats) -> bool:
        """Does this finish win the episode (the slot tracker's rule; DrillsAll's lift its own)?"""
        return self.tracker.fits(kim, feats)

    def evaluate(self, env):
        from .. import kimarite
        from ..strategies import self_inflicted
        self.terms = {}
        if self.slot == "strike":
            self._strokes_note(env)
        d = env.data
        me_lost = env.fell(0, self.allowed_floor(env)) or env.events["out_of_ring"][0] or env.fouled(0)
        b_lost = env.fell(1) or env.events["out_of_ring"][1]
        info = {"slot": self.ep_type, "advancing": float(self._advancing)}
        if self._off_dial:
            info["off_dial"] = True      # (not at its type's dials: the difficulty adapter leaves it out, difficulty.no_result)
        if self.slot == "pull":
            info["pull_leaner"] = bool(getattr(self, "pull_leaner", False))
            if self._posture is not None:
                info["pull_posture"] = self._posture
        stalled = False
        if self.stall_after > 0.0 and self.slot not in self.stall_exempt and not (me_lost or b_lost):
            stalled = self._stalled(env)
            me_lost = stalled
        self._now = env.t
        self._shikiri_info(info)
        lifted = not me_lost and self._lifted()
        drop_win = False
        if self.ep_type == "lift":
            # (lift's drop): a lift finish opens the stay-up window; the episode ends at its close (a win) or
            # when A goes down in it (a loss)
            lifted = False
            if self._drop_down_t is None and b_lost and not me_lost:
                kim0, feats0 = kimarite.classify(env, 0)
                if self._fits(kim0, feats0):
                    self._drop_down_t, self._drop_kim = env.t, (kim0, feats0)
            if self._drop_down_t is not None:
                info["drop_t"] = round(env.t - self._drop_down_t, 3)
                if not me_lost and self.lift_drop_s > 0.0 and not self._drop_up(env):
                    me_lost = True
                    info["drop_fell"] = True
                self._stay_fell = me_lost          # (down in the window either way: help_row's "stay")
                if not me_lost:
                    if env.t - self._drop_down_t < self.lift_drop_s:
                        b_lost = False             # (the window runs on)
                    else:
                        drop_win = True
        if me_lost or b_lost or lifted or drop_win:
            info.update(self.tracker.descriptors(env.t))
            info["hands_on"] = self._hands_on_steps / max(self._steps, 1)
            if getattr(self, "_lift_legs", False):
                info["lift_catches"] = int(self._catches)     # (the statue's legs on: B caught themselves, `_watch_catch`)
            if self.ep_type == "lift" and self.reach_now is not None:
                info["reach_miss"] = round(float(self.reach_now), 3)
            if me_lost:
                # and the rest of the episode's stay pay, as a win collects the rest at
                # full pay (until 2026-11-19 win_bonus alone: under a second of the shaping
                # A earned while alive, so falling episodes paid as well as standing ones)
                r = -(self.win_bonus + self._rest(env, self._stay_pay()))
                info.update(win=False, loss=True, foul=bool(env.fouled(0)), stall=stalled)
            else:
                if drop_win:
                    (kim, feats), win = self._drop_kim, True
                    info["dropped"] = True
                else:
                    kim, feats = kimarite.classify(env, 0) if b_lost else (None, {})
                    win = self._fits(kim, feats)
                if lifted:
                    info["lifted"] = True
                off = 1.0 if self.ep_type in self.off_slot_kept else float(self.off_slot_rest)
                # dodge: B finished itself before it got to me (a hiwaza, strategies' docstring: an untouched,
                # SELF_INFLICTED finish before `reached`) is neither prize nor loss (since 2026-12-10): with
                # off_slot_rest 0 it forfeited dodge's standing pay, and B's walk falls on its own once A is
                # out of its way (12/48 helped episodes, the strafe probe above)
                hiwaza = (self.slot == "dodge" and not win and not self.tracker.reached
                          and self_inflicted(kim, feats))
                if hiwaza:
                    off = 1.0
                    info["hiwaza"] = True
                # a win: win_bonus plus full pay with no end (since 2026-12-08; until then only to max_time).
                # A time-up is truncated and bootstrapped with the critic's value, which for a stall
                # (holding them part-lifted, standing on them) is its pay with no end, so a win paying
                # only to max_time was worth less than stalling in the last seconds (gamma 0.99, full pay
                # ~1.3: from ~5 s before time-up). Now from any state a win beats every continuation
                # without one by at least win_bonus, as long as no step pays over `_full_pay`
                # (scripts/lift_farm_check.py checks both on episodes)
                r = (self.win_bonus + self._full_pay() / (1.0 - self.gamma)) if win else off * self._rest(env, self._stay_pay())
                if not win and self.slot in self.stand_back_slots:
                    r -= self._stand_owed
                if not win and self.slot == "lift":
                    r -= self._rest(env, self.lift_off_cost)
                info.update(win=bool(win), loss=False, kimarite=kim)
            self.terms = {"outcome": r}
            return r, True, info
        bal, binfo = balance_reward(env, height_frac=0.7)
        shape = self.tracker.step(env, bal)
        if self.slot in self.hold_unpaid_slots:
            shape -= self.tracker.belt_pay
        score = None if self.slot in self.no_progress_slots else self._progress_score(env)
        prog = 0.0 if self._prev is None or score is None else float(clip((score - self._prev) / env.dt, -1, 1))
        if self.slot == "lift":
            fl = float(self.tracker.lift_floor)
            prog *= float(clip((self.tracker.lift_share - fl) / (1.0 - fl), 0.0, 1.0))
        if self.slot == "pull" and self.pull_free_lean > 0.0:
            # pull's tipping as a potential (since 2026-12-07, with the dummy that resists a push): the
            # rate paid 0.4 x d(tip)/dt a step, i.e. 20 x the tip's change, never closed at the end, and
            # A-lost episodes earned more of it than wins (6.3 vs 4.2 a pull episode: B leaning onto me
            # and driving me over, ending tipped). Now Phi = 20 x their tip x the tracker's free share
            # (none of it while I hold them up, none before first touch), closed at the end. (Scaling
            # only the rate's gains by the free share taxed the jitter: -11 a pull episode.)
            free = float(getattr(self.tracker, "free_now", 0.0)) if self.tracker.t_contact > 0.0 else 0.0
            prog = self._tip_phi.step(env, PULL_TIP_PHI * max(score, 0.0) * free) / 0.4
        self._prev = score
        # hands on them (until 2026-11-19: 0.2 x exp(-|hands' midpoint - their middle| / 0.5),
        # most of it earned by a chest charge with the hands 30 cm off)
        hp = np.array([d.site_xpos[env.me.site[h]] for h in ("hand_l", "hand_r")])
        if self.slot == "pull" and self.pull_place:     # (the nearest of the placements' menu)
            from .. import pull_place as pp
            dist = np.linalg.norm(hp[:, None, :] - pp.menu_spots(env)[None], axis=2).min(axis=1)
        else:
            dist = np.linalg.norm(self._hand_spots(env) - hp, axis=1)
        phi = self.hand_phi * float(np.sum(np.exp(-dist / self.hand_scale)))
        hand_pay = self.slot not in self.no_hands_pay_slots and self.slot not in self.hold_unpaid_slots
        reach = self._hand_phi.step(env, phi if self.slot != "dodge" else 0.0)   # (strike keeps the reach)
        on = self._hands_touching(env)
        paid_on = (self._belt_holds(env) if (self.slot == "belt" and self.belt_hands_only)
                   or (self.slot == "lift" and getattr(self, "lift_hands_belt", False)) else on)
        if self.slot == "pull" and self.pull_hands_pulling > 0.0:
            paid_on = self._pulling_hands(env)
        hands = self.hand_on * float(paid_on.sum()) * hand_pay
        self._hand_run = self._hand_run + env.dt if on.any() else 0.0
        if self.slot in self.long_touch_slots and self._hand_run > self.long_touch_grace:
            hands -= self.long_touch_w
        self._steps += 1
        self._hands_on_steps += bool(on.any())
        info["hands_on"] = self._hands_on_steps / self._steps
        face, _ = _face_and_gaze(env)
        style = float(clamp(self.style, 0.0, 2.0)) * shape
        if self.slot == "strike" and self.strike_pay_full > 0.0:     # (strike's shape is its blows' pay alone)
            style = self.strike_pay_full * shape
        low = float(clamp(self.style, 0.0, 2.0)) * self._low_terms(env, info)
        # (0.2 x bal until 2026-11-19: see OpponentStage.evaluate; bal still gates
        # strike's pay in the slot tracker, so flailing blows don't pay)
        # standing pay (alive, face, the low stance) only from first touch (dodge: always)
        stand = 1.0 if (self.slot == "dodge" or self.tracker.t_contact > 0.0) else 0.0
        if self.slot in self.hold_unpaid_slots:
            stand = 0.0
        if self._drop_down_t is not None:
            stand = 1.0                            # (the drop's stay-up window: staying up is paid)
        low *= stand
        back = 0.0
        if self.slot == "pull" and self.pull_back_w > 0.0 and on.any() and self._back_paid < self.pull_back_cap:
            free = float(getattr(self.tracker, "free_now", 1.0)) if self.pull_free_lean > 0.0 else 1.0
            m = min(float(self.tracker.back_step) * free, self.pull_back_cap - self._back_paid)
            self._back_paid += m
            back = self.pull_back_w * m
        move = 0.0
        if self.slot == "pull" and self.pull_move_w > 0.0 and self._move_paid < self.pull_move_cap:
            free = float(getattr(self.tracker, "free_now", 1.0)) if self.pull_free_lean > 0.0 else 1.0
            m = min(float(self.tracker.move_step) * free, self.pull_move_cap - self._move_paid)
            self._move_paid += m
            move = self.pull_move_w * m
        snap = twist = 0.0
        if self.slot == "pull" and (self.pull_snap_w > 0.0 or self.pull_twist_w > 0.0):
            free = float(getattr(self.tracker, "free_now", 1.0)) if self.pull_free_lean > 0.0 else 1.0
            if self.tracker.snap_step > 0.0:
                snap = self.pull_snap_w * self.tracker.snap_step * self.pull_snap_decay ** self._snap_paid * free
                self._snap_paid += 1
            m = min(self.pull_twist_w * self.tracker.twist_step * free, self.pull_twist_cap - self._twist_paid)
            self._twist_paid += m
            twist = m
        self._stand_owed = self._stand_owed / self.gamma + stand * (0.1 + 0.1 * face) + low
        rhythm = self._rhythm(env) if self.slot == "strike" else 0.0
        r = stand * (0.1 + 0.1 * face) + 0.4 * prog + reach + hands + style + low + back + rhythm + move + snap + twist
        self.terms = {"style": style, "progress": 0.4 * prog, "hand_reach": reach, "hands_on": hands}
        grip_r = self._grip_reach(env)
        if grip_r is not None:
            r += grip_r
            self.terms["grip_spot"] = grip_r
        if self.slot == "strike":
            self.terms["rhythm"] = rhythm
        if self.slot == "pull":
            self.terms["back"] = back
            if self.pull_move_w > 0.0:
                self.terms["move"] = move
            if self.pull_snap_w > 0.0:
                self.terms["snap"] = snap
            if self.pull_twist_w > 0.0:
                self.terms["twist"] = twist
        if self._low:
            self.terms["low"] = low
        self._task_term(r)
        info.update(binfo)
        if env.t >= self.max_time - 1e-6:
            info.update(win=False, loss=False, **self.tracker.descriptors(env.t))
            if getattr(self, "_lift_legs", False):
                info["lift_catches"] = int(self._catches)
        return r + self.posture_terms(env), False, info


class DrillsAll(Drills):
    """drills_simple's slots plus belt (a belt grip, then out) and strike (open-hand
    blows that drain them) and dodge (B charges in a straight line: step aside and let
    it run itself out; see Drills) and lift (lift them by the belt: paid on the share
    of their weight carried, strategies.SlotTracker._carry). pull also pulls down a
    standing B: episode type "pull_still" (`type_slots`; strategy code pull, B never
    advancing, its own difficulty), "pull" keeping B walking in; the pull shaping adds the
    yank (`pull_yank`: my grips pulling them toward me, strategies.SlotTracker._yank),
    paid before they move.
    And the low stance (Drills.low_share) asked for in a share of episodes, any slot."""
    name = "drills_advanced"
    slots = ("push", "pull", "belt", "strike", "dodge", "lift")
    DIALS = {**Drills.DIALS, "lift_apart": "lift_apart", "lift_b": "lift_active",
             "lift_legs": "lift_legs", "lift_weight": "lift_b_weight", "lift_size": "lift_size",
             "lift_regrip": "lift_regrip_share"}   # (lift's curriculum, `lift_apart`; the statue's legs, `lift_legs`)
    # the new slots' arm help is imitated from the start (docs/hand_holds.md); dodge has none,
    # nor belt since 2026-11-23: its help is the sticky belt (`snap_types`). Its arm help won
    # 5/10 helped (20M snapshot) but the policy's walk-in knocked B over before the hands got
    # there, and the wins taught the arms through imitation only. Unhelped, the policy already
    # grips (B's forearms, arms, belly by 0.5-1 s) and a hand came within 10 cm of the mawashi
    # in 12 of 14 failed gate episodes; a hand on the belt then won 7 of 8 (its charge finishes
    # as yoritaoshi). Probe (20M snapshot, gate dials, unhelped, seeds 6000-6031): latching from
    # 0 / 6 / 10 cm / 10 cm moving flesh holds over: 1 / 8 / 10 / 12 of 32 wins, no seed lost
    # pull_still: its brake cue is self-distilled (as pull's cues), so "imitate" too.
    # dodge: since 2026-11-23 (evening) the let-go (Drills._let_go: hands open past a brief touch),
    # imitated, unhelped steps labelled
    # belt: since 2026-11-23 (late) its arm script (hands to the belt's sides, closing there) is a
    # label on every belt step, never carried out (`label_only_types`); the sticky belt stays its
    # help. The sticky belt alone won 109/128 at hand-hold 1 after ~10M steps of it but 10/128 at
    # hand-hold 0 and 7/128 at the gate (13:25 snapshot, seeds 8000-8127; the 20M one 11): the
    # hands were no nearer the belt (gate: median closest 8.6 cm, against 5.7; flesh held in 97%),
    # since a hand closing near the belt won helped and grabbed their belly unhelped
    action_help = {**Drills.action_help, "strike": "imitate", "lift": "imitate", "pull_still": "imitate",
                   "dodge": "imitate", "belt": "imitate"}
    snap_types = ("belt",)
    # leg_grab (2026-11-23): lift's leg grab (ashitori / komatasukui) against the standing B, judged by
    # the legs rule; off (`types_off`) until its help (the sticky thigh, scripts/leg_lab.py) is in
    type_slots = {"pull_still": "pull", "leg_grab": "lift"}
    legs_types = ("leg_grab",)
    types_off = ("leg_grab",)
    # strike's B stands (since 2026-11-23): advancing, goto_opponent's policy held A by its grips
    # 59-94% of the time and the helped strike won 5 of 30 against it (A, held, toppled forward
    # into it), 22 of 30 against the standing B (scripts/strike_lab.py, gate dials, help forced).
    # An advancing B comes back once strike is learnt, better one that doesn't grab
    standing_types = ("strike", "leg_grab")
    # no arm help for pull_still yet: no help tried wins it. Probe 2026-11-22 (drills_simple
    # latest, gate dials, seeds 5000-5047): the walk-back pull (the pull's "back") 0/48,
    # the strafe pull 0/48, starting within reach (0.85 m) 1/48: the policy's walk
    # in drives the standing B back and over (oshitaoshi / tsukitaoshi) before or through the pull
    no_arm_help_types = (*Drills.no_arm_help_types, "pull_still")
    # its help is the brake cue (Drills.still_brake), self-distilled as pull's cues are, unhelped
    # steps labelled too
    # strike's labels are its grip alone (`label_grip_only`, since 2026-11-23, late): open hands
    # whenever the help would act, the thrusts' timing left to the policy. With the help faded
    # (hand_hold 0 from difficulty 0.5) every blow was a fist (73 of 73, 20 gate episodes at 0.77).
    # Since 2026-12-08 strike's label is the help's whole arm action (hand targets on the beat A sees,
    # effort, open grip; the legs stay the policy's): with the grip label alone the live policy still
    # threw 41 fists of 41 and no thrusts (seeds 7000-7023, gate dials, unhelped, 0 wins), while the
    # help's arms, which are nearly all the help is at the gate's dials, won 16-17 of 24
    label_types = ("pull", "pull_still", "strike", "dodge", "belt", "lift")
    # (Drills.pull_twist_label; pull_still's only arm-side label). Oracle 2026-12-08 (the label carried
    # out, drills_advanced latest, gate dials, unhelped, seeds 9000-9095): pull_still 24 -> 32 of 96 wins
    # (p 0.15), no falls either way; pull 12 -> 12 wins, A falls 48 -> 61 (the twist alone 10 wins, 52 falls;
    # the gait turn alone 17 wins, p 0.36, 62 falls: the turning steps under a B coming on bring A down):
    # pull left out for now
    turn_label_types = ("pull_still",)
    # pull's arm label off (2026-12-08, the user's call, no A/B: the pull type sat at ~0.1). Carried out on
    # the turn oracle's seeds it now loses: 8 wins / 62 A falls against 12 / 48 as is (its 66 of 96, 2026-11-23,
    # was against the old dummy that collapsed under a hold; docs/experiments.md "Pull's turn"). The cues and
    # their self-distillation stay
    arm_label_types: tuple = ()
    label_grip_only: tuple = ()
    # and at a helped step's full weight (since 2026-12-08, later): at 0.5 the label's pull lost to every type
    # that wants a closed hand (belt, lift, pull's grips). After 3.5M steps of the arm label the gap on strike's
    # labelled steps hadn't moved (grip +0.12 -> +0.08 against -1, thrust dims -0.10 -> -0.07 against +0.46;
    # imitate_gap_label 6.2 stds start to end)
    # belt's too (since 2026-12-08): at 0.5 its label's open hand on a belly hold lost to the hands-on pay
    # for holding it (a belt probe, gate dials, unhelped: flesh held, rarely let go)
    # strike's at 4 (since 2026-12-14): at 1 the policy's own (deterministic) strokes still didn't wind up a week on.
    # Live latest, strike difficulty 0.95, unhelped, 12 episodes: the label (nearest stroke) swings the hands' targets
    # with std 0.36 against the policy's 0.11, 0.33 action units (~3.3 of its stds) off on every labelled step, and
    # played deterministically as the gate plays it the strokes travel ~0.09 m (0 of 40 won); sampled, the noise
    # winds them up (0.14 m, 36 of 120 won). The trust region (IMITATE_STEP) keeps each update's pull small, and
    # PPO, paid by the sampled pats, held the mean where it was
    label_weights = {"strike": 4.0, "belt": 1.0}
    label_only_types = ("belt",)
    # belt's fixes (2026-12-08; switches on Drills). Probe (live latest 17:4x, 64 paired seeds 9100+, gate dials
    # unhelped unless said): the base won 10 (standing B 8 / 25, advancing 2 / 39: A walked back and over in 21,
    # time up holding them in 6). B stopping once touched (`belt_adv_stop`) with harder_perturbed standing
    # (`belt_stand_stage`): 20 (advancing 10 wins, A fell 4; p 0.04); harder_perturbed alone 12 (standing B still
    # went over in 13 of 25 either way: the walk-in shoves it over). The let-go, helped at the training dials:
    # 14 -> 22 (+9 / -1, p 0.02). Belt's stall clock at 5 s ended all 6 time-ups and 4 more held standoffs.
    # belt_hands_only and the label weight act only in training
    belt_stall_after = 5.0
    # pull too since 2026-12-19: holding the walking B up to time up paid ~0.4 a step (hands on, standing) and
    # never ended (the touch clock restarts every step); a saved gate-body replay held it 20 s, hands on 91%,
    # 0 pulls, +263. Only seen since pull_give fades with difficulty: before, B collapsed under the hold
    pull_stall_types = ("pull_still", "pull")
    pull_stall_after = 4.0
    belt_hands_only = 1
    belt_letgo = 1
    belt_stand_stage = "harder_perturbed"
    belt_adv_stop = 1
    still_press = 0.5                # B presses back once touched; the gate's (the dial's top: ladder 1 -> 0.5)
    pull_give = 0.0                  # no give to a pull; the gate's (the dial's top: ladder 0.6 -> 0, Drills.pull_give)
    pull_yank = 0.6
    # pull's reward fixes (2026-12-19, probe runs/probe/pull_reward: 48 gate seeds, live snapshot, B at full strength):
    # the free share low-passed over 0.3 s took the tip potential's per-step sd 1.96 -> 0.30 and its jumps over 1 a
    # step 78 -> 1 a median episode, sums unchanged (a potential); the move pay (B's capture point rising toward me
    # while my grips pull, 10 a metre to 1 m) paid wins 5.8 (helped 10), stalls 2.0, A falls 2.9. Straight in, no A/B:
    # pull sat at 1 of 15 on the gate (the user's rule for a failing rung)
    pull_free_tau = 0.3
    pull_move_w = 10.0
    pull_runner_share = 0.5          # half of pull's B the runner, half goto_opponent's leaning dummy (Drills)
    low_share = 0.3
    # off-slot finishes pay nothing more (since 2026-11-23) but in push and own. Gate replays
    # (latest at 20M, 120 episodes): whatever the slot, the policy walked in and knocked B over
    # chest first (belt 9 of 15, strike 8, dodge 9, lift 12, pull_still 9 of 10), and the rest
    # at stay pay made that +50 to +90 a episode against -20 to -30 for falling: a safe answer
    # to every slot. Now it ends the episode with only what was earned so far
    off_slot_rest = 0.0
    off_slot_kept = ("push", "own")

    # lift's hand-hold (since 2026-11-23). Until then it was the lift lab's plan as an imitated
    # arm help, which won 0 of 10 helped (20M snapshot): both hands held the belt in 1 of 10,
    # the policy's walk-in having B down 0.4-0.9 s after the first hand caught, and the plan
    # needs ~1.4 s from there. None of it sets the policy's action (PPO's credit stays its
    # own, nothing to imitate); in helped lift episodes:
    # - the close start (`_close_start`): belly to belly, `lift_close_gap` m between the trunks'
    #   fronts (belt, belly, chest), so there is no walk-in to knock B over. From there the
    #   policy closed its hands on the belt itself (0.24 s in one smoke episode). A scripted
    #   lead-in reaching for the belt was tried and dropped (2026-11-23): held in place, a
    #   heavy body's hands stopped 25-30 cm short, round its own belly, at any wrap of the
    #   spots, latching in 0-4 of 12 starts for every eval body but tiny
    # - the sticky belt (Drills.snap_types, belt's help): a closing hand near their mawashi
    #   latches onto it, in every lift episode, fading with the hand-hold
    # - the lift assist (`lift_assist`): while my hands hold them, each hold's upward pull on B
    #   is matched by K x it more, at its anchor (K = `lift_assist` x the hand-hold). No lift
    #   from the policy, no assist. Scripted probe (the lift lab's placement and the old plan,
    #   9 eval-body pairs): K 1 took tiny / tiny, tall_light / tall_light and median / tiny
    #   from carried 0.50-0.55 (yoritaoshi, uwatenage) to 0.83-0.94 and tsuriotoshi; K 2 made
    #   A fall in 3 of 5. giant and short_heavy lifting their own size never got both hands
    #   on (nor in the lift lab)
    lift_close_gap = (0.0, 0.06)     # m between the trunks' fronts
    # K at full hand-hold. Probe (20M snapshot, helped, seeds 7000-7015, with the belt's
    # sticky holds tearing only the snap radius further out): K 0 / 1 / 1.5 / 2 won
    # 0 / 13 / 15 / 15 of 16 (2: 4 of them tsuriotoshi). Tried and dropped (on the holds before
    # that change, K 1 winning 5): a back-stop pushing my pelvis back once my centre of mass was
    # 10 cm ahead of my feet (the policy leans in and drives B over backwards): 5 and 3 of 16;
    # the assist matching each hold's whole pull (toward me too), not only its lift: 0 of 16
    # the yank and the pull assist (pull_still, since 2026-12-13): the yank (Drills `yank_types`) and, in
    # helped episodes, each of my holds' horizontal pull on B toward me (minus its force on my hand) matched by
    # K x it more at its anchor (K = `pull_assist` x the hand-hold, as lift's). Why: pull_still sat at ~0 at the
    # gate, A holding B (flesh holds tear at 180 N; one counted pull takes 200-390 N). Probe (00:05 latest, gate
    # dials, seeds 9000-9047, then fresh 9100-9195; runs/probe/pull_still_arm, pull_assist, pull_yank,
    # pull_confirm): unhelped 1 / 48 and 3 / 96; the yank alone 2 / 48; the assist alone (K 1 / 2 / 4) 0 / 4 / 2;
    # both at K 4 8 / 48 and 16 / 96 (+14 / -1, p 0.001; hikiotoshi mostly), A falling 30 / 96 against 4.
    # Also tried: pull's arm script carried out, 1-2 / 48 (it reaches for their shoulders and shoves them over,
    # tsukitaoshi 4 -> 12); 3 x flesh holds, alone 1 / 96, with both 24 / 96 (A fell 51; not physical, kept out)
    yank_types = ("pull_still",)
    pull_assist = 4.0
    _pull_k = 0.0
    _pull_now = 0.0                  # N, the pull assist's push on B toward me in the last physics step
    _pull_hand = (0.0, 0.0)          # N, ... per hand (help_row's "pull")
    # off since 2026-12-27 (the user's call: carry's lift, learned on the carry rung, is what lift leans on now, not the
    # old helps). 4.0 before (2.0 until 2026-12-08: with B's brace, 4 won 12 of 16 helped, 2 won 4, `lift_brace`)
    lift_assist = 0.0
    # uncapped (2026-12-08): a cap on my holds' upward pull plus the assist lift, so the help could make them
    # weightless but not throw them, was probed and dropped. Uncapped at K 4 it pushed 4.3 kN (2.3 x their weight) on its own and launched B, pelvis
    # 0.4 -> 1.5 m and feet 0.86 m up, still rising at 2 m/s (saved_drills_advanced_lift_fail_20261208_142924).
    # Probe (latest 14:4x, helped, seeds 7000-7023 / 7000-7011): cap 1.0: 0 of 24 (A stands holding
    # them at ~0.4 to time up); 1.3: 0 of 12; 1.6: 4 of 12 (none a lift); uncapped: 7 of 24, B
    # thrown within ~1 s. My own net pull on them was <= 0 in every setting: the help did the lifting
    # Revisited the same day: that replay was read on the wrong axis (the viewer's frames are Godot's,
    # y up): B was driven ~1.1 m back with two real partial lifts (feet 11-14 cm up), not launched.
    # Probe (16:02 policy, helped, seeds 7000-7015; the brace's window since b4944a0): cap 1.0: 0 of 16
    # (B off the clay 0.13 s on average); 1.6: 0; 2.5: 2; none: 8 of 16, all tsuriotoshi, B off the
    # clay 0.54 s, their centre of mass up 3 cm on average, 11 cm at most, A never down; fresh seeds
    # 8000-8015: 6 of 16. So no cap: the help has to win, and lift's pay counts only my own share
    # lift's script (since 2026-12-08, `_lift_prior`): an imitated help on the hips, walk, hands, pelvis,
    # head, effort and grip, carried out in helped lift episodes and a DAgger label in unhelped ones, from
    # the moment both my hands hold their mawashi: a pump of `lift_cycles` cycles, each
    #   pull  (`lift_t_pull` s): hands drawn toward my chest, trunk tipping back (pelvis pitch `lift_pitch`,
    #         head `lift_lean_back` m back, both kept from the first pull on): their weight more over me
    #   sink  (`lift_t_sink` s): hips down to `lift_sink_h` (or `lift_sink_more` under the asked height,
    #         if lower) while the hands keep their height in the world, so the arms bend and hold instead
    #         of dragging them down: more under them
    #   stand (`lift_t_stand` s): hips up to `lift_rise_h` with the hands fixed in my own frame, so the
    #         legs carry them up on top of the arms
    # and through all of it the hands' targets `lift_arm_up` m above and `lift_arm_in` m in from where the
    # hands are (the arms always pulling up and in), effort full, grips closed, the walk stopped; then
    # `lift_t_hold` s at the top and the policy's own. Why the pump (2026-12-08, user's spec): the one
    # sink-then-rise script never showed the motion (scripts/lift_rig.py: the hands sank with my hips,
    # pulling them down, and the single rise stalled); behaviour first, then how much is lifted
    # Off (`lift_script` 0) until it wins helped. On since 2026-12-12: from the clinch against the braced
    # statue, with the implicit grip and the partial-lift win (`lift_win_rise`), it won 3 of 12 helped
    # (tsuriotoshi, their centre of mass up 9-14 cm; 3 more raised them ~10 cm and A went down with them),
    # helped without it 0 of 12 (A holding still, up <= 1.5 cm). (02:37 chunk-1 snapshot, seeds 7300-7311,
    # runs/lift_plan/chunk2_pump; runs/probe/open/lift_curriculum_h.py)
    # off since 2026-12-27 (the user's call, as `lift_assist`): from carry's clinch the pump, carried out, lifted 3 of 32
    # where the policy alone lifted 21 (runs/probe/lift_bridge/reach_0614 r_*_helped0 vs live_0614 w_clinch), and its
    # labels on unhelped lift steps pulled toward it. Helped lift episodes are now carry's clinch start alone
    lift_script = 0.0
    # lift's plan (`_plan_prior`, since 2026-12-11): scripts/lift_lab.py's scripted belt lift, searched on the
    # implicit grip against the braced statue (runs/lift_lab/fixed_statue*), an imitated help in helped lift
    # episodes and a label in unhelped ones, from both my hands on their belt. None: off. (`lift_script` wins)
    # Off: no plan found is a lift yet. The best (median lifting median, runs/lift_lab/fixed_statue, searched on
    # the implicit grip against the statue) scored carried 0.8-0.9 of B for 1 s, tsuriotoshi in 10 of 10 jittered
    # starts, but its stills (runs/lift_plan/shots/lab_median_sheet.png) show B tipping over backwards under A:
    # the lab's carried share counts B's weight leaving their feet as they topple. Carried out in the drill
    # from the lab's start (`_plan_start`), the same push-down. p75 / p90 lifters got nothing from any search,
    # at 1.5x and 2x strength too (0.23-0.35)
    lift_plan: dict | None = None
    # (only for lifters up to `lift_plan_wz` in weight z, roster.value_to_z: heavier ones fell doing it)
    lift_plan_wz = 0.0
    _plan_start = False
    _plan_hands = None
    lift_cycles = 3
    lift_t_pull = 0.3                # s
    lift_t_sink = 0.3
    lift_t_stand = 0.4
    lift_t_hold = 0.3
    lift_sink_h = 0.8                # x neutral standing
    lift_sink_more = 0.05
    lift_rise_h = 1.05
    lift_arm_up = 0.15               # m (0.05 before lift's reward fixes, 2026-12-19)
    lift_arm_in = 0.05
    lift_pull_in = 0.10              # m more in toward me over each pull
    lift_pitch = -1.0                # pelvis pitch action (< 0 tilts back; -0.5 before lift's reward fixes)
    lift_lean_back = 0.3             # m the head target goes back (0.15 before lift's reward fixes)
    # the lean-back follows my balance (`lift_lean_bal` > 0; since 2026-12-08): its share (pelvis pitch
    # x lift_pitch, head x lift_lean_back) grows while my capture point is ahead of my feet toward them
    # by more than `lift_lean_bal` m and shrinks while it is behind that, at `lift_lean_gain` per m per s,
    # from the fixed ramp's 1 at the end of the first pull (from 0 it reacted too late: +4 deg back
    # by the first sink, where the fixed ramp had +22, and I pitched forward under them).
    # A fixed lean piled up cycle on cycle (+24 deg to +81 deg) until I sat back onto my knee
    lift_lean_bal = 0.0              # m; 0: the fixed ramp (< 0: behind my feet, a pinned rig only)
    lift_lean_gain = 8.0
    _lean_share = 0.0
    lift_hips_fwd = 0.0              # m the feet's targets go back (my hips forward, under them) over each stand
    # (lift's reward fixes, 2026-12-19: lift_pitch, lift_lean_back and lift_arm_up above): the script leans back further
    # and lifts with the arms more. Helped lift episodes (training dials, seeds 11000-11031, 22 helped) had the stand
    # phase hang me on B at 0.51 of their weight (lean), shaping -0.32 a step on imitated steps; with these 0.23 and
    # -0.09 (the sink -0.10 -> -0.02). Each alone halved it
    # the sink and the stand move the hips only while I'm not being pulled forward: my capture point
    # (centre of mass + velocity / omega) at most `lift_bal` m ahead of my feet toward them; otherwise
    # the hips hold (sinking while tipping forward drove them over, 2026-12-08 sheets). A phase ends at
    # its height or after `lift_t_max` x its time
    lift_bal = 0.06                  # m
    # the step in (a rig experiment): before the first pull, `lift_t_step` s of the walk command
    # `lift_step_cmd` forward (my feet in under them, hips in close), the hands holding where they are
    lift_t_step = 0.0                # s; 0: no step
    lift_step_cmd = 0.5
    lift_t_max = 3.0
    # deeper grip (a rig experiment): over the first pull each hold's anchor is walked `lift_wrap` rad
    # round their waist toward their back, the hand going with it
    lift_wrap = 0.0                  # rad
    # B leaning in (a rig experiment, as pull_still's `still_press`): in this share of lift episodes B
    # switches to advance_stage's policy once touched and presses into me
    lift_press = 0.0
    # B leaning in (a rig experiment): while the lift script runs, a push on B's chest toward my chest,
    # `lift_lean_in` x B's weight, horizontal (their trunk onto mine, their feet driving at me). The
    # walking B of `lift_press` moved away from me at up to 1.5 m/s once held (its feet unloaded)
    # Since the same evening a balance controller, not a fixed push: the push holds their centre of mass
    # `lift_lean_target` rad ahead of their feet toward me (their lean; + toward me), K `lift_lean_k` x
    # their weight per rad off it, damped over `lift_lean_d` s, at their centre of mass (a push on the
    # chest folded them over my back, then the brace snapped them upright, flinging me), within
    # +-`lift_lean_in` x their weight; the push toward me fades out as my own capture point goes
    # `lift_lean_guard` m behind my feet (a fixed 0.2-0.35 pushed me over backwards)
    lift_lean_in = 0.0
    lift_lean_target = 0.1           # rad
    lift_lean_k = 3.0
    lift_lean_d = 0.3                # s
    lift_lean_guard = (0.05, 0.15)   # m my capture point behind my feet: full push / none
    # it stops once they are airborne (carried by me) or falling (`lift_lean_off`) and comes back only
    # after they have stood again, feet bearing `lift_lean_rearm[0]` of their weight and leaning under
    # `lift_lean_rearm[1]` rad, for `lift_lean_rearm[2]` s: pushing their full lean error the moment a
    # falling B's feet touched down snapped them forward (rig replays brace_s7000 / s7001, 2026-12-08)
    lift_lean_rearm = (0.5, 0.3, 0.5)
    # what counts as airborne / falling: off the clay `lift_lean_off[0]` s running, or leaning past
    # `lift_lean_off[1]` rad (40 ms off the clay cut it in partial lifts, and B then fell unheld)
    lift_lean_off = (0.15, 0.5)
    _lean_off = False
    _lean_ok_t = 0.0
    _air_t = 0.0
    lift_lean_now = 0.0              # N, the push in the last physics step (+ toward me; scripts/lift_rig.py)
    b_lean = 0.0                     # rad, their lean toward me (scripts/lift_rig.py)
    lift_balance = 0.0               # my capture point's lead over my feet toward them, m (scripts/lift_rig.py)
    _lift_t0 = None
    _lift_head0 = None
    _lift_ph = None                  # (cycle, phase) the script is in
    _lift_ph0 = None                 # what it caught as that phase began: hip height, hands (world, mine)
    _lift_h = 1.0                    # the hip height it asked last
    lift_phase = ""                  # e.g. "2 sink" (scripts/lift_rig.py)
    no_arm_help_types = (*no_arm_help_types, "lift", "leg_grab")   # (leg_grab: no arm help; its hand
                                     # spots still lift's mawashi ones until the sticky thigh is in)
    snap_types = (*snap_types, "lift")
    # The assist's gate (`_gate`, since 2026-11-23): the assist fades out while I drive
    # toward them, my root's speed toward their pelvis from `lift_gate_v[0]` (full) to
    # `lift_gate_v[1]` m/s (none), until they have been carried `lift_gate_carried` of their
    # weight; from then on it is on whatever I do (walking them out, tsuridashi). The policy
    # (snap_da_gate, the ladder's dials) walked at them at 0.4 m/s from 0.2 s, carried 0.02,
    # and the full assist made the lift on the way (0.86 carried walking at 0.6 m/s); a faded
    # one doesn't, B driven over before they are lifted: helped, ungated, 27 / 8 / 0 of 32 at
    # hand-hold 1 / 0.5 / 0.25 (seeds 7200-7231). Gated, the lift has to come planted: 15 of
    # 32 at full help (the walk-first episodes now fail, as they would faded). A latch that
    # let go when they sank back under 0.25 / 0.1 carried won 10 / 13 (the share dips between
    # holds just as the walk starts); unlatched, 6.
    lift_gate_v = (0.1, 0.35)
    lift_gate_carried = 0.6          # of the honest share (strategies lift_share, since 2026-12-08: a fall held by the belt opened it)
    # B's brace (`_brace`, since 2026-12-08): in helped lift episodes a spring on B's pelvis
    # rights it once its whole body leans past `lift_brace_band` from its feet (their centre of
    # mass over the feet's midpoint), `lift_brace` x M g N m per rad beyond, damped, x the
    # hand-hold, so B can't be driven over backwards before it is lifted; it neither lifts nor
    # holds B in place (a carried yorikiri still walks it out). Why: with the honest lift_share
    # (2026-12-08) lift fell to difficulty 0 and won 0 of 24 helped (latest 09:26, seeds
    # 7000-7023): B down as yoritaoshi 0.9-1.5 s after the close start, my own pull on them ~0.
    # Probe (same snapshot, helped, seeds 7000-7015), wins of 16 at brace / assist K:
    # 0 / 2: 0 (of 24); 1 / 2: 1; 2 / 2: 2; 4 / 2: 4 (B held up, A carrying 0.5-0.7 of them to
    # time up); 2 / 3: 6; 4 / 3: 7; 4 / 4: 12 (5 tsuriotoshi, 4 tsuridashi, 1 A lost)
    # Bounds (2026-12-08): uncapped and on whatever B's state, the brace spun a lifted, tumbling
    # or released B (its lean and lean rate, measured to flailing feet, grew without bound):
    # 8-23 kN m and up to 1.8 MW into B's pelvis after A let go, limbs at 20-200 m/s, one
    # episode blown up (helped, seeds 7000-7023: 3 of 24 with a B part past 15 m/s, 0 of 24
    # with the brace off; runs/probe/brace_check). Now it acts in full only while B's feet
    # carry `lift_brace_load` of their weight and the lean is under `lift_brace_lean[0]`,
    # fading to nothing at no load / `lift_brace_lean[1]`, and is capped at
    # `lift_brace_max` x M g N m (held, upright B saw 0.7-3 kN m before)
    lift_brace = 4.0
    lift_brace_band = 0.1            # rad
    lift_brace_damp = 0.15           # s
    lift_brace_load = 0.3            # of B's weight on their feet for the full brace
    lift_brace_lean = (0.5, 0.8)     # rad: full below, none past
    lift_brace_max = 2.0             # x M g N m
    # Its window (since 2026-12-08): full until `lift_brace_time` s after my first hold on their mawashi
    # (or `lift_brace_until` s into the episode, whichever is sooner), fading out over `lift_brace_fade` s.
    # It is there to keep the walk-in from driving B over before a lift can start; held all episode it
    # kept a farm open, B held part-carried to time up (helped, 15:2x policy, seeds 7000-7011: 4 of 12
    # timed out at 90-130 pay each, half of it the assist's, a quarter A's chest and forearms pressing
    # up into the braced B; brace off: 6 pay in all, B over in ~1.4 s)
    lift_brace_time = 1.5            # s
    # strike's dummy braced too (since 2026-12-13): lift's brace (`_brace`, its band, load, lean and cap), at
    # `strike_brace` x its strength in every strike episode, helped or not, until I have landed the win's blows
    # (strategies.STRIKE_WIN_BLOWS wound-up blows of STRIKE_HIT), then fading over `lift_brace_fade` s, so the finish
    # is still mine to make. Without it B went over from the first shove: probe (live latest 2026-12-13, gate dials,
    # seeds 7000-7023) every episode over by 1.5-2.6 s, helped ones too, 4 of 24 helped with the blows in by then
    strike_brace = 1.0
    # its own lean range and cap (lift's fade from 0.5 rad and its 2 x M g N m let a shove through: with them B, leaning
    # 10-30 deg as A came in, went past 45 deg at the first contacts and over, 6 of 24 helped episodes by 1.6 s), and an
    # anchor: a spring holding B's pelvis within `strike_anchor_slack` m of where it stood, `strike_anchor` x M g N per m
    # beyond, damped over `lift_brace_damp` s, capped at `strike_anchor_max` x M g (B slid back 0.5-1 m under the shove)
    # the brace as forces over B's whole body, not a torque on the pelvis (`_brace`; since 2026-12-16): the torque's
    # rate term hit its cap on a fast tip and the pelvis alone took it, B's legs whipping up behind and the body
    # flipping round the pelvis (822 deg/s, a live strike replay). Probe (08:58 policy, unhelped strike, 60 paired
    # seeds): B's fastest body turn 507 -> 135 deg/s at the gate's dials, 345 -> 149 at training's; A's wins 1 -> 0
    # and 2 -> 2; B down 4 -> 0 (runs/probe/brace_jk)
    brace_spread = True
    # lift keeps the torque on the pelvis (`lift_brace_spread` False; 2026-12-16, the user's call): spread, the brace
    # pushes B's whole mass back upright about their feet, which is the very tip a lift loads B with: lift lab
    # searches of median lifting median (the unhelped drill statue) rose 0-2.3 cm in five searches with it, 5.8 and
    # 6.1 cm in two with the pelvis torque (11.8 cm on the pre-bake body; runs/lift_lab/bisect_*). Lift's tips are
    # slow; the whip the spread fixed was strike's
    lift_brace_spread = False
    _brace_ids = None
    strike_brace_lean = (0.8, 1.2)   # rad
    strike_brace_max = 4.0           # x M g N m
    strike_anchor = 4.0
    strike_anchor_slack = 0.1        # m
    strike_anchor_max = 1.5          # x M g
    lift_brace_until = 2.5           # s
    lift_brace_fade = 0.25           # s
    # lift's curriculum (since 2026-12-11; dials `lift_apart`, `lift_b`, the user's design): the start and B move
    # with lift's own difficulty. `lift_apart` (0..1): at 0 the clinch (`_clinch`: belly to belly, both my hands
    # already holding their belt's sides); above it the pair drawn back toward the episode's own start, the
    # gap `lift_apart` of the way from the close start's to it, the hands latched in a 1 - 2 x lift_apart
    # share (so none past 0.5); at 1 the episode's own start (shikiri or standing, the walk-in). `lift_active`
    # (0..1): the share of lift episodes whose B is the drill's dummy (stand_perturbed's policy, goto_opponent's
    # when advancing), the rest a statue (its standing pose held, hands open, as LiftOnly's) braced all
    # episode (`_brace` at full strength: standing its ground without grabbing back). Below the dials' range
    # (no dials: runs from before) both are 1, the old lift. Why (2026-12-11, docs/experiments.md "Can every
    # body lift?"): unhelped lift episodes began from shikiri against a dummy that grabbed back and fell
    # back easily, so they taught reaching the belt more than lifting; the lift-only bench (close start,
    # statue, brace) learnt no lift either, but there the belt holds rang until the grip went implicit
    lift_apart = 1.0
    lift_active = 1.0
    # and a lift episode is won by a lift (since 2026-12-11): B off the clay, carried by my holds
    # (strategies.SlotTracker's air time), `lift_win_air` s in all, ends it as a win; B down or out
    # without that is no win (until then a belt finish after carrying them, often a yoritaoshi of a
    # dummy that fell back, counted). (Counting a lift's finish, tsuriotoshi, after any time off the clay was tried
    # and dropped the same day: lift_lab's plan carried out from the clinch "won" that way 6 of 6, and its stills
    # (runs/lift_plan/shots) showed B tipped over backwards, feet sliding, A diving on top: a push-down)
    lift_win_air = 0.3               # s
    # ... or by B down or out within `lift_win_within` s of my holds having raised their centre of mass
    # `lift_win_rise` m over where it stood (since 2026-12-12, the user's call): a partial lift that
    # unweights them, their feet sliding in toward me, both going over backwards, is a lift won, and the
    # stepping stone to carrying them. A push-down (tipping them back about the heels) lowers their centre
    # of mass from the start, so it never counts.
    lift_win_rise = 0.04             # m
    lift_win_within = 2.0            # s
    # ... or wholly off the clay `lift_win_off` s on end while held, once their centre of mass has risen
    # `lift_win_off_rise` m (since 2026-12-13, the user's call on replays/saved_drills_advanced_lift_fail_
    # 20261213_095845.json: the pump heaved B, their centre of mass rose 3.3 cm as they tipped back, their
    # feet 15-25 cm off the clay for ~0.4 s, both over backwards, A on top: a lift scored a fail). A
    # push-down never raises their centre of mass, so the small rise still keeps it out
    lift_win_off = 0.15              # s
    lift_win_off_rise = 0.015        # m
    # lift's stall (since 2026-12-12): holding their mawashi `lift_stall_after` s without raising them a
    # further 5 mm (strategies.SlotTracker.t_rise_gain) ends the episode as a stall, a loss (Drills'
    # stall rule), so standing holding them can't collect 20 s of stand / hands / belt pay. Why: at
    # difficulty ~0 (clinch, statue) 0 of 28 lift episodes won, helped or not, A holding still to the
    # time-up, and lift took 41% of the chunk's steps on 13% of the episodes (2026-12-12, first chunk)
    # (and never holding it, touching them all the while, `2 x lift_stall_after` s from the start, since
    # 2026-12-13: 2 of 16 unhelped episodes stood touching B to the 20 s time-up for ~300 of pay, more than a win)
    lift_stall_after = 3.0           # s
    # ... and lift pays nothing for holding on (Drills' `hold_unpaid_slots`, since 2026-12-13): no standing,
    # hands-on or belt pay. A 3 s stall still netted +38 (replays/saved_drills_advanced_lift_fail_20261213_
    # 095952.json: belt pay 40, hands-on 30, stand 29, the loss -50), more than a heave that ended in a fall of
    # mine (about -20), so holding still was the safe answer; the clinch starts with the hands on anyway. Carry,
    # air, form and reach pay are kept: they pay the lifting itself
    hold_unpaid_slots = ("lift",)
    # lift's statue anchored (since 2026-12-14, `_lift_anchor`): strike's horizontal spring on B's pelvis (`strike_anchor`
    # x this, its slack and cap) in every statue lift episode, helped or not, scaled by the weight on B's feet and off once
    # B has been raised. Why: the brace (a righting torque) kept the statue upright but not in place, and unhelped lift
    # episodes at difficulty 0.06 ended pushed out (22 of 40 yorikiri, 3 yoritaoshi, rise peak 5 mm; runs/probe/lift_diag_train):
    # driving forward still moved B, so the drill taught the push. Anchored, only a lift moves them. 0: off
    lift_anchor = 1.0
    # lift's grips on carry's spot (`lift_spot`, theta, phi deg round each end cap of their belt, carry.belt_spots;
    # 2026-12-26, the user's call; None: the front of the belt, `lift_spread`): the clinch's hands, the hands-on
    # shaping's spots. And carry's command in every lift episode (`lift_cmd`, `_lift_command`): pickup's until B is
    # lifted (the goal (C_GOAL) where the clinch puts me, facing them (C_FACE), "lift and stand"), then (`_lift_switch`,
    # at the air time a win needs, `lift_win_air`) its drop episode's: the goal past the bales on the ray through B, cleared
    # at the release spot `Carry.edge_in` inside them (`_lift_release`: the let-go cue carry learned, the script's grips
    # labelled open), beside the "lift" slot. The user's call (2026-12-26): lift fully, then win; any way B then loses
    # wins (`_fits`), the edge only the hint carry knows. Under pickup's goal throughout a live replay carried B 1 m out
    # unasked, never let go and fell out with them (replays/saved_drills_advanced_lift_fail_20261226_163650.json); the
    # edge goal from the start lifted less (16 / 32 vs 18, runs/probe/lift_bridge/edge). Why a command at all (scripts/lift_bridge.py, the passed carry
    # policy unhelped, 40 seeds a variant, runs/probe/lift_bridge/full): it lifted in carry's pickup 40 / 40, which
    # its grips moved toward the front took to 29 / 12 / 3 at 90 / 60 / 0 deg, and drills' inputs (no command, the slot)
    # to 0; in drills' lift, with carry's inputs, the rear grip and B A's own size 13 / 40, any one of them taken back
    # 0-2 (the stone dummy not needed: 16 without it). The slot kept beside the command: 13 / 40 too (runs/probe/
    # lift_bridge/slot; carry's pickup with the slot shown 27 / 40)
    lift_spot = (120.0, 30.0)
    lift_cmd = True
    # lift's clinch is carry's pickup start (`lift_carry_start`, 2026-12-26, the user's call; `_carry_place`: B upright on
    # the clay slid in until the bodies press, my hands by my IK, elbows out and collarbones in, to the spot, carry's
    # thetas tried in turn, the hands latched where they reach). From drills' clinch the hands reached the spot 11 of 32
    # (own-size B), lifting 9; from carry's 23, lifting 18, A down 5 not 14 (runs/probe/lift_bridge/grids). A start
    # drawn back (`lift_apart` > 0, not clinched) keeps its free hands: reaching the spot is learned from there
    lift_carry_start = True
    # lift's start from the clinch out (`lift_hands_back`, 2026-12-27, the user's design): `lift_apart` up to
    # `lift_hands_split` keeps carry's clinch but draws my hands back from the spots, a little more as the dial climbs
    # (`_hands_back`: out round their side `lift_hands_out` m, then to where they rest; their arms blending from carry's
    # raised pose down to their standing one), the hands open; past it the pair draws apart to the episode's own start.
    # Before it the hands were latched in a 1 - 2 x lift_apart share of starts and free in the rest, at the close start's
    # pose: from there the policy got both grips 6 of 32 at 0.5 and lift's difficulty sat at 0.6 for three chunks
    # (frozen best.zip 06:13, 32 seeds, runs/probe/lift_bridge/{hands,fine}_0614: both grips 27 at the spot, 17 at 1 mm,
    # 13 at 6 mm, 12 at 1 cm, 8-13 out to 40 cm; 0 with the hands all the way back. The share of the way was first
    # cubed over a split of 0.5, which climbed to 0.70 (51% back) and sat: the next tick jumped to 68% and both grips
    # fell 22 -> 7 of 32 from 51% to 73% (latest 17:50, runs/probe/lift_bridge/live_1750). So the hands now take
    # `lift_hands_split` 0.75 of the dial, eased at both ends (1 - cos(pi u)) / 2: ~4 mm at the first tick, no tick
    # past ~8% of the way, and 0.70 lands at 55% back, where the cube had it)
    lift_hands_back = True
    lift_hands_split = 0.75
    lift_hands_out = 0.15            # m
    lift_hands_m = None              # m along the path, whatever the dial (probes: scripts/lift_bridge.py "hb=")
    # lift's let-go (`lift_letgo`, 2026-12-27, the user's call): a hand holding them anywhere but the mawashi opens,
    # labelled on unhelped steps (carried out in helped ones), the row weighing at least `lift_letgo_w`. Why: from the
    # hands-back start the hands closed ~0.1 s in on whatever they met (their forearms, thighs, chest) and held it
    # 1.5 - 4.5 s, regrabbing chest or arms, never the belt (live_1750's replays). Carried out (latest 17:50, 32 seeds,
    # runs/probe/lift_bridge/grule_1750): both grips 5 -> 20, won 6 -> 16 at 73% back; 3 -> 20, 2 -> 13 all the way
    # back; 21 -> 25, 15 -> 16 at 51%. Held open until near carry's spot instead won 1 - 5 everywhere: the hands find
    # the belt by holding it and working round, landing 18 - 25 cm off the spot and still lifting. Weight: belt's
    # let-go label was outweighed by the pay for holding on (strike's went to 4 for the same reason); lift's
    # hands-on pay now pays only belt holds (`lift_hands_belt`) too
    lift_letgo = True
    lift_letgo_w = 2.0
    # lift pays hands-on (`hand_on` a hand, a step) only for a hand holding their mawashi (as belt_hands_only): a hold
    # on their forearm earned the same 0.1 a step as one on the belt, paying the hold that blocked the lift
    lift_hands_belt = True
    # lift's regrip (`$SUMO_LIFT_REGRIP`=1, since 2026-12-30, the user's design; off: unset). Gate probe (latest
    # 2026-12-30 01:xx, 32 seeds a setting, runs/probe/lift_bridge/{stall,nofall,open}_1230): lift's difficulty sat at
    # 0.76-0.80 for ~40M steps, starts still in the clinch with the hands ~90% back (13 / 32 won); with the bodies apart
    # the hands closed on B's arms and chest and held them ~1 s (5.6 of 6 s with B braced), the grip action never
    # opening, until B went over (hikiotoshi 21 / 32 at the gate, won 1). Lifted by grip distance from carry's spot
    # (1229 probe episodes with both hands on the belt): < 10 cm 90%, 10-20 ~55%, 20-25 36%, 25-30 24%, > 30 ~5%;
    # from apart the grips landed 30-35 cm off. Forcing off-belt holds open doubled belt grips (8 -> 18 of 32 from 40%
    # apart) but lifted none: they still landed on the belt's front. Lift had no arm label (`no_arm_help_types`), only
    # the let-go's open grip on holds off the mawashi; nothing said where to go, or when to close. So:
    # - the grip label by where each hand is (`_regrip_grip`): holding anything but the mawashi, open; holding the
    #   mawashi farther than `lift_grip_bad` m from its spot (carry's, `_hand_spots`), open; within `lift_grip_good`,
    #   closed (between: none, no flicker); a free hand closed only within `lift_grip_good` of its spot. With an arm
    #   label (`_regrip_arm`, within `hand_help_dist` of B): each hand's target on its spot unless it holds the
    #   mawashi within `lift_grip_bad` of it (then its own), the arms' effort at least `hand_effort`. Labelled on
    #   every unhelped lift step, a release weighing `lift_letgo_w`
    # - the grip's place paid (`_grip_reach`): a potential, `lift_grip_phi` x exp(-d / `lift_grip_scale`) per hand
    #   holding the mawashi, d its distance from its spot: a far grip is worth little to give up, moving it in pays
    # - regrip starts (dial `lift_regrip`, `lift_regrip_share`: 0 at the gate): that share of unhelped lift episodes
    #   starts apart whatever lift's difficulty (`lift_apart` drawn from `lift_hands_split` to 1), left out of the
    #   difficulty adapter (info "off_dial"); in `lift_regrip_help` of them the label is carried out (imitated, "regrip")
    # - B kept up until lifted (`lift_regrip_brace`, every lift episode, as strike's dummy: `_brace` spread at
    #   strike's lean range and cap plus `_anchor`, off for good once B has been raised or off the clay, or both my
    #   hands have held the mawashi within `lift_grip_bad` of their spots, `_regrip_set`: the lift tips B toward me,
    #   which a spread brace fights; probe: helped, braced until raised, 2 of 48 lifted with the grips 13 cm off), so a held
    #   arm can't end the episode by pulling them over before the hands get round (probe: the brace alone changed no
    #   result, 13 / 13 at the frontier, push-downs and yanks becoming stalls)
    lift_regrip = os.environ.get("SUMO_LIFT_REGRIP", "") not in ("", "0")
    lift_regrip_share = 0.0
    lift_regrip_help = 0.5
    lift_grip_good = 0.15            # m
    lift_grip_bad = 0.22             # m
    lift_grip_phi = 3.0
    lift_grip_scale = 0.12           # m
    lift_regrip_brace = True
    # The regrip's close-in (`lift_close_walk`, 2026-12-30): the walk label (A_GAIT forward / left, Gait.command_for)
    # asking `lift_close_v` m/s toward where the clinch would put me (B's pelvis the trunks' fronts plus the middle of
    # `lift_close_gap` toward me, worked out each step: B moves), slowing inside `lift_close_slow` m, standing within
    # `lift_close_tol`, and the turn facing B (`lift_close_turn` per rad off, clipped); until both grips are set
    # (`_regrip_set`), then the policy's. Why: with the hands carried to the spot, 30 of 48 helped regrip episodes never
    # got both on the belt (stalled at 6 s, hands open short of the spot) and those that did lifted ~1.3 s and
    # dropped B: from the walk-in A stood too far off for carry's rear spot (runs/probe/lift_bridge/regrip2_1230).
    # Off: carried out, it topples A (48 seeds, helped, runs/probe/lift_bridge/regrip4_1230: A down 27 with the arm label
    # from 1.2 m, 12 from 0.75 m, 22 at 0.25 m/s, against 5 without the walk; success 4 / 2 / 1 vs 8): the hands, aimed at
    # the rear spot, jam into B's front and the stiff arms prop A off as the walk drives on, the feet sliding back
    # (stills: runs/probe/lift_bridge/regrip3_1230 s7004). The policy itself asks a little backward there.
    lift_close_walk = False
    lift_close_v = 0.4               # m/s
    lift_close_slow = 0.3            # m
    lift_close_tol = 0.04            # m
    lift_close_turn = 2.0            # turn command per rad
    # The regrip's start (`lift_regrip_clinch`, 2026-12-30, the user's call after the walk failed): carry's clinch, belly
    # to belly, with each hand drawn onto a wrong place on the belt (`_misgrip`: theta / phi round its end cap from
    # `lift_misgrip_th` / `_ph` deg, at least `lift_misgrip_min` m from the spot, past `lift_grip_bad` so the label says
    # let go), held there; one hand of the two left on its spot `lift_misgrip_one` of the time. Off: drawn apart
    # (`lift_hands_split`..1 of `lift_apart`, the walk-in's side).
    lift_regrip_clinch = True
    lift_misgrip_th = (20.0, 80.0)
    lift_misgrip_ph = (-15.0, 70.0)
    lift_misgrip_min = 0.25          # m
    lift_misgrip_one = 0.3
    # the sticky belt in a helped regrip episode (Drills.snap_types' grip_snap, `lift_regrip_snap` m): the grip label
    # closes a hand only within `lift_grip_good` of its spot, so it latches there; a hand hovering 6-10 cm off the
    # belt at the spot otherwise never closed on it.
    lift_regrip_snap = 0.08          # m
    lift_approach_out = 0.15         # m (`_approach`)
    lift_approach_side = 0.1         # m
    lift_close_reach = 1.2           # m between the pelvises within which the regrip's arm label reaches for the spots
    # wait for both (2026-12-30, the user's reading of runs/probe/lift_bridge/regrip7_1230): one hand latched on its
    # spot pulled in at once (its arm was the policy's), turning B so the other side of the belt went out of reach for
    # good. Until both grips are set (`_regrip_set`): a hand holding the mawashi near its spot keeps its target where
    # it took hold (`lift_wait_hold`, in A's heading frame), and B's pelvis is held to its yaw at the start
    # (`lift_yaw_anchor`: a capped, damped torque about the vertical, x B's weight x 1 m per rad, past `lift_yaw_slack`
    # rad; a world help on B, every regrip episode, as the brace)
    lift_wait_hold = True
    lift_yaw_anchor = 1.0            # x m g x 1 m per rad
    lift_yaw_slack = 0.05            # rad
    lift_yaw_damp = 0.3              # s
    lift_yaw_max = 0.4               # x m g x 1 m
    _yaw_at = None
    _hold_at = None                  # (2, 3) a latched hand's target in my heading frame (`lift_wait_hold`), NaN rows free
    _regrip_ep = False
    _regrip_helped = False
    _grip_set = False
    _grip_phi = None
    # B sized against me in lift episodes (dial `lift_size`, 0..1; None: B as the body draw made it; 2026-12-26, the
    # user's call): height x `lift_size_h`, weight x `lift_size_w`, each range from its [0] at 0 to its [1] at 1, drawn
    # up to `lift_size_tries` times (SumoEnv.reset) until my hands reach the spot (`reach_miss`, carry's start built on
    # the pair, within `lift_reach_tol` m), else the nearest. Why: with the hands within 8 cm of the spot the carry policy
    # lifted 167 of 180 (B to 200 kg), short of it 4 of 320; reach, not B's weight, is the limit, and it falls with my own
    # belly (A under 130 kg 116 / 153, 170-220 kg 3 / 58, heavier 0 / 102) and with B heavier or shorter than me
    lift_size = 1.0
    lift_size_h = ((1.0, 1.06), (0.94, 1.06))
    lift_size_w = ((0.6, 1.0), (0.6, 1.4))
    lift_size_tries = 4
    lift_reach_tol = 0.06            # m
    reach_now = None                 # m: this episode's reach miss (SumoEnv.reset), info "reach_miss"
    _poser = None
    # held up, the stall clock stands still (`lift_up_pause`, 2026-12-26): while B is held wholly off the clay by my holds
    # (the tracker's `_off_run`) the stall rule (`lift_stall_after`) waits. Holding alone wins nothing: the lift wins by
    # taking B out (lift's drop; a held-lift win was tried for an hour the same day and dropped, the user's call: the
    # drill is for tsuridashi, and it paid standing still)
    lift_up_pause = True
    _up_t = None
    _lift_close = None               # m: the close start's distance between the pelvises (`_close_start`)
    _lift_goal = None
    _lift_spot = None                # (`lift_cmd`) the release spot, `_lift_R` its circle's radius
    _lift_R = 0.0
    _lift_let = False                # (`lift_cmd`) at the release spot: the goal cleared, the script lets go
    # the statue's legs (`lift_legs`, dial `lift_legs`; 2026-12-17, the user's design): in that share of the statue's
    # lift episodes B's legs and trunk are the drill's standing dummy (stand_perturbed's policy, standing still facing
    # me: the still dummy), its arms still the statue's (hands held where they were, open, never grabbing back), so B
    # stands its ground and catches itself with its own feet, not a righting torque. `lift_legs_from`: "lift" (the
    # legs come on once B has been lifted, the tracker's `t_risen` / `t_air`: set down again they step and catch
    # themselves, and I must lift again) or "start" (on all episode: no brace, no anchor, the legs do their work).
    # Why: the brace's fictitious torque taught leaning on / hanging off a B that could not fall, and one heave from
    # the clinch that won or stalled; the general lift is a pump (grab, lift; sink, lift with legs and arms; again
    # until they are off the clay), which only an opponent that recovers between heaves asks for. In these episodes
    # the stall clock also restarts when B is caught (`_caught`): a fresh heave from where they stand again counts
    # Since 2026-12-17 (the weight curriculum, the user's call) every statue has them, from the start, and lift has
    # no brace (`lift_braced`): probe (A/B arm s latest, unhelped, lift's clinch, seeds 5000-5047, runs/probe/lift_weight):
    # wins of 48 by B's weight (`lift_b_weight`) 100 / 80 / 60 / 40 %: legs on 0 / 1 / 3 / 18 (catches in 46 of 48 at 40 %),
    # the braced statue at 100 % 0 (42 stalls: the hang), the unbraced statue 0 / 0 / 1 / 20 (toppled, yoritaoshi)
    lift_legs = 1.0
    lift_legs_from = "start"
    # lift's brace (`_brace` with no `level`: the statue's, and helped lift episodes'); off since 2026-12-17 (above).
    # strike's brace is its own (`strike_brace`) and stays
    lift_braced = False
    # a lighter B (`lift_b_weight`, dial `lift_weight`; 2026-12-17, probe): in lift episodes every one of B's bodies is
    # held up by (1 - this) x its own weight, whatever I do, so B weighs this share of themselves all episode: the drill
    # made easier honestly, in place of the assist (which multiplies my own pull up, so a heave and a hang collect it) and
    # the brace (a torque a lean or a hang can push on). 1: off
    lift_b_weight = 1.0
    _b_ids = None
    lift_catch_off = 0.1             # of B's weight on their feet: below, set off (carried or falling)
    lift_catch_on = 0.6              # ... and back to this: caught
    lift_catch_dwell = 0.1           # s held off their feet (under lift_catch_off) before a landing counts (not foot chatter)
    _off_t = 0.0
    _lift_statue = False
    _lift_legs = False
    _b_off = False
    _caught_t = None                 # s: when B last caught themselves after a lift (`lift_legs`)
    _catches = 0
    _hold_first = None               # s: my first hold on their mawashi this episode
    _anchor_at = None                # strike's anchor: where B's pelvis stood (`_anchor`)
    _gate_open = False
    _assist_k = 0.0
    _assist_now = 0.0                # N, the assist's push up on B in the last physics step (replay rows)
    _lighten_now = 0.0               # N, `_lighten`'s push up on B (the tracker leaves it out of my share: SlotTracker._carry)
    _brace_now = None                # the brace in the last physics step: (armed share, its push / its cap, n) (replay rows)

    def reset(self, env, rng):
        super().reset(env, rng)
        self._assist_k, self._assist_now, self._gate_open = 0.0, 0.0, False
        self._brace_now = None
        self._pull_now, self._pull_hand = 0.0, [0.0, 0.0]
        self._pull_k = (float(self.pull_assist * clip(self.hand_hold_level(), 0.0, 1.0))
                        if self.ep_type in self.yank_types and self._helped else 0.0)
        self._lift_t0 = None
        self._wrap0 = None
        self._lean_off, self._lean_ok_t, self._air_t = False, 0.0, 0.0
        self._hold_first = None
        self._anchor_at = None
        self._lift_statue = False
        self._lift_legs = False
        self._regrip_ep = self._regrip_helped = self._off_dial = self._grip_set = False
        self._yaw_at = None
        self._hold_at = np.full((2, 3), np.nan)
        self._grip_phi = Potential(self.gamma)
        self._b_off, self._caught_t, self._catches, self._off_t = False, None, 0, 0.0
        self._plan_start = False
        self._drop_down_t = self._drop_kim = self._drop_gone_t = None
        self._stay_fell = False
        self._mark_geoms = None
        self._lift_close = self._lift_goal = self._lift_spot = None
        self._lift_let = False
        self._up_t = None
        if self.ep_type == "lift":
            self._lift_statue = bool(rng.random() >= float(clip(self.lift_active, 0.0, 1.0)))
            if self._lift_statue and self.lift_legs > 0.0:      # (drawn only when on: the stream stays as before)
                self._lift_legs = bool(rng.random() < float(clip(self.lift_legs, 0.0, 1.0)))
            if self._lift_statue:
                self._advancing = self._pressing_b = False
            v = 0.0 if self._helped else float(clip(self.lift_apart, 0.0, 1.0))
            if self.lift_regrip and not self._helped and float(self.lift_regrip_share) > 0.0:
                self._regrip_ep = bool(rng.random() < float(self.lift_regrip_share))
                if self._regrip_ep:      # (lift's regrip: whatever the dial)
                    clinch = self.lift_regrip_clinch
                    v = 0.0 if clinch else float(rng.uniform(self.lift_hands_split, 1.0))
                    self._regrip_helped = bool(rng.random() < float(self.lift_regrip_help))
                    self._off_dial = True
            if self.lift_hands_back and not self.lift_plan:
                self._hands_back_start(env, rng, v)
                if self._regrip_ep and self.lift_regrip_clinch:
                    self._misgrip(env, rng)
            elif v < 1.0:
                self._close_start(env, rng, back=v)
                if rng.random() < float(clip(1.0 - 2.0 * v, 0.0, 1.0)):
                    # the clinch: a lifter with a plan starts where the plan starts (the lab's placement, the
                    # hands reaching from there: `_plan_prior`); others with their hands already on (`_clinch`)
                    if self.lift_plan and self._plan_knobs(env) is not None:
                        self._plan_start = True
                    else:
                        self._clinch(env)
            if self._regrip_helped and self.lift_regrip_snap > 0.0:
                g = int(env.opp.mawashi_geom)
                env.me.grip_snap = ({g}, int(env.model.geom_bodyid[g]), float(self.lift_regrip_snap), True, True)
        if self.ep_type == "lift" and self._helped:
            self._assist_k = float(self.lift_assist * clip(self.hand_hold_level(), 0.0, 1.0))
        if self.ep_type == "lift" and self.lift_cmd:
            self._lift_command(env)
        if self.ep_type == "lift":
            self.tracker.rise_mark = self.lift_win_rise
            self.tracker.off_mark, self.tracker.off_rise = self.lift_win_off, self.lift_win_off_rise

    def shape_action(self, env, a):
        """Drills' (the arm help, labels, let-go), then lift's script (`_lift_prior`): carried out
        all the way in helped lift episodes, a label in unhelped ones."""
        out = super().shape_action(env, a)
        let = self.ep_type == "lift" and self.lift_cmd and self._lift_release(env)
        if self.ep_type != "lift":
            return out
        if self.lift_regrip and not (self.lift_script or self.lift_plan) and not (
                let or self._drop_gone_t is not None or self._b_gone(env)):
            return self._regrip_shape(env, a, out)
        prior = (self._lift_prior(env, out) if self.lift_script else
                 self._plan_prior(env, out) if self.lift_plan else None)
        if prior is None and let and any(g.active for g in env.me.grips[:2]):
            prior = np.full_like(out, np.nan)      # (the script done: the release still labelled)
        off = self._lift_off_belt(env) if self.lift_letgo else np.zeros(2, dtype=bool)
        if off.any() and not let:
            from ..wrestler import A_GRIP
            if prior is None:
                prior = np.full_like(out, np.nan)
            prior[A_GRIP.start:A_GRIP.stop][off] = -1.0
        if prior is None:
            return out
        if let or self._drop_gone_t is not None or self._b_gone(env):
            # (lift's drop): B is past recovering: the script lets go and leaves the rest to me
            from ..wrestler import A_GRIP
            if self._drop_gone_t is None:
                self._drop_gone_t = env.t
            prior[:] = np.nan
            prior[A_GRIP] = -1.0
        from ..wrestler import A_GRIP
        rest = np.delete(prior, np.arange(A_GRIP.start, A_GRIP.stop))
        src = "letgo" if off.any() and not let and np.isnan(rest).all() else "lift"
        if self._helped:
            out = self.apply_help(env, out, prior, 1.0, full=True, src=src)
            self.steering = 1.0
        else:
            self.label_help(env, out, prior, src)
        imi = getattr(self, "_imitate", None)
        if off.any() and not let and imi is not None and self.lift_letgo_w:
            imi["weight"] = max(float(imi.get("weight", 1.0)), float(self.lift_letgo_w))
        return out

    def _regrip_shape(self, env, a, out):
        """lift's regrip (`lift_regrip`): the arm label (hand targets to the spots, effort) with each hand's grip by
        where it is (`_regrip_grip`), carried out in a helped regrip episode (`_regrip_helped`), a label otherwise.
        `a` the policy's action, `out` Drills' (unhelped lift: `a`, its arm label left in `_imitate`, replaced here)."""
        from ..wrestler import A_GRIP
        grip, release = self._regrip_grip(env)
        prior = self._regrip_arm(env, a, grip)
        if prior is None:
            if np.isnan(grip).all():
                return out
            prior = np.full(len(a), np.nan)
        prior[A_GRIP.start:A_GRIP.stop] = grip
        walk = self._regrip_walk(env) if self.lift_close_walk else None
        if walk is not None:
            prior[A_GAIT] = walk
        if self._regrip_helped:
            env.me.grip_allow = None
            out = self.apply_help(env, a, prior, 1.0, full=True, src="regrip")
            self.steering = 1.0
        else:
            self.label_help(env, out, prior, "regrip")
        imi = getattr(self, "_imitate", None)
        if release and imi is not None and self.lift_letgo_w:
            imi["weight"] = max(float(imi.get("weight", 1.0)), float(self.lift_letgo_w))
        return out

    def _regrip_arm(self, env, a, grip) -> np.ndarray | None:
        """lift's regrip arm label (NaN off its dims), or None past `lift_close_reach` of B: each hand's target on
        its spot (`_hand_spots`) unless it holds the mawashi within `lift_grip_bad` of it (`grip` not -1: its own),
        the arms' effort at least `hand_effort`."""
        from ..wrestler import A_EFFORT, A_TARGETS
        d, w = env.data, env.me
        if float(norm(d.xpos[env.opp.b["pelvis"]][:2] - d.xpos[w.b["pelvis"]][:2])) > self.lift_close_reach:
            return None
        o, Rh, _ = w.heading(d)
        prior = np.full(len(a), np.nan)
        spots = self._approach(env)
        wait = self.lift_wait_hold and not self._regrip_set(env)
        body = int(env.model.geom_bodyid[env.opp.mawashi_geom])
        held = [False, False]
        for h in range(2):
            g = w.grips[h]
            if wait and g.active and g.body == body and grip[h] != -1.0:
                if np.isnan(self._hold_at[h]).any():
                    self._hold_at[h] = (d.site_xpos[w.site["hand_l" if h == 0 else "hand_r"]] - o) @ Rh
                spots[h] = o + Rh @ self._hold_at[h]
                held[h] = True
            else:
                self._hold_at[h] = np.nan
        acts = self._spot_actions(w, o, Rh, spots, a)
        t0 = A_TARGETS.start
        for h in range(2):
            if held[h] or not (w.grips[h].active and grip[h] != -1.0):
                prior[t0 + 3 * h:t0 + 3 * h + 3] = acts[h]
        e = np.asarray(a, dtype=float)[A_EFFORT.start:A_EFFORT.start + 2]
        prior[A_EFFORT.start:A_EFFORT.start + 2] = np.maximum(e, 2.0 * self.hand_effort - 1.0)
        return prior

    def _approach(self, env) -> np.ndarray:
        """(2, 3) world: where the regrip's arm label sends each hand (`lift_approach_out`): its spot, pushed out along
        the belt's level normal there by `lift_approach_out` m times how far the hand is off the line coming in along it
        (its distance from that line over `lift_approach_side` m, capped at 1), so a hand beside or in front of their
        trunk goes round outside it and comes in from outside, not straight through their side (a hand sent straight
        stalled ~20 cm short, pressed on their flank; runs/probe/lift_bridge/regrip5_1230). 0: the spots."""
        spots = self._hand_spots(env)
        if not self.lift_approach_out:
            return spots
        d, A = env.data, env.me
        c = d.geom_xpos[env.opp.mawashi_geom]
        out = spots.copy()
        for h in range(2):
            n = spots[h] - c
            n[2] = 0.0
            n /= max(float(norm(n)), 1e-9)
            rel = d.site_xpos[A.site["hand_l" if h == 0 else "hand_r"]] - spots[h]
            side = float(norm(rel - max(float(rel @ n), 0.0) * n))
            out[h] = spots[h] + float(self.lift_approach_out) * min(side / self.lift_approach_side, 1.0) * n
        return out

    def _regrip_walk(self, env) -> np.ndarray | None:
        """(3,) the regrip's close-in walk command (`lift_close_walk`: forward, left, turn), None once both grips
        are set (`_regrip_set`)."""
        if self._regrip_set(env):
            return None
        d, A, B = env.data, env.me, env.opp
        pa, pb = d.xpos[A.b["pelvis"]][:2], d.xpos[B.b["pelvis"]][:2]
        u = pb - pa
        u = u / max(float(norm(u)), 1e-6)
        goal = pb - (self._front(env, A, u) + self._front(env, B, -u) + 0.5 * sum(self.lift_close_gap)) * u
        _, Rh, _ = A.heading(d)
        g = (np.array([*(goal - pa), 0.0]) @ Rh)[:2]
        gd = float(norm(g))
        v = np.zeros(2) if gd < self.lift_close_tol else \
            g / gd * self.lift_close_v * min(1.0, gd / self.lift_close_slow)
        out = np.zeros(3)
        out[:2] = A.gait.command_for(v, A.k)
        f = Rh[:2, 0]
        err = float(np.arctan2(f[0] * u[1] - f[1] * u[0], f @ u))
        out[2] = float(clip(self.lift_close_turn * err, -1.0, 1.0))
        return out

    def _regrip_set(self, env) -> bool:
        """Have both my hands held their mawashi within `lift_grip_bad` of their spots yet this episode (latched)?
        The regrip's brace is off from then: the lift tips B toward me, which the brace would fight."""
        if self._grip_set:
            return True
        A, d = env.me, env.data
        body = int(env.model.geom_bodyid[env.opp.mawashi_geom])
        spots = self._hand_spots(env)
        self._grip_set = all(g.active and g.body == body and float(norm(
            d.site_xpos[A.site["hand_l" if h == 0 else "hand_r"]] - spots[h])) < self.lift_grip_bad
            for h, g in enumerate(A.grips[:2]))
        return self._grip_set

    def _regrip_grip(self, env) -> tuple[np.ndarray, bool]:
        """(2,) each hand's grip by where it is (`lift_regrip`; +1 closed, -1 open, NaN no label) and whether a
        hold is being let go: holding anything but the mawashi, open; holding it, closed within `lift_grip_good` m
        of its spot, open past `lift_grip_bad`; free, closed only within `lift_grip_good` of its spot."""
        A, d = env.me, env.data
        body = int(env.model.geom_bodyid[env.opp.mawashi_geom])
        spots = self._hand_spots(env)
        out = np.full(2, np.nan)
        release = False
        for h, g in enumerate(A.grips[:2]):
            dist = float(norm(d.site_xpos[A.site["hand_l" if h == 0 else "hand_r"]] - spots[h]))
            if g.active and g.body != body:
                out[h] = -1.0
            elif g.active:
                out[h] = 1.0 if dist <= self.lift_grip_good else -1.0 if dist >= self.lift_grip_bad else np.nan
            else:
                out[h] = 1.0 if dist <= self.lift_grip_good else -1.0
            release |= bool(g.active and out[h] < 0.0)
        return out, release

    def _grip_reach(self, env) -> float | None:
        """lift's regrip: the potential on each mawashi hold's distance from its spot (`lift_grip_phi`, `_scale`)."""
        if not (self.lift_regrip and self.ep_type == "lift") or self._grip_phi is None:
            return None
        A, d = env.me, env.data
        body = int(env.model.geom_bodyid[env.opp.mawashi_geom])
        spots = self._hand_spots(env)
        phi = 0.0
        for h, g in enumerate(A.grips[:2]):
            if g.active and g.body == body:
                dist = float(norm(d.site_xpos[A.site["hand_l" if h == 0 else "hand_r"]] - spots[h]))
                phi += self.lift_grip_phi * float(np.exp(-dist / self.lift_grip_scale))
        return self._grip_phi.step(env, phi)

    def _lift_off_belt(self, env) -> np.ndarray:
        """(2,) bool: each of my hands holding them anywhere but the mawashi (`lift_letgo`)."""
        body = int(env.model.geom_bodyid[env.opp.mawashi_geom])
        return np.array([g.active and g.body != body for g in env.me.grips[:2]], dtype=bool)

    def _lift_prior(self, env, a):
        """lift's pump now (see `lift_cycles`), NaN off its dims; None until both my hands hold their
        mawashi (its clock restarts once neither does) and after it ends."""
        from ..wrestler import A_EFFORT, A_GRIP, A_PELVIS, A_TARGETS
        d, w = env.data, env.me
        body = int(env.model.geom_bodyid[env.opp.mawashi_geom])
        on = [g.active and g.body == body for g in w.grips[:2]]
        if not all(on):
            if not any(on):
                self._lift_t0 = None
            self.lift_phase = ""
            return None
        base = float(w.height_base)
        if self._lift_t0 is None:
            self._lift_t0 = env.t
            self._lift_head0, self._lift_ph, self._lift_h = None, None, base
            self._lean_share = 0.0
        s = env.t - self._lift_t0
        o, Rh, _ = w.heading(d)
        hands_w = [d.site_xpos[w.site[e]].copy() for e in ("hand_l", "hand_r")]
        u = d.subtree_com[env.opp.b["pelvis"]][:2] - d.subtree_com[w.b["pelvis"]][:2]
        u = u / max(float(norm(u)), 1e-6)
        com = d.subtree_com[w.b["pelvis"]]
        feet = 0.5 * (d.geom_xpos[int(w.foot_geoms[0])] + d.geom_xpos[int(w.foot_geoms[1])])
        om = float(np.sqrt(9.81 / max(float(com[2] - feet[2]), 0.3)))
        self.lift_balance = float((com[:2] + d.subtree_linvel[w.b["pelvis"]][:2] / om - feet[:2]) @ u)
        steady = self.lift_balance <= self.lift_bal
        n = int(self.lift_cycles)
        low = min(self.lift_sink_h, base - self.lift_sink_more)
        if self._lift_ph is None:
            self._lift_ph = (0, "step" if self.lift_t_step > 0.0 else "pull")
            self._lift_ph_t = env.t
            self._lift_ph0 = None
        cycle, phase = self._lift_ph
        if phase == "hold" and env.t - self._lift_ph_t > self.lift_t_hold:
            self.lift_phase = ""
            return None
        el = env.t - self._lift_ph_t
        nxt = None
        if phase == "step" and el >= self.lift_t_step:
            nxt = (cycle, "pull")
        elif phase == "pull" and el >= self.lift_t_pull:
            nxt = (cycle, "sink")
        elif phase == "sink" and (self._lift_h <= low + 1e-3 or el >= self.lift_t_max * self.lift_t_sink):
            nxt = (cycle, "stand")
        elif phase == "stand" and (self._lift_h >= self.lift_rise_h - 1e-3 or el >= self.lift_t_max * self.lift_t_stand):
            nxt = (cycle + 1, "pull") if cycle + 1 < n else (cycle, "hold")
        if nxt is not None or self._lift_ph0 is None:
            if nxt is not None:
                self._lift_ph, self._lift_ph_t = nxt, env.t
                cycle, phase = nxt
            feet_l = [(d.site_xpos[w.site[e]] - o) @ Rh for e in ("foot_l", "foot_r")]
            self._lift_ph0 = {"h": self._lift_h, "world": hands_w, "mine": [(p - o) @ Rh for p in hands_w],
                              "feet": feet_l}
        el = env.t - self._lift_ph_t
        self.lift_phase = f"{cycle + 1} {phase}"
        f = min(1.0, el / self.lift_t_pull) if phase == "pull" else 0.0
        if phase == "sink" and steady:
            self._lift_h = max(low, self._lift_h - (self._lift_ph0["h"] - low) / self.lift_t_sink * env.dt)
        elif phase == "stand" and steady:
            self._lift_h = min(self.lift_rise_h, self._lift_h + (self.lift_rise_h - self._lift_ph0["h"]) / self.lift_t_stand * env.dt)
        h = self._lift_h
        if phase == "hold":
            phase = "stand"
        if cycle == 0 and phase == "pull" and self.lift_wrap:
            self._wrap_holds(env, u, f)
        prior = np.full(len(a), np.nan)
        prior[A_HEIGHT] = height_action(h, base)
        prior[A_GAIT] = 0.0
        if phase == "step":
            prior[A_GAIT.start] = self.lift_step_cmd
        f = min(1.0, (env.t - self._lift_ph_t) / self.lift_t_pull) if phase == "pull" else (1.0 if phase == "stand" else 0.0)
        # hand targets: above and in from the hands (pull: where they are now, drawn in; sink: where they
        # were in the world as it began; stand: where they were in my frame as it began)
        lean = 0.0 if phase == "step" else min(1.0, (s - self.lift_t_step) / self.lift_t_pull)
        if self.lift_lean_bal != 0.0:
            if cycle == 0 and phase in ("step", "pull"):        # the fixed ramp through the first pull
                self._lean_share = lean
            else:
                self._lean_share = float(clip(
                    self._lean_share + env.dt * self.lift_lean_gain * (self.lift_balance - self.lift_lean_bal), 0.0, 1.5))
            lean = self._lean_share
        t0 = A_TARGETS.start
        for h_i in range(2):
            if phase == "stand":
                local = self._lift_ph0["mine"][h_i] + np.array([-self.lift_arm_in, 0.0, self.lift_arm_up])
            elif phase in ("step", "sink"):   # holding where they are, no pull
                local = (hands_w[h_i] - o) @ Rh
            else:
                p = hands_w[h_i] if phase == "pull" else self._lift_ph0["world"][h_i]
                local = (p - o) @ Rh + np.array([-self.lift_arm_in - (self.lift_pull_in * f if phase == "pull" else 0.0),
                                                 0.0, self.lift_arm_up])
            off = local - w.t_center[h_i] - w.target_offset[h_i]
            off[1] *= w.mirror_y[h_i]
            prior[t0 + 3 * h_i:t0 + 3 * h_i + 3] = np.clip(
                np.where(off >= 0, off / w.t_pos[h_i], off / w.t_neg[h_i]), -1.0, 1.0)
        if phase == "stand" and self.lift_hips_fwd:
            for f_i in range(2):
                off = self._lift_ph0["feet"][f_i] + np.array([-self.lift_hips_fwd * f, 0.0, 0.0])                     - w.t_center[2 + f_i] - w.target_offset[2 + f_i]
                off[1] *= w.mirror_y[2 + f_i]
                prior[t0 + 6 + 3 * f_i:t0 + 9 + 3 * f_i] = np.clip(
                    np.where(off >= 0, off / w.t_pos[2 + f_i], off / w.t_neg[2 + f_i]), -1.0, 1.0)
        prior[A_PELVIS] = self.lift_pitch * lean
        if self._lift_head0 is None:
            self._lift_head0 = w.targets_local[4].copy()
        off = self._lift_head0 + lean * np.array([-self.lift_lean_back, 0.0, 0.0]) - w.t_center[4] - w.target_offset[4]
        prior[t0 + 12:t0 + 15] = np.clip(np.where(off >= 0, off / w.t_pos[4], off / w.t_neg[4]), -1.0, 1.0)
        prior[A_EFFORT] = 1.0                              # hands, feet, head
        prior[A_GRIP] = 1.0
        return prior

    def _target_action(self, w, e: int, local: np.ndarray) -> np.ndarray:
        """The target action (3,) that puts effector `e`'s target at `local` (my heading frame)."""
        off = local - w.t_center[e] - w.target_offset[e]
        off[1] *= w.mirror_y[e]
        return np.clip(np.where(off >= 0, off / w.t_pos[e], off / w.t_neg[e]), -1.0, 1.0)

    def _plan_prior(self, env, a):
        """lift's plan (`lift_plan`, scripts/lift_lab.py's `Lift.action`): `t_gather` s sunk to `sink` with the hands
        on their belt, then over `lift_time` s the hands `rise` m up and `pull` m in toward me, my head `lean_back` m
        back, pelvis pitched to `pitch` and hips up to `height_end` (raw actions over base 1), then held; the feet held
        where they were. From the plan's own start (`_plan_start`: the lab's placement, the hands reaching for
        the plan's grip and closing after 0.2 s, its clock from the episode's start) or, from any other start,
        once both my hands hold their belt (None until then, its clock restarting once neither does).
        Every dim set: the rest held (hold_action)."""
        from ..wrestler import A_EFFORT, A_GRIP, A_PELVIS, A_TARGETS
        d, w = env.data, env.me
        k = self._plan_knobs(env)
        if k is None:
            self.lift_phase = ""
            return None
        body = int(env.model.geom_bodyid[env.opp.mawashi_geom])
        on = [g.active and g.body == body for g in w.grips[:2]]
        if not self._plan_start and not all(on):
            if not any(on):
                self._lift_t0 = None
            self.lift_phase = ""
            return None
        o, Rh, _ = w.heading(d)
        if self._lift_t0 is None:
            self._lift_t0 = 0.0 if self._plan_start else env.t
            self._plan_hands = None
            self._lift_head0 = w.targets_local[4].copy()
            self._plan_feet = w.targets_local[2:4].copy()
        if self._plan_hands is None and all(on):
            self._plan_hands = [d.site_xpos[w.site[e]].copy() for e in ("hand_l", "hand_r")]
        s = env.t - self._lift_t0
        lift = float(clip((s - k["t_gather"]) / k["lift_time"], 0.0, 1.0))
        self.lift_phase = "reach" if self._plan_hands is None else (
            "gather" if lift <= 0.0 else ("lift" if lift < 1.0 else "hold"))
        toward = o - d.xpos[env.opp.b["pelvis"]]
        toward[2] = 0.0
        toward /= max(float(norm(toward)), 1e-6)
        # every other dim held (the lab's hold_action): left to the policy (twist, gaze, the feet's turn), the
        # plan's A fell in 5 of 6 from the clinch, held 0 of 6 (2026-12-11, runs/probe/open/lift_plan_check.py)
        prior = w.hold_action().astype(np.float64)
        t0 = A_TARGETS.start
        hands = self._clinch_spots(env) if self._plan_hands is None else self._plan_hands
        for h in range(2):
            p = hands[h] + lift * (np.array([0.0, 0.0, k["rise"]]) + k["pull"] * toward)
            prior[t0 + 3 * h:t0 + 3 * h + 3] = self._target_action(w, h, (p - o) @ Rh)
        for f in range(2):               # (the feet held where they were, as the lab's hold_action holds them)
            prior[t0 + 6 + 3 * f:t0 + 9 + 3 * f] = self._target_action(w, 2 + f, self._plan_feet[f])
        prior[t0 + 12:t0 + 15] = self._target_action(w, 4, self._lift_head0 + lift * np.array([-k["lean_back"], 0.0, 0.0]))
        # (the lab's raw height actions are over base 1: the same heights over this episode's base)
        raw = k["sink"] + lift * (k["height_end"] - k["sink"])
        prior[A_HEIGHT] = height_action(1.0 + raw * HEIGHT_RANGE, float(w.height_base))
        prior[A_PELVIS] = k["pitch"] * lift
        prior[A_GAIT] = 0.0
        prior[A_EFFORT] = 1.0
        prior[A_GRIP] = 1.0 if (not self._plan_start or env.t > 0.2) else -1.0
        return prior

    def _plan_knobs(self, env) -> dict | None:
        """`lift_plan`'s knobs for this lifter (None: none for them, `lift_plan_wz`)."""
        from ..roster import POP, value_to_z
        if value_to_z(env.me.body.mass, POP.weight_kg) > self.lift_plan_wz:
            return None
        return self.lift_plan

    def _wrap_holds(self, env, u, f):
        """lift_wrap: each hold's anchor on their mawashi walked round their waist toward their back,
        `lift_wrap` x f rad from where it was caught (in their pelvis' frame)."""
        d, B = env.data, env.opp
        pb, Rb = d.xpos[B.b["pelvis"]], d.xmat[B.b["pelvis"]].reshape(3, 3)
        if getattr(self, "_wrap0", None) is None or self._wrap0[0] != self._lift_t0:
            rel = []
            for g in env.me.grips[:2]:
                p_a = d.xpos[g.body] + d.xmat[g.body].reshape(3, 3) @ g.local
                rel.append(Rb.T @ (p_a - pb))
            self._wrap0 = (self._lift_t0, rel)
        front = Rb.T @ np.array([-u[0], -u[1], 0.0])          # toward me, in their frame
        for g, r0 in zip(env.me.grips[:2], self._wrap0[1]):
            side = 1.0 if (front[0] * r0[1] - front[1] * r0[0]) >= 0.0 else -1.0   # away from their front
            a = side * self.lift_wrap * f
            c, s_ = np.cos(a), np.sin(a)
            r = np.array([c * r0[0] - s_ * r0[1], s_ * r0[0] + c * r0[1], r0[2]])
            p = pb + Rb @ r
            g.local = d.xmat[g.body].reshape(3, 3).T @ (p - d.xpos[g.body])

    def _close_start(self, env, rng, back: float = 0.0):
        """The close start (see `lift_close_gap`): the pair moved belly to belly along the
        line between them, `lift_close_gap` m between their trunks' fronts; `back` (0..1) of the
        way from there to where they stood (`lift_apart`), standing."""
        A, B, d, m = env.me, env.opp, env.data, env.model
        pa, pb = d.xpos[A.b["pelvis"]][:2].copy(), d.xpos[B.b["pelvis"]][:2].copy()
        u = pb - pa
        was = float(norm(u))
        u /= max(was, 1e-6)
        mid = 0.5 * (pa + pb)
        yaw = float(np.arctan2(u[1], u[0]))

        def place(sep):
            A.set_pose(d, xy=mid - 0.5 * sep * u, yaw=yaw)
            B.set_pose(d, xy=mid + 0.5 * sep * u, yaw=yaw + np.pi)
            mujoco.mj_forward(m, d)
            mujoco.mj_subtreeVel(m, d)

        place(1.5)          # (apart, to measure the fronts)
        k = self._plan_knobs(env) if (self.lift_plan and self.ep_type == "lift") else None
        if k is None:
            close = self._front(env, A, u) + self._front(env, B, -u) + float(rng.uniform(*self.lift_close_gap))
        else:               # (the lift lab's placement: its gap between the belts)
            close = float(m.geom_size[A.mawashi_geom][0] + m.geom_size[B.mawashi_geom][0]) + float(k["gap"])
        self._lift_close = close
        place(close + back * max(was - close, 0.0))
        self.tracker = type(self.tracker)(env, self.slot or "own", yank=self.pull_yank, gamma=self.gamma,
                                          legs=self.ep_type in self.legs_types, free_lean=self._free_lean())

    @staticmethod
    def _front(env, w, v) -> float:
        """How far w's trunk (belt, belly, chest) reaches in front of its pelvis along v (world xy), m."""
        d, m = env.data, env.model
        p = d.xpos[w.b["pelvis"]][:2]
        return max(float((d.geom_xpos[g][:2] - p) @ v) + float(m.geom_size[g][0])
                   for g in (w.mawashi_geom, m.geom(w.p + "abdomen").id, m.geom(w.p + "chest").id))

    def _lift_command(self, env):
        """`lift_cmd`: carry's commands for a lift episode (cmd_world). Until B is lifted, pickup's: the goal where the
        clinch puts me (B's pelvis the clinch's distance toward me), facing B. Then (`_lift_switch`) its drop episode's."""
        d, A, B = env.data, env.me, env.opp
        pa, pb = d.xpos[A.b["pelvis"]][:2].copy(), d.xpos[B.b["pelvis"]][:2].copy()
        u = pb - pa
        u /= max(float(norm(u)), 1e-6)
        dist = self._lift_close
        if dist is None:            # (no close start: the walk-in; the clinch's distance at the gaps' middle)
            dist = self._front(env, A, u) + self._front(env, B, -u) + 0.5 * sum(self.lift_close_gap)
        self._lift_goal = pb - dist * u
        self._lift_spot, self._lift_let = None, False
        self.cmd_world = {"goal": self._lift_goal.copy(), "face_yaw": float(np.arctan2(u[1], u[0]))}

    def _lift_switch(self, env):
        """(`lift_cmd`) B lifted (the tracker's air time at `lift_win_air`, what a win needs): carry's drop command from
        here, the goal `Carry.goal_past` m past the release spot, which lies `Carry.edge_in` m inside the bales on the
        ray from my pelvis through B's now; facing B now."""
        from .carry import Carry
        if self._lift_spot is not None or self._lift_goal is None or self.tracker.t_air < self.lift_win_air:
            return
        d, A, B = env.data, env.me, env.opp
        pa, pb = d.xpos[A.b["pelvis"]][:2].copy(), d.xpos[B.b["pelvis"]][:2].copy()
        u = pb - pa
        u /= max(float(norm(u)), 1e-6)
        R = env.cfg.ring_radius - Carry.edge_in
        b_ = float(pa @ u)
        s = max(-b_ + float(np.sqrt(max(b_ * b_ - (float(pa @ pa) - R * R), 0.0))), 0.0)
        self._lift_spot, self._lift_R = pa + s * u, R
        self._lift_goal = self._lift_spot + Carry.goal_past * u
        self.cmd_world = {"goal": self._lift_goal.copy(), "face_yaw": float(np.arctan2(u[1], u[0]))}

    def _lift_release(self, env) -> bool:
        """(`lift_cmd`, once switched) carry's release: at the spot (within `Carry.drop_r`), or anywhere at the edge
        (my pelvis within drop_r of the spot's circle) within `Carry.out_r` of it. Latches; clears the goal (the let-go
        cue)."""
        from .carry import Carry
        self._lift_switch(env)
        if self._lift_spot is None or self._lift_let:
            return self._lift_let
        p = env.data.xpos[env.me.b["pelvis"]][:2]
        dist = float(norm(p - self._lift_spot))
        if dist <= Carry.drop_r or (dist <= Carry.out_r and float(norm(p)) >= self._lift_R - Carry.drop_r):
            self._lift_let = True
            self.cmd_world.pop("goal", None)
        return self._lift_let

    def goal_spot(self, env):
        return self._lift_goal if self.ep_type == "lift" and self._lift_goal is not None else super().goal_spot(env)

    def _hand_spots(self, env) -> np.ndarray:
        """lift (`lift_spot`): carry's grip, round each end cap of their belt (carry.belt_spots), the hands' centres
        a hand's radius off it less `hand_press`, left hand on my left. Else Drills'."""
        if self.ep_type != "lift" or self.lift_spot is None:
            return super()._hand_spots(env)
        from .carry import belt_spots
        d, m, A = env.data, env.model, env.me
        th, ph = np.radians(self.lift_spot[0]), np.radians(self.lift_spot[1])
        out = belt_spots(env, th, ph, float(m.geom_size[A.hand_geoms[0]][0]) - self.hand_press)
        t = _toward(env, 0, d.geom_xpos[env.opp.mawashi_geom])
        left = np.array([-t[1], t[0]])
        return out if float((out[0] - out[1])[:2] @ left) >= 0.0 else out[::-1]

    def _lifted(self) -> bool:
        return self.ep_type == "lift" and self.tracker.t_air >= self.lift_win_air

    def _drop_up(self, env) -> bool:
        """(lift's drop) A still up: hips over lift_drop_hip x standing, trunk within lift_drop_lean deg."""
        d, w = env.data, env.me
        ch = d.xpos[w.b["chest"]] - d.xpos[w.b["pelvis"]]
        lean = float(np.degrees(np.arccos(clip(ch[2] / max(float(norm(ch)), 1e-9), -1.0, 1.0))))
        hip = float(d.xpos[w.b["pelvis"]][2]) / pelvis_height(w.k, w.mods)
        return hip >= self.lift_drop_hip and lean <= self.lift_drop_lean

    def _b_gone(self, env) -> bool:
        """(lift's drop) B lifted (`_b_lifted`) and past recovering: their own capture point more than
        lift_drop_gone m behind their own feet, away from me."""
        if not self._b_lifted():
            return False
        d, m, A, B = env.data, env.model, env.me, env.opp
        cb, vb = d.subtree_com[B.b["pelvis"]], d.subtree_linvel[B.b["pelvis"]]
        u = (cb - d.subtree_com[A.b["pelvis"]])[:2]
        u = u / max(float(norm(u)), 1e-6)
        back, floor = -1e9, 1e9
        for g in B.foot_geoms:
            g = int(g)
            c, R, h = d.geom_xpos[g], d.geom_xmat[g].reshape(3, 3), m.geom_size[g]
            floor = min(floor, float(c[2]) - 0.03)
            for sx in (-1.0, 1.0):
                for sy in (-1.0, 1.0):
                    back = max(back, float((c + R @ np.array([sx * h[0], sy * h[1], 0.0]))[:2] @ u))
        om = np.sqrt(9.81 / max(float(cb[2]) - floor, 0.3))
        return float((cb[:2] + vb[:2] / om) @ u) - back > self.lift_drop_gone

    def _fits(self, kim, feats) -> bool:
        if self.ep_type == "lift":       # (see `lift_win_air`, `lift_win_rise`)
            t = self.tracker
            raised = t.t_risen is not None and self._now - t.t_risen <= self.lift_win_within
            return t.t_air >= self.lift_win_air or raised
        return super()._fits(kim, feats)

    def _stalled(self, env) -> bool:
        """lift: held on their mawashi `lift_stall_after` s without raising them further (`lift_stall_after`),
        or never held it in twice that from the start. Holding them up counts as raising (`lift_up_pause`)."""
        if self.ep_type != "lift" or self.lift_stall_after <= 0.0:
            return super()._stalled(env)
        t = self.tracker
        if self.lift_up_pause and getattr(t, "_off_run", 0.0) > 0.0:
            self._up_t = env.t
        first = t.t_first_belt
        if first is None:
            return super()._stalled(env) or env.t > 2.0 * self.lift_stall_after
        since = max(first, t.t_rise_gain if t.t_rise_gain is not None else -1.0)
        if self._caught_t is not None:
            since = max(since, self._caught_t)
        if self._up_t is not None:
            since = max(since, self._up_t)
        return env.t - since > self.lift_stall_after

    def _clinch_spots(self, env) -> np.ndarray:
        """(2, 3) world: where the clinch puts my hands: the lift plan's grip (`lift_plan`'s grip_y, grip_wrap,
        grip_z on their belt, scripts/lift_lab.py's spot) when this lifter has one, else `_hand_spots`."""
        k = self._plan_knobs(env) if self.lift_plan else None
        if k is None:
            return self._hand_spots(env)
        d, m, B = env.data, env.model, env.opp
        g = int(B.mawashi_geom)
        rad, half = float(m.geom_size[g][0]), float(m.geom_size[g][1])
        pb, Rb = d.xpos[B.b["pelvis"]], d.xmat[B.b["pelvis"]].reshape(3, 3)
        w = k["grip_wrap"]
        return np.array([pb + Rb @ np.array([0.85 * rad * np.cos(w), -s * (k["grip_y"] * half + 0.85 * rad * np.sin(w)),
                                             -0.02 + k["grip_z"]]) for s in (1.0, -1.0)])

    def opponent_action(self, env):
        """Drills' dummy, or in lift episodes the statue (`lift_active`): its pose held, hands open; with its legs
        on (`lift_legs`) everything but the arms the standing dummy's."""
        if self._lift_statue:
            from ..wrestler import A_GRIP
            a = env.opp.hold_action()
            a[A_GRIP] = -1.0
            if self._legs_on():
                from ..env import _pad_action
                p = _pad_action(super().opponent_action(env))    # (an older dummy's shorter action, padded as env does)
                keep = self._arm_dims()
                a = np.where(keep, a, p)
            return a
        return super().opponent_action(env)

    _ARMS = None

    @classmethod
    def _arm_dims(cls) -> np.ndarray:
        """(N_ACTIONS,) bool: B's arm dims (hand targets, the hands' efforts, grips, elbow swivels)."""
        if cls._ARMS is None:
            from ..wrestler import A_EFFORT, A_GRIP, A_SWIVEL, A_TARGETS, N_ACTIONS
            k = np.zeros(N_ACTIONS, dtype=bool)
            k[A_TARGETS.start:A_TARGETS.start + 6] = True        # hand_l, hand_r (body.EFFECTORS)
            k[A_EFFORT.start:A_EFFORT.start + 2] = True
            k[A_GRIP] = True
            k[A_SWIVEL] = True
            cls._ARMS = k
        return cls._ARMS

    def _lighten(self, env):
        """`lift_b_weight`: each of B's bodies pushed up by (1 - K) x its weight, at its centre of mass."""
        d, m, B = env.data, env.model, env.opp
        ids = self._b_ids
        if ids is None:
            root = m.body_rootid[B.b["pelvis"]]
            ids = self._b_ids = [i for i in range(m.nbody) if m.body_rootid[i] == root and m.body_mass[i] > 0]
        up = (1.0 - float(clip(self.lift_b_weight, 0.0, 1.0))) * 9.81
        self._lighten_now = up * float(sum(m.body_mass[b] for b in ids))
        for b in ids:
            mujoco.mj_applyFT(m, d, np.array([0.0, 0.0, up * float(m.body_mass[b])]), np.zeros(3), d.xipos[b].copy(), b,
                              d.qfrc_applied)

    def _b_lifted(self) -> bool:
        """B has been lifted this episode (the tracker's `t_risen`, or any time held off the clay, `t_air`)."""
        t = self.tracker
        return getattr(t, "t_risen", None) is not None or getattr(t, "t_air", 0.0) > 0.0

    def _legs_on(self) -> bool:
        """The statue's legs are the dummy's now (`lift_legs`, `lift_legs_from`)."""
        return self._lift_legs and (self.lift_legs_from == "start" or self._b_lifted())

    def _watch_catch(self, env):
        """`lift_legs`: B set off their feet (under `lift_catch_off` of their weight on them) and back to
        `lift_catch_on`: caught. Restarts the stall clock and the rise the tracker counts gains from."""
        if not self._legs_on():
            return
        from ..strategies import ground_force
        B = env.opp
        mg = max(B.body.mass * 9.81 - self._lighten_now, 1e-6)      # (the weight they have: `_lighten`)
        on = ground_force(env, set(int(g) for g in B.foot_geoms)) / mg
        if on < self.lift_catch_off:
            body = int(env.model.geom_bodyid[B.mawashi_geom])
            if any(g.active and g.body == body for g in env.me.grips):     # (held up by me: not a fall)
                self._off_t += env.model.opt.timestep
                self._b_off = self._b_off or self._off_t >= self.lift_catch_dwell
        elif on >= self.lift_catch_on:
            self._off_t = 0.0
        if self._b_off and on >= self.lift_catch_on:
            self._b_off, self._caught_t = False, env.t
            self._catches += 1
            t = self.tracker
            z0 = getattr(t, "_z_com0", None)
            if z0 is not None:
                t._rise_gained = float(env.data.subtree_com[B.b["pelvis"]][2]) - z0

    def size_b(self, env, a0, rng):
        """(SumoEnv.reset, `lift_size`) B's candidate bodies for a lift episode, sized against mine (a0), or None."""
        kind = self.pending_type or self.force_type
        if kind != "lift" or self.lift_size is None:
            return None
        from .. import roster
        k = float(clip(self.lift_size, 0.0, 1.0))
        rh = [lo + k * (hi - lo) for lo, hi in zip(*self.lift_size_h)]
        rw = [lo + k * (hi - lo) for lo, hi in zip(*self.lift_size_w)]
        out = []
        for _ in range(self.lift_size_tries):
            h = a0.body.height * float(rng.uniform(*rh))
            kg = a0.body.mass * float(rng.uniform(*rw))
            out.append(roster.size_athlete(roster.value_to_z(100.0 * h, roster.POP.height_cm),
                                           roster.value_to_z(kg, roster.POP.weight_kg), name="b_lift"))
        return out

    def reach_miss(self, env) -> float:
        """(SumoEnv.reset) How far (m) my hands miss lift's spot in carry's start for this pair (`_carry_place`)."""
        return self._carry_place(env, np.zeros(2), 0.0)[0]

    def _carry_place(self, env, c, yaw) -> tuple[float, float]:
        """Carry's pickup start (Carry._tilt_build at low 1) for this pair, me at c facing yaw: carry's thetas in turn
        until the hands' miss is within the start's own tolerance, else the least; (miss m, theta deg) of the one kept."""
        from .carry import Carry
        if self._poser is None:
            self._poser = Carry()
        cs, m = self._poser, env.model
        cs._w, cs._clear = 1.0, 0.0
        cs._mb = float(sum(m.body_mass[b] for b in env.opp.body_ids))
        best, th = None, None
        for th in Carry.TILT_THETAS:
            got = cs._tilt_build(env, c, yaw, th, 0.0, 1.0)
            if best is None or got["miss"] < best[0]:
                best = (got["miss"], th)
            if got["miss"] <= cs.tilt_tol:
                break
        if best[1] != th:
            cs._tilt_build(env, c, yaw, best[1], 0.0, 1.0)
        return best

    def _hands_back_start(self, env, rng, v):
        """lift's start under `lift_hands_back`: `lift_apart` v up to `lift_hands_split` the clinch with my hands
        drawn back from the spots, the rest of the way the pair drawn apart toward the episode's own start."""
        split = float(self.lift_hands_split)
        if v < split:
            self._close_start(env, rng, back=0.0)
            self._clinch(env)
            if v > 0.0:
                self._hands_back(env, 0.5 - 0.5 * np.cos(np.pi * v / split))
        elif v < 1.0:
            self._close_start(env, rng, back=(v - split) / max(1.0 - split, 1e-9))

    def _misgrip(self, env, rng):
        """The regrip's clinch start (`lift_regrip_clinch`): each hand moved onto a wrong spot on their belt (see
        `lift_misgrip_th`), my arms posed there by my IK, latched where the hand reaches the belt; one hand may keep its
        spot (`lift_misgrip_one`)."""
        from .carry import belt_spots
        A, B, d, m = env.me, env.opp, env.data, env.model
        good = self._hand_spots(env)
        keep = int(rng.integers(2)) if rng.random() < float(self.lift_misgrip_one) else -1
        off = float(m.geom_size[A.hand_geoms[0]][0]) - self.hand_press
        pts = good.copy()
        for h in range(2):
            if h == keep:
                continue
            best = None
            for _ in range(12):
                th = np.radians(rng.uniform(*self.lift_misgrip_th))
                ph = np.radians(rng.uniform(*self.lift_misgrip_ph))
                cand = belt_spots(env, th, ph, off)
                p = cand[int(np.argmin(np.linalg.norm(cand - good[h], axis=1)))]
                dist = float(norm(p - good[h]))
                if best is None or dist > best[0]:
                    best = (dist, p)
                if dist >= self.lift_misgrip_min:
                    break
            pts[h] = best[1]
        for h in range(2):
            A.grips[h].reset()
        o, Rh, _ = A.heading(d)
        A.targets_local[:2] = (pts - o) @ Rh
        for _ in range(30):
            A.plan(d)
        arms = [i for i, n in enumerate(A.joint_names) if n.startswith(("shoulder_", "elbow_"))]
        r = A.root_q
        xy, quat = d.qpos[r:r + 2].copy(), d.qpos[r + 3:r + 7].copy()
        q = d.qpos[A.qadr].copy()
        q[arms] = A.q_des[arms]
        pose = dict(zip(A.joint_names, q))
        if A.g_qadr is not None:
            from .. import girdle
            for i, sd in enumerate("lr"):
                for j, gn in enumerate(girdle.NAMES):
                    pose[f"{gn}_{sd}"] = float(A.girdle_des[i][j])
        pitch = A.pelvis_pitch
        A.set_pose(d, pose, xy=xy, quat=quat)
        A.pelvis_pitch = pitch
        mujoco.mj_forward(m, d)
        g = int(B.mawashi_geom)
        body = int(m.geom_bodyid[g])
        for h in range(2):
            if A._hand_off(d, h, body, 0.05) <= 0.03:
                A.latch(d, h, env.grippable[0][g])

    def _hands_back(self, env, f):
        """The clinch (`_clinch`, carry's start) with my hands `f` (0..1) of the way back along their path from the
        spots: out from each spot `lift_hands_out` m along the belt's level normal, then to where the hand rests
        (its neutral pose's place beside my pelvis), my arms posed there by my IK, no holds; their arms blended as far
        from carry's raised pose toward their standing one (`Wrestler.q_nom`)."""
        A, B, d, m = env.me, env.opp, env.data, env.model
        for h in range(2):
            A.grips[h].reset()
        o, Rh, _ = A.heading(d)
        c = d.geom_xpos[B.mawashi_geom].copy()
        pel = d.xpos[A.b["pelvis"]]
        pts = np.zeros((2, 3))
        fb = 0.0
        for h in range(2):
            p0 = d.site_xpos[A.site["hand_l" if h == 0 else "hand_r"]].copy()
            n = p0 - c
            n[2] = 0.0
            n /= max(float(norm(n)), 1e-9)
            p1 = p0 + self.lift_hands_out * n
            p2 = pel + Rh @ A.t_center[h]
            l1, l2 = float(norm(p1 - p0)), float(norm(p2 - p1))
            s_ = f * (l1 + l2) if self.lift_hands_m is None else min(float(self.lift_hands_m), l1 + l2)
            fb += 0.5 * s_ / max(l1 + l2, 1e-9)
            pts[h] = p0 + (p1 - p0) * min(s_ / max(l1, 1e-9), 1.0) if s_ <= l1 else \
                p1 + (p2 - p1) * min((s_ - l1) / max(l2, 1e-9), 1.0)
        A.targets_local[:2] = (pts - o) @ Rh
        for _ in range(30):
            A.plan(d)
        arms = [i for i, n in enumerate(A.joint_names) if n.startswith(("shoulder_", "elbow_"))]
        r = A.root_q
        xy, quat = d.qpos[r:r + 2].copy(), d.qpos[r + 3:r + 7].copy()
        q = d.qpos[A.qadr].copy()
        q[arms] = A.q_des[arms]
        pose = dict(zip(A.joint_names, q))
        if A.g_qadr is not None:
            from .. import girdle
            for i, sd in enumerate("lr"):
                for j, gn in enumerate(girdle.NAMES):
                    pose[f"{gn}_{sd}"] = float(A.girdle_des[i][j])
        pitch = A.pelvis_pitch
        A.set_pose(d, pose, xy=xy, quat=quat)
        A.pelvis_pitch = pitch
        rb = B.root_q
        bxy, bquat = d.qpos[rb:rb + 2].copy(), d.qpos[rb + 3:rb + 7].copy()
        qb = d.qpos[B.qadr].copy()
        barms = [i for i, n in enumerate(B.joint_names) if n.startswith(("shoulder_", "elbow_"))]
        qb[barms] = (1.0 - fb) * qb[barms] + fb * B.q_nom[barms]
        bpitch = B.pelvis_pitch
        B.set_pose(d, dict(zip(B.joint_names, qb)), xy=bxy, quat=bquat)
        B.pelvis_pitch = bpitch
        mujoco.mj_forward(m, d)

    def _clinch(self, env):
        """The clinch (`lift_apart` 0): carry's start (`lift_carry_start`, `_carry_place`), else from the close start
        my arms posed by my own IK with the hands at their belt's sides (`_hand_spots`); each hand within reach of the
        belt latched onto it."""
        A, d, m = env.me, env.data, env.model
        if self.lift_carry_start and self.ep_type == "lift" and not self.lift_plan:
            pa, pb = d.xpos[A.b["pelvis"]][:2].copy(), d.xpos[env.opp.b["pelvis"]][:2]
            u = pb - pa
            self._carry_place(env, pa, float(np.arctan2(u[1], u[0])))
            self._lift_close = float(norm(d.xpos[env.opp.b["pelvis"]][:2] - d.xpos[A.b["pelvis"]][:2]))
            g = int(env.opp.mawashi_geom)
            body = int(m.geom_bodyid[g])
            for h in range(2):
                A.grips[h].reset()
                if A._hand_off(d, h, body, 0.05) <= 0.03:
                    A.latch(d, h, env.grippable[0][g])
            self.tracker = type(self.tracker)(env, self.slot or "own", yank=self.pull_yank, gamma=self.gamma,
                                              legs=self.ep_type in self.legs_types, free_lean=self._free_lean())
            return
        o, Rh, _ = A.heading(d)
        spots = (self._clinch_spots(env) - o) @ Rh
        A.targets_local[:2] = spots
        A.plan(d)                        # (A.shoulder, A.arm_reach)
        # a spot past the arm's reach (big bellies hold the belt's sides ~1 m from my shoulders) goes to
        # the belt's surface nearest that shoulder, the hand just outside it
        g = int(env.opp.mawashi_geom)
        c, axis = d.geom_xpos[g], d.geom_xmat[g].reshape(3, 3)[:, 2]
        half, rad = float(m.geom_size[g][1]), float(m.geom_size[g][0])
        hand_r = float(m.geom_size[A.hand_geoms[0]][0])
        for h in range(2):
            if norm(spots[h] - A.shoulder[h]) <= 0.95 * A.arm_reach[h]:
                continue
            sw = o + Rh @ A.shoulder[h]
            q = c + float(clip((sw - c) @ axis, -half, half)) * axis
            v = (sw - q) / max(float(norm(sw - q)), 1e-6)
            A.targets_local[h] = (q + (rad + hand_r) * v - o) @ Rh
        for _ in range(30):
            A.plan(d)
        r = A.root_q
        quat = d.qpos[r + 3:r + 7].copy()
        A.set_pose(d, dict(zip(A.joint_names, A.q_des)), xy=d.qpos[r:r + 2].copy(), quat=quat)
        mujoco.mj_forward(m, d)
        body = int(m.geom_bodyid[g])
        for h in range(2):
            if A._hand_off(d, h, body, 0.05) <= 0.03:
                A.latch(d, h, env.grippable[0][g])

    def perturb(self, env, dt):
        """The lift assist (`lift_assist`): each of my holds on B lifts them K x as much
        again, at its anchor (a hold pulls B by minus its force on my hand). And the brace
        (`_brace`) in helped lift episodes and against the statue."""
        super().perturb(env, dt)
        self._assist_now = 0.0
        self._lighten_now = 0.0
        self._brace_now = None
        if self._pull_k > 0.0:
            self._pull_help(env)
        if self.ep_type == "strike" and self.strike_brace > 0.0:
            k = self._strike_brace_window(env)
            if k > 0.0:
                self._brace(env, self.strike_brace * k, lean_range=self.strike_brace_lean, cap=self.strike_brace_max)
                self._anchor(env, self.strike_brace * k)
        if self.ep_type == "lift" and self.lift_regrip and self.lift_regrip_brace and not self._b_lifted() \
                and not self._regrip_set(env):
            self._brace(env, 1.0, lean_range=self.strike_brace_lean, cap=self.strike_brace_max, spread=True)
            self._anchor(env, 1.0)
            if self.lift_yaw_anchor > 0.0:
                self._yaw_hold(env)
        if self.ep_type == "lift" and self._lift_statue and not self._helped and self.lift_braced:
            self._brace(env)
        if self.ep_type == "lift" and self._lift_statue and self.lift_anchor > 0.0:
            self._lift_anchor(env)
        if self._lift_legs:
            self._watch_catch(env)
        if self.ep_type == "lift" and self.lift_b_weight < 1.0:
            self._lighten(env)
        if not (self.ep_type == "lift" and self._helped):
            return
        d, m, A, B = env.data, env.model, env.me, env.opp
        if self.lift_braced:
            self._brace(env)             # (the brace: helped lift, whatever the assist; until 2026-12-08 it
                                         # ran only with the assist on, so lift_assist 0 dropped it too)
        self.lift_lean_now = 0.0
        if self.lift_lean_in > 0.0 and self.lift_phase:
            self._lean_in(env)
        if self._assist_k <= 0.0:
            return
        k = self._assist_k * self._gate(env)
        if k <= 0.0:
            return
        holds = [g for g in A.grips if g.active and g.body in B.body_ids]
        ups = [-k * float(g.force[2]) if g.force[2] < 0.0 else 0.0 for g in holds]
        if sum(ups) <= 0.0:
            return
        for g, up in zip(holds, ups):
            if up > 0.0:
                p_a = d.xpos[g.body] + d.xmat[g.body].reshape(3, 3) @ g.local
                self._assist_now += up
                mujoco.mj_applyFT(m, d, np.array([0.0, 0.0, up]), np.zeros(3),
                                  p_a, g.body, d.qfrc_applied)

    def _pull_help(self, env):
        """The pull assist (`pull_assist`, helped `yank_types` episodes): each hold's horizontal pull on B toward
        me, K x again at its anchor."""
        self._pull_now = 0.0
        self._pull_hand = [0.0, 0.0]
        d, m, A, B = env.data, env.model, env.me, env.opp
        u = d.xpos[A.b["pelvis"]][:2] - d.xpos[B.b["pelvis"]][:2]
        u = u / max(float(norm(u)), 1e-6)
        for i, g in enumerate(A.grips):
            if not (g.active and g.body in B.body_ids):
                continue
            pull = -float(g.force[:2] @ u)
            if pull <= 0.0:
                continue
            f = self._pull_k * pull
            self._pull_now += f
            if i < 2:
                self._pull_hand[i] = f
            p_a = d.xpos[g.body] + d.xmat[g.body].reshape(3, 3) @ g.local
            mujoco.mj_applyFT(m, d, np.array([f * u[0], f * u[1], 0.0]), np.zeros(3), p_a, g.body,
                              d.qfrc_applied)

    def _lean_in(self, env):
        """B's lean-in (see `lift_lean_in`): a horizontal push at their centre of mass holding their
        lean toward me at `lift_lean_target`, damped, capped, fading as I tip back."""
        d, m, A, B = env.data, env.model, env.me, env.opp
        pb = B.b["pelvis"]
        c, v = d.subtree_com[pb], d.subtree_linvel[pb]
        feet = 0.5 * (d.geom_xpos[int(B.foot_geoms[0])] + d.geom_xpos[int(B.foot_geoms[1])])
        u = d.subtree_com[A.b["pelvis"]][:2] - feet[:2]
        u = u / max(float(norm(u)), 1e-6)
        h = max(float(c[2] - feet[2]), 0.3)
        lean = float(np.arctan2(float((c[:2] - feet[:2]) @ u), h))
        rate = float(v[:2] @ u) / h
        self.b_lean = lean
        w = float(sum(m.body_mass[b] for b in B.body_ids)) * 9.81
        from ..strategies import ground_force
        on_feet = ground_force(env, set(np.asarray(B.geoms).tolist())) / w
        self._air_t = self._air_t + env.model.opt.timestep if on_feet <= 0.0 else 0.0
        if self._air_t >= self.lift_lean_off[0] or abs(lean) > self.lift_lean_off[1]:
            self._lean_off, self._lean_ok_t = True, 0.0
        elif self._lean_off:
            ok = on_feet >= self.lift_lean_rearm[0] and abs(lean) < self.lift_lean_rearm[1]
            self._lean_ok_t = self._lean_ok_t + env.model.opt.timestep if ok else 0.0
            if self._lean_ok_t >= self.lift_lean_rearm[2]:
                self._lean_off = False
        if self._lean_off:
            return
        k = self.lift_lean_k * ((self.lift_lean_target - lean) - self.lift_lean_d * rate)
        k = float(clip(k, -self.lift_lean_in, self.lift_lean_in))
        if k > 0.0:
            lo, hi = self.lift_lean_guard
            back = -float(getattr(self, "lift_balance", 0.0))            # my capture point behind my feet, m
            k *= float(clip((hi - back) / (hi - lo), 0.0, 1.0))
        self.lift_lean_now = k * w
        mujoco.mj_applyFT(m, d, np.array([k * w * u[0], k * w * u[1], 0.0]), np.zeros(3), c.copy(), pb,
                          d.qfrc_applied)

    def _brace(self, env, level: float | None = None, lean_range: tuple | None = None, cap: float | None = None,
               spread: bool | None = None):
        """B's brace (see `lift_brace`): a righting torque on B's pelvis once their centre of
        mass leans past `lift_brace_band` from their feet's midpoint, only while their feet
        bear weight and the lean is moderate, capped (`lift_brace_load`, `_lean`, `_max`).
        `level`, `lean_range`, `cap` (strike's) in place of lift's level and window, lean range, cap.
        Lift's (no `level`) is off for good once B has been lifted (the tracker's `t_risen`, or any time held off
        the clay, `t_air`), as `_lift_anchor`: a B set down again, on their feet or on the bales (ground too), and
        falling back is the lift's point, not a lean to right (2026-12-16: the brace re-armed as B landed on the bales
        leaning back ~20-30 deg and pushed them into A at ~1 x M g m until A's knee went down,
        replays/saved_drills_advanced_lift_fail_20261216_234041.json)."""
        k = self.lift_brace * (self._brace_level() * self._brace_window(env) if level is None else level)
        if k <= 0.0:
            return
        if level is None and (self._b_lifted() or (self._lift_legs and self.lift_legs_from == "start")):
            return                       # (lifted, or the statue's legs stand on their own: `lift_legs`)
        self._brace_now = (k / self.lift_brace, 0.0, None)     # armed; what it pushes, below
        d, m, B = env.data, env.model, env.opp
        from ..strategies import ground_force
        mg = B.body.mass * 9.81
        on_feet = ground_force(env, set(int(g) for g in B.foot_geoms)) / mg
        k *= float(clip(on_feet / self.lift_brace_load, 0.0, 1.0))
        if k <= 0.0:
            return
        pelvis = B.b["pelvis"]
        c = d.subtree_com[pelvis]
        f = 0.5 * (d.geom_xpos[int(B.foot_geoms[0])] + d.geom_xpos[int(B.foot_geoms[1])])
        r = c - f
        h = float(norm(r))
        axis = cross(r, (0.0, 0.0, 1.0))      # horizontal; a torque along it rights the lean
        s = float(norm(axis))
        if h < 1e-6 or s < 1e-9:
            return
        n = axis / s
        lean = float(np.arctan2(s / h, r[2] / h))
        v = d.subtree_linvel[pelvis]
        rate = float(np.dot(cross(r, v), -n)) / (h * h)   # rad/s the lean is growing
        over = lean - self.lift_brace_band
        if over <= 0.0 and rate <= 0.0:
            return
        lo, hi = lean_range if lean_range is not None else self.lift_brace_lean
        k *= float(clip((hi - lean) / (hi - lo), 0.0, 1.0))
        top = (cap if cap is not None else self.lift_brace_max) * mg
        tq = min(k * mg * (max(over, 0.0) + self.lift_brace_damp * rate), top)
        if tq <= 0.0:
            return
        self._brace_now = (self._brace_now[0], tq / top, n)
        if spread is None:
            spread = self.brace_spread and not (self.ep_type == "lift" and not self.lift_brace_spread)
        if not spread:
            mujoco.mj_applyFT(m, d, np.zeros(3), tq * n, d.xipos[pelvis], pelvis, d.qfrc_applied)
            return
        # spread (`brace_spread`): the same torque about the feet as forces on every one of B's bodies,
        # each m_i (n x r_i), r_i from the feet: a rigid tip of the whole body back, nothing for the pelvis to whip
        ids = self._brace_ids
        if ids is None:
            root = m.body_rootid[pelvis]
            ids = self._brace_ids = np.array([i for i in range(m.nbody) if m.body_rootid[i] == root and m.body_mass[i] > 0])
        r = d.xipos[ids] - f
        mass = m.body_mass[ids]
        lever = float(np.sum(mass * (np.einsum("ij,ij->i", r, r) - (r @ n) ** 2)))
        if lever <= 1e-9:
            return
        forces = (tq / lever) * mass[:, None] * np.cross(n, r)
        for i, b in enumerate(ids):
            mujoco.mj_applyFT(m, d, forces[i], np.zeros(3), d.xipos[b], int(b), d.qfrc_applied)

    def _anchor(self, env, level: float):
        """strike's anchor (see `strike_anchor`): a capped, damped horizontal spring on B's pelvis
        toward where it stood at the start, past `strike_anchor_slack` m."""
        d, m, B = env.data, env.model, env.opp
        pelvis = B.b["pelvis"]
        if self._anchor_at is None:
            self._anchor_at = d.xipos[pelvis][:2].copy()
        off = d.xipos[pelvis][:2] - self._anchor_at
        dist = float(norm(off))
        v = d.subtree_linvel[pelvis][:2]
        if dist <= self.strike_anchor_slack:
            return
        u = off / dist
        mg = B.body.mass * 9.81
        f = level * self.strike_anchor * mg * ((dist - self.strike_anchor_slack) + self.lift_brace_damp * max(float(v @ u), 0.0))
        f = min(f, self.strike_anchor_max * mg)
        if f <= 0.0:
            return
        mujoco.mj_applyFT(m, d, np.array([-u[0] * f, -u[1] * f, 0.0]), np.zeros(3), d.xipos[pelvis], pelvis, d.qfrc_applied)

    def _yaw_hold(self, env):
        """lift's regrip (`lift_yaw_anchor`): a capped, damped torque about the vertical on B's pelvis toward its
        heading at the start, past `lift_yaw_slack` rad."""
        d, m, B = env.data, env.model, env.opp
        pelvis = B.b["pelvis"]
        f = d.xmat[pelvis].reshape(3, 3)[:2, 0]
        yaw = float(np.arctan2(f[1], f[0]))
        if self._yaw_at is None:
            self._yaw_at = yaw
        err = float((yaw - self._yaw_at + np.pi) % (2.0 * np.pi) - np.pi)
        if abs(err) <= self.lift_yaw_slack:
            return
        s = np.sign(err)
        w = float(d.cvel[pelvis][2])     # (angular z, world)
        mg = B.body.mass * 9.81
        tq = self.lift_yaw_anchor * mg * ((abs(err) - self.lift_yaw_slack) + self.lift_yaw_damp * max(w * s, 0.0))
        tq = min(tq, self.lift_yaw_max * mg)
        mujoco.mj_applyFT(m, d, np.zeros(3), np.array([0.0, 0.0, -s * tq]), d.xipos[pelvis], pelvis, d.qfrc_applied)

    def _lift_anchor(self, env):
        """lift's statue anchored (see `lift_anchor`): strike's anchor at `lift_anchor` x its spring, scaled by the
        share of B's weight on their feet (full at `lift_brace_load`), and off for good once they have been raised
        (the tracker's `t_risen`) or lifted off the clay: it holds a standing B against a shove, never a lift."""
        t = self.tracker
        if t.t_risen is not None or t.t_air > 0.0 or (self._lift_legs and self.lift_legs_from == "start"):
            return
        from ..strategies import ground_force
        B = env.opp
        on_feet = ground_force(env, set(int(g) for g in B.foot_geoms)) / (B.body.mass * 9.81)
        k = self.lift_anchor * float(clip(on_feet / self.lift_brace_load, 0.0, 1.0))
        if k > 0.0:
            self._anchor(env, k)

    def _strike_brace_window(self, env) -> float:
        """strike's brace by time (see `strike_brace`): 1 until my win's blows are in, then fading."""
        hits = getattr(self.tracker, "_hits", ())
        if len(hits) < STRIKE_WIN_BLOWS:
            return 1.0
        return float(clip(1.0 - (env.t - hits[STRIKE_WIN_BLOWS - 1]) / self.lift_brace_fade, 0.0, 1.0))

    def _brace_level(self) -> float:
        """The brace's share by help: the hand-hold; the statue's whole (LiftOnly: its own `b_brace`)."""
        return 1.0 if self._lift_statue else float(clip(self.hand_hold_level(), 0.0, 1.0))

    def _brace_window(self, env) -> float:
        """The brace's share by time (see `lift_brace_time`): 1, then fading to 0; the statue's all episode."""
        if self._lift_statue:
            return 1.0
        if self._hold_first is None:
            body = int(env.model.geom_bodyid[env.opp.mawashi_geom])
            if any(g.active and g.body == body for g in env.me.grips):
                self._hold_first = env.t
        end = self.lift_brace_until
        if self._hold_first is not None:
            end = min(end, self._hold_first + self.lift_brace_time)
        return float(clip(1.0 - (env.t - end) / self.lift_brace_fade, 0.0, 1.0))

    def _gate(self, env) -> float:
        """The assist's share let through (its gate): 1 standing or once they have been
        carried (for the rest of the episode), falling to 0 as my root's speed toward them rises through `lift_gate_v`."""
        self._gate_open = self._gate_open or getattr(self.tracker, "lift_share", 0.0) >= self.lift_gate_carried
        if self._gate_open:
            return 1.0
        d, A, B = env.data, env.me, env.opp
        u = d.xpos[B.b["pelvis"]][:2] - d.xpos[A.b["pelvis"]][:2]
        u = u / max(float(norm(u)), 1e-6)
        v = float(d.qvel[A.root_d:A.root_d + 2] @ u)
        lo, hi = self.lift_gate_v
        return float(clip((hi - v) / (hi - lo), 0.0, 1.0))


class LiftOnly(DrillsAll):
    """Lift alone (2026-12-10, a test, not a rung): does a policy learn to lift a heavier, still
    opponent, and does it need more strength to? docs/experiments.md "Can every body lift?".
    drills_advanced's lift episodes only, paid as there (strategies.SlotTracker's lift pay: belt
    holds, the honest carried share, time off the clay), from its close start (belly to belly) every
    episode, with no help at all (no assist, brace, sticky belt or script): B a statue (its joint
    targets held, hands open; scripts/lift_lab.py --dummy statue). Bodies pinned by train.py --bodies
    (e.g. p75,p85: Tochinoshin, ~175 kg, lifting Kaisei, ~204 kg). `a_strength` scales A's muscle
    capacity and grip, not the joint PD's stiffness, so the policy's targets act as before until a
    limit binds."""
    name = "lift_only"
    max_time = 8.0
    low_share = 0.0
    a_strength = 1.0
    # the carry pay's floor (strategies.LIFT_FLOOR 0.1 elsewhere): at 0.1 both strengths plateaued at
    # 0.03-0.09 of B's weight carried (k1 3.25M, k2 2M steps), where trying harder paid nothing and the
    # belt holds' pay was most of the return; the pay's share is averaged, so contact noise stays small
    lift_floor = 0.0
    # no help: drills_advanced's pump (`lift_script`, on there since 2026-12-12) stays off, as its stall
    # (`lift_stall_after`); its win counts a partial lift too (`lift_win_rise`)
    lift_script = 0.0
    lift_stall_after = 0.0
    hold_unpaid_slots = ()

    def episode_types(self):
        return {"lift": 1.0}

    def reset(self, env, rng):
        super().reset(env, rng)
        self._close_start(env, rng)
        self.tracker.lift_floor = float(self.lift_floor)
        m = env.me.muscles
        if getattr(m, "_peak_tune", None) != env.me.tune.name:
            m._peak_full, m._peak_tune = m.peak.copy(), env.me.tune.name
        m.peak = m._peak_full * float(self.a_strength)
        env.me.grip_scale = float(self.a_strength)

    # B stands its ground (as a real opponent would, and a statue can't: from the close start the
    # drills_advanced policy toppled it as yoritaoshi in ~2 s, 4 of 4): drills_advanced's lift brace
    # all episode at `b_brace` x its strength. It only rights a lean while B's feet bear weight, so it
    # never holds up a lifted B, and lifts nothing
    b_brace = 1.0

    def _brace_level(self) -> float:
        return float(self.b_brace)

    def _brace_window(self, env) -> float:
        return 1.0

    def perturb(self, env, dt):
        super().perturb(env, dt)          # (unhelped: no assist, no brace there)
        if self.b_brace > 0.0:
            self._brace(env)

    def opponent_action(self, env):
        from ..wrestler import A_GRIP
        a = env.opp.hold_action()
        a[A_GRIP] = -1.0
        return a
