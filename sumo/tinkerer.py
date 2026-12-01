"""The Tag Tinkerer: keep tags (traits) close to balanced while sumo trains.

Every tag has two effects (data/tags/<id>.json, roster.tag_effects):

  independent  what the tag *means* ("Deep Lungs: stamina recovers faster").
               Set by hand; the Tinkerer never touches it.
  dependent    a related secondary effect on another stat ("... and comes to the
               tachiai a little short of breath"), with a value and a range. The
               Tinkerer moves its value, either way, to pull the tag towards even.

A *round* (run after each chunk of the sumo rung, scripts/ladder.py `tinker`, or by
hand: scripts/tinker.py) plays `bouts` bouts between random test wrestlers, both
driven by the same policy (the learner's latest). Each test wrestler gets a size
(half the time from a uniformly chosen height bucket, half from a weight bucket),
two random special tags (none for a `control_share` of them) and a handedness
(roster.random_handedness). One ridge-regularized logistic regression, over this
round's bouts and the last few rounds' (weighted by `decay` per round of age),
explains each result from the difference between the two wrestlers' tags:

    P(east wins) = sigmoid(b0 + sum_k beta_k (x_east,k - x_west,k))

x has one column per tunable tag: every special tag, every height and weight
bucket but the medium ones (the baseline every other bucket is measured
against), and "handed". beta_k is then tag k's own effect, in logits, against a
wrestler without it, other tags held equal; p_k = sigmoid(beta_k) is its win
chance against such a wrestler. Draws count half.

A tag whose p_k is outside 0.5 +- `dead_band`, and whose beta_k is more than `z`
standard errors from 0, has its dependent value moved by
    gain x (range width) x (0.5 - p_k), at most max_step x width,
and clipped to its range. A tag pushed against an end of its range for
`wall_rounds` rounds in a row is reported as a WALL, with the value a straight
line through its history says it would need: widen the range, or make the
independent effect less potent.

data/tinkerer.json holds the state: `frozen` (no rounds run once the policies
are trusted with the traits as they are; the ladder freezes it when the sumo rung
passes), the round count and the recent rounds' bouts. Each tag's "balance"
keeps its latest estimate and a history of moves.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass

import numpy as np

from . import roster
from .bout import BoutSpec

STATE_PATH = os.path.join(roster.DATA_DIR, "tinkerer.json")
HANDED = roster.HANDEDNESS_TAG
BASELINE = ("height_medium", "weight_medium")


@dataclass
class TinkerConfig:
    bouts: int = 600            # per round
    control_share: float = 0.15  # test wrestlers with no special tags
    keep_rounds: int = 4        # rounds of bouts the regression sees
    decay: float = 0.5          # weight of a round's bouts per round of age
    ridge: float = 1.0          # L2 penalty on beta (logits), against tiny-sample blowups
    z: float = 1.5              # only move a tag whose |beta| > z standard errors
    dead_band: float = 0.03     # ... and whose p is outside 0.5 +- this
    gain: float = 1.0           # step = gain x range width x (0.5 - p)
    max_step: float = 0.1       # x range width, per round
    wall_rounds: int = 3


# ---------------------------------------------------------------------- state
def load_state() -> dict:
    if os.path.exists(STATE_PATH):
        with open(STATE_PATH, encoding="utf-8") as f:
            return json.load(f)
    return {"frozen": False, "round": 0, "bouts": []}


def save_state(state: dict):
    with open(STATE_PATH + ".tmp", "w", encoding="utf-8") as f:
        json.dump(state, f, indent=1)
        f.write("\n")
    os.replace(STATE_PATH + ".tmp", STATE_PATH)


def frozen() -> bool:
    return bool(load_state().get("frozen"))


def set_frozen(on: bool, why: str = "") -> str:
    state = load_state()
    state["frozen"] = bool(on)
    if why:
        state["frozen_why" if on else "unfrozen_why"] = why
    save_state(state)
    return f"Tag Tinkerer {'frozen' if on else 'unfrozen'}" + (f" ({why})" if why else "")


# ---------------------------------------------------------------------- test wrestlers
def tunable(tags: dict) -> list[str]:
    """The tags the regression has a column for, in a fixed order."""
    out = [t["id"] for t in tags.values() if t["kind"] == "special"]
    out += [t["id"] for t in tags.values() if t["kind"] in ("height", "weight") and t["id"] not in BASELINE]
    if HANDED in tags:
        out.append(HANDED)
    return out


def test_wrestler(rng, tags: dict, cfg: TinkerConfig) -> tuple[list[str], object]:
    """(feature ids, Athlete) for a random test wrestler."""
    kind = "height" if rng.random() < 0.5 else "weight"
    bucket = tags[str(rng.choice([t["id"] for t in tags.values() if t["kind"] == kind]))]
    hz, wz = roster.sample_size(rng, **{f"{kind}_z": tuple(bucket["z_range"])})
    specials = roster.special_tags(tags)
    picks = [] if rng.random() < cfg.control_share else [str(s) for s in rng.choice(specials, 2, replace=False)]
    hand = roster.random_handedness(rng)
    ids = [roster.scalar_tag(tags, "height", hz), roster.scalar_tag(tags, "weight", wz), *picks]
    h = roster.z_to_value(hz, roster.POP.height_cm)
    w = roster.z_to_value(wz, roster.POP.weight_kg)
    name = f"{h:.0f}cm/{w:.0f}kg " + "+".join(picks or ["-"]) + {1.0: " R", -1.0: " L", 0.0: ""}[hand]
    ath = roster.make_athlete(name, h, w, ids, tags, handedness=hand)
    return ids + ([HANDED] if hand != 0 else []), ath


def plan_round(rng, tags: dict, cfg: TinkerConfig, policy: str) -> list[BoutSpec]:
    specs = []
    for _ in range(cfg.bouts):
        (ids_e, ath_e), (ids_w, ath_w) = test_wrestler(rng, tags, cfg), test_wrestler(rng, tags, cfg)
        specs.append(BoutSpec(ath_e, ath_w, policy, policy, seed=int(rng.integers(2 ** 31)),
                              meta={"east_tags": ids_e, "west_tags": ids_w}))
    return specs


# ---------------------------------------------------------------------- the regression
def fit(bouts: list[dict], cols: list[str], cfg: TinkerConfig, now: int):
    """Ridge logistic regression (Newton) of the east score on tag differences.
    Returns (beta per column, standard error per column, appearances per column)."""
    idx = {c: k for k, c in enumerate(cols)}
    n, m = len(bouts), len(cols) + 1                 # + the intercept (east / west)
    X = np.zeros((n, m))
    X[:, 0] = 1.0
    y, wt = np.zeros(n), np.zeros(n)
    seen = np.zeros(len(cols))
    for r, b in enumerate(bouts):
        for t in b["e"]:
            if t in idx:
                X[r, 1 + idx[t]] += 1.0
                seen[idx[t]] += 1
        for t in b["w"]:
            if t in idx:
                X[r, 1 + idx[t]] -= 1.0
                seen[idx[t]] += 1
        y[r] = b["y"]
        wt[r] = cfg.decay ** (now - b["r"])
    pen = np.full(m, cfg.ridge)
    pen[0] = 1e-6
    beta = np.zeros(m)
    for _ in range(50):
        p = 1.0 / (1.0 + np.exp(-X @ beta))
        g = X.T @ (wt * (y - p)) - pen * beta
        H = (X * (wt * p * (1 - p))[:, None]).T @ X + np.diag(pen)
        step = np.linalg.solve(H, g)
        beta += step
        if np.abs(step).max() < 1e-8:
            break
    p = 1.0 / (1.0 + np.exp(-X @ beta))
    H = (X * (wt * p * (1 - p))[:, None]).T @ X + np.diag(pen)
    se = np.sqrt(np.diag(np.linalg.inv(H)))
    return beta[1:], se[1:], seen


def wants(history: list[dict]) -> float | None:
    """The dependent value a straight line through (value, beta) history puts at
    beta = 0 (None without two distinct values, or with a slope the wrong way)."""
    pts = [(h["from"], h["beta"]) for h in history[-6:] if "beta" in h]
    xs = np.array([x for x, _ in pts])
    if len(pts) < 2 or np.ptp(xs) < 1e-6:
        return None
    slope, icept = np.polyfit(xs, [b for _, b in pts], 1)
    if slope <= 0:
        return None
    return float(-icept / slope)


def update(tag: dict, beta: float, se: float, seen: int, rnd: int, cfg: TinkerConfig) -> str | None:
    """Move one tag's dependent value; a log line if anything worth saying happened."""
    dep, bal = tag["dependent"], tag["balance"]
    lo, hi = dep["range"]
    p = float(1.0 / (1.0 + np.exp(-beta)))
    bal.update(estimate=round(p, 4), beta=round(float(beta), 4), se=round(float(se), 4), seen=int(seen))
    old = float(dep["value"])
    entry = {"round": rnd, "from": old, "beta": round(float(beta), 4), "se": round(float(se), 4), "p": round(p, 4)}
    if abs(p - 0.5) <= cfg.dead_band or abs(beta) <= cfg.z * se:
        bal["walled"] = 0
        bal["history"] = (bal["history"] + [entry])[-60:]
        return None
    width = hi - lo
    delta = float(np.clip(cfg.gain * width * (0.5 - p), -cfg.max_step * width, cfg.max_step * width))
    new = round(float(np.clip(old + delta, lo, hi)), 4)
    walled = (delta > 0 and old + delta > hi) or (delta < 0 and old + delta < lo)
    bal["walled"] = bal.get("walled", 0) + 1 if walled else 0
    entry["to"] = new
    bal["history"] = (bal["history"] + [entry])[-60:]
    dep["value"] = new
    msg = (f"{tag['id']}: wins {100 * p:.0f}% vs baseline (beta {beta:+.2f} +- {se:.2f}, {seen} seen), "
           f"{dep['effect']} {old:+.3f} -> {new:+.3f}")
    if bal["walled"] >= cfg.wall_rounds and bal["walled"] % cfg.wall_rounds == 0:
        w = wants(bal["history"])
        end = "top" if delta > 0 else "bottom"
        msg += (f"\n  WALL: {tag['id']}'s {dep['effect']} has sat at the {end} of its range {list(dep['range'])} "
                f"for {bal['walled']} rounds" + (f"; its history points at {w:+.3f}" if w is not None else "")
                + ". Widen the range, or make the independent effect less potent.")
    return msg


def run_round(policy: str, cfg: TinkerConfig | None = None, workers: int = 8, seed: int | None = None,
              pool=None, highlights: dict | None = None) -> list[str]:
    """One round: play, fit, move the dependents, save. Returns log lines.
    highlights: as scripts/ladder.py match's (every bout's replay written to its "dir",
    its entry appended to its "bouts"; sumo/highlights.py)."""
    from .bout import BoutPool
    cfg = cfg or TinkerConfig()
    state = load_state()
    if state.get("frozen"):
        return ["Tag Tinkerer is frozen: no round"]
    tags = roster.load_tags()
    rnd = int(state.get("round", 0)) + 1
    rng = np.random.default_rng(seed if seed is not None else rnd * 7919)
    specs = plan_round(rng, tags, cfg, os.path.abspath(policy))
    if highlights is not None:
        for k, sp in enumerate(specs):
            sp.replay = os.path.join(highlights["dir"], f"{highlights['source']}_{k:04d}.json")
            sp.replay_meta = {"stage": "sumo", "source": highlights["source"], "tinker_round": rnd}
    new = []
    if pool is None:
        with BoutPool(workers) as p:
            results = p.run_all(specs)
    else:
        results = pool.run_all(specs)
    if highlights is not None:
        for k, (res, sp) in enumerate(zip(results, specs)):
            if res.highlight and "error" not in res.highlight:
                highlights["bouts"].append({"path": sp.replay, "source": highlights["source"], "n": k,
                                            "f": res.highlight, "kimarite": res.kimarite})
    draws = 0
    for res in results:
        draws += res.winner is None
        new.append({"r": rnd, "e": res.meta["east_tags"], "w": res.meta["west_tags"],
                    "y": 0.5 if res.winner is None else float(res.winner == 0)})
    bouts = [b for b in state.get("bouts", []) if b["r"] > rnd - cfg.keep_rounds] + new
    cols = tunable(tags)
    beta, se, seen = fit(bouts, cols, cfg, rnd)
    lines = [f"Tag Tinkerer round {rnd}: {len(new)} bouts ({draws} draws), fit on {len(bouts)}"]
    for k, c in enumerate(cols):
        msg = update(tags[c], beta[k], se[k], int(seen[k]), rnd, cfg)
        if msg:
            lines.append("  " + msg)
        roster.save("tags", tags[c])
    state.update(round=rnd, bouts=bouts)
    save_state(state)
    return lines


# ---------------------------------------------------------------------- reporting
def status_table(tags: dict | None = None) -> str:
    tags = tags or roster.load_tags()
    rows = [f"{'tag':<20} {'independent':<26} {'dependent':<20} {'value':>7} {'range':>14} "
            f"{'win% vs base':>12} {'beta +- se':>14} {'seen':>5} {'wall':>4}"]
    for c in tunable(tags):
        t = tags[c]
        ind, dep, b = t.get("independent"), t["dependent"], t["balance"]
        ind_s = f"{ind['effect']} {ind['value']:+.2f}" if ind else "(size)"
        est = "" if b.get("estimate") is None else f"{100 * b['estimate']:.1f}"
        bse = "" if b.get("beta") is None else f"{b['beta']:+.2f} +- {b['se']:.2f}"
        rows.append(f"{c:<20} {ind_s:<26} {dep['effect']:<20} {dep['value']:+7.3f} "
                    f"{str(dep['range']):>14} {est:>12} {bse:>14} {b.get('seen', 0):>5} {b.get('walled', 0):>4}")
    s = load_state()
    rows.append(f"rounds: {s.get('round', 0)}, {'FROZEN' if s.get('frozen') else 'active'}")
    return "\n".join(rows)
