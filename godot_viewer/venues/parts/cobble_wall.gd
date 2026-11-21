@tool
extends "res://venues/venue_part.gd"
## A low cobblestone wall (reusable) along `line` (points in this node's frame,
## on the floor), `height` m high and `thick` m thick, old and broken: it runs
## in lengths of slightly different heights, crumbling lower now and then
## (`ruin` the share of lengths broken down, seeded) and gapped (`gaps`), a
## round-edged cap course on top. Built as stone_tiers.gd's blocks: recessed
## mossy mortar and a 3D Voronoi of flat-faced, chamfered stones through it, `cobble` m
## (forest_kit.gd stone_block_into); moss.gd's cushions find it ("mossy").
## ground_covered() keeps grass off its foot.

const Kit = preload("res://venues/forest_kit.gd")

@export var line := PackedVector3Array([Vector3(-3, 0, 0), Vector3(3, 0, 0)]):
	set(v):
		line = v
		changed()
@export var height := 0.7:
	set(v):
		height = v
		changed()
@export var thick := 0.5:
	set(v):
		thick = v
		changed()
@export var ruin := 0.3:
	set(v):
		ruin = v
		changed()
@export var gaps := 0.08:
	set(v):
		gaps = v
		changed()
@export var recess := 0.045:
	set(v):
		recess = v
		changed()
@export var gap := 0.055:
	set(v):
		gap = v
		changed()
@export var chamfer := 0.025:
	set(v):
		chamfer = v
		changed()
@export var cobble := 0.55:
	set(v):
		cobble = v
		changed()
@export var moss := 0.6:
	set(v):
		moss = v
		changed()
@export var seed := 19:
	set(v):
		seed = v
		changed()
@export var role := "stone"
@export var mortar_role := "stone_joint"
@export var cap_role := "stone_light"


func _make(v: Node) -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = seed * 4421 + 3
	var wall := Kit.stone_mat(v, mortar_role, 0.0, moss)
	wall.set_shader_parameter("moss_side", 0.9)
	var stones := Kit.stone_mat(v, role, 0.0, moss * 0.6, 0.0)
	stones.set_shader_parameter("color_vary", true)
	stones.set_shader_parameter("vary", 0.04)
	var caps := Kit.stone_mat(v, cap_role, 0.0, moss)
	var shapes: Array = []
	var xfs: Array = []
	for i in line.size() - 1:
		var a := line[i]
		var b := line[i + 1]
		var d := Vector3(b.x - a.x, 0, b.z - a.z)
		var total := d.length()
		if total < 0.05:
			continue
		var dir := d / total
		var basis := Basis(dir, Vector3.UP, dir.cross(Vector3.UP))
		var st := SurfaceTool.new()        # this run's stones, in its own frame (x along it)
		st.begin(Mesh.PRIMITIVE_TRIANGLES)
		var s := 0.0
		while s < total - 0.05:
			var L := minf(rng.randf_range(0.9, 2.0), total - s)
			if rng.randf() >= gaps:
				var h := height * rng.randf_range(0.9, 1.05)
				if rng.randf() < ruin:
					h *= rng.randf_range(0.35, 0.7)
				var mid := a + dir * (s + L * 0.5)
				# recessed mossy mortar, and the stones through it (forest_kit.gd stone_block_into)
				var hb := h - 0.08
				var size := Vector3(L - 2.0 * recess, hb - recess, thick - 2.0 * recess)
				var mi := put_mesh(Style.rounded_box(size * 0.5, 0.04, 2), wall, Transform3D(basis, mid + Vector3(0, size.y * 0.5, 0)))
				mi.set_meta("mossy", true)
				Kit.stone_block_into(st, Vector3(s + 0.01, -0.02, -thick * 0.5), Vector3(s + L - 0.01, hb, thick * 0.5),
					Vector3(cobble * 1.35, cobble * 0.85, cobble * 1.35), gap, chamfer, rng)
				var cs := Vector3(L - 0.03, 0.1, thick + 0.06)
				var cm := put_mesh(Style.rounded_box(cs * 0.5, 0.04, 2), caps,
					Transform3D(basis * Basis(Vector3.RIGHT, rng.randf_range(-0.03, 0.03)), mid + Vector3(0, h - 0.05, 0)))
				cm.set_meta("mossy", true)
				var box := BoxShape3D.new()
				box.size = Vector3(L, h, thick)
				shapes.append(box)
				xfs.append(Transform3D(basis, mid + Vector3(0, h * 0.5, 0)))
			s += L
		var mesh := st.commit()
		if mesh.get_surface_count() > 0 and mesh.surface_get_array_len(0) > 0:
			var sm := put_mesh(mesh, stones, Transform3D(basis, a), 0.007, v)
			sm.set_meta("mossy", true)
	collide(shapes, xfs)


## Whether the world point `xz` lies at the wall's foot.
func ground_covered(xz: Vector2) -> bool:
	var p3 := to_local(Vector3(xz.x, global_position.y, xz.y))
	var p := Vector2(p3.x, p3.z)
	for i in line.size() - 1:
		var a := Vector2(line[i].x, line[i].z)
		var b := Vector2(line[i + 1].x, line[i + 1].z)
		var q := Geometry2D.get_closest_point_to_segment(p, a, b)
		if q.distance_to(p) < thick * 0.5 + 0.1:
			return true
	return false
