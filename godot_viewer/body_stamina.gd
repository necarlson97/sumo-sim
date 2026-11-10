extends Control
## A flat front view of a wrestler standing with arms at their sides, as
## stamina gauges. Every body part is a capsule (the head a disc) that fills
## from the bottom with the stamina of the joint that moves it: neck -> head,
## shoulder -> upper arm, elbow -> forearm, hip -> thigh, knee -> shin,
## ankle -> foot. A part shows its most tired muscle group, the one that limits
## it. The torso fills with body stamina instead (its spine joints' stamina is
## in its tooltip). The wrestler faces us, so their left side is on our right.
## Hover a part for its number. A part that is draining faster than a slow
## rate pulses lighter, harder the faster it drains.

const Style = preload("res://style.gd")

const SIZE := Vector2(64, 168)
const OUTLINE := 2.5            # the white silhouette's width, all round the figure
const SPENT := Color("e5484d")  # what a gauge's fill reddens toward as it empties
const DRAIN_WINDOW := 0.5       # s over which a part's drain rate is measured
const JOINT_DRAIN := 0.03       # /s a joint must drain at to pulse (~60% effort held)
const BODY_DRAIN := 0.005       # /s for body stamina (the torso), which drains far slower
const PULSE_HZ := 2.0
const PULSE_LIGHTEN := 0.25     # most a pulse lightens the fill toward white
const STEPS := 10               # arc points per capsule end

## part -> [label, joint-name prefixes, capsule end a, end b, radius]
## (end b == end a draws a disc). Sides use the wrestler's left / right.
const PARTS := {
	"torso":     ["Spine", ["lumbar_", "thoracic_"], Vector2(32, 40), Vector2(32, 78), 14.0],
	"head":      ["Head", ["neck_"], Vector2(32, 15), Vector2(32, 15), 11.0],
	"uarm_l":    ["Left upper arm", ["shoulder_flex_l", "shoulder_abd_l", "shoulder_rot_l"], Vector2(51, 36), Vector2(53, 62), 5.0],
	"farm_l":    ["Left forearm", ["elbow_l"], Vector2(53, 72), Vector2(54, 96), 4.5],
	"uarm_r":    ["Right upper arm", ["shoulder_flex_r", "shoulder_abd_r", "shoulder_rot_r"], Vector2(13, 36), Vector2(11, 62), 5.0],
	"farm_r":    ["Right forearm", ["elbow_r"], Vector2(11, 72), Vector2(10, 96), 4.5],
	"thigh_l":   ["Left thigh", ["hip_flex_l", "hip_abd_l", "hip_rot_l"], Vector2(40, 98), Vector2(41, 122), 7.0],
	"shin_l":    ["Left shin", ["knee_l"], Vector2(41, 133), Vector2(41, 150), 5.5],
	"foot_l":    ["Left foot", ["ankle_flex_l", "ankle_inv_l"], Vector2(41, 160), Vector2(46, 160), 3.5],
	"thigh_r":   ["Right thigh", ["hip_flex_r", "hip_abd_r", "hip_rot_r"], Vector2(24, 98), Vector2(23, 122), 7.0],
	"shin_r":    ["Right shin", ["knee_r"], Vector2(23, 133), Vector2(23, 150), 5.5],
	"foot_r":    ["Right foot", ["ankle_flex_r", "ankle_inv_r"], Vector2(23, 160), Vector2(18, 160), 3.5],
}

var body_series := PackedFloat32Array()   # body stamina per frame, 0..1
var part_series := {}                     # part -> PackedFloat32Array per frame, 0..1
var dt := 0.02
var body := 1.0
var parts := {}                           # part -> current value, 0..1
var pulse := {}                           # part -> how far its fill is lightened now
var _shapes := {}                         # part -> PackedVector2Array outline
var _halos := {}                          # part -> the same capsule grown by OUTLINE
var skin := Style.CORAL                   # fill at full stamina
var track := Style.PAPER                  # an empty gauge


## `info`: the wrestler's replay "faces" entry ({} for old replays: full
## stamina). `skin_colour`: theirs, for full gauges; empty ones are a pale tint.
func setup(info: Dictionary, frame_dt: float, skin_colour: Color) -> void:
	dt = frame_dt
	skin = skin_colour
	track = skin_colour.lerp(Color.WHITE, 0.7)
	custom_minimum_size = SIZE
	size = SIZE
	mouse_filter = Control.MOUSE_FILTER_PASS
	tooltip_text = " "      # non-empty, so _get_tooltip is asked
	for s in info.get("stamina", []):
		body_series.append(s)
	# each part's value per frame: the minimum over its joints
	var names: Array = info.get("joint_names", [])
	var rows: Array = info.get("joints", [])
	for p in PARTS:
		parts[p] = 1.0
		var cols: Array = []
		for j in names.size():
			for prefix in PARTS[p][1]:
				if str(names[j]).begins_with(prefix):
					cols.append(j)
					break
		if cols.is_empty() or rows.is_empty():
			continue
		var series := PackedFloat32Array()
		series.resize(rows.size())
		for i in rows.size():
			var lo := 100.0
			for j in cols:
				lo = minf(lo, float(rows[i][j]))
			series[i] = lo / 100.0
		part_series[p] = series
	for p in PARTS:
		var d: Array = PARTS[p]
		_shapes[p] = _capsule(d[2], d[3], d[4])
		_halos[p] = _capsule(d[2], d[3], d[4] + OUTLINE)
	update(0.0)


func update(t: float) -> void:
	var i := int(round(t / dt))
	var back := i - int(round(DRAIN_WINDOW / dt))
	body = _at(body_series, i)
	var wave := 0.5 - 0.5 * cos(TAU * PULSE_HZ * t)
	pulse["torso"] = _pulse(body_series, back, i, BODY_DRAIN) * wave
	for p in part_series:
		parts[p] = _at(part_series[p], i)
		if p != "torso":
			pulse[p] = _pulse(part_series[p], back, i, JOINT_DRAIN) * wave
	queue_redraw()


## 0 below `threshold` (/s of drain from frame `from` to `to`), ramping up to
## PULSE_LIGHTEN at twice it.
func _pulse(series: PackedFloat32Array, from: int, to: int, threshold: float) -> float:
	if series.is_empty() or from < 0:
		return 0.0
	var rate := (_at(series, from) - _at(series, to)) / ((to - from) * dt)
	return PULSE_LIGHTEN * clampf(rate / threshold - 1.0, 0.0, 1.0)


func _at(series: PackedFloat32Array, i: int) -> float:
	return 1.0 if series.is_empty() else series[clampi(i, 0, series.size() - 1)]


## The wrestler's colour when fresh, redder as `v` runs down.
func colour(v: float) -> Color:
	return skin.lerp(SPENT, 1.0 - clampf(v, 0.0, 1.0))


func _draw() -> void:
	# one white silhouette behind everything, so outlines never cross a part
	for p in PARTS:
		draw_colored_polygon(_halos[p], Color.WHITE)
		# a feathered line along each halo's rim smooths the silhouette's edge;
		# the parts of it inside other halos are white on white
		_rim(_halos[p], Color.WHITE)
	for p in PARTS:
		var v: float = body if p == "torso" else parts[p]
		_gauge(_shapes[p], v, track, colour(v).lerp(Color.WHITE, pulse.get(p, 0.0)))


## One gauge: `track` behind, `fill` up from the bottom to `v` of the shape's
## height.
func _gauge(shape: PackedVector2Array, v: float, track: Color, fill: Color) -> void:
	draw_colored_polygon(shape, track)
	_rim(shape, track)
	var top := INF
	var bottom := -INF
	for q in shape:
		top = minf(top, q.y)
		bottom = maxf(bottom, q.y)
	var level := lerpf(bottom, top, clampf(v, 0.0, 1.0))
	if level < bottom - 0.01:
		var cut := PackedVector2Array([Vector2(-1, level), Vector2(SIZE.x + 1, level),
			Vector2(SIZE.x + 1, bottom + 1), Vector2(-1, bottom + 1)])
		for poly in Geometry2D.intersect_polygons(shape, cut):
			draw_colored_polygon(poly, fill)
			_rim(poly, fill)


## A thin feathered line around `shape`, to smooth its edge.
func _rim(shape: PackedVector2Array, c: Color) -> void:
	var closed := shape.duplicate()
	closed.append(shape[0])
	draw_polyline(closed, c, 1.0, true)


## Outline of a capsule from `a` to `b` with radius `r` (a disc if a == b).
func _capsule(a: Vector2, b: Vector2, r: float) -> PackedVector2Array:
	var pts := PackedVector2Array()
	if a.is_equal_approx(b):
		for k in 4 * STEPS:
			pts.append(a + Vector2.from_angle(TAU * k / (4 * STEPS)) * r)
		return pts
	var ang := (b - a).angle()
	for k in STEPS + 1:      # round end around b, then around a
		pts.append(b + Vector2.from_angle(ang - PI / 2 + PI * k / STEPS) * r)
	for k in STEPS + 1:
		pts.append(a + Vector2.from_angle(ang + PI / 2 + PI * k / STEPS) * r)
	return pts


func _get_tooltip(at: Vector2) -> String:
	# topmost part under the mouse (parts draw in PARTS order, later on top)
	var hit := ""
	for p in PARTS:
		if Geometry2D.is_point_in_polygon(at, _shapes[p]):
			hit = p
	if hit == "torso":
		return "Body stamina  %d%%
Spine  %d%%" % [roundi(100.0 * body), roundi(100.0 * parts[hit])]
	if hit != "":
		return "%s  %d%%" % [PARTS[hit][0], roundi(100.0 * parts[hit])]
	return ""
