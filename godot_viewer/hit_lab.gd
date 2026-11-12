extends Node3D
## The hit lab: one wrestler face on, taking a scripted run of blows, to look at
## what a hit sets off (hit_fx.gd): the wince, the head's flinch, nosebleeds.
##
##   godot --path godot_viewer res://hit_lab.tscn -- [--wrestler=ID] [--cam=front|face|three_quarter]
##
## Stills: `-- --shot=/abs/out.png [--at=S]` runs the script to S seconds
## (default 9) on the fixed clock, saves one frame and quits.
## Tilt: `-- --tilt=ROLL,PITCH [--tilt-at=S]` tips the wrestler about the head
## (degrees; roll + toward the wrestler's right, pitch + leaning back), easing
## in over a second from S (default 0), to see blood follow gravity.
##
## Controls: click the head to hit it there (shift: hard) | right-drag orbit |
## wheel zoom | ← → roll, ↑ ↓ lean back / forward, 0 level | R restart |
## space pause | 1 2 3 camera

const Style = preload("res://style.gd")
const Posed = preload("res://posed_wrestler.gd")
const HitFx = preload("res://hit_fx.gd")

const DT := 1.0 / 120.0
const TILT_RATE := 60.0       # °/s while an arrow key is held
const TILT_EASE := 1.0        # s a scripted tilt takes to come in
## The faux bout: [t, side, up, strength]. side / up: where on the face, in head
## radii (side + toward the wrestler's left); the blow comes straight at the face.
const SCRIPT := [
	[0.6, -0.65, 0.05, 0.5],    # a slap on the right cheek: wince and flinch, no blood
	[1.6, 0.06, -0.10, 0.6],    # on the nose: it starts
	[2.9, -0.10, -0.06, 0.8],
	[4.2, 0.00, -0.15, 1.0],    # a full thrust: both nostrils, hard
	[6.0, 0.55, 0.30, 0.6],     # the left brow: no more blood
]
const CAMS := {
	"front": [Vector3(0, -0.28, 0), 1.7, 0.0, 30.0],     # aim offset from the head, distance, yaw°, fov
	"face": [Vector3(0, -0.04, 0), 0.75, 0.0, 30.0],
	"three_quarter": [Vector3(0, -0.25, 0), 1.7, 40.0, 30.0],
}

var w: Node3D
var fx
var cam: Camera3D
var cam_name := "front"
var cam_aim := Vector3.ZERO
var cam_yaw := 0.0
var cam_pitch := 0.0
var cam_dist := 1.7
var caption: Label
var paused := false
var next_hit := 0
var shot := ""
var shot_at := 9.0
var _acc := 0.0
var tilt := Vector2.ZERO          # by hand: roll, pitch in degrees
var script_tilt := Vector2.ZERO   # from --tilt, eased in from tilt_at
var tilt_at := 0.0
var _base := Transform3D.IDENTITY # the wrestler standing upright
var _pivot := Vector3.ZERO        # the head's centre, upright
var _shot_wait := 0.6


func _ready() -> void:
	get_tree().root.theme = Style.theme()
	var want := "iron_furnace"
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--wrestler="):
			want = arg.substr(11)
		elif arg.begins_with("--cam="):
			cam_name = arg.substr(6)
		elif arg.begins_with("--shot="):
			shot = arg.substr(7)
		elif arg.begins_with("--at="):
			shot_at = float(arg.substr(5))
		elif arg.begins_with("--tilt="):
			var v := arg.substr(7).split(",")
			script_tilt = Vector2(float(v[0]), float(v[1]) if v.size() > 1 else 0.0)
		elif arg.begins_with("--tilt-at="):
			tilt_at = float(arg.substr(10))
	_build_environment()
	_build_wrestler(want)
	_build_ui()
	_set_cam(cam_name)
	if shot != "":
		paused = true
		caption.visible = false
		while fx.t < shot_at - 1e-6:
			_step()
	fx.redraw()


func _read_json(rel: String):
	var path := ProjectSettings.globalize_path("res://").path_join(rel).simplify_path()
	return JSON.parse_string(FileAccess.get_file_as_string(path))


func _build_wrestler(id: String) -> void:
	var bodies: Dictionary = _read_json("../data/museum_bodies.json")["wrestlers"]
	if not bodies.has(id):
		push_warning("no wrestler %s; using iron_furnace" % id)
		id = "iron_furnace"
	var geoms: Array = []
	for g in bodies[id]["geoms"]:
		geoms.append(g.duplicate(true))
	Style.recolor({"geoms": geoms})
	w = Posed.new()
	w.build(bodies[id], "a_", geoms)
	add_child(w)
	w.set_process(false)          # the lab's clock drives the face and breath
	w.place({})
	_base = w.transform
	_pivot = _head_center()
	fx = HitFx.new()
	add_child(fx)
	fx.setup(w)


func _step() -> void:
	while next_hit < SCRIPT.size() and SCRIPT[next_hit][0] <= fx.t + 1e-6:
		var h: Array = SCRIPT[next_hit]
		_hit_face(h[1], h[2], h[3])
		next_hit += 1
	_apply_tilt()
	fx.step(DT)


## Tip the wrestler about the head's centre: the hand tilt plus the scripted one.
func _apply_tilt() -> void:
	var k := clampf((fx.t - tilt_at) / TILT_EASE, 0.0, 1.0)
	var a := tilt + script_tilt * (k * k * (3.0 - 2.0 * k))
	var r := Basis(Vector3.RIGHT, deg_to_rad(a.x)) * Basis(Vector3.BACK, deg_to_rad(a.y))
	w.transform = Transform3D(r, _pivot - r * _pivot) * _base


## A blow straight at the face, landing `side` / `up` head radii off its middle.
func _hit_face(side: float, up: float, strength: float) -> void:
	var c := _head_center()
	var r := _head_radius()
	var head: Node3D = w.parts["head"]
	var local := Vector3(sqrt(maxf(1.0 - side * side - up * up, 0.0)), up, -side)
	var p: Vector3 = c + head.global_basis * local * r
	fx.hit({"part": "head", "point": p, "dir": -(head.global_basis * Vector3.RIGHT).normalized(), "strength": strength})


func _head_center() -> Vector3:
	var mi: MeshInstance3D = w.geoms["head"][0]
	return mi.global_position


func _head_radius() -> float:
	return float(w.geoms["head"][1]["size"][0])


func _process(delta: float) -> void:
	var turn := Vector2(Input.get_axis("ui_right", "ui_left"), Input.get_axis("ui_down", "ui_up"))
	if turn != Vector2.ZERO:
		tilt += turn * TILT_RATE * delta
		_apply_tilt()
	if not paused:
		_acc += delta
		while _acc >= DT:
			_acc -= DT
			_step()
	fx.redraw()
	if caption.visible:
		caption.text = "t %.1f s   blows %d   drops %d   roll %d°  pitch %d°%s" % [fx.t, fx.events.size(), fx.nosebleed.drop_count(),
			roundi(tilt.x + script_tilt.x), roundi(tilt.y + script_tilt.y), "   (paused)" if paused else ""]
	if shot != "":
		_shot_wait -= delta
		if _shot_wait <= 0.0:
			get_viewport().get_texture().get_image().save_png(shot)
			get_tree().quit()


func _restart() -> void:
	fx.reset()
	next_hit = 0
	_acc = 0.0


# ---------------------------------------------------------------------- scene

func _set_cam(name_: String) -> void:
	if not CAMS.has(name_):
		name_ = "front"
	cam_name = name_
	var c: Array = CAMS[name_]
	# the wrestler faces +x; the camera sits out in front, turned `yaw` toward the wrestler's left
	cam_aim = _head_center() + c[0]
	cam_yaw = deg_to_rad(c[2])
	cam_pitch = 0.03
	cam_dist = c[1]
	cam.fov = c[3]
	_update_camera()


func _update_camera() -> void:
	var dir := Vector3(cos(cam_pitch) * cos(cam_yaw), sin(cam_pitch), -cos(cam_pitch) * sin(cam_yaw))
	cam.position = cam_aim + dir * cam_dist
	cam.look_at(cam_aim, Vector3.UP)


func _build_environment() -> void:
	var env := WorldEnvironment.new()
	env.environment = Style.environment()
	add_child(env)
	add_child(Style.sun(-40.0, 60.0))
	cam = Camera3D.new()
	add_child(cam)
	var paper := CanvasLayer.new()
	paper.layer = 0
	var grain := ColorRect.new()
	grain.set_anchors_preset(Control.PRESET_FULL_RECT)
	grain.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var gm := ShaderMaterial.new()
	gm.shader = load("res://paper.gdshader")
	grain.material = gm
	paper.add_child(grain)
	add_child(paper)


func _build_ui() -> void:
	var ui := CanvasLayer.new()
	ui.layer = 1
	caption = Style.label("", 16, Style.INK)
	caption.position = Vector2(18, 14)
	ui.add_child(caption)
	var help := Style.label("click the head to hit (shift: hard)  ·  right-drag orbit  ·  wheel zoom  ·  arrows tilt (0 level)  ·  R restart  ·  space pause  ·  1 2 3 camera", 13, Style.INK_SOFT, 600)
	help.position = Vector2(18, 40)
	ui.add_child(help)
	add_child(ui)
	if shot != "":
		help.visible = false


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseMotion and (event.button_mask & (MOUSE_BUTTON_MASK_RIGHT | MOUSE_BUTTON_MASK_MIDDLE)):
		cam_yaw -= event.relative.x * 0.01
		cam_pitch = clampf(cam_pitch + event.relative.y * 0.01, -1.3, 1.3)
		_update_camera()
	elif event is InputEventMouseButton and event.pressed and event.button_index in [MOUSE_BUTTON_WHEEL_UP, MOUSE_BUTTON_WHEEL_DOWN]:
		cam_dist = clampf(cam_dist * (0.9 if event.button_index == MOUSE_BUTTON_WHEEL_UP else 1.1), 0.3, 6.0)
		_update_camera()
	elif event is InputEventMouseButton and event.pressed and event.button_index == MOUSE_BUTTON_LEFT:
		var o := cam.project_ray_origin(event.position)
		var d := cam.project_ray_normal(event.position)
		var c := _head_center()
		var r := _head_radius()
		var b := d.dot(o - c)
		var disc := b * b - ((o - c).length_squared() - r * r)
		if disc >= 0.0:
			var p := o + d * (-b - sqrt(disc))
			fx.hit({"part": "head", "point": p, "dir": d, "strength": 1.0 if event.shift_pressed else 0.6})
	elif event is InputEventKey and event.pressed:
		match event.keycode:
			KEY_R:
				_restart()
			KEY_SPACE:
				paused = not paused
			KEY_1:
				_set_cam("front")
			KEY_2:
				_set_cam("face")
			KEY_0:
				tilt = Vector2.ZERO
				_apply_tilt()
			KEY_3:
				_set_cam("three_quarter")
