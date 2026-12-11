"""Turn probe: how hard can we ask a trained policy to turn, alone on the clay?

    python scripts/turn_probe.py [--run R] [--which latest|best | --model Z] [--stage crouch_walk]
                                 [--seeds 8] [--settle 1.0] [--secs 1.5] [--height 1.0]
                                 [--leads 0,0.4,0.8] [--only NAME,...] [--json OUT]

Why: a pull that twists the opponent down needs A to turn as it pulls (docs/strategies.md
"pull"). Pull's help only asks for that through the facing input (C_FACE, `Drills.pull_turn`
0.4 rad toward B's side) and the cues' self-distillation imitates the policy's own answer
to it, so whatever turning gets taught can be no stronger than the policy's own response
to the facing. This measures that response with no opponent, beside the direct
channels: the torso twist action (wrestler.A_TWIST, lumbar twist, +-0.5 rad) and the
footstep generator's turn (A_GAIT's third slot).

Each case: a reset (a standing start, seed s), `--settle` s asked nothing (facing held where
the hips point), then `--secs` s of the case. Every step the facing command is held `lead`
rad to the left of the hips' yaw now (so it keeps leading as they turn, as the pull's cue
does: it is relative to facing B now); `twist` / `gait` overwrite / add to the policy's own
action after it is drawn (+1: full left). Motions:
  still   no walk asked, the gait clock stopped (as standing)
  clock   no walk asked, the clock running (WalkControls' turn does this)
  pull    the pull's legs: back 0.3 m/s and strafing right 0.2 m/s (Drills.pull_back /
          pull_strafe, B on my left, so the turn is toward the left)
All turns are to the left (+), so a positive number is turning the asked way.

Prints per case (means over seeds; falls excluded from the means): the hips' (pelvis) yaw
change at 0.5 s (the pull's `pull_time`) and at the end, the chest's, the chest's twist
against the hips, the pelvis drift, the feet's travel (are they stepping?), the speed got
against the asked, and falls. The default stage is crouch_walk (its command carries the
walk, the facing and the hip height); a policy that never rehearsed it sees a stage it
learnt long ago, so read the baseline row (lead 0) for whether it still walks there.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import sumo  # noqa: E402,F401  (full speed: out of Windows power throttling)
from sumo import run_dirs  # noqa: E402

MOTIONS = {"still": (np.zeros(2), False), "clock": (np.zeros(2), True), "pull": (np.array([-0.3, -0.2]), True)}


def cases(leads: list[float]) -> list[dict]:
    out = []
    for m in MOTIONS:
        for L in leads:
            out.append({"name": f"{m} lead {L:g}", "motion": m, "lead": L, "twist": None, "gait": 0.0})
        out.append({"name": f"{m} twist", "motion": m, "lead": 0.0, "twist": 1.0, "gait": 0.0})
        out.append({"name": f"{m} gait", "motion": m, "lead": 0.0, "twist": None, "gait": 1.0})
        out.append({"name": f"{m} gait+lead 0.4", "motion": m, "lead": 0.4, "twist": None, "gait": 1.0})
        out.append({"name": f"{m} all", "motion": m, "lead": 0.4, "twist": 1.0, "gait": 1.0})
    return out


def yaw_of_body(d, bid: int) -> float:
    R = d.xmat[bid].reshape(3, 3)
    return float(np.arctan2(R[1, 0], R[0, 0]))


class Probe:
    def __init__(self, zip_path: str, wrestler: str | None, stage: str, height: float):
        from sumo import roster
        from sumo.controls import controls_for
        from sumo.env import SumoEnv
        from sumo.opponent import FrozenPolicy
        from sumo.wrestler import gait_params
        self.policy = FrozenPolicy(zip_path)
        athletes = [roster.resolve_athlete(wrestler)] if wrestler else None
        self.env = SumoEnv(stage, athletes=athletes)
        p = gait_params(reload=True)
        for w in self.env.wrestlers:
            w.gait.p = p
        self.controls = controls_for(self.env.stage, self.env)
        self.height = height

    def _command(self, v: np.ndarray, lead: float, clock: bool):
        from sumo.stages import _wrap, _yaw_of
        env, st = self.env, self.env.stage
        if hasattr(st, "h_goal"):
            st.h_goal = self.height
        yaw = _yaw_of(env.me, env.data)
        st.face_yaw = float(_wrap(yaw + lead))
        st.cmd_world["face_yaw"] = st.face_yaw
        if hasattr(self.controls, "_set_velocity"):
            self.controls._set_velocity(v)        # (in the facing frame, as the stage keeps it)
        else:
            st.cmd_world["vel"] = v
        if hasattr(st, "still"):
            st.still = not (clock or v.any())

    def run(self, case: dict, seed: int, settle: float, secs: float) -> dict:
        from sumo.wrestler import A_GAIT, A_TWIST
        env, c = self.env, self.controls
        c.prepare(env)
        env.reset(seed=seed)
        c.begin(env)
        if hasattr(env.stage, "pushing"):
            env.stage.pushing = False
        d, w = env.data, env.me
        pel, chest = w.b["pelvis"], w.b["chest"]
        feet = [w.site["foot_l"], w.site["foot_r"]]
        v, clock = MOTIONS[case["motion"]]
        n_settle, n = int(round(settle / env.dt)), int(round(secs / env.dt))
        rec = {"pel": [], "chest": [], "xy": [], "feet": [], "vel": []}
        fell = False
        for i in range(n_settle + n):
            on = i >= n_settle
            self._command(v if on else np.zeros(2), case["lead"] if on else 0.0, clock if on else False)
            a = np.array(env.drive(0, self.policy, env.observe(0)), dtype=float)
            if on:
                if case["twist"] is not None:
                    a[A_TWIST] = case["twist"]
                a[A_GAIT.start + 2] += case["gait"]
            _, _, term, _, info = env.step(a)
            if info.get("fell") or env.fell(0):
                fell = on
                if not on:
                    return {"fell": True, "settle_fell": True}
                break
            if i >= n_settle - 1:
                rec["pel"].append(yaw_of_body(d, pel))
                rec["chest"].append(yaw_of_body(d, chest))
                rec["xy"].append(d.xpos[pel][:2].copy())
                rec["feet"].append(np.array([d.site_xpos[f][:2] for f in feet]))
                _, Rh, _ = w.heading(d)
                rec["vel"].append(Rh[:2, :2].T @ d.subtree_linvel[pel][:2])
            if term and not on:
                return {"fell": True, "settle_fell": True}
        if fell or len(rec["pel"]) < n:
            return {"fell": True}
        pel_y = np.unwrap(rec["pel"]) - rec["pel"][0]
        ch_y = np.unwrap(rec["chest"]) - rec["chest"][0]
        k = min(int(round(0.5 / env.dt)), len(pel_y) - 1)
        tw = np.unwrap(rec["chest"]) - np.unwrap(rec["pel"])
        tw = tw - tw[0]
        ft = np.array(rec["feet"])
        travel = float(np.linalg.norm(np.diff(ft, axis=0), axis=2).sum(axis=0).max())
        vel = np.array(rec["vel"][len(rec["vel"]) // 3:])
        return {"fell": False,
                "pel05": float(np.degrees(pel_y[k])), "pel": float(np.degrees(pel_y[-1])),
                "chest05": float(np.degrees(ch_y[k])), "chest": float(np.degrees(ch_y[-1])),
                "twist": float(np.degrees(np.mean(tw[len(tw) // 3:]))),
                "drift": float(np.linalg.norm(rec["xy"][-1] - rec["xy"][0])),
                "feet": travel, "vx": float(vel[:, 0].mean()), "vy": float(vel[:, 1].mean())}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--run")
    ap.add_argument("--which", default="latest")
    ap.add_argument("--model", help="a policy zip (its _vecnormalize.pkl beside it)")
    ap.add_argument("--wrestler", help="body (default: the run's)")
    ap.add_argument("--stage", default="crouch_walk")
    ap.add_argument("--seeds", type=int, default=8)
    ap.add_argument("--seed0", type=int, default=100)
    ap.add_argument("--settle", type=float, default=1.0)
    ap.add_argument("--secs", type=float, default=1.5)
    ap.add_argument("--height", type=float, default=1.0, help="hip height asked (x standing), crouch_walk")
    ap.add_argument("--leads", default="0,0.4,0.8")
    ap.add_argument("--only", help="comma-separated case names (or motions)")
    ap.add_argument("--json", help="write every episode's numbers here")
    args = ap.parse_args()

    from sumo.runs import current_ladder_run, parse_run
    run = args.run or current_ladder_run()
    wrestler = args.wrestler
    if args.model:
        zip_path = args.model
    else:
        zip_path = os.path.join(run_dirs.path(run), args.which + ".zip")
    if wrestler is None and run:
        wrestler = parse_run(run)[0]
    leads = [float(x) for x in args.leads.split(",")]
    todo = cases(leads)
    if args.only:
        keep = {s.strip() for s in args.only.split(",")}
        todo = [c for c in todo if c["name"] in keep or c["motion"] in keep]
    pr = Probe(zip_path, wrestler, args.stage, args.height)
    print(f"{zip_path}\nbody {wrestler or 'default'}, stage {args.stage}, hip height {args.height:g}, "
          f"{args.seeds} seeds, settle {args.settle:g} s, case {args.secs:g} s; + = left, the asked way")
    hdr = (f"{'case':22s} {'hips@0.5':>8s} {'hips':>6s} {'chest@.5':>8s} {'chest':>6s} {'twist':>6s} "
           f"{'deg/s':>6s} {'drift m':>7s} {'feet m':>6s} {'got m/s':>12s} {'falls':>5s}")
    print(hdr)
    allrows = {}
    for c in todo:
        rows = [pr.run(c, args.seed0 + s, args.settle, args.secs) for s in range(args.seeds)]
        allrows[c["name"]] = rows
        ok = [r for r in rows if not r["fell"]]
        falls = len(rows) - len(ok)
        if not ok:
            print(f"{c['name']:22s} {'(all fell)':>60s} {falls:5d}")
            continue
        m = {k: float(np.mean([r[k] for r in ok])) for k in ok[0] if k != "fell"}
        print(f"{c['name']:22s} {m['pel05']:8.1f} {m['pel']:6.1f} {m['chest05']:8.1f} {m['chest']:6.1f} "
              f"{m['twist']:6.1f} {m['pel'] / args.secs:6.1f} {m['drift']:7.2f} {m['feet']:6.2f} "
              f"{m['vx']:+5.2f},{m['vy']:+5.2f} {falls:5d}", flush=True)
    if args.json:
        with open(args.json, "w") as f:
            json.dump({"model": zip_path, "args": vars(args), "cases": allrows}, f, indent=1)


if __name__ == "__main__":
    main()
