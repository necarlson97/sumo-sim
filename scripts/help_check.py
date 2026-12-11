"""Checks for the hand-hold's action help and its imitation (docs/hand_holds.md).

A help that overrides the policy's actions (Stage.hand_hold_prior, carried out by
Stage.apply_help) wins episodes the policy didn't, and PPO credits the policy's own sampled
action, not the help's: overridden all the way, those dims learn nothing from the win. So
every override is declared per episode type in Stage.action_help ("imitate", "blend",
"unimitated: <why>"), and an imitated one is trained with train.py --imitate.

audit (the default): steps every stage with action help (one that overrides hand_hold_prior
or shape_action) at hand-hold 1 and 0.5, each episode type in turn, with a policy, and checks
each step that changed the policy's action:
  - it went through Stage.apply_help (a help writing the action some other way escapes the
    declaration and the imitation);
  - its episode type declares it in action_help;
  - an "imitate" help left an imitation target whose mask covers every dim it changed;
  - a "blend" help blended (at hand-hold 0.5 it never took over all the way).
Prints a table per stage and type; exits 1 on any failure.

    .venv\\Scripts\\python.exe scripts\\help_check.py [--stages drills_simple,crouch_walk] [--episodes 3] [--policy ZIP]

gap: does the help work in principle, and has the policy learnt it? Runs scripts/probe.py on
the same seeds three ways, helped (drills: the arm help forced on; other stages: hand_hold=1),
unhelped (forced off; hand_hold=0) and as the gate judges (--unassisted), then pairs them with
scripts/probe_stats.py. A help worth imitating wins helped; imitation working shows as the
unhelped and gate rates closing on it (TensorBoard train/imitate_gap shrinking alongside).

    .venv\\Scripts\\python.exe scripts\\help_check.py gap --goal pull [--n 48] [--seed 5000] [--model F:\\snap\\policy.zip] [--run RUN]

Snapshot latest.zip (with its _vecnormalize.pkl and rung_start.txt) to compare across a
change: it moves while the ladder trains.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

PY = sys.executable


def dim_names(mask) -> str:
    """Action dims as their groups (wrestler.A_*), e.g. 'targets[0-5] effort[0-1] gait'."""
    from sumo import wrestler as W
    groups = [("targets", W.A_TARGETS), ("effort", W.A_EFFORT), ("grip", W.A_GRIP),
              ("twist", slice(W.A_TWIST, W.A_TWIST + 1)), ("gaze", W.A_GAZE),
              ("foot_l", W.A_FOOT[0]), ("foot_r", W.A_FOOT[1]), ("pelvis", slice(W.A_PELVIS, W.A_PELVIS + 1)),
              ("gait", W.A_GAIT), ("height", slice(W.A_HEIGHT, W.A_HEIGHT + 1))]
    out = []
    for name, sl in groups:
        on = np.flatnonzero(np.asarray(mask)[sl])
        if len(on) == 0:
            continue
        n = sl.stop - sl.start
        out.append(name if len(on) == n else f"{name}[{','.join(map(str, on))}]")
    return " ".join(out) or "-"


def helped_stages() -> list[str]:
    """Stages with action help: their own hand_hold_prior or shape_action."""
    from sumo.stages import STAGES, Stage
    return [n for n, c in STAGES.items()
            if c.hand_hold_prior is not Stage.hand_hold_prior or c.shape_action is not Stage.shape_action]


def audit(args) -> int:
    import torch
    torch.set_num_threads(1)
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy

    pol = FrozenPolicy(args.policy)
    names = args.stages.split(",") if args.stages else helped_stages()
    fails = []
    print(f"policy {args.policy}")
    print(f"{'stage':16s} {'type':10s} {'hh':>4s} {'steps':>6s} {'helped':>7s} {'k':>5s} {'kind':28s} dims changed")
    for name in names:
        for hh in (1.0, 0.5):
            env = SumoEnv(name)
            st = env.stage
            types = list(st.episode_types()) or [None]
            for typ in types:
                env.set_dials({"hand_hold": hh})
                st.set_goal(typ)
                rows = []
                orig = st.shape_action

                def wrapped(e, a, _o=orig, _rows=rows, _st=st):
                    _st._help_dims = None
                    out = _o(e, a)
                    dims = None if _st._help_k <= 0.0 else _st._help_dims
                    _rows.append((np.array(a, dtype=np.float64), np.array(out, dtype=np.float64),
                                  float(_st._help_k), _st._imitate, _st.help_kind(), dims))
                    return out

                st.shape_action = wrapped
                n = 0
                for ep in range(args.episodes):
                    obs, _ = env.reset(seed=args.seed + ep)
                    while env.t < args.seconds:
                        obs, _, term, trunc, _ = env.step(env.drive(0, pol, obs))
                        n += 1
                        if term or trunc:
                            break
                del st.shape_action         # back to the class's
                changed_any = np.zeros(len(rows[0][0]) if rows else 1, dtype=bool)
                helped, ks, kinds = 0, [], set()
                bad = []
                for a, out, k, imi, kind, dims in rows:
                    ch = ~((a == out) | (np.isnan(a) & np.isnan(out)))
                    if not ch.any():
                        continue
                    helped += 1
                    changed_any |= ch
                    ks.append(k)
                    kinds.add(kind)
                    where = f"{name} {typ or '-'} hand_hold {hh}"
                    if k <= 0.0:
                        bad.append(f"{where}: changed {dim_names(ch)} outside Stage.apply_help")
                    elif dims is not None and (ch & ~dims).any():
                        bad.append(f"{where}: changed {dim_names(ch & ~dims)} besides what Stage.apply_help set")
                    elif kind is None:
                        bad.append(f"{where}: overrides {dim_names(ch)} but action_help doesn't declare this type")
                    elif kind == "imitate":
                        if imi is None:
                            bad.append(f"{where}: declared imitate but left no imitation target")
                        elif (ch & ~np.asarray(imi["mask"], dtype=bool)).any():
                            bad.append(f"{where}: changed {dim_names(ch & ~imi['mask'])} outside the imitation's mask")
                    elif imi is not None:
                        bad.append(f"{where}: declared {kind!r} but left an imitation target")
                    if kind == "blend" and hh < 1.0 and k >= 1.0:
                        bad.append(f"{where}: declared blend but took over all the way at hand_hold {hh}")
                kind_s = ", ".join(sorted(str(x) for x in kinds)) if kinds else "-"
                if len(kind_s) > 28:
                    kind_s = kind_s[:25] + "..."
                print(f"{name:16s} {str(typ or '-'):10s} {hh:4.1f} {n:6d} {helped / max(n, 1):7.0%} "
                      f"{(np.mean(ks) if ks else 0.0):5.2f} {kind_s:28s} {dim_names(changed_any) if helped else '-'}",
                      flush=True)
                seen = set()
                for b in bad:              # one line per distinct problem
                    if b not in seen:
                        seen.add(b)
                        fails.append(b)
    if fails:
        print(f"\n{len(fails)} problem(s):")
        for f in fails:
            print("  " + f)
        return 1
    print("\nall action help declared, imitated where declared")
    return 0


def gap(args) -> int:
    from sumo.runs import current_ladder_run, parse_run
    from sumo.stages import STAGES, Drills
    run = args.run or current_ladder_run()
    _, stage = parse_run(run)
    drills = issubclass(STAGES[stage], Drills)
    on, off = (["--helped", "on"], ["--helped", "off"]) if drills else \
        (["--set", "hand_hold=1"], ["--set", "hand_hold=0"])
    base = os.path.join(ROOT, "runs", "probe", f"help_gap_{args.goal or 'mix'}")
    common = ["--n", str(args.n), "--seed", str(args.seed), "--run", run]
    if args.goal:
        common += ["--goal", args.goal]
    if args.model:
        common += ["--model", args.model]
    else:
        common += ["--which", args.which]
    outs = []
    for tag, extra in (("helped", on), ("unhelped", off), ("gate", ["--unassisted"])):
        out = f"{base}_{tag}"
        outs.append(out)
        print(f"--- {tag}: probe.py {' '.join(common + extra)}", flush=True)
        r = subprocess.run([PY, os.path.join(ROOT, "scripts", "probe.py"), *common, *extra, "--out", out],
                           capture_output=True, text=True)
        if r.returncode:
            print(r.stdout[-2000:], r.stderr[-2000:])
            return r.returncode
        print("\n".join(r.stdout.strip().splitlines()[-2:]), flush=True)
    print("--- paired (base: helped)", flush=True)
    return subprocess.run([PY, os.path.join(ROOT, "scripts", "probe_stats.py"), *outs]).returncode


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", nargs="?", default="audit", choices=["audit", "gap"])
    ap.add_argument("--stages", default=None, help="audit: these stages (default: every stage with action help)")
    ap.add_argument("--episodes", type=int, default=3, help="audit: episodes per stage, type and hand-hold")
    ap.add_argument("--seconds", type=float, default=6.0, help="audit: each episode's length at most")
    from sumo import run_dirs     # (live or passed: wherever the rung's run is now)
    ap.add_argument("--policy", default=os.path.join(run_dirs.path("median_drills_simple"), "best.zip"),
                    help="audit: the policy that drives the episodes")
    ap.add_argument("--goal", default=None, help="gap: episode type")
    ap.add_argument("--n", type=int, default=48, help="gap: seeds per batch")
    ap.add_argument("--seed", type=int, default=5000)
    ap.add_argument("--run", default=None, help="gap: run folder (default: the ladder's current rung)")
    ap.add_argument("--model", default=None, help="gap: a policy zip (a snapshot: latest.zip moves while training)")
    ap.add_argument("--which", default="latest", choices=["best", "latest"])
    args = ap.parse_args()
    if args.mode == "audit":
        from sumo.full_speed import lower_priority
        lower_priority()             # below the ladder's training
        sys.exit(audit(args))
    sys.exit(gap(args))


if __name__ == "__main__":
    main()
