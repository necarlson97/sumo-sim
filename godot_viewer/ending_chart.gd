extends Control
## The ending chart: data/bout_endings.json drawn as a flowchart along the bottom of the replay
## viewer (replay_viewer.gd; W toggles it, `--endings=1` starts with it on), the path this
## replay's ending took lit, so where the identifier draws its lines between endings can be
## seen and argued with. The rules are evaluated here by bout_endings.gd, the twin of
## sumo/endings.py, on the replay's finish features (bout_endings.gd for_replay).
##
## Layout: gates are boxes, endings pills coloured by kind (kimarite mint, hiwaza lilac, foul
## coral, draw grey). The main line of gates runs left to right, "no" onward, each "yes"
## dropping below; under it the chains turn (yes right, no down) and turn back, so the chart
## stays a few rows tall. An ending reached from two gates is drawn under each.
##
## Lit: the gates visited, the edges taken and the ending reached, swept along the path over the
## SWEEP s up to the decision (dim before: what it will be). A gate on the path whose outcome
## one comparison alone would have turned, by less than its feature's "near", is a close call
## (butter ring). The card over the chart names the ending, the closest call on the path and
## what flipping it would have named, and the focused gate's comparisons as bars (value against
## threshold; mint passed, coral not, butter close): the closest call's, or the hovered gate's.
## Hovering an ending shows its names and description; wheel or drag pans a chart wider than the window.

const Style = preload("res://style.gd")
const BoutEndings = preload("res://bout_endings.gd")
const Roster = preload("res://roster_data.gd")

const CELL := Vector2(88, 32)       # px per layout cell (before `zoom`)
const BOX := Vector2(80, 22)        # a node's box
const CARD_H := 92.0                # px for the card over the chart
const FONT := 11
const SWEEP := 0.8                  # s the lights take to run the path once the decision is passed
const ZOOM_MIN := 0.72              # the chart shrinks to fit the window down to this, then pans
const KIND_COLOUR := {"kimarite": Style.MINT, "hiwaza": Style.LILAC, "foul": Style.CORAL, "draw": Style.GRAY_3}

var nodes: Array = []               # [{key, id, gate: bool, cell: Vector2i, parent}]
var edges: Array = []               # [{from: key, to: key, yes: bool}]
var grid := Vector2i.ZERO
var result := {}                    # bout_endings.evaluate's {ending, trace}
var inputs := {}                    # the inputs, defaults filled in
var visited := {}                   # gate id -> its trace entry
var path_keys: Array = []           # node keys along the path, the ending last
var close_gates := {}               # gate id -> {term, ratio}: a single comparison turns it, by under its near
var closest := ""                   # the closest call's gate ("": none on the path)
var flipped := {}                   # gate id -> the ending had that gate gone the other way
var t_end := 0.0
var now := 0.0
var hover := ""                     # node key under the pointer
var pan := 0.0                      # px the chart is scrolled left
var zoom := 1.0
var _drag := false
var _info := {}                     # kimarite.json "kimarite" by id


static func start_on() -> bool:
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--endings="):
			return a.trim_prefix("--endings=") != "0"
	return false


func _init() -> void:
	mouse_filter = Control.MOUSE_FILTER_STOP
	clip_contents = true
	_layout()
	var kim := Roster.kimarite_data()
	for k in kim.get("kimarite", []):
		_info[str(k["id"])] = k


## False (and nothing to draw) when the replay has no ending to show.
func setup(data: Dictionary, default_end_t: float) -> bool:
	result = {}
	visited.clear()
	path_keys.clear()
	close_gates.clear()
	flipped.clear()
	closest = ""
	pan = 0.0
	var inp := BoutEndings.for_replay(data)
	if inp.is_empty():
		return false
	inputs = BoutEndings.inputs(inp["features"], inp["end"])
	result = BoutEndings.evaluate(inputs, inp["end"], "", true)
	t_end = float(inp["t"]) if inp.get("t") != null else default_end_t
	var best := INF
	for e in result["trace"]:
		var id := str(e["gate"])
		visited[id] = e
		var g := BoutEndings.gate(id)
		var other := str(g["no"] if e["pass"] else g["yes"])
		flipped[id] = other if not BoutEndings.is_gate(other) else \
			str(BoutEndings.evaluate(inputs, inp["end"], other, true)["ending"])
		for i in e["terms"].size():
			var term: Dictionary = e["terms"][i]
			var near = BoutEndings.rules()["inputs"].get(term["lhs"], {}).get("near")
			if term["margin"] == null or near == null or not BoutEndings.flips(id, inputs, i):
				continue
			var ratio := absf(float(term["margin"])) / maxf(float(near), 1e-6)
			if ratio < 1.0 and (not close_gates.has(id) or ratio < close_gates[id]["ratio"]):
				close_gates[id] = {"term": i, "ratio": ratio}
			if ratio < best:
				best = ratio
				closest = id
	# the path as node keys: each gate once; the ending's instance is the one under the last gate
	for e in result["trace"]:
		path_keys.append(str(e["gate"]))
	var last := str(path_keys[-1]) if path_keys.size() > 0 else ""
	path_keys.append(_leaf_key(str(result["ending"]), last))
	_fit()
	_pan_to_ending()
	queue_redraw()
	return true


func show_time(t: float) -> void:
	if absf(t - now) > 1e-4:
		now = t
		queue_redraw()


func _leaf_key(id: String, parent: String) -> String:
	return id if BoutEndings.is_gate(id) else parent + ">" + id


# ---------------------------------------------------------------------------- layout
func _layout() -> void:
	nodes.clear()
	edges.clear()
	var r := BoutEndings.rules()
	if r.is_empty():
		return
	grid = _place(str(r["start"]), "", 0, Vector2i.ZERO)
	custom_minimum_size = Vector2(0, CARD_H + grid.y * CELL.y + 14)


## Places node `id` (under gate `parent`) with its top left at cell `at`; its subtree's size in cells.
## Even depths run their "no" chain rightward with each "yes" below; odd depths the other way.
func _place(id: String, parent: String, depth: int, at: Vector2i) -> Vector2i:
	var key := _leaf_key(id, parent)
	nodes.append({"key": key, "id": id, "gate": BoutEndings.is_gate(id), "cell": at, "parent": parent})
	if parent != "":
		edges.append({"from": parent, "to": key, "yes": str(BoutEndings.gate(parent)["yes"]) == id})
	if not BoutEndings.is_gate(id):
		return Vector2i.ONE
	var g := BoutEndings.gate(id)
	if depth % 2 == 0:
		var ys := _place(str(g["yes"]), id, depth + 1, at + Vector2i(0, 1))
		var nx := maxi(1, ys.x)
		var ns := _place(str(g["no"]), id, depth, at + Vector2i(nx, 0))
		return Vector2i(nx + ns.x, maxi(1 + ys.y, ns.y))
	var ys2 := _place(str(g["yes"]), id, depth + 1, at + Vector2i(1, 0))
	var ny := maxi(1, ys2.y)
	var ns2 := _place(str(g["no"]), id, depth, at + Vector2i(0, ny))
	return Vector2i(maxi(1 + ys2.x, ns2.x), ny + ns2.y)


func _node(key: String) -> Dictionary:
	for n in nodes:
		if n["key"] == key:
			return n
	return {}


func _chart_origin() -> Vector2:
	var w := grid.x * CELL.x * zoom
	var x := (size.x - w) * 0.5 if w <= size.x else -pan
	return Vector2(x, CARD_H)


func _rect(n: Dictionary) -> Rect2:
	var o := _chart_origin()
	var c := o + (Vector2(n["cell"]) * CELL + (CELL - BOX) * 0.5) * zoom
	return Rect2(c, BOX * zoom)


func _fit() -> void:
	zoom = clampf((size.x - 8.0) / maxf(grid.x * CELL.x, 1.0), ZOOM_MIN, 1.0)
	custom_minimum_size.y = CARD_H + grid.y * CELL.y * zoom + 10.0
	pan = clampf(pan, 0.0, maxf(0.0, grid.x * CELL.x * zoom - size.x))


## Pans so the reached ending is in view (when the chart is wider than the window).
func _pan_to_ending() -> void:
	if path_keys.is_empty():
		return
	var n := _node(str(path_keys[-1]))
	if n.is_empty():
		return
	var x: float = (float(n["cell"].x) + 0.5) * CELL.x * zoom
	pan = clampf(x - size.x * 0.5, 0.0, maxf(0.0, grid.x * CELL.x * zoom - size.x))


# ---------------------------------------------------------------------------- input
func _gui_input(event: InputEvent) -> void:
	if event is InputEventMouseMotion:
		if _drag:
			pan = clampf(pan - event.relative.x, 0.0, maxf(0.0, grid.x * CELL.x * zoom - size.x))
		var h := _key_at(event.position)
		if h != hover:
			hover = h
			tooltip_text = _tooltip(h)
		queue_redraw()
		accept_event()
	elif event is InputEventMouseButton:
		if event.button_index == MOUSE_BUTTON_LEFT:
			_drag = event.pressed
		elif event.pressed and event.button_index in [MOUSE_BUTTON_WHEEL_UP, MOUSE_BUTTON_WHEEL_DOWN]:
			pan = clampf(pan + (60.0 if event.button_index == MOUSE_BUTTON_WHEEL_DOWN else -60.0), 0.0,
				maxf(0.0, grid.x * CELL.x * zoom - size.x))
			queue_redraw()
		accept_event()


func _notification(what: int) -> void:
	if what == NOTIFICATION_RESIZED:
		_fit()
		_pan_to_ending()
		queue_redraw()
	elif what == NOTIFICATION_MOUSE_EXIT:
		hover = ""
		_drag = false
		queue_redraw()


func _key_at(p: Vector2) -> String:
	for n in nodes:
		if _rect(n).grow(3).has_point(p):
			return n["key"]
	return ""


func _tooltip(key: String) -> String:
	var n := _node(key)
	if n.is_empty():
		return ""
	if n["gate"]:
		var g := BoutEndings.gate(n["id"])
		var lines := [str(g["label"]), "  yes: " + str(g["yes"]) + "    no: " + str(g["no"])]
		var terms := []
		BoutEndings.test(g["test"], inputs, terms)
		for t in terms:
			lines.append(("  ✓ " if t["pass"] else "  ✗ ") + BoutEndings.term_text(t) +
				("   (close)" if t["close"] else ""))
			var desc := str(BoutEndings.rules()["inputs"].get(t["lhs"], {}).get("desc", ""))
			if desc != "":
				lines.append("      " + str(t["lhs"]) + ": " + desc)
		if not visited.has(n["id"]):
			lines.append("  (not reached: an earlier gate decided)")
		return "\n".join(lines)
	return _ending_text(str(n["id"]), true)


func _ending_text(id: String, long := false) -> String:
	var e: Dictionary = BoutEndings.rules()["endings"].get(id, {})
	var k: Dictionary = _info.get(id, {})
	var name := id.capitalize()
	var en := str(e.get("label", k.get("english", "")))
	var s := name + ("  ·  " + en if en != "" and en != name else "") + \
		("  ·  " + str(k["kanji"]) if k.has("kanji") else "")
	if long:
		s += "\n" + str(e.get("kind", "")) + ((": " + str(e["desc"])) if e.has("desc") else "") + \
			("\n" + str(k["description"]) if k.has("description") else "")
	return s


# ---------------------------------------------------------------------------- drawing
func _lit() -> float:
	## How far along the path the lights have run (path steps; -1: before the decision).
	if result.is_empty():
		return -1.0
	if now < t_end - SWEEP:
		return -1.0
	return clampf((now - (t_end - SWEEP)) / SWEEP, 0.0, 1.0) * path_keys.size()


func _draw() -> void:
	draw_style_box(Style.box(Color(Style.PAPER, 0.94), 18, Vector2.ZERO), Rect2(Vector2.ZERO, size))
	if result.is_empty():
		return
	var font := Style.font(700)
	var bold := Style.font(800)
	var lit := _lit()
	var dim := lit < 0.0
	var on_path := {}
	for i in path_keys.size():
		on_path[path_keys[i]] = i
	# edges: every one thin, the path's thick, lit in order
	for e in edges:
		var a := _rect(_node(e["from"]))
		var b := _rect(_node(e["to"]))
		var p0: Vector2
		var p1: Vector2
		if absf(a.position.x - b.position.x) < 1.0:
			p0 = Vector2(a.get_center().x, a.end.y)
			p1 = Vector2(b.get_center().x, b.position.y)
		else:
			p0 = Vector2(a.end.x, a.get_center().y)
			p1 = Vector2(b.position.x, b.get_center().y)
		var taken: bool = on_path.has(e["from"]) and on_path.has(e["to"]) and on_path[e["to"]] == on_path[e["from"]] + 1
		var col := Style.GRAY_3
		var w := 1.0
		if taken:
			var step: int = on_path[e["from"]]
			var k := clampf(lit - step, 0.0, 1.0) if not dim else 0.0
			col = Color(Style.INK, 0.35).lerp(Style.CORAL, k)
			w = 2.5
		draw_line(p0, p1, col, w * zoom, true)
		var tag := "yes" if e["yes"] else "no"
		var tp := p0 + (p1 - p0).normalized() * 3.0 + (Vector2(3, 9) if p1.y > p0.y + 1 else Vector2(1, -2)) * zoom
		draw_string(font, tp, tag, HORIZONTAL_ALIGNMENT_LEFT, -1, int(8 * zoom), Color(Style.INK_SOFT, 0.8 if taken else 0.45))
	# nodes
	for n in nodes:
		var r := _rect(n)
		var key: String = n["key"]
		var i: int = on_path.get(key, -1)
		var shown := i >= 0 and not dim and lit >= i
		if n["gate"]:
			var id: String = n["id"]
			if close_gates.has(id) and i >= 0:
				draw_style_box(Style.box(Style.BUTTER, int(8 * zoom), Vector2.ZERO), r.grow(3.0 * zoom))
			var bg := Style.PAPER if i >= 0 else Color(Style.GRAY_1, 0.9)
			var sb := Style.box(bg, int(6 * zoom), Vector2.ZERO)
			sb.set_border_width_all(int(maxf(1.0, (2.0 if shown else 1.0) * zoom)))
			sb.border_color = Style.INK if shown else (Color(Style.INK, 0.45) if i >= 0 else Style.GRAY_3)
			if key == hover:
				sb.border_color = Style.CORAL
			draw_style_box(sb, r)
			_text(font, r, str(BoutEndings.gate(id)["label"]), Style.INK if i >= 0 else Style.INK_SOFT)
		else:
			var kind := str(BoutEndings.rules()["endings"].get(n["id"], {}).get("kind", "kimarite"))
			var kc: Color = KIND_COLOUR.get(kind, Style.MINT)
			var reached := i >= 0
			var sb2 := Style.box(kc if shown else (Color(kc, 0.45) if reached else Style.PAPER), int(BOX.y * zoom * 0.5), Vector2.ZERO)
			sb2.set_border_width_all(int(maxf(1.0, (2.0 if reached else 1.0) * zoom)))
			sb2.border_color = Style.INK if shown else (Color(Style.INK, 0.5) if reached else Color(kc.darkened(0.2), 0.8))
			if key == hover:
				sb2.border_color = Style.CORAL
			draw_style_box(sb2, r)
			_text(bold if reached else font, r, str(n["id"]), Style.INK if reached or key == hover else Style.INK_SOFT, true)
	_draw_card(font, bold, dim)


# a long kimarite's name goes on two lines at its compound's seam when that draws it bigger than one line
const SEAMS := ["hikiotoshi", "dashinage", "otoshi", "taoshi", "dashi", "nage", "gake"]


func _text(font: Font, r: Rect2, s: String, col: Color, split := false) -> void:
	var fs := int(round(FONT * zoom))
	var w := font.get_string_size(s, HORIZONTAL_ALIGNMENT_LEFT, -1, fs).x
	while w > r.size.x - 4.0 and fs > 7:
		fs -= 1
		w = font.get_string_size(s, HORIZONTAL_ALIGNMENT_LEFT, -1, fs).x
	if split and fs < int(round(FONT * zoom)):
		for seam in SEAMS:
			if s.ends_with(seam) and s.length() - seam.length() >= 3:
				var a := s.left(s.length() - seam.length())
				if _fs2(font, r, a, seam) > fs:
					_text2(font, r, a, seam, col)
					return
				break
	var asc := font.get_ascent(fs)
	draw_string(font, Vector2(r.get_center().x - w * 0.5, r.get_center().y + asc * 0.5 - 1.0), s,
		HORIZONTAL_ALIGNMENT_LEFT, -1, fs, col)


func _fs2(font: Font, r: Rect2, a: String, b: String) -> int:
	var fs := int(round(FONT * zoom))
	while fs > 6 and (fs * 2.0 > r.size.y + 2.0 or maxf(font.get_string_size(a, HORIZONTAL_ALIGNMENT_LEFT, -1, fs).x,
			font.get_string_size(b, HORIZONTAL_ALIGNMENT_LEFT, -1, fs).x) > r.size.x - 6.0):
		fs -= 1
	return fs


func _text2(font: Font, r: Rect2, a: String, b: String, col: Color) -> void:
	var fs := _fs2(font, r, a, b)
	var asc := font.get_ascent(fs)
	var cy := r.get_center().y
	for k in 2:
		var t: String = a if k == 0 else b
		var w := font.get_string_size(t, HORIZONTAL_ALIGNMENT_LEFT, -1, fs).x
		draw_string(font, Vector2(r.get_center().x - w * 0.5, cy + (k - 0.5) * fs * 0.95 + asc * 0.5 - 1.0), t,
			HORIZONTAL_ALIGNMENT_LEFT, -1, fs, col)


## The card over the chart: the ending, the closest call, the focused gate's comparisons.
func _draw_card(font: Font, bold: Font, dim: bool) -> void:
	var x := 16.0
	var y := 22.0
	var ending := str(result["ending"])
	var head := ("ENDING  " if not dim else "ENDING (at %.1f s)  " % t_end)
	draw_string(font, Vector2(x, y), head, HORIZONTAL_ALIGNMENT_LEFT, -1, 11, Style.INK_SOFT)
	var hw := font.get_string_size(head, HORIZONTAL_ALIGNMENT_LEFT, -1, 11).x
	draw_string(bold, Vector2(x + hw, y), _ending_text(ending), HORIZONTAL_ALIGNMENT_LEFT, -1, 15, Style.INK)
	var focus := ""
	var hn := _node(hover)
	if not hn.is_empty() and hn["gate"]:
		focus = str(hn["id"])
	elif closest != "":
		focus = closest
	y += 20.0
	if closest != "":
		var c: Dictionary = close_gates.get(closest, {})
		var line := "Closest call: %s  (%s)  →  otherwise %s" % [str(BoutEndings.gate(closest)["label"]),
			BoutEndings.term_text(visited[closest]["terms"][c["term"]]) if not c.is_empty() else "",
			str(flipped.get(closest, "?"))] if not c.is_empty() else \
			"Nearest gate: %s  →  otherwise %s" % [str(BoutEndings.gate(closest)["label"]), str(flipped.get(closest, "?"))]
		draw_string(font, Vector2(x, y), line, HORIZONTAL_ALIGNMENT_LEFT, size.x - 2 * x, 12,
			Style.INK if not c.is_empty() else Style.INK_SOFT)
	if focus == "":
		return
	y += 8.0
	var terms := []
	BoutEndings.test(BoutEndings.gate(focus)["test"], inputs, terms)
	var g_label := str(BoutEndings.gate(focus)["label"])
	var passed := BoutEndings.test(BoutEndings.gate(focus)["test"], inputs, [])
	draw_string(bold, Vector2(x, y + 16.0), g_label + ("  yes" if passed else "  no"), HORIZONTAL_ALIGNMENT_LEFT, -1, 12, Style.INK)
	var gx := x + bold.get_string_size(g_label + "  yes", HORIZONTAL_ALIGNMENT_LEFT, -1, 12).x + 18.0
	var cx := gx
	var cy := y + 6.0
	for t in terms:
		var txt := BoutEndings.term_text(t)
		var tw := font.get_string_size(txt, HORIZONTAL_ALIGNMENT_LEFT, -1, 11).x
		var item_w := maxf(tw, 90.0) + 22.0
		if cx + item_w > size.x - 12.0 and cx > gx:
			cx = gx
			cy += 26.0
		var col: Color = Style.BUTTER if t["close"] else (Style.MINT if t["pass"] else Style.CORAL)
		draw_string(font, Vector2(cx, cy + 9.0), txt, HORIZONTAL_ALIGNMENT_LEFT, -1, 11, Style.INK)
		_bar(Rect2(cx, cy + 13.0, maxf(tw, 90.0), 5.0), t, col)
		cx += item_w


## A comparison as a bar: the threshold a tick in the middle, the value's dot on its side, as far
## out as its margin over 3 x the feature's "near" (a pill alone for == / starts).
func _bar(r: Rect2, t: Dictionary, col: Color) -> void:
	draw_style_box(Style.box(Style.GRAY_2, 3, Vector2.ZERO), r)
	if t["margin"] == null:
		draw_style_box(Style.box(col, 3, Vector2.ZERO), r)
		return
	var near := float(BoutEndings.rules()["inputs"].get(t["lhs"], {}).get("near", 1.0))
	var m: float = clampf(float(t["margin"]) / (3.0 * maxf(near, 1e-6)), -1.0, 1.0)
	# the passing side is right for > / >=, left for < / <= (the value's side of the threshold)
	var sgn := 1.0 if t["op"] in [">", ">="] else -1.0
	var mid := r.get_center().x
	var vx := mid + sgn * m * r.size.x * 0.5
	draw_style_box(Style.box(col, 3, Vector2.ZERO), Rect2(minf(mid, vx), r.position.y, absf(vx - mid), r.size.y))
	draw_line(Vector2(mid, r.position.y - 3.0), Vector2(mid, r.end.y + 3.0), Style.INK, 1.5)
	draw_circle(Vector2(vx, r.get_center().y), 4.0, Style.INK)
