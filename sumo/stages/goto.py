"""sumo.stages.goto: GotoFacing: walk to a spot and face a way."""
from __future__ import annotations

import collections

import numpy as np

from ..shaping import Potential
from .base import C_VEL, HeadCentre, Stage, _wrap, balance_reward


class GotoFacing(Stage):
    """Walk to a spot and face a given way, getting there and settled soon: a sidestep
    for a near spot, a turn and a walk for a far one, a turning step on the way in.

    Reward (2026-11-18, a minimum-time objective): the main pay is for being settled,
    the hips within ~`settle_sigma` of the spot and the chest facing the asked way, so
    every step not settled is pay missed and arriving sooner is worth more, however it
    gets there. Nothing pays for speed itself (a lurch gains nothing over a brisk walk).
    The spot's pay is beyond gamma 0.99's ~2 s reach from a far start, so a
    potential-based shaping term (Ng, Harada & Russell 1999: gamma Phi(s') - Phi(s),
    which leaves the best policy unchanged) says each step which way is better: Phi
    rises toward the spot and toward the facing. Its potential is bounded
    (exp(-d / `phi_scale`)), so with the small upright pay every step stays positive
    and ending an episode (fall, stall) always costs.

    An episode is a success (task_ok) if it stays up and is settled in the gate's
    sense (within `ok_dist`, chest within `ok_face`) by its deadline, `deadline_base` s
    + start distance / `deadline_speed` + start facing error past `ok_face` / `deadline_turn`,
    and for at least `hold_share` of the steps from
    then to the end (info "settled_by_deadline", "held").

    Hand-hold: a velocity hint. The velocity-command inputs (C_VEL, which the walking
    rungs followed and goto otherwise leaves 0) ask for a walk at the spot
    (`hh_speed`, slowing within `hh_slow` of it), x hand_hold_level, so the policy
    gets there with the walk it knows and, as the hint fades, has to read the goal
    inputs itself. (Driving the footstep generator from a scripted walk command
    instead, legs held neutral as in walking starts, fell over: the generator alone
    doesn't balance, the walking policies do.)"""
    name = "goto_facing"
    max_time = 20.0
    ok_dist = 0.3                    # m, as the gate's goal_dist
    hh_speed = 0.5                   # m/s (0.35 until 2026-11-18: slower than the success deadline's 0.5)
    hh_slow = 0.5                    # m
    # No progress, no episode: further than ok_dist from the spot and not `stall_gain`
    # m nearer than `stall_window` s ago (after `stall_grace` s) ends it as a failure
    # ("stalled"). The latest policy at 10M steps (2026-11-18) stepped in place: 1.5 m
    # of hip travel over 20 s for no net gain, which a stillness test would miss.
    # Every step pays more than 0 (alive), so the ending costs what the rest would have.
    stall_window = 3.0               # s (2 s with 1 s grace ended 3 in 4 of the 40%-hint episodes at 3 s)
    stall_gain = 0.1                 # m
    stall_grace = 2.0                # s
    # reward: settled (main), shaping, a small upright pay (see the docstring)
    settle_weight = 1.0
    settle_sigma = 0.15              # m: exp(-(d / this)^2)
    face_sigma2 = 0.2                # rad^2: exp(-err^2 / this), ~25 deg to half pay
    # potential: phi_dist x exp(-d / phi_scale) + phi_face x facing. Standing still it
    # costs (1 - gamma) x Phi a step, at most 0.35, under the upright pay (alive + bal +
    # head, 0.4 upright): standing anywhere stays above 0 (at 50 / 10 and alive 0.1, on
    # the spot facing the wrong way paid -0.2 a step, and ending an episode would pay)
    phi_dist = 30.0
    phi_scale = 1.0                  # m
    phi_face = 5.0
    gamma = 0.99                     # the shaping's discount: train.py's PPO gamma
    alive = 0.2
    bal_weight = 0.1
    head_weight = 0.1                # head over the feet side to side (HeadCentre)
    # success: settled (ok_dist, ok_face) by the deadline and held from then on
    ok_face = np.radians(25.0)
    deadline_base = 1.5              # s
    deadline_speed = 0.5             # m/s: a brisk walk
    # rad/s for the turn (2026-11-29; before, the deadline counted distance only, so a near spot
    # with a big turn, 0.44 m and 111 deg, had 2.4 s and an episode settled at 2.6 s and held 98%
    # failed: replays/saved_goto_facing_fail_20261129_104201.json)
    deadline_turn = np.radians(90.0)
    hold_share = 0.9
    # Capture shaping (2026-12-03, won its A/B): Recover's term, a
    # potential cap_phi x exp(-k+ / cap_scale) on the XCoM's distance past the feet (recover.xcom_k,
    # x leg length), so losing balance costs the step it happens and the footstep that catches it
    # pays it back. Measured on the gate's episodes (H 1): about half of all footsteps were catch
    # steps (XCoM already past the feet at the lift), the policy tipping toward the spot and
    # catching itself. Standing balanced, a potential costs (1 - gamma) x itself a step, so
    # `alive` rises by that much while it is on, keeping every upright step's pay as before.
    capture = True
    cap_phi = 10.0                   # recover's
    cap_scale = 0.1

    def hint_local(self, env):
        k = self.hand_hold_level()
        if k <= 0.0:
            return None
        g = env.heading_xy(0, [*self.goal, 0.0])[:2]
        dist = float(np.linalg.norm(g))
        if dist <= 0.05:
            return None
        return k * g / dist * self.hh_speed * min(1.0, dist / self.hh_slow)

    def command_obs(self, env, i):
        c = super().command_obs(env, i)
        if i == 0:
            v = self.hint_local(env)
            if v is not None:
                c[C_VEL] = v
        return c

    def reset(self, env, rng):
        env.me.set_pose(env.data, xy=rng.uniform(-0.5, 0.5, 2), yaw=rng.uniform(-np.pi, np.pi),
                        noise=0.04, rng=rng)
        r = rng.uniform(0, 1.6)
        a = rng.uniform(-np.pi, np.pi)
        self.goal = np.array([r * np.cos(a), r * np.sin(a)])
        self.cmd_world = {"goal": self.goal, "face_yaw": rng.uniform(-np.pi, np.pi)}
        self.target = {"at": self.goal, "face_yaw": self.cmd_world["face_yaw"]}
        self._prev_dist = None
        self._dist_sum, self._dist_n = 0.0, 0
        self._dist_hist = collections.deque()
        self.head = HeadCentre()
        self._stalled_now = False
        self._phi = Potential(self.gamma)
        self._cap = Potential(self.gamma) if self.capture else None
        self._d0, self._turn0 = None, 0.0
        self._settled_by = False
        self._after, self._held = 0, 0

    def stall_level(self, env):
        """_stalled as a clock: the time since the hips were last `stall_gain` m
        further from the spot than now (within the window kept), held back during the
        grace, over `stall_window`. Full when it ends the episode."""
        h = self._dist_hist
        if self._stalled_now:
            return 1.0
        if not h or h[-1] <= self.ok_dist:
            return 0.0
        dist = h[-1]
        k = len(h) - 2
        while k >= 0 and h[k] - dist < self.stall_gain:
            k -= 1
        clock = (len(h) - 2 - k) * env.dt
        clock = min(clock, self._dist_n * env.dt - self.stall_grace)
        return float(np.clip(clock / self.stall_window, 0.0, 1.0))

    def _stalled(self, env, dist: float) -> bool:
        """No `stall_gain` m nearer the spot over the last `stall_window` s while away from it."""
        n = int(round(self.stall_window / env.dt))
        h = self._dist_hist
        h.append(dist)
        if len(h) > n + 1:
            h.popleft()
        if dist <= self.ok_dist or len(h) <= n or self._dist_n * env.dt < self.stall_grace + self.stall_window:
            return False
        return h[0] - dist < self.stall_gain

    def _goal_terms(self, env):
        d = env.data
        w = env.me
        dist = np.linalg.norm(d.xpos[w.b["pelvis"]][:2] - self.goal)
        prog = 0.0 if self._prev_dist is None else (self._prev_dist - dist) / env.dt
        self._prev_dist = dist
        self._dist_sum += float(dist)
        self._dist_n += 1
        return dist, np.clip(prog, -1, 1)

    def _goal_info(self, info, dist):
        info["goal_dist"] = float(dist)
        info["goal_dist_mean"] = self._dist_sum / self._dist_n
        info["task_ok"] = info["goal_dist_mean"] <= self.ok_dist

    def task_reward(self, env):
        d = env.data
        w = env.me
        dist, prog = self._goal_terms(env)
        dist = float(dist)
        chest = d.xmat[w.b["chest"]].reshape(3, 3)[:, 0]
        err = abs(float(_wrap(np.arctan2(chest[1], chest[0]) - self.cmd_world["face_yaw"])))
        face = float(np.exp(-err ** 2 / self.face_sigma2))
        bal, info = balance_reward(env, height_frac=0.85)
        self._goal_info(info, dist)
        head, info["head_lat"] = self.head.step(env)
        settled = float(np.exp(-(dist / self.settle_sigma) ** 2)) * face
        phi = self.phi_dist * float(np.exp(-dist / self.phi_scale)) + self.phi_face * face
        shaping = self._phi.step(env, phi)
        self.terms["settled"] = self.settle_weight * settled
        self.terms["shaping"] = shaping
        self.terms["head_centre"] = self.head_weight * head
        r = (self.alive + self.bal_weight * bal + self.head_weight * head
             + self.settle_weight * settled + shaping)
        if self._cap is not None:
            from .. import recover as _recover
            k = float(_recover.xcom_k(env))
            cap = self._cap.step(env, self.cap_phi * float(np.exp(-max(0.0, k) / self.cap_scale)))
            self.terms["capture"] = cap
            info["xcom_out"] = max(0.0, k)
            r += cap + (1.0 - self.gamma) * self.cap_phi
        # success: settled by the deadline, and held from then on
        if self._d0 is None:
            self._d0 = dist
            self._turn0 = max(0.0, err - self.ok_face)
        t = self._dist_n * env.dt
        deadline = self.deadline_base + self._d0 / self.deadline_speed + self._turn0 / self.deadline_turn
        ok_now = dist <= self.ok_dist and err <= self.ok_face
        if t <= deadline and ok_now:
            self._settled_by = True
        if t >= deadline:
            self._after += 1
            self._held += ok_now
        held = self._held / max(1, self._after)
        if self._after:
            # only from the deadline on: the ladder averages an info value over the
            # steps that report it, and a 0 before the deadline would weigh it down
            info["settled_by_deadline"] = float(self._settled_by)
            info["held"] = held
        info["task_ok"] = bool(self._settled_by and held >= self.hold_share)
        stalled = self._stalled(env, float(dist))
        self._stalled_now = stalled
        if stalled:
            info["stalled"] = True
        return r, stalled, info
