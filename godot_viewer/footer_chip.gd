extends Button
const Style = preload("res://style.gd")
const Throbber = preload("res://throbber.gd")
const HIGHLIGHT := Color("e0a92a")   # train_panel.gd HIGHLIGHT, the ladder's current rung
## One of the viewer footer's buttons (replay_viewer.gd's footer): a small
## rounded paper chip, its key first ("SPACE pause"), a pointing hand on hover. `active`
## fills it in the ladder's highlight (the goal being shown, a mode that is on); `pending`
## shows a throbber at its right end until what it asked for arrives. `set_progress` makes it a
## small progress bar (the live goals: each episode type's difficulty, coloured by its gate):
## filled from the left behind the text, the one showing then ringed in ink rather than filled.

const SIZE := 11
var active := false
var pending := false
var _throbber: Throbber
var progress := -1.0        # 0..1 filled share; < 0: a plain chip
var bar_color := Style.MINT
var _bar: Control


func _init(text_: String = "", tip := "") -> void:
	text = text_
	tooltip_text = tip
	focus_mode = Control.FOCUS_NONE
	mouse_default_cursor_shape = Control.CURSOR_POINTING_HAND
	add_theme_font_override("font", Style.font(700))
	add_theme_font_size_override("font_size", SIZE)
	for c in ["font_color", "font_disabled_color", "font_focus_color"]:
		add_theme_color_override(c, Style.INK_SOFT)
	for c in ["font_hover_color", "font_pressed_color", "font_hover_pressed_color"]:
		add_theme_color_override(c, Style.INK)
	_throbber = Throbber.new(9.0, Style.INK)
	_throbber.visible = false
	add_child(_throbber)
	_restyle()


## Show it as a progress bar filled to `p` (0..1, clamped) in `color`; p < 0: a plain chip again.
func set_progress(p: float, color: Color) -> void:
	progress = clampf(p, 0.0, 1.0) if p >= 0.0 else -1.0
	bar_color = color
	if progress >= 0.0 and _bar == null:
		_bar = Control.new()                  # the paper pill, which clips the fill to its shape
		_bar.show_behind_parent = true        # under the button's border and text
		_bar.clip_children = CanvasItem.CLIP_CHILDREN_AND_DRAW
		_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
		_bar.set_anchors_preset(Control.PRESET_FULL_RECT)
		_bar.draw.connect(func(): _bar.draw_style_box(Style.box(Style.PAPER, 99, Vector2.ZERO),
			Rect2(Vector2.ZERO, _bar.size)))
		var fill := Control.new()
		fill.mouse_filter = Control.MOUSE_FILTER_IGNORE
		fill.set_anchors_preset(Control.PRESET_FULL_RECT)
		fill.draw.connect(func(): fill.draw_rect(Rect2(Vector2.ZERO, Vector2(fill.size.x * progress, fill.size.y)),
			bar_color))
		_bar.add_child(fill)
		add_child(_bar)
		move_child(_bar, 0)
	if _bar:
		_bar.visible = progress >= 0.0
		_bar.queue_redraw()
		_bar.get_child(0).queue_redraw()
	_restyle()


func set_state(on: bool, wait := false) -> void:
	if on == active and wait == pending:
		return
	active = on
	pending = wait
	_restyle()


func _restyle() -> void:
	var fill := Color(HIGHLIGHT, 0.30) if active else Color(Style.PAPER, 0.82)
	var edge := HIGHLIGHT if active else Style.GRAY_2
	var styles := {
		"normal": [fill, edge],
		"hover": [Style.PAPER if not active else Color(HIGHLIGHT, 0.42), Style.INK_SOFT],
		"pressed": [Style.GRAY_2, Style.INK_SOFT],
		"hover_pressed": [Style.GRAY_2, Style.INK_SOFT],
		"disabled": [Color(Style.PAPER, 0.5), Style.GRAY_2],
	}
	var bar := progress >= 0.0
	if bar:
		# the bar shows through: the fills only shade it, the one showing is ringed in ink
		edge = Style.INK if active else Style.GRAY_3
		styles = {
			"normal": [Color(0, 0, 0, 0), edge],
			"hover": [Color(Style.INK, 0.08), Style.INK],
			"pressed": [Color(Style.INK, 0.16), Style.INK],
			"hover_pressed": [Color(Style.INK, 0.16), Style.INK],
			"disabled": [Color(Style.PAPER, 0.5), Style.GRAY_2],
		}
	for s in styles:
		var sb := Style.box(styles[s][0], 99, Vector2(7, 2))
		sb.border_color = styles[s][1]
		sb.set_border_width_all(2 if bar and (active or s != "normal") else 1)
		if pending:
			sb.content_margin_right = 7 + 13      # room for the throbber
		add_theme_stylebox_override(s, sb)
	add_theme_stylebox_override("focus", StyleBoxEmpty.new())
	add_theme_color_override("font_color", Style.INK if active or bar else Style.INK_SOFT)
	_throbber.visible = pending
	_place_throbber()


func _notification(what: int) -> void:
	if what == NOTIFICATION_RESIZED:
		_place_throbber()


func _place_throbber() -> void:
	if _throbber:
		_throbber.position = Vector2(size.x - 7 - _throbber.custom_minimum_size.x,
			(size.y - _throbber.custom_minimum_size.y) * 0.5)
		_throbber.size = _throbber.custom_minimum_size
