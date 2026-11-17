extends Control
## Both soles seen from above (and behind, like the walk pad: the wrestler's
## left foot on our left, toes up), each with a dot at its centre of pressure.
## The footprint (assets/icons/foot.png, a left foot; mirrored for the right)
## fills with a soft shade of the wrestler's colour as the foot takes weight,
## paler still in the air; the white dot grows with the load. The sim's sole
## is a box, so its centre of pressure is often at a corner: the box's square (u along it, v across) is
## squashed onto an ellipse that sits inside the footprint, corners onto its rim.
## Data: the replay's "faces" entry "feet" (SumoEnv._sole_pressure), per frame
## [load, u, v] for the left foot then the right.

const DirPad = preload("res://dir_pad.gd")

const ICON := 22.0              # footprint art size, px (the art is square)
const PAD := 0.08               # icon_tint.gdshader's pad, a share of the art per side
const GAP := -11.0             # between the two icons' boxes (the art's empty sides overlap)
## where u, v land in the left foot's art (uv, 0..1): the ellipse's centre and
## half axes, inside the footprint's sole (below the toes)
const SOLE_C := Vector2(0.47, 0.58)
const SOLE_R := Vector2(0.15, 0.33)
const DOWN_FADE := 0.75         # a loaded footprint: the wrestler's colour this far to white
const AIR_FADE := 0.9           # one in the air
const FULL_LOAD := 0.3          # x body weight at which a footprint is fully filled
const DOT_MIN := 1.2            # dot radius, px, at a light touch ..
const DOT_MAX := 2.5            # .. and at a full body weight
## a short trail: the dots of this many recorded frames (this one and the ones
## just before), the oldest drawn at TRAIL_FADE opacity, newer ones up to full
const TRAIL := 4
const TRAIL_FADE := 0.3
const AIR := 0.02               # below this load the foot counts as in the air

var series: Array = []          # per frame [load_l, u_l, v_l, load_r, u_r, v_r]
var down := Color.WHITE
var air := Color.WHITE
var line := Color.WHITE
var feet: Array = []            # left, right TextureRects
var now: Array = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
var frame := 0
var _dots: Control


func setup(feet_log: Array, skin: Color, outline: Color) -> void:
	series = feet_log
	down = skin.lerp(Color.WHITE, DOWN_FADE)
	air = skin.lerp(Color.WHITE, AIR_FADE)
	line = outline
	var box := ICON * (1.0 + 2.0 * PAD)
	size = Vector2(2.0 * box + GAP, box)
	custom_minimum_size = size
	mouse_filter = Control.MOUSE_FILTER_PASS
	tooltip_text = " "      # non-empty, so _get_tooltip is asked
	var tex := DirPad.icon("foot")
	for k in 2:
		var r := TextureRect.new()
		r.texture = tex
		r.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
		r.size = Vector2(box, box)
		r.position = Vector2(k * (box + GAP), 0)
		r.flip_h = k == 1
		r.mouse_filter = Control.MOUSE_FILTER_IGNORE
		r.texture_filter = CanvasItem.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS
		var m := ShaderMaterial.new()
		m.shader = load("res://icon_tint.gdshader")
		m.set_shader_parameter("outline_color", line)
		r.material = m
		add_child(r)
		feet.append(r)
	_dots = Control.new()
	_dots.size = size
	_dots.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_dots.draw.connect(_draw_dots)
	add_child(_dots)
	set_frame(0)


static func has_data(feet_log: Array) -> bool:
	return not feet_log.is_empty() and (feet_log[0] as Array).size() >= 6


func set_frame(i: int) -> void:
	if series.is_empty():
		return
	frame = clampi(i, 0, series.size() - 1)
	now = series[frame]
	for k in 2:
		var weight := float(now[3 * k])
		var c := air.lerp(down, clampf(weight / FULL_LOAD, 0.0, 1.0))
		(feet[k].material as ShaderMaterial).set_shader_parameter("tint", c)
	_dots.queue_redraw()


## Where foot `k`'s centre of pressure (u, v) sits in this control.
func dot_at(k: int, u: float, v: float) -> Vector2:
	var p := Vector2(u, v)
	var n := p.length()
	if n > 1e-6:
		p *= maxf(absf(u), absf(v)) / n         # the square onto the unit disc
	var c := SOLE_C
	if k == 1:
		c.x = 1.0 - c.x
	# toes up; v is toward the wrestler's left, which from behind is our left
	var art := Vector2(c.x - p.y * SOLE_R.x, c.y - p.x * SOLE_R.y)
	var r: TextureRect = feet[k]
	return r.position + ((art - Vector2(0.5, 0.5)) / (1.0 + 2.0 * PAD) + Vector2(0.5, 0.5)) * r.size


func _draw_dots() -> void:
	for back in range(TRAIL - 1, -1, -1):        # oldest first, so the newest is on top
		var f := frame - back
		if f < 0:
			continue
		var row: Array = series[f]
		var a := 1.0 if TRAIL < 2 else lerpf(1.0, TRAIL_FADE, float(back) / (TRAIL - 1))
		for k in 2:
			var weight := float(row[3 * k])
			if weight < AIR:
				continue
			var at := dot_at(k, float(row[3 * k + 1]), float(row[3 * k + 2]))
			var r := lerpf(DOT_MIN, DOT_MAX, clampf(weight, 0.0, 1.0))
			_dots.draw_circle(at, r, Color(1, 1, 1, a), true, -1.0, true)


func _get_tooltip(_at: Vector2) -> String:
	var s := []
	for k in 2:
		var weight := float(now[3 * k])
		var name: String = ["Left foot", "Right foot"][k]
		if weight < AIR:
			s.append("%s  in the air" % name)
		else:
			var u := float(now[3 * k + 1])
			var v := float(now[3 * k + 2])
			# v is toward the wrestler's left: outward on the left foot, inward on the right
			var out := v if k == 0 else -v
			s.append("%s  %d%% of body weight, %s %d%%, %s %d%%" % [name, roundi(100.0 * weight),
				"toes" if u >= 0.0 else "heel", roundi(100.0 * absf(u)),
				"outside" if out >= 0.0 else "inside", roundi(100.0 * absf(out))])
	return "Sole pressure\n" + "\n".join(s)
