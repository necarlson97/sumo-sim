"""Helpers for A/B decide scripts and trial rules (`scripts/ab_queue.py`, `docs/trials.md`).

A decide script gets the path of the A/B's `results.json` as its one argument and prints one JSON
object: `{"winner": ARM, "why": ...}` for a phase 1 or 2 A/B (the control's key means "no change";
in phase 1 any other arm means a pass), `{"keep": true|false, "why": ...}` for a probation check.
Anything else it prints in that object goes into the A/B's status.json and the ladder.log NOTE.

results.json: {"name", "phase", "control", "arms": [...], "rows": [...] (arms plus "start", or
"rollback" / "now" for probation), "evals": {eval name: {row: ladder.evaluate's result}},
"probes": {probe name: {row: whatever the probe's command wrote}}}. Each eval result has
"success" and "per_ep" {"ok": [...], ...} in seed order (paired across rows) and the gate's numbers
(ramp_hold_fr, ...)."""
import json
import math


def load(path: str) -> dict:
    return json.load(open(path, encoding="utf-8"))


def mcnemar(b: int, c: int) -> float:
    """Two-sided exact McNemar p for b flips one way and c the other."""
    n = b + c
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n)


def paired(x: list, y: list) -> dict:
    """Paired per-episode values of row x against row y (same seeds): gained (x ok, y not), lost,
    the mean difference and its standard error, McNemar p (flips count values over 0.5, so they
    mean something for 0/1 outcomes; for a continuous metric read mean and se). NaN pairs dropped."""
    xy = [(float(p), float(q)) for p, q in zip(x, y) if p == p and q == q]   # pairs with a NaN dropped
    b = sum(1 for p, q in xy if p > 0.5 and q <= 0.5)
    c = sum(1 for p, q in xy if q > 0.5 and p <= 0.5)
    d = [p - q for p, q in xy]
    n = len(d)
    m = sum(d) / n if n else 0.0
    se = math.sqrt(sum((v - m) ** 2 for v in d) / max(1, n - 1) / n) if n > 1 else 0.0
    return {"gained": b, "lost": c, "mean": m, "se": se, "p": mcnemar(b, c), "n": n}


def values(res: dict, ev: str, row: str, key: str = "ok") -> list:
    """Eval `ev`'s per-episode `key` of one row, in seed order: "ok" (success), or a gate number
    the stage keeps per episode (per_ep "m": track, face_hips, ...)."""
    pe = res["evals"][ev][row]["per_ep"]
    return pe[key] if key in pe else pe["m"][key]


def flips(res: dict, ev: str, x: str, y: str, key: str = "ok") -> dict:
    """`paired` on eval `ev`'s per-episode `key` (default success) of row x against row y."""
    return paired(values(res, ev, x, key), values(res, ev, y, key))


def pooled(res: dict, x: str, y: str, evals=None, skip=()) -> dict:
    """Success flips of x against y summed over `evals` (default all but `skip`), McNemar p."""
    g = l = 0
    for ev in (evals or res["evals"]):
        if ev in skip or ev not in res["evals"]:
            continue
        f = flips(res, ev, x, y)
        g += f["gained"]; l += f["lost"]
    return {"gained": g, "lost": l, "p": mcnemar(g, l)}


def worse(f: dict, p: float = 0.05) -> bool:
    """x significantly worse than y in a `paired` / `pooled` result."""
    return f["lost"] > f["gained"] and f["p"] < p


def metric(res: dict, ev: str, row: str, key: str, default=float("nan")) -> float:
    """A gate number (eval `ev`'s `key`) of one row."""
    return float(res["evals"][ev][row].get(key, default))


def by_body(res: dict, ev: str, x: str, y: str, key: str) -> dict:
    """Gate number `key` of row x minus row y on each eval body: {"mean", "up" (bodies where x is
    higher), "n", "per": {body: diff}}. The bodies are evaluation conditions, so their spread measures
    the eval, not the arm-to-arm spread from training (docs/experiments.md "Re-reading the run A/Bs")."""
    bx, by = res["evals"][ev][x].get("bodies", {}), res["evals"][ev][y].get("bodies", {})
    per = {b: float(bx[b][key]) - float(by[b][key]) for b in bx
           if b in by and key in bx[b] and key in by[b] and bx[b][key] == bx[b][key] and by[b][key] == by[b][key]}
    n = len(per)
    return {"mean": sum(per.values()) / n if n else float("nan"), "up": sum(v > 0 for v in per.values()), "n": n,
            "per": {b: round(v, 4) for b, v in per.items()}}


def _ep_value(e: dict, key: str):
    """One episode's number from a launch_speed.py probe row: "step" is the mean footstep, else the key."""
    if key == "step":
        return sum(e["steps"]) / len(e["steps"]) if e.get("steps") else None
    v = e.get(key)
    return float(v) if v is not None else None


def probe_by_body(res: dict, probe: str, x: str, y: str, key: str) -> dict:
    """A per-episode probe (runs/probe/open/launch_speed.py: a list of {body, seed, ...}) row x minus row y,
    paired by seed, averaged on each body: {"mean" (of the bodies' means), "up", "n", "per", "pairs"}.
    Episodes where either row has no value (ended too soon, no footsteps) are left out of the pairing."""
    px = {(e["body"], e["seed"]): e for e in res["probes"][probe][x]}
    py = {(e["body"], e["seed"]): e for e in res["probes"][probe][y]}
    d = {}
    for k in px.keys() & py.keys():
        a, b = _ep_value(px[k], key), _ep_value(py[k], key)
        if a is not None and b is not None:
            d.setdefault(k[0], []).append(a - b)
    per = {b: sum(v) / len(v) for b, v in d.items()}
    n = len(per)
    return {"mean": sum(per.values()) / n if n else float("nan"), "up": sum(v > 0 for v in per.values()), "n": n,
            "per": {b: round(v, 4) for b, v in per.items()}, "pairs": sum(len(v) for v in d.values())}


def speed_probe(res: dict, rows, probe: str = "speed") -> dict:
    """launch_speed.py's rows summarised: mean launch speed (0.85-1.2 s), mean footstep (1.2-2.0 s), fell share."""
    out = {}
    for r in rows:
        eps = (res.get("probes") or {}).get(probe, {}).get(r) or []
        v = [e["v_launch"] for e in eps if e.get("v_launch") is not None]
        s = [x for e in eps for x in e.get("steps") or []]
        out[r] = {"v_launch": round(sum(v) / len(v), 3) if v else None,
                  "step": round(sum(s) / len(s), 3) if s else None,
                  "fell": round(sum(e["fell"] for e in eps) / len(eps), 3) if eps else None, "n": len(eps)}
    return out
