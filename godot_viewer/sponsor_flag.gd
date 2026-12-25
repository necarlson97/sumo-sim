extends Node3D
## The kenshō-kin parade: before a bout with prize money on it, a yobidashi
## per sponsor carries their banner round the ring. Here: one yobidashi
## (yobidashi.gd) per string, evenly round a circle just outside the bales,
## facing out to the crowd and sidestepping round together once, each holding
## a banner (a pastel from Style.TRAIT_HUES). On its face, out to the crowd,
## the English in stacked capitals down the left (Yuji Syuku, ink; a word a
## column), the kanji down the right edge when there is any; the back is plain
## backing cloth, cream inside a BACK_BORDER of the banner's colour. (The face
## is drawn once into a texture, `_face`, and hung as paper like the posters,
## so it sways the same way.)
## Sponsors are "ENGLISH=漢字" (or just "ENGLISH"); with none given, `count`
## made-up ones from sponsors.gd, picked by the seed.
##
## By default (`banners` "posters") they carry the league's posters instead,
## each a hanging scroll on the crossbar (unfurl_paper.gd, kakejiku) that
## unrolls as its walker comes in front of the camera (the first during the
## opening hold), and rolls up, staggered, before the fade out: the world map's print, the English banzuke, the kanji banzuke, the
## picture banzuke, the ukiyo-e crowd banzuke (ukiyoe_crowd.gd) and the
## ukiyo-e portrait of the top of the order (poster_pages.gd
## draws them as the scene starts). `--banners=sponsors` (or any --flags) for
## the sponsors' banners.
##
##   godot --path godot_viewer res://sponsor_flag.tscn -- [--banners=posters|sponsors]
##       [--flags="KUMO SAKE=雲酒|CARP RICE|..."]
##       [--count=N] [--length=S] [--venue=ID|none] [--seed=N] [--crowd=...]
##       [--shot=F:\abs\out.png --at=S] [--yaw=RAD --pitch=RAD --dist=M]
##
## The banners sway (banner_sway.gd): each hangs from its crossbar, carried
## rigidly, its bottom bar pulled plumb by gravity, swinging and twisting a
## little with the walk's starts and stops, its trail through the air and a
## light breeze, against the pole at most; the page bends along it
## (UnfurlPaper.set_sway). Simulated once at the start (and when a poster's page
## arrives) and looked up, so it too lands anywhere in the clock. `--sway=0`
## hangs them straight off the crossbar.
##
## Like the dohyo-iri: fade in, a still moment, the lap (easing in and out),
## a still moment, fade out, then `finished`. `length` (--length, default
## LENGTH) is the whole scene, and the walking speed comes from it. The walk
## pulses: all slow to PULSE_SLOW as each walker passes in front of the camera,
## quicker between, the quick speed found so the walk fills what's left after
## the fades and holds (_build_walk). The first walker starts in front of the
## camera (--start=DEG elsewhere) and the walk is about one lap, set so a walker
## stands in front at the end too; the stride is stretched a little so it is a
## whole number of sidesteps (they stop with their feet together).
## `--pulse-log` prints the walk and each walker's pass.
## Everything is closed form in the scene's clock (set_time), so stills and
## the announcer's clocked shows (set_show_time) land anywhere.
##
## The ground is the replay viewer's: the bare dohyo, or a venue
## (venues/<ID>.tscn) with `--venue=ID` or `venue` set before _ready, lit by
## its own environment and filled by its crowd (crowd.gd, which reads this
## node's `replay`, `ground` and `play_time` as it would the viewer's: the
## replay here is an empty one, so they just sit and idle; `--crowd=` as in
## the viewer). The camera drifts slowly against the walkers' way round.
##
## Played on its own it loops; set `flags` (and `length`, `venue`) before
## adding it to the tree to use it inside something else.

signal finished

const Style = preload("res://style.gd")
const DohyoScene = preload("res://dohyo.tscn")
const DohyoShape = preload("res://dohyo_shape.gd")
const Yobidashi = preload("res://yobidashi.gd")
const Rig = preload("res://announcer_rig.gd")
const CrowdScript = preload("res://crowd.gd")
const Sponsors = preload("res://sponsors.gd")
const UnfurlPaper = preload("res://unfurl_paper.gd")
const BannerSway = preload("res://banner_sway.gd")
const PosterPages = preload("res://poster_pages.gd")
const FONT_FILE := preload("res://fonts/YujiSyuku-Regular.ttf")
const EMBOLDEN := 0.9          # the brush face's Latin is thin: thickened (FontVariation)

const LENGTH := 40.0           # s, the whole scene by default
const FADE := 0.8              # s each fade takes
const HOLD := 1.2              # s standing still after fading in, and before fading out
const RAMP := 2.5              # s to get up to speed, and to slow down again
const OUT := 0.45              # m from the tokudawara's outer edge to the walkers' circle
const SPACING := 0.95          # m of circle per walker, at least (the circle grows for more) ...
const EDGE_IN := 0.3           # ... but stays this far inside the mound's top edge
const POLE_R := 0.018
const POLE_BELOW := 0.45       # m of pole under the low hand
const POLE_ABOVE := 2.3        # m over it (the cloth's foot clears the head)
const BAR_OUT := 0.04          # m the crossbar reaches past each side of the cloth
const CLOTH := Vector2(0.62, 1.45)    # m wide, tall
const HINGE_OUT := 0.03        # m between the pole and the cloth (the cloth only ever swings further out)
const BACK_BORDER := 0.06      # m of the banner's colour round the backing on the rear
const BACKING := Color("f3ead3")    # the rear's cream backing cloth
const POLE_COLOR := Color("8a6a4a")
const TEXT_COLOR := Style.INK
const TEXT_FILL := Vector2(0.78, 0.88)    # share of the cloth's width / height the letters may take
const MAX_COLS := 3           # words side by side, at most (more: one column, a gap between words)
const FONT_PX := 96            # the letters' drawn size (Label3D font_size)
const ROW_TIGHT := 0.32        # share of a line's height taken out between rows (capitals, no descenders)
const KANJI_TIGHT := 0.12      # the same for the kanji column
const SPLIT_GAP := 0.6         # the least gap between the English and the kanji, in English columns
const FACE_PX := 800.0        # px a metre: the sponsor banner's face texture
const CAM_H := 3.0            # m: over the front rows' heads in a venue
const CAM_DIST := 7.0          # m from the ring's centre
const AIM := Vector3(0.0, 1.55, 0.0)
const CAM_TURN := -0.55        # rad the camera drifts round over the scene (against the walkers)
const COUNT := 6              # made-up sponsors when none are given
const POSTER_W := 0.8          # m: a poster scroll at most this wide (a landscape one shorter instead) ...
const POSTER_WIDE := {"map": 1.6}    # ... times this for these (the map's square, shown large)
const POSTER_STAGGER := 0.3    # s between one scroll rolling up and the next's (/ 2)
const PULSE_SLOW := 0.35       # the walk's speed, as a share of its quick one, with a walker dead in front of the camera ...
const PULSE_CORE := 0.1        # ... within this many m of the front ...
const PULSE_W := 0.8           # ... back to quick by this far (at most half the spacing)
const TABLE_DT := 1.0 / 120.0  # s between the walk table's rows

@export var flags: PackedStringArray = PackedStringArray()    # "ENGLISH=漢字" or "ENGLISH" each
@export var count := COUNT
@export var banners := "posters"    # "posters": the league's posters as scrolls; "sponsors": the flags
@export var length := LENGTH
@export var venue := ""        # venues/<id>.tscn, "" or "none": the bare dohyo

# what crowd.gd (and venue parts) read off their host, as from the replay viewer
var replay := {}
var ground: Node3D
var play_time := 0.0

var embedded := false          # an announcer show (set before _ready)
var shared_world := false
var show_args := PackedStringArray()

var walkers: Array = []        # {node, fig, hinge, a0}
var ring_r := 2.9
var stride := Yobidashi.STRIDE
var lap := 0.0                 # m walked in all (about once round: see _build_walk)
var v_max := 0.0               # m/s: the quick speed between the slow passes
var cam: Camera3D
var cam_yaw0 := PI * 0.5       # looking from +z, toward -z (north)
var a_start := 0.0             # the first walker's bearing at the start
var _walk_s := PackedFloat32Array()    # m walked, every TABLE_DT s of the scene ...
var _walk_v := PackedFloat32Array()    # ... and the speed, m/s
var cam_fixed := {}            # --yaw / --pitch / --dist
var fade_rect: ColorRect
var shot := {}
var rng := RandomNumberGenerator.new()
var font: FontVariation
var _seed := 3
var _t := 0.0
var _clocked := false
var _shot_frames := 0
var _pages: PosterPages        # posters: drawing them
var _pending := 0              # posters still being drawn
var sway := true               # --sway=0: hanging straight off the crossbar
var _pole_cache: Array = []    # the pole's transform in its walker's frame, every BannerSway.DT s
var start_deg := NAN           # --start: the first walker's bearing (degrees from +x toward +z); else in front of the camera


func _ready() -> void:
	var args := show_args if embedded else OS.get_cmdline_user_args()
	for arg in args:
		if arg.begins_with("--banners="):
			banners = arg.substr(10)
		elif arg.begins_with("--flags="):
			banners = "sponsors"
			flags = PackedStringArray(Array(arg.substr(8).split("|", false)).map(func(s): return s.strip_edges()))
		elif arg.begins_with("--count="):
			count = int(arg.substr(8))
		elif arg.begins_with("--length="):
			length = float(arg.substr(9))
		elif arg.begins_with("--venue="):
			venue = arg.substr(8)
		elif arg.begins_with("--seed="):
			_seed = int(arg.substr(7))
		elif arg.begins_with("--shot=") and not embedded:
			shot["path"] = arg.substr(7)
		elif arg.begins_with("--at=") and not embedded:
			shot["at"] = float(arg.substr(5))
		elif arg.begins_with("--yaw="):
			cam_fixed["yaw"] = float(arg.substr(6))
		elif arg.begins_with("--pitch="):
			cam_fixed["pitch"] = float(arg.substr(8))
		elif arg.begins_with("--dist="):
			cam_fixed["dist"] = float(arg.substr(7))
		elif arg == "--sway=0":
			sway = false
		elif arg.begins_with("--start="):
			start_deg = float(arg.substr(8))
		elif arg.begins_with("--look="):
			var v := arg.substr(7).split(",")
			cam_fixed["look"] = Vector3(float(v[0]), float(v[1]), float(v[2]))
	if banners == "posters" and flags.is_empty():
		for k in PosterPages.KINDS:
			if PosterPages.available(k):
				flags.append(k)
	if flags.is_empty():
		banners = "sponsors"
		for p in Sponsors.pick(maxi(count, 1), _seed):
			flags.append("%s=%s" % p)
	length = maxf(length, 2.0 * (FADE + HOLD + RAMP))
	font = FontVariation.new()
	font.base_font = FONT_FILE
	font.variation_embolden = EMBOLDEN
	rng.seed = _seed
	_build_ground()
	_build_walkers()
	_build_camera()
	_build_fade()
	set_time(0.0)


# ---------------------------------------------------------------------- world

func _build_ground() -> void:
	var radius := DohyoShape.value("ring_radius")
	# an empty replay on the dohyo: no bodies, one frame (crowd.gd sits it out)
	replay = {"dohyo": true, "bodies": [], "geoms": [], "frames": [{"p": [], "q": []}],
		"dt": 0.02, "ring_radius": radius, "meta": {}}
	if shared_world:
		return
	var vid := "" if venue == "none" else venue
	if vid != "" and not ResourceLoader.exists("res://venues/%s.tscn" % vid):
		push_warning("no venue %s" % vid)
		vid = ""
	ground = (load("res://venues/%s.tscn" % vid) if vid != "" else DohyoScene).instantiate()
	add_child(ground)
	ground.setup(radius)
	var env := WorldEnvironment.new()
	if ground.has_method("environment"):
		env.environment = ground.environment()
		ground.key_light()
	else:
		env.environment = Style.environment()
		add_child(Style.sun())
	add_child(env)
	if ground.has_method("plan"):
		ground.plan(replay, {}, [])
	var crowd = CrowdScript.new()
	crowd.name = "Crowd"
	add_child(crowd)


func _build_camera() -> void:
	cam = Camera3D.new()
	cam.fov = 50.0
	add_child(cam)


func _build_fade() -> void:
	if shared_world:
		return
	var ui := CanvasLayer.new()
	ui.layer = 2
	add_child(ui)
	fade_rect = ColorRect.new()
	fade_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	fade_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var c := Style.PAPER
	if ground and ground.has_method("environment"):
		c = ground.environment().background_color
	fade_rect.color = Color(c, 1.0)
	ui.add_child(fade_rect)


# ---------------------------------------------------------------------- walkers

func _build_walkers() -> void:
	var n := flags.size()
	var bale_out := DohyoShape.value("ring_radius") + 2.0 * DohyoShape.value("bale_radius") + DohyoShape.value("tokudawara_out")
	ring_r = clampf(n * SPACING / TAU, bale_out + OUT, DohyoShape.value("clay_top_half") - EDGE_IN)
	ring_r = maxf(ring_r, bale_out + OUT)
	var hues: Array = Style.TRAIT_HUES.duplicate()
	var off := rng.randi() % hues.size()
	rng.randf()                # (was the random start: drawn still, so the hues and sway phases stay as they were)
	a_start = _cam_yaw(0.0)    # the first walker in front of the camera
	if not is_nan(start_deg):
		a_start = deg_to_rad(start_deg)
	_build_walk(n)
	for i in n:
		var node := Node3D.new()
		add_child(node)
		var fig = Yobidashi.new()
		fig.dress_seed(_seed * 101 + i)
		node.add_child(fig)
		fig.blink_until(length + 10.0)
		var pole := _build_poster(node, flags[i]) if banners == "posters" else _build_banner(node, flags[i], hues[(i + off) % hues.size()])
		walkers.append({"node": node, "fig": fig, "pole": pole, "hinge": pole.get_node("Hinge"),
			"a0": a_start + TAU * i / n, "phase": rng.randf() * TAU, "i": i, "kind": flags[i],
			"paper": pole.get_node_or_null("Hinge/Paper"), "sway": null})
	var unroll: float = UnfurlPaper.STYLES["kakejiku"]["duration"]
	for k in walkers:          # a scroll unrolls as its walker comes in front of the camera, across the slow pass
		k["front"] = _front_time(k["a0"])
		k["open"] = maxf(k["front"] - 0.5 * unroll, FADE + 0.3)
	if "--pulse-log" in OS.get_cmdline_user_args():
		_log_walk()
	if banners == "posters":
		_pages = PosterPages.new()
		add_child(_pages)
		_pages.made.connect(_on_page)
		_pending = n
		for k in flags:
			_pages.make(k)
	else:
		for k in walkers:
			_simulate(k)


## A poster drawn: onto its scroll.
func _on_page(kind: String, tex: Texture2D) -> void:
	_pending -= 1
	for w in walkers:
		if w["kind"] == kind and w["paper"] and tex:
			w["paper"].texture = tex
			w["paper"].visible = true
			_simulate(w)
	set_time(_t)


## The pole and crossbar, with a hanging scroll (unfurl_paper.gd) under the bar,
## its page to come (_on_page). Returns the pole node.
func _build_poster(parent: Node3D, kind: String) -> Node3D:
	var w: float = POSTER_W * float(POSTER_WIDE.get(kind, 1.0))
	var pole := Node3D.new()
	parent.add_child(pole)
	var stick := MeshInstance3D.new()
	stick.mesh = Style.round_cylinder(POLE_R, POLE_BELOW + POLE_ABOVE, 0.0, 10)     # (its hull wraps the caps)
	stick.material_override = Style.toon(POLE_COLOR)
	stick.position.y = (POLE_ABOVE - POLE_BELOW) * 0.5
	pole.add_child(stick)
	var hinge := Node3D.new()
	hinge.name = "Hinge"
	hinge.position = Vector3(0, POLE_ABOVE - 0.05, POLE_R + HINGE_OUT)
	pole.add_child(hinge)
	var bar := MeshInstance3D.new()
	bar.mesh = Style.round_cylinder(POLE_R * 0.8, w + 2.0 * BAR_OUT, 0.0, 8)
	bar.material_override = Style.toon(POLE_COLOR)
	bar.rotation.z = PI * 0.5
	hinge.add_child(bar)
	var paper := _hang_paper(hinge, maxf(CLOTH.y, w), w)
	paper.visible = false          # till its page is drawn
	return pole


## A kakejiku's paper hung under the crossbar (`hinge`), its top centre at
## (0, -POLE_R, POLE_R) there (what BannerSway's pivot follows).
func _hang_paper(hinge: Node3D, tall: float, wide: float) -> Node3D:
	var paper := UnfurlPaper.new()
	paper.name = "Paper"
	paper.style = "kakejiku"
	paper.page_height = tall
	paper.max_width = wide
	paper.top_stick = false        # the crossbar holds it
	paper.refit.connect(func(): paper.position = Vector3(0.0, -paper.page.y * 0.5 - POLE_R, POLE_R))
	hinge.add_child(paper)
	return paper


## The pole, crossbar and cloth for `text`, under the walker's node; the pole
## node is placed each frame from the hands. Returns the pole node.
func _build_banner(parent: Node3D, text: String, bg: Color) -> Node3D:
	var pole := Node3D.new()
	parent.add_child(pole)
	var stick := MeshInstance3D.new()
	stick.mesh = Style.round_cylinder(POLE_R, POLE_BELOW + POLE_ABOVE, 0.0, 10)     # (its hull wraps the caps)
	stick.material_override = Style.toon(POLE_COLOR)
	stick.position.y = (POLE_ABOVE - POLE_BELOW) * 0.5
	pole.add_child(stick)
	var hinge := Node3D.new()
	hinge.name = "Hinge"
	hinge.position = Vector3(0, POLE_ABOVE - 0.05, POLE_R + HINGE_OUT)
	pole.add_child(hinge)
	var bar := MeshInstance3D.new()
	bar.mesh = Style.round_cylinder(POLE_R * 0.8, CLOTH.x + 2.0 * BAR_OUT, 0.0, 8)
	bar.material_override = Style.toon(POLE_COLOR)
	bar.rotation.z = PI * 0.5
	hinge.add_child(bar)
	# the face drawn once, then hung as paper; the rear, plain backing cloth inside a border
	var paper := _hang_paper(hinge, CLOTH.y, CLOTH.x)
	paper.overrides = {"back_edge": bg, "back_border": BACK_BORDER}
	paper.back_color = BACKING
	paper.progress = 1.0
	var parts := text.split("=", true, 1)
	paper.texture = _face(bg, parts[0].strip_edges(), parts[1].strip_edges() if parts.size() > 1 else "")
	return pole


## The banner's face, `bg` with the lettering on it, CLOTH sized: drawn once in
## a viewport of its own (an orthographic camera on the Label3Ds).
func _face(bg: Color, english: String, kanji: String) -> Texture2D:
	var vp := SubViewport.new()
	vp.size = Vector2i(roundi(CLOTH.x * FACE_PX), roundi(CLOTH.y * FACE_PX))
	vp.own_world_3d = true
	vp.msaa_3d = Viewport.MSAA_4X
	vp.render_target_update_mode = SubViewport.UPDATE_ONCE
	add_child(vp)
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = bg
	env.tonemap_mode = Environment.TONE_MAPPER_LINEAR
	var we := WorldEnvironment.new()
	we.environment = env
	vp.add_child(we)
	var c := Camera3D.new()
	c.projection = Camera3D.PROJECTION_ORTHOGONAL
	c.keep_aspect = Camera3D.KEEP_HEIGHT
	c.size = CLOTH.y
	c.position = Vector3(0, 0, 1)
	vp.add_child(c)
	for l in _lettering(english, kanji):
		vp.add_child(l)
	return vp.get_texture()


## Steps walker `k`'s banner sway over the whole scene (BannerSway), its paper
## as it is now (a poster's once its page is in).
func _simulate(k: Dictionary) -> void:
	var paper = k["paper"]
	if not sway or paper == null:
		return
	var hinge: Node3D = k["hinge"]
	var a0: float = k["a0"]
	var top := hinge.transform * Transform3D(Basis(), Vector3(0.0, -POLE_R, POLE_R))
	var pivot := func(t: float) -> Transform3D: return _node_xf(a0, t) * _pole_at(t) * top
	var clear := POLE_R + HINGE_OUT - 0.003
	var t0 := Time.get_ticks_usec()
	k["sway"] = BannerSway.simulate(pivot, length, paper.page.y, paper.page.x, clear, float(k["phase"]))
	if "--sway-log" in OS.get_cmdline_user_args():
		print("sway %d simulated in %.0f ms" % [k["i"], (Time.get_ticks_usec() - t0) / 1000.0])
	if "--sway-log" in OS.get_cmdline_user_args():     # each walker's sway, every second
		for i in int(length) + 1:
			var r: Array = k["sway"].at(float(i))
			print("sway %d t=%d u1=%s u2=%s tw=%.3f" % [k["i"], i, r[0], r[1], r[2]])


## The face's lettering, centred on the cloth (+Z face): the English as
## stacked capitals, a word a column left to right (up to MAX_COLS words; more,
## one column with a blank row between words), and the kanji in one column. With
## both, the English keeps to the left edge and the kanji to the right; the
## English alone is centred. One letter size for all, the most that fits.
func _lettering(english: String, kanji: String) -> Array:
	var words := Array(english.to_upper().split(" ", false))
	var cols: Array = words if words.size() <= MAX_COLS else [" ".join(words)]
	var h := font.get_height(FONT_PX)
	var row := h * (1.0 - ROW_TIGHT)
	var krow := h * (1.0 - KANJI_TIGHT)
	var rows := 0
	var col_w := 0.0
	for c in cols:
		rows = maxi(rows, (c as String).length())
		for ch in (c as String):
			col_w = maxf(col_w, font.get_string_size(ch, HORIZONTAL_ALIGNMENT_LEFT, -1, FONT_PX).x)
	var gap := 0.3 * col_w
	var eng_w := cols.size() * col_w + (cols.size() - 1) * gap if not cols.is_empty() else 0.0
	var tall := h + (rows - 1) * row if rows > 0 else 0.0
	var kan_w := 0.0
	for ch in kanji:
		kan_w = maxf(kan_w, font.get_string_size(ch, HORIZONTAL_ALIGNMENT_LEFT, -1, FONT_PX).x)
	if kanji != "":
		tall = maxf(tall, h + (kanji.length() - 1) * krow)
	var wide := eng_w + (SPLIT_GAP * col_w + kan_w if kanji != "" else 0.0)
	var px := minf(CLOTH.y * TEXT_FILL.y / tall, CLOTH.x * TEXT_FILL.x / wide)
	var inner := CLOTH.x * TEXT_FILL.x                  # m the lettering may span
	var left := -inner * 0.5 if kanji != "" else -eng_w * px * 0.5
	var out: Array = []
	for k in cols.size():
		var l := _column(cols[k], px, -ROW_TIGHT * h, tall)
		l.position.x = left + (col_w * 0.5 + k * (col_w + gap)) * px
		out.append(l)
	if kanji != "":
		var l := _column(kanji, px, -KANJI_TIGHT * h, tall)
		l.position.x = inner * 0.5 - kan_w * 0.5 * px
		out.append(l)
	return out


## One column: `s` a letter a row, top-aligned at the lettering's top.
func _column(s: String, px: float, spacing: float, tall: float) -> Label3D:
	var l := Label3D.new()
	var letters := PackedStringArray()
	for ch in s:
		letters.append(ch)
	l.text = "\n".join(letters)
	l.font = font
	l.font_size = FONT_PX
	l.pixel_size = px
	l.line_spacing = spacing
	l.modulate = TEXT_COLOR
	l.outline_size = 0
	l.double_sided = false
	l.alpha_cut = Label3D.ALPHA_CUT_DISCARD
	l.texture_filter = BaseMaterial3D.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS
	l.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	l.vertical_alignment = VERTICAL_ALIGNMENT_TOP     # short columns start at the top
	l.position.y = tall * 0.5 * px
	return l


# ---------------------------------------------------------------------- clock

## m walked (and speed, m/s) at `t` into the scene, from the walk table.
func _walked(t: float) -> Vector2:
	var x := clampf(t / TABLE_DT, 0.0, _walk_s.size() - 1.0)
	var i := mini(int(x), _walk_s.size() - 2)
	var f := x - i
	return Vector2(lerpf(_walk_s[i], _walk_s[i + 1], f), lerpf(_walk_v[i], _walk_v[i + 1], f))


func _walk_time() -> float:
	return length - 2.0 * (FADE + HOLD)


## The camera's yaw at `t` (its bearing from the ring's centre): drifting
## against the walkers over the scene.
func _cam_yaw(t: float) -> float:
	return float(cam_fixed.get("yaw", cam_yaw0 + CAM_TURN * smoothstep(0.0, 1.0, clampf(t / length, 0.0, 1.0))))


## The walk, `n` walkers evenly round: still, easing up, a pulse (slowing to
## PULSE_SLOW as each walker passes in front of the camera, quicker between),
## easing down, still. The quick speed is found so the walk ends when it did,
## and the distance is about one lap, set so a walker stands in front of the
## camera at the end too (the camera's drift counted). Integrated once into
## _walk_s / _walk_v; everything after looks it up.
func _build_walk(n: int) -> void:
	var gap := TAU / maxf(n, 1.0)
	var t0 := FADE + HOLD
	var t1 := length - FADE - HOLD
	var u0 := a_start - _cam_yaw(t0)                  # the first walker's bearing from the front as the walk starts
	var drift := _cam_yaw(t0) - _cam_yaw(t1)          # the front's turn against them over the walk
	var turn := gap * roundf((u0 + TAU + drift) / gap) - u0 - drift
	if turn <= 0.0:
		turn += gap
	lap = turn * ring_r
	stride = lap / maxf(round(lap / Yobidashi.STRIDE), 1.0)
	# the quick speed (bisected: the distance walked grows with it)
	var lo := 0.0
	var hi := lap / _walk_time()
	while _integrate(hi, n, 1.0 / 60.0, false) < lap:
		hi *= 2.0
	for _k in 24:
		var mid := 0.5 * (lo + hi)
		if _integrate(mid, n, 1.0 / 60.0, false) < lap:
			lo = mid
		else:
			hi = mid
	v_max = 0.5 * (lo + hi)
	var got := _integrate(v_max, n, TABLE_DT, true)
	var k := lap / got                                # the last trim, so the lap ends exactly
	for i in _walk_s.size():
		_walk_s[i] *= k
		_walk_v[i] *= k
	v_max *= k


## Steps the walk at quick speed `v` (midpoint rule, `dt`); m walked in all.
## `keep`: into the table.
func _integrate(v: float, n: int, dt: float, keep: bool) -> float:
	var steps := int(ceil(length / dt)) + 1
	if keep:
		_walk_s.resize(steps)
		_walk_v.resize(steps)
	var s := 0.0
	for i in steps:
		var t := i * dt
		var sv := v * _pace(t, s, n)
		if keep:
			_walk_s[i] = s
			_walk_v[i] = sv
		var mid := v * _pace(t + 0.5 * dt, s + 0.5 * dt * sv, n)
		s += mid * dt
	return _walk_s[steps - 1] if keep else s


## The walk's speed at `t`, `s` m walked, as a share of the quick speed: the
## ease up and down times the pulse.
func _pace(t: float, s: float, n: int) -> float:
	var tw := _walk_time()
	var tau := t - FADE - HOLD
	if tau <= 0.0 or tau >= tw:
		return 0.0
	var ease := smoothstep(0.0, 1.0, minf(minf(tau, tw - tau) / RAMP, 1.0))
	var gap := TAU / maxf(n, 1.0)
	var u := a_start + s / ring_r - _cam_yaw(t)     # the first walker's bearing from the front
	var m := absf(u - gap * roundf(u / gap)) * ring_r # m from the front to the nearest walker
	var w := minf(PULSE_W, 0.5 * gap * ring_r)
	var core := minf(PULSE_CORE, 0.5 * w)
	return ease * lerpf(PULSE_SLOW, 1.0, smoothstep(core, w, m))


## s into the scene when the walker who started at bearing `a0` first stands
## in front of the camera (0: there from the start); never: when it comes
## nearest.
func _front_time(a0: float) -> float:
	var u_start := a0 - _cam_yaw(0.0)
	var target := TAU * ceilf((u_start - 1e-4) / TAU)
	var best := 0.0
	var best_c := -2.0
	var prev := u_start
	for i in _walk_s.size():
		var t := i * TABLE_DT
		var u := a0 + _walk_s[i] / ring_r - _cam_yaw(t)
		if u >= target:
			if i == 0:
				return 0.0
			return (i - 1 + (target - prev) / maxf(u - prev, 1e-9)) * TABLE_DT
		if cos(u) > best_c:
			best_c = cos(u)
			best = t
		prev = u
	return best


## --pulse-log: the walk's numbers and each walker's pass in front.
func _log_walk() -> void:
	print("walk: %d walkers, r %.2f m, %.2f m (%.3f laps), stride %.3f m, quick %.2f m/s" % [
		walkers.size(), ring_r, lap, lap / (TAU * ring_r), stride, v_max])
	for k in walkers:
		print("  walker %d: in front at %.2f s, unrolls at %.2f s" % [k["i"], k["front"], k["open"]])
	var line := ""
	for i in int(length) + 1:
		line += "%.2f " % _walked(float(i)).y
	print("  speed each s: ", line)


func show_length() -> float:
	return length


## Everything at `t` s into the scene.
func set_time(t: float) -> void:
	_t = t
	play_time = t
	var w := _walked(t)
	var dir := -1.0            # round the way the angle grows: to their right
	var pose := Yobidashi.walk_pose(w.x, dir, stride)
	for k in walkers:
		var node: Node3D = k["node"]
		node.transform = _node_xf(k["a0"], t)
		var fig = k["fig"]
		fig.set_pose(pose)
		if fig.face:
			fig.face.update(t)
		var pole: Node3D = k["pole"]
		pole.transform = _pole_from(fig.grips())
		var paper = k["paper"]
		if paper and k["sway"]:
			paper.set_sway(k["sway"].at(t))
		if paper and banners == "posters":     # unrolling as each comes in front of the camera, rolling up before the fade out
			var i: int = k["i"]
			paper.progress = paper.progress_at(t, float(k["open"]),
				length - FADE - HOLD - 0.5 - POSTER_STAGGER * 0.5 * i)
	_place_camera(t)
	if fade_rect:
		var a := 0.0
		if t < FADE:
			a = 1.0 - t / FADE
		elif t > length - FADE:
			a = clampf((t - (length - FADE)) / FADE, 0.0, 1.0)
		fade_rect.color.a = a
	if ground and ground.has_method("update"):
		ground.update(t)


## Walker frame at `t` (out from the ring's centre on z, up y) for a walker
## that started at bearing `a0`.
func _node_xf(a0: float, t: float) -> Transform3D:
	var a := a0 + _walked(t).x / ring_r
	var out := Vector3(cos(a), 0.0, sin(a))
	return Transform3D(Basis(Vector3.UP.cross(out), Vector3.UP, out), out * ring_r)


## The pole in its walker's frame from the grips [low, high]: from the low hand,
## leaning toward the high one, +X (their left) square to it.
static func _pole_from(g: Array) -> Transform3D:
	var axis: Vector3 = ((g[1] as Vector3) - (g[0] as Vector3)).normalized().lerp(Vector3.UP, 0.6).normalized()
	var x := axis.cross(Vector3.BACK).normalized()
	return Transform3D(Basis(x, axis, x.cross(axis)), g[0])


## The pole in its walker's frame at `t` (the walk's pose is everyone's), from a
## cache at BannerSway's step.
func _pole_at(t: float) -> Transform3D:
	if _pole_cache.is_empty():
		var fig = walkers[0]["fig"]
		var keep: PackedVector3Array = fig.pose
		var n := int(ceil(length / BannerSway.DT)) + 2
		_pole_cache.resize(n)
		for i in n:
			fig.pose = Yobidashi.walk_pose(_walked(i * BannerSway.DT).x, -1.0, stride)
			_pole_cache[i] = _pole_from(fig.grips())
		fig.pose = keep
	return _pole_cache[clampi(roundi(t / BannerSway.DT), 0, _pole_cache.size() - 1)]


func _place_camera(t: float) -> void:
	var yaw := _cam_yaw(t)
	var dir := Vector3(cos(yaw), 0.0, sin(yaw))
	var eye := dir * CAM_DIST + Vector3.UP * CAM_H
	var aim: Vector3 = cam_fixed.get("look", AIM)
	if cam_fixed.has("pitch") or cam_fixed.has("dist") or cam_fixed.has("look"):
		var d: float = cam_fixed.get("dist", AIM.distance_to(eye))
		var p: float = cam_fixed.get("pitch", asin((eye.y - AIM.y) / AIM.distance_to(eye)))
		eye = aim + (dir * cos(p) + Vector3.UP * sin(p)) * d
	cam.position = eye
	cam.look_at(aim, Vector3.UP)


## Clocked by the announcer (a show): no running ourselves.
func set_show_time(t: float) -> void:
	_clocked = true
	set_time(fposmod(t, length))


func _process(delta: float) -> void:
	if _clocked or embedded:
		return
	if not shot.is_empty():
		# straight to the moment, then a few frames there (the crowd, a venue's fog settle)
		set_time(float(shot.get("at", length * 0.5)))
		if _pending > 0:      # (the posters still drawing)
			return
		_shot_frames += 1
		if _shot_frames >= 12:
			DirAccess.make_dir_recursive_absolute((shot["path"] as String).get_base_dir())
			get_viewport().get_texture().get_image().save_png(shot["path"])
			get_tree().quit()
		return
	var t := _t + delta
	if t >= length:
		finished.emit()
		if get_tree().current_scene == self:
			t = 0.0
		else:
			t = length
	set_time(t)
