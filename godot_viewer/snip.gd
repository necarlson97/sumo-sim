## Snip (F8 in the replay viewer): a region of the screen as you see it, with
## everything needed to render the same pixels again, for checking a still
## (`--shot`) against what the window showed.
##
## F8 pauses the replay and freezes the camera (follow off), grabs the frame, then
## dims the screen: drag a rectangle (Enter: the whole frame, Esc: cancel). It
## writes `runs/snips/<YYYYMMDD_HHMMSS>/`:
##   full.png     the whole frame, as shown
##   region.png   the dragged region of it
##   snip.json    the replay, its clock, the camera (its exact transform, fov and
##                shake offsets), the render size, the region in render pixels, and
##                the look (cards, HUD, training panel, icons, reach ghosts, venue,
##                crowd, gyoji, sagari style and tears: replay_viewer.gd snip_state)
##   cmd.txt      the PowerShell command that renders the region again into
##                shot.png beside them (`--snip=` restores all of the above, sizes
##                the window, sets `--at`, and crops to the region)
##   replay.json  in live mode, the replay as loaded (live.json changes)
## and puts the folder's path on the clipboard. `scripts\snip_check.py [DIR]`
## renders cmd.txt's still and diffs it against region.png.
## Not captured: gyoji shoves (P); command-line flags pass through as given.
extends CanvasLayer

const KEY := KEY_F8
const DIM := Color(0.18, 0.18, 0.27, 0.35)
const EDGE := Color(1.0, 0.45, 0.35)

var viewer: Node            # replay_viewer.gd
var active := false
var _full: Image
var _state := {}
var _from = null            # drag start (canvas coordinates), null: not dragging
var _rect := Rect2()
var _was_follow := true
var _pad: Control           # draws the dim and the rectangle
var _note: Label            # what to do, then where it went


func _ready() -> void:
	layer = 100
	_pad = Control.new()
	_pad.set_anchors_preset(Control.PRESET_FULL_RECT)
	_pad.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_pad.draw.connect(_draw_pad)
	add_child(_pad)
	_note = Label.new()
	_note.add_theme_font_size_override("font_size", 15)
	_note.add_theme_color_override("font_color", Color(1, 1, 1))
	_note.add_theme_color_override("font_outline_color", Color(0.18, 0.18, 0.27))
	_note.add_theme_constant_override("outline_size", 6)
	_note.position = Vector2(16, 16)
	_note.visible = false
	add_child(_note)


func key_hints() -> String:
	return "F8 snip"


## `--snip-test=T:x,y,w,h` (for checking the round trip): let the replay play from
## its start, pause at T s (follow still easing, as a hand snip would catch it),
## snip that rectangle (canvas coordinates; 0,0,0,0 the whole frame), print the
## folder and quit. Any camera flags (--yaw= ...) apply as usual.
func _enter_tree() -> void:
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--snip-test="):
			_test.call_deferred(a.substr(12))


func _test(spec: String) -> void:
	var t := float(spec.get_slice(":", 0))
	var r := spec.get_slice(":", 1).split(",")
	while viewer.frames.is_empty() or viewer.play_time < t:
		await get_tree().process_frame
	await _start()
	_rect = Rect2(float(r[0]), float(r[1]), float(r[2]), float(r[3]))
	if _rect.size == Vector2.ZERO:
		_rect = Rect2(Vector2.ZERO, _pad.size)
	_finish()
	await get_tree().process_frame
	get_tree().quit()


func _input(event: InputEvent) -> void:
	if not active:
		if event is InputEventKey and event.pressed and not event.echo and event.keycode == KEY:
			get_viewport().set_input_as_handled()
			_start()
		return
	get_viewport().set_input_as_handled()      # nothing reaches the camera or the viewer's keys
	if _full == null:
		return                                 # still grabbing the frame
	if event is InputEventKey and event.pressed and not event.echo:
		if event.keycode == KEY_ESCAPE:
			_close("snip cancelled")
		elif event.keycode in [KEY_ENTER, KEY_KP_ENTER]:
			_rect = Rect2(Vector2.ZERO, _pad.size)
			_finish()
	elif event is InputEventMouseButton and event.button_index == MOUSE_BUTTON_LEFT:
		if event.pressed:
			_from = event.position
			_rect = Rect2(_from, Vector2.ZERO)
		elif _from != null:
			_rect = Rect2(_from, Vector2.ZERO).expand(event.position).abs()
			_from = null
			if _rect.size.x >= 4.0 and _rect.size.y >= 4.0:
				_finish()
		_pad.queue_redraw()
	elif event is InputEventMouseMotion and _from != null:
		_rect = Rect2(_from, Vector2.ZERO).expand(event.position).abs()
		_pad.queue_redraw()


## Pause, freeze the camera, and grab the frame once it shows that (the PAUSED tag
## too, as a still of it will), with the state it was drawn from.
func _start() -> void:
	active = true
	_full = null
	_was_follow = viewer.follow
	viewer.paused = true
	viewer.follow = false
	_note.visible = false
	_pad.queue_redraw()
	for i in 3:
		await get_tree().process_frame
	# the last frame drawn, and the state it was drawn from (nothing moves now:
	# paused, follow off, and the camera is read as it was placed for that frame)
	_full = get_viewport().get_texture().get_image()
	_state = viewer.snip_state()
	_note.text = "Drag a region to snip  ·  Enter: the whole frame  ·  Esc: cancel"
	_note.visible = true
	_pad.mouse_filter = Control.MOUSE_FILTER_STOP
	_pad.queue_redraw()


func _draw_pad() -> void:
	if not active or _full == null:
		return
	var s := _pad.size
	if _rect.size == Vector2.ZERO:
		_pad.draw_rect(Rect2(Vector2.ZERO, s), DIM)
		return
	var r := _rect
	# dim round the rectangle, not over it
	_pad.draw_rect(Rect2(0, 0, s.x, r.position.y), DIM)
	_pad.draw_rect(Rect2(0, r.end.y, s.x, s.y - r.end.y), DIM)
	_pad.draw_rect(Rect2(0, r.position.y, r.position.x, r.size.y), DIM)
	_pad.draw_rect(Rect2(r.end.x, r.position.y, s.x - r.end.x, r.size.y), DIM)
	_pad.draw_rect(r, EDGE, false, 2.0)


func _finish() -> void:
	# canvas coordinates (stretched to the base size) -> the frame's pixels
	var k := Vector2(_full.get_size()) / get_viewport().get_visible_rect().size
	var px := Rect2i(Vector2i((_rect.position * k).round()), Vector2i((_rect.size * k).round()))
	px = px.intersection(Rect2i(Vector2i.ZERO, _full.get_size()))
	if px.size.x < 2 or px.size.y < 2:
		_close("snip too small")
		return
	var root := ProjectSettings.globalize_path("res://").path_join("../runs/snips").simplify_path()
	var d := Time.get_datetime_dict_from_system()
	var dir := root.path_join("%04d%02d%02d_%02d%02d%02d" % [d.year, d.month, d.day, d.hour, d.minute, d.second])
	DirAccess.make_dir_recursive_absolute(dir)
	_full.save_png(dir.path_join("full.png"))
	_full.get_region(px).save_png(dir.path_join("region.png"))
	var state := _state.duplicate(true)
	if str(state.get("live_text", "")) != "":
		var rp := dir.path_join("replay.json")
		var f := FileAccess.open(rp, FileAccess.WRITE)
		f.store_string(state["live_text"])
		f.close()
		state["replay"] = rp
	state.erase("live_text")
	state["region"] = [px.position.x, px.position.y, px.size.x, px.size.y]
	state["frame"] = [_full.get_width(), _full.get_height()]
	state["taken"] = "%04d-%02d-%02d %02d:%02d:%02d" % [d.year, d.month, d.day, d.hour, d.minute, d.second]
	var jf := FileAccess.open(dir.path_join("snip.json"), FileAccess.WRITE)
	jf.store_string(JSON.stringify(state, "  "))
	jf.close()
	var cf := FileAccess.open(dir.path_join("cmd.txt"), FileAccess.WRITE)
	cf.store_string(command(dir, state) + "\n")
	cf.close()
	DisplayServer.clipboard_set(dir.replace("/", "\\"))
	print("snip: ", dir)
	_close("Snip saved: %s  (path copied)" % dir.replace("/", "\\"))


## The PowerShell command that renders the snip's region again, into shot.png.
static func command(dir: String, state: Dictionary) -> String:
	var exe := OS.get_executable_path().replace("/", "\\")
	var project := ProjectSettings.globalize_path("res://").trim_suffix("/").replace("/", "\\")
	var win := dir.replace("/", "\\")
	var parts := ["& \"%s\" --screen 0 --path %s --" % [exe, project],
		"--snip=%s\\snip.json" % win, "--shot=%s\\shot.png" % win]
	for a in state.get("args", []):
		parts.append(str(a) if not " " in str(a) else "\"%s\"" % a)
	return " ".join(parts)


func _close(message: String) -> void:
	active = false
	_from = null
	_rect = Rect2()
	_full = null
	_pad.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_pad.queue_redraw()
	viewer.follow = _was_follow
	_note.text = message
	_note.visible = true
	var shown := message
	await get_tree().create_timer(4.0).timeout
	if _note.text == shown and not active:
		_note.visible = false
