@tool
extends "res://venues/venue_part.gd"
## A tsuijibei (reusable; Lantern Hall's courtyard wall): a plastered earthen
## wall along `line` (points in this node's frame, on the floor), on a low
## stone plinth, under a small tiled roof.
##
##   - Built like Sunstone's stone walls (stone_tiers.gd / cobble_wall.gd:
##     blocks standing proud of a recessed mortar), but every block is the
##     wall's full height and the cuts are only vertical, so blocks differ only
##     in width (`panel`, seeded): beige plank-fill panels (`panel_role`) a
##     little proud (`proud`) of a cream plaster core (`plaster_role`) that shows
##     in the `joint`s between them. Flat-shaded, edges chamfered, ink-outlined,
##     each panel its own tone (stone.gdshader color_vary). The plinth is long
##     stones cut the same way.
##   - Corners (inner points of `line`) are mitred: panels, plinth, roof and
##     ridge all meet on the corner's bisector, so the roof's outer slopes make
##     a hip and its inner ones a valley. The ends are free: cut square, the roof
##     running on `end_eave` m with a ridge-end tile (onigawara).
##   - The roof: a gable with small eaves (`eave` m past the wall's faces) at
##     `pitch`, round tiles (`tile_step`, `tile_r`) running down both slopes
##     over it, a ridge of `ridge_layers` stacked courses under a round cap.
##
## ground_covered() keeps grass and plants off its foot.

const Kit = preload("res://venues/forest_kit.gd")

@export var line := PackedVector3Array([Vector3(-4, 0, 0), Vector3(4, 0, 0)]):
	set(v):
		line = v
		changed()
@export var height := 2.1:                   # m to the roof's foot
	set(v):
		height = v
		changed()
@export var thick := 0.6:                    # m: the plaster core
	set(v):
		thick = v
		changed()
@export var panel := Vector2(0.9, 1.9):      # m: the panels' widths, narrowest .. widest
	set(v):
		panel = v
		changed()
@export var joint := 0.08:                   # m of plaster between panels
	set(v):
		joint = v
		changed()
@export var proud := 0.035:                  # m the panels stand past the plaster
	set(v):
		proud = v
		changed()
@export var chamfer := 0.02:
	set(v):
		chamfer = v
		changed()
@export var plinth := 0.3:                   # m: the stone base's height (0: none)
	set(v):
		plinth = v
		changed()
@export var plinth_out := 0.05:              # m it stands past the panels
	set(v):
		plinth_out = v
		changed()
@export var seed := 1:
	set(v):
		seed = v
		changed()
@export_group("Roof")
@export var eave := 0.3:                     # m past the wall's faces
	set(v):
		eave = v
		changed()
@export var end_eave := 0.28:                # m past a free end
	set(v):
		end_eave = v
		changed()
@export var pitch := 0.55:                   # rise per run
	set(v):
		pitch = v
		changed()
@export var roof_thick := 0.07:
	set(v):
		roof_thick = v
		changed()
@export var tile_step := 0.21:               # m between the round tiles
	set(v):
		tile_step = v
		changed()
@export var tile_r := 0.04:
	set(v):
		tile_r = v
		changed()
@export var ridge_layers := 3:
	set(v):
		ridge_layers = v
		changed()
@export_group("Roles")
@export var panel_role := "panel"
@export var plaster_role := "plaster"
@export var plinth_role := "stone"
@export var roof_role := "roof"
@export var tile_role := "roof_light"

const BIG := 50.0


func _make(v: Node) -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = seed * 6271 + 5
	var n := line.size()
	if n < 2:
		return
	var pts: Array = []
	for p in line:
		pts.append(Vector2(p.x, p.z))
	var dirs: Array = []
	for i in n - 1:
		dirs.append(((pts[i + 1] as Vector2) - (pts[i] as Vector2)).normalized())
	var panels := Kit.stone_mat(v, panel_role, 0.0, 0.0, 0.0)
	panels.set_shader_parameter("color_vary", true)
	panels.set_shader_parameter("vary", 0.035)
	var stones := Kit.stone_mat(v, plinth_role, 0.0, 0.0, 0.0)
	stones.set_shader_parameter("color_vary", true)
	stones.set_shader_parameter("vary", 0.04)
	var plaster := Kit.stone_mat(v, plaster_role, 0.0, 0.0, 0.0)
	var roof := Kit.stone_mat(v, roof_role, 0.0, 0.0, 0.0)
	var tiles := Kit.stone_mat(v, tile_role, 0.0, 0.0, 0.0)
	var shapes: Array = []
	var xfs: Array = []
	for r in n - 1:
		var d: Vector2 = dirs[r]
		var nn := Vector2(-d.y, d.x)
		var L := ((pts[r + 1] as Vector2) - (pts[r] as Vector2)).length()
		if L < 0.05:
			continue
		# the ends: s = a * u (+ L at the end); a mitre at a corner, square (0) at a free end
		var a0 := 0.0
		var a1 := 0.0
		var free0 := r == 0
		var free1 := r == n - 2
		if not free0:
			var pd: Vector2 = dirs[r - 1]
			var m := (Vector2(-pd.y, pd.x) + nn).normalized()
			a0 = m.dot(d) / m.dot(nn)
		if not free1:
			var nd: Vector2 = dirs[r + 1]
			var m := (Vector2(-nd.y, nd.x) + nn).normalized()
			a1 = m.dot(d) / m.dot(nn)
		var ends := {"a0": a0, "a1": a1, "L": L}
		var basis := Basis(Vector3(d.x, 0, d.y), Vector3.UP, Vector3(nn.x, 0, nn.y))
		var xf := Transform3D(basis, Vector3(pts[r].x, 0, pts[r].y))
		var half_p := thick * 0.5 + proud
		# the plaster core, its top under the roof
		var core := SurfaceTool.new()
		core.begin(Mesh.PRIMITIVE_TRIANGLES)
		_emit(core, _clip_ends(Kit._box_faces(Vector3(-BIG, plinth, -thick * 0.5), Vector3(L + BIG, height, thick * 0.5)), ends, 0.0, 0.0))
		put_mesh(core.commit(), plaster, xf, 0.008, v)
		# the panels: full height, cut only vertically, mitred at corners
		var pst := SurfaceTool.new()
		pst.begin(Mesh.PRIMITIVE_TRIANGLES)
		_blocks(pst, rng, ends, panel, Vector3(0, plinth + 0.0, -half_p), Vector3(0, height, half_p), joint, chamfer)
		put_mesh(pst.commit(), panels, xf, 0.008, v)
		if plinth > 0.0:
			var sst := SurfaceTool.new()
			sst.begin(Mesh.PRIMITIVE_TRIANGLES)
			var hw := half_p + plinth_out
			_blocks(sst, rng, ends, Vector2(1.3, 2.6), Vector3(0, -0.02, -hw), Vector3(0, plinth, hw), 0.04, chamfer)
			put_mesh(sst.commit(), stones, xf, 0.008, v)
		_roof(v, xf, ends, free0, free1, roof, tiles)
		var box := BoxShape3D.new()
		var top := height + roof_thick + (half_p + eave) * pitch
		box.size = Vector3(L, top, half_p * 2.0 + eave * 2.0)
		shapes.append(box)
		xfs.append(Transform3D(basis, Vector3(pts[r].x, 0, pts[r].y) + basis * Vector3(L * 0.5, top * 0.5, 0)))
	collide(shapes, xfs)


## A convex solid (forest_kit.gd's [polygon, normal] faces, in the run's frame:
## s along it, y up, u across) cut to the run: s >= a0 u - off0 and
## s <= L + a1 u + off1.
static func _clip_ends(faces: Array, ends: Dictionary, off0: float, off1: float) -> Array:
	var a0: float = ends["a0"]
	var a1: float = ends["a1"]
	var L: float = ends["L"]
	var n0 := Vector3(-1, 0, a0)
	faces = Kit._clip_solid(faces, n0.normalized(), off0 / n0.length())
	if faces.size() < 4:
		return []
	var n1 := Vector3(1, 0, -a1)
	return Kit._clip_solid(faces, n1.normalized(), (L + off1) / n1.length())


static func _emit(st: SurfaceTool, faces: Array) -> void:
	for f in faces:
		var poly: PackedVector3Array = f[0]
		for k in range(1, poly.size() - 1):
			VenueMesh.tri(st, poly[0], poly[k], poly[k + 1], f[1])


## Blocks the height `lo.y`..`hi.y` and depth `lo.z`..`hi.z` along the whole
## run, cut only vertically into widths from `widths` (seeded), `gap` apart,
## mitred at the ends, every edge chamfered, each block its own tone (COLOR.r).
static func _blocks(st: SurfaceTool, rng: RandomNumberGenerator, ends: Dictionary, widths: Vector2, lo: Vector3, hi: Vector3,
		gap: float, ch: float) -> void:
	var a0: float = ends["a0"]
	var a1: float = ends["a1"]
	var L: float = ends["L"]
	var s0 := minf(a0 * lo.z, a0 * hi.z)
	var s1 := L + maxf(a1 * lo.z, a1 * hi.z)
	var cuts: Array = [s0]
	var s := s0
	while true:
		var w := rng.randf_range(widths.x, widths.y)
		if s1 - (s + w) < widths.x * 0.6:
			break
		s += w
		cuts.append(s)
	cuts.append(s1)
	for i in cuts.size() - 1:
		var faces := Kit._box_faces(Vector3(float(cuts[i]) + gap * 0.5, lo.y, lo.z), Vector3(float(cuts[i + 1]) - gap * 0.5, hi.y, hi.z))
		faces = _clip_ends(faces, ends, -gap * 0.5, -gap * 0.5)
		if faces.size() < 4:
			continue
		if ch > 0.0:
			for pl in Kit._edge_planes(faces, ch):
				faces = Kit._clip_solid(faces, pl[0], pl[1])
		st.set_color(Color(rng.randf(), 0, 0))
		_emit(st, faces)


## The roof over the run: a gable slab, round tiles down both slopes, the ridge.
func _roof(v: Node, xf: Transform3D, ends: Dictionary, free0: bool, free1: bool, roof: Material, tiles: Material) -> void:
	var L: float = ends["L"]
	var W := thick * 0.5 + proud + eave
	var yb := height
	var ye := yb + roof_thick
	var yr := ye + W * pitch
	var off0 := end_eave if free0 else 0.0
	var off1 := end_eave if free1 else 0.0
	# the slab: a gable prism, flat underneath
	var sec := PackedVector2Array([Vector2(-W, yb), Vector2(W, yb), Vector2(W, ye), Vector2(0, yr), Vector2(-W, ye)])
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	_emit(st, _clip_ends(_prism(sec, -BIG, L + BIG), ends, off0, off1))
	# the ridge: stacked courses, mitred like the rest
	var ry := yr - 0.02
	for k in ridge_layers:
		var hw := 0.15 - 0.03 * k
		var faces := Kit._box_faces(Vector3(-BIG, ry, -hw), Vector3(L + BIG, ry + 0.055, hw))
		faces = _clip_ends(faces, ends, off0, off1)
		for pl in Kit._edge_planes(faces, 0.012):
			faces = Kit._clip_solid(faces, pl[0], pl[1])
		_emit(st, faces)
		ry += 0.055
	put_mesh(st.commit(), roof, xf, 0.009, v)
	# round tiles down each slope, and the ridge's round cap, in their own tone
	var tt := SurfaceTool.new()
	tt.begin(Mesh.PRIMITIVE_TRIANGLES)
	var a0: float = ends["a0"]
	var a1: float = ends["a1"]
	var slope_n := Vector2(pitch, 1.0).normalized()      # (across, up) for the +u slope
	var s_lo := -off0 + minf(a0 * -W, a0 * W)
	var s_hi := L + off1 + maxf(a1 * -W, a1 * W)
	var s := ceilf(s_lo / tile_step) * tile_step + tile_step * 0.5
	while s < s_hi:
		for sg in [-1.0, 1.0]:
			# where along u (0 .. W, this side) the tile lies inside the run's ends
			var lo := 0.0
			var hi := W - tile_r
			for c in [[a0 * sg, -s - off0], [-a1 * sg, s - L - off1]]:      # c.x u + c.y <= 0
				var cu: float = c[0]
				var ce: float = c[1]
				if absf(cu) < 1e-6:
					if ce > 0.0:
						hi = -1.0
				elif cu > 0.0:
					hi = minf(hi, -ce / cu)
				else:
					lo = maxf(lo, -ce / cu)
			lo = maxf(lo, 0.09)
			if hi - lo < 0.06:
				continue
			var p0 := Vector3(s, ye + (W - lo) * pitch, sg * lo)
			var p1 := Vector3(s, ye + (W - hi) * pitch, sg * hi)
			_half_tube(tt, p0, p1, tile_r, Vector3(0, slope_n.y, sg * slope_n.x), 6)
		s += tile_step
	var c0 := -off0
	var c1 := L + off1
	var cap_y := ry + 0.03
	_half_tube(tt, Vector3(c0, cap_y, 0), Vector3(c1, cap_y, 0), 0.06, Vector3.UP, 8)
	# ridge-end tiles at the free ends
	for e in [[free0, c0 + 0.05], [free1, c1 - 0.05]]:
		if e[0]:
			VenueMesh.box_into(tt, Vector3(float(e[1]), cap_y + 0.05, 0), Vector3(0.05, 0, 0), Vector3(0, 0.17, 0), Vector3(0, 0, 0.17))
	put_mesh(tt.commit(), tiles, xf, 0.006, v)


## A prism along s (s0 .. s1) of the convex section `sec` ((u, y) points,
## counter-clockwise seen from +s or not: normals are set outward), as faces.
static func _prism(sec: PackedVector2Array, s0: float, s1: float) -> Array:
	var faces: Array = []
	var mid := Vector2.ZERO
	for p in sec:
		mid += p / sec.size()
	for i in sec.size():
		var a := sec[i]
		var b := sec[(i + 1) % sec.size()]
		var e := b - a
		var nrm := Vector2(-e.y, e.x).normalized()
		if nrm.dot((a + b) * 0.5 - mid) < 0.0:
			nrm = -nrm
		faces.append([PackedVector3Array([Vector3(s0, a.y, a.x), Vector3(s1, a.y, a.x), Vector3(s1, b.y, b.x), Vector3(s0, b.y, b.x)]),
			Vector3(0, nrm.y, nrm.x)])
	for e in [[s0, Vector3(-1, 0, 0)], [s1, Vector3(1, 0, 0)]]:
		var poly := PackedVector3Array()
		for p in sec:
			poly.append(Vector3(float(e[0]), p.y, p.x))
		faces.append([poly, e[1]])
	return faces


## Half a tube from a to b on the side `up`, its ends closed by half discs:
## a round tile lying on a surface.
static func _half_tube(st: SurfaceTool, a: Vector3, b: Vector3, r: float, up: Vector3, sides := 6) -> void:
	var w := (b - a).normalized()
	var v := (up - w * up.dot(w)).normalized()
	var u := v.cross(w)       # (u, v, w) right-handed, as tube_into's: its winding
	var rim: Array = []
	for k in sides + 1:
		var t := PI * k / sides
		rim.append(u * cos(t) + v * sin(t))
	for k in sides:
		var n0: Vector3 = rim[k]
		var n1: Vector3 = rim[k + 1]
		var p := [a + n0 * r, a + n1 * r, b + n1 * r, b + n0 * r]
		var nr := [n0, n1, n1, n0]
		for id in [0, 2, 1, 0, 3, 2]:
			st.set_normal(nr[id])
			st.add_vertex(p[id])
		VenueMesh.tri(st, a, a + n0 * r, a + n1 * r, -w)
		VenueMesh.tri(st, b, b + n0 * r, b + n1 * r, w)


## Whether the world point `xz` lies at the wall's foot.
func ground_covered(xz: Vector2) -> bool:
	var p3 := to_local(Vector3(xz.x, global_position.y, xz.y))
	var p := Vector2(p3.x, p3.z)
	for i in line.size() - 1:
		var q := Geometry2D.get_closest_point_to_segment(p, Vector2(line[i].x, line[i].z), Vector2(line[i + 1].x, line[i + 1].z))
		if q.distance_to(p) < thick * 0.5 + proud + plinth_out + 0.1:
			return true
	return false
