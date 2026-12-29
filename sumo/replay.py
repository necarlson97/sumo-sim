"""Export recorded episodes as JSON for the Godot viewer (godot_viewer/).

Coordinates are converted from MuJoCo (z up, x forward) to Godot (y up):
    godot = (x, z, -y)
which is a proper rotation, so quaternions convert the same way on their
vector part: (w, x, y, z) -> (w, x, z, -y).

"faces" carries what the viewer needs to animate each wrestler's face; the
expressions themselves are worked out in godot_viewer/face.gd. "events" carries
grips and impacts for the viewer's event icons (godot_viewer/event_icons.gd).
"""
from __future__ import annotations

import zlib

import mujoco
import numpy as np

from . import gyoji, limb_shape
from .body import pelvis_height

_GEOM_TYPES = {
    mujoco.mjtGeom.mjGEOM_SPHERE: "sphere",
    mujoco.mjtGeom.mjGEOM_CAPSULE: "capsule",
    mujoco.mjtGeom.mjGEOM_BOX: "box",
}


GRIP_FIELDS = ["body", "force", "stamina", "slip_mm", "ax", "ay", "az", "px", "py", "pz"]
MOTION_FIELDS = ["drive", "push", "facing", "leg", "inside_l", "inside_r"]


def _pos(p):
    return [round(float(p[0]), 4), round(float(p[2]), 4), round(float(-p[1]), 4)]


def _ripples(w, rips):
    """A wrestler's logged ripples for the replay; one still under way when the
    episode stopped (often the blow that ended it) is sized from where it got to."""
    out = []
    for r in rips:
        r = dict(r)
        k = r.pop("region", None)
        if "smack" not in r:
            if k is None or w.rip_peak[k] <= 0.0:
                continue
            raw, speed = float(w.rip_peak[k]), float(w.rip_speed[k])
            r["smack"] = round(raw * min(1.0, speed / w.hit_cfg.smack_speed), 1)
            if r["smack"] < w.hit_cfg.ripple_min:
                continue
            r["raw_peak"], r["speed"] = round(raw, 1), round(speed, 3)
        r["local"] = _pos(r["local"])
        out.append(r)
    return out


def _grip_row(hand):
    """One hand's GRIP_FIELDS, its vectors turned into the viewer's axes."""
    hand = list(hand)
    return hand[:4] + _pos(hand[4:7]) + _pos(hand[7:10]) if len(hand) >= 10 else hand


def _quat(q):   # -> Godot Quaternion(x, y, z, w)
    return [round(float(q[1]), 4), round(float(q[3]), 4), round(float(-q[2]), 4), round(float(q[0]), 4)]


TARGET_LEAD = 1.5   # s a moving target marker runs ahead of the ideal position
FACE_POST = 1.5     # m past a goto spot along its facing command: where the gyoji stands to be faced
GAMMA = 0.99     # training's discount, for the return-to-go the critic is trying to predict


def _train_log(env, n_frames: int, values: list[float] | None) -> dict | None:
    """Per frame, for the viewer's training panel: the reward of the step that led
    to the frame, split into the stage's named terms; the discounted return
    actually collected from there on, next to the critic's estimate V(s) of it
    (`values`, one per frame, if the caller had a policy); the raw action; and the
    hip-height action's base."""
    log = getattr(env, "step_log", None)
    if not log or len(log["reward"]) != n_frames:
        return None
    names = []
    for t in log["terms"]:
        names += [k for k in t if k not in names]
    rew = np.asarray(log["reward"])
    ret = np.zeros(n_frames)       # return-to-go from frame i: rewards of steps i+1 ..
    acc = 0.0
    for i in range(n_frames - 1, -1, -1):
        ret[i] = acc
        acc = rew[i] + GAMMA * acc
    r3 = lambda xs: [round(float(x), 3) for x in xs]   # noqa: E731
    out = {"reward": r3(rew), "terms": {k: r3([t.get(k, 0.0) for t in log["terms"]]) for k in names},
           "return_to_go": r3(ret), "gamma": GAMMA,
           "action": [[round(float(x), 2) for x in a] for a in log["action"]],
           "action_clip": 1.0}
    # what the hip-height action (A_HEIGHT) is relative to, per frame (the stage's
    # asked-for height, Wrestler.height_base; x neutral standing): the asked-for hip
    # height is height_of(action, base). Absent: always 1.
    base = log.get("height_base", [])
    if len(base) == n_frames and any(abs(b - 1.0) > 1e-6 for b in base):
        out["height_base"] = r3(base)
    # the imitation target of the step that led to the frame (Stage.imitation, docs/hand_holds.md),
    # for the body card's gyoji-coloured rings (body_stamina.gd): null, or {w (the row's weight
    # in the imitation loss: 1 a helped step, Stage.label_weight a DAgger label on an unhelped
    # one), k (the share of the action the help carried out: 0 on a label), dims (the action
    # indices imitated), to (their targets, same order), src (where the row came from, env.tag_src's
    # names joined by "+", e.g. "intent+pace"; since 2026-12-04), ghosts (where it asks the hands,
    # feet and head to be, for reach_ghosts.gd's label ghosts: [effector (hand_l, hand_r, foot_l,
    # foot_r, head), its source's name, centre x y z (Godot axes), then for a foot or the head its
    # quaternion x y z w]; absent if it asks none)}; absent if no frame had one
    imi = log.get("imitate", [])
    if len(imi) == n_frames and any(x is not None for x in imi):
        conv = []
        for x in imi:
            if x is not None and x.get("ghosts"):
                gs = []
                for g in x["ghosts"]:
                    gs.append(g[:2] + _pos(g[2:5]) + (_quat(g[5:9]) if len(g) >= 9 else []))
                x = {**x, "ghosts": gs}
            conv.append(x)
        out["imitate"] = conv
    lead = sum(getattr(env, "control_log", []))
    if values and lead and len(values) + lead == n_frames:
        values = [values[0]] * lead + list(values)    # no policy ran during a recorded lead-in
    if values is not None and len(values) == n_frames:
        out["value"] = r3(values)
    return out


def export_replay(env, frames: list[np.ndarray], path: str, meta: dict | None = None,
                  values: list[float] | None = None, props=None) -> dict:
    """Write the episode's replay to `path`, its measurements (sumo/measure.py) on
    the first line; returns those measurements."""
    from .measure import measure, write_with_head
    data = build_replay(env, frames, meta, values, props)
    head = measure(data)
    write_with_head(data, path, head)
    return head


def _default_props(env) -> range | tuple:
    if getattr(env.stage, "opponent_pool", None):
        return ()
    return range(1, len(env.wrestlers))


def build_replay(env, frames: list[np.ndarray], meta: dict | None = None,
                 values: list[float] | None = None, props=None) -> dict:
    """The replay's data (what a replay file holds). `props`: indices of the
    wrestlers that are props (driven by a frozen policy or held by the stage,
    never trained: the viewer draws them monochrome, with no card). None: everyone
    but wrestler A, as in any training stage, but for self-play (a stage with an
    `opponent_pool`, the sumo rung: B is a past self, no dummy); a bout passes ()."""
    m = env.model
    nb = m.nbody - 1
    geoms = []
    for g in range(m.ngeom):
        cone = limb_shape.cone(m, g)
        if cone is not None and m.geom_bodyid[g] != 0:     # a tapered limb: a capsule frame with the cone's profile
            z0, z1, r0, r1 = cone[:4]
            r = 0.5 * (r0 + r1)
            geoms.append({"body": int(m.geom_bodyid[g]) - 1, "type": "capsule",
                          "size": [round(r, 4), round(abs(z1 - z0) + 2 * r, 4)],
                          "pos": _pos(np.array([0.0, 0.0, 0.5 * (z0 + z1)])), "quat": _quat(np.array([1.0, 0.0, 0.0, 0.0])),
                          "rgba": [round(float(c), 3) for c in m.geom_rgba[g]],
                          "name": m.geom(g).name, "profile": limb_shape.profile(z0, z1, r0, r1)})
            continue
        t = _GEOM_TYPES.get(int(m.geom_type[g]))
        if t is None or m.geom_bodyid[g] == 0:
            continue
        size = m.geom_size[g]
        if t == "box":   # half extents -> Godot box size (x, z, y)
            sz = [2 * size[0], 2 * size[2], 2 * size[1]]
        elif t == "capsule":
            sz = [size[0], 2 * size[1] + 2 * size[0]]     # radius, total height
        else:
            sz = [size[0]]
        geoms.append({"body": int(m.geom_bodyid[g]) - 1, "type": t, "size": [round(float(s), 4) for s in sz],
                      "pos": _pos(m.geom_pos[g]), "quat": _quat(m.geom_quat[g]),
                      "rgba": [round(float(c), 3) for c in m.geom_rgba[g]],
                      "name": m.geom(g).name})
    out_frames = []
    for f in frames:
        t = float(f[0])
        xpos = f[1:1 + 3 * nb].reshape(nb, 3)
        xquat = f[1 + 3 * nb:].reshape(nb, 4)
        out_frames.append({"t": round(t, 3), "p": [_pos(p) for p in xpos], "q": [_quat(q) for q in xquat]})
    # per wrestler: resting face, body stamina per frame, each joint's stamina
    # per frame ("joints", % of its more tired muscle group, in "joint_names"
    # order), each joint's strain per frame ("strain", % of what its muscles can give
    # right now that it applied: MuscleModel.strain), and the moments it was hit ([t, "l"/"r" side of its body]) or
    # struck / grabbed the opponent, and per frame "feet": each foot's load and
    # centre of pressure on its sole (SumoEnv._sole_pressure); "balance" and "ring"
    # for the radar dials (SumoEnv._radar_rows); "winces" [t0, t1, "l"/"r"]: while
    # that side of its body took more than env.WINCE_FORCE N, its eye on that side shuts; "strategy": the
    # strategy slot it was asked to play (SumoEnv._strategy_name: "push", ..., "own-1", ...,
    # "own" for "your call", None where nothing asks one), drawn as an icon by its stat card's head
    faces = []
    log = getattr(env, "face_log", None)
    if log and len(log[0]["stamina"]) == len(frames):
        for w, f in zip(env.wrestlers, log):
            face = w.athlete.face
            faces.append({"prefix": w.p, "name": w.athlete.name, "joint_names": w.joint_names,
                          "eyes": face[0] if face else None, "mouth": face[1] if face else None, **f})
    # per wrestler, for the viewer's event icons:
    #   grips      per frame, GRIP_FIELDS for the left hand then the right: the
    #              body held (index, -1 = none), force / that hold's max, grip
    #              stamina, mm the hold slipped during the frame, where it holds
    #              (a: in the held body's frame) and hand minus that anchor (p: m, world)
    #   grip_ends  {t, hand "l"/"r", why "release" (let go) / "break" (torn away) / "moved" (the
    #              sticky belt moved it to the belt: Wrestler.grip_snap) / "refused" (a helper's
    #              grip_allow let it go)}
    #   impacts    {t, body, local (point in that body's frame), region, by (the
    #              attacking wrestler's index, None for anything else), with (the
    #              attacker's part that landed it), and once over: peak (its smacking
    #              force, N: raw_peak x min(1, speed / HitConfig.smack_speed)), raw_peak
    #              (N), speed (closing m/s), drain, bruise (its bruise's size, 0..1:
    #              Wrestler.bruise_size)}. Ones whose smacking force came under
    #              bruise_force (leans, brushes) are dropped once over
    #   ripples    every contact spike from HitConfig.ripple_force up, for the skin's
    #              dents and rings (godot_viewer/skin.gd): {t, body, local, smack (its
    #              smacking force, N), raw_peak, speed (closing m/s)}
    #   thuds      every ground impact from HitConfig.ripple_force up, for the clay
    #              dust (godot_viewer/dust.gd): {t, part (own geom), at (world),
    #              smack (N, as impacts'), raw_peak, speed}; SumoEnv._note_thuds
    #   touches    {t, part, at (world point), kind "down" (not a foot) / "out" (a
    #              foot outside the ring), outside}
    #   bales      a part newly on a ring bale (the viewer's step.bale): {t, part, at
    #              (world), force (peak N that frame), speed (closing m/s)}; from 2026-12-09
    #   hand_strikes  every strike this wrestler's hands landed on the opponent
    #              (sumo/strikes.py): {t0, t1, hand, fist, grip, held, speed, peak,
    #              part, region, body, local, at, kinjite}
    #   motion     per frame, MOTION_FIELDS (two-wrestler bouts): m/s toward the
    #              opponent, N pushing them with head / torso / arms, facing them
    #              (+1 .. -1), N leg-on-leg, each hand's hold inside their arms
    #              (1 / 0, -1 none); see SumoEnv._motion_row
    # and "result": how the episode ended ({t, truncated, the stage's info}).
    events = []
    elog = getattr(env, "event_log", None)
    if elog and len(elog[0]["grips"]) == len(frames):
        strikes = getattr(env, "strikes", [])
        for i, (w, e) in enumerate(zip(env.wrestlers, elog)):
            events.append({"prefix": w.p, "grips": [[x for hand in f for x in _grip_row(hand)] for f in e["grips"]],
                           "grip_ends": e["grip_ends"],
                           "impacts": [{**imp, "local": _pos(imp["local"])} for imp in e["impacts"]],
                           "ripples": _ripples(w, e.get("ripples", [])),
                           "thuds": [{**th, "at": _pos(th["at"]), "smack": round(th["smack"], 1),
                                      "raw_peak": round(th["raw_peak"], 1), "speed": round(th["speed"], 3)}
                                     for th in e.get("thuds", []) if th["smack"] >= w.hit_cfg.ripple_min],
                           "touches": [{**tc, "at": _pos(tc["at"])} for tc in e["touches"]],
                           "bales": [{**bl, "at": _pos(bl["at"])} for bl in e.get("bales", [])],
                           "hand_strikes": [{**s, "local": _pos(s["local"]), "at": _pos(s["at"])}
                                            for s in (strikes[i].events if strikes else [])],
                           "motion": e["motion"]})
    # the result's "success": the episode judged as the gate judges it
    # (difficulty.episode_success), for the viewer's pass / fail marks
    result = getattr(env, "result", None)
    if isinstance(result, dict) and "success" not in result and getattr(env.stage, "name", None):
        from .difficulty import episode_success
        trunc = bool(result.get("truncated"))
        result = {**result, "success": bool(episode_success(env.stage.name, not trunc, trunc, result))}
    data = {"dt": env.dt, "ring_radius": env.cfg.ring_radius, "dohyo": bool(env.stage.scene.dohyo),
            "bodies": [m.body(i).name for i in range(1, m.nbody)],
            "geoms": geoms, "frames": out_frames, "faces": faces,
            "events": events, "grip_fields": GRIP_FIELDS, "motion_fields": MOTION_FIELDS, "result": result,
            # the gyoji: a honbasho's names its bout's; any other replay gets a training one (gyoji.training_meta)
            "meta": gyoji.training_meta(meta or {}, zlib.crc32(frames[0].tobytes()) + len(frames) if len(frames) else 0),
            "props": [env.wrestlers[i].p for i in (_default_props(env) if props is None else props)],
            # a training stage's episode (props None), not a bout: the viewer puts its wrestlers
            # in training mawashi (style.gd mawashi_kind)
            "training": props is None}
    # the finish the episode's ending was named from (kimarite.classify's latest: {winner, t, features};
    # the viewer's ending chart evaluates data/bout_endings.json on it, a bout's "end" from meta "how")
    fin = getattr(getattr(env, "finish", None), "last", None)
    if fin is not None:
        data["finish"] = {**fin, "features": _jsonable(fin["features"])}
    # outside pushes: {t0, t1 (None = still pushing at the end), body, force (N,
    # world), at (point in the body's frame)}; drawn as arrows by the viewer.
    # One past bruise_force also has hit (where it meets the skin, body frame)
    # and bruise (0..1, as for impacts), for a bruise there
    pushes = getattr(env, "push_log", None)
    if pushes:
        data["pushes"] = [{"t0": e["t0"], "t1": e["t1"], "body": e["body"], "force": _pos(e["force"]),
                           "at": _pos(e["at"]),
                           **({"hit": _pos(e["hit"]), "bruise": e["bruise"]} if "hit" in e else {})}
                          for e in pushes]
    # a training assist holding the wrestler's hips up (Locomotion's training
    # wheels): {body (the pelvis), level (per frame, 0..1)}; only if it was on
    assist = getattr(env, "assist_log", None)
    if assist and len(assist) == len(frames) and max(assist) > 0.0:
        data["assist"] = {"body": int(env.me.b["pelvis"]) - 1, "level": assist}
    # the stage driving the wrestler: a lead-in (Locomotion's walking start: the
    # step generator walks them before the policy takes over) or a hand-hold that
    # takes over part of the policy's action (Stage.shape_action, e.g. crouch_walk's
    # posture): {body (the head), level (per frame, 1 under a lead-in, else the
    # share the hand-hold took over, 0..1)}; only if there was any
    control = list(getattr(env, "control_log", None) or [])
    steer = getattr(env, "steer_log", None) or []
    if control and len(steer) == len(control):
        control = [max(float(c), float(s)) for c, s in zip(control, steer)]
    if control and len(control) == len(frames) and max(control) > 0:
        data["control"] = {"body": int(env.me.b["head"]) - 1, "level": control}
    # a stage asking for a hip height (crouch_walk), for the viewer's hoop
    # (godot_viewer/height_hoop.gd): {body (the pelvis), y (per frame, the asked-for
    # pelvis height in m, -1 = none), sigma (m, the reward's error scale), and if the
    # stage cuts episodes off for it: gap (m off the asked-for height) and grace (s
    # spent past it, in one go, that ends the episode)
    hlog = getattr(env, "height_log", None)
    if hlog and len(hlog) == len(frames) and any(h is not None for h in hlog):
        w = env.me
        ph = pelvis_height(w.k, w.mods)
        sigma = getattr(env.stage, "height_sigma", 0.06) * ph
        data["height_goal"] = {"body": int(w.b["pelvis"]) - 1, "y": [-1 if h is None else h for h in hlog],
                               "sigma": round(float(sigma), 4)}
        if getattr(env.stage, "off_gap", None) is not None and np.isfinite(env.stage.off_grace):
            data["height_goal"].update(gap=round(float(env.stage.off_gap * ph), 4),
                                       grace=float(env.stage.off_grace))
    # a stage with a speed readout (Stage.speed_readout: run), for the viewer's m/s over the head
    # (godot_viewer/speed_readout.gd): {body (the head), speed (per frame, [asked, actual] planar
    # m/s of the hips, null while nothing is asked)}
    slog = getattr(env, "speed_log", None)
    if slog and len(slog) == len(frames) and any(x is not None for x in slog):
        data["speed"] = {"body": int(env.me.b["head"]) - 1, "speed": slog}
    # a stage pressing the hips straight down (crouch_walk's press_down), for the
    # viewer's overhead push icon: {body (the head, where the icon sits), force (per
    # frame, N)}; only if it pressed at all
    plog = getattr(env, "press_log", None)
    if plog and len(plog) == len(frames) and max(plog) > 0.0:
        data["press"] = {"body": int(env.me.b["head"]) - 1, "force": plog}
    # the stage's velocity hint (the goto rungs' hand-hold: what it writes into A's
    # velocity command), for the viewer's ground arrow (godot_viewer/hint_arrow.gd):
    # {body (the pelvis), full (m/s: the hint at full hand-hold, drawn solid), vel (per frame, world m/s in Godot axes [x, z],
    # null = none)}; only if there was any
    hint = getattr(env, "hint_log", None)
    if hint and len(hint) == len(frames) and any(v is not None for v in hint):
        w = env.me
        data["hint"] = {"body": int(w.b["pelvis"]) - 1,
                        "full": float(getattr(env.stage, "hh_speed", 0.35)),
                        "vel": [None if v is None else [v[0], round(-v[1], 4)] for v in hint]}
    # a spot to reach that moves (goto_opponent's hand-hold goal, following them),
    # for the viewer's O-and-arrow ground target: {at (per frame, world [x, z] in
    # Godot axes, null = none)}; only if there was any. (A fixed one is "target".)
    glog = getattr(env, "goal_log", None)
    if glog and len(glog) == len(frames) and any(g is not None for g in glog):
        data["goal"] = {"at": [None if g is None else [g[0], round(-g[1], 4)] for g in glog]}
    # a no-progress ending (goto_facing's stall), for the viewer's floor ring
    # (godot_viewer/stall_ring.gd): {body (the pelvis), level (per frame, 0..1, 1 =
    # the episode ends; null = none), ok_dist (m: hips this near the target's "at"
    # are close enough, the ring turns green)}; only if the stage has one
    slog = getattr(env, "stall_log", None)
    if slog and len(slog) == len(frames) and any(s is not None for s in slog):
        w = env.me
        data["stall"] = {"body": int(w.b["pelvis"]) - 1, "level": slog,
                         "ok_dist": float(getattr(env.stage, "ok_dist", 0.0))}
    # the spot the stage wants the wrestler to reach, for the viewer's O-and-arrow
    # marker: {at (world, on the clay)} for a goal; for the velocity-tracking walk
    # stages also vel (commanded world m/s), follow (the body index it tracks)
    # and lead (s): the marker stays vel * lead ahead of that body on the clay;
    # kick (world m/s) is the velocity a moving start gave that body, if any
    target = getattr(env.stage, "target", None)
    if target is not None:
        at = target["at"]
        data["target"] = {"at": _pos([at[0], at[1], 0.0])}
        # a facing command (goto_facing's face_yaw) as a point to look at: look,
        # FACE_POST m past the spot that way, on the clay (the viewer stands the
        # gyoji with their head over it, and a star there)
        if "face_yaw" in target:
            yaw = float(target["face_yaw"])
            data["target"]["look"] = _pos([at[0] + FACE_POST * np.cos(yaw), at[1] + FACE_POST * np.sin(yaw), 0.0])
        if "vel" in target:
            vel = target["vel"]
            data["target"].update(vel=_pos([vel[0], vel[1], 0.0]), lead=TARGET_LEAD,
                                  follow=int(target["follow"]) - 1)
            # (a recorded lead-in shows how the hips got moving: no kick icon then)
            if "kick" in target and "control" not in data:
                kick = target["kick"]
                data["target"]["kick"] = _pos([kick[0], kick[1], 0.0])
    # a strategy drill's helpers (Drills.help_row / help_meta), for the viewer's helper marks
    # (godot_viewer/drill_help.gd): {helped (any help acted: the verdict's thumbs), type, b_head,
    # knees (B's head and shin bodies), b_weight (N), rows (per frame, null or {sticky [l, r]
    # (0 none, 1 latched or moved by the sticky belt, 2 held past where it would have torn),
    # belt [l, r] (Godot axes: the belt's surface under each sticky hold's anchor, or null), lift (N up on B), beat [drive_l, drive_r, spot_l, spot_r] (spots in Godot axes), brace [armed share, push / its cap, (while pushing: the way it pushes, Godot [x, z])], weak (the share of strength B gave, 0..1; 1 in replays before 2026-12-16),
    # carry [carried, lift_share, my raw own share, assist share] on lift episodes' frames (and the carry rung's, with
    # kg [kg I bear, drop clock 0..1] and bal [k, pair xcom, my xcom, soles' hull..., Godot [x, z] pairs]: Carry.help_row), pull [hand_l, hand_r
    # (each null or [my pull toward me N, the pull assist's N, the hold's anchor (Godot axes)]), dir (B -> me, Godot
    # [x, z]), yank 0..1, fresh pulls so far] on pull-slot frames while a hand holds them}), a_head (A's head body),
    # strength (B's muscles' share, the `strength` dial, when under 1), charge (dodge: from, dir, a_start (Godot [x, z]), aim (m beside A), kind, speed (Drills.help_meta))}; only from a drill
    hmeta = env.stage.help_meta(env)
    if hmeta is not None:
        xz = lambda v: [round(float(v[0]), 4), round(float(-v[1]), 4)]   # noqa: E731
        hd = {**hmeta, "b_head": hmeta["b_head"] - 1, "a_head": hmeta["a_head"] - 1,
              **({"b_pelvis": hmeta["b_pelvis"] - 1} if "b_pelvis" in hmeta else {}), "knees": [k - 1 for k in hmeta["knees"]]}
        if isinstance(hmeta.get("carry"), dict) and "goal" in hmeta["carry"]:
            hd["carry"] = {**hmeta["carry"], "goal": xz(hmeta["carry"]["goal"])}
        if "charge" in hmeta:
            ch = hmeta["charge"]
            hd["charge"] = {"from": xz(ch["from"]), "dir": xz(ch["dir"]), "a_start": xz(ch["a_start"]), "aim": ch["aim"],
                            **{k: ch[k] for k in ("kind", "speed") if k in ch}}
        hlog = getattr(env, "help_log", None) or []
        if len(hlog) == len(frames) and any(r is not None for r in hlog):
            rows = []
            for r in hlog:
                if r is not None and "beat" in r:
                    b = r["beat"]
                    r = {**r, "beat": [b[0], b[1], _pos(b[2]), _pos(b[3])]}
                if r is not None and len(r.get("brace", ())) == 4:
                    b = r["brace"]
                    r = {**r, "brace": [b[0], b[1], *xz(b[2:])]}
                if r is not None and "belt" in r:
                    r = {**r, "belt": [None if p is None else _pos(p) for p in r["belt"]]}
                if r is not None and "legs" in r:     # (carry: [kg, world xyz] -> [kg, Godot xyz])
                    r = {**r, "legs": [r["legs"][0], *_pos(r["legs"][1:])]}
                if r is not None and "bal" in r:      # (carry: [k, then world xy pairs] -> Godot [x, z] pairs)
                    b = r["bal"]
                    r = {**r, "bal": [b[0]] + [v if i % 2 == 0 else round(-v, 4) for i, v in enumerate(b[1:])]}
                if r is not None and "pull" in r:
                    q = r["pull"]
                    r = {**r, "pull": [None if h is None else [h[0], h[1], *[_pos(v) for v in h[2:]]] for h in q[:2]]
                         + [xz(q[2]), q[3], q[4]]}
                rows.append(r)
            hd["rows"] = rows
        data["drill_help"] = hd
    # where each wrestler's hands, feet and head are asked to be (Wrestler.reach_ghosts: the
    # action's targets plus the gait's, before the slew), for the viewer's reach ghosts
    # (reach_ghosts.gd): [{prefix, rows (per frame, flat, Godot axes: hand_l, hand_r, foot_l,
    # foot_r centres (0-11), foot_l, foot_r quaternions (12-19), each limb's effort 0..1 (20-23:
    # the line's width), then the head: centre (24-26), quaternion (27-30, its +x the asked
    # gaze), effort (31); replays before 2026-12-01 stop at 24)}]
    rlog = getattr(env, "reach_log", None)
    if rlog and all(len(r) == len(frames) for r in rlog):
        reach = []
        for w, rows in zip(env.wrestlers, rlog):
            out = []
            for r in rows:
                at = np.asarray(r[:15]).reshape(5, 3)
                qs = np.asarray(r[15:27]).reshape(3, 4)
                eff = [round(float(x), 2) for x in r[27:32]]
                out.append([round(x, 3) for p in at[:4] for x in _pos(p)] + [x for q in qs[:2] for x in _quat(q)]
                           + eff[:4] + [round(x, 3) for x in _pos(at[4])] + _quat(qs[2]) + eff[4:])
            reach.append({"prefix": w.p, "rows": out})
        data["reach"] = reach
    # a multi-expert policy's gate (sumo/moe_policy.py), for the viewer's gate band and dial
    # (gate_band.gd, gate_dial.gd): [{prefix, rows (per frame: the E weights, summing to 1, on the
    # step that led to it; null where no multi-expert policy drove that wrestler)}], only wrestlers
    # that have any; from 2026-12-12
    glog = getattr(env, "gate_log", None)
    if glog and all(len(g) == len(frames) for g in glog):
        gate = [{"prefix": w.p, "rows": rows} for w, rows in zip(env.wrestlers, glog)
                if any(r is not None for r in rows)]
        if gate:
            data["gate"] = gate
    train = _train_log(env, len(frames), values)
    if train:
        data["train"] = train
    # the measurements' own signals (sumo/measure.py), per wrestler: "limit" joints
    # driven past their stop (injuries.JointLoads.log), "head" head jolts (SumoEnv._note_head)
    jl = getattr(env, "joint_loads", None)
    hl = getattr(env, "head_log", None)
    if jl is not None or hl is not None:
        data["signals"] = {**({"limit": [list(x) for x in jl.log]} if jl is not None else {}),
                           **({"head": [list(x) for x in hl]} if hl is not None else {})}
    return data


def _jsonable(d: dict) -> dict:
    """A features dict with numpy scalars made plain."""
    out = {}
    for k, v in d.items():
        out[k] = v.item() if hasattr(v, "item") else v
    return out
