extends Control
## What training knows about the policy in this replay (T toggles it):
##
##   card     (top left)  the run, how many steps it has trained, its ladder gate
##            evaluations against the gate, and the last PPO / rollout numbers
##            from TensorBoard, each with a sparkline over the whole run (a dot
##            marks where this policy was saved). Hover a row for what it means.
##   actions  (left)      the raw policy outputs (35; 32 in older replays) at the playhead, grouped as
##            in README "How a wrestler is controlled"; the body only uses
##            [-1, 1], so a bar past the dashed lines is clipped (and charged
##            for: the "bound" reward term). Below them, effort per effector.
##   reward   (bottom)    each step's reward stacked by term (gains up, costs
##            down) with the total as a line; and the critic's value estimate
##            V(s) against the discounted return actually collected from there.
##
## Data: the replay's "train" block and meta "training" (sumo/replay.py,
## sumo/train_info.py). Replays without them show only what they have.

const Style = preload("res://style.gd")

const LEFT := 22.0
const CARD_TOP := 92.0
const CARD_W := 320.0
const CHART_W := 560.0
const LEGEND_COLS := 4
const LEGEND_SEP := 8

const TERM_COLORS := {
	"task": Color("5cc49a"), "outcome": Color("5cc49a"), "fall": Color("2e2f45"),
	"leap": Color("ff9f6b"), "airborne": Color("ff6b8a"), "effort": Color("e8b93a"),
	"jerk": Color("6f9fe8"), "head": Color("a882d8"), "bound": Color("ff5f4a"),
}
const SPARE_COLORS := [Color("4fb3bf"), Color("c78b5a"), Color("8a8fa8"), Color("d26fb0")]

# what each scalar means, for hover text
const SCALARS := [
	["rollout/ep_rew_mean", "episode return", "%.0f", "Mean undiscounted return of recent training episodes (all workers, including rehearsal stages)."],
	["rollout/ep_len_mean", "episode length", "%.0f", "Mean steps per training episode (50 per second). Short = falling early."],
	["train/loss", "loss", "%.4f", "PPO's total loss: policy-gradient + value + entropy terms. Mostly useful for spotting blow-ups."],
	["train/value_loss", "value loss", "%.4f", "How far the critic's V(s) was from the returns, in normalised reward units. Rising = the task got harder to predict."],
	["train/entropy_loss", "entropy loss", "%.3f", "Minus the policy's entropy. Heading more negative = the policy is still exploring broadly; toward zero/positive = it's getting more certain."],
	["train/explained_variance", "explained var", "%.3f", "How much of the return variance the critic explains (1 = perfect, 0 = no better than a constant)."],
	["train/std", "action std", "%.3f", "Mean standard deviation of the Gaussian action noise. Falling = the policy is committing to its actions."],
	["train/approx_kl", "approx KL", "%.4f", "How far each update moved the policy. Much over ~0.02-0.05 means updates are large for PPO's clip range."],
	["train/clip_fraction", "clip fraction", "%.3f", "Share of samples whose probability ratio hit PPO's clip. High = updates pressing against the trust region."],
]

const ACTION_GROUPS := [
	["hand L", 0, 3], ["hand R", 3, 3], ["foot L", 6, 3], ["foot R", 9, 3], ["head", 12, 3],
	["effort", 15, 5], ["grip", 20, 2], ["twist", 22, 1], ["gaze", 23, 2], ["foot rot", 25, 6], ["pelvis", 31, 1],
	["walk", 32, 3],     # forward, left, turn for the step generator (absent in older replays)
]
const EFFECTORS := ["hand L", "hand R", "foot L", "foot R", "head"]

var train: Dictionary = {}
var training: Dictionary = {}
var dt := 0.02
var frame := 0
var card: PanelContainer
var actions: ActionBars
var reward_box: PanelContainer
var chart_cursors: Array = []
var legend_labels := {}     # term (or "total") -> its Label in the legend
var value_head: Label


func setup(data: Dictionary) -> void:
	set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	train = data.get("train", {})
	training = data.get("meta", {}).get("training", {})
	dt = data.get("dt", 0.02)
	var col := VBoxContainer.new()
	col.position = Vector2(LEFT, CARD_TOP)
	col.custom_minimum_size = Vector2(CARD_W, 0)
	col.add_theme_constant_override("separation", 10)
	col.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(col)
	if not training.is_empty():
		card = _card()
		col.add_child(card)
	if train.has("action"):
		col.add_child(_actions_panel())
	if train.has("reward"):
		reward_box = _reward_panel()
		add_child(reward_box)
		# bottom centre, above the progress bar and key hints
		reward_box.set_anchors_and_offsets_preset(Control.PRESET_CENTER_BOTTOM, Control.PRESET_MODE_MINSIZE, 58)
		reward_box.grow_horizontal = Control.GROW_DIRECTION_BOTH
		reward_box.grow_vertical = Control.GROW_DIRECTION_BEGIN


func update(t: float) -> void:
	var n: int = train.get("reward", []).size()
	if n == 0:
		return
	frame = clampi(int(round(t / dt)), 0, n - 1)
	var x := float(frame) / maxf(n - 1, 1)
	for c in chart_cursors:
		c.at = x
		c.queue_redraw()
	if actions:
		actions.frame = frame
		actions.queue_redraw()
	_update_legends()


# ---------------------------------------------------------------- the card
func _card() -> PanelContainer:
	var p := _panel()
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 3)
	col.mouse_filter = Control.MOUSE_FILTER_IGNORE
	p.add_child(col)
	col.add_child(Style.label("TRAINING", 10, Style.INK_SOFT, 800))
	col.add_child(Style.label(str(training.get("run", "?")), 16, Style.INK, 800))
	var steps = training.get("steps")
	var saved = training.get("saved")
	var sub := "%s  ·  %s" % [_steps_text(steps), str(training.get("file", ""))]
	if saved is float:
		sub += "  ·  saved %s" % Time.get_datetime_string_from_unix_time(int(saved) + _tz_offset(), true).substr(11, 5)
	col.add_child(Style.label(sub, 11, Style.INK_SOFT, 700))

	var evals: Array = training.get("evals", [])
	var gate = training.get("gate")
	if not evals.is_empty():
		col.add_child(_rule())
		var last: Dictionary = evals[-1]
		var metric: Array = training.get("gate_metric", [])
		var ok: bool = _gate_ok(last, gate, metric)
		var row := HBoxContainer.new()
		row.mouse_filter = Control.MOUSE_FILTER_PASS
		row.tooltip_text = "Ladder gate evaluations of this run (20 deterministic episodes each).\nLatest: %s" % \
			JSON.stringify(last)
		row.add_child(Style.label("gate success", 11, Style.INK_SOFT, 700))
		var sp := Control.new()
		sp.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		sp.mouse_filter = Control.MOUSE_FILTER_IGNORE
		row.add_child(sp)
		var txt := "%.2f" % float(last.get("success", 0.0))
		if gate is float:
			txt += " / %.2f" % gate
		var success_ok: bool = gate is float and float(last.get("success", 0.0)) >= gate
		row.add_child(Style.label(txt, 12, Color("2f9e6f") if success_ok else Style.CORAL.darkened(0.15), 800))
		col.add_child(row)
		if metric.size() == 2:
			# the rung's extra condition, e.g. mean track >= 0.5: the gate needs both
			var key := str(metric[0])
			var thr := float(metric[1])
			var mrow := HBoxContainer.new()
			mrow.mouse_filter = Control.MOUSE_FILTER_PASS
			mrow.tooltip_text = "The gate also needs the eval's mean %s %s %.2f." % [key, ">=" if thr >= 0.0 else "<=", absf(thr)]
			mrow.add_child(Style.label(key, 11, Style.INK_SOFT, 700))
			var msp := Control.new()
			msp.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			msp.mouse_filter = Control.MOUSE_FILTER_IGNORE
			mrow.add_child(msp)
			var mtxt := "%.2f" % float(last[key]) if last.has(key) else "—"
			mtxt += " / %s%.2f" % ["" if thr >= 0.0 else "≤ ", absf(thr)]
			var m_ok := _metric_ok(last, metric)
			mrow.add_child(Style.label(mtxt, 12, Color("2f9e6f") if m_ok else Style.CORAL.darkened(0.15), 800))
			col.add_child(mrow)
		var bars := EvalBars.new()
		bars.evals = evals
		bars.gate = gate if gate is float else -1.0
		bars.metric = metric
		bars.custom_minimum_size = Vector2(0, 28)
		bars.mouse_filter = Control.MOUSE_FILTER_IGNORE
		col.add_child(bars)

	var scalars: Dictionary = training.get("scalars", {})
	var history: Dictionary = training.get("history", {})
	if not scalars.is_empty():
		col.add_child(_rule())
	for s in SCALARS:
		if not scalars.has(s[0]):
			continue
		var row := HBoxContainer.new()
		row.add_theme_constant_override("separation", 8)
		row.mouse_filter = Control.MOUSE_FILTER_PASS
		row.tooltip_text = s[3]
		var name_l := Style.label(s[1], 11, Style.INK_SOFT, 700)
		name_l.custom_minimum_size = Vector2(92, 0)
		row.add_child(name_l)
		var val := Style.label(s[2] % float(scalars[s[0]]), 12, Style.INK, 800)
		val.custom_minimum_size = Vector2(64, 0)
		val.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
		row.add_child(val)
		var spark := Spark.new()
		spark.points = history.get(s[0], [])
		spark.mark_step = float(steps) if (steps is float or steps is int) else -1.0
		spark.custom_minimum_size = Vector2(0, 18)
		spark.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		spark.mouse_filter = Control.MOUSE_FILTER_IGNORE
		row.add_child(spark)
		col.add_child(row)
	return p


func _steps_text(steps) -> String:
	if steps is float or steps is int:
		return "%.1fM steps" % (float(steps) / 1e6)
	return "? steps"


func _tz_offset() -> int:
	return int(Time.get_time_zone_from_system().get("bias", 0)) * 60


# ---------------------------------------------------------------- actions
func _actions_panel() -> PanelContainer:
	var p := _panel()
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 4)
	col.mouse_filter = Control.MOUSE_FILTER_IGNORE
	p.add_child(col)
	var head := Style.label("ACTIONS", 10, Style.INK_SOFT, 800)
	head.mouse_filter = Control.MOUSE_FILTER_PASS
	head.tooltip_text = "Raw policy outputs this frame (range ±4, drawn to ±2; a black cap = beyond that). The body uses only [-1, 1]:\n" + \
		"a bar past the dashed line is clipped, and the reward's \"bound\" term charges for it.\n" + \
		"Below: effort per effector (0 = gentle, 1 = full force)."
	col.add_child(head)
	actions = ActionBars.new()
	actions.data = train["action"]
	actions.clip = float(train.get("action_clip", 1.0))
	actions.custom_minimum_size = Vector2(CARD_W - 28, 156)
	actions.mouse_filter = Control.MOUSE_FILTER_IGNORE
	col.add_child(actions)
	return p


# ---------------------------------------------------------------- reward charts
func _reward_panel() -> PanelContainer:
	var p := _panel()
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 4)
	col.mouse_filter = Control.MOUSE_FILTER_IGNORE
	p.add_child(col)

	var head := Style.label("REWARD PER STEP", 10, Style.INK_SOFT, 800)
	head.mouse_filter = Control.MOUSE_FILTER_PASS
	head.tooltip_text = "Each step's reward split into the stage's terms: gains stacked up, costs stacked down;\n" + \
		"the line is the total. Legend: value at the playhead (sum over the episode)."
	col.add_child(head)
	var stack := Stack.new()
	stack.terms = train.get("terms", {})
	stack.total = train["reward"]
	stack.colors = _term_colors(stack.terms.keys())
	stack.custom_minimum_size = Vector2(CHART_W, 56)
	stack.mouse_filter = Control.MOUSE_FILTER_IGNORE
	col.add_child(_with_cursor(stack))
	# Fixed-width cells in a fixed column count, so the legend never reflows as the
	# playhead values change length.
	var grid := GridContainer.new()
	grid.columns = LEGEND_COLS
	grid.add_theme_constant_override("h_separation", LEGEND_SEP)
	grid.add_theme_constant_override("v_separation", 0)
	grid.custom_minimum_size = Vector2(CHART_W, 0)
	grid.mouse_filter = Control.MOUSE_FILTER_IGNORE
	col.add_child(grid)
	grid.add_child(_legend_item("total", Style.INK))
	for k in stack.terms:
		grid.add_child(_legend_item(k, stack.colors[k]))

	if train.has("value"):
		var vh := Style.label("", 10, Style.INK_SOFT, 800)
		value_head = vh
		vh.mouse_filter = Control.MOUSE_FILTER_PASS
		vh.tooltip_text = "Purple: the critic's V(s), its estimate of the discounted return (γ = %s) from here.\n" % \
			str(train.get("gamma", 0.99)) + \
			"Gray: the discounted return the episode actually collected from here.\n" + \
			"They part at the end of a time-limited episode: the critic expects reward to keep coming."
		col.add_child(vh)
		var lines := Lines.new()
		lines.series = [[train["return_to_go"], Style.GRAY_3, 2.0], [train["value"], Color("8a5cd0"), 2.0]]
		lines.custom_minimum_size = Vector2(CHART_W, 34)
		lines.mouse_filter = Control.MOUSE_FILTER_IGNORE
		col.add_child(_with_cursor(lines))
	return p


## A colour swatch and a label the playhead keeps updated: "name +now (episode sum)".
func _legend_item(term: String, c: Color) -> Control:
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 4)
	row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	row.custom_minimum_size = Vector2((CHART_W - LEGEND_SEP * (LEGEND_COLS - 1)) / LEGEND_COLS, 0)
	var sw := ColorRect.new()
	sw.color = Color(c, 0.8)
	sw.custom_minimum_size = Vector2(8, 8)
	sw.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	sw.mouse_filter = Control.MOUSE_FILTER_IGNORE
	row.add_child(sw)
	var l := Style.label(term, 10, Style.INK_SOFT, 700)
	# Clip rather than grow, so a long value can't widen its column.
	l.clip_text = true
	l.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	l.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(l)
	legend_labels[term] = l
	return row


func _with_cursor(chart: Control) -> Control:
	var cur := Cursor.new()
	cur.set_anchors_preset(Control.PRESET_FULL_RECT)
	cur.mouse_filter = Control.MOUSE_FILTER_IGNORE
	chart.add_child(cur)
	chart_cursors.append(cur)
	return chart


func _term_colors(names: Array) -> Dictionary:
	var out := {}
	var spare := 0
	for n in names:
		if TERM_COLORS.has(n):
			out[n] = TERM_COLORS[n]
		else:
			out[n] = SPARE_COLORS[spare % SPARE_COLORS.size()]
			spare += 1
	return out


func _update_legends() -> void:
	var terms: Dictionary = train.get("terms", {})
	for k in legend_labels:
		var arr: Array = train["reward"] if k == "total" else terms[k]
		legend_labels[k].text = "%s %+.3f (%.1f)" % [k, float(arr[frame]), _sum(arr)]
	if value_head:
		var v := float(train["value"][frame])
		var g := float(train["return_to_go"][frame])
		value_head.text = "VALUE  V(s) %.1f   ·   RETURN COLLECTED %.1f   ·   ERROR %+.1f" % [v, g, v - g]


var _sums := {}
func _sum(arr: Array) -> float:
	var key := arr.hash()
	if not _sums.has(key):
		var s := 0.0
		for v in arr:
			s += float(v)
		_sums[key] = s
	return _sums[key]


func _panel() -> PanelContainer:
	var p := PanelContainer.new()
	p.add_theme_stylebox_override("panel", Style.with_shadow(Style.box(Style.PAPER, 20, Vector2(14, 12)), Vector2(0, 4), 0.08))
	p.mouse_filter = Control.MOUSE_FILTER_IGNORE
	return p


func _rule() -> Control:
	var r := ColorRect.new()
	r.color = Style.GRAY_2
	r.custom_minimum_size = Vector2(0, 1)
	r.mouse_filter = Control.MOUSE_FILTER_IGNORE
	return r


# ================================================================ drawing
## A sparkline of [[step, value], ...], with a dot at `mark_step`.
class Spark extends Control:
	var points: Array = []
	var mark_step := -1.0

	func _draw() -> void:
		if points.size() < 2:
			return
		var s0: float = points[0][0]
		var s1: float = points[-1][0]
		var lo := INF
		var hi := -INF
		for p in points:
			lo = minf(lo, p[1])
			hi = maxf(hi, p[1])
		if hi - lo < 1e-9:
			hi = lo + 1.0
		var pts := PackedVector2Array()
		for p in points:
			pts.append(_xy(p[0], p[1], s0, s1, lo, hi))
		draw_polyline(pts, Style.INK_SOFT, 1.5, true)
		if mark_step >= 0.0:
			var best: Array = points[0]
			for p in points:
				if p[0] <= mark_step:
					best = p
			draw_circle(_xy(best[0], best[1], s0, s1, lo, hi), 3.0, Style.CORAL)

	func _xy(s: float, v: float, s0: float, s1: float, lo: float, hi: float) -> Vector2:
		return Vector2((s - s0) / maxf(s1 - s0, 1.0) * size.x, size.y - 2.0 - (v - lo) / (hi - lo) * (size.y - 4.0))


## The ladder's gate on one evaluation: success at least `gate`, and the extra
## [key, threshold] condition if there is one (negative threshold = "at most").
static func _gate_ok(ev: Dictionary, gate, metric: Array) -> bool:
	return gate is float and float(ev.get("success", 0.0)) >= gate and _metric_ok(ev, metric)


static func _metric_ok(ev: Dictionary, metric: Array) -> bool:
	if metric.size() != 2:
		return true
	if not ev.has(metric[0]):
		return false
	var v := float(ev[metric[0]])
	var thr := float(metric[1])
	return v >= thr if thr >= 0.0 else v <= -thr


## One bar per ladder gate evaluation (success), with the gate as a dashed line;
## green only when the whole gate passed (extra condition included).
class EvalBars extends Control:
	var evals: Array = []
	var gate := -1.0
	var metric: Array = []

	func _draw() -> void:
		var n := evals.size()
		var w := minf(26.0, size.x / maxf(n, 1))
		for i in n:
			var s := float(evals[i].get("success", 0.0))
			var h := s * (size.y - 2.0)
			var ok := gate >= 0.0 and s >= gate and _metric_ok(evals[i])
			draw_rect(Rect2(i * w + 2.0, size.y - h, w - 4.0, h), Color("5cc49a") if ok else Style.PEACH)
		if gate >= 0.0:
			var y := size.y - gate * (size.y - 2.0)
			draw_dashed_line(Vector2(0, y), Vector2(size.x, y), Style.INK_SOFT, 1.0, 4.0)

	# same as the outer _metric_ok (inner classes can't reach the outer script's statics)
	func _metric_ok(ev: Dictionary) -> bool:
		if metric.size() != 2:
			return true
		if not ev.has(metric[0]):
			return false
		var v := float(ev[metric[0]])
		var thr := float(metric[1])
		return v >= thr if thr >= 0.0 else v <= -thr


## Vertical lines that follow the playhead (redrawn every frame on their own,
## so the charts under them draw once).
class Cursor extends Control:
	var at := 0.0

	func _draw() -> void:
		var x := at * size.x
		draw_line(Vector2(x, 0), Vector2(x, size.y), Style.INK, 1.5)


## Stacked reward terms: gains up from zero, costs down, total as a line.
class Stack extends Control:
	var terms: Dictionary = {}
	var total: Array = []
	var colors: Dictionary = {}

	func _draw() -> void:
		var n := total.size()
		if n < 2:
			return
		var up := PackedFloat32Array()
		var down := PackedFloat32Array()
		up.resize(n)
		down.resize(n)
		var hi := 0.0
		var lo := 0.0
		for i in n:
			var u := 0.0
			var d := 0.0
			for k in terms:
				var v := float(terms[k][i])
				if v > 0.0:
					u += v
				else:
					d += v
			hi = maxf(hi, maxf(u, float(total[i])))
			lo = minf(lo, minf(d, float(total[i])))
		if hi - lo < 1e-6:
			hi = lo + 1.0
		var zero := _y(0.0, lo, hi)
		draw_line(Vector2(0, zero), Vector2(size.x, zero), Style.GRAY_2, 1.0)
		# one filled band per term, stacked
		var base_up := PackedFloat32Array()
		var base_down := PackedFloat32Array()
		base_up.resize(n)
		base_down.resize(n)
		for k in terms:
			var top := PackedVector2Array()
			var bottom := PackedVector2Array()
			var any := false
			for i in n:
				var v := float(terms[k][i])
				var x := float(i) / (n - 1) * size.x
				var b: float = base_up[i] if v > 0.0 else base_down[i]
				bottom.append(Vector2(x, _y(b, lo, hi)))
				top.append(Vector2(x, _y(b + v, lo, hi)))
				if v > 0.0:
					base_up[i] += v
				else:
					base_down[i] += v
				any = any or absf(v) > 1e-6
			if not any:
				continue
			_band(top, bottom, Color(colors.get(k, Style.GRAY_3), 0.55))
		var line := PackedVector2Array()
		for i in n:
			line.append(Vector2(float(i) / (n - 1) * size.x, _y(float(total[i]), lo, hi)))
		draw_polyline(line, Style.INK, 1.5, true)
		var f := Style.font(700)
		draw_string(f, Vector2(2, 10), "%+.2f" % hi, HORIZONTAL_ALIGNMENT_LEFT, -1, 9, Style.INK_SOFT)
		draw_string(f, Vector2(2, size.y - 1), "%+.2f" % lo, HORIZONTAL_ALIGNMENT_LEFT, -1, 9, Style.INK_SOFT)

	## A band between two polylines, as triangle pairs. Quads can collapse to a
	## triangle with a repeated vertex (term is zero at one end) or twist into a
	## bowtie (term changes sign), and the triangulator rejects both; single
	## triangles never need triangulating, so just skip the zero-area ones.
	func _band(top: PackedVector2Array, bottom: PackedVector2Array, c: Color) -> void:
		for i in top.size() - 1:
			_tri(bottom[i], top[i], top[i + 1], c)
			_tri(bottom[i], top[i + 1], bottom[i + 1], c)

	func _tri(a: Vector2, b: Vector2, d: Vector2, c: Color) -> void:
		if absf((b - a).cross(d - a)) < 0.05:
			return
		draw_primitive(PackedVector2Array([a, b, d]), PackedColorArray([c, c, c]), PackedVector2Array())

	func _y(v: float, lo: float, hi: float) -> float:
		return size.y - (v - lo) / (hi - lo) * size.y


## Plain lines on a shared scale: series = [[values, colour, width], ...].
class Lines extends Control:
	var series: Array = []

	func _draw() -> void:
		var lo := INF
		var hi := -INF
		for s in series:
			for v in s[0]:
				lo = minf(lo, float(v))
				hi = maxf(hi, float(v))
		if hi - lo < 1e-6:
			hi = lo + 1.0
		for s in series:
			var vals: Array = s[0]
			var pts := PackedVector2Array()
			for i in vals.size():
				pts.append(Vector2(float(i) / maxf(vals.size() - 1, 1) * size.x,
					size.y - (float(vals[i]) - lo) / (hi - lo) * size.y))
			draw_polyline(pts, s[1], s[2], true)
		var f := Style.font(700)
		draw_string(f, Vector2(2, 10), "%.0f" % hi, HORIZONTAL_ALIGNMENT_LEFT, -1, 9, Style.INK_SOFT)
		draw_string(f, Vector2(2, size.y - 1), "%.0f" % lo, HORIZONTAL_ALIGNMENT_LEFT, -1, 9, Style.INK_SOFT)


## The raw actions at `frame` as bars around zero (±4 full scale), dashed
## lines at the clip, grouped and labelled; then effort per effector.
class ActionBars extends Control:
	var data: Array = []
	var clip := 1.0
	var frame := 0
	const LIMIT := 2.0       # full scale; anything beyond gets a cap mark
	const BARS_H := 84.0

	func _draw() -> void:
		if data.is_empty():
			return
		var a: Array = data[clampi(frame, 0, data.size() - 1)]
		var f := Style.font(700)
		var n := a.size()
		var gap := 3.0           # extra space between groups
		var groups: Array = ACTION_GROUPS.filter(func(g): return g[1] + g[2] <= n)
		var bw := (size.x - gap * (groups.size() - 1)) / n
		var mid := BARS_H / 2.0
		var scale := (BARS_H / 2.0 - 2.0) / LIMIT
		draw_line(Vector2(0, mid), Vector2(size.x, mid), Style.GRAY_2, 1.0)
		for sgn in [-1.0, 1.0]:
			var y: float = mid - sgn * clip * scale
			draw_dashed_line(Vector2(0, y), Vector2(size.x, y), Style.GRAY_3, 1.0, 3.0)
		var x := 0.0
		var sat := 0
		for gi in groups.size():
			var g: Array = groups[gi]
			var gx := x
			for j in g[2]:
				var v := float(a[g[1] + j])
				var over := absf(v) > clip
				sat += 1 if over else 0
				var h := clampf(v, -LIMIT, LIMIT) * scale
				var r := Rect2(x + 1.0, mid - maxf(h, 0.0), bw - 2.0, absf(h))
				draw_rect(r, Style.CORAL if over else (Style.SKY.darkened(0.15) if gi % 2 == 0 else Style.MINT.darkened(0.15)))
				if absf(v) > LIMIT:      # off the scale
					var cy := mid - signf(v) * (BARS_H / 2.0 - 1.0)
					draw_line(Vector2(x, cy), Vector2(x + bw, cy), Style.INK, 2.0)
				x += bw
			# labels alternate between two rows so neighbours don't collide
			var ly := BARS_H + (10.0 if gi % 2 == 0 else 20.0)
			draw_line(Vector2(gx + 1, BARS_H + 1), Vector2(x - 1, BARS_H + 1), Style.GRAY_3, 1.0)
			draw_string(f, Vector2(gx, ly), g[0], HORIZONTAL_ALIGNMENT_LEFT, -1, 8, Style.INK_SOFT)
			x += gap
		draw_string(f, Vector2(size.x - 120, 9), "%d / %d clipped" % [sat, n], HORIZONTAL_ALIGNMENT_RIGHT, 120, 9,
			Style.CORAL.darkened(0.2) if sat > 0 else Style.INK_SOFT)
		# effort per effector, 0..1 (actions 15-19 mapped from [-1, 1])
		var ey := BARS_H + 30.0
		var ew := size.x / 5.0
		for e in 5:
			var v := clampf(0.5 * (float(a[15 + e]) + 1.0), 0.0, 1.0)
			var bx := e * ew
			draw_rect(Rect2(bx + 2, ey, ew - 4, 10), Style.GRAY_1)
			draw_rect(Rect2(bx + 2, ey, (ew - 4) * v, 10), Style.BUTTER.darkened(0.1))
			draw_string(f, Vector2(bx + 2, ey + 24), "%s %.2f" % [EFFECTORS[e], v],
				HORIZONTAL_ALIGNMENT_LEFT, ew - 4, 9, Style.INK_SOFT)
