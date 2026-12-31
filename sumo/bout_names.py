"""Memorable bout names (data/bout_names.json, all seven stables).

A bout gets two names built on one skeleton, east first as sumo calls them:

  card    "Tsunami meets the mossy ruin"            (spoiler-free: the bout's ID)
  result  "Tsunami breaks against the mossy ruin"   (the connective swapped for a verb)

The verb comes from the kimarite's family, in the form for "east won" or "east lost", each
template fitted to the winner's and loser's classes, so the order never gives the winner away.
Time is not in the words: `tag()` gives "y02 Nagoya d7" for a list to show beside the name (or
leave out under a basho header).

Kennings: each side is an optional adjective and a noun drawn from the wrestler's pool, which is
built from clusters keyed by source (noun / epithet of the shikona, special traits, size tags:
personal; the stable's: shared), never using a word of either shikona. Each side needs a
personal word. Season-tagged adjectives are only drawn in their season, so a bout that moves to
another month picks up that month's colour.

Distinctness by tier (hard rules; checked only against bouts of higher priority):
  day    no adjective or noun shared between any two cards of the day; verbs differ where they can
  basho  a wrestler never repeats a kenning, nor a noun more than NOUN_REPEATS times
  year   no two cards share both kennings (connective aside)
  years  the tag's year
Priority is a hash of the bout's own seed (the replay's), not its time: everything about a bout
follows from its seed and its place, and moving a bout changes another bout's name only where a
clash moves with it (`--stability` in scripts/bout_names.py measures how often).
"""
from __future__ import annotations

import hashlib
import json
import random
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import canon_time as CT

ROOT = Path(__file__).resolve().parent.parent
LEXICON = ROOT / "data" / "bout_names.json"
CANDIDATES = 200          # kennings tried per side, in the seed's order
ADJ_SHARE = 0.5           # chance a side carries an adjective
WEIGHTS = {"noun": 4.0, "epithet": 3.0, "trait": 1.5, "size": 0.7, "stable": 0.6}
BASHO_CAP = 0             # most bouts of one basho one word may appear in (0: no cap; a cap of 3
                          # tied every bout to every other: more renames, more relaxed rules)
NOUN_REPEATS = 2          # most bouts of one basho a wrestler's noun may name them in (1 runs dry)
SEASON_BONUS = 3.0        # a season adjective's weight, times its source's, in its season


def _tokens(s: str) -> set[str]:
    return {t for t in re.split(r"[\s\-']+", s.lower()) if t}


@dataclass(frozen=True)
class Word:
    text: str
    cls: tuple            # noun: (class,), adjective: classes it fits ("*" all)
    source: str           # "noun:wave", "stable:oceaneers", ...
    bare: bool = False
    seasons: tuple = ()
    tags: tuple = ()      # noun: what it is (sea, legs, stone, ...); adjective: needs one of these
    nots: tuple = ()      # adjective: fits no noun with one of these (no "vast firefly")

    @property
    def personal(self) -> bool:
        return not self.source.startswith("stable:")

    def weight(self, season: str | None) -> float:
        w = WEIGHTS[self.source.split(":")[0]]
        return w * SEASON_BONUS if self.seasons and season in self.seasons else w


@dataclass
class Bout:
    basho: int
    day: int
    bout: int
    east: str
    west: str
    winner: str           # "e" or "w"
    kimarite: str
    seed: int
    card: str = ""
    result: str = ""
    sides: tuple = ()     # ((adj, noun) east, (adj, noun) west)
    relaxed: list = field(default_factory=list)

    @property
    def priority(self) -> str:
        return hashlib.sha1(str(self.seed).encode()).hexdigest()


class Namer:
    def __init__(self, wrestlers: dict, stables: dict, lexicon: dict | None = None,
                 calendar: CT.Calendar | None = None):
        self.lex = lexicon or json.loads(LEXICON.read_text(encoding="utf8"))
        self.w = wrestlers
        self.st = stables
        self.cal = calendar or CT.Calendar()
        self.km = {k["id"]: k for k in json.loads((ROOT / "data" / "kimarite.json")
                                                  .read_text(encoding="utf8"))["kimarite"]}
        self._pools = {}
        self._sides = {}

    # --- pools -------------------------------------------------------------------------
    def sources(self, wid: str) -> list[str]:
        d = self.w[wid]
        words = d["shikona"].lower().split()
        noun, epithet = words[-1], " ".join(words[:-1])
        tags = d.get("tags", {})
        src = [f"noun:{noun}", f"epithet:{epithet}"]
        src += [f"trait:{t}" for t in tags.get("special", [])]
        src += [f"size:{tags[k]}" for k in ("height", "weight") if tags.get(k)]
        src.append(f"stable:{d['stable']}")
        return src

    def pool(self, wid: str):
        if wid not in self._pools:
            nouns, adjs = [], []
            for s in self.sources(wid):
                for e in self.lex["nouns"].get(s, []):
                    nouns.append(Word(e["n"], (e["c"],), s, e.get("bare", False),
                                      tags=tuple(e.get("t", ()))))
                for e in self.lex["adjectives"].get(s, []):
                    c = e["c"]
                    adjs.append(Word(e["a"], ("*",) if c == "*" else tuple(c), s,
                                     seasons=tuple(e.get("seasons", ())),
                                     tags=tuple(e.get("needs", ())), nots=tuple(e.get("not", ()))))
            self._pools[wid] = (nouns, adjs)
        return self._pools[wid]

    # --- time --------------------------------------------------------------------------
    def when(self, b: Bout):
        n = self.cal.day(b.basho, b.day)
        y, m, _ = CT.civil_from_days(n)
        return y, m, CT.season(n)

    def tag(self, b: Bout) -> str:
        y, _, _ = self.when(b)
        m = CT.civil_from_days(self.cal.basho_start(b.basho))[1]
        return f"y{y:02d} {CT.BASHO_NAMES.get(m, CT.MONTH_NAMES[m - 1])} d{b.day}"

    # --- candidates --------------------------------------------------------------------
    def _side_pool(self, wid, season, banned):
        key = (wid, season, banned)
        if key not in self._sides:
            nouns, adjs = self.pool(wid)
            nouns = [n for n in nouns if not (_tokens(n.text) & banned)]
            fits = []
            for n in nouns:
                fit = [x for x in adjs if ("*" in x.cls or n.cls[0] in x.cls)
                       and (not x.tags or set(x.tags) & set(n.tags))
                       and not set(x.nots) & set(n.tags)
                       and (not x.seasons or season in x.seasons)
                       and not (_tokens(x.text) & banned) and not (_tokens(x.text) & _tokens(n.text))]
                fits.append((fit, [x.weight(season) for x in fit]))
            self._sides[key] = (nouns, [x.weight(season) for x in nouns], fits)
        return self._sides[key]

    def _side(self, rng, wid, season, banned):
        nouns, nw, fits = self._side_pool(wid, season, banned)
        i = rng.choices(range(len(nouns)), nw)[0]
        n, a = nouns[i], None
        if rng.random() < ADJ_SHARE and fits[i][0]:
            a = rng.choices(fits[i][0], fits[i][1])[0]
        if not (n.personal or (a and a.personal)):
            return None
        return a, n

    def side_candidates(self, b: Bout, side: str, season: str):
        """A side's kennings, (adjective or None, noun), in the order its seed draws them."""
        rng = random.Random(f"{b.seed}:{side}")
        wid = b.east if side == "e" else b.west
        banned = frozenset(_tokens(self.w[b.east]["shikona"]) | _tokens(self.w[b.west]["shikona"]))
        seen = set()
        for _ in range(CANDIDATES * 4):
            k = self._side(rng, wid, season, banned)
            if k and k not in seen:
                seen.add(k)
                yield k
                if len(seen) >= CANDIDATES:
                    return

    # --- rendering ---------------------------------------------------------------------
    @staticmethod
    def np(side, first: bool) -> str:
        a, n = side
        if a:
            return f"the {a.text} {n.text}"
        return n.text if (n.bare and first) else f"the {n.text}"

    @staticmethod
    def _poss(s: str) -> str:
        return s + ("'" if s.endswith("s") else "'s")

    def render(self, template: str, e, w) -> str:
        es, ws = self.np(e, True), self.np(w, False)
        s = (template.replace("{e's}", self._poss(es)).replace("{w's}", self._poss(ws))
             .replace("{e}", es).replace("{w}", ws))
        return s[0].upper() + s[1:]

    def family(self, kimarite: str) -> str:
        f = self.lex["kimarite_family"].get(kimarite)
        if f:
            return f
        cat = self.km.get(kimarite, {}).get("category", "kihonwaza")
        return self.lex["category_family"].get(cat, "push")

    def verbs(self, b: Bout, e, w) -> list[dict]:
        fam = self.lex["verbs"][self.family(b.kimarite)]
        east_won = b.winner == "e"
        win, lose = ((e, w) if east_won else (w, e))
        win_cls, lose_cls = win[1].cls[0], lose[1].cls[0]
        lst = fam["east_wins" if east_won else "east_loses"]
        ok = [v for v in lst if (v["W"] == "*" or win_cls in v["W"])
              and (v["L"] == "*" or lose_cls in v["L"])]
        # "Wt" / "Lt": the winner / loser must also be one of these (a wall stands like a wall,
        # bamboo whips), "Wn" / "Ln" none of these (a ruby doesn't flatten); dropped only if it
        # would leave nothing, so classes alone stay complete
        wt, lt = set(win[1].tags), set(lose[1].tags)
        tagged = [v for v in ok if (not v.get("Wt") or set(v["Wt"]) & wt)
                  and (not v.get("Lt") or set(v["Lt"]) & lt)
                  and not set(v.get("Wn", ())) & wt and not set(v.get("Ln", ())) & lt] or ok
        # no verb that echoes a kenning ("the keel keels over")
        words = _tokens(" ".join(x.text for x in (*e, *w) if x))
        def echoes(v):
            vt = _tokens(re.sub(r"\{[^}]*\}", " ", v["t"]))
            return any(len(a) >= 4 and len(b) >= 4 and (a.startswith(b) or b.startswith(a))
                       for a in vt for b in words)
        return [v for v in tagged if not echoes(v)] or tagged

    # --- assignment --------------------------------------------------------------------
    def assign(self, bouts: list[Bout]) -> list[Bout]:
        """Names every bout in place. Bouts of different years never constrain each other."""
        by_year = {}
        for b in bouts:
            by_year.setdefault(self.when(b)[0], []).append(b)
        for year_bouts in by_year.values():
            self._assign_year(year_bouts)
        return bouts

    def _assign_year(self, bouts):
        day_roots, day_verbs = {}, {}        # (basho, day) -> words / verb templates
        basho_nouns, basho_count = {}, {}    # basho -> {(wid, noun): n, (wid, kenning): n} / {word: n}
        year_pairs = set()
        for b in sorted(bouts, key=lambda x: x.priority):
            season = self.when(b)[2]
            dk = (b.basho, b.day)
            dr = day_roots.setdefault(dk, set())
            bn = basho_nouns.setdefault(b.basho, {})
            bc = basho_count.setdefault(b.basho, {})
            picked, relaxed = {}, []
            for side in ("e", "w"):
                wid = b.east if side == "e" else b.west
                other = picked.get("e")
                gen, drawn = self.side_candidates(b, side, season), []

                def cands(full):
                    yield from list(drawn)
                    for k in gen:      # drawn lazily: most sides take an early one
                        drawn.append(k)
                        yield k

                def ok(k, relax):
                    words = {x.text for x in k if x}
                    if other:
                        ow = {x.text for x in other if x}
                        if words & ow or _tokens(" ".join(words)) & _tokens(" ".join(ow)):
                            return False
                        if "year" not in relax and (self.np(other, True), self.np(k, False)) in year_pairs:
                            return False
                    if "day" not in relax and words & dr:
                        return False
                    if "basho" not in relax:
                        if bn.get((wid, k[1].text), 0) >= NOUN_REPEATS or (wid, k) in bn:
                            return False
                        if BASHO_CAP and any(bc.get(x, 0) >= BASHO_CAP for x in words):
                            return False
                    return True
                for relax in ([], ["year"], ["year", "basho"], ["year", "basho", "day"]):
                    k = next((k for k in cands(relax) if ok(k, relax)), None)
                    if k:
                        relaxed += relax
                        break
                picked[side] = k
            e, w = picked["e"], picked["w"]
            b.relaxed = sorted(set(relaxed))
            words = {x.text for x in (*e, *w) if x}
            dr.update(words)
            for key in ((b.east, e[1].text), (b.west, w[1].text), (b.east, e), (b.west, w)):
                bn[key] = bn.get(key, 0) + 1
            for x in words:
                bc[x] = bc.get(x, 0) + 1
            year_pairs.add((self.np(e, True), self.np(w, False)))
            b.sides = (e, w)
            conn = random.Random(f"{b.seed}:conn").choice(self.lex["connectives"])
            b.card = self.render(conn, e, w)
            # a draw (hikiwake) has no winner: the result says so in words of its own
            vs = (self.verbs(b, e, w) if b.winner in ("e", "w")
                  else [{"t": t} for t in self.lex["draws"]])
            random.Random(f"{b.seed}:verb").shuffle(vs)
            used = day_verbs.setdefault(dk, set())
            v = next((x for x in vs if x["t"] not in used), vs[0])
            used.add(v["t"])
            b.result = self.render(v["t"], e, w)


    def standard(self, b: Bout) -> dict:
        """The plain name: bout, day (the calendar's, which may swap days) and month / year, as
        "Bout #4, Day 1, July 02"; a playoff round as "Playoff 1"."""
        start = self.cal.basho_start(b.basho)
        y, m, _ = CT.civil_from_days(start)
        if b.day > CT.BASHO_DAYS:
            day = f"Playoff {b.day - CT.BASHO_DAYS}"
        else:
            day = f"Day {self.cal.day(b.basho, b.day) - start + 1}"
        return {"text": f"Bout #{b.bout + 1}, {day}, {CT.MONTH_NAMES[m - 1]} {y:02d}",
                "month": m, "year": y, "season": self.when(b)[2], "tag": self.tag(b)}


def canon_bouts(honbasho_dir: Path | None = None) -> list[Bout]:
    """Every honbasho bout (data/honbasho/basho_NNN.json, sumo/honbasho.py), days then playoff
    rounds (sim day 16, 17, ...). A bout's seed is its first fight's; results from before seeds
    were kept get one from where the bout stands, so they still name, but a move renames them."""
    d = Path(honbasho_dir) if honbasho_dir else ROOT / "data" / "honbasho"
    out = []
    for p in sorted(d.glob("basho_*.json")):
        r = json.loads(p.read_text(encoding="utf8"))
        rounds = list(r.get("days", [])) + list(r.get("playoff", []))
        for di, bouts in enumerate(rounds):
            day = di + 1 if di < len(r.get("days", [])) else CT.BASHO_DAYS + di - len(r["days"]) + 1
            for i, x in enumerate(bouts):
                win = {x["east"]: "e", x["west"]: "w"}.get(x.get("winner"), "")
                seed = x.get("seed")
                if seed is None:
                    seed = int(hashlib.sha1(f"{r['basho']}:{day}:{i}:{x['east']}:{x['west']}".encode())
                               .hexdigest()[:12], 16)
                out.append(Bout(r["basho"], day, i, x["east"], x["west"], win, x.get("kimarite") or "", seed))
    return out


def name_canon(basho: int, day: int, bout: int, honbasho_dir: Path | None = None) -> dict | None:
    """One canon bout's names, worked out with its whole year (whose bouts constrain it)."""
    bouts = canon_bouts(honbasho_dir)
    me = next((b for b in bouts if (b.basho, b.day, b.bout) == (basho, day, bout)), None)
    if me is None:
        return None
    w, st = load_roster()
    for b in bouts:                       # retired wrestlers are no stable's members any more
        for wid in (b.east, b.west):
            f = ROOT / "data" / "wrestlers" / f"{wid}.json"
            if wid not in w and f.exists():
                w[wid] = json.loads(f.read_text(encoding="utf8"))
    namer = Namer(w, st)
    year = namer.when(me)[0]
    namer.assign([b for b in bouts if namer.when(b)[0] == year and b.east in w and b.west in w])
    return {"basho": basho, "day": day, "bout": bout, "east": me.east, "west": me.west,
            "winner": me.winner, "card": me.card, "result": me.result,
            "standard": namer.standard(me)}


def load_roster(stables: list[str] | None = None):
    wrestlers, st = {}, {}
    for p in (ROOT / "data" / "stables").glob("*.json"):
        d = json.loads(p.read_text(encoding="utf8"))
        if stables and d["id"] not in stables:
            continue
        st[d["id"]] = d
        for m in d.get("members", []):
            f = ROOT / "data" / "wrestlers" / f"{m}.json"
            if f.exists():
                wrestlers[m] = json.loads(f.read_text(encoding="utf8"))
    return wrestlers, st
