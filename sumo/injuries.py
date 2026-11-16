"""Joint injuries: a joint forced past the end of its range, hard.

Every hinge joint has a range (config.py `JointSpec.range`). MuJoCo keeps a
joint inside it with a limit constraint, a soft one, so a joint driven hard
enough goes a little past its end and the constraint pushes back. That push is
the load the joint's capsule and ligaments would take, and it is what
`JointLoads` watches: per joint, the constraint's torque (N·m) and how far past
the end the joint went (degrees).

Only the load from outside counts. A wrestler's own muscles driving a joint
into its stop (a straight knee pressed straight) show up as limit torque too,
but that isn't how joints get hurt, so the part of the limit torque that only
balances the joint's own motor is taken off. What's left is body weight,
momentum and the opponent.

Loads are averaged over each control step (frame_skip physics steps, 20 ms),
so a single stiff physics step at a contact doesn't count as an injury.

Torque alone can't tell an injury from a rest: the policies lean on their
stops. A crouch walk holds 150-250 N·m on the lower back's and hips' stops for
whole seconds, and a deep crouch hangs on the ankles', the way a person in a
deep squat hangs on their ligaments. What hurts is being driven well *past*
the stop. So the measure is the energy the joint takes past its end of range,
1/2 x torque x overshoot (the soft stop is a spring), and the threshold is
INJURY_ENERGY, one number for every joint: 15 J. A young knee ligament
absorbs ~10-13 J before it tears in cadaver pull tests (ACL), so 10 J was the
first choice, raised to 15 J to stay clear of what a wrestler does to itself.

Measured in the sim (scratch runs, Nov 2026): crouch walking and shoved walking
peak at 2-5 J, a limp 170 kg body collapsing at ~8 J, and a hard fall in a bout
(an ankle folding under the body, the back slammed into flexion) at 12-56 J.
With gravity off, a joint swung through its whole range at full muscle into
its stop reaches 9-12 J at the hip, 4-8 J at the knee and under 1 J at the ankle
(the limb's momentum, which the own-motor subtraction doesn't take off); and
the crouch-walk policy used in a bout drops its hips onto ankles already at
their stop in the first 0.15 s for 12-17 J. A training cost on this same energy
(as legged-robot training penalises joint limits) is the intended fix for both.

An injury is filed under the joint area (`AREA`: "knee_l", "hip_r", "neck",
...), keeping the worst each area took in the bout, with its torque (N·m) and
overshoot (degrees) at that moment.
"""
from __future__ import annotations

import mujoco
import numpy as np

INJURY_ENERGY = 15.0       # J taken past a joint's end of range (see above)
SEVERE = 2.0               # x INJURY_ENERGY: a severe injury (wrapped longer)
WRAP_BASHO = {"minor": 1, "severe": 2}   # basho after the injury's own that it stays wrapped

# joint (without side) -> the area an injury is filed under
AREA = {
    "lumbar_flex": "lower_back", "lumbar_lat": "lower_back", "lumbar_twist": "lower_back",
    "thoracic_flex": "upper_back", "thoracic_lat": "upper_back",
    "neck_flex": "neck", "neck_lat": "neck", "neck_twist": "neck",
    "shoulder_flex": "shoulder", "shoulder_abd": "shoulder", "shoulder_rot": "shoulder",
    "elbow": "elbow",
    "hip_flex": "hip", "hip_abd": "hip", "hip_rot": "hip",
    "knee": "knee",
    "ankle_flex": "ankle", "ankle_inv": "ankle",
}


def area_of(joint: str) -> str:
    """'knee_l' -> 'knee_l', 'hip_abd_r' -> 'hip_r', 'neck_twist' -> 'neck'."""
    side = joint[-2:] if joint[-2:] in ("_l", "_r") else ""
    base = joint[: -2] if side else joint
    return AREA.get(base, base) + side


class JointLoads:
    """Peak outside load past each joint's limit, per wrestler, over an episode.

    Call substep(d, h) after every mj_step and end_step(t) after each control
    step. `peak[i][joint]` = {"torque": N·m, "over_deg": deg, "t": s}."""

    def __init__(self, model: mujoco.MjModel, wrestlers):
        self.model = model
        self.owner = {}          # joint id -> (wrestler index, joint name without prefix)
        self.n = len(wrestlers)
        for i, w in enumerate(wrestlers):
            for name in w.joint_names:
                self.owner[model.joint(w.p + name).id] = (i, name)
        self.dof = {j: int(model.jnt_dofadr[j]) for j in self.owner}
        self.lo = {j: float(model.jnt_range[j, 0]) for j in self.owner}
        self.hi = {j: float(model.jnt_range[j, 1]) for j in self.owner}
        self.qadr = {j: int(model.jnt_qposadr[j]) for j in self.owner}
        self.reset()

    def reset(self):
        self.peak = [{} for _ in range(self.n)]
        self._sum = {}           # joint id -> [torque * time, worst overshoot] this control step
        self._time = 0.0

    def substep(self, d: mujoco.MjData, h: float):
        self._time += h
        nefc = d.nefc
        if nefc == 0:
            return
        rows = np.flatnonzero(d.efc_type[:nefc] == mujoco.mjtConstraint.mjCNSTR_LIMIT_JOINT)
        for r in rows:
            j = int(d.efc_id[r])
            if j not in self.owner:
                continue
            f = float(d.efc_force[r])
            if f <= 0.0:
                continue
            q = float(d.qpos[self.qadr[j]])
            into = -1.0 if q < 0.5 * (self.lo[j] + self.hi[j]) else 1.0     # toward the near stop
            own = max(0.0, into * float(d.qfrc_actuator[self.dof[j]]))      # own motor pushing into it
            load = max(0.0, f - own)
            over = max(0.0, self.lo[j] - q, q - self.hi[j])
            s = self._sum.setdefault(j, [0.0, 0.0])
            s[0] += load * h
            s[1] = max(s[1], over)

    def end_step(self, t: float):
        if self._time <= 0.0:
            return
        for j, (impulse, over) in self._sum.items():
            torque = impulse / self._time
            energy = 0.5 * torque * over            # J stored past the stop (a spring's 1/2 F x)
            i, name = self.owner[j]
            p = self.peak[i].get(name)
            if p is None or energy > p["energy"]:
                self.peak[i][name] = {"energy": round(energy, 2), "torque": round(torque, 1),
                                      "over_deg": round(float(np.degrees(over)), 1), "t": round(t, 2)}
        self._sum.clear()
        self._time = 0.0

    def injuries(self, i: int, threshold: float = INJURY_ENERGY) -> list[dict]:
        """Wrestler i's injuries this episode, the worst per area, worst first:
        {"area", "joint", "energy", "torque", "over_deg", "t", "severity"}."""
        worst = {}
        for name, p in self.peak[i].items():
            if p["energy"] < threshold:
                continue
            area = area_of(name)
            if area not in worst or p["energy"] > worst[area]["energy"]:
                worst[area] = {"area": area, "joint": name, **p,
                               "severity": "severe" if p["energy"] >= SEVERE * threshold else "minor"}
        return sorted(worst.values(), key=lambda x: -x["energy"])


# ---------------------------------------------------------------------- the wrestler's file
def wrapped(w: dict, basho: int, day: int | None = None) -> list[str]:
    """The areas wrestler file `w` has wrapped for basho `basho` (on `day` of it;
    None: the whole basho, i.e. only injuries from earlier basho)."""
    out = []
    for inj in w.get("injuries", []):
        if inj["basho"] < basho <= inj["until_basho"] or (
                inj["basho"] == basho and day is not None and inj["day"] < day):
            if inj["area"] not in out:
                out.append(inj["area"])
    return out


def record(w: dict, found: list[dict], basho: int, day: int, opponent: str | None = None):
    """Add a bout's injuries (JointLoads.injuries) to wrestler file `w`. Each is
    dated by basho, day (the bout) and the wrestler's sim_years then, with `t`
    the second of the bout it happened in; `until_basho` is the last basho it
    is wrapped for (healed after that)."""
    lst = w.setdefault("injuries", [])
    for f in found:
        lst.append({"area": f["area"], "joint": f["joint"], "basho": basho, "day": day,
                    "sim_years": w.get("sim_years", 0.0), "t": f.get("t"),
                    "until_basho": basho + WRAP_BASHO[f["severity"]], "severity": f["severity"],
                    "energy": f["energy"], "torque": f["torque"], "over_deg": f["over_deg"],
                    **({"opponent": opponent} if opponent else {})})
