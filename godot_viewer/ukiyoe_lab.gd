extends Control
## Ukiyo-e lab: wrestlers' ukiyo-e portraits (ukiyoe_portrait.gd) laid out on a table.
##
##   -- [--wrestler=ID] | [--sheet [--only=a,b,...] [--cols=N]] [--zoom=Z]
##      [--drift[=K]] [--time=S] [--shot=F:\abs\out.png]
##
## One portrait (the first roster wrestler by default), or `--sheet` for a grid
## of every roster wrestler (or `--only`). Pictures come from data/ukiyoe/ (run
## `scripts\ukiyoe.py --export` after changing a drawing). Left/right arrows
## step through wrestlers in single mode. The window fits the portraits;
## `--zoom` scales it (default 2 for one, 1 for a sheet). `--drift` sets the
## clouds drifting (K times ukiyoe_bg.gd WIND; D toggles it), `--time` puts them
## that many seconds on (for stills).

const Style = preload("res://style.gd")
const Roster = preload("res://roster_data.gd")
const Portrait = preload("res://ukiyoe_portrait.gd")

const GAP := 28.0
const MARGIN := 40.0

var shot := ""
var _shot_wait := 0.6
var _ids: Array = []
var _index := 0
var _sheet := false
var _cols := 7
var _zoom := 0.0
var _drift := 0.0
var _time := 0.0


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
		elif arg.begins_with("--zoom="):
			_zoom = float(arg.substr(7))
		elif arg == "--drift":
			_drift = 1.0
		elif arg.begins_with("--drift="):
			_drift = float(arg.substr(8))
		elif arg.begins_with("--time="):
			_time = float(arg.substr(7))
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
	var cell := Portrait.CARD + Vector2.ONE * GAP
	var want := Vector2(cols, rows) * cell - Vector2.ONE * GAP + Vector2.ONE * MARGIN * 2.0
	var zoom := _zoom if _zoom > 0.0 else (1.0 if _sheet else 2.0)
	var win := get_window()
	win.content_scale_mode = Window.CONTENT_SCALE_MODE_CANVAS_ITEMS
	win.content_scale_aspect = Window.CONTENT_SCALE_ASPECT_KEEP
	win.content_scale_size = Vector2i(want)
	win.size = Vector2i(want * zoom)
	for i in ids.size():
		var p := Portrait.new()
		add_child(p)
		p.setup(str(ids[i]))
		p.drift = _drift
		p.time = _time
		p.position = Vector2(MARGIN, MARGIN) + Vector2(i % cols, i / cols) * cell


func _unhandled_input(event: InputEvent) -> void:
	if not (event is InputEventKey and event.pressed):
		return
	if event.keycode == KEY_D:
		_drift = 0.0 if _drift != 0.0 else 1.0
		for c in get_children():
			if c is Portrait:
				c.drift = _drift
		return
	if _sheet:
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
