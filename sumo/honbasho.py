"""Tournaments (honbasho) and the ranking (banzuke) they decide.

The ranking lives in one place: each wrestler file's "rank" label (and
"kadoban": true for an Ozeki one losing record from demotion). The banzuke
(an ordered list of wrestler ids, who holds the titles Yokozuna / Ozeki, which
Ozeki are kadoban, and the last basho's number) is rebuilt from them
(banzuke_from_roster) and written back to them (write_ranks). Ranks are read
off that order: Yokozuna, then Ozeki, then two Sekiwake, two Komusubi, and the
rest are Maegashira, alternating East / West (Y1E, Y1W, O1E, ..., M1E, M1W, ...).
Wrestlers with no rank yet go to the foot in alphabetical order (by id), so a
new roster starts out ranked alphabetically with no titles (seed_ranks).

A basho is 15 days; everyone fights once a day.
  * Matchmaking: days 1-10 pair wrestlers close in rank, days 11-15 pair
    similar records. Never a stablemate and never the same opponent twice
    (relaxed only if no such pairing exists).
  * A draw (time limit) is refought up to twice, then stands as a hikiwake.
  * Yusho: most wins; ties go to a playoff.
  * Next banzuke: each net win moves a wrestler SLOTS_PER_NET_WIN places.
    Ozeki: promoted from Sekiwake / Komusubi with 33+ wins over the last three
    basho and 10+ in this one. A losing record makes an Ozeki kadoban, and a
    second one in a row demotes them to Sekiwake.
    Yokozuna: two yusho in a row as Ozeki. Never demoted.
"""
from __future__ import annotations

import json
import os

from . import canon_time, conditions, gyoji, roster
from .bout import BoutPool, BoutSpec

DAYS = 15
KACHI_KOSHI = 8
SLOTS_PER_NET_WIN = 1.5
REMATCHES = 2
TITLE_OF = {"Y": "yokozuna", "O": "ozeki"}
# what a history entry keeps of a basho's record (new_record) beside W / L / D
HISTORY_TALLIES = ("kimarite_won", "kimarite_lost", "strikes", "smack_dealt", "smack_taken", "seconds")


# ---------------------------------------------------------------------- banzuke
def rank_key(label: str) -> tuple:
    """Sorts labels top first: Y1E < Y1W < O1E < ... < M17W."""
    return ("YOSKM".index(label[0]), int(label[1:-1]), label[-1] == "W")


def banzuke_from_roster(wrestlers: dict) -> dict:
    """The banzuke the wrestler files' ranks describe; unranked ones last, by id."""
    ranked = sorted((w for w in wrestlers if wrestlers[w].get("rank")),
                    key=lambda w: (rank_key(wrestlers[w]["rank"]), w))
    order = ranked + sorted(w for w in wrestlers if not wrestlers[w].get("rank"))
    titles = {w: TITLE_OF[wrestlers[w]["rank"][0]] for w in ranked if wrestlers[w]["rank"][0] in TITLE_OF}
    kadoban = sorted(w for w in order if wrestlers[w].get("kadoban"))
    basho = max((h["basho"] for w in wrestlers.values() for h in w.get("history", [])), default=0)
    return {"basho": basho, "order": order, "titles": titles, "kadoban": kadoban}


def write_ranks(b: dict, wrestlers: dict):
    """Write the banzuke into the wrestler dicts and save their files."""
    labels = rank_labels(b)
    kadoban = set(b["kadoban"])
    for wid, w in wrestlers.items():
        w["rank"] = labels[wid]
        if wid in kadoban:
            w["kadoban"] = True
        else:
            w.pop("kadoban", None)
        roster.save("wrestlers", w)


def seed_ranks(wrestlers: dict) -> bool:
    """Give any unranked wrestlers a rank (at the foot, alphabetically). True if
    anything was written."""
    if all(w.get("rank") for w in wrestlers.values()):
        return False
    write_ranks(banzuke_from_roster(wrestlers), wrestlers)
    return True


def rank_groups(b: dict) -> dict[str, str]:
    """id -> 'yokozuna' / 'ozeki' / 'sekiwake' / 'komusubi' / 'maegashira'."""
    out, n_s, n_k = {}, 0, 0
    for wid in b["order"]:
        t = b["titles"].get(wid)
        if t:
            out[wid] = t
        elif n_s < 2:
            out[wid], n_s = "sekiwake", n_s + 1
        elif n_k < 2:
            out[wid], n_k = "komusubi", n_k + 1
        else:
            out[wid] = "maegashira"
    return out


def rank_labels(b: dict) -> dict[str, str]:
    """id -> short rank label such as 'Y1E', 'S1W' or 'M7E'."""
    groups = rank_groups(b)
    count: dict[str, int] = {}
    out = {}
    for wid in b["order"]:
        g = groups[wid]
        j = count.get(g, 0)
        count[g] = j + 1
        out[wid] = f"{g[0].upper()}{j // 2 + 1}{'EW'[j % 2]}"
    return out


# ---------------------------------------------------------------------- matchmaking
def pair_up(players: list[str], ok, budget: int = 20_000):
    """Pair everyone so that `ok(a, b)` holds for every pair, preferring partners
    close together in `players`. Depth-first, always pairing the player with the
    fewest allowed partners left first, so dead ends show up early."""
    pos = {p: i for i, p in enumerate(players)}
    nodes = [0]

    def dfs(rest: frozenset):
        if not rest:
            return []
        nodes[0] += 1
        if nodes[0] > budget:
            return None
        opts = {a: [b for b in rest if b != a and ok(a, b)] for a in rest}
        a = min(rest, key=lambda x: (len(opts[x]), pos[x]))
        for b in sorted(opts[a], key=lambda b: (abs(pos[b] - pos[a]), pos[b])):
            tail = dfs(rest - {a, b})
            if tail is not None:
                return [(a, b)] + tail
        return None

    pairs = dfs(frozenset(players))
    return None if pairs is None else sorted(pairs, key=lambda ab: min(pos[ab[0]], pos[ab[1]]))


def schedule_day(day: int, order: list[str], records: dict, stable_of: dict) -> list[tuple[str, str]]:
    rank = {w: i for i, w in enumerate(order)}
    players = list(order) if day <= 10 else sorted(order, key=lambda w: (-records[w]["wins"], rank[w]))
    rules = [lambda a, b: stable_of[a] != stable_of[b] and b not in records[a]["opponents"],
             lambda a, b: b not in records[a]["opponents"],
             lambda a, b: True]
    for ok in rules:
        pairs = pair_up(players, ok)
        if pairs is not None:
            # higher-ranked wrestler stands East
            return [(a, b) if rank[a] < rank[b] else (b, a) for a, b in pairs]
    raise RuntimeError("no pairing possible")


# ---------------------------------------------------------------------- the tournament
def new_record() -> dict:
    """One wrestler's basho so far. Beside the record: the kimarite they won and
    lost by (id -> count; "hansoku" for a foul), their strikes landed and the
    smacking force of those (sumo/strikes.py) and of the ones they took, and their
    time on the dohyo (draws and refights included)."""
    return {"wins": 0, "losses": 0, "draws": 0, "opponents": set(), "kimarite_won": {}, "kimarite_lost": {},
            "strikes": 0, "smack_dealt": 0.0, "smack_taken": 0.0, "seconds": 0.0}


def tally(records: dict, b: dict):
    """Add one bout (Basho.fight) to both sides' records."""
    e, w = b["east"], b["west"]
    for me, opp in ((e, w), (w, e)):
        r = records[me]
        r["opponents"].add(opp)
        r["strikes"] += b["strikes"][me]["n"]
        r["smack_dealt"] = round(r["smack_dealt"] + b["strikes"][me]["smack"], 1)
        r["smack_taken"] = round(r["smack_taken"] + b["strikes"][opp]["smack"], 1)
        r["seconds"] = round(r["seconds"] + b["seconds"], 2)
        if b["winner"] is None:
            r["draws"] += 1
            continue
        won = b["winner"] == me
        r["wins" if won else "losses"] += 1
        if b["kimarite"]:
            k = r["kimarite_won" if won else "kimarite_lost"]
            k[b["kimarite"]] = k.get(b["kimarite"], 0) + 1


class Basho:
    def __init__(self, pool: BoutPool, policy: str, rng, replay_dir: str | None = None,
                 log=print):
        """`policy`: the one policy every wrestler fights with (docs/strategies.md section 2:
        wrestlers differ by body, modifiers and tactics, not by weights)."""
        self.pool, self.rng, self.replay_dir, self.log = pool, rng, replay_dir, log
        self.policy = os.path.abspath(policy)
        self.tags, self.stables = roster.load_tags(), roster.load_stables()
        self.wrestlers = roster.load_wrestlers()
        self.athletes = {wid: roster.athlete(w, self.tags, self.stables) for wid, w in self.wrestlers.items()}
        # every earlier bout's conditions (sumo/conditions.py), for each bout's wraps
        self.history = conditions.History()

    def fight(self, pairs: list[tuple[str, str]], label: str, basho: int, day: int,
              decisive: bool = False, records: dict | None = None, order: list[str] | None = None) -> list[dict]:
        """Fight every pair, refighting draws. `decisive` (playoffs) refights until
        someone wins, and after many draws decides by lot. Joint injuries go into
        the wrestlers' files (`injuries`), dated `basho` / `day`, and the bout
        records who got hurt where, and each side's strikes (`strikes`: id ->
        {n, smack}, summed over refights). Replays carry `basho`, `day`, `bout`
        (the label) and, given `records`, each side's [wins, losses, draws] going
        into the bout (`records`: {"east": [...], "west": [...]}).
        Given the banzuke `order`, each bout gets its gyoji by prestige
        (sumo/gyoji.py): the bout's "gyoji" and the replay's meta "gyoji"."""
        bouts = [{"east": e, "west": w, "winner": None, "how": None, "kimarite": None, "seconds": 0.0, "refights": 0,
                  "injuries": {}, "strikes": {e: {"n": 0, "smack": 0.0}, w: {"n": 0, "smack": 0.0}}} for e, w in pairs]
        if order is not None:
            on = canon_time.calendar().basho_start(basho)
            for b, gid in zip(bouts, gyoji.for_bouts(pairs, order, on)):
                if gid:
                    b["gyoji"] = gid

        def so_far(wid):
            r = records[wid]
            return [r["wins"], r["losses"], r["draws"]]
        todo = list(range(len(bouts)))
        tries = 0
        while todo:
            specs = []
            for i in todo:
                b = bouts[i]
                replay = None
                if self.replay_dir:
                    suffix = f"_r{b['refights']}" if b["refights"] else ""
                    replay = os.path.join(self.replay_dir, f"{label}_{b['east']}_vs_{b['west']}{suffix}.json")
                rmeta = {"basho": basho, "day": day, "bout": label, "index": i}
                if b.get("gyoji"):
                    rmeta["gyoji"] = b["gyoji"]
                if records is not None:
                    rmeta["records"] = {"east": so_far(b["east"]), "west": so_far(b["west"])}
                seed = int(self.rng.integers(2 ** 31))
                b.setdefault("seed", seed)      # the first fight's: the bout's name follows it (sumo/bout_names.py)
                specs.append(BoutSpec(self.athletes[b["east"]], self.athletes[b["west"]],
                                      self.policy, self.policy,
                                      seed=seed, replay=replay, meta={"i": i},
                                      replay_meta=rmeta,
                                      wraps=tuple(self.history.wrapped(x, basho, day)
                                                  for x in (b["east"], b["west"]))))
            again = []
            for res in self.pool.run_all(specs):
                b = bouts[res.meta["i"]]
                b["seconds"] += res.seconds
                for wid, st in ((b["east"], res.strikes[0]), (b["west"], res.strikes[1])):
                    b["strikes"][wid]["n"] += st["n"]
                    b["strikes"][wid]["smack"] = round(b["strikes"][wid]["smack"] + st["smack"], 1)
                b.setdefault("measure", []).append(res.measure)     # one per fight (refights too)
                for wid, opp, found in ((b["east"], b["west"], res.injuries[0]), (b["west"], b["east"], res.injuries[1])):
                    if found:      # (for the log; the conditions are derived from "measure")
                        b["injuries"].setdefault(wid, []).extend(f["area"] for f in found)
                        self.log(f"  {self.wrestlers[wid]['shikona']} hurt: "
                                 + ", ".join(f"{f['area']} ({f['energy']:.0f} J)" for f in found))
                if res.winner is None:
                    b["refights"] += 1
                    if b["refights"] <= REMATCHES or decisive:
                        again.append(res.meta["i"])
                        continue
                    b["how"] = "hikiwake"
                else:
                    b["winner"] = b["east"] if res.winner == 0 else b["west"]
                    b["how"], b["kimarite"] = res.how, res.kimarite
            tries += 1
            todo = again
            if decisive and tries > 5:
                for i in todo:
                    b = bouts[i]
                    b["winner"], b["how"] = (b["east"], b["west"])[self.rng.integers(2)], "lot"
                todo = []
        return bouts

    def run(self, banzuke: dict, days: int = DAYS) -> dict:
        order = banzuke["order"]
        labels = rank_labels(banzuke)
        stable_of = {wid: self.wrestlers[wid]["stable"] for wid in order}
        records = {wid: new_record() for wid in order}
        self.history.live(banzuke["basho"] + 1)
        days_out = []
        for day in range(1, days + 1):
            pairs = schedule_day(day, order, records, stable_of)
            bouts = self.fight(pairs, f"day{day:02d}", banzuke["basho"] + 1, day, records=records, order=order)
            for i, b in enumerate(bouts):
                self.history.add(banzuke["basho"] + 1, day, i, b)
            for b in bouts:
                tally(records, b)
            days_out.append(bouts)
            leader = max(order, key=lambda x: records[x]["wins"])
            self.log(f"day {day:2d}: {sum(b['how'] == 'hikiwake' for b in bouts)} hikiwake, "
                     f"leader {self.wrestlers[leader]['shikona']} {records[leader]['wins']}-{records[leader]['losses']}")

        best = max(r["wins"] for r in records.values())
        tied = [wid for wid in order if records[wid]["wins"] == best]
        playoff = []
        while len(tied) > 1:
            self.rng.shuffle(tied)
            pairs = list(zip(tied[0::2], tied[1::2]))
            bouts = self.fight(pairs, f"playoff{len(playoff) + 1}", banzuke["basho"] + 1, days + len(playoff) + 1, decisive=True,
                               records=records, order=order)
            for i, b in enumerate(bouts):
                self.history.add(banzuke["basho"] + 1, days + len(playoff) + 1, i, b)
            playoff.append(bouts)
            tied = [b["winner"] for b in bouts] + (tied[-1:] if len(tied) % 2 else [])
        yusho = tied[0]
        self.log(f"yusho: {self.wrestlers[yusho]['shikona']} ({labels[yusho]}) "
                 f"{records[yusho]['wins']}-{records[yusho]['losses']}"
                 + (f" after a {len(playoff)}-round playoff" if playoff else ""))
        for r in records.values():
            r["opponents"] = sorted(r["opponents"])
        return {"basho": banzuke["basho"] + 1, "banzuke": {wid: labels[wid] for wid in order},
                "days": days_out, "playoff": playoff, "yusho": yusho, "records": records}


# ---------------------------------------------------------------------- promotion / demotion
def next_banzuke(banzuke: dict, result: dict, wrestlers: dict, log=print) -> dict:
    """The banzuke after `result`. Expects each wrestler's history to already
    include this basho (see record_history)."""
    recs = result["records"]
    groups = rank_groups(banzuke)
    titles = dict(banzuke["titles"])
    kadoban = set(banzuke["kadoban"])
    name = {wid: wrestlers[wid]["shikona"] for wid in banzuke["order"]}
    demoted = set()
    for wid in banzuke["order"]:
        wins = recs[wid]["wins"]
        hist = wrestlers[wid]["history"]
        if titles.get(wid) == "ozeki":
            if wins < KACHI_KOSHI:
                if wid in kadoban:
                    titles.pop(wid)
                    kadoban.discard(wid)
                    demoted.add(wid)
                    log(f"{name[wid]} loses the rank of Ozeki")
                else:
                    kadoban.add(wid)
                    log(f"{name[wid]} is kadoban")
            else:
                kadoban.discard(wid)
                if len(hist) >= 2 and all(h["yusho"] and h["rank"].startswith("O") for h in hist[-2:]):
                    titles[wid] = "yokozuna"
                    log(f"{name[wid]} is promoted to Yokozuna")
        elif groups[wid] in ("sekiwake", "komusubi"):
            last3 = sum(h["wins"] for h in hist[-3:])
            if wins >= 10 and last3 >= 33:
                titles[wid] = "ozeki"
                log(f"{name[wid]} is promoted to Ozeki ({last3} wins in three basho)")

    old = {wid: i for i, wid in enumerate(banzuke["order"])}

    def net(wid):
        return recs[wid]["wins"] - recs[wid]["losses"]

    titled = {t: sorted((w for w in banzuke["order"] if titles.get(w) == t), key=lambda w: (-net(w), old[w]))
              for t in ("yokozuna", "ozeki")}
    rest = [w for w in banzuke["order"] if w not in titles]
    plain_index = {w: i for i, w in enumerate(rest)}
    rest.sort(key=lambda w: (-1e9 if w in demoted else plain_index[w] - SLOTS_PER_NET_WIN * net(w), old[w]))
    return {"basho": result["basho"], "order": titled["yokozuna"] + titled["ozeki"] + rest,
            "titles": titles, "kadoban": sorted(kadoban)}


def record_history(result: dict, wrestlers: dict):
    """Add the basho to each wrestler's history (ages follow from their "born"
    dates through the calendar: nothing to count up)."""
    for wid, label in result["banzuke"].items():
        r = result["records"][wid]
        wrestlers[wid]["history"].append({"basho": result["basho"], "rank": label, "wins": r["wins"],
                                          "losses": r["losses"], "draws": r["draws"],
                                          "yusho": wid == result["yusho"],
                                          **{k: r[k] for k in HISTORY_TALLIES if k in r}})


def save_result(result: dict) -> str:
    d = os.path.join(roster.DATA_DIR, "honbasho")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, f"basho_{result['basho']:03d}.json")
    with open(path, "w") as fh:
        json.dump(result, fh, indent=1)
        fh.write("\n")
    return path
