extends Control
## One wrestler's stat card: a pastel panel in their stable's colour with Memphis
## shapes, their live posed portrait standing in it (poking out over the top and
## the inner edge), and a paper info panel in front of the portrait's legs:
## rank, shikona, stable, height / weight with their tags, career record and
## special traits. Hovering a tag explains what it does. To the right of the
## portrait, a flat body figure shows body and per-joint stamina as the replay
## plays (body_stamina.gd).
##
## With `body_only`, the card is just that figure (and its walk pad) on a tall
## coloured panel, the figure as big as `fit_height` allows, the panel fitted round it.

const Style = preload("res://style.gd")
const Roster = preload("res://roster_data.gd")
const Portrait = preload("res://portrait.gd")
const Poses = preload("res://poses.gd")
const BodyStamina = preload("res://body_stamina.gd")

const PORTRAIT_W := 300.0      # the portrait's part of the card
const COL := 44.0               # the stamina figure's column, right of the portrait
const STAMINA_TUCK := 32.0      # how far the stamina figure reaches back over the portrait
const STAMINA_DIP := 40.0       # ... and down over the info panel
const W := PORTRAIT_W + COL
const BACK_TOP := 72.0          # top of the coloured panel (the portrait rises above it)
const INFO_TOP := 250.0         # top of the paper info panel
const PORTRAIT_SIZE := Vector2i(300, 372)
const PORTRAIT_TOP := -16.0
const PORTRAIT_RES := 1.5        # portrait render pixels per display pixel, so it stays sharp when the window is scaled up
const POKE := 42.0              # how far the portrait pokes past the card's inner edge
const PAD := 14.0
const BODY_PAD := 18.0          # body-only: round the figure
const BODY_MAX_SCALE := 3.0     # body-only: most the figure is scaled up

var body_only := false

var back: Panel
var info: PanelContainer
var portrait: Portrait
var stamina: Control


## `entry`: the wrestler's replay "faces" entry ({} for old replays). The card
## sits on the screen's left (`on_left`) or right; the portrait faces inward.
## `wounds`: the wrestler's wounds.gd, for the portrait to show too (or null).
func setup(data: Dictionary, prefix: String, entry: Dictionary, on_left: bool, wounds = null) -> void:
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	var id := str(entry.get("name", ""))
	var w := Roster.load_entry("wrestlers", id)
	var stable := Roster.load_entry("stables", str(w.get("stable", "")))
	var looks: Dictionary = data.get("looks", {}).get(prefix, {})
	var hue := Style.pastel(looks["skin"], 0.97, 0.22) if looks.has("skin") else Style.pastel(_belt(data, prefix, stable), 0.97, 0.22)

	back = Panel.new()
	back.add_theme_stylebox_override("panel", Style.with_shadow(Style.box(hue, 32)))
	back.position = Vector2(0, BACK_TOP)
	back.size = Vector2(W, INFO_TOP - BACK_TOP + 200)
	back.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(back)
	if body_only:
		back.position = Vector2.ZERO
		back.add_theme_stylebox_override("panel", Style.with_shadow(Style.box(Color.WHITE, 32)))
		_add_stamina(data, prefix, entry, looks, stable, hue)
		fit_height(INFO_TOP + 200)
		return
	var decor := Decor.new()
	decor.tags = _tag_ids(w)
	decor.hue = hue
	decor.size = Vector2(PORTRAIT_W, INFO_TOP - BACK_TOP)
	decor.mouse_filter = Control.MOUSE_FILTER_IGNORE
	back.add_child(decor)

	portrait = Portrait.new()
	portrait.res_scale = PORTRAIT_RES
	portrait.wounds = wounds
	add_child(portrait)
	portrait.setup(data, prefix, entry, Poses.for_wrestler(w, id + prefix), not on_left, PORTRAIT_SIZE)
	var tex := TextureRect.new()
	tex.texture = portrait.get_texture()
	tex.expand_mode = TextureRect.EXPAND_IGNORE_SIZE   # drawn at display size, not its pixel size
	var at := Vector2(POKE if on_left else -POKE, PORTRAIT_TOP)
	tex.position = at
	tex.size = Vector2(PORTRAIT_SIZE)
	tex.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(tex)
	# the portrait grows its texture to leave room for its upper body to swing;
	# keep the wrestler where they were and let the extra spill around them
	portrait.framed.connect(func(offset: Vector2) -> void:
		tex.position = at - offset
		tex.size = portrait.display_size())

	info = PanelContainer.new()
	info.add_theme_stylebox_override("panel", Style.with_shadow(Style.box(Style.PAPER, 24, Vector2(18, 16)), Vector2(0, 4), 0.08))
	info.position = Vector2(PAD, INFO_TOP)
	info.custom_minimum_size = Vector2(W - 2 * PAD, 0)
	info.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(info)
	info.add_child(_info_body(w, stable, id, hue))
	info.resized.connect(_fit)

	# over the portrait and the top of the info panel, tucked in by the portrait
	_add_stamina(data, prefix, entry, looks, stable, hue)
	stamina.position = Vector2(PORTRAIT_W - STAMINA_TUCK, INFO_TOP + STAMINA_DIP - BodyStamina.SIZE.y)
	_fit()


func _add_stamina(data: Dictionary, prefix: String, entry: Dictionary, looks: Dictionary, stable: Dictionary, hue: Color) -> void:
	stamina = BodyStamina.new()
	add_child(stamina)
	# the training log's actions are the learner's: wrestler A, the first prefix
	var learner: bool = data["bodies"].size() > 0 and str(data["bodies"][0]).begins_with(prefix)
	var acts: Array = data.get("train", {}).get("action", []) if learner else []
	var bases: Array = data.get("train", {}).get("height_base", []) if learner else []
	var grips: Array = []
	for ev in data.get("events", []):
		if ev.get("prefix", "") == prefix:
			grips = ev.get("grips", [])
	var belt := _belt(data, prefix, stable)
	stamina.setup(entry, float(data.get("dt", 0.02)), looks.get("skin", belt), acts,
		Decor.disc(hue), grips, data.get("grip_fields", []).size(), bases,
		float(data.get("ring_radius", 2.275)), looks.get("belt", belt))


## Body-only: scale the figure (and its walk pad) to fill at most `h` of
## height; the card fits round it, BODY_PAD clear of it on every side.
func fit_height(h: float) -> void:
	# the figure with the crouch figure, footprints and walk pad round it
	var box: Rect2 = stamina.extent()
	var fig := Vector2(box.size.x, box.end.y)
	var left := -box.position.x
	# the figure's box has a sliver of nothing above the head's outline
	var head: Array = BodyStamina.PARTS["head"]
	var above: float = head[2].y - head[4] - BodyStamina.OUTLINE
	fig.y -= above
	var s := clampf((h - 2 * BODY_PAD) / fig.y, 0.5, BODY_MAX_SCALE)
	var w := fig.x * s + 2 * BODY_PAD
	h = fig.y * s + 2 * BODY_PAD
	stamina.scale = Vector2(s, s)
	stamina.position = Vector2(BODY_PAD + left * s, BODY_PAD - above * s)
	# the dials midway between the leg and the card's edge (in the figure's px)
	stamina.centre_dials(box.end.x + BODY_PAD / s)
	back.size = Vector2(w, h)
	size = Vector2(w, h)


## Replay time `t` (s): moves the stamina figure along, and the portrait's bruises.
func update(t: float) -> void:
	if stamina:
		stamina.update(t)
	if portrait:
		portrait.show_wounds(t)


## The stable's belt colour, else the mawashi as drawn in the replay.
func _belt(data: Dictionary, prefix: String, stable: Dictionary) -> Color:
	var rgb: Array = stable.get("belt_rgb", [])
	if rgb.size() == 3:
		return Color(rgb[0], rgb[1], rgb[2])
	for g in data["geoms"]:
		if g["name"] == prefix + "mawashi":
			return Color(g["rgba"][0], g["rgba"][1], g["rgba"][2])
	return Style.LILAC


## Height and weight tags, then the special traits in a fixed order, so the same
## tags always lay out the same shapes.
func _tag_ids(w: Dictionary) -> Array:
	var tags: Dictionary = w.get("tags", {})
	var ids: Array = []
	for k in ["height", "weight"]:
		if str(tags.get(k, "")) != "":
			ids.append(str(tags[k]))
	var specials: Array = tags.get("special", []).duplicate()
	specials.sort()
	for t in specials:
		ids.append(str(t))
	return ids


func _fit() -> void:
	if body_only:
		return
	var bottom := INFO_TOP + info.size.y + PAD
	back.size.y = bottom - BACK_TOP
	size = Vector2(W, bottom)


func _info_body(w: Dictionary, stable: Dictionary, id: String, hue: Color) -> Control:
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 6)
	col.mouse_filter = Control.MOUSE_FILTER_IGNORE

	# rank pill, then the shikona as big as fits
	var rank := Roster.rank_name(w.get("rank"))
	var row := HBoxContainer.new()
	row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	row.add_child(_pill(rank.to_upper() if rank != "" else "UNRANKED", Style.CORAL if rank != "" else Style.GRAY_2,
		Style.PAPER if rank != "" else Style.INK_SOFT, 11))
	col.add_child(row)
	var shikona := str(w.get("shikona", id.capitalize() if id != "" else "Unknown rikishi"))
	var name_label := Style.label(shikona, _fit_size(shikona, PORTRAIT_W - STAMINA_TUCK - 2 * PAD - 24, 30, 18))
	name_label.add_theme_constant_override("line_spacing", -4)
	col.add_child(name_label)

	# stable: colour dot + name, its description on hover
	var st := HBoxContainer.new()
	st.add_theme_constant_override("separation", 7)
	st.mouse_filter = Control.MOUSE_FILTER_PASS
	st.tooltip_text = str(stable.get("description", ""))
	var dot := Panel.new()
	var belt: Array = stable.get("belt_rgb", [])
	var stable_col := Color(belt[0], belt[1], belt[2]) if belt.size() == 3 else hue.darkened(0.25)
	dot.add_theme_stylebox_override("panel", Style.box(stable_col, 99, Vector2.ZERO))
	dot.custom_minimum_size = Vector2(10, 10)
	dot.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	dot.mouse_filter = Control.MOUSE_FILTER_IGNORE
	st.add_child(dot)
	st.add_child(Style.label(str(stable.get("name", "No stable")), 14, Style.INK_SOFT, 700))
	col.add_child(st)
	col.add_child(_rule())

	if w.is_empty():
		return col

	# height, weight, record
	var stats := HBoxContainer.new()
	stats.add_theme_constant_override("separation", 6)
	stats.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var tags: Dictionary = w.get("tags", {})
	stats.add_child(_stat(_num(w.get("height_cm")), "cm", _tag_chip(str(tags.get("height", "")), Style.SKY, 11)))
	stats.add_child(_stat(_num(w.get("weight_kg")), "kg", _tag_chip(str(tags.get("weight", "")), Style.BUTTER, 11)))
	var r := Roster.record(w)
	var bouts: int = r["wins"] + r["losses"] + r["draws"]
	if bouts > 0:
		var wl := "%d–%d" % [r["wins"], r["losses"]] + ("–%d" % r["draws"] if r["draws"] > 0 else "")
		var cap := _pill("W–L–D" if r["draws"] > 0 else "W–L", Style.GRAY_1, Style.INK_SOFT, 11)
		var stat := _stat(wl, "", cap)
		stat.mouse_filter = Control.MOUSE_FILTER_PASS
		stat.tooltip_text = "%d basho · %d yusho" % [r["basho"], r["yusho"]]
		stats.add_child(stat)
	else:
		stats.add_child(_stat("—", "", _pill("DEBUT", Style.MINT, Style.INK, 11)))
	col.add_child(stats)

	# special traits
	var specials: Array = tags.get("special", [])
	if not specials.is_empty():
		col.add_child(_rule())
		col.add_child(Style.label("TRAITS", 11, Style.GRAY_3, 800))
		var flow := HFlowContainer.new()
		flow.add_theme_constant_override("h_separation", 6)
		flow.add_theme_constant_override("v_separation", 6)
		flow.mouse_filter = Control.MOUSE_FILTER_IGNORE
		for i in specials.size():
			flow.add_child(_tag_chip(str(specials[i]), Style.TRAIT_HUES[i % Style.TRAIT_HUES.size()], 13))
		col.add_child(flow)
	return col


func _num(v) -> String:
	return "—" if v == null else str(roundi(float(v)))


## Largest font size (down to `smallest`) at which `text` fits in `width`.
func _fit_size(text: String, width: float, biggest: int, smallest: int) -> int:
	var f := Style.font()
	var s := biggest
	while s > smallest and f.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, s).x > width:
		s -= 1
	return s


func _rule() -> Control:
	var line := HSeparator.new()
	var sb := StyleBoxLine.new()
	sb.color = Style.GRAY_1
	sb.thickness = 2
	line.add_theme_stylebox_override("separator", sb)
	line.add_theme_constant_override("separation", 8)
	return line


func _pill(text: String, bg: Color, fg: Color, font_size := 12) -> PanelContainer:
	var p := PanelContainer.new()
	p.add_theme_stylebox_override("panel", Style.box(bg, 99, Vector2(9, 3)))
	p.mouse_filter = Control.MOUSE_FILTER_IGNORE
	p.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	p.add_child(Style.label(text, font_size, fg, 800))
	return p


## A big number with a small unit, and a caption pill under it.
func _stat(value: String, unit: String, caption: Control) -> VBoxContainer:
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 2)
	v.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	v.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var line := HBoxContainer.new()
	line.add_theme_constant_override("separation", 2)
	line.mouse_filter = Control.MOUSE_FILTER_IGNORE
	line.add_child(Style.label(value, 24, Style.INK, 800))
	if unit != "":
		var u := Style.label(unit, 13, Style.INK_SOFT, 700)
		u.size_flags_vertical = Control.SIZE_SHRINK_END
		u.custom_minimum_size.y = 26
		line.add_child(u)
	v.add_child(line)
	v.add_child(caption)
	return v


func _tag_chip(tag_id: String, bg: Color, font_size: int) -> Control:
	var tag := Roster.load_entry("tags", tag_id)
	if tag.is_empty():
		return _pill(tag_id.capitalize().to_upper() if tag_id != "" else "—", Style.GRAY_1, Style.INK_SOFT, font_size)
	var chip := TagChip.new()
	chip.tag = tag
	chip.tooltip_text = str(tag.get("name", tag_id))
	chip.mouse_filter = Control.MOUSE_FILTER_PASS
	chip.mouse_default_cursor_shape = Control.CURSOR_HELP
	chip.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	chip.add_theme_stylebox_override("panel", Style.box(bg, 99, Vector2(10 if font_size > 12 else 9, 4 if font_size > 12 else 3)))
	var text := str(tag.get("name", tag_id))
	chip.add_child(Style.label(text.to_upper() if font_size <= 12 else text, font_size, Style.INK, 800))
	return chip


## A tag pill whose tooltip says what the tag does.
class TagChip extends PanelContainer:
	var tag: Dictionary

	func _make_custom_tooltip(_for_text: String) -> Object:
		var v := VBoxContainer.new()
		v.add_theme_constant_override("separation", 4)
		v.add_child(Style.label(str(tag.get("name", "")), 16, Style.PAPER, 800))
		var kind := str(tag.get("kind", ""))
		if kind != "" and kind != "special":
			v.add_child(Style.label(kind.to_upper() + " CLASS", 10, Style.GRAY_3, 800))
		var d := Style.label(str(tag.get("description", "")), 13, Style.GRAY_2, 500)
		d.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		d.custom_minimum_size.x = 250
		v.add_child(d)
		for e in Roster.effect_texts(tag):
			var eff := PanelContainer.new()
			eff.add_theme_stylebox_override("panel", Style.box(Style.MINT if e[1] else Style.CORAL, 99, Vector2(9, 3)))
			eff.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
			eff.add_child(Style.label(e[0], 12, Style.INK, 800))
			v.add_child(eff)
		return v


## Memphis confetti for the coloured panel: a soft sun disc behind the
## portrait, and one little shape per tag. Each tag always draws the same shape
## in the same colour, and the tags fill the slots around the portrait in order,
## so wrestlers with the same tags get the same panel.
class Decor extends Control:
	const SLOTS := [Vector2(0.13, 0.24), Vector2(0.87, 0.22), Vector2(0.11, 0.74),
		Vector2(0.89, 0.72), Vector2(0.27, 0.10), Vector2(0.73, 0.08), Vector2(0.20, 0.50), Vector2(0.80, 0.48)]
	const SHAPES := ["ring", "squiggle", "dots", "triangle", "half_disc", "plus", "zigzag", "square"]

	var tags: Array = []
	var hue := Color.WHITE

	## The soft sun disc's colour (also the stamina figure's low-effort outline).
	static func disc(c: Color) -> Color:
		return c.lightened(0.45)

	func _draw() -> void:
		var s := size
		draw_circle(Vector2(s.x * 0.5, s.y * 0.62), s.x * 0.33, disc(hue))
		var colours := [hue.darkened(0.28), Style.PAPER, Style.BUTTER, Style.CORAL]
		for i in mini(tags.size(), SLOTS.size()):
			var h: int = hash(str(tags[i]))
			var shape: String = SHAPES[h % SHAPES.size()]
			var c: Color = colours[(h / SHAPES.size()) % colours.size()]
			var turn := float((h / 32) % 8) * TAU / 8.0
			_shape(shape, Vector2(s.x * SLOTS[i].x, s.y * SLOTS[i].y), turn, c)

	func _shape(shape: String, at: Vector2, turn: float, c: Color) -> void:
		draw_set_transform(at, turn)
		match shape:
			"ring":
				draw_arc(Vector2.ZERO, 12.0, 0.0, TAU, 32, c, 4.0, true)
			"squiggle":
				var pts := PackedVector2Array()
				for i in 21:
					pts.append(Vector2(i * 2.4 - 24.0, sin(i * 0.65) * 5.0))
				draw_polyline(pts, c, 4.0, true)
			"dots":
				for i in 3:
					for j in 3:
						draw_circle(Vector2(i - 1, j - 1) * 10.0, 2.4, c)
			"triangle":
				draw_colored_polygon(PackedVector2Array([Vector2(0, -11), Vector2(11, 8), Vector2(-11, 8)]), c)
			"half_disc":
				var pts := PackedVector2Array()
				for i in 17:
					pts.append(Vector2.from_angle(PI * i / 16.0) * 12.0)
				draw_colored_polygon(pts, c)
			"plus":
				draw_rect(Rect2(-11, -3, 22, 6), c)
				draw_rect(Rect2(-3, -11, 6, 22), c)
			"zigzag":
				draw_polyline(PackedVector2Array([Vector2(-16, 4), Vector2(-8, -4), Vector2(0, 4), Vector2(8, -4), Vector2(16, 4)]), c, 4.0, true)
			"square":
				draw_rect(Rect2(-8, -8, 16, 16), c)
		draw_set_transform(Vector2.ZERO)
