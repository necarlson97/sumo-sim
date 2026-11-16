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
##
## With the policy's actions (the replay's "train" log, the learner's card
## only): each limb's and the head's outline goes from a light shade of the
## wrestler's card colour to white with that effector's effort; a hand icon at
## the end of each arm (assets/hands, open 0 .. closed 4) shows its grip
## command, its outline white while the hand actually holds something (the
## low-effort shade otherwise); and a pad under the feet (dir_pad.gd) shows the walk command: up =
## forward, left / right = sideways, as if seen from above and behind the
## wrestler, and the curved arrows the turn. A tick moves along the left
## thigh with the hip height asked for (A_HEIGHT): at the knee end at -1 (deepest
## crouch), the hip end at +1, in a shade between the capsule under it and the
## thigh's outline; a line in the low-effort outline shade marks 0 (neutral standing),
## halfway.

const Style = preload("res://style.gd")
const DirPad = preload("res://dir_pad.gd")

const SIZE := Vector2(64, 168)
const OUTLINE := 2.5            # the white silhouette's width, all round the figure
const SPENT := Color("e5484d")  # what a gauge's fill reddens toward as it empties
const DRAIN_WINDOW := 0.5       # s over which a part's drain rate is measured
const JOINT_DRAIN := 0.03       # /s a joint must drain at to pulse (~60% effort held)
const BODY_DRAIN := 0.005       # /s for body stamina (the torso), which drains far slower
const PULSE_HZ := 2.0
const PULSE_LIGHTEN := 0.25     # most a pulse lightens the fill toward white
const A_EFFORT := 15            # sumo/wrestler.py: effort per effector, in EFFECTORS order
const A_GRIP := 20              # grip per hand (left, right)
const HAND := 22.0              # hand icon size, px
const HAND_STATES := 5          # assets/hands/hand-0 (open) .. hand-4 (closed)
## where each hand icon's centre sits: just past the end of its forearm
const HAND_AT := {"l": Vector2(56, 109), "r": Vector2(8, 109)}
const A_GAIT := 32              # walk command: forward, left, turn
## the parts each effector's effort colours, in EFFECTORS order (hand_l, hand_r,
## foot_l, foot_r, head): its whole chain, since effort stiffens all of it
const EFFORT_PARTS := [["uarm_l", "farm_l"], ["uarm_r", "farm_r"],
	["thigh_l", "shin_l", "foot_l"], ["thigh_r", "shin_r", "foot_r"], ["head"]]
const A_HEIGHT := 35            # hip height: 1 + HEIGHT_RANGE x this (x neutral standing)
const HEIGHT_RANGE := 0.4       # sumo/wrestler.py, as are the clamps below
const HEIGHT_MIN := 0.6
const HEIGHT_MAX := 1.05
const HIP_PART := "thigh_l"     # the part the hip-height tick runs along
const HIP_TICK := 2.0           # its width (and the neutral line's), px
const HIP_SHADE := 0.55         # the tick: this far from the capsule under it to the outline
const PAD_GAP := 4.0            # between the feet and the walk pad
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
var actions: Array = []                   # raw policy action per frame, [] if none
var halo_colour := {}                     # part -> its outline colour now
var pad: Control                          # walk command, if the actions have one
var low_effort := Color.WHITE             # outline at no effort (white at full)
var hands := {}                           # "l" / "r" -> its hand icon
var hand_tex: Array = []                  # hand-0 .. hand-4
var grips: Array = []                     # held grips per frame, [] if not recorded
var grip_stride := 4
var hip_action := NAN                     # A_HEIGHT now, NAN if the actions have none


## `info`: the wrestler's replay "faces" entry ({} for old replays: full
## stamina). `skin_colour`: theirs, for full gauges; empty ones are a pale tint.
## `action_log`: the policy's raw action per frame, if this is the learner;
## `light`: the card's light shade of the wrestler (outlines at no effort);
## `grip_log`: the replay's held grips per frame ("events" grips: `stride`
## fields per hand, left then right, the first the body held, -1 for none).
func setup(info: Dictionary, frame_dt: float, skin_colour: Color, action_log: Array = [],
		light := Color.WHITE, grip_log: Array = [], stride := 4) -> void:
	actions = action_log
	grips = grip_log
	grip_stride = maxi(stride, 1)
	low_effort = light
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
		halo_colour[p] = Color.WHITE
	if not actions.is_empty() and actions[0].size() >= A_GAIT + 2:
		pad = DirPad.new()
		add_child(pad)
		pad.setup(low_effort, Color.WHITE, low_effort)
		pad.position = Vector2((SIZE.x - pad.size.x) / 2.0, SIZE.y + PAD_GAP)
	if not actions.is_empty() and actions[0].size() >= A_GRIP + 2:
		for k in HAND_STATES:
			hand_tex.append(DirPad.icon("hand-%d" % k, "hands"))
		if not hand_tex.has(null):
			for side in HAND_AT:
				var h := TextureRect.new()
				h.texture = hand_tex[0]
				h.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
				h.size = Vector2(HAND, HAND) * 1.16      # the shader's pad, for the outline
				h.pivot_offset = h.size / 2.0
				h.position = HAND_AT[side] - h.size / 2.0
				# the icons are a right hand, palm out, thumb on our left: as
				# drawn for the wrestler's right (on our left), mirrored for the left
				h.flip_h = side == "l"
				h.flip_v = true       # fingers down, hanging from the forearm
				h.mouse_filter = Control.MOUSE_FILTER_IGNORE
				h.texture_filter = CanvasItem.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS
				var m := ShaderMaterial.new()
				m.shader = load("res://icon_tint.gdshader")
				m.set_shader_parameter("tint", skin)
				h.material = m
				add_child(h)
				hands[side] = h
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
	if not actions.is_empty():
		var a: Array = actions[clampi(i, 0, actions.size() - 1)]
		for e in EFFORT_PARTS.size():
			var effort := clampf((float(a[A_EFFORT + e]) + 1.0) / 2.0, 0.0, 1.0)
			for p in EFFORT_PARTS[e]:
				halo_colour[p] = low_effort.lerp(Color.WHITE, effort)
		if pad:
			pad.set_value(Vector2(-float(a[A_GAIT + 1]), float(a[A_GAIT])), float(a[A_GAIT + 2]))
		if a.size() > A_HEIGHT:
			hip_action = clampf(float(a[A_HEIGHT]), -1.0, 1.0)
		for h in hands.size():
			var side: String = ["l", "r"][h]
			if hands.has(side):
				var grip := clampf((float(a[A_GRIP + h]) + 1.0) / 2.0, 0.0, 1.0)
				hands[side].texture = hand_tex[roundi(grip * (HAND_STATES - 1))]
				var held := false
				if not grips.is_empty():
					var g: Array = grips[clampi(i, 0, grips.size() - 1)]
					held = int(g[h * grip_stride]) >= 0
				(hands[side].material as ShaderMaterial).set_shader_parameter(
					"outline_color", Color.WHITE if held else low_effort)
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
	# one silhouette behind everything, so outlines never cross a part; the
	# feathered line along each halo's rim smooths its edge
	for p in PARTS:
		draw_colored_polygon(_halos[p], halo_colour[p])
		_rim(_halos[p], halo_colour[p])
	# every empty track before any fill, so a full part covers its neighbours'
	# tracks where they overlap (a shin's rounded top over the thigh's fill)
	for p in PARTS:
		draw_colored_polygon(_shapes[p], track)
		_rim(_shapes[p], track)
	for p in PARTS:
		var v: float = body if p == "torso" else parts[p]
		_fill(_shapes[p], v, colour(v).lerp(Color.WHITE, pulse.get(p, 0.0)))
	if not is_nan(hip_action):
		_hip_tick(0.0, low_effort)
		_hip_tick(hip_action, _under_tick(hip_action).lerp(halo_colour[HIP_PART], HIP_SHADE))


## The capsule's colour where the tick for action `x` sits: the gauge's fill
## below its level, the empty track above.
func _under_tick(x: float) -> Color:
	var d: Array = PARTS[HIP_PART]
	var y: float = (d[3] as Vector2).lerp(d[2], (x + 1.0) / 2.0).y
	var top := INF
	var bottom := -INF
	for q in _shapes[HIP_PART]:
		top = minf(top, q.y)
		bottom = maxf(bottom, q.y)
	var v: float = parts[HIP_PART]
	if y < lerpf(bottom, top, clampf(v, 0.0, 1.0)):
		return track
	return colour(v).lerp(Color.WHITE, pulse.get(HIP_PART, 0.0))


## A line across HIP_PART where hip-height action `x` puts it: -1 at its knee
## end, +1 at its hip end.
func _hip_tick(x: float, c: Color) -> void:
	var d: Array = PARTS[HIP_PART]
	var hip: Vector2 = d[2]
	var knee: Vector2 = d[3]
	var at := knee.lerp(hip, (x + 1.0) / 2.0)
	var along := Vector2(0, HIP_TICK / 2.0)
	var across := Vector2(float(d[4]) + 2.0, 0)
	# a level band wider than the thigh (level, so its edges stay crisp), cut
	# to the thigh's outline: edge to edge, no rim
	var band := PackedVector2Array([at - across - along, at + across - along,
		at + across + along, at - across + along])
	# cut to the thigh grown by its feathered rim, so the band meets the outline
	var edge := _capsule(hip, knee, float(d[4]) + 0.75)
	for poly in Geometry2D.intersect_polygons(band, edge):
		draw_colored_polygon(poly, c)


## A gauge's fill: `fill` up from the bottom of `shape` to `v` of its height.
func _fill(shape: PackedVector2Array, v: float, fill: Color) -> void:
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
		return "Body stamina  %d%%\nSpine  %d%%" % [roundi(100.0 * body), roundi(100.0 * parts[hit])]
	if hit == HIP_PART and not is_nan(hip_action):
		var h := clampf(1.0 + HEIGHT_RANGE * hip_action, HEIGHT_MIN, HEIGHT_MAX)
		return "%s  %d%%\nHip height asked  %d%% of standing (action %+.2f)" % [
			PARTS[hit][0], roundi(100.0 * parts[hit]), roundi(100.0 * h), hip_action]
	if hit != "":
		return "%s  %d%%" % [PARTS[hit][0], roundi(100.0 * parts[hit])]
	return ""
