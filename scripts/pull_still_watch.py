"""Watch pull_still after its stall clock (2026-12-12, fff4bef) for knock-overs taking root.

The stall clock made holding B to time up a loss. The worry: a knock-over the wrong way (an off-slot
finish, paid nothing in drills_advanced) is now the safe answer, and the policy learns to shove B over
instead of learning to pull. Each time the ladder starts a new drills_advanced chunk (a "train
drills_advanced:" line in runs/ladder.log), the policy that chunk starts from is copied and probed on
the same seeds as the baselines (pull_still, gate dials, unhelped, seeds 9000-9047), and the endings are
counted: win, off-slot knock-over (any other kimarite), stall, fell, time.

Baselines (the 09:45 policy, never trained under the rule): without the rule 0 wins, 21 off-slot,
16 time, 11 fell; with it 0 wins, 13 off-slot, 24 stall, 11 fell. The policies a chunk starts from only
show the rule's training from the second chunk line after `--since` (the first chunk to run the new
code started after it; its end is the next line). Those checks count; earlier ones are logged as
"pre-rule".

Exits 2 at the first ALARM (off-slot knock-overs at `--alarm` or more of 48, against 13 with the rule
on the untrained policy: binomial p ~ 0.005 if nothing changed; or time-ups at `--alarm-time` or more: a
hold kept alive by pumping the yank, ~2 pulls a second in a smoke episode, the stall clock's own farm),
else 0 after `--checks` counted checks.
Each check appends a line to runs/probe/pull_still_watch/watch.log.

  .venv\\Scripts\\python.exe scripts\\pull_still_watch.py --since "2026-12-12 11:05" [--checks 4] [--alarm 21]
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LADDER_LOG = os.path.join(ROOT, "runs", "ladder.log")
LIVE = os.path.join(ROOT, "runs", "_live", "median_drills_advanced")
OUT = os.path.join(ROOT, "runs", "probe", "pull_still_watch")
LINE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)  train drills_advanced:")
OFF_SLOT_BASE = 13


def chunk_starts(since: datetime) -> list[datetime]:
    out = []
    with open(LADDER_LOG, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = LINE.match(line)
            if m:
                t = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
                if t > since:
                    out.append(t)
    return out


def log(msg: str) -> None:
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {msg}"
    print(line, flush=True)
    with open(os.path.join(OUT, "watch.log"), "a", encoding="utf-8") as f:
        f.write(line + "\n")


def check(tag: str, n: int, seed: int) -> tuple[Counter, list[float]]:
    d = os.path.join(OUT, tag)
    snap = os.path.join(d, "snap")
    os.makedirs(snap, exist_ok=True)
    for name in ("latest.zip", "latest_vecnormalize.pkl", "rung_start.txt"):
        shutil.copy2(os.path.join(LIVE, name), snap)
    cmd = [sys.executable, os.path.join(ROOT, "scripts", "probe.py"), "--goal", "pull_still", "--n", str(n),
           "--helped", "off", "--unassisted", "--seed", str(seed), "--model", os.path.join(snap, "latest.zip"),
           "--out", os.path.join(d, "episodes")]
    res = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    with open(os.path.join(d, "probe.txt"), "w", encoding="utf-8") as f:
        f.write(res.stdout + res.stderr)
    if res.returncode != 0:
        raise RuntimeError(f"probe failed ({res.returncode}), see {d}\\probe.txt")
    counts, pulls = Counter(), []
    for line in res.stdout.splitlines():
        m = re.match(r"pull_still_\d+_(pass|fail)_([a-z_]+)\.json", line.strip())
        if not m:
            continue
        ok, how = m.groups()
        counts["win" if ok == "pass" else how if how in ("stall", "fell", "time", "ended") else "off_slot"] += 1
        p = re.search(r"pulls\s+([\d.]+)", line)
        if p:
            pulls.append(float(p.group(1)))
    return counts, pulls


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--since", required=True, help='when the rule went in, "YYYY-MM-DD HH:MM"')
    ap.add_argument("--checks", type=int, default=4, help="counted checks before a clean exit")
    ap.add_argument("--alarm", type=int, default=21, help="off-slot knock-overs of --n that raise the alarm")
    ap.add_argument("--alarm-time", type=int, default=8, help="time-ups of --n that raise the alarm (pumped holds)")
    ap.add_argument("--n", type=int, default=48)
    ap.add_argument("--seed", type=int, default=9000)
    ap.add_argument("--poll", type=float, default=120.0, help="s between looks at ladder.log")
    args = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    since = datetime.strptime(args.since, "%Y-%m-%d %H:%M")
    seen = set(chunk_starts(since))   # (chunk lines already there were probed by hand or are pre-rule)
    pre_rule = 1 - min(len(seen), 1)  # the first line after `since` is still a pre-rule policy
    done = 0
    log(f"watching from {since:%Y-%m-%d %H:%M}: {len(seen)} chunk line(s) already logged; alarm at "
        f"{args.alarm}/{args.n} off-slot (base with the rule {OFF_SLOT_BASE}, without 21) or {args.alarm_time} time-ups")
    while done < args.checks:
        new = [t for t in chunk_starts(since) if t not in seen]
        if not new:
            time.sleep(args.poll)
            continue
        t = new[-1]
        seen.update(new)
        tag = f"{t:%Y%m%d_%H%M%S}"
        counts, pulls = check(tag, args.n, args.seed)
        pre = pre_rule > 0
        pre_rule = max(0, pre_rule - 1)
        pm = sorted(pulls)[len(pulls) // 2] if pulls else float("nan")
        summary = (f"chunk {t:%H:%M}{' (pre-rule)' if pre else ''}: win {counts['win']}  off_slot {counts['off_slot']}  "
                   f"stall {counts['stall']}  fell {counts['fell']}  time {counts['time']}  median pulls {pm:g}  "
                   f"(runs/probe/pull_still_watch/{tag})")
        if pre:
            log(summary)
            continue
        done += 1
        if counts["off_slot"] >= args.alarm or counts["time"] >= args.alarm_time:
            log("ALARM " + summary)
            sys.exit(2)
        log(f"ok ({done}/{args.checks}) " + summary)
    log("done: no alarm")


if __name__ == "__main__":
    sys.path.insert(0, ROOT)
    import sumo  # noqa: F401  (opts out of EcoQoS throttling)
    main()
