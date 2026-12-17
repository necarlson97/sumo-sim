extends Control
## The multi-expert gate (sumo/moe_policy.py), in the replay viewer's footer just over the
## imitation band and the progress bar (replay_viewer.gd; apart from the HUD, which H hides: E cycles
## `mode`, the wrestlers' bands only / every band, props' too / none; `--gate=1|2|0` starts on one).
## The policy is E small experts, each proposing a whole action; every step a gate weighs them
## (weights summing to 1) and the wrestler does the weighted blend. The replay's "gate" rows
## (sumo/replay.py: per wrestler, per frame, the E weights) are drawn two ways:
##
## - **band**: per wrestler a strip on the progress bar's time scale, each step's column split
##   into the experts' shares, stacked in expert order (expert 1 at the bottom), one colour each
##   (`colour`). Steady stripes: the same mix; a colour swelling: that expert taking over.
## - **dial**: per wrestler an E-gon, one corner per expert, a disc at each corner whose area is
##   that expert's weight now, and a dot at the weights' centre (Σ w_e corner_e): the middle when
##   they share evenly, out at a corner when one expert has it all; a dotted trail behind it over
##   the last TRAIL_S; beside it, in white, the leading expert's caption (sticky_lead). Each dial sits over the middle of its
##   own strip, centred on it, the octagon as tall as the strip (a leading expert's disc reaching
##   past it; hiding a stretch of the strip), to save the
##   footer's height; the experts' numbers are in the tooltip and the shares beside it.
##
## Modes (E): 1 the wrestlers' bands alone (a drill dummy's or other prop's, Style.is_prop, left out:
## one band against a dummy, two in a bout), 2 every band, 0 none. `start_mode()`: `--gate=N`, default 1.
##
## Captions: the expert atlas's (scripts/expert_atlas.py, runs/atlas/labels.json, `labels()`), the
## leading expert's beside the dial and every expert's in the tooltip; none without an atlas.
##
## Hidden when the replay has no gate rows (a plain-MLP policy, or recorded before 2026-12-12).

const Style = preload("res://style.gd")

const STRIP_H := 40.0
const DIAL_R := 0.5 * STRIP_H # px, centre to corner: the octagon as tall as its strip
const DISC_MAX := 8.0         # px, a corner disc's radius at weight 1 (area by weight; a leading one reaches past the strip)
const STRIP_GAP := 3.0
const ROWS := 40              # texture rows per strip (share resolution: 1/40)
const TRAIL_S := 1.0          # s of the dot's trail
const TRAIL_DOTS := 10
const FONT_SIZE := 13
const LEAD_MARGIN := 0.02     # weight by which another expert must lead to take the lead at once
const LEAD_HOLD := 0.1        # s another expert must lead for to take it anyway

var sides: Array = []         # [{label, rows: Array (per frame: PackedFloat32Array or null), tex, lead}]
var experts := 0
var frame := 0
var dt := 0.02
const MODES := 3
var mode := 1                 # 0 none, 1 the wrestlers' bands (not props': drill dummies, ...), 2 every band
var shown: Array = []         # the sides drawn in this mode

static var _labels = null


static func start_mode() -> int:
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--gate="):
			return posmod(a.trim_prefix("--gate=").to_int(), MODES)
	return 1


## The installed expert atlas's captions ({"1": "...", ...}; {} without one), read once.
static func labels() -> Dictionary:
	if _labels == null:
		_labels = {}
		var path := ProjectSettings.globalize_path("res://").path_join("../runs/atlas/labels.json").simplify_path()
		if FileAccess.file_exists(path):
			var j = JSON.parse_string(FileAccess.get_file_as_string(path))
			if j is Dictionary and j.get("experts") is Dictionary:
				_labels = j["experts"]
	return _labels


## The leading expert per frame (-1 where `rows` has none), sticky: kept until another expert leads
## by LEAD_MARGIN, or has led for LEAD_HOLD (the lead changes often between near-equal weights),
## worked out frame by frame so scrubbing shows the same. Shared with body_stamina.gd's head dots.
static func sticky_lead(rows: Array, frame_dt: float) -> PackedInt32Array:
	var out := PackedInt32Array()
	out.resize(rows.size())
	var hold := maxi(1, roundi(LEAD_HOLD / maxf(frame_dt, 1e-3)))
	var lead := -1
	var rival := -1
	var since := 0
	for i in rows.size():
		var w = rows[i]
		if w == null:
			lead = -1
			out[i] = -1
			continue
		var top := 0
		for e in w.size():
			if w[e] > w[top]:
				top = e
		if lead < 0 or lead >= w.size():
			lead = top
		elif top != lead:
			since = since + 1 if top == rival else 1
			rival = top
			if w[top] - w[lead] >= LEAD_MARGIN or since >= hold:
				lead = top
				since = 0
		else:
			since = 0
		out[i] = lead
	return out


## Expert e's (0-based) caption, "" without one.
static func label(e: int) -> String:
	return str(labels().get(str(e + 1), ""))


## The colour of expert e (of n): hues evenly round OKLCh, Memphis-pastel, told apart.
static func colour(e: int, n: int) -> Color:
	return Color.from_ok_hsl(fposmod(0.03 + float(e) / maxf(n, 1), 1.0), 0.72, 0.70)


## False (and hidden) if `data` has no gate rows.
func setup(data: Dictionary, frame_dt: float) -> bool:
	sides.clear()
	experts = 0
	dt = maxf(frame_dt, 1e-3)
	for g in data.get("gate", []):
		var rows: Array = []
		for r in g.get("rows", []):
			if r is Array and r.size() > 0:
				rows.append(PackedFloat32Array(r))
				experts = maxi(experts, r.size())
			else:
				rows.append(null)
		var prefix := str(g.get("prefix", "?"))
		sides.append({"label": prefix.trim_suffix("_").to_upper(), "rows": rows, "tex": null,
			"prop": Style.is_prop(data, prefix)})
	for s in sides:
		s["tex"] = _strip_texture(s["rows"])
		s["lead"] = sticky_lead(s["rows"], dt)
	_pick()
	mouse_filter = Control.MOUSE_FILTER_PASS
	texture_filter = CanvasItem.TEXTURE_FILTER_NEAREST
	tooltip_text = ("The policy is %d experts, each proposing a whole action; every step a gate weighs\n" +
		"them (the weights add up to 1) and the wrestler does the weighted blend.\n" +
		"Bands: each step's weights stacked, expert 1 at the bottom.\n" +
		"Dial: a disc per expert, its area that expert's weight now; the dot sits at the\n" +
		"weights' centre (the middle: shared evenly; a corner: one expert has it all).\n" +
		"E: the wrestlers' bands, every band (props' too), none.") % experts
	if not labels().is_empty():
		var lines: Array = ["", "What each goes with (the expert atlas, runs/atlas/labels.json):"]
		for e in experts:
			lines.append("  %d: %s" % [e + 1, label(e)])
		tooltip_text += "\n".join(lines)
	queue_redraw()
	return not sides.is_empty()


func set_mode(m: int) -> void:
	mode = posmod(m, MODES)
	_pick()


## The sides this mode draws, the view's height for them, hidden when none.
func _pick() -> void:
	shown = [] if mode == 0 else sides.filter(func(s): return mode == 2 or not s["prop"])
	visible = not shown.is_empty()
	custom_minimum_size = Vector2(0, _strips_h())
	queue_redraw()


## The playhead at frame `i` (of the replay's frames).
func show_frame(i: int) -> void:
	if i != frame:
		frame = i
		queue_redraw()


## The strips' height (each side's strip and the gap under it), at the view's bottom; the dials sit
## over them, so the view is only as tall as the dials.
func _strips_h() -> float:
	return shown.size() * (STRIP_H + STRIP_GAP)


func _strip_texture(rows: Array) -> ImageTexture:
	var n := rows.size()
	if n == 0:
		return null
	var img := Image.create(n, ROWS, false, Image.FORMAT_RGBA8)
	img.fill(Color(0, 0, 0, 0))
	for x in n:
		var w = rows[x]
		if w == null:
			continue
		var acc := 0.0
		var y0 := 0
		for e in w.size():
			acc += w[e]
			var y1 := clampi(roundi(acc * ROWS), y0, ROWS)
			var c := colour(e, w.size())
			for y in range(y0, y1):
				img.set_pixel(x, ROWS - 1 - y, c)      # expert 1 at the bottom
			y0 = y1
	return ImageTexture.create_from_image(img)


func _draw() -> void:
	if shown.is_empty():
		return
	var f := Style.font(700)
	var w := size.x
	# strips, on the progress bar's time scale
	var y0 := size.y - _strips_h()
	var y := y0
	for s in shown:
		var r := Rect2(0, y, w, STRIP_H)
		draw_rect(r, Color(Style.GRAY_2, 0.5))
		if s["tex"] != null:
			draw_texture_rect(s["tex"], r, false)
		y += STRIP_H + STRIP_GAP
	var n: int = shown[0]["rows"].size()
	if n > 1:
		var x := clampf(float(frame) / (n - 1), 0.0, 1.0) * w
		draw_line(Vector2(x, y0 - 2.0), Vector2(x, y - STRIP_GAP + 2.0), Style.INK, 2.0)
	# each side's dial over the middle of its own strip, centred on it
	for k in shown.size():
		_draw_dial(shown[k], Vector2(0.5 * w - 80.0, y0 + k * (STRIP_H + STRIP_GAP) + 0.5 * STRIP_H), f)


func _draw_dial(s: Dictionary, c: Vector2, f: Font) -> void:
	var rows: Array = s["rows"]
	var E := experts
	if E < 2 or rows.is_empty():
		return
	var corners: Array = []
	for e in E:
		var a := -PI / 2.0 + TAU * e / E
		corners.append(c + DIAL_R * Vector2(cos(a), sin(a)))
	var poly := PackedVector2Array(corners)
	draw_colored_polygon(poly, Color(Style.PAPER, 0.85))
	poly.append(corners[0])
	draw_polyline(poly, Style.INK_SOFT, 1.0, true)
	for p in corners:
		draw_line(c, p, Color(Style.GRAY_3, 0.6), 1.0, true)
	var j := clampi(frame, 0, rows.size() - 1)
	var wnow = rows[j]
	# the trail (older first, smaller)
	var steps := maxi(1, roundi(TRAIL_S / dt / TRAIL_DOTS))
	for t in range(TRAIL_DOTS, 0, -1):
		var i := j - t * steps
		if i < 0 or rows[i] == null:
			continue
		var p := _centre(rows[i], corners, c)
		draw_circle(p, 0.6 + 1.0 * (1.0 - float(t) / TRAIL_DOTS), Color(Style.INK_SOFT, 0.8), true, -1.0, true)
	for e in E:
		var wt := 0.0 if wnow == null else float(wnow[e])
		var col := colour(e, E)
		if wt > 0.0:
			draw_circle(corners[e], DISC_MAX * sqrt(wt), col, true, -1.0, true)
		draw_circle(corners[e], DISC_MAX * sqrt(wt) if wt > 0.0 else 1.0, Style.INK, false, 1.0, true)
	if wnow != null:
		var p := _centre(wnow, corners, c)
		draw_circle(p, 2.5, Style.INK, true, -1.0, true)
		draw_circle(p, 2.5, Style.PAPER, false, 1.0, true)
	# beside it, the leading expert's caption (the atlas's) in white over the strip, nothing without one
	var leads: PackedInt32Array = s["lead"]
	var lead := leads[j] if j < leads.size() else -1
	if lead >= 0 and label(lead) != "":
		var at := Vector2(c.x + DIAL_R + DISC_MAX + 8.0, c.y + 0.35 * FONT_SIZE)
		draw_string(f, at, label(lead), HORIZONTAL_ALIGNMENT_LEFT, -1, FONT_SIZE, Color.WHITE)

func _centre(w, corners: Array, c: Vector2) -> Vector2:
	var p := Vector2.ZERO
	var tot := 0.0
	for e in mini(w.size(), corners.size()):
		p += float(w[e]) * (corners[e] - c)
		tot += float(w[e])
	return c + (p / tot if tot > 0.0 else Vector2.ZERO)
