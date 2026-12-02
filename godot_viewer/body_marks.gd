extends RefCounted
## Nipples on the chest and a belly button on the abdomen, in a darker shade
## of the wrestler's skin (redder for the nipples).
##
## Nipples are small flattened bumps, toon-shaded like the body. The belly
## button is art from ../assets/belly_buttons, bent onto the belly and lit with
## the body's toon light (toon_mark.gdshader) so it shades with it: outtie.png
## for a wrestler whose roster entry says "outtie", else the art for their
## weight tag (lean / light / medium / heavy / massive).
##
## Both torso capsules lie across the body (axis along z); forward is +x, up is
## +y and the wrestler's left is -z. Marks go on the geom's breath pivot (a node
## at the geom's centre, in body axes), so they breathe with it.

const Face = preload("res://face.gd")
const Roster = preload("res://roster_data.gd")
const Style = preload("res://style.gd")

# all in torso-capsule radii
const NIPPLE_UP := 0.0         # height on the chest
const NIPPLE_SIDE := 0.7       # out from the middle, each side
const NIPPLE_SIZE := 0.085     # radius
const NIPPLE_FLAT := 0.3       # how far the bump stands out, in its own radii
const BUTTON_UP := -0.25       # height on the belly
const BUTTON_HALF := 0.204     # half-width of the art's square
const LIFT := 0.004            # m the art floats off the skin
const GRID := 8

const DARKEN := 0.05            # value lost
const SATURATE := 0.05         # saturation gained
const RED_SHIFT := 0.04        # hue turns moved toward red (nipples only)


## Add the marks for replay geom `g` (only the chest and abdomen get any) to
## `pivot`. `info`: the replay's "faces" entry ({} for old replays).
static func add(g: Dictionary, pivot: Node3D, info: Dictionary) -> void:
	var gname: String = g["name"]
	if g["type"] != "capsule" or not (gname.ends_with("_chest") or gname.ends_with("_abdomen")):
		return
	var rgba: Array = g["rgba"]
	var skin := Color(rgba[0], rgba[1], rgba[2])
	var r: float = g["size"][0]
	var h: float = g["size"][1] / 2.0 - r     # half-length of the straight part
	if gname.ends_with("_chest"):
		var c := tone(skin, RED_SHIFT)
		for s in [-1.0, 1.0]:
			var nip := _nipple(r, h, s * NIPPLE_SIDE * r, c)
			if Style.screen_outlines():
				# part of its wrestler's body in the id buffer (screen_outline_seedline.gdshaderinc),
				# not a "mute" part: it lies flush, so it makes no line of its own, and a
				# line crossing it covers it as it covers the skin round it (as mute it
				# took none, a pink spot over the line)
				var m: ShaderMaterial = (nip.material_override as ShaderMaterial).duplicate()
				m.set_shader_parameter("line_kind", 2)
				nip.material_override = m
				Style.screen_tag(nip, {"a_": 0, "b_": 1}.get(gname.substr(0, 2), 3), skin)     # (the skin's line: it lies in the skin)
			pivot.add_child(nip)
	else:
		pivot.add_child(_belly_button(r, h, _button_art(info), tone(skin, 0.0)))


## A shade darker than `skin`, a little more saturated, and its hue moved
## `red_shift` turns toward red.
static func tone(skin: Color, red_shift: float) -> Color:
	var d := wrapf(skin.h, -0.5, 0.5)          # signed hue turns from red
	var hue := d - signf(d) * minf(absf(d), red_shift)
	return Color.from_hsv(fposmod(hue, 1.0), minf(skin.s + SATURATE, 1.0), skin.v * (1.0 - DARKEN))


static func _button_art(info: Dictionary) -> String:
	var w := Roster.load_entry("wrestlers", str(info.get("name", "")))
	if w.get("outtie", false):
		return "outtie"
	var weight: String = w.get("tags", {}).get("weight", "weight_medium")
	return weight.trim_prefix("weight_")


## The point on the capsule's front `up` above its centre and `side` along its
## axis, and the outward normal there.
static func _front(r: float, h: float, up: float, side: float) -> Array:
	var over := maxf(absf(side) - h, 0.0)     # how far into the rounded end
	var p := Vector3(sqrt(maxf(r * r - up * up - over * over, 0.0)), up, side)
	return [p, (p - Vector3(0, 0, clampf(side, -h, h))).normalized()]


static func _nipple(r: float, h: float, side: float, c: Color) -> MeshInstance3D:
	var s := SphereMesh.new()
	s.radius = NIPPLE_SIZE * r
	s.height = 2.0 * s.radius
	s.radial_segments = 16
	s.rings = 8
	var mi := MeshInstance3D.new()
	mi.mesh = s
	mi.material_override = Style.toon(c, 0.0, true)    # no outline; part of the body (its stencil mark: outline_through.gdshader)
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var at := _front(r, h, NIPPLE_UP * r, side)
	var n: Vector3 = at[1]
	mi.transform = Transform3D(Basis(Quaternion(Vector3.UP, n)) * Basis.from_scale(Vector3(1.0, NIPPLE_FLAT, 1.0)), at[0])
	return mi


## The art on a grid laid over the belly, image left on the wrestler's right.
static func _belly_button(r: float, h: float, art: String, c: Color) -> MeshInstance3D:
	var half := BUTTON_HALF * r
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for j in GRID + 1:
		for i in GRID + 1:
			var u := float(i) / GRID
			var v := float(j) / GRID
			var at := _front(r, h, BUTTON_UP * r + (0.5 - v) * 2.0 * half, (0.5 - u) * 2.0 * half)
			st.set_uv(Vector2(u, v))
			st.set_normal(at[1])
			st.add_vertex(at[0] + at[1] * LIFT)
	for j in GRID:
		for i in GRID:
			var a := j * (GRID + 1) + i
			var b := a + 1
			var d := a + GRID + 1
			for idx in [a, b, d, b, d + 1, d]:
				st.add_index(idx)
	var mi := MeshInstance3D.new()
	mi.mesh = st.commit()
	var m := ShaderMaterial.new()
	m.shader = Style.shader("toon_mark")   # lit like the skin, so it shades with the belly
	m.set_shader_parameter("art", Face._texture("belly_buttons", art))
	m.set_shader_parameter("albedo", c)
	m.set_shader_parameter("shade", Style.SHADE)
	mi.material_override = m
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	return mi
