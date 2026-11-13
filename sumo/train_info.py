"""A summary of how a policy was trained, for the Godot viewer's training card.

`summarize("runs/median_shikiri_rise/best.zip")` gathers:
  run, file, steps     the run directory's name, which zip, and the timesteps
                       the policy had trained for when it was saved
  scalars              the last value (at or before `steps`) of each SB3
                       TensorBoard scalar: losses, entropy, KL, explained
                       variance, action std, mean episode return / length ...
  history              a few of those scalars over the whole run, downsampled,
                       for sparklines ({tag: [[step, value], ...]})
  gate, evals          the ladder's success threshold for the stage, and every
                       gate evaluation runs/ladder.log recorded for this run
  gate_metric          the rung's extra condition, [info key, threshold] (a
                       negative threshold means "at most"), if it has one
  gate_also            more such conditions ([[key, threshold], ...]), if any
  max_ep_len           the longest a training episode can run, in steps (the
                       stage's and its rehearsals' time limits), to scale
                       rollout/ep_len_mean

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


def _num_timesteps(zip_path: str) -> int | None:
    try:
        with zipfile.ZipFile(zip_path) as z:
            return int(json.loads(z.read("data").decode())["num_timesteps"])
    except Exception:
        return None


def _tb_scalars(run_dir: str) -> dict[str, list[tuple[int, float]]]:
    """Every scalar in run_dir/tb/*, merged across resumed runs, sorted by step."""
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
    return {tag: sorted(s.items()) for tag, s in out.items()}


def _downsample(series: list[tuple[int, float]], n: int) -> list[list[float]]:
    if len(series) > n:
        idx = [round(i * (len(series) - 1) / (n - 1)) for i in range(n)]
        series = [series[i] for i in idx]
    return [[s, round(v, 5)] for s, v in series]


def _ladder_evals(root: str, run: str, stage: str) -> list[dict]:
    """Gate evaluations runs/ladder.log recorded for `run` (the run being trained
    is the last `--run-name` seen; before any, a run is named after its stage)."""
    path = os.path.join(root, "runs", "ladder.log")
    if not os.path.exists(path):
        return []
    evals, current = [], None
    # a run name can be reused after the old run is archived (renamed): only count
    # evaluations logged since this run directory started (its rung_start.txt)
    since = None
    mark = os.path.join(run_dirs.path(run), "rung_start.txt")
    if os.path.exists(mark):
        since = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(os.path.getmtime(mark) - 60))
    pat = re.compile(r"^(\S+ \S+)\s+(\w+): (?:after (\d+)M steps|existing policy) eval (\{.*\})")
    for line in open(path, encoding="utf-8", errors="replace"):
        if "--run-name" in line:
            current = line.split("--run-name", 1)[1].split()[0]
            continue
        m = pat.match(line)
        if not m or m.group(2) != stage or (current or stage) != run:
            continue
        if since is not None and m.group(1) < since:
            continue
        try:
            res = json.loads(m.group(4))
        except json.JSONDecodeError:
            continue
        evals.append({"time": m.group(1), "steps_m": int(m.group(3)) if m.group(3) else None, **res})
    return evals


def _rung(stage: str) -> dict:
    try:
        import sys
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
        from ladder import BY_STAGE
        return BY_STAGE.get(stage, {})
    except Exception:
        return {}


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
    tb = _tb_scalars(run_dir)
    if tb:
        last = {}
        for tag, series in tb.items():
            upto = [v for s, v in series if steps is None or s <= steps] or [series[0][1]]
            last[tag] = round(upto[-1], 5)
        info["scalars"] = last
        info["history"] = {tag: _downsample(tb[tag], HISTORY_POINTS) for tag in HISTORY_TAGS if tag in tb}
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
        info["evals"] = _ladder_evals(root, run, stage)
    return info
