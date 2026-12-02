@tool
extends "res://venues/venue_part.gd"
## A calm open sea (calm_sea.gdshader), reusable: a plane `size` across at this
## node's height, its colours OK-HSL off the stable's hue. Every floating
## part in the venue (any part with `waterline()`, returning a list of
## {"at": Vector2 world x z, "half": Vector2, "yaw": radians, "round": m,
## optional "in" / "out": s, when it floats; "strength"; "contact": bool;
## "width": a scale on its lines' width and reach, for far bodies}) gets
## a white contact line round its waterline and lines that travel out from
## it now and then (`period`), all closed form in the replay clock. The far
## water fades into `far` (the sky's horizon: calm_sea's `horizon()` hands it
## to the sky). `-- --sea-set=key=value;...` tries shader settings.
##
## Under the sea (the camera below this node's height): the sea's underside
## is a toon Snell's window (calm_sea.gdshader), and a full-screen pass
## (underwater.gdshader) bows the frame like a lens, fogs it toward the
## water's colour with distance, colour-grades it and vignettes it; colours in
## `under`. `--under-set=key=value;...` tries that pass's settings.

const SeaShader = preload("res://venues/calm_sea.gdshader")
const SeaUnderShader = preload("res://venues/calm_sea_under.gdshader")
const UnderShader = preload("res://venues/underwater.gdshader")

@export var size := 3000.0:
	set(v):
		size = v
		changed()
## [lightness, saturation, hue shift] in OK-HSL off the stable's hue
@export var water := [0.855, 0.28, 0.0]:
	set(v):
		water = v
		changed()
@export var water_alt := [0.84, 0.28, -0.01]:
	set(v):
		water_alt = v
		changed()
@export var water_down := [0.78, 0.4, -0.02]:     # looking straight down (water is the colour at a glance)
	set(v):
		water_down = v
		changed()
@export var line := [0.97, 0.25, 0.0]:
	set(v):
		line = v
		changed()
@export var foam := [0.898, 0.28, 0.0]:            # the top foam net: 5% lighter than `water` (the colour at a glance)
	set(v):
		foam = v
		changed()
@export var line2 := [0.79, 0.42, -0.04]:          # the second, larger foam net: a deeper, greener blue under the white
	set(v):
		line2 = v
		changed()
@export var hue_turn := Vector2(-0.025, 0.012):    # OK-HSL hue turn of the water near the camera (greener) and far off (bluer)
	set(v):
		hue_turn = v
		changed()
@export var horizon := [0.90, 0.22, 0.0]:
	set(v):
		horizon = v
		changed()
@export var shade := [0.76, 0.28, 0.03]:
	set(v):
		shade = v
		changed()
## the underwater colours, each [lightness, saturation, hue shift] as above
@export var under := {
	"under_sky": [0.975, 0.12, 0.0], "under_sky_edge": [0.91, 0.2, -0.03], "under_ring": [0.995, 0.08, 0.0],
	"under_tir": [0.64, 0.42, -0.05], "under_far": [0.52, 0.48, -0.06],
	"water_up": [0.74, 0.42, -0.06], "water_down": [0.4, 0.5, -0.05], "tint": [0.95, 0.3, -0.08],
	"vignette_color": [0.28, 0.45, -0.04]}:
	set(v):
		under = v
		changed()
@export var drift_share := 0.2        # the top foam net moves at this share of the venue's `wind` (the bottom slower: the shader's drift2_share)
@export var period := 8.0
@export var travel := 1.8
@export var line_alpha := 0.4
@export var far_fade := Vector2(25.0, 260.0)

var _mat: ShaderMaterial        # the top (translucent: shows what's under the water)
var _mat_u: ShaderMaterial      # the underside (Snell's window), every setting the same
var _under: MeshInstance3D
var _venue_node: Node = null
var _dirty := true
var _driven := false


func _hsl(v: Node, c: Array) -> Color:
	var h: float = v.hue() if v else 0.6
	return Color.from_ok_hsl(fposmod(h + float(c[2]), 1.0), float(c[1]), float(c[0]))


## The far water's colour, which the sky should meet at the horizon.
func horizon_color(v: Node) -> Color:
	return _hsl(v, horizon)


func _make(v: Node) -> void:
	_venue_node = v
	var m := ShaderMaterial.new()
	m.shader = SeaShader
	m.set_shader_parameter("water", _hsl(v, water))
	m.set_shader_parameter("water_alt", _hsl(v, water_alt))
	m.set_shader_parameter("water_down", _hsl(v, water_down))
	m.set_shader_parameter("line_color", _hsl(v, line))
	m.set_shader_parameter("line2_color", _hsl(v, line2))
	m.set_shader_parameter("foam_color", _hsl(v, foam))
	var w0 := _hsl(v, water)
	for pair in [["tint_near", hue_turn.x], ["tint_far", hue_turn.y]]:
		var wt := _hsl(v, [water[0], water[1], float(water[2]) + float(pair[1])])
		var a := wt.srgb_to_linear()
		var b := w0.srgb_to_linear()
		m.set_shader_parameter(pair[0], Vector3(a.r / b.r, a.g / b.g, a.b / b.b))
	m.set_shader_parameter("far", _hsl(v, horizon))
	m.set_shader_parameter("shade", _hsl(v, shade))
	m.set_shader_parameter("period", period)
	m.set_shader_parameter("drift", v.local_wind(self) * drift_share if v and v.has_method("local_wind") else Vector2(0.3, 0.1))
	m.set_shader_parameter("travel", travel)
	m.set_shader_parameter("line_alpha", line_alpha)
	m.set_shader_parameter("far_fade", far_fade)
	_cmdline(m, "--sea-set=")
	_mat = m
	for k in under:
		if str(k).begins_with("under_"):
			m.set_shader_parameter(k, _hsl(v, under[k]))
	_cmdline(m, "--sea-set=")
	# the underwater pass: a full-screen quad, shown only while the camera is under
	var um := ShaderMaterial.new()
	um.shader = UnderShader
	um.render_priority = 120
	for k in under:
		if not str(k).begins_with("under_"):
			um.set_shader_parameter(k, _hsl(v, under[k]))
	um.set_shader_parameter("water_y", global_position.y)
	_cmdline(um, "--under-set=")
	var quad := QuadMesh.new()
	quad.size = Vector2(2, 2)
	_under = MeshInstance3D.new()
	_under.mesh = quad
	_under.material_override = um
	_under.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_under.extra_cull_margin = 16384.0
	_under.visible = false
	_under.add_to_group("ink_lens")     # (ink_view.gd hands it the ink lines)
	put(_under)
	var plane := PlaneMesh.new()
	plane.size = Vector2(size, size)
	plane.subdivide_width = 0
	plane.subdivide_depth = 0
	m.render_priority = -100        # (first of the transparent things: smoke, outlines go over it)
	_mat_u = ShaderMaterial.new()
	_mat_u.shader = SeaUnderShader
	for u in SeaUnderShader.get_shader_uniform_list():
		var val = m.get_shader_parameter(u["name"])
		if val != null:
			_mat_u.set_shader_parameter(u["name"], val)
	for mat in [m, _mat_u]:
		var mi := MeshInstance3D.new()
		mi.mesh = plane
		mi.material_override = mat
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi.extra_cull_margin = 10.0
		put(mi)
	_dirty = true


func _cmdline(m: ShaderMaterial, flag: String) -> void:
	if Engine.is_editor_hint():
		return
	for a in OS.get_cmdline_user_args():
		if a.begins_with(flag):
			for kv in a.substr(flag.length()).split(";", false):
				var e := kv.split("=", true, 1)
				if e.size() == 2:
					m.set_shader_parameter(e[0].strip_edges(), str_to_var(e[1]))


func _both(k: String, val) -> void:
	_mat.set_shader_parameter(k, val)
	if _mat_u:
		_mat_u.set_shader_parameter(k, val)


## Gather every floating part's waterline into the shader.
func _gather() -> void:
	_dirty = false
	if _mat == null or _venue_node == null:
		return
	var a: Array = []
	var b: Array = []
	var c: Array = []
	for p in _venue_node._parts(_venue_node, []):
		if not p.has_method("waterline"):
			continue
		var k := 0
		for w in p.waterline():
			if a.size() >= 32:
				break
			var at: Vector2 = w["at"]
			var half: Vector2 = w["half"]
			a.append(Vector4(at.x, at.y, half.x, half.y))
			var ph := fposmod(float(hash(str(p.get_path()) + str(k)) % 1000) * 0.0137, period)
			b.append(Vector4(float(w.get("yaw", 0.0)), float(w.get("round", 0.1)), float(w.get("phase", ph)), float(w.get("strength", 1.0))))
			c.append(Vector4(float(w.get("in", -1e9)), float(w.get("out", 1e9)), 1.0 if w.get("contact", true) else 0.0, float(w.get("width", 1.0))))
			k += 1
	var n := a.size()
	while a.size() < 32:
		a.append(Vector4.ZERO)
		b.append(Vector4.ZERO)
		c.append(Vector4.ZERO)
	_both("body_a", a)
	_both("body_b", b)
	_both("body_c", c)
	_both("body_n", n)


func plan(_data: Dictionary, _win: Dictionary, _thuds: Array) -> void:
	_dirty = true       # (the whale's times are set in its own plan: gather on the next update)


func update(t: float) -> void:
	_driven = true
	if _dirty:
		_gather()
	if _mat:
		_both("now", t)


func _process(_delta: float) -> void:
	if _under:
		var cam := get_viewport().get_camera_3d()
		_under.visible = cam != null and cam.global_position.y < global_position.y
	if _driven:
		return
	if _dirty:
		_gather()
	if _mat:
		_both("now", Time.get_ticks_msec() / 1000.0)
