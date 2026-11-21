@tool
extends "res://venues/venue_part.gd"
## Rising mist (reusable; Lantern Hall): faint plumes of merged round puffs
## (metaballs) rising out of the ground at `vents` spots scattered over the
## square ring `keep_out` + 1 .. `extent` round this node (on the floor,
## unturned), seeded. Each vent stands on whatever raised ground is there (any
## part's raised_ground(): hinadan.gd plots, block.gd platforms), else the floor.
## One flat colour (the ground fog's, `color_role`), very see-through (`tint`),
## fading to nothing by `fade_height` over its ground and over the ring. Round
## puffs look the same from every side and are drawn in 3D (sphere-traced, with
## the scene's depth), so the plumes hold up as the camera moves round and
## through them. Closed form in the replay clock (rising_mist.gdshader).
## `-- --mist=0` leaves it out; `-- --mist-set=key=value;...` tries the shader's
## settings (values as GDScript, e.g. `tint=0.2;puffs=6`).

const MistShader = preload("res://venues/rising_mist.gdshader")

@export var vents := 25:
	set(v):
		vents = v
		changed()
@export var extent := 14.5:
	set(v):
		extent = v
		changed()
@export var keep_out := 5.0:
	set(v):
		keep_out = v
		changed()
@export var min_gap := 2.2:                 # m between vents
	set(v):
		min_gap = v
		changed()
@export var size_range := Vector2(0.5, 1.5):    # each vent's size (its puffs, wobble and wander), seeded
	set(v):
		size_range = v
		changed()
@export var seed := 3:
	set(v):
		seed = v
		changed()
@export_group("Look")
@export var puffs := 5
@export var period := 16.0
@export var rise := 2.6
@export var r_start := 0.35
@export var r_end := Vector2(1.0, 1.6)
@export var blend := 0.6
@export var drift := 0.35
@export var wander := 0.35
@export var wobble := 0.12
@export var tint := 0.18
@export var fade_height := 2.0
@export var color_role := "paper"
@export var test_color := Color(0, 0, 0, 0)   # alpha > 0: this colour instead of color_role's (for testing, e.g. red)

var _mat: ShaderMaterial = null
var _driven := false


func _make(v: Node) -> void:
	_mat = null
	var args := OS.get_cmdline_user_args() if not Engine.is_editor_hint() else PackedStringArray()
	if "--mist=0" in args:
		return
	var m := ShaderMaterial.new()
	m.shader = MistShader
	m.render_priority = 2          # (after the ground fog)
	var wind: Vector2 = v.wind if v and "wind" in v else Vector2.ZERO
	var shader_keys := ["puffs", "period", "rise", "r_start", "r_end", "blend", "drift", "wander", "wobble", "tint", "fade_height", "keep_out"]
	for k in shader_keys:
		m.set_shader_parameter(k, get(k))
	m.set_shader_parameter("wind", wind)
	m.set_shader_parameter("color", v.tone(color_role) if v else Color(0.97, 0.95, 0.99))
	if test_color.a > 0.0:
		m.set_shader_parameter("color", Color(test_color, 1.0))
	var env: Environment = v.environment() if v and v.has_method("environment") else null
	if env and env.fog_enabled:
		m.set_shader_parameter("haze_color", env.fog_light_color)
		m.set_shader_parameter("haze", Vector3(env.fog_depth_begin, env.fog_depth_end, env.fog_density))
	for a in args:
		if a.begins_with("--mist-set="):
			for kv in a.trim_prefix("--mist-set=").split(";", false):
				var eq := kv.find("=")
				if eq > 0:
					m.set_shader_parameter(kv.substr(0, eq).strip_edges(), str_to_var(kv.substr(eq + 1)))
	# the vents, and the ground under each
	var raised: Array = []
	if v and "_part_list" in v:
		for p in v._part_list:
			if p.has_method("raised_ground"):
				var r: Array = p.raised_ground()
				if r.size() == 2:
					raised.append(r)
	var rng := RandomNumberGenerator.new()
	rng.seed = seed * 4099 + 11
	var spots: Array = []
	var tries := 0
	while spots.size() < vents and tries < vents * 200:
		tries += 1
		var p := Vector2(rng.randf_range(-extent, extent), rng.randf_range(-extent, extent))
		if maxf(absf(p.x), absf(p.y)) < keep_out + 1.0:
			continue
		var ok := true
		for q in spots:
			if (q as Vector2).distance_to(p) < min_gap:
				ok = false
				break
		if ok:
			spots.append(p)
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_custom_data = true
	mm.mesh = BoxMesh.new()
	mm.instance_count = spots.size()
	var o := global_position
	var P := period * 1.15
	var drift_v := wind * drift * P
	for i in spots.size():
		var p: Vector2 = spots[i]
		var k := snappedf(rng.randf_range(size_range.x, size_range.y), 0.01)
		var reach := (r_end.y + get_wander_reach()) * k
		var w := Vector3(o.x + p.x, o.y, o.z + p.y)
		for r in raised:
			var rect: Rect2 = r[0]
			if rect.has_point(Vector2(w.x, w.z)):
				w.y = maxf(w.y, float(r[1]))
		# the box: from the vent to the top of its rise, carried downwind, plus a puff's reach
		var lo := Vector3(minf(0.0, drift_v.x), -0.05, minf(0.0, drift_v.y)) - Vector3(reach, 0, reach)
		var hi := Vector3(maxf(0.0, drift_v.x), rise + r_end.y * k, maxf(0.0, drift_v.y)) + Vector3(reach, 0, reach)
		var size := hi - lo
		var centre := (lo + hi) * 0.5
		var local := Vector3(p.x, w.y - o.y, p.y) + centre
		mm.set_instance_transform(i, Transform3D(Basis().scaled(size), local))
		mm.set_instance_custom_data(i, Color(w.x, w.y, w.z, roundf(k * 100.0) + rng.randf_range(0.0, 0.999)))      # (size and seed packed: the shader's vent.w)
	var mi := MultiMeshInstance3D.new()
	mi.name = "RisingMist"
	mi.multimesh = mm
	mi.material_override = m
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.custom_aabb = AABB(Vector3(-extent - 8, -1, -extent - 8), Vector3(2 * extent + 16, rise + 6, 2 * extent + 16))
	mi.set_meta("no_ground", true)
	put(mi)
	_mat = m


func get_wander_reach() -> float:
	return wander + wobble + 0.1


func update(t: float) -> void:
	_driven = true
	if _mat:
		_mat.set_shader_parameter("now", t)


func _process(_delta: float) -> void:
	if not _driven and _mat:
		_mat.set_shader_parameter("now", Time.get_ticks_msec() / 1000.0)
