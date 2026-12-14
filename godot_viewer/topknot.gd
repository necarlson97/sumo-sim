extends Node3D
## A wrestler's topknot, in several stylized interpretations (the topknot lab,
## topknot_lab.gd, compares them). Two ranks: "plain" (a chonmage: the queue
## folded forward onto the crown) and "oicho" (the ginkgo leaf: the end spread
## into a fan lying over the crown, tied at its base with a white cord). Meant
## to tell a self-play match's champion from its challenger; nothing uses it yet
## outside the lab.
##
## Every piece is a closed smooth mesh built here (lenses from a top-view
## outline, a deformed sphere for the cap), so the toon outline's inverted hull
## wraps it in one clean line, and pieces lying on the crown are bent to its
## curve.
##
##   var k := Topknot.new(); head_part_node.add_child(k)
##   k.setup(head_center, head_radius, "cap", "oicho", hair_color)
##
## The head's frame: +x forward (the face), +y up.

const Style = preload("res://style.gd")

## style -> what it is (the lab shows this)
const STYLES := {
	"knot": "bare head, the knot alone: a queue / a ginkgo fan lying on the crown",
	"cap": "a flat hair cap with a hairline, the knot on it",
	"crest": "cap, the knot stood up edge-on like a crest (reads side on)",
	"dots": "bare head, geometric: one bun / three buns fanned",
	"semi": "cap, geometric: a short bar / a half-disc fan",
}
const TIE := Color("fbf8f3")      # the motoyui cord (Style.PAPER)
const LINE := 0.006               # outline width, m (a body's is 0.010; these are small)
const CAP_OUT := 1.1              # the cap's radius, in head radii: past the head's 1 cm outline hull,
                                  # whose late pass (outline_late) would paint over anything nearer the skin

var R := 0.11


func setup(center: Vector3, radius: float, style: String, rank: String, color: Color, cap := -1) -> void:
	for c in get_children():
		c.queue_free()
	position = center
	R = radius
	var oicho := rank == "oicho"
	var with_cap: bool = style in ["cap", "crest", "semi"] if cap < 0 else cap == 1
	var hull := 1.0 + 0.011 / R     # the head's outline hull (1 cm), which paints over anything under it
	var lift := maxf(CAP_OUT, hull) if with_cap else hull    # the crown the knot lies on, in head radii
	if with_cap:
		_add(_cap_mesh(), color)
	match style:
		"knot", "cap":
			if oicho:
				_add(_lay(_lens(_ginkgo(), 0.16 * R, 0.08 * R), lift, 0.0), color)
				_add(_lay(_lens(_ellipse(0.08 * R, 0.16 * R), 0.14 * R, 0.05 * R), lift + 0.03, -0.33 * R), TIE)
			else:
				_add(_lay(_lens(_ellipse(0.4 * R, 0.13 * R, 0.15 * R), 0.2 * R, 0.08 * R), lift, -0.02 * R), color)
		"crest":
			var m: ArrayMesh
			if oicho:
				m = _lens(_ginkgo(), 0.06 * R, 0.06 * R)
			else:
				m = _lens(_ellipse(0.36 * R, 0.3 * R, 0.25 * R), 0.06 * R, 0.06 * R)
			var mi := _add(m, color, Vector3(-0.04 * R, R * 1.0, 0))
			mi.rotation = Vector3(-PI / 2.0, 0, 0)   # the outline's z turns up: an upright leaf, edge to the face
			if oicho:
				_add(_ball(0.12 * R), TIE, Vector3(-0.36 * R, R * 0.98, 0))
		"dots":
			if oicho:
				for k in 3:
					var a := (k - 1) * 0.55
					var dir := Vector3(-0.15, 1.0, 0).normalized().rotated(Vector3.RIGHT, a)
					_add(_ball(0.24 * R if k == 1 else 0.18 * R), color, dir * (R * 1.12))
			else:
				_add(_ball(0.22 * R), color, Vector3(-0.15, 1.0, 0).normalized() * (R * 1.12))
		"semi":
			if oicho:
				_add(_lay(_lens(_half_disc(0.55 * R), 0.14 * R, 0.06 * R), lift, -0.2 * R), color)
			else:
				_add(_lay(_lens(_rounded_bar(0.4 * R, 0.12 * R), 0.16 * R, 0.06 * R), lift, -0.02 * R), color)


func _add(m: Mesh, c: Color, at := Vector3.ZERO) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.mesh = m
	mi.position = at
	mi.material_override = Style.toon(c, LINE)
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(mi)
	return mi


# ------------------------------------------------------------------ outlines (x forward, y = z sideways)

## An ellipse of half length `a` (along x), half width `b`; `bulge` > 0 makes its
## front end the wider one (a teardrop).
func _ellipse(a: float, b: float, bulge := 0.0) -> PackedVector2Array:
	var pts := PackedVector2Array()
	for i in 40:
		var t := TAU * i / 40.0
		var x := cos(t)
		pts.append(Vector2(a * x, b * sin(t) * (1.0 + bulge / R * x)))
	return pts


## The ginkgo leaf from above: a narrow stem at the back (-x) opening into a fan
## whose front edge is a shallow arc with a notch in the middle.
func _ginkgo() -> PackedVector2Array:
	var back := -0.36 * R
	var front := 0.56 * R
	var half := 0.58 * R
	var pts := PackedVector2Array()
	var n := 48
	for i in n:
		var t := float(i) / n     # once round: right side forward, the front arc, left side back
		var p: Vector2
		if t < 0.3:                # right edge, stem to front corner (a concave flare)
			var u := t / 0.3
			p = Vector2(lerpf(back, front * 0.82, u), -lerpf(0.06 * R, half, pow(u, 1.6)))
		elif t < 0.7:              # the front arc, corner to corner, notched in the middle
			var u := (t - 0.3) / 0.4
			var ang := lerpf(-1.0, 1.0, u)
			var notch := 0.09 * R * exp(-pow(ang / 0.12, 2.0))
			p = Vector2(front * 0.82 + 0.18 * front * cos(ang * PI / 2.0) - notch, half * ang)
		else:                      # left edge back to the stem
			var u := (t - 0.7) / 0.3
			p = Vector2(lerpf(front * 0.82, back, u), lerpf(half, 0.06 * R, pow(u, 0.625)))
		pts.append(p)
	return pts


## A half disc of radius `r`: its straight edge across the back, the arc forward.
func _half_disc(r: float) -> PackedVector2Array:
	var pts := PackedVector2Array()
	for i in 33:   # the arc, right to left
		var a := lerpf(-PI / 2.0, PI / 2.0, i / 32.0)
		pts.append(Vector2(r * cos(a), r * sin(a)))
	for i in range(1, 8):   # back along the straight edge
		pts.append(Vector2(0, lerpf(r, -r, i / 8.0)))
	return pts


func _rounded_bar(half_len: float, half_w: float) -> PackedVector2Array:
	var pts := PackedVector2Array()
	for i in 17:
		var a := lerpf(-PI / 2.0, PI / 2.0, i / 16.0)
		pts.append(Vector2(half_len - half_w + half_w * cos(a), half_w * sin(a)))
	for i in 17:
		var a := lerpf(PI / 2.0, 1.5 * PI, i / 16.0)
		pts.append(Vector2(-half_len + half_w + half_w * cos(a), half_w * sin(a)))
	return pts


# ------------------------------------------------------------------ meshes

## A closed lens over `outline` (star-shaped about its centroid): domed `top` m up
## and `bottom` m down in the middle, meeting in a sharp rim along the outline.
func _lens(outline: PackedVector2Array, top: float, bottom: float, rings := 10) -> ArrayMesh:
	var c := Vector2.ZERO
	for p in outline:
		c += p
	c /= outline.size()
	var n := outline.size()
	var verts := PackedVector3Array()
	verts.append(Vector3(c.x, top, c.y))                 # 0: top pole
	verts.append(Vector3(c.x, -bottom, c.y))             # 1: bottom pole
	# rings 1..rings-1 top, then the same bottom, then the shared rim
	for side in 2:
		for r in range(1, rings):
			var s := float(r) / rings
			var h := sqrt(1.0 - s * s) * (top if side == 0 else -bottom)
			for i in n:
				var p := c + (outline[i] - c) * s
				verts.append(Vector3(p.x, h, p.y))
	var rim := verts.size()
	for i in n:
		verts.append(Vector3(outline[i].x, 0.0, outline[i].y))
	var ring_at := func(side: int, r: int) -> int:     # first index of ring r (1..rings) on that side
		if r == rings:
			return rim
		return 2 + side * (rings - 1) * n + (r - 1) * n
	var tris := PackedInt32Array()
	for side in 2:
		var pole := side
		var r1: int = ring_at.call(side, 1)
		for i in n:
			tris.append_array([pole, r1 + i, r1 + (i + 1) % n])
		for r in range(1, rings):
			var a: int = ring_at.call(side, r)
			var b: int = ring_at.call(side, r + 1)
			for i in n:
				var j := (i + 1) % n
				tris.append_array([a + i, b + i, b + j, a + i, b + j, a + j])
	return _mesh(verts, tris, Vector3(c.x, 0, c.y))


## Bend a lens lying at the origin onto the crown: each vertex drops with the
## head's curve (radius R x `lift`), moved `shift` m forward first, the lens's
## underside sunk a third of its depth into that sphere.
func _lay(m: ArrayMesh, lift := 1.0, shift := 0.0) -> ArrayMesh:
	var arr := m.surface_get_arrays(0)
	var verts: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
	var rb := R * lift
	var low := 0.0
	for v in verts:
		low = minf(low, v.y)
	for i in verts.size():
		var v := verts[i] + Vector3(shift, 0, 0)
		var d := minf(v.x * v.x + v.z * v.z, rb * rb * 0.9)
		verts[i] = Vector3(v.x, v.y - low * 0.67 + sqrt(rb * rb - d), v.z)
	return _mesh(verts, arr[Mesh.ARRAY_INDEX], Vector3.ZERO, false)


func _ball(r: float) -> SphereMesh:
	var s := SphereMesh.new()
	s.radius = r
	s.height = 2.0 * r
	s.radial_segments = 24
	s.rings = 12
	return s


## The hair cap: the head's sphere a little bigger above a hairline (high on the
## forehead, round over the ears, low at the nape), then a lip turning in under
## the skin. Built in rings round the hairline plane's normal, so the hairline is
## one exact ring of the mesh (crisp, no stair steps).
func _cap_mesh() -> ArrayMesh:
	var nrm := Vector3(-0.575, 0.818, 0.0)    # the hairline plane: front 50Â° up, nape 20Â° down
	var edge := acos(0.262)                    # its angle from that normal
	var ax := nrm.cross(Vector3.FORWARD).normalized()
	var ay := nrm.cross(ax)
	var rings := 18
	var lon_n := 64
	var verts := PackedVector3Array([nrm * R * CAP_OUT])
	for i in range(1, rings + 2):              # rings + 1: the lip, under the skin
		var ang := edge * minf(float(i) / rings, 1.0)
		var rad := R * (CAP_OUT if i <= rings else 0.8)
		for j in lon_n:
			var lon := TAU * j / lon_n
			var dir := nrm * cos(ang) + (ax * cos(lon) + ay * sin(lon)) * sin(ang)
			verts.append(dir * rad)
	var tip := verts.size()
	verts.append(nrm * R * 0.5)                # the lip closes on a point inside the head
	var tris := PackedInt32Array()
	for j in lon_n:
		tris.append_array([0, 1 + j, 1 + (j + 1) % lon_n])
	for i in rings:
		var a := 1 + i * lon_n
		var b := a + lon_n
		for j in lon_n:
			var k := (j + 1) % lon_n
			tris.append_array([a + j, b + j, b + k, a + j, b + k, a + k])
	var last := 1 + rings * lon_n
	for j in lon_n:
		tris.append_array([tip, last + j, last + (j + 1) % lon_n])
	return _mesh(verts, tris, nrm * R * 0.3)


## An ArrayMesh with smooth normals; each triangle turned to face away from `inside`
## (`orient` false: `tris` already wind as Godot's front faces do, kept).
func _mesh(verts: PackedVector3Array, tris: PackedInt32Array, inside: Vector3, orient := true) -> ArrayMesh:
	var normals := PackedVector3Array()
	normals.resize(verts.size())
	var idx := PackedInt32Array()
	for t in range(0, tris.size(), 3):
		var a := tris[t]
		var b := tris[t + 1]
		var c := tris[t + 2]
		var n := (verts[b] - verts[a]).cross(verts[c] - verts[a])
		if n.length_squared() < 1e-20:
			continue
		if not orient:      # clockwise: the cross points in
			normals[a] -= n
			normals[b] -= n
			normals[c] -= n
			idx.append_array([a, b, c])
			continue
		if n.dot((verts[a] + verts[b] + verts[c]) / 3.0 - inside) < 0.0:
			n = -n
			var s := b
			b = c
			c = s
		normals[a] += n
		normals[b] += n
		normals[c] += n
		idx.append_array([a, c, b])       # Godot's front faces wind clockwise
	for i in normals.size():
		normals[i] = normals[i].normalized() if normals[i].length_squared() > 0.0 else Vector3.UP
	var arr := []
	arr.resize(Mesh.ARRAY_MAX)
	arr[Mesh.ARRAY_VERTEX] = verts
	arr[Mesh.ARRAY_NORMAL] = normals
	arr[Mesh.ARRAY_INDEX] = idx
	var m := ArrayMesh.new()
	m.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
	return m
