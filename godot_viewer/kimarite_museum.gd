extends Node3D
## The kimarite museum: two posed wrestlers on the dohyo, frozen in the finish
## of any of the 82 kimarite (and the 5 non-technique wins).
##
##   godot --path godot_viewer res://kimarite_museum.tscn -- [--pair=ID,ID] [--kimarite=ID]
##
## The left panel lists every kimarite by category; click one and the pair
## blend into its pose, its name goes up over them as in a real bout, and the
## right panel describes it. Names and descriptions are data/kimarite.json; the
## poses are kimarite_poses.gd; the bodies are the roster's, exported by
## scripts/museum_bodies.py into data/museum_bodies.json.
##
## The winner is always the left-hand wrestler at the start (prefix "a_").
##
## `--no-clear` leaves the arms as the poses set them (posed_wrestler.gd clear() swings them out of
## the bodies they cut into, 2026-12-27: the new body's deeper belly had swallowed ~45 poses' arms), to
## compare; `--clear-log` prints each arm's turn and its cut before / after.
##
## Controls: drag orbit | wheel zoom | ↑ ↓ previous / next kimarite | N new pair
## Stills: `-- --kimarite=ID --shot=/abs/out.png` saves one frame and quits;
## `-- --sheet=/abs/dir [--only=ID,ID]` saves ID.png for every kimarite.
## `-- --masks[=/abs/dir] [--only=ID,ID]` bakes the kimarite deck's card art (deck_masks.gd).
## `-- --audit=/abs/out.json [--only=ID,ID] [--pair=ID,ID] [--bodies=/abs/museum_bodies.json]` poses each kimarite and writes every
## drawn geom's world transform and mesh, and each reach's target and where the limb ended, then
## quits: `scripts\museum_audit.py` reads it (limbs short of their targets, bodies cutting into
## each other), for checking the poses after a body change.

const Style = preload("res://style.gd")
const DohyoScene = preload("res://dohyo.tscn")
const DohyoShape = preload("res://dohyo_shape.gd")
const Posed = preload("res://posed_wrestler.gd")
const KPoses = preload("res://kimarite_poses.gd")
const CameraCollide = preload("res://camera_collide.gd")
const DeckMasks = preload("res://deck_masks.gd")

const BLEND := 0.55          # s to move between poses
const LIST_W := 330.0
const INFO_W := 360.0
const LABEL_SIZE := 96
const LABEL_PIXEL := 0.004

var catalogue: Array = []     # kimarite.json "kimarite"
var categories: Array = []
var bodies := {}              # wrestler id -> museum_bodies.json entry
var pair: Array = []          # [winner id, loser id]
var W: Node3D                 # posed_wrestler.gd
var L: Node3D
var current := -1
var buttons: Array = []

var _from := {}
var _to := {}
var _k := 1.0

var cam: Camera3D
var cam_yaw := 0.0
var cam_pitch := -0.32
var cam_dist := 5.2
var cam_target := Vector3(0, 0.8, 0)
var _aim := Vector3(0, 0.8, 0)
var _aim_yaw := 0.0

var name_label: Label3D
var kanji_label: Label3D
var info_title: Label
var info_kanji: Label
var info_english: Label
var info_meta: Label
var info_desc: Label
var info_badge: PanelContainer
var pair_label: Label

var shot := {}
var ui: CanvasLayer
var sheet_side := false      # sheet: the second shot of this pose, from the side
var sheet_dir := ""
var sheet_queue: Array = []
var audit_path := ""
var masks_dir = null         # --masks[=DIR]: bake the kimarite deck's card art (deck_masks.gd)
var mask_size := Vector2i.ZERO
var ground: Node3D
var rng := RandomNumberGenerator.new()


func _ready() -> void:
	get_tree().root.theme = Style.theme()
	var kim = _read_json("../data/kimarite.json")
	catalogue = kim["kimarite"]
	categories = kim["categories"]
	var bodies_file := "../data/museum_bodies.json"
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--bodies="):     # another export (an older body, to compare)
			bodies_file = arg.substr(9)
	bodies = _read_json(bodies_file)["wrestlers"]
	_build_environment()
	ground = DohyoScene.instantiate()
	add_child(ground)
	ground.setup(DohyoShape.value("ring_radius"))
	_build_labels()
	_build_ui()

	var start := "yorikiri"
	var want_pair := ""
	rng.randomize()
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--pair="):
			want_pair = arg.substr(7)
		elif arg.begins_with("--kimarite="):
			start = arg.substr(11)
		elif arg.begins_with("--shot="):
			shot["path"] = arg.substr(7)
		elif arg.begins_with("--sheet="):
			sheet_dir = arg.substr(8)
		elif arg.begins_with("--audit="):
			audit_path = arg.substr(8)
		elif arg == "--masks" or arg.begins_with("--masks="):
			masks_dir = arg.substr(8) if arg.length() > 8 else ""
		elif arg.begins_with("--mask-size="):
			var wh := arg.substr(12).split("x")
			mask_size = Vector2i(int(wh[0]), int(wh[1]))
		elif arg.begins_with("--only="):
			sheet_queue = Array(arg.substr(7).split(","))
		elif arg.begins_with("--seed="):
			rng.seed = int(arg.substr(7))
	var ids := bodies.keys()
	ids.sort()
	if want_pair != "":
		pair = Array(want_pair.split(","))
	elif not shot.is_empty() or sheet_dir != "" or audit_path != "" or masks_dir != null:
		pair = ["iron_furnace", "drifting_cloud"]
	else:
		pair = [ids[rng.randi() % ids.size()], ids[rng.randi() % ids.size()]]
		while pair[1] == pair[0]:
			pair[1] = ids[rng.randi() % ids.size()]
	if masks_dir != null:
		Style.ink_on = false       # plain meshes: the bake paints them flat
	_build_pair()
	if masks_dir != null:
		ui.visible = false
		var baker := DeckMasks.new()
		add_child(baker)
		baker.bake(self, masks_dir, sheet_queue, mask_size if mask_size != Vector2i.ZERO else DeckMasks.SIZE)
		return
	if audit_path != "":
		_audit(sheet_queue)
		return
	if sheet_dir != "" and sheet_queue.is_empty():
		for k in catalogue:
			sheet_queue.append(k["id"])
	if sheet_dir != "":
		start = sheet_queue[0]
		ui.visible = false
	select(_index_of(start), true)


func _read_json(rel: String):
	var path := rel if rel.is_absolute_path() else ProjectSettings.globalize_path("res://").path_join(rel).simplify_path()
	return JSON.parse_string(FileAccess.get_file_as_string(path))


func _index_of(id: String) -> int:
	for i in catalogue.size():
		if catalogue[i]["id"] == id:
			return i
	return 0


# ---------------------------------------------------------------------- wrestlers

func _build_pair() -> void:
	var keep_pose := current
	for w in [W, L]:
		if w:
			w.queue_free()
	# both wrestlers' geoms in one list, so recolor keeps their skins apart
	var geoms: Array = []
	var prefixes := ["a_", "b_"]
	for i in 2:
		for g in bodies[pair[i]]["geoms"]:
			var c: Dictionary = g.duplicate(true)
			c["name"] = prefixes[i] + str(g["name"]).trim_prefix("a_")
			geoms.append(c)
	var data := {"geoms": geoms}
	Style.recolor(data)
	W = Posed.new()
	L = Posed.new()
	W.build(bodies[pair[0]], "a_", geoms)
	L.build(bodies[pair[1]], "b_", geoms)
	var clear := not OS.get_cmdline_user_args().has("--no-clear")    # posed_wrestler.gd clear(): arms out of bodies
	W.clear_arms = clear
	L.clear_arms = clear
	add_child(W)
	add_child(L)
	var looks: Dictionary = data["looks"]
	name_label.modulate = looks["a_"]["skin"].darkened(0.15)
	kanji_label.modulate = name_label.modulate
	pair_label.text = "%s (winner)  vs  %s" % [bodies[pair[0]]["face"]["shikona"], bodies[pair[1]]["face"]["shikona"]]
	if keep_pose >= 0:
		current = -1
		select(keep_pose, true)


## Pose the pair in kimarite `i`, blending from where they are unless `snap`.
func select(i: int, snap := false) -> void:
	if i < 0 or i >= catalogue.size():
		return
	var same := i == current
	_auto_turn = true
	current = i
	var k: Dictionary = catalogue[i]
	var from_w = W.snapshot()
	var from_l = L.snapshot()
	var p := _place_pose(k["id"])
	if snap or same:
		_k = 1.0
	else:
		_from = {"W": from_w, "L": from_l}
		_k = 0.0
		W.blend(from_w, _to["W"], 0.0)
		L.blend(from_l, _to["L"], 0.0)

	# camera: aim between the pelvises, from the pose's side
	var a: Vector3 = _to["W"]["root"] * _to["W"]["pelvis"].origin
	var b: Vector3 = _to["L"]["root"] * _to["L"]["pelvis"].origin
	_aim = (a + b) * 0.5
	_aim.y = clampf(_aim.y, 0.45, 1.0)
	_aim_yaw = deg_to_rad(p.get("view", 0.0))
	if snap:
		cam_target = _aim
		cam_yaw = _aim_yaw
	else:
		# turn the short way round to the pose's view
		cam_yaw = _aim_yaw + wrapf(cam_yaw - _aim_yaw, -PI, PI)

	name_label.text = str(k["id"]).capitalize()
	kanji_label.text = k["kanji"]
	info_title.text = str(k["id"]).capitalize()
	info_kanji.text = k["kanji"]
	info_english.text = k["english"]
	var cat := ""
	for c in categories:
		if c["id"] == k["category"]:
			cat = c["name"]
	info_meta.text = "%s  ·  %s" % [cat.to_upper(), "OUT OF THE RING" if k["finish"] == "out" else "DOWN ON THE CLAY"]
	info_desc.text = k["description"]
	info_badge.visible = bool(k.get("detected", false))
	for j in buttons.size():
		_style_button(buttons[j], j == i)


## Put the pair in pose `id` at once (kimarite_poses.gd; any id it has, the deck's rulings
## too); `_to` holds where they ended. Returns the pose.
func _place_pose(id: String) -> Dictionary:
	var p: Dictionary = KPoses.pose(id)
	var shift: Vector2 = p.get("shift", Vector2.ZERO)
	var ws: Dictionary = p["W"].duplicate()
	var ls: Dictionary = p["L"].duplicate()
	ws["at"] = ws.get("at", Vector2.ZERO) + shift
	ls["at"] = ls.get("at", Vector2.ZERO) + shift
	W.place(ws)
	L.place(ls)
	var order: Array = [L, W] if p.get("first", "L") == "L" else [W, L]
	order[0].reach(order[1])
	order[1].reach(order[0])
	_to = {"W": W.snapshot(), "L": L.snapshot()}
	return p


func _process(delta: float) -> void:
	if _k < 1.0:
		_k = minf(1.0, _k + delta / BLEND)
		var e := _k * _k * (3.0 - 2.0 * _k)
		W.blend(_from["W"], _to["W"], e)
		L.blend(_from["L"], _to["L"], e)
	cam_target = cam_target.lerp(_aim, 1.0 - exp(-delta * 6.0))
	if not _dragging:
		cam_yaw = lerpf(cam_yaw, _aim_yaw, 1.0 - exp(-delta * 3.0)) if _auto_turn else cam_yaw
	_update_camera()
	# the name floats over the pair, above the higher head
	var top := 0.0
	for w in [W, L]:
		top = maxf(top, (w.parts["head"] as Node3D).global_position.y)
	# ... but never so high it leaves the screen over a lifted wrestler
	name_label.position = Vector3(cam_target.x, minf(top + 0.75, cam_target.y + 1.75), cam_target.z)
	kanji_label.position = name_label.position + Vector3(0, -0.02, 0)
	if not shot.is_empty() or sheet_dir != "":
		_take_shots(delta)


# ---------------------------------------------------------------------- stills

var _shot_wait := 0.8

func _take_shots(delta: float) -> void:
	_shot_wait -= delta
	if _shot_wait > 0.0:
		return
	var img := get_viewport().get_texture().get_image()
	if sheet_dir != "":
		var id := str(catalogue[current]["id"])
		img.save_png(sheet_dir.path_join(id + ("_side" if sheet_side else "") + ".png"))
		_shot_wait = 0.25
		if not sheet_side:
			# again from a quarter turn round
			sheet_side = true
			_aim_yaw += deg_to_rad(80.0)
			cam_yaw = _aim_yaw
			return
		sheet_side = false
		sheet_queue.pop_front()
		if sheet_queue.is_empty():
			get_tree().quit()
			return
		select(_index_of(sheet_queue[0]), true)
	else:
		img.save_png(shot["path"])
		get_tree().quit()


# ---------------------------------------------------------------------- audit

## Every kimarite (or `only`) posed, its geoms and reaches written to audit_path; then quit.
func _audit(only: Array) -> void:
	var meshes := {}          # "a_" / "b_" + kind -> local vertices, once
	var poses: Array = []
	for i in catalogue.size():
		var id := str(catalogue[i]["id"])
		if not only.is_empty() and not only.has(id):
			continue
		select(i, true)
		var entry := {"id": id, "geoms": {}, "reach": []}
		for side in [["W", W, L], ["L", L, W]]:
			var w = side[1]
			for kind in w.geoms:
				var mi: MeshInstance3D = w.geoms[kind][0]
				var key: String = w.prefix + kind
				if not meshes.has(key):
					var v: Array = []
					for x in mi.mesh.get_faces():
						v.append([x.x, x.y, x.z])
					meshes[key] = v
				var xf := mi.global_transform
				entry["geoms"][key] = [[xf.basis.x.x, xf.basis.x.y, xf.basis.x.z], [xf.basis.y.x, xf.basis.y.y, xf.basis.y.z],
					[xf.basis.z.x, xf.basis.z.y, xf.basis.z.z], [xf.origin.x, xf.origin.y, xf.origin.z]]
			var r: Dictionary = w.spec.get("reach", {})
			for eff in r:
				var tgt: Vector3 = w.target(r[eff], side[2])     # where it is now, after both reached
				var end: Vector3
				if eff.begins_with("hand"):
					end = (w.geoms[eff][0] as Node3D).global_position
				else:
					end = (w.parts[eff] as Node3D).global_position
				entry["reach"].append({"who": side[0], "eff": eff, "target": r[eff].map(func(x): return str(x)),
					"want": [tgt.x, tgt.y, tgt.z], "got": [end.x, end.y, end.z]})
		poses.append(entry)
	var f := FileAccess.open(audit_path, FileAccess.WRITE)
	f.store_string(JSON.stringify({"pair": pair, "prefix": {"W": W.prefix, "L": L.prefix},
		"parent": Posed.PARENT, "meshes": meshes, "poses": poses}))
	f.close()
	print("audit: %d poses -> %s" % [poses.size(), audit_path])
	get_tree().quit()


# ---------------------------------------------------------------------- scene

func _build_environment() -> void:
	var env := WorldEnvironment.new()
	env.environment = Style.environment()
	add_child(env)
	add_child(Style.sun())
	cam = Camera3D.new()
	cam.fov = 45.0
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


func _build_labels() -> void:
	name_label = _label3d(Style.font(900), LABEL_SIZE, LABEL_PIXEL)
	name_label.vertical_alignment = VERTICAL_ALIGNMENT_BOTTOM
	kanji_label = _label3d(Style.font(800), 64, LABEL_PIXEL)
	kanji_label.vertical_alignment = VERTICAL_ALIGNMENT_TOP


func _label3d(font: Font, size: int, pixel: float) -> Label3D:
	var l := Label3D.new()
	l.font = font
	l.font_size = size
	l.pixel_size = pixel
	l.outline_modulate = Style.PAPER
	l.outline_size = 28
	l.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	l.no_depth_test = true
	l.render_priority = 12
	l.outline_render_priority = 11
	add_child(l)
	return l


func _build_ui() -> void:
	ui = CanvasLayer.new()
	ui.layer = 1
	add_child(ui)

	# left: every kimarite, by category
	var left := PanelContainer.new()
	left.add_theme_stylebox_override("panel", Style.with_shadow(Style.box(Style.PAPER, 20, Vector2(14, 14)), Vector2(0, 4), 0.08))
	left.anchor_top = 0.0
	left.anchor_bottom = 1.0
	left.offset_left = 16
	left.offset_top = 16
	left.offset_bottom = -16
	left.offset_right = 16 + LIST_W
	ui.add_child(left)
	var lv := VBoxContainer.new()
	lv.add_theme_constant_override("separation", 6)
	left.add_child(lv)
	lv.add_child(Style.label("KIMARITE MUSEUM", 18, Style.INK, 900))
	pair_label = Style.label("", 12, Style.INK_SOFT, 700)
	lv.add_child(pair_label)
	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	lv.add_child(scroll)
	var list := VBoxContainer.new()
	list.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	list.add_theme_constant_override("separation", 4)
	scroll.add_child(list)
	buttons.resize(catalogue.size())
	for c in categories:
		var head := Style.label(str(c["name"]).to_upper(), 11, Style.INK_SOFT, 800)
		head.add_theme_constant_override("line_spacing", 0)
		list.add_child(head)
		var grid := GridContainer.new()
		grid.columns = 2
		grid.add_theme_constant_override("h_separation", 4)
		grid.add_theme_constant_override("v_separation", 4)
		list.add_child(grid)
		for i in catalogue.size():
			if catalogue[i]["category"] != c["id"]:
				continue
			var b := Button.new()
			b.text = str(catalogue[i]["id"]).capitalize()
			b.tooltip_text = "%s · %s" % [catalogue[i]["kanji"], catalogue[i]["english"]]
			b.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			b.custom_minimum_size = Vector2(0, 30)
			b.clip_text = true
			b.focus_mode = Control.FOCUS_NONE
			b.add_theme_font_override("font", Style.font(700))
			b.add_theme_font_size_override("font_size", 13)
			b.pressed.connect(select.bind(i))
			grid.add_child(b)
			buttons[i] = b
			_style_button(b, false)
		var gap := Control.new()
		gap.custom_minimum_size = Vector2(0, 6)
		list.add_child(gap)
	var keys := Style.label("drag orbit · wheel zoom · ↑↓ step · N new pair", 11, Style.INK_SOFT, 700)
	lv.add_child(keys)

	# right: the selected kimarite
	var right := PanelContainer.new()
	right.add_theme_stylebox_override("panel", Style.with_shadow(Style.box(Style.PAPER, 20, Vector2(20, 18)), Vector2(0, 4), 0.08))
	right.anchor_left = 1.0
	right.anchor_right = 1.0
	right.offset_left = -16 - INFO_W
	right.offset_right = -16
	right.offset_top = 16
	ui.add_child(right)
	var rv := VBoxContainer.new()
	rv.add_theme_constant_override("separation", 6)
	right.add_child(rv)
	info_title = Style.label("", 30, Style.INK, 900)
	info_kanji = Style.label("", 22, Style.INK_SOFT, 800)
	info_english = Style.label("", 17, Style.CORAL.darkened(0.25), 800)
	info_english.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	info_meta = Style.label("", 11, Style.INK_SOFT, 800)
	info_desc = Style.label("", 15, Style.INK, 600)
	info_desc.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	info_desc.custom_minimum_size = Vector2(INFO_W - 40, 0)
	for l in [info_title, info_kanji, info_english, info_meta]:
		rv.add_child(l)
	var sep := HSeparator.new()
	rv.add_child(sep)
	rv.add_child(info_desc)
	info_badge = PanelContainer.new()
	info_badge.add_theme_stylebox_override("panel", Style.box(Style.MINT, 99, Vector2(10, 4)))
	info_badge.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	info_badge.add_child(Style.label("our classifier can call this one", 11, Style.INK, 800))
	info_badge.tooltip_text = "sumo/kimarite.py names this technique in simulated bouts"
	rv.add_child(info_badge)


func _style_button(b: Button, on: bool) -> void:
	var bg := Style.CORAL if on else Style.GRAY_1
	b.add_theme_stylebox_override("normal", Style.box(bg, 10, Vector2(8, 3)))
	b.add_theme_stylebox_override("hover", Style.box(Style.CORAL.lightened(0.3) if not on else bg, 10, Vector2(8, 3)))
	b.add_theme_stylebox_override("pressed", Style.box(Style.CORAL, 10, Vector2(8, 3)))
	b.add_theme_color_override("font_color", Style.PAPER if on else Style.INK)
	b.add_theme_color_override("font_hover_color", Style.INK)
	b.add_theme_color_override("font_pressed_color", Style.PAPER)


# ---------------------------------------------------------------------- input

var _dragging := false
var _auto_turn := true


func _update_camera() -> void:
	var off := Vector3(cos(cam_pitch) * sin(cam_yaw), -sin(cam_pitch), cos(cam_pitch) * cos(cam_yaw)) * cam_dist
	# collide and slide: stop against the ground / dohyo and slide along it
	cam.position = CameraCollide.place(cam.get_world_3d(), cam_target, cam_target + off)
	cam.look_at(cam_target, Vector3.UP)


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseButton and event.button_index == MOUSE_BUTTON_LEFT:
		_dragging = event.pressed
		if event.pressed:
			_auto_turn = false
	if event is InputEventMouseMotion and (event.button_mask & MOUSE_BUTTON_MASK_LEFT):
		cam_yaw -= event.relative.x * 0.01
		cam_pitch = clamp(cam_pitch - event.relative.y * 0.01, -1.4, 0.2)
	elif event is InputEventMouseButton and event.pressed:
		if event.button_index == MOUSE_BUTTON_WHEEL_UP:
			cam_dist = maxf(1.5, cam_dist * 0.9)
		elif event.button_index == MOUSE_BUTTON_WHEEL_DOWN:
			cam_dist = minf(14.0, cam_dist * 1.1)
	elif event is InputEventKey and event.pressed:
		match event.keycode:
			KEY_DOWN:
				_auto_turn = true
				select((current + 1) % catalogue.size())
			KEY_UP:
				_auto_turn = true
				select((current - 1 + catalogue.size()) % catalogue.size())
			KEY_N:
				var ids := bodies.keys()
				pair = [ids[rng.randi() % ids.size()], ids[rng.randi() % ids.size()]]
				while pair[1] == pair[0]:
					pair[1] = ids[rng.randi() % ids.size()]
				_build_pair()
