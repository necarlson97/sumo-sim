"""Keep tags competitive: buff the ones that lose, nerf the ones that win.

Every bout is between two random test wrestlers (random size from the
population, two special tags). One of them is built around a *focus* tag that
is still unsettled: for a height / weight tag their size is drawn from that
bucket, for a special tag it is one of their two. The other special tag, and
the whole opponent, are random, so settled tags keep showing up and keep
being measured.

Each tag keeps a record of its decisive results (W / L, draws only counted in
the lifetime totals) since its bonus last changed. Once it has `min_bouts`:

  * unsettled, win rate inside settle_band   -> settled
  * unsettled, outside                       -> bonus += step * (0.5 - win rate), record cleared
  * settled, win rate outside unsettle_band  -> unsettled again (and adjusted)

Settled tags keep a rolling window of `window` results. unsettle_band is wider
than settle_band so a balanced tag doesn't flip back and forth on noise alone
(with 60 bouts the standard error of a win rate is ~0.065).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import roster
from .bout import BoutSpec


@dataclass
class BalanceConfig:
    min_bouts: int = 60
    window: int = 120
    settle_band: tuple[float, float] = (0.45, 0.55)
    unsettle_band: tuple[float, float] = (0.40, 0.60)
    step: float = 0.5


def test_wrestler(rng, tags: dict, focus: str | None = None) -> tuple[list[str], object]:
    """(tag ids, Athlete) for a random wrestler, built around `focus` if given."""
    kind = tags[focus]["kind"] if focus else None
    hz, wz = roster.sample_size(rng, height_z=tags[focus]["z_range"] if kind == "height" else None,
                                weight_z=tags[focus]["z_range"] if kind == "weight" else None)
    specials = roster.special_tags(tags)
    if kind == "special":
        pick = [focus, rng.choice([s for s in specials if s != focus])]
    else:
        pick = list(rng.choice(specials, 2, replace=False))
    ids = [roster.scalar_tag(tags, "height", hz), roster.scalar_tag(tags, "weight", wz), *map(str, pick)]
    h = roster.z_to_value(hz, roster.POP.height_cm)
    w = roster.z_to_value(wz, roster.POP.weight_kg)
    name = f"{h:.0f}cm/{w:.0f}kg " + "+".join(ids[2:])
    return ids, roster.make_athlete(name, h, w, ids, tags)


def plan_round(rng, tags: dict, cfg: BalanceConfig, n: int, policy: str) -> list[BoutSpec]:
    unsettled = [t for t in tags.values() if not t["balance"]["settled"]]
    if not unsettled:
        return []
    need = np.array([max(1, cfg.min_bouts - len(t["balance"]["recent"])) for t in unsettled], float)
    specs = []
    for _ in range(n):
        focus = unsettled[rng.choice(len(unsettled), p=need / need.sum())]["id"]
        sides = [test_wrestler(rng, tags, focus), test_wrestler(rng, tags)]
        if rng.random() < 0.5:
            sides.reverse()
        (ids_e, ath_e), (ids_w, ath_w) = sides
        specs.append(BoutSpec(ath_e, ath_w, policy, policy, seed=int(rng.integers(2 ** 31)),
                              meta={"east_tags": ids_e, "west_tags": ids_w, "focus": focus}))
    return specs


def record(tags: dict, tag_ids: list[str], outcome: str, cfg: BalanceConfig):
    """outcome: 'W', 'L' or 'D' for the wrestler carrying tag_ids."""
    for tid in tag_ids:
        b = tags[tid]["balance"]
        b[{"W": "wins", "L": "losses", "D": "draws"}[outcome]] += 1
        if outcome != "D":
            b["recent"] = (b["recent"] + outcome)[-cfg.window:]


def win_rate(tag: dict) -> float | None:
    r = tag["balance"]["recent"]
    return r.count("W") / len(r) if r else None


def update(tag: dict, cfg: BalanceConfig) -> str | None:
    """Judge one tag; returns a log message if anything changed."""
    b = tag["balance"]
    n = len(b["recent"])
    if n < cfg.min_bouts:
        return None
    wr = win_rate(tag)
    lo, hi = cfg.unsettle_band if b["settled"] else cfg.settle_band
    if lo <= wr <= hi:
        if b["settled"]:
            return None
        b["settled"] = True
        b["history"].append({"event": "settled", "bonus": tag["bonus"], "win_rate": round(wr, 3), "bouts": n})
        return f"{tag['id']} settled at bonus {tag['bonus']:+.3f} (win rate {wr:.2f} over {n})"
    was = "settled " if b["settled"] else ""
    b["settled"] = False
    lo_b, hi_b = tag["bonus_range"]
    new = float(np.clip(tag["bonus"] + cfg.step * (0.5 - wr), lo_b, hi_b))
    b["history"].append({"event": "adjusted", "from": tag["bonus"], "to": round(new, 4),
                         "win_rate": round(wr, 3), "bouts": n})
    msg = f"{was}{tag['id']} win rate {wr:.2f} over {n}: bonus {tag['bonus']:+.3f} -> {new:+.3f}"
    if new in (lo_b, hi_b):
        msg += " (at its limit)"
    tag["bonus"] = round(new, 4)
    b["recent"] = ""
    return msg


def status_table(tags: dict) -> str:
    rows = [f"{'tag':<20} {'kind':<8} {'bonus':>7} {'recent':>7} {'win%':>6} {'W-L-D (lifetime)':>18}  state"]
    for t in tags.values():
        b = t["balance"]
        wr = win_rate(t)
        rows.append(f"{t['id']:<20} {t['kind']:<8} {t['bonus']:+7.3f} {len(b['recent']):>7} "
                    f"{'' if wr is None else f'{100 * wr:5.1f}':>6} "
                    f"{b['wins']:>6}-{b['losses']}-{b['draws']:<6}  {'settled' if b['settled'] else 'unsettled'}")
    return "\n".join(rows)
