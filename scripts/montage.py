"""Record the training montage's episodes: every milestone policy asked to do every
rung's episode types (docs/training_montage.md), for res://training_montage.tscn.

  python scripts/montage.py                    # what's there, what's missing
  python scripts/montage.py --record [--procs 4] [--only-stage run] [--only-tick before_run]
  python scripts/montage.py --stale            # replays made on another body / policy / opponent

Ticks (the policies): `born` (a fresh network, made once, saved beside the replays) and
runs/milestones/<wrestler>/{before,mid,passed}_<stage> (sumo/milestones.py). Ticks with
the same weights (passed_N is usually before_{N+1}) share one set of replays: the later
names are aliases. Tasks: each ladder rung's stage and each of its episode types
(`Stage.episode_types()`, "all" for a stage with one kind), at the gate's dials, no
hand-hold, the median body, one seed for every policy (--seed, default 1), so moving
from policy to policy shows the same situation. Opponent stages use the opponent the
rung uses (stages.find_policy: the rung's best.zip, which moves while the ladder trains).

Files: runs/montage/<wrestler>/<tick>/<stage>__<type>_s<seed>.json, and index.json
(ticks, rungs and their types, every cell recorded). Each replay's meta "montage" has its
recipe (policy, opponent and body hashes, generator version) and "novel": the asking
inputs the stage moved that the policy never saw move (its normalizer's variance ~0, or
an input its layout lacks), which the scene shows as a "?" over its head. The driver is
idempotent: --record makes only what's missing; delete a replay (or a tick's folder) to
have it made again.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import sumo  # noqa: E402,F401  (full speed: not parked on the E-cores)
from sumo import milestones  # noqa: E402

VERSION = 2                       # bump when how an episode is recorded changes
OUT = os.path.join(ROOT, "runs", "montage")
# Wrestler A's body (sumo/body_tune.py): the human one since the humanization (2026-11-26 to
# 2026-12-04); a policy saved before it starts runs on PAST, the body it learned on (the
# nearest kept: older body changes PAST doesn't undo still show, e.g. the walks of 2026-11-11).
HUMAN_FROM = "2026-11-26"

# The inputs that carry what a stage asks (today's layout): (label, block, columns within it).
# The others are the body's own senses (and the body's static description), which every
# policy has always had.
ASKS = [
    ("walk command", "cmd", slice(0, 2)),
    ("goal spot", "cmd", slice(2, 5)),
    ("facing", "cmd", slice(5, 8)),
    ("gaze", "cmd", slice(8, 12)),
    ("gait clock", "clock", slice(None)),
    ("time left", "time_left", slice(None)),
    ("hip height", "height", slice(None)),
    ("strategy", "strat", slice(None)),
    ("beat", "beat", slice(None)),
    ("opponent", "opp", slice(None)),
    ("opponent's body", "opp_body", slice(None)),
]


def file_hash(path: str | None) -> str | None:
    if not path or not os.path.exists(path):
        return None
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:12]


def weights_key(path: str) -> str:
    """Same policy, same key: the actor's weights (a copied file or another name for it)."""
    import io
    import zipfile
    import torch
    with zipfile.ZipFile(path) as z:
        sd = torch.load(io.BytesIO(z.read("policy.pth")), map_location="cpu")
    h = hashlib.sha1()
    for k in sorted(sd):
        if k.startswith(("mlp_extractor.policy_net", "action_net")):
            h.update(sd[k].numpy().tobytes())
    return h.hexdigest()[:12]


def born_policy(wrestler: str, like: str) -> str:
    """A freshly made network (fixed seed) in today's shape, from milestone `like`:
    every weight drawn again as SB3 draws them, its normalizer kept (inputs at their
    usual scale, as a new run's would soon be)."""
    d = os.path.join(OUT, wrestler, "born")
    p = os.path.join(d, "policy.zip")
    if os.path.exists(p):
        return p
    import shutil
    import torch
    from stable_baselines3 import PPO
    os.makedirs(d, exist_ok=True)
    torch.manual_seed(0)
    model = PPO.load(like, device="cpu")
    model.policy._build(model.lr_schedule)       # orthogonal init again, as a new run starts
    model.num_timesteps = 0
    model.save(p)
    stats = milestones.stats_of(like)
    if os.path.exists(stats):
        shutil.copy2(stats, milestones.stats_of(p))
    return p


def ladder_mod(wrestler: str):
    os.environ["SUMO_WRESTLER"] = wrestler
    import ladder
    ladder.WRESTLER = wrestler
    return ladder


def plan(wrestler: str):
    """(ticks, rungs): every tick with its policy file and replay folder, every rung
    with its episode types."""
    ladder = ladder_mod(wrestler)
    from sumo import stages
    have = {(r["kind"], r["stage"]): r for r in milestones.listing(wrestler)}
    ticks = []
    newest = None
    for rung in ladder.LADDER:
        for kind in milestones.KINDS:
            r = have.get((kind, rung["stage"]))
            if r:
                ticks.append({"key": f"{kind}_{rung['stage']}", "kind": kind, "stage": rung["stage"],
                              "path": r["path"], "steps": r.get("steps"),
                              "body": "past" if str(r.get("source_mtime", "9")) < HUMAN_FROM else "human"})
                newest = r["path"]
    if newest:
        ticks.insert(0, {"key": "born", "kind": "born", "stage": None, "path": born_policy(wrestler, newest),
                         "steps": 0, "body": "human"})
    seen = {}
    for t in ticks:                      # aliases: the same weights under a later name
        k = weights_key(t["path"])
        t["weights"] = k
        t["alias_of"] = seen.get(k)
        seen.setdefault(k, t["key"])
        t["folder"] = os.path.join(OUT, wrestler, t["alias_of"] or t["key"])
    rungs = []
    for rung in ladder.LADDER:
        try:
            types = list(stages.make_stage(rung["stage"]).episode_types()) or ["all"]
        except Exception as e:           # a stage that can't be built here
            print(f"{rung['stage']}: skipped ({e.__class__.__name__}: {e})")
            continue
        rungs.append({"stage": rung["stage"], "types": types})
    return ticks, rungs


def cell_name(stage: str, kind: str, seed: int) -> str:
    return f"{stage}__{kind}_s{seed}.json"


# ------------------------------------------------------------------ recording

_ENVS: dict = {}


def _env(stage: str, wrestler: str, body: str):
    if (stage, body) not in _ENVS:
        from sumo import body_tune, roster
        import sumo.wrestler as wrestler_mod
        from sumo.env import SumoEnv
        # A is built on the tune Wrestler starts from (HUMAN), its joints' damping set from it
        wrestler_mod.HUMAN = body_tune.PAST if body == "past" else body_tune.HUMAN
        try:
            env = SumoEnv(stage, record=True, athletes=[roster.resolve_athlete(wrestler)])
        finally:
            wrestler_mod.HUMAN = body_tune.HUMAN
        if hasattr(env.stage, "full_shikiri_prob"):
            env.stage.full_shikiri_prob = 1.0
        env.set_body_difficulty(0.0)
        _ENVS[(stage, body)] = env
    return _ENVS[(stage, body)]


def body_hash(env) -> str:
    """The compiled model and both body tunes (A's and B's)."""
    if not hasattr(env, "_montage_body"):
        import mujoco
        import numpy as np
        from sumo import body_tune
        buf = np.zeros(mujoco.mj_sizeModel(env.model), np.uint8)
        mujoco.mj_saveModel(env.model, None, buf)
        env._montage_body = hashlib.sha1(buf.tobytes() + repr(body_tune.HUMAN).encode()
                                         + repr(body_tune.PAST).encode()).hexdigest()[:12]
    return env._montage_body


def _novel_cols(policy):
    """Today's ask columns this policy never saw move: {label: (columns, the value it knows)}."""
    import numpy as np
    from sumo.env import block_slices
    sl = block_slices()
    n_today = max(s.stop for s in sl.values())
    known = np.zeros(n_today, bool)          # today's columns the policy has an input for
    mean = np.zeros(n_today)
    var = np.zeros(n_today)
    own = np.arange(n_today) if policy.columns is None else policy.columns
    for j, c in enumerate(own):
        if c >= 0 and policy.obs_rms is not None:
            known[c], mean[c], var[c] = True, policy.obs_rms.mean[j], policy.obs_rms.var[j]
    out = {}
    if policy.blind:          # trained without one: FrozenPolicy feeds it zeros there, so it can't see B
        from sumo.env import OPP_PRESENT
        out["opponent"] = (np.array([OPP_PRESENT]), np.zeros(1))
    for label, block, within in ASKS:
        if label in out:
            continue
        cols = np.arange(sl[block].start, sl[block].stop)[within]
        never = [c for c in cols if not known[c] or var[c] < 1e-8]
        if never:
            out[label] = (np.array(never), mean[never])
    return out


def record_one(job) -> dict:
    """Play one cell: job = (wrestler, stage, type, seed, policy path, tick key, out file, A's body)."""
    wrestler, stage, kind, seed, path, key, out, body = job
    import numpy as np
    import torch
    torch.set_num_threads(1)
    from sumo import difficulty as difficulty_mod
    from sumo.opponent import FrozenPolicy
    from sumo.replay import export_replay
    env = _env(stage, wrestler, body)
    policy = FrozenPolicy(path)
    env.stage.set_goal(None if kind == "all" else kind)
    novel_cols = _novel_cols(policy)
    novel = {}
    t0 = time.time()
    obs, _ = env.reset(seed=seed)
    values = [policy.value(obs)]
    ret = 0.0
    while True:
        for label, (cols, m) in novel_cols.items():
            if label not in novel and np.any(np.abs(np.asarray(obs)[cols] - m) > 1e-3):
                novel[label] = round(float(env.t), 2)
        obs, r, term, trunc, info = env.step(env.drive(0, policy, obs))
        values.append(policy.value(obs))
        ret += r
        if term or trunc:
            break
    success = bool(difficulty_mod.episode_success(stage, term, trunc, info))
    how = info.get("kimarite") or ("fell" if info.get("loss") or info.get("fell") else ("time" if trunc else "ended"))
    opp = getattr(env.stage, "opponent_path", None) or getattr(getattr(env.stage, "opponent", None), "path", None)
    recipe = {"version": VERSION, "policy": file_hash(path), "tune": body, "body": body_hash(env),
              "opponent": file_hash(opp) if isinstance(opp, str) else None, "seed": seed}
    meta = {"stage": stage, "model": os.path.relpath(path, ROOT).replace("\\", "/"), "seed": seed,
            "result": "fell" if info.get("fell") else ("time limit" if trunc else "ended"),
            "success": success, "return": round(ret, 1), "goal_shown": kind,
            "note": f"{key} ({body} body) asked to do {stage} / {kind}: {how}",
            "montage": {"tick": key, "stage": stage, "type": kind, "novel": novel, "how": how, "recipe": recipe}}
    os.makedirs(os.path.dirname(out), exist_ok=True)
    export_replay(env, env.frames, out + ".tmp", meta, values=values)
    os.replace(out + ".tmp", out)
    return {"tick": key, "stage": stage, "type": kind, "file": os.path.relpath(out, OUT).replace("\\", "/"),
            "success": success, "how": how, "t": round(float(env.t), 2), "novel": novel, "recipe": recipe,
            "secs": round(time.time() - t0, 1)}


def _worker_init():
    from live import lower_priority
    lower_priority()


def _read_meta(path: str) -> dict | None:
    """A replay's meta "montage" (the whole file is read: replays keep meta after the frames)."""
    try:
        with open(path) as f:
            return json.load(f).get("meta", {}).get("montage")
    except (OSError, ValueError):
        return None


def write_index(wrestler: str, ticks, rungs, seed: int, cells: dict):
    idx = {"type": "training_montage", "wrestler": wrestler, "seed": seed, "version": VERSION,
           "made": time.strftime("%Y-%m-%d %H:%M:%S"),
           "ticks": [{k: t[k] for k in ("key", "kind", "stage", "steps", "alias_of", "body")} |
                     {"folder": os.path.basename(t["folder"])} for t in ticks],
           "rungs": rungs, "cells": cells}
    p = os.path.join(OUT, wrestler, "index.json")
    with open(p + ".tmp", "w") as f:
        json.dump(idx, f, indent=1)
    os.replace(p + ".tmp", p)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--wrestler", default="median")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--record", action="store_true", help="record the missing cells")
    ap.add_argument("--procs", type=int, default=4)
    ap.add_argument("--only-stage", default=None, help="comma list of stages")
    ap.add_argument("--only-tick", default=None, help="comma list of tick keys")
    ap.add_argument("--limit", type=int, default=None, help="record at most this many (a trial)")
    ap.add_argument("--stale", action="store_true", help="list replays whose recipe differs from today's")
    args = ap.parse_args()
    w = args.wrestler
    ticks, rungs = plan(w)
    idx_path = os.path.join(OUT, w, "index.json")
    old = {}
    if os.path.exists(idx_path):
        with open(idx_path) as f:
            old = json.load(f).get("cells", {})
    cells, todo = {}, []
    only_s = set(args.only_stage.split(",")) if args.only_stage else None
    only_t = set(args.only_tick.split(",")) if args.only_tick else None
    for t in ticks:
        if t["alias_of"]:
            continue
        for r in rungs:
            for kind in r["types"]:
                out = os.path.join(t["folder"], cell_name(r["stage"], kind, args.seed))
                ck = f"{t['key']}|{r['stage']}|{kind}"
                if os.path.exists(out):
                    rec = old.get(ck) or _read_meta(out)
                    if rec is not None:
                        rec = {**rec, "file": os.path.relpath(out, OUT).replace("\\", "/")}
                        cells[ck] = rec
                    continue
                if (only_s and r["stage"] not in only_s) or (only_t and t["key"] not in only_t):
                    continue
                todo.append((w, r["stage"], kind, args.seed, t["path"], t["key"], out, t["body"]))
    total = sum(len(r["types"]) for r in rungs) * sum(not t["alias_of"] for t in ticks)
    print(f"{len(ticks)} ticks ({sum(not t['alias_of'] for t in ticks)} distinct policies), "
          f"{sum(len(r['types']) for r in rungs)} tasks over {len(rungs)} rungs: "
          f"{len(cells)} of {total} cells recorded, {len(todo)} to record here")
    if args.stale:
        from sumo.env import SumoEnv  # noqa: F401
        for ck, rec in sorted(cells.items()):
            tick = next(t for t in ticks if t["key"] == rec.get("tick", ck.split("|")[0]))
            if rec.get("recipe", {}).get("policy") != file_hash(tick["path"]):
                print(f"  stale policy: {ck}")
        print("(body / opponent staleness: compare recipe 'body' / 'opponent' across cells)")
    if args.record and todo:
        todo = todo[:args.limit] if args.limit else todo
        todo.sort(key=lambda j: (j[1], j[7], j[2]))     # by stage and body: a worker builds each env once
        write_index(w, ticks, rungs, args.seed, cells)
        t0 = time.time()
        done = 0
        if args.procs <= 1:
            _worker_init()
            results = map(record_one, todo)
        else:
            import multiprocessing as mp
            pool = mp.get_context("spawn").Pool(args.procs, initializer=_worker_init, maxtasksperchild=40)
            results = pool.imap_unordered(record_one, todo, chunksize=2)
        for res in results:
            done += 1
            cells[f"{res['tick']}|{res['stage']}|{res['type']}"] = res
            nov = f"  ? {', '.join(res['novel'])}" if res["novel"] else ""
            print(f"[{done}/{len(todo)} {time.time() - t0:5.0f}s] {res['tick']:24s} {res['stage']:16s} "
                  f"{res['type']:10s} {'PASS' if res['success'] else 'fail'} {res['how']:10s} "
                  f"{res['t']:5.1f}s sim {res['secs']:4.1f}s{nov}", flush=True)
            if done % 20 == 0:
                write_index(w, ticks, rungs, args.seed, cells)
    write_index(w, ticks, rungs, args.seed, cells)
    print(f"index: {os.path.relpath(idx_path, ROOT)}")


if __name__ == "__main__":
    main()
