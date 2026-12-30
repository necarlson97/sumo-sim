"""Where A's hands are on B while pulling, and what each pulls: pull_place's trial ($SUMO_PULL_PLACE, Drills) and
scripts/pull_probe.py share it, so the trial's pay and its judge's telemetry are the same measure.

Placement classes, by the B part a hand holds or touches (a hold: its body; else its contact), and for B's trunk, head
and upper arms by where the hand is against B's chest capsule and B's facing (their heading's forward axis):

- belt: the mawashi
- wrist: a forearm or hand
- hook: trunk, head or upper arm, the hand behind B's chest axis (shoulder blade, back of the head, small of the back)
  or over the chest's top (on the shoulders), where pushing sends B forward or down
- front: trunk or head from in front (the chest and face grabs the policy makes now)
- arm: an upper arm from in front or the side
- legs: thigh, shin or foot
- none: the hand isn't on B

`hand_forces` is each hand's force on B (hold and contact), `pull_of` its pull: along B's facing plus `down` x its
downward part, so a pull that sends B forward past a sidestep or a turn pays as one into A does (the user's call,
2026-12-29: "get the dummy to fall forward, rather than being pushed backward"). `menu_spots` are the hand centres'
spots on each class worth reaching (belt sides, wrists, shoulder tops and blades, back of the head)."""
import mujoco
import numpy as np

CLASSES = ("belt", "wrist", "hook", "front", "arm", "legs")
AIMED = ("belt", "wrist", "hook")        # the placements the trial asks the pull to find (the user: "at least those 3")

_BASE = {"mawashi": "belt", "forearm": "wrist", "hand": "wrist", "chest": "trunk", "abdomen": "trunk",
         "head": "trunk", "upper_arm": "upper_arm", "thigh": "legs", "shin": "legs", "foot": "legs"}


def _maps(env):
    """(geom -> base class, body -> base class) for B, cached on the env (same model build)."""
    c = getattr(env, "_pull_place_maps", None)
    if c is not None:
        return c
    m, B = env.model, env.opp
    geom, body = {}, {}
    for g in B.geoms:
        g = int(g)
        nm = m.geom(g).name
        part = nm[nm.index("_") + 1:] if "_" in nm else nm       # b_upper_arm_l -> upper_arm_l
        if part.endswith(("_l", "_r")):
            part = part[:-2]
        k = _BASE.get(part, "trunk")
        geom[g] = k
        body.setdefault(int(m.geom_bodyid[g]), k)
    env._pull_place_maps = (geom, body)
    return env._pull_place_maps


def fwd(env) -> np.ndarray:
    """(3,) B's facing, horizontal."""
    f = env.opp.heading(env.data)[1][:2, 0]
    return np.array([f[0], f[1], 0.0])


def hand_forces(env) -> tuple[np.ndarray, list]:
    """((2, 3) world N: each of A's hands' force on B, its hold's pull plus its contacts' push; [2] the B geom (contact)
    or body (hold) it is on, as ("geom" | "body", id), or None)."""
    d, m, A, B = env.data, env.model, env.me, env.opp
    F = np.zeros((2, 3))
    on: list = [None, None]
    for h, g in enumerate(A.grips[:2]):
        if g.active and g.body in B.body_ids:
            F[h] -= np.asarray(g.force, float)
            on[h] = ("body", int(g.body))
    n = d.ncon
    if n:
        g1, g2 = d.contact.geom1[:n], d.contact.geom2[:n]
        hg = A.hand_geoms
        b1, b2 = np.isin(g1, B.geoms), np.isin(g2, B.geoms)
        f6 = np.zeros(6)
        for h in (0, 1):
            for ci in np.flatnonzero(((g1 == hg[h]) & b2) | ((g2 == hg[h]) & b1)):
                c = d.contact[int(ci)]
                mujoco.mj_contactForce(m, d, int(ci), f6)
                sign = 1.0 if int(c.geom1) == int(hg[h]) else -1.0     # (the force geom1 puts on geom2)
                F[h] += sign * (c.frame.reshape(3, 3).T @ f6[:3])
                if on[h] is None:
                    on[h] = ("geom", int(c.geom2) if sign > 0 else int(c.geom1))
    return F, on


def classify(env, h: int, on) -> str:
    """Hand h's placement class (CLASSES or "none") from `on` (hand_forces')."""
    if on is None:
        return "none"
    geom, body = _maps(env)
    k = geom.get(on[1]) if on[0] == "geom" else body.get(on[1])
    if k in ("belt", "wrist", "legs"):
        return k
    if k is None:
        return "none"
    d, m, B = env.data, env.model, env.opp
    p = d.site_xpos[env.me.site["hand_" + "lr"[h]]]
    cg = int(B.chest_geom)
    c, r = d.geom_xpos[cg], float(m.geom_size[cg][0])
    if (p - c) @ fwd(env) < 0.0 or p[2] > c[2] + r:
        return "hook"
    return "arm" if k == "upper_arm" else "front"


def pull_of(F: np.ndarray, f: np.ndarray, down: float = 1.0) -> np.ndarray:
    """(2,) N: each hand's pull on B: its force along B's facing `f` plus `down` x its downward part."""
    return F @ f - down * F[:, 2]


def menu_spots(env) -> np.ndarray:
    """(K, 3) world: hand centres just touching B on the AIMED placements: each side of the belt, each wrist (0.7 of
    the forearm toward the hand), on top of each shoulder a little behind its middle, each shoulder blade, the back of
    the head."""
    d, m, A, B = env.data, env.model, env.me, env.opp
    hr = float(m.geom_size[A.hand_geoms[0]][0])
    f = fwd(env)
    up = np.array([0.0, 0.0, 1.0])
    out = []
    g = int(B.mawashi_geom)                       # belt: the hip sides (its front is behind the belly)
    c, ax, r, half = d.geom_xpos[g], d.geom_xmat[g].reshape(3, 3)[:, 2], float(m.geom_size[g][0]), float(m.geom_size[g][1])
    out += [c + s * (0.85 * half + r) * ax for s in (1.0, -1.0)]
    for side in "lr":                             # wrists
        g = int(m.geom("b_forearm_" + side).id)
        c, ax, r, half = d.geom_xpos[g], d.geom_xmat[g].reshape(3, 3)[:, 2], float(m.geom_size[g][0]), float(m.geom_size[g][1])
        hb = d.geom_xpos[int(m.geom("b_hand_" + side).id)]
        e = c + half * ax if np.linalg.norm(c + half * ax - hb) < np.linalg.norm(c - half * ax - hb) else c - half * ax
        p = c + 0.7 * (e - c)
        away = p - d.xpos[B.b["pelvis"]]              # (the hand on the forearm's outside)
        away[2] = 0.0
        away /= max(float(np.linalg.norm(away)), 1e-6)
        out.append(p + (r + hr) * away)
    g = int(B.chest_geom)                         # hooks: shoulder tops, shoulder blades
    c, ax, r, half = d.geom_xpos[g], d.geom_xmat[g].reshape(3, 3)[:, 2], float(m.geom_size[g][0]), float(m.geom_size[g][1])
    out += [c + s * 0.8 * half * ax - 0.3 * r * f + (r + hr) * up for s in (1.0, -1.0)]
    out += [c + s * 0.5 * half * ax - (r + hr) * f for s in (1.0, -1.0)]
    g = int(m.geom("b_head").id)                  # the back of the head
    out.append(d.geom_xpos[g] - (float(m.geom_size[g][0]) + hr) * f)
    return np.array(out)


class Tally:
    """An episode's pull by placement: per class the impulse (N s) of each hand's positive pull and its peak (N)."""

    def __init__(self):
        self.imp = {k: 0.0 for k in CLASSES}
        self.peak = {k: 0.0 for k in CLASSES}

    def add(self, classes, pulls, dt: float):
        for k, p in zip(classes, pulls):
            if k in self.imp and p > 0.0:
                self.imp[k] += float(p) * dt
                self.peak[k] = max(self.peak[k], float(p))

    def out(self) -> dict:
        return {"imp": {k: round(v, 2) for k, v in self.imp.items()},
                "peak": {k: round(v, 1) for k, v in self.peak.items()}}
