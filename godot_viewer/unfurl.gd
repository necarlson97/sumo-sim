extends SubViewportContainer
## A 2D page (a banzuke sheet, a tegata, a map print, an ukiyo-e portrait: any
## texture) shown as paper that unrolls flat, or rolls back up. A Control, so 2D
## scenes can lay it over themselves: it draws in a SubViewport of its own world
## (camera, one white light, transparent background), the page filling it when flat.
##
## The bend is unfurl.gdshader's (closed form in `progress`); this node picks the
## style, places the rods on the roll, and times it:
##
##   var u := Unfurl.new(); u.texture = tex; u.style = "kakejiku"; add_child(u)
##   u.unfurl()            # plays in real time, `finished` at the end
##   u.furl(0.8)
##   u.set_time(t)         # or drive it from a show clock (play_from / furling set by unfurl())
##   u.progress = 0.4      # or set it outright
##
## Styles (`STYLES`): "kakejiku" a hanging scroll, unrolling downward from a top
## stick, a wooden rod with knobs at the roll's core; "makimono" a hand scroll,
## unrolling rightward; "split" a hand scroll from the middle out both ways;
## "curl" one loose curl springing flat (a card, a tegata). `wear` (0..1) frays
## the edges: a crisp cut wobbled by low-detail noise, with bites and tears.

signal finished

const Style = preload("res://style.gd")

const STYLES := {
	"kakejiku": {"axis": 0, "split": false, "core": 0.014, "thickness": 0.0025, "rods": true,
		"top": true, "duration": 1.6, "settle": 0.025},
	"makimono": {"axis": 1, "split": false, "core": 0.012, "thickness": 0.0025, "rods": true,
		"top": false, "duration": 2.0, "settle": 0.015},
	"split": {"axis": 1, "split": true, "core": 0.011, "thickness": 0.0025, "rods": true,
		"top": false, "duration": 1.6, "settle": 0.015},
	"curl": {"axis": 1, "split": false, "core": -1.0, "thickness": 0.0015, "rods": false,
		"top": false, "duration": 0.7, "settle": 0.0},
}
const STRIPS := 480          # mesh rows along the roll
const FOV := 22.0
const MARGIN := 1.08         # the flat page's room in the view (rods and knobs added)
const WOOD := Color("8a5a3c")
const KNOB := Color("3d3340")
const CURL_TURNS := 1.3      # "curl": how many times round the card goes, rolled up

var texture: Texture2D:
	set(v):
		texture = v
		if _mat:
			_mat.set_shader_parameter("art", v)
			_fit()
var style := "kakejiku":
	set(v):
		style = v
		if _mat:
			_apply_style()
var wear := 0.0:
	set(v):
		wear = v
		if _mat:
			_mat.set_shader_parameter("wear", v)
var progress := 0.0:
	set(v):
		progress = v
		if _mat:
			_place()
var tilt := Vector2(0.0, 0.0)          # degrees: pitch, yaw of the paper (a little 3D)
var mount := 0.0                       # share of the page height: a border of mount_color round the art (a kakejiku's silk); 0 none
var mount_color := Color("8c7a6b")
var back_color := Color(0.90, 0.87, 0.81)
var page_height := 1.0                 # m; the width follows the texture's aspect (plus the mount)
var duration := 0.0                    # s for unfurl(); 0: the style's
var playing := false
var play_from := 0.0                   # set_time's clock when the current play started
var furling := false
var overrides := {}                    # shader uniform -> value, on top of the style

var source: SubViewport               # set_page()'s: the page drawn live
# The view, on top of the fitted one (the flat page filling it): orbit round the
# page's centre, zoom (2: twice as close), pan (m, in the view's plane). place_view().
var view_yaw := 0.0
var view_pitch := 0.0
var view_zoom := 1.0
var view_pan := Vector2.ZERO
var _home_look := Vector3.ZERO
var _home_dist := 3.0

var _vp: SubViewport
var _cam: Camera3D
var _root: Node3D
var _paper: MeshInstance3D
var _mat: ShaderMaterial
var _rods: Array = []                  # [Node3D per roll]
var _top: MeshInstance3D
var _page := Vector2(0.75, 1.0)
var _cfg := {}
var _clock := 0.0
var _dur := 1.0


func _init() -> void:
	stretch = true
	set_anchors_preset(Control.PRESET_FULL_RECT)
	mouse_filter = Control.MOUSE_FILTER_IGNORE


func _ready() -> void:
	_vp = SubViewport.new()
	_vp.own_world_3d = true
	_vp.transparent_bg = true
	_vp.msaa_3d = Viewport.MSAA_4X
	add_child(_vp)
	var env := WorldEnvironment.new()
	var e := Environment.new()
	e.background_mode = Environment.BG_CLEAR_COLOR
	e.ambient_light_source = Environment.AMBIENT_SOURCE_DISABLED
	e.tonemap_mode = Environment.TONE_MAPPER_LINEAR
	env.environment = e
	_vp.add_child(env)
	_cam = Camera3D.new()
	_cam.fov = FOV
	_vp.add_child(_cam)
	var sun := DirectionalLight3D.new()
	sun.rotation = Vector3(deg_to_rad(-35.0), deg_to_rad(-50.0), 0.0)   # from the upper left, in front: a roll's right side in shade
	sun.light_energy = 1.0
	sun.shadow_enabled = true
	sun.shadow_opacity = 0.55
	sun.shadow_bias = 0.02
	sun.shadow_normal_bias = 0.6
	sun.directional_shadow_max_distance = 8.0
	_vp.add_child(sun)
	_root = Node3D.new()
	_vp.add_child(_root)
	_paper = MeshInstance3D.new()
	_mat = ShaderMaterial.new()
	_mat.shader = load("res://unfurl.gdshader")
	_mat.set_shader_parameter("art", texture)
	_mat.set_shader_parameter("wear", wear)
	_paper.material_override = _mat
	_paper.custom_aabb = AABB(Vector3(-4, -4, -1), Vector3(8, 8, 3))   # the vertices move
	_root.add_child(_paper)
	_apply_style()
	resized.connect(_fit)


## A live page: `node` (a Control, laid over the whole page, or a whole scene, a
## Node3D show such as world_map.tscn with `embedded`) drawn into a SubViewport of
## `px` pixels, its texture the paper's, so the page moves as it unrolls (a
## highlight sliding over the banzuke, the map's rides). `live` false: drawn a few
## frames, then held. Render near the size it shows at: the paper samples it
## without mipmaps, so a much bigger page shimmers when shrunk.
func set_page(node: Node, px: Vector2i, live := true) -> SubViewport:
	if source:
		source.get_parent().queue_free()
	var holder := Node.new()       # (not under the container itself: that would show it flat)
	holder.name = "PageSource"
	add_child(holder)
	source = SubViewport.new()
	source.size = px
	source.transparent_bg = true
	source.own_world_3d = true
	source.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	holder.add_child(source)
	if node is Control:     # sized outright: anchored to a SubViewport it came out at the window's stretch
		node.set_anchors_preset(Control.PRESET_TOP_LEFT)
		node.position = Vector2.ZERO
		node.size = Vector2(px)
	source.add_child(node)
	texture = source.get_texture()
	if not live:
		_hold_later(source)
	return source


func _hold_later(vp: SubViewport) -> void:
	for i in 3:
		await RenderingServer.frame_post_draw
	if is_instance_valid(vp):
		vp.render_target_update_mode = SubViewport.UPDATE_DISABLED


## Play from rolled up to flat (or from where it is now, if mid-furl).
func unfurl(secs := 0.0) -> void:
	_play(false, secs)


func furl(secs := 0.0) -> void:
	_play(true, secs)


## Where a play started at `play_from` has got to at clock `t` (seconds).
func set_time(t: float) -> void:
	var x := clampf((t - play_from) / _dur, 0.0, 1.0)
	if furling:
		progress = 1.0 - _ease_in_out(x)
	else:
		var p := 1.0 - pow(1.0 - x, 3.0)
		var after := t - play_from - _dur
		if after > 0.0:     # the rod bounces back a little off the end and settles
			p = 1.0 - _cfg.get("settle", 0.0) * exp(-after * 5.0) * absf(sin(after * 11.0))
		progress = p


func is_done(t: float) -> bool:
	return t - play_from >= _dur + (0.0 if furling else 0.6)


func _play(back: bool, secs: float) -> void:
	furling = back
	_dur = secs if secs > 0.0 else (duration if duration > 0.0 else _cfg.get("duration", 1.5))
	_clock = 0.0
	play_from = 0.0
	playing = true
	set_time(0.0)


func _process(delta: float) -> void:
	if not playing:
		return
	_clock += delta
	set_time(_clock)
	if is_done(_clock):
		playing = false
		finished.emit()


static func _ease_in_out(x: float) -> float:
	return 4.0 * x * x * x if x < 0.5 else 1.0 - pow(-2.0 * x + 2.0, 3.0) / 2.0


# ---------------------------------------------------------------------- building

func _apply_style() -> void:
	_cfg = STYLES.get(style, STYLES["kakejiku"])
	_fit()


## Page size from the texture, mesh, shader uniforms and rods for the style.
func _fit() -> void:
	if _mat == null:
		return
	var aspect := 0.75
	if texture:
		aspect = float(texture.get_width()) / maxf(1.0, texture.get_height())
	var m: float = mount * page_height
	var art_h := page_height - 2.0 * m
	_page = Vector2(art_h * aspect + 2.0 * m, page_height)
	var axis: int = _cfg["axis"]
	var span := _page.y if axis == 0 else _page.x
	var core: float = _cfg["core"]
	if core < 0.0:      # "curl": loose, CURL_TURNS round when rolled up
		core = span / (TAU * CURL_TURNS)
	var pm := PlaneMesh.new()
	pm.size = Vector2.ONE
	pm.subdivide_width = STRIPS if axis == 1 else 6
	pm.subdivide_depth = STRIPS if axis == 0 else 6
	_paper.mesh = pm
	var u := {
		"page": _page, "axis": axis, "split": _cfg["split"], "core": core,
		"thickness": _cfg["thickness"], "mount": m, "mount_color": mount_color,
		"back": back_color, "progress": progress,
	}
	for k in overrides:
		u[k] = overrides[k]
	for k in u:
		_mat.set_shader_parameter(k, u[k])
	_build_rods()
	_root.rotation = Vector3(deg_to_rad(tilt.x), deg_to_rad(tilt.y), 0.0)
	# The camera: the flat page fills the view, MARGIN to spare.
	var vs := size if size.x > 0.0 else Vector2(1280, 720)
	var half_v := tan(deg_to_rad(FOV) / 2.0)
	var extra := Vector2.ZERO        # the rods' knobs past the sides, the roll past the end(s)
	var shift := Vector2.ZERO        # the view's centre off the page's (one roll: past one end)
	if not _cfg["rods"]:             # a loose curl stands well out of the page
		extra = Vector2(0.2, 0.2) * page_height
	else:
		var reach := core * 1.6
		var ends := 2.0 if _cfg["split"] else 1.0
		extra = Vector2(0.08, ends * reach) if axis == 0 else Vector2(ends * reach, 0.08)
		if not _cfg["split"]:
			shift = Vector2(0.0, -reach / 2.0) if axis == 0 else Vector2(reach / 2.0, 0.0)
	var box := _page + extra
	var need_h := maxf(box.y, box.x * vs.y / maxf(vs.x, 1.0)) * MARGIN
	_home_look = Vector3(shift.x, shift.y, 0.0)
	_home_dist = need_h / 2.0 / half_v
	place_view()
	_place()


func _build_rods() -> void:
	for r in _rods:
		r.queue_free()
	_rods.clear()
	if _top:
		_top.queue_free()
		_top = null
	if not _cfg["rods"]:
		return
	var axis: int = _cfg["axis"]
	var across := _page.x if axis == 0 else _page.y
	var core: float = _mat.get_shader_parameter("core")
	for i in (2 if _cfg["split"] else 1):
		var rod := Node3D.new()
		var bar := MeshInstance3D.new()
		var cm := CylinderMesh.new()
		cm.top_radius = core * 0.92
		cm.bottom_radius = core * 0.92
		cm.height = across + 0.02
		bar.mesh = cm
		bar.material_override = Style.toon(WOOD, 0.004)
		rod.add_child(bar)
		for end in [-1.0, 1.0]:
			var knob := MeshInstance3D.new()
			var km := CylinderMesh.new()
			km.top_radius = core * 1.5
			km.bottom_radius = core * 1.5
			km.height = 0.035
			knob.mesh = km
			knob.position = Vector3(0, end * (across / 2.0 + 0.0275), 0)
			knob.material_override = Style.toon(KNOB, 0.004)
			rod.add_child(knob)
		if axis == 0:
			rod.rotation.z = PI / 2.0     # along x
		_root.add_child(rod)
		_rods.append(rod)
	if _cfg["top"]:       # the hanging scroll's top stick, flat against the page's head
		_top = MeshInstance3D.new()
		var bm := BoxMesh.new()
		bm.size = Vector3(_page.x + 0.01, 0.022, 0.012)
		_top.mesh = bm
		_top.position = Vector3(0, _page.y / 2.0 - 0.011, 0.007)
		_top.material_override = Style.toon(WOOD, 0.004)
		_root.add_child(_top)


## The camera from view_yaw / pitch / zoom / pan round the fitted home.
func place_view() -> void:
	if _cam == null:
		return
	var d := _home_dist / maxf(view_zoom, 0.01)
	var off := Vector3(cos(view_pitch) * sin(view_yaw), -sin(view_pitch), cos(view_pitch) * cos(view_yaw)) * d
	var basis := Basis.looking_at(-off, Vector3.UP)
	var look := _home_look + basis.x * view_pan.x + basis.y * view_pan.y
	_cam.position = look + off
	_cam.look_at(look, Vector3.UP)


func reset_view() -> void:
	view_yaw = 0.0
	view_pitch = 0.0
	view_zoom = 1.0
	view_pan = Vector2.ZERO
	place_view()


## The roll's centre for the current progress (unfurl.gdshader's maths).
func _place() -> void:
	_mat.set_shader_parameter("progress", progress)
	if _rods.is_empty():
		return
	var axis: int = _cfg["axis"]
	var split: bool = _cfg["split"]
	var span := _page.y if axis == 0 else _page.x
	var L := span * (0.5 if split else 1.0)
	var f := clampf(progress, 0.0, 1.0) * L
	var core: float = _mat.get_shader_parameter("core")
	var h: float = _mat.get_shader_parameter("thickness")
	var rf := sqrt(core * core + h * (L - f) / PI)
	for i in _rods.size():
		var dir := Vector3(0, -1, 0) if axis == 0 else Vector3(1, 0, 0)
		var start := Vector3(0, _page.y / 2.0, 0) if axis == 0 else Vector3(-_page.x / 2.0, 0, 0)
		if split:
			var side := -1.0 if i == 0 else 1.0
			dir *= side
			start = Vector3.ZERO
		_rods[i].position = start + dir * f + Vector3(0, 0, rf)
