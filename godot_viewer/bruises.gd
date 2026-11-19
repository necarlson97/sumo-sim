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
## Edge look (toon.gdshader): soft edge half-width (m), how far low-detail
## noise pushes the edge (m) and that noise's frequency (1/m). For trying looks
## (hit lab --bruise-blur, --bruise-wobble=AMP[,FREQ]).
static var blur := 0.0
static var wobble := 0.015
static var wobble_freq := 15.0
## A colour mixed into every bruise (hue and saturation only: the bruise keeps
## its darkness), `tint_mix` of the way (0 none). Hit lab --bruise-tint=HEX[,K].
static var tint := Color("#b57edc")
static var tint_mix := 0.0
## Equal-contrast mode (tone_ok): every bruise sits `contrast` away from its
## skin in OKLab (perceptual distance; 0 falls back to the HSV recipe above), the step
## split between darker, greyer and a hue turn toward OK_PURPLE in the ratio
## `mix` (dark, desaturate, hue): the default is the lilac-on-peach bruise's
## (HSV recipe + 30% lilac). Skins within OK_NEAR degrees of purple turn less
## and darken / grey more. Hit lab --bruise-shift=CONTRAST[,DARK,GREY,HUE].
static var contrast := 0.04
static var mix := Vector3(0.050, 0.020, 0.038)
const OK_PURPLE := Color("#9966cc")
const OK_NEAR := 30.0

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
		var m := Style.own_material(mi)   # its own bruises
		if m == null:
			continue
		var rgba: Array = g["rgba"]
		m.set_shader_parameter("bruise_color", tone(Color(rgba[0], rgba[1], rgba[2])))
		m.set_shader_parameter("bruise_blur", blur)
		m.set_shader_parameter("bruise_wobble", wobble)
		m.set_shader_parameter("bruise_wobble_freq", wobble_freq)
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
## moved toward purple, then `tint` mixed in.
static func tone(skin: Color) -> Color:
	if contrast > 0.0:
		return tone_ok(skin)
	var d := wrapf(PURPLE - skin.h, -0.5, 0.5)       # signed turns to purple
	var hue := skin.h + signf(d) * minf(absf(d), PURPLE_SHIFT * strength)
	var c := Color.from_hsv(fposmod(hue, 1.0), minf(skin.s + SATURATE * strength, 1.0), skin.v * (1.0 - DARKEN * strength))
	if tint_mix > 0.0:
		var m := c.lerp(tint, tint_mix * strength)
		c = Color.from_hsv(m.h, m.s, c.v)
	return c


## The bruise colour for `skin` at a fixed perceptual distance (`contrast`,
## OKLab) from it, so bruises are equally subtle on every skin: part of the
## step darkens, part greys, part turns the hue the short way toward purple.
static func tone_ok(skin: Color) -> Color:
	var lab := _oklab(skin)
	var hue := atan2(lab.z, lab.y)
	var p := _oklab(OK_PURPLE)
	var dh := wrapf(atan2(p.z, p.y) - hue, -PI, PI)
	var w := Vector3(mix.x, mix.y, mix.z * minf(absf(dh) / deg_to_rad(OK_NEAR), 1.0))
	w /= maxf(w.length(), 1e-6)
	var radial := Vector2(cos(hue), sin(hue))
	var tangent := Vector2(-radial.y, radial.x) * signf(dh)
	var ab := (-radial * w.y + tangent * w.z) * contrast * strength
	return _from_oklab(lab + Vector3(-w.x * contrast * strength, ab.x, ab.y))


static func _oklab(c: Color) -> Vector3:
	var r := c.srgb_to_linear()
	var l := 0.4122214708 * r.r + 0.5363325363 * r.g + 0.0514459929 * r.b
	var m := 0.2119034982 * r.r + 0.6806995451 * r.g + 0.1073969566 * r.b
	var s := 0.0883024619 * r.r + 0.2817188376 * r.g + 0.6299787005 * r.b
	l = pow(l, 1.0 / 3.0); m = pow(m, 1.0 / 3.0); s = pow(s, 1.0 / 3.0)
	return Vector3(0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
		1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
		0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)


static func _from_oklab(v: Vector3) -> Color:
	var l := v.x + 0.3963377774 * v.y + 0.2158037573 * v.z
	var m := v.x - 0.1055613458 * v.y - 0.0638541728 * v.z
	var s := v.x - 0.0894841775 * v.y - 1.2914855480 * v.z
	l = l * l * l; m = m * m * m; s = s * s * s
	var c := Color(4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
		-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
		-0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)
	return Color(clampf(c.r, 0.0, 1.0), clampf(c.g, 0.0, 1.0), clampf(c.b, 0.0, 1.0)).linear_to_srgb()
