@tool
extends "res://venues/venue_part.gd"
## A straight row of cushions for the crowd (crowd.gd draws them and the
## seater fills them), centred on this node along its local X, the sitters
## facing its local +Z (turn the node to face the ring). The node sits on
## whatever surface they sit on: the floor, a platform's top, a wall's top.
## `aisle`: a gap this wide kept clear in the middle (a hanamichi). In the
## editor it draws its cushions, to place it by.

const Pillows = preload("res://spectator_pillows.gd")

@export var count := 10:
	set(v):
		count = v
		changed()
@export var gap := 0.72:            # m between cushions
	set(v):
		gap = v
		changed()
@export var aisle := 0.0:           # m kept clear in the middle (whole width)
	set(v):
		aisle = v
		changed()
@export var bias := 0.0             # m added to every cushion's score (the seater fills low scores first)


func _offsets() -> Array:
	var out: Array = []
	var span := (count - 1) * gap
	for i in count:
		var u := -span * 0.5 + i * gap
		if aisle > 0.0 and absf(u) < aisle * 0.5:
			continue
		out.append(u)
	return out


## The cushions as spectator_pillows.gd's, all in seater group `group`
## (each a group of its own would do too: rows fill one by one).
func pillows(group: int) -> Array:
	var xf := global_transform
	var yaw := xf.basis.get_euler().y
	var out: Array = []
	var k := 0
	for u in _offsets():
		var at: Vector3 = xf * Vector3(u, 0, 0) + Vector3(0, Pillows.CUSHION.y, 0)
		var flat := Vector2(at.x, at.z)
		var score := maxf(absf(flat.x), absf(flat.y)) - 4.0 + Pillows.OFF_MIDDLE * absf(u) + bias + maxf(at.y + 0.5, 0.0) * 0.5
		out.append({"at": at, "yaw": yaw, "score": score, "group": group * 1000 + k, "kind": "row"})
		k += 1
	return out


func _make(v: Node) -> void:
	if not Engine.is_editor_hint():
		return
	for u in _offsets():
		put_box(v, Pillows.CUSHION, "strong", Transform3D(Basis(), Vector3(u, Pillows.CUSHION.y * 0.5, 0)), 0.03, 0.0)
	put_box(v, Vector3(0.08, 0.02, 0.4), "gold", Transform3D(Basis(), Vector3(0, 0.08, 0.3)), 0.01, 0.0)
