extends Control
## The pose library's announcer tab: the announcer's poses (announcer_poses.gd)
## on a kinematic announcer (announcer_figure.gd), with an editor.
##
##   godot --path godot_viewer res://pose_library.tscn -- --mode=announcer [--pose=NAME] [--view=front|side|three_quarter|back]
##   godot --path godot_viewer res://pose_library.tscn -- --mode=announcer_sheet [--view=both|front|side|three_quarter] [--only=a,b]
## Add --shot=F:\abs\out.png to save a still and quit: the window in the pose
## view, the whole contact sheet (every pose, labelled) in the sheet view.
##
## Pose view: drag the balls: hands, elbows, head, hips, knees, feet (ankle),
## toes, and the look ball in front of the face (poses with a look). Bone lengths
## hold: a hand or foot drag bends its arm / leg by two-bone IK, an elbow or
## knee swings round the line to its hand / ankle, the head tips the whole
## torso about the hips (arms riding along, feet planted), the hips move the
## torso with the feet planted, a toe turns its foot. "Upper only" poses keep
## stand's hips and legs, so their head only tips forward / back and the lower
## balls are hidden. Letting go keeps the edit in memory; Save (Ctrl+S) rewrites
## the POSES block of announcer_poses.gd (only the points off "stand" are written).
##
## Keys: ↑ ↓ pose | 1 pose view, 2 sheet | Ctrl+S save | Ctrl+Z undo | M mirror
## | Home reset view. Right-drag turns the camera, the wheel zooms.

signal back                # to the wrestlers' tabs

const Style = preload("res://style.gd")
const Rig = preload("res://announcer_rig.gd")
const Figure = preload("res://announcer_figure.gd")
const GyojiDress = preload("res://gyoji_dress.gd")

const HINT := Color(0.66, 0.79, 1.0, 0.55)
const LOOK_HINT := Color(0.62, 0.92, 0.72, 0.7)
const HOVER := Color("ffd23f")
const TARGET := Vector3(0, 0.92, 0)             # what the camera turns about (the announcer's)
const VIEWS := {"front": Vector2(0, 0.08), "three_quarter": Vector2(0.65, 0.12), "side": Vector2(PI / 2, 0.08),
	"back": Vector2(PI, 0.08)}
const SHEET_PX := Vector2i(150, 210)
const LOOK_LEN := 0.32                          # m from the head to the look ball
const LOWER := ["hips", "knee_l", "knee_r", "foot_l", "foot_r", "toe_l", "toe_r"]

## Which poses: the announcer's by default; the spectators' tab (pose_library.gd)
## sets these before adding it (spectator_poses.gd on spectator.gd, lower down).
var poses_path := "res://announcer_poses.gd"
var title_text := "Announcer poses"
var figure_script: Script = Figure
var target := TARGET
var dist0 := 4.8

var all := {}              # name -> {"tags", "upper_only", "look", "p"}, the live edits
var saved_text := ""
var pose := "stand"
var view := "pose"         # "pose" | "sheet"
var cam_view := "three_quarter"
var sheet_view := "both"
var only: Array = []
var shot := ""
var _shot_wait := 1.5

var _undo: Array = []      # [name, entry copy]
var _list: ItemList
var _filter: LineEdit
var _names: Array = []     # the list's names, filtered
var _stage: Control
var _title: Label
var _status: Label
var _side: Control         # the right-hand editor panel
var _name_edit: LineEdit
var _tags_edit: LineEdit
var _upper_box: CheckBox
var _look_box: CheckBox
var _err_label: Label
var _loading := false

var _vpc: SubViewportContainer
var _vp: SubViewport
var _cam: Camera3D
var _fig: Node3D
var _handles := {}         # kind -> [MeshInstance3D, StandardMaterial3D]
var _orbit := Vector2.ZERO
var _dist := 4.8
var _hover := ""
var _drag := {}
var _sheet_vp: SubViewport
var _sheet_cells: Array = []   # [Rect2, name] in sheet px


func _ready() -> void:
	set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--pose="):
			pose = arg.substr(7)
		elif arg.begins_with("--view="):
			var v := arg.substr(7)
			if VIEWS.has(v):
				cam_view = v
			if v in ["both", "front", "side", "three_quarter"]:
				sheet_view = v
		elif arg.begins_with("--only="):
			only = Array(arg.substr(7).split(","))
	_dist = dist0
	_reload()
	_orbit = VIEWS[cam_view]
	_build_ui()


func _reload() -> void:
	all = Rig.load_all(Rig.read_file(poses_path))
	if all.is_empty():
		all = {"stand": {"tags": ["base"], "upper_only": false, "look": null, "p": Rig.start()}}
	saved_text = Rig.poses_text(all)
	if not all.has(pose):
		pose = "stand"


## Show the tab in `v` ("pose" / "sheet"); with `still` the path to save a still to.
func open(v: String, still := "") -> void:
	view = v
	shot = still
	visible = true
	_show()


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

	var left := _panel(row, 250)
	var lv := VBoxContainer.new()
	lv.add_theme_constant_override("separation", 8)
	left.add_child(lv)
	lv.add_child(Style.label(title_text, 22))
	var views := HBoxContainer.new()
	lv.add_child(views)
	_button(views, "Pose", func() -> void:
		view = "pose"
		_show())
	_button(views, "All poses", func() -> void:
		view = "sheet"
		_show())
	_button(views, "Wrestlers", func() -> void: back.emit())
	_filter = LineEdit.new()
	_filter.placeholder_text = "filter: name or tag"
	_filter.text_changed.connect(func(_t: String) -> void: _fill_list())
	lv.add_child(_filter)
	_list = ItemList.new()
	_list.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_list.item_selected.connect(func(i: int) -> void:
		pose = _names[i]
		view = "pose"
		_show())
	lv.add_child(_list)
	lv.add_child(Style.label("↑ ↓ pose  ·  1 pose  ·  2 all\nCtrl+S save  ·  Ctrl+Z undo\nM mirror  ·  right-drag turn\nwheel zoom  ·  Home reset view", 12, Style.INK_SOFT, 600))

	var mid := VBoxContainer.new()
	mid.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	mid.add_theme_constant_override("separation", 6)
	row.add_child(mid)
	var head := MarginContainer.new()
	for s in ["left", "right", "top"]:
		head.add_theme_constant_override("margin_" + s, 14)
	mid.add_child(head)
	_title = Style.label("", 18)
	_title.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	head.add_child(_title)
	_stage = Control.new()
	_stage.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_stage.clip_contents = true
	mid.add_child(_stage)
	_status = Style.label("", 13, Style.INK_SOFT, 600)
	var foot := MarginContainer.new()
	for s in ["left", "bottom"]:
		foot.add_theme_constant_override("margin_" + s, 14)
	foot.add_child(_status)
	mid.add_child(foot)

	_side = _panel(row, 330)
	var ev := VBoxContainer.new()
	ev.add_theme_constant_override("separation", 6)
	_side.add_child(ev)
	ev.add_child(Style.label("Pose", 18))
	var help := Style.label("Drag the blue balls: hands, elbows, head, hips, knees, feet, toes; the green one is where the head looks. Bones keep their lengths.", 12, Style.INK_SOFT, 600)
	help.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	help.custom_minimum_size.x = 300
	ev.add_child(help)
	ev.add_child(Style.label("Name", 13, Style.INK_SOFT, 700))
	var nrow := HBoxContainer.new()
	ev.add_child(nrow)
	_name_edit = LineEdit.new()
	_name_edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_name_edit.placeholder_text = "snake_case_name"
	nrow.add_child(_name_edit)
	_button(nrow, "Rename", _rename)
	_button(nrow, "New", _new_pose)
	ev.add_child(Style.label("Tags  (comma separated)", 13, Style.INK_SOFT, 700))
	_tags_edit = LineEdit.new()
	_tags_edit.placeholder_text = "normal, point, emotion:joy"
	_tags_edit.text_changed.connect(func(t: String) -> void:
		if _loading:
			return
		var tags: Array = []
		for s in t.split(","):
			if s.strip_edges() != "":
				tags.append(s.strip_edges())
		all[pose]["tags"] = tags
		_titles())
	_tags_edit.text_submitted.connect(func(_t: String) -> void: _fill_list())
	ev.add_child(_tags_edit)
	_upper_box = CheckBox.new()
	_upper_box.text = "Upper only (hips and legs stay stand's)"
	_upper_box.toggled.connect(_on_upper)
	ev.add_child(_upper_box)
	_look_box = CheckBox.new()
	_look_box.text = "Look (head faces the green ball)"
	_look_box.toggled.connect(_on_look)
	ev.add_child(_look_box)
	ev.add_child(HSeparator.new())
	var b1 := HBoxContainer.new()
	ev.add_child(b1)
	_button(b1, "Save", _save)
	_button(b1, "Revert pose", _revert)
	_button(b1, "Delete", _delete)
	var b2 := HBoxContainer.new()
	ev.add_child(b2)
	_button(b2, "Mirror (M)", _mirror)
	_button(b2, "Undo", _undo_last)
	_button(b2, "From stand", func() -> void:
		_push_undo()
		all[pose]["p"] = all["stand"]["p"].duplicate()
		_after_edit())
	ev.add_child(Style.label("View", 13, Style.INK_SOFT, 700))
	var b3 := HBoxContainer.new()
	ev.add_child(b3)
	for v in [["front", "Front"], ["three_quarter", "3/4"], ["side", "Side"], ["back", "Back"]]:
		var k: String = v[0]
		_button(b3, v[1], func() -> void:
			cam_view = k
			_orbit = VIEWS[k]
			_apply_cam())
	_err_label = Style.label("", 12, Style.INK_SOFT, 600)
	_err_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_err_label.custom_minimum_size.x = 300
	ev.add_child(_err_label)
	_fill_list()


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


func _fill_list() -> void:
	var f := _filter.text.strip_edges().to_lower() if _filter else ""
	_names.clear()
	_list.clear()
	for n in all:
		var tags: Array = all[n]["tags"]
		if f != "" and not (f in n or tags.any(func(t): return f in str(t).to_lower())):
			continue
		_names.append(n)
		_list.add_item(n)
		_list.set_item_tooltip(_list.item_count - 1, ", ".join(tags))
	_sync_list()


func _sync_list() -> void:
	var i := _names.find(pose)
	if i >= 0:
		_list.select(i)
		_list.ensure_current_is_visible()
	else:
		_list.deselect_all()


func _titles() -> void:
	var dirty := "   •  unsaved edits" if Rig.poses_text(all) != saved_text else ""
	if view == "sheet":
		_title.text = "Every announcer pose (%d)%s" % [all.size() if only.is_empty() else only.size(), dirty]
	else:
		var e: Dictionary = all[pose]
		_title.text = "%s  ·  %s%s" % [pose, ", ".join(e["tags"]), dirty]


func _say(s: String) -> void:
	_status.text = s


# ---------------------------------------------------------------------- views

func _clear_stage() -> void:
	for c in _stage.get_children():
		c.queue_free()
	_vpc = null
	_vp = null
	_cam = null
	_fig = null
	_handles = {}
	_hover = ""
	_drag = {}
	_sheet_vp = null


func _show() -> void:
	_clear_stage()
	_side.visible = view == "pose"
	if view == "sheet":
		_show_sheet()
	else:
		view = "pose"
		_show_pose()
	_sync_list()
	_titles()


## A 3D world: environment, sun, a clay disc, the figure.
func _world(vp: SubViewport, hatch := 1.0) -> Node3D:
	vp.own_world_3d = true
	vp.transparent_bg = true
	vp.msaa_3d = Viewport.MSAA_4X
	var env := WorldEnvironment.new()
	env.environment = Style.environment(true)
	vp.add_child(env)
	var sun := Style.sun(-40.0, 25.0)
	sun.shadow_opacity = 0.4
	vp.add_child(sun)
	var disc := MeshInstance3D.new()
	var cyl := CylinderMesh.new()
	cyl.top_radius = 1.3
	cyl.bottom_radius = 1.3
	cyl.height = 0.02
	cyl.radial_segments = 64
	disc.mesh = cyl
	disc.material_override = Style.toon(Color("e9dcc4"), 0.0)
	if hatch != 1.0:
		disc.set_instance_shader_parameter("hatch_px", hatch)
	disc.position = Vector3(0, -0.01, 0)
	disc.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	vp.add_child(disc)
	var fig: Node3D = figure_script.new()
	fig.hatch_px = hatch
	vp.add_child(fig)
	return fig


func _show_pose() -> void:
	_vpc = SubViewportContainer.new()
	_vpc.stretch = true
	_vpc.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	_vpc.mouse_filter = Control.MOUSE_FILTER_STOP
	_vpc.gui_input.connect(_on_input)
	_stage.add_child(_vpc)
	_vp = SubViewport.new()
	_vpc.add_child(_vp)
	_fig = _world(_vp)
	_cam = Camera3D.new()
	_cam.fov = 30.0
	_vp.add_child(_cam)
	_apply_cam()
	for kind in ["hand_l", "hand_r", "elbow_l", "elbow_r", "head", "hips", "knee_l", "knee_r", "foot_l", "foot_r",
			"toe_l", "toe_r", "look"]:
		var r := 0.07 if kind in ["hips", "head"] else (0.035 if kind.begins_with("toe") else 0.05)
		var mat := StandardMaterial3D.new()
		mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		mat.no_depth_test = true
		mat.render_priority = 10
		mat.albedo_color = LOOK_HINT if kind == "look" else HINT
		var mi := MeshInstance3D.new()
		var ball := SphereMesh.new()
		ball.radius = r
		ball.height = 2.0 * r
		mi.mesh = ball
		mi.material_override = mat
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		_vp.add_child(mi)
		_handles[kind] = [mi, mat]
	_load_side()
	_refresh()


func _apply_cam() -> void:
	if _cam == null:
		return
	var b := Basis(Vector3.UP, _orbit.x) * Basis(Vector3.RIGHT, -_orbit.y)
	_cam.transform = Transform3D(b, target + b * Vector3(0, 0, _dist))


## A "gyoji" pose holds the gunbai as the picture banzuke draws it (GyojiDress.hold_gunbai),
## in the colours of the gyoji the banzuke gives that pose (GyojiDress.BANZUKE_POSES).
func _gunbai(fig: Node3D, name: String, e: Dictionary) -> void:
	var g: Node3D = fig.get_node_or_null("Gunbai")
	if not "gyoji" in e["tags"]:
		if g != null:
			g.visible = false
		return
	if g != null and g.get_meta("for", "") != name:    # another gyoji's colours
		fig.remove_child(g)
		g.queue_free()
		g = null
	if g == null:
		var i := GyojiDress.BANZUKE_POSES.find(name)
		var top := GyojiDress.top(4)
		g = GyojiDress.posed_gunbai(GyojiDress.look(top[i]) if i >= 0 and i < top.size() else {})
		g.name = "Gunbai"
		g.set_meta("for", name)
		fig.add_child(g)
	g.visible = true
	GyojiDress.hold_gunbai(g, e["p"], name)


## Put the figure and the handles where the pose says.
func _refresh() -> void:
	if _fig == null:
		return
	var e: Dictionary = all[pose]
	var p: PackedVector3Array = e["p"]
	_fig.set_pose(p, e["look"], "desk" in e["tags"])
	_gunbai(_fig, pose, e)
	for kind in _handles:
		var mi: MeshInstance3D = _handles[kind][0]
		mi.position = _handle_at(kind, p, e)
		mi.visible = not (e["upper_only"] and kind in LOWER) and not (kind == "look" and e["look"] == null)
	var w: Array = Rig.worst(p)
	_err_label.text = "Worst link: %.2f%% off (%s); at most %d%% is allowed." % [w[0] * 100.0, w[1], int(Rig.TOLERANCE * 100)]


func _handle_at(kind: String, p: PackedVector3Array, e: Dictionary) -> Vector3:
	match kind:
		"hand_l": return p[Rig.HAND_L]
		"hand_r": return p[Rig.HAND_R]
		"elbow_l": return p[Rig.ELB_L]
		"elbow_r": return p[Rig.ELB_R]
		"head": return p[Rig.HEAD]
		"hips": return Rig.hips_mid(p)
		"knee_l": return p[Rig.KNEE_L]
		"knee_r": return p[Rig.KNEE_R]
		"foot_l": return p[Rig.ANKLE_L]
		"foot_r": return p[Rig.ANKLE_R]
		"toe_l": return p[Rig.TOE_L]
		"toe_r": return p[Rig.TOE_R]
		"look":
			var l = e["look"]
			return p[Rig.HEAD] + ((l as Vector3).normalized() * LOOK_LEN if l != null else Vector3.ZERO)
	return Vector3.ZERO


func _load_side() -> void:
	var e: Dictionary = all[pose]
	_loading = true
	_name_edit.text = pose
	_tags_edit.text = ", ".join(e["tags"])
	_upper_box.set_pressed_no_signal(e["upper_only"])
	_upper_box.disabled = pose == "stand"
	_look_box.set_pressed_no_signal(e["look"] != null)
	_loading = false


# ---------------------------------------------------------------------- the sheet

## Every pose (or --only's) in a grid, labelled: front and side each with
## "both". Drawn into one SubViewport, so a still holds the whole sheet.
func _show_sheet() -> void:
	var names: Array = []
	for n in all:
		if only.is_empty() or n in only:
			names.append(n)
	var views: Array = ["front", "side"] if sheet_view == "both" else [sheet_view]
	var cell := Vector2i(SHEET_PX.x * views.size() + 4, SHEET_PX.y + 38)
	var cols := maxi(1, int(maxf(_stage.size.x, 1500.0) / (cell.x + 10)))
	if shot != "":
		cols = maxi(1, int(ceil(sqrt(names.size() * 1.6 * cell.y / cell.x))))
	var rows := int(ceil(names.size() / float(cols)))
	_sheet_vp = SubViewport.new()
	_sheet_vp.size = Vector2i(cols * (cell.x + 10) + 10, rows * (cell.y + 10) + 10)
	_sheet_vp.transparent_bg = false
	_sheet_vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	var scroll := ScrollContainer.new()
	scroll.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	_stage.add_child(scroll)
	var tex := TextureRect.new()
	tex.texture = _sheet_vp.get_texture()
	tex.mouse_filter = Control.MOUSE_FILTER_STOP
	tex.gui_input.connect(_on_sheet_input)
	scroll.add_child(tex)
	tex.add_child(_sheet_vp)
	var bg := ColorRect.new()
	bg.color = Style.GRAY_1
	bg.size = _sheet_vp.size
	_sheet_vp.add_child(bg)
	_sheet_cells.clear()
	for k in names.size():
		var n: String = names[k]
		var at := Vector2(10 + (k % cols) * (cell.x + 10), 10 + (k / cols) * (cell.y + 10))
		_sheet_cells.append([Rect2(at, cell), n])
		var card := Panel.new()
		card.position = at
		card.size = cell
		card.add_theme_stylebox_override("panel", Style.box(Style.PAPER, 10, Vector2(4, 4)))
		_sheet_vp.add_child(card)
		var e: Dictionary = all[n]
		for i in views.size():
			var vp := SubViewport.new()
			vp.size = SHEET_PX
			vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
			card.add_child(vp)
			var fig: Node3D = _world(vp)
			fig.set_pose(e["p"], e["look"], "desk" in e["tags"])
			_gunbai(fig, n, e)
			var cam := Camera3D.new()
			cam.projection = Camera3D.PROJECTION_ORTHOGONAL
			cam.size = 2.2
			var o: Vector2 = VIEWS[views[i]]
			var b := Basis(Vector3.UP, o.x) * Basis(Vector3.RIGHT, -0.05)
			cam.transform = Transform3D(b, Vector3(0, 1.0, 0) + b * Vector3(0, 0, 6))
			vp.add_child(cam)
			var img := TextureRect.new()
			img.texture = vp.get_texture()
			img.position = Vector2(2 + i * SHEET_PX.x, 2)
			card.add_child(img)
		var l := Style.label(n, 13, Style.INK, 700)
		l.position = Vector2(6, SHEET_PX.y + 1)
		card.add_child(l)
		var t := Style.label(", ".join(e["tags"].filter(func(x): return not (x in ["normal", "exotic"]))), 10, Style.INK_SOFT, 600)
		t.position = Vector2(6, SHEET_PX.y + 19)
		t.size = Vector2(cell.x - 10, 16)
		t.clip_text = true
		card.add_child(t)
		if e["upper_only"]:
			var u := Style.label("upper", 10, Style.INK_SOFT, 700)
			u.position = Vector2(cell.x - 40, SHEET_PX.y + 3)
			card.add_child(u)
	_say("%d poses; click one to edit it" % names.size())


func _on_sheet_input(ev: InputEvent) -> void:
	if ev is InputEventMouseButton and ev.pressed and ev.button_index == MOUSE_BUTTON_LEFT:
		for c in _sheet_cells:
			if (c[0] as Rect2).has_point(ev.position):
				pose = c[1]
				view = "pose"
				_show()
				return


# ---------------------------------------------------------------------- dragging

func _on_input(ev: InputEvent) -> void:
	if _cam == null or not ev is InputEventMouse:
		return
	var px: Vector2 = ev.position
	if ev is InputEventMouseButton and ev.pressed and ev.button_index in [MOUSE_BUTTON_WHEEL_UP, MOUSE_BUTTON_WHEEL_DOWN]:
		_dist = clampf(_dist * (0.9 if ev.button_index == MOUSE_BUTTON_WHEEL_UP else 1.0 / 0.9), 1.0, 8.0)
		_apply_cam()
		return
	if ev is InputEventMouseMotion and ev.button_mask & MOUSE_BUTTON_MASK_RIGHT and _drag.is_empty():
		_orbit.x -= ev.relative.x * 0.01
		_orbit.y = clampf(_orbit.y - ev.relative.y * 0.01, -1.3, 1.3)
		_apply_cam()
		return
	if ev is InputEventMouseButton and ev.button_index == MOUSE_BUTTON_LEFT:
		if ev.pressed and _hover != "":
			_drag_start(_hover, px)
		elif not ev.pressed and not _drag.is_empty():
			_drag_end()
			_set_hover(_pick(px))
	elif ev is InputEventMouseMotion:
		if not _drag.is_empty():
			_drag_to(px)
		else:
			_set_hover(_pick(px))


func _pick(px: Vector2) -> String:
	var best := ""
	var best_d := 18.0
	for kind in _handles:
		var mi: MeshInstance3D = _handles[kind][0]
		if not mi.visible or _cam.is_position_behind(mi.position):
			continue
		var d := _cam.unproject_position(mi.position).distance_to(px)
		if d < best_d:
			best = kind
			best_d = d
	return best


func _set_hover(kind: String) -> void:
	if kind == _hover:
		return
	if _handles.has(_hover):
		(_handles[_hover][1] as StandardMaterial3D).albedo_color = LOOK_HINT if _hover == "look" else HINT
	_hover = kind
	if _handles.has(kind):
		(_handles[kind][1] as StandardMaterial3D).albedo_color = Color(HOVER, 0.9)
	_vpc.mouse_default_cursor_shape = Control.CURSOR_POINTING_HAND if kind != "" else Control.CURSOR_ARROW


func _on_plane(px: Vector2) -> Vector3:
	var hit = Plane(_drag["normal"], _drag["point"]).intersects_ray(_cam.project_ray_origin(px), _cam.project_ray_normal(px))
	return hit if hit != null else _drag["point"]


func _drag_start(kind: String, px: Vector2) -> void:
	_push_undo()
	var at: Vector3 = (_handles[kind][0] as Node3D).position
	var e: Dictionary = all[pose]
	_drag = {"kind": kind, "normal": _cam.global_basis.z, "point": at, "p": (e["p"] as PackedVector3Array).duplicate()}
	_drag["grab"] = _on_plane(px)


func _drag_to(px: Vector2) -> void:
	var tgt: Vector3 = (_drag["point"] as Vector3) + _on_plane(px) - (_drag["grab"] as Vector3)
	var kind: String = _drag["kind"]
	var e: Dictionary = all[pose]
	var p: PackedVector3Array = (_drag["p"] as PackedVector3Array).duplicate()
	var s := "_l" if kind.ends_with("_l") else "_r"
	var c_arm: Array = Rig.ARMS[s]
	var c_leg: Array = Rig.LEGS[s]
	if kind.begins_with("hand"):
		Rig.arm(p, s, tgt)
	elif kind.begins_with("elbow"):
		Rig.ik(p, c_arm, p[c_arm[2]], Vector3.ZERO, tgt)
	elif kind.begins_with("foot"):
		Rig.leg(p, s, tgt)
	elif kind.begins_with("knee"):
		Rig.leg(p, s, p[c_leg[2]], tgt)
	elif kind.begins_with("toe"):
		Rig.aim_foot(p, s, tgt)
	elif kind == "hips":
		var ankles := [p[Rig.ANKLE_L], p[Rig.ANKLE_R]]
		Rig.move_upper(p, Transform3D(Basis(), tgt - (_drag["point"] as Vector3)))
		Rig.leg(p, "_l", ankles[0])
		Rig.leg(p, "_r", ankles[1])
	elif kind == "head":
		var hips := Rig.hips_mid(p)
		var from: Vector3 = p[Rig.HEAD] - hips
		var to := tgt - hips
		var b := Basis.IDENTITY
		if e["upper_only"]:
			# only about the line through the hips, which keeps them put
			var axis := (p[Rig.HIP_L] - p[Rig.HIP_R]).normalized()
			var f := from - axis * from.dot(axis)
			var t := to - axis * to.dot(axis)
			if f.length() > 1e-4 and t.length() > 1e-4:
				b = Basis(axis, f.signed_angle_to(t, axis))
		else:
			b = Basis(_arc(from, to))
		var ankles := [p[Rig.ANKLE_L], p[Rig.ANKLE_R]]
		Rig.move_upper(p, Transform3D(b, hips) * Transform3D(Basis(), -hips))
		if not e["upper_only"]:
			Rig.leg(p, "_l", ankles[0])
			Rig.leg(p, "_r", ankles[1])
	elif kind == "look":
		var d := tgt - p[Rig.HEAD]
		if d.length() > 1e-3:
			e["look"] = d.normalized()
	e["p"] = p
	_refresh()


func _drag_end() -> void:
	var e: Dictionary = all[pose]
	e["p"] = Rig.rounded(e["p"])
	if e["look"] != null:
		e["look"] = ((e["look"] as Vector3) * 100.0).round() / 100.0
	_drag = {}
	_after_edit()


static func _arc(from: Vector3, to: Vector3) -> Quaternion:
	var a := from.normalized()
	var b := to.normalized()
	var axis := a.cross(b)
	if axis.length() < 1e-6:
		return Quaternion.IDENTITY
	return Quaternion(axis.normalized(), a.angle_to(b))


# ---------------------------------------------------------------------- edits

func _after_edit() -> void:
	if pose == "stand":
		_rebase_upper_only()
	_refresh()
	_titles()


## Stand's hips and legs on `p`, its torso and arms moved rigidly to fit them.
func _fit_to_stand(p: PackedVector3Array) -> void:
	var st: PackedVector3Array = all["stand"]["p"]
	var h0 := Rig.hips_mid(p)
	var q := _arc(p[Rig.HIP_L] - p[Rig.HIP_R], st[Rig.HIP_L] - st[Rig.HIP_R])
	Rig.move_upper(p, Transform3D(Basis(q), Rig.hips_mid(st)) * Transform3D(Basis(), -h0))
	for i in Rig.N:
		if not i in Rig.UPPER:
			p[i] = st[i]


## After stand changes, upper-only poses follow its hips and legs.
func _rebase_upper_only() -> void:
	for n in all:
		if n != "stand" and all[n]["upper_only"]:
			_fit_to_stand(all[n]["p"])


func _on_upper(on: bool) -> void:
	if _loading or pose == "stand":
		return
	_push_undo()
	all[pose]["upper_only"] = on
	if on:
		_fit_to_stand(all[pose]["p"])
		all[pose]["p"] = Rig.rounded(all[pose]["p"])
	_after_edit()


func _on_look(on: bool) -> void:
	if _loading:
		return
	_push_undo()
	all[pose]["look"] = Vector3(0, 0, 1) if on else null
	_after_edit()


func _push_undo() -> void:
	var e: Dictionary = all[pose]
	_undo.append([pose, {"tags": e["tags"].duplicate(), "upper_only": e["upper_only"], "look": e["look"],
		"p": (e["p"] as PackedVector3Array).duplicate()}])
	if _undo.size() > 100:
		_undo.pop_front()


func _undo_last() -> void:
	while not _undo.is_empty():
		var u: Array = _undo.pop_back()
		if all.has(u[0]):
			var same: bool = u[0] == pose and view == "pose" and _fig != null
			pose = u[0]
			all[pose] = u[1]
			if pose == "stand":
				_rebase_upper_only()
			if same:
				_load_side()
				_refresh()
				_titles()
			else:
				_show()
			_say("undone")
			return
	_say("nothing to undo")


func _mirror() -> void:
	_push_undo()
	var e: Dictionary = all[pose]
	e["p"] = Rig.mirrored(e["p"])
	if e["look"] != null:
		e["look"] = Rig.mirror_v(e["look"])
	_after_edit()
	_say("mirrored %s (left and right swapped)" % pose)


func _clean_name(s: String) -> String:
	return s.strip_edges().to_snake_case().replace(" ", "_").replace("-", "_")


func _new_pose() -> void:
	var n := _clean_name(_name_edit.text)
	if n == "" or all.has(n):
		_say("type a name not already taken, then New")
		return
	var e: Dictionary = all[pose]
	all[n] = {"tags": e["tags"].duplicate(), "upper_only": e["upper_only"], "look": e["look"],
		"p": (e["p"] as PackedVector3Array).duplicate()}
	if n == "stand":
		return
	pose = n
	_fill_list()
	_show()
	_say("new pose %s (a copy) — not saved yet" % n)


func _rename() -> void:
	var n := _clean_name(_name_edit.text)
	if pose == "stand":
		_say("stand is the base pose; it keeps its name")
		return
	if n == "" or all.has(n):
		_say("type a name not already taken, then Rename")
		return
	var out := {}
	for k in all:
		out[n if k == pose else k] = all[k]
	all = out
	_say("renamed %s to %s — not saved yet" % [pose, n])
	pose = n
	_fill_list()
	_titles()


func _delete() -> void:
	if pose == "stand":
		_say("stand is the base pose; it can't go")
		return
	var i := all.keys().find(pose)
	all.erase(pose)
	pose = all.keys()[clampi(i, 0, all.size() - 1)]
	_fill_list()
	_show()
	_say("deleted — Save to make it stick")


func _revert() -> void:
	var src := Rig.load_all(Rig.read_file(poses_path))
	if src.has(pose):
		_push_undo()
		all[pose] = src[pose]
		_show()
		_say("reverted %s to the saved version" % pose)
	else:
		_say("%s isn't saved yet" % pose)


func _save() -> void:
	var bad: Array = []
	for n in all:
		var w: Array = Rig.worst(all[n]["p"])
		if w[0] > Rig.TOLERANCE:
			bad.append("%s (%s %.1f%%)" % [n, w[1], w[0] * 100.0])
	if not bad.is_empty():
		_say("not saved: links off in " + ", ".join(bad))
		return
	var err := Rig.save(all, poses_path)
	if err != "":
		_say(err)
		return
	saved_text = Rig.poses_text(all)
	_titles()
	_say("saved %d poses to %s" % [all.size(), poses_path.get_file()])


# ---------------------------------------------------------------------- loop

func _process(delta: float) -> void:
	if shot == "" or not visible:
		return
	_shot_wait -= delta
	if _shot_wait > 0.0:
		return
	var img: Image = (_sheet_vp.get_texture().get_image() if view == "sheet" and _sheet_vp
		else get_viewport().get_texture().get_image())
	img.save_png(shot)
	get_tree().quit()


func _unhandled_input(event: InputEvent) -> void:
	if not visible or not (event is InputEventKey and event.pressed and not event.echo):
		return
	if get_viewport().gui_get_focus_owner() is LineEdit:
		return
	match event.keycode:
		KEY_UP, KEY_DOWN:
			if _names.is_empty():
				return
			var i := _names.find(pose)
			pose = _names[(i + (1 if event.keycode == KEY_DOWN else -1) + _names.size()) % _names.size()]
			view = "pose"
			_show()
		KEY_1:
			view = "pose"
			_show()
		KEY_2:
			view = "sheet"
			_show()
		KEY_S:
			if event.ctrl_pressed:
				_save()
		KEY_Z:
			if event.ctrl_pressed:
				_undo_last()
		KEY_M:
			if view == "pose":
				_mirror()
		KEY_HOME:
			_orbit = VIEWS[cam_view]
			_dist = dist0
			_apply_cam()
		_:
			return
	get_viewport().set_input_as_handled()
