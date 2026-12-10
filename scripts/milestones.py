"""List the ladder's milestone policies, and fill in the ones from before
sumo/milestones.py existed (ladder.py writes new ones itself).

  python scripts/milestones.py                  # list (wrestler median)
  python scripts/milestones.py --extract        # fill in what's missing, from the run folders
  python scripts/milestones.py --extract --dry  # say what it would take, copy nothing

How --extract finds them. Rungs were re-run many times (runs[/_archive]/<run>_vN),
some attempts thrown away and started again from the rung below, some continued in a
new folder; only the line that leads to today's policy counts. A run folder's first
checkpoint is written before the first update, so it has exactly the weights the run
was started from: matching them (`fingerprint`, the middle layers, which loading under
another observation layout or action width leaves alone) finds the parent folder.
Per rung, from the folder in use now (runs/<run> or runs/_live/<run>):
  before  follow parents while they are this rung's own attempts; the first checkpoint
          of the first one is the policy before it ever saw the rung (stand: none, born)
  passed  what the next rung up the ladder first started from, if it came from here;
          else (a detour, or the top) the policy the ladder judges now
  mid     the checkpoint on the line nearest halfway from before to passed
Nothing already there is replaced.
"""
from __future__ import annotations

import argparse
import glob
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from sumo import milestones  # noqa: E402

RUNS = os.path.join(ROOT, "runs")
FAMILY = "median"     # the wrestler whose climb this is (--wrestler)


def all_folders() -> list[str]:
    """Every run folder of this wrestler's climb, any rung, any attempt."""
    out = []
    for base in (os.path.join(RUNS, "_live"), RUNS, os.path.join(RUNS, "_archive")):
        out += [p for p in glob.glob(os.path.join(base, FAMILY + "_*")) if os.path.isdir(p)]
    return out


_FP: dict[str, tuple | None] = {}


def fingerprint(zip_path: str) -> tuple | None:
    """The actor's and critic's middle layers: untouched when a policy is loaded under
    another observation layout or action width, or its log-std raised at a rung's start,
    so a run's first checkpoint matches the file it was started from."""
    if zip_path not in _FP:
        import hashlib
        import io
        import zipfile
        import torch
        try:
            with zipfile.ZipFile(zip_path) as z:
                sd = torch.load(io.BytesIO(z.read("policy.pth")), map_location="cpu")
            keys = (("mlp_extractor.policy_net.2.weight", "mlp_extractor.value_net.2.weight")
                    if "mlp_extractor.policy_net.2.weight" in sd       # (the multi-expert actor: its gate's)
                    else ("mlp_extractor.gate.3.weight", "mlp_extractor.value_net.2.weight"))
            _FP[zip_path] = tuple(hashlib.sha1(sd[k].numpy().tobytes()).digest() for k in keys)
        except Exception:
            _FP[zip_path] = None
    return _FP[zip_path]


def parent(first: tuple[int, str], folders: list[str], window: int = 400_000):
    """(step, path, folder, how) of what a run folder was started from: the same weights
    as its first checkpoint, at or a little under its step, in another folder. how:
    "same", or "critic" when only the critic matches (the rung warm-started a new actor
    on the carried critic: walk_forward, walk_backward)."""
    step, path = first
    me, fp = os.path.normcase(os.path.dirname(os.path.dirname(path))), fingerprint(path)
    critic = None
    if fp is None:
        return None
    for d in folders:
        if os.path.normcase(d) == me:
            continue
        cands = [c for c in milestones.checkpoints(d) if step - window <= c[0] <= step]
        cands += [(milestones.steps_of(z) or -1, z) for z in glob.glob(os.path.join(d, "*.zip"))]
        for s, z in sorted(cands, key=lambda c: (-c[0], "checkpoints" not in c[1])):    # a checkpoint over a mutable latest.zip
            if step - window <= s <= step and fingerprint(z) == fp:
                return s, z, d, "same"
            if step - window <= s <= step and fingerprint(z) and fingerprint(z)[1] == fp[1]:
                critic = (s, z, d, "critic")
    return critic


def stage_of(folder: str, stages: list[str]) -> str | None:
    name = os.path.basename(folder)[len(FAMILY) + 1:]
    for st in sorted(stages, key=len, reverse=True):
        if name == st or name.startswith(st + "_"):    # _vN attempts, A/B arms (_abC, _leanB)
            return st
    return None


def lineage(ladder) -> dict:
    """Per rung: the chain of its own attempts back from the folder in use, the first
    checkpoint of the first one ("root"), and what that was started from ("from")."""
    stages = [r["stage"] for r in ladder.LADDER]
    folders = all_folders()
    out = {}
    for st in stages:
        chain = [ladder.run_dir(st)]
        if not os.path.isdir(chain[0]):
            continue
        while True:
            cps = milestones.checkpoints(chain[-1])
            start = rung_start(chain[-1])
            if cps and start is not None and start < cps[0][0]:
                # its first checkpoints were pruned: the attempt that still has the start
                # (a copy of the folder from before, archived as _vN)
                keep = [d for d in folders if d not in chain and stage_of(d, stages) == st
                        and milestones.checkpoints(d)[:1] and milestones.checkpoints(d)[0][0] == start]
                if keep:
                    chain.append(keep[0])
                    continue
            if not cps:
                out[st] = {"chain": chain, "root": None, "from": None, "from_stage": None}
                break
            par = parent(cps[0], folders)
            if par is not None and stage_of(par[2], stages) == st and par[2] not in chain:
                chain.append(par[2])
                continue
            out[st] = {"chain": chain, "root": cps[0], "from": par,
                       "from_stage": stage_of(par[2], stages) if par else None}
            break
    return out


def rung_start(d: str) -> int | None:
    try:
        with open(os.path.join(d, "rung_start.txt")) as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return None


def rel(p: str) -> str:
    return os.path.relpath(p, ROOT).replace("\\", "/")


def extract(ladder, wrestler: str, dry: bool):
    stages = [r["stage"] for r in ladder.LADDER]
    lin = lineage(ladder)
    # each rung's hand-over: what the first rung above it (in time) to start from it got
    handed: dict[str, tuple] = {}
    for st, rec in sorted(lin.items(), key=lambda kv: kv[1]["root"][0] if kv[1]["root"] else 1e18):
        fr = rec["from_stage"]
        if fr and stages.index(st) > stages.index(fr) and fr not in handed:
            handed[fr] = (rec["from"], st)
    for rung in ladder.LADDER:
        st = rung["stage"]
        rec = lin.get(st)
        if rec is None:
            continue
        chain = rec["chain"]
        before = rec["root"]
        if rung.get("init", "") is None:
            print(f"  {st:18s} before: none (the first rung: its start is 'born')")
            before = (0, None)
        elif before is None:
            print(f"  {st:18s} before: NOT FOUND (no checkpoints in {rel(chain[-1])})")
        elif not milestones.policy(wrestler, "before", st):
            first = rel(os.path.dirname(os.path.dirname(before[1])))
            if rec["from"]:     # the carried policy itself (a warm start changed the first checkpoint's actor)
                before = rec["from"][:2]
                how = (f"what {first} started from ({rec['from_stage']}"
                       + (", its actor then warm-started" if rec["from"][3] == "critic" else "") + ")")
            else:
                how = f"first checkpoint of {first} (what it started from not found)"
            print(f"  {st:18s} before: {rel(before[1])}  [{how}]")
            if not dry:
                milestones.save(wrestler, "before", st, before[1], found=f"scripts/milestones.py: {how}",
                                from_stage=rec["from_stage"], line=[rel(c) for c in chain])
        if not os.path.exists(os.path.join(ladder.run_dir(st), "PASSED")):
            continue
        if st in handed:
            (_, ppath, _, _), nxt = handed[st]
            pnote = f"what {nxt} first started from"
        else:
            ppath = ladder.judged_model(rung) or ladder.best_of(st)
            pnote = "no rung above started from it: the policy the ladder judges now"
        if not milestones.policy(wrestler, "passed", st):
            print(f"  {st:18s} passed: {rel(ppath)}  [{pnote}]")
            if not dry:
                milestones.save(wrestler, "passed", st, ppath, found=f"scripts/milestones.py: {pnote}")
        if milestones.policy(wrestler, "mid", st) or before is None:
            continue
        start, end = before[0], milestones.steps_of(ppath)
        cps = [c for d in chain for c in milestones.checkpoints(d) if end is not None and start <= c[0] <= end]
        if not cps or end is None or end <= start:
            print(f"  {st:18s} mid:    none (no checkpoints on the line)")
            continue
        s, p = min(cps, key=lambda c: abs(c[0] - (start + end) / 2))
        share = (s - start) / (end - start)
        print(f"  {st:18s} mid:    {rel(p)}  [{share:.0%} of the way]")
        if not dry:
            milestones.save(wrestler, "mid", st, p, share=round(share, 3), attempt_start=start, attempt_end=end,
                            found="scripts/milestones.py: checkpoint on the line nearest halfway")


def show(ladder, wrestler: str):
    have = {(r["kind"], r["stage"]): r for r in milestones.listing(wrestler)}
    print(f"{'rung':18s} {'before':>10s} {'mid':>10s} {'passed':>10s}   (steps, M)")
    for rung in ladder.LADDER:
        st = rung["stage"]
        cells = []
        for k in milestones.KINDS:
            r = have.get((k, st))
            cells.append(f"{r['steps'] / 1e6:10.1f}" if r and r.get("steps") is not None
                         else f"{'?' if r else '-':>10s}")
        print(f"{st:18s} {' '.join(cells)}")
    print(f"\n{len(have)} milestones in {os.path.join(milestones.MILESTONES, wrestler)}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--wrestler", default="median")
    ap.add_argument("--extract", action="store_true", help="fill in missing milestones from the run folders")
    ap.add_argument("--dry", action="store_true", help="with --extract: only say what it would copy")
    args = ap.parse_args()
    global FAMILY
    FAMILY = args.wrestler
    import ladder
    ladder.WRESTLER = args.wrestler
    if args.extract:
        extract(ladder, args.wrestler, args.dry)
        print()
    show(ladder, args.wrestler)


if __name__ == "__main__":
    main()
