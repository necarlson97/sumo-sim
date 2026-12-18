extends RefCounted
## Everything that happened, in canon order, for questions up to a cutoff:
## "on 2 July year 0, what was this wrestler's record", "what rank were they
## then", "who had they beaten by then". Bouts come from the basho result files
## (data/honbasho/basho_NNN.json, sumo/honbasho.py save_result: every day's
## bouts in order, then playoff rounds), ranks from the wrestler files;
## canon_time.gd dates each through the calendar, so calendar edits show up on
## the next shared(true) with nothing re-exported. Omitted basho never count.
## Injuries, bruises, rashes and the clay's marks are conditions (conditions.gd,
## data/canon/conditions.json) derived from each bout's measurements ("measure"
## in its entry: sumo/measure.py), never stored.
##
## A cutoff is an instant (canon_time.gd): counted are events strictly before it.
##
##   var led := CanonLedger.shared()
##   var t := CanonTime.end_of(CanonTime.parse("0-07-02"))
##   led.record_at("dead_newt", t)        # {"wins", "losses", "draws", "basho", "yusho", ...}
##   led.basho_record_at("dead_newt", t)  # the basho running then, so far
##   led.rank_at("dead_newt", t)          # "M3E" or ""
##   led.injured_at("dead_newt", t)       # ["ankle_l"]: active "wrap" conditions' areas
##   led.conditions_at("dead_newt", t)    # every active condition (onsets: conditions.gd)
##   led.skin_at("dead_newt", Conditions.after_bout(bout_t))   # bruises, blood, rashes after a bout
##   led.dohyo_at(t)                      # the clay's dents and skids then
##
## Replays in a vacuum (a training or probe episode, no basho): from_replays()
## builds a ledger of just those, read from their head lines (measurements.gd);
## each is a bout on day 0 in the given order, its wrestlers named by meta east /
## west, else their card name, else their prefix:
##
##   var led := CanonLedger.from_replays(["F:/r/goto_1234.json"])
##   led.conditions_at(led.ids()[0], led.after_last())
##
## A basho without its result file (fought before results were saved) counts
## from the wrestler's history instead, all at once at the end of its last day.

const CanonTime = preload("res://canon_time.gd")
const Roster = preload("res://roster_data.gd")
const Conditions = preload("res://conditions.gd")
const Measurements = preload("res://measurements.gd")

const KACHI_KOSHI := 8

var cal
var bouts := {}         # wrestler id -> [bout entry], in canon order
var bashos := {}        # basho number -> result file dict (only the fields needed)
var _wrestlers := {}    # id -> file, read on first use
var conds               # conditions.gd
var onsets := {}        # wrestler id -> [onset], resolved (conditions.gd)
var dohyo := {}         # basho number -> [onset], resolved (a vacuum ledger: 0)
var _last := Vector2(-INF, -INF)    # the latest bout's instant

static var _shared = null


## Built from data/ with the shared calendar (reload: read files and calendar again).
static func shared(reload := false):
	if _shared == null or reload:
		_shared = load("res://canon_ledger.gd").new(CanonTime.shared(reload), {}, {}, Conditions.shared(reload))
	return _shared


## `calendar`: a canon_time.gd instance. `results`: basho number -> result dict,
## to build from given data (tests); empty: read data/honbasho/.
## `conditions`: a conditions.gd (default: the shared one); `vacuum`: start empty
## (from_replays) rather than reading data/honbasho/.
func _init(calendar, results := {}, wrestlers := {}, conditions = null, vacuum := false) -> void:
	cal = calendar
	conds = conditions if conditions != null else Conditions.shared()
	_wrestlers = wrestlers.duplicate()
	if results.is_empty() and not vacuum:
		results = _read_results()
	for b in results:
		_add_basho(int(b), results[b])
	_finish()


func _finish() -> void:
	for id in bouts:
		bouts[id].sort_custom(func(a, c): return a["t"] < c["t"])
	for id in onsets:
		onsets[id] = conds.resolve(onsets[id])
	for b in dohyo:
		dohyo[b] = conds.resolve(dohyo[b])


## A ledger of just these replays (see the top), from their head lines; a
## replay without one (older than the measurements) is left out with a warning:
## scripts/measure_replays.py gives old replays one.
static func from_replays(paths: Array, calendar = null, conditions = null):
	var led = load("res://canon_ledger.gd").new(calendar if calendar != null else CanonTime.shared(),
		{}, {}, conditions, true)
	for i in paths.size():
		var head: Dictionary = Measurements.read_head(str(paths[i]))
		if head.is_empty():
			push_warning("canon_ledger: %s has no measurements (scripts/measure_replays.py)" % paths[i])
			continue
		var meta: Dictionary = head.get("meta", {})
		var ws: Array = head.get("wrestlers", [])
		var ids := []
		for k in ws.size():
			var side := "east" if k == 0 else "west"
			if meta.has(side):
				ids.append(str(meta[side]))
			elif ws[k].get("name") != null:
				ids.append(str(ws[k]["name"]))
			else:
				ids.append(str(ws[k]["prefix"]))
		while ids.size() < 2:
			ids.append("")
		var b := {"east": ids[0], "west": ids[1], "winner": null, "how": meta.get("how"),
			"kimarite": meta.get("kimarite"), "measure": [head]}
		var w = meta.get("winner")
		if (w is float or w is int) and int(w) < 2:
			b["winner"] = ids[int(w)]
		led._add_bout(0, Vector2(0, i), b, false, INF, 0, i)
	led._finish()
	return led


## Every wrestler id in the ledger.
func ids() -> Array:
	return bouts.keys()


## The instant just after the latest bout.
func after_last() -> Vector2:
	return Conditions.after_bout(_last)


static func _read_results() -> Dictionary:
	var out := {}
	var d := Roster.dir().path_join("honbasho")
	if not DirAccess.dir_exists_absolute(d):
		return out
	for f in DirAccess.get_files_at(d):
		if f.begins_with("basho_") and f.ends_with(".json"):
			var r = JSON.parse_string(FileAccess.get_file_as_string(d.path_join(f)))
			if r is Dictionary:
				out[int(r.get("basho", int(f.get_basename().trim_prefix("basho_"))))] = r
	return out


func _add_basho(basho: int, r: Dictionary) -> void:
	bashos[basho] = {"banzuke": r.get("banzuke", {}), "yusho": str(r.get("yusho", ""))}
	if cal.omitted(basho):
		return
	var days: Array = r.get("days", [])
	for di in days.size():
		_add_day(basho, di + 1, days[di], false)
	var playoff: Array = r.get("playoff", [])
	for pi in playoff.size():
		_add_day(basho, CanonTime.BASHO_DAYS + pi + 1, playoff[pi], true)


func _add_day(basho: int, day: int, day_bouts: Array, playoff: bool) -> void:
	var end: float = cal.day_of(basho, CanonTime.BASHO_DAYS) + 1
	for i in day_bouts.size():
		_add_bout(basho, cal.instant(basho, day, i), day_bouts[i], playoff, end, day, i)


## One bout entry at instant t: its record rows and its measurements' conditions.
func _add_bout(basho: int, t: Vector2, b: Dictionary, playoff: bool, basho_end: float, day: int, i: int) -> void:
	if _last < t:
		_last = t
	for m in b.get("measure", []):
		for k in 2:
			var wid := str(b.get(["east", "west"][k], ""))
			if not onsets.has(wid):
				onsets[wid] = []
			onsets[wid].append_array(conds.bout_onsets(m, t, k, basho_end))
		if not dohyo.has(basho):
			dohyo[basho] = []
		dohyo[basho].append_array(conds.bout_onsets(m, t, -1, basho_end))
	for side in ["east", "west"]:
		var me := str(b.get(side, ""))
		var opp := str(b.get("west" if side == "east" else "east", ""))
		var winner = b.get("winner")
		var e := {"t": t, "basho": basho, "day": day, "bout": i, "opponent": opp, "side": side,
			"result": "draw" if winner == null else ("win" if str(winner) == me else "loss"),
			"how": b.get("how"), "kimarite": b.get("kimarite"), "playoff": playoff}
		if not bouts.has(me):
			bouts[me] = []
		bouts[me].append(e)


func wrestler(id: String) -> Dictionary:
	if not _wrestlers.has(id):
		_wrestlers[id] = Roster.load_entry("wrestlers", id)
	return _wrestlers[id]


## Wrestler `id`'s bouts before instant t, oldest first (playoffs included,
## flagged "playoff").
func bouts_before(id: String, t: Vector2) -> Array:
	var out := []
	for e in bouts.get(id, []):
		if not e["t"] < t:
			break
		out.append(e)
	return out


## Career totals before instant t: wins, losses, draws (playoffs left out, as
## in the history), basho (started), yusho and kachi_koshi (of basho finished),
## kimarite_won / kimarite_lost (id -> count).
func record_at(id: String, t: Vector2) -> Dictionary:
	var r := {"wins": 0, "losses": 0, "draws": 0, "basho": 0, "yusho": 0, "kachi_koshi": 0,
		"kimarite_won": {}, "kimarite_lost": {}}
	var seen := {}
	for e in bouts_before(id, t):
		seen[e["basho"]] = true
		if not e["playoff"]:
			_count(r, e)
	for h in wrestler(id).get("history", []):
		var b := int(h.get("basho", 0))
		if cal.omitted(b):
			continue
		var finished: bool = cal.instant(b, CanonTime.BASHO_DAYS, -1).x < t.x
		if not bashos.has(b) and finished:      # no result file: the history, at the basho's end
			seen[b] = true
			for k in ["wins", "losses", "draws"]:
				r[k] += int(h.get(k, 0))
			for k in ["kimarite_won", "kimarite_lost"]:
				for kim in h.get(k, {}):
					r[k][kim] = int(r[k].get(kim, 0)) + int(h[k][kim])
		if finished:
			r["yusho"] += 1 if h.get("yusho", false) else 0
			r["kachi_koshi"] += 1 if int(h.get("wins", 0)) >= KACHI_KOSHI else 0
	r["basho"] = seen.size()
	return r


## The record in the basho running (or last run) at instant t, up to t:
## {"basho", "wins", "losses", "draws"}; basho 0 if none had started.
func basho_record_at(id: String, t: Vector2) -> Dictionary:
	var b := basho_at(t)
	var r := {"basho": b, "wins": 0, "losses": 0, "draws": 0, "kimarite_won": {}, "kimarite_lost": {}}
	for e in bouts_before(id, t):
		if e["basho"] == b and not e["playoff"]:
			_count(r, e)
	return r


static func _count(r: Dictionary, e: Dictionary) -> void:
	match e["result"]:
		"win": r["wins"] += 1
		"loss": r["losses"] += 1
		_: r["draws"] += 1
	if e["result"] != "draw" and e["kimarite"] != null:
		var k: Dictionary = r["kimarite_won" if e["result"] == "win" else "kimarite_lost"]
		k[e["kimarite"]] = int(k.get(e["kimarite"], 0)) + 1


## Every basho number the calendar or data knows of (result files, histories).
func known_basho() -> Array:
	var s := {}
	for b in bashos:
		s[b] = true
	for b in cal.data.get("basho", {}):
		s[int(b)] = true
	for id in _all_ids():
		for h in wrestler(id).get("history", []):
			s[int(h.get("basho", 0))] = true
	var out := s.keys()
	out.sort()
	return out


func _all_ids() -> Array:
	if _wrestlers.is_empty():
		_wrestlers = Roster.all_wrestlers()
	return _wrestlers.keys()


## The latest (not omitted) basho whose first day is on or before instant t's
## day, 0 if none.
func basho_at(t: Vector2) -> int:
	var best := 0
	var best_start := -INF
	for b in known_basho():
		if b <= 0 or cal.omitted(b):
			continue
		var s: int = cal.basho_start(b)
		if s <= t.x and s > best_start:
			best = b
			best_start = s
	return best


## Wrestler `id`'s rank in the basho running (or last run) at instant t, from
## their history ("" if they weren't in it).
func rank_at(id: String, t: Vector2) -> String:
	var b := basho_at(t)
	for h in wrestler(id).get("history", []):
		if int(h.get("basho", 0)) == b:
			return str(h.get("rank", ""))
	return str(bashos.get(b, {}).get("banzuke", {}).get(id, ""))


## "Today" when nothing more specific is asked (cards, posed wrestlers between
## basho): the calendar's "today" ("Y-MM-DD") if it sets one, else the morning
## after the latest basho's last day, else the first basho's first morning.
func now() -> Vector2:
	if cal.data.has("today"):
		return CanonTime.start_of(CanonTime.parse(str(cal.data["today"])))
	var last := 0
	for b in known_basho():
		if b > last and not cal.omitted(b):
			last = b
	if last == 0:
		return CanonTime.start_of(cal.basho_start(1))
	return CanonTime.start_of(cal.day_of(last, CanonTime.BASHO_DAYS) + 1)


## The instant a replay's meta is set at: a bout replay's basho / day / "index"
## (its bout that day; the day's start without one), else now().
func at_meta(meta: Dictionary) -> Vector2:
	if meta.has("basho") and meta.has("day"):
		var t: Vector2 = cal.instant(int(meta["basho"]), int(meta["day"]), int(meta.get("index", -1)))
		if CanonTime.is_valid(t):
			return t
	return now()


## Wrestler `id`'s conditions active at instant t (onsets, conditions.gd), only
## `look`'s if given ("wrap", "bruise", ...).
func conditions_at(id: String, t: Vector2, look := "") -> Array:
	return Conditions.active(onsets.get(id, []), t, look)


## Every condition wrestler `id` had before instant t, healed or not, oldest first.
func history_at(id: String, t: Vector2) -> Array:
	return onsets.get(id, []).filter(func(o): return o["t"] < t)


## The areas wrestler `id` has wrapped at instant t (active "wrap" conditions), each once.
func injured_at(id: String, t: Vector2) -> Array:
	var out := []
	for o in conditions_at(id, t, "wrap"):
		if not out.has(o["group"]):
			out.append(o["group"])
	return out


## What wrestler `id`'s skin shows at instant t: active bruise / blood / rash
## conditions (each with its entry: part, local spot, ...; its age is t.x - its t.x).
func skin_at(id: String, t: Vector2) -> Array:
	return conditions_at(id, t).filter(func(o): return str(o["look"]) in ["bruise", "blood", "rash"])


## The clay's marks at instant t: the active dohyo conditions (dents, skids) of
## the basho running then (a vacuum ledger: all its replays').
func dohyo_at(t: Vector2) -> Array:
	return Conditions.active(dohyo.get(0 if dohyo.has(0) else basho_at(t), []), t)


func age_at(id: String, t: Vector2) -> int:
	return cal.age_at(id, wrestler(id), t)


## Who ran stable `stable_id` at instant t: the wrestler id of the latest of its file's
## `masters` ([{"wrestler", "from": "Y-MM-DD"}]) to have taken over by then, else its
## first one (a moment before the records start); "" for a stable with none. Their file
## (wrestler(id)) is a prior wrestler's, data/wrestlers/prior/.
func stablemaster_at(stable_id: String, t: Vector2) -> String:
	var ms = Roster.load_entry("stables", stable_id).get("masters", [])
	if not ms is Array or ms.is_empty():
		return ""
	var best := ""
	var best_from := -INF
	for m in ms:
		var from := float(CanonTime.parse(str(m.get("from", "-9999-01-01"))))
		if CanonTime.start_of(int(from)) <= t and from > best_from:
			best = str(m.get("wrestler", ""))
			best_from = from
	return best if best != "" else str(ms[0].get("wrestler", ""))


## Stable `stable_id`'s master today (now()), as stablemaster_at.
func stablemaster(stable_id: String) -> String:
	return stablemaster_at(stable_id, now())
