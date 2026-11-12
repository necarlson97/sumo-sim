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
## wrestler's mawashi colour, the middle in `robe`, and the shikona's kanji in
## `ink`, written top to bottom in a brush face (fonts/YujiSyuku-Regular.ttf).
##
## Call fit() once the wrestler is posed and in the tree: it measures the body
## where it stands and parents itself to the pelvis.

const Style = preload("res://style.gd")
const KANJI_FONT := preload("res://fonts/YujiSyuku-Regular.ttf")

const NU := 17               # vertices across
const NV := 44               # ... and down
const GAP := 0.012           # m kept clear of the body
const THICK := 0.016         # m, front face to back face
const BOW := 0.9             # 1/m: the front sits BOW * z^2 further back at the sides
const HEM_CLEAR := 0.16      # hem height above the clay, as a share of the belt's height
const TEXT_PX := 256         # text image width

## Geoms the apron rests on or hangs past.
const SOLID := ["mawashi", "abdomen", "thigh_l", "thigh_r", "shin_l", "shin_r"]

var mesh_instance: MeshInstance3D
var material: ShaderMaterial
var _text_vp: SubViewport


## `w`: a placed posed_wrestler; `belt`, `robe`, `ink`: the colours; `kanji`: the
## shikona to write down the middle.
func fit(w, belt: Color, robe: Color, ink: Color, kanji: String) -> void:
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

	# the apron's span: a little over the belt's top down to just off the clay
	var y_top := belt_c.y + belt_r * 0.55
	var y_belt := belt_c.y - belt_r * 0.85
	var y_hem := lerpf(ground_y, belt_c.y, HEM_CLEAR)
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
	var fringe_start := 1.0 - 0.45 * hem_band / length

	# the kanji: one column down the middle section
	var mid_top := belt_end + 0.05
	var mid_bot := hem_start - 0.04
	var waist := _half_width(0.5) * half_w * 2.0
	var u_half := 0.36            # text column's half-width, as a share of the apron's
	var col_w := waist * u_half * 2.0
	var col_h := (mid_bot - mid_top) * length
	var aspect := col_h / maxf(col_w, 1e-3)
	_text_vp = _text_image(kanji, ink, Vector2i(TEXT_PX, int(TEXT_PX * aspect)))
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
	var o := ShaderMaterial.new()
	o.shader = Style.shader("outline")
	o.set_shader_parameter("color", belt.darkened(0.55).lerp(Style.INK, 0.4))
	o.set_shader_parameter("width", 0.006)
	material.next_pass = o

	mesh_instance = MeshInstance3D.new()
	mesh_instance.mesh = st.commit()
	mesh_instance.material_override = material
	add_child(mesh_instance)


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
	var n := maxi(kanji.length(), 1)
	var cell := float(size.y) / n
	var px := int(minf(size.x * 0.9, cell * 0.9))
	canvas.draw.connect(func():
		var asc := KANJI_FONT.get_ascent(px)
		var desc := KANJI_FONT.get_descent(px)
		for i in kanji.length():
			var cw := KANJI_FONT.get_char_size(kanji.unicode_at(i), px).x
			var base := Vector2((size.x - cw) / 2.0, (i + 0.5) * cell + (asc - desc) / 2.0)
			canvas.draw_char(KANJI_FONT, base, kanji[i], px, color))
	return vp
