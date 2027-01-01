"""Procedural MJCF for the capsule/sphere rikishi and the dohyo scene.

Body tree (per wrestler, prefix "a_" / "b_"):

  pelvis (free joint, "waist root")
  +-- abdomen        [lumbar_flex, lumbar_lat, lumbar_twist]
  |   +-- chest      [thoracic_flex, thoracic_lat]
  |       +-- head   [neck_flex, neck_lat, neck_twist]
  |       +-- upper_arm_{l,r} [shoulder_flex, shoulder_abd, shoulder_rot]
  |           +-- forearm_{l,r} [elbow]        (hand sphere lives here)
  +-- thigh_{l,r}    [hip_flex, hip_abd, hip_rot]
      +-- shin_{l,r} [knee]
          +-- foot_{l,r} [ankle_flex, ankle_inv]  (box sole)

All bodies are axis-aligned with the pelvis in the neutral pose, facing +x.
Dimensions are given for a 1.80 m figure and scaled by BodyConfig.height.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

import numpy as np

from . import body_density, dohyo, girdle, limb_shape
from .athlete import Athlete, Modifiers, joint_range
from .config import ARM, LEG, NECK, SPINE, BodyConfig, JointSpec, SimConfig

# Mass fractions (de Leva 1996, trunk shifted slightly toward the belly).
MASS_FRAC = {
    "pelvis": 0.13, "abdomen": 0.16, "chest": 0.16, "head": 0.069,
    "upper_arm": 0.027, "forearm": 0.016, "hand": 0.006,
    "thigh": 0.14, "shin": 0.043, "foot": 0.0137,
}
_total = MASS_FRAC["pelvis"] + MASS_FRAC["abdomen"] + MASS_FRAC["chest"] + MASS_FRAC["head"] + 2 * (
    MASS_FRAC["upper_arm"] + MASS_FRAC["forearm"] + MASS_FRAC["hand"]
    + MASS_FRAC["thigh"] + MASS_FRAC["shin"] + MASS_FRAC["foot"])
MASS_FRAC = {k: v / _total for k, v in MASS_FRAC.items()}

# Per-segment radius multipliers (on the base dimensions below) for the leanest and
# the most massive rikishi; a body with `build` in [0, 1] interpolates between them.
# Heavy wrestlers carry their extra mass in the belly, hips and thighs, so those
# grow most; forearms, shins and feet barely change. Spacing keys move the
# shoulders / hips apart so thicker limbs don't start inside the trunk.
# The default body (uniform girth 1.25) sits close to build ~0.3.
BUILD_LEAN = {
    "mawashi": 1.05, "abdomen": 1.00, "chest": 1.10, "upper_arm": 1.10, "forearm": 1.05,
    "thigh": 1.05, "shin": 1.05, "foot": 1.10, "shoulder_spacing": 1.10, "hip_spacing": 1.05,
}
BUILD_MASSIVE = {
    "mawashi": 1.80, "abdomen": 2.00, "chest": 1.65, "upper_arm": 1.55, "forearm": 1.30,
    "thigh": 1.70, "shin": 1.35, "foot": 1.25, "shoulder_spacing": 1.65, "hip_spacing": 1.45,
}
BELLY_FORWARD = 0.8    # share of the abdomen's extra radius that pushes the belly forward


def segment_girth(cfg: BodyConfig) -> dict[str, float]:
    """Radius multiplier per segment (before the height scale)."""
    if cfg.build is None:
        return dict.fromkeys(BUILD_LEAN, cfg.girth)
    t = float(np.clip(cfg.build, 0.0, 1.0))
    return {key: (1 - t) * BUILD_LEAN[key] + t * BUILD_MASSIVE[key] for key in BUILD_LEAN}


# The belt cloth (2026-12-15): the mawashi collider is the hips' flesh (the girth model's belt capsule) plus
# BELT_CLOTH of cloth wrapped over it, added after the girth solve (no mass: the pelvis' mass is spread over it as
# before). With the girth model the belt had shrunk more than the belly (median 18.6 -> 16.4 cm radius, belly 21.8 ->
# 19.3), so the belly stood 1-3 cm proud of its front and the belt hid from the front and low angles (open to a hand
# 24-46% of its surface vs 33-59% before; docs/body_audit.md). (2026-12-15: 2 cm cost the drills 13-15 points untrained.)
BELT_CLOTH = 0.01      # m


PELVIS_HEIGHT = 0.98   # m, waist root above ground in neutral stance (for 1.80 m)
LEG_SEGMENTS = 0.85    # m, thigh + shin of that, the part Leggy lengthens


# Leggy's longer legs (and Low Centre's stumpy shorter ones) don't change the wrestler's height (2026-12-15,
# docs/body_audit.md): every other length shrinks (grows) by the same share, so the trait is a proportion and the
# stated height holds (before: the legs added 0.85 k (leg - 1) to it, +4 cm for Leggy, -10 cm for the stumpy dependent)
MODEL_HEIGHT = PELVIS_HEIGHT + 0.81   # m, sole to crown for 1.80 m: the waist root, then trunk, neck and the head's top


def length_scale(height: float, mods: Modifiers | None = None) -> float:
    """The body's length scale k (1 for 1.80 m), less the legs' trait's share of the height."""
    k = height / 1.80
    leg = mods.leg_length if mods else 1.0
    if leg != 1.0:
        k *= MODEL_HEIGHT / (MODEL_HEIGHT + LEG_SEGMENTS * (leg - 1.0))
    return k


def pelvis_height(k: float, mods: Modifiers | None = None) -> float:
    """Waist root height in the neutral stance, for length scale k."""
    leg = mods.leg_length if mods else 1.0
    return k * (PELVIS_HEIGHT + LEG_SEGMENTS * (leg - 1.0))


SIDES = (("l", 1.0), ("r", -1.0))

# End effectors the policy places targets for, in this order everywhere.
EFFECTORS = ("hand_l", "hand_r", "foot_l", "foot_r", "head")


def joint_list() -> list[tuple[str, JointSpec, float]]:
    """Every actuated joint as (suffix name, spec, side sign), in qpos order."""
    out = [(j.name, j, 1.0) for j in SPINE]
    out += [(j.name, j, 1.0) for j in NECK]
    for side, s in SIDES:
        out += [(f"{j.name}_{side}", j, s) for j in ARM]
    for side, s in SIDES:
        out += [(f"{j.name}_{side}", j, s) for j in LEG]
    return out


# A lab prototype, off everywhere (scripts/toe_lab.py sets it before building): the foot split at the ball into a rear
# foot (heel to the metatarsal heads) and the toes, on a passive hinge (a spring to flat and a damper, no motor, not in
# joint_list: observations, actions, muscles and the mirror map unchanged). The box sole can only stand heel-up on its
# front edge, with no ankle authority; a person comes up onto the balls of the feet to crouch low and upright
# (shikiri, sonkyo, the tachiai drive). None: the box sole. Else a dict: "ball" (the hinge's share of the sole's length
# from the heel, 0.73), "range" (toe flexion, extension rad), "k" (spring, N m/rad per kg of body), "c" (damping,
# N m s/rad per kg), "toe_mass" (the toes' share of the foot's mass).
TOES: dict | None = None
TOE_DEFAULTS = {"ball": 0.73, "range": (-0.6, 1.2), "k": 0.2, "c": 0.02, "toe_mass": 0.15}


def _foot_xml(p: str, side: str, k: float, sg: dict, mass: float, body_kg: float, foot_fr: str, col: str) -> list[str]:
    """The split foot (TOES): the rear foot's box, then the toes' body on the hinge at the ball, under the foot body.
    The sole's outline and bottom are the box sole's, so a flat foot stands exactly where it did."""
    t = {**TOE_DEFAULTS, **TOES}
    x0, x1 = -0.08 * k, 0.18 * k                 # the box sole's heel and toe (ankle at x 0)
    xb = x0 + t["ball"] * (x1 - x0)              # the ball: the hinge
    zb, hz = -0.08 * k, 0.035 * k                # the sole's bottom; the rear foot's half height
    hy = 0.055 * sg["foot"]
    tz = 0.6 * hz                                # the toes a little thinner
    M = (mass * (1.0 - t["toe_mass"]), mass * t["toe_mass"])
    return [f'<geom name="{p}foot_{side}" class="sole" type="box" pos="{_v(0.5 * (x0 + xb), 0, zb + hz)}" '
            f'size="{_v(0.5 * (xb - x0), hy, hz)}" mass="{M[0]:.4g}" {foot_fr} rgba="{col}"/>',
            f'<body name="{p}toe_{side}" pos="{_v(xb, 0, zb + tz)}">',
            f'<joint name="{p}toe_{side}" axis="0 -1 0" range="{_v(*t["range"])}" stiffness="{t["k"] * body_kg:.4g}" '
            f'damping="{t["c"] * body_kg:.4g}" armature="0.002"/>',
            f'<geom name="{p}toes_{side}" class="sole" type="box" pos="{_v(0.5 * (x1 - xb), 0, 0)}" '
            f'size="{_v(0.5 * (x1 - xb), hy, tz)}" mass="{M[1]:.4g}" {foot_fr} rgba="{col}"/>',
            '</body>']


def _v(*xs) -> str:
    return " ".join(f"{x:.5g}" for x in xs)


def _joint_xml(prefix: str, name: str, spec: JointSpec, sign: float, mods: Modifiers | None = None) -> str:
    axis = np.array(spec.axis, dtype=float)
    if spec.mirror and sign < 0:
        axis = -axis
    rng = joint_range(name, spec.range, mods) if mods else spec.range
    return (f'<joint name="{prefix}{name}" axis="{_v(*axis)}" '
            f'range="{_v(*rng)}"/>')


def wrestler_xml(prefix: str, cfg: BodyConfig, pos=(0, 0, 0), yaw: float = 0.0,
                 rgba=(0.85, 0.65, 0.5, 1), belt_rgb=None, hand_friction: float = 1.0,
                 foot_friction: float = 1.0, mods: Modifiers | None = None, extra: dict | None = None) -> str:
    """XML for one wrestler's body tree (goes inside <worldbody>). `mods` shape
    it: Low Centre (mass toward the hips, which thicken a little), Long Reach
    and Leggy (segment lengths) and Supple (joint ranges). `extra`: lists "asset" and "custom" that the
    scene's <asset> and <custom> take (the tapered limbs' meshes and their shapes)."""
    mods = mods or Modifiers()
    k = length_scale(cfg.height, mods)   # length scale
    ka = k * mods.arm_length * body_density.ARM_K   # arm segments
    kl = k * mods.leg_length       # thigh and shin
    # parts sized from their mass at flesh density (body_density.py): sg, the radius scale per segment
    kg = body_density.segment_masses(cfg.height, cfg.mass, MASS_FRAC, mods.low_centre)
    frac = {key: v / cfg.mass for key, v in kg.items()}
    sg = body_density.girth(k, ka, kl, segment_girth(cfg), kg)
    stance_y = 0.12 * body_density.wide_hip_spacing(k, sg["thigh"])   # where the girth solve's hips stood: the feet still do
    belly_x = 0.03 * k + BELLY_FORWARD * 0.16 * (sg["abdomen"] - 1.25 * k)
    r_belly, hl_belly, z_belly = 0.16 * sg["abdomen"], 0.07 * k, 0.08 * k
    # a deeper belly, the width kept (body_density.belly_deepen)
    r_belly, belly_x, hl_belly, rise = body_density.belly_deepen(r_belly, belly_x, k, cfg.height, cfg.mass)
    z_belly += rise
    M = cfg.mass
    p = prefix
    col = _v(*rgba)
    soft = {}     # belly and chest as soft as this body's fat (docs/soft_belly.md)
    for part, (r_, hl_) in (("abdomen", (r_belly, hl_belly)), ("chest", (0.15 * sg["chest"], 0.09 * k))):
        sr, si = body_density.soft_tissue(cfg.height, cfg.mass, part, r_, hl_)
        soft[part] = f' solref="{_v(*sr)}" solimp="{_v(*si)}"'

    if belt_rgb is None:
        belt_rgb = (0.25, 0.15, 0.4) if prefix == "a_" else (0.1, 0.3, 0.2)
    belt = _v(*belt_rgb, 1)
    hand_fr = f'friction="{_v(hand_friction, 0.02, 0.005)}"'
    # tapered limbs (limb_shape.py): their radii, and the meshes go to `extra`
    cones = limb_shape.radii(cfg.height, cfg.mass, 0.06 * sg["upper_arm"], 0.12 * sg["hip_spacing"],
                             0.10 * k + 0.14 * sg["mawashi"])
    assert extra is not None, "tapered limbs need the scene's asset list"
    segs = {"thigh": (-0.02 * k, -0.40 * kl), "shin": (-0.02 * k, -0.38 * kl), "forearm": (0.0, -0.22 * ka)}
    for part, (z0, z1) in segs.items():
        extra["asset"].append(limb_shape.asset_xml(f"{prefix}{part}_cone", z0, z1, *cones[part]))
    frac = limb_shape.follow_mass(frac, cfg.mass, cones, segs)

    def limb(part, side, cls, z0, z1, r, mass):
        """A tapered limb's collider: its cone mesh (`r` the capsule radius it replaced, kept for its numeric)."""
        name = f"{p}{part}_{side}"
        extra["custom"].append(limb_shape.numeric_xml(name, z0, z1, *cones[part], r))
        return f'<geom name="{name}" class="{cls}" type="mesh" mesh="{p}{part}_cone" {mass} rgba="{col}"/>'
    foot_fr = f'friction="{_v(foot_friction, 0.02, 0.005)}"'

    def m(part):
        return f'mass="{M * frac[part]:.4g}"'

    quat = _v(np.cos(yaw / 2), 0, 0, np.sin(yaw / 2))
    x, y, _ = pos
    xml = [f'<body name="{p}pelvis" pos="{_v(x, y, pelvis_height(k, mods))}" quat="{quat}" childclass="flesh">',
           f'<freejoint name="{p}root"/>',
           f'<site name="{p}waist" size="0.02"/>',
           *[f'<site name="{p}stance_{side}" pos="{_v(0, sgn * stance_y, -0.05*k)}" size="0.01"/>' for side, sgn in SIDES],
           # hips wrapped in the mawashi: this collider IS the belt, and hands that
           # grab it get the strong (wrapped-finger) grip; everything else is flesh
           f'<geom name="{p}mawashi" class="t_mawashi" type="capsule" fromto="{_v(0, -0.10*k, -0.02*k, 0, 0.10*k, -0.02*k)}" '
           f'size="{0.14*sg["mawashi"] + BELT_CLOTH:.4g}" {m("pelvis")} rgba="{belt}"/>']

    # ---- trunk -------------------------------------------------------------
    xml += [f'<body name="{p}abdomen" pos="{_v(0, 0, 0.08*k)}">',
            *[_joint_xml(p, j.name, j, 1, mods) for j in SPINE[:3]],
            f'<geom name="{p}abdomen" class="t_belly"{soft["abdomen"]} type="capsule" fromto="{_v(belly_x, -hl_belly, z_belly, belly_x, hl_belly, z_belly)}" '
            f'size="{r_belly:.4g}" {m("abdomen")} rgba="{col}"/>',
            f'<body name="{p}chest" pos="{_v(0, 0, 0.20*k)}">',
            *[_joint_xml(p, j.name, j, 1, mods) for j in SPINE[3:]],
            f'<geom name="{p}chest" class="t_chest"{soft["chest"]} type="capsule" fromto="{_v(0, -0.09*k, 0.13*k, 0, 0.09*k, 0.13*k)}" '
            f'size="{0.15*sg["chest"]:.4g}" {m("chest")} rgba="{col}"/>',
            # head + neck
            f'<body name="{p}head" pos="{_v(0, 0, 0.30*k)}">',
            *[_joint_xml(p, j.name, j, 1, mods) for j in NECK],
            f'<geom name="{p}head" class="t_head" type="sphere" pos="{_v(0.01*k, 0, 0.12*k)}" size="{0.11*k:.4g}" {m("head")} rgba="{col}"/>',
            f'<site name="{p}head" pos="{_v(0.01*k, 0, 0.12*k)}" size="0.02"/>',
            f'<site name="{p}face" pos="{_v(0.12*k, 0, 0.12*k)}" size="0.015"/>',
            '</body>']
    for side, s in SIDES:
        shoulder = np.array([0.0, s * 0.24 * sg["shoulder_spacing"], body_density.SHOULDER_Z * k])
        # the arm on a collarbone turning about the sternoclavicular point (girdle.py)
        sc = girdle.sc_point(k, s)
        shoulder = shoulder - sc
        xml += [f'<body name="{p}clavicle_{side}" pos="{_v(*sc)}">',
                f'<inertial pos="0 0 0" mass="{girdle.MASS}" diaginertia="1e-4 1e-4 1e-4"/>',
                *[f'<joint name="{p}{n}_{side}" axis="{_v(*np.array(girdle.AXES[n]) * (1, s, 1) * s)}" '
                  f'range="{_v(*girdle.RANGE[n])}"/>' for n in girdle.NAMES]]
        xml += [f'<body name="{p}upper_arm_{side}" pos="{_v(*shoulder)}">',
                *[_joint_xml(p, f"{j.name}_{side}", j, s, mods) for j in ARM[:3]],
                f'<geom name="{p}upper_arm_{side}" class="t_upper_limb" type="capsule" fromto="{_v(0, 0, 0, 0, 0, -0.27*ka)}" '
                f'size="{0.06*sg["upper_arm"]:.4g}" {m("upper_arm")} rgba="{col}"/>',
                f'<body name="{p}forearm_{side}" pos="{_v(0, 0, -0.30*ka)}">',
                _joint_xml(p, f"{ARM[3].name}_{side}", ARM[3], s, mods),
                limb("forearm", side, "t_lower_limb", 0.0, -0.22 * ka, 0.05 * sg["forearm"], m("forearm")),
                f'<geom name="{p}hand_{side}" class="t_hand" type="sphere" pos="{_v(0, 0, -0.29*ka)}" size="{0.055*k:.4g}" '
                f'{m("hand")} {hand_fr} rgba="{col}"/>',
                f'<site name="{p}hand_{side}" pos="{_v(0, 0, -0.29*ka)}" size="0.02"/>',
                '</body></body></body>']
    xml += ['</body>', '</body>']  # chest, abdomen

    # ---- legs --------------------------------------------------------------
    for side, s in SIDES:
        xml += [f'<body name="{p}thigh_{side}" pos="{_v(0, s*0.12*sg["hip_spacing"], -0.05*k)}">',
                *[_joint_xml(p, f"{j.name}_{side}", j, s, mods) for j in LEG[:3]],
                limb("thigh", side, "t_upper_limb", -0.02 * k, -0.40 * kl, 0.09 * sg["thigh"], m("thigh")),
                f'<body name="{p}shin_{side}" pos="{_v(0, 0, -0.43*kl)}">',
                _joint_xml(p, f"{LEG[3].name}_{side}", LEG[3], s, mods),
                limb("shin", side, "t_lower_limb", -0.02 * k, -0.38 * kl, 0.06 * sg["shin"], m("shin")),
                f'<body name="{p}foot_{side}" pos="{_v(0, 0, -0.42*kl)}">',
                *[_joint_xml(p, f"{j.name}_{side}", j, s, mods) for j in LEG[4:]],
                *(_foot_xml(p, side, k, sg, M * frac["foot"], M, foot_fr, col) if TOES is not None else
                  [f'<geom name="{p}foot_{side}" class="sole" type="box" pos="{_v(0.05*k, 0, -0.045*k)}" '
                   f'size="{_v(0.13*k, 0.055*sg["foot"], 0.035*k)}" {m("foot")} {foot_fr} rgba="{col}"/>']),
                f'<site name="{p}foot_{side}" pos="{_v(0.05*k, 0, -0.08*k)}" size="0.02"/>',
                '</body></body></body>']
    xml.append('</body>')  # pelvis
    return "\n".join(xml)


def _actuators(prefix: str) -> str:
    # Plain torque motors; all muscle physics happens in muscles.py, which writes
    # already-limited torques into ctrl.
    return "\n".join(f'<motor name="{prefix}{n}" joint="{prefix}{n}" gear="1"/>' for n, _, _ in joint_list())


def _excludes(prefix: str) -> str:
    p = prefix
    pairs = [("abdomen", "thigh_l"), ("abdomen", "thigh_r"), ("pelvis", "chest"),
             ("chest", "upper_arm_l"), ("chest", "upper_arm_r"),
             ("thigh_l", "thigh_r")]      # human hip spacing: heavy thighs overlap (flesh squashed together)
    return "\n".join(f'<exclude body1="{p}{a}" body2="{p}{b}"/>' for a, b in pairs)


@dataclass
class SceneSpec:
    n_wrestlers: int = 1
    # wrestle on the raised dohyo (clay mound and colliding bales, shaped by
    # data/dohyo.json) instead of an endless flat floor
    dohyo: bool = False


FLESH_TIMECONST = 0.05   # s, contact softness of wrestler bodies (soles stay at 0.01)

# Contact softness per body region: (timeconst s, dampratio, solimp (dmin, dmax, width m)).
# MuJoCo's soft contacts are mass-normalised: timeconst is how long the contact takes to
# push back (peak force of a blow ~ effective mass x closing speed / timeconst), dampratio
# below 1 lets it rebound, and solimp ramps the constraint from soft (dmin) at first touch
# to firm (dmax) once `width` deep, as tissue bottoms out on muscle and bone. A contact
# averages the two geoms' solref / solimp. Judgement calls like HitConfig's, not measured;
# the soles stay at 0.01 (2x the timestep, the hardest MuJoCo allows), like the clay.
TISSUE = {
    "belly":      (0.06,  0.8, (0.7, 0.95, 0.04)),    # deep fat, a little bounce
    "chest":      (0.035, 1.0, (0.8, 0.95, 0.02)),    # less fat over the ribs
    "upper_limb": (0.04,  1.0, (0.8, 0.95, 0.02)),    # upper arm, thigh: muscle under fat
    "lower_limb": (0.02,  1.0, (0.9, 0.95, 0.008)),   # forearm, shin: thin over bone
    "head":       (0.015, 1.0, (0.9, 0.97, 0.005)),   # scalp over skull
    "hand":       (0.02,  1.0, (0.9, 0.95, 0.008)),   # knuckles
    "mawashi":    (0.03,  1.0, (0.85, 0.95, 0.01)),   # firm cloth band over the hips
}
def _tissue_defaults() -> str:
    return "\n    ".join(
        f'<default class="t_{name}"><geom solref="{tc:g} {dr:g}" solimp="{_v(*imp)}"/></default>'
        for name, (tc, dr, imp) in TISSUE.items())


def scene_xml(cfg: SimConfig, spec: SceneSpec, athletes: list[Athlete] | None = None) -> str:
    """`athletes[i]` gives wrestler i its body, colours and frictions (default:
    cfg.body, no modifiers)."""
    R = cfg.ring_radius
    wrestlers, acts, excl = [], [], []
    extra = {"asset": [], "custom": []}
    for i in range(spec.n_wrestlers):
        prefix = "ab"[i] + "_"
        x = -1.0 if i == 0 else 1.0
        yaw = 0.0 if i == 0 else np.pi
        ath = athletes[i] if athletes else Athlete(body=cfg.body)
        rgba = (*ath.skin, 1) if ath.skin else (1.0, 0.671, 0.541, 1) if i == 0 else (0.722, 0.588, 0.918, 1)  # Memphis skins
        wrestlers.append(wrestler_xml(prefix, ath.body, (x if spec.n_wrestlers > 1 else 0, 0, 0), yaw, rgba,
                                      ath.belt, ath.mods.hand_friction, ath.mods.foot_friction, ath.mods, extra))
        acts.append(_actuators(prefix))
        excl.append(_excludes(prefix))
    # the girdle's motors, after everyone's joints' motors, so none of theirs moves
    acts += ["\n".join(f'<motor name="{"ab"[i]}_{n}_{side}" joint="{"ab"[i]}_{n}_{side}" gear="1"/>'
                       for n in girdle.NAMES for side, _ in SIDES) for i in range(spec.n_wrestlers)]
    if spec.dohyo:   # raised clay mound and colliding bales
        meshes = "\n    " + dohyo.assets_xml()
        ground = dohyo.worldbody_xml(R)
    else:            # endless flat floor with the ring drawn on it (no collision)
        meshes = ""
        ground = ('<geom name="floor" type="plane" size="8 8 0.1" material="clay" friction="1.0 0.02 0.005"/>\n    '
                  + "\n".join(
                      f'<geom type="capsule" contype="0" conaffinity="0" rgba="0.9 0.85 0.7 1" size="0.03" '
                      f'fromto="{_v(R*np.cos(a0), R*np.sin(a0), 0.0, R*np.cos(a1), R*np.sin(a1), 0.0)}"/>'
                      for a0, a1 in zip(np.linspace(0, 2*np.pi, 49)[:-1], np.linspace(0, 2*np.pi, 49)[1:])))
    return (f"""<mujoco model="sumo">
  <compiler angle="radian" autolimits="true"/>
  <option timestep="{cfg.timestep}" integrator="implicitfast" iterations="20" ls_iterations="10"/>
  <size memory="8M"/>
  <visual><global offwidth="1280" offheight="720"/></visual>
  <default>
    <joint damping="3" armature="0.05" solreflimit="0.02 1"/>
    <geom condim="3" friction="1.0 0.02 0.005" solref="0.01 1" solimp="0.9 0.95 0.001"/>
    <!-- Bodies are soft: flesh compresses over tens of ms, which keeps collision
         forces human-scale (MuJoCo mixes the two geoms' solref per contact). -->
    <default class="flesh"><geom solref="FLESH 1"/></default>
    <default class="sole"><geom solref="0.01 1"/></default>
    {_tissue_defaults()}
    <motor ctrllimited="false"/>
  </default>
  <asset>
    <texture name="clay" type="2d" builtin="flat" rgb1="0.75 0.62 0.45" width="16" height="16"/>
    <material name="clay" texture="clay"/>{meshes}{"".join(chr(10) + "    " + a for a in extra["asset"])}
  </asset>{("<custom>" + "".join(extra["custom"]) + "</custom>") if extra["custom"] else ""}
  <worldbody>
    <light pos="0 0 6" dir="0 0 -1" diffuse="0.8 0.8 0.8"/>
    {ground}
    {"".join(wrestlers)}
  </worldbody>
  <actuator>{"".join(acts)}</actuator>
  <contact>{"".join(excl)}</contact>
</mujoco>""").replace("FLESH 1", f"{FLESH_TIMECONST} 1")
