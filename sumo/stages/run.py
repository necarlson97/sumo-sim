"""sumo.stages.run: the run rung: Run (an asked speed, launch types, the lunge)."""
from __future__ import annotations

import mujoco
import numpy as np

from ..body import pelvis_height
from ..mathutil import clamp
from ..wrestler import A_GAIT, HEIGHT_MAX, HEIGHT_MIN
from .base import Stage, shikiri_for
from .standing import Pushes, ShikiriRise
from .locomotion import Locomotion


def _run_head(v: str) -> tuple:
    """A run_info "SUMO_RUN_HEAD" "WINDOW,ALLOW" -> (head_window s, head_allow); "" = off (0, 0: the per-step head cost)."""
    x = [float(t) for t in str(v or "").split(",") if t.strip()]
    return (x[0], x[1] if len(x) > 1 else 0.0) if x else (0.0, 0.0)


class Run(Pushes, Locomotion):
    """Run forward at an asked speed (docs/running.md), at standing height, on the flat floor.

    The asked speed (C_VEL, m/s; env.encode_vel compresses it past 1 m/s) rises from where the
    episode starts toward a target drawn from 0 to the top (`speed_top` x the body's 100%: the
    gait's top, Gait.top_speed, ~4.1 m/s on the 1.80 m body, about what the ring allows;
    Froude-scaled), at `accel` m/s^2 (`rise_rate`; dial "accel", the same for every body: a
    share of g, Froude scaling; was the dial "ramp", s from 0 to the top, until 2026-11-26), a share
    of them near the top (`edge_share`) so the edge isn't rare; every `change_every` s a new
    target, a stop in `stop_share` of them (eased off at `decel`). Under `still_below` m/s with a
    stop asked, the walk's still-standing tracking applies (no clock, no footsteps). Tracking,
    facing, footsteps and the gait clock's terms are the walk's (Locomotion.task_reward).
    Speed pay (added 2026-11-24): each step also pays `speed_weight` x the hips' speed along the
    command, capped at the asked speed, over the body's 100% speed, so every m/s is worth the
    same however fast it is asked (the walk's tracking pays 1 - |v - asked| / asked, each m/s
    worth 1 / asked: a quarter as much at 4 m/s asked as at 1, the wall at ~1.5 m/s); none while
    asked to stand still, none in lunge episodes (their launch pay is the same idea).

    Episode types: "ramp" (added 2026-11-24: from standing, or the shikiri crouch in
    `ramp_shikiri` of them, the asked speed rises evenly from 0 to the top at `accel` (0.5 m/s^2
    at difficulty 0, 3 at 1: 2.5 m/s in ~0.85 s, on to 4.25 at 1.5), then holds it `ramp_hold` s; a success also needs
    the hips' mean forward speed over the hold at `ramp_ok` x the top or more. No shoves. Its
    fall step logs the asked speed then, "ramp_fall_v" (m/s) and "ramp_fall_fr" (x the body's
    100%), so where in the speed range it breaks shows directly; "ramp_hold_fr" is the hold's
    hips speed over the top), "stand" (from standing), "walking" (the footstep generator walks the start,
    Locomotion.walking_start, then it is asked to run), "shikiri" (from the shikiri crouch,
    stages.shikiri_for: the hands may stay down by ShikiriRise's rule, the gait rises from the
    crouch's height). Shoves in `push_share` of episodes at `push_scale` (the "push" dial, from 0).
    Their test (2026-12-02; until then a stand / walking / shikiri episode only had to stay up, so
    their difficulties climbed to the 1.5 cap on survival, asked 3.3 m/s and never checked): one
    target segment of each episode (`top_seg`: the first or second; the second from the crouch,
    which first has to rise) asks the top band, 0.85-1 x the top, and runs on `top_hold` s past the
    asked speed reaching it; a success also needs the hips' mean forward speed over that hold at
    `top_ok` x the asked speed or more ("top_hold_fr" logs it, per step).

    "lunge" (docs/running.md "The lunge", reworked 2026-11-25): a race to a finish line, the
    tachiai's launch with no stop (slowing down is the tachiai rung's business). The flat floor's
    drawn ring (centre at the origin, `ring_radius`) is real for it: from the shikiri crouch (the
    hands by the same rule) with the hips `lunge_back` m behind the centre (fists at the
    shikiri-sen .. heels at the own bales), facing across it; the finish line is `lunge_margin`
    m inside the far bales (so no foot need touch outside), and touching the floor past the ring
    before it is out (ring_out_loses; off past the line). The asked speed is the top throughout.
    The pay is a minimum-time one: only this, none of the run's per-step pay (tracking, gait,
    guide, alive), which would make a slower lunge worth more. Until the hips cross the line
    each step pays `lunge_weight` x their forward speed over the body's 100% speed (whatever the
    speed dial), so every body earns alike; summed over a fixed distance that is about the same
    whatever the speed, so it guides, and the time comes from `lunge_bonus`, paid once the body
    has stayed up `lunge_tail` s past the line (the episode then ends, terminated): discounting
    makes a sooner finish worth more. The dive is the cheap way to the line, so a fall or out
    before the bonus pays all the launch pay back (close_shaping: each step's pay grown by 1 /
    gamma for every step since, so from the start a lunge that falls is worth exactly no launch
    pay). `lunge_time` s at most (no finish, no bonus). A success: finished, `lunge_dist` x k m
    covered by 0.5 s (quick off the mark: about when contact comes at a bout's spacing; dial
    "lunge", 0.375 x k at 1 = 3 m/s^2 held, the ramp's), and the hips at `lunge_cross_ok` x the
    asked top or more as they cross the line (still running there: no dive, no slow build; 2026-11-26).
    difficulty.episode_success counts its terminated finish via "lunge_finished". No shoves,
    and, as the shikiri type, none of shikiri_rise's leap or airborne costs: a launch bounds.
    Its tracking is logged as "lunge_track", not "track", so the gate's tracking is the run's;
    "lunge_cross_t" / "_v" (time and hips speed at the line), "lunge_avg_v" (start to line over
    that time), "lunge_peak", "lunge_run" and "lunge_left" show how it went.

    "running" (added 2026-11-24): a running start, mid-stride at speed from tick 0 (sumo/run_starts.py:
    a moment of a motion-captured run fitted to this body, reference state initialisation; the
    scripted gait alone can't run, so a lead-in can't bring it there). The start's speed is drawn
    from `running_low` x sqrt(k) m/s up to the dial's top (at least the low end), and held for
    `running_time` s; a success needs the mean hips speed over it at `running_ok` x that speed. No shoves.
    (`running_edge` of the starts are drawn from the top band, 0.85-1 x the top, and running_ok is
    0.85, since 2026-12-02: uniform from ~0.9 m/s and 0.7 let the type's difficulty climb on slow starts.) "run_start_v" logs the start's speed.

    The walk command asks the gait for the speed (past +1, its jog: docs/locomotion.md); its
    intent label (train.py --intent-label) is the command that asks for the asked speed. While
    the asked speed is past the walk's, `guide_weight` pays the feet for being where the gait
    puts them, fading out over `guide_ramp` rung steps (Locomotion.set_progress's guide_scale).
    No hand-hold (the sprint's, before 2026-11-24, lost helped: docs/running.md)."""
    name = "run"
    asks_velocity = True
    speed_readout = True             # env.speed_log: the viewer's m/s over the head (speed_readout.gd)
    max_time = 10.0
    direction = (1.0, 0.0)
    speed = (0.3, 0.6)               # m/s: only the walking start's lead-in walk (then the ramp takes over)
    mode = "forward"
    mode_mix: dict = {}
    walk_start = (0.0, 0.0)          # (the "walking" type sets walk_start_prob itself)
    walk_start_time = (0.8, 1.6)
    types = {"ramp": 0.3, "stand": 0.15, "walking": 0.1, "running": 0.2, "shikiri": 0.1, "lunge": 0.15}
    # Pinned 2026-12-07 at what the policy does (docs/running.md "Pinned at today's level"): after ~1.37B steps on
    # the rung the gate (2.5 m/s, 3 m/s^2, lunge 0.375 x k by 0.5 s, 0.9 x top at the line 0.35 m in, push 0.6) sat at
    # 0.02-0.12. The old values, for a return: speed_top 0.6, accel 3.0, lunge_dist 0.375, lunge_cross_ok 0.9,
    # lunge_margin 0.35 (and ladder.py's run rung: speed (0.2, 0.6), accel (0.5, 3.0), push (0, 0.6), lunge (0.1, 0.375))
    speed_top = 0.45                 # x the body's 100% (dial "speed"): 1.88 m/s on the median (0.4, 1.67, from
                                     # 2026-12-07 to 2026-12-16; 0.6, 2.5 m/s, until
                                     # 2026-12-07; 1.0, ~4.15, until 2026-11-26). The class values are the gate's: it sets only push and body
    accel = 1.8                      # m/s^2 the asked speed rises at (dial "accel"): every type's rise rate (1.6 from 2026-12-07 to 2026-12-16, 3.0 before)
    ramp_hold = 3.0                  # s the ramp type holds the top
    ramp_ok = 0.9                    # x the top: the ramp's hold's mean hips speed for a success (0.7 until 2026-11-26)
    running_ok = 0.85                # x the start's speed: a running start's mean hips speed for a success
                                     # (0.7 until 2026-12-02)
    running_edge = 0.5               # of running starts drawn from the top band (0.85-1 x the top)
    top_hold = (1.5, 2.5)            # s the top segment of a stand / walking / shikiri episode runs on
                                     # past the asked speed reaching it
    top_ok = 0.85                    # x the asked speed: that hold's mean hips speed for a success (under
                                     # the ramp's 0.9: these types are shoved)
    ramp_shikiri = 0.5               # of ramp episodes from the shikiri crouch
    running_low = 0.9                # m/s x sqrt(k): the slowest running start (the jog clip at ~0.4 of its
                                     # speed; the policy before any: 8/16 at 0.9 m/s, 5/16 at 1.2, 0-1/16 at 1.5-2)
    running_time = 5.0               # s, a running start's episode
    decel = 4.0                      # m/s^2 it falls at
    edge_share = 0.3                 # targets drawn from the top 15% of the range
    min_frac = 0.15                  # the lowest target, x the top
    change_every = (2.5, 4.0)        # s
    stop_share = 0.2
    still_below = 0.15               # m/s
    push_scale = 0.0
    push_share = 0.7
    guide_weight = 0.5
    guide_sigma_run = 0.12           # m of foot error at which the guide's pay falls to exp(-1/2)
    guide_ramp = (10e6, 30e6)
    lunge_time = 4.0                 # s, the lunge's episode
    lunge_back = (0.45, 1.9)         # m the hips start behind the ring's centre: fists at the
                                     # shikiri-sen .. heels at the own bales (ring_radius 2.275)
    # m inside the far bales: the finish line (the hips crossing it). 0.35 until 2026-12-07: the out-of-ring lunges
    # were within 0-0.5 m of the line, a running foot reaching past the bales with the hips drifting sideways
    # (docs/experiments.md "Why does the lunge stall?")
    lunge_margin = 0.6
    lunge_tail = 0.3                 # s it must stay up past the finish line before the bonus
    lunge_bonus = 30.0               # paid at the finish (discounting makes sooner worth more)
    lunge_weight = 1.0               # a step at the body's Froude speed
    speed_weight = 1.0               # a step at the body's 100% speed (the speed pay; 0 off)
    lunge_dist = 0.15                # m x k by 0.5 s for a success (dial "lunge": its top; 0.375 = 3 m/s^2 held, until 2026-12-07)
    lunge_cross_ok = 0.7             # x the asked top: the hips' speed at the finish line for a success (0.9 until 2026-12-07)
    gamma = 0.99                     # train.py's PPO gamma (the fall's payback)
    DIALS = {**Stage.DIALS, "speed": "speed_top", "lunge": "lunge_dist", "accel": "accel"}
    release_time = ShikiriRise.release_time
    max_hands_down = ShikiriRise.max_hands_down
    _shikiri = False
    _lunge = False
    _ramp = False
    _running = False
    _owed = 0.0
    _top_seg = -1                    # which target segment asks the top band (-1: none)
    _seg = 0
    _in_top = False
    track_power = 3.0                # (Locomotion.track_power; 2026-12-05, won its A/B)
    # The head cost on sustained jitter only (2026-12-06, won its A/B; 0, 0 is the per-step cost;
    # Stage.head_window / head_allow, as drills_simple): the per-step cost's floor standing is ~1.9 of its cap 4
    # (-0.19 a step), ~3.7 past 2.2 m/s, so it taxes time (a lunge's head cost ~ its launch pay) more than jitter
    head_window, head_allow = 1.5, 2.0


    def shape_action(self, env, a):
        self.steering = 0.0
        return a

    def episode_types(self) -> dict[str, float]:
        return dict(self.types)

    def froude_speed(self, env) -> float:
        """This body's 100% speed (the gait's top, Gait.top_speed), whatever the speed dial."""
        w = env.me
        return w.gait.top_speed(w.k)

    def top_speed(self, env) -> float:
        """This body's asked-speed top at the current dial: speed_top x its 100%."""
        return float(self.speed_top * self.froude_speed(env))

    def rise_rate(self, env) -> float:
        """m/s^2 the asked speed rises at: `accel` (dial "accel")."""
        return float(max(self.accel, 1e-3))

    def ramp_time(self, env) -> float:
        """s the ramp type takes from 0 to the top."""
        return self.top_speed(env) / self.rise_rate(env)

    def _new_target(self, env, rng, first: bool = False):
        top = self.top_speed(env)
        self._seg = 0 if first else self._seg + 1
        self._in_top = self._seg == self._top_seg
        if self._in_top:                  # the tested segment: the top band, held top_hold s once reached
            self.v_target = top * rng.uniform(0.85, 1.0)
            reach = max(0.0, self.v_target - self.v_now) / self.rise_rate(env)
            self.next_change = env.t + reach + rng.uniform(*self.top_hold)
            return
        if not first and rng.random() < self.stop_share:
            self.v_target = 0.0
        elif rng.random() < self.edge_share:
            self.v_target = top * rng.uniform(0.85, 1.0)
        else:
            self.v_target = top * rng.uniform(self.min_frac, 1.0)
        self.next_change = env.t + rng.uniform(*self.change_every)

    def reset(self, env, rng):
        kind = self.draw_type(rng) or "stand"
        self._lunge = kind == "lunge"
        self.ring_out_loses = self._lunge   # the flat floor's drawn ring: only the lunge has one
        self._ramp = kind == "ramp"
        self._running = kind == "running"
        self._shikiri = kind in ("shikiri", "lunge") or (self._ramp and rng.random() < self.ramp_shikiri)
        self.max_time = (self.lunge_time if self._lunge else
                         self.ramp_time(env) + self.ramp_hold if self._ramp else
                         self.running_time if self._running else type(self).max_time)
        self.hands_released = not self._shikiri
        self._hands_off_for = 0.0
        self.walk_start_prob = 1.0 if kind == "walking" else 0.0
        self.pushing = False
        self.reset_pushes(rng)
        Locomotion.reset(self, env, rng)
        self.ep_type = kind
        w, d = env.me, env.data
        if self._shikiri:
            xy = d.qpos[w.root_q:w.root_q + 2].copy()
            u = np.array([np.cos(self.face_yaw), np.sin(self.face_yaw)])
            if self._lunge:                # on a line through the ring's centre, facing across it
                xy = -rng.uniform(*self.lunge_back) * u
            q, pitch = shikiri_for(w)
            w.set_pose(d, q, xy=xy, yaw=self.face_yaw, pitch=pitch, noise=0.03, rng=rng)
            mujoco.mj_forward(env.model, d)
            h = float(d.xpos[w.b["pelvis"]][2]) / pelvis_height(w.k, w.mods)
            w.gait.h_cmd = float(clamp(h, HEIGHT_MIN, HEIGHT_MAX))
            self.start_kind = "shikiri"
            if self._lunge:                # Locomotion.reset's bookkeeping, from the moved start
                feet = self._feet_xy(env)
                self.lift_at = feet.copy()
                self.feet_mid = feet.mean(axis=0)
                self.feet_prev = feet.copy()
                self.pull_at = d.qpos[w.root_q:w.root_q + 2].copy()
                self.assist_z0 = float(d.qpos[w.root_q + 2])
                self.target["at"] = d.qpos[w.root_q:w.root_q + 2].copy()
        if self._running:
            self._running_start(env, rng)
        # the asked speed starts where the body is: 0, the lead-in walk's speed or the running start's
        self.v_now = (float(self.v_cmd[0]) if self.start_kind == "walking" else
                      self._v0 if self.start_kind == "running" else 0.0)
        self.rng = rng
        self._top_seg = (1 if kind == "shikiri" else int(rng.integers(0, 2))) if kind in ("stand", "walking", "shikiri") else -1
        self._in_top = False
        self._new_target(env, rng, first=True)
        self._set_speed(env)
        self.pushing = rng.random() < self.push_share
        self.reset_pushes(rng)
        self.guide_sum, self.guide_n = 0.0, 0
        self.auth_sum, self.auth_n, self.auth_steps = 0.0, 0, 0
        self._owed = 0.0
        self.hold_sum, self.hold_n = 0.0, 0
        if self._ramp:                    # one even rise to the top, then hold it
            self.pushing = False
            self.v_target = self.top_speed(env)
            self.next_change = float("inf")
        if self._running:                 # hold the start's speed
            self.pushing = False
            self.v_target = self.v_now
            self.next_change = float("inf")
            self._set_speed(env)
        if self._lunge:
            self.pushing = False
            c, s = np.cos(self.face_yaw), np.sin(self.face_yaw)
            self._u = np.array([c, s])
            self._x0 = float(d.subtree_com[w.b["pelvis"]][:2] @ self._u)
            self._finish_x = env.cfg.ring_radius - self.lunge_margin   # along u from the centre
            self.next_change = float("inf")
            self.v_target = self.v_now = self.top_speed(env)
            self._set_speed(env)
            self._d05, self._peak1, self._t1m = None, 0.0, None
            self._peak, self._cross_t, self._cross_v = 0.0, None, None
            self._launch_sum = 0.0

    def _running_start(self, env, rng):
        """Mid-run at a drawn speed (run_starts.apply), the controller, the gait's clock and
        state and the stage's own bookkeeping set to that moment."""
        from .. import run_starts
        w, d = env.me, env.data
        g = w.gait
        lo = self.running_low * float(np.sqrt(w.k))
        top = max(lo, self.top_speed(env))
        v0 = float(rng.uniform(max(lo, 0.85 * top), top) if rng.random() < self.running_edge else rng.uniform(lo, top))
        drawn = run_starts.apply(env, rng, v0, xy=d.qpos[w.root_q:w.root_q + 2].copy(), yaw=self.face_yaw)
        c = next(c for c in run_starts.clips() if c["name"] == drawn["clip"])
        # the gait as it would be running at v0: forward, the jog blended in by the stride speed
        p = g.p
        walk, top = p.v_fwd * w.k, p.v_jog * np.sqrt(w.k)
        jog = float(clamp((v0 - walk) / max(top - walk, 1e-6), 0.0, 1.0))
        pe = p.directional(1.0, "_fwd").jogging(jog)
        swing = pe.swing
        if p.swing_fly > 0.0:
            f = float(clamp((v0 / np.sqrt(w.k) - p.v_fly0) / max(p.v_fly1 - p.v_fly0, 1e-6), 0.0, 1.0))
            swing += f * (p.swing_fly - swing)
        cmd = g.command_for(np.array([v0, 0.0]), w.k)
        g.phase = run_starts.gait_phase(c, drawn["u"], drawn["mirror"], swing)
        g.cmd = np.array([cmd[0], cmd[1], 0.0])
        g.v_body_s, g.jog, g.swing_now = v0, jog, swing
        w.action[A_GAIT] = (cmd[0], cmd[1], 0.0)     # its last action: the walk command for v0
        self._v0 = v0
        self._drawn = drawn
        # the stage's per-episode bookkeeping, from this moment (as walking_start's)
        feet = self._feet_xy(env)
        self.lift_at = feet.copy()
        self.air = np.zeros(2)
        self.seen = np.zeros(2, bool)
        self.feet_mid = feet.mean(axis=0)
        self.feet_prev = feet.copy()
        self.feet_vel = v0 * np.array([np.cos(self.face_yaw), np.sin(self.face_yaw)])
        self.pull_at = d.qpos[w.root_q:w.root_q + 2].copy()
        self.assist_z0 = float(d.xpos[w.b["pelvis"]][2])
        self.start_kind = "running"
        self.target["at"] = d.qpos[w.root_q:w.root_q + 2].copy()
        self.target["kick"] = d.qvel[w.root_d:w.root_d + 2].copy()

    def _set_speed(self, env):
        self.v_cmd = np.array([self.v_now, 0.0])
        c, s = np.cos(self.face_yaw), np.sin(self.face_yaw)
        self.v_world = np.array([c * self.v_now, s * self.v_now])
        self.cmd_world["vel"] = self.v_cmd
        self.target["vel"] = self.v_world
        n = float(np.linalg.norm(self.v_world))
        if n > 1e-6:
            self.u_cmd = self.v_world / n
        self.still = self.v_target == 0.0 and self.v_now < self.still_below

    def set_progress(self, steps: int):
        super().set_progress(steps)
        self.walk_start_prob = 0.0       # (reset sets it per episode type)

    def pull(self, env, dt):
        """No towing in the run (towed ramps and lunges lost their A/Bs, 2026-12-05..06)."""

    def allowed_floor(self, env):
        if not self._shikiri:
            return None
        return ShikiriRise.allowed_floor(self, env)

    def perturb(self, env, dt):
        if not self._lunge:           # (the lunge asks the top throughout)
            if env.t >= self.next_change:
                self._new_target(env, self.rng)
            dv = self.v_target - self.v_now
            self.v_now += float(clamp(dv, -self.decel * dt, self.rise_rate(env) * dt))
        self._set_speed(env)
        if self.pushing and self.hands_released:
            Pushes.perturb(self, env, dt)
        Locomotion.perturb(self, env, dt)

    def task_reward(self, env):
        r, done, info = Locomotion.task_reward(self, env)
        w, d = env.me, env.data
        info["speed_cmd"], info["speed_top"] = self.v_now, self.top_speed(env)
        walk_top = w.gait.p.v_fwd * w.k
        if self.v_now > walk_top and self.guide_weight > 0.0:
            o, Rh, _ = w.heading(d)
            have = np.array([(d.site_xpos[w.site[f]] - o) @ Rh for f in ("foot_l", "foot_r")])
            want = w.t_center[2:4] + w.target_offset[2:4]
            err2 = np.sum((have - want) ** 2, axis=1)
            g = float(np.mean(np.exp(-err2 / (2 * self.guide_sigma_run ** 2))))
            self.guide_sum += g
            self.guide_n += 1
            info["gait_follow"] = g
            pay = self.guide_weight * self.guide_scale * g
            self.terms["guide"] = pay
            r += pay
        info["gait_follow_mean"] = self.guide_sum / max(1, self.guide_n)
        # authority: does the body follow the gait's jog? On steps with the jog more than half
        # in, the hips' forward speed over the velocity the gait asks for (its walk command); a
        # policy can ask for speed and still run in place on its own foot targets
        self.auth_steps += 1
        g = w.gait
        v_gait = float(g.velocity(g.cmd, w.k)[0])
        if g.jog > 0.5 and v_gait > 0.5:
            _, Rh, _ = w.heading(d)
            v_body = float((d.subtree_linvel[w.b["pelvis"]] @ Rh)[0])
            self.auth_sum += float(clamp(v_body / v_gait, -0.5, 1.5))
            self.auth_n += 1
        info["jog_share"] = self.auth_n / self.auth_steps
        if self.auth_n:
            info["authority"] = self.auth_sum / self.auth_n
        if self._shikiri:
            info["hands_released"] = float(self.hands_released)
        if self._running:
            info["run_start_v"] = self._v0
        if (self._ramp or self._running) and self.v_now >= self.v_target - 1e-6:     # the hold
            _, Rh, _ = w.heading(d)
            v_body = float((d.subtree_linvel[w.b["pelvis"]] @ Rh)[0])
            fr = v_body / max(self.v_target, 1e-6)
            self.hold_sum += fr
            self.hold_n += 1
            info["ramp_hold_fr"] = fr
        if self._in_top and self.v_now >= self.v_target - 1e-6:     # the top segment's hold
            _, Rh, _ = w.heading(d)
            v_body = float((d.subtree_linvel[w.b["pelvis"]] @ Rh)[0])
            fr = v_body / max(self.v_target, 1e-6)
            self.hold_sum += fr
            self.hold_n += 1
            info["top_hold_fr"] = fr
        if self._ramp or self._running or self._top_seg >= 0:
            ok = self.ramp_ok if self._ramp else self.running_ok if self._running else self.top_ok
            info["task_ok"] = bool(self.hold_n and self.hold_sum / self.hold_n >= ok)
        if self.speed_weight > 0.0 and not self._lunge and not self.still:
            along = float(d.subtree_linvel[w.b["pelvis"]][:2] @ self.u_cmd)
            pay = self.speed_weight * float(clamp(along, 0.0, self.v_now)) / self.froude_speed(env)
            pay *= float(info.get("face_hips", 1.0))       # as tracking: only with the hips facing
            self.terms["speed"] = pay
            info["speed_pay"] = pay
            r += pay
        if self._lunge:                # only the launch pay and the finish (the docstring): every
            self.terms = {}            # per-step pay above would make a slower lunge worth more
            r, finished = self._lunge_terms(env, info)
            done = done or finished
        return r, done, info

    def evaluate(self, env):
        r, done, info = super().evaluate(env)
        if self._ramp and info.get("fell"):       # where in the speed range it broke
            info["ramp_fall_v"] = self.v_now
            info["ramp_fall_fr"] = self.v_now / self.froude_speed(env)
        return r, done, info

    def _lunge_terms(self, env, info) -> tuple[float, bool]:
        """The lunge's pay this step (the docstring), its metrics and success, and whether it
        finished (stayed up `lunge_tail` s past the finish line: the episode ends)."""
        w, d = env.me, env.data
        v = float(d.subtree_linvel[w.b["pelvis"]][:2] @ self._u)
        x = float(d.subtree_com[w.b["pelvis"]][:2] @ self._u) - self._x0
        t = env.t
        if self._d05 is None and t >= 0.5 - 1e-6:
            self._d05 = x
        if t <= 1.0 + 1e-6:
            self._peak1 = max(self._peak1, v)
        if self._t1m is None and x >= 1.0:
            self._t1m = t
        self._peak = max(self._peak, v)
        if self._cross_t is None and x + self._x0 >= self._finish_x:
            self._cross_t, self._cross_v = t, v
            self.ring_out_loses = False    # past the line nothing counts but staying up
        pay = 0.0
        if self._cross_t is None:          # the launch: until the finish line
            pay = self.lunge_weight * float(clamp(v / self.froude_speed(env), -0.5, 1.5))
            self._launch_sum += pay
            self.terms["lunge"] = pay
        self._owed = self._owed / self.gamma + pay
        finished = self._cross_t is not None and t >= self._cross_t + self.lunge_tail - 1e-9
        if finished:                       # up through the tail: keep the launch pay, add the bonus
            self._owed = 0.0
            self.terms["finish"] = self.lunge_bonus
            pay += self.lunge_bonus
        info["lunge_track"] = info.pop("track", 0.0)
        k = w.k
        fr = self.froude_speed(env)
        d05 = x if self._d05 is None else self._d05
        info["lunge_d05"], info["lunge_d05_k"] = d05, d05 / k
        info["lunge_peak1"], info["lunge_peak1_fr"] = self._peak1, self._peak1 / fr
        info["lunge_peak"], info["lunge_peak_fr"] = self._peak, self._peak / fr
        info["lunge_run"] = self._finish_x - self._x0  # m from the start to the finish line
        info["lunge_left"] = self._finish_x - (x + self._x0)   # m short of it (< 0: past it)
        if self._cross_t is not None:
            info["lunge_cross_t"] = self._cross_t
            info["lunge_cross_v"], info["lunge_cross_fr"] = self._cross_v, self._cross_v / fr
            info["lunge_avg_v"] = (self._finish_x - self._x0) / max(self._cross_t, 1e-6)
        info["lunge_t1m"] = self.lunge_time if self._t1m is None else self._t1m
        info["lunge_pay"] = self._launch_sum
        info["lunge_finished"] = finished
        info["task_ok"] = bool(finished and self._d05 is not None and self._d05 >= self.lunge_dist * k
                               and self._cross_v is not None
                               and self._cross_v >= self.lunge_cross_ok * self.top_speed(env))
        return pay, finished

    def goal_spot(self, env):
        """The lunge's finish line's spot on its line (the replay's ground target)."""
        return self._finish_x * self._u if self._lunge else None

    def close_shaping(self, env) -> float:
        end = super().close_shaping(env)
        if self._lunge and self._owed:     # a fall or out before the finish: the launch pay back
            back = -self._owed             # (env.step books it as "shaping_end")
            self._owed = 0.0
            return end + back
        return end
