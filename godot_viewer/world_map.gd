extends Node3D
## The world map: the archipelago and its stables (docs/world_map.md).
##
##   -- [--seed=S] [--host=ID | --basho=N] [--shot=F:\abs\out.png [--at=S]]
##      [--yaw=DEG] [--pitch=DEG] [--dist=M] [--speed=X] [--param=NAME=V,...] [--paper]
##      [--tunnel=HEIGHT[,MIN[,GAP]]]
##
## --paper (P toggles) shows the print instead of the live view: the map seen
## straight down as a riso sheet in spot inks (world_paper.gdshader), the
## overlay through banzuke_ink.gdshader. --borderless (with --paper): the map's
## square alone, no rules round it, the camera framing exactly it (square in a
## square viewport: the kenshō parade's scroll, poster_pages.gd). Started with --paper (and no --flat),
## the print hangs as a hand scroll opening from the middle (unfurl.gd "split"),
## rolling up as each showing fades and opening on the next: this scene then
## only holds the scroll, the map inside it a second, embedded copy (an embedded
## map never does this, so no copy within a copy); P, space and the arrows reach it.
##
## --param sets shader uniforms on the land and the sea (where they have one),
## e.g. --param=shadow_alpha=0,shade_alpha=0 to see what draws what.
##
## Reads data/world/<seed>/ (default: data/world/canon.json's seed), written by
## `scripts/world_map.py --export SEED [--canon]`. The land is a grid mesh lifted
## by the height field (world_terrain.gdshader), the sea one plane
## (world_ocean.gdshader); the subway, the stable dots, the host's rings, the
## visitors' rides, smoke and clouds are drawn over it (world_map_overlay.gd).
##
## One showing for a host:
##   1. a pause on the whole map, nothing highlighted
##   2. rings pulse out from the host's dot in its hue
##   3. each other stable's ride to the host fills in that stable's hue (side by
##      side where rides share track), led by a little train
##   4. the camera eases in toward the host, then fades out; `finished` then.
## Run on its own it loops, the host moving on to the next stable (by id) each
## time unless --host fixes it. --basho=N picks the host as the banzukes do
## (banzuke_data.host).
##
## As an announcer show (`[load: world_map, host=ID, paper]`, announcer_stage.gd
## "Shows") it's clocked: set_show_time() places one showing at t, holding
## the end; [loop: on] wraps at show_length(). It wants its own world (the
## projector's screen, the backdrop).

signal finished

const Style = preload("res://style.gd")
const BanzukeData = preload("res://banzuke_data.gd")
const Overlay = preload("res://world_map_overlay.gd")
const Unfurl = preload("res://unfurl.gd")
const Props = preload("res://world_props.gd")

const MAP_SIZE := 100.0
const HEIGHT := 7.0

# timeline (seconds)
const IDLE := 2.0
const TRACE_AT := 3.0
const TRACE_STAGGER := 0.3
const TRACE_MIN := 1.4
const TRACE_MAX := 3.4
const ZOOM_DELAY := 0.6
const ZOOM_TIME := 2.8
const FADE_TIME := 1.0
const END_HOLD := 0.4

var data := {}
var world_seed := 0
var cam_target := Vector3.ZERO
var n := 0
var heights := PackedFloat32Array()
var stables := []                 # data/stables, by id
var stable_by_id := {}
var host_id := ""
var fixed_host := false
var t := 0.0
var speed := 1.0
var shot := ""
var shot_at := -1.0
var _shot_frames := 0
var params := {}
var embedded := false             # an announcer show (set before _ready)
var shared_world := false
var show_args := PackedStringArray()
var tunnel_args := PackedFloat64Array()   # --tunnel=HEIGHT[,MIN[,GAP]] (world_map_overlay.gd tunnel_*)

var cam: Camera3D
var overlay: Overlay
var fade: ColorRect
var terrain_mat: ShaderMaterial
var ocean_mat: ShaderMaterial
var paper_mat: ShaderMaterial
var land: MeshInstance3D
var sea: MeshInstance3D
var sheet: MeshInstance3D
var props: Props
var env: WorldEnvironment
var paper := false
var borderless := false            # --borderless: the print without its frame, framed to the map's edge
var _scroll: Unfurl                # standalone --paper: the print as a scroll ...
var _inner: Node3D                 # ... showing this, an embedded world_map
var _ink_mat: ShaderMaterial

const PAPER_SIZE := MAP_SIZE * 1.12      # the ortho camera's view height on the print
const PAPER_COLOUR := Color(0.965, 0.937, 0.886)   # world_paper.gdshader `paper`
const PAPER_ZOOM_SIZE := MAP_SIZE * 0.36

var view_yaw := 0.0
var view_pitch := deg_to_rad(56.0)
var view_dist := 150.0
var zoom_dist := 48.0
var zoom_pitch := deg_to_rad(64.0)
var zoom_yaw := deg_to_rad(14.0)


func _ready() -> void:
	var basho := -1
	for arg in (show_args if embedded else OS.get_cmdline_user_args()):
		if arg.begins_with("--seed="):
			world_seed = int(arg.substr(7))
		elif arg.begins_with("--host="):
			host_id = arg.substr(7)
			fixed_host = true
		elif arg.begins_with("--basho="):
			basho = int(arg.substr(8))
		elif arg.begins_with("--shot=") and not embedded:
			shot = arg.substr(7)
		elif arg.begins_with("--at=") and not embedded:
			shot_at = float(arg.substr(5))
		elif arg.begins_with("--yaw="):
			view_yaw = deg_to_rad(float(arg.substr(6)))
		elif arg.begins_with("--pitch="):
			view_pitch = deg_to_rad(float(arg.substr(8)))
		elif arg.begins_with("--dist="):
			view_dist = float(arg.substr(7))
		elif arg.begins_with("--speed="):
			speed = float(arg.substr(8))
		elif arg.begins_with("--tunnel="):
			tunnel_args = arg.substr(9).split_floats(",")
		elif arg == "--paper":
			paper = true
		elif arg == "--borderless":
			borderless = true
		elif arg.begins_with("--param="):
			for kv in arg.substr(8).split(","):
				var p := kv.split("=")
				if p.size() == 2:
					params[p[0]] = float(p[1])
	var args := show_args if embedded else OS.get_cmdline_user_args()
	if not embedded and paper and not "--flat" in args:
		_hold_scroll(args)
		return
	stables = BanzukeData.load_stables()
	for st in stables:
		stable_by_id[st["id"]] = st
	if basho > 0 and not fixed_host:
		host_id = str(BanzukeData.host(stables, basho).get("id", ""))
		fixed_host = true
	if not _load():
		if not embedded:
			get_tree().quit(1)
		return
	if host_id == "" or not stable_by_id.has(host_id):
		host_id = str(stables[0]["id"]) if not stables.is_empty() else ""
	_build()
	if shot != "" and shot_at < 0.0:
		shot_at = IDLE * 0.5
	if shot_at >= 0.0:
		t = shot_at
	overlay.start(host_id)


func _world_dir() -> String:
	return BanzukeData.data_dir().path_join("world")


func _load() -> bool:
	if world_seed == 0:
		var canon = BanzukeData._json(_world_dir().path_join("canon.json"))
		world_seed = int(canon.get("seed", 0)) if canon is Dictionary else 0
	var dir := _world_dir().path_join(str(world_seed))
	var w = BanzukeData._json(dir.path_join("world.json"))
	if not (w is Dictionary):
		push_error("world_map: no %s; run scripts/world_map.py --export %d" % [dir, world_seed])
		return false
	data = w
	n = int(w["n"])
	var fb := FileAccess.get_file_as_bytes(dir.path_join("fields.bin"))
	var eb := FileAccess.get_file_as_bytes(dir.path_join("extra.bin"))
	var fimg := Image.create_from_data(n, n, false, Image.FORMAT_RGBAF, fb)
	var eimg := Image.create_from_data(n, n, false, Image.FORMAT_RGBAF, eb)
	var all := fb.to_float32_array()
	heights.resize(n * n)
	for i in n * n:
		heights[i] = all[i * 4]
	var rimg := Image.load_from_file(dir.path_join("rivers.png"))
	rimg.generate_mipmaps()
	var ftex := ImageTexture.create_from_image(fimg)
	var etex := ImageTexture.create_from_image(eimg)
	var rtex := ImageTexture.create_from_image(rimg)

	terrain_mat = ShaderMaterial.new()
	terrain_mat.shader = load("res://world_terrain.gdshader")
	ocean_mat = ShaderMaterial.new()
	ocean_mat.shader = load("res://world_ocean.gdshader")
	paper_mat = ShaderMaterial.new()
	paper_mat.shader = load("res://world_paper.gdshader")
	for m in [terrain_mat, ocean_mat, paper_mat]:
		m.set_shader_parameter("fields", ftex)
		m.set_shader_parameter("extra", etex)
		m.set_shader_parameter("texel", 1.0 / n)
		m.set_shader_parameter("map_size", MAP_SIZE)
	terrain_mat.set_shader_parameter("rivers", rtex)
	paper_mat.set_shader_parameter("rivers", rtex)
	paper_mat.set_shader_parameter("frame_on", not borderless)
	terrain_mat.set_shader_parameter("height_scale", HEIGHT)
	terrain_mat.set_shader_parameter("texel", 1.0 / n)
	ocean_mat.set_shader_parameter("map_size", MAP_SIZE)
	ocean_mat.set_shader_parameter("texel", 1.0 / n)
	for k in params:
		for m in [terrain_mat, ocean_mat, paper_mat]:
			m.set_shader_parameter(k, params[k])
	return true


## Height (sea level 0, ~1 the tallest) at map point (x, y), bilinear.
func height_at(x: float, y: float) -> float:
	var fx := clampf(x * n - 0.5, 0.0, n - 1.001)
	var fy := clampf(y * n - 0.5, 0.0, n - 1.001)
	var ix := int(fx)
	var iy := int(fy)
	var ax := fx - ix
	var ay := fy - iy
	var a := lerpf(heights[iy * n + ix], heights[iy * n + ix + 1], ax)
	var b := lerpf(heights[(iy + 1) * n + ix], heights[(iy + 1) * n + ix + 1], ax)
	return lerpf(a, b, ay)


## Map point (x, y) to world space on the ground (or the sea), lifted by `above`.
func ground(x: float, y: float, above := 0.0) -> Vector3:
	return Vector3((x - 0.5) * MAP_SIZE, maxf(height_at(x, y), 0.0) * HEIGHT + above, (y - 0.5) * MAP_SIZE)


func _build() -> void:
	# the land is cut out per pixel (world_terrain discards the sea) and its
	# colours change in hard steps (biomes, terraces, toon shade): SMAA smooths
	# those edges in the 3D image; the overlay is drawn after it, untouched
	get_viewport().screen_space_aa = int(params.get("smaa", 1.0)) * Viewport.SCREEN_SPACE_AA_SMAA
	env = WorldEnvironment.new()
	env.environment = Environment.new()
	env.environment.background_mode = Environment.BG_COLOR
	env.environment.background_color = Color(0.514, 0.588, 0.878)
	if not shared_world:
		add_child(env)

	land = MeshInstance3D.new()
	var pm := PlaneMesh.new()
	pm.size = Vector2(MAP_SIZE, MAP_SIZE)
	pm.subdivide_width = n - 1
	pm.subdivide_depth = n - 1
	land.mesh = pm
	land.material_override = terrain_mat
	land.extra_cull_margin = HEIGHT * 2.0
	add_child(land)

	sea = MeshInstance3D.new()
	var sm := PlaneMesh.new()
	sm.size = Vector2(MAP_SIZE * 6.0, MAP_SIZE * 6.0)
	sea.mesh = sm
	sea.material_override = ocean_mat
	sea.position.y = 0.0
	add_child(sea)

	sheet = MeshInstance3D.new()
	var pp := PlaneMesh.new()
	pp.size = Vector2(MAP_SIZE * 4.0, MAP_SIZE * 4.0)
	sheet.mesh = pp
	sheet.material_override = paper_mat
	add_child(sheet)

	props = Props.new()
	add_child(props)
	props.build(self)

	cam = Camera3D.new()
	cam.fov = 30.0
	cam.near = 1.0
	cam.far = 2000.0
	add_child(cam)
	cam.current = not shared_world

	var layer := CanvasLayer.new()
	add_child(layer)
	overlay = Overlay.new()
	overlay.world = self
	var tn := tunnel_args
	if tn.size() > 0: overlay.tunnel_height = tn[0]
	if tn.size() > 1: overlay.tunnel_min = tn[1]
	if tn.size() > 2: overlay.tunnel_gap = tn[2]
	overlay.set_anchors_preset(Control.PRESET_FULL_RECT)
	overlay.mouse_filter = Control.MOUSE_FILTER_IGNORE
	layer.add_child(overlay)
	var grain := ColorRect.new()
	grain.set_anchors_preset(Control.PRESET_FULL_RECT)
	grain.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var gm := ShaderMaterial.new()
	gm.shader = load("res://paper.gdshader")
	grain.material = gm
	layer.add_child(grain)
	fade = ColorRect.new()
	fade.set_anchors_preset(Control.PRESET_FULL_RECT)
	fade.mouse_filter = Control.MOUSE_FILTER_IGNORE
	fade.color = Color(Style.PAPER, 0.0)
	layer.add_child(fade)
	_ink_mat = ShaderMaterial.new()
	_ink_mat.shader = load("res://banzuke_ink.gdshader")
	set_paper(paper)


## The print (true) or the live view.
func set_paper(on: bool) -> void:
	paper = on
	land.visible = not on
	sea.visible = not on
	sheet.visible = on
	props.visible = not on
	env.environment.background_color = PAPER_COLOUR if on else Color(0.514, 0.588, 0.878)
	cam.projection = Camera3D.PROJECTION_ORTHOGONAL if on else Camera3D.PROJECTION_PERSPECTIVE
	overlay.material = _ink_mat if on else null
	overlay.paper = on


## The ortho camera's view height on the print's overview.
func _paper_size() -> float:
	return MAP_SIZE if borderless else PAPER_SIZE


## How much nearer than the overview the camera is (1 there), for line widths.
func zoom_scale() -> float:
	if paper:
		return _paper_size() / maxf(cam.size, 1e-3)
	return view_dist / maxf(cam.position.distance_to(cam_target), 1.0)


func _ease(x: float) -> float:
	x = clampf(x, 0.0, 1.0)
	return x * x * x * (x * (x * 6.0 - 15.0) + 10.0)


## 0 on the overview .. 1 zoomed in on the host.
func zoom_amount() -> float:
	return _ease((t - zoom_at()) / ZOOM_TIME)


func zoom_at() -> float:
	return overlay.trace_end() + ZOOM_DELAY


func _place_camera() -> void:
	var z := _ease((t - zoom_at()) / ZOOM_TIME)
	var target := Vector3.ZERO.lerp(overlay.host_point(), z)
	if paper:
		target.y = 0.0
		var yaw_p := lerpf(view_yaw, view_yaw + zoom_yaw * 0.5, z)
		cam.size = lerpf(_paper_size(), PAPER_ZOOM_SIZE, z)
		cam.position = target + Vector3.UP * 300.0
		cam.look_at(target, Vector3(sin(yaw_p), 0.0, -cos(yaw_p)))
		cam_target = target
		return
	var dist := lerpf(view_dist, zoom_dist, z)
	var pitch := lerpf(view_pitch, zoom_pitch, z)
	var yaw := lerpf(view_yaw, view_yaw + zoom_yaw, z)
	var off := Vector3(sin(yaw) * cos(pitch), sin(pitch), cos(yaw) * cos(pitch)) * dist
	cam.position = target + off
	cam.look_at(target, Vector3.UP)
	cam_target = target


## One showing's length (s).
func show_length() -> float:
	return zoom_at() + ZOOM_TIME - FADE_TIME * 0.6 + FADE_TIME + END_HOLD


func set_show_time(at: float) -> void:
	if overlay == null:
		return
	t = minf(at, show_length())
	_apply()


## Standalone --paper: a scroll (unfurl.gd "split") holding an embedded copy of
## this scene, the print, drawn live at the window's size; _process clocks both.
func _hold_scroll(args: PackedStringArray) -> void:
	var ui := CanvasLayer.new()
	add_child(ui)
	var bg := ColorRect.new()
	bg.color = Color("3b3637")
	bg.set_anchors_preset(Control.PRESET_FULL_RECT)
	ui.add_child(bg)
	_scroll = Unfurl.new()
	_scroll.style = "split"
	ui.add_child(_scroll)
	_inner = load("res://world_map.tscn").instantiate()
	_inner.embedded = true
	var keep := PackedStringArray()
	for a in args:
		if not (a.begins_with("--shot=") or a.begins_with("--at=")):
			keep.append(a)
	_inner.show_args = keep
	_scroll.set_page(_inner, get_window().size)
	if shot != "" and shot_at < 0.0:
		shot_at = IDLE * 0.5


## When the showing starts fading out (the scroll rolls up then).
func fade_start() -> float:
	return zoom_at() + ZOOM_TIME - FADE_TIME * 0.6


## The next host (step -1: the one before), its showing from the start.
func next_host(step := 1) -> void:
	var i := 0
	for k in stables.size():
		if stables[k]["id"] == host_id:
			i = k
	host_id = str(stables[posmod(i + step, stables.size())]["id"])
	overlay.start(host_id)
	t = 0.0


func _process_scroll(delta: float) -> void:
	if _inner.overlay == null:
		return
	if shot_at >= 0.0:
		t = shot_at
	else:
		t += delta * speed
	if t >= _inner.show_length():
		if _inner.fixed_host:
			_inner.overlay.start(_inner.host_id)
		else:
			_inner.next_host()
		t = 0.0
	_inner.set_show_time(t)
	_scroll.show_at(t, 0.0, _inner.fade_start())
	if shot != "":
		_shot_frames += 1
		if _shot_frames == 8:
			get_viewport().get_texture().get_image().save_png(shot)
			get_tree().quit()


func _process(delta: float) -> void:
	if _inner:
		_process_scroll(delta)
		return
	if embedded:
		return
	if shot_at < 0.0:
		t += delta * speed
	if t >= show_length() and shot_at < 0.0:
		finished.emit()
		if not fixed_host and not stables.is_empty():
			next_host()
		else:
			overlay.start(host_id)
			t = 0.0
	_apply()
	if shot != "":
		_shot_frames += 1
		if _shot_frames == 8:
			get_viewport().get_texture().get_image().save_png(shot)
			get_tree().quit()


## Everything at time t.
func _apply() -> void:
	var fade_at := zoom_at() + ZOOM_TIME - FADE_TIME * 0.6
	terrain_mat.set_shader_parameter("t", t)
	ocean_mat.set_shader_parameter("t", t)
	_place_camera()
	fade.color.a = clampf((t - fade_at) / FADE_TIME, 0.0, 1.0)
	overlay.t = t
	overlay.queue_redraw()


func _unhandled_input(event: InputEvent) -> void:
	if _inner:
		if event is InputEventKey and event.pressed:
			match event.keycode:
				KEY_SPACE: t = 0.0
				KEY_P: _inner.set_paper(not _inner.paper)
				KEY_RIGHT, KEY_LEFT:
					_inner.next_host(1 if event.keycode == KEY_RIGHT else -1)
					t = 0.0
		return
	if embedded:
		return
	if event is InputEventKey and event.pressed:
		if event.keycode == KEY_SPACE:
			t = 0.0
		elif event.keycode == KEY_P:
			set_paper(not paper)
		elif event.keycode == KEY_RIGHT or event.keycode == KEY_LEFT:
			var i := 0
			for k in stables.size():
				if stables[k]["id"] == host_id:
					i = k
			var step := 1 if event.keycode == KEY_RIGHT else -1
			host_id = str(stables[posmod(i + step, stables.size())]["id"])
			overlay.start(host_id)
			t = 0.0
