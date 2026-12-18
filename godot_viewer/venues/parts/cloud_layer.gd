@tool
extends "res://venues/venue_part.gd"
## The cloud under the summit (Cyclone Hall), first pass: a field of metaballs
## (cloud_balls.gdshader) `below` m under this node (put it at the floor: the
## balls' tops sit there), `ball_d` across, one per `spacing` m, each wavering
## up to `waver` m round its origin, the field drifting with the venue's wind
## (x `drift`), over a square `radius` m out; sizes vary by `size_var`. Flat
## two-tone: a near-white of the stable's hue, the shade 5% darker. Closed form in the replay clock.

const BallShader = preload("res://venues/cloud_balls.gdshader")

@export var below := 10.0:                   # m under the floor to the balls' tops
	set(v):
		below = v
		changed()
@export var ball_d := 20.0:
	set(v):
		ball_d = v
		changed()
@export var spacing := 16.0:
	set(v):
		spacing = v
		changed()
@export var waver := 5.0:
	set(v):
		waver = v
		changed()
@export var radius := 3800.0:                # m: the field's half side (past far_islands.gd's 3.6 km band, so its balls cover the peak's foot)
	set(v):
		radius = v
		changed()
@export var waver_rate := 0.12               # rad/s, about
@export var drift := 1.0                     # share of the venue's wind the field moves at
@export var blend := 4.0                     # m: how softly the balls merge
@export var size_var := 0.35                 # radius +- this share, per ball
## flat two-tone, as the dust's: lit a near-white of the stable's hue (OK-HSL
## [lightness, saturation]), shade `shade_step` darker
@export var lit_tone := [0.97, 0.2]
@export var shade_step := 0.05
@export var shade_at := 0.15                 # n.sun below which it's in shade

var _mat: ShaderMaterial
var _driven := false


func _make(v: Node) -> void:
	_mat = ShaderMaterial.new()
	_mat.shader = BallShader
	_mat.render_priority = -100     # first of the transparent pass (cloud_balls.gdshader): what's drawn after depth-tests against it
	var cy := -below - ball_d * 0.5                     # (local) the balls' origins
	var half_h := ball_d * 0.5 * (1.0 + size_var) + waver + 1.0
	# the slab from the origins' level (solid) up past the tallest tops
	var box := BoxMesh.new()
	box.size = Vector3(radius * 2.0, half_h, radius * 2.0)
	var mi := put_mesh(box, _mat, Transform3D(Basis(), Vector3(0, cy + half_h * 0.5, 0)))
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var o := global_position if is_inside_tree() else Vector3.ZERO
	_mat.set_shader_parameter("box_min", o + Vector3(-radius, cy - 0.01, -radius))
	_mat.set_shader_parameter("box_max", o + Vector3(radius, cy + half_h, radius))
	_mat.set_shader_parameter("centre_y", o.y + cy)
	var w: Vector2 = v.wind if v and "wind" in v else Vector2.ZERO
	_mat.set_shader_parameter("drift", w * drift)
	if v and v.has_method("sun_dir"):
		_mat.set_shader_parameter("sun_dir", v.sun_dir())
	var h: float = v.hue() if v and v.has_method("hue") else 0.47
	var l := float(lit_tone[0])
	var sat := float(lit_tone[1])
	_mat.set_shader_parameter("lit", Color.from_ok_hsl(h, sat, l))
	_mat.set_shader_parameter("shade", Color.from_ok_hsl(h, sat, l - shade_step))
	for k in ["spacing", "ball_d", "size_var", "waver", "waver_rate", "blend", "shade_at"]:
		_mat.set_shader_parameter(k, get(k))


func update(t: float) -> void:
	_driven = true
	if _mat:
		_mat.set_shader_parameter("now", t)


func _process(_delta: float) -> void:
	if not _driven and _mat:
		_mat.set_shader_parameter("now", Time.get_ticks_msec() / 1000.0)
