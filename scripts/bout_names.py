"""Try the bout namer (sumo/bout_names.py) on a made-up schedule.

  .venv\\Scripts\\python.exe scripts\\bout_names.py [--years 2] [--seed 0] [--day B:D]
      [--highlights 30] [--stability 40]
  ... --canon B:D:I [--honbasho DIR]     one real bout's names as JSON (the versus screen asks this)
  ... --mock-honbasho DIR [--years N]    the made-up schedule as basho results, to try --canon on

The schedule: the whole roster, every wrestler every day against someone from another stable
(21 bouts a day, 315 a basho; pairings at random, so pairs meet more often than a real banzuke's),
east by coin, winner by coin, kimarite by real sumo's shares.
Prints one day, the tier checks, a list of random highlights, word repeats in it, and how many
other bouts' names change when one bout moves to another day.
"""
from __future__ import annotations

import argparse
import collections
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sumo.bout_names import NOUN_REPEATS, Bout, Namer, load_roster, name_canon  # noqa: E402

PRIOR = {"yorikiri": 0.29, "oshidashi": 0.25, "hatakikomi": 0.07, "hikiotoshi": 0.05,
         "tsukiotoshi": 0.045, "uwatenage": 0.04, "yoritaoshi": 0.03, "oshitaoshi": 0.03,
         "tsukidashi": 0.025, "shitatenage": 0.02, "sukuinage": 0.02, "kotenage": 0.015,
         "katasukashi": 0.01, "okuridashi": 0.01, "tsuridashi": 0.005, "utchari": 0.003,
         "sotogake": 0.004, "uchigake": 0.004, "tsukite": 0.004, "fumidashi": 0.004}


def schedule(st, years, seed):
    rng = random.Random(seed)
    stable_of = {m: sid for sid, d in st.items() for m in d.get("members", [])}
    everyone = sorted(stable_of)
    km, kw = list(PRIOR), list(PRIOR.values())
    out = []
    for basho in range(1, 6 * years + 1):
        for day in range(1, 16):
            while True:               # a pairing with no stablemates meeting, as on a banzuke
                order = everyone[:]
                rng.shuffle(order)
                pairs = list(zip(order[::2], order[1::2]))
                if all(stable_of[a] != stable_of[b] for a, b in pairs):
                    break
            for i, (a, c) in enumerate(pairs):
                e, w = (a, c) if rng.random() < 0.5 else (c, a)
                out.append(Bout(basho, day, i, e, w, rng.choice("ew"), rng.choices(km, kw)[0],
                                rng.getrandbits(48)))
    return out


def mock(st, years, seed, out: Path):
    """The made-up schedule as basho_NNN.json results (only what bout naming reads)."""
    out.mkdir(parents=True, exist_ok=True)
    by = collections.defaultdict(lambda: collections.defaultdict(list))
    for b in schedule(st, years, seed):
        by[b.basho][b.day].append({"east": b.east, "west": b.west, "winner": b.east if b.winner == "e" else b.west,
                                   "kimarite": b.kimarite, "seed": b.seed})
    for basho, days in by.items():
        (out / f"basho_{basho:03d}.json").write_text(json.dumps(
            {"basho": basho, "days": [days[d] for d in sorted(days)], "playoff": []}), encoding="utf8")
    print(f"{len(by)} basho written to {out}")


def check(namer, bouts):
    bad = collections.Counter()
    days, bashos, years = (collections.defaultdict(list) for _ in range(3))
    for b in bouts:
        days[(b.basho, b.day)].append(b)
        bashos[b.basho].append(b)
        years[namer.when(b)[0]].append(b)
    verb_rep = 0
    for bs in days.values():
        roots = collections.Counter(r for b in bs for r in {x.text for s in b.sides for x in s if x})
        bad["day: shared word"] += sum(c > 1 for c in roots.values())
        verbs = collections.Counter(b.result.replace(namer.np(b.sides[0], True), "{e}")
                                    .replace(namer.np(b.sides[1], False), "{w}").lower() for b in bs)
        verb_rep += sum(c - 1 for c in verbs.values())
    for bs in bashos.values():
        nouns = collections.Counter((b.east, b.sides[0][1].text) for b in bs)
        nouns.update((b.west, b.sides[1][1].text) for b in bs)
        bad["basho: wrestler's noun past its repeats"] += sum(c > NOUN_REPEATS for c in nouns.values())
        kens = collections.Counter((b.east, b.sides[0]) for b in bs)
        kens.update((b.west, b.sides[1]) for b in bs)
        bad["basho: wrestler repeats a kenning"] += sum(c > 1 for c in kens.values())
    for bs in years.values():
        pairs = collections.Counter((namer.np(b.sides[0], True), namer.np(b.sides[1], False)) for b in bs)
        bad["year: same two kennings"] += sum(c > 1 for c in pairs.values())
    relaxed = collections.Counter(tuple(b.relaxed) for b in bouts if b.relaxed)
    return bad, verb_rep, relaxed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=int, default=2)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--day", default="4:7")
    ap.add_argument("--highlights", type=int, default=30)
    ap.add_argument("--stability", type=int, default=40)
    ap.add_argument("--canon", metavar="B:D:I",
                    help="print one canon bout's names as JSON (basho, sim day, bout index from 0) and quit")
    ap.add_argument("--honbasho", help="where the basho results are (default data/honbasho)")
    ap.add_argument("--mock-honbasho", metavar="DIR",
                    help="write the made-up schedule as basho results into DIR (to try --canon before "
                         "a real basho) and quit")
    a = ap.parse_args()

    if a.canon:
        b, d, i = map(int, a.canon.split(":"))
        res = name_canon(b, d, i, a.honbasho)
        print(json.dumps(res, ensure_ascii=False))
        sys.exit(0 if res else 1)

    wrestlers, st = load_roster()
    if a.mock_honbasho:
        mock(st, a.years, a.seed, Path(a.mock_honbasho))
        return
    namer = Namer(wrestlers, st)
    bouts = namer.assign(schedule(st, a.years, a.seed))
    sh = lambda wid: wrestlers[wid]["shikona"]

    bb, dd = map(int, a.day.split(":"))
    print(f"== one day: basho {bb} day {dd} ==")
    for b in sorted((b for b in bouts if (b.basho, b.day) == (bb, dd)), key=lambda x: x.bout):
        win = sh(b.east if b.winner == "e" else b.west)
        print(f"  {b.card:<52} -> {b.result}\n      [{namer.tag(b)}] {sh(b.east)} (E) v {sh(b.west)} (W): "
              f"{win} by {b.kimarite}")

    bad, verb_rep, relaxed = check(namer, bouts)
    print(f"\n== tier checks over {len(bouts)} bouts ==")
    for k, v in bad.items():
        print(f"  {k}: {v}")
    print(f"  day: repeated verb templates (soft): {verb_rep}")
    print(f"  bouts that needed a rule relaxed: {dict(relaxed) or 0}")
    ew = collections.Counter(b.winner for b in bouts)
    print(f"  result voice: east won {ew['e']}, east lost {ew['w']}; passive results: "
          f"{sum(' by ' in b.result for b in bouts)}")

    rng = random.Random(a.seed + 1)
    hl = rng.sample([b for b in bouts if b.basho == bb], a.highlights)
    print(f"\n== {a.highlights} random highlights of basho {bb} (results) ==")
    for b in sorted(hl, key=lambda x: (x.day, x.bout)):
        print(f"  {b.result:<64} {namer.tag(b)}")
    words = collections.Counter(r for b in hl for r in {x.text for s in b.sides for x in s if x})
    print("  repeated words:", ", ".join(f"{w} x{c}" for w, c in words.most_common() if c > 1) or "none")
    vfirst = collections.Counter(b.result.split(namer.np(b.sides[1], False))[0]
                                 .replace(namer.np(b.sides[0], True), "").strip() for b in hl)
    print("  repeated verbs:", ", ".join(f"'{v}' x{c}" for v, c in vfirst.most_common() if c > 1) or "none")

    print(f"\n== stability: re-simulate one bout (new seed and result), {a.stability} trials ==")
    print("  (calendar edits never change a bout's sim basho / day, so they rename nothing but a")
    print("   basho moved across a season boundary, which recolours its own bouts)")
    base = [(b.card, b.result) for b in bouts]
    changed = []
    for t in range(a.stability):
        r = random.Random(1000 + t)
        i = r.randrange(len(bouts))
        fresh = [Bout(b.basho, b.day, b.bout, b.east, b.west, b.winner, b.kimarite, b.seed) for b in bouts]
        fresh[i].seed, fresh[i].winner = r.getrandbits(48), r.choice("ew")
        namer.assign(fresh)
        changed.append(sum((f.card, f.result) != base[j] for j, f in enumerate(fresh) if j != i))
    hist = collections.Counter(changed)
    print("  other bouts renamed:", ", ".join(f"{k}: {hist[k]}" for k in sorted(hist)), "(renamed: trials)")


if __name__ == "__main__":
    main()
