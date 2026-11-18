extends RefCounted
## Brush lettering for the banzuke scenes: kanji written top to bottom in the
## viewer's brush face (fonts/YujiSyuku-Regular.ttf), heavier or lighter by
## FontVariation.variation_embolden, as a real banzuke thickens the strokes of
## the higher ranks.

const Style = preload("res://style.gd")
const FONT := preload("res://fonts/YujiSyuku-Regular.ttf")
const INK := Color("1e1a1b")
const PAPER := Color("f4ecdc")

const STABLE_ICON := "assets/icons/spiral.png"   # placeholder for a stable with no assets/stables/<id>.png

static var _fonts := {}
static var _icons := {}
static var _msdf: FontFile


## The brush face at stroke weight `weight` (0 as drawn, ~1 heavy, <0 thin).
## `msdf`: from a distance-field copy of it (Style.font's `msdf`); keep
## `weight` >= 0 then, thinning in the shader (banzuke_ink `msdf_thin`).
## Beware: brush kanji are drawn as overlapping strokes, and Godot's MSDF
## generator leaves bad patches on many of them (深, 関, 脇, ...), which the
## shader's edge noise turns into speckled clouds. The tegata uses the plain face.
static func font(weight: float, msdf := false) -> Font:
	var k := "%.2f%s" % [snappedf(weight, 0.05), "m" if msdf else ""]
	if not _fonts.has(k):
		var f := FontVariation.new()
		f.base_font = _msdf_base() if msdf else FONT
		f.variation_embolden = snappedf(weight, 0.05)
		_fonts[k] = f
	return _fonts[k]


static func _msdf_base() -> Font:
	if _msdf == null:
		_msdf = FONT.duplicate()
		_msdf.multichannel_signed_distance_field = true
		_msdf.msdf_pixel_range = Style.MSDF_PX_RANGE
	return _msdf


## Write `text` down `rect`, one character per cell. Each character is
## `width_share` of the rect's width across; if they don't all fit down it they
## are squashed, and if there's room they are stretched (up to `stretch`) and
## then (if `spread`) spaced out, so the column is filled as on a banzuke.
## `face`: another font to write in (`weight` is then ignored); `gap`: extra
## (or, negative, less) room between characters, as a share of their size.
## `align`: where a column that doesn't fill sits (0 top, 0.5 middle, 1 bottom).
static func vertical(ci: CanvasItem, text: String, rect: Rect2, color := INK, weight := 0.0,
		width_share := 0.88, stretch := 1.4, align := 0.5, gap := 0.0, spread := true, face: Font = null) -> void:
	var n := text.length()
	if n == 0 or rect.size.x <= 0.0 or rect.size.y <= 0.0:
		return
	var px := maxi(int(rect.size.x * width_share), 1)
	var f := face if face else font(weight)
	var natural := px * (1.0 + gap)
	var sy := clampf(rect.size.y / (n * natural), 0.0, stretch)
	var cell := natural * sy
	var used := cell * n
	if spread and used < rect.size.y:
		cell = rect.size.y / n          # stretched all it may: spread the rest
		used = rect.size.y
	var top := rect.position.y + (rect.size.y - used) * align
	# drawn at the size of its longer side and scaled down along the other, so a
	# stretched character keeps its resolution instead of being blown up
	var dp := maxi(roundi(px * maxf(sy, 1.0)), 1)
	var k := Vector2(float(px) / dp, sy * px / dp)
	var asc := f.get_ascent(dp)
	var desc := f.get_descent(dp)
	for i in n:
		var cw := f.get_char_size(text.unicode_at(i), dp).x
		var c := Vector2(rect.position.x + rect.size.x / 2.0, top + (i + 0.5) * cell)
		ci.draw_set_transform(c, 0.0, k)
		ci.draw_char(f, Vector2(-cw / 2.0, (asc - desc) / 2.0), text[i], dp, color)
	ci.draw_set_transform(Vector2.ZERO)


## One line written across, centred on `at`.
## `max_w` (> 0): made smaller if it would run wider than that.
static func across(ci: CanvasItem, text: String, at: Vector2, px: int, color := INK, weight := 0.0, face: Font = null,
		max_w := 0.0) -> void:
	var f := face if face else font(weight)
	var w := f.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, px).x
	if max_w > 0.0 and w > max_w:
		px = maxi(int(px * max_w / w), 1)
		w = f.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, px).x
	ci.draw_string(f, at + Vector2(-w / 2.0, (f.get_ascent(px) - f.get_descent(px)) / 2.0), text,
		HORIZONTAL_ALIGNMENT_LEFT, -1, px, color)


## A line of Latin text written down `rect` like a book's spine: turned a
## quarter clockwise so it reads top to bottom. Its letters stand `share` of the
## rect's width tall (by cap height); if the line is longer than the rect it is
## first condensed (down to `condense`) and then made smaller. `align` as vertical().
static func spine(ci: CanvasItem, text: String, rect: Rect2, face: Font, color := INK, share := 0.8,
		align := 0.5, condense := 0.7, tracking := 0.0) -> void:
	if text == "" or rect.size.x <= 0.0 or rect.size.y <= 0.0:
		return
	var cap := cap_height(face)
	var px := maxi(int(rect.size.x * share / cap), 1)
	var length := _tracked_width(face, text, px, tracking)
	var sx := 1.0
	if length > rect.size.y:
		sx = maxf(rect.size.y / length, condense)
		if length * sx > rect.size.y:
			px = maxi(int(px * rect.size.y / (length * sx)), 1)
			length = _tracked_width(face, text, px, tracking)
	var run := length * sx
	var top := rect.position.y + (rect.size.y - run) * align
	var c := Vector2(rect.get_center().x, top + run / 2.0)
	ci.draw_set_transform(c, PI / 2.0, Vector2(sx, 1.0))
	var x := -length / 2.0
	var base := cap * px / 2.0
	for i in text.length():
		ci.draw_char(face, Vector2(x, base), text[i], px, color)
		x += face.get_char_size(text.unicode_at(i), px).x + tracking * px
	ci.draw_set_transform(Vector2.ZERO)


## A face's capital height as a share of its size (from "H").
static func cap_height(face: Font) -> float:
	var probe := 200
	var img_h := face.get_ascent(probe)
	# fonts don't report cap height here; most Latin faces put it near 0.7 of the
	# size, but use the ascent to correct for tall-ascent faces
	return clampf(img_h / probe * 0.78, 0.6, 0.85)


static func _tracked_width(face: Font, text: String, px: int, tracking: float) -> float:
	var w := 0.0
	for i in text.length():
		w += face.get_char_size(text.unicode_at(i), px).x + tracking * px
	return w - tracking * px


## A ditto mark (〃) filling `rect`: two brush strokes side by side, each
## leaning a little and bowed, landing heavy at the top and drawn out to a point
## at the foot. `weight` 0 .. 1 thickens them (as the rank it stands for).
static func ditto(ci: CanvasItem, rect: Rect2, color := INK, weight := 0.5) -> void:
	var w := rect.size.x
	var head := w * lerpf(0.09, 0.17, clampf(weight, 0.0, 1.0))   # half-width at the top
	for k in 2:
		var cx := rect.position.x + w * (0.3 + 0.4 * k)
		var lean := w * 0.16
		var n := 24
		var left := PackedVector2Array()
		var right := PackedVector2Array()
		for i in n + 1:
			var t := float(i) / n
			var y := rect.position.y + head + t * (rect.size.y - head)
			# from upper right to lower left, bowed outward a touch
			var x := cx + lean * (0.5 - t) + w * 0.04 * sin(t * PI)
			var hw := head * pow(1.0 - t, 0.7) + 0.6
			left.append(Vector2(x - hw, y))
			right.append(Vector2(x + hw, y))
		right.reverse()
		# one outline: down the left, up the right, and round over the head
		var poly := left + right
		var top := Vector2(cx + lean * 0.5, rect.position.y + head)
		for j in range(1, 12):
			poly.append(top + Vector2.from_angle(-PI * j / 12.0) * (head + 0.6))
		ci.draw_colored_polygon(poly, color)


## A ruled line with a little hand wobble: it drifts up to `wobble` px either
## side of straight, smoothly, the same way each time for the same `seed`.
static func rule(ci: CanvasItem, a: Vector2, b: Vector2, color: Color, width: float, wobble := 1.0, seed := 0) -> void:
	var length := a.distance_to(b)
	var n := maxi(int(length / 24.0), 1)
	var side := (b - a).orthogonal().normalized()
	var ph := Vector3(fposmod(seed * 1.7, TAU), fposmod(seed * 2.9, TAU), fposmod(seed * 4.3, TAU))
	var pts := PackedVector2Array()
	for i in n + 1:
		var t := float(i) / n
		var x := t * length
		var off := 0.55 * sin(x / 310.0 + ph.x) + 0.3 * sin(x / 97.0 + ph.y) + 0.15 * sin(x / 41.0 + ph.z)
		pts.append(a.lerp(b, t) + side * off * wobble)
	ci.draw_polyline(pts, color, width, true)


## A box of four ruled lines.
static func box(ci: CanvasItem, r: Rect2, color: Color, width: float, wobble := 1.0, seed := 0) -> void:
	var c := [r.position, Vector2(r.end.x, r.position.y), r.end, Vector2(r.position.x, r.end.y)]
	for i in 4:
		rule(ci, c[i], c[(i + 1) % 4], color, width, wobble, seed * 4 + i)


## Ink spattered on the sheet as it was printed: `count` drops in `area`, each a
## main drop with a few small satellites flung off one way, some drawn out into
## streaks. `u`: the sheet's scale (1 at 1800 px across).
static func spatter(ci: CanvasItem, area: Rect2, count: int, u: float, seed := 0, color := INK) -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = seed
	for i in count:
		var at := Vector2(rng.randf_range(area.position.x, area.end.x), rng.randf_range(area.position.y, area.end.y))
		var r := rng.randf_range(1.8, 6.0) * u
		var dir := Vector2.from_angle(rng.randf() * TAU)
		var c := Color(color, rng.randf_range(0.55, 0.85))
		ci.draw_set_transform(at, dir.angle(), Vector2(rng.randf_range(1.0, 1.8), 1.0))
		ci.draw_circle(Vector2.ZERO, r, c)
		ci.draw_set_transform(Vector2.ZERO)
		for j in rng.randi_range(2, 9):
			var d := dir.rotated(rng.randf_range(-0.6, 0.6)) * r * rng.randf_range(1.8, 7.0)
			var sr := r * rng.randf_range(0.12, 0.45)
			ci.draw_set_transform(at + d, d.angle(), Vector2(rng.randf_range(1.0, 2.2), 1.0))
			ci.draw_circle(Vector2.ZERO, sr, Color(c, c.a * rng.randf_range(0.7, 1.0)))
		ci.draw_set_transform(Vector2.ZERO)
	# and a dusting of lone specks
	for i in count * 3:
		var at := Vector2(rng.randf_range(area.position.x, area.end.x), rng.randf_range(area.position.y, area.end.y))
		ci.draw_circle(at, rng.randf_range(0.4, 1.1) * u, Color(color, rng.randf_range(0.3, 0.6)))


## A stable's icon (assets/stables/<id>.png, else the placeholder STABLE_ICON)
## as a white silhouette (its alpha), so drawing it modulated by a colour makes
## it a stamp in that colour. Null if neither is there.
static func stable_icon(id: String) -> Texture2D:
	if _icons.has(id):
		return _icons[id]
	var root := ProjectSettings.globalize_path("res://").path_join("..").simplify_path()
	var path := root.path_join("assets/stables/%s.png" % id)
	if not FileAccess.file_exists(path):
		path = root.path_join(STABLE_ICON)
	var tex: Texture2D = null
	if FileAccess.file_exists(path):
		var img := Image.load_from_file(path)
		img.convert(Image.FORMAT_RGBA8)
		var data := img.get_data()
		for i in range(0, data.size(), 4):
			data[i] = 255
			data[i + 1] = 255
			data[i + 2] = 255
		img.set_data(img.get_width(), img.get_height(), false, Image.FORMAT_RGBA8, data)
		img.generate_mipmaps()
		tex = ImageTexture.create_from_image(img)
	_icons[id] = tex
	return tex
