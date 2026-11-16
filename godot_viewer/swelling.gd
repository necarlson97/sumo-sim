extends RefCounted
## A joint hurt in the bout (sumo/injuries.py) flushing red in its replay: from
## the moment of injury the skin either side of the joint turns a swollen red,
## strongest at the joint and fading along each segment over the same stretch
## its wrap would cover (wraps.gd `site`), then holds with a slow throb.
##
## The colour is the wrestler's own skin pushed toward red, as the nipples are
## (body_marks.gd `tone`, the same push), a touch more saturated and deeper. toon.gdshader paints
## it from three instance uniforms per mesh (swell_at, swell_dir, swell_color),
## so the shared toon materials aren't copied. One swelling per mesh: a segment
## hurt at both ends (a thigh at hip and knee) shows the later one.
##
##   var sw := Swelling.new()
##   sw.setup(geoms, Swelling.injuries_in_replay(meta, wrestler_id))
##   ... sw.update(play_time) every frame

const BodyMarks = preload("res://body_marks.gd")
const Wraps = preload("res://wraps.gd")

const RISE := 0.25            # s from the injury to full colour
const RED_SHIFT := 0.04       # hue turns moved toward red (the nipples: 0.04)
const SATURATE := 0.04        # saturation added on top of tone()'s
const DARKEN := 0.01          # value lost on top of tone()'s
const THROB := 0.15           # strength dips by this and back, after the rise
const THROB_HZ := 1.1

var _items: Array = []        # [MeshInstance3D, joint end (Vector3), injury time]


## `geoms`: geom kind -> [MeshInstance3D, replay geom] for one wrestler;
## `injuries`: that wrestler's injuries in the bout ({"area", "t"}, ...).
func setup(geoms: Dictionary, injuries: Array) -> void:
	var sorted := injuries.duplicate()
	sorted.sort_custom(func(a, b): return float(a.get("t", 0.0)) < float(b.get("t", 0.0)))
	for inj in sorted:                     # later injuries overwrite earlier ones on a shared mesh
		var area := str(inj.get("area", ""))
		var side := area.substr(area.length() - 2) if area.ends_with("_l") or area.ends_with("_r") else ""
		for site in Wraps.SITES.get(area.trim_suffix(side), []):
			var kind: String = site[0] + side
			if not geoms.has(kind):
				continue
			var st := Wraps.site(geoms[kind], site[1] == "near")
			if st.is_empty():
				continue
			var mi: MeshInstance3D = geoms[kind][0]
			var rgba: Array = geoms[kind][1]["rgba"]
			var at: Vector3 = st["at"]
			var dir: Vector3 = st["dir"]
			mi.set_instance_shader_parameter("swell_at", Vector4(at.x, at.y, at.z, 0.0))
			mi.set_instance_shader_parameter("swell_dir", Vector4(dir.x, dir.y, dir.z, st["length"]))
			mi.set_instance_shader_parameter("swell_color", tone(Color(rgba[0], rgba[1], rgba[2])))
			for it in _items:
				if it[0] == mi:
					_items.erase(it)
					break
			_items.append([mi, at, float(inj.get("t", 0.0))])


## Show the swelling as it is `t` s into the bout.
func update(t: float) -> void:
	for it in _items:
		var mi: MeshInstance3D = it[0]
		if not is_instance_valid(mi):
			continue
		var since: float = t - it[2]
		var k := smoothstep(0.0, RISE, since)
		if since > RISE:
			k *= 1.0 - THROB * (0.5 - 0.5 * cos(TAU * THROB_HZ * (since - RISE)))
		var at: Vector3 = it[1]
		mi.set_instance_shader_parameter("swell_at", Vector4(at.x, at.y, at.z, k))


## The swollen red for `skin`: the nipples' tone, a touch more saturated and deeper.
static func tone(skin: Color) -> Color:
	var c := BodyMarks.tone(skin, RED_SHIFT)
	return Color.from_hsv(c.h, minf(c.s + SATURATE, 1.0), c.v * (1.0 - DARKEN))


## A bout replay's injuries for wrestler `name`: meta "injuries" {"east": [...],
## "west": [...]}, matched by name to meta "east" / "west".
static func injuries_in_replay(meta: Dictionary, name: String) -> Array:
	var inj: Dictionary = meta.get("injuries", {})
	for side in ["east", "west"]:
		if str(meta.get(side, "")) == name:
			return inj.get(side, [])
	return []
