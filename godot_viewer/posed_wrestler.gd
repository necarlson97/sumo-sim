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
var clavicle_turn := {}   # "_l" / "_r" -> Vector2(lift, forward) degrees reach() gave the collarbone (_girdle)
var clear_arms := false   # reach() then swings each arm out of its own body (and the opponent's): clear()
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
	if s.has("frame"):
		_place_frame(s["frame"])
		return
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


## A spec's "frame": {part: [x, y, z, qx, qy, qz, qw]} in this node's frame (+x forward, +y up, -z left), every
## part placed exactly there (a sim body's pose: scripts/grip_poses.py's stone B). Parents first, so each
## part's own setting sticks; the clavicles are left unturned (the upper arms' own frames place the arms).
const FRAME_ORDER := ["pelvis", "abdomen", "chest", "head", "upper_arm_l", "forearm_l", "upper_arm_r", "forearm_r",
	"thigh_l", "shin_l", "foot_l", "thigh_r", "shin_r", "foot_r"]


func _place_frame(fr: Dictionary) -> void:
	for part in parts:
		if str(part).begins_with("clavicle"):
			parts[part].basis = Basis()
	for part in FRAME_ORDER:
		if not (fr.has(part) and parts.has(part)):
			continue
		var v: Array = fr[part]
		var local := Transform3D(Basis(Quaternion(v[3], v[4], v[5], v[6]).normalized()), Vector3(v[0], v[1], v[2]))
		(parts[part] as Node3D).global_transform = global_transform * local


## The ankle's flexion range, as the sim's (config.py ankle_flex, -0.80 .. 0.70 rad; + toes up toward the shin).
## A foot laid flat under a shin leaning further forward than ANKLE_FLEX.y would bend the ankle past its stop: the
## sim's foot stops there, heel up, toes into the clay, and set_pose rests the body on them, so all of it stands
## higher. Here the foot is turned back to the stop about the ankle, and `ankle_over[foot]` says by how much
## (degrees past) and how far its toes sink under the clay (m: how much higher the sim would stand this body).
## The ladder's $SUMO_ANKLE_DORSI (runs/ab_queue/switches.json, rad; trial ankle_dorsi) moves the upper stop, as
## sumo/body_tune.py's HUMAN.ranges does for the sim.
static var ANKLE_FLEX := _ankle_flex()


static func _ankle_flex() -> Vector2:
	var hi := 40.11
	var f := FileAccess.open(ProjectSettings.globalize_path("res://").path_join("../runs/ab_queue/switches.json"), FileAccess.READ)
	if f:
		var sw = JSON.parse_string(f.get_as_text())
		if sw is Dictionary and str(sw.get("SUMO_ANKLE_DORSI", "")) != "":
			hi = rad_to_deg(float(sw["SUMO_ANKLE_DORSI"]))
	return Vector2(-45.84, hi)
var ankle_over := {}


func _ankle_stop(eff: String) -> void:
	var foot: Node3D = parts[eff]
	var shin: Node3D = parts[CHAINS[eff][1]]
	var sb := shin.global_basis.orthonormalized()
	var rel := sb.inverse() * foot.global_basis.orthonormalized()
	var ang := rad_to_deg(atan2(rel.x.y, rel.x.x))
	var lim := clampf(ang, ANKLE_FLEX.x, ANKLE_FLEX.y)
	if absf(ang - lim) < 0.05:
		return
	foot.global_basis = Basis(sb.z, deg_to_rad(lim - ang)) * foot.global_basis
	var low := INF
	for kind in geoms:
		if _part_of(kind) == eff:
			low = minf(low, _geom_low(geoms[kind][0], geoms[kind][1]))
	var floor_y := global_position.y
	ankle_over[eff] = {"deg": ang - lim, "sink": maxf(floor_y - low, 0.0) if low < INF else 0.0}


## Pass 2: bend each reaching limb onto its target. `other`: the opponent.
func reach(other) -> void:
	var r: Dictionary = spec.get("reach", {})
	clavicle_turn.clear()
	ankle_over.clear()
	for eff in r:
		var tgt := target(r[eff], other)
		var pole: Vector3 = spec.get("pole_" + eff, _default_pole(eff))
		if eff.begins_with("hand"):
			_girdle(eff.right(2), tgt)
		_ik(eff, tgt, global_basis * Vector3(pole.x, pole.y, -pole.z))
		if eff.begins_with("foot"):
			var foot: Node3D = parts[eff]
			var flat := Basis(Vector3.UP, deg_to_rad(spec.get("yaw", 0.0) + spec.get("toe_" + eff, 0.0)))
			if r[eff][0] == "clay":
				foot.global_basis = flat
			# else keep the shin's orientation (a hooking foot)
			_ankle_stop(eff)
	if clear_arms:
		clear(other)


# ---------------------------------------------------------------------- arm clearance

## Arms set by joint angles or IK for one body sink into another (a deeper belly, lower
## shoulders: docs/body_change_checklist.md). clear() turns each arm about its shoulder to the
## nearest angle where it stops cutting into its own trunk and thighs, and less into the
## opponent's: an arm reaching a target swings its elbow round the shoulder-to-hand line (the
## hand stays put), a free arm swings out or in about the body's forward axis and forward or
## back about its left. Each degree
## turned costs CLEAR_TURN, so an arm already clear stays as posed. Only the upper arm and forearm
## count: a hand pressed into a body is how a grip reads, so hands may sink in anywhere. An arm named in the spec's
## "posed_arms" ("l" / "r": the Pairs tab adds one when its elbow is dragged or it is let go free) is
## left exactly as posed.
const CLEAR_OWN := 0.015       # m an arm may press into its own body (the resting arm does, body_density.rest_arm)
const CLEAR_OPP := 0.03        # m into the opponent's (a hold presses in)
const CLEAR_OPP_W := 1.0       # the opponent's cuts count as much as one's own (at half, arms traded a belly for a head)
const CLEAR_TURN := 0.0004     # cost per degree turned: 10 degrees for 4 mm of cut
const CLEAR_REACH := 90.0      # degrees the elbow may swing round a reaching arm's line
const CLEAR_FREE := 60.0       # degrees a free arm may turn
const CLEAR_STEP := 3.0
const OWN_HITS := {
	"upper_arm": ["abdomen", "mawashi", "thigh_l", "thigh_r"],
	"forearm": ["abdomen", "mawashi", "chest", "head", "thigh_l", "thigh_r"],
}                              # no hands: a hand pressed into a body is how a grip reads
const OPP_HITS := ["abdomen", "chest", "mawashi", "head", "thigh_l", "thigh_r",
	"upper_arm_l", "upper_arm_r", "forearm_l", "forearm_r"]


## Fast: what an arm can cut into that stays still while it turns (its own trunk and thighs, the
## opponent) is read once a call, and each turn tried moves the arm's shapes by the turn about the
## shoulder in plain maths, not by posing the nodes and reading their transforms back, and a pair
## of shapes whose bounding spheres (`_bounded`) are further apart than the allowance is skipped
## before `depth()`, which was most of the cost; the grid of turns and the costs are as before (the
## museum audit came out the same to 0.6 mm: 2026-12-28, 97.5 s -> 23.7 s for all poses; a pair in
## the Pairs tab ~45-140 ms, was 170 ms-1 s).
func clear(other) -> void:
	var r: Dictionary = spec.get("reach", {})
	var own_still := {}            # kind -> shape: the trunk and thighs the arms are tested against
	for kinds in OWN_HITS.values():
		for kind in kinds:
			if not own_still.has(kind):
				own_still[kind] = _bounded(shape(kind))
	var opp_still: Array = []
	if other != null:
		for kind in OPP_HITS:
			var b: Dictionary = other.shape(kind)
			if not b.is_empty():
				opp_still.append(_bounded(b))
	var posed: Array = spec.get("posed_arms", [])
	for s: String in ["l", "r"]:
		var hand: String = "hand_" + s
		var upper: Node3D = parts.get("upper_arm_" + s)
		if upper == null or s in posed:
			continue
		var pivot := upper.global_position
		var axis: Vector3
		var limit := CLEAR_FREE
		if r.has(hand):
			axis = (target(r[hand], other) - pivot).normalized()
			limit = CLEAR_REACH
		else:
			axis = (pelvis.global_basis * Vector3(1, 0, 0)).normalized()
		if axis.length() < 0.5:
			continue
		var base := upper.global_basis
		# a reaching arm turns about its line only; a free one also forward / back (about the body's left)
		var side_axis := (pelvis.global_basis * Vector3(0, 0, -1)).normalized()
		var tilt_limit := 0.0 if r.has(hand) else CLEAR_FREE
		# the arm's shapes as posed (they turn rigidly with the upper arm about the shoulder), and the
		# other arm's (still while this one turns; already cleared, for the second arm)
		var arm0 := {}
		for part in OWN_HITS:
			var sh := shape(part + "_" + s)
			if not sh.is_empty():
				arm0[part] = _bounded(sh)
		var o := "r" if s == "l" else "l"
		var other_arm: Array = []
		for kind in ["upper_arm_" + o, "forearm_" + o]:
			var sh := shape(kind)
			if not sh.is_empty():
				other_arm.append(_bounded(sh))
		var best := Vector2.ZERO
		var best_cost := _turned_cost(arm0, Basis.IDENTITY, pivot, own_still, other_arm, opp_still)
		var cost0 := best_cost
		var a := -limit
		while a <= limit + 1e-3:
			var b := -tilt_limit
			while b <= tilt_limit + 1e-3:
				if absf(a) + absf(b) > 1e-3:
					var rot := Basis(axis, deg_to_rad(a)) * Basis(side_axis, deg_to_rad(b))
					var c := _turned_cost(arm0, rot, pivot, own_still, other_arm, opp_still) \
						+ CLEAR_TURN * (absf(a) + absf(b))
					if c < best_cost - 1e-5:
						best_cost = c
						best = Vector2(a, b)
				b += CLEAR_STEP * 2.0
			a += CLEAR_STEP if tilt_limit == 0.0 else CLEAR_STEP * 2.0
		upper.global_basis = Basis(axis, deg_to_rad(best.x)) * Basis(side_axis, deg_to_rad(best.y)) * base
		if OS.get_cmdline_user_args().has("--clear-log"):
			print("%s arm %s: %s, turned %s deg, cut %.3f -> %.3f m" % [prefix, s, "reach" if r.has(hand) else "free",
				best, cost0, _arm_cost(s, other)])


## _arm_cost for the arm turned by `rot` about `pivot`: `arm0` its shapes as posed, the rest
## (own trunk and thighs by kind, the other arm, the opponent) read once by clear().
static func _turned_cost(arm0: Dictionary, rot: Basis, pivot: Vector3, own_still: Dictionary, other_arm: Array,
		opp_still: Array) -> float:
	var cost := 0.0
	for part in arm0:
		var a0: Dictionary = arm0[part]
		var arm := a0.duplicate()
		arm["a"] = pivot + rot * ((a0["a"] as Vector3) - pivot)
		arm["b"] = pivot + rot * ((a0["b"] as Vector3) - pivot)
		arm["c"] = pivot + rot * ((a0["c"] as Vector3) - pivot)
		for kind in OWN_HITS[part]:
			var b: Dictionary = own_still[kind]
			if not b.is_empty() and _near(arm, b, CLEAR_OWN):
				cost += maxf(0.0, depth(arm, b) - CLEAR_OWN)
		for b in other_arm:
			if _near(arm, b, CLEAR_OWN):
				cost += maxf(0.0, depth(arm, b) - CLEAR_OWN)
		for b in opp_still:
			if _near(arm, b, CLEAR_OPP):
				cost += CLEAR_OPP_W * maxf(0.0, depth(arm, b) - CLEAR_OPP)
	return cost


## Shape `sh` with a bounding sphere ("c" its centre, "R" its radius: half its axis plus its
## widest radius), so _near can skip pairs too far apart to cut ({} stays {}).
static func _bounded(sh: Dictionary) -> Dictionary:
	if sh.is_empty():
		return sh
	var wide: float = sh.get("r", 0.0)
	if sh.has("profile"):
		for pt in sh["profile"]:
			wide = maxf(wide, float(pt[1]))
	sh["c"] = ((sh["a"] as Vector3) + (sh["b"] as Vector3)) * 0.5
	sh["R"] = ((sh["b"] as Vector3) - (sh["a"] as Vector3)).length() * 0.5 + wide
	return sh


## Whether `a` and `b` can be deeper than `allow` in each other: their bounding spheres overlap
## by more than it (else depth() - allow <= 0, which the costs count as 0).
static func _near(a: Dictionary, b: Dictionary, allow: float) -> bool:
	var reach: float = float(a["R"]) + float(b["R"]) - allow
	return reach > 0.0 and (a["c"] as Vector3).distance_squared_to(b["c"]) < reach * reach


## How far arm `s` (upper arm and forearm) cuts past the allowances into its own body and the
## opponent's. clear() tries turns with _turned_cost, which
## sums the same; this one reads the posed nodes (--clear-log's before / after).
func _arm_cost(s: String, other) -> float:
	var cost := 0.0
	for part in OWN_HITS:
		var arm := shape(part + "_" + s)
		if arm.is_empty():
			continue
		for kind in OWN_HITS[part]:
			var b := shape(kind)
			if not b.is_empty():
				cost += maxf(0.0, depth(arm, b) - CLEAR_OWN)
		var o := "r" if s == "l" else "l"
		for kind in ["upper_arm_" + o, "forearm_" + o]:       # the other arm
			var b := shape(kind)
			if not b.is_empty():
				cost += maxf(0.0, depth(arm, b) - CLEAR_OWN)
		if other == null:
			continue
		for kind in OPP_HITS:
			var b: Dictionary = other.shape(kind)
			if not b.is_empty():
				cost += CLEAR_OPP_W * maxf(0.0, depth(arm, b) - CLEAR_OPP)
	return cost


## Geom `kind` as a round cone in world space: its axis from the joint end `a` to `b`, the
## radius along it (`r`, or a limb's lathe `profile` read from the joint end); {} if not drawn
## as one.
func shape(kind: String) -> Dictionary:
	if not geoms.has(kind):
		return {}
	var mi: MeshInstance3D = geoms[kind][0]
	var g: Dictionary = geoms[kind][1]
	var size: Array = g["size"]
	var xf := mi.global_transform
	match g["type"]:
		"sphere":
			return {"a": xf.origin, "b": xf.origin, "r": float(size[0]) * xf.basis.x.length()}
		"capsule":
			var half := float(size[1]) / 2.0 - float(size[0])
			var jd := Style._joint_down(g)
			var out := {"a": xf * Vector3(0, -half if jd else half, 0), "b": xf * Vector3(0, half if jd else -half, 0),
				"r": float(size[0])}
			if g.has("profile"):
				out["profile"] = g["profile"]
			return out
	return {}


static func _radius(sh: Dictionary, t: float) -> float:
	if not sh.has("profile"):
		return sh["r"]
	var z: float = t * ((sh["b"] as Vector3) - (sh["a"] as Vector3)).length()
	var prof: Array = sh["profile"]
	for i in range(1, prof.size()):
		var z1 := float(prof[i][0])
		if z1 >= z:
			var z0 := float(prof[i - 1][0])
			var k: float = 0.0 if z1 <= z0 else (z - z0) / (z1 - z0)
			return lerpf(float(prof[i - 1][1]), float(prof[i][1]), k)
	return float(prof[-1][1])


## How deep round cone `a` lies inside `b`: sampled along a's axis, each sample's sphere
## against b's nearest point on its axis (0: apart).
static func depth(a: Dictionary, b: Dictionary) -> float:
	var deep := 0.0
	var ab: Vector3 = b["b"] - b["a"]
	var ll := ab.length_squared()
	for i in 7:
		var t := i / 6.0
		var p: Vector3 = (a["a"] as Vector3).lerp(a["b"], t)
		var u := 0.0 if ll < 1e-9 else clampf((p - b["a"]).dot(ab) / ll, 0.0, 1.0)
		var q: Vector3 = b["a"] + ab * u
		deep = maxf(deep, _radius(a, t) + _radius(b, u) - p.distance_to(q))
	return deep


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
## The collarbone carried toward a reaching hand's target, as the sim's (sumo/girdle.py solve, Wrestler._girdle_for:
## placed from the hand's target before the arm's IK): lifted RHYTHM of the arm's elevation past RHYTHM_FROM, and past
## SLACK of the arm's reach the shoulder moved toward the target until the arm is back at SLACK, within its range
## (Poses.CLAV_*). Without it the posed hand fell short where the sim's reaches (~9 cm forward, 8 up). A pose that sets
## the side's clavicle itself ("j" "clavicle_l" / "clavicle") keeps it. The protraction rhythm (girdle.py PROT_K,
## G_PROT_K here) brings the shoulder forward as the arm swings forward and across the chest; `--girdle-prot=K` to
## try another.
const G_RHYTHM := 0.15
const G_RHYTHM_FROM := 0.52
const G_SLACK := 0.995
const G_PROT_K := 0.4              # girdle.py PROT_K
const G_PROT_FROM := 45.0          # deg from straight out sideways

static var _g_off = null
static var _g_prot = null

static func girdle_prot() -> float:
	if _g_prot == null:
		_g_prot = G_PROT_K
		for a in OS.get_cmdline_user_args():
			if a.begins_with("--girdle-prot="):
				_g_prot = a.get_slice("=", 1).to_float()
	return _g_prot

static func _girdle_off() -> bool:          # (`--girdle=0`: the collarbone left as posed, to compare)
	if _g_off == null:
		_g_off = OS.get_cmdline_user_args().has("--girdle=0")
	return _g_off


func _girdle(side: String, tgt: Vector3) -> void:
	var clav: Node3D = parts.get("clavicle" + side)
	if clav == null or _girdle_off():
		return
	var j: Dictionary = spec.get("j", {})
	if j.has("clavicle" + side) or j.has("clavicle"):
		return
	var upper: Node3D = parts["upper_arm" + side]
	var lower: Node3D = parts["forearm" + side]
	var reach := lower.position.length() + (geoms["hand" + side][0] as Node3D).position.length()
	var chest: Node3D = parts["chest"]

	var at := func(v: Vector2) -> Vector3:           # (lift, forward) degrees -> the shoulder, world
		clav.basis = Poses.clavicle_basis_in({"clavicle" + side: Vector3(v.x, v.y, 0.0)}, "clavicle" + side)
		return upper.global_position
	var lo := Vector2(Poses.CLAV_LIFT.x, Poses.CLAV_FWD.x)
	var hi := Vector2(Poses.CLAV_LIFT.y, Poses.CLAV_FWD.y)
	var v: Vector3 = tgt - at.call(Vector2.ZERO)
	var up := acos(clampf(-v.normalized().dot(chest.global_basis.y.normalized()), -1.0, 1.0)) if v.length() > 1e-6 else 0.0
	var x := Vector2(clampf(rad_to_deg(G_RHYTHM * maxf(up - G_RHYTHM_FROM, 0.0)), lo.x, hi.x), 0.0)
	var k := girdle_prot()
	if k > 0.0 and v.length() > 1e-6:
		var fwd := v.dot(chest.global_basis.x.normalized())
		var out := v.dot(chest.global_basis.z.normalized() * (-1.0 if side == "_l" else 1.0))
		var across := atan2(fwd, out)      # 0 straight out, 90 deg ahead, past 90 across the chest
		x.y = clampf(rad_to_deg(k * maxf(across - deg_to_rad(G_PROT_FROM), 0.0) * Vector2(fwd, out).length() / v.length()), lo.y, hi.y)
	var sh: Vector3 = at.call(x)
	v = tgt - sh
	var short := v.length() - G_SLACK * reach
	if short > 0.0:
		var want := sh + v * (short / v.length())
		var eps := 0.05
		for _i in 8:                     # Gauss-Newton on the two angles (degrees), clamped to their range
			var f: Vector3 = at.call(x)
			var r := want - f
			var ja: Vector3 = (at.call(x + Vector2(eps, 0)) - at.call(x - Vector2(eps, 0))) / (2.0 * eps)
			var jb: Vector3 = (at.call(x + Vector2(0, eps)) - at.call(x - Vector2(0, eps))) / (2.0 * eps)
			var a11 := ja.dot(ja) + 1e-9
			var a12 := ja.dot(jb)
			var a22 := jb.dot(jb) + 1e-9
			var b1 := ja.dot(r)
			var b2 := jb.dot(r)
			var det := a11 * a22 - a12 * a12
			if absf(det) < 1e-12:
				break
			var dx := Vector2((a22 * b1 - a12 * b2) / det, (a11 * b2 - a12 * b1) / det)
			var nx := Vector2(clampf(x.x + dx.x, lo.x, hi.x), clampf(x.y + dx.y, lo.y, hi.y))
			var moved := (nx - x).length()
			x = nx
			if moved < 1e-3:
				break
	at.call(x)
	clavicle_turn[side] = x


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
