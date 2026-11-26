@tool
extends "res://venues/venue_part.gd"
## A geodesic dome over the hall (Prism Hall), sunk into the ground: an
## icosahedron, a vertex at the top, each face cut into `frequency`² triangles
## pushed out onto a sphere of `radius` round (0, `centre_y`, 0) in this node's
## frame (the floor's middle). Triangles wholly under the floor are left out.
##
## Rows count down from the top vertex (each vertex's row is its distance from
## the top in edges): every triangle reaching below row `glass_rows` is an
## opaque concrete panel (the walls of the pit), the rest are glass. The ground
## outside lies at the lowest vertex of row `glass_rows` (ground_y()), so no
## glass goes under it and the concrete shows above it only in points.
##
## Every edge is a trussed precast concrete strut: an outer chord in the panes'
## plane, an inner chord `truss_depth` in, and a zigzag web between; a hub at
## each vertex. The glass is one flat see-through tint (two tints by a hash)
## with a toon glare that acts as a reflection (prism_kit.gd glare_mat,
## glare_glass.gdshader: two bars round the sun, sliding over the panes as the
## camera moves, a pane at a time): no blur, no refraction.
##
## The door is in the first glass row, the up-pointing pane whose base lies
## lowest, turned to `door_bearing` (compass degrees: 0 north, -Z; 180 south,
## +Z): a concrete vestibule through it with glass doors, a path out over the
## grass and a landing inside at the sill, where a stair (stair_flight.gd,
## `dome` set to this) starts down. door() gives the sill and the way out.
## The door's pane and the two beside it (sharing its sloped edges) are one
## flat opaque panel (fitted through their corners), their two inner struts
## left out, with a notch cut for the vestibule (_door_panel).
##
## For other parts: rows(r) the vertices of a row (pendant_lights.gd, hung at
## hang_point(), the hub's inner face), apex(),
## ground_y(), radius_at(y).

const Kit = preload("res://venues/prism_kit.gd")

@export var radius := 18.0:
	set(v):
		radius = v
		changed()
@export var frequency := 5:
	set(v):
		frequency = clampi(v, 1, 10)
		changed()
@export var centre_y := 1.0:             # m: the sphere's centre over this node
	set(v):
		centre_y = v
		changed()
@export var glass_rows := 6:             # rows from the top that are glass
	set(v):
		glass_rows = v
		changed()
@export var door_bearing := 180.0:
	set(v):
		door_bearing = v
		changed()
@export_group("Struts")
@export var strut := Vector2(0.2, 0.26):   # m: the outer chord's width, depth
	set(v):
		strut = v
		changed()
@export var truss_depth := 0.5:          # m from the panes to the inner chord (0: plain beams)
	set(v):
		truss_depth = v
		changed()
@export var chord := 0.11:               # m: the inner chord and web's section
	set(v):
		chord = v
		changed()
@export var hub := 0.3:                  # m: the hubs' radius
	set(v):
		hub = v
		changed()
@export var shadows := false:            # the struts, web and hubs cast shadows (off: the sun lights the room whole)
	set(v):
		shadows = v
		changed()
@export var strut_role := "light"
@export var shoes_at := PackedFloat32Array():   # heights (this node's frame) of floors the struts stand through: a mounting shoe at each crossing
	set(v):
		shoes_at = v
		changed()
@export var shoe := Vector3(0.16, 0.2, 0.16)    # m: how far a shoe stands out round the strut each side, its height, along it
@export var shoe_role := "shade"
@export var hub_role := "tint"
@export var panel_role := "tint"
@export var panel_role_b := "paper"     # every other opaque panel (by a hash), a small value step
@export_group("Glass")
@export var glass_role := "haze"
@export var glass_alpha := 0.14
@export var glass_role_b := "tint"
@export var glass_alpha_b := 0.2
@export var glint_alpha := 0.6           # the glare's opacity
@export var glare_window := 0.6         # rad round the sun a pane's reflection must be in to show the glare
@export_group("Door")
@export var door_size := Vector2(1.5, 2.3):   # m: the vestibule's clear width, height
	set(v):
		door_size = v
		changed()
@export var vestibule := Vector2(0.9, 1.7):   # m it reaches in and out of the sill
	set(v):
		vestibule = v
		changed()
@export var landing := Vector2(2.8, 1.6):     # m: the landing inside, width and depth
	set(v):
		landing = v
		changed()
@export var path_length := 12.0
@export var door_role := "paper"
@export var frame_role := "shade"

var _geo := {}       # cached: "p" points (node frame), "row", "tris", "door" [tri index], "yaw"


# ---------------------------------------------------------------- geometry

func _key() -> String:
	return "%s/%s/%s/%s/%s" % [radius, frequency, centre_y, glass_rows, door_bearing]


func _geometry() -> Dictionary:
	if _geo.get("key", "") == _key():
		return _geo
	var phi := (1.0 + sqrt(5.0)) * 0.5
	var iv: Array = [Vector3(-1, phi, 0), Vector3(1, phi, 0), Vector3(-1, -phi, 0), Vector3(1, -phi, 0),
		Vector3(0, -1, phi), Vector3(0, 1, phi), Vector3(0, -1, -phi), Vector3(0, 1, -phi),
		Vector3(phi, 0, -1), Vector3(phi, 0, 1), Vector3(-phi, 0, -1), Vector3(-phi, 0, 1)]
	var faces := [[0, 11, 5], [0, 5, 1], [0, 1, 7], [0, 7, 10], [0, 10, 11], [1, 5, 9], [5, 11, 4], [11, 10, 2],
		[10, 7, 6], [7, 1, 8], [3, 9, 4], [3, 4, 2], [3, 2, 6], [3, 6, 8], [3, 8, 9], [4, 9, 5],
		[2, 4, 11], [6, 2, 10], [8, 6, 7], [9, 8, 1]]
	# turn vertex 0 to the top
	var a: Vector3 = iv[0].normalized()
	var ax := a.cross(Vector3.UP)
	var up_b := Basis(ax.normalized(), a.angle_to(Vector3.UP)) if ax.length() > 1e-6 else Basis()
	var pts: Array = []
	var index := {}
	var tris: Array = []
	var n := frequency
	for f in faces:
		var A: Vector3 = up_b * iv[f[0]].normalized()
		var B: Vector3 = up_b * iv[f[1]].normalized()
		var C: Vector3 = up_b * iv[f[2]].normalized()
		var ids := {}
		for i in n + 1:
			for j in n + 1 - i:
				var p := (A + (B - A) * float(i) / n + (C - A) * float(j) / n).normalized()
				var k := Vector3i(roundi(p.x * 1e5), roundi(p.y * 1e5), roundi(p.z * 1e5))
				if not index.has(k):
					index[k] = pts.size()
					pts.append(p)
				ids[Vector2i(i, j)] = index[k]
		for i in n:
			for j in n - i:
				tris.append([ids[Vector2i(i, j)], ids[Vector2i(i + 1, j)], ids[Vector2i(i, j + 1)]])
				if i + j < n - 1:
					tris.append([ids[Vector2i(i + 1, j)], ids[Vector2i(i + 1, j + 1)], ids[Vector2i(i, j + 1)]])
	# rows: edges from the top vertex
	var adj: Array = []
	adj.resize(pts.size())
	for i in pts.size():
		adj[i] = []
	for t in tris:
		for e in [[t[0], t[1]], [t[1], t[2]], [t[2], t[0]]]:
			if not e[1] in adj[e[0]]:
				adj[e[0]].append(e[1])
				adj[e[1]].append(e[0])
	var top := 0
	for i in pts.size():
		if pts[i].y > pts[top].y:
			top = i
	var row := PackedInt32Array()
	row.resize(pts.size())
	row.fill(-1)
	row[top] = 0
	var queue := [top]
	var qi := 0
	while qi < queue.size():
		var x: int = queue[qi]
		qi += 1
		for y in adj[x]:
			if row[y] < 0:
				row[y] = row[x] + 1
				queue.append(y)
	# the door: an up-pointing pane of the first glass row, its base lowest and level
	var door := -1
	var best := INF
	for ti in tris.size():
		var t: Array = tris[ti]
		var rs := [row[t[0]], row[t[1]], row[t[2]]]
		rs.sort()
		if rs != [glass_rows - 1, glass_rows, glass_rows]:
			continue
		var ys: Array = []
		for id in t:
			if row[id] == glass_rows:
				ys.append(pts[id].y)
		var score: float = maxf(ys[0], ys[1]) * 10.0 + absf(ys[0] - ys[1])
		if score < best - 1e-4:
			best = score
			door = ti
	# turn the dome so the door faces door_bearing
	var yaw := 0.0
	if door >= 0:
		var c: Vector3 = (pts[tris[door][0]] + pts[tris[door][1]] + pts[tris[door][2]]) / 3.0
		var az := atan2(c.x, -c.z)
		yaw = az - deg_to_rad(door_bearing)
	var turn := Basis(Vector3.UP, yaw)     # (positive yaw turns +X toward -Z: compass bearing falls by yaw)
	var out := PackedVector3Array()
	for p in pts:
		out.append(turn * (p as Vector3) * radius + Vector3(0, centre_y, 0))
	_geo = {"key": _key(), "p": out, "row": row, "tris": tris, "door": door}
	return _geo


## Where the ground outside lies (this node's frame): the lowest vertex of the
## first row under the glass.
func ground_y() -> float:
	var g := _geometry()
	var y := INF
	for i in (g["p"] as PackedVector3Array).size():
		if g["row"][i] == glass_rows:
			y = minf(y, g["p"][i].y)
	return y


## The sphere's horizontal radius at height y (this node's frame).
func radius_at(y: float) -> float:
	var dy := y - centre_y
	return sqrt(maxf(radius * radius - dy * dy, 0.0))


func apex() -> Vector3:
	return Vector3(0, centre_y + radius, 0)


## The vertices of row r (this node's frame).
func rows(r: int) -> PackedVector3Array:
	var g := _geometry()
	var out := PackedVector3Array()
	for i in (g["p"] as PackedVector3Array).size():
		if g["row"][i] == r:
			out.append(g["p"][i])
	return out


## The door: {"sill": the middle of its pane's base (this node's frame), "out":
## the horizontal way out, "side": along the sill, "inner": where the landing's
## inner edge is (the stair's top)}. The sill is moved in from the pane's base
## (`shifted`) just far enough that the vestibule's inner end passes the door
## panel at the vestibule's top (the panel leans in there), _door_in().
func door(shifted := true) -> Dictionary:
	var g := _geometry()
	if g["door"] < 0:
		return {}
	var t: Array = g["tris"][g["door"]]
	var base: Array = []
	for id in t:
		if g["row"][id] == glass_rows:
			base.append(g["p"][id])
	var sill: Vector3 = (base[0] + base[1]) * 0.5
	sill.y = maxf(base[0].y, base[1].y)
	var out := Vector3(sill.x, 0, sill.z).normalized()
	var side := Vector3.UP.cross(out)
	if shifted:
		sill -= out * _door_in()
	return {"sill": sill, "out": out, "side": side, "inner": sill - out * landing.y}


## How far in from the pane's base the door sits: enough that the vestibule's
## inner end (`vestibule.x` in) is DOOR_CLEAR past the door panel at the
## vestibule's roof.
const DOOR_CLEAR := 0.3
const DOOR_ROOF := 0.12   # m: the vestibule roof's thickness

func _door_in() -> float:
	var dp := _door_tris(_geometry())
	if (dp["outer"] as Array).is_empty():
		return 0.0
	var d0 := door(false)
	var pl := _door_plane(dp["outer"], d0["out"])
	var c: Vector3 = pl[0]
	var n: Vector3 = pl[1]
	var out: Vector3 = d0["out"]
	var q: Vector3 = d0["sill"] + Vector3.UP * (_door_h() + DOOR_ROOF)
	var t := (c - q).dot(n) / out.dot(n)         # where the panel is at the roof, along the way out
	return maxf(DOOR_CLEAR - vestibule.x - t, 0.0)


## The doorway's clear height: `door_size.y`, or less if the hub over the
## door panel's apex (or the struts' inner chords meeting there) would reach
## down into the vestibule's roof (DOOR_ROOF thick, 4 cm under them).
func _door_h() -> float:
	var g := _geometry()
	var dp := _door_tris(g)
	if (dp["outer"] as Array).is_empty():
		return door_size.y
	var p: PackedVector3Array = g["p"]
	var outer: Array = dp["outer"]
	var apex: Vector3 = outer[3]
	var centre := Vector3(0, centre_y, 0)
	var u := (apex - centre).normalized()
	# the apex's struts: every neighbour in a kept triangle but the door panel's two inner edges
	var aid := -1
	for i in p.size():
		if p[i].is_equal_approx(apex):
			aid = i
	var others: Array = []
	var inner_ends: Array = []
	for e in dp["inner"]:
		inner_ends.append(e.x if e.y == aid else e.y)
	for t in g["tris"]:
		if not aid in t:
			continue
		for id in t:
			if id != aid and not id in inner_ends and not p[id] in others:
				others.append(p[id])
	var low := INF
	var d0 := apex + u * 0.02
	var d1 := apex - u * (maxf(truss_depth, strut.y) + 0.06)
	for r in _hub_ring(apex, u, others):
		low = minf(low, minf((d0 + r).y, (d1 + r).y))
	if truss_depth > 0.0:
		low = minf(low, (apex - u * truss_depth).y - chord)
	var sill_y: Vector3 = door(false)["sill"]
	return minf(door_size.y, low - sill_y.y - DOOR_ROOF - 0.04)


## The door panel's plane through its corners: [a point, the outward normal],
## set in from the struts' outer face as the other panels.
func _door_plane(outer: Array, out: Vector3) -> Array:
	var c := Vector3.ZERO
	for q in outer:
		c += q
	c /= outer.size()
	var bm: Vector3 = (outer[0] + outer[1]) * 0.5
	var tm: Vector3 = (outer[2] + outer[4]) * 0.5
	var n: Vector3 = (outer[1] - outer[0]).cross(tm - bm).normalized()
	if n.dot(out) < 0.0:
		n = -n
	return [c + n * -strut.y * 0.45, n]


# ------------------------------------------------------------------- build

func _make(v: Node) -> void:
	var g := _geometry()
	var p: PackedVector3Array = g["p"]
	var row: PackedInt32Array = g["row"]
	var tris: Array = g["tris"]
	var centre := Vector3(0, centre_y, 0)
	var glass_a := Kit.panes_begin()
	var glass_b := Kit.panes_begin()
	var panel_a := SurfaceTool.new()
	var panel_b := SurfaceTool.new()
	for s in [panel_a, panel_b]:
		s.begin(Mesh.PRIMITIVE_TRIANGLES)
	var edges := {}
	var kept := 0
	var dp := _door_tris(g)
	for ti in tris.size():
		var t: Array = tris[ti]
		var a: Vector3 = p[t[0]]
		var b: Vector3 = p[t[1]]
		var c: Vector3 = p[t[2]]
		if maxf(a.y, maxf(b.y, c.y)) < 0.0:
			continue
		kept += 1
		for e in [[t[0], t[1]], [t[1], t[2]], [t[2], t[0]]]:
			edges[Vector2i(mini(e[0], e[1]), maxi(e[0], e[1]))] = true
		var mid := (a + b + c) / 3.0
		var n := (mid - centre).normalized()
		var hsh := fposmod(sin(float(ti) * 12.9898) * 43758.5453, 1.0)
		var low := maxi(row[t[0]], maxi(row[t[1]], row[t[2]]))
		if ti in dp["tris"]:
			continue
		if low > glass_rows:
			# a concrete panel, set in a little from the struts' outer face, both faces
			var inset := n * -strut.y * 0.45
			var st := panel_a if hsh < 0.5 else panel_b
			VenueMesh.tri(st, a + inset + n * 0.04, b + inset + n * 0.04, c + inset + n * 0.04, n)
			VenueMesh.tri(st, a + inset - n * 0.04, b + inset - n * 0.04, c + inset - n * 0.04, -n)
		else:
			var st := glass_a if hsh < 0.62 else glass_b
			Kit.pane_into(st, [a - n * 0.05, b - n * 0.05, c - n * 0.05], n)
	put_mesh(panel_a.commit(), _toon(v, panel_role, 0.0))
	put_mesh(panel_b.commit(), _toon(v, panel_role_b, 0.0))
	var gm := put_mesh(glass_a.commit(), Kit.glare_mat(v.tone(glass_role), glass_alpha, _sun_world(v), _glare(v), 0, glare_window))
	gm.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	gm = put_mesh(glass_b.commit(), Kit.glare_mat(v.tone(glass_role_b), glass_alpha_b, _sun_world(v), _glare(v), 0, glare_window))
	gm.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	for e in dp["inner"]:
		edges.erase(e)
	_door_panel(v, dp)
	_struts(v, p, edges.keys(), centre)
	_hubs(v, p, edges.keys(), centre)
	_shoes(v, p, edges.keys(), centre)
	_door(v)


## The sun's direction in the world (the glare's source).
func _sun_world(v: Node) -> Vector3:
	return v.sun_dir() if v and v.has_method("sun_dir") else Vector3(0, 0.7, 0.7)


func _glare(v: Node) -> Color:
	var c := Color(1, 1, 1).lerp(v.tone("paper"), 0.3)
	c.a = glint_alpha
	return c


## The door's pane and its two neighbours across its sloped edges: {"tris":
## [indices], "inner": [the two shared edges, Vector2i], "outer": the panel's
## corners in order (base left, base right, then up round the top)}.
func _door_tris(g: Dictionary) -> Dictionary:
	var none := {"tris": [], "inner": [], "outer": []}
	if g["door"] < 0:
		return none
	var tris: Array = g["tris"]
	var row: PackedInt32Array = g["row"]
	var t: Array = tris[g["door"]]
	var apex := -1
	var base: Array = []
	for id in t:
		if row[id] == glass_rows - 1:
			apex = id
		else:
			base.append(id)
	var out := {"tris": [g["door"]], "inner": [], "outer": []}
	var tops := {}
	for b in base:
		out["inner"].append(Vector2i(mini(apex, b), maxi(apex, b)))
		for ti in tris.size():
			if ti == g["door"]:
				continue
			var u: Array = tris[ti]
			if apex in u and b in u:
				out["tris"].append(ti)
				for id in u:
					if id != apex and id != b:
						tops[b] = id
	if tops.size() < 2:
		return none
	var p: PackedVector3Array = g["p"]
	var side: Vector3 = door(false)["side"]
	if (p[base[0]] - p[base[1]]).dot(side) > 0.0:      # base[0] on the left (-side)
		base.reverse()
	out["outer"] = [p[base[0]], p[base[1]], p[tops[base[1]]], p[apex], p[tops[base[0]]]]
	return out


## The door's panel: one flat opaque concrete panel over the three panes, a
## notch cut for the vestibule (its outline carried along the way out onto it).
func _door_panel(v: Node, dp: Dictionary) -> void:
	var outer: Array = dp["outer"]
	if outer.is_empty():
		return
	var d := door()
	var out: Vector3 = d["out"]
	var side: Vector3 = d["side"]
	var sill: Vector3 = d["sill"]
	var pl := _door_plane(outer, out)
	var c: Vector3 = pl[0]
	var n: Vector3 = pl[1]
	var e1 := (side - n * side.dot(n)).normalized()
	var e2 := n.cross(e1)
	if e2.y < 0.0:
		e2 = -e2
	var poly := PackedVector2Array()
	for q in outer:
		var r: Vector3 = q - c
		poly.append(Vector2(r.dot(e1), r.dot(e2)))
	if Geometry2D.is_polygon_clockwise(poly):
		poly.reverse()
	# the vestibule's outline (walls and roof), carried along `out` onto the plane
	var hw := door_size.x * 0.5 + 0.18
	var hole := PackedVector2Array()
	var dh := _door_h()
	for k in [[-hw, -0.6], [hw, -0.6], [hw, dh + DOOR_ROOF], [-hw, dh + DOOR_ROOF]]:
		var q: Vector3 = sill + side * float(k[0]) + Vector3.UP * float(k[1])
		q += out * ((c - q).dot(n) / out.dot(n))
		var r: Vector3 = q - c
		hole.append(Vector2(r.dot(e1), r.dot(e2)))
	if Geometry2D.is_polygon_clockwise(hole):
		hole.reverse()
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for pg: PackedVector2Array in Geometry2D.clip_polygons(poly, hole):     # (the notch is cut from the edge: no holes)
		var ids := Geometry2D.triangulate_polygon(pg)
		for k in range(0, ids.size(), 3):
			var q3: Array = []
			for j in 3:
				var uv: Vector2 = pg[ids[k + j]]
				q3.append(c + e1 * uv.x + e2 * uv.y)
			for f in [1.0, -1.0]:
				var o3: Vector3 = n * 0.04 * f
				VenueMesh.tri(st, q3[0] + o3, q3[1] + o3, q3[2] + o3, n * f)
	put_mesh(st.commit(), _toon(v, panel_role, 0.0))


## Every edge a trussed strut: the outer chord, the inner chord and a zigzag web.
func _struts(v: Node, p: PackedVector3Array, edges: Array, centre: Vector3) -> void:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var web := SurfaceTool.new()
	web.begin(Mesh.PRIMITIVE_TRIANGLES)
	for e in edges:
		var a: Vector3 = p[e.x]
		var b: Vector3 = p[e.y]
		var w := (b - a)
		var L := w.length()
		w /= L
		var mid := (a + b) * 0.5
		var u := (mid - centre).normalized()
		u = (u - w * u.dot(w)).normalized()
		var s := w.cross(u)
		var cut := hub * 0.8 / L
		var a2 := a.lerp(b, cut)
		var b2 := b.lerp(a, cut)
		VenueMesh.box_into(st, (a2 + b2) * 0.5 - u * strut.y * 0.5, w * (L * (1.0 - 2.0 * cut)) * 0.5, s * strut.x * 0.5, u * strut.y * 0.5)
		if truss_depth > 0.0:
			# the inner chord, toward the centre at each end, and the web
			var ia := a - (a - centre).normalized() * truss_depth
			var ib := b - (b - centre).normalized() * truss_depth
			var ia2 := ia.lerp(ib, cut)
			var ib2 := ib.lerp(ia, cut)
			var wi := (ib2 - ia2)
			VenueMesh.box_into(web, (ia2 + ib2) * 0.5, wi * 0.5, s * chord * 0.5, u * chord * 0.5)
			var o_at := func(k: float) -> Vector3: return a2.lerp(b2, k) - u * strut.y
			var i_at := func(k: float) -> Vector3: return ia2.lerp(ib2, k)
			var pts := [o_at.call(0.0), i_at.call(0.25), o_at.call(0.5), i_at.call(0.75), o_at.call(1.0)]
			for k in 4:
				var q0: Vector3 = pts[k]
				var q1: Vector3 = pts[k + 1]
				var d := q1 - q0
				var dn := d.normalized()
				var su := s.cross(dn).normalized()
				VenueMesh.box_into(web, (q0 + q1) * 0.5, d * 0.5, s * chord * 0.4, su * chord * 0.4)
	var mi := put_mesh(st.commit(), _toon(v, strut_role, 0.0), Transform3D.IDENTITY, 0.012, v)
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if shadows else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_soften(mi, v)
	if truss_depth > 0.0:
		mi = put_mesh(web.commit(), _toon(v, strut_role, 0.0), Transform3D.IDENTITY, 0.008, v)
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if shadows else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		_soften(mi, v)


## A hub at each vertex, from the panes in to the inner chord: a prism with a
## face square to each strut meeting there (five-strut vertices pentagons, six
## hexagons), its corners on the bisectors between neighbouring struts, every
## face `hub` from the vertex.
func _hubs(v: Node, p: PackedVector3Array, edges: Array, centre: Vector3) -> void:
	var nb := {}
	for e in edges:
		for k in [[e.x, e.y], [e.y, e.x]]:
			if not nb.has(k[0]):
				nb[k[0]] = []
			nb[k[0]].append(k[1])
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for id in nb.keys():
		var o: Vector3 = p[id]
		var u := (o - centre).normalized()
		var others: Array = []
		for other in nb[id]:
			others.append(p[other])
		var ring := _hub_ring(o, u, others)
		var d0 := o + u * 0.02
		var d1 := o - u * (maxf(truss_depth, strut.y) + 0.06)
		var m := ring.size()
		for k in m:
			var r0: Vector3 = ring[k]
			var r1: Vector3 = ring[(k + 1) % m]
			var sn := (r0 + r1).normalized()
			VenueMesh.tri(st, d0 + r0, d1 + r0, d1 + r1, sn)
			VenueMesh.tri(st, d0 + r0, d1 + r1, d0 + r1, sn)
			VenueMesh.tri(st, d0, d0 + r0, d0 + r1, u)
			VenueMesh.tri(st, d1, d1 + r1, d1 + r0, -u)
	var mi := put_mesh(st.commit(), _toon(v, hub_role, 0.0), Transform3D.IDENTITY, 0.01, v)
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if shadows else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_soften(mi, v)


## A grey mounting shoe where each strut passes down through a floor
## (`shoes_at`): a block on the floor round the whole truss (outer chord to
## inner chord), squared to the strut's run.
func _shoes(v: Node, p: PackedVector3Array, edges: Array, centre: Vector3) -> void:
	if shoes_at.is_empty():
		return
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var depth := maxf(truss_depth, 0.0) + strut.y
	for e in edges:
		var a: Vector3 = p[e.x]
		var b: Vector3 = p[e.y]
		for y in shoes_at:
			if (a.y - y) * (b.y - y) >= 0.0:
				continue
			var k := (y - a.y) / (b.y - a.y)
			var at := a.lerp(b, k)
			var w := (b - a).normalized()
			var u := (at - centre)
			u.y = 0.0
			u = u.normalized()                               # outward, level
			var s := w.cross(at - centre).normalized()
			s.y = 0.0
			s = s.normalized()
			var mid := at - u * depth * 0.5
			var half := Vector3(strut.x * 0.5 + shoe.x, shoe.y * 0.5, depth * 0.5 + shoe.z)
			VenueMesh.box_into(st, Vector3(mid.x, y + shoe.y * 0.5, mid.z), s * half.x, Vector3.UP * half.y, u * half.z)
	var mi := put_mesh(st.commit(), _toon(v, shoe_role, 0.0), Transform3D.IDENTITY, 0.01, v)
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF


## A hub's corners round vertex o (outward u), offsets in its plane: a face
## square to each strut toward `others` (corners on the bisectors), corners
## every 100 degrees at most across a wide gap.
func _hub_ring(o: Vector3, u: Vector3, others: Array) -> Array:
	var x := u.cross(Vector3.UP if absf(u.y) < 0.95 else Vector3.RIGHT).normalized()
	var y := u.cross(x)
	var angs: Array = []
	for q in others:
		var d: Vector3 = q - o
		d -= u * d.dot(u)
		angs.append(atan2(d.dot(y), d.dot(x)))
	angs.sort()
	var ring: Array = []
	if angs.size() < 3:
		# (an edge of the kept panels with fewer struts: a plain hexagon)
		for k in 6:
			var a6 := TAU * k / 6.0
			ring.append((x * cos(a6) + y * sin(a6)) * hub)
	else:
		for k in angs.size():
			var a0: float = angs[k]
			var a1: float = angs[(k + 1) % angs.size()] + (TAU if k == angs.size() - 1 else 0.0)
			# (a wide gap, at the dome's cut edge: corners every 100 degrees or less)
			var nseg := maxi(int(ceil((a1 - a0) / deg_to_rad(100.0) - 1e-3)), 1)
			var step := (a1 - a0) / nseg
			for j in nseg:
				var am := a0 + step * (j + 0.5)
				ring.append((x * cos(am) + y * sin(am)) * (hub / cos(step * 0.5)))
	return ring


## Where a pendant hangs from vertex `o` (this node's frame): the middle of its
## hub's inner face, nudged up into the hub so a cap there doesn't show a gap.
func hang_point(o: Vector3) -> Vector3:
	var u := (o - Vector3(0, centre_y, 0)).normalized()
	return o - u * (maxf(truss_depth, strut.y) + 0.06) + Vector3.UP * 0.05


## The vestibule through the door's pane, its glass doors, the path out and the
## landing inside.
func _door(v: Node) -> void:
	var d := door()
	if d.is_empty():
		return
	var sill: Vector3 = d["sill"]
	var out: Vector3 = d["out"]
	var side: Vector3 = d["side"]
	var b := Basis(side, Vector3.UP, out)       # x along the sill, z out
	var hw := door_size.x * 0.5
	var dh := _door_h()
	var wall := 0.18
	var z0 := -vestibule.x
	var z1 := vestibule.y + _door_in()     # (the outer end stays put as the door moves in)
	var zc := (z0 + z1) * 0.5
	var zl := z1 - z0
	var at := func(x: float, y: float, z: float) -> Vector3: return sill + b * Vector3(x, y, z)
	var xf := func(c: Vector3) -> Transform3D: return Transform3D(b, c)
	# floor, side walls, roof
	put_box(v, Vector3(door_size.x + 2.0 * wall, 0.1, zl), door_role, xf.call(at.call(0, 0.0, zc)), 0.01, 0.0)
	for sx in [-1.0, 1.0]:
		put_box(v, Vector3(wall, dh, zl), door_role, xf.call(at.call(sx * (hw + wall * 0.5), dh * 0.5, zc)), 0.02, 0.012)
	put_box(v, Vector3(door_size.x + 2.0 * wall + 0.3, DOOR_ROOF, zl + 0.3), door_role, xf.call(at.call(0, dh + DOOR_ROOF * 0.5, zc + 0.15)), 0.03, 0.012)
	# glass doors at the outer end: a frame, two leaves, bar handles
	var fz := z1 - 0.12
	var fw := 0.06
	put_box(v, Vector3(door_size.x, fw, fw), frame_role, xf.call(at.call(0, dh - fw * 0.5, fz)), 0.01, 0.0)
	for sx in [-1.0, 0.0, 1.0]:
		put_box(v, Vector3(fw, dh, fw), frame_role, xf.call(at.call(sx * (hw - fw * 0.5), dh * 0.5, fz)), 0.01, 0.0)
		if sx != 0.0:
			put_box(v, Vector3(0.035, 0.9, 0.035), frame_role, xf.call(at.call(sx * 0.14, 1.05, fz - 0.07)), 0.012, 0.0)
	var pane := Kit.panes_begin()
	for sx in [-1.0, 1.0]:      # a pane per leaf
		Kit.pane_into(pane, [at.call(0, 0, fz), at.call(sx * hw, 0, fz), at.call(sx * hw, dh, fz), at.call(0, dh, fz)], out)
	var mi := put_mesh(pane.commit(), Kit.glare_mat(v.tone("shade"), 0.3, _sun_world(v), Color(1, 1, 1, glint_alpha), 0, glare_window))
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	# the path out over the grass
	put_box(v, Vector3(door_size.x + 0.6, 0.1, path_length), door_role, xf.call(at.call(0, 0.0, z1 + path_length * 0.5)), 0.01, 0.0)     # (its top over the grass part's slice)
	# the landing inside: solid down to the floor
	var ly := sill.y
	put_box(v, Vector3(landing.x, ly, landing.y + vestibule.x * 0.0), door_role, xf.call(at.call(0, -ly * 0.5, -landing.y * 0.5)), 0.02, 0.012)


## On a split sun (venue.gd soft_share), a shadow-casting mesh goes on its
## soft layer: its shadows only take away the faint share.
func _soften(mi: GeometryInstance3D, v: Node) -> void:
	if shadows and v and v.has_method("soft_layer") and v.soft_layer() != 0:
		mi.layers = v.soft_layer()
