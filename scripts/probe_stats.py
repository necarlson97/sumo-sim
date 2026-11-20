"""Compare probe batches (scripts/probe.py folders) episode by episode, matched by seed.

  .venv\\Scripts\\python.exe scripts\\probe_stats.py runs\\probe\\base runs\\probe\\variant [more ...]
  .venv\\Scripts\\python.exe scripts\\probe_stats.py "runs\\probe\\base_*" "runs\\probe\\side_*"   (globs merge folders)

Per batch: episodes, win rate with its 95% Wilson interval, A's falls, other finishes.
Each later batch against the first, on the seeds both ran (the same starts, so only the
change differs): how many episodes flipped each way, the win-rate difference with its
paired standard error and 95% interval, and McNemar's exact two-sided p (the chance of a
split at least this lopsided among the flipped episodes if the change did nothing).

Sizing: a paired comparison's noise comes only from the episodes that flip, so it is set
by the flip rate q (share of seeds whose outcome differs). To detect a true difference d
at 80% power (two-sided 5%), about n = (1.96 sqrt(q) + 0.84 sqrt(q - d^2))^2 / d^2 seeds;
printed for d = 0.10, 0.15, 0.20 from the observed q, next to what two unmatched batches
(different seeds) would need at the base win rate p: 7.85 x 2 p (1 - p) / d^2 each.
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os


def load(pattern: str) -> dict[int, dict]:
    """seed -> {"win", "fell", "how"} from every replay in the folder(s) matched."""
    out = {}
    for d in sorted(glob.glob(pattern)) or [pattern]:
        for p in glob.glob(os.path.join(d, "*.json")):
            with open(p) as f:
                meta = json.load(f).get("meta", {})
            if "seed" not in meta:
                continue
            name = os.path.basename(p)[:-5]
            how = name.split("_", 3)[3] if name.count("_") >= 3 else "?"
            out[int(meta["seed"])] = {"win": bool(meta.get("success")), "fell": how == "fell", "how": how}
    return out


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return c - h, c + h


def mcnemar(b: int, c: int) -> float:
    """Exact two-sided p for b vs c flips (binomial, p = 1/2)."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def paired_n(q: float, d: float) -> float:
    if q <= d * d:
        return float("nan")
    return (1.96 * math.sqrt(q) + 0.84 * math.sqrt(q - d * d)) ** 2 / (d * d)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("batches", nargs="+", help="probe folders (globs merge several into one batch)")
    args = ap.parse_args()
    data = [(b, load(b)) for b in args.batches]
    for name, ep in data:
        n = len(ep)
        k = sum(e["win"] for e in ep.values())
        lo, hi = wilson(k, n)
        falls = sum(e["fell"] for e in ep.values())
        print(f"{name}: {n} episodes, wins {k} = {k / max(n, 1):.0%} (95% {lo:.0%}-{hi:.0%}), "
              f"A fell {falls}, other {n - k - falls}")
    base_name, base = data[0]
    for name, ep in data[1:]:
        seeds = sorted(set(base) & set(ep))
        n = len(seeds)
        if n == 0:
            print(f"\n{name} vs {base_name}: no seeds in common")
            continue
        b = sum(1 for s in seeds if ep[s]["win"] and not base[s]["win"])     # gained
        c = sum(1 for s in seeds if base[s]["win"] and not ep[s]["win"])     # lost
        diff = (b - c) / n
        se = math.sqrt(max((b + c) - (b - c) ** 2 / n, 0.0)) / n
        q = (b + c) / n
        print(f"\n{name} vs {base_name} on {n} shared seeds: +{b} won, -{c} lost, "
              f"difference {diff:+.0%} (se {se:.0%}, 95% {diff - 1.96 * se:+.0%} to {diff + 1.96 * se:+.0%}), "
              f"McNemar p = {mcnemar(b, c):.3f}")
        p0 = sum(base[s]["win"] for s in seeds) / n
        print(f"  flip rate q = {q:.0%}; seeds needed to detect a true difference at 80% power: " + ", ".join(
            f"{d:.0%}: {paired_n(q, d):.0f} paired ({7.85 * 2 * p0 * (1 - p0) / d ** 2:.0f} unpaired each)"
            for d in (0.10, 0.15, 0.20)))


if __name__ == "__main__":
    main()
