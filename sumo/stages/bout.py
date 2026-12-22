"""sumo.stages.bout: stages with wrestler B: find_policy (B's frozen policy), OpponentStage, ShikiriStart, GotoOpponent."""
from __future__ import annotations

import glob
import os

import numpy as np

from ..body import SceneSpec
from ..env import CMD_DIM, HEIGHT_OBS
from ..mathutil import clamp, clip, norm
from ..shaping import Potential
from .base import C_CLOCK, C_FACE, C_GOAL, C_VEL, HeadCentre, Stage, _yaw_of, balance_reward, blend_pose, shikiri_for
from .standing import ShikiriRise


# ---------------------------------------------------------------------- opponents
_FOUND: dict = {}


def find_policy(stage: str) -> str | None:
    """best.zip of `stage`'s run for the wrestler being trained (env SUMO_WRESTLER,
    set by train.py / ladder.py: runs/<wrestler>_<stage>), else of runs/<stage>;
    None if neither exists (B then stands with a zero action). With $SUMO_POLICY_DIR set (the tests'
    pinned policies, tests/golden.py), `<dir>/<stage>.zip` or None, nothing else. B's frozen dummies (2026-12-15: a
    reopened rung's best.zip moves under the drills that play it, e.g. the run rung's under the pull drills' runner)
    come first: `<DUMMY_DIR>/<stage>.zip` where there is one ($SUMO_DUMMY_DIR another folder; the new body's dummies,
    runs/dummies/new_body, by default)."""
    from .. import run_dirs
    pinned = os.environ.get("SUMO_POLICY_DIR")
    if pinned:
        p = os.path.join(pinned, f"{stage}.zip")
        return p if os.path.exists(p) else None
    dummies = os.environ.get("SUMO_DUMMY_DIR") or os.path.join(run_dirs.RUNS, "dummies", "new_body")
    if os.path.exists(os.path.join(dummies, f"{stage}.zip")):
        return os.path.join(dummies, f"{stage}.zip")
    w = os.environ.get("SUMO_WRESTLER")
    key = (w, stage)
    if key not in _FOUND:
        _FOUND[key] = None
        for run in ([f"{w}_{stage}"] if w else []) + [stage]:
            p = os.path.join(run_dirs.path(run), "best.zip")
            if os.path.exists(p):
                _FOUND[key] = p
                break
        if _FOUND[key] is None and not w:
            # a tool that didn't say whose climb it is (watch.py, showcase.py, ...):
            # the newest wrestler's run of that stage, rather than a zero action
            # (B collapses at once without a policy)
            runs = glob.glob(os.path.join(run_dirs.RUNS, f"*_{stage}", "best.zip")) + \
                glob.glob(os.path.join(run_dirs.LIVE, f"*_{stage}", "best.zip"))
            if runs:
                _FOUND[key] = max(runs, key=os.path.getmtime)
                print(f"find_policy: no wrestler set (SUMO_WRESTLER); B uses {_FOUND[key]}", flush=True)
        if _FOUND[key] is None:
            print(f"find_policy: no best.zip for {stage!r} (wrestler {w}); B gets a zero action", flush=True)
    return _FOUND[key]


class OpponentStage(Stage):
    """Bout against wrestler B. B is driven by a frozen policy (or holds still).

    Hand-hold (static_opponent): the pair starts shifted along the line between them,
    B's back to the bales, B's hips `hh_edge` m inside the ring's edge at full
    hand-hold (a start-state curriculum: out first from close, then from further)."""
    name = "static_opponent"
    scene = SceneSpec(2, dohyo=True)
    max_time = 30.0
    ring_out_loses = True
    win_bonus = 10.0
    opponent_fights = False
    hh_edge = 0.5                    # m
    # the rung whose best policy drives B when none is given (--opponent): so a
    # rehearsal worker, which gets no --opponent, still has one (find_policy)
    opponent_stage: str | None = None

    def __init__(self, opponent_path: str | None = None, opponent_pool: str | None = None,
                 pool_refresh: int = 20, cost_weights: dict[str, float] | None = None, **kw):
        super().__init__(**kw)
        self.opponent_path = opponent_path
        self.opponent_pool = opponent_pool
        self.pool_refresh = pool_refresh
        self._policy = None
        self._episodes = 0
        # behaviour costs (sumo/costs.py): metered for both wrestlers on every bout step;
        # the priced ones (train.py --cost-weights) are left out of the reward and handed over in
        # each step's info["cost_signal"] (in costs.priced order) for the cost critic
        # (symmetric_ppo.py set_costs), which weighs them into the advantage (paying them in the
        # reward, the "reward" cost mode, was unused from 2026-11-26 and removed 2026-12-11).
        # A priced "head" replaces the posture cost's own head term, so it isn't paid twice
        from ..costs import CostMeter, priced
        self.cost_weights = dict(cost_weights or {})
        self.cost_names = priced(self.cost_weights)
        self.cost_meter = CostMeter(2)
        if "head" in self.cost_weights:
            self.head_scale = 0.0

    def _pay_costs(self, env, r: float, info: dict, done: bool) -> float:
        """Meter this step's costs, handing the priced ones to the cost critic (info "cost_signal").
        At the episode's end info gets A's rate per second of each ("cost_<name>")."""
        if env.t <= env.dt + 1e-9:
            self.cost_meter.reset()
        now = self.cost_meter.step(env)
        if self.cost_names:
            info["cost_signal"] = np.array([now[k][0] for k in self.cost_names], dtype=np.float32)
        if done or env.t >= self.max_time - 1e-6:
            info.update({f"cost_{k}": v for k, v in self.cost_meter.rates(0).items()})
        return r

    def _maybe_load_opponent(self, rng):
        from ..opponent import FrozenPolicy
        path = self.opponent_path or (find_policy(self.opponent_stage) if self.opponent_stage else None)
        if self.opponent_pool:
            if self._policy is not None and self._episodes % self.pool_refresh:
                return
            pool = sorted(glob.glob(os.path.join(self.opponent_pool, "*.zip")))
            if pool:
                # bias toward recent snapshots, keep some old ones for robustness
                idx = len(pool) - 1 - min(int(rng.exponential(len(pool) / 3)), len(pool) - 1)
                path = pool[idx]
        if path and (self._policy is None or self._policy.path != path):
            self._policy = FrozenPolicy(path)

    def reset(self, env, rng):
        self._maybe_load_opponent(rng)
        self._episodes += 1
        sep = rng.uniform(0.8, 1.0)
        a = rng.uniform(-np.pi, np.pi)
        u = np.array([np.cos(a), np.sin(a)])
        off = sep * u
        shift = self.hand_hold_level() * max(0.0, env.cfg.ring_radius - self.hh_edge - sep) * u
        for w, xy, yaw in ((env.me, shift - off, a), (env.opp, shift + off, a + np.pi)):
            pose, pitch = shikiri_for(w) if self.opponent_fights else (None, 0.0)
            w.set_pose(env.data, pose, xy=xy, yaw=yaw, pitch=pitch, noise=0.04, rng=rng)
        self.cmd_world = {}
        self._prev_edge = None

    def allowed_floor(self, env):
        return env.me.arm_geoms if (self.opponent_fights and env.t < 1.5) else None

    def opponent_command(self, env, i):
        return np.zeros(CMD_DIM)

    def opponent_action(self, env):
        if self._policy is None:
            return np.zeros(env.action_space.shape)
        return self.drive_b(env, self._policy)

    def evaluate(self, env):
        self.terms = {}
        allowed_b = env.opp.arm_geoms if (self.opponent_fights and env.t < 1.5) else None
        foul = [env.fouled(0), env.fouled(1)]      # punch kinjite (sumo/strikes.py) loses too
        me_lost = env.fell(0, self.allowed_floor(env)) or env.events["out_of_ring"][0] or foul[0]
        opp_lost = env.fell(1, allowed_b) or env.events["out_of_ring"][1] or foul[1]
        if me_lost or opp_lost:
            r = (self.win_bonus if opp_lost else 0.0) - (self.win_bonus if me_lost else 0.0)
            self.terms = {"outcome": r}
            info = {"win": opp_lost and not me_lost, "loss": me_lost and not opp_lost, "kinjite": foul}
            return self._pay_costs(env, r, info, True), True, info
        d = env.data
        me, op = env.me, env.opp
        # push the opponent toward the edge, stay central yourself
        R = env.cfg.ring_radius
        opp_edge = R - np.hypot(*d.xpos[op.b["pelvis"]][:2])
        my_edge = R - np.hypot(*d.xpos[me.b["pelvis"]][:2])
        prog = 0.0 if self._prev_edge is None else (self._prev_edge - opp_edge) / env.dt
        self._prev_edge = opp_edge
        # face the opponent's face
        to = d.site_xpos[op.site["head"]] - d.site_xpos[me.site["head"]]
        to /= max(norm(to), 1e-6)
        look = d.xmat[me.b["head"]].reshape(3, 3)[:, 0]
        facing = float(look @ to)
        op_up = d.xmat[op.b["chest"]].reshape(3, 3)[2, 2]
        # (no pay for own balance on the fighting rungs, since 2026-11-19: many
        # techniques give it up, and falling second still wins; the outcome prices it)
        _, info = balance_reward(env, height_frac=0.7)
        r = (0.3 * clip(prog, -1, 1) + 0.1 * np.tanh(my_edge) - 0.1 * (1 - facing)
             + 0.1 * (1 - op_up))
        self._task_term(r)
        return self._pay_costs(env, r + self.posture_terms(env), info, False), False, info


class StaticOpponent(OpponentStage):
    name = "static_opponent"
    opponent_stage = "stand_perturbed"     # (when rehearsed: no --opponent there)


def _toward(env, i: int, p_world) -> np.ndarray:
    """Unit xy vector (world) from wrestler i's pelvis to a world point."""
    v = np.asarray(p_world, float)[:2] - env.data.xpos[env.wrestlers[i].b["pelvis"]][:2]
    return v / max(float(norm(v)), 1e-6)


def _face_and_gaze(env, i: int = 0) -> tuple[float, float]:
    """How squarely wrestler i's chest faces the other's pelvis, and how well their
    head looks at the other's head: each 1 on target, falling off."""
    d = env.data
    me, them = env.wrestlers[i], env.wrestlers[1 - i]
    u = _toward(env, i, d.xpos[them.b["pelvis"]])
    chest = d.xmat[me.b["chest"]].reshape(3, 3)[:2, 0]
    ang = np.arctan2(chest[0] * u[1] - chest[1] * u[0], chest @ u)
    face = float(np.exp(-ang ** 2 / 0.2))
    to = d.site_xpos[them.site["head"]] - d.site_xpos[me.site["head"]]
    to /= max(float(norm(to)), 1e-6)
    look = d.xmat[me.b["head"]].reshape(3, 3)[:, 0]
    gaze = float(np.exp(-(1.0 - float(look @ to)) / 0.05))
    return face, gaze


def _gaze_prior(env, a, i: int = 0):
    """The gaze actions that look wrestler i at the other's head (NaN elsewhere)."""
    from ..wrestler import A_GAZE, GAZE_RANGE
    prior = np.full_like(a, np.nan)
    w, d = env.wrestlers[i], env.data
    _, Rh, _ = w.heading(d)
    to = (d.site_xpos[env.wrestlers[1 - i].site["head"]] - d.site_xpos[w.site["head"]]) @ Rh
    look = np.array([np.arctan2(to[1], to[0]), np.arctan2(to[2], np.hypot(to[0], to[1]))])
    prior[A_GAZE] = clip(look / GAZE_RANGE, -1.0, 1.0)
    return prior


class ShikiriStart:
    """A share of episodes (`shikiri_share`) where A starts in its shikiri crouch
    (stages.shikiri_for: fists just off the clay), `full_shikiri_prob` of them in the
    full pose and the rest `shikiri_alpha` of the way from standing. B always starts
    standing (its policy never learned the fists-down start). As in shikiri_rise, the
    arms may touch the clay until the fists have stayed up for `release_time` s, or
    for `max_hands_down` s at most; after that a hand down is a fall."""
    shikiri_share = 0.0
    full_shikiri_prob = 0.5
    shikiri_alpha = (0.5, 1.0)
    release_time = ShikiriRise.release_time
    max_hands_down = 1.5
    _shikiri = False

    def _draw_shikiri(self, rng) -> bool:
        return bool(rng.random() < float(self.shikiri_share))

    def _paces(self):
        return self._shikiri         # (Stage.rise_pace: the rise from a shikiri start)

    def _start_pose(self, env, rng, xy, yaw, shikiri: bool):
        """Pose A at `xy`, `yaw`: in shikiri (see _draw_shikiri), else standing."""
        w, d = env.me, env.data
        self._shikiri = bool(shikiri)
        self._pace_z = None
        self.hands_released = not self._shikiri
        self._hands_off_for = 0.0
        if not self._shikiri:
            w.set_pose(d, xy=xy, yaw=yaw, noise=0.04, rng=rng)
            return
        alpha = 1.0 if rng.random() < self.full_shikiri_prob else rng.uniform(*self.shikiri_alpha)
        q, pitch = shikiri_for(w)
        w.set_pose(d, blend_pose(w, q, alpha), xy=xy, yaw=yaw, pitch=alpha * pitch, noise=0.03, rng=rng)

    def allowed_floor(self, env):
        if not self._shikiri:
            return None
        return ShikiriRise.allowed_floor(self, env)

    def _shikiri_info(self, info: dict):
        info["shikiri_start"] = float(self._shikiri)
        if self._shikiri:
            info["hands_released"] = float(self.hands_released)


class GotoOpponent(ShikiriStart, OpponentStage):
    """Go and get wrestler B: close in and reach them (any contact: chest, hands, a
    step into them); pressing and driving them back pay a little, down or out is a win. B is the harder_perturbed
    policy (blind to A: it braces and steps to save itself, as it learned against
    shoves), standing at a crouch it is told or, in "moving" episodes, walking about
    at up to `move_speed` x the `move` dial m/s, so the target sidesteps and backs
    off. There is no goal input outside the hand-hold: where to go comes from the
    opponent block alone, as in a bout, so what this rung learns carries over. No
    hip-height or gaze command either. (Until 2026-11-18: stand `stand_off` 0.85 m
    off them, with contact force a small cost; this rung is now the clash that
    drills and bouts start from, and the lean on another body they need.)

    Reward per step, all of it >= 0 so falling (fall_penalty) always costs:
    - upright: alive + bal (upright and tall only, balance_reward moving=True: a lean
      puts the centre of mass ahead of the feet) + the centred head (HeadCentre);
    - facing: chest square to them, eyes on their head;
    - contact (`contact_weight`): touching them at all (pair force > `touch_force`)
      x facing; press (`press_weight`): tanh(push / `press_scale` x A's weight) x
      facing, push = A's head/torso/arms/hands on B's head/torso/belt/arms (the
      env's opponent push); drive (`drive_weight`): B's speed away from A along
      the line between them, while touching, up to `drive_speed`;
    - approach: potential-based shaping gamma Phi' - Phi (as goto_facing), Phi =
      `phi_dist` exp(-gap / `phi_scale`), gap = pelvis distance past `touch_dist`;
      an ending (fall, win) pays it back to 0 (sumo/shaping.py; until 2026-11-21 it
      didn't, so ending the episode once close saved ~0.3 a step of standing there).
    B down or out of the ring while A is up is a win: the episode ends with
    `win_bonus` plus the full per-step pay for the rest of it, discounted (what
    staying pressed would have earned), so toppling them is never worse than
    leaning on them. Nothing pays speed or impact itself (no lunging).

    Success (task_ok): A stays up, and either wins or reaches them (touching:
    pair force > `touch_force`) by the deadline (`deadline_base` + starting gap /
    `deadline_speed`). How it meets them (chest, hands, a step onto them) and what
    it does after are not judged: this rung is getting to them; the later ones
    are what to do there. ("pressed", the share of steps after the deadline
    leaning on them with push >= `ok_push` x weight, is still reported.) Until
    2026-11-18 evening success also asked for that leaning in 80% of the steps
    after the deadline with the chest square, and the gate judged "pressed".

    A quarter of the episodes start in shikiri (ShikiriStart), facing them: rise,
    then close in.

    Hand-hold: a closer start, the gaze actions blended toward their head, and in a share of episodes equal to the hand-hold level a spot
    `stand_off` m from their pelvis (inside their body: walking to it walks into
    them) in goto_facing's goal input (C_GOAL, following them) with its facing
    command turned to them: the walk to a point it already has, so it closes in
    from the first step. The other episodes get no goal and must find them from the
    opponent block (whose weights start silent: train.py silence_unseen_opponent),
    and as the dial falls those become all of them. Whole episodes with or without,
    never a faded goal, so the policy only sees inputs it knows.

    In replays that spot is the ground target in every episode (goal_spot) and the
    control icon over the head marks the goal episodes (shape_action)."""
    name = "goto_opponent"
    scene = SceneSpec(2, dohyo=True)
    max_time = 15.0
    ring_out_loses = False
    opponent_stage = "harder_perturbed"
    DIALS = {**Stage.DIALS, "move": "move"}
    move = 1.0
    move_speed = 0.3                 # m/s at move = 1
    stand_off = 0.3                  # m, pelvis to pelvis: the hand-hold goal, inside them
    touch_dist = 0.6                 # m, pelvis to pelvis where median bodies meet (probe 2026-11-18: 0.6-0.77)
    touch_force = 20.0               # N, any part on any part: touching (kimarite.NO_CONTACT)
    alive = 0.2
    bal_weight = 0.1
    head_weight = 0.1                # head over the feet side to side (HeadCentre)
    face_weight = 0.15
    gaze_weight = 0.15
    contact_weight = 0.3
    press_weight = 0.3               # (1.0 while success asked for leaning)
    press_scale = 0.15               # x A's weight: press pays tanh(1) there
    drive_weight = 0.3
    drive_speed = 0.3                # m/s of B backing away that pays drive in full
    phi_dist = 30.0
    phi_scale = 1.0                  # m
    gamma = 0.99                     # train.py's PPO gamma
    ok_push = 0.05                   # x A's weight: leaning on them, not brushing ("pressed", reported only)
    deadline_base = 1.5              # s
    deadline_speed = 0.5             # m/s
    start_dist = (1.4, 3.0)          # m, pelvis to pelvis
    hh_dist = (1.0, 1.4)
    _goal_ep = False                 # this episode gets the goal spot (hand-hold)
    b_height = (0.8, 1.0)            # B's asked-for hip height, x standing
    shikiri_share = 0.25
    # Capture shaping (2026-12-04, won its A/B): GotoFacing's (Recover's
    # term), so tipping past the feet costs the step it happens and the footstep that catches it
    # pays it back; `alive` rises by (1 - gamma) x cap_phi while on (a balanced step pays as before),
    # and _full_pay with it (a win's rest-of-episode pay)
    capture = True
    cap_phi = 10.0
    cap_scale = 0.1
    # early cut (Stage.early_cut): `cut_after` s after first touching them (success is settled
    # then), leaving that long of leaning in; a win still ends it as before
    cut_after = 2.0                  # s

    def episode_types(self):
        return {"still": 0.5, "moving": 0.5}

    def command_obs(self, env, i):
        if i != 0:
            return self.opponent_command(env, i)
        c = np.zeros(CMD_DIM)
        if self._goal_ep:
            # goto_facing's goal and facing commands: the spot in them, them
            c[C_GOAL] = (*env.heading_xy(0, [*self._spot(env), 0.0])[:2], 1.0)
            to = env.heading_xy(0, env.data.xpos[env.opp.b["pelvis"]])[:2]
            c[C_FACE] = (*(to / max(float(norm(to)), 1e-6)), 1.0)
        return c

    def _spot(self, env):
        """The hand-hold goal: `stand_off` m from their pelvis, on my side (inside them)."""
        d = env.data
        return d.xpos[env.opp.b["pelvis"]][:2] + self.stand_off * _toward(env, 1, d.xpos[env.me.b["pelvis"]])

    def goal_spot(self, env):
        """The hand-hold goal spot, in every episode (the replay's ground target); only
        goal episodes are told it, which the control icon shows (shape_action)."""
        return self._spot(env)

    def shape_action(self, env, a):
        """As Stage's (the gaze blend), but the replay's control icon (`steering`)
        says whether this episode gets the goal input: 1 in goal episodes, else 0."""
        a = super().shape_action(env, a)
        self.steering = 1.0 if self._goal_ep else 0.0
        return a

    action_help = {"*": "blend"}     # the gaze toward their head, fading with the dial

    def hand_hold_prior(self, env, a):
        return _gaze_prior(env, a)

    def opponent_command(self, env, i):
        c = np.zeros(CMD_DIM)
        if self._b_vel is not None and norm(self._b_vel) > 1e-6:
            yaw = _yaw_of(env.opp, env.data)
            cy, sy = np.cos(yaw), np.sin(yaw)
            v = self._b_vel
            c[C_VEL] = (cy * v[0] + sy * v[1], -sy * v[0] + cy * v[1])     # world -> B's heading
            ph = 2 * np.pi * env.opp.gait.phase
            c[C_CLOCK] = (np.sin(ph), np.cos(ph))
        return c

    def height_obs(self, env, i):
        return np.array([self._b_h - 1.0, 1.0]) if i == 1 else np.zeros(HEIGHT_OBS)

    def opponent_action(self, env):
        env.opp.height_base = self._b_h
        if self.ep_type == "moving" and env.t >= self._next_turn:
            self._new_b_vel(env)
        return super().opponent_action(env)

    def _new_b_vel(self, env):
        rng = self.rng
        self._next_turn = env.t + rng.uniform(1.5, 3.0)
        if rng.uniform() < 0.25:
            self._b_vel = np.zeros(2)
            return
        bp = env.data.xpos[env.opp.b["pelvis"]][:2]
        a = rng.uniform(-np.pi, np.pi)
        u = np.array([np.cos(a), np.sin(a)])
        if norm(bp) > env.cfg.ring_radius - 0.8 and u @ bp > 0:
            u = -u                                        # not out over the bales
        self._b_vel = u * rng.uniform(0.4, 1.0) * self.move_speed * float(clamp(self.move, 0.0, 1.0))

    def reset(self, env, rng):
        self._maybe_load_opponent(rng)
        self.rng = rng
        self.ep_type = self.draw_type(rng)
        k = self.hand_hold_level()
        r = (1.0 - k) * rng.uniform(*self.start_dist) + k * rng.uniform(*self.hh_dist)
        a = rng.uniform(-np.pi, np.pi)
        u = np.array([np.cos(a), np.sin(a)])
        c = rng.uniform(-0.3, 0.3, 2)
        shikiri = self._draw_shikiri(rng)
        yaw = a + rng.uniform(-0.5, 0.5) if shikiri else rng.uniform(-np.pi, np.pi)   # shikiri faces them, roughly
        self._goal_ep = bool(rng.uniform() < k)        # hand-hold: a goal episode
        self.steering = 1.0 if self._goal_ep else 0.0  # (the reset frame's control icon)
        self._start_pose(env, rng, c - 0.5 * r * u, yaw, shikiri)
        b_yaw = a + np.pi + rng.uniform(-1.0, 1.0) if rng.uniform() < 0.5 else rng.uniform(-np.pi, np.pi)
        env.opp.set_pose(env.data, xy=c + 0.5 * r * u, yaw=b_yaw, noise=0.02, rng=rng)
        self._b_h = float(rng.uniform(*self.b_height))
        self._b_vel = None
        self._next_turn = 0.0 if self.ep_type == "moving" else float("inf")
        self.cmd_world = {}
        self.head = HeadCentre()
        self._phi = Potential(self.gamma)
        self._cap = Potential(self.gamma) if self.capture else None
        self._gap0 = None
        self._touched_by = False
        self._after, self._pressed = 0, 0
        self._first_touch = None
        self.cut_draw(rng)

    def evaluate(self, env):
        return Stage.evaluate(self, env)

    def _full_pay(self) -> float:
        """The most one step can pay (every term at 1, no shaping)."""
        return (self.alive + self.bal_weight + self.head_weight + self.face_weight + self.gaze_weight
                + self.contact_weight + self.press_weight + self.drive_weight
                + ((1.0 - self.gamma) * self.cap_phi if self.capture else 0.0))

    def task_reward(self, env):
        from ..kimarite import ARM, HAND, HEAD, MAWASHI, TORSO
        d = env.data
        me, op = env.me, env.opp
        rel = d.xpos[op.b["pelvis"]][:2] - d.xpos[me.b["pelvis"]][:2]
        dist = float(norm(rel))
        u = rel / max(dist, 1e-6)
        gap = max(0.0, dist - self.touch_dist)
        face, gaze = _face_and_gaze(env)
        bal, info = balance_reward(env, height_frac=0.8, moving=True)
        head, info["head_lat"] = self.head.step(env)      # as goto_facing (HeadCentre)
        fr = env.finish.frames[-1] if env.finish is not None and env.finish.frames else None
        weight = me.body.mass * 9.81
        total = push = 0.0
        if fr is not None:
            pair = fr["pair"]                            # rows: A's parts
            total = float(pair.sum())
            push = float(pair[[HEAD, TORSO, ARM, HAND]][:, [HEAD, TORSO, MAWASHI, ARM]].sum())
        touching = total > self.touch_force
        contact = float(touching) * face
        press = float(np.tanh(push / (self.press_scale * weight))) * face
        back = float(d.subtree_linvel[op.b["pelvis"]][:2] @ u)     # B moving away from A
        drive = float(touching) * float(clip(back / self.drive_speed, 0.0, 1.0))
        phi = self.phi_dist * float(np.exp(-gap / self.phi_scale))
        shaping = self._phi.step(env, phi)
        t = self.terms
        t["contact"] = self.contact_weight * contact
        t["press"] = self.press_weight * press
        t["drive"] = self.drive_weight * drive
        t["head_centre"], t["shaping"] = self.head_weight * head, shaping
        r = (self.alive + self.bal_weight * bal + self.head_weight * head + self.face_weight * face
             + self.gaze_weight * gaze + t["contact"] + t["press"] + t["drive"] + shaping)
        if self._cap is not None:
            from .. import recover as _recover
            k = float(_recover.xcom_k(env))
            t["capture"] = self._cap.step(env, self.cap_phi * float(np.exp(-max(0.0, k) / self.cap_scale)))
            info["xcom_out"] = max(0.0, k)
            r += t["capture"] + (1.0 - self.gamma) * self.cap_phi

        # success: touching them by the deadline; or a win
        if self._gap0 is None:
            self._gap0 = gap
        deadline = self.deadline_base + self._gap0 / self.deadline_speed
        leaning = push >= self.ok_push * weight
        if env.t <= deadline and touching:
            self._touched_by = True
        if env.t >= deadline:
            self._after += 1
            self._pressed += leaning
        info.update(gap=gap, push=push / weight, face=face, gaze=gaze)
        if self._after:
            info["touched_by_deadline"] = float(self._touched_by)
            info["pressed"] = self._pressed / self._after
        info["task_ok"] = bool(self._touched_by)
        self._shikiri_info(info)
        if self._cuttable and self._touched_by:
            if self._first_touch is None:
                self._first_touch = env.t
            self.cut = env.t - self._first_touch >= self.cut_after

        # B down or out (A is up: Stage.evaluate checked first): a win, paid as staying pressed
        if env.fell(1) or env.events["out_of_ring"][1]:
            n = max(0, int(round(min(self.max_time - env.t, 1e6) / env.dt)))   # (showcase: max_time inf)
            bonus = self.win_bonus + self._full_pay() * (1.0 - self.gamma ** n) / (1.0 - self.gamma)
            t["win"] = bonus
            info.update(win=True, task_ok=True)
            return float(r + bonus), True, info
        return float(r), False, info
