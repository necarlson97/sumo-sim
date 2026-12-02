extends RefCounted
## A holding hand's ink outline glowing white in a replay, the whiter the firmer its
## hold: full GLOW_MAX at no stretch, back to the dark ink as the hand's pull on its
## anchor nears BREAK, about where a full-strength hold starts to slip (older
## replays without the anchor's stretch use the hold's force share). Eased: it
## brightens over about EASE_IN and darkens again over about EASE_OUT (smoothed once
## along the replay, so scrubbing shows the same), and is lerped between frames.
##
## During morozashi (both of the wrestler's holds inside the opponent's arms: the
## replay's motion "inside_l" and "inside_r", eased the same way) the glow pulses
## between white and the negative of the part each hand holds (the opponent's skin
## or mawashi as drawn), MORO_RATE times a second on the replay clock. A grey part
## (saturation under GREY_SAT, e.g. a prop's) has a grey negative, so it pulses to
## MORO_GREEN instead.
##
## outline.gdshader paints it from one instance uniform per mesh (`glow` 0..1), so
## the shared materials stay shared; with screen-space outlines each hand has a line
## colour slot of its own (Style.screen_tag `own`), set to the same mix every frame.
##
##   var gg := GripGlow.new()
##   gg.setup(geoms, events_entry, stride, dt, motion_fields)
##   ... gg.update(play_time) every frame

const Style = preload("res://style.gd")

const GLOW_MAX := 1.0         # how white a full hold's outline gets
const BREAK := 0.07           # m of stretch: GripConfig.reach_flesh and a bit (a mawashi hold reaches 0.085)
const EASE_IN := 0.05         # s: time constant as the glow comes up ...
const EASE_OUT := 0.07        # ... and as it goes when the hand lets go
const WHITE := Color(0.98, 0.97, 0.95)   # outline.gdshader's glow_tint default
const MORO_RATE := 1.6        # pulses per second in morozashi
const GREY_SAT := 0.15        # held parts less saturated than this pulse green
const MORO_GREEN := Color("ade396")

var dt := 0.02
var _hands: Array = []        # [MeshInstance3D, PackedFloat32Array strength per frame,
                              #  PackedInt32Array body held per frame (-1 none)]
var _colours := {}            # body index -> drawn Color
var _moro := PackedFloat32Array()   # per frame, eased: 1 while in morozashi (empty: never)


## `geoms`: geom kind -> [MeshInstance3D, replay geom] for one wrestler; `ev`: that
## wrestler's replay "events" entry; `stride`: numbers per hand in each grip row
## (replay.GRIP_FIELDS); `fields`: the replay's "motion_fields"; `colours`: body
## index -> its drawn Color (after Style.recolor), for morozashi's pulse.
func setup(geoms: Dictionary, ev: Dictionary, stride: int, frame_dt: float, fields: Array = [],
		colours: Dictionary = {}) -> void:
	dt = frame_dt
	_colours = colours
	_moro = _morozashi(ev, fields)
	var grips: Array = ev.get("grips", [])
	if grips.is_empty():
		return
	for h in 2:
		var kind: String = "hand_" + "lr"[h]
		if not geoms.has(kind):
			continue
		var held := PackedFloat32Array()
		var who := PackedInt32Array()
		var any := false
		for f in grips:
			var k := 0.0
			who.append(int(f[stride * h]))
			if int(f[stride * h]) >= 0:
				if stride >= 10:
					var pull := Vector3(f[stride * h + 7], f[stride * h + 8], f[stride * h + 9]).length()
					k = clampf(1.0 - pull / BREAK, 0.0, 1.0)
				else:
					k = clampf(float(f[stride * h + 1]), 0.0, 1.0)
				any = true
			held.append(k)
		if not any:
			continue
		var eased := 0.0
		for i in held.size():
			var tau := EASE_IN if held[i] > eased else EASE_OUT
			eased += (held[i] - eased) * (1.0 - exp(-dt / tau))
			held[i] = eased
		var mi: MeshInstance3D = geoms[kind][0]
		mi.set_instance_shader_parameter("glow", 0.0)
		mi.set_instance_shader_parameter("glow_tint", WHITE)
		_hands.append([mi, held, who])


## Per frame, 0..1 eased like the glow: both holds inside the opponent's arms.
func _morozashi(ev: Dictionary, fields: Array) -> PackedFloat32Array:
	var out := PackedFloat32Array()
	if not ("inside_l" in fields and "inside_r" in fields):
		return out
	var kl := fields.find("inside_l")
	var kr := fields.find("inside_r")
	var any := false
	var eased := 0.0
	for row in ev.get("motion", []):
		var on := 1.0 if int(row[kl]) == 1 and int(row[kr]) == 1 else 0.0
		any = any or on > 0.0
		var tau := EASE_IN if on > eased else EASE_OUT
		eased += (on - eased) * (1.0 - exp(-dt / tau))
		out.append(eased)
	return out if any else PackedFloat32Array()


## Show the glow as it is `t` s into the replay.
func update(t: float) -> void:
	for it in _hands:
		var mi: MeshInstance3D = it[0]
		if not is_instance_valid(mi):
			continue
		var held: PackedFloat32Array = it[1]
		var x := clampf(t / dt, 0.0, held.size() - 1.0)
		var i := int(x)
		var k := lerpf(held[i], held[mini(i + 1, held.size() - 1)], x - i)
		mi.set_instance_shader_parameter("glow", k * GLOW_MAX)
		var tint := WHITE
		if not _moro.is_empty():
			var j := mini(i, _moro.size() - 1)
			var m := lerpf(_moro[j], _moro[mini(j + 1, _moro.size() - 1)], x - i)
			var who: PackedInt32Array = it[2]
			var b := who[mini(i, who.size() - 1)]
			if m > 0.0 and _colours.has(b):
				var c: Color = _colours[b]
				var neg := MORO_GREEN if c.s < GREY_SAT else Color(1.0 - c.r, 1.0 - c.g, 1.0 - c.b)
				tint = WHITE.lerp(neg, m * (0.5 - 0.5 * cos(TAU * MORO_RATE * t)))
		mi.set_instance_shader_parameter("glow_tint", tint)
		if int(mi.get_meta("line_slot", -1)) >= 0:
			# the screen outlines: the hand's own line colour, mixed as outline.gdshader does (linear)
			var base: Color = mi.get_meta("line_base")
			var lin := base.srgb_to_linear().lerp(tint.srgb_to_linear(), k * GLOW_MAX)
			Style.set_line_slot(int(mi.get_meta("line_id")), int(mi.get_meta("line_slot")), lin.linear_to_srgb())
