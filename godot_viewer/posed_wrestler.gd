extends Node3D
## A "dumb" wrestler for the kimarite museum (kimarite_museum.gd): the replay's
## capsule body rebuilt as a joint hierarchy (like portrait.gd), with no physics
## and no brain, held in whatever pose a spec from kimarite_poses.gd describes.
##
## Frames. This node sits on the clay (y = 0) at the spec's "at", turned by its
## "yaw": its own axes are the wrestler's heading frame (+x forward, +y up, -z
## the wrestler's left). The pelvis hangs under it at height "y", tipped by
## "lean" (forward) and "roll" (toward the wrestler's right). Joint angles are
## poses.gd's (flex, abduct, twist) per part, applied in the parent's frame.
##
## Posing runs in two passes so wrestlers can hold each other (see
## kimarite_museum.gd): place() sets the root and joint angles and, unless the
## spec fixes "y", drops the body until its lowest point rests on the clay;
## reach() then bends arms and legs with two-bone IK onto targets — a point on
## the opponent's body, on the clay, or on their own body.

const Face = preload("res://face.gd")
const Breath = preload("res://breath.gd")
const BodyMarks = preload("res://body_marks.gd")
const BodyHair = preload("res://body_hair.gd")
const Wraps = preload("res://wraps.gd")
const Poses = preload("res://poses.gd")
const Style = preload("res://style.gd")

const PARENT := {
	"abdomen": "pelvis", "chest": "abdomen", "head": "chest",
	"upper_arm_l": "chest", "forearm_l": "upper_arm_l", "upper_arm_r": "chest", "forearm_r": "upper_arm_r",
	"thigh_l": "pelvis", "shin_l": "thigh_l", "foot_l": "shin_l",
	"thigh_r": "pelvis", "shin_r": "thigh_r", "foot_r": "shin_r",
}
## IK chains: effector -> [upper part, lower part, end part or geom, bends forward?]
const CHAINS := {
	"hand_l": ["upper_arm_l", "forearm_l", "hand_l", true],
	"hand_r": ["upper_arm_r", "forearm_r", "hand_r", true],
	"foot_l": ["thigh_l", "shin_l", "foot_l", false],
	"foot_r": ["thigh_r", "shin_r", "foot_r", false],
}
const LOOP := 60.0
const TICK := 0.05

var prefix := ""
var info := {}
var parts := {}           # part name -> Node3D
var geoms := {}           # geom kind ("mawashi", "hand_l", ...) -> [MeshInstance3D, replay geom]
var pelvis: Node3D
var face
var breath
var hair                  # body_hair.gd, in the roster's style
var wraps                 # wraps.gd: the canon ledger's areas now, or `wrap_areas`
var wrap_areas = null     # set before build(): these wrap areas instead (interview.gd: a bout's)
var spec := {}
var _t := 0.0
var _t0 := 0.0               # this wrestler's offset into the breathing / blinking loop
var _clocked := false         # set_time() drives _t (shows), not _process


## `entry`: a wrestler from data/museum_bodies.json, `p`: "a_" / "b_" (the
## prefix of the recoloured geoms in `geom_list`).
func build(entry: Dictionary, p: String, geom_list: Array) -> void:
	prefix = p
	info = {"name": entry["face"]["name"], "prefix": p, "eyes": entry["face"]["eyes"], "mouth": entry["face"]["mouth"]}
	var world := {}
	var names: Array = entry["bodies"]
	for i in names.size():
		if str(names[i]).trim_prefix("a_").begins_with("clavicle"):   # posed by add_clavicles below
			continue
		var q: Array = entry["q"][i]
		var pos: Array = entry["p"][i]
		world[str(names[i]).trim_prefix("a_")] = Transform3D(Basis(Quaternion(q[0], q[1], q[2], q[3])), Vector3(pos[0], pos[1], pos[2]))
	for part in world:
		var node := Node3D.new()
		node.name = part
		parts[part] = node
	for part in world:
		var node: Node3D = parts[part]
		if PARENT.has(part):
			parts[PARENT[part]].add_child(node)
			node.position = (world[PARENT[part]] as Transform3D).affine_inverse() * (world[part] as Transform3D).origin
		else:
			add_child(node)
			node.position = (world[part] as Transform3D).origin
	pelvis = parts["pelvis"]
	Poses.add_clavicles(parts)

	var pivots: Array = []
	for g in geom_list:
		var gname: String = g["name"]
		if not gname.begins_with(p):
			continue
		var kind := gname.trim_prefix(p)
		var part: String = str(names[int(g["body"])]).trim_prefix("a_")
		var mi := Style.geom_mesh(g)
		geoms[kind] = [mi, g]
		if Breath.DEPTH.has(kind):
			var pivot := Node3D.new()
			pivot.position = mi.position
			mi.position = Vector3.ZERO
			pivot.add_child(mi)
			parts[part].add_child(pivot)
			pivots.append([pivot, Breath.DEPTH[kind]])
			BodyMarks.add(g, pivot, info)
		else:
			parts[part].add_child(mi)
		if kind == "head" and g["type"] == "sphere":
			face = Face.new()
			var gp: Array = g["pos"]
			face.setup(info, TICK, LOOP, Vector3(gp[0], gp[1], gp[2]), g["size"][0])
			face.tint(Color(g["rgba"][0], g["rgba"][1], g["rgba"][2]))
			parts[part].add_child(face)
	breath = Breath.new()
	breath.setup(info, TICK, int(LOOP / TICK) + 1, pivots)
	Look.figure(geoms.values().map(func(e): return e[0]))     # one top-down gradient over the body
	hair = BodyHair.new()
	add_child(hair)
	hair.setup(geoms, BodyHair.style_of(info["name"]))
	wraps = Wraps.new()
	add_child(wraps)
	wraps.setup(geoms, wrap_areas if wrap_areas is Array else Wraps.areas_now(info["name"]))
	_t0 = (absi(hash(p + info["name"])) % 1000) / 1000.0 * LOOP
	_t = _t0


## Breathe and blink at `t` s on (from then on, only set_time moves them).
func set_time(t: float) -> void:
	_clocked = true
	_t = fposmod(_t0 + t, LOOP)


func _process(delta: float) -> void:
	if not _clocked:
		_t = fmod(_t + delta, LOOP)
	if face:
		face.update(_t)
	if breath:
		breath.update(_t)


# ---------------------------------------------------------------------- posing

## Pass 1: root, joint angles, and (unless "y" is given) rest on the clay. A poses.gd
## pose fits in as "j" (its "pelvis" too) with "shift" its pelvis_shift (x, z used here).
func place(s: Dictionary) -> void:
	spec = s
	var at: Vector2 = s.get("at", Vector2.ZERO)
	transform = Transform3D(Basis(Vector3.UP, deg_to_rad(s.get("yaw", 0.0))), Vector3(at.x, 0, at.y))
	pelvis.position = Vector3(0, s.get("y", 1.0), 0)
	pelvis.basis = Basis(Vector3(0, 0, 1), -deg_to_rad(s.get("lean", 0.0))) \
		* Basis(Vector3(1, 0, 0), deg_to_rad(s.get("roll", 0.0))) \
		* Basis(Vector3(0, 1, 0), deg_to_rad(s.get("turn", 0.0)))
	var joints: Dictionary = s.get("j", {})
	for part in parts:
		if part.begins_with("clavicle"):
			parts[part].basis = Poses.clavicle_basis_in(joints, part)
		elif part != "pelvis":
			parts[part].basis = _joint(joints, part)
	if joints.has("pelvis"):           # a poses.gd pose's hip turn, on top of lean / roll / turn
		pelvis.basis = pelvis.basis * _joint(joints, "pelvis")
	var shift: Vector3 = s.get("shift", Vector3.ZERO)    # (forward, -, -left): a poses.gd pelvis_shift's level part
	pelvis.position += Vector3(shift.x, 0, shift.z)
	if not s.has("y"):
		var skip := []
		for eff in s.get("reach", {}):
			skip.append_array(_chain_parts(eff))
		pelvis.position.y -= lowest(skip)
		pelvis.position.y += s.get("lift", 0.0)


## Pass 2: bend each reaching limb onto its target. `other`: the opponent.
func reach(other) -> void:
	var r: Dictionary = spec.get("reach", {})
	for eff in r:
		var tgt := target(r[eff], other)
		var pole: Vector3 = spec.get("pole_" + eff, _default_pole(eff))
		_ik(eff, tgt, global_basis * Vector3(pole.x, pole.y, -pole.z))
		if eff.begins_with("foot"):
			var foot: Node3D = parts[eff]
			var flat := Basis(Vector3.UP, deg_to_rad(spec.get("yaw", 0.0) + spec.get("toe_" + eff, 0.0)))
			if r[eff][0] == "clay":
				foot.global_basis = flat
			# else keep the shin's orientation (a hooking foot)


## Turn the head on its neck so the face looks at `tgt` (world), as far as the neck
## allows: the shortest turn from where the pose had the face (so the head never rolls
## over), then held to the neck's range in the chest's frame (NECK_*, config.py NECK's
## joints in poses.gd's angles), widened to take in the posed angle: a pose already past
## the range is never pulled back, the look only kept from going further. Only the head
## moves, so hands placed on the body stay.
const NECK_FLEX := Vector2(-51.6, 45.8)    # degrees, + tips the head back (chin up): -neck_flex's range
const NECK_LAT := 34.4                     # degrees either way, neck_lat
const NECK_TWIST := 68.8                   # degrees either way, neck_twist

func look_toward(tgt: Vector3) -> void:
	var head: Node3D = parts.get("head")
	if head == null or not geoms.has("head"):
		return
	var ball: Node3D = geoms["head"][0]
	var b0 := head.global_basis.orthonormalized()
	var f0 := b0.x.normalized()
	var posed := _neck_angles(head.basis)
	for i in 4:     # the face's centre swings with the head, so aim again from where it went
		var dir := (tgt - ball.global_position).normalized()
		if f0.dot(dir) < -0.999:
			return
		head.global_basis = Basis(Quaternion(f0, dir)) * b0
		head.basis = _neck_clamped(head.basis, posed)


## A head's rotation in the chest's frame as poses.gd's (flex, lat, twist) degrees:
## Rz(flex) Rx(lat) Ry(twist), read back as pose_library.gd _angles_of does.
static func _neck_angles(m: Basis) -> Vector3:
	m = m.orthonormalized()
	return Vector3(rad_to_deg(atan2(-m.y.x, m.y.y)), rad_to_deg(asin(clampf(m.y.z, -1.0, 1.0))),
		rad_to_deg(atan2(-m.x.z, m.z.z)))


## `m` held to the neck's range, each limit widened to take in `posed`'s angle.
static func _neck_clamped(m: Basis, posed: Vector3) -> Basis:
	var a := _neck_angles(m)
	var flex := clampf(a.x, minf(NECK_FLEX.x, posed.x), maxf(NECK_FLEX.y, posed.x))
	var lat := clampf(a.y, minf(-NECK_LAT, posed.y), maxf(NECK_LAT, posed.y))
	var twist := clampf(a.z, minf(-NECK_TWIST, posed.z), maxf(NECK_TWIST, posed.z))
	return Basis(Vector3(0, 0, 1), deg_to_rad(flex)) * Basis(Vector3(1, 0, 0), deg_to_rad(lat)) \
		* Basis(Vector3(0, 1, 0), deg_to_rad(twist))


## The joint rotation for `part`: from the spec's "j", or the neutral pose.
func _joint(joints: Dictionary, part: String) -> Basis:
	var side := 0.0
	var base := part
	if part.ends_with("_l"):
		side = 1.0
		base = part.trim_suffix("_l")
	elif part.ends_with("_r"):
		side = -1.0
		base = part.trim_suffix("_r")
	if not joints.has(part) and not joints.has(base):
		return Basis.IDENTITY
	var a: Vector3 = joints.get(part, joints.get(base))
	var sg := side if side != 0.0 else 1.0
	return (Basis(Vector3(0, 0, 1), deg_to_rad(a.x))
		* Basis(Vector3(1, 0, 0), deg_to_rad(a.y) * sg)
		* Basis(Vector3(0, 1, 0), deg_to_rad(a.z) * sg))


func _chain_parts(eff: String) -> Array:
	var c: Array = CHAINS[eff]
	return [c[0], c[1], c[2]]


## Elbows point back, down and out; knees forward and a little out. In the
## heading frame as (forward, up, left).
func _default_pole(eff: String) -> Vector3:
	var s := 1.0 if eff.ends_with("_l") else -1.0
	if eff.begins_with("hand"):
		return Vector3(-0.6, -0.7, 0.7 * s)
	return Vector3(1.0, 0.0, 0.25 * s)


## World height of the lowest point of the body, skipping geoms on `skip` parts.
func lowest(skip := []) -> float:
	var low := INF
	for kind in geoms:
		if skip.has(kind) or skip.has(_part_of(kind)):
			continue
		low = minf(low, _geom_low(geoms[kind][0], geoms[kind][1]))
	return low


func _part_of(kind: String) -> String:
	if kind == "mawashi":
		return "pelvis"
	if kind.begins_with("hand_"):
		return "forearm_" + kind.right(1)
	return kind


static func _geom_low(mi: MeshInstance3D, g: Dictionary) -> float:
	var xf := mi.global_transform
	var size: Array = g["size"]
	match g["type"]:
		"sphere":
			return xf.origin.y - float(size[0])
		"capsule":
			var r := float(size[0])
			var half := float(size[1]) / 2.0 - r
			var axis := xf.basis.y.normalized() * half
			return minf((xf.origin + axis).y, (xf.origin - axis).y) - r
		_:
			var e := Vector3(size[0], size[1], size[2]) / 2.0
			var low := INF
			for i in 8:
				var c := Vector3(e.x * (1 if i & 1 else -1), e.y * (1 if i & 2 else -1), e.z * (1 if i & 4 else -1))
				low = minf(low, (xf * c).y)
			return low


## A target's world position. Forms:
##   ["opp" | "self", geom kind, angle°, height, out]  a point on that geom's
##       surface: angle round its vertical axis from the front (+90 = that
##       body's left, 180 = back), height -1 (bottom) .. 1 (top), pushed `out`
##       metres off the surface (default: a hand's radius)
##   ["clay", forward, left]   on the clay, in this wrestler's heading frame
##   ["at", Vector3]           a world point
func target(t: Array, other) -> Vector3:
	match t[0]:
		"clay":
			return global_transform * Vector3(t[1], 0.08, -float(t[2]))
		"at":
			return t[1]
		_:
			var who = other if t[0] == "opp" else self
			return who.surface(t[1], float(t[2]) if t.size() > 2 else 0.0,
				float(t[3]) if t.size() > 3 else 0.0, float(t[4]) if t.size() > 4 else 0.05)


## A point on geom `kind`'s surface (see target), in world space.
func surface(kind: String, angle: float, height: float, out: float) -> Vector3:
	var g: Dictionary = geoms[kind][1]
	var mi: MeshInstance3D = geoms[kind][0]
	var node: Node3D = mi.get_parent()
	# the geom's extent in its part's frame (torso capsules lie along z)
	var e := Vector3.ZERO
	var size: Array = g["size"]
	match g["type"]:
		"sphere":
			e = Vector3.ONE * float(size[0])
		"capsule":
			var r := float(size[0])
			var long := float(size[1]) / 2.0
			e = Vector3(r, long, r)
			if absf(mi.basis.y.z) > 0.7:      # lying across the body
				e = Vector3(r, r, long)
		_:
			e = Vector3(size[0], size[1], size[2]) / 2.0
	var a := deg_to_rad(angle)
	var dir := Vector3(cos(a), 0, -sin(a))
	var p := Vector3(e.x * dir.x, e.y * clampf(height, -1.0, 1.0), e.z * dir.z)
	# shrink the ring toward the top / bottom of rounded shapes
	if g["type"] != "box":
		p.x *= sqrt(maxf(0.0, 1.0 - height * height * 0.6))
		p.z *= sqrt(maxf(0.0, 1.0 - height * height * 0.6))
	var n := Vector3(dir.x / maxf(e.x, 1e-3), 0, dir.z / maxf(e.z, 1e-3)).normalized()
	var local := mi.position + p + n * out
	return node.global_transform * local


## Two-bone IK: put the end of chain `eff` at `tgt`, bending toward `pole` (world dir).
func _ik(eff: String, tgt: Vector3, pole: Vector3) -> void:
	var c: Array = CHAINS[eff]
	var upper: Node3D = parts[c[0]]
	var lower: Node3D = parts[c[1]]
	var arm: bool = c[3]
	var l1 := lower.position.length()
	var l2: float
	if arm:
		var hg: MeshInstance3D = geoms[c[2]][0]
		l2 = hg.position.length()
	else:
		l2 = (parts[c[2]] as Node3D).position.length()
	var s := upper.global_position
	var to := tgt - s
	var d := clampf(to.length(), absf(l1 - l2) + 1e-3, l1 + l2 - 1e-3)
	var dir := to.normalized()
	var a := (l1 * l1 - l2 * l2 + d * d) / (2.0 * d)
	var h := sqrt(maxf(l1 * l1 - a * a, 0.0))
	var pp := pole - dir * pole.dot(dir)
	if pp.length() < 1e-4:
		pp = Vector3.UP - dir * dir.y
	pp = pp.normalized()
	var elbow := s + dir * a + pp * h
	var t2 := s + dir * d
	var u := (elbow - s).normalized()
	var w := t2 - elbow
	var perp := w - u * w.dot(u)
	if perp.length() < 1e-5:
		perp = -pp if arm else pp
	perp = perp.normalized()
	var x := perp if arm else -perp
	var y := -u
	var z := x.cross(y)
	upper.global_basis = Basis(x, y, z).orthonormalized()
	var bend := u.angle_to(w.normalized())
	lower.basis = Basis(Vector3(0, 0, 1), bend if arm else -bend)


# ---------------------------------------------------------------------- tweening

## Every part's local transform and the root's, to blend between poses.
func snapshot() -> Dictionary:
	var out := {"root": transform}
	for part in parts:
		out[part] = parts[part].transform
	return out


func blend(a: Dictionary, b: Dictionary, k: float) -> void:
	transform = _lerp_xf(a["root"], b["root"], k)
	for part in parts:
		parts[part].transform = _lerp_xf(a[part], b[part], k)


static func _lerp_xf(a: Transform3D, b: Transform3D, k: float) -> Transform3D:
	var qa := a.basis.get_rotation_quaternion()
	var qb := b.basis.get_rotation_quaternion()
	return Transform3D(Basis(qa.slerp(qb, k)), a.origin.lerp(b.origin, k))
