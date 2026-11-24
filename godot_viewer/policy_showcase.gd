extends Node3D
## The policy showcase: a trained policy driven live by you, from
## scripts/showcase.py --serve (which runs the policy in its stage at real time).
##
##   godot --path godot_viewer res://policy_showcase.tscn -- [--run=RUN] [--which=best|latest]
##         [--stage=NAME] [--port=8766]
##
## What you can ask for comes from the server: each stage family offers its own
## controls (sumo/controls.py), sent as a schema, and this scene binds them to
## keys, the gamepad and on-screen widgets by kind, not by name:
##   stick   (walk)        WASD / arrows / left stick / the on-screen pad (drag it)
##   axis    (turn)        Q E / right stick left-right / the bar under the pad
##   slider  (hip height)  R F / right stick up-down / d-pad / the panel slider
##   toggle  (random shoves) T / the panel checkbox
## A policy with fewer controls (a stand policy: none) just shows fewer. The
## panel switches the policy (any run's best / latest weights) and the stage it
## runs in (its own, or one it rehearsed); weights saved by training reload
## live. Ctrl walks at half input, C cruises (holds the walk), Shift +
## direction / gamepad shoulders shove, Backspace / Start resets, H hides the
## panel. On the ground: the asked-for velocity (coral) and the real one (ink).
##
## If nothing is listening on the port, the scene starts the server itself
## (the repo's .venv python, passing --run / --which / --stage) and stops it on exit;
## its output goes to runs/showcase_server.log, whose last line shows here if it
## exits. scripts/showcase.ps1 runs the server in a terminal and this scene beside it.
##
## Still: `-- --shot=F:\abs\out.png [--at=S] [--inputs=move=1,0;height=0.8;turn=0.5]`
## applies the inputs from t = 1 s and saves the frame at sim time S (default 5).

const Style = preload("res://style.gd")
const CameraCollide = preload("res://camera_collide.gd")
const ReplayScene = preload("res://main.tscn")

const PANEL_W := 300.0
const PAD_R := 64.0            # on-screen stick radius, px
const BAR_W := 150.0           # on-screen turn bar, px
const SHOVE := 0.25            # x body weight, for 0.15 s
const DEAD := 0.15             # gamepad stick dead zone

var port := 8766
var server_args := PackedStringArray()
var tcp := StreamPeerTCP.new()
var rx := PackedByteArray()
var server_pid := -1
var server_log := ""           # the server we started: its --log file
var server_failed := false     # it exited before (or after) connecting: stop retrying
var connect_wait := 0.0
var connect_tries := 0
var status_text := "connecting…"
var note_text := ""
var note_t := 0.0

var viewer: Node3D             # main.tscn's replay viewer, embedded and streaming
var setup := {}
var schema: Array = []         # the controls the server offers
var frame := {}
var sim_t := 0.0
var frames_seen := 0
var fps_t := 0.0
var fps := 0.0

# control ids bound by kind (the first of each kind; "" = none offered)
var stick_id := ""
var axis_id := ""
var slider_id := ""
var toggle_id := ""
var inputs := {}               # id -> value, as sent
var sent := ""
var send_t := 0.0
var cruise := false
var cruise_move := Vector2.ZERO
var pad_drag := false          # the on-screen stick / bar held by the mouse or a finger
var bar_drag := false
var pad_value := Vector2.ZERO  # x = forward, y = left
var bar_value := 0.0

var cam: Camera3D
var cam_yaw := 0.6
var cam_pitch := -0.35
var cam_dist := 4.5
var cam_target := Vector3(0, 0.9, 0)
var arrows: MeshInstance3D
var arrow_mesh := ImmediateMesh.new()

var ui: CanvasLayer
var hud_title: Label
var hud: Label
var hint: Label
var pad: Control
var panel: PanelContainer
var panel_box: VBoxContainer
var policy_pick: OptionButton
var stage_pick: OptionButton
var widgets := {}              # control id -> its panel widget
var _quiet := false

var shot := {}


func _ready() -> void:
	get_tree().root.theme = Style.theme()
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--port="):
			port = int(arg.substr(7))
		elif arg.begins_with("--run=") or arg.begins_with("--which=") or arg.begins_with("--stage="):
			var kv := arg.substr(2).split("=", true, 1)
			server_args.append_array(["--" + kv[0], kv[1]])
		elif arg.begins_with("--shot="):
			shot["path"] = arg.substr(7)
		elif arg.begins_with("--at="):
			shot["at"] = float(arg.substr(5))
		elif arg.begins_with("--inputs="):
			var got := {}
			for part in arg.substr(9).split(";"):
				var kv := part.split("=")
				if kv.size() != 2:
					continue
				var nums := kv[1].split(",")
				got[kv[0]] = [float(nums[0]), float(nums[1])] if nums.size() > 1 else float(nums[0])
			shot["inputs"] = got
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
	server_log = root.path_join("runs/showcase_server.log")
	var args := PackedStringArray(["-u", root.path_join("scripts/showcase.py"), "--serve", "--once",
		"--port", str(port), "--log", server_log])
	args.append_array(server_args)
	server_pid = OS.create_process(py, args)
	status_text = "starting scripts/showcase.py --serve …" if server_pid > 0 else "could not start %s" % py


func _server_exited() -> bool:
	# the server we started has died: say why (its log's last line) and stop waiting
	if server_pid <= 0 or OS.is_process_running(server_pid):
		return false
	server_pid = -1
	server_failed = true
	var last := ""
	var text := FileAccess.get_file_as_string(server_log)
	for line in text.split("\n"):
		if line.strip_edges() != "":
			last = line.strip_edges()
	if text != "":
		printerr("showcase.py exited; its log (%s):\n%s" % [server_log, text])
	status_text = "showcase.py exited: %s  (all of it: %s)" % [last if last != "" else "no output", server_log]
	return true


func _poll_server(delta: float) -> void:
	tcp.poll()
	var st := tcp.get_status()
	if server_failed:
		return
	if st != StreamPeerTCP.STATUS_CONNECTED and _server_exited():
		return
	if st == StreamPeerTCP.STATUS_CONNECTED:
		var n := tcp.get_available_bytes()
		if n > 0:
			var got := tcp.get_data(n)
			if got[0] == OK:
				rx.append_array(got[1])
		_read_lines()
		_send_inputs(delta)
		return
	if st == StreamPeerTCP.STATUS_CONNECTING:
		connect_wait += delta
		if connect_wait < 1.0:
			return
	connect_wait = 0.0
	connect_tries += 1
	if server_pid < 0 and connect_tries == 1:
		_launch_server()
	if connect_tries > 120:
		status_text = "no showcase server on port %d (python scripts/showcase.py --serve)" % port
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
		if line.begins_with('{"type":"frame"'):
			last_frame = line        # only the newest matters
			continue
		var data = JSON.parse_string(line)
		if not data is Dictionary:
			continue
		match str(data.get("type", "")):
			"setup":
				_on_setup(data)
				last_frame = ""
			"policy":
				setup["policy"] = data
				_note("new weights: %s %s, saved %s" % [data["run"], data["which"], data["saved"]])
			"note":
				_note(str(data.get("text", "")))
	if last_frame != "":
		var f = JSON.parse_string(last_frame)
		if f is Dictionary:
			frame = f
			frames_seen += 1
			_apply_frame()


func _send(msg: Dictionary) -> void:
	if tcp.get_status() == StreamPeerTCP.STATUS_CONNECTED:
		tcp.put_data((JSON.stringify(msg) + "\n").to_utf8_buffer())


func _send_inputs(delta: float) -> void:
	if schema.is_empty():
		return
	send_t -= delta
	var s := JSON.stringify(inputs)
	if s != sent or send_t <= 0.0:
		_send({"inputs": inputs})
		sent = s
		send_t = 0.5


func _note(text: String) -> void:
	note_text = text
	note_t = 6.0


# ---------------------------------------------------------------------- setup

func _on_setup(data: Dictionary) -> void:
	setup = data
	schema = data.get("controls", [])
	if viewer:
		remove_child(viewer)
		viewer.queue_free()
	viewer = ReplayScene.instantiate()
	viewer.embedded = true
	for n in ["Gyoji", "Gyoji2"]:          # no referee off the dohyo
		var g := viewer.get_node_or_null(n)
		if g:
			viewer.remove_child(g)
			g.free()
	add_child(viewer)
	viewer.load_replay_data(data["replay"], true)
	stick_id = ""
	axis_id = ""
	slider_id = ""
	toggle_id = ""
	var server_inputs: Dictionary = data.get("inputs", {})
	inputs = {}
	for c in schema:
		var id: String = c["id"]
		match str(c["kind"]):
			"stick":
				if stick_id == "":
					stick_id = id
				inputs[id] = [0.0, 0.0]
			"axis":
				if axis_id == "":
					axis_id = id
				inputs[id] = 0.0
			"slider":
				if slider_id == "":
					slider_id = id
				inputs[id] = float(server_inputs.get(id, c.get("default", c["range"][0])))
			"toggle":
				if toggle_id == "":
					toggle_id = id
				inputs[id] = bool(server_inputs.get(id, c.get("default", false)))
	sent = ""
	cruise = false
	_fill_panel()
	_update_hint()
	status_text = ""


# ---------------------------------------------------------------------- frames

func _v3(a: Array) -> Vector3:
	return Vector3(a[0], a[1], a[2])


func _apply_frame() -> void:
	sim_t = float(frame["t"])
	if viewer:
		viewer.stream_pose(frame, sim_t)
	var m: Dictionary = frame["m"]
	arrow_mesh.clear_surfaces()
	var base := _v3(m["pelvis"])
	base.y = 0.012
	if not m["fallen"]:
		_arrow(base, _v3(m["cmd_w"]), Style.CORAL, 0.06)
		_arrow(base + Vector3(0, 0.002, 0), _v3(m["vel_w"]), Style.INK, 0.035)


## A flat arrow on the ground, `v` m/s long (x 1 s), from `at`.
func _arrow(at: Vector3, v: Vector3, color: Color, half_w: float) -> void:
	v.y = 0.0
	var l := v.length()
	if l < 0.03:
		return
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


# ---------------------------------------------------------------------- per frame

func _process(delta: float) -> void:
	_poll_server(delta)
	_read_inputs(delta)
	fps_t += delta
	if fps_t >= 1.0:
		fps = frames_seen / fps_t
		frames_seen = 0
		fps_t = 0.0
	note_t -= delta
	_update_hud()
	_follow(delta)
	pad.queue_redraw()
	if shot.has("path"):
		_take_shot()


func _ctrl(id: String) -> Dictionary:
	for c in schema:
		if c["id"] == id:
			return c
	return {}


func _read_inputs(delta: float) -> void:
	if shot.has("path"):
		if shot.has("inputs") and sim_t >= 1.0:
			for k in shot["inputs"]:
				if inputs.has(k):
					_set_input(k, shot["inputs"][k])
		return
	var typing := get_viewport().gui_get_focus_owner() is LineEdit
	var keys := not typing and not Input.is_key_pressed(KEY_SHIFT)
	var k := Vector2.ZERO
	var kt := 0.0
	var kh := 0.0
	if keys:
		if Input.is_key_pressed(KEY_W) or Input.is_key_pressed(KEY_UP):
			k.x += 1.0
		if Input.is_key_pressed(KEY_S) or Input.is_key_pressed(KEY_DOWN):
			k.x -= 1.0
		if Input.is_key_pressed(KEY_A) or Input.is_key_pressed(KEY_LEFT):
			k.y += 1.0
		if Input.is_key_pressed(KEY_D) or Input.is_key_pressed(KEY_RIGHT):
			k.y -= 1.0
		if Input.is_key_pressed(KEY_Q):
			kt += 1.0
		if Input.is_key_pressed(KEY_E):
			kt -= 1.0
		if Input.is_key_pressed(KEY_R):
			kh += 1.0
		if Input.is_key_pressed(KEY_F):
			kh -= 1.0
		if Input.is_key_pressed(KEY_CTRL):
			k *= 0.5
			kt *= 0.5
	var stick := Vector2(-Input.get_joy_axis(0, JOY_AXIS_LEFT_Y), -Input.get_joy_axis(0, JOY_AXIS_LEFT_X))
	if stick.length() < DEAD:
		stick = Vector2.ZERO
	var rx_ := -Input.get_joy_axis(0, JOY_AXIS_RIGHT_X)
	if absf(rx_) < DEAD:
		rx_ = 0.0
	var ry := -Input.get_joy_axis(0, JOY_AXIS_RIGHT_Y)
	if absf(ry) < DEAD:
		ry = 0.0
	if Input.is_joy_button_pressed(0, JOY_BUTTON_DPAD_UP):
		ry = 1.0
	elif Input.is_joy_button_pressed(0, JOY_BUTTON_DPAD_DOWN):
		ry = -1.0

	if stick_id != "":
		var mv := k.limit_length(1.0)
		if mv == Vector2.ZERO:
			mv = stick
		if mv == Vector2.ZERO and pad_drag:
			mv = pad_value
		if cruise:
			if mv != Vector2.ZERO:
				cruise_move = mv
			mv = cruise_move
		inputs[stick_id] = [snappedf(mv.x, 0.01), snappedf(mv.y, 0.01)]
	if axis_id != "":
		var t := kt if kt != 0.0 else rx_
		if t == 0.0 and bar_drag:
			t = bar_value
		inputs[axis_id] = snappedf(t, 0.01)
	if slider_id != "":
		var h := kh if kh != 0.0 else ry
		if h != 0.0:
			var c := _ctrl(slider_id)
			var lo: float = c["range"][0]
			var hi: float = c["range"][1]
			var rate: float = c.get("rate", (hi - lo) / 2.0)
			inputs[slider_id] = clampf(float(inputs[slider_id]) + h * rate * delta, lo, hi)
			if widgets.has(slider_id):
				_quiet = true
				widgets[slider_id].value = inputs[slider_id]
				_quiet = false


func _follow(delta: float) -> void:
	if frame.has("m"):
		var p := _v3(frame["m"]["pelvis"])
		cam_target = cam_target.lerp(Vector3(p.x, 0.75, p.z), minf(1.0, delta * 3.0))
	var off := Vector3(cos(cam_pitch) * sin(cam_yaw), -sin(cam_pitch), cos(cam_pitch) * cos(cam_yaw)) * cam_dist
	cam.position = CameraCollide.place(cam.get_world_3d(), cam_target, cam_target + off)
	cam.look_at(cam_target, Vector3.UP)
	cam.h_offset = cam_dist * 0.12 if panel.visible else 0.0


func _update_hud() -> void:
	var pol: Dictionary = setup.get("policy", {})
	if pol.is_empty():
		hud_title.text = "POLICY SHOWCASE"
	else:
		hud_title.text = "POLICY SHOWCASE  ·  %s" % str(pol["stage"]).replace("_", " ").to_upper()
	var lines: Array = []
	if not pol.is_empty():
		var who := "%s %s" % [pol["run"], pol["which"]]
		if pol.get("steps") != null:
			who += "  ·  %.1fM steps" % (float(pol["steps"]) / 1e6)
		who += "  ·  saved %s" % pol["saved"]
		lines.append(who)
	if frame.has("m"):
		var m: Dictionary = frame["m"]
		var row := "t %.1f s  ·  %.0f fps" % [sim_t, fps]
		if m.has("v_cmd"):
			var vc: Array = m["v_cmd"]
			var v: Array = m["v"]
			row += "  ·  walk %+.2f, %+.2f m/s (asked %+.2f, %+.2f)" % [v[0], v[1], vc[0], vc[1]]
		if m.has("h_goal"):
			row += "  ·  hips %.2f (asked %.2f)" % [m["height"], m["h_now"]]
		else:
			row += "  ·  hips %.2f" % m["height"]
		row += "  ·  tilt %.0f°" % m["tilt"]
		if int(m["falls"]) > 0:
			row += "  ·  falls %d" % int(m["falls"])
		if m["fallen"]:
			row += "  ·  DOWN"
		lines.append(row)
	if cruise:
		lines.append("cruise: holding the walk (C to let go)")
	if status_text != "":
		lines.append(status_text)
	if note_t > 0.0 and note_text != "":
		lines.append(note_text)
	hud.text = "\n".join(lines)


func _take_shot() -> void:
	var at: float = shot.get("at", 5.0)
	if sim_t < at or viewer == null:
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
			cam_dist = maxf(1.5, cam_dist * 0.9)
		elif event.button_index == MOUSE_BUTTON_WHEEL_DOWN:
			cam_dist = minf(20.0, cam_dist * 1.1)
	elif event is InputEventKey and event.pressed and not event.echo:
		if event.shift_pressed and event.keycode in [KEY_W, KEY_S, KEY_A, KEY_D, KEY_UP, KEY_DOWN, KEY_LEFT, KEY_RIGHT]:
			var dir: Array = {KEY_W: [1, 0], KEY_UP: [1, 0], KEY_S: [-1, 0], KEY_DOWN: [-1, 0],
				KEY_A: [0, 1], KEY_LEFT: [0, 1], KEY_D: [0, -1], KEY_RIGHT: [0, -1]}[event.keycode]
			_send({"shove": [dir[0] * SHOVE, dir[1] * SHOVE]})
			return
		match event.keycode:
			KEY_BACKSPACE:
				_send({"reset": true})
			KEY_C:
				cruise = not cruise
				cruise_move = Vector2.ZERO
				if stick_id != "" and cruise:
					cruise_move = Vector2(inputs[stick_id][0], inputs[stick_id][1])
			KEY_T:
				if toggle_id != "":
					_set_input(toggle_id, not bool(inputs[toggle_id]))
			KEY_H:
				panel.visible = not panel.visible
				_place_hint()
	elif event is InputEventJoypadButton and event.pressed:
		match event.button_index:
			JOY_BUTTON_START, JOY_BUTTON_A:
				_send({"reset": true})
			JOY_BUTTON_X:
				cruise = not cruise
				cruise_move = Vector2(inputs[stick_id][0], inputs[stick_id][1]) if stick_id != "" and cruise else Vector2.ZERO
			JOY_BUTTON_Y:
				if toggle_id != "":
					_set_input(toggle_id, not bool(inputs[toggle_id]))
			JOY_BUTTON_RIGHT_SHOULDER:
				_send({"shove": [SHOVE, 0.0]})
			JOY_BUTTON_LEFT_SHOULDER:
				_send({"shove": [0.0, SHOVE]})


func _set_input(id: String, value) -> void:
	inputs[id] = value
	if widgets.has(id):
		_quiet = true
		var w = widgets[id]
		if w is CheckBox:
			w.button_pressed = bool(value)
		else:
			w.value = float(value)
		_quiet = false


## The on-screen stick (and the turn bar under it), for the mouse or a finger.
func _pad_input(event: InputEvent) -> void:
	var pos := Vector2.ZERO
	var down := false
	var moving := false
	if event is InputEventMouseButton and event.button_index == MOUSE_BUTTON_LEFT:
		pos = event.position
		down = event.pressed
		if not down:
			pad_drag = false
			bar_drag = false
			return
	elif event is InputEventScreenTouch:
		pos = event.position
		down = event.pressed
		if not down:
			pad_drag = false
			bar_drag = false
			return
	elif event is InputEventMouseMotion or event is InputEventScreenDrag:
		pos = event.position
		moving = true
	else:
		return
	var c := _pad_centre()
	if down:
		pad_drag = stick_id != "" and pos.distance_to(c) <= PAD_R + 10.0
		bar_drag = axis_id != "" and _bar_rect().grow(8.0).has_point(pos)
	if not (down or moving):
		return
	if pad_drag:
		var d := (pos - c) / PAD_R
		d = d.limit_length(1.0)
		pad_value = Vector2(-d.y, -d.x)          # up = forward, left = left
	if bar_drag:
		var r := _bar_rect()
		bar_value = clampf(-((pos.x - r.position.x) / r.size.x * 2.0 - 1.0), -1.0, 1.0)   # left = + (turn left)
	pad.accept_event()


func _pad_centre() -> Vector2:
	return Vector2(PAD_R + 16, PAD_R + 16)


func _bar_rect() -> Rect2:
	var c := _pad_centre()
	return Rect2(c.x - BAR_W / 2.0, c.y + PAD_R + 22, BAR_W, 16)


# ---------------------------------------------------------------------- scene

func _build_environment() -> void:
	cam = Camera3D.new()
	cam.fov = 45.0
	add_child(cam)
	arrows = MeshInstance3D.new()
	arrows.mesh = arrow_mesh
	var am := StandardMaterial3D.new()
	am.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	am.vertex_color_use_as_albedo = true
	am.cull_mode = BaseMaterial3D.CULL_DISABLED
	am.no_depth_test = true
	am.render_priority = 5
	arrows.material_override = am
	add_child(arrows)
	var floor_body := Node3D.new()
	add_child(floor_body)
	CameraCollide.add_collider(floor_body, CameraCollide.floor_shape(0.0))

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
	hud_title = Style.label("POLICY SHOWCASE", 16, Style.INK, 800)
	hud = Style.label("", 13, Style.INK_SOFT, 600)
	lines.add_child(hud_title)
	lines.add_child(hud)
	pill.add_child(lines)
	ui.add_child(pill)

	pad = Control.new()
	var side := PAD_R * 2 + 32
	pad.anchor_top = 1.0
	pad.anchor_bottom = 1.0
	pad.offset_left = 22
	pad.offset_right = 22 + side
	pad.offset_top = -side - 40 - 40
	pad.offset_bottom = -40
	pad.mouse_filter = Control.MOUSE_FILTER_STOP
	pad.draw.connect(_draw_pad)
	pad.gui_input.connect(_pad_input)
	ui.add_child(pad)

	hint = Style.label("", 11, Style.INK_SOFT, 700)
	hint.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	hint.vertical_alignment = VERTICAL_ALIGNMENT_BOTTOM
	hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	hint.anchor_right = 1.0
	hint.anchor_top = 1.0
	hint.anchor_bottom = 1.0
	hint.offset_left = PAD_R * 2 + 70
	hint.offset_top = -48
	hint.offset_bottom = -12
	hint.mouse_filter = Control.MOUSE_FILTER_IGNORE
	ui.add_child(hint)

	panel = PanelContainer.new()
	panel.theme = _widget_theme()
	panel.add_theme_stylebox_override("panel", Style.with_shadow(Style.box(Style.PAPER, 20, Vector2(16, 14)), Vector2(0, 4), 0.08))
	panel.anchor_left = 1.0
	panel.anchor_right = 1.0
	panel.anchor_bottom = 1.0
	panel.offset_left = -16 - PANEL_W
	panel.offset_right = -16
	panel.offset_top = 16
	panel.offset_bottom = -16
	ui.add_child(panel)
	var scroll := ScrollContainer.new()
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	panel.add_child(scroll)
	panel_box = VBoxContainer.new()
	panel_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	panel_box.add_theme_constant_override("separation", 4)
	scroll.add_child(panel_box)
	_place_hint()
	_update_hint()


func _place_hint() -> void:
	hint.offset_right = -PANEL_W - 40 if panel.visible else -40


func _update_hint() -> void:
	var parts: Array = []
	if stick_id != "":
		parts.append("WASD / arrows / left stick / pad: %s" % _ctrl(stick_id)["label"])
	if axis_id != "":
		parts.append("Q E / right stick / bar: %s" % _ctrl(axis_id)["label"])
	if slider_id != "":
		parts.append("R F / right stick ↕ / d-pad: %s" % _ctrl(slider_id)["label"])
	if toggle_id != "":
		parts.append("T / Y: %s" % _ctrl(toggle_id)["label"])
	if stick_id != "":
		parts.append("Ctrl half · C / X cruise")
	parts.append("Shift + direction / shoulders shove · Backspace / Start reset · H panel · drag orbit · wheel zoom")
	hint.text = "  ·  ".join(parts)


## Light, paper-coloured widgets (as pose_library.gd's).
func _widget_theme() -> Theme:
	var t := Theme.new()
	for k in ["Button", "OptionButton"]:
		t.set_stylebox("normal", k, Style.box(Style.GRAY_2, 10, Vector2(10, 6)))
		t.set_stylebox("hover", k, Style.box(Style.BUTTER, 10, Vector2(10, 6)))
		t.set_stylebox("pressed", k, Style.box(Style.PEACH, 10, Vector2(10, 6)))
		t.set_stylebox("focus", k, StyleBoxEmpty.new())
	for k in ["Button", "OptionButton", "CheckBox", "PopupMenu"]:
		for c in ["font_color", "font_hover_color", "font_pressed_color", "font_focus_color", "font_hover_pressed_color"]:
			t.set_color(c, k, Style.INK)
		t.set_font("font", k, Style.font(700))
		t.set_font_size("font_size", k, 13)
	t.set_stylebox("panel", "PopupMenu", Style.box(Style.PAPER, 10, Vector2(6, 6)))
	t.set_stylebox("hover", "PopupMenu", Style.box(Style.BUTTER, 8, Vector2(4, 2)))
	return t


func _section(text: String) -> void:
	var gap := Control.new()
	gap.custom_minimum_size = Vector2(0, 6)
	panel_box.add_child(gap)
	panel_box.add_child(Style.label(text, 12, Style.INK_SOFT, 800))


func _fill_panel() -> void:
	for c in panel_box.get_children():
		panel_box.remove_child(c)
		c.queue_free()
	widgets.clear()
	_quiet = true
	var pol: Dictionary = setup.get("policy", {})
	_section("POLICY")
	policy_pick = OptionButton.new()
	policy_pick.focus_mode = Control.FOCUS_NONE
	policy_pick.fit_to_longest_item = false
	var list: Array = setup.get("policies", [])
	for i in list.size():
		var p: Dictionary = list[i]
		policy_pick.add_item("%s · %s%s" % [p["run"], p["which"], "  (live)" if p["live"] else ""])
		policy_pick.set_item_tooltip(i, "saved %s" % p["saved"])
		if p["run"] == pol.get("run") and p["which"] == pol.get("which"):
			policy_pick.select(i)
	policy_pick.item_selected.connect(func(i: int) -> void:
		var p: Dictionary = list[i]
		status_text = "loading %s %s …" % [p["run"], p["which"]]
		_send({"load": {"run": p["run"], "which": p["which"]}}))
	panel_box.add_child(policy_pick)
	panel_box.add_child(Style.label("Stage it runs in", 12, Style.INK, 700))
	stage_pick = OptionButton.new()
	stage_pick.focus_mode = Control.FOCUS_NONE
	var stages: Array = setup.get("stages", [])
	for i in stages.size():
		var s: String = stages[i]
		stage_pick.add_item(s.replace("_", " ") + ("  (its own)" if s == pol.get("own_stage") else "  (rehearsed)"))
		if s == pol.get("stage"):
			stage_pick.select(i)
	stage_pick.item_selected.connect(func(i: int) -> void:
		status_text = "loading %s …" % stages[i]
		_send({"load": {"run": pol["run"], "which": pol["which"], "stage": stages[i]}}))
	panel_box.add_child(stage_pick)

	_section("CONTROLS")
	if schema.is_empty():
		var l := Style.label("This stage asks for nothing: the policy does its task on its own. Shove it.", 12, Style.INK_SOFT, 600)
		l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		panel_box.add_child(l)
	for c in schema:
		var id: String = c["id"]
		var tip: String = c.get("tip", "")
		match str(c["kind"]):
			"stick":
				var r: Array = c["range"]
				var txt := "%s: %s %.2f … %.2f, %s %.2f … %.2f %s" % [c["label"], c["axes"][0], r[0][0], r[0][1],
					c["axes"][1], r[1][0], r[1][1], c.get("unit", "")]
				_info_row(txt, tip)
			"axis":
				var r: Array = c["range"]
				var txt := "%s: %.2f … %.2f %s%s" % [c["label"], r[0], r[1], c.get("unit", ""),
					"  (steered)" if c.get("steered", false) else ""]
				_info_row(txt, tip)
			"slider":
				_slider(c)
			"toggle":
				var cb := CheckBox.new()
				cb.text = c["label"]
				cb.tooltip_text = tip
				cb.focus_mode = Control.FOCUS_NONE
				cb.button_pressed = bool(inputs[id])
				cb.toggled.connect(func(on: bool) -> void:
					if not _quiet:
						inputs[id] = on)
				panel_box.add_child(cb)
				widgets[id] = cb

	_section("ACTIONS")
	var row := HBoxContainer.new()
	var reset := Button.new()
	reset.text = "Reset"
	reset.focus_mode = Control.FOCUS_NONE
	reset.pressed.connect(func() -> void: _send({"reset": true}))
	row.add_child(reset)
	for d in [["shove ↑", [SHOVE, 0.0]], ["←", [0.0, SHOVE]], ["→", [0.0, -SHOVE]], ["↓", [-SHOVE, 0.0]]]:
		var b := Button.new()
		b.text = d[0]
		b.focus_mode = Control.FOCUS_NONE
		b.tooltip_text = "Shove the hips (%.2f × body weight for 0.15 s)" % SHOVE
		var f: Array = d[1]
		b.pressed.connect(func() -> void: _send({"shove": f}))
		row.add_child(b)
	panel_box.add_child(row)
	_quiet = false


func _info_row(text: String, tip: String) -> void:
	var l := Style.label(text, 12, Style.INK, 700)
	l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	l.tooltip_text = tip
	l.mouse_filter = Control.MOUSE_FILTER_PASS
	panel_box.add_child(l)


func _slider(c: Dictionary) -> void:
	var id: String = c["id"]
	var row := HBoxContainer.new()
	row.tooltip_text = c.get("tip", "")
	var l := Style.label(c["label"], 12, Style.INK, 700)
	l.custom_minimum_size = Vector2(90, 0)
	l.mouse_filter = Control.MOUSE_FILTER_PASS
	row.add_child(l)
	var s := HSlider.new()
	s.min_value = c["range"][0]
	s.max_value = c["range"][1]
	s.step = c.get("step", 0.01)
	s.value = float(inputs[id])
	s.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	s.focus_mode = Control.FOCUS_NONE
	s.tooltip_text = c.get("tip", "")
	row.add_child(s)
	var val := Style.label("%.2f" % s.value, 12, Style.INK_SOFT, 700)
	val.custom_minimum_size = Vector2(40, 0)
	val.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	row.add_child(val)
	s.value_changed.connect(func(x: float) -> void:
		val.text = "%.2f" % x
		if not _quiet:
			inputs[id] = x)
	panel_box.add_child(row)
	widgets[id] = s


func _draw_pad() -> void:
	var c := _pad_centre()
	var f := Style.font(800)
	if stick_id != "":
		var mv := Vector2(inputs[stick_id][0], inputs[stick_id][1])
		pad.draw_circle(c + Vector2(0, 4), PAD_R, Color(Style.INK, 0.08))
		pad.draw_circle(c, PAD_R, Style.PAPER)
		pad.draw_arc(c, PAD_R, 0, TAU, 48, Style.GRAY_2, 2.0, true)
		pad.draw_arc(c, PAD_R * 0.5, 0, TAU, 40, Style.GRAY_1, 1.5, true)
		# the axes the policy can't use are greyed: a zero range end
		var r: Array = _ctrl(stick_id)["range"]
		var col := func(v: float) -> Color: return Style.GRAY_1 if absf(v) < 1e-6 else Style.GRAY_2
		pad.draw_line(c, c + Vector2(0, -PAD_R), col.call(r[0][1]), 2.0)
		pad.draw_line(c, c + Vector2(0, PAD_R), col.call(r[0][0]), 2.0)
		pad.draw_line(c, c + Vector2(-PAD_R, 0), col.call(r[1][1]), 2.0)
		pad.draw_line(c, c + Vector2(PAD_R, 0), col.call(r[1][0]), 2.0)
		pad.draw_string(f, c + Vector2(-4, -PAD_R + 14), "F", HORIZONTAL_ALIGNMENT_LEFT, -1, 11, Style.INK_SOFT)
		pad.draw_string(f, c + Vector2(-PAD_R + 6, 4), "L", HORIZONTAL_ALIGNMENT_LEFT, -1, 11, Style.INK_SOFT)
		var p := c + Vector2(-mv.y, -mv.x) * PAD_R
		pad.draw_line(c, p, Style.CORAL, 3.0, true)
		pad.draw_circle(p, 9.0, Style.CORAL.darkened(0.3) if cruise else Style.CORAL)
	if axis_id != "":
		var r := _bar_rect()
		var t := float(inputs[axis_id])
		pad.draw_rect(Rect2(r.position + Vector2(0, 3), r.size), Color(Style.INK, 0.08))
		pad.draw_rect(r, Style.PAPER)
		pad.draw_rect(r, Style.GRAY_2, false, 2.0)
		var mid := r.position.x + r.size.x / 2.0
		var x := mid - t * r.size.x / 2.0
		pad.draw_rect(Rect2(minf(mid, x), r.position.y + 3, absf(x - mid), r.size.y - 6), Style.CORAL)
		pad.draw_line(Vector2(mid, r.position.y), Vector2(mid, r.end.y), Style.GRAY_3, 1.5)
		pad.draw_string(f, Vector2(r.position.x, r.end.y + 13), "↶ " + _ctrl(axis_id)["label"] + " ↷",
			HORIZONTAL_ALIGNMENT_CENTER, r.size.x, 11, Style.INK_SOFT)
