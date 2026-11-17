extends CanvasLayer
## The announcer's screen furniture, all a pure function of show time (so
## scrubbing, --shot and Movie Maker renders agree): subtitles, popups and the
## fade to and from black between scenes.
##
## Subtitles: the timeline's cards; each word appears as it is spoken, its
## letters typed out over the word's time.
##
## Side popups ([info: ...] with info.png, [dyk: ...] "did you know" with
## star.png): the icon on a white disc slides in from the right, spins as a
## white rounded box grows out of it to the left, the text types at TYPE_CPS,
## holds HOLD, then the box shrinks back into the spinning icon and it slides
## away.
##
## Title ([title: ...]): a large card fades in at the centre, sized to fit its
## text, which types out; it holds TITLE_HOLD, then fades away.
##
## Chains: popups of one kind on consecutive script lines (the events' "row")
## share one box. It stays up after each text; when the next one's time comes
## (but never before the last finished typing and held HOLD), the box resizes
## to fit it over RESIZE and the new text types. Only the last one animates out.

const Style = preload("res://style.gd")

const SUB_SIZE := 26                   # px at the 1280x720 base
const SUB_MAX_W := 900.0
const SUB_BOTTOM := 34.0               # px above the bottom edge
const POP_W := 470.0                   # side popup box width (text wraps inside)
const POP_PAD := Vector2(22, 16)
const POP_TOP := 92.0
const POP_RIGHT := 34.0
const POP_SIZE := 19
const DISC := 64.0                     # icon disc diameter
const SLIDE := 0.35                    # s in / out
const GROW := 0.4                      # s the box grows / shrinks (and the icon spins)
const RESIZE := 0.3                    # s a chained box takes to fit its next text
const TYPE_CPS := 25.0
const HOLD := 1.0
const TITLE_SIZE := 44
const TITLE_MAX_W := 900.0             # text width before it wraps
const TITLE_PAD := Vector2(44, 28)
const TITLE_FADE := 0.45
const TITLE_HOLD := 1.5
const SIDE_KINDS := ["info", "dyk"]

var cards: Array = []
var chains: Array = []                 # see _build_chains

var _sub_box: PanelContainer
var _sub: Label
var _pop_root: Control
var _pop_box: Panel
var _pop_text: Label
var _disc: Panel
var _icon: TextureRect
var _title_box: Panel
var _title_text: Label
var _icons := {}
var _fade: ColorRect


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
	_pop_box = _panel(Style.with_shadow(Style.box(Color.WHITE, 22, Vector2.ZERO), Vector2(0, 5), 0.12))
	_pop_box.clip_contents = true
	_pop_root.add_child(_pop_box)
	_pop_text = _text_label(POP_SIZE, 700)
	_pop_box.add_child(_pop_text)
	_disc = _panel(Style.with_shadow(Style.box(Color.WHITE, int(DISC), Vector2.ZERO), Vector2(0, 4), 0.14))
	_disc.size = Vector2(DISC, DISC)
	_disc.pivot_offset = Vector2(DISC, DISC) * 0.5
	_pop_root.add_child(_disc)
	_icon = TextureRect.new()
	_icon.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	_icon.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	_icon.position = Vector2(DISC, DISC) * 0.17
	_icon.size = Vector2(DISC, DISC) * 0.66
	_icon.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_disc.add_child(_icon)

	_title_box = _panel(Style.with_shadow(Style.box(Color.WHITE, 30, Vector2.ZERO), Vector2(0, 7), 0.14))
	_title_box.clip_contents = true
	add_child(_title_box)
	_title_text = _text_label(TITLE_SIZE, 800)
	_title_text.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_title_box.add_child(_title_text)

	_fade = ColorRect.new()
	_fade.color = Color(0, 0, 0, 0)
	_fade.set_anchors_preset(Control.PRESET_FULL_RECT)
	_fade.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(_fade)


func _panel(box: StyleBox) -> Panel:
	var p := Panel.new()
	p.add_theme_stylebox_override("panel", box)
	p.mouse_filter = Control.MOUSE_FILTER_IGNORE
	return p


func _text_label(size: int, weight: int) -> Label:
	var l := Style.label("", size, Style.INK, weight)
	l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	l.visible_characters_behavior = TextServer.VC_CHARS_AFTER_SHAPING
	return l


func setup(timeline: Dictionary) -> void:
	cards = timeline.get("cards", [])
	_build_chains(timeline.get("events", []))


## `fade`: 0 clear .. 1 black.
func update(t: float, fade: float) -> void:
	_fade.color.a = clampf(fade, 0.0, 1.0)
	_update_sub(t)
	_update_side(t)
	_update_title(t)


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

## chains: [{kind, row, start, end, out (when the last text's hold ends),
## segs: [{text, resize (when the box starts fitting this text), type0, type1
## (the typing span), size (the box, px)}]}], in start order.
func _build_chains(events: Array) -> void:
	chains.clear()
	var open := {}                     # kind -> its latest chain
	for e in events:
		var kind := str(e.get("type"))
		if not (kind in SIDE_KINDS or kind == "title"):
			continue
		var row := int(e.get("row", -10))
		var c = open.get(kind)
		if c != null and row <= int(c["row"]) + 1:
			c["events"].append(e)
			c["row"] = row
		else:
			c = {"kind": kind, "events": [e], "row": row}
			open[kind] = c
			chains.append(c)
	for c in chains:
		_schedule(c)


func _schedule(c: Dictionary) -> void:
	var title: bool = c["kind"] == "title"
	var hold := TITLE_HOLD if title else HOLD
	var evs: Array = c["events"]
	c["start"] = float(evs[0]["t"])
	var segs: Array = []
	var t: float = c["start"] + (TITLE_FADE if title else SLIDE + GROW)
	for i in evs.size():
		var text := str(evs[i]["text"])
		var resize: float = c["start"]
		if i > 0:
			resize = maxf(float(evs[i]["t"]), float(segs[i - 1]["type1"]) + hold)
			t = resize + RESIZE
		segs.append({"text": text, "resize": resize, "type0": t, "type1": t + text.length() / TYPE_CPS,
			"size": _box_size(text, title)})
	c["segs"] = segs
	c["out"] = float(segs[-1]["type1"]) + hold
	c["end"] = c["out"] + (TITLE_FADE if title else GROW + SLIDE)
	c.erase("events")


## The box that fits `text`, padding included.
func _box_size(text: String, title: bool) -> Vector2:
	var font := Style.font(800 if title else 700)
	var fs := TITLE_SIZE if title else POP_SIZE
	var pad := TITLE_PAD if title else POP_PAD
	var w := POP_W - 2.0 * pad.x - DISC * 0.55
	if title:
		w = minf(font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, fs).x + 2.0, TITLE_MAX_W)
	var h := font.get_multiline_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, w, fs).y
	if title:
		return Vector2(w + 2.0 * pad.x, h + 2.0 * pad.y)
	return Vector2(POP_W, maxf(h + 2.0 * pad.y, DISC))


## The latest-started chain of one of `kinds` showing at t, or null.
func _chain_at(t: float, kinds: Array):
	var found = null
	for c in chains:
		if c["kind"] in kinds and c["start"] <= t and t < c["end"]:
			found = c
	return found


## For chain `c` at t: [segment index, box size, typed share 0..1].
func _segment(c: Dictionary, t: float) -> Array:
	var segs: Array = c["segs"]
	var i := 0
	while i + 1 < segs.size() and float(segs[i + 1]["resize"]) <= t:
		i += 1
	var s: Dictionary = segs[i]
	var size: Vector2 = s["size"]
	if i > 0 and t < float(s["type0"]):
		size = (segs[i - 1]["size"] as Vector2).lerp(size, _ease((t - float(s["resize"])) / RESIZE))
	var typed := clampf((t - float(s["type0"])) / maxf(float(s["type1"]) - float(s["type0"]), 1e-3), 0.0, 1.0)
	return [i, size, typed]


func _show_text(l: Label, text: String, typed: float) -> void:
	if l.text != text:
		l.text = text
	l.visible_characters = -1 if typed >= 1.0 else int(round(typed * text.length()))


func _update_side(t: float) -> void:
	var c = _chain_at(t, SIDE_KINDS)
	if c == null:
		_pop_root.visible = false
		return
	_pop_root.visible = true
	_icon.texture = _icon_tex("star" if c["kind"] == "dyk" else "info")
	var seg := _segment(c, t)
	var full: Vector2 = seg[1]
	var u: float = t - c["start"]
	var out: float = c["out"]
	var slide := 1.0     # 0 off screen .. 1 in place
	var grow := 1.0      # share of the box shown
	var spin := 0.0
	if u < SLIDE:
		slide = _ease(u / SLIDE)
		grow = 0.0
	elif u < SLIDE + GROW:
		grow = _ease((u - SLIDE) / GROW)
		spin = grow
	elif t >= out + GROW:
		grow = 0.0
		slide = 1.0 - _ease((t - out - GROW) / SLIDE)
	elif t >= out:
		var k := _ease((t - out) / GROW)
		grow = 1.0 - k
		spin = -k
	var vp := _pop_root.get_viewport_rect().size
	var disc_x := lerpf(vp.x + 10.0, vp.x - POP_RIGHT - DISC, slide)
	_disc.position = Vector2(disc_x, POP_TOP)
	_disc.rotation = spin * TAU
	# the box: its right end under the disc's centre, revealed leftward from it
	var shown_w := (full.x - DISC * 0.5) * grow + DISC * 0.5
	var right := disc_x + DISC * 0.5
	_pop_box.visible = grow > 0.001
	_pop_box.position = Vector2(right - shown_w, POP_TOP)
	_pop_box.size = Vector2(shown_w, full.y)
	# the text keeps its place in the full box as the box opens
	_pop_text.position = Vector2(shown_w - full.x + POP_PAD.x, POP_PAD.y)
	_pop_text.size = Vector2(full.x - 2.0 * POP_PAD.x - DISC * 0.55, full.y - 2.0 * POP_PAD.y)
	var s: Dictionary = c["segs"][seg[0]]
	_show_text(_pop_text, s["text"], seg[2] if t >= float(s["type0"]) else 0.0)


func _update_title(t: float) -> void:
	var c = _chain_at(t, ["title"])
	if c == null:
		_title_box.visible = false
		return
	_title_box.visible = true
	var seg := _segment(c, t)
	var size: Vector2 = seg[1]
	var a := 1.0
	if t < c["start"] + TITLE_FADE:
		a = _ease((t - c["start"]) / TITLE_FADE)
	elif t >= c["out"]:
		a = 1.0 - _ease((t - c["out"]) / TITLE_FADE)
	var vp := _title_box.get_viewport_rect().size
	_title_box.modulate.a = a
	_title_box.size = size
	_title_box.pivot_offset = size * 0.5
	_title_box.scale = Vector2.ONE * lerpf(0.9, 1.0, a)
	_title_box.position = (vp - size) * 0.5 - Vector2(0, vp.y * 0.06)
	_title_text.position = TITLE_PAD
	_title_text.size = size - 2.0 * TITLE_PAD
	var s: Dictionary = c["segs"][seg[0]]
	_show_text(_title_text, s["text"], seg[2] if t >= float(s["type0"]) else 0.0)


static func _ease(k: float) -> float:
	k = clampf(k, 0.0, 1.0)
	return k * k * (3.0 - 2.0 * k)


func _icon_tex(name: String) -> Texture2D:
	if not _icons.has(name):
		var path := ProjectSettings.globalize_path("res://").path_join("../assets/icons/%s.png" % name).simplify_path()
		var img := Image.load_from_file(path)
		_icons[name] = ImageTexture.create_from_image(img) if img else null
	return _icons[name]
