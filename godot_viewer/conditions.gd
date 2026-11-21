extends RefCounted
## Conditions (injuries, bruises, rashes, the clay's marks) derived from bouts'
## measurements, never stored: the GDScript twin of sumo/conditions.py, whose
## docstring describes the definitions (data/canon/conditions.json). Expressions
## run through Godot's Expression class; scripts/canon_check.py checks both sides
## agree.
##
## An onset: {condition, group, t (Vector2 instant), x, severity, end (day number
## it is over at), look, bout_t, entry}; active at instant t if onset t < t and
## t.x < end.

const Roster = preload("res://roster_data.gd")

var defs: Dictionary
var _exprs := {}      # text -> [Expression, input names]

static var _shared = null


func _init(definitions: Dictionary = {}) -> void:
	defs = definitions


## data/canon/conditions.json, read once (reload: again).
static func shared(reload := false):
	if _shared == null or reload:
		var path := Roster.dir().path_join("canon").path_join("conditions.json")
		var d = JSON.parse_string(FileAccess.get_file_as_string(path)) if FileAccess.file_exists(path) else {}
		_shared = load("res://conditions.gd").new(d if d is Dictionary else {})
	return _shared


## The instant just after the bout at instant t (its skin, its clay).
static func after_bout(t: Vector2) -> Vector2:
	return Vector2(t.x, t.y + 0.5)


## An expression (or a number) with `names` as its variables.
func evaluate(expr, names: Dictionary):
	if not expr is String:
		return expr
	var keys: Array = names.keys()
	keys.sort()
	var key: String = expr + "|" + ",".join(keys)
	if not _exprs.has(key):
		var e := Expression.new()
		if e.parse(expr, PackedStringArray(keys)) != OK:
			push_error("conditions: can't parse %s: %s" % [expr, e.get_error_text()])
			return 0.0
		_exprs[key] = e
	var vals := []
	for k in keys:
		vals.append(names[k])
	var out = _exprs[key].execute(vals, self)
	if _exprs[key].has_execute_failed():
		push_error("conditions: %s failed: %s" % [expr, _exprs[key].get_error_text()])
		return 0.0
	return out


static func _names(e: Dictionary) -> Dictionary:
	var out := {}
	for k in e:
		var v = e[k]
		if v is float or v is int or v is String or v is bool or v == null or v is Array:
			out[k] = v
	return out


static func _base(group: String) -> String:
	return group.left(-2) if group.ends_with("_l") or group.ends_with("_r") else group


static func _time(e: Dictionary) -> float:
	return float(e.get("t", e.get("t0", 0.0)))


const ENTRY_KEEP := ["t", "t0", "t1", "part", "local", "dir", "at", "region", "joint", "area", "held", "on", "hand", "foot",
	"bruise", "smack", "peak", "energy", "lin", "ang", "hit", "samples"]


## The onsets in one bout (its measurement block, at instant t): wrestler `side`'s
## (index in measure.wrestlers), or the dohyo's with side -1. `basho_end`: day
## number the basho's last day ends at (until basho_end), INF if unknown.
func bout_onsets(measure: Dictionary, t: Vector2, side: int, basho_end := INF) -> Array:
	var ws: Array = measure.get("wrestlers", [])
	var out := []
	for name in defs:
		var d: Dictionary = defs[name]
		var dohyo: bool = str(d.get("subject", "wrestler")) == "dohyo"
		if dohyo != (side < 0):
			continue
		var lists := []
		if dohyo:
			for w in ws:
				lists.append(w.get(d["signal"]))
		else:
			var src := side if str(d.get("source", "self")) == "self" else (1 - side if ws.size() == 2 else -1)
			if src >= 0 and src < ws.size():
				lists.append(ws[src].get(d["signal"]))
		var entries := []
		var measured := false
		for lst in lists:
			if lst != null:
				measured = true
				entries.append_array(lst)
		if measured:
			out.append_array(_reduce(name, d, entries, t, basho_end))
	return out


func _reduce(name: String, d: Dictionary, entries: Array, t: Vector2, basho_end: float) -> Array:
	var rows := []     # [group, x, entry]
	for e in entries:
		var names := _names(e)
		if d.has("where") and not evaluate(d["where"], names):
			continue
		var x = evaluate(d["value"], names)
		rows.append([str(e.get(d["group"], "")) if d.has("group") else "", float(x) if x != null else 0.0, e])
	var how := str(d.get("reduce", "each"))
	var picks := []
	if how == "each":
		picks = rows
	else:
		var groups := {}
		var order := []
		for r in rows:
			if not groups.has(r[0]):
				groups[r[0]] = []
				order.append(r[0])
			groups[r[0]].append(r)
		for g in order:
			var xs: Array = groups[g]
			var best: Array = xs[0]
			var last: Array = xs[0]
			var total := 0.0
			for r in xs:
				if r[1] > best[1]:
					best = r
				if _time(r[2]) > _time(last[2]):
					last = r
				total += r[1]
			match how:
				"peak": picks.append(best)
				"sum": picks.append([g, total, last[2]])
				_: picks.append([g, float(xs.size()), last[2]])
	var out := []
	for p in picks:
		var g: String = p[0]
		var x: float = p[1]
		var e: Dictionary = p[2]
		if x < float(d.get("min", 0.0)):
			continue
		var sev = null
		for s in d.get("severity", []):
			if x >= float(s[1]):
				sev = s[0]
				break
		var end: float
		if str(d.get("until", "")) == "basho_end":
			end = basho_end
		else:
			var expr = d.get("days_by", {}).get(_base(g), d.get("days", 1.0))
			end = t.x + float(evaluate(expr, {"x": x, "severity": sev}))
		var keep := {}
		for k in ENTRY_KEEP:
			if e.has(k):
				keep[k] = e[k]
		out.append({"condition": name, "group": g, "t": t, "x": x, "severity": sev, "end": end,
			"look": d.get("look"), "bout_t": _time(e), "entry": keep})
	return out


## Onsets in canon order with "extend" stacking applied (copies; each onset's end
## depends only on earlier ones).
func resolve(onsets: Array) -> Array:
	var out := []
	for o in onsets:
		out.append(o.duplicate())
	out.sort_custom(func(a, b): return a["t"] < b["t"] or (a["t"] == b["t"] and a["bout_t"] < b["bout_t"]))
	var chain_end := {}
	for o in out:
		if str(defs.get(o["condition"], {}).get("stack", "")) == "extend":
			var key: String = o["condition"] + "|" + o["group"]
			if chain_end.has(key) and o["t"].x < chain_end[key]:
				o["end"] = chain_end[key] + (o["end"] - o["t"].x)
			chain_end[key] = o["end"]
	return out


## The (resolved) onsets still active at instant t (only `look`'s if not "").
static func active(onsets: Array, t: Vector2, look := "") -> Array:
	var out := []
	for o in onsets:
		if o["t"] < t and t.x < o["end"] and (look == "" or str(o["look"]) == look):
			out.append(o)
	return out
