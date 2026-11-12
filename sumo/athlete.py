"""A specific wrestler's physique and trait modifiers, as the simulation sees them.

An `Athlete` is everything that differs between two wrestlers in the physics:
body size (height, mass, and the strength/girth that follow from them), the
`Modifiers` produced by their tags, and their skin / belt colours.

Tags (see roster.py) each carry one *effect* and a *bonus*. The effect names a
group of Modifiers fields, and the bonus b multiplies them by (1 + b) ** power.
Every effect is phrased so that a positive bonus helps the tag's owner, which
lets the balancer treat all tags alike: winners' bonuses go down, losers' up.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

from .config import STRENGTH_SIZE_EXP, BodyConfig, PopulationConfig


@dataclass(frozen=True)
class Modifiers:
    strength_core: float = 1.0      # spine + neck peak torques
    strength_arms: float = 1.0      # shoulder + elbow
    strength_legs: float = 1.0      # hip + knee + ankle
    muscle_speed: float = 1.0       # max shortening velocity (Hill vmax)
    stamina_capacity: float = 1.0   # body stamina pool: drain (effort and impacts) / this
    recovery: float = 1.0           # joint and body stamina recovery rates
    grip_strength: float = 1.0      # own holding force
    grip_resist: float = 1.0        # opponent's holding force on this body / this
    hand_friction: float = 1.0
    foot_friction: float = 1.0
    opponent_start_stamina: float = 1.0   # opponent's body stamina at the tachiai (clipped to 1)
    head_toughness: float = 1.0     # force for a full-drain head impact x this
    body_toughness: float = 1.0     # same for torso and limbs
    # Body-shape and muscle-character traits (added after the fields above were in
    # trained policies' observations, so they get their own block at the very end
    # of the observation: TRAIT_FIELDS, see env.py).
    low_centre: float = 1.0         # pelvis + thigh mass x this (rest scaled down to keep the total)
    arm_length: float = 1.0         # upper arm, forearm and hand offset x this
    leg_length: float = 1.0         # thigh and shin x this (the wrestler stands taller)
    suppleness: float = 1.0         # range of motion of the spine, neck and hips x this
    twitch: float = 1.0             # activation speed x this, vmax and joint fatigue x sqrt(this)
    diesel: float = 1.0             # strength x diesel ** a(t), a ramping -1.5 -> 1 over DIESEL_RAMP s

    def joint_strength(self, joint_names: list[str]) -> list[float]:
        def group(n):
            if n.startswith(("shoulder", "elbow")):
                return self.strength_arms
            if n.startswith(("hip", "knee", "ankle")):
                return self.strength_legs
            return self.strength_core
        return [group(n) for n in joint_names]


# effect name -> (Modifiers fields it scales, power). Multiplier = (1 + bonus) ** power.
EFFECTS: dict[str, tuple[tuple[str, ...], float]] = {
    "strength": (("strength_core", "strength_arms", "strength_legs"), 1.0),
    "strength_core": (("strength_core",), 1.0),
    "strength_arms": (("strength_arms",), 1.0),
    "strength_legs": (("strength_legs",), 1.0),
    "muscle_speed": (("muscle_speed",), 1.0),
    "stamina_capacity": (("stamina_capacity",), 1.0),
    "recovery": (("recovery",), 1.0),
    "grip_strength": (("grip_strength",), 1.0),
    "grip_resist": (("grip_resist",), 1.0),
    "hand_friction": (("hand_friction",), 1.0),
    "foot_friction": (("foot_friction",), 1.0),
    "opponent_start_stamina": (("opponent_start_stamina",), -1.0),
    "head_toughness": (("head_toughness",), 1.0),
    "body_toughness": (("body_toughness",), 1.0),
    "low_centre": (("low_centre",), 1.0),
    "arm_length": (("arm_length",), 1.0),
    "leg_length": (("leg_length",), 1.0),
    "suppleness": (("suppleness",), 1.0),
    "twitch": (("twitch",), 1.0),
    "diesel": (("diesel",), 1.0),
}
# The Modifiers in the observation's late trait block (env.py), in this order.
TRAIT_FIELDS = ("low_centre", "arm_length", "leg_length", "suppleness", "twitch", "diesel")

# Supple: which joints' ranges widen
SUPPLE_JOINTS = ("lumbar", "thoracic", "neck", "hip")
# Diesel: the strength exponent a(t) runs linearly from DIESEL_START to DIESEL_END
# over the first DIESEL_RAMP seconds of the bout, then stays (diesel 1.1: x0.87
# at the tachiai, x1.10 from 4 s on)
DIESEL_START, DIESEL_END, DIESEL_RAMP = -1.5, 1.0, 4.0
# Twitchy: muscle shortening speed and joint fatigue go with twitch ** this
TWITCH_VMAX_POW, TWITCH_FATIGUE_POW = 0.5, 0.5


def joint_range(name: str, lo_hi: tuple[float, float], mods: Modifiers) -> tuple[float, float]:
    """A joint's range of motion for this wrestler (Supple widens some)."""
    if mods.suppleness != 1.0 and name.startswith(SUPPLE_JOINTS):
        return lo_hi[0] * mods.suppleness, lo_hi[1] * mods.suppleness
    return lo_hi


def diesel_factor(diesel: float, t: float) -> float:
    """Strength multiplier t seconds into the bout."""
    if diesel == 1.0:
        return 1.0
    a = DIESEL_START + (DIESEL_END - DIESEL_START) * min(max(t / DIESEL_RAMP, 0.0), 1.0)
    return diesel ** a


def apply_effect(mods: Modifiers, effect: str, bonus: float) -> Modifiers:
    fields, power = EFFECTS[effect]
    mult = max(1.0 + bonus, 0.05) ** power
    return replace(mods, **{f: getattr(mods, f) * mult for f in fields})


def body_for(height_m: float, mass_kg: float) -> BodyConfig:
    """BodyConfig for a given size. Lengths follow height. Thickness follows
    weight: `build` runs linearly from 0 at the lightest rikishi to 1 at the
    heaviest, picking per-segment radii between the lean and massive shapes in
    body.py. Strength scales with (mass * height) ** STRENGTH_SIZE_EXP."""
    ref = BodyConfig()
    lo, _, hi = PopulationConfig().weight_kg
    k = height_m / ref.height
    m = mass_kg / ref.mass
    return BodyConfig(height=height_m, mass=mass_kg,
                      strength_scale=ref.strength_scale * (m * k) ** STRENGTH_SIZE_EXP,
                      build=(mass_kg - lo) / (hi - lo))


@dataclass(frozen=True)
class Athlete:
    name: str = "default"
    body: BodyConfig = field(default_factory=BodyConfig)
    mods: Modifiers = field(default_factory=Modifiers)
    skin: tuple[float, float, float] | None = None    # rgb 0..1, None = scene default
    belt: tuple[float, float, float] | None = None
    face: tuple[str, str] | None = None               # resting (eyes, mouth), art in assets/
    handedness: float = 0.0     # +1 right-handed, -1 left-handed, 0 neither (an observation; see sumo/mirror.py)
