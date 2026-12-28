extends SceneTree
## Answers scripts/ending_check.py's cases with bout_endings.gd, for that script to compare with
## sumo/endings.py:
##
##   godot --headless --path godot_viewer --script res://ending_check.gd -- --cases=F:\abs\c.json --out=F:\abs\o.json

const BoutEndings = preload("res://bout_endings.gd")


func _init() -> void:
	var args := {}
	for a in OS.get_cmdline_user_args():
		var kv := a.trim_prefix("--").split("=", true, 1)
		args[kv[0]] = kv[1] if kv.size() > 1 else ""
	var cases = JSON.parse_string(FileAccess.get_file_as_string(args["cases"]))
	var out := []
	for c in cases:
		out.append(BoutEndings.evaluate(c["features"], c["end"]))
	var replays := []
	for p in args.get("replays", "").split(",", false):
		var d = JSON.parse_string(FileAccess.get_file_as_string(p))
		replays.append(BoutEndings.for_replay(d) if d is Dictionary else {})
	var fh := FileAccess.open(args["out"], FileAccess.WRITE)
	fh.store_string(JSON.stringify({"cases": out, "replays": replays}))
	fh.close()
	quit()
