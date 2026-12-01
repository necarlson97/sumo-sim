"""Bout highlights: the few most remarkable bouts of each self-play round, kept for review.

Between chunks the sumo rung plays bouts that already record a full replay (sumo/bout.py
always records: the measurements need it): the generation match (candidate against the
champion, and against older champions) and the Tag Tinkerer round (random tagged bodies,
the latest policy). For a round, the ladder has every bout's replay written to a scratch
folder, then `save_round` keeps the top `KEEP` of each category, moves those into the
round's folder and deletes the rest. One bout topping several categories is one file.

Layout: runs/highlights/<run>/round_NNN_genGGG[_crowned]/
  <source>_<n>.json     a kept replay; its meta "note" lists its categories and ranks
                        (the replay grid shows it), meta "highlight" the same as data
  index.json            every category's top KEEP: value, file (None once evicted), and
                        each file's categories, best rank and bytes; "kimarite_counts", every
                        winning technique of the round's bouts (kept or not); "quantiles", each
                        category's spread over all of them; "event_counts", fouls and draws

Budget: all of runs/highlights is capped at `CAP_GB` (prune). Over it, the file whose best
rank in any category is worst goes first (a #6 before a #5); among equals, from the round
holding the most bytes, so rounds thin evenly and stay comparable; then the bigger file.
An evicted file stays in its round's index (value, rank), so rankings can still be compared
across every round.

Categories (CATEGORIES; a bout's values come from `features`, worked out in the bout's
worker from the replay data and its measurements, sumo/measure.py):
  longest / shortest   decided bouts by length
  thud                 hardest ground impact (smacking N)
  tachiai              hardest blow within TACHIAI_WINDOW s of the first contact
  hand_smack           hardest hand strike landed (smacking N)
  kick                 hardest blow landed with a foot or shin (N)
  head_jolt            hardest head jolt (m/s^2)
  joint_energy         energy taken past joints' ends of range, both sides (J)
  blows                blows taken, both sides (count)
  foot_plow            hardest foot slide (body weights x m/s)
  belt_hold            longest single hold on the belt (s)
  grip_changes         holds made, both sides (count)
  drain                stamina drained per second, both sides
  photo_finish         the winner nearest to losing at the end (feet to the edge, knee /
                       elbow / head to the clay; both down at once tops it)
  edge_escape          the winner's closest approach to the edge before the last EDGE_LATE s
  lift                 longest time a wrestler had both feet off the clay (s)
  flown_out            how far past the bales the loser's pelvis ended up (m)
  ground_covered       both pelvises' path length (m)
  control_flips        how often the one nearer the centre changed (FLIP_HYST hysteresis)
  fouls                hansoku bouts, by the foul's smacking force
  draws                time-ups and both-down (both-down first)
  throwback            the candidate losing to an older champion, by generations between
  david_goliath        the lighter wrestler winning, by the loser's mass / the winner's
  oddest               furthest from the round's average over every feature (z-scores)
  kimarite_<name>      every winning technique seen: its most eventful bouts (mean
                       percentile over the features)

`roles(data, head)` says which wrestler a category is about (its subject: who hit, who fell,
who was lifted, ...), for the post-bout interviews (sumo/interview.py).
"""
from __future__ import annotations

import glob
import json
import os
import shutil

import numpy as np

KEEP = 6                  # bouts kept per category per round
CAP_GB = 30.0             # all of runs/highlights
ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runs", "highlights")

TACHIAI_WINDOW = 0.4      # s from the first contact
EDGE_LATE = 1.0           # s: edge_escape ignores the bout's last second (photo_finish's)
PHOTO_LATE = 0.3          # s: photo_finish looks at the last 0.3 s
FOOT_UP = 0.15            # m: a foot body's origin this high is off the clay (resting ~0.08)
DOWN_CLEAR = 0.08         # m: a knee / elbow / head origin this high is about to touch
FLIP_HYST = 0.15          # m: control_flips' hysteresis on the pelvises' radius difference
KICK_PARTS = ("foot_l", "foot_r", "shin_l", "shin_r")

# category -> (feature key, unit format for the note); kimarite_* and oddest are made per round
CATEGORIES = {
    "longest": ("longest", "{:.1f} s"),
    "shortest": ("shortest", "{:.1f} s"),
    "thud": ("thud", "{:.0f} N"),
    "tachiai": ("tachiai", "{:.0f} N"),
    "hand_smack": ("hand_smack", "{:.0f} N"),
    "kick": ("kick", "{:.0f} N"),
    "head_jolt": ("head_jolt", "{:.0f} m/s2"),
    "joint_energy": ("joint_energy", "{:.1f} J"),
    "blows": ("blows", "{:.0f}"),
    "foot_plow": ("foot_plow", "{:.2f}"),
    "belt_hold": ("belt_hold", "{:.1f} s"),
    "grip_changes": ("grip_changes", "{:.0f}"),
    "drain": ("drain", "{:.1e}/s"),
    "photo_finish": ("photo_finish", "{:+.2f} m"),
    "edge_escape": ("edge_escape", "{:+.2f} m"),
    "lift": ("lift", "{:.2f} s"),
    "flown_out": ("flown_out", "{:.2f} m"),
    "ground_covered": ("ground_covered", "{:.1f} m"),
    "control_flips": ("control_flips", "{:.0f}"),
    "fouls": ("fouls", "{:.0f} N"),
    "draws": ("draws", "{:.0f}"),
    "throwback": ("throwback", "{:.0f} gens"),
    "david_goliath": ("david_goliath", "x{:.2f}"),
}
# features the round's oddest / most eventful are worked out over (log1p: heavy tails)
SPREAD = ("t_end", "thud", "tachiai", "hand_smack", "kick", "head_jolt", "joint_energy", "blows", "foot_plow",
          "belt_hold", "grip_changes", "drain", "lift", "flown_out", "ground_covered", "control_flips")
STRIP = {"longest", "shortest", "photo_finish", "edge_escape", "fouls", "draws", "throwback", "david_goliath"}


# ---------------------------------------------------------------------- per bout (in the worker)
def _peak(rows, key, where=lambda r: True):
    vals = [float(r[key]) for r in rows if where(r)]
    return max(vals) if vals else 0.0


def _longest_run(mask: np.ndarray, dt: float) -> float:
    best = cur = 0
    for m in mask:
        cur = cur + 1 if m else 0
        best = max(best, cur)
    return best * dt


def features(data: dict, head: dict, winner: int | None, how: str, drain=(0.0, 0.0), masses=(0.0, 0.0)) -> dict:
    """A bout's highlight values from its replay data and measurements (all floats;
    None where a category doesn't apply). Small: it travels back from the worker."""
    ws = head.get("wrestlers", [])
    t_end = float(head.get("t_end") or data["result"]["t"])
    allw = lambda key: [r for w in ws for r in w.get(key, [])]
    impacts = allw("impacts")
    f = {"t_end": t_end, "winner": winner, "how": how, "mass": [round(float(m), 1) for m in masses]}
    decided = winner is not None
    f["longest"] = t_end if decided else None
    f["shortest"] = -t_end if decided else None
    f["thud"] = _peak(allw("thuds"), "smack")
    if impacts:
        t0 = min(float(r["t"]) for r in impacts)
        f["tachiai"] = _peak(impacts, "peak", lambda r: float(r["t"]) <= t0 + TACHIAI_WINDOW)
    else:
        f["tachiai"] = 0.0
    # (strike rows recorded before "smack" have only "peak")
    f["hand_smack"] = _peak([dict(r, smack=r.get("smack", r.get("peak", 0.0))) for r in allw("strikes")], "smack")
    f["kick"] = _peak(impacts, "peak", lambda r: r.get("with") in KICK_PARTS)
    f["head_jolt"] = _peak(allw("head"), "lin")
    f["joint_energy"] = round(sum(float(r["energy"]) for r in allw("limit")), 2)
    f["blows"] = float(len(impacts))
    f["foot_plow"] = _peak(allw("slides"), "peak")
    f["belt_hold"] = _peak([dict(r, d=float(r["t1"]) - float(r["t0"])) for r in allw("grips") if r.get("on") == "belt"], "d")
    f["grip_changes"] = float(len(allw("grips")))
    f["drain"] = float(sum(drain))
    f["fouls"] = float(data["meta"].get("finish", {}).get("smack", 0.0)) if how == "kinjite" else None
    f["draws"] = ((1000.0 if how == "both" else 0.0) + len(impacts)) if not decided else None
    f["david_goliath"] = (masses[1 - winner] / masses[winner]
                          if decided and masses[winner] > 0 and masses[1 - winner] > masses[winner] else None)

    # from the frames: body origins (Godot axes, y up; the ring's centre at the origin)
    frames = data.get("frames") or []
    names = data.get("bodies") or []
    if not frames or not names:
        return f
    idx = {n: k for k, n in enumerate(names)}
    t = np.array([fr["t"] for fr in frames])
    keep = t <= t_end + 1e-6
    P = np.array([fr["p"] for fr in frames])[keep]
    t = t[keep]
    dt = float(data.get("dt", 0.02))
    R = float(data.get("ring_radius", 2.275))
    pre = ("a_", "b_")
    horiz = lambda k: np.hypot(P[:, k, 0], P[:, k, 2])
    pelvis = [idx[p + "pelvis"] for p in pre]
    feet = [[idx[p + "foot_l"], idx[p + "foot_r"]] for p in pre]
    # lift: both feet off the clay
    f["lift"] = max(_longest_run((P[:, a, 1] > FOOT_UP) & (P[:, b, 1] > FOOT_UP), dt) for a, b in feet)
    # ground covered
    step = np.hypot(np.diff(P[:, pelvis, 0], axis=0), np.diff(P[:, pelvis, 2], axis=0))
    f["ground_covered"] = round(float(step.sum()), 2)
    # control flips: who is nearer the centre, with hysteresis
    diff = horiz(pelvis[0]) - horiz(pelvis[1])
    state, flips = 0, 0
    for d in diff:
        s = 1 if d > FLIP_HYST else -1 if d < -FLIP_HYST else 0
        if s and state and s != state:
            flips += 1
        if s:
            state = s
    f["control_flips"] = float(flips)
    if decided:
        w, l = winner, 1 - winner
        edge = R - np.maximum(horiz(feet[w][0]), horiz(feet[w][1]))      # winner's feet to the edge (m)
        early = t < t_end - EDGE_LATE
        f["edge_escape"] = -float(edge[early].min()) if early.any() else None
        late = t >= t_end - PHOTO_LATE
        low = [idx[pre[w] + n] for n in ("shin_l", "shin_r", "forearm_l", "forearm_r", "head")]
        down = P[late][:, low, 1].min() - DOWN_CLEAR
        f["photo_finish"] = -float(min(down, edge[late].min()))
        f["flown_out"] = float(horiz(pelvis[l]).max() - R)
        if f["flown_out"] <= 0:
            f["flown_out"] = None
    else:
        f["edge_escape"] = f["flown_out"] = None
        f["photo_finish"] = 1.0 if how == "both" else None
    return f


ROLE_CATS = ("tachiai", "thud", "hand_smack", "kick", "blows", "foot_plow", "belt_hold", "drain", "lift")
ROLE_TIE = 0.15           # blows / drain: sides within this share of each other have no subject


def roles(data: dict, head: dict) -> dict:
    """{category: side (0 / 1, the replay's wrestler order) or None} for ROLE_CATS: which
    wrestler the category's value is about, its "subject". Who did it for tachiai (the
    hardest blow in its window), hand_smack (the hardest strike), kick, belt_hold (the
    longest belt hold); who it happened to for thud (hit the clay), foot_plow (the foot
    that slid), blows (took more), drain (drained more), lift (both feet off the clay).
    None: nothing happened, a near tie, or not recorded. From the replay and its
    measurements alone (sumo/measure.py), so it works on any replay, kept or not."""
    ws = head.get("wrestlers", [])
    out = {c: None for c in ROLE_CATS}
    if len(ws) != 2:
        return out
    t_end = float(head.get("t_end") or data.get("result", {}).get("t") or 1e9)

    def top(rows):          # [(value, side)] -> side of the largest, None if none above 0
        rows = [r for r in rows if r[0] > 0]
        return max(rows)[1] if rows else None

    impacts = [(r, i) for i, w in enumerate(ws) for r in w.get("impacts", [])]   # i: the struck one
    if impacts:
        t0 = min(float(r["t"]) for r, _ in impacts)
        out["tachiai"] = top([(float(r["peak"]), int(r["by"])) for r, _ in impacts
                              if float(r["t"]) <= t0 + TACHIAI_WINDOW and r.get("by") is not None])
        out["kick"] = top([(float(r["peak"]), int(r["by"])) for r, _ in impacts
                           if r.get("with") in KICK_PARTS and r.get("by") is not None])
    out["hand_smack"] = top([(float(r.get("smack", r.get("peak", 0.0))), i)
                             for i, w in enumerate(ws) for r in w.get("strikes", [])])
    out["thud"] = top([(float(r["smack"]), i) for i, w in enumerate(ws) for r in w.get("thuds", [])])
    out["foot_plow"] = top([(float(r["peak"]), i) for i, w in enumerate(ws) for r in w.get("slides", [])])
    out["belt_hold"] = top([(float(r["t1"]) - float(r["t0"]), i) for i, w in enumerate(ws)
                            for r in w.get("grips", []) if r.get("on") == "belt"])

    def lead(v):            # the side with clearly more, else None
        hi = max(v)
        if hi <= 0 or (hi - min(v)) < ROLE_TIE * hi:
            return None
        return int(np.argmax(v))

    out["blows"] = lead([len(w.get("impacts", [])) for w in ws])
    faces = data.get("faces") or []
    if len(faces) == 2 and all(f.get("stamina") for f in faces):
        dt = float(data.get("dt", 0.02))
        drop = []
        for f in faces:
            s = f["stamina"][:max(1, int(t_end / dt) + 1)]
            drop.append(float(s[0]) - float(min(s)))
        out["drain"] = lead(drop)
    frames = data.get("frames") or []
    names = data.get("bodies") or []
    if frames and names:
        idx = {n: k for k, n in enumerate(names)}
        keep = [fr for fr in frames if fr["t"] <= t_end + 1e-6]
        try:
            P = np.array([fr["p"] for fr in keep])
            dt = float(data.get("dt", 0.02))
            lift = [_longest_run((P[:, idx[p + "foot_l"], 1] > FOOT_UP) & (P[:, idx[p + "foot_r"], 1] > FOOT_UP), dt)
                    for p in ("a_", "b_")]
            out["lift"] = top([(v, i) for i, v in enumerate(lift)])
        except (KeyError, IndexError, ValueError):
            pass
    return out


# ---------------------------------------------------------------------- per round (in the ladder)
def _rank(vals: list[float]) -> np.ndarray:
    """Percentile of each value among them (0..1)."""
    v = np.asarray(vals, float)
    if len(v) < 2:
        return np.full(len(v), 0.5)
    order = v.argsort().argsort()
    return order / (len(v) - 1)


def pick(bouts: list[dict], keep: int = KEEP) -> dict[str, list[tuple[float, int]]]:
    """{category: [(value, bout index), ...] best first} for a round's bouts
    (each a dict with "f", its features, and "source")."""
    out = {}
    for cat, (key, _) in CATEGORIES.items():
        vals = [(b["f"].get(key), i) for i, b in enumerate(bouts)]
        if cat == "throwback":
            vals = [(b.get("throwback"), i) for i, b in enumerate(bouts)]
        vals = [(float(v), i) for v, i in vals if v is not None and (v > 0 or cat in STRIP)]
        vals.sort(key=lambda x: -x[0])
        if vals:
            out[cat] = vals[:keep]
    n = len(bouts)
    if n >= 2:
        X = np.array([[np.log1p(max(0.0, float(b["f"].get(k) or 0.0))) for k in SPREAD] for b in bouts])
        sd = X.std(axis=0)
        sd[sd == 0] = 1.0
        z = (X - X.mean(axis=0)) / sd
        odd = np.sqrt((z ** 2).mean(axis=1))
        out["oddest"] = sorted(((float(odd[i]), i) for i in range(n)), key=lambda x: -x[0])[:keep]
        pct = np.mean([_rank(X[:, j]) for j in range(X.shape[1])], axis=0)
    else:
        pct = np.zeros(n)
    by_k = {}
    for i, b in enumerate(bouts):
        k = b.get("kimarite")
        if k and b["f"].get("winner") is not None:
            by_k.setdefault(k, []).append((float(pct[i]), i))
    for k, vals in by_k.items():
        out[f"kimarite_{k}"] = sorted(vals, key=lambda x: -x[0])[:keep]
    return out


QUANTILES = (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.975, 0.99, 1.0)


def quantiles(bouts: list[dict]) -> dict:
    """{category: {"n": bouts it applied to, "q": [[share, value], ...]}} of each category's
    value (as ranked: higher is more remarkable) over a round's bouts, finer in the top tail."""
    out = {}
    for cat, (key, _) in CATEGORIES.items():
        v = np.array([float(b["f"][key]) for b in bouts if b["f"].get(key) is not None], float)
        if len(v):
            out[cat] = {"n": int(len(v)), "q": [[p, round(float(x), 4)] for p, x in zip(QUANTILES, np.quantile(v, QUANTILES))]}
    return out


def _fmt(cat: str, v: float) -> str:
    if cat in CATEGORIES:
        v = -v if cat in ("shortest", "edge_escape", "photo_finish") else v
        return CATEGORIES[cat][1].format(v)
    if cat == "oddest":
        return f"z {v:.2f}"
    return f"{100 * v:.0f}% eventful"


def round_dir(run: str, rnd: int, gen: int, crowned: bool, root: str = ROOT) -> str:
    return os.path.join(root, run, f"round_{rnd:03d}_gen{gen:03d}" + ("_crowned" if crowned else ""))


def save_round(bouts: list[dict], out_dir: str, info: dict, keep: int = KEEP, cap_gb: float | None = CAP_GB,
               root: str = ROOT) -> list[str]:
    """Keep a round's highlights. `bouts`: dicts with "path" (the scratch replay),
    "source", "n", "f" (features), "kimarite", optional "throwback". Moves the keepers
    to `out_dir`, deletes every other scratch replay, writes index.json, then prunes the
    whole of `root` to `cap_gb`. Returns log lines."""
    from .measure import write_with_head
    bouts = [b for b in bouts if b.get("path") and os.path.exists(b["path"])]
    picks = pick(bouts, keep)
    cats_of: dict[int, dict[str, int]] = {}
    for cat, vals in picks.items():
        for r, (_, i) in enumerate(vals, 1):
            cats_of.setdefault(i, {})[cat] = r
    shutil.rmtree(out_dir, ignore_errors=True)       # a round redone after a stop starts clean
    os.makedirs(out_dir, exist_ok=True)
    files = {}
    for i, cats in cats_of.items():
        b = bouts[i]
        name = f"{b['source']}_{b['n']:04d}.json"
        with open(b["path"], encoding="utf-8") as fh:
            data = json.load(fh)
        head = data.pop("head", None)
        order = sorted(cats.items(), key=lambda c: c[1])
        vals = {cat: v for cat, vl in picks.items() for v, j in vl if j == i}
        note = f"round {info.get('round')}: " + ", ".join(f"{c} #{r} ({_fmt(c, vals[c])})" for c, r in order)
        data.setdefault("meta", {})
        data["meta"]["note"] = note
        data["meta"]["highlight"] = {"round": info.get("round"), "run": info.get("run"), "source": b["source"],
                                     "cats": cats}
        dest = os.path.join(out_dir, name)
        write_with_head(data, dest, head)
        files[name] = {"bytes": os.path.getsize(dest), "cats": cats, "best": min(cats.values()),
                       "note": note, "kimarite": b.get("kimarite"), "t_end": b["f"].get("t_end")}
    names = {i: f"{bouts[i]['source']}_{bouts[i]['n']:04d}.json" for i in cats_of}
    index = {**info, "keep": keep, "bouts": len(bouts),
             "sources": {s: sum(b["source"] == s for b in bouts) for s in {b["source"] for b in bouts}},
             # every decided bout's winning technique, kept or not (sumo/interview.py: rarity)
             "kimarite_counts": {k: sum(b.get("kimarite") == k for b in bouts)
                                 for k in sorted({b.get("kimarite") for b in bouts} - {None})},
             # every category's spread over all the round's bouts, and how often fouls and draws
             # happened (sumo/interview.py: how rare a bout's values are)
             "quantiles": quantiles(bouts),
             "event_counts": {"bouts": len(bouts),
                              "fouls": sum(b["f"].get("fouls") is not None for b in bouts),
                              "draws": sum(b["f"].get("draws") is not None for b in bouts)},
             "categories": {cat: [{"rank": r, "value": round(v, 4), "file": names[i]}
                                  for r, (v, i) in enumerate(vals, 1)] for cat, vals in picks.items()},
             "files": files}
    with open(os.path.join(out_dir, "index.json"), "w") as fh:
        json.dump(index, fh, indent=1)
    for b in bouts:
        try:
            os.remove(b["path"])
        except OSError:
            pass
    mb = sum(v["bytes"] for v in files.values()) / 1e6
    lines = [f"highlights: {len(files)} bouts from {len(bouts)} in {len(picks)} categories, {mb:.0f} MB -> "
             f"{os.path.relpath(out_dir, os.path.dirname(root))}"]
    if cap_gb is not None:
        lines += prune(cap_gb, root)
    return lines


def rounds(root: str = ROOT) -> list[str]:
    """Every round folder (with an index) under root."""
    return sorted(os.path.dirname(p) for p in glob.glob(os.path.join(root, "*", "round_*", "index.json")))


def usage(root: str = ROOT) -> int:
    return sum(os.path.getsize(p) for p in glob.glob(os.path.join(root, "*", "round_*", "*.json")))


def prune(cap_gb: float = CAP_GB, root: str = ROOT) -> list[str]:
    """Evict the least remarkable highlight files until root is under cap_gb (module doc)."""
    cap = cap_gb * 1e9
    idx = {}
    for d in rounds(root):
        with open(os.path.join(d, "index.json"), encoding="utf-8") as fh:
            idx[d] = json.load(fh)
    live = [(d, name, v) for d, ix in idx.items() for name, v in ix["files"].items()
            if os.path.exists(os.path.join(d, name))]
    held = {d: sum(v["bytes"] for dd, _, v in live if dd == d) for d in idx}
    total = sum(v["bytes"] for _, _, v in live) + sum(
        os.path.getsize(os.path.join(d, "index.json")) for d in idx)
    gone, freed, touched = 0, 0, set()
    while total > cap and live:
        live.sort(key=lambda x: (x[2]["best"], held[x[0]], x[2]["bytes"]))
        d, name, v = live.pop()
        os.remove(os.path.join(d, name))
        held[d] -= v["bytes"]
        total -= v["bytes"]
        freed += v["bytes"]
        gone += 1
        idx[d]["files"][name]["evicted"] = True
        for cat in v["cats"]:
            for row in idx[d]["categories"].get(cat, []):
                if row["file"] == name:
                    row["file"] = None
        touched.add(d)
    for d in touched:
        with open(os.path.join(d, "index.json"), "w") as fh:
            json.dump(idx[d], fh, indent=1)
    if gone:
        return [f"highlights: over {cap_gb:g} GB, evicted {gone} files ({freed / 1e9:.2f} GB) from {len(touched)} rounds"]
    return []


def scratch_dir(root: str = ROOT) -> str:
    """A fresh scratch folder for a round's replays (any leftovers from a stopped round go)."""
    d = os.path.join(root, "_scratch")
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d, exist_ok=True)
    return d
