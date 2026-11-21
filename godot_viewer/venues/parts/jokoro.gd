@tool
extends "res://venues/venue_part.gd"
## A jōkōro: a big incense cauldron standing on three legs on this node's
## origin (the floor), a rolled lip round a bed of sand, bundles of thick
## incense sticks poking out of it, each tip glowing and sending up a thin
## thread of smoke (incense_smoke.gdshader: strands that wave, split and
## rejoin, closed form in the replay clock, startled by hard thuds). The heavy
## smoke pouring over the lip and down onto the floor is a separate
## smoke_trails.gd node in source mode at the same spot.

const Incense = preload("res://venues/incense.gd")     # the threads (incense_smoke.gdshader), shared with the graves' cups

@export var size := 1.0:                    # scales the whole cauldron (1: 1.7 m across the lip, 1.06 m to it)
	set(v):
		size = v
		changed()
@export var body := "gold_deep":
	set(v):
		body = v
		changed()
@export var trim := "gold":
	set(v):
		trim = v
		changed()
@export var sand := "floor":
	set(v):
		sand = v
		changed()
@export var bundles := 6:                   # of incense sticks
	set(v):
		bundles = v
		changed()
@export var per_bundle := Vector2i(3, 6):
	set(v):
		per_bundle = v
		changed()
@export var stick_radius := 0.015:          # m (3 cm thick)
	set(v):
		stick_radius = v
		changed()
@export var stick_role := "wood":
	set(v):
		stick_role = v
		changed()
@export var ember := Color(1.0, 0.56, 0.42):
	set(v):
		ember = v
		changed()
@export var seed := 3:
	set(v):
		seed = v
		changed()
@export_group("Smoke")
@export var smoke_every := 3:               # every Nth stick smokes (1: all)
	set(v):
		smoke_every = v
		changed()
@export var smoke_scale := 1.6:             # the threads' size (every length below, and how fast they rise)
	set(v):
		smoke_scale = v
		changed()
@export var smoke_height := 1.5:            # m the threads rise before they're gone
	set(v):
		smoke_height = v
		changed()
@export var smoke_role := "paper":
	set(v):
		smoke_role = v
		changed()
@export var smoke_alpha := 0.6:
	set(v):
		smoke_alpha = v
		changed()
@export var rise := 0.22                    # m/s the shapes ride up
@export var laminar := 0.1                  # m of straight thread before it starts to wave
@export var wave := 0.05                    # m: how far it waves
@export var spread := 0.05                  # m the strands part
@export var thin := Vector2(0.0025, 0.016)  # m: half the thread's width at the tip .. at the top
@export var erode := 0.7                    # how much the top breaks up into holes and scraps
@export var lean := Vector2(0.06, 0.02)     # m/m² the plume leans downwind (world x, z)
@export var startle := 0.06                 # m a full thud whips the plume
@export var startle_min := 3000.0
@export var startle_full := 9000.0

var _mat: ShaderMaterial
var _thuds: Array = []
var _driven := false


## The bowl's outer radius at height y (unscaled, from the floor).
static func bowl_r(y: float) -> float:
	var s := clampf((y - 0.36) / 0.62, 0.0, 1.0)
	if s < 0.7:
		return 0.34 + 0.46 * sin(PI * 0.5 * s / 0.7)
	return 0.80 - 0.06 * pow((s - 0.7) / 0.3, 2.0)


func _make(v: Node) -> void:
	_mat = null
	var k := size
	var rng := RandomNumberGenerator.new()
	rng.seed = seed
	var S := Basis.from_scale(Vector3.ONE * k)
	# the bowl: up from its round bottom, over the rolled lip, down inside to the sand
	var prof := PackedVector2Array([Vector2(0, 0.36)])
	for i in 15:
		var y := lerpf(0.36, 0.98, i / 14.0)
		prof.append(Vector2(bowl_r(y), y))
	prof.append_array(PackedVector2Array([Vector2(0.84, 0.995), Vector2(0.87, 1.03), Vector2(0.84, 1.065),
		Vector2(0.76, 1.07), Vector2(0.70, 1.05), Vector2(0.69, 0.94), Vector2(0, 0.94)]))
	put_lathe(v, prof, body, Transform3D(S, Vector3.ZERO), 0.016, 48)
	# the lip and two bands in the trim
	put_lathe(v, _torus_profile(0.855, 1.03, 0.04), trim, Transform3D(S, Vector3.ZERO), 0.01, 48)
	for y in [0.62, 0.86]:
		put_lathe(v, VenueMesh.cylinder_profile(bowl_r(y) + 0.012, y - 0.022, y + 0.022, 0.015), trim,
			Transform3D(S, Vector3.ZERO), 0.01, 48)
	# lugs either side: a ring handle hanging off a block
	for sx in [1.0, -1.0]:
		var at := Vector3(sx * (bowl_r(0.8) + 0.03), 0.8, 0)
		put_box(v, Vector3(0.07, 0.14, 0.16), trim, Transform3D(S, at * k), 0.02, 0.01)
		put_lathe(v, _torus_profile(0.11, 0.0, 0.022), trim,
			Transform3D(S * Basis(Vector3.BACK, PI / 2.0), (at + Vector3(sx * 0.07, -0.1, 0)) * k), 0.008, 24)
	# three legs, splayed a little, on ball feet
	for i in 3:
		var a := TAU * i / 3.0 + PI / 6.0
		var dir := Vector3(cos(a), 0, sin(a))
		var foot := dir * 0.5
		var top := dir * 0.3 + Vector3(0, 0.5, 0)
		var up := (top - foot).normalized()
		var zz := (dir - up * dir.dot(up)).normalized()
		var b := Basis(up.cross(zz), up, zz)
		var leg := PackedVector2Array([Vector2(0, 0)])
		for j in 6:
			var s := j / 5.0
			leg.append(Vector2(lerpf(0.06, 0.09, s * s), s * (top - foot).length()))
		leg.append(Vector2(0, (top - foot).length()))
		put_lathe(v, leg, body, Transform3D(S * b, foot * k), 0.012, 16)
		put_lathe(v, _ball(0.085), body, Transform3D(S, (foot + Vector3(0, 0.07, 0)) * k), 0.012, 16)
	# the sand: a low dome inside the lip
	var dome := PackedVector2Array([Vector2(0, 0.93), Vector2(0.695, 0.93), Vector2(0.695, 0.955)])
	for i in 6:
		var s := (i + 1) / 6.0
		dome.append(Vector2(0.695 * (1.0 - s), 0.955 + 0.03 * sin(PI * 0.5 * s)))
	put_lathe(v, dome, sand, Transform3D(S, Vector3.ZERO), 0.0, 48)
	# the incense: bundles of thick sticks, each tip an ember
	var tips: Array = []
	var stick_mat := {}
	var glow := StandardMaterial3D.new()
	glow.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	glow.albedo_color = ember
	for bi in bundles:
		var ba := TAU * (bi + rng.randf_range(-0.25, 0.25)) / maxf(bundles, 1)
		var br := rng.randf_range(0.18, 0.42) if bundles > 1 else 0.0
		var centre := Vector2(cos(ba), sin(ba)) * br
		var role := stick_role
		for si in rng.randi_range(per_bundle.x, per_bundle.y):
			var off := Vector2(rng.randf_range(-1, 1), rng.randf_range(-1, 1)) * 0.035
			var base := Vector3(centre.x + off.x, 0.96, centre.y + off.y)
			var length := rng.randf_range(0.22, 0.42)
			var tilt := Basis(Vector3(rng.randf_range(-1, 1), 0, rng.randf_range(-1, 1)).normalized(), rng.randf_range(0.03, 0.16))
			var r := stick_radius / k
			put_lathe(v, VenueMesh.cylinder_profile(r, -0.05, length, r * 0.9, 2), role,
				Transform3D(S * tilt, base * k), 0.008, 10)
			var tip := base + tilt * Vector3(0, length, 0)
			var e := MeshInstance3D.new()
			e.mesh = VenueMesh.lathe(VenueMesh.cylinder_profile(r * 1.02, -0.012, 0.002, r * 0.9, 2), 10)
			e.material_override = glow
			e.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			put(e, Transform3D(S * tilt, tip * k))
			tips.append(tip * k)
	var cyl := CylinderShape3D.new()
	cyl.radius = 0.87 * k
	cyl.height = 1.07 * k
	collide([cyl], [Transform3D(Basis(), Vector3(0, 0.535 * k, 0))])
	_build_smoke(v, tips)


func _build_smoke(v: Node, tips: Array) -> void:
	if not Engine.is_editor_hint() and "--incense=0" in OS.get_cmdline_user_args():
		return
	var chosen: Array = []
	for i in tips.size():
		if i % maxi(smoke_every, 1) == 0:
			chosen.append(tips[i])
	var col: Color = v.tone(smoke_role) if v else Color(0.97, 0.95, 0.99)
	var opts := {"smoke_scale": smoke_scale, "thin": thin, "lean": lean}
	for key in ["smoke_height", "smoke_alpha", "rise", "laminar", "wave", "spread", "erode", "startle"]:
		opts[key] = get(key)
	var mi := Incense.threads(chosen, col, opts)
	put(mi)
	_mat = mi.material_override as ShaderMaterial


## A ring's cross-section, round at (r, y), `t` thick, for the lathe.
static func _torus_profile(r: float, y: float, t: float) -> PackedVector2Array:
	var p := PackedVector2Array()
	for i in 13:
		var a := -PI / 2.0 + PI * i / 12.0
		p.append(Vector2(r + t * cos(a), y + t * sin(a)))
	# (closed back round the inside)
	for i in 13:
		var a := PI / 2.0 + PI * i / 12.0
		p.append(Vector2(r + t * cos(a), y + t * sin(a)))
	return p


static func _ball(r: float) -> PackedVector2Array:
	var p := PackedVector2Array()
	for i in 9:
		var a := PI * i / 8.0
		p.append(Vector2(r * sin(a), -r * cos(a)))
	return p


func plan(_data: Dictionary, win: Dictionary, thuds: Array) -> void:
	_thuds = Incense.plan(thuds, win, startle_min, startle_full)


func update(t: float) -> void:
	_driven = true
	Incense.clock(_mat, t, _thuds)


func _process(_delta: float) -> void:
	if not _driven:
		update(Time.get_ticks_msec() / 1000.0)
		_driven = false
