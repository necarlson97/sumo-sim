@tool
extends "res://venues/venue_part.gd"
## A stadium bowl round this node's origin (the floor's middle): a ring of
## `sides` straight concrete sections, each a podium wall then `rows` stepped
## tiers rising back from it, split by thick angular raker fins at the
## corners, a concourse and outer wall behind, and a bolted tubular steel
## column at each corner carrying the roof (oculus_roof.gd sits on them at
## `column_top`). Sections facing east and west (`vom_sides`) have a vomitory
## through their lowest rows. Sector 0 faces north (-Z), counting clockwise
## seen from above (east is sides / 4).
##
## The tiers return their seats (pillows(), as seat_row.gd's), so the crowd
## sits on them; every seat is outside the keep-out zone (the podium starts
## at `inner` m, past the mound's foot plus KEEP_OUT).
##
## Cutaway: a section (and its fin and column) isn't drawn while the camera
## stands outside its podium's plane, so a camera out among the seats or past
## the walls looks in over the hidden near side, as Throne Hall's walls do.

const Pillows = preload("res://spectator_pillows.gd")

@export var sides := 12:
	set(v):
		sides = maxi(v, 4)
		changed()
@export var inner := 7.0:             # m from the middle to the podium's face (a section's middle)
	set(v):
		inner = v
		changed()
@export var podium := 1.1:            # m: the podium wall's height, the first tier's tread
	set(v):
		podium = v
		changed()
@export var rows := 8:
	set(v):
		rows = v
		changed()
@export var tread := 0.9:             # m deep
	set(v):
		tread = v
		changed()
@export var riser := 0.42:            # m high
	set(v):
		riser = v
		changed()
@export var concourse := 2.2:         # m deep behind the top row
	set(v):
		concourse = v
		changed()
@export var wall_height := 2.0:       # m the outer wall stands above the concourse
	set(v):
		wall_height = v
		changed()
@export var column_top := 10.5:       # m above the floor: where the roof's rim sits
	set(v):
		column_top = v
		changed()
@export var column_radius := 0.24:
	set(v):
		column_radius = v
		changed()
@export var fin_thick := 0.42:
	set(v):
		fin_thick = v
		changed()
@export var fin_over := 0.34:         # m the fins stand above the treads' noses
	set(v):
		fin_over = v
		changed()
@export var vom_sides := PackedInt32Array([3, 9]):
	set(v):
		vom_sides = v
		changed()
@export var vom_rows := 3:
	set(v):
		vom_rows = v
		changed()
@export var vom_width := 2.0:
	set(v):
		vom_width = v
		changed()
@export var seat_gap := 0.64:
	set(v):
		seat_gap = v
		changed()
@export var brace_every := 2:         # X-braces between the columns of every nth section (0: none)
	set(v):
		brace_every = v
		changed()
@export_group("Pieces")
# (Caldera's bowl has them all; Prism Hall's octagonal rings drop the stadium's
# fins, columns, outer wall and podium band, and run its stairs through a vomitory)
@export var fins := true:
	set(v):
		fins = v
		changed()
@export var columns := true:          # the steel columns (and their braces)
	set(v):
		columns = v
		changed()
@export var outer_wall := true:       # the wall and its coping behind the concourse
	set(v):
		outer_wall = v
		changed()
@export var podium_band := true:      # the podium's coping and coloured band
	set(v):
		podium_band = v
		changed()
@export var vom_portal := true:       # the dark portal and lintel at a vomitory's back (false: an open slot, for stairs)
	set(v):
		vom_portal = v
		changed()
@export var skip_sides := PackedInt32Array():   # sections with no tiers or seats (their concourse stays): room for something else
	set(v):
		skip_sides = v
		changed()
@export var keep_clear := PackedVector3Array(): # (x, z, radius) in this node's frame: no seats there (props among the stands)
	set(v):
		keep_clear = v
		changed()
@export_group("Roles")
@export var concrete := "paper"
@export var concrete_side := "tint"
@export var steel := "base"
@export var trim := "light"
@export var band_role := "strong"     # the podium's coloured band
@export var tread_outline := 0.0      # m: ink outlines on the tiers (0: none, toon shading only)
@export var nose_round := 0.0:        # m: the radius each tier's front top edge is rounded to (0: sharp)
	set(v):
		nose_round = v
		changed()

var _sectors: Array = []      # [Node3D, outward direction (local)]


func _t() -> float:
	return tan(PI / sides)


## A section's frame: its outward direction is -Z there, along +X.
func _basis(i: int) -> Basis:
	return Basis(Vector3.UP, -TAU * i / sides)


## The trapezoid of a section between apothems s0 and s1, clipped to |u| in
## [u0, u1] as shares of the half-width (0..1); in plan (x, z).
func _trap(s0: float, s1: float, u0 := -1.0, u1 := 1.0, abs_gap := 0.0, side := 0) -> PackedVector2Array:
	var t := _t()
	if side != 0:
		# one half of a split section: from the edge to the gap's side
		var g := abs_gap * 0.5 * side
		return PackedVector2Array([Vector2(g, -s0), Vector2(s0 * t * side, -s0), Vector2(s1 * t * side, -s1), Vector2(g, -s1)])
	return PackedVector2Array([Vector2(s0 * t * u0, -s0), Vector2(s0 * t * u1, -s0), Vector2(s1 * t * u1, -s1), Vector2(s1 * t * u0, -s1)])


## One tier from the floor to `top`, between apothems s0 and s1 (a split
## half with `side`), its front top edge rounded to `nose_round`: the tier set
## back by the radius, a strip under the edge, and a round along it (capped).
func _tier(st: SurfaceTool, s0: float, s1: float, top: float, side: int) -> void:
	var rr := minf(nose_round, minf(tread * 0.4, riser * 0.4))
	if rr <= 0.0:
		VenueMesh.extrude_into(st, _trap(s0, s1, -1, 1, vom_width, side), 0.0, top)
		return
	VenueMesh.extrude_into(st, _trap(s0 + rr, s1, -1, 1, vom_width, side), 0.0, top)
	VenueMesh.extrude_into(st, _trap(s0, s0 + rr, -1, 1, vom_width, side), 0.0, top - rr)
	var e := _trap(s0 + rr, s1, -1, 1, vom_width, side)
	var a := Vector3(e[0].x, top - rr, e[0].y)
	var b := Vector3(e[1].x, top - rr, e[1].y)
	VenueMesh.tube_into(st, a, b, rr, 12)
	for end in [[a, a - b], [b, b - a]]:          # caps (a vomitory's side shows them)
		var o: Vector3 = end[0]
		var w: Vector3 = (end[1] as Vector3).normalized()
		var u := w.cross(Vector3.UP).normalized()
		for j in 12:
			var a0 := TAU * j / 12.0
			var a1 := TAU * (j + 1) / 12.0
			VenueMesh.tri(st, o, o + (u * cos(a0) + Vector3.UP * sin(a0)) * rr, o + (u * cos(a1) + Vector3.UP * sin(a1)) * rr, w)


func _top_row_y() -> float:
	return podium + (rows - 1) * riser


func _back() -> float:
	return inner + rows * tread


## Where the corner columns stand (apothem of their axes).
func column_apothem() -> float:
	return _back() + concourse - 0.45


func _make(v: Node) -> void:
	_sectors.clear()
	var t := _t()
	for i in sides:
		var sec := Node3D.new()
		sec.name = "Section%d" % i
		put(sec, Transform3D(_basis(i), Vector3.ZERO))
		_sectors.append([sec, _basis(i) * Vector3.FORWARD])
		var vom := i in vom_sides
		var skip := i in skip_sides
		if not skip:
			var st := SurfaceTool.new()        # tiers
			st.begin(Mesh.PRIMITIVE_TRIANGLES)
			for k in rows:
				var s0 := inner + k * tread
				var s1 := s0 + tread
				var top := podium + k * riser
				if vom and k < vom_rows:
					for side in [-1, 1]:
						_tier(st, s0, s1, top, side)
				else:
					_tier(st, s0, s1, top, 0)
			var tiers := st.commit()
			_add(sec, tiers, _toon(v, concrete, 0.0), tread_outline, v)
		# the concourse behind, and its outer wall
		var cb := _back()
		var cy := _top_row_y() + riser
		if vom and vom_rows >= rows and not vom_portal:      # an open slot runs through the concourse too
			for side in [-1, 1]:
				_add(sec, VenueMesh.extrude(_trap(cb, cb + concourse, -1, 1, vom_width, side), 0.0, cy), _toon(v, concrete_side, 0.0), 0.0, v)
		else:
			_add(sec, VenueMesh.extrude(_trap(cb, cb + concourse), 0.0, cy), _toon(v, concrete_side, 0.0), 0.0, v)
		if outer_wall:
			_add(sec, VenueMesh.extrude(_trap(cb + concourse, cb + concourse + 0.4), 0.0, cy + wall_height), _toon(v, concrete_side, 0.0), 0.016, v)
			_add(sec, VenueMesh.extrude(_trap(cb + concourse - 0.05, cb + concourse + 0.5), cy + wall_height, cy + wall_height + 0.18), _toon(v, trim, 0.0), 0.012, v)
		# the podium's coping and coloured band (not on a doorway section: they ran across its gap)
		var half0 := inner * t
		if not vom and not skip and podium_band:
			_box(sec, v, Vector3(2.0 * half0 - fin_thick, 0.1, 0.36), trim, Vector3(0, podium + 0.05, -inner - 0.12), 0.012)
			_box(sec, v, Vector3(2.0 * half0 - fin_thick, 0.26, 0.04), band_role, Vector3(0, podium - 0.32, -inner + 0.01), 0.0)
		elif vom and vom_portal:
			_vomitory(sec, v)
		if not fins and not columns:
			continue
		# the fin at this section's left corner (between it and the one before)
		var c := Vector3(-t, 0, -1).normalized()
		var k_c := 1.0 / cos(PI / sides)
		var top_back := podium + rows * riser + fin_over
		var prof := PackedVector2Array([
			Vector2((inner - 0.18) * k_c, 0.0),
			Vector2((inner - 0.18) * k_c, podium - 0.12),
			Vector2((inner + 0.25) * k_c, podium + fin_over),
			Vector2(cb * k_c, top_back),
			Vector2(cb * k_c, 0.0)])
		if fins:
			_add(sec, VenueMesh.fin(prof, Vector3.ZERO, c, fin_thick), _toon(v, concrete_side, 0.0), 0.018, v)
		if not columns:
			continue
		# the column on that corner, and the braces to the next one
		var ca := column_apothem()
		var foot := c * ca * k_c
		_column(sec, v, Vector3(foot.x, cy, foot.z))
		if brace_every > 0 and i % brace_every == 0:
			var other := Vector3(t, 0, -1).normalized() * ca * k_c
			_braces(sec, v, Vector3(foot.x, 0, foot.z), Vector3(other.x, 0, other.z), cy + wall_height + 0.6, column_top - 0.9)


func _add(sec: Node3D, mesh: Mesh, m: Material, outline: float, v: Node) -> void:
	var mi := MeshInstance3D.new()
	mi.mesh = mesh
	mi.material_override = m
	sec.add_child(mi)
	if outline > 0.0:
		mi.add_child(VenueMesh.hull_outline(mesh, v.ink(), outline))


func _box(sec: Node3D, v: Node, size: Vector3, role: String, at: Vector3, outline: float) -> void:
	var mi := MeshInstance3D.new()
	mi.mesh = Style.rounded_box(size * 0.5, minf(0.03, minf(size.y, size.z) * 0.4))
	mi.material_override = _toon(v, role, outline)
	mi.position = at
	sec.add_child(mi)


## The tunnel through a section's lowest rows: a dark portal in the riser
## behind, a lintel over it.
func _vomitory(sec: Node3D, v: Node) -> void:
	var s := inner + vom_rows * tread
	var h := minf(2.1, podium + vom_rows * riser - 0.15)
	_box(sec, v, Vector3(vom_width, h, 0.06), "shade", Vector3(0, h * 0.5, -s + 0.02), 0.0)
	_box(sec, v, Vector3(vom_width + 0.3, 0.22, 0.3), trim, Vector3(0, h + 0.11, -s + 0.1), 0.012)


## A tubular steel column from `foot` up to column_top: a bolted base plate,
## a flanged splice half way, a cap plate.
func _column(sec: Node3D, v: Node, foot: Vector3) -> void:
	var r := column_radius
	var h := column_top - foot.y
	var mi := MeshInstance3D.new()
	mi.mesh = VenueMesh.lathe(VenueMesh.cylinder_profile(r, 0.0, h, 0.02), 20)
	mi.material_override = _toon(v, steel, 0.016)
	mi.position = foot
	sec.add_child(mi)
	for at in [0.0, h * 0.5 - 0.04, h - 0.08]:
		var plate := MeshInstance3D.new()
		var pr := r + (0.2 if at == 0.0 else 0.08)
		plate.mesh = VenueMesh.lathe(VenueMesh.cylinder_profile(pr, 0.0, 0.08, 0.015), 20)
		plate.material_override = _toon(v, steel, 0.01)
		plate.position = foot + Vector3(0, at, 0)
		sec.add_child(plate)
		# bolt heads round the plate
		var n := 8 if at == 0.0 else 6
		for b in n:
			var a := TAU * (b + 0.5) / n
			var bolt := MeshInstance3D.new()
			bolt.mesh = VenueMesh.lathe(VenueMesh.cylinder_profile(0.035, 0.0, 0.05, 0.01, 1), 8)
			bolt.material_override = _toon(v, trim, 0.0)
			var br := pr - 0.06 if at == 0.0 else pr - 0.03
			bolt.position = foot + Vector3(sin(a) * br, at + 0.08, cos(a) * br)
			sec.add_child(bolt)


## An X of tubes between two columns (feet at a and b, on the floor), from
## height y0 to y1, with a girt tube at each end.
func _braces(sec: Node3D, v: Node, a: Vector3, b: Vector3, y0: float, y1: float) -> void:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var inset := (b - a).normalized() * column_radius
	var A := a + inset
	var B := b - inset
	VenueMesh.tube_into(st, A + Vector3(0, y0, 0), B + Vector3(0, y1, 0), 0.07, 8)
	VenueMesh.tube_into(st, B + Vector3(0, y0, 0), A + Vector3(0, y1, 0), 0.07, 8)
	VenueMesh.tube_into(st, A + Vector3(0, y0, 0), B + Vector3(0, y0, 0), 0.09, 8)
	var mesh := st.commit()
	_add(sec, mesh, _toon(v, steel, 0.0), 0.012, v)


## Every tier's cushions (spectator_pillows.gd's), each row of each section
## one seater group.
func pillows(group: int) -> Array:
	var out: Array = []
	var t := _t()
	var xf := global_transform
	var k := 0
	for i in sides:
		var b := _basis(i)
		var yaw := -TAU * i / sides + xf.basis.get_euler().y
		var vom := i in vom_sides
		if i in skip_sides:
			continue
		for r in rows:
			var s := inner + r * tread + tread * 0.5
			var half := s * t - (fin_thick * 0.5 if fins else 0.0) - 0.32
			var n := int(floor(2.0 * half / seat_gap)) + 1
			var span := (n - 1) * seat_gap
			for j in n:
				var u := -span * 0.5 + j * seat_gap
				if vom and r < vom_rows and absf(u) < vom_width * 0.5 + 0.3:
					continue
				var local := b * Vector3(u, podium + r * riser, -s)
				var clear := false
				for kc in keep_clear:
					if Vector2(local.x - kc.x, local.z - kc.y).length() < kc.z:
						clear = true
				if clear:
					continue
				var at: Vector3 = xf * local
				var score := s - 4.0 + Pillows.OFF_MIDDLE * absf(u) + r * 0.2
				out.append({"at": at, "yaw": yaw, "score": score, "group": group * 100000 + k, "kind": "row", "cushion": false})
				k += 1
	return out


## The crowd's cutaway to match the sections' (crowd.gdshaderinc crowd_cut;
## the bowl is taken to stand round the world's middle).
func crowd_cut() -> Vector2:
	return Vector2(sides, inner + 0.3) if cutaway() else Vector2.ZERO


func _process(_delta: float) -> void:
	if _sectors.is_empty() or not cutaway():
		return
	var vp := get_viewport()
	var cam := vp.get_camera_3d() if vp else null
	if cam == null:
		return
	var c := to_local(cam.global_position)
	var flat := Vector3(c.x, 0, c.z)
	for s in _sectors:
		(s[0] as Node3D).visible = flat.dot(s[1]) < inner + 0.3
