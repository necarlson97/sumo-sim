"""Left-right mirror maps for observations and actions (symmetry training).

The world mirrored in the wrestler's own sagittal plane (heading frame y -> -y)
is just as valid a situation as the original, and the right response to it is
the mirrored action. `OBS` and `ACT` are those maps, each a signed permutation:
mirror(x)[k] = sign[k] * x[perm[k]]. Both are their own inverse.

What flips, and how (body faces +x, left is +y, z up):
  * heading-frame points and velocities: y negates
  * angular velocities (pseudovectors): x and z negate, y stays
  * paired things (hands, feet, grips, per-side joints): swap left and right
  * joints: swap _l / _r; a centre joint about x or z (lateral bend, twist)
    negates. The per-side axes are already built mirrored (JointSpec.mirror),
    so paired joints swap without a sign change (see joint_map)
  * actions: already "outward" for the hands and feet, so mostly swaps; the
    head's sideways target, twist, gaze yaw and the walk command's left / turn
    negate
  * the gait clock: the left foot swings at phase 0, the right half a stride
    later, so the mirror is a half-stride shift: (sin, cos) -> (-sin, -cos)
  * handedness (+1 right-handed, -1 left-handed): negates. A left-hander is the
    mirror image of a right-hander, so a mirror-consistent policy can still
    favour one side, keyed on this input.

The layout here must follow SumoEnv.observe; scripts/check_mirror.py tests it
against the simulation. No torch import at module level (env workers use it).
"""
from __future__ import annotations

import numpy as np

from .athlete import TRAIT_FIELDS
from .body import EFFECTORS, joint_list
from .env import (LATE_OBS, STRAT_K, ACTOR_OBS_DIM, CMD_DIM, CMD_MAIN, GRIP_OBS, HELD_OBS, MOD_FIELDS, OBS_DIM, OPP_DIM,
                  OPP_BODY_OBS, OPP_PRIV_OBS, OPP_SEGMENTS, REACH_CLASSES, REACH_HAND, SELF_DIM, block_slices)
from .stages import C_CLOCK, C_FACE, C_GAZE, C_GOAL, C_VEL
from .wrestler import (A_EFFORT, A_FOOT, A_GAIT, A_GAZE, A_GRIP, A_HEIGHT, A_PELVIS, A_ROLL, A_SWIVEL, A_TARGETS,
                       A_TWIST, N_ACTIONS)

M3 = np.diag([1.0, -1.0, 1.0])                 # the reflection itself (y -> -y)


def partner(name: str) -> str:
    """hand_l <-> hand_r, knee_l <-> knee_r; centre parts map to themselves."""
    if name.endswith("_l"):
        return name[:-2] + "_r"
    if name.endswith("_r"):
        return name[:-2] + "_l"
    return name


EFF_PERM = [EFFECTORS.index(partner(e)) for e in EFFECTORS]


class SignedPerm:
    """mirror(x)[..., k] = sign[k] * x[..., perm[k]]. Works on numpy arrays and
    torch tensors. `labels[k]` names entry k (for reports)."""

    def __init__(self, perm, sign, labels=None):
        self.perm = np.asarray(perm, dtype=int)
        self.sign = np.asarray(sign, dtype=float)
        self.labels = list(labels) if labels is not None else [str(k) for k in range(len(self.perm))]
        assert self.perm.shape == self.sign.shape == (len(self.labels),)
        assert sorted(self.perm) == list(range(len(self.perm))), "not a permutation"
        self._tcache = {}

    def __len__(self):
        return len(self.perm)

    def __call__(self, x):
        if isinstance(x, np.ndarray):
            return (x[..., self.perm] * self.sign).astype(x.dtype, copy=False)
        key = (x.device, x.dtype)        # a torch tensor
        if key not in self._tcache:
            import torch
            self._tcache[key] = (torch.as_tensor(self.perm, device=x.device),
                                 torch.as_tensor(self.sign, dtype=x.dtype, device=x.device))
        perm, sign = self._tcache[key]
        return x[..., perm] * sign

    def __getstate__(self):
        return {**self.__dict__, "_tcache": {}}

    def is_involution(self) -> bool:
        x = np.arange(1, len(self) + 1, dtype=float)
        return bool(np.allclose(self(self(x)), x))


class _Builder:
    def __init__(self):
        self.perm, self.sign, self.labels = [], [], []

    def add(self, label, perm, sign, names=None):
        off = len(self.perm)
        self.perm += [off + int(p) for p in perm]
        self.sign += [float(s) for s in sign]
        self.labels += [f"{label}[{n}]" for n in (names or range(len(perm)))]

    def same(self, label, n=1):
        self.add(label, range(n), [1.0] * n)

    def vec(self, label, n=3):         # heading-frame vector: y negates
        self.add(label, range(n), [1.0, -1.0, 1.0][:n], "xyz"[:n])

    def pseudo(self, label):           # angular velocity
        self.add(label, range(3), [-1.0, 1.0, -1.0], "xyz")

    def pair(self, label):             # (left, right)
        self.add(label, [1, 0], [1.0, 1.0], "lr")

    def effectors(self, label):        # 5 heading-frame points (EFFECTORS order)
        self.add(label, [3 * EFF_PERM[e] + c for e in range(5) for c in range(3)],
                 [(-1.0 if c == 1 else 1.0) for e in range(5) for c in range(3)],
                 [f"{e}.{c}" for e in EFFECTORS for c in "xyz"])

    def signed(self, label, sp: "SignedPerm", unsigned=False):
        self.add(label, sp.perm, np.abs(sp.sign) if unsigned else sp.sign, sp.labels)

    def build(self) -> SignedPerm:
        return SignedPerm(self.perm, self.sign, self.labels)


def _axis(spec, side: float) -> np.ndarray:
    a = np.array(spec.axis, dtype=float)
    return -a if (spec.mirror and side < 0) else a


def joint_map() -> SignedPerm:
    """Joint angles (qpos order). A rotation by q about axis n, mirrored, is a
    rotation by q about -M n (an axis is a pseudovector), so the partner joint
    with axis a' reads q * a'.(-M n)."""
    jl = joint_list()
    idx = {n: i for i, (n, _, _) in enumerate(jl)}
    perm, sign = [], []
    for name, spec, side in jl:
        src = idx[partner(name)]
        _, s_spec, s_side = jl[src]
        perm.append(src)
        sign.append(float(np.round(_axis(spec, side) @ (-M3 @ _axis(s_spec, s_side)))))
    return SignedPerm(perm, sign, [n for n, _, _ in jl])


JOINTS = joint_map()
N_JOINTS = len(JOINTS)


def _action_map() -> SignedPerm:
    perm, sign = list(range(N_ACTIONS)), [1.0] * N_ACTIONS
    labels = [""] * N_ACTIONS
    t0 = A_TARGETS.start
    for e in range(5):
        for c in range(3):
            perm[t0 + 3 * e + c] = t0 + 3 * EFF_PERM[e] + c
            # hands / feet: y is already "outward"; the head's y is plain left
            sign[t0 + 3 * e + c] = -1.0 if (EFFECTORS[e] == "head" and c == 1) else 1.0
            labels[t0 + 3 * e + c] = f"target.{EFFECTORS[e]}.{'xyz'[c]}"
    for e in range(5):
        perm[A_EFFORT.start + e] = A_EFFORT.start + EFF_PERM[e]
        labels[A_EFFORT.start + e] = f"effort.{EFFECTORS[e]}"
    perm[A_GRIP.start], perm[A_GRIP.start + 1] = A_GRIP.start + 1, A_GRIP.start
    labels[A_GRIP.start], labels[A_GRIP.start + 1] = "grip.l", "grip.r"
    sign[A_TWIST], labels[A_TWIST] = -1.0, "twist"                 # about z
    sign[A_GAZE.start] = -1.0                                      # yaw; pitch stays
    labels[A_GAZE.start], labels[A_GAZE.start + 1] = "gaze.yaw", "gaze.pitch"
    for k in range(3):                                             # (yaw, pitch, roll), already toes-out
        perm[A_FOOT[0].start + k], perm[A_FOOT[1].start + k] = A_FOOT[1].start + k, A_FOOT[0].start + k
        labels[A_FOOT[0].start + k] = f"foot_l.{('yaw', 'pitch', 'roll')[k]}"
        labels[A_FOOT[1].start + k] = f"foot_r.{('yaw', 'pitch', 'roll')[k]}"
    labels[A_PELVIS] = "pelvis_pitch"
    sign[A_GAIT.start + 1] = sign[A_GAIT.start + 2] = -1.0          # left, turn
    labels[A_GAIT] = ["walk.fwd", "walk.left", "walk.turn"]
    labels[A_HEIGHT] = "walk.height"                               # (no side: kept, sign +)
    sign[A_ROLL], labels[A_ROLL] = -1.0, "pelvis_roll"            # about x: the other hip up
    perm[A_SWIVEL.start], perm[A_SWIVEL.start + 1] = A_SWIVEL.start + 1, A_SWIVEL.start   # (each + already out)
    labels[A_SWIVEL.start], labels[A_SWIVEL.start + 1] = "swivel.l", "swivel.r"
    return SignedPerm(perm, sign, labels)


ACT = _action_map()
ACT_PRE_GAIT = SignedPerm(ACT.perm[:A_GAIT.start], ACT.sign[:A_GAIT.start], ACT.labels[:A_GAIT.start])


def _cmd_map() -> SignedPerm:
    b = _Builder()
    assert (C_VEL.start, C_GOAL.start, C_FACE.start, C_GAZE.start) == (0, 2, 5, 8)
    b.vec("cmd.vel", 2)                                            # forward, left
    b.add("cmd.goal", [0, 1, 2], [1, -1, 1], ["x", "y", "valid"])
    b.add("cmd.face", [0, 1, 2], [1, -1, 1], ["cos", "sin", "valid"])
    b.add("cmd.gaze", [0, 1, 2, 3], [1, -1, 1, 1], ["x", "y", "z", "valid"])
    assert len(b.perm) == CMD_MAIN == C_CLOCK.start
    b.add("cmd.clock", [0, 1], [-1, -1], ["sin", "cos"])           # half a stride on
    assert len(b.perm) == CMD_DIM == C_CLOCK.stop
    return b.build()


CMD = _cmd_map()


def _obs_map() -> SignedPerm:
    b = _Builder()
    # --- self (SumoEnv.observe, `parts` in order)
    b.same("height")
    b.vec("gravity_in_pelvis")
    b.vec("root_vel")
    b.pseudo("root_angvel")
    b.signed("q", JOINTS)
    b.signed("qd", JOINTS)
    b.effectors("eff_pos")
    b.effectors("eff_vel")
    b.effectors("target_err")
    b.vec("com")
    b.vec("com_vel")
    b.pair("foot_contact")
    b.vec("support")
    b.vec("chest_fwd")
    b.vec("head_fwd")
    b.same("body_stamina")
    b.signed("joint_stamina", JOINTS, unsigned=True)
    b.pair("grip_stamina")
    b.pair("grip_active")
    b.pair("grip_cmd")
    b.signed("last_action", ACT_PRE_GAIT)
    b.vec("ring_centre", 2)
    b.same("edge_dist")
    b.add("walk_cmd", [0, 1, 2], [1, -1, -1], ["fwd", "left", "turn"])
    b.add("gait", [0, 1, 2], [-1, -1, 1], ["sin", "cos", "engaged"])  # half a stride on
    assert len(b.perm) == SELF_DIM, (len(b.perm), SELF_DIM)
    # --- opponent
    b.same("opp.present")
    b.vec("opp.pos")
    b.vec("opp.vel")
    b.vec("opp.facing", 2)
    b.vec("opp.gravity_in_pelvis")
    b.effectors("opp.eff_pos")
    b.vec("opp.com")
    b.vec("opp.com_vel")
    b.same("opp.edge_dist")
    b.pair("opp.holding_me")
    b.same("opp.body_stamina")
    assert len(b.perm) == SELF_DIM + OPP_DIM
    assert len(b.perm) == block_slices()["cmd"].start
    b.signed("", CMD)
    b.same("time_left")
    b.same("body", 2 + len(MOD_FIELDS) + 2)       # sizes and trait modifiers (no sides yet)
    b.add("handedness", [0, 1], [-1, -1], ["own", "opp"])
    b.same("traits", len(TRAIT_FIELDS))           # body-shape / muscle traits, no sides
    b.same("height_cmd", 2)                       # hip height asked for, valid
    b.pair("foot_load")                           # balance sensing (env FOOT_OBS)
    b.add("foot_cop", [2, 3, 0, 1], [1, -1, 1, -1], ["l.x", "l.y", "r.x", "r.y"])
    b.vec("capture_point", 2)
    b.vec("capture_minus_cop", 2)
    # --- touch (env TOUCH_OBS)
    b.pair("opp.foot_load")
    b.add("opp.foot_cop", [2, 3, 0, 1], [1, -1, 1, -1], ["l.x", "l.y", "r.x", "r.y"])
    b.vec("opp.capture_point", 2)
    b.vec("opp.capture_minus_cop", 2)
    b.pseudo("opp.angvel")
    b.effectors("opp.eff_vel")
    # per hand: on them / on a mawashi, then a point in a pelvis frame (y negates)
    b.add("grip", [GRIP_OBS + k for k in range(GRIP_OBS)] + list(range(GRIP_OBS)),
          [1, 1, 1, -1, 1] * 2, [f"{h}.{n}" for h in "lr" for n in ("on", "mawashi", "x", "y", "z")])
    b.add("held", [HELD_OBS + k for k in range(HELD_OBS)] + list(range(HELD_OBS)),
          [1, 1, -1, 1] * 2, [f"{h}.{n}" for h in "lr" for n in ("mawashi", "x", "y", "z")])
    b.vec("feel.trunk")
    b.vec("feel.limbs")
    b.same("strategy", STRAT_K)                   # z: a strategy has no side (docs/strategies.md)
    b.same("late_traits", LATE_OBS)               # dependent-effect modifiers; arms are dominant / off, no sides
    b.add("beat", [0, 1], [-1, -1], ["sin", "cos"])   # strike's: left hand in while sin > 0, so the mirror is half a beat on
    b.same("opp_body", OPP_BODY_OBS)              # their public modifiers; arms are dominant / off, no sides
    # reach (env REACH_OBS), per hand: vector to their nearest surface (heading frame, y negates),
    # its class, the held class (classes have no sides)
    names = ["x", "y", "z"] + [f"near.{c}" for c in REACH_CLASSES] + [f"held.{c}" for c in REACH_CLASSES[1:]]
    b.add("reach", [REACH_HAND + k for k in range(REACH_HAND)] + list(range(REACH_HAND)),
          ([1, -1, 1] + [1] * (REACH_HAND - 3)) * 2, [f"{h}.{n}" for h in "lr" for n in names])
    # opp_segs (env OPP_SEG_OBS): their segments' points, then velocities, heading frame; _l <-> _r
    seg_perm = [OPP_SEGMENTS.index(partner(s)) for s in OPP_SEGMENTS]
    for who in ("opp_segs", "self_segs"):                         # self_segs (env SELF_SEG_OBS): the same, mine
        for what in ("pos", "vel"):
            b.add(f"{who}.{what}", [3 * seg_perm[k] + c for k in range(len(OPP_SEGMENTS)) for c in range(3)],
                  [(-1.0 if c == 1 else 1.0) for _ in OPP_SEGMENTS for c in range(3)],
                  [f"{s}.{c}" for s in OPP_SEGMENTS for c in "xyz"])
    if "pose" in block_slices():                  # pose (env POSE_OBS, sumo/choreo.py): the action's mirror, masks l <-> r
        from .choreo import GROUP_NAMES, LOOKAHEAD, N_GROUPS, N_POSE, POSE_DIMS, mirror_pose_obs_perm
        perm, sign = mirror_pose_obs_perm()
        names = [f"{s}.{n}" for s in LOOKAHEAD
                 for n in [ACT.labels[int(a)] for a in POSE_DIMS] + [f"care.{g}" for g in GROUP_NAMES]]
        assert len(names) == len(LOOKAHEAD) * (N_POSE + N_GROUPS)
        b.add("pose", perm, sign, names)
    assert len(b.perm) == ACTOR_OBS_DIM, (len(b.perm), ACTOR_OBS_DIM)
    b.vec("priv.push_force")                      # critic only (env PRIV_OBS)
    b.vec("priv.push_point")
    b.same("priv.push_left")
    b.same("priv.push_on")
    b.same("priv.hidden_errors", len(MOD_FIELDS))
    b.same("priv.opp_priv", OPP_PRIV_OBS)         # their private modifiers, no sides
    assert len(b.perm) == OBS_DIM, (len(b.perm), OBS_DIM)
    return b.build()


OBS = _obs_map()
assert OBS.is_involution() and ACT.is_involution() and JOINTS.is_involution()


def symmetrize_rms(rms):
    """Make VecNormalize's running stats mirror-symmetric in place (the mixture of
    the stats and their mirror image), so normalizing commutes with mirroring:
    norm(OBS(x)) == OBS(norm(x)), and the mirror loss can work on normalized
    observations directly."""
    m2 = OBS(rms.mean)
    v2 = rms.var[OBS.perm]
    mean = 0.5 * (rms.mean + m2)
    rms.var = 0.5 * (rms.var + v2) + 0.25 * (rms.mean - m2) ** 2
    rms.mean = mean
    return rms
