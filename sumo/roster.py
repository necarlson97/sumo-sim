"""The league's data: tags, stables and wrestlers, each one JSON file under data/.

  data/tags/<id>.json       a trait: kind (height / weight / special / handedness), its
                            independent effect (what it means, set by hand), its dependent
                            effect (value and range, tuned by the Tag Tinkerer,
                            sumo/tinkerer.py) and its balance record
  data/stables/<id>.json    a heya: name, theme words for monikers, belt colour, members,
                            hue (0..1), masters ([{wrestler, from: "Y-MM-DD"}]: who ran it from
                            when; canon_ledger.gd stablemaster_at, roster_data.gd stablemaster),
                            arena (its hall, + _kanji; the hosts rotate, banzuke_data.gd host)
  data/kanji.json           kanji for every moniker word (shikona_kanji)
  data/wrestlers/prior/<id>.json  a prior wrestler, off the roster (retired; the stablemasters):
                            shikona (+ kanji), stable, born, debut, retired, and whatever is
                            known of height_cm, weight_kg, personality (a data/personalities.json
                            id, in place of the traits that pick one), skin_rgb, eyes, mouth;
                            no rank, tags or record. Lookups by id find them (roster_data.gd
                            load_entry, load_prior here); listings of the roster don't.
  data/wrestlers/<id>.json  a rikishi: shikona (and its kanji), stable, born and debut (canon dates,
                            "Y-MM-DD": ages are always worked out from them, sumo/canon_time.py),
                            size, skin, tags, face (eyes, mouth),
                            body hair (a style from assets/body_hair; no key: none),
                            handedness ("right" / "left", for their tegata print),
                            rank (the banzuke lives only here; "kadoban": true while one),
                            history and joint injuries (injuries.py)

Wrestlers refer to tags by id, so when the Tinkerer changes a tag's dependent
value every wrestler carrying it changes too. `athlete()` turns a wrestler into
the `Athlete` the simulation uses. Handedness works like a tag every handed
wrestler carries (data/tags/handedness.json: a stronger dominant arm, and an off
arm the Tinkerer tunes).
"""
from __future__ import annotations

import itertools
import json
import os
import re
from dataclasses import replace

import numpy as np

from . import canon_time
from .athlete import Athlete, Modifiers, apply_effect, body_for
from .config import PopulationConfig

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
POP = PopulationConfig()


# ---------------------------------------------------------------------- files
def _dir(kind: str) -> str:
    return os.path.join(DATA_DIR, kind)


def load_all(kind: str) -> dict[str, dict]:
    """Every JSON file in data/<kind>/, keyed by id, in file-name order."""
    d = _dir(kind)
    if not os.path.isdir(d):
        return {}
    out = {}
    for f in sorted(os.listdir(d)):
        if f.endswith(".json"):
            with open(os.path.join(d, f), encoding="utf-8") as fh:
                item = json.load(fh)
            out[item["id"]] = item
    return out


def save(kind: str, item: dict):
    os.makedirs(_dir(kind), exist_ok=True)
    path = os.path.join(_dir(kind), item["id"] + ".json")
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(item, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.replace(path + ".tmp", path)


def load_tags():
    return load_all("tags")


def load_prior() -> dict[str, dict]:
    """The prior wrestlers (data/wrestlers/prior/: retired, off the roster; the stablemasters)."""
    return load_all(os.path.join("wrestlers", "prior"))


def load_stables():
    return load_all("stables")


def load_wrestlers():
    return load_all("wrestlers")


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


# ---------------------------------------------------------------------- body sizes
def z_to_value(z: float, lo_med_hi: tuple[float, float, float], z_max: float = POP.z_max) -> float:
    """Map a standard score onto the lopsided (min, median, max) scale."""
    lo, med, hi = lo_med_hi
    return med + z / z_max * ((hi - med) if z >= 0 else (med - lo))


def value_to_z(v: float, lo_med_hi: tuple[float, float, float], z_max: float = POP.z_max) -> float:
    lo, med, hi = lo_med_hi
    return z_max * (v - med) / ((hi - med) if v >= med else (med - lo))


def sample_size(rng, height_z=None, weight_z=None) -> tuple[float, float]:
    """(height z, weight z) from a correlated, truncated bell curve. A (lo, hi)
    range for either one restricts the draw to that bucket."""
    rho = POP.correlation
    for _ in range(10000):
        hz = rng.standard_normal()
        wz = rho * hz + np.sqrt(1 - rho ** 2) * rng.standard_normal()
        if abs(hz) > POP.z_max or abs(wz) > POP.z_max:
            continue
        if height_z and not height_z[0] <= hz < height_z[1]:
            continue
        if weight_z and not weight_z[0] <= wz < weight_z[1]:
            continue
        return float(hz), float(wz)
    raise RuntimeError(f"could not sample a size in {height_z} x {weight_z}")


def median_size() -> tuple[float, float]:
    """(height cm, weight kg) of the median wrestler."""
    return POP.height_cm[1], POP.weight_kg[1]


# ---------------------------------------------------------------------- tags
def scalar_tag(tags: dict, kind: str, z: float) -> str:
    """The height / weight bucket tag whose z range holds z."""
    for t in tags.values():
        if t["kind"] == kind and t["z_range"][0] <= z < t["z_range"][1]:
            return t["id"]
    raise ValueError(f"no {kind} tag covers z={z:.2f}")


def special_tags(tags: dict) -> list[str]:
    return [t["id"] for t in tags.values() if t["kind"] == "special"]


HANDEDNESS_TAG = "handedness"


def hand_value(h) -> float:
    """A wrestler file's "handedness" ("right" / "left", or a number) as Athlete.handedness."""
    if isinstance(h, str):
        return {"right": 1.0, "left": -1.0}.get(h, 0.0)
    return float(h or 0.0)


def tag_effects(t: dict) -> list[tuple[str, float]]:
    """A tag's (effect, value) pairs: its independent effect (none for the size
    tags, whose size is the trait) and its dependent one."""
    out = []
    for part in ("independent", "dependent"):
        e = t.get(part)
        if e and e.get("effect"):
            out.append((e["effect"], float(e["value"])))
    return out


def apply_tag(mods: Modifiers, t: dict, scale: float = 1.0) -> Modifiers:
    for effect, value in tag_effects(t):
        mods = apply_effect(mods, effect, scale * value)
    return mods


def modifiers(tag_ids: list[str], tags: dict, handedness: float = 0.0, scale: float = 1.0) -> Modifiers:
    """The Modifiers of a wrestler with these tags (and this handedness), every
    effect scaled by `scale` (body randomization's difficulty)."""
    mods = Modifiers()
    for tid in tag_ids:
        mods = apply_tag(mods, tags[tid], scale)
    if handedness != 0 and HANDEDNESS_TAG in tags:
        mods = apply_tag(mods, tags[HANDEDNESS_TAG], scale)
    return mods


def make_athlete(name: str, height_cm: float, weight_kg: float, tag_ids: list[str], tags: dict,
                 skin=None, belt=None, face=None, handedness=0.0) -> Athlete:
    h = hand_value(handedness)
    return Athlete(name=name, body=body_for(height_cm / 100.0, weight_kg),
                   mods=modifiers(tag_ids, tags, h),
                   skin=tuple(skin) if skin else None, belt=tuple(belt) if belt else None,
                   face=tuple(face) if face else None, handedness=h)


def median_athlete() -> Athlete:
    """The untagged median wrestler the base policy is trained as."""
    h, w = median_size()
    return Athlete(name="median", body=body_for(h / 100.0, w))


# ---------------------------------------------------------------------- body randomization
# Domain randomization for the ladder (see scripts/ladder.py, BODY_DR): each
# episode the learner gets a made-up wrestler -- a size and a pair of special
# tags, like a real one -- with everything scaled toward the median by the
# body difficulty (0 = the median wrestler, 1 = the whole league). The policy sees the size and
# the tags' modifiers (env.observe's body block), so it can learn a style per
# body. On top come small hidden "nuisance" errors (friction, strength, speed),
# never shown to the policy, so it can't lean on exact physics values.
NUISANCE = {"foot_friction": 0.15, "hand_friction": 0.15, "strength_core": 0.08,
            "strength_arms": 0.08, "strength_legs": 0.08, "muscle_speed": 0.05}


# Training practises every region of the size plane alike (2026-11-21): the gate needs
# every eval body to pass, each counted the same, but the draws below alone put 56% of
# episodes in the median's region and 10-12% in each edge's, and rehearsal workers (which
# the body teacher doesn't steer) kept that mix: while recover trained, goto_facing faded
# where its practice was thinnest (giant and tiny 0.8 -> 0.3, median 0.8 -> 0.6). So with
# no region given, one is picked evenly first (REGION_EVEN; False: the old natural mix).
REGION_EVEN = True


def random_size_z(rng, difficulty: float, region: str | None = None) -> tuple[float, float]:
    """(height z, weight z) for a body-randomized episode. Half the draws come
    from the league's own bell curve, half spread evenly out to its edges (so
    the rare giants and tiny men get practised too), all scaled by `difficulty`.
    With a `region` (body_region's names: the body teacher's pick), draws are
    repeated until one lands in it, so within a region the spread is unchanged;
    without one, a region is picked evenly first (REGION_EVEN)."""
    zm = POP.z_max
    if region is None and REGION_EVEN:
        names = [b[0] for b in body_regions()]
        region = names[int(rng.integers(len(names)))]
    for _ in range(1000):
        if rng.random() < 0.5:
            hz, wz = sample_size(rng)
        else:
            rho = POP.correlation
            hz = rng.uniform(-zm, zm)
            wz = float(np.clip(rho * hz + np.sqrt(1 - rho ** 2) * rng.uniform(-zm, zm), -zm, zm))
        if region is None or body_region(hz, wz) == region:
            break
    return difficulty * hz, difficulty * wz


# Body regions (the body teacher's "types", sumo/teacher.py, train.py): the size
# plane (unscaled z, as random_size_z draws it before the difficulty) split by which
# eval body (eval_bodies at difficulty 1) a size is nearest, so a region that fails
# its gate eval can be practised more in training. Scaling by the difficulty
# doesn't move a size between regions.
def body_regions() -> list[tuple[str, float, float]]:
    return eval_bodies(1.0)


def body_region(hz: float, wz: float) -> str:
    """The region of an unscaled size: the nearest eval body's name."""
    return min(body_regions(), key=lambda b: (hz - b[1]) ** 2 + (wz - b[2]) ** 2)[0]


_REGION_SHARES: dict | None = None


def region_shares() -> dict[str, float]:
    """Each region's share of random_size_z's draws (its nominal share; a fixed-seed
    count, the same on every call): about even since REGION_EVEN."""
    global _REGION_SHARES
    if _REGION_SHARES is None:
        rng = np.random.default_rng(12345)
        n = 20000
        counts = {b[0]: 0 for b in body_regions()}
        for _ in range(n):
            counts[body_region(*random_size_z(rng, 1.0))] += 1
        _REGION_SHARES = {k: round(v / n, 4) for k, v in counts.items()}
    return dict(_REGION_SHARES)


def scaled_modifiers(tag_ids: list[str], tags: dict, difficulty: float, handedness: float = 0.0) -> Modifiers:
    return modifiers(tag_ids, tags, handedness, difficulty)


def size_athlete(hz: float, wz: float, mods: Modifiers | None = None, name: str = "random",
                 handedness: float = 0.0) -> Athlete:
    return Athlete(name=name, body=body_for(z_to_value(hz, POP.height_cm) / 100.0, z_to_value(wz, POP.weight_kg)),
                   mods=mods or Modifiers(), handedness=handedness)


# Body randomization's handedness draw: lefties as often as righties (the mirror
# loss makes them each other's mirror image anyway), and some with no dominant
# side, the Tinkerer's baseline for handedness.
HANDED_SHARES = {-1.0: 0.4, 0.0: 0.2, 1.0: 0.4}


def random_handedness(rng) -> float:
    return float(rng.choice(list(HANDED_SHARES), p=list(HANDED_SHARES.values())))


def random_mods(rng, difficulty: float, tags: dict, hz: float, wz: float,
                nuisance: bool = True, handedness: float = 0.0) -> tuple[Modifiers, Modifiers]:
    """Modifiers for a made-up wrestler of size (hz, wz): their size tags and two
    random special tags (and handedness), effects scaled by `difficulty`. Returns
    (real, shown): the real ones carry the hidden nuisance errors as well."""
    specials = special_tags(tags)
    picks = list(rng.choice(specials, 2, replace=False)) if len(specials) >= 2 else specials
    ids = [scalar_tag(tags, "height", hz), scalar_tag(tags, "weight", wz), *picks]
    shown = scaled_modifiers(ids, tags, difficulty, handedness)
    real = shown
    if nuisance:
        real = replace(shown, **{f: getattr(shown, f) * float(np.exp(rng.uniform(-s, s)))
                                 for f, s in NUISANCE.items()})
    return real, shown


def random_athlete(rng, difficulty: float, tags: dict, nuisance: bool = True,
                   region: str | None = None) -> tuple[Athlete, Modifiers]:
    """A made-up wrestler for body randomization at `difficulty`: (the athlete the
    physics uses, the modifiers the policy is shown); its size from `region`, if
    given (body_region)."""
    hz, wz = random_size_z(rng, difficulty, region)
    hand = random_handedness(rng)
    real, shown = random_mods(rng, difficulty, tags, hz, wz, nuisance, hand)
    return size_athlete(hz, wz, real, handedness=hand), shown


def eval_bodies(difficulty: float) -> list[tuple[str, float, float]]:
    """The bodies a body-randomized rung is judged on at `difficulty`, as (name,
    height z, weight z): the median, the biggest and smallest of the league,
    and a tall-light and a short-heavy build."""
    zm = POP.z_max
    d = difficulty
    return [("median", 0.0, 0.0), ("giant", d * zm, d * zm), ("tiny", -d * zm, -d * zm),
            ("tall_light", d * 2.0, -d * 1.0), ("short_heavy", -d * 2.0, d * 1.0)]


def body_named(name: str) -> Athlete:
    """An eval body by name (eval_bodies at difficulty 1), or `pNN`: both height and weight at
    the league's NNth percentile (train.py --bodies, scripts/lift_lab.py)."""
    from statistics import NormalDist
    for n, hz, wz in eval_bodies(1.0):
        if n == name:
            return size_athlete(hz, wz, name=n)
    if not (name.startswith("p") and name[1:].isdigit()):
        raise SystemExit(f"unknown body {name!r}: an eval body or pNN")
    p, zm = int(name[1:]) / 100.0, POP.z_max
    z = -zm if p <= 0 else zm if p >= 1 else max(-zm, min(zm, NormalDist().inv_cdf(p)))
    return size_athlete(z, z, name=name)


def body_z(a: Athlete) -> tuple[float, float]:
    """An athlete's (height z, weight z) on the league's scale."""
    return value_to_z(100.0 * a.body.height, POP.height_cm), value_to_z(a.body.mass, POP.weight_kg)


def wrestler_tags(w: dict) -> list[str]:
    t = w["tags"]
    return [t["height"], t["weight"], *t["special"]]


def athlete(w: dict, tags: dict, stables: dict | None = None) -> Athlete:
    belt = stables[w["stable"]].get("belt_rgb") if stables and w.get("stable") in stables else None
    face = (w["eyes"], w["mouth"]) if w.get("eyes") and w.get("mouth") else None
    return make_athlete(w["id"], w["height_cm"], w["weight_kg"], wrestler_tags(w), tags, w.get("skin_rgb"), belt, face,
                        w.get("handedness", 0.0))


def resolve_athlete(spec: str) -> Athlete:
    """'median', or a wrestler id from data/wrestlers."""
    if spec == "median":
        return median_athlete()
    wrestlers = load_wrestlers()
    if spec not in wrestlers:
        raise SystemExit(f"unknown wrestler '{spec}' (have: median, {', '.join(wrestlers)})")
    return athlete(wrestlers[spec], load_tags(), load_stables())


# ---------------------------------------------------------------------- looks
OUTTIE_SHARE = 0.10   # of people with an outie belly button (the rest are innies)
LEFT_SHARE = 0.10     # of people who are left-handed
BODY_HAIR_SHARE = 0.25   # of wrestlers with back hair, split evenly over the styles
BODY_HAIR_DIR = os.path.join(os.path.dirname(DATA_DIR), "assets", "body_hair")
# age at debut: normal, median 24, kept to 17..30 (makuuchi debuts run
# early 20s, the odd teenager, a few late starters out of university / amateur ranks)
START_AGE = {"median": 24.0, "sd": 3.0, "min": 17, "max": 30}
BASHO_PER_YEAR = 6


def draw_starting_age(rng) -> int:
    while True:
        a = round(float(rng.normal(START_AGE["median"], START_AGE["sd"])))
        if START_AGE["min"] <= a <= START_AGE["max"]:
            return a


def age(w: dict, day: int | None = None) -> int:
    """Wrestler file `w`'s age in whole years on canon day `day` (default: the
    calendar's today, canon_time.Calendar.today)."""
    cal = canon_time.calendar()
    return canon_time.years_between(cal.born(w["id"], w), cal.today() if day is None else day)


def assign_ages(rng, wrestlers: list[dict], debut: str = "0-01-01"):
    """Give every wrestler without one a "born" date (a starting age drawn from
    START_AGE, years before their debut, on a day of the year from the id) and a
    "debut" (the day they joined the makuuchi), placed after "stable". A file
    still carrying the old "starting_age" keeps the birthday it implied."""
    for w in wrestlers:
        if "born" in w and "debut" in w:
            continue
        d0 = canon_time.parse(w.get("debut", debut))
        if "born" in w:
            born = w["born"]
        elif "starting_age" in w:
            born = canon_time.fmt(canon_time.birth_fallback(w["id"], w["starting_age"]))
        else:
            y = canon_time.civil_from_days(d0)[0] - draw_starting_age(rng)
            born = canon_time.fmt(canon_time.birth_fallback(w["id"], -y))
        items = [(k, v) for k, v in w.items() if k not in ("starting_age", "sim_years", "born", "debut")]
        at = next((j + 1 for j, (key, _) in enumerate(items) if key == "stable"), len(items))
        w.clear()
        w.update(items[:at] + [("born", born), ("debut", canon_time.fmt(d0))] + items[at:])

# The wrestlers' Memphis skin hues (godot_viewer/style.gd MEMPHIS_SKIN, kept the same): a new
# wrestler's "skin_rgb" is a point along it, which the viewer draws as is.
SKIN_GRADIENT = ["#ffc98b", "#ffab8a", "#f78f9b", "#e48dc6", "#b896ea",
                 "#8fa2f2", "#6fb6e6", "#5fc4c0", "#6fc79a"]


# ---------------------------------------------------------------------- career stats
# Read from the history entries' tallies (honbasho.HISTORY_TALLIES); entries
# from before those were kept count toward W / L / D only.
KACHI_KOSHI = 8           # wins in a basho for a winning record (as honbasho.KACHI_KOSHI)
STYLE_MIN_WINS = 8        # technique wins before a fighting style is named
STYLE_SECOND = 0.6        # a second style is named too if it has this share of the first's wins
STRIKER_SHARE = 0.2       # the top this share of the roster by smack per bout are strikers
STRIKER_MIN_BOUTS = 10    # bouts with strike tallies needed to be ranked for it


def career(w: dict) -> dict:
    """Wrestler file `w`'s career totals: wins, losses, draws, basho, yusho,
    kachi_koshi (basho with KACHI_KOSHI+ wins), the
    kimarite won and lost by (id -> count), and over the bouts with strike tallies
    (`tallied`): strikes, smack_dealt, smack_taken, seconds."""
    c = {"wins": 0, "losses": 0, "draws": 0, "basho": 0, "yusho": 0, "kachi_koshi": 0, "kimarite_won": {}, "kimarite_lost": {},
         "tallied": 0, "strikes": 0, "smack_dealt": 0.0, "smack_taken": 0.0, "seconds": 0.0}
    for h in w.get("history", []):
        for k in ("wins", "losses", "draws"):
            c[k] += h.get(k, 0)
        c["basho"] += 1
        c["yusho"] += bool(h.get("yusho"))
        c["kachi_koshi"] += h.get("wins", 0) >= KACHI_KOSHI
        for k in ("kimarite_won", "kimarite_lost"):
            for kim, n in h.get(k, {}).items():
                c[k][kim] = c[k].get(kim, 0) + n
        if "smack_dealt" in h:
            c["tallied"] += h.get("wins", 0) + h.get("losses", 0) + h.get("draws", 0)
            for k in ("strikes", "smack_dealt", "smack_taken", "seconds"):
                c[k] += h.get(k, 0)
    return c


def load_kimarite() -> dict:
    """data/kimarite.json: {"categories", "styles", "kimarite"}."""
    with open(os.path.join(DATA_DIR, "kimarite.json"), encoding="utf-8") as fh:
        return json.load(fh)


def top_kimarite(w: dict, n: int = 3, lost: bool = False) -> list[tuple[str, int]]:
    """The `n` kimarite `w` won by most (or `lost` to most), [(id, count)], most first."""
    k = career(w)["kimarite_lost" if lost else "kimarite_won"]
    return sorted(k.items(), key=lambda kv: (-kv[1], kv[0]))[:n]


def fighting_style(w: dict, kimarite: dict | None = None) -> list[str]:
    """`w`'s fighting style: the style ids (data/kimarite.json "styles") of the
    kimarite they win by most, one or two (the second if close, STYLE_SECOND);
    [] until they have STYLE_MIN_WINS technique wins. Fouls and non-techniques
    count toward none."""
    style_of = {k["id"]: k["style"] for k in (kimarite or load_kimarite())["kimarite"]}
    count: dict[str, int] = {}
    for kim, n in career(w)["kimarite_won"].items():
        st = style_of.get(kim, "none")
        if st != "none":
            count[st] = count.get(st, 0) + n
    if sum(count.values()) < STYLE_MIN_WINS:
        return []
    ranked = sorted(count, key=lambda st: -count[st])
    return ranked[:1] + [st for st in ranked[1:2] if count[st] >= STYLE_SECOND * count[ranked[0]]]


def smack_per_bout(w: dict) -> float | None:
    """Mean smacking force `w` lands per bout, or None with too few tallied bouts."""
    c = career(w)
    return c["smack_dealt"] / c["tallied"] if c["tallied"] >= STRIKER_MIN_BOUTS else None


def strikers(wrestlers: dict) -> set[str]:
    """Ids of the top STRIKER_SHARE (at least one) of the wrestlers rated for smack
    per bout (smack_per_bout), hardest hitters first."""
    rates = {wid: r for wid, w in wrestlers.items() if (r := smack_per_bout(w)) is not None and r > 0}
    if not rates:
        return set()
    n = max(1, round(STRIKER_SHARE * len(rates)))
    return set(sorted(rates, key=lambda wid: -rates[wid])[:n])


def skin_tone(t: float) -> list[float]:
    """Colour at t in [0, 1] along the skin gradient, as rgb 0..1."""
    cols = np.array([[int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)] for h in SKIN_GRADIENT])
    x = np.clip(t, 0, 1) * (len(cols) - 1)
    i = min(int(x), len(cols) - 2)
    c = cols[i] + (x - i) * (cols[i + 1] - cols[i])
    return [round(float(v), 3) for v in c]


GENERIC_EPITHETS = ["Black", "White", "Red", "Golden", "Silver", "Sparkling", "Dead", "Silent",
                    "Lonely", "Thundering", "Hidden", "Iron", "Proud", "Crimson", "Pale", "Wild"]


def load_kanji() -> dict:
    with open(os.path.join(DATA_DIR, "kanji.json"), encoding="utf-8") as fh:
        return json.load(fh)


def shikona_kanji(name: str, kanji: dict | None = None) -> str:
    """The kanji form of an english shikona ("Ashen Mountain" -> 灰山): each
    word's kanji from data/kanji.json, run together. Raises KeyError on a word
    with none, so new epithets / nouns get one."""
    kanji = kanji or load_kanji()
    epithet, noun = name.rsplit(" ", 1)
    return kanji["epithets"][epithet] + kanji["nouns"][noun]


def make_moniker(rng, w: dict, tags: dict, stable: dict, taken: set[str]) -> str:
    """An english shikona: an epithet (from the wrestler's own tags, their
    stable, or a general pool) and a noun from their stable's theme. Prefers
    words nobody in `taken` uses yet."""
    own = [e for tid in wrestler_tags(w) for e in tags[tid].get("epithets", [])]
    pools = [own, stable.get("epithets", []), GENERIC_EPITHETS]
    nouns = stable["nouns"]
    used = {word for name in taken for word in name.rsplit(" ", 1)}
    for attempt in range(2000):
        r = rng.random()
        pool = pools[0] if r < 0.5 and own else pools[1] if r < 0.8 else pools[2]
        epithet, noun = pool[rng.integers(len(pool))], nouns[rng.integers(len(nouns))]
        name = f"{epithet} {noun}"
        if name in taken or (attempt < 1000 and (epithet in used or noun in used)):
            continue
        return name
    raise RuntimeError("ran out of unique monikers; add nouns or epithets")


# ---------------------------------------------------------------------- roster
def unique_pairs(rng, ids: list[str], n: int) -> list[tuple[str, str]]:
    """n distinct unordered pairs of ids, spreading usage as evenly as possible."""
    all_pairs = list(itertools.combinations(ids, 2))
    if n > len(all_pairs):
        raise ValueError(f"{len(ids)} special tags give only {len(all_pairs)} pairs, need {n}")
    cap = int(np.ceil(2 * n / len(ids)))
    for _ in range(1000):
        order = rng.permutation(len(all_pairs))
        use = dict.fromkeys(ids, 0)
        out = []
        for k in order:
            a, b = all_pairs[k]
            if use[a] < cap and use[b] < cap:
                out.append((a, b))
                use[a] += 1
                use[b] += 1
                if len(out) == n:
                    return out
    raise RuntimeError("could not spread special-tag pairs evenly")


def generate_roster(rng, n: int = 42) -> tuple[list[dict], dict]:
    """New wrestlers, split evenly over every stable in data/stables. Returns
    (wrestlers, stables with their member lists filled in)."""
    tags, stables = load_tags(), load_stables()
    if not stables:
        raise SystemExit("no stables in data/stables")
    if n % len(stables):
        raise SystemExit(f"{n} wrestlers don't split evenly over {len(stables)} stables")
    pairs = unique_pairs(rng, special_tags(tags), n)
    stable_ids = list(stables)
    slots = np.repeat(stable_ids, n // len(stables))
    rng.shuffle(slots)
    for s in stables.values():
        s["members"] = []
    wrestlers, taken = [], set()
    for i in range(n):
        hz, wz = sample_size(rng)
        w = {
            "id": None, "shikona": None, "shikona_kanji": None, "stable": str(slots[i]),
            "height_cm": round(z_to_value(hz, POP.height_cm), 1),
            "weight_kg": round(z_to_value(wz, POP.weight_kg), 1),
            "height_z": round(hz, 3), "weight_z": round(wz, 3),
            "skin_rgb": skin_tone(rng.random()),
            "tags": {"height": scalar_tag(tags, "height", hz), "weight": scalar_tag(tags, "weight", wz),
                     "special": sorted(pairs[i])},
            "eyes": None, "mouth": None,  # face art, assigned by hand
            "outtie": False,
            "rank": None,
            "history": [],
            "injuries": [],
        }
        name = make_moniker(rng, w, tags, stables[w["stable"]], taken)
        taken.add(name)
        w["shikona"], w["id"] = name, slug(name)
        w["shikona_kanji"] = shikona_kanji(name)
        stables[w["stable"]]["members"].append(w["id"])
        wrestlers.append(w)
    # drawn last, so the rest of a seeded roster is unchanged
    for i in rng.choice(n, round(n * OUTTIE_SHARE), replace=False):
        wrestlers[i]["outtie"] = True
    assign_body_hair(rng, wrestlers)
    assign_ages(rng, wrestlers)
    assign_handedness(rng, wrestlers)
    return wrestlers, stables


def assign_handedness(rng, wrestlers: list[dict]):
    """Give every wrestler without one a "handedness": about LEFT_SHARE of them
    "left" (at least one in any group of 5+), the rest "right". Placed after the
    other looks ("body_hair" / "outtie")."""
    todo = [w for w in wrestlers if "handedness" not in w]
    if not todo:
        return
    n_left = round(len(todo) * LEFT_SHARE)
    if n_left == 0 and len(todo) >= 5:
        n_left = 1
    lefties = set(rng.choice(len(todo), n_left, replace=False).tolist()) if n_left else set()
    for i, w in enumerate(todo):
        items = list(w.items())
        at = next((j + 1 for j, (key, _) in reversed(list(enumerate(items)))
                   if key in ("body_hair", "outtie")), len(items))
        w.clear()
        w.update(items[:at] + [("handedness", "left" if i in lefties else "right")] + items[at:])


def body_hair_styles() -> list[str]:
    """The body hair styles there's art for: assets/body_hair/<style>.png."""
    if not os.path.isdir(BODY_HAIR_DIR):
        return []
    return sorted(f[:-4] for f in os.listdir(BODY_HAIR_DIR) if f.endswith(".png"))


def assign_body_hair(rng, wrestlers: list[dict]):
    """Give about BODY_HAIR_SHARE of `wrestlers` back hair, the same number in each
    style; the rest have no "body_hair" key. Replaces any earlier assignment."""
    styles = body_hair_styles()
    for w in wrestlers:
        w.pop("body_hair", None)
    if not styles:
        return
    each = max(1, round(len(wrestlers) * BODY_HAIR_SHARE / len(styles)))
    picks = rng.choice(len(wrestlers), min(each * len(styles), len(wrestlers)), replace=False)
    for k, i in enumerate(picks):
        w = wrestlers[i]
        style = styles[k % len(styles)]
        # keep it beside the other looks ("outtie"), not after the history
        items = list(w.items())
        at = next((j + 1 for j, (key, _) in enumerate(items) if key == "outtie"), len(items))
        w.clear()
        w.update(items[:at] + [("body_hair", style)] + items[at:])
