extends RefCounted
## Two-wrestler pose edits made by dragging in the pose library's Pairs tab (pair_editor.gd),
## kept as data over the code that builds the poses: data/pair_pose_edits.json.
##
##   {"kimarite": {ID: {"W": spec edit, "L": spec edit, "shift": [x, z], "view": deg, "first": "L"}},
##    "scenes":   {SCENE: {BODY ID: {"at": [x, z], "yaw": deg}}},
##    "grips":    {GRIP: {"A:B": {"W": spec edit, "view": deg}}},    (grip_poses.gd: the grip rung's poses)
##    "grip_postures": {GRIP: posture}}                          (the stone B's one posture per grip)
##
## A kimarite's edit is laid over kimarite_poses.gd's pose (KPoses.pose calls kimarite()), key by
## key, dictionaries ("j", "reach") merged; a null deletes the key under it (a hand let go off the
## opponent: {"reach": {"hand_l": null}}). So the museum, the kimarite deck's masks and the museum
## audit all see the edits, and kimarite_poses.gd stays the starting point (an edit only holds what
## was dragged). A spec edit's keys are posed_wrestler.gd's: "at" [x, z], "yaw", "y", "lift",
## "lean", "roll", "turn", "j" {part: [flex, abduct, twist]}, "reach" {effector: target},
## "pole_<effector>" [forward, up, left]. Reach targets keep their relation to a body ("opp" /
## "self" geom, angle, height, out), so they fit any pair of bodies.
##
## A scene's edit is where each of its bodies stands (stare_down.gd's SPOTS are the defaults); the
## bodies' joints stay their poses.gd "scene_<body id>" poses.

const PATH := "../data/pair_pose_edits.json"

static var data = null       # the edits, decoded (Vector2 / Vector3), loaded on first use


## `--pair-edits=F:\abs\file.json` reads and writes another file (tests: pair_editor.gd --pair-selftest).
static func path() -> String:
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--pair-edits="):
			return arg.substr(13)
	return ProjectSettings.globalize_path("res://").path_join(PATH).simplify_path()


static func all() -> Dictionary:
	if data == null:
		reload()
	return data


static func reload() -> void:
	data = {"kimarite": {}, "scenes": {}, "grips": {}, "grip_postures": {}}
	if not FileAccess.file_exists(path()):
		return
	var raw = JSON.parse_string(FileAccess.get_file_as_string(path()))
	if not raw is Dictionary:
		push_warning("pair_poses: couldn't read " + path())
		return
	for id in raw.get("kimarite", {}):
		data["kimarite"][id] = _decode(raw["kimarite"][id], "")
	for grip in raw.get("grips", {}):           # grip_poses.gd's layers
		data["grips"][grip] = {}
		for k in raw["grips"][grip]:
			data["grips"][grip][k] = _decode(raw["grips"][grip][k], "")
	for grip in raw.get("grip_postures", {}):
		data["grip_postures"][grip] = str(raw["grip_postures"][grip])
	for scene in raw.get("scenes", {}):
		data["scenes"][scene] = {}
		for body in raw["scenes"][scene]:
			data["scenes"][scene][body] = _decode(raw["scenes"][scene][body], "spot")


static func save() -> void:
	var out := {"kimarite": {}, "scenes": {}, "grips": {}, "grip_postures": {}}
	var d := all()
	var ids: Array = d["kimarite"].keys()
	ids.sort()
	for id in ids:
		if not (d["kimarite"][id] as Dictionary).is_empty():
			out["kimarite"][id] = _encode(d["kimarite"][id])
	for grip in d.get("grips", {}):
		var g := {}
		for k in d["grips"][grip]:
			var l: Dictionary = d["grips"][grip][k]
			if not ((l.get("W", {}) as Dictionary).is_empty() and l.size() <= 1):
				g[k] = _encode(l)
		if not g.is_empty():
			out["grips"][grip] = g
	for grip in d.get("grip_postures", {}):
		out["grip_postures"][grip] = d["grip_postures"][grip]
	for scene in d["scenes"]:
		if not (d["scenes"][scene] as Dictionary).is_empty():
			out["scenes"][scene] = _encode(d["scenes"][scene])
	var f := FileAccess.open(path(), FileAccess.WRITE)
	f.store_string(_json(out, "") + "\n")
	f.close()


## Kimarite `id`'s edit (a live dictionary the editor changes; {} if none).
static func kimarite_edit(id: String) -> Dictionary:
	var k: Dictionary = all()["kimarite"]
	if not k.has(id):
		k[id] = {}
	return k[id]


## Pose `p` (kimarite_poses.gd's) with kimarite `id`'s edits laid over it.
static func kimarite(id: String, p: Dictionary) -> Dictionary:
	var e: Dictionary = all()["kimarite"].get(id, {})
	return p if e.is_empty() else overlay(p, e)


## Where body `body` of scene `scene` stands: [Vector2 at, yaw°], `default` unless edited.
static func scene_spot(scene: String, body: String, default: Array) -> Array:
	var e: Dictionary = all()["scenes"].get(scene, {}).get(body, {})
	return [e.get("at", default[0]), e.get("yaw", default[1])]


static func set_scene_spot(scene: String, body: String, at: Vector2, yaw: float) -> void:
	var s: Dictionary = all()["scenes"]
	if not s.has(scene):
		s[scene] = {}
	s[scene][body] = {"at": (at * 1000.0).round() / 1000.0, "yaw": roundf(yaw * 10.0) / 10.0}


## `base` with `edit` laid over it: dictionaries merge, a null deletes, anything else replaces.
static func overlay(base: Dictionary, edit: Dictionary) -> Dictionary:
	var out := base.duplicate(true)
	for k in edit:
		var v = edit[k]
		if v == null:
			out.erase(k)
		elif v is Dictionary and out.get(k) is Dictionary:
			out[k] = overlay(out[k], v)
		elif v is Dictionary:
			out[k] = overlay({}, v)
		else:
			out[k] = v.duplicate(true) if v is Array else v
	return out


# ---------------------------------------------------------------------- JSON

## Dictionaries one key a line, sorted; arrays (targets, vectors) on one line.
static func _json(v, ind: String) -> String:
	if v is Dictionary and not v.is_empty():
		var keys: Array = v.keys()
		keys.sort()
		var lines: Array = []
		for k in keys:
			lines.append(ind + "\t" + JSON.stringify(str(k)) + ": " + _json(v[k], ind + "\t"))
		return "{\n" + ",\n".join(lines) + "\n" + ind + "}"
	return JSON.stringify(v)


## Vectors as arrays (float32 noise rounded off); nulls kept (they delete).
static func _encode(v):
	if v is Vector2:
		return [_num(v.x), _num(v.y)]
	if v is Vector3:
		return [_num(v.x), _num(v.y), _num(v.z)]
	if v is float:
		return _num(v)
	if v is Dictionary:
		var out := {}
		for k in v:
			out[k] = _encode(v[k])
		return out
	if v is Array:
		return v.map(func(x): return _encode(x))
	return v


static func _num(x: float):
	var r := snappedf(x, 0.0001)
	return int(r) if is_equal_approx(r, roundf(r)) else r


## Arrays back into the vectors posed_wrestler.gd expects, by where they sit: `at` and a pose's
## `shift` are Vector2, a spec's `shift`, `j`'s parts and `pole_*` Vector3, an "at" target's point.
static func _decode(v, ctx: String):
	if not v is Dictionary:
		return v
	var out := {}
	for k in v:
		var x = v[k]
		if x is Array and x.size() in [2, 3] and x.all(func(n): return n is float or n is int):
			if k == "at" or (k == "shift" and ctx == ""):
				out[k] = Vector2(x[0], x[1])
			elif x.size() == 3 and (k == "shift" or k.begins_with("pole_") or ctx == "j"):
				out[k] = Vector3(x[0], x[1], x[2])
			else:
				out[k] = x
		elif x is Array and ctx == "reach" and x.size() == 2 and x[0] == "at" and x[1] is Array:
			out[k] = ["at", Vector3(x[1][0], x[1][1], x[1][2])]
		elif x is Dictionary:
			out[k] = _decode(x, k if k in ["j", "reach"] else ("spec" if k in ["W", "L"] else ctx))
		else:
			out[k] = x
	return out
