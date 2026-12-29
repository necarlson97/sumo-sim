extends Control
## The pose library: the stat-card portrait poses (poses.gd) on the roster's
## wrestlers, with a joint editor for tweaking poses and adding new ones.
##
##   godot --path godot_viewer res://pose_library.tscn -- [--mode=pose|poses|roster] [--pose=NAME] [--wrestler=ID] [--flip]
##
## Three views (keys 1-3):
##   pose    one wrestler in one pose, big, as their card portrait renders it
##           (the shaded strip at the bottom is what the card's info panel
##           covers), with the joint editor on the right
##   poses   the wrestler in every pose
##   roster  every wrestler in the pose their card gives them (their roster
##           "pose", else one picked from their id)
## Click a portrait in either grid to open it in the pose view.
##
## Drag a hand, foot, the head, elbow, knee or shoulder hint (the see-through balls) or the belt
## (mawashi) in the big portrait: it lights up
## under the pointer, follows it across a plane facing the camera (two-bone IK
## bends the arm or leg; the belt shifts the pelvis while the feet stay
## planted; a hint swings its elbow / knee round to face it, the hand or
## ankle held still; a shoulder hint swings the collarbone (poses.gd "clavicle",
## sumo/girdle.py: lift and forward, within its range), the hand held still; a foot pushed into the clay is laid flat on it), and
## letting go rounds the angles and saves poses.gd.
##
## Editing works on a copy of poses.gd's POSES (Poses.live), so every portrait
## follows the edits at once. Angles are poses.gd's (flex, abduct, twist) in
## degrees. "Mirror" keeps both sides equal (they mirror, as in poses.gd).
## Save writes every pose back into poses.gd's POSES block (pairs with equal
## sides fold into one key, all-zero parts drop out); Copy puts just this pose,
## in the same form, on the clipboard.
##
## Keys: ↑ ↓ pose | ← → wrestler | 1-3 view | F face the other way | Ctrl+S save
## Right-drag on the big portrait turns the camera round it, middle-drag
## slides it, the wheel zooms about the pointer; Home puts the card's view back.
## Stills: `-- --shot=/abs/out.png` saves one frame and quits (`--no-hints` hides the balls).
##
## The Announcer button (or `--mode=announcer` / `--mode=announcer_sheet`)
## opens the announcer's poses (announcer_poses.gd) in their own tab,
## announcer_editor.gd, which has its own flags (--pose, --view, --only) and keys.
## The Spectators button (`--mode=spectators` / `--mode=spectators_sheet`) is the
## same editor on the spectators' poses (spectator_poses.gd, on spectator.gd).
## The Pairs button (`--mode=pairs [--kimarite=ID | --scene=stare_down] [--refs] [--overlay]`) is
## pair_editor.gd: two-wrestler poses edited together (the kimarite museum's finishes, saved to
## data/pair_pose_edits.json; the stare-down's two), with reference photos; its own flags and keys.

const Style = preload("res://style.gd")
const Portrait = preload("res://portrait.gd")
const Poses = preload("res://poses.gd")
const Roster = preload("res://roster_data.gd")
const AnnouncerEditor = preload("res://announcer_editor.gd")
const PairEditor = preload("res://pair_editor.gd")

const PARTS := ["pelvis_shift", "pelvis", "abdomen", "chest", "head", "clavicle_l", "clavicle_r", "upper_arm_l", "upper_arm_r", "forearm_l", "forearm_r",
	"thigh_l", "thigh_r", "shin_l", "shin_r", "foot_l", "foot_r"]
const GROUPS := [["pelvis_shift", "pelvis", "abdomen", "chest", "head"], ["clavicle", "upper_arm", "forearm"], ["thigh", "shin", "foot"]]
const ARM := ["clavicle", "upper_arm", "forearm"]     # what an arm drag mirrors
const TORSO := ["pelvis_shift", "pelvis", "abdomen", "chest", "head"]   # no sides
const AXES := ["flex", "abduct", "twist"]
const CARD_PX := Vector2i(300, 372)        # stat_card.gd PORTRAIT_SIZE
const CARD_COVER := 266.0                  # stat_card.gd INFO_TOP - PORTRAIT_TOP: the info panel's top, in portrait px
const BIG_RES := 2.0
const POSES_CELL := Vector2i(240, 298)
const ROSTER_CELL := Vector2i(180, 223)
const REFRAME_AFTER := 0.4                 # s after the last edit to refit the camera to the new pose

var bodies := {}              # wrestler id -> museum_bodies.json entry
var ids: Array = []
var wid := "iron_furnace"
var pose := ""
var mode := "pose"
var faces_left := true
var saved := {}               # the poses as last loaded / saved
var mirror := true

var pose_list: ItemList
var wrestler_pick: OptionButton
var stage: Control
var editor: Control
var title: Label
var status: Label
var mirror_box: CheckBox
var name_edit: LineEdit
var spins := {}               # part -> [SpinBox x3]
var big: Portrait
var big_tex: TextureRect
var flip_box: CheckBox
var _grid_node: GridContainer
var _grid_px := Vector2i.ZERO
var _loading := false
var _reframe_in := -1.0
var shot := ""
var _shot_wait := 1.2
var _row: Control             # the wrestlers' tabs
var announcer: Control        # the announcer tab (announcer_editor.gd)
var spectators: Control       # the spectators tab (the same editor on spectator_poses.gd)
var pairs: Control            # the pairs tab (pair_editor.gd)


func _ready() -> void:
	get_tree().root.theme = Style.theme()
	get_window().size = Vector2i(1560, 920)
	get_window().move_to_center()
	set_anchors_preset(Control.PRESET_FULL_RECT)
	bodies = _read_json("../data/museum_bodies.json")["wrestlers"]
	ids = bodies.keys()
	ids.sort()
	# posed scenes' bodies (scripts/scene_bodies.py), listed after the roster
	var scene = _read_json("../data/scene_bodies.json")
	if scene is Dictionary:
		var extra: Array = scene["wrestlers"].keys()
		extra.sort()
		for id in extra:
			bodies[id] = scene["wrestlers"][id]
			ids.append(id)
	Poses.live = Poses.POSES.duplicate(true)
	saved = Poses.POSES.duplicate(true)
	pose = Poses.names()[0]
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--mode="):
			mode = arg.substr(7)
		elif arg.begins_with("--pose="):
			pose = arg.substr(7)
		elif arg.begins_with("--wrestler="):
			wid = arg.substr(11)
		elif arg == "--flip":
			faces_left = false
		elif arg.begins_with("--shot="):
			shot = arg.substr(7)
	if not bodies.has(wid):
		wid = ids[0]
	if not Poses.live.has(pose):
		pose = Poses.names()[0]
	_build_ui()
	announcer = AnnouncerEditor.new()
	announcer.theme = theme
	announcer.visible = false
	add_child(announcer)
	announcer.back.connect(func() -> void:
		mode = "pose"
		_show())
	spectators = AnnouncerEditor.new()
	spectators.poses_path = "res://spectator_poses.gd"
	spectators.title_text = "Spectator poses"
	spectators.figure_script = preload("res://spectator.gd")
	spectators.target = Vector3(0, 0.45, 0)
	spectators.dist0 = 3.2
	if not mode.begins_with("spectators"):
		spectators.set("pose", "kneel")
	spectators.theme = theme
	spectators.visible = false
	add_child(spectators)
	spectators.back.connect(func() -> void:
		mode = "pose"
		_show())
	pairs = PairEditor.new()
	pairs.theme = theme
	pairs.visible = false
	pairs.poses_save = _save
	add_child(pairs)
	pairs.back.connect(func() -> void:
		mode = "pose"
		_show())
	_fill_pose_list()
	_show()


func _read_json(rel: String):
	var path := ProjectSettings.globalize_path("res://").path_join(rel).simplify_path()
	return JSON.parse_string(FileAccess.get_file_as_string(path))


# ---------------------------------------------------------------------- portraits

## A portrait of wrestler `id` in `pose_name`, built like the stat card's.
func _portrait(id: String, pose_name: String, px: Vector2i, res := 1.0) -> Portrait:
	var e: Dictionary = bodies[id]
	var geoms: Array = []
	for g in e["geoms"]:
		geoms.append(g.duplicate(true))
	var data := {"bodies": e["bodies"], "frames": [{"q": e["q"], "p": e["p"]}], "geoms": geoms}
	Style.recolor(data)
	var f: Dictionary = e["face"]
	var info := {"name": f["name"], "eyes": f["eyes"], "mouth": f["mouth"]}
	var p := Portrait.new()
	p.grow = false
	p.res_scale = res
	add_child(p)
	p.setup(data, "a_", info, pose_name, faces_left, px)
	return p


## The pose a wrestler's card gives them on side `prefix`.
func _card_pose(id: String, prefix := "a_") -> String:
	return Poses.for_wrestler(Roster.load_entry("wrestlers", id), id + prefix)


func _clear_stage() -> void:
	for c in get_children():
		if c is Portrait:
			c.queue_free()
	for c in stage.get_children():
		c.queue_free()
	big = null
	big_tex = null
	_grid_node = null
	_hover = ""
	_drag = {}


func _show() -> void:
	_clear_stage()
	if mode == "pairs":
		_row.visible = false
		announcer.visible = false
		spectators.visible = false
		pairs.open(shot)
		return
	pairs.visible = false
	if mode.begins_with("announcer"):
		_row.visible = false
		spectators.visible = false
		announcer.open("sheet" if mode == "announcer_sheet" else "pose", shot)
		return
	if mode.begins_with("spectators"):
		_row.visible = false
		announcer.visible = false
		spectators.open("sheet" if mode == "spectators_sheet" else "pose", shot)
		return
	# a scene's pose ("scene_<body id>") is edited on its own body
	var own := Poses.scene_body(pose)
	if mode == "pose" and bodies.has(own) and wid != own:
		wid = own
		_sync_pickers()
	_row.visible = true
	announcer.visible = false
	spectators.visible = false
	editor.visible = mode == "pose"
	match mode:
		"poses":
			var cells: Array = []
			for n in Poses.names():
				cells.append([wid, n, n.capitalize(), "pose"])
			_grid(cells, POSES_CELL)
		"roster":
			var cells: Array = []
			for id in ids:
				if bodies[id].get("scene", false):
					continue
				var a := _card_pose(id)
				var b := _card_pose(id, "b_")
				var sub := a.capitalize() + ("" if a == b else "  (b_: %s)" % b.capitalize())
				cells.append([id, a, "%s\n%s" % [bodies[id]["face"]["shikona"], sub], "roster"])
			_grid(cells, ROSTER_CELL)
		_:
			mode = "pose"
			_show_big()
	_titles()


func _show_big() -> void:
	big = _portrait(wid, pose, CARD_PX, BIG_RES)
	big.still = true
	# the portrait frames itself a moment after setup; keep any turned view across rebuilds
	big.framed.connect(func(_o: Vector2) -> void:
		_base_cam = big.cam.transform
		_base_size = big.cam.size
		_apply_orbit()
		_add_hints())
	_add_ground()
	var center := CenterContainer.new()
	center.set_anchors_preset(Control.PRESET_FULL_RECT)
	stage.add_child(center)
	big_tex = TextureRect.new()
	big_tex.texture = big.get_texture()
	big_tex.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	big_tex.stretch_mode = TextureRect.STRETCH_SCALE
	big_tex.mouse_filter = Control.MOUSE_FILTER_STOP
	big_tex.gui_input.connect(_on_big_input)
	center.add_child(big_tex)
	# what the card's info panel covers
	var cover := ColorRect.new()
	_cover = cover
	cover.color = Color(Style.INK, 0.08)
	cover.mouse_filter = Control.MOUSE_FILTER_IGNORE
	big_tex.add_child(cover)
	var edge := ColorRect.new()
	_cover_edge = edge
	edge.color = Color(Style.INK, 0.35)
	edge.mouse_filter = Control.MOUSE_FILTER_IGNORE
	big_tex.add_child(edge)
	var fit := func() -> void:
		if big_tex == null:
			return
		var k := minf(stage.size.x / CARD_PX.x, stage.size.y / CARD_PX.y) * 0.96
		big_tex.custom_minimum_size = Vector2(CARD_PX) * k
		cover.position = Vector2(0, CARD_COVER * k)
		cover.size = Vector2(CARD_PX.x * k, (CARD_PX.y - CARD_COVER) * k)
		edge.position = cover.position
		edge.size = Vector2(cover.size.x, 2)
	fit.call()
	set_meta("fit", fit)
	_load_editor()


func _on_stage_resized() -> void:
	if has_meta("fit") and big_tex != null:
		(get_meta("fit") as Callable).call()
	if _grid_node != null:
		_grid_node.columns = maxi(1, int((stage.size.x - 16) / (_grid_px.x + 8)))


func _grid(cells: Array, px: Vector2i) -> void:
	var scroll := ScrollContainer.new()
	scroll.set_anchors_preset(Control.PRESET_FULL_RECT)
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	stage.add_child(scroll)
	var grid := GridContainer.new()
	_grid_node = grid
	_grid_px = px
	_on_stage_resized()
	grid.add_theme_constant_override("h_separation", 8)
	grid.add_theme_constant_override("v_separation", 10)
	scroll.add_child(grid)
	for c in cells:
		var cell := VBoxContainer.new()
		grid.add_child(cell)
		var p := _portrait(c[0], c[1], px)
		var b := TextureButton.new()
		b.texture_normal = p.get_texture()
		b.tooltip_text = "%s in %s" % [c[0], c[1]]
		var id: String = c[0]
		var n: String = c[1]
		b.pressed.connect(func() -> void:
			wid = id
			pose = n
			mode = "pose"
			_sync_pickers()
			_show())
		cell.add_child(b)
		var l := Style.label(c[2], 13, Style.INK, 700)
		l.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
		l.custom_minimum_size.x = px.x
		l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		cell.add_child(l)


# ---------------------------------------------------------------------- dragging

## Grabbable things -> the two-part chain a drag bends ([] for the belt:
## dragging it shifts the pelvis, and the legs bend to keep the feet planted).
## Hands, feet and the head are geoms (the head bends the neck and chest);
## elbows and knees are hint spheres at the joint:
## dragging one swings the joint round to face it, the hand or ankle held still.
const GRABS := {
	"hand_l": ["upper_arm_l", "forearm_l"], "hand_r": ["upper_arm_r", "forearm_r"],
	"foot_l": ["thigh_l", "shin_l"], "foot_r": ["thigh_r", "shin_r"],
	"elbow_l": ["upper_arm_l", "forearm_l"], "elbow_r": ["upper_arm_r", "forearm_r"],
	"shoulder_l": ["clavicle_l", "upper_arm_l"], "shoulder_r": ["clavicle_r", "upper_arm_r"],
	"knee_l": ["thigh_l", "shin_l"], "knee_r": ["thigh_r", "shin_r"],
	"head": ["chest", "head"],
	"mawashi": [],
}
const HOVER_COLOR := Color("ffd23f")
const HINT_COLOR := Color(0.66, 0.79, 1.0, 0.4)
const FLOOR_SLACK := 0.002          # m a sole may dip into the clay before it's set flat on it

var _hints := {}                    # "elbow_l", ... -> [MeshInstance3D, StandardMaterial3D, radius]
var _ground_y := 0.0

var _hover := ""
var _hover_mat: Material
var _drag := {}
var _orbit := Vector2.ZERO          # (yaw, pitch) in radians, added to the card's view by right-dragging
var _base_cam := Transform3D.IDENTITY  # the portrait camera as the card frames it
var _base_size := 1.0               # ... and its orthographic height, m
var _zoom := 1.0                    # view height / the card's; < 1 is closer
var _pan := Vector2.ZERO            # view centre's shift (right, up) in metres, from zooming about the pointer
var _cover: Control                 # the card's info panel strip, only true to the card's own view
var _cover_edge: Control
const GROUND := Color("e9dcc4")


## Turn the portrait camera by _orbit about the point it looks at (portrait.gd
## puts the camera 6 m back from it).
func _apply_orbit() -> void:
	if big == null or big.cam == null:
		return
	var pivot := _base_cam.origin - _base_cam.basis.z * 6.0
	var r := Basis(Vector3.UP, _orbit.x) * Basis(_base_cam.basis.x, _orbit.y)
	var b := r * _base_cam.basis
	big.cam.transform = Transform3D(b, pivot + r * (_base_cam.origin - pivot) + b.x * _pan.x + b.y * _pan.y)
	big.cam.size = _base_size * _zoom
	var card_view := _orbit == Vector2.ZERO and _zoom == 1.0 and _pan == Vector2.ZERO
	if _cover:
		_cover.visible = card_view
		_cover_edge.visible = card_view


## Zoom by `f` (< 1 closer) keeping the point under portrait pixel `px` put.
func _zoom_at(px: Vector2, f: float) -> void:
	var z := clampf(_zoom * f, 0.15, 4.0)
	var off := (px - Vector2(big.size) * 0.5) / big.size.y * Vector2(1, -1)   # view heights from centre
	_pan += off * _base_size * (_zoom - z)
	_zoom = z
	_apply_orbit()


## The clay under the portrait: a disc where the feet stood in the replay's
## first frame (the portrait hangs the body from the pelvis at the origin).
func _add_ground() -> void:
	var e: Dictionary = bodies[wid]
	var y := -float(e["p"][0][1])
	_ground_y = y
	var mi := MeshInstance3D.new()
	var disc := CylinderMesh.new()
	disc.top_radius = 1.4
	disc.bottom_radius = 1.4
	disc.height = 0.02
	disc.radial_segments = 64
	mi.mesh = disc
	mi.material_override = Style.toon(GROUND, 0.0)
	mi.set_instance_shader_parameter("hatch_px", BIG_RES)
	mi.position = Vector3(0, y - 0.01, 0)
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	big.add_child(mi)
	var rim := MeshInstance3D.new()
	var ring := TorusMesh.new()
	ring.inner_radius = 1.38
	ring.outer_radius = 1.42
	ring.rings = 64
	rim.mesh = ring
	rim.material_override = Style.toon(GROUND.darkened(0.3), 0.0)
	rim.position = Vector3(0, y, 0)
	rim.scale = Vector3(1, 0.2, 1)
	big.add_child(rim)


## See-through spheres on the elbows and knees, drawn over the body so they
## show even behind it, riding on the forearm / shin; and on the shoulders,
## riding on the upper arm at the joint the collarbone carries.
func _add_hints() -> void:
	_hints = {}
	for kind in ["elbow_l", "elbow_r", "knee_l", "knee_r", "shoulder_l", "shoulder_r"]:
		var lower: String = GRABS[kind][1]
		if not big.parts.has(lower):
			continue
		var r: float = float(big.geoms[lower][1]["size"][0]) * (0.8 if kind.begins_with("shoulder") else 1.25)
		var mat := StandardMaterial3D.new()
		mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		mat.no_depth_test = true
		mat.render_priority = 10
		mat.albedo_color = HINT_COLOR
		var mi := MeshInstance3D.new()
		var ball := SphereMesh.new()
		ball.radius = r
		ball.height = 2.0 * r
		mi.mesh = ball
		mi.material_override = mat
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		big.parts[lower].add_child(mi)
		mi.visible = not OS.get_cmdline_user_args().has("--no-hints")    # (stills of what's under them)
		_hints[kind] = [mi, mat, r]


## World position and pick radius of a grabbable thing.
func _grab_point(kind: String) -> Array:
	if _hints.has(kind):
		return [(_hints[kind][0] as Node3D).global_position, _hints[kind][2]]
	var g: Dictionary = big.geoms[kind][1]
	var r: float = g["size"][0] * (0.5 if g["type"] == "box" else 1.0)
	return [(big.geoms[kind][0] as Node3D).global_position, r]


func _on_big_input(ev: InputEvent) -> void:
	if big == null or big.cam == null or not (ev is InputEventMouse):
		return
	var px: Vector2 = ev.position * Vector2(big.size) / big_tex.size
	if ev is InputEventMouseButton and ev.button_index in [MOUSE_BUTTON_RIGHT, MOUSE_BUTTON_MIDDLE]:
		big_tex.accept_event()
		return
	if ev is InputEventMouseMotion and ev.button_mask & MOUSE_BUTTON_MASK_MIDDLE and _drag.is_empty():
		# slide the view so the figure follows the pointer
		var m_per_px: float = big.cam.size / big_tex.size.y
		_pan += Vector2(-ev.relative.x, ev.relative.y) * m_per_px
		_apply_orbit()
		big_tex.accept_event()
		return
	if ev is InputEventMouseButton and ev.pressed and ev.button_index in [MOUSE_BUTTON_WHEEL_UP, MOUSE_BUTTON_WHEEL_DOWN]:
		_zoom_at(px, 0.9 if ev.button_index == MOUSE_BUTTON_WHEEL_UP else 1.0 / 0.9)
		big_tex.accept_event()
		return
	if ev is InputEventMouseMotion and ev.button_mask & MOUSE_BUTTON_MASK_RIGHT and _drag.is_empty():
		_orbit.x -= ev.relative.x * 0.01
		_orbit.y = clampf(_orbit.y - ev.relative.y * 0.01, -1.4, 1.4)
		_apply_orbit()
		big_tex.accept_event()
		return
	if ev is InputEventMouseButton and ev.button_index == MOUSE_BUTTON_LEFT:
		if ev.pressed and _hover != "":
			_drag_start(_hover, px)
		elif not ev.pressed and not _drag.is_empty():
			_drag_end()
			_set_hover(_pick(px))
		big_tex.accept_event()
	elif ev is InputEventMouseMotion:
		if not _drag.is_empty():
			_drag_to(px)
		else:
			_set_hover(_pick(px))


## The grabbable geom under portrait pixel `px`, or "". Hands and feet win
## over the belt they may overlap.
func _pick(px: Vector2) -> String:
	var ppm := big.size.y / big.cam.size
	var best := ""
	var best_score := INF
	for kind in GRABS:
		if not (big.geoms.has(kind) or _hints.has(kind)):
			continue
		var at: Array = _grab_point(kind)
		var score := big.cam.unproject_position(at[0]).distance_to(px) / (float(at[1]) * ppm + 6.0 * BIG_RES)
		if score > 1.0:
			continue
		if kind == "mawashi":
			score += 1.0
		if score < best_score:
			best = kind
			best_score = score
	return best


func _set_hover(kind: String) -> void:
	if kind == _hover:
		return
	if _hints.has(_hover):
		(_hints[_hover][1] as StandardMaterial3D).albedo_color = HINT_COLOR
	elif _hover != "" and big.geoms.has(_hover):
		(big.geoms[_hover][0] as MeshInstance3D).material_override = _hover_mat
	_hover = kind
	if _hints.has(kind):
		(_hints[kind][1] as StandardMaterial3D).albedo_color = Color(HOVER_COLOR, 0.85)
	elif kind != "":
		var mi: MeshInstance3D = big.geoms[kind][0]
		_hover_mat = mi.material_override
		mi.material_override = Style.toon(HOVER_COLOR)
	big_tex.mouse_default_cursor_shape = Control.CURSOR_POINTING_HAND if kind != "" else Control.CURSOR_ARROW


## Where the ray through portrait pixel `px` meets the drag plane: facing the
## camera, through the point grabbed.
func _on_plane(px: Vector2) -> Vector3:
	var hit = Plane(_drag["normal"], _drag["point"]).intersects_ray(
		big.cam.project_ray_origin(px), big.cam.project_ray_normal(px))
	return hit if hit != null else _drag["point"]


func _drag_start(kind: String, px: Vector2) -> void:
	var at: Vector3 = _grab_point(kind)[0]
	_drag = {"kind": kind, "normal": big.cam.global_basis.z, "point": at,
		"held": at, "pose": Poses.live[pose].duplicate(true)}
	_drag["grab"] = _on_plane(px)
	for s in ["_l", "_r"]:
		var foot: Node3D = big.parts["foot" + s]
		_drag["ankle" + s] = foot.global_position
		_drag["foot_basis" + s] = foot.global_basis
		_drag["hand" + s] = (big.geoms["hand" + s][0] as Node3D).global_position
	big_tex.mouse_default_cursor_shape = Control.CURSOR_DRAG


func _drag_to(px: Vector2) -> void:
	var delta := _on_plane(px) - (_drag["grab"] as Vector3)
	var kind: String = _drag["kind"]
	# every step starts from the pose as it was at the click, so nothing drifts
	var p: Dictionary = (_drag["pose"] as Dictionary).duplicate(true)
	Poses.live[pose] = p
	big.repose()
	if kind == "mawashi":
		# the portrait stands still and unturned, so a world shift is a body shift
		p["pelvis_shift"] = Poses.offset(pose) + delta
		big.repose()
		for s in ["_l", "_r"]:
			_solve_leg(p, s, _drag["ankle" + s])
	elif kind.begins_with("foot"):
		var s := kind.substr(4)
		_solve_leg(p, s, (_drag["ankle" + s] as Vector3) + delta)
		_mirror(p, ["thigh", "shin", "foot"], s)
	elif kind.begins_with("knee"):
		var s := kind.substr(4)
		_solve_leg(p, s, _drag["ankle" + s], (_drag["held"] as Vector3) + delta)
		_mirror(p, ["thigh", "shin", "foot"], s)
	elif kind.begins_with("shoulder"):
		var s := kind.substr(8)
		_swing_clavicle(p, s, (_drag["held"] as Vector3) + delta)
		var hand: MeshInstance3D = big.geoms["hand" + s][0]
		_ik(big.parts["upper_arm" + s], big.parts["forearm" + s], func() -> Vector3: return hand.global_position,
			_drag["hand" + s], Vector3(-1, -0.3, -0.4 if s == "_l" else 0.4))   # the hand stays put
		for part in ["upper_arm" + s, "forearm" + s]:
			_set_part(p, part, _angles_of(big.parts[part], part))
		_mirror(p, ARM, s)
	elif kind.begins_with("elbow"):
		var s := kind.substr(5)
		var chain: Array = GRABS[kind]
		var hand: MeshInstance3D = big.geoms["hand" + s][0]
		_ik(big.parts[chain[0]], big.parts[chain[1]], func() -> Vector3: return hand.global_position,
			_drag["hand" + s], Vector3(-1, -0.3, -0.4 if s == "_l" else 0.4), (_drag["held"] as Vector3) + delta)
		for part in chain:
			_set_part(p, part, _angles_of(big.parts[part], part))
		_mirror(p, ARM, s)
	elif kind == "head":
		_bend_spine((_drag["held"] as Vector3) + delta)
		for part in GRABS[kind]:
			_set_part(p, part, _angles_of(big.parts[part], part))
	else:
		var s := kind.substr(4)
		var chain: Array = GRABS[kind]
		var hand: MeshInstance3D = big.geoms[kind][0]
		_ik(big.parts[chain[0]], big.parts[chain[1]], func() -> Vector3: return hand.global_position,
			(_drag["held"] as Vector3) + delta, Vector3(-1, -0.3, -0.4 if s == "_l" else 0.4))   # elbows back, out
		for part in chain:
			_set_part(p, part, _angles_of(big.parts[part], part))
		_mirror(p, ARM, s)
	big.repose()
	if not (kind.begins_with("hand") or kind.begins_with("elbow") or kind.begins_with("shoulder") or kind == "head"):
		for s in ["_l", "_r"]:
			_floor(p, s)
		big.repose()
	_load_editor(false)
	_titles()


## Swing collarbone `s` so its shoulder joint comes as near `tgt` as its range lets it
## (girdle.solve's Gauss-Newton on lift / forward, clamped), and store its angles.
func _swing_clavicle(p: Dictionary, s: String, tgt: Vector3) -> void:
	var clav: Node3D = big.parts["clavicle" + s]
	var arm: Node3D = big.parts["upper_arm" + s]
	var x := Poses.clamp_clavicle(_angles(p, "clavicle" + s))
	var at := func(v: Vector3) -> Vector3:
		_set_part(p, "clavicle" + s, v)
		clav.basis = Poses.clavicle_basis_in(p, "clavicle" + s)
		return arm.global_position
	var eps := 0.05
	for i in 8:
		var f: Vector3 = at.call(x)
		var r := tgt - f
		var j0: Vector3 = (at.call(x + Vector3(eps, 0, 0)) - at.call(x - Vector3(eps, 0, 0))) / (2.0 * eps)
		var j1: Vector3 = (at.call(x + Vector3(0, eps, 0)) - at.call(x - Vector3(0, eps, 0))) / (2.0 * eps)
		# 2x2 normal equations, damped (an angle at its limit has no gradient)
		var a := j0.dot(j0) + 1e-7
		var b := j0.dot(j1)
		var d := j1.dot(j1) + 1e-7
		var det := a * d - b * b
		var g0 := j0.dot(r)
		var g1 := j1.dot(r)
		var step := Vector3((d * g0 - b * g1) / det, (a * g1 - b * g0) / det, 0)
		x = Poses.clamp_clavicle(x + step)
		if step.length() < 0.05:
			break
	at.call(x.round())


## Bend leg `s` ("_l" / "_r") to put its ankle at `ankle`, the foot keeping the
## way it pointed at the click.
func _solve_leg(p: Dictionary, s: String, ankle: Vector3, knee_at = null, foot_basis = null) -> void:
	var foot: Node3D = big.parts["foot" + s]
	_ik(big.parts["thigh" + s], big.parts["shin" + s], func() -> Vector3: return foot.global_position,
		ankle, Vector3(1, 0, -0.4 if s == "_l" else 0.4), knee_at)   # knees forward, a little out
	foot.global_basis = _drag["foot_basis" + s] if foot_basis == null else foot_basis
	for part in ["thigh" + s, "shin" + s, "foot" + s]:
		_set_part(p, part, _angles_of(big.parts[part], part))


## Swing the head toward `tgt` about the base of the chest (the head's centre
## is too close to the neck to aim by the neck alone): the turn that points
## chest-base -> head at the target, at most SPINE_MAX, is shared between the
## chest (CHEST_SHARE of it) and the neck (the rest, on top). The head keeps
## its distance from the chest base, so it goes where that sphere meets the
## line of sight through `tgt` (the hit nearer where the head is: a drag down
## bows it toward or away from the camera, whichever way it already leans),
## or as near that line as it reaches. The arms ride along on the chest.
const SPINE_MAX := 80.0
const CHEST_SHARE := 0.6

func _bend_spine(tgt: Vector3) -> void:
	var ball: Node3D = big.geoms["head"][0]
	var chest: Node3D = big.parts["chest"]
	var head: Node3D = big.parts["head"]
	var c := chest.global_position
	var r := (ball.global_position - c).length()
	var z: Vector3 = big.cam.global_basis.z
	var o := tgt - c
	var b := o.dot(z)
	var disc := b * b - o.length_squared() + r * r
	var t := -b
	if disc > 0.0:
		var t1 := -b - sqrt(disc)
		var t2 := -b + sqrt(disc)
		t = t1 if (o + z * t1).distance_to(ball.global_position - c) < (o + z * t2).distance_to(ball.global_position - c) else t2
	var aim := c + o + z * t
	var q := _arc(ball.global_position - c, aim - c)
	if q.get_angle() > deg_to_rad(SPINE_MAX):
		q = Quaternion.IDENTITY.slerp(q, deg_to_rad(SPINE_MAX) / q.get_angle())
	var want := q * (ball.global_position - c)
	# turning the chest carries the neck off the line, so close in a few passes
	for i in 8:
		var step := _arc(ball.global_position - c, want)
		if step.get_angle() < 1e-4:
			break
		var head_was := head.global_basis
		chest.global_basis = Basis(Quaternion.IDENTITY.slerp(step, CHEST_SHARE)) * chest.global_basis
		head.global_basis = Basis(step) * head_was


## A foot that has sunk into the clay is laid flat on it, still pointing the
## way it did, and the leg bends to bring the ankle to it.
func _floor(p: Dictionary, s: String) -> void:
	var foot: Node3D = big.parts["foot" + s]
	var sole: MeshInstance3D = big.geoms["foot" + s][0]
	if _lowest(sole) >= _ground_y - FLOOR_SLACK:
		return
	var fwd := foot.global_basis.x
	fwd.y = 0.0
	fwd = fwd.normalized() if fwd.length() > 1e-3 else Vector3(1, 0, 0)
	var flat := Basis(fwd, Vector3.UP, fwd.cross(Vector3.UP))
	foot.global_basis = flat
	var ankle := foot.global_position + Vector3(0, _ground_y - _lowest(sole), 0)
	_solve_leg(p, s, ankle, null, flat)


func _lowest(mi: MeshInstance3D) -> float:
	return (mi.global_transform * mi.get_aabb()).position.y


## With Mirror on, give the other side the same (mirrored) angles.
func _mirror(p: Dictionary, bases: Array, s: String) -> void:
	if not mirror:
		return
	var o := "_r" if s == "_l" else "_l"
	for b in bases:
		_set_part(p, b + o, _angles(p, b + s))


## Let go: round to whole degrees and millimetres, and write poses.gd.
func _drag_end() -> void:
	var p: Dictionary = Poses.live[pose]
	for k in p:
		var v: Vector3 = p[k]
		p[k] = (v * 1000.0).round() / 1000.0 if k == "pelvis_shift" else v.round()
	big.repose()
	_drag = {}
	_load_editor()
	_save()
	_reframe_in = REFRAME_AFTER


## Two-bone IK: turn `upper`, then `lower`, so the point `end` (a closure giving
## its world position) lands on `tgt`, bending in the plane the joint already
## bends in (or toward `fallback`, in body axes, if the limb is straight), or
## toward the point `pole_at` when given (an elbow / knee hint).
func _ik(upper: Node3D, lower: Node3D, end: Callable, tgt: Vector3, fallback: Vector3, pole_at = null) -> void:
	var s := upper.global_position
	var k := lower.global_position
	var e: Vector3 = end.call()
	var l1 := (k - s).length()
	var l2 := (e - k).length()
	var to := tgt - s
	if to.length() < 1e-4:
		return
	var d := clampf(to.length(), absf(l1 - l2) + 1e-3, l1 + l2 - 1e-3)
	var dir := to.normalized()
	var a := (l1 * l1 - l2 * l2 + d * d) / (2.0 * d)
	var h := sqrt(maxf(l1 * l1 - a * a, 0.0))
	# keep a clearly bent joint bending the way it does; a near-straight one
	# would pick a plane from noise, so it bends toward `fallback`
	var pole := (k - s) - dir * (k - s).dot(dir)
	if pole_at != null and ((pole_at as Vector3) - s).cross(dir).length() > 1e-4:
		pole = ((pole_at as Vector3) - s) - dir * ((pole_at as Vector3) - s).dot(dir)
	elif (k - s).angle_to(e - k) < deg_to_rad(15.0) or pole.length() < 1e-3:
		pole = fallback - dir * fallback.dot(dir)
	var k2 := s + dir * a + pole.normalized() * h
	var t2 := s + dir * d
	upper.global_basis = Basis(_arc(k - s, k2 - s)) * upper.global_basis
	# elbows and knees are hinges: twist the upper part about its length until
	# its flex axis (local z) lies across the bend, so the lower part only flexes
	var bend := (k2 - s).cross(t2 - k2)
	if bend.length() > 1e-5:
		var u := (k2 - s).normalized()
		var z := upper.global_basis.z
		z = (z - u * z.dot(u)).normalized()
		var want := bend.normalized() * signf(z.dot(bend) + 1e-9)
		upper.global_basis = Basis(u, z.signed_angle_to(want, u)) * upper.global_basis
		k2 = lower.global_position
	var e2: Vector3 = end.call()
	lower.global_basis = Basis(_arc(e2 - k2, t2 - k2)) * lower.global_basis


## The shortest rotation taking direction `from` to `to`.
func _arc(from: Vector3, to: Vector3) -> Quaternion:
	var a := from.normalized()
	var b := to.normalized()
	var axis := a.cross(b)
	if axis.length() < 1e-6:
		return Quaternion.IDENTITY
	return Quaternion(axis.normalized(), a.angle_to(b))


## poses.gd's (flex, abduct, twist) for a part's local rotation: the inverse of
## Poses.basis, which is Rz(flex) · Rx(abduct·side) · Ry(twist·side).
func _angles_of(node: Node3D, part: String) -> Vector3:
	var m := node.basis.orthonormalized()
	var side := -1.0 if part.ends_with("_r") else 1.0
	var flex := atan2(-m.y.x, m.y.y)
	var abduct := asin(clampf(m.y.z, -1.0, 1.0))
	var twist := atan2(-m.x.z, m.z.z)
	return Vector3(rad_to_deg(flex), rad_to_deg(abduct) * side, rad_to_deg(twist) * side)


# ---------------------------------------------------------------------- editor

## Fill the joint editor from the current pose, every part spelled out per side.
func _load_editor(check_mirror := true) -> void:
	var p: Dictionary = Poses.live.get(pose, {})
	_loading = true
	var sym := true
	for part in PARTS:
		var v := _angles(p, part)
		for i in 3:
			(spins[part][i] as SpinBox).value = v[i]
		if part.ends_with("_l") and not v.is_equal_approx(_angles(p, part.trim_suffix("_l") + "_r")):
			sym = false
	if check_mirror:
		mirror = sym
		mirror_box.set_pressed_no_signal(mirror)
	name_edit.text = ""
	_loading = false


func _angles(p: Dictionary, part: String) -> Vector3:
	var base := part.trim_suffix("_l").trim_suffix("_r")
	return p.get(part, p.get(base, Vector3.ZERO))


func _on_spin(part: String, _v: float) -> void:
	if _loading or not Poses.live.has(pose):
		return
	var p: Dictionary = Poses.live[pose]
	var v := _spin_value(part)
	var plant := big != null and part in ["pelvis", "pelvis_shift"]
	var feet := {}
	if plant:
		for s in ["_l", "_r"]:
			var foot: Node3D = big.parts["foot" + s]
			feet[s] = [foot.global_position, foot.global_basis]
	_set_part(p, part, v)
	if plant:
		# moving or turning the hips keeps the feet where they stood
		big.repose()
		for s in feet:
			_solve_leg(p, s, feet[s][0], null, feet[s][1])
		big.repose()
		_load_editor(false)
	if mirror and (part.ends_with("_l") or part.ends_with("_r")):
		var other := part.trim_suffix("_l") + "_r" if part.ends_with("_l") else part.trim_suffix("_r") + "_l"
		_loading = true
		for i in 3:
			(spins[other][i] as SpinBox).value = v[i]
		_loading = false
		_set_part(p, other, v)
	if big:
		big.repose()
	_reframe_in = REFRAME_AFTER
	_titles()


## Store one side explicitly, dropping a shared base key so it can't shadow later edits.
func _set_part(p: Dictionary, part: String, v: Vector3) -> void:
	var base := part.trim_suffix("_l").trim_suffix("_r")
	if base != part and p.has(base):
		var shared: Vector3 = p[base]
		p.erase(base)
		for s in ["_l", "_r"]:
			if not p.has(base + s):
				p[base + s] = shared
	p[part] = v


func _spin_value(part: String) -> Vector3:
	var s: Array = spins[part]
	return Vector3(s[0].value, s[1].value, s[2].value)


func _new_pose() -> void:
	var n := name_edit.text.strip_edges().to_snake_case().replace(" ", "_")
	if n == "" or Poses.live.has(n):
		_status("give the new pose a name not already taken")
		return
	Poses.live[n] = Poses.live.get(pose, {}).duplicate(true)
	pose = n
	_fill_pose_list()
	_show()
	_status("new pose %s (a copy) — not saved yet" % n)


func _delete_pose() -> void:
	if Poses.live.size() <= 1:
		return
	Poses.live.erase(pose)
	pose = Poses.names()[0]
	_fill_pose_list()
	_show()
	_status("deleted — Save to make it stick, Revert pose won't bring it back")


func _revert_pose() -> void:
	if saved.has(pose):
		Poses.live[pose] = saved[pose].duplicate(true)
		_show()
		_status("reverted %s to the saved version" % pose)


func _copy_pose() -> void:
	DisplayServer.clipboard_set(_pose_text(pose, Poses.live[pose]))
	_status("copied %s to the clipboard" % pose)


func _save() -> void:
	var path := ProjectSettings.globalize_path("res://poses.gd")
	var src := FileAccess.get_file_as_string(path).replace("\r\n", "\n")
	var a := src.find("const POSES := {\n")
	var b := src.find("\n}\n", a)
	if a < 0 or b < 0:
		_status("couldn't find the POSES block in poses.gd; not saved")
		return
	var body := "const POSES := {\n"
	for n in Poses.live:
		body += _pose_text(n, Poses.live[n])
	body += "}"
	var f := FileAccess.open(path, FileAccess.WRITE)
	f.store_string(src.substr(0, a) + body + src.substr(b + 2))
	f.close()
	saved = Poses.live.duplicate(true)
	_fill_pose_list()
	_titles()
	_status("saved %d poses to poses.gd" % Poses.live.size())


## One pose as poses.gd writes it: equal sides fold into one key, zeros drop
## out, one line each for torso, arms and legs.
func _pose_text(n: String, p: Dictionary) -> String:
	var out := "\t\"%s\": {\n" % n
	for group in GROUPS:
		# shared (mirrored) parts on one line, then each side's own parts on theirs
		var lines := [[], [], []]
		for base in group:
			if base in TORSO:
				var v := _angles(p, base)
				if v != Vector3.ZERO:
					lines[0].append("\"%s\": %s" % [base, _vec(v, 3 if base == "pelvis_shift" else 1)])
				continue
			var l := _angles(p, base + "_l")
			var r := _angles(p, base + "_r")
			if l.is_equal_approx(r):
				if l != Vector3.ZERO:
					lines[0].append("\"%s\": %s" % [base, _vec(l)])
			else:
				if l != Vector3.ZERO:
					lines[1].append("\"%s_l\": %s" % [base, _vec(l)])
				if r != Vector3.ZERO:
					lines[2].append("\"%s_r\": %s" % [base, _vec(r)])
		for items in lines:
			if not items.is_empty():
				out += "\t\t" + ", ".join(items) + ",\n"
	return out + "\t},\n"


func _vec(v: Vector3, decimals := 1) -> String:
	var parts: Array = []
	for x in [v.x, v.y, v.z]:
		parts.append(str(int(roundf(x))) if is_equal_approx(x, roundf(x)) else ("%." + str(decimals) + "f") % x)
	return "Vector3(%s)" % ", ".join(parts)


func _dirty() -> bool:
	if saved.size() != Poses.live.size():
		return true
	for n in Poses.live:
		if not saved.has(n) or _pose_text(n, saved[n]) != _pose_text(n, Poses.live[n]):
			return true
	return false


# ---------------------------------------------------------------------- ui

func _build_ui() -> void:
	theme = _widget_theme()
	var bg := ColorRect.new()
	bg.color = Style.GRAY_1
	bg.set_anchors_preset(Control.PRESET_FULL_RECT)
	add_child(bg)
	var row := HBoxContainer.new()
	row.set_anchors_preset(Control.PRESET_FULL_RECT)
	row.add_theme_constant_override("separation", 0)
	add_child(row)
	_row = row

	# left: views, wrestler, poses
	var left := _panel(row, 250)
	var lv := VBoxContainer.new()
	lv.add_theme_constant_override("separation", 8)
	left.add_child(lv)
	lv.add_child(Style.label("Pose library", 22))
	var views := HBoxContainer.new()
	lv.add_child(views)
	for v in [["pose", "Pose"], ["poses", "All poses"], ["roster", "Roster"], ["announcer", "Announcer"], ["spectators", "Spectators"], ["pairs", "Pairs"]]:
		var b := Button.new()
		b.text = v[1]
		var m: String = v[0]
		b.pressed.connect(func() -> void:
			mode = m
			_show())
		views.add_child(b)
	lv.add_child(Style.label("Wrestler", 13, Style.INK_SOFT, 700))
	wrestler_pick = OptionButton.new()
	for id in ids:
		wrestler_pick.add_item(bodies[id]["face"]["shikona"])
	wrestler_pick.item_selected.connect(func(i: int) -> void:
		wid = ids[i]
		if mode == "roster":
			mode = "pose"
		_show())
	lv.add_child(wrestler_pick)
	lv.add_child(Style.label("Poses  (wrestlers whose card has it)", 13, Style.INK_SOFT, 700))
	pose_list = ItemList.new()
	pose_list.size_flags_vertical = Control.SIZE_EXPAND_FILL
	pose_list.item_selected.connect(func(i: int) -> void:
		pose = Poses.names()[i]
		if mode == "roster":
			mode = "pose"
		_show())
	lv.add_child(pose_list)
	flip_box = CheckBox.new()
	flip_box.text = "Face the other way (F)"
	flip_box.toggled.connect(func(on: bool) -> void:
		if faces_left == on:
			faces_left = not on
			_show())
	lv.add_child(flip_box)
	lv.add_child(Style.label("↑ ↓ pose  ·  ← → wrestler\n1-3 view  ·  Ctrl+S save
right-drag turn  ·  middle-drag pan
wheel zoom  ·  Home reset view", 12, Style.INK_SOFT, 600))

	# middle: the portraits
	var mid := VBoxContainer.new()
	mid.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	mid.add_theme_constant_override("separation", 6)
	row.add_child(mid)
	var head := MarginContainer.new()
	for side in ["left", "right", "top"]:
		head.add_theme_constant_override("margin_" + side, 14)
	mid.add_child(head)
	title = Style.label("", 18)
	title.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS   # never push the editor off screen
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	head.add_child(title)
	stage = Control.new()
	stage.size_flags_vertical = Control.SIZE_EXPAND_FILL
	stage.clip_contents = true
	stage.resized.connect(_on_stage_resized)
	mid.add_child(stage)
	status = Style.label("", 13, Style.INK_SOFT, 600)
	var foot := MarginContainer.new()
	for side in ["left", "bottom"]:
		foot.add_theme_constant_override("margin_" + side, 14)
	foot.add_child(status)
	mid.add_child(foot)

	# right: the joint editor
	editor = _panel(row, 360)
	var ev := VBoxContainer.new()
	ev.add_theme_constant_override("separation", 4)
	ev.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var ev_scroll := ScrollContainer.new()        # the rows outgrow a short window
	ev_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	editor.add_child(ev_scroll)
	ev_scroll.add_child(ev)
	ev.add_child(Style.label("Joints  (degrees)", 18))
	var drag_help := Style.label("Drag a hand, foot, the head or the belt in the portrait, or a blue ball to turn an elbow / knee or move a shoulder; letting go saves to poses.gd. Dragging the belt keeps the feet planted.", 12, Style.INK_SOFT, 600)
	drag_help.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	drag_help.custom_minimum_size.x = 330
	ev.add_child(drag_help)
	mirror_box = CheckBox.new()
	mirror_box.text = "Mirror left / right"
	mirror_box.toggled.connect(func(on: bool) -> void: mirror = on)
	ev.add_child(mirror_box)
	var grid := GridContainer.new()
	grid.columns = 4
	grid.add_theme_constant_override("h_separation", 4)
	ev.add_child(grid)
	grid.add_child(Control.new())
	for a in AXES:
		grid.add_child(Style.label(a, 12, Style.INK_SOFT, 700))
	for part in PARTS:
		var l := Style.label("pelvis shift" if part == "pelvis_shift" else part, 13, Style.INK, 600)
		if part == "pelvis_shift":
			l.tooltip_text = "Moves the whole body, in metres: forward, up, to the wrestler's right.
The feet stay planted."
			l.mouse_filter = Control.MOUSE_FILTER_STOP
		elif part == "pelvis":
			l.tooltip_text = "Turns the hips, in degrees. The feet stay planted."
			l.mouse_filter = Control.MOUSE_FILTER_STOP
		elif part.begins_with("clavicle"):
			l.tooltip_text = "The collarbone (sumo/girdle.py), in degrees: the shoulder lifted, then brought forward,
about the sternoclavicular point. Range: lift %d..%d, forward %d..%d. The upper arm's angles are in its frame." \
				% [Poses.CLAV_LIFT.x, Poses.CLAV_LIFT.y, Poses.CLAV_FWD.x, Poses.CLAV_FWD.y]
			l.mouse_filter = Control.MOUSE_FILTER_STOP
		l.custom_minimum_size.x = 92
		grid.add_child(l)
		var row_spins: Array = []
		for i in 3:
			var s := SpinBox.new()
			s.min_value = -1 if part == "pelvis_shift" else -180
			s.max_value = 1 if part == "pelvis_shift" else 180
			s.step = 0.001 if part == "pelvis_shift" else 1
			s.custom_minimum_size.x = 82
			s.select_all_on_focus = true
			if part == "pelvis_shift":
				s.tooltip_text = ["forward (m)", "up (m)", "to the wrestler's right (m)"][i]
			elif part.begins_with("clavicle"):
				var lim: Vector2 = [Poses.CLAV_LIFT, Poses.CLAV_FWD, Vector2.ZERO][i]
				s.min_value = lim.x
				s.max_value = lim.y
				s.editable = i < 2
				s.tooltip_text = ["lift (°)", "forward (°)", "(none)"][i]
			var pn: String = part
			s.value_changed.connect(func(v: float) -> void: _on_spin(pn, v))
			grid.add_child(s)
			row_spins.append(s)
		spins[part] = row_spins
	ev.add_child(HSeparator.new())
	var b1 := HBoxContainer.new()
	ev.add_child(b1)
	_button(b1, "Save", _save)
	_button(b1, "Copy", _copy_pose)
	_button(b1, "Revert pose", _revert_pose)
	_button(b1, "Delete", _delete_pose)
	var b2 := HBoxContainer.new()
	ev.add_child(b2)
	name_edit = LineEdit.new()
	name_edit.placeholder_text = "new_pose_name"
	name_edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	name_edit.text_submitted.connect(func(_t: String) -> void: _new_pose())
	b2.add_child(name_edit)
	_button(b2, "New from this", _new_pose)
	var help := Style.label("+flex swings a limb forward, tips the torso / head back.\n+abduct lifts a limb out to its side; leans the torso / head to their right.\n+twist turns a limb outward; turns the torso / head to their left.", 12, Style.INK_SOFT, 600)
	help.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	ev.add_child(help)
	_sync_pickers()


## Light, paper-coloured widgets to match the viewer (Style.theme() only sets fonts).
func _widget_theme() -> Theme:
	var t := Theme.new()
	var flat := func(c: Color, r := 10, pad := Vector2(10, 6)) -> StyleBoxFlat:
		return Style.box(c, r, pad)
	for k in ["Button", "OptionButton"]:
		t.set_stylebox("normal", k, flat.call(Style.GRAY_2))
		t.set_stylebox("hover", k, flat.call(Style.BUTTER))
		t.set_stylebox("pressed", k, flat.call(Style.PEACH))
		t.set_stylebox("focus", k, StyleBoxEmpty.new())
	for k in ["Button", "OptionButton", "CheckBox", "LineEdit", "ItemList"]:
		for c in ["font_color", "font_hover_color", "font_pressed_color", "font_focus_color", "font_hover_pressed_color", "font_selected_color", "font_hovered_color"]:
			t.set_color(c, k, Style.INK)
	t.set_color("font_placeholder_color", "LineEdit", Style.INK_SOFT)
	t.set_color("caret_color", "LineEdit", Style.INK)
	t.set_stylebox("normal", "LineEdit", flat.call(Style.GRAY_1, 8, Vector2(8, 4)))
	t.set_stylebox("focus", "LineEdit", flat.call(Style.BUTTER, 8, Vector2(8, 4)))
	t.set_stylebox("panel", "ItemList", flat.call(Style.GRAY_1, 10, Vector2(6, 6)))
	t.set_stylebox("focus", "ItemList", StyleBoxEmpty.new())
	t.set_stylebox("hovered", "ItemList", flat.call(Style.GRAY_2, 8, Vector2(4, 2)))
	for k in ["selected", "selected_focus"]:
		t.set_stylebox(k, "ItemList", flat.call(Style.BUTTER, 8, Vector2(4, 2)))
	t.set_color("guide_color", "ItemList", Color(0, 0, 0, 0))
	return t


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


func _fill_pose_list() -> void:
	var count := {}
	for id in ids:
		if bodies[id].get("scene", false):
			continue
		var p := _card_pose(id)
		count[p] = count.get(p, 0) + 1
	pose_list.clear()
	for n in Poses.names():
		pose_list.add_item("%s   %d" % [n, count.get(n, 0)])
	_sync_pickers()


func _sync_pickers() -> void:
	if pose_list:
		var i := Poses.names().find(pose)
		if i >= 0 and i < pose_list.item_count:
			pose_list.select(i)
			pose_list.ensure_current_is_visible()
	if wrestler_pick:
		wrestler_pick.select(ids.find(wid))
	if flip_box:
		flip_box.set_pressed_no_signal(not faces_left)


func _titles() -> void:
	var who: String = bodies[wid]["face"]["shikona"]
	var dirty := "   •  unsaved edits" if _dirty() else ""
	match mode:
		"pose":
			var card := _card_pose(wid)
			var note := "  (their card pose)" if card == pose else "  (their card: %s)" % card
			title.text = "%s  ·  %s%s%s" % [who, pose, note, dirty]
		"poses":
			title.text = "%s in every pose%s" % [who, dirty]
		"roster":
			title.text = "The roster in their card poses (as side a_)%s" % dirty


func _status(s: String) -> void:
	status.text = s


# ---------------------------------------------------------------------- loop

func _process(delta: float) -> void:
	if _reframe_in > 0.0:
		_reframe_in -= delta
		# don't rebuild under a spin box the user is still dragging / typing in
		if _reframe_in <= 0.0 and mode == "pose" and not Input.is_mouse_button_pressed(MOUSE_BUTTON_LEFT):
			_show()
		elif _reframe_in <= 0.0:
			_reframe_in = 0.1
	if shot != "" and not announcer.visible and not spectators.visible and not pairs.visible:   # the announcer tab saves its own stills
		_shot_wait -= delta
		if _shot_wait <= 0.0:
			get_viewport().get_texture().get_image().save_png(shot)
			get_tree().quit()


func _unhandled_input(event: InputEvent) -> void:
	if not (event is InputEventKey and event.pressed and not event.echo) or announcer.visible or spectators.visible or pairs.visible:
		return
	var names := Poses.names()
	match event.keycode:
		KEY_UP, KEY_DOWN:
			pose = names[(names.find(pose) + (1 if event.keycode == KEY_DOWN else -1) + names.size()) % names.size()]
			if mode == "roster":
				mode = "pose"
		KEY_LEFT, KEY_RIGHT:
			wid = ids[(ids.find(wid) + (1 if event.keycode == KEY_RIGHT else -1) + ids.size()) % ids.size()]
			if mode == "roster":
				mode = "pose"
		KEY_1:
			mode = "pose"
		KEY_2:
			mode = "poses"
		KEY_3:
			mode = "roster"
		KEY_F:
			faces_left = not faces_left
		KEY_HOME:
			_orbit = Vector2.ZERO
			_zoom = 1.0
			_pan = Vector2.ZERO
			_apply_orbit()
			get_viewport().set_input_as_handled()
			return
		KEY_S:
			if event.ctrl_pressed:
				_save()
			return
		_:
			return
	_sync_pickers()
	_show()
	get_viewport().set_input_as_handled()
