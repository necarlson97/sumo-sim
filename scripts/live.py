"""Keep replays/live.json fresh with episodes from the newest policy, while
training runs. Pair it with the Godot viewer's live mode:

  .venv/bin/python scripts/live.py                       # follow the ladder's current rung
  gd-godot-engine-snapcraft --path godot_viewer -- --live

  .venv/bin/python scripts/live.py --run median_stand --which best
  .venv/bin/python scripts/live.py --which latest --interval 20

Which policy: by default the run a live ladder process is climbing, else the run
whose policy was saved last (a run outside the ladder too, e.g. scripts/step_apart.py's
while the ladder is paused), else the ladder's last rung by runs/ladder.log; --run NAME
picks one. A ladder run is named <wrestler>_<stage> and shown at its rung's dials; any
other run is read from its run_info.json (train.py writes it: stage, wrestler, dials,
stage_set) and shown at its own difficulty.json's dials.
The policy reloads whenever its zip changes on disk (latest.zip: every 250k
training steps; best.zip: whenever training, or on a rung with a difficulty the
ladder's gate eval, finds a better one). With no best.zip yet it shows latest.zip.

Episodes get the training curriculum as of the policy's step on its rung
(Stage.set_progress: e.g. the walk's assisted / walking starts), so what you see
is what training is seeing; --unassisted shows the stage's own starts instead,
as the ladder's evals do.

Runs niced on one thread, recording an episode and then sleeping, so it takes
almost nothing away from training.

Goals: the replay's meta lists what the stage can ask for ("goals", from
Stage.goals(): the stage's episode types, e.g. stand still / walk forward / strafe
left / shikiri rise), and the viewer's
number keys write the one to show into live_goal.json beside the replay
({"goal": "backward"}, "" = the stage's own random mix). A new request cuts the
wait (and any episode being recorded) short, so the next replay shows it.

Fails only: the viewer's L key adds "fails_only": true to live_goal.json. Each
finished episode is then judged as the gate judges it (difficulty.episode_success);
a pass is thrown away and the next episode starts at once, without the real-time
sleep, until one fails. Only failures reach the viewer, with how many passes were
skipped on the way (meta "fails_only"). A search that finds none within
--fail-search seconds sends its last episode anyway, marked found: false, so the
viewer never waits forever on a policy that hardly fails.

Help: drills with an all-or-nothing arm help per episode (Drills._helped, drawn at
reset from the hand-hold dial) can have it forced: --helped on|off, or the viewer's
K key, which cycles live_goal.json's "helped" through on / off / "" (as drawn, or
--helped if given). The replay's meta "helped" says what the episode had (null: the
stage has no such help), "helped_forced" whether it was forced.

Past rungs: the viewer's ladder card (click a rung below the one being climbed, or
one above a detour its policy worked on) writes "stage" into live_goal.json. Episodes
are then that rung's stage, played by the same policy (best / latest of the run being
followed), as its rehearsal workers see it: a passed rung finished (SumoEnv rehearsal:
curricula done, the stage's own top dials, no hand-hold), a rung worked on but not
passed with curricula done at its own difficulty.json's dials (rehearsing forward); the body at the followed rung's body
difficulty. The goals (number keys) are that stage's. Clicking the rung being climbed
(or "" in the file) goes back. The replay's meta "stage" is the stage shown, "own_stage"
the run's, "stage_req" the request.

live_status.json beside the replay says which run a ladder process is climbing
right now (watch_ladder(), by the ladder's pid: sumo/ladder_pid.py), within half a
second of it starting, moving on or stopping; the viewer's header icon shows it.
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from sumo import difficulty as difficulty_mod  # noqa: E402
from sumo import run_dirs  # noqa: E402
from sumo.stages import CURRICULUM  # noqa: E402

RUNS = os.path.join(ROOT, "runs")


def parse_run(run: str) -> tuple[str | None, str]:
    """'median_shikiri_rise' -> ('median', 'shikiri_rise'); 'stand' -> (None, 'stand')."""
    for st in sorted(CURRICULUM, key=len, reverse=True):
        if run == st:
            return None, st
        if run.endswith("_" + st):
            return run[: -len(st) - 1], st
    raise ValueError(f"can't tell which stage run '{run}' is")


def current_ladder_run() -> str | None:
    path = os.path.join(RUNS, "ladder.log")
    if not os.path.exists(path):
        return None
    for line in reversed(open(path).read().splitlines()):
        if "--run-name" in line:
            return line.split("--run-name", 1)[1].split()[0]
    return None


def run_info(run: str) -> dict | None:
    """runs/<run>/run_info.json (train.py writes it every chunk: stage, wrestler, dials,
    stage_set), or None. How a run outside the ladder (its name not <wrestler>_<stage>,
    e.g. scripts/step_apart.py's "step_apart") is followed."""
    try:
        with open(os.path.join(run_dirs.path(run), "run_info.json")) as f:
            info = json.load(f)
        return info if info.get("stage") in CURRICULUM else None
    except (OSError, ValueError, AttributeError):
        return None


def _finite(x):
    """`x` with every non-finite float (NaN, inf) in it, nested, as None."""
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, dict):
        return {k: _finite(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_finite(v) for v in x]
    return x


def run_spec(run: str) -> tuple[str | None, str, dict | None]:
    """(wrestler, stage, run_info): from a ladder run's name, else its run_info.json.
    A ladder run (named <wrestler>_<stage>) takes its dials from the ladder's rung; any
    other from its own run_info and difficulty.json."""
    try:
        wrestler, stage = parse_run(run)
        return wrestler, stage, None
    except ValueError:
        info = run_info(run)
        if info is None:
            raise
        return info.get("wrestler") or None, info["stage"], info


def newest_run(which: str) -> str | None:
    zips = glob.glob(os.path.join(RUNS, "*", f"{which}.zip")) + glob.glob(os.path.join(run_dirs.LIVE, "*", f"{which}.zip"))
    zips = [z for z in zips if parse_ok(os.path.basename(os.path.dirname(z)))]
    return os.path.basename(os.path.dirname(max(zips, key=os.path.getmtime))) if zips else None


def parse_ok(run: str) -> bool:
    try:
        run_spec(run)
        return True
    except ValueError:
        return False


def default_run(which: str) -> str | None:
    """The run to follow without --run: the one a live ladder process is climbing; else
    the run whose policy was saved last (ladder or not: a one-off like step_apart.py's
    while the ladder is paused); else the ladder's last rung by its log."""
    from sumo import ladder_pid
    return ladder_pid.running() or newest_run(which) or current_ladder_run()


def watch_ladder(path: str, every: float = 0.5) -> None:
    """In a thread: keep `path` (live_status.json beside live.json) saying which run
    a live ladder process is climbing ({"ladder_run": run}, null with no ladder
    running; sumo/ladder_pid.py) and which runs any train.py is training now
    ("training_runs", ladder or not), rewritten the moment that changes. The viewer
    compares them with the run its replay came from for the header icon."""
    import atexit
    import threading
    from sumo import ladder_pid

    def loop():
        last = ...
        while True:
            # the ladder's run, and every run a train.py is training now (ladder or not)
            now = (ladder_pid.running(), ladder_pid.training_runs())
            if now != last:
                tmp = path + ".tmp"
                try:
                    with open(tmp, "w") as f:
                        json.dump({"ladder_run": now[0], "training_runs": now[1]}, f)
                    replace_retrying(tmp, path)
                    last = now
                except OSError:
                    pass
            time.sleep(every)

    def stop():              # without live.py nobody keeps it true
        try:
            os.remove(path)
        except OSError:
            pass

    threading.Thread(target=loop, daemon=True).start()
    atexit.register(stop)


def read_goal(path: str) -> tuple[float, str, bool, str, str]:
    """(mtime, requested goal, fails only, helped, stage) from the viewer's request file;
    goal '' = random, helped "on" / "off" / '' = as drawn, stage '' = the run's own."""
    try:
        mtime = os.path.getmtime(path)
        with open(path) as f:
            req = json.load(f)
        helped = str(req.get("helped") or "")
        stage = str(req.get("stage") or "")
        return (mtime, str(req.get("goal") or ""), bool(req.get("fails_only")),
                helped if helped in ("on", "off") else "", stage if stage in CURRICULUM else "")
    except (OSError, ValueError, AttributeError):
        return 0.0, "", False, "", ""


def shown_goal(stage) -> str:
    """Which goal an episode actually asks for (the mode, with the strafe side, or
    an episode type that isn't a mode, like shikiri)."""
    mode = getattr(stage, "mode", "")
    kind = getattr(stage, "ep_type", None)
    if kind and kind != mode and kind in dict(stage.goals()):
        return kind
    if mode == "strafe":
        return "strafe_left" if stage.v_cmd[1] > 0 else "strafe_right"
    return mode


def lower_priority() -> None:
    """Run below normal priority so training keeps the CPU (best effort, any OS)."""
    try:
        if hasattr(os, "nice"):
            os.nice(10)
        elif sys.platform == "win32":
            import ctypes
            from ctypes import wintypes
            BELOW_NORMAL_PRIORITY_CLASS = 0x4000
            k32 = ctypes.windll.kernel32
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            k32.SetPriorityClass.argtypes = (wintypes.HANDLE, wintypes.DWORD)
            k32.SetPriorityClass(k32.GetCurrentProcess(), BELOW_NORMAL_PRIORITY_CLASS)
    except (OSError, AttributeError):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default=None, help="run folder to follow (default: a running ladder's rung, else the "
                    "run saved last, else the ladder's last rung); any train.py run, ladder or not")
    ap.add_argument("--which", default="best", choices=["best", "latest"])
    ap.add_argument("--out", default=os.path.join(ROOT, "replays", "live.json"))
    ap.add_argument("--interval", type=float, default=None,
                    help="seconds between episodes (default: the episode's own length, i.e. real time)")
    ap.add_argument("--unassisted", action="store_true",
                    help="the stage's own starts, without the training curriculum (as ladder evals)")
    ap.add_argument("--median", action="store_true",
                    help="always the run's own body, not a random one from the rung's body randomization")
    ap.add_argument("--helped", choices=["on", "off"], default=None,
                    help="force a drill's arm help (Drills._helped) whatever the hand-hold dial drew; "
                         "the viewer's K overrides it")
    ap.add_argument("--fail-search", type=float, default=90.0,
                    help="fails-only mode: seconds to look for a failure before sending a pass anyway")
    args = ap.parse_args()

    lower_priority()
    import torch
    torch.set_num_threads(1)
    import random
    from sumo import roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    from sumo.replay import export_replay
    from sumo.train_info import _num_timesteps, chunk_eta, side_bars, summarize
    from sumo.wrestler import gait_params
    import ladder

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    goal_path = os.path.join(os.path.dirname(args.out), "live_goal.json")
    goal_seen = read_goal(goal_path)
    watch_ladder(os.path.join(os.path.dirname(args.out), "live_status.json"))
    loaded = (None, None)          # (zip path, mtime)
    rung_steps = None              # the loaded policy's steps on its rung (None: unknown)
    policy = env = None
    training = {}
    env_key = None
    episode = 0
    search = None                  # fails only: {"t0": start, "skipped": passes thrown away}
    seeds = random.Random()
    while True:
        run = args.run or default_run(args.which)
        zp = os.path.join(run_dirs.path(run), f"{args.which}.zip") if run else None
        if zp and not os.path.exists(zp) and args.which == "best":
            # no best.zip yet (a rung with a difficulty picks one only after its first
            # chunk's gate eval): show the newest weights meanwhile
            alt = os.path.join(os.path.dirname(zp), "latest.zip")
            if os.path.exists(alt):
                zp = alt
        if not zp or not os.path.exists(zp):
            print(f"waiting for {zp or 'a run'} ...", flush=True)
            time.sleep(10)
            continue
        mtime = os.path.getmtime(zp)
        if loaded != (zp, mtime):
            try:
                policy = FrozenPolicy(zp)
            except Exception as e:          # caught mid-save: try again shortly
                print(f"couldn't load {zp} yet ({e.__class__.__name__}), retrying", flush=True)
                time.sleep(5)
                continue
            loaded = (zp, mtime)
            # steps this policy had trained on its rung, as train.py counts them
            # for Stage.set_progress (run_dir/rung_start.txt: where the rung began)
            rung_steps = None
            try:
                with open(os.path.join(os.path.dirname(zp), "rung_start.txt")) as f:
                    rung_steps = max(0, _num_timesteps(zp) - int(f.read().strip()))
            except (OSError, TypeError, ValueError):
                pass
            try:
                # NaN / inf as null: the replay is JSON, which Godot won't parse with them
                # (TensorBoard's train/imitate_gap is NaN in a rollout with no helped step)
                training = _finite(summarize(zp, run_spec(run)[1]))
            except Exception as e:          # the card is a nicety; never stop the replays for it
                print(f"no training summary ({e.__class__.__name__}: {e})", flush=True)
                training = {}
            search = None           # a new policy: count its passes afresh
            print(f"{time.strftime('%H:%M:%S')}  loaded {os.path.relpath(zp, ROOT)} "
                  f"(saved {time.strftime('%H:%M:%S', time.localtime(mtime))})", flush=True)

        wrestler, stage, info = run_spec(run)
        own_stage, own_info = stage, info
        # a past rung asked for by the viewer: its stage, the same policy (module docstring)
        goal_seen = read_goal(goal_path)
        past = bool(goal_seen[4]) and goal_seen[4] != own_stage
        if past:
            stage, info = goal_seen[4], None
            ladder.WRESTLER = wrestler
            passed = os.path.exists(os.path.join(ladder.run_dir(stage), "PASSED"))
        if env_key != (run, wrestler, stage, past):
            kw = {"stage_set": dict(info.get("stage_set") or {})} if info else {}
            # stages.find_policy reads this to pick wrestler B's policy (an opponent
            # stage's opponent_stage, e.g. goto_opponent's harder_perturbed) from
            # runs/<wrestler>_<stage>, as train.py / ladder.py set it; without it B
            # found none and got a zero action, collapsing at once
            if wrestler:
                os.environ["SUMO_WRESTLER"] = wrestler
            rung = ladder.BY_STAGE.get(stage, {})
            if rung.get("opponent"):
                ladder.WRESTLER = wrestler
                opp = ladder.best_of(rung["opponent"])
                if opp:
                    kw["opponent_path"] = opp
            athletes = [roster.resolve_athlete(wrestler)] if wrestler else None
            # a past rung runs as rehearsal workers run it: curricula finished
            env = SumoEnv(stage, stage_kwargs=kw, record=True, athletes=athletes, rehearsal=past)
            if hasattr(env.stage, "full_shikiri_prob"):
                env.stage.full_shikiri_prob = 1.0      # show the real task
            env_key = (run, wrestler, stage, past)
        # the run's walk command intent labels (train.py --intent-label; run_info.json, ladder run
        # or not, re-read each episode as each chunk rewrites it), so the replays log them as
        # training sees them ("train" "imitate": the body card's imitation rings; "honest_label" until v5)
        _ri = run_info(run) or {}
        env.set_intent_label(float(_ri.get("intent_label", _ri.get("honest_label")) or 0.0))
        # and its $SUMO_* stage switches (stages.SWITCHES: early cut, goto capture / walk command), so
        # its episodes are cut, commanded and paid as training's; runs from before 2026-12-04 record
        # none, and play with every switch off
        from sumo import stages as _stages
        for _s in env.stages:
            _stages.apply_switches(_s, _ri.get("switches") or {})

        # the footstep generator's tuned settings, re-read if data/gait_params.json changed
        # (this process runs for days; training picks changes up at its next chunk)
        p = gait_params(reload=True)
        if _ri.get("gait_set"):          # and the run's own $SUMO_GAIT_SET over them (train.py run_info)
            import copy as _copy
            p = _copy.copy(p)
            p.update(**{k: float(v) for k, v in (kv.split("=") for kv in _ri["gait_set"].split(",") if kv)})
        for w in env.wrestlers:
            w.gait.p = p

        # body randomization: a made-up wrestler from the range the rung trains on now
        # (runs/<run>/body_dr.json, written when the ladder trains a randomized chunk;
        # without it the run trained on its own body alone)
        ladder.WRESTLER = wrestler
        rung = ladder.BY_STAGE.get(stage)
        own_rung = ladder.BY_STAGE.get(own_stage)
        if info is not None:          # not a ladder run: its own dials and difficulty, not the rung's
            difficulty = own_run_dials(env, run, info, args)
            rung = None
        else:
            difficulty = None
        if past and own_info is not None:      # a one-off's body: its own dials' (rehearsal shares it)
            d = difficulty_mod.parse_dials(own_info.get("dials") or "")
            difficulty = None if args.median or "body" not in d else difficulty_mod.dial_values(
                {"body": d["body"]}, 1.0 if args.unassisted else
                float((difficulty_mod.load(run_dirs.path(run)) or {}).get("difficulty", 0.0)))["body"]
        elif past:                             # the followed rung's body, as its rehearsal workers get
            difficulty = (ladder.body_difficulty(own_rung) if own_rung and not args.median and
                          (os.path.exists(ladder.dr_state_path(own_stage)) or
                           os.path.exists(os.path.join(ladder.run_dir(own_stage), "difficulty.json"))) else None)
        randomized = os.path.exists(ladder.dr_state_path(stage)) or \
            os.path.exists(os.path.join(ladder.run_dir(stage), "difficulty.json"))
        if rung and not past and not args.median and randomized:
            difficulty = ladder.body_difficulty(rung)
        if not difficulty and env.body_difficulty:   # randomization just ended: back to the run's own body
            env.set_athletes([roster.resolve_athlete(wrestler)] if wrestler else [])
        env.set_body_difficulty(difficulty or 0.0)
        if info is not None:
            per = (difficulty_mod.load(run_dirs.path(run)) or {}).get("types") if not args.unassisted else None
            env.set_type_dials({t: {k: v for k, v in e.get("values", {}).items() if k != "body" or difficulty}
                                for t, e in per.items()} if per else None)
        # the rung's other difficulty dials (hand-hold, shoves, depth, ...) where the
        # ladder has them now, as training sets them (train.py set_dials); without
        # this the stage kept its class defaults, the tops: no hand-hold at all.
        # --unassisted keeps those tops (what the gate judges at), and so does a passed past rung
        if past and passed:
            rung = None
        if rung and not args.unassisted:
            d = {k: v for k, v in ladder.dials(rung).items() if k != "body"}
            if d:
                env.set_dials(difficulty_mod.dial_values(d, ladder.rung_difficulty(rung)))
        # a difficulty per episode type (sumo/difficulty.py TypedAdapter): each episode
        # at its own type's dials, as training runs it (the body's only if randomized)
        if info is None:
            per = None
            if rung and not args.unassisted:
                per = (difficulty_mod.load(ladder.run_dir(stage)) or {}).get("types")
            env.set_type_dials({t: {k: v for k, v in e.get("values", {}).items() if k != "body" or difficulty}
                                for t, e in per.items()} if per else None)

        goals = env.stage.goals()
        goal = goal_seen[1] if goal_seen[1] in dict(goals) else ""
        env.stage.set_goal(goal or None)
        if rung_steps is not None and not args.unassisted and not past:
            env.set_progress(rung_steps)     # (the steps count the followed rung's, not a past one's)
        fails_only = goal_seen[2]
        if not fails_only:
            search = None
        elif search is None:
            search = {"t0": time.time(), "skipped": 0}
        # a fresh seed each episode: a fails-only search can start several a second
        obs, _ = env.reset(seed=seeds.randrange(2**31))
        # forced arm help: the viewer's request, else --helped (drawn at reset; set
        # before the first step, as probe.py does)
        helped_req = goal_seen[3] or args.helped or ""
        has_help = hasattr(env.stage, "_helped")
        if helped_req and has_help:
            env.stage._helped = helped_req == "on"
        ret = 0.0
        values = [policy.value(obs)]
        cut = False
        while True:
            obs, r, term, trunc, info = env.step(env.drive(0, policy, obs))
            values.append(policy.value(obs))
            ret += r
            if term or trunc:
                break
            if len(values) % 25 == 0 and read_goal(goal_path) != goal_seen:
                cut = True              # the viewer asked for something else: record that instead
                break
        if cut:
            search = None
            continue
        success = difficulty_mod.episode_success(stage, term, trunc, info)
        found = None
        if search is not None:
            if success and time.time() - search["t0"] < args.fail_search:
                search["skipped"] += 1
                if search["skipped"] % 10 == 0:
                    print(f"{time.strftime('%H:%M:%S')}  fails only: {search['skipped']} passes skipped, "
                          f"still looking", flush=True)
                continue
            found = not success
        episode += 1
        meta = {"stage": stage, "own_stage": own_stage, "stage_req": goal_seen[4],
                "past_rung": ("passed" if passed else "worked") if past else None, "model": os.path.relpath(zp, ROOT), "live": True, "episode": episode,
                "policy_saved": time.strftime("%H:%M:%S", time.localtime(mtime)),
                "result": "fell" if info.get("fell") else (("cut" if info.get("cut") else "time limit") if trunc else "ended"),
                "success": bool(success),
                "fails_only": None if search is None else
                {"skipped": search["skipped"], "found": found,
                 "seconds": round(time.time() - search["t0"], 1)},
                "return": round(ret, 1), "training": training,
                "rung_steps": None if args.unassisted or past else rung_steps,
                "goals": [list(g) for g in goals], "goal": goal, "goal_shown": shown_goal(env.stage),
                "helped": bool(env.stage._helped) if has_help else None,
                "helped_forced": bool(helped_req) and has_help, "helped_req": goal_seen[3],
                "body": body_meta(env, difficulty)}
        try:            # when the ladder's chunk underway should end (the training card shows it)
            ch = chunk_eta(run, own_stage)
        except Exception:
            ch = None
        if ch:
            meta["chunk"] = ch
        try:            # one-off schedules the run is in (the body schedule's level ...), under the chunk bars
            bars = side_bars(run)
        except Exception:
            bars = []
        if bars:
            meta["side_bars"] = bars
        tmp = args.out + ".tmp"
        export_replay(env, env.frames, tmp, meta, values=values)
        replace_retrying(tmp, args.out)         # atomic: the viewer never sees half a file
        search = None if search is None else {"t0": None, "skipped": 0}
        b = meta["body"]
        print(f"{time.strftime('%H:%M:%S')}  episode {episode}: {stage} {meta['goal_shown']}"
              + (f" (past rung, {meta['past_rung']}; policy of {own_stage})" if past else "")
              + ("" if meta["helped"] is None else (" helped" if meta["helped"] else " unhelped")
                 + (" (forced)" if meta["helped_forced"] else ""))
              + f" {env.t:.1f}s "
              f"{meta['result']}, return {ret:.0f}  ({b['height_cm']:.0f} cm, {b['weight_kg']:.0f} kg"
              + (f", {' '.join(b['traits'])}" if b["traits"] else "") + ")"
              + ("" if found is None else f"  [fails only: {meta['fails_only']['skipped']} pass(es) skipped"
                 + ("" if found else ", no failure found") + "]"), flush=True)
        wake = time.time() + (args.interval if args.interval is not None else max(env.t, 2.0))
        while time.time() < wake and read_goal(goal_path) == goal_seen:
            time.sleep(0.25)            # a new goal request ends the wait
        if search is not None:
            search["t0"] = time.time()  # the next failure search starts after the wait


def own_run_dials(env, run: str, info: dict, args) -> float | None:
    """A run outside the ladder (run_info.json): its dials where its own training has got
    to (its difficulty.json), as train.py sets them; with --unassisted their tops (the
    dials at difficulty 1). Returns the body difficulty (None: the run's own body)."""
    dials = difficulty_mod.parse_dials(info.get("dials") or "")
    if not dials:
        return None
    state = difficulty_mod.load(run_dirs.path(run)) or {}
    vals = difficulty_mod.dial_values(dials, 1.0 if args.unassisted else float(state.get("difficulty", 0.0)))
    body = vals.pop("body", None)
    if vals:
        env.set_dials(vals)
    return None if args.median else body


def body_meta(env, difficulty: float | None) -> dict:
    """Who wrestler A was: size, the body difficulty it was drawn at (None:
    the run's own body) and its tag modifiers as shown to the policy, e.g.
    'strength_arms x1.15' (hidden nuisance errors left out)."""
    from dataclasses import fields
    a = env.me.athlete
    mods = env._shown.get(0, a.mods)
    traits = [f"{f.name} x{getattr(mods, f.name):.2f}" for f in fields(mods)
              if abs(getattr(mods, f.name) - 1.0) > 0.005]
    from sumo import glyph, roster
    # where the body sits in the league, 0 (smallest) .. 1 (biggest): the viewer
    # colours a random wrestler by it, as the walk lab colours its grid
    size_t = glyph.size_t(*roster.body_z(a))
    return {"height_cm": round(100 * a.body.height, 1), "weight_kg": round(a.body.mass, 1),
            "difficulty": difficulty, "traits": traits, "prefix": env.me.p, "size_t": size_t}


def replace_retrying(src: str, dst: str, tries: int = 40) -> None:
    """os.replace, waiting out Windows' refusal while the viewer has dst open to read it."""
    for i in range(tries):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(0.05)


if __name__ == "__main__":
    main()
