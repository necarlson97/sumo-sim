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

    oshi      steady hand force on their trunk / head (not spikes); a small cost
              for holding the mawashi
    tsuppari  each open-hand strike that drained their stamina, paid when the
              impact ends (draining nothing, e.g. light taps, pays nothing); only
              while I keep my balance; capped per second
    yotsu     hands holding their mawashi (more for both, and for inside grips)
    henka     (bouts only: a sidestep at the tachiai needs a charging opponent)
    hiki      moving back while they come forward, more with their capture point
              out past their feet

The finishes are kimarite names (kimarite.classify), grouped by the slot whose play
they come from.
"""
from __future__ import annotations

from collections import deque

import numpy as np

from .env import STRAT_K
from .kimarite import HAND, HEAD, MAWASHI, TORSO

SLOTS = ("oshi", "tsuppari", "yotsu", "henka", "hiki")
assert len(SLOTS) <= STRAT_K
OWN = "own"            # z = 0: "your call"

FINISHES = {
    "oshi": {"oshidashi", "oshitaoshi", "tsukidashi", "tsukitaoshi"},
    "tsuppari": {"tsukidashi", "tsukitaoshi", "oshidashi", "oshitaoshi"},   # and the drain (below)
    "yotsu": {"yorikiri", "yoritaoshi", "uwatenage", "shitatenage", "tsuridashi", "tsuriotoshi", "kimedashi",
              "sukuinage"},
    "hiki": {"hatakikomi", "hikiotoshi", "katasukashi", "tsukiotoshi", "kotenage"},
}
# finishes that are nobody's doing: they lost it on their own
SELF_INFLICTED = {"fumidashi", "koshikudake", "tsukite"}

OSHI_FORCE = 0.6        # x my weight: hand force on trunk/head that pays in full
YOTSU_INSIDE = 0.25     # extra per inside (shitate) belt grip
TSUPPARI_SCALE = 8.0    # reward per unit of their body stamina drained by one blow
TSUPPARI_CAP = 1.5      # reward per second at most
TSUPPARI_BAL = 0.5      # balance_reward floor below which a blow pays nothing
TSUPPARI_DRAIN = 0.12   # their body stamina my blows must drain for a tsuppari win
STRIKE_MATCH = 0.25     # s: an impact ending this soon after my strike ended is that strike's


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

    def __init__(self, env, slot: str | None, i: int = 0):
        self.slot = slot
        self.i = i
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
        self.back_dist = 0.0              # m moved away from them while they came on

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
        touching = 0.0 if pair is None else float(pair.sum())
        grips = fr["grips"][self.i] if fr is not None else [(-1, False, 0.0)] * 2
        belt = [g[0] == MAWASHI for g in grips]
        inside = [g[0] == MAWASHI and g[1] for g in grips]
        if touching > 20.0:
            self.t_contact += dt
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

        paid = self._tsuppari(env, balance)
        s = self.slot
        if s == "oshi":
            return float(np.tanh(on_body / (OSHI_FORCE * weight))) - 0.3 * sum(belt) / 2
        if s == "tsuppari":
            return paid
        if s == "yotsu":
            return 0.5 * sum(belt) + YOTSU_INSIDE * sum(inside)
        if s == "hiki":
            pull = float(np.clip(my_back, 0, 0.6) * np.clip(their_on, 0, 0.6)) / 0.36
            return pull + 0.5 * self._off_feet(env)
        return 0.0

    def _off_feet(self, env) -> float:
        """0..1: how far their capture point is past their feet, toward me."""
        d, w = env.data, self.them
        com = d.subtree_com[w.b["pelvis"]]
        vel = d.subtree_linvel[w.b["pelvis"]]
        omega = np.sqrt(9.81 / max(com[2], 0.3))
        cp = com[:2] + vel[:2] / omega
        mid = 0.5 * (d.site_xpos[w.site["foot_l"]] + d.site_xpos[w.site["foot_r"]])[:2]
        to_me = d.subtree_com[self.me.b["pelvis"]][:2] - mid
        to_me /= max(np.linalg.norm(to_me), 1e-6)
        past = float((cp - mid) @ to_me) - 0.15      # ~ half a foot past the middle of the feet
        return float(np.clip(past / 0.25, 0.0, 1.0))

    def _tsuppari(self, env, balance: float) -> float:
        """Count my finished strikes and their impacts that drained; the reward for
        the ones that ended this step (tsuppari's shaping)."""
        if not env.strikes:
            return 0.0
        ev = env.strikes[self.i].events
        for s in ev[self._strikes_seen:]:
            self._strike_ends.append((s["t1"], not s["fist"] and s["region"] in ("head", "torso")))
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
    def fits(self, kimarite: str | None) -> bool:
        """Does a win by `kimarite` count as playing the slot?"""
        if kimarite is None or kimarite in SELF_INFLICTED:
            return False
        if self.slot in (None, OWN):
            return True
        if self.slot == "tsuppari":
            return kimarite in FINISHES["tsuppari"] and self.drained >= TSUPPARI_DRAIN
        return kimarite in FINISHES.get(self.slot, ())

    def descriptors(self, t: float) -> dict:
        """Per-episode numbers (docs/strategies.md's descriptor column)."""
        c = max(self.t_contact, 1e-6)
        return {"hands_body_share": round(self.t_hands_body / c, 3),
                "belt_share": round(self.t_belt / c, 3),
                "blows_per_s": round(self.blows / max(t, 1e-6), 3),
                "drained": round(self.drained, 3),
                "back_dist": round(self.back_dist, 3)}
