extends Control
## Girth check: real wrestlers' front-on photos beside our bodies built at their height and weight.
##
## Data: data/girth_compare.json (scripts/girth_compare.py: the photos' landmarks, each wrestler's
## height and weight, and the body per wrestler, "new", the code's; exports from before 2026-12-16 have
## "old" too, the body before). Photos: assets/girth_photos/ (Wikimedia Commons; credits.json, and each
## cell's footnote). Each cell: the photo with the body over it at half opacity, the body front on, and in
## profile (facing the photo), standing neutral: feet apart, arms hanging clear of the sides (--stance /
## --arms: degrees of hip and shoulder abduction). Every cell shares one scale (metres to pixels) and one floor line, so heights compare
## across cells as well as within one; a photo is scaled so its wrestler's head-to-floor spans his height
## (where the floor is out of frame, from a knee or nipple line: girth_compare.py KNEE / NIPPLE).
##
##   -- [--variant=new|old|"deep 0.5,1"] [--overlay=0] [--stance=DEG] [--arms=DEG] [--only=hakuho,enho] [--cols=N]
##      [--shot=F:\abs\out.png] [--size=WxH]
## Keys: N new / old body, M the overlay on / off, [ ] its opacity.
const Style = preload("res://style.gd")
const Posed = preload("res://posed_wrestler.gd")

const VIEW := Vector2(-0.05, 2.20)   # metres shown, floor to top (every cell)
const HALF_W := 1.15                 # metres across each half (photo, body)
const LABEL_H := 30.0                # px under each cell

var data := {}
var variants: Array = []   # the export's bodies: new, old, then any "deep K,LIFT" candidates
var ids: Array = []
var variant := "new"
var overlay := true
var stance := 8.0            # degrees each hip is abducted (the feet a little apart, soles kept flat)
var arms := 16.0             # degrees each shoulder is abducted (the arms hanging clear of the sides)
var cols := 0                # 0: whichever count gives the biggest cells
var alpha := 0.55
var shot := ""
var _frames := 0
var cells: Array = []        # [{id, photo: PhotoPanel, views: [over, front, profile] {box, vp, fig}, label, credit}]
var header: Label


class PhotoPanel extends Control:
	var tex: Texture2D
	var e: Dictionary            # top, floor, height, and cx (centre line) or back (a side photo's belt rear)
	var back_m := 0.15           # a side photo's body: its belt's rear behind the pelvis (m)
	const VIEW := Vector2(-0.05, 2.20)
	const HALF_W := 1.15
	func _draw() -> void:
		draw_rect(Rect2(Vector2.ZERO, size), Color(0.13, 0.12, 0.12))
		if tex == null:
			return
		var iw := float(tex.get_width())
		var ih := float(tex.get_height())
		var k := (float(e["floor"]) - float(e["top"])) * ih / float(e["height"])   # image px per metre
		var view_h: float = VIEW.y - VIEW.x
		var flip: bool = e.get("flip", false)
		# a side photo's centre: the pelvis, back_m ahead of the belt's rear (ahead: right in a photo to flip)
		var cx: float = float(e["cx"]) * iw if e.has("cx") else float(e["back"]) * iw + (1.0 if flip else -1.0) * back_m * k
		if flip:
			draw_set_transform(Vector2(size.x, 0), 0.0, Vector2(-1, 1))
		# the source rect for the cell's metres: x round the centre line, y down to VIEW.x under the floor
		var src := Rect2(cx - HALF_W * 0.5 * k,
				float(e["floor"]) * ih - VIEW.y * k, HALF_W * k, view_h * k)
		var clip := src.intersection(Rect2(0, 0, iw, ih))
		if clip.size.x <= 0 or clip.size.y <= 0:
			return
		var s := size / src.size
		draw_texture_rect_region(tex, Rect2((clip.position - src.position) * s, clip.size * s), clip)


func _ready() -> void:
	get_tree().root.theme = Style.theme()
	var only: Array = []
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--variant="):
			variant = arg.substr(10)
		elif arg.begins_with("--overlay="):
			overlay = arg.substr(10) not in ["0", "off", "false"]
		elif arg.begins_with("--stance="):
			stance = float(arg.substr(9))
		elif arg.begins_with("--arms="):
			arms = float(arg.substr(7))
		elif arg.begins_with("--only="):
			only = Array(arg.substr(7).split(","))
		elif arg.begins_with("--cols="):
			cols = int(arg.substr(7))
		elif arg.begins_with("--shot="):
			shot = arg.substr(7)
		elif arg.begins_with("--size="):
			var wh := arg.substr(7).split("x")
			get_window().size = Vector2i(int(wh[0]), int(wh[1]))
	set_anchors_preset(Control.PRESET_FULL_RECT)
	var root := ProjectSettings.globalize_path("res://").path_join("..").simplify_path()
	var doc: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(root.path_join("data/girth_compare.json")))
	data = doc["wrestlers"]
	variants = doc.get("variants", ["new", "old"])
	ids = data.keys() if only.is_empty() else only.filter(func(i): return data.has(i))
	var bg := ColorRect.new()
	bg.color = Style.PAPER
	bg.set_anchors_preset(Control.PRESET_FULL_RECT)
	add_child(bg)
	header = Label.new()
	header.position = Vector2(12, 6)
	header.add_theme_font_size_override("font_size", 12)
	add_child(header)
	for id in ids:
		_add_cell(id, root)
	_build_bodies()
	get_viewport().size_changed.connect(_layout)
	_layout()


func _add_cell(id: String, root: String) -> void:
	var e: Dictionary = data[id]
	var photo := PhotoPanel.new()
	photo.e = e
	var img := Image.load_from_file(root.path_join("assets").path_join(e["photo"]))
	if img:
		photo.tex = ImageTexture.create_from_image(img)
	add_child(photo)
	var over := _view()
	var front := _view()
	var side := _view()
	var label := Label.new()
	label.add_theme_font_size_override("font_size", 9)
	label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	add_child(label)
	var credit := Label.new()
	credit.add_theme_font_size_override("font_size", 6)
	credit.add_theme_color_override("font_color", Color(1, 1, 1, 0.85))
	credit.add_theme_color_override("font_outline_color", Color(0, 0, 0, 0.7))
	credit.add_theme_constant_override("outline_size", 2)
	credit.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	photo.add_child(credit)
	credit.set_anchors_preset(Control.PRESET_BOTTOM_WIDE)
	credit.grow_vertical = Control.GROW_DIRECTION_BEGIN
	var cell := {"id": id, "photo": photo, "views": [over, front, side], "label": label, "credit": credit}
	if e.has("side"):    # a side-on photo, turned to face the profile, the profile over it
		var sp := PhotoPanel.new()
		sp.e = e["side"].merged({"height": e["height"]})
		var simg := Image.load_from_file(root.path_join("assets").path_join(e["side"]["photo"]))
		if simg:
			sp.tex = ImageTexture.create_from_image(simg)
		add_child(sp)
		cell["side_photo"] = sp
		cell["views"].append(_view())
		var sc := Label.new()
		sc.add_theme_font_size_override("font_size", 6)
		sc.add_theme_color_override("font_color", Color(1, 1, 1, 0.85))
		sc.add_theme_color_override("font_outline_color", Color(0, 0, 0, 0.7))
		sc.add_theme_constant_override("outline_size", 2)
		sc.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		sc.text = "photo: %s; %s" % [e["side"]["credit"], e["side"]["note"]]
		sp.add_child(sc)
		sc.set_anchors_preset(Control.PRESET_BOTTOM_WIDE)
		sc.grow_vertical = Control.GROW_DIRECTION_BEGIN
	cells.append(cell)


## One body view: its own world (so each gets its own ink view), an orthographic camera looking down -X
## (the body faces +X at yaw 0) framing VIEW.
func _view() -> Dictionary:
	var box := SubViewportContainer.new()
	box.stretch = true
	add_child(box)
	var vp := SubViewport.new()
	vp.transparent_bg = true
	vp.own_world_3d = true
	vp.msaa_3d = Viewport.MSAA_4X
	box.add_child(vp)
	var env := WorldEnvironment.new()
	env.environment = Style.environment()
	vp.add_child(env)
	vp.add_child(Style.sun())
	var cam := Camera3D.new()
	cam.projection = Camera3D.PROJECTION_ORTHOGONAL
	cam.keep_aspect = Camera3D.KEEP_HEIGHT
	cam.size = VIEW.y - VIEW.x
	cam.position = Vector3(8.0, (VIEW.x + VIEW.y) * 0.5, 0.0)
	cam.look_at_from_position(cam.position, Vector3(0.0, cam.position.y, 0.0), Vector3.UP)
	vp.add_child(cam)
	return {"box": box, "vp": vp, "fig": null}


## (Re)build every cell's body from the variant's export.
func _build_bodies() -> void:
	for c in cells:
		var entry: Dictionary = data[c["id"]][variant]
		# over the photo and front on, then in profile facing screen left (toward the photo), and in profile
		# again over a side photo
		var views: Array = c["views"]
		for k in views.size():
			var v: Dictionary = c["views"][k]
			if v["fig"]:
				v["fig"].queue_free()
			var geoms: Array = []
			for g in entry["geoms"]:
				geoms.append(g.duplicate(true))
			Style.recolor({"geoms": geoms})
			var w := Posed.new()
			w.build(entry, "a_", geoms)
			v["vp"].add_child(w)
			w.place({"at": Vector2.ZERO, "yaw": -90.0 if k >= 2 else 0.0, "j": _neutral()})
			v["fig"] = w
		if c.has("side_photo"):
			for g in entry["geoms"]:
				if str(g["name"]).ends_with("mawashi"):
					c["side_photo"].back_m = float(g["size"][0]) - float(g["pos"][0])
			c["side_photo"].queue_redraw()
	_update_text()


## The standing pose: hips abducted by `stance` with the feet turned back level, shoulders by `arms`
## (posed_wrestler.gd _joint: y is the roll about the part's x, mirrored per side).
func _neutral() -> Dictionary:
	return {"thigh": Vector3(0, stance, 0), "foot": Vector3(0, -stance, 0), "upper_arm": Vector3(0, arms, 0)}


func _update_text() -> void:
	header.text = "Girth check: photo vs our body at the same height and weight (%s body: N switches;  overlay %s: M, [ ];  one scale and floor for every cell)" % [
		variant.to_upper(), ("%d%%" % roundi(alpha * 100)) if overlay else "off"]
	for c in cells:
		var e: Dictionary = data[c["id"]]
		c["label"].text = "%s  %d cm  %d kg  (%s)" % [e["name"], roundi(float(e["height"]) * 100), int(e["weight"]), e["note"]]
		c["credit"].text = "photo: " + str(e["credit"])


## Metres to px for `n` columns (one scale for all: each cell's body height holds VIEW, each half HALF_W).
func _ppm(n: int, win: Vector2, top: float, halves: float) -> float:
	var rows := int(ceil(ids.size() / float(n)))
	return min(((win.y - top) / rows - LABEL_H) / (VIEW.y - VIEW.x), (win.x / n - 8.0) / (HALF_W * halves))


## Panels across a cell: the photo (the body over it), front, profile, and a side photo (the profile over it)
## where any cell shown has one.
func _halves() -> float:
	for c in cells:
		if c.has("side_photo"):
			return 4.0
	return 3.0


func _layout() -> void:
	var win := get_viewport_rect().size
	var top := 22.0
	var n := cols
	if n <= 0:
		n = 1
		for k in range(2, ids.size() + 1):
			if _ppm(k, win, top, _halves()) > _ppm(n, win, top, _halves()):
				n = k
	var cell_w := win.x / n
	# one px-per-metre for all: the cell's body height holds VIEW, each half HALF_W (whichever binds)
	var halves := _halves()
	var ppm := _ppm(n, win, top, halves)
	var half := Vector2(HALF_W * ppm, (VIEW.y - VIEW.x) * ppm)
	var body_h := half.y
	var cell_h := body_h + LABEL_H
	for i in cells.size():
		var c: Dictionary = cells[i]
		var o := Vector2((i % n) * cell_w, top + (i / n) * cell_h)
		var left := o.x + (cell_w - half.x * halves) * 0.5
		var y := o.y + body_h - half.y
		c["photo"].position = Vector2(left, y)
		c["photo"].size = half
		c["photo"].queue_redraw()
		# the photo (the body over it at `alpha`) | front | profile
		for k in 3:
			var b: Control = c["views"][k]["box"]
			b.position = Vector2(left + half.x * k, y)
			b.size = half
		if c.has("side_photo"):
			c["side_photo"].position = Vector2(left + half.x * 3, y)
			c["side_photo"].size = half
			c["side_photo"].queue_redraw()
			var sb: Control = c["views"][3]["box"]
			sb.position = Vector2(left + half.x * 3, y)
			sb.size = half
			sb.modulate.a = alpha
			sb.visible = overlay
		c["views"][0]["box"].modulate.a = alpha
		c["views"][0]["box"].visible = overlay
		c["label"].position = Vector2(o.x + 4, o.y + body_h + 2)
		c["label"].size = Vector2(cell_w - 8, LABEL_H - 4)
	_update_text()


func _unhandled_input(ev: InputEvent) -> void:
	if not (ev is InputEventKey and ev.pressed and not ev.echo):
		return
	match ev.keycode:
		KEY_N:
			var vs: Array = variants
			variant = vs[(vs.find(variant) + (vs.size() - 1 if ev.shift_pressed else 1)) % vs.size()]
			_build_bodies()
		KEY_M:
			overlay = not overlay
			_layout()
		KEY_BRACKETLEFT:
			alpha = clampf(alpha - 0.1, 0.1, 1.0)
			_layout()
		KEY_BRACKETRIGHT:
			alpha = clampf(alpha + 0.1, 0.1, 1.0)
			_layout()


func _process(_delta: float) -> void:
	if shot == "":
		return
	_frames += 1
	if _frames == 20:
		get_viewport().get_texture().get_image().save_png(shot)
		print("girth_compare: wrote ", shot)
		get_tree().quit()
