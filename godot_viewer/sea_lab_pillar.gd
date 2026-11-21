@tool
extends "res://venues/venue_part.gd"
## The sea lab's square pillar (sea_lab.gd): a toon box standing through the
## water, `size` across, `height` tall with `below` of it under the surface,
## handing calm_sea.gd its waterline.

@export var size := 1.0
@export var height := 3.0
@export var below := 1.5


func _make(v: Node) -> void:
	put_box(v, Vector3(size, height, size), "base", Transform3D(Basis(), Vector3(0, height * 0.5 - below, 0)), 0.02, 0.012)


func waterline() -> Array:
	var c := global_position
	return [{"at": Vector2(c.x, c.z), "half": Vector2(size, size) * 0.5, "yaw": global_rotation.y, "round": 0.02}]
