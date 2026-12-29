"""Strategy slots (docs/strategies.md): what the strategy code `z` can ask for, each
named slot's per-step shaping, the finishes that count as playing it, and its
per-bout descriptor.

`z` is a one-hot over K = env.STRAT_K slots (all zero = "your call"). The named
slots come first, in SLOTS order; the rest are free slots (no meaning yet, filled by
the discriminator later). The same code serves the drill rungs (stages.Drills,
against a standing opponent) and, later, the bout rungs (`sumo_styles`), so a slot
means the same thing in both.

Shaping is small next to a win and is scaled by the stage's `style` dial. It counts
only for the slot being played, so the slots are pushed apart.

    push      steady push from my hands / forearms on their trunk, head or arms
              (not spikes); a small cost for holding the mawashi. A win needs that
              push to have done the work: `PUSH_HAND` x my weight on average over
              the `PUSH_WINDOW` s before they last touched me (a chest-first
              push-out is still oshidashi to kimarite.classify, so the finish
              alone can't tell; ending the window at the last touch, not the
              finish, keeps a backward fall's airtime out of it), or a shove that
              tipped them: the push (smoothed over `PUSH_SHOVE_DT` s) peaking at
              `PUSH_SHOVE` x my weight in the `PUSH_WINDOW` s before they tipped
              (their capture point `PUSH_TIP` m past the middle of their feet, away
              from me; any time they did) or went down (pelvis under `PUSH_UP` of its
              start height: a pushed B can buckle without leaning that far). drills_simple 2026-11-19: B tipped ~1 s into contact from one
              shove of 13-37% of my weight, then took 1-1.5 s to land, so the mean
              read 3-8% and no push won
    strike  each open-hand strike on their head / trunk / upper arms (not the mawashi),
              paid by its arm_smack (strikes.py: the hand's speed relative to my own
              chest; full at `STRIKE_BLOW`) when it ends; only while I keep
              my balance; capped per second; each fist strike costs (STRIKE_FIST,
              since 2026-12-08; before, the stamina a blow drained paid); both
              graded by how open the hand was (STRIKE_OPEN). A win: a push / thrust
              finish after `STRIKE_WIN_BLOWS` open blows of `STRIKE_HIT` (arm_smack),
              each wound up `STRIKE_TRAVEL` m (since 2026-12-13), before they went over (since 2026-12-12; one blow, or the stamina
              drained, was enough before, and a run-in collision passed)
    belt     hands holding their mawashi (more for both, and for inside grips)
    dodge     my sideways offset off their line of travel while they come on (pays
              each step until they pass me, so an early sidestep earns most), less
              a cost on my speed toward them past a small allowance (DODGE_CLOSE_*:
              aside, back or a little forward is free, charging in is not);
              a brief touch is fine (a nudge as they pass helps), a long one costs
              (DODGE_TOUCH_*: each step touching past DODGE_TOUCH_GRACE s). A win is any
              finish once they got to me (`reached`, below), their own falls and
              step-outs included, and only clean (a touch of DODGE_TOUCH_MAX s at
              most, my mean speed toward them DODGE_CLOSE_MAX m/s at most); the
              drill's charging B walks a fixed world direction (stages.Drills)
    pull      drawing them forward off their feet: potential-based (gamma Phi' - Phi,
              Phi = `PULL_PHI` x their capture point's distance past the middle of
              their feet toward me, full at `PULL_REACH`), so it pays the forward
              lean I bring about and takes it back if it is lost, and nothing pays
              moving fast (until 2026-11-19: my speed back x theirs on, per step,
              which a backward run into a fall farmed). Where the stage gives it a
              `yank` weight (rung `drills_advanced`, against a standing opponent too),
              plus the yank: the force my grips pull them toward me with (YANK_FORCE x
              my weight, tanh), so reaching, gripping and pulling pay before they move;
              a potential too (YANK_PHI, since 2026-11-23), so holding still pays nothing
              With `free_lean` (stages.Drills `pull_free_lean`, since 2026-12-07) the lean counts only
              from first touch and only as far as I'm not holding them up (my contact push on them)
    lift     lifting them by the belt: the share of their weight I carry
              (`lift_share`: Newton on their whole body, counted while they aren't
              dropping and, until a first lift, I'm not driving in; see LIFT_DROP),
              paid while I hold their mawashi, plus a bonus while they are clear of
              the clay. A win is tsuridashi / tsuriotoshi, or a yorikiri /
              yoritaoshi made while carrying `LIFT_ASSIST` of their weight (the
              half lift that takes the grip out of their soles counts too)

A drill win counts for the slot by what happened at the finish (`fits`: the slot's
elements, from kimarite.features), not by the kimarite name, which stays a label (since
2026-11-19: names fitting a slot's set mislabelled pushes as pull and pull-downs as
pushes, and one finish can be both). A finish can fit several slots:

    push      they go down or out moving away from me (`loser_away` > kimarite.AWAY)
    pull      they go down or out still coming forward (their own facing,
              `loser_fwd` > kimarite.CARRY_ON) or onto me (`loser_away` < -AWAY),
              with me not driving into their front (`winner_into`, my speed against
              their facing, under their forward speed; onto me: under AWAY): backing
              off, turning, stepping aside, pivoting them round; or down onto their
              front without being driven back (kimarite.onto_front), however I moved
    belt      a hand of mine held their mawashi into the finish (`belt_hands`)

    push      push, and my hands / forearms did it (`PUSH_HAND`, `PUSH_SHOVE` above)
              or I drove them on the belt
    strike  push, after repeated blows (`STRIKE_WIN_BLOWS` of `STRIKE_HIT`)
    pull      pull (belt holds included)
    belt     belt (or a FINISHES["belt"] name: a throw from the belt)
    lift     a lift finish, or a belt finish while carrying `LIFT_ASSIST`
    dodge     they got to me (any finish, theirs included), cleanly

"Got to me" (`reached`, tracked in every episode, any slot): their pelvis came level,
along their line of travel, with mine, with where I started, or with anywhere I stood in
the last DODGE_TRAIL s, while that spot is within DODGE_NEAR m of their line and I'm
DODGE_BESIDE m or more off it. At the tachiai (before we first touched or within
TACHIAI_S s of it) their line is the stage's charge line when it sets one; later it is
their own direction of travel, at DODGE_COMMIT m/s or more, and only while I hold no
grip on them (a clinch's shuffle is no inashi): they went at me, or where I just was, and I wasn't there.
An untouched finish before that is a hiwaza (SELF_INFLICTED: nobody's); one after it is
a dodge, a henka if they got to me at the tachiai (before we first touched or within
TACHIAI_S s of it), an inashi if later (descriptors dodge_henka / dodge_inashi).

FINISHES (kimarite names grouped by the slot whose play they come from) is kept for
the names' grouping in reports.
"""
from __future__ import annotations

import os
from collections import deque

import numpy as np

from .env import STRAT_K
from .shaping import Potential
from .kimarite import AWAY, CARRY_ON, HAND, HEAD, MAWASHI, TORSO, onto_front
from .mathutil import clip, norm


def elements(f: dict) -> dict[str, bool]:
    """What a finish (kimarite.features) involved, slot by slot's vocabulary (module
    docstring): push, pull, belt. Missing features read as not."""
    away = float(f.get("loser_away", 0.0))
    adv = float(f.get("winner_into", f.get("winner_adv", 0.0)))
    fwd = float(f.get("loser_fwd", 0.0))
    # still coming forward faster than I move into their front (a pushed B goes backward: a
    # pivot swinging them round moves my hips their way too), or coming onto me while I don't
    return {"push": away > AWAY,
            "pull": (fwd > CARRY_ON and adv < fwd) or (away < -AWAY and adv < AWAY) or onto_front(f),
            "belt": int(f.get("belt_hands", 0)) > 0}


# append only: the index is the input. offensive_legs (2026-11-23, the first free slot): my legs against
# theirs, kick / sweep / hook (docs/strategies.md "Attacks on the legs"), judged by LegsWatch
SLOTS = ("push", "strike", "belt", "dodge", "pull", "lift", "offensive_legs")
assert len(SLOTS) <= STRAT_K
OWN = "own"            # z = 0: "your call"

# The slots were named for sumo styles until 2026-11-23 (oshi, tsuppari, yotsu, henka, hiki,
# tsuri), but they are the pillars, not the styles: push, strike, belt, dodge, pull, lift.
# Old names still read (episode types, goals, run files, replays) through `renamed`.
LEGACY = {"oshi": "push", "tsuppari": "strike", "yotsu": "belt", "henka": "dodge", "hiki": "pull",
          "tsuri": "lift", "hiki_still": "pull_still"}


def renamed(name):
    """A slot or episode type under its current name (old names mapped, others as they are)."""
    return LEGACY.get(name, name) if isinstance(name, str) else name

FINISHES = {
    "push": {"oshidashi", "oshitaoshi", "tsukidashi", "tsukitaoshi"},
    "strike": {"tsukidashi", "tsukitaoshi", "oshidashi", "oshitaoshi"},   # and the drain (below)
    "belt": {"yorikiri", "yoritaoshi", "uwatenage", "shitatenage", "tsuridashi", "tsuriotoshi", "kimedashi",
              "sukuinage", "uwatedashinage", "shitatedashinage", "okuritsuridashi", "okuritsuriotoshi"},
    "pull": {"hatakikomi", "hikiotoshi", "katasukashi", "tsukiotoshi", "kotenage"},
    "lift": {"tsuridashi", "tsuriotoshi", "okuritsuridashi", "okuritsuriotoshi"},   # and a carried yorikiri (LIFT_ASSIST)
}
# finishes that are nobody's doing: they lost it on their own (data/bout_endings.json's "untouched" branch);
# isamiashi is one only there: overrunning a sidestep with contact is named isamiashi too and stays a win
SELF_INFLICTED = {"fumidashi", "koshikudake", "tsukite", "tsukihiza"}


def self_inflicted(kimarite: str | None, f: dict | None = None) -> bool:
    """Did they lose it on their own (SELF_INFLICTED, or an untouched isamiashi; missing features: untouched)?"""
    if kimarite == "isamiashi":
        from . import endings
        return endings.derived("untouched", f or {})
    return kimarite in SELF_INFLICTED
# twist-downs (kimarite.name's spun finishes held by the arm, torso or nothing, not the belt): a pull's
# when not a push (SlotTracker.pushed, push's own test). Since 2026-11-23: a pressing B swung down
# by the arm (kotenage) often ends with its hips sliding away from me as it drops to its knees, which
# elements()'s speeds read as no pull; in pull_still probes every such kotenage had hand_push
# 0-0.12 and no shove (push wins need 0.15 / 0.12), and looked like B pulled down in front of me
TWIST_DOWNS = {"kotenage", "tsukiotoshi", "katasukashi", "okurinage"}   # (okurinage: those from behind)

# push's push: my hands + forearms on their head / trunk / arms (kimarite.FinishTracker
# "push"; until 2026-11-19 hands alone, on head / trunk alone)
PUSH_FORCE = 0.6        # x my weight: push that pays in full
PUSH_HAND = 0.15        # x my weight: mean push over PUSH_WINDOW for a push win
PUSH_WINDOW = 1.0       # s up to their last touch of me (until 2026-11-19: up to the finish)
PUSH_KEEP = 4.0         # s of push history kept (the last touch can be a while before the finish)
PUSH_SHOVE = 0.12       # x my weight: the smoothed push peak before they tipped, for a push win
PUSH_SHOVE_DT = 0.1     # s the shove's push is averaged over (one contact spike is not a shove)
PUSH_TIP = 0.25         # m their capture point past the middle of their feet, away from me: tipped
                        # (0.15 at first: a B drifting back on its own sat at 0.15-0.22 before any shove)
PUSH_TIP_LATE = 0.2     # s past the tip the shove may still land (the capture point leads the push's effect)
PUSH_TIP_RESET = 0.05   # m: back under this, they caught themselves (a later tip counts again) ...
PUSH_UP = 0.8           # ... if their pelvis is still this share of its start height; under it they
                        # went down (also a moment the shove may come before). Until 2026-11-19 a
                        # recovery forgot the tip: as they landed, A's and B's centres crossed and
                        # flipped "away from me", forgetting real tips, and a B shoved 0.13-0.2 m back
                        # who buckled never tipped at all (5 of 6 helped push falls without a win)
DODGE_SIDE = 0.6        # m off their line (pelvis): the dodge shaping pays in full (median pair meets at ~0.6)
# dodge: a cost on closing in on them while they come on (since 2026-11-23). A dodge clears their
# line by stepping aside, aside and a little forward, or aside and back; any of those is free up to
# DODGE_CLOSE_ALLOW m/s of my speed toward them, and the cost grows to DODGE_CLOSE_W a step at
# DODGE_CLOSE_REF m/s past that. Measured 2026-11-23 (drills_advanced 20M snapshot, 48 seeds each,
# gate and B aimed 1-2 m aside): A closed at 0.8 m/s on average (peaks ~1.6) in every dodge,
# wins and losses alike, so the wins were where B happened to be, and A meeting B at speed made
# the falls and the head-on pushes
# dodge: they "got to me" (since 2026-12-07; it replaced "passed", their pelvis beyond mine, and
# "turned aside", DODGE_FIN_*, both from 2026-11-23): their pelvis came level, along their line,
# with mine, my start or any spot on my trail of the last DODGE_TRAIL s (about their reaction time:
# a spot I left longer ago they could have steered for), the spot within DODGE_NEAR m of their line
# (the drill aims B up to 1 m beside A's start) and me DODGE_BESIDE m or more off it then (I left)
DODGE_TRAIL = 0.5       # s
DODGE_NEAR = 1.2        # m
DODGE_BESIDE = 0.35     # m
DODGE_COMMIT = 0.3      # m/s: after the tachiai, their speed as they come level (a lunge, not a clinch's shuffle).
# Probe 2026-12-07 (drills_advanced, 48 gate seeds): judged on the drill's charge line with no bar, 7 of 48
# "came level" 2-10 s into a clinch at 0.1-0.4 m/s; at the tachiai the bar would drop real dodges (B came
# level at 0.04-1.0 m/s with a hand-hold, mostly after brushing A)
TACHIAI_S = 1.0         # s after our first touch: still the tachiai (a henka), later an inashi
# and only a clean dodge counts (since 2026-11-23, after looking at the replays: A
# meeting B at speed and driving it over, aside or after it passed, is no dodge): touching them for
# no more than DODGE_TOUCH_MAX s in all (a brief touch; a grip let go quickly), and my mean speed
# toward them while they came on (descriptor dodge_close) no more than DODGE_CLOSE_MAX m/s
DODGE_TOUCH_MAX = 0.5   # s
DODGE_CLOSE_MAX = 0.3   # m/s
DODGE_CLOSE_ALLOW = 0.2  # m/s
DODGE_CLOSE_REF = 0.6    # m/s past the allowance
DODGE_CLOSE_W = 1.0
# dodge: a cost on a long touch (since 2026-11-23, late): DODGE_TOUCH_W a step touching them once
# I've touched them DODGE_TOUCH_GRACE s in all (under DODGE_TOUCH_MAX, so letting go in time costs
# little). From the old close start (0.8-1.0 m, to 2026-12-08) A stopped charging, and most dodges
# then failed on A grabbing B as it went by and wrestling it down over 1-3 s
DODGE_TOUCH_GRACE = 0.3  # s
DODGE_TOUCH_W = 0.5
BELT_INSIDE = 0.25     # extra per inside (shitate) belt grip
# strike's pay (since 2026-12-08): each open-hand blow on their head / trunk / upper arms pays
# STRIKE_PAY x min(1, smack / STRIKE_BLOW) as it ends, and each fist strike on them costs STRIKE_FIST x
# the same share. Until then a blow paid STRIKE_SCALE (8) x the stamina it drained, ~0.01 a blow (~0.08):
# invisible. Probe (live latest, gate dials, unhelped, seeds 7000-7023): 0 wins, 19 knock-overs paid
# +8-10 of progress each, every one of the policy's 41 strikes a fist (belly, mawashi, thighs), none paid
STRIKE_PAY = 1.0
STRIKE_FIST = 1.5
# graded by how open the hand was (since 2026-12-08, later): a blow's openness o runs from 1 at grip command
# STRIKE_OPEN[0] (fist_grip: open) to 0 at STRIKE_OPEN[1] (a full fist); on their head / trunk / upper arms it
# pays share x (STRIKE_PAY x o - STRIKE_FIST x (1 - o)), anywhere else it costs share x STRIKE_FIST x (1 - o).
# With the 0.2 line alone the pay and cost were flat where the policy's hand sat: after 3.5M steps its grip on
# strike's labelled steps was still +0.08 (command 0.54, fist), about 17 noise stds (0.04) from the -0.6 an
# open blow needs, so its own tries never landed one and PPO saw no difference. Graded, a fist at 0.54 nets
# about -0.05 a full blow (STRIKE_FIST 0.5 -> 1.5 so it stays negative) and every bit more open pays ~3 per
# unit of command. Probe 14:41 snapshot (seeds 7000-7023, gate dials, unhelped): 0 open blows of 63
STRIKE_OPEN = (0.2, 1.0)
STRIKE_STALL_MIN = 100.0   # N: an open blow this hard (smack) restarts strike's stall clock (stages.Drills)
STRIKE_CAP = 1.5      # reward per second at most (the open blows' pay)
STRIKE_BAL = 0.5      # balance_reward floor below which a blow pays nothing
STRIKE_DRAIN = 0.12   # their body stamina my blows must drain for a strike win, or ... (until 2026-12-12; descriptor now)
STRIKE_BLOW = 300.0   # ... N: one open-hand blow (until 2026-12-12; now where a blow's pay is full) on their head / trunk / upper arms (STRIKE_ARMS) this hard (smack) in the
                        # PUSH_WINDOW s before they tipped or went down (as push's shove; probe
                        # 2026-11-19, helped thrusts: B went down after 2-4 blows of 300-800 N,
                        # ~2 s in, having lost 0.01-0.04 of stamina)
# the parts a STRIKE_BLOW may land on: their head and trunk (strikes.REGIONS) and, since 2026-11-23,
# their upper arms (a slap there still jolts the body: strike_lab's recordings, 120 helped episodes,
# had 50 of their 238 blows over 300 N on an upper arm, B's arms in front of its chest). Forearms and hands don't count
# (a guard), nor do blows below the waist: strike_lab arms_gate / arms_d0 (2026-11-23, 120 helped
# episodes) won no more with the arms counted, 55 / 56 of 60 either way; the arm blows that came
# before a failed finish were forearms (giant 9002 1571 N, tall_light 9000 323 N)
STRIKE_ARMS = ("upper_arm_l", "upper_arm_r")
STRIKE_MATCH = 0.25     # s: an impact ending this soon after my strike ended is that strike's
# since 2026-12-12 a strike win takes STRIKE_WIN_BLOWS separate open-hand blows, each of STRIKE_HIT N or more
# by its arm_smack (strikes.py: the hand's speed relative to my own chest, so the body running in adds nothing),
# on their head, trunk or upper arms but not the mawashi, landed before they went over; the pay is graded by
# arm_smack too. Until then a win took one open blow of STRIKE_BLOW by its smack (the hand's world speed) or
# STRIKE_DRAIN of their stamina. Probe (live snapshot 2026-12-12, gate dials, unhelped, seeds 7000-7023): 15 wins
# of 24, all over in 1.5-2.6 s, each from 1-2 "blows" of 400-2100 N at ~2 m/s hand speed while A's pelvis moved
# 0.1-2.0 m/s: A ran in, hands (or head) first, and the dummy went over from the one collision; some on the mawashi
# 300 N since 2026-12-13 (150 until then): what's asked is thunderous hits; the swing help's counted blows land at a
# median ~600 N (strike_lab, 1.5 Hz)
STRIKE_HIT = 300.0
STRIKE_WIN_BLOWS = 3
# since 2026-12-13 a blow counts (and pays in full) only if the hand was drawn back for it: STRIKE_DRAW m nearer my
# chest since that hand's last strike (strikes.py `draw`); the pay grows with the draw up to it. Probe (live latest
# 2026-12-13, gate dials, seeds 7000-7023): most "blows" after the first were contact chatter during one shove, 0.00-
# 0.05 m drawn and 0.02-0.09 s apart, so 12 of 24 unhelped episodes counted 3 blows of 150 N; with the draw, 1 of 24
# (helped thrusts, `thrust_back` 0.3 m: draws to 0.45 m). stages.Drills braces strike's dummy until they are in.
# Since 2026-12-13 (later) the hand's `travel` in place of the draw (strikes.py: how far it came, in my chest's frame,
# since its last strike), at least STRIKE_TRAVEL: a straight pull back is caught between my belly and their chest
# (the giant's hand got back only to 0.54 m from its chest, 4% of its jabs counted), a wind-up out to the side
# isn't. Real strikes travel ~0.4-0.8 m; strike_lab (live latest, helped, 30 episodes): the 3 Hz jab counted 18%
# of its strokes at 0.3 m, the 1.5 Hz swing 35-44%, its counted blows travelling ~0.8 m. Events without a
# travel (older replays) use their draw
STRIKE_TRAVEL = 0.3
# a blow's pay grows with its travel's share of STRIKE_TRAVEL to this power (since 2026-12-14; 1 until then). Probe
# (live latest, strike difficulty 0.49, unhelped, 20 episodes): 14.4 short blows (< 0.3 m, median travel 0.08 m)
# an episode were paid 1.3 in all, the 2.2 wound-up ones 1.5: patting paid as well as striking. Squared, a
# 0.08 m pat earns 7% of a full blow's pay rather than 27%
STRIKE_DRAW_POW = 2.0
# lift. scripts/lift_probe.py (a scripted two-hand belt lift across the eval bodies):
# where both grips latch, 0.3-0.65 of their weight is carried for 0.5 s, the grips
# alone pull up to ~2x it. scripts/lift_lab.py (CMA-ES over the plan) found full lifts
# on lighter bodies (median lifts tiny: 91% for 1 s, 0.52 s off the clay), ~0.6-0.7
# between equals, little for giant / short_heavy lifters.
LIFT_BELT = 0.15       # per hand on their mawashi
LIFT_CARRY = 0.8       # x carried share past LIFT_FLOOR (rescaled to 0..1), with a belt grip
LIFT_FLOOR = 0.1       # carried share that pays nothing: contact noise and bumping read ~0.15 at peaks
LIFT_AIR = 0.4         # while they are off the clay, carried >= LIFT_AIR_MIN, not falling
LIFT_AIR_MIN = 0.9
LIFT_ASSIST = 0.3      # mean carried share over the last LIFT_WINDOW s for a carried yorikiri
LIFT_WINDOW = 1.0      # s
LIFT_SMOOTH = 0.2      # per-step EMA weight on the raw carried share (~0.1 s at 50 Hz)
# lift's pay and win read `lift_share` (since 2026-12-08), not `carried`: by Newton on their body a fall
# held up by my belt grip reads as carried (live replay 2026-12-07 23:39: A walked a standing B over
# backwards, never lifting, carried rising to 0.48 and the step's pay with it), and so does walking them
# back with the assist pulsing (23:43, yorikiri). The share counts their carried weight only while their
# centre of mass isn't dropping (full above LIFT_DROP[0] m/s, none below [1]) and, until it has reached
# LIFT_FREE once (tsuridashi after that), while my centre of mass isn't driving at them (full under
# LIFT_DRIVE[0] m/s, none over [1]: the stage's assist gate), averaged over LIFT_PAY_TAU s so bursts don't pay
LIFT_DROP = (-0.1, -0.3)
LIFT_DRIVE = (0.1, 0.35)
LIFT_FREE = 0.6
# ... except while their centre of mass rises (LIFT_RISE m/s: none at [0], full at [1]) or their feet are
# off the clay: a B going up isn't being driven over, so carrying them out while I walk counts (since
# 2026-12-08; before, a lift walked out as yorikiri read ~0 and failed: saved_drills_advanced_lift_fail_20261208_142924)
LIFT_RISE = (0.05, 0.15)
LIFT_PAY_TAU = 0.4
# the lift's form (since 2026-12-08, with the stage's lift script): with both hands on their mawashi,
# LIFT_SINK a step while my hips are under theirs (full LIFT_SINK_DEPTH m under), for at most LIFT_SINK_S s
# in all and only until the lift is free (LIFT_FREE); and LIFT_LEGS x my centre of mass's rise speed
# (full at LIFT_LEGS_V m/s) while I carry over LIFT_FLOOR of their weight (raw, this step): the thighs
# lifting them. Sinking while holding hangs me on them (LIFT_LEAN), so bobbing doesn't pay
LIFT_FORM = False      # off with the stage's lift script (stages.DrillsAll.lift_script); $SUMO_LIFT_FORM=1 on
LIFT_SINK = 0.15
LIFT_SINK_DEPTH = 0.1
LIFT_SINK_S = 1.0
LIFT_LEGS = 0.5
LIFT_LEGS_V = 0.3
# and the other sign (since 2026-12-08): my weight on them costs as their weight on me pays. Only I touch
# them besides the clay, so their ground force past their weight is my weight hung on them, the same
# number as my feet bearing less than my own (Newton's third law). `lift_lean` is that share of their
# weight (averaged over LIFT_PAY_TAU, past LIFT_FLOOR, rescaled), costing LIFT_LEAN a step, held or not.
# scripts/lift_check.py (latest at 23:32, helped): my feet took -0.29..+0.19 of their weight while
# holding their belt, under 0 in 19 of 23: leaning on them, the opposite of a lift
LIFT_LEAN = 0.8
# legs (planned slot, docs/strategies.md "Legs"; scripts/leg_lab.py): B down off a leg I worked on.
# Broader than kimarite's trip names (none of the lab's hooks and grabs got one): some leg of theirs
# was touched by my leg or foot (LEGS_TOUCH N or more) or held by my hand while its foot still bore
# weight (LEGS_LOADED of half their weight or more), within LEGS_LEAD s of the finish, and over the
# last LEGS_WINDOW s that foot carried LEGS_UNLOAD or less on average: I worked on the leg, then they
# went down off it. Without the "still bore weight" (first try, 2026-11-23), the 20M drills_advanced
# policy's own / belt / lift episodes passed 5 of 58 finishes: legs tangling as a pushed B fell
LEGS_WINDOW = 0.5       # s
LEGS_TOUCH = 50.0       # N, my leg / foot on that leg of theirs (kimarite.LEG_FORCE is 80 over both legs)
LEGS_UNLOAD = 0.3       # mean ground force on that foot / half their weight
LEGS_LOADED = 0.5       # the foot's load share while I work on its leg
LEGS_LEAD = 1.0         # s before the finish the work may come
LEGS_NAMES = {"sotogake", "uchigake"}   # kimarite's trips count as they are
# ... and not a belt or push finish with a leg in the way (since 2026-11-23: the lab's passes
# included B toppled back by my hands on their belly while my foot blocked theirs): over the last
# LEGS_WINDOW s no hand of mine on their mawashi, and my hands' push (as push's, kimarite
# FinishTracker "push") under PUSH_HAND x my weight on average and under PUSH_SHOVE at its
# PUSH_SHOVE_DT peak
# pull's yank (SlotTracker `yank` weight, 0 = off: stages.Drills 0, DrillsAll > 0): the
# horizontal force my grips pull them toward me with, tanh(F / (YANK_FORCE x my weight))
YANK_FORCE = 0.3
# ...paid as a potential since 2026-11-23 (gamma Phi' - Phi, Phi = YANK_PHI x yank x the weight): it
# pays the pull coming on and takes it back when it goes, so holding them still earns nothing (a
# little less: gamma < 1). Paid per step before (up to 0.6 a step), it paid holding a standing B
# all episode: pull_still probes held B for the 20 s, undiscounted returns 290-390 against a pull
# win's ~160-200 (as a potential, such a hold's style term is 0)
YANK_PHI = 2.0
# a pull (pull_still's stall clock, stages.Drills `pull_stall_types`): the yank rising to YANK_PULSE
# from under YANK_REARM since the last one, so one held pull counts once and only a fresh effort restarts
# the clock (tanh 0.5: my grips pulling them toward me at ~0.16 x my weight)
YANK_PULSE = 0.5
YANK_REARM = 0.25
# pull's potential: their capture point past the middle of their feet toward me
# pull's snap (SlotTracker `snap_on`, stages.Drills `pull_snap_w`): each counted pull (above) opens a window of SNAP_WIN s;
# at its end the pull force's rise, its peak in the window less its least over the SNAP_WIN s before the count, over
# my weight, scores 0 at SNAP_MIN and 1 at SNAP_FULL (`snap_step`). A slow pull crossing YANK_PULSE rises ~0.05 x my
# weight in that time, a snap 0.3-0.5 (the one real pull_still win of 2026-12-28's gate probe peaked at 900 N)
SNAP_WIN = 0.15
SNAP_MIN = 0.15
SNAP_FULL = 0.45
PULL_PHI = 5.0          # Phi at full (half a win_bonus for drawing them clean off their feet)
PULL_REACH = 0.4        # m past the middle of their feet: full (the old off-feet term's top)


def strike_counts(s: dict) -> bool:
    """A strike event (strikes.StrikeTracker) is a counted blow, as strike's win counts them: an open hand on
    the head, torso or upper arms (not the mawashi), at least STRIKE_HIT by arm_smack, wound up STRIKE_TRAVEL."""
    target = ((s["region"] in ("head", "torso") or s.get("part") in STRIKE_ARMS) and s.get("part") != "mawashi")
    arm = float(s.get("arm_smack", s["smack"]))
    travel = float(s.get("travel", s.get("draw", STRIKE_TRAVEL)))
    return bool(not s["fist"] and target and arm >= STRIKE_HIT and travel >= STRIKE_TRAVEL)


def ground_force(env, geoms: set[int]) -> float:
    """Vertical ground force (N) on `geoms` (one wrestler's), from this step's contacts."""
    import mujoco
    d = env.data
    n = d.ncon
    if n == 0:
        return 0.0
    g1, g2 = d.contact.geom1[:n].tolist(), d.contact.geom2[:n].tolist()   # plain ints: see env._scan_contacts
    is_ground = env.is_ground
    f6 = np.zeros(6)
    total = 0.0
    for ci in range(n):
        a, b = g1[ci], g2[ci]
        if (is_ground[a] and b in geoms) or (is_ground[b] and a in geoms):
            mujoco.mj_contactForce(env.model, d, ci, f6)
            total += abs(float((d.contact.frame[ci].reshape(3, 3).T @ f6[:3])[2]))
    return total


def slot_index(slot: str) -> int | None:
    return SLOTS.index(slot) if slot in SLOTS else None


def one_hot(slot: str | None) -> np.ndarray:
    z = np.zeros(STRAT_K)
    k = slot_index(slot) if slot else None
    if k is not None:
        z[k] = 1.0
    return z


class LegsWatch:
    """legs' win rule (LEGS_*): per step, for each of their legs, whether I worked on it (my leg
    or foot touching it with LEGS_TOUCH N, or a hand of mine holding it) and how much of half
    their weight its foot carried; `fits(kimarite)` at the finish."""

    def __init__(self, env, i: int = 0):
        m = env.model
        self.me, self.them = env.wrestlers[i], env.wrestlers[1 - i]
        mine = set()
        for part in ("thigh_l", "shin_l", "foot_l", "thigh_r", "shin_r", "foot_r"):
            mine |= set(np.flatnonzero(m.geom_bodyid == m.body(self.me.p + part).id).tolist())
        self._mine = mine
        self._leg_bodies, self._leg_geoms, self._foot_geoms = [], [], []
        for s in ("l", "r"):
            bodies = {m.body(self.them.p + n + s).id for n in ("thigh_", "shin_", "foot_")}
            self._leg_bodies.append(bodies)
            self._leg_geoms.append(set(np.flatnonzero(np.isin(m.geom_bodyid, list(bodies))).tolist()))
            self._foot_geoms.append(set(np.flatnonzero(m.geom_bodyid == m.body(self.them.p + "foot_" + s).id).tolist()))
        self._half_w = 0.5 * float(sum(m.body_mass[b] for b in self.them.body_ids)) * 9.81
        self._win: deque = deque()      # (t, worked on [l, r], foot load share [l, r], belt held, push / my weight)
        self._belt_body = int(m.geom_bodyid[int(self.them.mawashi_geom)])
        self._weight = float(sum(m.body_mass[b] for b in self.me.body_ids)) * 9.81
        self._i = i
        self._dt = float(env.dt)
        self._f6 = np.zeros(6)
        self.worked_on = [False, False]   # this episode, ever
        self.t_worked = [None, None]      # last time I worked on that leg while its foot bore weight

    def step(self, env):
        import mujoco
        d, m = env.data, env.model
        worked = [False, False]
        force = [0.0, 0.0]
        n = d.ncon
        g1, g2 = d.contact.geom1[:n].tolist(), d.contact.geom2[:n].tolist()
        for ci in range(n):
            a, b = g1[ci], g2[ci]
            for s in (0, 1):
                if (a in self._mine and b in self._leg_geoms[s]) or (b in self._mine and a in self._leg_geoms[s]):
                    mujoco.mj_contactForce(m, d, ci, self._f6)
                    force[s] += abs(float(self._f6[0]))
        # (capped at 1: a moment's stamp at 2 x half their weight must not outweigh the foot lifting)
        load = [min(1.0, ground_force(env, self._foot_geoms[s]) / self._half_w) for s in (0, 1)]
        for s in (0, 1):
            held = any(g.active and g.body in self._leg_bodies[s] for g in self.me.grips)
            worked[s] = held or force[s] >= LEGS_TOUCH
            if worked[s]:
                self.worked_on[s] = True
                if load[s] >= LEGS_LOADED:
                    self.t_worked[s] = env.t
        belt = any(g.active and g.body == self._belt_body for g in self.me.grips)
        fr = env.finish.frames[-1] if env.finish is not None and env.finish.frames else None
        push = 0.0 if fr is None else float(fr["push"][self._i].sum()) / self._weight
        self._win.append((env.t, worked, load, belt, push))
        while self._win and env.t - self._win[0][0] > LEGS_WINDOW + 1e-9:
            self._win.popleft()

    def off_leg(self) -> int | None:
        """The leg (0 left, 1 right) they went down off, by the rule over the window, or None."""
        if not self._win:
            return None
        t = self._win[-1][0]
        for s in (0, 1):
            if (self.t_worked[s] is not None and t - self.t_worked[s] <= LEGS_LEAD
                    and float(np.mean([w[2][s] for w in self._win])) <= LEGS_UNLOAD):
                return s
        return None

    def belt_or_push(self) -> bool:
        """Over the window: a hand of mine on their mawashi, or my hands pushing them (push's own
        thresholds), so the finish was the belt's or the push's, not the leg's."""
        if any(w[3] for w in self._win):
            return True
        p = np.array([w[4] for w in self._win])
        if not len(p):
            return False
        k = max(1, min(len(p), int(round(PUSH_SHOVE_DT / max(self._dt, 1e-6)))))
        return float(p.mean()) >= PUSH_HAND or float(np.convolve(p, np.ones(k) / k, "valid").max()) >= PUSH_SHOVE

    def fits(self, kimarite: str | None, f: dict | None = None) -> bool:
        if kimarite is None or self_inflicted(kimarite, f):
            return False
        return kimarite in LEGS_NAMES or (self.off_leg() is not None and not self.belt_or_push())


def contact_push(env, mine: set, theirs: set, u) -> float:
    """N: the contact force bodies `mine` (geom ids) put on `theirs` along `u` (horizontal unit)."""
    import mujoco
    d, m = env.data, env.model
    n = d.ncon
    f6 = np.zeros(6)
    out = 0.0
    g1, g2 = d.contact.geom1[:n], d.contact.geom2[:n]
    for ci in range(n):
        a, b = int(g1[ci]), int(g2[ci])
        if a in mine and b in theirs:
            s = 1.0                       # (the force on geom2 is +frame.T f)
        elif b in mine and a in theirs:
            s = -1.0
        else:
            continue
        mujoco.mj_contactForce(m, d, ci, f6)
        fw = d.contact.frame[ci].reshape(3, 3).T @ f6[:3]
        out += s * float(fw[:2] @ u)
    return out


class SlotTracker:
    """Per-episode bookkeeping for wrestler `i` playing `slot` against 1 - i: the
    shaping each step (`step`), the descriptors, and whether a finish fits the slot."""

    lift_floor = LIFT_FLOOR   # (the carry pay's floor; stages.LiftOnly sets its own, the lean cost keeps LIFT_FLOOR)

    def __init__(self, env, slot: str | None, i: int = 0, yank: float = 0.0, gamma: float = 0.99,
                 legs: bool = False, free_lean: float = 0.0):
        self.slot = slot
        # pull's lean potential only on the lean I don't hold up (`free_lean` > 0, stages.Drills
        # `pull_free_lean`): from first touch, x (1 - my push on them / (free_lean x their weight)), my push
        # being every contact of mine along me -> them less my grips' pull. 0: their whole lean, any time
        self.free_lean = float(free_lean)
        # pull's direction (stages.Drills `pull_facing`, `$SUMO_PULL_FACING`; False: the line between us): the lean,
        # the yank and the held-up share measured along their own facing (their heading's forward axis), so what pays
        # is them going forward over their toes, wherever I am, not them coming toward me (a sidestep or a twist
        # that leaves them falling past me paid nothing before)
        self.facing = False
        self.free_tau = 0.0               # s: the free share's low-pass (stages.Drills `pull_free_tau`; 0 off)
        self._free_lp: float | None = None
        self.move_step = 0.0              # pull: m their capture point rose toward me this step while I pulled (`_moved`)
        self.move_dist = 0.0
        self._move_prev: float | None = None
        self._dt = float(env.dt)
        self.gamma = float(gamma)         # the potential-based terms' discount (pull): PPO's gamma
        self._phi = Potential(self.gamma)  # pull's potential (closed at the episode's end: sumo/shaping.py)
        self._yank_phi = Potential(self.gamma)  # pull's yank, as a potential (YANK_PHI)
        self.i = i
        self.yank = float(yank)           # pull: weight on the yank term (0: off, as in drills_simple)
        self.yank_now = 0.0               # this step's yank, 0..1 (before the weight)
        self.t_yank = 0.0                 # s yanking at >= half pay (yank_now >= 0.5)
        self.pulls = 0                    # fresh pulls (YANK_PULSE from under YANK_REARM)
        self.t_last_pull: float | None = None   # the last one's start (pull_still's stall clock)
        self._pull_armed = True           # the yank has been under YANK_REARM since the last pull
        # pull's down and snap and twist (stages.Drills `pull_down`, `pull_snap_w`, `pull_twist_w`; off: 0 / False)
        self.pull_down = 0.0              # weight on my grips' downward pull on them in the pull force (`_yank`)
        self.snap_on = False
        self.snap_min = SNAP_MIN          # (stages.Drills `pull_snap_min`: the score's start, x my weight)
        self.snap_step = 0.0              # 0..1: a snap's score, on the step its window closes (else 0)
        self.snaps = 0                    # snaps scored above 0
        self._f_hist: deque = deque()     # (t, pull force N) over the last 2 x SNAP_WIN s
        self._snap: list | None = None    # an open snap window: [t0, base N, peak N]
        self.twist_on = False
        self.twist_step = 0.0             # J: this step's positive turning work of my grips on them (`_twist`)
        self.me, self.them = env.wrestlers[i], env.wrestlers[1 - i]
        self._hits_seen = len(self.them.hits)
        self._strikes_seen = 0
        self._strike_ends: deque = deque(maxlen=16)      # (t1, open hand?) of my finished strikes
        self._paid_window: deque = deque()               # (t, paid) of the last second
        self.drained = 0.0                # their body stamina my open-hand blows took
        self.blows = 0                    # open-hand blows that drained
        self.open_blows = 0               # open-hand strikes on their head / trunk / upper arms
        self.hit_blows = 0                # of those, not on the mawashi, of STRIKE_HIT (arm_smack), wound up STRIKE_TRAVEL: a strike win's
        self._hits: list[float] = []      # t1 of each of those
        self.fist_blows = 0               # fist strikes on them (strike's cost, STRIKE_FIST)
        self.t_last_blow: float | None = None   # my last open blow of STRIKE_STALL_MIN (strike's stall clock)
        self.t_hands_body = 0.0           # s with hands on their trunk/head (no belt)
        self.t_belt = 0.0                 # s with a hand on their mawashi
        self.t_last_belt = None           # s: the last step a hand held their mawashi
        self.t_first_belt = None          # s: the first
        self.t_contact = 0.0              # s touching at all
        self.touching = False             # touching them this step (> 20 N)
        self.back_dist = 0.0              # m moved away from them while they came on
        self.back_step = 0.0              # this step's part of it
        self._hand_window: deque = deque()  # (t, push / my weight), last PUSH_KEEP s
        self.t_last_touch: float | None = None   # when they last touched me (> 20 N)
        self.tips: list[float] = []       # push / strike: each time they tipped away from me (PUSH_TIP) or went down (PUSH_UP)
        self._blows: deque = deque()      # (t1, smack N) of my open-hand strikes on their head / trunk / upper arms
        self._tipped = False              # tipped and not yet caught themselves
        self._down = False                # went down (pelvis under PUSH_UP x its start)
        self._z0: float | None = None     # their pelvis height at the first step
        # dodge: their line of travel (world xy unit vector; the stage sets it, else
        # their velocity's direction each step), when they got to me (`reached`) and as
        # what (henka / inashi), and my offset off their line when we first met (touched
        # or they got to me)
        self.line: np.ndarray | None = None
        self.reached_t: float | None = None
        self.reached_kind: str | None = None
        self.t_first_touch: float | None = None
        self._start: np.ndarray | None = None   # my pelvis xy at the first step
        self._trail: deque = deque()            # (t, my pelvis xy) over the last DODGE_TRAIL s
        self._their_prev: np.ndarray | None = None
        self.side_at_meet: float | None = None
        self.close_cost = 0.0             # this step's closing-in cost (dodge shaping, DODGE_CLOSE_*)
        self.touch_cost = 0.0             # this step's long-touch cost (dodge shaping, DODGE_TOUCH_*)
        self.touch_max = DODGE_TOUCH_MAX  # a clean dodge's touch limit, s (stages.Drills.dodge_touch eases it)
        self._close_sum, self._close_n = 0.0, 0   # my speed toward them while they came on (descriptor dodge_close)
        # lift: the share of their weight I carry (smoothed), its recent history,
        # its peak, and time they spent off the clay held up by me
        self._their_geoms = set(np.asarray(self.them.geoms).tolist())
        self._their_mass = float(sum(env.model.body_mass[b] for b in self.them.body_ids))
        self._prev_vz: float | None = None
        self.carried = 0.0
        self.carried_peak = 0.0
        self.lift_share = 0.0             # the honest carried share lift pays and wins on (_carry)
        self._lift_raw = 0.0              # this step's raw carried share (_carry)
        self.sink_s = 0.0                 # s paid for hips under theirs (LIFT_SINK)
        self.legs_s = 0.0                 # s of rising while carrying, weighted by speed (LIFT_LEGS)
        self.lift_share_peak = 0.0
        self._lift_free = False           # lifted LIFT_FREE once: driving in no longer voids the share
        self.lift_lean = 0.0              # my weight on them, x their weight, averaged (LIFT_LEAN)
        self._lean_sum, self._lean_n = 0.0, 0
        self.t_air = 0.0
        self.belt_pay = 0.0               # lift's pay this step for my hands on their mawashi (LIFT_BELT)
        self._carry_window: deque = deque()   # (t, carried) of the last LIFT_WINDOW s
        # how far I raised them (stages.DrillsAll's lift win): their centre of mass over where it stood at
        # the first step, its peak while a hand held their mawashi, and when it last reached `rise_mark` m
        self._z_com0: float | None = None
        self.rise_peak = 0.0
        self.rise_mark = 0.0
        self.t_risen: float | None = None
        self.t_rise_gain: float | None = None   # s: the last step the held rise passed its peak by 5 mm
        self._rise_gained = 0.0
        # ... or, once the held rise has reached `off_rise` m, when they have been wholly off the clay
        # `off_mark` s on end while a hand held them (their legs swinging up as they tip back over my lift:
        # the centre of mass rises little, the feet a lot); 0 turns it off
        self.off_mark = 0.0
        self.off_rise = 0.0
        self._off_run = 0.0
        # the legs rule (no shaping yet): offensive_legs, and with `legs` any slot's episode type judged
        # by it (lift's leg_grab: stages.Drills.legs_types)
        self.legs = LegsWatch(env, i) if (legs or slot == "offensive_legs") else None

    # ------------------------------------------------------------------ per step
    def step(self, env, balance: float) -> float:
        """This step's shaping for the slot (before the style dial), and the
        descriptors' running sums."""
        d, dt = env.data, env.dt
        fr = env.finish.frames[-1] if env.finish is not None and env.finish.frames else None
        pair = fr["pair"] if fr is not None else None
        if pair is not None and self.i == 1:
            pair = pair.T
        weight = self.me.body.mass * 9.81
        on_body = 0.0 if pair is None else float(pair[HAND, TORSO] + pair[HAND, HEAD])
        push = 0.0 if fr is None else float(fr["push"][self.i].sum())   # hands + forearms on head / trunk / arms
        touching = 0.0 if pair is None else float(pair.sum())
        grips = fr["grips"][self.i] if fr is not None else [(-1, False, 0.0)] * 2
        belt = [g[0] == MAWASHI for g in grips]
        inside = [g[0] == MAWASHI and g[1] for g in grips]
        self.touching = touching > 20.0   # this step (Drills' low stance pays "under" only then)
        if self.touching:
            self.t_contact += dt
            self.t_last_touch = env.t
            if self.t_first_touch is None:
                self.t_first_touch = env.t
        if any(belt):
            self.t_belt += dt
            self.t_last_belt = env.t
            if self.t_first_belt is None:
                self.t_first_belt = env.t
        elif on_body > 0.05 * weight:
            self.t_hands_body += dt

        # along the line between us: my speed away from them, theirs toward me
        me_c = d.subtree_com[self.me.b["pelvis"]]
        th_c = d.subtree_com[self.them.b["pelvis"]]
        u = (th_c - me_c)[:2]
        u /= max(norm(u), 1e-6)
        my_back = -float(d.subtree_linvel[self.me.b["pelvis"]][:2] @ u)
        their_on = -float(d.subtree_linvel[self.them.b["pelvis"]][:2] @ u)
        self.back_step = my_back * dt if (my_back > 0.05 and their_on > 0.05) else 0.0   # (Drills' pull back pay)
        self.back_dist += self.back_step

        self._hand_window.append((env.t, push / weight))
        if self.slot in ("push", "strike"):
            back = self._lean(env, toward_me=False)
            z = float(d.xpos[self.them.b["pelvis"]][2])
            if self._z0 is None:
                self._z0 = z
            if back < PUSH_TIP_RESET and z > PUSH_UP * self._z0:   # caught themselves (not: landed)
                self._tipped = False
            elif back > PUSH_TIP and not self._tipped:
                self._tipped = True
                self.tips.append(env.t)
            if z < PUSH_UP * self._z0 and not self._down:
                self._down = True
                self.tips.append(env.t)
        while self._hand_window and env.t - self._hand_window[0][0] > PUSH_KEEP:
            self._hand_window.popleft()
        side = self._dodge(env.t, d, me_c, th_c, touching > 20.0, any(g[0] >= 0 for g in grips))
        air = self._carry(env, any(belt))
        if self.legs is not None:
            self.legs.step(env)

        paid = self._strike(env, balance)
        s = self.slot
        if s == "push":
            return float(np.tanh(push / (PUSH_FORCE * weight))) - 0.3 * sum(belt) / 2
        if s == "strike":
            return paid
        if s == "belt":
            return 0.5 * sum(belt) + BELT_INSIDE * sum(inside)
        if s == "pull":
            phi = PULL_PHI * self._lean_toward_me(env) * self._free_share(env)
            pull = self._phi.step(env, phi)
            if self.yank > 0.0:
                uy = -self._their_fwd(env) if self.facing else u    # (my hands' force along it: them pulled the other way)
                pull += self._yank_phi.step(env, YANK_PHI * min(self.yank, 1.0) * self._yank(env, uy, weight))
            if self.twist_on:
                self._twist(env)
            self._moved(env)
            return pull
        if s == "dodge":
            self.touch_cost = DODGE_TOUCH_W * float(self.touching and self.t_contact > DODGE_TOUCH_GRACE)
            return side - self.close_cost - self.touch_cost
        if s == "lift":
            held = float(any(belt))
            lift = max(0.0, self.lift_share - self.lift_floor) / (1.0 - self.lift_floor)
            lean = max(0.0, self.lift_lean - LIFT_FLOOR) / (1.0 - LIFT_FLOOR)
            form = self._lift_form(env, all(belt) and len(belt) > 0)
            self.belt_pay = LIFT_BELT * sum(belt)
            return self.belt_pay + held * LIFT_CARRY * lift + LIFT_AIR * air - LIFT_LEAN * lean + form
        return 0.0

    def pushed(self) -> bool:
        """My hands pushed them over, as push's win asks (PUSH_HAND mean or a PUSH_SHOVE shove)."""
        return self.hand_push() >= PUSH_HAND or self.shove() >= PUSH_SHOVE

    def hand_push(self) -> float:
        """Mean push (my hands + forearms on their head / trunk / arms) over the
        PUSH_WINDOW s up to their last touch of me, x my weight (0 if they never did)."""
        if not self._hand_window or self.t_last_touch is None:
            return 0.0
        t1 = self.t_last_touch
        f = [p for t, p in self._hand_window if t1 - PUSH_WINDOW < t <= t1 + 1e-9]
        return float(np.mean(f)) if f else 0.0

    def shove(self) -> float:
        """The highest push (as hand_push's, averaged over PUSH_SHOVE_DT s) in the
        PUSH_WINDOW s up to PUSH_TIP_LATE s past any time they tipped away from me or
        went down (`tips`), x my weight (0 if they did neither)."""
        best = 0.0
        for t1 in self.tips:
            f = [p for t, p in self._hand_window if t1 - PUSH_WINDOW - PUSH_SHOVE_DT < t <= t1 + PUSH_TIP_LATE + 1e-9]
            if f:
                k = max(1, min(len(f), int(round(PUSH_SHOVE_DT / max(self._dt, 1e-6)))))
                best = max(best, float(np.max(np.convolve(f, np.ones(k) / k, mode="valid"))))
        return best

    def blow(self) -> float:
        """strike: the hardest open-hand blow (smack N) on their head / trunk / upper arms in the
        PUSH_WINDOW s up to PUSH_TIP_LATE s past any time they tipped away from me or
        went down (`tips`; 0 if they did neither)."""
        return max((b for t1 in self.tips for t, b in self._blows
                    if t1 - PUSH_WINDOW <= t <= t1 + PUSH_TIP_LATE + 1e-9), default=0.0)

    def hits_before_over(self) -> int:
        """strike: my blows of STRIKE_HIT (arm_smack, wound up STRIKE_TRAVEL, not on the
        mawashi) that ended by PUSH_TIP_LATE s past the last time they tipped away from me or
        went down (`tips`; all of them if they did neither: pushed out upright)."""
        if not self.tips:
            return len(self._hits)
        end = self.tips[-1] + PUSH_TIP_LATE + 1e-9
        return sum(t <= end for t in self._hits)

    @property
    def reached(self) -> bool:
        """They got to me (module docstring)."""
        return self.reached_t is not None

    def _dodge(self, t: float, d, me_c, th_c, touching: bool, gripping: bool = False) -> float:
        """Track their line of travel and whether they got to me (`_reach`); the dodge
        shaping: 0..1, my offset off their line (DODGE_SIDE pays in full) while they
        are still coming at me (ahead of me on their line, moving along it)."""
        me, th = me_c[:2].copy(), th_c[:2].copy()
        if self._start is None:
            self._start = me
        self._trail.append((t, me))
        while self._trail and t - self._trail[0][0] > DODGE_TRAIL + 1e-9:
            self._trail.popleft()
        prev, self._their_prev = self._their_prev, th
        vel = d.subtree_linvel[self.them.b["pelvis"]][:2]
        u = self.line
        if u is None:
            sp = float(norm(vel))
            if sp < 0.1:
                return 0.0
            u = vel / sp
        u = np.asarray(u, float)[:2]
        if self.reached_t is None and prev is not None:
            first = self.t_first_touch
            if first is None or t - first <= TACHIAI_S:          # the tachiai: their charge
                self._reach(t, prev, th, me, u, "henka")
            elif not gripping:                                   # later: where they're going now
                sp = float(norm(vel))
                if sp >= DODGE_COMMIT:
                    self._reach(t, prev, th, me, vel / sp, "inashi")
        rel = me - th                        # me, seen from them
        ahead = float(rel @ u)               # > 0: I'm still in front of them
        lateral = abs(float(rel[0] * u[1] - rel[1] * u[0]))
        if self.side_at_meet is None and (touching or self.reached):
            self.side_at_meet = lateral
        self.close_cost = 0.0
        if self.reached or ahead <= 0.0 or float(vel @ u) < 0.1:
            return 0.0
        to = -rel / max(float(norm(rel)), 1e-6)      # me -> them
        close = float(d.subtree_linvel[self.me.b["pelvis"]][:2] @ to)
        self._close_sum += close
        self._close_n += 1
        self.close_cost = DODGE_CLOSE_W * float(clip((close - DODGE_CLOSE_ALLOW) / DODGE_CLOSE_REF, 0.0, 1.0))
        return float(clip(lateral / DODGE_SIDE, 0.0, 1.0))

    def _reach(self, t: float, b0, b1, me, u, kind: str) -> None:
        """Did their pelvis come level with me, my start or my recent trail this step
        (b0 -> b1, along u), the spot near their line and me off it? Latches `reached_t`
        and `reached_kind` (henka at the tachiai, else inashi)."""
        if float((b1 - b0) @ u) <= 0.0:   # not coming on along their line
            return
        n = np.array([-u[1], u[0]])
        if abs(float((me - b1) @ n)) < DODGE_BESIDE:   # I'm still in their way
            return
        for p in (me, self._start, *(q for _, q in self._trail)):
            if float((p - b0) @ u) > 0.0 >= float((p - b1) @ u) and abs(float((p - b1) @ n)) <= DODGE_NEAR:
                self.reached_t = t
                self.reached_kind = kind
                return

    def _lift_form(self, env, both: bool) -> float:
        """lift's form pay (LIFT_SINK, LIFT_LEGS): hips under theirs before the lift, and rising
        while carrying them; both hands on their mawashi."""
        if not (both and (LIFT_FORM or os.environ.get("SUMO_LIFT_FORM") == "1")):
            return 0.0
        d = env.data
        me_p, th_p = self.me.b["pelvis"], self.them.b["pelvis"]
        pay = 0.0
        if not self._lift_free and self.sink_s < LIFT_SINK_S:
            under = float(clip((d.xpos[th_p][2] - d.xpos[me_p][2]) / LIFT_SINK_DEPTH, 0.0, 1.0))
            if under > 0.0:
                self.sink_s += env.dt
                pay += LIFT_SINK * under
        vz = float(d.subtree_linvel[me_p][2])
        if self._lift_raw > self.lift_floor and vz > 0.0:
            k = min(vz / LIFT_LEGS_V, 1.0)
            self.legs_s += env.dt * k
            pay += LIFT_LEGS * k
        return pay

    def _carry(self, env, belt: bool) -> float:
        """Update `carried`: the share of their weight held up by something other
        than the ground (here only me), by Newton on their whole body,
        (m g + m a_z - F_ground) / (m g), smoothed. Their foot loads alone can't
        tell a lift from a fall (both unload the soles); this can: a free fall reads
        0. Returns 1 while they are off the clay, held on the belt, carried, and not
        dropping (kimarite.features' lift test), else 0."""
        d = env.data
        vz = float(d.subtree_linvel[self.them.b["pelvis"]][2])
        az = 0.0 if self._prev_vz is None else (vz - self._prev_vz) / env.dt
        first = self._prev_vz is None
        self._prev_vz = vz
        ground = ground_force(env, self._their_geoms)
        mg = self._their_mass * 9.81
        # a lightened B (stages.DrillsAll.lift_b_weight, `_lighten_now`: N held up on them whatever I do): that force is
        # left out, and every share is of the weight they have left, so carrying a 40 % B fully reads 1 (2026-12-18:
        # counted as mine it read 0.54 of a 46 % B's weight as my lift, paid standing still and hid my weight hung on
        # them, the lean, until it passed that: A learnt to fall forward onto B, legs straight, runs/snips/20261218_172703)
        lit = float(getattr(env.stage, "_lighten_now", 0.0))
        w = max(mg - lit, 0.05 * mg)
        raw = float(clip((mg + self._their_mass * az - ground - lit) / w, -1.0, 2.0))
        # my own share (since 2026-12-08): less the stage's lift assist (stages.DrillsAll, `_assist_now`,
        # N up on them), which is help, not my lift; the share, the lean and the form pay read this. Probe
        # (helped, the 15:2x policy, seeds 7000-7011): half the carry pay came from the assist (214 of 418)
        own = float(clip(raw - float(getattr(env.stage, "_assist_now", 0.0)) / w, -1.0, 2.0))
        self._lift_raw = own
        if not first:
            self.carried += LIFT_SMOOTH * (raw - self.carried)
        c = float(clip(self.carried, 0.0, 1.0))
        self.carried_peak = max(self.carried_peak, c)
        # the honest share (`lift_share`): raw counted only while their centre of mass isn't dropping
        # (LIFT_DROP) and, until I've lifted them once (LIFT_FREE), while I'm not driving in (LIFT_DRIVE)
        # unless they're rising or off the clay (LIFT_RISE), smoothed over LIFT_PAY_TAU
        me_c, th_c = d.subtree_com[self.me.b["pelvis"]], d.subtree_com[self.them.b["pelvis"]]
        u = (th_c - me_c)[:2]
        u = u / max(float(norm(u)), 1e-6)
        v_in = float(d.subtree_linvel[self.me.b["pelvis"]][:2] @ u)
        lo, hi = LIFT_DROP
        fall_ok = float(clip((vz - hi) / (lo - hi), 0.0, 1.0))
        lo, hi = LIFT_DRIVE
        planted = 1.0 if self._lift_free else float(clip((hi - v_in) / (hi - lo), 0.0, 1.0))
        lo, hi = LIFT_RISE
        rising = 1.0 if ground <= 0.0 else float(clip((vz - lo) / (hi - lo), 0.0, 1.0))
        planted = max(planted, rising)
        if not first:
            self.lift_share += min(1.0, env.dt / LIFT_PAY_TAU) * (own * fall_ok * planted - self.lift_share)
        self.lift_share = float(clip(self.lift_share, 0.0, 1.0))
        self.lift_share_peak = max(self.lift_share_peak, self.lift_share)
        self._lift_free = self._lift_free or self.lift_share >= LIFT_FREE
        # the other sign (`lift_lean`): their ground force over their weight, my weight on them (LIFT_LEAN)
        if not first:
            self.lift_lean += min(1.0, env.dt / LIFT_PAY_TAU) * (max(0.0, -own) - self.lift_lean)
        self._lean_sum += self.lift_lean
        self._lean_n += 1
        self._carry_window.append((env.t, self.lift_share))
        while self._carry_window and env.t - self._carry_window[0][0] > LIFT_WINDOW:
            self._carry_window.popleft()
        z = float(th_c[2])
        if self._z_com0 is None:
            self._z_com0 = z
        if belt:
            rise = z - self._z_com0
            self.rise_peak = max(self.rise_peak, rise)
            if self.rise_mark > 0.0 and rise >= self.rise_mark:
                self.t_risen = env.t
            if rise > self._rise_gained + 0.005:
                self._rise_gained, self.t_rise_gain = rise, env.t
        self._off_run = self._off_run + env.dt if belt and ground <= 0.0 else 0.0
        if (self.off_mark > 0.0 and self._off_run >= self.off_mark
                and self.rise_peak >= self.off_rise):
            self.t_risen = env.t
        air = belt and ground <= 0.0 and vz > -0.3 and self.carried >= LIFT_AIR_MIN
        if air:
            self.t_air += env.dt
        self.carried = c
        return float(air)

    def carry_mean(self) -> float:
        """Mean honest carried share (`lift_share`) over the last LIFT_WINDOW s."""
        return float(np.mean([c for _, c in self._carry_window])) if self._carry_window else 0.0

    def _yank(self, env, u: np.ndarray, weight: float) -> float:
        """0..1: pull's yank, the horizontal force my grips on them pull them toward
        me with (along `u`, me -> them; with `facing`, minus their facing: them pulled forward), tanh(F / (YANK_FORCE x my weight)). A grip's
        spring pulls the held body by minus its force on my hand, so this is my
        hands' force along u. Pays reaching, gripping and pulling before they move
        (the lean potential only pays once they come forward); hand contact without a
        grip is left out (a contact force only pushes). Sets `yank_now`, `t_yank`."""
        body_ids = self.them.body_ids
        f = sum(float(g.force[:2] @ u) for g in self.me.grips if g.active and g.body in body_ids)
        if self.pull_down > 0.0:        # (my hand pulled up by the spring: their body pulled down)
            f += self.pull_down * sum(float(g.force[2]) for g in self.me.grips if g.active and g.body in body_ids)
        y = float(np.tanh(max(0.0, f) / (YANK_FORCE * weight)))
        self.yank_now = y
        if y >= 0.5:
            self.t_yank += env.dt
        counted = False
        if y < YANK_REARM:
            self._pull_armed = True
        elif y >= YANK_PULSE and self._pull_armed:
            self._pull_armed = False
            self.pulls += 1
            self.t_last_pull = env.t
            counted = True
        if self.snap_on:
            self._snap_step(env.t, max(0.0, f), weight, counted)
        return y

    def _snap_step(self, t: float, f: float, weight: float, counted: bool):
        """pull's snap (SNAP_WIN above): sets `snap_step`."""
        h = self._f_hist
        h.append((t, f))
        while h and t - h[0][0] > 2.0 * SNAP_WIN + 1e-9:
            h.popleft()
        self.snap_step = 0.0
        if counted and self._snap is None:
            self._snap = [t, min(v for s, v in h if t - s <= SNAP_WIN + 1e-9), f]
        if self._snap is not None:
            self._snap[2] = max(self._snap[2], f)
            if t - self._snap[0] >= SNAP_WIN - 1e-9:
                rise = (self._snap[2] - self._snap[1]) / weight
                self.snap_step = float(clip((rise - self.snap_min) / (SNAP_FULL - self.snap_min), 0.0, 1.0))
                self.snaps += self.snap_step > 0.0
                self._snap = None

    def _twist(self, env) -> float:
        """J: this step's positive work turning them about the vertical: my grips' torque on them about the vertical
        through their centre of mass (each grip's spring pulls them by minus its force on my hand) times their trunk's
        turn rate (pelvis and chest, world z), when the two agree. Sets `twist_step`."""
        d, B = env.data, self.them
        c = d.subtree_com[B.b["pelvis"]]
        tz = 0.0
        for g in self.me.grips:
            if g.active and g.body in B.body_ids:
                p = d.xpos[g.body] + d.xmat[g.body].reshape(3, 3) @ g.local
                fx, fy = -float(g.force[0]), -float(g.force[1])
                tz += float((p[0] - c[0]) * fy - (p[1] - c[1]) * fx)
        w = 0.5 * (float(d.cvel[B.b["pelvis"]][2]) + float(d.cvel[B.b["chest"]][2]))
        self.twist_step = max(0.0, tz * w) * env.dt
        return self.twist_step

    def _free_share(self, env) -> float:
        """0..1: how much of their lean pull's potential counts (`free_lean`; 1 when off)."""
        if self.free_lean <= 0.0:
            return 1.0
        if self.t_contact <= 0.0:
            return 0.0
        d = env.data
        if getattr(self, "_gsets", None) is None:
            self._gsets = (set(self.me.geoms.tolist()), set(self.them.geoms.tolist()))
            self._their_w = float(sum(env.model.body_mass[b] for b in self.them.body_ids)) * 9.81
        if self.facing:           # (holding them up: my force on them against their facing, from any side)
            u = -self._their_fwd(env)
        else:
            u = d.xpos[self.them.b["pelvis"]][:2] - d.xpos[self.me.b["pelvis"]][:2]
            u = u / max(float(norm(u)), 1e-6)
        ids = self.them.body_ids
        held = contact_push(env, *self._gsets, u) - sum(
            float(g.force[:2] @ u) for g in self.me.grips if g.active and g.body in ids)
        raw = float(clip(1.0 - held / (self.free_lean * self._their_w), 0.0, 1.0))
        if self.free_tau > 0.0:          # low-passed (stages.Drills `pull_free_tau`): contact forces flicker step to step
            a = self._dt / (self.free_tau + self._dt)
            self.free_now = raw if self._free_lp is None else self._free_lp + a * (raw - self._free_lp)
            self._free_lp = self.free_now
        else:
            self.free_now = raw
        return self.free_now

    def _moved(self, env) -> float:
        """m: this step's rise in their capture point toward me (`_lean`) while my grips pull them (yank_now at
        least YANK_REARM), else 0; sets `move_step`, adds to `move_dist` (stages.Drills `pull_move_w` pays it)."""
        x = self._lean(env)
        prev, self._move_prev = self._move_prev, x
        rise = 0.0 if prev is None else x - prev
        self.move_step = rise if (rise > 0.0 and self.yank_now >= YANK_REARM) else 0.0
        self.move_dist += self.move_step
        return self.move_step

    def _lean_toward_me(self, env) -> float:
        """0..1: how far their capture point is past the middle of their feet, toward
        me (full at PULL_REACH m)."""
        return float(clip(self._lean(env) / PULL_REACH, 0.0, 1.0))

    def _their_fwd(self, env) -> np.ndarray:
        """(2,) world: their facing, the forward axis of their heading frame."""
        return self.them.heading(env.data)[1][:2, 0].copy()

    def _lean(self, env, toward_me: bool = True) -> float:
        """m their capture point is past the middle of their feet, toward me (or,
        with toward_me False, away from me); with `facing`, toward_me is along their own facing."""
        d, w = env.data, self.them
        com = d.subtree_com[w.b["pelvis"]]
        vel = d.subtree_linvel[w.b["pelvis"]]
        omega = np.sqrt(9.81 / max(com[2], 0.3))
        cp = com[:2] + vel[:2] / omega
        mid = 0.5 * (d.site_xpos[w.site["foot_l"]] + d.site_xpos[w.site["foot_r"]])[:2]
        if self.facing and toward_me:
            return float((cp - mid) @ self._their_fwd(env))
        to_me = d.subtree_com[self.me.b["pelvis"]][:2] - mid
        to_me /= max(norm(to_me), 1e-6)
        x = float((cp - mid) @ to_me)
        return x if toward_me else -x

    def _strike(self, env, balance: float) -> float:
        """Count my finished strikes and their impacts that drained; the reward for
        the ones that ended this step (strike's shaping): open blows by their smack
        (STRIKE_PAY, by arm_smack, while balanced, capped at STRIKE_CAP a second), less
        fists' (STRIKE_FIST), both graded by how open the hand was (STRIKE_OPEN)."""
        if not env.strikes:
            return 0.0
        ev = env.strikes[self.i].events
        r, cost = 0.0, 0.0
        for s in ev[self._strikes_seen:]:
            open_ = not s["fist"] and s["region"] in ("head", "torso")
            self._strike_ends.append((s["t1"], open_))
            arm = float(s.get("arm_smack", s["smack"]))
            drawn = min(1.0, float(s.get("travel", s.get("draw", STRIKE_TRAVEL))) / STRIKE_TRAVEL)
            share = min(1.0, arm / STRIKE_BLOW) * drawn ** STRIKE_DRAW_POW
            fist_share = min(1.0, float(s["smack"]) / STRIKE_BLOW)
            g = float(s.get("grip", 1.0 if s["fist"] else 0.0))
            o = float(clip((STRIKE_OPEN[1] - g) / (STRIKE_OPEN[1] - STRIKE_OPEN[0]), 0.0, 1.0))
            target = ((s["region"] in ("head", "torso") or s.get("part") in STRIKE_ARMS)
                      and s.get("part") != "mawashi")
            if not s["fist"] and target:
                self._blows.append((s["t1"], arm))
                self.open_blows += 1
                if strike_counts(s):
                    self.hit_blows += 1
                    self._hits.append(float(s["t1"]))
                if arm >= STRIKE_STALL_MIN and drawn >= 1.0:   # (chatter doesn't keep the clock going)
                    self.t_last_blow = env.t
            elif s["fist"]:
                self.fist_blows += 1
            if target and balance >= STRIKE_BAL:
                r += STRIKE_PAY * share * o
            cost += STRIKE_FIST * fist_share * (1.0 - o)   # a fist costs by its full smack, run-in included
        self._strikes_seen = len(ev)
        hits = self.them.hits
        for region, _peak, drain in hits[self._hits_seen:]:
            ok = region in ("head", "torso") and any(
                open_ and env.t - t1 <= STRIKE_MATCH for t1, open_ in self._strike_ends)
            if ok and drain > 0.0:
                self.drained += drain
                self.blows += 1
        self._hits_seen = len(hits)
        while self._paid_window and env.t - self._paid_window[0][0] > 1.0:
            self._paid_window.popleft()
        room = max(0.0, STRIKE_CAP - sum(p for _, p in self._paid_window))
        r = min(r, room)
        if r > 0.0:
            self._paid_window.append((env.t, r))
        return r - cost                   # paid once, when the strike ends

    # ------------------------------------------------------------------ the finish
    def fits(self, kimarite: str | None, f: dict | None = None) -> bool:
        """Does a win (named `kimarite`, with kimarite.features `f`) count as playing
        the slot? By its elements (module docstring), not its name."""
        if self.slot == "dodge":           # whatever finished them, once they got to me
            return self.reached and self.clean_dodge()
        if self.legs is not None:
            return self.legs.fits(kimarite, f)
        if kimarite is None or self_inflicted(kimarite, f):
            return False
        if self.slot in (None, OWN):
            return True
        el = elements(f or {})
        if self.slot == "push":
            return el["push"] and (el["belt"] or self.hand_push() >= PUSH_HAND or self.shove() >= PUSH_SHOVE)
        if self.slot == "strike":
            return el["push"] and self.hits_before_over() >= STRIKE_WIN_BLOWS
        if self.slot == "pull":
            return el["pull"] or (kimarite in TWIST_DOWNS and not self.pushed())
        if self.slot == "belt":
            return el["belt"] or kimarite in FINISHES["belt"]
        if self.slot == "lift":
            return kimarite in FINISHES["lift"] or (el["belt"] and self.carry_mean() >= LIFT_ASSIST)
        return kimarite in FINISHES.get(self.slot, ())

    def clean_dodge(self) -> bool:
        """dodge: a brief touch at most (DODGE_TOUCH_MAX s in all) and not closing in on them
        while they came on (mean speed toward them <= DODGE_CLOSE_MAX m/s)."""
        close = self._close_sum / self._close_n if self._close_n else 0.0
        return self.t_contact <= self.touch_max and close <= DODGE_CLOSE_MAX

    def descriptors(self, t: float) -> dict:
        """Per-episode numbers (docs/strategies.md's descriptor column)."""
        c = max(self.t_contact, 1e-6)
        return {"hands_body_share": round(self.t_hands_body / c, 3),
                "belt_share": round(self.t_belt / c, 3),
                "blows_per_s": round(self.blows / max(t, 1e-6), 3),
                "drained": round(self.drained, 3),
                "open_blows": self.open_blows,
                "hit_blows": self.hit_blows,
                "fist_blows": self.fist_blows,
                "back_dist": round(self.back_dist, 3),
                "pulls": self.pulls,
                "hand_push": round(self.hand_push(), 3),
                "shove": round(self.shove(), 3),
                "blow": round(self.blow(), 1),
                "dodge_side": round(self.side_at_meet if self.side_at_meet is not None else 0.0, 3),
                "dodge_close": round(self._close_sum / self._close_n if self._close_n else 0.0, 3),
                "dodge_henka": float(self.reached_kind == "henka"),
                "dodge_inashi": float(self.reached_kind == "inashi"),
                "dodge_touch": round(self.t_contact, 3),
                "carried_peak": round(self.carried_peak, 3),
                "lift_share_peak": round(self.lift_share_peak, 3),
                "lift_sink_s": round(self.sink_s, 3), "lift_legs_s": round(self.legs_s, 3),
                "lift_lean": round(self._lean_sum / max(self._lean_n, 1), 3),
                "lift_s": round(self.t_air, 3), "lift_rise": round(self.rise_peak, 3)}
