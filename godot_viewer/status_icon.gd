extends Control
## The replay viewer's header icon, drawn (no image assets), in front of the title:
##   LIVE_TRAINING  ring  live view, and its rung is training right now (it pulses)
##   LIVE_IDLE      skull live view, but nothing is training: live.py keeps showing
##                        the last saved weights
##   REPLAY         star  not a live view (a replay file)
##   LIVE_BUSY      hourglass  live view, its run not training, but evals are running
##                        (an A/B's, the ladder's gate evals, probe.py: live_status.json "jobs",
##                        sumo/ladder_pid.py job()); `detail` lists them in the tooltip
##   LIVE_HUNG      stopped clock  live view, its run's train.py (or the ladder) alive but making no
##                        progress: no heartbeat for 10 min (live_status.json "stalled", sumo/hang_watch.py;
##                        the ladder kills such a chunk at 20 min and runs it again); `detail` says since when
## replay_viewer.gd picks the state from live_status.json (scripts/live.py
## watch_ladder(), by the ladder's pid: sumo/ladder_pid.py).

const Style = preload("res://style.gd")

enum { NONE, LIVE_TRAINING, LIVE_IDLE, REPLAY, LIVE_BUSY, LIVE_HUNG }

const SIZE := 18.0

var state := NONE:
	set(v):
		if v != state:
			state = v
			visible = v != NONE
			_tip()
			queue_redraw()
var detail := "":            # LIVE_BUSY: what is running, a line each; LIVE_HUNG: what is silent, since when
	set(v):
		if v != detail:
			detail = v
			_tip()
var t := 0.0


func _ready() -> void:
	custom_minimum_size = Vector2(SIZE, SIZE)
	size_flags_vertical = Control.SIZE_SHRINK_CENTER
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	visible = false


func _tip() -> void:
	tooltip_text = ["", "Live: training now", "Live: no training running", "Replay",
		"Live: not training, evaluating", "Live: training looks hung (no progress)"][state]
	if (state == LIVE_BUSY or state == LIVE_HUNG) and detail != "":
		tooltip_text += "\n" + detail


func _process(delta: float) -> void:
	if state == LIVE_TRAINING or state == LIVE_BUSY:
		t += delta
		queue_redraw()


func _draw() -> void:
	var c := Vector2(SIZE, SIZE) / 2.0
	match state:
		LIVE_TRAINING:
			var pulse := 0.5 + 0.5 * sin(t * TAU / 1.6)
			draw_circle(c, SIZE * (0.36 + 0.12 * pulse), Color(Style.MINT, 0.45 * (1.0 - pulse)))
			draw_circle(c, SIZE * 0.36, Style.MINT)
			draw_arc(c, SIZE * 0.36, 0.0, TAU, 32, Style.INK, 2.0, true)
		LIVE_IDLE:
			_draw_skull(c)
		LIVE_BUSY:
			_draw_hourglass(c)
		LIVE_HUNG:
			_draw_stopped_clock(c)
		REPLAY:
			var pts := PackedVector2Array()
			for i in 10:
				var a := -PI / 2.0 + i * PI / 5.0
				pts.append(c + Vector2(cos(a), sin(a)) * SIZE * (0.5 if i % 2 == 0 else 0.22) + Vector2(0, 0.8))
			draw_colored_polygon(pts, Style.BUTTER)
			pts.append(pts[0])
			draw_polyline(pts, Style.INK, 1.5, true)


func _draw_skull(c: Vector2) -> void:
	var bone := Style.GRAY_1
	var r := SIZE * 0.38
	var head := c + Vector2(0, -SIZE * 0.07)
	var jaw := Rect2(c.x - r * 0.6, head.y + r * 0.45, r * 1.2, r * 0.75)
	# outline first (slightly larger shapes in ink), then the bone over it
	draw_circle(head, r + 1.2, Style.INK)
	draw_rect(jaw.grow(1.2), Style.INK)
	draw_circle(head, r, bone)
	draw_rect(jaw, bone)
	for s in [-1.0, 1.0]:
		draw_circle(head + Vector2(s * r * 0.42, r * 0.12), r * 0.27, Style.INK)
	draw_colored_polygon(PackedVector2Array([head + Vector2(0, r * 0.42), head + Vector2(-r * 0.13, r * 0.68),
		head + Vector2(r * 0.13, r * 0.68)]), Style.INK)
	for i in 3:     # teeth gaps
		var x := jaw.position.x + jaw.size.x * (i + 1) / 4.0
		draw_line(Vector2(x, jaw.position.y + jaw.size.y * 0.35), Vector2(x, jaw.end.y), Style.INK, 1.2)


## An hourglass that turns over every few seconds (crisp, no sand animation: the turn says it's alive).
func _draw_hourglass(c: Vector2) -> void:
	var period := 3.0
	var ph := fmod(t, period) / period
	var turn := smoothstep(0.8, 1.0, ph) * PI       # held, then flipped over
	var w := SIZE * 0.3
	var h := SIZE * 0.4
	var rot := Transform2D(turn, c)
	var top := PackedVector2Array([Vector2(-w, -h), Vector2(w, -h), Vector2(0, 0)])
	var bot := PackedVector2Array([Vector2(0, 0), Vector2(w, h), Vector2(-w, h)])
	# sand: most of it in the bottom bulb, a little left on top
	var sand_top := PackedVector2Array([Vector2(-w * 0.35, -h * 0.35), Vector2(w * 0.35, -h * 0.35), Vector2(0, 0)])
	var sand_bot := PackedVector2Array([Vector2(-w * 0.7, h * 0.3), Vector2(w * 0.7, h * 0.3), Vector2(w, h), Vector2(-w, h)])
	for poly in [top, bot]:
		draw_colored_polygon(rot * poly, Style.PAPER)
	for poly in [sand_top, sand_bot]:
		draw_colored_polygon(rot * poly, Style.BUTTER)
	for poly in [top, bot]:
		var p: PackedVector2Array = rot * poly
		p.append(p[0])
		draw_polyline(p, Style.INK, 1.5, true)
	for y in [-h, h]:       # the end caps
		draw_line(rot * Vector2(-w * 1.25, y), rot * Vector2(w * 1.25, y), Style.INK, 2.0, true)


## A stopped clock: coral face, hands frozen, a still (no animation: nothing is moving).
func _draw_stopped_clock(c: Vector2) -> void:
	var r := SIZE * 0.42
	draw_circle(c, r + 1.0, Style.INK)
	draw_circle(c, r - 0.5, Style.CORAL)
	for i in 4:      # ticks at 12, 3, 6, 9
		var d := Vector2.from_angle(i * PI / 2.0)
		draw_line(c + d * r * 0.72, c + d * r * 0.92, Style.INK, 1.2, true)
	draw_line(c, c + Vector2.from_angle(-PI / 2.0) * r * 0.72, Style.INK, 1.6, true)          # minute hand at 12
	draw_line(c, c + Vector2.from_angle(-PI / 2.0 + PI / 6.0) * r * 0.5, Style.INK, 2.0, true)  # hour hand at 1
	draw_circle(c, 1.3, Style.INK)
