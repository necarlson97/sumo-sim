"""Milestone policies: the ladder's history, one frozen policy per tick, for the
training montage (docs/training_montage.md).

  runs/milestones/<wrestler>/<kind>_<stage>/policy.zip (+ policy_vecnormalize.pkl, milestone.json)

Kinds, per rung:
  before  the policy as it was before it ever saw this rung: what the rung's first
          attempt started from (a detour's restarts and re-runs don't count)
  mid     halfway through the passing attempt (the checkpoint nearest the step
          midway between its first checkpoint and the passed policy)
  passed  what the gate passed (ladder.judged_model at the first pass)
and one `born` tick that is not a file: a freshly made network (the montage driver
builds it on request).

Events (EVENTS): a policy marking something that happened on a rung outside its
before / mid / passed, saved by hand (`save(..., kind=<event>, at=..., label=...)`):
  runs/milestones/<wrestler>/<event>/   milestone.json "stage" the rung it happened on,
  "at" where in the rung's box the montage puts it (0 left .. 1 right), "label" its name.

Written once, never overwritten: a milestone is what happened the first time. Moving
one by hand is the only way to have it written again. ladder.py calls `before` when a
rung starts fresh and `passed` (which also picks `mid`) when it passes;
scripts/milestones.py fills in rungs passed before this existed and lists them.

The file is a byte copy of its source; `FrozenPolicy` loads it under today's
observation layout like any other old policy (sumo/opponent.py).
"""
from __future__ import annotations

import glob
import json
import os
import re
import shutil
import subprocess
import time
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
MILESTONES = os.path.join(ROOT, "runs", "milestones")
KINDS = ("before", "mid", "passed")
EVENTS = ("humanized", "new_body")      # one-off ticks, folder named by the event alone


def folder(wrestler: str | None, kind: str, stage: str) -> str:
    return os.path.join(MILESTONES, wrestler or "default", kind if kind in EVENTS else f"{kind}_{stage}")


def policy(wrestler: str | None, kind: str, stage: str) -> str | None:
    p = os.path.join(folder(wrestler, kind, stage), "policy.zip")
    return p if os.path.exists(p) else None


def info(wrestler: str | None, kind: str, stage: str) -> dict | None:
    p = os.path.join(folder(wrestler, kind, stage), "milestone.json")
    if not os.path.exists(p):
        return None
    with open(p) as f:
        return json.load(f)


def steps_of(zip_path: str) -> int | None:
    """The policy's training step count (SB3's num_timesteps in the zip's data)."""
    try:
        with zipfile.ZipFile(zip_path) as z:
            return int(json.loads(z.read("data"))["num_timesteps"])
    except Exception:
        return None


def stats_of(zip_path: str) -> str:
    return zip_path[:-4] + "_vecnormalize.pkl"


def _commit() -> str | None:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True,
                             text=True, timeout=10)
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT,
                               capture_output=True, text=True, timeout=30).stdout.strip()
        return out.stdout.strip() + ("+dirty" if dirty else "") if out.returncode == 0 else None
    except Exception:
        return None


def save(wrestler: str | None, kind: str, stage: str, src: str, **meta) -> str | None:
    """Copy `src` (a policy zip, with its _vecnormalize.pkl if there) in as this
    milestone, unless one is there already. Returns the new folder, or None when it
    was kept. `meta` goes into milestone.json (source, how it was found, ...)."""
    assert kind in KINDS + EVENTS, kind
    d = folder(wrestler, kind, stage)
    if os.path.exists(os.path.join(d, "policy.zip")):
        return None
    if not os.path.exists(src):
        raise FileNotFoundError(src)
    tmp = d + ".tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    shutil.copy2(src, os.path.join(tmp, "policy.zip"))
    has_stats = os.path.exists(stats_of(src))
    if has_stats:
        shutil.copy2(stats_of(src), os.path.join(tmp, "policy_vecnormalize.pkl"))
    rec = {"kind": kind, "stage": stage, "wrestler": wrestler, "steps": steps_of(src),
           "source": os.path.relpath(src, ROOT).replace("\\", "/"),
           "source_mtime": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(os.path.getmtime(src))),
           "saved": time.strftime("%Y-%m-%d %H:%M:%S"), "commit_now": _commit(),
           "vecnormalize": has_stats, **meta}
    with open(os.path.join(tmp, "milestone.json"), "w") as f:
        json.dump(rec, f, indent=1)
    os.makedirs(os.path.dirname(d), exist_ok=True)
    os.replace(tmp, d)
    return d


_STEP = re.compile(r"step_(\d+)\.zip$")


def checkpoints(run_dir: str) -> list[tuple[int, str]]:
    """(step, path) of a run directory's checkpoints, oldest first."""
    out = []
    for p in glob.glob(os.path.join(run_dir, "checkpoints", "step_*.zip")):
        m = _STEP.search(p)
        if m:
            out.append((int(m.group(1)), p))
    return sorted(out)


def pick_mid(run_dir: str, passed_zip: str, start: int | None = None) -> tuple[str, dict] | None:
    """The run directory's checkpoint nearest halfway from `start` (the before
    milestone's step; default its first checkpoint) to the passed policy's step."""
    cps = checkpoints(run_dir)
    end = steps_of(passed_zip)
    if not cps or end is None:
        return None
    start = cps[0][0] if start is None else start
    cps = [c for c in cps if start <= c[0] <= end]
    if not cps:
        return None
    if end <= start:
        return None
    want = (start + end) / 2
    step, path = min(cps, key=lambda c: abs(c[0] - want))
    return path, {"found": "checkpoint nearest the midpoint", "attempt_start": start, "attempt_end": end,
                  "share": round((step - start) / (end - start), 3)}


def on_passed(wrestler: str | None, stage: str, run_dir: str, passed_zip: str, **meta) -> list[str]:
    """At a pass: `passed` (this policy) and `mid` (from the run's checkpoints)."""
    made = []
    d = save(wrestler, "passed", stage, passed_zip, found="ladder, at the pass", **meta)
    if d:
        made.append(d)
    before = info(wrestler, "before", stage)
    mid = pick_mid(run_dir, passed_zip, before.get("steps") if before else None)
    if mid:
        d = save(wrestler, "mid", stage, mid[0], **mid[1])
        if d:
            made.append(d)
    return made


def listing(wrestler: str | None) -> list[dict]:
    """Every milestone of a wrestler (milestone.json records, with "path")."""
    out = []
    for p in sorted(glob.glob(os.path.join(MILESTONES, wrestler or "default", "*", "milestone.json"))):
        with open(p) as f:
            rec = json.load(f)
        rec["path"] = os.path.join(os.path.dirname(p), "policy.zip")
        out.append(rec)
    return out
