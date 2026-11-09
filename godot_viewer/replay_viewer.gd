extends Node3D
## Plays back a replay JSON written by `scripts/watch.py --replay <file>`.
##
## Which file: `godot --path godot_viewer -- --replay=/abs/path.json`, otherwise
## the newest *.json in ../replays/.
##
## Controls: Space pause | Left/Right step | R restart | +/- speed | O open next file
##           drag (left mouse) orbit | wheel zoom | F follow wrestler A on/off

var frames: Array = []
var dt := 0.02
var bodies: Array[Node3D] = []
var play_time := 0.0
var speed := 1.0
var paused := false
var follow := true
var replay_files: PackedStringArray = []
var file_index := 0

var cam: Camera3D
var cam_yaw := 0.6
var cam_pitch := -0.35
var cam_dist := 5.0
var cam_target := Vector3(0, 0.9, 0)
var hud: Label


func _ready() -> void:
	_build_environment()
	replay_files = _find_replays()
	var path := ""
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--replay="):
			path = arg.substr(9)
	if path == "" and replay_files.size() > 0:
		path = replay_files[replay_files.size() - 1]
		file_index = replay_files.size() - 1
	if path == "":
		hud.text = "No replay found. Run scripts/watch.py --replay replays/x.json"
		return
	_load(path)


func _find_replays() -> PackedStringArray:
	var dir_path := ProjectSettings.globalize_path("res://").path_join("../replays").simplify_path()
	var out := PackedStringArray()
	var d := DirAccess.open(dir_path)
	if d == null:
		return out
	var names: Array = []
	for f in d.get_files():
		if f.ends_with(".json"):
			names.append(dir_path.path_join(f))
	names.sort_custom(func(a, b): return FileAccess.get_modified_time(a) < FileAccess.get_modified_time(b))
	for n in names:
		out.append(n)
	return out


func _build_environment() -> void:
	var env := WorldEnvironment.new()
	var e := Environment.new()
	e.background_mode = Environment.BG_COLOR
	e.background_color = Color(0.12, 0.13, 0.16)
	e.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	e.ambient_light_color = Color(0.5, 0.5, 0.55)
	e.ambient_light_energy = 0.6
	env.environment = e
	add_child(env)

	var sun := DirectionalLight3D.new()
	sun.rotation = Vector3(deg_to_rad(-55), deg_to_rad(35), 0)
	sun.shadow_enabled = true
	add_child(sun)

	cam = Camera3D.new()
	add_child(cam)

	hud = Label.new()
	hud.position = Vector2(12, 8)
	var layer := CanvasLayer.new()
	layer.add_child(hud)
	add_child(layer)


func _build_ring(radius: float) -> void:
	var floor_mi := MeshInstance3D.new()
	var plane := PlaneMesh.new()
	plane.size = Vector2(12, 12)
	floor_mi.mesh = plane
	floor_mi.material_override = _mat(Color(0.55, 0.47, 0.36))
	add_child(floor_mi)

	var dohyo := MeshInstance3D.new()
	var cyl := CylinderMesh.new()
	cyl.top_radius = radius
	cyl.bottom_radius = radius
	cyl.height = 0.01
	dohyo.mesh = cyl
	dohyo.position.y = 0.0
	dohyo.material_override = _mat(Color(0.76, 0.63, 0.46))
	add_child(dohyo)

	var rope := MeshInstance3D.new()
	var torus := TorusMesh.new()
	torus.inner_radius = radius - 0.04
	torus.outer_radius = radius + 0.04
	rope.mesh = torus
	rope.material_override = _mat(Color(0.92, 0.88, 0.72))
	add_child(rope)


func _mat(c: Color) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_color = c
	m.roughness = 0.8
	return m


func _v3(a: Array) -> Vector3:
	return Vector3(a[0], a[1], a[2])


func _q(a: Array) -> Quaternion:
	return Quaternion(a[0], a[1], a[2], a[3])


func _load(path: String) -> void:
	var text := FileAccess.get_file_as_string(path)
	var data = JSON.parse_string(text)
	if data == null:
		hud.text = "Could not parse " + path
		return
	for c in get_children():
		if c is Node3D and c.has_meta("replay"):
			c.queue_free()
	bodies.clear()
	frames = data["frames"]
	dt = data["dt"]
	if not has_meta("ring_built"):
		_build_ring(data["ring_radius"])
		set_meta("ring_built", true)

	for name in data["bodies"]:
		var n := Node3D.new()
		n.name = name
		n.set_meta("replay", true)
		add_child(n)
		bodies.append(n)
	for g in data["geoms"]:
		var mi := MeshInstance3D.new()
		var size: Array = g["size"]
		match g["type"]:
			"sphere":
				var s := SphereMesh.new()
				s.radius = size[0]
				s.height = 2.0 * size[0]
				mi.mesh = s
			"capsule":
				var c := CapsuleMesh.new()
				c.radius = size[0]
				c.height = size[1]
				mi.mesh = c
			"box":
				var b := BoxMesh.new()
				b.size = Vector3(size[0], size[1], size[2])
				mi.mesh = b
		var rgba: Array = g["rgba"]
		mi.material_override = _mat(Color(rgba[0], rgba[1], rgba[2], rgba[3]))
		mi.transform = Transform3D(Basis(_q(g["quat"])), _v3(g["pos"]))
		bodies[int(g["body"])].add_child(mi)
	play_time = 0.0
	paused = false
	var meta: Dictionary = data.get("meta", {})
	set_meta("title", "%s  [%s]" % [path.get_file(), meta.get("stage", "?")])


func _process(delta: float) -> void:
	if frames.is_empty():
		_update_camera()
		return
	if not paused:
		play_time += delta * speed
	var total := (frames.size() - 1) * dt
	play_time = clamp(play_time, 0.0, total)
	var f := play_time / dt
	var i0 := int(floor(f))
	var i1 := mini(i0 + 1, frames.size() - 1)
	var a: float = f - i0
	var fa: Dictionary = frames[i0]
	var fb: Dictionary = frames[i1]
	for k in bodies.size():
		var p := _v3(fa["p"][k]).lerp(_v3(fb["p"][k]), a)
		var q := _q(fa["q"][k]).slerp(_q(fb["q"][k]), a)
		bodies[k].transform = Transform3D(Basis(q), p)
	if follow and bodies.size() > 0:
		var tgt := bodies[0].position
		cam_target = cam_target.lerp(Vector3(tgt.x, 0.9, tgt.z), 0.1)
	_update_camera()
	hud.text = "%s\nt = %.2f / %.2f s   speed x%.2f %s\nSpace pause | <- -> step | R restart | +/- speed | O next file | F follow" % [
		get_meta("title", ""), play_time, total, speed, "(paused)" if paused else ""]


func _update_camera() -> void:
	var off := Vector3(cos(cam_pitch) * sin(cam_yaw), -sin(cam_pitch), cos(cam_pitch) * cos(cam_yaw)) * cam_dist
	cam.position = cam_target + off
	cam.look_at(cam_target, Vector3.UP)


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseMotion and (event.button_mask & MOUSE_BUTTON_MASK_LEFT):
		cam_yaw -= event.relative.x * 0.01
		cam_pitch = clamp(cam_pitch - event.relative.y * 0.01, -1.4, 0.3)
	elif event is InputEventMouseButton and event.pressed:
		if event.button_index == MOUSE_BUTTON_WHEEL_UP:
			cam_dist = max(1.0, cam_dist * 0.9)
		elif event.button_index == MOUSE_BUTTON_WHEEL_DOWN:
			cam_dist = min(20.0, cam_dist * 1.1)
	elif event is InputEventKey and event.pressed:
		match event.keycode:
			KEY_SPACE:
				paused = not paused
			KEY_RIGHT:
				paused = true
				play_time += dt
			KEY_LEFT:
				paused = true
				play_time -= dt
			KEY_R:
				play_time = 0.0
			KEY_EQUAL, KEY_PLUS, KEY_KP_ADD:
				speed = min(8.0, speed * 1.5)
			KEY_MINUS, KEY_KP_SUBTRACT:
				speed = max(0.05, speed / 1.5)
			KEY_F:
				follow = not follow
			KEY_O:
				replay_files = _find_replays()
				if replay_files.size() > 0:
					file_index = (file_index + 1) % replay_files.size()
					_load(replay_files[file_index])
