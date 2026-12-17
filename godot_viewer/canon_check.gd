extends SceneTree
## Answers scripts/canon_check.py's fixture with canon_time.gd / canon_ledger.gd /
## conditions.gd, for that script to compare with sumo/canon_time.py and
## sumo/conditions.py:
##
##   godot --headless --path godot_viewer --script res://canon_check.gd -- --fixture=F:\abs\f.json --out=F:\abs\o.json

const CanonTime = preload("res://canon_time.gd")
const Ledger = preload("res://canon_ledger.gd")
const Conditions = preload("res://conditions.gd")
const Measurements = preload("res://measurements.gd")
const EventIcons = preload("res://event_icons.gd")


func _init() -> void:
	var args := {}
	for a in OS.get_cmdline_user_args():
		var kv := a.trim_prefix("--").split("=", true, 1)
		args[kv[0]] = kv[1] if kv.size() > 1 else ""
	var f = JSON.parse_string(FileAccess.get_file_as_string(args["fixture"]))
	var cal = CanonTime.new(f["calendar"])
	var out := {"dates": [], "durations": [], "basho": [], "instants": [], "births": [], "conds": [], "ledger": [],
		"replays": []}
	for s in f["dates"]:
		var n := CanonTime.parse(s)
		out["dates"].append([n, CanonTime.fmt(n), CanonTime.weekday(n), CanonTime.civil_from_days(n)])
	for q in f["durations"]:
		out["durations"].append(CanonTime.fmt(CanonTime.add_duration(CanonTime.parse(q[0]), q[1])))
	for b in f["basho"]:
		out["basho"].append([CanonTime.fmt(cal.basho_start(b)), cal.basho_name(b), cal.omitted(b)])
	for q in f["instants"]:
		var t: Vector2 = cal.instant(q[0], q[1], q[2])
		out["instants"].append(null if not CanonTime.is_valid(t) else [CanonTime.fmt(int(t.x)), _slot(t.y)])
	for id in f["wrestlers"]:
		var w: Dictionary = f["wrestlers"][id]
		out["births"].append([CanonTime.fmt(cal.born(id, w)), cal.age_at(id, w, CanonTime.start_of(CanonTime.parse(f["age_on"]))),
			CanonTime.fmt(cal.debut(id, w))])
	var results := {}
	for b in f["results"]:
		results[int(b)] = f["results"][b]
	var led = Ledger.new(cal, results, f["wrestlers"], Conditions.new(f["conditions"]))
	for q in f["conds"]:
		var t := _instant(q[1])
		out["conds"].append(_rows(led.dohyo_at(t) if q[0] == "@dohyo" else led.conditions_at(q[0], t)))
	for q in f["ledger"]:
		var t := _instant(q[1])
		var r: Dictionary = led.record_at(q[0], t)
		var br: Dictionary = led.basho_record_at(q[0], t)
		out["ledger"].append([r["wins"], r["losses"], r["draws"], r["basho"], br["basho"], br["wins"], br["losses"],
			led.rank_at(q[0], t), led.bouts_before(q[0], t).size()])
	var conds = Conditions.shared()
	for path in f.get("replays", []):
		var head: Dictionary = Measurements.read_head(path)
		var rows = []
		for k in head.get("wrestlers", []).size():
			rows.append(_rows(conds.bout_onsets(head, Vector2(0, 0), k)))
		rows.append(_rows(conds.bout_onsets(head, Vector2(0, 0), -1)))
		if head.is_empty():
			rows = "no head"
		var slides := []
		for s in EventIcons.foot_slides(JSON.parse_string(FileAccess.get_file_as_string(path))):
			slides.append([s[0][0], s[-1][0], s.size()])
		slides.sort()
		out["replays"].append({"onsets": rows, "slides": slides})
	FileAccess.open(args["out"], FileAccess.WRITE).store_string(JSON.stringify(out))
	quit(0)


## Onsets as comparable rows (canon_check.py onset_rows).
static func _rows(onsets: Array) -> Array:
	var out := []
	for o in onsets:
		out.append([o["condition"], o["group"], o["severity"], float(o["x"]),
			snappedf(float(o["end"]) - o["t"].x, 0.001) if o["end"] != INF else "basho"])
	out.sort_custom(func(a, b):
		if a[0] != b[0]: return a[0] < b[0]
		if a[1] != b[1]: return a[1] < b[1]
		if a[3] != b[3]: return a[3] < b[3]
		return str(a[4]) < str(b[4]))
	return out


## ["Y-MM-DD", slot] with slot a number, "start" or "end".
static func _instant(q: Array) -> Vector2:
	var n := CanonTime.parse(q[0])
	if q[1] is String:
		return CanonTime.start_of(n) if q[1] == "start" else CanonTime.end_of(n)
	return Vector2(n, float(q[1]))


static func _slot(y: float):
	return "start" if y == -INF else ("end" if y == INF else y)
