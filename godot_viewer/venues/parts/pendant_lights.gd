@tool
extends "res://venues/venue_part.gd"
## Modern spherical pendant lights (reusable): a glowing globe on a thin cable
## under a small ceiling cap, each hung from a node of the dome (`dome`,
## geodesic_dome.gd: every `every`-th vertex of `row`, starting at `offset`),
## or round a `ring` at `ceiling` m when there is none. The drops vary between
## `drop` (by a hash per lamp), so the globes stand at a few heights. The
## globes are unshaded near-white (the `globe_role`, lifted by `glow`) with an
## ink outline; `light_energy` > 0 adds a faint OmniLight in each.
## With `over` (a part with pillows(), e.g. bleachers.gd) and `above` > 0 the
## drops are set by the crowd instead: each globe's bottom hangs `above` m (plus
## up to `above_spread`, by the same hash) over the seated heads under it (the
## highest seat within SEAT_NEAR m of it, else within twice that, else the
## nearest).

@export var dome: NodePath:
	set(v):
		dome = v
		changed()
@export var row := 3:
	set(v):
		row = v
		changed()
@export var every := 1:
	set(v):
		every = maxi(v, 1)
		changed()
@export var offset := 0:
	set(v):
		offset = v
		changed()
@export var count := 8:                  # round the ring, without a dome
	set(v):
		count = v
		changed()
@export var ring := 9.0:
	set(v):
		ring = v
		changed()
@export var ceiling := 14.0:
	set(v):
		ceiling = v
		changed()
@export var drop := Vector2(3.0, 5.0):    # m of cable, shortest and longest
	set(v):
		drop = v
		changed()
@export var globe := Vector2(0.32, 0.45): # m radius, smallest and largest
	set(v):
		globe = v
		changed()
@export var globe_role := "paper"
@export var glow := 1.06
@export var cap_role := "shade"
@export var light_energy := 0.0
@export var light_range := 4.0
@export var cable_radius := 0.02         # m: the taut cable (4 cm thick)
@export var shadows := false:            # caps, collars, cables and globes cast shadows (off: none, so no stray blobs on the clay)
	set(v):
		shadows = v
		changed()
@export var over: NodePath:              # the stands whose crowd sets the drops (pillows())
	set(v):
		over = v
		changed()
@export var above := 0.0:                # m from the heads under it to a globe's bottom (0: use `drop`)
	set(v):
		above = v
		changed()
@export var above_spread := 0.8:         # m more, at most, by a hash per lamp
	set(v):
		above_spread = v
		changed()

const SEAT_NEAR := 2.0     # m round a lamp to look for the seats under it
const HEAD := 1.0          # m from a seat's cushion to a seated spectator's crown


## Height (this node's frame) of the seated heads under `at`, or NAN.
func _heads_under(at: Vector3, seats: Array) -> float:
	var best := -INF
	var near := INF
	var near_y := NAN
	for s in seats:
		var d := Vector2(s.x - at.x, s.z - at.z).length()
		if d < SEAT_NEAR:
			best = maxf(best, s.y)
		if d < near:
			near = d
			near_y = s.y
	if best > -INF:
		return best + HEAD
	# none right under it (over a stairwell or a gap): the highest seat within twice the reach
	for s in seats:
		if Vector2(s.x - at.x, s.z - at.z).length() < SEAT_NEAR * 2.0:
			best = maxf(best, s.y)
	return (best if best > -INF else near_y) + HEAD


func _points() -> PackedVector3Array:
	var out := PackedVector3Array()
	if not dome.is_empty() and has_node(dome):
		var d := get_node(dome)
		var xf: Transform3D = global_transform.affine_inverse() * d.global_transform
		var pts: PackedVector3Array = d.rows(row)
		# in order round the dome, so `every` spaces them evenly
		var list := Array(pts)
		list.sort_custom(func(a, b): return atan2(a.x, -a.z) < atan2(b.x, -b.z))
		for i in list.size():
			if (i - offset) % every == 0:
				var at: Vector3 = d.hang_point(list[i]) if d.has_method("hang_point") else list[i]
				out.append(xf * at)
		return out
	for i in count:
		var a := TAU * i / count
		out.append(Vector3(sin(a) * ring, ceiling, -cos(a) * ring))
	return out


func _make(v: Node) -> void:
	var gm: StandardMaterial3D = v.glow_mat(globe_role, glow)
	var o := ShaderMaterial.new()
	o.shader = Style.shader("outline")
	o.set_shader_parameter("color", v.ink())
	o.set_shader_parameter("width", 0.012)
	gm.next_pass = o
	var cable := SurfaceTool.new()
	cable.begin(Mesh.PRIMITIVE_TRIANGLES)
	var seats: Array = []
	if above > 0.0 and not over.is_empty() and has_node(over):
		var inv := global_transform.affine_inverse()
		for pl in get_node(over).pillows(0):
			seats.append(inv * (pl["at"] as Vector3))
	var i := 0
	for top in _points():
		var h := fposmod(sin(float(i) * 78.233 + 1.3) * 43758.5453, 1.0)
		var cl := lerpf(drop.x, drop.y, h)
		var r := lerpf(globe.x, globe.y, fposmod(h * 7.13, 1.0))
		if not seats.is_empty():
			var heads := _heads_under(top, seats)
			if not is_nan(heads):
				cl = maxf(top.y - (heads + above + above_spread * h + r), 0.5)
		var at := top + Vector3(0, -cl, 0)
		VenueMesh.tube_into(cable, top + Vector3(0, -0.15, 0), at + Vector3(0, r + 0.12, 0), cable_radius, 8)
		# the ceiling cap and the globe's collar
		var cap := put_lathe(v, VenueMesh.cylinder_profile(0.09, -0.16, 0.0, 0.02), cap_role, Transform3D(Basis(), top), 0.008, 12)
		cap.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if shadows else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		_soften(cap, v)
		var collar := put_lathe(v, VenueMesh.cylinder_profile(0.07, 0.0, 0.14, 0.02), cap_role, Transform3D(Basis(), at + Vector3(0, r - 0.03, 0)), 0.008, 12)
		collar.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if shadows else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		_soften(collar, v)
		var sm := SphereMesh.new()
		sm.radius = r
		sm.height = r * 2.0
		sm.radial_segments = 24
		sm.rings = 12
		var mi := put_mesh(sm, gm, Transform3D(Basis(), at))
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if shadows else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		_soften(mi, v)
		if light_energy > 0.0:
			var l := OmniLight3D.new()
			l.light_color = v.tone(globe_role)
			l.light_energy = light_energy
			l.omni_range = light_range
			l.shadow_enabled = false
			put(l, Transform3D(Basis(), at))
		i += 1
	var cm := put_mesh(cable.commit(), _toon(v, cap_role, 0.0), Transform3D.IDENTITY, 0.006, v)
	cm.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if shadows else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_soften(cm, v)


## On a split sun (venue.gd soft_share), a shadow-casting mesh goes on its
## soft layer: its shadows only take away the faint share.
func _soften(mi: GeometryInstance3D, v: Node) -> void:
	if shadows and v and v.has_method("soft_layer") and v.soft_layer() != 0:
		mi.layers = v.soft_layer()
