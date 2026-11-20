@tool
extends "res://venues/venue_part.gd"
## A taiko drum lying on its side on a low stand, its heads facing local ±X,
## standing on this node's origin.

@export var radius := 0.42          # the heads
@export var length := 0.85:
	set(v):
		length = v
		changed()
@export var bulge := 0.12:         # the barrel's swell past the heads
	set(v):
		bulge = v
		changed()
@export var lift := 0.55:          # m from the floor to the barrel's axis, past its radius
	set(v):
		lift = v
		changed()
@export var body := "strong":
	set(v):
		body = v
		changed()


func _make(v: Node) -> void:
	var r := radius
	var R := r + bulge
	var h := length * 0.5
	var axis_y := R + lift
	var lie := Basis(Vector3.BACK, PI / 2.0)
	var at := Vector3(0, axis_y, 0)
	# the barrel: a swell between two rims
	var prof := PackedVector2Array([Vector2(0, -h)])
	for k in 13:
		var s := float(k) / 12.0
		prof.append(Vector2(r + bulge * sin(PI * s), lerpf(-h + 0.02, h - 0.02, s)))
	prof.append(Vector2(0, h))
	put_lathe(v, prof, body, Transform3D(lie, at), 0.014, 40)
	# heads and their rims of tacks
	for s in [1.0, -1.0]:
		var c := lie * Vector3(0, s * h, 0) + at
		put_lathe(v, VenueMesh.cylinder_profile(r + 0.03, -0.035, 0.035, 0.02), "tint", Transform3D(lie, c), 0.012, 40)
		put_lathe(v, VenueMesh.cylinder_profile(r + 0.05, -0.015, 0.015, 0.012), "deep",
			Transform3D(lie, c - lie * Vector3(0, s * 0.07, 0)), 0.008, 40)
		for i in 16:
			var a := TAU * i / 16.0
			var p := c - lie * Vector3(0, s * 0.11, 0) + Vector3(0, cos(a), sin(a)) * (r + 0.012 + bulge * sin(PI * 0.11 / length))
			put_lathe(v, _stud(0.025), "gold", Transform3D(Basis(), p), 0.0, 8)
	# a gold cord round the middle
	put_lathe(v, VenueMesh.cylinder_profile(R + 0.012, -0.035, 0.035, 0.02), "gold", Transform3D(lie, at), 0.01, 40)
	# the stand: two crossed legs under each end, a rail between them
	for s in [1.0, -1.0]:
		for t in [1.0, -1.0]:
			var lean := Basis(Vector3.RIGHT, t * 0.45)
			var leg_h := axis_y * 0.95 / cos(0.45)
			var mid := Vector3(s * h * 0.62, axis_y * 0.475, 0)
			put_box(v, Vector3(0.08, leg_h, 0.08), "wood", Transform3D(lean, mid), 0.02, 0.01)
	put_box(v, Vector3(length * 1.3, 0.07, 0.07), "wood", Transform3D(Basis(), Vector3(0, 0.12, 0)), 0.02, 0.01)
	var cyl := CylinderShape3D.new()
	cyl.radius = R
	cyl.height = length
	collide([cyl], [Transform3D(lie, at)])


static func _stud(r: float) -> PackedVector2Array:
	var p := PackedVector2Array()
	for k in 5:
		var a := PI * k / 4.0
		p.append(Vector2(r * sin(a), -r * cos(a)))
	return p
