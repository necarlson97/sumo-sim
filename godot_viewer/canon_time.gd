extends RefCounted
## Canon time: when things happened in the league's story, apart from when they
## were simulated. The GDScript twin of sumo/canon_time.py, whose docstring is
## the full description; scripts/canon_check.py checks the two agree.
##
## Sim events keep sim keys (basho N, day D, the Kth bout that day). The
## hand-edited data/canon/calendar.json maps those to canon dates, so moving,
## omitting or reordering basho, days or bouts is an edit there. Dates are day
## numbers, days since 0-01-01 (year 0 is the league's first, negative years
## before it), proleptic Gregorian. An instant is a Vector2 (day number, slot):
## Vector2 compares x then y, so `a < b` orders instants. Queries count an event
## only if its instant is strictly before the cutoff: a bout's own instant means
## "just before this bout", start_of(day) "before anything that day" (a morning
## dohyo-iri), end_of(day) "after everything that day".
##
##   var t := CanonTime.start_of(CanonTime.parse("1-08-01"))
##   CanonLedger.shared().injured_at("dead_newt", t)    # ["ankle_l"] or []
##
## CanonLedger (canon_ledger.gd) answers the questions up to a cutoff: records,
## ranks, bouts, and conditions (conditions.gd: injuries, bruises, the clay).

const Roster = preload("res://roster_data.gd")

const BASHO_DAYS := 15
const PLAYOFF_SLOT := 1000.0
const MONTH_NAMES := ["January", "February", "March", "April", "May", "June", "July", "August",
	"September", "October", "November", "December"]
const BASHO_NAMES := {1: "Hatsu", 3: "Haru", 5: "Natsu", 7: "Nagoya", 9: "Aki", 11: "Kyushu"}
const SEASONS := ["winter", "winter", "spring", "spring", "spring", "summer", "summer", "summer",
	"autumn", "autumn", "autumn", "winter"]
const DEFAULTS := {"months": [1, 3, 5, 7, 9, 11], "first_year": 0, "start_weekday": 6, "start_week": 2}

var data: Dictionary
var defaults: Dictionary

static var _shared = null


func _init(calendar: Dictionary = {}) -> void:
	data = calendar
	defaults = DEFAULTS.duplicate()
	defaults.merge(data.get("default", {}), true)


## The data/canon calendar, loaded once (reload: read again).
static func shared(reload := false):
	if _shared == null or reload:
		_shared = load("res://canon_time.gd").new(_read(Roster.dir().path_join("canon").path_join("calendar.json")))
	return _shared


static func _read(path: String) -> Dictionary:
	if not FileAccess.file_exists(path):
		return {}
	var d = JSON.parse_string(FileAccess.get_file_as_string(path))
	return d if d is Dictionary else {}


# ------------------------------------------------------------------ dates
## a / b rounded down (GDScript's int / truncates toward zero).
static func fdiv(a: int, b: int) -> int:
	var q := a / b
	if a % b != 0 and ((a < 0) != (b < 0)):
		q -= 1
	return q


## Day number of y-m-d, 0 on 0-01-01.
static func days_from_civil(y: int, m: int, d: int) -> int:
	if m <= 2:
		y -= 1
	var era := fdiv(y, 400)
	var yoe := y - era * 400
	var doy := fdiv(153 * (m + (-3 if m > 2 else 9)) + 2, 5) + d - 1
	var doe := yoe * 365 + fdiv(yoe, 4) - fdiv(yoe, 100) + doy
	return era * 146097 + doe + 60


## [y, m, d] of day number n.
static func civil_from_days(n: int) -> Array:
	var z := n - 60
	var era := fdiv(z, 146097)
	var doe := z - era * 146097
	var yoe := fdiv(doe - fdiv(doe, 1460) + fdiv(doe, 36524) - fdiv(doe, 146096), 365)
	var doy := doe - (365 * yoe + fdiv(yoe, 4) - fdiv(yoe, 100))
	var mp := fdiv(5 * doy + 2, 153)
	var d := doy - fdiv(153 * mp + 2, 5) + 1
	var m := mp + (3 if mp < 10 else -9)
	return [yoe + era * 400 + (1 if m <= 2 else 0), m, d]


## 0 Monday .. 6 Sunday.
static func weekday(n: int) -> int:
	return posmod(n + 5, 7)


static func is_leap(y: int) -> bool:
	return posmod(y, 4) == 0 and (posmod(y, 100) != 0 or posmod(y, 400) == 0)


static func month_days(y: int, m: int) -> int:
	return [31, 29 if is_leap(y) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]


## "Y-MM-DD" (Y may be negative) -> day number.
static func parse(s: String) -> int:
	var neg := s.begins_with("-")
	var p := (s.substr(1) if neg else s).split("-")
	return days_from_civil(-int(p[0]) if neg else int(p[0]), int(p[1]), int(p[2]))


## Day number -> "Y-MM-DD".
static func fmt(n: int) -> String:
	var c := civil_from_days(n)
	return "%d-%02d-%02d" % c


## Day number -> "14 May, year 3".
static func pretty(n: int) -> String:
	var c := civil_from_days(n)
	return "%d %s, year %d" % [c[2], MONTH_NAMES[c[1] - 1], c[0]]


static func season(n: int) -> String:
	return SEASONS[civil_from_days(n)[1] - 1]


static func add_months(n: int, months: int) -> int:
	var c := civil_from_days(n)
	var k: int = c[0] * 12 + (c[1] - 1) + months
	var y2 := fdiv(k, 12)
	var m2 := posmod(k, 12) + 1
	return days_from_civil(y2, m2, mini(c[2], month_days(y2, m2)))


## Day number n plus "8m" / "45d" / "2w" / "1y".
static func add_duration(n: int, dur: String) -> int:
	var k := int(dur.left(-1))
	match dur.right(1):
		"d": return n + k
		"w": return n + 7 * k
		"m": return add_months(n, k)
		"y": return add_months(n, 12 * k)
	push_error("canon_time: bad duration %s" % dur)
	return n


static func start_of(day: int) -> Vector2:
	return Vector2(day, -INF)


static func end_of(day: int) -> Vector2:
	return Vector2(day, INF)


## Whole years from day a to day b (an age).
static func years_between(a: int, b: int) -> int:
	var ca := civil_from_days(a)
	var cb := civil_from_days(b)
	var before: bool = cb[1] < ca[1] or (cb[1] == ca[1] and cb[2] < ca[2])
	return cb[0] - ca[0] - (1 if before else 0)


static func nth_weekday(y: int, m: int, wd: int, k: int) -> int:
	var first := days_from_civil(y, m, 1)
	return first + posmod(wd - weekday(first), 7) + 7 * (k - 1)


## No "born" anywhere (old files): starting_age years before 0-01-01, on a day of the year
## from the id (sum of its code points x 37, mod 365).
static func birth_fallback(wid: String, starting_age: float) -> int:
	var s := 0
	for i in wid.length():
		s += wid.unicode_at(i)
	return days_from_civil(-int(round(starting_age)), 1, 1) + (s * 37) % 365


# ------------------------------------------------------------------ the calendar
func _entry(basho: int) -> Dictionary:
	return data.get("basho", {}).get(str(basho), {})


func omitted(basho: int) -> bool:
	return bool(_entry(basho).get("omit", false))


## Day number of day 1 of basho `basho`.
func basho_start(basho: int) -> int:
	var e := _entry(basho)
	if e.has("start"):
		return parse(str(e["start"]))
	var months: Array = defaults["months"]
	var y: int = int(defaults["first_year"]) + fdiv(basho - 1, months.size())
	var m: int = int(months[posmod(basho - 1, months.size())])
	return nth_weekday(y, m, int(defaults["start_weekday"]), int(defaults["start_week"]))


func basho_name(basho: int) -> String:
	var e := _entry(basho)
	if e.has("name"):
		return str(e["name"])
	var c := civil_from_days(basho_start(basho))
	return "%s %d" % [BASHO_NAMES.get(c[1], MONTH_NAMES[c[1] - 1]), c[0]]


## Day number sim day `day` of basho `basho` is shown on (playoffs on the last day).
func day_of(basho: int, day: int) -> int:
	var d := mini(day, BASHO_DAYS)
	return basho_start(basho) + int(_entry(basho).get("days", {}).get(str(d), d)) - 1


## The instant of the bout-th bout (0-based) of sim day `day`, or the start of
## that day for bout -1; Vector2(NAN, NAN) if the basho is omitted (is_valid()).
func instant(basho: int, day: int, bout := -1) -> Vector2:
	if omitted(basho):
		return Vector2(NAN, NAN)
	var n := day_of(basho, day)
	if bout < 0:
		return start_of(n)
	if day > BASHO_DAYS:
		return Vector2(n, PLAYOFF_SLOT * (day - BASHO_DAYS) + bout)
	var slots: Dictionary = _entry(basho).get("slots", {}).get(str(day), {})
	return Vector2(n, float(slots.get(str(bout), bout)))


static func is_valid(t: Vector2) -> bool:
	return not is_nan(t.x)


## Day number wrestler `wid` (file `w`) was born on.
func born(wid: String, w: Dictionary) -> int:
	var births: Dictionary = data.get("births", {})
	if births.has(wid):
		return parse(str(births[wid]))
	if w.has("born"):
		return parse(str(w["born"]))
	return birth_fallback(wid, float(w.get("starting_age", 21)))


func age_at(wid: String, w: Dictionary, t: Vector2) -> int:
	return years_between(born(wid, w), int(t.x))


## Day number wrestler `wid` (file `w`) joined the makuuchi on: the calendar's
## "debuts", else the file's "debut", else 1 January of first_year (the founding).
func debut(wid: String, w: Dictionary) -> int:
	var debuts: Dictionary = data.get("debuts", {})
	if debuts.has(wid):
		return parse(str(debuts[wid]))
	if w.has("debut"):
		return parse(str(w["debut"]))
	return days_from_civil(int(defaults["first_year"]), 1, 1)


func events() -> Array:
	return data.get("events", []).duplicate()
