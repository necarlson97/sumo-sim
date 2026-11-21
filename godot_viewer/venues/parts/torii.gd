@tool
extends "res://venues/venue_part.gd"
## A stone torii (reusable; Lantern Hall's only way into its courtyard),
## simplified: two round pillars leaning in a touch on low round footstones, a
## tie beam (nuki) through them, a short strut (gakuzuka) up its middle to the
## lower lintel (shimaki), and the top lintel (kasagi) sweeping up at both ends.
## The node stands on the floor midway between the pillars' feet, the gate
## spanning its local X (walk through it along Z). Flat-shaded, ink-outlined.

const Kit = preload("res://venues/forest_kit.gd")

@export var span := 3.0:                    # m between the pillars' middles at the foot
	set(v):
		span = v
		changed()
@export var height := 3.7:                  # m to the lower lintel's top
	set(v):
		height = v
		changed()
@export var pillar_r := 0.17:
	set(v):
		pillar_r = v
		changed()
@export var lean := 0.025:                  # rad each pillar leans in
	set(v):
		lean = v
		changed()
@export var sweep := 0.22:                  # m the top lintel's ends rise
	set(v):
		sweep = v
		changed()
@export var role := "stone_light":
	set(v):
		role = v
		changed()
@export var moss := 0.0:
	set(v):
		moss = v
		changed()


func _make(v: Node) -> void:
	var m := Kit.stone_mat(v, role, 0.0, moss, 0.0)
	var line := Kit.line_color(v, v.tone(role))
	var half := span * 0.5
	var shapes: Array = []
	var xfs: Array = []
	for sx in [-1.0, 1.0]:
		var b := Basis(Vector3.BACK, sx * lean)      # the top leans toward the middle
		var foot := Vector3(sx * half, 0, 0)
		var pillar := VenueMesh.lathe(PackedVector2Array([Vector2(0, -0.02), Vector2(pillar_r * 1.06, -0.02),
			Vector2(pillar_r, height * 0.5), Vector2(pillar_r * 0.92, height + 0.02), Vector2(0, height + 0.02)]), 20)
		_put(pillar, m, Transform3D(b, foot), line)
		var stone := Kit.flat(VenueMesh.lathe(PackedVector2Array([Vector2(0, 0), Vector2(pillar_r * 1.75, 0),
			Vector2(pillar_r * 1.75, 0.08), Vector2(pillar_r * 1.35, 0.2), Vector2(0, 0.2)]), 8))
		_put(stone, m, Transform3D(Basis(), foot), line)
		var c := CylinderShape3D.new()
		c.radius = pillar_r * 1.4
		c.height = height
		shapes.append(c)
		xfs.append(Transform3D(Basis(), foot + Vector3(0, height * 0.5, 0)))
	# where a pillar's axis is at height y
	var px := func(y: float) -> float: return half - y * tan(lean)
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	# the nuki, through the pillars and out past them
	var ny := height * 0.72
	var nx: float = px.call(ny) + pillar_r + 0.38
	VenueMesh.box_into(st, Vector3(0, ny, 0), Vector3(nx, 0, 0), Vector3(0, 0.13, 0), Vector3(0, 0, 0.08))
	# the shimaki under the kasagi, and the gakuzuka between it and the nuki
	var sy := height - 0.11
	var sxx: float = px.call(sy) + pillar_r + 0.5
	VenueMesh.box_into(st, Vector3(0, sy, 0), Vector3(sxx, 0, 0), Vector3(0, 0.11, 0), Vector3(0, 0, 0.1))
	var gy0 := ny + 0.13
	var gy1 := sy - 0.11
	VenueMesh.box_into(st, Vector3(0, (gy0 + gy1) * 0.5, 0), Vector3(0.14, 0, 0), Vector3(0, (gy1 - gy0) * 0.5, 0), Vector3(0, 0, 0.065))
	_put(Kit.flat(st.commit()), m, Transform3D.IDENTITY, line)
	_put(_kasagi(sxx + 0.42), m, Transform3D.IDENTITY, line)
	collide(shapes, xfs)


func _put(mesh: Mesh, m: Material, xf: Transform3D, line: Color) -> void:
	var mi := put_mesh(mesh, m, xf)
	mi.add_child(VenueMesh.hull_outline(mesh, line, 0.012))


## The top lintel: a beam a little deeper at the top than the bottom, its
## middle flat and its ends sweeping up (`sweep`), cut at a slant.
func _kasagi(reach: float) -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var y0 := height
	var n := 16
	var rings: Array = []
	for i in n + 1:
		var x := lerpf(-reach, reach, float(i) / n)
		var t := absf(x) / reach
		var lift := sweep * pow(t, 3.0)
		var hb := 0.14 + 0.03 * t       # half its depth at the bottom (z)
		var ht := 0.2 + 0.04 * t        # ... at the top
		var tall := 0.24
		var cut := 0.0
		if i == 0 or i == n:
			cut = 0.06 * signf(x)          # the end cut leans outward at the top
		rings.append([Vector3(x, y0 + lift, -hb), Vector3(x, y0 + lift, hb),
			Vector3(x + cut, y0 + lift + tall, ht), Vector3(x + cut, y0 + lift + tall, -ht)])
	for i in n:
		var a: Array = rings[i]
		var b: Array = rings[i + 1]
		for k in 4:
			var k1 := (k + 1) % 4
			var p := [a[k], a[k1], b[k1], b[k]]
			var nrm: Vector3 = ((p[1] as Vector3) - (p[0] as Vector3)).cross((p[3] as Vector3) - (p[0] as Vector3)).normalized()
			var mid := ((a[0] as Vector3) + (a[2] as Vector3)) * 0.5
			if nrm.dot((p[0] as Vector3) - mid) < 0.0:
				nrm = -nrm
			VenueMesh.tri(st, p[0], p[1], p[2], nrm)
			VenueMesh.tri(st, p[0], p[2], p[3], nrm)
	for e in [[rings[0], -1.0], [rings[n], 1.0]]:
		var r: Array = e[0]
		var nrm := ((r[1] as Vector3) - (r[0] as Vector3)).cross((r[3] as Vector3) - (r[0] as Vector3)).normalized()
		if nrm.x * float(e[1]) < 0.0:
			nrm = -nrm
		VenueMesh.tri(st, r[0], r[1], r[2], nrm)
		VenueMesh.tri(st, r[0], r[2], r[3], nrm)
	return st.commit()


## Whether the world point `xz` lies under a pillar's footstone.
func ground_covered(xz: Vector2) -> bool:
	for sx in [-1.0, 1.0]:
		var o := global_transform * Vector3(sx * span * 0.5, 0, 0)
		if Vector2(o.x, o.z).distance_to(xz) < pillar_r * 1.9:
			return true
	return false
