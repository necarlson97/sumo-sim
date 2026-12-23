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
##
## `setup(UNKNOWN_ID)` is the anonymous portrait, for a wrestler not yet known: a grey dummy in the humble
## pose with its face in shadow (ukiyoe.py UNKNOWN, exported with the roster), "Unknown" across the top, a
## 不明 seal, no stable's symbol, a grey sky. `who` overrides the wrestler's entry (shikona, shikona_kanji)
## and `stable` gives the stable (its symbol, its hue's sky): a stablemaster whose figure isn't exported yet
## is the unknown figure under their own name and stable. A prior wrestler (data/wrestlers/prior/, the
## stablemasters) is set up by id like anyone: ukiyoe.py exports them with the unknown's defaults for what
## their file doesn't know (the dummy's greys, the face in shadow, the median body), in their own size and pose.
##
## `setup("gyoji:" + id)` is a gyoji (data/gyoji.json): their figure from data/ukiyoe/gyoji/ (`ukiyoe.py --gyoji
## top --export`), their name and kanji seal, a sky in their robe's hue, no symbol, and the robe's pattern for the
## rank they hold today (gyoji_dress.gd look(): as the replay viewer dresses them), laid flat on the robe
## (ukiyoe_figure.gdshader, <id>_robe.png).

const Style = preload("res://style.gd")
const Roster = preload("res://roster_data.gd")
const BanzukeInk = preload("res://banzuke_ink.gd")
const UkiyoeBg = preload("res://ukiyoe_bg.gd")
const Stamp = preload("res://ukiyoe_stamp.gd")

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
const FIT_MARGIN := 18.0                    # card px a figure wider than the canvas is slid to keep from the edge (the seal's inset)
const UNKNOWN_ID := "unknown"
const UNKNOWN := {"shikona": "Unknown", "shikona_kanji": "不明"}     # fumei: unknown
const GYOJI := "gyoji:"                     # an id with this prefix is a gyoji's
const GyojiDress = preload("res://gyoji_dress.gd")
const PATTERN_TO_PAPER := 0.10              # the pattern's colours toward the paper as ukiyoe.py's robe (BELT_TO_PAPER)
const PY_PAPER := Color("efe5cf")           # ukiyoe.py PAPER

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


## A picture's path under data/ (without ".png"): ukiyoe/<id>, a gyoji's ukiyoe/gyoji/<id>.
static func picture(id: String) -> String:
	return "ukiyoe/gyoji/" + id.substr(GYOJI.length()) if id.begins_with(GYOJI) else "ukiyoe/" + id


## The pictures' meta (canvas, px per cm, per wrestler pose and figure box), {} if not exported; `gyoji` the
## gyoji's (data/ukiyoe/gyoji/meta.json, their entries under "gyoji").
static func meta(gyoji := false) -> Dictionary:
	var path := Roster.dir().path_join("ukiyoe/gyoji/meta.json" if gyoji else "ukiyoe/meta.json")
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


## A wrestler's exported figure (data/ukiyoe/<id>.png), null if none. The export draws a figure wider than the canvas
## whole (meta.json "frame": the canvas's top left in the picture); `whole` false (the card) takes a canvas-sized
## window, slid sideways to fit the figure where there is room (_fit_x), else cut as a print's frame would; true
## keeps all of it (the canvas then at `frame` in it). `meta`: meta() if at hand.
## `suffix` another picture of theirs cut the same way (a gyoji's "_robe" mask).
static func figure_image(id: String, whole := false, meta := {}, suffix := "") -> Image:
	var img := _image(Roster.dir().path_join(picture(id) + suffix + ".png"))
	if img == null or whole:
		return img
	var gy := id.begins_with(GYOJI)
	var m: Dictionary = meta if not meta.is_empty() else meta(gy)
	var sz: Array = m.get("size", [img.get_width(), img.get_height()])
	var key := id.substr(GYOJI.length()) if gy else id
	var e: Dictionary = m.get("gyoji" if gy else "wrestlers", {}).get(key, {})
	var f: Array = e.get("frame", [0, 0])
	var r := Rect2i(int(f[0]), int(f[1]), int(sz[0]), int(sz[1]))
	if int(f[0]) > 0 and e.has("figure"):
		r.position.x = _fit_x(int(f[0]), e["figure"], int(sz[0]))
	if r == Rect2i(Vector2i.ZERO, img.get_size()):
		return img
	img.convert(Image.FORMAT_RGBA8)
	var out := Image.create_empty(r.size.x, r.size.y, false, Image.FORMAT_RGBA8)   # clear where the window runs past the picture
	var src := r.intersection(Rect2i(Vector2i.ZERO, img.get_size()))
	out.blit_rect(img, src, src.position - r.position)
	return out


## Where the card's window starts in a whole picture (canvas at `fx`, figure box [x0, y0, x1, y1] in canvas px,
## the card `cw` wide): slid only as far as brings the figure FIT_MARGIN inside both sides, so a figure that runs
## past one side but leaves room on the other moves over whole; one wider than the card stays centred on the
## figure, cut equally either side. The window may run past the picture (it is clear there).
static func _fit_x(fx: int, fig: Array, cw: int) -> int:
	var m := FIT_MARGIN * cw / CARD.x
	var a := float(fig[0]) + fx - m             # the window's left may go no further right than this
	var b := float(fig[2]) + fx + m - cw        # nor further left than this
	var x := clampf(fx, b, a) if b <= a else (a + b) * 0.5
	return int(round(x))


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


func setup(id: String, who := {}, stable := {}) -> void:
	wrestler_id = id
	var anon := id == UNKNOWN_ID
	var gy := _gyoji_of(id)                 # {} unless a gyoji
	if not gy.is_empty():
		_w = {"shikona": str(gy.get("name", id)), "shikona_kanji": str(gy.get("kanji", ""))}
	else:
		_w = UNKNOWN.duplicate() if anon else Roster.load_entry("wrestlers", id)
	_w.merge(who, true)
	if not stable.is_empty():
		_stable = stable
	else:
		_stable = {} if anon else Roster.load_entry("stables", str(_w.get("stable", "")))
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

	var fig_img := figure_image(id)
	var fig_tex: Texture2D = null
	if fig_img:
		symbol_rect = symbol_rect_for(fig_img)
		fig_img.generate_mipmaps()
		fig_tex = ImageTexture.create_from_image(fig_img)
	else:
		push_warning("ukiyoe_portrait: no figure for %s (run scripts/ukiyoe.py --export)" % id)
	var print_px := Vector2(fig_tex.get_size()) if fig_tex else Vector2(1080, 1440)
	if not gy.is_empty():                   # a gyoji's sky: their robe's hue
		bg_plan = UkiyoeBg.plan(id, Color(str(gy.get("robe", "#3d4f7a"))).h, print_px, -1.0)
	else:
		bg_plan = UkiyoeBg.plan(id, float(_stable.get("hue", 0.6)), print_px, 0.0 if _stable.is_empty() else -1.0)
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
		if not gy.is_empty():
			_robe_pattern(fm, id, gy, print_px)
		fig.material = fm
		card.add_child(fig)

	# the stable's symbol, in a paper-coloured stamp box (as the seal, but paper); none for the unknown
	var stamp := Symbol.new()
	stamp.visible = not _stable.is_empty()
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


## The gyoji (with "seat" from today's active list; -1 not serving) an id names, {} for a wrestler's id.
static func _gyoji_of(id: String) -> Dictionary:
	if not id.begins_with(GYOJI):
		return {}
	var gid := id.substr(GYOJI.length())
	var led = load("res://canon_ledger.gd").shared()
	for g in GyojiDress.active(int(led.now().x)):
		if g["id"] == gid:
			return g
	for g in GyojiDress.roster():
		if g["id"] == gid:
			var c: Dictionary = (g as Dictionary).duplicate()
			c["seat"] = -1
			return c
	return {"id": gid, "seat": -1}


## A gyoji figure's robe pattern: their look's pattern, colours (papered as the robe is), cell and stroke, at the
## print's px per metre, coloured head to toe over the figure's box.
func _robe_pattern(fm: ShaderMaterial, id: String, g: Dictionary, print_px: Vector2) -> void:
	var lk := GyojiDress.look(g)
	var mask := figure_image(id, false, {}, "_robe")
	if int(lk["pattern"]) == 0 or mask == null:
		return
	var m := meta(true)
	var e: Dictionary = m.get("gyoji", {}).get(str(g["id"]), {})
	var box: Array = e.get("figure", [0, 0, 0, print_px.y])
	mask.generate_mipmaps()
	fm.set_shader_parameter("robe_mask", ImageTexture.create_from_image(mask))
	fm.set_shader_parameter("robe_pattern", int(lk["pattern"]))
	for k in ["pat_top", "pat_bottom", "pat_alt"]:
		fm.set_shader_parameter("robe_" + k, (lk[k] as Color).lerp(PY_PAPER, PATTERN_TO_PAPER))
	fm.set_shader_parameter("robe_cell", float(lk["cell"]))
	fm.set_shader_parameter("robe_stroke", float(lk["stroke"]))
	fm.set_shader_parameter("robe_seed", float(lk["seed"]))
	fm.set_shader_parameter("robe_px_m", float(m.get("px_per_cm", 6.45)) * 100.0)
	fm.set_shader_parameter("robe_span", Vector2(float(box[1]), float(box[3])) / print_px.y)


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
	var m := Stamp.ink_material(thin, skip, rough, thin_ink)
	ink_mats.append(m)
	return m


## The ink noise is in screen pixels: keep its grain the same on the print at any zoom.
func _update_ink_scale(ci: CanvasItem) -> void:
	var k := Stamp.ink_scale(ci, Stamp.CARD_U)
	for m in ink_mats:
		(m as ShaderMaterial).set_shader_parameter("scale", k)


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
		Stamp.rough_box(self, size, card.PAPER, hash(card.wrestler_id + str(size)))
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
		Stamp.rough_box(self, size, card.SEAL_RED, hash(card.wrestler_id + str(size)))
		var inner := Rect2(Vector2.ZERO, size).grow(-size.x * 0.12)
		BanzukeInk.vertical(self, kanji, inner, card.PAPER, 0.6, 0.98, 1.6, 0.5, -0.06, true)
