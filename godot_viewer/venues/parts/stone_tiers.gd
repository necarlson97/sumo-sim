@tool
extends "res://venues/venue_part.gd"
## Stepped cobblestone walls that make tiered seating (Sunstone Hall's little
## amphitheatre): `rows` steps rising away from the ring under rows of flat cap
## stones the spectators sit on, then a low back wall. Each block is real
## stones in mortar: a rounded box of mortar set back `recess` m (mossy on every
## face, stone.gdshader's `moss_side`), and through the block a 3D Voronoi of
## stones about `cobble` m (wider than tall, courses staggered), `gap` apart,
## flat faces, edges chamfered a little (forest_kit.gd stone_block_into(): one stone
## happily wraps a block's edge or corner), standing just past the mortar, each
## its own tone. Old and worn: a cap stone here and there missing, sunk or
## askew (seeded), the higher steps shorter at the ends (`end_step`), moss on
## whatever faces up.
##
## The node stands on the floor at the middle of the lowest step's front face;
## the section runs along its local X, the sitters facing its local +Z (turn it
## to face the ring), the steps rising toward -Z. `aisle`: a gap this wide
## through the middle (a path). Its seats are pillows() (as seat_row.gd's, with
## no cushion: they sit on the stone).

const Kit = preload("res://venues/forest_kit.gd")
const Pillows = preload("res://spectator_pillows.gd")

@export var width := 10.0:
	set(v):
		width = v
		changed()
@export var rows := 3:
	set(v):
		rows = v
		changed()
@export var tread := 0.85:
	set(v):
		tread = v
		changed()
@export var riser := 0.42:
	set(v):
		riser = v
		changed()
@export var end_step := 0.45:            # m each higher step is shorter at either end
	set(v):
		end_step = v
		changed()
@export var aisle := 0.0:
	set(v):
		aisle = v
		changed()
@export var back_wall := 0.5:            # m the back wall stands over the top step (0: none)
	set(v):
		back_wall = v
		changed()
@export var cap := 0.09:                 # m: the cap stones' thickness
	set(v):
		cap = v
		changed()
@export var recess := 0.045:             # m the mortar sits back from the stones' faces
	set(v):
		recess = v
		changed()
@export var gap := 0.055:                # m between stones
	set(v):
		gap = v
		changed()
@export var chamfer := 0.025:            # m cut off the stones' edges
	set(v):
		chamfer = v
		changed()
@export var moss_mortar := 0.6:          # the mortar's moss_amount (it is mossy on every face: moss_side)
	set(v):
		moss_mortar = v
		changed()
@export var cobble := 0.55:
	set(v):
		cobble = v
		changed()
@export var moss := 0.55:
	set(v):
		moss = v
		changed()
@export var seed := 1:
	set(v):
		seed = v
		changed()
@export var seat_gap := 0.64
@export var stone_role := "stone"
@export var mortar_role := "stone_joint"
@export var cap_role := "stone_light"


## The steps' spans along X: [x0, x1] pieces for row r (split by the aisle).
func _spans(r: int) -> Array:
	var half := width * 0.5 - r * end_step
	if aisle <= 0.0:
		return [[-half, half]]
	var a := aisle * 0.5
	return [[-half, -a], [a, half]] if half > a + 0.5 else []


func _make(v: Node) -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = seed * 7919 + 13
	var mortar := Kit.stone_mat(v, mortar_role, 0.0, moss_mortar)
	mortar.set_shader_parameter("moss_side", 0.9)
	var stone := Kit.stone_mat(v, stone_role, 0.0, moss * 0.6, 0.0)
	stone.set_shader_parameter("color_vary", true)
	stone.set_shader_parameter("vary", 0.04)
	var caps := Kit.stone_mat(v, cap_role, 0.0, moss)
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var shapes: Array = []
	var xfs: Array = []
	var cell := Vector3(cobble * 1.35, cobble * 0.85, cobble * 1.35)
	var out := 0.012       # m the stones stand past the block's faces
	for r in rows:
		var top := (r + 1) * riser
		var z0 := -(r + 1) * tread
		var z1 := -r * tread
		for sp in _spans(r):
			var x0: float = sp[0]
			var x1: float = sp[1]
			var y1 := top - cap
			# the mortar, set back where stones face out (the front and both ends)
			_mortar(mortar, Vector3(x0 + recess, 0.0, z0 + recess), Vector3(x1 - recess, y1 - recess, z1 - recess))      # (set back on every side: a face shared with the stones flickered)
			# the stones: one 3D Voronoi through the block, so they wrap its edges and corners
			Kit.stone_block_into(st, Vector3(x0 - out, -0.02, z0), Vector3(x1 + out, y1, z1 + out), cell, gap, chamfer, rng)
			var b := BoxShape3D.new()
			b.size = Vector3(x1 - x0, top, z1 - z0)
			shapes.append(b)
			xfs.append(Transform3D(Basis(), Vector3((x0 + x1) * 0.5, top * 0.5, (z0 + z1) * 0.5)))
			_caps(rng, caps, x0, x1, top, z0, z1)
	if back_wall > 0.0:
		var r := rows - 1
		var top := rows * riser + back_wall
		var zf := -rows * tread
		var zb := zf - 0.45
		for sp in _spans(r):
			var x0: float = sp[0]
			var x1: float = sp[1]
			# ragged: a few lengths of wall of slightly different heights, a gap now and then
			var x := x0
			while x < x1 - 0.2:
				var L := minf(rng.randf_range(1.2, 2.6), x1 - x)
				if rng.randf() > 0.12 or L < 1.0:
					var h := top - rng.randf_range(0.0, back_wall * 0.45)
					var a := x + 0.01
					var e := x + L - 0.01
					_mortar(mortar, Vector3(a + recess, 0.0, zb + recess), Vector3(e - recess, h - recess, zf - recess))
					Kit.stone_block_into(st, Vector3(a - out, -0.02, zb - out), Vector3(e + out, h + out, zf + out), cell, gap, chamfer, rng)
				x += L
	var mesh := st.commit()
	if mesh.get_surface_count() > 0 and mesh.surface_get_array_len(0) > 0:
		var mi := put_mesh(mesh, stone, Transform3D.IDENTITY, 0.007, v)
		mi.set_meta("mossy", true)
	collide(shapes, xfs)


## The recessed mortar: a rounded box from `lo` to `hi`, mossy all over.
func _mortar(m: Material, lo: Vector3, hi: Vector3) -> void:
	var size := hi - lo
	if size.x <= 0.0 or size.y <= 0.0 or size.z <= 0.0:
		return
	var mi := put_mesh(Style.rounded_box(size * 0.5, 0.04, 2), m, Transform3D(Basis(), (lo + hi) * 0.5))
	mi.set_meta("mossy", true)


## A row of flat cap stones along a step's front, a few missing, sunk or askew.
func _caps(rng: RandomNumberGenerator, m: Material, x0: float, x1: float, top: float, z0: float, z1: float) -> void:
	var x := x0
	while x < x1 - 0.15:
		var L := minf(rng.randf_range(0.55, 1.15), x1 - x)
		var roll := rng.randf()
		if roll > 0.06:
			var sunk := rng.randf_range(0.0, 0.025) if roll > 0.8 else 0.0
			var tilt := rng.randf_range(-0.05, 0.05) if roll > 0.9 else 0.0
			var d := (z1 - z0) * rng.randf_range(0.86, 0.98)
			var size := Vector3(L - 0.025, cap, d)
			var b := Basis(Vector3.FORWARD, tilt) * Basis(Vector3.UP, rng.randf_range(-0.02, 0.02))
			var at := Vector3(x + L * 0.5, top - cap * 0.5 - sunk, z1 - d * 0.5 + rng.randf_range(0.0, 0.03))
			var mi := put_mesh(Style.rounded_box(size * 0.5, 0.03, 2), m, Transform3D(b, at))
			mi.set_meta("mossy", true)
		x += L


## The steps' seats (spectator_pillows.gd's), each row one seater group; on
## the cap stones, no cushions.
func pillows(group: int) -> Array:
	var out: Array = []
	var xf := global_transform
	var yaw := xf.basis.get_euler().y
	var k := 0
	for r in rows:
		var y := (r + 1) * riser
		var z := -r * tread - tread * 0.42
		for sp in _spans(r):
			var x0: float = sp[0] + 0.35
			var x1: float = sp[1] - 0.35
			var n := int(floor((x1 - x0) / seat_gap)) + 1
			var span := (n - 1) * seat_gap
			for j in n:
				var u := (x0 + x1) * 0.5 - span * 0.5 + j * seat_gap
				var at: Vector3 = xf * Vector3(u, y, z)
				var flat := Vector2(at.x, at.z)
				var score := maxf(absf(flat.x), absf(flat.y)) - 4.0 + Pillows.OFF_MIDDLE * absf(u) + r * 0.25
				out.append({"at": at, "yaw": yaw, "score": score, "group": group * 100000 + r * 1000 + k, "kind": "row", "cushion": false})
				k += 1
	return out


## Whether the world point `xz` lies under the tiers (grass.gd, ferns.gd keep off).
func ground_covered(xz: Vector2) -> bool:
	var p := to_local(Vector3(xz.x, global_position.y, xz.y))
	var back := rows * tread + (0.5 if back_wall > 0.0 else 0.0)
	if absf(p.x) < aisle * 0.5:
		return false
	return absf(p.x) < width * 0.5 + 0.1 and p.z < 0.15 and p.z > -back - 0.1
