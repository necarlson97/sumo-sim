"""Queue moe_fertility_drills with moe_learner_run's winning learner settings in both arms (run by the waiter
started 2026-12-10: `ab_queue.py wait moe_learner_run` then this). The run rung's dial arguments (--dials,
--difficulty) are left out: the drills arms keep the ladder's own. The control x (no change) leaves both arms
on the ladder's recipe."""
import json, os, subprocess, sys
ROOT = r"F:\godot\sumo-sim"
here = os.path.dirname(os.path.abspath(__file__))
dry = sys.argv[1:2] == ["--dry"]          # --dry WINNER: print what it would queue, change nothing
st = json.load(open(os.path.join(ROOT, "runs", "ab_queue", "moe_learner_run", "status.json")))
win = sys.argv[2] if dry else (st.get("verdict") or {}).get("winner")
if not dry and (st.get("state") != "decided" or not win):
    sys.exit(f"moe_learner_run not decided ({st.get('state')}): not queuing")
src = json.load(open(os.path.join(ROOT, "runs", "ab_queue", "moe_learner_run", "spec.json")))["arms"][win]
args, skip = [], {"--dials", "--difficulty"}
a = list(src.get("args") or [])
i = 0
while i < len(a):
    if a[i] in skip:
        i += 2
        continue
    args.append(a[i]); i += 1
spec = json.load(open(os.path.join(here, "spec.json")))
for arm in spec["arms"].values():
    arm["args"] = list(args)
    arm["drop_args"] = [d for d in (src.get("drop_args") or []) if d != "--anchor"]
    if src.get("drop"):
        arm["drop"] = list(src["drop"])
spec["question"] += f" Learner settings: moe_learner_run's {win} ({' '.join(args) or 'the ladder recipe'})."
if dry:
    print(json.dumps(spec["arms"], indent=1))
    sys.exit(0)
json.dump(spec, open(os.path.join(here, "spec.json"), "w"), indent=1)
print(f"moe_learner_run winner {win}: both arms get {args}, dropping {spec['arms']['c'].get('drop_args')}", flush=True)
sys.exit(subprocess.call([os.path.join(ROOT, ".venv", "Scripts", "python.exe"), os.path.join(ROOT, "scripts", "ab_queue.py"),
                          "add", os.path.join(here, "spec.json")], cwd=ROOT))
