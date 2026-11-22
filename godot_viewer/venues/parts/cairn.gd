@tool
extends "res://venues/venue_part.gd"
## A summit cairn and a signpost (Cyclone Hall), by the path up.
##
## The cairn: `stones` rocks stacked, each a flattened icosahedron with its
## corners jittered, flat-shaded, so every stone is a few big crisp facets.
## The signpost, `post_at` from the cairn: a wooden post whose arrow boards
## point to every other stable's hall along its true bearing on the seeded
## world map (data/world/<seed>/world.json stations, from the venue's map point
## in far_islands_<stable>.json: the summit), each lettered with the hall's name
## (data/stables/<id>.json `arena`) and how far it is. Origin on the ground.

const BanzukeData = preload("res://banzuke_data.gd")

@export var stones := 7:
	set(v):
		stones = v
		changed()
@export var size := 0.75:                    # m: the bottom stone's radius
	set(v):
		size = v
		changed()
@export var post_at := Vector3(3.6, 0, 0.6):
	set(v):
		post_at = v
		changed()
@export var post_h := 2.7:
	set(v):
		post_h = v
		changed()
@export var board_len := 1.5                 # m: each arrow board
@export_group("Scatter")
@export var scatter := 12:                   # small cairns about the plateau
	set(v):
		scatter = v
		changed()
@export var edge_in := 1.5
@export var apart := 2.5
@export var clear := 1.2
## props' footprints to keep off (venue frame x, z rects): the mound, pavilions, pagoda
@export var keep_out := [Rect2(-6, -6, 12, 12), Rect2(8.5, -6.8, 7.5, 13.6), Rect2(-16, -6.8, 7.5, 13.6), Rect2(-5, -23, 10, 10)]
@export_group("")
@export var stone_role := "rock"
@export var wood := "wood_cream"
@export var board_role := "wood_cream_shade"
@export var seed := 5:
	set(v):
		seed = v
		changed()


func _make(v: Node) -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = seed
	var shapes: Array = []
	var xfs: Array = []
	var y := _stack(v, rng, Vector3.ZERO, stones, size)
	var cs := CylinderShape3D.new()
	cs.radius = size
	cs.height = y
	shapes.append(cs)
	xfs.append(Transform3D(Basis(), Vector3(0, y * 0.5, 0)))
	for at in scatter_spots(v, rng):
		_stack(v, rng, at, rng.randi_range(3, 4) if rng.randf() < 0.85 else 5, rng.randf_range(0.22, 0.42))
	_signpost(v)
	var ps := BoxShape3D.new()
	ps.size = Vector3(0.3, post_h, 0.3)
	shapes.append(ps)
	xfs.append(Transform3D(Basis(), post_at + Vector3(0, post_h * 0.5, 0)))
	collide(shapes, xfs)


## A cairn of `n` stones at `at` (this part's frame), the bottom one `r` across: its height.
func _stack(v: Node, rng: RandomNumberGenerator, at: Vector3, n: int, r: float) -> float:
	var y := 0.0
	for i in n:
		var h := r * rng.randf_range(0.5, 0.75)
		var off := Vector3(rng.randf_range(-0.12, 0.12), 0, rng.randf_range(-0.12, 0.12)) * r
		var b := Basis(Vector3.UP, rng.randf() * TAU) * Basis(Vector3(1, 0, 0), rng.randf_range(-0.12, 0.12))
		var m := rock(rng, Vector3(r, h * 0.5, r * rng.randf_range(0.75, 1.0)))
		put_mesh(m, _toon(v, stone_role, 0.0), Transform3D(b, at + off + Vector3(0, y + h * 0.42, 0)), 0.012, v)
		y += h * 0.8
		r *= rng.randf_range(0.72, 0.84)
	return y


## `scatter` spots for the small cairns (this part's frame), on the snow: inside
## the plateau (the venue's summit.gd, `edge_in` m short of its edge), off the
## gravel, `clear` m clear of the props' footprints (`keep_out`, venue frame
## rects) and `apart` m from each other and the big cairn.
func scatter_spots(v: Node, rng: RandomNumberGenerator) -> Array:
	var summit: Node = null
	if v:
		for p in v._parts(v, []):
			if p.has_method("edge_r"):
				summit = p
	var out: Array = []
	var me := global_position if is_inside_tree() else Vector3.ZERO
	var taken: Array = [Vector2(me.x, me.z), Vector2(me.x + post_at.x, me.z + post_at.z)]
	var tries := 0
	while out.size() < scatter and tries < 4000:
		tries += 1
		var a := rng.randf() * TAU
		var r := rng.randf_range(6.5, 24.0)
		var p := Vector2(sin(a), -cos(a)) * r
		if summit and r > summit.edge_r(a) - edge_in:
			continue
		if summit and summit.on_path(p):
			continue
		var bad := false
		for k in keep_out:
			if (k as Rect2).grow(clear).has_point(p):
				bad = true
		for q in taken:
			if p.distance_to(q) < apart:
				bad = true
		if bad:
			continue
		taken.append(p)
		out.append(Vector3(p.x - me.x, 0, p.y - me.z))
	return out


## A faceted stone: an icosahedron, corners jittered, scaled to half sizes `s`.
static func rock(rng: RandomNumberGenerator, s: Vector3) -> ArrayMesh:
	var t := (1.0 + sqrt(5.0)) / 2.0
	var pts := [Vector3(-1, t, 0), Vector3(1, t, 0), Vector3(-1, -t, 0), Vector3(1, -t, 0),
		Vector3(0, -1, t), Vector3(0, 1, t), Vector3(0, -1, -t), Vector3(0, 1, -t),
		Vector3(t, 0, -1), Vector3(t, 0, 1), Vector3(-t, 0, -1), Vector3(-t, 0, 1)]
	var faces := [[0, 11, 5], [0, 5, 1], [0, 1, 7], [0, 7, 10], [0, 10, 11], [1, 5, 9], [5, 11, 4], [11, 10, 2],
		[10, 7, 6], [7, 1, 8], [3, 9, 4], [3, 4, 2], [3, 2, 6], [3, 6, 8], [3, 8, 9], [4, 9, 5], [2, 4, 11],
		[6, 2, 10], [8, 6, 7], [9, 8, 1]]
	var p: Array = []
	for q in pts:
		var n: Vector3 = q.normalized() * rng.randf_range(0.82, 1.08)
		p.append(Vector3(n.x * s.x, maxf(n.y, -0.55) * s.y * 1.2, n.z * s.z))
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for f in faces:
		var a: Vector3 = p[f[0]]
		var b: Vector3 = p[f[1]]
		var c: Vector3 = p[f[2]]
		var n := (b - a).cross(c - a).normalized()
		if n.dot((a + b + c) / 3.0) < 0.0:
			n = -n
		VenueMesh.tri(st, a, b, c, n)
	return st.commit()


## The other stables' halls as [name, bearing radians (compass), km], from the map.
func halls(v: Node) -> Array:
	var sid := String(v.stable_id) if v else "wind_walkers"
	var wdir := BanzukeData.data_dir().path_join("world")
	var canon = BanzukeData._json(wdir.path_join("canon.json"))
	var s := int(canon.get("seed", 0)) if canon is Dictionary else 0
	var w = BanzukeData._json(wdir.path_join(str(s)).path_join("world.json"))
	var meta = BanzukeData._json(wdir.path_join(str(s)).path_join("far_islands_%s.json" % sid))
	if not (w is Dictionary):
		return []
	var me := Vector2.ZERO
	var km := 300.0
	if meta is Dictionary and meta.has("venue"):
		me = Vector2(float(meta["venue"][0]), float(meta["venue"][1]))
		km = float(meta.get("km_per_unit", 300.0))
	var out: Array = []
	for st in w.get("stations", []):
		var id := str(st["id"])
		if id == sid:
			if not (meta is Dictionary):
				me = Vector2(float(st["x"]), float(st["y"]))
			continue
		out.append([id, Vector2(float(st["x"]), float(st["y"]))])
	var res: Array = []
	for o in out:
		var d: Vector2 = o[1] - me
		var info = BanzukeData._json(BanzukeData.data_dir().path_join("stables/%s.json" % o[0]))
		var hall: String = str(info.get("arena", o[0])) if info is Dictionary else str(o[0])
		res.append([hall.to_upper(), atan2(d.x, -d.y), d.length() * km])
	res.sort_custom(func(a, b): return a[1] < b[1])
	return res


func _signpost(v: Node) -> void:
	put_box(v, Vector3(0.16, post_h, 0.16), wood, Transform3D(Basis(), post_at + Vector3(0, post_h * 0.5, 0)), 0.02, 0.012)
	var hs := halls(v)
	var y := post_h - 0.25
	var font := Style.font(800)
	var ink: Color = v.ink() if v else Color(0.2, 0.2, 0.25)
	for h in hs:
		var az: float = h[1]
		var dir := Vector3(sin(az), 0, -cos(az))
		var yaw := atan2(-dir.z, dir.x)
		var b := Basis(Vector3.UP, yaw)
		var L := board_len
		var poly := PackedVector2Array([Vector2(0.05, -0.09), Vector2(L - 0.16, -0.09), Vector2(L, 0.0), Vector2(L - 0.16, 0.09), Vector2(0.05, 0.09)])
		var mesh := VenueMesh.prism(poly, 0.035)
		put_mesh(mesh, _toon(v, board_role, 0.0), Transform3D(b, post_at + Vector3(0, y, 0)), 0.012, v)
		for side in [1.0, -1.0]:
			var l := Label3D.new()
			l.text = "%s  %d km" % [h[0], roundi(h[2])]
			l.font = font
			l.font_size = 40
			l.pixel_size = 0.0021
			l.modulate = ink
			l.outline_size = 0
			l.double_sided = false
			l.shaded = false
			l.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
			var lb := b if side > 0.0 else b * Basis(Vector3.UP, PI)
			var at := post_at + Vector3(0, y, 0) + b * Vector3(L * 0.5 - 0.03, 0, 0.0) + b * Vector3(0, 0, 0.022 * side)
			put(l, Transform3D(lb, at))
		y -= 0.24
