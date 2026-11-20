extends RefCounted
## The dohyo's shape in metres, read from ../data/dohyo.json: the same file
## sumo/dohyo.py builds the physics colliders from, so what is drawn matches
## what the wrestlers stand on. Change the shape in that file, not here.
##
##   ring_radius      inner edge of the ring of bales
##   bale_radius      the bales, sunk to half their height in the clay
##   clay_top_half    half-width of the square clay top (at height 0)
##   clay_base_half   ... and of the mound's foot
##   clay_height      top to foot
##   edge_bale_inset  the square of bales along the top's edge, this far in

static var _shape := {}


static func get_shape() -> Dictionary:
	if _shape.is_empty():
		var path := ProjectSettings.globalize_path("res://").path_join("../data/dohyo.json").simplify_path()
		var d = JSON.parse_string(FileAccess.get_file_as_string(path))
		if not d is Dictionary:
			push_error("Could not read the dohyo's shape from " + path)
			return {}
		_shape = d
	return _shape


static func value(key: String) -> float:
	return float(get_shape()[key])


## Whether a replay's stage wrestles on the dohyo (else on a flat floor at
## height 0). Replays say so; older ones don't, but only the box and bout
## stages (a box, or two wrestlers) used it.
static func in_replay(data: Dictionary) -> bool:
	if data.has("dohyo"):
		return bool(data["dohyo"])
	var bodies: Array = data["bodies"]
	return bodies.has("box") or bodies.filter(func(b): return str(b).ends_with("_pelvis")).size() > 1


## The ground's height at (x, z): the clay top (0), its sloping sides, and the
## floor round the mound's foot (-clay_height).
static var _ground := Vector3.ZERO      # clay_top_half, clay_base_half, clay_height, once read


static func ground_y(x: float, z: float) -> float:
	if _ground == Vector3.ZERO:
		_ground = Vector3(value("clay_top_half"), value("clay_base_half"), value("clay_height"))
	var m := maxf(absf(x), absf(z))
	if m <= _ground.x:
		return 0.0
	return -_ground.z * clampf((m - _ground.x) / (_ground.y - _ground.x), 0.0, 1.0)
