"""Canon time: when things happened in the league's story, apart from when they
were simulated.

The sim numbers its events: basho N, day D, the Kth bout that day. Those sim
keys never change. Canon time is a mapping laid over them, kept in one hand-edited
file, data/canon/calendar.json, so "basho 5 never happened", "basho 6 was in May
instead" or "swap days 3 and 4" is a line or two there and nothing else moves.
Nothing written by the sim stores a canon date; everything is resolved through the
calendar when asked.

Dates are proleptic Gregorian with a real year 0 (the league's first year) and
negative years before it (a wrestler born in -23). A date is held as a day number,
days since 0-01-01, converted with Hinnant's days_from_civil / civil_from_days, so
no datetime library (none of which take year 0) is involved. Written down a date
is "Y-MM-DD": "0-01-08", "-23-02-01".

An instant is (day number, slot): the slot orders things within a day (a bout's
is its order that day, the calendar can move one). Every query takes a cutoff
instant and counts an event only if it is strictly before it, so:
  * a bout's own instant asks "just before this bout" (its own injuries don't count);
  * start_of(day) asks "before anything that day" (a morning dohyo-iri);
  * end_of(day) asks "after everything that day".

The calendar (every key optional):
  "default": how basho without an entry are placed: "months" (six a year, odd
             months), "first_year" (0) and "start_weekday" (6, Sunday) +
             "start_week" (2): the second Sunday of the month. Basho 1 is the first
             month of first_year, basho 7 the first of the next year, and so on.
  "basho":   {"N": {"start": "Y-MM-DD", "omit": true, "name": "...",
             "days": {"3": 4, "4": 3}, "slots": {"3": {"5": -1}}}}
             start moves the basho; omit means it didn't happen (its bouts and
             injuries never count); days maps a sim day to the canon day it is
             shown on (1 = the start date); slots gives a bout (sim day -> its
             index that day) another slot (any number, -1 to go first, 2.5 to sit
             between the 3rd and 4th).
  "births":  {"wrestler_id": "Y-MM-DD"} overrides a wrestler file's "born", which
             overrides the fallback (old files): starting_age years before
             0-01-01, on a day of the year from the id (birth_fallback).
  "debuts":  {"wrestler_id": "Y-MM-DD"} overrides a wrestler file's "debut" (the
             day they joined the makuuchi), which overrides the fallback: 1
             January of first_year, the league's founding.
  "events":  [{"date": "Y-MM-DD", "what": "...", "who": ["id", ...]}] canon-only
             happenings: "what" starting "retire" or "death" ends a wrestler's
             time in the league (the timeline viewer reads them so); anything
             else is shown as told.
  "today":   "Y-MM-DD", the story's present: what cards, the timeline viewer
             and the like open on and count up to. Unset, it follows the sim: the
             morning after the latest basho with a result file, else the first
             basho's first morning (Calendar.today, canon_ledger.gd now()).

Nothing time-dependent about a wrestler is stored as a number that has to be
kept up: their age comes from "born", their time in the league from "debut"
(and a retirement or death event), so moving a date moves everything after it.

Injuries and the like are conditions (sumo/conditions.py): derived from the
bouts' measurements at their instants here, never stored.

The viewer has the same thing in GDScript (godot_viewer/canon_time.gd, plus
canon_ledger.gd for records up to a cutoff); scripts/canon_check.py checks both
agree on a fixture.
"""
from __future__ import annotations

import json
import math
import os

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
CANON_DIR = os.path.join(DATA_DIR, "canon")

BASHO_DAYS = 15
PLAYOFF_SLOT = 1000.0     # playoff round R's bouts are on the last day at slot R * this + index
MONTH_NAMES = ("January", "February", "March", "April", "May", "June", "July", "August",
               "September", "October", "November", "December")
BASHO_NAMES = {1: "Hatsu", 3: "Haru", 5: "Natsu", 7: "Nagoya", 9: "Aki", 11: "Kyushu"}
SEASONS = {12: "winter", 1: "winter", 2: "winter", 3: "spring", 4: "spring", 5: "spring",
           6: "summer", 7: "summer", 8: "summer", 9: "autumn", 10: "autumn", 11: "autumn"}
DEFAULTS = {"months": [1, 3, 5, 7, 9, 11], "first_year": 0, "start_weekday": 6, "start_week": 2}


# ---------------------------------------------------------------------- dates
def days_from_civil(y: int, m: int, d: int) -> int:
    """Day number of y-m-d (proleptic Gregorian), 0 on 0-01-01."""
    y -= m <= 2
    era = y // 400                      # floor division (Hinnant truncates in C)
    yoe = y - era * 400
    doy = (153 * (m + (-3 if m > 2 else 9)) + 2) // 5 + d - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe + 60      # Hinnant counts from 0000-03-01


def civil_from_days(n: int) -> tuple[int, int, int]:
    """(y, m, d) of day number n."""
    z = n - 60
    era = z // 146097
    doe = z - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    d = doy - (153 * mp + 2) // 5 + 1
    m = mp + (3 if mp < 10 else -9)
    return yoe + era * 400 + (m <= 2), m, d


def weekday(n: int) -> int:
    """0 Monday .. 6 Sunday (0-01-01 was a Saturday, as 2000-01-01)."""
    return (n + 5) % 7


def is_leap(y: int) -> bool:
    return y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)


def month_days(y: int, m: int) -> int:
    return (31, 29 if is_leap(y) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)[m - 1]


def parse(s: str) -> int:
    """'Y-MM-DD' (Y may be negative) -> day number."""
    neg = s.startswith("-")
    y, m, d = (int(p) for p in (s[1:] if neg else s).split("-"))
    return days_from_civil(-y if neg else y, m, d)


def fmt(n: int) -> str:
    """Day number -> 'Y-MM-DD'."""
    y, m, d = civil_from_days(n)
    return f"{y}-{m:02d}-{d:02d}"


def pretty(n: int) -> str:
    """Day number -> '14 May, year 3'."""
    y, m, d = civil_from_days(n)
    return f"{d} {MONTH_NAMES[m - 1]}, year {y}"


def season(n: int) -> str:
    return SEASONS[civil_from_days(n)[1]]


def add_months(n: int, months: int) -> int:
    """Day number n moved by whole months, the day clamped to the month's length."""
    y, m, d = civil_from_days(n)
    k = y * 12 + (m - 1) + months
    y2, m2 = k // 12, k % 12 + 1
    return days_from_civil(y2, m2, min(d, month_days(y2, m2)))


def add_duration(n: int, dur: str) -> int:
    """Day number n plus '8m' / '45d' / '2w' / '1y'."""
    k, unit = int(dur[:-1]), dur[-1]
    if unit == "d":
        return n + k
    if unit == "w":
        return n + 7 * k
    if unit == "m":
        return add_months(n, k)
    if unit == "y":
        return add_months(n, 12 * k)
    raise ValueError(f"bad duration {dur!r}")


def start_of(day: int) -> tuple:
    return (day, -math.inf)


def end_of(day: int) -> tuple:
    return (day, math.inf)


def years_between(a: int, b: int) -> int:
    """Whole years from day a to day b (an age)."""
    ya, ma, da = civil_from_days(a)
    yb, mb, db = civil_from_days(b)
    return yb - ya - ((mb, db) < (ma, da))


def nth_weekday(y: int, m: int, wd: int, k: int) -> int:
    """Day number of the kth weekday wd (0 Monday) of y-m."""
    first = days_from_civil(y, m, 1)
    return first + (wd - weekday(first)) % 7 + 7 * (k - 1)


def birth_fallback(wid: str, starting_age: float) -> int:
    """A wrestler with no "born" anywhere: starting_age years before 0-01-01, on a
    day of the year picked from the id (sum of its code points x 37, mod 365)."""
    jan1 = days_from_civil(-int(round(starting_age)), 1, 1)
    return jan1 + (sum(ord(c) for c in wid) * 37) % 365


# ---------------------------------------------------------------------- the calendar
def _load(name: str, path: str | None) -> dict:
    path = path or os.path.join(CANON_DIR, name)
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


class Calendar:
    """data/canon/calendar.json (or the given dict / path)."""

    def __init__(self, calendar: dict | str | None = None, _unused=None):
        self.data = calendar if isinstance(calendar, dict) else _load("calendar.json", calendar)
        self.defaults = {**DEFAULTS, **self.data.get("default", {})}

    def _entry(self, basho: int) -> dict:
        return self.data.get("basho", {}).get(str(basho), {})

    def omitted(self, basho: int) -> bool:
        return bool(self._entry(basho).get("omit"))

    def basho_start(self, basho: int) -> int:
        """Day number of day 1 of basho `basho`."""
        e = self._entry(basho)
        if "start" in e:
            return parse(e["start"])
        months = self.defaults["months"]
        y = self.defaults["first_year"] + (basho - 1) // len(months)
        m = months[(basho - 1) % len(months)]
        return nth_weekday(y, m, self.defaults["start_weekday"], self.defaults["start_week"])

    def basho_name(self, basho: int) -> str:
        e = self._entry(basho)
        if "name" in e:
            return e["name"]
        y, m, _ = civil_from_days(self.basho_start(basho))
        return f"{BASHO_NAMES.get(m, MONTH_NAMES[m - 1])} {y}"

    def day(self, basho: int, day: int) -> int:
        """Day number sim day `day` of basho `basho` is shown on (playoffs, day
        past BASHO_DAYS, are on the last day)."""
        canon = int(self._entry(basho).get("days", {}).get(str(min(day, BASHO_DAYS)), min(day, BASHO_DAYS)))
        return self.basho_start(basho) + canon - 1

    def instant(self, basho: int, day: int, bout: int | None = None) -> tuple | None:
        """(day number, slot) of the bout-th bout (0-based) of sim day `day`, or
        the start of that day without a bout; None if the basho is omitted."""
        if self.omitted(basho):
            return None
        n = self.day(basho, day)
        if bout is None:
            return start_of(n)
        if day > BASHO_DAYS:
            return (n, PLAYOFF_SLOT * (day - BASHO_DAYS) + bout)
        slot = self._entry(basho).get("slots", {}).get(str(day), {}).get(str(bout), bout)
        return (n, float(slot))

    def born(self, wid: str, w: dict) -> int:
        """Day number wrestler `wid` (file `w`) was born on."""
        if wid in self.data.get("births", {}):
            return parse(self.data["births"][wid])
        if "born" in w:
            return parse(w["born"])
        return birth_fallback(wid, w.get("starting_age", 21))

    def age_at(self, wid: str, w: dict, t: tuple) -> int:
        return years_between(self.born(wid, w), t[0])

    def debut(self, wid: str, w: dict) -> int:
        """Day number wrestler `wid` (file `w`) joined the makuuchi on."""
        if wid in self.data.get("debuts", {}):
            return parse(self.data["debuts"][wid])
        if "debut" in w:
            return parse(w["debut"])
        return days_from_civil(self.defaults["first_year"], 1, 1)

    def today(self, results_dir: str | None = None) -> int:
        """The story's present (a day number): the calendar's "today", else the
        morning after the latest (not omitted) basho with a result file
        (data/honbasho/basho_NNN.json), else the first basho's first day. As
        canon_ledger.gd now(), which also counts basho known only from histories."""
        if "today" in self.data:
            return parse(self.data["today"])
        d = results_dir or os.path.join(DATA_DIR, "honbasho")
        fought = [int(f[6:-5]) for f in (os.listdir(d) if os.path.isdir(d) else [])
                  if f.startswith("basho_") and f.endswith(".json") and f[6:-5].isdigit()]
        fought = [b for b in fought if not self.omitted(b)]
        if not fought:
            return self.basho_start(1)
        return self.day(max(fought), BASHO_DAYS) + 1

    def events(self) -> list[dict]:
        return list(self.data.get("events", []))


_default: Calendar | None = None


def calendar() -> Calendar:
    """The data/canon calendar, loaded once."""
    global _default
    if _default is None:
        _default = Calendar()
    return _default
