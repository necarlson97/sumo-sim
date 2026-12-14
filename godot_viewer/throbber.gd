extends Control
const Style = preload("res://style.gd")
## A small spinning arc: something asked for is on its way (a live goal, a past rung's
## episodes). Crisp strokes, no blur; it only redraws while visible.

@export var color := Style.INK_SOFT
@export var width := 1.6
var _turn := 0.0


func _init(diameter := 10.0, ink := Style.INK_SOFT) -> void:
	custom_minimum_size = Vector2(diameter, diameter)
	color = ink
	mouse_filter = Control.MOUSE_FILTER_IGNORE


func _process(delta: float) -> void:
	if not is_visible_in_tree():
		return
	_turn = fmod(_turn + delta * TAU * 1.2, TAU)
	queue_redraw()


func _draw() -> void:
	var r := minf(size.x, size.y) * 0.5 - width * 0.5
	var c := size * 0.5
	draw_arc(c, r, 0.0, TAU, 24, Color(color, 0.22), width, true)
	draw_arc(c, r, _turn, _turn + TAU * 0.3, 12, color, width, true)
