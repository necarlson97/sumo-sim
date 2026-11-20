extends Node3D
## The spectator clip bake (spectator_clips.gd): records every clip (each
## seat x action x variant) from the spring body, writes spectator_clips.json
## (the crowd reads it), and plays them all on a loop, seats in rows, each
## action's variants side by side, through the same skinned mesh + AnimationPlayer
## path the crowd uses, so what is seen here is what the crowd does.
##
## Records only when the file is missing, or with --rebake (after changing a
## pose in the pose library's Spectators tab, or the clips' VARIANTS):
##   -- [--rebake] [--from=arms] [--shot=F:\abs\out.png --at=S] [--yaw= --pitch= --dist=]
## `--from=pray` plays every clip from that arm pose of its seat instead of the
## neutral one (the blend the crowd does for a spectator sitting that way).
## Space pause, R restart, drag orbit, wheel zoom.

const Style = preload("res://style.gd")
const Spectator = preload("res://spectator.gd")
const SpectatorPoses = preload("res://spectator_poses.gd")
const Clips = preload("res://spectator_clips.gd")
const Instances = preload("res://spectator_instances.gd")

const GAP := Vector2(0.95, 2.4)     # m between figures, between seat rows
const PAUSE := 0.6                  # s still between loops

var cam: Camera3D
var cam_yaw := 0.0
var cam_pitch := -0.55
var cam_dist := 12.5
var target := Vector3.ZERO
var paused := false
var t := 0.0
var shot := {}
var from_arms := "neutral"
var _inst: Node3D
var _period := 1.0
var _drag := false


func _ready() -> void:
	get_tree().root.theme = Style.theme()
	var rebake := false
	for arg in OS.get_cmdline_user_args():
		if arg == "--rebake":
			rebake = true
		elif arg.begins_with("--from="):
			from_arms = arg.substr(7)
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
	if rebake or Clips.load_all().is_empty():
		var t0 := Time.get_ticks_msec()
		var clips := Clips.record_all()
		Clips.save(clips)
		print("spectator clips: recorded %d in %d ms -> %s" % [clips.size(), Time.get_ticks_msec() - t0,
			ProjectSettings.globalize_path(Clips.CLIPS_PATH)])
	_build_environment()
	_build_actors()
	_place_camera()


func _build_environment() -> void:
	var env := WorldEnvironment.new()
	env.environment = Style.environment()
	add_child(env)
	add_child(Style.sun())
	cam = Camera3D.new()
	cam.fov = 40.0
	add_child(cam)


func _build_actors() -> void:
	var by_seat := SpectatorPoses.by_seat()
	var seats: Array = by_seat.keys()
	var cols := Clips.ACTIONS.size() * Clips.VARIANTS.size()
	var longest := 0.0
	var people: Array = []
	for r in seats.size():
		var seat: String = seats[r]
		var base: String = by_seat[seat].get(from_arms, by_seat[seat]["neutral"])
		var col := 0
		for action in Clips.ACTIONS:
			for c in Clips.variants(seat, action):
				var at := Vector3((col - (cols - 1) * 0.5) * GAP.x + (col / Clips.VARIANTS.size()) * 0.4, 0, -r * GAP.y)
				var cushion := MeshInstance3D.new()
				cushion.mesh = Style.rounded_box(Vector3(0.28, 0.035, 0.28), 0.03)
				cushion.material_override = Style.toon(Color("c4bccd"), 0.004)
				cushion.position = at - Vector3(0, 0.035, 0)
				add_child(cushion)
				people.append({"base": Transform3D(Basis(), at), "seat": seat, "row": Clips.row(c, base), "start": 0.0,
					"robe": Color(Spectator.ROBES[col % Spectator.ROBES.size()]), "skin": Color("e3dbde")})
				var label := Label3D.new()
				label.text = "%s %s %d" % [seat, action, int(c["variant"])]
				label.font_size = 28
				label.pixel_size = 0.0018
				label.modulate = Style.INK
				label.outline_size = 0
				label.position = at + Vector3(0, -0.12, 0.35)
				add_child(label)
				longest = maxf(longest, float(c["len"]))
				col += 1
	_inst = Instances.new()
	add_child(_inst)
	_inst.setup(people)
	_period = longest + PAUSE
	target = Vector3(0, 0.5, -(seats.size() - 1) * GAP.y * 0.5)


func _process(delta: float) -> void:
	if not paused:
		t += delta
	var tau := fmod(t, _period)
	if shot.has("at"):
		tau = float(shot["at"])
	_inst.set_time(tau)
	if shot.has("path") and t > 0.5:
		await RenderingServer.frame_post_draw
		get_viewport().get_texture().get_image().save_png(shot["path"])
		shot.erase("path")
		get_tree().quit()


func _place_camera() -> void:
	var dir := Vector3(sin(cam_yaw) * cos(cam_pitch), -sin(cam_pitch), cos(cam_yaw) * cos(cam_pitch))
	cam.position = target + dir * cam_dist
	cam.look_at(target)


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey and event.pressed and not event.echo:
		if event.keycode == KEY_SPACE:
			paused = not paused
		elif event.keycode == KEY_R:
			t = 0.0
	elif event is InputEventMouseButton:
		if event.button_index == MOUSE_BUTTON_LEFT:
			_drag = event.pressed
		elif event.button_index == MOUSE_BUTTON_WHEEL_UP and event.pressed:
			cam_dist = maxf(2.0, cam_dist * 0.9)
			_place_camera()
		elif event.button_index == MOUSE_BUTTON_WHEEL_DOWN and event.pressed:
			cam_dist *= 1.1
			_place_camera()
	elif event is InputEventMouseMotion and _drag:
		cam_yaw -= event.relative.x * 0.008
		cam_pitch = clampf(cam_pitch - event.relative.y * 0.008, -1.4, 0.3)
		_place_camera()
