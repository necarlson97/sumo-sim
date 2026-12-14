"""Hand strikes on the opponent: a log of every slap / thrust / punch, and the
punch kinjite.

A strike is an event on one hand: its contact force on the opponent spikes
above that hand's running average (HitConfig.baseline_tau) by more than
`strike_min`, and ends when the spike falls back under it. So a steady
two-handed push (oshi) isn't a stream of strikes, but each thrust of a
tsuppari is one.

Each finished strike is a dict (times are sim seconds):
    t0, t1      onset and end
    hand        "l" / "r"
    fist        the hand was a closed fist (grip command > fist_grip) at the peak
    grip        grip command at the peak, 0..1
    held        that hand was latched onto something at the peak
    speed       m/s, the hand's own speed toward the struck body at onset (or
                the step before, whichever is more: contact slows it at once)
    peak        N, highest force spike
    smack       N, its smacking force (HitConfig.smack: peak scaled by speed)
    arm_speed   m/s, the same but relative to my own chest (its frame origin's
                velocity taken off): what the arm and shoulders put into it, not
                the whole body running in
    arm_smack   N, the peak scaled by arm_speed (strike's pay and win use it)
    draw        m, how far the hand was drawn back for it: its distance from my own chest at
                onset less the nearest it came to my chest since that hand's last strike
                ended (since the episode began, for its first). A slap, a pull back and a
                slap again draws ~0.3 m; hands held out fluttering against them, ~0
    travel      m, how far the hand came for it: the furthest it had been, in my chest's frame,
                from where it is at onset, since that hand's last strike ended (since the
                episode began, for its first). A jab's pull back and a swing's wind-up out to
                the side both count (strike's win and pay use it since 2026-12-13); hands
                fluttering against them travel ~0
    part        the opponent's geom that took the peak (prefix stripped: "head", ...)
    region      "head" / "torso" / "limb"
    body        that geom's body index - 1 (as in replay frames)
    local       the contact point at the peak, in that body's frame
    at          the same point in world coordinates
    kinjite     this strike was a punch foul

A punch foul is a fist on the head with smacking force >= HitConfig.punch_foul
(the hand's own speed, so a face walking into a still fist isn't one). It is
flagged the moment it crosses the line (not when the event ends) and stays in
`foul`; the stage ends the bout.
"""
from __future__ import annotations

import mujoco
import numpy as np

REGIONS = ("head", "torso", "limb")


PATH_STEP = 0.01     # m: a hand's path (`travel`) keeps a point each time it has moved this far

class StrikeTracker:
    def __init__(self, env, i: int):
        self.env, self.i = env, i
        self.w = env.wrestlers[i]
        self.cfg = env.cfg.hits
        self.reset()

    def reset(self):
        self.baseline = np.zeros(2)
        self.open: list[dict | None] = [None, None]
        self.prev_vel = np.zeros((2, 3))
        self.prev_rel = np.zeros((2, 3))
        self.near = [None, None]            # per hand: nearest to my chest since its last strike (`draw`)
        self.path = [[], []]                # per hand: its places in my chest's frame since its last strike (`travel`)
        self.events: list[dict] = []        # finished strikes, in order
        self.foul: dict | None = None       # the strike that was a punch kinjite

    def _hand_vel(self, h: int) -> np.ndarray:
        res = np.zeros(6)
        mujoco.mj_objectVelocity(self.env.model, self.env.data, mujoco.mjtObj.mjOBJ_SITE,
                                 self.w.site[("hand_l", "hand_r")[h]], res, 0)
        return res[3:]

    def _chest_vel(self) -> np.ndarray:
        res = np.zeros(6)
        mujoco.mj_objectVelocity(self.env.model, self.env.data, mujoco.mjtObj.mjOBJ_BODY,
                                 self.w.b["chest"], res, 0)
        return res[3:]

    def step(self, force: np.ndarray, best: list, dt: float):
        """One physics step. `force[h]` = hand h's total contact force on the
        opponent; `best[h]` = (N, opponent geom, world point) of its strongest
        contact, or None."""
        env, c, d = self.env, self.cfg, self.env.data
        opp = env.wrestlers[1 - self.i]
        spike = force - self.baseline
        self.baseline += (force - self.baseline) * min(1.0, dt / c.baseline_tau)
        chest = self._chest_vel()
        cpos = d.xpos[self.w.b["chest"]]
        for h in range(2):
            vel = self._hand_vel(h)
            rel = vel - chest
            reach = float(np.linalg.norm(d.site_xpos[self.w.site[("hand_l", "hand_r")[h]]] - cpos))
            if self.near[h] is None or (self.open[h] is None and reach < self.near[h]):
                self.near[h] = reach
            here = d.xmat[self.w.b["chest"]].reshape(3, 3).T @ (d.site_xpos[self.w.site[("hand_l", "hand_r")[h]]] - cpos)
            if self.open[h] is None and (not self.path[h] or float(np.linalg.norm(here - self.path[h][-1])) > PATH_STEP):
                self.path[h].append(here)
            ev = self.open[h]
            if spike[h] > c.strike_min and best[h] is not None:
                _, geom, p = best[h]
                body = int(env.model.geom_bodyid[geom])
                if ev is None:
                    u = d.xpos[body] - d.site_xpos[self.w.site[("hand_l", "hand_r")[h]]]
                    u /= max(float(np.linalg.norm(u)), 1e-6)
                    speed = max(float(vel @ u), float(self.prev_vel[h] @ u))
                    arm = max(float(rel @ u), float(self.prev_rel[h] @ u))
                    ev = self.open[h] = {"t0": round(float(d.time), 4), "hand": "lr"[h],
                                         "speed": round(speed, 2), "arm_speed": round(arm, 2),
                                         "draw": round(max(0.0, reach - self.near[h]), 3),
                                         "travel": round(float(np.max(np.linalg.norm(np.array(self.path[h]) - here, axis=1)))
                                                         if self.path[h] else 0.0, 3),
                                         "peak": 0.0, "smack": 0.0, "arm_smack": 0.0, "kinjite": False}
                if spike[h] > ev["peak"]:
                    cmd = float(self.w.grip_cmd[h])
                    region = REGIONS[opp.geom_region.get(int(geom), 1)]
                    ev.update(peak=round(float(spike[h]), 1), smack=round(c.smack(float(spike[h]), ev["speed"]), 1),
                              arm_smack=round(c.smack(float(spike[h]), ev["arm_speed"]), 1), part=env.model.geom(geom).name[len(opp.p):],
                              region=region, body=body - 1, grip=round(cmd, 3),
                              fist=cmd > c.fist_grip, held=bool(self.w.grips[h].active),
                              local=d.xmat[body].reshape(3, 3).T @ (p - d.xpos[body]), at=p.copy())
                    if (self.foul is None and ev["fist"] and region == "head"
                            and ev["smack"] >= c.punch_foul):
                        ev["kinjite"] = True
                        self.foul = ev
            elif ev is not None:
                ev["t1"] = round(float(d.time), 4)
                self.events.append(ev)
                self.open[h] = None
                self.near[h] = reach
                self.path[h] = [here]
            self.prev_vel[h] = vel
            self.prev_rel[h] = rel

    def close_all(self):
        """End any strike still open (episode over), so it gets logged."""
        for h, ev in enumerate(self.open):
            if ev is not None:
                ev["t1"] = round(float(self.env.data.time), 4)
                self.events.append(ev)
                self.open[h] = None
