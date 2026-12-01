"""Post-bout interviews: one wrestler, one bout, one line.

Given a wrestler, a bout's replay, the reason it was highlighted (sumo/highlights.py
categories) and a venue, `build` works out the situation and writes `interview.json`
for godot_viewer/interview.tscn, with the line's audio (bebebese babble) beside it.

Situation (`situation`):
  outcome    "win" / "loss" (the replay meta's winner; "draw" for a time-up or both down)
  role       for the reasons in ROLE_REASONS: "me" when the wrestler is the category's
             subject (highlights.roles: who it was about), "them" when the opponent is,
             None for a near tie or nothing recorded (the line then falls back, below)
  reason     must be INTERVIEWABLE; "kimarite_<name>" counts only for a rare technique
             (`rare_kimarite`: under KIMARITE_RARE of all decided bouts seen)

Personality (`personality_of`): each wrestler's two special traits name one of six
personalities in data/personalities.json "pairs" (made once by `assign_pairs`, from each
personality's three anchor traits, balanced; hand-edit freely). A personality also sets
the voice (semitones off the body's pitch, speaking rate), the resting mouth while not
speaking (won / lost) and the standing pose (godot_viewer/poses.gd).

Quotes: data/interviews/quotes.txt (its header has the format). Looked up by (reason,
outcome, role) then (reason, outcome) then ("any", outcome); `{opponent}` and
`{kimarite}` are filled in.

Voice pitch: PITCH_BASE Hz, down PITCH_PER_Z semitones per height z and weight z (a
bigger body, a lower voice), plus the personality's semitones, kept in PITCH_RANGE.

  python scripts/interview.py --wrestler ashen_mountain --replay F:/r.json --reason thud [--venue ID]
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import re
from pathlib import Path

from . import highlights as H

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
PERSONALITIES = DATA / "personalities.json"
QUOTES = DATA / "interviews" / "quotes.txt"
OUT = ROOT / "runs" / "interviews"

OUTCOME_REASONS = ("longest", "shortest", "fouls", "draws", "photo_finish", "edge_escape",
                   "flown_out", "ground_covered", "control_flips", "kimarite")
ROLE_REASONS = H.ROLE_CATS          # tachiai, thud, hand_smack, kick, blows, foot_plow, belt_hold, drain, lift
INTERVIEWABLE = OUTCOME_REASONS + ROLE_REASONS
KIMARITE_RARE = 0.03                # a technique under this share of decided bouts is "rare"
KIMARITE_MIN_BOUTS = 200            # fewer bouts seen than this: rare = not kihonwaza (data/kimarite.json)
PITCH_BASE = 125.0                  # Hz, a median body
PITCH_PER_Z = 1.5                   # semitones lower per height z and per weight z
PITCH_RANGE = (80.0, 200.0)
PERSONALITY_IDS = ("stoic", "showman", "submissive", "grump", "worrier", "philosopher")


# ---------------------------------------------------------------------- personalities

def _load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_personalities(path=PERSONALITIES) -> dict:
    return _load(path)


def pair_key(a: str, b: str) -> str:
    return "+".join(sorted((a, b)))


def personality_of(wrestler: dict, table: dict | None = None) -> str:
    table = table or load_personalities()
    sp = list(wrestler["tags"]["special"])
    if len(sp) >= 2:
        p = table["pairs"].get(pair_key(sp[0], sp[1]))
        if p:
            return p
    # one trait (or an unlisted pair): the first anchor match, else by id
    for t in sp:
        for pid, p in table["personalities"].items():
            if t in p["anchors"]:
                return pid
    ids = sorted(table["personalities"])
    return ids[int(hashlib.sha1(wrestler["id"].encode()).hexdigest(), 16) % len(ids)]


def assign_pairs(table: dict, specials: list[str], pinned: dict | None = None) -> dict:
    """Every unordered pair of special traits -> a personality. Both traits anchors of one
    personality: that one. One trait an anchor: that one. Both anchors of different
    personalities (or neither): whichever of the candidates has fewest pairs so far, in a
    fixed hashed order, so the six end up about even. `pinned` pairs are kept as given."""
    anchor = {t: pid for pid, p in table["personalities"].items() for t in p["anchors"]}
    ids = sorted(table["personalities"])
    pairs = sorted(pair_key(a, b) for i, a in enumerate(specials) for b in specials[i + 1:])
    out = dict(pinned or {})
    count = {pid: 0 for pid in ids}
    for v in out.values():
        count[v] += 1
    rest = []
    for k in pairs:
        if k in out:
            continue
        a, b = k.split("+")
        cands = sorted({anchor.get(a), anchor.get(b)} - {None})
        if len(cands) == 1:
            out[k] = cands[0]
            count[cands[0]] += 1
        else:
            rest.append((k, cands or ids))
    rest.sort(key=lambda x: hashlib.sha1(x[0].encode()).hexdigest())
    for k, cands in rest:
        pid = min(cands, key=lambda c: (count[c], hashlib.sha1((k + c).encode()).hexdigest()))
        out[k] = pid
        count[pid] += 1
    return dict(sorted(out.items()))


# ---------------------------------------------------------------------- quotes

def load_quotes(path=QUOTES) -> dict:
    """{(reason, outcome, role or None): {personality: text}} from quotes.txt."""
    out: dict = {}
    key = None
    with open(path, encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            s = line.strip()
            if not s or s.startswith("#") and not s.startswith("## "):
                continue
            if s.startswith("## "):
                bits = s[3:].split()
                if len(bits) not in (2, 3) or bits[1] not in ("win", "loss", "draw") or \
                        (len(bits) == 3 and bits[2] not in ("me", "them")):
                    raise ValueError(f"{path}:{n}: bad heading {s!r}")
                key = (bits[0], bits[1], bits[2] if len(bits) == 3 else None)
                out.setdefault(key, {})
                continue
            m = re.match(r"(\w+):\s*(.+)$", s)
            if not m or key is None:
                raise ValueError(f"{path}:{n}: expected 'personality: line' under a heading")
            if m.group(1) not in PERSONALITY_IDS:
                raise ValueError(f"{path}:{n}: unknown personality {m.group(1)!r}")
            out[key][m.group(1)] = m.group(2).strip()
    return out


def slots() -> list[tuple]:
    """Every (reason, outcome, role) the table should cover."""
    out = []
    for r in OUTCOME_REASONS:
        out += [(r, "draw", None)] if r == "draws" else [(r, "win", None), (r, "loss", None)]
    for r in ROLE_REASONS:
        out += [(r, o, x) for o in ("win", "loss") for x in ("me", "them")]
    return out + [("any", "win", None), ("any", "loss", None), ("any", "draw", None)]


def pick_quote(quotes: dict, reason: str, outcome: str, role: str | None, pers: str) -> tuple[str, tuple]:
    for key in ((reason, outcome, role), (reason, outcome, None), ("any", outcome, None)):
        line = quotes.get(key, {}).get(pers)
        if line:
            return line, key
    raise KeyError(f"no quote for {reason} {outcome} {role} {pers}")


def check_quotes(quotes: dict | None = None) -> list[str]:
    """Problems: missing slots, duplicate lines."""
    quotes = quotes or load_quotes()
    bad = []
    for s in slots():
        for p in PERSONALITY_IDS:
            if p not in quotes.get(s, {}):
                bad.append(f"missing {' '.join(x for x in s if x)} / {p}")
    seen: dict = {}
    for k, d in quotes.items():
        for p, line in d.items():
            norm = re.sub(r"\W+", " ", line.lower()).strip()
            if norm in seen:
                bad.append(f"duplicate: {line!r} ({seen[norm]} and {k}/{p})")
            seen[norm] = (k, p)
    return bad


# ---------------------------------------------------------------------- kimarite rarity

def kimarite_counts() -> dict[str, int]:
    """Winning techniques over every bout seen: honbasho results and highlight rounds."""
    counts: dict[str, int] = {}
    for p in glob.glob(str(DATA / "honbasho" / "basho_*.json")):
        try:
            res = _load(p)
        except (OSError, ValueError):
            continue
        for day in res.get("days", []):
            for b in day.get("bouts", []) if isinstance(day, dict) else day:
                k = b.get("kimarite") if isinstance(b, dict) else None
                if k:
                    counts[k] = counts.get(k, 0) + 1
    for p in glob.glob(os.path.join(H.ROOT, "*", "round_*", "index.json")):
        try:
            for k, n in _load(p).get("kimarite_counts", {}).items():
                counts[k] = counts.get(k, 0) + int(n)
        except (OSError, ValueError):
            continue
    return counts


def rare_kimarite(name: str, counts: dict | None = None) -> bool:
    counts = kimarite_counts() if counts is None else counts
    total = sum(counts.values())
    if total >= KIMARITE_MIN_BOUTS:
        return counts.get(name, 0) / total < KIMARITE_RARE
    info = {k["id"]: k for k in _load(DATA / "kimarite.json")["kimarite"]}
    return info.get(name, {}).get("category") != "kihonwaza"


def kimarite_english(name: str) -> str:
    info = {k["id"]: k for k in _load(DATA / "kimarite.json")["kimarite"]}
    return info.get(name, {}).get("english", name)


# ---------------------------------------------------------------------- the bout

def read_replay(path) -> tuple[dict, dict]:
    """(data, head) of a replay; the head worked out if the file has none."""
    from .measure import measure
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    head = data.pop("head", None) or measure(data)
    return data, head


def side_of(data: dict, wrestler: str) -> int:
    meta = data.get("meta", {})
    names = [f.get("name") for f in data.get("faces") or []]
    if wrestler in names:
        return names.index(wrestler)
    if meta.get("east") == wrestler:
        return 0
    if meta.get("west") == wrestler:
        return 1
    raise ValueError(f"{wrestler} is not in this bout (east {meta.get('east')}, west {meta.get('west')})")


def best_reason(data: dict, counts: dict | None = None) -> str | None:
    """The best-ranked interviewable category in the replay's meta "highlight"."""
    cats = data.get("meta", {}).get("highlight", {}).get("cats", {})
    for cat, _ in sorted(cats.items(), key=lambda c: c[1]):
        r = normal_reason(cat, data, counts)
        if r:
            return r
    return None


def normal_reason(cat: str, data: dict, counts: dict | None = None) -> str | None:
    """A highlight category as an interview reason, None if not interviewable."""
    if cat.startswith("kimarite_") or cat == "kimarite":
        k = cat[len("kimarite_"):] if cat.startswith("kimarite_") else data.get("meta", {}).get("kimarite")
        return "kimarite" if k and rare_kimarite(k, counts) else None
    return cat if cat in INTERVIEWABLE else None


def situation(data: dict, head: dict, wrestler: str, reason: str | None = None) -> dict:
    meta = data.get("meta", {})
    side = side_of(data, wrestler)
    winner = meta.get("winner")
    outcome = "draw" if winner is None else ("win" if int(winner) == side else "loss")
    counts = kimarite_counts()
    if reason is None:
        reason = best_reason(data, counts)
        if reason is None:
            raise ValueError("no interviewable highlight in the replay's meta; give --reason")
    else:
        r = normal_reason(reason, data, counts)
        if r is None:
            raise ValueError(f"{reason!r} is not interviewable (INTERVIEWABLE, or a rare kimarite_<name>)")
        reason = r
    if (reason == "draws") != (outcome == "draw"):
        raise ValueError(f"reason {reason} doesn't fit a bout that ended {outcome}")
    role = None
    if reason in ROLE_REASONS:
        subj = H.roles(data, head).get(reason)
        role = None if subj is None else ("me" if subj == side else "them")
    names = [meta.get("east"), meta.get("west")]
    return {"side": side, "outcome": outcome, "reason": reason, "role": role,
            "opponent": names[1 - side], "kimarite": meta.get("kimarite")}


# ---------------------------------------------------------------------- voice and file

def pitch_of(wrestler: dict, pers: dict) -> float:
    semis = -PITCH_PER_Z * (float(wrestler.get("height_z", 0.0)) + float(wrestler.get("weight_z", 0.0)))
    semis += float(pers.get("semitones", 0.0))
    return round(min(max(PITCH_BASE * 2 ** (semis / 12), PITCH_RANGE[0]), PITCH_RANGE[1]), 1)


def _wrestler(wid: str) -> dict:
    return _load(DATA / "wrestlers" / f"{wid}.json")


def build(wrestler: str, replay: str, reason: str | None = None, venue: str | None = None,
          out_dir: str | None = None, corner: str | None = None, quote: str | None = None) -> dict:
    """Write <out_dir>/interview.json (and the line's wav in <out_dir>/.cache); returns it."""
    from announce.voices import BebebeseVoice
    data, head = read_replay(replay)
    sit = situation(data, head, wrestler, reason)
    w = _wrestler(wrestler)
    table = load_personalities()
    pid = personality_of(w, table)
    pers = table["personalities"][pid]
    key = None
    if quote is None:
        quote, key = pick_quote(load_quotes(), sit["reason"], sit["outcome"], sit["role"], pid)
    opp = sit["opponent"]
    try:
        opp_name = _wrestler(opp)["shikona"] if opp else "my opponent"
    except OSError:
        opp_name = str(opp).replace("_", " ").title()
    text = quote.replace("{opponent}", opp_name).replace(
        "{kimarite}", kimarite_english(sit["kimarite"]).lower() if sit["kimarite"] else "that")
    out = Path(out_dir) if out_dir else OUT / f"{wrestler}_{Path(replay).stem}_{sit['reason']}"
    out.mkdir(parents=True, exist_ok=True)
    pitch = pitch_of(w, pers)
    take = BebebeseVoice(pitch, float(pers.get("rate", 1.0))).make(text.split(), out / ".cache")
    meta = data.get("meta", {})
    doc = {
        "wrestler": wrestler, "shikona": w.get("shikona", wrestler), "stable": w.get("stable"),
        "personality": pid, "personality_name": pers["name"],
        "replay": str(Path(replay).resolve()), "reason": sit["reason"], "outcome": sit["outcome"],
        "role": sit["role"], "side": sit["side"], "opponent": opp, "kimarite": sit["kimarite"],
        "quote_key": list(key) if key else None, "quote": text,
        "venue": venue if venue is not None else meta.get("venue", ""),
        "corner": corner or ("se" if sit["side"] == 0 else "sw"),
        "pose": pers.get("pose", ""), "rest_mouth": pers.get("mouth", {}).get(sit["outcome"], ""),
        "pitch": pitch, "rate": pers.get("rate", 1.0),
        "audio": str(Path(take.audio).resolve()), "duration": round(take.duration, 3),
        "words": [[round(a, 3), round(b, 3)] for a, b in take.words],
        "mouth": [[round(t, 3), s] for t, s in take.mouth],
    }
    with open(out / "interview.json", "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False)
    return doc
