extends RefCounted
## Collide-and-slide for the orbit cameras: rather than passing through the
## ground or the dohyo, the camera stops against them and slides along their
## surface.
##
## The ground scenes (dohyo.gd, flat_ground.gd, walk_lab.gd) give themselves
## static colliders on LAYER, a layer only the camera looks at, so nothing
## else (there is no other physics in the viewer) ever touches them. Each
## frame the camera's wanted position is reached by sweeping a small sphere
## from the point it aims at: on a hit it goes as far as it can, the rest of
## the move loses its part along the surface's normal, and the sweep carries
## on from there (a few times, for corners such as the dohyo's top edge).

const LAYER := 1 << 19      # physics layer 20: camera-only colliders
const RADIUS := 0.12        # the camera's sphere, so the near plane stays clear of the surface
const BOUNCES := 4


## A StaticBody3D on the camera's layer holding `shapes` (Shape3D, each with an
## optional Transform3D in `xforms`), added under `parent`.
static func add_collider(parent: Node3D, shapes: Array, xforms: Array = []) -> StaticBody3D:
	var body := StaticBody3D.new()
	body.name = "CameraCollider"
	body.collision_layer = LAYER
	body.collision_mask = 0
	for i in shapes.size():
		var cs := CollisionShape3D.new()
		cs.shape = shapes[i]
		if i < xforms.size():
			cs.transform = xforms[i]
		body.add_child(cs)
	parent.add_child(body)
	return body


## A flat floor at height `y`, the whole plane.
static func floor_shape(y: float) -> Array:
	var w := WorldBoundaryShape3D.new()
	w.plane = Plane(Vector3.UP, y)
	return [w]


## Where the camera goes: `desired`, unless the ground is in the way of a
## sphere swept there from `pivot` (the point it orbits), in which case it
## slides along the ground instead. `pivot` must be clear of the ground.
static func place(world: World3D, pivot: Vector3, desired: Vector3) -> Vector3:
	if world == null:
		return desired
	var space := world.direct_space_state
	var sphere := SphereShape3D.new()
	sphere.radius = RADIUS
	var q := PhysicsShapeQueryParameters3D.new()
	q.shape = sphere
	q.collision_mask = LAYER
	q.margin = 0.01
	var pos := pivot
	var motion := desired - pivot
	for _i in BOUNCES:
		if motion.length_squared() < 1e-8:
			break
		q.transform = Transform3D(Basis(), pos)
		q.motion = motion
		var frac := space.cast_motion(q)     # [safe, unsafe]; [1, 1] for no hit
		if frac[0] >= 1.0:
			pos += motion
			break
		pos += motion * frac[0]
		# the surface's normal where the sphere would first touch it
		q.transform = Transform3D(Basis(), pos + motion * frac[1])
		q.motion = Vector3.ZERO
		var rest := space.get_rest_info(q)
		if rest.is_empty():
			pos += motion * (frac[1] - frac[0])
			motion *= 1.0 - frac[1]
			continue
		var n: Vector3 = rest["normal"]
		motion = (motion * (1.0 - frac[0])).slide(n)
	return pos
