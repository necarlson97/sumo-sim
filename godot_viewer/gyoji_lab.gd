extends Node3D
## The gyoji lab: every serving gyoji (gyoji_dress.gd, data/gyoji.json) standing in
## seat order, most senior on the left, each in their rank's robe pattern and
## gunbai rim, with the anonymous training gyoji (solid, plain gunbai) at the right
## end; name, seat, rank and pattern under each. For judging the patterns' look and
## their order of boldness.
##
## `-- [--day=Y-MM-DD] [--only=0,3,anon] [--pattern=N] [--front] [--yaw=DEG]
## [--dist=M] [--look-y=M] [--dl=L] [--turn=T] [--stroke=M] [--rim=out|in] [--rim-split=contour|side|radial] [--dashes=N] [--shot=F:\abs\out.png]`: --pattern puts every gyoji in one pattern
## (PATTERNS index) to compare it across colours; --front faces them square on
## (default a three-quarter turn); --dl / --turn / --stroke / --rim try other
## GyojiDress knobs (pattern lightness gap, head-to-toe hue drift, line weight in m,
## the gunbai's rim as its outline or a band inside it). Drag orbits, wheel zooms.

const Style = preload("res://style.gd")
const Figure = preload("res://announcer_figure.gd")
const Rig = preload("res://announcer_rig.gd")
const GyojiPoses = preload("res://announcer_poses.gd")
const GyojiDress = preload("res://gyoji_dress.gd")
const CanonTime = preload("res://canon_time.gd")

const SPACING := 0.95
const GUNBAI_SIZE := 0.6
const GUNBAI_GRIP := 0.31

var shot := ""
var _shot_wait := 1.0
var _cam: Camera3D
var _yaw := 0.0
var _pitch := -0.12
var _dist := 0.0
var _center := Vector3.ZERO
var _look_y := 0.7         # m, the height the camera looks at (`--look-y=1.5`: the faces)
var _drag := false


func _ready() -> void:
	var only: Array = []
	var force := -1
	var turn := 25.0
	var day := -1
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--shot="):
			shot = arg.substr(7)
		elif arg.begins_with("--only="):
			only = Array(arg.substr(7).split(","))
		elif arg.begins_with("--pattern="):
			force = int(arg.substr(10))
		elif arg == "--front":
			turn = 0.0
		elif arg.begins_with("--yaw="):
			_yaw = deg_to_rad(float(arg.substr(6)))
		elif arg.begins_with("--dist="):
			_dist = float(arg.substr(7))
		elif arg.begins_with("--look-y="):
			_look_y = float(arg.substr(9))
		elif arg.begins_with("--dl="):
			GyojiDress.pat_dl = float(arg.substr(5))
		elif arg.begins_with("--turn="):
			GyojiDress.pat_turn = float(arg.substr(7))
		elif arg.begins_with("--stroke="):
			GyojiDress.stroke = float(arg.substr(9))
		elif arg.begins_with("--rim-split="):
			GyojiDress.rim_split = ["radial", "contour", "side"].find(arg.substr(12))
		elif arg.begins_with("--dashes="):
			GyojiDress.rim_dashes = int(arg.substr(9))
		elif arg.begins_with("--rim="):
			GyojiDress.rim_out = arg.substr(6) != "in"
		elif arg.begins_with("--day="):
			day = CanonTime.parse(arg.substr(6))
	var env := WorldEnvironment.new()
	env.environment = Style.environment()
	add_child(env)
	add_child(Style.sun(-40.0, 25.0))
	var floor_mi := MeshInstance3D.new()
	var pm := PlaneMesh.new()
	pm.size = Vector2(40, 40)
	floor_mi.mesh = pm
	floor_mi.material_override = Style.toon(Style.HORIZON, 0.0)
	add_child(floor_mi)

	var list: Array = GyojiDress.top(99) if day < 0 else GyojiDress.active(day)
	list.append({"id": "anon", "name": "(training)", "seat": -1,
		"skin": Style.gyoji_skin([Style.CORAL, Style.SKY]).to_html(false),
		"robe": Style.gyoji_robe([Style.CORAL, Style.SKY]).to_html(false), "gunbai": "#ffe08a"})
	if not only.is_empty():
		list = list.filter(func(g): return str(g["seat"]) in only or (g["id"] == "anon" and "anon" in only))
	var poses := Rig.load_all(GyojiPoses.POSES)
	var p: PackedVector3Array = poses["stand"]["p"]
	var n := list.size()
	for i in n:
		var g: Dictionary = list[i]
		if force >= 0 and g["id"] != "anon":
			g = g.duplicate()
			g["seat"] = GyojiDress.PATTERNS.size() - 1 - force if force > 0 else -1
		var lk := GyojiDress.look(g)
		var holder := Node3D.new()
		holder.position = Vector3((i - (n - 1) * 0.5) * SPACING, 0.0, 0.0)
		holder.rotation.y = deg_to_rad(turn)
		add_child(holder)
		var f = Figure.new()
		f.skin = lk["skin"]
		f.robe = lk["robe"]
		f.face_info = {"eyes": lk["eyes"], "mouth": lk["mouth"], "name": "gyoji"}
		holder.add_child(f)
		f.set_pose(p)
		f.dress(lk)
		var gb := MeshInstance3D.new()
		var quad := QuadMesh.new()
		quad.size = Vector2.ONE * GUNBAI_SIZE
		gb.mesh = quad
		gb.material_override = GyojiDress.gunbai_material(GUNBAI_SIZE, GUNBAI_GRIP)
		gb.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		gb.position = p[Rig.HAND_R] + Vector3(-0.02, GUNBAI_SIZE * GUNBAI_GRIP, 0.05)
		gb.set_instance_shader_parameter("tint", lk["gunbai"])
		GyojiDress.gunbai_rim(gb, lk)
		f.add_child(gb)
		var label := Label3D.new()
		var seat := int(g["seat"])
		label.text = "%s\n%s\n%s" % [str(g["name"]),
			("seat %d  %s" % [seat, GyojiDress.rank_of(seat)]) if seat >= 0 else "anonymous",
			GyojiDress.PATTERNS[lk["pattern"]]]
		label.font_size = 28
		label.pixel_size = 0.0022
		label.modulate = Style.INK
		label.outline_size = 0
		label.position = Vector3((i - (n - 1) * 0.5) * SPACING, 0.02, 0.75)
		label.rotation.x = -1.2
		add_child(label)
	_center = Vector3(0.0, _look_y, 0.2)
	if _dist <= 0.0:
		_dist = 1.5 + n * 0.7
	_cam = Camera3D.new()
	_cam.fov = 35.0
	add_child(_cam)
	_place_cam()


func _place_cam() -> void:
	var dir := Vector3(sin(_yaw) * cos(_pitch), -sin(_pitch), cos(_yaw) * cos(_pitch))
	_cam.global_position = _center + dir * _dist
	_cam.look_at(_center, Vector3.UP)


func _unhandled_input(e: InputEvent) -> void:
	if e is InputEventMouseButton:
		if e.button_index == MOUSE_BUTTON_LEFT:
			_drag = e.pressed
		elif e.button_index == MOUSE_BUTTON_WHEEL_UP and e.pressed:
			_dist *= 0.9
		elif e.button_index == MOUSE_BUTTON_WHEEL_DOWN and e.pressed:
			_dist /= 0.9
		_place_cam()
	elif e is InputEventMouseMotion and _drag:
		_yaw -= e.relative.x * 0.006
		_pitch = clampf(_pitch - e.relative.y * 0.006, -1.4, 0.4)
		_place_cam()


func _process(delta: float) -> void:
	if shot != "":
		_shot_wait -= delta
		if _shot_wait <= 0.0:
			get_viewport().get_texture().get_image().save_png(shot)
			get_tree().quit()
