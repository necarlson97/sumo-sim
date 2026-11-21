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
@export var smoke_floor := true     # smoke_trails.gd rides over its top (if it's under a metre tall)


func _make(v: Node) -> void:
	put_box(v, size, role, Transform3D(Basis(), Vector3(0, size.y * 0.5, 0)), round, outline)
	if collides:
		var b := BoxShape3D.new()
		b.size = size
		collide([b], [Transform3D(Basis(), Vector3(0, size.y * 0.5, 0))])


## Raised ground for the smoke (smoke_trails.gd): [world xz Rect2, top y], or
## [] (not a floor, or too tall to be one). Axis-aligned: the box's footprint
## as if unrotated about Y but for quarter turns.
func raised_ground() -> Array:
	if not smoke_floor or size.y > 1.0:
		return []
	var xf := global_transform
	var a := xf * Vector3(-size.x * 0.5, 0, -size.z * 0.5)
	var b := xf * Vector3(size.x * 0.5, 0, size.z * 0.5)
	var lo := Vector2(minf(a.x, b.x), minf(a.z, b.z))
	var hi := Vector2(maxf(a.x, b.x), maxf(a.z, b.z))
	return [Rect2(lo, hi - lo), (xf * Vector3(0, size.y, 0)).y]
