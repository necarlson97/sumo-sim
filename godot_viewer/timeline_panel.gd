extends SubViewportContainer
## The canon timeline's portrait panel (timeline_viewer.gd `--portraits`, on by
## default): a strip of the backdrop left of the scroll where the hovered line's
## face hangs. A wrestler's ukiyo-e portrait (ukiyoe_portrait.gd) unrolls as a
## hanging scroll (unfurl_paper.gd kakejiku) and their stat card (stat_card.gd)
## slides in under it as a paper card lying on the backdrop; a stable's
## stablemaster unrolls (the stable file's `master_wrestler` once that is a
## retired wrestler; until then the unknown figure under the master's name and the
## stable's symbol) over the stable's card (stable_card.gd). Hovering another
## line rolls the portrait up and slides the card away before the next comes;
## the last one stays while nothing is hovered.
##
## Its own 3D world (an orthographic camera straight on, the unfurl's sun, a
## backdrop plane that takes the papers' shadows); each page is drawn once in a
## SubViewport at PAGE_RES and copied mipmapped.

const UnfurlPaper = preload("res://unfurl_paper.gd")
const UkiyoePortrait = preload("res://ukiyoe_portrait.gd")
const StatCard = preload("res://stat_card.gd")
const StableCard = preload("res://stable_card.gd")
const Roster = preload("res://roster_data.gd")
const Style = preload("res://style.gd")

const WIDTH_K := 0.4          # the panel's width, a share of its height
const SCROLL_MIN := 0.34      # m: the scroll at least this tall (the card narrower if it must be)
const MARGIN := 0.045         # m round the papers (the panel is 1 m tall)
const MOUNT := 0.035          # the scroll's silk border, a share of its height
const MOUNT_SAT := 0.3        # ... in the stable's hue, muted
const MOUNT_VALUE := 0.5
const KNOB_ROOM := 0.03       # m more each side for the scroll's rod knobs
const GAP := 0.03             # m between the scroll's foot and the card
const ROD_ROOM := 0.03        # m over the scroll for its stick and under it for its rod
const PAGE_RES := 1.5         # page render px per px of the page's own size
const SWITCH_DELAY := 0.15    # s a hovered line must stay hovered before the panel turns to it
const OPEN_SECS := 1.1        # the scroll unrolling
const CLOSE_SECS := 0.35      # ... and rolling up
const CARD_DELAY := 0.35      # s after the scroll starts that the card starts sliding in
const SLIDE_SECS := 0.55
const LEAVE_SECS := 0.3
const CARD_Z := 0.025         # m the card lies over the backdrop (its shadow just off its edge)
const SCROLL_Z := 0.04        # m the scroll hangs in front of it
const SHADE := 0.3            # the backdrop's shade where a paper's shadow falls (times the sun's shadow_opacity)

var backdrop := Color("e4ddd2")
var bodies := {}              # museum_bodies.json "wrestlers" (the stat cards' portraits)

var _vp: SubViewport
var _cam: Camera3D
var _world: Node3D
var _pages: Node             # the page viewports (not under the container: it would show them)
var _clock := 0.0
var _want := ["", ""]        # [view, key] last asked for
var _want_t := 0.0
var _want_ctx := {}
var _shown := ["", ""]
var _cur = null               # the item showing (or coming): {key, scroll, card, open_at, close_at, ready}
var _items: Array = []


func _init() -> void:
	stretch = true
	mouse_filter = Control.MOUSE_FILTER_IGNORE


func _ready() -> void:
	_vp = SubViewport.new()
	_vp.own_world_3d = true
	_vp.msaa_3d = Viewport.MSAA_4X
	add_child(_vp)
	var env := WorldEnvironment.new()
	var e := Environment.new()
	e.background_mode = Environment.BG_COLOR
	e.background_color = backdrop
	e.ambient_light_source = Environment.AMBIENT_SOURCE_DISABLED
	e.tonemap_mode = Environment.TONE_MAPPER_LINEAR
	env.environment = e
	_vp.add_child(env)
	_cam = Camera3D.new()
	_cam.projection = Camera3D.PROJECTION_ORTHOGONAL
	_cam.size = 1.0
	_cam.position = Vector3(0, 0, 3)
	_cam.near = 0.1
	_cam.far = 10.0
	_vp.add_child(_cam)
	var sun := DirectionalLight3D.new()
	sun.rotation = Vector3(deg_to_rad(-35.0), deg_to_rad(-50.0), 0.0)     # unfurl.gd's: from the upper left, in front
	sun.shadow_enabled = true
	sun.shadow_opacity = 0.55
	sun.shadow_bias = 0.02        # unfurl.gd's (less, and a flat card's own shadow speckles it: look_shade's grain)
	sun.shadow_normal_bias = 0.6
	sun.directional_shadow_mode = DirectionalLight3D.SHADOW_ORTHOGONAL
	sun.directional_shadow_max_distance = 6.0
	_vp.add_child(sun)
	_world = Node3D.new()
	_vp.add_child(_world)
	var plane := MeshInstance3D.new()
	var pm := PlaneMesh.new()
	pm.size = Vector2(8, 8)
	pm.orientation = PlaneMesh.FACE_Z
	plane.mesh = pm
	var mat := ShaderMaterial.new()
	mat.shader = _backdrop_shader()
	mat.set_shader_parameter("colour", backdrop)
	mat.set_shader_parameter("shade", SHADE)
	plane.material_override = mat
	plane.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_world.add_child(plane)
	_pages = Node.new()
	add_child(_pages)


## The panel's width in px for a window `h` px tall.
static func width_for(h: float) -> float:
	return roundf(h * WIDTH_K)


## Turn to `key`'s line in `view` ("" clears the panel); a hovered line must hold SWITCH_DELAY.
## `ctx`: a stable card's moment (stable_card.gd).
func show_line(view: String, key: String, ctx := {}) -> void:
	if [view, key] == _want:
		return
	_want = [view, key]
	_want_ctx = ctx
	_want_t = _clock


func _process(delta: float) -> void:
	_clock += delta
	if _want != _shown and _clock - _want_t >= SWITCH_DELAY:
		_switch()
	var half_w := 0.5 * size.x / maxf(size.y, 1.0)
	for it in _items.duplicate():
		if it["close_at"] < INF and _clock > it["close_at"] + maxf(CLOSE_SECS, LEAVE_SECS) + 0.1:
			_drop(it)
			continue
		if not it["ready"]:
			continue
		var sc: UnfurlPaper = it["scroll"]
		sc.progress = sc.progress_at(_clock, it["open_at"], it["close_at"], OPEN_SECS, CLOSE_SECS)
		var card: UnfurlPaper = it["card"]
		var rest: Vector3 = it["card_at"]
		var s := UnfurlPaper.ease_in_out(clampf((_clock - it["open_at"] - CARD_DELAY) / SLIDE_SECS, 0.0, 1.0))
		var o := UnfurlPaper.ease_in_out(clampf((_clock - it["close_at"]) / LEAVE_SECS, 0.0, 1.0))
		var off := -half_w - card.page.x * 0.6 - absf(rest.x)      # wholly out to the left
		var p := rest + Vector3((1.0 - s) * (off - rest.x), (1.0 - s) * 0.04, 0.0)
		p += Vector3(o * (off - rest.x) * 0.9, -o * 0.12, 0.0)
		card.position = p
		card.rotation.z = (1.0 - s) * 0.22 + o * 0.3       # turned as it skids in, and away
		card.visible = s > 0.0 and o < 1.0


func _switch() -> void:
	_shown = _want.duplicate()
	var prev_close := -INF
	if _cur != null:
		_cur["close_at"] = _clock
		prev_close = _clock
		_cur = null
	var key: String = _shown[1]
	if key == "":
		return
	var it := {"key": key, "open_at": INF, "close_at": INF, "ready": false, "ctx": _want_ctx}
	_cur = it
	_items.append(it)
	_build(it, _shown[0], key, prev_close)


func _drop(it: Dictionary) -> void:
	_items.erase(it)
	for k in ["scroll", "card"]:
		if it.get(k) != null and is_instance_valid(it[k]):
			it[k].queue_free()


## The item's two pages, drawn, then copied mipmapped; it opens once both are in (after the
## previous one has rolled up).
func _build(it: Dictionary, view: String, key: String, prev_close: float) -> void:
	var portrait := UkiyoePortrait.new()
	var card: Control
	var home := Roster.load_entry("stables", key if view == "stables" else
		str(Roster.load_entry("wrestlers", key).get("stable", "")))
	if view == "stables":
		var st := home
		var master := str(st.get("master_wrestler", "")) if st.get("master_wrestler") != null else ""
		var shown := master != "" and FileAccess.file_exists(Roster.dir().path_join("ukiyoe/%s.png" % master))
		var who := {} if shown else {"shikona": str(st.get("master", "Unknown")), "shikona_kanji": str(st.get("master_kanji", ""))}
		portrait.ready.connect(func(): portrait.setup(master if shown else UkiyoePortrait.UNKNOWN_ID, who, st), CONNECT_ONE_SHOT)
		card = StableCard.new()
		card.ready.connect(func(): card.setup(key, it.get("ctx", {})), CONNECT_ONE_SHOT)
	else:
		var has_fig := FileAccess.file_exists(Roster.dir().path_join("ukiyoe/%s.png" % key))
		portrait.ready.connect(func(): portrait.setup(key if has_fig else UkiyoePortrait.UNKNOWN_ID), CONNECT_ONE_SHOT)
		card = StatCard.new()
		card.ready.connect(func(): _setup_stat_card(card, key), CONNECT_ONE_SHOT)
	var pv := _page(portrait, UkiyoePortrait.CARD, Vector2.ZERO)
	var cv := _page(card, Vector2(StatCard.W, 600), Vector2(10, 24))
	for i in 6:
		await RenderingServer.frame_post_draw
	if not is_instance_valid(self) or not _items.has(it):
		pv.queue_free()
		cv.queue_free()
		return
	# the card's height is known now: size its page to it and draw it again
	var ch: float = card.size.y
	cv.size = Vector2i((Vector2(StatCard.W + 20, ch + 24 + 10) * PAGE_RES).ceil())
	for i in 3:
		await RenderingServer.frame_post_draw
	if not _items.has(it):
		pv.queue_free()
		cv.queue_free()
		return
	var ptex := _copy(pv)
	var ctex := _copy(cv)
	pv.queue_free()
	cv.queue_free()

	# layout, in m (the panel 1 m tall): the card as wide as the panel, the scroll over it in the
	# height left (at least SCROLL_MIN), no wider than the panel either
	var aspect_p := float(ptex.get_width()) / ptex.get_height()
	var aspect_c := float(ctex.get_width()) / ctex.get_height()
	var half_w := 0.5 * size.x / maxf(size.y, 1.0)
	var avail := 1.0 - 2.0 * MARGIN - GAP - 2.0 * ROD_ROOM
	var chm := minf((2.0 * half_w - 2.0 * MARGIN) / aspect_c, avail - SCROLL_MIN)
	var ph := minf(avail - chm, (2.0 * half_w - 2.0 * (MARGIN + KNOB_ROOM)) / aspect_p)
	var top := 0.5 * (ph + chm + GAP + 2.0 * ROD_ROOM) - ROD_ROOM      # the stack centred
	var sc := UnfurlPaper.new()
	sc.style = "kakejiku"
	sc.page_height = ph
	sc.mount = MOUNT      # silk round the print: the top stick would hide the name along its top
	if home.has("hue"):
		sc.mount_color = Color.from_hsv(float(home["hue"]), MOUNT_SAT, MOUNT_VALUE)     # in the stable's hue
	sc.texture = ptex
	sc.position = Vector3(0.0, top - ph * 0.5, SCROLL_Z)
	_world.add_child(sc)
	var cp := UnfurlPaper.new()
	cp.style = "curl"
	cp.page_height = chm
	cp.texture = ctex
	cp.progress = 1.0
	cp.visible = false
	var card_at := Vector3(0.0, top - ph - ROD_ROOM - GAP - chm * 0.5, CARD_Z)
	cp.position = card_at
	_world.add_child(cp)
	it["scroll"] = sc
	it["card"] = cp
	it["card_at"] = card_at
	it["open_at"] = maxf(_clock, prev_close + CLOSE_SECS)
	it["ready"] = true
	sc.progress = 0.0


## A page drawn in its own SubViewport at PAGE_RES (`node` at `at` px, the page `px` big).
func _page(node: Control, px: Vector2, at: Vector2) -> SubViewport:
	var vp := SubViewport.new()
	vp.transparent_bg = true
	vp.own_world_3d = true
	vp.size = Vector2i((px * PAGE_RES).ceil()) if at == Vector2.ZERO else Vector2i(((px + at * 2.0) * PAGE_RES).ceil())
	vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	var holder := Control.new()
	holder.scale = Vector2.ONE * PAGE_RES
	holder.position = at * PAGE_RES
	holder.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vp.add_child(holder)
	holder.add_child(node)
	_pages.add_child(vp)
	return vp


## The page's picture, cropped to what was drawn (a card's margins left off), mipmapped.
static func _copy(vp: SubViewport) -> Texture2D:
	var img := vp.get_texture().get_image()
	var used := img.get_used_rect()
	if used.size.x > 0 and used.size.y > 0:
		img = img.get_region(used)
	img.generate_mipmaps()
	return ImageTexture.create_from_image(img)


## A roster wrestler's stat card, as the dohyo-iri builds one (museum_bodies.json's
## posed body for its portrait); no bout, so no stamina figure.
func _setup_stat_card(card, id: String) -> void:
	if bodies.is_empty():
		var path := Roster.dir().path_join("museum_bodies.json")
		if FileAccess.file_exists(path):
			var d = JSON.parse_string(FileAccess.get_file_as_string(path))
			if d is Dictionary:
				bodies = d.get("wrestlers", {})
	var entry: Dictionary = bodies.get(id, {})
	var data := {}
	var face := {"name": id}
	if not entry.is_empty():
		var geoms: Array = []
		for g in entry["geoms"]:
			geoms.append((g as Dictionary).duplicate(true))
		data = {"bodies": entry["bodies"], "geoms": geoms, "frames": [{"p": entry["p"], "q": entry["q"]}], "dt": 0.02}
		Style.recolor(data)
		face = entry["face"]
	card.setup(data, "a_", face, true)
	if card.stamina:
		card.stamina.visible = false


static func _backdrop_shader() -> Shader:
	var s := Shader.new()
	s.code = """
shader_type spatial;
render_mode cull_disabled;
uniform vec4 colour : source_color;
uniform float shade = 0.16;
void fragment() {
	ALBEDO = colour.rgb;
}
void light() {
	// flat: the backdrop's own colour where lit, `shade` darker in a paper's shadow
	DIFFUSE_LIGHT += mix(1.0 - shade, 1.0, ATTENUATION) * LIGHT_COLOR / PI;
}
"""
	return s
