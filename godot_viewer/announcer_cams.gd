extends RefCounted
## Cameras that follow the wrestlers of a stage's replay (announcer_stage.gd
## makes a cam_<name> marker for each and moves it every frame, so `[cam: name]`
## eases to them like any marker).
##
##   equilateral_front / _back   level with the pair, to one side of the line
##                               between them (front: A on the left, B on the
##                               right; back: the other way round), at least
##                               EQ_MIN out
##   first_person_a / _b         from that wrestler's eyes, at the other
##   third_person_a / _b         behind and above that wrestler
##   over_shoulder_a / _b        behind that wrestler's right shoulder
##   eye_level_a / _b            facing that wrestler at their eye height, from
##                               beside the other
##   hip_level_a / _b            out from that wrestler's right hip, looking at the other
##   ground_level_a / _b         by that wrestler's right foot, looking up at the other
##
## Crowd cameras (crowd_view), when the replay's crowd is seated (a venue, or
## --crowd=): just in front of one spectator's face, watching the bout.
##
##   crowd                       anyone (not the shimpan)
##   crowd_east / _west / ...    someone on that side (north is -Z), within
##                               CROWD_SLICE of the compass point (wider, if
##                               nobody sits there)
##
## Who is seeded: the same seed, the same spectator, out of those with a clear
## view of the ring: no other head or chest within CROWD_CLEAR of the line to
## its centre, and none of the ground's (the venue's) meshes across a fan of
## lines over it (CROWD_FAN), so no pillar or wall fills the shot.
##
## Everything is a function of the replay clock (play_time): the points are
## tent-averaged over a short window of frames, so the cameras don't shake with
## every jolt, and scrubbing or rendering gives the same shot each time.

const WIN_HEAD := 0.08     # s either side averaged, for the eyes (close to the real head)
const WIN := 0.2           # ... for everything else
const EQ_MIN := 2.4        # m: the equilateral cameras' least distance from the pair
const CROWD_SIDES := {"crowd": Vector3.ZERO, "crowd_east": Vector3(1, 0, 0), "crowd_west": Vector3(-1, 0, 0),
	"crowd_north": Vector3(0, 0, -1), "crowd_south": Vector3(0, 0, 1)}
const CROWD_SLICE := 45.0  # degrees either side of a crowd camera's compass point
const CROWD_AHEAD := 0.25  # m in front of the head's centre (its radius ~0.13, idling ~0.01)
const CROWD_CLEAR := 0.2   # m: another's head or chest this near the sight line blocks it
const CROWD_EYE := 0.8     # m over the clay: the sight line's end, the ring's centre
const CROWD_FAN := [[0, 0], [-10, 0], [10, 0], [-20, 0], [20, 0], [0, 12], [-17, 10], [17, 10], [-12, -6], [12, -6]]   # degrees [right, up] off the line to the ring's centre: the lines checked, over most of the frame
const CROWD_REACH := 0.85  # of the way along each line checked for meshes (the mound itself is past it)
const CROWD_MAX_INST := 512   # a MultiMesh with more (grass, leaves) is left out of the check
const CROWD_FOV := 50.0
const CROWD_WIN := 0.6     # s either side the bout point is averaged over (a head following it)
const CROWD_FOLLOW := 0.75 # of the way from the ring's centre to the wrestlers it looks
const KINDS := ["first_person", "third_person", "over_shoulder", "eye_level", "hip_level", "ground_level"]


static func names() -> Array:
	var out: Array = ["equilateral_front", "equilateral_back"]
	for k in KINDS:
		for w in ["a", "b"]:
			out.append("%s_%s" % [k, w])
	return out


## name -> [origin, target, fov] in the replay host's frame, or {} when the
## replay hasn't two wrestlers.
static func solve(host: Node) -> Dictionary:
	var frames: Array = host.frames
	if frames.is_empty():
		return {}
	var data: Dictionary = host.replay
	var bodies: Array = data["bodies"]
	if not (bodies.has("a_pelvis") and bodies.has("b_pelvis")):
		return {}
	var geoms := {}
	for g in data["geoms"]:
		geoms[g["name"]] = g
	var dt: float = host.dt
	var t := clampf(float(host.play_time), 0.0, (frames.size() - 1) * dt)
	var pt := {}
	for w in ["a", "b"]:
		pt[w] = {
			"head": _point(frames, dt, t, bodies.find(w + "_head"), _gpos(geoms, w + "_head"), WIN_HEAD),
			"chest": _point(frames, dt, t, bodies.find(w + "_chest"), _gpos(geoms, w + "_chest"), WIN),
			"pelvis": _point(frames, dt, t, bodies.find(w + "_pelvis"), Vector3.ZERO, WIN),
			"foot_r": _point(frames, dt, t, bodies.find(w + "_foot_r"), Vector3.ZERO, WIN),
		}
	var out := {}
	var ab := _flat(pt["b"]["pelvis"] - pt["a"]["pelvis"])
	var sep := ab.length()
	var d_ab := ab / sep if sep > 1e-3 else Vector3(0, 0, 1)
	var mid: Vector3 = 0.5 * (pt["a"]["pelvis"] + pt["b"]["pelvis"])
	var side := d_ab.cross(Vector3.UP)          # A's right: seen from there, A is on the left
	var dist := maxf(sep * sqrt(3.0) / 2.0, EQ_MIN)
	var look := Vector3(mid.x, 0.75, mid.z)
	out["equilateral_front"] = [Vector3(mid.x, 1.0, mid.z) + side * dist, look, 55.0]
	out["equilateral_back"] = [Vector3(mid.x, 1.0, mid.z) - side * dist, look, 55.0]
	for w in ["a", "b"]:
		var x: Dictionary = pt[w]
		var y: Dictionary = pt["b" if w == "a" else "a"]
		var d := d_ab if w == "a" else -d_ab        # toward the other
		var r := d.cross(Vector3.UP)                # this wrestler's right
		var their_face: Vector3 = (y["head"] as Vector3).lerp(y["chest"], 0.5)
		out["first_person_" + w] = [x["head"] + d * 0.17 + Vector3.UP * 0.03, their_face, 75.0]
		var p: Vector3 = x["pelvis"]
		out["third_person_" + w] = [p - d * 2.6 + Vector3.UP * 1.5,
			p.lerp(y["pelvis"], 0.5) + Vector3.UP * 0.3, 55.0]
		out["over_shoulder_" + w] = [x["head"] - d * 1.3 + r * 0.65 + Vector3.UP * 0.35, their_face, 50.0]
		var e: Vector3 = x["head"] + d * (sep + 1.4) + r * 1.1
		e.y = (x["head"] as Vector3).y
		out["eye_level_" + w] = [e, x["head"], 40.0]
		out["hip_level_" + w] = [p - d * 0.45 + r * 0.95, y["chest"], 60.0]
		var g: Vector3 = x["foot_r"] - d * 0.3 + r * 0.5
		g.y = 0.08
		out["ground_level_" + w] = [g, y["chest"], 70.0]
	return out


static func _gpos(geoms: Dictionary, name: String) -> Vector3:
	var g = geoms.get(name)
	return Vector3(g["pos"][0], g["pos"][1], g["pos"][2]) if g else Vector3.ZERO


static func _flat(v: Vector3) -> Vector3:
	return Vector3(v.x, 0.0, v.z)


## Body `k`'s local point `off` (host frame), tent-averaged over t +- win.
static func _point(frames: Array, dt: float, t: float, k: int, off: Vector3, win: float) -> Vector3:
	if k < 0:
		return Vector3.ZERO
	var i0 := maxi(int(floor((t - win) / dt)), 0)
	var i1 := mini(int(ceil((t + win) / dt)), frames.size() - 1)
	var sum := Vector3.ZERO
	var wsum := 0.0
	for i in range(i0, i1 + 1):
		var w := maxf(0.0, 1.0 - absf(i * dt - t) / win)
		if w <= 0.0:
			continue
		var f: Dictionary = frames[i]
		var p: Array = f["p"][k]
		var q: Array = f["q"][k]
		sum += w * (Transform3D(Basis(Quaternion(q[0], q[1], q[2], q[3])), Vector3(p[0], p[1], p[2])) * off)
		wsum += w
	if wsum <= 0.0:
		var f: Dictionary = frames[clampi(int(round(t / dt)), 0, frames.size() - 1)]
		var p: Array = f["p"][k]
		var q: Array = f["q"][k]
		return Transform3D(Basis(Quaternion(q[0], q[1], q[2], q[3])), Vector3(p[0], p[1], p[2])) * off
	return sum / wsum


## A crowd camera's name split into [side, seed] ("crowd_east__12"), or [] if
## it isn't one. The director names each [cam: crowd...] cue so (its seed).
static func crowd_split(name: String) -> Array:
	var parts := name.split("__")
	var side := parts[0]
	if not CROWD_SIDES.has(side):
		return []
	return [side, int(parts[1]) if parts.size() > 1 else 0]


## The spectator a crowd camera sits with: an index into crowd.seated(), or -1
## (nobody on that side). Seeded; prefers those who see the ring clear.
static func crowd_pick(host: Node, crowd: Node3D, side: String, seed: int) -> int:
	var people: Array = crowd.seated()
	var dir: Vector3 = CROWD_SIDES.get(side, Vector3.ZERO)
	var cand: Array = []
	var slice := CROWD_SLICE
	while cand.is_empty() and slice <= 180.0:
		for i in people.size():
			var pp: Dictionary = people[i]
			if pp["shimpan"]:
				continue
			var h := _flat(pp["head"])
			if dir != Vector3.ZERO and (h.length() < 1e-3 or rad_to_deg(h.angle_to(dir)) > slice):
				continue
			cand.append(i)
		slice += 30.0
	if cand.is_empty():
		return -1
	var rng := RandomNumberGenerator.new()
	rng.seed = hash([side, seed])
	# a seeded shuffle, then the first with a clear view
	for k in range(cand.size() - 1, 0, -1):
		var j := rng.randi_range(0, k)
		var tmp = cand[k]
		cand[k] = cand[j]
		cand[j] = tmp
	var centre := Vector3(0, CROWD_EYE, 0)
	var meshes := _meshes(host.get("ground"))
	var tries := 0
	for i in cand:
		var eye := _crowd_eye(people[i]["head"], centre)
		if not _clear_view(people, i, eye, centre):
			continue
		tries += 1
		if tries > 200:
			break               # the venue hides everyone: settle for the first clear of heads
		if _fan_clear(meshes, crowd.global_transform, eye, centre):
			return i
	for i in cand:
		if _clear_view(people, i, _crowd_eye(people[i]["head"], centre), centre):
			return i
	return cand[0]


## [[TriangleMesh, Transform3D global, AABB global]] for every solid mesh
## under `root`: casting shadows (MultiMesh instances too, up to CROWD_MAX_INST).
static func _meshes(root) -> Array:
	var out: Array = []
	if not root is Node:
		return out
	var stack: Array = [root]
	while not stack.is_empty():
		var n: Node = stack.pop_back()
		stack.append_array(n.get_children())
		if n is GeometryInstance3D and (n as GeometryInstance3D).cast_shadow == GeometryInstance3D.SHADOW_CASTING_SETTING_OFF:
			continue            # see-through things (fog, beams, glows) don't cast shadows
		if n is MeshInstance3D and (n as MeshInstance3D).is_visible_in_tree() and (n as MeshInstance3D).mesh:
			var mi := n as MeshInstance3D
			var tm := _tri(mi.mesh)
			if tm:
				out.append([tm, mi.global_transform, mi.global_transform * mi.get_aabb()])
		elif n is MultiMeshInstance3D and (n as MultiMeshInstance3D).is_visible_in_tree():
			var mm := (n as MultiMeshInstance3D).multimesh
			if mm == null or mm.mesh == null or mm.transform_format != MultiMesh.TRANSFORM_3D:
				continue
			var count := mm.visible_instance_count if mm.visible_instance_count >= 0 else mm.instance_count
			if count > CROWD_MAX_INST:
				continue
			var tm := _tri(mm.mesh)
			if tm == null:
				continue
			var xf := (n as Node3D).global_transform
			for k in count:
				var x := xf * mm.get_instance_transform(k)
				out.append([tm, x, x * mm.mesh.get_aabb()])
	return out


static var _tris := {}     # Mesh -> TriangleMesh (or null: none)


static func _tri(mesh: Mesh) -> TriangleMesh:
	if not _tris.has(mesh):
		_tris[mesh] = mesh.generate_triangle_mesh()
	return _tris[mesh]


## Do the view's lines (CROWD_FAN, from `eye` toward the ring's centre, crowd
## frame) miss every mesh, for CROWD_REACH of the way there?
static func _fan_clear(meshes: Array, crowd_xf: Transform3D, eye: Vector3, centre: Vector3) -> bool:
	var to := centre - eye
	var right := _flat(to).normalized().cross(Vector3.UP)
	var a := crowd_xf * eye
	for f in CROWD_FAN:
		var d := to.rotated(right, deg_to_rad(float(f[1]))).rotated(Vector3.UP, -deg_to_rad(float(f[0])))
		var b := crowd_xf * (eye + d * CROWD_REACH)
		var box := AABB(a, Vector3.ZERO).expand(b).grow(0.05)
		for m in meshes:
			if not (m[2] as AABB).intersects(box) or (m[2] as AABB).has_point(a):
				continue        # (a volume round the eye: a fog bank, a sky)
			var inv: Transform3D = (m[1] as Transform3D).affine_inverse()
			if not (m[0] as TriangleMesh).intersect_segment(inv * a, inv * b).is_empty():
				return false
	return true


## Is the line from `eye` to `to` clear of everyone else's head and chest?
static func _clear_view(people: Array, me: int, eye: Vector3, to: Vector3) -> bool:
	var lo := Vector2(minf(eye.x, to.x), minf(eye.z, to.z)) - Vector2.ONE * 0.5
	var hi := Vector2(maxf(eye.x, to.x), maxf(eye.z, to.z)) + Vector2.ONE * 0.5
	for i in people.size():
		if i == me:
			continue
		for key in ["head", "chest"]:
			var p: Vector3 = people[i][key]
			if p.x < lo.x or p.x > hi.x or p.z < lo.y or p.z > hi.y:
				continue
			if p.distance_to(Geometry3D.get_closest_point_to_segment(p, eye, to)) < CROWD_CLEAR:
				return false
	return true


## The camera's spot for a head (crowd frame): CROWD_AHEAD in front of it, toward the ring.
static func _crowd_eye(head: Vector3, centre: Vector3) -> Vector3:
	var d := _flat(centre - head)
	return head + (d.normalized() if d.length() > 1e-3 else Vector3.ZERO) * CROWD_AHEAD


## [origin, target, fov] in the replay host's frame for the spectator of the
## host's crowd whose head is at `head` (crowd frame, crowd.seated()): in front of their face, looking most of the way from the ring's centre
## to the wrestlers (their pelvises averaged over CROWD_WIN, so it turns like a head).
static func crowd_view(host: Node, crowd: Node3D, head: Vector3) -> Array:
	var centre := Vector3(0, CROWD_EYE, 0)
	var eye := crowd.transform * _crowd_eye(head, centre)
	var look := crowd.transform * centre
	var frames: Array = host.frames
	var data: Dictionary = host.replay if host.replay is Dictionary else {}
	var bodies: Array = data.get("bodies", [])
	if not frames.is_empty() and bodies.has("a_pelvis") and bodies.has("b_pelvis"):
		var dt: float = host.dt
		var t := clampf(float(host.play_time), 0.0, (frames.size() - 1) * dt)
		var mid := 0.5 * (_point(frames, dt, t, bodies.find("a_pelvis"), Vector3.ZERO, CROWD_WIN)
			+ _point(frames, dt, t, bodies.find("b_pelvis"), Vector3.ZERO, CROWD_WIN))
		look = look.lerp(Vector3(mid.x, look.y, mid.z), CROWD_FOLLOW)
	return [eye, look, CROWD_FOV]
