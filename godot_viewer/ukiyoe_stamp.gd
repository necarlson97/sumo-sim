extends RefCounted
## The ukiyo-e prints' stamps (ukiyoe_portrait.gd's seal and symbol box, ukiyoe_crowd.gd's name boxes): a
## rounded box whose edge is as rough as a block margin's (ukiyoe_bg.gdshader block_edge, the same noise
## scales) at ROUGH of its strength, the odd chip out of it.
##
## `u` is the print's scale in the drawing's px (ukiyoe_print.gdshaderinc up_u: px per px at 1122), so a
## stamp's edge has the same grain as the print it sits on: the portrait's card is its 1080 print at a
## third (u = 1080 / 1122 / 3), the crowd's page its own.

const ROUGH := 0.25         # the stamps' edges: the block margin's roughness times this
const CARD_U := 1080.0 / 1122.0 / 3.0   # the portrait card's u, where RADIUS and STEP were set
const RADIUS := 3.0         # the corners' radius, at CARD_U
const STEP := 0.2           # px between the edge's points, at CARD_U
const INK_SCALE := 480.0 / 900.0 / CARD_U   # banzuke_ink's `scale` per u (screen px): the portrait's (a card 480 tall at 1 by a print 900 tall, as the tegata)


## A stamp's box `sz` at the origin of `ci`'s drawing (set a transform to turn it), filled with `colour`.
static func rough_box(ci: CanvasItem, sz: Vector2, colour: Color, sd: int, u := CARD_U) -> void:
	var k := u / CARD_U
	var rad := RADIUS * k
	var s := float(sd % 10007) * 0.37
	var pts := PackedVector2Array()
	var corners := [Vector2(sz.x - rad, rad), Vector2(sz.x - rad, sz.y - rad), Vector2(rad, sz.y - rad), Vector2(rad, rad)]
	var along := 0.0
	var prev := Vector2.INF
	for c in 4:                 # each corner's quarter arc, then the side to the next (by joining the points)
		var a0 := -PI * 0.5 + c * PI * 0.5
		var centre: Vector2 = corners[c]
		var nxt: Vector2 = corners[(c + 1) % 4]
		var side: Array[Vector2] = []
		for i in 7:
			var a := a0 + PI * 0.5 * i / 6.0
			side.append(centre + Vector2(cos(a), sin(a)) * rad)
		var end := nxt + Vector2(cos(a0 + PI * 0.5), sin(a0 + PI * 0.5)) * rad
		var n := maxi(int(side[6].distance_to(end) / (STEP * k)), 1)
		for i in range(1, n):
			side.append(side[6].lerp(end, float(i) / n))
		for q in side:
			if prev != Vector2.INF:
				along += prev.distance_to(q)
			prev = q
			var inward := (Vector2(clampf(q.x, rad, sz.x - rad), clampf(q.y, rad, sz.y - rad)) - q).normalized()
			pts.append(q + inward * edge_wob(along, s, u))
	ci.draw_colored_polygon(pts, colour)
	var ring := pts.duplicate()
	ring.append(pts[0])
	ci.draw_polyline(ring, colour, 0.35 * k, true)


## The margin's wander at `along` (px), scaled by ROUGH: + is inward.
static func edge_wob(along: float, s: float, u: float) -> float:
	var r := 0.0045 * 1122.0 * u            # the margin's edge_rough
	var w := r * (0.45 * noise1(along / (140.0 * u), s) + 0.35 * noise1(along / (28.0 * u), s + 1.1)) \
		+ 3.0 * u * (0.6 * noise1(along / (5.0 * u), s + 2.2) + 0.4 * noise1(along / (2.0 * u), s + 3.3))
	var half_w := 3.0 * u
	var cell := floorf(along / (half_w * 2.0))
	var h := hash1(cell + s * 4.4)
	if h < 0.012:
		var off := (along / (half_w * 2.0) - cell - 0.5) * 2.0
		w += sqrt(clampf(1.0 - off * off, 0.0, 1.0)) * lerpf(0.5, 1.2, h / 0.012) * r
	return w * ROUGH


static func hash1(x: float) -> float:
	return fposmod(sin(x * 127.1 + 311.7) * 43758.5453, 1.0)


## 1D value noise, -1..1.
static func noise1(x: float, s: float) -> float:
	var xs := x + s * 23.7
	var i := floorf(xs)
	var f := xs - i
	f = f * f * (3.0 - 2.0 * f)
	return lerpf(hash1(i), hash1(i + 1.0), f) * 2.0 - 1.0


## A banzuke_ink material (banzuke_ink.gdshader) for a stamp or lettering: `thin` lost in broad patches,
## `skip` in specks, `rough` edges, thinning toward `thin_ink`.
static func ink_material(thin: float, skip: float, rough: float, thin_ink: Color) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = load("res://banzuke_ink.gdshader")
	m.set_shader_parameter("thin", thin)
	m.set_shader_parameter("skip", skip)
	m.set_shader_parameter("rough", rough)
	m.set_shader_parameter("thin_ink", thin_ink)
	return m


## banzuke_ink's grain is in screen px: its `scale` for a print of scale `u` drawn by `ci` (the portrait's look).
static func ink_scale(ci: CanvasItem, u: float) -> float:
	var screen := (ci.get_viewport().get_final_transform() * ci.get_global_transform_with_canvas()).x.length()
	return screen * u * INK_SCALE
