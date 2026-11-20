@tool
extends "res://venues/venue_part.gd"
## An empty throne on a stepped dais, facing local +Z, standing on this node's
## origin: a tall back whose top is a crown of three rounded points, framed in
## gold, on a wide seat with arms.

@export var steps := 3:
	set(v):
		steps = v
		changed()
@export var step := Vector2(0.18, 0.45):   # each step's rise and tread
	set(v):
		step = v
		changed()
@export var width := 2.6:                 # the top of the dais
	set(v):
		width = v
		changed()
@export var back_height := 2.2:
	set(v):
		back_height = v
		changed()


func _make(v: Node) -> void:
	var y := 0.0
	for i in steps:
		var w := width + 2.0 * step.y * (steps - 1 - i)
		var d := width * 0.8 + 2.0 * step.y * (steps - 1 - i)
		put_box(v, Vector3(w, step.x, d), "shade" if i % 2 == 0 else "deep", Transform3D(Basis(), Vector3(0, y + step.x * 0.5, 0)), 0.03, 0.012)
		y += step.x
	# a runner down the front of the steps
	var run := put_box(v, Vector3(0.9, 0.02, step.y * steps + 0.2), "strong",
		Transform3D(Basis(Vector3.RIGHT, -atan2(step.x * steps, step.y * steps)), Vector3(0, y * 0.5 + 0.02, width * 0.4 + step.y * steps * 0.5 - 0.1)), 0.01, 0.0)
	run.name = "Runner"
	var seat_y := y + 0.45
	var depth := 0.75
	# seat, cushion, legs
	put_box(v, Vector3(1.2, 0.16, depth), "gold_deep", Transform3D(Basis(), Vector3(0, seat_y - 0.08, 0.05)), 0.03, 0.012)
	put_box(v, Vector3(1.05, 0.14, depth - 0.1), "strong", Transform3D(Basis(), Vector3(0, seat_y + 0.07, 0.07)), 0.06, 0.012)
	for sx in [-0.5, 0.5]:
		for sz in [-0.25, 0.3]:
			put_box(v, Vector3(0.12, seat_y - 0.16, 0.12), "gold_deep", Transform3D(Basis(), Vector3(sx, y + (seat_y - 0.16) * 0.5, sz + 0.05)), 0.03, 0.01)
	# arms
	for sx in [-0.62, 0.62]:
		put_box(v, Vector3(0.16, 0.12, depth), "gold", Transform3D(Basis(), Vector3(sx, seat_y + 0.42, 0.05)), 0.05, 0.012)
		put_box(v, Vector3(0.1, 0.36, 0.1), "gold_deep", Transform3D(Basis(), Vector3(sx, seat_y + 0.2, depth * 0.5 - 0.02)), 0.03, 0.01)
	# the back: a crown silhouette, gold, with a plain panel inset
	var crown := _crown(1.3, back_height)
	put_mesh(VenueMesh.prism(crown, 0.14), _toon(v, "gold", 0.0), Transform3D(Basis(), Vector3(0, seat_y - 0.05, -depth * 0.5 + 0.02)), 0.014, v)
	# (a plain panel arched on top, under the crown's dips: the points stay all gold)
	var ih := back_height * 0.7 - 0.1
	var inner := PackedVector2Array([Vector2(-0.5, 0), Vector2(0.5, 0)])
	for k in 13:    # a gentle arch over the top, right to left
		var x := lerpf(0.5, -0.5, k / 12.0)
		inner.append(Vector2(x, ih - 0.12 + 0.12 * sqrt(1.0 - 4.0 * x * x)))
	put_mesh(VenueMesh.prism(inner, 0.06), _toon(v, "strong", 0.0), Transform3D(Basis(), Vector3(0, seat_y + 0.1, -depth * 0.5 + 0.1)), 0.0, v)
	for tip in _tips(1.3, back_height):
		put_lathe(v, _ball(0.07), "gold", Transform3D(Basis(), Vector3(tip.x, seat_y - 0.05 + tip.y + 0.05, -depth * 0.5 + 0.02)), 0.01, 16)
	var b := BoxShape3D.new()
	b.size = Vector3(width + 2.0 * step.y * steps, seat_y + back_height, width)
	collide([b], [Transform3D(Basis(), Vector3(0, b.size.y * 0.5, 0))])


## A crown-topped back, `w` wide and `h` tall, in XY from y = 0 up: straight
## sides up to the shoulder, then three points (the middle one tallest) with
## round dips between them.
static func _crown(w: float, h: float) -> PackedVector2Array:
	var hw := w * 0.5
	var shoulder := h * 0.7
	var dip := h * 0.76
	var p := PackedVector2Array([Vector2(-hw, 0), Vector2(hw, 0), Vector2(hw, shoulder), Vector2(hw * 0.92, h * 0.88)])
	# right dip, the middle point, left dip; the outline runs right to left
	# along the top, so each dip's arc goes from its right end to its left
	for side in [1.0, -1.0]:
		var c := Vector2(side * hw * 0.46, dip + h * 0.02)
		var r := hw * 0.3
		for k in 7:
			var a := lerpf(0.15, PI - 0.15, k / 6.0)
			p.append(c + Vector2(r * cos(a), -r * 0.35 * sin(a)))
		if side > 0.0:
			p.append(Vector2(0, h))
	p.append(Vector2(-hw * 0.92, h * 0.88))
	p.append(Vector2(-hw, shoulder))
	return p


## Where _crown()'s three points are, for their gold balls.
static func _tips(w: float, h: float) -> Array:
	var hw := w * 0.5
	return [Vector2(hw * 0.92, h * 0.88), Vector2(0, h), Vector2(-hw * 0.92, h * 0.88)]


static func _ball(r: float) -> PackedVector2Array:
	var p := PackedVector2Array()
	for k in 9:
		var a := PI * k / 8.0
		p.append(Vector2(r * sin(a), -r * cos(a)))
	return p
