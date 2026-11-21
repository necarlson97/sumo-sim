@tool
extends "res://venues/venue_part.gd"
## Ferns (reusable): rosettes of `fronds` arching fronds, each a spine with
## pairs of big flat leaflets, the forest's rounded diamond, narrowed (Memphis:
## few, large leaves), scattered (forest_scatter.gd) through the ring from
## `inner` to `outer` m round this node at `density` per m² in patches (`patchy`),
## off covered ground, plus one at each of `spots` (this node's frame). One
## MultiMesh, flat toon colour with a lighter tip (`tip_at` along the frond), no
## outline. Sways like grass.gd (forest.gdshaderinc), the frond tips most.

const Kit = preload("res://venues/forest_kit.gd")
const Scatter = preload("res://venues/forest_scatter.gd")

@export var inner := 7.0:
	set(v):
		inner = v
		changed()
@export var outer := 20.0:
	set(v):
		outer = v
		changed()
@export var density := 0.12:
	set(v):
		density = v
		changed()
@export var patchy := 0.45:
	set(v):
		patchy = v
		changed()
@export var patch_scale := 0.3:
	set(v):
		patch_scale = v
		changed()
@export var spots := PackedVector3Array():
	set(v):
		spots = v
		changed()
@export var size := Vector2(1.4, 2.4):     # m: a frond's length, shortest .. longest fern
	set(v):
		size = v
		changed()
@export var fronds := 7:
	set(v):
		fronds = v
		changed()
@export var pairs := 9:                    # leaflet pairs on a frond
	set(v):
		pairs = v
		changed()
@export var seed := 11:
	set(v):
		seed = v
		changed()
@export var role := "fern"
@export var tip_role := "fern_light"
@export var tip_at := 0.7
@export var gust := 0.07
@export var flutter := 0.025
@export var stir_push := 0.14

var _clock: Array = []
var _stirs: Array = []
var _driven := false


func _make(v: Node) -> void:
	_clock.clear()
	var pts := Scatter.points(self, v, inner, outer, density, patch_scale, patchy, seed)
	for s in spots:
		pts.append([Vector2(s.x, s.z), 1.0])
	if pts.is_empty():
		return
	var m := Kit.foliage_mat(v, role, tip_role, tip_at, 0.0, {"gust": gust, "gust_swing": gust * 0.8,
		"gust_period": 5.0, "gust_length": 7.0, "flutter": flutter, "flutter_period": 1.6, "stir_push": stir_push})
	m.set_shader_parameter("normal_up", 0.8)
	m.set_shader_parameter("use_custom", true)
	m.set_shader_parameter("vary", 0.04)
	_clock = [m]
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_custom_data = true
	mm.mesh = _fern()
	mm.instance_count = pts.size()
	var rng := RandomNumberGenerator.new()
	rng.seed = seed * 2203 + 9
	for i in pts.size():
		var p: Vector2 = pts[i][0]
		var s := rng.randf_range(size.x, size.y)
		mm.set_instance_transform(i, Transform3D(Basis(Vector3.UP, rng.randf() * TAU).scaled(Vector3(s, s * rng.randf_range(0.85, 1.1), s)), Vector3(p.x, 0, p.y)))
		mm.set_instance_custom_data(i, Color(rng.randf(), 0, 0, 0))
	var mmi := MultiMeshInstance3D.new()
	mmi.multimesh = mm
	mmi.material_override = m
	put(mmi)


## A unit fern (fronds 1 m long).
func _fern() -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var rng := RandomNumberGenerator.new()
	rng.seed = seed * 41 + 3
	var leaf := Kit.leaf_outline()
	for f in fronds:
		var a := TAU * (f + rng.randf_range(-0.25, 0.25)) / fronds
		var out := Vector3(cos(a), 0, sin(a))
		var L := rng.randf_range(0.8, 1.0)
		var rise := rng.randf_range(0.5, 0.75)
		var p0 := out * 0.03
		var p1 := out * 0.35 * L + Vector3.UP * rise * L
		var p2 := out * 0.95 * L + Vector3.UP * rng.randf_range(0.05, 0.25) * L
		var phase := rng.randf()
		var curve := func(s: float) -> Vector3:
			return p0.lerp(p1, s).lerp(p1.lerp(p2, s), s)
		# the spine: a thin strip
		var steps := 10
		for k in steps:
			var s0 := float(k) / steps
			var s1 := float(k + 1) / steps
			var c0: Vector3 = curve.call(s0)
			var c1: Vector3 = curve.call(s1)
			var side := (c1 - c0).cross(Vector3.UP).normalized()
			var w0 := 0.012 * (1.0 - s0) + 0.003
			var w1 := 0.012 * (1.0 - s1) + 0.003
			_quad(st, [c0 - side * w0, c0 + side * w0, c1 + side * w1, c1 - side * w1], [s0, s0, s1, s1], phase)
		# the leaflets: pairs out to either side, longest in the middle
		for k in pairs:
			var s := lerpf(0.14, 0.95, float(k) / maxf(pairs - 1, 1))
			var c: Vector3 = curve.call(s)
			var tan: Vector3 = ((curve.call(minf(s + 0.02, 1.0)) as Vector3) - (curve.call(maxf(s - 0.02, 0.0)) as Vector3)).normalized()
			var side := tan.cross(Vector3.UP).normalized()
			var up := side.cross(tan).normalized()
			var l := 0.24 * pow(sin(PI * clampf((s - 0.02) / 1.0, 0.0, 1.0)), 0.6) * L + 0.03
			var wd := l * 0.36
			for sgn in [-1.0, 1.0]:
				var dir: Vector3 = (side * sgn * 0.85 + tan * 0.45 - up * 0.12).normalized()
				# the forest's rounded diamond (forest_kit.gd leaf_outline()), narrowed, as a fan
				var off := tan.cross(dir).normalized() * (wd / 0.6)
				var at := func(q: Vector2) -> Vector3:
					return c + dir * (q.y * l) + off * q.x
				var hub: Vector3 = at.call(Kit.LEAF_MID)
				var s_hub := minf(s + 0.06 * Kit.LEAF_MID.y, 1.0)
				for j in leaf.size():
					var q0 := leaf[j]
					var q1 := leaf[(j + 1) % leaf.size()]
					_tri(st, [hub, at.call(q0), at.call(q1)], [s_hub, minf(s + 0.06 * q0.y, 1.0), minf(s + 0.06 * q1.y, 1.0)], phase)
	return st.commit()


func _tri(st: SurfaceTool, q: Array, s: Array, phase: float) -> void:
	var n := ((q[1] - q[0]) as Vector3).cross(q[2] - q[0])
	if n.length() < 1e-10:
		return
	n = n.normalized()
	if n.y < 0.0:
		n = -n
	for id in 3:
		var t: float = s[id]
		st.set_color(Color(pow(t, 1.6), t, phase))
		st.set_uv(Vector2(0.0, t))
		st.set_normal(n)
		st.add_vertex(q[id])


func _quad(st: SurfaceTool, q: Array, s: Array, phase: float) -> void:
	var n := ((q[1] - q[0]) as Vector3).cross(q[3] - q[0])
	if n.length() < 1e-8:
		n = Vector3.UP
	n = n.normalized()
	if n.y < 0.0:
		n = -n
	for id in [0, 1, 2, 0, 2, 3]:
		var t: float = s[id]
		st.set_color(Color(pow(t, 1.6), t, phase))
		st.set_uv(Vector2(0.0, t))
		st.set_normal(n)
		st.add_vertex(q[id])


func plan(_data: Dictionary, win: Dictionary, thuds: Array) -> void:
	_stirs = Kit.plan_stirs(thuds, win)


func update(t: float) -> void:
	_driven = true
	Kit.clock(_clock, t, Kit.stirs_at(_stirs, t))


func _process(_delta: float) -> void:
	if not _driven and not _clock.is_empty():
		update(Time.get_ticks_msec() / 1000.0)
		_driven = false
