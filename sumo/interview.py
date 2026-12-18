"""Post-bout interviews: one wrestler, one bout, one line.

Given a bout's replay and which side to interview (a / east by default), `build` works out
the rest: the wrestler (`wrestler_of`), the venue (`venue_for`: the bout's, else the east
wrestler's stable's hall), the reason (`choose_reason`: the most remarkable interviewable thing about
the bout, scored under "picking the reason" below; any of these can be given instead) and
the situation, then writes `interview.json` for godot_viewer/interview.tscn, with the
line's audio (bebebese babble) beside it.

Situation (`situation`):
  outcome    "win" / "loss" (the replay meta's winner; "draw" for a time-up or both down)
  role       for the reasons in ROLE_REASONS: "me" when the wrestler is the category's
             subject (highlights.roles: who it was about), "them" when the opponent is,
             None for a near tie or nothing recorded (the line then falls back, below)
  reason     INTERVIEWABLE (or "any": the fallback lines); "kimarite_<name>" counts only for
             a rare technique (`rare_kimarite`: under KIMARITE_RARE of the decided bouts
             seen, or of real sumo's, KIMARITE_PRIOR, until enough are)

Personality (`personality_of`): each wrestler's two special traits name one of six
personalities in data/personalities.json "pairs" (made once by `assign_pairs`, from each
personality's three anchor traits, balanced; hand-edit freely). A personality also sets
the voice (semitones off the body's pitch, speaking rate), the resting mouth while not
speaking (won / lost) and the standing pose (godot_viewer/poses.gd).

Quotes: data/interviews/quotes.txt (its header has the format). Looked up by (reason,
outcome, role) then (reason, outcome) then ("any", outcome); `{opponent}` and
`{kimarite}` are filled in. The announcer's question (data/interviews/questions.txt, one
per heading, written to suit all six personalities' answers) is looked up under the key the
answer was found at, voiced at ANNOUNCER_PITCH, and goes in the file's "question" whether
or not the scene shows the announcer (its --announcer=0 leaves them out).

Voice pitch: PITCH_BASE Hz, down PITCH_PER_Z semitones per height z and weight z (a
bigger body, a lower voice), plus the personality's semitones, kept in PITCH_RANGE.

  python scripts/interview.py F:/r.json [--b] [--reason thud] [--venue ID] [--explain]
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
QUESTIONS = DATA / "interviews" / "questions.txt"
ANNOUNCER_PITCH = 190.0             # Hz: the announcer's bebebese (announce/voices.py's default)
OUT = ROOT / "runs" / "interviews"

OUTCOME_REASONS = ("longest", "shortest", "fouls", "draws", "photo_finish", "edge_escape",
                   "flown_out", "ground_covered", "control_flips", "kimarite")
ROLE_REASONS = H.ROLE_CATS          # tachiai, thud, hand_smack, kick, blows, foot_plow, belt_hold, drain, lift
INTERVIEWABLE = OUTCOME_REASONS + ROLE_REASONS
KIMARITE_RARE = 0.03                # a technique under this share of decided bouts is "rare"
KIMARITE_MIN_BOUTS = 200            # fewer bouts seen than this: shares from KIMARITE_PRIOR
# Until the sim has shown enough bouts: rough shares of makuuchi wins by technique in real
# sumo (approximate, from memory of published tallies); anything unlisted KIMARITE_PRIOR_REST.
KIMARITE_PRIOR = {"yorikiri": 0.29, "oshidashi": 0.25, "hatakikomi": 0.07, "hikiotoshi": 0.05,
                  "tsukiotoshi": 0.045, "uwatenage": 0.04, "yoritaoshi": 0.03, "oshitaoshi": 0.03,
                  "tsukidashi": 0.025, "shitatenage": 0.02, "sukuinage": 0.02, "kotenage": 0.015,
                  "katasukashi": 0.01, "uwatedashinage": 0.01}
KIMARITE_PRIOR_REST = 0.005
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
    if wrestler.get("personality"):         # a prior wrestler's, given outright (no traits)
        return wrestler["personality"]
    table = table or load_personalities()
    sp = list(wrestler.get("tags", {}).get("special", []))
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


def load_questions(path=QUESTIONS) -> dict:
    """{(reason, outcome, role or None): question} from questions.txt (quotes.txt's headings,
    one "ask:" line each)."""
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
                continue
            m = re.match(r"ask:\s*(.+)$", s)
            if not m or key is None:
                raise ValueError(f"{path}:{n}: expected 'ask: question' under a heading")
            out[key] = m.group(1).strip()
    return out


def pick_question(questions: dict, key: tuple) -> tuple[str, tuple]:
    """The question for the answer found at `key`, along the answers' fallback chain."""
    reason, outcome, role = key
    for k in ((reason, outcome, role), (reason, outcome, None), ("any", outcome, None)):
        if k in questions:
            return questions[k], k
    raise KeyError(f"no question for {key}")


def check_questions(questions: dict | None = None) -> list[str]:
    """Problems: slots with no question, repeated questions."""
    questions = questions or load_questions()
    bad = [f"no question for {' '.join(x for x in s if x)}" for s in slots() if s not in questions]
    seen: dict = {}
    for k, q in questions.items():
        norm = re.sub(r"\W+", " ", q.lower()).strip()
        if norm in seen:
            bad.append(f"repeated question: {q!r} ({seen[norm]} and {k})")
        seen[norm] = k
    return bad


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


def kimarite_share(name: str, counts: dict | None = None) -> tuple[float, str]:
    """(share of decided bouts won by `name`, where from): the sim's bouts once
    KIMARITE_MIN_BOUTS are seen, else KIMARITE_PRIOR."""
    counts = kimarite_counts() if counts is None else counts
    total = sum(counts.values())
    if total >= KIMARITE_MIN_BOUTS:
        return counts.get(name, 0) / total, f"share of {total} bouts"
    return KIMARITE_PRIOR.get(name, KIMARITE_PRIOR_REST), "real-sumo prior"


def rare_kimarite(name: str, counts: dict | None = None) -> bool:
    return kimarite_share(name, counts)[0] < KIMARITE_RARE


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


def wrestler_of(data: dict, side: int) -> str:
    """The id of the replay's wrestler on `side` (0: a_ / east, 1: b_ / west)."""
    faces = data.get("faces") or []
    if side < len(faces) and faces[side].get("name"):
        return str(faces[side]["name"])
    w = data.get("meta", {}).get(("east", "west")[side])
    if not w:
        raise ValueError(f"the replay doesn't name its {'ab'[side]} wrestler (faces / meta east, west)")
    return str(w)


def venue_for(data: dict) -> str:
    """The bout's venue (meta "venue"), else the east (a) wrestler's stable's hall if it has
    one (godot_viewer/venues/<stable>.tscn; the same for both sides), else "" (bare dohyo)."""
    v = data.get("meta", {}).get("venue")
    if v:
        return str(v)
    try:
        st = _wrestler(wrestler_of(data, 0)).get("stable")
    except (OSError, ValueError):
        st = None
    if st and (ROOT / "godot_viewer" / "venues" / f"{st}.tscn").exists():
        return str(st)
    return ""


# ---------------------------------------------------------------------- picking the reason
#
# A bout's value in every interviewable category (highlights.features, the numbers the
# highlight picker ranks) is scored on one scale, "how rare": -log10 of the share of bouts
# at least that remarkable, so 1 is a 1-in-10 bout and 2 a 1-in-100. Where the highlight
# rounds have pooled RARITY_MIN_BOUTS bouts the category applied to (their index.json
# "quantiles"), the share is read off that pool; until then a rough guess, ROUGH: a value
# typical of a bout (scored 0.3, about the median) and a notable one (scored 1), linear
# between. Fouls, draws and rare kimarite score by how often they happen (index
# "event_counts", kimarite_share), else the guesses FIXED / KIMARITE_PRIOR. A role reason with no
# clear subject scores TIE_FACTOR of that. A replay kept as a highlight (meta "highlight")
# is interviewed about its best-ranked interviewable category instead.

RARITY_MIN_BOUTS = 300
ROUGH = {                           # category: (typical, notable), in highlights.features' units
    "longest": (6.0, 20.0),         # s
    "shortest": (-5.0, -1.5),       # -s
    "tachiai": (2000.0, 8000.0),    # N, the hardest blow in the charge
    "thud": (2000.0, 8000.0),       # N smacking
    "hand_smack": (300.0, 1500.0),  # N smacking
    "kick": (300.0, 2000.0),        # N
    "blows": (4.0, 16.0),           # count
    "foot_plow": (0.3, 1.2),        # body weights x m/s
    "belt_hold": (1.0, 6.0),        # s
    "drain": (0.1, 0.6),            # body stamina drained per s, both sides (bout_features "drain_rough")
    "photo_finish": (-0.8, -0.05),  # m: minus the winner's margin at the end
    "edge_escape": (-1.0, -0.1),    # m: minus the winner's closest approach to the edge
    "lift": (0.1, 0.6),             # s off the clay
    "flown_out": (0.1, 0.8),        # m past the bales
    "ground_covered": (4.0, 15.0),  # m
    "control_flips": (1.0, 5.0),    # count
}
FIXED = {"fouls": 2.0, "draws": 1.5}    # rough scores for events
TIE_FACTOR = 0.5


def bout_features(data: dict, head: dict) -> dict:
    """highlights.features for a replay. Its "drain" is meta "drain" (muscle effort drained per
    s, as the highlight pool has it; sumo/bout.py writes it), None without; "drain_rough" is
    the body stamina drained per s from the frames, both sides (ROUGH's units)."""
    meta = data.get("meta", {})
    winner = meta.get("winner")
    t_end = float(head.get("t_end") or data.get("result", {}).get("t") or 0.0)
    dt = float(data.get("dt", 0.02))
    rough = 0.0
    for fc in data.get("faces") or []:
        st = (fc.get("stamina") or [1.0])[:max(1, int(t_end / dt) + 1)]
        rough += (float(st[0]) - float(min(st))) / max(t_end, dt)
    drain = meta.get("drain")
    f = H.features(data, head, None if winner is None else int(winner), str(meta.get("how") or ""),
                   tuple(drain) if drain else (0.0, 0.0), (0.0, 0.0))
    f["drain"] = f["drain"] if drain else None
    f["drain_rough"] = round(rough, 5)
    return f


def rarity_pool() -> dict:
    """Every highlight round's quantiles and event counts:
    {"q": {cat: [(n, [[share, value], ...]), ...]}, "events": {"bouts", "fouls", "draws"}}."""
    pool = {"q": {}, "events": {"bouts": 0, "fouls": 0, "draws": 0}}
    for p in glob.glob(os.path.join(H.ROOT, "*", "round_*", "index.json")):
        try:
            ix = _load(p)
        except (OSError, ValueError):
            continue
        for cat, d in ix.get("quantiles", {}).items():
            pool["q"].setdefault(cat, []).append((int(d["n"]), d["q"]))
        for k, n in ix.get("event_counts", {}).items():
            pool["events"][k] = pool["events"].get(k, 0) + int(n)
    return pool


def _share_above(rounds: list, v: float) -> tuple[float, int]:
    """(share of the pooled bouts at least as remarkable as v, bouts pooled)."""
    import numpy as np
    n_all = sum(n for n, _ in rounds)
    below = 0.0
    for n, q in rounds:
        below += n * float(np.interp(v, [float(b) for _, b in q], [float(a) for a, _ in q], left=0.0, right=1.0))
    return max(1.0 - below / max(n_all, 1), 0.5 / max(n_all, 1)), n_all


def _rarity(share: float) -> float:
    import math
    return -math.log10(min(max(share, 1e-6), 1.0))


def score_reasons(data: dict, head: dict, side: int, pool: dict | None = None,
                  counts: dict | None = None) -> list[dict]:
    """Every interviewable reason that applies to this bout, scored (above), best first:
    {reason, value, score, source ("pool N", "rough", "fixed", ...), role}."""
    pool = rarity_pool() if pool is None else pool
    counts = kimarite_counts() if counts is None else counts
    meta = data.get("meta", {})
    f = bout_features(data, head)
    roles = H.roles(data, head)
    out = []
    for reason in INTERVIEWABLE:
        if reason == "kimarite":
            k = meta.get("kimarite")
            if meta.get("winner") is None or not k or not rare_kimarite(k, counts):
                continue
            share, src = kimarite_share(k, counts)
            score = _rarity(share)
            out.append({"reason": reason, "value": k, "score": round(score, 3), "source": src, "role": None})
            continue
        v = f.get(reason)
        rounds = pool["q"].get(reason, [])
        pooled = v is not None and sum(n for n, _ in rounds) >= RARITY_MIN_BOUTS
        if reason == "drain" and not pooled:
            v = f.get("drain_rough")
        if v is None or (v <= 0 and reason not in H.STRIP):
            continue
        ev = pool["events"]
        if reason in FIXED:
            if ev.get("bouts", 0) >= RARITY_MIN_BOUTS:
                score, src = _rarity(ev.get(reason, 0) / ev["bouts"]), f"events of {ev['bouts']}"
            else:
                score, src = FIXED[reason], "fixed"
        else:
            if pooled:
                share, n = _share_above(rounds, float(v))
                score, src = _rarity(share), f"pool {n}"
            else:
                lo, hi = ROUGH[reason]
                score, src = max(0.0, 0.3 + 0.7 * (float(v) - lo) / (hi - lo)), "rough"
        role = None
        if reason in ROLE_REASONS:
            subj = roles.get(reason)
            role = None if subj is None else ("me" if subj == side else "them")
            if role is None:
                score *= TIE_FACTOR
                src += ", no clear subject"
        out.append({"reason": reason, "value": round(float(v), 4), "score": round(score, 3), "source": src,
                    "role": role})
    out.sort(key=lambda r: -r["score"])
    return out


def kept_reason(data: dict, counts: dict | None = None) -> str | None:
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


def choose_reason(data: dict, head: dict, side: int) -> tuple[str, str, list[dict]]:
    """(reason, why, scores): the kept highlight's best-ranked interviewable category, else
    the best-scored one, else "any" (nothing stood out: the fallback lines)."""
    counts = kimarite_counts()
    scores = score_reasons(data, head, side, counts=counts)
    kept = kept_reason(data, counts)
    if kept:
        return kept, "the kept highlight's best rank", scores
    if scores:
        top = scores[0]
        return top["reason"], f"highest score {top['score']:.2f} ({top['source']})", scores
    return "any", "nothing interviewable stood out", scores


def situation(data: dict, head: dict, side: int, reason: str | None = None) -> dict:
    meta = data.get("meta", {})
    winner = meta.get("winner")
    outcome = "draw" if winner is None else ("win" if int(winner) == side else "loss")
    why, scores = "given", []
    if reason is None:
        reason, why, scores = choose_reason(data, head, side)
    elif reason != "any":
        r = normal_reason(reason, data)
        if r is None:
            raise ValueError(f"{reason!r} is not interviewable (INTERVIEWABLE, or a rare kimarite_<name>)")
        reason = r
    if reason == "draws" and outcome != "draw":       # (other reasons in a draw: the "any draw" lines)
        raise ValueError(f"reason {reason} doesn't fit a bout that ended {outcome}")
    role = None
    if reason in ROLE_REASONS:
        subj = H.roles(data, head).get(reason)
        role = None if subj is None else ("me" if subj == side else "them")
    return {"side": side, "outcome": outcome, "reason": reason, "role": role, "why": why, "scores": scores,
            "wrestler": wrestler_of(data, side), "opponent": wrestler_of(data, 1 - side),
            "kimarite": meta.get("kimarite")}


# ---------------------------------------------------------------------- voice and file

def pitch_of(wrestler: dict, pers: dict) -> float:
    semis = -PITCH_PER_Z * (float(wrestler.get("height_z", 0.0)) + float(wrestler.get("weight_z", 0.0)))
    semis += float(pers.get("semitones", 0.0))
    return round(min(max(PITCH_BASE * 2 ** (semis / 12), PITCH_RANGE[0]), PITCH_RANGE[1]), 1)


def _wrestler(wid: str) -> dict:
    return _load(DATA / "wrestlers" / f"{wid}.json")


def build(replay: str, side: int = 0, wrestler: str | None = None, reason: str | None = None,
          venue: str | None = None, out_dir: str | None = None, corner: str | None = None,
          quote: str | None = None) -> dict:
    """Write <out_dir>/interview.json (and the line's wav in <out_dir>/.cache); returns it.
    What isn't given comes from the replay: the wrestler on `side` (0: a / east, 1: b /
    west; `wrestler` picks one by id instead), the reason (choose_reason), the venue
    (venue_for)."""
    from announce.voices import BebebeseVoice
    data, head = read_replay(replay)
    if wrestler is not None:
        side = side_of(data, wrestler)
    sit = situation(data, head, side, reason)
    wrestler = sit["wrestler"]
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

    def fill(line: str) -> str:
        return line.replace("{opponent}", opp_name).replace(
            "{kimarite}", kimarite_english(sit["kimarite"]).lower() if sit["kimarite"] else "that")

    text = fill(quote)
    # the announcer's question: the one under the answer's key, so they always match
    q_text, q_key = pick_question(load_questions(), tuple(key) if key else (sit["reason"], sit["outcome"], sit["role"]))
    q_text = fill(q_text)
    out = Path(out_dir) if out_dir else OUT / f"{wrestler}_{Path(replay).stem}_{sit['reason']}"
    out.mkdir(parents=True, exist_ok=True)
    pitch = pitch_of(w, pers)
    take = BebebeseVoice(pitch, float(pers.get("rate", 1.0)), "wrestler").make(text.split(), out / ".cache")
    q_take = BebebeseVoice(ANNOUNCER_PITCH).make(q_text.split(), out / ".cache")
    doc = {
        "wrestler": wrestler, "shikona": w.get("shikona", wrestler), "stable": w.get("stable"),
        "personality": pid, "personality_name": pers["name"],
        "replay": str(Path(replay).resolve()), "reason": sit["reason"], "reason_why": sit["why"],
        "outcome": sit["outcome"], "role": sit["role"], "side": sit["side"], "opponent": opp,
        "kimarite": sit["kimarite"], "quote_key": list(key) if key else None, "quote": text,
        "scores": sit["scores"],
        "venue": venue if venue is not None else venue_for(data),
        "corner": corner or ("se" if sit["side"] == 0 else "sw"),
        "pose": pers.get("pose", ""), "rest_mouth": pers.get("mouth", {}).get(sit["outcome"], ""),
        "pitch": pitch, "rate": pers.get("rate", 1.0),
        "audio": str(Path(take.audio).resolve()), "duration": round(take.duration, 3),
        "audio_families": {f: str(Path(p).resolve()) for f, p in take.families.items()},
        "words": [[round(a, 3), round(b, 3)] for a, b in take.words],
        "mouth": [[round(t, 3), s] for t, s in take.mouth],
        # the announcer's question (interview.tscn plays it unless told --announcer=0)
        "question": {"text": q_text, "key": list(q_key), "audio": str(Path(q_take.audio).resolve()),
                     "audio_families": {f: str(Path(p).resolve()) for f, p in q_take.families.items()},
                     "duration": round(q_take.duration, 3),
                     "words": [[round(a, 3), round(b, 3)] for a, b in q_take.words],
                     "mouth": [[round(t, 3), s] for t, s in q_take.mouth]},
    }
    with open(out / "interview.json", "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False)
    return doc
