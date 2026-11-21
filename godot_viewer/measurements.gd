extends RefCounted
## A replay's measurement block (sumo/measure.py) from its first line only: a
## replay is written as `{"head":{...},` then the rest on line two, so the
## measurements read without parsing the frames. {} for a replay older than the
## measurements (scripts/measure_replays.py adds the line to those).

const HEAD_PREFIX := "{\"head\":"


static func read_head(path: String) -> Dictionary:
	var f := FileAccess.open(path, FileAccess.READ)
	if f == null:
		return {}
	var line := f.get_line()
	if not line.begins_with(HEAD_PREFIX):
		return {}
	var d = JSON.parse_string(line.substr(HEAD_PREFIX.length()).strip_edges().trim_suffix(","))
	return d if d is Dictionary else {}
