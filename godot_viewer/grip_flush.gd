extends RefCounted
## A holding hand flushing pink in a replay, the deeper the firmer its hold: full
## PINK_MAX at no stretch, back to the skin's own colour as the hand's pull on its
## anchor nears BREAK, about where a full-strength hold starts to slip (older
## replays without the anchor's stretch use the hold's force share). Eased: it
## deepens over about EASE_IN and fades over about EASE_OUT (smoothed once along the
## replay, so scrubbing shows the same), and is lerped between frames.
##
## toon.gdshader paints it from one instance uniform per mesh (`flush`: rgb the
## colour, a its strength), so the shared toon materials stay shared.
##
##   var gf := GripFlush.new()
##   gf.setup(geoms, events_entry, stride, dt)
##   ... gf.update(play_time) every frame

const PINK := Color("ff5c93")
const PINK_TOWARD := 0.7      # the flush colour: the skin this far toward PINK ...
const PINK_MAX := 0.85        # ... shown at most this strongly (a full hold)
const BREAK := 0.07           # m of stretch: GripConfig.reach_flesh and a bit (a mawashi hold reaches 0.085)
const EASE_IN := 0.06         # s: time constant as the flush deepens ...
const EASE_OUT := 0.18        # ... and as it fades

var dt := 0.02
var _hands: Array = []        # [MeshInstance3D, PackedFloat32Array strength per frame]


## `geoms`: geom kind -> [MeshInstance3D, replay geom] for one wrestler; `ev`: that
## wrestler's replay "events" entry; `stride`: numbers per hand in each grip row
## (replay.GRIP_FIELDS).
func setup(geoms: Dictionary, ev: Dictionary, stride: int, frame_dt: float) -> void:
	dt = frame_dt
	var grips: Array = ev.get("grips", [])
	if grips.is_empty():
		return
	for h in 2:
		var kind: String = "hand_" + "lr"[h]
		if not geoms.has(kind):
			continue
		var held := PackedFloat32Array()
		var any := false
		for f in grips:
			var k := 0.0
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
		var rgba: Array = geoms[kind][1]["rgba"]
		var c := Color(rgba[0], rgba[1], rgba[2]).lerp(PINK, PINK_TOWARD)
		mi.set_instance_shader_parameter("flush", Color(c.r, c.g, c.b, 0.0))
		_hands.append([mi, held, c])


## Show the flush as it is `t` s into the replay.
func update(t: float) -> void:
	for it in _hands:
		var mi: MeshInstance3D = it[0]
		if not is_instance_valid(mi):
			continue
		var held: PackedFloat32Array = it[1]
		var x := clampf(t / dt, 0.0, held.size() - 1.0)
		var i := int(x)
		var k := lerpf(held[i], held[mini(i + 1, held.size() - 1)], x - i)
		var c: Color = it[2]
		mi.set_instance_shader_parameter("flush", Color(c.r, c.g, c.b, k * PINK_MAX))
