extends Node3D
## The hit lab: one wrestler face on, taking a scripted run of blows, to look at
## what a hit sets off (hit_fx.gd): the wince, the head's flinch, nosebleeds,
## bruises. Their stat-card portrait (top right) draws the same wounds.
##
##   godot --path godot_viewer res://hit_lab.tscn -- [--wrestler=ID] [--cam=front|face|three_quarter|side]
##
## Stills: `-- --shot=/abs/out.png [--at=S]` runs the script to S seconds
## (default 9) on the fixed clock, saves one frame and quits.
## Tilt: `-- --tilt=ROLL,PITCH [--tilt-at=S]` tips the wrestler about the head
## (degrees; roll + toward the wrestler's right, pitch + leaning back), easing
## in over a second from S (default 0), to see blood follow gravity.
##
## Wounds: `-- --wounds=/abs/in.json` starts from saved bruises and blood (an
## after-bout look: no scripted blows); `-- --save-wounds=/abs/out.json` saves
## them when a still is taken, or on S. `--bruise-tone=K` draws bruises K of
## the way from the skin to their colour (default 1), for trying shades;
## `--bruise-tint=HEX[,K]` mixes a colour in, `--bruise-shift=DE[,DARK,GREY,HUE]` sets
## an equal-contrast OKLab bruise (bruises.gd tone_ok), `--bruise-blur=M` softens the
## edge, `--bruise-wobble=AMP[,FREQ]` moves it with low-detail noise.
##
## Skin (skin.gd): every blow dents the skin and sends a ring across it; TAPS
## are blows too light to bruise (fast slaps vs slow shoves), GRABS hands that
## pull the skin and let go, JOLTS lunge the wrestler and stop dead for the
## jiggle. `--slow=K` runs the clock at K (also [ ]), `--skin=K` scales it all
## (0 off). Holds act as the physics' (sumo/wrestler.py update_grips, at full
## strength): past its reach (GripConfig.reach_flesh / reach_mawashi) a hold
## slides along the skin toward the hand, and one pulled straight out tears once
## the hand is its reach + OFF_MARGIN off the skin (the last GRABS row pulls until
## it does). `--reach=FLESH[,MAWASHI]` (m) tries other reaches, `--grip-max=M` the
## most a grip pulls the skin (skin.gd grip_max).
##
## Profiling: `--profile` runs the whole script once with vsync off, one DT
## step per frame, and prints per-frame costs (skin update / record, all of
## the hit effects' redraw, CPU and GPU render time) before quitting. Compare
## with `--skin=0` for what the skin costs; `--profile-hits=N` adds N spent
## blows first (a long bout's worth) for the per-hit cost.
##
## Controls: click the body to hit it there (shift: hard) | G + drag on the
## body to grab and pull (let go, slide past the reach, or tear) | J jolt |
## right-drag orbit | wheel zoom | ← → roll, ↑ ↓ lean back / forward, 0 level |
## R restart | space pause | [ ] slower / faster | 1 2 3 4 camera | P portrait |
## S save wounds

const Style = preload("res://style.gd")
const Posed = preload("res://posed_wrestler.gd")
const HitFx = preload("res://hit_fx.gd")
const Wounds = preload("res://wounds.gd")
const Bruises = preload("res://bruises.gd")
const Portrait = preload("res://portrait.gd")
const Poses = preload("res://poses.gd")
const Roster = preload("res://roster_data.gd")
const SkinFx = preload("res://skin.gd")
const Nosebleed = preload("res://nosebleed.gd")

const DT := 1.0 / 120.0
const TILT_RATE := 60.0       # °/s while an arrow key is held
const TILT_EASE := 1.0        # s a scripted tilt takes to come in
## The faux bout: [t, side, up, strength]. side / up: where on the face, in head
## radii (side + toward the wrestler's left); the blow comes straight at the face.
const SCRIPT := [
	[0.6, -0.65, 0.05, 0.5],    # a slap on the right cheek: wince and flinch, no blood
	[1.6, 0.06, -0.10, 0.6],    # on the nose: it starts
	[2.9, -0.10, -0.06, 0.8],
	[4.2, 0.00, -0.15, 1.0],    # a full thrust: both nostrils, hard
	[6.0, 0.55, 0.30, 0.6],     # the left brow: no more blood
]
## Blows to the body: [t, geom kind, angle° round it from the front (+ toward
## the wrestler's left), height -1..1, strength] (posed_wrestler.surface).
const BODY_SCRIPT := [
	[1.0, "chest", 30.0, 0.3, 0.3],        # small bruises ...
	[2.3, "abdomen", -35.0, -0.1, 0.9],    # ... a big one
	[3.0, "chest", 18.0, 0.0, 0.6],        # overlapping the first
	[3.6, "upper_arm_r", -60.0, -0.2, 0.5],
	[5.0, "chest", -40.0, 0.5, 1.0],       # fist-sized
	[5.4, "forearm_l", 70.0, 0.3, 0.2],
]
## Blows too light to bruise, for the skin: [t, geom kind, angle°, height,
## smacking force N, closing speed m/s].
const TAPS := [
	[6.5, "abdomen", 10.0, 0.1, 300.0, 1.9],      # a fast slap: tight, quick
	[7.3, "abdomen", -25.0, -0.2, 300.0, 0.3],    # the same force, slow: broad and soft
	[7.9, "upper_arm_l", 70.0, 0.1, 200.0, 1.5],  # spreads past the shoulder onto the chest
]
## Hands pulling the skin: [t grab, t let go, geom kind, angle°, height, upward
## tilt of the pull, pull (m) reached at let go]; a hold tears away early once
## its pull passes the reach + OFF_MARGIN.
const GRABS := [
	[8.2, 9.2, "abdomen", -30.0, 0.25, 0.4, 0.016],
	[8.5, 9.6, "upper_arm_r", -80.0, -0.1, 0.0, 0.012],
	[10.6, 11.4, "abdomen", 25.0, 0.0, 0.3, 0.08],     # pulled until it tears (3 cm at 10.9 s, 4 at 11.0, 6 at 11.2)
]
## Lunges for the jiggle: [t, metres forward]; it speeds up and stops dead.
const JOLTS := [[4.6, 0.12], [10.2, -0.1]]
const JOLT_TIME := 0.14       # s the lunge takes
const JOLT_BACK := 1.4        # s it eases back over, after a pause
const HAND_R := 0.045         # m, the drawn hand
const PORTRAIT_PX := Vector2i(220, 300)
const CAMS := {
	"front": [Vector3(0, -0.28, 0), 1.7, 0.0, 30.0],     # aim offset from the head, distance, yaw°, fov
	"face": [Vector3(0, -0.04, 0), 0.75, 0.0, 30.0],
	"three_quarter": [Vector3(0, -0.25, 0), 1.7, 40.0, 30.0],
	"side": [Vector3(0, -0.45, 0), 1.5, -75.0, 30.0],     # from the wrestler's right: the skin in profile
}

var w: Node3D
var fx
var cam: Camera3D
var cam_name := "front"
var cam_aim := Vector3.ZERO
var cam_yaw := 0.0
var cam_pitch := 0.0
var cam_dist := 1.7
var caption: Label
var paused := false
var next_hit := 0
var next_body := 0
var portrait
var portrait_tex: TextureRect
var save_path := ""
var wounds_path := ""
var shot := ""
var shot_at := 9.0
var _acc := 0.0
var tilt := Vector2.ZERO          # by hand: roll, pitch in degrees
var script_tilt := Vector2.ZERO   # from --tilt, eased in from tilt_at
var tilt_at := 0.0
var _base := Transform3D.IDENTITY # the wrestler standing upright
var _pivot := Vector3.ZERO        # the head's centre, upright
var _shot_wait := 0.6
var time_scale := 1.0
var profile := false
var profile_hits := 0
const PROFILE_END := 11.5     # s: past the last scripted blow, grab and jolt
const PROFILE_WARM := 30      # frames left out at the start (shader compiles)
var _prof := {"frame": [], "redraw": [], "gpu": [], "cpu": [], "prims": []}
var _prof_frames := 0
var _prof0 := {}
var reach_flesh := 0.06       # m: GripConfig.reach_flesh (--reach)
var reach_mawashi := 0.085    # m: GripConfig.reach_mawashi
const OFF_MARGIN := 0.01      # m: GripConfig.off_margin
var _grab_tracks: Array = []  # skin grip track per GRABS row, then one for the mouse
var _hands: Array = []        # a drawn hand per track
var _drag := {}               # the mouse's hold: part, local anchor, hand (world)
var _jolts: Array = []        # [t, metres] (scripted + J)
var _drag_plane_d := 0.0


func _ready() -> void:
	get_tree().root.theme = Style.theme()
	var want := "iron_furnace"
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--wrestler="):
			want = arg.substr(11)
		elif arg.begins_with("--cam="):
			cam_name = arg.substr(6)
		elif arg.begins_with("--shot="):
			shot = arg.substr(7)
		elif arg.begins_with("--at="):
			shot_at = float(arg.substr(5))
		elif arg.begins_with("--tilt="):
			var v := arg.substr(7).split(",")
			script_tilt = Vector2(float(v[0]), float(v[1]) if v.size() > 1 else 0.0)
		elif arg.begins_with("--tilt-at="):
			tilt_at = float(arg.substr(10))
		elif arg.begins_with("--wounds="):
			wounds_path = arg.substr(9)
		elif arg.begins_with("--save-wounds="):
			save_path = arg.substr(14)
		elif arg.begins_with("--bruise-tone="):
			Bruises.strength = float(arg.substr(14))
		elif arg.begins_with("--bruise-blur="):    # m, the soft edge's half-width
			Bruises.blur = float(arg.substr(14))
		elif arg.begins_with("--bruise-tint="):    # HEX[,K]: a colour mixed K of the way into bruises
			var bt := arg.substr(14).split(",")
			Bruises.tint = Color(bt[0])
			Bruises.tint_mix = float(bt[1]) if bt.size() > 1 else 0.2
		elif arg.begins_with("--bruise-shift="):   # CONTRAST[,DARK,GREY,HUE]: equal-contrast OKLab bruises (bruises.gd tone_ok)
			var bs := arg.substr(15).split(",")
			Bruises.contrast = float(bs[0])
			if bs.size() > 3:
				Bruises.mix = Vector3(float(bs[1]), float(bs[2]), float(bs[3]))
		elif arg.begins_with("--bruise-wobble="):  # AMP[,FREQ]: m the edge moves, 1/m the noise's scale
			var w := arg.substr(16).split(",")
			Bruises.wobble = float(w[0])
			if w.size() > 1:
				Bruises.wobble_freq = float(w[1])
		elif arg.begins_with("--blood="):          # FRESH,DRY hex: the nosebleed's wet and dried colours
			var c := arg.substr(8).split(",")
			Nosebleed.fresh_color = Color(c[0])
			if c.size() > 1:
				Nosebleed.dry_color = Color(c[1])
		elif arg.begins_with("--slow="):
			time_scale = float(arg.substr(7))
		elif arg.begins_with("--skin="):
			SkinFx.strength = float(arg.substr(7))
		elif arg.begins_with("--reach="):
			var r := arg.substr(8).split(",")
			reach_flesh = float(r[0])
			if r.size() > 1:
				reach_mawashi = float(r[1])
		elif arg.begins_with("--grip-max="):
			SkinFx.grip_max = float(arg.substr(11))
		elif arg == "--profile":
			profile = true
		elif arg.begins_with("--profile-hits="):
			profile = true
			profile_hits = int(arg.substr(15))
	_build_environment()
	_build_wrestler(want)
	_build_ui()
	_set_cam(cam_name)
	if profile:
		DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
		RenderingServer.viewport_set_measure_render_time(get_viewport().get_viewport_rid(), true)
		caption.visible = false
		for i in profile_hits:     # spent blows well before the script starts
			fx.skin.add_hit(-10.0 + i * 1e-3, "chest", Vector3(0.1, 0.0, 0.0), 500.0, 1.0)
	if shot != "":
		paused = true
		caption.visible = false
		while fx.t < shot_at - 1e-6:
			_step()
	fx.redraw()


func _read_json(rel: String):
	var path := ProjectSettings.globalize_path("res://").path_join(rel).simplify_path()
	return JSON.parse_string(FileAccess.get_file_as_string(path))


func _build_wrestler(id: String) -> void:
	var bodies: Dictionary = _read_json("../data/museum_bodies.json")["wrestlers"]
	if not bodies.has(id):
		push_warning("no wrestler %s; using iron_furnace" % id)
		id = "iron_furnace"
	var geoms: Array = []
	for g in bodies[id]["geoms"]:
		geoms.append(g.duplicate(true))
	Style.recolor({"geoms": geoms})
	w = Posed.new()
	w.build(bodies[id], "a_", geoms)
	add_child(w)
	w.set_process(false)          # the lab's clock drives the face and breath
	w.place({})
	_base = w.transform
	_pivot = _head_center()
	var wounds := Wounds.new()
	if wounds_path != "":
		if wounds.load_file(wounds_path) == OK:
			next_hit = SCRIPT.size()          # after the bout: no more blows
			next_body = BODY_SCRIPT.size()
		else:
			push_warning("couldn't read wounds from %s" % wounds_path)
	fx = HitFx.new()
	add_child(fx)
	fx.setup(w, wounds)
	for i in GRABS.size() + 1:
		_grab_tracks.append(fx.skin.add_grip_track(DT))
		var hand := MeshInstance3D.new()
		var sm := SphereMesh.new()
		sm.radius = HAND_R
		sm.height = 2.0 * HAND_R
		hand.mesh = sm
		var g: Dictionary = w.geoms["hand_r"][1] if w.geoms.has("hand_r") else w.geoms["head"][1]
		var rgba: Array = g["rgba"]
		hand.material_override = Style.toon(Color(rgba[0], rgba[1], rgba[2]))
		hand.top_level = true
		hand.visible = false
		add_child(hand)
		_hands.append(hand)
	_jolts = JOLTS.duplicate(true)
	_build_portrait(id, bodies[id], geoms, wounds)


## The wrestler's stat-card portrait, drawing the same wounds as the body.
func _build_portrait(id: String, entry: Dictionary, geoms: Array, wounds) -> void:
	var data := {"bodies": entry["bodies"], "frames": [{"q": entry["q"], "p": entry["p"]}], "geoms": geoms}
	var f: Dictionary = entry["face"]
	portrait = Portrait.new()
	portrait.grow = false
	portrait.res_scale = 2.0
	portrait.wounds = wounds
	add_child(portrait)
	portrait.setup(data, "a_", {"name": f["name"], "eyes": f["eyes"], "mouth": f["mouth"]},
		Poses.for_wrestler(Roster.load_entry("wrestlers", id), id + "a_"), true, PORTRAIT_PX)


func _step() -> void:
	while next_hit < SCRIPT.size() and SCRIPT[next_hit][0] <= fx.t + 1e-6:
		var h: Array = SCRIPT[next_hit]
		_hit_face(h[1], h[2], h[3])
		next_hit += 1
	while next_body < BODY_SCRIPT.size() and BODY_SCRIPT[next_body][0] <= fx.t + 1e-6:
		var b: Array = BODY_SCRIPT[next_body]
		_hit_body(b[1], b[2], b[3], b[4])
		next_body += 1
	for tp in TAPS:
		if absf(float(tp[0]) - fx.t) < DT / 2.0 and wounds_path == "":
			_tap(tp[1], tp[2], tp[3], tp[4], tp[5])
	_apply_tilt()
	_grab_step()
	fx.step(DT)


## Tip the wrestler about the head's centre: the hand tilt plus the scripted one.
func _apply_tilt() -> void:
	var k := clampf((fx.t - tilt_at) / TILT_EASE, 0.0, 1.0)
	var a := tilt + script_tilt * (k * k * (3.0 - 2.0 * k))
	var r := Basis(Vector3.RIGHT, deg_to_rad(a.x)) * Basis(Vector3.BACK, deg_to_rad(a.y))
	w.transform = Transform3D(r, _pivot - r * _pivot + Vector3(_lunge(), 0.0, 0.0)) * _base


## How far forward (+x, the way the wrestler faces) the jolts have the wrestler
## now: each speeds up over JOLT_TIME and stops dead, then eases back.
func _lunge() -> float:
	var x := 0.0
	for j in _jolts:
		var age: float = fx.t - float(j[0])
		if age < 0.0:
			continue
		var k := minf(age / JOLT_TIME, 1.0)
		var back := smoothstep(JOLT_TIME + 0.5, JOLT_TIME + 0.5 + JOLT_BACK, age)
		x += float(j[1]) * k * k * (1.0 - back)
	return x


## A blow too light to bruise, on geom `kind`'s surface.
func _tap(kind: String, angle: float, height: float, smack: float, speed: float) -> void:
	var p: Vector3 = w.surface(kind, angle, height, 0.0)
	var c: Vector3 = (w.geoms[kind][0] as MeshInstance3D).global_position
	fx.hit({"part": kind, "point": p, "dir": (c - p).normalized(), "strength": 0.0, "bruise": 0.0,
		"smack": smack, "speed": speed})


## This step's sample of every hand's hold (GRABS, then the mouse), and the
## hands drawn where they are.
func _grab_step() -> void:
	for i in GRABS.size():
		var gr: Array = GRABS[i]
		var k: int = _grab_tracks[i]
		var k_in: float = (fx.t - float(gr[0])) / (float(gr[1]) - float(gr[0]))
		var on: bool = fx.t >= float(gr[0]) - 1e-6 and fx.t < float(gr[1]) - 1e-6 and wounds_path == "" \
			and float(gr[6]) * k_in <= _reach(str(gr[2])) + OFF_MARGIN
		var hand_mi: MeshInstance3D = _hands[i]
		if not on:
			fx.skin.push_grip(k, "")
			hand_mi.visible = false
			continue
		var kind: String = gr[2]
		var anchor: Vector3 = w.surface(kind, gr[3], gr[4], 0.0)
		var c: Vector3 = (w.geoms[kind][0] as MeshInstance3D).global_position
		var out := (anchor - c).normalized()
		var dir := (out + Vector3.UP * float(gr[5])).normalized()
		var hand: Vector3 = anchor + dir * float(gr[6]) * k_in
		fx.skin.push_grip(k, Wounds.part_of(kind), anchor, hand)
		hand_mi.visible = true
		hand_mi.global_position = hand + out * HAND_R
	var km: int = _grab_tracks[-1]
	var mouse_hand: MeshInstance3D = _hands[-1]
	if _drag.is_empty():
		fx.skin.push_grip(km, "")
		mouse_hand.visible = false
		return
	var part: String = _drag["part"]
	var anchor_w: Vector3 = (w.parts[part] as Node3D).global_transform * (_drag["local"] as Vector3)
	var hand_w: Vector3 = _drag["hand"]
	var reach := _reach(_drag["kind"])
	var at_hand: Array = fx.skin._surface(part, hand_w)
	if (hand_w - (at_hand[0] as Vector3)).dot(at_hand[1]) > reach + OFF_MARGIN:
		_drag = {}                # torn away: it snaps back
		fx.skin.push_grip(km, "")
		mouse_hand.visible = false
		return
	if anchor_w.distance_to(hand_w) > reach:
		# slipping: the anchor slides along the skin until it is the reach from the hand
		var slid: Vector3 = hand_w + (anchor_w - hand_w).normalized() * reach
		anchor_w = fx.skin._surface(part, slid)[0]
		_drag["local"] = (w.parts[part] as Node3D).global_transform.affine_inverse() * anchor_w
	fx.skin.push_grip(km, part, anchor_w, hand_w)
	mouse_hand.visible = true
	var off := hand_w - anchor_w
	mouse_hand.global_position = hand_w + (off.normalized() * HAND_R if off.length() > 1e-4 else Vector3.ZERO)


## The pull at which a hold on geom `kind` starts to slip.
func _reach(kind: String) -> float:
	return reach_mawashi if kind == "mawashi" else reach_flesh


## A blow straight at the face, landing `side` / `up` head radii off its middle.
func _hit_face(side: float, up: float, strength: float) -> void:
	var c := _head_center()
	var r := _head_radius()
	var head: Node3D = w.parts["head"]
	var local := Vector3(sqrt(maxf(1.0 - side * side - up * up, 0.0)), up, -side)
	var p: Vector3 = c + head.global_basis * local * r
	fx.hit({"part": "head", "point": p, "dir": -(head.global_basis * Vector3.RIGHT).normalized(), "strength": strength})


## A blow on geom `kind`'s surface (posed_wrestler.surface), driven in toward its middle.
func _hit_body(kind: String, angle: float, height: float, strength: float) -> void:
	var p: Vector3 = w.surface(kind, angle, height, 0.0)
	var c: Vector3 = (w.geoms[kind][0] as MeshInstance3D).global_position
	fx.hit({"part": kind, "point": p, "dir": (c - p).normalized(), "strength": strength})


## The geom (sphere or capsule) a ray from `o` along unit `d` first meets, and
## where: [kind, point], or [] for none. Sphere-traced over the geoms' shapes.
func _pick(o: Vector3, d: Vector3) -> Array:
	var shapes := {}
	for kind in w.geoms:
		var g: Dictionary = w.geoms[kind][1]
		if g["type"] == "box":
			continue
		var xf: Transform3D = (w.geoms[kind][0] as MeshInstance3D).global_transform
		var r := float(g["size"][0])
		var half := float(g["size"][1]) / 2.0 - r if g["type"] == "capsule" else 0.0
		var axis := xf.basis.y.normalized() * half
		shapes[kind] = [xf.origin - axis, xf.origin + axis, r]
	var s := 0.0
	while s < 10.0:
		var p := o + d * s
		var best := INF
		var hit := ""
		for kind in shapes:
			var sh: Array = shapes[kind]
			var dist := p.distance_to(Geometry3D.get_closest_point_to_segment(p, sh[0], sh[1])) - float(sh[2])
			if dist < best:
				best = dist
				hit = kind
		if best < 1e-4:
			return [hit, p]
		s += best
	return []


func _head_center() -> Vector3:
	var mi: MeshInstance3D = w.geoms["head"][0]
	return mi.global_position


func _head_radius() -> float:
	return float(w.geoms["head"][1]["size"][0])


func _process(delta: float) -> void:
	var turn := Vector2(Input.get_axis("ui_right", "ui_left"), Input.get_axis("ui_down", "ui_up"))
	if turn != Vector2.ZERO:
		tilt += turn * TILT_RATE * delta
		_apply_tilt()
	if profile:
		_profile_frame(delta)
		return
	if not paused:
		_acc += delta * time_scale
		while _acc >= DT:
			_acc -= DT
			_step()
	fx.redraw()
	if caption.visible:
		caption.text = "t %.2f s  ×%.2f   blows %d   drops %d   roll %d°  pitch %d°%s" % [fx.t, time_scale, fx.events.size(), fx.nosebleed.drop_count(),
			roundi(tilt.x + script_tilt.x), roundi(tilt.y + script_tilt.y), "   (paused)" if paused else ""]
	if shot != "":
		_shot_wait -= delta
		if _shot_wait <= 0.0:
			get_viewport().get_texture().get_image().save_png(shot)
			_save_wounds()
			get_tree().quit()


## One --profile frame: a DT step, the redraw timed, last frame's render times.
func _profile_frame(delta: float) -> void:
	_step()
	var t_us := Time.get_ticks_usec()
	fx.redraw()
	var redraw_us := Time.get_ticks_usec() - t_us
	_prof_frames += 1
	if _prof_frames == PROFILE_WARM:
		_prof0 = SkinFx.prof.duplicate()
		fx.prof.clear()
	if _prof_frames <= PROFILE_WARM:
		return
	var vp := get_viewport().get_viewport_rid()
	_prof["frame"].append(delta * 1000.0)
	_prof["redraw"].append(redraw_us / 1000.0)
	_prof["gpu"].append(RenderingServer.viewport_get_measured_render_time_gpu(vp))
	_prof["cpu"].append(RenderingServer.viewport_get_measured_render_time_cpu(vp))
	_prof["prims"].append(RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_PRIMITIVES_IN_FRAME))
	if fx.t < PROFILE_END:
		return
	var p: Dictionary = SkinFx.prof
	var nu: int = p["update_n"] - _prof0["update_n"]
	var nr: int = p["record_n"] - _prof0["record_n"]
	print("profile: skin x%.2f, %d frames, %d spent hits, GPU %s" % [SkinFx.strength, _prof["frame"].size(), profile_hits,
		RenderingServer.get_video_adapter_name()])
	print("  skin update   mean %.3f ms  (%d calls, %.1f sources on average)" % [
		(p["update_us"] - _prof0["update_us"]) / 1000.0 / maxi(nu, 1), nu, float(p["sources"] - _prof0["sources"]) / maxi(nu, 1)])
	print("  skin split: jiggle %.3f, sources %.3f ms" % [(p["jig_us"] - _prof0.get("jig_us", 0)) / 1000.0 / nu, (p["src_us"] - _prof0.get("src_us", 0)) / 1000.0 / nu])
	print("  skin record   mean %.3f ms  (%d calls)" % [(p["record_us"] - _prof0["record_us"]) / 1000.0 / maxi(nr, 1), nr])
	var parts := []
	for k in fx.prof:
		parts.append("%s %.3f" % [k, fx.prof[k] / 1000.0 / _prof["frame"].size()])
	print("  redraw parts  " + ", ".join(parts) + " ms (mean)")
	for k in ["redraw", "cpu", "gpu", "frame", "prims"]:
		var xs: Array = _prof[k].duplicate()
		xs.sort()
		var mean := 0.0
		for x in xs:
			mean += float(x)
		mean /= xs.size()
		print("  %-12s  mean %9.3f   p50 %9.3f   p95 %9.3f   max %9.3f%s" % [k, mean, float(xs[xs.size() / 2]),
			float(xs[int(xs.size() * 0.95)]), float(xs[-1]), "" if k == "prims" else " ms"])
	get_tree().quit()


func _save_wounds() -> void:
	if save_path == "":
		return
	if fx.wounds.save(save_path) == OK:
		print("wounds saved to ", save_path)
	else:
		push_warning("couldn't save wounds to %s" % save_path)


func _restart() -> void:
	fx.reset()
	next_hit = 0
	next_body = 0
	_acc = 0.0
	_drag = {}
	_jolts = JOLTS.duplicate(true)


# ---------------------------------------------------------------------- scene

func _set_cam(name_: String) -> void:
	if not CAMS.has(name_):
		name_ = "front"
	cam_name = name_
	var c: Array = CAMS[name_]
	# the wrestler faces +x; the camera sits out in front, turned `yaw` toward the wrestler's left
	cam_aim = _head_center() + c[0]
	cam_yaw = deg_to_rad(c[2])
	cam_pitch = 0.03
	cam_dist = c[1]
	cam.fov = c[3]
	_update_camera()


func _update_camera() -> void:
	var dir := Vector3(cos(cam_pitch) * cos(cam_yaw), sin(cam_pitch), -cos(cam_pitch) * sin(cam_yaw))
	cam.position = cam_aim + dir * cam_dist
	cam.look_at(cam_aim, Vector3.UP)


func _build_environment() -> void:
	var env := WorldEnvironment.new()
	env.environment = Style.environment()
	add_child(env)
	add_child(Style.sun(-40.0, 60.0))
	cam = Camera3D.new()
	add_child(cam)
	var paper := CanvasLayer.new()
	paper.layer = 0
	var grain := ColorRect.new()
	grain.set_anchors_preset(Control.PRESET_FULL_RECT)
	grain.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var gm := ShaderMaterial.new()
	gm.shader = load("res://paper.gdshader")
	grain.material = gm
	paper.add_child(grain)
	add_child(paper)


func _build_ui() -> void:
	var ui := CanvasLayer.new()
	ui.layer = 1
	caption = Style.label("", 16, Style.INK)
	caption.position = Vector2(18, 14)
	ui.add_child(caption)
	var help := Style.label("click the body to hit (shift: hard)  ·  G + drag to grab  ·  J jolt  ·  right-drag orbit  ·  wheel zoom  ·  arrows tilt (0 level)  ·  R restart  ·  space pause  ·  [ ] speed  ·  1 2 3 4 camera  ·  P portrait  ·  S save wounds", 13, Style.INK_SOFT, 600)
	help.position = Vector2(18, 40)
	ui.add_child(help)
	portrait_tex = TextureRect.new()
	portrait_tex.texture = portrait.get_texture()
	portrait_tex.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	portrait_tex.anchor_left = 1.0
	portrait_tex.anchor_right = 1.0
	portrait_tex.offset_left = -PORTRAIT_PX.x - 18.0
	portrait_tex.offset_right = -18.0
	portrait_tex.offset_top = 18.0
	portrait_tex.offset_bottom = 18.0 + PORTRAIT_PX.y
	portrait_tex.mouse_filter = Control.MOUSE_FILTER_IGNORE
	ui.add_child(portrait_tex)
	add_child(ui)
	if shot != "":
		help.visible = false


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseMotion and (event.button_mask & (MOUSE_BUTTON_MASK_RIGHT | MOUSE_BUTTON_MASK_MIDDLE)):
		cam_yaw -= event.relative.x * 0.01
		cam_pitch = clampf(cam_pitch + event.relative.y * 0.01, -1.3, 1.3)
		_update_camera()
	elif event is InputEventMouseButton and event.pressed and event.button_index in [MOUSE_BUTTON_WHEEL_UP, MOUSE_BUTTON_WHEEL_DOWN]:
		cam_dist = clampf(cam_dist * (0.9 if event.button_index == MOUSE_BUTTON_WHEEL_UP else 1.1), 0.3, 6.0)
		_update_camera()
	elif event is InputEventMouseButton and event.button_index == MOUSE_BUTTON_LEFT and not event.pressed:
		_drag = {}                # let go: it springs back
	elif event is InputEventMouseMotion and not _drag.is_empty():
		# the hand follows the mouse in the plane through the grab facing the camera
		var o := cam.project_ray_origin(event.position)
		var dm := cam.project_ray_normal(event.position)
		var n := -cam.global_basis.z
		var den := dm.dot(n)
		if absf(den) > 1e-4:
			_drag["hand"] = o + dm * ((_drag_plane_d - o.dot(n)) / den)
	elif event is InputEventMouseButton and event.pressed and event.button_index == MOUSE_BUTTON_LEFT:
		var d := cam.project_ray_normal(event.position)
		var at := _pick(cam.project_ray_origin(event.position), d)
		if not at.is_empty() and Input.is_key_pressed(KEY_G):
			var part := Wounds.part_of(str(at[0]))
			_drag = {"part": part, "kind": str(at[0]), "local": (w.parts[part] as Node3D).global_transform.affine_inverse() * (at[1] as Vector3),
				"hand": at[1]}
			_drag_plane_d = (at[1] as Vector3).dot(-cam.global_basis.z)
		elif not at.is_empty():
			fx.hit({"part": at[0], "point": at[1], "dir": d, "strength": 1.0 if event.shift_pressed else 0.6})
	elif event is InputEventKey and event.pressed:
		match event.keycode:
			KEY_R:
				_restart()
			KEY_SPACE:
				paused = not paused
			KEY_1:
				_set_cam("front")
			KEY_2:
				_set_cam("face")
			KEY_0:
				tilt = Vector2.ZERO
				_apply_tilt()
			KEY_3:
				_set_cam("three_quarter")
			KEY_4:
				_set_cam("side")
			KEY_P:
				portrait_tex.visible = not portrait_tex.visible
			KEY_S:
				_save_wounds()
			KEY_J:
				_jolts.append([fx.t + DT, 0.12 * (1.0 if randf() < 0.5 else -1.0)])
			KEY_BRACKETLEFT:
				time_scale = maxf(time_scale / 2.0, 1.0 / 32.0)
			KEY_BRACKETRIGHT:
				time_scale = minf(time_scale * 2.0, 4.0)
