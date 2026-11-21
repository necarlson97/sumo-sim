@tool
extends "res://venues/venue_part.gd"
## Ruins (reusable): broken columns standing in the ring from `inner` to
## `outer` m round this node (`columns` of them, seeded, out of the `clear`
## rects), each on a plinth, a stack of drums ending in a jagged slanted break,
## some with their fallen drums lying beside them; fallen ashlar `blocks`
## half-sunk about the same ring; and gateways (`gates`: x, z and yaw degrees as
## Vector3(x, yaw, z) in this node's frame): two posts and a lintel, one post's
## top broken. All in stone.gdshader, moss on what faces up ("mossy" for
## moss.gd). hang_points() offers the lintels' undersides and the columns'
## breaks to vines.gd; ground_covered() keeps grass off their feet.

const Kit = preload("res://venues/forest_kit.gd")

@export var inner := 10.5:
	set(v):
		inner = v
		changed()
@export var outer := 14.0:
	set(v):
		outer = v
		changed()
@export var columns := 8:
	set(v):
		columns = v
		changed()
@export var blocks := 10:
	set(v):
		blocks = v
		changed()
@export var clear: Array[Rect2] = []:
	set(v):
		clear = v
		changed()
@export var gates := PackedVector3Array():
	set(v):
		gates = v
		changed()
@export var column_radius := 0.3:
	set(v):
		column_radius = v
		changed()
@export var drum := 0.55:
	set(v):
		drum = v
		changed()
@export var moss := 0.6:
	set(v):
		moss = v
		changed()
@export var seed := 23:
	set(v):
		seed = v
		changed()
@export var role := "stone_light"

var _feet: Array = []          # [Vector2 local xz, radius]
var _hangs: Array = []         # local points


func _make(v: Node) -> void:
	_feet.clear()
	_hangs.clear()
	var rng := RandomNumberGenerator.new()
	rng.seed = seed * 8191 + 5
	var m := Kit.stone_mat(v, role, 0.0, moss)
	var line: Color = Kit.line_color(v, v.tone(role))
	var shapes: Array = []
	var xfs: Array = []
	for i in columns:
		var p := _spot(rng, 1.4)
		if p == Vector2.INF:
			continue
		var n := rng.randi_range(1, 5)
		var h := _column(m, line, rng, Vector3(p.x, 0, p.y), n)
		var cy := CylinderShape3D.new()
		cy.radius = column_radius + 0.1
		cy.height = h
		shapes.append(cy)
		xfs.append(Transform3D(Basis(), Vector3(p.x, h * 0.5, p.y)))
		if n >= 2 and rng.randf() < 0.6:     # its fallen drums beside it
			var away := Vector2(rng.randf_range(-1, 1), rng.randf_range(-1, 1)).normalized()
			var lay := Basis(Vector3.UP, atan2(away.x, away.y)) * Basis(Vector3.RIGHT, PI * 0.5)
			for k in rng.randi_range(1, 3):
				var at := Vector3(p.x, column_radius * 0.92, p.y) + Vector3(away.x, 0, away.y) * (1.1 + k * (drum + 0.06))
				var mesh := VenueMesh.lathe(VenueMesh.cylinder_profile(column_radius, -drum * 0.5, drum * 0.5, 0.03), 14)
				var mi := put_mesh(mesh, m, Transform3D(lay * Basis(Vector3.UP, rng.randf() * TAU), at))
				mi.add_child(VenueMesh.hull_outline(mesh, line, 0.01))
				mi.set_meta("mossy", true)
				_feet.append([Vector2(at.x, at.z), column_radius + 0.15])
	for i in blocks:
		var p := _spot(rng, 1.0)
		if p == Vector2.INF:
			continue
		var size := Vector3(rng.randf_range(0.6, 1.2), rng.randf_range(0.35, 0.6), rng.randf_range(0.45, 0.8))
		var b := Basis(Vector3.UP, rng.randf() * TAU) * Basis(Vector3.FORWARD, rng.randf_range(-0.12, 0.12))
		var mi := put_mesh(Style.rounded_box(size * 0.5, 0.05, 2), m, Transform3D(b, Vector3(p.x, size.y * 0.5 - rng.randf_range(0.05, 0.15), p.y)), 0.01, v)
		mi.set_meta("mossy", true)
		_feet.append([p, maxf(size.x, size.z) * 0.6])
	for g in gates:
		_gate(m, line, rng, g)
	collide(shapes, xfs)


## A free spot in the ring (local xz), or INF.
func _spot(rng: RandomNumberGenerator, gap: float) -> Vector2:
	for _try in 40:
		var a := rng.randf() * TAU
		var p := Vector2(cos(a), sin(a)) * rng.randf_range(inner, outer)
		var ok := true
		for c in clear:
			if c.grow(gap).has_point(p):
				ok = false
				break
		for f in _feet:
			if (f[0] as Vector2).distance_to(p) < float(f[1]) + gap:
				ok = false
				break
		if ok:
			return p
	return Vector2.INF


## A column of `n` drums on a plinth at `at`, the top drum broken off at a slant; its height.
func _column(m: Material, line: Color, rng: RandomNumberGenerator, at: Vector3, n: int) -> float:
	var r := column_radius
	var plinth := Vector3(r * 2.6, 0.22, r * 2.6)
	var pm := put_mesh(Style.rounded_box(plinth * 0.5, 0.04, 2), m, Transform3D(Basis(Vector3.UP, rng.randf() * PI), at + Vector3(0, 0.11, 0)))
	pm.add_child(VenueMesh.hull_outline(pm.mesh, line, 0.01))
	pm.set_meta("mossy", true)
	var y := 0.22
	for k in n:
		var top := k == n - 1
		var h := drum * (rng.randf_range(0.5, 0.9) if top else 1.0)
		var prof := VenueMesh.cylinder_profile(r - 0.01 * k, 0.0, h, 0.03 if not top else 0.0)
		var mesh: ArrayMesh = VenueMesh.lathe(prof, 14)
		if top:
			mesh = _broken(mesh, h, rng)
		var mi := put_mesh(mesh, m, Transform3D(Basis(Vector3.UP, rng.randf() * TAU), at + Vector3(rng.randf_range(-0.02, 0.02), y, rng.randf_range(-0.02, 0.02))))
		mi.add_child(VenueMesh.hull_outline(mesh, line, 0.01))
		mi.set_meta("mossy", true)
		y += h + 0.01
	_feet.append([Vector2(at.x, at.z), r * 1.5])
	_hangs.append(at + Vector3(r * 1.12, y - 0.12, 0))
	return y


## A drum's top (at y = h) broken off: the rim tilted and jagged, flat-shaded.
static func _broken(mesh: ArrayMesh, h: float, rng: RandomNumberGenerator) -> ArrayMesh:
	var arr := mesh.surface_get_arrays(0)
	var pos: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
	var tilt := rng.randf_range(0.25, 0.6)
	var dir := Vector2(rng.randf_range(-1, 1), rng.randf_range(-1, 1)).normalized()
	for i in pos.size():
		var p := pos[i]
		if p.y > h - 1e-4:
			var j := Kit.hash3(Vector3(roundf(p.x * 50.0), 7.0, roundf(p.z * 50.0))) - 0.5
			p.y = h + tilt * (p.x * dir.x + p.z * dir.y) - tilt * 0.3 + j * 0.08
			pos[i] = p
	arr[Mesh.ARRAY_VERTEX] = pos
	var out := ArrayMesh.new()
	out.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
	return Kit.flat(out)


## A gateway at g = (x, yaw degrees, z): two square posts, a lintel overhanging
## both, one post's top cracked lower so the lintel sits askew.
func _gate(m: Material, line: Color, rng: RandomNumberGenerator, g: Vector3) -> void:
	var b := Basis(Vector3.UP, deg_to_rad(g.y))
	var at := Vector3(g.x, 0, g.z)
	var span := 2.6
	var post := Vector3(0.5, 2.7, 0.5)
	var sink := rng.randf_range(0.06, 0.14)
	for sx in [-1.0, 1.0]:
		var hh := post.y - (sink if sx > 0.0 else 0.0)
		var size := Vector3(post.x, hh, post.z)
		var pm := put_mesh(Style.rounded_box(size * 0.5, 0.05, 2), m, Transform3D(b, at + b * Vector3(sx * span * 0.5, hh * 0.5, 0)))
		pm.add_child(VenueMesh.hull_outline(pm.mesh, line, 0.012))
		pm.set_meta("mossy", true)
		_feet.append([Vector2((at + b * Vector3(sx * span * 0.5, 0, 0)).x, (at + b * Vector3(sx * span * 0.5, 0, 0)).z), 0.45])
	var lintel := Vector3(span + 1.2, 0.42, 0.6)
	var roll := atan2(sink, span)
	var lb := b * Basis(Vector3.FORWARD, roll)      # (down toward the cracked, shorter post)
	var lm := put_mesh(Style.rounded_box(lintel * 0.5, 0.06, 2), m, Transform3D(lb, at + Vector3(0, post.y - sink * 0.5 + lintel.y * 0.5 - 0.035, 0)))
	lm.add_child(VenueMesh.hull_outline(lm.mesh, line, 0.012))
	lm.set_meta("mossy", true)
	for k in 7:
		var u := lerpf(-span * 0.5 - 0.45, span * 0.5 + 0.45, (k + rng.randf_range(0.2, 0.8)) / 7.0)
		_hangs.append(at + lb * Vector3(u, 0, rng.randf_range(-0.2, 0.2)) + Vector3(0, post.y - sink * 0.5 - 0.055, 0))


## Spots vines may hang from (world): the lintels' undersides, the breaks. [Vector3, 0]
func hang_points() -> Array:
	var out: Array = []
	for h in _hangs:
		out.append([global_transform * (h as Vector3), 0.0])
	return out


func ground_covered(xz: Vector2) -> bool:
	var p3 := to_local(Vector3(xz.x, global_position.y, xz.y))
	var p := Vector2(p3.x, p3.z)
	for f in _feet:
		if (f[0] as Vector2).distance_to(p) < float(f[1]):
			return true
	return false
