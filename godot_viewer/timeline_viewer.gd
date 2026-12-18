extends Control
## The canon timeline (canon_timeline.gd lays it out from the ledger and the
## calendar on load; nothing is stored, so calendar edits show on the next start):
## time runs left to right by month, the months along the bottom with each
## basho's days banded and its host's icon, and lines like a subway map's across
## the middle, each held level in its slot and swapping slots in a short S-bend
## when a new banzuke takes effect (the one rising drawn over the one falling).
##
##   stables    seven thick lines in the stables' subway colours (the map's), slotted by their
##              standing (the mean banzuke place of their members, best on top)
##   wrestlers  one thin line per wrestler in their colour, slotted by banzuke
##              place (42 slots); a line starts when they join the banzuke and
##              ends when they leave it (retire, die, or drop off)
##   top        the top of the banzuke: every sanyaku (yokozuna, ozeki, sekiwake,
##              komusubi), made up with the upper maegashira to TOP_MIN (--top=N
##              another count); lines rise in from below and drop out, fading
##
## Bubbles on the lines are events (births, debuts, hosts, yusho, promotions,
## kinboshi, injuries, retirements, calendar notes); bubbles too close to tell
## apart merge with a count. Hover a bubble or a line for what it is.
##
## The present: everything is drawn up to `today` (the calendar's "today", else
## just after the latest basho; `--today=Y-MM-DD` another), lines still running
## then fading out after it; nothing dated after it shows (no later banzuke,
## event or retirement) unless `--future`, which draws on past today, today
## marked by a line.
##
## Portraits (timeline_panel.gd; --portraits=0 leaves them out): the hovered line's
## ukiyo-e portrait uncurls left of the scroll over its stat card (a stable: its
## stablemaster over the stable's card, stable_card.gd). A click pins a line (lit
## and shown whatever is hovered); a click on it or off the lines lets go.
##
##   godot --path godot_viewer res://timeline.tscn -- [--view=stables|wrestlers|top] [--top=N]
##       [--today=Y-MM-DD] [--future] [--demo[=SEED]] [--basho=N] [--at=Y-MM-DD] [--portraits=0]
##       [--months=M] [--size=WxH] [--shot=F:\abs\out.png [--hover=X,Y[;X,Y...] [--hover-wait=S]]]
##
## --demo: a made-up canon (canon_timeline_demo.gd) for while the real one has no
## basho; --basho=N its basho count (12). --at centres that day; --months the
## months on screen (15). Wheel / shift-wheel / drag / arrows scroll, ctrl+wheel
## or + - zoom, Home back to today, Tab or V switches the view, F toggles the future.

signal lit_changed(view: String, key: String)    # the line the fade follows ("" none): portraits

const Style = preload("res://style.gd")
const CanonTime = preload("res://canon_time.gd")
const Timeline = preload("res://canon_timeline.gd")
const Demo = preload("res://canon_timeline_demo.gd")
const Roster = preload("res://roster_data.gd")
const BanzukeInk = preload("res://banzuke_ink.gd")

const VIEWS := ["stables", "wrestlers", "top"]
const TOP_MIN := 10           # the top view shows every sanyaku, made up with maegashira to at least this many
const HEADER := 70.0          # px over the lines
const AXIS := 96.0            # px under them: months, years, basho
const GUTTER := 210.0         # px on the left for the lines' names
const BEND_WRESTLERS := 9.0   # days either side of a banzuke a wrestler line's S-bend runs (thin lines: short)
const BEND_KEEP := 0.8        # a stable band keeps at least this share of its height through a swap, room allowing
const BEND_LEVEL := 4.0       # days a stable band stays level at least between one banzuke's swap and the next's
const BEND_MIN := 2.0         # days, the shortest a stable swap's half runs
const FADE_DAYS := 45.0       # lines running at today fade out over this many days after it
const DAYS_PER_MONTH := 30.4375
const BUBBLE_RIM := 2.0       # px white rim of a bubble on an unoutlined line (an outlined line's: CASING)
const BUBBLE_DARK := 0.4      # a bubble's fill: its line's colour darkened this much
const CASING := 3.0           # px of white outline either side of a line, when it has one
const CASED_PITCH := 40.0     # px slot pitch from which lines are outlined (stables); thinner fill their slot bare
const CLICK_SLOP := 4.0      # px a click may move and still pin (more: a drag)
const HOVER_STEP := 1.5      # s each --hover point is held in a still
const DIM := 0.22             # other lines' alpha while one is hovered
const FADE_SECS := 0.18       # a line's dimming / brightening eases over this long (_line_a)
const HOVER_LINGER := 0.12    # s the last hovered line keeps the others dim after the pointer leaves it,
                              # so moving from one line to the next leaves the rest dim

var tl                        # canon_timeline.gd
var view := "stables"
var ppd := 4.0                # px per day
var left_day := 0.0           # day at the gutter's right edge
var today_s := ""
var future := false
var demo := -1
var demo_basho := 12
var top_n := 0                # --top=N: the top view's places (0: _top_n's default)
var months := 15.0
var at_s := ""
var shot := ""
var hover_at := Vector2(-1, -1)
var hover_path: Array = []    # --hover=X,Y[;X,Y...]: each held HOVER_STEP s in turn before a still
var hover_click: Array = []   # ... a point written cX,Y is clicked there too
var hover_wait := -1.0        # --hover-wait=S: s after the last before the still (-1: 2.6 with portraits, else 0)
var _hover_i := -1
var _hover_t0 := 0.0
var scroll := true            # drawn on a hand scroll (unfurl.gd "scroll"); --flat: straight on screen
var portraits := true         # the portrait panel on the left (timeline_panel.gd); --portraits=0 leaves it out
var embedded := false         # the page a scroll host draws: no shot, input forwarded
var pad_px := 0.0             # px of page past each side of the window (on the rolls)
var tip_host: Control         # where the hover tip goes (the host's screen, embedded)

var _unfurl                   # the host's unfurl.gd (null: flat, the page laid straight on the host)
var _page                     # the host's embedded timeline_viewer.gd
var _panel                    # the host's timeline_panel.gd
var _panel_view := ""
var _hover_day := 0.0         # the day under the pointer (the panel's stable card is of then)
var _t := 0.0

var _icons := {}
var _bubbles := []            # this frame's: [{pos, r, events, line}]
var _hover_line := ""
var _lit := ""                # the line the fade follows: _hover_line, held HOVER_LINGER past it
var _lit_hold := 0.0
var _line_a := {}             # line key -> its eased alpha (1, or DIM while another is lit)
var _hover_bubble := -1
var _dragging := false
var _press_at := Vector2.ZERO
var _drag_px := 0.0           # how far the pointer moved since the button went down (a click: hardly)
var pinned := ""              # a line clicked: lit (fade, portrait) until clicked again
var _tip: PanelContainer
var _tip_box: VBoxContainer
var _font: Font
var _font_b: Font
var _frames := 0
var _bends := {}              # stables view: banzuke day -> its swaps' half length in days (_bend_for)
var _bends_key := ""


func _ready() -> void:
	get_tree().root.theme = Style.theme()
	set_anchors_preset(Control.PRESET_FULL_RECT)
	mouse_filter = Control.MOUSE_FILTER_STOP
	_font = Style.font(600)
	_font_b = Style.font(800)
	for arg in OS.get_cmdline_user_args():
		var kv := arg.trim_prefix("--").split("=", true, 1)
		var v: String = kv[1] if kv.size() > 1 else ""
		match kv[0]:
			"view":
				if v in VIEWS:
					view = v
			"today": today_s = v
			"future": future = v != "0"
			"demo": demo = v.to_int() if v != "" else 1
			"basho": demo_basho = maxi(1, v.to_int())
			"top": top_n = maxi(1, v.to_int())
			"at": at_s = v
			"months": months = maxf(1.0, v.to_float())
			"flat": scroll = v == "0"
			"portraits": portraits = v != "0"
			"shot": shot = v
			"hover":
				for pt in v.split(";"):
					var p := pt.trim_prefix("c").split(",")
					if p.size() == 2:
						hover_path.append(Vector2(p[0].to_float(), p[1].to_float()))
						hover_click.append(pt.begins_with("c"))
				if not hover_path.is_empty():
					hover_at = hover_path[0]
			"hover-wait": hover_wait = v.to_float()
			"size":
				var p := v.split("x")
				if p.size() == 2 and not embedded:
					get_window().size = Vector2i(p[0].to_int(), p[1].to_int())
	if embedded:
		shot = ""
	elif scroll or portraits:
		_host_scroll() if scroll else _host_flat()
		return
	_build_tip()
	_load()
	resized.connect(func(): _fit_zoom(); queue_redraw())
	_fit_zoom()
	_home()


func _load() -> void:
	var led = Demo.make(demo, demo_basho) if demo >= 0 else load("res://canon_ledger.gd").shared(true)
	tl = Timeline.new(led, today_s, future)


func _fit_zoom() -> void:
	ppd = maxf(0.05, (_win_r() - _gx()) / (months * DAYS_PER_MONTH))


## The window's right edge and the gutter's (the lines' left edge), px on the page.
func _win_r() -> float:
	return size.x - pad_px


func _gx() -> float:
	return pad_px + GUTTER


## Today two thirds across (or --at in the middle).
func _home() -> void:
	var w := _win_r() - _gx()
	if at_s != "":
		left_day = CanonTime.parse(at_s) - w * 0.5 / ppd
	else:
		left_day = tl.today - w * 0.68 / ppd
	_clamp()


func _clamp() -> void:
	var w := _win_r() - _gx()
	var lo: float = tl.first_day - 60.0
	var hi: float = tl.last_day + FADE_DAYS + 30.0 - w / ppd
	left_day = clampf(left_day, lo, maxf(lo, hi))
	queue_redraw()


# ------------------------------------------------------------------ geometry
func x_of(day: float) -> float:
	return _gx() + (day - left_day) * ppd


func day_of(x: float) -> float:
	return left_day + (x - _gx()) / ppd


func _slots() -> int:
	if view == "stables":
		return tl.stables.size()
	return _top_n() if view == "top" else maxi(1, tl.slots())


## The top view's places: --top=N, else every sanyaku (the most any banzuke has), at least TOP_MIN.
func _top_n() -> int:
	return top_n if top_n > 0 else maxi(tl.sanyaku_slots(), TOP_MIN)


func _pitch() -> float:
	return (size.y - HEADER - AXIS) / _slots()


## Lines fill their slots, stacked with no gap; thick ones get a white outline inside the slot.
func _cased() -> bool:
	return _pitch() >= CASED_PITCH


func _line_width() -> float:
	return _pitch() - 2.0 * CASING if _cased() else _pitch()


## A line's alpha at slot `s`: in the top view, below the last slot it fades out over one slot
## (the off slot, _top_n(), just under the bottom: a wrestler gone down the banzuke).
func slot_alpha(s: float) -> float:
	if view != "top":
		return 1.0
	return clampf(float(_slots()) - s, 0.0, 1.0)


func y_of_slot(s: float) -> float:
	return HEADER + (s + 0.5) * _pitch()


## The lines on show: [{key, color, track: [[day, slot]], start, end (drawn to),
## fade (fades after end), cap (round end)}].
func _lines() -> Array:
	var out := []
	var shown_end: float = tl.last_day if future else float(tl.today)
	if view == "stables":
		for st in tl.stables:
			out.append({"key": st["id"], "color": st["color"], "track": tl.stable_track(st["id"]),
				"start": tl.first_day - 60.0, "end": shown_end, "fade": true, "cap": false})
	else:
		var top := view == "top"
		for id in tl.wrestlers:
			var tr: Array = tl.top_track(id, _top_n()) if top else tl.wrestler_track(id)
			if tr.is_empty():
				continue
			var sp: Vector2 = tl.span(id)
			if sp.x > shown_end:
				continue
			var ends_here := sp.y <= shown_end
			out.append({"key": id, "color": tl.wrestlers[id]["color"], "track": tr, "start": sp.x,
				"end": sp.y if ends_here else shown_end, "fade": not ends_here, "cap": not top})
	for l in out:      # slot changes after the drawn end never show
		l["track"] = l["track"].filter(func(p): return p[0] <= l["end"])
	return out


static func _smooth(u: float) -> float:
	u = clampf(u, 0.0, 1.0)
	return u * u * (3.0 - 2.0 * u)


## Days either side of the banzuke on `day` its slot swaps run. Stable bands are drawn with a fixed
## height up and down, so a steep stretch thins them: across the curve a band keeps cos(slope) of its
## height. Smoothstep's steepest slope is 1.5x its mean, so keeping BEND_KEEP of it needs a half
## length of at least jump_px / ppd * 1.5 / (2 tan(acos(BEND_KEEP))) days (with 0.8: jump_px / ppd).
## Every band moving at one banzuke shares one length (else a slot lies empty while one has left and
## the other not yet come), the longest any of its swaps needs, at most half the room to the nearest
## banzuke less BEND_LEVEL. It follows the zoom: zoomed out, swaps run longer (up to that room).
func _bend_for(day: float) -> float:
	if not _cased():
		return BEND_WRESTLERS
	var key := "%s|%f|%f|%d" % [view, ppd, _pitch(), tl.banzukes.size()]
	if key != _bends_key:
		_bends_key = key
		_bends.clear()
		var keep_k := 1.5 / (2.0 * tan(acos(BEND_KEEP)))
		var need := {}
		for l in _lines():
			var tr: Array = l["track"]
			for i in range(1, tr.size()):
				var d := roundi(tr[i][0])
				var px := absf(tr[i][1] - tr[i - 1][1]) * _pitch()
				need[d] = maxf(need.get(d, 0.0), px / ppd * keep_k)
		var days := []
		for b in tl.banzukes:
			days.append(int(b["day"]))
		days.sort()
		for k in days.size():
			var room := INF
			if k > 0:
				room = minf(room, (days[k] - days[k - 1] - BEND_LEVEL) * 0.5)
			if k < days.size() - 1:
				room = minf(room, (days[k + 1] - days[k] - BEND_LEVEL) * 0.5)
			if need.has(days[k]):
				_bends[days[k]] = clampf(need[days[k]], BEND_MIN, maxf(room, BEND_MIN))
	return _bends.get(roundi(day), BEND_MIN)


## The slot of a track's banzuke in force at `day` (no bend): where the gutter names it.
static func slot_held(track: Array, day: float) -> int:
	var s: int = roundi(track[0][1])
	for i in range(1, track.size()):
		if day < track[i][0]:
			break
		s = roundi(track[i][1])
	return s


## The slot (fractional in a bend) of a track at `day`.
func slot_at(track: Array, day: float) -> float:
	var s: float = track[0][1]
	for i in range(1, track.size()):
		var d: float = track[i][0]
		var bd := _bend_for(d)
		if day <= d - bd:
			break
		s = lerpf(track[i - 1][1], track[i][1], _smooth((day - (d - bd)) / (2.0 * bd)))
	return s


func _alpha_at(l: Dictionary, day: float) -> float:
	if not l["fade"] or day <= l["end"]:
		return 1.0
	return clampf(1.0 - (day - l["end"]) / FADE_DAYS, 0.0, 1.0)


## A line cut into pieces, flats and bends: [{pts, cols, bend (+1 rising, -1 falling, 0 flat)}],
## only what is on screen.
func _pieces(l: Dictionary, alpha: float) -> Array:
	var tr: Array = l["track"]
	var lo := maxf(l["start"], day_of(-40.0))
	var stop: float = l["end"] + (FADE_DAYS if l["fade"] else 0.0)
	var hi := minf(stop, day_of(size.x + 40.0))
	if hi <= lo:
		return []
	var cuts := [lo]
	for i in range(1, tr.size()):
		for d in [tr[i][0] - _bend_for(tr[i][0]), tr[i][0] + _bend_for(tr[i][0])]:
			if d > lo and d < hi:
				cuts.append(d)
	if l["fade"] and l["end"] > lo and l["end"] < hi:
		cuts.append(l["end"])
	cuts.append(hi)
	cuts.sort()
	var out := []
	for k in cuts.size() - 1:
		var a: float = cuts[k]
		var b: float = cuts[k + 1]
		if b - a < 1e-3:
			continue
		var sa := slot_at(tr, a + 1e-3)
		var sb := slot_at(tr, b - 1e-3)
		var mid := slot_at(tr, (a + b) * 0.5)
		var bend := 0
		if absf(sa - sb) > 1e-3 or absf(mid - sa) > 1e-3:
			bend = 1 if sb < sa else -1
		var fading: bool = l["fade"] and a >= l["end"] - 1e-3
		var n := 40 if bend != 0 else (16 if fading else 1)
		var pts := PackedVector2Array()
		var cols := PackedColorArray()
		var seen := false
		for j in n + 1:
			var d := lerpf(a, b, float(j) / n)
			var s := slot_at(tr, d)
			pts.append(Vector2(x_of(d), y_of_slot(s)))
			var c: Color = l["color"]
			c.a = alpha * _alpha_at(l, d) * slot_alpha(s)
			seen = seen or c.a > 0.0
			cols.append(c)
		if not seen:
			continue
		out.append({"pts": pts, "cols": cols, "bend": bend})
	return out


# ------------------------------------------------------------------ drawing
func _draw() -> void:
	if tl == null or size.y < HEADER + AXIS + 20.0:      # a host (the page draws itself), or not laid out yet
		return
	draw_rect(Rect2(Vector2.ZERO, size), Style.PAPER)
	_draw_basho_bands()
	var lines := _lines()
	var pitch := _pitch()
	var cased := _cased()
	var width := _line_width()
	var flats := []
	var bends := []
	var caps := []
	for l in lines:
		var a := line_alpha(l["key"])
		for p in _pieces(l, a):
			(flats if p["bend"] == 0 else bends).append(p)
		if l["cap"]:
			caps.append([l, a])
	bends.sort_custom(func(p, q): return p["bend"] < q["bend"])      # falling under rising
	for p in flats + bends:
		if p["bend"] == 0:
			if cased:
				var white := PackedColorArray()
				for c in p["cols"]:
					white.append(Color(Color.WHITE, c.a))
				draw_polyline_colors(p["pts"], white, width + 2.0 * CASING)
			draw_polyline_colors(p["pts"], p["cols"], width)      # a fading flat: alpha graded along it
			continue
		if cased:
			_bend_band(p["pts"], p["cols"], width)
			continue
		# a thin bend runs on flat past both ends, its butt ends square to the flats it meets and 4 px
		# over them (its own colour), so the ends' antialiasing leaves no seam
		_bend_line(p["pts"], p["cols"], width, 4.0)
	for ca in caps:      # round ends where a wrestler joins and leaves
		var l: Dictionary = ca[0]
		var c: Color = l["color"]
		c.a = ca[1]
		for d in [l["start"]] + ([l["end"]] if not l["fade"] else []):
			var p := Vector2(x_of(d), y_of_slot(slot_at(l["track"], d)))
			if p.x > -width and p.x < size.x + width:
				draw_circle(p, width * 0.5, c)
	_draw_today()
	_draw_bubbles(lines)
	_draw_gutter(lines)
	_draw_axis()
	_draw_header()
	_draw_today_label()


## An outlined bend as a band of the slot's height measured up and down (as an alluvial chart's),
## not across the curve: a thick polyline folds back on the inside of a tight bend, its rim showing
## inside the line and the lines under it through the gaps. The band ends square on its flats; its
## rim is a white line along each edge, CASING across the curve, so steep stretches keep a full rim.
func _bend_band(pts: PackedVector2Array, cols: PackedColorArray, width: float) -> void:
	var half := width * 0.5 + CASING
	var poly := PackedVector2Array()
	var pc := PackedColorArray()
	for k in pts.size():
		poly.append(pts[k] - Vector2(0, half))
		pc.append(cols[k])
	for k in range(pts.size() - 1, -1, -1):
		poly.append(pts[k] + Vector2(0, half))
		pc.append(cols[k])
	draw_polygon(poly, pc)
	var white := PackedColorArray()
	for c in cols:
		white.append(Color(Color.WHITE, c.a))
	for sgn in [-1.0, 1.0]:
		var edge := PackedVector2Array()
		for q in pts:
			edge.append(q + Vector2(0, sgn * (half - CASING * 0.5)))
		draw_polyline_colors(edge, white, CASING, true)


func _bend_line(pts: PackedVector2Array, cols: PackedColorArray, w: float, lead: float) -> void:
	var q := pts.duplicate()
	var c := cols.duplicate()
	q.insert(0, q[0] - Vector2(lead, 0))
	c.insert(0, c[0])
	q.append(q[q.size() - 1] + Vector2(lead, 0))
	c.append(c[c.size() - 1])
	draw_polyline_colors(q, c, w, true)


func _draw_today_label() -> void:
	var x := x_of(tl.today)
	if x < _gx() or x > _win_r():
		return
	var t := "today, " + CanonTime.pretty(tl.today)
	var tw := _font_b.get_string_size(t, HORIZONTAL_ALIGNMENT_LEFT, -1, 14).x
	var tx := x + 6.0 if x + 6.0 + tw < _win_r() - 8.0 else x - 6.0 - tw
	draw_string(_font_b, Vector2(tx, HEADER - 16.0), t, HORIZONTAL_ALIGNMENT_LEFT, -1, 14, Style.CORAL)


func _draw_basho_bands() -> void:
	var top := HEADER - 8.0
	var bottom := size.y - AXIS
	for z in tl.banzukes:
		var b: int = z["basho"]
		var a := x_of(tl.cal.basho_start(b))
		var c := x_of(tl.cal.day_of(b, CanonTime.BASHO_DAYS) + 1)
		if c < 0.0 or a > size.x:
			continue
		draw_rect(Rect2(a, top, c - a, bottom - top), Color(Style.GRAY_1, 0.9))


func _draw_today() -> void:
	var x := x_of(tl.today)
	if x < 0.0 or x > size.x:
		return
	var y := HEADER - 12.0
	while y < size.y - AXIS:
		draw_line(Vector2(x, y), Vector2(x, minf(y + 8.0, size.y - AXIS)), Style.CORAL, 2.0)
		y += 14.0


## The events on the shown lines, merged where they would overlap.
func _draw_bubbles(lines: Array) -> void:
	_bubbles.clear()
	var by_key := {}
	for l in lines:
		by_key[l["key"]] = l
	var r := _line_width() * 0.5 + (CASING if _cased() else 0.0)      # the line's, its outline included
	var per_line := {}
	for e in tl.events:
		var key: String = e["stable"] if view == "stables" else e["wrestler"]
		if key == "" or not by_key.has(key):
			continue
		var l: Dictionary = by_key[key]
		var x: float = e["x"]
		if x < l["start"] - 0.5 or x > l["end"] + (FADE_DAYS if l["fade"] else 0.0) + 0.5:
			continue
		var px := x_of(x)
		if px < -r or px > size.x + r:
			continue
		if not per_line.has(key):
			per_line[key] = []
		per_line[key].append([px, e])
	for key in per_line:
		var l: Dictionary = by_key[key]
		var items: Array = per_line[key]
		var group := []
		var gx := -INF
		for it in items + [[INF, null]]:
			if it[1] != null and it[0] - gx < 2.0 * r + 3.0:
				group.append(it[1])
				continue
			if not group.is_empty() and slot_alpha(slot_at(l["track"], day_of(gx))) >= 0.5:
				var d := day_of(gx)
				_bubbles.append({"pos": Vector2(gx, y_of_slot(slot_at(l["track"], d))), "r": r,
					"events": group, "line": key, "color": l["color"]})
			group = [it[1]]
			gx = it[0]
	for i in _bubbles.size():
		var bb: Dictionary = _bubbles[i]
		_draw_bubble(bb, line_alpha(bb["line"]), i == _hover_bubble)


func _draw_bubble(bb: Dictionary, a: float, hot: bool) -> void:
	var e: Dictionary = bb["events"][0]
	var icons: Array = e["icons"]
	var r: float = bb["r"] * (1.15 if hot else 1.0)
	var p: Vector2 = bb["pos"]
	var w := r * (icons.size() - 1) * 1.5
	var rect := Rect2(p - Vector2(r, r), Vector2(2.0 * r + w, 2.0 * r))
	var rim := CASING if _cased() else BUBBLE_RIM      # on an outlined line, its outline carried round
	var box := StyleBoxFlat.new()
	box.bg_color = Color(bb["color"].darkened(BUBBLE_DARK), a)
	box.border_color = Color(Color.WHITE, a)
	box.set_border_width_all(int(round(rim)))
	box.set_corner_radius_all(int(r))
	box.anti_aliasing = true
	draw_style_box(box, rect)
	for k in icons.size():
		var tex := _icon(str(icons[k]))
		if tex == null:
			continue
		var c := Vector2(p.x + k * r * 1.5, p.y)
		var s := (r - rim) * 1.3
		draw_texture_rect(tex, Rect2(c - Vector2(s, s) * 0.5, Vector2(s, s)), false, Color(Color.WHITE, a))
	var n: int = bb["events"].size()
	if n > 1:
		var bp := Vector2(rect.end.x - 2.0, rect.position.y + 2.0)
		draw_circle(bp, 9.0, Color(Style.CORAL, a))
		draw_string(_font_b, bp + Vector2(-9, 5), str(n), HORIZONTAL_ALIGNMENT_CENTER, 18, 12, Color(Style.PAPER, a))


## Names at the left, by the slots of the banzuke in effect at the left edge.
func _draw_gutter(lines: Array) -> void:
	var g0 := pad_px
	draw_rect(Rect2(g0, HEADER - 12.0, GUTTER - 8.0, size.y - AXIS - HEADER + 12.0), Style.PAPER)
	var d := day_of(_gx())
	var pitch := _pitch()
	var fs := int(clampf(pitch * 0.55, 9.0, 16.0))
	var named := {}      # slot -> true: lines running at the edge first, then ones starting further on
	var todo := []
	for l in lines:
		if d >= l["start"] and d <= l["end"] and slot_held(l["track"], d) < _slots():
			todo.append([l, d])
			named[slot_held(l["track"], d)] = true
	for l in lines:
		var dl := maxf(d, l["start"])
		if d < l["start"] and dl <= l["end"] and x_of(dl) < _win_r():
			var k := slot_held(l["track"], dl)
			if k < _slots() and not named.has(k):
				named[k] = true
				todo.append([l, dl])
	for item in todo:
		var l: Dictionary = item[0]
		var dl: float = item[1]
		var y := y_of_slot(slot_held(l["track"], dl))
		var a := remap(line_alpha(l["key"]), DIM, 1.0, 0.35, 1.0)      # names dim less
		if view == "stables":
			var st: Dictionary = tl.stables[tl.stable_index[l["key"]]]
			var tex := _icon("stable:" + l["key"])
			if tex:
				draw_texture_rect(tex, Rect2(g0 + 14, y - 15, 30, 30), false, Color(st["color"].darkened(0.1), a))
			draw_string(_font_b, Vector2(g0 + 52, y + 6), st["name"], HORIZONTAL_ALIGNMENT_LEFT, GUTTER - 64, 17,
				Color(Style.INK, a))
		else:
			var w: Dictionary = tl.wrestlers[l["key"]]
			draw_rect(Rect2(g0 + 10, y - pitch * 0.3, 6, pitch * 0.6), Color(w["color"], a))
			var lab: String = tl.label_at(l["key"], dl)
			draw_string(_font, Vector2(g0 + 22, y + fs * 0.36), lab, HORIZONTAL_ALIGNMENT_LEFT, 44, fs - 1,
				Color(Style.INK_SOFT, a))
			var nfs := fs      # a long shikona shrinks to fit rather than being cut
			while nfs > 9 and _font_b.get_string_size(w["shikona"], HORIZONTAL_ALIGNMENT_LEFT, -1, nfs).x > GUTTER - 76:
				nfs -= 1
			draw_string(_font_b, Vector2(g0 + 64, y + fs * 0.36), w["shikona"], HORIZONTAL_ALIGNMENT_LEFT,
				GUTTER - 76, nfs, Color(Style.INK, a))
	draw_line(Vector2(g0 + GUTTER - 8.0, HEADER - 12.0), Vector2(g0 + GUTTER - 8.0, size.y - AXIS), Style.GRAY_2, 2.0)


func _draw_axis() -> void:
	var top := size.y - AXIS
	draw_rect(Rect2(0, top, size.x, AXIS), Style.GRAY_1)
	draw_line(Vector2(0, top), Vector2(size.x, top), Style.GRAY_3, 2.0)
	var c0 := CanonTime.civil_from_days(int(floor(day_of(0.0))))
	var y: int = c0[0]
	var m: int = c0[1]
	var month_px := DAYS_PER_MONTH * ppd
	var every := 1 if month_px > 44.0 else (3 if month_px > 16.0 else 12)
	while true:
		var d := CanonTime.days_from_civil(y, m, 1)
		var x := x_of(d)
		if x > size.x:
			break
		if x >= -1.0 and (m - 1) % every == 0:
			var jan := m == 1
			draw_line(Vector2(x, top), Vector2(x, top + (34.0 if jan else 14.0)), Style.INK_SOFT if jan else Style.GRAY_3, 2.0)
			if month_px > 30.0 or jan:
				var name: String = CanonTime.MONTH_NAMES[m - 1].left(3)
				draw_string(_font, Vector2(x + 5, top + 26), name, HORIZONTAL_ALIGNMENT_LEFT, -1, 13, Style.INK_SOFT)
			if jan:
				draw_string(_font_b, Vector2(x + 5, top + 48), "Year %d" % y, HORIZONTAL_ALIGNMENT_LEFT, -1, 15, Style.INK)
		m += 1
		if m > 12:
			m = 1
			y += 1
	for z in tl.banzukes:      # each basho: its days and its host
		var b: int = z["basho"]
		var a := x_of(tl.cal.basho_start(b))
		var c := x_of(tl.cal.day_of(b, CanonTime.BASHO_DAYS) + 1)
		if c < 0.0 or a > size.x:
			continue
		draw_rect(Rect2(a, top + 58, c - a, 26), Style.GRAY_2)
		var host = load("res://banzuke_data.gd").host(load("res://banzuke_data.gd").load_stables(), b)
		var tex := _icon("stable:" + str(host.get("id", "")))
		if tex:
			draw_texture_rect(tex, Rect2(a + 3, top + 60, 22, 22), false, Style.INK_SOFT)
		draw_string(_font_b, Vector2(a + 28, top + 77), tl.cal.basho_name(b), HORIZONTAL_ALIGNMENT_LEFT,
			maxf(1.0, c - a - 30), 13, Style.INK)
	draw_rect(Rect2(pad_px, top, GUTTER - 8.0, AXIS), Style.GRAY_1)
	draw_string(_font_b, Vector2(pad_px + 14, top + 30), "by month", HORIZONTAL_ALIGNMENT_LEFT, -1, 13, Style.INK_SOFT)


func _draw_header() -> void:
	draw_rect(Rect2(0, 0, size.x, HEADER - 14.0), Style.PAPER)
	var title: String = {"stables": "Stables by standing", "wrestlers": "Wrestlers by banzuke",
		"top": "Top of the banzuke"}[view]
	draw_string(_font_b, Vector2(pad_px + 18, 38), title, HORIZONTAL_ALIGNMENT_LEFT, -1, 24, Style.INK)
	var note := "%sTab: %s   F: %s   Home: today%s" % [
		"Pinned: click to let go   " if pinned != "" else "Click a line: pin   ",
		VIEWS[(VIEWS.find(view) + 1) % VIEWS.size()], "hide the future" if future else "show the future",
		"   (demo canon, seed %d)" % demo if demo >= 0 else ""]
	var nw := _font.get_string_size(note, HORIZONTAL_ALIGNMENT_LEFT, -1, 14).x
	draw_string(_font, Vector2(_win_r() - 18 - nw, 38), note, HORIZONTAL_ALIGNMENT_LEFT, -1, 14, Style.INK_SOFT)


# ------------------------------------------------------------------ icons
## assets/icons/<name>.png (or a stable's icon, "stable:<id>") as a white
## silhouette to tint; null if missing.
func _icon(name: String) -> Texture2D:
	if _icons.has(name):
		return _icons[name]
	var tex: Texture2D = null
	if name.begins_with("stable:"):
		tex = BanzukeInk.stable_icon(name.trim_prefix("stable:"))
	else:
		var path := ProjectSettings.globalize_path("res://").path_join("../assets/icons/%s.png" % name).simplify_path()
		if FileAccess.file_exists(path):
			var img := Image.load_from_file(path)
			img.convert(Image.FORMAT_RGBA8)
			img.resize(128, 128, Image.INTERPOLATE_LANCZOS)
			var data := img.get_data()
			for i in range(0, data.size(), 4):
				data[i] = 255
				data[i + 1] = 255
				data[i + 2] = 255
			img.set_data(128, 128, false, Image.FORMAT_RGBA8, data)
			img.generate_mipmaps()
			tex = ImageTexture.create_from_image(img)
	_icons[name] = tex
	return tex


# ------------------------------------------------------------------ hover
func _build_tip() -> void:
	_tip = PanelContainer.new()
	var sb := Style.with_shadow(Style.box(Style.PAPER, 14, Vector2(14, 10)))
	sb.border_color = Style.INK
	sb.set_border_width_all(2)
	_tip.add_theme_stylebox_override("panel", sb)
	_tip.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_tip_box = VBoxContainer.new()
	_tip_box.add_theme_constant_override("separation", 2)
	_tip.add_child(_tip_box)
	_tip.visible = false
	(tip_host if tip_host else self).add_child(_tip)


## `p` on the page; `screen`: where the tip goes on its host (p when drawn flat).
func _update_hover(p: Vector2, screen := Vector2(-1, -1)) -> void:
	var was := [_hover_line, _hover_bubble]
	_hover_bubble = -1
	_hover_line = ""
	for i in range(_bubbles.size() - 1, -1, -1):
		var bb: Dictionary = _bubbles[i]
		var w: float = bb["r"] * (bb["events"][0]["icons"].size() - 1) * 1.5
		var rect := Rect2(bb["pos"] - Vector2(bb["r"], bb["r"]), Vector2(2.0 * bb["r"] + w, 2.0 * bb["r"]))
		if rect.grow(2.0).has_point(p):
			_hover_bubble = i
			break
	var lines_hit := ""
	_hover_day = day_of(maxf(p.x, _gx()))
	if _hover_bubble < 0 and p.y > HEADER - 8.0 and p.y < size.y - AXIS and p.x >= pad_px and p.x <= _win_r():
		var d := day_of(maxf(p.x, _gx()))
		var best := _pitch() * 0.5
		for l in _lines():
			var stop: float = l["end"] + (FADE_DAYS if l["fade"] else 0.0)
			if d < l["start"] or d > stop:
				continue
			var sl := slot_at(l["track"], d)
			if slot_alpha(sl) < 0.5:
				continue
			var dy := absf(y_of_slot(sl) - p.y)
			if dy < best:
				best = dy
				lines_hit = l["key"]
	_hover_line = _bubbles[_hover_bubble]["line"] if _hover_bubble >= 0 else lines_hit
	if was != [_hover_line, _hover_bubble]:
		queue_redraw()
	_fill_tip(p, p if screen.x < 0.0 else screen)


func _fill_tip(p: Vector2, screen: Vector2) -> void:
	for c in _tip_box.get_children():
		c.queue_free()
	var rows := []      # [text, size, colour, weight]
	if _hover_bubble >= 0:
		var evs: Array = _bubbles[_hover_bubble]["events"]
		for k in mini(evs.size(), 6):
			var e: Dictionary = evs[k]
			if k > 0:
				rows.append(["", 6, Style.INK, 400])
			rows.append([e["title"], 16, Style.INK, 800])
			rows.append([CanonTime.pretty(int(e["day"])), 13, Style.INK_SOFT, 600])
			for line in e["lines"]:
				if str(line) != "":
					rows.append([str(line), 14, Style.INK, 600])
		if evs.size() > 6:
			rows.append(["and %d more (zoom in)" % (evs.size() - 6), 13, Style.INK_SOFT, 600])
	elif _hover_line != "":
		var d := floorf(day_of(maxf(p.x, _gx())))
		var k: int = tl.banzuke_at(d)
		rows.append([CanonTime.pretty(int(d)), 13, Style.INK_SOFT, 600])
		if view == "stables":
			var st: Dictionary = tl.stables[tl.stable_index[_hover_line]]
			rows.push_front([st["name"], 16, Style.INK, 800])
			if not tl.standings.is_empty():
				var sd: Dictionary = tl.standings[k]
				var place: int = sd["order"].find(_hover_line) + 1
				rows.append(["%s of %d stables" % [_ordinal(place), tl.stables.size()], 14, Style.INK, 600])
				if sd["mean"][_hover_line] < INF:
					rows.append(["mean banzuke place %.1f, on the %s banzuke" % [sd["mean"][_hover_line] + 1.0,
						tl.cal.basho_name(tl.banzukes[k]["basho"])], 14, Style.INK, 600])
			var members := []
			for id in tl.wrestlers:
				var sp: Vector2 = tl.span(id)
				if tl.wrestlers[id]["stable"] == _hover_line and sp.x <= d and d < sp.y:
					members.append(tl.wrestlers[id]["shikona"])
			rows.append([", ".join(members), 13, Style.INK_SOFT, 600])
		else:
			var w: Dictionary = tl.wrestlers[_hover_line]
			rows.push_front([w["shikona"], 16, Style.INK, 800])
			rows.append([Roster.rank_name(tl.label_at(_hover_line, d)), 14, Style.INK, 600])
			rows.append(["%s, aged %d" % [tl._stable_name(w["stable"]),
				CanonTime.years_between(w["born"], int(d))], 14, Style.INK, 600])
	_tip.visible = not rows.is_empty()
	if rows.is_empty():
		return
	for r in rows:
		var lab := Style.label(r[0], r[1], r[2], r[3])
		lab.autowrap_mode = TextServer.AUTOWRAP_OFF
		_tip_box.add_child(lab)
	_tip.reset_size()
	await get_tree().process_frame
	if not is_instance_valid(_tip):
		return
	_tip.reset_size()
	var room: Vector2 = (tip_host if tip_host else self).size
	var at := screen + Vector2(18, 18)
	if at.x + _tip.size.x > room.x - 8.0:
		at.x = screen.x - 18.0 - _tip.size.x
	if at.y + _tip.size.y > room.y - 8.0:
		at.y = screen.y - 18.0 - _tip.size.y
	_tip.position = at


## A stable at `day` for its card (stable_card.gd ctx): its members on the banzuke then, in
## banzuke order, with their ranks, and its standing.
func stable_ctx(sid: String, day: float) -> Dictionary:
	if tl == null or tl.banzukes.is_empty():
		return {}
	var k: int = tl.banzuke_at(day)
	var z: Dictionary = tl.banzukes[k]
	var members := []
	for id in z["order"]:
		if tl.wrestlers[id]["stable"] == sid:
			members.append([id, str(z["labels"].get(id, ""))])
	var ctx := {"members": members, "day": day}
	if not tl.standings.is_empty():
		ctx["standing"] = "%s of %d" % [_ordinal(tl.standings[k]["order"].find(sid) + 1), tl.stables.size()]
	return ctx


static func _ordinal(n: int) -> String:
	var suf := "th"
	if n % 100 < 11 or n % 100 > 13:
		suf = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
	return "%d%s" % [n, suf]


# ------------------------------------------------------------------ hover fade
## A line's alpha as eased: 1, or DIM while another line is lit.
func line_alpha(key: String) -> float:
	return _line_a.get(key, 1.0 if _lit == "" or _lit == key else DIM)


## Eases every line toward its alpha for the lit line. The lit line is the hovered one, held
## HOVER_LINGER after the pointer leaves it, so crossing the gap to the next line doesn't brighten
## the rest for a moment: lines dim already stay dim, the old one dims, the new one brightens.
func _ease_lines(delta: float) -> void:
	if _hover_line != "":
		_lit_hold = HOVER_LINGER
	else:
		_lit_hold -= delta
	var lit := _hover_line if _hover_line != "" else (_lit if _lit_hold > 0.0 else "")
	if pinned != "":
		lit = pinned
	if lit != _lit:
		_lit = lit
		lit_changed.emit(view, _lit)
		for l in _lines():
			if not _line_a.has(l["key"]):
				_line_a[l["key"]] = 1.0 if lit == l["key"] else (DIM if _lit_was_dim() else 1.0)
	if _line_a.is_empty():
		return
	var step := delta * (1.0 - DIM) / FADE_SECS
	var moving := false
	for k in _line_a:
		var target := 1.0 if _lit == "" or _lit == k else DIM
		var a: float = _line_a[k]
		if a != target:
			_line_a[k] = move_toward(a, target, step)
			moving = true
	if moving:
		queue_redraw()
	elif _lit == "":
		_line_a.clear()      # all at 1: nothing to track


## Whether lines were dim before this change (a line not tracked yet then starts dim).
func _lit_was_dim() -> bool:
	for k in _line_a:
		if _line_a[k] < 1.0:
			return true
	return false


# ------------------------------------------------------------------ input
func _gui_input(event: InputEvent) -> void:
	if embedded:
		return      # the host forwards its events, mapped onto the page (the scroll's viewport passes the raw ones too)
	if shot != "" and hover_at.x >= 0.0 and event is InputEventMouse:
		return      # a still with --hover: the real pointer (it may be over the window) doesn't move it
	if _page:
		_forward(event)
		return
	handle(event)


## A mouse event at page coordinates (`screen`: where it is on the host, for the tip).
func handle(event: InputEvent, screen := Vector2(-1, -1)) -> void:
	if event is InputEventMouseMotion:
		if _dragging:
			left_day -= event.relative.x / ppd
			_drag_px += event.relative.length()
			_clamp()
		_update_hover(event.position, screen)
	elif event is InputEventMouseButton and event.pressed:
		var step := 0.0
		match event.button_index:
			MOUSE_BUTTON_WHEEL_UP: step = -1.0
			MOUSE_BUTTON_WHEEL_DOWN: step = 1.0
			MOUSE_BUTTON_WHEEL_LEFT: step = -1.0
			MOUSE_BUTTON_WHEEL_RIGHT: step = 1.0
			MOUSE_BUTTON_LEFT:
				_dragging = true
				_drag_px = 0.0
		if step != 0.0:
			if event.ctrl_pressed:
				_zoom(1.15 if step < 0.0 else 1.0 / 1.15, event.position.x)
			else:
				left_day += step * 90.0 / ppd
				_clamp()
			_update_hover(event.position, screen)
	elif event is InputEventMouseButton and event.button_index == MOUSE_BUTTON_LEFT and not event.pressed:
		if _dragging and _drag_px < CLICK_SLOP:
			click(event.position, screen)
		_dragging = false


## A click: pins the line under it (lit, its portrait held, whatever is hovered), or unpins: on the
## pinned line or off any line. Another line while one is pinned pins that one.
func click(p: Vector2, screen := Vector2(-1, -1)) -> void:
	_update_hover(p, screen)
	pinned = "" if _hover_line == "" or _hover_line == pinned else _hover_line
	queue_redraw()


func _zoom(k: float, about_x: float) -> void:
	if about_x < _gx() or about_x > _win_r():
		about_x = (_gx() + _win_r()) * 0.5
	var d := day_of(about_x)
	ppd = clampf(ppd * k, 0.02, 60.0)
	left_day = d - (about_x - _gx()) / ppd
	_clamp()


func _unhandled_input(event: InputEvent) -> void:
	if embedded:
		return
	if _page:
		_page.key(event)
	else:
		key(event)


func key(event: InputEvent) -> void:
	if not (event is InputEventKey and event.pressed):
		return
	match event.keycode:
		KEY_TAB, KEY_V:
			view = VIEWS[(VIEWS.find(view) + 1) % VIEWS.size()]
			_hover_line = ""
			_hover_bubble = -1
			_lit = ""
			pinned = ""
			_line_a.clear()
			lit_changed.emit(view, "")
			queue_redraw()
		KEY_F:
			future = not future
			_load()
			_clamp()
		KEY_HOME:
			_home()
		KEY_LEFT:
			left_day -= 120.0 / ppd
			_clamp()
		KEY_RIGHT:
			left_day += 120.0 / ppd
			_clamp()
		KEY_EQUAL, KEY_KP_ADD:
			_zoom(1.25, -1.0)
		KEY_MINUS, KEY_KP_SUBTRACT:
			_zoom(0.8, -1.0)


func _process(delta: float) -> void:
	_t += delta
	if _page:
		_feed_rolls()
	if tl != null:
		_ease_lines(delta)
	if shot == "":
		return
	_frames += 1
	if _page and _unfurl and _t < _unfurl.paper.duration() + 1.0:      # a scroll: once it has opened
		_frames = 0
		return
	if _frames == 3 and not hover_path.is_empty():
		_hover_t0 = _t
	if _frames >= 3 and _hover_i + 1 < hover_path.size() and _t >= _hover_t0 + (_hover_i + 1) * HOVER_STEP:
		_hover_i += 1
		hover_at = hover_path[_hover_i]
		if _page:
			_forward_motion(hover_at, hover_click[_hover_i])
		else:
			_update_hover(hover_at)
			if hover_click[_hover_i]:
				click(hover_at)
	if _frames == 8 and not hover_path.is_empty():      # held: the last hover's fade, the panel's papers
		var wait := hover_wait if hover_wait >= 0.0 else (2.6 if _panel else 0.3)
		if _t < _hover_t0 + (hover_path.size() - 1) * HOVER_STEP + wait:
			_frames = 7
			return
	if _frames == 8:
		DirAccess.make_dir_recursive_absolute(shot.get_base_dir())
		get_viewport().get_texture().get_image().save_png(shot)
		print("saved ", shot)
		get_tree().quit()


# ------------------------------------------------------------------ the scroll
const Unfurl = preload("res://unfurl.gd")
const PanelScene = preload("res://timeline_panel.gd")
const PAGE_HEIGHT := 1.0      # m: the paper's height (unfurl_paper.gd page_height)
const ROLL_CAP := 6.0         # m: at most this much paper counted on a roll (its girth), however long the canon
const BACKDROP := Color("e4ddd2")


## This node hosts: a backdrop, the scroll (unfurl.gd "scroll") and a second
## timeline_viewer.gd drawing the page, `pad_px` wider each side for the rolls.
func _host_scroll() -> void:
	var bg := ColorRect.new()
	bg.color = BACKDROP
	bg.set_anchors_preset(Control.PRESET_FULL_RECT)
	bg.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(bg)
	var pw := _add_panel()
	_unfurl = Unfurl.new()
	_unfurl.style = "scroll"
	add_child(_unfurl)
	_unfurl.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	_unfurl.offset_left = pw
	_page = load("res://timeline_viewer.gd").new()
	_page.embedded = true
	_page.tip_host = self
	_page.lit_changed.connect(_on_lit)
	var h := maxf(size.y, 400.0)
	var px_per_m := h / PAGE_HEIGHT
	var paper = _unfurl.paper
	var h_m: float = paper.STYLES["scroll"]["thickness"]
	var core: float = paper.STYLES["scroll"]["core"]
	var r_max := sqrt(core * core + h_m * (ROLL_CAP + 1.0) / PI)
	var pad_m := PI * r_max + 0.02           # past the top of the biggest roll's front
	_page.pad_px = roundf(pad_m * px_per_m)
	paper.scroll_pad = _page.pad_px / px_per_m
	_unfurl.scroll_reach = r_max * 1.4
	_unfurl.set_page(_page, Vector2i(int(size.x - pw + 2.0 * _page.pad_px), int(h)))
	paper.refresh()
	_unfurl.unfurl()
	_feed_rolls()


## Flat with portraits: the page laid straight on the host, right of the panel.
func _host_flat() -> void:
	var bg := ColorRect.new()
	bg.color = BACKDROP
	bg.set_anchors_preset(Control.PRESET_FULL_RECT)
	bg.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(bg)
	var pw := _add_panel()
	_page = load("res://timeline_viewer.gd").new()
	_page.embedded = true
	_page.tip_host = self
	_page.lit_changed.connect(_on_lit)
	add_child(_page)
	_page.mouse_filter = Control.MOUSE_FILTER_IGNORE      # the host forwards (the tip is the host's)
	_page.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	_page.offset_left = pw
	_page.clip_contents = true      # lines left of the gutter stay off the panel
	_page.call_deferred("_home")


## The portrait panel down the left (if `portraits`); its width.
func _add_panel() -> float:
	if not portraits:
		return 0.0
	var pw: float = PanelScene.width_for(maxf(size.y, 400.0))
	_panel = PanelScene.new()
	_panel.backdrop = BACKDROP
	add_child(_panel)
	_panel.set_anchors_and_offsets_preset(Control.PRESET_LEFT_WIDE)
	_panel.offset_right = pw
	return pw


## The page's lit line changed (hovered or pinned): the panel turns to it, or clears with none.
func _on_lit(v: String, key: String) -> void:
	if _panel == null:
		return
	if v != _panel_view:
		_panel_view = v
		_panel.show_line(v, "")
	_panel.show_line(v, key, _page.stable_ctx(key, _page._hover_day) if v == "stables" and key != "" else {})


## The rolls hold the canon before and after the window (capped at ROLL_CAP).
func _feed_rolls() -> void:
	if _unfurl == null:
		return
	var tl2 = _page.tl
	if tl2 == null or _page.size.y <= 0.0:
		return
	var m_per_px: float = PAGE_HEIGHT / _page.size.y
	var before: float = maxf(0.0, (_page.day_of(0.0) - (tl2.first_day - 60.0)) * _page.ppd * m_per_px)
	var after: float = maxf(0.0, (tl2.last_day + FADE_DAYS + 30.0 - _page.day_of(_page.size.x)) * _page.ppd * m_per_px)
	_unfurl.paper.roll_l = minf(before, ROLL_CAP)
	_unfurl.paper.roll_r = minf(after, ROLL_CAP)


func _forward(event: InputEvent) -> void:
	if not (event is InputEventMouse):
		return
	var at: Vector2 = event.position - (_unfurl.position if _unfurl else _page.position)      # right of the panel
	var p: Vector2 = _unfurl.page_point(at) if _unfurl else at
	var e: InputEventMouse = event.duplicate()
	if p.x < 0.0:      # off the flat page: wheel and drags still scroll; no hover
		p = Vector2(-1000, -1000)
	e.position = p
	_page.handle(e, event.position)


func _forward_motion(at: Vector2, and_click := false) -> void:
	var e := InputEventMouseMotion.new()
	e.position = at
	_forward(e)
	if and_click:
		for down in [true, false]:
			var b := InputEventMouseButton.new()
			b.button_index = MOUSE_BUTTON_LEFT
			b.pressed = down
			b.position = at
			_forward(b)
