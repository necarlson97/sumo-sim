extends Node3D
## The dohyo (dohyo.tscn), for stages that wrestle on it (the replay's "dohyo"):
## a raised, light-gray clay square with sloped sides, the ring of straw bales
## (tawara) and a square of bales along its top edge, on a pale floor that
## fades into the background. Its shape comes from data/dohyo.json
## (DohyoShape), which the physics uses too. flat_ground.tscn is the flat
## stages' counterpart; replay_viewer.gd picks one.

const DohyoShape = preload("res://dohyo_shape.gd")
const Style = preload("res://style.gd")
const CameraCollide = preload("res://camera_collide.gd")


## `radius` is the replay's ring (the bales' inner edge).
var floor_material: ShaderMaterial    # the floor plane's (venues recolour it)
var mound_material: ShaderMaterial    # the mound's (clay_wear.gd marks it)


func setup(radius: float) -> void:
	var TOP := DohyoShape.value("clay_top_half")
	var BASE := DohyoShape.value("clay_base_half")
	var DEPTH := DohyoShape.value("clay_height")
	var BALE := DohyoShape.value("bale_radius")

	var floor_mi := MeshInstance3D.new()
	var plane := PlaneMesh.new()
	plane.size = Vector2(60, 60)
	floor_mi.mesh = plane
	floor_mi.position.y = -DEPTH
	floor_material = _dohyo_mat(radius, BALE, true)
	floor_mi.material_override = floor_material
	floor_mi.material_override.set_shader_parameter("base_half", BASE)   # clay spilled round the foot
	floor_mi.add_to_group("ink_occluders")     # (ink_view.gd draws it as an occluder)
	add_child(floor_mi)

	var top := [Vector3(-TOP, 0, -TOP), Vector3(TOP, 0, -TOP), Vector3(TOP, 0, TOP), Vector3(-TOP, 0, TOP)]
	var foot := [Vector3(-BASE, -DEPTH, -BASE), Vector3(BASE, -DEPTH, -BASE), Vector3(BASE, -DEPTH, BASE), Vector3(-BASE, -DEPTH, BASE)]
	var mound := MeshInstance3D.new()
	mound.mesh = _rounded_mound(TOP, BASE, DEPTH)
	mound_material = _dohyo_mat(radius, BALE, false)
	mound.material_override = mound_material
	mound.add_to_group("ink_occluders")     # (ink_view.gd draws it as an occluder)
	add_child(mound)

	# for the camera to slide along (camera_collide.gd): the mound and the floor
	var hull := ConvexPolygonShape3D.new()
	hull.points = PackedVector3Array(top + foot)
	CameraCollide.add_collider(self, CameraCollide.floor_shape(-DEPTH) + [hull])

	# ring of bales, sunk to half their height: runs of bales round the circle,
	# broken by a gap where each tokudawara stands one bale's width further out.
	# One mesh in the ring's frame, so the straw shader puts a seam between bales.
	var bales := DohyoShape.ring_bales(radius)
	var st_r := SurfaceTool.new()
	st_r.begin(Mesh.PRIMITIVE_TRIANGLES)
	var run_a0 := 0.0
	var run_rc := 0.0
	var run_open := false
	for k in bales.size() + 1:
		var bl: Dictionary = bales[k % bales.size()]
		if bl["toku"] or k == bales.size():
			if run_open:
				_arc_bale(st_r, run_rc, run_a0, float(bl["a"]) - float(bl["half"]) + (TAU if k == bales.size() else 0.0), BALE)
				run_open = false
			if bl["toku"] and k < bales.size():
				_arc_bale(st_r, bl["rc"], float(bl["a"]) - float(bl["half"]), float(bl["a"]) + float(bl["half"]), BALE)
		elif not run_open:
			run_open = true
			run_a0 = float(bl["a"]) - float(bl["half"])
			run_rc = bl["rc"]
	var rope := MeshInstance3D.new()
	rope.mesh = st_r.commit()
	var mat := _straw_mat(true, bales.size())
	mat.set_shader_parameter("phase", 0.5)       # bales centred on the axes: seams half a bale off
	rope.material_override = mat
	rope.add_to_group("ink_occluders")     # (ink_view.gd draws it as an occluder)
	add_child(rope)

	var edge := TOP - DohyoShape.value("edge_bale_inset")
	for i in 4:
		var bale := MeshInstance3D.new()
		var cap := CapsuleMesh.new()
		cap.radius = BALE
		cap.height = 2.0 * edge + 2.0 * BALE
		cap.radial_segments = 16
		bale.mesh = cap
		bale.material_override = _straw_mat(false, 0)
		var a := i * PI / 2.0
		bale.transform = Transform3D(Basis(Vector3.UP, a) * Basis(Vector3(0, 0, 1), PI / 2.0),
			Vector3(sin(a), 0, cos(a)) * edge)
		bale.add_to_group("ink_occluders")     # (ink_view.gd draws it as an occluder)
		add_child(bale)


## A curved bale (or a run of them) along the circle of radius `rc` from angle
## `a0` to `a1` (atan2(z, x)), a tube of radius `b` with round ends.
func _arc_bale(st: SurfaceTool, rc: float, a0: float, a1: float, b: float) -> void:
	const AROUND := 16
	const CAP := 4
	var n := maxi(2, ceili(absf(a1 - a0) / deg_to_rad(2.0)))
	var rows := []          # rows of [pos, normal], each AROUND + 1 long: cap at a0 (pole first), tube, cap at a1
	var ring_at := func(a: float, lat: float, dir: float) -> Array:
		var rd := Vector3(cos(a), 0.0, sin(a))
		var t := Vector3(-sin(a), 0.0, cos(a)) * dir
		var c := rd * rc
		var row := []
		for j in AROUND + 1:
			var phi := TAU * j / AROUND
			var nrm := (rd * cos(phi) + Vector3.UP * sin(phi)) * cos(lat) + t * sin(lat)
			row.append([c + nrm * b, nrm])
		return row
	for i in range(CAP, 0, -1):
		rows.append(ring_at.call(a0, PI / 2.0 * i / CAP, -1.0))
	for i in n + 1:
		rows.append(ring_at.call(lerpf(a0, a1, float(i) / n), 0.0, 1.0))
	for i in range(1, CAP + 1):
		rows.append(ring_at.call(a1, PI / 2.0 * i / CAP, 1.0))
	for r in rows.size() - 1:
		for j in AROUND:
			var q := [rows[r][j], rows[r][j + 1], rows[r + 1][j + 1], rows[r + 1][j]]
			for tri in [[q[0], q[1], q[2]], [q[0], q[2], q[3]]]:
				var p0: Vector3 = tri[0][0]
				var p1: Vector3 = tri[1][0]
				var p2: Vector3 = tri[2][0]
				var nn: Vector3 = tri[0][1] + tri[1][1] + tri[2][1]
				if (p1 - p0).cross(p2 - p0).length_squared() < 1e-14:
					continue      # degenerate at a pole
				if (p1 - p0).cross(p2 - p0).dot(nn) > 0.0:    # Godot's front faces wind clockwise
					tri = [tri[0], tri[2], tri[1]]
				for v in tri:
					st.set_normal(v[1])
					st.add_vertex(v[0])


## The mound's corners and top lip, rounded (the viewer's only: the physics'
## mound, sumo/dohyo.py, and the camera's hull keep the sharp frustum). Where
## two faces met at an edge, one lit and one in the shade's grain band, the
## shade jumped; across a rounded edge the normal sweeps, so the grain's
## density ramps instead.
const MOUND_CORNER := 0.3      # m: the slopes' corners, a constant radius in plan
const MOUND_LIP := 0.2         # m: the fillet where the top meets the slopes
const MOUND_CORNER_STEPS := 8
const MOUND_LIP_STEPS := 6


## The mound (a square frustum, top half-width `top` at height 0, foot `base`
## at -`depth`) with its corners and top lip rounded: a stack of rounded-square
## rings down the profile, normals from the grid's own neighbours.
func _rounded_mound(top: float, base: float, depth: float) -> ArrayMesh:
	var r := MOUND_CORNER
	var f := MOUND_LIP
	# the profile, (half-width, height) from the top face's edge to the foot
	var slope := Vector2(base - top, -depth).normalized()
	var theta := Vector2(0.0, 1.0).angle_to(Vector2(-slope.y, slope.x)) * -1.0   # top normal to slope normal
	theta = absf(theta)
	var t := f * tan(theta / 2.0)                  # how far the fillet runs back along each face
	var centre := Vector2(top - t, -f)
	var prof: Array = []
	for i in MOUND_LIP_STEPS + 1:
		var al := theta * i / MOUND_LIP_STEPS
		prof.append(centre + f * Vector2(sin(al), cos(al)))
	prof.append(Vector2(base, -depth))
	# each ring: a rounded square of half-width u, corners of radius r
	var grid: Array = []                            # [ring][j] -> Vector3
	for pr in prof:
		var u: float = pr.x
		var ring: Array = []
		for q in 4:                                 # corners +x+z, -x+z, -x-z, +x-z (anticlockwise seen from above)
			var a0 := q * PI / 2.0
			var c := Vector2(cos(a0) - sin(a0), sin(a0) + cos(a0)) * (u - r)
			for k in MOUND_CORNER_STEPS + 1:
				var phi := a0 + PI / 2.0 * k / MOUND_CORNER_STEPS
				ring.append(Vector3(c.x + r * cos(phi), pr.y, c.y + r * sin(phi)))
		grid.append(ring)
	var n_ring: int = grid[0].size()
	var normals: Array = []
	for i in grid.size():
		var row: Array = []
		for j in n_ring:
			var along: Vector3 = grid[(i + 1) if i + 1 < grid.size() else i][j] - grid[(i - 1) if i > 0 else i][j]
			var around: Vector3 = grid[i][(j + 1) % n_ring] - grid[i][(j - 1 + n_ring) % n_ring]
			var n := around.cross(along).normalized()
			var p: Vector3 = grid[i][j]
			if n.dot(Vector3(p.x, 0.0, p.z)) < 0.0:
				n = -n
			row.append(n if i > 0 else Vector3.UP)  # (the fillet starts tangent to the top)
		normals.append(row)
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	# each triangle wound front-facing from outside (Godot's front faces wind
	# clockwise): dohyo.gdshader draws both sides, but a back face's NORMAL is
	# flipped, which shaded the slopes as if they faced in
	var tri := func(v: Array) -> void:
		var p0: Vector3 = v[0][0]
		var p1: Vector3 = v[1][0]
		var p2: Vector3 = v[2][0]
		if (p1 - p0).cross(p2 - p0).dot(v[0][1] + v[1][1] + v[2][1]) > 0.0:
			v = [v[0], v[2], v[1]]
		for e in v:
			st.set_normal(e[1])
			st.add_vertex(e[0])
	for j in n_ring:                                # the top: a fan from the middle
		var k := (j + 1) % n_ring
		tri.call([[Vector3.ZERO, Vector3.UP], [grid[0][j], Vector3.UP], [grid[0][k], Vector3.UP]])
	for i in grid.size() - 1:                       # the lip and slopes
		for j in n_ring:
			var k := (j + 1) % n_ring
			var q := [[grid[i][j], normals[i][j]], [grid[i][k], normals[i][k]],
				[grid[i + 1][k], normals[i + 1][k]], [grid[i + 1][j], normals[i + 1][j]]]
			tri.call([q[0], q[1], q[2]])
			tri.call([q[0], q[2], q[3]])
	return st.commit()


func _dohyo_mat(radius: float, bale: float, is_floor: bool) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	if is_floor:
		# it fades out far off, so it's transparent: first of all transparent things,
		# so translucent effects (which mostly write no depth) land over it
		m.shader = load("res://dohyo_floor.gdshader")
		m.render_priority = -120     # (before the bodies' marks and lines: Style.toon)
	else:
		m.shader = load("res://dohyo.gdshader")    # opaque
	m.set_shader_parameter("ring_radius", radius)
	m.set_shader_parameter("bale", bale)
	m.set_shader_parameter("toku_out", DohyoShape.value("tokudawara_out"))
	m.set_shader_parameter("toku_tan", tan(PI / DohyoShape.value("ring_bales")))
	m.set_shader_parameter("is_floor", is_floor)
	m.set_shader_parameter("fade_to", Style.HORIZON)
	if is_floor:
		m.set_shader_parameter("clay", Color(0.84, 0.81, 0.87))
		m.set_shader_parameter("clay_dark", Color(0.81, 0.78, 0.85))
	return m


func _straw_mat(ring: bool, count: int) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = load("res://straw.gdshader")
	m.set_shader_parameter("ring", ring)
	if ring:
		m.set_shader_parameter("count", float(count))
	return m
