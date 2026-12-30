"""The grip menu (2026-12-30, the user's list): the holds a grip rung would cue, each as a path for A's hands (waypoints
round B to the hold) and a test of whether a hand is on it, judged by where the hand touches B (contact or hold),
not by the grip alone. scripts/reach_lab.py scripts them; a grip rung would pay and help with the same.

Grips (B's facing f, its parts' capsules: mawashi, abdomen, chest lateral; head a sphere):

  belt_any     both hands on the belt anywhere (aimed at its sides), gripping
  belt_lift    both hands on the belt behind the hips (round its sides first), gripping
  wrists_each  a hand on each wrist (the forearm's outside near the hand), gripping
  wrist_two    both hands on one wrist / forearm (the one reaching furthest toward A), gripping
  hug          both arms round the trunk at the belly, the hands behind it (round the sides first)
  hook_head    both hands behind the head / neck (up beside the head first)
  hook_chest   both hands on the shoulder blades (round the chest's sides first, under or over B's arms)
  hook_pelvis  both hands on the rearmost of the belt, gripping (round the sides first; belt_lift holds its back sides)

A wrapping grip's path ends coming in across B's back toward the middle (`_back`), so the hand hooks.

Every grip is two slots (a hand each); `slots(env, grip)` gives each slot's path, waypoints then the spot, in world
coordinates now (they follow B). `hand_ok(env, grip, h, on)` says whether hand h is on its grip's region now. Every grip closes its hands at its path's last point (for the wrapping ones the innermost, in across B's back: the
user, 2026-12-30, "the hooks should grip once they are at the periapsis"), on touching its region."""
import numpy as np

UP = np.array([0.0, 0.0, 1.0])
PRESS = 0.04     # m: a wrapping grip's last point this far inside B's surface, so the hand presses on rather than hovers

GRIPS = {
    "belt_any": dict(parts=("mawashi",), behind=None, grip="close"),
    "belt_lift": dict(parts=("mawashi",), behind=("mawashi", 0.3), grip="close"),
    "wrists_each": dict(parts=("forearm", "hand"), behind=None, grip="close"),
    "wrist_two": dict(parts=("forearm", "hand"), behind=None, grip="close", one_arm=True),
    "hug": dict(parts=("abdomen", "chest", "mawashi", "upper_arm"), behind=("abdomen", 0.3), grip="close"),
    "hook_head": dict(parts=("head", "chest"), behind=("head", 0.2), above="chest", grip="close"),
    "hook_chest": dict(parts=("chest", "upper_arm", "head"), behind=("chest", 0.2), grip="close"),
    "hook_pelvis": dict(parts=("mawashi",), behind=("mawashi", 0.6), grip="close"),
}
NAMES = tuple(GRIPS)


def fwd(env) -> np.ndarray:
    f = env.opp.heading(env.data)[1][:2, 0]
    return np.array([f[0], f[1], 0.0])


def _cap(env, part):
    """B's capsule `part` (world): centre, unit axis, radius, half length."""
    d, m = env.data, env.model
    g = int(m.geom("b_" + part).id)
    return (d.geom_xpos[g].copy(), d.geom_xmat[g].reshape(3, 3)[:, 2].copy(), float(m.geom_size[g][0]),
            float(m.geom_size[g][1]))


def _lat(ax: np.ndarray) -> np.ndarray:
    v = ax.copy()
    v[2] = 0.0
    return v / max(float(np.linalg.norm(v)), 1e-6)


def _forearm(env, side):
    """(centre, hand centre, radius) of B's forearm `side`."""
    d, m = env.data, env.model
    g = int(m.geom("b_forearm_" + side).id)
    return d.geom_xpos[g].copy(), d.geom_xpos[int(m.geom("b_hand_" + side).id)].copy(), float(m.geom_size[g][0])


def reach_arm(env) -> str:
    """B's forearm ("l" / "r") whose hand is nearest A's pelvis: wrist_two's."""
    p = env.data.xpos[env.me.b["pelvis"]]
    return min("lr", key=lambda s: float(np.linalg.norm(_forearm(env, s)[1][:2] - p[:2])))


def slots(env, grip: str, arm: str | None = None) -> list:
    """Two slots' paths for `grip`: [[waypoint, ..., spot] x 2] (each (3,) world, now); wrist_two on B's forearm `arm`
    (default: `reach_arm` now)."""
    d, m = env.data, env.model
    hr = float(m.geom_size[env.me.hand_geoms[0]][0])
    f = fwd(env)
    bp = d.xpos[env.opp.b["pelvis"]].copy()
    out = []
    if grip in ("belt_any", "belt_lift", "hook_pelvis"):
        c, ax, r, h = _cap(env, "mawashi")
        s_ = _lat(ax)
        for s in (1.0, -1.0):
            if grip == "belt_any":
                out.append([c + s * (0.85 * h + r) * ax])
                continue
            low = 0.0 * UP      # (lower, the hands hung under the belt's back edge touching nothing)
            out.append([_round(c, s * s_, h, r + hr + 0.05, f, 0.0),
                        _round(c, s * s_, h, r + hr, f, 20.0),
                        _round(c, s * s_, h, r + hr - PRESS, f, 40.0) + low,
                        _back(c, s * s_, (0.05 if grip == "hook_pelvis" else 0.3) * h, r + hr - PRESS, f) + low])
    elif grip == "wrists_each":
        for side in "lr":
            c, hb, r = _forearm(env, side)
            p = c + 0.7 * (hb - c)
            away = p - bp
            away[2] = 0.0
            away /= max(float(np.linalg.norm(away)), 1e-6)
            out.append([p + (r + hr) * away])
    elif grip == "wrist_two":
        c, hb, r = _forearm(env, arm or reach_arm(env))
        p1 = c + 0.75 * (hb - c)
        away = p1 - bp
        away[2] = 0.0
        away /= max(float(np.linalg.norm(away)), 1e-6)
        out.append([p1 + (r + hr) * UP])                       # (on top, near the wrist)
        out.append([c + 0.05 * (hb - c) + (r + hr) * away])     # (the outside, up the forearm)
    elif grip == "hug":
        c, ax, r, h = _cap(env, "abdomen")
        s_ = _lat(ax)
        for s in (1.0, -1.0):
            out.append([_round(c, s * s_, h, r + hr + 0.05, f, 0.0),
                        _round(c, s * s_, h, r + hr, f, 20.0),
                        _round(c, s * s_, h, r + hr - PRESS, f, 40.0),
                        _back(c, s * s_, 0.2 * h, r + hr - PRESS, f)])
    elif grip == "hook_head":
        c, ax, r, h = _cap(env, "chest")
        s_ = _lat(ax)
        g = int(m.geom("b_head").id)
        hc, rh = d.geom_xpos[g].copy(), float(m.geom_size[g][0])
        for s in (1.0, -1.0):
            out.append([c + s * 0.7 * h * s_ + (r + hr + 0.12) * f + 0.5 * r * UP,      # (up in front of the shoulder first)
                        _round(hc, s * s_, 0.0, rh + hr + 0.05, f, 0.0) + 0.03 * UP,
                        _round(hc, s * s_, 0.0, rh + hr, f, 25.0),
                        _round(hc, s * s_, 0.0, rh + hr - PRESS, f, 50.0) - 0.3 * rh * UP,
                        _back(hc, s * s_, 0.25 * rh, rh + hr - PRESS, f) - 0.5 * rh * UP])
    elif grip == "hook_chest":
        c, ax, r, h = _cap(env, "chest")
        s_ = _lat(ax)
        for s in (1.0, -1.0):          # (round the chest's side to the shoulder blade, under or over B's arm; over the
            out.append([c + s * 0.8 * h * s_ + (r + hr + 0.12) * f,               # shoulder's top was out of reach;
                        _round(c, s * s_, h, r + hr + 0.05, f, 0.0),          # up in front of the chest first)
                        _round(c, s * s_, h, r + hr, f, 20.0),
                        _round(c, s * s_, 0.8 * h, r + hr - PRESS, f, 45.0),
                        _back(c, s * s_, 0.35 * h, r + hr - PRESS, f)])
    else:
        raise ValueError(grip)
    return [[np.asarray(p, float) for p in path] for path in out]


def _round(c, side, h, rr, f, deg):
    """A point `rr` from a lateral capsule's end cap (centre c, `side` the unit lateral toward that end, half length
    h), `deg` degrees round from straight out at the side toward B's back (-f)."""
    a = np.radians(deg)
    return c + h * side + rr * (np.cos(a) * side - np.sin(a) * f)


def _back(c, side, along, rr, f):
    """A point on B's back: `along` m from the centre c toward `side`, `rr` behind it (against -f). A wrapping grip's
    last point (the user, 2026-12-30): once round the corner the hand comes in across the back toward the middle, so
    the pull drags B in rather than the hand sliding back out past B's side the way it went round."""
    return c + along * side - rr * f


def _part(env, on) -> str | None:
    """The B part name (mawashi, chest, forearm, ...) a hand is on (hand_forces' `on`)."""
    if on is None:
        return None
    m = env.model
    g = on[1] if on[0] == "geom" else None
    if g is None:              # (a hold: its body's first geom)
        b = on[1]
        gs = [int(x) for x in env.opp.geoms if int(m.geom_bodyid[int(x)]) == b]
        if not gs:
            return None
        g = gs[0]
    nm = m.geom(int(g)).name
    part = nm[nm.index("_") + 1:] if "_" in nm else nm
    return part[:-2] if part.endswith(("_l", "_r")) else part


def hand_ok(env, grip: str, h: int, on, arm: str | None = None) -> bool:
    """Hand h of A on `grip`'s region now (`on`: pull_place.hand_forces'): touching or holding one of its parts, and
    behind the named part's centre (along B's facing, by `margin` x its radius) where the grip asks it, and above the
    chest's centre for hook_head. wrist_two: on the arm `arm` (reach_arm's at the start)."""
    spec = GRIPS[grip]
    part = _part(env, on)
    if part not in spec["parts"]:
        return False
    d, m = env.data, env.model
    p = d.site_xpos[env.me.site["hand_" + "lr"[h]]]
    if spec.get("one_arm") and arm is not None:
        nm = m.geom(int(on[1])).name if on[0] == "geom" else ""
        if on[0] == "geom" and not nm.endswith("_" + arm):
            return False
        if on[0] == "body":
            gs = [int(x) for x in env.opp.geoms if int(m.geom_bodyid[int(x)]) == on[1]]
            if gs and not m.geom(gs[0]).name.endswith("_" + arm):
                return False
    if spec["behind"] is not None:
        name, k = spec["behind"]
        gi = int(m.geom("b_" + name).id)
        c, r = d.geom_xpos[gi], float(m.geom_size[gi][0])
        if (p - c) @ fwd(env) > -k * r:
            return False
    if spec.get("above"):
        gi = int(m.geom("b_" + spec["above"]).id)
        if p[2] < d.geom_xpos[gi][2]:
            return False
    return True
