extends Control
## A small round dial seen from above, the wrestler's forward up and their left
## on our left (like the walk pad and the footprints), showing what the policy
## senses in its heading frame. Two kinds:
##
##   "balance"  in white (quiet on the pale face), centred on the overall
##              centre of pressure (where the soles push; unmarked): a dot for
##              the centre of mass over the ground and a ring for the capture
##              point (where a step would stop the body), joined by a line.
##              Standing still they sit together; a lean moves the dot, a
##              stumble sends the ring out. The rim is BALANCE_REACH away.
##   "ring"     the dohyo, its centre at the dial's centre and turned so the
##              wrestler faces up: the straw bales as a circle, the wrestler a
##              dot with a tick ahead, and the opponent (if any) a grey dot with
##              a tick their way.
##
## Anything past the dial's rim sits on the rim, faded (and without its tick). Data: the replay's
## "faces" entry "balance" / "ring" (SumoEnv._radar_rows), per frame.

const R := 7.0                  # dial radius, px
const OUTLINE := 1.2
const BALANCE_REACH := 0.4      # m from the centre of pressure to the rim
const RING_MARGIN := 1.2        # the dial reaches this many ring radii
const DOT := 1.35               # px
const TICK := 2.6               # px, heading ticks
const OPPONENT := Color(0.55, 0.55, 0.6)

var kind := "balance"
var series: Array = []
var ring_r := 2.275             # m, the replay's "ring_radius"
var row: Array = []
var fill := Color.WHITE         # the dial's face
var rim := Color.WHITE          # its outline
var mark := Color.WHITE         # the wrestler's marks (their colour)
var faint := Color.WHITE        # reference lines


static func has_data(frames_log: Array) -> bool:
	return not frames_log.is_empty() and (frames_log[0] as Array).size() >= 7


func setup(dial_kind: String, frames_log: Array, skin: Color, outline: Color, ring_radius := 2.275) -> void:
	kind = dial_kind
	series = frames_log
	ring_r = ring_radius
	mark = skin
	fill = skin.lerp(Color.WHITE, 0.9)
	faint = skin.lerp(Color.WHITE, 0.6)
	if kind == "balance":
		mark = Color.WHITE      # subtle on purpose: white on the near-white face
	rim = outline
	size = Vector2.ONE * 2.0 * (R + OUTLINE)
	custom_minimum_size = size
	mouse_filter = Control.MOUSE_FILTER_PASS
	tooltip_text = " "      # non-empty, so _get_tooltip is asked
	set_frame(0)


func set_frame(i: int) -> void:
	if series.is_empty():
		return
	row = series[clampi(i, 0, series.size() - 1)]
	queue_redraw()


## A heading-frame offset (m; x forward, y left) on the dial, `reach` m to the
## rim; and whether it had to be pulled in to the rim.
func _at(p: Vector2, reach: float) -> Array:
	var s := Vector2(-p.y, -p.x) * (R / reach)
	var inside := s.length() <= R - DOT
	if not inside:
		s = s.normalized() * (R - DOT)
	return [size / 2.0 + s, inside]


func _dot(a: Array, c: Color) -> void:
	draw_circle(a[0], DOT, c if a[1] else Color(c, 0.4), true, -1.0, true)


## A heading tick from dot `a` along `dir` (dial px, unit), unless it is on the rim.
func _tick(a: Array, dir: Vector2, c: Color) -> void:
	if a[1]:
		draw_line(a[0], a[0] + dir * TICK, c, 0.8, true)


func _draw() -> void:
	var mid := size / 2.0
	draw_circle(mid, R + OUTLINE, rim, true, -1.0, true)
	draw_circle(mid, R, fill, true, -1.0, true)
	if row.is_empty():
		return
	if kind == "balance":
		var cop := Vector2(row[4], row[5])
		var com := _at(Vector2(row[0], row[1]) - cop, BALANCE_REACH)
		var cp := _at(Vector2(row[2], row[3]) - cop, BALANCE_REACH)
		draw_line(com[0], cp[0], mark, 0.8, true)
		draw_circle(cp[0], DOT + 0.25, mark if cp[1] else Color(mark, 0.4), false, 0.8, true)
		_dot(com, mark)
	else:
		var reach := ring_r * RING_MARGIN
		draw_arc(mid, R / RING_MARGIN, 0.0, TAU, 40, faint, 0.95, true)
		var centre := Vector2(row[0], row[1])
		if row[6] > 0.5:
			var opp := _at(Vector2(row[2], row[3]) - centre, reach)
			var face := Vector2(-float(row[5]), -float(row[4]))
			_tick(opp, face, OPPONENT)
			_dot(opp, OPPONENT)
		var me := _at(-centre, reach)
		_tick(me, Vector2(0, -1), mark)
		_dot(me, mark)


func _get_tooltip(_at_px: Vector2) -> String:
	if row.is_empty():
		return ""
	if kind == "balance":
		var cop := Vector2(row[4], row[5])
		var s := "Balance (from the centre of pressure%s)\n" % ("" if row[6] > 0.5 else ": no foot down, from the waist")
		s += "Centre of mass  %s\n" % _offset(Vector2(row[0], row[1]) - cop)
		s += "Capture point  %s" % _offset(Vector2(row[2], row[3]) - cop)
		return s
	var centre := Vector2(row[0], row[1])
	var s := "Dohyo  %.2f m to the edge" % (ring_r - centre.length())
	if centre.length() > ring_r:
		s = "Dohyo  outside it, %.2f m past the edge" % (centre.length() - ring_r)
	if row[6] > 0.5:
		var opp := Vector2(row[2], row[3])
		s += "\nOpponent  %.2f m away, %s" % [opp.length(), _offset(opp, false)]
	return s


## "12 cm ahead, 3 cm left" for a heading-frame offset (m).
func _offset(p: Vector2, cm := true) -> String:
	var parts := []
	for k in 2:
		var v := p[k]
		var word: String = (["ahead", "behind"] if k == 0 else ["left", "right"])[0 if v >= 0.0 else 1]
		if cm:
			parts.append("%d cm %s" % [roundi(absf(v) * 100.0), word])
		elif absf(v) >= 0.05:
			parts.append(word)
	return ", ".join(parts) if not parts.is_empty() else "here"
