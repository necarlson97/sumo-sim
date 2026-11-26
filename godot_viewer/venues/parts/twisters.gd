@tool
extends "res://venues/venue_part.gd"
## Twisters far off over the sea of cloud (Cyclone Hall): the incense smoke's
## thread (incense.gd, incense_smoke.gdshader) made huge, two strands wound
## round each other (`twist`) on a wobbling centreline, rising out of the cloud
## and eaten away to nothing high up. Each stands on the cloud as it would `far`
## m off (its foot at that distance's dip below the horizon, the earth's curve
## and all, from the sky part's depth()), but is drawn on a ring `radius` m out
## so the camera's far plane keeps it: its angles are right, its size scaled to
## match. They orbit the venue's centre slowly (`orbit`). Closed form in the
## replay clock.

const Incense = preload("res://venues/incense.gd")

## per twister: bearing degrees (at t = 0), distance it stands at (km), top's elevation degrees
@export var twisters := [Vector3(40, 38, 22), Vector3(165, 52, 18), Vector3(305, 30, 26)]:
	set(v):
		twisters = v
		changed()
@export var radius := 3300.0:                 # m the billboards stand at
	set(v):
		radius = v
		changed()
@export var orbit := 900.0                    # s for a full turn round the venue (< 0: the other way)
@export var width := Vector2(700.0, 2600.0)    # m across, at the foot and at the top, at its true distance
@export var twist := 0.4                     # the helix's radius, a share of the width at the foot
@export var turns := 3.5                      # turns of the helix up its height
@export var spin := 0.2                       # turns a second
@export var wobble := 0.06                    # the centreline's waves, a share of the height
@export var alpha := 0.9
@export var role := "paper"                   # (the incense smoke's colour, as pavilion.gd's)

var _items: Array = []      # [MultiMesh, bearing0 rad, foot y]
var _thread_mats: Array = []
var _driven := false


func _depth(v: Node) -> float:
	if v:
		for p in v._parts(v, []):
			if p.has_method("depth") and p.has_method("sky"):
				return p.depth(v)
	return 2000.0


func _make(v: Node) -> void:
	_items.clear()
	_thread_mats.clear()
	var depth := _depth(v)
	var earth := 6371000.0 * 1.17
	var col: Color = v.tone(role) if v else Color(0.97, 0.97, 1.0)
	for tw in twisters:
		var far: float = tw.y * 1000.0
		var foot_el := atan2(-(depth + far * far / (2.0 * earth)), far)
		var top_el := deg_to_rad(tw.z)
		var k := radius / far                      # metres here per metre there
		var y0 := radius * tan(foot_el)
		var h := radius * tan(top_el) - y0
		var s := h / 3.0                           # thread units: 3 tall
		var w0 := width.x * k / s
		var w1 := width.y * k / s
		var mi := Incense.threads([Vector3.ZERO], col, {"smoke_scale": s, "smoke_height": 3.0,
			"smoke_alpha": alpha, "rise": 0.06, "laminar": 0.0, "wave": wobble, "spread": 0.0,
			"erode": 0.6, "lean": Vector2.ZERO, "startle": 0.0, "thin": Vector2(w0 * 0.25, w1 * 0.25),
			"strands": 2, "twist": twist * w0, "twist_pitch": 3.0 / turns, "twist_spin": spin,
			"twist_grow": w1 / maxf(w0, 1e-4) - 1.0, "quad_w": maxf(w1 * 3.0, 0.7), "base_fade": 0.02})
		mi.custom_aabb = AABB(Vector3(-radius * 1.2, y0 - 50.0, -radius * 1.2), Vector3(radius * 2.4, h + 100.0, radius * 2.4))
		put(mi)
		_items.append([mi.multimesh, deg_to_rad(tw.x), y0])
		_thread_mats.append(mi.material_override)
	update(0.0)
	_driven = false


func update(t: float) -> void:
	_driven = true
	var turn := TAU * t / orbit if orbit != 0.0 else 0.0
	for it in _items:
		var az: float = it[1] + turn
		(it[0] as MultiMesh).set_instance_transform(0, Transform3D(Basis(), Vector3(sin(az) * radius, it[2], -cos(az) * radius)))
	for m in _thread_mats:
		Incense.clock(m, t, [])


func _process(_delta: float) -> void:
	if not _driven and not _items.is_empty():
		update(Time.get_ticks_msec() / 1000.0)
		_driven = false
