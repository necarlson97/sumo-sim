extends RefCounted
## Shared pieces for Prism Hall's parts (geodesic_dome.gd, prism_mobile.gd,
## aquarium.gd), usable by any venue:
##
##   glass_mat(color, alpha)      flat see-through glass: one crisp tint, unshaded,
##                                both faces, no shadow, no blur or refraction
##   glare_mat(color, alpha, src) glass_mat's tint with a toon glare that acts as a
##                                reflection (glare_glass.gdshader): two bars round
##                                `src` (the sun), sliding over the panes as the
##                                camera moves; build its meshes with pane_into
##   pane_into(st, pts, n)        a flat pane (a triangle or a convex polygon) for
##                                glare_mat, its centre carried in CUSTOM0
##   streaks_into(st, a, b, c)    a fixed cartoon glint on a pane: two parallel stripes
##                                across a triangle, clipped to its edges (fixed in
##                                the world: prefer glare_mat)
##   solid(kind, size, rounding)  a flat-shaded solid (cube, tetra, octa, icosa,
##                                prism, pyramid, crystal), centred, `size` across;
##                                every face its own normal, so the toon light
##                                gives each facet a crisp light or shade;
##                                `rounding` rounds its edges (rounded(): any convex
##                                polyhedron, points and faces)

const VenueMesh = preload("res://venues/venue_mesh.gd")


static func glass_mat(color: Color, alpha: float, priority := 0) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	m.cull_mode = BaseMaterial3D.CULL_DISABLED
	m.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
	m.albedo_color = Color(color.r, color.g, color.b, alpha)
	m.render_priority = priority
	return m


const GlareShader = preload("res://venues/glare_glass.gdshader")


## Glass with the reflected glare (glare_glass.gdshader). `src`: the world
## direction the glare's bars hang round (the sun's, venue.gd sun_dir()).
static func glare_mat(color: Color, alpha: float, src: Vector3, glare := Color(1, 1, 1, 0.45), priority := 0, window := 0.45) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = GlareShader
	m.set_shader_parameter("tint", Color(color.r, color.g, color.b, alpha))
	m.set_shader_parameter("glare", glare)
	m.set_shader_parameter("source", src.normalized())
	m.set_shader_parameter("window", window)
	m.render_priority = priority
	return m


## Start a SurfaceTool for pane_into (its CUSTOM0 format set).
static func panes_begin() -> SurfaceTool:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	st.set_custom_format(0, SurfaceTool.CUSTOM_RGB_FLOAT)
	return st


## A flat convex pane through `pts` (in order), facing `n`, each vertex
## carrying the pane's centre (CUSTOM0) for glare_mat. `st` from panes_begin().
static func pane_into(st: SurfaceTool, pts: Array, n: Vector3) -> void:
	var c := Vector3.ZERO
	for q in pts:
		c += q
	c /= pts.size()
	var cc := Color(c.x, c.y, c.z)
	for k in range(1, pts.size() - 1):
		var a: Vector3 = pts[0]
		var b: Vector3 = pts[k]
		var d: Vector3 = pts[k + 1]
		if (b - a).cross(d - a).dot(n) > 0.0:     # (clockwise, as VenueMesh.tri)
			var t := b
			b = d
			d = t
		for q in [a, b, d]:
			st.set_normal(n)
			st.set_custom(0, cc)
			st.add_vertex(q)


## Two thin stripes across triangle abc (its plane, nudged `lift` along n), at
## shares `at` and `at + gap` of the way along its height from the corner `a`,
## slanted by `slant` (the stripes' direction turned toward a->b). Each stripe
## is cut by the triangle's own edges, so it ends crisply on the frame.
static func streaks_into(st: SurfaceTool, a: Vector3, b: Vector3, c: Vector3, n: Vector3,
		at := 0.3, gap := 0.16, widths := Vector2(0.09, 0.04), slant := 0.35, lift := 0.012) -> void:
	var mid := (b + c) * 0.5
	var h := mid - a                         # from the corner a across to the far edge
	var along := (c - b).normalized().lerp((b - a).normalized(), slant).normalized()
	var off := n.normalized() * lift
	var k := at
	for w: float in [widths.x, widths.y]:
		var p0 := a + h * k
		var p1 := a + h * (k + w / maxf(h.length(), 1e-3))
		var s0 := _chord(a, b, c, p0, along)
		var s1 := _chord(a, b, c, p1, along)
		if s0.size() == 2 and s1.size() == 2:
			VenueMesh.tri(st, s0[0] + off, s0[1] + off, s1[1] + off, n)
			VenueMesh.tri(st, s0[0] + off, s1[1] + off, s1[0] + off, n)
		k += gap


## Where the line through p along `d` crosses triangle abc's edges (2 points, in
## order along d), or [] if it misses.
static func _chord(a: Vector3, b: Vector3, c: Vector3, p: Vector3, d: Vector3) -> Array:
	var hits: Array = []
	var nrm := (b - a).cross(c - a).normalized()
	for e in [[a, b], [b, c], [c, a]]:
		var e0: Vector3 = e[0]
		var ed: Vector3 = e[1] - e0
		# solve p + d s = e0 + ed u in the plane: cross with the normal
		var dn := d.cross(nrm)
		var den := ed.dot(dn)
		if absf(den) < 1e-8:
			continue
		var u := (p - e0).dot(dn) / den
		if u < -1e-4 or u > 1.0 + 1e-4:
			continue
		var q := e0 + ed * u
		hits.append([(q - p).dot(d), q])
	if hits.size() < 2:
		return []
	hits.sort_custom(func(x, y): return x[0] < y[0])
	return [hits[0][1], hits[-1][1]]


# ------------------------------------------------------------------- solids

const PHI := 1.6180339887


## A flat-shaded solid `size` across (its circumscribed sphere's diameter),
## centred on the origin; `rounding` > 0 rounds its edges and corners to that
## share of `size` (rounded()).
static func solid(kind: String, size := 1.0, rounding := 0.0) -> ArrayMesh:
	var v: Array = []
	var f: Array = []
	match kind:
		"cube":
			for x in [-1, 1]:
				for y in [-1, 1]:
					for z in [-1, 1]:
						v.append(Vector3(x, y, z))
			f = [[0, 1, 3, 2], [4, 6, 7, 5], [0, 4, 5, 1], [2, 3, 7, 6], [0, 2, 6, 4], [1, 5, 7, 3]]
		"tetra":
			v = [Vector3(1, 1, 1), Vector3(1, -1, -1), Vector3(-1, 1, -1), Vector3(-1, -1, 1)]
			f = [[0, 1, 2], [0, 3, 1], [0, 2, 3], [1, 3, 2]]
		"octa":
			v = [Vector3(1, 0, 0), Vector3(-1, 0, 0), Vector3(0, 1, 0), Vector3(0, -1, 0), Vector3(0, 0, 1), Vector3(0, 0, -1)]
			f = [[0, 2, 4], [0, 4, 3], [0, 3, 5], [0, 5, 2], [1, 4, 2], [1, 3, 4], [1, 5, 3], [1, 2, 5]]
		"icosa":
			v = [Vector3(-1, PHI, 0), Vector3(1, PHI, 0), Vector3(-1, -PHI, 0), Vector3(1, -PHI, 0),
				Vector3(0, -1, PHI), Vector3(0, 1, PHI), Vector3(0, -1, -PHI), Vector3(0, 1, -PHI),
				Vector3(PHI, 0, -1), Vector3(PHI, 0, 1), Vector3(-PHI, 0, -1), Vector3(-PHI, 0, 1)]
			f = [[0, 11, 5], [0, 5, 1], [0, 1, 7], [0, 7, 10], [0, 10, 11], [1, 5, 9], [5, 11, 4], [11, 10, 2],
				[10, 7, 6], [7, 1, 8], [3, 9, 4], [3, 4, 2], [3, 2, 6], [3, 6, 8], [3, 8, 9], [4, 9, 5],
				[2, 4, 11], [6, 2, 10], [8, 6, 7], [9, 8, 1]]
		"prism":        # a triangular prism, its axis along X
			for x in [-1.0, 1.0]:
				for k in 3:
					var a := TAU * k / 3.0
					v.append(Vector3(x * 0.9, cos(a), sin(a)))
			f = [[0, 1, 2], [3, 5, 4], [0, 3, 4, 1], [1, 4, 5, 2], [2, 5, 3, 0]]
		"pyramid":      # square base, apex up
			v = [Vector3(-1, -0.7, -1), Vector3(1, -0.7, -1), Vector3(1, -0.7, 1), Vector3(-1, -0.7, 1), Vector3(0, 1.1, 0)]
			f = [[0, 1, 2, 3], [0, 4, 1], [1, 4, 2], [2, 4, 3], [3, 4, 0]]
		"crystal":      # a hexagonal column with a pointed top, base at y = -1
			for k in 6:
				var a := TAU * k / 6.0
				v.append(Vector3(cos(a) * 0.32, -1.0, sin(a) * 0.32))
			for k in 6:
				var a := TAU * k / 6.0
				v.append(Vector3(cos(a) * 0.32, 0.55, sin(a) * 0.32))
			v.append(Vector3(0, 1.0, 0))
			f = [[0, 1, 2, 3, 4, 5]]
			for k in 6:
				var k1 := (k + 1) % 6
				f.append([k, k + 6, k1 + 6, k1])
				f.append([k + 6, 12, k1 + 6])
		_:
			push_warning("prism_kit: no solid %s" % kind)
			return ArrayMesh.new()
	var r := 0.0
	for p in v:
		r = maxf(r, (p as Vector3).length())
	var k := size * 0.5 / r
	var pts: Array = []
	for p in v:
		pts.append(p * k)
	if rounding > 0.0:
		return rounded(pts, f, rounding * size)
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for face in f:
		var fp: Array = []
		var c := Vector3.ZERO
		for id in face:
			fp.append(pts[id])
			c += pts[id]
		c /= face.size()
		var n := ((fp[1] - fp[0]) as Vector3).cross(fp[2] - fp[0]).normalized()
		if n.dot(c) < 0.0:
			n = -n
		for j in range(1, fp.size() - 1):
			VenueMesh.tri(st, fp[0], fp[j], fp[j + 1], n)
	return st.commit()


## A convex polyhedron (points `v`, faces `f` as index lists, any winding)
## with every edge and corner rounded to radius `r`: the polyhedron shrunk
## toward its middle so its reach stays the same, then swept by a ball of r
## (flat faces moved out along their normals, a cylinder strip along each
## edge, a ball patch at each corner). Smooth normals on the rounding, so the
## toon light gives each rounded edge a crisp band.
static func rounded(v: Array, f: Array, r: float, edge_segs := 3, corner_segs := 3) -> ArrayMesh:
	var mid := Vector3.ZERO
	for p in v:
		mid += p
	mid /= v.size()
	var reach := 0.0
	for p in v:
		reach = maxf(reach, ((p as Vector3) - mid).length())
	r = minf(r, reach * 0.45)
	var s := (reach - r) / reach
	var q: Array = []
	for p in v:
		q.append(mid + ((p as Vector3) - mid) * s)
	# face normals (outward), the faces round each corner, the faces each side of each edge
	var fn: Array = []
	var at_corner := {}
	var by_edge := {}
	for fi in f.size():
		var face: Array = f[fi]
		var c := Vector3.ZERO
		for id in face:
			c += q[id]
		c /= face.size()
		var n := ((q[face[1]] - q[face[0]]) as Vector3).cross(q[face[2]] - q[face[0]]).normalized()
		if n.dot(c - mid) < 0.0:
			n = -n
		fn.append(n)
		for j in face.size():
			var a: int = face[j]
			var b: int = face[(j + 1) % face.size()]
			if not at_corner.has(a):
				at_corner[a] = []
			at_corner[a].append(fi)
			var key := Vector2i(mini(a, b), maxi(a, b))
			if not by_edge.has(key):
				by_edge[key] = []
			by_edge[key].append(fi)
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	# faces
	for fi in f.size():
		var face: Array = f[fi]
		var off: Vector3 = fn[fi] * r
		for j in range(1, face.size() - 1):
			_tri_n(st, [q[face[0]] + off, q[face[j]] + off, q[face[j + 1]] + off], [fn[fi], fn[fi], fn[fi]])
	# edges
	for key in by_edge.keys():
		var fs: Array = by_edge[key]
		if fs.size() != 2:
			continue
		var a: Vector3 = q[key.x]
		var b: Vector3 = q[key.y]
		var n1: Vector3 = fn[fs[0]]
		var n2: Vector3 = fn[fs[1]]
		for j in edge_segs:
			var m0 := n1.lerp(n2, float(j) / edge_segs).normalized()
			var m1 := n1.lerp(n2, float(j + 1) / edge_segs).normalized()
			_tri_n(st, [a + m0 * r, b + m0 * r, b + m1 * r], [m0, m0, m1])
			_tri_n(st, [a + m0 * r, b + m1 * r, a + m1 * r], [m0, m1, m1])
	# corners: the faces round each, in order about its outward direction, a
	# subdivided ball triangle (middle, n_i, n_i+1) per pair
	for id in at_corner.keys():
		var fs: Array = at_corner[id]
		var axis := Vector3.ZERO
		for fi in fs:
			axis += fn[fi]
		axis = axis.normalized()
		var bx := axis.cross(Vector3.UP if absf(axis.y) < 0.9 else Vector3.RIGHT).normalized()
		var by := axis.cross(bx)
		fs.sort_custom(func(x, y): return atan2((fn[x] as Vector3).dot(by), (fn[x] as Vector3).dot(bx)) < atan2((fn[y] as Vector3).dot(by), (fn[y] as Vector3).dot(bx)))
		var o: Vector3 = q[id]
		for j in fs.size():
			var na: Vector3 = fn[fs[j]]
			var nb: Vector3 = fn[fs[(j + 1) % fs.size()]]
			var m := corner_segs
			var grid := func(i: int, l: int) -> Vector3:      # i along axis->na, l toward nb
				return (axis * float(m - i - l) + na * float(i) + nb * float(l)).normalized()
			for i in m:
				for l in m - i:
					var d0: Vector3 = grid.call(i, l)
					var d1: Vector3 = grid.call(i + 1, l)
					var d2: Vector3 = grid.call(i, l + 1)
					_tri_n(st, [o + d0 * r, o + d1 * r, o + d2 * r], [d0, d1, d2])
					if i + l < m - 1:
						var d3: Vector3 = grid.call(i + 1, l + 1)
						_tri_n(st, [o + d1 * r, o + d3 * r, o + d2 * r], [d1, d3, d2])
	return st.commit()


## A triangle with its own normal per vertex, wound to face their average
## (clockwise, as VenueMesh.tri).
static func _tri_n(st: SurfaceTool, p: Array, n: Array) -> void:
	var avg: Vector3 = n[0] + n[1] + n[2]
	var order := [0, 1, 2]
	if ((p[1] - p[0]) as Vector3).cross(p[2] - p[0]).dot(avg) > 0.0:
		order = [0, 2, 1]
	for i in order:
		st.set_normal(n[i])
		st.add_vertex(p[i])


## Rough mass of a solid `size` across (its volume, density 1), for balancing.
static func volume(kind: String, size: float) -> float:
	var r := size * 0.5
	match kind:
		"cube":
			return pow(2.0 * r / sqrt(3.0), 3.0)
		"tetra":
			return 0.513 * r * r * r
		"octa":
			return 1.333 * r * r * r
		"icosa":
			return 2.536 * r * r * r
		"prism":
			return 1.2 * r * r * r
		"pyramid":
			return 1.0 * r * r * r
	return r * r * r
