extends Control
## One wrestler's stat card: a pastel panel in their stable's colour with Memphis
## shapes, their live posed portrait standing in it (poking out over the top and
## the inner edge), and a paper info panel in front of the portrait's legs:
## rank, shikona, stable, height / weight with their tags, career record and
## special traits. Hovering a tag explains what it does.

const Style = preload("res://style.gd")
const Roster = preload("res://roster_data.gd")
const Portrait = preload("res://portrait.gd")
const Poses = preload("res://poses.gd")

const W := 300.0
const BACK_TOP := 72.0          # top of the coloured panel (the portrait rises above it)
const INFO_TOP := 250.0         # top of the paper info panel
const PORTRAIT_SIZE := Vector2i(300, 372)
const PORTRAIT_TOP := -16.0
const POKE := 42.0              # how far the portrait pokes past the card's inner edge
const PAD := 14.0

var back: Panel
var info: PanelContainer
var portrait: SubViewport


## `entry`: the wrestler's replay "faces" entry ({} for old replays). The card
## sits on the screen's left (`on_left`) or right; the portrait faces inward.
func setup(data: Dictionary, prefix: String, entry: Dictionary, on_left: bool) -> void:
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	var id := str(entry.get("name", ""))
	var w := Roster.load_entry("wrestlers", id)
	var stable := Roster.load_entry("stables", str(w.get("stable", "")))
	var looks: Dictionary = data.get("looks", {}).get(prefix, {})
	var hue := Style.pastel(looks["skin"], 0.86, 0.5) if looks.has("skin") else Style.pastel(_belt(data, prefix, stable))

	back = Panel.new()
	back.add_theme_stylebox_override("panel", Style.with_shadow(Style.box(hue, 32)))
	back.position = Vector2(0, BACK_TOP)
	back.size = Vector2(W, INFO_TOP - BACK_TOP + 200)
	back.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(back)
	var decor := Decor.new()
	decor.rng_seed = hash(id + prefix)
	decor.hue = hue
	decor.size = Vector2(W, INFO_TOP - BACK_TOP)
	decor.mouse_filter = Control.MOUSE_FILTER_IGNORE
	back.add_child(decor)

	portrait = Portrait.new()
	add_child(portrait)
	portrait.setup(data, prefix, entry, Poses.for_wrestler(w, id + prefix), not on_left, PORTRAIT_SIZE)
	var tex := TextureRect.new()
	tex.texture = portrait.get_texture()
	tex.position = Vector2(POKE if on_left else -POKE, PORTRAIT_TOP)
	tex.size = Vector2(PORTRAIT_SIZE)
	tex.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(tex)

	info = PanelContainer.new()
	info.add_theme_stylebox_override("panel", Style.with_shadow(Style.box(Style.PAPER, 24, Vector2(18, 16)), Vector2(0, 4), 0.08))
	info.position = Vector2(PAD, INFO_TOP)
	info.custom_minimum_size = Vector2(W - 2 * PAD, 0)
	info.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(info)
	info.add_child(_info_body(w, stable, id, hue))
	info.resized.connect(_fit)
	_fit()


## The stable's belt colour, else the mawashi as drawn in the replay.
func _belt(data: Dictionary, prefix: String, stable: Dictionary) -> Color:
	var rgb: Array = stable.get("belt_rgb", [])
	if rgb.size() == 3:
		return Color(rgb[0], rgb[1], rgb[2])
	for g in data["geoms"]:
		if g["name"] == prefix + "mawashi":
			return Color(g["rgba"][0], g["rgba"][1], g["rgba"][2])
	return Style.LILAC


func _fit() -> void:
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
	var name_label := Style.label(shikona, _fit_size(shikona, W - 2 * PAD - 36, 30, 18))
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
		var e := Roster.effect_text(tag)
		var eff := PanelContainer.new()
		eff.add_theme_stylebox_override("panel", Style.box(Style.MINT if e[1] else Style.CORAL, 99, Vector2(9, 3)))
		eff.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
		eff.add_child(Style.label(e[0], 12, Style.INK, 800))
		v.add_child(eff)
		return v


## Memphis confetti for the coloured panel: a soft sun disc behind the
## portrait, a ring, a squiggle and a few dots, laid out from `rng_seed`.
class Decor extends Control:
	var rng_seed := 0
	var hue := Color.WHITE

	func _draw() -> void:
		var rng := RandomNumberGenerator.new()
		rng.seed = rng_seed
		var s := size
		var light := hue.lightened(0.35)
		var dark := hue.darkened(0.18)
		draw_circle(Vector2(s.x * rng.randf_range(0.42, 0.58), s.y * 0.62), s.x * 0.33, light)
		var ring_at := Vector2(s.x * rng.randf_range(0.08, 0.22), s.y * rng.randf_range(0.18, 0.4))
		draw_arc(ring_at, 13.0, 0.0, TAU, 32, Style.PAPER, 4.0, true)
		var squiggle := PackedVector2Array()
		var sq := Vector2(s.x * rng.randf_range(0.70, 0.78), s.y * rng.randf_range(0.12, 0.3))
		for i in 25:
			squiggle.append(sq + Vector2(i * 2.4, sin(i * 0.65) * 5.0))
		draw_polyline(squiggle, dark, 4.0, true)
		var dots := Vector2(s.x * rng.randf_range(0.06, 0.16), s.y * rng.randf_range(0.66, 0.8))
		for i in 3:
			for j in 3:
				draw_circle(dots + Vector2(i, j) * 11.0, 2.4, dark)
		var tri := Vector2(s.x * rng.randf_range(0.82, 0.9), s.y * rng.randf_range(0.62, 0.8))
		draw_colored_polygon(PackedVector2Array([tri + Vector2(0, -10), tri + Vector2(10, 8), tri + Vector2(-10, 8)]), Style.BUTTER)
