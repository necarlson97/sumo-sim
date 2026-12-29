extends Control
## The kimarite deck: every bout ending as a card, coloured once a replay ended that way.
##
##   godot --path godot_viewer res://kimarite_deck.tscn -- [--deck=all|canon|honbasho|WRESTLER_ID]
##         [--category=ID] [--reindex] [--card-ink=K] [--shot=F:\abs\out.png]
##
## Opens on the categories (data/kimarite.json's seven plus "rulings": hikiwake, dotai and
## hansoku, which are bout endings but no kimarite); click one for its cards, Esc / Backspace
## (or the back button) to return, Tab / the dropdown for another deck:
##   all       every replay (the default)
##   canon     bouts and episodes between roster wrestlers
##   honbasho  honbasho bouts only (their replays, and the basho files' bouts without one)
##   a wrestler  the endings they won by (the card's footer adds how often they lost to it)
## A card is coloured by its category once seen in that deck, its art in the colours of the
## first replay that ended so (winner skin / mawashi, loser skin / mawashi, as the replay viewer
## colours them; a drill's dummy in its greys); click it to open that replay (the F3 switcher's
## relaunch, so ← Back returns here), hover for the first and latest. Unseen cards are grey, their
## art washed: random Memphis skins on "all", random roster wrestlers' colours on the canon decks
## (seeded by the card, so they keep them). Kimarite the ending rules can't name yet
## (data/kimarite.json "detected" false) are left faint with "not in the rules yet".
##
## The art is deck_masks.gd's bake of the kimarite museum's poses (assets/kimarite_deck/, laid in
## colours by deck_card.gdshader); the counts are runs/kimarite_deck/index.json from
## scripts/kimarite_deck.py (sumo/kimarite_deck.py), which this runs when the index is missing or
## a day old (R or `--reindex` runs it now; it only opens new or changed replays). The art's ink lines
## are `--card-ink=K` opaque (0 by default: none; 0.9 was the first look); I toggles them.

const Style = preload("res://style.gd")
const CardShader = preload("res://deck_card.gdshader")
const DeckMasks = preload("res://deck_masks.gd")

const MASK_DIR := "res://assets/kimarite_deck"
const ART_ASPECT := 640.0 / 560.0      # deck_masks.gd SIZE
const CARD := Vector2(204, 0)        # (height: the content's)
const CAT_CARD := Vector2(266, 0)
const SKY_WHITE := 0.8                 # the art's sky, dohyo and straw near white: share to white
const CLAY_K := 0.22                   # the mound, from the sky toward the clay
const STRAW_K := 0.3                   # the bales, from the sky toward the straw
const INDEX_STALE := 86400.0           # s: reindex on open past this age
const UNSEEN_WASH := 0.82
const PROP_GREY := 0.72                # a drill dummy's skin lightness (Style.recolor's greys)

# category colours (Style's Memphis pastels): basic green (its tsuri), fouls and draws coral
const CAT_COLOURS := {
	"kihonwaza": Style.MINT, "nagete": Style.SKY, "kakete": Style.BUTTER, "hineriwaza": Style.LILAC,
	"sorite": Style.PEACH, "tokushuwaza": Color("f6b3cf"), "hiwaza": Color("d9cdb4"), "rulings": Style.CORAL,
}
const RULINGS := [
	{"id": "hikiwake", "kanji": "引分", "english": "draw on time", "category": "rulings", "detected": true},
	{"id": "dotai", "kanji": "同体", "english": "both down at once", "category": "rulings", "detected": true},
	{"id": "hansoku", "kanji": "反則", "english": "foul (the fouler loses)", "category": "rulings", "detected": true},
]

var cards: Array = []            # every ending: kimarite.json entries + RULINGS
var stale_art: Array = []        # ids whose masks predate their pose (code or Pairs edits): museum --masks --stale
var categories: Array = []       # {id, name}
var index := {}                  # runs/kimarite_deck/index.json
var roster := {}                 # id -> wrestler file
var deck := "all"
var category := ""               # "" the categories
var masks := {}                  # id -> [ImageTexture, ImageTexture]

var header_title: Label
var header_count: Label
var deck_pick: OptionButton
var back_button: Button
var grid: HFlowContainer
var scroll: ScrollContainer
var status: Label
var deck_ids: Array = []

var _reindex: Thread
var card_ink := 0.0               # the art's ink lines' opacity (deck_card.gdshader ink)
var _shot := ""
var _shot_wait := -1.0


func _ready() -> void:
	get_tree().root.theme = Style.theme()
	set_anchors_preset(Control.PRESET_FULL_RECT)
	var kim = _json(_root().path_join("data/kimarite.json"))
	categories = kim["categories"].duplicate()
	categories.append({"id": "rulings", "name": "Rulings"})
	cards = kim["kimarite"].duplicate()
	var labels = _json(_root().path_join("data/bout_endings.json"))["endings"]
	for r in RULINGS:
		var c: Dictionary = r.duplicate()
		c["description"] = str(labels.get(c["id"], {}).get("desc", ""))
		c["finish"] = ""
		cards.append(c)
	var prints := DeckMasks.read_prints(ProjectSettings.globalize_path(MASK_DIR))
	for c in cards:
		if prints.get(c["id"], "") != DeckMasks.fingerprint(c["id"]):
			stale_art.append(c["id"])
	if not stale_art.is_empty():
		print("kimarite deck: art out of date for ", ", ".join(stale_art),
			" (re-bake: kimarite_museum.tscn -- --masks --stale)")
	for dir in ["data/wrestlers", "data/wrestlers/prior"]:
		for f in DirAccess.get_files_at(_root().path_join(dir)):
			if f.ends_with(".json"):
				var w = _json(_root().path_join(dir).path_join(f))
				if w is Dictionary:
					w["prior"] = dir.ends_with("prior")
					roster[f.get_basename()] = w
	var reindex := false
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--deck="):
			deck = arg.substr(7)
		elif arg.begins_with("--category="):
			category = arg.substr(11)
		elif arg == "--reindex":
			reindex = true
		elif arg.begins_with("--card-ink="):
			card_ink = float(arg.substr(11))
		elif arg.begins_with("--shot="):
			_shot = arg.substr(7)
	_build_ui()
	_load_index()
	var path := _index_path()
	if reindex or not FileAccess.file_exists(path) \
			or Time.get_unix_time_from_system() - FileAccess.get_modified_time(path) > INDEX_STALE:
		_start_reindex()
	_rebuild()
	if _shot != "":
		_shot_wait = 1.0


static func _root() -> String:
	return ProjectSettings.globalize_path("res://").path_join("..").simplify_path()


static func _json(path: String):
	return JSON.parse_string(FileAccess.get_file_as_string(path)) if FileAccess.file_exists(path) else null


func _index_path() -> String:
	return _root().path_join("runs/kimarite_deck/index.json")


func _load_index() -> void:
	var d = _json(_index_path())
	index = d if d is Dictionary else {}


# ---------------------------------------------------------------------- reindex

func _start_reindex() -> void:
	if _reindex != null:
		return
	status.text = "indexing replays…"
	_reindex = Thread.new()
	_reindex.start(_run_indexer)


func _run_indexer() -> void:
	var py := _root().path_join(".venv/Scripts/python.exe")
	if not FileAccess.file_exists(py):
		py = _root().path_join(".venv/bin/python")
	var out: Array = []
	OS.execute(py, [_root().path_join("scripts/kimarite_deck.py")], out, true)
	_indexed.call_deferred()


func _indexed() -> void:
	_reindex.wait_to_finish()
	_reindex = null
	_load_index()
	_rebuild()


func _exit_tree() -> void:
	if _reindex != null:
		_reindex.wait_to_finish()


# ---------------------------------------------------------------------- the deck's data

## The deck's ending id -> {"n", "first", "last"}.
func _seen() -> Dictionary:
	var decks: Dictionary = index.get("decks", {})
	if deck in ["all", "canon", "honbasho"]:
		return decks.get(deck, {})
	return decks.get("wrestlers", {}).get(deck, {})


func _lost() -> Dictionary:
	return index.get("decks", {}).get("lost", {}).get(deck, {})


func _cards_of(cat: String) -> Array:
	return cards.filter(func(c): return c["category"] == cat)


func _name_of(id: String) -> String:
	var w = roster.get(id)
	return str(w.get("shikona", id)) if w is Dictionary else id


## [skin, belt] of a wrestler as the replay viewer colours them (Style.recolor): a roster skin's
## Memphis tone, a body-randomized one's by size, a made-up one's by its name; the belt the complement.
func _look(id: String, size_t = null) -> Array:
	var skin: Color
	var w = roster.get(id)
	if w is Dictionary and w.get("skin_rgb") is Array:
		var rgb: Array = w["skin_rgb"]
		skin = Style.memphis_skin(Style.memphis_t(Color(rgb[0], rgb[1], rgb[2])))
	elif size_t is Array and size_t.size() >= 2:
		skin = Style.size_skin(float(size_t[0]), float(size_t[1]))
	else:
		skin = Style.memphis_skin((absi(hash(id)) % 1000) / 1000.0)
	return [skin, Style.complement(skin)]


## A seen card's four colours, from its first replay: [winner skin, belt, loser skin, belt].
func _pair_seen(e: Dictionary) -> Array:
	var names: Array = e.get("names", ["", ""])
	var win = e.get("winner")
	var wi := 0 if win == null else int(win)
	var sizes: Dictionary = e.get("size_t", {})
	var a := _look(str(names[wi]), sizes.get(["a_", "b_"][wi]))
	var b := _look(str(names[1 - wi]), sizes.get(["a_", "b_"][1 - wi]))
	if e.get("prop") and wi == 0:
		var l: float = (b[0] as Color).get_luminance()
		b = [Color(PROP_GREY, PROP_GREY, PROP_GREY).lerp(Color(l, l, l), 0.3), Color(l, l, l).darkened(0.55)]
	else:
		b[0] = Style.hue_apart(b[0], [a[0]])
		b[1] = Style.complement(b[0])
	return [a[0], a[1], b[0], b[1]]


## An unseen card's colours: seeded by card and deck, random Memphis skins on "all", random roster
## wrestlers on the canon decks (a wrestler's deck: them, against a random one).
func _pair_unseen(id: String) -> Array:
	var rng := RandomNumberGenerator.new()
	rng.seed = hash(id + "|" + deck)
	var a: Array
	var b: Array
	if deck == "all":
		a = [Style.memphis_skin(rng.randf())]
		b = [Style.hue_apart(Style.memphis_skin(rng.randf()), [a[0]])]
		a.append(Style.complement(a[0]))
		b.append(Style.complement(b[0]))
	else:
		var ids: Array = roster.keys().filter(func(k): return not roster[k].get("prior", false))
		ids.sort()
		var wid: String = deck if roster.has(deck) else ids[rng.randi() % ids.size()]
		var lid: String = ids[rng.randi() % ids.size()]
		while lid == wid and ids.size() > 1:
			lid = ids[rng.randi() % ids.size()]
		a = _look(wid)
		b = _look(lid)
		b[0] = Style.hue_apart(b[0], [a[0]])
		b[1] = Style.complement(b[0])
	return [a[0], a[1], b[0], b[1]]


func _masks(id: String) -> Array:
	if not masks.has(id):
		var out: Array = []
		for i in 2:
			var img := Image.load_from_file(ProjectSettings.globalize_path(MASK_DIR).path_join("%s_%d.png" % [id, i]))
			if img == null or img.is_empty():
				out = []
				break
			img.generate_mipmaps()
			out.append(ImageTexture.create_from_image(img))
		masks[id] = out
	return masks[id]


# ---------------------------------------------------------------------- UI

func _build_ui() -> void:
	var bg := ColorRect.new()
	bg.color = Style.PAPER
	bg.set_anchors_preset(Control.PRESET_FULL_RECT)
	add_child(bg)
	var grain := ColorRect.new()
	grain.set_anchors_preset(Control.PRESET_FULL_RECT)
	grain.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var gm := ShaderMaterial.new()
	gm.shader = load("res://paper.gdshader")
	grain.material = gm
	add_child(grain)

	var col := VBoxContainer.new()
	col.set_anchors_preset(Control.PRESET_FULL_RECT)
	col.offset_left = 28
	col.offset_right = -28
	col.offset_top = 20
	col.offset_bottom = -12
	col.add_theme_constant_override("separation", 14)
	add_child(col)

	var head := HBoxContainer.new()
	head.add_theme_constant_override("separation", 16)
	col.add_child(head)
	back_button = Button.new()
	back_button.text = "←  Categories"
	back_button.pressed.connect(func(): _open_category(""))
	head.add_child(back_button)
	header_title = Label.new()
	header_title.add_theme_font_override("font", Style.font(900))
	header_title.add_theme_font_size_override("font_size", 34)
	header_title.add_theme_color_override("font_color", Style.INK)
	head.add_child(header_title)
	header_count = Label.new()
	header_count.add_theme_font_size_override("font_size", 18)
	header_count.add_theme_color_override("font_color", Style.INK_SOFT)
	header_count.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	head.add_child(header_count)
	status = Label.new()      # (clipped, so a long title never widens the page)
	status.add_theme_color_override("font_color", Style.INK_SOFT)
	status.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	status.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	status.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	status.clip_text = true
	status.custom_minimum_size.x = 40
	head.add_child(status)
	deck_pick = OptionButton.new()
	deck_pick.custom_minimum_size.x = 240
	deck_pick.clip_text = true
	deck_ids = ["all", "canon", "honbasho"]
	deck_pick.add_item("All replays")
	deck_pick.add_item("Canon wrestlers")
	deck_pick.add_item("Honbasho bouts")
	var ids: Array = roster.keys().filter(func(k): return not roster[k].get("prior", false))
	ids.sort_custom(func(x, y): return _name_of(x) < _name_of(y))
	for id in ids:
		deck_ids.append(id)
		deck_pick.add_item("Wrestler: " + _name_of(id))
	deck_pick.item_selected.connect(func(i): _set_deck(deck_ids[i]))
	head.add_child(deck_pick)

	scroll = ScrollContainer.new()
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	col.add_child(scroll)
	grid = HFlowContainer.new()
	grid.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	grid.alignment = FlowContainer.ALIGNMENT_CENTER
	grid.add_theme_constant_override("h_separation", 18)
	grid.add_theme_constant_override("v_separation", 18)
	scroll.add_child(grid)


func _set_deck(d: String) -> void:
	deck = d
	_rebuild()


func _open_category(c: String) -> void:
	category = c
	_rebuild()
	scroll.scroll_vertical = 0


func _rebuild() -> void:
	var di := deck_ids.find(deck)
	if di < 0:
		deck = "all"
		di = 0
	deck_pick.select(di)
	for n in grid.get_children():
		n.queue_free()
	var seen := _seen()
	var total := cards.size()
	var found := cards.filter(func(c): return seen.has(c["id"])).size()
	back_button.visible = category != ""
	if category == "":
		header_title.text = "Kimarite deck"
		header_count.text = "%d / %d endings discovered" % [found, total]
		for c in categories:
			grid.add_child(_category_card(c, seen))
	else:
		var cat := {}
		for c in categories:
			if c["id"] == category:
				cat = c
		var mine := _cards_of(category)
		header_title.text = "%s  ·  %s" % [cat.get("name", category), category]
		header_count.text = "%d / %d discovered" % [mine.filter(func(c): return seen.has(c["id"])).size(), mine.size()]
		var lost := _lost()
		for c in mine:
			grid.add_child(_card(c, seen.get(c["id"]), lost.get(c["id"])))
	if _reindex == null:
		status.text = "%d bouts indexed %s" % [int(index.get("entries", 0)), str(index.get("built", "never"))] \
			if not index.is_empty() else "no index yet"
		if not stale_art.is_empty():
			status.text += "  ·  %d cards' art out of date" % stale_art.size()
			status.tooltip_text = "Poses changed since the bake: " + ", ".join(stale_art) \
				+ "\nre-bake: kimarite_museum.tscn -- --masks --stale"


## The card's frame: a rounded panel in `fill`, its border `edge`.
func _frame(size: Vector2, fill: Color, edge: Color) -> PanelContainer:
	var p := PanelContainer.new()
	p.custom_minimum_size = size
	var sb := StyleBoxFlat.new()
	sb.bg_color = fill
	sb.border_color = edge
	sb.set_border_width_all(3)
	sb.set_corner_radius_all(22)
	sb.content_margin_left = 12
	sb.content_margin_right = 12
	sb.content_margin_top = 12
	sb.content_margin_bottom = 12
	p.add_theme_stylebox_override("panel", sb)
	p.mouse_filter = Control.MOUSE_FILTER_STOP
	p.mouse_default_cursor_shape = Control.CURSOR_POINTING_HAND
	return p


func _art(id: String, colours: Array, ground: Color, wash: float, fade := 1.0) -> Control:
	var tex := _masks(id)
	var r := TextureRect.new()
	r.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	r.stretch_mode = TextureRect.STRETCH_SCALE
	r.texture_filter = CanvasItem.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS
	r.mouse_filter = Control.MOUSE_FILTER_IGNORE
	if tex.is_empty():
		return r
	r.texture = tex[0]
	var m := ShaderMaterial.new()
	m.shader = CardShader
	m.set_shader_parameter("mask_a", tex[0])
	m.set_shader_parameter("mask_b", tex[1])
	for i in 4:
		m.set_shader_parameter(["c_ws", "c_wm", "c_ls", "c_lm"][i], colours[i])
	var sky := _sky(ground)
	m.set_shader_parameter("c_bg", sky)
	m.set_shader_parameter("c_clay", sky.lerp(Color("e7d3bd"), CLAY_K))
	m.set_shader_parameter("c_straw", sky.lerp(Color("eccb7c"), STRAW_K))
	m.set_shader_parameter("c_ink", Style.INK)
	m.set_shader_parameter("ink", card_ink)
	m.set_shader_parameter("wash", wash)
	m.set_shader_parameter("fade", fade)
	r.material = m
	return r


## The art's sky: the card's ground taken most of the way to white.
func _sky(ground: Color) -> Color:
	return ground.lerp(Color.WHITE, SKY_WHITE)


func _art_box(art: Control, w: float, ground: Color) -> Control:
	# the art in a rounded window: a panel clipping it
	var box := PanelContainer.new()
	box.custom_minimum_size = Vector2(w, w / ART_ASPECT)
	var sb := StyleBoxFlat.new()
	sb.bg_color = _sky(ground)
	sb.set_corner_radius_all(14)
	box.add_theme_stylebox_override("panel", sb)
	box.clip_children = CanvasItem.CLIP_CHILDREN_AND_DRAW
	box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	box.add_child(art)
	return box


func _label(text: String, size: int, colour: Color, weight := 700) -> Label:
	var l := Label.new()
	l.text = text
	l.add_theme_font_override("font", Style.font(weight))
	l.add_theme_font_size_override("font_size", size)
	l.add_theme_color_override("font_color", colour)
	l.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	l.mouse_filter = Control.MOUSE_FILTER_IGNORE
	l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	return l


func _category_card(c: Dictionary, seen: Dictionary) -> Control:
	var mine := _cards_of(c["id"])
	var found := mine.filter(func(k): return seen.has(k["id"]))
	var hue: Color = CAT_COLOURS.get(c["id"], Style.GRAY_2)
	var any := not found.is_empty()
	# the art: the category's most seen ending, else its first
	var show: Dictionary = mine[0]
	var best := -1
	for k in found:
		if int(seen[k["id"]]["n"]) > best:
			best = int(seen[k["id"]]["n"])
			show = k
	var p := _frame(CAT_CARD, hue.lerp(Style.PAPER, 0.35) if any else Style.GRAY_1, hue.darkened(0.25) if any else Style.GRAY_3)
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 6)
	v.mouse_filter = Control.MOUSE_FILTER_IGNORE
	p.add_child(v)
	var ground := hue.lerp(Style.PAPER, 0.7) if any else Style.GRAY_2
	var cols := _pair_seen(seen[show["id"]]["first"]) if seen.has(show["id"]) else _pair_unseen(show["id"])
	v.add_child(_art_box(_art(show["id"], cols, ground, 0.0 if any else UNSEEN_WASH), CAT_CARD.x - 24, ground))
	var nl := _label(str(c["name"]), 20, Style.INK, 900)
	nl.autowrap_mode = TextServer.AUTOWRAP_OFF
	nl.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	nl.custom_minimum_size.x = 40
	v.add_child(nl)
	v.add_child(_label(str(c["id"]), 15, Style.INK_SOFT, 600))
	v.add_child(_label("%d / %d" % [found.size(), mine.size()], 20, Style.INK if any else Style.INK_SOFT, 800))
	var bar := ProgressBar.new()
	bar.show_percentage = false
	bar.max_value = mine.size()
	bar.value = found.size()
	bar.custom_minimum_size.y = 10
	var fill := StyleBoxFlat.new()
	fill.bg_color = hue.darkened(0.2)
	fill.set_corner_radius_all(5)
	var back := StyleBoxFlat.new()
	back.bg_color = Style.PAPER
	back.set_corner_radius_all(5)
	bar.add_theme_stylebox_override("fill", fill)
	bar.add_theme_stylebox_override("background", back)
	bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	v.add_child(bar)
	p.tooltip_text = "%s: %d of %d endings seen in this deck" % [c["name"], found.size(), mine.size()]
	p.gui_input.connect(func(ev): if _clicked(ev): _open_category(c["id"]))
	return p


func _card(k: Dictionary, s, lost) -> Control:
	var id := str(k["id"])
	var hue: Color = CAT_COLOURS.get(k["category"], Style.GRAY_2)
	var known := bool(k.get("detected", false))
	var got := s is Dictionary
	var p := _frame(CARD, hue.lerp(Style.PAPER, 0.3) if got else Style.GRAY_1,
		hue.darkened(0.25) if got else (Style.GRAY_3 if known else Style.GRAY_2))
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 3)
	v.mouse_filter = Control.MOUSE_FILTER_IGNORE
	p.add_child(v)
	var ground := hue.lerp(Style.PAPER, 0.7) if got else Style.GRAY_2
	var cols := _pair_seen(s["first"]) if got else _pair_unseen(id)
	v.add_child(_art_box(_art(id, cols, ground, 0.0 if got else UNSEEN_WASH, 1.0 if known else 0.35), CARD.x - 24, ground))
	var ink := Style.INK if got else Style.INK_SOFT
	v.add_child(_label(id.capitalize(), 20, ink, 900))
	v.add_child(_label(str(k.get("kanji", "")), 17, ink, 700))
	v.add_child(_label(str(k.get("english", "")), 13, Style.INK_SOFT, 600))
	var foot := ""
	if got:
		foot = "×%d" % int(s["n"])
	elif not known:
		foot = "not in the rules yet"
	if lost is Dictionary:
		foot += ("  ·  " if foot != "" else "") + "lost to ×%d" % int(lost["n"])
	var fl := _label(foot, 15, hue.darkened(0.45) if got else Style.INK_SOFT, 800)
	fl.size_flags_vertical = Control.SIZE_EXPAND_FILL
	fl.vertical_alignment = VERTICAL_ALIGNMENT_BOTTOM
	v.add_child(fl)
	var tip := "%s  %s\n%s" % [id.capitalize(), k.get("kanji", ""), k.get("description", "")]
	if got:
		tip += "\n\nfirst: %s\nlatest: %s\n\nclick: open the first replay" % [_describe(s["first"]), _describe(s["last"])]
		p.gui_input.connect(func(ev): if _clicked(ev): _open_replay(s["first"], id))
	elif not known:
		tip += "\n\nThe ending rules (data/bout_endings.json) can't name this one yet."
	else:
		tip += "\n\nNot seen in this deck yet."
		p.mouse_default_cursor_shape = Control.CURSOR_ARROW
	p.tooltip_text = tip
	return p


func _describe(e: Dictionary) -> String:
	var names: Array = e.get("names", [])
	var w = e.get("winner")
	var who := ""
	if names.size() >= 2:
		who = "%s beat %s" % [_name_of(names[int(w)]), _name_of(names[1 - int(w)])] if w != null \
			else "%s and %s" % [_name_of(names[0]), _name_of(names[1])]
	var when := Time.get_datetime_string_from_unix_time(int(e.get("mtime", 0)), true)
	var where: String = e.get("path", "")
	if where == "" and e.has("basho"):
		where = "basho %s day %s bout %s (no replay)" % [e["basho"], e.get("day"), e.get("index")]
	return "%s, %s\n   %s" % [who, when, where]


func _clicked(ev: InputEvent) -> bool:
	return ev is InputEventMouseButton and ev.pressed and ev.button_index == MOUSE_BUTTON_LEFT


## The replay viewer on the card's first replay, through the F3 switcher (so ← Back returns here),
## with the ending chart up.
func _open_replay(e: Dictionary, id: String) -> void:
	var path: String = e.get("path", "")
	if path == "":
		status.text = "that bout was fought without a replay"
		return
	var abs_path := _root().path_join(path)
	if not FileAccess.file_exists(abs_path):
		status.text = "the replay is gone: " + path
		return
	var sw = get_node_or_null("/root/Switcher")
	var entry := {"label": "Replay: " + id.capitalize(), "scene": "res://main.tscn",
		"args": ["--replay=" + abs_path, "--endings=1"]}
	if sw:
		sw.go(entry)


func _input(event: InputEvent) -> void:
	if not (event is InputEventKey and event.pressed and not event.echo):
		return
	match event.keycode:
		KEY_ESCAPE, KEY_BACKSPACE:
			if category != "":
				_open_category("")
		KEY_TAB:
			var i := (deck_ids.find(deck) + (-1 if event.shift_pressed else 1) + deck_ids.size()) % deck_ids.size()
			_set_deck(deck_ids[i])
		KEY_R:
			_start_reindex()
		KEY_I:
			card_ink = 0.0 if card_ink > 0.0 else 0.9
			_rebuild()


func _process(delta: float) -> void:
	if _shot_wait > 0.0:
		_shot_wait -= delta
		if _shot_wait <= 0.0:
			await RenderingServer.frame_post_draw
			get_viewport().get_texture().get_image().save_png(_shot)
			get_tree().quit()
