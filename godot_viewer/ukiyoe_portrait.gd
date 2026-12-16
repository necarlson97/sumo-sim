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
const SYMBOL := Rect2(16, 354, 58, 58)      # the stable's symbol's stamp box, bottom left, in the sky just above the ground's strokes (their tops reach 0.89 of the height)
const SYMBOL_PAD := 0.13                    # the symbol's inset in its box, a share of the box
const SYMBOL_CLEAR := 8.0                   # the box moved up until this far (card px) from the figure, if it touches it
const SYMBOL_LIGHT := 0.22                  # its OKLab lightness: near charcoal
const SYMBOL_CHROMA := 0.45                 # its OK HSL saturation: just enough to carry the hue
const SHADOW := 0.14
const STAMP_ROUGH := 0.25                   # the stamps' edges: the block margin's roughness times this
const STAMP_STEP := 0.2                     # px between their edge's points

var wrestler_id := ""
var _w := {}
var _stable := {}
var symbol_colour := Style.INK
var seal_rect := Rect2()
var symbol_rect := SYMBOL       # where the symbol is drawn (SYMBOL, raised clear of the figure)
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


static func _image(path: String) -> Image:
	if not FileAccess.file_exists(path):
		return null
	return Image.load_from_file(path)


## The symbol box's rect: SYMBOL, or raised until it is SYMBOL_CLEAR from the figure's silhouette.
static func symbol_rect_for(fig: Image) -> Rect2:
	if fig == null:
		return SYMBOL
	var s := Vector2i(SYMBOL.size) + Vector2i(2, 2)       # a px over, for its turn
	var at := Vector2i(SYMBOL.position) - Vector2i(1, 1)
	var m := fig.duplicate() as Image
	m.clear_mipmaps()
	m.resize(int(CARD.x), int(CARD.y), Image.INTERPOLATE_BILINEAR)
	# the figure's mask, grown by SYMBOL_CLEAR (a square), over the columns the symbol spans
	var c := int(SYMBOL_CLEAR)
	var x0 := maxi(at.x - c, 0)
	var x1 := mini(at.x + s.x + c, int(CARD.x))
	var w := x1 - x0
	var h := int(CARD.y)
	var row := PackedInt32Array()
	row.resize((w + 1) * h)
	for y in h:                     # per row, prefix counts of figure pixels
		var acc := 0
		for x in w:
			if m.get_pixel(x0 + x, y).a > 0.05:
				acc += 1
			row[y * (w + 1) + x + 1] = acc
	var col := PackedInt32Array()   # the row-grown mask, prefix counted down each column
	col.resize(w * (h + 1))
	for x in w:
		var lo := maxi(x - c, 0)
		var hi := mini(x + c + 1, w)
		var acc := 0
		for y in h:
			if row[y * (w + 1) + hi] - row[y * (w + 1) + lo] > 0:
				acc += 1
			col[x * (h + 1) + y + 1] = acc
	var blocked := func(x: int, y: int) -> bool:
		if y < 0:
			return false
		var cx := x - x0
		var a := maxi(y - c, 0)
		var b := mini(y + c + 1, h)
		return col[cx * (h + 1) + b] - col[cx * (h + 1) + a] > 0
	var pts: Array[Vector2i] = []   # the box's outline and a sparse grid inside (the figure is thicker than its spacing)
	for y in s.y:
		for x in s.x:
			if x == 0 or y == 0 or x == s.x - 1 or y == s.y - 1 or (x % 4 == 0 and y % 4 == 0):
				pts.append(Vector2i(x, y))
	var dy := 0
	while at.y - dy > 0:
		var hit := false
		for q in pts:
			if blocked.call(at.x + q.x, at.y - dy + q.y):
				hit = true
				break
		if not hit:
			break
		dy += 1
	return Rect2(SYMBOL.position - Vector2(0, dy), SYMBOL.size)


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

	var fig_img := _image(Roster.dir().path_join("ukiyoe/%s.png" % id))
	var fig_tex: Texture2D = null
	if fig_img:
		symbol_rect = symbol_rect_for(fig_img)
		fig_img.generate_mipmaps()
		fig_tex = ImageTexture.create_from_image(fig_img)
	else:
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

	# the stable's symbol, in a paper-coloured stamp box (as the seal, but paper)
	var stamp := Symbol.new()
	stamp.card = self
	stamp.position = symbol_rect.position + Vector2(rng.randf_range(-1, 1), rng.randf_range(-1, 1)) * SEAL_JITTER
	stamp.size = symbol_rect.size
	stamp.pivot_offset = symbol_rect.size * 0.5
	stamp.rotation = rng.randf_range(-SEAL_MAX_TURN, SEAL_MAX_TURN)
	stamp.mouse_filter = Control.MOUSE_FILTER_IGNORE
	stamp.material = _ink_material(0.1, 0.22, 0.55, PAPER.darkened(0.08))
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


## A stamp's box (rounded, 3 px corners) with an edge as rough as the block margin's (ukiyoe_bg.gdshader
## block_edge, the same noise scales in card px) at STAMP_ROUGH of its strength, the odd chip out of it.
func draw_rough_box(ci: CanvasItem, sz: Vector2, colour: Color, sd: int) -> void:
	var rad := 3.0
	var s := float(sd % 10007) * 0.37
	var pts := PackedVector2Array()
	var corners := [Vector2(sz.x - rad, rad), Vector2(sz.x - rad, sz.y - rad), Vector2(rad, sz.y - rad), Vector2(rad, rad)]
	var along := 0.0
	var prev := Vector2.INF
	for c in 4:                 # each corner's quarter arc, then the side to the next (by joining the points)
		var a0 := -PI * 0.5 + c * PI * 0.5
		var centre: Vector2 = corners[c]
		var nxt: Vector2 = corners[(c + 1) % 4]
		var side: Array[Vector2] = []
		for i in 7:
			var a := a0 + PI * 0.5 * i / 6.0
			side.append(centre + Vector2(cos(a), sin(a)) * rad)
		var end := nxt + Vector2(cos(a0 + PI * 0.5), sin(a0 + PI * 0.5)) * rad
		var n := maxi(int(side[6].distance_to(end) / STAMP_STEP), 1)
		for i in range(1, n):
			side.append(side[6].lerp(end, float(i) / n))
		for q in side:
			if prev != Vector2.INF:
				along += prev.distance_to(q)
			prev = q
			var inward := (Vector2(clampf(q.x, rad, sz.x - rad), clampf(q.y, rad, sz.y - rad)) - q).normalized()
			pts.append(q + inward * _edge_wob(along, s))
	ci.draw_colored_polygon(pts, colour)
	var ring := pts.duplicate()
	ring.append(pts[0])
	ci.draw_polyline(ring, colour, 0.35, true)


## The margin's wander at `along` (card px), scaled by STAMP_ROUGH: + is inward.
static func _edge_wob(along: float, s: float) -> float:
	var r := 0.0045 * 1080.0 / 3.0          # the margin's edge_rough, in card px
	var u := 1080.0 / 1122.0 / 3.0          # its unit, in card px
	var w := r * (0.45 * _noise1(along / (140.0 * u), s) + 0.35 * _noise1(along / (28.0 * u), s + 1.1)) \
		+ 3.0 * u * (0.6 * _noise1(along / (5.0 * u), s + 2.2) + 0.4 * _noise1(along / (2.0 * u), s + 3.3))
	var half_w := 3.0 * u
	var cell := floorf(along / (half_w * 2.0))
	var h := _hash1(cell + s * 4.4)
	if h < 0.012:
		var off := (along / (half_w * 2.0) - cell - 0.5) * 2.0
		w += sqrt(clampf(1.0 - off * off, 0.0, 1.0)) * lerpf(0.5, 1.2, h / 0.012) * r
	return w * STAMP_ROUGH


static func _hash1(x: float) -> float:
	return fposmod(sin(x * 127.1 + 311.7) * 43758.5453, 1.0)


## 1D value noise, -1..1.
static func _noise1(x: float, s: float) -> float:
	var xs := x + s * 23.7
	var i := floorf(xs)
	var f := xs - i
	f = f * f * (3.0 - 2.0 * f)
	return lerpf(_hash1(i), _hash1(i + 1.0), f) * 2.0 - 1.0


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


## The stable's symbol (its icon's silhouette) in the near-charcoal stable colour, in a paper box.
class Symbol extends Control:
	var card

	func _draw() -> void:
		card._update_ink_scale(self)
		card.draw_rough_box(self, size, card.PAPER, hash(card.wrestler_id + str(size)))
		var icon: Texture2D = BanzukeInk.stable_icon(str(card._stable.get("id", "")))
		if icon:
			var r := Rect2(Vector2.ZERO, size).grow(-size.x * card.SYMBOL_PAD)
			var k := minf(r.size.x / icon.get_width(), r.size.y / icon.get_height())
			var s := Vector2(icon.get_size()) * k
			draw_texture_rect(icon, Rect2(r.position + (r.size - s) * 0.5, s), false, card.symbol_colour)


## The seal: a red rounded oblong with the shikona's kanji cut out of it.
class Seal extends Control:
	var card
	var kanji := ""

	func _draw() -> void:
		card.draw_rough_box(self, size, card.SEAL_RED, hash(card.wrestler_id + str(size)))
		var inner := Rect2(Vector2.ZERO, size).grow(-size.x * 0.12)
		BanzukeInk.vertical(self, kanji, inner, card.PAPER, 0.6, 0.98, 1.6, 0.5, -0.06, true)
