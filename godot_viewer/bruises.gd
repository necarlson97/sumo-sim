extends RefCounted
## Draws a wounds.gd's bruises on one wrestler's skin meshes. Each skin mesh
## gets its own copy of its toon material, and toon.gdshader paints the skin
## the bruise colour wherever the mesh lies inside one of its bruise spheres,
## so bruises are flat, merge seamlessly where they overlap, and sit under
## anything drawn on the skin (face, nipples, hair, blood). A bruise shows on
## every mesh of the part it was laid on (the forearm and its hand), not across
## joints onto the next part.

const Style = preload("res://style.gd")
const Wounds = preload("res://wounds.gd")

const MAX := 32               # bruises a mesh can show (toon.gdshader's array); past that, the biggest
const DARKEN := 0.054         # value lost from the skin
const SATURATE := 0.036       # saturation gained
const PURPLE_SHIFT := 0.016   # hue turns moved from the skin toward purple
const PURPLE := 0.8           # hue of the purple it moves toward

## How far bruises go from the skin toward their full tone (DARKEN, SATURATE,
## PURPLE_SHIFT): 1 all the way, 0 not at all. For trying shades (hit lab --bruise-tone).
static var strength := 1.0

var wounds                    # wounds.gd
var _meshes: Array = []       # [ShaderMaterial, part, the geom's transform in its part's frame, inverse]
var _shown := [-1, -1]        # wounds.version and how many bruises were shown last


## `geoms`: geom kind -> [MeshInstance3D, replay geom] for one wrestler (kinds
## without the prefix). Meshes on parts that don't bruise are left alone.
func setup(geoms: Dictionary, wounds_) -> void:
	wounds = wounds_
	for kind in geoms:
		var part := Wounds.part_of(kind)
		if part in Wounds.NO_BRUISE:
			continue
		var mi: MeshInstance3D = geoms[kind][0]
		var g: Dictionary = geoms[kind][1]
		if not mi.material_override is ShaderMaterial:
			continue
		var m: ShaderMaterial = mi.material_override.duplicate()   # its own bruises; the outline pass stays shared
		var rgba: Array = g["rgba"]
		m.set_shader_parameter("bruise_color", tone(Color(rgba[0], rgba[1], rgba[2])))
		mi.material_override = m
		var q: Array = g["quat"]
		var p: Array = g["pos"]
		var xf := Transform3D(Basis(Quaternion(q[0], q[1], q[2], q[3])), Vector3(p[0], p[1], p[2]))
		_meshes.append([m, part, xf.affine_inverse()])
	update()


## Show the bruises laid by time `until` (s; all of them by default).
func update(until := INF) -> void:
	var n := 0
	for b in wounds.bruises:
		if float(b["t"]) <= until:
			n += 1
	if _shown[0] == wounds.version and _shown[1] == n:
		return
	_shown = [wounds.version, n]
	for mesh in _meshes:
		var mine: Array = []
		for b in wounds.bruises:
			if b["part"] == mesh[1] and float(b["t"]) <= until:
				mine.append(b)
		if mine.size() > MAX:
			mine.sort_custom(func(a, b): return a["r"] > b["r"])
			mine.resize(MAX)
		var arr := PackedVector4Array()
		for b in mine:
			var c: Vector3 = (mesh[2] as Transform3D) * (b["at"] as Vector3)
			arr.append(Vector4(c.x, c.y, c.z, b["r"]))
		var m: ShaderMaterial = mesh[0]
		if not arr.is_empty():
			m.set_shader_parameter("bruises", arr)
		m.set_shader_parameter("bruise_count", arr.size())


## The bruise colour for `skin`: darker, a little more saturated, its hue
## moved toward purple.
static func tone(skin: Color) -> Color:
	var d := wrapf(PURPLE - skin.h, -0.5, 0.5)       # signed turns to purple
	var hue := skin.h + signf(d) * minf(absf(d), PURPLE_SHIFT * strength)
	return Color.from_hsv(fposmod(hue, 1.0), minf(skin.s + SATURATE * strength, 1.0), skin.v * (1.0 - DARKEN * strength))
