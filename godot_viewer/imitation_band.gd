extends Control
## The imitation band, just over the progress bar (replay_viewer.gd): which imitation
## source shaped each step of the learner's actions (the "train" "imitate" rows' "src",
## sumo/env.py tag_src), one colour each (imitation_sources.gd), on the progress bar's time
## scale. A row of several sources ("intent+pace") is split into that many thin rows; a
## DAgger label (k 0) is drawn at LABEL_ALPHA, a helped step solid. Over the playhead, the
## row now in words ("rise pace · label w 1"). Hover for the legend. Hidden when the replay
## has no rows with a source (before 2026-12-04, or nothing imitated).

const Style = preload("res://style.gd")
const Sources = preload("res://imitation_sources.gd")

const STRIP_H := 6.0
const TEXT_H := 15.0
const FONT_SIZE := 11
const LABEL_ALPHA := 0.55

var rows: Array = []          # per frame: [[src, ...], helped] or null
var at := 0.0                 # the playhead, 0..1
var now := ""                 # the row at the playhead, in words
var _legend := ""


## False (and hidden) if `data` has no imitation rows with a source.
func setup(data: Dictionary) -> bool:
	rows.clear()
	var imi = data.get("train", {}).get("imitate", [])
	var seen := {}
	var any := false
	if imi is Array:
		for r in imi:
			var names := Sources.split(r)
			if names.is_empty():
				rows.append(null)
				continue
			any = true
			for n in names:
				seen[n] = true
			rows.append([names, float(r.get("k", 0.0)) > 0.0, Sources.describe(r)])
	visible = any
	custom_minimum_size = Vector2(0, TEXT_H + STRIP_H)
	mouse_filter = Control.MOUSE_FILTER_PASS
	var lines: Array = ["imitation per step (solid: helped, carried out; pale: a DAgger label)"]
	for n in seen:
		lines.append("  %s: %s" % [n, Sources.name(n)])
	_legend = "\n".join(lines)
	tooltip_text = _legend
	queue_redraw()
	return any


## The playhead at frame `i` (of the replay's frames).
func show_frame(i: int) -> void:
	if rows.is_empty():
		return
	var j := clampi(i, 0, rows.size() - 1)
	var r = rows[j]
	var t: String = "" if r == null else r[2]
	var x := float(j) / maxf(rows.size() - 1, 1)
	if t != now or absf(x - at) > 1e-4:
		now = t
		at = x
		queue_redraw()


func _draw() -> void:
	var n := rows.size()
	if n == 0:
		return
	var w := size.x
	var y0 := size.y - STRIP_H
	draw_rect(Rect2(0, y0, w, STRIP_H), Color(Style.GRAY_2, 0.5))
	var step := w / maxf(n - 1, 1)
	# runs of identical rows as one rect each
	var i := 0
	while i < n:
		var r = rows[i]
		var j := i + 1
		while j < n and _same(rows[j], r):
			j += 1
		if r != null:
			var names: Array = r[0]
			var h := STRIP_H / names.size()
			var x0 := maxf(0.0, (i - 0.5) * step)
			var x1 := minf(w, (j - 0.5) * step)
			for k in names.size():
				var c := Sources.colour(str(names[k]))
				c.a = 1.0 if r[1] else LABEL_ALPHA
				draw_rect(Rect2(x0, y0 + k * h, maxf(x1 - x0, 1.0), h), c)
		i = j
	if now != "":
		var f := Style.font(700)
		var tw := f.get_string_size(now, HORIZONTAL_ALIGNMENT_LEFT, -1, FONT_SIZE).x
		var x := clampf(at * w - 0.5 * tw, 0.0, maxf(w - tw, 0.0))
		draw_string(f, Vector2(x, y0 - 4.0), now, HORIZONTAL_ALIGNMENT_LEFT, -1, FONT_SIZE, Style.INK_SOFT)


func _same(a, b) -> bool:
	if a == null or b == null:
		return a == null and b == null
	return a[0] == b[0] and a[1] == b[1]
