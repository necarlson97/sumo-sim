extends SubViewport
## A live portrait of one wrestler for their stat card: the same capsule body as
## in the replay, rebuilt as a joint hierarchy, held in one of the poses in
## poses.gd and rendered by its own camera into a transparent texture.
##
## It runs on its own looping clock (not the replay's), so the wrestler keeps
## blinking, breathing and swaying gently even while the bout is paused. Marks
## from the bout (bruises, blood) are the exception: given `wounds`, it draws
## the same wounds.gd as the wrestler in the ring, up to the time show_wounds sets.

const Face = preload("res://face.gd")
const Breath = preload("res://breath.gd")
const BodyMarks = preload("res://body_marks.gd")
const BodyHair = preload("res://body_hair.gd")
const Wraps = preload("res://wraps.gd")
const Poses = preload("res://poses.gd")
const Style = preload("res://style.gd")
const Bruises = preload("res://bruises.gd")
const Nosebleed = preload("res://nosebleed.gd")

const PARENT := {
	"abdomen": "pelvis", "chest": "abdomen", "head": "chest",
	"upper_arm_l": "chest", "forearm_l": "upper_arm_l", "upper_arm_r": "chest", "forearm_r": "upper_arm_r",
	"thigh_l": "pelvis", "shin_l": "thigh_l", "foot_l": "shin_l",
	"thigh_r": "pelvis", "shin_r": "thigh_r", "foot_r": "shin_r",
}
const LOOP := 60.0          # s; the face and breathing schedules repeat after this
const TICK := 0.05
const VIEW_YAW := 28.0      # degrees the camera stands off to one side
const VIEW_PITCH := 6.0     # ... and above the chest, looking slightly down
const SWAY := 2.0           # degrees of idle sway
# The main camera's turns knock the upper body (abdomen and everything above it)
# off its pose at the waist, and a spring pulls it back; the legs stay put.
const NUDGE_GAIN := 0.35    # fraction of each main-camera turn passed on to the upper body
const NUDGE_SIGN := 1.0     # +1: the figure turns as if the camera had orbited it; -1: it's dragged along with the camera
const NUDGE_MAX := 0.35     # rad; soft limit on the stretch, approached but never reached (see nudge)
const NUDGE_CUT := 0.5     # rad; a bigger turn in one frame is a camera cut, not a wiggle: ignore it
const SPRING_HZ :=1.4      # natural frequency of the waist spring
const SPRING_DAMP := 0.3    # damping ratio; under 1 overshoots a little before settling

## Once framed: `offset` is where the requested area's top-left now sits in the
## (possibly grown) texture, in display pixels (render pixels / res_scale).
signal framed(offset: Vector2)

var grow := true            # make room for the camera nudge (see _frame); set before setup
var res_scale := 1.0        # render this many pixels per display pixel, for a crisper texture; set before setup
var pose_name := ""
var still := false          # no idle sway (the pose library, while posing by hand)
var wounds                  # wounds.gd to draw, shared with the wrestler in the ring; set before setup
var wounds_until := INF     # s: show the bruises laid by then (see show_wounds)
var bruises                 # bruises.gd, if wounds
var nosebleed               # nosebleed.gd drawing wounds' blood, if wounds
var geoms := {}             # geom kind ("hand_l", "mawashi", ...) -> [MeshInstance3D, replay geom]
var parts := {}             # part name -> Node3D
var face
var breath
var cam: Camera3D
var t := 0.0
var _phase := 0.0
var _spring := Vector3.ZERO      # upper body's offset from its pose, as a world rotation vector (axis * angle)
var _spring_vel := Vector3.ZERO


## `data`: the parsed replay; `prefix`: "a_" / "b_"; `info`: that wrestler's
## replay "faces" entry ({} if none). `faces_left`: turn toward screen left.
func setup(data: Dictionary, prefix: String, info: Dictionary, pose: String, faces_left: bool, px: Vector2i) -> void:
	pose_name = pose
	size = Vector2i((Vector2(px) * res_scale).round())
	transparent_bg = true
	own_world_3d = true
	msaa_3d = Viewport.MSAA_4X
	render_target_update_mode = SubViewport.UPDATE_ALWAYS

	var env := WorldEnvironment.new()
	env.environment = Style.environment(true)
	add_child(env)
	var yaw := VIEW_YAW if faces_left else -VIEW_YAW
	var sun := Style.sun(-35.0, 90.0 + yaw * 2.4)
	sun.shadow_opacity = 0.5
	add_child(sun)

	var root := Node3D.new()
	add_child(root)
	_build_body(data, prefix, info, root)
	# keep the screen-space hatching (see look.gdshaderinc) the same size on screen
	for mi in _meshes(root):
		mi.set_instance_shader_parameter("hatch_px", res_scale)
	_phase = (absi(hash(prefix + str(info.get("name", "")))) % 100) / 100.0 * TAU

	cam = Camera3D.new()
	cam.projection = Camera3D.PROJECTION_ORTHOGONAL
	add_child(cam)
	_frame.call_deferred(deg_to_rad(yaw))   # needs global transforms, so wait for the tree


func _build_body(data: Dictionary, prefix: String, info: Dictionary, root: Node3D) -> void:
	# Each body's offset from its parent is fixed; read it off the first frame.
	var world := {}
	var index := {}
	var frame0: Dictionary = data["frames"][0]
	var names: Array = data["bodies"]
	for i in names.size():
		var n: String = names[i]
		if not n.begins_with(prefix):
			continue
		var part := n.trim_prefix(prefix)
		if part.begins_with("clavicle"):     # a girdle replay's collarbones: posed by add_clavicles below
			continue
		var q: Array = frame0["q"][i]
		var p: Array = frame0["p"][i]
		world[part] = Transform3D(Basis(Quaternion(q[0], q[1], q[2], q[3])), Vector3(p[0], p[1], p[2]))
		index[i] = part
	for part in world:
		var node := Node3D.new()
		node.name = part
		parts[part] = node
	for part in world:
		var node: Node3D = parts[part]
		if PARENT.has(part) and parts.has(PARENT[part]):
			var parent: String = PARENT[part]
			parts[parent].add_child(node)
			node.position = (world[parent] as Transform3D).affine_inverse() * (world[part] as Transform3D).origin
			node.basis = Poses.basis(pose_name, part)
		else:
			root.add_child(node)
			node.position = Poses.offset(pose_name)
			node.basis = Poses.basis(pose_name, part)
	Poses.add_clavicles(parts)
	for side in ["_l", "_r"]:
		if parts.has("clavicle" + side):
			parts["clavicle" + side].basis = Poses.clavicle_basis(pose_name, "clavicle" + side)

	var pivots: Array = []
	var kinds := geoms        # geom kind -> [MeshInstance3D, geom], for the hair
	for g in data["geoms"]:
		if not index.has(int(g["body"])):
			continue
		var gname: String = g["name"]
		var part: String = index[int(g["body"])]
		var mi := Style.geom_mesh(g)
		var kind := gname.trim_prefix(prefix)
		kinds[kind] = [mi, g]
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
			var p: Array = g["pos"]
			# resting face only: hits and stamina belong to the bout, not the portrait
			var rest := {"name": info.get("name", prefix), "prefix": prefix,
				"eyes": info.get("eyes"), "mouth": info.get("mouth")}
			face.setup(rest, TICK, LOOP, Vector3(p[0], p[1], p[2]), g["size"][0])
			face.tint(Color(g["rgba"][0], g["rgba"][1], g["rgba"][2]))
			# ... but a knock shuts its eyes at the bout's time (show_wounds)
			face.knock_t = Face.knocks(data, prefix)
			face.knock_clock = INF
			parts[part].add_child(face)
	breath = Breath.new()
	breath.setup({"name": info.get("name", prefix), "prefix": prefix}, TICK, int(LOOP / TICK) + 1, pivots)
	Look.figure(kinds.values().map(func(e): return e[0]))     # one top-down gradient over the body
	var hair := BodyHair.new()
	root.add_child(hair)
	hair.setup(kinds, BodyHair.style_of(str(info.get("name", ""))))
	var wraps := Wraps.new()
	root.add_child(wraps)
	wraps.setup(kinds, Wraps.areas_now(str(info.get("name", ""))))
	if wounds != null:
		bruises = Bruises.new()
		bruises.setup(geoms, wounds)
		nosebleed = Nosebleed.new()
		root.add_child(nosebleed)
		nosebleed.setup(self, wounds)


## Show the bruises laid by replay time `until` (s), and shut the eyes if a
## knock (face.gd knocks) just landed. Blood is drawn as wounds has it now: its
## sim runs elsewhere.
func show_wounds(until: float) -> void:
	wounds_until = until
	if face:
		face.knock_clock = until


## Orthographic camera fitted to the posed body: from just above the head down
## to mid-thigh (the card covers the rest), wide enough for outflung arms.
## With `grow`, the viewport then grows (at the same scale) by however much the
## upper body can swing past that when the camera nudge tilts it, and `framed`
## reports where the original area now sits inside it.
func _frame(yaw: float) -> void:
	var dir := (Vector3(cos(yaw), 0, -sin(yaw)) + Vector3(0, tan(deg_to_rad(VIEW_PITCH)), 0)).normalized()
	var look := Transform3D.IDENTITY.looking_at(-dir, Vector3.UP)
	var right := look.basis.x
	var up := look.basis.y
	var head: Node3D = parts.get("head")
	var pelvis: Node3D = parts.get("pelvis")
	var lo_y := pelvis.global_position.y - 0.42
	# the upper body can be knocked up to NUDGE_MAX about the waist in any
	# direction (see nudge), so fit it at every such tilt too
	var abdomen: Node3D = parts.get("abdomen")
	var waist := abdomen.global_position if abdomen else Vector3.ZERO
	var tilts: Array = [Basis.IDENTITY]
	for i in range(-1, 2):
		for j in range(-1, 2):
			for k in range(-1, 2):
				if i != 0 or j != 0 or k != 0:
					tilts.append(Basis(Vector3(i, j, k).normalized(), NUDGE_MAX))
	# view-plane bounds [x0, x1, y0, y1]: at rest, and swept through every tilt
	var b := [INF, -INF, INF, -INF]
	var s := [INF, -INF, INF, -INF]
	for mi in _meshes(parts["pelvis"]):
		var aabb: AABB = mi.global_transform * mi.get_aabb()
		var upper: bool = grow and abdomen != null and abdomen.is_ancestor_of(mi)
		for k in 8:
			for tilt in (tilts if upper else [Basis.IDENTITY]):
				var c: Vector3 = waist + (tilt as Basis) * (aabb.get_endpoint(k) - waist)
				if c.y < lo_y:
					c.y = lo_y
				var p := Vector2(c.dot(right), c.dot(up))
				for r in ([b, s] if tilt == Basis.IDENTITY else [s]):
					r[0] = minf(r[0], p.x)
					r[1] = maxf(r[1], p.x)
					r[2] = minf(r[2], p.y)
					r[3] = maxf(r[3], p.y)
	var aspect := float(size.x) / size.y
	var margin := 0.06
	var h := maxf(b[3] - b[2], (b[1] - b[0]) / aspect) + 2.0 * margin
	# keep the head near the top; any extra height goes below, behind the card
	var cy: float = b[3] + margin - h * 0.5
	var cx: float = (b[0] + b[1]) * 0.5
	# grow each side by whole pixels to take in the swept bounds, same scale
	var ppm := size.y / h
	var half := Vector2(h * aspect, h) * 0.5
	var el := maxi(0, ceili((cx - half.x - (s[0] - margin)) * ppm))
	var er := maxi(0, ceili((s[1] + margin - (cx + half.x)) * ppm))
	var eb := maxi(0, ceili((cy - half.y - (s[2] - margin)) * ppm))
	var et := maxi(0, ceili((s[3] + margin - (cy + half.y)) * ppm))
	cx += (er - el) * 0.5 / ppm
	cy += (et - eb) * 0.5 / ppm
	size += Vector2i(el + er, et + eb)
	h = size.y / ppm
	var center := right * cx + up * cy
	center += dir * (dir.dot(head.global_position - center))
	cam.size = h
	cam.transform = Transform3D(look.basis, center + dir * 6.0)
	cam.near = 0.5
	cam.far = 12.0
	framed.emit(Vector2(el, et) / res_scale)


## Re-read every joint angle from poses.gd (after it was edited), or switch to
## another pose. The framing stays as built.
func repose(pose := "") -> void:
	if pose != "":
		pose_name = pose
	for part in parts:
		if PARENT.has(part) and part != "abdomen":   # the abdomen is posed every frame
			parts[part].basis = Poses.basis(pose_name, part)
		elif part.begins_with("clavicle"):
			parts[part].basis = Poses.clavicle_basis(pose_name, part)
	if parts.has("pelvis"):
		parts["pelvis"].position = Poses.offset(pose_name)
		parts["pelvis"].basis = Poses.basis(pose_name, "pelvis")


## Size of the texture on screen, in display pixels.
func display_size() -> Vector2:
	return Vector2(size) / res_scale


func _meshes(n: Node) -> Array:
	var out: Array = []
	if n is MeshInstance3D:
		out.append(n)
	for c in n.get_children():
		if c != face:
			out.append_array(_meshes(c))
	return out


func _process(delta: float) -> void:
	t = fmod(t + delta, LOOP)
	if face:
		face.update(t)
	if breath:
		breath.update(t)
	if bruises:
		bruises.update(wounds_until)
	if nosebleed:
		nosebleed.redraw()
	_step_spring(delta)
	var pelvis: Node3D = parts.get("pelvis")
	if pelvis:
		var sway := 0.0 if still else deg_to_rad(SWAY) * sin(TAU * t / 7.0 + _phase)
		var rest := Basis(Vector3(0, 1, 0), sway * 0.6) * Basis(Vector3(1, 0, 0), sway * 0.4)
		pelvis.basis = rest * Poses.basis(pose_name, "pelvis")
	var abdomen: Node3D = parts.get("abdomen")
	if abdomen and pelvis:
		var pose := Poses.basis(pose_name, "abdomen")
		var ang := _spring.length()
		if ang > 1e-5:
			# turn about the waist joint by the world-space spring, written in the pelvis's frame
			var turn := pelvis.basis.inverse() * Basis(_spring / ang, ang) * pelvis.basis
			abdomen.basis = turn * pose
		else:
			abdomen.basis = pose


## The main camera turned by `turn`, expressed in that camera's own axes (x
## right, y up, z back). Knock the upper body by part of it, mapped onto this
## portrait's camera so it reads the same way on screen.
func nudge(turn: Quaternion) -> void:
	if cam == null or not cam.is_inside_tree():
		return
	# q and -q are the same rotation; take the short way round, else a sign flip
	# between frames reads as a near-full turn
	if turn.w < 0.0:
		turn = -turn
	var ang := turn.get_angle()
	if ang < 1e-6 or ang > NUDGE_CUT:
		return
	var axis := turn.get_axis().normalized()
	# a camera turn R looks like the world turning by R⁻¹ about the target
	var world_axis := cam.global_basis * axis
	var knock := world_axis * (-ang * NUDGE_GAIN * NUDGE_SIGN)
	# Soft limit: add the knock in "unsaturated" coordinates, u = MAX·atanh(|s|/MAX),
	# and map back with tanh. Small knocks pass through as they are; the closer
	# the body already is to NUDGE_MAX, the less each knock moves it, so it eases
	# toward the limit without reaching it.
	var r := minf(_spring.length() / NUDGE_MAX, 0.999)
	var u := _spring.normalized() * NUDGE_MAX * 0.5 * log((1.0 + r) / (1.0 - r)) + knock
	var ul := u.length()
	_spring = u / ul * NUDGE_MAX * tanh(ul / NUDGE_MAX) if ul > 1e-9 else Vector3.ZERO


## Damped spring back to the pose, in small fixed substeps so it stays stable
## at any frame rate.
func _step_spring(delta: float) -> void:
	if _spring == Vector3.ZERO and _spring_vel == Vector3.ZERO:
		return
	var w := TAU * SPRING_HZ
	var k := w * w
	var c := 2.0 * SPRING_DAMP * w
	var left := minf(delta, 0.1)
	while left > 0.0:
		var h := minf(left, 1.0 / 240.0)
		_spring_vel += (-k * _spring - c * _spring_vel) * h
		_spring += _spring_vel * h
		left -= h
	if _spring.length() < 1e-4 and _spring_vel.length() < 1e-3:
		_spring = Vector3.ZERO
		_spring_vel = Vector3.ZERO
