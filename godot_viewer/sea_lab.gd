extends "res://venues/venue.gd"
## The sea lab: Tide Hall's sea (venues/parts/calm_sea.gd) on its own round
## one square pillar, under Tide Hall's sky and light, for tuning the water's
## surface and the underwater look side by side with nothing else in the way.
## The root is a bare venue (venue.gd, stable `oceaneers`), so the sea, sky and
## underwater pass are exactly the venue's parts; the sea's clock is real time.
##
##   godot --path godot_viewer res://sea_lab.tscn -- [--sea-set=k=v;...] [--under-set=k=v;...]
##
## Stills: `-- --shot=F:\abs\out.png [--at=S]` saves the frame at S s and quits.
## Camera: `--yaw=RAD --pitch=RAD --dist=M --look=X,Y,Z` (pitch < 0 looks down;
## under the water with pitch > 0 and a look point below 0).
##
## Controls: left / right drag orbit | middle drag pan | wheel zoom |
## space pause | [ ] slower / faster | U dive / surface | R reset the camera

var cam: Camera3D
var cam_yaw := 0.6
var cam_pitch := -0.35
var cam_dist := 9.0
var cam_look := Vector3(0, 0.5, 0)
var t := 0.0
var time_scale := 1.0
var paused := false
var shot := ""
var shot_at := 4.0
var _shot_wait := 0.6
var _home := []


func _ready() -> void:
	super()
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--shot="):
			shot = arg.substr(7)
		elif arg.begins_with("--at="):
			shot_at = float(arg.substr(5))
		elif arg.begins_with("--yaw="):
			cam_yaw = float(arg.substr(6))
		elif arg.begins_with("--pitch="):
			cam_pitch = clampf(float(arg.substr(8)), -1.5, 1.5)
		elif arg.begins_with("--dist="):
			cam_dist = float(arg.substr(7))
		elif arg.begins_with("--look="):
			var p := arg.substr(7).split(",")
			if p.size() == 3:
				cam_look = Vector3(float(p[0]), float(p[1]), float(p[2]))
	_home = [cam_yaw, cam_pitch, cam_dist, cam_look]
	var we := WorldEnvironment.new()
	we.environment = environment()
	add_child(we)
	key_light()
	cam = Camera3D.new()
	cam.fov = 50.0
	cam.near = 0.05
	cam.far = 4000.0
	add_child(cam)
	cam.current = true
	if shot != "":
		t = shot_at
	_update_camera()


func _update_camera() -> void:
	var off := Vector3(cos(cam_pitch) * sin(cam_yaw), -sin(cam_pitch), cos(cam_pitch) * cos(cam_yaw)) * cam_dist
	cam.position = cam_look + off
	cam.look_at(cam_look, Vector3.UP)


func _process(delta: float) -> void:
	if shot != "":
		update(t)
		_shot_wait -= delta
		if _shot_wait <= 0.0:
			get_viewport().get_texture().get_image().save_png(shot)
			print("saved ", shot)
			get_tree().quit()
		return
	if not paused:
		t += delta * time_scale
	update(t)


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseMotion and (event.button_mask & (MOUSE_BUTTON_MASK_LEFT | MOUSE_BUTTON_MASK_RIGHT)):
		cam_yaw -= event.relative.x * 0.01
		cam_pitch = clampf(cam_pitch - event.relative.y * 0.01, -1.5, 1.5)
		_update_camera()
	elif event is InputEventMouseMotion and (event.button_mask & MOUSE_BUTTON_MASK_MIDDLE):
		var b := cam.global_transform.basis
		cam_look += (-b.x * event.relative.x + b.y * event.relative.y) * cam_dist * 0.002
		_update_camera()
	elif event is InputEventMouseButton and event.pressed:
		if event.button_index in [MOUSE_BUTTON_WHEEL_UP, MOUSE_BUTTON_WHEEL_DOWN]:
			cam_dist = clampf(cam_dist * (0.9 if event.button_index == MOUSE_BUTTON_WHEEL_UP else 1.1), 0.5, 400.0)
			_update_camera()
	elif event is InputEventKey and event.pressed:
		match event.keycode:
			KEY_SPACE:
				paused = not paused
			KEY_BRACKETLEFT:
				time_scale = maxf(time_scale * 0.5, 1.0 / 16.0)
			KEY_BRACKETRIGHT:
				time_scale = minf(time_scale * 2.0, 8.0)
			KEY_U:
				cam_look.y = -2.5 if cam_look.y >= 0.0 else 0.5
				cam_pitch = 0.6 if cam_look.y < 0.0 else -0.35
				_update_camera()
			KEY_R:
				cam_yaw = _home[0]
				cam_pitch = _home[1]
				cam_dist = _home[2]
				cam_look = _home[3]
				_update_camera()
