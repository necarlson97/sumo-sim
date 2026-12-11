extends Node
## The versus screen: two wrestlers' stat cards facing off over a crawling
## Turing labyrinth (turing_field.gd) whose ink is wrestler A's colour and whose
## paper is B's (the pastel of each one's skin, as Style.recolor gives two
## wrestlers in one bout, kept apart in hue).
##
##   godot --path godot_viewer res://versus.tscn -- [--a=ID] [--b=ID] [--seed=N]
##       [--mode=cards|stand|compact] [--hold=S] [--scale=K] [--speed=K] [--cell=PX] [--tone=L,S]
##       [--size=WxH] [--shot=F:\abs\out.png [--at=S]]
##
## Three modes (M or Tab cycles them, `--mode` starts on one):
##   cards    the verbose stat cards (stat_card.gd set_verbose: rank history, head
##            to head, ...), A left and B right, either side of a VS badge
##   stand    the same cards at the screen's edges, and the two wrestlers
##            (posed_wrestler.gd, the roster's bodies from data/museum_bodies.json)
##            standing between them, turned to each other, breathing and blinking
##   compact  the compact cards, A on top and B under it, the VS between them:
##            for tall (phone) screens; `--size=720x1280` tries one
## Cards scale to fit the window in every mode.
##
## Timeline: WARM on plain paper while the labyrinth forms, fade in FADE from
## Style.PAPER (the dohyo-iri's and interview's cream), HOLD (`--hold`), fade out
## FADE, `finished`. Alone it then starts again. With no --a / --b it draws two
## roster wrestlers at random (`--seed` picks them the same each time); N draws
## another pair, space restarts.
##
## --scale / --cell: the labyrinth's size (PATTERN_SCALE, 1.8) and texels (3, as turing_lab.gd's);
## --tone: lightness, saturation of the two colours (Style.pastel; 0.99,0.2, just
## paler than the cards' panels). The labyrinth runs at three times the lab's speed (SPEED: steps a
## frame and drift), `--speed=K` another.
## Later the standing wrestlers might shiko; for now they stand (the neutral pose).

signal finished

const Style = preload("res://style.gd")
const Roster = preload("res://roster_data.gd")
const StatCard = preload("res://stat_card.gd")
const Posed = preload("res://posed_wrestler.gd")
const TuringField = preload("res://turing_field.gd")

const MODES := ["cards", "stand", "compact"]
const WARM := 0.5            # s on plain paper while the labyrinth forms
const FADE := 0.7            # s each fade takes
const HOLD := 10.0           # s fully faded in
const MARGIN := 28.0         # px round the cards
const VS_GAP := 150.0        # px between the cards for the VS badge (cards mode)
const VS_FONT := 56
const CARD_MAX_SCALE := 1.3
const COMPACT_ZIG := 0.1     # compact: A's card this share of its width left of centre, B's right
const STAND_APART := 0.62    # m from the middle to each standing wrestler
const STAND_TURN := 25.0     # degrees each turns from the other toward the camera
const PATTERN_SCALE := 1.8   # the labyrinth coarser than the lab's, to sit behind the cards
const SPEED := 3.0           # the labyrinth's speed, as a multiple of the lab's
const CAM_FOV := 30.0
const CAM_AT := Vector3(0.0, 1.0, 5.6)
const CAM_AIM := Vector3(0.0, 0.92, 0.0)

var mode := "cards"
var hold := HOLD
var tone := Vector2(0.99, 0.2)     # a shade paler than the cards' panels (0.97, 0.22, stat_card.gd)
var a_id := ""
var b_id := ""
var bodies := {}             # id -> museum_bodies.json entry
var rng := RandomNumberGenerator.new()
var embedded := false        # set before _ready: someone else clocks it (set_show_time)

var field: TuringField
var deck: Control            # the cards and the VS badge
var cards: Array = []        # [A's, B's] stat_card.gd
var vs: PanelContainer
var stage: Node3D            # the standing wrestlers
var cam: Camera3D
var fade_rect: ColorRect
var shot := {}
var _t := 0.0
var _clocked := false
var _done := false


func _ready() -> void:
	get_tree().root.theme = Style.theme()
	rng.randomize()
	field = TuringField.new()
	field.scale_k = PATTERN_SCALE
	var speed := SPEED
	for arg in OS.get_cmdline_user_args():
		var kv := arg.trim_prefix("--").split("=", true, 1)
		var v: String = kv[1] if kv.size() > 1 else ""
		match kv[0]:
			"a": a_id = v
			"b": b_id = v
			"seed": rng.seed = v.to_int()
			"mode":
				if v in MODES:
					mode = v
				else:
					push_warning("versus: no mode %s (%s)" % [v, ", ".join(MODES)])
			"hold": hold = maxf(0.0, v.to_float())
			"scale": field.scale_k = v.to_float()
			"speed": speed = maxf(0.25, v.to_float())
			"cell": field.cell = maxf(1.0, v.to_float())
			"tone":
				var p := v.split(",")
				if p.size() == 2:
					tone = Vector2(p[0].to_float(), p[1].to_float())
			"size":
				var p := v.split("x")
				if p.size() == 2:
					get_window().size = Vector2i(p[0].to_int(), p[1].to_int())
			"shot": shot["path"] = v
			"at": shot["at"] = v.to_float()
	field.steps = maxi(2, roundi(field.steps * speed))
	field.overrides["drift_speed"] = 0.04 * speed     # turing_step's default, scaled
	bodies = _read_json("../data/museum_bodies.json")["wrestlers"]
	_build_world()
	_build_ui()
	_pick_pair()
	_build_pair()


func _read_json(rel: String):
	var path := ProjectSettings.globalize_path("res://").path_join(rel).simplify_path()
	return JSON.parse_string(FileAccess.get_file_as_string(path))


## A and B as given, the rest drawn from the roster wrestlers that have a body.
func _pick_pair() -> void:
	var pool: Array = []
	for id in bodies:
		if id != a_id and id != b_id and not Roster.load_entry("wrestlers", id).is_empty():
			pool.append(id)
	pool.sort()
	for which in ["a", "b"]:
		var id: String = a_id if which == "a" else b_id
		if id != "" and not bodies.has(id):
			push_warning("versus: no body for %s in museum_bodies.json (scripts/museum_bodies.py)" % id)
			id = ""
		if id == "":
			id = pool.pop_at(rng.randi() % pool.size())
		if which == "a":
			a_id = id
		else:
			b_id = id
	print("versus: %s vs %s" % [a_id, b_id])


# ---------------------------------------------------------------------- building

func _build_world() -> void:
	# the labyrinth, and over it the standing wrestlers' world in a transparent view
	var bg := CanvasLayer.new()
	bg.layer = 0
	add_child(bg)
	bg.add_child(field)
	var box := SubViewportContainer.new()
	box.set_anchors_preset(Control.PRESET_FULL_RECT)
	box.stretch = true
	box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	bg.add_child(box)
	var vp := SubViewport.new()
	vp.transparent_bg = true
	vp.own_world_3d = true
	vp.msaa_3d = get_viewport().msaa_3d
	box.add_child(vp)
	var env := WorldEnvironment.new()
	env.environment = Style.environment(true)
	vp.add_child(env)
	vp.add_child(Style.sun(-35.0, 20.0))
	cam = Camera3D.new()
	cam.fov = CAM_FOV
	vp.add_child(cam)
	cam.position = CAM_AT
	cam.look_at(CAM_AIM, Vector3.UP)
	stage = Node3D.new()
	vp.add_child(stage)


func _build_ui() -> void:
	var ui := CanvasLayer.new()
	ui.layer = 1
	add_child(ui)
	deck = Control.new()
	deck.set_anchors_preset(Control.PRESET_FULL_RECT)
	deck.mouse_filter = Control.MOUSE_FILTER_IGNORE
	ui.add_child(deck)
	vs = PanelContainer.new()
	vs.add_theme_stylebox_override("panel", Style.with_shadow(Style.box(Style.PAPER, 60, Vector2(26, 10)), Vector2(0, 6), 0.14))
	vs.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vs.add_child(Style.label("VS", VS_FONT, Style.INK, 900))
	deck.add_child(vs)
	var top := CanvasLayer.new()
	top.layer = 2
	add_child(top)
	fade_rect = ColorRect.new()
	fade_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	fade_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	fade_rect.color = Color(Style.PAPER, 1.0)
	top.add_child(fade_rect)


## Both wrestlers in one replay-like dict (A's parts "a_", B's "b_"), recoloured
## together so their hues stay apart, as in a bout.
func _pair_data() -> Dictionary:
	var names: Array = []
	var geoms: Array = []
	var p: Array = []
	var q: Array = []
	var pre := {a_id: "a_", b_id: "b_"}
	for id in [a_id, b_id]:
		var e: Dictionary = bodies[id]
		var shift := names.size()
		for n in e["bodies"]:
			names.append(pre[id] + str(n).trim_prefix("a_"))
		for g in e["geoms"]:
			var d: Dictionary = (g as Dictionary).duplicate(true)
			d["name"] = pre[id] + str(d["name"]).trim_prefix("a_")
			d["body"] = int(d["body"]) + shift
			geoms.append(d)
		p.append_array(e["p"])
		q.append_array(e["q"])
	var data := {"bodies": names, "geoms": geoms, "frames": [{"p": p, "q": q}], "dt": 0.02,
		"meta": {"east": a_id, "west": b_id}}
	Style.recolor(data)
	return data


func _build_pair() -> void:
	for c in cards:
		c.queue_free()
	cards.clear()
	for w in stage.get_children():
		w.queue_free()
	var data := _pair_data()
	field.set_colors(Style.pastel(data["looks"]["a_"]["skin"], tone.x, tone.y),
		Style.pastel(data["looks"]["b_"]["skin"], tone.x, tone.y))
	var na: int = bodies[a_id]["bodies"].size()
	for i in 2:
		var id: String = [a_id, b_id][i]
		var pre: String = ["a_", "b_"][i]
		var card := StatCard.new()
		card.verbose = mode != "compact"
		deck.add_child(card)
		card.setup(data, pre, bodies[id]["face"], i == 0)
		card.stamina.visible = false     # no bout to tire them
		cards.append(card)
		# standing: Posed reads its own entry's body indices
		var own: Array = []
		for g in data["geoms"]:
			if str(g["name"]).begins_with(pre):
				var d: Dictionary = (g as Dictionary).duplicate()
				d["body"] = int(d["body"]) - (na if i == 1 else 0)
				own.append(d)
		var w = Posed.new()
		w.build(bodies[id], pre, own)
		stage.add_child(w)
		# A on the left facing right, B on the right facing left, both turned a
		# little to the camera (+z); +x forward, so yaw = -(heading angle)
		var heading := deg_to_rad(STAND_TURN) if i == 0 else deg_to_rad(180.0 - STAND_TURN)
		w.place({"at": Vector2(-STAND_APART if i == 0 else STAND_APART, 0.0), "yaw": -rad_to_deg(heading)})
	deck.move_child(vs, -1)
	_set_mode(mode)


func _set_mode(m: String) -> void:
	mode = m
	stage.visible = mode == "stand"
	for c in cards:
		c.set_verbose(mode != "compact")
	_layout()


# ---------------------------------------------------------------------- layout

## A card's height unscaled: the info block's foot (size.y can lag the layout).
func _tall(card) -> float:
	return card.info.position.y + card.info.size.y + StatCard.PAD


## Cards and VS badge for the mode, scaled to the window.
func _layout() -> void:
	if cards.size() < 2:
		return
	var S := get_viewport().get_visible_rect().size
	var ta := _tall(cards[0])
	var tb := _tall(cards[1])
	var W := StatCard.W
	var poke := StatCard.POKE
	var s := 1.0
	var pos := [Vector2.ZERO, Vector2.ZERO]
	var vs_at := Vector2.ZERO
	var vs_s := 1.0
	var vs_size := vs.get_combined_minimum_size()
	match mode:
		"cards":
			s = minf((S.y - 2.0 * MARGIN) / maxf(ta, tb), (S.x - 2.0 * MARGIN - VS_GAP) / (2.0 * (W + poke)))
			s = minf(s, CARD_MAX_SCALE)
			var y := (S.y - maxf(ta, tb) * s) / 2.0
			pos[0] = Vector2(S.x / 2.0 - VS_GAP / 2.0 - (W + poke) * s, y)
			pos[1] = Vector2(S.x / 2.0 + VS_GAP / 2.0 + poke * s, y)
			vs_s = clampf(s, 0.6, 1.2)
			vs_at = S / 2.0 - vs_size * vs_s / 2.0
		"stand":
			s = minf((S.y - 2.0 * MARGIN) / maxf(ta, tb), CARD_MAX_SCALE)
			s = minf(s, (S.x * 0.3) / W)
			var y := (S.y - maxf(ta, tb) * s) / 2.0
			pos[0] = Vector2(MARGIN, y)
			pos[1] = Vector2(S.x - MARGIN - W * s, y)
			vs_s = clampf(s, 0.6, 1.0)
			vs_at = Vector2(S.x / 2.0 - vs_size.x * vs_s / 2.0, MARGIN)
		"compact":
			var room_y := S.y - 2.0 * MARGIN - vs_size.y
			s = minf(room_y / (ta + tb), (S.x - 2.0 * MARGIN) / (W + 2.0 * COMPACT_ZIG * W + poke))
			s = minf(s, CARD_MAX_SCALE)
			vs_s = clampf(s, 0.5, 1.0)
			var total := (ta + tb) * s + vs_size.y * vs_s
			var y := (S.y - total) / 2.0
			var x := (S.x - W * s) / 2.0
			pos[0] = Vector2(x - COMPACT_ZIG * W * s, y)
			pos[1] = Vector2(x + COMPACT_ZIG * W * s, y + ta * s + vs_size.y * vs_s)
			vs_at = Vector2(S.x / 2.0 - vs_size.x * vs_s / 2.0, y + ta * s)
	for i in 2:
		cards[i].scale = Vector2(s, s)
		cards[i].position = pos[i]
	vs.scale = Vector2(vs_s, vs_s)
	vs.position = vs_at


# ---------------------------------------------------------------------- the clock

func length() -> float:
	return WARM + 2.0 * FADE + hold


## Everything at `t` s in (an announcer show can clock it; the labyrinth and the
## breathing keep their own time).
func set_show_time(t: float) -> void:
	_clocked = true
	_t = t
	_advance()


func _advance() -> void:
	var a := 1.0
	var end := WARM + FADE + hold
	if _t < WARM:
		a = 1.0
	elif _t < WARM + FADE:
		a = 1.0 - (_t - WARM) / FADE
	elif _t <= end:
		a = 0.0
	else:
		a = clampf((_t - end) / FADE, 0.0, 1.0)
	fade_rect.color.a = a
	_layout()


func _process(delta: float) -> void:
	if _clocked or embedded:
		return
	_t += delta
	_advance()
	if not shot.is_empty():
		if _t >= float(shot.get("at", WARM + FADE + 2.0)):
			var path: String = shot["path"]
			DirAccess.make_dir_recursive_absolute(path.get_base_dir())
			get_viewport().get_texture().get_image().save_png(path)
			print("saved ", path)
			get_tree().quit()
		return
	if _t >= length() and not _done:
		_done = true
		finished.emit()
		_t = 0.0          # alone: again
		_done = false


func _unhandled_input(event: InputEvent) -> void:
	if not (event is InputEventKey and event.pressed and not event.echo):
		return
	match event.keycode:
		KEY_M, KEY_TAB:
			_set_mode(MODES[(MODES.find(mode) + 1) % MODES.size()])
		KEY_SPACE:
			_t = 0.0
		KEY_N:
			a_id = ""
			b_id = ""
			_pick_pair()
			_build_pair()
			_t = 0.0
