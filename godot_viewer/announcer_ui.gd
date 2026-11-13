extends CanvasLayer
## The announcer's screen furniture, all a pure function of show time (so
## scrubbing, --shot and Movie Maker renders agree): subtitles, the info / dyk
## popups and the fade to and from black between scenes.
##
## Subtitles: the timeline's cards; each word appears as it is spoken, its
## letters typed out over the word's time.
##
## Popups ([info: ...] with info.png, [dyk: ...] "did you know" with star.png):
## the icon on a white disc slides in from the right, spins as a white rounded
## box grows out of it to the left, the text types at TYPE_CPS, holds HOLD,
## then the box shrinks back into the spinning icon and it slides away.

const Style = preload("res://style.gd")

const SUB_SIZE := 26                   # px at the 1280x720 base
const SUB_MAX_W := 900.0
const SUB_BOTTOM := 34.0               # px above the bottom edge
const POP_W := 470.0                   # the popup box's full width (text wraps inside)
const POP_TOP := 92.0
const POP_RIGHT := 34.0
const DISC := 64.0                     # icon disc diameter
const SLIDE := 0.35                    # s in / out
const GROW := 0.4                      # s the box grows / shrinks (and the icon spins)
const TYPE_CPS := 25.0
const HOLD := 1.0
const POP_SIZE := 19

var cards: Array = []
var popups: Array = []                 # timeline events of type info / dyk

var _sub_box: PanelContainer
var _sub: Label
var _pop_root: Control
var _pop_clip: Control
var _pop_box: PanelContainer
var _pop_text: Label
var _disc: Panel
var _icon: TextureRect
var _icons := {}
var _fade: ColorRect
var _pop_shown = null                  # the popup event laid out last


func _ready() -> void:
	layer = 5
	_sub_box = PanelContainer.new()
	_sub_box.add_theme_stylebox_override("panel",
		Style.with_shadow(Style.box(Color(Style.PAPER, 0.94), 18, Vector2(22, 10)), Vector2(0, 4), 0.10))
	_sub_box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_sub = Style.label("", SUB_SIZE, Style.INK, 800)
	_sub.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_sub.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_sub.visible_characters_behavior = TextServer.VC_CHARS_AFTER_SHAPING
	_sub_box.add_child(_sub)
	add_child(_sub_box)

	_pop_root = Control.new()
	_pop_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(_pop_root)
	_pop_clip = Control.new()
	_pop_clip.clip_contents = true
	_pop_clip.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_pop_root.add_child(_pop_clip)
	_pop_box = PanelContainer.new()
	_pop_box.add_theme_stylebox_override("panel",
		Style.with_shadow(Style.box(Color.WHITE, 22, Vector2(22, 16)), Vector2(0, 5), 0.12))
	_pop_box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_pop_clip.add_child(_pop_box)
	var margin := MarginContainer.new()
	margin.add_theme_constant_override("margin_right", int(DISC * 0.55))   # clear of the disc
	_pop_box.add_child(margin)
	_pop_text = Style.label("", POP_SIZE, Style.INK, 700)
	_pop_text.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_pop_text.custom_minimum_size.x = POP_W - 44.0 - DISC * 0.55
	_pop_text.visible_characters_behavior = TextServer.VC_CHARS_AFTER_SHAPING
	margin.add_child(_pop_text)
	_disc = Panel.new()
	var disc_box := Style.with_shadow(Style.box(Color.WHITE, int(DISC), Vector2.ZERO), Vector2(0, 4), 0.14)
	_disc.add_theme_stylebox_override("panel", disc_box)
	_disc.size = Vector2(DISC, DISC)
	_disc.pivot_offset = Vector2(DISC, DISC) * 0.5
	_disc.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_pop_root.add_child(_disc)
	_icon = TextureRect.new()
	_icon.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	_icon.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	_icon.position = Vector2(DISC, DISC) * 0.17
	_icon.size = Vector2(DISC, DISC) * 0.66
	_icon.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_disc.add_child(_icon)

	_fade = ColorRect.new()
	_fade.color = Color(0, 0, 0, 0)
	_fade.set_anchors_preset(Control.PRESET_FULL_RECT)
	_fade.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(_fade)


func setup(timeline: Dictionary) -> void:
	cards = timeline.get("cards", [])
	popups = []
	for e in timeline.get("events", []):
		if e.get("type") in ["info", "dyk"]:
			popups.append(e)


## `fade`: 0 clear .. 1 black.
func update(t: float, fade: float) -> void:
	_fade.color.a = clampf(fade, 0.0, 1.0)
	_update_sub(t)
	_update_popup(t)


# ------------------------------------------------------------------ subtitles

func _update_sub(t: float) -> void:
	var card = null
	for c in cards:
		if float(c["t0"]) > t:
			break
		if t < float(c["until"]):
			card = c
	if card == null:
		_sub_box.visible = false
		return
	_sub_box.visible = true
	if _sub.text != card["text"]:
		_sub.text = card["text"]
		_sub.custom_minimum_size.x = 0.0
	var shown := 0
	for w in card["words"]:
		var t0 := float(w[0])
		var t1 := float(w[1])
		if t >= t1:
			shown = int(w[3])
		elif t >= t0:
			var k := (t - t0) / maxf(t1 - t0, 1e-3)
			shown = int(w[2]) + int(ceil(k * (int(w[3]) - int(w[2]))))
			break
		else:
			break
	_sub.visible_characters = shown
	# laid out for the whole card, so typing doesn't reflow it
	var vp := _sub_box.get_viewport_rect().size
	var w_full := minf(_sub.get_theme_font("font").get_string_size(_sub.text, HORIZONTAL_ALIGNMENT_LEFT, -1,
		SUB_SIZE).x + 4.0, SUB_MAX_W)
	_sub.custom_minimum_size.x = w_full
	_sub_box.reset_size()
	_sub_box.position = Vector2((vp.x - _sub_box.size.x) * 0.5, vp.y - SUB_BOTTOM - _sub_box.size.y)


# ------------------------------------------------------------------ popups

## The popup's phases: [slide in, grow, type, hold, shrink, slide out] lengths.
static func phases(text: String) -> Array:
	return [SLIDE, GROW, text.length() / TYPE_CPS, HOLD, GROW, SLIDE]


static func popup_length(text: String) -> float:
	var s := 0.0
	for p in phases(text):
		s += p
	return s


func _update_popup(t: float) -> void:
	var ev = null
	for e in popups:
		var t0 := float(e["t"])
		if t0 <= t and t < t0 + popup_length(str(e["text"])):
			ev = e
	if ev == null:
		_pop_root.visible = false
		return
	_pop_root.visible = true
	var text := str(ev["text"])
	if not is_same(ev, _pop_shown):
		_pop_shown = ev
		_pop_text.text = text
		_icon.texture = _icon_tex("star" if ev["type"] == "dyk" else "info")
		_pop_box.reset_size()
	var ph := phases(text)
	var u := t - float(ev["t"])
	var slide := 0.0     # 0 off screen .. 1 in place
	var grow := 0.0      # box share shown
	var typed := 0.0
	var spin := 0.0
	var acc := 0.0
	var idx := 0
	while idx < ph.size() and u >= acc + ph[idx]:
		acc += ph[idx]
		idx += 1
	var k := clampf((u - acc) / maxf(ph[mini(idx, ph.size() - 1)], 1e-3), 0.0, 1.0)
	match idx:
		0:
			slide = _ease(k)
		1:
			slide = 1.0
			grow = _ease(k)
			spin = _ease(k)
		2:
			slide = 1.0
			grow = 1.0
			typed = k
		3:
			slide = 1.0
			grow = 1.0
			typed = 1.0
		4:
			slide = 1.0
			grow = 1.0 - _ease(k)
			spin = -_ease(k)
			typed = 1.0
		_:
			slide = 1.0 - _ease(k)
	_pop_text.visible_characters = int(round(typed * text.length())) if typed < 1.0 else -1
	var vp := _pop_root.get_viewport_rect().size
	var box_size := _pop_box.get_combined_minimum_size()
	box_size.x = POP_W
	_pop_box.size = box_size
	var disc_x := lerpf(vp.x + 10.0, vp.x - POP_RIGHT - DISC, slide)
	var disc_y := POP_TOP
	_disc.position = Vector2(disc_x, disc_y)
	_disc.rotation = spin * TAU
	# the box: its right end under the disc's centre, revealed leftward
	var shown_w := (box_size.x - DISC * 0.5) * grow + DISC * 0.5
	var right := disc_x + DISC * 0.5
	var top := disc_y + DISC * 0.5 - minf(box_size.y, DISC) * 0.5
	_pop_clip.position = Vector2(right - shown_w, top)
	_pop_clip.size = Vector2(shown_w, box_size.y)
	_pop_box.position = Vector2(shown_w - box_size.x, 0)
	_pop_clip.visible = grow > 0.001


static func _ease(k: float) -> float:
	return k * k * (3.0 - 2.0 * k)


func _icon_tex(name: String) -> Texture2D:
	if not _icons.has(name):
		var path := ProjectSettings.globalize_path("res://").path_join("../assets/icons/%s.png" % name).simplify_path()
		var img := Image.load_from_file(path)
		_icons[name] = ImageTexture.create_from_image(img) if img else null
	return _icons[name]
