@tool
extends "res://venues/venue_part.gd"
## A rounded box standing on this node's origin (its base centre): platforms,
## steps, daises, wall panels. `collides`: the camera slides off it.

@export var size := Vector3(2, 0.45, 1):
	set(v):
		size = v
		changed()
@export var role := "wood":
	set(v):
		role = v
		changed()
@export var round := 0.04:
	set(v):
		round = v
		changed()
@export var outline := 0.012:
	set(v):
		outline = v
		changed()
@export var collides := true


func _make(v: Node) -> void:
	put_box(v, size, role, Transform3D(Basis(), Vector3(0, size.y * 0.5, 0)), round, outline)
	if collides:
		var b := BoxShape3D.new()
		b.size = size
		collide([b], [Transform3D(Basis(), Vector3(0, size.y * 0.5, 0))])
