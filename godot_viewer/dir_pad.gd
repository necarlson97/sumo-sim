extends Control
## A directional progress pad: four arrows (up, down, left, right) around a
## centre, each a little progress bar (arrow_gauge.gdshader) filling from its
## base toward its tip. `set_value(v, turn)` takes x and y in [-1, 1]: +x fills
## the right arrow, -x the left, +y the up arrow, -y the down one; and a turn
## in [-1, 1] (+ = left) for the two curved arrows in the top corners.

const ARROW := 22.0             # arrow size, px
const GAP := 5.0                # from the pad's centre to each arrow's base
const OUTLINE := 2.0            # px
const TURN := 18.0              # curved turn arrow size, px
## the turn icon ("left arrow.png", drawn curving up then right): base and tip
## in its UV, for the fill's sweep
const TURN_FROM := Vector2(0.10, 0.94)
const TURN_TO := Vector2(0.94, 0.22)

var arrows := {}                # "up" / "down" / "left" / "right" -> its Control

static var _icons := {}


## `bg`: an empty arrow; `fill`: how much of it is pushed; `outline` all round.
func setup(bg: Color, fill: Color, outline := Color.WHITE) -> void:
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	var side := 2.0 * (GAP + ARROW)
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
			g.position = centre + dirs[k][1] * (GAP + ARROW / 2.0) - g.size / 2.0
			arrows[k] = g
	tex = icon("left arrow")
	if tex:
		# the icon turns right; mirrored, it turns left. Each sits in a top
		# corner, between the up arrow and the side one.
		var corner := GAP + ARROW - TURN / 2.0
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


func _gauge(tex: Texture2D, px: float, bg: Color, fill: Color, outline: Color) -> Control:
	var grow := (OUTLINE + 1.0) / px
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
	add_child(g)
	return g


func set_value(v: Vector2, turn := 0.0) -> void:
	_fill_arrow("right", v.x)
	_fill_arrow("left", -v.x)
	_fill_arrow("up", v.y)
	_fill_arrow("down", -v.y)
	_fill_arrow("turn_left", turn)
	_fill_arrow("turn_right", -turn)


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


class Gauge extends Control:
	var texture: Texture2D

	func _draw() -> void:
		draw_texture_rect(texture, Rect2(Vector2.ZERO, size), false)
