extends Control
## Turing lab: an animated reaction-diffusion (activator-inhibitor) labyrinth,
## for trying the look. A ring of HDR SubViewports each runs one step of
## turing_step.gdshader on the one before it (so several steps a frame), and
## turing_show.gdshader draws the last as ink on paper with a crisp edge.
##
##   -- [--cell=PX] [--steps=N] [--scale=K] [--ink=HEX] [--paper=HEX]
##      [--set=key=value;...] [--shot=F:\abs\out.png [--at=S]]
##
## --cell: screen pixels per sim texel (3); --steps: steps per frame (4);
## --scale: pattern size (1); --set: turing_step uniforms (rate, drift, stretch,
## drift_speed, bias, r_act, r_inh). Keys: space pause, R reseed, [ ] pattern
## size, - = drift speed, left drag seeds noise, right drag erases.

const STEP := preload("res://turing_step.gdshader")
const SHOW := preload("res://turing_show.gdshader")
const Style = preload("res://style.gd")

var cell := 3.0
var steps := 4
var scale_k := 1.0
var shot := ""
var at := 6.0
var paused := false

var _vps: Array[SubViewport] = []
var _mats: Array[ShaderMaterial] = []
var _show: ShaderMaterial
var _rect: ColorRect
var _sim_time := 0.0
var _seed_frames := 2
var _overrides := {}
var _brush := Vector3(-1, -1, -1)
var _brush_sign := 1.0
var _clock := 0.0


func _ready() -> void:
	var ink := Style.INK
	var paper := Style.PAPER
	for arg in OS.get_cmdline_user_args():
		var kv := arg.trim_prefix("--").split("=", true, 1)
		var v: String = kv[1] if kv.size() > 1 else ""
		match kv[0]:
			"cell": cell = maxf(1.0, v.to_float())
			"steps": steps = maxi(2, v.to_int())
			"scale": scale_k = v.to_float()
			"ink": ink = Color(v)
			"paper": paper = Color(v)
			"shot": shot = v
			"at": at = v.to_float()
			"set":
				for pair in v.split(";", false):
					var p := pair.split("=")
					if p.size() == 2:
						_overrides[p[0].strip_edges()] = p[1].to_float()

	_rect = ColorRect.new()
	_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	_show = ShaderMaterial.new()
	_show.shader = SHOW
	_show.set_shader_parameter("ink", ink)
	_show.set_shader_parameter("paper", paper)
	_rect.material = _show
	add_child(_rect)
	_build()
	get_viewport().size_changed.connect(_build)


func _build() -> void:
	for vp in _vps:
		vp.queue_free()
	_vps.clear()
	_mats.clear()
	var win := get_viewport_rect().size
	var size := Vector2i(maxi(16, int(win.x / cell)), maxi(16, int(win.y / cell)))
	for i in steps:
		var vp := SubViewport.new()
		vp.size = size
		vp.use_hdr_2d = true
		vp.disable_3d = true
		vp.transparent_bg = false
		vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
		var r := ColorRect.new()
		r.size = Vector2(size)
		var m := ShaderMaterial.new()
		m.shader = STEP
		m.set_shader_parameter("texel", Vector2(1.0 / size.x, 1.0 / size.y))
		for k in _overrides:
			m.set_shader_parameter(k, _overrides[k])
		r.material = m
		vp.add_child(r)
		add_child(vp)
		_vps.append(vp)
		_mats.append(m)
	# Each reads the one before it; the first reads the last (last frame's).
	for i in steps:
		_mats[i].set_shader_parameter("prev", _vps[(i - 1 + steps) % steps].get_texture())
	_show.set_shader_parameter("state", _vps[steps - 1].get_texture())
	_apply_scale()
	_seed_frames = 2


func _apply_scale() -> void:
	var ra: float = _overrides.get("r_act", 1.6)
	var ri: float = _overrides.get("r_inh", 4.2)
	for m in _mats:
		m.set_shader_parameter("r_act", ra * scale_k)
		m.set_shader_parameter("r_inh", ri * scale_k)


func _process(delta: float) -> void:
	_clock += delta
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
		m.set_shader_parameter("brush", _brush)
		m.set_shader_parameter("brush_sign", _brush_sign)
	if shot != "" and _clock >= at:
		get_viewport().get_texture().get_image().save_png(shot)
		print("saved ", shot)
		get_tree().quit()


func _input(event: InputEvent) -> void:
	if event is InputEventKey and event.pressed and not event.echo:
		match event.keycode:
			KEY_SPACE: paused = not paused
			KEY_R: _seed_frames = 2
			KEY_BRACKETLEFT:
				scale_k = maxf(0.4, scale_k / 1.15)
				_apply_scale()
			KEY_BRACKETRIGHT:
				scale_k = minf(4.0, scale_k * 1.15)
				_apply_scale()
			KEY_MINUS, KEY_EQUAL:
				var ds: float = _overrides.get("drift_speed", 0.04)
				ds = ds / 1.5 if event.keycode == KEY_MINUS else ds * 1.5
				_overrides["drift_speed"] = ds
				for m in _mats:
					m.set_shader_parameter("drift_speed", ds)
				print("drift_speed ", ds)
	var held := Input.get_mouse_button_mask()
	if event is InputEventMouse and held & (MOUSE_BUTTON_MASK_LEFT | MOUSE_BUTTON_MASK_RIGHT):
		var win := get_viewport_rect().size
		var p: Vector2 = event.position / win
		_brush = Vector3(p.x, p.y, 0.035)
		_brush_sign = 1.0 if held & MOUSE_BUTTON_MASK_LEFT else -1.0
	elif event is InputEventMouseButton and not event.pressed:
		_brush = Vector3(-1, -1, -1)
