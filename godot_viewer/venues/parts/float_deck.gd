@tool
extends "res://venues/venue_part.gd"
## A floating wooden deck (Tide Hall's central platform and its spectator
## rafts, as aquaculture platforms are): planks over a dark underlay, a timber
## rim, a row of pipe floats under each edge half under water, tyre fenders
## hung on the rim, cleats along the edges, rope bollards at the corners. The
## node sits on the deck's top, centred; `freeboard` is how far the top stands
## over the water (calm_sea.gd's level). A raft (`rows` > 0) seats spectators
## in stepped rows along its local X, facing its local +Z (turn it to face the
## ring, as seat_row.gd), and a `moored` one runs two mooring lines from
## cleats on its +Z edge to the nearest ties (ties(): cleats and corner
## bollards) of the nearest deck that isn't moored itself (the platform).
## waterline() hands calm_sea.gd its footprint for the lines on the water.
## Nothing bobs: the crowd's seats are fixed.

const Pillows = preload("res://spectator_pillows.gd")

@export var half := Vector2(6.0, 6.0):       # m, the deck's half size (x, z)
	set(v):
		half = v
		changed()
@export var freeboard := 0.45:               # m from the water to the deck's top
	set(v):
		freeboard = v
		changed()
@export var board := 0.42:                   # m, a plank's width (planks run along x)
	set(v):
		board = v
		changed()
@export var fenders := 3:                     # tyres per side (0: none)
	set(v):
		fenders = v
		changed()
@export var cleats := 2:                      # per side
	set(v):
		cleats = v
		changed()
@export var bollards := true:                 # at the corners
	set(v):
		bollards = v
		changed()
@export_group("Raft")
@export var rows := 0:                        # spectator rows (0: none)
	set(v):
		rows = v
		changed()
@export var row_gap := 0.8:
	set(v):
		row_gap = v
		changed()
@export var step := 0.2:                      # m each row behind stands higher
	set(v):
		step = v
		changed()
@export var seat_gap := 0.72:
	set(v):
		seat_gap = v
		changed()
@export var moored := false:                  # two lines from its +Z edge to the nearest ties (cleats, bollards) of the nearest unmoored deck
	set(v):
		moored = v
		changed()

const DECK := 0.14         # m, plank + joists
const FLOAT_R := 0.26      # m, the pipe floats' radius
const FLOAT_IN := 0.25     # m in from the edge


func _make(v: Node) -> void:
	var water := -freeboard
	# underlay: what shows between the planks, and the rim's body
	put_box(v, Vector3(half.x * 2.0 - 0.06, DECK - 0.03, half.y * 2.0 - 0.06), "shade",
		Transform3D(Basis(), Vector3(0, -DECK * 0.5 - 0.02, 0)), 0.01, 0.0)
	# planks, one mesh: along x, a thin gap between
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var n := maxi(int(round(half.y * 2.0 / board)), 1)
	var bw := half.y * 2.0 / n
	for i in n:
		var z := -half.y + bw * (i + 0.5)
		VenueMesh.box_into(st, Vector3(0, -0.02, z), Vector3(half.x - 0.08, 0, 0), Vector3(0, 0.02, 0), Vector3(0, 0, bw * 0.5 - 0.012))
	var planks := st.commit()
	var pm := put_mesh(planks, _toon(v, "wood_light", 0.0))
	pm.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	# the rim: four timbers round the edge, their tops flush with the planks
	var rim := 0.12
	for s in [-1.0, 1.0]:
		put_box(v, Vector3(half.x * 2.0, DECK + 0.02, rim), "wood", Transform3D(Basis(), Vector3(0, -DECK * 0.5 + 0.01, s * (half.y - rim * 0.5))), 0.02, 0.012)
		put_box(v, Vector3(rim, DECK + 0.02, half.y * 2.0 - rim * 2.0), "wood", Transform3D(Basis(), Vector3(s * (half.x - rim * 0.5), -DECK * 0.5 + 0.01, 0)), 0.02, 0.012)
	# pipe floats under each edge, half under water
	var fy := water + 0.04
	for s in [-1.0, 1.0]:
		_pipe(v, Vector3(-half.x + FLOAT_IN, fy, s * (half.y - FLOAT_IN)), Vector3(half.x - FLOAT_IN, fy, s * (half.y - FLOAT_IN)))
		_pipe(v, Vector3(s * (half.x - FLOAT_IN), fy, -half.y + FLOAT_IN), Vector3(s * (half.x - FLOAT_IN), fy, half.y - FLOAT_IN))
	# tyre fenders on the rim, facing out
	for side in 4:
		var out := _out(side)
		var along := Vector3(-out.z, 0, out.x)
		var ext := half.x if absf(out.x) < 0.5 else half.y      # half the side's length
		var dist := half.y if absf(out.x) < 0.5 else half.x     # centre to the side
		for k in fenders:
			var u := (float(k) + 0.5) / fenders * 2.0 - 1.0
			var at := out * (dist + 0.09) + along * u * ext * 0.8 + Vector3(0, -DECK * 0.5 - 0.06, 0)
			var tyre := TorusMesh.new()
			tyre.inner_radius = 0.13
			tyre.outer_radius = 0.27
			tyre.rings = 24
			tyre.ring_segments = 10
			var b := Basis(along, out, along.cross(out))     # the torus's axis (its local y) along `out`
			put_mesh(tyre, _toon(v, "deep", 0.01), Transform3D(b, at))
		# cleats along the edge
		for k in cleats:
			var u := ((float(k) + 0.5) / cleats * 2.0 - 1.0) * 0.55
			_cleat(v, out * (dist - 0.22) + along * u * ext, along)
	if bollards:
		for sx in [-1.0, 1.0]:
			for sz in [-1.0, 1.0]:
				_bollard(v, Vector3(sx * (half.x - 0.32), 0, sz * (half.y - 0.32)))
	# the camera slides over the deck and its floats (it can go under the sea round them)
	var bx := BoxShape3D.new()
	var depth := freeboard + FLOAT_R + 0.05
	bx.size = Vector3(half.x * 2.0 + 0.2, depth, half.y * 2.0 + 0.2)
	collide([bx], [Transform3D(Basis(), Vector3(0, -depth * 0.5, 0))])
	_seats_draw(v)
	if moored:
		_moor(v)


func _out(side: int) -> Vector3:
	return [Vector3(0, 0, -1), Vector3(1, 0, 0), Vector3(0, 0, 1), Vector3(-1, 0, 0)][side]


## A float: a capped pipe from a to b, radius FLOAT_R.
func _pipe(v: Node, a: Vector3, b: Vector3) -> void:
	var len := (b - a).length()
	var prof := VenueMesh.cylinder_profile(FLOAT_R, -len * 0.5, len * 0.5, 0.08, 3)
	var ax := (b - a).normalized()
	var basis := Basis(Vector3.UP.cross(ax).normalized(), ax, Vector3.UP.cross(ax).normalized().cross(ax)).orthonormalized()
	var mi := put_lathe(v, prof, "shade", Transform3D(basis, (a + b) * 0.5), 0.012, 16)
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF


## A cleat: a low block with a horn bar along `along`.
func _cleat(v: Node, at: Vector3, along: Vector3) -> void:
	var b := Basis(along, Vector3.UP, along.cross(Vector3.UP)).orthonormalized()
	put_box(v, Vector3(0.12, 0.06, 0.08), "shade", Transform3D(b, at + Vector3(0, 0.03, 0)), 0.02, 0.008)
	put_box(v, Vector3(0.34, 0.045, 0.06), "shade", Transform3D(b, at + Vector3(0, 0.075, 0)), 0.02, 0.008)


## A short timber post with a coil of rope round it.
func _bollard(v: Node, at: Vector3) -> void:
	put_lathe(v, VenueMesh.cylinder_profile(0.12, 0.0, 0.5, 0.03, 3), "wood", Transform3D(Basis(), at), 0.012, 20)
	put_lathe(v, VenueMesh.cylinder_profile(0.15, 0.5, 0.56, 0.02, 2), "wood", Transform3D(Basis(), at), 0.012, 20)
	for k in 3:
		var coil := TorusMesh.new()
		coil.inner_radius = 0.12
		coil.outer_radius = 0.19
		coil.rings = 24
		coil.ring_segments = 8
		put_mesh(coil, _toon(v, "wood_light", 0.008), Transform3D(Basis(), at + Vector3(0, 0.16 + k * 0.07, 0)))


## Where lines can be made fast on this deck, in world space: each cleat's
## horn and each bollard's middle coil ({"at", "kind", "r": how far out from
## `at` a line leaves it}).
func ties() -> Array:
	var out: Array = []
	var xf := global_transform
	for side in 4:
		var o := _out(side)
		var along := Vector3(-o.z, 0, o.x)
		var ext := half.x if absf(o.x) < 0.5 else half.y
		var dist := half.y if absf(o.x) < 0.5 else half.x
		for k in cleats:
			var u := ((float(k) + 0.5) / cleats * 2.0 - 1.0) * 0.55
			out.append({"at": xf * (o * (dist - 0.22) + along * u * ext + Vector3(0, 0.1, 0)), "kind": "cleat", "r": 0.0})
	if bollards:
		for sx in [-1.0, 1.0]:
			for sz in [-1.0, 1.0]:
				out.append({"at": xf * Vector3(sx * (half.x - 0.32), 0.23, sz * (half.y - 0.32)), "kind": "bollard", "r": 0.17})
	return out


## The deck this one is moored to: the nearest that isn't moored and seats no one.
func _moored_to(v: Node) -> Node:
	var best: Node = null
	var bd := INF
	for p in v._parts(v, []):
		if p == self or not p.has_method("ties") or p.moored or p.rows > 0:
			continue
		var d := global_position.distance_to(p.global_position)
		if d < bd:
			bd = d
			best = p
	return best


## Two lines, each from a cleat on this deck's +Z edge (toward the ring) over
## the rim, sagging over the water, to the nearest tie on the platform.
func _moor(v: Node) -> void:
	var to := _moored_to(v)
	if to == null:
		return
	var ties: Array = to.ties()
	if ties.is_empty():
		return
	var inv := global_transform.affine_inverse()
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for s in [-1.0, 1.0]:
		var x: float = s * minf(half.x - 0.8, half.x * 0.6)
		_cleat(v, Vector3(x, 0, half.y - 0.22), Vector3.RIGHT)
		var a := Vector3(x, 0.1, half.y - 0.22)          # this deck's horn
		var a2 := Vector3(x, 0.05, half.y + 0.06)        # over its rim
		var wa := global_transform * a2
		var tie: Dictionary = ties[0]
		for t in ties:
			if wa.distance_to(t["at"]) < wa.distance_to(tie["at"]):
				tie = t
		var tw: Vector3 = tie["at"]
		var dir := Vector3(wa.x - tw.x, 0, wa.z - tw.z).normalized()
		var b := inv * (tw + dir * float(tie["r"]))                      # the tie
		# over the platform's rim: straight out from the tie until past its edge
		var rim_out: float = 0.3 if tie["kind"] == "cleat" else 0.45
		var b2 := inv * (tw + dir * rim_out + Vector3(0, -float(tw.y - to.global_position.y) + 0.05, 0))
		var pts := [a, a2]
		var segs := 12
		var span := a2.distance_to(b2)
		for i in range(1, segs):
			var f := float(i) / segs
			pts.append(a2.lerp(b2, f) + Vector3(0, -minf(0.35, span * 0.15) * 4.0 * f * (1.0 - f), 0))
		pts.append(b2)
		pts.append(b)
		for i in range(1, pts.size()):
			VenueMesh.tube_into(st, pts[i - 1], pts[i], 0.022, 6)
	put_mesh(st.commit(), _toon(v, "wood_light", 0.006))


func _row_z(r: int) -> float:
	return half.y - 0.55 - r * row_gap


func _row_offsets() -> Array:
	var out: Array = []
	var cnt := int(floor((half.x * 2.0 - 0.8) / seat_gap)) + 1
	var span := (cnt - 1) * seat_gap
	for i in cnt:
		out.append(-span * 0.5 + i * seat_gap)
	return out


## The risers the back rows sit on.
func _seats_draw(v: Node) -> void:
	for r in range(1, rows):
		var z0 := _row_z(r) + row_gap * 0.5
		var z1 := -half.y + 0.15
		put_box(v, Vector3(half.x * 2.0 - 0.5, step, z0 - z1), "wood_light",
			Transform3D(Basis(), Vector3(0, (r - 0.5) * step, (z0 + z1) * 0.5)), 0.02, 0.01)


## The spectators' cushions (spectator_pillows.gd's), each row its own group.
func pillows(group: int) -> Array:
	var out: Array = []
	if rows <= 0:
		return out
	var xf := global_transform
	var yaw := xf.basis.get_euler().y
	var k := 0
	for r in rows:
		for u in _row_offsets():
			var at: Vector3 = xf * Vector3(u, r * step, _row_z(r)) + Vector3(0, Pillows.CUSHION.y, 0)
			var score := maxf(absf(at.x), absf(at.z)) - 4.0 + Pillows.OFF_MIDDLE * absf(u) + r * 0.2
			out.append({"at": at, "yaw": yaw, "score": score, "group": group * 1000 + k, "kind": "row"})
			k += 1
	return out


## The footprint on the water (the floats' outer edge) for calm_sea.gd.
func waterline() -> Array:
	var xf := global_transform
	var c := xf.origin
	return [{"at": Vector2(c.x, c.z), "half": half - Vector2.ONE * (FLOAT_IN - FLOAT_R - 0.02),
		"yaw": xf.basis.get_euler().y, "round": FLOAT_R}]
