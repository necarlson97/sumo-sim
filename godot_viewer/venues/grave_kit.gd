extends RefCounted
## Japanese graves, simplified and minimalist (Lantern Hall's graveyard,
## parts/hinadan.gd), written into SurfaceTools so a whole plot of them is a
## couple of meshes: `base` takes the lower stones, `body` the upper ones (two
## stone roles, two tones), each grave one tone of its own (COLOR.r, for
## stone.gdshader's color_vary). Every grave stands on `xf`'s origin facing its
## +Z, flat-shaded where it is faceted.
##
##   wagata(...)      the standard grave: a tall pillar on three stepped plinths
##   hokyointo(...)   a hōkyōintō: plinth, cube body, a stepped roof with corner
##                    ears, a ringed spire and a jewel
##   gorinto(...)     a gorintō, the five elements stacked: cube, sphere, roof,
##                    half moon, jewel
##   cup(...)         a cylindrical incense cup of sand with a cluster of sticks;
##                    returns the ember tips (for incense.gd's threads)
##
## Each grave returns where a cup goes (the front of its lowest step, in the
## part's frame) and its height.

const Kit = preload("res://venues/forest_kit.gd")
const VenueMesh = preload("res://venues/venue_mesh.gd")


static func wagata(base: SurfaceTool, body: SurfaceTool, xf: Transform3D, rng: RandomNumberGenerator) -> Dictionary:
	var s := rng.randf_range(0.92, 1.08)
	var tall := rng.randf_range(0.7, 0.88)
	var tone := Color(rng.randf(), 0, 0)
	base.set_color(tone)
	body.set_color(tone)
	var y := 0.0
	_box(base, xf, Vector3(0.9, 0.14, 0.9) * s, y, 0.015)
	y += 0.14 * s
	_box(base, xf, Vector3(0.64, 0.2, 0.6) * s, y, 0.015)
	y += 0.2 * s
	_box(body, xf, Vector3(0.46, 0.15, 0.42) * s, y, 0.012)
	y += 0.15 * s
	_box(body, xf, Vector3(0.3 * s, tall, 0.28 * s), y, 0.02)
	return {"cup": xf * Vector3(0, 0.14 * s, 0.37 * s), "height": y + tall}


static func hokyointo(base: SurfaceTool, body: SurfaceTool, xf: Transform3D, rng: RandomNumberGenerator) -> Dictionary:
	var s := rng.randf_range(0.95, 1.08)
	var x := xf * Transform3D(Basis.from_scale(Vector3.ONE * s), Vector3.ZERO)
	var tone := Color(rng.randf(), 0, 0)
	base.set_color(tone)
	body.set_color(tone)
	_box(base, x, Vector3(0.86, 0.12, 0.86), 0.0, 0.015)
	_box(base, x, Vector3(0.56, 0.26, 0.56), 0.12, 0.02)
	_box(body, x, Vector3(0.42, 0.42, 0.42), 0.38, 0.015)
	# the roof: two steps out under it, the slab, five steps in over it
	var y := 0.80
	for w in [0.5, 0.58]:
		_box(body, x, Vector3(w, 0.04, w), y, 0.008)
		y += 0.04
	_box(body, x, Vector3(0.68, 0.07, 0.68), y, 0.012)
	var slab := y + 0.07
	y = slab
	for w in [0.54, 0.44, 0.35, 0.27, 0.19]:
		_box(body, x, Vector3(w, 0.035, w), y, 0.006)
		y += 0.035
	# the ears: a plate on each corner of the slab, leaning out along the diagonal
	for sx in [-1.0, 1.0]:
		for sz in [-1.0, 1.0]:
			var out := Vector3(sx, 0, sz).normalized()
			var b := Basis(out.cross(Vector3.UP).normalized(), -0.3) * Basis(Vector3.UP, atan2(sx, sz))
			_box(body, x * Transform3D(b, Vector3(sx * 0.27, slab - 0.01, sz * 0.27)), Vector3(0.11, 0.17, 0.035), 0.0, 0.006)
	# the spire: a little block, a shaft of rings, the jewel
	_box(body, x, Vector3(0.14, 0.06, 0.14), y, 0.005)
	y += 0.06
	var prof := PackedVector2Array([Vector2(0, y), Vector2(0.045, y)])
	for k in 7:
		var r0 := y + 0.02 + k * 0.058
		prof.append_array(PackedVector2Array([Vector2(0.04, r0), Vector2(0.058, r0 + 0.012), Vector2(0.058, r0 + 0.03), Vector2(0.04, r0 + 0.042)]))
	var top := y + 0.03 + 7 * 0.058
	prof.append_array(PackedVector2Array([Vector2(0.035, top), Vector2(0.07, top + 0.05), Vector2(0.065, top + 0.1),
		Vector2(0.03, top + 0.16), Vector2(0.0, top + 0.18)]))
	_lathe(body, x, prof, 12, false)
	return {"cup": xf * Vector3(0, 0.12 * s, 0.36 * s), "height": (top + 0.18) * s}


static func gorinto(base: SurfaceTool, body: SurfaceTool, xf: Transform3D, rng: RandomNumberGenerator) -> Dictionary:
	var tone := Color(rng.randf(), 0, 0)
	base.set_color(tone)
	body.set_color(tone)
	_box(base, xf, Vector3(1.0, 0.12, 1.0), 0.0, 0.015)
	_box(base, xf, Vector3(0.76, 0.1, 0.76), 0.12, 0.012)
	# earth: a cube
	_box(body, xf, Vector3(0.54, 0.52, 0.54), 0.22, 0.015)
	# water: a sphere, a little squashed
	var sph := PackedVector2Array()
	for k in 13:
		var a := -PI * 0.5 + PI * k / 12.0
		sph.append(Vector2(0.29 * cos(a), 1.0 + 0.27 * sin(a)))
	_lathe(body, xf, sph, 20, false)
	# fire: a four-sided roof, its eaves turned up (as the tōrō's), square to the cube
	var y := 1.24
	var roof := PackedVector2Array([Vector2(0, y), Vector2(0.4, y), Vector2(0.47, y + 0.06), Vector2(0.43, y + 0.09),
		Vector2(0.3, y + 0.14), Vector2(0.1, y + 0.3), Vector2(0, y + 0.3)])
	_lathe(body, xf * Transform3D(Basis(Vector3.UP, PI * 0.25), Vector3.ZERO), roof, 4, true)
	# wind: a half moon (a bowl, flat on top)
	y += 0.29
	_lathe(body, xf, PackedVector2Array([Vector2(0, y), Vector2(0.1, y + 0.005), Vector2(0.17, y + 0.06), Vector2(0.2, y + 0.15),
		Vector2(0.2, y + 0.17), Vector2(0, y + 0.17)]), 16, false)
	# void: the jewel
	y += 0.17
	_lathe(body, xf, PackedVector2Array([Vector2(0, y), Vector2(0.11, y + 0.03), Vector2(0.14, y + 0.09), Vector2(0.1, y + 0.18),
		Vector2(0.03, y + 0.26), Vector2(0, y + 0.28)]), 16, false)
	return {"cup": xf * Vector3(0, 0.12, 0.42), "height": y + 0.28}


## An incense cup at `xf` (its foot) into `stone`, its sand into `sand`, a cluster
## of `n` sticks into `sticks` and their glowing tips into `embers`, all `size`
## times as big; returns the
## tips (in `xf`'s parent frame).
static func cup(stone: SurfaceTool, sand: SurfaceTool, sticks: SurfaceTool, embers: SurfaceTool, xf: Transform3D,
		rng: RandomNumberGenerator, n := 6, size := 1.0) -> Array:
	xf = xf * Transform3D(Basis.from_scale(Vector3.ONE * size), Vector3.ZERO)
	stone.set_color(Color(rng.randf(), 0, 0))
	_lathe(stone, xf, PackedVector2Array([Vector2(0, 0), Vector2(0.075, 0), Vector2(0.078, 0.095), Vector2(0.066, 0.1),
		Vector2(0.064, 0.08), Vector2(0, 0.08)]), 16, false)
	sand.set_color(Color(0.5, 0, 0))
	_lathe(sand, xf, PackedVector2Array([Vector2(0, 0.079), Vector2(0.065, 0.079), Vector2(0.065, 0.086), Vector2(0.04, 0.089),
		Vector2(0, 0.09)]), 16, false)
	var tips: Array = []
	var r := 0.0035 * size     # (tube_into's radius isn't scaled by xf)
	for i in n:
		var off := Vector2(rng.randf_range(-1, 1), rng.randf_range(-1, 1)) * 0.012
		var foot := Vector3(off.x, 0.07, off.y)
		var dir := (Vector3(off.x * 6.0, 1.0, off.y * 6.0) + Vector3(rng.randf_range(-0.08, 0.08), 0, rng.randf_range(-0.08, 0.08))).normalized()
		var length := rng.randf_range(0.15, 0.21)
		var tip := foot + dir * length
		VenueMesh.tube_into(sticks, xf * foot, xf * (tip - dir * 0.01), r, 5)
		VenueMesh.tube_into(embers, xf * (tip - dir * 0.012), xf * tip, r * 1.08, 5)
		tips.append(xf * tip)
	return tips


## A box `size` standing at height `y` on `xf`'s origin, its edges chamfered.
static func _box(st: SurfaceTool, xf: Transform3D, size: Vector3, y: float, ch: float) -> void:
	var h := size * 0.5
	var faces := Kit._box_faces(Vector3(-h.x, y, -h.z), Vector3(h.x, y + size.y, h.z))
	if ch > 0.0:
		for pl in Kit._edge_planes(faces, ch):
			faces = Kit._clip_solid(faces, pl[0], pl[1])
	var b := xf.basis
	for f in faces:
		var poly: PackedVector3Array = f[0]
		var nn: Vector3 = (b * (f[1] as Vector3)).normalized()
		for k in range(1, poly.size() - 1):
			VenueMesh.tri(st, xf * poly[0], xf * poly[k], xf * poly[k + 1], nn)


## A lathe (venue_mesh.gd) written in under `xf`; `flat`: faceted.
static func _lathe(st: SurfaceTool, xf: Transform3D, profile: PackedVector2Array, segments: int, flat: bool) -> void:
	var m: Mesh = VenueMesh.lathe(profile, segments)
	if flat:
		m = Kit.flat(m)
	append(st, m, xf)


## Every triangle of `mesh` into `st` under `xf` (normals turned with it).
static func append(st: SurfaceTool, mesh: Mesh, xf: Transform3D) -> void:
	var nb := xf.basis.inverse().transposed()
	for s in mesh.get_surface_count():
		var arr := mesh.surface_get_arrays(s)
		var pos: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
		var nor: PackedVector3Array = arr[Mesh.ARRAY_NORMAL]
		var idx = arr[Mesh.ARRAY_INDEX]
		var order: Array = Array(idx) if idx is PackedInt32Array and (idx as PackedInt32Array).size() > 0 else range(pos.size())
		for i in order:
			st.set_normal((nb * nor[i]).normalized())
			st.add_vertex(xf * pos[i])
