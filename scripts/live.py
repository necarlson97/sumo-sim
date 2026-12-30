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
almost nothing away from training. And only while a viewer is watching: the live
viewer beats live_watch.json beside the replay (every 2 s, and on closing; "visible"
false when minimized), and with no fresh visible beat this idles, recording nothing
and checking the status every 5 s, until a viewer opens or is restored (`--always`
records regardless).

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

Difficulty: the viewer's D key cycles live_goal.json's "difficulty" through "1" / "0" / ""
(as drawn): every episode type at the stage's dials at difficulty 1 (their tops, as the gate
plays them: B at full strength, no give, no hand-hold drawn) or 0 (their bottoms), the body
left as drawn; "" back to where training has got to. The replay's meta "difficulty_req" says
what was asked, "dials" the stage's dials the episode ran at.

Bodies: on a body-randomized rung, the viewer's gate block (a test body clicked; "A" all)
writes "body" into live_goal.json, a body region (roster.body_region, the nearest eval
body's name): wrestler A's size is then drawn only in it (SumoEnv.set_body_weights, the
body teacher's lever). The replay's meta "body_req" is the request, "body_region" where
A's body fell.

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
second of it starting, moving on or stopping, and any evals running with no training
behind them (ladder_pid.jobs(): the A/B queue's, the ladder's gate evals, probe.py); the
viewer's header icon shows it (ring: training, hourglass: evaluating, skull: neither, stopped clock:
"stalled", a trainer or ladder alive but making no progress: sumo/hang_watch.py; split A/B disc: an A/B's
arms training, "ab_arms" from the queue's running A/B, ladder_pid.ab_arms()).
"""
from __future__ import annotations

import argparse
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
from sumo.full_speed import lower_priority  # noqa: E402,F401  (importers: sumo.full_speed)
from sumo.runs import (current_ladder_run, default_run, env_names, env_now, newest_run, parse_ok, parse_run, run_env,  # noqa: E402,F401
                       run_info, run_spec)
from sumo.stages import CURRICULUM  # noqa: E402

RUNS = os.path.join(ROOT, "runs")


def _finite(x):
    """`x` with every non-finite float (NaN, inf) in it, nested, as None."""
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, dict):
        return {k: _finite(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_finite(v) for v in x]
    return x


WATCH_STALE = 10.0        # s: a heartbeat older than this is no viewer (killed, hung)


def watched(path: str) -> bool:
    """Whether a live viewer can be seen now: live_watch.json (`path`, the viewer's
    heartbeat, replay_viewer.gd `_pace_live`) fresh and "visible" (open, not minimized)."""
    try:
        with open(path) as f:
            w = json.load(f)
        return bool(w.get("visible")) and time.time() - float(w.get("t", 0)) < WATCH_STALE
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def watch_ladder(path: str, every: float = 0.5, idle=lambda: False) -> None:
    """In a thread: keep `path` (live_status.json beside live.json) saying which run
    a live ladder process is climbing ({"ladder_run": run}, null with no ladder
    running; sumo/ladder_pid.py) and which runs any train.py is training now
    ("training_runs", ladder or not), and what else is busy without either ("jobs":
    ladder_pid.job(), e.g. an A/B's evals), and the running A/B's arm runs ("ab_arms",
    ladder_pid.ab_arms()), rewritten the moment that changes. The viewer
    compares them with the run its replay came from for the header icon."""
    import atexit
    import threading
    from sumo import hang_watch, ladder_pid

    def loop():
        last = ...
        while True:
            # the ladder's run, and every run a train.py is training now (ladder or not)
            # and any other work with neither behind it (A/B evals, gate evals, probes: ladder_pid.job)
            # and which of them have gone silent: a trainer alive with no progress beat for 10 min, or a
            # ladder with neither a log line nor a chunk for 30 min ("stalled": sumo/hang_watch.py)
            now = (ladder_pid.running(), ladder_pid.training_runs(), ladder_pid.jobs())
            try:
                hung = hang_watch.stalled(now[1], now[0])
            except Exception:       # (a nicety: never stop the status for it)
                hung = []
            try:
                arms = ladder_pid.ab_arms()   # the running A/B's arms (the viewer's A/B icon)
            except Exception:
                arms = {}
            now = now + (hung, arms)
            if now != last:
                tmp = path + ".tmp"
                try:
                    with open(tmp, "w") as f:
                        json.dump({"ladder_run": now[0], "training_runs": now[1], "jobs": now[2], "stalled": now[3],
                                   "ab_arms": now[4]}, f)
                    replace_retrying(tmp, path)
                    last = now
                except OSError:
                    pass
            time.sleep(every if not idle() else 5.0)     # nobody watching: no hurry

    def stop():              # without live.py nobody keeps it true
        try:
            os.remove(path)
        except OSError:
            pass

    threading.Thread(target=loop, daemon=True).start()
    atexit.register(stop)


def read_goal(path: str) -> tuple[float, str, bool, str, str, str, str]:
    """(mtime, requested goal, fails only, helped, stage, body, difficulty) from the viewer's
    request file; goal '' = random, helped "on" / "off" / '' = as drawn, stage '' = the run's
    own, body a body region (roster.body_region: the nearest eval body's name) or '' = all,
    difficulty "1" / "0" (every type's dials at it) or '' = as drawn."""
    from sumo import roster
    try:
        mtime = os.path.getmtime(path)
        with open(path) as f:
            req = json.load(f)
        helped = str(req.get("helped") or "")
        stage = str(req.get("stage") or "")
        body = str(req.get("body") or "")
        diff = str(req.get("difficulty") or "")
        return (mtime, str(req.get("goal") or ""), bool(req.get("fails_only")),
                helped if helped in ("on", "off") else "", stage if stage in CURRICULUM else "",
                body if body in {b[0] for b in roster.body_regions()} else "",
                diff if diff in ("0", "1") else "")
    except (OSError, ValueError, AttributeError):
        return 0.0, "", False, "", "", "", ""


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


# The body, the leg IK, the crouch table, ... are $SUMO_* switches read once at import (sumo/runs.py
# env_names), so the episodes are played in a child process started with the followed run's own
# (runs.run_env): the child exits with RESTART when the run it follows wants others, and this one,
# the supervisor (the pid live.ps1 knows), starts it again under them.
CHILD = "SUMO_LIVE_PARENT"
RESTART = 75


def supervise(args) -> None:
    import subprocess
    from sumo import ladder_pid
    me = f"{os.getpid()}:{ladder_pid.start_token(os.getpid())}"
    while True:
        # read the switch names afresh each time: a trial opened since this supervisor started adds
        # one, and a child started without it would see its run's switches differ and ask for a
        # restart again, forever (2026-12-29: pull_hiki's switch, a supervisor from 00:40, 15 s loops)
        names = env_names()
        run = args.run or default_run(args.which)
        want = run_env(run, names) if run else {}
        env = {k: v for k, v in os.environ.items() if k not in names}
        env.update(want)
        env[CHILD] = me
        env["SUMO_SWITCHES_FIXED"] = "1"              # the run's own switches only (sumo/__init__.py)
        print(f"{time.strftime('%H:%M:%S')}  playing {run or '(no run yet)'} under "
              f"{' '.join(f'{k}={v}' for k, v in want.items()) or 'no switches'}", flush=True)
        code = subprocess.call([sys.executable, "-u", os.path.abspath(__file__)] + sys.argv[1:], env=env)
        if code != RESTART:
            sys.exit(code)


def parent_alive() -> bool:
    from sumo import ladder_pid
    try:
        pid, tok = os.environ[CHILD].split(":")
        now = ladder_pid.start_token(int(pid))
        return now is not None and (tok == "None" or str(now) == tok)
    except (KeyError, ValueError):
        return True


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
    ap.add_argument("--always", action="store_true",
                    help="record episodes even with no viewer watching (live_watch.json)")
    ap.add_argument("--fail-search", type=float, default=90.0,
                    help="fails-only mode: seconds to look for a failure before sending a pass anyway")
    args = ap.parse_args()
    if not os.environ.get(CHILD):
        return supervise(args)

    lower_priority()
    import torch
    torch.set_num_threads(1)
    import random
    from sumo import roster
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    from sumo.replay import export_replay
    from sumo.train_info import _num_timesteps, chunk_eta, side_bars, summarize, trials_on
    from sumo.wrestler import gait_params
    import ladder

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    goal_path = os.path.join(os.path.dirname(args.out), "live_goal.json")
    goal_seen = read_goal(goal_path)
    watch_path = os.path.join(os.path.dirname(args.out), "live_watch.json")
    seen = (lambda: True) if args.always else (lambda: watched(watch_path))
    watch_ladder(os.path.join(os.path.dirname(args.out), "live_status.json"), idle=lambda: not seen())
    idle_since = None
    loaded = (None, None)          # (zip path, mtime)
    rung_steps = None              # the loaded policy's steps on its rung (None: unknown)
    policy = env = None
    training = {}
    env_key = None
    episode = 0
    search = None                  # fails only: {"t0": start, "skipped": passes thrown away}
    seeds = random.Random()
    env_keys = env_names()
    env_mine = env_now(env_keys)
    while True:
        run = args.run or default_run(args.which)
        zp = os.path.join(run_dirs.path(run), f"{args.which}.zip") if run else None
        if zp and not os.path.exists(zp) and args.which == "best":
            # no best.zip yet (a rung with a difficulty picks one only after its first
            # chunk's gate eval): show the newest weights meanwhile
            alt = os.path.join(os.path.dirname(zp), "latest.zip")
            if os.path.exists(alt):
                zp = alt
        if not parent_alive():
            return                       # the supervisor was killed (live.ps1's Stop-Process): go too
        if not seen():                   # no viewer watching (closed / minimized): neither simulate nor load
            if idle_since is None:
                idle_since = time.time()
                print(f"{time.strftime('%H:%M:%S')}  no viewer watching: idle", flush=True)
            time.sleep(0.5)
            continue
        if idle_since is not None:
            print(f"{time.strftime('%H:%M:%S')}  viewer back after {time.time() - idle_since:.0f} s", flush=True)
            idle_since = None
        if run and run_env(run, env_keys) != env_mine:
            print(f"{run} trained under {run_env(run, env_keys) or 'no switches'}: restarting under them", flush=True)
            sys.exit(RESTART)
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
        # a new env when the difficulty request changes too, so forced dials never linger on a
        # stage whose own dials aren't set again each episode (a passed past rung keeps its tops)
        diff_req = goal_seen[6]
        if env_key != (run, wrestler, stage, past, diff_req):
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
            env_key = (run, wrestler, stage, past, diff_req)
        # the run's walk command intent labels (train.py --intent-label; run_info.json, ladder run
        # or not, re-read each episode as each chunk rewrites it), so the replays log them as
        # training sees them ("train" "imitate": the body card's imitation rings)
        _ri = run_info(run) or {}
        env.set_intent_label(float(_ri.get("intent_label") or 0.0))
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
        # a body region asked for (the viewer's gate block: a test body clicked): A's size drawn
        # only there, as the body teacher steers training's draws; nothing to pick on the own body
        body_req = goal_seen[5] if env.body_difficulty > 0 else ""
        env.set_body_weights({body_req: 1.0} if body_req else None)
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

        # the viewer's difficulty request (D): every type at the stage's dials at 1 or 0, the body as drawn
        dial_set = {k: v for k, v in (difficulty_mod.parse_dials(info.get("dials") or "") if info is not None
                                      else ladder.dials(ladder.BY_STAGE.get(stage, {}))).items() if k != "body"}
        if diff_req and dial_set:
            env.set_type_dials(None)
            env.set_dials(difficulty_mod.dial_values(dial_set, float(diff_req)))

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
        # forced arm help: the viewer's request, else --helped, set before the reset as
        # probe.py does (Drills.reset reads it): reset-time helps follow it too (pull_still's
        # pull assist, lift's close start and assist). Until 2026-12-19 it was set after the
        # reset, so "help off" on an episode drawn helped kept those on
        helped_req = goal_seen[3] or args.helped or ""
        has_help = hasattr(env.stage, "_helped")
        if has_help:
            env.stage.force_helped = (helped_req == "on") if helped_req else None
        # a fresh seed each episode: a fails-only search can start several a second
        obs, _ = env.reset(seed=seeds.randrange(2**31))
        ret = 0.0
        values = [policy.value(obs)]
        cut = False
        while True:
            obs, r, term, trunc, info = env.step(env.drive(0, policy, obs))
            values.append(policy.value(obs))
            ret += r
            if term or trunc:
                break
            if len(values) % 25 == 0 and (read_goal(goal_path) != goal_seen or not seen()):
                cut = True              # the viewer asked for something else (record that instead) or went
                break                   # away (idle)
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
                "body": body_meta(env, difficulty), "body_req": goal_seen[5],
                "body_region": env.body_region, "difficulty_req": diff_req,
                "dials": {k: round(float(getattr(env.stage, env.stage.DIALS[k])), 4)
                          for k in dial_set if k in env.stage.DIALS}}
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
        try:            # the open trials that touch this episode (the gate block tags it: docs/trials.md)
            tr = [] if past else trials_on(run, own_stage, getattr(env.stage, "ep_type", None))
        except Exception:
            tr = []
        if tr:
            meta["trials"] = tr
        pool = getattr(env.stage, "opponent_pool", None)
        if pool:        # self-play: the learner's generation, and which pool snapshot B is (sumo/generations.py)
            from sumo import generations
            opp = getattr(env.stage, "_policy", None)
            meta["gen"] = generations.pool_meta(pool, getattr(opp, "path", None))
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
        while time.time() < wake and read_goal(goal_path) == goal_seen and seen():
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
