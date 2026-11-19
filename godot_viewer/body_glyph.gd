extends Control
## A little body icon: a wrestler's front view as flat capsules (sumo/glyph.py,
## built from the simulated body, so its proportions are the 3D body's), filled
## from the ground up to `fill` (0..1) like a gauge: `color` below the level,
## `track` (a pale tint of it by default) above. Nothing about what it measures:
## set `fill` to whatever share you like.
##
## `glyph`: [[ax, ay, bx, by, r], ...] in metres, x to the viewer's right, y up
## from the ground (a disc where both ends are the same). `px_per_m` sets the
## scale: give icons the same one and they compare in size as the bodies do.
## The control is sized to the glyph's bounds (plus `pad`), feet on its bottom.

const STEPS := 8          # arc points per half circle

var glyph: Array = []:
	set(v):
		glyph = v
		_build()
var px_per_m := 20.0:
	set(v):
		px_per_m = v
		_build()
var pad := 1.0:
	set(v):
		pad = v
		_build()
var fill := 1.0:
	set(v):
		fill = clampf(v, 0.0, 1.0)
		queue_redraw()
var color := Color("4fb3bf"):
	set(v):
		color = v
		queue_redraw()
var track := Color(0, 0, 0, 0):   # transparent = color mixed 70% toward white
	set(v):
		track = v
		queue_redraw()
var level_line := Color(0, 0, 0, 0):   # a line across at the fill level, if opaque
	set(v):
		level_line = v
		queue_redraw()

var _shapes: Array[PackedVector2Array] = []
var _top := 0.0           # the glyph's top and bottom, px in this control
var _bottom := 0.0


## A glyph icon of `g` at `scale_px` per metre, in colour `c`. In a row (an
## HBoxContainer aligned to its end) icons of different heights stand on one line.
static func make(g: Array, scale_px := 20.0, c := Color("4fb3bf")) -> Control:
	var gl = load("res://body_glyph.gd").new()
	gl.px_per_m = scale_px
	gl.color = c
	gl.glyph = g
	return gl


func _build() -> void:
	_shapes.clear()
	if glyph.is_empty():
		custom_minimum_size = Vector2.ZERO
		queue_redraw()
		return
	var lo := Vector2(INF, INF)
	var hi := Vector2(-INF, -INF)
	for c in glyph:
		var r := float(c[4])
		for e in [Vector2(c[0], c[1]), Vector2(c[2], c[3])]:
			lo = Vector2(minf(lo.x, e.x - r), minf(lo.y, e.y - r))
			hi = Vector2(maxf(hi.x, e.x + r), maxf(hi.y, e.y + r))
	lo.y = minf(lo.y, 0.0)       # stand on the ground line
	var w := (hi.x - lo.x) * px_per_m + 2.0 * pad
	var h := (hi.y - lo.y) * px_per_m + 2.0 * pad
	custom_minimum_size = Vector2(ceilf(w), ceilf(h))
	# metres -> px: x from the left bound, y flipped, feet at the bottom
	var to_px := func(p: Vector2) -> Vector2:
		return Vector2(pad + (p.x - lo.x) * px_per_m, pad + (hi.y - p.y) * px_per_m)
	for c in glyph:
		_shapes.append(_capsule(to_px.call(Vector2(c[0], c[1])), to_px.call(Vector2(c[2], c[3])),
			float(c[4]) * px_per_m))
	_top = pad
	_bottom = pad + (hi.y - lo.y) * px_per_m
	queue_redraw()


func _draw() -> void:
	if _shapes.is_empty():
		return
	# keep the figure on the control's bottom if it is laid out taller than its glyph
	var off := Vector2((size.x - custom_minimum_size.x) * 0.5, size.y - custom_minimum_size.y)
	var bg := track if track.a > 0.0 else color.lerp(Color.WHITE, 0.7)
	for s in _shapes:
		_poly(_moved(s, off), bg)
	var level := lerpf(_bottom, _top, fill) + off.y
	if fill > 0.0:
		var cut := PackedVector2Array([Vector2(-1, level), Vector2(size.x + 1, level),
			Vector2(size.x + 1, size.y + 1), Vector2(-1, size.y + 1)])
		for s in _shapes:
			for poly in Geometry2D.intersect_polygons(_moved(s, off), cut):
				_poly(poly, color)
	if level_line.a > 0.0 and fill > 0.0 and fill < 1.0:
		draw_line(Vector2(0, level), Vector2(size.x, level), level_line, 1.0)


func _poly(p: PackedVector2Array, c: Color) -> void:
	draw_colored_polygon(p, c)
	var closed := p.duplicate()
	closed.append(p[0])
	draw_polyline(closed, c, 1.0, true)    # a feathered rim, to smooth the edge


static func _moved(p: PackedVector2Array, off: Vector2) -> PackedVector2Array:
	if off == Vector2.ZERO:
		return p
	var out := PackedVector2Array()
	for q in p:
		out.append(q + off)
	return out


## Outline of a capsule from `a` to `b` with radius `r` (a disc if a == b).
static func _capsule(a: Vector2, b: Vector2, r: float) -> PackedVector2Array:
	var pts := PackedVector2Array()
	if a.distance_to(b) < 0.01:
		for k in 2 * STEPS:
			pts.append(a + Vector2.from_angle(TAU * k / (2 * STEPS)) * r)
		return pts
	var ang := (b - a).angle()
	for k in STEPS + 1:      # round end around b, then around a
		pts.append(b + Vector2.from_angle(ang - PI / 2 + PI * k / STEPS) * r)
	for k in STEPS + 1:
		pts.append(a + Vector2.from_angle(ang + PI / 2 + PI * k / STEPS) * r)
	return pts
