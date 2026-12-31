"""The A/B queue: A/Bs of a training change, queued by any session and run one after another on the
ladder's live run, each decided by a rule written before its results (`docs/trials.md`: trials are its "live" items; the two-arm phases are for when a trial can't answer).

    ab_queue.py add SPEC.json [--front] [--no-start]   queue an A/B (and start the runner if none is)
    ab_queue.py check SPEC.json                        validate a spec without queueing it
    ab_queue.py status [NAME]                          the queue, or one A/B's status.json
    ab_queue.py wait NAME [--final]                    block until NAME is decided (--final: past probation)
    ab_queue.py cancel NAME                            take a queued A/B out
    ab_queue.py run [--dry] [--now]                    the runner (`add` starts it; --dry prints the plan)
    ab_queue.py switches [VAR=VALUE ...] [--env]       show / set the ladder's switches by hand (--env: as
                                                       VAR=value lines, every switch, for ladder_switches.ps1)

Everything lives in runs/ab_queue/: one folder per A/B (spec.json, its decide scripts, status.json,
results.json, arm training logs), runner.log, and **switches.json**: the ladder's $SUMO_* switches,
the one place they are kept (ladder_switches.ps1 reads it, every arm starts from it, a promotion
writes the winner's changes into it; switches_history.jsonl records each change).

A spec (JSON; paths relative to the spec's folder):

    {"name": "elbow45",                     # [a-z0-9_]+, unique in the queue
     "phase": "behaviour" | "cost",         # phase 1 (never promotes) or phase 2 (promotes the winner)
     "question": "...",                     # one line, for the log
     "control": "c",
     "arms": {"c": {}, "e": {"switches": {"SUMO_GAIT_SET": "torso_kp_jog=1.2"}, "args": ["--ent-coef", "0.003"]}},
     "steps": 5000000,                      # per arm (default 5M)
     "evals": [{"name": "run", "stage": "run"},
               {"name": "ramp_easy", "stage": "run", "episodes": 30,          # per eval body
                "set": {"Run.types": {"ramp": 1.0}, "Run.accel": 1.3}}],      # class attrs in sumo.stages
     "probes": [{"name": "lock", "cmd": ["scripts/lock_check.py", "--model", "{model}", "--stages",
                 "run", "--n", "6", "--json", "{out}"]}],                      # optional, per row
     "decide": "decide.py",                 # python decide.py results.json -> {"winner": ARM, "why": ...}
     "next": "phase2.json",                 # behaviour only: queued right after this one on a pass
     "probation": {"chunks": 4, "decide": "probation.py", "evals": [...]},    # cost only: phase 3
     "stage": "run",                        # optional: fail rather than run on another rung
     "stop": "chunk" | "now"}               # wait for the chunk's end (default; a trial: its next save) or not

A trial ("phase": "live": switches, evals, optional probes, "probation") may also say what it touches:
     "touches": ["strike"]                  # areas: an episode type, a reward term, "body", ...
Open trials whose touches don't overlap run side by side (each with its own window, rollback point and rule);
one that overlaps an open or earlier queued trial waits for it. A trial without "touches" touches everything
and runs alone, as two-arm items (behaviour / cost) always do. Rolling one trial back (HARMED) restarts the
windows of the others still open, from the restored policy (their rollback point becomes it).
A trial judged not harmed keeps its switch on until its session bakes it, deletes it or extends it:
     "extends": "pull_power"                # a later trial on the same switches, judged against that one's
                                            # rollback point (its window counts the new chunks only)

Per arm, optional: "init_from": "runs/x/students/m" starts that arm from the folder's latest.zip (and its
_vecnormalize.pkl) in place of the source's, the rest of the run state copied as usual (a distilled student
against its teacher, docs/multi_expert.md); "drop_args": ["--noise-shrink"] strips those flags (with their
value, if any) from the ladder's train line for that arm; "drop": [files] leaves files out of that arm's copy.
"keep_rehearse": true keeps the rehearsal mix in a behaviour A/B (interference counts). While the file
runs/ab_queue/ladder_paused exists (its text says why) the runner never starts or relaunches the ladder.

A behaviour spec may train its arms on a past rung instead of the ladder's: "from_run": {"stage": "run",
"dir": "runs/median_run"} takes that stage's last `train` line in ladder.log (rehearsal stripped, as always in
phase 1) and starts the arms and the "start" row from the folder's latest.zip; "drop": [files] leaves files out
of the arms' copies (["difficulty.json"]: the curriculum starts afresh at --difficulty). Leave out "stage" then. Such
an A/B can never promote; a phase 2 for it would have to be written for the ladder's own rung.

Phase 1 arms train without rehearsal or the anchor (the ladder's train line stripped), so they are
never promoted: the A/B passes when the decide script picks an arm other than the control. Phase 2
arms train on the ladder's full recipe; a winner other than the control is promoted (the live run
archived as runs/<run>_vN, the arm moved in, its switches written to switches.json). With
"probation" the promoted change then trains on the ladder for `chunks` chunks while the queue waits;
then the live policy ("now") is judged against the snapshot from before the promotion ("rollback")
by the probation decide script ({"keep": bool, "why": ...}), and if not kept the run and switches
are rolled back.

Every row is evaluated with its own switches (the start and rollback rows with the switches they
trained under), as the ladder would judge it. Decide scripts read results.json through `sumo.ab`.
A/Bs run in the order queued (--front: next); a probation blocks the queue until it is judged,
since later A/Bs would build on a change that may be rolled back."""
import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import time

ROOT = CODE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import sumo  # noqa: F401,E402  (opts this process and its workers out of power throttling)
from sumo import ladder_pid  # noqa: E402  (job(): live.py / the viewer see the evals as work, not a dead ladder)

Q = os.path.join(ROOT, "runs", "ab_queue")
SWITCHES_FILE = os.path.join(Q, "switches.json")
HISTORY_FILE = os.path.join(Q, "switches_history.jsonl")
RUNNER_FILE = os.path.join(Q, "runner.json")
RUNNER_LOG = os.path.join(Q, "runner.log")
LADDER_LOG = os.path.join(ROOT, "runs", "ladder.log")
LIVE = os.path.join(ROOT, "runs", "_live")
PY = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
LADDER_PS1 = os.path.join(ROOT, "runs", "probe", "open", "ladder_switches.ps1")
OLD_PIPELINES = r"_ab_run\.ps1|night\d_run\.ps1"
# The $SUMO_* switches training reads that an arm or trial may set: only open trials' (docs/trials.md). A switch
# lives only while its trial is open: decided, it is baked (its value made the code's) or deleted, in one commit, and
# goes from here and the code. A new trial's switch is read from the environment in the code it changes and listed
# here. Settings meant to stay are arguments or config, not switches (2026-12-28: the list was cleared of bake debt).
SWITCHES = [
    "SUMO_PULL_POWER",                   # (Drills._pull_power: pull's down, snap, twist and hands-on-while-pulling pay, 1; trial pull_power)
    "SUMO_PULL_HIKI",                    # (Drills._pull_hiki: pull_still's yank 40 cm down and 40 cm in; the snap scored from 0.06 x my weight; trial pull_hiki)
    "SUMO_PULL_PLACE",                   # (Drills.pull_place: pull pays every hand's force on B, hold or push, wherever it is; reach to belt / wrist / hook spots; no back pay; trial pull_place)
    "SUMO_PULL_POSTURE",                 # (Drills.pull_postures: pull's B in one of own / arms_up / lean / upright each episode; trial pull_posture)
    "SUMO_TRUNK_BRACE",                 # (wrestler.TRUNK_BRACE: the trunk's bending joints at max(head, hands) effort, 1; trial trunk_brace)
    "SUMO_STRIKE_RANGE",                 # (Drills.strike_range: strike's help holds "LO,HI" m from B, stepping at SPEED; trial strike_range)
    "SUMO_LIFT_REGRIP",                  # (DrillsAll.lift_regrip: lift's grip label by place, grip-spot pay, apart regrip starts, B braced until lifted)
]
REHEARSE = r" --rehearse-(?:remember|frac|dials) \S+| --rehearse-teacher| --rehearse \S+| --anchor \S+"
SNAP_FILES = ("latest.zip", "latest_vecnormalize.pkl", "rung_start.txt")
SKIP_COPY = ("checkpoints", "tb", "train_pid.json", "ab_args.txt")
DONE = ("decided", "kept", "rolled_back", "failed", "cancelled", "interrupted")
POLL = 15
# an arm whose train.py crashed (2026-12-17: rollout workers dying in ntdll, 0xc000070a) is run again from its own
# latest.zip for the steps it has left, this many times; only if it got further than its last start, so an error
# that recurs at startup still fails the A/B. (Otherwise one crash threw away both arms' training.)
ARM_RETRIES = 2
# arms train one after the other (2026-12-18): two at once ran each at ~239 steps/s against ~481 alone (the CPU is
# the limit, all 16 threads busy), so nothing is gained side by side, while each arm commits ~22 GB and two of them
# beside Godot ran Windows out of commit (soft_belly2's arms died with it, 12-18 01:21). Training goes by step count,
# so the order changes no result.
ARM_SERIAL = True


# ---------------------------------------------------------------- small helpers

def now() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def say(msg: str):
    print(f"{now()}  {msg}", flush=True)


def read_json(path, default=None):
    try:
        return json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1)
    os.replace(tmp, path)


def note(msg: str):
    """A NOTE line in runs/ladder.log (where the ladder's history is read)."""
    with open(LADDER_LOG, "a", encoding="utf-8") as f:
        f.write(f"{now()}  NOTE: {msg}\n")
    say("NOTE: " + msg)


def switch_names() -> list[str]:
    """Every $SUMO_* switch: SWITCHES and whatever switches.json has."""
    return sorted(set(SWITCHES) | set(read_switches()))


def read_switches() -> dict:
    return read_json(SWITCHES_FILE, {}) or {}


def write_switches(new: dict, why: str):
    old = read_switches()
    new = {k: str(v) for k, v in sorted(new.items()) if str(v) != ""}
    write_json(SWITCHES_FILE, new)
    with open(HISTORY_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": now(), "why": why, "before": old, "after": new}) + "\n")


def with_changes(base: dict, changes: dict) -> dict:
    out = dict(base)
    for k, v in changes.items():
        if str(v) == "":
            out.pop(k, None)
        else:
            out[k] = str(v)
    return out


def env_for(switches: dict, wrestler: str | None = None) -> dict:
    """This process's environment with every switch cleared and then `switches` set."""
    env = dict(os.environ)
    for k in switch_names():
        env[k] = ""
    env.update({k: str(v) for k, v in switches.items()})
    env["SUMO_SWITCHES_FIXED"] = "1"                 # exactly these (sumo/__init__.py)
    if wrestler:
        env["SUMO_WRESTLER"] = wrestler
    return env


# ---------------------------------------------------------------- processes

# Helper shells get no console of their own: from a windowless caller (pythonw, a WMI-launched runner) each
# one would otherwise open a PowerShell window, every POLL seconds while waiting (2026-12-16).
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def procs() -> list[tuple[int, str]]:
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          "Get-CimInstance Win32_Process | Select-Object ProcessId,CommandLine | ConvertTo-Json -Compress"],
                         capture_output=True, text=True, creationflags=NO_WINDOW).stdout
    rows = json.loads(out or "[]")
    return [(int(p["ProcessId"]), p.get("CommandLine") or "") for p in rows if int(p["ProcessId"]) != os.getpid()]


def matching(pat: str) -> list[int]:
    r = re.compile(pat)
    return [pid for pid, cmd in procs() if r.search(cmd)]


def ladder_pids() -> list[int]:
    return matching(r"ladder\.py|ladder_post_human\.ps1|ladder_switches\.ps1")


def train_pids(run: str) -> list[int]:
    return matching(rf"train\.py.*--run-name {re.escape(run)}(\s|$)")


def kill_tree(pid: int):
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, creationflags=NO_WINDOW)


def launch_detached(cmdline: str, cwd: str = ROOT):
    """Start a process outside this one's job (WMI), hidden, so it outlives the session that ran us."""
    ps = ("$si = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ShowWindow=[uint16]0}; "
          "$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments "
          "@{CommandLine=$env:AB_CMD; CurrentDirectory=$env:AB_CWD; ProcessStartupInformation=$si}; "
          "Write-Output $r.ProcessId")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, creationflags=NO_WINDOW,
                         env=dict(os.environ, AB_CMD=cmdline, AB_CWD=cwd))
    return out.stdout.strip()


def runner_alive() -> int | None:
    r = read_json(RUNNER_FILE)
    if not r:
        return None
    pid = int(r.get("pid", 0))
    return pid if any(p == pid and "ab_queue.py" in c and " run" in c for p, c in procs()) else None


def start_runner():
    if runner_alive():
        return
    pid = launch_detached(f'"{PY}" "{os.path.abspath(__file__)}" run')
    print(f"runner started (pid {pid}); its log: {RUNNER_LOG}")


# ---------------------------------------------------------------- the ladder

def ladder_train_line(stage: str | None = None) -> dict:
    """The ladder's last `train <stage>:` line (of `stage`, if given): stage, run name, args, wrestler."""
    from sumo.ladder_log import last_train
    last = last_train(stage)
    if not last:
        raise SystemExit(f"no `train {stage or '<stage>'}:` line in runs/ladder.log")
    return {"stage": last.stage, "run": last.run, "args": last.args, "wrestler": last.wrestler}


def stop_ladder(run: str, mode: str, dry=False) -> bool:
    """Stop the ladder: after its running chunk ends (mode "chunk") or now. True if it was running."""
    if not ladder_pids() and not train_pids(run):
        return False
    if dry:
        say(f"[dry] would stop the ladder ({'after its chunk' if mode == 'chunk' else 'now'})")
        return True
    if mode == "chunk" and train_pids(run):
        say(f"waiting for the ladder's chunk ({run}) to end")
        while train_pids(run):
            time.sleep(POLL)
    for pid in ladder_pids():
        kill_tree(pid)
    time.sleep(5)
    for pid in train_pids(run):       # a chunk that started in the gap
        kill_tree(pid)
    time.sleep(5)
    # and one relaunched just after (2026-12-16 12:08: a session relaunched the ladder 2 s after this stopped it,
    # so its chunk trained beside both arms, which ran out of memory, and that chunk sat hung for 5 h)
    for _ in range(6):
        time.sleep(5)
        back = ladder_pids() + train_pids(run)
        if back:
            say("the ladder came back up just after it was stopped: stopping it again")
            for pid in back:
                kill_tree(pid)
    say("ladder stopped")
    return True


PAUSE = os.path.join(Q, "ladder_paused")


def relaunch_ladder(tries: int = 3, settle: int = 90) -> bool:
    """Start the ladder (ladder_switches.ps1) detached and check it is up `settle` s later; retry if not.
    (2026-12-06: one relaunch returned a pid but never ran, so a launch is checked, not assumed.) Each try writes
    its output to its own runs/ab_queue/ladder_out_<stamp>.txt."""
    if ladder_pids():
        return True
    if os.path.exists(PAUSE):
        say(f"ladder paused ({open(PAUSE).read().strip()}): not relaunching it")
        return False
    for k in range(1, tries + 1):
        stamp = time.strftime("%Y%m%d_%H%M%S")
        out = os.path.join(Q, f"ladder_out_{stamp}.txt")
        err = os.path.join(Q, f"ladder_err_{stamp}.txt")
        pid = launch_detached(f'cmd /c powershell -ExecutionPolicy Bypass -WindowStyle Hidden -File "{LADDER_PS1}" '
                              f'> "{out}" 2> "{err}"')
        t0 = time.time()
        while time.time() - t0 < settle and not ladder_pids():
            time.sleep(5)
        if ladder_pids():
            say(f"ladder relaunched (pid {pid}, try {k}; output {os.path.basename(out)}), switches {read_switches()}")
            return True
        say(f"ladder relaunch try {k} (pid {pid}) not running after {settle} s; output exists: {os.path.exists(out)}")
    note(f"the A/B queue could not relaunch the ladder after {tries} tries: start it by hand (runs\\probe\\open\\ladder_switches.ps1)")
    return False


AT_SAVE_MARK = "ab_queue: a trial starts at this save"


def stop_at_save(run: str, why: str, dry=False) -> bool:
    """Stop the ladder at its next checkpoint save (every 500k steps, ~15-20 min) rather than at the chunk's end
    (up to ~3.2 h): pause it (ladder_paused) and ask its train.py to stop after the save (restart_at_save), wait
    for the ladder to sit waiting on the pause (ladder.log `train <stage>: waiting for runs/ab_queue/ladder_paused`:
    the rest of that chunk, or the next chunk if this one ended first), then stop it and lift the pause. No steps
    are lost; the relaunched ladder starts a fresh chunk from latest.zip. (2026-12-30: trials' effects show within
    a chunk, docs/trials.md "How long a window", so the wait for a chunk's end was most of a trial's turnaround.)
    A pause someone else set is theirs: then this waits for the chunk's end as before. True if it was running."""
    if not ladder_pids() and not train_pids(run):
        return False
    if os.path.exists(PAUSE):
        say(f"ladder_paused is already set ({open(PAUSE).read().strip()}): stopping after the chunk instead")
        return stop_ladder(run, "chunk", dry)
    if dry:
        say("[dry] would stop the ladder at its next checkpoint save")
        return True
    t0 = now()
    with open(PAUSE, "w") as f:
        f.write(AT_SAVE_MARK + "\n")
    restart_at_save(why)
    say(f"waiting for the ladder ({run}) to stop at its next save")
    try:
        while True:
            if not ladder_pids():        # (died or stopped by hand meanwhile)
                break
            waiting = False
            with open(LADDER_LOG, encoding="utf-8", errors="replace") as f:
                for line in f:
                    if line[:19] >= t0 and "waiting for runs/ab_queue/ladder_paused" in line:
                        waiting = True
            if waiting and not train_pids(run):
                break
            time.sleep(POLL)
        return stop_ladder(run, "now")
    finally:
        if os.path.exists(PAUSE) and open(PAUSE).read().strip() == AT_SAVE_MARK:
            os.remove(PAUSE)
        if os.path.exists(RESTART_AT_SAVE):     # (honoured or not, the relaunch starts on the code on disk)
            os.remove(RESTART_AT_SAVE)


def zip_steps(path: str) -> int:
    """A saved SB3 model's num_timesteps, read from its zip without loading it."""
    import zipfile
    with zipfile.ZipFile(path) as z:
        return int(json.loads(z.read("data"))["num_timesteps"])


def set_zip_steps(path: str, n: int) -> None:
    """Rewrite a saved SB3 model's num_timesteps in its zip (everything else byte for byte)."""
    import zipfile
    tmp = path + ".tmp"
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "data":
                d = json.loads(data)
                d["num_timesteps"] = int(n)
                data = json.dumps(d, indent=4).encode()
            zout.writestr(item, data)
    os.replace(tmp, path)


def snapshot(src_dir: str, dst: str):
    os.makedirs(dst, exist_ok=True)
    for f in SNAP_FILES:
        shutil.copy2(os.path.join(src_dir, f), dst)


def swap_live(live: str, arch: str, new: str):
    """Archive the live run folder as `arch` and put `new` in its place.

    Windows refuses to rename a folder some other process holds open (a viewer or live.py
    on that run: WinError 32, which once left the live folder emptied but in place and the
    ladder with no run). So a held folder is copied to `arch` and emptied, and `new`'s
    contents moved into it: the folder stays, what's in it is swapped."""
    try:
        os.rename(live, arch)
    except PermissionError:
        say(f"{live} is held open by another process: archiving it by copy and refilling it in place")
        shutil.copytree(live, arch)
        for f in os.listdir(live):
            p = os.path.join(live, f)
            (shutil.rmtree if os.path.isdir(p) and not os.path.islink(p) else os.remove)(p)
    if os.path.isdir(live):          # the held, now empty, folder
        for f in os.listdir(new):
            shutil.move(os.path.join(new, f), os.path.join(live, f))
        os.rmdir(new)
    else:
        shutil.move(new, live)


def archive_name(run: str) -> str:
    base = os.path.join(ROOT, "runs")
    ns = [int(m.group(1)) for d in os.listdir(base) for m in [re.fullmatch(re.escape(run) + r"_v(\d+)", d)] if m]
    return os.path.join(base, f"{run}_v{max(ns + [9]) + 1}")


# ---------------------------------------------------------------- specs and the queue

def item_dir(name: str) -> str:
    return os.path.join(Q, name)


def validate(spec: dict, here: str, nested=False) -> list[str]:
    err = []
    name = spec.get("name", "")
    if not re.fullmatch(r"[a-z0-9_]+", name or ""):
        err.append(f"name {name!r}: [a-z0-9_]+")
    elif not nested and os.path.exists(item_dir(name)):
        err.append(f"name {name!r} is taken (runs/ab_queue/{name})")
    if spec.get("phase") not in ("behaviour", "cost", "live"):
        err.append("phase: behaviour, cost or live")
    if spec.get("phase") == "live":     # (no arms: the switches put on the ladder, straight on probation)
        for k in (spec.get("switches") or {}):
            if k not in set(switch_names()):
                err.append(f"switches: unknown switch {k} (ab_queue.SWITCHES: {SWITCHES})")
        if not spec.get("switches"):
            err.append("switches: a live item sets at least one")
        pr = spec.get("probation") or {}
        if not isinstance(pr.get("chunks"), int) or pr["chunks"] < 1:
            err.append("probation.chunks: a whole number of ladder chunks")
        elif pr["chunks"] > 1 and not (isinstance(pr.get("why"), str) and pr["why"].strip()):
            err.append("probation.why: a window over 1 chunk says why (docs/trials.md \"How long a window\": "
                       "a body, observation, control or noise change dips before it recovers)")
        if not pr.get("decide") or not os.path.exists(os.path.join(here, pr["decide"])):
            err.append("probation.decide: a script beside the spec")
        if not spec.get("evals"):
            err.append("evals: at least one")
        t = spec.get("touches")
        if t is not None and not (isinstance(t, list) and t and all(isinstance(x, str) and x for x in t)):
            err.append("touches: a list of area names (leave it out to run alone)")
        if spec.get("extends"):
            prev = read_json(os.path.join(item_dir(spec["extends"]), "status.json")) or {}
            pr0 = prev.get("probation") or {}
            if prev.get("state") != "kept" or not pr0:
                err.append(f"extends: {spec['extends']} is not a trial judged not harmed")
            elif not os.path.exists(os.path.join(item_dir(spec["extends"]), "rollback", "latest.zip")):
                err.append(f"extends: {spec['extends']} has no rollback point left")
            elif set(spec.get("switches") or {}) != own_keys(pr0):
                err.append(f"extends: the switches must be {spec['extends']}'s own, {sorted(own_keys(pr0))}")
        return err
    arms = spec.get("arms") or {}
    if len(arms) < 2:
        err.append("arms: at least two")
    if spec.get("control") not in arms:
        err.append("control: one of the arms")
    known = set(switch_names())
    for a, d in arms.items():
        if not re.fullmatch(r"[A-Za-z0-9]+", a):
            err.append(f"arm {a!r}: letters and digits only")
        for k in (d.get("switches") or {}):
            if k not in known:
                err.append(f"arm {a}: unknown switch {k} (ab_queue.SWITCHES: {SWITCHES})")
        if not isinstance(d.get("args", []), list):
            err.append(f"arm {a}: args is a list")
    evs = spec.get("evals") or []
    if not evs:
        err.append("evals: at least one")
    for e in evs + (spec.get("probation") or {}).get("evals", []):
        if not e.get("name") or not e.get("stage"):
            err.append(f"eval {e}: name and stage")
        for k in (e.get("set") or {}):
            if k.count(".") != 1:
                err.append(f"eval {e.get('name')}: set key {k!r} is Class.attr")
    for key in ("decide",):
        if not spec.get(key) or not os.path.exists(os.path.join(here, spec[key])):
            err.append(f"{key}: a script beside the spec")
    if spec.get("next"):
        if spec["phase"] != "behaviour":
            err.append("next: only a behaviour A/B queues a next phase")
        p = os.path.join(here, spec["next"])
        nxt = read_json(p)
        if nxt is None:
            err.append(f"next: {p} unreadable")
        else:
            err += [f"next: {e}" for e in validate(nxt, os.path.dirname(p), nested=True)]
    if spec.get("probation"):
        pr = spec["probation"]
        if spec["phase"] != "cost":
            err.append("probation: only a cost A/B is promoted")
        if not isinstance(pr.get("chunks"), int) or pr["chunks"] < 1:
            err.append("probation.chunks: a whole number of ladder chunks")
        if not pr.get("decide") or not os.path.exists(os.path.join(here, pr["decide"])):
            err.append("probation.decide: a script beside the spec")
    if spec.get("stop", "chunk") not in ("chunk", "now"):
        err.append("stop: chunk or now")
    for a, arm in (spec.get("arms") or {}).items():
        f = arm.get("init_from")
        if f and not all(os.path.exists(os.path.join(ROOT, f, n)) for n in ("latest.zip", "latest_vecnormalize.pkl")):
            err.append(f"arms.{a}.init_from: {f} lacks latest.zip / latest_vecnormalize.pkl")
    fr = spec.get("from_run")
    if fr:
        if spec["phase"] != "behaviour":
            err.append("from_run: only a behaviour A/B (it is never promoted)")
        if spec.get("stage"):
            err.append("from_run: leave out stage (the A/B runs whatever rung the ladder is on)")
        src = os.path.join(ROOT, fr.get("dir", ""))
        if not all(os.path.exists(os.path.join(src, f)) for f in SNAP_FILES):
            err.append(f"from_run.dir: {src} lacks {SNAP_FILES}")
        try:
            ladder_train_line(fr.get("stage"))
        except SystemExit as e:
            err.append(f"from_run.stage: {e}")
    return err


def install(spec_path: str, order: float, front=False) -> str:
    """Copy a spec and the scripts it names into runs/ab_queue/<name>/ and queue it."""
    here = os.path.dirname(os.path.abspath(spec_path))
    spec = read_json(spec_path)
    d = item_dir(spec["name"])
    os.makedirs(d)
    for key in (("decide",) if spec.get("decide") else ()):     # (a live item has only its probation's)
        shutil.copy2(os.path.join(here, spec[key]), d)
        spec[key] = os.path.basename(spec[key])
    if spec.get("probation"):
        shutil.copy2(os.path.join(here, spec["probation"]["decide"]), d)
        spec["probation"]["decide"] = os.path.basename(spec["probation"]["decide"])
    if spec.get("next"):
        nd = os.path.join(d, "next")
        os.makedirs(nd)
        src = os.path.join(here, spec["next"])
        nxt = read_json(src)
        nh = os.path.dirname(src)
        for p in [nxt["decide"]] + ([nxt["probation"]["decide"]] if nxt.get("probation") else []):
            shutil.copy2(os.path.join(nh, p), nd)
        nxt["decide"] = os.path.basename(nxt["decide"])
        if nxt.get("probation"):
            nxt["probation"]["decide"] = os.path.basename(nxt["probation"]["decide"])
        write_json(os.path.join(nd, "spec.json"), nxt)
        spec["next"] = "next/spec.json"
    write_json(os.path.join(d, "spec.json"), spec)
    write_json(os.path.join(d, "status.json"), {"name": spec["name"], "state": "queued", "queued": now(),
                                                "order": order, "phase": spec["phase"]})
    return d


def items() -> list[dict]:
    out = []
    if not os.path.isdir(Q):
        return out
    for n in os.listdir(Q):
        s = read_json(os.path.join(Q, n, "status.json"))
        if s:
            out.append(s)
    return sorted(out, key=lambda s: s.get("order", 0))


def set_status(name: str, **kw) -> dict:
    p = os.path.join(item_dir(name), "status.json")
    s = read_json(p, {})
    s.update(kw)
    write_json(p, s)
    return s


def next_order(front=False) -> float:
    os_ = [s.get("order", 0) for s in items()]
    if not os_:
        return 1.0
    if front:
        queued = [s.get("order", 0) for s in items() if s["state"] == "queued"]
        return (min(queued) if queued else max(os_) + 1) - 1.0
    return max(os_) + 1.0


# ---------------------------------------------------------------- evaluation

def _eval_job(a):
    """One eval of one row in its own process (ProcessPoolExecutor, one job per process)."""
    ev, row, model, env, wrestler, out = a
    os.environ.update(env)
    sys.path[:0] = [os.path.join(ROOT, "scripts"), ROOT]
    os.chdir(ROOT)
    import ladder
    from sumo import stages
    ladder.WRESTLER = wrestler
    for k, v in (ev.get("set") or {}).items():
        cls, attr = k.split(".")
        setattr(getattr(stages, cls), attr, v)
    res = ladder.rounded(ladder._regress_one((ev["stage"], model, wrestler, ev.get("episodes"))))
    write_json(out, res)
    return ev["name"], row, res["success"]


def ab_label(d: str) -> str:
    """"A/B name" (or "A/B name probation") for runs/ab_queue/<name>[/probation]."""
    d = os.path.normpath(d)
    if os.path.basename(d) == "probation":
        return f"A/B {os.path.basename(os.path.dirname(d))} probation"
    return f"A/B {os.path.basename(d)}"


def evaluate(d: str, evals: list, rows: dict, wrestler: str, workers=12) -> dict:
    """rows: {row: (model zip, switches)}. Results cached in d/evals/<eval>_<row>.json."""
    from concurrent.futures import ProcessPoolExecutor
    od = os.path.join(d, "evals")
    os.makedirs(od, exist_ok=True)
    jobs = []
    for ev in evals:
        for row, (model, sw) in rows.items():
            out = os.path.join(od, f"{ev['name']}_{row}.json")
            if not os.path.exists(out):
                jobs.append((ev, row, model, env_for(sw, wrestler), wrestler, out))
    if jobs:
        say(f"evaluating {len(jobs)} jobs")
        what = f"{ab_label(d)}: evals {', '.join(e['name'] for e in evals)} on {', '.join(rows)}"
        with ladder_pid.job("ab", f"{what} (0 of {len(jobs)})", runs=[os.path.basename(os.path.dirname(m))
                                                                       for m, _ in rows.values()]) as jb, \
                ProcessPoolExecutor(max_workers=workers, max_tasks_per_child=1) as ex:
            for k, (name, row, s) in enumerate(ex.map(_eval_job, jobs), 1):
                say(f"  {name} {row}: success {s:.3f}")
                jb.update(what=f"{what} ({k} of {len(jobs)})")
    return {ev["name"]: {row: read_json(os.path.join(od, f"{ev['name']}_{row}.json")) for row in rows} for ev in evals}


def run_probes(d: str, probes: list, rows: dict, wrestler: str) -> dict:
    out = {}
    for pr in probes or []:
        out[pr["name"]] = {}
        for row, (model, sw) in rows.items():
            js = os.path.join(d, "evals", f"probe_{pr['name']}_{row}.json")
            if not os.path.exists(js):
                cmd = [c.replace("{model}", model).replace("{out}", js).replace("{row}", row) for c in pr["cmd"]]
                if cmd[0].endswith(".py"):
                    cmd = [PY] + cmd
                say(f"probe {pr['name']} {row}")
                with ladder_pid.job("ab", f"{ab_label(d)}: probe {pr['name']} on {row}"):
                    subprocess.run(cmd, cwd=ROOT, env=env_for(sw, wrestler))
            out[pr["name"]][row] = read_json(js)
    return out


def decide(d: str, script: str, results: dict) -> dict:
    rp = os.path.join(d, "results.json" if "rollback" not in results["rows"] else "probation_results.json")
    write_json(rp, results)
    with ladder_pid.job("ab", f"{ab_label(d)}: deciding ({script})"):
        r = subprocess.run([PY, os.path.join(d, script), rp], cwd=ROOT, capture_output=True, text=True)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise RuntimeError(f"{script} printed no verdict: {r.stdout[-500:]} {r.stderr[-1500:]}")


# ---------------------------------------------------------------- one A/B

def ladder_dials(stage: str) -> str | None:
    """The rung's --dials as scripts/ladder.py defines them now (None: no such rung or no dials)."""
    if os.path.join(ROOT, "scripts") not in sys.path:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import ladder
    from sumo import difficulty
    rung = ladder.BY_STAGE.get(stage)
    d = ladder.dials(rung) if rung else None
    return difficulty.format_dials(d) if d else None


def arm_args(line: dict, arm_dir: str, arm_run: str, spec: dict, arm: dict) -> str:
    src = os.path.join(LIVE, line["run"])
    args = line["args"].replace(src + "\\", arm_dir + "\\")
    # the dials from ladder.py now, not the last chunk's line: a dial added since (strike_blows,
    # 2026-12-14) was otherwise left out of the arms, and a promoted arm trained without it
    now = ladder_dials(line["stage"])
    if now and re.search(r"--dials \S+", args):
        args = re.sub(r"--dials \S+", lambda m: f"--dials {now}", args)
    args = args.replace(f"--run-name {line['run']} ", f"--run-name {arm_run} ")
    args = re.sub(r"--steps \d+", f"--steps {int(spec.get('steps', 5_000_000))}", args)
    if spec["phase"] == "behaviour" and not spec.get("keep_rehearse"):
        args = re.sub(REHEARSE, "", args)
    for flag in arm.get("drop_args") or []:
        args = re.sub(rf" {re.escape(flag)}(?: (?!--)\S+)?(?= |$)", "", args)
    return (args + " " + " ".join(arm.get("args") or [])).strip()


def make_arm(line: dict, arm_dir: str, src: str | None = None, drop=()):
    src = src or os.path.join(LIVE, line["run"])
    os.makedirs(arm_dir)
    for f in os.listdir(src):
        if f in SKIP_COPY or f in drop:
            continue
        p = os.path.join(src, f)
        (shutil.copytree if os.path.isdir(p) else shutil.copy2)(p, os.path.join(arm_dir, f))


def _latest_steps(arm_dir: str) -> int | None:
    """An arm's latest.zip step count (None: missing or unreadable)."""
    import zipfile
    try:
        return zip_steps(os.path.join(arm_dir, "latest.zip"))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return None


def train_arms(name: str, d: str, plan: dict, steps: int, run: str) -> tuple[dict, dict]:
    """Train the arms, one after the other in the plan's order (ARM_SERIAL; else all at once); an arm that crashes
    is run again from its own latest.zip for the steps it has left (ARM_RETRIES; see there), the others training on.
    Returns ({arm: exit code}, {arm: resumes})."""
    def launch(a, args, mode):
        log = open(os.path.join(d, f"train_{a}.txt"), mode)
        if mode == "a":
            log.write(f"\n===== {now()} resumed: train.py {args}\n")
            log.flush()
        return subprocess.Popen([PY, os.path.join("scripts", "train.py")] + args.split(), cwd=ROOT,
                                env=env_for(plan[a]["switches"]), stdout=log, stderr=subprocess.STDOUT)

    start = {a: _latest_steps(p["dir"]) for a, p in plan.items()}      # the arms' own step counts at their start
    last = dict(start)
    waiting = list(plan)
    live = {}
    codes, resumed = {}, {}
    while waiting and not (ARM_SERIAL and live):
        a = waiting.pop(0)
        live[a] = launch(a, plan[a]["args"], "w")
    while live:                                  # nothing else trains beside the arms (the ladder relaunched
        time.sleep(POLL)                         # by hand meanwhile: stopped again; this runner relaunches it after)
        back = ladder_pids() + train_pids(run)
        if back:
            note(f"A/B {name}: the ladder was started while the arms train; stopped it (the runner relaunches it after)")
            for pid in back:
                kill_tree(pid)
        for a, pr in list(live.items()):
            c = pr.poll()
            if c is None:
                continue
            del live[a]
            if c == 0:
                codes[a] = 0
                continue
            p = plan[a]
            got = _latest_steps(p["dir"])
            own_init = f"--init {os.path.join(p['dir'], 'latest.zip')}" in p["args"]
            left = None if got is None or start[a] is None else start[a] + steps - got
            if left is not None and left <= 0 and own_init:
                note(f"A/B {name}: arm {a}'s train.py exited {c} after its last save, all {steps / 1e6:g}M steps in; "
                     f"taken as trained")
                codes[a] = 0
            elif (own_init and left is not None and got > last[a] and resumed.get(a, 0) < ARM_RETRIES):
                resumed[a] = resumed.get(a, 0) + 1
                last[a] = got
                args = re.sub(r"--steps \d+", f"--steps {left}", p["args"])
                note(f"A/B {name}: arm {a}'s train.py crashed (exit {c}, train_{a}.txt) at {got - start[a]:,} of "
                     f"{steps:,} steps saved; running it again from its latest.zip for the {left:,} left "
                     f"({resumed[a]}/{ARM_RETRIES})")
                live[a] = launch(a, args, "a")
            else:
                codes[a] = c
        if waiting and not live:                 # the arm before has finished (trained or given up): the next one
            a = waiting.pop(0)
            say(f"training arm {a}")
            live[a] = launch(a, plan[a]["args"], "w")
    return {a: codes[a] for a in plan}, resumed


def run_ab(name: str, dry=False, stop_now=False) -> bool:
    """One queued A/B start to finish. Returns whether it stopped the ladder."""
    d = item_dir(name)
    spec = read_json(os.path.join(d, "spec.json"))
    ladder = line = ladder_train_line()
    if spec.get("stage") and spec["stage"] != line["stage"]:
        raise RuntimeError(f"written for the {spec['stage']} rung, but the ladder is on {line['stage']}")
    src = os.path.join(LIVE, line["run"])
    fr = spec.get("from_run")
    if fr:                     # a past rung: its last train line, its policy from fr["dir"] (behaviour only)
        line = ladder_train_line(fr["stage"])
        src = os.path.join(ROOT, fr["dir"])
    run, wrestler = line["run"], line["wrestler"]
    base = read_switches()
    if spec["phase"] == "live":
        return run_live(name, d, spec, line, base, dry)
    arms = spec["arms"]
    plan = {a: {"dir": os.path.join(LIVE, f"{run}_{name}_{a}"), "run": f"{run}_{name}_{a}",
                "switches": with_changes(base, a_.get("switches") or {})} for a, a_ in arms.items()}
    for a, p in plan.items():
        p["args"] = arm_args(line, p["dir"], p["run"], spec, arms[a])
    if dry:
        say(f"[dry] A/B {name} ({spec['phase']}): {spec.get('question', '')}")
        say(f"[dry] ladder rung {ladder['stage']}" + (f"; arms on the {line['stage']} rung from {src}" if fr else "")
            + f", run {run}, wrestler {wrestler}; switches {base}")
        for a, p in plan.items():
            say(f"[dry] arm {a}{' (control)' if a == spec['control'] else ''}: {p['dir']}")
            say(f"[dry]   switches {p['switches']}")
            say(f"[dry]   train.py {p['args']}")
        say(f"[dry] evals {[e['name'] for e in spec['evals']]} on rows start + {list(arms)}; probes "
            f"{[p['name'] for p in spec.get('probes') or []]}; decide {spec['decide']}")
        say("[dry] then: " + ("no promotion (phase 1)" + (f"; on a pass, queue {spec['next']}" if spec.get('next') else "")
                                if spec["phase"] == "behaviour" else
                                "promote the winner" + (f", probation {spec['probation']['chunks']} chunks"
                                                        if spec.get('probation') else "")))
        stop_ladder(ladder["run"], "now" if stop_now or spec.get("stop") == "now" else "chunk", dry=True)
        return False

    for a, p in plan.items():
        if os.path.exists(p["dir"]):
            raise RuntimeError(f"{p['dir']} exists")
    while matching(OLD_PIPELINES):
        say("an old A/B pipeline (runs/probe/open) is running: waiting")
        time.sleep(60)
    set_status(name, state="running", started=now(), run=run, stage=line["stage"], switches=base)
    stopped = stop_ladder(ladder["run"], "now" if stop_now or spec.get("stop") == "now" else "chunk")
    note(f"A/B {name} ({spec['phase']}, runs/ab_queue/{name}): {spec.get('question', '')} Arms "
         + "; ".join(f"{p['run']} ({'control' if a == spec['control'] else arms[a].get('switches') or arms[a].get('args')})"
                     for a, p in plan.items())
         + f", {int(spec.get('steps', 5_000_000)) / 1e6:g}M each from latest.zip"
         + (", without rehearsal" if spec["phase"] == "behaviour" else "") + ".")
    snapshot(src, os.path.join(d, "start"))
    for a, p in plan.items():
        make_arm(line, p["dir"], src, tuple((fr or {}).get("drop", ())) + tuple(arms[a].get("drop") or ()))
        if arms[a].get("init_from"):            # another starting policy for this arm (e.g. a distilled student)
            f = os.path.join(ROOT, arms[a]["init_from"])
            for nm in ("latest.zip", "latest_vecnormalize.pkl"):
                shutil.copy2(os.path.join(f, nm), os.path.join(p["dir"], nm))
            # on the source's step count: the run's rung_start.txt / mirror_start.txt count from it (the curricula's
            # progress, the mirror loss's ramp); on the student's own (30M against ~1e9) every student arm of the
            # multi-expert A/Bs trained with the mirror loss at 0 and the locomotion curricula at their start
            set_zip_steps(os.path.join(p["dir"], "latest.zip"), zip_steps(os.path.join(src, "latest.zip")))
        open(os.path.join(p["dir"], "ab_args.txt"), "w").write(p["args"])
    say("training the arms")
    codes, resumed = train_arms(name, d, plan, int(spec.get("steps", 5_000_000)), run)
    set_status(name, trained=now(), train_exit=codes, **({"resumed": resumed} if resumed else {}))
    crashed = [a for a, c in codes.items() if c != 0]
    if crashed:     # (its folder still holds the start's latest.zip: judged, it would pass as an arm that learned nothing)
        raise RuntimeError(f"arms {crashed} exited with an error (train_<arm>.txt)")
    missing =[a for a, p in plan.items() if not os.path.exists(os.path.join(p["dir"], "latest.zip"))]
    if missing:
        raise RuntimeError(f"arms {missing} left no latest.zip (train_<arm>.txt)")

    rows = {"start": (os.path.join(d, "start", "latest.zip"), base)}
    rows.update({a: (os.path.join(p["dir"], "latest.zip"), p["switches"]) for a, p in plan.items()})
    results = {"name": name, "phase": spec["phase"], "control": spec["control"], "arms": list(arms),
               "rows": list(rows), "evals": evaluate(d, spec["evals"], rows, wrestler),
               "probes": run_probes(d, spec.get("probes"), rows, wrestler)}
    v = decide(d, spec["decide"], results)
    win = v.get("winner")
    if win not in arms:
        raise RuntimeError(f"{spec['decide']} picked {win!r}, not an arm")
    changed = win != spec["control"]
    extra = {k: v_ for k, v_ in v.items() if k not in ("winner", "why")}

    if spec["phase"] == "behaviour":
        for a, p in plan.items():
            shutil.move(p["dir"], os.path.join(ROOT, "runs", p["run"]))
        set_status(name, state="decided", decided=now(), verdict=v, passed=changed)
        nxt = ""
        if changed and spec.get("next"):
            nd = os.path.join(d, "next")
            nspec = read_json(os.path.join(nd, "spec.json"))
            st = read_json(os.path.join(d, "status.json"))
            try:
                install(os.path.join(nd, "spec.json"), st["order"] + 0.001)   # next in line
                nxt = f" Queued phase 2: {nspec['name']}."
            except OSError as e:
                nxt = f" Could not queue phase 2 {nspec['name']}: {e}."
        note(f"A/B {name} (phase 1) decided by {spec['decide']} (rule fixed before the results): "
             f"{'PASS' if changed else 'fail'}, {win}: {v.get('why', '')}. {json.dumps(extra)} No promotion "
             f"(run-only arms); arms moved to runs/.{nxt}")
        return stopped

    moved = []
    probation = None
    if changed:
        live = os.path.join(LIVE, run)
        arch = archive_name(run)
        if train_pids(run) or ladder_pids():
            raise RuntimeError("the ladder is running again: not promoting")
        swap_live(live, arch, plan[win]["dir"])
        moved.append(f"runs/_live/{run} -> {os.path.relpath(arch, ROOT)}; {plan[win]['run']} -> runs/_live/{run}")
        write_switches(plan[win]["switches"], f"A/B {name}: {win} promoted")
        if spec.get("probation"):
            snapshot(arch, os.path.join(d, "rollback"))
            probation = {"chunks": spec["probation"]["chunks"], "since": now(), "archive": arch,
                         "switches_before": base, "switches_after": plan[win]["switches"]}
    for a, p in plan.items():
        if os.path.exists(p["dir"]):
            shutil.move(p["dir"], os.path.join(ROOT, "runs", p["run"]))
    note(f"A/B {name} (phase 2) decided by {spec['decide']} (rule fixed before the results): {win}, "
         f"{v.get('why', '')}. {json.dumps(extra)} "
         + (f"Promoted: {'; '.join(moved)}; switches now {read_switches()}." if changed else "No change.")
         + (f" On probation for {probation['chunks']} chunks (rollback point runs/ab_queue/{name}/rollback)."
            if probation else ""))
    if probation:
        set_status(name, state="probation", decided=now(), verdict=v, promoted=win, probation=probation)
    else:
        set_status(name, state="decided", decided=now(), verdict=v, promoted=win if changed else None)
    return stopped


def run_live(name: str, d: str, spec: dict, line: dict, base: dict, dry=False) -> bool:
    """A live item (phase "live"): no arms. Its switches go on the ladder at its next checkpoint save (stop_at_save;
    spec "stop": "now" at once), the live run
    copied (no checkpoints / tb) as the rollback point, and it goes straight on probation (soft_belly_live's way,
    2026-12-18, now queued: it waits its turn, so no A/B's arms or probation run on top of it)."""
    run = line["run"]
    after = with_changes(base, spec["switches"])
    if spec.get("extends"):
        return run_extension(name, d, spec, line, base, after, dry)
    if dry:
        say(f"[dry] live {name}: {spec.get('question', '')}")
        say(f"[dry] switches {base} -> {after}; probation {spec['probation']['chunks']} chunks")
        (stop_ladder(run, "now", dry=True) if spec.get("stop") == "now" else stop_at_save(run, name, dry=True))
        return False
    set_status(name, state="running", started=now(), run=run, stage=line["stage"], switches=base)
    stopped = (stop_ladder(run, "now") if spec.get("stop") == "now"
               else stop_at_save(run, f"trial {name} goes on"))
    live = os.path.join(LIVE, run)
    arch = archive_name(run)
    shutil.copytree(live, arch, ignore=shutil.ignore_patterns("checkpoints", "tb"))
    snapshot(live, os.path.join(d, "rollback"))
    write_switches(after, f"live {name}")
    probation = {"chunks": spec["probation"]["chunks"], "since": now(), "archive": arch,
                 "switches_before": base, "switches_after": after}
    note(f"live {name} (runs/ab_queue/{name}): {spec.get('question', '')} Switches now {read_switches()}; "
         f"rollback point {os.path.relpath(arch, ROOT)}. On probation for {probation['chunks']} chunks.")
    set_status(name, state="probation", decided=now(), promoted="live (no arms)", probation=probation)
    relaunch_ladder()
    return stopped or True


def run_extension(name, d, spec, line, base, after, dry=False) -> bool:
    """A trial extending a not-harmed one (spec "extends"): the same switches, already on, train another window,
    judged against the first trial's rollback point and the switches it had before (so the verdict covers all the
    chunks since the switch first went on). Nothing on the ladder changes, so it neither stops nor relaunches it."""
    first = spec["extends"]
    pr0 = read_json(os.path.join(item_dir(first), "status.json"))["probation"]
    before = dict(after)
    for k in own_keys(pr0):
        before.pop(k, None)
        if pr0["switches_before"].get(k, ""):
            before[k] = pr0["switches_before"][k]
    if dry:
        say(f"[dry] extend {first} as {name}: {spec['probation']['chunks']} more chunks, judged against "
            f"{os.path.relpath(pr0['archive'], ROOT)}")
        return False
    set_status(name, state="running", started=now(), run=line["run"], stage=line["stage"], switches=base)
    shutil.copytree(os.path.join(item_dir(first), "rollback"), os.path.join(d, "rollback"))
    if after != base:
        write_switches(after, f"live {name}")
    probation = {"chunks": spec["probation"]["chunks"], "since": now(), "archive": pr0["archive"],
                 "switches_before": before, "switches_after": after, "extends": first}
    note(f"live {name} (runs/ab_queue/{name}) extends {first}: {spec.get('question', '')} Switches now "
         f"{read_switches()}; judged against {first}'s rollback point {os.path.relpath(pr0['archive'], ROOT)}. "
         f"On probation for {probation['chunks']} more chunks.")
    set_status(name, state="probation", decided=now(), promoted=f"live (extends {first})", probation=probation)
    return True


def chunks_since(stage: str, since: str) -> int:
    from sumo.ladder_log import train_lines
    return sum(1 for line in train_lines() if line.stage == stage and line.t >= since)


def touches(name: str) -> set | None:
    """What an item touches (spec "touches"); None: everything (no list, or a two-arm item)."""
    spec = read_json(os.path.join(item_dir(name), "spec.json")) or {}
    t = spec.get("touches")
    return set(t) if spec.get("phase") == "live" and t else None


def clash(a: str, b: str) -> bool:
    ta, tb = touches(a), touches(b)
    return ta is None or tb is None or bool(ta & tb)


def probation_due(name: str) -> bool:
    """Whether a probation's window is over (its chunks trained, or the ladder left its rung)."""
    st = read_json(os.path.join(item_dir(name), "status.json"))
    pr = st["probation"]
    n = chunks_since(st["stage"], pr["since"])
    if n > pr["chunks"] or (n >= pr["chunks"] and not train_pids(st["run"])):
        return True
    if ladder_train_line()["stage"] != st["stage"]:
        say(f"the ladder moved on from {st['stage']} after {n} chunks: judging {name} now")
        return True
    return False


def own_keys(pr: dict) -> set:
    """The switches a trial changed."""
    b, a = pr["switches_before"], pr["switches_after"]
    return {k for k in set(b) | set(a) if b.get(k, "") != a.get(k, "")}


def trial_rows(d: str, pr: dict) -> dict:
    """Judging rows: the policy now under today's switches, and the rollback point under the same switches but
    this trial's own taken back, so a trial running beside it is on (or off) in both rows alike."""
    cur = read_switches()
    back = {k: v for k, v in cur.items() if k not in own_keys(pr)}
    back.update({k: v for k, v in pr["switches_before"].items() if k in own_keys(pr) and v})
    return {"rollback": (os.path.join(d, "rollback", "latest.zip"), back),
            "now": (os.path.join(d, "now", "latest.zip"), cur)}


def restart_windows(after: str, since: str, restored: str):
    """`after` (on since `since`) was rolled back, putting `restored` back as the live run: the chunks every
    other open trial trained since then are gone, so its window starts again now. One that went on after
    `after` did had its rollback point on the discarded branch: it becomes the restored policy (which never
    trained with it). One that went on before keeps its own (the restored policy descends from it)."""
    for s_ in items():
        if s_["state"] != "probation" or s_["name"] == after:
            continue
        d = item_dir(s_["name"])
        pr = dict(s_["probation"])
        moved = pr["since"] >= since
        if moved:
            shutil.rmtree(os.path.join(d, "rollback"), ignore_errors=True)
            snapshot(restored, os.path.join(d, "rollback"))
        pr["since"] = now()
        pr["restarted"] = after
        set_status(s_["name"], probation=pr)
        note(f"trial {s_['name']}: window restarted ({after} was rolled back; "
             + ("its rollback point is now the restored policy)" if moved else "its rollback point stays)"))


def run_probation(name: str, dry=False) -> bool:
    """Phase 3: once the promoted change's chunks are trained (probation_due), keep it or roll it back."""
    d = item_dir(name)
    spec = read_json(os.path.join(d, "spec.json"))
    st = read_json(os.path.join(d, "status.json"))
    pr = st["probation"]
    line = ladder_train_line()
    run, wrestler = st["run"], line["wrestler"]
    n = chunks_since(st["stage"], pr["since"])
    if dry:
        say(f"[dry] probation {name}: {n} of {pr['chunks']} chunks done; then judge live {run} against its rollback point")
        return False
    while not probation_due(name):
        relaunch_ladder()      # (does nothing while it runs; brings it back if it died)
        time.sleep(POLL * 4)
    set_status(name, judging=now())     # (the live viewer's trial bar: judging, and how long judging takes)
    stop_ladder(run, "now")
    live = os.path.join(LIVE, run)
    passed = not os.path.isdir(live)     # the rung passed: the ladder moved its folder to runs/<run>
    src = os.path.join(ROOT, "runs", run) if passed else live
    if passed:
        say(f"{run} passed during probation: judging its passed policy, runs/{run}")
    snapshot(src, os.path.join(d, "now"))
    rows = trial_rows(d, pr)
    evals = spec["probation"].get("evals") or spec["evals"]
    pd = os.path.join(d, "probation")
    os.makedirs(pd, exist_ok=True)
    results = {"name": name, "phase": "probation", "control": "rollback", "arms": ["now"], "rows": list(rows),
               "evals": evaluate(pd, evals, rows, wrestler), "probes": run_probes(pd, spec.get("probes"), rows, wrestler)}
    v = decide(d, spec["probation"]["decide"], results)
    extra = {k: v_ for k, v_ in v.items() if k not in ("keep", "why")}
    if v.get("keep"):
        note(f"A/B {name} probation judged after {n} chunks ({spec['probation']['decide']}): KEPT, {v.get('why', '')}. {json.dumps(extra)}")
        set_status(name, state="kept", judged=now(), probation_verdict=v)
        return True
    if not passed:
        arch = archive_name(run)
        swap_live(live, arch, pr["archive"])
    # take back only this A/B's switch changes (a hand edit since stays)
    cur = read_switches()
    for k in own_keys(pr):
        if cur.get(k, "") == pr["switches_after"].get(k, ""):
            if pr["switches_before"].get(k, ""):
                cur[k] = pr["switches_before"][k]
            else:
                cur.pop(k, None)
    write_switches(cur, f"A/B {name}: rolled back after probation")
    if not passed:
        restart_windows(name, pr["since"], live)
    moved = (f"runs/{run} passed during probation and the ladder has moved on from its policy, so no folders were "
             f"moved: only the switches were taken back (the rollback point is {os.path.relpath(pr['archive'], ROOT)})"
             if passed else
             f"runs/_live/{run} -> {os.path.relpath(arch, ROOT)}; {os.path.relpath(pr['archive'], ROOT)} -> runs/_live/{run}")
    note(f"A/B {name} probation judged after {n} chunks ({spec['probation']['decide']}): ROLLED BACK, {v.get('why', '')}. "
         f"{json.dumps(extra)} {moved}; switches now {read_switches()}.")
    set_status(name, state="rolled_back", judged=now(), probation_verdict=v)
    return True


# ---------------------------------------------------------------- commands

def cmd_run(a):
    os.makedirs(Q, exist_ok=True)
    if not a.dry:
        other = runner_alive()
        if other:
            print(f"a runner is already running (pid {other})")
            return
        log = open(RUNNER_LOG, "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log
        write_json(RUNNER_FILE, {"pid": os.getpid(), "started": now(), "side_by_side": True})
        for s in items():
            if s["state"] == "running":
                set_status(s["name"], state="interrupted", why="the runner stopped while it ran: look at it by hand")
                say(f"{s['name']}: interrupted (was running when the runner died)")
    say("runner up")
    was_stopped = False
    while True:
        its = items()
        prob = [s for s in its if s["state"] == "probation"]
        queued = [s for s in its if s["state"] == "queued"]
        if not prob and not queued:
            break
        it = None
        if a.dry:
            it = prob[0] if prob else queued[0]
        else:
            due = [s for s in prob if probation_due(s["name"])]
            if due:
                it = due[0]
            else:               # the first queued item that clashes with no open trial and no earlier queued one
                for k, q in enumerate(queued):
                    if not any(clash(q["name"], o["name"]) for o in prob + queued[:k]):
                        it = q
                        break
        if it is None:          # trials open, nothing due, nothing can start beside them
            relaunch_ladder()   # (does nothing while it runs; brings it back if it died)
            time.sleep(POLL * 4)
            continue
        try:
            if it["state"] == "probation":
                run_probation(it["name"], a.dry)
                was_stopped = True
            else:
                was_stopped = run_ab(it["name"], a.dry, a.now) or was_stopped
        except Exception as e:      # noqa: BLE001  (one A/B's failure mustn't hold the queue)
            import traceback
            traceback.print_exc()
            if a.dry:
                raise
            set_status(it["name"], state="failed", failed=now(), why=str(e))
            was_stopped = True      # (it may have stopped the ladder before failing: 2026-12-18 soft_belly's did, and
            #                          the ladder then sat idle 4 h after the queue emptied; relaunch_ladder is a no-op
            #                          if it is up or paused)
            note(f"A/B {it['name']} failed ({e}); see runs/ab_queue/runner.log. Arms left where they are.")
        if a.dry:
            break
    if not a.dry:
        if was_stopped:
            relaunch_ladder()
        say("queue empty: runner done")
        try:
            os.remove(RUNNER_FILE)
        except OSError:
            pass


def cmd_add(a):
    spec = read_json(a.spec)
    if spec is None:
        raise SystemExit(f"{a.spec}: not readable JSON")
    err = validate(spec, os.path.dirname(os.path.abspath(a.spec)))
    if err:
        raise SystemExit("spec problems:\n  " + "\n  ".join(err))
    if a.cmd == "check":
        print("ok")
        return
    os.makedirs(Q, exist_ok=True)
    if not os.path.exists(SWITCHES_FILE):
        raise SystemExit(f"no {SWITCHES_FILE}: the ladder's switches must be written there first")
    if a.when_idle:        # (a runner keeps the code it started with: wait it out, so a new option runs on new code)
        while runner_alive() or any(s_["state"] in ("queued", "running", "probation") for s_ in items()):
            time.sleep(POLL * 4)
    d = install(a.spec, next_order(a.front))
    print(f"queued {spec['name']}: {d}")
    ahead = [s["name"] for s in items() if s["state"] in ("queued", "running", "probation") and s["name"] != spec["name"]
             and s.get("order", 0) < read_json(os.path.join(d, "status.json"))["order"]]
    print(f"ahead of it: {', '.join(ahead) or 'nothing'}")
    if not a.no_start:
        start_runner()


def cmd_status(a):
    if a.name:
        print(json.dumps(read_json(os.path.join(item_dir(a.name), "status.json")), indent=1))
        return
    alive = runner_alive()
    print(f"runner: {'pid ' + str(alive) if alive else 'not running'}; switches: {read_switches()}")
    for s in items():
        v = s.get("verdict") or {}
        print(f"  {s['name']:20s} {s['phase']:9s} {s['state']:12s} queued {s.get('queued', '')}"
              + (f"  -> {v.get('winner')}: {v.get('why', '')}" if v else "")
              + (f"  ({s.get('why')})" if s.get("why") else ""))


def cmd_wait(a):
    p = os.path.join(item_dir(a.name), "status.json")
    ends = DONE if a.final else DONE + ("probation",)
    while True:
        s = read_json(p)
        if s is None:
            raise SystemExit(f"no A/B {a.name}")
        if s["state"] in ends:
            print(json.dumps(s, indent=1))
            sys.exit(0 if s["state"] not in ("failed", "cancelled", "interrupted") else 1)
        time.sleep(30)


def cmd_cancel(a):
    s = read_json(os.path.join(item_dir(a.name), "status.json"))
    if not s or s["state"] != "queued":
        raise SystemExit(f"{a.name}: {s and s['state']}: only a queued A/B can be cancelled")
    set_status(a.name, state="cancelled", cancelled=now())
    print("cancelled")


def cmd_switches(a):
    if a.set:
        cur = read_switches()
        for kv in a.set:
            k, _, v = kv.partition("=")
            if k not in switch_names():
                raise SystemExit(f"unknown switch {k}")
            cur = with_changes(cur, {k: v})
        write_switches(cur, "by hand")
    if a.env:      # for ladder_switches.ps1: every switch, set or cleared
        sw = read_switches()
        for k in switch_names():
            print(f"{k}={sw.get(k, '')}")
        return
    print(json.dumps(read_switches(), indent=1))


RESTART_AT_SAVE = os.path.join(Q, "restart_at_save")


def restart_at_save(why: str) -> None:
    """Ask the running chunk to restart just after its next checkpoint save (ladder.py RESTART_AT_SAVE): its train.py
    stops there and the ladder runs the rest of the chunk on the code on disk, waiting while ladder_paused exists.
    The way to bring a code change to the ladder: no steps lost, no re-gates, the chunk's eval clock kept. Not for
    switches (the ladder's environment, read at its launch) or ladder.py itself: those need a relaunch."""
    with open(RESTART_AT_SAVE, "w") as f:
        f.write(why.strip() + "\n")
    say(f"restart at the next save requested: {why.strip()}")


def cmd_restart_at_save(a):
    restart_at_save(" ".join(a.why) or "code changed")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    for c in ("add", "check"):
        p = sp.add_parser(c)
        p.add_argument("spec")
        p.add_argument("--front", action="store_true")
        p.add_argument("--no-start", action="store_true")
        p.add_argument("--when-idle", action="store_true", help="wait until no runner and nothing queued, running or "
                       "on probation, then queue it (a running runner keeps its own code)")
        p.set_defaults(fn=cmd_add)
    p = sp.add_parser("status"); p.add_argument("name", nargs="?"); p.set_defaults(fn=cmd_status)
    p = sp.add_parser("wait"); p.add_argument("name"); p.add_argument("--final", action="store_true"); p.set_defaults(fn=cmd_wait)
    p = sp.add_parser("cancel"); p.add_argument("name"); p.set_defaults(fn=cmd_cancel)
    p = sp.add_parser("run"); p.add_argument("--dry", action="store_true"); p.add_argument("--now", action="store_true")
    p.set_defaults(fn=cmd_run)
    p = sp.add_parser("switches"); p.add_argument("set", nargs="*"); p.add_argument("--env", action="store_true")
    p.set_defaults(fn=cmd_switches)
    p = sp.add_parser("restart-at-save", help="the running chunk restarts on the code on disk just after its "
                      "next checkpoint save (the rest of its steps)")
    p.add_argument("why", nargs="*"); p.set_defaults(fn=cmd_restart_at_save)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
