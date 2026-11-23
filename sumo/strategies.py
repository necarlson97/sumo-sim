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

    oshi      steady push from my hands / forearms on their trunk, head or arms
              (not spikes); a small cost for holding the mawashi. A win needs that
              push to have done the work: `OSHI_HAND` x my weight on average over
              the `OSHI_WINDOW` s before they last touched me (a chest-first
              push-out is still oshidashi to kimarite.classify, so the finish
              alone can't tell; ending the window at the last touch, not the
              finish, keeps a backward fall's airtime out of it), or a shove that
              tipped them: the push (smoothed over `OSHI_SHOVE_DT` s) peaking at
              `OSHI_SHOVE` x my weight in the `OSHI_WINDOW` s before they tipped
              (their capture point `OSHI_TIP` m past the middle of their feet, away
              from me; any time they did) or went down (pelvis under `OSHI_UP` of its
              start height: a pushed B can buckle without leaning that far). drills_simple 2026-11-19: B tipped ~1 s into contact from one
              shove of 13-37% of my weight, then took 1-1.5 s to land, so the mean
              read 3-8% and no oshi won
    tsuppari  each open-hand strike that drained their stamina, paid when the
              impact ends (draining nothing, e.g. light taps, pays nothing); only
              while I keep my balance; capped per second. A win: a push / thrust
              finish with `TSUPPARI_DRAIN` of their stamina drained, or one blow of
              `TSUPPARI_BLOW` before they tipped or went down (as oshi's shove)
    yotsu     hands holding their mawashi (more for both, and for inside grips)
    henka     my sideways offset off their line of travel while they come on (pays
              each step until they pass me, so an early sidestep earns most);
              touching them is fine (a nudge as they pass helps). A win is any
              finish once they have passed me (`passed`: their pelvis beyond mine
              along their line), their own falls and step-outs included; the
              drill's charging B walks a fixed world direction (stages.Drills)
    hiki      drawing them forward off their feet: potential-based (gamma Phi' - Phi,
              Phi = `HIKI_PHI` x their capture point's distance past the middle of
              their feet toward me, full at `HIKI_REACH`), so it pays the forward
              lean I bring about and takes it back if it is lost, and nothing pays
              moving fast (until 2026-11-19: my speed back x theirs on, per step,
              which a backward run into a fall farmed). Where the stage gives it a
              `yank` weight (rung `drills_advanced`, against a standing opponent too),
              plus the yank: the force my grips pull them toward me with (YANK_FORCE x
              my weight, tanh), so reaching, gripping and pulling pay before they move
    tsuri     lifting them by the belt: the share of their weight I carry
              (`carried`, Newton on their whole body, so their own fall reads 0),
              paid while I hold their mawashi, plus a bonus while they are clear of
              the clay. A win is tsuridashi / tsuriotoshi, or a yorikiri /
              yoritaoshi made while carrying `TSURI_ASSIST` of their weight (the
              half lift that takes the grip out of their soles counts too)

A drill win counts for the slot by what happened at the finish (`fits`: the slot's
elements, from kimarite.features), not by the kimarite name, which stays a label (since
2026-11-19: names fitting a slot's set mislabelled pushes as hiki and pull-downs as
pushes, and one finish can be both). A finish can fit several slots:

    push      they go down or out moving away from me (`loser_away` > kimarite.AWAY)
    pull      they go down or out still coming forward (their own facing,
              `loser_fwd` > kimarite.CARRY_ON) or onto me (`loser_away` < -AWAY),
              with me not driving into their front (`winner_into`, my speed against
              their facing, under their forward speed; onto me: under AWAY): backing
              off, turning, stepping aside, pivoting them round; or down onto their
              front without being driven back (kimarite.onto_front), however I moved
    belt      a hand of mine held their mawashi into the finish (`belt_hands`)

    oshi      push, and my hands / forearms did it (`OSHI_HAND`, `OSHI_SHOVE` above)
              or I drove them on the belt
    tsuppari  push, and the blows did it (`TSUPPARI_DRAIN`, `TSUPPARI_BLOW`)
    hiki      pull (belt holds included)
    yotsu     belt (or a FINISHES["yotsu"] name: a throw from the belt)
    tsuri     a lift finish, or a belt finish while carrying `TSURI_ASSIST`
    henka     they passed me (any finish)

FINISHES (kimarite names grouped by the slot whose play they come from) is kept for
the names' grouping in reports.
"""
from __future__ import annotations

from collections import deque

import numpy as np

from .env import STRAT_K
from .shaping import Potential
from .kimarite import AWAY, CARRY_ON, HAND, HEAD, MAWASHI, TORSO, onto_front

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


SLOTS = ("oshi", "tsuppari", "yotsu", "henka", "hiki", "tsuri")   # append only: the index is the input
assert len(SLOTS) <= STRAT_K
OWN = "own"            # z = 0: "your call"

FINISHES = {
    "oshi": {"oshidashi", "oshitaoshi", "tsukidashi", "tsukitaoshi"},
    "tsuppari": {"tsukidashi", "tsukitaoshi", "oshidashi", "oshitaoshi"},   # and the drain (below)
    "yotsu": {"yorikiri", "yoritaoshi", "uwatenage", "shitatenage", "tsuridashi", "tsuriotoshi", "kimedashi",
              "sukuinage"},
    "hiki": {"hatakikomi", "hikiotoshi", "katasukashi", "tsukiotoshi", "kotenage"},
    "tsuri": {"tsuridashi", "tsuriotoshi"},     # and a carried yorikiri (TSURI_ASSIST)
}
# finishes that are nobody's doing: they lost it on their own
SELF_INFLICTED = {"fumidashi", "koshikudake", "tsukite"}

# oshi's push: my hands + forearms on their head / trunk / arms (kimarite.FinishTracker
# "push"; until 2026-11-19 hands alone, on head / trunk alone)
OSHI_FORCE = 0.6        # x my weight: push that pays in full
OSHI_HAND = 0.15        # x my weight: mean push over OSHI_WINDOW for an oshi win
OSHI_WINDOW = 1.0       # s up to their last touch of me (until 2026-11-19: up to the finish)
OSHI_KEEP = 4.0         # s of push history kept (the last touch can be a while before the finish)
OSHI_SHOVE = 0.12       # x my weight: the smoothed push peak before they tipped, for an oshi win
OSHI_SHOVE_DT = 0.1     # s the shove's push is averaged over (one contact spike is not a shove)
OSHI_TIP = 0.25         # m their capture point past the middle of their feet, away from me: tipped
                        # (0.15 at first: a B drifting back on its own sat at 0.15-0.22 before any shove)
OSHI_TIP_LATE = 0.2     # s past the tip the shove may still land (the capture point leads the push's effect)
OSHI_TIP_RESET = 0.05   # m: back under this, they caught themselves (a later tip counts again) ...
OSHI_UP = 0.8           # ... if their pelvis is still this share of its start height; under it they
                        # went down (also a moment the shove may come before). Until 2026-11-19 a
                        # recovery forgot the tip: as they landed, A's and B's centres crossed and
                        # flipped "away from me", forgetting real tips, and a B shoved 0.13-0.2 m back
                        # who buckled never tipped at all (5 of 6 helped oshi falls without a win)
HENKA_SIDE = 0.6        # m off their line (pelvis): the henka shaping pays in full (median pair meets at ~0.6)
YOTSU_INSIDE = 0.25     # extra per inside (shitate) belt grip
TSUPPARI_SCALE = 8.0    # reward per unit of their body stamina drained by one blow
TSUPPARI_CAP = 1.5      # reward per second at most
TSUPPARI_BAL = 0.5      # balance_reward floor below which a blow pays nothing
TSUPPARI_DRAIN = 0.12   # their body stamina my blows must drain for a tsuppari win, or ...
TSUPPARI_BLOW = 300.0   # ... N: one open-hand blow on their head / trunk this hard (smack) in the
                        # OSHI_WINDOW s before they tipped or went down (as oshi's shove; probe
                        # 2026-11-19, helped thrusts: B went down after 2-4 blows of 300-800 N,
                        # ~2 s in, having lost 0.01-0.04 of stamina)
STRIKE_MATCH = 0.25     # s: an impact ending this soon after my strike ended is that strike's
# tsuri. scripts/lift_probe.py (a scripted two-hand belt lift across the eval bodies):
# where both grips latch, 0.3-0.65 of their weight is carried for 0.5 s, the grips
# alone pull up to ~2x it. scripts/lift_lab.py (CMA-ES over the plan) found full lifts
# on lighter bodies (median lifts tiny: 91% for 1 s, 0.52 s off the clay), ~0.6-0.7
# between equals, little for giant / short_heavy lifters.
TSURI_BELT = 0.15       # per hand on their mawashi
TSURI_CARRY = 0.8       # x carried share past TSURI_FLOOR (rescaled to 0..1), with a belt grip
TSURI_FLOOR = 0.1       # carried share that pays nothing: contact noise and bumping read ~0.15 at peaks
TSURI_AIR = 0.4         # while they are off the clay, carried >= TSURI_AIR_MIN, not falling
TSURI_AIR_MIN = 0.9
TSURI_ASSIST = 0.3      # mean carried share over the last TSURI_WINDOW s for a carried yorikiri
TSURI_WINDOW = 1.0      # s
TSURI_SMOOTH = 0.2      # per-step EMA weight on the raw carried share (~0.1 s at 50 Hz)
# hiki's yank (SlotTracker `yank` weight, 0 = off: stages.Drills 0, DrillsAll > 0): the
# horizontal force my grips pull them toward me with, tanh(F / (YANK_FORCE x my weight))
YANK_FORCE = 0.3
# hiki's potential: their capture point past the middle of their feet toward me
HIKI_PHI = 5.0          # Phi at full (half a win_bonus for drawing them clean off their feet)
HIKI_REACH = 0.4        # m past the middle of their feet: full (the old off-feet term's top)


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


class SlotTracker:
    """Per-episode bookkeeping for wrestler `i` playing `slot` against 1 - i: the
    shaping each step (`step`), the descriptors, and whether a finish fits the slot."""

    def __init__(self, env, slot: str | None, i: int = 0, yank: float = 0.0, gamma: float = 0.99):
        self.slot = slot
        self._dt = float(env.dt)
        self.gamma = float(gamma)         # the potential-based terms' discount (hiki): PPO's gamma
        self._phi = Potential(self.gamma)  # hiki's potential (closed at the episode's end: sumo/shaping.py)
        self.i = i
        self.yank = float(yank)           # hiki: weight on the yank term (0: off, as in drills_simple)
        self.yank_now = 0.0               # this step's yank, 0..1 (before the weight)
        self.t_yank = 0.0                 # s yanking at >= half pay (yank_now >= 0.5)
        self.me, self.them = env.wrestlers[i], env.wrestlers[1 - i]
        self._hits_seen = len(self.them.hits)
        self._strikes_seen = 0
        self._strike_ends: deque = deque(maxlen=16)      # (t1, open hand?) of my finished strikes
        self._paid_window: deque = deque()               # (t, paid) of the last second
        self.drained = 0.0                # their body stamina my open-hand blows took
        self.blows = 0                    # open-hand blows that drained
        self.t_hands_body = 0.0           # s with hands on their trunk/head (no belt)
        self.t_belt = 0.0                 # s with a hand on their mawashi
        self.t_contact = 0.0              # s touching at all
        self.touching = False             # touching them this step (> 20 N)
        self.back_dist = 0.0              # m moved away from them while they came on
        self._hand_window: deque = deque()  # (t, push / my weight), last OSHI_KEEP s
        self.t_last_touch: float | None = None   # when they last touched me (> 20 N)
        self.tips: list[float] = []       # oshi / tsuppari: each time they tipped away from me (OSHI_TIP) or went down (OSHI_UP)
        self._blows: deque = deque()      # (t1, smack N) of my open-hand strikes on their head / trunk
        self._tipped = False              # tipped and not yet caught themselves
        self._down = False                # went down (pelvis under OSHI_UP x its start)
        self._z0: float | None = None     # their pelvis height at the first step
        # henka: their line of travel (world xy unit vector; the stage sets it, else
        # their velocity's direction each step), whether they have passed me, and my
        # offset off their line when we first met (touched or they passed)
        self.line: np.ndarray | None = None
        self.passed = False
        self.side_at_meet: float | None = None
        # tsuri: the share of their weight I carry (smoothed), its recent history,
        # its peak, and time they spent off the clay held up by me
        self._their_geoms = set(np.asarray(self.them.geoms).tolist())
        self._their_mass = float(sum(env.model.body_mass[b] for b in self.them.body_ids))
        self._prev_vz: float | None = None
        self.carried = 0.0
        self.carried_peak = 0.0
        self.t_air = 0.0
        self._carry_window: deque = deque()   # (t, carried) of the last TSURI_WINDOW s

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
        if any(belt):
            self.t_belt += dt
        elif on_body > 0.05 * weight:
            self.t_hands_body += dt

        # along the line between us: my speed away from them, theirs toward me
        me_c = d.subtree_com[self.me.b["pelvis"]]
        th_c = d.subtree_com[self.them.b["pelvis"]]
        u = (th_c - me_c)[:2]
        u /= max(np.linalg.norm(u), 1e-6)
        my_back = -float(d.subtree_linvel[self.me.b["pelvis"]][:2] @ u)
        their_on = -float(d.subtree_linvel[self.them.b["pelvis"]][:2] @ u)
        if my_back > 0.05 and their_on > 0.05:
            self.back_dist += my_back * dt

        self._hand_window.append((env.t, push / weight))
        if self.slot in ("oshi", "tsuppari"):
            back = self._lean(env, toward_me=False)
            z = float(d.xpos[self.them.b["pelvis"]][2])
            if self._z0 is None:
                self._z0 = z
            if back < OSHI_TIP_RESET and z > OSHI_UP * self._z0:   # caught themselves (not: landed)
                self._tipped = False
            elif back > OSHI_TIP and not self._tipped:
                self._tipped = True
                self.tips.append(env.t)
            if z < OSHI_UP * self._z0 and not self._down:
                self._down = True
                self.tips.append(env.t)
        while self._hand_window and env.t - self._hand_window[0][0] > OSHI_KEEP:
            self._hand_window.popleft()
        side = self._henka(d, me_c, th_c, touching > 20.0)
        air = self._carry(env, any(belt))

        paid = self._tsuppari(env, balance)
        s = self.slot
        if s == "oshi":
            return float(np.tanh(push / (OSHI_FORCE * weight))) - 0.3 * sum(belt) / 2
        if s == "tsuppari":
            return paid
        if s == "yotsu":
            return 0.5 * sum(belt) + YOTSU_INSIDE * sum(inside)
        if s == "hiki":
            phi = HIKI_PHI * self._lean_toward_me(env)
            pull = self._phi.step(env, phi)
            if self.yank > 0.0:
                pull += min(self.yank, 1.0) * self._yank(env, u, weight)
            return pull
        if s == "henka":
            return side
        if s == "tsuri":
            held = float(any(belt))
            lift = max(0.0, self.carried - TSURI_FLOOR) / (1.0 - TSURI_FLOOR)
            return TSURI_BELT * sum(belt) + held * TSURI_CARRY * lift + TSURI_AIR * air
        return 0.0

    def hand_push(self) -> float:
        """Mean push (my hands + forearms on their head / trunk / arms) over the
        OSHI_WINDOW s up to their last touch of me, x my weight (0 if they never did)."""
        if not self._hand_window or self.t_last_touch is None:
            return 0.0
        t1 = self.t_last_touch
        f = [p for t, p in self._hand_window if t1 - OSHI_WINDOW < t <= t1 + 1e-9]
        return float(np.mean(f)) if f else 0.0

    def shove(self) -> float:
        """The highest push (as hand_push's, averaged over OSHI_SHOVE_DT s) in the
        OSHI_WINDOW s up to OSHI_TIP_LATE s past any time they tipped away from me or
        went down (`tips`), x my weight (0 if they did neither)."""
        best = 0.0
        for t1 in self.tips:
            f = [p for t, p in self._hand_window if t1 - OSHI_WINDOW - OSHI_SHOVE_DT < t <= t1 + OSHI_TIP_LATE + 1e-9]
            if f:
                k = max(1, min(len(f), int(round(OSHI_SHOVE_DT / max(self._dt, 1e-6)))))
                best = max(best, float(np.max(np.convolve(f, np.ones(k) / k, mode="valid"))))
        return best

    def blow(self) -> float:
        """tsuppari: the hardest open-hand blow (smack N) on their head / trunk in the
        OSHI_WINDOW s up to OSHI_TIP_LATE s past any time they tipped away from me or
        went down (`tips`; 0 if they did neither)."""
        return max((b for t1 in self.tips for t, b in self._blows
                    if t1 - OSHI_WINDOW <= t <= t1 + OSHI_TIP_LATE + 1e-9), default=0.0)

    def _henka(self, d, me_c, th_c, touching: bool) -> float:
        """Track their line of travel and whether they have passed me; the henka
        shaping: 0..1, my offset off their line (HENKA_SIDE pays in full) while they
        are still coming at me (ahead of me on their line, moving along it)."""
        vel = d.subtree_linvel[self.them.b["pelvis"]][:2]
        u = self.line
        if u is None:
            sp = float(np.linalg.norm(vel))
            if sp < 0.1:
                return 0.0
            u = vel / sp
        rel = (me_c - th_c)[:2]              # me, seen from them
        ahead = float(rel @ u)               # > 0: I'm still in front of them
        lateral = abs(float(rel[0] * u[1] - rel[1] * u[0]))
        if ahead < 0.0 and self.line is not None:
            self.passed = True
        if self.side_at_meet is None and (touching or self.passed):
            self.side_at_meet = lateral
        if self.passed or ahead <= 0.0 or float(vel @ u) < 0.1:
            return 0.0
        return float(np.clip(lateral / HENKA_SIDE, 0.0, 1.0))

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
        raw = float(np.clip((mg + self._their_mass * az - ground) / mg, -1.0, 2.0))
        if not first:
            self.carried += TSURI_SMOOTH * (raw - self.carried)
        c = float(np.clip(self.carried, 0.0, 1.0))
        self.carried_peak = max(self.carried_peak, c)
        self._carry_window.append((env.t, c))
        while self._carry_window and env.t - self._carry_window[0][0] > TSURI_WINDOW:
            self._carry_window.popleft()
        air = belt and ground <= 0.0 and vz > -0.3 and self.carried >= TSURI_AIR_MIN
        if air:
            self.t_air += env.dt
        self.carried = c
        return float(air)

    def carry_mean(self) -> float:
        """Mean carried share over the last TSURI_WINDOW s."""
        return float(np.mean([c for _, c in self._carry_window])) if self._carry_window else 0.0

    def _yank(self, env, u: np.ndarray, weight: float) -> float:
        """0..1: hiki's yank, the horizontal force my grips on them pull them toward
        me with (along `u`, me -> them), tanh(F / (YANK_FORCE x my weight)). A grip's
        spring pulls the held body by minus its force on my hand, so this is my
        hands' force along u. Pays reaching, gripping and pulling before they move
        (the lean potential only pays once they come forward); hand contact without a
        grip is left out (a contact force only pushes). Sets `yank_now`, `t_yank`."""
        body_ids = self.them.body_ids
        f = sum(float(g.force[:2] @ u) for g in self.me.grips if g.active and g.body in body_ids)
        y = float(np.tanh(max(0.0, f) / (YANK_FORCE * weight)))
        self.yank_now = y
        if y >= 0.5:
            self.t_yank += env.dt
        return y

    def _lean_toward_me(self, env) -> float:
        """0..1: how far their capture point is past the middle of their feet, toward
        me (full at HIKI_REACH m)."""
        return float(np.clip(self._lean(env) / HIKI_REACH, 0.0, 1.0))

    def _lean(self, env, toward_me: bool = True) -> float:
        """m their capture point is past the middle of their feet, toward me (or,
        with toward_me False, away from me)."""
        d, w = env.data, self.them
        com = d.subtree_com[w.b["pelvis"]]
        vel = d.subtree_linvel[w.b["pelvis"]]
        omega = np.sqrt(9.81 / max(com[2], 0.3))
        cp = com[:2] + vel[:2] / omega
        mid = 0.5 * (d.site_xpos[w.site["foot_l"]] + d.site_xpos[w.site["foot_r"]])[:2]
        to_me = d.subtree_com[self.me.b["pelvis"]][:2] - mid
        to_me /= max(np.linalg.norm(to_me), 1e-6)
        x = float((cp - mid) @ to_me)
        return x if toward_me else -x

    def _tsuppari(self, env, balance: float) -> float:
        """Count my finished strikes and their impacts that drained; the reward for
        the ones that ended this step (tsuppari's shaping)."""
        if not env.strikes:
            return 0.0
        ev = env.strikes[self.i].events
        for s in ev[self._strikes_seen:]:
            open_ = not s["fist"] and s["region"] in ("head", "torso")
            self._strike_ends.append((s["t1"], open_))
            if open_:
                self._blows.append((s["t1"], float(s["smack"])))
        self._strikes_seen = len(ev)
        r = 0.0
        hits = self.them.hits
        for region, _peak, drain in hits[self._hits_seen:]:
            ok = region in ("head", "torso") and any(
                open_ and env.t - t1 <= STRIKE_MATCH for t1, open_ in self._strike_ends)
            if ok and drain > 0.0:
                self.drained += drain
                self.blows += 1
                if balance >= TSUPPARI_BAL:
                    r += TSUPPARI_SCALE * drain
        self._hits_seen = len(hits)
        while self._paid_window and env.t - self._paid_window[0][0] > 1.0:
            self._paid_window.popleft()
        room = max(0.0, TSUPPARI_CAP - sum(p for _, p in self._paid_window))
        r = min(r, room)
        if r > 0.0:
            self._paid_window.append((env.t, r))
        return r                          # paid once, when the impact ends

    # ------------------------------------------------------------------ the finish
    def fits(self, kimarite: str | None, f: dict | None = None) -> bool:
        """Does a win (named `kimarite`, with kimarite.features `f`) count as playing
        the slot? By its elements (module docstring), not its name."""
        if self.slot == "henka":           # whatever finished them, once they went past me
            return self.passed
        if kimarite is None or kimarite in SELF_INFLICTED:
            return False
        if self.slot in (None, OWN):
            return True
        el = elements(f or {})
        if self.slot == "oshi":
            return el["push"] and (el["belt"] or self.hand_push() >= OSHI_HAND or self.shove() >= OSHI_SHOVE)
        if self.slot == "tsuppari":
            return el["push"] and (self.drained >= TSUPPARI_DRAIN or self.blow() >= TSUPPARI_BLOW)
        if self.slot == "hiki":
            return el["pull"]
        if self.slot == "yotsu":
            return el["belt"] or kimarite in FINISHES["yotsu"]
        if self.slot == "tsuri":
            return kimarite in FINISHES["tsuri"] or (el["belt"] and self.carry_mean() >= TSURI_ASSIST)
        return kimarite in FINISHES.get(self.slot, ())

    def descriptors(self, t: float) -> dict:
        """Per-episode numbers (docs/strategies.md's descriptor column)."""
        c = max(self.t_contact, 1e-6)
        return {"hands_body_share": round(self.t_hands_body / c, 3),
                "belt_share": round(self.t_belt / c, 3),
                "blows_per_s": round(self.blows / max(t, 1e-6), 3),
                "drained": round(self.drained, 3),
                "back_dist": round(self.back_dist, 3),
                "hand_push": round(self.hand_push(), 3),
                "shove": round(self.shove(), 3),
                "blow": round(self.blow(), 1),
                "henka_side": round(self.side_at_meet if self.side_at_meet is not None else 0.0, 3),
                "carried_peak": round(self.carried_peak, 3),
                "lift_s": round(self.t_air, 3)}
