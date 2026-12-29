extends Node3D
## The stare-down: a 287 kg wrestler (1.81 m) crouched, one hand high on his knee and the
## other forearm over the other knee, glaring down at a 127 kg one (1.86 m) arched forward
## with his fists already on the clay. After the famous shikiri photo; just for fun.
##
## Bodies: data/scene_bodies.json (scripts/scene_bodies.py: the new-body switches).
## Poses: poses.gd's "scene_stare_heavy" / "scene_stare_lean", edited in the pose library
## (`res://pose_library.tscn -- --pose=scene_stare_heavy`: picking either shows it on its
## own body; Save writes poses.gd). This scene only places the two on the clay (SPOTS).
##
##   -- [--shot=F:\abs\out.png] [--yaw=DEG --pitch=DEG --dist=M --look=X,Y,Z]
##      [--focal=MM | --fov=DEG] [--side]   (--side: a profile view to check the poses)
## The lens is a full-frame equivalent focal length (24 mm tall frame; the photo's look is a
## long telephoto). Controls: left drag orbits, middle drag moves the anchor (the point the
## camera turns round), wheel dollies in / out, Ctrl+wheel zooms the lens, Shift+wheel zooms
## the lens and dollies to keep the anchor's framing (a dolly zoom: only the perspective
## changes), Home resets the camera, H hides the readout, P prints its flags (and copies them).
## R reloads the poses from poses.gd and the spots from data/pair_pose_edits.json (after edits in the
## library; its Pairs tab, `--mode=pairs --scene=stare_down`, poses the two together).
## L cycles how the two look at each other (`--look-at=eyes|head|none`): eyes only (the
## pupils on the other's head, face.gd look_target), head and eyes (each head also turned
## on its neck toward the other's, posed_wrestler.gd look_toward, over the posed angle;
## the default), neither (the posed head, as the library edits and saves it, eyes ahead).
## The heavy one's right knee and wrist are bandaged (WRAPS, wraps.gd).
## Outlines are ink (ink_view.gd, added by ink_auto.gd as in every scene), --ink=0 plain hulls.

const Style = preload("res://style.gd")
const DohyoScene = preload("res://dohyo.tscn")
const DohyoShape = preload("res://dohyo_shape.gd")
const Posed = preload("res://posed_wrestler.gd")
const Poses = preload("res://poses.gd")
const PairPoses = preload("res://pair_poses.gd")

## body id -> [spot on the clay (x, z), yaw°]; the pose is poses.gd's "scene_<id>". These are the
## defaults: the pose library's Pairs tab (pair_editor.gd) moves the two in data/pair_pose_edits.json
## (pair_poses.gd scene_spot).
## The lean one's fists come down ~35 cm short of centre, a real shikiri spacing.
const SPOTS := {
	"stare_heavy": [Vector2(0.62, 0.0), 180.0],
	"stare_lean": [Vector2(-1.0, 0.0), 0.0],
}
## body id -> its injuries, wrapped (wraps.gd areas): the heavy one's right knee and wrist.
const WRAPS := {
	"stare_heavy": ["knee_r", "wrist_r"],
}

var figures := {}         # body id -> posed_wrestler.gd
var bodies := {}
var cam: Camera3D
var cam_yaw := -89.4
var cam_pitch := 1.0
var cam_dist := 5.19
var cam_focal := 91.0          # mm, full-frame equivalent (vertical fov 15°)
var cam_target := Vector3(0.42, 0.90, -0.04)
var _home := []
var readout: Label
enum Look { EYES, HEAD, NONE }
const LOOK_NAMES := ["eyes", "head", "none"]
var look := Look.HEAD           # how the two look at each other (L cycles)

const FRAME_H := 24.0           # mm, a full-frame sensor's height
const FOCAL_RANGE := Vector2(12.0, 1200.0)
var shot := ""
var _wait := 1.0


func _ready() -> void:
	get_tree().root.theme = Style.theme()
	var side := false
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--shot="):
			shot = arg.substr(7)
		elif arg.begins_with("--yaw="):
			cam_yaw = float(arg.substr(6))
		elif arg.begins_with("--pitch="):
			cam_pitch = float(arg.substr(8))
		elif arg.begins_with("--dist="):
			cam_dist = float(arg.substr(7))
		elif arg.begins_with("--fov="):
			cam_focal = _focal_of(float(arg.substr(6)))
		elif arg.begins_with("--focal="):
			cam_focal = float(arg.substr(8))
		elif arg.begins_with("--look="):
			var v := arg.substr(7).split(",")
			cam_target = Vector3(float(v[0]), float(v[1]), float(v[2]))
		elif arg == "--side":
			side = true

		elif arg.begins_with("--look-at="):
			var v := arg.substr(10)
			look = Look.NONE if v in ["0", "off", "false", "none"] else (Look.EYES if v == "eyes" else Look.HEAD)
		elif arg == "--reload-test":
			_reload()
	if side:
		cam_yaw = 0.0
		cam_pitch = 2.0
		cam_target = Vector3(0.0, 0.7, 0.0)
	_home = [cam_yaw, cam_pitch, cam_dist, cam_focal, cam_target]
	var path := ProjectSettings.globalize_path("res://").path_join("../data/scene_bodies.json").simplify_path()
	bodies = JSON.parse_string(FileAccess.get_file_as_string(path))["wrestlers"]

	var env := WorldEnvironment.new()
	env.environment = Style.environment()
	add_child(env)
	add_child(Style.sun())
	cam = Camera3D.new()
	add_child(cam)
	var ground := DohyoScene.instantiate()
	add_child(ground)
	ground.setup(DohyoShape.value("ring_radius"))

	# both bodies' geoms in one list, so recolor keeps their skins apart
	var geoms: Array = []
	var prefixes := ["a_", "b_"]
	var ids: Array = SPOTS.keys()
	for i in ids.size():
		for g in bodies[ids[i]]["geoms"]:
			var c: Dictionary = g.duplicate(true)
			c["name"] = prefixes[i] + str(g["name"]).trim_prefix("a_")
			geoms.append(c)
	Style.recolor({"geoms": geoms})
	for i in ids.size():
		var w := Posed.new()
		w.wrap_areas = WRAPS.get(ids[i], [])
		w.build(bodies[ids[i]], prefixes[i], geoms)
		add_child(w)
		figures[ids[i]] = w
	_pose_all()
	_build_readout()
	_update_camera()


## Each figure in its poses.gd pose, standing at its spot.
func _pose_all() -> void:
	for id in figures:
		figures[id].place(spec(id, Poses.table().get(Poses.SCENE + id, {}), bodies[id]))
	_look_at_each_other()


## Body `id`'s posed_wrestler.gd spec: its poses.gd pose `pose` (joints, pelvis_shift) at its
## spot (SPOTS, or where the pose library's Pairs tab moved it). The pair editor poses with this too.
static func spec(id: String, pose: Dictionary, body: Dictionary) -> Dictionary:
	var shift: Vector3 = pose.get("pelvis_shift", Vector3.ZERO)
	var j := {}
	for part in pose:
		if part != "pelvis_shift":
			j[part] = pose[part]
	var stand: float = body["p"][0][1]     # the pelvis's standing height (the export's frame)
	var spot: Array = PairPoses.scene_spot("stare_down", id, SPOTS[id])
	return {"at": spot[0], "yaw": spot[1], "y": stand + shift.y, "shift": shift, "j": j}


## Each face's eyes on the other's head (Look.EYES, HEAD), and each head turned toward
## the other's (HEAD); a second round settles the pair (each aim moves the head the other
## aims at).
func _look_at_each_other() -> void:
	var ids: Array = figures.keys()
	for i in ids.size():
		if figures[ids[i]].face:
			figures[ids[i]].face.look_target = null if look == Look.NONE else figures[ids[1 - i]].geoms["head"][0]
	if look != Look.HEAD:
		return
	for round in 2:
		for i in ids.size():
			var other = figures[ids[1 - i]]
			figures[ids[i]].look_toward((other.geoms["head"][0] as Node3D).global_position)


## Read poses.gd again (the pose library saved it) and re-pose.
func _reload() -> void:
	var src := FileAccess.get_file_as_string("res://poses.gd").replace("\r\n", "\n")
	var a := src.find("const POSES := {")
	var b := src.find("\n}\n", a)
	if a < 0 or b < 0:
		return
	var e := Expression.new()
	if e.parse(src.substr(a + 15, b - a - 13)) != OK:
		push_warning("stare_down: couldn't read poses.gd's POSES: " + e.get_error_text())
		return
	var table = e.execute()
	PairPoses.reload()          # where the two stand (the Pairs tab)
	if table is Dictionary:
		Poses.live = table
		print("stare_down: reloaded %d poses" % table.size())
		if not figures.is_empty():
			_pose_all()


## Vertical field of view (degrees) for a focal length, and back.
static func _fov_of(focal: float) -> float:
	return rad_to_deg(2.0 * atan(FRAME_H * 0.5 / focal))


static func _focal_of(fov: float) -> float:
	return FRAME_H * 0.5 / tan(deg_to_rad(fov) * 0.5)


func _update_camera() -> void:
	var y := deg_to_rad(cam_yaw)
	var p := deg_to_rad(cam_pitch)
	cam.fov = _fov_of(cam_focal)
	cam.far = maxf(400.0, cam_dist * 4.0)
	cam.position = cam_target + Vector3(cos(p) * sin(y), sin(p), cos(p) * cos(y)) * cam_dist
	cam.look_at(cam_target, Vector3.UP)
	if readout:
		readout.text = "%d mm  ·  %.1f m  ·  %s\nmiddle drag: anchor   ctrl+wheel: lens   shift+wheel: dolly zoom   P: copy flags   Home: reset   L: look (%s)" \
			% [roundi(cam_focal), cam_dist, _flags(), LOOK_NAMES[look]]


## The command-line flags that put the camera where it is now.
func _flags() -> String:
	return "--yaw=%.1f --pitch=%.1f --dist=%.2f --focal=%d --look=%.2f,%.2f,%.2f" \
		% [cam_yaw, cam_pitch, cam_dist, roundi(cam_focal), cam_target.x, cam_target.y, cam_target.z]


func _build_readout() -> void:
	var layer := CanvasLayer.new()
	add_child(layer)
	readout = Style.label("", 13, Style.INK_SOFT)
	readout.position = Vector2(14, 10)
	readout.visible = shot == ""
	layer.add_child(readout)


## Middle drag: slide the anchor across the view, as fast as the pointer at its depth.
func _pan(rel: Vector2) -> void:
	var h := maxf(get_viewport().get_visible_rect().size.y, 1.0)
	var per_px := 2.0 * cam_dist * tan(deg_to_rad(cam.fov) * 0.5) / h
	var b := cam.global_basis
	cam_target += (-b.x * rel.x + b.y * rel.y) * per_px
	_update_camera()


## Lens zoom by `k`; with `dolly`, the distance follows so the anchor's framing holds.
func _zoom_lens(k: float, dolly: bool) -> void:
	var f := clampf(cam_focal * k, FOCAL_RANGE.x, FOCAL_RANGE.y)
	if dolly:
		cam_dist *= f / cam_focal
	cam_focal = f
	_update_camera()


func _process(delta: float) -> void:
	if shot == "":
		return
	_wait -= delta
	if _wait <= 0.0:
		get_viewport().get_texture().get_image().save_png(shot)
		get_tree().quit()


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseMotion and (event.button_mask & MOUSE_BUTTON_MASK_LEFT):
		cam_yaw -= event.relative.x * 0.3
		cam_pitch = clampf(cam_pitch + event.relative.y * 0.3, -10.0, 80.0)
		_update_camera()
	elif event is InputEventMouseMotion and (event.button_mask & MOUSE_BUTTON_MASK_MIDDLE):
		_pan(event.relative)
	elif event is InputEventMouseButton and event.pressed and \
			event.button_index in [MOUSE_BUTTON_WHEEL_UP, MOUSE_BUTTON_WHEEL_DOWN]:
		var k := 1.1 if event.button_index == MOUSE_BUTTON_WHEEL_UP else 1.0 / 1.1
		if event.ctrl_pressed or event.shift_pressed:
			_zoom_lens(k, event.shift_pressed)      # wheel up: longer lens
		else:
			cam_dist = clampf(cam_dist / k, 0.5, 200.0)
			_update_camera()
	elif event is InputEventKey and event.pressed:
		match event.keycode:
			KEY_R:
				_reload()
			KEY_L:
				look = (look + 1) % Look.size()
				_pose_all()
				_update_camera()      # (the readout)
			KEY_HOME:
				cam_yaw = _home[0]
				cam_pitch = _home[1]
				cam_dist = _home[2]
				cam_focal = _home[3]
				cam_target = _home[4]
				_update_camera()
			KEY_H:
				readout.visible = not readout.visible
			KEY_P:
				print(_flags())
				DisplayServer.clipboard_set(_flags())
