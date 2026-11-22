@tool
extends "res://venues/venue_part.gd"
## A gojū-no-tō (Cyclone Hall's hero prop): a five-storey pagoda of faded,
## cream wood on a stone plinth. Each storey is a body (corner and middle posts
## proud of plank walls, a door panel on every side, a beam band), a bracket
## course stepping out under its roof, and the roof: a curved hip, concave so
## it is steep at the top and flat at the eaves, its corners swept up, a thick
## fascia, and a cap of snow `snow` thick lying on it short of the eaves. The
## storeys step in as they rise; the top roof closes round the sōrin (a mast of
## nine rings, a water flame and a jewel). Origin: the plinth's foot.
##
## The roof is `roof()`, a static shared with pavilion.gd (rectangular, with a
## smoke hole at the top), so the hall's buildings share one style.

const SnowShader = preload("res://venues/snow.gdshader")

@export var storeys := 5:
	set(v):
		storeys = v
		changed()
@export var base_half := 2.4:                 # m: the first storey's body, half its side
	set(v):
		base_half = v
		changed()
@export var step_in := 0.2:                   # m each storey's half side shrinks
	set(v):
		step_in = v
		changed()
@export var storey_h := 2.1:                  # m: a body's height (the first one more)
	set(v):
		storey_h = v
		changed()
@export var overhang := 2.0:                  # m the eaves reach past the body
	set(v):
		overhang = v
		changed()
@export var rise := 1.3:                      # m a roof climbs from its eaves
	set(v):
		rise = v
		changed()
@export var lift := 0.55:                     # m its corners sweep up
	set(v):
		lift = v
		changed()
@export var plinth := Vector2(3.9, 0.6):      # m: half side, height
	set(v):
		plinth = v
		changed()
@export var spire := 6.0:                     # m: the sōrin
	set(v):
		spire = v
		changed()
@export var snow := 0.08:                     # m of snow on the roofs (0: none)
	set(v):
		snow = v
		changed()
@export var wood := "wood_cream"
@export var wood_dark := "wood_cream_shade"
@export var roof_role := "roof"
@export var stone_role := "rock"
@export var metal_role := "gold_deep"


## A curved hip roof in `st` (top, underside, fascia; `hole` > 0: open at the
## top, a rim round the hole): eaves a rectangle of half sides `eave` at height
## `y0`, climbing `rise` to a rectangle of half sides `top`; corners swept up
## `lift`; `thick` deep. With `off` > 0 and `from` > 0 it is instead a layer
## that far over the roof from `from` (share of the way up) to the top: the
## snow on it, its edge a strip down to the roof.
static func roof(st: SurfaceTool, eave: Vector2, top: Vector2, y0: float, rise_m: float, lift_m: float,
		thick: float, hole := false, off := 0.0, from := 0.0) -> void:
	var nt := 12
	var nv := 7
	var corners := [Vector2(-1, -1), Vector2(1, -1), Vector2(1, 1), Vector2(-1, 1)]
	for k in 4:
		var A: Vector2 = corners[k]
		var B: Vector2 = corners[(k + 1) % 4]
		var out := Vector3((A.x + B.x) * 0.5, 0.0, (A.y + B.y) * 0.5)    # the side's outward axis
		var surf := func(t: float, v: float, o: float) -> Vector3:
			var u := (t + 1.0) * 0.5
			var pe := Vector2(lerpf(A.x, B.x, u) * eave.x, lerpf(A.y, B.y, u) * eave.y)
			var pt := Vector2(lerpf(A.x, B.x, u) * top.x, lerpf(A.y, B.y, u) * top.y)
			var p := pe.lerp(pt, v)
			var y := y0 + rise_m * pow(v, 1.5) + lift_m * pow(absf(t), 3.0) * pow(1.0 - v, 2.0) + o
			return Vector3(p.x, y, p.y)
		var v0 := from if off > 0.0 else 0.0
		var o := off
		# the surface (and the underside, for the roof itself)
		var layers := [[o, 1.0]]
		if off <= 0.0:
			layers.append([-thick, -1.0])
		for L in layers:
			for i in nt:
				for j in nv:
					var t0 := -1.0 + 2.0 * i / nt
					var t1 := -1.0 + 2.0 * (i + 1) / nt
					var va := lerpf(v0, 1.0, float(j) / nv)
					var vb := lerpf(v0, 1.0, float(j + 1) / nv)
					var q := [surf.call(t0, va, L[0]), surf.call(t1, va, L[0]), surf.call(t1, vb, L[0]), surf.call(t0, vb, L[0])]
					var nn: Vector3 = ((q[1] - q[0]).cross(q[3] - q[0]) + (q[2] - q[1]).cross(q[2] - q[3])).normalized()
					if nn.y * L[1] < 0.0:
						nn = -nn
					_quad(st, q, nn)
		# the edge at the bottom: the fascia (roof) or the snow's edge down to the roof
		var lo := -thick if off <= 0.0 else 0.0
		for i in nt:
			var t0 := -1.0 + 2.0 * i / nt
			var t1 := -1.0 + 2.0 * (i + 1) / nt
			var q := [surf.call(t0, v0, o), surf.call(t1, v0, o), surf.call(t1, v0, lo), surf.call(t0, v0, lo)]
			_quad(st, q, (out + Vector3(0, 0.0, 0)).normalized())
		# the rim round a hole at the top
		if hole and off <= 0.0:
			for i in nt:
				var t0 := -1.0 + 2.0 * i / nt
				var t1 := -1.0 + 2.0 * (i + 1) / nt
				var q := [surf.call(t0, 1.0, 0.0), surf.call(t1, 1.0, 0.0), surf.call(t1, 1.0, -thick), surf.call(t0, 1.0, -thick)]
				_quad(st, q, -out.normalized())


## A quad facing `n` (both triangles wound for it).
static func _quad(st: SurfaceTool, q: Array, n: Vector3) -> void:
	VenueMesh.tri(st, q[0], q[1], q[2], n)
	VenueMesh.tri(st, q[0], q[2], q[3], n)


## A snow material for caps (no rock on steep faces).
static func snow_mat(v: Node) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = SnowShader
	m.set_shader_parameter("rock_slope", -2.0)
	if v:
		m.set_shader_parameter("snow", v.tone("snow"))
		m.set_shader_parameter("snow_shade", v.tone("snow_shade"))
		m.set_shader_parameter("rock", v.tone("rock"))
		m.set_shader_parameter("rock_shade", v.tone("rock_shade"))
		load("res://venues/parts/summit.gd").glints(m, v)
	return m


## The roof and its snow at (eave, top, y0) as meshes put under this part.
func put_roof(v: Node, eave: Vector2, top: Vector2, y0: float, rise_m: float, lift_m: float, thick: float, hole := false, snow_m := 0.0, xf := Transform3D.IDENTITY) -> void:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	roof(st, eave, top, y0, rise_m, lift_m, thick, hole)
	var r := put_mesh(st.commit(), _toon(v, roof_role, 0.0), xf, 0.02, v)
	r.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
	if snow_m > 0.0:
		var ss := SurfaceTool.new()
		ss.begin(Mesh.PRIMITIVE_TRIANGLES)
		roof(ss, eave, top, y0, rise_m, lift_m, thick, hole, snow_m, 0.16)
		var s := put_mesh(ss.commit(), _snow_cap(v), xf, 0.015, v)
		s.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF


var _cap: ShaderMaterial = null


func _snow_cap(v: Node) -> ShaderMaterial:
	if _cap == null:
		_cap = snow_mat(v)
	return _cap


func _make(v: Node) -> void:
	_cap = null
	var y := 0.0
	# plinth: two stone steps
	put_box(v, Vector3(plinth.x * 2.0, plinth.y * 0.5, plinth.x * 2.0), stone_role, Transform3D(Basis(), Vector3(0, plinth.y * 0.25, 0)), 0.04, 0.015)
	put_box(v, Vector3(plinth.x * 1.8, plinth.y * 0.5, plinth.x * 1.8), stone_role, Transform3D(Basis(), Vector3(0, plinth.y * 0.75, 0)), 0.04, 0.015)
	y = plinth.y
	var half := base_half
	for s in storeys:
		var h := storey_h * (1.25 if s == 0 else 1.0)
		_body(v, half, y, h)
		y += h
		# bracket course: two steps out
		put_box(v, Vector3(half * 2.0 + 0.3, 0.22, half * 2.0 + 0.3), wood_dark, Transform3D(Basis(), Vector3(0, y + 0.11, 0)), 0.02, 0.012)
		put_box(v, Vector3(half * 2.0 + 0.7, 0.22, half * 2.0 + 0.7), wood, Transform3D(Basis(), Vector3(0, y + 0.33, 0)), 0.02, 0.012)
		y += 0.44
		var next := half - step_in if s < storeys - 1 else 0.45
		var eave := Vector2(half + overhang, half + overhang)
		var r := rise * (1.25 if s == storeys - 1 else 1.0)
		put_roof(v, eave, Vector2(next, next), y, r, lift, 0.3, false, snow)
		if s < storeys - 1:
			# a little balcony rail round the next storey's foot
			y += r - 0.35
			put_box(v, Vector3(next * 2.0 + 0.5, 0.35, next * 2.0 + 0.5), wood_dark, Transform3D(Basis(), Vector3(0, y + 0.175, 0)), 0.02, 0.012)
			y += 0.3
		else:
			y += r
		half = next
	_spire(v, y - 0.05)
	var b := BoxShape3D.new()
	b.size = Vector3(base_half * 2.0, y, base_half * 2.0)
	collide([b], [Transform3D(Basis(), Vector3(0, y * 0.5, 0))])


## A storey's body: plank walls set in between proud posts, a door on each
## side, a beam band at the top.
func _body(v: Node, half: float, y: float, h: float) -> void:
	put_box(v, Vector3(half * 2.0 - 0.1, h, half * 2.0 - 0.1), wood, Transform3D(Basis(), Vector3(0, y + h * 0.5, 0)), 0.02, 0.012)
	var post := 0.22
	for sx in [-1.0, 1.0]:
		for sz in [-1.0, 1.0]:
			put_box(v, Vector3(post, h, post), wood, Transform3D(Basis(), Vector3(sx * (half - post * 0.4), y + h * 0.5, sz * (half - post * 0.4))), 0.02, 0.012)
	for k in 4:
		var b := Basis(Vector3.UP, PI * 0.5 * k)
		# middle posts either side of the door, the door panel between them, set in
		for side in [-1.0, 1.0]:
			put_box(v, Vector3(post * 0.8, h, 0.12), wood, Transform3D(b, b * Vector3(side * half * 0.36, y + h * 0.5, half - 0.02)), 0.015, 0.01)
		put_box(v, Vector3(half * 0.62, h * 0.72, 0.06), wood_dark, Transform3D(b, b * Vector3(0, y + h * 0.36 + 0.05, half - 0.05)), 0.01, 0.008)
		# the beam band
		put_box(v, Vector3(half * 2.0, 0.2, 0.1), wood, Transform3D(b, b * Vector3(0, y + h - 0.12, half + 0.0)), 0.015, 0.01)


## The sōrin: a base, nine rings up a mast, the water flame and a jewel.
func _spire(v: Node, y: float) -> void:
	put_lathe(v, VenueMesh.cylinder_profile(0.5, 0.0, 0.35, 0.05), metal_role, Transform3D(Basis(), Vector3(0, y, 0)), 0.012)
	put_lathe(v, VenueMesh.cylinder_profile(0.07, 0.3, spire, 0.02), metal_role, Transform3D(Basis(), Vector3(0, y, 0)), 0.01, 12)
	for i in 9:
		var ry := y + 0.8 + i * (spire - 2.2) / 9.0
		put_lathe(v, VenueMesh.cylinder_profile(0.32 - i * 0.012, 0.0, 0.07, 0.03, 2), metal_role, Transform3D(Basis(), Vector3(0, ry, 0)), 0.01, 20)
	var top := y + spire - 1.2
	put_lathe(v, PackedVector2Array([Vector2(0, 0), Vector2(0.18, 0.15), Vector2(0.24, 0.45), Vector2(0.12, 0.8), Vector2(0, 0.95)]), metal_role, Transform3D(Basis(), Vector3(0, top, 0)), 0.01, 16)
	put_lathe(v, PackedVector2Array([Vector2(0, 0), Vector2(0.12, 0.08), Vector2(0.14, 0.18), Vector2(0.08, 0.3), Vector2(0, 0.34)]), metal_role, Transform3D(Basis(), Vector3(0, top + 1.0, 0)), 0.01, 16)
