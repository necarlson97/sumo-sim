@tool
extends "res://venues/venue_part.gd"
## Lamp moths: `per_light` little cream spheres flitting round each of `lights`
## (points in this node's frame; empty: one light at its origin), each leaving
## a dotted trail of rounded dashes. Reusable: drop one in a venue and list the
## lamps it has.
##
## A moth's path is a closed-form function of the replay clock (see
## lamp_moths.gdshader): an orbit whose speed wanders (hesitating, sometimes
## turning back), a breathing radius, a tilting, bobbing plane, a dart in at
## the light now and then, a little flutter; kept off the wall behind the light
## ("behind": away from this node's origin, so put the node in the room's
## middle). Hard thuds startle them outward. Nothing is simulated: the trail
## is the path at earlier times, the CPU sets `now` once a frame, so scrubbing
## and slowmo just work. `-- --moths=0` leaves every venue's out.

const MothShader = preload("res://venues/lamp_moths.gdshader")
const MAX_LIGHTS := 16          # keep in step with the shader
const MAX_THUDS := 8
const FOOT_SHARE := 0.35        # of a foot's thud that counts

@export var lights := PackedVector3Array():
	set(v):
		lights = v
		changed()
@export var per_light := 3:
	set(v):
		per_light = v
		changed()
@export var radius := 0.65:                  # m: the orbit's mean radius
	set(v):
		radius = v
		changed()
@export var height := 0.15:                 # m they bob up and down
	set(v):
		height = v
		changed()
@export var speed := 0.3:                   # m/s round the light, on average
	set(v):
		speed = v
		changed()
@export var squash := 0.7:                  # the orbit's depth toward / away from the room, against its width
	set(v):
		squash = v
		changed()
@export var back := 0.25:                   # m behind the light they don't go past (< 0: no limit)
	set(v):
		back = v
		changed()
@export var dart_every := 7.0:              # s between darts at the light, about
	set(v):
		dart_every = v
		changed()
@export var flutter := 0.006:                # m
	set(v):
		flutter = v
		changed()
@export var size := 0.04:                   # m: the sphere's diameter
	set(v):
		size = v
		changed()
@export var trail_width := 0.02:            # m
	set(v):
		trail_width = v
		changed()
@export var dashes := 14:                   # in a trail
	set(v):
		dashes = v
		changed()
@export var dash_every := 0.12:             # s of flight per dash and gap
	set(v):
		dash_every = v
		changed()
@export var dash_duty := 0.5:               # of that the dash takes
	set(v):
		dash_duty = v
		changed()
@export var dash_round := 0.5:              # corner radius, a share of half the width (1: round ends)
	set(v):
		dash_round = v
		changed()
@export var tail_share := 0.4:              # of the trail that thins away
	set(v):
		tail_share = v
		changed()
@export var min_px := 1.5:                  # never thinner than this on screen
	set(v):
		min_px = v
		changed()
@export var color := Color(0.98, 0.94, 0.82):
	set(v):
		color = v
		changed()
@export var trail_alpha := 0.75:
	set(v):
		trail_alpha = v
		changed()
@export var seed := 0:
	set(v):
		seed = v
		changed()
@export var startle := 0.25                # m a full-strength thud throws them out
@export var startle_spin := 2.0            # rad it spins them on
@export var startle_time := 1.2            # s they settle over
@export var startle_min := 3000.0           # N: the smacking force that starts to startle them
@export var startle_full := 9000.0          # ... and fully

var _mat: ShaderMaterial
var _thuds: Array = []      # [t, strength], by t
var _driven := false        # update() is feeding the replay clock


func _make(v: Node) -> void:
	_mat = null
	if not Engine.is_editor_hint() and "--moths=0" in OS.get_cmdline_user_args():
		return
	var pts := lights if not lights.is_empty() else PackedVector3Array([Vector3.ZERO])
	var n := mini(pts.size(), MAX_LIGHTS)
	var m := ShaderMaterial.new()
	m.shader = MothShader
	var arr: Array = []
	for i in MAX_LIGHTS:
		var p: Vector3 = pts[i] if i < n else Vector3.ZERO
		arr.append(Vector4(p.x, p.y, p.z, 0.0))
	m.set_shader_parameter("lights", arr)
	m.set_shader_parameter("light_n", n)
	for k in ["per_light", "radius", "height", "speed", "squash", "back", "dart_every", "flutter", "size",
			"trail_width", "dashes", "dash_every", "dash_duty", "dash_round", "tail_share", "min_px",
			"trail_alpha", "startle", "startle_spin", "startle_time"]:
		m.set_shader_parameter(k, get(k))
	m.set_shader_parameter("seed", float(seed) * 13.7)
	m.set_shader_parameter("color", color)
	m.set_shader_parameter("trail_color", color)
	var shade := color.darkened(0.12)
	if v:
		shade = shade.lerp(v.tone("shade"), 0.3)
	m.set_shader_parameter("shade", shade)
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.mesh = QuadMesh.new()
	mm.instance_count = n * per_light * (dashes + 1)
	for i in mm.instance_count:
		mm.set_instance_transform(i, Transform3D.IDENTITY)
	var mmi := MultiMeshInstance3D.new()
	mmi.name = "Moths"
	mmi.multimesh = mm
	mmi.material_override = m
	mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var reach := radius * 1.6 + startle + height + 0.5
	var lo := pts[0]
	var hi := pts[0]
	for i in n:
		lo = lo.min(pts[i])
		hi = hi.max(pts[i])
	mmi.custom_aabb = AABB(lo - Vector3.ONE * reach, hi - lo + Vector3.ONE * 2.0 * reach)
	put(mmi)
	_mat = m


func plan(_data: Dictionary, win: Dictionary, thuds: Array) -> void:
	_thuds.clear()
	for th in thuds:
		var smack := float(th["smack"]) * (FOOT_SHARE if str(th.get("part", "")).begins_with("foot") else 1.0)
		var s := clampf((smack - startle_min) / maxf(startle_full - startle_min, 1.0), 0.0, 1.0)
		if s > 0.0:
			_thuds.append([float(th["t"]), s])
	if not win.is_empty():
		_thuds.append([float(win["t"]), 1.0])
	_thuds.sort_custom(func(a, b): return a[0] < b[0])


func update(t: float) -> void:
	_driven = true
	if _mat == null:
		return
	_mat.set_shader_parameter("now", t)
	# the latest thuds still settling (the trail looks back dashes * dash_every)
	var keep := startle_time * 5.0 + dashes * dash_every
	var list: Array = []
	for th in _thuds:
		if th[0] > t:
			break
		if t - th[0] < keep:
			list.append(Vector4(th[0], th[1], 0.0, 0.0))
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
