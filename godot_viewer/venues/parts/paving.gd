@tool
extends "res://venues/venue_part.gd"
## Paths of large flat paving stones (Sunstone Hall): a kerb of long stones right
## round the mound's foot, then crazy paving (a jittered Voronoi of slabs about
## `stone` m across, rounded, `gap` apart so the floor's moss shows between them)
## filling the square ring from `inner` to `outer` (half-widths, round this
## node: the floor's middle) and every rect in `paths` (x, z, width, depth in
## this node's frame). Each slab sits a little higher or lower and lighter or
## darker than the next (seeded); moss (stone.gdshader) grows over them in
## patches. Flat on the floor, so it may lie inside the keep-out zone.
## ground_covered(xz) tells grass.gd / ferns.gd where the stones are.

const Kit = preload("res://venues/forest_kit.gd")
const DohyoShape = preload("res://dohyo_shape.gd")

@export var inner := 4.0:              # m: half-width of the inner edge (the mound's foot)
	set(v):
		inner = v
		changed()
@export var outer := 7.0:
	set(v):
		outer = v
		changed()
@export var paths: Array[Rect2] = []:
	set(v):
		paths = v
		changed()
@export var stone := 1.05:             # m between slab centres
	set(v):
		stone = v
		changed()
@export var gap := 0.07:
	set(v):
		gap = v
		changed()
@export var thick := Vector2(0.02, 0.045):   # m: the slabs' tops above the floor, lowest .. highest
	set(v):
		thick = v
		changed()
@export var kerb := Vector2(0.38, 1.3):      # m: the kerb's depth and its stones' length (x 0: no kerb)
	set(v):
		kerb = v
		changed()
@export var moss := 0.3:
	set(v):
		moss = v
		changed()
@export var role := "stone_light":
	set(v):
		role = v
		changed()
@export var seed := 3:
	set(v):
		seed = v
		changed()


func _in_region(p: Vector2) -> bool:
	var m := maxf(absf(p.x), absf(p.y))
	if m >= inner + kerb.x + gap and m <= outer:
		return true
	for r in paths:
		if r.has_point(p):
			return true
	return false


func _make(v: Node) -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = seed * 104729 + 7
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	if kerb.x > 0.0:
		_kerb(st, rng)
	# the crazy paving: Voronoi cells of a jittered grid over the region's bounds
	var lo := Vector2(-outer, -outer)
	var hi := Vector2(outer, outer)
	for r in paths:
		lo = lo.min(r.position)
		hi = hi.max(r.end)
	var nx := int(ceil((hi.x - lo.x) / stone)) + 1
	var nz := int(ceil((hi.y - lo.y) / stone)) + 1
	var pts := {}
	for i in nx:
		for j in nz:
			var h := Vector2(Kit.hash3(Vector3(i, j, seed)), Kit.hash3(Vector3(j + 17, i + 3, seed)))
			pts[Vector2i(i, j)] = lo + (Vector2(i, j) + Vector2(0.04, 0.04) + h * 0.92) * stone
	var keep_out := inner + kerb.x + gap * 0.5
	for key in pts:
		var c: Vector2 = pts[key]
		if not _in_region(c):
			continue
		var poly := PackedVector2Array([c + Vector2(-2, -2) * stone, c + Vector2(2, -2) * stone,
			c + Vector2(2, 2) * stone, c + Vector2(-2, 2) * stone])
		for di in range(-2, 3):
			for dj in range(-2, 3):
				var k2: Vector2i = key + Vector2i(di, dj)
				if (di == 0 and dj == 0) or not pts.has(k2):
					continue
				var o: Vector2 = pts[k2]
				poly = _clip(poly, (c + o) * 0.5, (o - c).normalized())
				if poly.size() < 3:
					break
		if poly.size() < 3:
			continue
		var shrunk := Geometry2D.offset_polygon(poly, -gap * 0.5 - 0.06, Geometry2D.JOIN_MITER)
		if shrunk.is_empty():
			continue
		var round := Geometry2D.offset_polygon(shrunk[0], 0.06, Geometry2D.JOIN_ROUND)
		if round.is_empty():
			continue
		var slab: PackedVector2Array = round[0]
		var inside := true
		for p in slab:
			if maxf(absf(p.x), absf(p.y)) < keep_out:
				inside = false
				break
		if not inside:
			continue
		if Geometry2D.is_polygon_clockwise(slab):
			slab.reverse()
		st.set_color(Color(rng.randf(), 0, 0))
		VenueMesh.extrude_into(st, slab, -0.02, rng.randf_range(thick.x, thick.y))
	var mesh := st.commit()
	var m := Kit.stone_mat(v, role, 0.0, moss, 0.0)
	m.set_shader_parameter("color_vary", true)
	m.set_shader_parameter("vary", 0.03)
	var mi := put_mesh(mesh, m, Transform3D.IDENTITY, 0.008, v)
	mi.set_meta("mossy", true)


## The half of `poly` on the near side of the line through `at` with normal `n`
## (the side `n` points away from).
static func _clip(poly: PackedVector2Array, at: Vector2, n: Vector2) -> PackedVector2Array:
	var out := PackedVector2Array()
	var m := poly.size()
	for i in m:
		var a := poly[i]
		var b := poly[(i + 1) % m]
		var da := (a - at).dot(n)
		var db := (b - at).dot(n)
		if da <= 0.0:
			out.append(a)
		if (da < 0.0) != (db < 0.0) and absf(da - db) > 1e-9:
			out.append(a + (b - a) * (da / (da - db)))
	return out


## The kerb: long straight stones round the mound's foot, mitred at the corners.
func _kerb(st: SurfaceTool, rng: RandomNumberGenerator) -> void:
	var a := inner + 0.02
	var b := inner + kerb.x
	for side in 4:
		var rot := Transform2D(PI * 0.5 * side, Vector2.ZERO)
		var u := -b
		while u < b - 0.05:
			var L := minf(kerb.y * rng.randf_range(0.75, 1.25), b - u)
			if b - (u + L) < 0.4:
				L = b - u
			var u0 := u + gap * 0.5
			var u1 := u + L - gap * 0.5
			# the side's mitred strip (a <= z <= b, |u| <= z) cut to u0 .. u1
			var poly := PackedVector2Array([Vector2(-a, a), Vector2(a, a), Vector2(b, b), Vector2(-b, b)])
			poly = _clip(poly, Vector2(u0, 0), Vector2(-1, 0))
			poly = _clip(poly, Vector2(u1, 0), Vector2(1, 0))
			if poly.size() < 3:
				u += L
				continue
			var shrunk := Geometry2D.offset_polygon(poly, -gap * 0.5, Geometry2D.JOIN_MITER)
			if not shrunk.is_empty():
				var p2 := PackedVector2Array()
				for p in shrunk[0]:
					p2.append(rot * p)
				if Geometry2D.is_polygon_clockwise(p2):
					p2.reverse()
				st.set_color(Color(rng.randf(), 0, 0))
				VenueMesh.extrude_into(st, p2, -0.02, rng.randf_range(thick.x, thick.y) + 0.01)
			u += L


## Whether the world point `xz` lies on the stones (grass.gd, ferns.gd keep off).
func ground_covered(xz: Vector2) -> bool:
	var p3 := to_local(Vector3(xz.x, global_position.y, xz.y))
	var p := Vector2(p3.x, p3.z)
	if maxf(absf(p.x), absf(p.y)) <= inner + kerb.x + 0.05:
		return true
	return _in_region(p)
