@tool
extends "res://venues/venue_part.gd"
## A wood of camphor trees (reusable): `count` trees scattered (seeded, at
## least `min_gap` apart) through the ring from `inner` to `outer` m round
## this node, keeping out of every rect in `clear` (x, z, width, depth in this
## node's frame: paths). Close enough together, with the venue's fog, to
## shut out whatever lies beyond.
##
## Each tree is one of `variants` templates grown by space colonisation
## (Runions et al. 2007): attraction points fill a broad, low dome of a crown
## (camphors fork low and spread wide); from the top of a short trunk, each
## branch node grows a step toward the mean direction of the points nearest
## it within `influence`, and points a node comes within `kill` of are spent,
## until none pull. Radii follow the pipe model (a parent's radius^2.4 the sum
## of its children's), so the trunk thickens toward the ground. The twig tips,
## grouped, become the canopy: big lumpy clumps (low-detail noise, flattened
## undersides) in the toon look, ink-outlined. Templates are cached for the
## session. Every instance has its own turn and size.
##
## Sway (forest.gdshaderinc): the gust bends a tree by height (squared), the
## clumps shiver on their own, a hard thud's ring shakes them; closed form in
## the replay clock. hang_points() gives spots under the clumps of the nearer
## trees for vines.gd; ground_covered() the trunks' feet.
##
## One tree in a given spot (Lantern Hall's sakura): `spots` (x, ground height,
## z in this node's frame) places a tree at each instead of scattering, turned
## so its `lean` (m: the whole tree sheared that far over by the crown's
## middle, a bonsai's curve, growing as height^lean_power, the S-curve still on
## top) reaches toward `lean_to`.

const Kit = preload("res://venues/forest_kit.gd")

@export var count := 90:
	set(v):
		count = v
		changed()
@export var inner := 11.0:
	set(v):
		inner = v
		changed()
@export var outer := 26.0:
	set(v):
		outer = v
		changed()
@export var min_gap := 3.2:
	set(v):
		min_gap = v
		changed()
@export var clear: Array[Rect2] = []:
	set(v):
		clear = v
		changed()
@export var variants := 4:
	set(v):
		variants = maxi(v, 1)
		changed()
@export var height := Vector2(0.8, 1.25):     # each tree's size, a share of the template's (~9 m)
	set(v):
		height = v
		changed()
@export var seed := 5:
	set(v):
		seed = v
		changed()
@export var spots := PackedVector3Array():    # explicit trees (x, ground y, z) instead of scattering `count`
	set(v):
		spots = v
		changed()
@export var lean_to := Vector2.ZERO:          # (x, z) the spots' trees lean toward
	set(v):
		lean_to = v
		changed()
@export var collide_within := 16.0            # m: trees nearer than this are camera colliders
@export var hang_within := 16.0               # m: ... and hang vines
@export var canopy_shadows := false:          # the clumps cast shadows (they reached into the ring: off)
	set(v):
		canopy_shadows = v
		changed()
@export var bark_shadows := false:            # ... the trunks and boughs (long streaks across the ring: off)
	set(v):
		bark_shadows = v
		changed()
@export_group("Growth")
@export var crown := Vector3(4.2, 2.4, 6.2)   # m: the crown's radius, half-height, middle's height
@export var trunk := 3.0                      # m of bare trunk before it forks
@export var attractors := 200
@export var step := 0.5                       # m a branch grows a step
@export var influence := 2.8                  # m
@export var kill := 0.8                       # m
@export var trunk_radius := 0.9               # m at the foot (above the flare)
@export var clump := 1.9                      # m: tips this close become one clump
@export var taper := 1.6                      # boughs' radii: (pipe-model share)^taper (> 1: thin ones thinner)
@export var top_share := 0.1                  # the radius left by the crown's middle, a share of the foot's
@export var flare := 0.7                      # the foot this much wider again ...
@export var flare_height := 0.45              # ... dying away over this (m)
@export var s_curve := 0.9                    # m the trunk swings out each way
@export var lean := 0.0                       # m the tree leans over (along its +X) by the crown's middle: a bonsai's curve
@export var lean_power := 1.6
@export_group("Look")
@export var leaf_role := "leaf"
@export var bark_role := "bark"
@export var leaf_outline := 0.016              # m: ink outline round the clumps (0: none)
@export var bark_outline := 0.012              # ... and the boughs
@export var outline_soften := 0.8             # how far the lines lean back to their fill (forest_kit.gd line_color: 0 full ink .. 1 gone)
@export var gust := 0.14                      # m at the crown's top
@export var flutter := 0.035

static var _cache := {}        # template key -> [bark mesh, canopy mesh, hang points, clump spheres]

var _clock: Array = []
var _trees: Array = []         # [Transform3D (this node's frame), template index]
var _stirs: Array = []
var _driven := false


func _make(v: Node) -> void:
	_clock.clear()
	_trees.clear()
	var bark := Kit.foliage_mat(v, bark_role, "", 2.0, bark_outline, {"gust": gust, "gust_swing": gust * 0.6, "flutter": 0.0, "stir_push": 0.05}, outline_soften)
	var leaf := Kit.foliage_mat(v, leaf_role, "", 2.0, leaf_outline, {"gust": gust, "gust_swing": gust * 0.6, "flutter": flutter, "flutter_period": 2.1, "stir_push": 0.08}, outline_soften)
	_clock = [bark, leaf]
	var temps: Array = []
	for k in variants:
		temps.append(_template(k))
	var rng := RandomNumberGenerator.new()
	rng.seed = seed * 31337 + 1
	var placed: Array = []
	var tries := 0
	for sp in spots:
		placed.append(Vector2(sp.x, sp.z))
	while spots.is_empty() and placed.size() < count and tries < count * 60:
		tries += 1
		var a := rng.randf() * TAU
		var r := sqrt(lerpf(inner * inner, outer * outer, rng.randf()))
		var p := Vector2(cos(a), sin(a)) * r
		var ok := true
		for c in clear:
			if c.grow(1.0).has_point(p):
				ok = false
				break
		if ok:
			for q in placed:
				if (q as Vector2).distance_to(p) < min_gap:
					ok = false
					break
		if ok:
			placed.append(p)
	var shapes: Array = []
	var xfs: Array = []
	for pi in placed.size():
		var p: Vector2 = placed[pi]
		var k := rng.randi() % variants
		var s := rng.randf_range(height.x, height.y)
		var tilt := Basis(Vector3(rng.randf_range(-1, 1), 0, rng.randf_range(-1, 1)).normalized(), rng.randf_range(0.0, 0.06))
		var yaw := rng.randf() * TAU
		var gy := 0.0
		if not spots.is_empty():
			gy = spots[pi].y
			tilt = Basis()
			var to := lean_to - p
			yaw = atan2(-to.y, to.x)      # the template's +X toward lean_to
		var xf := Transform3D(tilt * Basis(Vector3.UP, yaw).scaled(Vector3.ONE * s), Vector3(p.x, gy, p.y))
		_trees.append([xf, k])
		var t: Array = temps[k]
		for j in 2:
			var mi := MeshInstance3D.new()
			mi.mesh = t[j]
			mi.material_override = bark if j == 0 else leaf
			if not (canopy_shadows if j == 1 else bark_shadows):
				mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			put(mi, xf)
		if (p as Vector2).length() < collide_within and not Engine.is_editor_hint():
			var cap := CapsuleShape3D.new()
			cap.radius = trunk_radius * s * 1.3
			cap.height = trunk * s + cap.radius * 2.0
			shapes.append(cap)
			xfs.append(Transform3D(Basis(), Vector3(p.x, gy + trunk * s * 0.5, p.y)))
			for sph in t[3]:
				var sh := SphereShape3D.new()
				sh.radius = (sph as Vector4).w * s * 0.85
				shapes.append(sh)
				xfs.append(Transform3D(Basis(), xf * Vector3(sph.x, sph.y, sph.z)))
	collide(shapes, xfs)


## Template `k`: [bark mesh, canopy mesh, hang points, clump spheres (xyz, radius)],
## grown once per session.
func _template(k: int) -> Array:
	var key := "%d/%d/%s/%.2f/%d/%.2f/%.2f/%.2f/%.2f/%.2f/%.2f/%.2f/%.2f/%.2f/%.2f/%.2f/%.2f" % [seed, k, crown, trunk, attractors, step, influence,
		kill, trunk_radius, clump, taper, top_share, flare, flare_height, s_curve, lean, lean_power]
	if _cache.has(key):
		return _cache[key]
	var rng := RandomNumberGenerator.new()
	rng.seed = seed * 7717 + k * 131 + 3
	var g := _grow(rng)
	var out := [_bark_mesh(g), null, [], []]
	_canopy(g, rng, out)
	_cache[key] = out
	return out


## Space colonisation: {pos: Array[Vector3], parent: PackedInt32Array, radius: PackedFloat32Array, kids: Array}.
func _grow(rng: RandomNumberGenerator) -> Dictionary:
	var pts: Array = []
	var cr := crown
	while pts.size() < attractors:
		var q := Vector3(rng.randf_range(-1, 1), rng.randf_range(-1, 1), rng.randf_range(-1, 1))
		if q.length_squared() > 1.0:
			continue
		var y := cr.z + q.y * cr.y
		if y < trunk + 0.6:
			continue
		# a dome: thinner toward the top's middle is filled less (the crown spreads)
		pts.append(Vector3(q.x * cr.x, y, q.z * cr.x))
	var pos: Array = []
	var parent := PackedInt32Array()
	var lean := Vector3(rng.randf_range(-0.12, 0.12), 1.0, rng.randf_range(-0.12, 0.12)).normalized()
	# the trunk straight up (_shape() curves it later), finely near the foot for the flare
	var ys: Array = [0.0, 0.1, 0.24, 0.42, 0.65]
	while ys[-1] + step <= trunk:
		ys.append(ys[-1] + step)
	for y in ys:
		pos.append(lean * (y / lean.y))
		parent.append(pos.size() - 2)
	var near := PackedInt32Array()
	var near_d := PackedFloat32Array()
	near.resize(pts.size())
	near_d.resize(pts.size())
	var alive := []
	for i in pts.size():
		near[i] = -1
		near_d[i] = 1e9
		alive.append(true)
	var fresh := range(pos.size())
	var seen := {}
	for _it in 80:
		# the new nodes may be nearer some points
		for i in pts.size():
			if not alive[i]:
				continue
			for n in fresh:
				var d: float = (pts[i] as Vector3).distance_to(pos[n])
				if d < near_d[i]:
					near_d[i] = d
					near[i] = n
		var pull := {}
		for i in pts.size():
			if not alive[i]:
				continue
			if near_d[i] < kill:
				alive[i] = false
				continue
			if near_d[i] < influence:
				var n := near[i]
				pull[n] = pull.get(n, Vector3.ZERO) + ((pts[i] as Vector3) - pos[n]).normalized()
		if pull.is_empty():
			break
		fresh = []
		for n in pull:
			var dir: Vector3 = (pull[n] as Vector3).normalized() + Vector3(0, 0.12, 0)
			dir = dir.normalized()
			var np: Vector3 = pos[n] + dir * step
			var cell := Vector3i((np / (step * 0.3)).round())
			if seen.has(cell):         # (a node pulled the same way again: no twin branch)
				continue
			seen[cell] = true
			pos.append(np)
			parent.append(n)
			fresh.append(pos.size() - 1)
	# kids, radii (pipe model), a light smoothing of the kinks
	var kids: Array = []
	for i in pos.size():
		kids.append([])
	for i in range(1, pos.size()):
		if parent[i] >= 0:
			kids[parent[i]].append(i)
	var rad := PackedFloat32Array()
	rad.resize(pos.size())
	for i in range(pos.size() - 1, -1, -1):
		if (kids[i] as Array).is_empty():
			rad[i] = 0.02
		else:
			var s := 0.0
			for c in kids[i]:
				s += pow(rad[c], 2.4)
			rad[i] = pow(s, 1.0 / 2.4)
	var scale := trunk_radius / maxf(rad[0], 1e-3)
	for i in pos.size():
		rad[i] = minf(rad[i] * scale, trunk_radius)
	for _pass in 2:
		var np := pos.duplicate()
		for i in range(1, pos.size()):
			if (kids[i] as Array).size() == 1 and parent[i] >= 0:
				np[i] = (pos[i] as Vector3).lerp(((pos[parent[i]] as Vector3) + (pos[kids[i][0]] as Vector3)) * 0.5, 0.5)
		pos = np
	_shape(pos, rad, rng)
	return {"pos": pos, "parent": parent, "radius": rad, "kids": kids}


## The cartoon shape: radii tapered hard (thin boughs thinner still, `taper`;
## the whole tree narrowing to `top_share` by the crown's middle; a `flare` at
## the foot), and the whole tree bent through an S (`s_curve` m one way, then
## the other, over the height up to the crown's middle; above it the crown
## carries the last offset on, so the curve leaves no kink).
func _shape(pos: Array, rad: PackedFloat32Array, rng: RandomNumberGenerator) -> void:
	var L := maxf(crown.z, 1.0)
	for i in pos.size():
		var y: float = (pos[i] as Vector3).y
		var h := lerpf(1.0, top_share, smoothstep(0.0, L, y)) * (1.0 + flare * exp(-y / flare_height))
		rad[i] = trunk_radius * pow(rad[i] / trunk_radius, taper) * h
	var a := rng.randf() * TAU
	var d := Vector3(cos(a), 0.0, sin(a)) * s_curve * rng.randf_range(0.8, 1.2)
	for i in pos.size():
		var y: float = (pos[i] as Vector3).y
		var t := clampf(y / L, 0.0, 1.0)
		pos[i] = (pos[i] as Vector3) + d * sin(1.5 * PI * t) + Vector3(lean * pow(clampf(y / L, 0.0, 1.4), lean_power), 0, 0)


## How far the gust bends a point at height y (the shader's COLOR.r).
func _bend(y: float) -> float:
	var top := crown.z + crown.y
	return pow(clampf(y / top, 0.0, 1.2), 2.0)


func _bark_mesh(g: Dictionary) -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var pos: Array = g["pos"]
	var parent: PackedInt32Array = g["parent"]
	var rad: PackedFloat32Array = g["radius"]
	var kids: Array = g["kids"]
	var n := pos.size()
	# each node's main (thickest) child, its direction (in and out averaged), and a
	# frame carried down from the root by parallel transport, so rings shared by
	# a bough's segments line up without twisting
	var main := PackedInt32Array()
	var dir: Array = []
	var u: Array = []
	for i in n:
		var best := -1
		for c in kids[i]:
			if best < 0 or rad[c] > rad[best]:
				best = c
		main.append(best)
		var din: Vector3 = ((pos[i] as Vector3) - (pos[parent[i]] as Vector3)).normalized() if parent[i] >= 0 else Vector3.UP
		var dout: Vector3 = ((pos[best] as Vector3) - (pos[i] as Vector3)).normalized() if best >= 0 else din
		dir.append((din + dout).normalized())
		if parent[i] < 0:
			u.append(_perp(Vector3.FORWARD, dir[i]))
		else:
			u.append(_carry(u[parent[i]], dir[parent[i]], dir[i]))
	var sides := 8
	for i in range(1, n):
		var p := parent[i]
		if p < 0 or rad[i] < 0.02:
			continue
		var ring_a: Array
		if main[p] == i:
			ring_a = [pos[p], rad[p], dir[p], u[p]]
		else:      # a side branch starts inside its parent, along its own way
			var d: Vector3 = ((pos[i] as Vector3) - (pos[p] as Vector3)).normalized()
			ring_a = [pos[p], minf(rad[i] * 1.2, rad[p]), d, _carry(u[p], dir[p], d)]
		var ring_b := [pos[i], rad[i], dir[i], u[i]]
		_join(st, ring_a, ring_b, sides)
	# the foot closed by a dome under the ground (a leaning tree lifts one side of
	# its root ring: without it you could see up inside the trunk)
	var rings: Array = []
	for k in 5:
		var a := PI * 0.5 * (4 - k) / 4.0          # from the dome's bottom up to the root ring
		rings.append([(pos[0] as Vector3) - (dir[0] as Vector3) * rad[0] * 0.5 * sin(a), maxf(rad[0] * cos(a), 0.002), dir[0], u[0]])
	for k in 4:
		_join(st, rings[k], rings[k + 1], sides)
	st.index()
	return st.commit()


## `w` made perpendicular to the unit `d` (unit).
static func _perp(w: Vector3, d: Vector3) -> Vector3:
	var q := w - d * w.dot(d)
	if q.length() < 1e-4:
		q = Vector3.RIGHT - d * d.x
	return q.normalized()


## Frame vector `uu` (perpendicular to `d0`) carried to direction `d1` by the
## smallest turn between them.
static func _carry(uu: Vector3, d0: Vector3, d1: Vector3) -> Vector3:
	var ax := d0.cross(d1)
	if ax.length() > 1e-6:
		uu = uu.rotated(ax.normalized(), d0.angle_to(d1))
	return _perp(uu, d1)


## A tapered tube between two rings ([centre, radius, axis, frame u]), smooth
## round, its sway weights by height in COLOR.
func _join(st: SurfaceTool, ra: Array, rb: Array, sides: int) -> void:
	var ends := [ra, rb]
	var ring: Array = [[], []]
	for e in 2:
		var c: Vector3 = ends[e][0]
		var r: float = ends[e][1]
		var d: Vector3 = ends[e][2]
		var uu: Vector3 = ends[e][3]
		var vv := d.cross(uu)
		for k in sides:
			var a := TAU * k / sides
			var nn := uu * cos(a) + vv * sin(a)
			ring[e].append([c + nn * r, nn])
	for k in sides:
		var k1 := (k + 1) % sides
		var quad := [ring[0][k], ring[0][k1], ring[1][k1], ring[1][k]]
		for id in [0, 2, 1, 0, 3, 2]:
			var p: Vector3 = quad[id][0]
			st.set_color(Color(_bend(p.y), 0.0, 0.0))
			st.set_normal(quad[id][1])
			st.add_vertex(p)


## The canopy: the twig tips grouped into clumps, each a lumpy blob.
func _canopy(g: Dictionary, rng: RandomNumberGenerator, out: Array) -> void:
	var pos: Array = g["pos"]
	var kids: Array = g["kids"]
	var groups := {}
	for i in pos.size():
		if not (kids[i] as Array).is_empty() or (pos[i] as Vector3).y < trunk:
			continue
		var p: Vector3 = pos[i]
		var key := Vector3i(floori(p.x / clump), floori(p.y / clump), floori(p.z / clump))
		if not groups.has(key):
			groups[key] = []
		groups[key].append(p)
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var hang: Array = []
	var spheres: Array = []
	var base := SphereMesh.new()
	base.radius = 1.0
	base.height = 2.0
	base.radial_segments = 18
	base.rings = 10
	var sa := base.get_mesh_arrays()
	var sv: PackedVector3Array = sa[Mesh.ARRAY_VERTEX]
	var si: PackedInt32Array = sa[Mesh.ARRAY_INDEX]
	var offset := 0
	for key in groups:
		var list: Array = groups[key]
		var c := Vector3.ZERO
		for p in list:
			c += p
		c /= list.size()
		var ext := 0.0
		for p in list:
			ext = maxf(ext, (p as Vector3).distance_to(c))
		var R := clampf(ext * 0.8 + 0.95, 1.0, 2.0) * rng.randf_range(0.9, 1.1)
		var sq := rng.randf_range(0.62, 0.75)
		var sd := rng.randf() * 50.0
		var phase := rng.randf()
		spheres.append(Vector4(c.x, c.y, c.z, R))
		for n in rng.randi_range(1, 3):
			var hp := c + Vector3(rng.randf_range(-0.6, 0.6) * R, -R * sq * 0.75, rng.randf_range(-0.6, 0.6) * R)
			hang.append(hp)
		var verts := PackedVector3Array()
		for q in sv:
			var d := q.normalized() if q.length() > 1e-5 else Vector3.UP
			var lump := 1.0 + 0.22 * (Kit.noise3(d * 1.7 + Vector3(sd, sd, sd)) - 0.5) * 2.0 + 0.08 * (Kit.noise3(d * 4.1 + Vector3(sd, 0, 0)) - 0.5) * 2.0
			var p := d * R * lump
			p.y *= sq * (0.6 if p.y < 0.0 else 1.0)     # flatter underneath
			verts.append(c + p)
		for idx in si:
			var p := verts[idx]
			st.set_color(Color(_bend(p.y), 1.0, phase))
			st.add_vertex(p)
		offset += 1
	st.index()
	st.generate_normals()
	out[1] = st.commit()
	out[2] = hang
	out[3] = spheres


## Spots under the nearer trees' clumps (world), where vines hang from, with
## how far the gust moves each (m at the gust's mean): [Vector3, metres].
func hang_points() -> Array:
	var out: Array = []
	var temps := {}
	for t in _trees:
		var xf: Transform3D = t[0]
		if Vector2(xf.origin.x, xf.origin.z).length() > hang_within:
			continue
		var k: int = t[1]
		if not temps.has(k):
			temps[k] = _template(k)
		for hp in temps[k][2]:
			var local: Vector3 = hp
			out.append([global_transform * (xf * local), _bend(local.y) * gust])
	return out


## Every canopy clump (world centre, radius as w), for falling_leaves.gd.
func leaf_sources() -> Array:
	var out: Array = []
	var temps := {}
	for t in _trees:
		var xf: Transform3D = t[0]
		var k: int = t[1]
		if not temps.has(k):
			temps[k] = _template(k)
		var s := xf.basis.get_scale().x
		for sph in temps[k][3]:
			var c: Vector3 = global_transform * (xf * Vector3(sph.x, sph.y, sph.z))
			out.append(Vector4(c.x, c.y, c.z, float(sph.w) * s))
	return out


## Whether the world point `xz` is at a trunk's foot (grass.gd, ferns.gd).
func ground_covered(xz: Vector2) -> bool:
	for t in _trees:
		var o: Vector3 = global_transform * (t[0] as Transform3D).origin
		if Vector2(o.x, o.z).distance_to(xz) < trunk_radius * 1.6:
			return true
	return false


func plan(_data: Dictionary, win: Dictionary, thuds: Array) -> void:
	_stirs = Kit.plan_stirs(thuds, win)


func update(t: float) -> void:
	_driven = true
	Kit.clock(_clock, t, Kit.stirs_at(_stirs, t))


func _process(_delta: float) -> void:
	if not _driven and not _clock.is_empty():
		update(Time.get_ticks_msec() / 1000.0)
		_driven = false
