@tool
extends "res://venues/venue_part.gd"
## Hanging vines (reusable): strands hanging from every spot other parts offer
## (hang_points(): camphor_trees.gd's clumps, ruins.gd's lintels; a share
## `take` of them) and from `points` (this node's frame), each `length` m long
## (a range) with rounded diamond leaves along it, alternating round it. One mesh,
## flat toon colour, no outline.
##
## Sway (forest.gdshaderinc): each strand's top rides whatever it hangs from
## (the tree's gust, the same metres at the same spot), and below it swings
## slowly as a pendulum, more toward its end (the flutter, long period);
## hard thuds' rings push them. Closed form in the replay clock.

const Kit = preload("res://venues/forest_kit.gd")

@export var points := PackedVector3Array():
	set(v):
		points = v
		changed()
@export var take := 0.35:
	set(v):
		take = v
		changed()
@export var length := Vector2(0.9, 3.2):
	set(v):
		length = v
		changed()
@export var floor_gap := 0.5:          # m a vine stops above the floor
	set(v):
		floor_gap = v
		changed()
@export var leaf := 0.3:               # m long
	set(v):
		leaf = v
		changed()
@export var thick := 0.018:            # m: the stem's radius
	set(v):
		thick = v
		changed()
@export var leaf_every := 0.28:        # m between leaves
	set(v):
		leaf_every = v
		changed()
@export var seed := 13:
	set(v):
		seed = v
		changed()
@export var role := "vine"
@export var tip_role := "vine_light"
@export var gust := 0.14               # as the trees' (camphor_trees.gd gust), so the tops ride them
@export var swing := 0.16              # m a strand's end swings
@export var swing_period := 3.4        # s

var _clock: Array = []
var _stirs: Array = []
var _leaf := PackedVector2Array()
var _driven := false


func _make(v: Node) -> void:
	_clock.clear()
	_leaf = Kit.leaf_outline()
	var tops: Array = []            # [world point, metres of gust there]
	var rng := RandomNumberGenerator.new()
	rng.seed = seed * 6007 + 1
	if v and "_part_list" in v:
		for p in v._part_list:
			if p != self and p.has_method("hang_points"):
				for h in p.hang_points():
					if rng.randf() < take:
						tops.append(h)
	for p in points:
		tops.append([global_transform * p, 0.0])
	if tops.is_empty():
		return
	var m := Kit.foliage_mat(v, role, tip_role, 0.85, 0.0, {"gust": gust, "gust_swing": gust * 0.6,
		"flutter": swing, "flutter_period": swing_period, "stir_push": 0.1})
	m.set_shader_parameter("normal_up", 0.3)
	m.set_shader_parameter("shading", 0.0)          # (flat: thin stems and leaves caught odd light from some angles)
	_clock = [m]
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var inv := global_transform.affine_inverse()
	var fy: float = v.floor_y() if v and v.has_method("floor_y") else -0.5
	for h in tops:
		var top: Vector3 = h[0]
		var ride := float(h[1]) / maxf(gust, 1e-4)
		var L := minf(rng.randf_range(length.x, length.y), top.y - fy - floor_gap)
		if L < 0.3:
			continue
		_strand(st, rng, inv, top, L, ride, rng.randf())
	var mi := MeshInstance3D.new()
	mi.mesh = st.commit()
	mi.material_override = m
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	put(mi)


## One strand from `top` (world) down `L` m: a thin three-sided stem wavering
## a little, leaves along it. Vertices in this node's frame (the mesh's).
func _strand(st: SurfaceTool, rng: RandomNumberGenerator, inv: Transform3D, top: Vector3, L: float, ride: float, phase: float) -> void:
	var seg := 0.2
	var n := maxi(int(L / seg), 2)
	var wob := Vector2(rng.randf_range(-1, 1), rng.randf_range(-1, 1)) * 0.06
	var f := rng.randf_range(2.0, 4.0)
	var pts: Array = []
	for k in n + 1:
		var s := float(k) / n
		var off := Vector3(wob.x * sin(s * f + phase * 6.0), 0, wob.y * sin(s * f * 1.3 + phase * 3.0)) * s
		pts.append([top + Vector3(0, -L * s, 0) + off, s])
	var r := thick
	for k in n:
		var a: Vector3 = pts[k][0]
		var b: Vector3 = pts[k + 1][0]
		var sa: float = pts[k][1]
		var sb: float = pts[k + 1][1]
		for side in 3:
			var d0 := Vector3(cos(TAU * side / 3.0), 0, sin(TAU * side / 3.0))
			var d1 := Vector3(cos(TAU * (side + 1) / 3.0), 0, sin(TAU * (side + 1) / 3.0))
			var q := [a + d0 * r, a + d1 * r, b + d1 * r * 0.9, b + d0 * r * 0.9]
			var ss := [sa, sa, sb, sb]
			var nn := (d0 + d1).normalized()
			_emit(st, inv, q, ss, [nn, nn, nn, nn], ride, phase)
	# a rounded end: the stem closed by a little dome (rings shrinking on a quarter circle)
	var end: Vector3 = pts[n][0]
	var rings := 4
	for k in rings:
		var a0 := PI * 0.5 * k / rings
		var a1 := PI * 0.5 * (k + 1) / rings
		for side in 3:
			var d0 := Vector3(cos(TAU * side / 3.0), 0, sin(TAU * side / 3.0))
			var d1 := Vector3(cos(TAU * (side + 1) / 3.0), 0, sin(TAU * (side + 1) / 3.0))
			var q := [end + d0 * r * 0.9 * cos(a0) + Vector3.DOWN * r * sin(a0), end + d1 * r * 0.9 * cos(a0) + Vector3.DOWN * r * sin(a0),
				end + d1 * r * 0.9 * cos(a1) + Vector3.DOWN * r * sin(a1), end + d0 * r * 0.9 * cos(a1) + Vector3.DOWN * r * sin(a1)]
			var m0 := ((d0 + d1).normalized() * cos(a0) + Vector3.DOWN * sin(a0)).normalized()
			var m1 := ((d0 + d1).normalized() * cos(a1) + Vector3.DOWN * sin(a1)).normalized()
			_emit(st, inv, q, [1.0, 1.0, 1.0, 1.0], [m0, m0, m1, m1], ride, phase)
	# leaves: every `leaf_every`, alternating round the stem, pointing out and down a little
	var count := int(L / leaf_every)
	for k in count:
		var s := (k + 0.5) / count
		var at: Vector3 = (pts[0][0] as Vector3).lerp(pts[n][0], s)
		var i := clampi(int(s * n), 0, n - 1)
		at = (pts[i][0] as Vector3).lerp(pts[i + 1][0], s * n - i)
		var ang := (k * 2.4) + phase * TAU
		var dir := Vector3(cos(ang), -0.35, sin(ang)).normalized()
		var l := leaf * rng.randf_range(0.8, 1.2) * (1.0 - 0.35 * s)
		var wide := dir.cross(Vector3.UP).normalized()
		var nn := wide.cross(dir).normalized()
		if nn.y < 0.0:
			nn = -nn
		# the rounded diamond (forest_kit.gd leaf_outline()) as a fan
		var mid3: Vector3 = at + dir * Kit.LEAF_MID.y * l
		for j in _leaf.size():
			var p0 := _leaf[j]
			var p1 := _leaf[(j + 1) % _leaf.size()]
			var a3: Vector3 = at + (dir * p0.y + wide * p0.x) * l
			var b3: Vector3 = at + (dir * p1.y + wide * p1.x) * l
			_emit_tri(st, inv, [mid3, a3, b3], s, nn, ride, phase)


func _emit_tri(st: SurfaceTool, inv: Transform3D, q: Array, t: float, nor: Vector3, ride: float, phase: float) -> void:
	for p in q:
		st.set_color(Color(ride, pow(t, 1.3), phase))
		st.set_uv(Vector2(0.0, t))
		st.set_normal(inv.basis * nor)
		st.add_vertex(inv * (p as Vector3))


func _emit(st: SurfaceTool, inv: Transform3D, q: Array, s: Array, nor: Array, ride: float, phase: float) -> void:
	for id in [0, 1, 2, 0, 2, 3]:
		var t: float = s[id]
		st.set_color(Color(ride, pow(t, 1.3), phase))
		st.set_uv(Vector2(0.0, t))
		st.set_normal(inv.basis * (nor[id] as Vector3))
		st.add_vertex(inv * (q[id] as Vector3))


func plan(_data: Dictionary, win: Dictionary, thuds: Array) -> void:
	_stirs = Kit.plan_stirs(thuds, win)


func update(t: float) -> void:
	_driven = true
	Kit.clock(_clock, t, Kit.stirs_at(_stirs, t))


func _process(_delta: float) -> void:
	if not _driven and not _clock.is_empty():
		update(Time.get_ticks_msec() / 1000.0)
		_driven = false
