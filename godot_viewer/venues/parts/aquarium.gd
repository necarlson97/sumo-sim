@tool
extends "res://venues/venue_part.gd"
## An aquarium filling one section of a ring of stands (reusable with
## bleachers.gd's sections: `side` of `sides`, sector 0 facing north, -Z,
## counting clockwise from above; leave the section out of the stands with
## bleachers.gd `skip_sides`). This node is the floor's middle.
##
## A concrete plinth and side piers, a glass front (the section's inner face,
## `inner` m out) and coping, water to `water_top` in one flat see-through
## tint (no refraction, no caustics), a sand bed, clusters of faceted crystals,
## two streams of bubbles and a school of angular fish: diamond bodies, flat
## tail fins. The fish and bubbles are closed form in the replay clock: each
## fish swims its own slow Lissajous loop round the tank, nose along its path,
## tail beating; bubbles rise and wobble, every one a pure function of t.

const Kit = preload("res://venues/prism_kit.gd")
const BedShader = preload("res://venues/pebble_bed.gdshader")
const School = preload("res://venues/fish_school.gd")
const BubbleShader = preload("res://venues/bubble.gdshader")
const UnderShader = preload("res://venues/underwater.gdshader")
const BUBBLES := 4       # per stream, in the air at once (the rate: BUBBLES / the rise's time)
const BED_Y := 0.2       # m: the bed's mean top over the plinth
const BED_WAVE := 0.045  # m: how far it rises and falls

@export var side := 0:
	set(v):
		side = v
		changed()
@export var sides := 8:
	set(v):
		sides = maxi(v, 3)
		changed()
@export var inner := 7.0:                 # m: the glass front's apothem
	set(v):
		inner = v
		changed()
@export var outer := 14.2:                # m: the back (the stands' concourse face)
	set(v):
		outer = v
		changed()
@export var height := 4.05:               # m: the coping's top
	set(v):
		height = v
		changed()
@export var plinth := 0.55:
	set(v):
		plinth = v
		changed()
@export var water_top := 3.55:
	set(v):
		water_top = v
		changed()
@export var fish := 7:
	set(v):
		fish = v
		changed()
@export var seed := 3:
	set(v):
		seed = v
		changed()
@export var concrete := "paper"
@export var frame_role := "light"
@export var water_role := "water"
@export var water_alpha := 0.34
@export var sand_role := "tint"
@export var crystal_roles := PackedStringArray(["base", "light", "tint", "strong"])
@export var fish_roles := PackedStringArray(["strong", "deep", "base", "strong", "gold"])   # (no white: that is the school's)
@export var fish_outline := Color(1, 1, 1)   # every fish's outline, bigger and small
@export var bubble_alpha := 0.12          # the bubbles' tint opacity inside their white rim
@export var under_lens := true           # inside the tank the camera sees through Tide Hall's underwater lens
@export var under_visibility := 9.0      # m: the tank water's 1/e distance
@export var school := 200:                # small fish schooling as boids (fish_school.gd; 0: none)
	set(v):
		school = v
		changed()
@export var school_size := 0.22           # m nose to tail
@export var fish_scale := 2.0             # the bigger fish's size against their first 0.32..0.6 m
@export var school_tint := 0.14           # how far the near-white school leans to the stable's hue (`strong`)
@export var swim_speed := 0.07            # rad/s, about: a loop's pace

var _fish: Array = []      # [Node3D, tail Node3D, params Vector4 x 3 (rates, phases, ...)]
var _bubbles: Array = []   # [MeshInstance3D, source (section frame), seed]
var _sec := Basis()
var _driven := false
var _under: MeshInstance3D = null      # the underwater lens (shown with the camera inside the tank)
var _under_m: ShaderMaterial = null
var _planes: Array = []
var _planes_dirty := true
var _floor_mi: MeshInstance3D = null     # the floor round the dohyo, and its opaque twin for the lens (below)
var _floor_solid: ShaderMaterial = null
var _floor_fading: ShaderMaterial = null
var _pillars: Array = []   # crystal clusters: [Vector3(x, top, z), radius] (the tank's frame)
var _school: RefCounted = null
var _school_mm: MultiMesh = null
var _school_dir := PackedVector3Array()


func _t() -> float:
	return tan(PI / sides)


func _trap(s0: float, s1: float, inset := 0.0) -> PackedVector2Array:
	var t := _t()
	return PackedVector2Array([Vector2(-(s0 * t - inset), -s0), Vector2(s0 * t - inset, -s0),
		Vector2(s1 * t - inset, -s1), Vector2(-(s1 * t - inset), -s1)])


func _make(v: Node) -> void:
	_fish.clear()
	_bubbles.clear()
	_sec = Basis(Vector3.UP, -TAU * side / sides)
	var root := Node3D.new()
	root.name = "Tank"
	put(root, Transform3D(_sec, Vector3.ZERO))
	var was := into
	into = root
	var t := _t()
	var pier := 0.3
	# plinth and sand
	put_mesh(VenueMesh.extrude(_trap(inner, outer), 0.0, plinth), _toon(v, concrete, 0.0), Transform3D.IDENTITY, 0.012, v)
	put_mesh(VenueMesh.extrude(_trap(inner + 0.05, outer - 0.05, pier), plinth, plinth + BED_Y - BED_WAVE - 0.02), _toon(v, sand_role, 0.0))
	_bed(v, inner + 0.05, outer - 0.05, pier)
	# side piers at the corners, the coping round the top, mullions on the front
	for sx in [-1.0, 1.0]:
		var poly := PackedVector2Array([Vector2(sx * inner * t, -inner), Vector2(sx * (inner * t - pier), -inner),
			Vector2(sx * (outer * t - pier), -outer), Vector2(sx * outer * t, -outer)])
		put_mesh(VenueMesh.extrude(poly, 0.0, height), _toon(v, concrete, 0.0), Transform3D.IDENTITY, 0.014, v)
	var front := 2.0 * inner * t
	put_box(v, Vector3(front + 0.1, 0.22, 0.4), frame_role, Transform3D(Basis(), Vector3(0, height - 0.085, -inner - 0.12)), 0.03, 0.012)     # (its top 2.5 cm over the piers: no z-fighting)
	var mullions := maxi(int(front / 2.2), 1)
	for k in range(1, mullions):
		var x := -front * 0.5 + front * k / mullions
		put_box(v, Vector3(0.1, height - plinth, 0.12), frame_role, Transform3D(Basis(), Vector3(x, plinth + (height - plinth) * 0.5, -inner - 0.02)), 0.02, 0.01)
	# the glass front, a pane per bay (a faint tint and the reflected glare, glare_glass.gdshader:
	# its bars hung up over the ring, the bright side of the room), and the water behind it
	var gl := Kit.panes_begin()
	var hx := front * 0.5 - pier
	for k in mullions:
		var x0 := -hx + 2.0 * hx * k / mullions
		var x1 := -hx + 2.0 * hx * (k + 1) / mullions
		Kit.pane_into(gl, [Vector3(x0, plinth, -inner + 0.02), Vector3(x1, plinth, -inner + 0.02),
			Vector3(x1, height - 0.22, -inner + 0.02), Vector3(x0, height - 0.22, -inner + 0.02)], Vector3(0, 0, 1))
	var glare_src := global_basis * Vector3(0, 0.55, 1)
	var gm := put_mesh(gl.commit(), Kit.glare_mat(v.tone("haze"), 0.1, glare_src, Color(1, 1, 1).lerp(v.tone("paper"), 0.3) * Color(1, 1, 1, 0.32), 1))
	gm.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var wm := Kit.glass_mat(v.tone(water_role), water_alpha)
	wm.cull_mode = BaseMaterial3D.CULL_BACK
	var wmi := put_mesh(VenueMesh.extrude(_trap(inner + 0.03, outer - 0.03, pier), plinth, water_top), wm)
	wmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	# the camera inside the tank sees it through Tide Hall's underwater lens
	# (underwater.gdshader: barrel, depth fog in the water's colours, grade, vignette),
	# the fog only along a ray's stretch inside the tank's walls and surface
	_under = null
	if under_lens:
		var w: Color = v.tone(water_role)
		var hh := w.ok_hsl_h
		var ss := w.ok_hsl_s
		var ll := w.ok_hsl_l
		var um := ShaderMaterial.new()
		um.shader = UnderShader
		um.render_priority = 120
		um.set_shader_parameter("water_up", Color.from_ok_hsl(hh, ss, minf(ll + 0.14, 0.95)))
		um.set_shader_parameter("water_down", Color.from_ok_hsl(hh, minf(ss * 1.15, 1.0), maxf(ll - 0.2, 0.1)))
		um.set_shader_parameter("tint", Color(1, 1, 1).lerp(w, 0.35))
		um.set_shader_parameter("vignette_color", Color.from_ok_hsl(hh, ss, maxf(ll - 0.35, 0.08)))
		um.set_shader_parameter("visibility", under_visibility)
		um.set_shader_parameter("fog_max", 0.8)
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
		_under_m = um
		_planes_dirty = true
	# a crisp line where the water meets the glass, a shade of the water
	put_box(v, Vector3(2.0 * hx, 0.035, 0.02), water_role, Transform3D(Basis(), Vector3(0, water_top - 0.0175, -inner + 0.01)), 0.005, 0.0)
	var rng := RandomNumberGenerator.new()
	rng.seed = seed * 7919 + 11
	# crystals in clusters on the sand
	var floor_y := plinth + 0.22
	_pillars.clear()
	for c in 7:
		var cs := lerpf(inner + 1.2, outer - 0.8, rng.randf())
		var cu := rng.randf_range(-0.75, 0.75) * (cs * t - pier - 0.5)
		var role: String = crystal_roles[c % crystal_roles.size()]
		var tallest := 0.0
		for k in rng.randi_range(2, 4):
			var hgt := rng.randf_range(0.5, 1.5) * (0.6 if cs < inner + 2.5 else 1.0)
			tallest = maxf(tallest, hgt)
			var lean := Basis(Vector3(rng.randf_range(-1, 1), 0, rng.randf_range(-1, 1)).normalized(), rng.randf_range(0.05, 0.4))
			var mi := MeshInstance3D.new()
			mi.mesh = Kit.solid("crystal", hgt, 0.05)
			mi.material_override = _toon(v, role, 0.0)
			mi.add_child(VenueMesh.hull_outline(mi.mesh, v.ink(), 0.01))
			var bx := cu + rng.randf_range(-0.3, 0.3)
			var bz := -cs + rng.randf_range(-0.3, 0.3)
			var base := Vector3(bx, bed_y(bx, bz) - 0.06, bz)
			put(mi, Transform3D(lean * Basis(Vector3.UP, rng.randf() * TAU), base + lean * Vector3(0, hgt * 0.5, 0)))
		_pillars.append([Vector3(cu, bed_y(cu, -cs) + tallest, -cs), 0.85])
	# fish
	for i in fish:
		var role: String = fish_roles[i % fish_roles.size()]
		var size := rng.randf_range(0.32, 0.6) * fish_scale
		var body := Node3D.new()
		put(body)
		var mi := MeshInstance3D.new()
		mi.mesh = _fish_body(size)
		mi.material_override = _toon(v, role, 0.0)
		mi.add_child(VenueMesh.hull_outline(mi.mesh, fish_outline, 0.008))
		body.add_child(mi)
		var tail := Node3D.new()
		tail.position = Vector3(0, 0, size * 0.38)
		body.add_child(tail)
		var tm := MeshInstance3D.new()
		tm.mesh = _fish_tail(size)
		tm.material_override = _toon(v, role, 0.0)
		tm.add_child(VenueMesh.hull_outline(tm.mesh, fish_outline, 0.008))
		tail.add_child(tm)
		var rates := Vector3(rng.randf_range(0.7, 1.3), rng.randf_range(0.9, 1.8), rng.randf_range(0.8, 2.2)) * swim_speed
		if rng.randf() < 0.5:
			rates.x = -rates.x
		var phases := Vector3(rng.randf() * TAU, rng.randf() * TAU, rng.randf() * TAU)
		_fish.append([body, tail, rates, phases, rng.randf_range(4.0, 7.0)])
	# the school (boids), one MultiMesh
	_school = null
	_school_mm = null
	if school > 0 and not Engine.is_editor_hint():
		_school = School.new()
		_school.count = school
		_school.seed = seed * 7 + 1
		_school.walls = _wall_push
		_school.movers = _movers
		_school.pillars = _pillars
		_school.spawn = [Vector3(0, plinth + 1.2, -(inner + 2.0)), Vector3(-1.5, plinth + 2.0, -(inner + 4.5)), Vector3(1.8, plinth + 1.6, -(outer - 1.5))]
		_school.reset()
		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.instance_count = school
		mm.mesh = _small_fish(school_size)
		var mmi := MultiMeshInstance3D.new()
		mmi.multimesh = mm
		mmi.material_override = _toon(v, "paper", 0.0).duplicate()
		var col: Color = v.tone("paper").lerp(Color(1, 1, 1), 0.3).lerp(v.tone("strong"), school_tint)
		(mmi.material_override as ShaderMaterial).set_shader_parameter("albedo", col)
		var o := ShaderMaterial.new()
		o.shader = Style.shader("outline")
		o.set_shader_parameter("color", fish_outline)
		o.set_shader_parameter("width", 0.004)
		mmi.material_override.next_pass = o
		mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		put(mmi)
		_school_mm = mm
		_school_dir.resize(school)
		_school_dir.fill(Vector3.FORWARD)
	# bubbles: two streams from vents in the sand
	# translucent: a faint tint you see through and a crisp white rim (bubble.gdshader)
	var bm := ShaderMaterial.new()
	bm.shader = BubbleShader
	var bt: Color = Color(1, 1, 1).lerp(v.tone("paper"), 0.3)
	bt.a = bubble_alpha
	bm.set_shader_parameter("tint", bt)
	bm.render_priority = 3
	for sidx in 2:
		var src := Vector3((-1.0 if sidx == 0 else 1.0) * (inner * t * 0.55), floor_y, -(inner + 1.6 + sidx * 2.3))
		for k in BUBBLES:
			var b := MeshInstance3D.new()
			var sm := SphereMesh.new()
			var r := rng.randf_range(0.03, 0.06)
			sm.radius = r
			sm.height = 2.0 * r
			sm.radial_segments = 10
			sm.rings = 5
			b.mesh = sm
			b.material_override = bm
			b.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			put(b)
			_bubbles.append([b, src, float(k) / BUBBLES + rng.randf() * 0.05, rng.randf() * TAU])
	into = was
	update(0.0)
	_driven = false


## A small fish for the school: body and tail in one mesh, edges rounded.
func _small_fish(size: float) -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	st.append_from(_fish_body(size), 0, Transform3D.IDENTITY)
	st.append_from(_fish_tail(size), 0, Transform3D(Basis(), Vector3(0, 0, size * 0.38)))
	return st.commit()


## The school's push off the tank's walls, bed and surface at p (the tank's
## frame): each within WALL_MARGIN pushes straight out, harder the closer.
const WALL_MARGIN := 0.35

func _wall_push(p: Vector3) -> Vector3:
	var t := _t()
	var s := -p.z
	var half := s * t - 0.3 - 0.08
	var out := Vector3.ZERO
	var walls := [
		[p.y - (bed_y(p.x, p.z) + 0.12), Vector3.UP],
		[(water_top - 0.12) - p.y, Vector3.DOWN],
		[s - (inner + 0.12), Vector3.FORWARD],      # off the glass (-Z is further out)
		[(outer - 0.1) - s, Vector3.BACK],
		[half - p.x, Vector3.LEFT],
		[half + p.x, Vector3.RIGHT]]
	for w in walls:
		var d: float = w[0]
		if d < WALL_MARGIN:
			out += (w[1] as Vector3) * clampf((WALL_MARGIN - d) / WALL_MARGIN, 0.0, 3.0)
	return out


## Where the bigger fish are at t (for the school to keep clear of).
func _movers(t: float) -> PackedVector3Array:
	var out := PackedVector3Array()
	for f in _fish:
		out.append(_swim(f, t))
	return out


## The bed's top (the section's frame): BED_Y over the plinth, undulating by
## up to BED_WAVE in two crossed swells and a ripple.
func bed_y(x: float, z: float) -> float:
	var h := 0.65 * sin(x * 2.1 + z * 0.7) * cos(z * 1.6 - x * 0.4) + 0.35 * sin(x * 5.3 - z * 4.1 + 1.3)
	return plinth + BED_Y + BED_WAVE * h


## The undulating bed over the sand block between apothems s0 and s1 (in from
## the piers by `inset`): a grid on bed_y() with smooth normals, a skirt down to
## the block round its edge, in pebble_bed.gdshader (near-white pebbles).
func _bed(v: Node, s0: float, s1: float, inset: float) -> void:
	var t := _t()
	var nu := 48
	var ns := maxi(int((s1 - s0) / 0.12), 2)
	var at := func(i: int, j: int) -> Vector3:
		var s := lerpf(s0, s1, float(j) / ns)
		var half := s * t - inset
		var x := lerpf(-half, half, float(i) / nu)
		return Vector3(x, bed_y(x, -s), -s)
	var nrm := func(q: Vector3) -> Vector3:
		var e := 0.02
		return Vector3(bed_y(q.x - e, q.z) - bed_y(q.x + e, q.z), 2.0 * e, bed_y(q.x, q.z - e) - bed_y(q.x, q.z + e)).normalized()
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for j in ns:
		for i in nu:
			var q: Array = [at.call(i, j), at.call(i + 1, j), at.call(i + 1, j + 1), at.call(i, j + 1)]
			for id in [0, 2, 1, 0, 3, 2]:
				st.set_normal(nrm.call(q[id]))
				st.add_vertex(q[id])
	# the skirt round the edge, down to the block's top
	var low := plinth + BED_Y - BED_WAVE - 0.03
	var ring: Array = []
	for i in nu + 1:
		ring.append(at.call(i, 0))
	for j in range(1, ns + 1):
		ring.append(at.call(nu, j))
	for i in range(nu - 1, -1, -1):
		ring.append(at.call(i, ns))
	for j in range(ns - 1, -1, -1):
		ring.append(at.call(0, j))
	var mid := Vector3(0, 0, -(s0 + s1) * 0.5)
	for k in ring.size() - 1:
		var a: Vector3 = ring[k]
		var b: Vector3 = ring[k + 1]
		var n := Vector3(a.x + b.x, 0, a.z + b.z) * 0.5 - mid
		n = n.normalized()
		VenueMesh.tri(st, a, b, Vector3(b.x, low, b.z), n)
		VenueMesh.tri(st, a, Vector3(b.x, low, b.z), Vector3(a.x, low, a.z), n)
	var m := ShaderMaterial.new()
	m.shader = BedShader
	m.set_shader_parameter("albedo", v.tone(concrete).lerp(Color(1, 1, 1), 0.25))
	m.set_shader_parameter("shade", Style.SHADE)
	put_mesh(st.commit(), m)


## A fish's body: a diamond, nose down -Z, flat facets, rounded edges.
func _fish_body(size: float) -> ArrayMesh:
	var L := size
	var nose := Vector3(0, 0, -0.5 * L)
	var back := Vector3(0, 0, 0.4 * L)
	var top := Vector3(0, 0.26 * L, -0.02 * L)
	var bot := Vector3(0, -0.2 * L, 0.04 * L)
	var lft := Vector3(-0.09 * L, 0.02 * L, -0.08 * L)
	var rgt := Vector3(0.09 * L, 0.02 * L, -0.08 * L)
	# nose 0, back 1, top 2, bot 3, left 4, right 5; edges rounded (prism_kit.gd rounded())
	return Kit.rounded([nose, back, top, bot, lft, rgt], [[0, 2, 5], [0, 5, 3], [0, 3, 4], [0, 4, 2],
		[1, 5, 2], [1, 3, 5], [1, 4, 3], [1, 2, 4]], 0.035 * L)


## The tail fin, from the tail joint back: a thin wedge (thickest at the
## joint), its edges rounded like the body's.
func _fish_tail(size: float) -> ArrayMesh:
	var L := size
	var a := Vector3(0, 0, -0.02 * L)
	var b := Vector3(0, 0.17 * L, 0.26 * L)
	var c := Vector3(0, -0.13 * L, 0.24 * L)
	var wa := Vector3(0.035 * L, 0, 0)
	var wt := Vector3(0.012 * L, 0, 0)
	# a+ 0, b+ 1, c+ 2, a- 3, b- 4, c- 5
	return Kit.rounded([a + wa, b + wt, c + wt, a - wa, b - wt, c - wt],
		[[0, 1, 2], [3, 5, 4], [0, 3, 4, 1], [1, 4, 5, 2], [2, 5, 3, 0]], 0.012 * L)


## Where fish f is at t (the tank's frame).
func _swim(f: Array, t: float) -> Vector3:
	var r: Vector3 = f[2]
	var p: Vector3 = f[3]
	var tt := _t()
	var y0 := plinth + 0.22 + 0.45
	var y1 := water_top - 0.3
	var s := lerpf(inner + 0.7, outer - 0.6, 0.5 + 0.5 * sin(r.y * t + p.y))
	var u := 0.78 * sin(r.x * t + p.x)
	var y := lerpf(y0, y1, 0.5 + 0.5 * sin(r.z * t + p.z))
	return Vector3(u * (s * tt - 0.6), y, -s)


func update(t: float) -> void:
	_driven = true
	for f in _fish:
		var at := _swim(f, t)
		var vel := _swim(f, t + 0.1) - _swim(f, t - 0.1)
		vel.y *= 0.4
		var body: Node3D = f[0]
		if vel.length() > 1e-5:
			body.transform = Transform3D(Basis.looking_at(vel.normalized(), Vector3.UP), at)
		else:
			body.position = at
		var tail: Node3D = f[1]
		tail.basis = Basis(Vector3.UP, 0.4 * sin(t * float(f[4]) + float(f[3].x)))
	if _school and _school_mm:
		# smooth: a Catmull-Rom curve through the recorded frames, heading along it
		var pr: Array = _school.pose(t)
		var ps: PackedVector3Array = pr[0]
		var ds: PackedVector3Array = pr[1]
		for i in ps.size():
			if ds[i].length_squared() > 0.5:
				_school_dir[i] = ds[i]
			var dir := _school_dir[i]
			var wag := Basis(Vector3.UP, 0.18 * sin(t * 9.0 + float(i) * 2.39))
			var bs := Basis.looking_at(dir, Vector3.UP) * wag if absf(dir.y) < 0.98 else Basis()
			_school_mm.set_instance_transform(i, Transform3D(bs, ps[i]))
	var rise := water_top - (plinth + 0.22)
	for b in _bubbles:
		var src: Vector3 = b[1]
		var k := fposmod(t * 0.32 / rise + float(b[2]), 1.0)
		var y := src.y + k * rise
		var wob := 0.04 * sin(t * 3.1 + float(b[3])) * k
		(b[0] as Node3D).position = src + Vector3(wob, y - src.y, 0.03 * cos(t * 2.3 + float(b[3])) * k)
		(b[0] as Node3D).visible = y < water_top - 0.05


## The water's walls as world planes (outward normal, offset): the glass, the
## back, the two sides and the surface; and whether `p` is inside them all.
func _water_planes() -> Array:
	var t := _t()
	var pier := 0.3
	var k := sqrt(1.0 + t * t)
	var loc := [
		[Vector3(0, 0, 1), -(inner + 0.03)],            # the glass (the tank lies at -Z, out past `inner`)
		[Vector3(0, 0, -1), outer - 0.03],              # the back
		[Vector3(1, 0, t) / k, -pier / k],              # the sides, slanting with the section
		[Vector3(-1, 0, t) / k, -pier / k],
		[Vector3(0, 1, 0), water_top]]                  # the surface
	var xf := global_transform * Transform3D(_sec, Vector3.ZERO)
	var out: Array = []
	for pl in loc:
		var n: Vector3 = (xf.basis * (pl[0] as Vector3)).normalized()
		var o: Vector3 = xf * ((pl[0] as Vector3) * float(pl[1]))
		out.append(Plane(n, n.dot(o)))
	return out


func _process(_delta: float) -> void:
	if _under:
		if _planes_dirty:
			_planes = _water_planes()
			var arr: Array = []
			for pl in _planes:
				arr.append(Vector4(pl.normal.x, pl.normal.y, pl.normal.z, pl.d))
			_under_m.set_shader_parameter("bounds", arr)
			_under_m.set_shader_parameter("bound_count", arr.size())
			_under_m.set_shader_parameter("water_y", 1e6)      # (out of the way: the surface is one of the bounds)
			_planes_dirty = false
		var cam := get_viewport().get_camera_3d()
		var inside := cam != null
		if inside:
			var c := cam.global_position
			for pl in _planes:
				if (pl as Plane).distance_to(c) > 0.0:
					inside = false
					break
			if inside and (global_transform.affine_inverse() * c).y < plinth:
				inside = false
		_under.visible = inside
		_solid_floor(inside)
	if not _driven and not _fish.is_empty():
		update(Time.get_ticks_msec() / 1000.0)
		_driven = false


## The floor round the dohyo fades out far off, so it's transparent, and the
## screen copy the lens samples is taken before transparent things are drawn:
## seen through the lens it came out the clear colour. While the lens is on it
## wears an opaque twin (dohyo.gdshader, the same clay with no fade; the fade
## lies under the dome wall here anyway), its uniforms copied every frame so
## the clay's marks keep up.
func _solid_floor(on: bool) -> void:
	if _floor_fading == null:
		var vn := _venue()
		var d: Node = vn.get_node_or_null("Dohyo") if vn else null
		var fm: ShaderMaterial = d.get("floor_material") if d else null
		if fm == null:
			return
		for c in d.get_children():
			if c is MeshInstance3D and c.material_override == fm:
				_floor_mi = c
		if _floor_mi == null:
			return
		_floor_fading = fm
		_floor_solid = ShaderMaterial.new()
		_floor_solid.shader = load("res://dohyo.gdshader")
	if on:
		for u in _floor_fading.shader.get_shader_uniform_list():
			var n: String = u["name"]
			_floor_solid.set_shader_parameter(n, _floor_fading.get_shader_parameter(n))
		_floor_mi.material_override = _floor_solid
	elif _floor_mi.material_override == _floor_solid:
		_floor_mi.material_override = _floor_fading
