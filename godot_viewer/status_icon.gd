extends Control
## The replay viewer's header icon, drawn (no image assets), in front of the title:
##   LIVE_TRAINING  ring  live view, and its rung is training right now (it pulses)
##   LIVE_IDLE      skull live view, but nothing is training: live.py keeps showing
##                        the last saved weights
##   REPLAY         star  not a live view (a replay file)
## replay_viewer.gd picks the state from live_status.json (scripts/live.py
## watch_ladder(), by the ladder's pid: sumo/ladder_pid.py).

const Style = preload("res://style.gd")

enum { NONE, LIVE_TRAINING, LIVE_IDLE, REPLAY }

const SIZE := 18.0

var state := NONE:
	set(v):
		if v != state:
			state = v
			visible = v != NONE
			tooltip_text = ["", "Live: training now", "Live: no training running", "Replay"][v]
			queue_redraw()
var t := 0.0


func _ready() -> void:
	custom_minimum_size = Vector2(SIZE, SIZE)
	size_flags_vertical = Control.SIZE_SHRINK_CENTER
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	visible = false


func _process(delta: float) -> void:
	if state == LIVE_TRAINING:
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
