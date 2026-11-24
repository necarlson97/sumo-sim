extends Node3D
## The run rung's speed over the wrestler's head: the hips' planar speed in m/s,
## large, in ink, and under it the speed the stage asks for ("of 3.0"), in the
## gyoji's robe colour (the stage's ask, as the referee's). The actual speed turns
## green within GOOD_WITHIN of the ask, red past BAD_PAST off it, ink between.
## Hidden while nothing is asked (a lead-in).
##
## From the replay's "speed" (sumo/replay.py, Stage.speed_readout): {body (the
## head), speed (per frame, [asked, actual] m/s, null = nothing asked)}.

const Style = preload("res://style.gd")

const LIFT := 0.78            # m over the head body's origin: above the alert icons
const GOOD := Color("4fc46a")
const BAD := Color("ff5f4a")
const GOOD_WITHIN := 0.15     # x the ask (at least 0.1 m/s)
const BAD_PAST := 0.4

var dt := 0.02
var rows: Array = []
var head: Node3D
var big: Label3D
var small: Label3D


func _label(size: int, colour: Color, prio: int) -> Label3D:
	var l := Label3D.new()
	l.font = Style.font(800)
	l.font_size = size
	l.pixel_size = 0.004
	l.modulate = colour
	l.outline_size = 12
	l.outline_modulate = Style.PAPER
	l.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	l.no_depth_test = true
	l.render_priority = prio + 1
	l.outline_render_priority = prio
	l.visible = false
	add_child(l)
	return l


## False if the replay has no speed readout (then nothing is built).
func setup(data: Dictionary, bodies: Array, robe: Color) -> bool:
	var s = data.get("speed")
	if not s is Dictionary:
		return false
	dt = data["dt"]
	rows = s["speed"]
	head = bodies[int(s["body"])]
	big = _label(44, Style.INK, 12)
	big.vertical_alignment = VERTICAL_ALIGNMENT_BOTTOM
	small = _label(26, robe.darkened(0.25), 12)
	small.vertical_alignment = VERTICAL_ALIGNMENT_TOP
	return true


## [asked, actual] at t, or null.
func _row(t: float):
	if rows.is_empty():
		return null
	var f := maxf(t, 0.0) / dt
	var i := clampi(int(f), 0, rows.size() - 1)
	var j := mini(i + 1, rows.size() - 1)
	var a = rows[i]
	var b = rows[j]
	if a == null or b == null:
		return a if f - i < 0.5 else b
	var k := f - i
	return [lerpf(a[0], b[0], k), lerpf(a[1], b[1], k)]


func update(t: float) -> void:
	if head == null:
		return
	var r = _row(t)
	big.visible = r != null
	small.visible = r != null
	if r == null:
		return
	var ask: float = r[0]
	var v: float = r[1]
	var at := head.global_position + Vector3(0, LIFT, 0)
	big.global_position = at
	small.global_position = at
	big.text = "%.1f m/s" % v
	small.text = "of %.1f" % ask
	var err := absf(v - ask)
	var good := maxf(GOOD_WITHIN * ask, 0.1)
	var bad := maxf(BAD_PAST * ask, 0.3)
	if err <= good:
		big.modulate = GOOD.darkened(0.2)
	elif err >= bad:
		big.modulate = BAD.darkened(0.1)
	else:
		big.modulate = Style.INK
