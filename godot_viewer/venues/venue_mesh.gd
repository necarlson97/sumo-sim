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
