extends Node3D
## The hair lab: one wrestler seen from behind, to look at body hair
## (body_hair.gd) on the upper back and shoulders.
##
##   godot --path godot_viewer res://hair_lab.tscn -- [--wrestler=ID] [--hair=STYLE|none] [--amount=A] [--cam=back|high|three_quarter|side]
##
## Stills: `-- --shot=/abs/out.png` saves one frame and quits.
## Each wrestler starts in the style from their roster entry (none if it has none).
## Controls: right-drag orbit | wheel zoom | 1-4 camera | ↑ ↓ amount | H next hair style (… none) | N next wrestler

const Style = preload("res://style.gd")
const Posed = preload("res://posed_wrestler.gd")
const BodyHair = preload("res://body_hair.gd")

## aim height above the chest centre, distance, yaw° (0: straight behind, + round
## to the wrestler's left), pitch°, fov
const CAMS := {
	"back": [0.0, 2.0, 0.0, 6.0, 30.0],
	"high": [0.0, 1.8, 15.0, 35.0, 30.0],
	"three_quarter": [-0.05, 2.0, 45.0, 10.0, 30.0],
	"side": [-0.05, 2.0, 90.0, 5.0, 30.0],
}

var w: Node3D
var hair
var cam: Camera3D
var cam_aim := Vector3.ZERO
var cam_yaw := 0.0
var cam_pitch := 0.0
var cam_dist := 2.0
var caption: Label
var ids: Array = []
var id := "iron_furnace"
var amount := 1.0
var styles: Array = []     # body_hair.gd styles, then "none"
var style := 0
var forced := ""           # --hair: the style for the first wrestler instead of theirs
var shot := ""
var _shot_wait := 0.6


func _ready() -> void:
	get_tree().root.theme = Style.theme()
	var cam_name := "back"
	styles = Array(BodyHair.styles()) + ["none"]
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--wrestler="):
			id = arg.substr(11)
		elif arg.begins_with("--amount="):
			amount = float(arg.substr(9))
		elif arg.begins_with("--cam="):
			cam_name = arg.substr(6)
		elif arg.begins_with("--hair="):
			forced = arg.substr(7)
		elif arg.begins_with("--shot="):
			shot = arg.substr(7)
	_build_environment()
	_build_ui()
	_build_wrestler(id)
	_set_cam(cam_name)


func _read_json(rel: String):
	var path := ProjectSettings.globalize_path("res://").path_join(rel).simplify_path()
	return JSON.parse_string(FileAccess.get_file_as_string(path))


func _build_wrestler(want: String) -> void:
	var bodies: Dictionary = _read_json("../data/museum_bodies.json")["wrestlers"]
	ids = bodies.keys()
	ids.sort()
	if not bodies.has(want):
		push_warning("no wrestler %s; using iron_furnace" % want)
		want = "iron_furnace"
	id = want
	if w:
		w.queue_free()
	var geoms: Array = []
	for g in bodies[id]["geoms"]:
		geoms.append(g.duplicate(true))
	Style.recolor({"geoms": geoms})
	w = Posed.new()
	w.build(bodies[id], "a_", geoms)
	add_child(w)
	w.place({})
	hair = w.hair
	var want_style := forced if forced != "" else BodyHair.style_of(id)
	forced = ""
	style = maxi(styles.find(want_style if want_style != "" else "none"), 0)
	_grow_hair()


func _grow_hair() -> void:
	hair.setup(w.geoms, "" if styles[style] == "none" else styles[style], amount)
	_caption()


func _caption() -> void:
	caption.text = "%s   hair %s   amount %.2f" % [id, styles[style], amount]


func _process(delta: float) -> void:
	if shot != "":
		_shot_wait -= delta
		if _shot_wait <= 0.0:
			get_viewport().get_texture().get_image().save_png(shot)
			get_tree().quit()


# ---------------------------------------------------------------------- scene

func _set_cam(name_: String) -> void:
	if not CAMS.has(name_):
		name_ = "back"
	var c: Array = CAMS[name_]
	var chest: MeshInstance3D = w.geoms["chest"][0]
	cam_aim = chest.global_position + Vector3(0, c[0], 0)
	cam_dist = c[1]
	cam_yaw = deg_to_rad(c[2])
	cam_pitch = deg_to_rad(c[3])
	cam.fov = c[4]
	_update_camera()


func _update_camera() -> void:
	# the wrestler faces +x: behind is -x, their left is -z
	var dir := Vector3(-cos(cam_pitch) * cos(cam_yaw), sin(cam_pitch), -cos(cam_pitch) * sin(cam_yaw))
	cam.position = cam_aim + dir * cam_dist
	cam.look_at(cam_aim, Vector3.UP)


func _build_environment() -> void:
	var env := WorldEnvironment.new()
	env.environment = Style.environment()
	add_child(env)
	add_child(Style.sun(-40.0, -120.0))   # from behind, over the left shoulder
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
	var help := Style.label("right-drag orbit  ·  wheel zoom  ·  1-4 camera  ·  ↑ ↓ amount  ·  H hair style  ·  N next wrestler", 13, Style.INK_SOFT, 600)
	help.position = Vector2(18, 40)
	ui.add_child(help)
	add_child(ui)
	if shot != "":
		caption.visible = false
		help.visible = false


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseMotion and (event.button_mask & (MOUSE_BUTTON_MASK_RIGHT | MOUSE_BUTTON_MASK_MIDDLE)):
		cam_yaw += event.relative.x * 0.01
		cam_pitch = clampf(cam_pitch + event.relative.y * 0.01, -1.3, 1.3)
		_update_camera()
	elif event is InputEventMouseButton and event.pressed and event.button_index in [MOUSE_BUTTON_WHEEL_UP, MOUSE_BUTTON_WHEEL_DOWN]:
		cam_dist = clampf(cam_dist * (0.9 if event.button_index == MOUSE_BUTTON_WHEEL_UP else 1.1), 0.3, 6.0)
		_update_camera()
	elif event is InputEventKey and event.pressed:
		match event.keycode:
			KEY_1:
				_set_cam("back")
			KEY_2:
				_set_cam("high")
			KEY_3:
				_set_cam("three_quarter")
			KEY_4:
				_set_cam("side")
			KEY_UP, KEY_DOWN:
				amount = clampf(amount + (0.25 if event.keycode == KEY_UP else -0.25), 0.0, 3.0)
				_grow_hair()
			KEY_H:
				style = (style + 1) % styles.size()
				_grow_hair()
			KEY_N:
				_build_wrestler(ids[(ids.find(id) + 1) % ids.size()])
