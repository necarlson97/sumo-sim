extends Node3D
## A kesho-mawashi's apron, built to fit one posed wrestler (posed_wrestler.gd).
##
## The wrestler's own mawashi geom is the belt; this adds the apron that hangs
## in front of it, from a little above the belt to just above the ankles. Its
## outline is an hourglass (wide at the top, pinched below the belt, flaring to
## the hem); across, it is bowed gently round the belly; down, it rests on the
## body and then hangs straight, only ever pushed further out (by the belly, the
## thighs) as it falls, never back in. It's a thin slab so the ink outline wraps it.
##
## Colours (kesho.gdshader): the belt, the part above it and the hem band in the
## wrestler's mawashi colour, the middle in `robe`. On the top section, their
## stable's icon (banzuke_ink.gd stable_icon: assets/stables/<id>.png as a
## silhouette) in a near-white tint of `ink`'s hue; on the middle, in white, the
## shikona's kanji top to bottom in a heavy, blocky gothic face
## (fonts/DelaGothicOne-Regular.ttf), as big as the column's width allows and
## stacked by their inked outlines KANJI_GAP apart (close, never touching),
## the block centred in what's left.
##
## Call fit() once the wrestler is posed and in the tree: it measures the body
## where it stands and parents itself to the pelvis. With `fringe`, the hem is
## raised to end FRINGE_LEN over the ankles and a fringe of simulated tassels
## hangs from it to them (kesho_fringe.gd, in `fringe_node`: add it to the tree
## where something clocks it); without, the fringe is only painted on the hem.

const Style = preload("res://style.gd")
const Fringe = preload("res://kesho_fringe.gd")
const BanzukeInk = preload("res://banzuke_ink.gd")
const KANJI_FONT := preload("res://fonts/DelaGothicOne-Regular.ttf")

const NU := 17               # vertices across
const NV := 44               # ... and down
const GAP := 0.012           # m kept clear of the body
const THICK := 0.016         # m, front face to back face
const BOW := 0.9             # 1/m: the front sits BOW * z^2 further back at the sides
const HEM_CLEAR := 0.16      # hem height above the clay, as a share of the belt's height
const TEXT_PX := 256         # text image width
const INK_SAT := 0.13        # the lettering: ink's hue at this saturation ...
const INK_VAL := 0.98        # ... and value
const ICON_H := 0.72         # stable icon's height, as a share of the top section's
const ICON_W := 0.6          # ... and at most this share of the apron's width there
const KANJI_INK := Color.WHITE
const TEXT_U_HALF := 0.4     # kanji column's half-width, as a share of the apron's at the waist
const KANJI_GAP := 0.07      # space between kanji's inked boxes, as a share of their size (em)
const INK_REF := 100         # px size the glyph outlines are measured at
const KANJI_W := 0.96        # kanji size at most this share of the column's width

## Geoms the apron rests on or hangs past.
const SOLID := ["mawashi", "abdomen", "thigh_l", "thigh_r", "shin_l", "shin_r"]

var mesh_instance: MeshInstance3D
var material: ShaderMaterial
var _text_vp: SubViewport
var fringe_node: Node3D      # fit(..., fringe): kesho_fringe.gd, not yet in the tree


## `w`: a placed posed_wrestler; `belt`, `robe`, `ink`: the colours (the
## lettering takes only ink's hue); `kanji`: the shikona to write down the
## middle; `stable`: the stable id whose icon goes on the top section ("" for none).
func fit(w, belt: Color, robe: Color, ink: Color, kanji: String, stable := "", fringe := false) -> void:
	ink = Color.from_hsv(ink.h, INK_SAT, INK_VAL)
	var pelvis: Node3D = w.pelvis
	pelvis.add_child(self)
	transform = Transform3D.IDENTITY
	var to_local := pelvis.global_transform.affine_inverse()

	# the belt: the mawashi capsule, lying across the body
	var mg: Dictionary = w.geoms["mawashi"][1]
	var mm: MeshInstance3D = w.geoms["mawashi"][0]
	var belt_c: Vector3 = to_local * mm.global_position
	var belt_r := float(mg["size"][0])
	var belt_half := float(mg["size"][1]) / 2.0
	var ground_y: float = (to_local * Vector3(pelvis.global_position.x, 0.0, pelvis.global_position.z)).y

	var caps := []         # [a, b, radius] in the pelvis frame
	var ankle_y := INF     # the shins' lower ends: the ankles
	for kind in SOLID:
		if not w.geoms.has(kind):
			continue
		var g: Dictionary = w.geoms[kind][1]
		var mi: MeshInstance3D = w.geoms[kind][0]
		var xf := to_local * mi.global_transform
		var r := float(g["size"][0])
		var half := maxf(float(g["size"][1]) / 2.0 - r, 0.0)
		var axis := xf.basis.y.normalized() * half
		caps.append([xf.origin + axis, xf.origin - axis, r])
		if kind.begins_with("shin"):
			ankle_y = minf(ankle_y, minf((xf.origin + axis).y, (xf.origin - axis).y))

	# the apron's span: a little over the belt's top down to just off the clay
	var y_top := belt_c.y + belt_r * 0.55
	var y_belt := belt_c.y - belt_r * 0.85
	var y_hem := lerpf(ground_y, belt_c.y, HEM_CLEAR)
	if fringe and ankle_y < INF:
		y_hem = ankle_y + Fringe.FRINGE_LEN
	var half_w := belt_half * 0.78

	# front profile x(y) along the centre line, z = 0: rest on the body, then hang
	var xs := PackedFloat32Array()
	var ys := PackedFloat32Array()
	var x_prev := -INF
	for j in NV:
		var v := float(j) / (NV - 1)
		var y := lerpf(y_top, y_hem, v)
		var x := x_prev
		var hw := _half_width(v) * half_w
		for i in 9:
			var z := lerpf(-hw, hw, i / 8.0)
			x = maxf(x, _front_x(caps, y, z) + GAP + THICK + BOW * z * z)
		xs.append(x)
		ys.append(y)
		x_prev = x

	# arc lengths down the profile, so the colour bands keep their sizes in metres
	var arc := PackedFloat32Array([0.0])
	for j in range(1, NV):
		arc.append(arc[j - 1] + Vector2(xs[j] - xs[j - 1], ys[j] - ys[j - 1]).length())
	var length := arc[NV - 1]

	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var front := []
	var back := []
	for j in NV:
		var v := arc[j] / length
		var hw := _half_width(float(j) / (NV - 1)) * half_w
		var row_f := []
		var row_b := []
		for i in NU:
			var u := float(i) / (NU - 1)
			var z := lerpf(-hw, hw, u)
			var x := xs[j] - BOW * z * z
			row_f.append([Vector3(x, ys[j], z), Vector2(1.0 - u, v)])
			row_b.append([Vector3(x - THICK, ys[j], z), Vector2(1.0 - u, v)])
		front.append(row_f)
		back.append(row_b)
	var hem_line := PackedVector3Array()     # mid-thickness along the hem, side to side
	for i in NU:
		hem_line.append(((front[NV - 1][i][0] as Vector3) + (back[NV - 1][i][0] as Vector3)) * 0.5)
	_grid(st, front, 1.0, false)
	_grid(st, back, 0.0, true)
	# edges: top, hem and both sides, each a strip between the faces
	var top_f: Array = front[0]
	var top_b: Array = back[0]
	var hem_f: Array = front[NV - 1]
	var hem_b: Array = back[NV - 1]
	_strip(st, top_b, top_f)
	_strip(st, hem_f, hem_b)
	var left_f := []
	var left_b := []
	var right_f := []
	var right_b := []
	for j in NV:
		left_f.append(front[j][0])
		left_b.append(back[j][0])
		right_f.append(front[j][NU - 1])
		right_b.append(back[j][NU - 1])
	_strip(st, left_f, left_b)
	_strip(st, right_b, right_f)
	st.generate_normals()

	# colour bands (UV.y): belt bottom, hem band, fringe
	var belt_end := 0.0
	for j in NV:
		if ys[j] >= y_belt:
			belt_end = arc[j] / length
	var hem_band := 0.11 * length
	var hem_start := 1.0 - hem_band / length
	var fringe_start := 1.0 - 0.45 * hem_band / length if not fringe else 2.0   # a real fringe: none painted

	# the kanji: one column down the middle section
	var mid_top := belt_end + 0.035
	var mid_bot := hem_start - 0.04
	var waist := _half_width(0.5) * half_w * 2.0
	var u_half := TEXT_U_HALF
	var col_w := waist * u_half * 2.0
	var col_h := (mid_bot - mid_top) * length
	var aspect := col_h / maxf(col_w, 1e-3)
	_text_vp = _text_image(kanji, KANJI_INK, Vector2i(TEXT_PX, int(TEXT_PX * aspect)))

	# the stable's icon, square in metres, centred on the top section
	var icon: Texture2D = BanzukeInk.stable_icon(stable) if stable != "" else null
	var band_h := belt_end * length
	var band_w := _half_width(belt_end * 0.5) * half_w * 2.0
	var ih := minf(band_h * ICON_H, band_w * ICON_W)
	var iw := ih * (icon.get_width() / float(icon.get_height()) if icon else 1.0)
	var icon_rect := Vector4(0.5 - iw / band_w / 2.0, (band_h - ih) / 2.0 / length,
		0.5 + iw / band_w / 2.0, (band_h + ih) / 2.0 / length)
	add_child(_text_vp)

	material = ShaderMaterial.new()
	material.shader = Style.shader("kesho")
	material.set_shader_parameter("belt", belt)
	material.set_shader_parameter("robe", robe)
	material.set_shader_parameter("ink", ink)
	material.set_shader_parameter("shade", Style.SHADE)
	material.set_shader_parameter("belt_end", belt_end)
	material.set_shader_parameter("hem_start", hem_start)
	material.set_shader_parameter("fringe_start", fringe_start)
	material.set_shader_parameter("text", _text_vp.get_texture())
	material.set_shader_parameter("text_rect", Vector4(0.5 - u_half, mid_top, 0.5 + u_half, mid_bot))
	if icon:
		material.set_shader_parameter("icon", icon)
		material.set_shader_parameter("icon_rect", icon_rect)
		material.set_shader_parameter("icon_ink", ink)
	var o := ShaderMaterial.new()
	o.shader = Style.shader("outline")
	o.set_shader_parameter("color", belt.darkened(0.55).lerp(Style.INK, 0.4))
	o.set_shader_parameter("width", 0.006)
	material.next_pass = o

	mesh_instance = MeshInstance3D.new()
	mesh_instance.mesh = st.commit()
	mesh_instance.material_override = material
	add_child(mesh_instance)

	if fringe:
		fringe_node = Fringe.new()
		fringe_node.name = "Fringe"
		fringe_node.setup(w, hem_line, belt)


## The hourglass: half-width at v (0 top .. 1 hem), as a share of the widest.
static func _half_width(v: float) -> float:
	var waist := 0.3
	if v < waist:
		var k := (waist - v) / waist
		return 0.84 + 0.16 * k * k
	var k := (v - waist) / (1.0 - waist)
	return 0.84 + 0.24 * k * k


## The front-most x of the body at height y, depth z (in the pelvis frame), or
## -INF if no geom reaches there.
static func _front_x(caps: Array, y: float, z: float) -> float:
	var best := -INF
	for c in caps:
		var a: Vector3 = c[0]
		var b: Vector3 = c[1]
		var r: float = c[2]
		# march back from well in front until within r of the segment
		var x := 0.8
		while x > -0.4:
			var p := Vector3(x, y, z)
			var ab := b - a
			var t := clampf((p - a).dot(ab) / maxf(ab.length_squared(), 1e-9), 0.0, 1.0)
			if p.distance_to(a + ab * t) <= r:
				best = maxf(best, x)
				break
			x -= 0.005
	return best


## Two-sided grid of rows of [pos, uv]: COLOR.r = `tag` (1 front, 0 back).
static func _grid(st: SurfaceTool, rows: Array, tag: float, flip: bool) -> void:
	for j in rows.size() - 1:
		for i in (rows[j] as Array).size() - 1:
			var a = rows[j][i]
			var b = rows[j][i + 1]
			var c = rows[j + 1][i]
			var d = rows[j + 1][i + 1]
			var tris := [[a, c, b], [b, c, d]] if not flip else [[a, b, c], [b, d, c]]
			for tri in tris:
				for vtx in tri:
					st.set_color(Color(tag, 0, 0))
					st.set_uv(vtx[1])
					st.add_vertex(vtx[0])


## A strip of quads between two matching polylines of [pos, uv].
static func _strip(st: SurfaceTool, l1: Array, l2: Array) -> void:
	for i in l1.size() - 1:
		var quad := [[l1[i], l2[i], l1[i + 1]], [l1[i + 1], l2[i], l2[i + 1]]]
		for tri in quad:
			for vtx in tri:
				st.set_color(Color(0, 0, 0))
				st.set_uv(vtx[1])
				st.add_vertex(vtx[0])


## A transparent image of `kanji` in one column, top to bottom, drawn once.
static func _text_image(kanji: String, color: Color, size: Vector2i) -> SubViewport:
	var vp := SubViewport.new()
	vp.size = size
	vp.transparent_bg = true
	vp.disable_3d = true
	vp.render_target_update_mode = SubViewport.UPDATE_ONCE
	var canvas := Control.new()
	canvas.size = Vector2(size)
	vp.add_child(canvas)
	var W := float(size.x)
	var top := 0.0
	# kanji as big as fits, stacked by their inked boxes (not their ems) with
	# KANJI_GAP between, the block centred
	var inks: Array = []
	var ink_h := 0.0
	var ink_w := 1.0
	for i in kanji.length():
		var r := _ink_rect(kanji.unicode_at(i))
		inks.append(r)
		ink_h += r.size.y
		ink_w = maxf(ink_w, r.size.x)
	var n := maxi(kanji.length(), 1)
	var room := float(size.y) - top
	var k := minf(W * KANJI_W / ink_w, room / maxf(ink_h + (n - 1) * KANJI_GAP * INK_REF, 1.0))
	var px := int(INK_REF * k)
	k = px / float(INK_REF)
	var y0 := top + (room - k * (ink_h + (n - 1) * KANJI_GAP * INK_REF)) / 2.0
	canvas.draw.connect(func():
		var y := y0
		for i in kanji.length():
			var r: Rect2 = inks[i]
			# the ink's top at y, centred across
			var base := Vector2((W - k * r.size.x) / 2.0 - k * r.position.x, y - k * r.position.y)
			canvas.draw_char(KANJI_FONT, base, kanji[i], px, color)
			y += k * (r.size.y + KANJI_GAP * INK_REF))
	return vp


## A glyph's inked box at INK_REF px, from its outline, relative to the pen
## (baseline) position, y down.
static func _ink_rect(code: int) -> Rect2:
	var ts := TextServerManager.get_primary_interface()
	var rid: RID = KANJI_FONT.get_rids()[0]
	var gi := ts.font_get_glyph_index(rid, INK_REF, code, 0)
	var pts: PackedVector3Array = ts.font_get_glyph_contours(rid, INK_REF, gi).get("points", PackedVector3Array())
	if pts.is_empty():
		return Rect2(0, -0.8 * INK_REF, INK_REF, 0.8 * INK_REF)
	var lo := Vector2(INF, INF)
	var hi := -lo
	for p in pts:
		lo = lo.min(Vector2(p.x, p.y))
		hi = hi.max(Vector2(p.x, p.y))
	return Rect2(lo, hi - lo)
