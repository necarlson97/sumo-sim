extends Node3D
## The topknot lab: interpretations of a sumo topknot (topknot.gd) side by side,
## the challenger's plain chonmage on the left and the champion's ōichō (ginkgo
## leaf) on the right, to pick a way of telling a self-play match's two
## generations apart that suits the flat Memphis look.
##
##   godot --path godot_viewer res://topknot_lab.tscn -- [--style=knot|cap|crest|dots|semi]
##       [--color=ink|belt|skin|navy] [--cap=0|1] [--wrestler=ID] [--b=ID] [--cam=front|three_quarter|side|high|back]
##
## Stills: `--shot=F:\abs\out.png` saves one frame and quits; `--sheet=F:\abs\dir`
## saves every style from every camera (<style>_<cam>.png) and quits.
## Controls: right-drag orbit | wheel zoom | 1-5 camera | H style | K colour | T cap on / off / style's | N next wrestler

const Style = preload("res://style.gd")
const Posed = preload("res://posed_wrestler.gd")
const Topknot = preload("res://topknot.gd")

## yaw° round from the front (+ toward the wrestlers' left), pitch°, distance, fov
const CAMS := {
	"front": [0.0, 14.0, 1.15, 28.0],
	"three_quarter": [35.0, 10.0, 1.15, 28.0],
	"side": [90.0, 6.0, 1.15, 28.0],
	"high": [25.0, 45.0, 1.15, 28.0],
	"back": [150.0, 15.0, 1.15, 28.0],
}
const CAM_KEYS := ["front", "three_quarter", "side", "high", "back"]
const COLORS := ["ink", "navy", "belt", "skin"]
const APART := 0.3     # m from the middle to each wrestler, across the view

var styles: Array = Topknot.STYLES.keys()
var style := 0
var color := 0
var cap := -1                # -1: as the style has it, 0 off, 1 on
var cam_name := "three_quarter"
var ids: Array = []
var id_a := "iron_furnace"
var id_b := ""
var sides: Array = []        # [{w, knot, belt, skin, tag}], challenger then champion
var cam: Camera3D
var cam_yaw := 0.0
var cam_pitch := 0.0
var cam_dist := 1.7
var caption: Label
var help: Label
var shot := ""
var sheet := ""
var _sheet_jobs: Array = []
var _wait := 0.6


func _ready() -> void:
	get_tree().root.theme = Style.theme()
	for arg in OS.get_cmdline_user_args():
		var v := arg.get_slice("=", 1)
		if arg.begins_with("--style="):
			style = maxi(styles.find(v), 0)
		elif arg.begins_with("--color="):
			color = maxi(COLORS.find(v), 0)
		elif arg.begins_with("--cap="):
			cap = int(v)
		elif arg.begins_with("--wrestler="):
			id_a = v
		elif arg.begins_with("--b="):
			id_b = v
		elif arg.begins_with("--cam="):
			cam_name = v
		elif arg.begins_with("--shot="):
			shot = v
		elif arg.begins_with("--sheet="):
			sheet = v
	_build_environment()
	_build_ui()
	_build_wrestlers()
	_set_cam(cam_name)
	if sheet != "":
		DirAccess.make_dir_recursive_absolute(sheet)
		for s in styles.size():
			for c in CAM_KEYS:
				_sheet_jobs.append([s, c])
		_next_job()


func _read_json(rel: String):
	var path := ProjectSettings.globalize_path("res://").path_join(rel).simplify_path()
	return JSON.parse_string(FileAccess.get_file_as_string(path))


func _build_wrestlers() -> void:
	var bodies: Dictionary = _read_json("../data/museum_bodies.json")["wrestlers"]
	ids = bodies.keys()
	ids.sort()
	if not bodies.has(id_a):
		id_a = "iron_furnace"
	var b := id_b if bodies.has(id_b) else id_a
	for s in sides:
		s["w"].queue_free()
	sides.clear()
	for k in 2:
		var id: String = id_a if k == 0 else b
		var geoms: Array = []
		for g in bodies[id]["geoms"]:
			geoms.append(g.duplicate(true))
		var data := {"geoms": geoms}
		Style.recolor(data)
		var w: Node3D = Posed.new()
		w.build(bodies[id], "a_", geoms)
		add_child(w)
		w.place({})
		w.hair.visible = false
		var knot: Node3D = Topknot.new()
		w.parts["head"].add_child(knot)
		var tag := Label3D.new()
		tag.text = ["challenger · chonmage", "champion · ōichō"][k]
		tag.font_size = 40
		tag.pixel_size = 0.0008
		tag.modulate = Style.INK
		tag.outline_size = 0
		tag.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		tag.no_depth_test = true
		add_child(tag)
		var look: Dictionary = data["looks"]["a_"]
		sides.append({"w": w, "knot": knot, "belt": look["belt"], "skin": look["skin"], "tag": tag})
	_grow()


func _hair_color(side: Dictionary) -> Color:
	match COLORS[color]:
		"navy":
			return Color("3d4a7a")
		"belt":
			return side["belt"]
		"skin":     # the skin's own hue, much darker
			var s: Color = side["skin"]
			return Color.from_ok_hsl(s.ok_hsl_h, minf(s.ok_hsl_s * 1.4, 1.0), 0.28)
	return Style.INK


func _grow() -> void:
	for k in sides.size():
		var s: Dictionary = sides[k]
		var g: Dictionary = s["w"].geoms["head"][1]
		var gp: Array = g["pos"]
		s["knot"].setup(Vector3(gp[0], gp[1], gp[2]), float(g["size"][0]), styles[style],
				"plain" if k == 0 else "oicho", _hair_color(s), cap)
	_caption()


func _caption() -> void:
	var c: String = ["style's", "off", "on"][cap + 1]
	caption.text = "%s  ·  %s  ·  hair %s  ·  cap %s  ·  %s" % [styles[style], Topknot.STYLES[styles[style]], COLORS[color], c, id_a]


func _process(delta: float) -> void:
	if shot == "" and sheet == "":
		return
	_wait -= delta
	if _wait > 0.0:
		return
	if sheet != "":
		var j: Array = _sheet_jobs.pop_front()
		get_viewport().get_texture().get_image().save_png(sheet.path_join("%s_%s.png" % [styles[j[0]], j[1]]))
		if _sheet_jobs.is_empty():
			get_tree().quit()
		else:
			_next_job()
		return
	get_viewport().get_texture().get_image().save_png(shot)
	get_tree().quit()


func _next_job() -> void:
	var j: Array = _sheet_jobs[0]
	style = j[0]
	_grow()
	_set_cam(j[1])
	_wait = 0.25


# ---------------------------------------------------------------------- scene

func _set_cam(name_: String) -> void:
	if not CAMS.has(name_):
		name_ = "three_quarter"
	cam_name = name_
	var c: Array = CAMS[name_]
	cam_yaw = deg_to_rad(c[0])
	cam_pitch = deg_to_rad(c[1])
	cam_dist = c[2]
	cam.fov = c[3]
	_update_camera()


## The camera orbits the point between the two heads; the wrestlers stand apart
## across its view (they keep facing +x), so no view hides one behind the other.
func _update_camera() -> void:
	var dir := Vector3(cos(cam_pitch) * cos(cam_yaw), sin(cam_pitch), -cos(cam_pitch) * sin(cam_yaw))
	var across := Vector3(-dir.z, 0.0, dir.x).normalized()     # the view's right, level
	if across.length_squared() < 0.5:
		across = Vector3(0, 0, -1)
	var head_y := 0.0
	for k in sides.size():
		var w: Node3D = sides[k]["w"]
		w.position = across * (-APART if k == 1 else APART)
		var head: Node3D = w.parts["head"]
		head_y = head.global_position.y + 0.12
		sides[k]["tag"].position = Vector3(w.position.x, head_y + 0.2, w.position.z)
	var aim := Vector3(0, head_y + 0.02, 0)
	cam.position = aim + dir * cam_dist
	cam.look_at(aim, Vector3.UP)


func _build_environment() -> void:
	var env := WorldEnvironment.new()
	env.environment = Style.environment()
	add_child(env)
	add_child(Style.sun())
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
	help = Style.label("right-drag orbit  ·  wheel zoom  ·  1-5 camera  ·  H style  ·  K colour  ·  T cap  ·  N next wrestler", 13, Style.INK_SOFT, 600)
	help.position = Vector2(18, 40)
	ui.add_child(help)
	add_child(ui)
	if shot != "":
		help.visible = false


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseMotion and (event.button_mask & (MOUSE_BUTTON_MASK_RIGHT | MOUSE_BUTTON_MASK_MIDDLE)):
		cam_yaw += event.relative.x * 0.01
		cam_pitch = clampf(cam_pitch + event.relative.y * 0.01, -1.3, 1.3)
		_update_camera()
	elif event is InputEventMouseButton and event.pressed and event.button_index in [MOUSE_BUTTON_WHEEL_UP, MOUSE_BUTTON_WHEEL_DOWN]:
		cam_dist = clampf(cam_dist * (0.9 if event.button_index == MOUSE_BUTTON_WHEEL_UP else 1.1), 0.4, 6.0)
		_update_camera()
	elif event is InputEventKey and event.pressed:
		match event.keycode:
			KEY_1, KEY_2, KEY_3, KEY_4, KEY_5:
				_set_cam(CAM_KEYS[event.keycode - KEY_1])
			KEY_H:
				style = (style + 1) % styles.size()
				_grow()
			KEY_K:
				color = (color + 1) % COLORS.size()
				_grow()
			KEY_T:
				cap = (cap + 2) % 3 - 1
				_grow()
			KEY_N:
				id_a = ids[(ids.find(id_a) + 1) % ids.size()]
				id_b = ""
				_build_wrestlers()
				_update_camera()
