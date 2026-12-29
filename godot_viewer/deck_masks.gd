extends Node
## Bakes the kimarite deck's card art (kimarite_deck.gd) from the kimarite museum's poses:
## each pose rendered flat, unlit and untextured into two masks whose channels are how much
## of each pixel one class of surface covers, anti-aliased edges included:
##
##   <id>_0.png  R winner skin    G winner mawashi   B loser skin
##   <id>_1.png  R loser mawashi  G the mound's clay B the straw bales
##
## and nothing (the card's ground) where all six are 0. The deck lays any colours over them
## (deck_card.gdshader), so one bake serves every deck: the bodies are the museum's fixed
## pair, not the replay's.
##
##   godot --path godot_viewer res://kimarite_museum.tscn -- --masks[=F:\abs\dir] [--only=ID,ID] [--mask-size=WxH]
##
## (default dir godot_viewer/assets/kimarite_deck/). Every museum kimarite plus the deck's
## rulings (kimarite_poses.gd hikiwake, dotai, hansoku). Faces, hair and wraps are left out.
##
## Poses are read through KPoses.pose, so the pose library's Pairs edits (data/pair_pose_edits.json)
## are in them. `masks.json` beside the PNGs keeps each id's fingerprint (`fingerprint`: the pose as
## posed, plus the bake's settings); `--stale` bakes only ids whose fingerprint changed (or that have
## none), and the deck notes when any card's art is out of date.

const Style = preload("res://style.gd")
const KPoses = preload("res://kimarite_poses.gd")

const DEFAULT_DIR := "res://assets/kimarite_deck"
const RULINGS := ["hikiwake", "dotai", "hansoku"]
const SIZE := Vector2i(640, 560)      # the card's art window (kimarite_deck.gd ART_ASPECT)
const FOV := 32.0                     # degrees, vertical
const PITCH := -0.30                  # the camera's look down (museum: -0.32)
const MARGIN := 0.86                  # share of the frame the pair may fill
const BAKE_V := 1                     # bump when the bake itself changes (every card re-bakes on --stale)
const INDEX := "masks.json"

var museum                            # kimarite_museum.gd
var vp: SubViewport
var cam: Camera3D
var classes: Array = []               # [GeometryInstance3D, class 0..5]
var mats: Array = []                  # [pass][class] -> StandardMaterial3D


func bake(m, dir: String, only: Array, size: Vector2i) -> void:
	museum = m
	if dir == "":
		dir = ProjectSettings.globalize_path(DEFAULT_DIR)
	DirAccess.make_dir_recursive_absolute(dir)
	var ids: Array = []
	for k in museum.catalogue:
		ids.append(str(k["id"]))
	ids.append_array(RULINGS)
	if not only.is_empty():
		ids = ids.filter(func(i): return only.has(i))
	var prints := read_prints(dir)
	if OS.get_cmdline_user_args().has("--stale"):
		ids = ids.filter(func(i): return prints.get(i, "") != fingerprint(i, size))
		print("deck masks: %d stale" % ids.size())
	_build_view(size)
	_sort_classes()
	for w in [museum.W, museum.L]:
		w.set_time(0.0)             # breath held: both passes must see the same bodies
	for id in ids:
		var p: Dictionary = museum._place_pose(id)
		await _frames(2)
		_frame(p)
		for pass_i in 2:
			_paint(pass_i)
			await _frames(3)
			var img := vp.get_texture().get_image()
			img.srgb_to_linear()            # the resolve blended coverage in linear light: back to it
			img.convert(Image.FORMAT_RGB8)
			img.save_png(dir.path_join("%s_%d.png" % [id, pass_i]))
		prints[id] = fingerprint(id, size)
		print("deck mask: ", id)
	var f := FileAccess.open(dir.path_join(INDEX), FileAccess.WRITE)
	f.store_string(JSON.stringify(prints, "\t", true))
	f.close()
	get_tree().quit()


## What a card's art was baked from: the pose with its pair edits, and the bake's settings.
static func fingerprint(id: String, size: Vector2i = SIZE) -> String:
	return var_to_str([BAKE_V, size, FOV, PITCH, MARGIN, KPoses.pose(id)]).md5_text()


## id -> fingerprint of the masks in `dir` (empty before the first bake that kept them).
static func read_prints(dir: String) -> Dictionary:
	var path := dir.path_join(INDEX)
	if not FileAccess.file_exists(path):
		return {}
	var d = JSON.parse_string(FileAccess.get_file_as_string(path))
	return d if d is Dictionary else {}


func _frames(n: int) -> void:
	for i in n:
		await RenderingServer.frame_post_draw


func _build_view(size: Vector2i) -> void:
	vp = SubViewport.new()
	vp.size = size
	vp.msaa_3d = Viewport.MSAA_8X
	vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color.BLACK
	env.ambient_light_source = Environment.AMBIENT_SOURCE_DISABLED
	env.tonemap_mode = Environment.TONE_MAPPER_LINEAR
	cam = Camera3D.new()
	cam.environment = env
	cam.fov = FOV
	vp.add_child(cam)
	add_child(vp)
	cam.current = true
	for pass_i in 2:
		var row: Array = []
		for c in 6:
			var mat := StandardMaterial3D.new()
			mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
			mat.albedo_color = Color.BLACK
			if c / 3 == pass_i:
				mat.albedo_color = [Color(1, 0, 0), Color(0, 1, 0), Color(0, 0, 1)][c % 3]
			row.append(mat)
		mats.append(row)


## Which class each drawn surface is; everything else hidden (faces, hair, wraps, the floor).
func _sort_classes() -> void:
	for side in [[museum.W, 0], [museum.L, 2]]:
		var w = side[0]
		var keep := {}
		for kind in w.geoms:
			var mi: MeshInstance3D = w.geoms[kind][0]
			keep[mi] = true
			classes.append([mi, side[1] + (1 if kind == "mawashi" else 0)])
		for n in w.find_children("*", "GeometryInstance3D", true, false):
			if not keep.has(n):
				n.visible = false
		for n in [w.face, w.hair, w.wraps]:
			if n is Node3D:
				n.visible = false
	for n in museum.find_children("*", "GeometryInstance3D", true, false):
		if n is Label3D:
			n.visible = false
	var ground = museum.ground
	for n in ground.get_children():
		if not n is MeshInstance3D:
			continue
		if n.material_override == ground.floor_material:
			n.visible = false
		elif n.material_override == ground.mound_material:
			classes.append([n, 4])
		else:
			classes.append([n, 5])
	for e in classes:
		(e[0] as GeometryInstance3D).cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF


func _paint(pass_i: int) -> void:
	for e in classes:
		var gi: GeometryInstance3D = e[0]
		gi.material_override = mats[pass_i][e[1]]
		if gi is MeshInstance3D:
			for s in (gi as MeshInstance3D).get_surface_override_material_count():
				(gi as MeshInstance3D).set_surface_override_material(s, null)


## The camera from the pose's side, as far back as fits both wrestlers in the frame.
func _frame(p: Dictionary) -> void:
	var pts: Array = []
	for w in [museum.W, museum.L]:
		for kind in w.geoms:
			var mi: MeshInstance3D = w.geoms[kind][0]
			var box := mi.get_aabb()
			for c in 8:
				pts.append(mi.global_transform * box.get_endpoint(c))
	var lo: Vector3 = pts[0]
	var hi: Vector3 = pts[0]
	for q in pts:
		lo = lo.min(q)
		hi = hi.max(q)
	var target := (lo + hi) * 0.5
	var yaw := deg_to_rad(float(p.get("view", 0.0)))
	var back := Vector3(cos(PITCH) * sin(yaw), -sin(PITCH), cos(PITCH) * cos(yaw)).normalized()
	var right := Vector3.UP.cross(back).normalized()
	var up := back.cross(right)
	var ty := tan(deg_to_rad(FOV) * 0.5) * MARGIN
	var tx := ty * float(vp.size.x) / float(vp.size.y)
	# the frame's centre: the middle of the pair's extent across and up the view
	var xs := Vector2(INF, -INF)
	var ys := Vector2(INF, -INF)
	for q in pts:
		var r: Vector3 = q - target
		xs = Vector2(minf(xs.x, r.dot(right)), maxf(xs.y, r.dot(right)))
		ys = Vector2(minf(ys.x, r.dot(up)), maxf(ys.y, r.dot(up)))
	target += right * (xs.x + xs.y) * 0.5 + up * (ys.x + ys.y) * 0.5
	var d := 0.0
	for q in pts:
		var r: Vector3 = q - target
		d = maxf(d, r.dot(back) + absf(r.dot(right)) / tx)
		d = maxf(d, r.dot(back) + absf(r.dot(up)) / ty)
	cam.global_transform = Transform3D(Basis(right, up, back), target + back * d)
