"""Choreography for the pose follower (docs/ceremonies.md): sequences of keyframed poses the
`choreo` stage asks a wrestler to follow, and the observation they make (env POSE_OBS).

A pose is written in the action's own units (sumo/wrestler.py): the hand, foot and head
targets (heading frame, -1..1 of TARGET_NEG / TARGET_POS, scaled to the body), the feet's
turn, twist, gaze, pelvis pitch and roll and the grips, the 28 `POSE_DIMS`. So "copy the pose into the
action" follows it as far as the body allows, and a clip scales to every body as the action
does. Each pose says which of 8 `GROUPS` it sets (the care mask); the rest is the policy's
to balance with. Hip height and where to stand / face are the commands the policy already
follows (the height block, C_GOAL / C_FACE), carried by the same keyframes.

A `Sequence` is keyframes: each one's pose (values on its groups), the time it is reached
and how long the move into it takes (smoothstep from the previous pose's values; a group
coming on starts from neutral, 0), optional hip height (x standing), and a goal spot / facing
relative to where the sequence began (in that start's heading frame). Before the move into
a keyframe starts the previous one holds.

`random_sequence` draws reachable random ones (the general pose follower's half of
training); `clip` builds the authored rituals (CLIPS), each a function of the difficulty
dials (`lift`: shiko's foot height, as a share of full; `speed`: time scale, 1 = full).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .wrestler import A_FOOT, A_GAZE, A_GRIP, A_PELVIS, A_ROLL, A_TARGETS, A_TWIST

# the action dims a pose sets, in action order
POSE_DIMS = np.array(list(range(A_TARGETS.start, A_TARGETS.stop)) + list(range(A_GRIP.start, A_GRIP.stop))
                     + [A_TWIST] + list(range(A_GAZE.start, A_GAZE.stop))
                     + list(range(A_FOOT[0].start, A_FOOT[1].stop)) + [A_PELVIS, A_ROLL])
N_POSE = len(POSE_DIMS)                      # 28 (27 before the pelvis roll, 2026-12-12)
_COL = {int(a): k for k, a in enumerate(POSE_DIMS)}


def _cols(*action_dims) -> list[int]:
    return [_COL[int(a)] for a in action_dims]


# the care mask's groups: name -> pose columns (EFFECTORS order for the targets: hand_l,
# hand_r, foot_l, foot_r, head)
GROUPS = {
    "hand_l": _cols(0, 1, 2),
    "hand_r": _cols(3, 4, 5),
    "foot_l": _cols(6, 7, 8, *range(A_FOOT[0].start, A_FOOT[0].stop)),
    "foot_r": _cols(9, 10, 11, *range(A_FOOT[1].start, A_FOOT[1].stop)),
    "head": _cols(12, 13, 14, *range(A_GAZE.start, A_GAZE.stop)),
    "trunk": _cols(A_TWIST, A_PELVIS, A_ROLL),
    "grip_l": _cols(A_GRIP.start),
    "grip_r": _cols(A_GRIP.start + 1),
}
GROUP_NAMES = tuple(GROUPS)
N_GROUPS = len(GROUPS)                       # 8
GROUP_MIRROR = {"hand_l": "hand_r", "hand_r": "hand_l", "foot_l": "foot_r", "foot_r": "foot_l",
                "grip_l": "grip_r", "grip_r": "grip_l"}
# what the policy sees: the pose (values, mask) now and this far ahead (s)
LOOKAHEAD = (0.0, 0.25, 0.5)
POSE_OBS = len(LOOKAHEAD) * (N_POSE + N_GROUPS)        # 108


@dataclass
class Key:
    """One keyframe: reached at `t` (s from the sequence's start) after a `move` s move."""
    t: float
    move: float
    pose: dict = field(default_factory=dict)     # group -> its columns' values (list, GROUPS order)
    height: float | None = None                  # hip height x standing (None: as before)
    goal: tuple | None = None                    # (forward, left) m from the start, start heading
    face: float | None = None                    # rad, from the start heading (+ left)


def _vec(pose: dict) -> tuple[np.ndarray, np.ndarray]:
    v, m = np.zeros(N_POSE), np.zeros(N_GROUPS)
    for g, vals in pose.items():
        vals = np.asarray(vals, dtype=float)
        v[GROUPS[g][:len(vals)]] = vals              # (a short list: the group's later columns 0, e.g. trunk's roll)
        m[GROUP_NAMES.index(g)] = 1.0
    return v, m


def smoothstep(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3.0 - 2.0 * x)


class Sequence:
    """Keyframes in time order (see the module docstring). `name` for replays and logs."""

    def __init__(self, keys: list[Key], name: str = "random", stand_after: float = 1.5):
        self.keys = sorted(keys, key=lambda k: k.t)
        self.name = name
        self._v, self._m = zip(*[_vec(k.pose) for k in self.keys]) if self.keys else ((), ())
        self.length = (self.keys[-1].t if self.keys else 0.0) + stand_after

    def _at(self, t: float) -> int:
        """The keyframe being moved into or held at t: the first not yet reached, else the last."""
        for k, key in enumerate(self.keys):
            if t < key.t:
                return k
        return len(self.keys) - 1

    def pose(self, t: float) -> tuple[np.ndarray, np.ndarray]:
        """(values N_POSE, mask N_GROUPS) at t s."""
        if not self.keys:
            return np.zeros(N_POSE), np.zeros(N_GROUPS)
        k = self._at(t)
        key = self.keys[k]
        prev_v = self._v[k - 1] if k > 0 else np.zeros(N_POSE)
        prev_m = self._m[k - 1] if k > 0 else np.zeros(N_GROUPS)
        v, m = self._v[k], self._m[k]
        start = key.t - key.move
        if t < start:                           # the previous keyframe holds
            return prev_v.copy(), prev_m.copy()
        a = smoothstep((t - start) / max(key.move, 1e-6)) if t < key.t else 1.0
        return prev_v + a * (v - prev_v), m.copy()    # (the new keyframe's groups from its move's start)

    def height(self, t: float) -> float | None:
        """Hip height asked at t (x standing), eased like the poses; None if never set."""
        h_prev = None
        for key in self.keys:
            if key.height is None:
                continue
            start = key.t - key.move
            if t < start:
                return h_prev
            if t < key.t:
                a = smoothstep((t - start) / max(key.move, 1e-6))
                return (1.0 if h_prev is None else h_prev) * (1.0 - a) + key.height * a
            h_prev = key.height
        return h_prev

    def place(self, t: float) -> tuple[tuple | None, float | None]:
        """(goal, face) in effect at t: the last keyframe's whose move has begun."""
        goal = face = None
        for key in self.keys:
            if t < key.t - key.move:
                break
            if key.goal is not None:
                goal = key.goal
            if key.face is not None:
                face = key.face
        return goal, face

    def mirrored(self) -> "Sequence":
        """The same choreography mirrored (heading frame y -> -y): each group's pose through the action's
        mirror, left and right groups swapped, goals' left negated, facings turned the other way."""
        perm, sign = mirror_pose_obs_perm()
        perm, sign = perm[:N_POSE], sign[:N_POSE]              # (one sample's pose part)
        keys = []
        for key, v in zip(self.keys, self._v):
            vm = sign * v[perm]
            pose = {GROUP_MIRROR.get(g, g): list(vm[GROUPS[GROUP_MIRROR.get(g, g)]]) for g in key.pose}
            keys.append(Key(key.t, key.move, pose, key.height,
                            None if key.goal is None else (key.goal[0], -key.goal[1]),
                            None if key.face is None else -key.face))
        out = Sequence(keys, self.name, 0.0)
        out.length = self.length
        return out

    def obs(self, t: float) -> np.ndarray:
        """The pose block (env POSE_OBS): values then mask, at each LOOKAHEAD."""
        parts = []
        for dt in LOOKAHEAD:
            v, m = self.pose(t + dt)
            parts += [v, m]
        return np.concatenate(parts)


class TrackSequence(Sequence):
    """A dense clip (from motion capture, sumo/choreo_mocap.py): pose values, care mask and hip
    height sampled at `rate` Hz, played by linear interpolation (the mask and height: the nearest
    sample's, the height interpolated too). `keys` are sparse stand-ins (one per `KEY_EVERY` s and
    at every mask change) for the choreo lab's timeline only. Without `places` it stays on the spot
    it started at; with them (a clip that travels, `mocap_clip.py --travel`: per sample the spot
    asked, x forward / y left in m, and the facing, rad, both in the start's heading frame, as
    Key.goal / Key.face) `place` plays the clip's own path, interpolated.
    `save` / `load` keep it as JSON (data/choreo_mocap/<name>.json)."""
    KEY_EVERY = 0.5

    def __init__(self, vals, masks, heights, rate: float, name: str = "mocap", stand_after: float = 1.0,
                 info: dict | None = None, places=None):
        self.vals = np.asarray(vals, dtype=float)
        self.masks = np.asarray(masks, dtype=float)
        self.heights = np.asarray(heights, dtype=float)
        self.places = None if places is None else np.asarray(places, dtype=float)   # (n, 3): x, y, face
        self.rate = float(rate)
        self.info = info or {}
        n = len(self.vals)
        keys, last = [], None
        for i in range(n):
            t = i / self.rate
            m = tuple(self.masks[i] > 0.5)
            if m != last or (keys and t - keys[-1].t >= self.KEY_EVERY) or i == n - 1:
                pose = {g: list(self.vals[i][GROUPS[g]]) for g, on in zip(GROUP_NAMES, m) if on}
                keys.append(Key(t, 0.0, pose, height=float(self.heights[i])))
                last = m
        super().__init__(keys, name, stand_after)
        self.length = (n - 1) / self.rate + stand_after

    def _ix(self, t: float) -> tuple[int, int, float]:
        x = min(max(t * self.rate, 0.0), len(self.vals) - 1.0)
        i = int(np.floor(x))
        j = min(i + 1, len(self.vals) - 1)
        return i, j, x - i

    def pose(self, t: float) -> tuple[np.ndarray, np.ndarray]:
        i, j, a = self._ix(t)
        v = (1.0 - a) * self.vals[i] + a * self.vals[j]
        return v, self.masks[i if a < 0.5 else j].copy()

    def height(self, t: float) -> float | None:
        i, j, a = self._ix(t)
        return float((1.0 - a) * self.heights[i] + a * self.heights[j])

    def place(self, t: float) -> tuple[tuple | None, float | None]:
        if self.places is None:
            return None, None
        i, j, a = self._ix(t)
        x, y, face = (1.0 - a) * self.places[i] + a * self.places[j]     # (faces stored unwrapped)
        return (float(x), float(y)), float(face)

    def mirrored(self) -> "TrackSequence":
        perm, sign = mirror_pose_obs_perm()
        block = N_POSE + N_GROUPS
        pv, sv = perm[:N_POSE], sign[:N_POSE]
        pm = perm[N_POSE:block] - N_POSE
        places = None if self.places is None else self.places * np.array([1.0, -1.0, -1.0])
        out = TrackSequence(sv * self.vals[:, pv], self.masks[:, pm], self.heights, self.rate,
                            self.name + "_mirrored", 0.0, self.info, places)
        out.length = self.length
        return out

    def save(self, path: str):
        import json
        with open(path, "w") as fh:
            json.dump({"name": self.name, "rate": self.rate, "groups": list(GROUP_NAMES), "info": self.info,
                       "vals": np.round(self.vals, 4).tolist(), "masks": self.masks.astype(int).tolist(),
                       "heights": np.round(self.heights, 4).tolist(),
                       **({} if self.places is None else {"places": np.round(self.places, 4).tolist()})},
                      fh, separators=(",", ":"))

    @classmethod
    def load(cls, path: str) -> "TrackSequence":
        import json
        with open(path) as fh:
            d = json.load(fh)
        assert d["groups"] == list(GROUP_NAMES), "the clip's groups differ from GROUP_NAMES"
        return cls(d["vals"], d["masks"], d["heights"], d["rate"], d["name"], info=d.get("info"),
                   places=d.get("places"))


# ---------------------------------------------------------------------- random sequences
def random_sequence(rng, amp: float = 1.0, lift: float = 1.0, speed: float = 1.0,
                    duration: float = 10.0, low: float = 0.65) -> Sequence:
    """Random reachable poses for `duration` s: a keyframe every ~0.8-2 s (/ speed), each
    setting a random subset of groups to random values within `amp` of the action's range
    (feet: at most one lifted at a time, up to `lift` of the shiko height, outward only),
    the hips somewhere between `low` and standing half the time."""
    keys, t = [], 0.3
    slow = 1.0 / max(speed, 0.1)
    while t < duration:
        hold = rng.uniform(0.8, 2.0) * slow
        move = rng.uniform(0.2, 0.7) * hold
        t += hold
        pose = {}
        for side in ("l", "r"):
            if rng.uniform() < 0.7:
                pose[f"hand_{side}"] = list(rng.uniform(-amp, amp, 3))
        if rng.uniform() < 0.35:
            side = "l" if rng.uniform() < 0.5 else "r"
            pose[f"foot_{side}"] = [rng.uniform(-0.3, 0.3) * amp, rng.uniform(0.0, 0.6) * amp,
                                    rng.uniform(0.0, SHIKO_Z) * lift, *rng.uniform(-0.3, 0.3, 3) * amp]
        if rng.uniform() < 0.4:
            pose["head"] = list(rng.uniform(-0.5, 0.5, 5) * amp)
        if rng.uniform() < 0.3:
            pose["trunk"] = list(rng.uniform(-0.5, 0.5, 3) * amp)
        for side in ("l", "r"):
            if rng.uniform() < 0.3:
                pose[f"grip_{side}"] = [float(rng.choice([-1.0, 1.0]))]
        h = float(rng.uniform(low, 1.0)) if rng.uniform() < 0.5 else None
        keys.append(Key(t, move, pose, height=h))
    return Sequence(keys, "random", stand_after=0.0)


# ---------------------------------------------------------------------- authored clips
# Shiko's full foot height (A_TARGETS foot z, action units: +1 is TARGET_POS 0.65 m for a 1.80 m
# body, from the neutral sole): ~0.58 m at full lift
SHIKO_Z = 0.9
# ... and how far out it steps (A_TARGETS foot y, outward: 0.45 m at +1), at full lift; x sqrt(lift)
SHIKO_OUT = 0.6
# hands resting on the thighs, (forward, outward, up) action units
HANDS_ON_THIGHS = [0.15, 0.1, -0.45]
NEUTRAL_HAND = [0.0, 0.0, 0.0]


def _both_hands(v) -> dict:
    return {"hand_l": list(v), "hand_r": list(v)}


def _shiko(lift: float, speed: float, first: str = "l") -> list[Key]:
    s = 1.0 / max(speed, 0.1)
    keys, t = [], 0.0

    def at(dt, move, pose, **kw):
        nonlocal t
        t += dt * s
        keys.append(Key(t, move * s, pose, **kw))
    at(1.0, 0.8, _both_hands(HANDS_ON_THIGHS), height=0.85)           # settle, hands on thighs
    for side in (first, "r" if first == "l" else "l"):
        other = "r" if side == "l" else "l"
        out = SHIKO_OUT * float(np.sqrt(max(lift, 0.0)))                     # (a small lift steps out a little)
        up = {f"foot_{side}": [0.0, out, SHIKO_Z * lift, 0.3, 0.0, 0.0],
              f"hand_{other}": HANDS_ON_THIGHS, f"hand_{side}": [0.1, 0.3, -0.2]}
        at(1.4, 1.2, up)                                                  # raise the foot slowly
        at(0.6, 0.1, up)                                                  # hold it up
        down = {f"foot_{side}": [0.0, out, -0.05, 0.3, 0.0, 0.0], **_both_hands(HANDS_ON_THIGHS)}
        at(0.3 + 0.2 * (1.0 - lift), 0.25 + 0.2 * (1.0 - lift), down)    # stamp
        at(1.0, 0.8, {**_both_hands(HANDS_ON_THIGHS)}, height=0.75)       # sink into the wide stance
        at(1.0, 0.8, {**_both_hands(HANDS_ON_THIGHS)}, height=0.85)
    at(1.0, 0.8, _both_hands(NEUTRAL_HAND), height=1.0)
    return keys


def _salt(lift: float, speed: float, first: str = "r") -> list[Key]:
    s = 1.0 / max(speed, 0.1)
    hand, grip = f"hand_{first}", f"grip_{first}"
    keys, t = [], 0.0

    def at(dt, move, pose, **kw):
        nonlocal t
        t += dt * s
        keys.append(Key(t, move * s, pose, **kw))
    at(1.2, 1.0, {hand: [0.45, 0.1, -0.85], grip: [-1.0]}, height=0.7)      # crouch, reach to the bucket
    at(0.5, 0.2, {hand: [0.45, 0.1, -0.9], grip: [1.0]})                   # take the salt
    at(1.2, 1.0, {hand: [-0.1, 0.2, 0.2], grip: [1.0]}, height=1.0, face=np.pi / 2)  # stand, turn to the ring
    at(0.35, 0.3, {hand: [0.7, -0.1, 0.6], grip: [1.0]})                    # swing ...
    at(0.15, 0.12, {hand: [0.75, -0.2, 0.75], grip: [-1.0]})                # ... and let go
    at(1.0, 0.8, {hand: NEUTRAL_HAND, grip: [-1.0]})
    return keys


def _clap(lift: float, speed: float, first: str = "l") -> list[Key]:
    s = 1.0 / max(speed, 0.1)
    keys, t = [], 0.0

    def at(dt, move, pose, **kw):
        nonlocal t
        t += dt * s
        keys.append(Key(t, move * s, pose, **kw))
    apart, together = [0.45, -0.05, 0.1], [0.5, -0.35, 0.1]
    at(1.0, 0.8, _both_hands(apart), height=0.8)
    for _ in range(2):
        at(0.25, 0.15, _both_hands(together))
        at(0.45, 0.3, _both_hands(apart))
    at(1.0, 0.8, _both_hands(NEUTRAL_HAND), height=1.0)
    return keys


def _slap(lift: float, speed: float, first: str = "l") -> list[Key]:
    s = 1.0 / max(speed, 0.1)
    keys, t = [], 0.0

    def at(dt, move, pose, **kw):
        nonlocal t
        t += dt * s
        keys.append(Key(t, move * s, pose, **kw))
    out, belly = [0.25, 0.25, -0.1], [0.3, -0.25, -0.4]
    at(1.0, 0.8, _both_hands(out))
    for _ in range(2):
        at(0.25, 0.12, _both_hands(belly))
        at(0.5, 0.35, _both_hands(out))
    at(1.0, 0.8, _both_hands(NEUTRAL_HAND))
    return keys


def _bow(lift: float, speed: float, first: str = "l") -> list[Key]:
    s = 1.0 / max(speed, 0.1)
    keys, t = [], 0.0

    def at(dt, move, pose, **kw):
        nonlocal t
        t += dt * s
        keys.append(Key(t, move * s, pose, **kw))
    at(1.0, 0.8, {**_both_hands([0.0, -0.05, -0.2]), "head": [0.0, 0.0, 0.0, 0.0, 0.0]})
    at(1.2, 1.0, {**_both_hands([0.1, -0.05, -0.3]), "head": [0.35, 0.0, -0.4, 0.0, 0.6],
                  "trunk": [0.0, 0.6]})
    at(0.8, 0.1, {**_both_hands([0.1, -0.05, -0.3]), "head": [0.35, 0.0, -0.4, 0.0, 0.6],
                  "trunk": [0.0, 0.6]})
    at(1.2, 1.0, {**_both_hands(NEUTRAL_HAND), "head": [0.0] * 5, "trunk": [0.0, 0.0]})
    return keys


def _chiri(lift: float, speed: float, first: str = "l") -> list[Key]:
    s = 1.0 / max(speed, 0.1)
    keys, t = [], 0.0

    def at(dt, move, pose, **kw):
        nonlocal t
        t += dt * s
        keys.append(Key(t, move * s, pose, **kw))
    rub_a = {"hand_l": [0.45, -0.3, -0.1], "hand_r": [0.5, -0.33, -0.05]}
    rub_b = {"hand_l": [0.5, -0.33, -0.05], "hand_r": [0.45, -0.3, -0.1]}
    at(1.4, 1.2, rub_a, height=0.68)                                       # squat, hands together
    for _ in range(2):
        at(0.3, 0.25, rub_b)
        at(0.3, 0.25, rub_a)
    at(0.8, 0.6, _both_hands([0.2, 0.9, 0.1]))                              # open the arms wide
    at(0.8, 0.1, _both_hands([0.2, 0.9, 0.1]))
    at(1.4, 1.2, _both_hands(NEUTRAL_HAND), height=1.0)
    return keys


def _arms_behind(lift: float, speed: float, first: str = "l") -> list[Key]:
    s = 1.0 / max(speed, 0.1)
    return [Key(1.2 * s, 1.0 * s, _both_hands([-0.4, -0.2, -0.35])),
            Key(3.0 * s, 0.1 * s, _both_hands([-0.4, -0.2, -0.35])),
            Key(4.2 * s, 1.0 * s, _both_hands(NEUTRAL_HAND))]


# name -> (keys(lift, speed, first side), the episode type it trains under)
CLIPS = {
    "shiko": (_shiko, "shiko"),
    "salt": (_salt, "ritual"),
    "clap": (_clap, "ritual"),
    "slap": (_slap, "ritual"),
    "bow": (_bow, "ritual"),
    "chiri": (_chiri, "ritual"),
    "arms_behind": (_arms_behind, "ritual"),
}


def clip(name: str, lift: float = 1.0, speed: float = 1.0, first: str | None = None, rng=None) -> Sequence:
    """An authored clip at the given dials; `first`: the side it starts with (shiko's first
    foot, salt's throwing hand), drawn from `rng` when None."""
    fn, _ = CLIPS[name]
    if first is None:
        first = "l" if (rng is None or rng.uniform() < 0.5) else "r"
    return Sequence(fn(lift, speed, first), f"{name}_{first}")


def clips_of(ep_type: str) -> list[str]:
    return [n for n, (_, t) in CLIPS.items() if t == ep_type]


def mirror_pose_obs_perm() -> tuple[np.ndarray, np.ndarray]:
    """The pose block's mirror as (perm, sign) over POSE_OBS (sumo/mirror.py): each sample's
    pose through the action's own mirror (mirror.ACT, closed over POSE_DIMS), its mask with
    left and right groups swapped."""
    from .mirror import ACT
    perm, sign = [], []
    block = N_POSE + N_GROUPS
    for s in range(len(LOOKAHEAD)):
        off = s * block
        for k, a in enumerate(POSE_DIMS):
            src = int(ACT.perm[int(a)])
            perm.append(off + _COL[src])
            sign.append(float(ACT.sign[int(a)]))
        for g in GROUP_NAMES:
            perm.append(off + N_POSE + GROUP_NAMES.index(GROUP_MIRROR.get(g, g)))
            sign.append(1.0)
    return np.array(perm), np.array(sign)
