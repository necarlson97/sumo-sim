"""ONE-OFF MIGRATION (2026-11-22): move a policy onto the march-apart gait. Not a ladder rung.

The gait's marching was turned on by the walk command's size alone, so every policy holds a
small "back" command whichever way it walks, just to keep marching (catch footsteps). The march
action (wrestler.A_MARCH; "step effort" then) was added to take that over, but the gait's
engagement was max(|cmd| / lift_full, march): the command still marched by itself, so the
policy never took the march up (0.002 in the drills, 2026-11-22). gait.Gait.march_apart (then
step_apart) fades the command's share out: at 1 marching is the march's alone and the command only sets
direction and speed (docs/experiments.md "Step effort apart from the walk command").

A policy climbing the ladder from scratch would train on that gait from the start and never
need this. Ours learned on the old one, so this run moves it: walk_perturbed (the simplest
rung where walking and catch footsteps both matter, a clear signal) trained with a
"march_apart" dial 0 -> 1 on the rung's difficulty (so the fade only goes on as fast as the
policy keeps walking), rehearsing walk_perturbed's own list and every rung above it up to
drills_simple (that one at the difficulty it has got to) on 40% of the workers, anchored to
the starting policy there except for the walk command and march (--anchor-free gait).
Every worker's steps label the walk command with its intent, the command asking the gait
for the velocity the stage asks (INTENT_LABEL), so the command comes to say where A is
meant to go and the gait carries it there.
Every worker's wrestler A runs the same march_apart (env-wide, like the body dial); B keeps
the gait of whichever frozen policy drives it.

Done when, at march_apart 1 (the saved policy's pickle says 1, so every eval runs it there):
the difficulty has reached 1, walk_perturbed's gate passes, no rung from stand to
drills_simple is forgotten against the starting policy (the ladder's paired test, lost_to),
and the walk command steers the body (`authority`, AUTHORITY_MIN), which COMMAND_LED of
walk_perturbed's episodes train: the request hidden, handed to the policy as its walk command.
Each check goes to runs/step_apart/checks.jsonl. Handing the result to the ladder is by
hand (a NOTE in runs/ladder.log, then copying it in as drills_simple's latest.zip).

    python scripts/step_apart.py [--init F:\\path\\latest.zip] [--chunk 5e6] [--max-steps 40e6]
    python scripts/step_apart.py --report
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time

ap = argparse.ArgumentParser()
ap.add_argument("--init", default=None, help="policy zip to move (default: the ladder's drills_simple latest.zip)")
ap.add_argument("--chunk", type=float, default=5e6)
ap.add_argument("--max-steps", type=float, default=40e6)
ap.add_argument("--n-envs", type=int, default=12)
ap.add_argument("--check-only", action="store_true", help="the checks on the current latest.zip, no training")
ap.add_argument("--report", action="store_true")
args = ap.parse_args()
os.environ.setdefault("SUMO_WRESTLER", "median")

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

import ladder  # noqa: E402
from sumo import difficulty as diff_mod  # noqa: E402

STAGE = "walk_perturbed"
NAME = "step_apart"                 # the run (named before march_apart was)
RUN = os.path.join(ROOT, "runs", NAME)
CHECKS = os.path.join(RUN, "checks.jsonl")
TOP = "drills_simple"
names = [r["stage"] for r in ladder.LADDER]
CHECK_STAGES = names[:names.index(TOP) + 1]            # stand .. drills_simple
REHEARSE = list(ladder.BY_STAGE[STAGE]["rehearse"]) + names[names.index(STAGE) + 1:names.index(TOP) + 1]
DIALS = "push=0.4:0.6,body=0.5:1.0,march_apart=0:1"
# Every worker's steps label the walk command (forward, left) with its intent: the command
# asking the gait for the velocity the stage asks of A (env.SumoEnv.intent_label, train.py
# --intent-label, imitated with --imitate 1; stages that ask none, the drills and goto, get none).
# No action is overridden. History: v2 paid an "honest" command (matching the body's motion,
# Stage.gait_honest 0.15), too weak (0.015 a step of tracking's 0.36); v3/v4 labelled the body's
# motion instead, which follows the sway (v3) and a shove's drift (v4): a command copying the
# drift zeroes the gait's catch-step error. The intent is what the gait's command means.
INTENT_LABEL = 0.5
ladder.WRESTLER = "median"


def log(msg: str):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}"
    print(line, flush=True)
    with open(os.path.join(RUN, "step_apart.log"), "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def run_log(msg: str):
    """A line in the run's own runs/step_apart/ladder.log, in the ladder's format (train lines,
    "<stage>: after NM steps eval {...}"), which sumo/train_info.py reads in place of
    runs/ladder.log for this run: the live viewer's gate rows, chunk progress and charts."""
    with open(os.path.join(RUN, "ladder.log"), "a", encoding="utf-8") as fh:
        fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}\n")


def rows() -> list[dict]:
    if not os.path.exists(CHECKS):
        return []
    with open(CHECKS) as fh:
        return [json.loads(x) for x in fh if x.strip()]


def setup():
    os.makedirs(RUN, exist_ok=True)
    if os.path.exists(os.path.join(RUN, "start.zip")):
        return
    init = os.path.abspath(args.init or os.path.join(ROOT, "runs", "_live", f"median_{TOP}", "latest.zip"))
    ladder.copy_pair(init, os.path.join(RUN, "start.zip"))
    seed_march(os.path.join(RUN, "start.zip"))
    st = ladder.stage_status(TOP)          # drills_simple rehearsed where its own training has got to
    with open(os.path.join(RUN, "rehearse_dials.json"), "w") as fh:
        json.dump({TOP: {k: st[k] for k in ("values", "types") if st.get(k)}}, fh, indent=1)
    log(f"start: {init} -> {os.path.join(RUN, 'start.zip')}; rehearsing {', '.join(REHEARSE)}")
    lineage()


def lineage():
    """The starting policy's worked_on.json (the rungs it has trained on, from its ladder run),
    so the live viewer's ladder card marks the rungs above walk_perturbed this run rehearses."""
    dst = os.path.join(RUN, ladder.WORKED_FILE)
    src = os.path.join(ladder.run_dir(TOP), ladder.WORKED_FILE)
    if not os.path.exists(dst) and os.path.exists(src):
        shutil.copy(src, dst)


# Where the march starts (v2, after step_apart_v1 never took it up: output 0, noise
# 0.13 under the 0.1 dead zone): its output head is fitted so the march alone gives
# the engagement the walk command gave this policy (`seed_march`), over these stages' own
# episodes, so fading the command out hands the marching over to an action already doing it,
# and its noise is the other actions' (log_std SEED_LOG_STD)
SEED_STAGES = ("walk_perturbed", "walk_forward", "walk_backward", "strafe", "stand_perturbed",
               "crouch_walk", "harder_perturbed", "goto_opponent", "drills_simple")
SEED_LOG_STD = -1.0


def seed_march(path: str, episodes: int = 3):
    """Fit the policy's march output (wrestler.A_MARCH: action_net's row and bias) by
    ridge regression on its last hidden layer to 0.1 + 0.9 x the old engagement, min(1,
    |dead-zoned walk command| / lift_full) (0 where that's 0), over `episodes` of each
    SEED_STAGES stage run by the policy itself on the old gait; its log_std to SEED_LOG_STD.
    Rewrites `path` in place (its _vecnormalize.pkl unchanged). Logs the fit."""
    import numpy as np
    import torch
    from stable_baselines3 import PPO
    from sumo import roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    from sumo.wrestler import A_GAIT, A_MARCH
    pol = FrozenPolicy(path)
    net = pol.model.policy.mlp_extractor.policy_net
    X, Y = [], []
    for stage in SEED_STAGES:
        env = SumoEnv(stage, athletes=[roster.resolve_athlete("median")])
        p = env.me.gait.p
        for i in range(episodes):
            obs, _ = env.reset(seed=8000 + i)
            while True:
                with torch.no_grad():
                    X.append(net(torch.from_numpy(pol._norm(obs))[None]).numpy()[0])
                a = np.asarray(env.drive(0, pol, obs), dtype=float)
                c = env.me.gait.dead_zone(np.clip(a[A_GAIT], -1.0, 1.0), p.dead_zone)
                by = min(1.0, float(np.linalg.norm(c)) / p.lift_full)
                Y.append(0.1 + 0.9 * by if by > 0.0 else 0.0)
                obs, r, term, trunc, info = env.step(a)
                if term or trunc:
                    break
    X, Y = np.array(X), np.array(Y)
    Xb = np.hstack([X, np.ones((len(X), 1))])
    lam = 1e-2 * len(X)
    reg = lam * np.eye(Xb.shape[1])
    reg[-1, -1] = 0.0                                   # (the bias unpenalized)
    wb = np.linalg.solve(Xb.T @ Xb + reg, Xb.T @ Y)
    fit = Xb @ wb
    r2 = 1.0 - float(np.mean((fit - Y) ** 2) / max(np.var(Y), 1e-9))
    model = PPO.load(path, device="cpu")
    with torch.no_grad():
        model.policy.action_net.weight[A_MARCH] = torch.as_tensor(wb[:-1], dtype=model.policy.action_net.weight.dtype)
        model.policy.action_net.bias[A_MARCH] = float(wb[-1])
        model.policy.log_std[A_MARCH] = SEED_LOG_STD
    model.save(path)
    log(f"march seeded from the walk command's engagement: {len(Y)} steps over {', '.join(SEED_STAGES)}; "
        f"target mean {Y.mean():.2f}, fit mean {fit.mean():.2f}, R^2 {r2:.2f}, mean |error| {np.abs(fit - Y).mean():.3f}; "
        f"log_std {SEED_LOG_STD}")


def gait_stats(model: str, n: int = 8) -> dict:
    """walk_perturbed at its gate's dials, the model's own gait: the march it gives,
    how often the walk command's sign agrees with the body's motion along the heading, and
    its successes."""
    import numpy as np
    from sumo import roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    from sumo.wrestler import A_MARCH
    pol = FrozenPolicy(model)
    env = SumoEnv(STAGE, athletes=[roster.resolve_athlete("median")],
                  stage_kwargs={"push_scale": ladder.judged_at(ladder.BY_STAGE[STAGE])["push_difficulty"]})
    c, v, e, err, ok = [], [], [], [], 0
    for i in range(n):
        obs, _ = env.reset(seed=7000 + i)
        while True:
            a = np.asarray(env.drive(0, pol, obs), dtype=float)
            obs, r, term, trunc, info = env.step(a)
            w = env.me
            _, Rh, _ = w.heading(env.data)
            c.append(float(w.gait.cmd[0]))
            vb = (env.data.subtree_linvel[w.b["pelvis"]] @ Rh)[:2]
            v.append(float(vb[0]))
            err.append(float(np.linalg.norm(vb - w.gait.velocity(w.gait.cmd, w.k))))
            e.append(float(w.gait.march))
            if term or trunc:
                break
        ok += bool(diff_mod.episode_success(STAGE, term, trunc, info))
    c, v = np.array(c), np.array(v)
    moving = (np.abs(v) > 0.1) & (np.abs(c) > 0.05)
    return {"march_apart": pol.march_apart, "march": round(float(np.mean(e)), 3),
            "agree": round(float(np.mean(np.sign(c[moving]) == np.sign(v[moving]))), 3) if moving.any() else None,
            "cmd_back": round(float(np.mean(c < -0.05)), 3),
            "honest_err": round(float(np.mean(err)), 3),       # m/s, |v_body - v_cmd| (Stage.gait_honest)
            "success": f"{ok}/{n}"}


# Authority: what this migration is for. A later drill steers A by setting or imitating its walk
# command, so the body must go where the command says even when nothing else asks it to: on
# `stand` (nothing requested), the walk command pinned to each AUTHORITY_DIRS velocity (heading
# frame, m/s; the step effort and everything else the policy's own), the share of it the body
# takes up along it from AUTHORITY_SETTLE s on. The gate asks for AUTHORITY_MIN on average.
# Command-led episodes (Locomotion.command_led, COMMAND_LED of walk_perturbed's) train it
AUTHORITY_DIRS = {"back": (-0.3, 0.0), "left": (0.0, 0.2), "forward": (0.3, 0.0)}
AUTHORITY_SETTLE = 1.0
AUTHORITY_MIN = 0.5
COMMAND_LED = 0.25


def authority(model: str, n: int = 4) -> dict:
    """Per AUTHORITY_DIRS direction and on average: the body's velocity along the pinned walk
    command's over its speed (1: does what the command says; 0: ignores it; < 0: goes against)."""
    import numpy as np
    from sumo import roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    from sumo.wrestler import A_GAIT
    pol = FrozenPolicy(model)
    env = SumoEnv("stand", athletes=[roster.resolve_athlete("median")])
    out = {}
    for name, v in AUTHORITY_DIRS.items():
        v = np.asarray(v, dtype=float)
        u = v / np.linalg.norm(v)
        took = []
        for i in range(n):
            obs, _ = env.reset(seed=7500 + i)
            while True:
                a = np.array(env.drive(0, pol, obs), dtype=float)
                a[A_GAIT.start:A_GAIT.start + 2] = env.me.gait.command_for(v, env.me.k)
                obs, r, term, trunc, info = env.step(a)
                if env.t >= AUTHORITY_SETTLE:
                    w = env.me
                    _, Rh, _ = w.heading(env.data)
                    took.append(float((env.data.subtree_linvel[w.b["pelvis"]] @ Rh)[:2] @ u) / float(np.linalg.norm(v)))
                if term or trunc:
                    break
        out[name] = round(float(np.mean(took)), 3) if took else None
    vals = [x for x in out.values() if x is not None]
    out["mean"] = round(float(np.mean(vals)), 3) if vals else None
    return out


def check(model: str, steps: int) -> dict:
    """Every rung's gate on `model`, against the starting policy's (measured once). Kept as
    the ladder keeps a detour's: forward.json ("baseline", "history"), and walk_perturbed's
    own eval as an "after NM steps eval" line in the run's ladder.log (run_log)."""
    fwd_path = os.path.join(RUN, ladder.FORWARD_FILE)
    state_f = ladder.load_state(fwd_path, {})
    base = state_f.get("baseline", {})
    todo = [s for s in CHECK_STAGES if s not in base]
    if todo:
        log(f"baseline: {', '.join(todo)} on start.zip (old gait)")
        base.update(dict(zip(todo, (ladder.rounded(r) for r in
                                    ladder._eval_many([(s, os.path.join(RUN, "start.zip")) for s in todo])))))
        state_f["baseline"], state_f["baseline_model"] = base, os.path.join(RUN, "start.zip")
        ladder.save_state(fwd_path, state_f)
    res = dict(zip(CHECK_STAGES, ladder._eval_many([(s, model) for s in CHECK_STAGES])))
    forgot, hist = {}, {}
    for s in CHECK_STAGES:
        r = ladder.BY_STAGE[s]
        lost, how = ladder.lost_to(res[s], base[s], r)
        if lost:
            forgot[s] = how
        if s != STAGE:              # (its own gate is the card's main rows)
            hist[s] = {"success": round(float(res[s]["success"]), 3),
                       "gate_score": round(float(ladder.gate_score(r, res[s])), 3),
                       "baseline_gate_score": round(float(ladder.gate_score(r, base[s])), 3),
                       "forgotten": lost, "baseline_success": round(float(base[s]["success"]), 3), "by": how}
    own = res[STAGE]
    state = diff_mod.load(RUN) or {}
    shown = ladder.shown(own)
    shown["difficulty"] = round(float(state.get("difficulty", 0.0)), 4)
    run_log(f"{STAGE}: after {steps / 1e6:.0f}M steps eval {json.dumps(shown)}")
    state_f.setdefault("history", []).append({"model": model, "t": time.strftime("%Y-%m-%d %H:%M:%S"),
                                              "stages": hist})
    ladder.save_state(fwd_path, state_f)
    row = {"steps": steps, "time": time.strftime("%Y-%m-%d %H:%M:%S"),
           "difficulty": round(float(state.get("difficulty", 0.0)), 3),
           "gate": ladder.passes(ladder.BY_STAGE[STAGE], own), "forgotten": forgot,
           "success": {s: round(float(res[s]["success"]), 3) for s in CHECK_STAGES},
           "base_success": {s: round(float(base[s]["success"]), 3) for s in CHECK_STAGES},
           "gait": gait_stats(model), "authority": authority(model)}
    with open(CHECKS, "a") as fh:
        fh.write(json.dumps(row) + "\n")
    log(f"@ {steps / 1e6:.0f}M: difficulty {row['difficulty']}  {STAGE} gate {'met' if row['gate'] else 'not met'}  "
        f"forgotten {forgot or 'none'}  gait {row['gait']}  authority {row['authority']}")
    return row


def train(steps_done: int) -> None:
    init = os.path.join(RUN, "latest.zip") if steps_done else os.path.join(RUN, "start.zip")
    state = diff_mod.load(RUN)
    diff = state["difficulty"] if state else 0.0
    cmd = [sys.executable, os.path.join(ROOT, "scripts", "train.py"), "--stage", STAGE, "--run-name", NAME,
           "--steps", str(int(args.chunk)), "--init", init,
           "--rehearse", ",".join(REHEARSE), "--rehearse-teacher", "--rehearse-frac", str(ladder.FORWARD_REHEARSE_FRAC),
           "--rehearse-dials", os.path.join(RUN, "rehearse_dials.json"),
           "--anchor", str(ladder.FORWARD_ANCHOR), "--anchor-free", "gait",
           "--teacher", "--kl-lr", str(ladder.KL_TARGET),
           "--mirror", str(ladder.MIRROR), "--mirror-ramp", "2000000",
           "--dials", DIALS, "--difficulty", str(diff), "--shared-difficulty",
           "--imitate", "1.0", "--intent-label", str(INTENT_LABEL),
           "--stage-set", f"command_led={COMMAND_LED}",
           "--difficulty-up", str(ladder.DIFFICULTY_UP), "--difficulty-down", str(ladder.DIFFICULTY_DOWN),
           "--backslide", str(ladder.BACKSLIDE), "--difficulty-max", "1.0", "--no-best",
           "--n-envs", str(args.n_envs), "--torch-threads", "4", "--wrestler", "median"]
    log("train: " + " ".join(cmd[2:]))
    run_log(f"train {STAGE}: " + " ".join(cmd[2:]))
    with open(os.path.join(RUN, "train.log"), "a") as fh:
        subprocess.run(cmd, cwd=ROOT, stdout=fh, stderr=subprocess.STDOUT, check=True)


def report():
    for r in rows():
        drop = {s: f"{r['base_success'][s]:.2f}->{r['success'][s]:.2f}" for s in CHECK_STAGES
                if abs(r["success"][s] - r["base_success"][s]) >= 0.1}
        print(f"{r['steps'] / 1e6:4.0f}M  difficulty {r['difficulty']:.2f}  gate {'met' if r['gate'] else '-'}  "
              f"forgotten {list(r['forgotten']) or '-'}  gait {r['gait']}  authority {r.get('authority')}\n       moved: {drop or '-'}")


def main():
    setup()
    lineage()
    done = [r["steps"] for r in rows()]
    steps = max(done, default=0)
    if args.check_only:
        check(os.path.join(RUN, "latest.zip" if steps else "start.zip"), steps)
        return
    from sumo import ladder_pid
    # restarted mid-run: a chunk whose train line is logged but not yet checked (still
    # training, or trained and not checked) is waited for and checked, not trained again
    started = 0
    if os.path.exists(os.path.join(RUN, "ladder.log")):
        with open(os.path.join(RUN, "ladder.log"), encoding="utf-8") as fh:
            started = sum(f"  train {STAGE}: " in ln for ln in fh)
    pending = started > len(done)
    if pending:
        log("a chunk is logged but not checked yet: "
            + ("waiting for its train.py, then " if ladder_pid.trainer_alive(RUN) else "")
            + "checking it before training on")
    while steps < args.max_steps:
        if pending:
            while ladder_pid.trainer_alive(RUN):
                time.sleep(30)
            pending = False
        else:
            train(steps)
        # this script counts as training the run between chunks too (its checks), so the
        # live viewer's header stays "training" as it does through a ladder's evals
        ladder_pid.write_trainer(RUN)
        steps += int(args.chunk)
        row = check(os.path.join(RUN, "latest.zip"), steps)
        if (row["difficulty"] >= 1.0 and row["gate"] and not row["forgotten"]
                and (row["authority"]["mean"] or 0.0) >= AUTHORITY_MIN):
            with open(os.path.join(RUN, "DONE"), "w") as fh:
                json.dump(row, fh, indent=1)
            log("DONE: at march_apart 1, walk_perturbed passes, nothing is forgotten and the walk command steers the body. Hand "
                "runs/step_apart/latest.zip to the ladder by hand (NOTE in runs/ladder.log)")
            return
    log(f"not done within {args.max_steps / 1e6:.0f}M steps: a human look")


if __name__ == "__main__":
    report() if args.report else main()
