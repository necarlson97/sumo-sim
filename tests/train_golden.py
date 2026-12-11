"""A training golden: the ladder's live train command line (its last `train` line in runs/ladder.log, frozen
into tests/golden/<platform>/train.json at --update) run for a few thousand steps on the CPU from the pinned
driver with a fixed seed, and the weights and normalizer it ends with digested. A change to the trainer meant
to change nothing (sumo/symmetric_ppo.py, sumo/worker_rollouts.py, scripts/train.py) must leave the digest as
it was; the environment's goldens (golden.py) don't reach the PPO update.

    .venv\\Scripts\\python.exe tests\\train_golden.py --update | --check
"""
from __future__ import annotations

import hashlib
import json
import os
import pickle
import re
import shlex
import shutil
import subprocess
import sys

import golden  # noqa: F401  (pins the environment)

ROOT = golden.ROOT
RUN = "_train_golden"
PATH = os.path.join(golden.GOLDEN_DIR, "train.json")
OVERRIDES = (("--run-name", RUN), ("--steps", "3072"), ("--n-steps", "256"), ("--n-envs", "4"),
             ("--torch-threads", "1"), ("--device", "cpu"), ("--seed", "1"), ("--save-every", "1000000"))


def ladder_args() -> list[str]:
    last = None
    with open(os.path.join(ROOT, "runs", "ladder.log"), encoding="utf-8") as f:
        for line in f:
            m = re.search(r"  train \S+: (--stage .*)$", line)
            if m:
                last = m.group(1)
    if last is None:
        raise SystemExit("no train line in runs/ladder.log")
    return shlex.split(last, posix=False)


def command(base: list[str]) -> list[str]:
    args = list(base)
    for flag, value in (("--init", os.path.join(golden.PIN_DIR, "driver.zip")), *OVERRIDES):
        if flag in args:
            args[args.index(flag) + 1] = value
        else:
            args += [flag, value]
    return args


def digest(run_dir: str) -> dict:
    import torch
    from stable_baselines3 import PPO
    model = PPO.load(os.path.join(run_dir, "latest.zip"), device="cpu")
    h = hashlib.blake2b(digest_size=8)
    for k, v in sorted(model.policy.state_dict().items()):
        h.update(k.encode())
        h.update(v.detach().cpu().contiguous().numpy().tobytes())
    with open(os.path.join(run_dir, "latest_vecnormalize.pkl"), "rb") as f:
        vn = pickle.load(f)
    n = hashlib.blake2b(digest_size=8)
    for a in (vn.obs_rms.mean, vn.obs_rms.var, vn.ret_rms.mean, vn.ret_rms.var):
        n.update(a.tobytes())
    del torch
    return {"policy": h.hexdigest(), "normalizer": n.hexdigest(), "timesteps": int(model.num_timesteps)}


def run(args: list[str]) -> dict:
    from sumo import run_dirs
    out = run_dirs.path(RUN)
    shutil.rmtree(out, ignore_errors=True)
    try:
        p = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "train.py"), *args], cwd=ROOT,
                           capture_output=True, text=True, timeout=1800, env=dict(os.environ))
        if p.returncode != 0:
            raise RuntimeError("\n".join((p.stdout + p.stderr).splitlines()[-30:]))
        return digest(out)
    finally:
        shutil.rmtree(out, ignore_errors=True)


def check() -> str | None:
    with open(PATH) as f:
        g = json.load(f)
    if golden.pins() != g["pins"]:
        return "pinned policies differ from the golden's: re-pin or --update"
    got = run(command(g["base"]))
    return None if got == g["digest"] else f"{got} vs {g['digest']}"


def update() -> dict:
    base = ladder_args()
    g = {"base": base, "pins": golden.pins(), "digest": run(command(base))}
    os.makedirs(golden.GOLDEN_DIR, exist_ok=True)
    with open(PATH, "w") as f:
        json.dump(g, f, indent=1)
    return g


if __name__ == "__main__":
    if "--update" in sys.argv:
        print(update()["digest"])
    elif "--twice" in sys.argv:          # is it deterministic at all?
        b = command(ladder_args())
        print(run(b), run(b))
    else:
        why = check()
        print("as golden" if why is None else "DIFFERS: " + why)
        sys.exit(1 if why else 0)
