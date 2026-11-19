extends Node3D
## The dust lab: the dohyo's clay dust (dust.gd) on its own, for tuning the look.
## A scripted run of ground impacts (a ball dropping onto the clay, weakest to
## hardest) and foot slides (a sole dragged over it, a light shuffle to a hard
## plow) and two bout-ending touches (the win ring in the winner's colour: a
## soft one, no dust; a hard one with it), looping.
##
##   godot --path godot_viewer res://dust_lab.tscn -- [--only=impact|slide|win]
##
## Stills: `-- --shot=/abs/out.png [--at=S]` saves the frame at S seconds and
## quits. Camera: `--yaw=RAD --pitch=RAD --dist=M --look=X,Y,Z`.
## `--slow=K` runs the clock at K (also [ ]). `--clay-mix=K` mixes every dust colour K
## of the way toward the dohyo's clay (dust.gd clay_mix).
##
## Controls: click the clay for an impact there (1-5 pick its force, shift:
## hardest; W makes clicks win touches) | right-drag orbit | wheel zoom | R restart | space pause |
## [ ] slower / faster | , . step back / on (paused)

const Style = preload("res://style.gd")
const Dust = preload("res://dust.gd")

## Impacts: [t, x, z, smacking force N]
const IMPACTS := [
	[0.5, -0.9, -0.2, 2500.0],
	[1.3, -0.3, -0.2, 4500.0],
	[2.1, 0.3, -0.2, 8500.0],     # rings from 8000
	[2.9, 0.9, -0.2, 12000.0],
]
## Slides: [t0, t1, from x,z, to x,z, load (body weights)]; eased in and out
const SLIDES := [
	[3.8, 4.3, Vector2(-1.0, 0.6), Vector2(-0.8, 0.6), 0.4],    # a light shuffle
	[4.6, 5.1, Vector2(-0.3, 0.6), Vector2(0.15, 0.6), 0.7],
	[5.4, 5.9, Vector2(0.4, 0.6), Vector2(1.1, 0.6), 1.1],      # a hard plow
]
## Win touches: [t, x, z, smacking force N, the winner's colour]
const WINS := [
	[6.6, -0.5, 0.0, 600.0, Color("4f86e0")],      # a soft step out: the ring alone
	[7.6, 0.5, 0.0, 9000.0, Color("e8604a")],      # thrown down hard: dust too
]
const LOOP := 9.0
const CLICK_FORCES := [2500.0, 4500.0, 6500.0, 8500.0, 12000.0]
const BALL_R := 0.08
const SOLE_HALF := Vector3(0.13, 0.03, 0.055)
const SAMPLE_DT := 1.0 / 60.0

var dust
var cam: Camera3D
var cam_aim := Vector3(0.0, 0.0, 0.2)
var cam_yaw := -1.45
var cam_pitch := 0.5
var cam_dist := 2.6
var caption: Label
var t := 0.0
var paused := false
var time_scale := 1.0
var only := ""
var shot := ""
var shot_at := 3.1
var click_force := 6500.0
var click_win := false
var _shot_wait := 0.6
var _balls: Array = []       # [t, at, mesh]
var _feet: Array = []        # [slide row, mesh]


func _ready() -> void:
	get_tree().root.theme = Style.theme()
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--only="):
			only = arg.substr(7)
		elif arg.begins_with("--shot="):
			shot = arg.substr(7)
		elif arg.begins_with("--at="):
			shot_at = float(arg.substr(5))
		elif arg.begins_with("--clay-mix="):
			Dust.clay_mix = float(arg.substr(11))
		elif arg.begins_with("--slow="):
			time_scale = float(arg.substr(7))
		elif arg.begins_with("--yaw="):
			cam_yaw = float(arg.substr(6))
		elif arg.begins_with("--pitch="):
			cam_pitch = float(arg.substr(8))
		elif arg.begins_with("--dist="):
			cam_dist = float(arg.substr(7))
		elif arg.begins_with("--look="):
			var v := arg.substr(7).split(",")
			cam_aim = Vector3(float(v[0]), float(v[1]), float(v[2]))
	var env := WorldEnvironment.new()
	env.environment = Style.environment()
	add_child(env)
	var sun := Style.sun(-40.0, 60.0)
	add_child(sun)
	var dohyo = load("res://dohyo.tscn").instantiate()
	add_child(dohyo)
	dohyo.setup(2.275)
	cam = Camera3D.new()
	cam.fov = 35.0
	add_child(cam)
	_update_camera()
	dust = Dust.new()
	dust.sun_dir = sun.transform.basis.z
	add_child(dust)
	_build_ui()
	_restart()
	if shot != "":
		paused = true
		caption.visible = false
		t = shot_at
	_show()


func _restart() -> void:
	t = 0.0
	dust.clear()
	for b in _balls:
		(b[2] as Node).queue_free()
	for f in _feet:
		(f[1] as Node).queue_free()
	_balls.clear()
	_feet.clear()
	if only in ["", "impact"]:
		for row in IMPACTS:
			_impact(row[0], Vector3(row[1], 0.0, row[2]), row[3])
	if only in ["", "slide"]:
		for row in SLIDES:
			_slide(row)
	if only in ["", "win"]:
		for row in WINS:
			_impact(row[0], Vector3(row[1], 0.0, row[2]), row[3], row[4])


## A ball dropping onto the clay; with `win` (the winner's colour), a bout-ending touch.
func _impact(at_t: float, at: Vector3, smack: float, win = null) -> void:
	if win is Color:
		dust.win(at_t, at, win, smack)
	else:
		dust.impact(at_t, at, smack)
	var mi := MeshInstance3D.new()
	var sm := SphereMesh.new()
	sm.radius = BALL_R
	sm.height = 2.0 * BALL_R
	mi.mesh = sm
	mi.material_override = Style.toon(Style.CORAL)
	add_child(mi)
	_balls.append([at_t, at, mi])


func _slide(row: Array) -> void:
	var samples := []
	var t0: float = row[0]
	var t1: float = row[1]
	var n := ceili((t1 - t0) / SAMPLE_DT)
	for i in n + 1:
		var tt := t0 + i * SAMPLE_DT
		var p := _foot_at(row, tt)
		var v := (_foot_at(row, tt + 0.005) - _foot_at(row, tt - 0.005)) / 0.01
		var fwd := v.normalized() if v.length() > 1e-6 else Vector3.RIGHT
		samples.append([tt, p + fwd * SOLE_HALF.x, v, row[4]])
	dust.slide(samples)
	var mi := MeshInstance3D.new()
	mi.mesh = Style.rounded_box(SOLE_HALF, Style.FOOT_ROUND * SOLE_HALF.y)
	mi.material_override = Style.toon(Style.PEACH)
	add_child(mi)
	_feet.append([row, mi])


## The sole's centre on the clay: eased from `from` to `to` over t0..t1.
func _foot_at(row: Array, tt: float) -> Vector3:
	var k := smoothstep(float(row[0]), float(row[1]), tt)
	var p: Vector2 = (row[2] as Vector2).lerp(row[3], k)
	return Vector3(p.x, 0.0, p.y)


func _show() -> void:
	dust.update(t)
	for b in _balls:
		var mi: MeshInstance3D = b[2]
		var u: float = t - float(b[0])
		mi.visible = u > -0.35 and u < 0.25
		var h := BALL_R + (-u * 4.0 if u < 0.0 else u * 0.6)
		mi.position = (b[1] as Vector3) + Vector3.UP * h
	for f in _feet:
		var row: Array = f[0]
		var mi: MeshInstance3D = f[1]
		mi.visible = t > float(row[0]) - 0.4 and t < float(row[1]) + 0.5
		var d: Vector2 = (row[3] as Vector2) - (row[2] as Vector2)
		mi.transform = Transform3D(Basis(Vector3.UP, -atan2(d.y, d.x)), _foot_at(row, t) + Vector3.UP * SOLE_HALF.y)


func _process(delta: float) -> void:
	if not paused:
		t += delta * time_scale
		if t > LOOP:
			_restart()
	_show()
	if caption.visible:
		caption.text = "t %.2f s  ×%.2f   click %s %d N%s" % [t, time_scale, "win" if click_win else "force", roundi(click_force), "   (paused)" if paused else ""]
	if shot != "":
		_shot_wait -= delta
		if _shot_wait <= 0.0:
			get_viewport().get_texture().get_image().save_png(shot)
			get_tree().quit()


func _build_ui() -> void:
	var ui := CanvasLayer.new()
	ui.layer = 1
	caption = Style.label("", 16, Style.INK)
	caption.position = Vector2(18, 14)
	ui.add_child(caption)
	var help := Style.label("click the clay for an impact (1-5 force, shift: hardest, W: win touch)  ·  right-drag orbit  ·  wheel zoom  ·  R restart  ·  space pause  ·  [ ] speed  ·  , . step", 13, Style.INK_SOFT, 600)
	help.position = Vector2(18, 40)
	ui.add_child(help)
	add_child(ui)
	if shot != "":
		help.visible = false


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseMotion and (event.button_mask & (MOUSE_BUTTON_MASK_RIGHT | MOUSE_BUTTON_MASK_MIDDLE)):
		cam_yaw -= event.relative.x * 0.01
		cam_pitch = clampf(cam_pitch + event.relative.y * 0.01, 0.02, 1.5)
		_update_camera()
	elif event is InputEventMouseButton and event.pressed:
		if event.button_index in [MOUSE_BUTTON_WHEEL_UP, MOUSE_BUTTON_WHEEL_DOWN]:
			cam_dist = clampf(cam_dist * (0.9 if event.button_index == MOUSE_BUTTON_WHEEL_UP else 1.1), 0.3, 12.0)
			_update_camera()
		elif event.button_index == MOUSE_BUTTON_LEFT:
			var o := cam.project_ray_origin(event.position)
			var d := cam.project_ray_normal(event.position)
			if d.y < -1e-4:
				var at := o + d * (-o.y / d.y)
				_impact(t + 0.35, at, CLICK_FORCES[-1] if event.shift_pressed else click_force,
					WINS[1][4] if click_win else null)
	elif event is InputEventKey and event.pressed:
		match event.keycode:
			KEY_R:
				_restart()
			KEY_SPACE:
				paused = not paused
			KEY_BRACKETLEFT:
				time_scale = maxf(time_scale * 0.5, 1.0 / 32.0)
			KEY_BRACKETRIGHT:
				time_scale = minf(time_scale * 2.0, 4.0)
			KEY_COMMA:
				t = maxf(t - 1.0 / 60.0, 0.0)
			KEY_PERIOD:
				t += 1.0 / 60.0
			KEY_W:
				click_win = not click_win
			KEY_1, KEY_2, KEY_3, KEY_4, KEY_5:
				click_force = CLICK_FORCES[event.keycode - KEY_1]


func _update_camera() -> void:
	var dir := Vector3(cos(cam_pitch) * cos(cam_yaw), sin(cam_pitch), -cos(cam_pitch) * sin(cam_yaw))
	cam.position = cam_aim + dir * cam_dist
	cam.look_at(cam_aim, Vector3.UP)
