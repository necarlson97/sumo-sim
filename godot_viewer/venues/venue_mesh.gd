extends RefCounted
## Mesh helpers for venue props, in the viewer's look: smooth normals wherever
## the ink outline (outline.gdshader, an inverted hull) has to wrap a shape
## without splitting.
##
##   lathe(profile)        a solid of revolution round +Y from (radius, y) points
##   hull_outline(mesh)    an outline-only copy of any mesh, normals averaged by
##                         position, for hard-edged shapes (roofs, boxes)
##   prism(poly, depth)    a flat polygon (XY) pushed out along Z, hard edges
##   tri(st, a, b, c, n)   one flat triangle facing n

const OUTLINE := preload("res://outline.gdshader")


## A solid of revolution round +Y. `profile`: (radius, y) points from the
## bottom up; a point with radius 0 closes that end. Normals are smooth round
## the axis and along the profile (each point's normal averages the two
## segments it joins), so the outline wraps it; add points close together for
## a crisp edge.
static func lathe(profile: PackedVector2Array, segments := 32) -> ArrayMesh:
	var n := profile.size()
	var normals := PackedVector2Array()    # (out, up) per profile point
	for i in n:
		var a := profile[maxi(i - 1, 0)]
		var b := profile[mini(i + 1, n - 1)]
		var t := (b - a).normalized()
		normals.append(Vector2(t.y, -t.x))
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for j in segments + 1:
		var ang := TAU * j / segments
		var dir := Vector3(sin(ang), 0, cos(ang))
		for i in n:
			var p := profile[i]
			var nn := normals[i]
			st.set_normal((dir * nn.x + Vector3.UP * nn.y).normalized())
			st.set_uv(Vector2(float(j) / segments, float(i) / maxf(n - 1, 1)))
			st.add_vertex(dir * p.x + Vector3.UP * p.y)
	for j in segments:
		for i in n - 1:
			var a := j * n + i
			var b := (j + 1) * n + i
			st.add_index(a)
			st.add_index(a + 1)
			st.add_index(b)
			st.add_index(b)
			st.add_index(a + 1)
			st.add_index(b + 1)
	return st.commit()


## A rounded-edge cylinder profile: radius `r`, from y0 to y1, edges rounded by
## `round` (m), for lathe().
static func cylinder_profile(r: float, y0: float, y1: float, round := 0.03, steps := 3) -> PackedVector2Array:
	var p := PackedVector2Array([Vector2(0, y0)])
	for k in steps + 1:
		var a := PI / 2.0 * k / steps
		p.append(Vector2(r - round + round * sin(a), y0 + round - round * cos(a)))
	for k in steps + 1:
		var a := PI / 2.0 * k / steps
		p.append(Vector2(r - round + round * cos(a), y1 - round + round * sin(a)))
	p.append(Vector2(0, y1))
	return p


## A flat polygon in XY, pushed out along +Z by `depth`, centred on z = 0,
## with hard edges (pair it with hull_outline()).
static func prism(poly: PackedVector2Array, depth: float) -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var h := depth * 0.5
	if Geometry2D.is_polygon_clockwise(poly):
		poly = poly.duplicate()
		poly.reverse()
	var tris := Geometry2D.triangulate_polygon(poly)
	for side in [1.0, -1.0]:
		for k in range(0, tris.size(), 3):
			var p := []
			for id in [tris[k], tris[k + 1], tris[k + 2]]:
				p.append(Vector3(poly[id].x, poly[id].y, h * side))
			tri(st, p[0], p[1], p[2], Vector3(0, 0, side))
	var m := poly.size()
	for i in m:
		var a := poly[i]
		var b := poly[(i + 1) % m]
		var e := (b - a).normalized()
		var n := Vector3(e.y, -e.x, 0)
		tri(st, Vector3(a.x, a.y, h), Vector3(a.x, a.y, -h), Vector3(b.x, b.y, h), n)
		tri(st, Vector3(b.x, b.y, h), Vector3(a.x, a.y, -h), Vector3(b.x, b.y, -h), n)
	return st.commit()


## One flat triangle facing `n` (wound clockwise seen from that side, Godot's
## front face, whatever order the corners come in).
static func tri(st: SurfaceTool, a: Vector3, b: Vector3, c: Vector3, n: Vector3) -> void:
	if (b - a).cross(c - a).dot(n) > 0.0:
		var t := b
		b = c
		c = t
	st.set_normal(n)
	st.add_vertex(a)
	st.add_vertex(b)
	st.add_vertex(c)


## An outline-only mesh instance for `mesh`: the same triangles with every
## vertex's normal averaged over all vertices at its position, so the inverted
## hull stays closed round hard edges. Add it beside the shape.
static func hull_outline(mesh: Mesh, color: Color, width := 0.02) -> MeshInstance3D:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var sums := {}
	var verts: Array = []
	for s in mesh.get_surface_count():
		var arr := mesh.surface_get_arrays(s)
		var pos: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
		var nor: PackedVector3Array = arr[Mesh.ARRAY_NORMAL]
		var idx = arr[Mesh.ARRAY_INDEX]
		var order: Array = []
		if idx is PackedInt32Array and idx.size() > 0:
			order = Array(idx)
		else:
			order = range(pos.size())
		for i in order:
			var key := _key(pos[i])
			# weight each face normal once per vertex position it touches
			sums[key] = sums.get(key, Vector3.ZERO) + nor[i]
			verts.append(pos[i])
	for v in verts:
		st.set_normal((sums[_key(v)] as Vector3).normalized())
		st.add_vertex(v)
	var mi := MeshInstance3D.new()
	mi.mesh = st.commit()
	var m := ShaderMaterial.new()
	m.shader = OUTLINE
	m.set_shader_parameter("color", color)
	m.set_shader_parameter("width", width)
	mi.material_override = m
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.name = "Outline"
	return mi


static func _key(v: Vector3) -> Vector3i:
	return Vector3i(roundi(v.x * 1000.0), roundi(v.y * 1000.0), roundi(v.z * 1000.0))


## A flat polygon in plan (x, z points) pushed up from y0 to y1, hard edges
## (pair it with hull_outline()): a slab, a tier, a fin seen from above.
static func extrude(poly: PackedVector2Array, y0: float, y1: float) -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	extrude_into(st, poly, y0, y1)
	return st.commit()


static func extrude_into(st: SurfaceTool, poly: PackedVector2Array, y0: float, y1: float) -> void:
	var tris := Geometry2D.triangulate_polygon(poly)
	for k in range(0, tris.size(), 3):
		var a := poly[tris[k]]
		var b := poly[tris[k + 1]]
		var c := poly[tris[k + 2]]
		tri(st, Vector3(a.x, y1, a.y), Vector3(b.x, y1, b.y), Vector3(c.x, y1, c.y), Vector3.UP)
		tri(st, Vector3(a.x, y0, a.y), Vector3(b.x, y0, b.y), Vector3(c.x, y0, c.y), Vector3.DOWN)
	var m := poly.size()
	var mid := Vector2.ZERO
	for p in poly:
		mid += p / m
	for i in m:
		var a := poly[i]
		var b := poly[(i + 1) % m]
		var e := (b - a).normalized()
		var n := Vector3(e.y, 0, -e.x)
		if Vector2(n.x, n.z).dot((a + b) * 0.5 - mid) < 0.0:      # outward (convex polygons)
			n = -n
		tri(st, Vector3(a.x, y0, a.y), Vector3(a.x, y1, a.y), Vector3(b.x, y1, b.y), n)
		tri(st, Vector3(a.x, y0, a.y), Vector3(b.x, y1, b.y), Vector3(b.x, y0, b.y), n)


## A thin side profile (a polygon in (s, y): s along the horizontal `dir`)
## stood up as a wall of thickness `thick` centred on the vertical plane
## through `origin` along `dir`. Hard edges.
static func fin(profile: PackedVector2Array, origin: Vector3, dir: Vector3, thick: float) -> ArrayMesh:
	var m := prism(profile, thick)
	var d := Vector3(dir.x, 0, dir.z).normalized()
	var b := Basis(d, Vector3.UP, d.cross(Vector3.UP))
	var arr := m.surface_get_arrays(0)
	var pos: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
	var nor: PackedVector3Array = arr[Mesh.ARRAY_NORMAL]
	for i in pos.size():
		pos[i] = origin + b * pos[i]
		nor[i] = b * nor[i]
	arr[Mesh.ARRAY_VERTEX] = pos
	arr[Mesh.ARRAY_NORMAL] = nor
	var out := ArrayMesh.new()
	out.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
	return out


## A tube from a to b, radius r, `sides` round, smooth round its axis, into
## `st` (open ends: tubes meet nodes or plates).
static func tube_into(st: SurfaceTool, a: Vector3, b: Vector3, r: float, sides := 8) -> void:
	var ax := b - a
	if ax.length() < 1e-5:
		return
	var w := ax.normalized()
	var u := w.cross(Vector3.UP if absf(w.y) < 0.95 else Vector3.RIGHT).normalized()
	var v := w.cross(u)
	for k in sides:
		var a0 := TAU * k / sides
		var a1 := TAU * (k + 1) / sides
		var n0 := u * cos(a0) + v * sin(a0)
		var n1 := u * cos(a1) + v * sin(a1)
		var p := [a + n0 * r, a + n1 * r, b + n1 * r, b + n0 * r]
		var n := [n0, n1, n1, n0]
		for id in [0, 2, 1, 0, 3, 2]:
			st.set_normal(n[id])
			st.add_vertex(p[id])


## An I-beam from a to b: flanges `width` wide and `flange` thick, `depth`
## deep along `up` (perpendicular to the beam), a web `web` thick. Hard edges.
static func ibeam_into(st: SurfaceTool, a: Vector3, b: Vector3, up: Vector3, depth := 0.5, width := 0.3, flange := 0.05, web := 0.04) -> void:
	var w := (b - a).normalized()
	var u := (up - w * up.dot(w)).normalized()
	var s := w.cross(u)
	var L := (b - a).length()
	var mid := (a + b) * 0.5
	for part in [[u * (depth * 0.5 - flange * 0.5), width, flange], [-u * (depth * 0.5 - flange * 0.5), width, flange],
			[Vector3.ZERO, web, depth - 2.0 * flange]]:
		box_into(st, mid + part[0], w * L * 0.5, s * part[1] * 0.5, u * part[2] * 0.5)


## A box centred at c with half-axes hx, hy, hz (any orthogonal vectors).
static func box_into(st: SurfaceTool, c: Vector3, hx: Vector3, hy: Vector3, hz: Vector3) -> void:
	for ax in [[hx, hy, hz], [hy, hz, hx], [hz, hx, hy]]:
		for sgn in [1.0, -1.0]:
			var n: Vector3 = ax[0] * sgn
			var f := c + n
			var p := [f - ax[1] - ax[2], f + ax[1] - ax[2], f + ax[1] + ax[2], f - ax[1] + ax[2]]
			var nn := n.normalized()
			tri(st, p[0], p[1], p[2], nn)
			tri(st, p[0], p[2], p[3], nn)
