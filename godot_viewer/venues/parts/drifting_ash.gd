@tool
extends "res://venues/venue_part.gd"
## Ash drifting down: `count` little flat flakes falling slowly from a disc
## `top` m above this node (an oculus, say: `source` m across) to its origin's
## height (the floor), spreading out as they fall (`spread`), carried by a
## gentle `wind`, swaying side to side as a leaf does and tumbling as they
## sway (a flake's width turns with its flip, its two faces two tones).
## Reusable: drop one under any opening. `-- --ash=0` leaves every venue's out.
##
## Closed form in the replay clock (drifting_ash.gdshader): a flake's height
## is a sawtooth in t, each fall from a new spot (hashed from its fall count),
## so nothing is simulated and scrubbing and slowmo just work. Hard thuds and
## the bout-ending touch puff the low flakes near them up and out, settling
## back over `puff_time`. A flake shrinks to nothing as it lands. Flakes near
## the camera (`near_fade`) fade out unless they're out at the screen's edge
## (`clear_middle`), so they frame the bout without blocking it. Flakes in a
## spotlight's beam (any part with beams(): light_truss.gd) light up in its
## colour (`beam_lit`), so the beams show through the falling ash.

const AshShader = preload("res://venues/drifting_ash.gdshader")
const MAX_THUDS := 8
const MAX_BEAMS := 8
const FOOT_SHARE := 0.35        # of a foot's thud that counts

@export var count := 1400:
	set(v):
		count = v
		changed()
@export var top := 16.0:                   # m above this node where they appear
	set(v):
		top = v
		changed()
@export var source := 5.4:                 # m: the disc they fall from, its radius
	set(v):
		source = v
		changed()
@export var spread := 1.6:                 # how much wider the cloud is at the floor than at the top
	set(v):
		spread = v
		changed()
@export var fall := 0.32:                  # m/s, on average
	set(v):
		fall = v
		changed()
@export var wind := Vector2(0.05, 0.02):   # m/s, on top of the venue's `wind`
	set(v):
		wind = v
		changed()
@export var upwind := 0.0:                 # share of a fall's drift each starts upwind (0.5: centred on the node)
	set(v):
		upwind = v
		changed()
@export var corner := 0.45:                # flake corner rounding (1: round)
	set(v):
		corner = v
		changed()
@export var sway := 0.35:                  # m side to side
	set(v):
		sway = v
		changed()
@export var sway_period := 4.5:            # s, on average
	set(v):
		sway_period = v
		changed()
@export var size := 0.035:                 # m across
	set(v):
		size = v
		changed()
@export var min_px := 1.4:                 # never smaller than this on screen
	set(v):
		min_px = v
		changed()
@export var color_role := "light":         # the lit face
	set(v):
		color_role = v
		changed()
@export var shade_role := "shade":         # the other face
	set(v):
		shade_role = v
		changed()
@export var grey := 0.7:                   # how far the roles are greyed toward ash
	set(v):
		grey = v
		changed()
@export var tiers := Vector3(0, 0, 0):     # stands to land on: the apothem they start at (0: none), first height, rise per m
	set(v):
		tiers = v
		changed()
@export var seed := 0:
	set(v):
		seed = v
		changed()
@export var puff := 0.9                   # m a full-strength thud lifts the low flakes
@export var puff_radius := 3.0            # m round the thud it reaches
@export var puff_time := 2.5              # s they settle over
@export var puff_min := 4000.0            # N: the smacking force that starts to puff them
@export var puff_full := 10000.0          # ... and fully
@export var beam_lit := 0.9                # how far a flake in a spotlight turns to its colour (0: not at all)
@export var near_fade := Vector2(1.5, 4.0)        # m from the camera: flakes gone .. whole (out of the way of the bout)
@export var clear_middle := Vector2(0.55, 0.85)   # ... but only in the screen's middle: radius faded .. kept

var _mat: ShaderMaterial
var _thuds: Array = []      # [t, x, z, strength], by t
var _driven := false
var _beams_done := false


func _make(v: Node) -> void:
	_mat = null
	if not Engine.is_editor_hint() and "--ash=0" in OS.get_cmdline_user_args():
		return
	var m := ShaderMaterial.new()
	m.shader = AshShader
	for k in ["count", "top", "source", "spread", "fall", "wind", "upwind", "corner", "sway", "sway_period", "size", "min_px",
			"puff", "puff_radius", "puff_time", "near_fade", "clear_middle"]:
		m.set_shader_parameter(k, get(k))
	m.set_shader_parameter("seed", float(seed) * 17.3)
	var w: Vector2 = wind + (v.local_wind(self) if v and v.has_method("local_wind") else Vector2.ZERO)
	m.set_shader_parameter("wind", w)     # its own drift plus the venue's wind
	m.set_shader_parameter("tiers", tiers)
	var DS = load("res://dohyo_shape.gd")
	m.set_shader_parameter("mound", Vector3(DS.value("clay_top_half"), DS.value("clay_base_half"), DS.value("clay_height")))
	var c := Color(0.9, 0.9, 0.9)
	var s := Color(0.7, 0.7, 0.7)
	if v:
		c = v.tone(color_role)
		s = v.tone(shade_role)
		c = Color.from_ok_hsl(c.ok_hsl_h, c.ok_hsl_s * (1.0 - grey), c.ok_hsl_l)
		s = Color.from_ok_hsl(s.ok_hsl_h, s.ok_hsl_s * (1.0 - grey), s.ok_hsl_l)
	m.set_shader_parameter("color", c)
	m.set_shader_parameter("shade", s)
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.mesh = QuadMesh.new()
	mm.instance_count = count
	for i in count:
		mm.set_instance_transform(i, Transform3D.IDENTITY)
	var mmi := MultiMeshInstance3D.new()
	mmi.name = "Ash"
	mmi.multimesh = mm
	mmi.material_override = m
	mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var R := source * spread + sway + w.length() * top / maxf(fall, 0.01) + puff_radius
	mmi.custom_aabb = AABB(Vector3(-R, -1.0, -R), Vector3(2.0 * R, top + 2.0 + puff, 2.0 * R))
	put(mmi)
	_mat = m
	_beams_done = false


## The venue's spotlight cones into the shader (once every part is built).
func _find_beams() -> void:
	_beams_done = true
	var v := _venue()
	if v == null or beam_lit <= 0.0:
		return
	var at := []
	var dirs := []
	var col := Color(1, 0.97, 0.9)
	var inv := global_transform.affine_inverse()
	for p in v._part_list:
		if not p.has_method("beams"):
			continue
		col = p.light_color(v)
		for b in p.beams():
			if at.size() >= MAX_BEAMS:
				break
			var apex: Vector3 = inv * (b[0] as Vector3)
			var axis: Vector3 = (inv.basis * (b[1] as Vector3)).normalized()
			at.append(Vector4(apex.x, apex.y, apex.z, cos(float(b[2]))))
			dirs.append(Vector4(axis.x, axis.y, axis.z, float(b[3])))
	var n := at.size()
	while at.size() < MAX_BEAMS:
		at.append(Vector4.ZERO)
		dirs.append(Vector4.ZERO)
	_mat.set_shader_parameter("beam_at", at)
	_mat.set_shader_parameter("beam_dir", dirs)
	_mat.set_shader_parameter("beam_n", n)
	_mat.set_shader_parameter("beam_color", col)
	_mat.set_shader_parameter("beam_lit", beam_lit)


func plan(_data: Dictionary, win: Dictionary, thuds: Array) -> void:
	_thuds.clear()
	var o := global_transform
	for th in thuds:
		var smack := float(th["smack"]) * (FOOT_SHARE if str(th.get("part", "")).begins_with("foot") else 1.0)
		var s := clampf((smack - puff_min) / maxf(puff_full - puff_min, 1.0), 0.0, 1.0)
		if s > 0.0:
			var a: Array = th["at"]
			var p := o.affine_inverse() * Vector3(a[0], a[1], a[2])
			_thuds.append([float(th["t"]), p.x, p.z, s])
	if not win.is_empty():
		var p := o.affine_inverse() * (win["at"] as Vector3)
		_thuds.append([float(win["t"]), p.x, p.z, 0.8])
	_thuds.sort_custom(func(a, b): return a[0] < b[0])


func update(t: float) -> void:
	_driven = true
	if _mat == null:
		return
	_find_beams()     # every frame: following spots turn
	_mat.set_shader_parameter("now", t)
	var keep := puff_time * 4.0
	var list: Array = []
	for th in _thuds:
		if th[0] > t:
			break
		if t - th[0] < keep:
			list.append(Vector4(th[0], th[1], th[2], th[3]))
	if list.size() > MAX_THUDS:
		list = list.slice(list.size() - MAX_THUDS)
	var n := list.size()
	while list.size() < MAX_THUDS:
		list.append(Vector4(-1e6, 0.0, 0.0, 0.0))
	_mat.set_shader_parameter("thuds", list)
	_mat.set_shader_parameter("thud_n", n)


func _process(_delta: float) -> void:
	if not _driven:
		update(Time.get_ticks_msec() / 1000.0)
		_driven = false
