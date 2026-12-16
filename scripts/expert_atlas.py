"""The expert atlas: what each of a multi-expert policy's experts goes with (docs/multi_expert.md
"Seeing the gate", sumo/moe_policy.py).

  .venv\\Scripts\\python.exe scripts\\expert_atlas.py                       # the ladder's current rung, latest.zip
  .venv\\Scripts\\python.exe scripts\\expert_atlas.py --n 16 --procs 6 --name live_1212
  .venv\\Scripts\\python.exe scripts\\expert_atlas.py --model F:\\snap\\latest.zip --run median_drills_advanced
  .venv\\Scripts\\python.exe scripts\\expert_atlas.py --report runs\\atlas\\live_1212   # re-analyse saved steps

Plays the policy (deterministic, as the gate and probe.py do) on its rung's stage, every episode type
in turn, and on each stage it rehearses (as rehearsal workers run them: curricula finished, the stage's
top dials), `--n` episodes each, and keeps every step's gate weights beside what is happening then:

  support     feet on the floor (0 airborne, 1, 2)       tilt      the chest's lean from upright (deg)
  hip         pelvis height / standing (height_base)     speed     the pelvis's ground speed (m/s)
  turn        the pelvis's yaw rate (deg/s)              down      any part but the feet on the floor
  touch       contacts with the opponent                 hands_on  hands touching the opponent (0-2)
  grips       hands holding (0-2)                        dist      pelvis to pelvis (m)
  edge        pelvis distance from the ring centre / ring radius
  facing      cos of the angle between my heading and the line to the opponent
  help        the hand-hold's share of the action (Stage._help_k)
  effort      the action's mean effort (0-1)             phase     t / the episode's length
  early       the first 0.5 s of an episode (shikiri, the start)

then per expert: its mean weight overall and per stage / episode type (as a share of the even 1/E),
how each feature moves with its weight (correlation), its **peak profile** (the steps where its weight
is in its top 5%, against all steps: standardized mean differences, and the stage / type mix there),
a draft caption from the peak profile, and its top moments (re-recorded as replays, `<out>/expert_N/`,
each meta "note" saying when it peaks, for the replay grid). Files in `runs/atlas/<name>/`:

  steps.npz     every step: weights, features, stage / type / episode / time
  bank.npz      every 8th step's raw observation (--bank-every), for scripts/gate_drift.py: has a later
                policy's gate moved far enough that these captions are stale? (--bank DIR makes one for an
                older atlas by playing its episodes again)
  atlas.json    the numbers below, per expert, and the draft captions
  report.md     the same as tables
  labels.json   {"model", "made", "experts": {"1": caption, ...}}: hand-edit the captions; the viewer
                shows them in the gate view's and the body card head's tooltips, from
                runs/atlas/labels.json (--install copies one there; the newest atlas installs itself
                unless --no-install)

Runs below normal priority, so it can run beside the ladder.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import numpy as np  # noqa: E402

FEATURES = ["support", "tilt", "hip", "speed", "turn", "down", "touch", "hands_on", "grips", "dist", "edge",
            "facing", "help", "effort", "phase", "early"]
# plain words for captions: (feature, high word, low word)
WORDS = {
    "support": ("both feet down", "airborne / one foot"), "tilt": ("leaning far", "upright"),
    "hip": ("standing tall", "hips low"), "speed": ("moving fast", "still"), "turn": ("turning", "not turning"),
    "down": ("on the ground", "on their feet"), "touch": ("in contact", "apart"), "hands_on": ("hands on them", "hands off"),
    "grips": ("gripping", "not gripping"), "dist": ("far from them", "close to them"), "edge": ("near the edge", "near the centre"),
    "facing": ("facing them", "turned away"), "help": ("helped", "unhelped"), "effort": ("high effort", "low effort"),
    "phase": ("late in the episode", "early in the episode"), "early": ("the start", "past the start"),
}
EARLY_S = 0.5
PEAK_Q = 0.95
OPP_FEATURES = ["touch", "hands_on", "grips", "dist", "facing"]   # undefined (NaN) without an opponent
BANK_EVERY = 8           # steps between the drift bank's observations (85k steps -> ~10k)
MOMENT_AFTER = 0.2       # s: top moments from here on (the first steps' gate says little)


# ---------------------------------------------------------------------------- collection
def _stage_env(stage: str, wrestler, zp: str, own: bool, record: bool = False):
    """The env as the rung's workers run `stage`: its own rung through rung_env (dials at the rung's
    difficulty and per type, progress from zp), a rehearsed one with curricula finished and its tops."""
    from rung_env import worker_env, set_progress_from
    if own:
        env = worker_env(stage, wrestler, zp, record=record, full_shikiri=True)
        set_progress_from(env, zp)
        return env
    if wrestler:
        os.environ["SUMO_WRESTLER"] = wrestler
    import ladder
    from sumo import roster
    from sumo.env import SumoEnv
    ladder.WRESTLER = wrestler
    kw = {}
    rung = ladder.BY_STAGE.get(stage, {})
    if rung.get("opponent"):
        opp = ladder.best_of(rung["opponent"])
        if opp:
            kw["opponent_path"] = opp
    env = SumoEnv(stage, stage_kwargs=kw, record=record, rehearsal=True,
                  athletes=[roster.resolve_athlete(wrestler)] if wrestler else None)
    if hasattr(env.stage, "full_shikiri_prob"):
        env.stage.full_shikiri_prob = 1.0
    return env


class _Probe:
    """Per-step features of wrestler A (see the docstring) from an env's state."""

    def __init__(self, env):
        m = env.model
        self.env = env
        self.me = env.wrestlers[0]
        self.opp = env.wrestlers[1] if env.opp is not None else None
        p = self.me.p
        self.pelvis = m.body(p + "pelvis").id
        self.chest = m.body(p + "chest").id
        names = [m.geom(g).name for g in range(m.ngeom)]
        self.mine = np.array([n.startswith(p) for n in names])
        self.theirs = np.array([self.opp is not None and n.startswith(self.opp.p) for n in names])
        self.feet = set(int(g) for g in self.me.foot_geoms)
        self.hands = set(int(g) for g in self.me.hand_geoms)
        self.opp_pelvis = m.body(self.opp.p + "pelvis").id if self.opp is not None else None
        self.prev = None

    def reset(self):
        self.prev = None

    def __call__(self, action) -> list:
        env, d = self.env, self.env.data
        xy = d.xpos[self.pelvis][:2].copy()
        R = d.xmat[self.pelvis].reshape(3, 3)
        yaw = float(np.arctan2(R[1, 0], R[0, 0]))
        speed = turn = 0.0
        if self.prev is not None:
            speed = float(np.linalg.norm(xy - self.prev[0]) / env.dt)
            dy = (yaw - self.prev[1] + np.pi) % (2 * np.pi) - np.pi
            turn = abs(float(np.degrees(dy) / env.dt))
        self.prev = (xy, yaw)
        tilt = float(np.degrees(np.arccos(np.clip(d.xmat[self.chest][8], -1.0, 1.0))))
        hb = float(getattr(self.me, "height_base", 0.0) or 0.0)
        hip = float(d.xpos[self.pelvis][2] / hb) if hb > 0 else float(d.xpos[self.pelvis][2])
        feet_down, down, touch, hands_on = set(), 0, 0, set()
        for c in d.contact[:d.ncon]:
            g1, g2 = int(c.geom1), int(c.geom2)
            for a, b in ((g1, g2), (g2, g1)):
                if not self.mine[a]:
                    continue
                if self.theirs[b]:
                    touch += 1
                    if a in self.hands:
                        hands_on.add(a)
                elif not self.mine[b]:             # the floor (or a prop)
                    if a in self.feet:
                        feet_down.add(a)
                    else:
                        down = 1
        grips = sum(1 for g in self.me.grips if g.active)
        dist = facing = float("nan")
        if self.opp_pelvis is not None:
            v = d.xpos[self.opp_pelvis][:2] - xy
            dist = float(np.linalg.norm(v))
            fwd = R[:2, 0] / max(np.linalg.norm(R[:2, 0]), 1e-9)
            facing = float(fwd @ v / max(dist, 1e-9))
        edge = float(np.linalg.norm(xy) / env.cfg.ring_radius)
        a = np.asarray(action, dtype=float)
        effort = float(np.clip((a[15:20] + 1.0) / 2.0, 0.0, 1.0).mean()) if a.size >= 20 else 0.0
        help_k = float(getattr(env.stage, "_help_k", 0.0) or 0.0)
        if self.opp is None:
            touch = grips = float("nan")
            hands_on = None
        return [len(feet_down), tilt, hip, speed, turn, down, touch, float("nan") if hands_on is None else len(hands_on),
                grips, dist, edge, facing,
                help_k, effort, 0.0, 1.0 if env.t < EARLY_S else 0.0]


def _collect(job) -> dict:
    """One stage (and goal): `n` episodes from `seed0`. Returns arrays."""
    import torch
    torch.set_num_threads(1)
    from sumo.full_speed import lower_priority
    lower_priority()
    from sumo.opponent import FrozenPolicy
    stage, goal, own, wrestler, zp, n, seed0, *rest = job
    bank_every = rest[0] if rest else 0
    env = _stage_env(stage, wrestler, zp, own)
    policy = FrozenPolicy(zp)
    env.stage.set_goal(goal)
    probe = _Probe(env)
    W, X, T, EP = [], [], [], []
    O, OI = [], []                                 # the drift bank: raw observations every bank_every steps
    types, seeds = [], []
    for k in range(n):
        seed = seed0 + k
        obs, _ = env.reset(seed=seed)
        probe.reset()
        rows = []
        while True:
            if bank_every and len(rows) % bank_every == 0:
                O.append(np.asarray(obs, np.float32).copy())
                OI.append(len(W) + len(rows))
            a = policy(obs)
            w = policy.gate()
            obs, r, term, trunc, info = env.step(a)
            if w is None:
                raise SystemExit(f"{zp}: not a multi-expert policy (no gate)")
            rows.append((w, probe(a), env.t))
            if term or trunc:
                break
        tmax = max(env.t, 1e-6)
        for w, f, t in rows:
            f[FEATURES.index("phase")] = t / tmax
            W.append(w)
            X.append(f)
            T.append(t)
            EP.append(k)
        types.append(str(getattr(env.stage, "ep_type", None) or goal or "-"))
        seeds.append(seed)
    return {"stage": stage, "goal": goal, "own": own, "W": np.array(W, np.float32), "X": np.array(X, np.float32),
            "T": np.array(T, np.float32), "EP": np.array(EP, np.int32), "types": types, "seeds": seeds,
            "O": np.array(O, np.float32), "OI": np.array(OI, np.int64)}


def collect(args, run, zp, out) -> str:
    import ladder
    from sumo.runs import parse_run
    from sumo.env import SumoEnv
    wrestler, stage = parse_run(run)
    info_path = os.path.join(os.path.dirname(zp), "run_info.json")
    rehearse = []
    if os.path.exists(info_path):
        with open(info_path, encoding="utf-8") as f:
            rehearse = [s for s in (json.load(f).get("rehearse") or "").split(",") if s]
    if args.stages:
        stages = [s for s in args.stages.split(",") if s]
    else:
        stages = [stage] + rehearse
    jobs = []
    for i, st in enumerate(stages):
        own = st == stage
        goals = [None]
        if own and not args.mix:                   # the rung's own stage: each episode type in turn
            probe_env = SumoEnv(st)
            goals = [g for g, _ in probe_env.stage.goals() if g] or [None]
            probe_env.close()
        for j, g in enumerate(goals):
            jobs.append((st, g, own, wrestler, zp, args.n, args.seed + 1000 * (10 * i + j), args.bank_every))
    parts, t0 = _play(jobs, args.procs, zp)
    W, X, T, ST, TY, EPG, SEED = [], [], [], [], [], [], []
    jobs_meta = []
    ep_base = 0
    for p in parts:
        n = len(p["W"])
        W.append(p["W"])
        X.append(p["X"])
        T.append(p["T"])
        ST += [p["stage"]] * n
        TY += [p["types"][e] for e in p["EP"]]
        EPG.append(p["EP"] + ep_base)
        SEED += [p["seeds"][e] for e in p["EP"]]
        jobs_meta.append({"stage": p["stage"], "goal": p["goal"], "own": p["own"], "first_episode": ep_base,
                          "seeds": p["seeds"], "types": p["types"]})
        ep_base += len(p["seeds"])
    path = os.path.join(out, "steps.npz")
    np.savez_compressed(path, W=np.concatenate(W), X=np.concatenate(X), T=np.concatenate(T),
                        stage=np.array(ST), type=np.array(TY), episode=np.concatenate(EPG), seed=np.array(SEED),
                        features=np.array(FEATURES))
    with open(os.path.join(out, "jobs.json"), "w", encoding="utf-8") as f:
        json.dump({"model": os.path.relpath(zp, ROOT), "run": run, "jobs": jobs_meta,
                   "made": time.strftime("%Y-%m-%d %H:%M")}, f, indent=1)
    print(f"{sum(len(w) for w in W)} steps in {time.time() - t0:.0f} s -> {os.path.relpath(path, ROOT)}", flush=True)
    if args.bank_every:
        _save_bank(parts, out)
    return path


def _play(jobs, procs, zp):
    """Plays the jobs (on `procs` processes), parts sorted by stage and goal."""
    print(f"{os.path.relpath(zp, ROOT)}: {len(jobs)} jobs x {jobs[0][5]} episodes "
          f"({', '.join(f'{s}:{g}' if g else s for s, g, *_ in jobs)}) on {procs} processes", flush=True)
    t0 = time.time()
    if procs > 1:
        import multiprocessing as mp
        with mp.get_context("spawn").Pool(procs) as pool:
            parts = []
            for p in pool.imap_unordered(_collect, jobs):
                parts.append(p)
                print(f"  {p['stage']}{':' + p['goal'] if p['goal'] else ''}: {len(p['W'])} steps "
                      f"({time.time() - t0:.0f} s)", flush=True)
    else:
        parts = []
        for j in jobs:
            parts.append(_collect(j))
            print(f"  {j[0]}{':' + j[1] if j[1] else ''}: {len(parts[-1]['W'])} steps ({time.time() - t0:.0f} s)", flush=True)
    parts.sort(key=lambda p: (p["stage"], p["goal"] or ""))
    return parts, t0


def _save_bank(parts, out, replayed: bool = False):
    """bank.npz: the raw observations every --bank-every steps, with the stage / type / step they came from, for
    scripts/gate_drift.py (a later policy's gate on the same states). Rows index steps.npz's steps, unless
    `replayed` (--bank: the episodes played again, maybe on a changed env, so not the steps.npz ones)."""
    from sumo.env import OBS_LAYOUT
    O, I, ST, TY = [], [], [], []
    base = 0
    for p in parts:
        O.append(p["O"])
        I.append(p["OI"] + base)
        ST += [p["stage"]] * len(p["O"])
        TY += [p["types"][e] for e in p["EP"][p["OI"]]] if len(p["OI"]) else []
        base += len(p["W"])
    path = os.path.join(out, "bank.npz")
    np.savez_compressed(path, obs=np.concatenate(O), step=np.concatenate(I), stage=np.array(ST), type=np.array(TY),
                        layout=np.array(OBS_LAYOUT), replayed=np.array(replayed))
    print(f"bank: {sum(len(o) for o in O)} observations ({OBS_LAYOUT}) -> {os.path.relpath(path, ROOT)}", flush=True)


def bank_for(out, procs):
    """Plays an existing atlas's episodes again (its policy.zip, jobs.json's seeds) for a bank only."""
    from sumo.runs import parse_run
    with open(os.path.join(out, "jobs.json"), encoding="utf-8") as f:
        meta = json.load(f)
    wrestler, _ = parse_run(meta["run"])
    zp = os.path.join(out, "policy.zip")
    every = BANK_EVERY
    jobs = [(j["stage"], j["goal"], j["own"], wrestler, zp, len(j["seeds"]), j["seeds"][0], every) for j in meta["jobs"]]
    parts, t0 = _play(jobs, procs, zp)
    print(f"played in {time.time() - t0:.0f} s", flush=True)
    _save_bank(parts, out, replayed=True)


# ---------------------------------------------------------------------------- analysis
def _caption(peak: list, mix: list) -> str:
    """A draft caption from the peak profile: the strongest standardized differences in words, then
    where those steps mostly are."""
    words = []
    for f, d in peak:
        if abs(d) < 0.4 or len(words) >= 3:
            continue
        hi, lo = WORDS.get(f, (f + " high", f + " low"))
        words.append(hi if d > 0 else lo)
    where = [f"{k} {v:.0%}" for k, v in mix[:2] if v >= 0.25]
    s = ", ".join(words) if words else "no clear situation"
    return s + (f" ({', '.join(where)})" if where else "")


def analyse(out: str) -> dict:
    z = np.load(os.path.join(out, "steps.npz"))
    W, X = z["W"].astype(np.float64), z["X"].astype(np.float64)
    stage, typ, ep, T = z["stage"], z["type"], z["episode"], z["T"]
    feats = [str(f) for f in z["features"]]
    N, E = W.shape
    even = 1.0 / E
    key = np.array([f"{s}:{t}" if t not in ("-", "None") else str(s) for s, t in zip(stage, typ)])
    groups = sorted(set(key))
    # opponent features mean nothing where there is none (atlases from before 2026-12-12 stored 0 there)
    for g in groups:
        at = key == g
        if not (X[at, feats.index("dist")] > 0).any():
            for f in OPP_FEATURES:
                X[at, feats.index(f)] = np.nan
    # every stage / type counts the same, however long its episodes run
    gw = np.zeros(N)
    for g in groups:
        at = key == g
        gw[at] = 1.0 / at.sum()
    gw /= gw.sum()

    def wmean(v, m):
        m = m & ~np.isnan(v)
        return float((gw[m] * v[m]).sum() / max(gw[m].sum(), 1e-12)) if m.any() else float("nan")

    allm = np.ones(N, bool)
    mu = np.array([wmean(X[:, i], allm) for i in range(len(feats))])
    sd = np.sqrt(np.array([wmean((X[:, i] - mu[i]) ** 2, allm) for i in range(len(feats))])) + 1e-9
    Z = (X - mu) / sd
    top = W.argmax(1)
    ent = -(W * np.log(np.clip(W, 1e-9, 1))).sum(1)
    res = {"steps": int(N), "experts": int(E), "episodes": int(len(set(ep.tolist()))),
           "gate": {"mean_top": float(W.max(1).mean()), "entropy": float(ent.mean()), "entropy_max": float(np.log(E)),
                    "dw_per_step": float(np.abs(np.diff(W, axis=0)).sum(1)[np.diff(ep) == 0].mean())},
           "groups": {g: int((key == g).sum()) for g in groups}, "by_expert": []}
    for e in range(E):
        w = W[:, e]
        wm = wmean(w, allm)
        r = {"expert": e + 1, "mean": wm, "share_of_even": wm / even, "top_share": wmean((top == e) * 1.0, allm)}
        r["by_group"] = {g: float(w[key == g].mean() / even) for g in groups}
        wz = (w - wm) / (np.sqrt(wmean((w - wm) ** 2, allm)) + 1e-12)
        r["corr"] = {f: wmean(wz * Z[:, i], allm) for i, f in enumerate(feats)}
        # the peak: this expert's top 5% of the (group-weighted) steps
        order = np.argsort(w)
        cum = np.cumsum(gw[order])
        thr = float(w[order[np.searchsorted(cum, PEAK_Q)]])
        pk = w >= thr
        r["peak_threshold"] = thr
        peak = sorted(((f, wmean(Z[:, i], pk)) for i, f in enumerate(feats) if not np.isnan(wmean(Z[:, i], pk))),
                      key=lambda x: -abs(x[1]))
        r["peak"] = peak
        mix = sorted(((g, float(gw[pk & (key == g)].sum() / gw[pk].sum())) for g in groups), key=lambda x: -x[1])
        mix = [(g, v) for g, v in mix if v > 0]
        r["peak_mix"] = mix
        # the peak steps' groups against the even share each group has overall (1 / groups)
        r["peak_lift"] = [(g, v * len(groups)) for g, v in mix[:4]]
        # top moments: the highest weight per episode (past the first steps), the best episodes first
        best = {}
        for i in np.argsort(-np.where(T >= MOMENT_AFTER, w, -1.0))[:4000]:
            k = int(ep[i])
            if k not in best:
                best[k] = int(i)
            if len(best) >= 6:
                break
        r["moments"] = [{"episode": int(ep[i]), "seed": int(z["seed"][i]), "stage": str(stage[i]), "type": str(typ[i]),
                         "t": round(float(T[i]), 2), "weight": round(float(w[i]), 3)} for i in best.values()]
        r["caption"] = _caption(peak, mix)
        res["by_expert"].append(r)
    return res


def report(res: dict, out: str, meta: dict) -> None:
    E = res["experts"]
    g = res["gate"]
    L = [f"# Expert atlas: {meta.get('model')}", "",
         f"{res['episodes']} episodes, {res['steps']} steps ({meta.get('made')}). Gate: top weight {g['mean_top']:.2f} on average "
         f"(even {1 / E:.3f}), entropy {g['entropy']:.2f} of {g['entropy_max']:.2f}, summed |dw| {g['dw_per_step']:.3f} a step.", "",
         "## Draft captions (labels.json; edit them there)", ""]
    for r in res["by_expert"]:
        L.append(f"- **{r['expert']}**: {r['caption']}  (mean {r['mean']:.3f}, leads {r['top_share']:.0%} of steps)")
    L += ["", "## Mean weight per stage / type, as a multiple of the even share", "",
          "| group | steps | " + " | ".join(str(e + 1) for e in range(E)) + " |",
          "|---|---|" + "---|" * E]
    for grp, n in res["groups"].items():
        cells = []
        for r in res["by_expert"]:
            v = r["by_group"][grp]
            cells.append(f"**{v:.2f}**" if v >= 1.4 else f"{v:.2f}")
        L.append(f"| {grp} | {n} | " + " | ".join(cells) + " |")
    feats = list(res["by_expert"][0]["corr"].keys())
    L += ["", "## Correlation of each expert's weight with each feature", "",
          "| feature | " + " | ".join(str(e + 1) for e in range(E)) + " |", "|---|" + "---|" * E]
    for f in feats:
        cells = []
        for r in res["by_expert"]:
            v = r["corr"][f]
            cells.append(f"**{v:+.2f}**" if abs(v) >= 0.25 else f"{v:+.2f}")
        L.append(f"| {f} | " + " | ".join(cells) + " |")
    L += ["", f"## Peak profiles (steps in each expert's top {1 - PEAK_Q:.0%}: standardized difference from all steps)", ""]
    for r in res["by_expert"]:
        diffs = ", ".join(f"{f} {d:+.1f}" for f, d in r["peak"][:6])
        mix = ", ".join(f"{k} {v:.0%}" for k, v in r["peak_mix"][:4])
        lift = ", ".join(f"{k} x{v:.1f}" for k, v in r["peak_lift"][:3])
        L.append(f"- **{r['expert']}** (weight >= {r['peak_threshold']:.2f}): {diffs}. Where: {mix}. Over-represented: {lift}.")
    L += ["", "## Top moments (replays in expert_N/)", ""]
    for r in res["by_expert"]:
        ms = "; ".join(f"{m['stage']}:{m['type']} seed {m['seed']} t {m['t']} ({m['weight']:.2f})" for m in r["moments"][:4])
        L.append(f"- **{r['expert']}**: {ms}")
    with open(os.path.join(out, "report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


def record_moments(res: dict, out: str, meta: dict, k: int) -> None:
    """Re-run each expert's top `k` moments' episodes with recording on, into expert_N/."""
    from sumo.opponent import FrozenPolicy
    from sumo.replay import export_replay
    from sumo.runs import parse_run
    zp = os.path.join(ROOT, meta["model"])
    wrestler, own_stage = parse_run(meta["run"])
    jobs = {(j["stage"], j["goal"]): j for j in meta["jobs"]}
    policy = FrozenPolicy(zp)
    envs = {}
    for r in res["by_expert"]:
        d = os.path.join(out, f"expert_{r['expert']}")
        if os.path.isdir(d):
            shutil.rmtree(d)
        os.makedirs(d, exist_ok=True)
        for m in r["moments"][:k]:
            job = next(j for j in meta["jobs"] if j["first_episode"] <= m["episode"] < j["first_episode"] + len(j["seeds"]))
            ek = (job["stage"], job["goal"])
            if ek not in envs:
                env = _stage_env(job["stage"], wrestler, zp, job["own"], record=True)
                env.stage.set_goal(job["goal"])
                envs[ek] = env
            env = envs[ek]
            obs, _ = env.reset(seed=m["seed"])
            while True:
                obs, _, term, trunc, info = env.step(env.drive(0, policy, obs))
                if term or trunc:
                    break
            name = f"e{r['expert']}_{m['stage']}_{m['type']}_s{m['seed']}_t{m['t']:.2f}.json"
            note = f"expert {r['expert']} peaks at t {m['t']:.2f} s ({m['weight']:.0%}): {r['caption']}"
            export_replay(env, env.frames, os.path.join(d, name),
                          {"stage": m["stage"], "model": meta["model"], "seed": m["seed"], "note": note,
                           "atlas_expert": r["expert"], "atlas_t": m["t"]})
    del jobs


def write_labels(res: dict, out: str, meta: dict) -> str:
    path = os.path.join(out, "labels.json")
    if os.path.exists(path):         # hand-edited captions survive a re-analysis
        with open(path, encoding="utf-8") as f:
            old = json.load(f)
        if old.get("edited"):
            return path
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"model": meta.get("model"), "made": meta.get("made"), "atlas": os.path.relpath(out, ROOT),
                   "edited": False,
                   "experts": {str(r["expert"]): r["caption"] for r in res["by_expert"]}}, f, indent=1, ensure_ascii=False)
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    from sumo.runs import add_policy_args, policy_of
    add_policy_args(ap)
    ap.add_argument("--n", type=int, default=12, help="episodes per stage (per episode type on the rung's own)")
    ap.add_argument("--seed", type=int, default=5000)
    ap.add_argument("--stages", default="", help="stages to play (default: the rung's own and what it rehearses)")
    ap.add_argument("--mix", action="store_true", help="the rung's own stage in its usual type mix, not each type in turn")
    ap.add_argument("--procs", type=int, default=4)
    ap.add_argument("--name", default=None, help="runs/atlas/<name> (default: the date and time)")
    ap.add_argument("--report", default=None, metavar="DIR", help="re-analyse an atlas folder's steps.npz, no playing")
    ap.add_argument("--moments", type=int, default=None,
                    help="top moments per expert to record as replays (default 3 when playing, none with --report; 0: none)")
    ap.add_argument("--bank-every", type=int, default=BANK_EVERY,
                    help="keep every Nth step's raw observation in bank.npz for gate_drift.py (0: none)")
    ap.add_argument("--bank", default=None, metavar="DIR",
                    help="play an existing atlas's episodes again for its bank.npz alone, and quit")
    ap.add_argument("--install", default=None, metavar="DIR", help="copy DIR/labels.json to runs/atlas/labels.json and quit")
    ap.add_argument("--no-install", action="store_true", help="don't make this atlas's labels the viewer's")
    args = ap.parse_args()

    installed = os.path.join(ROOT, "runs", "atlas", "labels.json")
    if args.install:
        shutil.copyfile(os.path.join(args.install, "labels.json"), installed)
        print(f"installed {os.path.join(args.install, 'labels.json')} -> {os.path.relpath(installed, ROOT)}")
        return
    if args.bank:
        bank_for(os.path.abspath(args.bank), args.procs)
        return
    if args.report:
        out = os.path.abspath(args.report)
    else:
        run, zp = policy_of(args)
        out = os.path.join(ROOT, "runs", "atlas", args.name or time.strftime("%Y%m%d_%H%M"))
        os.makedirs(out, exist_ok=True)
        # a snapshot of the policy: latest.zip moves while the ladder trains
        snap = os.path.join(out, "policy.zip")
        shutil.copyfile(zp, snap)
        vn = zp[:-4] + "_vecnormalize.pkl"
        if os.path.exists(vn):
            shutil.copyfile(vn, snap[:-4] + "_vecnormalize.pkl")
        for extra in ("rung_start.txt", "run_info.json"):
            src = os.path.join(os.path.dirname(zp), extra)
            if os.path.exists(src):
                shutil.copyfile(src, os.path.join(out, extra))
        collect(args, run, snap, out)
    with open(os.path.join(out, "jobs.json"), encoding="utf-8") as f:
        meta = json.load(f)
    res = analyse(out)
    with open(os.path.join(out, "atlas.json"), "w", encoding="utf-8") as f:
        json.dump({**{k: meta[k] for k in ("model", "run", "made")}, **res}, f, indent=1)
    report(res, out, meta)
    labels = write_labels(res, out, meta)
    moments = args.moments if args.moments is not None else (0 if args.report else 3)
    if moments > 0:
        record_moments(res, out, meta, moments)
    if not args.no_install:
        shutil.copyfile(labels, installed)
    print(open(os.path.join(out, "report.md"), encoding="utf-8").read().split("## Mean weight")[0])
    print(f"-> {os.path.relpath(out, ROOT)} (report.md, atlas.json, labels.json, expert_N/)")


if __name__ == "__main__":
    main()
