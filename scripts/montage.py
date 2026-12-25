"""Record the training montage's episodes: every milestone policy asked to do every
rung's episode types, in a few situations each (docs/training_montage.md), for
res://training_montage.tscn.

  python scripts/montage.py                    # what's there, what's missing
  python scripts/montage.py --all [--seeds 150] [--procs 4]     # screen, pick, record
  python scripts/montage.py --screen | --pick | --record [--only-stage run] [--only-tick before_run]
  python scripts/montage.py --stale            # replays made on another body / policy / opponent

Ticks (the policies): `born` (a fresh network, made once, saved beside the replays) and
runs/milestones/<wrestler>/{before,mid,passed}_<stage>, and events (humanized, new_body)
placed inside their rung's box (sumo/milestones.py EVENTS). Ticks with
the same weights (passed_N is usually before_{N+1}) share one set of replays: the later
names are aliases. Tasks: each ladder rung's stage and each of its episode types
(`Stage.episode_types()`, "all" for a stage with one kind), at the gate's dials, no
hand-hold, the median body. Opponent stages use the opponent the rung uses
(stages.find_policy: the rung's best.zip, which moves while the ladder trains).

Situations: the seeds every policy plays for a task, so moving from policy to policy
shows the same situation. Seed 1 is "typical"; the others are the task's extremes
(--screen plays --seeds seeds with a reference policy that survives the task and keeps
what each drew, `Asks`; --pick takes, per ask dimension in ASK_DIMS, the hardest draw the
reference passed and the hardest it failed among the top tenth; situations.json).

Files: runs/montage/<wrestler>/<tick>/<stage>__<type>_s<seed>.json (seed 1) or .json.gz
(the rest), and index.json (ticks, rungs and their types, situations, every cell
recorded, keyed tick|stage|type|s<seed>). Each replay's meta "montage" has its recipe
(policy, opponent and body hashes, A's tune, generator version), its asks, and "novel":
the asking inputs the stage moved that the policy never saw move (its normalizer's
variance ~0, or an input its layout lacks), which the scene shows as a "?" over its head.
Idempotent: --record makes only what's missing; delete a replay (or a tick's folder) to
have it made again.
"""
from __future__ import annotations

import argparse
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
# Wrestler A's body: each tick runs on the body its policy trained on, by when it was saved.
# Only today's (the last) is built here; cells of a tick from an older body are recorded from a
# throwaway checkout of an old commit (docs/training_montage.md "Which body"), so no old body is
# kept in the code. (era, saved from)
BODIES = [("past", ""),                       # before the humanization (2026-11-26 to 12-04)
          ("human", "2026-11-26"),            # the human body, until the new one went on the ladder
          ("new", "2026-12-15 19:12")]        # girths, cone limbs, ... and later changes: today's
TODAY = BODIES[-1][0]


def body_of(saved: str | None) -> str:
    """The body era of a policy saved at `saved` (milestone.json "source_mtime")."""
    return [b for b, since in BODIES if str(saved or "9") >= since][-1]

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
        if not k.startswith(("mlp_extractor.value_net", "value_net", "log_std")):   # (MLP or multi-expert actor)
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
        events = sorted((r for r in have.values() if r["kind"] in milestones.EVENTS and r["stage"] == rung["stage"]),
                        key=lambda r: r.get("at", 0.5))
        for kind in ("before", *[e["kind"] for e in events], "mid", "passed"):
            r = have.get((kind, rung["stage"]))
            if r:
                ticks.append({"key": kind if kind in milestones.EVENTS else f"{kind}_{rung['stage']}",
                              "kind": kind, "stage": rung["stage"], "path": r["path"], "steps": r.get("steps"),
                              "at": r.get("at"), "label": r.get("label"),
                              "body": body_of(r.get("source_mtime"))})
                newest = r["path"]
    if newest:
        ticks.insert(0, {"key": "born", "kind": "born", "stage": None, "path": born_policy(wrestler, newest),
                         "steps": 0, "body": TODAY})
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


# ------------------------------------------------------------------ asks: what an episode drew

# The draws that make a rung's episode hard, per stage (Asks keys), in the order the
# situations are picked by; a key that doesn't vary over the screened seeds is skipped.
ASK_DIMS = {
    "stand_perturbed": ["shove", "lean"],
    "walk_forward": ["speed"], "walk_backward": ["speed"], "strafe": ["speed"],
    "walk_perturbed": ["shove", "speed"],
    "crouch_walk": ["crouch", "shove", "speed"],
    "harder_perturbed": ["shove", "crouch", "speed"],
    "recover": ["tip", "tip_speed", "press"],
    "run": ["run_speed", "lunge", "shove"],
    "goto_facing": ["goal"],
    "goto_opponent": ["hit"], "drills_simple": ["hit"], "drills_advanced": ["hit"], "sumo": ["hit"],
}
ASK_TEXT = {      # key: (situation label, how its value reads)
    "shove": ("hardest shove", "{:.2f}x body weight"),
    "lean": ("longest lean", "{:.2f} body weight x s"),
    "speed": ("fastest ask", "{:.2f} m/s"),
    "crouch": ("deepest crouch", "hips down {:.0%}"),
    "tip": ("furthest tip", "{:.2f}x leg length past the feet"),
    "tip_speed": ("fastest tip", "{:.2f} m/s"),
    "press": ("heaviest press", "{:.2f}x body weight"),
    "run_speed": ("fastest ask", "{:.2f} m/s"),
    "lunge": ("longest lunge", "{:.2f} m"),
    "goal": ("farthest goal", "{:.2f} m"),
    "hit": ("hardest contact", "{:.0f} N"),
}


class Asks:
    """Collects an episode's draws (what it asked of A) from outside the stage: the
    pushes (Pushes.push_log), the asked speed / hip height / run speed as they change,
    recover's start, the lunge's distance, the goal's, and the hardest contact B made
    (the touch block's force on A). Values are 'bigger = harder'."""

    def __init__(self, env):
        self.env = env
        self.v: dict[str, float] = {}

    def _max(self, k, x):
        if x is not None and float(x) > self.v.get(k, -1e9):
            self.v[k] = float(x)

    def start(self):
        import numpy as np
        st = self.env.stage
        st.push_log = []
        if hasattr(st, "tip_drawn"):
            self._max("tip", abs(st.tip_drawn))
        if getattr(st, "tip_speed", 0):
            self._max("tip_speed", st.tip_speed)
        if getattr(st, "lean_w", 0):
            self._max("press", st.lean_w)
        if getattr(st, "ep_type", None) == "lunge" and hasattr(st, "_x0"):
            self._max("lunge", abs(st._x0))
        if hasattr(st, "goal") and np.ndim(st.goal) == 1 and len(st.goal) >= 2:
            self._max("goal", float(np.hypot(st.goal[0], st.goal[1])))

    def step(self):
        import numpy as np
        env, st = self.env, self.env.stage
        if hasattr(st, "v_cmd"):
            self._max("speed", float(np.hypot(*np.asarray(st.v_cmd, float)[:2])))
        if hasattr(st, "h_goal"):
            self._max("crouch", 1.0 - float(st.h_goal))
        if hasattr(st, "v_target"):
            self._max("run_speed", st.v_target)
        if len(env.wrestlers) > 1:
            f = env._feel[0]
            self._max("hit", float(np.linalg.norm(f[0]) + np.linalg.norm(f[1])) / env.cfg.frame_skip)

    def end(self) -> dict:
        env = self.env
        weight = env.me.body.mass * 9.81
        for p in getattr(env.stage, "push_log", None) or []:
            if p["kind"] == "shove":
                self._max("shove", p["force"] / weight)
            else:
                self._max("lean", p["impulse"] / weight)
        return {k: round(v, 4) for k, v in self.v.items()}


# ------------------------------------------------------------------ playing episodes

_ENVS: dict = {}


def _env(stage: str, wrestler: str, body: str, record: bool = True):
    key = (stage, body, record)
    if key not in _ENVS:
        from sumo import roster
        from sumo.env import SumoEnv
        assert body == TODAY, f"a {body} body tick: record it from an old checkout (docs/training_montage.md)"
        env = SumoEnv(stage, record=record, athletes=[roster.resolve_athlete(wrestler)])
        if hasattr(env.stage, "full_shikiri_prob"):
            env.stage.full_shikiri_prob = 1.0
        env.set_body_difficulty(0.0)
        _ENVS[key] = env
    return _ENVS[key]


def body_hash(env) -> str:
    """The compiled model and A's body tune."""
    if not hasattr(env, "_montage_body"):
        import mujoco
        import numpy as np
        from sumo import body_tune
        buf = np.zeros(mujoco.mj_sizeModel(env.model), np.uint8)
        mujoco.mj_saveModel(env.model, None, buf)
        env._montage_body = hashlib.sha1(buf.tobytes() + repr(body_tune.HUMAN).encode()).hexdigest()[:12]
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


def _play(env, policy, stage, kind, seed, novel_cols=None):
    """One episode; returns (term, trunc, info, return, values, asks, novel)."""
    import numpy as np
    env.stage.set_goal(None if kind == "all" else kind)
    obs, _ = env.reset(seed=seed)
    asks = Asks(env)
    asks.start()
    values = [policy.value(obs)] if env.record else None
    novel, ret = {}, 0.0
    while True:
        for label, (cols, m) in (novel_cols or {}).items():
            if label not in novel and np.any(np.abs(np.asarray(obs)[cols] - m) > 1e-3):
                novel[label] = round(float(env.t), 2)
        obs, r, term, trunc, info = env.step(env.drive(0, policy, obs))
        asks.step()
        if values is not None:
            values.append(policy.value(obs))
        ret += r
        if term or trunc:
            break
    return term, trunc, info, ret, values, asks.end(), novel


def _how(info, trunc) -> str:
    return info.get("kimarite") or ("fell" if info.get("loss") or info.get("fell") else ("time" if trunc else "ended"))


def screen_one(job) -> dict:
    """Play seeds with a task's reference policy, no replays: job = (wrestler, stage,
    type, seeds, policy path, A's body); returns {seed: {asks, success, how, t}}."""
    wrestler, stage, kind, seeds, path, body = job
    import torch
    torch.set_num_threads(1)
    from sumo import difficulty as difficulty_mod
    from sumo.opponent import FrozenPolicy
    env = _env(stage, wrestler, body, record=False)
    policy = FrozenPolicy(path)
    out = {}
    for seed in seeds:
        term, trunc, info, _, _, asks, _ = _play(env, policy, stage, kind, seed)
        out[str(seed)] = {"asks": asks, "success": bool(difficulty_mod.episode_success(stage, term, trunc, info)),
                          "how": _how(info, trunc), "t": round(float(env.t), 2)}
    return {"stage": stage, "type": kind, "rows": out}


def record_one(job) -> dict:
    """Play one cell: job = (wrestler, stage, type, seed, policy path, tick key, out file, A's body).
    A file ending .gz is written gzipped."""
    wrestler, stage, kind, seed, path, key, out, body = job
    import gzip
    import shutil
    import torch
    torch.set_num_threads(1)
    from sumo import difficulty as difficulty_mod
    from sumo.opponent import FrozenPolicy
    from sumo.replay import export_replay
    env = _env(stage, wrestler, body)
    policy = FrozenPolicy(path)
    t0 = time.time()
    term, trunc, info, ret, values, asks, novel = _play(env, policy, stage, kind, seed, _novel_cols(policy))
    success = bool(difficulty_mod.episode_success(stage, term, trunc, info))
    how = _how(info, trunc)
    opp = getattr(env.stage, "opponent_path", None) or getattr(getattr(env.stage, "opponent", None), "path", None)
    recipe = {"version": VERSION, "policy": file_hash(path), "tune": body, "body": body_hash(env),
              "opponent": file_hash(opp) if isinstance(opp, str) else None, "seed": seed}
    meta = {"stage": stage, "model": os.path.relpath(path, ROOT).replace("\\", "/"), "seed": seed,
            "result": "fell" if info.get("fell") else ("time limit" if trunc else "ended"),
            "success": success, "return": round(ret, 1), "goal_shown": kind,
            "note": f"{key} ({body} body) asked to do {stage} / {kind}, seed {seed}: {how}",
            "montage": {"tick": key, "stage": stage, "type": kind, "seed": seed, "novel": novel, "how": how,
                        "asks": asks, "recipe": recipe}}
    os.makedirs(os.path.dirname(out), exist_ok=True)
    plain = out[:-3] if out.endswith(".gz") else out
    export_replay(env, env.frames, plain + ".tmp", meta, values=values)
    if out.endswith(".gz"):
        with open(plain + ".tmp", "rb") as src, gzip.open(out + ".tmp", "wb", compresslevel=6) as dst:
            shutil.copyfileobj(src, dst)
        os.remove(plain + ".tmp")
    os.replace(out + ".tmp", out)
    return {"tick": key, "stage": stage, "type": kind, "seed": seed,
            "file": os.path.relpath(out, OUT).replace("\\", "/"), "success": success, "how": how,
            "t": round(float(env.t), 2), "novel": novel, "asks": asks, "recipe": recipe,
            "secs": round(time.time() - t0, 1)}


def _worker_init():
    from sumo.full_speed import lower_priority
    lower_priority()


def _pool(procs: int):
    import multiprocessing as mp
    return mp.get_context("spawn").Pool(procs, initializer=_worker_init, maxtasksperchild=40)


# ------------------------------------------------------------------ situations

def reference(ticks, stage: str, kind: str, cells: dict) -> dict | None:
    """The policy a task is screened with: one that survives it, so the episode gets to
    its draws (pushes come every 1-3 s). From the first batch's typical episode (seed 1):
    a policy that passed it, the rung's own (passed, halfway, before) first, else the
    latest that did; with none passing, the one that lasted longest."""
    distinct = [t for t in ticks if not t["alias_of"] and t["body"] == TODAY]   # (one this code can run)
    res = {t["key"]: cells.get(f"{t['key']}|{stage}|{kind}|s1") for t in distinct}
    own = [f"passed_{stage}", f"mid_{stage}", f"before_{stage}"]
    passed = [t for t in distinct if (res[t["key"]] or {}).get("success")]
    for k in own:
        for t in passed:
            if t["key"] == k:
                return t
    if passed:
        return passed[-1]
    ran = [t for t in distinct if res[t["key"]]]
    return max(ran, key=lambda t: res[t["key"]].get("t", 0)) if ran else (distinct[-1] if distinct else None)


def screen_path(wrestler: str, stage: str, kind: str) -> str:
    return os.path.join(OUT, wrestler, "screen", f"{stage}__{kind}.json")


def pick(rows: dict, stage: str, extra: int = 4) -> list[dict]:
    """A task's situations from its screened seeds: typical (seed 1), then for its
    ask dimensions in order (ASK_DIMS; skipped if the draw never varies) the hardest
    draws among the top tenth: the hardest one the reference policy passed and the
    hardest it failed, so each extreme shows both (one alone if the top tenth is all
    one way). At most `extra` past typical."""
    out = [{"key": "s1", "seed": 1, "label": "typical", "ask": None}]
    seeds = {int(s): r for s, r in rows.items()}
    used = {1}
    for dim in ASK_DIMS.get(stage, []):
        vals = {s: r["asks"].get(dim) for s, r in seeds.items() if r["asks"].get(dim) is not None}
        if len(vals) < 10 or max(vals.values()) - min(vals.values()) < 1e-6:
            continue
        order = sorted(vals, key=lambda s: -vals[s])
        top = order[:max(5, len(order) // 10)]
        picks = []
        for want in (True, False):
            for s in top:
                if s not in used and seeds[s]["success"] == want:
                    picks.append(s)
                    break
        if not picks:
            continue
        label, fmt = ASK_TEXT[dim]
        for s in sorted(picks, key=lambda s: -vals[s]):
            if len(out) - 1 >= extra:
                break
            used.add(s)
            v = vals[s]
            shown = fmt.format(v)
            out.append({"key": f"s{s}", "seed": s, "label": f"{label}  ·  {shown}", "ask": dim,
                        "value": v, "ref_success": seeds[s]["success"],
                        "rank": order.index(s) + 1, "of": len(order)})
    return out


def file_for(tick: dict, stage: str, kind: str, seed: int) -> str:
    """seed 1 (the first batch) plain, every other situation gzipped."""
    name = cell_name(stage, kind, seed)
    return os.path.join(tick["folder"], name if seed == 1 else name + ".gz")


def write_index(wrestler: str, ticks, rungs, situations: dict, cells: dict):
    idx = {"type": "training_montage", "wrestler": wrestler, "version": VERSION,
           "made": time.strftime("%Y-%m-%d %H:%M:%S"),
           "ticks": [{k: t.get(k) for k in ("key", "kind", "stage", "steps", "alias_of", "body", "at", "label")} |
                     {"folder": os.path.basename(t["folder"])} for t in ticks],
           "rungs": rungs, "situations": situations, "cells": cells}
    p = os.path.join(OUT, wrestler, "index.json")
    with open(p + ".tmp", "w") as f:
        json.dump(idx, f, indent=1)
    os.replace(p + ".tmp", p)


def _read_meta(path: str) -> dict | None:
    """A replay's meta "montage" (the whole file is read: replays keep meta after the frames)."""
    import gzip
    try:
        with (gzip.open(path, "rt") if path.endswith(".gz") else open(path)) as f:
            return json.load(f).get("meta", {}).get("montage")
    except (OSError, ValueError):
        return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--wrestler", default="median")
    ap.add_argument("--screen", action="store_true", help="play --seeds seeds per task with its reference policy")
    ap.add_argument("--seeds", type=int, default=200)
    ap.add_argument("--pick", action="store_true", help="pick each task's situations from the screening")
    ap.add_argument("--record", action="store_true", help="record the missing cells")
    ap.add_argument("--all", action="store_true", help="--screen, --pick, then --record")
    ap.add_argument("--procs", type=int, default=4)
    ap.add_argument("--only-stage", default=None, help="comma list of stages")
    ap.add_argument("--only-tick", default=None, help="comma list of tick keys")
    ap.add_argument("--limit", type=int, default=None, help="record at most this many (a trial)")
    ap.add_argument("--stale", action="store_true", help="list replays whose recipe differs from today's")
    args = ap.parse_args()
    if args.all:
        args.screen = args.pick = args.record = True
    w = args.wrestler
    ticks, rungs = plan(w)
    only_s = set(args.only_stage.split(",")) if args.only_stage else None
    only_t = set(args.only_tick.split(",")) if args.only_tick else None
    tasks = [(r["stage"], k) for r in rungs for k in r["types"] if not only_s or r["stage"] in only_s]

    idx_path = os.path.join(OUT, w, "index.json")
    old = {}
    if os.path.exists(idx_path):
        with open(idx_path) as f:
            for ck, rec in json.load(f).get("cells", {}).items():
                old[ck if ck.count("|") == 3 else ck + "|s1"] = rec     # (the first batch: seed 1, no seed in the key)

    # --- screening
    if args.screen:
        jobs, have = [], {}
        for stage, kind in tasks:
            if stage not in ASK_DIMS:
                continue
            ref = reference(ticks, stage, kind, old)
            p = screen_path(w, stage, kind)
            prev = json.load(open(p)) if os.path.exists(p) else {"rows": {}}
            if prev["rows"] and prev.get("ref") not in {t["key"] for t in ticks if t["body"] == TODAY}:
                continue                        # screened with an older body's policy: kept as it is
            if prev.get("ref") != ref["key"]:
                prev = {"rows": {}}             # screened with another policy: start over
            have[(stage, kind)] = prev | {"ref": ref["key"]}
            missing = [s for s in range(1, args.seeds + 1) if str(s) not in prev["rows"]]
            for i in range(0, len(missing), 10):
                jobs.append((w, stage, kind, missing[i:i + 10], ref["path"], ref["body"]))
        print(f"screening: {len(jobs)} jobs of up to 10 seeds over {len(have)} tasks", flush=True)
        t0 = time.time()
        pool = _pool(args.procs)
        for n, res in enumerate(pool.imap_unordered(screen_one, jobs), 1):
            rec = have[(res["stage"], res["type"])]
            rec["rows"].update(res["rows"])
            p = screen_path(w, res["stage"], res["type"])
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p + ".tmp", "w") as f:
                json.dump(rec, f)
            os.replace(p + ".tmp", p)
            if n % 10 == 0 or n == len(jobs):
                print(f"[screen {n}/{len(jobs)} {time.time() - t0:5.0f}s] {res['stage']} {res['type']}", flush=True)
        pool.close()

    # --- situations
    sit_path = os.path.join(OUT, w, "situations.json")
    situations = json.load(open(sit_path)) if os.path.exists(sit_path) else {}
    if args.pick:
        for stage, kind in tasks:
            p = screen_path(w, stage, kind)
            rows = json.load(open(p))["rows"] if os.path.exists(p) else {}
            situations[f"{stage}|{kind}"] = pick(rows, stage)
            print(f"{stage:17s} {kind:11s} " + " | ".join(s["label"] + (
                "" if s.get("ref_success") is None else (" (ref pass)" if s["ref_success"] else " (ref fail)"))
                for s in situations[f"{stage}|{kind}"]))
        with open(sit_path, "w") as f:
            json.dump(situations, f, indent=1)
    for stage, kind in [(r["stage"], k) for r in rungs for k in r["types"]]:
        situations.setdefault(f"{stage}|{kind}", [{"key": "s1", "seed": 1, "label": "typical", "ask": None}])

    # --- cells
    cells, todo, older = {}, [], set()
    for t in ticks:
        if t["alias_of"]:
            continue
        for r in rungs:
            for kind in r["types"]:
                for sit in situations[f"{r['stage']}|{kind}"]:
                    out = file_for(t, r["stage"], kind, sit["seed"])
                    ck = f"{t['key']}|{r['stage']}|{kind}|s{sit['seed']}"
                    if os.path.exists(out):
                        rec = old.get(ck) or _read_meta(out)
                        if rec is not None:
                            cells[ck] = {**rec, "file": os.path.relpath(out, OUT).replace("\\", "/")}
                        continue
                    if (only_s and r["stage"] not in only_s) or (only_t and t["key"] not in only_t):
                        continue
                    if t["body"] != TODAY:
                        older.add(t["key"])
                        continue
                    todo.append((w, r["stage"], kind, sit["seed"], t["path"], t["key"], out, t["body"]))
    n_sit = sum(len(v) for k, v in situations.items())
    print(f"{len(ticks)} ticks ({sum(not t['alias_of'] for t in ticks)} distinct policies), "
          f"{len(situations)} tasks, {n_sit} situations: {len(cells)} cells recorded, {len(todo)} to record here")
    if older:
        print(f"not recorded here (an older body; from an old checkout, docs/training_montage.md): "
              f"{', '.join(sorted(older))}")
    if args.stale:
        for ck, rec in sorted(cells.items()):
            tick = next(t for t in ticks if t["key"] == rec.get("tick", ck.split("|")[0]))
            if rec.get("recipe", {}).get("policy") != file_hash(tick["path"]):
                print(f"  stale policy: {ck}")
        print("(body / opponent staleness: compare recipe 'body' / 'opponent' across cells)")
    if args.record and todo:
        todo = todo[:args.limit] if args.limit else todo
        todo.sort(key=lambda j: (j[1], j[7], j[2]))     # by stage and body: a worker builds each env once
        write_index(w, ticks, rungs, situations, cells)
        t0 = time.time()
        results = map(record_one, todo) if args.procs <= 1 else _pool(args.procs).imap_unordered(record_one, todo, 2)
        if args.procs <= 1:
            _worker_init()
        for done, res in enumerate(results, 1):
            cells[f"{res['tick']}|{res['stage']}|{res['type']}|s{res['seed']}"] = res
            nov = f"  ? {', '.join(res['novel'])}" if res["novel"] else ""
            print(f"[{done}/{len(todo)} {time.time() - t0:5.0f}s] {res['tick']:24s} {res['stage']:16s} "
                  f"{res['type']:10s} s{res['seed']:<4d} {'PASS' if res['success'] else 'fail'} {res['how']:10s} "
                  f"{res['t']:5.1f}s sim {res['secs']:4.1f}s{nov}", flush=True)
            if done % 20 == 0:
                write_index(w, ticks, rungs, situations, cells)
    write_index(w, ticks, rungs, situations, cells)
    print(f"index: {os.path.relpath(idx_path, ROOT)}")


if __name__ == "__main__":
    main()
