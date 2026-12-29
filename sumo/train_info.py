"""A summary of how a policy was trained, for the Godot viewer's training card.

`summarize("runs/median_shikiri_rise/best.zip")` gathers:
  run, file, steps     the run directory's name, which zip, and the timesteps
                       the policy had trained for when it was saved
  scalars              the last value (at or before `steps`) of each SB3
                       TensorBoard scalar: losses, entropy, KL, explained
                       variance, action std, mean episode return / length ...
  history              a few of those scalars over the whole run, downsampled,
                       for sparklines ({tag: [[step, value], ...]})
  gaps                 stretches of the step axis this run never trained: [[last step
                       before, first after], ...] (a rung left for a detour and come back
                       to adopts the detour's policy, its step count far on); the charts
                       squeeze each to a few pixels and break their lines there
  gate, evals          the ladder's success threshold for the stage, and every
                       gate evaluation runs/ladder.log recorded for this run
  gate_metric          the rung's extra condition, [info key, threshold] (a
                       negative threshold means "at most"), if it has one
  gate_also            more such conditions ([[key, threshold], ...]), if any
  max_ep_len           the longest a training episode can run, in steps (the
                       stage's and its rehearsals' time limits), to scale
                       rollout/ep_len_mean
  difficulty           the ladder's dials over the run, as staircases on the
                       TensorBoard step axis: {"push": [[step, value], ...],
                       "body": [...], "difficulty": [...]} (push strength, body
                       randomization, and the adaptive difficulty driving them;
                       see scripts/ladder.py, sumo/difficulty.py). Each eval
                       also gets its "step" when TensorBoard's clock can place it.
  teacher              the teacher's episode-type shares over the run (sumo/teacher.py):
                       {"nominal": {type: share}, "labels": {type: name},
                       "history": [[step, {type: share}], ...]}
  body_teacher         the same for the body teacher's region shares (body-randomized
                       rungs: runs/<run>/body_teacher.json; plain region names as labels;
                       without one, the natural region shares and "fixed": true)
  rehearse_teacher     the same for the rehearsal teacher's stage shares (runs/<run>/
                       rehearse_teacher.json), plus "remembered" {stage: success} (forgotten
                       rungs being brought back) and "slip" {stage: slip now}
  bodies               on body-randomized runs, the gate's test bodies (= the body regions):
                       name -> {glyph, size_t, height_cm, weight_kg} (sumo/glyph.py)
  ladder, ladder_at    the ladder's rungs (stage names, in order) and the one the
                       ladder is climbing now (last "--run-name" in runs/ladder.log)
  ladder_status        each rung as the climb stands (scripts/ladder.py's lineage,
                       docs/glossary.md "Worked on"): {stage: {"state": "passed" | "now"
                       | "regate" (passed, above a detour: re-gated on the way back up)
                       | "worked" (above a detour, worked on, not passed: it adopts the
                       detour's policy) | "ahead", "difficulty", "regate": {ok, gate_score,
                       own_gate_score} once re-gated with this climb's policy,
                       "forgotten": {by, success, own_success, gate_score, own_gate_score,
                       bodies, t, relearned: {t, success} once it passed again} on a rung
                       below found forgotten (its forgotten.json: rehearsed by every rung
                       above it until remembered again)}}
  side_run             a run outside the ladder (its name not a rung's; run_info.json):
                       {"run", "note"}; ladder_at is then the stage it trains, and its
                       gate evals / chunks come from its own runs/<run>/ladder.log
  forward              on a detour rung (runs/<run>/forward.json): the stages above it its
                       gate also asks not to be forgotten: {"forgot": FORGOT, "stages":
                       {stage: {"baseline": gate score, "baseline_success"}}, "history":
                       [{"t", "stages": {stage: {success, gate_score, baseline_gate_score,
                       forgotten}}}]}; each eval gets "forward_ok" from the check after it

Everything is optional: a run with no TensorBoard logs or ladder history just
leaves those parts out.
"""
from __future__ import annotations

import glob
import json
import os
import re
import time
import zipfile

from sumo import run_dirs

HISTORY_TAGS = ["rollout/ep_rew_mean", "rollout/ep_len_mean", "train/loss", "train/value_loss",
                "train/entropy_loss", "train/explained_variance", "train/std", "train/approx_kl"]
HISTORY_POINTS = 120
# Each chunk's eval plays only a couple of episodes per eval body and episode type (the
# same seeds and type schedule every time), so one eval's body x type cell is all but
# noise. Each eval also carries "pooled": its cells averaged with the evals before it,
# up to POOL_CHUNKS of them (equal counts per cell, so the mean of rates is the pooled rate).
POOL_CHUNKS = 4


def _num_timesteps(zip_path: str) -> int | None:
    try:
        with zipfile.ZipFile(zip_path) as z:
            return int(json.loads(z.read("data").decode())["num_timesteps"])
    except Exception:
        return None


CLOCK_TAG = "time/fps"     # logged every rollout: its wall times map clock time to steps


def _tb_scalars(run_dir: str, clock: list | None = None) -> dict[str, list[tuple[int, float]]]:
    """Every scalar in run_dir/tb/*, merged across resumed runs, sorted by step.
    `clock`, if given, gets (wall time, step) pairs from CLOCK_TAG."""
    try:
        from tensorboard.backend.event_processing.event_accumulator import EventAccumulator
    except ImportError:
        return {}
    out: dict[str, dict[int, float]] = {}
    for sub in sorted(glob.glob(os.path.join(run_dir, "tb", "*"))):
        if not os.path.isdir(sub):
            continue
        acc = EventAccumulator(sub, size_guidance={"scalars": 0})
        acc.Reload()
        for tag in acc.Tags().get("scalars", []):
            series = out.setdefault(tag, {})
            for e in acc.Scalars(tag):
                series[int(e.step)] = float(e.value)      # a later file wins a repeated step
                if clock is not None and tag == CLOCK_TAG:
                    clock.append((float(e.wall_time), int(e.step)))
    if clock is not None:
        clock.sort()
    return {tag: sorted(s.items()) for tag, s in out.items()}


GAP_SPACING = 50     # a step between logged samples this many times their usual spacing is a gap


def _gaps(tb: dict[str, list[tuple[int, float]]]) -> list[list[int]]:
    """Where the run's steps jump far past their usual spacing (time/fps is logged every
    rollout): [[last step before, first step after], ...]. A rung left for a detour and come
    back to trains on from the detour's policy, whose step count is far on."""
    steps = [s for s, _ in tb.get(CLOCK_TAG) or tb.get("rollout/ep_rew_mean") or []]
    d = sorted(b - a for a, b in zip(steps, steps[1:]))
    if not d:
        return []
    usual = max(d[len(d) // 2], 1)
    return [[a, b] for a, b in zip(steps, steps[1:]) if b - a > GAP_SPACING * usual]


def _downsample(series: list[tuple[int, float]], n: int, gaps: list | None = None) -> list[list[float]]:
    if len(series) > n:
        idx = {round(i * (len(series) - 1) / (n - 1)) for i in range(n)}
        # keep the samples either side of each gap, so the lines run right up to it
        for a, b in gaps or []:
            for i in range(len(series) - 1):
                if series[i][0] <= a and series[i + 1][0] >= b:
                    idx |= {i, i + 1}
        series = [series[i] for i in sorted(idx)]
    return [[s, round(v, 5)] for s, v in series]


def _log_path(root: str, run: str) -> str:
    """The log a run's train and gate-eval lines are in: its own runs/<run>/ladder.log if it
    keeps one (a run outside the ladder, e.g. scripts/step_apart.py's, writing the ladder's
    line format), else the ladder's runs/ladder.log."""
    own = os.path.join(run_dirs.path(run), "ladder.log")
    return own if os.path.exists(own) else os.path.join(root, "runs", "ladder.log")


def side_run(run: str) -> dict | None:
    """A run outside the ladder: its run_info.json (train.py writes it in every run) when the
    run's name isn't a ladder rung's (<wrestler>_<stage>, or the bare stage), else None."""
    lad = _ladder_module()
    stages = [r["stage"] for r in lad.LADDER] if lad else []
    if any(run == st or run.endswith("_" + st) for st in stages):
        return None
    return _read_json(os.path.join(run_dirs.path(run), "run_info.json"))


def _ladder_evals(root: str, run: str, stage: str) -> tuple[list[dict], list[tuple[str, str, float]]]:
    """Gate evaluations runs/ladder.log recorded for `run` (the run being trained
    is the last `--run-name` seen; before any, a run is named after its stage),
    and its difficulty raises as (time, "push" | "body", new value)."""
    path = _log_path(root, run)
    if not os.path.exists(path):
        return [], []
    evals, raises, current = [], [], None
    # a run name can be reused after the old run is archived (renamed): only count
    # evaluations logged since this run directory started (its rung_start.txt)
    since = None
    mark = os.path.join(run_dirs.path(run), "rung_start.txt")
    if os.path.exists(mark):
        since = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(os.path.getmtime(mark) - 60))
    pat = re.compile(r"^(\S+ \S+)\s+(\w+): (?:after (\d+)M steps|existing policy) eval (\{.*\})")
    # "gate held at push strength 0.4 -> raised to 0.5", "... on every body at level 0.5 ->
    # body randomization widened to 0.75" (older wordings), "... at body difficulty 0.5 -> raised to 0.75"
    raise_pat = re.compile(r"^(\S+ \S+)\s+(\w+): gate held (?:on every body )?at "
                           r"(push strength|push difficulty|level|body difficulty) [\d.]+ -> \D*([\d.]+)\s*$")
    for line in open(path, encoding="utf-8", errors="replace"):
        if "--run-name" in line:
            current = line.split("--run-name", 1)[1].split()[0]
            continue
        m = pat.match(line) or raise_pat.match(line)
        if not m or m.group(2) != stage:
            continue
        # an "existing policy" eval comes before the run's first train line (`current` still
        # the rung below's run): it belongs to this stage's run, e.g. a passed rung re-gated
        # and reopened by a detour's newer policy, whose own evals start with it
        own = m.re is pat and m.group(3) is None and (run == stage or run.endswith("_" + stage))
        if (current or stage) != run and not own:
            continue
        if since is not None and m.group(1) < since:
            continue
        if m.re is raise_pat:
            raises.append((m.group(1), "push" if m.group(3).startswith("push") else "body", float(m.group(4))))
            continue
        try:
            res = json.loads(m.group(4))
        except json.JSONDecodeError:
            continue
        evals.append({"time": m.group(1), "steps_m": int(m.group(3)) if m.group(3) else None, **res})
    return evals, raises


def _pool(evals: list[dict], k: int = POOL_CHUNKS) -> None:
    """Add "pooled" to each eval with a per-type breakdown: {"chunks": how many evals went
    in, "types": {type: success}, "bodies": {body: {type: success}}}, each the mean over
    this eval and up to k - 1 before it that have that cell."""
    for i, ev in enumerate(evals):
        if not ev.get("types"):
            continue
        window = [e for e in evals[max(0, i - k + 1):i + 1] if e.get("types")]
        types: dict = {}
        for t in ev["types"]:
            xs = [float(e["types"][t]) for e in window if t in e["types"]]
            types[t] = round(sum(xs) / len(xs), 3)
        bodies: dict = {}
        for b, bv in (ev.get("bodies") or {}).items():
            cells = {}
            for t in (bv.get("types") or {}):
                xs = [float(e["bodies"][b]["types"][t]) for e in window
                      if t in ((e.get("bodies") or {}).get(b, {}).get("types") or {})]
                cells[t] = round(sum(xs) / len(xs), 3)
            bodies[b] = cells
        ev["pooled"] = {"chunks": len(window), "types": types, "bodies": bodies}


def _difficulty(evals: list[dict], raises: list, clock: list) -> dict:
    """The dials as staircases on the step axis: each eval holds the level it was
    judged (and trained) at; each raise starts the next level. Steps come from the
    TensorBoard clock (local log times -> wall time -> nearest logged step)."""
    if not clock:
        return {}
    walls = [w for w, _ in clock]

    def step_at(t: str) -> int | None:
        try:
            w = time.mktime(time.strptime(t, "%Y-%m-%d %H:%M:%S"))
        except ValueError:
            return None
        i = min(range(len(walls)), key=lambda j: abs(walls[j] - w))
        return clock[i][1] if abs(walls[i] - w) < 3600 else None   # an hour off = not this run's

    points: dict[str, list] = {"push": [], "body": []}
    for ev in evals:
        s = step_at(ev.get("time", ""))
        if s is None:
            continue
        ev["step"] = s
        for dial, keys in (("push", ("push_difficulty", "push")), ("body", ("body_difficulty", "level"))):
            v = next((ev[k] for k in keys if isinstance(ev.get(k), (int, float))), None)
            if v is not None:
                points[dial].append((s, 0, float(v)))
    for t, dial, v in raises:
        s = step_at(t)
        if s is not None:
            points[dial].append((s, 1, v))       # after an eval at the same moment
    out = {}
    for dial, pts in points.items():
        pts.sort()
        stairs = []
        for s, _, v in pts:
            if stairs and stairs[-1][0] == s:     # raised at once: the later value holds
                stairs[-1][1] = v
                if len(stairs) >= 2 and stairs[-2][1] == v:
                    stairs.pop()
            elif not stairs or stairs[-1][1] != v:
                stairs.append([s, v])
        if len(stairs) >= 2:
            out[dial] = stairs
    return out


def _shown(dial: str, v: float) -> float:
    """A dial's value as it acts: the hand-hold's runs below 0 (gone) on the ladder; recover's
    tip below 0 (the XCoM still inside the soles) is drawn at 0 (the viewer's 0..1 shading)."""
    return round(max(0.0, v) if dial in ("hand_hold", "hold", "tip") else v, 4)


def _adaptive(run_dir: str, diff: dict) -> dict:
    """Add the adaptive difficulty's own history (runs/<run>/difficulty.json, written
    by train.py: [step, difficulty] pairs) as the "difficulty" staircase, and its
    dials' values with it. Older staircases (from ladder.log) keep their steps
    before it."""
    from sumo import difficulty
    try:
        st = difficulty.load(run_dir)
    except (OSError, ValueError):
        return diff
    if not st or not st.get("history"):
        return diff
    hist = [[int(s), float(d)] for s, d in st["history"]]
    s0 = hist[0][0]
    out = dict(diff)
    out["difficulty"] = hist if len(hist) >= 2 else hist + [[hist[0][0] + 1, hist[0][1]]]
    by_type = {t: [[int(a), float(b)] for a, b in e.get("history", [])]
               for t, e in st.get("types", {}).items() if e.get("history")}
    if by_type:      # a difficulty per episode type (TypedAdapter): drawn as lines of their own
        out["by_type"] = by_type
    for name, (lo, hi) in st.get("dials", {}).items():
        stairs = [p for p in diff.get(name, []) if p[0] < s0] + \
                 [[s, _shown(name, lo + (hi - lo) * (d if name in difficulty.OVERSHOOT else min(d, 1.0)))]
                  for s, d in hist]     # past 1 only OVERSHOOT dials go on (dial_values)
        if len(stairs) >= 2:
            out[name] = stairs
    return out


def _type_success_log(path: str) -> list:
    """[[step, {type: success}], ...] from a training log's "by type (success, ...)"
    lines (train.py TeacherCallback: each type's success over its recent episodes)."""
    import re
    out = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                m = re.match(r"\[\s*(\d+)\] by type \(success[^:]*\):([^|]*)", line)
                if m:
                    out.append([int(m.group(1)), {t: float(v) for t, v in re.findall(r"(\w+) ([\d.]+) \(", m.group(2))}])
    except OSError:
        pass
    return out


def _teacher(run_dir: str, log_path: str | None = None, body: bool = False) -> dict | None:
    """The teacher's episode-type shares over the run (runs/<run>/teacher.json, written
    by train.py --teacher): {"nominal": {type: share}, "labels": {type: plain name},
    "history": [[step, {type: share}, {type: success}], ...]}, None without one. Each
    type's training success comes from the teacher's history; entries from before it
    kept one take the latest in the run's training log (`log_path`), if any. `body`:
    the body teacher's region shares instead (runs/<run>/body_teacher.json)."""
    from sumo import teacher
    from sumo.stages import type_label
    try:
        st = teacher.load(run_dir, teacher.BODY_FILE if body else teacher.STATE_FILE)
    except (OSError, ValueError):
        return None
    if not st or not st.get("nominal"):
        return None
    logged = _type_success_log(log_path) if log_path and not body else []
    hist, j, last = [], 0, {}
    for h in st.get("history", []):
        step = int(h[0])
        while j < len(logged) and logged[j][0] <= step:
            last = logged[j][1]
            j += 1
        ok = h[2] if len(h) > 2 and h[2] else last
        hist.append([step, h[1], ok])
    if len(hist) > HISTORY_POINTS:
        k = len(hist) / HISTORY_POINTS
        hist = [hist[int(i * k)] for i in range(HISTORY_POINTS - 1)] + [hist[-1]]
    labels = {t: t.replace("_", " ") for t in st["nominal"]} if body else         {t: type_label(t) for t in st["nominal"]}
    return {"nominal": st["nominal"], "labels": labels, "history": hist}


def _rehearsal(run_dir: str) -> dict | None:
    """The rehearsal teacher's stage shares over the run (runs/<run>/rehearse_teacher.json,
    teacher.SlipTeacher), the shape _teacher returns plus "remembered" ({stage: success}:
    the forgotten rungs it is bringing back, ladder.py "Rehearse backward") and "slip"
    (each stage's slip where the state was saved). None without one."""
    from sumo import teacher
    try:
        st = teacher.load(run_dir, teacher.REHEARSE_FILE)
    except (OSError, ValueError):
        return None
    if not st or len(st.get("weights", {})) < 2:
        return None
    stages = list(st["weights"])
    nominal = {s: round(1.0 / len(stages), 4) for s in stages}
    lad = _ladder_module()
    gone = {r["stage"] for r in lad.LADDER if r.get("retired")} if lad else set()
    keep = lambda m: {k: v for k, v in (m or {}).items() if k not in gone}     # (retired rungs' past shares)
    hist = [[int(h[0]), keep(h[1]), keep(h[2] if len(h) > 2 else {})] for h in st.get("history", [])]
    if len(hist) > HISTORY_POINTS:
        k = len(hist) / HISTORY_POINTS
        hist = [hist[int(i * k)] for i in range(HISTORY_POINTS - 1)] + [hist[-1]]
    rem = st.get("remembered", {}) or {}
    slip = {}
    for s in stages:
        h, f = (st.get("high", {}) or {}).get(s), (st.get("fast", {}) or {}).get(s)
        if s in rem:
            h = max(h or 0.0, rem[s])
        if h is not None and f is not None:
            slip[s] = round(max(0.0, h - f), 3)
    return {"nominal": nominal, "labels": {s: s.replace("_", " ") for s in stages}, "history": hist,
            "remembered": rem, "slip": slip}


def _natural_bodies(run_dir: str) -> dict | None:
    """A body-randomized run with no body teacher (runs/<run>/difficulty.json has a
    "body" dial, no body_teacher.json): its regions at their natural shares all run
    long, the shape _teacher returns plus "fixed": true. None otherwise."""
    try:
        with open(os.path.join(run_dir, "difficulty.json")) as f:
            if "body" not in json.load(f).get("dials", {}):
                return None
        from sumo import roster
        shares = roster.region_shares()
    except Exception:
        return None
    return {"nominal": shares, "labels": {t: t.replace("_", " ") for t in shares},
            "history": [], "fixed": True}


def _rung(stage: str) -> dict:
    try:
        import sys
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
        from ladder import BY_STAGE
        return BY_STAGE.get(stage, {})
    except Exception:
        return {}


def _ladder_module():
    try:
        import sys
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
        import ladder
        return ladder
    except Exception:
        return None


def _ladder(root: str) -> tuple[list[str], str | None, str | None]:
    """The ladder's rungs (stage names, in order), the one it is climbing now (the
    stage of the last "--run-name" in runs/ladder.log; None if unknown) and that run."""
    lad = _ladder_module()
    if lad is None:
        return [], None, None
    rungs = [r["stage"] for r in lad.LADDER if not r.get("retired")]   # (retired rungs: out of the climb)
    at = run = None
    from .ladder_log import last_train
    line = last_train(path=os.path.join(root, "runs", "ladder.log"))
    if line is not None and line.run:
        run = line.run
        at = next((s for s in sorted(rungs, key=len, reverse=True) if run == s or run.endswith("_" + s)), None)
    return rungs, at, run if at else None


def _read_json(path: str):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _ladder_status(rungs: list[str], at: str | None, run: str | None, prefix: str | None = None) -> dict:
    """Each rung's state in the climb (see the module docstring's ladder_status). Rungs
    above the one being climbed that its policy has worked on (worked_on.json) are a
    detour's forward stages: passed ones get re-gated, unpassed ones adopt its policy.
    `prefix`: the ladder runs' "<wrestler>_" (default: from `run`'s name; a run outside
    the ladder passes its wrestler's)."""
    if at is None or run is None or at not in rungs:
        return {}
    if prefix is None:
        prefix = run[: len(run) - len(at)]       # "median_" (or "" without a wrestler)
    rec = _read_json(os.path.join(run_dirs.path(run), "worked_on.json")) or {}
    worked = rec.get("worked_on", {})
    here = rungs.index(at)
    out = {}
    for i, st in enumerate(rungs):
        d = run_dirs.path(prefix + st)
        passed = os.path.exists(os.path.join(d, "PASSED"))
        e: dict = {}
        if i < here:
            e["state"] = "passed" if passed else "ahead"
        elif i == here:
            e["state"] = "now"
        elif st in worked:
            w = worked[st]
            e["state"] = "regate" if passed or w.get("passed") else "worked"
            if w.get("difficulty") is not None:
                e["difficulty"] = w["difficulty"]
            rg = _read_json(os.path.join(d, "regate.json"))
            if rg and rg.get("src") == run:          # re-gated with this climb's policy
                e["regate"] = {k: rg.get(k) for k in ("ok", "gate_score", "own_gate_score")}
        else:
            e["state"] = "passed" if passed else "ahead"
        lost = _read_json(os.path.join(d, "forgotten.json"))
        if lost and i < here:                     # rehearsed by every rung above it
            e["forgotten"] = {k: lost.get(k) for k in ("by", "success", "own_success", "gate_score",
                                                       "own_gate_score", "bodies", "t", "relearned")}
        out[st] = e
    return out


def _forward(run_dir: str, evals: list[dict]) -> dict | None:
    """runs/<run>/forward.json for the viewer (module docstring "forward"), and each
    eval's "forward_ok": the forward check ladder.py ran right after it."""
    state = _read_json(os.path.join(run_dir, "forward.json"))
    lad = _ladder_module()
    if not state or lad is None:
        return None
    stages = {}
    for s, res in state.get("baseline", {}).items():
        rung = lad.BY_STAGE.get(s)
        if rung is None or rung.get("retired"):
            continue
        try:
            score = round(float(lad.gate_score(rung, res)), 3)
        except Exception:
            score = None
        stages[s] = {"baseline": score, "baseline_success": res.get("success")}
    hist = [{"t": h.get("t"), "stages": {k: v for k, v in h.get("stages", {}).items()
                                          if not lad.BY_STAGE.get(k, {}).get("retired")}}
            for h in state.get("history", [])]
    for i, ev in enumerate(evals):         # the check logged after this eval, before the next
        t0, t1 = ev.get("time", ""), evals[i + 1].get("time", "~") if i + 1 < len(evals) else "~"
        h = next((h for h in hist if h["t"] and t0 <= h["t"] < t1), None)
        if h is not None:
            ev["forward_ok"] = not any(v.get("forgotten") for v in h["stages"].values())
    return {"forgot": getattr(lad, "FORGOT", 0.1), "stages": stages, "history": hist}


def _max_ep_len(stages: list[str]) -> int | None:
    try:
        from sumo.config import SimConfig
        from sumo.stages import STAGES
        cfg = SimConfig()
        dt = cfg.timestep * cfg.frame_skip
        return int(round(max(STAGES[s].max_time for s in stages if s in STAGES) / dt))
    except Exception:
        return None


def summarize(model_path: str, stage: str | None = None) -> dict:
    model_path = os.path.abspath(model_path)
    run_dir = os.path.dirname(model_path)
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    run = os.path.basename(run_dir)
    steps = _num_timesteps(model_path)
    info: dict = {"run": run, "file": os.path.basename(model_path), "steps": steps,
                  "saved": os.path.getmtime(model_path) if os.path.exists(model_path) else None}
    clock: list = []
    tb = _tb_scalars(run_dir, clock)
    if tb:
        last = {}
        for tag, series in tb.items():
            upto = [v for s, v in series if steps is None or s <= steps] or [series[0][1]]
            last[tag] = round(upto[-1], 5)
        info["scalars"] = last
        gaps = _gaps(tb)
        info["history"] = {tag: _downsample(tb[tag], HISTORY_POINTS, gaps) for tag in HISTORY_TAGS if tag in tb}
        if gaps:
            info["gaps"] = gaps
    if stage:
        info["stage"] = stage
        rung = _rung(stage)
        info["gate"] = rung.get("gate")
        if "metric" in rung:       # [info key, threshold]; a negative threshold = "at most"
            info["gate_metric"] = list(rung["metric"])
        if rung.get("also"):
            info["gate_also"] = [list(m) for m in rung["also"]]
        ml = _max_ep_len([stage] + list(rung.get("rehearse", [])))
        if ml:
            info["max_ep_len"] = ml
        evals, raises = _ladder_evals(root, run, stage)
        _pool(evals)
        diff = _difficulty(evals, raises, clock)
        diff = _adaptive(run_dir, diff)
        info["evals"] = evals
        fwd = _forward(run_dir, evals)
        if fwd:
            info["forward"] = fwd
        if diff:
            info["difficulty"] = diff
    tm = _teacher(run_dir, os.path.join(root, "runs", run + ".log"))
    if tm:
        info["teacher"] = tm
    rm = _rehearsal(run_dir)
    if rm:
        info["rehearse_teacher"] = rm
    bm = _teacher(run_dir, body=True) or _natural_bodies(run_dir)
    if bm:
        info["body_teacher"] = bm
    if bm or any(e.get("bodies") for e in info.get("evals", [])):
        try:
            from sumo import glyph
            info["bodies"] = glyph.eval_body_glyphs()
        except Exception:
            pass
    rungs, at, climbing = _ladder(root)
    side = side_run(run) if stage else None
    if rungs and side is not None and stage in rungs:
        # a run outside the ladder: the card marks where it sits (the stage it trains) and
        # the rungs above it its policy has worked on (its worked_on.json), as a detour's
        info["ladder"] = rungs
        info["ladder_at"] = stage
        info["side_run"] = {"run": run, "note": side.get("note", "")}
        w = side.get("wrestler")
        status = _ladder_status(rungs, stage, run, prefix=f"{w}_" if w else "")
        if status:
            info["ladder_status"] = status
    elif rungs:
        info["ladder"] = rungs
        if at:
            info["ladder_at"] = at
            status = _ladder_status(rungs, at, climbing)
            if status:
                info["ladder_status"] = status
    return info


_TRAIN_LINE = re.compile(r"^(\S+ \S+)\s+train (\w+):.*--run-name (\S+).*--steps (\d+)")
_EVAL_LINE = re.compile(r"^(\S+ \S+)\s+(\w+): after ")
# lines that mark where a rung's step budget starts counting (ladder.py's `used`)
_CLIMB_LINE = re.compile(r"^\S+ \S+\s+(\w+): (already passed, skipping|PASSED|existing policy eval"
                         r"|gate not reached|starts from)")
RATE_CHECKPOINTS = 5        # the training rate: the slope over the last few checkpoints


def _epoch(t: str) -> float:
    return time.mktime(time.strptime(t, "%Y-%m-%d %H:%M:%S"))


def side_bars(run: str) -> list[dict]:
    """Extra progress bars the live viewer draws under the chunk / budget ones, for one-off
    schedules a run takes part in, each {"key", "frac" 0..1, "color" (a Style name or hex),
    "tip", optional "ticks" (fractions), optional "label" (a line of text under the run's name, as
    the chunk's)}. A source returns None unless the run is in it; add one by adding it here.
    Now: the running A/B's (ab_bar) and the trials on the run (trial_bars). A bar may also carry "chips" ([{text,
    color}] beside its label), "label_color", and "frac" None for a line with no bar."""
    bars = []
    try:
        bars.append(ab_bar(run))
    except Exception:       # (a nicety: never stop live.py for it)
        pass
    try:
        bars.extend(trial_bars(run))
    except Exception:
        pass
    return [b for b in bars if b]


# ---------------------------------------------------------------- trials (docs/trials.md)

TRIAL_JUDGE_S = 45 * 60     # a trial's judging (evals, probes, the rule) when no earlier trial says how long it takes
VERDICT_KEEP_S = 24 * 3600  # how long a HELPED / HARMED verdict stays on the card while its switch is in the code
TOUCH_COLORS = ["sky", "mint", "coral", "butter", "#e8a87c", "#8fb8a8", "#b0a4d8", "#d4a5a5"]
VERDICT_COLORS = {"HELPED": "#2f9e6f", "HARMED": "coral", "NOT HELPED": "ink"}


def _queue_dir() -> str:
    return os.path.join(run_dirs.RUNS, "ab_queue")


def _queue_items() -> list[tuple[dict, dict]]:
    """(status, spec) of every queue item, in queue order."""
    out = []
    for d in glob.glob(os.path.join(_queue_dir(), "*", "status.json")):
        st, spec = _read_json(d), _read_json(os.path.join(os.path.dirname(d), "spec.json"))
        if isinstance(st, dict) and isinstance(spec, dict):
            out.append((st, spec))
    return sorted(out, key=lambda x: x[0].get("order", 0))


def _touches(spec: dict) -> list[str] | None:
    t = spec.get("touches")
    return list(t) if spec.get("phase") == "live" and t else None


def _touch_chips(spec: dict) -> list[dict]:
    """A chip per area a trial touches, each area always the same colour (so the same colour on two bars is an
    overlap); "everything" for a trial without the list."""
    import zlib
    t = _touches(spec)
    if t is None:
        return [{"text": "everything", "color": "ink"}]
    return [{"text": a, "color": TOUCH_COLORS[zlib.crc32(a.encode()) % len(TOUCH_COLORS)]} for a in t]


def _clash(a: dict, b: dict) -> bool:
    ta, tb = _touches(a), _touches(b)
    return ta is None or tb is None or bool(set(ta) & set(tb))


def _runner() -> dict | None:
    """The queue's runner (runner.json) if its process is alive."""
    r = _read_json(os.path.join(_queue_dir(), "runner.json"))
    from sumo import ladder_pid
    try:
        return r if isinstance(r, dict) and ladder_pid.start_token(int(r["pid"])) is not None else None
    except (KeyError, TypeError, ValueError):
        return None


_SWITCH_CACHE: list = [None, set()]


def _open_switches() -> set:
    """The switches still in the code: the names in scripts/ab_queue.py's SWITCHES (a bake or a deletion takes the
    entry out; cached by the file's mtime)."""
    p = os.path.join(os.path.dirname(run_dirs.RUNS), "scripts", "ab_queue.py")
    try:
        m = os.path.getmtime(p)
        if _SWITCH_CACHE[0] != m:
            txt = open(p, encoding="utf-8").read()
            block = re.search(r"^SWITCHES = \[(.*?)^\]", txt, re.S | re.M)
            _SWITCH_CACHE[:] = [m, set(re.findall(r'"(SUMO_\w+)"', block.group(1))) if block else set()]
    except OSError:
        pass
    return _SWITCH_CACHE[1]


def _own_switches(pr: dict) -> dict:
    b, a = pr.get("switches_before", {}), pr.get("switches_after", {})
    return {k: a.get(k, "") for k in set(b) | set(a) if b.get(k, "") != a.get(k, "")}


def _judge_s() -> float:
    """How long judging took on the last trials: "judged" minus their window's last chunk's gate eval is not kept,
    so the stamp `judging` (ab_queue run_probation) to `judged`; the default until one has both."""
    rows = sorted((st["judged"], _epoch(st["judged"]) - _epoch(st["judging"]))
                  for st, _ in _queue_items() if st.get("judging") and st.get("judged"))
    last = [r[1] for r in rows[-5:] if r[1] > 0]
    return sorted(last)[len(last) // 2] if last else TRIAL_JUDGE_S


def trial_bars(run: str) -> list[dict]:
    """The trials on `run` (the queue's live items, docs/trials.md), for the training card: a butter bar per open
    trial (its window's chunks, the one underway counted by its steps, then judging; a tick where the window
    ends), its touches as chips; one muted line for queued trials and whom each waits for; and the verdicts of
    the last day whose switch is still in the code (bake or delete it), a NOT HELPED one's for as long as its
    switch is set aside (its session bakes, deletes or extends it) and no trial extends it."""
    from sumo.ladder_log import train_lines
    items = _queue_items()
    out, now = [], time.time()
    clock = lambda e: time.strftime("%H:%M", time.localtime(e))
    runner = _runner()
    trains = None
    open_ = [(st, sp) for st, sp in items if st.get("state") == "probation" and st.get("run") == run]
    for st, spec in open_:
        if trains is None:
            trains = train_lines()
        pr, name = st["probation"], st["name"]
        chunks = int(pr.get("chunks", 1))
        n = sum(1 for t in trains if t.stage == st.get("stage") and t.t >= pr["since"])
        ch = chunk_eta(run, st.get("stage", ""))
        underway = ch is not None and n >= 1
        done = n - (1 if underway else 0) + (ch["done"] / max(ch["steps"], 1) if underway else 0.0)
        per = (ch["steps"] / ch["rate"]) if ch and ch.get("rate") else None
        t_judge = _judge_s()
        judging = st.get("judging") or (n >= chunks and not underway)
        if judging:
            t0 = _epoch(st["judging"]) if st.get("judging") else now
            frac = chunks / (chunks + t_judge / (per or 3 * 3600)) + 0.0
            frac += (1 - frac) * min(now - t0, 0.97 * t_judge) / t_judge
            where, t_end = "judging", t0 + t_judge
        else:
            left = chunks - done
            t_end = None
            if per:
                end_now = ch.get("gate_end") or ch.get("train_end") if underway else now
                t_end = (end_now or now) + max(0.0, chunks - n) * per + t_judge
            span = chunks + t_judge / (per or 3 * 3600)
            frac = done / span
            where = f"{min(n, chunks) if underway else min(n + 1, chunks)}/{chunks}" + (
                "" if underway else " (ladder idle)")
        tick = chunks / (chunks + t_judge / (per or 3 * 3600))
        warn = "" if runner else " · NO RUNNER"
        label = f"trial {name} · {where}" + (f" · ~{clock(t_end)}" if t_end else "") + warn
        own = _own_switches(pr)
        tip = (f"Trial {name} (runs/ab_queue/{name}): {spec.get('question', '')}\n"
               f"Switches on: {', '.join(f'{k}={v}' for k, v in own.items()) or 'none'}, since {pr['since'][5:16]}.\n"
               f"Window: {chunks} chunks of the ladder, then the rule ({spec.get('probation', {}).get('decide')}) "
               f"judges the policy now against its rollback point (~{round(t_judge / 60)} min; the tick).\n"
               f"Touches: {', '.join(_touches(spec) or ['everything (runs alone)'])}; trials touching none of "
               "these can run beside it.\n"
               "HARMED rolls the run and the switch back; not harmed, the switch stays on and its session bakes, "
               "deletes or extends it (docs/trials.md)."
               + (f"\nIts window restarted when another trial was rolled back." if pr.get("restarted") else "")
               + ("" if runner else "\nThe queue's runner isn't running: `ab_queue.py run` (or `add`) starts it."))
        out.append({"key": f"trial_{name}", "frac": max(0.0, min(1.0, frac)), "color": "butter",
                    "ticks": [round(tick, 4)], "tip": tip, "label": label, "chips": _touch_chips(spec)})
    # queued trials, and whom each waits for
    queued = [(st, sp) for st, sp in items if st.get("state") == "queued"]
    if queued and (open_ or any(sp.get("stage") == _stage_of(run) for _, sp in queued)):
        side = bool(runner and runner.get("side_by_side"))
        parts, tips = [], []
        everyone = [(st, sp) for st, sp in items if st.get("state") in ("probation", "running")]
        for k, (st, sp) in enumerate(queued):
            if sp.get("phase") != "live":
                why = "two-arm, runs alone"
            else:
                ahead = [o for o in everyone + queued[:k] if _clash(sp, o[1]) or not side]
                why = ("waits for " + ", ".join(o[0]["name"] for o in ahead)) if ahead else "starts after this chunk"
            parts.append(f"{st['name']} ({', '.join(_touches(sp) or ['everything'])}) · {why}")
            tips.append(f"{st['name']}: {sp.get('question', '')}")
        tip = ("Queued trials, in order. One waits for every open or earlier queued trial it shares an area with "
               "(its touches); the rest start beside them, one per chunk end.\n" + "\n".join(tips)
               + ("" if side else "\nThe runner now running predates side-by-side trials, so these go one at a time "
                  "until it next starts."))
        trial = next((b for b in reversed(out) if b["key"].startswith("trial_")), None)
        if trial:       # (the card is full at 720p: a count on the trial's line, the list in its tooltip)
            trial["label"] += f" · {len(queued)} queued"
            trial["tip"] += "\n\n" + tip.replace("\n", "\n", 1) + "\n" + "\n".join(parts)
        else:
            out.append({"key": "trials_queued", "frac": None, "label": "queued: " + "  ·  ".join(parts), "tip": tip})
    # verdicts still waiting on a bake or a deletion
    live_sw = _open_switches()
    for st, spec in items:
        v = st.get("probation_verdict") or {}
        if st.get("state") not in ("kept", "rolled_back") or not st.get("judged") or st.get("run") != run:
            continue
        verdict = v.get("verdict") or ("NOT HELPED" if st["state"] == "kept" else "HARMED")
        verdict = next((k for k in VERDICT_COLORS if verdict.startswith(k)), "NOT HELPED")
        if verdict != "NOT HELPED" and now - _epoch(st["judged"]) > VERDICT_KEEP_S:
            continue
        own = _own_switches(st.get("probation", {}))
        if not own or not (set(own) & live_sw):
            continue
        if any(s2.get("state") in ("queued", "running", "probation") and sp2.get("extends") == st["name"]
               for s2, sp2 in items):
            continue    # extended: the open trial's line says it
        todo = {"HELPED": "bake it", "NOT HELPED": "set aside: bake, delete or extend",
                "HARMED": "delete the switch's code"}[verdict]
        out.append({"key": f"verdict_{st['name']}", "frac": None, "label_color": VERDICT_COLORS[verdict],
                    "label": f"{st['name']}: {verdict} · {todo}",
                    "chips": _touch_chips(spec),
                    "tip": f"Trial {st['name']} judged {st['judged'][5:16]}: {v.get('why', '')}\n"
                           f"Its switch ({', '.join(own)}) is still in the code: {todo} (docs/trials.md \"Verdicts\"). "
                           + ("Not harmed: it stays on while its session decides." if verdict == "NOT HELPED"
                              else "No new trial's switch work should start until it is.")})
    return out


def trials_on(run: str, stage: str, ep_type: str | None) -> list[dict]:
    """The open trials on `run` that touch this episode (its type, the type's family such as pull for
    pull_still, or its stage), for the gate block's tag: [{name, touches, switches}]; a trial without touches
    touches every episode."""
    out = []
    keys = {k for k in (ep_type, stage) if k}
    for st, spec in _queue_items():
        if st.get("state") != "probation" or st.get("run") != run or st.get("stage") != stage:
            continue
        t = _touches(spec)
        if t is None or any(a in keys or (ep_type or "").startswith(a + "_") for a in t):
            out.append({"name": st["name"], "touches": t or ["everything"],
                        "switches": _own_switches(st.get("probation", {}))})
    return out


def _stage_of(run: str) -> str | None:
    t = None
    try:
        from sumo.ladder_log import last_train
        t = last_train(run=run)
    except Exception:
        pass
    return t.stage if t else None


AB_EVAL_DEFAULT = 15 * 60   # an A/B's evals, probes and decision, when no earlier A/B says how long they take


def _ab_eval_s(phase: str, stage: str | None) -> float:
    """How long an A/B's evals, probes and decision took ("trained" to "decided" in status.json), the median of the
    last 5 decided A/Bs of this phase (on this stage if any)."""
    rows = []
    for f in glob.glob(os.path.join(run_dirs.RUNS, "ab_queue", "*", "status.json")):
        try:
            with open(f) as fh:
                st = json.load(fh)
            if st.get("phase") == phase and st.get("trained") and st.get("decided"):
                rows.append((st["decided"], st.get("stage") == stage, _epoch(st["decided"]) - _epoch(st["trained"])))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    same = [r for r in rows if r[1]] or rows
    last = [r[2] for r in sorted(same)[-5:] if r[2] > 0]
    return sorted(last)[len(last) // 2] if last else AB_EVAL_DEFAULT


def _spec_name(path: str) -> str:
    try:
        with open(path) as f:
            return json.load(f)["name"]
    except (OSError, ValueError, KeyError, TypeError):
        return "phase 2"


def ab_bar(run: str) -> dict | None:
    """The running A/B's progress (scripts/ab_queue.py run_ab) when `run` is one of its arms or the ladder run it
    paused: one lilac bar over the whole A/B, its arms' training (all the arms' steps together, each arm's
    checkpoints since its ab_args.txt was written as chunk_eta reads a chunk's, timed by the rate of the arms still
    training: one at a time since ab_queue.ARM_SERIAL, or all at once) then the evals, probes and decision (timed by the last
    A/Bs of its phase, _ab_eval_s), a tick where training ends; "label" says where it is and when the verdict is
    due. None otherwise."""
    from sumo import ladder_pid
    arms = ladder_pid.ab_arms()
    if not arms:
        return None
    info = arms.get(run) or next((a for a in arms.values() if a.get("run") == run), None)
    if info is None:
        return None
    name = info["ab"]
    d = os.path.join(run_dirs.RUNS, "ab_queue", name)
    with open(os.path.join(d, "spec.json")) as f:
        spec = json.load(f)
    with open(os.path.join(d, "status.json")) as f:
        st = json.load(f)
    steps = int(spec.get("steps", 5_000_000))
    now = time.time()
    t_eval = _ab_eval_s(spec.get("phase", ""), spec.get("stage"))
    done, rate, t0 = [], [], None
    for r, a in arms.items():
        if a["ab"] != name:
            continue
        rd = run_dirs.path(r)
        try:
            start = os.path.getmtime(os.path.join(rd, "ab_args.txt"))
            cps = sorted((e.stat().st_mtime, int(m.group(1))) for e in os.scandir(os.path.join(rd, "checkpoints"))
                         if (m := re.fullmatch(r"step_(\d+)\.zip", e.name)) and e.stat().st_mtime >= start)
        except OSError:
            start, cps = now, []
        t0 = start if t0 is None else min(t0, start)
        done.append(min(steps, cps[-1][1] - cps[0][1]) if cps else 0)
        recent = cps[-RATE_CHECKPOINTS:]
        if done[-1] < steps and len(recent) >= 2 and recent[-1][0] > recent[0][0]:     # (a finished arm adds none)
            rate.append((recent[-1][1] - recent[0][1]) / (recent[-1][0] - recent[0][0]))
    if not done:
        return None
    clock = lambda e: time.strftime("%H:%M", time.localtime(e))
    total, got = steps * len(done), sum(done)
    trained = st.get("trained")
    if trained:              # training over: the evals, probes and decision
        t_train = _epoch(trained) - (t0 or _epoch(trained))
        t_end = _epoch(trained) + t_eval
        frac = (t_train + min(now - _epoch(trained), 0.97 * t_eval)) / max(t_train + t_eval, 1.0)
        where = "evaluating"
    else:
        r = sum(rate) if rate else None
        left = (total - got) / r if r else None
        t_train = (now - (t0 or now)) + (left or 0.0)
        t_end = now + left + t_eval if left is not None else None
        frac = (got / total) * t_train / max(t_train + t_eval, 1.0)
        where = f"arms {100 * got // total}%"
    tick = t_train / max(t_train + t_eval, 1.0)
    label = f"A/B {name}  ·  {where}" + (f"  ·  verdict ~{clock(t_end)}" if t_end else "  ·  timing it")
    arm_txt = ", ".join(f"{a['arm']}{' (control)' if a['control'] else ''}" for a in arms.values() if a["ab"] == name)
    tip = (f"A/B {name} ({spec.get('phase')}, runs/ab_queue/{name}), arms {arm_txt}, {steps / 1e6:g}M steps each"
           + (f" from {clock(t0)}" if t0 else "") + ".\n"
           + ("Training done; evals, probes and the decision running" if trained else
              f"Training: the arms {', '.join(f'{x / 1e6:.2f}M' for x in done)} of {steps / 1e6:g}M each"
              + (f" at {int(sum(rate))} steps/s, done ~{clock(now + (total - got) / sum(rate))}" if rate else ""))
           + f".\nThen evals, probes and the decision: ~{round(t_eval / 60)} min (the last A/Bs of its phase; the tick)."
           + (f"\nOn a pass, its phase 2 ({_spec_name(os.path.join(d, spec['next']))}) runs next, before the ladder."
              if spec.get("next") and spec.get("phase") == "behaviour" else "")
           + ("" if run in arms else f"\nThe ladder ({run}) is paused for it.")
           + "\nAn estimate: the rate changes with whatever else the machine is running.")
    return {"key": "ab", "frac": max(0.0, min(1.0, frac)), "color": "lilac", "ticks": [round(tick, 4)],
            "tip": tip, "label": label}


def chunk_eta(run: str, stage: str, root: str | None = None) -> dict | None:
    """When the chunk the ladder is training now for `run` should end, for the live
    viewer. Cheap enough to call every episode: no TensorBoard, just runs/ladder.log
    (the chunk's "train" line: its start and length) and the run's checkpoints
    (train.py saves step_N.zip every --save-every steps, the first right as a chunk
    starts, so their steps and file times give where it began and how fast it goes).

      started     the chunk's start (epoch seconds, ladder.log's clock)
      steps       its length; done: steps trained so far (to the last checkpoint)
      train_end   when training should reach the end (from the recent rate)
      gate_end    when the gate eval after it should be logged: train_end plus the
                  previous chunk's gap between its last checkpoint and its eval line
                  (absent before a rung's second chunk)
      rate        steps per second over the last few checkpoints
      budget      the rung's max_steps: when the ladder calls it (stops for a human
                  look) if the gate isn't passed first (absent if ladder.py's unknown)
      used        steps this ladder climb has trained on the rung so far: its earlier
                  chunks plus `done` (the budget counts from the climb's start)

    None when no chunk of `run` is underway: its last chunk's eval is logged, there
    are no checkpoints since it began yet, or none for 20 minutes (a stopped ladder)."""
    root = root or os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    try:
        lines = open(_log_path(root, run), encoding="utf-8", errors="replace").read().splitlines()
    except OSError:
        return None
    chunks = []          # [start, steps, eval time or None] for each of this run's chunks
    climb = 0            # how many of them this ladder climb has trained (it resets the budget)
    for line in lines:
        m = _TRAIN_LINE.match(line)
        if m:
            if m.group(2) == stage and m.group(3) == run:
                chunks.append([_epoch(m.group(1)), int(m.group(4)), None])
                climb += 1
            continue
        m = _CLIMB_LINE.match(line)
        if m:
            climb = 0    # a climb starting, a rung below passing, or this one's own start / stop
        m = _EVAL_LINE.match(line)
        if m and m.group(2) == stage and chunks and chunks[-1][2] is None:
            chunks[-1][2] = _epoch(m.group(1))
    if not chunks or chunks[-1][2] is not None:
        return None
    start, steps, _ = chunks[-1]
    cps = []             # (file time, step)
    try:
        for e in os.scandir(os.path.join(run_dirs.path(run), "checkpoints")):
            m = re.fullmatch(r"step_(\d+)\.zip", e.name)
            if m:
                cps.append((e.stat().st_mtime, int(m.group(1))))
    except OSError:
        return None
    cps.sort()
    now = [c for c in cps if c[0] >= start]
    if not now or time.time() - now[-1][0] > 20 * 60:
        return None
    n0 = now[0][1]
    t_last, n_last = now[-1]
    out = {"started": start, "steps": steps, "done": min(steps, n_last - n0)}
    budget = _rung(stage).get("max_steps")
    if budget:
        out["budget"] = int(budget)
        out["used"] = sum(c[1] for c in chunks[len(chunks) - max(climb, 1):-1]) + out["done"]
    recent = now[-RATE_CHECKPOINTS:]
    if len(recent) < 2 or recent[-1][0] <= recent[0][0]:
        return out
    rate = (recent[-1][1] - recent[0][1]) / (recent[-1][0] - recent[0][0])
    out["rate"] = round(rate, 1)
    out["train_end"] = t_last + max(0, n0 + steps - n_last) / rate
    if len(chunks) >= 2 and chunks[-2][2] is not None:
        p_start, _, p_eval = chunks[-2]
        before = [c[0] for c in cps if p_start <= c[0] <= p_eval]
        if before:
            out["gate_end"] = out["train_end"] + (p_eval - before[-1])
    return out
