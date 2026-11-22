extends CanvasLayer
## The announcer's pointing arrow (`[arrow: TARGET, SIDE, SECONDS]`, `[arrow: off]`):
## one chunky Memphis arrow that sits beside a target on the side asked for,
## pointing at it, and glides (position and heading) to the next target. Like
## the rest of the director it is a pure function of show time: each frame
## every cue's target is looked up again (anchors.gd), so it follows a moving
## wrestler, even mid-glide, and scrubbing / --shot / renders agree.
##
## Sides: left, right, above, below and the four corners (above_left, ...): where
## the arrow sits, relative to the target. A side that would put the arrow off
## screen flips to the opposite one; a target off screen gets the arrow at the
## screen's edge, pointing out toward it. A target that can't be found, or is
## hidden, lets the arrow fade where it was.

const Style = preload("res://style.gd")
const Anchors = preload("res://anchors.gd")

const LENGTH := 74.0                   # px, tip to tail
const HEAD := 30.0                     # px, the head's length
const HEAD_W := 23.0                   # px, half the head's width
const SHAFT_W := 9.0                   # px, half the shaft's width
const GAP := 10.0                      # px between the tip and the target's edge
const MARGIN := 18.0                   # px the arrow keeps from the screen's edge
const OUTLINE := 3.0
const BOB := 4.0                       # px it nudges toward the target, ...
const BOB_HZ := 1.4                    # ... this often
const POP := 0.25                      # s it grows in / fades out (on / off)
const FILL := Style.CORAL
const SIDES := {
	"left": Vector2(-1, 0), "right": Vector2(1, 0), "above": Vector2(0, -1), "below": Vector2(0, 1),
	"above_left": Vector2(-1, -1), "above_right": Vector2(1, -1),
	"below_left": Vector2(-1, 1), "below_right": Vector2(1, 1),
}

var anchors: Anchors
var events: Array = []                 # the timeline's "arrow" events, in time order
var warn := Callable()                 # String -> void (the director's, once per message)
var clock := Callable()                # () -> [show time, fade]: read each frame after everything moved

var _canvas: Control
var _state = null                      # {tip, ang, alpha, scale} drawn this frame, or null


func _ready() -> void:
	layer = 6                          # over the announcer's UI (its fade is passed in)
	_canvas = Control.new()
	_canvas.set_anchors_preset(Control.PRESET_FULL_RECT)
	_canvas.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_canvas.draw.connect(_draw_arrow)
	add_child(_canvas)
	# after the replay posed its bodies this frame (it does that in its own
	# _process), so the arrow isn't a frame behind what it points at
	process_priority = 100


func _process(_delta: float) -> void:
	if clock.is_valid():
		var c: Array = clock.call()
		update(float(c[0]), float(c[1]))


func setup(timeline_events: Array) -> void:
	events.clear()
	for e in timeline_events:
		if str(e.get("type")) == "arrow":
			events.append(e)


## `fade`: the director's fade to black (0 clear .. 1 black).
func update(at: float, fade: float) -> void:
	var k := -1
	for i in events.size():
		if float(events[i]["t"]) <= at:
			k = i
	_state = _state_at(k, at, 0) if k >= 0 else null
	if _state != null:
		_state["alpha"] *= 1.0 - clampf(fade, 0.0, 1.0)
		var d := Vector2.from_angle(_state["ang"])
		_state["tip"] -= d * BOB * (0.5 - 0.5 * cos(TAU * BOB_HZ * at))
		if _state["alpha"] <= 0.003:
			_state = null
	_canvas.queue_redraw()


## The arrow after cue k at `at`: cue k's own place, glided into from where
## cue k-1 would have it now.
func _state_at(k: int, at: float, depth: int):
	var e: Dictionary = events[k]
	var t0 := float(e["t"])
	var dur := float(e.get("time", 0.5))
	var to = _place(str(e.get("target", "off")), str(e.get("side", "left")))
	var p := 1.0 if dur <= 0.0 else clampf((at - t0) / dur, 0.0, 1.0)
	var from = null
	if p < 1.0 and k > 0 and depth < 8:
		from = _state_at(k - 1, at, depth + 1)
	if p >= 1.0 or from == null:
		if to == null:
			if from == null:
				return null
			# off: fade where it is (still following its old target)
			var q := clampf((at - t0) / POP, 0.0, 1.0)
			from["alpha"] *= 1.0 - q
			return from
		# from nothing: grow in place
		var g := clampf((at - t0) / POP, 0.0, 1.0)
		to["alpha"] = g
		to["scale"] = lerpf(0.55, 1.0, _ease_back(g))
		return to
	if to == null:
		var q := clampf((at - t0) / POP, 0.0, 1.0)
		from["alpha"] *= 1.0 - q
		return from
	var s := p * p * (3.0 - 2.0 * p)
	return {
		"tip": (from["tip"] as Vector2).lerp(to["tip"], s),
		"ang": lerp_angle(float(from["ang"]), float(to["ang"]), s),
		"alpha": lerpf(float(from["alpha"]), 1.0, s),
		"scale": lerpf(float(from["scale"]), 1.0, s),
	}


static func _ease_back(x: float) -> float:
	# a little overshoot, then settle
	var c := 1.7
	var y := x - 1.0
	return 1.0 + (c + 1.0) * y * y * y + c * y * y


## Where the arrow sits for `target` from `side` now: {tip, ang, alpha, scale}, or null.
func _place(target: String, side: String):
	if Anchors.norm(target) in ["off", "none", ""]:
		return null
	var r = anchors.rect_of(target)
	if r == null:
		if not anchors.known(target) and warn.is_valid():
			warn.call("[arrow:] nothing called %s here" % target)
		return null
	var screen := _canvas.get_viewport_rect().grow(-MARGIN)
	var rect: Rect2 = r
	var s: Vector2 = SIDES.get(side, SIDES["left"])
	if not screen.intersects(rect, true):
		# off screen: on the edge, pointing out at it
		var c := rect.get_center()
		var tip := Vector2(clampf(c.x, screen.position.x, screen.end.x), clampf(c.y, screen.position.y, screen.end.y))
		var d := (c - tip)
		if d.length_squared() < 1e-6:
			d = -s
		var ang := d.angle()
		return {"tip": _keep_tail_on(tip, ang, screen), "ang": ang, "alpha": 1.0, "scale": 1.0}
	rect = rect.intersection(screen)
	var at := _tip(rect, s)
	var tail := at + s.normalized() * LENGTH
	if not screen.has_point(tail):
		var flip := _tip(rect, -s)
		if screen.has_point(flip - s.normalized() * LENGTH):
			s = -s
			at = flip
	var ang := (-s).angle()
	return {"tip": _keep_tail_on(at, ang, screen), "ang": ang, "alpha": 1.0, "scale": 1.0}


## The tip's spot on `rect` for an arrow sitting on side `s` (a corner for a diagonal).
static func _tip(rect: Rect2, s: Vector2) -> Vector2:
	var c := rect.get_center()
	return c + Vector2(s.x * rect.size.x, s.y * rect.size.y) * 0.5 + s.normalized() * GAP


## Slide the arrow (tip and heading `ang`) so its tail stays on screen.
static func _keep_tail_on(tip: Vector2, ang: float, screen: Rect2) -> Vector2:
	var tail := tip - Vector2.from_angle(ang) * LENGTH
	var fixed := Vector2(clampf(tail.x, screen.position.x, screen.end.x), clampf(tail.y, screen.position.y, screen.end.y))
	tip += fixed - tail
	return Vector2(clampf(tip.x, screen.position.x, screen.end.x), clampf(tip.y, screen.position.y, screen.end.y))


## The arrow's outline, tip at the origin pointing +x.
static func _shape() -> PackedVector2Array:
	return PackedVector2Array([
		Vector2(0, 0), Vector2(-HEAD, -HEAD_W), Vector2(-HEAD, -SHAFT_W),
		Vector2(-LENGTH, -SHAFT_W), Vector2(-LENGTH, SHAFT_W), Vector2(-HEAD, SHAFT_W),
		Vector2(-HEAD, HEAD_W)])


func _draw_arrow() -> void:
	if _state == null:
		return
	var a := float(_state["alpha"])
	var sc := float(_state["scale"])
	var tip: Vector2 = _state["tip"]
	var ang := float(_state["ang"])
	var pts := _shape()
	var closed := pts.duplicate()
	closed.append(pts[0])
	# the popups' soft drop shadow, straight down whatever the heading
	_canvas.draw_set_transform(tip + Vector2(0, 5), ang, Vector2(sc, sc))
	_canvas.draw_colored_polygon(pts, Color(Style.INK, 0.14 * a))
	_canvas.draw_set_transform(tip, ang, Vector2(sc, sc))
	_canvas.draw_colored_polygon(pts, Color(FILL, a))
	_canvas.draw_polyline(closed, Color(Style.INK, a), OUTLINE / maxf(sc, 0.1), true)
	_canvas.draw_set_transform_matrix(Transform2D.IDENTITY)
