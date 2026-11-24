extends Node3D
## The walk lab: wrestlers of every size walked by the programmatic step cycle
## (sumo/gait.py) with no policy, live from scripts/walk_lab.py --serve.
##
##   godot --path godot_viewer res://walk_lab.tscn -- [--grid=1|3|5] [--port=8765]
##
## Steer them all at once: WASD / arrow keys / the left stick of a gamepad give
## the forward-back and left-right command (in each wrestler's own heading), and
## Q / E / the right stick turn them. Hold F (or the right trigger) to run: a forward
## command is taken past +1 toward GaitParams.c_top (sumo/gait.py, docs/locomotion.md), the
## gait's jog (the panel's JOG section) coming in by speed; the panel's run slider holds part
## of it without a key. Ghosts (G toggles, --ghosts=0 starts them off): where the gait is
## sending each foot (flat discs) and hand (balls) right now.
## The grid runs over height (rows, shortest at the back) and weight (columns,
## lightest on the left) at the population's min / quarter / median / quarter /
## max points (5x5), or min / median / max (3x3), or just the median (1).
##
## The panel on the right edits the cycle and switches the balance helpers live.
## On the ground under each wrestler: the commanded velocity (coral) and what
## they actually do (ink). Over their heads: speed along the command / asked,
## and falls so far (a fallen wrestler gets back up after 1.5 s).
##
## If nothing is listening on the port, the scene starts the server itself
## (the repo's .venv python) and stops it on exit.
##
## Still: `-- --shot=/abs/out.png [--at=S] [--cmd=F,L[,T]] [--grid=N] [--height=H]`
## walks with command F,L,T (T = turn, + left) from t = 1 s and saves the frame at
## sim time S (default 5). --height (or the panel's hip height) holds the hips at
## H x standing height (sumo/posture.py), crouched below 1; --params=k=v,... sets
## gait parameters (e.g. helpers_idle=1, which a crouch needs standing still).
## --cmd=F,L,T with F past 1 asks for the jog directly; --sprint=S holds the run slider at S.

const Style = preload("res://style.gd")
const CameraCollide = preload("res://camera_collide.gd")

const PAD_R := 56.0            # command pad radius, px
const PANEL_W := 300.0
const SHOVE := 0.25            # x body weight, for 0.15 s

var port := 8765
var grid := 3
var tcp := StreamPeerTCP.new()
var rx := PackedByteArray()
var server_pid := -1
var connect_wait := 0.0
var connect_tries := 0
var status_text := "connecting…"

var walkers: Array = []        # {root, bodies, name, info, label}
var frame := {}
var setup := {}
var sim_t := 0.0
var frames_seen := 0
var fps_t := 0.0
var fps := 0.0

var cmd := Vector3.ZERO        # x = forward, y = left, z = turn (+ left)
var cruise := false
var cruise_cmd := Vector3.ZERO
var sent_cmd := Vector3(INF, INF, INF)
var send_t := 0.0
var sprint := 0.0              # what's sent: max(the slider, F / right trigger)
var sprint_hold := 0.0         # the panel's slider
var sent_sprint := -1.0
var ghosts_on := true

var cam: Camera3D
var cam_yaw := 0.55
var cam_pitch := -0.5
var cam_dist := 8.0
var cam_target := Vector3(0, 0.9, 0)
var ground: MeshInstance3D
var arrows: MeshInstance3D
var arrow_mesh := ImmediateMesh.new()

var ui: CanvasLayer
var hud_title: Label
var hud: Label
var pad: Control
var hint: Label
var panel: PanelContainer
var controls := {}             # param name -> Range / CheckBox
var _quiet := false            # suppress sends while filling the panel from the server

var shot := {}
var start_height := -1.0       # --height=: sent once the server's set up
var start_params := {}         # --params=k=v,...: gait parameters, likewise


func _ready() -> void:
	get_tree().root.theme = Style.theme()
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--grid="):
			grid = int(arg.substr(7))
		elif arg.begins_with("--port="):
			port = int(arg.substr(7))
		elif arg.begins_with("--shot="):
			shot["path"] = arg.substr(7)
		elif arg.begins_with("--at="):
			shot["at"] = float(arg.substr(5))
		elif arg.begins_with("--height="):
			start_height = float(arg.substr(9))
		elif arg.begins_with("--params="):
			for kv in arg.substr(9).split(","):
				var p := kv.split("=")
				if p.size() == 2:
					start_params[p[0]] = float(p[1])
		elif arg.begins_with("--cmd="):
			var fl := arg.substr(6).split(",")
			shot["cmd"] = Vector3(float(fl[0]), float(fl[1]), float(fl[2]) if fl.size() > 2 else 0.0)
			if fl.size() > 3:
				shot["sprint"] = float(fl[3])
		elif arg.begins_with("--ghosts="):
			ghosts_on = arg.substr(9) != "0"
		elif arg.begins_with("--sprint="):
			shot["sprint"] = float(arg.substr(9))
	if not grid in [1, 3, 5]:
		grid = 3
	_build_environment()
	_build_ui()
	tcp.connect_to_host("127.0.0.1", port)


func _notification(what: int) -> void:
	if what == NOTIFICATION_WM_CLOSE_REQUEST or what == NOTIFICATION_PREDELETE:
		_stop_server()


func _stop_server() -> void:
	if tcp.get_status() == StreamPeerTCP.STATUS_CONNECTED:
		tcp.put_data(('{"quit":true}\n').to_utf8_buffer())
	if server_pid > 0:
		OS.kill(server_pid)
		server_pid = -1


# ---------------------------------------------------------------------- server link

func _launch_server() -> void:
	var root := ProjectSettings.globalize_path("res://").path_join("..").simplify_path()
	var py := root.path_join(".venv/Scripts/python.exe")
	if not FileAccess.file_exists(py):
		py = root.path_join(".venv/bin/python")
	var args := PackedStringArray(["-u", root.path_join("scripts/walk_lab.py"), "--serve", "--once",
		"--grid", str(grid), "--port", str(port)])
	server_pid = OS.create_process(py, args)
	status_text = "starting scripts/walk_lab.py --serve …" if server_pid > 0 else "could not start %s" % py


func _poll_server(delta: float) -> void:
	tcp.poll()
	var st := tcp.get_status()
	if st == StreamPeerTCP.STATUS_CONNECTED:
		var n := tcp.get_available_bytes()
		if n > 0:
			var got := tcp.get_data(n)
			if got[0] == OK:
				rx.append_array(got[1])
		_read_lines()
		_send_cmd(delta)
		return
	if st == StreamPeerTCP.STATUS_CONNECTING:
		connect_wait += delta
		if connect_wait < 1.0:
			return
	# not connected: start the server once, then keep retrying
	connect_wait = 0.0
	connect_tries += 1
	if server_pid < 0 and connect_tries == 1:
		_launch_server()
	if connect_tries > 120:
		status_text = "no walk lab server on port %d (python scripts/walk_lab.py --serve)" % port
		return
	tcp = StreamPeerTCP.new()
	tcp.connect_to_host("127.0.0.1", port)


func _read_lines() -> void:
	var last_frame := ""
	while true:
		var i := rx.find(10)
		if i < 0:
			break
		var line := rx.slice(0, i).get_string_from_utf8()
		rx = rx.slice(i + 1)
		if line.begins_with('{"type":"setup"'):
			var data = JSON.parse_string(line)
			if data is Dictionary:
				_build_walkers(data)
		elif line.begins_with('{"type":"frame"'):
			last_frame = line        # only the newest matters
	if last_frame != "":
		var f = JSON.parse_string(last_frame)
		if f is Dictionary:
			frame = f
			frames_seen += 1
			_apply_frame()


func _send(msg: Dictionary) -> void:
	if tcp.get_status() == StreamPeerTCP.STATUS_CONNECTED:
		tcp.put_data((JSON.stringify(msg) + "\n").to_utf8_buffer())


func _send_cmd(delta: float) -> void:
	send_t -= delta
	if send_t > 0.0 and cmd.is_equal_approx(sent_cmd):
		return
	if not cmd.is_equal_approx(sent_cmd) or send_t <= 0.0:
		_send({"cmd": [cmd.x, cmd.y, cmd.z]})
		sent_cmd = cmd
		send_t = 0.5
	if not is_equal_approx(sprint, sent_sprint):
		_send({"sprint": sprint})
		sent_sprint = sprint


# ---------------------------------------------------------------------- walkers

func _build_walkers(data: Dictionary) -> void:
	for w in walkers:
		w["root"].queue_free()
		w["name"].queue_free()
		w["info"].queue_free()
		for gm in w.get("ghosts", []):
			gm.queue_free()
	walkers.clear()
	setup = data
	var list: Array = data["walkers"]
	# skin tones spread over the grid, lightest wrestler lightest
	var masses: Array = []
	for w in list:
		masses.append(float(w["mass"]))
	var lo: float = masses.min()
	var hi: float = masses.max()
	for wi in list.size():
		var w: Dictionary = list[wi]
		var t := 0.5 if hi <= lo else (float(w["mass"]) - lo) / (hi - lo)
		var skin := Style.size_skin(float(w["cell"][0]) / 4.0, t)
		var belt := Style.complement(skin)
		var root := Node3D.new()
		add_child(root)
		var bodies: Array = []
		for bname in w["bodies"]:
			var n := Node3D.new()
			n.name = bname
			root.add_child(n)
			bodies.append(n)
		var head := -1
		var pelvis := -1
		for bi in w["bodies"].size():
			var bn: String = w["bodies"][bi]
			if bn.ends_with("_head"):
				head = bi
			elif bn.ends_with("_pelvis"):
				pelvis = bi
		for g in w["geoms"]:
			var gname: String = g["name"]
			var c := belt if gname.ends_with("mawashi") else skin
			g["rgba"] = [c.r, c.g, c.b, 1.0]
			bodies[int(g["body"])].add_child(Style.geom_mesh(g))
		var name := _label3d(Style.font(900), 34)
		name.text = "%.0f cm · %.0f kg" % [float(w["height"]) * 100.0, float(w["mass"])]
		var info := _label3d(Style.font(700), 26)
		var ghosts: Array = []
		for e in 4:                     # hands l, r, feet l, r
			var gm := MeshInstance3D.new()
			if e < 2:
				var sph := SphereMesh.new()
				sph.radius = 0.05
				sph.height = 0.1
				gm.mesh = sph
			else:
				var cyl := CylinderMesh.new()
				cyl.top_radius = 0.07
				cyl.bottom_radius = 0.07
				cyl.height = 0.012
				gm.mesh = cyl
			var mat := StandardMaterial3D.new()
			mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
			mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
			mat.no_depth_test = true
			mat.albedo_color = Style.CORAL
			gm.material_override = mat
			gm.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			gm.visible = ghosts_on
			add_child(gm)
			ghosts.append(gm)
		walkers.append({"root": root, "bodies": bodies, "name": name, "info": info, "head": head,
			"pelvis": pelvis, "skin": skin, "ghosts": ghosts})
	_fill_panel(data)
	if not start_params.is_empty():
		_send({"params": start_params})
		_quiet = true
		for k in start_params:
			if controls.has(k):
				if controls[k] is CheckBox:
					controls[k].button_pressed = start_params[k] != 0.0
				else:
					controls[k].value = start_params[k]
		_quiet = false
		start_params = {}
	if start_height > 0.0:
		_send({"height": start_height})
		if controls.has("height"):
			_quiet = true
			controls["height"].value = start_height
			_quiet = false
		start_height = -1.0
	status_text = ""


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


func _apply_frame() -> void:
	sim_t = float(frame["t"])
	var list: Array = frame["walkers"]
	if list.size() != walkers.size():
		return
	arrow_mesh.clear_surfaces()
	var any := false
	for wi in list.size():
		var f: Dictionary = list[wi]
		var w: Dictionary = walkers[wi]
		var ps: Array = f["p"]
		var qs: Array = f["q"]
		for bi in w["bodies"].size():
			var q: Array = qs[bi]
			w["bodies"][bi].transform = Transform3D(Basis(Quaternion(q[0], q[1], q[2], q[3])), _v3(ps[bi]))
		var m: Dictionary = f["m"]
		if m.has("ghost"):
			var gp: Array = m["ghost"]
			var solid := float(m.get("guide", 0.0))
			for e in 4:
				var gm: MeshInstance3D = w["ghosts"][e]
				gm.visible = ghosts_on and not m["fallen"]
				gm.position = _v3(gp[e])
				gm.material_override.albedo_color = Color(Style.CORAL, 0.35 + 0.55 * solid)
		var head := _v3(ps[w["head"]])
		w["name"].position = head + Vector3(0, 0.40, 0)
		w["info"].position = head + Vector3(0, 0.27, 0)
		var vc: Array = m["v_cmd"]
		var v: Array = m["v"]
		var asked := Vector2(vc[0], vc[1]).length()
		var along := 0.0
		if asked > 1e-3:
			along = Vector2(v[0], v[1]).dot(Vector2(vc[0], vc[1])) / (asked * asked)
		var txt := ""
		var turn_asked := float(m.get("turn_cmd", 0.0))
		if m["fallen"]:
			txt = "down"
		elif asked > 1e-3:
			txt = "%d%% of %.2f m/s" % [roundi(along * 100.0), asked]
		elif absf(turn_asked) > 1e-3:
			txt = "turn %d%% of %.0f°/s" % [roundi(100.0 * float(m["turn"]) / turn_asked), rad_to_deg(absf(turn_asked))]
		else:
			txt = "drift %.2f m/s" % Vector2(v[0], v[1]).length()
		txt += "  ·  tilt %.0f°" % float(m["tilt"])
		if int(m["falls"]) > 0:
			txt += "  ·  falls %d" % int(m["falls"])
		w["info"].text = txt
		w["info"].modulate = Style.CORAL.darkened(0.2) if m["fallen"] else Style.INK_SOFT
		# ground arrows from under the hips
		var base := _v3(ps[w["pelvis"]])
		base.y = 0.012
		any = _arrow(base, _v3(m["cmd_w"]), Style.CORAL, 0.06) or any
		any = _arrow(base + Vector3(0, 0.002, 0), _v3(m["vel_w"]), Style.INK, 0.035) or any
	if not any:
		arrow_mesh.clear_surfaces()


## A flat arrow on the ground, `v` m/s long (x 1 s), from `at`.
func _arrow(at: Vector3, v: Vector3, color: Color, half_w: float) -> bool:
	v.y = 0.0
	var l := v.length()
	if l < 0.03:
		return false
	var d := v / l
	var side := Vector3(-d.z, 0, d.x)
	var tip := at + v
	var neck := tip - d * minf(0.12, l * 0.5)
	arrow_mesh.surface_begin(Mesh.PRIMITIVE_TRIANGLES)
	arrow_mesh.surface_set_color(color)
	for p in [at + side * half_w, neck + side * half_w, neck - side * half_w,
			at + side * half_w, neck - side * half_w, at - side * half_w,
			neck + side * half_w * 2.6, tip, neck - side * half_w * 2.6]:
		arrow_mesh.surface_add_vertex(p)
	arrow_mesh.surface_end()
	return true


# ---------------------------------------------------------------------- per frame

func _process(delta: float) -> void:
	_poll_server(delta)
	_read_command()
	fps_t += delta
	if fps_t >= 1.0:
		fps = frames_seen / fps_t
		frames_seen = 0
		fps_t = 0.0
	_update_hud()
	_follow(delta)
	pad.queue_redraw()
	if shot.has("path"):
		_take_shot()


func _read_command() -> void:
	if shot.has("cmd"):
		cmd = shot["cmd"] if sim_t >= 1.0 else Vector3.ZERO
		sprint = float(shot.get("sprint", 0.0)) if sim_t >= 1.0 else 0.0
		return
	var trig := Input.get_joy_axis(0, JOY_AXIS_TRIGGER_RIGHT)
	sprint = maxf(sprint_hold, 1.0 if Input.is_key_pressed(KEY_F) else (trig if trig > 0.1 else 0.0))
	var k := Vector2.ZERO
	var kt := 0.0
	if not Input.is_key_pressed(KEY_SHIFT):
		if Input.is_key_pressed(KEY_Q):
			kt += 1.0
		if Input.is_key_pressed(KEY_E):
			kt -= 1.0
		if Input.is_key_pressed(KEY_W) or Input.is_key_pressed(KEY_UP):
			k.x += 1.0
		if Input.is_key_pressed(KEY_S) or Input.is_key_pressed(KEY_DOWN):
			k.x -= 1.0
		if Input.is_key_pressed(KEY_A) or Input.is_key_pressed(KEY_LEFT):
			k.y += 1.0
		if Input.is_key_pressed(KEY_D) or Input.is_key_pressed(KEY_RIGHT):
			k.y -= 1.0
		if Input.is_key_pressed(KEY_CTRL):      # walk at half speed
			k *= 0.5
			kt *= 0.5
	var stick := Vector2(-Input.get_joy_axis(0, JOY_AXIS_LEFT_Y), -Input.get_joy_axis(0, JOY_AXIS_LEFT_X))
	if stick.length() < 0.15:
		stick = Vector2.ZERO
	var turn_stick := -Input.get_joy_axis(0, JOY_AXIS_RIGHT_X)
	if absf(turn_stick) < 0.15:
		turn_stick = 0.0
	var keys := k != Vector2.ZERO or kt != 0.0
	var mv := k.limit_length(1.0) if keys else stick
	var c := Vector3(mv.x, mv.y, kt if keys else turn_stick)
	if cruise:
		if c != Vector3.ZERO:
			cruise_cmd = c
		cmd = cruise_cmd
	else:
		cmd = c


func _follow(delta: float) -> void:
	if not frame.has("walkers") or walkers.is_empty():
		_update_camera()
		return
	var sum := Vector3.ZERO
	var n := 0
	for wi in walkers.size():
		var f: Dictionary = frame["walkers"][wi]
		if f["m"]["fallen"]:
			continue
		sum += _v3(f["p"][walkers[wi]["pelvis"]])
		n += 1
	if n > 0:
		var c := sum / n
		c.y = 0.85
		cam_target = cam_target.lerp(c, minf(1.0, delta * 3.0))
	ground.position = Vector3(snappedf(cam_target.x, 1.0), 0.0, snappedf(cam_target.z, 1.0))
	ground.material_override.set_shader_parameter("centre", Vector2(cam_target.x, cam_target.z))
	_update_camera()


func _update_camera() -> void:
	var off := Vector3(cos(cam_pitch) * sin(cam_yaw), -sin(cam_pitch), cos(cam_pitch) * cos(cam_yaw)) * cam_dist
	# collide and slide: stop against the ground / dohyo and slide along it
	cam.position = CameraCollide.place(cam.get_world_3d(), cam_target, cam_target + off)
	cam.look_at(cam_target, Vector3.UP)
	# keep the walkers clear of the panel on the right
	cam.h_offset = cam_dist * 0.12 if panel and panel.visible else 0.0
	# labels keep roughly their on-screen size as the camera pulls back
	var px := 0.004 * clampf(cam_dist / 14.0, 0.5, 1.6)
	for w in walkers:
		w["name"].pixel_size = px
		w["info"].pixel_size = px


func _update_hud() -> void:
	var up := 0
	var falls := 0
	var ratio := 0.0
	var nr := 0
	var h_asked := 1.0
	var h_held := 0.0
	var sp_now := 0.0
	var run_now := 0.0
	var v_mean := 0.0
	if frame.has("walkers"):
		for f in frame["walkers"]:
			var m: Dictionary = f["m"]
			falls += int(m["falls"])
			h_asked = float(m.get("height_cmd", 1.0))
			sp_now = float(m.get("sprint", 0.0))
			if m["fallen"]:
				continue
			up += 1
			h_held += float(m.get("height", 1.0))
			run_now += float(m.get("run", 0.0))
			var vv: Array = m["v"]
			v_mean += Vector2(vv[0], vv[1]).length()
			var vc: Array = m["v_cmd"]
			var a := Vector2(vc[0], vc[1])
			if a.length() > 1e-3:
				var v: Array = m["v"]
				ratio += Vector2(v[0], v[1]).dot(a) / a.length_squared()
				nr += 1
	if up > 0:
		run_now /= up
		v_mean /= up
	hud_title.text = "WALK LAB  ·  %d×%d" % [grid, grid] if grid > 1 else "WALK LAB  ·  median"
	var lines := "t %.1f s  ·  %.0f frames/s  ·  up %d/%d  ·  falls %d" % [sim_t, fps, up, walkers.size(), falls]
	if nr > 0:
		lines += "  ·  mean speed %d%% of asked" % roundi(100.0 * ratio / nr)
	lines += "\ncommand  fwd %+.2f  left %+.2f  turn %+.2f%s" % [cmd.x, cmd.y, cmd.z, "  (cruise)" if cruise else ""]
	if sprint > 0.0 or sp_now > 0.0:
		lines += "\nrun  held %.2f  now %.2f  ·  jog share %.2f  ·  mean speed %.2f m/s" % [sprint, sp_now, run_now, v_mean]
	if absf(h_asked - 1.0) > 1e-3 and up > 0:
		lines += "\nhips  asked %.2f  held %.2f  × standing" % [h_asked, h_held / up]
	if status_text != "":
		lines += "\n" + status_text
	hud.text = lines


func _take_shot() -> void:
	var at: float = shot.get("at", 5.0)
	if sim_t < at or walkers.is_empty():
		return
	get_viewport().get_texture().get_image().save_png(shot["path"])
	shot.erase("path")
	_stop_server()
	get_tree().quit()


# ---------------------------------------------------------------------- input

func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseMotion and (event.button_mask & MOUSE_BUTTON_MASK_LEFT):
		cam_yaw -= event.relative.x * 0.01
		cam_pitch = clampf(cam_pitch - event.relative.y * 0.01, -1.4, -0.05)
	elif event is InputEventMouseButton and event.pressed:
		if event.button_index == MOUSE_BUTTON_WHEEL_UP:
			cam_dist = maxf(2.0, cam_dist * 0.9)
		elif event.button_index == MOUSE_BUTTON_WHEEL_DOWN:
			cam_dist = minf(30.0, cam_dist * 1.1)
	elif event is InputEventKey and event.pressed and not event.echo:
		if event.shift_pressed and event.keycode in [KEY_W, KEY_S, KEY_A, KEY_D, KEY_UP, KEY_DOWN, KEY_LEFT, KEY_RIGHT]:
			var dir: Array = {KEY_W: [1, 0], KEY_UP: [1, 0], KEY_S: [-1, 0], KEY_DOWN: [-1, 0],
				KEY_A: [0, 1], KEY_LEFT: [0, 1], KEY_D: [0, -1], KEY_RIGHT: [0, -1]}[event.keycode]
			_send({"push": [dir[0] * SHOVE, dir[1] * SHOVE]})
			return
		match event.keycode:
			KEY_C:
				cruise = not cruise
				cruise_cmd = cmd
			KEY_SPACE:
				cruise = true
				cruise_cmd = Vector3.ZERO
			KEY_R:
				_send({"reset": true})
			KEY_1, KEY_3, KEY_5:
				grid = int({KEY_1: 1, KEY_3: 3, KEY_5: 5}[event.keycode])
				cam_dist = float({1: 5.0, 3: 11.0, 5: 17.0}[grid])
				_send({"grid": grid})
			KEY_G:
				ghosts_on = not ghosts_on
			KEY_H:
				panel.visible = not panel.visible
				hint.offset_right = -PANEL_W - 40 if panel.visible else -40
	elif event is InputEventJoypadButton and event.pressed:
		match event.button_index:
			JOY_BUTTON_A:
				_send({"reset": true})
			JOY_BUTTON_X:
				cruise = not cruise
				cruise_cmd = cmd
			JOY_BUTTON_RIGHT_SHOULDER:
				_send({"push": [SHOVE, 0.0]})
			JOY_BUTTON_LEFT_SHOULDER:
				_send({"push": [0.0, SHOVE]})


# ---------------------------------------------------------------------- scene

func _build_environment() -> void:
	var env := WorldEnvironment.new()
	env.environment = Style.environment()
	add_child(env)
	add_child(Style.sun())
	cam = Camera3D.new()
	cam.fov = 45.0
	add_child(cam)
	cam_dist = float({1: 5.0, 3: 11.0, 5: 17.0}[grid])

	ground = MeshInstance3D.new()
	var pm := PlaneMesh.new()
	pm.size = Vector2(80, 80)
	ground.mesh = pm
	var gm := ShaderMaterial.new()
	gm.shader = load("res://walk_lab_ground.gdshader")
	gm.render_priority = -120   # it fades out (transparent): draw first (Style.toon's body lines come after)
	gm.set_shader_parameter("fade_to", Style.HORIZON)
	ground.material_override = gm
	add_child(ground)
	CameraCollide.add_collider(ground, CameraCollide.floor_shape(0.0))

	arrows = MeshInstance3D.new()
	arrows.mesh = arrow_mesh
	var am := StandardMaterial3D.new()
	am.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	am.vertex_color_use_as_albedo = true
	am.cull_mode = BaseMaterial3D.CULL_DISABLED
	arrows.material_override = am
	add_child(arrows)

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
	ui = CanvasLayer.new()
	ui.layer = 1
	add_child(ui)

	var pill := PanelContainer.new()
	pill.add_theme_stylebox_override("panel", Style.with_shadow(Style.box(Style.PAPER, 20, Vector2(18, 10)), Vector2(0, 4), 0.08))
	pill.position = Vector2(22, 18)
	pill.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var lines := VBoxContainer.new()
	lines.add_theme_constant_override("separation", 0)
	hud_title = Style.label("WALK LAB", 16, Style.INK, 800)
	hud = Style.label("", 13, Style.INK_SOFT, 600)
	lines.add_child(hud_title)
	lines.add_child(hud)
	pill.add_child(lines)
	ui.add_child(pill)

	# the command pad, bottom left
	pad = Control.new()
	pad.custom_minimum_size = Vector2(PAD_R * 2 + 24, PAD_R * 2 + 24)
	pad.anchor_top = 1.0
	pad.anchor_bottom = 1.0
	pad.offset_left = 22
	pad.offset_top = -(PAD_R * 2 + 24) - 40
	pad.offset_right = 22 + PAD_R * 2 + 24
	pad.offset_bottom = -40
	pad.mouse_filter = Control.MOUSE_FILTER_IGNORE
	pad.draw.connect(_draw_pad)
	ui.add_child(pad)

	hint = Style.label("WASD / arrows / left stick walk · Q E / right stick turn · Ctrl half speed · F run · G ghosts · C cruise · Space stop\nShift + direction shove · R reset · 1 3 5 grid · H panel · drag orbit · wheel zoom",
		11, Style.INK_SOFT, 700)
	hint.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	hint.vertical_alignment = VERTICAL_ALIGNMENT_BOTTOM
	ui.add_child(hint)
	hint.anchor_left = 0.0
	hint.anchor_right = 1.0
	hint.anchor_top = 1.0
	hint.anchor_bottom = 1.0
	hint.offset_left = PAD_R * 2 + 60
	hint.offset_right = -PANEL_W - 40
	hint.offset_top = -44
	hint.offset_bottom = -12

	panel = PanelContainer.new()
	panel.add_theme_stylebox_override("panel", Style.with_shadow(Style.box(Style.PAPER, 20, Vector2(16, 14)), Vector2(0, 4), 0.08))
	panel.anchor_left = 1.0
	panel.anchor_right = 1.0
	panel.anchor_bottom = 1.0
	panel.offset_left = -16 - PANEL_W
	panel.offset_right = -16
	panel.offset_top = 16
	panel.offset_bottom = -16
	ui.add_child(panel)


## [name, label, min, max, step, tooltip]
const CYCLE := [
	["period", "stride period", 0.4, 1.6, 0.01, "s per stride (two steps)"],
	["swing", "swing share", 0.2, 0.6, 0.01, "of the stride each foot is in the air"],
	["lift", "foot lift", 0.0, 0.2, 0.005, "m at full command (1.80 m body; scaled by height)"],
	["crouch", "crouch", 0.0, 0.2, 0.005, "m the hips drop while walking (keeps the knees off their lock)"],
	["sway", "hip sway", 0.0, 0.15, 0.005, "m the hips shift over the stance foot"],
	["sway_lead", "sway lead", -0.2, 0.3, 0.01, "stride share the sway runs ahead of mid-swing"],
	["min_width", "min stance width", 0.1, 0.4, 0.005, "m between foot centres"],
	["v_fwd", "max forward", 0.1, 1.2, 0.01, "m/s at command +1"],
	["v_back", "max backward", 0.1, 1.0, 0.01, "m/s at command -1"],
	["v_lat", "max sideways", 0.1, 0.8, 0.01, "m/s at command ±1"],
	["v_turn", "max turn", 0.2, 2.5, 0.01, "rad/s at turn command ±1"],
]
## past the walk (the forward command over +1, the gait's jog): [name, label, min, max, step, tooltip]
const RUN := [
	["v_ext", "speed per unit", 0.3, 3.0, 0.05, "m/s more per forward command unit past +1 (1.80 m body; × √(height / 1.80))"],
	["stride_lead", "stride lead", 0.0, 3.0, 0.05, "m/s the strides run ahead of the body's own speed, toward the command"],
	["stride_tau", "speed smoothing", 0.01, 0.6, 0.01, "s: the body speed the strides are sized for, smoothed"],
	["v_jog", "jog speed", 0.8, 4.0, 0.05, "m/s (1.80 m body) by which the jog's own params are fully in"],
	["period_jog", "stride period", 0.3, 1.0, 0.01, "s per stride (two footsteps) at the jog"],
	["swing_jog", "swing share", 0.2, 0.5, 0.01, "of the stride each foot is up (under 0.5: grounded, never both up)"],
	["lift_jog", "foot lift", 0.0, 0.3, 0.005, "m at the jog"],
	["crouch_jog", "crouch", 0.0, 0.2, 0.005, "m the hips drop at the jog"],
	["sway_jog", "hip sway", 0.0, 0.15, 0.005, "m the hips shift over the stance foot"],
	["lean_jog", "lean", -0.2, 0.8, 0.01, "rad of extra forward trunk lean the upright helper holds"],
	["place_gain_jog", "placement gain", 0.0, 0.6, 0.01, "s: touchdown shift per m/s of speed error"],
	["stance_kv_jog", "stance gain", 0.0, 0.5, 0.01, "s: stance feet slide with the speed error"],
	["support_gain_jog", "push", 0.0, 2.5, 0.05, "× body weight the stance leg's feed-forward carries"],
	["torso_kp_jog", "level pelvis", 0.0, 6.0, 0.05, "stiffness of the stance hips holding the pelvis level"],
]
## [toggle, label, gain name, gain label, min, max, step, tooltip]
const HELPERS := [
	["place", "foot placement", "place_gain_lat", "sideways gain", 0.0, 0.8, 0.01,
		"Swing foot lands further along by gain × (velocity error) (Raibert)."],
	["stance", "stance feedback", "stance_kv", "velocity gain", 0.0, 0.5, 0.01,
		"Stance feet slide with the velocity error, which pushes the hips back toward the command."],
	["torso", "level pelvis", "torso_kp", "stiffness", 0.0, 6.0, 0.05,
		"Stance hips hold the pelvis level (PD torque through each stance hip)."],
	["support", "weight support", "support_gain", "share of weight", 0.0, 1.5, 0.05,
		"Stance legs get the torque that carries body weight, so they don't sag into their PD error."],
	["level_swing", "aim swing through tilt", "", "", 0, 0, 0,
		"Swing feet are aimed through the hips' actual tilt, so they land where sent."],
	["upright", "upright chest", "upright_kp", "stiffness", 0.0, 2.0, 0.05,
		"The head target leans against the chest's tilt, keeping the trunk over the hips."],
	["helpers_idle", "helpers while standing", "", "", 0, 0, 0,
		"Keep the helpers on at a zero command too (off: they fade out as the walk stops). A crouch needs the weight support even standing still."],
]


func _fill_panel(data: Dictionary) -> void:
	for c in panel.get_children():
		c.queue_free()
	controls.clear()
	var params: Dictionary = data["params"]
	_quiet = true
	var scroll := ScrollContainer.new()
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	panel.add_child(scroll)
	var v := VBoxContainer.new()
	v.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	v.add_theme_constant_override("separation", 2)
	scroll.add_child(v)
	v.add_child(Style.label("POSTURE", 12, Style.INK_SOFT, 800))
	_slider(v, "height", "hip height", 0.5, 1.1, 0.01, float(data.get("height", 1.0)),
		"Hips held at this × standing height (sumo/posture.py: feet ahead, trunk leaning, gaze down). Below ~0.9 turn on 'helpers while standing'.")
	var gap0 := Control.new()
	gap0.custom_minimum_size = Vector2(0, 8)
	v.add_child(gap0)
	v.add_child(Style.label("STEP CYCLE", 12, Style.INK_SOFT, 800))
	for row in CYCLE:
		_slider(v, row[0], row[1], row[2], row[3], row[4], float(params.get(row[0], 0.0)), row[5])
	var gap := Control.new()
	gap.custom_minimum_size = Vector2(0, 8)
	v.add_child(gap)
	v.add_child(Style.label("JOG", 12, Style.INK_SOFT, 800))
	_slider(v, "sprint", "run", 0.0, 1.0, 0.01, sprint_hold,
		"How far a forward command is taken past +1 toward the gait's top, held (F or the right trigger: fully while held).")
	for row in RUN:
		_slider(v, row[0], row[1], row[2], row[3], row[4], float(params.get(row[0], 0.0)), row[5])
	gap = Control.new()
	gap.custom_minimum_size = Vector2(0, 8)
	v.add_child(gap)
	v.add_child(Style.label("BALANCE HELPERS", 12, Style.INK_SOFT, 800))
	for row in HELPERS:
		var cb := CheckBox.new()
		cb.text = row[1]
		cb.button_pressed = bool(params.get(row[0], true))
		cb.tooltip_text = row[7]
		cb.focus_mode = Control.FOCUS_NONE
		cb.add_theme_font_override("font", Style.font(700))
		cb.add_theme_font_size_override("font_size", 13)
		for col in ["font_color", "font_pressed_color", "font_hover_color", "font_hover_pressed_color", "font_focus_color"]:
			cb.add_theme_color_override(col, Style.INK)
		var key: String = row[0]
		cb.toggled.connect(func(on: bool): _param(key, on))
		v.add_child(cb)
		controls[key] = cb
		if row[2] != "":
			_slider(v, row[2], "    " + row[3], row[4], row[5], row[6], float(params.get(row[2], 0.0)), row[7])
	gap = Control.new()
	gap.custom_minimum_size = Vector2(0, 8)
	v.add_child(gap)
	v.add_child(Style.label("EFFORT", 12, Style.INK_SOFT, 800))
	var eff: Dictionary = data.get("effort", {})
	_slider(v, "effort_feet", "legs", 0.0, 1.0, 0.01, float(eff.get("feet", 0.7)),
		"Neural drive of the legs (the policy's effort action): stiffness and force cap.")
	_slider(v, "effort_head", "trunk", 0.0, 1.0, 0.01, float(eff.get("head", 0.6)),
		"Neural drive of the spine and neck.")
	_quiet = false


func _slider(parent: Control, key: String, text: String, lo: float, hi: float, step: float, value: float, tip: String) -> void:
	var row := HBoxContainer.new()
	row.tooltip_text = tip
	var l := Style.label(text, 12, Style.INK, 700)
	l.custom_minimum_size = Vector2(118, 0)
	l.mouse_filter = Control.MOUSE_FILTER_PASS
	row.add_child(l)
	var s := HSlider.new()
	s.min_value = lo
	s.max_value = hi
	s.step = step
	s.value = value
	s.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	s.focus_mode = Control.FOCUS_NONE
	s.tooltip_text = tip
	row.add_child(s)
	var val := Style.label(_fmt(value), 12, Style.INK_SOFT, 700)
	val.custom_minimum_size = Vector2(40, 0)
	val.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	row.add_child(val)
	s.value_changed.connect(func(x: float):
		val.text = _fmt(x)
		_param(key, x))
	parent.add_child(row)
	controls[key] = s


func _fmt(x: float) -> String:
	return "%.3f" % x if absf(x) < 1.0 else "%.2f" % x


func _param(key: String, value) -> void:
	if _quiet:
		return
	if key == "sprint":
		sprint_hold = value
	elif key == "height":
		_send({"height": value})
	elif key.begins_with("effort_"):
		_send({"effort": {key.substr(7): value}})
	else:
		_send({"params": {key: value}})


func _draw_pad() -> void:
	var c := Vector2(PAD_R + 12, PAD_R + 12)
	pad.draw_circle(c + Vector2(0, 4), PAD_R, Color(Style.INK, 0.08))
	pad.draw_circle(c, PAD_R, Style.PAPER)
	pad.draw_arc(c, PAD_R, 0, TAU, 48, Style.GRAY_2, 2.0, true)
	pad.draw_arc(c, PAD_R * 0.5, 0, TAU, 40, Style.GRAY_1, 1.5, true)
	pad.draw_line(c - Vector2(PAD_R, 0), c + Vector2(PAD_R, 0), Style.GRAY_1, 1.5)
	pad.draw_line(c - Vector2(0, PAD_R), c + Vector2(0, PAD_R), Style.GRAY_1, 1.5)
	var f := Style.font(800)
	pad.draw_string(f, c + Vector2(-8, -PAD_R + 14), "F", HORIZONTAL_ALIGNMENT_LEFT, -1, 11, Style.INK_SOFT)
	pad.draw_string(f, c + Vector2(-PAD_R + 6, 4), "L", HORIZONTAL_ALIGNMENT_LEFT, -1, 11, Style.INK_SOFT)
	# screen: forward is up, left is left
	# turn: an arc round the rim from the top, the way it turns (Q / left = anticlockwise)
	if absf(cmd.z) > 0.01:
		var a0 := -PI / 2.0
		pad.draw_arc(c, PAD_R - 4.0, minf(a0, a0 - cmd.z * PI / 2.0), maxf(a0, a0 - cmd.z * PI / 2.0), 24,
			Style.CORAL.lightened(0.2), 6.0, true)
	var p := c + Vector2(-cmd.y, -cmd.x) * PAD_R
	pad.draw_line(c, p, Style.CORAL, 3.0, true)
	pad.draw_circle(p, 8.0, Style.CORAL if not cruise else Style.CORAL.darkened(0.3))
