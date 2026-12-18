extends RefCounted
## The canon as a timeline (timeline_viewer.gd draws it): every banzuke with the
## day it took effect, each stable's standing in it, each wrestler's span in the
## league, and every event worth a bubble, all derived on the spot from the
## canon ledger (canon_ledger.gd: result files, histories, conditions), the
## calendar (canon_time.gd) and the wrestler and stable files. Nothing here is
## stored: edit the calendar (move a basho, a birth, a debut, add a retirement)
## and the next load lays everything out again.
##
## Time is canon day numbers (days since 0-01-01). `today` is the story's present
## (the ledger's now(): the calendar's "today", else just after the latest basho);
## with `future` off, nothing after it exists: no banzuke published later, no
## event dated later, and a wrestler who retires later is still in the league.
##
## A banzuke takes effect BANZUKE_LEAD days before its basho's first day (the
## real one is published about two weeks ahead). A wrestler's slot is their place
## in the banzuke in effect (0 = the top); between their debut and the first
## banzuke they are on, they hold that banzuke's place. They leave the league at
## a calendar event whose "what" starts "retire" or "death" ("who": [id]), at a
## file's "retired" / "died" date, or when a banzuke comes out without them,
## whichever is first. A stable's standing is the mean place of its members on
## the banzuke (ties: the better best place, then the id); stables keep the first
## banzuke's order back to the timeline's start.
##
## An event: {"day": the date it happened (visibility, hover), "x": the day it is
## drawn at, "kind", "icons": [icon names], "stable": the stable line it sits on
## in the stable view ("" none), "wrestler": the wrestler line in the wrestler
## view ("" none), "title", "lines": [text], "basho"}. Icon names are assets/icons/
## file names, or "stable:<id>" for a stable's icon.

const CanonTime = preload("res://canon_time.gd")
const Ledger = preload("res://canon_ledger.gd")
const Roster = preload("res://roster_data.gd")
const BanzukeData = preload("res://banzuke_data.gd")
const Tegata = preload("res://tegata.gd")
const Conditions = preload("res://conditions.gd")
const MapOverlay = preload("res://world_map_overlay.gd")

const BANZUKE_LEAD := 13          # days before day 1 a banzuke takes effect
const LEAVE_WORDS := ["retire", "death", "died"]

var cal
var led
var today: int
var future := false
var stables := []           # [{id, name, color, hue}], by id
var stable_index := {}      # id -> index in stables
var wrestlers := {}         # id -> {id, shikona, stable, color, born, debut, leave, leave_why}
var banzukes := []          # [{basho, day, order: [ids], labels: {id: label}}], by day
var standings := []         # per banzuke: [stable ids, best first]
var events := []            # see the top
var first_day := 0          # the earliest thing on the timeline
var last_day := 0           # the latest (past today only with future)
var _sanyaku_n := -1        # sanyaku_slots(), once worked out


## From data/ (the shared calendar and ledger, read again). `today_s`: "Y-MM-DD"
## for another present ("" the ledger's now()).
static func load_canon(today_s := "", show_future := false):
	var led = Ledger.shared(true)
	return load("res://canon_timeline.gd").new(led, today_s, show_future)


func _init(ledger, today_s := "", show_future := false) -> void:
	led = ledger
	cal = led.cal
	future = show_future
	today = CanonTime.parse(today_s) if today_s != "" else int(led.now().x)
	_read_stables()
	_read_wrestlers()
	_read_banzukes()
	_read_leaves()
	_read_standings()
	_add_births_debuts()
	_add_basho_events()
	_add_promotions()
	_add_kinboshi()
	_add_injuries()
	_add_calendar_events()
	if not future:
		events = events.filter(func(e): return e["day"] <= today)
	events.sort_custom(func(a, b): return a["x"] < b["x"])
	first_day = today
	for id in wrestlers:
		first_day = mini(first_day, wrestlers[id]["born"])
	for e in events:
		first_day = mini(first_day, int(e["x"]))
	last_day = today
	if future:
		for e in events:
			last_day = maxi(last_day, int(ceil(e["x"])))
		for b in banzukes:
			last_day = maxi(last_day, int(b["day"]))


# ------------------------------------------------------------------ reading
func _read_stables() -> void:
	for st in BanzukeData.load_stables():
		var col: Color = MapOverlay.stable_colour(st)      # the subway's: every hue at one value
		stable_index[str(st["id"])] = stables.size()
		stables.append({"id": str(st["id"]), "name": str(st.get("name", st["id"])), "color": col,
			"arena": str(st.get("arena", ""))})


func _read_wrestlers() -> void:
	for id in led._all_ids():
		var w: Dictionary = led.wrestler(id)
		if w.is_empty():
			continue
		var leave := INF
		for k in ["retired", "died"]:
			if w.has(k):
				leave = minf(leave, CanonTime.parse(str(w[k])))
		wrestlers[id] = {"id": id, "shikona": str(w.get("shikona", id)), "stable": str(w.get("stable", "")),
			"color": Tegata.hue_for(w), "born": cal.born(id, w), "debut": cal.debut(id, w),
			"leave": leave, "leave_why": "retired" if leave < INF else ""}


## Every basho's banzuke (its result file's, else the histories' ranks), then the
## wrestler files' ranks as the next basho's (the banzuke out now).
func _read_banzukes() -> void:
	var last := 0
	for b in led.known_basho():
		if b <= 0 or cal.omitted(b):
			continue
		var labels := {}
		var res: Dictionary = led.bashos.get(b, {}).get("banzuke", {})
		for id in res:
			labels[str(id)] = str(res[id])
		if labels.is_empty():
			for id in wrestlers:
				for h in led.wrestler(id).get("history", []):
					if int(h.get("basho", 0)) == b and str(h.get("rank", "")).length() >= 3:
						labels[id] = str(h["rank"])
		if labels.is_empty():
			continue
		_add_banzuke(b, labels)
		last = maxi(last, b)
	var nxt := last + 1
	while cal.omitted(nxt):
		nxt += 1
	var labels := {}
	for id in wrestlers:
		var r = led.wrestler(id).get("rank")
		if r is String and r.length() >= 3:
			labels[id] = r
	if not labels.is_empty():
		_add_banzuke(nxt, labels)
	banzukes.sort_custom(func(a, c): return a["day"] < c["day"])
	if not future:
		banzukes = banzukes.filter(func(z): return z["day"] <= today or z == banzukes[0])


func _add_banzuke(b: int, labels: Dictionary) -> void:
	var order: Array = labels.keys().filter(func(id): return wrestlers.has(id))
	order.sort_custom(func(x, y):
		var kx := BanzukeData.sort_key(labels[x])
		var ky := BanzukeData.sort_key(labels[y])
		return kx < ky if kx != ky else str(x) < str(y))
	banzukes.append({"basho": b, "day": cal.basho_start(b) - BANZUKE_LEAD, "order": order, "labels": labels})


## Leaving: calendar retire / death events, then a banzuke without them.
func _read_leaves() -> void:
	for e in cal.events():
		var what := str(e.get("what", "")).to_lower()
		for word in LEAVE_WORDS:
			if what.begins_with(word):
				for id in e.get("who", []):
					if wrestlers.has(id) and e.has("date"):
						var d := CanonTime.parse(str(e["date"]))
						if d < wrestlers[id]["leave"]:
							wrestlers[id]["leave"] = d
							wrestlers[id]["leave_why"] = "died" if word != "retire" else "retired"
	for i in range(1, banzukes.size()):
		var prev: Array = banzukes[i - 1]["order"]
		for id in prev:
			if not banzukes[i]["order"].has(id) and banzukes[i]["day"] < wrestlers[id]["leave"]:
				wrestlers[id]["leave"] = banzukes[i]["day"]
				wrestlers[id]["leave_why"] = "left the banzuke"


func _read_standings() -> void:
	for z in banzukes:
		var sum := {}
		var n := {}
		var best := {}
		for i in z["order"].size():
			var s: String = wrestlers[z["order"][i]]["stable"]
			sum[s] = float(sum.get(s, 0.0)) + i
			n[s] = int(n.get(s, 0)) + 1
			best[s] = mini(int(best.get(s, 1 << 30)), i)
		var ids: Array = stables.map(func(st): return st["id"])
		var mean := func(s): return sum[s] / n[s] if n.has(s) else INF
		ids.sort_custom(func(a, c):
			var ma: float = mean.call(a)
			var mc: float = mean.call(c)
			if ma != mc:
				return ma < mc
			var ba: int = best.get(a, 1 << 30)
			var bc: int = best.get(c, 1 << 30)
			return ba < bc if ba != bc else a < c)
		var means := {}
		for s in ids:
			means[s] = mean.call(s)
		standings.append({"order": ids, "mean": means})


# ------------------------------------------------------------------ lines
## [[day, slot]] for a stable line: its place in each banzuke's standings.
func stable_track(sid: String) -> Array:
	var out := []
	for i in banzukes.size():
		var p: int = standings[i]["order"].find(sid)
		if out.is_empty() or out[-1][1] != p:
			out.append([-INF if out.is_empty() else banzukes[i]["day"], p])
	if out.is_empty():
		out.append([-INF, stable_index.get(sid, 0)])
	return out


## [[day, slot]] for a wrestler: their place on each banzuke they are on (the
## first from their debut).
func wrestler_track(id: String) -> Array:
	var out := []
	for z in banzukes:
		var p: int = z["order"].find(id)
		if p < 0:
			continue
		if out.is_empty() or out[-1][1] != p:
			out.append([-INF if out.is_empty() else z["day"], p])
	return out


## The wrestler's line: [start, leave] (leave INF while in the league), start
## their debut or, if later, the first banzuke they are on (a newcomer joins the
## lines when a banzuke places them; until then their slot is someone else's).
func span(id: String) -> Vector2:
	var w: Dictionary = wrestlers[id]
	var start := float(w["debut"])
	for z in banzukes:
		if z["order"].has(id):
			start = maxf(start, z["day"])
			break
	return Vector2(start, w["leave"])


func banzuke_at(day: float) -> int:
	var k := 0
	for i in banzukes.size():
		if banzukes[i]["day"] <= day:
			k = i
	return k


func label_at(id: String, day: float) -> String:
	var k := banzuke_at(day)
	for i in range(k, -1, -1):
		if banzukes[i]["labels"].has(id):
			return banzukes[i]["labels"][id]
	for z in banzukes:
		if z["labels"].has(id):
			return z["labels"][id]
	return ""


## Sanyaku and up (yokozuna, ozeki, sekiwake, komusubi): a label above maegashira.
static func is_sanyaku(label: String) -> bool:
	return label != "" and "YOSK".contains(label[0])


## How many of banzuke `z` are sanyaku and up (its order puts them first).
static func sanyaku_count(z: Dictionary) -> int:
	if not z.has("sanyaku"):
		var n := 0
		for id in z["order"]:
			if is_sanyaku(str(z["labels"].get(id, ""))):
				n += 1
		z["sanyaku"] = n
	return z["sanyaku"]


## The most sanyaku any banzuke has.
func sanyaku_slots() -> int:
	if _sanyaku_n < 0:
		_sanyaku_n = 1
		for z in banzukes:
			_sanyaku_n = maxi(_sanyaku_n, sanyaku_count(z))
	return _sanyaku_n


## [[day, slot]] for a wrestler in the top view: their place while in the top `n`, else `n`
## (just under the bottom, where the line fades out); [] if never in the top `n`.
func top_track(id: String, n: int) -> Array:
	var out := []
	var ever := false
	for z in banzukes:
		var p: int = z["order"].find(id)
		if p < 0:
			continue
		if p >= n:
			p = n
		else:
			ever = true
		if out.is_empty() or out[-1][1] != p:
			out.append([-INF if out.is_empty() else z["day"], p])
	return out if ever else []


func slots() -> int:
	var n := 0
	for z in banzukes:
		n = maxi(n, z["order"].size())
	return n


# ------------------------------------------------------------------ events
func _ev(day: float, kind: String, icons: Array, stable: String, wrestler: String, title: String,
		lines: Array, x := NAN, basho := 0) -> Dictionary:
	var e := {"day": day, "x": day if is_nan(x) else x, "kind": kind, "icons": icons, "stable": stable,
		"wrestler": wrestler, "title": title, "lines": lines, "basho": basho}
	events.append(e)
	return e


func _name(id: String) -> String:
	return wrestlers[id]["shikona"] if wrestlers.has(id) else id


func _stable_name(sid: String) -> String:
	return stables[stable_index[sid]]["name"] if stable_index.has(sid) else sid


func _add_births_debuts() -> void:
	for id in wrestlers:
		var w: Dictionary = wrestlers[id]
		_ev(w["born"], "birth", ["baby"], w["stable"], "", "Born: " + w["shikona"],
			[_stable_name(w["stable"])])
		var first_rank := label_at(id, w["debut"])
		_ev(w["debut"], "debut", ["sparkle"], w["stable"], id, "Debut: " + w["shikona"],
			["Joins the makuuchi at %d" % cal.age_at(id, led.wrestler(id), CanonTime.start_of(w["debut"])),
			Roster.rank_name(first_rank)], span(id).x)
		if w["leave"] < INF and w["leave_why"] != "left the banzuke":
			var died: bool = w["leave_why"] == "died"
			_ev(w["leave"], "death" if died else "retire", ["skull" if died else "do not"], w["stable"], id,
				("Died: " if died else "Retired: ") + w["shikona"],
				["Aged %d" % cal.age_at(id, led.wrestler(id), CanonTime.start_of(int(w["leave"])))])


## Each basho on a banzuke: its host (the stable's icon) and, once fought, the
## yusho (trophy), both drawn at its last day; a host stable that won its own
## basho gets one bubble with both.
func _add_basho_events() -> void:
	var st_list := BanzukeData.load_stables()
	for z in banzukes:
		var b: int = z["basho"]
		var first: int = cal.basho_start(b)
		var last: int = cal.day_of(b, CanonTime.BASHO_DAYS)
		var host: Dictionary = BanzukeData.host(st_list, b)
		var hid := str(host.get("id", ""))
		var winner := _yusho(b)
		var host_e := {}
		if hid != "":
			host_e = _ev(z["day"], "host", ["stable:" + hid], hid, "", "Host: " + cal.basho_name(b),
				["%s hosts at %s" % [_stable_name(hid), str(host.get("arena", ""))],
				"%s to %s" % [CanonTime.pretty(first), CanonTime.pretty(last)]], last, b)
		if winner == "" or not wrestlers.has(winner):
			continue
		var r := _basho_record(winner, b)
		var perfect: bool = r["losses"] == 0 and r["draws"] == 0 and r["wins"] >= CanonTime.BASHO_DAYS
		var icons := ["trophy icon"] + (["star"] if perfect else [])
		var lines := ["%s, %s" % [_name(winner), Roster.rank_name(str(z["labels"].get(winner, "")))],
			"%d-%d%s" % [r["wins"], r["losses"], " (zensho yusho)" if perfect else ""]]
		var sid: String = wrestlers[winner]["stable"]
		if sid == hid and not host_e.is_empty():
			host_e["icons"].append_array(icons)
			host_e["kind"] = "host_yusho"
			host_e["title"] += ": won at home"
			host_e["lines"] = lines + host_e["lines"]
			_ev(last, "yusho", icons, "", winner, "Yusho: " + cal.basho_name(b), lines, last, b)
		else:
			_ev(last, "yusho", icons, sid, winner, "Yusho: " + cal.basho_name(b), lines, last, b)


func _yusho(b: int) -> String:
	var y := str(led.bashos.get(b, {}).get("yusho", ""))
	if y != "":
		return y
	for id in wrestlers:
		for h in led.wrestler(id).get("history", []):
			if int(h.get("basho", 0)) == b and h.get("yusho", false):
				return id
	return ""


func _basho_record(id: String, b: int) -> Dictionary:
	var r := {"wins": 0, "losses": 0, "draws": 0}
	var any := false
	for e in led.bouts.get(id, []):
		if e["basho"] == b and not e["playoff"]:
			any = true
			r[{"win": "wins", "loss": "losses"}.get(e["result"], "draws")] += 1
	if not any:
		for h in led.wrestler(id).get("history", []):
			if int(h.get("basho", 0)) == b:
				for k in r:
					r[k] = int(h.get(k, 0))
	return r


## Into or out of the titled ranks between one banzuke and the next.
func _add_promotions() -> void:
	const TITLE := {"Y": "Yokozuna", "O": "Ozeki"}
	for i in range(1, banzukes.size()):
		var z: Dictionary = banzukes[i]
		var before: Dictionary = banzukes[i - 1]["labels"]
		for id in z["order"]:
			if not before.has(id):
				continue
			var a: String = str(before[id])[0]
			var c: String = str(z["labels"][id])[0]
			if a == c:
				continue
			var up := "YOSKM".find(c) < "YOSKM".find(a)
			if up and TITLE.has(c):
				_ev(z["day"], "promotion", ["chevrons"], wrestlers[id]["stable"], id,
					"Promoted to %s: %s" % [TITLE[c], _name(id)],
					["On the banzuke for " + cal.basho_name(z["basho"])], NAN, z["basho"])
			elif not up and TITLE.has(a) and not TITLE.has(c):
				_ev(z["day"], "demotion", ["chevron single"], wrestlers[id]["stable"], id,
					"Loses the rank of %s: %s" % [TITLE[a], _name(id)],
					["On the banzuke for " + cal.basho_name(z["basho"])], NAN, z["basho"])


## A maegashira beating a yokozuna.
func _add_kinboshi() -> void:
	for id in led.bouts:
		if not wrestlers.has(id):
			continue
		for e in led.bouts[id]:
			if e["result"] != "win" or e["playoff"]:
				continue
			var z: Dictionary = _banzuke_of(e["basho"])
			var me := str(z.get("labels", {}).get(id, ""))
			var opp := str(z.get("labels", {}).get(e["opponent"], ""))
			if me.begins_with("M") and opp.begins_with("Y"):
				_ev(e["t"].x, "kinboshi", ["star"], wrestlers[id]["stable"], id, "Kinboshi: " + _name(id),
					["Beat Yokozuna %s (%s)" % [_name(e["opponent"]), str(e.get("kimarite", "") if e.get("kimarite") else "")],
					"%s, day %d" % [cal.basho_name(e["basho"]), e["day"]]], NAN, e["basho"])


func _banzuke_of(b: int) -> Dictionary:
	for z in banzukes:
		if z["basho"] == b:
			return z
	return {}


## Joint injuries (the "wrap" conditions), one bubble per onset; the line shows
## the time out ("end").
func _add_injuries() -> void:
	for id in led.onsets:
		if not wrestlers.has(id):
			continue
		for o in led.onsets[id]:
			if str(o.get("look", "")) != "wrap":
				continue
			var e := _ev(o["t"].x, "injury", ["hit"], wrestlers[id]["stable"], id,
				"Injury: %s, %s" % [_name(id), Roster.area_name(str(o["group"])).to_lower()],
				["%s, healed by %s" % [str(o.get("severity", "")).capitalize(), CanonTime.pretty(int(o["end"]))]])
			e["end"] = o["end"]


## Calendar events not already read as a leaving: shown as told.
func _add_calendar_events() -> void:
	for e in cal.events():
		var what := str(e.get("what", ""))
		var leave := false
		for word in LEAVE_WORDS:
			leave = leave or what.to_lower().begins_with(word)
		if leave or not e.has("date"):
			continue
		var who: Array = e.get("who", [])
		var d := CanonTime.parse(str(e["date"]))
		if who.is_empty():
			_ev(d, "note", ["info"], "", "", what, [])
		for id in who:
			if wrestlers.has(id):
				_ev(d, "note", ["info"], wrestlers[id]["stable"], id, what, [_name(id)])
