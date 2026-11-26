@tool
extends "res://venues/venue_part.gd"
## Fire pits (reusable): a barrel-sized concrete cylinder with a shadow-gap
## reveal near its top, burning. The flame is a teardrop rippled by rising
## noise, white-hot at the base to an orange tip (fire_flame.gdshader), with a
## bloom round it (fire_glow.gdshader) and a flickering light. Embers stream
## off it as little stroked shapes in the tip's orange, circle / square /
## triangle / squiggle, drifting up and un-drawing themselves to nothing
## (fire_embers.gdshader). Colours are the fire's own (`hot`, `mid`, `tip`),
## not the venue's roles: fire is fire.
##
## One pit at this node, or `count` of them in a ring of `ring` m (apothem
## direction as bleachers.gd's sections: the i-th out along
## Basis(UP, -TAU * i / count + phase) * -Z). All on the replay clock
## (update(t)), so scrubbing works. The venue's `wind` leans the flames and
## carries the embers. `cut` > 0 hides the pits outside that
## apothem on the camera's side, with the bowl's cutaway. `-- --fire=0` leaves
## them out.

const FlameShader = preload("res://venues/fire_flame.gdshader")
const GlowShader = preload("res://venues/fire_glow.gdshader")
const EmberShader = preload("res://venues/fire_embers.gdshader")

@export var count := 1:
	set(v):
		count = maxi(v, 1)
		changed()
@export var ring := 0.0:                    # m: the ring's radius (count > 1)
	set(v):
		ring = v
		changed()
@export var phase := 0.0:                   # degrees the ring is turned
	set(v):
		phase = v
		changed()
@export var cut := 0.0:
	set(v):
		cut = v
		changed()
@export_group("Pit")
@export var radius := 0.32:
	set(v):
		radius = v
		changed()
@export var height := 0.85:
	set(v):
		height = v
		changed()
@export var reveal_at := 0.1:               # m below the top
	set(v):
		reveal_at = v
		changed()
@export var reveal := Vector2(0.03, 0.025): # m: the gap's height, its depth
	set(v):
		reveal = v
		changed()
@export var concrete := "paper"
@export var gap_role := "deep"
@export_group("Flame")
@export var flame_height := 0.75:
	set(v):
		flame_height = v
		changed()
@export var flame_radius := 0.19:
	set(v):
		flame_radius = v
		changed()
@export var sink := 0.08:                   # m the flame's base sits under the rim
	set(v):
		sink = v
		changed()
@export var sway := 0.07
@export var lean := 0.6                     # m the tip leans downwind per m/s of the venue's wind
@export var gust := 0.0                     # how much the wind's push swings (0 steady)
@export var flicker := 0.12
@export var hot := Color("fff6e0")
@export var mid := Color("ffcf6e")
@export var tip := Color("feb95e")
@export var glow := 0.35
@export var light_energy := 0.35
@export var light_range := 2.0
@export_group("Embers")
@export var embers := 22:
	set(v):
		embers = v
		changed()
@export var ember_size := 0.135
@export var ember_life := 6.0
@export var rise_speed := 0.28
@export var undraw := 0.4
@export var ember_wind := 1.0               # share of the wind the embers take (1: blown like snow)
@export var ember_color := Color(0, 0, 0, 0)  # the embers' colour (alpha 0: the flame's `tip`); Prism Hall's are pink under a pale blue-to-pink flame
@export var glow_color := Color(0, 0, 0, 0)   # the bloom's and the light's colour (alpha 0: from `tip` / `mid`)

var _clock_mats: Array = []          # every material on the clock
var _wind := Vector2.ZERO     # the venue's, in this part's frame
var _fires: Array = []         # [Node3D, outward direction (flat), OmniLight3D, seed]


func _make(v: Node) -> void:
	_clock_mats.clear()
	_fires.clear()
	if not Engine.is_editor_hint() and "--fire=0" in OS.get_cmdline_user_args():
		return
	_wind = v.local_wind(self) if v and v.has_method("local_wind") else Vector2.ZERO
	var flame_m := _clocked(FlameShader)
	flame_m.set_shader_parameter("hot", hot)
	flame_m.set_shader_parameter("mid", mid)
	flame_m.set_shader_parameter("tip", tip)
	var glow_m := _clocked(GlowShader)
	glow_m.set_shader_parameter("color", tip if glow_color.a == 0.0 else glow_color)
	glow_m.set_shader_parameter("strength", glow)
	glow_m.render_priority = 2
	var ember_m := _clocked(EmberShader)
	ember_m.set_shader_parameter("count", embers)
	ember_m.set_shader_parameter("color", tip if ember_color.a == 0.0 else ember_color)
	ember_m.set_shader_parameter("size", ember_size)
	ember_m.set_shader_parameter("life", ember_life)
	ember_m.set_shader_parameter("rise_speed", rise_speed)
	ember_m.set_shader_parameter("undraw", undraw)
	ember_m.set_shader_parameter("wind_share", ember_wind)
	var flame_mesh := VenueMesh.lathe(teardrop(), 40)
	var quad := QuadMesh.new()
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.mesh = quad
	mm.instance_count = embers
	for i in embers:
		mm.set_instance_transform(i, Transform3D.IDENTITY)
	var n := count if count > 1 else 1
	for i in n:
		var b := Basis(Vector3.UP, -TAU * i / n + deg_to_rad(phase))
		var at := b * Vector3(0, 0, -ring) if n > 1 else Vector3.ZERO
		var fire := Node3D.new()
		fire.name = "Fire%d" % i
		put(fire, Transform3D(Basis.IDENTITY, at))     # (unturned: the wind is in the part's frame)
		var sd := float(i) * 7.31 + 1.7
		_pit(v, fire)
		var base := Vector3(0, height - sink, 0)
		var fl := MeshInstance3D.new()
		fl.mesh = flame_mesh
		fl.material_override = flame_m
		fl.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var fr := maxf(0.6, flame_height * 0.8)
		fl.custom_aabb = AABB(Vector3(-fr, -0.1, -fr), Vector3(fr * 2.0, flame_height * 1.6, fr * 2.0))
		fl.position = base
		fl.set_instance_shader_parameter("seed", sd)
		fire.add_child(fl)
		var gl := MeshInstance3D.new()
		gl.mesh = quad
		gl.material_override = glow_m
		gl.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		gl.custom_aabb = AABB(Vector3(-1.5, -1.0, -1.5), Vector3(3.0, 3.5, 3.0))
		gl.position = base
		gl.set_instance_shader_parameter("seed", sd)
		fire.add_child(gl)
		var em := MultiMeshInstance3D.new()
		em.multimesh = mm
		em.material_override = ember_m
		em.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		em.custom_aabb = AABB(Vector3(-2.0, -0.2, -2.0), Vector3(4.0, 5.0, 4.0))
		em.position = base
		em.set_instance_shader_parameter("seed", sd)
		fire.add_child(em)
		var lamp: OmniLight3D = null
		if light_energy > 0.0:
			lamp = OmniLight3D.new()
			lamp.light_color = tip.lerp(mid, 0.4) if glow_color.a == 0.0 else glow_color
			lamp.light_energy = light_energy
			lamp.omni_range = light_range
			lamp.shadow_enabled = false
			lamp.position = base + Vector3(0, flame_height * 0.5, 0)
			fire.add_child(lamp)
		_fires.append([fire, Vector3(at.x, 0, at.z).normalized() if n > 1 else Vector3.ZERO, lamp, sd])


func _clocked(sh: Shader) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = sh
	m.set_shader_parameter("flame_height", flame_height)
	m.set_shader_parameter("flame_radius", flame_radius)
	m.set_shader_parameter("sway", sway)
	m.set_shader_parameter("flicker", flicker)
	m.set_shader_parameter("wind", _wind)
	m.set_shader_parameter("lean", lean)
	m.set_shader_parameter("gust", gust)
	_clock_mats.append(m)
	return m


## Where fire `i`'s tip is at time t, off its base (m, x / z in this part's
## frame): fire.gdshaderinc flame_offset(1, t, seed), mirrored. Keep in step.
func tip_offset(t: float, i := 0) -> Vector2:
	var sd := float(i) * 7.31 + 1.7
	var ox := 0.6 * sin(t * 1.7 + sd) + 0.4 * sin(t * 2.9 + sd * 1.3 - 2.0)
	var oz := 0.6 * sin(t * 1.3 + sd * 2.7) + 0.4 * sin(t * 3.4 + sd * 0.7 - 2.0)
	var g := 1.0 + gust * (0.55 * sin(t * 1.9 + sd * 3.0 - 1.2) + 0.3 * sin(t * 4.7 + sd - 2.5) + 0.15 * sin(t * 11.3 + sd * 2.0))
	var side := Vector2(-_wind.y, _wind.x) * gust * 0.35 * sin(t * 3.1 + sd * 1.7 - 2.0)
	return Vector2(ox, oz) * sway + (_wind * maxf(g, 0.0) + side) * lean


## The unit teardrop (height 1, widest radius 1): a round bottom, a long taper.
static func teardrop() -> PackedVector2Array:
	var p := PackedVector2Array([Vector2(0, 0)])
	var neck := 0.3
	for k in range(1, 9):
		var a := PI / 2.0 * k / 8.0
		p.append(Vector2(sin(a), neck * (1.0 - cos(a))))
	for k in range(1, 25):
		var s := float(k) / 24.0
		p.append(Vector2(pow(1.0 - s, 1.25) * (1.0 - 0.15 * s), neck + (1.0 - neck) * s))
	return p


## The concrete pit: a block, the shadow gap (set in, dark), the cap above it,
## and the burnt bed on top.
func _pit(v: Node, fire: Node3D) -> void:
	var y0 := height - reveal_at - reveal.x * 0.5
	var y1 := height - reveal_at + reveal.x * 0.5
	var was := into
	into = fire
	put_lathe(v, VenueMesh.cylinder_profile(radius, 0.0, y0, 0.012), concrete, Transform3D.IDENTITY, 0.012, 32)
	put_lathe(v, VenueMesh.cylinder_profile(radius - reveal.y, y0 - 0.01, y1 + 0.01, 0.0, 1), gap_role, Transform3D.IDENTITY, 0.0, 32)
	put_lathe(v, VenueMesh.cylinder_profile(radius, y1, height, 0.012), concrete, Transform3D.IDENTITY, 0.012, 32)
	put_lathe(v, VenueMesh.cylinder_profile(radius - 0.05, height - 0.02, height + 0.004, 0.0, 1), gap_role, Transform3D.IDENTITY, 0.0, 32)
	into = was


func update(t: float) -> void:
	_driven = true
	for m in _clock_mats:
		m.set_shader_parameter("now", t)
	for f in _fires:
		var lamp: OmniLight3D = f[2]
		if lamp:
			var sd: float = f[3]
			var st := 0.5 * sin(t * 9.1 + sd * 2.0) + 0.3 * sin(t * 14.3 + sd * 5.1) + 0.2 * sin(t * 23.7 + sd)
			lamp.light_energy = light_energy * (1.0 + 0.25 * st)


var _driven := false


func _process(_delta: float) -> void:
	if not _driven and not _clock_mats.is_empty():
		update(Time.get_ticks_msec() / 1000.0)
		_driven = false
	if cut <= 0.0 or _fires.is_empty() or not cutaway():
		return
	var vp := get_viewport()
	var cam := vp.get_camera_3d() if vp else null
	if cam == null:
		return
	var c := to_local(cam.global_position)
	var flat := Vector3(c.x, 0, c.z)
	for f in _fires:
		(f[0] as Node3D).visible = flat.dot(f[1]) < cut
