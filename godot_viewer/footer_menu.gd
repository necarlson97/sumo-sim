extends "res://footer_chip.gd"
## A footer chip that opens a dropdown (replay_viewer.gd's venue, sound and crowd): the
## chip's look, a ▾ after its label, and on a click a paper PopupMenu above it listing
## `items_fn.call()` ([[id, label], ...]) with `current_fn.call()`'s id ticked; picking one
## calls `pick_fn.call(id)`. The label is `label_fn.call()`, kept current every frame
## (the crowd's mode can change under it when a venue loads). The keys keep cycling as before.

var items_fn: Callable
var current_fn: Callable
var pick_fn: Callable
var label_fn: Callable
var _menu: PopupMenu
var _ids: Array = []

signal relabelled             # its label changed (the footer refits its width)


func _init(tip := "", items := Callable(), current := Callable(), pick := Callable(),
		label := Callable()) -> void:
	super("", tip)
	items_fn = items
	current_fn = current
	pick_fn = pick
	label_fn = label
	pressed.connect(_open)
	_menu = PopupMenu.new()
	_menu.theme = _theme()
	_menu.id_pressed.connect(_picked)
	add_child(_menu)
	refresh()


func _process(_delta: float) -> void:
	refresh()


func refresh() -> void:
	if label_fn.is_valid():
		var t := str(label_fn.call()) + "  ▾"
		if t != text:
			text = t
			relabelled.emit()


func _open() -> void:
	_menu.clear()
	_ids.clear()
	var now = current_fn.call() if current_fn.is_valid() else null
	for it in items_fn.call():
		var i := _ids.size()
		_ids.append(it[0])
		_menu.add_radio_check_item(str(it[1]), i)
		_menu.set_item_checked(i, it[0] == now)
	_menu.reset_size()
	# above the chip (the footer sits at the screen's bottom), its left edge on the chip's
	var at := get_screen_position()
	var h := _menu.get_contents_minimum_size().y
	_menu.popup(Rect2i(Vector2i(int(at.x), int(at.y - h - 4)), Vector2i(int(size.x), 0)))


func _picked(i: int) -> void:
	if i >= 0 and i < _ids.size():
		pick_fn.call(_ids[i])
	refresh()


static func _theme() -> Theme:
	var t := Theme.new()
	t.set_stylebox("panel", "PopupMenu", Style.box(Style.PAPER, 10, Vector2(6, 6)))
	t.set_stylebox("hover", "PopupMenu", Style.box(Color(HIGHLIGHT, 0.42), 8, Vector2(4, 2)))
	for c in ["font_color", "font_hover_color", "font_accelerator_color"]:
		t.set_color(c, "PopupMenu", Style.INK)
	t.set_color("font_disabled_color", "PopupMenu", Style.INK_SOFT)
	t.set_font("font", "PopupMenu", Style.font(700))
	t.set_font_size("font_size", "PopupMenu", SIZE + 1)
	return t
