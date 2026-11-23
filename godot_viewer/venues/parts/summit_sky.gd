@tool
extends "res://venues/parts/night_sky.gd"
## The sky over a summit above the clouds (summit_sky.gdshader; Cyclone Hall):
## night_sky.gd's gradient and stars (shared, `sky_stars.gdshaderinc`; here pale
## and faint, `star_strength`, no shooting stars) with a small harsh sun where
## the venue's key light comes from (venue.gd `sun_dir()`), and under the
## cloud's horizon one flat tone (the cloud itself is cloud_layer.gd's).
## `depth()` (the cloud's depth under the eye, `cloud_depth`, else the far_islands
## summit scan's json) places that horizon and twisters.gd's twisters. Colours
## are OK-HSL off the stable's hue. Closed form in the replay clock; `-- --sky=0` keeps the flat
## background.

const SummitShader = preload("res://venues/summit_sky.gdshader")
const BanzukeData = preload("res://banzuke_data.gd")

@export_group("Sun")
@export var sun_size := 0.45               # degrees, radius
@export var sun_ring := 0.35               # the ring's opacity (0: none)
@export var ring_size := 2.6               # sun radii
@export_group("Cloud sea")
@export var cloud_depth := 0.0             # m under the eye (0: from the far_islands json)
@export var horizon_tone := [0.93, 0.10]
var _json := {}


func _shader() -> Shader:
	return SummitShader


func _tone(v: Node, c: Array) -> Color:
	var h: float = v.hue() if v else 0.5
	return Color.from_ok_hsl(fposmod(h + hue_shift, 1.0), float(c[1]), float(c[0]))


## The summit scan's json (far_islands.py --summit), or {}.
func summit_json(v: Node) -> Dictionary:
	if not _json.is_empty():
		return _json
	var sid := String(v.stable_id) if v else "wind_walkers"
	var wdir := BanzukeData.data_dir().path_join("world")
	var canon = BanzukeData._json(wdir.path_join("canon.json"))
	var s := int(canon.get("seed", 0)) if canon is Dictionary else 0
	var d = BanzukeData._json(wdir.path_join(str(s)).path_join("far_islands_%s.json" % sid))
	_json = d if d is Dictionary else {}
	return _json


## Metres from the eye (the dohyo) down to the cloud's top.
func depth(v: Node) -> float:
	if cloud_depth > 0.0:
		return cloud_depth
	var j := summit_json(v)
	if j.has("summit_m") and j.has("cloud_m"):
		return float(j["summit_m"]) - float(j["cloud_m"])
	return 2000.0


## The sky's colour at the horizon (far_islands.gd hazes the far peaks toward it).
func horizon_color(v: Node) -> Color:
	return _tone(v, horizon_tone)


func horizon(v: Node) -> Color:
	return horizon_color(v)


func _make(v: Node) -> void:
	super._make(v)
	var m := _mat
	var sd: Vector3 = v.sun_dir() if v and v.has_method("sun_dir") else Vector3(0, 0.3, -1).normalized()
	m.set_shader_parameter("sun_dir", sd)
	m.set_shader_parameter("sun_size", deg_to_rad(sun_size))
	var h: float = v.hue() if v else 0.5
	m.set_shader_parameter("sun_color", Color.from_ok_hsl(h, 0.2, 0.995))
	var rc := Color.from_ok_hsl(h, 0.25, 0.975).srgb_to_linear()
	m.set_shader_parameter("sun_ring", Vector4(rc.r, rc.g, rc.b, sun_ring))
	m.set_shader_parameter("ring_size", ring_size)
	var j := summit_json(v)
	m.set_shader_parameter("cloud_depth", depth(v))
	m.set_shader_parameter("earth_r", 6371000.0 * float(j.get("refraction", 1.17)))
	m.set_shader_parameter("horizon", _tone(v, horizon_tone))
