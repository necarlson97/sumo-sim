extends Node3D
## The strike lab: helped strike episodes (drills_advanced, the help forced on, gate dials)
## for each strike help setting scripts/strike_lab.py --record wrote, played as a real
## replay (main.tscn's viewer, embedded), seen side on, with a graph of every blow A's hands
## land: a stem per strike at its end, its smack force (N), A's left hand sky, right lilac,
## fists coral, limb hits faint; the dashed line is the 300 N a strike win needs (one such
## open-hand blow on their head / trunk just before they tip, or enough of them drained).
## The same body and seed under each setting, so Up / Down is an A/B of the help.
##
##   godot --path godot_viewer res://strike_lab.tscn -- [--set=core | --data=/abs/replays]
##        [--setting=clock] [--episode=median_7000]
##
## Keys: Left / Right episode · Up / Down setting (same episode) · Space pause · R restart ·
## [ ] speed · drag orbit · wheel zoom.
## Still: `-- --shot=/abs/out.png [--at=S] [--setting=NAME] [--episode=BODY_SEED]`.

const Style = preload("res://style.gd")
const ReplayScene = preload("res://main.tscn")
const LOOP_PAUSE := 1.2        # s held past the end before looping
const BLOW := 300.0            # N, strategies.STRIKE_BLOW
const TOP := 2000.0            # N, the graph's top (harder blows are clipped to it)

var data_dir := ""
var set_name := "core"
var want_setting := ""
var want_episode := ""
var shot := {}
var settings: Array = []       # names, index order
var by_setting := {}           # name -> [episode dicts], same order of (body, seed) in each
var summary := {}              # results.json: name -> {"all": ...}
var s_cur := 0
var e_cur := 0
var viewer: Node3D
var blows: Array = []          # this replay's A strikes: {t, hand, smack, fist, region}
var t := 0.0
var speed := 1.0
var paused := false
var status_text := ""

var cam: Camera3D
var cam_yaw := PI / 2
var cam_pitch := -0.15
var cam_dist := 4.6
var cam_target := Vector3(0, 0.9, 0)
var side_set := false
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
		elif arg.begins_with("--setting="):
			want_setting = arg.substr(10)
		elif arg.begins_with("--episode="):
			want_episode = arg.substr(10)
		elif arg.begins_with("--shot="):
			shot["path"] = arg.substr(7)
		elif arg.begins_with("--at="):
			shot["at"] = float(arg.substr(5))
		elif arg.begins_with("--yaw="):
			cam_yaw = float(arg.substr(6))
			side_set = true
		elif arg.begins_with("--pitch="):
			cam_pitch = float(arg.substr(8))
		elif arg.begins_with("--dist="):
			cam_dist = float(arg.substr(7))
	if data_dir == "":
		data_dir = _repo().path_join("runs/strike_lab").path_join(set_name).path_join("replays")
	cam = Camera3D.new()
	cam.fov = 40.0
	add_child(cam)
	_build_ui()
	var res := data_dir.path_join("../results.json").simplify_path()
	if FileAccess.file_exists(res):
		var r = JSON.parse_string(FileAccess.get_file_as_string(res))
		if r is Dictionary:
			summary = r
	if FileAccess.file_exists(data_dir.path_join("index.json")):
		_load_index()
	else:
		status_text = "no replays yet: scripts/strike_lab.py --search, then --record"


func _repo() -> String:
	return ProjectSettings.globalize_path("res://").path_join("..").simplify_path()


func _load_index() -> void:
	var d = JSON.parse_string(FileAccess.get_file_as_string(data_dir.path_join("index.json")))
	if not (d is Dictionary) or not d.has("episodes"):
		status_text = "not a strike lab index: %s" % data_dir
		return
	settings = d["settings"]
	for name in settings:
		by_setting[name] = []
	for e in d["episodes"]:
		if by_setting.has(e["setting"]):
			by_setting[e["setting"]].append(e)
	s_cur = maxi(0, settings.find(want_setting))
	var eps: Array = by_setting.get(settings[s_cur], [])
	for i in eps.size():
		if "%s_%d" % [eps[i]["body"], int(eps[i]["seed"])] == want_episode:
			e_cur = i
	_show()


func _show() -> void:
	if settings.is_empty():
		return
	s_cur = posmod(s_cur, settings.size())
	var eps: Array = by_setting[settings[s_cur]]
	if eps.is_empty():
		return
	e_cur = posmod(e_cur, eps.size())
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
	var e: Dictionary = eps[e_cur]
	if not viewer.load_replay(data_dir.path_join(e["file"])):
		status_text = "can't load %s" % e["file"]
		return
	blows = []
	var ev: Array = viewer.replay.get("events", [])
	if ev.size() > 0:
		for s in ev[0].get("hand_strikes", []):
			blows.append({"t": float(s.get("t1", s.get("t0", 0.0))), "hand": s.get("hand", "l"),
				"smack": float(s.get("smack", 0.0)), "fist": bool(s.get("fist", false)),
				"body": s.get("region", "") in ["head", "torso"]})
	t = 0.0
	_aim_side()
	_update_list()


## Side on to the pair (A on the left), unless --yaw placed the camera.
func _aim_side() -> void:
	viewer.play_time = 0.0
	if viewer.pelvises.size() < 2:
		return
	var pa: Vector3 = viewer.pelvises[0].position
	var pb: Vector3 = viewer.pelvises[1].position
	var f: Vector3 = viewer.follow_point()
	cam_target = Vector3(f.x, 0.8, f.z)
	if side_set:
		return
	var dir := Vector3(pb.x - pa.x, 0.0, pb.z - pa.z).normalized()
	var n := Vector3(dir.z, 0.0, -dir.x)            # the side that has A on the left
	cam_yaw = atan2(n.z, n.x)


func _duration() -> float:
	if viewer == null or viewer.frames.is_empty():
		return 0.0
	return (viewer.frames.size() - 1) * viewer.dt


# ---------------------------------------------------------------------- frame

func _process(delta: float) -> void:
	var dur := _duration()
	if viewer and dur > 0.0:
		if not paused:
			t += delta * speed
			if t > dur + LOOP_PAUSE and shot.is_empty():
				t = 0.0
		viewer.play_time = minf(t, dur)
		var f: Vector3 = viewer.follow_point()
		cam_target = cam_target.lerp(Vector3(f.x, 0.8, f.z), 0.08)
	_update_camera()
	_update_hud()
	graph.queue_redraw()
	if shot.has("path") and dur > 0.0 and t >= minf(float(shot.get("at", 1.5)), dur):
		get_viewport().get_texture().get_image().save_png(shot["path"])
		shot.erase("path")
		get_tree().quit()


func _update_camera() -> void:
	var off := Vector3(cos(cam_pitch) * cos(cam_yaw), -sin(cam_pitch), cos(cam_pitch) * sin(cam_yaw)) * cam_dist
	cam.position = cam_target + off
	cam.look_at(cam_target, Vector3.UP)


func _hard_so_far() -> int:
	var n := 0
	for b in blows:
		if b["t"] <= t and b["body"] and not b["fist"] and b["smack"] >= BLOW:
			n += 1
	return n


func _update_hud() -> void:
	if settings.is_empty():
		hud_title.text = "STRIKE LAB"
		hud.text = status_text
		return
	var e: Dictionary = by_setting[settings[s_cur]][e_cur]
	hud_title.text = "STRIKE LAB  ·  %s  ·  %s seed %d  ·  %s" % [settings[s_cur], e["body"], int(e["seed"]),
		"PASS" if e["win"] else ("A LOST" if e.get("lost", false) else "FAIL")]
	var ends := ("  ·  ended: %s" % e["kimarite"]) if e.get("kimarite") else ""
	hud.text = "open blows on head / trunk %d (%d over 300 N so far)  ·  hardest %d N  ·  fists %d%s\nt %.2f / %.2f s%s  ·  ×%.2f\n← → episode · ↑ ↓ setting (same episode) · Space pause · R restart · [ ] speed · drag orbit · wheel zoom" % [
		int(e["open"]), _hard_so_far(), int(e["max_smack"]), int(e["fist"]), ends,
		minf(t, _duration()), _duration(), "  (paused)" if paused else "", speed]


func _update_list() -> void:
	var lines := PackedStringArray()
	for i in settings.size():
		var name: String = settings[i]
		var a: Dictionary = summary.get(name, {}).get("all", {})
		var eps: Array = by_setting[name]
		var wins := 0
		for e in eps:
			wins += int(e["win"])
		lines.append("%s %-22s here %d/%d%s" % ["▸" if i == s_cur else "  ", name, wins, eps.size(),
			("  search %d/%d" % [int(a["wins"]), int(a["n"])]) if a.has("wins") else ""])
	lines.append("")
	var eps: Array = by_setting[settings[s_cur]]
	for i in eps.size():
		var e: Dictionary = eps[i]
		lines.append("%s %-11s %d  %s  %4d N" % ["▸" if i == e_cur else "  ", e["body"], int(e["seed"]),
			"PASS" if e["win"] else "fail", int(e["max_smack"])])
	list_label.text = "\n".join(lines)


## Every strike A's hands land: a stem at its end up to its smack force, by hand, fists
## coral, limb hits faint; the 300 N line dashed; the playhead.
func _draw_graph() -> void:
	var r := Rect2(Vector2.ZERO, graph.size)
	graph.draw_rect(r, Color(Style.PAPER, 0.92))
	var dur := _duration()
	if dur <= 0.0:
		return
	var pad := Vector2(48, 14)
	var w := r.size.x - 2 * pad.x
	var h := r.size.y - 2 * pad.y
	var y_of := func(v: float) -> float: return pad.y + h * (1.0 - clampf(v, 0.0, TOP) / TOP)
	var x_of := func(time: float) -> float: return pad.x + w * clampf(time / dur, 0.0, 1.0)
	for v in [0.0, 1000.0, 2000.0]:
		var y: float = y_of.call(v)
		graph.draw_line(Vector2(pad.x, y), Vector2(pad.x + w, y), Color(Style.INK_SOFT, 0.25), 1.0)
		graph.draw_string(Style.font(700), Vector2(4, y + 5), "%d N" % int(v), HORIZONTAL_ALIGNMENT_LEFT, -1, 11, Style.INK_SOFT)
	var yb: float = y_of.call(BLOW)
	var x := pad.x
	while x < pad.x + w:
		graph.draw_line(Vector2(x, yb), Vector2(minf(x + 8.0, pad.x + w), yb), Style.INK, 1.5)
		x += 14.0
	graph.draw_string(Style.font(700), Vector2(4, yb + 5), "300", HORIZONTAL_ALIGNMENT_LEFT, -1, 11, Style.INK)
	for b in blows:
		var c: Color = Style.CORAL if b["fist"] else (Style.SKY if b["hand"] == "l" else Style.LILAC)
		if not b["body"]:
			c = Color(c, 0.3)
		var bx: float = x_of.call(b["t"])
		var by: float = y_of.call(b["smack"])
		graph.draw_line(Vector2(bx, y_of.call(0.0)), Vector2(bx, by), c.darkened(0.15), 3.0)
		graph.draw_circle(Vector2(bx, by), 5.0 if b["t"] <= t else 3.5, c.darkened(0.15))
	var px: float = x_of.call(t)
	graph.draw_line(Vector2(px, pad.y), Vector2(px, pad.y + h), Style.CORAL, 2.0)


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
	hud_title = Style.label("STRIKE LAB", 16, Style.INK, 800)
	hud = Style.label("", 13, Style.INK_SOFT, 600)
	lines.add_child(hud_title)
	lines.add_child(hud)
	pill.add_child(lines)
	ui.add_child(pill)

	var list_pill := PanelContainer.new()
	list_pill.add_theme_stylebox_override("panel", Style.with_shadow(Style.box(Style.PAPER, 16, Vector2(14, 10)), Vector2(0, 4), 0.08))
	list_pill.anchor_left = 1.0
	list_pill.anchor_right = 1.0
	list_pill.offset_left = -400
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
	graph.offset_top = -150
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
			KEY_RIGHT:
				e_cur += 1
				_show()
			KEY_LEFT:
				e_cur -= 1
				_show()
			KEY_DOWN:
				s_cur += 1
				_show()
			KEY_UP:
				s_cur -= 1
				_show()
			KEY_SPACE:
				paused = not paused
			KEY_R:
				t = 0.0
			KEY_BRACKETLEFT:
				speed = maxf(0.0625, speed * 0.5)
			KEY_BRACKETRIGHT:
				speed = minf(4.0, speed * 2.0)
