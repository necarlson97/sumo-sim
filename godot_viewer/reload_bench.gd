## `-- --replay=PATH --reload-bench=N` (replay viewer): loads the replay again N times,
## a few frames apart (as live mode does with each new episode), printing the engine's
## object / resource / node / orphan counts and video memory every 10 loads, then quits.
## A count that climbs with every load is a leak: live mode crashed out of RIDs once
## (2026-12-19, "Element limit reached") after hours of episodes.
extends Node

var loads := 50
var path := ""
var _n := 0
var _frames := 0


func _ready() -> void:
	_report()


func _process(_d: float) -> void:
	_frames += 1
	if _frames < 4:          # let queue_free()s land and a frame draw between loads
		return
	_frames = 0
	if path == "":
		path = get_parent().loaded_path
	_n += 1
	get_parent()._load(path)
	if _n % 10 == 0 or _n == loads:
		_report()
	if _n >= loads:
		get_tree().quit()


var _sizes := {}


## Every Array / Dictionary held by a node in the tree, or a script's static var, that grew
## since the last report (what keeps the leaked objects).
func _growth() -> void:
	var now := {}
	var stack: Array = [get_tree().root]
	while not stack.is_empty():
		var n: Node = stack.pop_back()
		stack.append_array(n.get_children(true))
		var holders: Array = [n]
		var scr = n.get_script()
		while scr:
			holders.append(scr)
			scr = scr.get_base_script()
		for h in holders:
			var props: Array = h.get_property_list() if h is Node else h.get_script_property_list()
			for p in props:
				if p["type"] != TYPE_ARRAY and p["type"] != TYPE_DICTIONARY:
					continue
				var v = h.get(p["name"])
				if v == null:
					continue
				var key := "%s:%s" % [h.resource_path if h is Script else str(n.get_path()), p["name"]]
				now[key] = v.size()
	for path in _statics():
		if not ResourceLoader.has_cached(path):
			continue
		var scr: Script = load(path)
		for name in _statics()[path]:
			var v = scr.get(name)
			if v is Array or v is Dictionary:
				now["%s:%s" % [path, name]] = v.size()
	for k in now:
		if k.ends_with(":_sizes"):
			continue
		if _sizes.has(k) and now[k] > _sizes[k]:
			print("  grew %s  %d -> %d" % [k, _sizes[k], now[k]])
	_sizes = now


var _static_vars := {}


## Every script's static vars, by path (read from the sources once).
func _statics() -> Dictionary:
	if not _static_vars.is_empty():
		return _static_vars
	var re := RegEx.create_from_string("(?m)^static var (\\w+)")
	var dirs: Array = ["res://"]
	while not dirs.is_empty():
		var d: String = dirs.pop_back()
		for sub in DirAccess.get_directories_at(d):
			if not sub.begins_with("."):
				dirs.append(d.path_join(sub))
		for f in DirAccess.get_files_at(d):
			if f.ends_with(".gd"):
				var path := d.path_join(f)
				var names: Array = []
				for m in re.search_all(FileAccess.get_file_as_string(path)):
					names.append(m.get_string(1))
				if not names.is_empty():
					_static_vars[path] = names
	return _static_vars


func _report() -> void:
	_growth()
	print("reload %d: objects %d  resources %d  nodes %d  orphans %d  vmem %.1f MB  tex %.1f MB  buf %.1f MB" % [
		_n,
		Performance.get_monitor(Performance.OBJECT_COUNT),
		Performance.get_monitor(Performance.OBJECT_RESOURCE_COUNT),
		Performance.get_monitor(Performance.OBJECT_NODE_COUNT),
		Performance.get_monitor(Performance.OBJECT_ORPHAN_NODE_COUNT),
		RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_VIDEO_MEM_USED) / 1e6,
		RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TEXTURE_MEM_USED) / 1e6,
		RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_BUFFER_MEM_USED) / 1e6])
