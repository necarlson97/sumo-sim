@tool
extends "res://venues/venue_part.gd"
## A mountain's summit round the dohyo (Cyclone Hall): a flat plateau of
## gravel at the floor's height (the dohyo floor's own clay shader, dohyo.gdshader
## as a floor, in the `gravel` roles: grit and pebbles, the mound's spill round
## its foot) under a plush slab of snow `thick` (4 cm) deep, cut away along the
## paths and round the mound (`clear_half`), the cut edge a rounded lip; and the
## mountain: a fluted rock pillar falling sheer from the plateau's edge and
## flaring out lower down, with one ridge (the hikers' way up, where the south
## path leaves) bending down from it, all flat-shaded facets, snow where they
## face up, down `depth` m to the sea of cloud (summit_sky.gd: the far_islands summit
## scan's depth), where the surface is cut along a wobbly line so it sinks into
## the sky's cloud behind it. Snow is snow.gdshader (glints, drifts).
##
## Put it at the floor's height (venue.gd floor_y()) with the venue's
## `floor_hidden` on: it is the floor (and the camera's floor collider).

const SnowShader = preload("res://venues/snow.gdshader")
const DohyoShape = preload("res://dohyo_shape.gd")

@export var radius := 21.0:                     # m: the plateau's mean radius
	set(v):
		radius = v
		changed()
## [cos multiple, amplitude m, phase rad] lobes on the plateau's edge
@export var lobes := [Vector3(2, 2.0, 0.6), Vector3(3, 1.4, 2.1), Vector3(5, 0.7, 4.0)]:
	set(v):
		lobes = v
		changed()
## [bearing degrees, extra m, half-width degrees]: bulges for what stands there
@export var bulges := [Vector3(0, 4.0, 24.0), Vector3(180, 3.0, 18.0)]:
	set(v):
		bulges = v
		changed()
@export var thick := 0.04:                      # m of snow
	set(v):
		thick = v
		changed()
@export var lip := 0.03:                        # m: the cut edge's rounding
	set(v):
		lip = v
		changed()
@export var clear_half := 5.6:                  # m: the gravel square round the mound
	set(v):
		clear_half = v
		changed()
@export var clear_round := 1.4:
	set(v):
		clear_round = v
		changed()
@export var path_width := 1.7:
	set(v):
		path_width = v
		changed()
## footprints cleared too (x, z of the middle, half sides; this part's frame):
## the buildings' bases plus a margin, the snow's edge round them as the paths'
@export var clear_rects: Array = []:
	set(v):
		clear_rects = v
		changed()
## the snow's cut edge: Voronoi cells this big, their sites jittered this share,
## the outline nudged in or out up to `edge_noise` m by noise this coarse
@export var edge_cell := 0.42:
	set(v):
		edge_cell = v
		changed()
@export var edge_jitter := 0.85:
	set(v):
		edge_jitter = v
		changed()
@export var edge_noise := 0.35:
	set(v):
		edge_noise = v
		changed()
@export var edge_noise_scale := 1.6:
	set(v):
		edge_noise_scale = v
		changed()
## paths cut in the snow (x, z polylines); one running off the plateau's edge
@export var paths: Array = [
	PackedVector2Array([Vector2(0, 0), Vector2(0, 14.0), Vector2(1.6, 19.0), Vector2(4.0, 30.0)]),
	PackedVector2Array([Vector2(0, 0), Vector2(9.0, 0)]),
	PackedVector2Array([Vector2(0, 0), Vector2(-9.0, 0)]),
	PackedVector2Array([Vector2(0, 0), Vector2(0, -13.0)]),
]:
	set(v):
		paths = v
		changed()
@export_group("Mountain")
@export var depth := 2000.0:                    # m the mountain goes down (cloud_layer.gd hides all but its top)
	set(v):
		depth = v
		changed()
## the pillar: sheer under the plateau's edge, flaring out lower down: at a share
## u of the way down to the cloud its walls stand `flare` x depth x u^`flare_power`
## out from the edge
@export var flare := 0.22:
	set(v):
		flare = v
		changed()
@export var flare_power := 2.6:
	set(v):
		flare_power = v
		changed()
## vertical fluting: `columns` round the pillar, each standing out up to
## x + y * (m down) m
@export var columns := 72:
	set(v):
		columns = v
		changed()
@export var fluting := Vector2(1.2, 0.04):
	set(v):
		fluting = v
		changed()
## the ridge the hikers came up: leaving the plateau at `ridge_bearing` (degrees,
## heading `ridge_heading`), `ridge_length` m long, bending by `ridge_bend` rad
## (an S), down to under the cloud; its crest `ridge_crest` m wide (top .. foot
## of the ridge), its flanks out `ridge_flank` m per m down
@export var ridge_bearing := 172.0:
	set(v):
		ridge_bearing = v
		changed()
@export var ridge_heading := 168.0:
	set(v):
		ridge_heading = v
		changed()
@export var ridge_length := 3400.0:
	set(v):
		ridge_length = v
		changed()
@export var ridge_bend := 0.55:
	set(v):
		ridge_bend = v
		changed()
@export var ridge_crest := Vector2(3.0, 16.0):
	set(v):
		ridge_crest = v
		changed()
@export var ridge_steepen := 2.0:               # the crest drops ~ u^this: gentle at first
	set(v):
		ridge_steepen = v
		changed()
@export var ridge_flank := 0.5:
	set(v):
		ridge_flank = v
		changed()
@export var jitter := 0.25:                     # how much the facets wander
	set(v):
		jitter = v
		changed()
@export var seed := 3:
	set(v):
		seed = v
		changed()
@export_group("Look")
@export var glint := 1.0
@export var gravel_role := "gravel"
@export var gravel_dark_role := "gravel_dark"

var _snow_mat: ShaderMaterial


func _depth(_v: Node) -> float:
	return depth


## The plateau's edge radius at compass bearing `az` (radians; 0 north, -Z).
func edge_r(az: float) -> float:
	var r := radius
	for l in lobes:
		r += l.y * cos(l.x * az + l.z)
	for b in bulges:
		var d := absf(wrapf(az - deg_to_rad(b.x), -PI, PI))
		var w := deg_to_rad(b.z)
		if d < w:
			r += b.y * (0.5 + 0.5 * cos(PI * d / w))
	return r


static func _dir(az: float) -> Vector2:
	return Vector2(sin(az), -cos(az))


func plateau(n := 180) -> PackedVector2Array:
	var p := PackedVector2Array()
	for i in n:
		var az := TAU * i / n
		p.append(_dir(az) * edge_r(az))
	if Geometry2D.is_polygon_clockwise(p):
		p.reverse()
	return p


## The gravel cleared of snow (mound square and paths) grown by `grow` m, merged.
func cleared(grow := 0.0) -> Array:
	var s := clear_half - clear_round
	var sq := PackedVector2Array([Vector2(-s, -s), Vector2(s, -s), Vector2(s, s), Vector2(-s, s)])
	var polys: Array = Geometry2D.offset_polygon(sq, clear_round + grow, Geometry2D.JOIN_ROUND)
	for pl in paths:
		for q in Geometry2D.offset_polyline(pl, path_width * 0.5 + grow, Geometry2D.JOIN_ROUND, Geometry2D.END_ROUND):
			polys.append(q)
	for r in clear_rects:
		var c := Vector2(r.x, r.y)
		var hh := Vector2(r.z, r.w) + Vector2(grow, grow)
		polys.append(PackedVector2Array([c - hh, c + Vector2(hh.x, -hh.y), c + hh, c + Vector2(-hh.x, hh.y)]))
	var merged: Array = [polys[0]]
	for i in range(1, polys.size()):
		var next: Array = []
		var cur: PackedVector2Array = polys[i]
		for m in merged:
			var u := Geometry2D.merge_polygons(m, cur)
			if u.size() == 1:
				cur = u[0]
			else:
				next.append(m)
		next.append(cur)
		merged = next
	return merged


## Signed distance (m) from (x, z) to the cleared gravel's smooth outline (< 0 on it).
func clear_sdf(p: Vector2) -> float:
	var q := p.abs() - Vector2.ONE * (clear_half - clear_round)
	var d := Vector2(maxf(q.x, 0.0), maxf(q.y, 0.0)).length() + minf(maxf(q.x, q.y), 0.0) - clear_round
	for pl in paths:
		for i in pl.size() - 1:
			var c := Geometry2D.get_closest_point_to_segment(p, pl[i], pl[i + 1])
			d = minf(d, p.distance_to(c) - path_width * 0.5)
	for r in clear_rects:
		var q2 := (p - Vector2(r.x, r.y)).abs() - Vector2(r.z, r.w)
		d = minf(d, Vector2(maxf(q2.x, 0.0), maxf(q2.y, 0.0)).length() + minf(maxf(q2.x, q2.y), 0.0))
	return d


## Whether a point (x, z) lies on the gravel (cleared, edge cells and all), for other parts.
func on_path(xz: Vector2) -> bool:
	return clear_sdf(xz) < edge_noise


func _h(i: int, j: int, k: float) -> float:
	return fposmod(sin(i * 127.1 + j * 311.7 + k * 74.7 + seed * 7.3) * 43758.5453, 1.0)


## Low-detail value noise (-1..1) at p, cells `edge_noise_scale` m.
func _noise(p: Vector2) -> float:
	var g := p / edge_noise_scale
	var i := Vector2i(floori(g.x), floori(g.y))
	var f := g - Vector2(i)
	f = f * f * (Vector2(3, 3) - 2.0 * f)
	var a := lerpf(_h(i.x, i.y, 9.0), _h(i.x + 1, i.y, 9.0), f.x)
	var b := lerpf(_h(i.x, i.y + 1, 9.0), _h(i.x + 1, i.y + 1, 9.0), f.x)
	return lerpf(a, b, f.y) * 2.0 - 1.0


## The jittered site of grid cell (i, j).
func _site(i: int, j: int) -> Vector2:
	return (Vector2(i, j) + Vector2(0.5, 0.5) + (Vector2(_h(i, j, 1.0), _h(i, j, 2.0)) - Vector2(0.5, 0.5)) * edge_jitter) * edge_cell


## `poly` ([[point, tag of the edge from it], ...]) cut to the side of the line
## through `m` against `n`; the new edge along the line gets `tag`.
static func _clip_tagged(poly: Array, m: Vector2, n: Vector2, tag) -> Array:
	var out: Array = []
	var k := poly.size()
	for i in k:
		var a: Vector2 = poly[i][0]
		var b: Vector2 = poly[(i + 1) % k][0]
		var da := (a - m).dot(n)
		var db := (b - m).dot(n)
		if da <= 0.0:
			out.append(poly[i])
			if db > 0.0:
				out.append([a.lerp(b, da / (da - db)), tag])
		elif db <= 0.0:
			out.append([a.lerp(b, da / (da - db)), poly[i][1]])
	return out


## The snow along the cleared gravel's edge, cell by cell: a Voronoi of
## jittered sites `edge_cell` apart over a band round the outline; a cell is
## gravel when its site's distance to the smooth outline, nudged by low-detail
## noise (`edge_noise`), is < 0 (moss.gd's whole-cell rule). The snow cells'
## tops go in `st`, and on every edge a snow cell shares with a gravel one the
## plush lip, its normals averaged where edges meet. So the edge is straight
## lines, organic in its course.
func _edge_cells(st: SurfaceTool, P: PackedVector2Array, top: float, fy: float, band: float) -> void:
	var lo := Vector2(1e9, 1e9)
	var hi := -lo
	for c in cleared(band):
		for q in c:
			lo = lo.min(q)
			hi = hi.max(q)
	var i0 := floori(lo.x / edge_cell) - 1
	var j0 := floori(lo.y / edge_cell) - 1
	var i1 := floori(hi.x / edge_cell) + 1
	var j1 := floori(hi.y / edge_cell) + 1
	var state := {}          # Vector2i -> true (gravel) / false (snow), for the cells near the outline
	var reach := band + 2.0 * edge_cell
	for i in range(i0, i1 + 1):
		for j in range(j0, j1 + 1):
			var sp := _site(i, j)
			var d := clear_sdf(sp)
			if d < reach:
				state[Vector2i(i, j)] = d + edge_noise * _noise(sp) < 0.0
	var walls: Array = []     # [a, b, outward normal]
	for key in state:
		if state[key]:
			continue
		var sp := _site(key.x, key.y)
		var h := edge_cell * 2.0
		var poly: Array = [[sp + Vector2(-h, -h), null], [sp + Vector2(h, -h), null], [sp + Vector2(h, h), null], [sp + Vector2(-h, h), null]]
		for di in range(-2, 3):
			for dj in range(-2, 3):
				if di == 0 and dj == 0:
					continue
				var nk := Vector2i(key.x + di, key.y + dj)
				var o := _site(nk.x, nk.y)
				poly = _clip_tagged(poly, (sp + o) * 0.5, o - sp, nk)
		var pts := PackedVector2Array()
		var inside := true
		for e in poly:
			pts.append(e[0])
			if not Geometry2D.is_point_in_polygon(e[0], P):
				inside = false
		if not inside:
			# at the plateau's edge (the path off it): just the top, cut to the plateau
			for r in Geometry2D.intersect_polygons(pts, P):
				if not Geometry2D.is_polygon_clockwise(r):
					_flat_poly(st, r, top)
			continue
		_flat_poly(st, pts, top)
		for k in poly.size():
			var nk = poly[k][1]
			if nk != null and state.get(nk, false):
				var a: Vector2 = poly[k][0]
				var b: Vector2 = poly[(k + 1) % poly.size()][0]
				walls.append([a, b, (_site(nk.x, nk.y) - sp).normalized()])
	# vertex normals: the walls meeting at a corner share it
	var sums := {}
	for w in walls:
		for q in [w[0], w[1]]:
			var kq := Vector2i(roundi(q.x * 400.0), roundi(q.y * 400.0))
			sums[kq] = sums.get(kq, Vector2.ZERO) + (w[2] as Vector2)
	var prof := []
	var steps := 4
	for k in steps + 1:
		var an := PI * 0.5 * k / steps
		prof.append([lip * sin(an), lip * (1.0 - cos(an)), Vector2(sin(an), cos(an))])
	prof.append([lip, top - fy, Vector2(1, 0)])
	for w in walls:
		var ends := []
		for q in [w[0], w[1]]:
			var kq := Vector2i(roundi(q.x * 400.0), roundi(q.y * 400.0))
			var o: Vector2 = sums[kq]
			ends.append([q, o.normalized() if o.length() > 1e-4 else w[2]])
		for k in prof.size() - 1:
			var qd := []
			for e in [[0, k], [1, k], [1, k + 1], [0, k + 1]]:
				var p0: Vector2 = ends[e[0]][0]
				var o: Vector2 = ends[e[0]][1]
				var pr: Array = prof[e[1]]
				var nn: Vector2 = pr[2]
				qd.append([Vector3(p0.x + o.x * pr[0], top - pr[1], p0.y + o.y * pr[0]), Vector3(o.x * nn.x, nn.y, o.y * nn.x).normalized()])
			var face: Vector3 = (qd[1][0] - qd[0][0]).cross(qd[3][0] - qd[0][0])
			var order := [0, 1, 2, 0, 2, 3]
			if face.dot(qd[0][1]) > 0.0:
				order = [0, 2, 1, 0, 3, 2]
			for oi in order:
				st.set_normal(qd[oi][1])
				st.add_vertex(qd[oi][0])


func _make(v: Node) -> void:
	var fy := 0.0          # (this node sits at the floor)
	var top := fy + thick
	var P := plateau()
	# snow: the plateau less the band round the gravel, then the band cell by cell
	var band := edge_noise + edge_cell
	var cl := cleared(band)
	var snow: Array = [P]
	for c in cl:
		var next: Array = []
		for s in snow:
			for r in Geometry2D.clip_polygons(s, c):
				if not Geometry2D.is_polygon_clockwise(r):
					next.append(r)
		snow = next
	_snow_mat = _snow(v)
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for s in snow:
		_flat_poly(st, s, top)
	_edge_cells(st, P, top, fy, band)
	var snow_mi := put_mesh(st.commit(), _snow_mat)
	snow_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	# gravel: the whole plateau at the floor
	var gs := SurfaceTool.new()
	gs.begin(Mesh.PRIMITIVE_TRIANGLES)
	_flat_poly(gs, P, fy)
	var gr := put_mesh(gs.commit(), _gravel(v))
	gr.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	# the mountain
	var mi := put_mesh(_mountain(P, top, _depth(v)), _snow_mat)
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.extra_cull_margin = 50.0
	collide(CameraCollide.floor_shape(fy))     # (in this part's frame: it sits at the floor)


func _snow(v: Node) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = SnowShader
	if v:
		m.set_shader_parameter("snow", v.tone("snow"))
		m.set_shader_parameter("snow_shade", v.tone("snow_shade"))
		m.set_shader_parameter("rock", v.tone("rock"))
		m.set_shader_parameter("rock_shade", v.tone("rock_shade"))
		glints(m, v)
		var w: Vector2 = v.wind
		if w.length() > 0.01:
			m.set_shader_parameter("drift_dir", w.normalized())
	m.set_shader_parameter("glint", glint)
	# (no cloud cut: cloud_layer.gd's real layer covers the mountain)
	return m


func _gravel(v: Node) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = load("res://dohyo.gdshader")
	m.set_shader_parameter("is_floor", true)
	m.set_shader_parameter("ring_radius", 2.275)
	m.set_shader_parameter("base_half", DohyoShape.value("clay_base_half"))
	m.set_shader_parameter("fade", Vector2(1e5, 2e5))
	if v:
		m.set_shader_parameter("clay", v.tone(gravel_role))
		m.set_shader_parameter("clay_dark", v.tone(gravel_dark_role))
		m.set_shader_parameter("shade", v.tone("snow_shade") / v.tone("snow"))
	m.set_shader_parameter("pebble_density", 0.2)
	m.set_shader_parameter("pebble_contrast", 0.11)
	return m


## A flat polygon (x, z) at height y, facing up.
func _flat_poly(st: SurfaceTool, poly: PackedVector2Array, y: float) -> void:
	var idx := Geometry2D.triangulate_polygon(poly)
	for i in range(0, idx.size(), 3):
		var a := poly[idx[i]]
		var b := poly[idx[i + 1]]
		var c := poly[idx[i + 2]]
		var tri := [Vector3(a.x, y, a.y), Vector3(b.x, y, b.y), Vector3(c.x, y, c.y)]
		if (tri[1] - tri[0]).cross(tri[2] - tri[0]).y > 0.0:     # (clockwise from above: Godot's front)
			tri = [tri[0], tri[2], tri[1]]
		for p in tri:
			st.set_normal(Vector3.UP)
			st.add_vertex(p)


## The mountain under the plateau's edge `P` (at height `top`): the pillar and
## the ridge, faceted, down past `drop_to` (the cloud cuts them there).
func _mountain(P: PackedVector2Array, top: float, drop_to: float) -> ArrayMesh:
	var rng := RandomNumberGenerator.new()
	rng.seed = seed
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var D := drop_to + 300.0
	# the pillar: rings down its walls, closer together near the top
	var downs := PackedFloat32Array([0.0, 0.4])
	var d := 2.0
	while d < D:
		downs.append(d)
		d = d * 1.45 + 3.0
	downs.append(D)
	var n := maxi(columns, 12)
	var col := PackedFloat32Array()
	for i in n:
		col.append(rng.randf())
	var grid := []
	var last_out := PackedFloat32Array()
	last_out.resize(n)
	for ri in downs.size():
		var dn := downs[ri]
		var u := dn / drop_to
		var row := []
		for i in n:
			var az := TAU * i / n
			var e := edge_r(az)
			var out := flare * drop_to * pow(u, flare_power)
			if ri > 0:
				out += 0.3 + col[i] * minf(dn * 0.4, fluting.x + fluting.y * dn) + jitter * rng.randf() * (1.0 + dn * 0.01)
				# only ever out going down: never in and out again
				out = maxf(out, last_out[i] + 0.02 * (dn - downs[ri - 1]))
			last_out[i] = out
			var y := top - dn
			var xz := _dir(az) * (e + out)
			row.append(Vector3(xz.x, y, xz.y))
		grid.append(row)
	for ri in downs.size() - 1:
		for i in n:
			var j := (i + 1) % n
			var a: Vector3 = grid[ri][i]
			var b: Vector3 = grid[ri][j]
			var c: Vector3 = grid[ri + 1][j]
			var e: Vector3 = grid[ri + 1][i]
			var hint := Vector3(a.x + c.x, 0.0, a.z + c.z)
			_tri_out(st, a, b, c, hint)
			_tri_out(st, a, c, e, hint)
	_ridge(st, rng, top, drop_to)
	return st.commit()


## The south ridge: a fin along a bending crest, sections across it from the
## foot of one flank over the crest to the other's foot.
func _ridge(st: SurfaceTool, rng: RandomNumberGenerator, top: float, drop_to: float) -> void:
	if ridge_length <= 0.0:
		return
	var az := deg_to_rad(ridge_bearing)
	var at := _dir(az) * (edge_r(az) - 3.0)
	var h0 := deg_to_rad(ridge_heading)
	var N := 70
	var foot := top - drop_to - 300.0
	var secs := []
	var prev_u := 0.0
	for k in N + 1:
		var u := pow(float(k) / N, 1.5)
		if k > 0:
			var um := (u + prev_u) * 0.5
			var hd := h0 + ridge_bend * sin(um * PI * 1.6)
			at += _dir(hd) * (u - prev_u) * ridge_length
		prev_u = u
		var hd2 := h0 + ridge_bend * sin(u * PI * 1.6)
		var side := Vector2(-_dir(hd2).y, _dir(hd2).x)
		# the crest: a gentle saddle off the plateau (gentler than the eye's line
		# from the ring, so it shows from there), steepening (with steps)
		var drop := (drop_to + 200.0) * (0.02 * u + 0.98 * pow(u, ridge_steepen))
		if k > 0 and k < N:
			drop += jitter * rng.randf_range(-1.0, 1.0) * minf(drop * 0.03, 15.0)
		var cy := top - thick - 0.02 - drop     # (just under the plateau's gravel, where they overlap)
		var cw := lerpf(ridge_crest.x, ridge_crest.y, u) * 0.5 * (1.0 + (jitter * rng.randf_range(-0.6, 0.6) if k > 0 else 0.0))
		var below := maxf(cy - foot, 1.0)
		# across, from the left foot over the crest to the right foot
		var pts := []
		var shares := [1.0, 0.62, 0.32, 0.12, 0.0]
		for sgn in [-1.0, 1.0]:
			var lst := []
			for f in shares:
				var dy: float = below * f
				var off: float = cw + (1.2 if f > 0.0 else 0.0) + ridge_flank * dy
				if f > 0.0 and f < 1.0:
					off += jitter * rng.randf_range(-1.0, 1.0) * dy * 0.15
					dy += jitter * rng.randf_range(-1.0, 1.0) * dy * 0.08
				if f == 0.0:
					dy = 0.0
				elif f < 0.2:
					dy = minf(dy, 1.5 + dy * 0.02)
					off = cw + 2.0 + dy * 0.6
				var xz: Vector2 = at + side * sgn * off
				lst.append(Vector3(xz.x, cy - dy, xz.y))
			if sgn > 0.0:
				lst.reverse()
			pts.append_array(lst)
		# (left foot .. left crest, right crest .. right foot)
		secs.append(pts)
	for k in N:
		var A: Array = secs[k]
		var B: Array = secs[k + 1]
		for m in A.size() - 1:
			var a: Vector3 = A[m]
			var b: Vector3 = A[m + 1]
			var c: Vector3 = B[m + 1]
			var e: Vector3 = B[m]
			var mid: Vector3 = (A[4] + A[5]) * 0.5
			var hint := (a + c) * 0.5 - mid
			hint.y = maxf(hint.y, 0.0) + 2.0
			_tri_out(st, a, b, c, hint)
			_tri_out(st, a, c, e, hint)


## A flat-shaded triangle facing `hint` (its normal turned toward it).
static func _tri_out(st: SurfaceTool, a: Vector3, b: Vector3, c: Vector3, hint: Vector3) -> void:
	var nn := (b - a).cross(c - a).normalized()
	if nn.dot(hint) < 0.0:
		nn = -nn
	else:
		var t := b
		b = c
		c = t
	for p in [a, b, c]:
		st.set_normal(nn)
		st.add_vertex(p)


## The snow's glitter (snow.gdshader): the venue's sun, and its glints' colours:
## white for now (the shader takes four, `glint_a`..`glint_d`, for pastels).
static func glints(m: ShaderMaterial, v: Node) -> void:
	if v == null:
		return
	if v.has_method("sun_dir"):
		m.set_shader_parameter("sun_dir", v.sun_dir())
	for k in ["glint_a", "glint_b", "glint_c", "glint_d"]:
		m.set_shader_parameter(k, Color(1, 1, 1))
