extends Node3D
## The announcer director (announcer.tscn): plays a timeline JSON made by
## scripts/announce.py: the voice, subtitles, popups and fades (announcer_ui.gd),
## the announcer (announcer.gd) in the scenes the script names
## (announcer_scenes/<name>.tscn, see announcer_stage.gd), the camera between
## the scenes' markers, and any replay on the scene's replay stage, or any
## show (a whole Godot scene, [load: world_map]) on its Show (announcer_stage.gd).
##
## Everything is looked up from one show clock `t`, so it can be paused,
## scrubbed and rendered frame by frame:
##
##   godot --path godot_viewer res://announcer.tscn -- --timeline=F:\abs\x.timeline.json
##       real time. Space pause | Left/Right -/+2 s | Home restart | , . -/+1 frame
##       The timeline file is re-read when it changes (announce.py --watch), keeping t.
##   ... -- --timeline=... --shot=F:\abs\out.png --at=S       one still, then quit
##   godot --path godot_viewer --write-movie F:\abs\out.avi --fixed-fps 30 res://announcer.tscn -- --timeline=...
##       Movie Maker: renders every frame with the audio, quits at the end
##       (then e.g. ffmpeg -i out.avi -c:v libvpx-vp9 -b:v 0 -crf 30 -c:a libopus out.webm).
##
## Without --timeline, the newest voiceover/*/*.timeline.json plays.
##
## `--state=F:/abs/x.json` keeps the viewer's place across restarts
## (scripts/voiceover.py restarts it when the viewer's code changes): if the
## file exists it starts from there (time, paused, window position and size),
## and it rewrites the file as that changes.

const Announcer = preload("res://announcer.gd")
const UI = preload("res://announcer_ui.gd")
const Style = preload("res://style.gd")
const Stage = preload("res://announcer_stage.gd")
const Cams = preload("res://announcer_cams.gd")
const Arrow = preload("res://pointer_arrow.gd")
const Anchors = preload("res://anchors.gd")

const FADE := 0.4                      # s each way round a scene change, and at the start / end
const SCENE_DIR := "res://announcer_scenes/"
const DEFAULT_SCENE := "overlay"
const FRAME := 1.0 / 30.0
const MOVE_RAMP := 0.25                # a camera move's ease in / out, share of its time each way

var tl := {}
var tl_path := ""
var tl_mtime := 0
var t := 0.0
var paused := false
var duration := 1.0
var movie := false
var shot := {}

var cam: Camera3D
var announcer: Node3D
var ui: CanvasLayer
var audio: AudioStreamPlayer
var paper: CanvasLayer
var stage: Stage
var stage_id := ""
var arrow: Arrow                       # [arrow:] (pointer_arrow.gd), its targets found by anchors.gd
var anchors: Anchors
var _at := 0.0                         # this frame's show time, for the arrow

var _scenes := {}                      # id -> stage instance (kept while out of the tree)
var _show: Node = null                 # the show playing, on _show_stage
var _show_stage: Stage = null
var _show_key := ""                    # its file and args
var _show_rt := 0.0                    # its clock last frame (free-running shows)
var _scene_ev: Array = []
var _cam_ev: Array = []
var _ann_ev: Array = []
var _look_ev: Array = []
var _eyes_ev: Array = []
var _mouth: Array = []
var _streams := {}
var _clip = null
var _warned := {}
var _poll := 0.0
var state_path := ""
var _state_poll := 0.0
var _state_last := ""


func _ready() -> void:
	get_tree().root.theme = Style.theme()
	movie = Engine.get_write_movie_path() != ""
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--timeline="):
			tl_path = arg.substr(11)
		elif arg.begins_with("--shot="):
			shot["path"] = arg.substr(7)
		elif arg.begins_with("--at="):
			shot["at"] = float(arg.substr(5))
		elif arg.begins_with("--state="):
			state_path = arg.substr(8)
	if tl_path == "":
		tl_path = _newest_timeline()
	cam = Camera3D.new()
	cam.current = true
	add_child(cam)
	announcer = Announcer.new()
	add_child(announcer)
	audio = AudioStreamPlayer.new()
	add_child(audio)
	paper = CanvasLayer.new()
	paper.layer = 0
	var grain := ColorRect.new()
	grain.set_anchors_preset(Control.PRESET_FULL_RECT)
	grain.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var gm := ShaderMaterial.new()
	gm.shader = load("res://paper.gdshader")
	grain.material = gm
	paper.add_child(grain)
	add_child(paper)
	ui = UI.new()
	ui.name = "UI"
	add_child(ui)
	announcer.name = "Announcer"
	anchors = Anchors.new()
	anchors.root = self
	anchors.viewport_map = func(vp: SubViewport): return stage.viewport_map(vp) if stage else null
	anchors.specials["ring"] = _ring_points
	anchors.specials["dohyo"] = _ring_points
	arrow = Arrow.new()
	arrow.name = "Arrow"
	arrow.anchors = anchors
	arrow.warn = _warn
	arrow.clock = func() -> Array: return [_at, _fade_at(_at)]
	add_child(arrow)
	anchors.skip = [arrow]
	if tl_path == "" or not _load_timeline():
		push_error("announcer: no timeline (run scripts/announce.py, then pass --timeline=)")
		get_tree().quit(1)
		return
	if shot.has("path"):
		t = shot.get("at", 0.0)
		paused = true
		shot["frames"] = 0
	elif state_path != "" and not movie:
		_restore_state()


## Pick up where a previous viewer left off (--state).
func _restore_state() -> void:
	if not FileAccess.file_exists(state_path):
		return
	var d = JSON.parse_string(FileAccess.get_file_as_string(state_path))
	if not d is Dictionary:
		return
	t = clampf(float(d.get("t", 0.0)), 0.0, duration)
	paused = bool(d.get("paused", false))
	var win := get_window()
	if d.has("size"):
		win.size = Vector2i(int(d["size"][0]), int(d["size"][1]))
	if d.has("pos"):
		win.position = Vector2i(int(d["pos"][0]), int(d["pos"][1]))


func _save_state(delta: float) -> void:
	_state_poll -= delta
	if _state_poll > 0.0:
		return
	_state_poll = 0.25
	var win := get_window()
	var text := JSON.stringify({"t": snappedf(t, 0.01), "paused": paused,
		"pos": [win.position.x, win.position.y], "size": [win.size.x, win.size.y]})
	if text == _state_last:
		return
	_state_last = text
	var f := FileAccess.open(state_path, FileAccess.WRITE)
	if f:
		f.store_string(text)


func _newest_timeline() -> String:
	var root := ProjectSettings.globalize_path("res://").path_join("../voiceover").simplify_path()
	var best := ""
	var best_m := 0
	var d := DirAccess.open(root)
	if d == null:
		return ""
	for sub in d.get_directories():
		var sd := DirAccess.open(root.path_join(sub))
		for f in sd.get_files():
			if f.ends_with(".timeline.json"):
				var p := root.path_join(sub).path_join(f)
				var m := FileAccess.get_modified_time(p)
				if m > best_m:
					best_m = m
					best = p
	return best


func _load_timeline() -> bool:
	var json := JSON.new()
	if json.parse(FileAccess.get_file_as_string(tl_path)) != OK or not json.data is Dictionary:
		push_warning("announcer: could not parse " + tl_path)
		return false
	tl = json.data
	tl_mtime = FileAccess.get_modified_time(tl_path)
	duration = float(tl.get("duration", 1.0))
	_scene_ev.clear()
	_cam_ev.clear()
	_ann_ev.clear()
	_look_ev.clear()
	_eyes_ev.clear()
	var crowd_n := {}
	for e in tl.get("events", []):
		match str(e.get("type")):
			"scene":
				_scene_ev.append(e)
			"cam":
				var side := str(e.get("cam"))
				if Cams.CROWD_SIDES.has(side):
					# a crowd camera: the nth cue for a side gets its own seeded
					# spectator; "seed" (the cue's seed=K) shifts that one alone
					var n: int = crowd_n.get(side, 0)
					crowd_n[side] = n + 1
					e["cam"] = "%s__%d" % [side, hash([n, int(e.get("seed", 0))]) & 0x7fffffff]
				_cam_ev.append(e)
			"announcer":
				_ann_ev.append(e)
			"look":
				_look_ev.append(e)
			"eyes":
				_eyes_ev.append(e)
	_mouth = tl.get("mouth", [])
	announcer.setup(tl.get("events", []), duration)
	ui.setup(tl)
	arrow.setup(tl.get("events", []))
	# popups run on their own clock: let the show outlast the last one
	for c in ui.chains:
		duration = maxf(duration, float(c["end"]) + FADE + 0.3)
	_clip = null
	_warned.clear()
	for r in tl.get("report", []):
		print("timeline: ", r)
	return true


func _process(delta: float) -> void:
	if tl.is_empty():
		return
	_poll -= delta
	if _poll <= 0.0 and not movie:
		_poll = 0.5
		if FileAccess.get_modified_time(tl_path) != tl_mtime:
			_load_timeline()
	if not paused:
		t += delta
	if t >= duration:
		t = duration
		if movie:
			get_tree().quit()
			return
		paused = true
	t = maxf(t, 0.0)
	_apply(t)
	if state_path != "" and not movie and not shot.has("path"):
		_save_state(delta)
	if shot.has("path"):
		_take_shot()


func _apply(at: float) -> void:
	# the scene, and the time it was entered
	var sid := DEFAULT_SCENE
	var since := 0.0
	if not _scene_ev.is_empty():
		sid = str(_scene_ev[0]["scene"])
	for e in _scene_ev:
		if float(e["t"]) <= at:
			sid = str(e["scene"])
			since = float(e["t"])
	if sid != stage_id:
		_enter(sid)
	_clock_replay(at)
	# the announcer's spot
	var m := stage.default_marker("announcer")
	var off := false            # [announcer: off] with no announcer_off marker: hidden
	for e in _ann_ev:
		if float(e["t"]) > at:
			break
		if float(e["t"]) >= since - 1e-4:
			var mm := stage.default_marker("announcer") if str(e["at"]) == "default" else stage.marker("announcer", str(e["at"]))
			off = mm == null and str(e["at"]) == "off"
			if mm:
				m = mm
			elif not off:
				_warn("no marker announcer_%s in %s" % [e["at"], sid])
	announcer.visible = not off
	if m:
		announcer.global_transform = stage.announcer_xf(m)
	stage.update_cams()
	_place_camera(at, since)
	var look := ""
	for e in _look_ev:
		if float(e["t"]) > at:
			break
		look = str(e["look"])
	# the announcer's own markers (up, down, left, right, ...) first, then the scene's
	var lp = announcer.look_point(look) if look != "" else null
	announcer.look_at_world = lp if lp != null else (stage.look_point(look, cam) if look != "" else null)
	var eyes := ""
	for e in _eyes_ev:
		if float(e["t"]) > at:
			break
		eyes = str(e["eyes"])
	announcer.eyes = eyes
	announcer.mouth = _mouth_at(at)
	announcer.advance(at)
	stage.stage_update(at)
	_sync_audio(at)
	ui.update(at, _fade_at(at))
	_at = at                  # (the arrow reads it later this frame)


func _enter(sid: String) -> void:
	if stage:
		remove_child(stage)
	if not _scenes.has(sid):
		var path := SCENE_DIR + sid + ".tscn"
		if not ResourceLoader.exists(path):
			_warn("no scene %s: using %s" % [path, DEFAULT_SCENE])
			path = SCENE_DIR + DEFAULT_SCENE + ".tscn"
		_scenes[sid] = (load(path) as PackedScene).instantiate()
	stage = _scenes[sid]
	stage_id = sid
	add_child(stage)
	announcer.reparent(stage, false)
	var clear: bool = stage.get("transparent")
	get_viewport().transparent_bg = clear
	paper.visible = not clear and stage.paper_grain


## The replay slot's clock at `at` (timeline "replays"), onto the scene's replay stage.
## A .tscn in the slot is a show instead (_clock_show).
func _clock_replay(at: float) -> void:
	var seg = null
	for s in tl.get("replays", {}).get("main", []):
		if float(s["t"]) <= at:
			seg = s
	var file: String = seg["file"] if seg else ""
	var is_show := file.ends_with(".tscn")
	_clock_show(at, seg if is_show else null)
	var host: Node = stage.replay_host()
	if host == null:
		return
	(host as Node3D).visible = file != "" and not is_show
	if file == "" or is_show:
		return
	if host.loaded_path != file:
		host.load_replay(file)
	var rt := _slot_time(seg, at)
	var total: float = (host.frames.size() - 1) * host.dt
	if seg.get("loop", false) and total > 0.0:
		rt = fposmod(rt, total)
	host.play_time = maxf(rt, 0.0)


static func _slot_time(seg: Dictionary, at: float) -> float:
	var rt := float(seg["at"])
	if seg["playing"]:
		rt += (at - float(seg["t"])) * float(seg["speed"])
	return rt


## The show in the slot (seg, or null for none) on the current stage, at its time.
func _clock_show(at: float, seg) -> void:
	var key := ""
	if seg:
		key = str(seg["file"]) + " " + " ".join(seg.get("args", []))
	if key != _show_key or _show_stage != stage:
		_drop_show()
		if seg:
			_make_show(seg)
		_show_key = key
	if _show == null:
		return
	var rt := _slot_time(seg, at)
	if seg.get("loop", false) and _show.has_method("show_length"):
		var total: float = _show.show_length()
		if total > 0.0:
			rt = fposmod(rt, total)
	rt = maxf(rt, 0.0)
	if _show.has_method("set_show_time"):
		_show.set_show_time(rt)
	else:
		if rt < _show_rt - 0.05:          # went back: start it again
			_drop_show()
			_make_show(seg)
			if _show == null:
				return
		var running: bool = seg["playing"] and not paused and float(seg["speed"]) > 0.0
		_show.process_mode = Node.PROCESS_MODE_INHERIT if running else Node.PROCESS_MODE_DISABLED
	_show_rt = rt


func _make_show(seg: Dictionary) -> void:
	_show_stage = stage
	_show_rt = 0.0
	var host := stage.show_host()
	var path := str(seg["file"])
	if host == null:
		_warn("scene %s has no Show for %s" % [stage_id, path])
		return
	if not ResourceLoader.exists(path):
		_warn("no show %s" % path)
		return
	_show = (load(path) as PackedScene).instantiate()
	if "embedded" in _show:
		_show.embedded = true
	if "shared_world" in _show:
		_show.shared_world = not stage.show_own_world()
	if "show_args" in _show:
		_show.show_args = PackedStringArray(seg.get("args", []))
	host.add_child(_show)
	stage.show_attached(_show)


func _drop_show() -> void:
	if _show:
		if _show_stage:
			_show_stage.show_detached()
		_show.get_parent().remove_child(_show)
		_show.queue_free()
	_show = null
	_show_stage = null


func _place_camera(at: float, since: float) -> void:
	var m0 := stage.default_marker("cam")
	if m0 == null:
		return
	var from := _cam_state(m0)
	var to := from
	var start := since
	var dur := 0.0
	var ramp := -1.0       # < 0: smoothstep (an ease between shots), else a move's ramp
	for e in _cam_ev:
		var et := float(e["t"])
		if et > at:
			break
		if et < since - 1e-4:
			continue
		var m := stage.marker("cam", str(e["cam"]))
		if m == null:
			_warn("no marker cam_%s in %s" % [e["cam"], stage_id])
			continue
		var cut: bool = e.get("cut", false)
		var mv: Node3D = null
		if m.has_meta("from"):
			mv = stage.marker("cam", str(m.get_meta("from")))
			if mv == null:
				_warn("no marker cam_%s (the start of cam_%s) in %s" % [m.get_meta("from"), e["cam"], stage_id])
		if mv != null and not cut:
			# a move: cut to its start, then travel to the marker
			from = _cam_state(mv)
			dur = float(e.get("time", m.get_meta("time", 8.0)))
			ramp = MOVE_RAMP
		else:
			from = _cam_blend(from, to, _move_k(et, start, dur, ramp), ramp >= 0.0)
			dur = 0.0 if (cut or et <= since + 1e-4) else float(e.get("time", 1.0))
			ramp = -1.0
		to = _cam_state(m)
		start = et
	var now := _cam_blend(from, to, _move_k(at, start, dur, ramp), ramp >= 0.0)
	cam.global_transform = now[0]
	cam.fov = now[1]


## A marker as a camera state: [transform, fov, orbit centre or null]. With an
## "orbit" Vector3 in its metadata (scene frame), moves onto it swing round that
## point instead of cutting straight across.
func _cam_state(m: Node3D) -> Array:
	var pivot = null
	if m.has_meta("orbit"):
		pivot = stage.to_global(m.get_meta("orbit"))
	return [m.global_transform, stage.camera_fov(m), pivot]


static func _move_k(at: float, start: float, dur: float, ramp: float) -> float:
	if ramp < 0.0:
		return _k(at, start, dur)
	if dur <= 0.0:
		return 1.0
	var k := clampf((at - start) / dur, 0.0, 1.0)
	# constant speed with eased ends (a trapezoid of speed, `ramp` of the time
	# each way), as a dolly or a pan head would move
	var r := clampf(ramp, 1e-3, 0.5)
	var v := 1.0 / (1.0 - r)
	if k < r:
		return 0.5 * v * k * k / r
	if k > 1.0 - r:
		return 1.0 - 0.5 * v * (1.0 - k) * (1.0 - k) / r
	return v * (k - 0.5 * r)


static func _k(at: float, start: float, dur: float) -> float:
	if dur <= 0.0:
		return 1.0
	var k := clampf((at - start) / dur, 0.0, 1.0)
	return k * k * (3.0 - 2.0 * k)


## Camera state `k` of the way from a to b. `head`: turn like a pan-tilt head
## (yaw, pitch and roll each eased, so a pan keeps the horizon level), as moves
## do; else the shortest turn.
static func _cam_blend(a: Array, b: Array, k: float, head := false) -> Array:
	var xa: Transform3D = a[0]
	var xb: Transform3D = b[0]
	var q := xa.basis.get_rotation_quaternion().slerp(xb.basis.get_rotation_quaternion(), k)
	if head and k < 1.0:
		var ea := xa.basis.get_euler()
		var eb := xb.basis.get_euler()
		q = Quaternion.from_euler(Vector3(lerpf(ea.x, eb.x, k),
			ea.y + wrapf(eb.y - ea.y, -PI, PI) * k, lerp_angle(ea.z, eb.z, k)))
	var pos := xa.origin.lerp(xb.origin, k)
	var pivot = b[2] if b.size() > 2 else null
	if pivot != null and k < 1.0:
		# round the pivot: angle, distance and height each eased across
		var p: Vector3 = pivot
		var da := xa.origin - p
		var db := xb.origin - p
		var ra := Vector2(da.x, da.z).length()
		var rb := Vector2(db.x, db.z).length()
		var aa := atan2(da.x, da.z)
		var ang := aa + wrapf(atan2(db.x, db.z) - aa, -PI, PI) * k
		var r := lerpf(ra, rb, k)
		pos = p + Vector3(sin(ang) * r, lerpf(da.y, db.y, k), cos(ang) * r)
	return [Transform3D(Basis(q), pos), lerpf(a[1], b[1], k), b[2] if b.size() > 2 else null]


## [arrow: ring]: the ring's edge round the replay (none while it's hidden).
func _ring_points() -> Dictionary:
	var host := stage.replay_host() as Node3D if stage else null
	if host == null or not host.is_visible_in_tree() or (host.get("replay") as Dictionary).is_empty():
		return {}
	var r := float(host.replay.get("ring_radius", 2.275))
	var pts: Array = []
	for i in 32:
		var a := TAU * i / 32.0
		pts.append(host.to_global(Vector3(cos(a) * r, 0.0, sin(a) * r)))
	return {"points": pts, "node": host}


func _mouth_at(at: float) -> String:
	# binary search the last change at or before `at`
	var lo := 0
	var hi := _mouth.size() - 1
	if hi < 0 or float(_mouth[0][0]) > at:
		return "x"
	while lo < hi:
		var mid := (lo + hi + 1) / 2
		if float(_mouth[mid][0]) <= at:
			lo = mid
		else:
			hi = mid - 1
	return str(_mouth[lo][1])


func _fade_at(at: float) -> float:
	var a := 1.0 - at / FADE
	a = maxf(a, 1.0 - (duration - at) / FADE)
	for e in _scene_ev:
		var et := float(e["t"])
		if et < FADE:
			continue          # the opening scene: the start's fade covers it
		a = maxf(a, 1.0 - absf(at - et) / FADE)
	return clampf(a, 0.0, 1.0)


func _sync_audio(at: float) -> void:
	var clip = null
	for c in tl.get("audio", []):
		var s := float(c["start"])
		if s <= at and at < s + float(c["to"]) - float(c["from"]):
			clip = c
	if clip == null or paused:
		if audio.playing:
			audio.stop()
		_clip = null
		return
	var pos := float(clip["from"]) + at - float(clip["start"])
	var drift := 0.0
	if audio.playing and not movie:
		drift = absf(audio.get_playback_position() + AudioServer.get_time_since_last_mix() - pos)
	if not is_same(clip, _clip) or not audio.playing or drift > 0.12:
		audio.stream = _stream(_clip_file(clip))
		audio.play(pos)
		_clip = clip


## A clip's WAV in the sound family `--sound-family=` names (a bebebese take has one per family,
## "files"), else its "file".
func _clip_file(clip: Dictionary) -> String:
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--sound-family="):
			var p := str(clip.get("files", {}).get(a.get_slice("=", 1), ""))
			if p != "":
				return p
	return str(clip["file"])


func _stream(path: String) -> AudioStream:
	if not _streams.has(path):
		_streams[path] = AudioStreamWAV.load_from_file(path)
	return _streams[path]


func _warn(msg: String) -> void:
	if not _warned.has(msg):
		_warned[msg] = true
		push_warning("announcer: " + msg)


func _take_shot() -> void:
	# a few frames for the replay's gyoji to catch up and the head to settle
	shot["frames"] += 1
	if shot["frames"] < 8:
		return
	get_viewport().get_texture().get_image().save_png(shot["path"])
	get_tree().quit()


func _unhandled_input(event: InputEvent) -> void:
	if not (event is InputEventKey and event.pressed) or shot.has("path"):
		return
	match event.keycode:
		KEY_SPACE:
			paused = not paused
			if t >= duration and not paused:
				t = 0.0
		KEY_LEFT:
			t = maxf(t - 2.0, 0.0)
		KEY_RIGHT:
			t = minf(t + 2.0, duration)
		KEY_HOME, KEY_R:
			t = 0.0
		KEY_COMMA:
			paused = true
			t = maxf(t - FRAME, 0.0)
		KEY_PERIOD:
			paused = true
			t = minf(t + FRAME, duration)


func _exit_tree() -> void:
	_drop_show()
	# scenes cached out of the tree aren't freed with it
	for sid in _scenes:
		if _scenes[sid] != stage:
			_scenes[sid].free()
	_scenes.clear()
