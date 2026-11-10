extends SubViewport
## A live portrait of one wrestler for their stat card: the same capsule body as
## in the replay, rebuilt as a joint hierarchy, held in one of the poses in
## poses.gd and rendered by its own camera into a transparent texture.
##
## It runs on its own looping clock (not the replay's), so the wrestler keeps
## blinking, breathing and swaying gently even while the bout is paused.

const Face = preload("res://face.gd")
const Breath = preload("res://breath.gd")
const BodyMarks = preload("res://body_marks.gd")
const Poses = preload("res://poses.gd")
const Style = preload("res://style.gd")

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

var pose_name := ""
var parts := {}             # part name -> Node3D
var face
var breath
var cam: Camera3D
var t := 0.0
var _phase := 0.0


## `data`: the parsed replay; `prefix`: "a_" / "b_"; `info`: that wrestler's
## replay "faces" entry ({} if none). `faces_left`: turn toward screen left.
func setup(data: Dictionary, prefix: String, info: Dictionary, pose: String, faces_left: bool, px: Vector2i) -> void:
	pose_name = pose
	size = px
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

	var pivots: Array = []
	for g in data["geoms"]:
		if not index.has(int(g["body"])):
			continue
		var gname: String = g["name"]
		var part: String = index[int(g["body"])]
		var mi := Style.geom_mesh(g)
		var kind := gname.trim_prefix(prefix)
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
			parts[part].add_child(face)
	breath = Breath.new()
	breath.setup({"name": info.get("name", prefix), "prefix": prefix}, TICK, int(LOOP / TICK) + 1, pivots)


## Orthographic camera fitted to the posed body: from just above the head down
## to mid-thigh (the card covers the rest), wide enough for outflung arms.
func _frame(yaw: float) -> void:
	var dir := (Vector3(cos(yaw), 0, -sin(yaw)) + Vector3(0, tan(deg_to_rad(VIEW_PITCH)), 0)).normalized()
	var look := Transform3D.IDENTITY.looking_at(-dir, Vector3.UP)
	var right := look.basis.x
	var up := look.basis.y
	var head: Node3D = parts.get("head")
	var pelvis: Node3D = parts.get("pelvis")
	var lo_y := pelvis.global_position.y - 0.42
	var x0 := INF
	var x1 := -INF
	var y0 := INF
	var y1 := -INF
	for mi in _meshes(parts["pelvis"]):
		var aabb: AABB = mi.global_transform * mi.get_aabb()
		for k in 8:
			var c := aabb.get_endpoint(k)
			if c.y < lo_y:
				c.y = lo_y
			x0 = minf(x0, c.dot(right))
			x1 = maxf(x1, c.dot(right))
			y0 = minf(y0, c.dot(up))
			y1 = maxf(y1, c.dot(up))
	var aspect := float(size.x) / size.y
	var margin := 0.06
	var h := maxf(y1 - y0, (x1 - x0) / aspect) + 2.0 * margin
	# keep the head near the top; any extra height goes below, behind the card
	var cy := y1 + margin - h * 0.5
	var cx := (x0 + x1) * 0.5
	var center := right * cx + up * cy
	center += dir * (dir.dot(head.global_position - center))
	cam.size = h
	cam.transform = Transform3D(look.basis, center + dir * 6.0)
	cam.near = 0.5
	cam.far = 12.0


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
	var pelvis: Node3D = parts.get("pelvis")
	if pelvis:
		var sway := deg_to_rad(SWAY) * sin(TAU * t / 7.0 + _phase)
		pelvis.basis = Basis(Vector3(0, 1, 0), sway * 0.6) * Basis(Vector3(1, 0, 0), sway * 0.4)
