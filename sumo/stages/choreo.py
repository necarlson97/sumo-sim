"""sumo.stages.choreo: Choreo, the pose follower's stage (docs/ceremonies.md, sumo/choreo.py)."""
from __future__ import annotations

import numpy as np

from .. import choreo as cg
from ..body import pelvis_height
from ..env import HEIGHT_OBS, POSE_OBS
from ..mathutil import clamp
from ..wrestler import A_GRIP, A_TARGETS
from .base import HeadCentre, Stage, _wrap, _yaw_of, balance_reward


class Choreo(Stage):
    """Follow a choreographer's poses (sumo/choreo.py): the pose block (env POSE_OBS) shows the
    pose and its care mask now and ahead; the hip height comes through the height block and
    where to stand / face through C_GOAL / C_FACE, as the rungs before taught them. The
    masked parts are the choreography; everything else (the standing foot, the pelvis, the
    free hand) is the policy's to balance with.

    Episode types: "random" (random reachable pose sequences, choreo.random_sequence: the
    general follower), "shiko" (the shiko clip, either foot first), "ritual" (one of the
    other authored clips). Difficulty dials: `amp` (random poses' share of the action's
    range), `lift` (shiko's foot height, and random feet's, share of full), `speed` (clip time
    scale: 0.5 twice as slow), `hand_hold` (the pose's own action blended in on the masked
    dims, imitated: at full help "copy the pose into the action" is what is carried out).

    Reward: `alive`, plus how closely each masked hand / foot / head is where the pose's
    targets put it (heading frame, the target decoded as Wrestler.set_action decodes it,
    exp(-(err / sigma)^2) at a narrow and a wide sigma, averaged over the masked ones; 1 with nothing masked) and the
    asked grips, the hips at the asked height, standing near the start spot facing the asked
    way, a little balance. Twist, gaze, pelvis pitch and the feet's turn are in the pose and
    the help but not yet paid (their imitation carries them).

    Success (task_ok): stayed up to the end and the episode's mean tracking (over steps with
    something masked) is at least `ok_track`."""
    name = "choreo"
    max_time = 16.0                  # (each episode sets its own: the sequence's length)
    DIALS = {"hand_hold": "hand_hold", "amp": "amp", "lift": "lift", "speed": "speed"}
    amp = 1.0
    lift = 1.0
    speed = 1.0
    hand_hold = 0.0
    action_help = {"*": "imitate"}
    random_duration = 10.0           # s
    low = 0.65                       # random sequences' lowest hips (x standing)
    # reward
    alive = 0.2
    track_weight = 1.0
    # tracking pays exp(-(err / sigma)^2) at track_sigma and track_sigma_wide, half each: the narrow one
    # for following closely, the wide one so a hand 25 cm off (where the base policy holds them, its arm
    # effort low) still has a slope to climb (crouch_walk's height pay, the same way)
    track_sigma = 0.1                # m
    track_sigma_wide = 0.3           # m
    grip_weight = 0.2
    height_weight = 0.3
    height_sigma = 0.06              # x standing (crouch_walk's)
    place_weight = 0.2
    place_sigma = 0.3                # m
    face_sigma2 = 0.3                # rad^2
    bal_weight = 0.1
    head_weight = 0.1
    ok_track = 0.6

    def episode_types(self):
        return {"random": 0.4, "shiko": 0.3, "ritual": 0.3}

    # --- setup ---------------------------------------------------------
    def reset(self, env, rng):
        super().reset(env, rng)                         # standing, a random spot and heading
        self.ep_type = self.draw_type(rng)
        if self.ep_type == "random":
            self.seq = cg.random_sequence(rng, self.amp, self.lift, self.speed, self.random_duration, self.low)
        else:
            names = cg.clips_of(self.ep_type)
            self.seq = cg.clip(str(rng.choice(names)), self.lift, self.speed, rng=rng)
        self.max_time = float(self.seq.length)
        w, d = env.me, env.data
        self.o = d.xpos[w.b["pelvis"]][:2].copy()
        self.yaw0 = _yaw_of(w, d)
        self.cmd_world = {"goal": self.o.copy(), "face_yaw": self.yaw0}
        self.target = {"at": self.o.copy(), "face_yaw": self.yaw0}
        self.h_now = 1.0
        self.head = HeadCentre()
        self._track_sum, self._track_n = 0.0, 0
        self._h_sum, self._h_n = 0.0, 0

    def _update_commands(self, env):
        """The asked hip height, spot and facing at env.t (the sequence's)."""
        h = self.seq.height(env.t)
        self.h_now = 1.0 if h is None else float(h)
        goal, face = self.seq.place(env.t)
        c, s = np.cos(self.yaw0), np.sin(self.yaw0)
        if goal is not None:
            self.cmd_world["goal"] = self.o + np.array([c * goal[0] - s * goal[1], s * goal[0] + c * goal[1]])
        if face is not None:
            self.cmd_world["face_yaw"] = float(_wrap(self.yaw0 + face))
        self.target = {"at": self.cmd_world["goal"], "face_yaw": self.cmd_world["face_yaw"]}

    # --- what wrestler A is asked ----------------------------------------
    def pose_obs(self, env, i):
        if i != 0:
            return np.zeros(POSE_OBS)
        return self.seq.obs(env.t)

    def height_obs(self, env, i):
        return np.array([self.h_now - 1.0, 1.0]) if i == 0 else np.zeros(HEIGHT_OBS)

    def height_goal(self, env):
        w = env.me
        return self.h_now * pelvis_height(w.k, w.mods)

    def goal_spot(self, env):
        return np.asarray(self.cmd_world["goal"], dtype=float)

    def shape_action(self, env, a):
        self._update_commands(env)
        env.me.height_base = self.h_now          # (the hip-height action is relative to it)
        return super().shape_action(env, a)

    def hand_hold_prior(self, env, a):
        """The pose itself on its masked dims (NaN elsewhere: the policy's own)."""
        v, m = self.seq.pose(env.t)
        prior = np.full_like(a, np.nan, dtype=float)
        for g, on in zip(cg.GROUP_NAMES, m):
            if on:
                cols = cg.GROUPS[g]
                prior[cg.POSE_DIMS[cols]] = v[cols]
        return prior

    # --- reward --------------------------------------------------------
    def _targets_local(self, w, v) -> np.ndarray:
        """Where pose values `v` put the 5 effectors' targets (heading frame, from the waist
        root), decoded as Wrestler.set_action does with this step's gait offsets."""
        t = v[[cg._COL[k] for k in range(A_TARGETS.start, A_TARGETS.stop)]].reshape(5, 3)
        off = np.where(t >= 0, t * w.t_pos, t * w.t_neg)
        off[:, 1] *= w.mirror_y
        return w.t_center + off + w.target_offset

    def tracking(self, env) -> tuple[float | None, float | None, dict]:
        """(position tracking 0..1 over the masked hands / feet / head, None with none masked;
        grip match 0..1 over masked grips, None with none; per-group errors in m)."""
        w, d = env.me, env.data
        v, m = self.seq.pose(env.t)
        on = dict(zip(cg.GROUP_NAMES, m > 0.5))
        rows = [r for r, g in enumerate(("hand_l", "hand_r", "foot_l", "foot_r", "head")) if on[g]]
        errs = {}
        track = None
        if rows:
            o, Rh, _ = w.heading(d)
            tgt = self._targets_local(w, v)
            sites = ("hand_l", "hand_r", "foot_l", "foot_r", "head")
            pays = []
            for r in rows:
                at = (d.site_xpos[w.site[sites[r]]] - o) @ Rh
                e = float(np.linalg.norm(at - tgt[r]))
                errs[sites[r]] = e
                pays.append(0.5 * np.exp(-(e / self.track_sigma) ** 2) + 0.5 * np.exp(-(e / self.track_sigma_wide) ** 2))
            track = float(np.mean(pays))
        grips = [k for k, g in enumerate(("grip_l", "grip_r")) if on[g]]
        grip = None
        if grips:
            want = 0.5 * (v[[cg._COL[A_GRIP.start + k] for k in grips]] + 1.0)
            grip = float(1.0 - np.mean(np.abs(w.grip_cmd[grips] - want)))
        return track, grip, errs

    def task_reward(self, env):
        w, d = env.me, env.data
        bal, info = balance_reward(env, height_frac=0.6)
        head, info["head_lat"] = self.head.step(env)
        track, grip, errs = self.tracking(env)
        z = float(d.xpos[w.b["pelvis"]][2]) / pelvis_height(w.k, w.mods)
        h_err = z - self.h_now
        hold = float(np.exp(-(h_err / self.height_sigma) ** 2))
        dist = float(np.linalg.norm(d.xpos[w.b["pelvis"]][:2] - self.cmd_world["goal"]))
        chest = d.xmat[w.b["chest"]].reshape(3, 3)[:, 0]
        f_err = float(_wrap(np.arctan2(chest[1], chest[0]) - self.cmd_world["face_yaw"]))
        place = float(np.exp(-(dist / self.place_sigma) ** 2) * np.exp(-f_err ** 2 / self.face_sigma2))
        t = self.terms
        t["track"] = self.track_weight * (1.0 if track is None else track)
        t["grip"] = self.grip_weight * (1.0 if grip is None else grip)
        t["height"] = self.height_weight * hold
        t["place"] = self.place_weight * place
        t["head_centre"] = self.head_weight * head
        r = self.alive + self.bal_weight * bal + sum(t.values())
        if track is not None:
            self._track_sum += track
            self._track_n += 1
            info["track"] = track
        self._h_sum += abs(h_err)
        self._h_n += 1
        info["track_mean"] = self._track_sum / self._track_n if self._track_n else 1.0
        info["height_err_choreo"] = self._h_sum / self._h_n
        info["goal_dist"] = dist
        for k, e in errs.items():
            info[f"err_{k}"] = e
        info["task_ok"] = bool(info["track_mean"] >= self.ok_track)
        return r, False, info
