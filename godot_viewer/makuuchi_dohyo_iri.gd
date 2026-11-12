extends Node3D
## The makuuchi dohyo-iri: each side of the top division in turn, in their
## kesho-mawashi, standing in a ring round the dohyo facing out, hands clasped
## behind their backs, breathing and blinking, while the camera goes once round.
##
##   godot --path godot_viewer res://makuuchi_dohyo_iri.tscn -- [--first=east|west] [--orbit=S] [--seed=N]
##
## The sides come from each wrestler's rank in data/wrestlers (its last letter,
## E / W; yokozuna have their own ceremony and stay out). With no ranks yet the
## roster is split at random, half and half. Within a side the lowest rank comes
## first, the highest last.
##
## A side: fade in, one camera revolution (easing in and out), fade out.
## After both sides the scene emits `finished`. Played on its own (it is the
## main scene) it then starts again from the first side, forever; inside a
## longer show, whoever instanced it listens for `finished` and moves on.
##
## The bodies are the roster's (data/museum_bodies.json, scripts/museum_bodies.py),
## posed like the kimarite museum's (posed_wrestler.gd); kesho_mawashi.gd
## builds the aprons.
##
## The stat card (stat_card.gd) of whichever wrestler stands nearest the camera
## shows on the right, swapping as the camera goes round.
##
## Still: `-- --shot=/abs/out.png [--at=S] [--side=east|west]` saves the frame
## at S seconds into that side (default 5) and quits; --view=DEG
## turns the camera that far round the ring first (e.g. 8 to see the nearest
## wrestler from the side).

signal finished

const Style = preload("res://style.gd")
const DohyoScene = preload("res://dohyo.tscn")
const DohyoShape = preload("res://dohyo_shape.gd")
const Posed = preload("res://posed_wrestler.gd")
const Kesho = preload("res://kesho_mawashi.gd")
const CameraCollide = preload("res://camera_collide.gd")
const StatCard = preload("res://stat_card.gd")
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
const RANK_ORDER := "YOSKM"  # yokozuna .. maegashira
const CARD_FADE := 0.3       # s to swap one card for the next
const CARD_MARGIN := 28.0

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
var ring_r := 2.7
var cam: Camera3D
var cam_yaw0 := 0.0
var fade_rect: ColorRect
var title: Label
var title_kanji: Label
var _t := 0.0
var _done_side := false

var shot := {}
var cam_back := CAM_BACK     # --back: camera's distance outside the ring (stills)
var view_offset := 0.0       # --view: turn the camera this far round (stills)
var rng := RandomNumberGenerator.new()


func _ready() -> void:
	get_tree().root.theme = Style.theme()
	rng.randomize()
	var first := ""
	var only := ""
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--first="):
			first = arg.substr(8)
		elif arg.begins_with("--orbit="):
			orbit_time = maxf(2.0, float(arg.substr(8)))
		elif arg.begins_with("--seed="):
			rng.seed = int(arg.substr(7))
		elif arg.begins_with("--shot="):
			shot["path"] = arg.substr(7)
		elif arg.begins_with("--at="):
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

## East and west, each lowest rank first. Ranks are labels like "M7E" (see
## sumo/honbasho.py); a wrestler with none goes to a random side.
func _split_sides() -> Dictionary:
	var out := {"east": [], "west": []}
	var ranked := []
	var unranked := []
	for id in bodies:
		var rank = roster.get(id, {}).get("rank")
		if rank is String and rank.length() >= 3:
			if rank.begins_with("Y"):
				continue
			ranked.append(id)
		else:
			unranked.append(id)
	ranked.sort_custom(func(a, b): return _rank_key(roster[a]["rank"]) > _rank_key(roster[b]["rank"]))
	for id in ranked:
		out["east" if str(roster[id]["rank"]).ends_with("E") else "west"].append(id)
	# no rank: shuffle, then deal out to even the sides up
	unranked.sort()
	for i in range(unranked.size() - 1, 0, -1):
		var j := rng.randi_range(0, i)
		var tmp = unranked[i]
		unranked[i] = unranked[j]
		unranked[j] = tmp
	for id in unranked:
		out["east" if out["east"].size() <= out["west"].size() else "west"].append(id)
	return out


## Higher is better: Y1E > Y1W > O1E > ... > M17W.
static func _rank_key(rank: String) -> float:
	var tier := RANK_ORDER.find(rank[0])
	var num := int(rank.substr(1, rank.length() - 2))
	var west := 1 if rank.ends_with("W") else 0
	return -(tier * 10000 + num * 2 + west)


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
	var bale := DohyoShape.value("ring_radius") + DohyoShape.value("bale_radius")
	ring_r = maxf(bale + 0.42, n * SPACING / TAU)
	# the first (lowest-ranked) wrestler stands nearest the camera's start; the
	# rest follow round the way the camera goes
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
	k.fit(w, look["belt"], Style.gyoji_robe([skin]), Style.gyoji_skin([skin]), kanji)


func _process(delta: float) -> void:
	_t += delta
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
	var ta := clampf((_t - FADE * 0.5) / FADE, 0.0, 1.0) * clampf((FADE + hold + 3.0 - _t) / 1.5, 0.0, 1.0)
	title.modulate.a = ta
	title_kanji.modulate.a = ta

	if not shot.is_empty():
		if _t >= float(shot.get("at", 5.0)):
			get_viewport().get_texture().get_image().save_png(shot["path"])
			get_tree().quit()
		return
	if _t > end + FADE and not _done_side:
		_done_side = true
		_next_side()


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
	if card and card.modulate.a < 1.0:
		card.modulate.a = minf(1.0, card.modulate.a + delta / CARD_FADE)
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
	if id == "":
		return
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
	var env := WorldEnvironment.new()
	env.environment = Style.environment()
	add_child(env)
	add_child(Style.sun())
	cam = Camera3D.new()
	cam.fov = 50.0
	add_child(cam)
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
	add_child(cards_ui)
	var ui := CanvasLayer.new()
	ui.layer = 2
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
