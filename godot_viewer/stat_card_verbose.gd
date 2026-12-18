extends RefCounted
## The verbose stat card's extra sections (stat_card.gd builds them once, and
## shows them only while the card is verbose):
##   * under the stable: the shikona in kanji, the stablemaster and their hall
##   * RANK HISTORY: the rank each basho as a line (higher is up), the highest
##     reached marked, and the current rank as an open dot
##   * BY THE NUMBERS: per-bout averages (smack landed / taken, strikes, bout
##     length), each a bar filled to where it stands in the roster
##   * HEAD-TO-HEAD: against this bout's opponent, over every basho result file
##   * INJURIES: the latest few, those still wrapped marked
## The top-3 kimarite lists that replace the compact STRENGTH / WEAKNESS are
## built by stat_card.gd's style row.

const Style = preload("res://style.gd")
const Roster = preload("res://roster_data.gd")
const CanonTime = preload("res://canon_time.gd")
const Ledger = preload("res://canon_ledger.gd")
const KANJI_FONT := preload("res://fonts/YujiSyuku-Regular.ttf")

const INJURIES_SHOWN := 3
const BAR_LABEL_W := 92.0
const BAR_VALUE_W := 64.0


## The line under the stable: kanji shikona, stablemaster and hall.
static func stable_line(w: Dictionary, stable: Dictionary) -> Control:
	var h := HBoxContainer.new()
	h.add_theme_constant_override("separation", 7)
	h.mouse_filter = Control.MOUSE_FILTER_PASS
	var kanji := str(w.get("shikona_kanji", ""))
	if kanji != "":
		var k := Style.label(kanji, 18, Style.INK, 400)
		k.add_theme_font_override("font", KANJI_FONT)
		h.add_child(k)
	var master := str(Roster.stablemaster(str(stable.get("id", ""))).get("shikona", ""))
	if master != "":
		var m := Style.label("Master " + master, 12, Style.INK_SOFT, 700)
		m.size_flags_vertical = Control.SIZE_SHRINK_CENTER
		h.add_child(m)
	if stable.has("arena"):
		h.tooltip_text = "%s train at %s (%s)" % [str(stable.get("name", "")), str(stable["arena"]), str(stable.get("arena_kanji", ""))]
	return h


## Every verbose section after the style row, each led by a rule.
static func sections(card, w: Dictionary, id: String, meta: Dictionary, hue: Color) -> Array:
	var out := []
	for s in [_rank_history(w, hue), _numbers(w, id, hue), _head_to_head(card, id, meta), _injuries(card, id, meta)]:
		if s != null:
			out.append(card._rule())
			out.append(s)
	return out


static func _section(title: String, right_text := "") -> VBoxContainer:
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 5)
	v.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var head := HBoxContainer.new()
	head.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var t := Style.label(title, 10, Style.GRAY_3, 800)
	t.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	head.add_child(t)
	if right_text != "":
		head.add_child(Style.label(right_text, 11, Style.INK_SOFT, 800))
	v.add_child(head)
	return v


static func _muted(text: String) -> Label:
	return Style.label(text, 12, Style.GRAY_3, 700)


# ------------------------------------------------------------------ rank history
static func _rank_history(w: Dictionary, hue: Color) -> Control:
	var ranks := []
	for h in w.get("history", []):
		ranks.append(str(h.get("rank", "")))
	var best := ""
	for r in ranks + [str(w.get("rank", ""))]:     # the rank they hold now counts too
		if best == "" or (Roster.rank_ordinal(r) >= 0 and Roster.rank_ordinal(r) < Roster.rank_ordinal(best)):
			best = r
	var v := _section("RANK HISTORY", ("Highest: " + Roster.rank_name(best).replace(" · ", " ")) if best != "" else "")
	if ranks.is_empty():
		v.add_child(_muted("No basho yet"))
		return v
	var line := RankLine.new()
	line.ranks = ranks
	line.now = str(w.get("rank", ""))
	line.colour = hue
	line.custom_minimum_size = Vector2(0, 46)
	line.mouse_filter = Control.MOUSE_FILTER_PASS
	line.tooltip_text = "Basho %d–%d: %s" % [w["history"][0].get("basho", 1), w["history"][-1].get("basho", ranks.size()),
		", ".join(ranks)]
	v.add_child(line)
	return v


## The rank each basho as a line, top of the banzuke up; the highest reached
## is a filled dot, the current rank (next basho) an open one.
class RankLine extends Control:
	var ranks: Array = []
	var now := ""
	var colour := Style.INK

	func _draw() -> void:
		var vals := []
		for r in ranks:
			vals.append(Roster.rank_ordinal(r))
		var tail := Roster.rank_ordinal(now)
		var all := vals + ([tail] if tail >= 0 else [])
		var lo: float = all.min()
		var hi: float = all.max()
		if hi - lo < 4.0:
			var mid := (hi + lo) / 2.0
			lo = mid - 2.0
			hi = mid + 2.0
		var pad := Vector2(6, 6)
		var n := all.size()
		var pt := func(i: int, v: float) -> Vector2:
			var x := pad.x + (size.x - 2 * pad.x) * (float(i) / maxf(1.0, n - 1))
			return Vector2(x, pad.y + (size.y - 2 * pad.y) * (v - lo) / (hi - lo))
		# guide: a faint baseline per tier boundary in view
		for b in Roster.RANK_BASE.values():
			if b > lo and b < hi:
				var y: float = pt.call(0, b).y
				draw_line(Vector2(0, y), Vector2(size.x, y), Style.GRAY_1, 1.0)
		var pts := PackedVector2Array()
		for i in vals.size():
			pts.append(pt.call(i, vals[i]))
		var ink := colour.darkened(0.25)
		if tail >= 0 and pts.size():
			draw_dashed_line(pts[-1], pt.call(n - 1, tail), ink, 2.0, 4.0, true, true)
		if pts.size() > 1:
			draw_polyline(pts, ink, 2.5, true)
		var best: float = vals.min()
		var marked := false
		for i in pts.size():
			var is_best: bool = vals[i] == best and not marked
			marked = marked or is_best
			draw_circle(pts[i], 4.5 if is_best else 3.0, Style.INK if is_best else ink)
		if tail >= 0:
			var p: Vector2 = pt.call(n - 1, tail)
			draw_circle(p, 4.0, Style.PAPER)
			draw_arc(p, 4.0, 0, TAU, 16, ink, 2.0, true)



# ------------------------------------------------------------------ by the numbers
static func _numbers(w: Dictionary, id: String, hue: Color) -> Control:
	var v := _section("BY THE NUMBERS", "per bout")
	if Roster.career(w)["tallied"] == 0:
		v.add_child(_muted("No bouts on record yet"))
		return v
	var roster := Roster.all_wrestlers()
	var per := func(key: String) -> Callable:
		return func(x: Dictionary) -> float:
			var c := Roster.career(x)
			return float(c[key]) / c["tallied"] if c["tallied"] > 0 else NAN
	var rows := [
		["Smack landed", per.call("smack_dealt"), func(x): return "%.1f kN" % (x / 1000.0), "hits harder than"],
		["Smack taken", per.call("smack_taken"), func(x): return "%.1f kN" % (x / 1000.0), "takes more than"],
		["Strikes", per.call("strikes"), func(x): return "%.1f" % x, "strikes more than"],
		["Bout length", per.call("seconds"), func(x): return "%.1f s" % x, "fights longer than"],
	]
	for r in rows:
		var rk := Roster.roster_rank(roster, id, r[1])
		v.add_child(_bar(r[0], r[2].call(rk["value"]), rk["share"], hue,
			"%s %d%% of the %d wrestlers on record" % [r[3].capitalize(), roundi(rk["share"] * 100), rk["n"] - 1] if rk["n"] > 1
			else "The only wrestler on record so far"))
	return v


static func _bar(label: String, value: String, share: float, c: Color, tip: String) -> Control:
	var h := HBoxContainer.new()
	h.add_theme_constant_override("separation", 8)
	h.mouse_filter = Control.MOUSE_FILTER_PASS
	h.tooltip_text = tip
	var l := Style.label(label, 12, Style.INK_SOFT, 700)
	l.custom_minimum_size.x = BAR_LABEL_W
	h.add_child(l)
	var bar := Bar.new()
	bar.share = share
	bar.colour = c
	bar.custom_minimum_size = Vector2(0, 16)
	bar.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	h.add_child(bar)
	var val := Style.label(value, 12, Style.INK, 800)
	val.custom_minimum_size.x = BAR_VALUE_W
	val.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	h.add_child(val)
	return h


## A rounded track filled to `share` of its width.
class Bar extends Control:
	var share := 0.0
	var colour := Style.INK

	func _draw() -> void:
		var hgt := 8.0
		var r := Rect2(0, (size.y - hgt) / 2, size.x, hgt)
		var sb := StyleBoxFlat.new()
		sb.set_corner_radius_all(4)
		sb.bg_color = Style.GRAY_1
		draw_style_box(sb, r)
		var fill := maxf(hgt, r.size.x * clampf(share, 0.0, 1.0))
		sb.bg_color = colour
		draw_style_box(sb, Rect2(r.position, Vector2(fill, hgt)))


# ------------------------------------------------------------------ head-to-head
static func _head_to_head(card, id: String, meta: Dictionary) -> Control:
	var opp := ""
	if str(meta.get("east", "")) == id:
		opp = str(meta.get("west", ""))
	elif str(meta.get("west", "")) == id:
		opp = str(meta.get("east", ""))
	if id == "" or opp == "":
		return null
	var ow := Roster.load_entry("wrestlers", opp)
	var v := _section("HEAD-TO-HEAD")
	var h := HBoxContainer.new()
	h.add_theme_constant_override("separation", 6)
	h.mouse_filter = Control.MOUSE_FILTER_PASS
	h.add_child(Style.label("vs " + str(ow.get("shikona", opp.capitalize())), 13, Style.INK, 800))
	var spacer := Control.new()
	spacer.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	h.add_child(spacer)
	var hh := Roster.head_to_head(id, opp)
	var met: int = hh["wins"] + hh["losses"] + hh["draws"]
	if met == 0:
		h.add_child(_muted("First meeting"))
	else:
		h.add_child(card._career_digits(hh))
		var last: Dictionary = hh["last"]
		var how := ""
		if last.get("winner") == null:
			how = "drew"
		else:
			how = ("won" if last["winner"] == id else "lost") + (" by " + str(last["kimarite"]) if last.get("kimarite") else "")
		h.tooltip_text = "Last met basho %d, day %d: %s" % [last["basho"], last["day"], how]
	v.add_child(h)
	return v


# ------------------------------------------------------------------ injuries
static func _injuries(card, id: String, meta: Dictionary) -> Control:
	# the "wrap" conditions (joint injuries) the wrestler had up to the replay's
	# moment, derived from their bouts' measurements (canon_ledger.gd)
	var led = Ledger.shared()
	var now: Vector2 = led.at_meta(meta)
	var inj: Array = led.history_at(id, now).filter(func(o): return str(o["look"]) == "wrap")
	var v := _section("INJURIES")
	if inj.is_empty():
		v.add_child(_muted("None on record"))
		return v
	var flow := HFlowContainer.new()
	flow.add_theme_constant_override("h_separation", 5)
	flow.add_theme_constant_override("v_separation", 5)
	flow.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var latest := inj.duplicate()
	latest.reverse()
	for o in latest.slice(0, INJURIES_SHOWN):
		var severe: bool = str(o.get("severity", "")) == "severe"
		var wrapped: bool = now.x < float(o["end"])
		var p: Control = card._pill(Roster.area_name(str(o["group"])) + (" · wrapped" if wrapped else ""),
			Style.CORAL if severe else Style.PEACH, Style.INK, 12)
		card._tip(p, "%s %s, %s (%.0f J), healed %s" % ["Severe" if severe else "Minor",
			str(o["condition"]).replace("_", " "), CanonTime.pretty(int(o["t"].x)), float(o["x"]),
			CanonTime.pretty(int(ceil(float(o["end"]))))])
		flow.add_child(p)
	if inj.size() > INJURIES_SHOWN:
		flow.add_child(_muted("+%d more" % (inj.size() - INJURIES_SHOWN)))
	v.add_child(flow)
	return v
