extends Node3D
## The post-bout interview: one wrestler standing on the floor just off a corner of
## the dohyo, shot close from the waist up, says one line and the scene fades.
## Everything it shows comes from an interview.json made by Python
## (sumo/interview.py, scripts/interview.py: who, the line, its bebebese audio and
## mouth track, the personality's pose and resting mouth, the venue, the corner).
##
##   godot --path godot_viewer res://interview.tscn -- --interview=F:\abs\interview.json
##       [--venue=ID|none] [--corner=ne|nw|se|sw] [--shot=F:\abs\out.png --at=S]
##       [--yaw=RAD --pitch=RAD --dist=M] [--no-subs]
##
## Timeline (closed form in set_time, so stills and announcer shows land anywhere):
## fade in FADE, LEAD before the line, the audio (its mouth shapes on the face, the head
## nodding a little with each syllable), TAIL after it, fade out FADE, `finished`.
## The ground is the replay viewer's, as in sponsor_flag.gd: the bare dohyo or the
## venue (its environment and key light; its crowd at CROWD: empty cushions, no
## judges). The wrestler wears what the bout left on them (_add_marks: bruises,
## nosebleed, joints hurt in it flushed red, the wraps they wore). Subtitles show the
## line, each word appearing as it is spoken, under the wrestler's shikona.

signal finished

const Style = preload("res://style.gd")
const DohyoScene = preload("res://dohyo.tscn")
const DohyoShape = preload("res://dohyo_shape.gd")
const CrowdScript = preload("res://crowd.gd")
const Posed = preload("res://posed_wrestler.gd")
const Poses = preload("res://poses.gd")
const Wounds = preload("res://wounds.gd")
const Bruises = preload("res://bruises.gd")
const ReplayNosebleed = preload("res://replay_nosebleed.gd")
const Swelling = preload("res://swelling.gd")
const Wraps = preload("res://wraps.gd")

const FADE := 0.7              # s each fade takes
const LEAD := 0.6              # s from fully faded in to the first sound
const TAIL := 1.0              # s after the line before the fade out
const OFF_CORNER := 0.7        # m out from the mound's base corner, along each side
const TURN_AWAY := 22.0        # ° the wrestler faces off the camera, toward the unseen interviewer
const CAM_SIDE := 28.0         # ° the camera sits round from the corner's diagonal
const FOV := 32.0
const FRAME_BELOW := 0.12      # m under the pelvis centre the frame's bottom sits (waist up)
const FRAME_ABOVE := 0.3       # m over the head centre for the frame's top
const CLEAR_R := 1.1           # m: nobody sits this near the line from the camera to the wrestler
const CROWD := "0%"            # crowd.gd mode: the cushions, nobody on them (no shimpan either)
const NOD := 0.3               # ° the head tips with each syllable

@export var interview_path := ""
var embedded := false          # an announcer show (set before _ready)
var shared_world := false
var show_args := PackedStringArray()

# what crowd.gd (and venue parts) read off their host, as from the replay viewer
var replay := {}
var ground: Node3D
var play_time := 0.0
var crowd_clear := []          # crowd.gd hides anyone seated in these: camera to wrestler

var doc := {}
var w: Node3D
var cam: Camera3D
var audio: AudioStreamPlayer
var fade_rect: ColorRect
var name_label: Label
var sub_label: RichTextLabel
var length := 6.0
var venue := ""
var corner := "se"
var cam_fixed := {}
var subs := true
var shot := {}
var _t := 0.0
var _clocked := false
var _shot_frames := 0
var _head_rest := Basis.IDENTITY
var _mouth: Array = []
var _words: Array = []
var _playing := false
var _marks: Array = []         # bruises / nosebleed / swelling views: update(bout time)
var _t_end := 0.0              # s: the bout's length; the marks run on from there


func _ready() -> void:
	var args := show_args if embedded else OS.get_cmdline_user_args()
	var venue_arg = null
	var corner_arg := ""
	for arg in args:
		if arg.begins_with("--interview="):
			interview_path = arg.substr(12)
		elif arg.begins_with("--venue="):
			venue_arg = arg.substr(8)
		elif arg.begins_with("--corner="):
			corner_arg = arg.substr(9)
		elif arg == "--no-subs":
			subs = false
		elif arg.begins_with("--shot=") and not embedded:
			shot["path"] = arg.substr(7)
		elif arg.begins_with("--at=") and not embedded:
			shot["at"] = float(arg.substr(5))
		elif arg.begins_with("--yaw="):
			cam_fixed["yaw"] = float(arg.substr(6))
		elif arg.begins_with("--pitch="):
			cam_fixed["pitch"] = float(arg.substr(8))
		elif arg.begins_with("--dist="):
			cam_fixed["dist"] = float(arg.substr(7))
	if not embedded:
		get_tree().root.theme = Style.theme()
	doc = JSON.parse_string(FileAccess.get_file_as_string(interview_path)) if interview_path != "" else null
	if not doc is Dictionary:
		push_error("interview: no --interview=PATH (or it didn't parse): %s" % interview_path)
		doc = {}
	venue = str(venue_arg) if venue_arg != null else str(doc.get("venue", ""))
	corner = corner_arg if corner_arg != "" else str(doc.get("corner", "se"))
	_mouth = doc.get("mouth", [])
	_words = doc.get("words", [])
	length = 2.0 * FADE + LEAD + float(doc.get("duration", 3.0)) + TAIL
	_build_ground()
	_build_wrestler()
	_build_camera()
	_build_audio()
	_build_ui()
	set_time(0.0)


# ---------------------------------------------------------------------- world

func _build_ground() -> void:
	var radius := DohyoShape.value("ring_radius")
	replay = {"dohyo": true, "bodies": [], "geoms": [], "frames": [{"p": [], "q": []}],
		"dt": 0.02, "ring_radius": radius, "meta": {}}
	if shared_world:
		return
	var vid := "" if venue == "none" else venue
	if vid != "" and not ResourceLoader.exists("res://venues/%s.tscn" % vid):
		push_warning("no venue %s" % vid)
		vid = ""
	ground = (load("res://venues/%s.tscn" % vid) if vid != "" else DohyoScene).instantiate()
	add_child(ground)
	ground.setup(radius)
	var env := WorldEnvironment.new()
	if ground.has_method("environment"):
		env.environment = ground.environment()
		ground.key_light()
	else:
		env.environment = Style.environment()
		add_child(Style.sun())
	add_child(env)
	if ground.has_method("plan"):
		ground.plan(replay, {}, [])
	var crowd = CrowdScript.new()
	crowd.name = "Crowd"
	crowd.mode = CROWD          # (--crowd= still wins: crowd.gd reads it in _ready)
	crowd.set("_chosen", true)
	crowd.shimpan = false
	add_child(crowd)


## Unit vector from the ring's centre toward the corner (compass: north -Z, east +X).
func _corner_dir() -> Vector3:
	var x := 1.0 if corner.contains("e") else -1.0
	var z := 1.0 if corner.contains("s") else -1.0
	return Vector3(x, 0.0, z).normalized()


## From the wrestler toward the camera: back toward the ring, CAM_SIDE round.
func _cam_dir() -> Vector3:
	return (-_corner_dir()).rotated(Vector3.UP, deg_to_rad(CAM_SIDE))


func _build_wrestler() -> void:
	var path := ProjectSettings.globalize_path("res://").path_join("../data/museum_bodies.json").simplify_path()
	var bodies: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(path))["wrestlers"]
	var id := str(doc.get("wrestler", ""))
	if not bodies.has(id):
		push_warning("interview: no body for %s in museum_bodies.json (scripts/museum_bodies.py)" % id)
		id = bodies.keys()[0]
	var geoms: Array = []
	for g in bodies[id]["geoms"]:
		geoms.append(g.duplicate(true))
	Style.recolor({"geoms": geoms})
	var bout := _read_bout()
	w = Posed.new()
	w.name = "Wrestler"
	if not bout.is_empty():
		w.wrap_areas = Wraps.areas_in_replay(bout.get("meta", {}), id)
	w.build(bodies[id], "a_", geoms)
	add_child(w)
	var d := _corner_dir()
	var half := DohyoShape.value("clay_base_half")
	var at := Vector3(signf(d.x), 0.0, signf(d.z)) * (half + OFF_CORNER)
	# face the camera (on the mound's side, so the crowd is behind them), turned a
	# little toward the interviewer beside it
	var cam_dir := _cam_dir()
	var face_dir := cam_dir.rotated(Vector3.UP, deg_to_rad(-TURN_AWAY))
	var yaw := rad_to_deg(atan2(-face_dir.z, face_dir.x))
	var j := {}
	var pose_name := str(doc.get("pose", ""))
	if pose_name == "hands_clasped_behind" and _arm_marked(bout, id):
		pose_name = "hands_clasped_infront"      # a hurt or wrapped arm stays in shot
	var pose: Dictionary = Poses.table().get(pose_name, {})
	for k in pose:
		if k != "pelvis_shift" and k != "pelvis" and k != "head":     # (the head faces the camera)
			j[k] = pose[k]
	w.place({"at": Vector2(at.x, at.z), "yaw": yaw, "j": j})
	w.position.y += DohyoShape.ground_y(at.x, at.z)
	_head_rest = w.parts["head"].basis
	_add_marks(bout, id)


## Was an arm joint hurt in the bout, or wrapped going into it?
func _arm_marked(bout: Dictionary, id: String) -> bool:
	if bout.is_empty():
		return false
	var meta: Dictionary = bout.get("meta", {})
	var areas: Array = Wraps.areas_in_replay(meta, id).duplicate()
	for inj in Swelling.injuries_in_replay(meta, id):
		areas.append(str(inj.get("area", "")))
	for a in areas:
		if str(a).begins_with("elbow") or str(a).begins_with("shoulder") or str(a).begins_with("wrist"):
			return true
	return false


## The bout's replay (doc "replay"), or {} if it can't be read.
func _read_bout() -> Dictionary:
	var p := str(doc.get("replay", ""))
	if p == "" or not FileAccess.file_exists(p):
		push_warning("interview: no replay %s: no bruises" % p)
		return {}
	var d = JSON.parse_string(FileAccess.get_file_as_string(p))
	return d if d is Dictionary else {}


## What the bout left on them, as the replay viewer derives it at the bout's end:
## bruises from the impacts they took (wounds.gd, bruises.gd), the nosebleed from
## blows to the face (replay_nosebleed.gd, its sim run through the bout on the posed
## head and on through the interview), joints hurt in the bout flushed red
## (swelling.gd), and the wraps they wore into it (set on the body before build).
func _add_marks(bout: Dictionary, id: String) -> void:
	if bout.is_empty():
		return
	var names: Array = bout.get("bodies", [])
	var meta: Dictionary = bout.get("meta", {})
	var side := int(doc.get("side", 0))
	var faces: Array = bout.get("faces", [])
	var pre := "a_" if side == 0 else "b_"
	if side < faces.size():
		pre = str(faces[side].get("prefix", pre))
	_t_end = float(bout.get("result", {}).get("t", 0.0))
	if _t_end <= 0.0 and not (bout.get("frames", []) as Array).is_empty():
		_t_end = float(bout["frames"][-1]["t"])
	# the replay's bodies, as the posed wrestler's parts (impacts name theirs by index)
	var nodes := []
	for n in names:
		var nm := str(n)
		nodes.append(w.parts.get(nm.trim_prefix(pre)) if nm.begins_with(pre) else null)
	for ev in bout.get("events", []):
		if str(ev.get("prefix", "")) != pre:
			continue
		var wd := Wounds.new()
		wd.bruise_from_impacts(ev.get("impacts", []), names, pre)
		wd.bruise_from_pushes(bout.get("pushes", []), names, pre)
		var view := Bruises.new()
		view.setup(w.geoms, wd)
		_marks.append(view)
		var blows := ReplayNosebleed.blows_of(ev.get("impacts", []), nodes, names, pre)
		if not blows.is_empty():
			var nose := ReplayNosebleed.new()
			add_child(nose)
			nose.setup(w.geoms, wd, blows)
			_marks.append(nose)
	var hurt := Swelling.injuries_in_replay(meta, id)
	if not hurt.is_empty():
		var sw := Swelling.new()
		sw.setup(w.geoms, hurt)
		_marks.append(sw)
	for m in _marks:
		m.update(_t_end)
	if OS.get_cmdline_user_args().has("--marks-debug"):
		for m in _marks:
			var extra = m.nb.drop_count() if m.get("nb") else (m.get("_items") if m.get("_items") != null else "")
			print("interview marks: ", m.get_script().resource_path, " ", extra, " blows ", m.get("blows"))
		print("interview t_end ", _t_end, " hurt ", hurt)


func _build_camera() -> void:
	cam = Camera3D.new()
	cam.fov = FOV
	add_child(cam)
	var head: Node3D = w.parts["head"]
	var pelvis: Node3D = w.parts["pelvis"]
	var top := head.global_position.y + FRAME_ABOVE
	var bottom := pelvis.global_position.y - FRAME_BELOW
	var aim := Vector3(head.global_position.x, (top + bottom) * 0.5, head.global_position.z)
	var dist := (top - bottom) * 0.5 / tan(deg_to_rad(FOV) * 0.5)
	var dir := _cam_dir()
	var yaw: float = cam_fixed.get("yaw", atan2(dir.z, dir.x))
	var pitch: float = cam_fixed.get("pitch", deg_to_rad(4.0))
	dist = cam_fixed.get("dist", dist)
	cam.position = aim + Vector3(cos(yaw) * cos(pitch), sin(pitch), sin(yaw) * cos(pitch)) * dist
	cam.look_at(aim, Vector3.UP)
	crowd_clear = [[cam.position, w.position, CLEAR_R]]


func _build_audio() -> void:
	audio = AudioStreamPlayer.new()
	add_child(audio)
	var p := str(doc.get("audio", ""))
	if p != "" and FileAccess.file_exists(p):
		audio.stream = AudioStreamWAV.load_from_file(p)


func _build_ui() -> void:
	var ui := CanvasLayer.new()
	ui.layer = 2
	add_child(ui)
	if subs:
		var box := VBoxContainer.new()
		box.set_anchors_preset(Control.PRESET_BOTTOM_WIDE)
		box.anchor_top = 0.74
		box.offset_left = 80
		box.offset_right = -80
		box.mouse_filter = Control.MOUSE_FILTER_IGNORE
		ui.add_child(box)
		name_label = Label.new()
		name_label.text = str(doc.get("shikona", ""))
		name_label.add_theme_font_size_override("font_size", 26)
		name_label.add_theme_color_override("font_color", Style.INK)
		name_label.add_theme_color_override("font_outline_color", Style.PAPER)
		name_label.add_theme_constant_override("outline_size", 10)
		box.add_child(name_label)
		sub_label = RichTextLabel.new()
		sub_label.bbcode_enabled = true
		sub_label.fit_content = true
		sub_label.scroll_active = false
		sub_label.add_theme_font_size_override("normal_font_size", 34)
		sub_label.add_theme_color_override("default_color", Style.INK)
		sub_label.add_theme_color_override("font_outline_color", Style.PAPER)
		sub_label.add_theme_constant_override("outline_size", 12)
		sub_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
		box.add_child(sub_label)
	if shared_world:
		return
	fade_rect = ColorRect.new()
	fade_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	fade_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var c := Style.PAPER
	if ground and ground.has_method("environment"):
		c = ground.environment().background_color
	fade_rect.color = Color(c, 1.0)
	ui.add_child(fade_rect)


# ---------------------------------------------------------------------- clock

func show_length() -> float:
	return length


func _speech_start() -> float:
	return FADE + LEAD


## The mouth shape at `at` s into the audio ("" before / after it).
func _mouth_at(at: float) -> String:
	if _mouth.is_empty() or at < float(_mouth[0][0]) or at > float(doc.get("duration", 0.0)):
		return ""
	var lo := 0
	var hi := _mouth.size() - 1
	while lo < hi:
		var mid := (lo + hi + 1) / 2
		if float(_mouth[mid][0]) <= at:
			lo = mid
		else:
			hi = mid - 1
	return str(_mouth[lo][1])


func set_time(t: float) -> void:
	_t = t
	play_time = t
	var s := t - _speech_start()
	var shape := _mouth_at(s)
	var speaking := not _words.is_empty() and s >= float(_words[0][0]) - 0.1 and s <= float(_words[-1][1]) + 0.1
	if w.face:
		# Rhubarb's shapes (its closed "x" between syllables) while the line lasts, else the resting mouth
		w.face.mouth_override = ("rhubarb/" + shape) if speaking and shape != "" else str(doc.get("rest_mouth", ""))
	w.set_time(t)
	for m in _marks:
		m.update(_t_end + t)
	# a small nod on each open syllable, eased back between them
	var open := 0.0 if shape == "" or shape == "x" or shape == "mbp" else 1.0
	var head: Node3D = w.parts["head"]
	head.basis = _head_rest * Basis(Vector3(0, 0, 1), -deg_to_rad(NOD) * open)
	if sub_label:
		var shown := 0
		for k in _words.size():
			if s >= float(_words[k][0]):
				shown = k + 1
		var words := str(doc.get("quote", "")).split(" ", false)
		var said := " ".join(words.slice(0, shown))
		var rest := " ".join(words.slice(shown))
		# words not yet spoken are laid out but invisible (text and outline), so nothing reflows
		sub_label.text = said + ("" if rest == "" else " [color=#00000000][outline_color=#00000000]%s[/outline_color][/color]" % rest)
		sub_label.modulate.a = clampf((t - FADE) / 0.3, 0.0, 1.0)
		name_label.modulate.a = sub_label.modulate.a
	if fade_rect:
		var a := 0.0
		if t < FADE:
			a = 1.0 - t / FADE
		elif t > length - FADE:
			a = clampf((t - (length - FADE)) / FADE, 0.0, 1.0)
		fade_rect.color.a = a
	if ground and ground.has_method("update"):
		ground.update(t)


## Clocked by the announcer (a show): no running ourselves, no audio of our own.
func set_show_time(t: float) -> void:
	_clocked = true
	set_time(clampf(t, 0.0, length))


func _process(delta: float) -> void:
	if _clocked or embedded:
		return
	if not shot.is_empty():
		set_time(float(shot.get("at", _speech_start() + 0.5 * float(doc.get("duration", 2.0)))))
		_shot_frames += 1
		if _shot_frames >= 12:
			DirAccess.make_dir_recursive_absolute((shot["path"] as String).get_base_dir())
			get_viewport().get_texture().get_image().save_png(shot["path"])
			get_tree().quit()
		return
	var t := _t + delta
	if not _playing and t >= _speech_start() and audio.stream:
		audio.play(t - _speech_start())
		_playing = true
	if t >= length:
		finished.emit()
		if get_tree().current_scene == self:
			t = 0.0
			_playing = false
		else:
			t = length
	set_time(t)


func _unhandled_input(event: InputEvent) -> void:
	if embedded or not event is InputEventKey or not event.pressed:
		return
	if event.keycode == KEY_SPACE or event.keycode == KEY_R:
		audio.stop()
		_playing = false
		_t = 0.0
