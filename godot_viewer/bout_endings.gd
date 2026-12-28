extends RefCounted
## How a bout ended, named: data/bout_endings.json evaluated, the twin of sumo/endings.py
## (scripts/ending_check.py checks the two agree). The ending chart (ending_chart.gd) draws the
## same rules and lights the path `evaluate` takes.
##
##     var r := preload("res://bout_endings.gd").evaluate(features, "decided")   # {ending, trace}
##
## trace: per gate visited {gate, pass, terms}; each term {lhs, op, rhs, k, value, thr, pass,
## margin, close} (margin: how far the value sits on its side of the threshold, + the side that
## passed; close: within the feature's "near"). `for_replay(data)` finds a replay's inputs.

const ORDER := ["<", "<=", ">", ">="]

static var _rules = null
static var _flip_at := -1     # (flips(): the comparison whose outcome is inverted, by order; -1 none)
static var _count := 0


static func rules() -> Dictionary:
	if _rules == null:
		_rules = {}
		var path := ProjectSettings.globalize_path("res://").path_join("../data/bout_endings.json").simplify_path()
		var txt := FileAccess.get_file_as_string(path)
		var parsed = JSON.parse_string(txt)
		if parsed is Dictionary:
			_rules = parsed
			var gates := {}
			for g in parsed.get("gates", []):
				gates[str(g["id"])] = g
			_rules["_gates"] = gates
		else:
			push_warning("bout_endings: can't read %s" % path)
	return _rules


static func gate(id: String) -> Dictionary:
	return rules().get("_gates", {}).get(id, {})


static func is_gate(id: String) -> bool:
	return rules().get("_gates", {}).has(id)


## The rules' inputs: the features, defaults filled in, and the bout's `end`.
static func inputs(features: Dictionary, end := "decided") -> Dictionary:
	var out := {}
	var ins: Dictionary = rules().get("inputs", {})
	for k in ins:
		out[k] = ins[k].get("default")
	for k in features:
		if ins.has(k):
			out[k] = features[k]
	if not features.has("end"):
		out["end"] = end
	return out


## The inputs a replay's ending was named from: {features, end} ({} when it has none). Its
## "finish" (sumo/replay.py: classify's latest, from 2026-12-27), else a bout's meta "finish" and
## "how" (fell / out: decided; time, both, kinjite); a foul's meta "finish" is the foul's, not features.
static func for_replay(data: Dictionary) -> Dictionary:
	var meta: Dictionary = data.get("meta", {}) if data.get("meta") is Dictionary else {}
	var how := str(meta.get("how", ""))
	var end := "decided"
	if how in ["time", "both", "kinjite"]:
		end = how
	var fin = data.get("finish")
	if fin is Dictionary and fin.get("features") is Dictionary:
		return {"features": fin["features"], "end": end, "winner": fin.get("winner"), "t": fin.get("t")}
	var mf = meta.get("finish")
	if end == "decided" and mf is Dictionary and mf.has("loser_spin"):
		return {"features": mf, "end": end, "winner": meta.get("winner")}
	if end != "decided":
		return {"features": mf if mf is Dictionary and end == "kinjite" else {}, "end": end, "winner": meta.get("winner")}
	var mk = meta.get("kimarite_features")      # (scripts/probe.py's replays)
	if mk is Dictionary and mk.has("loser_spin"):
		return {"features": mk, "end": end, "winner": 0}
	return {}


static func _num(v) -> bool:
	return typeof(v) == TYPE_INT or typeof(v) == TYPE_FLOAT


static func _eq(a, b) -> bool:
	if _num(a) and _num(b):
		return float(a) == float(b)
	if typeof(a) != typeof(b):
		return false
	return a == b


static func _rhs(x, f: Dictionary) -> Array:
	var r := rules()
	if x is String:
		if r["thresholds"].has(x):
			return [r["thresholds"][x]["value"], x]
		if r["inputs"].has(x):
			return [f.get(x), x]
	return [x, null]


static func _cmp(t: Array, f: Dictionary, terms: Array) -> bool:
	var lhs := str(t[0])
	var op := str(t[1])
	var k = t[3] if t.size() > 3 else null
	var v = f.get(lhs)
	var rr := _rhs(t[2], f)
	var thr = rr[0]
	if k != null and _num(thr):
		thr = float(thr) * float(k)
	var ok := false
	var margin = null
	if op in ORDER:
		if _num(v) and _num(thr):
			var a := float(v)
			var b := float(thr)
			match op:
				"<": ok = a < b
				"<=": ok = a <= b
				">": ok = a > b
				">=": ok = a >= b
			margin = (a - b) if op in [">", ">="] else (b - a)
			if not ok:
				margin = -absf(margin)
	elif op == "==":
		ok = _eq(v, thr)
	elif op == "!=":
		ok = not _eq(v, thr)
	else:
		push_warning("bout_endings: unknown op " + op)
	if _count == _flip_at:
		ok = not ok
	_count += 1
	var near = rules()["inputs"].get(lhs, {}).get("near")
	var close: bool = margin != null and near != null and absf(margin) < float(near)
	terms.append({"lhs": lhs, "op": op, "rhs": rr[1] if rr[1] != null else t[2], "k": k,
		"value": v, "thr": thr, "pass": ok, "margin": margin, "close": close})
	return ok


## A test's truth on inputs `f`, every comparison appended to `terms`.
static func test(t, f: Dictionary, terms: Array) -> bool:
	if t is Array:
		return _cmp(t, f, terms)
	if t.has("all"):
		var ok := true
		for x in t["all"]:
			ok = test(x, f, terms) and ok
		return ok
	if t.has("any"):
		var ok := false
		for x in t["any"]:
			ok = test(x, f, terms) or ok
		return ok
	if t.has("not"):
		return not test(t["not"], f, terms)
	if t.has("is"):
		return test(rules()["derived"][t["is"]]["test"], f, terms)
	if t.has("starts"):
		var name := str(t["starts"][0])
		var v = f.get(name)
		var ok := false
		if v is String:
			for p in t["starts"][1]:
				ok = ok or v.begins_with(str(p))
		if _count == _flip_at:
			ok = not ok
		_count += 1
		terms.append({"lhs": name, "op": "starts", "rhs": t["starts"][1], "k": null, "value": v, "thr": null,
			"pass": ok, "margin": null, "close": false})
		return ok
	push_warning("bout_endings: unknown test " + str(t))
	return false


## Would gate `id`'s outcome turn if its `term`-th comparison (in trace order) alone turned?
static func flips(id: String, f: Dictionary, term: int) -> bool:
	var g := gate(id)
	_count = 0
	_flip_at = -1
	var base := test(g["test"], f, [])
	_count = 0
	_flip_at = term
	var other := test(g["test"], f, [])
	_flip_at = -1
	return base != other


## {ending, trace} for a finish's features and the bout's `end`, from gate `start` (the rules' own
## start when ""); `features` already `inputs()` when `filled`.
static func evaluate(features: Dictionary, end := "decided", start := "", filled := false) -> Dictionary:
	var r := rules()
	if r.is_empty():
		return {"ending": "", "trace": []}
	var f := features if filled else inputs(features, end)
	var node := str(r["start"]) if start == "" else start
	var trace := []
	while is_gate(node):
		var g := gate(node)
		var terms := []
		var ok := test(g["test"], f, terms)
		trace.append({"gate": node, "pass": ok, "terms": terms})
		node = str(g["yes"] if ok else g["no"])
		if trace.size() > r["gates"].size():
			push_warning("bout_endings: the gates loop")
			break
	return {"ending": node, "trace": trace}


## The comparison's text, e.g. "loser_spin 0.41 > SPIN 1.2".
static func term_text(term: Dictionary) -> String:
	var rhs = term["rhs"]
	var rs := ""
	if term["op"] == "starts":
		rs = "/".join(PackedStringArray(Array(rhs).map(func(x): return str(x))))
		return "%s %s starts %s" % [term["lhs"], _fmt(term["value"]), rs]
	if rhs is String and (rules()["thresholds"].has(rhs) or rules()["inputs"].has(rhs)):
		rs = rhs + ((" x%s" % _fmt(term["k"])) if term["k"] != null else "") + " " + _fmt(term["thr"])
	else:
		rs = _fmt(term["thr"])
	return "%s %s %s %s" % [term["lhs"], _fmt(term["value"]), term["op"], rs]


static func _fmt(v) -> String:
	if v == null:
		return "none"
	if typeof(v) == TYPE_FLOAT:
		if is_equal_approx(v, roundf(v)) and absf(v) < 1e6:
			return str(int(v))
		return ("%.3f" % v).rstrip("0").rstrip(".")
	return str(v)
