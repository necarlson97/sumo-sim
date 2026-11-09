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

from dataclasses import dataclass

import numpy as np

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

PELVIS_HEIGHT = 0.98   # m, waist root above ground in neutral stance (for 1.80 m)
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


def _v(*xs) -> str:
    return " ".join(f"{x:.5g}" for x in xs)


def _joint_xml(prefix: str, name: str, spec: JointSpec, sign: float) -> str:
    axis = np.array(spec.axis, dtype=float)
    if spec.mirror and sign < 0:
        axis = -axis
    return (f'<joint name="{prefix}{name}" axis="{_v(*axis)}" '
            f'range="{_v(*spec.range)}"/>')


def wrestler_xml(prefix: str, cfg: BodyConfig, pos=(0, 0, 0), yaw: float = 0.0,
                 rgba=(0.85, 0.65, 0.5, 1)) -> str:
    """XML for one wrestler's body tree (goes inside <worldbody>)."""
    k = cfg.height / 1.80          # length scale
    g = cfg.girth * k              # radius scale
    M = cfg.mass
    p = prefix
    col = _v(*rgba)
    belt = _v(0.25, 0.15, 0.4, 1) if prefix == "a_" else _v(0.1, 0.3, 0.2, 1)

    def m(part):
        return f'mass="{M * MASS_FRAC[part]:.4g}"'

    quat = _v(np.cos(yaw / 2), 0, 0, np.sin(yaw / 2))
    x, y, _ = pos
    xml = [f'<body name="{p}pelvis" pos="{_v(x, y, PELVIS_HEIGHT * k)}" quat="{quat}">',
           f'<freejoint name="{p}root"/>',
           f'<site name="{p}waist" size="0.02"/>',
           # hips wrapped in the mawashi: this collider IS the belt, and hands that
           # grab it get the strong (wrapped-finger) grip; everything else is flesh
           f'<geom name="{p}mawashi" type="capsule" fromto="{_v(0, -0.10*k, -0.02*k, 0, 0.10*k, -0.02*k)}" '
           f'size="{0.14*g:.4g}" {m("pelvis")} rgba="{belt}"/>']

    # ---- trunk -------------------------------------------------------------
    xml += [f'<body name="{p}abdomen" pos="{_v(0, 0, 0.08*k)}">',
            *[_joint_xml(p, j.name, j, 1) for j in SPINE[:3]],
            f'<geom name="{p}abdomen" type="capsule" fromto="{_v(0.03*k, -0.07*k, 0.08*k, 0.03*k, 0.07*k, 0.08*k)}" '
            f'size="{0.16*g:.4g}" {m("abdomen")} rgba="{col}"/>',
            f'<body name="{p}chest" pos="{_v(0, 0, 0.20*k)}">',
            *[_joint_xml(p, j.name, j, 1) for j in SPINE[3:]],
            f'<geom name="{p}chest" type="capsule" fromto="{_v(0, -0.09*k, 0.13*k, 0, 0.09*k, 0.13*k)}" '
            f'size="{0.15*g:.4g}" {m("chest")} rgba="{col}"/>',
            # head + neck
            f'<body name="{p}head" pos="{_v(0, 0, 0.30*k)}">',
            *[_joint_xml(p, j.name, j, 1) for j in NECK],
            f'<geom name="{p}head" type="sphere" pos="{_v(0.01*k, 0, 0.12*k)}" size="{0.11*k:.4g}" {m("head")} rgba="{col}"/>',
            f'<site name="{p}head" pos="{_v(0.01*k, 0, 0.12*k)}" size="0.02"/>',
            f'<site name="{p}face" pos="{_v(0.12*k, 0, 0.12*k)}" size="0.015"/>',
            '</body>']
    for side, s in SIDES:
        xml += [f'<body name="{p}upper_arm_{side}" pos="{_v(0, s*0.24*g, 0.24*k)}">',
                *[_joint_xml(p, f"{j.name}_{side}", j, s) for j in ARM[:3]],
                f'<geom name="{p}upper_arm_{side}" type="capsule" fromto="{_v(0, 0, 0, 0, 0, -0.27*k)}" '
                f'size="{0.06*g:.4g}" {m("upper_arm")} rgba="{col}"/>',
                f'<body name="{p}forearm_{side}" pos="{_v(0, 0, -0.30*k)}">',
                _joint_xml(p, f"{ARM[3].name}_{side}", ARM[3], s),
                f'<geom name="{p}forearm_{side}" type="capsule" fromto="{_v(0, 0, 0, 0, 0, -0.22*k)}" '
                f'size="{0.05*g:.4g}" {m("forearm")} rgba="{col}"/>',
                f'<geom name="{p}hand_{side}" type="sphere" pos="{_v(0, 0, -0.29*k)}" size="{0.055*k:.4g}" '
                f'{m("hand")} rgba="{col}"/>',
                f'<site name="{p}hand_{side}" pos="{_v(0, 0, -0.29*k)}" size="0.02"/>',
                '</body></body>']
    xml += ['</body>', '</body>']  # chest, abdomen

    # ---- legs --------------------------------------------------------------
    for side, s in SIDES:
        xml += [f'<body name="{p}thigh_{side}" pos="{_v(0, s*0.12*g, -0.05*k)}">',
                *[_joint_xml(p, f"{j.name}_{side}", j, s) for j in LEG[:3]],
                f'<geom name="{p}thigh_{side}" type="capsule" fromto="{_v(0, 0, -0.02*k, 0, 0, -0.40*k)}" '
                f'size="{0.09*g:.4g}" {m("thigh")} rgba="{col}"/>',
                f'<body name="{p}shin_{side}" pos="{_v(0, 0, -0.43*k)}">',
                _joint_xml(p, f"{LEG[3].name}_{side}", LEG[3], s),
                f'<geom name="{p}shin_{side}" type="capsule" fromto="{_v(0, 0, -0.02*k, 0, 0, -0.38*k)}" '
                f'size="{0.06*g:.4g}" {m("shin")} rgba="{col}"/>',
                f'<body name="{p}foot_{side}" pos="{_v(0, 0, -0.42*k)}">',
                *[_joint_xml(p, f"{j.name}_{side}", j, s) for j in LEG[4:]],
                f'<geom name="{p}foot_{side}" type="box" pos="{_v(0.05*k, 0, -0.045*k)}" '
                f'size="{_v(0.13*k, 0.055*g, 0.035*k)}" {m("foot")} rgba="{col}"/>',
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
             ("chest", "upper_arm_l"), ("chest", "upper_arm_r")]
    return "\n".join(f'<exclude body1="{p}{a}" body2="{p}{b}"/>' for a, b in pairs)


@dataclass
class SceneSpec:
    n_wrestlers: int = 1
    box: bool = False
    box_size: tuple[float, float, float] = (0.30, 0.40, 0.80)   # half extents (m)
    box_mass: float = 90.0


def scene_xml(cfg: SimConfig, spec: SceneSpec) -> str:
    R = cfg.ring_radius
    wrestlers, acts, excl = [], [], []
    for i in range(spec.n_wrestlers):
        prefix = "ab"[i] + "_"
        x = -1.0 if i == 0 else 1.0
        yaw = 0.0 if i == 0 else np.pi
        rgba = (0.85, 0.65, 0.5, 1) if i == 0 else (0.7, 0.55, 0.45, 1)
        wrestlers.append(wrestler_xml(prefix, cfg.body, (x if spec.n_wrestlers > 1 else 0, 0, 0), yaw, rgba))
        acts.append(_actuators(prefix))
        excl.append(_excludes(prefix))
    box = ""
    if spec.box:
        hx, hy, hz = spec.box_size
        box = (f'<body name="box" pos="1 0 {hz}"><freejoint name="box_root"/>'
               f'<geom name="box" type="box" size="{_v(hx, hy, hz)}" mass="{spec.box_mass}" '
               f'rgba="0.6 0.45 0.25 1" friction="0.6 0.01 0.001"/></body>')
    ring = "\n".join(
        f'<geom type="capsule" contype="0" conaffinity="0" rgba="0.9 0.85 0.7 1" size="0.03" '
        f'fromto="{_v(R*np.cos(a0), R*np.sin(a0), 0.0, R*np.cos(a1), R*np.sin(a1), 0.0)}"/>'
        for a0, a1 in zip(np.linspace(0, 2*np.pi, 49)[:-1], np.linspace(0, 2*np.pi, 49)[1:]))
    return f"""<mujoco model="sumo">
  <compiler angle="radian" autolimits="true"/>
  <option timestep="{cfg.timestep}" integrator="implicitfast" iterations="20" ls_iterations="10"/>
  <size memory="8M"/>
  <visual><global offwidth="1280" offheight="720"/></visual>
  <default>
    <joint damping="3" armature="0.05" solreflimit="0.02 1"/>
    <geom condim="3" friction="1.0 0.02 0.005" solref="0.01 1" solimp="0.9 0.95 0.001"/>
    <motor ctrllimited="false"/>
  </default>
  <asset>
    <texture name="clay" type="2d" builtin="flat" rgb1="0.75 0.62 0.45" width="16" height="16"/>
    <material name="clay" texture="clay"/>
  </asset>
  <worldbody>
    <light pos="0 0 6" dir="0 0 -1" diffuse="0.8 0.8 0.8"/>
    <geom name="floor" type="plane" size="8 8 0.1" material="clay" friction="1.0 0.02 0.005"/>
    {ring}
    {box}
    {"".join(wrestlers)}
  </worldbody>
  <actuator>{"".join(acts)}</actuator>
  <contact>{"".join(excl)}</contact>
</mujoco>"""
