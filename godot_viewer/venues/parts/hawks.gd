@tool
extends "res://venues/venue_part.gd"
## Hawks circling high over the ring (Cyclone Hall): `count` birds, each on its
## own circle round this node's vertical (radius, height, speed from `rings`),
## banked into the turn, the circle's centre wandering slowly, the height
## breathing. They mostly glide on raised wings, now and then flapping a few
## beats (a burst at a hashed moment every `flap_every` s or so). A flat
## Memphis silhouette: a body, two long fingered wings and a fanned tail, in
## two tones, outlined. Closed form in the replay clock (update), so scrubbing
## works.

## per hawk: radius m, height m over this node, speed m/s (< 0: the other way round)
@export var rings := [Vector3(15.0, 26.0, 8.5), Vector3(21.0, 31.0, 9.5)]:
	set(v):
		rings = v
		changed()
@export var span := 1.25:                    # m wingtip to wingtip
	set(v):
		span = v
		changed()
@export var bank := 0.32                     # rad into the turn
@export var dihedral := 0.14                 # rad the wings are raised gliding
@export var flap_every := 9.0                # s, on average
@export var flap_beats := 4.0
@export var flap_rate := 1.6                 # beats a second
@export var wander := 4.0                    # m the circle's centre drifts
@export var role := "rock_shade"
@export var under_role := "rock"

var _birds: Array = []      # [root Node3D, left wing pivot, right wing pivot]
var _driven := false


func _make(v: Node) -> void:
	_birds.clear()
	for i in rings.size():
		var root := Node3D.new()
		root.name = "Hawk%d" % i
		put(root)
		var was := into
		into = root
		var body := VenueMesh.lathe(PackedVector2Array([Vector2(0, -0.32), Vector2(0.05, -0.26), Vector2(0.075, -0.05),
			Vector2(0.06, 0.14), Vector2(0.045, 0.22), Vector2(0, 0.3)]), 10)
		put_mesh(body, _toon(v, role, 0.0), Transform3D(Basis(Vector3(1, 0, 0), -PI * 0.5), Vector3.ZERO), 0.008, v)
		var tail := VenueMesh.prism(PackedVector2Array([Vector2(-0.03, 0), Vector2(0.03, 0), Vector2(0.11, 0.24), Vector2(-0.11, 0.24)]), 0.01)
		put_mesh(tail, _toon(v, under_role, 0.0), Transform3D(Basis(Vector3(1, 0, 0), PI * 0.5), Vector3(0, 0, 0.2)), 0.008, v)
		var pivots: Array = []
		for side in [-1.0, 1.0]:
			var piv := Node3D.new()
			piv.position = Vector3(side * 0.05, 0.02, -0.04)
			into.add_child(piv)
			into = piv
			var s := span * 0.5
			# a long wing, broad at the arm, fingered at the hand (x out, z back)
			var poly := PackedVector2Array([Vector2(0, -0.08), Vector2(s * 0.45, -0.11), Vector2(s * 0.8, -0.07),
				Vector2(s, 0.0), Vector2(s * 0.93, 0.05), Vector2(s * 0.97, 0.08), Vector2(s * 0.86, 0.1),
				Vector2(s * 0.88, 0.14), Vector2(s * 0.74, 0.14), Vector2(s * 0.45, 0.15), Vector2(0, 0.12)])
			if side < 0.0:
				for k in poly.size():
					poly[k].x = -poly[k].x
			var wing := VenueMesh.prism(poly, 0.012)
			put_mesh(wing, _toon(v, role, 0.0), Transform3D(Basis(Vector3(1, 0, 0), PI * 0.5), Vector3.ZERO), 0.008, v)
			into = root
			pivots.append(piv)
		into = was
		_birds.append([root, pivots[0], pivots[1]])


func _hash(n: float) -> float:
	return fposmod(sin(n * 12.9898 + 4.1414) * 43758.5453, 1.0)


func update(t: float) -> void:
	_driven = true
	for i in _birds.size():
		var b: Array = _birds[i]
		var r: Vector3 = rings[i]
		var w := r.z / r.x
		var ph := float(i) * 2.4 + 0.7
		var a := t * w + ph
		var c := Vector3(sin(t * 0.031 + ph) * wander, 0, cos(t * 0.023 + ph * 1.7) * wander)
		var h := r.y + 1.5 * sin(t * 0.11 + ph)
		var pos := c + Vector3(cos(a) * r.x, h, sin(a) * r.x)
		var vel := Vector3(-sin(a), 0, cos(a)) * signf(w)
		var root: Node3D = b[0]
		# the body's -Z ahead, banked toward the centre
		var fwd := vel.normalized()
		var basis := Basis.looking_at(fwd, Vector3.UP)
		basis = basis * Basis(Vector3(0, 0, 1), -bank * signf(w))
		root.transform = Transform3D(basis, pos)
		# wings: glide raised, or a burst of beats
		var per := flap_every
		var cyc := floorf((t + ph * 3.0) / per)
		var t0 := cyc * per + _hash(cyc * 3.7 + i) * (per - flap_beats / flap_rate) - ph * 3.0
		var u := t - t0
		var beat := 0.0
		if u > 0.0 and u < flap_beats / flap_rate:
			var env := sin(PI * u / (flap_beats / flap_rate))
			beat = 0.55 * sin(TAU * flap_rate * u) * env
		var lift := dihedral + beat
		(b[1] as Node3D).rotation = Vector3(0, 0, -lift)
		(b[2] as Node3D).rotation = Vector3(0, 0, lift)


func _process(_delta: float) -> void:
	if not _driven and not _birds.is_empty():
		update(Time.get_ticks_msec() / 1000.0)
		_driven = false
