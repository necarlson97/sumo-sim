extends Control
## An animated reaction-diffusion (activator-inhibitor) labyrinth filling this
## control: a ring of HDR SubViewports each runs one step of turing_step.gdshader
## on the one before it (so `steps` steps a frame), and turing_show.gdshader
## draws the last as `ink` on `paper` with a crisp edge. The Turing lab
## (turing_lab.gd) and the versus screen (versus.gd) use it.
##
## Set the vars before adding it to the tree; after, call set_colors,
## apply_scale, set_uniform or reseed.

const STEP := preload("res://turing_step.gdshader")
const SHOW := preload("res://turing_show.gdshader")
const Style = preload("res://style.gd")

var cell := 3.0              # screen pixels per sim texel
var steps := 4               # steps per frame
var scale_k := 1.0           # pattern size
var ink := Style.INK
var paper := Style.PAPER
var overrides := {}          # turing_step uniforms (rate, drift, stretch, drift_speed, bias, r_act, r_inh)
var paused := false
var brush := Vector3(-1, -1, -1)   # xy uv, z radius in uv; < 0 off
var brush_sign := 1.0

var _vps: Array[SubViewport] = []
var _mats: Array[ShaderMaterial] = []
var _show: ShaderMaterial
var _rect: ColorRect
var _sim_time := 0.0
var _seed_frames := 2


func _ready() -> void:
	set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	_rect = ColorRect.new()
	_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_show = ShaderMaterial.new()
	_show.shader = SHOW
	_rect.material = _show
	add_child(_rect)     # (the steps' SubViewports go beside it, not under it: under it they never drew)
	set_colors(ink, paper)
	_build()
	get_viewport().size_changed.connect(_build)


func set_colors(ink_c: Color, paper_c: Color) -> void:
	ink = ink_c
	paper = paper_c
	if _show:
		_show.set_shader_parameter("ink", ink)
		_show.set_shader_parameter("paper", paper)


## Start again from noise.
func reseed() -> void:
	_seed_frames = 2


func set_uniform(key: String, value) -> void:
	overrides[key] = value
	for m in _mats:
		m.set_shader_parameter(key, value)


func _build() -> void:
	for vp in _vps:
		vp.queue_free()
	_vps.clear()
	_mats.clear()
	var win := get_viewport_rect().size
	var px := Vector2i(maxi(16, int(win.x / cell)), maxi(16, int(win.y / cell)))
	for i in steps:
		var vp := SubViewport.new()
		vp.size = px
		vp.use_hdr_2d = true
		vp.disable_3d = true
		vp.transparent_bg = false
		vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
		var r := ColorRect.new()
		r.size = Vector2(px)
		var m := ShaderMaterial.new()
		m.shader = STEP
		m.set_shader_parameter("texel", Vector2(1.0 / px.x, 1.0 / px.y))
		for k in overrides:
			m.set_shader_parameter(k, overrides[k])
		r.material = m
		vp.add_child(r)
		add_child(vp)
		_vps.append(vp)
		_mats.append(m)
	# Each reads the one before it; the first reads the last (last frame's).
	for i in steps:
		_mats[i].set_shader_parameter("prev", _vps[(i - 1 + steps) % steps].get_texture())
	_show.set_shader_parameter("state", _vps[steps - 1].get_texture())
	apply_scale()
	_seed_frames = 2


func apply_scale() -> void:
	var ra: float = overrides.get("r_act", 1.6)
	var ri: float = overrides.get("r_inh", 4.2)
	for m in _mats:
		m.set_shader_parameter("r_act", ra * scale_k)
		m.set_shader_parameter("r_inh", ri * scale_k)


func _process(delta: float) -> void:
	if not paused:
		_sim_time += delta
	var seeding := _seed_frames > 0
	_seed_frames -= 1
	for vp in _vps:
		vp.render_target_update_mode = (SubViewport.UPDATE_ALWAYS
				if (not paused or seeding) else SubViewport.UPDATE_DISABLED)
	for m in _mats:
		m.set_shader_parameter("seed", seeding)
		m.set_shader_parameter("time", _sim_time)
		m.set_shader_parameter("brush", brush)
		m.set_shader_parameter("brush_sign", brush_sign)
