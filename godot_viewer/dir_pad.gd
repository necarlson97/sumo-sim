extends Control
## A directional progress pad: four arrows (up, down, left, right) around a
## centre, each a little progress bar (arrow_gauge.gdshader) filling from its
## base toward its tip. `set_value(v, turn)` takes x and y in [-1, 1]: +x fills
## the right arrow, -x the left, +y the up arrow, -y the down one; and a turn
## in [-1, 1] (+ = left) for the two curved arrows in the top corners.
## With `march` in setup, a rounded square in the middle, the arrows' square
## base in size and shape, fills from bottom to top with a third value in
## [0, 1] (the body card: the march, wrestler.py A_MARCH).
## `set_ring(keys, colour, px)`: a second ring outside those arrows' outline (the
## body card's imitation rings), up to RING_MAX px; 0 px: none.

const ARROW := 22.0             # arrow size, px
const GAP := 5.0                # from the pad's centre to each arrow's base
const GAP_MARCH := 7.0          # .. with the centre square, so its outline clears theirs
const OUTLINE := 2.0            # px
const RING_MAX := 3.0           # px: the widest second ring (set_ring) the gauges leave room for
const TURN := 18.0              # curved turn arrow size, px
## the turn icon ("left arrow.png", drawn curving up then right): base and tip
## in its UV, for the fill's sweep
const TURN_FROM := Vector2(0.10, 0.94)
const TURN_TO := Vector2(0.94, 0.22)
## the arrow icon's shaft: its width and its square end's corner radius, in
## icon widths (assets/icons/arrow.png, 720 px: 250 wide, ~12 px corners)
const SHAFT := 250.0 / 720.0
const SHAFT_CORNER := 12.0 / 720.0
const SQUARE_TEX := 256         # the centre square's generated icon, px
const SQUARE_SHARE := 0.5       # of that icon the square spans

var arrows := {}                # "up" / "down" / "left" / "right" -> its Control

static var _icons := {}
static var _square: Texture2D


## `bg`: an empty arrow; `fill`: how much of it is pushed; `outline` all round.
## `march`: add the centre square.
func setup(bg: Color, fill: Color, outline := Color.WHITE, march := false) -> void:
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	var gap := GAP_MARCH if march else GAP
	var side := 2.0 * (gap + ARROW)
	custom_minimum_size = Vector2(side, side)
	size = custom_minimum_size
	var centre := size / 2.0
	var tex := icon("arrow")
	if tex:
		# arrow -> (rotation, where its centre sits from the pad's centre)
		var dirs := {"up": [0.0, Vector2(0, -1)], "right": [PI / 2, Vector2(1, 0)],
			"down": [PI, Vector2(0, 1)], "left": [-PI / 2, Vector2(-1, 0)]}
		for k in dirs:
			var g := _gauge(tex, ARROW, bg, fill, outline)
			g.rotation = dirs[k][0]
			g.position = centre + dirs[k][1] * (gap + ARROW / 2.0) - g.size / 2.0
			arrows[k] = g
	tex = icon("left arrow")
	if tex:
		# the icon turns right; mirrored, it turns left. Each sits in a top
		# corner, between the up arrow and the side one.
		var corner := gap + ARROW - TURN / 2.0
		for k in ["turn_left", "turn_right"]:
			var g := _gauge(tex, TURN, bg, fill, outline)
			var m := g.material as ShaderMaterial
			m.set_shader_parameter("from", TURN_FROM)
			m.set_shader_parameter("to", TURN_TO)
			var left: bool = k == "turn_left"
			if left:
				g.scale = Vector2(-1, 1)
			g.position = centre + Vector2(-corner if left else corner, -corner) - g.size / 2.0
			arrows[k] = g
	if march:
		# drawn so the square is as wide as an arrow's shaft
		var px := ARROW * SHAFT / SQUARE_SHARE
		var g := _gauge(square_icon(), px, bg, fill, outline)
		var m := g.material as ShaderMaterial
		m.set_shader_parameter("from", Vector2(0.5, 0.5 + SQUARE_SHARE / 2.0))
		m.set_shader_parameter("to", Vector2(0.5, 0.5 - SQUARE_SHARE / 2.0))
		g.position = centre - g.size / 2.0
		arrows["march"] = g


func _gauge(tex: Texture2D, px: float, bg: Color, fill: Color, outline: Color) -> Control:
	var grow := (OUTLINE + RING_MAX + 1.0) / px
	var drawn := px * (1.0 + 2.0 * grow)
	var g := Gauge.new()
	g.texture = tex
	g.size = Vector2(drawn, drawn)
	g.pivot_offset = g.size / 2.0
	g.mouse_filter = Control.MOUSE_FILTER_IGNORE
	g.texture_filter = CanvasItem.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS
	var m := ShaderMaterial.new()
	m.shader = load("res://arrow_gauge.gdshader")
	m.set_shader_parameter("icon", tex)
	m.set_shader_parameter("bg", bg)
	m.set_shader_parameter("fill", fill)
	m.set_shader_parameter("outline", outline)
	m.set_shader_parameter("grow", grow)
	m.set_shader_parameter("outline_uv", OUTLINE / px)
	g.material = m
	g.set_meta("px", px)
	add_child(g)
	return g


## A second ring `w` px wide (0: none) in `colour` round each of `keys` ("up",
## "down", "left", "right", "turn_left", "turn_right", "march").
func set_ring(keys: Array, colour: Color, w: float) -> void:
	for k in keys:
		if arrows.has(k):
			var m := arrows[k].material as ShaderMaterial
			m.set_shader_parameter("ring_color", colour)
			m.set_shader_parameter("ring_uv", clampf(w, 0.0, RING_MAX) / float(arrows[k].get_meta("px")))


## `march`: the centre square's fill (if it has one).
func set_value(v: Vector2, turn := 0.0, march := 0.0) -> void:
	_fill_arrow("right", v.x)
	_fill_arrow("left", -v.x)
	_fill_arrow("up", v.y)
	_fill_arrow("down", -v.y)
	_fill_arrow("turn_left", turn)
	_fill_arrow("turn_right", -turn)
	_fill_arrow("march", march)


func _fill_arrow(k: String, v: float) -> void:
	if arrows.has(k):
		(arrows[k].material as ShaderMaterial).set_shader_parameter("value", clampf(v, 0.0, 1.0))


## assets/<dir>/<name>.png, with mipmaps for drawing it small; null if missing.
static func icon(name: String, dir := "icons") -> Texture2D:
	var key := dir + "/" + name
	if not _icons.has(key):
		var path := ProjectSettings.globalize_path("res://").path_join("../assets/%s.png" % key).simplify_path()
		if not FileAccess.file_exists(path):
			return null
		var img := Image.load_from_file(path)
		# clear pixels take their edge colour, so filtering never pulls in their
		# (maybe black) rgb as a dark fringe
		img.fix_alpha_edges()
		img.generate_mipmaps()
		_icons[key] = ImageTexture.create_from_image(img)
	return _icons[key]


## The centre square's icon: a rounded square in white, SQUARE_SHARE of the
## icon wide, its corners rounded as the arrow's shaft end (generated, cached).
static func square_icon() -> Texture2D:
	if _square == null:
		var n := SQUARE_TEX
		var img := Image.create(n, n, false, Image.FORMAT_RGBA8)
		var half := SQUARE_SHARE * n / 2.0
		var r := SHAFT_CORNER / SHAFT * SQUARE_SHARE * n
		for y in n:
			for x in n:
				# rounded box distance, one px of antialiasing
				var q := (Vector2(x + 0.5, y + 0.5) - Vector2(n, n) / 2.0).abs() - Vector2(half - r, half - r)
				var d := Vector2(maxf(q.x, 0.0), maxf(q.y, 0.0)).length() + minf(maxf(q.x, q.y), 0.0) - r
				img.set_pixel(x, y, Color(1, 1, 1, clampf(0.5 - d, 0.0, 1.0)))
		img.generate_mipmaps()
		_square = ImageTexture.create_from_image(img)
	return _square


class Gauge extends Control:
	var texture: Texture2D

	func _draw() -> void:
		draw_texture_rect(texture, Rect2(Vector2.ZERO, size), false)
