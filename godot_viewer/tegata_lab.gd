extends Control
## Tegata lab: wrestlers' tegata cards (tegata.gd) laid out on a table.
##
##   -- [--wrestler=ID] | [--sheet [--only=a,b,...] [--cols=N]]
##      [--titles=Y,O] [--name-font=sans|brush] [--zoom=Z]
##      [--shot=F:\abs\out.png] [--flat]
##
## One card (the first roster wrestler by default), or `--sheet` for a grid of
## every roster wrestler (or `--only`). Prints come from data/tegata/ (run
## `scripts/tegata_lab.py --export` after changing the hand). Left/right arrows
## step through wrestlers in single-card mode. The window fits the cards;
## `--zoom` scales it (default 2 for one card, 1 for a sheet). Ranks are the
## wrestler files' (banzuke_data.gd); `--titles` makes the top Y yokozuna and
## next O ozeki, to see their seals. One card curls in as it is shown (unfurl.gd
## "curl"; --flat: laid flat, as the sheet's are).

const Style = preload("res://style.gd")
const Unfurl = preload("res://unfurl.gd")
const Roster = preload("res://roster_data.gd")
const Tegata = preload("res://tegata.gd")

const GAP := 28.0
const MARGIN := 40.0

var shot := ""
var _shot_wait := 0.5
var _ids: Array = []
var _index := 0
var _sheet := false
var _cols := 6
var _zoom := 0.0
var _flat := false


func _ready() -> void:
	var only := ""
	var single := ""
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--shot="):
			shot = arg.substr(7)
		elif arg.begins_with("--wrestler="):
			single = arg.substr(11)
		elif arg == "--sheet":
			_sheet = true
		elif arg.begins_with("--only="):
			only = arg.substr(7)
			_sheet = true
		elif arg.begins_with("--titles="):
			var t := arg.substr(9).split(",")
			Tegata.demo_titles = [int(t[0]), int(t[1]) if t.size() > 1 else 0]
		elif arg.begins_with("--name-font="):
			Tegata.name_face = arg.substr(12)
		elif arg.begins_with("--zoom="):
			_zoom = float(arg.substr(7))
		elif arg == "--flat":
			_flat = true
		elif arg.begins_with("--cols="):
			_cols = maxi(1, int(arg.substr(7)))
	_ids = Array(only.split(",", false)) if only != "" else _roster()
	if single != "":
		_index = maxi(_ids.find(single), 0)
		if not _ids.has(single):
			_ids.insert(0, single)
	set_anchors_preset(Control.PRESET_FULL_RECT)
	_build()


func _roster() -> Array:
	var ids: Array = []
	var d := DirAccess.open(Roster.dir().path_join("wrestlers"))
	if d:
		for f in d.get_files():
			if f.ends_with(".json"):
				ids.append(f.get_basename())
	ids.sort()
	return ids


func _build() -> void:
	for c in get_children():
		c.queue_free()
	var bg := ColorRect.new()
	bg.color = Style.GRAY_2
	bg.set_anchors_preset(Control.PRESET_FULL_RECT)
	add_child(bg)
	var grain := ColorRect.new()
	grain.set_anchors_preset(Control.PRESET_FULL_RECT)
	var gm := ShaderMaterial.new()
	gm.shader = load("res://paper.gdshader")
	grain.material = gm
	add_child(grain)

	var ids: Array = _ids if _sheet else [_ids[_index]]
	var cols := mini(_cols, ids.size()) if _sheet else 1
	var rows := ceili(float(ids.size()) / cols)
	var cell := Tegata.CARD + Vector2.ONE * GAP
	var want := Vector2(cols, rows) * cell - Vector2.ONE * GAP + Vector2.ONE * MARGIN * 2.0
	var zoom := _zoom if _zoom > 0.0 else (1.0 if _sheet else 2.0)
	var win := get_window()
	win.content_scale_mode = Window.CONTENT_SCALE_MODE_CANVAS_ITEMS
	win.content_scale_aspect = Window.CONTENT_SCALE_ASPECT_KEEP
	win.content_scale_size = Vector2i(want)
	win.size = Vector2i(want * zoom)
	if not _sheet and not _flat:      # the one card curls in (unfurl.gd), drawn at the window's scale
		win.content_scale_mode = Window.CONTENT_SCALE_MODE_DISABLED     # its 3D view at the window's own pixels
		var holder := Control.new()
		holder.scale = Vector2.ONE * zoom
		var t := Tegata.new()
		holder.add_child(t)
		var scroll := Unfurl.new()
		scroll.style = "curl"
		add_child(scroll)
		scroll.set_page(holder, Vector2i(Tegata.CARD * zoom), false)
		t.setup(str(ids[0]))
		scroll.unfurl()
		_shot_wait = maxf(_shot_wait, 1.6)
		return
	for i in ids.size():
		var t := Tegata.new()
		add_child(t)
		t.setup(str(ids[i]))
		t.position = Vector2(MARGIN, MARGIN) + Vector2(i % cols, i / cols) * cell


func _unhandled_input(event: InputEvent) -> void:
	if _sheet or not (event is InputEventKey and event.pressed):
		return
	if event.keycode == KEY_RIGHT:
		_index = (_index + 1) % _ids.size()
		_build()
	elif event.keycode == KEY_LEFT:
		_index = (_index - 1 + _ids.size()) % _ids.size()
		_build()


func _process(delta: float) -> void:
	if shot != "":
		_shot_wait -= delta
		if _shot_wait <= 0.0:
			get_viewport().get_texture().get_image().save_png(shot)
			get_tree().quit()
