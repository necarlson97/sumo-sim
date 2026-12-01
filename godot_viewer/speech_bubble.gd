extends Control
## A speech bubble (or, with `pill` on, a name plate): a plain rounded box in the paper
## cream (Style.PAPER, the dohyo-iri's fades), no border, no tail, its text revealed word
## by word, beside the speaker. The host moves it each frame with `place(anchor)`, the screen point it points at
## (a head), and reveals words with `show_words(n)`; the box is sized for the whole text from
## the start, so it never grows as words appear. `pop` (0..1) fades and scales it in.
##
##   var b := SpeechBubble.new()
##   b.setup("That was a heavy fall. Are you alright?", 1)    # 1: to the right of the anchor
##   ui.add_child(b)
##   ... b.place(cam.unproject_position(head)); b.show_words(k); b.pop = k_in
##
## `side`: 1 the box up and to the right of the anchor, -1 up and to the left, 0 centred
## above it (a plate: centred on it). The box stays MARGIN inside the screen.

const Style = preload("res://style.gd")

const PAD := Vector2(22, 14)       # px between the border and the text
const RADIUS := 20                 # px corner radius (a pill: half the height)
const GAP := Vector2(26, 34)       # px from the anchor to the box (out sideways, up)
const TAIL_GAP := 14.0             # px (the pop's pivot: toward the anchor)
const MARGIN := 18.0               # px the box keeps from the screen's edges
const POP_SCALE := 0.85            # scale at pop 0

var text := ""
var side := 1
var tail := true
var pill := false
var font_size := 30
var max_width := 0.3               # of the screen's width, at most
var pop := 1.0:
	set(v):
		pop = v
		_apply_pop()

var _label: RichTextLabel
var _box := Rect2()
var _anchor := Vector2.ZERO
var _tip := Vector2.ZERO
var _words: PackedStringArray = []


func setup(text_: String, side_ := 1, tail_ := true, pill_ := false, font_size_ := 30) -> void:
	text = text_
	side = side_
	tail = tail_
	pill = pill_
	font_size = font_size_
	_words = text.split(" ", false)
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	_label = RichTextLabel.new()
	_label.bbcode_enabled = true
	_label.scroll_active = false
	_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_label.add_theme_font_size_override("normal_font_size", font_size)
	_label.add_theme_color_override("default_color", Style.INK)
	add_child(_label)
	show_words(_words.size())


## Show the first `n` words; the rest are laid out but invisible, so nothing reflows.
func show_words(n: int) -> void:
	var said := " ".join(_words.slice(0, n))
	var rest := " ".join(_words.slice(n))
	var c := "[center]" if pill else ""
	_label.text = c + said + ("" if rest == "" else (" " if said != "" else "") + "[color=#00000000]%s[/color]" % rest)


## Point at `anchor` (screen px): size and place the box, aim the tail. `avoid` (screen
## px, e.g. the speaker's head) is kept clear: the box goes up on `side`, up on the other
## side, centred above, then level with `avoid` beside it on `side` or the other,
## whichever first fits on screen without covering it (else the first, pushed on screen).
## (`tail` is kept for callers; the box draws none now.)
func place(anchor: Vector2, avoid := Rect2()) -> void:
	_anchor = anchor
	var vp := get_viewport_rect().size
	var font := _label.get_theme_font("normal_font")
	var wmax := maxf(vp.x * max_width, 120.0)
	var ts := font.get_multiline_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, wmax, font_size)
	var size_ := ts + 2.0 * PAD + Vector2(4, 0)
	var pos := Vector2.ZERO
	if pill:
		pos = anchor - size_ * 0.5
	else:
		var s1 := 1.0 if side >= 0 else -1.0
		var keep := avoid.grow(6.0) if avoid.has_area() else Rect2(anchor, Vector2.ZERO)
		var tries: Array = [_up(anchor, size_, s1), _up(anchor, size_, -s1), _up(anchor, size_, 0.0),
			_beside(anchor, keep, size_, s1), _beside(anchor, keep, size_, -s1)]
		if side == 0:
			tries.push_front(_up(anchor, size_, 0.0))
		pos = tries[0]
		for k in tries.size():
			var r := Rect2(tries[k], size_)
			var on := r.position.x >= MARGIN and r.position.y >= MARGIN and r.end.x <= vp.x - MARGIN and r.end.y <= vp.y - MARGIN
			if on and not r.intersects(keep):
				pos = tries[k]
				if k >= tries.size() - 2 and avoid.has_area():
					# beside the head: the tail points at the head's edge, level with its centre
					var c := avoid.get_center()
					anchor = Vector2(avoid.end.x if pos.x > c.x else avoid.position.x, c.y)
				break
	pos.x = clampf(pos.x, MARGIN, maxf(vp.x - MARGIN - size_.x, MARGIN))
	pos.y = clampf(pos.y, MARGIN, maxf(vp.y - MARGIN - size_.y, MARGIN))
	_box = Rect2(Vector2.ZERO, size_)
	position = pos
	size = size_
	_label.position = PAD
	_label.size = ts + Vector2(4, 0)
	var to := anchor - pos
	_tip = to + (_box.get_center() - to).normalized() * TAIL_GAP
	pivot_offset = Vector2(clampf(to.x, 0.0, size_.x), clampf(to.y, 0.0, size_.y))
	queue_redraw()


## The box's corner for a box above the anchor: out to side `s` (0: centred).
func _up(anchor: Vector2, size_: Vector2, s: float) -> Vector2:
	var y := anchor.y - GAP.y - size_.y
	if s > 0.0:
		return Vector2(anchor.x + GAP.x, y)
	if s < 0.0:
		return Vector2(anchor.x - GAP.x - size_.x, y)
	return Vector2(anchor.x - size_.x * 0.5, y)


## The box's corner for a box level with `keep` (the head), beside it on side `s`.
func _beside(anchor: Vector2, keep: Rect2, size_: Vector2, s: float) -> Vector2:
	var y := keep.get_center().y - size_.y * 0.5
	if s > 0.0:
		return Vector2(keep.end.x + GAP.x * 0.5, y)
	return Vector2(keep.position.x - GAP.x * 0.5 - size_.x, y)


func _apply_pop() -> void:
	modulate.a = clampf(pop, 0.0, 1.0)
	var k := POP_SCALE + (1.0 - POP_SCALE) * ease(clampf(pop, 0.0, 1.0), 0.4)
	scale = Vector2(k, k)
	visible = pop > 0.001


func _draw() -> void:
	var sb := StyleBoxFlat.new()
	sb.bg_color = Style.PAPER
	sb.set_corner_radius_all(int(_box.size.y * 0.5) if pill else RADIUS)
	sb.corner_detail = 12
	sb.anti_aliasing = true
	draw_style_box(sb, _box)
