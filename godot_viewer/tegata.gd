extends Control
## A wrestler's tegata: a square-ish paper card (a shikishi) with their palm
## print, their shikona brushed big over it, a seal of their rank and their name.
##
## The print comes from data/tegata/<id>.png (scripts/tegata_lab.py --export:
## per band signed distances, so the outline, colours and riso look are all
## drawn here by tegata.gdshader). Colours follow the wrestler: the light band
## a pale tint of their Memphis skin hue, the middle band the hue itself, the
## deepest press their mawashi colour (its complement), lines a dark shade of it.
##
## The shikona and the seal are printed like the banzuke (banzuke_ink.gdshader:
## ink thinning in patches, paper specks, ragged edges, a few spatters), the
## kanji large, thin and see-through, packed so they overlap down the card.
## The seal reads the rank as written on the banzuke (banzuke_data.gd): the
## rank's two kanji down the right, and down the left the maegashira number or
## the side (東 / 西) for the titled ranks.

const Style = preload("res://style.gd")
const Roster = preload("res://roster_data.gd")
const BanzukeInk = preload("res://banzuke_ink.gd")
const BanzukeData = preload("res://banzuke_data.gd")

const CARD := Vector2(360, 440)
const RADIUS := 28
const BORDER := 4
const FRAME_INSET := 13.0       # the hue-coloured inner rule, like a shikishi's gilt edge
const PRINT_H := 408.0          # the print image's height: all prints share one mm scale
const PRINT_AT := Vector2(-25, -16)   # keeps the print centred where it was at 340 px
const PRINT_JITTER := Vector2(12, 10)   # how far (px) the print may sit off PRINT_AT
const MAX_TILT := deg_to_rad(25.0)      # and how far off straight
const KANJI_RECT := Rect2(186, 20, 154, 334)   # the shikona's column, over the print
const KANJI_GAP := -0.24        # space between kanji, a share of their size (<0: overlap)
const KANJI_WEIGHT := -0.6      # brush weight (FontVariation embolden; <0 thinner)
const KANJI_INK := Color(0.18, 0.18, 0.27, 0.74)
const SPATTERS := 4
const SEAL := Rect2(282, 354, 50, 50)
const SEAL_JITTER := Vector2(8, 8)
const SEAL_MAX_TURN := 0.3
const SEAL_RED := Color("e0533f")

## Yokozuna and ozeki for the made-up order used before any basho is run
## (banzuke_data.entries demo_titles); the lab sets it with --titles=Y,O.
static var demo_titles := [0, 0]
static var _ranks := {}

var wrestler_id := ""
var hue := Style.CORAL
var _w := {}
var _stable := {}
var seal_rect := SEAL           # where this card's seal landed
var seal_turn := 0.0
var rank := {}                  # the wrestler's banzuke_data entry ({} if unranked)
var ink_seed := 0
var ink_mats: Array = []        # every material with banzuke-ink noise: kept at one grain scale


static func meta() -> Dictionary:
	var path := Roster.dir().path_join("tegata/meta.json")
	if not FileAccess.file_exists(path):
		return {}
	var d = JSON.parse_string(FileAccess.get_file_as_string(path))
	return d if d is Dictionary else {}


## Every wrestler's banzuke entry by id (read once).
static func ranks() -> Dictionary:
	var key := "%d,%d" % demo_titles
	if not _ranks.has(key):
		var by_id := {}
		for e in BanzukeData.entries(1, demo_titles):
			by_id[e["id"]] = e
		_ranks[key] = by_id
	return _ranks[key]


## The seal's two columns, right then left: the rank's kanji, then the
## maegashira number or the side.
static func seal_columns(e: Dictionary) -> Array:
	if e.is_empty():
		return []
	var right: String = BanzukeData.GROUP_KANJI[e["group"]]
	var left: String = BanzukeData.kanji_number(int(e["num"])) if e["group"] == "maegashira" 		else BanzukeData.SIDE_KANJI[e["side"]]
	return [right, left]


## The wrestler's Memphis skin hue (as on their stat card and body).
static func hue_for(w: Dictionary) -> Color:
	var rgb: Array = w.get("skin_rgb", [])
	if rgb.size() < 3:
		return Style.CORAL
	return Style.memphis_skin(Style.monk_t(Color(rgb[0], rgb[1], rgb[2])))


func setup(id: String) -> void:
	wrestler_id = id
	_w = Roster.load_entry("wrestlers", id)
	_stable = Roster.load_entry("stables", str(_w.get("stable", "")))
	hue = hue_for(_w)
	rank = ranks().get(id, {})
	custom_minimum_size = CARD
	size = CARD
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	for c in get_children():
		c.queue_free()

	var card := Panel.new()
	var box := Style.with_shadow(Style.box(Style.PAPER, RADIUS), Vector2(0, 8), 0.16)
	box.set_border_width_all(BORDER)
	box.border_color = Style.INK
	card.add_theme_stylebox_override("panel", box)
	card.size = CARD
	card.clip_children = CanvasItem.CLIP_CHILDREN_AND_DRAW
	card.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(card)

	# paper grain, clipped to the card's rounded shape
	var grain := ColorRect.new()
	grain.size = CARD
	grain.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var gm := ShaderMaterial.new()
	gm.shader = load("res://paper.gdshader")
	gm.set_shader_parameter("grain", 0.06)
	gm.set_shader_parameter("vignette", 0.0)
	grain.material = gm
	card.add_child(grain)

	var rng := RandomNumberGenerator.new()
	rng.seed = hash(id)
	var print_rect := _print(rng)
	if print_rect:
		card.add_child(print_rect)
	seal_rect = Rect2(SEAL.position + Vector2(rng.randf_range(-1, 1), rng.randf_range(-1, 1)) * SEAL_JITTER, SEAL.size)
	seal_turn = rng.randf_range(-SEAL_MAX_TURN, SEAL_MAX_TURN)
	ink_seed = rng.randi()

	var ink := Ink.new()
	ink.card = self
	ink.size = CARD
	ink.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(ink)
	var brush := Brush.new()
	brush.card = self
	brush.size = CARD
	brush.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var bm := ShaderMaterial.new()
	bm.shader = load("res://banzuke_ink.gdshader")
	bm.set_shader_parameter("thin", 0.2)
	bm.set_shader_parameter("skip", 0.22)
	brush.material = bm
	ink_mats.append(bm)
	add_child(brush)
	# the name and stable, printed too, but kept legible: rougher than nothing,
	# thinning toward the pill's colour rather than brown-black
	var letters := Lettering.new()
	letters.card = self
	letters.size = CARD
	letters.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var lm := ShaderMaterial.new()
	lm.shader = bm.shader
	lm.set_shader_parameter("thin", 0.2)
	lm.set_shader_parameter("skip", 0.22)
	lm.set_shader_parameter("rough", 0.55)
	lm.set_shader_parameter("thin_ink", hue.lightened(0.35))
	letters.material = lm
	ink_mats.append(lm)
	add_child(letters)
	var cols := seal_columns(rank)
	if not cols.is_empty():
		var seal := Seal.new()
		seal.card = self
		seal.cols = cols
		seal.position = seal_rect.position
		seal.size = seal_rect.size
		seal.pivot_offset = seal_rect.size * 0.5
		seal.rotation = seal_turn
		# its own ink: fades less, and toward a deeper red rather than brown-black
		var sm := ShaderMaterial.new()
		sm.shader = bm.shader
		sm.set_shader_parameter("thin", 0.1)
		sm.set_shader_parameter("skip", 0.25)
		sm.set_shader_parameter("thin_ink", SEAL_RED.darkened(0.25))
		seal.material = sm
		ink_mats.append(sm)
		seal.mouse_filter = Control.MOUSE_FILTER_IGNORE
		brush.add_child(seal)


func _print(rng: RandomNumberGenerator) -> Control:
	var m := meta()
	var path := Roster.dir().path_join("tegata/%s.png" % wrestler_id)
	if m.is_empty() or not FileAccess.file_exists(path):
		push_warning("tegata: no print for %s (run scripts/tegata_lab.py --export)" % wrestler_id)
		return null
	var img := Image.load_from_file(path)
	var tex := ImageTexture.create_from_image(img)
	var px: Array = m["size_px"]
	var mm_per_px := float(m["mm_per_px"])
	var r := ColorRect.new()
	r.size = Vector2(PRINT_H * float(px[0]) / float(px[1]), PRINT_H)
	r.position = PRINT_AT + Vector2(rng.randf_range(-1, 1), rng.randf_range(-1, 1)) * PRINT_JITTER
	r.pivot_offset = r.size * 0.5
	r.rotation = rng.randf_range(-MAX_TILT, MAX_TILT)
	r.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var mat := ShaderMaterial.new()
	mat.shader = load("res://tegata.gdshader")
	mat.set_shader_parameter("sdf", tex)
	mat.set_shader_parameter("range_mm", float(m["range_mm"]))
	mat.set_shader_parameter("tex_mm", Vector2(float(px[0]), float(px[1])) * mm_per_px)
	var c := colours(hue)
	mat.set_shader_parameter("fill_0", c[0])
	mat.set_shader_parameter("fill_1", c[1])
	mat.set_shader_parameter("fill_2", c[2])
	mat.set_shader_parameter("line", c[3])
	mat.set_shader_parameter("paper", Style.PAPER)
	mat.set_shader_parameter("outer_mm", 0.0)   # no lines: flat colour only
	mat.set_shader_parameter("inner_mm", 0.0)
	mat.set_shader_parameter("seed", rng.randf() * 100.0)
	mat.set_shader_parameter("shift_1", Vector2(rng.randf_range(-1, 1), rng.randf_range(-1, 1)))
	mat.set_shader_parameter("shift_2", Vector2(rng.randf_range(-1, 1), rng.randf_range(-1, 1)))
	r.material = mat
	ink_mats.append(mat)
	return r


## Band fills (light, middle, deep) and the line colour for a skin hue.
static func colours(h: Color) -> Array:
	var deep := Style.complement(h)
	return [
		Color.from_hsv(h.h, h.s * 0.45, 0.98),
		h,
		deep,
		h.darkened(0.6).lerp(Style.INK, 0.5),
	]


## The frame, drawn over the print.
class Ink extends Control:
	var card

	func _draw() -> void:
		var hue: Color = card.hue
		var inset := Rect2(Vector2.ONE * card.FRAME_INSET, card.CARD - Vector2.ONE * card.FRAME_INSET * 2.0)
		var frame := StyleBoxFlat.new()
		frame.draw_center = false
		frame.set_border_width_all(3)
		frame.border_color = hue.darkened(0.1)
		frame.set_corner_radius_all(card.RADIUS - 10)
		frame.anti_aliasing = true
		draw_style_box(frame, inset)


## The brushed and stamped part, through banzuke_ink.gdshader: the shikona, big
## and see-through over the print, a few spatters, and the rank seal.
class Brush extends Control:
	var card

	func _draw() -> void:
		# the ink texture is in screen pixels: keep its grain the same on the card
		# at any zoom (1 at a card 900 px tall, about a banzuke column's scale)
		var screen := (get_viewport().get_final_transform() * get_global_transform_with_canvas()).x.length()
		var ink_scale: float = screen * card.CARD.y / 900.0
		for m in card.ink_mats:
			(m as ShaderMaterial).set_shader_parameter("scale", ink_scale)
		var kanji := str(card._w.get("shikona_kanji", ""))
		var kr: Rect2 = card.KANJI_RECT
		if kanji != "":
			BanzukeInk.vertical(self, kanji, kr, card.KANJI_INK, card.KANJI_WEIGHT, 1.0, 1.0, 0.0, card.KANJI_GAP, false)
			BanzukeInk.spatter(self, kr.grow(-10), card.SPATTERS, 0.45, card.ink_seed, card.KANJI_INK)


## The rank seal: a red rounded square with the rank cut out of it, set down at
## an angle (a child of Brush, with its own ink material).
class Seal extends Control:
	var card
	var cols: Array = []

	func _draw() -> void:
		var seal := StyleBoxFlat.new()
		seal.bg_color = card.SEAL_RED
		seal.set_corner_radius_all(8)
		seal.anti_aliasing = true
		draw_style_box(seal, Rect2(Vector2.ZERO, size))
		# right column first; each fills the seal's height whatever its length
		var inner := Rect2(Vector2.ZERO, size).grow(-size.x * 0.1)
		var half := inner.size.x * 0.5
		BanzukeInk.vertical(self, cols[0], Rect2(inner.position + Vector2(half, 0), Vector2(half, inner.size.y)),
			Style.PAPER, 0.5, 0.96, 2.2, 0.5, -0.08, true)
		BanzukeInk.vertical(self, cols[1], Rect2(inner.position, Vector2(half, inner.size.y)),
			Style.PAPER, 0.5, 0.96, 2.2, 0.5, -0.08, true)


## The shikona in English and the stable's pill, through banzuke_ink.gdshader.
class Lettering extends Control:
	var card

	func _draw() -> void:
		var w: Dictionary = card._w
		var hue: Color = card.hue
		var shikona := str(w.get("shikona", card.wrestler_id)).to_upper()
		var nf := Style.font(800)
		var left: float = card.FRAME_INSET + 16.0
		var width: float = card.CARD.x - left * 2.0
		var ns := 20
		while ns > 12 and nf.get_string_size(shikona, HORIZONTAL_ALIGNMENT_LEFT, -1, ns).x > width:
			ns -= 1
		draw_string(nf, Vector2(left, 386), shikona, HORIZONTAL_ALIGNMENT_LEFT, width, ns, Style.INK)
		var stable := str(card._stable.get("name", "")).to_upper()
		if stable != "":
			var sf := Style.font(700)
			var ss := sf.get_string_size(stable, HORIZONTAL_ALIGNMENT_LEFT, -1, 11)
			var pill := Rect2(Vector2(left, 396), ss + Vector2(18, 8))
			draw_style_box(Style.box(hue.lightened(0.35), 99), pill)
			draw_string(sf, pill.position + Vector2(9, 4 + sf.get_ascent(11)), stable, HORIZONTAL_ALIGNMENT_LEFT, -1, 11, Style.INK)
