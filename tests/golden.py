"""Golden trajectories: the training environment's behaviour, step by step, pinned.

Every case is one stage (an episode type where it has them) at a rung's bottom or top
dials, played for a few seconds from a fixed seed by a pinned driver policy, against
pinned opponent policies. Each step's observation, reward, ending, info and imitation
target is digested; the digests are the golden. A refactor that is meant to change
nothing (a cleanup, removing a switch at the value it runs at, an optimization) must
leave every digest as it was; a change meant to change behaviour updates them on
purpose (`--update`), in the same commit, saying why.

The pins: the ladder's best.zips move as it trains, so the policies a case uses are
copied once into tests/.pinned/ (`--pin`; gitignored: 10-30 MB each) and every golden
records their sha256. The switches the live run trains with ($SUMO_*, runs/ab_queue/
switches.json) are pinned in tests/golden_switches.json and set before `sumo` is
imported (they are read as class attributes at import). Goldens are per platform
(tests/golden/<platform>/): MuJoCo and torch need not round the same elsewhere.

    .venv\\Scripts\\python.exe tests\\golden.py --pin           # copy today's policies (once)
    .venv\\Scripts\\python.exe tests\\golden.py --update [-k drills]   # (re)write goldens
    .venv\\Scripts\\python.exe tests\\golden.py --check [-k drills]    # what pytest runs
    .venv\\Scripts\\python.exe -m pytest tests\\test_golden.py [-k run]

`--check` prints, for a case that differs, the first step and which part of it.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
PIN_DIR = os.path.join(HERE, ".pinned")
GOLDEN_DIR = os.path.join(HERE, "golden", sys.platform)
SWITCHES_FILE = os.path.join(HERE, "golden_switches.json")
STEPS = 150                    # 3 s at the env's 50 Hz
SEED = 7


def pin_environment() -> None:
    """Set the pinned $SUMO_* switches (and clear any other) before `sumo` is imported."""
    if "sumo.stages" in sys.modules:
        raise RuntimeError("golden.pin_environment must run before sumo.stages is imported")
    with open(SWITCHES_FILE) as f:
        switches = json.load(f)
    for k in [k for k in os.environ if k.startswith("SUMO_")]:
        del os.environ[k]
    os.environ.update(switches)
    os.environ["SUMO_WRESTLER"] = "median"
    os.environ["SUMO_SWITCHES_FIXED"] = "1"       # (sumo/__init__.py: no ladder switches filled in)
    os.environ["SUMO_POLICY_DIR"] = PIN_DIR     # every B a stage looks up (stages.find_policy), here and in subprocesses


pin_environment()
sys.path[:0] = [ROOT, os.path.join(ROOT, "scripts")]

import numpy as np  # noqa: E402

# the policies a case may need: the driver (wrestler A, and B on the sumo stage) and every
# stage another stage's B is taken from (find_policy: opponent_stage, advance_stage,
# runner_stage, belt_stand_stage)
OPPONENT_STAGES = ("stand_perturbed", "harder_perturbed", "goto_opponent", "run")


def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()[:16]


def _copy_policy(src_zip: str, name: str) -> None:
    os.makedirs(PIN_DIR, exist_ok=True)
    shutil.copyfile(src_zip, os.path.join(PIN_DIR, name + ".zip"))
    stats = src_zip[:-4] + "_vecnormalize.pkl"
    if os.path.exists(stats):
        shutil.copyfile(stats, os.path.join(PIN_DIR, name + "_vecnormalize.pkl"))


def pin(driver: str | None = None) -> dict:
    """Copy the driver policy (default: the drills_advanced rung's best.zip, which rehearses
    every earlier stage) and each OPPONENT_STAGES best.zip into tests/.pinned/."""
    from sumo import run_dirs
    from sumo.stages import find_policy
    os.environ.pop("SUMO_POLICY_DIR", None)      # (the live runs' best.zip, not the pins)
    driver = driver or os.path.join(run_dirs.path("median_drills_advanced"), "best.zip")
    _copy_policy(driver, "driver")
    for st in OPPONENT_STAGES:
        p = find_policy(st)
        if p is None:
            raise FileNotFoundError(f"no best.zip for {st} to pin")
        _copy_policy(p, st)
    m = pins()
    with open(os.path.join(PIN_DIR, "manifest.json"), "w") as f:
        json.dump({"sources": {"driver": driver}, "sha": m}, f, indent=1)
    return m


def pins() -> dict:
    """{name: sha256 prefix} of the pinned policies (empty if not pinned)."""
    out = {}
    for name in ("driver", *OPPONENT_STAGES):
        p = os.path.join(PIN_DIR, name + ".zip")
        if os.path.exists(p):
            out[name] = _sha(p)
    return out


# ---------------------------------------------------------------------------- cases

def _rungs() -> dict:
    """{stage: (dials {dial: (bottom, top)}, env settings train.py gives every worker)} from the
    ladder (frozen into each golden at --update)."""
    import ladder
    return {r["stage"]: (ladder.dials(r), {"intent_label": float(r.get("intent_label") or 0.0)})
            for r in ladder.LADDER}


def case_list() -> list[dict]:
    """Every case: each stage x its episode types (or none) x the rung's bottom and top dials."""
    from sumo.stages import STAGES
    rungs = _rungs()
    cases = []
    for name, cls in STAGES.items():
        types = list(cls().episode_types()) or [None]
        ranges, settings = rungs.get(name, ({}, {}))
        for end in ("bottom", "top"):
            dials = {k: float(v[0] if end == "bottom" else v[1]) for k, v in ranges.items()}
            if not ranges and end == "top":
                continue                   # no dials: one setting
            for t in types:
                cases.append({"id": f"{name}.{t or 'any'}.{end}", "stage": name, "type": t, "dials": dials,
                              **{k: v for k, v in settings.items() if v}})
    # rehearsal: several stages drawn per episode, curricula finished
    cases.append({"id": "rehearsal.mix.top", "stage": "goto_opponent,recover,harder_perturbed",
                  "type": None, "dials": {"body": 1.0}, "rehearsal": True, "episodes": 3})
    return cases


# ---------------------------------------------------------------------------- running

class _Pinned:
    """Policies from tests/.pinned/, loaded once per process."""

    def __init__(self):
        from sumo.opponent import FrozenPolicy
        self._cls = FrozenPolicy
        self._cache: dict = {}

    def path(self, name: str) -> str:
        p = os.path.join(PIN_DIR, name + ".zip")
        if not os.path.exists(p):
            raise FileNotFoundError(f"{p} missing: run tests\\golden.py --pin")
        return p

    def policy(self, name: str):
        if name not in self._cache:
            self._cache[name] = self._cls(self.path(name))
        return self._cache[name]


_PINNED: _Pinned | None = None


def _pinned() -> _Pinned:
    global _PINNED
    if _PINNED is None:
        _PINNED = _Pinned()
    return _PINNED


def _default(o):
    if hasattr(o, "tolist"):
        return o.tolist()
    if isinstance(o, float):
        return o.hex()
    return str(o)


def _floats_hex(o):
    """Floats as exact hex, recursively (json would round them to 17 digits: enough, but hex is plain)."""
    if isinstance(o, float):
        return o.hex()
    if isinstance(o, dict):
        return {str(k): _floats_hex(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_floats_hex(v) for v in o]
    if isinstance(o, np.ndarray):
        return [_floats_hex(float(v)) for v in o.ravel()] if o.dtype.kind == "f" else o.tolist()
    if isinstance(o, (np.floating,)):
        return float(o).hex()
    if isinstance(o, (np.integer, np.bool_)):
        return o.item()
    return o


def _h(b: bytes) -> str:
    return hashlib.blake2b(b, digest_size=6).hexdigest()


def _imitate_digest(stage) -> str:
    im = getattr(stage, "_imitate", None)
    if im is None:
        return "-"
    return _h(json.dumps(_floats_hex(im), sort_keys=True, default=_default).encode())


def run_case(case: dict) -> list[str]:
    """Play `case`; one digest line per step: obs reward flags info imitate."""
    from sumo.env import SumoEnv
    pinned = _pinned()
    driver = pinned.policy("driver")
    env = SumoEnv(case["stage"], record=True, rehearsal=bool(case.get("rehearsal")))
    env.set_dials(dict(case["dials"]))
    if case.get("intent_label"):
        env.set_intent_label(case["intent_label"])   # (train.py --intent-label: on every worker)
    if case["type"]:
        env.stage.set_goal(case["type"])
    for s in env.stages:
        if s.name == "sumo":
            s._policy = driver
    lines = []
    for ep in range(int(case.get("episodes", 1))):
        obs, _ = env.reset(seed=SEED + ep)
        lines.append(f"reset {_h(obs.tobytes())} {env.stage.name}")
        for _ in range(STEPS):
            obs, r, term, trunc, info = env.step(env.drive(0, driver, obs))
            info_s = json.dumps(_floats_hex(info), sort_keys=True, default=_default)
            lines.append(f"{_h(obs.tobytes())} {float(r).hex()} {int(term)}{int(trunc)} "
                         f"{_h(info_s.encode())} {_imitate_digest(env.stage)}")
            if term or trunc:
                break
        if env.frames:
            from sumo.replay import build_replay
            data = build_replay(env, env.frames, {}, props=())
            data["meta"].pop("gyoji", None)      # (the training gyoji follows canon today and data/gyoji.json)
            rep = json.dumps(_floats_hex(data), sort_keys=True,
                             default=_default)
            lines.append(f"replay {_h(rep.encode())}")
    return lines


FIELDS = ("observation", "reward", "termination/truncation", "info", "imitation target")


def compare(want: list[str], got: list[str]) -> str | None:
    """None if equal, else where they first differ."""
    for i, (a, b) in enumerate(zip(want, got)):
        if a == b:
            continue
        pa, pb = a.split(), b.split()
        if pa[0] == "reset" and pb[0] == "reset":
            return f"line {i}: the reset observation (or stage drawn) differs: {a!r} vs {b!r}"
        if pa[0] == "replay" and pb[0] == "replay":
            return f"line {i}: the recorded replay differs (every step the same)"
        if pa[0] in ("reset", "replay") or pb[0] in ("reset", "replay"):
            return f"line {i}: {a!r} vs {b!r} (the episode ended at another step)"
        parts = [FIELDS[k] for k in range(min(len(pa), len(pb))) if pa[k] != pb[k]]
        return f"step line {i}: {', '.join(parts)} differ"
    if len(want) != len(got):
        return f"{len(want)} lines vs {len(got)} (the episode ended at another step)"
    return None


def golden_path(case_id: str) -> str:
    return os.path.join(GOLDEN_DIR, case_id + ".json")


def load_golden(case_id: str) -> dict | None:
    p = golden_path(case_id)
    if not os.path.exists(p):
        return None
    with open(p) as f:
        return json.load(f)


def check_case(golden: dict) -> str | None:
    """None if the case still plays as its golden says, else why not."""
    have = pins()
    if have != golden["pins"]:
        return f"pinned policies differ from the golden's ({have} vs {golden['pins']}): re-pin or --update"
    return compare(golden["lines"], run_case(golden["case"]))


def write_golden(case: dict) -> None:
    os.makedirs(GOLDEN_DIR, exist_ok=True)
    with open(golden_path(case["id"]), "w") as f:
        json.dump({"case": case, "pins": pins(), "steps": STEPS, "seed": SEED, "lines": run_case(case)}, f,
                  indent=0)


def golden_ids() -> list[str]:
    if not os.path.isdir(GOLDEN_DIR):
        return []
    return sorted(f[:-5] for f in os.listdir(GOLDEN_DIR) if f.endswith(".json") and f != "train.json")


def main():
    import argparse
    import time
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--pin", action="store_true", help="copy today's policies into tests/.pinned/")
    g.add_argument("--update", action="store_true", help="(re)write the goldens of the matching cases")
    g.add_argument("--check", action="store_true", help="compare the matching cases with their goldens")
    g.add_argument("--list", action="store_true")
    ap.add_argument("-k", default="", help="only cases whose id contains this")
    ap.add_argument("--driver", help="--pin: the driver policy (default: drills_advanced's best.zip)")
    args = ap.parse_args()
    if args.pin:
        print(json.dumps(pin(args.driver), indent=1))
        return
    if args.update:
        cases = [c for c in case_list() if args.k in c["id"]]
        for c in cases:
            t = time.time()
            write_golden(c)
            print(f"{c['id']}: written ({time.time() - t:.1f} s)", flush=True)
        return
    ids = [i for i in golden_ids() if args.k in i]
    if args.list:
        print("\n".join(ids))
        return
    bad = 0
    for i in ids:
        why = check_case(load_golden(i))
        print(f"{i}: {'ok' if why is None else 'DIFFERS: ' + why}", flush=True)
        bad += why is not None
    print(f"{len(ids) - bad}/{len(ids)} as golden")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
