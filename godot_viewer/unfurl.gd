extends SubViewportContainer
## A 2D page (a banzuke sheet, a tegata, a map print, an ukiyo-e portrait: any
## texture, or a live page drawn each frame, set_page) shown as paper that
## unrolls flat, or rolls back up. A Control, so 2D scenes can lay it over
## themselves: it draws in a SubViewport of its own world (camera, one white
## light, transparent background), the page filling it when flat. The paper
## itself is unfurl_paper.gd (`paper`; styles, wear, timing are its), which 3D
## scenes use directly.
##
##   var u := Unfurl.new(); u.texture = tex; u.style = "kakejiku"; add_child(u)
##   u.unfurl()            # plays in real time, `finished` at the end
##   u.furl(0.8)
##   u.show_at(t, open_at[, close_at])   # or closed form on a show clock
##   u.progress = 0.4      # or set it outright

signal finished

const UnfurlPaper = preload("res://unfurl_paper.gd")
const STYLES := UnfurlPaper.STYLES

const FOV := 22.0
const MARGIN := 1.08         # the flat page's room in the view (rods and knobs added)

var paper: UnfurlPaper = UnfurlPaper.new()
var texture: Texture2D:
	get: return paper.texture
	set(v): paper.texture = v
var style: String:
	get: return paper.style
	set(v): paper.style = v
var wear: float:
	get: return paper.wear
	set(v): paper.wear = v
var progress: float:
	get: return paper.progress
	set(v): paper.progress = v
var mount: float:
	get: return paper.mount
	set(v):
		paper.mount = v
		paper.refresh()
var overrides: Dictionary:
	get: return paper.overrides
var tilt := Vector2(0.0, 0.0)          # degrees: pitch, yaw of the paper (a little 3D)
var duration := 0.0                    # s for unfurl(); 0: the style's
var playing := false
var play_from := 0.0                   # set_time's clock when the current play started
var furling := false

var source: SubViewport               # set_page()'s: the page drawn live
var scroll_reach := 0.06               # m: "scroll": room framed for each roll past the window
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
var _clock := 0.0
var _dur := 1.0


func _init() -> void:
	stretch = false     # the view is sized to screen pixels below, not to this Control's own units
	set_anchors_preset(Control.PRESET_FULL_RECT)
	mouse_filter = Control.MOUSE_FILTER_IGNORE


## The view's SubViewport hangs under a TextureRect that draws it over this Control: sized
## to the screen pixels the Control covers (`_fit_px`), so a window stretched by its content
## scale (the labs' 2x) shows the scroll at full resolution rather than its own units blown up.
var _view: TextureRect


func _ready() -> void:
	_view = TextureRect.new()
	_view.set_anchors_preset(Control.PRESET_FULL_RECT)
	_view.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	_view.stretch_mode = TextureRect.STRETCH_SCALE
	_view.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(_view)
	_vp = SubViewport.new()
	_vp.own_world_3d = true
	_vp.transparent_bg = true
	_vp.msaa_3d = Viewport.MSAA_4X
	_vp.render_target_update_mode = SubViewport.UPDATE_WHEN_PARENT_VISIBLE
	_view.add_child(_vp)
	_view.texture = _vp.get_texture()
	_fit_px()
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
	paper.refit.connect(_frame)
	_vp.add_child(paper)
	resized.connect(_frame)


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


## A poster view's page: `vp` (the scene's own page viewport) copied once it has
## drawn (`frames` on), mipmapped (no shimmer shrunk), then unrolled. Hidden till then.
func poster_from(vp: SubViewport, frames := 4) -> void:
	paper.visible = false
	for i in frames:
		await RenderingServer.frame_post_draw
	if not is_instance_valid(vp):
		return
	var img := vp.get_texture().get_image()
	img.generate_mipmaps()
	texture = ImageTexture.create_from_image(img)
	paper.visible = true
	unfurl()


func _hold_later(vp: SubViewport) -> void:
	for i in 3:
		await RenderingServer.frame_post_draw
	if is_instance_valid(vp):
		vp.render_target_update_mode = SubViewport.UPDATE_DISABLED


## Play from rolled up to flat.
func unfurl(secs := 0.0) -> void:
	_play(false, secs)


func furl(secs := 0.0) -> void:
	_play(true, secs)


## Closed form on a show clock: unrolling from `open_at`, rolling up from `close_at`.
func show_at(t: float, open_at: float, close_at := INF) -> void:
	playing = false
	progress = paper.progress_at(t, open_at, close_at, duration)


## Where a play started at `play_from` has got to at clock `t` (seconds).
func set_time(t: float) -> void:
	if furling:
		progress = 1.0 - UnfurlPaper.ease_in_out(clampf((t - play_from) / _dur, 0.0, 1.0))
	else:
		progress = paper.progress_at(t, play_from, INF, _dur)


func is_done(t: float) -> bool:
	return t - play_from >= _dur + (0.0 if furling else 0.6)


func _play(back: bool, secs: float) -> void:
	furling = back
	_dur = secs if secs > 0.0 else (duration if duration > 0.0 else (UnfurlPaper.CLOSE_SECS if back else paper.duration()))
	_clock = 0.0
	play_from = 0.0
	playing = true
	set_time(0.0)


## The view's pixels: this Control's size times every scale over it (its own and its parents',
## the canvas's, the window's content scale).
func _fit_px() -> void:
	if _vp == null:
		return
	var k := (get_viewport().get_final_transform() * get_global_transform_with_canvas()).get_scale().abs()
	var px := Vector2i((size * k).round()).max(Vector2i.ONE)
	if px != _vp.size:
		_vp.size = px


func _process(delta: float) -> void:
	_fit_px()
	if not playing:
		return
	_clock += delta
	set_time(_clock)
	if is_done(_clock):
		playing = false
		finished.emit()


## The camera's home: the flat page filling the view, MARGIN to spare.
func _frame() -> void:
	if _cam == null:
		return
	var cfg: Dictionary = paper.cfg
	if cfg.is_empty():
		return
	paper.rotation = Vector3(deg_to_rad(tilt.x), deg_to_rad(tilt.y), 0.0)
	var vs := size if size.x > 0.0 else Vector2(1280, 720)
	var half_v := tan(deg_to_rad(FOV) / 2.0)
	var axis: int = cfg["axis"]
	var extra := Vector2.ZERO        # the rods' knobs past the sides, the roll past the end(s)
	var shift := Vector2.ZERO        # the view's centre off the page's (one roll: past one end)
	if not cfg["rods"]:             # a loose curl stands well out of the page
		extra = Vector2(0.2, 0.2) * paper.page.y
	else:
		var reach := paper.core * 1.6
		var ends := 2.0 if cfg["split"] else 1.0
		extra = Vector2(0.08, ends * reach) if axis == 0 else Vector2(ends * reach, 0.08)
		if not cfg["split"]:
			shift = Vector2(0.0, -reach / 2.0) if axis == 0 else Vector2(reach / 2.0, 0.0)
	var box := paper.page + extra
	if cfg.get("scroll", false):     # the window and its two rolls, not the pads
		box.x = paper.page.x - 2.0 * paper.scroll_pad + 2.0 * scroll_reach
	var need_h := maxf(box.y, box.x * vs.y / maxf(vs.x, 1.0)) * MARGIN
	_home_look = Vector3(shift.x, shift.y, 0.0)
	_home_dist = need_h / 2.0 / half_v
	place_view()


## Refit after changing `tilt`.
func refresh() -> void:
	paper.refresh()


## The camera from view_yaw / pitch / zoom / pan round the fitted home.
func place_view() -> void:
	if _cam == null:
		return
	var d := _home_dist / maxf(view_zoom, 0.01)
	var off := Vector3(cos(view_pitch) * sin(view_yaw), -sin(view_pitch), cos(view_pitch) * cos(view_yaw)) * d
	var b := Basis.looking_at(-off, Vector3.UP)
	var look := _home_look + b.x * view_pan.x + b.y * view_pan.y
	_cam.position = look + off
	_cam.look_at(look, Vector3.UP)


## The page texture's pixel under screen point `p` (this Control's coordinates),
## on the paper's plane as it lies flat (the flat part's: on a roll it is off);
## Vector2(-1, -1) off the page.
func page_point(p: Vector2) -> Vector2:
	if _cam == null or texture == null:
		return Vector2(-1, -1)
	var vp_p := p * Vector2(_vp.size) / size
	var o := _cam.project_ray_origin(vp_p)
	var d := _cam.project_ray_normal(vp_p)
	var plane := Plane(paper.global_transform.basis.z, paper.global_position)
	var hit = plane.intersects_ray(o, d)
	if hit == null:
		return Vector2(-1, -1)
	var l: Vector3 = paper.to_local(hit)
	var uv := Vector2(l.x / paper.page.x + 0.5, 0.5 - l.y / paper.page.y)
	if uv.x < 0.0 or uv.x > 1.0 or uv.y < 0.0 or uv.y > 1.0:
		return Vector2(-1, -1)
	return uv * Vector2(texture.get_width(), texture.get_height())


## Where page texture pixel `px` lies on screen (this Control's coordinates), flat.
func screen_point(px: Vector2) -> Vector2:
	if _cam == null or texture == null:
		return px
	var uv := px / Vector2(texture.get_width(), texture.get_height())
	var l := Vector3((uv.x - 0.5) * paper.page.x, (0.5 - uv.y) * paper.page.y, 0.0)
	return _cam.unproject_position(paper.to_global(l)) * size / Vector2(_vp.size)


func reset_view() -> void:
	view_yaw = 0.0
	view_pitch = 0.0
	view_zoom = 1.0
	view_pan = Vector2.ZERO
	place_view()
