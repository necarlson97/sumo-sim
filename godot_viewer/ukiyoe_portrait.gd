extends Control
## A wrestler's ukiyo-e portrait: a woodblock print of them standing in their
## personality's pose under a bokashi sky in their stable's hue, their name
## across the top, a red seal with their shikona kanji in the top right, and
## their stable's symbol at the bottom left.
##
## The figure comes from Python (`scripts\ukiyoe.py --export`, docs/ukiyoe.md):
## data/ukiyoe/<id>.png (flat blocks and lines, clear background, fitted to the
## wrestler's height and girth on the roster's one scale). The background is
## drawn here (ukiyoe_bg.gdshader, planned by ukiyoe_bg.gd: paper, a bokashi
## sky in the stable's hue, clouds, ground strokes), and both are printed on one
## sheet (ukiyoe_print.gdshaderinc: the same paper and baren, the same seed;
## the figure through ukiyoe_figure.gdshader). `drift` > 0 animates the clouds
## (they drift with the wind and meander), `time` sets their moment for a
## still. The name, seal and symbol are printed like the
## banzuke and the tegata (banzuke_ink.gdshader): the name left bare in the sky
## block, paper-coloured; the seal red, its kanji cut out of it; the symbol a
## charcoal stamp in the stable's hue.
##
## Use: `var p := UkiyoePortrait.new(); add_child(p); p.setup(id)`; it is CARD
## big (scale it as any Control). res://ukiyoe_lab.tscn shows them.

const Style = preload("res://style.gd")
const Roster = preload("res://roster_data.gd")
const BanzukeInk = preload("res://banzuke_ink.gd")
const UkiyoeBg = preload("res://ukiyoe_bg.gd")

const CARD := Vector2(360, 480)             # the print's 1080 x 1440 at a third
const PAPER := UkiyoeBg.PAPER
const NAME_RECT := Rect2(20, 13, 0, 22)     # left, top, (width: up to the seal), cap height at most
const NAME_TRACK := 0.12                    # letter spacing, a share of the size
const SEAL_W := 30.0                        # the seal's width; its height follows the kanji
const SEAL_AT := Vector2(CARD.x - 18.0 - SEAL_W, 14.0)   # its top left
const SEAL_JITTER := Vector2(2, 2)
const SEAL_MAX_TURN := 0.04
const SEAL_RED := Color("c8402e")
const SYMBOL := Rect2(16, 348, 64, 64)      # the stable's symbol, bottom left, in the sky just above the ground's strokes (their tops reach 0.89 of the height)
const SYMBOL_LIGHT := 0.22                  # its OKLab lightness: near charcoal
const SYMBOL_CHROMA := 0.45                 # its OK HSL saturation: just enough to carry the hue
const SHADOW := 0.14

var wrestler_id := ""
var _w := {}
var _stable := {}
var symbol_colour := Style.INK
var seal_rect := Rect2()
var ink_mats: Array = []        # every material with print noise in screen pixels: kept at one grain scale
var bg_plan := {}
var bg_mat: ShaderMaterial = null
## Clouds' speed (1: ukiyoe_bg.gd WIND); 0 holds them still. Set before or after setup.
var drift := 0.0
## The clouds' moment (seconds of drift); advanced by `drift` each frame.
var time := 0.0:
	set(v):
		time = v
		if bg_mat:
			UkiyoeBg.drift(bg_mat, bg_plan, time)


## The pictures' meta (canvas, px per cm, per wrestler pose and figure box), {} if not exported.
static func meta() -> Dictionary:
	var path := Roster.dir().path_join("ukiyoe/meta.json")
	if not FileAccess.file_exists(path):
		return {}
	var d = JSON.parse_string(FileAccess.get_file_as_string(path))
	return d if d is Dictionary else {}


## The stable's symbol colour: near charcoal, in the hue of the stable's colour.
static func symbol_colour_for(stable: Dictionary) -> Color:
	var turn := float(stable.get("hue", 0.6))
	var h := Color.from_hsv(fposmod(turn, 1.0), 0.8, 0.9).ok_hsl_h
	return Color.from_ok_hsl(h, SYMBOL_CHROMA, SYMBOL_LIGHT)


static func _texture(path: String) -> Texture2D:
	if not FileAccess.file_exists(path):
		return null
	var img := Image.load_from_file(path)
	if img == null:
		return null
	img.generate_mipmaps()
	return ImageTexture.create_from_image(img)


func setup(id: String) -> void:
	wrestler_id = id
	_w = Roster.load_entry("wrestlers", id)
	_stable = Roster.load_entry("stables", str(_w.get("stable", "")))
	symbol_colour = symbol_colour_for(_stable)
	custom_minimum_size = CARD
	size = CARD
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	ink_mats.clear()
	for c in get_children():
		c.queue_free()
	var rng := RandomNumberGenerator.new()
	rng.seed = hash(id)

	var card := Panel.new()
	var box := Style.with_shadow(Style.box(PAPER, 0), Vector2(0, 5), SHADOW)
	box.shadow_size = 8
	card.add_theme_stylebox_override("panel", box)
	card.size = CARD
	card.clip_children = CanvasItem.CLIP_CHILDREN_AND_DRAW
	card.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(card)

	var fig_tex := _texture(Roster.dir().path_join("ukiyoe/%s.png" % id))
	if fig_tex == null:
		push_warning("ukiyoe_portrait: no figure for %s (run scripts/ukiyoe.py --export)" % id)
	var print_px := Vector2(fig_tex.get_size()) if fig_tex else Vector2(1080, 1440)
	bg_plan = UkiyoeBg.plan(id, float(_stable.get("hue", 0.6)), print_px)
	var bg := ColorRect.new()
	_fill(bg)
	bg_mat = ShaderMaterial.new()
	bg_mat.shader = load("res://ukiyoe_bg.gdshader")
	UkiyoeBg.apply(bg_mat, bg_plan)
	UkiyoeBg.drift(bg_mat, bg_plan, time)
	bg.material = bg_mat
	card.add_child(bg)

	# the name: paper left bare in the sky block, so under the figure
	var letters := Lettering.new()
	letters.card = self
	_fill(letters)
	var lm := _ink_material(0.12, 0.2, 0.5, PAPER.darkened(0.08))
	lm.set_shader_parameter("msdf_px_range", float(Style.MSDF_PX_RANGE))
	lm.set_shader_parameter("msdf_rough", 1.2)
	letters.material = lm
	card.add_child(letters)

	if fig_tex:
		var fig := _rect(fig_tex)
		var fm := ShaderMaterial.new()
		fm.shader = load("res://ukiyoe_figure.gdshader")
		fm.set_shader_parameter("paper", PAPER)
		fm.set_shader_parameter("print_px", print_px)
		fm.set_shader_parameter("seed", bg_plan["seed"])     # the background's: one sheet
		fig.material = fm
		card.add_child(fig)

	# the stable's symbol, stamped over the ground
	var stamp := Symbol.new()
	stamp.card = self
	_fill(stamp)
	stamp.material = _ink_material(0.14, 0.24, 0.6, symbol_colour.lightened(0.25))
	card.add_child(stamp)

	# the seal, last: the printer's stamp goes on over everything
	var kanji := str(_w.get("shikona_kanji", ""))
	if kanji != "":
		var n := kanji.length()
		var sz := Vector2(SEAL_W, SEAL_W * (0.18 + 0.86 * n))
		seal_rect = Rect2(SEAL_AT + Vector2(rng.randf_range(-1, 1), rng.randf_range(-1, 1)) * SEAL_JITTER, sz)
		var seal := Seal.new()
		seal.card = self
		seal.kanji = kanji
		seal.position = seal_rect.position
		seal.size = sz
		seal.pivot_offset = sz * 0.5
		seal.rotation = rng.randf_range(-SEAL_MAX_TURN, SEAL_MAX_TURN)
		seal.mouse_filter = Control.MOUSE_FILTER_IGNORE
		seal.material = _ink_material(0.1, 0.22, 0.55, SEAL_RED.darkened(0.25))
		card.add_child(seal)


func _process(delta: float) -> void:
	if drift != 0.0 and bg_mat:
		time += delta * drift


func _rect(tex: Texture2D) -> TextureRect:
	var r := TextureRect.new()
	r.texture = tex
	r.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	r.stretch_mode = TextureRect.STRETCH_SCALE
	r.texture_filter = CanvasItem.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS
	r.size = CARD
	r.mouse_filter = Control.MOUSE_FILTER_IGNORE
	return r


func _fill(c: Control) -> void:
	c.size = CARD
	c.mouse_filter = Control.MOUSE_FILTER_IGNORE


func _ink_material(thin: float, skip: float, rough: float, thin_ink: Color) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = load("res://banzuke_ink.gdshader")
	m.set_shader_parameter("thin", thin)
	m.set_shader_parameter("skip", skip)
	m.set_shader_parameter("rough", rough)
	m.set_shader_parameter("thin_ink", thin_ink)
	ink_mats.append(m)
	return m


## The ink noise is in screen pixels: keep its grain the same on the print at
## any zoom (1 at a print 900 px tall, as the tegata).
func _update_ink_scale(ci: CanvasItem) -> void:
	var screen := (ci.get_viewport().get_final_transform() * ci.get_global_transform_with_canvas()).x.length()
	for m in ink_mats:
		(m as ShaderMaterial).set_shader_parameter("scale", screen * CARD.y / 900.0)


## The English shikona across the top, in spaced capitals, paper-coloured.
class Lettering extends Control:
	var card

	func _draw() -> void:
		card._update_ink_scale(self)
		var name := str(card._w.get("shikona", card.wrestler_id)).to_upper()
		var f := Style.font(800, true)
		var left: float = card.NAME_RECT.position.x
		var right: float = (card.seal_rect.position.x - 10.0) if card.seal_rect.size.x > 0.0 \
			else card.CARD.x - left
		var width := right - left
		var cap := BanzukeInk.cap_height(f)
		var px := maxi(int(card.NAME_RECT.size.y / cap), 8)
		while px > 8 and _tracked(f, name, px) > width:
			px -= 1
		var x := left + (width - _tracked(f, name, px)) * 0.5
		var base: float = card.NAME_RECT.position.y + cap * px
		for i in name.length():
			draw_char(f, Vector2(x, base), name[i], px, card.PAPER)
			x += f.get_char_size(name.unicode_at(i), px).x + card.NAME_TRACK * px

	func _tracked(f: Font, s: String, px: int) -> float:
		return f.get_string_size(s, HORIZONTAL_ALIGNMENT_LEFT, -1, px).x + card.NAME_TRACK * px * (s.length() - 1)


## The stable's symbol (its icon's silhouette) in the near-charcoal stable colour.
class Symbol extends Control:
	var card

	func _draw() -> void:
		var icon: Texture2D = BanzukeInk.stable_icon(str(card._stable.get("id", "")))
		if icon:
			var r: Rect2 = card.SYMBOL
			var k := minf(r.size.x / icon.get_width(), r.size.y / icon.get_height())
			var s := Vector2(icon.get_size()) * k
			draw_texture_rect(icon, Rect2(r.position + Vector2(0, r.size.y - s.y), s), false, card.symbol_colour)


## The seal: a red rounded oblong with the shikona's kanji cut out of it.
class Seal extends Control:
	var card
	var kanji := ""

	func _draw() -> void:
		var box := StyleBoxFlat.new()
		box.bg_color = card.SEAL_RED
		box.set_corner_radius_all(3)
		box.anti_aliasing = true
		draw_style_box(box, Rect2(Vector2.ZERO, size))
		var inner := Rect2(Vector2.ZERO, size).grow(-size.x * 0.12)
		BanzukeInk.vertical(self, kanji, inner, card.PAPER, 0.6, 0.98, 1.6, 0.5, -0.06, true)
