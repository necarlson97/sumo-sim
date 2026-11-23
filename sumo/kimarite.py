"""Name the winning technique (kimarite) of a finished bout.

`FinishTracker` keeps a rolling window of the last ~1.5 s of a two-wrestler
episode, every control step and whether or not the episode is being recorded:
each wrestler's centre of mass and velocity, facing, chest tilt, foot contacts,
grips (what part they hold and whether the arm is inside or outside the
opponent's arm), and the contact force between every pair of body parts.

`classify` boils that window down to a handful of features (who was moving
which way, belt or no belt, strikes, spin, lift, trips, fall direction, what
touched the floor) and runs ordered rules over them. The thresholds are first
guesses, all collected below so they can be tuned against replays.
"""
from __future__ import annotations

from collections import deque

import numpy as np

PARTS = ("head", "torso", "mawashi", "arm", "hand", "leg", "foot")
HEAD, TORSO, MAWASHI, ARM, HAND, LEG, FOOT = range(len(PARTS))
_PART_OF = {"head": HEAD, "abdomen": TORSO, "chest": TORSO, "pelvis": MAWASHI, "mawashi": MAWASHI,
            "upper_arm": ARM, "forearm": ARM, "hand": HAND, "thigh": LEG, "shin": LEG, "foot": FOOT}

WINDOW = 1.5            # s of history kept

# ---- thresholds (tune against replays)
END = 0.3               # s: "at the finish" = this long before the end
GRIP_RECENT = 0.6       # s: a grip held this recently still counts
STRIKE_ON = 150.0       # N: hand-on-body force that starts a strike...
STRIKE_OFF = 40.0       # N: ...after dropping below this
STRIKES_TSUKI = 2       # strikes in the window that make it a thrusting win
PUSH_MIN = 60.0         # N: mean winner->loser force that counts as being pushed
NO_CONTACT = 20.0       # N: mean force below this over the last second = untouched, if also...
# ...the contact never reached TOUCH_PEAK (a TOUCH_AVG s running mean) over the WINDOW and the
# winner held no grip in the last GRIP_RECENT_UNTOUCHED s. Since 2026-11-23: the last second
# alone called a pull-down self-inflicted (tsukite / koshikudake) whenever the puller had let go
# ~0.5 s before the loser landed (pull_still probes: ~1 in 3 of a brake-cue help's episodes)
TOUCH_PEAK = 100.0      # N
TOUCH_AVG = 0.25        # s
GRIP_RECENT_UNTOUCHED = 1.0  # s
AWAY = 0.15             # m/s: loser moving away from (+) / toward (-) the winner
SPIN = 1.2              # rad: loser yaw change over SPIN_T that makes it a throw
SPIN_T = 0.8
BACK_TURNED = -0.3      # loser facing . (toward winner) below this = back turned
LIFT = 0.25             # s: loser feet-off-floor while held on the belt
LEG_FORCE = 80.0        # N: winner leg/foot on loser's leg = a trip ...
HOOK_PAST = 0.05        # m: ... while the winner hooks (hookers): their ankle wrapped this far past the loser's leg
HOOK_MIN = 0.15         # s: a hook holds this long to count; shorter gaps are bridged
EDGE_NEAR = 0.35        # m: "at the bales"
PRESSING = 0.2          # m/s: loser driving toward the winner (utchari)
FALL_FACE_T = 0.6       # s before the end: the loser's facing that fall_front / loser_fwd are judged by
CARRY_ON = 0.3          # m/s: loser still moving forward (their facing) at the finish = pulled / slapped down
# down onto their front without being driven back = pulled / slapped down too (2026-11-23): the loser
# falls onto their front (fall_front, by their facing before the fall) above ONTO_FRONT while their
# speed along that facing (loser_fwd) is above NOT_DRIVEN_BACK. A twisting pull can end with the
# winner stepping in after them, which loser_away / winner_into read as a push. Probe replays
# (drills_simple, ~500 down finishes): 2-3% of push's pushes fit, B being driven back ~-1.3 m/s
ONTO_FRONT = 0.5
NOT_DRIVEN_BACK = -0.3     # m/s


def _yaw_robust(R: np.ndarray) -> float:
    """A body's heading (rad) that holds while it tips: the yaw of its forward axis
    and of its left axis (less 90 deg), each weighted by how level it lies. The
    forward axis alone (Wrestler.heading) points near straight up in a backward fall,
    and its yaw then swings: until 2026-11-19 that read as a spin (a 2.6 rad "spin"
    of the pelvis while the chest turned 0.1), so straight backward falls were
    called twist-downs and throws (tsukiotoshi, sukuinage)."""
    fx, fy = R[:2, 0], R[:2, 1]
    wx, wy = float(fx @ fx), float(fy @ fy)
    ax = np.arctan2(fx[1], fx[0])
    ay = np.arctan2(fy[1], fy[0]) - 0.5 * np.pi
    return float(np.arctan2(wx * np.sin(ax) + wy * np.sin(ay), wx * np.cos(ax) + wy * np.cos(ay)))


def _part(name: str) -> int:
    base = name.rsplit("_", 1)[0] if name.endswith(("_l", "_r")) else name
    return _PART_OF.get(base, -1)


class FinishTracker:
    def __init__(self, env, window: float = WINDOW):
        m = env.model
        self.ws = env.wrestlers
        self.geom_part = np.full(m.ngeom, -1)
        self.body_part = np.full(m.nbody, -1)
        for w in self.ws:
            for g in w.geoms:
                self.geom_part[g] = _part(m.geom(g).name[len(w.p):])
            for b in w.body_ids:
                self.body_part[b] = _part(m.body(b).name[len(w.p):])
        # push's pushers (strategies.SlotTracker): my hand / forearm (0 / 1) on their
        # head, trunk or arms (ARM: upper arm, forearm); finer than PARTS, whose ARM
        # lumps the forearm with the upper arm (a shoulder charge is no hand push)
        self.pusher = np.full(m.ngeom, -1)
        for w in self.ws:
            for g in w.geoms:
                n = m.geom(g).name[len(w.p):]
                base = n.rsplit("_", 1)[0] if n.endswith(("_l", "_r")) else n
                self.pusher[g] = {"hand": 0, "forearm": 1}.get(base, -1)
        self._push = np.zeros((2, 2))       # [pushing wrestler, hand / forearm], N x s this step
        self.shins = [[m.body(w.p + "shin_" + s).id for s in "lr"] for w in self.ws]   # knees: Wrestler.b has none
        self.frames = deque(maxlen=int(round(window / (env.cfg.timestep * env.cfg.frame_skip))) + 1)
        self._pair = np.zeros((len(PARTS), len(PARTS)))
        self._acc_t = 0.0

    def reset(self):
        self.frames.clear()
        self.begin_step()

    def begin_step(self):
        self._pair[:] = 0.0
        self._push[:] = 0.0
        self._acc_t = 0.0

    def add_contact(self, owner_a: int, geom_a: int, geom_b: int, fn: float, h: float):
        """One wrestler-on-wrestler contact for one physics step (rows: wrestler A's part)."""
        pa, pb = self.geom_part[geom_a], self.geom_part[geom_b]
        if pa < 0 or pb < 0:
            return
        if owner_a == 0:
            self._pair[pa, pb] += fn * h
        else:
            self._pair[pb, pa] += fn * h
        for g, o, part in ((geom_a, owner_a, pb), (geom_b, 1 - owner_a, pa)):
            k = self.pusher[g]
            if k >= 0 and part in (HEAD, TORSO, ARM):
                self._push[o, k] += fn * h

    def add_time(self, h: float):
        self._acc_t += h

    def end_step(self, env):
        d = env.data
        R = env.cfg.ring_radius
        f = {"t": env.t, "pair": self._pair / max(self._acc_t, 1e-9), "push": self._push / max(self._acc_t, 1e-9)}
        com, vel, fwd, up, yaw, feet, edge, grips, legs = [], [], [], [], [], [], [], [], []
        for i, w in enumerate(self.ws):
            pel = w.b["pelvis"]
            c = d.subtree_com[pel].copy()
            com.append(c)
            vel.append(d.subtree_linvel[pel].copy())
            Rc = d.xmat[w.b["chest"]].reshape(3, 3)
            yc = _yaw_robust(Rc)        # (the chest's forward axis alone flips past vertical in a backward fall)
            fwd.append(np.array([np.cos(yc), np.sin(yc)]))
            up.append(Rc[:, 2].copy())
            yaw.append(_yaw_robust(d.xmat[pel].reshape(3, 3)))
            feet.append(w.foot_contact.copy())
            edge.append(R - np.hypot(c[0], c[1]))
            grips.append([self._grip(env, i, h) for h in range(2)])
            legs.append([[d.xpos[self.shins[i][k]].copy(), d.xpos[w.b["foot_" + s]].copy()] for k, s in enumerate("lr")])
        f.update(com=np.array(com), vel=np.array(vel), fwd=np.array(fwd), up=np.array(up),
                 yaw=np.array(yaw), feet=np.array(feet), edge=np.array(edge), grips=grips,
                 legs=np.array(legs))       # [wrestler, side l/r, knee / ankle, xyz]
        self.frames.append(f)

    def _grip(self, env, i: int, h: int):
        """(part held, inside?, force N) for hand h of wrestler i; part -1 = nothing."""
        w = self.ws[i]
        g = w.grips[h]
        if not g.active or g.max_force <= 0 or len(self.ws) < 2:
            return (-1, False, 0.0)
        o = self.ws[1 - i]
        if g.body not in o.body_ids:
            return (-1, False, 0.0)
        d = env.data
        # inside (shitate) = my elbow sits between the opponent's elbow on that side
        # and their midline, in the opponent's heading frame
        org, Rh, _ = o.heading(d)
        R = d.xmat[g.body].reshape(3, 3)
        anchor_y = ((d.xpos[g.body] + R @ g.local - org) @ Rh)[1]
        their = [((d.xpos[o.b[k]] - org) @ Rh)[1] for k in ("forearm_l", "forearm_r")]
        same = [y for y in their if np.sign(y) == np.sign(anchor_y)]
        their_y = min(same or their, key=lambda y: abs(y - anchor_y))
        mine_y = ((d.xpos[w.b["forearm_l" if h == 0 else "forearm_r"]] - org) @ Rh)[1]
        inside = abs(mine_y) < abs(their_y)
        return (int(self.body_part[g.body]), bool(inside), float(np.linalg.norm(g.force)))


# ---------------------------------------------------------------------- features
def _first_touch(env, loser: int):
    """The loser's touch that ended it: (part, outside, is_foot), earliest in the final step."""
    w = env.wrestlers[loser]
    best = None
    for geom, (t, outside) in env.events["floor_t"][loser].items():
        foot = geom in w.foot_geoms
        if foot and not outside:
            continue
        if best is None or t < best[0]:
            best = (t, env.model.geom(geom).name[len(w.p):], outside, foot)
    return best[1:] if best else (None, False, False)


def _trip_side(env, winner: int, loser: int) -> str:
    """'outside' if the winner's nearer leg hooks the loser's leg from outside, else 'inside'."""
    d = env.data
    W, L = env.wrestlers[winner], env.wrestlers[loser]
    org, Rh, _ = L.heading(d)
    lf = [((d.xpos[L.b[k]] - org) @ Rh) for k in ("foot_l", "foot_r")]
    best = None
    for k in ("foot_l", "foot_r"):
        p = (d.xpos[W.b[k]] - org) @ Rh
        for q in lf:
            dist = np.linalg.norm((p - q)[:2])
            if best is None or dist < best[0]:
                best = (dist, abs(p[1]) > abs(q[1]))
    return "outside" if best and best[1] else "inside"


def _closest(p1, p2, q1, q2):
    """The closest points of segments p1-p2 and q1-q2: (on p, on q)."""
    u, v, r = p2 - p1, q2 - q1, p1 - q1
    a, b, c, e, f = u @ u, u @ v, v @ v, u @ r, v @ r
    den = a * c - b * b
    s = np.clip((b * f - c * e) / den, 0.0, 1.0) if den > 1e-12 else 0.0
    t = np.clip((b * s + f) / c, 0.0, 1.0) if c > 1e-12 else 0.0
    s = np.clip((b * t - e) / a, 0.0, 1.0) if a > 1e-12 else 0.0
    return p1 + u * s, q1 + v * t


def _spans(on: np.ndarray, merge: int, least: int) -> list:
    """[first, end) runs where `on` holds, gaps under `merge` frames bridged, runs
    under `least` frames dropped (as event_icons.gd _spans)."""
    out, start = [], -1
    for k in range(len(on) + 1):
        o = k < len(on) and on[k]
        if o and start < 0:
            start = k
        elif not o and start >= 0:
            if out and start - out[-1][1] < merge:
                out[-1][1] = k
            else:
                out.append([start, k])
            start = -1
    return [s for s in out if s[1] - s[0] >= least]


def hookers(F: list) -> np.ndarray:
    """Per frame, which wrestler is hooking the other's leg (0 / 1) or -1. The
    leg-on-leg force is one number for both, so it is told from the legs: of the
    two nearest each other (knee to ankle), the hooker's has wrapped behind the
    other's: its ankle at least HOOK_PAST further along (from its own side toward
    the other's) than where the legs touch, and HOOK_PAST further than the other
    ankle is past it (both past = legs crossed). Shin against shin, walking in, has
    neither. A hook must hold HOOK_MIN, shorter gaps bridged, so footsteps and a
    stuttering force can't flick it from one to the other. The viewer's trip icon
    (event_icons.gd _add_trips) draws the same."""
    raw = np.full(len(F), -1)
    for k, f in enumerate(F):
        if "legs" not in f or f["pair"][[LEG, FOOT]][:, [LEG, FOOT]].sum() <= LEG_FORCE:
            continue
        L = f["legs"]
        P, Q, a, b = min(((*_closest(L[0, a, 0], L[0, a, 1], L[1, b, 0], L[1, b, 1]), a, b)
                          for a in range(2) for b in range(2)),
                         key=lambda x: np.linalg.norm(x[0] - x[1]))
        u = (f["com"][1] - f["com"][0])[:2]
        u = u / max(float(np.linalg.norm(u)), 1e-6)
        past0 = float((L[0, a, 1] - Q)[:2] @ u)
        past1 = float((L[1, b, 1] - P)[:2] @ -u)
        if past0 > HOOK_PAST and past0 - past1 > HOOK_PAST:
            raw[k] = 0
        elif past1 > HOOK_PAST and past1 - past0 > HOOK_PAST:
            raw[k] = 1
    out = np.full(len(F), -1)
    if len(F) > 1:
        n = max(1, int(round(HOOK_MIN / max(F[1]["t"] - F[0]["t"], 1e-6))))
        for i in range(2):
            for s, e in _spans(raw == i, n, n):
                out[s:e] = i
    return out


def features(tracker: FinishTracker, env, winner: int) -> dict:
    F = list(tracker.frames)
    w, l = winner, 1 - winner
    T = np.array([f["t"] for f in F])
    end = T[-1]
    com = np.array([f["com"] for f in F])
    vel = np.array([f["vel"] for f in F])
    pair = np.array([f["pair"] if w == 0 else f["pair"].T for f in F])     # rows: winner's part
    d = com[:, l, :2] - com[:, w, :2]
    dir_wl = d / np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-6)

    def last(s):
        return T >= end - s - 1e-9

    def at(s):          # index of the frame ~s before the end
        return int(np.searchsorted(T, end - s))

    fin = last(END)
    loser_away = float(np.mean(np.sum(vel[fin, l, :2] * dir_wl[fin], axis=1)))
    winner_adv = float(np.mean(np.sum(vel[fin, w, :2] * dir_wl[fin], axis=1)))
    fwd_l = np.array([f["fwd"][l] for f in F])
    facing = np.sum(fwd_l * -dir_wl, axis=1)
    yaw = np.unwrap(np.array([f["yaw"] for f in F]), axis=0)
    i0 = at(SPIN_T)
    loser_spin = float(abs(yaw[-1, l] - yaw[i0, l]))
    winner_spin = float(abs(yaw[-1, w] - yaw[i0, w]))

    # the winner's grips: the hand that pulled hardest recently, and what it held
    rec = [f for f in F if f["t"] >= end - GRIP_RECENT]
    held = {h: [f["grips"][w][h] for f in rec if f["grips"][w][h][0] >= 0] for h in range(2)}
    belt_hands = sum(any(g[0] == MAWASHI for g in held[h]) for h in range(2))
    arm_hands = sum(any(g[0] == ARM for g in held[h]) for h in range(2))
    main = max(range(2), key=lambda h: np.mean([g[2] for g in held[h]]) if held[h] else -1.0)
    if held[main]:
        parts = [g[0] for g in held[main]]
        main_part = PARTS[max(set(parts), key=parts.count)]
        main_inside = bool(np.mean([g[1] for g in held[main]]) > 0.5)
    else:
        main_part, main_inside = None, False

    # strikes: winner hand onto loser head/torso, rising edges over the window
    hand_on = pair[:, HAND, [HEAD, TORSO]].sum(axis=1)
    strikes, armed = 0, True
    for x in hand_on:
        if armed and x > STRIKE_ON:
            strikes, armed = strikes + 1, False
        elif x < STRIKE_OFF:
            armed = True

    attackers = [HEAD, TORSO, ARM, HAND]
    push = float(pair[last(0.5)][:, attackers][:, :, [HEAD, TORSO, MAWASHI, ARM]].sum(axis=(1, 2)).mean())
    contact = float(pair[last(1.0)].sum(axis=(1, 2)).mean())
    total = pair.sum(axis=(1, 2))
    n_avg = max(1, int(round(TOUCH_AVG / max(float(np.median(np.diff(T))) if len(T) > 1 else 1.0, 1e-6))))
    contact_peak = float(np.max(np.convolve(total, np.ones(n_avg) / n_avg, mode="valid"))) if len(total) >= n_avg \
        else float(total.mean()) if len(total) else 0.0
    held_recent = any(f["grips"][w][h][0] >= 0 for f in F if f["t"] >= end - GRIP_RECENT_UNTOUCHED for h in range(2))
    hand_on_upper = float(pair[last(0.5)][:, [HAND, ARM]][:, :, [HEAD, TORSO]].sum(axis=(1, 2)).mean())
    # leg-on-leg force, counted only while the winner is the one hooking
    hooked = hookers(F) == w
    legs_on = pair[:, [LEG, FOOT]][:, :, [LEG, FOOT]].sum(axis=(1, 2))
    leg_force = float((legs_on * hooked)[last(0.6)].mean())

    # lift: loser off the floor, held on the belt, not just falling
    lift, run = 0.0, 0.0
    for f in F:
        off = f["feet"][l].sum() == 0 and f["vel"][l, 2] > -0.3 and \
            any(f["grips"][w][h][0] == MAWASHI for h in range(2))
        run = run + env.dt if off else 0.0
        lift = max(lift, run)

    up_l = F[-1]["up"][l]
    tilt = float(np.linalg.norm(up_l[:2]))
    fall_toward = float(-(up_l[:2] @ dir_wl[-1]) / max(tilt, 1e-6))   # +1 onto the winner, -1 away
    # the same fall judged by the loser's own facing before it (+1 onto their front, -1 onto
    # their back), and their speed along that facing at the finish: a slap-down after a
    # sidestep falls forward and away from the winner, which fall_toward reads as pushed
    face0 = fwd_l[at(FALL_FACE_T)]
    fall_front = float((up_l[:2] @ face0) / max(tilt, 1e-6))
    loser_fwd = float(np.mean(vel[fin, l, :2] @ face0))
    # the winner's speed into the loser's front (against their facing): driving into them,
    # where winner_adv (toward them) also counts following them past as they go by
    winner_into = float(np.mean(vel[fin, w, :2] @ -face0))

    early = T <= end - 0.4
    winner_edge_early = float(min(f["edge"][w] for f, e in zip(F, early) if e)) if early.any() else 9.0
    pressing = float(np.mean(np.sum(vel[early, l, :2] * -dir_wl[early], axis=1))) if early.any() else 0.0

    part, outside, foot = _first_touch(env, l)
    return {
        "how": "out" if foot else "down", "touch": part, "touch_outside": bool(outside),
        "loser_away": round(loser_away, 3), "winner_adv": round(winner_adv, 3),
        "facing": round(float(facing[at(0.4)]), 3), "facing_end": round(float(facing[-1]), 3),
        "loser_spin": round(loser_spin, 3), "winner_spin": round(winner_spin, 3),
        "belt_hands": belt_hands, "arm_hands": arm_hands, "main_grip": main_part, "main_inside": main_inside,
        "strikes": strikes, "push": round(push, 1), "contact": round(contact, 1),
        "contact_peak": round(contact_peak, 1), "held_recent": held_recent,
        "hand_on_upper": round(hand_on_upper, 1), "leg_force": round(leg_force, 1),
        "trip_side": _trip_side(env, w, l) if leg_force > LEG_FORCE else None,
        "lift": round(lift, 3), "fall_toward": round(fall_toward, 3), "tilt": round(tilt, 3),
        "fall_front": round(fall_front, 3), "loser_fwd": round(loser_fwd, 3), "winner_into": round(winner_into, 3),
        "winner_edge_early": round(winner_edge_early, 3), "pressing": round(pressing, 3),
        "loser_edge": round(float(F[-1]["edge"][l]), 3), "winner_edge": round(float(F[-1]["edge"][w]), 3),
    }


# ---------------------------------------------------------------------- rules
def onto_front(f: dict) -> bool:
    """Down onto their front, not driven back (ONTO_FRONT, NOT_DRIVEN_BACK): pulled or slapped
    down, whatever the winner's feet did at the end. Missing features read as not."""
    return (f.get("how") == "down" and float(f.get("fall_front", 0.0)) > ONTO_FRONT
            and float(f.get("loser_fwd", -9.0)) > NOT_DRIVEN_BACK)


def name(f: dict) -> str:
    """Kimarite from `features`. Ordered: the first rule that fits wins."""
    out = f["how"] == "out"
    belt = f["belt_hands"] > 0
    back_turned = f["facing"] < BACK_TURNED and f["facing_end"] < BACK_TURNED
    spun = f["loser_spin"] > SPIN
    untouched = (f["contact"] < NO_CONTACT and f.get("contact_peak", 0.0) < TOUCH_PEAK
                 and not f.get("held_recent", False))

    if untouched:
        if out:
            return "fumidashi"      # stepped out on their own
        return "tsukite" if f["touch"] and f["touch"].startswith("hand") else "koshikudake"
    if f["lift"] >= LIFT and belt:
        return "tsuridashi" if out else "tsuriotoshi"
    if back_turned and not spun:
        return "okuridashi" if out else "okuritaoshi"
    if (f["winner_edge_early"] < EDGE_NEAR and f["pressing"] > PRESSING and f["winner_spin"] > SPIN / 2
            and f["loser_edge"] < f["winner_edge"]):
        return "utchari"

    if out:
        if f["arm_hands"] == 2:
            return "kimedashi"
        if belt:
            return "yorikiri"
        if f["strikes"] >= STRIKES_TSUKI:
            return "tsukidashi"
        return "oshidashi"

    # down
    if f["trip_side"]:
        return "sotogake" if f["trip_side"] == "outside" else "uchigake"
    if spun:
        g = f["main_grip"]
        if g == "mawashi":
            return "shitatenage" if f["main_inside"] else "uwatenage"
        if g == "torso" and f["main_inside"]:
            return "sukuinage"
        if g == "arm":
            return "kotenage"
        return "katasukashi" if f["hand_on_upper"] > PUSH_MIN and f["fall_toward"] > 0 else "tsukiotoshi"
    if (f["loser_away"] < -AWAY or (f["fall_toward"] > 0.3 and f["winner_adv"] < 0)
            or (f.get("loser_fwd", 0.0) > CARRY_ON and not belt) or onto_front(f)):
        # pulled or slapped down onto their face: coming at the winner, falling onto them, or
        # still going forward (their own facing) as they go down, e.g. carried on past a sidestep
        # (away from where the winner now is, which loser_away / fall_toward read as pushed)
        if f["arm_hands"]:
            return "hikiotoshi"
        return "hatakikomi" if f["hand_on_upper"] > PUSH_MIN else "hikiotoshi"
    if belt:
        return "yoritaoshi"
    if f["strikes"] >= STRIKES_TSUKI:
        return "tsukitaoshi"
    if f["push"] > PUSH_MIN or f["loser_away"] > AWAY:
        return "oshitaoshi"
    return "tsukiotoshi"


def classify(env, winner: int | None) -> tuple[str | None, dict]:
    """(kimarite, features) for a decided bout; (None, {}) for a draw."""
    tr = getattr(env, "finish", None)
    if winner is None or tr is None or len(tr.frames) < 2:
        return None, {}
    f = features(tr, env, winner)
    return name(f), f
