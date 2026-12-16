extends Node3D
## The choreo lab: the pose follower's clips (sumo/choreo.py) played by a puppet that follows
## every pose exactly (IK straight into the joints, no physics: scripts/choreo_lab.py), for
## judging their timing and shapes. Not what a policy will do with them: balance, momentum
## and reach are not judged, though a hand, foot or head the IK can't bring to its target is
## flagged (coral in the timeline, "short" in the HUD).
## Each replay plays in main.tscn's viewer, embedded. The timeline under it has a lane per
## care group (filled while the pose sets it; grips dark when closed), the keyframes (a tick
## where each is reached, its move shaded before it; a clip built from editable curves,
## scripts/choreo_curves.py: each group's keys as diamonds in its lane) and the hip height asked.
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
## Editing (`-- --edit=NAME [--port=8767]`): a clip's curves (data/choreo_mocap/NAME.curves.json), through
## scripts/choreo_edit.py --serve (started here if nothing listens), which re-poses the puppet after each
## edit. Click a diamond: its key (playhead there, paused); a hand, foot or head key's coral ball drags its
## target (Shift: up / down), the group's path and other keys drawn; drag a diamond sideways: its time. The
## panel: the key's channels, add (K), delete (Del), flat / smooth (F / S), hold (H: the key takes the one
## before's values, both flat: a planted foot), undo (Ctrl+Z), save (Ctrl+S); grounded curves' points (and the
## pelvis, its keys on the hips row) are in the ground frame;
## ← → step through the group's keys. Tests: `--select=hand_l:6 --edit-ops=/abs/ops.json` (choreo_edit.py's ops).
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

# editing a clip's curves (--edit=NAME: scripts/choreo_edit.py --serve)
const POINT_GROUPS := ["hand_l", "hand_r", "foot_l", "foot_r", "head", "pelvis"]
const DIAMOND_PICK := 7.0      # px from a diamond a click selects it
const HANDLE_PICK := 18.0      # px from the handle a press grabs it
var edit_name := ""
var edit_port := 8767
var etcp := StreamPeerTCP.new()
var server_pid := -1
var rx := PackedByteArray()
var connect_wait := 0.0
var connect_tries := 0
var e_curves := {}             # group -> keys [t, values, slopes]
var e_units := {}
var e_channels := {}
var e_heading: Array = []      # per frame [x, y, z, yaw] (MuJoCo world): a point key's frame
var e_rate := 30.0
var e_ground := false          # grounded curves: points in the ground frame (origin e_ground_o, facing +x)
var e_ground_o := Vector2.ZERO
var e_state := {}              # the server's last answer's dirty, edited, undo, msg
var busy := false
var queue: Array = []
var edit_ops: Array = []       # --edit-ops: sent after the first answer (tests)
var sel_group := ""
var sel_i := -1
var want_select := ""
var diamonds: Array = []       # [centre, group, i] as drawn
var key_drag := false
var key_drag_moved := false
var key_drag_x0 := 0.0
var key_drag_t := 0.0
var handle_drag := false
var drag_plane := Plane()
var drag_start := Vector3.ZERO
var handle: MeshInstance3D
var path_dots: Array = []
var edit_title: Label
var edit_rows: VBoxContainer
var edit_status: Label
var spins: Array = []
var spin_lock := false
var shot_wait := 0

var cam: Camera3D
var cam_yaw := 0.75           # the puppet faces +x: three quarters from its front left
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
		elif arg.begins_with("--edit="):
			edit_name = arg.substr(7)
		elif arg.begins_with("--port="):
			edit_port = int(arg.substr(7))
		elif arg.begins_with("--select="):
			want_select = arg.substr(9)
		elif arg.begins_with("--edit-ops="):
			var ops = JSON.parse_string(FileAccess.get_file_as_string(arg.substr(11)))
			if ops is Array:
				edit_ops = ops
	if data_dir == "":
		data_dir = _repo().path_join("runs/choreo_lab")
	cam = Camera3D.new()
	cam.fov = 40.0
	add_child(cam)
	_build_ui()
	if edit_name != "":
		_build_edit_ui()
		status_text = "connecting to scripts/choreo_edit.py …"
		etcp.connect_to_host("127.0.0.1", edit_port)
	elif rerecord or not FileAccess.file_exists(data_dir.path_join("index.json")):
		_record()
	else:
		_load_index()


func _repo() -> String:
	return ProjectSettings.globalize_path("res://").path_join("..").simplify_path()


func _notification(what: int) -> void:
	if what == NOTIFICATION_WM_CLOSE_REQUEST or what == NOTIFICATION_PREDELETE:
		if rec_pid > 0 and OS.is_process_running(rec_pid):
			OS.kill(rec_pid)
		if etcp.get_status() == StreamPeerTCP.STATUS_CONNECTED:
			etcp.put_data(('{"op":"quit"}\n').to_utf8_buffer())
		if server_pid > 0 and OS.is_process_running(server_pid):
			OS.kill(server_pid)
			server_pid = -1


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
	if edit_name != "":
		_poll_edit(delta)
	var dur := _duration()
	if viewer and dur > 0.0:
		if not paused and not scrubbing and not key_drag:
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
	if edit_name != "":
		_update_handle()
		_update_edit_status()
	timeline.queue_redraw()
	if edit_name != "" and shot.has("path"):
		# a still while editing: once every op is answered, at --at
		if dur > 0.0 and not busy and queue.is_empty() and edit_ops.is_empty():
			paused = true
			t = float(shot.get("at", t))
			shot_wait += 1
			if shot_wait > 4:
				get_viewport().get_texture().get_image().save_png(shot["path"])
				shot.erase("path")
				get_tree().quit()
		return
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
	hud.text = "t %.2f / %.2f s%s  ·  ×%.2f  ·  %s\nhips %.2f of standing%s%s\n%s  ·  lift %s speed %s\n%s" % [
		minf(t, _duration()), _duration(), "  (paused)" if paused else "", speed, phase,
		float(ch["height"][i]),
		("  ·  grip " + ", ".join(grips)) if not grips.is_empty() else "",
		("  ·  short: " + ", ".join(shorts)) if not shorts.is_empty() else "",
		index.get("who", ""), str(index.get("lift", 1)), str(index.get("speed", 1)),
		("click a diamond: its key · drag the ball: move it (Shift: up / down) · drag a diamond: its time\n← → keys · K add · Del delete · F flat · S smooth · H hold · Ctrl+Z undo · Ctrl+S save · Space · , . · G · V"
			if edit_name != "" else "← → clip · Space pause · R restart · [ ] speed · , . step · G ghosts · V video · O overlay · 1 2 3 views · click the timeline to scrub")]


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
	# keyframe ticks; a clip built from curves (scripts/choreo_curves.py) shows each group's keys as
	# diamonds in its lane instead (the trunk's in the trunk lane, the hip height's on its curve)
	var ckeys := _curve_times()
	diamonds.clear()
	if ckeys.is_empty():
		for key in keys:
			var x := _tl_x(float(key["t"]))
			timeline.draw_line(Vector2(x, TL_PAD.y), Vector2(x, lanes_bottom + TL_HEIGHT_H), Style.INK, 1.5)
	for gi in groups.size():
		var times: Array = ckeys.get(groups[gi], [])
		for i in times.size():
			_diamond(Vector2(_tl_x(_shown_key_t(groups[gi], i, float(times[i]))), TL_PAD.y + TL_LANE * gi + TL_LANE * 0.5), groups[gi], i)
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
	var hg := "pelvis" if ckeys.has("pelvis") else "height"     # (grounded curves: the hips' height is the pelvis's)
	var htimes: Array = ckeys.get(hg, [])
	for i in htimes.size():
		var kt := _shown_key_t(hg, i, float(htimes[i]))
		var h := clampf(float(e_curves["height"][i][1][0]) if hg == "height" and e_curves.has("height") else float(hts[clampi(int(round(kt / viewer.dt)), 0, n - 1)]), 0.5, 1.0)
		_diamond(Vector2(_tl_x(kt), hy0 + hh * (1.0 - (h - 0.5) / 0.5)), hg, i)
	# playhead
	var px := _tl_x(t)
	timeline.draw_line(Vector2(px, 4), Vector2(px, r.size.y - 4), Style.CORAL, 2.0)


## A curve key's mark on the timeline (the selected one larger, coral), kept for picking.
func _diamond(c: Vector2, g: String, i: int) -> void:
	var on := g == sel_group and i == sel_i
	var r := 6.0 if on else 4.0
	var pts := PackedVector2Array([c + Vector2(0, -r), c + Vector2(r, 0), c + Vector2(0, r), c + Vector2(-r, 0)])
	timeline.draw_colored_polygon(pts, Style.CORAL if on else Style.INK)
	timeline.draw_polyline(pts + PackedVector2Array([pts[0]]), Style.PAPER, 1.0, true)
	diamonds.append([c, g, i])


## Each curve group's key times: the server's while editing, else the clip's (meta "curve_keys").
func _curve_times() -> Dictionary:
	if e_curves.is_empty():
		return ch.get("curve_keys", {})
	var out := {}
	for g in e_curves:
		out[g] = e_curves[g].map(func(k): return k[0])
	return out


## A key's time as drawn: where it is being dragged to, if it is.
func _shown_key_t(g: String, i: int, kt: float) -> float:
	return key_drag_t if key_drag and key_drag_moved and g == sel_group and i == sel_i else kt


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
	if edit_name != "" and event is InputEventMouseButton and event.button_index == MOUSE_BUTTON_LEFT:
		if event.pressed:
			var hit := _diamond_at(event.position)
			if not hit.is_empty():
				_select(hit[1], hit[2])
				key_drag = true
				key_drag_moved = false
				key_drag_x0 = event.position.x
				key_drag_t = float(e_curves[sel_group][sel_i][0])
				return
		elif key_drag:
			key_drag = false
			if key_drag_moved:
				e_curves[sel_group][sel_i][0] = key_drag_t
				_send_op({"op": "set", "group": sel_group, "i": sel_i, "t": key_drag_t})
				key_drag_moved = false
				_fill_edit_panel()
			return
	if key_drag and event is InputEventMouseMotion:
		var keys: Array = e_curves.get(sel_group, [])
		if sel_i <= 0 or sel_i >= keys.size() - 1:      # the first and last keys stay put
			return
		if absf(event.position.x - key_drag_x0) > 3.0:
			key_drag_moved = true
		if key_drag_moved:
			var w := timeline.size.x - TL_PAD.x - 16.0
			var f := roundf(clampf((event.position.x - TL_PAD.x) / w, 0.0, 1.0) * _duration() * e_rate)
			f = clampf(f, roundf(float(keys[sel_i - 1][0]) * e_rate) + 1.0, roundf(float(keys[sel_i + 1][0]) * e_rate) - 1.0)
			key_drag_t = f / e_rate
			t = key_drag_t
		return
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
	if edit_name != "" and _edit_input(event):
		get_viewport().set_input_as_handled()
		return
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


# ---------------------------------------------------------------------- editing (--edit=NAME)
# The curves of scripts/choreo_edit.py's clip: its server re-poses the puppet after every edit (~2 s)
# and answers with the replay, the curves and the heading frame per frame (where a point key lives:
# its values are x forward, y left, z up from the pelvis, turned by the pelvis's yaw).

func _launch_edit_server() -> void:
	var root := _repo()
	var py := root.path_join(".venv/Scripts/python.exe")
	if not FileAccess.file_exists(py):
		py = root.path_join(".venv/bin/python")
	var args := PackedStringArray(["-u", root.path_join("scripts/choreo_edit.py"), edit_name, "--serve", "--once",
		"--port", str(edit_port)])
	for i in range(0, rec_args.size(), 2):
		if rec_args[i] in ["--body", "--wrestler"]:
			args.append(rec_args[i])
			args.append(rec_args[i + 1])
	server_pid = OS.create_process(py, args)
	status_text = ("starting scripts/choreo_edit.py %s … (~15 s)" % edit_name) if server_pid > 0 else "could not start %s" % py


var e_connected := false
var e_first := true


func _poll_edit(delta: float) -> void:
	etcp.poll()
	var st := etcp.get_status()
	if st == StreamPeerTCP.STATUS_CONNECTED:
		if not e_connected:                   # the server answers the load unasked
			e_connected = true
			busy = true
			status_text = "posing the clip …"
		var n := etcp.get_available_bytes()
		if n > 0:
			var got := etcp.get_data(n)
			if got[0] == OK:
				rx.append_array(got[1])
		while true:
			var i := rx.find(10)
			if i < 0:
				break
			var line := rx.slice(0, i).get_string_from_utf8()
			rx = rx.slice(i + 1)
			var d = JSON.parse_string(line)
			if d is Dictionary:
				_on_answer(d)
		if not busy and not queue.is_empty():
			etcp.put_data((JSON.stringify(queue.pop_front()) + "\n").to_utf8_buffer())
			busy = true
		return
	if e_connected:
		e_connected = false
		busy = false
		e_state["msg"] = "the edit server went away (scripts/choreo_edit.py %s --serve)" % edit_name
	if st == StreamPeerTCP.STATUS_CONNECTING:
		connect_wait += delta
		if connect_wait < 1.0:
			return
	connect_wait = 0.0
	connect_tries += 1
	if server_pid < 0 and connect_tries == 2:
		_launch_edit_server()
	if connect_tries > 90:
		status_text = "no choreo edit server on port %d (scripts/choreo_edit.py %s --serve)" % [edit_port, edit_name]
		return
	etcp = StreamPeerTCP.new()
	etcp.connect_to_host("127.0.0.1", edit_port)


func _on_answer(d: Dictionary) -> void:
	busy = false
	if d.get("type", "") != "built":
		e_state["msg"] = String(d.get("msg", "error"))
		return
	e_curves = d["curves"]
	e_units = d["units"]
	e_channels = d["channels"]
	e_heading = d["heading"]
	e_rate = float(d.get("rate", 30.0))
	e_ground = String(d.get("frame", "")) == "ground"
	var go: Array = d.get("ground_o", [0.0, 0.0])
	e_ground_o = Vector2(float(go[0]), float(go[1]))
	e_state = d
	var keep_t := t
	var file: String = d["file"]
	data_dir = file.get_base_dir()
	var idx = JSON.parse_string(FileAccess.get_file_as_string(data_dir.path_join("index.json")))
	index = idx if idx is Dictionary else {}
	clips = [{"file": file.get_file(), "name": file.get_file().get_basename(), "length": 0.0, "keys": 0}]
	status_text = ""
	_show(0)
	t = keep_t
	if d.has("select"):
		_select(d["select"][0], int(d["select"][1]))
	elif e_first and want_select.contains(":"):
		var gi := want_select.split(":")
		if e_curves.has(gi[0]):
			_select(gi[0], clampi(int(gi[1]), 0, e_curves[gi[0]].size() - 1))
	elif sel_group != "" and e_curves.has(sel_group):
		sel_i = clampi(sel_i, 0, e_curves[sel_group].size() - 1)
	elif sel_group != "":
		sel_group = ""
	if e_first:
		e_first = false
		queue.append_array(edit_ops)
		edit_ops.clear()
	_fill_edit_panel()
	_rebuild_path()


func _select(g: String, i: int) -> void:
	sel_group = g
	sel_i = i
	if g != "" and e_curves.has(g):
		t = float(e_curves[g][i][0])
		paused = true
	_fill_edit_panel()
	_rebuild_path()


## Queue an op for the server; a set on the key the last queued set is on merges into it.
func _send_op(op: Dictionary) -> void:
	if op["op"] == "set" and not queue.is_empty():
		var last: Dictionary = queue[-1]
		if last["op"] == "set" and last["group"] == op["group"] and int(last["i"]) == int(op["i"]):
			last.merge(op, true)
			return
	queue.append(op)


## An op that adds or takes keys (their indices must be the server's): only once it has caught up.
func _send_structural(op: Dictionary) -> void:
	if busy or not queue.is_empty():
		e_state["msg"] = "wait for the re-pose, then again"
		return
	_send_op(op)


func _hermite(keys: Array, time: float) -> Array:
	if keys.size() == 1 or time <= float(keys[0][0]):
		return keys[0][1].duplicate()
	if time >= float(keys[-1][0]):
		return keys[-1][1].duplicate()
	var j := 0
	while j < keys.size() - 2 and time >= float(keys[j + 1][0]):
		j += 1
	var a: Array = keys[j]
	var b: Array = keys[j + 1]
	var h := float(b[0]) - float(a[0])
	var u := (time - float(a[0])) / h
	var u2 := u * u
	var u3 := u2 * u
	var out := []
	for c in a[1].size():
		out.append((2 * u3 - 3 * u2 + 1) * float(a[1][c]) + (u3 - 2 * u2 + u) * h * float(a[2][c])
			+ (-2 * u3 + 3 * u2) * float(b[1][c]) + (u3 - u2) * h * float(b[2][c]))
	return out


func _heading_at(time: float) -> Array:
	return e_heading[clampi(int(round(time / viewer.dt)), 0, e_heading.size() - 1)]


## A point in the heading frame hf ([x, y, z, yaw], MuJoCo world) as a Godot position.
func _world_of(hf: Array, v: Array) -> Vector3:
	var c := cos(float(hf[3]))
	var s := sin(float(hf[3]))
	var x := float(hf[0]) + c * float(v[0]) - s * float(v[1])
	var y := float(hf[1]) + s * float(v[0]) + c * float(v[1])
	return Vector3(x, float(hf[2]) + float(v[2]), -y)


func _local_of(hf: Array, p: Vector3) -> Array:
	var dx := p.x - float(hf[0])
	var dy := -p.z - float(hf[1])
	var c := cos(float(hf[3]))
	var s := sin(float(hf[3]))
	return [c * dx + s * dy, -s * dx + c * dy, p.y - float(hf[2])]


func _key_world(g: String, i: int) -> Vector3:
	var k: Array = e_curves[g][i]
	return _point_at(float(k[0]), k[1])


## A point key's value at a time as a Godot position: in the ground frame, or from the pelvis then.
func _point_at(time: float, v: Array) -> Vector3:
	if e_ground:
		return Vector3(e_ground_o.x + float(v[0]), float(v[2]), -(e_ground_o.y + float(v[1])))
	return _world_of(_heading_at(time), v)


func _value_of(time: float, p: Vector3) -> Array:
	if e_ground:
		return [p.x - e_ground_o.x, -p.z - e_ground_o.y, p.y]
	return _local_of(_heading_at(time), p)


func _update_handle() -> void:
	var show := sel_group in POINT_GROUPS and e_curves.has(sel_group) and not e_heading.is_empty() and viewer != null
	handle.visible = show
	path_mesh.visible = show
	var keys: Array = e_curves.get(sel_group, []) if show else []
	while path_dots.size() < keys.size():
		var dot := MeshInstance3D.new()
		var sm := SphereMesh.new()
		sm.radius = 0.018
		sm.height = 0.036
		dot.mesh = sm
		dot.material_override = _overlay_mat(Style.INK)
		add_child(dot)
		path_dots.append(dot)
	for j in path_dots.size():
		path_dots[j].visible = j < keys.size() and j != sel_i
		if path_dots[j].visible:
			path_dots[j].position = _key_world(sel_group, j)
	if show and not handle_drag:
		handle.position = _key_world(sel_group, sel_i)


## The selected point group's target over the clip, in the world (the ghosts' path).
func _rebuild_path() -> void:
	var im: ImmediateMesh = path_mesh.mesh
	im.clear_surfaces()
	if not (sel_group in POINT_GROUPS) or not e_curves.has(sel_group) or e_heading.is_empty() or viewer == null:
		return
	var keys: Array = e_curves[sel_group]
	var end := float(keys[-1][0])
	im.surface_begin(Mesh.PRIMITIVE_LINE_STRIP)
	for k in e_heading.size():
		var time: float = k * viewer.dt
		if time > end + viewer.dt:
			break
		im.surface_add_vertex(_point_at(time, _hermite(keys, time)))
	im.surface_end()


func _overlay_mat(c: Color) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	m.albedo_color = Color(c, 0.95)
	m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	m.no_depth_test = true
	m.disable_fog = true
	m.render_priority = 10
	return m


func _diamond_at(p: Vector2) -> Array:
	var best := []
	var bd := DIAMOND_PICK
	for dm in diamonds:
		var dd: float = p.distance_to(dm[0])
		if dd < bd:
			bd = dd
			best = dm
	return best


## The edit mode's mouse and keys; true when it took the event.
func _edit_input(event: InputEvent) -> bool:
	if event is InputEventMouseButton and event.button_index == MOUSE_BUTTON_LEFT:
		if event.pressed and handle and handle.visible:
			var hp := handle.global_position
			if not cam.is_position_behind(hp) and event.position.distance_to(cam.unproject_position(hp)) < HANDLE_PICK:
				handle_drag = true
				drag_start = hp
				drag_plane = Plane(cam.global_transform.basis.z, hp)
				return true
		elif not event.pressed and handle_drag:
			handle_drag = false
			_send_op({"op": "set", "group": sel_group, "i": sel_i, "values": e_curves[sel_group][sel_i][1].duplicate()})
			return true
	if handle_drag and event is InputEventMouseMotion:
		var hit = drag_plane.intersects_ray(cam.project_ray_origin(event.position), cam.project_ray_normal(event.position))
		if hit != null:
			var p: Vector3 = hit
			if event.shift_pressed:
				p = Vector3(drag_start.x, p.y, drag_start.z)
			handle.position = p
			var loc := _value_of(float(e_curves[sel_group][sel_i][0]), p)
			var v: Array = e_curves[sel_group][sel_i][1]
			for c in 3:
				v[c] = loc[c]
			_fill_edit_panel()
			_rebuild_path()
		return true
	if not (event is InputEventKey and event.pressed):
		return false
	var ctrl: bool = event.ctrl_pressed or event.meta_pressed
	var has_sel := sel_group != "" and e_curves.has(sel_group)
	match event.keycode:
		KEY_LEFT, KEY_RIGHT:
			if has_sel:
				_select(sel_group, clampi(sel_i + (1 if event.keycode == KEY_RIGHT else -1), 0, e_curves[sel_group].size() - 1))
		KEY_UP, KEY_DOWN:
			pass                             # (one clip while editing)
		KEY_K:
			_edit_add()
		KEY_DELETE, KEY_BACKSPACE:
			_edit_delete()
		KEY_F:
			_edit_slopes("flat")
		KEY_H:
			_edit_slopes("hold")
		KEY_S:
			if ctrl:
				_send_op({"op": "save"})
			else:
				_edit_slopes("smooth")
		KEY_Z:
			if not ctrl:
				return false
			_send_structural({"op": "undo"})
		KEY_ESCAPE:
			_select("", -1)
		_:
			return false
	return true


func _edit_add() -> void:
	if sel_group == "":
		e_state["msg"] = "select a key in the lane to add to first"
		return
	_send_structural({"op": "add", "group": sel_group, "t": t})


func _edit_slopes(how: String) -> void:
	if sel_group != "" and e_curves.has(sel_group):
		_send_op({"op": how, "group": sel_group, "i": sel_i})


func _edit_delete() -> void:
	if sel_group != "":
		_send_structural({"op": "delete", "group": sel_group, "i": sel_i})


# ---- the panel

var path_mesh: MeshInstance3D
var panel_for := ""


func _build_edit_ui() -> void:
	list_label.get_parent().visible = false
	var pill := PanelContainer.new()
	pill.add_theme_stylebox_override("panel", Style.with_shadow(Style.box(Style.PAPER, 16, Vector2(14, 10)), Vector2(0, 4), 0.08))
	pill.anchor_left = 1.0
	pill.anchor_right = 1.0
	pill.offset_left = -340
	pill.offset_right = -22
	pill.offset_top = 18
	var box := VBoxContainer.new()
	box.add_theme_constant_override("separation", 6)
	edit_title = Style.label("", 14, Style.INK, 800)
	box.add_child(edit_title)
	edit_rows = VBoxContainer.new()
	box.add_child(edit_rows)
	for row in [[["add (K)", _edit_add], ["delete (Del)", _edit_delete]],
			[["flat (F)", _edit_slopes.bind("flat")], ["smooth (S)", _edit_slopes.bind("smooth")], ["hold (H)", _edit_slopes.bind("hold")]],
			[["undo (Ctrl+Z)", _send_structural.bind({"op": "undo"})], ["save (Ctrl+S)", _send_op.bind({"op": "save"})]]]:
		var hb := HBoxContainer.new()
		for b in row:
			var btn := Button.new()
			btn.text = b[0]
			btn.focus_mode = Control.FOCUS_NONE
			btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			btn.pressed.connect(b[1])
			hb.add_child(btn)
		box.add_child(hb)
	edit_status = Style.label("", 12, Style.INK_SOFT, 600)
	edit_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	edit_status.custom_minimum_size = Vector2(300, 0)
	box.add_child(edit_status)
	pill.add_child(box)
	timeline.get_parent().add_child(pill)
	handle = MeshInstance3D.new()
	var sm := SphereMesh.new()
	sm.radius = 0.04
	sm.height = 0.08
	handle.mesh = sm
	handle.material_override = _overlay_mat(Style.CORAL)
	handle.visible = false
	add_child(handle)
	path_mesh = MeshInstance3D.new()
	path_mesh.mesh = ImmediateMesh.new()
	path_mesh.material_override = _overlay_mat(Style.INK_SOFT)
	add_child(path_mesh)
	_fill_edit_panel()


func _unit_scale(u: String) -> float:
	return 100.0 if u == "m" else (rad_to_deg(1.0) if u == "rad" else 1.0)


func _unit_name(u: String) -> String:
	return "cm" if u == "m" else ("deg" if u == "rad" else "× standing")


## The selected key's channels as spin boxes (rebuilt when the key changes, else their values set).
func _fill_edit_panel() -> void:
	if edit_title == null:
		return
	var has_sel: bool = sel_group != "" and e_curves.has(sel_group) and sel_i >= 0 and sel_i < e_curves[sel_group].size()
	var tag := "%s:%d:%d" % [sel_group, sel_i, e_curves[sel_group].size()] if has_sel else ""
	if tag != panel_for:
		panel_for = tag
		for c in edit_rows.get_children():
			c.queue_free()
		spins.clear()
		if has_sel:
			var chans: Array = e_channels[sel_group]
			for c in chans.size():
				var u: String = e_units[sel_group][c]
				var hb := HBoxContainer.new()
				var lab := Style.label("%s (%s)" % [chans[c], _unit_name(u)], 12, Style.INK_SOFT, 600)
				lab.custom_minimum_size = Vector2(130, 0)
				hb.add_child(lab)
				var sp := SpinBox.new()
				sp.min_value = -300.0 if u != "x standing" else 0.3
				sp.max_value = 300.0 if u != "x standing" else 1.3
				sp.step = 0.1 if u == "m" else (0.5 if u == "rad" else 0.005)
				sp.custom_arrow_step = 1.0 if u == "m" else (2.0 if u == "rad" else 0.01)
				sp.size_flags_horizontal = Control.SIZE_EXPAND_FILL
				sp.value_changed.connect(_on_spin.bind(c))
				sp.get_line_edit().text_submitted.connect(func(_x): sp.get_line_edit().release_focus())
				hb.add_child(sp)
				edit_rows.add_child(hb)
				spins.append(sp)
	if not has_sel:
		edit_title.text = "EDITING %s\nclick a diamond on the timeline" % edit_name
		return
	var k: Array = e_curves[sel_group][sel_i]
	edit_title.text = "%s%s  ·  key %d / %d  ·  %.2f s" % [LANE_NAMES.get(sel_group, "hips" if sel_group == "height" else sel_group),
		"  (ground)" if e_ground and sel_group in POINT_GROUPS else "", sel_i + 1, e_curves[sel_group].size(),
		key_drag_t if key_drag and key_drag_moved else float(k[0])]
	spin_lock = true
	for c in spins.size():
		spins[c].value = float(k[1][c]) * _unit_scale(e_units[sel_group][c])
	spin_lock = false


func _on_spin(value: float, c: int) -> void:
	if spin_lock or sel_group == "":
		return
	var v: Array = e_curves[sel_group][sel_i][1]
	v[c] = value / _unit_scale(e_units[sel_group][c])
	_send_op({"op": "set", "group": sel_group, "i": sel_i, "values": v.duplicate()})
	_rebuild_path()


func _update_edit_status() -> void:
	if edit_status == null:
		return
	var n := 0
	for g in e_curves:
		n += e_curves[g].size()
	var bits := PackedStringArray()
	if busy or not queue.is_empty():
		bits.append("re-posing …")
	if not e_curves.is_empty():
		bits.append("%d keys" % n)
		bits.append("unsaved changes" if e_state.get("dirty", false) or not queue.is_empty() else
			("saved" if e_state.get("edited", false) else "as fitted"))
		if int(e_state.get("undo", 0)) > 0:
			bits.append("%d to undo" % int(e_state["undo"]))
	var msg := String(e_state.get("msg", ""))
	edit_status.text = "  ·  ".join(bits) + ("\n" + msg if msg != "" else "")
