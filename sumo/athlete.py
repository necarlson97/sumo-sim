"""A specific wrestler's physique and trait modifiers, as the simulation sees them.

An `Athlete` is everything that differs between two wrestlers in the physics:
body size (height, mass, and the strength/girth that follow from them), the
`Modifiers` produced by their tags, and their skin / belt colours.

Tags (see roster.py) each carry two effects: an *independent* one (what the tag
means; set by hand) and a *dependent* one (a secondary cost or perk the Tag
Tinkerer, sumo/tinkerer.py, tunes for balance). Each names a group of Modifiers
fields, and its value b multiplies them by (1 + b) ** power. Every effect is
phrased so that a positive value helps the tag's owner, which lets the Tinkerer
treat all tags alike: winners' dependents go down, losers' up.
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
    twitch: float = 1.0             # activation speed x this, vmax x sqrt(this)
    diesel: float = 1.0             # strength from DIESEL_RAMP s on x this (ramping from tachiai_strength)
    # Added with the Tag Tinkerer's dependent effects (after every field above was in
    # trained policies' observations, so again a block of their own, last of the
    # actor's inputs: LATE_FIELDS, see env.py).
    start_stamina: float = 1.0      # own body stamina at the tachiai (clipped to 1)
    pain_tolerance: float = 1.0     # body stamina an impact drains / this
    foot_feel: float = 1.0          # < 1: noise on own foot-pressure inputs (FEEL_NOISE)
    touch_feel: float = 1.0         # < 1: noise on what the body feels of the opponent (numbness)
    joint_endurance: float = 1.0    # joint stamina drain / this
    tachiai_strength: float = 1.0   # strength at the tachiai, ramping to `diesel` over DIESEL_RAMP s
    dominant_arm: float = 1.0       # shoulder + elbow on the handed side x this (Athlete.handedness)
    off_arm: float = 1.0            # the other arm x this

    def joint_strength(self, joint_names: list[str], handedness: float = 0.0) -> list[float]:
        """Per joint strength multipliers. A handed wrestler's arms differ:
        dominant_arm on their side (right for handedness > 0), off_arm on the
        other. Derived from handedness, so a lefty is exactly a mirrored righty."""
        dom = "_r" if handedness > 0 else "_l"

        def group(n):
            if n.startswith(("shoulder", "elbow")):
                if handedness == 0:
                    return self.strength_arms
                return self.strength_arms * (self.dominant_arm if n.endswith(dom) else self.off_arm)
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
    "start_stamina": (("start_stamina",), 1.0),
    "pain_tolerance": (("pain_tolerance",), 1.0),
    "foot_feel": (("foot_feel",), 1.0),
    "touch_feel": (("touch_feel",), 1.0),
    "joint_endurance": (("joint_endurance",), 1.0),
    "tachiai_strength": (("tachiai_strength",), 1.0),
    "dominant_arm": (("dominant_arm",), 1.0),
    "off_arm": (("off_arm",), 1.0),
}
# The Modifiers in the observation's trait block (env.py), in this order.
TRAIT_FIELDS = ("low_centre", "arm_length", "leg_length", "suppleness", "twitch", "diesel")
# The Modifiers in the observation's last actor block (env.py LATE_OBS), in this order.
LATE_FIELDS = ("start_stamina", "pain_tolerance", "foot_feel", "touch_feel", "joint_endurance",
               "tachiai_strength", "dominant_arm", "off_arm")
# The opponent's Modifiers (env.py "opp_body" / "opp_priv", added for the sumo rung;
# docs/strategies.md section 2). The actor gets the public ones, what scouting would tell
# a wrestler about the other (strength, speed, grip, reach and shape, toughness, how they
# start and which arm leads); the critic alone gets the private ones, the body's own
# state and senses (how much stamina they have and get back, how pain and contact reach
# them). Both in Modifiers' order; together every field once.
OPP_PUBLIC_FIELDS = ("strength_core", "strength_arms", "strength_legs", "muscle_speed", "grip_strength",
                     "grip_resist", "hand_friction", "foot_friction", "opponent_start_stamina",
                     "head_toughness", "body_toughness", "low_centre", "arm_length", "leg_length",
                     "suppleness", "twitch", "diesel", "tachiai_strength", "dominant_arm", "off_arm")
OPP_PRIVATE_FIELDS = ("stamina_capacity", "recovery", "start_stamina", "pain_tolerance", "foot_feel",
                      "touch_feel", "joint_endurance")

# Supple: which joints' ranges widen
SUPPLE_JOINTS = ("lumbar", "thoracic", "neck", "hip")
# Diesel: the log of the strength multiplier runs linearly from log(tachiai_strength)
# at the tachiai to log(diesel) at DIESEL_RAMP seconds, then stays. (Before the
# split one dial did both, diesel ** a(t) with a from -1.5 to 1; Diesel's dependent
# started at that tachiai value.)
DIESEL_RAMP = 4.0
# Twitchy: muscle shortening speed goes with twitch ** this (the faster joint
# fatigue it used to bring is now its dependent effect, joint_endurance)
TWITCH_VMAX_POW = 0.5
# foot_feel / touch_feel f < 1: Gaussian noise on those inputs, std = scale x feel_noise(f)
FEEL_NOISE = {"foot_load": 0.3, "foot_cop": 0.05, "touch": 0.3}


def joint_range(name: str, lo_hi: tuple[float, float], mods: Modifiers) -> tuple[float, float]:
    """A joint's range of motion for this wrestler (Supple widens some)."""
    if mods.suppleness != 1.0 and name.startswith(SUPPLE_JOINTS):
        return lo_hi[0] * mods.suppleness, lo_hi[1] * mods.suppleness
    return lo_hi


def diesel_factor(diesel: float, tachiai: float, t: float) -> float:
    """Strength multiplier t seconds into the bout: `tachiai` at 0, `diesel` from DIESEL_RAMP s."""
    if diesel == 1.0 and tachiai == 1.0:
        return 1.0
    x = min(max(t / DIESEL_RAMP, 0.0), 1.0)
    return tachiai ** (1.0 - x) * diesel ** x


def feel_noise(feel: float) -> float:
    """How much noise (x FEEL_NOISE) a foot_feel / touch_feel value puts on its inputs: 0 at 1 or more."""
    return max(0.0, 1.0 / max(feel, 0.05) - 1.0)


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
