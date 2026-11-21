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
##
## place() sweeps from the point the camera aims at, afresh each frame: enough
## for ground, which only has an upper side. Things the camera can go round
## (Tide Hall's decks, floating with water under them) need follow(): the
## camera keeps its own position and moves from it, in short steps along the
## orbit's arc, sliding round edges like a body would. The orbit's caller then
## takes its angles back from where the camera got to (orbit_angles()), so a
## blocked drag doesn't pile up behind an obstacle.

const LAYER := 1 << 19      # physics layer 20: camera-only colliders
const RADIUS := 0.12        # the camera's sphere, so the near plane stays clear of the surface
const BOUNCES := 4
const SKIN := 0.015         # m a stopped sphere backs off the surface it hit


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
	return slide(world, pivot, desired)


## The camera's sphere moved from `from` toward `to`, stopping against and
## sliding along whatever is in the way. `from` must be clear.
static func slide(world: World3D, from: Vector3, to: Vector3) -> Vector3:
	if world == null:
		return to
	var space := world.direct_space_state
	var sphere := SphereShape3D.new()
	sphere.radius = RADIUS
	var q := PhysicsShapeQueryParameters3D.new()
	q.shape = sphere
	q.collision_mask = LAYER
	q.margin = 0.01
	var pos := from
	var motion := to - from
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
		pos += n * SKIN      # off the surface, or the next sweep along it counts as a hit straight away
	return pos


const ARC_STEP := 0.06        # rad of orbit per step (and ARC_STEP_M m of distance)
const ARC_STEP_M := 0.25
const MAX_STEPS := 48


## The orbit camera moved from where it is, `pos`, toward the spot `yaw`,
## `pitch`, `dist` round `target` (as the viewers' offsets: yaw 0 on +Z,
## negative pitch above), in steps along the arc between them, sliding round
## what's in the way. `pos` null (the first frame), or inside a collider
## (colliders rebuilt, a venue swapped): placed afresh from the target.
static func follow(world: World3D, pos, target: Vector3, yaw: float, pitch: float, dist: float) -> Vector3:
	var want := target + orbit_offset(yaw, pitch, dist)
	if world == null:
		return want
	if pos == null or _inside(world, pos):
		return place(world, target, want)
	var p: Vector3 = pos
	var a := orbit_angles(p - target, yaw)
	var dy := wrapf(yaw - a.x, -PI, PI)
	var dp := pitch - a.y
	var dd := dist - a.z
	var n := clampi(int(ceil(maxf(maxf(absf(dy), absf(dp)) / ARC_STEP, absf(dd) / ARC_STEP_M))), 1, MAX_STEPS)
	for i in range(1, n + 1):
		var f := float(i) / n
		var way := target + orbit_offset(a.x + dy * f, a.y + dp * f, a.z + dd * f)
		p = slide(world, p, way)
	return p


## The viewers' orbit offset.
static func orbit_offset(yaw: float, pitch: float, dist: float) -> Vector3:
	return Vector3(cos(pitch) * sin(yaw), -sin(pitch), cos(pitch) * cos(yaw)) * dist


## (yaw, pitch, dist) of an offset from the target, yaw taken the short way
## from `near_yaw` (so it stays continuous with the caller's).
static func orbit_angles(off: Vector3, near_yaw := 0.0) -> Vector3:
	var d := off.length()
	if d < 1e-5:
		return Vector3(near_yaw, 0.0, 0.0)
	var yaw := atan2(off.x, off.z)
	yaw = near_yaw + wrapf(yaw - near_yaw, -PI, PI)
	return Vector3(yaw, -asin(clampf(off.y / d, -1.0, 1.0)), d)


static func _inside(world: World3D, pos: Vector3) -> bool:
	var sphere := SphereShape3D.new()
	sphere.radius = RADIUS * 0.9
	var q := PhysicsShapeQueryParameters3D.new()
	q.shape = sphere
	q.collision_mask = LAYER
	q.transform = Transform3D(Basis(), pos)
	return not world.direct_space_state.intersect_shape(q, 1).is_empty()
