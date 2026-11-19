extends Node3D
## The lift lab: the best scripted belt lift (tsuri) found for each pair of bodies,
## played as a real replay (main.tscn's viewer, embedded), with a graph of how much
## of the lifted wrestler's weight the lifter carries. The lifts come from
## scripts/lift_lab.py: --search (CMA-ES over the plan's knobs, per pair), then
## --record, which writes runs/lift_lab/<set>/<lifter>__<lifted>.json and index.json
## (sets: core, the default: p10 / p90 lifting p0 / p75; extremes: the eval bodies).
## With best.json but no index.json the scene records them itself (~1 min).
##
##   godot --path godot_viewer res://lift_lab.tscn -- [--set=core|extremes | --data=/abs/dir] [--pair=p10:p75]
##
## Graph: carried share of their weight (Newton on their whole body, so their own
## fall reads 0; 1 = all of it), the 1 = their full weight line, and coral bands
## while they were off the clay held up.
## Keys: Left / Right (or Up / Down) pair · Space pause · R restart · [ ] speed ·
## drag orbit · wheel zoom.
## Still: `-- --shot=/abs/out.png [--at=S] [--pair=A:B] [--yaw=RAD --pitch=RAD --dist=M]`.

const Style = preload("res://style.gd")
const ReplayScene = preload("res://main.tscn")
const LOOP_PAUSE := 1.2        # s held past the end before looping

var data_dir := ""
var set_name := "core"
var want_pair := ""
var shot := {}
var index: Array = []
var cur := -1
var viewer: Node3D
var lift := {}                 # this replay's meta "lift_lab"
var t := 0.0
var speed := 1.0
var paused := false
var rec_pid := -1
var wait_t := 0.0
var status_text := ""

var cam: Camera3D
var cam_yaw := PI / 2          # side on: the pair stands along x
var cam_pitch := -0.18
var cam_dist := 4.8
var cam_target := Vector3(0, 0.9, 0)
var hud_title: Label
var hud: Label
var list_label: Label
var graph: Control


func _ready() -> void:
	get_tree().root.theme = Style.theme()
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--data="):
			data_dir = arg.substr(7)
		elif arg.begins_with("--set="):
			set_name = arg.substr(6)
		elif arg.begins_with("--pair="):
			want_pair = arg.substr(7)
		elif arg.begins_with("--shot="):
			shot["path"] = arg.substr(7)
		elif arg.begins_with("--at="):
			shot["at"] = float(arg.substr(5))
		elif arg.begins_with("--yaw="):
			cam_yaw = float(arg.substr(6))
		elif arg.begins_with("--pitch="):
			cam_pitch = float(arg.substr(8))
		elif arg.begins_with("--dist="):
			cam_dist = float(arg.substr(7))
	if data_dir == "":
		data_dir = _repo().path_join("runs/lift_lab").path_join(set_name)
	cam = Camera3D.new()
	cam.fov = 40.0
	add_child(cam)
	_build_ui()
	var idx := data_dir.path_join("index.json")
	if FileAccess.file_exists(idx):
		_load_index()
	elif FileAccess.file_exists(data_dir.path_join("best.json")):
		_record()
	else:
		status_text = "no lifts yet: run scripts/lift_lab.py --search, then --record"


func _repo() -> String:
	return ProjectSettings.globalize_path("res://").path_join("..").simplify_path()


func _notification(what: int) -> void:
	if what == NOTIFICATION_WM_CLOSE_REQUEST or what == NOTIFICATION_PREDELETE:
		if rec_pid > 0 and OS.is_process_running(rec_pid):
			OS.kill(rec_pid)


func _record() -> void:
	var root := _repo()
	var py := root.path_join(".venv/Scripts/python.exe")
	if not FileAccess.file_exists(py):
		py = root.path_join(".venv/bin/python")
	rec_pid = OS.create_process(py, PackedStringArray(["-u", root.path_join("scripts/lift_lab.py"), "--record", "--set", data_dir.get_file()]))
	status_text = "recording (scripts/lift_lab.py --record) …" if rec_pid > 0 else "could not start %s" % py


func _load_index() -> void:
	var d = JSON.parse_string(FileAccess.get_file_as_string(data_dir.path_join("index.json")))
	if not (d is Dictionary) or d.get("type", "") != "lift_lab":
		status_text = "not a lift lab index: %s" % data_dir
		return
	index = d["pairs"]
	status_text = ""
	var start := 0
	for i in index.size():
		if "%s:%s" % [index[i]["lifter"], index[i]["lifted"]] == want_pair:
			start = i
	_show(start)


func _show(i: int) -> void:
	if index.is_empty():
		return
	cur = posmod(i, index.size())
	if viewer:
		remove_child(viewer)
		viewer.queue_free()
	viewer = ReplayScene.instantiate()
	viewer.embedded = true
	for n in ["Gyoji", "Gyoji2"]:          # no referee in the lab
		var g := viewer.get_node_or_null(n)
		if g:
			viewer.remove_child(g)
			g.free()
	add_child(viewer)
	var e: Dictionary = index[cur]
	if not viewer.load_replay(data_dir.path_join(e["file"])):
		status_text = "can't load %s" % e["file"]
		return
	lift = viewer.replay.get("meta", {}).get("lift_lab", {})
	t = 0.0
	cam_target = (viewer.follow_point() as Vector3) + Vector3(0, 0.9, 0)
	_update_list()


func _duration() -> float:
	if viewer == null or viewer.frames.is_empty():
		return 0.0
	return (viewer.frames.size() - 1) * viewer.dt


# ---------------------------------------------------------------------- frame

func _process(delta: float) -> void:
	if rec_pid > 0:
		wait_t += delta
		if FileAccess.file_exists(data_dir.path_join("index.json")) and not OS.is_process_running(rec_pid):
			rec_pid = -1
			_load_index()
		elif not OS.is_process_running(rec_pid):
			rec_pid = -1
			status_text = "recording failed (run scripts/lift_lab.py --record)"
		else:
			status_text = "recording (scripts/lift_lab.py --record) … %.0f s" % wait_t
	var dur := _duration()
	if viewer and dur > 0.0:
		if not paused:
			t += delta * speed
			if t > dur + LOOP_PAUSE and shot.is_empty():
				t = 0.0
		viewer.play_time = minf(t, dur)
		var f: Vector3 = viewer.follow_point()
		cam_target = cam_target.lerp(Vector3(f.x, 0.7, f.z), 0.08)
	_update_camera()
	_update_hud()
	graph.queue_redraw()
	if shot.has("path") and dur > 0.0 and t >= float(shot.get("at", 2.5)):
		get_viewport().get_texture().get_image().save_png(shot["path"])
		shot.erase("path")
		get_tree().quit()


func _update_camera() -> void:
	var off := Vector3(cos(cam_pitch) * cos(cam_yaw), -sin(cam_pitch), cos(cam_pitch) * sin(cam_yaw)) * cam_dist
	cam.position = cam_target + off
	cam.look_at(cam_target, Vector3.UP)


func _carried_at(time: float) -> float:
	var c: Array = lift.get("carried", [])
	if c.is_empty() or viewer == null:
		return 0.0
	return float(c[clampi(int(round(time / viewer.dt)), 0, c.size() - 1)])


func _update_hud() -> void:
	if index.is_empty() or cur < 0:
		hud_title.text = "LIFT LAB"
		hud.text = status_text
		return
	var e: Dictionary = index[cur]
	var m: Array = e.get("masses", [0, 0])
	hud_title.text = "LIFT LAB  ·  %s (%d kg) lifts %s (%d kg)" % [e["lifter"], m[0], e["lifted"], m[1]]
	var ends := "lifter fell" if e.get("a_fell", false) else ("ended: %s" % e["kimarite"] if e.get("kimarite") else "")
	hud.text = "carrying %3.0f%% of their weight now  ·  best 1 s %.0f%%  ·  peak %.0f%%  ·  off the clay %.2f s%s\nt %.2f / %.2f s%s  ·  ×%.2f\n← → pair · Space pause · R restart · [ ] speed · drag orbit · wheel zoom" % [
		100.0 * _carried_at(t), 100.0 * float(e["carried_1s"]), 100.0 * float(e["carried_peak"]), float(e["air_s"]),
		("  ·  " + ends) if ends != "" else "", minf(t, _duration()), _duration(), "  (paused)" if paused else "", speed]


func _update_list() -> void:
	var lines := PackedStringArray()
	for i in index.size():
		var e: Dictionary = index[i]
		lines.append("%s %-11s → %-11s %3.0f%%%s" % ["▸" if i == cur else "  ", e["lifter"], e["lifted"],
			100.0 * float(e["carried_1s"]), "  air %.2fs" % float(e["air_s"]) if float(e["air_s"]) > 0.0 else ""])
	list_label.text = "\n".join(lines)


## Carried share over the replay: the 1 = full weight line, the off-the-clay bands,
## the curve, and the playhead.
func _draw_graph() -> void:
	var r := Rect2(Vector2.ZERO, graph.size)
	graph.draw_rect(r, Color(Style.PAPER, 0.92))
	var c: Array = lift.get("carried", [])
	if c.size() < 2:
		return
	var pad := Vector2(36, 14)
	var w := r.size.x - 2 * pad.x
	var h := r.size.y - 2 * pad.y
	var top := 1.25
	var y_of := func(v: float) -> float: return pad.y + h * (1.0 - clampf(v, 0.0, top) / top)
	var x_of := func(k: int) -> float: return pad.x + w * float(k) / float(c.size() - 1)
	var air: Array = lift.get("air", [])
	for k in mini(air.size(), c.size()):
		if air[k]:
			graph.draw_rect(Rect2(x_of.call(k), pad.y, maxf(w / c.size(), 1.0), h), Color(Style.CORAL, 0.35))
	for v in [0.0, 0.5, 1.0]:
		var y: float = y_of.call(v)
		graph.draw_line(Vector2(pad.x, y), Vector2(pad.x + w, y), Style.GRAY_3 if v != 1.0 else Style.INK_SOFT, 1.0 if v != 1.0 else 2.0)
		graph.draw_string(Style.font(700), Vector2(4, y + 5), "%d%%" % int(v * 100), HORIZONTAL_ALIGNMENT_LEFT, -1, 12, Style.INK_SOFT)
	var pts := PackedVector2Array()
	for k in c.size():
		pts.append(Vector2(x_of.call(k), y_of.call(float(c[k]))))
	graph.draw_polyline(pts, Style.INK, 2.5, true)
	if viewer:
		var x := pad.x + w * clampf(t / maxf(_duration(), 0.001), 0.0, 1.0)
		graph.draw_line(Vector2(x, pad.y), Vector2(x, pad.y + h), Style.CORAL, 2.0)
		graph.draw_circle(Vector2(x, y_of.call(_carried_at(t))), 5.0, Style.CORAL)


# ---------------------------------------------------------------------- ui

func _build_ui() -> void:
	var ui := CanvasLayer.new()
	ui.layer = 5
	add_child(ui)
	var pill := PanelContainer.new()
	pill.add_theme_stylebox_override("panel", Style.with_shadow(Style.box(Style.PAPER, 20, Vector2(18, 10)), Vector2(0, 4), 0.08))
	pill.position = Vector2(22, 18)
	pill.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var lines := VBoxContainer.new()
	lines.add_theme_constant_override("separation", 0)
	hud_title = Style.label("LIFT LAB", 16, Style.INK, 800)
	hud = Style.label("", 13, Style.INK_SOFT, 600)
	lines.add_child(hud_title)
	lines.add_child(hud)
	pill.add_child(lines)
	ui.add_child(pill)

	var list_pill := PanelContainer.new()
	list_pill.add_theme_stylebox_override("panel", Style.with_shadow(Style.box(Style.PAPER, 16, Vector2(14, 10)), Vector2(0, 4), 0.08))
	list_pill.anchor_left = 1.0
	list_pill.anchor_right = 1.0
	list_pill.offset_left = -330
	list_pill.offset_right = -22
	list_pill.offset_top = 18
	list_pill.mouse_filter = Control.MOUSE_FILTER_IGNORE
	list_label = Style.label("", 12, Style.INK, 600)
	var mono := SystemFont.new()
	mono.font_names = PackedStringArray(["Consolas", "DejaVu Sans Mono", "monospace"])
	list_label.add_theme_font_override("font", mono)
	list_pill.add_child(list_label)
	ui.add_child(list_pill)

	graph = Control.new()
	graph.anchor_left = 0.0
	graph.anchor_right = 1.0
	graph.anchor_top = 1.0
	graph.anchor_bottom = 1.0
	graph.offset_left = 22
	graph.offset_right = -22
	graph.offset_top = -128
	graph.offset_bottom = -18
	graph.mouse_filter = Control.MOUSE_FILTER_IGNORE
	graph.draw.connect(_draw_graph)
	ui.add_child(graph)


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseMotion and (event.button_mask & MOUSE_BUTTON_MASK_LEFT):
		cam_yaw += event.relative.x * 0.01
		cam_pitch = clampf(cam_pitch - event.relative.y * 0.01, -1.4, 0.3)
	elif event is InputEventMouseButton and event.pressed:
		if event.button_index == MOUSE_BUTTON_WHEEL_UP:
			cam_dist = maxf(1.5, cam_dist * 0.9)
		elif event.button_index == MOUSE_BUTTON_WHEEL_DOWN:
			cam_dist = minf(30.0, cam_dist * 1.1)
	elif event is InputEventKey and event.pressed and not event.echo:
		match event.keycode:
			KEY_RIGHT, KEY_DOWN:
				_show(cur + 1)
			KEY_LEFT, KEY_UP:
				_show(cur - 1)
			KEY_SPACE:
				paused = not paused
			KEY_R:
				t = 0.0
			KEY_BRACKETLEFT:
				speed = maxf(0.0625, speed * 0.5)
			KEY_BRACKETRIGHT:
				speed = minf(4.0, speed * 2.0)
