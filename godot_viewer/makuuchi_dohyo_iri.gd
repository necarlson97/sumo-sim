extends Node3D
## The makuuchi dohyo-iri: each side of the top division in turn, in their
## kesho-mawashi, standing in a ring round the dohyo facing out, hands clasped
## behind their backs, breathing and blinking, while the camera goes once round.
##
##   godot --path godot_viewer res://makuuchi_dohyo_iri.tscn -- [--first=east|west] [--orbit=S] [--seed=N]
##
## The sides come from each wrestler's rank in data/wrestlers, as
## banzuke_data.gd reads it (its last letter, E / W; yokozuna have their own
## ceremony and stay out). Within a side the lowest rank comes first, the
## highest last.
##
## A side: fade in, one camera revolution (easing in and out), fade out.
## After both sides the scene emits `finished`. Played on its own (it is the
## main scene) it then starts again from the first side, forever; inside a
## longer show, whoever instanced it listens for `finished` and moves on.
##
## The bodies are the roster's (data/museum_bodies.json, scripts/museum_bodies.py),
## posed like the kimarite museum's (posed_wrestler.gd); kesho_mawashi.gd
## builds the aprons, each with a fringe of sagari-style tassels (kesho_fringe.gd).
##
## The stat card (stat_card.gd) of whichever wrestler stands nearest the camera
## shows on the right, swapping as the camera goes round. On the left, the
## banzuke card: the English text banzuke (text_banzuke.gd, embedded), a little
## darkened but for a lit box that slides and resizes onto the same wrestler's
## column (banzuke_focus.gdshader), hung as a scroll (unfurl.gd, kakejiku) that
## unrolls as each side fades in and rolls up as it fades out, and their tegata
## (tegata.gd) above it.
##
## Still: `-- --shot=/abs/out.png [--at=S] [--side=east|west]` saves the frame
## at S seconds into that side (default 5) and quits; --view=DEG
## turns the camera that far round the ring first (e.g. 8 to see the nearest
## wrestler from the side).
##
## As an announcer show (`[load: makuuchi_dohyo_iri, first=west, cards]`,
## announcer_stage.gd "Shows") it's clocked: set_show_time() puts it at t
## (east then west, then round again; the same each time for a seed). On a
## stage of its own world (the projector) it brings its whole look; in the
## stage's world (dohyo_iri) it leaves out its sky, sun, camera, title and
## fades, and the cards too unless `cards` is given. Its orbiting camera is
## the stage's cam_show.

signal finished

const Style = preload("res://style.gd")
const DohyoScene = preload("res://dohyo.tscn")
const DohyoShape = preload("res://dohyo_shape.gd")
const Posed = preload("res://posed_wrestler.gd")
const Kesho = preload("res://kesho_mawashi.gd")
const CameraCollide = preload("res://camera_collide.gd")
const StatCard = preload("res://stat_card.gd")
const TextBanzuke = preload("res://text_banzuke.gd")
const Tegata = preload("res://tegata.gd")
const Unfurl = preload("res://unfurl.gd")
const BanzukeData = preload("res://banzuke_data.gd")
const KANJI_FONT := preload("res://fonts/YujiSyuku-Regular.ttf")

const FADE := 0.6            # s each fade takes
const HOLD := 0.0            # s still before the camera moves
const ORBIT := 33.0          # s for one revolution (a side: ~34 s with the fades)
const SPACING := 0.82        # m of ring per wrestler, at least
const CAM_HEIGHT := 1.55
const CAM_BACK := 3.4        # m outside the ring
const AIM_HEIGHT := 0.95
## Hands low on the back of the belt, either side of the knot, elbows back.
const HANDS_BEHIND := {
	"hand_l": ["self", "mawashi", 142.0, -0.45, 0.07],
	"hand_r": ["self", "mawashi", -142.0, -0.45, 0.07],
}
const CARD_FADE := 0.3       # s to swap one card for the next
const CARD_MARGIN := 28.0
const LEFT_W := StatCard.W   # the banzuke card's width, as the stat card's
const LEFT_TOP := 24.0
const LEFT_PAD := 8.0        # paper round the sheet
const LEFT_GAP := 14.0       # between the banzuke and the tegata
const BANZUKE_PAGE := Vector2i(1500, 2000)   # the sheet's drawn size (shown mipmapped down)
const FOCUS_PAD := 5.0       # page px the lit box reaches round a column
const FOCUS_RATE := 6.0      # how fast (1/s) the lit box catches up

var bodies := {}             # id -> museum_bodies.json entry
var roster := {}             # id -> data/wrestlers entry
var sides := {}              # "east" / "west" -> [id], lowest rank first
var order: Array = ["east", "west"]
var side_i := 0
var orbit_time := ORBIT

var group: Node3D
var standing: Array = []     # this side: [id, angle on the ring, card data]
var card: Control            # the stat card of the wrestler nearest the camera
var card_id := ""
var _old_cards: Array = []   # cards fading out
var cards_ui: CanvasLayer
var banzuke: Control         # text_banzuke.gd, drawing the sheet off screen
var banzuke_view: TextureRect
var banzuke_scroll: Unfurl     # the sheet as a hanging scroll, unrolling as each side fades in
var focus_mat: ShaderMaterial
var focus_now := Rect2()     # the lit box, in UV of the sheet ...
var focus_goal := Rect2()    # ... and where it's heading
var focus_id := ""
var tegata: Control          # the tegata of the wrestler in focus
var tegata_scale := 1.0
var tegata_pos := Vector2.ZERO
var ring_r := 2.7
var cam: Camera3D
var cam_yaw0 := 0.0
var fade_rect: ColorRect
var title: Label
var title_kanji: Label
var _t := 0.0
var _done_side := false

var shot := {}
var embedded := false        # an announcer show (set before _ready)
var shared_world := false
var show_args := PackedStringArray()
var show_cards := true       # the stat card and banzuke card
var _clocked := false        # set_show_time drives it, not _process
var _side_k := -1            # which side set_show_time last built (counting every pass)
var _seed := 7
var cam_back := CAM_BACK     # --back: camera's distance outside the ring (stills)
var view_offset := 0.0       # --view: turn the camera this far round (stills)
var rng := RandomNumberGenerator.new()


func _ready() -> void:
	get_tree().root.theme = Style.theme()
	rng.randomize()
	if embedded:
		rng.seed = _seed
		show_cards = not shared_world
	var first := ""
	var only := ""
	for arg in (show_args if embedded else OS.get_cmdline_user_args()):
		if arg == "--cards" or arg == "--cards=on":
			show_cards = true
		elif arg == "--cards=off":
			show_cards = false
		elif arg.begins_with("--first="):
			first = arg.substr(8)
		elif arg.begins_with("--orbit="):
			orbit_time = maxf(2.0, float(arg.substr(8)))
		elif arg.begins_with("--seed="):
			rng.seed = int(arg.substr(7))
			_seed = int(arg.substr(7))
		elif arg.begins_with("--shot=") and not embedded:
			shot["path"] = arg.substr(7)
		elif arg.begins_with("--at=") and not embedded:
			shot["at"] = float(arg.substr(5))
		elif arg.begins_with("--side="):
			only = arg.substr(7)
		elif arg.begins_with("--back="):
			cam_back = float(arg.substr(7))
		elif arg.begins_with("--view="):
			view_offset = deg_to_rad(float(arg.substr(7)))
	if not shot.is_empty() and not arg_has("--seed="):
		rng.seed = 7
	bodies = _read_json("../data/museum_bodies.json")["wrestlers"]
	roster = _load_roster()
	sides = _split_sides()
	if only != "":
		first = only
	if first == "west":
		order = ["west", "east"]
	_build_environment()
	var ground := DohyoScene.instantiate()
	add_child(ground)
	ground.setup(DohyoShape.value("ring_radius"))
	_build_overlay()
	if not embedded:
		_start_side()


static func arg_has(prefix: String) -> bool:
	for a in OS.get_cmdline_user_args():
		if a.begins_with(prefix):
			return true
	return false


func _read_json(rel: String):
	var path := ProjectSettings.globalize_path("res://").path_join(rel).simplify_path()
	return JSON.parse_string(FileAccess.get_file_as_string(path))


func _load_roster() -> Dictionary:
	var out := {}
	var dir := ProjectSettings.globalize_path("res://").path_join("../data/wrestlers").simplify_path()
	for f in DirAccess.get_files_at(dir):
		if f.ends_with(".json"):
			var w = JSON.parse_string(FileAccess.get_file_as_string(dir.path_join(f)))
			if w is Dictionary:
				out[w["id"]] = w
	return out


# ---------------------------------------------------------------------- sides

## East and west, each lowest rank first, as banzuke_data.gd reads the
## wrestler files' ranks (the same order the banzuke card shows).
func _split_sides() -> Dictionary:
	var out := {"east": [], "west": []}
	for e in BanzukeData.entries([0, 0], bodies.keys()):
		if e["group"] != "yokozuna":
			out[e["side"]].push_front(e["id"])
	return out


# ---------------------------------------------------------------------- a side

func _start_side() -> void:
	if group:
		group.queue_free()
	group = Node3D.new()
	add_child(group)
	standing.clear()
	_set_card("")
	var side: String = order[side_i]
	var ids: Array = sides[side]
	var n := maxi(ids.size(), 1)
	var bale := DohyoShape.value("ring_radius") + DohyoShape.value("bale_radius") + DohyoShape.value("tokudawara_out")
	ring_r = maxf(bale + 0.42, n * SPACING / TAU)
	# the first (lowest-ranked) wrestler stands nearest the camera's start; the
	# rest follow round the way the camera goes
	if embedded:
		rng.seed = _seed + 7919 * _side_k
	cam_yaw0 = rng.randf() * TAU
	for i in ids.size():
		var a := cam_yaw0 + TAU * i / n
		_add_wrestler(ids[i], Vector2(cos(a), sin(a)) * ring_r, a)
		standing.append([ids[i], a, _card_data(ids[i])])
	title.text = "MAKUUCHI DOHYO-IRI  ·  %s" % side.to_upper()
	title_kanji.text = "東" if side == "east" else "西"
	_t = 0.0
	_done_side = false


func _add_wrestler(id: String, at: Vector2, angle: float) -> void:
	var entry: Dictionary = bodies[id]
	var geoms: Array = []
	for g in entry["geoms"]:
		geoms.append((g as Dictionary).duplicate(true))
	var data := {"geoms": geoms}
	Style.recolor(data)
	var look: Dictionary = data["looks"]["a_"]
	var w = Posed.new()
	w.build(entry, "a_", geoms)
	group.add_child(w)
	# facing out: +x (forward) along the ring's outward direction
	w.place({"at": at, "yaw": -rad_to_deg(angle), "reach": HANDS_BEHIND,
		"pole_hand_l": Vector3(-1.0, -0.35, 0.45), "pole_hand_r": Vector3(-1.0, -0.35, -0.45)})
	w.reach(null)
	var skin: Color = look["skin"]
	var kanji := str(roster.get(id, {}).get("shikona_kanji", ""))
	var k = Kesho.new()
	k.fit(w, look["belt"], Style.gyoji_robe([skin]), Style.gyoji_skin([skin]), kanji, str(roster.get(id, {}).get("stable", "")), true)
	group.add_child(k.fringe_node)       # in the group, so set_show_time clocks it


## A side's length (s): fade in, the orbit, fade out.
func side_length() -> float:
	return 2.0 * FADE + HOLD + orbit_time


func show_length() -> float:
	return side_length() * order.size()


## Everything at `t` s into the show: side after side, round again.
func set_show_time(t: float) -> void:
	_clocked = true
	var k := floori(maxf(t, 0.0) / side_length())
	if k != _side_k:
		_side_k = k
		side_i = posmod(k, order.size())
		_start_side()
	var local := t - k * side_length()
	var dt := local - _t
	_t = local
	# a jump (scrub, seek, a still): the cards and lit box go straight to
	# where they'd have settled
	_advance(dt if dt >= 0.0 and dt < 0.25 else 1e3)
	for w in group.get_children():
		if w.has_method("set_time"):
			w.set_time(t)


func _process(delta: float) -> void:
	if _clocked or embedded:
		return
	_t += delta
	_advance(delta)
	var end := FADE + HOLD + orbit_time
	if not shot.is_empty():
		if _t >= float(shot.get("at", 5.0)):
			get_viewport().get_texture().get_image().save_png(shot["path"])
			get_tree().quit()
		return
	if _t > end + FADE and not _done_side:
		_done_side = true
		_next_side()


## The camera, card, fades and title at _t into the side, `delta` s on.
func _advance(delta: float) -> void:
	var hold := HOLD
	var t_orbit := clampf((_t - FADE - hold) / orbit_time, 0.0, 1.0)
	var e := t_orbit * t_orbit * (3.0 - 2.0 * t_orbit)        # ease in and out of the turn
	var yaw := cam_yaw0 + TAU * e + view_offset
	var dir := Vector3(cos(yaw), 0, sin(yaw))
	_update_card(yaw, delta)
	var aim := dir * ring_r * 0.45 + Vector3.UP * AIM_HEIGHT
	var eye := dir * (ring_r + cam_back) + Vector3.UP * CAM_HEIGHT
	cam.position = CameraCollide.place(cam.get_world_3d(), aim, eye)
	cam.look_at(aim, Vector3.UP)

	var end := FADE + hold + orbit_time
	var a := 0.0
	if _t < FADE:
		a = 1.0 - _t / FADE
	elif _t > end:
		a = clampf((_t - end) / FADE, 0.0, 1.0)
	fade_rect.color.a = a
	if banzuke_scroll:
		banzuke_scroll.show_at(_t, FADE * 0.5, end)
	var ta := clampf((_t - FADE * 0.5) / FADE, 0.0, 1.0) * clampf((FADE + hold + 3.0 - _t) / 1.5, 0.0, 1.0)
	title.modulate.a = ta
	title_kanji.modulate.a = ta


# ---------------------------------------------------------------------- the card

## What stat_card.gd reads from a replay, for one wrestler standing alone.
func _card_data(id: String) -> Dictionary:
	var entry: Dictionary = bodies[id]
	var geoms: Array = []
	for g in entry["geoms"]:
		geoms.append((g as Dictionary).duplicate(true))
	var data := {"bodies": entry["bodies"], "geoms": geoms, "frames": [{"p": entry["p"], "q": entry["q"]}], "dt": 0.02}
	Style.recolor(data)
	return data


## Show the card of whoever stands nearest the camera's bearing, crossfading
## when that changes.
func _update_card(yaw: float, delta: float) -> void:
	var best := ""
	var best_d := INF
	var best_data := {}
	for s in standing:
		var d := absf(wrapf(float(s[1]) - yaw, -PI, PI))
		if d < best_d:
			best_d = d
			best = s[0]
			best_data = s[2]
	if best != card_id:
		_set_card(best, best_data)
	for c in [card, tegata]:
		if c and c.modulate.a < 1.0:
			c.modulate.a = minf(1.0, c.modulate.a + delta / CARD_FADE)
	_update_focus(delta)
	for c in _old_cards.duplicate():
		c.modulate.a -= delta / CARD_FADE
		if c.modulate.a <= 0.0:
			_old_cards.erase(c)
			c.queue_free()


func _set_card(id: String, data := {}) -> void:
	if card:
		_old_cards.append(card)
		card = null
	card_id = id
	_set_tegata(id)
	if id == "":
		return
	_set_focus(id)
	card = StatCard.new()
	cards_ui.add_child(card)
	card.setup(data, "a_", bodies[id]["face"], false)
	card.stamina.visible = false      # no bout to tire them
	card.anchor_left = 1.0
	card.anchor_right = 1.0
	card.offset_left = -StatCard.W - CARD_MARGIN
	card.offset_right = -CARD_MARGIN
	card.offset_top = 132.0
	card.modulate.a = 0.0


# ---------------------------------------------------------------------- the banzuke card

func _build_banzuke_card() -> void:
	var sheet_w := LEFT_W - 2.0 * LEFT_PAD
	var sheet_h := sheet_w * BANZUKE_PAGE.y / BANZUKE_PAGE.x
	var panel := Rect2(Vector2.ZERO, Vector2(LEFT_W, sheet_h + 2.0 * LEFT_PAD))   # where the sheet hangs
	var screen_h := get_viewport().get_visible_rect().size.y
	panel.position = Vector2(CARD_MARGIN, screen_h - LEFT_TOP - panel.size.y)   # at the foot
	banzuke_view = TextureRect.new()
	banzuke_view.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	banzuke_view.stretch_mode = TextureRect.STRETCH_SCALE
	banzuke_view.texture_filter = CanvasItem.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS
	banzuke_view.mouse_filter = Control.MOUSE_FILTER_IGNORE
	focus_mat = ShaderMaterial.new()
	focus_mat.shader = load("res://banzuke_focus.gdshader")
	focus_mat.set_shader_parameter("aspect", float(BANZUKE_PAGE.x) / BANZUKE_PAGE.y)
	focus_mat.set_shader_parameter("focus", Vector4(0, 0, 1, 1))
	banzuke_view.material = focus_mat
	# drawn live (the lit box moves) at twice its size on screen, the mipmapped sheet shrunk into it
	banzuke_scroll = Unfurl.new()
	banzuke_scroll.style = "kakejiku"
	cards_ui.add_child(banzuke_scroll)
	banzuke_scroll.set_anchors_preset(Control.PRESET_TOP_LEFT)
	var grow := panel.size * 0.06
	banzuke_scroll.position = panel.position - grow
	banzuke_scroll.size = panel.size + grow * 2.0
	banzuke_scroll.set_page(banzuke_view, Vector2i(Vector2(sheet_w, sheet_h) * 2.0))

	banzuke = TextBanzuke.new()
	banzuke.english = true
	banzuke.embedded = true
	banzuke.page_size = BANZUKE_PAGE
	banzuke.drawn.connect(func():
		banzuke_view.texture = banzuke.texture
		if card_id != "":
			_set_focus(card_id))
	cards_ui.add_child(banzuke)

	# the tegata fills what's left of the screen's height over the sheet
	var room := panel.position.y - LEFT_GAP - LEFT_TOP
	tegata_scale = clampf(minf(LEFT_W / Tegata.CARD.x, room / Tegata.CARD.y), 0.3, 1.0)
	var teg_h := Tegata.CARD.y * tegata_scale
	tegata_pos = Vector2(CARD_MARGIN + (LEFT_W - Tegata.CARD.x * tegata_scale) / 2.0, panel.position.y - LEFT_GAP - teg_h)


## Head the lit box for `id`'s column; the first time, put it straight there.
func _set_focus(id: String) -> void:
	focus_id = id
	if banzuke == null or not banzuke.columns.has(id):
		return
	var page := Vector2(BANZUKE_PAGE)
	var col: Rect2 = banzuke.columns[id].grow(FOCUS_PAD)
	focus_goal = Rect2(col.position / page, col.size / page)
	focus_mat.set_shader_parameter("ring", Tegata.hue_for(roster.get(id, {})))
	if focus_now.size == Vector2.ZERO:
		focus_now = focus_goal


func _update_focus(delta: float) -> void:
	if focus_goal.size == Vector2.ZERO:
		return
	var k := 1.0 - exp(-FOCUS_RATE * delta)
	focus_now.position = focus_now.position.lerp(focus_goal.position, k)
	focus_now.size = focus_now.size.lerp(focus_goal.size, k)
	focus_mat.set_shader_parameter("focus", Vector4(focus_now.position.x, focus_now.position.y, focus_now.size.x, focus_now.size.y))


## Swap the tegata under the banzuke for `id`'s, crossfading like the card.
func _set_tegata(id: String) -> void:
	if tegata:
		_old_cards.append(tegata)
		tegata = null
	if id == "":
		return
	tegata = Tegata.new()
	cards_ui.add_child(tegata)
	tegata.setup(id)
	tegata.scale = Vector2.ONE * tegata_scale
	tegata.position = tegata_pos
	tegata.modulate.a = 0.0


func _next_side() -> void:
	side_i += 1
	if side_i < order.size():
		_start_side()
		return
	finished.emit()
	if get_tree().current_scene == self:
		side_i = 0
		_start_side()


# ---------------------------------------------------------------------- scene

func _build_environment() -> void:
	cam = Camera3D.new()
	cam.fov = 50.0
	add_child(cam)
	if shared_world:
		return
	var env := WorldEnvironment.new()
	env.environment = Style.environment()
	add_child(env)
	add_child(Style.sun())
	var paper := CanvasLayer.new()
	paper.layer = 0
	var grain := ColorRect.new()
	grain.set_anchors_preset(Control.PRESET_FULL_RECT)
	grain.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var gm := ShaderMaterial.new()
	gm.shader = load("res://paper.gdshader")
	grain.material = gm
	paper.add_child(grain)
	add_child(paper)


func _build_overlay() -> void:
	cards_ui = CanvasLayer.new()
	cards_ui.layer = 1         # under the fade
	cards_ui.visible = show_cards
	add_child(cards_ui)
	_build_banzuke_card()
	var ui := CanvasLayer.new()
	ui.layer = 2
	ui.visible = not shared_world
	add_child(ui)
	var box := VBoxContainer.new()
	box.set_anchors_preset(Control.PRESET_CENTER_TOP)
	box.offset_top = 28
	box.grow_horizontal = Control.GROW_DIRECTION_BOTH
	box.alignment = BoxContainer.ALIGNMENT_CENTER
	box.add_theme_constant_override("separation", -4)
	ui.add_child(box)
	title_kanji = Style.label("", 64, Style.INK)
	title_kanji.add_theme_font_override("font", KANJI_FONT)
	title_kanji.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	title = Style.label("", 18, Style.INK_SOFT, 900)
	title.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	box.add_child(title_kanji)
	box.add_child(title)
	fade_rect = ColorRect.new()
	fade_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	fade_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	fade_rect.color = Color(Style.PAPER, 1.0)
	ui.add_child(fade_rect)
