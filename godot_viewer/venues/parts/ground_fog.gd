@tool
extends "res://venues/venue_part.gd"
## Reactive ground fog: a low, translucent bank lying on the ground round this
## node's origin (the floor's middle, at the floor's height), over the dohyo's
## mound as well (`on_mound`: its slopes and clay, `mound_depth` deep there),
## that the replay stirs. Reusable: any venue adds one and sets it up in the
## inspector; on the bare dohyo the replay viewer adds one (`--ground-fog=1`,
## build(null): no venue, so its colours come from `bare_colors`).
##
##   - The bank drifts with the `wind`, turns in eddies (curl noise, `curl_*`)
##     and churns slowly.
##   - Wrestler parts in it clear a spot that refills over `refill` s,
##     dragging the bank along as they move.
##   - Every ground thud from `ripple_min` (N) up, and the bout-ending touch,
##     sends a ring across it (a foot's thud counts FOOT_SHARE of its force).
##
## All of it closed form in the replay clock: plan() turns the replay into
## stirs (a float texture) and ripples once, update(t) sets the time. The
## field shader (ground_fog_field.gdshader) draws the bank's depth over the
## area into a `resolution`² float viewport each frame, and ground_fog.gdshader
## raymarches it in a box, translucent in crisp steps (`style`: bands,
## contours or halftone; `-- --fog-style=NAME` overrides it for comparing).
## Colours are venue roles; in the editor it drifts on the wall clock.
## `-- --ground-fog=0` leaves every venue's out (to compare).

const ReplayGeoms = preload("res://replay_geoms.gd")
const DohyoShape = preload("res://dohyo_shape.gd")
const FieldShader = preload("res://venues/ground_fog_field.gdshader")
const FogShader = preload("res://venues/ground_fog.gdshader")

const MAX_RIPPLES := 32         # keep in step with ground_fog_field.gdshader
const FOOT_SHARE := 0.35
const STIR_DT := 0.06           # s between a part's stirs while it's in the bank ...
const STIR_MOVE := 0.12         # ... or sooner, once it has moved this far (m)
const STYLES := ["bands", "contours", "halftone"]

@export var half_size := Vector2(9.5, 9.0):        # m: the area it lies over (half)
	set(v):
		half_size = v
		changed()
@export var depth := 0.42:                         # m: the bank's full depth on the floor (keep it under raised floors)
	set(v):
		depth = v
		changed()
@export var on_mound := true:                      # lie over the dohyo's mound too (else the flat floor only)
	set(v):
		on_mound = v
		changed()
@export var mound_depth := 0.22:                   # m: its full depth over the clay (thinner: the ring stays readable)
	set(v):
		mound_depth = v
		changed()
@export var resolution := 256:
	set(v):
		resolution = v
		changed()
@export_group("Bank")
@export var noise_scale := 0.3                     # noise cells per metre
@export var coverage := 0.46                       # noise level the banks start at (higher: less fog)
@export var soft := 0.12
@export var lumps := 0.55                          # share of the depth the billows on top take
@export var lump_scale := 2.2
@export var wind := Vector2(0.18, 0.06)            # m/s, the steady drift
@export var churn := 0.04                          # the noise's own change per s
@export var curl_scale := 0.45                     # swirl cells per metre
@export var curl_strength := 0.6                   # m the swirls move it
@export var curl_speed := 0.12                     # how fast they turn over
@export var edge := 1.2                            # m at the area's edge it thins over
@export var keep_out := 0.0                        # m: half a square round the middle kept clear (0: none; < 0: the clay's top)
@export var keep_out_edge := 0.25
@export_group("Stirring")
@export var refill := 4.0                          # s for a cleared spot to fill back (1/e)
@export var clear_pad := 0.2                       # m round a part that clears
@export var drag := 0.5                            # s of a part's velocity the bank is dragged by
@export var drag_time := 1.5
@export_group("Ripples")
@export var ripple_min := 1500.0                   # N
@export var ripple_full := 6000.0                  # N: a full ring (log scale between)
@export var ripple_amp := 1.0                      # of the bank's depth, a full ring
@export var ripple_speed := 2.5
@export var ripple_width := 0.45
@export var ripple_life := 1.2
@export_group("Look")
@export_enum("bands", "contours", "halftone") var style := 1
@export var bands := 3.0                           # opacity steps
@export var density := 2.2                         # per m of fog a ray crosses
@export var opacity := 0.6                         # the thickest fog's
@export var dot_px := 7.0                          # halftone cell (pixels)
@export var lit_role := "paper"
@export var shade_role := "tint"
@export var thick_role := "paper"
@export var ink_role := "base"
@export var shade_at := 0.55
## Colours without a venue (the bare dohyo): lit, shade, thick, ink.
@export var bare_colors := [Color("f7f3f9"), Color("ddd5ea"), Color("fbf9fc"), Color("a99cc2")]

var _vp: SubViewport = null
var _field_mat: ShaderMaterial = null
var _fog_mat: ShaderMaterial = null
var _stir_t := PackedFloat32Array()     # the stirs' times, sorted, for the window
var _planned := false


func _make(v: Node) -> void:
	_vp = null
	_field_mat = null
	if "--ground-fog=0" in OS.get_cmdline_user_args():
		return
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--fog-style=") and arg.substr(12) in STYLES:
			style = STYLES.find(arg.substr(12))
	_vp = SubViewport.new()
	_vp.size = Vector2i(resolution, resolution)
	_vp.use_hdr_2d = true                 # float texels: depths above 1 (ripples) survive
	_vp.transparent_bg = false
	_vp.disable_3d = true
	_vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	_vp.set_meta("built", true)
	add_child(_vp)
	var rect := ColorRect.new()
	rect.size = Vector2(resolution, resolution)
	_field_mat = ShaderMaterial.new()
	_field_mat.shader = FieldShader
	rect.material = _field_mat
	_vp.add_child(rect)
	_fog_mat = ShaderMaterial.new()
	_fog_mat.shader = FogShader
	_fog_mat.render_priority = 1          # (after the dust, which writes its depth)
	_fog_mat.set_shader_parameter("field", _vp.get_texture())
	var cols: Array = bare_colors
	if v:
		cols = [v.tone(lit_role), v.tone(shade_role), v.tone(thick_role), v.tone(ink_role)]
	for i in 4:
		_fog_mat.set_shader_parameter(["lit", "shade", "thick", "ink"][i], cols[i])
	var env: Environment = v.environment() if v and v.has_method("environment") else null
	if env and env.fog_enabled:
		_fog_mat.set_shader_parameter("haze_color", env.fog_light_color)
		_fog_mat.set_shader_parameter("haze", Vector3(env.fog_depth_begin, env.fog_depth_end, env.fog_density))
	else:
		_fog_mat.set_shader_parameter("haze", Vector3(0, 1, 0))
	var box := MeshInstance3D.new()
	box.name = "FogBox"
	var bm := BoxMesh.new()
	bm.size = Vector3.ONE
	box.mesh = bm
	box.material_override = _fog_mat
	box.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var top := maxf(depth, (DohyoShape.value("clay_height") + mound_depth) if on_mound else 0.0) * (1.0 + ripple_amp) + 0.05
	put(box, Transform3D(Basis().scaled(Vector3(2.0 * half_size.x, top, 2.0 * half_size.y)), Vector3(0, top * 0.5, 0)))
	_apply()
	if not _planned:
		_set_stirs([], [])


## The settings into the shaders (each frame is cheap enough: a handful of uniforms).
func _apply() -> void:
	if _field_mat == null:
		return
	var g := global_transform.origin
	for m in [_field_mat, _fog_mat]:
		m.set_shader_parameter("centre", Vector2(g.x, g.z))
		m.set_shader_parameter("half_size", half_size)
	_fog_mat.set_shader_parameter("floor_y", g.y)
	_fog_mat.set_shader_parameter("depth", depth)
	_fog_mat.set_shader_parameter("mound_depth", mound_depth)
	_fog_mat.set_shader_parameter("mound", Vector3(DohyoShape.value("clay_top_half"), DohyoShape.value("clay_base_half"),
		DohyoShape.value("clay_height")) if on_mound else Vector3.ZERO)
	for k in ["style", "bands", "density", "opacity", "dot_px", "shade_at"]:
		_fog_mat.set_shader_parameter(k, get(k))
	var ko := keep_out if keep_out >= 0.0 else DohyoShape.value("clay_top_half") + 0.1
	_field_mat.set_shader_parameter("keep_out", Vector2.ONE * ko)
	for k in ["lumps", "lump_scale", "keep_out_edge", "noise_scale", "coverage", "soft", "wind", "churn",
			"curl_scale", "curl_strength", "curl_speed", "edge", "refill", "drag", "drag_time",
			"ripple_speed", "ripple_width", "ripple_life"]:
		_field_mat.set_shader_parameter(k, get(k))
	var v := _venue()
	var key: Node = v.get("_key") if v else null
	_fog_mat.set_shader_parameter("sun_dir", key.global_transform.basis.z if key else _default_sun())


static func _default_sun() -> Vector3:
	var s := Style.sun()      # the bare dohyo's
	var d := s.transform.basis.z
	s.free()
	return d


## Over world spot (x, z): the fog's top at its full depth, and that depth
## (for deciding what stirs it, and how much).
func _full_top(x: float, z: float) -> Vector2:
	var fy := global_transform.origin.y
	if not on_mound:
		return Vector2(fy + depth, depth)
	var g := DohyoShape.ground_y(x - global_transform.origin.x, z - global_transform.origin.z) \
		+ fy + DohyoShape.value("clay_height")
	var d := lerpf(depth, mound_depth, clampf((g - fy) / DohyoShape.value("clay_height"), 0.0, 1.0))
	return Vector2(g + d, d)


# --------------------------------------------------------------- reactions

func plan(data: Dictionary, win: Dictionary, thuds: Array) -> void:
	var stirs: Array = []       # [t, x, z, r, vx, vz, strength]
	var frames: Array = data.get("frames", [])
	var dt := float(data.get("dt", 0.02))
	for w in ReplayGeoms.wrestlers(data):
		var geoms: Array = w["geoms"]
		var last := {}          # geom index -> [t, xz]
		for f in frames.size():
			var caps := ReplayGeoms.world(geoms, frames, [f, f, 0.0])
			var t := f * dt
			for k in caps.size():
				var a: Vector3 = caps[k][0]
				var b: Vector3 = caps[k][1]
				var r: float = caps[k][2]
				var lowp := a if a.y < b.y else b
				var low := lowp.y - r
				var ft := _full_top(lowp.x, lowp.z)
				if low > ft.x:
					continue
				var mid := (a + b) * 0.5
				var xz := Vector2(mid.x, mid.z)
				var prev = last.get(k)
				if prev != null and t - float(prev[0]) < STIR_DT and xz.distance_to(prev[1]) < STIR_MOVE:
					continue
				var vel := Vector2.ZERO
				if prev != null:
					vel = (xz - (prev[1] as Vector2)) / maxf(t - float(prev[0]), dt)
					vel = vel.limit_length(4.0)
				var into := clampf((ft.x - low) / maxf(ft.y, 0.01), 0.0, 1.0)
				stirs.append([t, xz.x, xz.y, r + clear_pad + 0.5 * (a - b).length(), vel.x, vel.y, sqrt(into)])
				last[k] = [t, xz]
	stirs.sort_custom(func(p, q): return p[0] < q[0])
	var ripples: Array = []
	for th in thuds:
		var smack := float(th["smack"]) * (FOOT_SHARE if str(th.get("part", "")).begins_with("foot") else 1.0)
		if smack < ripple_min:
			continue
		var k := clampf(log(smack / ripple_min) / log(ripple_full / ripple_min), 0.0, 1.0)
		var at: Array = th["at"]
		ripples.append([float(th["t"]), at[0], at[2], ripple_amp * (0.3 + 0.7 * k)])
	if not win.is_empty():
		var wa: Vector3 = win["at"]
		ripples.append([float(win["t"]), wa.x, wa.z, ripple_amp])
	ripples.sort_custom(func(p, q): return p[0] < q[0])
	_set_stirs(stirs, ripples.slice(0, MAX_RIPPLES))
	_planned = true


func _set_stirs(stirs: Array, ripples: Array) -> void:
	if _field_mat == null:
		return
	var n := maxi(stirs.size(), 1)
	var img := Image.create(n, 2, false, Image.FORMAT_RGBAF)
	_stir_t = PackedFloat32Array()
	for i in stirs.size():
		var s: Array = stirs[i]
		img.set_pixel(i, 0, Color(s[0], s[1], s[2], s[3]))
		img.set_pixel(i, 1, Color(s[4], s[5], s[6], 0.0))
		_stir_t.append(s[0])
	_field_mat.set_shader_parameter("stirs", ImageTexture.create_from_image(img))
	var arr := PackedVector4Array()
	for r in ripples:
		arr.append(Vector4(r[0], r[1], r[2], r[3]))
	while arr.size() < MAX_RIPPLES:
		arr.append(Vector4(-1e6, 0, 0, 0))
	_field_mat.set_shader_parameter("ripples", arr)
	_field_mat.set_shader_parameter("ripple_n", ripples.size())
	_field_mat.set_shader_parameter("stir_from", 0)
	_field_mat.set_shader_parameter("stir_to", 0)


func update(t: float) -> void:
	if _field_mat == null:
		return
	_apply()
	_field_mat.set_shader_parameter("now", t)
	# only stirs from the last few refills can still show, and none from the future
	var window := 4.0 * maxf(refill, drag_time)
	_field_mat.set_shader_parameter("stir_from", _stir_t.bsearch(t - window))
	_field_mat.set_shader_parameter("stir_to", _stir_t.bsearch(t, false))


func _process(_delta: float) -> void:
	if Engine.is_editor_hint() and _field_mat:
		update(Time.get_ticks_msec() / 1000.0)
