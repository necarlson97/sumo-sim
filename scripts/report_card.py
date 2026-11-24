"""Drill report card: how each episode type of a typed rung (drills_advanced, ...) is doing.

  .venv\\Scripts\\python.exe scripts\\report_card.py                    # now, from the latest chunk
  .venv\\Scripts\\python.exe scripts\\report_card.py --wait next        # after the next chunk's eval
  .venv\\Scripts\\python.exe scripts\\report_card.py --wait 14:30       # after the first chunk ending past 14:30
  .venv\\Scripts\\python.exe scripts\\report_card.py --no-probe         # logs only (seconds, not minutes)

Writes runs/report_cards/<stage>_<YYYYMMDD_HHMM>.md and .json, and prints the .md.

Two kinds of evidence, read differently:

* The logs (difficulty.json, teacher.json, the run's log, ladder.log). Each type's own
  difficulty adapter moves its difficulty to hold its training success between
  DIFFICULTY_DOWN and DIFFICULTY_UP, so training success says little: a type is
  learning when its *difficulty climbs*. Progress here is difficulty per million
  steps, the last chunk against the last three, and how long since a new high.
* The probe: each type played on the eval bodies with the policy as the chunk left it
  (latest.zip copied into the card's folder), at below-normal priority beside the ladder.
  "gate": every dial at its top, as the gate judges (ladder.evaluate's setup). "own": the
  type's own training dials with the hand-hold off, so "does it do this unhelped at the
  level it trains at". Seeds are fixed (70_000 + 1000 x body + i), so the next card pairs
  with this one episode by episode. The gate eval's own per-type numbers are ~6 episodes
  a type; these are --n (default 40) a type and setting.

"Differentiated" is whether the policy behaves differently per type rather than playing
one move for all: per-episode behaviour metrics (BEHAVIOUR, A's actions; not the start or
B's) standardised over the gate probe, each type's centroid, and leave-one-out
nearest-centroid accuracy (chance = 1 / types): how often an episode's behaviour alone
says which type it was, and which type it is mistaken for.
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import math
import os
import re
import shutil
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import numpy as np  # noqa: E402

LADDER_LOG = os.path.join(ROOT, "runs", "ladder.log")
OUT_ROOT = os.path.join(ROOT, "runs", "report_cards")
SEED0 = 70_000

# A's behaviour, per episode (step means of info): what separates one type's play from
# another's. Not the start (shikiri_start), B's walk (advancing) or the body (height).
BEHAVIOUR = ["hands_on", "com_off", "under", "hands_body_share", "belt_share", "blows_per_s", "back_dist",
             "hand_push", "shove", "blow", "dodge_side", "dodge_close", "dodge_aside", "dodge_touch",
             "carried_peak", "lift_s", "hands_released", "low_hip", "low_under", "drained"]

# progress labels (difficulty per million steps)
LEARNING = 0.01      # climbing at least this fast: 0 -> 1 in <= 100M steps
STALL_STEPS = 10e6   # no new high in this long: stalled
STUCK_HIGH = 0.05    # never got past this difficulty: stuck


# ---------------------------------------------------------------- waiting

EVAL_RE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)  (\S+): (after [\d.]+M steps|existing policy) eval (\{.*\})$")


def eval_lines(stage: str) -> list[tuple[dt.datetime, str, dict]]:
    out = []
    with open(LADDER_LOG, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = EVAL_RE.match(line.rstrip("\n"))
            if m and m.group(2) == stage:
                try:
                    out.append((dt.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S"), m.group(3), json.loads(m.group(4))))
                except json.JSONDecodeError:
                    pass
    return out


def wait_for_chunk(stage: str, spec: str) -> dt.datetime:
    """Block until the ladder logs `stage`'s eval after a chunk: the next one ('next'), or
    the first ending at or past HH:MM today (tomorrow if that's passed)."""
    now = dt.datetime.now()
    if spec == "next":
        after = now
    else:
        hh, mm = (int(x) for x in spec.split(":"))
        after = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if after < now - dt.timedelta(minutes=1):
            after += dt.timedelta(days=1)
    print(f"waiting for a {stage} chunk eval after {after:%Y-%m-%d %H:%M} ...", flush=True)
    while True:
        evs = [e for e in eval_lines(stage) if e[0] >= after and e[1].startswith("after")]
        if evs:
            print(f"chunk eval at {evs[0][0]:%H:%M:%S}", flush=True)
            return evs[0][0]
        time.sleep(30)


# ---------------------------------------------------------------- the logs

def value_at(history: list, step: float) -> float | None:
    """A step-function history [[step, value], ...]: its value at `step`."""
    v = None
    for s, x in history:
        if s > step:
            break
        v = x
    return v


def chunk_starts(run_log: str) -> list[int]:
    """The timestep each training chunk started at (train.py prints '(now N)' at its start)."""
    out = []
    if not os.path.exists(run_log):
        return out
    with open(run_log, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = re.search(r"mirror-symmetry loss .*\(now (\d+)\)", line)
            if m:
                out.append(int(m.group(1)))
    return out


def last_step(run_log: str) -> int | None:
    n = None
    with open(run_log, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = re.match(r"\[\s*(\d+)\]", line)
            if m:
                n = int(m.group(1))
    return n


def by_type_lines(run_log: str) -> list[tuple[int, dict]]:
    """train.py's 'by type' lines: [(step, {type: (success, ep share, step share)})]."""
    out = []
    pat = re.compile(r"(\w+) ([\d.]+) \(([\d.]+) eps, ([\d.]+) steps\)")
    with open(run_log, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = re.match(r"\[\s*(\d+)\] by type \(success", line)
            if m:
                body = line.split("):", 1)[1].split("|")[0]
                out.append((int(m.group(1)), {t: (float(s), float(e), float(st)) for t, s, e, st in pat.findall(body)}))
    return out


def type_progress(entry: dict, starts: list[int], now: int, top: float) -> dict:
    """One type's difficulty story from its difficulty.json entry."""
    h = entry.get("history") or []
    d_now = entry.get("difficulty", 0.0)
    hw = entry.get("high_water", d_now)
    out = dict(difficulty=d_now, high_water=hw)
    # the last chunk, and the last three (those that began after this type's first entry)
    def rate(since):
        d0 = value_at(h, since)
        if d0 is None or now <= since:
            return None
        return (d_now - d0) / ((now - since) / 1e6)
    recent = [s for s in starts if s < now]
    if len(recent) >= 2 and now - recent[-1] < 2e6:
        recent = recent[:-1]          # a chunk just begun says nothing yet: from the one before
    out["rate_last"] = rate(recent[-1]) if recent else None
    out["rate_3"] = rate(recent[-3]) if len(recent) >= 3 else None
    # when did it last set a new high?
    best, at = -1.0, None
    for s, x in h:
        if x > best + 1e-9:
            best, at = x, s
    out["since_high_M"] = (now - at) / 1e6 if at is not None else None
    # moves down in the last three chunks (a type bouncing at its level)
    since = recent[-3] if len(recent) >= 3 else (recent[0] if recent else 0)
    seg = [x for s, x in h if s >= since]
    out["downs"] = sum(1 for a, b in zip(seg, seg[1:]) if b < a - 1e-9)
    out["ups"] = sum(1 for a, b in zip(seg, seg[1:]) if b > a + 1e-9)
    # label
    if d_now >= 1.0:
        lab = "mastered" if d_now >= top - 1e-6 else "past the gate's dials"
    elif hw < STUCK_HIGH and (out["since_high_M"] or 0) >= 5:
        lab = "STUCK"
    elif out["since_high_M"] is not None and out["since_high_M"] * 1e6 >= STALL_STEPS:
        lab = "stalled"
    elif out["rate_last"] is not None and out["rate_last"] >= LEARNING:
        lab = "learning" if not out["rate_3"] or out["rate_last"] >= 0.5 * out["rate_3"] else "learning, slowing"
    else:
        lab = "slow"
    out["label"] = lab
    return out


# ---------------------------------------------------------------- the probe

_ENVS: dict = {}
_POL = None


def _worker_init(model: str, stage: str, wrestler: str | None, priority: str = "below"):
    global _POL, _ARGS
    if priority == "below":
        from live import lower_priority
        lower_priority()
    import torch
    torch.set_num_threads(1)
    if wrestler:
        os.environ["SUMO_WRESTLER"] = wrestler
    from sumo.opponent import FrozenPolicy
    _POL = FrozenPolicy(model)
    _ARGS = (stage, wrestler)


def _env(setting: str):
    """One env per setting: 'gate' as ladder.evaluate builds it, 'own' the same
    (its dials set per episode)."""
    if setting in _ENVS:
        return _ENVS[setting]
    from sumo import roster
    from sumo.env import SumoEnv
    stage, wrestler = _ARGS
    athletes = [roster.resolve_athlete(wrestler)] if wrestler else None
    env = SumoEnv(stage, athletes=athletes)
    if hasattr(env.stage, "full_shikiri_prob"):
        env.stage.full_shikiri_prob = 1.0
    for s in env.stages:
        s.judging = True
    if hasattr(env.stage, "start_mix"):
        env.stage.start_mix = (1.0, 0.0, 0.0)
    if getattr(env.stage, "mode_mix", None) and not getattr(env.stage, "judge_mix", False):
        env.stage.mode_mix = {next(iter(env.stage.mode_mix)): 1.0}
    _ENVS[setting] = env
    return env


def _run_job(job: dict) -> list[dict]:
    """One (setting, type, body) block of episodes."""
    from sumo import roster
    from sumo import difficulty as difficulty_mod
    stage = _ARGS[0]
    env = _env(job["setting"])
    dials = job.get("dials")
    if dials is not None:
        env.set_dials({k: v for k, v in dials.items() if k != "body"})
    bd = job["body_difficulty"]
    name, hz, wz = roster.eval_bodies(bd)[job["body"]]
    tags = roster.load_tags()
    rest = env.athletes[1:]
    recs = []
    for seed in job["seeds"]:
        real, shown = roster.random_mods(np.random.default_rng(seed), bd, tags, hz, wz)
        env.set_athletes([roster.size_athlete(hz, wz, real, name)] + rest, shown={0: shown})
        env.stage.force_type = job["type"]
        obs, _ = env.reset(seed=seed)
        helped = getattr(env.stage, "_helped", None)
        vals: dict = {}
        while True:
            obs, r, term, trunc, info = env.step(env.drive(0, _POL, obs))
            for k, v in info.items():
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    vals.setdefault(k, []).append(v)
            if term or trunc:
                break
        ok = difficulty_mod.episode_success(stage, term, trunc, info)
        kim = info.get("kimarite")
        if ok:
            how = kim or "won"
        elif info.get("loss"):
            how = "A lost"
        elif kim:
            how = f"off-slot {kim}"          # B went down, but not by this type's play
        else:
            how = "time" if trunc else "ended"
        recs.append(dict(setting=job["setting"], type=job["type"], body=name, seed=seed, ok=bool(ok),
                         helped=bool(helped) if helped is not None else None, t=round(float(env.t), 2),
                         how=str(how), m={k: float(np.mean(v)) for k, v in vals.items()}))
    env.stage.force_type = None
    return recs


# How much signal (2026-11-23). What the card's probe feeds, and the episodes each needs:
# * a type's level, to +-HALF_WIDTH (95% Wilson half-width): ~65 at p 0.5, ~55 at 0.3,
#   ~35 at 0.15, ~25 at 0 (0/25: upper bound 0.13, enough to call it stuck);
# * a change since the last card (same seeds, paired): two checkpoints flip 30-45% of
#   drill seeds (ladder.PAIRED_Z's note), so a 0.15 change at 2 standard errors needs
#   n = 4 x 0.35 / 0.15^2 ~ 62. Chunk-to-chunk changes of ~0.05 would need ~550 a type:
#   not worth measuring, so compare cards a few chunks apart;
# * "own" (help off at the type's level) only has to show the help carrying a type
#   (training success ~0.3 against unhelped ~0.05): 30 is plenty;
# * differentiation: 8 types x 25+ episodes puts its accuracy within a few points.
# So the gate setting runs in rounds of ROUND per eval body (25 a type), stopping a type
# once its interval is within HALF_WIDTH, to at most GATE_MAX; "own" runs OWN_N once.
HALF_WIDTH = 0.12
ROUND = 5            # episodes per eval body per round (x 5 bodies)
GATE_MAX = 65
OWN_N = 30


def run_probe(model: str, stage: str, wrestler: str | None, types: list[str], per_type: dict,
              gate_max: int, own_n: int, procs: int, body_top: float, priority: str) -> list[dict]:
    from concurrent.futures import ProcessPoolExecutor
    from sumo import roster
    nb = len(roster.eval_bodies(1.0))

    def block(setting, t, dials, bd, lo, hi):
        return [dict(setting=setting, type=t, body=b, dials=dials, body_difficulty=bd,
                     seeds=[SEED0 + 1000 * b + i for i in range(lo, hi)]) for b in range(nb)]

    own_jobs = []
    for t in types:
        own = per_type.get(t, {}).get("values")
        if own and per_type[t].get("difficulty", 0) < 1.0 and own_n > 0:
            d = dict(own)
            d["hand_hold"] = min(d.get("hand_hold", 0.0), 0.0)     # help off at its own level
            own_jobs += block("own", t, d, d.get("body", body_top), 0, math.ceil(own_n / nb))
    out = []
    t0 = time.time()
    done = {t: 0 for t in types}          # gate episodes per body so far
    open_types = list(types)
    with ProcessPoolExecutor(procs, initializer=_worker_init, initargs=(model, stage, wrestler, priority)) as ex:
        rnd = 0
        while open_types:
            per = min(ROUND, math.ceil(gate_max / nb) - done[open_types[0]])
            jobs = []
            for t in open_types:
                jobs += block("gate", t, None, body_top, done[t], done[t] + per)
                done[t] += per
            if rnd == 0:
                jobs += own_jobs           # alongside the first round
            n_eps = sum(len(j["seeds"]) for j in jobs)
            print(f"probe round {rnd + 1}: {', '.join(open_types)} to {done[open_types[0]] * nb} gate episodes"
                  f"{' + own' if rnd == 0 and own_jobs else ''} ({n_eps} episodes)", flush=True)
            for recs in ex.map(_run_job, jobs):
                out += recs
            print(f"  done ({time.time() - t0:.0f} s)", flush=True)
            still = []
            for t in open_types:
                rs = [r for r in out if r["type"] == t and r["setting"] == "gate"]
                k = sum(r["ok"] for r in rs)
                lo, hi = wilson(k, len(rs))
                if (hi - lo) / 2 > HALF_WIDTH and done[t] * nb < gate_max:
                    still.append(t)
            open_types = still
            rnd += 1
    return out


# ---------------------------------------------------------------- statistics

def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, c - h), min(1.0, c + h)


def differentiation(recs: list[dict], types: list[str]) -> dict:
    """Leave-one-out nearest-centroid accuracy of telling the type from behaviour alone."""
    keys = [k for k in BEHAVIOUR if all(k in r["m"] for r in recs)]
    if len(recs) < 2 * len(types) or not keys:
        return {}
    X = np.array([[r["m"][k] for k in keys] for r in recs])
    y = np.array([types.index(r["type"]) for r in recs])
    mu, sd = X.mean(0), X.std(0)
    keep = sd > 1e-9
    X, keys = (X[:, keep] - mu[keep]) / sd[keep], [k for k, f in zip(keys, keep) if f]
    K = len(types)
    sums = np.array([X[y == c].sum(0) for c in range(K)])
    cnt = np.array([(y == c).sum() for c in range(K)])
    pred = []
    for i in range(len(X)):
        s, c = sums.copy(), cnt.copy().astype(float)
        s[y[i]] -= X[i]
        c[y[i]] -= 1
        cen = s / np.maximum(c, 1)[:, None]
        dist = ((cen - X[i]) ** 2).sum(1)
        dist[c == 0] = np.inf
        pred.append(int(np.argmin(dist)))
    pred = np.array(pred)
    out = {"keys": keys, "accuracy": float((pred == y).mean()), "chance": 1.0 / K, "types": {}}
    for c, t in enumerate(types):
        m = y == c
        if not m.any():
            continue
        wrong = pred[m][pred[m] != c]
        conf = None
        if len(wrong):
            vals, counts = np.unique(wrong, return_counts=True)
            conf = (types[int(vals[np.argmax(counts)])], float(counts.max() / m.sum()))
        cen = X[m].mean(0)
        top = sorted(zip(keys, cen), key=lambda kv: -abs(kv[1]))[:3]
        out["types"][t] = dict(recall=float((pred[m] == c).mean()), confused_with=conf,
                               signature=[(k, round(float(v), 2)) for k, v in top])
    return out


def paired_change(now: list[dict], before: list[dict]) -> tuple[float, float, int] | None:
    """(success now - before, its standard error, n pairs) over the same (body, seed)."""
    old = {(r["body"], r["seed"]): r["ok"] for r in before}
    d = [float(r["ok"]) - float(old[(r["body"], r["seed"])]) for r in now if (r["body"], r["seed"]) in old]
    if len(d) < 5:
        return None
    d = np.array(d)
    se = max(float(d.std(ddof=1)) / math.sqrt(len(d)), 1.0 / len(d))
    return float(d.mean()), se, len(d)


# ---------------------------------------------------------------- the card

def fmt(x, f="{:.2f}", none="-"):
    return none if x is None else f.format(x)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", default=None, help="run name (default: the ladder's current rung)")
    ap.add_argument("--wait", default=None, help="'next' or HH:MM: wait for that chunk's eval first")
    ap.add_argument("--no-probe", action="store_true")
    ap.add_argument("--gate-max", type=int, default=GATE_MAX, help="gate-setting episodes per type at most "
                    "(rounds of 25 until the type's 95%% interval is within +-HALF_WIDTH)")
    ap.add_argument("--own-n", type=int, default=OWN_N, help="own-setting episodes per type (0: skip)")
    ap.add_argument("--priority", choices=["below", "normal"], default="below",
                    help="below: beside the ladder without slowing it (slow when the CPU is full); "
                         "normal: ~3x faster, slows training a little meanwhile")
    ap.add_argument("--procs", type=int, default=4)
    ap.add_argument("--types", default=None, help="probe only these types (comma list)")
    ap.add_argument("--model", default=None, help="a policy zip instead of the run's latest.zip")
    args = ap.parse_args()

    import ladder
    from live import current_ladder_run, parse_run
    from sumo import run_dirs, teacher as teacher_mod

    run = args.run or current_ladder_run()
    wrestler, stage = parse_run(run)
    ladder.WRESTLER = wrestler
    rung = ladder.BY_STAGE.get(stage, {})
    rdir = run_dirs.path(run)
    if args.wait:
        wait_for_chunk(stage, args.wait)
        time.sleep(5)

    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M")
    out_dir = os.path.join(OUT_ROOT, f"{stage}_{stamp}")
    os.makedirs(out_dir, exist_ok=True)
    # the policy as the chunk left it, copied so the next chunk's save can't change it mid-probe
    src = os.path.abspath(args.model) if args.model else os.path.join(rdir, "latest.zip")
    model = os.path.join(out_dir, "policy.zip")
    shutil.copy2(src, model)
    for extra in ("_vecnormalize.pkl",):
        p = src[:-4] + extra
        if os.path.exists(p):
            shutil.copy2(p, model[:-4] + extra)
    if os.path.exists(os.path.join(os.path.dirname(src), "rung_start.txt")):
        shutil.copy2(os.path.join(os.path.dirname(src), "rung_start.txt"), out_dir)

    diff = json.load(open(os.path.join(rdir, "difficulty.json")))
    per_type = diff.get("types") or {}
    teach = teacher_mod.load(rdir, teacher_mod.STATE_FILE) or {}
    run_log = os.path.join(ROOT, "runs", f"{run}.log")
    starts = chunk_starts(run_log)
    now_step = last_step(run_log) or 0
    rung_start = None
    try:
        rung_start = int(open(os.path.join(rdir, "rung_start.txt")).read().strip())
    except (OSError, ValueError):
        pass
    top = 1.0
    m = None
    with open(LADDER_LOG, encoding="utf-8", errors="replace") as f:
        for line in f:
            if f"--run-name {run} " in line:
                m = re.search(r"--difficulty-max ([\d.]+)", line) or m
    if m:
        top = float(m.group(1))
    types = list(teach.get("nominal") or per_type)
    if args.types:
        types = [t for t in types if t in args.types.split(",")]

    progress = {t: type_progress(per_type[t], starts, now_step, top) for t in types if t in per_type}
    bt = by_type_lines(run_log)
    last_bt = bt[-1][1] if bt else {}
    evs = eval_lines(stage)
    gate_types = {}
    for t in types:      # the gate eval's per-type success, pooled over the last 3 chunk evals
        xs = [e[2].get("types", {}).get(t) for e in evs[-3:]]
        xs = [x for x in xs if x is not None]
        gate_types[t] = float(np.mean(xs)) if xs else None

    # ---- probe
    recs = []
    if not args.no_probe:
        recs = run_probe(model, stage, wrestler, types, per_type, args.gate_max, args.own_n, args.procs, 1.0,
                         args.priority)
    gate_recs = [r for r in recs if r["setting"] == "gate"]
    diffn = differentiation(gate_recs, types) if gate_recs else {}

    prev = None
    for p in sorted(glob.glob(os.path.join(OUT_ROOT, f"{stage}_*", "card.json")), reverse=True):
        if os.path.dirname(p) != out_dir:
            try:
                prev = json.load(open(p))
                prev["_path"] = p
            except (OSError, json.JSONDecodeError):
                prev = None
            if prev and prev.get("episodes"):
                break                 # the last card with a probe (a --no-probe card has nothing to pair)
            prev = None

    # ---- per type table
    rows = {}
    for t in types:
        r = dict(progress.get(t, {}))
        e = per_type.get(t, {})
        vals = e.get("values", {})
        r["help"] = max(0.0, vals.get("hand_hold", 0.0)) if "hand_hold" in vals else None
        r["train_success_fast"] = (teach.get("fast") or {}).get(t)
        r["train_success_slow"] = (teach.get("slow") or {}).get(t)
        r["episodes_total"] = (teach.get("count") or {}).get(t)
        r["share_nominal"] = (teach.get("nominal") or {}).get(t)
        r["share_teacher"] = (teach.get("weights") or {}).get(t)
        if t in last_bt:
            r["share_eps"], r["share_steps"] = last_bt[t][1], last_bt[t][2]
        r["gate_eval_last3"] = gate_types.get(t)
        for setting in ("gate", "own"):
            rs = [x for x in recs if x["type"] == t and x["setting"] == setting]
            if not rs:
                continue
            k = sum(x["ok"] for x in rs)
            lo, hi = wilson(k, len(rs))
            bodies = {}
            for x in rs:
                bodies.setdefault(x["body"], []).append(x["ok"])
            hows = {}
            for x in rs:
                if not x["ok"]:
                    hows[x["how"]] = hows.get(x["how"], 0) + 1
            r[setting] = dict(n=len(rs), success=k / len(rs), lo=lo, hi=hi,
                              bodies={b: float(np.mean(v)) for b, v in bodies.items()},
                              fails=dict(sorted(hows.items(), key=lambda kv: -kv[1])[:4]),
                              helped=sum(bool(x["helped"]) for x in rs))
            if setting == "gate" and prev:
                pr = [x for x in prev.get("episodes", []) if x["type"] == t and x["setting"] == "gate"]
                pc = paired_change(rs, pr) if pr else None
                if pc:
                    r["gate"]["vs_prev"] = pc
        rows[t] = r

    # ---- flags
    flags = []
    for t, r in rows.items():
        lab = r.get("label", "")
        g = r.get("gate")
        if lab == "STUCK":
            flags.append(f"**{t}** is stuck at difficulty {r['difficulty']:.2f} (high {r['high_water']:.2f}) with "
                         f"training success {fmt(r['train_success_slow'])} over {r['episodes_total']} episodes: the help "
                         f"or the success rule, not more training.")
        if lab == "stalled":
            flags.append(f"**{t}** has set no new high in {r['since_high_M']:.0f}M steps (difficulty {r['difficulty']:.2f}, "
                         f"{r['ups']} up / {r['downs']} down lately).")
        if r.get("difficulty", 0) >= 1.0 and (r.get("share_teacher") or 0) >= 0.9 * (r.get("share_nominal") or 1):
            flags.append(f"**{t}** is at its top ({r['difficulty']:.2f}) but still takes {fmt(r.get('share_eps'))} of "
                         f"episodes ({fmt(r.get('share_steps'))} of steps).")
        if g and r.get("difficulty", 0) >= 1.0 and g["hi"] < (rung.get("gate") or 0):
            flags.append(f"**{t}** is mastered in training but the gate probe has it at {g['success']:.2f} "
                         f"[{g['lo']:.2f}, {g['hi']:.2f}], under the gate's {rung.get('gate')}: training and judging disagree.")
        o = r.get("own")
        if (o and r.get("help") and r["help"] > 0.2 and (r.get("train_success_slow") or 0) >= 0.2
                and o["success"] < 0.5 * r["train_success_slow"]):
            flags.append(f"**{t}** trains at help {r['help']:.2f} with success {fmt(r['train_success_slow'])}, "
                         f"but unhelped at its own level only {o['success']:.2f}: the help is carrying it.")
        if g and g["bodies"]:
            lo_b = min(g["bodies"].items(), key=lambda kv: kv[1])
            hi_b = max(g["bodies"].items(), key=lambda kv: kv[1])
            if hi_b[1] - lo_b[1] >= 0.4:
                flags.append(f"**{t}** depends on the body: {lo_b[0]} {lo_b[1]:.2f} vs {hi_b[0]} {hi_b[1]:.2f}.")
    if diffn:
        for t, d in diffn["types"].items():
            if d["recall"] < 1.5 * diffn["chance"] and d["confused_with"]:
                flags.append(f"**{t}** plays like {d['confused_with'][0]} (recognised from behaviour in "
                             f"{d['recall']:.0%} of episodes, chance {diffn['chance']:.0%}).")

    # ---- write
    L = []
    L.append(f"# Report card: {run} ({stage})")
    L.append("")
    when = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    steps_in = f"{(now_step - rung_start) / 1e6:.0f}M steps into the rung" if rung_start else ""
    L.append(f"{when}, step {now_step:,} ({steps_in}; {len([s for s in starts if not rung_start or s >= rung_start])} chunks). "
             f"Rung difficulty {diff.get('difficulty', 0):.2f} (high {diff.get('high_water', 0):.2f}); gate {rung.get('gate')} "
             f"on every eval body. Policy: `{os.path.relpath(model, ROOT)}` (copy of `{os.path.relpath(src, ROOT)}`).")
    # the code the probe runs (this checkout) against the code the judged chunk trained on
    train_starts = []
    with open(LADDER_LOG, encoding="utf-8", errors="replace") as f:
        for line in f:
            if f"--run-name {run} " in line and "  train " in line:
                train_starts.append(dt.datetime.strptime(line[:19], "%Y-%m-%d %H:%M:%S"))
    pol_time = dt.datetime.fromtimestamp(os.path.getmtime(src))
    began = max((t for t in train_starts if t < pol_time), default=None)
    newer = sorted(os.path.relpath(p, ROOT) for p in glob.glob(os.path.join(ROOT, "sumo", "*.py"))
                   if began and dt.datetime.fromtimestamp(os.path.getmtime(p)) > began)
    if newer and recs:
        L.append(f"**Code changed since this policy's chunk began ({began:%H:%M}):** {', '.join(newer)}. "
                 f"The probe runs today's code, so its stage and judging may differ from what the policy trained on.")
    if evs:
        e = evs[-1]
        L.append(f"Last chunk eval ({e[0]:%H:%M}): success {e[2].get('success', 0):.3f} +- {e[2].get('success_se', 0):.3f}, "
                 f"pundit {e[2].get('pundit_score', 0):.3f}.")
    L.append("")
    L.append("## Progress (from the logs)")
    L.append("")
    L.append("Difficulty climbs per million steps; training success is held near the adapter's band, so read the climb.")
    L.append("")
    L.append("| type | verdict | difficulty (high) | /M last chunk | /M last 3 | since high | up/down | help | train success | eps / steps share (nominal) | gate eval, last 3 |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for t, r in rows.items():
        L.append(f"| {t} | {r.get('label', '-')} | {fmt(r.get('difficulty'))} ({fmt(r.get('high_water'))}) | "
                 f"{fmt(r.get('rate_last'), '{:+.3f}')} | {fmt(r.get('rate_3'), '{:+.3f}')} | "
                 f"{fmt(r.get('since_high_M'), '{:.0f}M')} | {r.get('ups', 0)}/{r.get('downs', 0)} | {fmt(r.get('help'))} | "
                 f"{fmt(r.get('train_success_slow'))} | {fmt(r.get('share_eps'))} / {fmt(r.get('share_steps'))} "
                 f"({fmt(r.get('share_nominal'))}) | {fmt(r.get('gate_eval_last3'))} |")
    if recs:
        L.append("")
        L.append(f"## Probe (eval bodies, seeds from {SEED0}; gate up to {args.gate_max} a type, stopping once "
                 f"+-{HALF_WIDTH}; own {args.own_n})")
        L.append("")
        L.append("gate = every dial at its top, as judged; own = the type's training dials, help off.")
        L.append("")
        L.append("| type | gate n | gate success [95%] | vs last card (paired) | own success [95%] | by body (gate) | how gate episodes failed |")
        L.append("|---|---|---|---|---|---|---|")
        for t, r in rows.items():
            g, o = r.get("gate"), r.get("own")
            gs = f"{g['success']:.2f} [{g['lo']:.2f}, {g['hi']:.2f}]" if g else "-"
            vp = g.get("vs_prev") if g else None
            vps = f"{vp[0]:+.2f} +- {vp[1]:.2f}" if vp else "-"
            os_ = f"{o['success']:.2f} [{o['lo']:.2f}, {o['hi']:.2f}]" if o else "(at its top)"
            bs = " ".join(f"{b} {v:.2f}" for b, v in g["bodies"].items()) if g else "-"
            fs = ", ".join(f"{k} {v}" for k, v in g["fails"].items()) if g else "-"
            L.append(f"| {t} | {g['n'] if g else 0} | {gs} | {vps} | {os_} | {bs} | {fs} |")
        if prev:
            L.append("")
            L.append(f"Paired against `{os.path.relpath(prev['_path'], ROOT)}`.")
    if diffn:
        L.append("")
        L.append("## Differentiation (gate probe)")
        L.append("")
        L.append(f"Type told from behaviour alone (leave-one-out nearest centroid on {len(diffn['keys'])} metrics): "
                 f"**{diffn['accuracy']:.0%}** (chance {diffn['chance']:.0%}).")
        L.append("")
        L.append("| type | recognised | mistaken for | signature (z of its mean) |")
        L.append("|---|---|---|---|")
        for t, d in diffn["types"].items():
            cw = f"{d['confused_with'][0]} ({d['confused_with'][1]:.0%})" if d["confused_with"] else "-"
            sig = ", ".join(f"{k} {v:+.1f}" for k, v in d["signature"])
            L.append(f"| {t} | {d['recall']:.0%} | {cw} | {sig} |")
    L.append("")
    L.append("## Look at")
    L.append("")
    L += [f"- {f}" for f in flags] or ["- nothing flagged"]
    if recs:
        worst = sorted((r["gate"]["success"], t) for t, r in rows.items() if r.get("gate") and r.get("difficulty", 0) < 1.0)
        if worst:
            t = worst[0][1]
            L.append("")
            L.append(f"Replays of the weakest type ({t}), as the gate plays it:")
            L.append("")
            L.append("```powershell")
            L.append(f".venv\\Scripts\\python.exe scripts\\probe.py --goal {t} --unassisted --n 12 "
                     f"--model {os.path.relpath(model, ROOT)} --out runs\\probe\\card_{t}")
            L.append("```")
    md = "\n".join(L) + "\n"
    with open(os.path.join(out_dir, "card.md"), "w", encoding="utf-8") as f:
        f.write(md)
    with open(os.path.join(out_dir, "card.json"), "w") as f:
        json.dump(dict(run=run, stage=stage, when=when, step=now_step, rows=rows, differentiation=diffn,
                       flags=flags, episodes=recs), f, default=float)
    print(md)
    print(f"-> {os.path.relpath(out_dir, ROOT)}")


if __name__ == "__main__":
    main()
