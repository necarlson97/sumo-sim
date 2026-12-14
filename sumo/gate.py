"""The ladder's gate as a sequential test (docs/gate_test.md), and the eval bookkeeping
it rests on: summarising episodes, merging batches, pairing two evals.

A gate asks: is this policy above the rung's thresholds on every eval body? Each body's
episodes run in batches whose running totals double (`batch_totals`: 10, 20, 40, 80 at
the default first batch of 10) up to `MAX_EPISODES`. After each batch every gate number
(the success share, and each `metric` / `also` mean) gets a one-sided interval at
z = Phi^-1(1 - alpha / n_bodies) (Bonferroni over the bodies, since all must pass):

- wholly on the right side of its threshold: that number is decided, a pass;
- wholly on the wrong side: decided, a miss, and so is the body and the whole gate;
- straddling: the body runs another batch, until the cap, where the point estimate
  decides (by then the policy is within ~0.1 of the line, the indifference zone).

Each episode type also has a floor of its own (`TYPE_GATE`: the rung's gate; `type_verdicts`): its success
pooled over the bodies, tested the same way at z = Phi^-1(1 - alpha / n_types). An open
type runs another batch on every body. The gate draws its episodes evenly over the types
(ladder.gate_schedule) so no type decides slowest; success still weighs them at their
nominal shares.

Success uses a Wilson interval on the (type-stratified) share over the body's episodes;
a metric a normal interval on its per-episode values. `alpha` is per rung
(`gate_alpha`, default `ALPHA`). This module is statistics only (no env): ladder.py runs
the episodes.

Per-episode records ("per_ep" in an eval result), in episode order:
  ok  1/0 success      w  weight in "success" (sums to 1 over the eval)
  s   stratum ("body:type", or the type)       b  eval body name ("" without bodies)
  m   {metric key: [per-episode value]} for the gate's metrics
"""
from __future__ import annotations

from statistics import NormalDist

import numpy as np

ALPHA = 0.05
MAX_EPISODES = 80          # per eval body: where the point estimate decides
# every episode type's own floor (type_verdicts): "gate", the rung's own gate, unless a rung's
# "type_gate" sets a number (None: off). Since 2026-12-14: drills_advanced passed on 0.50 overall with
# strike and lift at 0 of ~47 each; a floor of 0.2 was tried for an hour, then the rung's gate (each
# drill to the rung's bar, not only their average).
TYPE_GATE = "gate"


def batch_totals(first: int, cap: int = MAX_EPISODES) -> list[int]:
    """Running episode totals per body: first, 2 first, 4 first, ... up to cap (cap last)."""
    out, n = [], first
    while n < cap:
        out.append(n)
        n *= 2
    out.append(max(cap, first))
    return out


def z_for(alpha: float, n_bodies: int) -> float:
    return NormalDist().inv_cdf(1.0 - alpha / max(1, n_bodies))


def wilson(p: float, n: int, z: float) -> tuple[float, float]:
    if n <= 0:
        return 0.0, 1.0
    d = 1.0 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return float(c - h), float(c + h)


def gate_numbers(rung) -> list[tuple[str, float]]:
    """(key, threshold) of every metric the gate asks for; a negative threshold means
    'at most -thr'."""
    return ([rung["metric"]] if "metric" in rung else []) + list(rung.get("also", []))


def _side(lo: float, hi: float, thr: float, at_most: bool) -> str:
    if at_most:
        return "pass" if hi <= thr else ("miss" if lo > thr else "open")
    return "pass" if lo >= thr else ("miss" if hi < thr else "open")


def body_verdict(rung, res: dict, z: float, at_cap: bool) -> tuple[str, str]:
    """('pass' | 'miss' | 'open', a short reason) for one body's (or a body-less eval's)
    result. At the cap, open numbers fall back to the point estimate."""
    if rung.get("gate") is None:
        return "miss", "no gate"
    pe = res.get("per_ep") or {}
    n = len(pe.get("ok", [])) or 1
    verdicts, why = [], []
    lo, hi = wilson(float(res["success"]), n, z)
    v = _side(lo, hi, rung["gate"], False)
    if v == "open" and at_cap:
        v = "pass" if res["success"] >= rung["gate"] else "miss"
    verdicts.append(v)
    why.append(f"success {res['success']:.2f} [{lo:.2f},{hi:.2f}]")
    for key, thr in gate_numbers(rung):
        val = res.get(key)
        if val is None:
            verdicts.append("miss")
            why.append(f"{key} missing")
            continue
        at_most = thr < 0
        line = -thr if at_most else thr
        xs = np.asarray((pe.get("m") or {}).get(key, []), float)
        xs = xs[~np.isnan(xs)]                     # (episodes that never reported it)
        se = float(xs.std(ddof=1) / np.sqrt(len(xs))) if len(xs) > 1 else float("inf")
        lo, hi = val - z * se, val + z * se
        v = _side(lo, hi, line, at_most)
        if v == "open" and at_cap:
            v = "pass" if ((val <= line) if at_most else (val >= line)) else "miss"
        verdicts.append(v)
        why.append(f"{key} {val:.2f} [{lo:.2f},{hi:.2f}]")
    if "miss" in verdicts:
        out = "miss"
    elif "open" in verdicts:
        out = "open"
    else:
        out = "pass"
    return out, f"{out} at n={n}: " + ", ".join(why)


def _kinds(pe: dict) -> list:
    """Each episode's type from its stratum ("body:type" or "type"; None without types)."""
    bs = _bodies(pe)
    out = []
    for s, b in zip(pe["s"], bs):
        k = s.split(":", 1)[1] if b else s
        out.append(None if k in ("None", "") else k)
    return out


def type_verdicts(rung, res: dict, at_cap: bool, alpha: float | None = None) -> dict:
    """{type: (verdict, reason)} for each episode type's own floor (rung "type_gate", default
    TYPE_GATE, the rung's gate; None turns it off): its success pooled over every eval body's episodes of that
    type, a one-sided Wilson interval at z = Phi^-1(1 - alpha / n_types), decided like a body's
    success (pass / miss / open; at the cap, the point estimate). Empty for a stage of one type.
    Pooled over bodies because a body sees too few of each type to decide anything (6-16 of 80
    on drills_advanced at nominal shares); the bodies' own test is the overall success's."""
    floor = rung.get("type_gate", TYPE_GATE)
    if floor == "gate":
        floor = rung.get("gate")
    pe = res.get("per_ep") or {}
    if floor is None or not pe.get("ok"):
        return {}
    kinds = _kinds(pe)
    if len(set(k for k in kinds if k is not None)) < 2:
        return {}
    wins: dict = {}
    for k, ok in zip(kinds, pe["ok"]):
        if k is not None:
            w = wins.setdefault(k, [0.0, 0])
            w[0] += ok
            w[1] += 1
    z = z_for(rung.get("gate_alpha", ALPHA) if alpha is None else alpha, len(wins))
    out = {}
    for k, (won, n) in wins.items():
        p = won / n
        lo, hi = wilson(p, n, z)
        v = _side(lo, hi, floor, False)
        if v == "open" and at_cap:
            v = "pass" if p >= floor else "miss"
        out[k] = (v, f"{k} {int(won)}/{n} = {p:.2f} [{lo:.2f},{hi:.2f}]")
    return out


def summarize(recs: list, nominal: dict, keep: tuple = (), body: str = "") -> dict:
    """An eval result from episode records [(type, ok, {metric: mean over the episode})]:
    success and each metric weighted by the types' nominal shares (the stage's), the
    per-type successes under "types", "success_se", and "per_ep"."""
    groups: dict = {}
    for kind, ok, m in recs:
        groups.setdefault(kind, []).append((ok, m))
    w = {k: (nominal.get(k, 0.0) if nominal else 1.0) for k in groups}
    if sum(w.values()) <= 0:
        w = {k: 1.0 for k in groups}
    tot = sum(w.values())
    w = {k: v / tot for k, v in w.items()}
    rate = {k: float(np.mean([ok for ok, _ in g])) for k, g in groups.items()}
    out = {"success": float(sum(w[k] * rate[k] for k in groups))}
    for key in dict.fromkeys(key for _, _, m in recs for key in m):
        per = {k: [m[key] for _, m in g if key in m] for k, g in groups.items()}
        ws = sum(w[k] for k, v in per.items() if v)
        out[key] = float(sum(w[k] * np.mean(v) for k, v in per.items() if v) / ws)
    if nominal:
        out["types"] = rate
    # standard error of the (stratified) success, binomial with each type's rate
    # Laplace-smoothed ((wins + 1) / (n + 2)), so a type of all wins or all losses over a
    # few episodes isn't counted as certain
    sm = {k: (rate[k] * len(g) + 1) / (len(g) + 2) for k, g in groups.items()}
    out["success_se"] = float(np.sqrt(sum(w[k] ** 2 * sm[k] * (1 - sm[k]) / len(g)
                                          for k, g in groups.items())))
    out["per_ep"] = {"ok": [ok for _, ok, _ in recs], "w": [w[k] / len(groups[k]) for k, _, _ in recs],
                     "s": [f"{body}:{k}" if body else str(k) for k, _, _ in recs],
                     "b": [body for _ in recs],
                     "m": {key: [m.get(key, float("nan")) for _, _, m in recs] for key in keep}}
    return out


def records(res: dict) -> list:
    """summarize()'s input back from a result's per_ep (metrics only those kept)."""
    pe = res["per_ep"]
    keys = list(pe.get("m", {}))
    out = []
    for i, ok in enumerate(pe["ok"]):
        s = pe["s"][i]
        kind = s.split(":", 1)[1] if pe.get("b") and pe["b"][i] else s
        kind = None if kind == "None" else kind
        out.append((kind, ok, {k: pe["m"][k][i] for k in keys if pe["m"][k][i] == pe["m"][k][i]}))   # (NaN: none)
    return out


def combine_bodies(bodies: dict) -> dict:
    """The overall numbers over eval bodies: each body's mean, success_se pooled, per-type
    successes averaged, per_ep concatenated body by body (weights split over the bodies)."""
    keys = dict.fromkeys(k for b in bodies.values() for k in b if k not in ("types", "success_se", "per_ep"))
    overall = {k: float(np.mean([b[k] for b in bodies.values() if k in b])) for k in keys}
    overall["success_se"] = float(np.sqrt(sum(b["success_se"] ** 2 for b in bodies.values())) / len(bodies))
    if any("types" in b for b in bodies.values()):
        tk = dict.fromkeys(t for b in bodies.values() for t in b.get("types", {}))
        overall["types"] = {t: float(np.mean([b["types"][t] for b in bodies.values() if t in b.get("types", {})]))
                            for t in tk}
    pes = [b["per_ep"] for b in bodies.values()]
    mkeys = dict.fromkeys(k for p in pes for k in p.get("m", {}))
    overall["per_ep"] = {"ok": [x for p in pes for x in p["ok"]],
                         "w": [x / len(bodies) for p in pes for x in p["w"]],
                         "s": [x for p in pes for x in p["s"]],
                         "b": [x for p in pes for x in p.get("b", [""] * len(p["ok"]))],
                         "m": {k: [x for p in pes for x in p.get("m", {}).get(k, [float("nan")] * len(p["ok"]))]
                               for k in mkeys}}
    return overall


def _bodies(pe: dict) -> list:
    """Each episode's eval body ("" without bodies); records from before 2026-11-24 have no
    "b", but their strata are "body:type" when there were bodies."""
    if pe.get("b"):
        return list(pe["b"])
    return [s.split(":", 1)[0] if ":" in s else "" for s in pe["s"]]


def _prefix(pe: dict, counts: dict) -> tuple[np.ndarray, list, list]:
    """The first counts[b] episodes of each body b: (ok, strata, bodies), in order."""
    taken: dict = {}
    ok, s, b = [], [], []
    bs = _bodies(pe)
    for i, x in enumerate(pe["ok"]):
        if taken.get(bs[i], 0) < counts[bs[i]]:
            taken[bs[i]] = taken.get(bs[i], 0) + 1
            ok.append(x)
            s.append(pe["s"][i])
            b.append(bs[i])
    return np.asarray(ok, float), s, b


def paired(new: dict, old: dict) -> tuple[float, float] | None:
    """(success of `new` minus `old`, its standard error) from two evals of one gate,
    paired episode by episode on what both ran: each body's common leading batches
    (every eval runs at least the first batch on every body, and batches are stratified,
    so a common prefix is a valid eval). Weights come from the strata (type x body)
    shares of the shorter eval. The variance of the per-episode difference is pooled
    within strata, floored at one flipped episode's worth so two policies that agree on
    every episode still get a non-zero error. None: no per-episode outcomes, or other
    episodes (strata disagree)."""
    a, b = new.get("per_ep"), old.get("per_ep")
    if not a or not b or not a.get("ok") or not b.get("ok"):
        return None
    ba, bb = _bodies(a), _bodies(b)
    ca, cb = {}, {}
    for x in ba:
        ca[x] = ca.get(x, 0) + 1
    for x in bb:
        cb[x] = cb.get(x, 0) + 1
    if set(ca) != set(cb):
        return None
    counts = {k: min(ca[k], cb[k]) for k in ca}
    oka, sa, _ = _prefix(a, counts)
    okb, sb, _ = _prefix(b, counts)
    if sa != sb:
        return None
    # stratum weights: each stratum's share of its eval's success (the same in both when
    # they're the same gate), spread evenly over its episodes in the prefix
    short = a if len(a["ok"]) <= len(b["ok"]) else b
    sw: dict = {}
    for s, w in zip(short["s"], short["w"]):
        sw[s] = sw.get(s, 0.0) + w
    n_in = {}
    for s in sa:
        n_in[s] = n_in.get(s, 0) + 1
    w = np.asarray([sw.get(s, 0.0) / n_in[s] for s in sa])
    if w.sum() <= 0:
        return None
    w = w / w.sum()
    d = oka - okb
    strata = np.asarray(sa)
    ss, dof, var_w = 0.0, 0, 0.0
    for k in dict.fromkeys(sa):
        m = strata == k
        n = int(m.sum())
        ss += float(((d[m] - d[m].mean()) ** 2).sum())
        dof += n - 1
        var_w += float(w[m].sum()) ** 2 / n
    s2 = max(ss / dof if dof > 0 else 1.0, 1.0 / len(d))
    return float((w * d).sum()), float(np.sqrt(s2 * var_w))
