@tool
extends "res://venues/venue_part.gd"
## A big 1970s studio broadcast camera on a heavy pedestal (reusable), up on
## its own platform among the stands, looking down this node's -Z (turn the
## node to the ring). The platform is a block `platform` (width, height,
## depth) standing on this node's origin, its top at `platform.y`, flush with
## a tier behind it; leave the seats clear there (bleachers.gd `keep_clear`).
##
## The camera: a boxy two-tone body (a band in `band_role` along its flank, the
## three round hatches of its pickup tubes behind), a long zoom lens with grip
## rings and a flared hood, the viewfinder on top with its hood toward the
## operator and a tally lamp, a pan / tilt head with two pan bars (zoom and
## focus grips on them), on a pedestal: a skirted base on three castors, a
## telescopic column, a steering ring; its cable runs down off the back and
## lies coiled on the platform. All toon-shaded from the palette; the tally
## lamp is unlit.
##
## It follows the bout: head, pan bars and camera pan together and the camera
## tilts on the head, aimed at the point between the wrestlers' pelvises
## (plan() / update(), eased by `follow_lag`, closed form in the replay clock);
## at rest it looks at the ring's centre.

@export var platform := Vector3(2.4, 2.25, 2.0):
	set(v):
		platform = v
		changed()
@export var platform_role := "paper"
@export var body_role := "light"
@export var band_role := "strong"
@export var lens_role := "deep"
@export var metal_role := "shade"
@export var tally := true                 # the tally lamp on air: pulsing gently from the muted rose up to red
@export var tally_saturate := 1.9         # how much more saturated the lamp gets at a pulse's height
@export var tally_bright := 1.08          # and how much brighter (never darker than at rest)
@export var tally_glow := 0.35            # its bloom at a pulse's height (0: none)
@export var tally_glow_size := 0.3        # m: the bloom's radius
@export var tally_period := 3.2           # s for one slow pulse
@export var lens_glass := Color8(196, 186, 200)   # the lens's front glass: a soft grey, about Prism Hall's clouds' shade (the palette's roles are all too light)
@export var follow_lag := 0.5             # s: how slowly it eases toward the wrestlers (0: stays at rest)

const ReplayGeoms = preload("res://replay_geoms.gd")
const GlowShader = preload("res://venues/spot_glow.gdshader")
const FOLLOW_H := 1.0 / 30.0   # s between the follow path's aims
const REST_Y := 1.4            # m: the rest aim's height over the floor at the ring's centre

var _pan: Node3D = null        # turns about Y at the head
var _tilt: Node3D = null       # turns about X at the body's centre
var _path := PackedVector2Array()   # (yaw, pitch) per FOLLOW_H
var _lamp_m: StandardMaterial3D = null
var _halo_m: StandardMaterial3D = null
var _halo: MeshInstance3D = null
var _glow_m: ShaderMaterial = null
var _rest_color := Color(0.9, 0.7, 0.75)   # the lamp between pulses: the muted rose of `band_role`
var _lit_color := Color(1.0, 0.5, 0.6)     # at a pulse's height: that rose, more saturated and brighter
var _driven := false


func _make(v: Node) -> void:
	var py := platform.y
	put_box(v, platform, platform_role, Transform3D(Basis(), Vector3(0, py * 0.5, 0)), 0.03, 0.012)
	put_box(v, Vector3(platform.x + 0.02, 0.12, platform.z + 0.02), band_role, Transform3D(Basis(), Vector3(0, py - 0.16, 0)), 0.01, 0.0)
	var o := Vector3(0, py, 0.15)       # the pedestal's foot
	var lz := Basis(Vector3.RIGHT, -PI * 0.5)   # a lathe's +Y turned to -Z (forward)
	# pedestal: castors, skirt, column, steering ring
	for k in 3:
		var a := TAU * k / 3.0 + PI / 6.0
		var at := o + Vector3(sin(a), 0, cos(a)) * 0.4
		put_box(v, Vector3(0.12, 0.1, 0.16), metal_role, Transform3D(Basis(Vector3.UP, a), at + Vector3(0, 0.12, 0)), 0.02, 0.008)
		put_lathe(v, VenueMesh.cylinder_profile(0.06, -0.03, 0.03, 0.015, 2), lens_role,
			Transform3D(Basis(Vector3.UP, a) * Basis(Vector3.BACK, PI * 0.5), at + Vector3(0, 0.06, 0)), 0.006, 12)
	put_lathe(v, PackedVector2Array([Vector2(0, 0.16), Vector2(0.5, 0.16), Vector2(0.52, 0.18), Vector2(0.52, 0.27),
		Vector2(0.42, 0.33), Vector2(0.2, 0.36), Vector2(0, 0.36)]), metal_role, Transform3D(Basis(), o), 0.012, 8)
	put_lathe(v, VenueMesh.cylinder_profile(0.15, 0.34, 0.95, 0.02), body_role, Transform3D(Basis(), o), 0.01, 16)
	put_lathe(v, VenueMesh.cylinder_profile(0.11, 0.9, 1.3, 0.015), metal_role, Transform3D(Basis(), o), 0.01, 16)
	var ring := SurfaceTool.new()
	ring.begin(Mesh.PRIMITIVE_TRIANGLES)
	var rr := 0.44
	var ry := 0.98
	for k in 24:
		var a0 := TAU * k / 24.0
		var a1 := TAU * (k + 1) / 24.0
		VenueMesh.tube_into(ring, o + Vector3(sin(a0) * rr, ry, cos(a0) * rr), o + Vector3(sin(a1) * rr, ry, cos(a1) * rr), 0.025, 6)
	for k in 3:
		var a := TAU * k / 3.0
		VenueMesh.tube_into(ring, o + Vector3(sin(a) * 0.15, ry, cos(a) * 0.15), o + Vector3(sin(a) * rr, ry, cos(a) * rr), 0.018, 6)
	put_mesh(ring.commit(), _toon(v, metal_role, 0.0), Transform3D.IDENTITY, 0.008, v)
	# the pan / tilt head: from here on everything pans with _pan
	var hy := o.y + 1.3
	_pan = Node3D.new()
	_pan.name = "Pan"
	put(_pan, Transform3D(Basis(), Vector3(o.x, hy, o.z)))
	into = _pan
	put_box(v, Vector3(0.34, 0.12, 0.34), metal_role, Transform3D(Basis(), Vector3(0, 0.06, 0)), 0.02, 0.01)
	for sx in [-1.0, 1.0]:
		put_box(v, Vector3(0.04, 0.2, 0.3), metal_role, Transform3D(Basis(), Vector3(sx * 0.25, 0.2, 0)), 0.01, 0.008)
	# pan bars back and down from the head, grips on their ends
	for sx in [-1.0, 1.0]:
		var a := Vector3(sx * 0.25, 0.25, 0.1)
		var b := a + Vector3(sx * 0.12, -0.38, 0.7)
		var st := SurfaceTool.new()
		st.begin(Mesh.PRIMITIVE_TRIANGLES)
		VenueMesh.tube_into(st, a, b, 0.022, 8)
		put_mesh(st.commit(), _toon(v, metal_role, 0.0), Transform3D.IDENTITY, 0.008, v)
		var gd := (b - a).normalized()
		var gx := gd.cross(Vector3.UP).normalized()
		var gb := Basis(gx, gd, gx.cross(gd))
		put_lathe(v, VenueMesh.cylinder_profile(0.034, 0.0, 0.16, 0.01, 1), lens_role, Transform3D(gb, b - gd * 0.16), 0.008, 12)
		if sx > 0.0:      # the zoom demand
			put_lathe(v, VenueMesh.cylinder_profile(0.05, 0.0, 0.07, 0.01, 1), metal_role, Transform3D(Basis(Vector3.BACK, PI * 0.5), b - gd * 0.06 + Vector3(0.04, 0, 0)), 0.006, 12)
		else:             # the focus crank
			put_lathe(v, VenueMesh.cylinder_profile(0.07, 0.0, 0.03, 0.01, 1), metal_role, Transform3D(Basis(Vector3.BACK, -PI * 0.5), b - gd * 0.06 + Vector3(-0.04, 0, 0)), 0.006, 12)
	# the camera tilts with _tilt, about the body's centre
	_tilt = Node3D.new()
	_tilt.name = "Tilt"
	_tilt.position = Vector3(0, 0.42, 0.02)
	_pan.add_child(_tilt)
	into = _tilt
	put_box(v, Vector3(0.46, 0.5, 0.86), body_role, Transform3D.IDENTITY, 0.06, 0.014)
	put_box(v, Vector3(0.475, 0.09, 0.7), band_role, Transform3D(Basis(), Vector3(0, -0.06, 0.02)), 0.02, 0.0)
	for k in 3:                         # the pickup tubes' hatches
		put_lathe(v, VenueMesh.cylinder_profile(0.045, 0.0, 0.02, 0.008, 1), metal_role,
			Transform3D(Basis(Vector3.BACK, -PI * 0.5), Vector3(0.235, 0.12, 0.2 - k * 0.12)), 0.006, 12)
	# the zoom lens, its grip rings and hood
	var lf := Transform3D(lz, Vector3(0, 0.02, -0.43))
	put_lathe(v, PackedVector2Array([Vector2(0, 0), Vector2(0.15, 0.0), Vector2(0.15, 0.06), Vector2(0.125, 0.08),
		Vector2(0.125, 0.5), Vector2(0.15, 0.52), Vector2(0.2, 0.68), Vector2(0.2, 0.7), Vector2(0.17, 0.7), Vector2(0.17, 0.69), Vector2(0, 0.69)]), lens_role, lf, 0.012, 24)
	for at in [0.18, 0.34]:
		put_lathe(v, VenueMesh.cylinder_profile(0.138, at, at + 0.07, 0.01, 1), metal_role, lf, 0.006, 24)
	# the front glass, set just inside the hood's lip
	var gl := MeshInstance3D.new()
	gl.mesh = VenueMesh.lathe(VenueMesh.cylinder_profile(0.168, 0.655, 0.693, 0.004, 1), 24)
	gl.material_override = Style.toon(lens_glass, 0.0)
	put(gl, lf)
	# the viewfinder on top, hooded toward the operator, and the tally lamp
	put_box(v, Vector3(0.34, 0.26, 0.4), metal_role, Transform3D(Basis(), Vector3(0, 0.38, -0.12)), 0.04, 0.012)
	put_box(v, Vector3(0.3, 0.22, 0.2), metal_role, Transform3D(Basis(), Vector3(0, 0.38, 0.17)), 0.03, 0.01)
	_lamp_m = null
	_halo_m = null
	if tally:
		# lit: unshaded red, and a crisp see-through shell round it that swells and fades with the pulse
		_lamp_m = StandardMaterial3D.new()
		_lamp_m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		_rest_color = v.tone(band_role)
		_lit_color = Color.from_hsv(_rest_color.h, minf(_rest_color.s * tally_saturate, 1.0), minf(_rest_color.v * tally_bright, 1.0))
		_lamp_m.albedo_color = _rest_color
		put_mesh(Style.rounded_box(Vector3(0.05, 0.035, 0.03), 0.015), _lamp_m, Transform3D(Basis(), Vector3(0, 0.53, -0.3)))
		_halo_m = StandardMaterial3D.new()
		_halo_m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		_halo_m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		_halo_m.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
		_halo_m.albedo_color = Color(_lit_color, 0.0)
		var hs := SphereMesh.new()
		hs.radius = 0.12
		hs.height = 0.18
		_halo = put_mesh(hs, _halo_m, Transform3D(Basis(), Vector3(0, 0.53, -0.3)))
		_halo.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		if tally_glow > 0.0:
			# a subtle bloom (light_truss.gd's spot_glow.gdshader: a camera-facing quad, eased to nothing at its edge)
			var gq := MeshInstance3D.new()
			gq.mesh = QuadMesh.new()
			_glow_m = ShaderMaterial.new()
			_glow_m.shader = GlowShader
			_glow_m.set_shader_parameter("color", _lit_color)
			_glow_m.set_shader_parameter("strength", 0.0)
			_glow_m.set_shader_parameter("size", tally_glow_size)
			_glow_m.set_shader_parameter("facing", Vector2(180.0, 179.0))     # (from every side)
			_glow_m.set_shader_parameter("near_fade", Vector2(0.3, 1.2))
			gq.material_override = _glow_m
			gq.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			gq.extra_cull_margin = tally_glow_size * 2.0
			put(gq, Transform3D(Basis(), Vector3(0, 0.53, -0.3)))
	else:
		put_mesh(Style.rounded_box(Vector3(0.05, 0.035, 0.03), 0.015), _toon(v, band_role, 0.0), Transform3D(Basis(), Vector3(0, 0.53, -0.3)))
	# the cable's tail off the back of the body
	var tail := SurfaceTool.new()
	tail.begin(Mesh.PRIMITIVE_TRIANGLES)
	VenueMesh.tube_into(tail, Vector3(0, -0.1, 0.43), Vector3(0, -0.36, 0.5), 0.02, 6)
	put_mesh(tail.commit(), _toon(v, lens_role, 0.0), Transform3D.IDENTITY, 0.006, v)
	into = null
	# the cable on: from under the head down to the platform, a loose coil there
	var cab := SurfaceTool.new()
	cab.begin(Mesh.PRIMITIVE_TRIANGLES)
	var c0 := Vector3(o.x, hy + 0.06, o.z + 0.4)
	var pts := [c0, Vector3(o.x + 0.1, py + 0.6, o.z + 0.65), Vector3(o.x + 0.25, py + 0.04, o.z + 0.75)]
	for k in pts.size() - 1:
		VenueMesh.tube_into(cab, pts[k], pts[k + 1], 0.02, 6)
	var cc := Vector3(o.x + 0.55, py + 0.04, o.z + 0.6)
	for k in 30:
		var a0 := TAU * k / 15.0
		var a1 := TAU * (k + 1) / 15.0
		var r0 := 0.26 + 0.03 * k / 15.0
		var r1 := 0.26 + 0.03 * (k + 1) / 15.0
		VenueMesh.tube_into(cab, cc + Vector3(cos(a0) * r0, 0.02 * k / 15.0, sin(a0) * r0), cc + Vector3(cos(a1) * r1, 0.02 * (k + 1) / 15.0, sin(a1) * r1), 0.02, 6)
	put_mesh(cab.commit(), _toon(v, lens_role, 0.0), Transform3D.IDENTITY, 0.006, v)
	var shape := BoxShape3D.new()
	shape.size = Vector3(platform.x, py + 2.0, platform.z)
	collide([shape], [Transform3D(Basis(), Vector3(0, (py + 2.0) * 0.5, 0))])
	_path = PackedVector2Array()
	_aim(_rest())


# ------------------------------------------------------------------ following

## The aim at rest: the ring's centre, REST_Y over the floor (this node's
## origin is on the floor).
func _rest() -> Vector2:
	if not is_inside_tree():
		return Vector2(0.0, deg_to_rad(-6.0))
	var c := global_transform.affine_inverse() * Vector3(0, global_position.y + REST_Y, 0)
	return _aim_at(c)


## (yaw, pitch) that point the lens (-Z) from the tilt pivot at `p` (this node's frame).
func _aim_at(p: Vector3) -> Vector2:
	if _pan == null or _tilt == null:
		return Vector2.ZERO
	var d := p - (_pan.position + _tilt.position)
	return Vector2(atan2(-d.x, -d.z), atan2(d.y, Vector2(d.x, d.z).length()))


func _aim(a: Vector2) -> void:
	if _pan == null or _tilt == null:
		return
	_pan.transform.basis = Basis(Vector3.UP, a.x)
	_tilt.transform.basis = Basis(Vector3.RIGHT, a.y)


## The aim over the replay: the midpoint of the two wrestlers' pelvises, eased
## by `follow_lag`; a path of aims at FOLLOW_H steps that update() reads, so
## scrubbing and slowmo just work.
func plan(data: Dictionary, _win: Dictionary, _thuds: Array) -> void:
	_path = PackedVector2Array()
	_aim(_rest())
	var frames: Array = data.get("frames", [])
	var dt := float(data.get("dt", 0.02))
	var ws := ReplayGeoms.wrestlers(data)
	if frames.is_empty() or ws.size() < 2 or follow_lag <= 0.0 or _pan == null:
		return
	var inv := global_transform.affine_inverse()
	var n := int(ceil((frames.size() - 1) * dt / FOLLOW_H)) + 1
	_path.resize(n)
	var k := 1.0 - exp(-FOLLOW_H / follow_lag)
	var a := Vector2.ZERO
	for i in n:
		var fa := ReplayGeoms.frame_at(frames, dt, i * FOLLOW_H)
		var w := float(fa[2])
		var mid := Vector3.ZERO
		for wi in 2:
			var pa: Array = frames[fa[0]]["p"][ws[wi]["pelvis"]]
			var pb: Array = frames[fa[1]]["p"][ws[wi]["pelvis"]]
			mid += Vector3(lerpf(pa[0], pb[0], w), lerpf(pa[1], pb[1], w), lerpf(pa[2], pb[2], w)) * 0.5
		var want := _aim_at(inv * mid)
		if i == 0:
			a = want
		else:
			a.x += wrapf(want.x - a.x, -PI, PI) * k
			a.y += (want.y - a.y) * k
		_path[i] = a
	_aim(_path[0])


## The tally lamp's slow, gentle pulse (closed form in the replay clock).
func _pulse(t: float) -> void:
	if _lamp_m == null:
		return
	var k := 0.5 - 0.5 * cos(TAU * t / maxf(tally_period, 0.1))     # 0..1
	# from the muted rose up to a brighter, more saturated red, never darker than the rose
	_lamp_m.albedo_color = _rest_color.lerp(_lit_color, k)
	_halo_m.albedo_color = Color(_lit_color, 0.25 * k)
	_halo.scale = Vector3.ONE * (0.85 + 0.3 * k)
	if _glow_m:
		_glow_m.set_shader_parameter("strength", tally_glow * (0.35 + 0.65 * k))


func _process(_delta: float) -> void:
	if not _driven:
		_pulse(Time.get_ticks_msec() / 1000.0)


func update(t: float) -> void:
	_driven = true
	_pulse(t)
	if _path.is_empty():
		return
	var f := clampf(t / FOLLOW_H, 0.0, float(_path.size() - 1))
	var i0 := int(floor(f))
	var a0 := _path[i0]
	var a1 := _path[mini(i0 + 1, _path.size() - 1)]
	var w := f - i0
	_aim(Vector2(a0.x + wrapf(a1.x - a0.x, -PI, PI) * w, lerpf(a0.y, a1.y, w)))
