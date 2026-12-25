extends CanvasLayer
## The tour's segment driver (autoload `Tour`): one scene of the repo tour, as
## scripts/tour.py records it with Godot's movie writer. Inert unless the user args
## carry `--tour=F:\abs\segment.json`.
##
## The segment file (scripts/tour.py writes it):
##   {"title": "Makuuchi dohyo-iri", "sub": "...", "length": 20, "lead": 1.5,
##    "fade": 0.6, "caption_for": 4.5, "corner": "top_left",
##    "events": [{"at": 6, "key": "Right"}, {"at": 9, "caption": ["West", "..."]},
##               {"at": 3, "call": "tour_select", "args": [...]},
##               {"at": 2, "mouse": [0.4, 0.5]}, {"at": 2.5, "click": [0.4, 0.5]}]}
##
## The clock: `lead` s of plain cream first (the scene loading and settling: posters
## drawn, pages built; tour.py trims it off), then `length` s of the scene, faded in
## from and out to Style.PAPER (the dohyo-iri's and interview's cream) over `fade` s
## each, then it quits (the movie writer closes the file). Event times count from the
## end of the lead. A caption (title over a smaller line) pops in once the fade in is
## done and leaves after `caption_for` s; a "caption" event pops another.
## "key" presses and releases a key (OS.find_keycode_from_string names: "Right", "V",
## "Space", "Shift+V"); "call" calls a method on the current scene; "mouse" / "click"
## move / click the pointer at a fraction of the window.
## A scene that sizes the window to its content (the ukiyo-e and tegata labs) is held
## to the movie's size, its content scaled in as the scene asked.
## Process mode always, so a scene pausing its tree doesn't stop the tour.

const Style = preload("res://style.gd")

const POP := 0.35           # s a caption takes to slide in or out
const MARGIN := 28.0

var active := false
var spec := {}
var t := -1.0               # s since the lead ended (negative: in the lead)
var lead := 1.5
var length := 10.0
var fade := 0.6
var caption_for := 4.5
var events: Array = []
var _next := 0
var _release: Array = []    # key events to release next frame
var _win_size := Vector2i.ZERO   # the movie's size: scenes that fit the window to their content are held to it
var _done := false
var _shift := Vector2.ZERO      # the scene's canvas moved to centre its content box (_hold_frame)

var _fade: ColorRect
var _box: PanelContainer
var _title: Label
var _sub: Label
var _cap_t0 := -100.0       # when the shown caption popped in (tour clock)
var _cap_next: Array = []   # a caption waiting for the shown one to leave


func _ready() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	layer = 126
	var path := ""
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--tour="):
			path = a.substr(7)
	if path == "":
		set_process(false)
		return
	var d = JSON.parse_string(FileAccess.get_file_as_string(path))
	if not d is Dictionary:
		push_error("tour: can't read %s" % path)
		get_tree().quit(1)
		return
	spec = d
	active = true
	lead = float(spec.get("lead", lead))
	length = float(spec.get("length", length))
	fade = float(spec.get("fade", fade))
	caption_for = float(spec.get("caption_for", caption_for))
	events = spec.get("events", [])
	events.sort_custom(func(a, b) -> bool: return float(a["at"]) < float(b["at"]))
	t = -lead
	_win_size = get_window().size
	if spec.get("until", "") == "finished":
		_hook_finished.call_deferred()
	_build()
	if spec.has("title"):
		_cap_next = [str(spec["title"]), str(spec.get("sub", ""))]
	_apply()


func _build() -> void:
	_fade = ColorRect.new()
	_fade.set_anchors_preset(Control.PRESET_FULL_RECT)
	_fade.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_fade.color = Style.PAPER
	add_child(_fade)
	_box = PanelContainer.new()
	_box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var sb := StyleBoxFlat.new()
	sb.bg_color = Color(Style.PAPER, 0.94)
	sb.set_corner_radius_all(14)
	sb.content_margin_left = 20
	sb.content_margin_right = 22
	sb.content_margin_top = 12
	sb.content_margin_bottom = 14
	sb.shadow_color = Color(Style.INK, 0.18)
	sb.shadow_size = 1
	sb.shadow_offset = Vector2(3, 4)
	_box.add_theme_stylebox_override("panel", sb)
	var v := VBoxContainer.new()
	v.mouse_filter = Control.MOUSE_FILTER_IGNORE
	v.add_theme_constant_override("separation", 2)
	_box.add_child(v)
	_title = Style.label("", 30, Style.INK, 800)
	_sub = Style.label("", 16, Color(Style.INK, 0.72), 600)
	v.add_child(_title)
	v.add_child(_sub)
	_box.modulate.a = 0.0
	add_child(_box)


## "until": "finished": end when the scene says it has (its own fade out done), `length`
## being only the cap; tour.py then keeps the whole recording.
func _hook_finished() -> void:
	var scene := get_tree().current_scene
	if scene and scene.has_signal("finished"):
		scene.connect("finished", func() -> void:
			if not _done:
				_done = true
				get_tree().quit())
	else:
		push_warning("tour: the scene has no finished signal")


## The movie writer records the root viewport at the project's base size (1280 x 720),
## whatever the window. A scene that fits the window to its content (the ukiyo-e and
## tegata labs: content scale size = the cards' box, window = that times a zoom) would be
## cropped, so the window is held at the movie's size and the content box widened to
## 16:9 at its own height, the scene's canvas shifted to centre it.
func _hold_frame() -> void:
	var win := get_window()
	if win.size != _win_size:
		win.size = _win_size
	if win.content_scale_mode != Window.CONTENT_SCALE_MODE_CANVAS_ITEMS:
		return
	var box := Vector2(win.content_scale_size)
	var base := Vector2(_win_size)
	if box.x > 0.0 and not is_equal_approx(box.x / box.y, base.x / base.y):
		var wide := Vector2(maxf(box.x, box.y * base.x / base.y), maxf(box.y, box.x * base.y / base.x))
		win.content_scale_size = Vector2i(wide.round())
		win.content_scale_aspect = Window.CONTENT_SCALE_ASPECT_KEEP
		_shift = (wide - box) * 0.5
	if _shift != Vector2.ZERO:
		win.canvas_transform = Transform2D(0.0, _shift)


func _process(delta: float) -> void:
	_hold_frame()
	for ev in _release:
		Input.parse_input_event(ev)
	_release.clear()
	t += delta
	while _next < events.size() and t >= float(events[_next]["at"]):
		_fire(events[_next])
		_next += 1
	_apply()
	if t >= length and not _done:
		_done = true
		set_process(false)
		get_tree().quit()


func _apply() -> void:
	var a := 1.0
	if t >= 0.0:
		a = maxf(1.0 - t / fade, 0.0) if fade > 0.0 else 0.0
		if t > length - fade and fade > 0.0:
			a = maxf(a, clampf((t - (length - fade)) / fade, 0.0, 1.0))
	_fade.color.a = a
	# Captions: wait for the fade in, then pop; leave after caption_for (or for the next).
	if not _cap_next.is_empty() and t >= fade and t >= _cap_t0 + caption_for + POP:
		_title.text = _cap_next[0]
		_sub.text = _cap_next[1]
		_sub.visible = _cap_next[1] != ""
		_cap_next = []
		_cap_t0 = t
		_box.reset_size()
	var since := t - _cap_t0
	var k := clampf(since / POP, 0.0, 1.0) * clampf((caption_for - since) / POP, 0.0, 1.0)
	k = minf(k, clampf((length - fade - t) / POP, 0.0, 1.0))
	var e := k * k * (3.0 - 2.0 * k)
	_box.modulate.a = e
	_place(e)


func _place(e: float) -> void:
	var view := get_viewport().get_visible_rect().size
	var sz := _box.get_combined_minimum_size()
	_box.size = sz
	var corner: String = spec.get("corner", "top_left")
	var x := MARGIN
	if corner.ends_with("right"):
		x = view.x - MARGIN - sz.x
	elif corner.ends_with("centre") or corner.ends_with("center"):
		x = (view.x - sz.x) * 0.5
	var slide := (1.0 - e) * 18.0
	var y := MARGIN - slide
	if corner.begins_with("bottom"):
		y = view.y - MARGIN - sz.y + slide
	_box.position = Vector2(x, y)


func _fire(ev: Dictionary) -> void:
	if ev.has("caption"):
		var c: Array = ev["caption"]
		_cap_next = [str(c[0]), str(c[1]) if c.size() > 1 else ""]
		# A caption asked for now sends the shown one out (over POP) first.
		_cap_t0 = minf(_cap_t0, t - caption_for + POP)
	if ev.has("key"):
		_key(str(ev["key"]))
	if ev.has("call"):
		var scene := get_tree().current_scene
		var m := str(ev["call"])
		if scene and scene.has_method(m):
			scene.callv(m, ev.get("args", []))
		else:
			push_warning("tour: the scene has no %s()" % m)
	if ev.has("mouse"):
		_mouse(ev["mouse"], false)
	if ev.has("click"):
		_mouse(ev["click"], true)


func _key(name: String) -> void:
	var code := OS.find_keycode_from_string(name)
	if code == KEY_NONE:
		push_warning("tour: no key %s" % name)
		return
	var ev := InputEventKey.new()
	ev.keycode = code & KEY_CODE_MASK
	ev.physical_keycode = ev.keycode
	ev.shift_pressed = (code & KEY_MASK_SHIFT) != 0
	ev.ctrl_pressed = (code & KEY_MASK_CTRL) != 0
	ev.alt_pressed = (code & KEY_MASK_ALT) != 0
	ev.pressed = true
	Input.parse_input_event(ev)
	var up: InputEventKey = ev.duplicate()
	up.pressed = false
	_release.append(up)


func _mouse(at: Array, click: bool) -> void:
	var view := get_viewport().get_visible_rect().size
	var p := Vector2(float(at[0]) * view.x, float(at[1]) * view.y)
	var m := InputEventMouseMotion.new()
	m.position = p
	m.global_position = p
	Input.parse_input_event(m)
	if click:
		var b := InputEventMouseButton.new()
		b.button_index = MOUSE_BUTTON_LEFT
		b.position = p
		b.global_position = p
		b.pressed = true
		Input.parse_input_event(b)
		var up: InputEventMouseButton = b.duplicate()
		up.pressed = false
		_release.append(up)
