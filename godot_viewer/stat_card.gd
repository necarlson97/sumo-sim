extends Control
## One wrestler's stat card: a pastel panel in their stable's colour with Memphis
## shapes, their live posed portrait standing in it (poking out over the top and
## the inner edge), and a paper info panel in front of the portrait's legs:
## rank, shikona, stable (its icon on its colour) and age; height / weight
## tags with the numbers under them, and handedness; special traits; then the
## fighting style beside the record going into this bout in a basho (replay
## meta "records") over the career record.
##
## Verbose (set_verbose): the same card with more under it (stat_card_verbose.gd):
## kanji and stablemaster, top-3 kimarite won and lost, rank history, per-bout
## numbers against the roster, head-to-head with this bout's opponent, injuries.
## Every part is built once; set_verbose only shows or hides them. Hovering a tag explains what it does. To the right of the
## portrait, a flat body figure shows body and per-joint stamina as the replay
## plays (body_stamina.gd).
##
## With `body_only`, the card is just that figure (and its walk pad) on a tall
## coloured panel, the figure as big as `fit_height` allows, the panel fitted round it.

const Style = preload("res://style.gd")
const Roster = preload("res://roster_data.gd")
const Portrait = preload("res://portrait.gd")
const Poses = preload("res://poses.gd")
const BanzukeInk = preload("res://banzuke_ink.gd")
const Verbose = preload("res://stat_card_verbose.gd")
const BodyStamina = preload("res://body_stamina.gd")
const CanonTime = preload("res://canon_time.gd")
const Ledger = preload("res://canon_ledger.gd")

const PORTRAIT_W := 300.0      # the portrait's part of the card
const COL := 74.0               # the stamina figure's column, right of the portrait (wide enough for the info panel's style row)
const STAMINA_TUCK := 32.0      # how far the stamina figure reaches back over the portrait
const STAMINA_SHIFT := 15.0     # ... less this, keeping it near the middle of the widened column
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

# pastel fill per fighting style (data/kimarite.json "styles")
const STYLE_HUES := {"tsuki": Style.CORAL, "oshi": Style.PEACH, "yotsu": Style.SKY, "nage": Style.LILAC,
	"ashi": Style.MINT, "hiki": Style.BUTTER, "okuri": Color("a4d4e1")}   # mint and sky, halfway
const MIXED_HUE := Style.GRAY_2
const SIZE_TAG_FONT := 14        # height / weight / handedness chips
const TRAIT_FONT := 15
# W / L / D: the basho record's letters, and the career digits (deepened, to read small)
const RESULT_HUES := [Style.MINT, Style.CORAL, Style.GRAY_3]
const STABLE_DOT := 22.0
const STABLE_DOT_WHITE := 0.7    # the stable's disc: its colour this far toward white
const HOLD_ICON := "assets/icons/hold.png"   # a right hand, palm out; mirrored for left
const RIGHT_HAND_BG := Style.PEACH
const LEFT_HAND_BG := Style.SKY
const TROPHY_ICON := "assets/icons/trophy icon.png"
const RIBBON_ICON := "assets/icons/won ribbon.png"
const TROPHY_DIGIT_AT := Vector2(0.5, 0.5)    # the count's centre on each icon, as a share of its size (the middle of its outline)
const RIBBON_DIGIT_AT := Vector2(0.5, 0.5)
const BADGE_DIGIT := 0.55        # the count's font size, as a share of the badge's height
const BADGE := 34.0
const VERBOSE_KIMARITE := 3     # kimarite listed under STRENGTHS / WEAKNESSES when verbose

static var _icons := {}

var body_only := false
var verbose := false
var _verbose_only: Array = []   # shown only when verbose
var _compact_only: Array = []   # shown only when not

var back: Panel
var info: PanelContainer
var portrait: Portrait
var stamina: Control
var _prefix := ""          # the wrestler this card is for ("a_" / "b_")


## `entry`: the wrestler's replay "faces" entry ({} for old replays). The card
## sits on the screen's left (`on_left`) or right; the portrait faces inward.
## `wounds`: the wrestler's wounds.gd, for the portrait to show too (or null).
func setup(data: Dictionary, prefix: String, entry: Dictionary, on_left: bool, wounds = null) -> void:
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	_prefix = prefix
	var id := str(entry.get("name", ""))
	var w := Roster.load_entry("wrestlers", id)
	var stable := Roster.load_entry("stables", str(w.get("stable", "")))
	var looks: Dictionary = data.get("looks", {}).get(prefix, {})
	var hue := Style.pastel(looks["skin"], 0.97, 0.22) if looks.has("skin") else Style.pastel(_belt(data, prefix, stable), 0.97, 0.22)

	back = Panel.new()
	back.name = "back"  # (named: the announcer's [arrow:] finds it)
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
	portrait.name = "portrait_view"
	portrait.res_scale = PORTRAIT_RES
	portrait.wounds = wounds
	add_child(portrait)
	portrait.setup(data, prefix, entry, Poses.for_wrestler(w, id + prefix), not on_left, PORTRAIT_SIZE)
	var tex := TextureRect.new()
	tex.name = "portrait"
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
	info.name = "info"
	info.add_theme_stylebox_override("panel", Style.with_shadow(Style.box(Style.PAPER, 24, Vector2(13, 16)), Vector2(0, 4), 0.08))
	info.position = Vector2(PAD, INFO_TOP)
	info.custom_minimum_size = Vector2(W - 2 * PAD, 0)
	info.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(info)
	info.add_child(_info_body(w, stable, id, hue, data.get("meta", {})))
	info.resized.connect(_fit)
	set_verbose(verbose)

	# over the portrait and the top of the info panel, tucked in by the portrait
	_add_stamina(data, prefix, entry, looks, stable, hue)
	stamina.position = Vector2(PORTRAIT_W - STAMINA_TUCK + STAMINA_SHIFT, INFO_TOP + STAMINA_DIP - BodyStamina.SIZE.y)
	_fit()


func _add_stamina(data: Dictionary, prefix: String, entry: Dictionary, looks: Dictionary, stable: Dictionary, hue: Color) -> void:
	stamina = BodyStamina.new()
	stamina.name = "body"
	add_child(stamina)
	# the training log's actions are the learner's: wrestler A, the first prefix
	var learner: bool = data["bodies"].size() > 0 and str(data["bodies"][0]).begins_with(prefix)
	var acts: Array = data.get("train", {}).get("action", []) if learner else []
	var bases: Array = data.get("train", {}).get("height_base", []) if learner else []
	var imitate: Array = data.get("train", {}).get("imitate", []) if learner else []
	var grips: Array = []
	for ev in data.get("events", []):
		if ev.get("prefix", "") == prefix:
			grips = ev.get("grips", [])
	var belt := _belt(data, prefix, stable)
	stamina.setup(entry, float(data.get("dt", 0.02)), looks.get("skin", belt), acts,
		Decor.disc(hue), grips, data.get("grip_fields", []).size(), bases,
		float(data.get("ring_radius", 2.275)), looks.get("belt", belt), imitate, Style.INK_SOFT)
	for g in data.get("gate", []):     # a multi-expert policy's gate: the expert dots in the head
		if str(g.get("prefix", "")) == prefix:
			stamina.set_gate(g.get("rows", []), looks.get("skin", belt))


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


## Show the verbose card's extra parts, or the compact card.
func set_verbose(v: bool) -> void:
	verbose = v
	for n in _verbose_only:
		n.visible = v
	for n in _compact_only:
		n.visible = not v
	if info:
		info.reset_size()     # let it shrink back too
		_fit()


func _fit() -> void:
	if body_only:
		return
	var bottom := INFO_TOP + info.size.y + PAD
	back.size.y = bottom - BACK_TOP
	size = Vector2(W, bottom)


func _info_body(w: Dictionary, stable: Dictionary, id: String, hue: Color, meta: Dictionary) -> Control:
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 6)
	col.mouse_filter = Control.MOUSE_FILTER_IGNORE

	# rank pill, then the shikona as big as fits
	var rank := Roster.rank_name(w.get("rank"))
	var row := HBoxContainer.new()
	row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	row.name = "rank"
	row.add_child(_pill(rank.to_upper() if rank != "" else "UNRANKED", Style.CORAL if rank != "" else Style.GRAY_2,
		Style.PAPER if rank != "" else Style.INK_SOFT, 11))
	col.add_child(row)
	var gens = meta.get("gen")     # self-play: which generation this side is (sumo/generations.py)
	if gens is Dictionary and gens.get(_prefix) is Dictionary:
		row.add_theme_constant_override("separation", 6)
		row.add_child(_gen_pill(gens[_prefix]))
	var shikona := str(w.get("shikona", id.capitalize() if id != "" else "Unknown rikishi"))
	var name_label := Style.label(shikona, _fit_size(shikona, PORTRAIT_W - STAMINA_TUCK - 2 * PAD - 24, 30, 18))
	name_label.name = "name"
	name_label.add_theme_constant_override("line_spacing", -4)
	col.add_child(name_label)

	# stable: colour dot + name, its description on hover
	var st := HBoxContainer.new()
	st.name = "stable"
	st.add_theme_constant_override("separation", 7)
	st.mouse_filter = Control.MOUSE_FILTER_PASS
	st.tooltip_text = str(stable.get("description", ""))
	var belt: Array = stable.get("belt_rgb", [])
	var stable_col := Color(belt[0], belt[1], belt[2]) if belt.size() == 3 else hue.darkened(0.25)
	st.add_child(_stable_dot(str(w.get("stable", "")), stable_col))
	st.add_child(Style.label(str(stable.get("name", "No stable")), 14, Style.INK_SOFT, 700))
	if w.has("starting_age"):
		st.add_child(Style.label("·", 14, Style.GRAY_3, 800))
		var led = Ledger.shared()      # their canon age on the replay's day (canon_time.gd)
		var age := Style.label("%d yrs" % led.cal.age_at(id, w, led.at_meta(meta)), 14, Style.INK_SOFT, 700)
		age.mouse_filter = Control.MOUSE_FILTER_PASS
		age.tooltip_text = "Born " + CanonTime.pretty(led.cal.born(id, w))
		st.add_child(age)
	col.add_child(st)
	if not w.is_empty():
		col.add_child(_verbose_part(Verbose.stable_line(w, stable)))
	col.add_child(_rule())

	if w.is_empty():
		return col

	# special traits
	var tags: Dictionary = w.get("tags", {})
	var specials: Array = tags.get("special", [])
	if not specials.is_empty():
		col.add_child(Style.label("TRAITS", 11, Style.GRAY_3, 800))
		var flow := HFlowContainer.new()
		flow.add_theme_constant_override("h_separation", 6)
		flow.add_theme_constant_override("v_separation", 6)
		flow.mouse_filter = Control.MOUSE_FILTER_IGNORE
		for i in specials.size():
			flow.add_child(_tag_chip(str(specials[i]), Style.TRAIT_HUES[i % Style.TRAIT_HUES.size()], TRAIT_FONT))
		col.add_child(flow)
		col.add_child(_rule())

	# height / weight tags with their numbers under them, and handedness
	var stats := HBoxContainer.new()
	stats.name = "stats"
	stats.add_theme_constant_override("separation", 6)
	stats.mouse_filter = Control.MOUSE_FILTER_IGNORE
	stats.add_child(_stat(_num(w.get("height_cm")), "cm", _tag_chip(str(tags.get("height", "")), Style.SKY, SIZE_TAG_FONT)))
	stats.add_child(_stat(_num(w.get("weight_kg")), "kg", _tag_chip(str(tags.get("weight", "")), Style.BUTTER, SIZE_TAG_FONT)))
	var hand := str(w.get("handedness", ""))
	if hand in ["right", "left"]:
		stats.add_child(_stat("", "", _hand_chip(hand)))
	col.add_child(stats)

	col.add_child(_rule())
	col.add_child(_style_row(w, id, meta, hue))
	for s in Verbose.sections(self, w, id, meta, Color.from_hsv(hue.h, 0.5, 0.88)):
		col.add_child(_verbose_part(s))
	return col


func _verbose_part(n: Control) -> Control:
	_verbose_only.append(n)
	return n


func _compact_part(n: Control) -> Control:
	_compact_only.append(n)
	return n


## On the left the fighting style, yusho and kachi-koshi badges, and under them
## the kimarite they win and lose by most; on the right, in a basho replay, the
## record going into the bout, over the career record.
func _style_row(w: Dictionary, id: String, meta: Dictionary, hue: Color) -> Control:
	var row := HBoxContainer.new()
	row.name = "style"
	row.add_theme_constant_override("separation", 4)
	row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var left := VBoxContainer.new()
	left.add_theme_constant_override("separation", 8)
	left.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	left.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var top := HBoxContainer.new()
	top.add_theme_constant_override("separation", 6)
	top.mouse_filter = Control.MOUSE_FILTER_IGNORE
	left.add_child(top)
	var pills := HFlowContainer.new()
	pills.add_theme_constant_override("h_separation", 5)
	pills.add_theme_constant_override("v_separation", 5)
	pills.mouse_filter = Control.MOUSE_FILTER_IGNORE
	pills.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	top.add_child(_captioned("STYLE", pills))
	var c := Roster.record(w)
	var badge_hue := Color.from_hsv(hue.h, 0.5, 0.88)
	top.add_child(_captioned("YUSHO", _badge(TROPHY_ICON, TROPHY_DIGIT_AT, c["yusho"], badge_hue,
		"%d yusho (tournament wins)" % c["yusho"]), true))
	top.add_child(_captioned("KACHI-KOSHI", _badge(RIBBON_ICON, RIBBON_DIGIT_AT, c["kachi_koshi"], badge_hue,
		"%d winning records (%d+ wins in a basho)" % [c["kachi_koshi"], Roster.KACHI_KOSHI]), true))
	# compact: the one kimarite won and lost by most; verbose: the top three of each
	for n in [1, VERBOSE_KIMARITE]:
		var kw := HBoxContainer.new()
		kw.add_theme_constant_override("separation", 10)
		kw.mouse_filter = Control.MOUSE_FILTER_IGNORE
		kw.add_child(_captioned("STRENGTH" if n == 1 else "STRENGTHS", _kimarite_list(Roster.top_kimarite(w, n), "Wins by")))
		kw.add_child(_captioned("WEAKNESS" if n == 1 else "WEAKNESSES", _kimarite_list(Roster.top_kimarite(w, n, true), "Loses to")))
		left.add_child(_compact_part(kw) if n == 1 else _verbose_part(kw))
	var kd := Roster.kimarite_data()
	var styles := {}
	for st in kd.get("styles", []):
		styles[st["id"]] = st
	# one pill: STRIKER outranks the rest; two close styles are MIXED
	var mine := Roster.fighting_style(w, kd)
	if id in Roster.strikers():
		pills.add_child(_tip(_pill("STRIKER", Style.INK, Style.PAPER, 12),
			"In the top %d%% of the roster for smacking force landed per bout" % roundi(Roster.STRIKER_SHARE * 100)))
	elif mine.size() > 1:
		var names := []
		for sid in mine:
			names.append(str(styles.get(sid, {}).get("name", sid)).to_lower())
		pills.add_child(_tip(_pill("MIXED", MIXED_HUE, Style.INK, 12), "Wins about as often as a %s" % " and as a ".join(names)))
	elif mine.size() == 1:
		var st: Dictionary = styles.get(mine[0], {})
		pills.add_child(_tip(_pill(str(st.get("name", mine[0])).to_upper(), STYLE_HUES.get(mine[0], Style.GRAY_2), Style.INK, 12),
			str(st.get("description", ""))))
	else:
		pills.add_child(_tip(_pill("UNPROVEN", Style.GRAY_1, Style.INK_SOFT, 12),
			"Fewer than %d wins by a technique so far" % Roster.STYLE_MIN_WINS))
	row.add_child(left)

	# the basho record going into this bout (basho replays), over the career record
	var right := VBoxContainer.new()     # everything centred on one another
	right.add_theme_constant_override("separation", 0)
	right.mouse_filter = Control.MOUSE_FILTER_PASS
	var side := ""
	for s in ["east", "west"]:
		if str(meta.get(s, "")) == id and id != "":
			side = s
	var recs = meta.get("records", {})
	var career_tip := "Career: %d basho · %d yusho" % [c["basho"], c["yusho"]]
	if side != "" and recs is Dictionary and recs.get(side) is Array and recs[side].size() == 3:
		var day := int(meta.get("day", 0))
		var bout := str(meta.get("bout", ""))
		right.add_child(_caption("PLAYOFF" if bout.begins_with("playoff") else ("DAY %d" % day if day > 0 else "BASHO")))
		var r: Array = recs[side]
		var rec := BashoRecord.new()
		rec.wins = int(r[0])
		rec.losses = int(r[1])
		rec.draws = int(r[2])
		rec.size_flags_horizontal = Control.SIZE_SHRINK_CENTER
		right.add_child(rec)
		right.tooltip_text = "%d–%d%s going into this bout\n%s" % [r[0], r[1], ("–%d" % r[2]) if int(r[2]) > 0 else "", career_tip]
	else:
		right.add_child(_caption("CAREER"))
		right.tooltip_text = career_tip
	if c["wins"] + c["losses"] + c["draws"] > 0:
		right.add_child(_career_digits(c))
	else:
		var debut := _pill("DEBUT", Style.MINT, Style.INK, 12)
		debut.size_flags_horizontal = Control.SIZE_SHRINK_CENTER
		right.add_child(debut)
	row.add_child(right)
	return row


## `content` under a small grey `title`, centred under it if `centred`.
func _captioned(title: String, content: Control, centred := false) -> VBoxContainer:
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 3)
	v.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var l := Style.label(title, 10, Style.GRAY_3, 800)
	if centred:
		l.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
		content.size_flags_horizontal = Control.SIZE_SHRINK_CENTER
	v.add_child(l)
	v.add_child(content)
	return v


## An icon badge: grey with no number at 0, else in `c` with `count` on it at
## `digit_at` (a share of the icon's size).
func _badge(icon_path: String, digit_at: Vector2, count: int, c: Color, tip: String) -> Control:
	var b := Badge.new()
	b.texture = _silhouette(icon_path)
	b.count = count
	b.colour = c if count > 0 else Style.GRAY_2
	b.digit_at = digit_at
	b.custom_minimum_size = Vector2.ONE * BADGE
	b.mouse_filter = Control.MOUSE_FILTER_PASS
	b.tooltip_text = tip
	return b


## Kimarite `top` ([[id, count]], Roster.top_kimarite) as pills one under
## another; "—" if none.
func _kimarite_list(top: Array, tip: String) -> Control:
	if top.is_empty():
		return _pill("—", Style.GRAY_1, Style.INK_SOFT, 12)
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 4)
	v.mouse_filter = Control.MOUSE_FILTER_IGNORE
	for e in top:
		v.add_child(_kimarite_chip(e, tip))
	return v


## Kimarite `e` ([id, count]) as a pill in its style's colour with the count
## after it in white.
func _kimarite_chip(e: Array, tip: String) -> Control:
	var kid: String = e[0]
	var k := {}
	for entry in Roster.kimarite_data().get("kimarite", []):
		if entry["id"] == kid:
			k = entry
	var chip := PanelContainer.new()
	chip.add_theme_stylebox_override("panel", Style.box(STYLE_HUES.get(str(k.get("style", "")), Style.GRAY_2), 99, Vector2(9, 3)))
	chip.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	chip.mouse_filter = Control.MOUSE_FILTER_PASS
	chip.tooltip_text = "%s %s %d× · %s (%s)" % [tip, kid, e[1], str(k.get("english", kid)), str(k.get("kanji", ""))] 		if not k.is_empty() else "%s %s %d×" % [tip, kid, e[1]]
	var h := HBoxContainer.new()
	h.add_theme_constant_override("separation", 5)
	h.mouse_filter = Control.MOUSE_FILTER_IGNORE
	h.add_child(Style.label(kid.capitalize(), 12, Style.INK, 800))
	h.add_child(Style.label(str(e[1]), 12, Color.WHITE, 900))
	chip.add_child(h)
	return chip


func _caption(text: String) -> Label:
	var l := Style.label(text, 11, Style.GRAY_3, 800)
	l.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	return l


## Career W – L (– D) as bold digits in the record letters' colours, deepened.
func _career_digits(c: Dictionary) -> Control:
	var h := HBoxContainer.new()
	h.add_theme_constant_override("separation", 3)
	h.size_flags_horizontal = Control.SIZE_SHRINK_CENTER
	h.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var vals := [c["wins"], c["losses"]] + ([c["draws"]] if c["draws"] > 0 else [])
	for i in vals.size():
		if i > 0:
			h.add_child(Style.label("–", 14, Style.GRAY_3, 800))
		h.add_child(Style.label(str(vals[i]), 15, RESULT_HUES[i].darkened(0.3), 900))
	return h


## A light shade of the stable's colour as a disc, its icon (assets/stables)
## on it in the stable name's ink.
func _stable_dot(stable_id: String, c: Color) -> Control:
	var dot := Panel.new()
	dot.add_theme_stylebox_override("panel", Style.box(c.lerp(Color.WHITE, STABLE_DOT_WHITE), 99, Vector2.ZERO))
	dot.custom_minimum_size = Vector2(STABLE_DOT, STABLE_DOT)
	dot.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	dot.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var tex: Texture2D = BanzukeInk.stable_icon(stable_id) if stable_id != "" else null
	if tex:
		var icon := TextureRect.new()
		icon.texture = tex
		icon.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
		icon.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
		var inset := STABLE_DOT * 0.18
		icon.position = Vector2(inset, inset)
		icon.size = Vector2.ONE * (STABLE_DOT - 2 * inset)
		icon.modulate = Style.INK_SOFT
		icon.mouse_filter = Control.MOUSE_FILTER_IGNORE
		dot.add_child(icon)
	return dot


## A chip with "Right" / "Left" and a hand on that side of it (HOLD_ICON,
## mirrored for left, on a blue chip); its tooltip is the handedness tag's.
func _hand_chip(hand: String) -> Control:
	var chip := TagChip.new()
	chip.tag = Roster.load_entry("tags", "handedness")
	chip.tooltip_text = hand.capitalize() + "-handed"
	chip.mouse_filter = Control.MOUSE_FILTER_PASS
	chip.mouse_default_cursor_shape = Control.CURSOR_HELP
	chip.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	chip.add_theme_stylebox_override("panel", Style.box(LEFT_HAND_BG if hand == "left" else RIGHT_HAND_BG, 99, Vector2(10, 4)))
	var h := HBoxContainer.new()
	h.add_theme_constant_override("separation", 4)
	h.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var icon := TextureRect.new()
	icon.texture = _silhouette(HOLD_ICON, hand == "left")
	icon.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	icon.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	icon.custom_minimum_size = Vector2.ONE * (SIZE_TAG_FONT + 2)
	icon.modulate = Style.INK
	icon.mouse_filter = Control.MOUSE_FILTER_IGNORE
	h.add_child(Style.label(hand.capitalize(), SIZE_TAG_FONT, Style.INK, 800))
	h.add_child(icon)
	if hand == "left":
		h.move_child(icon, 0)
	chip.add_child(h)
	return chip


## An icon from the repo (`rel_path`) as a white silhouette (its alpha), so
## `modulate` colours it; mirrored if `flip`. Cached.
static func _silhouette(rel_path: String, flip := false) -> Texture2D:
	var key := rel_path + ("|flip" if flip else "")
	if _icons.has(key):
		return _icons[key]
	var path := ProjectSettings.globalize_path("res://").path_join("..").simplify_path().path_join(rel_path)
	var tex: Texture2D = null
	if FileAccess.file_exists(path):
		var img := Image.load_from_file(path)
		img.convert(Image.FORMAT_RGBA8)
		var data := img.get_data()
		for i in range(0, data.size(), 4):
			data[i] = 255
			data[i + 1] = 255
			data[i + 2] = 255
		img.set_data(img.get_width(), img.get_height(), false, Image.FORMAT_RGBA8, data)
		if flip:
			img.flip_x()
		img.generate_mipmaps()
		tex = ImageTexture.create_from_image(img)
	_icons[key] = tex
	return tex


func _tip(c: Control, text: String) -> Control:
	c.mouse_filter = Control.MOUSE_FILTER_PASS
	c.tooltip_text = text
	return c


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


## Self-play's generation pill (replay meta "gen", sumo/generations.py): the
## champion in butter, the challenger / learner in sky, the rest grey.
func _gen_pill(g: Dictionary) -> Control:
	var role := str(g.get("role", ""))
	var n = g.get("gen")
	var gen := "GEN %d" % int(n) if n != null else "GEN ?"
	match role:
		"champion":
			return _tip(_pill(gen + " · CHAMPION", Style.BUTTER, Style.INK, 11),
				"The reigning champion: generation %s, the one to beat" % _num(n))
		"former champion":
			return _tip(_pill(gen + " · FORMER", Style.GRAY_2, Style.INK_SOFT, 11),
				"An older champion (generation %s): a new one mustn't lose to its predecessors" % _num(n))
		"challenger":
			return _tip(_pill(gen + " · CHALLENGER", Style.SKY, Style.INK, 11),
				"The learner, crowned generation %s if it beats the champion" % _num(n))
		"learner":
			return _tip(_pill(gen + " · TRAINING", Style.SKY, Style.INK, 11),
				"The learner, training to become generation %s" % _num(n))
		"pool":
			var steps = g.get("steps")
			var txt := "POOL · %dM" % roundi(float(steps) / 1e6) if steps != null else "POOL"
			return _tip(_pill(txt, Style.GRAY_2, Style.INK_SOFT, 11),
				"A past self from the training pool%s" % ((", saved at %.1fM steps" % (float(steps) / 1e6)) if steps != null else ""))
	return _pill(gen, Style.GRAY_2, Style.INK_SOFT, 11)


func _pill(text: String, bg: Color, fg: Color, font_size := 12) -> PanelContainer:
	var p := PanelContainer.new()
	p.add_theme_stylebox_override("panel", Style.box(bg, 99, Vector2(9, 3)))
	p.mouse_filter = Control.MOUSE_FILTER_IGNORE
	p.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	p.add_child(Style.label(text, font_size, fg, 800))
	return p


## A tag chip with its number (and unit) under it, small and soft; with no
## value, the chip alone.
func _stat(value: String, unit: String, chip: Control) -> VBoxContainer:
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 3)
	v.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	v.mouse_filter = Control.MOUSE_FILTER_IGNORE
	v.add_child(chip)
	if value != "":
		var line := HBoxContainer.new()
		line.add_theme_constant_override("separation", 2)
		line.mouse_filter = Control.MOUSE_FILTER_IGNORE
		var num := Style.label(value, 17, Style.INK_SOFT, 800)
		var nudge := Control.new()      # in a little, under the chip's rounded end
		nudge.custom_minimum_size.x = 4
		line.add_child(nudge)
		line.add_child(num)
		if unit != "":
			var u := Style.label(unit, 11, Style.GRAY_3, 700)
			u.size_flags_vertical = Control.SIZE_SHRINK_END
			u.custom_minimum_size.y = 20
			line.add_child(u)
		v.add_child(line)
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


## An icon in one colour with a number on it (none at 0); see _badge.
class Badge extends Control:
	const CAP_HEIGHT := 0.7
	var texture: Texture2D
	var count := 0
	var colour := Color.WHITE
	var digit_at := Vector2(0.5, 0.5)

	func _draw() -> void:
		if texture:
			draw_texture_rect(texture, Rect2(Vector2.ZERO, size), false, colour)
		if count <= 0:
			return
		var f := Style.font(900)
		var fs := int(size.y * BADGE_DIGIT)
		var text := str(count)
		var ts := f.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, fs)
		# digits stand CAP_HEIGHT of the font size above the baseline
		var at := size * digit_at + Vector2(-ts.x / 2, fs * CAP_HEIGHT / 2)
		draw_string_outline(f, at, text, HORIZONTAL_ALIGNMENT_LEFT, -1, fs, 4, Style.PAPER)
		draw_string(f, at, text, HORIZONTAL_ALIGNMENT_LEFT, -1, fs, Style.INK)


## A basho record as big pale W / L (/ D) letters, each with its count in bold
## ink over it, nudged down and right.
class BashoRecord extends Control:
	const LETTER := 30
	const DIGIT := 20
	const NUDGE := Vector2(10, 6)
	const GAP := 3.0
	var wins := 0
	var losses := 0
	var draws := 0

	func _entries() -> Array:
		var e := [["W", wins, RESULT_HUES[0].darkened(0.12)], ["L", losses, RESULT_HUES[1]]]
		if draws > 0:
			e.append(["D", draws, RESULT_HUES[2]])
		return e

	func _ready() -> void:
		mouse_filter = Control.MOUSE_FILTER_IGNORE
		var big := Style.font(900)
		var small := Style.font(900)
		var w := 0.0
		for e in _entries():
			var lw := big.get_string_size(e[0], HORIZONTAL_ALIGNMENT_LEFT, -1, LETTER).x
			var dw := small.get_string_size(str(e[1]), HORIZONTAL_ALIGNMENT_LEFT, -1, DIGIT).x
			w += maxf(lw, NUDGE.x + dw) + GAP
		custom_minimum_size = Vector2(w - GAP, big.get_height(LETTER) * 0.8 + NUDGE.y * 0.5)

	func _draw() -> void:
		var big := Style.font(900)
		var small := Style.font(900)
		var x := 0.0
		var base := big.get_ascent(LETTER) * 0.85
		for e in _entries():
			var lw := big.get_string_size(e[0], HORIZONTAL_ALIGNMENT_LEFT, -1, LETTER).x
			var digits := str(e[1])
			var dw := small.get_string_size(digits, HORIZONTAL_ALIGNMENT_LEFT, -1, DIGIT).x
			draw_string(big, Vector2(x, base), e[0], HORIZONTAL_ALIGNMENT_LEFT, -1, LETTER, e[2])
			var at := Vector2(x + NUDGE.x, base + NUDGE.y * 0.5)
			draw_string_outline(small, at, digits, HORIZONTAL_ALIGNMENT_LEFT, -1, DIGIT, 5, Style.PAPER)
			draw_string(small, at, digits, HORIZONTAL_ALIGNMENT_LEFT, -1, DIGIT, Style.INK)
			x += maxf(lw, NUDGE.x + dw) + GAP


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
