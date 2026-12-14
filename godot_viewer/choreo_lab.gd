extends Node3D
## The choreo lab: the pose follower's clips (sumo/choreo.py) played by a puppet that follows
## every pose exactly (IK straight into the joints, no physics: scripts/choreo_lab.py), for
## judging their timing and shapes. Not what a policy will do with them: balance, momentum
## and reach are not judged, though a hand, foot or head the IK can't bring to its target is
## flagged (coral in the timeline, "short" in the HUD).
## Each replay plays in main.tscn's viewer, embedded. The timeline under it has a lane per
## care group (filled while the pose sets it; grips dark when closed), the keyframes (a tick
## where each is reached, its move shaded before it) and the hip height asked.
##
##   godot --path godot_viewer res://choreo_lab.tscn -- [--data=/abs/dir] [--clip=shiko_l]
##        [--rerecord [--lift=K] [--speed=K] [--wrestler=ID | --body=NAME]]
##
## Without --data it plays runs/choreo_lab/ (recording it first, ~15 s, if it has no
## index.json, or with --rerecord).
## Ghosts (reach_ghosts.gd) mark each pose's exact targets, on the parts it sets: where the IK
## falls short, the ghost stands off from the part with a line to it. G cycles hands + feet + head,
## none, hands + feet.
## A clip from video (meta "choreo" "video", cut by choreo_lab.py) stands its footage beside the
## puppet on the clip's clock, life size (the person's box at the start as tall as the puppet
## then, the box's bottom on the clay), each view on a panel facing where its camera stood: the
## front view to the puppet's left as the front camera sees it, the side view behind its back as
## the side camera (at its right) sees it. 1 looks from the front, 2 from the side, 3 three
## quarters; O stands the panels behind the puppet instead (the person's middle on it: an
## overlay); V hides them.
## Keys: ← → (↑ ↓) clip · G ghosts · V video · O overlay · 1 2 3 views · Space pause · R restart · [ ] speed ·
## , . step (paused) · click / drag the timeline to scrub · drag orbit · wheel zoom.
## Still: `-- --shot=/abs/out.png [--at=S] [--clip=NAME] [--yaw=RAD --pitch=RAD --dist=M]
## [--view=front|side] [--video=0]`.

const Style = preload("res://style.gd")
const ReplayScene = preload("res://main.tscn")
const LOOP_PAUSE := 1.0        # s held past the end before looping
const SHORT_CM := 5.0          # a target missed by more than this is flagged
const PANEL_BACK := 1.0        # m behind the puppet the video panels stand (overlay)
const PANEL_BESIDE := 1.5      # m from the puppet to the person in a panel beside it
const PANEL_NEAR := 0.3        # m behind the puppet's middle a panel beside it stands
const PANEL_CACHE := 48        # decoded frames kept per panel
const LANE_NAMES := {"hand_l": "hand L", "hand_r": "hand R", "foot_l": "foot L", "foot_r": "foot R",
	"head": "head", "trunk": "trunk", "grip_l": "grip L", "grip_r": "grip R"}
# each care group's effector in the replay's "short" list (-1: none)
const LANE_EFFECTOR := {"hand_l": 0, "hand_r": 1, "foot_l": 2, "foot_r": 3, "head": 4}

var data_dir := ""
var want_clip := ""
var rerecord := false
var rec_args := PackedStringArray()
var shot := {}
var index := {}
var clips: Array = []
var cur := -1
var viewer: Node3D
var ch := {}                   # this replay's meta "choreo"
var t := 0.0
var speed := 1.0
var paused := false
var ghost_mode := 2             # reach_ghosts.gd: 0 none, 1 hands + feet, 2 + head
var scrubbing := false
var rec_pid := -1
var wait_t := 0.0
var status_text := ""
var video_on := true
var overlay := false           # panels behind the puppet, not beside it
var cam_shift := Vector3.ZERO  # added to the followed point (a view preset's: puppet and panel in frame)
var panels := {}               # view -> {mesh, mat, dir, frames, fps, cache, shown}

var cam: Camera3D
var cam_yaw := 0.75            # the puppet faces +x: three quarters from its front left
var cam_pitch := -0.15
var cam_dist := 4.8
var cam_target := Vector3(0, 0.6, 0)
var hud_title: Label
var hud: Label
var list_label: Label
var timeline: Control


func _ready() -> void:
	get_tree().root.theme = Style.theme()
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--data="):
			data_dir = arg.substr(7)
		elif arg.begins_with("--clip="):
			want_clip = arg.substr(7)
		elif arg == "--rerecord":
			rerecord = true
		elif arg.begins_with("--lift=") or arg.begins_with("--speed=") or arg.begins_with("--wrestler=") or arg.begins_with("--body="):
			var kv := arg.substr(2).split("=", true, 1)
			rec_args.append("--" + kv[0])
			rec_args.append(kv[1])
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
		elif arg.begins_with("--view="):
			_view_preset(arg.substr(7))
		elif arg == "--video=0":
			video_on = false
		elif arg == "--overlay":
			overlay = true
	if data_dir == "":
		data_dir = _repo().path_join("runs/choreo_lab")
	cam = Camera3D.new()
	cam.fov = 40.0
	add_child(cam)
	_build_ui()
	if rerecord or not FileAccess.file_exists(data_dir.path_join("index.json")):
		_record()
	else:
		_load_index()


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
	if FileAccess.file_exists(data_dir.path_join("index.json")):
		DirAccess.remove_absolute(data_dir.path_join("index.json"))
	var args := PackedStringArray(["-u", root.path_join("scripts/choreo_lab.py"), "--record", "--out", data_dir])
	args.append_array(rec_args)
	rec_pid = OS.create_process(py, args)
	status_text = "recording (scripts/choreo_lab.py --record) …" if rec_pid > 0 else "could not start %s" % py


func _load_index() -> void:
	var d = JSON.parse_string(FileAccess.get_file_as_string(data_dir.path_join("index.json")))
	if not (d is Dictionary) or d.get("type", "") != "choreo_lab":
		status_text = "not a choreo lab index: %s" % data_dir
		return
	index = d
	clips = d["clips"]
	status_text = ""
	var start := 0
	for i in clips.size():
		if clips[i]["name"] == want_clip or String(clips[i]["name"]).trim_suffix("_l").trim_suffix("_r") == want_clip:
			start = i
	_show(start)


func _show(i: int) -> void:
	if clips.is_empty():
		return
	cur = posmod(i, clips.size())
	if viewer:
		remove_child(viewer)
		viewer.queue_free()
	viewer = ReplayScene.instantiate()
	viewer.embedded = true
	viewer.reach_mode = ghost_mode         # the pose's exact targets (reach_ghosts.gd), B / G cycles
	viewer.dust_off = true                 # (its feet are set, not slid: no dust)
	for n in ["Gyoji", "Gyoji2"]:          # no referee in the lab
		var g := viewer.get_node_or_null(n)
		if g:
			viewer.remove_child(g)
			g.free()
	add_child(viewer)
	var e: Dictionary = clips[cur]
	if not viewer.load_replay(data_dir.path_join(e["file"])):
		status_text = "can't load %s" % e["file"]
		return
	ch = viewer.replay.get("meta", {}).get("choreo", {})
	t = 0.0
	_build_panels()
	_update_list()


func _duration() -> float:
	if viewer == null or viewer.frames.is_empty():
		return 0.0
	return (viewer.frames.size() - 1) * viewer.dt


func _frame() -> int:
	var m: Array = ch.get("mask", [])
	if m.is_empty() or viewer == null:
		return 0
	return clampi(int(round(t / viewer.dt)), 0, m.size() - 1)


# ---------------------------------------------------------------------- frame

func _process(delta: float) -> void:
	if rec_pid > 0:
		wait_t += delta
		if FileAccess.file_exists(data_dir.path_join("index.json")) and not OS.is_process_running(rec_pid):
			rec_pid = -1
			_load_index()
		elif not OS.is_process_running(rec_pid):
			rec_pid = -1
			status_text = "recording failed (run scripts/choreo_lab.py --record)"
		else:
			status_text = "recording (scripts/choreo_lab.py --record) … %.0f s" % wait_t
	var dur := _duration()
	if viewer and dur > 0.0:
		if not paused and not scrubbing:
			t += delta * speed
			if t > dur + LOOP_PAUSE and shot.is_empty():
				t = 0.0
		viewer.play_time = minf(t, dur)
		_update_panels()
		var f: Vector3 = viewer.follow_point()
		var aim := Vector3(f.x, 0.6, f.z) + (cam_shift if not panels.is_empty() and video_on and not overlay else Vector3.ZERO)
		cam_target = cam_target.lerp(aim, 0.08)   # (low: the timeline covers the bottom)
	_update_camera()
	_update_hud()
	timeline.queue_redraw()
	if shot.has("path") and dur > 0.0 and t >= float(shot.get("at", 2.5)):
		get_viewport().get_texture().get_image().save_png(shot["path"])
		shot.erase("path")
		get_tree().quit()


func _update_camera() -> void:
	var off := Vector3(cos(cam_pitch) * cos(cam_yaw), -sin(cam_pitch), cos(cam_pitch) * sin(cam_yaw)) * cam_dist
	cam.position = cam_target + off
	cam.look_at(cam_target, Vector3.UP)


func _key_at(time: float) -> int:
	## The keyframe being moved into or held (as Sequence._at): the first not yet reached.
	var keys: Array = ch.get("keys", [])
	for k in keys.size():
		if time < float(keys[k]["t"]):
			return k
	return keys.size() - 1


func _update_hud() -> void:
	if clips.is_empty() or cur < 0 or ch.is_empty():
		hud_title.text = "CHOREO LAB"
		hud.text = status_text
		return
	var i := _frame()
	var keys: Array = ch["keys"]
	var k := _key_at(t)
	var key: Dictionary = keys[k] if k >= 0 else {}
	var moving := not key.is_empty() and t >= float(key["t"]) - float(key["move"]) and t < float(key["t"])
	var phase := ("moving into key %d / %d" if moving else "holding (key %d / %d next)") % [k + 1, keys.size()]
	if t >= float(keys[-1]["t"]):
		phase = "standing after the last key"
	var grips := PackedStringArray()
	var g: Array = ch["grip"][i]
	for s in 2:
		if float(g[s]) >= 0.0:
			grips.append("%s %s" % ["L" if s == 0 else "R", "closed" if float(g[s]) > 0.5 else "open"])
	var shorts := PackedStringArray()
	var sh: Array = ch["short"][i]
	var names: Array = ch["effectors"]
	for e in sh.size():
		if float(sh[e]) > SHORT_CM:
			shorts.append("%s %.0f cm" % [String(names[e]).replace("_", " "), float(sh[e])])
	hud_title.text = "CHOREO LAB  ·  %s  ·  puppet (exact poses, no physics)%s" % [ch["name"],
		("  ·  video frame %d" % _video_frame()) if not panels.is_empty() and video_on else ""]
	hud.text = "t %.2f / %.2f s%s  ·  ×%.2f  ·  %s\nhips %.2f of standing%s%s\n%s  ·  lift %s speed %s\n← → clip · Space pause · R restart · [ ] speed · , . step · G ghosts · V video · O overlay · 1 2 3 views · click the timeline to scrub" % [
		minf(t, _duration()), _duration(), "  (paused)" if paused else "", speed, phase,
		float(ch["height"][i]),
		("  ·  grip " + ", ".join(grips)) if not grips.is_empty() else "",
		("  ·  short: " + ", ".join(shorts)) if not shorts.is_empty() else "",
		index.get("who", ""), str(index.get("lift", 1)), str(index.get("speed", 1))]


func _update_list() -> void:
	var lines := PackedStringArray()
	for i in clips.size():
		var e: Dictionary = clips[i]
		lines.append("%s %-14s %5.1f s  %2d keys" % ["▸" if i == cur else "  ", e["name"], float(e["length"]), int(e["keys"])])
	list_label.text = "\n".join(lines)


# ---------------------------------------------------------------------- video panels

func _build_panels() -> void:
	for v in panels.values():
		v["mesh"].queue_free()
	panels.clear()
	var vids: Dictionary = ch.get("video", {})
	for view in vids:
		var v: Dictionary = vids[view]
		var size := Vector2(float(v["size"][0]), float(v["size"][1]))
		# metres a pixel: the person's box at the start as tall as the puppet then
		var box: Array = v.get("box0", [0.0, 0.0, size.x, size.y])
		var clay := float(v.get("clay", size.y))
		var mpp := float(ch.get("top", 1.8)) / maxf(clay - float(box[1]), 1.0)
		var cx := float(v.get("cx", size.x * 0.5))
		var quad := QuadMesh.new()
		quad.size = size * mpp
		var mat := StandardMaterial3D.new()
		mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		mat.disable_fog = true
		mat.cull_mode = BaseMaterial3D.CULL_BACK      # (from behind it would read mirrored)
		var mesh := MeshInstance3D.new()
		mesh.mesh = quad
		mesh.material_override = mat
		mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		# the panel's middle, along its width (u) and up: the person's middle on the puppet, the clay line on the clay
		var u := (size.x * 0.5 - cx) * mpp
		var up := (clay - size.y * 0.5) * mpp
		var back := PANEL_BACK if overlay else PANEL_NEAR
		var aside := 0.0 if overlay else PANEL_BESIDE
		if view == "front":       # that camera stood in front (+x) looking back: the panel faces +x, its u along -z
			mesh.rotation = Vector3(0, PI / 2, 0)
			mesh.position = Vector3(-back, up, -u - aside)      # (beside: to the puppet's left, -z)
		else:                     # the side camera at the puppet's right (+z) looking across: faces +z, u along +x
			mesh.position = Vector3(u - aside, up, -back)       # (beside: behind its back, -x)
		mesh.visible = video_on
		add_child(mesh)
		panels[view] = {"mesh": mesh, "mat": mat, "dir": data_dir.path_join(v["dir"]), "frames": int(v["frames"]),
			"fps": float(v["fps"]), "cache": {}, "order": [], "shown": -1}


func _update_panels() -> void:
	for view in panels:
		var p: Dictionary = panels[view]
		p["mesh"].visible = video_on
		if not video_on:
			continue
		var f := clampi(int(round(t * float(p["fps"]))), 0, int(p["frames"]) - 1)
		if f == int(p["shown"]):
			continue
		var cache: Dictionary = p["cache"]
		if not cache.has(f):
			var img := Image.load_from_file(String(p["dir"]).path_join("%04d.jpg" % (f + 1)))
			if img == null:
				continue
			cache[f] = ImageTexture.create_from_image(img)
			p["order"].append(f)
			if p["order"].size() > PANEL_CACHE:
				cache.erase(p["order"].pop_front())
		p["mat"].albedo_texture = cache[f]
		p["shown"] = f


func _video_frame() -> int:
	for view in panels:
		return clampi(int(round(t * float(panels[view]["fps"]))), 0, int(panels[view]["frames"]) - 1) + 1
	return -1


func _view_preset(which: String) -> void:
	match which:
		"front", "1":
			cam_yaw = 0.0
			cam_pitch = -0.02
			cam_shift = Vector3(0, 0, -PANEL_BESIDE * 0.5)
		"side", "2":
			cam_yaw = PI / 2
			cam_pitch = -0.02
			cam_shift = Vector3(-PANEL_BESIDE * 0.5, 0, 0)
		_:
			cam_yaw = 0.75
			cam_pitch = -0.15
			cam_shift = Vector3.ZERO


# ---------------------------------------------------------------------- timeline

const TL_PAD := Vector2(70, 10)
const TL_LANE := 13.0
const TL_HEIGHT_H := 34.0


func _tl_x(time: float) -> float:
	var w := timeline.size.x - TL_PAD.x - 16.0
	return TL_PAD.x + w * clampf(time / maxf(_duration(), 0.001), 0.0, 1.0)


## A lane per care group (filled while the pose sets it, coral where the IK falls more than
## SHORT_CM short, grips dark while closed), keyframes (tick where reached, the move before it
## shaded), the hip height curve under them, and the playhead.
func _draw_timeline() -> void:
	var r := Rect2(Vector2.ZERO, timeline.size)
	timeline.draw_rect(r, Color(Style.PAPER, 0.94))
	if ch.is_empty() or viewer == null:
		return
	var groups: Array = ch["groups"]
	var mask: Array = ch["mask"]
	var n := mask.size()
	var font := Style.font(700)
	var lanes_bottom := TL_PAD.y + TL_LANE * groups.size()
	var keys: Array = ch["keys"]
	# moves shaded, across every lane
	for key in keys:
		var x0 := _tl_x(float(key["t"]) - float(key["move"]))
		var x1 := _tl_x(float(key["t"]))
		timeline.draw_rect(Rect2(x0, TL_PAD.y, maxf(x1 - x0, 1.0), lanes_bottom - TL_PAD.y + TL_HEIGHT_H), Color(Style.GRAY_3, 0.22))
	for gi in groups.size():
		var gname: String = groups[gi]
		var y := TL_PAD.y + TL_LANE * gi
		timeline.draw_string(font, Vector2(8, y + TL_LANE - 3), LANE_NAMES.get(gname, gname), HORIZONTAL_ALIGNMENT_LEFT, -1, 11, Style.INK_SOFT)
		var eff: int = LANE_EFFECTOR.get(gname, -1)
		var grip_side := 0 if gname == "grip_l" else (1 if gname == "grip_r" else -1)
		var k := 0
		while k < n:
			# runs of one look
			var look := _lane_look(gi, eff, grip_side, k)
			var k1 := k + 1
			while k1 < n and _lane_look(gi, eff, grip_side, k1) == look:
				k1 += 1
			if look > 0:
				var col: Color = [Color.TRANSPARENT, Style.SKY, Style.CORAL, Style.INK_SOFT][look]
				var xa := _tl_x(k * viewer.dt)
				var xb := _tl_x(k1 * viewer.dt)
				timeline.draw_rect(Rect2(xa, y + 2, maxf(xb - xa, 1.0), TL_LANE - 4), col)
			k = k1
	# keyframe ticks
	for key in keys:
		var x := _tl_x(float(key["t"]))
		timeline.draw_line(Vector2(x, TL_PAD.y), Vector2(x, lanes_bottom + TL_HEIGHT_H), Style.INK, 1.5)
	# hip height (0.5 .. 1 of standing)
	var hy0 := lanes_bottom + 4.0
	var hh := TL_HEIGHT_H - 8.0
	timeline.draw_string(font, Vector2(8, hy0 + hh * 0.5 + 4), "hips", HORIZONTAL_ALIGNMENT_LEFT, -1, 11, Style.INK_SOFT)
	var hts: Array = ch["height"]
	var pts := PackedVector2Array()
	var step := maxi(1, n / 600)
	for k in range(0, n, step):
		var h := clampf(float(hts[k]), 0.5, 1.0)
		pts.append(Vector2(_tl_x(k * viewer.dt), hy0 + hh * (1.0 - (h - 0.5) / 0.5)))
	if pts.size() > 1:
		timeline.draw_polyline(pts, Style.INK, 2.0, true)
	# playhead
	var px := _tl_x(t)
	timeline.draw_line(Vector2(px, 4), Vector2(px, r.size.y - 4), Style.CORAL, 2.0)


## 0 off, 1 set, 2 set but the IK falls short, 3 a grip closed.
func _lane_look(gi: int, eff: int, grip_side: int, k: int) -> int:
	if int(ch["mask"][k][gi]) == 0:
		return 0
	if grip_side >= 0:
		return 3 if float(ch["grip"][k][grip_side]) > 0.5 else 1
	if eff >= 0 and float(ch["short"][k][eff]) > SHORT_CM:
		return 2
	return 1


func _timeline_input(event: InputEvent) -> void:
	if event is InputEventMouseButton and event.button_index == MOUSE_BUTTON_LEFT:
		scrubbing = event.pressed
	if scrubbing and (event is InputEventMouseButton or event is InputEventMouseMotion):
		var w := timeline.size.x - TL_PAD.x - 16.0
		t = clampf((event.position.x - TL_PAD.x) / w, 0.0, 1.0) * _duration()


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
	hud_title = Style.label("CHOREO LAB", 16, Style.INK, 800)
	hud = Style.label("", 13, Style.INK_SOFT, 600)
	lines.add_child(hud_title)
	lines.add_child(hud)
	pill.add_child(lines)
	ui.add_child(pill)

	var list_pill := PanelContainer.new()
	list_pill.add_theme_stylebox_override("panel", Style.with_shadow(Style.box(Style.PAPER, 16, Vector2(14, 10)), Vector2(0, 4), 0.08))
	list_pill.anchor_left = 1.0
	list_pill.anchor_right = 1.0
	list_pill.offset_left = -290
	list_pill.offset_right = -22
	list_pill.offset_top = 18
	list_pill.mouse_filter = Control.MOUSE_FILTER_IGNORE
	list_label = Style.label("", 12, Style.INK, 600)
	var mono := SystemFont.new()
	mono.font_names = PackedStringArray(["Consolas", "DejaVu Sans Mono", "monospace"])
	list_label.add_theme_font_override("font", mono)
	list_pill.add_child(list_label)
	ui.add_child(list_pill)

	timeline = Control.new()
	timeline.anchor_left = 0.0
	timeline.anchor_right = 1.0
	timeline.anchor_top = 1.0
	timeline.anchor_bottom = 1.0
	timeline.offset_left = 22
	timeline.offset_right = -22
	timeline.offset_top = -(TL_PAD.y * 2 + TL_LANE * 8 + TL_HEIGHT_H) - 18
	timeline.offset_bottom = -18
	timeline.mouse_filter = Control.MOUSE_FILTER_STOP
	timeline.draw.connect(_draw_timeline)
	timeline.gui_input.connect(_timeline_input)
	ui.add_child(timeline)


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseMotion and (event.button_mask & MOUSE_BUTTON_MASK_LEFT):
		cam_yaw += event.relative.x * 0.01
		cam_pitch = clampf(cam_pitch - event.relative.y * 0.01, -1.4, 0.3)
	elif event is InputEventMouseButton and event.pressed:
		if event.button_index == MOUSE_BUTTON_WHEEL_UP:
			cam_dist = maxf(1.5, cam_dist * 0.9)
		elif event.button_index == MOUSE_BUTTON_WHEEL_DOWN:
			cam_dist = minf(30.0, cam_dist * 1.1)
	elif event is InputEventKey and event.pressed:
		match event.keycode:
			KEY_RIGHT, KEY_DOWN:
				if not event.echo:
					_show(cur + 1)
			KEY_LEFT, KEY_UP:
				if not event.echo:
					_show(cur - 1)
			KEY_SPACE:
				paused = not paused
			KEY_G, KEY_B:
				ghost_mode = (ghost_mode + 1) % 3
				if viewer and viewer.icons and viewer.icons.reach:
					viewer.icons.reach.set_mode(ghost_mode)
				if viewer:
					viewer.reach_mode = ghost_mode
			KEY_R:
				t = 0.0
			KEY_V:
				video_on = not video_on
			KEY_O:
				overlay = not overlay
				_build_panels()
			KEY_1, KEY_2, KEY_3:
				_view_preset(str(event.keycode - KEY_0))
			KEY_BRACKETLEFT:
				speed = maxf(0.0625, speed * 0.5)
			KEY_BRACKETRIGHT:
				speed = minf(4.0, speed * 2.0)
			KEY_COMMA:
				paused = true
				t = maxf(0.0, t - (viewer.dt if viewer else 0.02))
			KEY_PERIOD:
				paused = true
				t = minf(_duration(), t + (viewer.dt if viewer else 0.02))
