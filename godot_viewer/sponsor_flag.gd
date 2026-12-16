extends Node3D
## The kenshō-kin parade: before a bout with prize money on it, a yobidashi
## per sponsor carries their banner round the ring. Here: one yobidashi
## (yobidashi.gd) per string, evenly round a circle just outside the bales,
## facing out to the crowd and sidestepping round together once, each holding
## a banner (a pastel from Style.TRAIT_HUES). On its face, out to the crowd,
## the English in stacked capitals down the left (Yuji Syuku, ink; a word a
## column), the kanji down the right edge when there is any; the back is plain
## backing cloth, cream inside a BACK_BORDER of the banner's colour.
## Sponsors are "ENGLISH=漢字" (or just "ENGLISH"); with none given, `count`
## made-up ones from sponsors.gd, picked by the seed.
##
## By default (`banners` "posters") they carry the league's posters instead,
## each a hanging scroll on the crossbar (unfurl_paper.gd, kakejiku) that
## unrolls after the fade in, one after another, and rolls up before the fade
## out: the world map's print, the English banzuke, the kanji banzuke, the
## picture banzuke, the ukiyo-e crowd banzuke (if scripts\ukiyoe_crowd.py has
## made one) and the ukiyo-e portrait of the top of the order (poster_pages.gd
## draws them as the scene starts). `--banners=sponsors` (or any --flags) for
## the sponsors' banners.
##
##   godot --path godot_viewer res://sponsor_flag.tscn -- [--banners=posters|sponsors]
##       [--flags="KUMO SAKE=雲酒|CARP RICE|..."]
##       [--count=N] [--length=S] [--venue=ID|none] [--seed=N] [--crowd=...]
##       [--shot=F:\abs\out.png --at=S] [--yaw=RAD --pitch=RAD --dist=M]
##
## Like the dohyo-iri: fade in, a still moment, the lap (easing in and out),
## a still moment, fade out, then `finished`. `length` (--length, default
## LENGTH) is the whole scene, and the walking speed comes from it: one lap in
## what's left after the fades and holds, the stride stretched a little so the
## lap is a whole number of sidesteps (they stop with their feet together).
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
const CLOTH_T := 0.012         # m thick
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
const TRAIL := 0.07            # rad the cloth trails at full speed
const FLUTTER := 0.025         # rad of idle sway
const CAM_H := 3.0            # m: over the front rows' heads in a venue
const CAM_DIST := 7.0          # m from the ring's centre
const AIM := Vector3(0.0, 1.55, 0.0)
const CAM_TURN := -0.55        # rad the camera drifts round over the scene (against the walkers)
const COUNT := 6              # made-up sponsors when none are given
const POSTER_W := 0.8          # m: a poster scroll at most this wide (a landscape one shorter instead)
const POSTER_STAGGER := 0.3    # s between one scroll unrolling and the next's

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
var lap := 0.0                 # m walked in all
var v_max := 0.0
var cam: Camera3D
var cam_yaw0 := 0.0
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
var start_deg := NAN           # --start: the first walker's bearing (degrees from +x toward +z); else random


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
	cam_yaw0 = PI * 0.5        # looking from +z, toward -z (north)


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
	lap = TAU * ring_r
	stride = lap / maxf(round(lap / Yobidashi.STRIDE), 1.0)
	v_max = lap / (_walk_time() - RAMP)
	var hues: Array = Style.TRAIT_HUES.duplicate()
	var off := rng.randi() % hues.size()
	var a_start := rng.randf() * TAU
	if not is_nan(start_deg):
		a_start = deg_to_rad(start_deg)
	for i in n:
		var node := Node3D.new()
		add_child(node)
		var fig = Yobidashi.new()
		fig.dress(_seed * 101 + i)
		node.add_child(fig)
		fig.blink_until(length + 10.0)
		var pole := _build_poster(node) if banners == "posters" else _build_banner(node, flags[i], hues[(i + off) % hues.size()])
		walkers.append({"node": node, "fig": fig, "pole": pole, "hinge": pole.get_node("Hinge"),
			"a0": a_start + TAU * i / n, "phase": rng.randf() * TAU, "i": i, "kind": flags[i],
			"paper": pole.get_node_or_null("Hinge/Paper")})
	if banners == "posters":
		_pages = PosterPages.new()
		add_child(_pages)
		_pages.made.connect(_on_page)
		_pending = n
		for k in flags:
			_pages.make(k)


## A poster drawn: onto its scroll.
func _on_page(kind: String, tex: Texture2D) -> void:
	_pending -= 1
	for w in walkers:
		if w["kind"] == kind and w["paper"] and tex:
			w["paper"].texture = tex
			w["paper"].visible = true


## The pole and crossbar, with a hanging scroll (unfurl_paper.gd) under the bar,
## its page to come (_on_page). Returns the pole node.
func _build_poster(parent: Node3D) -> Node3D:
	var pole := Node3D.new()
	parent.add_child(pole)
	var stick := MeshInstance3D.new()
	var cyl := CylinderMesh.new()
	cyl.top_radius = POLE_R
	cyl.bottom_radius = POLE_R
	cyl.height = POLE_BELOW + POLE_ABOVE
	cyl.radial_segments = 10
	stick.mesh = cyl
	stick.material_override = Style.toon(POLE_COLOR)
	stick.position.y = (POLE_ABOVE - POLE_BELOW) * 0.5
	pole.add_child(stick)
	var hinge := Node3D.new()
	hinge.name = "Hinge"
	hinge.position = Vector3(0, POLE_ABOVE - 0.05, POLE_R + HINGE_OUT)
	pole.add_child(hinge)
	var bar := MeshInstance3D.new()
	var bar_mesh := CylinderMesh.new()
	bar_mesh.top_radius = POLE_R * 0.8
	bar_mesh.bottom_radius = POLE_R * 0.8
	bar_mesh.height = POSTER_W + 2.0 * BAR_OUT
	bar_mesh.radial_segments = 8
	bar.mesh = bar_mesh
	bar.material_override = Style.toon(POLE_COLOR)
	bar.rotation.z = PI * 0.5
	hinge.add_child(bar)
	var paper := UnfurlPaper.new()
	paper.name = "Paper"
	paper.style = "kakejiku"
	paper.page_height = CLOTH.y
	paper.max_width = POSTER_W
	paper.top_stick = false        # the crossbar holds it
	paper.visible = false          # till its page is drawn
	paper.refit.connect(func(): paper.position = Vector3(0.0, -paper.page.y * 0.5 - POLE_R, POLE_R))
	hinge.add_child(paper)
	return pole


## The pole, crossbar and cloth for `text`, under the walker's node; the pole
## node is placed each frame from the hands. Returns the pole node.
func _build_banner(parent: Node3D, text: String, bg: Color) -> Node3D:
	var pole := Node3D.new()
	parent.add_child(pole)
	var stick := MeshInstance3D.new()
	var cyl := CylinderMesh.new()
	cyl.top_radius = POLE_R
	cyl.bottom_radius = POLE_R
	cyl.height = POLE_BELOW + POLE_ABOVE
	cyl.radial_segments = 10
	stick.mesh = cyl
	stick.material_override = Style.toon(POLE_COLOR)
	stick.position.y = (POLE_ABOVE - POLE_BELOW) * 0.5
	pole.add_child(stick)
	var hinge := Node3D.new()
	hinge.name = "Hinge"
	hinge.position = Vector3(0, POLE_ABOVE - 0.05, POLE_R + CLOTH_T * 0.5 + HINGE_OUT)
	pole.add_child(hinge)
	var bar := MeshInstance3D.new()
	var bar_mesh := CylinderMesh.new()
	bar_mesh.top_radius = POLE_R * 0.8
	bar_mesh.bottom_radius = POLE_R * 0.8
	bar_mesh.height = CLOTH.x + 2.0 * BAR_OUT
	bar_mesh.radial_segments = 8
	bar.mesh = bar_mesh
	bar.material_override = Style.toon(POLE_COLOR)
	bar.rotation.z = PI * 0.5
	hinge.add_child(bar)
	var cloth := MeshInstance3D.new()
	var box := BoxMesh.new()
	box.size = Vector3(CLOTH.x, CLOTH.y, CLOTH_T)
	cloth.mesh = box
	cloth.material_override = Style.toon(bg)
	cloth.position.y = -CLOTH.y * 0.5
	hinge.add_child(cloth)
	# the face's lettering; the rear, plain backing cloth inside a border
	var parts := text.split("=", true, 1)
	for l in _lettering(parts[0].strip_edges(), parts[1].strip_edges() if parts.size() > 1 else ""):
		l.position.z = CLOTH_T * 0.5 + 0.002
		cloth.add_child(l)
	var back := MeshInstance3D.new()
	var quad := QuadMesh.new()
	quad.size = CLOTH - Vector2.ONE * 2.0 * BACK_BORDER
	back.mesh = quad
	back.material_override = Style.toon(BACKING, 0.0)
	back.rotation.y = PI
	back.position.z = -(CLOTH_T * 0.5 + 0.001)
	cloth.add_child(back)
	return pole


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

## s of the lap walked (and speed, m/s) at `t` into the scene: still, eased up
## to v_max, steady, eased down, still.
func _walked(t: float) -> Vector2:
	var tw := _walk_time()
	var tau := clampf(t - FADE - HOLD, 0.0, tw)
	if tau < RAMP:
		var x := tau / RAMP
		return Vector2(v_max * RAMP * (x * x * x - 0.5 * x * x * x * x), v_max * smoothstep(0.0, 1.0, x))
	if tau > tw - RAMP:
		var y := (tw - tau) / RAMP
		return Vector2(lap - v_max * RAMP * (y * y * y - 0.5 * y * y * y * y), v_max * smoothstep(0.0, 1.0, y))
	return Vector2(v_max * (tau - 0.5 * RAMP), v_max)


func _walk_time() -> float:
	return length - 2.0 * (FADE + HOLD)


func show_length() -> float:
	return length


## Everything at `t` s into the scene.
func set_time(t: float) -> void:
	_t = t
	play_time = t
	var w := _walked(t)
	var dir := -1.0            # round the way the angle grows: to their right
	var pose := Yobidashi.walk_pose(w.x, dir, stride)
	var trail := dir * TRAIL * w.y / maxf(v_max, 1e-3)
	for k in walkers:
		var a: float = k["a0"] + w.x / ring_r
		var out := Vector3(cos(a), 0.0, sin(a))
		var node: Node3D = k["node"]
		node.transform = Transform3D(Basis(Vector3.UP.cross(out), Vector3.UP, out), out * ring_r)
		var fig = k["fig"]
		fig.set_pose(pose)
		if fig.face:
			fig.face.update(t)
		var g: Array = fig.grips()
		var axis: Vector3 = ((g[1] as Vector3) - (g[0] as Vector3)).normalized().lerp(Vector3.UP, 0.6).normalized()
		var x := axis.cross(Vector3.BACK).normalized()     # +X (their left), square to the pole
		var pole: Node3D = k["pole"]
		pole.transform = Transform3D(Basis(x, axis, x.cross(axis)), g[0])
		var ph: float = k["phase"]
		var hinge: Node3D = k["hinge"]
		# (about x only ever negative: the cloth's foot swings out, away from the pole)
		hinge.rotation = Vector3(-FLUTTER * (0.5 + 0.5 * sin(1.3 * t + ph)), 0.0, trail + FLUTTER * 0.6 * sin(0.9 * t + 2.0 * ph))
		var paper = k["paper"]
		if paper:     # unrolling one after another after the fade in, rolling up before the fade out
			var i: int = k["i"]
			paper.progress = paper.progress_at(t, FADE + 0.3 + POSTER_STAGGER * i,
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


func _place_camera(t: float) -> void:
	var k := clampf(t / length, 0.0, 1.0)
	var yaw: float = cam_fixed.get("yaw", cam_yaw0 + CAM_TURN * smoothstep(0.0, 1.0, k))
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
