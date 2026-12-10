extends Node3D
## The post-bout interview: one wrestler standing on the floor just off a corner of
## the dohyo, shot close from the waist up, answers the announcer's question in one line
## and the scene fades. Everything it shows comes from an interview.json made by Python
## (sumo/interview.py, scripts/interview.py: who, the question and the answer with their
## bebebese audio and mouth tracks, the personality's pose and resting mouth, the venue,
## the corner); this scene alone decides whether the announcer is in it.
##
##   godot --path godot_viewer res://interview.tscn -- --interview=F:\abs\interview.json
##       [--announcer=0] [--venue=ID|none] [--corner=ne|nw|se|sw] [--shot=F:\abs\out.png --at=S]
##       [--yaw=RAD --pitch=RAD --dist=M] [--no-subs]
##
## With the announcer (announcer.gd, the gyoji's body, SEP to the wrestler's screen left,
## turned between the camera and them; a two-shot): they ask the question holding the mic
## to themselves (pose mic_self), then swing it to the wrestler (mic_out) for the answer,
## looking at them throughout. The mic is assets/icons/microphone.png as a flat card in the
## hand (icon_cutout.gdshader: the gunbai's look, but solid), aimed at whoever is speaking.
## `--announcer=0`, or a file with no "question": the wrestler alone, as a single.
##
## Timeline (closed form in set_time, so stills and announcer shows land anywhere):
## fade in FADE (from Style.PAPER, the dohyo-iri's cream), LEAD, the question, SWING, the answer (its mouth shapes on the face, the
## head nodding a little with each syllable), TAIL, fade out FADE, `finished`.
## The ground is the replay viewer's, as in sponsor_flag.gd: the bare dohyo or the
## venue (its environment and key light; its crowd at CROWD: empty cushions, no
## judges). The wrestler wears what the bout left on them (_add_marks: bruises,
## nosebleed, joints hurt in it flushed red, the wraps they wore). Each line shows in a
## speech bubble by its speaker's head (speech_bubble.gd), each word appearing as it is
## spoken, and a rounded name plate with the wrestler's shikona sits by their belly.
## Hidden test keys: V venues, W wrestlers (shift: back), space / R restart.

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
const Announcer = preload("res://announcer.gd")
const Rig = preload("res://announcer_rig.gd")
const Bubble = preload("res://speech_bubble.gd")

const FADE := 0.7              # s each fade takes
const LEAD := 0.6              # s from fully faded in to the first sound
const TAIL := 1.0              # s after the line before the fade out
const OFF_CORNER := 0.7        # m out from the mound's base corner, along each side
const TURN_AWAY := 22.0        # ° the wrestler faces off the camera, toward the unseen interviewer
const CAM_SIDE := 28.0         # ° the camera sits round from the corner's diagonal
const FOV := 32.0
const FRAME_BELOW := 0.12      # m under the pelvis centre the frame's bottom sits (waist up)
const FRAME_ABOVE := 0.5       # m over the head centre for the frame's top (room for a bubble)
const CLEAR_R := 1.1           # m: nobody sits this near the line from the camera to the wrestler
const CROWD := "0%"            # crowd.gd mode: the cushions, nobody on them (no shimpan either)
const SEP := 1.25              # m from the wrestler to the announcer (to the screen's left)
const ANN_FWD := 0.2           # m the announcer stands nearer the camera than the wrestler
const ANN_FACE_CAM := 0.65     # share of the announcer's facing toward the camera (the rest: the wrestler)
const W_FACE_CAM := 0.6        # the same for the wrestler, the rest toward the announcer
const SIDE_ROOM := 0.85        # m of frame beyond each of the two, sideways
const SWING := 0.7             # s from the question's end to the answer
const MIC_SIZE := 0.26         # m: the mic card's side
const MIC_UP := 0.36           # of MIC_SIZE: the card's centre above the hand along the mic
const MIC_TINT := Color("3d3e55")
const BUBBLE_IN := 0.18        # s a bubble takes to pop in or out
## Venues with a prop on the interview spot: the spot shifted, m, in the camera's frame
## (x: to the camera's right, y: toward the camera), the announcer moving with it.
## Caldera's corner fire barrels (CornerFires, 6.8 m out on the diagonals) stand
## right where the wrestler would: slid right, the barrel stands between the two.
const SPOT_SHIFT := {"volcanics": Vector2(0.75, 0.3)}
const NOD := 0.3               # ° the head tips with each syllable

@export var interview_path := ""

# Testing the look (hidden keys): V / shift+V the next / previous venue, W / shift+W the
# next / previous wrestler (museum_bodies.json) in the same interview: the pick is kept
# here and the scene reloaded at the same moment. The marks stay the interviewed side's.
static var _venue_pick = null      # String: a venue id ("none" the bare dohyo), or null
static var _wrestler_pick := ""
static var _resume_t := -1.0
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
var q_audio: AudioStreamPlayer
var fade_rect: ColorRect
var ann: Node3D                # announcer.gd, or null
var mic: MeshInstance3D
var plate: Control             # speech_bubble.gd as a pill: the shikona
var a_bubble: Control
var q_bubble: Control
var use_ann := true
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
var _q_playing := false
var _q := {}                   # doc "question"
var _q_start := 0.0
var _a_start := 0.0
var _w_at := Vector3.ZERO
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
		elif arg.begins_with("--announcer="):
			use_ann = arg.substr(12) not in ["0", "false", "off", "no"]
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
	if interview_path == "" and not embedded:
		interview_path = SceneSwitcher.newest_interview()      # (none given: the newest built)
	var parsed = JSON.parse_string(FileAccess.get_file_as_string(interview_path)) if interview_path != "" else null
	if parsed is Dictionary:
		doc = parsed
	else:     # (doc is typed: a failed parse's null can't go in it, which stopped _ready here)
		push_error("interview: no --interview=PATH (or it didn't parse): %s" % interview_path)
		doc = {}
	venue = str(venue_arg) if venue_arg != null else str(doc.get("venue", ""))
	if _venue_pick != null:
		venue = str(_venue_pick)
	corner = corner_arg if corner_arg != "" else str(doc.get("corner", "se"))
	_mouth = doc.get("mouth", [])
	_words = doc.get("words", [])
	_q = doc.get("question", {}) if doc.get("question") is Dictionary else {}
	use_ann = use_ann and not _q.is_empty()
	_q_start = FADE + LEAD
	_a_start = _q_start + float(_q.get("duration", 0.0)) + SWING if use_ann else FADE + LEAD
	length = _a_start + float(doc.get("duration", 3.0)) + TAIL + FADE
	_build_ground()
	_build_wrestler()
	_build_announcer()
	_build_camera()
	_build_audio()
	_build_ui()
	if _resume_t >= 0.0:
		_t = minf(_resume_t, length)
		_resume_t = -1.0
	set_time(_t)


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


## The camera's right (horizontal), looking along -_cam_dir().
func _cam_right() -> Vector3:
	return (-_cam_dir()).cross(Vector3.UP).normalized()


## Where the announcer stands: SEP to the wrestler's screen left, a little nearer the camera.
func _ann_at() -> Vector3:
	var at := _w_at - _cam_right() * SEP + _cam_dir() * ANN_FWD
	return Vector3(at.x, DohyoShape.ground_y(at.x, at.z), at.z)


func _build_wrestler() -> void:
	var path := ProjectSettings.globalize_path("res://").path_join("../data/museum_bodies.json").simplify_path()
	var bodies: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(path))["wrestlers"]
	var id := str(doc.get("wrestler", ""))
	if _wrestler_pick != "" and bodies.has(_wrestler_pick):
		id = _wrestler_pick
		doc["shikona"] = str(bodies[id]["face"].get("shikona", id))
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
	var shift: Vector2 = SPOT_SHIFT.get(venue, Vector2.ZERO)
	at += _cam_right() * shift.x + _cam_dir() * shift.y
	_w_at = at
	# face the camera (on the mound's side, so the crowd is behind them), turned a
	# little toward the interviewer beside it (the announcer, when there is one)
	var cam_dir := _cam_dir()
	var face_dir := cam_dir.rotated(Vector3.UP, deg_to_rad(-TURN_AWAY))
	if use_ann:
		var to_ann := _ann_at() - at
		face_dir = (cam_dir * W_FACE_CAM + Vector3(to_ann.x, 0.0, to_ann.z).normalized() * (1.0 - W_FACE_CAM)).normalized()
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


## The announcer, the mic in their right hand, and their pose track: the mic to
## themselves for the question, out to the wrestler as it ends.
func _build_announcer() -> void:
	if not use_ann:
		return
	ann = Announcer.new()
	ann.name = "Announcer"
	add_child(ann)
	var at := _ann_at()
	var to_cam := _cam_dir()
	var to_w := Vector3(_w_at.x - at.x, 0.0, _w_at.z - at.z).normalized()
	var face := (to_cam * ANN_FACE_CAM + to_w * (1.0 - ANN_FACE_CAM)).normalized()
	ann.transform = Transform3D(Basis.looking_at(-face, Vector3.UP), at)     # (+Z forward)
	var q_end := _q_start + float(_q.get("duration", 0.0))
	ann.setup([{"t": 0.0, "type": "pose", "pose": "mic_self"},
		{"t": q_end - 0.15, "type": "pose", "pose": "mic_out"}], length)
	mic = MeshInstance3D.new()
	mic.name = "Mic"
	var quad := QuadMesh.new()
	quad.size = Vector2.ONE * MIC_SIZE
	mic.mesh = quad
	var m := ShaderMaterial.new()
	m.shader = load("res://icon_cutout.gdshader")
	var path := ProjectSettings.globalize_path("res://").path_join("../assets/icons/microphone.png").simplify_path()
	if FileAccess.file_exists(path):
		var img := Image.load_from_file(path)
		img.fix_alpha_edges()
		img.generate_mipmaps()
		m.set_shader_parameter("icon", ImageTexture.create_from_image(img))
	mic.material_override = m
	mic.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mic.set_instance_shader_parameter("tint", MIC_TINT)
	add_child(mic)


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
	if use_ann:
		# a two-shot: aimed between them, back far enough for both with SIDE_ROOM either side
		var mid := (head.global_position + ann.global_position) * 0.5
		aim = Vector3(mid.x, aim.y, mid.z)
		var vp := get_viewport().get_visible_rect().size
		var half_h := atan(tan(deg_to_rad(FOV) * 0.5) * vp.x / maxf(vp.y, 1.0))
		dist = maxf(dist, (SEP * 0.5 + SIDE_ROOM) / tan(half_h))
	var dir := _cam_dir()
	var yaw: float = cam_fixed.get("yaw", atan2(dir.z, dir.x))
	var pitch: float = cam_fixed.get("pitch", deg_to_rad(4.0))
	dist = cam_fixed.get("dist", dist)
	cam.position = aim + Vector3(cos(yaw) * cos(pitch), sin(pitch), sin(yaw) * cos(pitch)) * dist
	cam.look_at(aim, Vector3.UP)
	crowd_clear = [[cam.position, w.position, CLEAR_R]]
	if ann:
		crowd_clear.append([cam.position, ann.position, CLEAR_R])


func _build_audio() -> void:
	audio = AudioStreamPlayer.new()
	add_child(audio)
	var p := _family_audio(doc)
	if p != "" and FileAccess.file_exists(p):
		audio.stream = AudioStreamWAV.load_from_file(p)
	q_audio = AudioStreamPlayer.new()
	add_child(q_audio)
	var qp := _family_audio(_q)
	if use_ann and qp != "" and FileAccess.file_exists(qp):
		q_audio.stream = AudioStreamWAV.load_from_file(qp)


## A line's WAV in the sound family `--sound-family=` names (bebebese renders one per family:
## "audio_families"), else its "audio" (the default family's).
static func _family_audio(d: Dictionary) -> String:
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--sound-family="):
			var p := str(d.get("audio_families", {}).get(a.get_slice("=", 1), ""))
			if p != "":
				return p
	return str(d.get("audio", ""))


func _build_ui() -> void:
	var ui := CanvasLayer.new()
	ui.layer = 2
	add_child(ui)
	if subs:
		plate = Bubble.new()
		plate.setup(str(doc.get("shikona", "")), 0, false, true, 24)
		ui.add_child(plate)
		a_bubble = Bubble.new()
		a_bubble.setup(str(doc.get("quote", "")), 1)
		ui.add_child(a_bubble)
		if use_ann:
			q_bubble = Bubble.new()
			q_bubble.setup(str(_q.get("text", "")), 0)
			ui.add_child(q_bubble)
	if shared_world:
		return
	fade_rect = ColorRect.new()
	fade_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	fade_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	fade_rect.color = Color(Style.PAPER, 1.0)     # the dohyo-iri's cream
	ui.add_child(fade_rect)


# ---------------------------------------------------------------------- clock

func show_length() -> float:
	return length


func _speech_start() -> float:
	return _a_start


## The mouth shape at `at` s into a take's audio ("" before / after it).
static func _shape_at(track: Array, at: float, duration: float) -> String:
	if track.is_empty() or at < float(track[0][0]) or at > duration:
		return ""
	var lo := 0
	var hi := track.size() - 1
	while lo < hi:
		var mid := (lo + hi + 1) / 2
		if float(track[mid][0]) <= at:
			lo = mid
		else:
			hi = mid - 1
	return str(track[lo][1])


func _mouth_at(at: float) -> String:
	return _shape_at(_mouth, at, float(doc.get("duration", 0.0)))


## How many of a take's words have begun `s` s into it.
static func _words_by(words: Array, s: float) -> int:
	var n := 0
	for k in words.size():
		if s >= float(words[k][0]):
			n = k + 1
	return n


## 0..1: popped in from `t_in`, out from `t_out` (each over BUBBLE_IN).
static func _pop(t: float, t_in: float, t_out := INF) -> float:
	return clampf((t - t_in) / BUBBLE_IN, 0.0, 1.0) * clampf((t_out + BUBBLE_IN - t) / BUBBLE_IN, 0.0, 1.0)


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
	if ann:
		_update_announcer(t)
	if plate:
		var w_head: Vector3 = (w.geoms["head"][0] as Node3D).global_position
		plate.place(cam.unproject_position(w.parts["abdomen"].global_position))
		plate.pop = _pop(t, FADE * 0.5)
		a_bubble.place(cam.unproject_position(w_head + Vector3.UP * 0.16), _head_rect(w_head, 0.16))
		a_bubble.show_words(_words_by(_words, s))
		a_bubble.pop = _pop(t, _a_start - BUBBLE_IN)
		if q_bubble:
			var a_head: Vector3 = ann.to_global(ann._p[Rig.HEAD])
			q_bubble.place(cam.unproject_position(a_head + Vector3.UP * 0.16), _head_rect(a_head, 0.13))
			q_bubble.show_words(_words_by(_q.get("words", []), t - _q_start))
			q_bubble.pop = _pop(t, _q_start - BUBBLE_IN, _a_start - BUBBLE_IN)
	if fade_rect:
		var a := 0.0
		if t < FADE:
			a = 1.0 - t / FADE
		elif t > length - FADE:
			a = clampf((t - (length - FADE)) / FADE, 0.0, 1.0)
		fade_rect.color.a = a
	if ground and ground.has_method("update"):
		ground.update(t)


## A head on screen: the square round the projection of a sphere at `at`, radius `r` m.
func _head_rect(at: Vector3, r: float) -> Rect2:
	var c := cam.unproject_position(at)
	var e := cam.unproject_position(at + cam.global_basis.x * r)
	var px := c.distance_to(e)
	return Rect2(c - Vector2(px, px), Vector2(2.0 * px, 2.0 * px))


## The announcer at `t`: body, mouth (the question's track), eyes on the wrestler, and
## the mic in the right hand, aimed at whoever speaks (easing over as the arm swings).
func _update_announcer(t: float) -> void:
	var w_head: Vector3 = (w.geoms["head"][0] as Node3D).global_position
	# asking: half to the camera, half to the wrestler; then on the wrestler as they answer
	var q_end0 := _q_start + float(_q.get("duration", 0.0))
	var k_look := smoothstep(q_end0 - 0.3, q_end0 + 0.3, t)
	ann.look_at_world = cam.global_position.lerp(w_head, 0.5 + 0.5 * k_look)
	var sh := _shape_at(_q.get("mouth", []), t - _q_start, float(_q.get("duration", 0.0)))
	ann.mouth = sh if sh != "" else "x"
	ann.advance(t)
	var p: PackedVector3Array = ann._p
	var hand: Vector3 = ann.to_global(p[Rig.HAND_R])
	var mouth_self: Vector3 = ann.to_global(p[Rig.HEAD] + Vector3(0, -0.06, 0.1))
	var mouth_w := w_head + Vector3(0, -0.05, 0)
	var q_end := _q_start + float(_q.get("duration", 0.0))
	var k := smoothstep(q_end - 0.15, q_end + SWING * 0.8, t)
	var axis := (mouth_self - hand).normalized().slerp((mouth_w - hand).normalized(), k)
	var to_cam := cam.global_position - hand
	var n := (to_cam - axis * to_cam.dot(axis)).normalized()
	mic.global_transform = Transform3D(Basis(axis.cross(n), axis, n), hand + axis * MIC_SIZE * MIC_UP)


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
	if audio == null or q_audio == null:     # the script reloaded under a running scene: members reset
		return
	var t := _t + delta
	if not _q_playing and t >= _q_start and q_audio.stream:
		q_audio.play(t - _q_start)
		_q_playing = true
	if not _playing and t >= _speech_start() and audio.stream:
		audio.play(t - _speech_start())
		_playing = true
	if t >= length:
		finished.emit()
		if get_tree().current_scene == self:
			t = 0.0
			_playing = false
			_q_playing = false
		else:
			t = length
	set_time(t)


func _unhandled_input(event: InputEvent) -> void:
	if embedded or not event is InputEventKey or not event.pressed:
		return
	if event.keycode == KEY_V or event.keycode == KEY_W:
		_cycle(event.keycode == KEY_V, -1 if event.shift_pressed else 1)
		return
	if event.keycode == KEY_SPACE or event.keycode == KEY_R:
		audio.stop()
		q_audio.stop()
		_playing = false
		_q_playing = false
		_t = 0.0


## The next venue (`venues`) or wrestler by `step`, then the scene again at this moment.
func _cycle(venues: bool, step: int) -> void:
	if venues:
		var ids: Array = load("res://replay_viewer.gd").venue_ids()
		var i := ids.find(venue if venue != "" else "none")
		_venue_pick = ids[posmod(i + step, ids.size())]
		print("interview: venue ", _venue_pick)
	else:
		var path := ProjectSettings.globalize_path("res://").path_join("../data/museum_bodies.json").simplify_path()
		var ids: Array = (JSON.parse_string(FileAccess.get_file_as_string(path))["wrestlers"] as Dictionary).keys()
		ids.sort()
		var cur := _wrestler_pick if _wrestler_pick != "" else str(doc.get("wrestler", ""))
		_wrestler_pick = ids[posmod(ids.find(cur) + step, ids.size())]
		print("interview: wrestler ", _wrestler_pick)
	_resume_t = _t
	get_tree().reload_current_scene()
