"""sumo.stages.carry: the carry drill (a draft, 2026-12-20): hold a stone dummy off the clay by its
belt, walk it to a spot, and at the ring's edge let it go out.

Why (scripts/lift_hybrid.py, the scratch carry_check of 2026-12-19/20): the lift fails at its second
half. The policy gets B up, but its legs tip forward under the load. A scripted lean back can't beat
the policy's own legs. This drill takes the first half away (A starts already holding B up) and asks
only the second: stand, balance and walk with a body hung from your hands, then drop it out.

The start (from the carry check's reach and stability tests):

- B is a **stone dummy**: every joint's range closed to its start angle (`lock_slack`; B's tune copied so the
  next reset of any stage puts its ranges back), so it moves as one rigid body on its free
  joint). Its arms are out in a T-pose, off A's arms. B still fills the opponent blocks, so A learns
  what holding a body looks like.
- **Bellies pressed** together by the trial's press (m) along the line between them, B leaning `b_lean`
  onto A (its feet back off A's toes, its chest off A's chest).
- **A posed by its own IK**, the girdle (collarbones) and elbow swivel included. Its hands' centres
  are a hand's radius off B's belt at spot (`spot_theta`, `spot_phi`): theta round the end cap from
  the front (0: toward A), phi up from the belt's axis. Both hands are then latched there (`A.latch`).
  Rear-side spots (105-150 deg) put the grips' hinge line behind B's centre of mass, so a rigid B
  tips onto A's chest and rests there, rather than back away from A as a front grip lets it. The
  press and spot are tried per pair (`TRIALS`) and the first clean one is kept: the IK reaches within
  `ik_tol`, and no part of A cuts into B past `cut_tol` (bellies aside). The choice is cached per
  body pair.
- B **off the clay** by `b_clear` m (7 cm since 2026-12-20: at 1 cm any sag of A's arms put B's toes
  down, and the policy settled for holding ~75% of a 39% dummy standing straight). B is moved to A's
  hands (not A to B), so the hands hold it from the first step.

**The tilt start** (since 2026-12-21, `start_tilt`; the above is the old one, `start_tilt = None`): B pitched toward
A by a drawn tilt, resting on A's trunk; A leaned back to match, its pelvis set back from its feet until the pair's
centre of mass at the episode's weight is over the middle of its soles (`_tilt_build`).

**Three episode types** (2026-12-24, the user's split; `pickup` from 2026-12-22): `carry`, always to the ring's
edge and let go there (a drop episode), walked under the walk label (`carry_walk_v`); `hold`, the same start held where
it stands (the goal under A's feet); `pickup` (`pick_low`): the tilt start lowered toward B standing on the clay, then
lift it and hold it where it stood. Until 2026-12-24 one `carry` type moved its goal out with a dial (`carry_goal`,
from under the feet at difficulty 0.5 to the edge at 0.75) only once B was at full weight: the policy held B there but
never walked (its walk command +0.02 a 0.28 m goal off, the type's difficulty stuck at 0.52-0.54 for 10M steps), and a
walk forced on it dropped B within a second at every weight (runs/probe/lean_limit), a skill never learned light.

Clean grips exist only where A is about B's size or bigger (carry check, KIN grid): tiny:tiny every
spot; median:tiny 90-120 deg; median:median 105-135 deg with 10-20 cm press; none with a giant on
either side. So B is A's height and A's weight up to a BMI of `b_own_size` (SumoEnv.reset sets it so, in training and
at the gate): the stone dummy on the smaller side for heavy A's only. A pair with no clean trial keeps its least bad one, and a hand too far from the belt starts open (info
"grips0" says how many held at the start).

Dials (the ladder's carry rung maps each type's difficulty onto them: `--dials carry_weight=0:2,hand_hold=4:0`,
each clipped to 0..1: the weight full at difficulty 0.5, the release help fading from 0.75 to 1):

- `carry_weight` (0..1): B's weight runs from `w_light` x its own to `w_cap` x the most the two
  grips can hold (`grip_share`). That is kept just below where the grips tear: two hands at
  `GripConfig.max_force_mawashi`, 1500 N each.
- `carry_goal` (0..1; no longer on the rung, 1 by default): where a carry episode's goal spot (goto_facing's
  C_GOAL input, which the policy knows) is, from under A's feet to the ring's edge, straight ahead along A's facing at
  the start. At 1 it is `edge_in` m inside the bales, and the episode is a **drop**: at the spot (within `drop_r`),
  let go. The goal A is shown (C_GOAL, the walk label's heading) lies `goal_past` m further on, past the bales, so
  it is never reached (2026-12-26). A hold or pickup episode's goal is under A's feet.
- `carry_jolt` (0..1, on past 1 to ~1.6 at difficulty 1.5: difficulty.OVERSHOOT, training harder than the gate judges): the dummy jolts (2026-12-20: the holds came out well formed but fragile, a narrow stance
  only a still load allows): from 0.3-1.2 s in and every 0.5-2 s after, a shove (0.1-0.25 s) or a slower sway (1-3 s) on one of B's bodies, the
  force up to `jolt_shove` / `jolt_sway` x B's weight now at 1 (so light dummies jolt lightly), passed to A through
  the grips; an arm's or a leg's twists B. The critic sees it (privileged_obs, as Pushes'); the policy feels it.

Help (declared "imitate"; `label_types`, DAgger): the grips' label is +1 while carrying, and -1
(open) once A is at the edge goal in a drop episode (within `drop_r` of the spot, or of the edge goal's circle within
`out_r` of the spot). At hand-hold > 0 the release is carried out (apply_help, full, on the grip dims only), but for
`own_release_share` of carry episodes (2026-12-25: labelled only, the policy's own hands); unhelped steps get the
label alone. In a lean start, while
carrying, the head and trunk's dims and the hip height are labelled toward the start's hold too (and the walk
command toward standing at the goal: `lean_dims`, `lean_gait`), and the feet's yaw toward 0 on every other
step (`foot_yaw_dims`); in a carry episode, while carrying, the walk command toward the goal at `carry_walk_v`
(slowing inside `walk_slow` of it, the turn the policy's): `carry_walk_dims`. At hand-hold > 0 the walk is carried
out too, hand-hold of the way (on the walk dims only, the rest imitated as labels; 2026-12-24); the others never are.

Reward per step, all of it >= 0 (a fall or a drop costs what it ends):

- `alive`, plus the head centred (HeadCentre; upright, `balance_reward`, paid `bal_weight` 0 since 2026-12-23);
- carried: `carry_pay` x the cube of the share of B's (scaled) weight A bears, weight resting on A's shins
  and feet counting as on the clay (`legs_ground`, 2026-12-20: B stood on A's feet was no lift) (steep near all of it:
  holding three quarters with B's toes on the clay pays under half);
- belly: `belly_pay` x the share of B's weight A's trunk holds up, full at `belly_cap` (no more past it), x the
  carried share cubed;
- lift: `lift_pay` x the height of B's lowest point off the clay, full at `lift_h` (A keeping B up, not
  just bearing most of it);
- capture shaping (GotoOpponent's, on the **pair's** extrapolated centre of mass over A's feet):
  the pair tipping past A's soles costs the step it happens, and is paid back when a step catches it;
- goal: potential shaping on the distance to the goal (as goto_facing), plus `at_weight` near it, times
  the carried share cubed (standing at the goal with B resting on the clay pays nothing for it).
- progress (a carry episode, until the release): carried, lift and belly times the pelvis's mean speed toward
  the goal over the walk label's asked speed (0..1, `prog_tau`; 1 at the goal), and alive and head too (2026-12-24),
  so a carry that stands earns ~nothing.

Endings:

- A falls or steps out: Stage.evaluate's fall penalty.
- B **dropped** inside the ring: anything but its feet on the clay, or its feet bearing `drop_share` of
  its weight (on the clay or on A's shins and feet) on average over the last `drop_dwell` s (until then feet down only cut the carried pay, so pumping it back up
  pays): `drop_penalty`, the episode ends.
- B touches outside the ring while A is up and in: **out**. In a drop episode this is a win
  (`win_bonus` plus the rest of the episode's full pay, as GotoOpponent's win) once let go at the edge goal, or
  still held with A within `out_r` of it (carried out: tsuridashi, 2026-12-24). Before that it counts as dropped.
- Success (task_ok): drop episodes, B out. Otherwise A holds B off the clay within `goal_r` of the
  goal for `hold_s` s unbroken (a hold episode `hold_s_types`' 5 s) (the carried share's mean over `hold_mean_s` over 0.95, and B's lowest point's
  mean over the same window at least `hold_clear` off the clay), which then cuts the episode early (training only).

A rung since 2026-12-20 (scripts/ladder.py): a detour below drills_advanced, rehearsing it forward."""
from __future__ import annotations

import mujoco
import numpy as np

from ..body import SceneSpec
from ..env import CMD_DIM, PUSH_PRIV
from ..mathutil import clip, norm
from ..shaping import Potential
from .base import C_FACE, C_GOAL, HeadCentre, Stage, balance_reward, tag_src
from .bout import OpponentStage


def belt_spots(env, th: float, ph: float, off: float) -> np.ndarray:
    """(2, 3) world: B's belt spots, one at each end cap: `th` (rad) round the cap from A's side (0: facing A, pi/2:
    out along the belt's axis), `ph` (rad) up from the belt's plane, `off` m out from its surface. Unordered (the
    end along the belt's axis first). Carry's grips, and drills_advanced's lift's (DrillsAll.lift_spot)."""
    d, m, A, B = env.data, env.model, env.me, env.opp
    g = int(B.mawashi_geom)
    cen = d.geom_xpos[g].copy()
    ax = d.geom_xmat[g].reshape(3, 3)[:, 2].copy()
    half, rr = float(m.geom_size[g][1]), float(m.geom_size[g][0])
    fb = d.xpos[A.b["pelvis"]] - cen
    fb[2] = 0.0
    fb -= (fb @ ax) * ax
    fb /= max(float(norm(fb)), 1e-9)
    out = []
    for sv in (ax, -ax):
        n = np.cos(ph) * (np.cos(th) * fb + np.sin(th) * sv) + np.sin(ph) * np.array([0.0, 0.0, 1.0])
        out.append(cen + half * sv + (rr + off) * n)
    return np.array(out)


class Carry(OpponentStage):
    name = "carry"
    scene = SceneSpec(2, dohyo=True)
    max_time = 10.0
    ring_out_loses = True
    opponent_stage = None             # (no policy: B is the stone dummy)
    # B (SumoEnv.reset, training and gate alike): default modifiers, A's height, A's weight up to this BMI. Clean
    # grips exist only for pairs of about one size (the carry check's KIN grid), and a heavy A's arms can't get
    # round a belly as big as its own (2026-12-20: A 1.79 m 262 kg finds none against 262 or 160 kg, clean from
    # 140 kg; 1.68 m 175 kg from 140; 1.85 m 200 kg from 160): BMI 43 keeps every pair clean
    b_own_size = 43.0
    DIALS = {**Stage.DIALS, "carry_weight": "carry_weight", "carry_goal": "carry_goal", "carry_jolt": "carry_jolt",
             "pick_low": "pick_low"}
    carry_weight = 1.0
    carry_goal = 1.0
    carry_jolt = 0.0                  # 0 unless the rung turns it up (no draws at 0, so older episodes replay)
    # the pick-up (episode type "pickup", 2026-12-22): the carry's tilt start lowered by `pick_low` (0..1) toward B
    # standing upright on the clay, belly to belly, A gripping its belt (_tilt_build's `low`: B's tilt, its height
    # off the clay and A's sit-back all x (1 - low)); past 1 (difficulty.OVERSHOOT, training only) B also stands
    # apart, up to `pick_gap` m at 1.5, its belt where A's hands reach for it (grips latched only if they get there).
    # The goal stays under A's feet (no walk, no drop): lift B and hold it, as the carry's hold. B's feet on the clay
    # are never a drop here (B starts on them; setting it down again only loses the hold and the pay), anything else
    # touching is. info "lifted": B has been held as the hold judges it (carried >= 0.95, `hold_clear` up) at least once
    pick_low = 1.0
    pick_share = 0.25                 # of the episodes
    hold_share = 0.25                 # of the episodes ("hold": held where it stands; the rest "carry", to the edge)
    pick_gap = 0.15                   # m at pick_low 1.5
    w_light = 0.15                    # x B's own weight at carry_weight 0
    w_cap = 1.0                       # x B's own weight at carry_weight 1, if the grips allow
    grip_share = 0.85                 # of the two grips' most: the weight's ceiling
    # the start
    spot_theta = 120.0                # deg round the belt's end cap from the front (toward A)
    spot_phi = 30.0                   # deg up from the belt's axis
    press = 0.10                      # m, bellies pressed along the line
    swivel = 1.0                      # x SWIVEL_RANGE: the elbows out, so the forearms clear B's hips
    b_clear = 0.07                    # m, B's lowest point over the clay, once the grips have stretched under it
    b_lean = 0.1                      # rad, B pitched toward A: its feet back off A's, its chest off A's chest
    ik_tol = 0.02                     # m: B moved this far at most to meet the hands (the IK's miss)
    cut_tol = 0.015                   # m, A into B (bellies aside)
    ik_iters = 40
    legs_ground = True                # B's weight on A's shins and feet counts as on the clay (see _borne)
    lock_slack = 1e-3                 # rad: B's joints' locked range either side of the start angle
    # (press m, theta deg) tried in order; the first clean one wins, else the least bad. Median pair,
    # B leaning 0.1 rad (2026-12-20 grid): clean at press 0-5 cm, 105-135 deg; 10 cm puts the chests
    # 5 cm into each other; 135 deg unpressed, A's forearms 1.5 cm into B's belly
    TRIALS = ((0.05, 120.0), (0.05, 135.0), (0.0, 120.0), (0.05, 105.0), (0.0, 105.0), (0.0, 90.0))
    # the tilt start (2026-12-21; _place_tilt): B pitched toward A by a tilt drawn from `start_tilt` (rad), A's trunk
    # leaned back to match (`tilt_fit` x it), B slid in until trunk presses trunk `tilt_press` m, and A's pelvis set
    # back from its feet (`tilt_crouch` m of knee bend) until the pair's centre of mass at this episode's weight sits
    # over the middle of A's soles. The policy's hold at 56% weight served this start as well as the old one; at
    # full weight only a sat-back posture centres the pair (the old start had it 11-19 cm ahead of the soles' middle,
    # their half length 12-15 cm). None: the old start (B leaning b_lean, pressed by TRIALS)
    start_tilt = (0.1, 0.3)
    tilt_fit = 1.0
    tilt_press = 0.02
    tilt_crouch = 0.05
    tilt_tol = 0.035                  # m: the hands' miss a tilt trial may leave (the grips latch within 0.03 of the belt)
    TILT_THETAS = (120.0, 105.0, 135.0, 90.0)
    # the lean start (2026-12-22; held thanks to the head's reach back, wrestler.A_LO[12]): `start_lean` of the
    # carry episodes start in the posture scripts/feat_check.py found for the real lifts (data/body_feats.json): A's
    # pelvis back at the action's end, the spine extended, the hips straight (`LEAN`), the knees bent as far as puts
    # the pair's centre of mass at this episode's weight over the soles' middle (_lean_knee), the soles flat; B
    # tipped `lean_tilt` onto A's chest (less if A's hands can't reach its belt), its lowest point `lean_lift` over
    # the tilt start's. Held still there, every feat pair carries all of B for a second and more, with no joint past
    # its capacity (runs/probe/feat_replays/feat_start_fixed); in the tilt start's posture A sits down
    start_lean = 0.5
    LEAN = {"pitch": -0.6, "lumbar_flex": -0.2, "thoracic_flex": -0.3, "hip_flex": -0.2}
    lean_tilt = (0.3, 0.5)            # rad
    lean_lift = (0.05, 0.2)           # m
    lean_knee = (0.3, 1.5)            # rad: the knees' search range
    start_r = 0.8                     # m: the start within this of the centre
    edge_in = 0.35                    # m: the edge goal's distance inside the ring (A's pelvis)
    # the reward
    alive = 0.2
    bal_weight = 0.0                  # (0.1 until 2026-12-23: balance_reward's chest-up term paid folding the lumbar onto
                                      # its stop over a lean-back carry; no rung from drills_simple up pays its own balance,
                                      # falls, the capture shaping and the outcome price it)
    head_weight = 0.1
    carry_pay = 0.3                   # x carried ** 3
    lift_pay = 0.5                    # x B's lowest point off the clay / lift_h, at most 1 (0.2 until 2026-12-21:
                                      # B held 0.5-4 cm up, its toes flicking the clay as the arms tired)
    lift_h = 0.08                     # m
    # belly: `belly_pay` x the share of B's weight A's trunk (belt, belly, chest) holds up, full at `belly_cap`, x the
    # carried share cubed (a belly pressed into a B standing on the clay earns nothing). Capped: the belly test
    # (2026-12-21, X of B's weight moved onto A's belly) carried 0.59 / 0.86 / 0.87 at X 0 / 0.4 / 0.8, so past
    # ~0.4 the belly buys nothing, and a belly-only lift is no aim
    belly_pay = 0.3
    belly_cap = 0.35
    at_weight = 0.3
    at_scale = 0.15                   # m
    phi_dist = 20.0
    phi_scale = 1.0                   # m
    gamma = 0.99
    cap_phi = 10.0
    cap_scale = 0.1
    win_bonus = 10.0
    drop_penalty = 5.0
    drop_share = 0.15                 # of B's weight on its feet on the clay ... (0.5 until 2026-12-20: B rested on the
                                      # clay bearing just under half, A paid half the full pay for standing at the goal;
                                      # then 0.25 until 21:27: A stood holding ~80% for 2-6 s before the drop, while no
                                      # pass put over 11% on the toes in any 1 s, 24 + 24 seeds at weight 0.69)
    drop_dwell = 1.0                  # ... this long (s): dropped (anything but its feet touching: at once); until
                                      # then its feet down only cut the carried pay, so getting it back up pays
    goal_r = 0.2                      # m: at the goal
    hold_s = 1.5                      # s held there: success
    # per episode type, over hold_s (2026-12-24, the user's call): 1.5 s judged a hold that was still coming apart
    # (the forced walks' B took 2-3 s to swing out of the hands; the jolts land any time)
    hold_s_types = {"hold": 5.0}
    hold_mean_s = 0.25                # s: the hold judges the carried share's running mean over this long
                                      # (one step's dip under 0.95 from exploration noise restarted it, 2026-12-21)
    hold_clear = 0.03                 # m: B's lowest point's mean over hold_mean_s, at least (0 until 2026-12-21: B
                                      # carried 93% at d 0.3 but held ~2 cm up, settling from 9.5 cm in 0.5 s; lift_pay
                                      # 0.2 -> 0.5 raised it none; the 18:55 policy's holds at 0 / 1 / 2 / 3 / 4 cm:
                                      # 13 / 9 / 8 / 5 / 2 of 32 at d 0.3, 31 at every one at d 0)
    drop_r = 0.15                     # m: at the edge goal, let go
    out_r = 0.6                       # m: B carried out still held, A this near the edge goal: the win too (tsuridashi)
    # the release (2026-12-25): at the spot (within drop_r), or anywhere at the edge (A's pelvis within drop_r of the
    # edge goal's circle) within out_r of it. Unhelped, A walked past the spot 0.19-0.24 m to one side in 4 of 12 light
    # carries, never released, and stepped out still holding B (runs/probe: letgo_trace)
    # and in `own_release_share` of carry episodes the help leaves the release to the policy (labelled, not carried
    # out) while still walking it: with the release always carried out until hand-hold fades (difficulty 0.75), the
    # policy never opened its own hands. Unhelped at the spot it held on (grip actions +0.6..0.9), walked on and
    # stepped out holding B in the air: 1 of 12 light carries won, 5 of 12 with the release forced at the spot
    own_release_share = 0.5
    cut_after = 1.0                   # s after success
    # the dummy's jolts (carry_jolt; the force x B's weight now, so a light dummy's are light too): a shove or a
    # slower sway on one of B's bodies at its centre of mass (an arm's or a leg's twists it), one at a time
    jolt_shove = (0.10, 0.25)         # x B's weight, at carry_jolt 1 ...
    jolt_shove_s = (0.1, 0.25)        # ... for this long (s)
    jolt_sway = (0.04, 0.10)
    jolt_sway_s = (1.0, 3.0)
    jolt_first = (0.3, 1.2)           # s to the first: inside the 1.5 s hold a pass needs, so every pass rides one
    jolt_gap = (0.5, 2.0)             # s between one's end and the next
    # help
    action_help = {"carry": "imitate", "pickup": "imitate", "hold": "imitate"}
    label_types = ("carry", "pickup", "hold")
    # the lean labels (2026-12-23): in a lean-start carry, while carrying, the head and trunk's dims (head target,
    # head effort full, twist, gaze, pelvis pitch) and the hip height are labelled toward the start's own hold, and the
    # walk command toward standing while at the goal. The policy at the plateau folded its lumbar onto the stop in
    # every lean start within 0.5 s (head effort ~0.44, its head target 0.5 m forward of the lean's) and straightened
    # its knees; held there with its hands its own, the lean carried 0.99 / 0.94 (training / gate dials) where it
    # carried 0.95 / 0.75, and given back its hip height or walk command alone it folded (0.90 / 0.83, 0.83 / 0.81),
    # its feet, leg effort, foot turn and roll not (runs/probe/lean_limit). The hands stay the policy's
    # the feet's yaw (25, 28) too, from 2026-12-23's later chunk: the policy turned them +-0.5 at 5.6 Hz in carry
    # (only there), yawing the pelvis ~20 deg between planted feet on straight knees; frozen, the hips' turning fell
    # 0.165 -> 0.018 rad sd, and given back to the policy they had cost the held lean (carried 0.99 -> 0.96 / 0.94 -> 0.86)
    lean_dims = (12, 13, 14, 19, 22, 23, 24, 25, 28, 31, 35)
    lean_gait = (32, 33, 34)
    # ... and the feet's yaw labelled 0 (no turn past the gait's own) on every other carry and pickup step
    # (2026-12-24): with the lean starts labelled, the same 5.6 Hz swing went on in pickups and non-lean carries
    # (hips' turning 0.165 / 0.122 rad sd; with the two dims frozen 0.024 / 0.016), runs/probe/lean_limit
    foot_yaw_dims = (25, 28)
    # the walk label (2026-12-24, the user's call): in a carry episode, while carrying, the walk command (forward,
    # left) asks the gait for `carry_walk_v` m/s toward the goal, slowing linearly inside `walk_slow` m of it; the
    # turn stays the policy's. Over the lean's own walk label (lean_gait, standing at the goal)
    carry_walk_dims = (32, 33)
    carry_walk_v = 0.4                # m/s: the edge is 1.1-2.7 m from the start, <= 7 s of the 10
    # the walk label's trust region, `carry_walk_step` x IMITATE_STEP (2026-12-25, as lean_effort_step): the walk is
    # carried out whole while hand-hold is 1 (to difficulty 0.75), so the policy's own walk learns from the label alone,
    # and after two chunks it asked +0.26 / +0.11 / +0.05 / +0.04 forward against the label's +0.68 at weight 0 /
    # 0.16 / 0.32 / 0.5 unhelped (the 01:05 policy, 8 carries each): A stood holding a B of 0.32
    carry_walk_step = 4.0
    # after the release (2026-12-25): the walk label stops A (0, 0: drop B at the edge and stand), and the grips' label
    # (-1) and the walk's take the same wider step. The 04:23 policy, unhelped at weight 0 / 0.32, left the ring first
    # in 4-5 of 12 carries: its grips drifted from +0.7 to only +0.2..0.5 after the release against the label's -1
    # (a label at IMITATE_STEP alone, as the walk was), and with nothing labelling the walk it walked B out past the bales
    letgo_stop = True
    # the let-go cue (2026-12-25): after the release A's goal input is cleared (C_GOAL zeros, valid 0: nowhere further
    # to go), the one input that changes there. At the goal hold and pickup train "keep gripping" (difficulty 1.3+) and
    # nothing A saw told carry's release apart but the edge's nearness: the 07:42 policy, unhelped, still gripped at
    # +0.6..0.9 after the release against letgo_stop's -1 labels and walked B out past the bales. Within carry the flag
    # drops only at the release (hold / pickup keep it), and the policy keys on it (goto_opponent's goal episodes,
    # sumo/goal_distill.py)
    letgo_cue = True
    # the release's rows weigh `letgo_weight` in the imitation loss (2026-12-25): with the cue, the after-release grip
    # fell ~0.1 a chunk (+0.76 07:42 -> +0.54 17:48) then held at +0.53 / +0.51 (22:25, w 0 / 0.32, 16 unhelped
    # carries each), no hand open at the end in any, carry's difficulty flat at 0.44-0.48. The release is ~0.5 s of a
    # carry episode, carry a share of the rung under rehearsal: a small share of the loss against hold / pickup's
    # "keep gripping"
    letgo_weight = 3.0
    walk_slow = 0.3                   # m
    # the goal A is shown lies past the bales (2026-12-26): in a drop episode A's goal input (C_GOAL, and the walk
    # label's heading) points `goal_past` m beyond the release spot along the same ray (the spot `edge_in` inside the
    # ring, so ~0.3 m past the bales), never reached; the release, pays and progress keep the spot. Until then the
    # release fired on arriving (goal input ~0, valid 1), which is what hold and pickup show the whole episode (their
    # goal is A's own spot): after letgo_weight 3 the 09:11 policy set B down mid-hold, its lean straightening ~20 ->
    # 4 deg and the grip action sliding +1 -> 0 with both hands still latched, in 6 of 8 drops of 32 unhelped holds
    # (median body, top dials), and the gate's hold fell 0.78 -> 0.28. Now "at the goal" only ever means stand and hold
    goal_past = 0.65                  # m
    # carry's hold pays by progress (2026-12-24, the user's call): in a carry episode, until the release, the carried,
    # lift and belly pays scale by the speed A's pelvis makes toward the goal over the walk label's asked speed (its
    # mean over `prog_tau` s, 0..1; 1 once the asked speed is under `prog_v0`, at the goal). Standing with B paid ~1.4 a
    # step for all 10 s, a drop forfeited the rest: after one chunk of the split the policy asked 0.05 forward
    # against the label's 0.67 and stood every episode out (runs/probe/lean_limit, 14:00). Alive and head joined them at
    # 18:20: their 0.3 a step paid standing safely, a drop forfeiting it, so unhelped carries waited and lurched late
    prog_tau = 0.5                    # s
    prog_v0 = 0.05                    # m/s
    # carry's labels at full weight (2026-12-23; Stage.label_weight 0.5 until then): one chunk at half moved the head
    # effort -0.19 -> -0.12 against the label's +1 and the lumbar still folded in 8 of 12 lean starts
    label_weights = {"carry": 1.0, "hold": 1.0}
    # the head effort's label (the trunk chain's) with a wider trust region, `lean_effort_step` x IMITATE_STEP
    # (2026-12-23): every dim's noise sits at its floor (sigma 0.1), so a label moves a mean at most 0.025 an
    # update, while PPO's pull on it scales with 1/sigma. The head target followed its label (-1.27 -> -1.45 in a
    # chunk at full weight); the effort stayed near 0 against +1, though forcing it to +1 in lean starts
    # straightened the lumbar (+0.72 -> +0.05) and took successes from 4 to 9 of 16 at difficulty 0.36
    lean_effort_step = 4.0

    def __init__(self, **kw):
        super().__init__(**kw)
        self._pick = {}               # body pair -> (press, theta): the start that fit
        self.cmd_world = {}

    def episode_types(self):
        return {"carry": 1.0 - self.pick_share - self.hold_share, "pickup": self.pick_share, "hold": self.hold_share}

    # ------------------------------------------------------------------ the start
    def reset(self, env, rng):
        self._episodes += 1
        self.ep_type = self.draw_type(rng)
        self.cmd_world = {}
        self.head = HeadCentre()
        self._phi = Potential(self.gamma)
        self._cap = Potential(self.gamma)
        self._held_t, self._ok, self._ok_t, self._released = 0.0, False, None, False
        self._carr, self._carr_i = None, 0      # the last hold_mean_s s of the carried share (a ring)
        self._carr_mean = 0.0
        self._lows = None                       # the last hold_mean_s s of B's lowest point (a ring, with _carr's index)
        self._low_mean = 0.0
        self._low_geoms = None
        self._trunk_geoms = None
        self._helped = False
        self._lean_hold = None                  # the lean start's hold action (taken on its first step)
        self._pick_ep = self.ep_type == "pickup"
        self._lifted = not self._pick_ep
        self.cut_draw(rng)
        A, B, d, m = env.me, env.opp, env.data, env.model
        g = int(B.mawashi_geom)
        hold = env.grippable[0][g]                     # (body, most force at grip 1, ..., reach)
        mb = float(sum(m.body_mass[b] for b in B.body_ids))
        self._b_ids = [b for b in B.body_ids if m.body_mass[b] > 0]
        cap = self.grip_share * 2.0 * float(hold[1]) / (mb * 9.81)
        top = min(self.w_cap, cap)
        k = float(clip(self.carry_weight, 0.0, 1.0))
        self._w = float(min(self.w_light + k * (top - self.w_light), top))
        self._mb = mb
        # B starts this far off the clay: its weight shared by the two grips' springs, plus b_clear
        self._clear = self.b_clear + 0.5 * self._w * mb * 9.81 / (float(hold[1]) / float(hold[3]))
        self._low_t = 0.0
        self._prog, self._prog_d = 0.0, None   # carry's progress (mean speed toward the goal, m/s), last distance
        self._feet = None                 # the last drop_dwell s of the share of B's weight on its feet (a ring)
        self._feet_i = 0
        self._jolt = None                 # (body, force N, s left)
        self._jolt_rng = None
        if self.carry_jolt > 0.0:          # draws only when on: off, every episode is as before
            self._jolt_rng = np.random.default_rng(int(rng.integers(2 ** 63)))
            self._jolt_next = float(self._jolt_rng.uniform(*self.jolt_first))
        r = self.start_r * np.sqrt(rng.random())
        c = r * np.array([np.cos(a := rng.uniform(-np.pi, np.pi)), np.sin(a)])
        yaw = float(rng.uniform(-np.pi, np.pi))
        u = np.array([np.cos(yaw), np.sin(yaw)])
        key = (tuple(getattr(env, "athletes", []) or []), env._built_for if hasattr(env, "_built_for") else None)
        key = repr(key)
        self._lean_ep = (not self._pick_ep and self.start_lean > 0.0
                         and bool(rng.random() < self.start_lean))
        if self._pick_ep:
            self._place_tilted(env, rng, c, yaw, key, low=float(clip(self.pick_low, 0.0, 1.5)))
        elif self._lean_ep:
            self._place_lean(env, rng, c, yaw, key)
        elif self.start_tilt is not None:
            self._place_tilted(env, rng, c, yaw, key)
        else:
            picks = [self._pick[key]] if key in self._pick else list(self.TRIALS)
            best = None
            for press, th in picks:
                got = self._place(env, c, yaw, press, th)
                score = max(0.0, got["shift"] - self.ik_tol) + max(0.0, got["cut"] - self.cut_tol)
                if best is None or score < best[0]:
                    best = (score, press, th)
                if score <= 0.0:
                    break
            if (best[1], best[2]) != (press, th):
                got = self._place(env, c, yaw, best[1], best[2])
            self._pick[key] = (best[1], best[2])
            self._start = dict(press=best[1], theta=best[2], shift=round(got["shift"], 3), cut=round(got["cut"], 3))
        # the stone: each of B's joints' range closed to its angle now. B gets its own copy of its tune
        # first, so the next episode's reset (any stage) finds a tune other than the built one and puts
        # B's ranges back (SumoEnv.reset -> set_tune). jnt_range is a snapshot MODEL_FIELD
        import dataclasses
        env.set_tune(1, dataclasses.replace(B.tune))
        for j, jid in enumerate(B.jids):
            q = float(d.qpos[B.qadr[j]])
            m.jnt_range[jid] = (q - self.lock_slack, q + self.lock_slack)
        # the hands on the belt
        body = int(m.geom_bodyid[g])
        for h in range(2):
            A.grips[h].reset()
            if A._hand_off(d, h, body, 0.05) <= 0.03:
                A.latch(d, h, env.grippable[0][g])
        self._grips0 = sum(int(gr.active) for gr in A.grips[:2])
        # the goal
        p0 = d.xpos[A.b["pelvis"]][:2].copy()
        R = env.cfg.ring_radius - self.edge_in
        # the ray from A's pelvis along its facing meets the circle of radius R
        b_ = float(p0 @ u)
        s = -b_ + np.sqrt(max(b_ * b_ - (float(p0 @ p0) - R * R), 0.0))
        edge = p0 + s * u
        f = float(clip(self.carry_goal, 0.0, 1.0)) if self.ep_type == "carry" else 0.0
        self._drop = f >= 1.0 - 1e-6
        self._goal = p0 + f * (edge - p0)
        self._shown = self._goal + (self.goal_past * u if self._drop else 0.0)     # the goal A sees (goal_past)
        self._face = u.copy()
        self._edge_R = R
        self.cmd_world = {"goal": np.array([*self._shown, 0.0]), "face_yaw": yaw}
        # (drawn last, so the start is the same draw either way)
        self._own_release = self.ep_type == "carry" and bool(rng.random() < self.own_release_share)

    def _place(self, env, c, yaw, press, theta) -> dict:
        """Pose the pair for one trial: A standing at c facing yaw; B belly to belly, pressed `press`,
        arms out; A's hands by its IK to the belt spot `theta`; B moved to the hands and off the clay."""
        from ..wrestler import SWIVEL_RANGE, geom_low
        from .. import girdle
        A, B, d, m = env.me, env.opp, env.data, env.model
        u = np.array([np.cos(yaw), np.sin(yaw)])
        A.set_pose(d, xy=c, yaw=yaw)
        B.set_pose(d, {f"shoulder_flex_{s}": 0.0 for s in "lr"} | {f"shoulder_abd_{s}": 1.5 for s in "lr"},
                   xy=c + 1.5 * u, yaw=yaw + np.pi, pitch=self.b_lean)
        mujoco.mj_forward(m, d)

        def front(w, v):
            p = d.xpos[w.b["pelvis"]][:2]
            return max(float((d.geom_xpos[g][:2] - p) @ v) + float(m.geom_size[g][0])
                       for g in (w.mawashi_geom, m.geom(w.p + "abdomen").id, m.geom(w.p + "chest").id))
        sep = front(A, u) + front(B, -u) - press
        B.set_pose(d, {f"shoulder_flex_{s}": 0.0 for s in "lr"} | {f"shoulder_abd_{s}": 1.5 for s in "lr"},
                   xy=c + sep * u, yaw=yaw + np.pi, pitch=self.b_lean)
        self._lift_b(env, self._clear)
        # A's hands to the spots: its IK, twice (the pelvis set back on the clay moves the hands; B follows)
        th, ph = np.radians(theta), np.radians(self.spot_phi)
        rh = float(m.geom_size[A.hand_geoms[0]][0])
        shift = np.zeros(3)
        for _ in range(2):
            pts = self._spots(env, th, ph, rh)
            o, Rh, _ = A.heading(d)
            A.targets_local[:2] = (pts - o) @ Rh
            A.swivel = np.full(2, self.swivel * SWIVEL_RANGE)
            for _ in range(self.ik_iters):
                A.plan(d)
            Rw = Rh @ A._ik.xmat[A.b["pelvis"]].reshape(3, 3)
            q4 = np.zeros(4)
            mujoco.mju_mat2Quat(q4, Rw.ravel())
            pose = dict(zip(A.joint_names, A.q_des))
            if A.g_qadr is not None:
                for i, s in enumerate("lr"):
                    for j, n in enumerate(girdle.NAMES):
                        pose[f"{n}_{s}"] = float(A.girdle_des[i][j])
            A.set_pose(d, pose, xy=c, quat=q4)
            if A.g_qadr is not None and not A.girdle_on:
                d.qpos[A.g_qadr] = A.girdle_des
            mujoco.mj_forward(m, d)
            # B to the hands: the mean miss, then off the clay again if that put it under
            hands = np.array([d.geom_xpos[A.hand_geoms[h]] for h in range(2)])
            miss = (hands - pts).mean(axis=0)
            B_r = B.root_q
            d.qpos[B_r:B_r + 3] += miss
            shift += miss
            mujoco.mj_forward(m, d)
            low = min(geom_low(m, d, g) for g in B.geoms)
            if low < self._clear:
                self._lift_b(env, self._clear - low)
        return {"shift": float(norm(shift)), "cut": self._cut(env)}

    def _place_tilted(self, env, rng, c, yaw, key, low: float = 0.0):
        """The tilt start (`start_tilt`): one tilt drawn, the belt spots tried in TILT_THETAS order until the hands'
        miss is within `tilt_tol` (the spot that fit cached per body pair), else the least bad. `low` (0..1) lowers
        it toward B standing on the clay (the pick-up's start)."""
        tilt = float(rng.uniform(*self.start_tilt))
        thetas = [self._pick[key]] if key in self._pick else list(self.TILT_THETAS)
        if low > 1.0:                            # (B apart: the hands miss it whatever the spot)
            thetas = thetas[:1]
        best = None
        for th in thetas:
            got = self._tilt_build(env, c, yaw, th, tilt, low)
            score = max(0.0, got["miss"] - self.tilt_tol)
            if best is None or score < best[0]:
                best = (score, th)
            if score <= 0.0:
                break
        if best[1] != th:
            got = self._tilt_build(env, c, yaw, best[1], tilt, low)
        if len(self._pick) > 512:
            self._pick.clear()
        self._pick[key] = best[1]
        self._start = dict(theta=best[1], tilt=round(tilt, 3), back=round(got["back"], 3), off=round(got["off"], 3),
                           shift=round(got["miss"], 3), cut=round(self._cut(env), 3), low=round(low, 3),
                           gap=round(got["gap"], 3))

    def _place_lean(self, env, rng, c, yaw, key):
        """The lean start (`start_lean`): B's tilt and lift drawn; the knees solved, then the belt spots tried as the
        tilt start's (the spot that fit cached per body pair, apart from the tilt start's); none within `tilt_tol`,
        B tipped less and again."""
        tilt0 = float(rng.uniform(*self.lean_tilt))
        lift = float(rng.uniform(*self.lean_lift))
        kk = "lean " + key
        best, last = None, None
        for t in (tilt0, 0.7 * tilt0, 0.4 * tilt0):      # (a big B tipped far is past A's arms: less tilt)
            k = self._lean_knee(env, c, yaw, t, lift)
            thetas = [self._pick[kk]] if kk in self._pick and best is None else list(self.TILT_THETAS)
            for th in thetas:
                got = self._lean_build(env, c, yaw, th, t, lift, k)
                last = (th, t)
                score = max(0.0, got["miss"] - self.tilt_tol)
                if best is None or score < best[0]:
                    best = (score, th, t, k)
                if score <= 0.0:
                    break
            if best[0] <= 0.0:
                break
        _, th, tilt, knee = best
        if (th, tilt) != last:
            got = self._lean_build(env, c, yaw, th, tilt, lift, knee)
        if len(self._pick) > 512:
            self._pick.clear()
        self._pick[kk] = th
        self._start = dict(theta=th, tilt=round(tilt, 3), back=round(knee, 3), off=round(got["off"], 3),
                           shift=round(got["miss"], 3), cut=round(self._cut(env), 3), low=0.0, gap=0.0,
                           lean=1.0, lift=round(lift, 3))

    def _lean_pose(self, env, c, yaw, tilt, lift, knee) -> float:
        """A in `LEAN` with `knee`, the soles flat on the clay (the ankles by secant steps on the foot's forward
        axis), then B placed (`_lean_place_b`, whose centre-of-mass offset it returns)."""
        A, d, m = env.me, env.data, env.model
        L = self.LEAN
        foot = A.b["foot_l"]
        ai = A.joint_names.index("ankle_flex_l")

        def pose(ank):
            q = {"lumbar_flex": L["lumbar_flex"], "thoracic_flex": L["thoracic_flex"]}
            for s in "lr":
                q.update({f"hip_flex_{s}": L["hip_flex"], f"knee_{s}": knee, f"ankle_flex_{s}": ank})
            A.set_pose(d, q, xy=c, yaw=yaw, pitch=L["pitch"])
            return float(d.xmat[foot].reshape(3, 3)[2, 0])      # the foot's forward axis's rise
        a0, a1 = 0.0, 0.2
        t0, t1 = pose(a0), pose(a1)
        for _ in range(5):
            if abs(t1 - t0) < 1e-9:
                break
            a0, a1, t0 = a1, a1 - t1 * (a1 - a0) / (t1 - t0), t1
            t1 = pose(a1)
        pose(float(clip(a1, A.q_lo[ai], A.q_hi[ai])))
        mujoco.mj_forward(m, d)
        return self._lean_place_b(env, c, yaw, tilt, lift)

    def _lean_place_b(self, env, c, yaw, tilt, lift) -> float:
        """B tipped `tilt` toward A, `lift` over the tilt start's height, slid in until trunk presses trunk
        `tilt_press`. Returns the pair's centre of mass at this episode's weight ahead of A's soles' middle (m,
        along A's facing)."""
        from ..wrestler import geom_low
        from .. import recover
        A, B, d, m = env.me, env.opp, env.data, env.model
        u = np.array([np.cos(yaw), np.sin(yaw)])
        arms = {f"shoulder_flex_{s}": 0.0 for s in "lr"} | {f"shoulder_abd_{s}": 1.5 for s in "lr"}
        ga, gb = self._press_geoms(env)
        clear = self._clear + lift

        def depth():
            worst = -1.0
            for i in range(d.ncon):
                g1, g2 = int(d.contact.geom1[i]), int(d.contact.geom2[i])
                if (g1 in ga and g2 in gb) or (g2 in ga and g1 in gb):
                    worst = max(worst, -float(d.contact.dist[i]))
            return worst

        def at(s):
            B.set_pose(d, arms, xy=c + s * u, yaw=yaw + np.pi, pitch=tilt)
            mujoco.mj_forward(m, d)
            self._lift_b(env, clear - min(geom_low(m, d, g) for g in B.geoms))
            return depth()
        lo, hi = 0.0, 1.6
        for _ in range(16):
            mid = 0.5 * (lo + hi)
            if at(mid) > self.tilt_press:
                lo = mid
            else:
                hi = mid
        at(hi)
        lows = {int(g): geom_low(m, d, g) for g in A.foot_geoms}
        ground = min(lows.values())
        centre, _ = recover.support(env, A, [g for g, z in lows.items() if z <= ground + recover.CAP_LIFT])
        ma, mb = A.body.mass, self._w * self._mb
        com = (ma * d.subtree_com[A.b["pelvis"]] + mb * d.subtree_com[B.b["pelvis"]]) / (ma + mb)
        return float((com[:2] - centre) @ u)

    def _lean_knee(self, env, c, yaw, tilt, lift) -> float:
        """The knee bend (in `lean_knee`) that centres the pair over A's soles: a scan, then bisection on the
        sign change nearest the scan's middle; with none, the scan's least off-centre knee."""
        ks = np.linspace(*self.lean_knee, 7)
        offs = [self._lean_pose(env, c, yaw, tilt, lift, k) for k in ks]
        flips = [i for i in range(6) if np.sign(offs[i]) != np.sign(offs[i + 1])]
        if not flips:
            return float(ks[int(np.argmin(np.abs(offs)))])
        i = min(flips, key=lambda j: abs(j - 2.5))
        lo, hi, f_lo = ks[i], ks[i + 1], offs[i]
        for _ in range(8):
            mid = 0.5 * (lo + hi)
            f = self._lean_pose(env, c, yaw, tilt, lift, mid)
            if np.sign(f) == np.sign(f_lo):
                lo, f_lo = mid, f
            else:
                hi = mid
        return float(0.5 * (lo + hi))

    def _lean_build(self, env, c, yaw, theta, tilt, lift, knee) -> dict:
        """The lean start's pose (`_lean_pose`), then A's hands by its IK to the belt spot `theta` (twice: B rests
        on A's trunk, the spots move), the pelvis pitch held."""
        from ..wrestler import SWIVEL_RANGE
        from .. import girdle
        A, d, m = env.me, env.data, env.model
        th, ph = np.radians(theta), np.radians(self.spot_phi)
        rh = float(m.geom_size[A.hand_geoms[0]][0])
        p = self.LEAN["pitch"]
        off = self._lean_pose(env, c, yaw, tilt, lift, knee)
        for _ in range(2):
            pts = self._spots(env, th, ph, rh)
            o, Rh, _ = A.heading(d)
            A.targets_local[:2] = (pts - o) @ Rh
            A.pelvis_pitch = p
            A.swivel = np.full(2, self.swivel * SWIVEL_RANGE)
            for _ in range(self.ik_iters):
                A.plan(d)
            Rw = Rh @ A._ik.xmat[A.b["pelvis"]].reshape(3, 3)
            q4 = np.zeros(4)
            mujoco.mju_mat2Quat(q4, Rw.ravel())
            pose = dict(zip(A.joint_names, A.q_des))
            if A.g_qadr is not None:
                for i, s in enumerate("lr"):
                    for j, n in enumerate(girdle.NAMES):
                        pose[f"{n}_{s}"] = float(A.girdle_des[i][j])
            A.set_pose(d, pose, xy=c, quat=q4, pitch=p)
            if A.g_qadr is not None and not A.girdle_on:
                d.qpos[A.g_qadr] = A.girdle_des
            mujoco.mj_forward(m, d)
            off = self._lean_place_b(env, c, yaw, tilt, lift)
        pts = self._spots(env, th, ph, rh)
        hands = np.array([d.geom_xpos[A.hand_geoms[h]] for h in range(2)])
        return {"miss": float(np.linalg.norm(hands - pts, axis=1).max()), "off": off}

    def _tilt_build(self, env, c, yaw, theta, tilt, low) -> dict:
        """Pose the pair for the tilt start (see `start_tilt`): B pitched `tilt` x (1 - low) toward A, its lowest
        point `_clear` x (1 - low) off the clay, slid along the line between them until the trunks press
        `tilt_press`; A's trunk leaned back with it and its pelvis set back from its feet (Newton steps on the
        pair's centre of mass, fore-aft, over the soles' middle at this episode's weight; x (1 - low)); A's hands
        by its IK to the belt spot `theta`. B is not moved to the hands: "miss" is how far they are off."""
        from ..wrestler import SWIVEL_RANGE, PELVIS_PITCH_RANGE, geom_low
        from .. import girdle, recover
        A, B, d, m = env.me, env.opp, env.data, env.model
        k = 1.0 - float(clip(low, 0.0, 1.0))
        gap = self.pick_gap * float(clip((low - 1.0) / 0.5, 0.0, 1.0))
        tilt *= k
        clear = self._clear * k
        u = np.array([np.cos(yaw), np.sin(yaw)])
        phi = min(self.tilt_fit * tilt, PELVIS_PITCH_RANGE)
        th, ph = np.radians(theta), np.radians(self.spot_phi)
        rh = float(m.geom_size[A.hand_geoms[0]][0])
        ga, gb = self._press_geoms(env)
        arms = {f"shoulder_flex_{s}": 0.0 for s in "lr"} | {f"shoulder_abd_{s}": 1.5 for s in "lr"}
        A.set_pose(d, xy=c, yaw=yaw)
        B.set_pose(d, arms, xy=c + 1.5 * u, yaw=yaw + np.pi, pitch=tilt)
        mujoco.mj_forward(m, d)
        f0, h0, hands0 = A.targets_local[2:4].copy(), A.targets_local[4].copy(), A.targets_local[:2].copy()
        L = float(-f0[0, 2])
        hx, hz = float(h0[0]), float(h0[2])
        head = np.array([hx * np.cos(phi) - hz * np.sin(phi), h0[1], hx * np.sin(phi) + hz * np.cos(phi)])

        def pose_a(back, pts, iters):
            o, Rh, _ = A.heading(d)
            A.targets_local[:2] = hands0 if pts is None else (pts - o) @ Rh
            for i in range(2):
                A.targets_local[2 + i] = f0[i] + np.array(
                    [back, 0.0, L - np.sqrt(max(L * L - back * back, 0.01)) + self.tilt_crouch])
            A.targets_local[4] = head
            A.pelvis_pitch = -phi + A.pelvis_pitch_offset
            A.swivel = np.full(2, self.swivel * SWIVEL_RANGE)
            for _ in range(iters):
                A.plan(d)
            Rw = Rh @ A._ik.xmat[A.b["pelvis"]].reshape(3, 3)
            q4 = np.zeros(4)
            mujoco.mju_mat2Quat(q4, Rw.ravel())
            pose = dict(zip(A.joint_names, A.q_des))
            if A.g_qadr is not None:
                for i, s in enumerate("lr"):
                    for j, n in enumerate(girdle.NAMES):
                        pose[f"{n}_{s}"] = float(A.girdle_des[i][j])
            A.set_pose(d, pose, xy=c, quat=q4)
            if A.g_qadr is not None and not A.girdle_on:
                d.qpos[A.g_qadr] = A.girdle_des
            mujoco.mj_forward(m, d)

        def depth():
            worst = -1.0
            for i in range(d.ncon):
                g1, g2 = int(d.contact.geom1[i]), int(d.contact.geom2[i])
                if (g1 in ga and g2 in gb) or (g2 in ga and g1 in gb):
                    worst = max(worst, -float(d.contact.dist[i]))
            return worst

        def place_b():
            def at(s):
                B.set_pose(d, arms, xy=c + s * u, yaw=yaw + np.pi, pitch=tilt)
                mujoco.mj_forward(m, d)
                self._lift_b(env, clear - min(geom_low(m, d, g) for g in B.geoms))
                return depth()
            lo, hi = 0.0, 1.6                    # depth(lo) > press > depth(hi)
            for _ in range(16):
                mid = 0.5 * (lo + hi)
                if at(mid) > self.tilt_press:
                    lo = mid
                else:
                    hi = mid
            at(hi + (gap + self.tilt_press if gap > 0.0 else 0.0))

        def offset():
            lows = {int(g): geom_low(m, d, g) for g in A.foot_geoms}
            ground = min(lows.values())
            feet = [g for g, z in lows.items() if z <= ground + recover.CAP_LIFT]
            centre, _ = recover.support(env, A, feet)
            ma, mb = A.body.mass, self._w * self._mb * k     # (a B standing on the clay: not on A at all)
            com = (ma * d.subtree_com[A.b["pelvis"]] + mb * d.subtree_com[B.b["pelvis"]]) / (ma + mb)
            return float((com[:2] - centre) @ u)

        # the pelvis back: Newton steps from 0.15 m (the full-load median), the slope taken as A's upper body and
        # B moving back with the pelvis; then the hands to the spots (twice: B rests on A's trunk, the spots move)
        back, pts = 0.15 * k, None
        ma, mb = A.body.mass, self._w * self._mb * k
        slope = -(0.75 * ma + mb) / (ma + mb)
        pose_a(back, None, self.ik_iters)
        place_b()
        if k > 0.0:
            for _ in range(3):
                off = offset()
                if abs(off) < 0.01:
                    break
                back = float(clip(back - off / slope, -0.1, 0.45))
                pose_a(back, None, 15)
                place_b()
        for i in range(3):
            if i == 2:                           # (the arms on the belt moved the centre a little: once more)
                off = offset()
                if k <= 0.0 or abs(off) < 0.01:
                    break
                back = float(clip(back - off / slope, -0.1, 0.45))
            pts = self._spots(env, th, ph, rh)
            pose_a(back, pts, self.ik_iters)
            place_b()
        pts = self._spots(env, th, ph, rh)
        hands = np.array([d.geom_xpos[A.hand_geoms[h]] for h in range(2)])
        return {"miss": float(np.linalg.norm(hands - pts, axis=1).max()), "back": back, "off": offset(), "gap": gap}

    def _press_geoms(self, env):
        """The geoms a tilt start slides B in by (until the deepest of their A-B contacts is `tilt_press`): all of B's
        and A's but its arms and hands (posed onto the belt after). Until 2026-12-26 only the trunks (abdomen, chest,
        mawashi) counted, and B's legs could start inside A's: 4.4-5.7 cm (a_mawashi / b_thigh, a_thigh / b_shin)
        in 3 of 16 top-dial hold starts, one launching B 12 cm up as the contacts pushed apart."""
        m, A, B = env.model, env.me, env.opp
        arms = set(np.asarray(A.arm_geoms).tolist()) | set(np.asarray(A.hand_geoms).tolist())
        return ({int(g) for g in A.geoms} - arms), {int(g) for g in B.geoms}

    def _lift_b(self, env, dz):
        r = env.opp.root_q
        env.data.qpos[r + 2] += dz
        mujoco.mj_forward(env.model, env.data)

    def _spots(self, env, th, ph, off) -> np.ndarray:
        """(2, 3) world: the belt spots (theta round each end cap from A's side, phi up), `off` m out
        from the surface, ordered left hand, right hand (by where the hands are now)."""
        out = belt_spots(env, th, ph, off)
        hl = env.data.geom_xpos[env.me.hand_geoms[0]]
        if norm(out[0] - hl) > norm(out[1] - hl):
            out = out[::-1]
        return out

    def _cut(self, env) -> float:
        """How deep (m) any part of A cuts into B, the bellies pressed together aside."""
        d, m = env.data, env.model
        ra, rb = m.body_rootid[env.me.b["pelvis"]], m.body_rootid[env.opp.b["pelvis"]]
        worst = 0.0
        for i in range(d.ncon):
            c = d.contact[i]
            g1, g2 = int(c.geom1), int(c.geom2)
            r1, r2 = m.body_rootid[m.geom_bodyid[g1]], m.body_rootid[m.geom_bodyid[g2]]
            if {r1, r2} != {ra, rb}:
                continue
            n1, n2 = m.geom(g1).name, m.geom(g2).name
            if "abdomen" in n1 and "abdomen" in n2:
                continue
            worst = max(worst, -float(c.dist))
        return worst

    # ------------------------------------------------------------------ each physics step
    def perturb(self, env, dt):
        super().perturb(env, dt)
        self._lighten(env)
        if self._jolt_rng is not None:
            self._jolt_step(env, dt)

    def _jolt_step(self, env, dt):
        """The dummy's jolts (carry_jolt): applied each physics step at the body's centre of mass, as _lighten."""
        d, m = env.data, env.model
        if self._jolt is None:
            self._jolt_next -= dt
            if self._jolt_next > 0.0:
                return
            r = self._jolt_rng
            k = float(clip(self.carry_jolt, 0.0, 2.0)) * self._w * self._mb * 9.81   # past 1: difficulty.OVERSHOOT
            ang = r.uniform(-np.pi, np.pi)
            v = np.array([np.cos(ang), np.sin(ang), r.uniform(-0.3, 0.3)])
            v /= float(norm(v))
            if r.random() < 0.5:
                f, s = r.uniform(*self.jolt_shove) * k, r.uniform(*self.jolt_shove_s)
            else:
                f, s = r.uniform(*self.jolt_sway) * k, r.uniform(*self.jolt_sway_s)
            self._jolt = (int(r.choice(self._b_ids)), v * f, float(s))
        b, f, left = self._jolt
        mujoco.mj_applyFT(m, d, f, np.zeros(3), d.xipos[b].copy(), b, d.qfrc_applied)
        left -= dt
        if left <= 0.0:
            self._jolt = None
            self._jolt_next = float(self._jolt_rng.uniform(*self.jolt_gap))
        else:
            self._jolt = (b, f, left)

    def outside_forces(self, env) -> dict:
        """The jolt on B now (Stage.outside_forces): the replay's "pushes", so the gyoji's staff (else an arrow)
        shows it."""
        j = getattr(self, "_jolt", None)
        return {} if j is None else {int(j[0]): np.array(j[1], float)}

    def privileged_obs(self, env, i) -> np.ndarray:
        """For the critic (env.PUSH_PRIV, as Pushes'): the jolt on B now, in A's heading frame: force / A's weight,
        point relative to A's waist root, s left, on. Zeros without one."""
        out = np.zeros(PUSH_PRIV)
        if i != 0 or getattr(self, "_jolt", None) is None:
            return out
        b, f, left = self._jolt
        w, d = env.me, env.data
        o, Rh, _ = w.heading(d)
        out[0:3] = (f @ Rh) / (w.body.mass * 9.81)
        out[3:6] = (d.xipos[b] - o) @ Rh
        out[6], out[7] = left, 1.0
        return out

    def _lighten(self, env):
        """B's weight to `_w` x its own: each body pushed up by the rest, at its centre of mass."""
        d, m = env.data, env.model
        up = (1.0 - self._w) * 9.81
        if up <= 0.0:
            return
        for b in self._b_ids:
            mujoco.mj_applyFT(m, d, np.array([0.0, 0.0, up * float(m.body_mass[b])]), np.zeros(3),
                              d.xipos[b].copy(), b, d.qfrc_applied)

    def opponent_action(self, env):
        from ..wrestler import A_GRIP
        a = env.opp.hold_action()
        a[A_GRIP] = -1.0
        return a

    # ------------------------------------------------------------------ commands and help
    def command_obs(self, env, i):
        if i != 0:
            return self.opponent_command(env, i)
        c = np.zeros(CMD_DIM)
        if not (self._released and self.letgo_cue):         # the let-go cue: no goal once released
            c[C_GOAL] = (*env.heading_xy(0, [*self._shown, 0.0])[:2], 1.0)
        f = env.heading_xy(0, env.data.xpos[env.me.b["pelvis"]] + np.array([*self._face, 0.0]))[:2]
        c[C_FACE] = (*(f / max(float(norm(f)), 1e-6)), 1.0)
        return c

    def goal_spot(self, env):
        return self._shown

    def _at_drop(self, env) -> bool:
        if not self._drop:
            return False
        dist = self._goal_dist(env)
        if dist <= self.drop_r:
            return True
        r = float(norm(env.data.xpos[env.me.b["pelvis"]][:2]))
        return dist <= self.out_r and r >= self._edge_R - self.drop_r

    def _goal_dist(self, env) -> float:
        return float(norm(env.data.xpos[env.me.b["pelvis"]][:2] - self._goal))

    def _grip_prior(self, env, a):
        from ..wrestler import A_EFFORT, A_GRIP
        prior = np.full_like(a, np.nan, dtype=float)
        self._released = self._released or self._at_drop(env)
        prior[A_GRIP] = -1.0 if self._released else 1.0
        if self._lean_ep and not self._released:
            if self._lean_hold is None:
                self._lean_hold = env.me.hold_action().copy()
                self._lean_hold[A_EFFORT.start + 4] = 1.0      # the head (trunk chain) at full effort
            dims = list(self.lean_dims)
            if self._goal_dist(env) <= self.goal_r:
                dims += list(self.lean_gait)
            prior[dims] = self._lean_hold[dims]
        if self.ep_type == "carry" and not self._released:
            prior[list(self.carry_walk_dims)] = self._walk_label(env)
        elif self.ep_type == "carry" and self.letgo_stop:
            prior[list(self.carry_walk_dims)] = 0.0
        yaw = list(self.foot_yaw_dims)
        prior[yaw] = np.where(np.isnan(prior[yaw]), 0.0, prior[yaw])
        return prior

    def _hold_s(self) -> float:
        return float(self.hold_s_types.get(self.ep_type, self.hold_s))

    def _progress(self, env, dist: float) -> float:
        """Carry's hold pays' factor (see `prog_tau`): 1 outside a carry episode, after the release or at the goal."""
        if self.ep_type != "carry":
            return 1.0
        if self._prog_d is not None:
            a = min(1.0, env.dt / self.prog_tau)
            self._prog += a * ((self._prog_d - dist) / env.dt - self._prog)
        self._prog_d = dist
        ask = self.carry_walk_v * min(1.0, dist / self.walk_slow)
        if self._released or ask < self.prog_v0:
            return 1.0
        return float(clip(self._prog / ask, 0.0, 1.0))

    def _walk_label(self, env) -> np.ndarray:
        """The walk command (forward, left) asking A's gait for `carry_walk_v` toward the goal A is shown (heading
        frame), slowing inside `walk_slow` of the release spot."""
        A, d = env.me, env.data
        _, Rh, _ = A.heading(d)
        g = (np.array([*self._shown, 0.0]) - d.xpos[A.b["pelvis"]]) @ Rh
        v = g[:2] / max(float(norm(g[:2])), 1e-6) * self.carry_walk_v * min(1.0, self._goal_dist(env) / self.walk_slow)
        return np.asarray(A.gait.command_for(v, A.k), dtype=float)[:2]

    def imitation(self, env, prior, out):
        """Stage.imitation, but clipped to A's own action caps (the lean's head target sits past -1,
        wrestler.A_LO[12] -2), not +-1; the head effort's trust region `lean_effort_step` wide."""
        imi = Stage.imitation(self, env, prior, out)
        mask = imi["mask"]
        target = np.where(mask, np.nan_to_num(prior), np.asarray(out, dtype=np.float64))
        imi["action"] = np.clip(target, env.me.a_lo, env.me.a_hi)
        from ..wrestler import A_EFFORT
        head = A_EFFORT.start + 4
        dims, k = [], 1.0
        if mask[head] and self.lean_effort_step != 1.0:     # (only the lean labels set the head effort)
            dims, k = [head], float(self.lean_effort_step)
        walk = [i for i in self.carry_walk_dims if mask[i]]
        if self._released and self.letgo_stop:      # the release's grips with the walk's step
            from ..wrestler import A_GRIP
            walk += [i for i in range(A_GRIP.start, A_GRIP.stop) if mask[i]]
        if walk and self.carry_walk_step != 1.0:
            dims, k = dims + walk, max(k, float(self.carry_walk_step))
        if dims:
            imi["step"] = (dims, k)
        return imi

    def shape_action(self, env, a):
        self.steering = 0.0
        prior = self._grip_prior(env, a)
        k = self.hand_hold_level(env.t)
        if k > 0.0 and self._released and not self._own_release:   # the help carries out the release alone (the grips)
            self._helped = True
            from ..wrestler import A_GRIP
            grips = np.full_like(prior, np.nan)
            grips[A_GRIP] = prior[A_GRIP]
            out = self.apply_help(env, a, grips, 1.0, full=True, src="letgo")
            self._letgo_weigh()
            return out
        if k > 0.0 and self.ep_type == "carry" and not self._released:
            # the help walks A toward the edge (the walk dims alone, k of the way; 2026-12-24: two chunks of
            # the walk as a label alone left A standing, the walk action ~0.05 against the label's 0.67);
            # the whole prior (grips, lean, yaw) is imitated as on a labelled step
            self._helped = True
            walk = np.full_like(prior, np.nan)
            dims = list(self.carry_walk_dims)
            walk[dims] = prior[dims]
            out = self.apply_help(env, a, walk, k, src="help")
            if self.help_kind() == "imitate":
                imi = self.imitation(env, prior, out)
                imi["action"] = np.asarray(imi["action"]).astype(np.float32)
                self._imitate = tag_src(imi, "help")
            return out
        self.label_help(env, a, prior, "letgo" if self._released else "grip")
        self._letgo_weigh()
        return a

    def _letgo_weigh(self):
        """The release's imitation row (helped or a label) at `letgo_weight` times its weight."""
        imi = getattr(self, "_imitate", None)
        if self._released and imi is not None and self.letgo_weight != 1.0:
            imi["weight"] = float(imi.get("weight", 1.0)) * float(self.letgo_weight)

    # ------------------------------------------------------------------ reward
    def evaluate(self, env):
        return Stage.evaluate(self, env)

    def _full_pay(self) -> float:
        return (self.alive + self.bal_weight + self.head_weight + self.carry_pay + self.lift_pay + self.at_weight
                + self.belly_pay + (1.0 - self.gamma) * self.cap_phi)

    def _pair_xcom(self, env, borne: float) -> float:
        """The pair's extrapolated centre of mass (A plus the weight of B it bears) past A's soles, x leg."""
        return self._balance(env, borne)["k"]

    def _balance(self, env, borne: float, mine: bool = False) -> dict:
        """A's balance under the load: "k" the pair's extrapolated centre of mass (A plus the weight of B
        it bears) past A's soles along the way it strays, x leg (what the capture shaping pays on; < 0
        inside), "x" that point (world xy), "corners" the loaded soles' corners (world xy), and with `mine`
        "x_a", A's own extrapolated centre of mass, the load left out (for the viewer: the gap is the load's)."""
        from .. import recover
        from ..wrestler import geom_low
        from ..body import pelvis_height
        m, d, A, B = env.model, env.data, env.me, env.opp
        lows = {int(g): geom_low(m, d, g) for g in A.foot_geoms}
        ground = min(lows.values())
        feet = [g for g, z in lows.items() if z <= ground + recover.CAP_LIFT]
        centre, corners = recover.support(env, A, feet)
        ca, cb = d.subtree_com[A.b["pelvis"]], d.subtree_com[B.b["pelvis"]]
        va, vb = d.subtree_linvel[A.b["pelvis"]], d.subtree_linvel[B.b["pelvis"]]

        def xcom(mb):
            ma = A.body.mass
            com = (ma * ca + mb * cb) / (ma + mb)
            vel = (ma * va + mb * vb) / (ma + mb)
            h = max(0.3, float(com[2] - ground))
            return com[:2] + vel[:2] / np.sqrt(9.81 / h)

        x = xcom(borne / 9.81)
        off = x - centre
        n = float(norm(off))
        uu = off / n if n > 1e-6 else np.array([1.0, 0.0])
        edge = max(float((cc - centre) @ uu) for cc in corners)
        out = {"k": (n - edge) / pelvis_height(A.k, A.mods), "x": x, "corners": corners}
        if mine:
            out["x_a"] = xcom(0.0)
        return out

    def _borne(self, env) -> tuple[float, float]:
        """(B's scaled weight, N; the part of it A bears, N: what neither the clay nor A's shins and feet
        hold up). Weight B rests on A's lower legs counts as on the ground: a rigid B stood on A's feet
        (2026-12-20) was "carried" with no lift, which a real opponent's knees would never allow."""
        from ..strategies import ground_force
        weight = self._w * self._mb * 9.81
        b_geoms = set(np.asarray(env.opp.geoms).tolist())
        on_clay = ground_force(env, b_geoms)
        if self.legs_ground:
            on_clay += self._on_low_legs(env, b_geoms)
        return weight, float(clip(weight - on_clay, 0.0, weight))

    def _on_trunk(self, env, b_geoms: set[int]) -> float:
        """Upward force (N) A's trunk (belt, belly, chest) puts on B this step."""
        m, d = env.model, env.data
        if self._trunk_geoms is None:
            self._trunk_geoms = {m.geom(env.me.p + n).id for n in ("mawashi", "abdomen", "chest")}
        tg, f6, up = self._trunk_geoms, np.zeros(6), 0.0
        for ci in range(d.ncon):
            g1, g2 = int(d.contact.geom1[ci]), int(d.contact.geom2[ci])
            if g1 in tg and g2 in b_geoms:
                sign = 1.0
            elif g2 in tg and g1 in b_geoms:
                sign = -1.0
            else:
                continue
            mujoco.mj_contactForce(m, d, ci, f6)
            up += sign * float((d.contact.frame[ci].reshape(3, 3).T @ f6[:3])[2])
        return max(up, 0.0)

    def _on_low_legs(self, env, b_geoms: set[int], where: bool = False):
        """Upward force (N) A's shins and feet put on B this step; with `where`, (that, the contacts' point
        weighted by it, world xyz, or None)."""
        import mujoco
        m, d = env.model, env.data
        if self._low_geoms is None:
            self._low_geoms = {int(g) for g in env.me.geoms
                               if m.geom(int(g)).name[len(env.me.p):].startswith(("shin", "foot"))}
        low, f6, up, at = self._low_geoms, np.zeros(6), 0.0, np.zeros(3)
        for ci in range(d.ncon):
            g1, g2 = int(d.contact.geom1[ci]), int(d.contact.geom2[ci])
            if g1 in low and g2 in b_geoms:
                sign = 1.0                   # the force on geom2 is +f along the normal, geom1 to geom2
            elif g2 in low and g1 in b_geoms:
                sign = -1.0
            else:
                continue
            mujoco.mj_contactForce(m, d, ci, f6)
            u = sign * float((d.contact.frame[ci].reshape(3, 3).T @ f6[:3])[2])
            up += u
            if where and u > 0.0:
                at += u * d.contact.pos[ci]
        if not where:
            return max(up, 0.0)
        return max(up, 0.0), (at / up if up > 1e-6 else None)

    # ------------------------------------------------------------------ the replay's marks
    def help_meta(self, env):
        """The replay's "drill_help" (sumo/replay.py) besides its rows: Drills.help_meta's bodies, helped
        (the release help acted), type, and "carry" {b_kg: B's own mass, w: the share of it it weighs
        (carry_weight), mark: the carried share the hold at the goal needs, drop_share, drop_dwell, goal (world
        xy; sumo/replay.py turns it to Godot's [x, z]), goal_r, hold_s, hold_mean_s, drop (a drop episode: no
        hold), belly_cap}: the viewer's weight gauges, kg label and hold ring (weight_gauge.gd, carry_marks.gd)."""
        m, B = env.model, env.opp
        return {"helped": bool(getattr(self, "_helped", False)), "type": self.ep_type,
                "own_release": bool(getattr(self, "_own_release", False)),
                "b_head": int(B.b["head"]), "b_pelvis": int(B.b["pelvis"]), "a_head": int(env.me.b["head"]),
                "knees": [int(m.body(B.p + f"shin_{s}").id) for s in "lr"],
                "b_weight": round(self._w * self._mb * 9.81, 1),
                "carry": {"b_kg": round(self._mb, 1), "w": round(self._w, 3), "mark": 0.95,
                          "drop_share": self.drop_share, "drop_dwell": self.drop_dwell,
                          "goal": [round(float(v), 4) for v in self._goal[:2]], "goal_r": self.goal_r,
                          "hold_s": self._hold_s(), "hold_mean_s": self.hold_mean_s, "hold_clear": self.hold_clear,
                          "drop": bool(self._drop), "belly_cap": self.belly_cap}}

    def help_row(self, env):
        """This frame's "carry" [carried, carried, 0, 0] (weight_gauge.gd's lift row: no assist, no raw
        share apart), "kg" [kg A bears, the drop meter: the share of B's weight its feet bore over the last
        drop_dwell s / drop_share, dropped at 1 (before 2026-12-21's replays: the old clock's share)], "hold"
        [the carried share's mean over hold_mean_s (what the hold judges against "mark"), the hold's time / hold_s],
        "legs" [kg B rests on A's shins and feet (counted as on the clay), where (world xyz; replay.py: Godot's)]
        when over 0.5 kg, and "bal" [k, x, y, x_a, y_a, hull x0, y0, ...] (_balance: k x leg past the soles, the
        pair's and A's own extrapolated centre of mass and the loaded soles' convex hull, world xy; sumo/replay.py
        turns them into Godot's [x, z]), and "belly" [the share of B's weight A's trunk holds up: what the belly
        pay is on, full at belly_cap], for weight_gauge.gd and carry_marks.gd."""
        weight, borne = self._borne(env)
        carried = round(borne / max(weight, 1e-6), 3)
        belly = self._on_trunk(env, set(np.asarray(env.opp.geoms).tolist())) / max(weight, 1e-6)
        legs, at = (self._on_low_legs(env, set(np.asarray(env.opp.geoms).tolist()), where=True)
                    if self.legs_ground else (0.0, None))
        bal = self._balance(env, borne, mine=True)
        hull = _hull(bal["corners"])
        held = 1.0 if self._ok else min(self._held_t / self._hold_s(), 1.0)
        return {"carry": [carried, carried, 0.0, 0.0],
                "kg": [round(borne / 9.81, 1), round(min(self._low_t / self.drop_dwell, 1.0), 3)],
                "hold": [round(self._carr_mean, 3), round(held, 3)],
                "belly": [round(float(belly), 3)],
                **({"legs": [round(legs / 9.81, 1), *[round(float(v), 4) for v in at]]}
                   if at is not None and legs / 9.81 > 0.5 else {}),
                "bal": [round(float(bal["k"]), 3), *[round(float(v), 4) for p in [bal["x"], bal["x_a"], *hull] for v in p]]}

    def task_reward(self, env):
        from ..wrestler import geom_low
        d, A, B = env.data, env.me, env.opp
        t = self.terms
        weight, borne = self._borne(env)
        carried = borne / max(weight, 1e-6)
        bal, info = balance_reward(env, height_frac=0.7, moving=True)
        head, info["head_lat"] = self.head.step(env)
        dist = self._goal_dist(env)
        shaping = self._phi.step(env, self.phi_dist * float(np.exp(-dist / self.phi_scale)))
        at = float(np.exp(-(dist / self.at_scale) ** 2))
        b_low = max(0.0, min(geom_low(env.model, d, g) for g in B.geoms))
        lift = float(clip(b_low / self.lift_h, 0.0, 1.0))
        c3 = carried ** 3
        prog = self._progress(env, dist)
        info["progress"] = prog
        belly = self._on_trunk(env, set(np.asarray(B.geoms).tolist())) / max(weight, 1e-6)
        t["belly"] = self.belly_pay * float(clip(belly / self.belly_cap, 0.0, 1.0)) * c3 * prog
        t["carried"], t["lift"] = self.carry_pay * c3 * prog, self.lift_pay * lift * prog
        t["at_goal"], t["shaping"] = self.at_weight * at * c3, shaping
        r = ((self.alive + self.bal_weight * bal + self.head_weight * head) * prog + t["carried"] + t["lift"]
             + t["at_goal"] + shaping + t["belly"])
        k = self._pair_xcom(env, borne)
        t["capture"] = self._cap.step(env, self.cap_phi * float(np.exp(-max(0.0, k) / self.cap_scale)))
        info["pair_xcom"] = k
        r += t["capture"] + (1.0 - self.gamma) * self.cap_phi
        grips = sum(int(g.active and g.body in B.body_ids) for g in A.grips[:2])
        info.update(carried=carried, belly=belly, b_low=b_low, goal_dist=dist, grips=grips, grips0=self._grips0, w=self._w,
                    drop=float(self._drop), **{f"start_{k}": v for k, v in self._start.items()
                                               if not isinstance(v, list)})
        # success: held at the goal unbroken (the carried share's mean over the last hold_mean_s s under 0.95, or a
        # step off the spot, starts over: pulsing the dummy off the clay a moment at a time added up to a pass,
        # 2026-12-20; judging each step alone failed every training episode on exploration noise's dips, 2026-12-21)
        if self._carr is None:
            self._carr = np.zeros(max(1, int(round(self.hold_mean_s / env.dt))))
            self._lows = np.zeros_like(self._carr)
        self._carr[self._carr_i % len(self._carr)] = carried
        self._lows[self._carr_i % len(self._lows)] = b_low
        self._carr_i += 1
        n = min(self._carr_i, len(self._carr))
        carr_mean = float(self._carr[:n].mean())
        self._carr_mean, self._low_mean = carr_mean, float(self._lows[:n].mean())
        info["low_mean"] = self._low_mean
        if not self._lifted and carried >= 0.95 and b_low >= self.hold_clear:
            self._lifted = True
        info["lifted"] = float(self._lifted)
        if (self._ok_t is None and dist <= self.goal_r and carr_mean > 0.95 and self._low_mean >= self.hold_clear
                and not self._drop):
            self._held_t += env.dt
            if self._held_t >= self._hold_s():
                self._ok, self._ok_t = True, env.t
        elif self._ok_t is None:
            self._held_t = 0.0
        info["task_ok"] = self._ok
        if self._ok_t is not None and self._cuttable:
            self.cut = env.t - self._ok_t >= self.cut_after
        # B on the clay: out (a win at the edge goal) or dropped (anything but its feet down, or its
        # feet bearing `drop_share` of its weight on average over the last `drop_dwell` s: a running mean, since a
        # clock that started over on any step above the share was beaten by pulsing B up a moment at a time,
        # 2026-12-20). _low_t: the window's sum of feet shares / drop_share, in s (dropped at drop_dwell)
        touched = env.events["floor_geoms"][1]
        if self._feet is None:
            self._feet = np.zeros(max(1, int(round(self.drop_dwell / env.dt))))
        self._feet[self._feet_i % len(self._feet)] = 0.0 if self._pick_ep else 1.0 - carried
        self._feet_i += 1
        self._low_t = float(self._feet.sum()) * env.dt / max(self.drop_share, 1e-6)
        if self._feet_i < len(self._feet):              # not a whole drop_dwell s seen yet
            self._low_t = min(self._low_t, self.drop_dwell * (1.0 - 1e-6))
        # (the drop clock trips with B off the clay too: weight on A's shins and feet feeds it, and B stood
        # there ran the clock out undropped, 2026-12-21)
        if (touched and (env.events["out_of_ring"][1] or any(g not in B.foot_geoms for g in touched))
                or self._low_t >= self.drop_dwell):
            if env.events["out_of_ring"][1] and self._drop and (self._released or self._goal_dist(env) <= self.out_r):
                n = max(0, int(round(min(self.max_time - env.t, 1e6) / env.dt)))
                bonus = self.win_bonus + self._full_pay() * (1.0 - self.gamma ** n) / (1.0 - self.gamma)
                t["win"] = bonus
                info.update(win=True, task_ok=True)
                return float(r + bonus), True, info
            t["dropped"] = -self.drop_penalty
            info.update(dropped=True, task_ok=False)
            return float(r - self.drop_penalty), True, info
        return float(r), False, info


def _hull(pts) -> list:
    """The convex hull of world xy points, counter-clockwise (Andrew's monotone chain)."""
    p = sorted({(float(x), float(y)) for x, y in pts})
    if len(p) < 3:
        return p

    def half(seq):
        out = []
        for q in seq:
            while len(out) >= 2 and ((out[-1][0] - out[-2][0]) * (q[1] - out[-2][1])
                                     - (out[-1][1] - out[-2][1]) * (q[0] - out[-2][0])) <= 0.0:
                out.pop()
            out.append(q)
        return out[:-1]
    return half(p) + half(p[::-1])
