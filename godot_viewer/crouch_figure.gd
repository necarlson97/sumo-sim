extends Control
## A small side-on figure showing the hip height the policy asks for (A_HEIGHT):
## head and torso stay put, the feet (one leg in profile: both move together)
## slide up under the hips and a two-bone IK bends the knee forward. Facing
## left. Drawn like body_stamina.gd's figure: the wrestler's colour, outlined in
## the card's light shade. Hover it for the numbers.

const SIZE := Vector2(22, 43)
const OUTLINE := 1.5
const STEPS := 8
const HIP := Vector2(13, 22)          # the anchored hip joint
const SHOULDER := Vector2(13, 13)
const HEAD := Vector2(12, 6)
const HEAD_R := 3.0
const TORSO_R := 4.2
const THIGH := 8.0                    # bone lengths, px
const CALF := 8.0
const THIGH_R := 2.0
const CALF_R := 1.6
const FOOT_R := 1.3
const FOOT_BACK := 1.0                # the heel behind the ankle
const FOOT_FWD := 4.0                 # the toes ahead of it
const STAND := 0.95                   # hip-to-ankle at neutral standing, of the leg's full length
const HEIGHT_RANGE := 0.4             # sumo/wrestler.py, as are the clamps
const HEIGHT_MIN := 0.6
const HEIGHT_MAX := 1.05

var skin := Color.WHITE
var line := Color.WHITE
var action := 0.0
var base := 1.0
var ring := Color.WHITE               # a second ring outside the outline (body_stamina.gd's
var ring_w := 0.0                     # imitation rings), px; 0: none


func setup(fill: Color, outline: Color) -> void:
	skin = fill
	line = outline
	custom_minimum_size = SIZE
	size = SIZE
	mouse_filter = Control.MOUSE_FILTER_PASS
	tooltip_text = " "      # non-empty, so _get_tooltip is asked


## `a`: the raw A_HEIGHT action; `b`: what it is relative to (the stage's base).
func set_value(a: float, b: float) -> void:
	if a == action and b == base:
		return
	action = a
	base = b
	queue_redraw()


## A second ring `w` px wide (0: none) in `colour` outside the outline.
func set_ring(colour: Color, w: float) -> void:
	if colour == ring and is_equal_approx(w, ring_w):
		return
	ring = colour
	ring_w = w
	queue_redraw()


## The hip height asked for, x neutral standing (sumo/wrestler.py height_of).
func height() -> float:
	return clampf(base + HEIGHT_RANGE * clampf(action, -1.0, 1.0), HEIGHT_MIN, HEIGHT_MAX)


func _draw() -> void:
	var d := minf(height() * STAND * (THIGH + CALF), THIGH + CALF)
	var ankle := HIP + Vector2(0, d)
	# two-bone IK: the knee along the hip-ankle line, then forward (-x)
	var along := (THIGH * THIGH - CALF * CALF + d * d) / (2.0 * d)
	var knee := HIP + Vector2(-sqrt(maxf(THIGH * THIGH - along * along, 0.0)), along)
	var sole := ankle + Vector2(0, FOOT_R * 0.6)
	var parts := [
		[HEAD, HEAD, HEAD_R], [SHOULDER, HIP, TORSO_R], [HIP, knee, THIGH_R],
		[knee, ankle, CALF_R], [sole + Vector2(FOOT_BACK, 0), sole - Vector2(FOOT_FWD, 0), FOOT_R]]
	if ring_w > 0.0:
		for p in parts:
			draw_colored_polygon(_capsule(p[0], p[1], p[2] + OUTLINE + ring_w), ring)
	for p in parts:
		draw_colored_polygon(_capsule(p[0], p[1], p[2] + OUTLINE), line)
	for p in parts:
		var shape := _capsule(p[0], p[1], p[2])
		draw_colored_polygon(shape, skin)
		var closed := shape.duplicate()
		closed.append(shape[0])
		draw_polyline(closed, skin, 1.0, true)


## Outline of a capsule from `a` to `b` with radius `r` (a disc if a == b).
func _capsule(a: Vector2, b: Vector2, r: float) -> PackedVector2Array:
	var pts := PackedVector2Array()
	if a.is_equal_approx(b):
		for k in 4 * STEPS:
			pts.append(a + Vector2.from_angle(TAU * k / (4 * STEPS)) * r)
		return pts
	var ang := (b - a).angle()
	for k in STEPS + 1:
		pts.append(b + Vector2.from_angle(ang - PI / 2 + PI * k / STEPS) * r)
	for k in STEPS + 1:
		pts.append(a + Vector2.from_angle(ang + PI / 2 + PI * k / STEPS) * r)
	return pts


func _get_tooltip(_at: Vector2) -> String:
	var s := "Hip height asked  %d%% of standing\n(action %+.2f" % [roundi(100.0 * height()), action]
	if not is_equal_approx(base, 1.0):
		s += " on the stage's %d%%" % roundi(100.0 * base)
	return s + ")"
