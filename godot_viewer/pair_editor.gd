extends Control
## The pose library's Pairs tab: two-wrestler poses edited together on the dohyo, the
## kimarite museum's finishes (kimarite_poses.gd) and posed scenes' pairs (the stare-down).
##
##   godot --path godot_viewer res://pose_library.tscn -- --mode=pairs [--kimarite=ID | --scene=stare_down]
##       [--pair=WINNER,LOSER] [--refs] [--overlay[=ALPHA]] [--ref=N] [--shot=F:\abs\out.png]
##
## Drag the balls (blue the winner's, lilac the loser's; the scene's first body / second): a hand
## or foot, an elbow or knee, the pelvis. Letting go saves.
##   Kimarite: edits go to data/pair_pose_edits.json, laid over kimarite_poses.gd's pose
##   (pair_poses.gd), so the museum, the deck's card art (`--masks`) and the museum audit follow.
##   A hand or foot let go within SNAP of a body becomes a reach onto that geom (opponent's
##   or own: geom, angle, height, out), so it holds on any pair of bodies; near the clay a spot
##   on it in the wrestler's heading frame; anywhere else the limb goes free and keeps its
##   joint angles (Shift on release, or "Snap" off, always lets go). An elbow / knee on a reaching
##   limb sets where it points ("pole_*"), on a free one bends it with the hand / foot held. The
##   pelvis moves the wrestler over the clay; Shift-drag raises / lowers it ("y" if the pose fixes
##   the height, else "lift").
##   Scenes: where each body stands goes to the same file (stare_down.gd's SPOTS are the
##   defaults); joints, and the pelvis's height, go to the body's poses.gd "scene_<id>" pose
##   (the library's Save), as the single-pose view edits them. Limbs are always free there.
## The right panel edits the selected wrestler (click a ball, or Tab) by numbers, and lists its
## reaches. Revert drops this entry's edits; Copy puts the merged pose on the clipboard (to fold
## it into kimarite_poses.gd by hand).
##
## Reference photos (`--refs`, R): any pictures in references/kimarite/<id>/ or
## references/scenes/<scene>/ (gitignored: never committed, never shipped) show at the top of the
## right panel (the middle is kept for the poses); [ ] steps through them, click the thumbnail to enlarge it. O (`--overlay[=ALPHA]`)
## lays the photo over the view at the slider's opacity, the view cropped to the photo's shape;
## "Save view" keeps the camera (yaw, height, distance, lens) beside the photo
## (<photo>.view.json, gitignored too), and it comes back whenever that photo is overlaid.
##
## Camera: left-drag on empty space or right-drag turns, middle-drag pans, wheel dollies,
## Ctrl+wheel the lens, Home the pose's own view. Keys: ↑ ↓ entry | Tab winner / loser | Q E turn
## the selected one 5° | R refs | O overlay | [ ] photo | Ctrl+Z undo | Esc back to the wrestlers.

signal back

const Style = preload("res://style.gd")
const Posed = preload("res://posed_wrestler.gd")
const KPoses = preload("res://kimarite_poses.gd")
const PairPoses = preload("res://pair_poses.gd")
const Poses = preload("res://poses.gd")
const StareDown = preload("res://stare_down.gd")
const DohyoScene = preload("res://dohyo.tscn")
const DohyoShape = preload("res://dohyo_shape.gd")

const RULINGS := ["hikiwake", "dotai", "hansoku"]     # kimarite_poses.gd's poses with no kimarite.json entry
const DEFAULT_PAIR := ["iron_furnace", "drifting_cloud"]   # the museum's fixed pair (stills, the deck)
const SIDES := ["W", "L"]
const HANDLE_COLOR := {"W": Color(0.55, 0.75, 1.0, 0.55), "L": Color(0.82, 0.66, 1.0, 0.55)}
const HOVER := Color("ffd23f")
const KINDS := ["hand_l", "hand_r", "elbow_l", "elbow_r", "foot_l", "foot_r", "knee_l", "knee_r", "pelvis"]
const J_PARTS := ["pelvis", "abdomen", "chest", "head", "clavicle_l", "clavicle_r", "upper_arm_l", "upper_arm_r",
	"forearm_l", "forearm_r", "thigh_l", "thigh_r", "shin_l", "shin_r", "foot_l", "foot_r"]
const CHAIN := {"hand_l": ["upper_arm_l", "forearm_l"], "hand_r": ["upper_arm_r", "forearm_r"],
	"foot_l": ["thigh_l", "shin_l", "foot_l"], "foot_r": ["thigh_r", "shin_r", "foot_r"]}
const SNAP := 0.10           # m from a body's surface a let-go hand / foot holds on to it
const CLAY_HAND := 0.12      # a hand let go this low (m) is put on the clay
const CLAY_FOOT := 0.14      # ... and a foot (its ankle)
const PICK_PX := 16.0
const REF_W := 340.0          # the reference thumbnail's width: the right panel's
const PHOTO_EXT := ["png", "jpg", "jpeg", "webp"]

## Set by the library: writes Poses.live into poses.gd (scene joints).
var poses_save := Callable()

var catalogue: Array = []     # kimarite.json "kimarite" (+ the rulings)
var entries: Array = []       # {"kind": "kimarite" | "scene", "id", "label"}
var entry := 0
var museum_bodies := {}
var scene_bodies := {}
var pair: Array = DEFAULT_PAIR.duplicate()
var figs := {}                # "W" / "L" -> posed_wrestler.gd
var body_ids := {}            # "W" / "L" -> body id (scenes: the body whose pose it is)
var sel := "W"
var snap_on := true
var shot := ""
var _shot_wait := 2.0

var _temp := {}               # a drag's spec overrides, over the stored pose, until let go
var _drag := {}
var _hover := ""
var _handles := {}            # "W:hand_l" -> [MeshInstance3D, StandardMaterial3D]
var _undo: Array = []
var _save_in := -1.0          # s until a spin box's edit is written (and the pair posed with clear() again)
var _fast := false            # pose without clear() (a drag / spin edit under way): see _repose
var _pending = null           # the latest pointer position of a drag, applied once a frame
var _undo_at := -10.0         # when the last undo step was pushed (spin edits coalesce)
var _clock := 0.0

var _vp: SubViewport
var _vpc: SubViewportContainer
var _aspect: AspectRatioContainer
var _overlay: TextureRect
var _cam: Camera3D
var _world: Node3D
var cam_yaw := 0.0            # radians, 0: from +z (the winner on the left)
var cam_elev := 0.32          # radians above the horizontal
var cam_dist := 5.2
var cam_fov := 45.0
var cam_target := Vector3(0, 0.8, 0)

var _list: ItemList
var _filter: LineEdit
var _shown: Array = []        # entry indices in the list, after the filter
var _pick_w: OptionButton
var _pick_l: OptionButton
var _pair_row: Control
var _title: Label
var _status: Label
var _side_btns := {}
var _spec_spins := {}         # field -> SpinBox
var _pose_spins := {}         # "shift_x", "shift_z", "view" -> SpinBox
var _pose_box: Control
var _fixed_y: CheckBox
var _j_spins := {}            # part -> [SpinBox x3]
var _reach_label: Label
var _loading := false

# reference photos
var refs_on := false
var overlay_on := false
var overlay_alpha := 0.5
var ref_i := 0
var _refs: Array = []         # absolute paths for this entry
var _ref_panel: VBoxContainer     # the reference section, at the top of the right panel
var _ref_thumb: TextureRect
var _ref_name: Label
var _ref_alpha: HSlider
var _ref_overlay_box: CheckBox
var _ref_big := false
var _tex_cache := {}


func _ready() -> void:
	set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	var kim = _read_json("../data/kimarite.json")
	catalogue = kim["kimarite"].duplicate()
	var ids := catalogue.map(func(k): return k["id"])
	for r in RULINGS:
		if not ids.has(r):
			catalogue.append({"id": r, "kanji": "", "english": "(ruling)", "category": "ruling"})
	museum_bodies = _read_json("../data/museum_bodies.json")["wrestlers"]
	var sb = _read_json("../data/scene_bodies.json")
	if sb is Dictionary:
		scene_bodies = sb["wrestlers"]
	for k in catalogue:
		entries.append({"kind": "kimarite", "id": k["id"], "label": str(k["id"]).capitalize()})
	if scene_bodies.has("stare_heavy"):
		entries.append({"kind": "scene", "id": "stare_down", "label": "Scene: stare-down"})
	var start := "yorikiri"
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--kimarite="):
			start = arg.substr(11)
		elif arg.begins_with("--scene="):
			start = "scene:" + arg.substr(8)
		elif arg.begins_with("--pair="):
			pair = Array(arg.substr(7).split(","))
		elif arg == "--refs":
			refs_on = true
		elif arg == "--overlay" or arg.begins_with("--overlay="):
			refs_on = true
			overlay_on = true
			if arg.length() > 10:
				overlay_alpha = clampf(float(arg.substr(10)), 0.0, 1.0)
		elif arg.begins_with("--ref="):
			ref_i = int(arg.substr(6))
	for i in entries.size():
		var e: Dictionary = entries[i]
		if e["id"] == start or ("scene:" + str(e["id"])) == start:
			entry = i
	for i in 2:
		if not museum_bodies.has(pair[i]):
			pair[i] = DEFAULT_PAIR[i]
	_build_ui()


func _read_json(rel: String):
	var path := ProjectSettings.globalize_path("res://").path_join(rel).simplify_path()
	if not FileAccess.file_exists(path):
		return null
	return JSON.parse_string(FileAccess.get_file_as_string(path))


## Show the tab; `still`: save the window there and quit.
func open(still := "") -> void:
	shot = still
	visible = true
	_show(true)
	if OS.get_cmdline_user_args().has("--pair-selftest"):
		_selftest()


## `--pair-selftest` (with `--pair-edits=F:\abs\scratch.json`): drags through the real handlers,
## printing what each stored: a hand nudged along the belt it holds, a hand pulled off into the air,
## the pelvis moved, an elbow swung, then undo. For checking the tab after changes.
func _selftest() -> void:
	shot = ""
	poses_save = Callable()       # a scene's joints stay in memory: poses.gd untouched
	for i in 6:
		await get_tree().process_frame
	for clear in [true, false]:
		_fast = not clear
		var t0 := Time.get_ticks_usec()
		for i in 10:
			_repose()
		print("selftest repose %s clear: %.1f ms" % ["with" if clear else "without", (Time.get_ticks_usec() - t0) / 10000.0])
	_fast = false
	var steps := [["W", "hand_l", Vector3(0, 0.03, 0.02), false], ["L", "hand_r", Vector3(-0.1, 0.45, 0.3), false],
		["W", "pelvis", Vector3(0.1, 0, 0), false], ["W", "elbow_r", Vector3(0, 0.3, 0), false], ["L", "elbow_l", Vector3(0, 0.3, 0), false],
		["W", "foot_r", Vector3(-0.1, 0.0, 0.05), false]]
	for st in steps:
		var key: String = st[0] + ":" + st[1]
		var from: Vector3 = (_handles[key][0] as Node3D).global_position
		var a := _cam.unproject_position(from)
		var b := _cam.unproject_position(from + st[2])
		_drag_start(key, a, st[3])
		var tm := Time.get_ticks_usec()
		_drag_to(a.lerp(b, 0.5))
		var move_ms := (Time.get_ticks_usec() - tm) / 1000.0
		await get_tree().process_frame
		_drag_to(b)
		await get_tree().process_frame
		var mid_at: Vector3 = (_handles[key][0] as Node3D).global_position
		tm = Time.get_ticks_usec()
		_drag_end(false)
		var end_ms := (Time.get_ticks_usec() - tm) / 1000.0
		print("selftest %s: a move %.1f ms, letting go %.1f ms" % [key, move_ms, end_ms])
		await get_tree().process_frame
		var at: Vector3 = (_handles[key][0] as Node3D).global_position
		if str(st[1]).begins_with("elbow"):
			var fa: Node3D = figs[st[0]].parts["forearm" + str(st[1]).right(2)]
			print("selftest elbow bend %.0f deg" % rad_to_deg(fa.basis.get_rotation_quaternion().get_angle()))
		print("selftest %s: moved %.3f m (asked %.3f, %.3f while held) | %s" % [key, at.distance_to(from),
			(st[2] as Vector3).length(), mid_at.distance_to(from), _status.text])
	print("selftest edits: ", JSON.stringify(PairPoses._encode(PairPoses.all()["kimarite"].get(_e()["id"], {}))))
	var before := JSON.stringify(PairPoses._encode(PairPoses.all()))
	_undo_last()
	print("selftest undo changed the edits: ", before != JSON.stringify(PairPoses._encode(PairPoses.all())))
	await get_tree().process_frame
	await get_tree().process_frame
	var out := ""
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--selftest-shot="):
			out = arg.substr(16)
	if out != "":
		get_viewport().get_texture().get_image().save_png(out)
	get_tree().quit()


# ---------------------------------------------------------------------- the pair

func _e() -> Dictionary:
	return entries[entry]


func _is_scene() -> bool:
	return _e()["kind"] == "scene"


## Build the world and both figures for the current entry, then pose them.
func _show(home := false) -> void:
	if _world:
		_world.queue_free()
	figs = {}
	_handles = {}
	_hover = ""
	_drag = {}
	_temp = {}
	_world = Node3D.new()
	_vp.add_child(_world)
	var env := WorldEnvironment.new()
	env.environment = Style.environment()
	_world.add_child(env)
	_world.add_child(Style.sun())
	var ground := DohyoScene.instantiate()
	_world.add_child(ground)
	ground.setup(DohyoShape.value("ring_radius"))
	_cam = Camera3D.new()
	_world.add_child(_cam)
	_cam.current = true

	var src: Dictionary
	if _is_scene():
		src = scene_bodies
		var ids: Array = StareDown.SPOTS.keys()
		body_ids = {"W": ids[0], "L": ids[1]}
	else:
		src = museum_bodies
		body_ids = {"W": pair[0], "L": pair[1]}
	var geoms: Array = []
	var prefixes := {"W": "a_", "L": "b_"}
	for s in SIDES:
		for g in src[body_ids[s]]["geoms"]:
			var c: Dictionary = g.duplicate(true)
			c["name"] = prefixes[s] + str(g["name"]).trim_prefix("a_")
			geoms.append(c)
	Style.recolor({"geoms": geoms})
	for s in SIDES:
		var w := Posed.new()
		if _is_scene():
			w.wrap_areas = StareDown.WRAPS.get(body_ids[s], [])
		else:
			w.set("clear_arms", true)       # as the museum poses them
		w.build(src[body_ids[s]], prefixes[s], geoms)
		_world.add_child(w)
		figs[s] = w
	for s in SIDES:
		var f = figs[s].face
		if f:
			f.look_target = figs["L" if s == "W" else "W"].geoms["head"][0]
	for s in SIDES:
		for kind in KINDS:
			var r := 0.075 if kind == "pelvis" else 0.045
			var mat := StandardMaterial3D.new()
			mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
			mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
			mat.no_depth_test = true
			mat.render_priority = 10
			mat.albedo_color = HANDLE_COLOR[s]
			var mi := MeshInstance3D.new()
			var ball := SphereMesh.new()
			ball.radius = r
			ball.height = 2.0 * r
			mi.mesh = ball
			mi.material_override = mat
			mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			mi.visible = not OS.get_cmdline_user_args().has("--no-hints")
			_world.add_child(mi)
			_handles[s + ":" + kind] = [mi, mat]
	_pair_row.visible = not _is_scene()
	_repose()
	if home:
		_home_view()
	_load_refs()
	_load_panel()
	_titles()
	_sync_list()


## The pose as stored now (kimarite: code + edits), with a drag's overrides on top.
func _pose() -> Dictionary:
	var p: Dictionary
	if _is_scene():
		p = {}
		for s in SIDES:
			var id: String = body_ids[s]
			p[s] = StareDown.spec(id, Poses.table().get(Poses.SCENE + id, {}), scene_bodies[id])
	else:
		p = KPoses.pose(_e()["id"])
	return PairPoses.overlay(p, _temp) if not _temp.is_empty() else p


## The side's spec as placed (the pose's shift added to "at").
func _spec(p: Dictionary, s: String) -> Dictionary:
	var sp: Dictionary = p[s].duplicate()
	sp["at"] = sp.get("at", Vector2.ZERO) + p.get("shift", Vector2.ZERO)
	return sp


## Place both and reach, as kimarite_museum.gd's _place_pose does.
## posed_wrestler.gd clear() (arms swung out of the bodies they cut into) costs 0.2-1 s a pose
## (a free arm searches a 21 x 21 grid of turns), against well under 1 ms for the rest: so while a
## drag or a spin box edit is under way the pair is posed without it (`_fast`), and once more with
## it on letting go / 0.4 s after the last edit. The museum always poses with it.
func _repose() -> void:
	if figs.is_empty():
		return
	for s in SIDES:
		figs[s].set("clear_arms", not _fast and not _is_scene())
	var p := _pose()
	figs["W"].place(_spec(p, "W"))
	figs["L"].place(_spec(p, "L"))
	var order: Array = ["L", "W"] if p.get("first", "L") == "L" else ["W", "L"]
	figs[order[0]].reach(figs[order[1]])
	figs[order[1]].reach(figs[order[0]])
	_place_handles()


func _place_handles() -> void:
	for key in _handles:
		var s: String = key.get_slice(":", 0)
		var kind: String = key.get_slice(":", 1)
		(_handles[key][0] as Node3D).global_position = _handle_at(figs[s], kind)


func _handle_at(f, kind: String) -> Vector3:
	var side := kind.right(2)
	if kind.begins_with("hand"):
		return (f.geoms["hand" + side][0] as Node3D).global_position
	if kind.begins_with("elbow"):
		return (f.parts["forearm" + side] as Node3D).global_position
	if kind.begins_with("foot"):
		return (f.parts["foot" + side] as Node3D).global_position
	if kind.begins_with("knee"):
		return (f.parts["shin" + side] as Node3D).global_position
	return (f.pelvis as Node3D).global_position


# ---------------------------------------------------------------------- camera

func _home_view() -> void:
	if _is_scene():
		# stare_down.gd's own camera
		cam_yaw = deg_to_rad(-89.4)
		cam_elev = deg_to_rad(1.0)
		cam_fov = 15.0
		var aspect := float(_vp.size.x) / maxf(1.0, float(_vp.size.y))
		cam_dist = 5.19 * maxf(1.0, (16.0 / 9.0) / maxf(aspect, 0.1))   # its framing at 16:9, kept in a narrower view
		cam_target = Vector3(0.42, 0.90, -0.04)
	else:
		var a: Vector3 = figs["W"].pelvis.global_position
		var b: Vector3 = figs["L"].pelvis.global_position
		cam_target = (a + b) * 0.5
		cam_target.y = clampf(cam_target.y, 0.45, 1.0)
		cam_yaw = deg_to_rad(_pose().get("view", 0.0))
		cam_elev = 0.32
		cam_dist = 5.2
		cam_fov = 45.0
	_apply_cam()


func _apply_cam() -> void:
	if _cam == null:
		return
	_cam.fov = cam_fov
	_cam.position = cam_target + Vector3(cos(cam_elev) * sin(cam_yaw), sin(cam_elev), cos(cam_elev) * cos(cam_yaw)) * cam_dist
	_cam.look_at(cam_target, Vector3.UP)


func _cam_state() -> Dictionary:
	return {"yaw": snappedf(rad_to_deg(cam_yaw), 0.1), "elev": snappedf(rad_to_deg(cam_elev), 0.1),
		"dist": snappedf(cam_dist, 0.001), "fov": snappedf(cam_fov, 0.01),
		"target": [snappedf(cam_target.x, 0.001), snappedf(cam_target.y, 0.001), snappedf(cam_target.z, 0.001)]}


func _set_cam_state(c: Dictionary) -> void:
	cam_yaw = deg_to_rad(float(c.get("yaw", 0.0)))
	cam_elev = deg_to_rad(float(c.get("elev", 18.0)))
	cam_dist = float(c.get("dist", 5.2))
	cam_fov = float(c.get("fov", 45.0))
	var t: Array = c.get("target", [0, 0.8, 0])
	cam_target = Vector3(t[0], t[1], t[2])
	_apply_cam()


# ---------------------------------------------------------------------- input

func _on_input(ev: InputEvent) -> void:
	if _cam == null or not ev is InputEventMouse:
		return
	var px: Vector2 = ev.position * Vector2(_vp.size) / _vpc.size
	if ev is InputEventMouseButton and ev.pressed and ev.button_index in [MOUSE_BUTTON_WHEEL_UP, MOUSE_BUTTON_WHEEL_DOWN]:
		var k := 0.9 if ev.button_index == MOUSE_BUTTON_WHEEL_UP else 1.0 / 0.9
		if ev.ctrl_pressed:
			cam_fov = clampf(cam_fov * k, 4.0, 90.0)
		else:
			cam_dist = clampf(cam_dist * k, 0.8, 30.0)
		_apply_cam()
		_titles()
		return
	if ev is InputEventMouseMotion and _drag.is_empty():
		if ev.button_mask & MOUSE_BUTTON_MASK_MIDDLE:
			var m_per_px := 2.0 * cam_dist * tan(deg_to_rad(cam_fov) * 0.5) / float(_vp.size.y)
			cam_target += (-_cam.global_basis.x * ev.relative.x + _cam.global_basis.y * ev.relative.y) * m_per_px
			_apply_cam()
			return
		if ev.button_mask & (MOUSE_BUTTON_MASK_RIGHT | MOUSE_BUTTON_MASK_LEFT):
			cam_yaw -= ev.relative.x * 0.01
			cam_elev = clampf(cam_elev + ev.relative.y * 0.01, -0.3, 1.45)
			_apply_cam()
			return
	if ev is InputEventMouseButton and ev.button_index == MOUSE_BUTTON_LEFT:
		if ev.pressed and _hover != "":
			_drag_start(_hover, px, ev.shift_pressed)
		elif not ev.pressed and not _drag.is_empty():
			_drag_end(ev.shift_pressed)
			_set_hover(_pick(px))
	elif ev is InputEventMouseMotion:
		if not _drag.is_empty():
			_pending = px             # many motion events a frame: pose once, in _process
		else:
			_set_hover(_pick(px))


func _pick(px: Vector2) -> String:
	var best := ""
	var best_d := PICK_PX * float(_vp.size.y) / maxf(_vpc.size.y, 1.0)
	for key in _handles:
		var mi: MeshInstance3D = _handles[key][0]
		if not mi.visible or _cam.is_position_behind(mi.global_position):
			continue
		var d := _cam.unproject_position(mi.global_position).distance_to(px)
		if str(key).ends_with("pelvis"):
			d += 4.0             # hands and feet over a belly win
		if d < best_d:
			best = key
			best_d = d
	return best


func _set_hover(key: String) -> void:
	if key == _hover:
		return
	if _handles.has(_hover):
		(_handles[_hover][1] as StandardMaterial3D).albedo_color = HANDLE_COLOR[_hover.get_slice(":", 0)]
	_hover = key
	if _handles.has(key):
		(_handles[key][1] as StandardMaterial3D).albedo_color = Color(HOVER, 0.9)
	_vpc.mouse_default_cursor_shape = Control.CURSOR_POINTING_HAND if key != "" else Control.CURSOR_ARROW


func _on_plane(px: Vector2) -> Vector3:
	var hit = Plane(_drag["normal"], _drag["point"]).intersects_ray(_cam.project_ray_origin(px), _cam.project_ray_normal(px))
	return hit if hit != null else _drag["point"]


func _drag_start(key: String, px: Vector2, shift: bool) -> void:
	var s := key.get_slice(":", 0)
	var kind := key.get_slice(":", 1)
	_select(s)
	_fast = true
	var at: Vector3 = (_handles[key][0] as Node3D).global_position
	var normal: Vector3 = _cam.global_basis.z
	var vertical := false
	if kind == "pelvis":
		vertical = shift
		if vertical:
			normal = Vector3(normal.x, 0, normal.z).normalized()
		else:
			normal = Vector3.UP
	var p := _pose()
	_drag = {"side": s, "kind": kind, "normal": normal, "point": at, "vertical": vertical,
		"spec": (p[s] as Dictionary).duplicate(true)}
	_drag["grab"] = _on_plane(px)
	if kind.begins_with("elbow") or kind.begins_with("knee"):
		var eff := ("hand" if kind.begins_with("elbow") else "foot") + kind.right(2)
		_drag["eff"] = eff
		_drag["end"] = _handle_at(figs[s], eff)
		_drag["reaching"] = not _is_scene() and (p[s].get("reach", {}) as Dictionary).has(eff)


func _drag_to(px: Vector2) -> void:
	var s: String = _drag["side"]
	var kind: String = _drag["kind"]
	var pt: Vector3 = (_drag["point"] as Vector3) + _on_plane(px) - (_drag["grab"] as Vector3)
	var sp: Dictionary = _drag["spec"]
	var f = figs[s]
	var t := {}
	if kind.begins_with("hand") or kind.begins_with("foot"):
		t = {"reach": {kind: ["at", pt]}}
	elif kind.begins_with("elbow") or kind.begins_with("knee"):
		var eff: String = _drag["eff"]
		var root: Vector3 = (f.parts[CHAIN[eff][0]] as Node3D).global_position
		var loc: Vector3 = f.global_basis.inverse() * (pt - root)
		t = {"pole_" + eff: Vector3(loc.x, loc.y, -loc.z).normalized()}
		if not _drag["reaching"]:
			t["reach"] = {eff: ["at", _drag["end"]]}
	elif kind == "pelvis":
		var d: Vector3 = pt - (_drag["point"] as Vector3)
		if _drag["vertical"]:
			if sp.has("y"):
				t = {"y": float(sp["y"]) + d.y}
			else:
				t = {"lift": float(sp.get("lift", 0.0)) + d.y}
		else:
			t = {"at": (sp.get("at", Vector2.ZERO) as Vector2) + Vector2(d.x, d.z)}
	_temp = {s: t}
	_repose()
	_drag["last"] = pt


func _drag_end(shift: bool) -> void:
	if _pending != null:
		_drag_to(_pending)
		_pending = null
	_fast = false
	var s: String = _drag["side"]
	var kind: String = _drag["kind"]
	if not _drag.has("last"):           # a click without a move: just select
		_drag = {}
		_load_panel()
		return
	_push_undo()
	var pt: Vector3 = _drag["last"]
	var f = figs[s]
	if _is_scene():
		_scene_drag_end(s, kind, f)
	else:
		_kimarite_drag_end(s, kind, f, pt, shift)
	_temp = {}
	_drag = {}
	_repose()
	_load_panel()
	_titles()


func _kimarite_drag_end(s: String, kind: String, f, pt: Vector3, shift: bool) -> void:
	var id: String = _e()["id"]
	var se := _side_edit(s)
	var code: Dictionary = KPoses.code_pose(id)[s]
	if kind.begins_with("hand") or kind.begins_with("foot"):
		var t = null if (shift or not snap_on) else _classify(s, kind, pt)
		if t != null:
			_edit_reach(se, code, kind, t)
			_say("%s %s → %s" % [s, kind, _target_text(t)])
		else:
			_free_limb(se, code, kind, f)
			_say("%s %s let go: free, its joint angles kept" % [s, kind])
	elif kind.begins_with("elbow") or kind.begins_with("knee"):
		var eff: String = _drag["eff"]
		if _drag["reaching"]:
			var pole: Vector3 = _temp[s]["pole_" + eff]
			se["pole_" + eff] = (pole * 100.0).round() / 100.0
			_mark_posed(se, eff)
			_say("%s %s points (forward, up, left) %s" % [s, kind, se["pole_" + eff]])
		else:
			_free_limb(se, code, eff, f)
			_say("%s %s bent" % [s, kind])
	elif kind == "pelvis":
		for k in _temp[s]:
			var v = _temp[s][k]
			se[k] = (v * 1000.0).round() / 1000.0 if v is Vector2 else snappedf(v, 0.001)
		_say("%s moved: %s" % [s, ", ".join(_temp[s].keys())])
	PairPoses.save()


func _scene_drag_end(s: String, kind: String, f) -> void:
	var id: String = body_ids[s]
	var pname: String = Poses.SCENE + id
	if not Poses.live.has(pname):
		Poses.live[pname] = {}
	var p: Dictionary = Poses.live[pname]
	if kind == "pelvis":
		if _drag["vertical"]:
			var stand: float = scene_bodies[id]["p"][0][1]
			var ps: Vector3 = p.get("pelvis_shift", Vector3.ZERO)
			ps.y = snappedf(float(_temp[s]["y"]) - stand, 0.001)
			p["pelvis_shift"] = ps
			_save_poses()
			_say("%s's pelvis height → poses.gd %s pelvis_shift" % [id, pname])
		else:
			var spot: Array = PairPoses.scene_spot(_e()["id"], id, StareDown.SPOTS[id])
			PairPoses.set_scene_spot(_e()["id"], id, _temp[s]["at"], spot[1])
			PairPoses.save()
			_say("%s moved to %s" % [id, _temp[s]["at"]])
	else:
		var eff: String = kind
		if kind.begins_with("elbow") or kind.begins_with("knee"):
			eff = _drag["eff"]
		for part in CHAIN[eff]:
			_set_part(p, part, _angles_of(f.parts[part], part))
		_save_poses()
		_say("%s %s → poses.gd %s" % [id, kind, pname])


## The live edit dictionary of side `s` (kimarite).
func _side_edit(s: String) -> Dictionary:
	var e := PairPoses.kimarite_edit(_e()["id"])
	if not e.has(s):
		e[s] = {}
	return e[s]


func _edit_reach(se: Dictionary, code: Dictionary, eff: String, t) -> void:
	if not se.has("reach"):
		se["reach"] = {}
	if t == null and not (code.get("reach", {}) as Dictionary).has(eff):
		(se["reach"] as Dictionary).erase(eff)      # the code never reached with it: nothing to delete
	else:
		se["reach"][eff] = t
	if (se["reach"] as Dictionary).is_empty():
		se.erase("reach")


## Let limb `eff` go free with the angles it has now (read off the posed nodes).
func _free_limb(se: Dictionary, code: Dictionary, eff: String, f) -> void:
	_edit_reach(se, code, eff, null)
	if not se.has("j"):
		se["j"] = {}
	for part in CHAIN[eff]:
		se["j"][part] = _angles_of(f.parts[part], part).round()
	_mark_posed(se, eff)


## An arm posed by hand (its elbow dragged, let go free, its angles typed) is left as posed by the
## figure's arm clearance (posed_wrestler.gd clear(), spec "posed_arms"), which would swing it back.
func _mark_posed(se: Dictionary, eff_or_part: String) -> void:
	if not (eff_or_part.begins_with("hand") or eff_or_part.contains("arm")):
		return
	var arm := eff_or_part.right(1)
	var posed: Array = se.get("posed_arms", [])
	if not arm in posed:
		posed.append(arm)
		posed.sort()
	se["posed_arms"] = posed


## Where a hand / foot let go at `pt` holds: a reach target, or null (free).
func _classify(s: String, eff: String, pt: Vector3):
	var f = figs[s]
	var other = figs["L" if s == "W" else "W"]
	var low := CLAY_HAND if eff.begins_with("hand") else CLAY_FOOT
	if pt.y < low:
		var loc: Vector3 = f.global_transform.affine_inverse() * pt
		return ["clay", snappedf(loc.x, 0.01), snappedf(-loc.z, 0.01)]
	var best = null
	var best_score := SNAP
	var mine: Array = CHAIN[eff].slice(0, 2)
	for who in [["opp", other], ["self", f]]:
		for kind in who[1].geoms:
			if str(kind).begins_with("hand_") or str(kind).begins_with("foot_"):
				continue
			if who[0] == "self" and (mine.has(kind) or kind == "mawashi" and eff.begins_with("foot")):
				continue
			var c := _surface_coords(who[1], kind, pt)
			if absf(c.y) > 1.0:
				continue
			var score := absf(c.z) + (0.02 if who[0] == "self" else 0.0)
			if score < best_score:
				best_score = score
				best = [who[0], kind, roundf(c.x), snappedf(c.y, 0.01), snappedf(clampf(c.z, -0.02, SNAP), 0.005)]
	return best


## posed_wrestler.gd surface()'s inverse: world point `pt` as (angle°, height, out) on geom `kind`.
func _surface_coords(w, kind: String, pt: Vector3) -> Vector3:
	var g: Dictionary = w.geoms[kind][1]
	var mi: MeshInstance3D = w.geoms[kind][0]
	var node: Node3D = mi.get_parent()
	var size: Array = g["size"]
	var e := Vector3.ZERO
	match g["type"]:
		"sphere":
			e = Vector3.ONE * float(size[0])
		"capsule":
			var r := float(size[0])
			var long := float(size[1]) / 2.0
			e = Vector3(r, long, r)
			if absf(mi.basis.y.z) > 0.7:
				e = Vector3(r, r, long)
		_:
			e = Vector3(size[0], size[1], size[2]) / 2.0
	var q: Vector3 = node.global_transform.affine_inverse() * pt - mi.position
	var h := q.y / maxf(e.y, 1e-3)
	var a := atan2(-q.z / maxf(e.z, 1e-3), q.x / maxf(e.x, 1e-3))
	var p0: Vector3 = node.global_transform.affine_inverse() * w.surface(kind, rad_to_deg(a), clampf(h, -1.0, 1.0), 0.0) - mi.position
	var n := Vector3(cos(a) / maxf(e.x, 1e-3), 0, -sin(a) / maxf(e.z, 1e-3)).normalized()
	return Vector3(rad_to_deg(a), h, (q - p0).dot(n))


## poses.gd's (flex, abduct, twist) of a part's local rotation (pose_library.gd _angles_of).
static func _angles_of(node: Node3D, part: String) -> Vector3:
	var m := node.basis.orthonormalized()
	var side := -1.0 if part.ends_with("_r") else 1.0
	return Vector3(rad_to_deg(atan2(-m.y.x, m.y.y)), rad_to_deg(asin(clampf(m.y.z, -1.0, 1.0))) * side,
		rad_to_deg(atan2(-m.x.z, m.z.z)) * side).round()


## Store one side of a poses.gd pose, splitting a shared base key (pose_library.gd _set_part).
static func _set_part(p: Dictionary, part: String, v: Vector3) -> void:
	var base := part.trim_suffix("_l").trim_suffix("_r")
	if base != part and p.has(base):
		var shared: Vector3 = p[base]
		p.erase(base)
		for sfx in ["_l", "_r"]:
			if not p.has(base + sfx):
				p[base + sfx] = shared
	p[part] = v


func _save_poses() -> void:
	if poses_save.is_valid():
		poses_save.call()


# ---------------------------------------------------------------------- undo

func _push_undo() -> void:
	_undo.append({"pair": PairPoses.all().duplicate(true), "poses": Poses.live.duplicate(true)})
	if _undo.size() > 60:
		_undo.pop_front()
	_undo_at = _clock


func _undo_last() -> void:
	if _undo.is_empty():
		_say("nothing to undo")
		return
	var u: Dictionary = _undo.pop_back()
	PairPoses.data = u["pair"]
	PairPoses.save()
	if _is_scene() or u["poses"] != Poses.live:
		Poses.live = u["poses"]
		_save_poses()
	_repose()
	_load_panel()
	_titles()
	_say("undone")


func _revert() -> void:
	_push_undo()
	if _is_scene():
		(PairPoses.all()["scenes"] as Dictionary).erase(_e()["id"])
		_say("the two back at stare_down.gd's SPOTS (their joints are poses.gd's: revert them in the pose view)")
	else:
		(PairPoses.all()["kimarite"] as Dictionary).erase(_e()["id"])
		_say("%s back to kimarite_poses.gd's pose" % _e()["id"])
	PairPoses.save()
	_repose()
	_load_panel()
	_titles()


func _copy() -> void:
	var p := _pose()
	DisplayServer.clipboard_set(var_to_str(p))
	_say("copied the merged pose (W, L, shift, ...) to the clipboard")


# ---------------------------------------------------------------------- the panel

func _select(s: String) -> void:
	sel = s
	for k in _side_btns:
		(_side_btns[k] as Button).button_pressed = k == s
	_load_panel()


## Fill the right panel from the selected side's spec as it stands.
func _load_panel() -> void:
	if figs.is_empty():
		return
	_loading = true
	var p := _pose()
	var sp: Dictionary = p[sel]
	var at: Vector2 = sp.get("at", Vector2.ZERO)
	_spec_spins["at_x"].value = at.x
	_spec_spins["at_z"].value = at.y
	for k in ["yaw", "lean", "roll", "turn", "lift"]:
		_spec_spins[k].value = float(sp.get(k, 0.0))
	_fixed_y.button_pressed = sp.has("y")
	_spec_spins["y"].value = float(sp.get("y", (figs[sel].pelvis as Node3D).position.y))
	_spec_spins["y"].editable = sp.has("y")
	var scene := _is_scene()
	for k in ["lean", "roll", "turn", "lift"]:
		_spec_spins[k].editable = not scene
	_fixed_y.disabled = scene
	_pose_box.visible = not scene
	if not scene:
		var sh: Vector2 = p.get("shift", Vector2.ZERO)
		_pose_spins["shift_x"].value = sh.x
		_pose_spins["shift_z"].value = sh.y
		_pose_spins["view"].value = float(p.get("view", 0.0))
	var reach: Dictionary = sp.get("reach", {}) if not scene else {}
	var j: Dictionary = sp.get("j", {})
	for part in J_PARTS:
		var base: String = part.trim_suffix("_l").trim_suffix("_r")
		var v: Vector3 = j.get(part, j.get(base, Vector3.ZERO))
		var ik := false
		for eff in reach:
			if CHAIN[eff].has(part):
				ik = true
		for i in 3:
			var sb: SpinBox = _j_spins[part][i]
			sb.value = v[i]
			sb.editable = not ik and not (part.begins_with("clavicle") and i == 2)
			sb.tooltip_text = "set by the reach (IK): drag the hand / foot off the body to free it" if ik else ""
	var lines: Array = []
	for eff in ["hand_l", "hand_r", "foot_l", "foot_r"]:
		lines.append("%s  %s" % [eff, _target_text(reach[eff]) if reach.has(eff) else "free"])
		if sp.has("pole_" + eff):
			lines[-1] += "   pole %s" % [sp["pole_" + eff]]
	_reach_label.text = "\n".join(lines)
	_loading = false


func _target_text(t) -> String:
	if not t is Array or t.is_empty():
		return str(t)
	match t[0]:
		"clay":
			return "clay  %.2f fwd, %.2f left" % [t[1], t[2]]
		"at":
			return "point %s" % [t[1]]
		_:
			return "%s %s  %s°, h %s, out %s" % [t[0], t[1], t[2] if t.size() > 2 else 0,
				t[3] if t.size() > 3 else 0, t[4] if t.size() > 4 else 0.05]


func _on_spec_spin(field: String) -> void:
	if _loading or figs.is_empty():
		return
	_coalesce_undo()
	var v: float = _spec_spins[field].value
	if _is_scene():
		var id: String = body_ids[sel]
		var spot: Array = PairPoses.scene_spot(_e()["id"], id, StareDown.SPOTS[id])
		var at: Vector2 = spot[0]
		var yaw: float = spot[1]
		match field:
			"at_x": at.x = v
			"at_z": at.y = v
			"yaw": yaw = v
			"y":
				return
		PairPoses.set_scene_spot(_e()["id"], id, at, yaw)
	else:
		var se := _side_edit(sel)
		match field:
			"at_x", "at_z":
				se["at"] = Vector2(_spec_spins["at_x"].value, _spec_spins["at_z"].value)
			_:
				se[field] = v
	_save_in = 0.4
	_fast = true
	_repose()


func _on_fixed_y(on: bool) -> void:
	if _loading or _is_scene():
		return
	_push_undo()
	var se := _side_edit(sel)
	var code: Dictionary = KPoses.code_pose(_e()["id"])[sel]
	if on:
		se["y"] = snappedf((figs[sel].pelvis as Node3D).position.y, 0.001)
	elif code.has("y"):
		se["y"] = null
	else:
		se.erase("y")
	PairPoses.save()
	_repose()
	_load_panel()


func _on_pose_spin(field: String) -> void:
	if _loading or _is_scene():
		return
	_coalesce_undo()
	var e := PairPoses.kimarite_edit(_e()["id"])
	if field == "view":
		e["view"] = _pose_spins["view"].value
	else:
		e["shift"] = Vector2(_pose_spins["shift_x"].value, _pose_spins["shift_z"].value)
	_save_in = 0.4
	_fast = true
	_repose()


func _on_j_spin(part: String) -> void:
	if _loading or figs.is_empty():
		return
	_coalesce_undo()
	var s: Array = _j_spins[part]
	var v := Vector3(s[0].value, s[1].value, s[2].value)
	if _is_scene():
		var pname: String = Poses.SCENE + body_ids[sel]
		var p: Dictionary = Poses.live.get(pname, {})
		_set_part(p, part, v)
		Poses.live[pname] = p
	else:
		var se := _side_edit(sel)
		if not se.has("j"):
			se["j"] = {}
		se["j"][part] = v
		_mark_posed(se, part)
	_save_in = 0.4
	_fast = true
	_repose()


func _coalesce_undo() -> void:
	if _clock - _undo_at > 1.0:
		_push_undo()
	_undo_at = _clock


func _say(s: String) -> void:
	if _status:
		_status.text = s


func _titles() -> void:
	if _title == null:
		return
	var e := _e()
	var t: String = e["label"]
	if not _is_scene():
		for k in catalogue:
			if k["id"] == e["id"]:
				t = "%s  %s  ·  %s" % [str(k["id"]).capitalize(), k.get("kanji", ""), k.get("english", "")]
		var edited := not (PairPoses.all()["kimarite"].get(e["id"], {}) as Dictionary).is_empty()
		t += "   •  edited" if edited else ""
	elif PairPoses.all()["scenes"].has(e["id"]):
		t += "   •  moved"
	_title.text = t + "      %.0f° fov" % cam_fov


# ---------------------------------------------------------------------- the list

func _fill_list() -> void:
	_list.clear()
	_shown = []
	var f := _filter.text.strip_edges().to_lower() if _filter else ""
	var edits: Dictionary = PairPoses.all()["kimarite"]
	for i in entries.size():
		var e: Dictionary = entries[i]
		if f != "" and not str(e["label"]).to_lower().contains(f):
			continue
		var mark := ""
		if e["kind"] == "kimarite" and not (edits.get(e["id"], {}) as Dictionary).is_empty():
			mark = "  •"
		if _ref_files(e).size() > 0:
			mark += "  ▣"
		_list.add_item(str(e["label"]) + mark)
		_shown.append(i)
	_sync_list()


func _sync_list() -> void:
	if _list == null:
		return
	var i := _shown.find(entry)
	if i >= 0:
		_list.select(i)
		_list.ensure_current_is_visible()


func _step(d: int) -> void:
	if _shown.is_empty():
		return
	var i := _shown.find(entry)
	entry = _shown[(i + d + _shown.size()) % _shown.size()]
	ref_i = 0
	_show(true)


# ---------------------------------------------------------------------- reference photos

func _refs_dir(e: Dictionary) -> String:
	var root := ProjectSettings.globalize_path("res://").path_join("../references").simplify_path()
	return root.path_join("kimarite" if e["kind"] == "kimarite" else "scenes").path_join(e["id"])


func _ref_files(e: Dictionary) -> Array:
	var out: Array = []
	var d := DirAccess.open(_refs_dir(e))
	if d == null:
		return out
	for f in d.get_files():
		if PHOTO_EXT.has(f.get_extension().to_lower()):
			out.append(_refs_dir(e).path_join(f))
	out.sort()
	return out


func _load_refs() -> void:
	_refs = _ref_files(_e())
	ref_i = clampi(ref_i, 0, maxi(0, _refs.size() - 1))
	_show_ref()


func _tex(path: String) -> Texture2D:
	if not _tex_cache.has(path):
		var img := Image.load_from_file(path)
		_tex_cache[path] = ImageTexture.create_from_image(img) if img != null and not img.is_empty() else null
	return _tex_cache[path]


func _show_ref() -> void:
	_ref_panel.visible = refs_on
	var tex: Texture2D = _tex(_refs[ref_i]) if not _refs.is_empty() else null
	_ref_thumb.texture = tex
	_ref_thumb.visible = tex != null
	var sz := Vector2(REF_W, 440) if _ref_big else Vector2(REF_W, 230)
	_ref_thumb.custom_minimum_size = sz
	if _refs.is_empty():
		_ref_name.text = "No photos yet: put some in\nreferences/%s/%s/" % ["kimarite" if not _is_scene() else "scenes", _e()["id"]]
	else:
		var has_view := FileAccess.file_exists(_refs[ref_i] + ".view.json")
		_ref_name.text = "%d / %d  %s%s" % [ref_i + 1, _refs.size(), _refs[ref_i].get_file(), "  (view saved)" if has_view else ""]
	var on := refs_on and overlay_on and tex != null
	_overlay.visible = on
	_overlay.texture = tex if on else null
	_overlay.modulate = Color(1, 1, 1, overlay_alpha)
	_ref_overlay_box.set_pressed_no_signal(overlay_on)
	_ref_alpha.set_value_no_signal(overlay_alpha)
	if on:
		_aspect.ratio = float(tex.get_width()) / float(tex.get_height())
		var v: String = _refs[ref_i] + ".view.json"
		if FileAccess.file_exists(v):
			var c = JSON.parse_string(FileAccess.get_file_as_string(v))
			if c is Dictionary:
				_set_cam_state(c)
	else:
		_fit_aspect()
	_titles()


func _fit_aspect() -> void:
	if _aspect and not _overlay.visible and _aspect.get_parent() is Control:
		var s: Vector2 = (_aspect.get_parent() as Control).size
		if s.y > 1.0:
			_aspect.ratio = s.x / s.y


func _save_view() -> void:
	if _refs.is_empty():
		_say("no photo to save the view beside")
		return
	var f := FileAccess.open(_refs[ref_i] + ".view.json", FileAccess.WRITE)
	f.store_string(JSON.stringify(_cam_state(), "\t") + "\n")
	f.close()
	_show_ref()
	_say("saved the view beside %s" % _refs[ref_i].get_file())


func _open_refs_dir() -> void:
	var d := _refs_dir(_e())
	DirAccess.make_dir_recursive_absolute(d)
	OS.shell_open(d)


func _toggle_refs() -> void:
	refs_on = not refs_on
	_show_ref()


func _toggle_overlay() -> void:
	refs_on = true
	overlay_on = not overlay_on
	_show_ref()


func _step_ref(d: int) -> void:
	if _refs.is_empty():
		return
	ref_i = (ref_i + d + _refs.size()) % _refs.size()
	_show_ref()


# ---------------------------------------------------------------------- ui

func _build_ui() -> void:
	var bg := ColorRect.new()
	bg.color = Style.GRAY_1
	bg.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	add_child(bg)
	var row := HBoxContainer.new()
	row.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	row.add_theme_constant_override("separation", 0)
	add_child(row)

	# left: the entries
	var left := _panel(row, 250)
	var lv := VBoxContainer.new()
	lv.add_theme_constant_override("separation", 8)
	left.add_child(lv)
	lv.add_child(Style.label("Pair poses", 22))
	_button(lv, "← Wrestlers", func() -> void:
		visible = false
		back.emit())
	_filter = LineEdit.new()
	_filter.placeholder_text = "filter"
	_filter.text_changed.connect(func(_t: String) -> void: _fill_list())
	lv.add_child(_filter)
	_list = ItemList.new()
	_list.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_list.item_selected.connect(func(i: int) -> void:
		entry = _shown[i]
		ref_i = 0
		_show(true))
	lv.add_child(_list)
	var pr := VBoxContainer.new()
	_pair_row = pr
	lv.add_child(pr)
	pr.add_child(Style.label("Winner  /  loser", 13, Style.INK_SOFT, 700))
	var ids: Array = museum_bodies.keys()
	ids.sort()
	_pick_w = OptionButton.new()
	_pick_l = OptionButton.new()
	for id in ids:
		_pick_w.add_item(museum_bodies[id]["face"]["shikona"])
		_pick_l.add_item(museum_bodies[id]["face"]["shikona"])
	_pick_w.select(ids.find(pair[0]))
	_pick_l.select(ids.find(pair[1]))
	_pick_w.item_selected.connect(func(i: int) -> void:
		pair[0] = ids[i]
		_show())
	_pick_l.item_selected.connect(func(i: int) -> void:
		pair[1] = ids[i]
		_show())
	pr.add_child(_pick_w)
	pr.add_child(_pick_l)
	var snap := CheckBox.new()
	snap.text = "Snap hands / feet onto bodies"
	snap.button_pressed = snap_on
	snap.toggled.connect(func(on: bool) -> void: snap_on = on)
	lv.add_child(snap)
	var help := Style.label("↑ ↓ entry  ·  Tab winner / loser\nQ E turn 5°  ·  Ctrl+Z undo\nR photos  ·  O overlay  ·  [ ] photo\ndrag turn  ·  middle pan  ·  wheel\nCtrl+wheel lens  ·  Home view", 12, Style.INK_SOFT, 600)
	lv.add_child(help)

	# middle: the view
	var mid := VBoxContainer.new()
	mid.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	mid.add_theme_constant_override("separation", 6)
	row.add_child(mid)
	var head := MarginContainer.new()
	for side in ["left", "right", "top"]:
		head.add_theme_constant_override("margin_" + side, 14)
	mid.add_child(head)
	_title = Style.label("", 18)
	_title.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	head.add_child(_title)
	var stage := Control.new()
	stage.size_flags_vertical = Control.SIZE_EXPAND_FILL
	stage.clip_contents = true
	mid.add_child(stage)
	_aspect = AspectRatioContainer.new()
	_aspect.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	_aspect.stretch_mode = AspectRatioContainer.STRETCH_FIT
	stage.add_child(_aspect)
	stage.resized.connect(_fit_aspect)
	var frame := Control.new()
	_aspect.add_child(frame)
	_vpc = SubViewportContainer.new()
	_vpc.stretch = true
	_vpc.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	_vpc.mouse_filter = Control.MOUSE_FILTER_STOP
	_vpc.gui_input.connect(_on_input)
	frame.add_child(_vpc)
	_vp = SubViewport.new()
	_vp.own_world_3d = true
	_vp.msaa_3d = Viewport.MSAA_4X
	_vpc.add_child(_vp)
	_overlay = TextureRect.new()
	_overlay.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	_overlay.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	_overlay.stretch_mode = TextureRect.STRETCH_SCALE
	_overlay.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_overlay.visible = false
	frame.add_child(_overlay)
	_status = Style.label("", 13, Style.INK_SOFT, 600)
	var foot := MarginContainer.new()
	for side in ["left", "bottom"]:
		foot.add_theme_constant_override("margin_" + side, 14)
	foot.add_child(_status)
	mid.add_child(foot)

	# right: the selected wrestler
	var right := _panel(row, 380)
	var scroll := ScrollContainer.new()
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	right.add_child(scroll)
	var rv := VBoxContainer.new()
	rv.add_theme_constant_override("separation", 4)
	rv.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.add_child(rv)
	_build_ref_panel(rv)
	var sides := HBoxContainer.new()
	rv.add_child(sides)
	for s in SIDES:
		var b := Button.new()
		b.text = "Winner (blue)" if s == "W" else "Loser (lilac)"
		b.toggle_mode = true
		b.button_pressed = s == sel
		var ss: String = s
		b.pressed.connect(func() -> void: _select(ss))
		sides.add_child(b)
		_side_btns[s] = b
	var sg := GridContainer.new()
	sg.columns = 4
	rv.add_child(sg)
	for f in [["at_x", "at x", -3.0, 3.0, 0.005], ["at_z", "at z", -3.0, 3.0, 0.005], ["yaw", "yaw°", -360.0, 360.0, 1.0],
			["lean", "lean°", -120.0, 120.0, 1.0], ["roll", "roll°", -120.0, 120.0, 1.0], ["turn", "turn°", -120.0, 120.0, 1.0],
			["lift", "lift", -1.0, 2.0, 0.005], ["y", "y (fixed)", -0.5, 2.5, 0.005]]:
		sg.add_child(Style.label(f[1], 13, Style.INK, 600))
		var sb := _spin(f[2], f[3], f[4])
		var field: String = f[0]
		sb.value_changed.connect(func(_v: float) -> void: _on_spec_spin(field))
		sg.add_child(sb)
		_spec_spins[field] = sb
	_fixed_y = CheckBox.new()
	_fixed_y.text = "Fixed pelvis height (else rests on the clay, + lift)"
	_fixed_y.toggled.connect(_on_fixed_y)
	rv.add_child(_fixed_y)
	var pb := VBoxContainer.new()
	_pose_box = pb
	rv.add_child(pb)
	pb.add_child(Style.label("The pair", 15))
	var pg := GridContainer.new()
	pg.columns = 4
	pb.add_child(pg)
	for f in [["shift_x", "shift x", -3.0, 3.0, 0.01], ["shift_z", "shift z", -3.0, 3.0, 0.01], ["view", "view°", -360.0, 360.0, 1.0]]:
		pg.add_child(Style.label(f[1], 13, Style.INK, 600))
		var sb := _spin(f[2], f[3], f[4])
		var field: String = f[0]
		sb.value_changed.connect(func(_v: float) -> void: _on_pose_spin(field))
		pg.add_child(sb)
		_pose_spins[field] = sb
	rv.add_child(HSeparator.new())
	rv.add_child(Style.label("Reaches", 15))
	_reach_label = Style.label("", 12, Style.INK_SOFT, 600)
	_reach_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_reach_label.custom_minimum_size.x = 340
	rv.add_child(_reach_label)
	rv.add_child(HSeparator.new())
	rv.add_child(Style.label("Joints  (degrees)", 15))
	var jg := GridContainer.new()
	jg.columns = 4
	jg.add_theme_constant_override("h_separation", 4)
	rv.add_child(jg)
	jg.add_child(Control.new())
	for a in ["flex", "abduct", "twist"]:
		jg.add_child(Style.label(a, 12, Style.INK_SOFT, 700))
	for part in J_PARTS:
		var l := Style.label(part, 13, Style.INK, 600)
		l.custom_minimum_size.x = 92
		jg.add_child(l)
		var row_spins: Array = []
		for i in 3:
			var sb := _spin(-180.0, 180.0, 1.0)
			sb.custom_minimum_size.x = 80
			var pn: String = part
			sb.value_changed.connect(func(_v: float) -> void: _on_j_spin(pn))
			jg.add_child(sb)
			row_spins.append(sb)
		_j_spins[part] = row_spins
	rv.add_child(HSeparator.new())
	var br := HBoxContainer.new()
	rv.add_child(br)
	_button(br, "Undo", _undo_last)
	_button(br, "Revert", _revert)
	_button(br, "Copy", _copy)
	var note := Style.label("Edits save as you let go: data/pair_pose_edits.json (kimarite; scenes' spots), poses.gd (scenes' joints).", 12, Style.INK_SOFT, 600)
	note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	note.custom_minimum_size.x = 340
	rv.add_child(note)
	_fill_list()


## The reference photos' section, first in the right panel (`parent`), hidden until R / --refs:
## the view in the middle stays the poses'.
func _build_ref_panel(parent: Control) -> void:
	_ref_panel = VBoxContainer.new()
	_ref_panel.add_theme_constant_override("separation", 6)
	_ref_panel.visible = false
	parent.add_child(_ref_panel)
	var v := _ref_panel
	v.add_child(Style.label("Reference", 15))
	_ref_name = Style.label("", 12, Style.INK_SOFT, 600)
	v.add_child(_ref_name)
	_ref_thumb = TextureRect.new()
	_ref_thumb.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	_ref_thumb.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	_ref_thumb.custom_minimum_size = Vector2(REF_W, 230)
	_ref_thumb.mouse_filter = Control.MOUSE_FILTER_STOP
	_ref_thumb.tooltip_text = "click: taller / shorter"
	_ref_thumb.gui_input.connect(func(ev: InputEvent) -> void:
		if ev is InputEventMouseButton and ev.pressed and ev.button_index == MOUSE_BUTTON_LEFT:
			_ref_big = not _ref_big
			_show_ref())
	v.add_child(_ref_thumb)
	var nav := HBoxContainer.new()
	v.add_child(nav)
	_button(nav, "‹", func() -> void: _step_ref(-1))
	_button(nav, "›", func() -> void: _step_ref(1))
	_ref_overlay_box = CheckBox.new()
	_ref_overlay_box.text = "Overlay (O)"
	_ref_overlay_box.toggled.connect(func(on: bool) -> void:
		overlay_on = on
		_show_ref())
	nav.add_child(_ref_overlay_box)
	_ref_alpha = HSlider.new()
	_ref_alpha.min_value = 0.05
	_ref_alpha.max_value = 1.0
	_ref_alpha.step = 0.05
	_ref_alpha.custom_minimum_size.x = REF_W
	_ref_alpha.value_changed.connect(func(a: float) -> void:
		overlay_alpha = a
		if _overlay:
			_overlay.modulate = Color(1, 1, 1, a))
	v.add_child(_ref_alpha)
	var acts := HBoxContainer.new()
	v.add_child(acts)
	_button(acts, "Save view", _save_view)
	_button(acts, "Open folder", _open_refs_dir)
	v.add_child(HSeparator.new())


func _spin(lo: float, hi: float, step: float) -> SpinBox:
	var sb := SpinBox.new()
	sb.min_value = lo
	sb.max_value = hi
	sb.step = step
	sb.custom_minimum_size.x = 88
	sb.select_all_on_focus = true
	return sb


func _panel(parent: Control, w: float) -> PanelContainer:
	var p := PanelContainer.new()
	p.custom_minimum_size.x = w
	p.add_theme_stylebox_override("panel", Style.box(Style.PAPER, 0, Vector2(14, 14)))
	parent.add_child(p)
	return p


func _button(parent: Control, text: String, f: Callable) -> void:
	var b := Button.new()
	b.text = text
	b.pressed.connect(f)
	parent.add_child(b)


# ---------------------------------------------------------------------- loop

func _process(delta: float) -> void:
	if not visible:
		return
	_clock += delta
	if _pending != null and not _drag.is_empty():
		_drag_to(_pending)
		_pending = null
	if _save_in > 0.0:
		_save_in -= delta
		if _save_in <= 0.0:
			_fast = false
			_repose()
			if _is_scene():
				PairPoses.save()
				_save_poses()
			else:
				PairPoses.save()
			_load_panel()
			_titles()
	if shot != "":
		_shot_wait -= delta
		if _shot_wait <= 0.0:
			get_viewport().get_texture().get_image().save_png(shot)
			get_tree().quit()


func _unhandled_input(event: InputEvent) -> void:
	if not visible or not (event is InputEventKey and event.pressed and not event.echo):
		return
	if get_viewport().gui_get_focus_owner() is LineEdit:
		return
	match event.keycode:
		KEY_UP, KEY_DOWN:
			_step(1 if event.keycode == KEY_DOWN else -1)
		KEY_TAB:
			_select("L" if sel == "W" else "W")
		KEY_Q, KEY_E:
			_coalesce_undo()
			var yaw: float = _spec_spins["yaw"].value + (5.0 if event.keycode == KEY_Q else -5.0)
			_spec_spins["yaw"].value = yaw       # through _on_spec_spin
		KEY_R:
			_toggle_refs()
		KEY_O:
			_toggle_overlay()
		KEY_BRACKETLEFT, KEY_BRACKETRIGHT:
			_step_ref(1 if event.keycode == KEY_BRACKETRIGHT else -1)
		KEY_Z:
			if not event.ctrl_pressed:
				return
			_undo_last()
		KEY_HOME:
			_home_view()
			_titles()
		KEY_ESCAPE:
			visible = false
			back.emit()
		_:
			return
	get_viewport().set_input_as_handled()
