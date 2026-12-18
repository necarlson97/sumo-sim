extends Control
## A stable's card, the stat card's (stat_card.gd) sibling: a pastel panel in the
## stable's colour with Memphis shapes round its icon, and a paper info panel:
## the stable's name and kanji, its description, the stablemaster and the hall,
## the members by rank (their colour, rank and shikona), and the members' career
## record together (wins, losses, yusho).
##
## Use: `var c := StableCard.new(); add_child(c); c.setup(id[, ctx])`. `ctx` puts the
## stable at a moment (the canon timeline's hovered day): "members" [[id, rank label],
## ...] in banzuke order, "standing" (text for the pill beside STABLE, e.g. "2nd of 7").
## Without it the members are the stable file's, at their files' ranks.

const Style = preload("res://style.gd")
const Roster = preload("res://roster_data.gd")
const CanonTime = preload("res://canon_time.gd")
const BanzukeInk = preload("res://banzuke_ink.gd")
const StatCard = preload("res://stat_card.gd")
const Tegata = preload("res://tegata.gd")

const W := StatCard.W
const TOP_H := 176.0            # the coloured panel's top part, over the info panel
const ICON := 92.0              # the stable's icon on its disc
const PAD := StatCard.PAD

var back: Panel
var info: PanelContainer
var stable_id := ""


func setup(id: String, ctx := {}) -> void:
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	stable_id = id
	for c in get_children():
		c.queue_free()
	var st := Roster.load_entry("stables", id)
	var belt: Array = st.get("belt_rgb", [])
	var col := Color(belt[0], belt[1], belt[2]) if belt.size() == 3 else Style.GRAY_2
	var hue := Style.pastel(col, 0.97, 0.22)
	var members: Array = ctx.get("members", _file_members(st))

	back = Panel.new()
	back.add_theme_stylebox_override("panel", Style.with_shadow(Style.box(hue, 32)))
	back.size = Vector2(W, TOP_H + 200)
	back.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(back)
	var top := Top.new()
	top.hue = hue
	top.tags = members.map(func(m): return m[0])
	top.size = Vector2(W, TOP_H)
	top.mouse_filter = Control.MOUSE_FILTER_IGNORE
	back.add_child(top)
	var tex := BanzukeInk.stable_icon(id)
	if tex:
		var icon := TextureRect.new()
		icon.texture = tex
		icon.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
		icon.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
		icon.size = Vector2(ICON, ICON)
		icon.position = Vector2(W * 0.5, Top.DISC_Y * TOP_H) - icon.size * 0.5
		icon.modulate = col.darkened(0.45)
		icon.mouse_filter = Control.MOUSE_FILTER_IGNORE
		back.add_child(icon)

	info = PanelContainer.new()
	info.add_theme_stylebox_override("panel", Style.with_shadow(Style.box(Style.PAPER, 24, Vector2(13, 16)), Vector2(0, 4), 0.08))
	info.position = Vector2(PAD, TOP_H)
	info.custom_minimum_size = Vector2(W - 2 * PAD, 0)
	info.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(info)
	info.add_child(_body(st, col, members, ctx))
	info.resized.connect(_fit)
	_fit()


func _fit() -> void:
	var bottom := TOP_H + info.size.y + PAD
	back.size.y = bottom
	size = Vector2(W, bottom)


## [[id, rank label], ...] from the stable file's members and their files' ranks, best first.
static func _file_members(st: Dictionary) -> Array:
	var out := []
	for id in st.get("members", []):
		var w := Roster.load_entry("wrestlers", str(id))
		out.append([str(id), str(w.get("rank", ""))])
	out.sort_custom(func(a, b):
		var ra := Roster.rank_ordinal(a[1])
		var rb := Roster.rank_ordinal(b[1])
		return (ra if ra >= 0.0 else 1e9) < (rb if rb >= 0.0 else 1e9))
	return out


func _body(st: Dictionary, col: Color, members: Array, ctx: Dictionary) -> Control:
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 6)
	v.mouse_filter = Control.MOUSE_FILTER_IGNORE

	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 6)
	row.add_child(_pill("STABLE", col.darkened(0.2), Style.PAPER))
	if ctx.has("standing"):
		row.add_child(_pill(str(ctx["standing"]).to_upper(), Style.GRAY_1, Style.INK_SOFT))
	v.add_child(row)

	var name_row := HBoxContainer.new()
	name_row.add_theme_constant_override("separation", 10)
	var name := str(st.get("name", stable_id.capitalize()))
	name_row.add_child(Style.label(name, 30 if name.length() < 14 else 24))
	var kanji := _stable_kanji(stable_id)
	if kanji != "":
		var k := Style.label(kanji, 22, Style.GRAY_3, 700)
		k.size_flags_vertical = Control.SIZE_SHRINK_END
		name_row.add_child(k)
	v.add_child(name_row)
	var desc := str(st.get("description", ""))
	if desc != "":
		var d := Style.label(desc, 13, Style.INK_SOFT, 500)
		d.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		d.custom_minimum_size.x = W - 2 * PAD - 26
		v.add_child(d)
	v.add_child(_rule())

	# the master then (the canon's stablemaster_at, at ctx "day"; else today's), from their file
	var t = CanonTime.start_of(int(floor(float(ctx["day"])))) if ctx.has("day") else null
	var mw := Roster.stablemaster(str(st.get("id", "")), t)
	st = st.duplicate()
	st["master"] = str(mw.get("shikona", "—"))
	st["master_kanji"] = str(mw.get("shikona_kanji", ""))
	for pair in [["MASTER", "master"], ["HALL", "arena"]]:
		var r := HBoxContainer.new()
		r.add_theme_constant_override("separation", 8)
		var cap := Style.label(pair[0], 11, Style.GRAY_3, 800)
		cap.custom_minimum_size.x = 58
		cap.size_flags_vertical = Control.SIZE_SHRINK_CENTER
		r.add_child(cap)
		r.add_child(Style.label(str(st.get(pair[1], "—")), 16, Style.INK, 800))
		var kj := str(st.get(pair[1] + "_kanji", ""))
		if kj != "":
			var kl := Style.label(kj, 15, Style.GRAY_3, 700)
			kl.size_flags_vertical = Control.SIZE_SHRINK_CENTER
			r.add_child(kl)
		v.add_child(r)
	v.add_child(_rule())

	v.add_child(Style.label("MEMBERS", 11, Style.GRAY_3, 800))
	var rec := {"wins": 0, "losses": 0, "draws": 0, "yusho": 0, "basho": 0}
	for m in members:
		var w := Roster.load_entry("wrestlers", str(m[0]))
		var r := Roster.record(w)
		for k in rec:
			rec[k] += int(r[k])
		var mr := HBoxContainer.new()
		mr.add_theme_constant_override("separation", 8)
		var chip := ColorRect.new()
		chip.color = Tegata.hue_for(w)
		chip.custom_minimum_size = Vector2(6, 18)
		chip.size_flags_vertical = Control.SIZE_SHRINK_CENTER
		mr.add_child(chip)
		var lab := Style.label(str(m[1]) if str(m[1]) != "" else "—", 13, Style.INK_SOFT, 600)
		lab.custom_minimum_size.x = 40
		mr.add_child(lab)
		mr.add_child(Style.label(str(w.get("shikona", str(m[0]).capitalize())), 15, Style.INK, 800))
		if r["yusho"] > 0:
			mr.add_child(_pill("%d× YUSHO" % r["yusho"], Style.BUTTER, Style.INK, 10))
		v.add_child(mr)
	if members.is_empty():
		v.add_child(Style.label("none on the banzuke", 13, Style.GRAY_3, 600))
	v.add_child(_rule())

	var tot := HBoxContainer.new()
	tot.add_theme_constant_override("separation", 6)
	var cap2 := Style.label("RECORD", 11, Style.GRAY_3, 800)
	cap2.custom_minimum_size.x = 58
	cap2.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	tot.add_child(cap2)
	var vals := [rec["wins"], rec["losses"]] + ([rec["draws"]] if rec["draws"] > 0 else [])
	for i in vals.size():
		if i > 0:
			tot.add_child(Style.label("–", 15, Style.GRAY_3, 800))
		tot.add_child(Style.label(str(vals[i]), 17, StatCard.RESULT_HUES[i].darkened(0.3), 900))
	if rec["yusho"] > 0:
		tot.add_child(Style.label("·", 15, Style.GRAY_3, 800))
		tot.add_child(_pill("%d YUSHO" % rec["yusho"], Style.BUTTER, Style.INK, 11))
	v.add_child(tot)
	return v


## The stable's name in kanji (data/kanji.json "stables"), "" if none.
static func _stable_kanji(id: String) -> String:
	var path := Roster.dir().path_join("kanji.json")
	if not FileAccess.file_exists(path):
		return ""
	var d = JSON.parse_string(FileAccess.get_file_as_string(path))
	if not d is Dictionary:
		return ""
	var s = d.get("stables", {}).get(id, "")
	return str(s) if s is String else str(s.get("kanji", "")) if s is Dictionary else ""


func _pill(text: String, bg: Color, fg: Color, font_size := 11) -> PanelContainer:
	var p := PanelContainer.new()
	p.add_theme_stylebox_override("panel", Style.box(bg, 99, Vector2(9, 2)))
	p.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	p.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	p.mouse_filter = Control.MOUSE_FILTER_IGNORE
	p.add_child(Style.label(text, font_size, fg, 800))
	return p


func _rule() -> Control:
	var line := HSeparator.new()
	var sb := StyleBoxLine.new()
	sb.color = Style.GRAY_1
	sb.thickness = 2
	line.add_theme_stylebox_override("separator", sb)
	line.add_theme_constant_override("separation", 8)
	return line


## The stat card's Memphis shapes, round a disc sized for the icon.
class Top extends StatCard.Decor:
	const DISC_Y := 0.52

	func _draw() -> void:
		var s := size
		draw_circle(Vector2(s.x * 0.5, s.y * DISC_Y), 66.0, disc(hue))
		var colours := [hue.darkened(0.28), Style.PAPER, Style.BUTTER, Style.CORAL]
		for i in mini(tags.size(), SLOTS.size()):
			var h: int = hash(str(tags[i]))
			var c: Color = colours[(h / SHAPES.size()) % colours.size()]
			_shape(SHAPES[h % SHAPES.size()], Vector2(s.x * SLOTS[i].x, s.y * SLOTS[i].y), float((h / 32) % 8) * TAU / 8.0, c)
