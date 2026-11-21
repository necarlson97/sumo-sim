extends Node3D
## The shikiri lab: every roster wrestler set down in shikiri and held there with
## no policy (joint targets frozen, braced), side by side, from a recording made by
## scripts/shikiri_lab.py --record. O swaps between each body's balanced pose
## (data/shikiri_postures.json, what training and bouts start in) and the old
## fixed one (stages.SHIKIRI_POSE).
##
##   godot --path godot_viewer res://shikiri_lab.tscn -- [--data=/abs/rec.json] [--eval] [--old]
##
## Without --data it plays runs/shikiri_lab.json (runs/shikiri_lab_eval.json with
## --eval: the five eval bodies), recording it first (~1 min) if it isn't there;
## --rerecord makes a fresh one (after a new table).
## Over each wrestler: name, size, and the held count over the lab's 8 noisy starts
## (this is the noise-free one); the label turns coral once anything but the soles
## touches the clay.
## Keys: O old / new pose · Space pause · R restart · drag orbit · wheel zoom.
## Still: `-- --shot=/abs/out.png [--at=S] [--old] [--yaw=RAD --pitch=RAD --dist=M]`.

const Style = preload("res://style.gd")

const COLS := 7
const SPACING := 2.1           # m between wrestlers
const PAUSE := 1.0             # s held on the last frame before looping

var data_path := ""
var eval_only := false
var rerecord := false
var kind := "new"
var shot := {}
var rec := {}
var wrestlers: Array = []      # {root, bodies, name, info, w}
var t := 0.0
var paused := false
var rec_pid := -1
var wait_t := 0.0

var cam: Camera3D
var cam_yaw := 1.2
var cam_pitch := -0.32
var cam_dist := 16.0
var cam_target := Vector3.ZERO
var hud_title: Label
var hud: Label
var status_text := ""


func _ready() -> void:
	get_tree().root.theme = Style.theme()
	var cam_set := false
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--data="):
			data_path = arg.substr(7)
		elif arg == "--eval":
			eval_only = true
		elif arg == "--rerecord":
			rerecord = true
		elif arg == "--old":
			kind = "old"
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
			cam_set = true
	var root := _repo()
	if data_path == "":
		data_path = root.path_join("runs/shikiri_lab_eval.json" if eval_only else "runs/shikiri_lab.json")
	_build_environment()
	_build_ui()
	if eval_only and not cam_set:
		cam_dist = 8.0
	if rerecord or not FileAccess.file_exists(data_path):
		_record()
	else:
		_load()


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
	if FileAccess.file_exists(data_path):
		DirAccess.remove_absolute(data_path)
	var args := PackedStringArray(["-u", root.path_join("scripts/shikiri_lab.py"), "--record", data_path])
	if eval_only:
		args.append("--eval")
	rec_pid = OS.create_process(py, args)
	status_text = "recording (scripts/shikiri_lab.py --record, ~1 min) …" if rec_pid > 0 else "could not start %s" % py


func _load() -> void:
	var f := FileAccess.open(data_path, FileAccess.READ)
	if f == null:
		status_text = "can't read %s" % data_path
		return
	var d = JSON.parse_string(f.get_as_text())
	if not (d is Dictionary) or d.get("type", "") != "shikiri_lab":
		status_text = "not a shikiri lab recording: %s" % data_path
		return
	rec = d
	status_text = ""
	_build_wrestlers()
	t = 0.0


# ---------------------------------------------------------------------- wrestlers

func _build_wrestlers() -> void:
	for w in wrestlers:
		w["root"].queue_free()
		w["name"].queue_free()
		w["info"].queue_free()
	wrestlers.clear()
	var list: Array = rec["wrestlers"]
	var hs: Array = []
	var ms: Array = []
	for w in list:
		hs.append(float(w["height"]))
		ms.append(float(w["mass"]))
	var cols := mini(COLS, list.size())
	var rows := int(ceil(float(list.size()) / cols))
	for i in list.size():
		var w: Dictionary = list[i]
		var r := i / cols
		var c := i % cols
		var root := Node3D.new()
		# rows run back (-X, away from the camera's default side), columns across (Z)
		root.position = Vector3(-(r - (rows - 1) * 0.5) * SPACING, 0.0, (c - (cols - 1) * 0.5) * SPACING)
		add_child(root)
		var skin: Color
		if w.get("skin") is Array:
			skin = Color(w["skin"][0], w["skin"][1], w["skin"][2])
		else:
			skin = Style.size_skin(_t(float(w["height"]), hs), _t(float(w["mass"]), ms))
		var belt: Color = Color(w["belt"][0], w["belt"][1], w["belt"][2]) if w.get("belt") is Array else Style.complement(skin)
		var bodies: Array = []
		for bname in w["bodies"]:
			var n := Node3D.new()
			n.name = bname
			root.add_child(n)
			bodies.append(n)
		var head := 0
		for bi in w["bodies"].size():
			if String(w["bodies"][bi]).ends_with("_head"):
				head = bi
		for g in w["geoms"]:
			var col := belt if String(g["name"]).ends_with("mawashi") else skin
			g["rgba"] = [col.r, col.g, col.b, 1.0]
			bodies[int(g["body"])].add_child(Style.geom_mesh(g))
		var name := _label3d(Style.font(900), 30)
		name.text = "%s  ·  %.0f cm %.0f kg" % [w["name"], float(w["height"]) * 100.0, float(w["mass"])]
		var info := _label3d(Style.font(700), 24)
		wrestlers.append({"root": root, "bodies": bodies, "name": name, "info": info, "w": w, "head": head})
	cam_target = Vector3(0, 0.5, 0)
	_apply()


func _t(x: float, xs: Array) -> float:
	var lo: float = xs.min()
	var hi: float = xs.max()
	return 0.5 if hi <= lo else (x - lo) / (hi - lo)


func _label3d(font: Font, size: int) -> Label3D:
	var l := Label3D.new()
	l.font = font
	l.font_size = size
	l.pixel_size = 0.004
	l.modulate = Style.INK
	l.outline_modulate = Style.PAPER
	l.outline_size = 18
	l.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	l.no_depth_test = true
	l.render_priority = 12
	l.outline_render_priority = 11
	add_child(l)
	return l


func _v3(a: Array) -> Vector3:
	return Vector3(a[0], a[1], a[2])


func _apply() -> void:
	if rec.is_empty():
		return
	var dt := float(rec["dt"])
	for w in wrestlers:
		var run: Dictionary = w["w"]["runs"][kind]
		var frames: Array = run["frames"]
		var i := clampi(int(t / dt), 0, frames.size() - 1)
		var f: Dictionary = frames[i]
		var ps: Array = f["p"]
		var qs: Array = f["q"]
		for bi in w["bodies"].size():
			var q: Array = qs[bi]
			w["bodies"][bi].transform = Transform3D(Basis(Quaternion(q[0], q[1], q[2], q[3])), _v3(ps[bi]))
		var head: Vector3 = w["root"].position + _v3(ps[w["head"]])
		# labels stay at standing head height so a fall doesn't drag them down
		var top := Vector3(head.x, maxf(head.y, 1.1), head.z)
		w["name"].position = top + Vector3(0, 0.42, 0)
		w["info"].position = top + Vector3(0, 0.30, 0)
		var down: bool = run["down"][i]
		var txt := "held %d/%d" % [int(run["held"]), int(run["of"])]
		if down:
			var parts: Array = run["touched"]
			txt += "  ·  down at %.1f s (%s)" % [float(run["at"]), ", ".join(parts.map(func(s): return String(s).trim_prefix("a_"))).substr(0, 40)]
		w["info"].text = txt
		w["info"].modulate = Style.CORAL.darkened(0.15) if down else Style.INK_SOFT
		w["name"].modulate = Style.CORAL.darkened(0.15) if down else Style.INK


func _process(delta: float) -> void:
	if rec_pid > 0:
		wait_t += delta
		if FileAccess.file_exists(data_path):
			rec_pid = -1
			_load()
		elif not OS.is_process_running(rec_pid):
			rec_pid = -1
			status_text = "recording failed (run scripts/shikiri_lab.py --record %s)" % data_path
		else:
			status_text = "recording (scripts/shikiri_lab.py --record, ~1 min) … %.0f s" % wait_t
	if not rec.is_empty() and not paused:
		t += delta
		if t > float(rec["seconds"]) + PAUSE:
			t = 0.0
		_apply()
	_update_camera()
	_update_hud()
	if shot.has("path") and not rec.is_empty() and t >= float(shot.get("at", 4.0)):
		get_viewport().get_texture().get_image().save_png(shot["path"])
		shot.erase("path")
		get_tree().quit()


func _update_camera() -> void:
	var off := Vector3(cos(cam_pitch) * cos(cam_yaw), -sin(cam_pitch), cos(cam_pitch) * sin(cam_yaw)) * cam_dist
	cam.position = cam_target + off
	cam.look_at(cam_target, Vector3.UP)
	var px := 0.004 * clampf(cam_dist / 12.0, 0.6, 1.8)
	for w in wrestlers:
		w["name"].pixel_size = px
		w["info"].pixel_size = px


func _update_hud() -> void:
	var title := "SHIKIRI LAB  ·  " + ("balanced pose per body" if kind == "new" else "old fixed pose")
	hud_title.text = title
	if rec.is_empty():
		hud.text = status_text
		return
	var dt := float(rec["dt"])
	var down := 0
	var held := 0
	var of := 0
	for w in wrestlers:
		var run: Dictionary = w["w"]["runs"][kind]
		var i := clampi(int(t / dt), 0, run["down"].size() - 1)
		if run["down"][i]:
			down += 1
		held += int(run["held"])
		of += int(run["of"])
	hud.text = "t %.1f / %.0f s%s  ·  down %d/%d  ·  held %d/%d over 8 noisy starts each\nno policy: joint targets frozen at effort %.1f  ·  %s\nO old / new pose · Space pause · R restart · drag orbit · wheel zoom" % [
		minf(t, float(rec["seconds"])), float(rec["seconds"]), "  (paused)" if paused else "", down, wrestlers.size(),
		held, of, float(rec.get("effort", 1.0)), rec.get("table", "")]


# ---------------------------------------------------------------------- scene

func _build_environment() -> void:
	var env := WorldEnvironment.new()
	env.environment = Style.environment()
	add_child(env)
	add_child(Style.sun())
	cam = Camera3D.new()
	cam.fov = 45.0
	add_child(cam)
	var ground := MeshInstance3D.new()
	var pm := PlaneMesh.new()
	pm.size = Vector2(80, 80)
	ground.mesh = pm
	var gm := ShaderMaterial.new()
	gm.shader = load("res://walk_lab_ground.gdshader")
	gm.render_priority = -120
	gm.set_shader_parameter("fade_to", Style.HORIZON)
	gm.set_shader_parameter("centre", Vector2.ZERO)
	ground.material_override = gm
	add_child(ground)
	var paper := CanvasLayer.new()
	paper.layer = 0
	var grain := ColorRect.new()
	grain.set_anchors_preset(Control.PRESET_FULL_RECT)
	grain.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var pmat := ShaderMaterial.new()
	pmat.shader = load("res://paper.gdshader")
	grain.material = pmat
	paper.add_child(grain)
	add_child(paper)


func _build_ui() -> void:
	var ui := CanvasLayer.new()
	ui.layer = 1
	add_child(ui)
	var pill := PanelContainer.new()
	pill.add_theme_stylebox_override("panel", Style.with_shadow(Style.box(Style.PAPER, 20, Vector2(18, 10)), Vector2(0, 4), 0.08))
	pill.position = Vector2(22, 18)
	pill.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var lines := VBoxContainer.new()
	lines.add_theme_constant_override("separation", 0)
	hud_title = Style.label("SHIKIRI LAB", 16, Style.INK, 800)
	hud = Style.label("", 13, Style.INK_SOFT, 600)
	lines.add_child(hud_title)
	lines.add_child(hud)
	pill.add_child(lines)
	ui.add_child(pill)


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseMotion and (event.button_mask & MOUSE_BUTTON_MASK_LEFT):
		cam_yaw += event.relative.x * 0.01
		cam_pitch = clampf(cam_pitch - event.relative.y * 0.01, -1.4, -0.05)
	elif event is InputEventMouseButton and event.pressed:
		if event.button_index == MOUSE_BUTTON_WHEEL_UP:
			cam_dist = maxf(2.0, cam_dist * 0.9)
		elif event.button_index == MOUSE_BUTTON_WHEEL_DOWN:
			cam_dist = minf(60.0, cam_dist * 1.1)
	elif event is InputEventKey and event.pressed and not event.echo:
		match event.keycode:
			KEY_O:
				kind = "old" if kind == "new" else "new"
				t = 0.0
				_apply()
			KEY_SPACE:
				paused = not paused
			KEY_R:
				t = 0.0
				_apply()
