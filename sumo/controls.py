"""Live control of a stage's command: what a person at the policy showcase
(scripts/showcase.py, godot_viewer/policy_showcase.tscn) can ask a policy for.

A policy only understands the commands its training asked for: a stand policy
none, a walk policy a walking velocity and a facing, a crouch_walk policy a hip
height as well. Each stage family gets an adapter (`controls_for`) that

  - says what it offers as a schema (`schema()`), which the viewer turns into
    keys, gamepad axes and on-screen widgets without knowing the stage;
  - takes the stage's command over (`prepare` before env.reset, `begin` after):
    no random goals, goal changes or shoves, no time limit, no off-height cutoff;
  - writes the person's inputs into the stage's command state before every step
    (`apply`), so the observation carries them exactly where training put them.

Schema entries ({"id", "kind", "label", ...}):
  stick   two axes in [-1, 1], "axes": [forward, left]; "range": per axis
          [lowest, highest] in "unit" (what -1 and +1 ask for)
  axis    one axis in [-1, 1]; "range" likewise
  slider  a value sent as itself, in "range" [lo, hi], starting at "default"
  toggle  on / off, starting at "default"
  hold    on while its button / key is held
  camera  the camera's yaw (rad, world, MuJoCo's frame: the way it looks along the
          floor), sent by the viewer; a "stick" with "frame": "camera" is read in it
Optional bindings: "keys" (key names; a slider's two: up, down) and "pad" (gamepad
button names, likewise), which the viewer binds in place of its defaults.
PlayControls is the showcase's default: a policy driven like a game character
(twin stick, camera-relative), not by a rung's own command.
The viewer sends {"inputs": {id: value}}; anything missing keeps its last value.
Shoves and resets are the server's, for every stage.
"""
from __future__ import annotations

import numpy as np

from .wrestler import A_GAIT
from .stages import CrouchWalk, Locomotion, Pushes, Run, ShikiriRise, Strafe, WalkBackward, WalkForward, _wrap, _yaw_of

DEAD = 0.05            # stick deflection below this is zero


class Controls:
    """A stage with nothing to ask for (stand, shikiri_rise, stand_perturbed): the
    policy keeps its balance, shoves are all a person can do."""

    def __init__(self, stage):
        self.stage = stage
        self.inputs = {c["id"]: c.get("default", [0.0, 0.0] if c["kind"] == "stick" else 0.0)
                       for c in self.schema()}

    def schema(self) -> list[dict]:
        out = []
        if isinstance(self.stage, Pushes):
            out.append({"id": "random_shoves", "kind": "toggle", "label": "random shoves", "default": False,
                        "tip": "The stage's own shoves and leans, as in training (at its top strength)."})
        return out

    def prepare(self, env):
        """Before env.reset: the starts a person wants to see."""
        if isinstance(self.stage, ShikiriRise):
            self.stage.full_shikiri_prob = 1.0

    def begin(self, env):
        """After env.reset: the stage's own command, schedule and limits handed over."""
        st = self.stage
        st.max_time = float("inf")          # no time limit (t_left reads 1, as at an episode's start)
        self._shoves(env)

    def _shoves(self, env):
        st = self.stage
        if not isinstance(st, Pushes):
            return
        on = bool(self.inputs.get("random_shoves"))
        if hasattr(st, "pushing"):          # crouch_walk: shoves in some episodes only
            st.pushing = on
        if on:
            if not np.isfinite(getattr(st, "next_push", np.inf)):
                st.next_push = st.rng.uniform(1.0, 3.0)
        else:
            st.next_push = np.inf
            if getattr(st, "push", None) is not None:
                env.data.xfrc_applied[st.push[0], :3] = 0.0
                st.push = None

    def set_inputs(self, inputs: dict):
        known = {c["id"]: c for c in self.schema()}
        for k, v in inputs.items():
            if k not in known:
                continue
            kind = known[k]["kind"]
            if kind == "stick":
                v = [float(np.clip(x, -1, 1)) for x in list(v)[:2]] + [0.0] * max(0, 2 - len(v))
            elif kind == "axis":
                v = float(np.clip(v, -1, 1))
            elif kind == "slider":
                lo, hi = known[k]["range"]
                v = float(np.clip(v, lo, hi))
            else:
                v = bool(v)
            self.inputs[k] = v

    def apply(self, env):
        """Before each env.step: the inputs into the stage's command."""
        self._shoves(env)

    def shape_action(self, env, a: np.ndarray) -> np.ndarray:
        """The policy's action, before env.step: for controls that steer the body
        directly rather than through the observation ("steered" in the schema)."""
        return a

    def status(self, env) -> dict:
        """What is being asked right now, for the viewer's readout."""
        return {}


class WalkControls(Controls):
    """Locomotion stages: a walking velocity in the facing frame (forward / back /
    sideways, each only if the policy trained on it, at its stage's speeds) and a
    turn.

    Training never turned the facing within an episode (it is set at the start),
    so turning takes three things at once: the asked-for facing held `face_lead`
    ahead of the hips, `turn_gait` x the input added to the turn slot of the
    policy's walk command (wrestler.A_GAIT, steering the footstep generator), and,
    with no walk asked for, the stage's "still" off so the gait clock runs.
    crouch_walk best of 2026-11-15, 3 s at full turn: standing still, any lead
    and gait turn ~0 deg/s (feet stay planted); clock running, lead 0.6 + gait 1:
    46 deg/s, drifting 0.16 m; walking 0.8 m/s: lead 0.6 alone 23, + gait 1: 36
    deg/s. No falls in any."""
    turn_gait = 1.0        # walk-command turn at full input (x GaitParams.v_turn rad/s)
    face_lead = 0.6        # rad the asked-for facing leads the hips while turning

    def modes(self) -> set[str]:
        return set(self.stage.mode_mix) or {type(self.stage).mode}

    def speeds(self) -> dict[str, tuple[float, float]]:
        m = self.modes()
        out = {}
        if "forward" in m:
            out["forward"] = tuple(WalkForward.speed)
        if "backward" in m:
            out["backward"] = tuple(WalkBackward.speed)
        if "strafe" in m:
            out["strafe"] = tuple(Strafe.speed)
        return out

    def schema(self) -> list[dict]:
        sp = self.speeds()
        rng = [[-sp["backward"][1] if "backward" in sp else 0.0, sp["forward"][1] if "forward" in sp else 0.0],
               [-sp["strafe"][1], sp["strafe"][1]] if "strafe" in sp else [0.0, 0.0]]
        return [{"id": "move", "kind": "stick", "label": "walk", "axes": ["forward", "left"], "range": rng,
                 "unit": "m/s", "tip": "Walking velocity in the wrestler's facing frame, within the speeds it "
                                       "trained on."},
                {"id": "turn", "kind": "axis", "label": "turn", "range": [-self.turn_gait, self.turn_gait],
                 "unit": "× max turn", "steered": True,
                 "tip": "+ = left. Leads the facing and steers the footstep generator directly: the policy "
                        "never trained on turning, it keeps its balance through it."}] + super().schema()

    def prepare(self, env):
        super().prepare(env)
        self.stage.force_goal = "still"     # a standing start, nothing asked yet

    def begin(self, env):
        super().begin(env)
        st = self.stage
        st.walk_start_prob = 0.0
        self._set_velocity(np.zeros(2))

    def _speed(self, x: float, rng: tuple[float, float] | None) -> float:
        """Stick deflection x (signed) -> m/s along that axis: the trained range
        from its slowest (just past the dead zone) to its fastest (full)."""
        if rng is None or abs(x) < DEAD:
            return 0.0
        lo, hi = rng
        return float(np.sign(x) * (lo + (hi - lo) * (abs(x) - DEAD) / (1.0 - DEAD)))

    def velocity(self) -> np.ndarray:
        sp = self.speeds()
        f, l = self.inputs.get("move", [0.0, 0.0])
        v = np.array([self._speed(f, sp.get("forward") if f > 0 else sp.get("backward")),
                      self._speed(l, sp.get("strafe"))])
        return v * self.speed_scale()

    def speed_scale(self) -> float:
        return 1.0

    def _set_velocity(self, v: np.ndarray):
        st = self.stage
        st.still = not v.any()
        if st.still:
            st.mode = "still"
        else:
            st.mode = "strafe" if abs(v[1]) > abs(v[0]) else ("forward" if v[0] > 0 else "backward")
        st.v_cmd = v
        st.cmd_world["vel"] = v
        c, s = np.cos(st.face_yaw), np.sin(st.face_yaw)
        vw = np.array([c * v[0] - s * v[1], s * v[0] + c * v[1]])
        st.v_world = vw
        n = float(np.linalg.norm(vw))
        if n > 1e-6:
            st.u_cmd = vw / n
        if hasattr(st, "target"):
            st.target["vel"] = vw

    def apply(self, env):
        super().apply(env)
        st = self.stage
        turn = float(self.inputs.get("turn", 0.0))
        if abs(turn) > DEAD:
            st.face_yaw = float(_wrap(_yaw_of(env.me, env.data) + self.face_lead * turn))
            st.cmd_world["face_yaw"] = st.face_yaw
        self._set_velocity(self.velocity())
        if abs(turn) > DEAD:
            st.still = False                # the clock runs: the gait steps round

    def shape_action(self, env, a: np.ndarray) -> np.ndarray:
        turn = float(self.inputs.get("turn", 0.0))
        if abs(turn) <= DEAD:
            return a
        a = np.array(a, dtype=float)
        a[A_GAIT.start + 2] += self.turn_gait * turn
        return a

    def status(self, env) -> dict:
        st = self.stage
        return {"v_cmd": [round(float(x), 3) for x in st.v_cmd],
                "face_err": round(float(np.degrees(_wrap(st.face_yaw - _yaw_of(env.me, env.data)))), 1),
                "mode": st.mode}


class CrouchControls(WalkControls):
    """crouch_walk and after: the walk's controls plus the hip height (x standing),
    which the stage's own ramp (height_rate) carries the asked-for height to. Deeper
    is slower, as in training (CrouchWalk.speed_scale)."""

    def schema(self) -> list[dict]:
        st = self.stage
        out = super().schema()
        out.insert(2, {"id": "height", "kind": "slider", "label": "hip height", "unit": "× standing",
                       "range": [float(st.depth_min), float(st.h_max)], "default": 1.0, "step": 0.01,
                       "rate": float(st.height_rate),
                       "tip": "Pelvis height asked for, × the wrestler's standing height."})
        return out

    def begin(self, env):
        st = self.stage
        st.off_grace = float("inf")       # no cutoff for standing tall against a low goal
        st.next_change = float("inf")     # the person picks the goal
        super().begin(env)
        st.h_goal = float(self.inputs.get("height", 1.0))

    def speed_scale(self) -> float:
        return self.stage.speed_scale()

    def apply(self, env):
        self.stage.h_goal = float(self.inputs.get("height", 1.0))
        super().apply(env)

    def status(self, env) -> dict:
        return {**super().status(env), "h_goal": round(float(self.stage.h_goal), 3),
                "h_now": round(float(self.stage.h_now), 3)}


class RunControls(WalkControls):
    """The run rung (stages.Run): forward only, from standing up to the body's top speed
    (Run.top_speed, ~4.1 m/s on the median), plus the walk's turn. Run.perturb rewrites the
    asked speed every step from its own targets, easing toward them at its training rates
    (rise_rate, decel); so the stick sets that target (`v_target`) and the stage's own ramp
    carries the asked speed there, as in training. Its episodes are pinned to the "stand"
    type (no ramp, lunge or shikiri start) and its own target changes are off."""
    turn_creep = 0.05      # m/s asked while only turning: keeps Run's gait clock running

    def __init__(self, stage, env=None):
        self.top = float(stage.top_speed(env)) if env is not None else 4.0
        super().__init__(stage)

    def speeds(self) -> dict[str, tuple[float, float]]:
        return {"forward": (0.0, self.top)}

    def schema(self) -> list[dict]:
        out = super().schema()
        out[0] = {**out[0], "label": "run",
                  "tip": "Asked forward speed, from standing to the body's top; the stage eases the "
                         "asked speed toward it at its training rates."}
        return out

    def prepare(self, env):
        Controls.prepare(self, env)
        self.stage.force_type = "stand"

    def begin(self, env):
        Controls.begin(self, env)
        st = self.stage
        self.top = float(st.top_speed(env))
        st._ramp = st._lunge = st.ring_out_loses = False
        st.next_change = float("inf")      # the person picks the target
        st.v_target = st.v_now = 0.0
        st._set_speed(env)

    def apply(self, env):
        Controls.apply(self, env)
        st = self.stage
        turn = float(self.inputs.get("turn", 0.0))
        if abs(turn) > DEAD:
            st.face_yaw = float(_wrap(_yaw_of(env.me, env.data) + self.face_lead * turn))
            st.cmd_world["face_yaw"] = st.face_yaw
        v = float(self.velocity()[0])
        st.v_target = v if v > 0 or abs(turn) <= DEAD else self.turn_creep
        st.next_change = float("inf")

    def status(self, env) -> dict:
        return {**super().status(env), "v_target": round(float(self.stage.v_target), 3)}


class PlayControls(Controls):
    """Play mode: a policy driven like a game character, whatever its rung. Runs in
    crouch_walk (stages.CrouchWalk), whose command carries all of it: a velocity in the
    asked facing's frame, the facing, and the hip height.

      move    the left stick, read in the camera's frame (forward = the way the camera
              looks), limited to the walks' trained speeds: an ellipse of forward
              (WalkForward), backward (WalkBackward) and sideways (Strafe) tops, slower
              when crouched as crouch_walk asks (CrouchWalk.speed_scale)
      sprint  held (B): forward's top becomes `sprint_top` (the run rung's, at its dials;
              the walk's if the policy never trained to run) and the facing turns to where
              the stick points, since the run only ever went forward; the hips stand up
              meanwhile (the run is at standing height). Sideways and back stay walks.
              As the run rung asked it: past the walk's top the asked speed rises at
              `sprint_rate` (Run.rise_rate at its dials) and falls at `sprint_decel`
              (Run.decel), and only as far as the hips already face the way (the speed
              past the walk's x cos^2 of the facing error), so it turns, then runs.
              Once the hips are asked for standing, the hip-height input reads as the run
              stage's (0, 0: "your own height", not crouch_walk's "standing, asked"):
              median_run best, 2026-11-24, 24 fresh seeds of an 8 s straight sprint at its
              1.94 top fell 18/24 with crouch_walk's, 6/24 with the run's.
      crouch  toggled (L3): the hips go to `height` (its lowest to start); off, standing
      height  the crouch's depth, fine-tuned (d-pad up / down), crouch_walk's range
      face    held (R3): the facing follows the camera's look
    Otherwise the facing stays where it was: moving against it walks backward or
    sidesteps. The asked height moves at the stage's own rate (height_rate)."""
    still_face = np.radians(12.0)   # facing error under which a zero stick stands still (no gait clock)

    def __init__(self, stage, env=None, sprint_top: float | None = None, sprint_rate: float = 1.0,
                 sprint_decel: float = 4.0):
        self.sprint_top = sprint_top
        self.sprint_rate, self.sprint_decel = sprint_rate, sprint_decel
        self.fwd_now = 0.0               # m/s forward asked last step (the sprint's ramp)
        self.cam_yaw = 0.0
        super().__init__(stage)

    def tops(self) -> dict[str, float]:
        """m/s at full stick, standing: forward, backward, sideways, sprint."""
        f = float(WalkForward.speed[1])
        return {"forward": f, "backward": float(WalkBackward.speed[1]), "strafe": float(Strafe.speed[1]),
                "sprint": float(max(self.sprint_top or f, f))}

    def schema(self) -> list[dict]:
        st, t = self.stage, self.tops()
        return [
            {"id": "move", "kind": "stick", "label": "move", "axes": ["forward", "left"], "frame": "camera",
             "range": [[-t["backward"], t["forward"]], [-t["strafe"], t["strafe"]]], "unit": "m/s",
             "tip": "Relative to the camera. Walking speeds: up to %.2f forward, %.2f back, %.2f "
                    "sideways (slower crouched)." % (t["forward"], t["backward"], t["strafe"])},
            {"id": "cam", "kind": "camera", "label": "camera"},
            {"id": "sprint", "kind": "hold", "label": "sprint", "keys": ["SHIFT"], "pad": ["B"],
             "top": t["sprint"],
             "tip": "Forward up to %.2f m/s, turning to face where you push; stands up while held." % t["sprint"]},
            {"id": "crouch", "kind": "toggle", "label": "crouch", "keys": ["C"], "pad": ["LEFT_STICK"],
             "default": False, "tip": "Hips down to the crouch height (below); again to stand."},
            {"id": "height", "kind": "slider", "label": "crouch height", "unit": "× standing",
             "range": [float(st.depth_min), 1.0], "default": float(st.depth_min), "step": 0.01,
             "rate": 0.25, "keys": ["E", "Q"], "pad": ["DPAD_UP", "DPAD_DOWN"], "turns_on": "crouch",
             "tip": "Pelvis height while crouched, × standing."},
            {"id": "face", "kind": "hold", "label": "face the camera's way", "keys": ["F"], "pad": ["RIGHT_STICK"],
             "tip": "While held the wrestler turns to look where the camera looks."},
        ]

    def prepare(self, env):
        st = self.stage
        st.force_goal = "still"
        st.shikiri_share = 0.0
        st.low_start = 0.0
        st.change_prob = 0.0

    def begin(self, env):
        super().begin(env)
        st = self.stage
        st.walk_start_prob = 0.0
        st.off_grace = float("inf")
        st.next_change = float("inf")
        st.pushing = False
        st.next_push = np.inf
        st.h_goal = 1.0
        self.cam_yaw = float(st.face_yaw)
        self.inputs["cam"] = self.cam_yaw
        self.fwd_now = 0.0
        self._write(env, np.zeros(2))

    def _shoves(self, env):
        pass                              # play mode: shoves are the person's (the panel)

    def set_inputs(self, inputs: dict):
        if "cam" in inputs:
            try:
                self.cam_yaw = float(inputs["cam"])
            except (TypeError, ValueError):
                pass
        super().set_inputs({k: v for k, v in inputs.items() if k != "cam"})
        self.inputs["cam"] = self.cam_yaw

    def _write(self, env, v_face: np.ndarray):
        st = self.stage
        st.v_cmd = v_face
        st.cmd_world["vel"] = v_face
        st.cmd_world["face_yaw"] = st.face_yaw
        c, s = np.cos(st.face_yaw), np.sin(st.face_yaw)
        vw = np.array([c * v_face[0] - s * v_face[1], s * v_face[0] + c * v_face[1]])
        st.v_world = vw
        n = float(np.linalg.norm(vw))
        if n > 1e-6:
            st.u_cmd = vw / n
        st.target["vel"] = vw
        err = abs(float(_wrap(st.face_yaw - _yaw_of(env.me, env.data))))
        st.still = n < 1e-6 and err < self.still_face
        if st.still:
            st.mode = "still"
        else:
            st.mode = "strafe" if abs(v_face[1]) > abs(v_face[0]) else ("forward" if v_face[0] >= 0 else "backward")

    def apply(self, env):
        st, t = self.stage, self.tops()
        f, l = (list(self.inputs.get("move", [0.0, 0.0])) + [0.0, 0.0])[:2]
        m = float(np.hypot(f, l))
        sprint = bool(self.inputs.get("sprint"))
        crouch = bool(self.inputs.get("crouch"))
        # the hips: standing while sprinting (the run never crouched), else the crouch's
        st.h_goal = 1.0 if sprint or not crouch else float(self.inputs.get("height", st.depth_min))
        # the stick in the world: the camera's frame turned by its yaw
        c, s = np.cos(self.cam_yaw), np.sin(self.cam_yaw)
        w = np.array([c * f - s * l, s * f + c * l])
        # the facing jumps to where it's asked (median_run best, 2026-11-24, 12 seeds of a 90 deg
        # turn 4 s into a sprint: swung at 0.6-2 rad/s 8/8 fell, at once 9/12, slowing to the
        # walk's top first 8/12, a walking turn 2/12; a straight 8 s sprint at its 1.94 top fell
        # 7/12 alone, at 1.4 m/s 0/12: the sprint itself is what's fragile, not the turn)
        if bool(self.inputs.get("face")):
            st.face_yaw = float(self.cam_yaw)
        elif sprint and m > DEAD:
            st.face_yaw = float(np.arctan2(w[1], w[0]))
        v = np.zeros(2)
        if m > DEAD:
            # into the asked facing's frame, then onto the speed ellipse at the stick's deflection
            c, s = np.cos(st.face_yaw), np.sin(st.face_yaw)
            d = np.array([c * w[0] + s * w[1], -s * w[0] + c * w[1]]) / m
            k = st.speed_scale()
            walk = t["forward"] * k
            a = walk if d[0] >= 0 else t["backward"] * k
            if sprint and d[0] >= 0:     # past the walk only as far as the hips face the way
                err = float(_wrap(st.face_yaw - _yaw_of(env.me, env.data)))
                a = walk + (t["sprint"] - walk) * max(0.0, np.cos(err)) ** 2
            b = t["strafe"] * k
            reach = 1.0 / np.sqrt((d[0] / a) ** 2 + (d[1] / b) ** 2)
            v = d * reach * (min(m, 1.0) - DEAD) / (1.0 - DEAD)
        # the run's ramp: forward past the walk's top rises and falls at the run's rates
        walk_top = t["forward"]
        if v[0] > self.fwd_now:          # speeding up: free to the walk's top, then the ramp
            v[0] = min(v[0], max(walk_top, self.fwd_now + self.sprint_rate * env.dt))
        elif self.fwd_now > walk_top:    # slowing from a sprint: at the run's deceleration
            v[0] = max(v[0], self.fwd_now - self.sprint_decel * env.dt)
        self.fwd_now = float(v[0])
        # sprinting at full height: the hip-height input as the run stage shows it (see above)
        if sprint and st.h_now >= 0.995:
            st.height_obs = self._own_height
        else:
            st.__dict__.pop("height_obs", None)
        self._write(env, v)

    @staticmethod
    def _own_height(env, i) -> np.ndarray:
        return np.zeros(2)               # env.HEIGHT_OBS: (0, 0) = the wrestler's own height

    def status(self, env) -> dict:
        st = self.stage
        return {"v_cmd": [round(float(x), 3) for x in st.v_cmd],
                "v_cmd_w": [round(float(x), 3) for x in st.v_world],
                "face_err": round(float(np.degrees(_wrap(st.face_yaw - _yaw_of(env.me, env.data)))), 1),
                "mode": st.mode, "sprint": bool(self.inputs.get("sprint")),
                "crouch": bool(self.inputs.get("crouch")),
                "h_goal": round(float(st.h_goal), 3), "h_now": round(float(st.h_now), 3)}


def controls_for(stage, env=None) -> Controls:
    if isinstance(stage, Run):
        return RunControls(stage, env)
    if isinstance(stage, CrouchWalk):
        return CrouchControls(stage)
    if isinstance(stage, Locomotion):
        return WalkControls(stage)
    return Controls(stage)
