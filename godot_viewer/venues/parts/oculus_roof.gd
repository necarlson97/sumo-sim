@tool
extends "res://venues/venue_part.gd"
## A stadium roof that doesn't close: from a rim ring on the bowl's columns
## (`rim`: their apothem, `rim_y` m above the floor) it arches up and in to a
## compression ring round an open oculus (`oculus` m apothem, `oculus_y`
## high). `sides` steel I-beam ribs (one over each column), concrete panels
## between them with a purlin ring or two, the rings as thick box beams.
## This node's origin is the floor's middle, as bleachers.gd's.
##
## Cutaway: as the bowl's, a section of roof hides while the camera stands
## outside the podium's plane (`cut`), and the whole roof while the camera is
## above it.

@export var sides := 12:
	set(v):
		sides = maxi(v, 4)
		changed()
@export var rim := 15.8:
	set(v):
		rim = v
		changed()
@export var rim_y := 10.5:
	set(v):
		rim_y = v
		changed()
@export var oculus := 5.4:
	set(v):
		oculus = v
		changed()
@export var oculus_y := 15.5:
	set(v):
		oculus_y = v
		changed()
@export var dome := 1.6:               # how the rise is shaped: 1 straight, higher a rounder dome
	set(v):
		dome = v
		changed()
@export var segments := 8:             # along each rib
	set(v):
		segments = v
		changed()
@export var purlins := PackedFloat32Array([0.38, 0.7]):     # rings at these shares from rim to oculus
	set(v):
		purlins = v
		changed()
@export var rib_depth := 0.75:
	set(v):
		rib_depth = v
		changed()
@export var cut := 7.3:                # m: the bowl's podium apothem (+ a little)
	set(v):
		cut = v
		changed()
@export var open_to_volcano := false:  # leave the panels out of the bay facing the venue's volcano (a part's `volcano_azimuth`: sunset_sky.gd), ribs and rings kept, framing it
	set(v):
		open_to_volcano = v
		changed()
@export_group("Roles")
@export var panel := "tint"
@export var steel := "base"
@export var ring := "light"

var _sectors: Array = []      # [Node3D, outward direction]


## The rib's line at share s (0 rim .. 1 oculus): (apothem, height).
func _at(s: float) -> Vector2:
	var r := lerpf(rim, oculus, s)
	var y := rim_y + (oculus_y - rim_y) * (1.0 - pow(1.0 - s, dome))
	return Vector2(r, y)


func _make(v: Node) -> void:
	_sectors.clear()
	var t := tan(PI / sides)
	var k_c := 1.0 / cos(PI / sides)
	var open := _open_bay(v)
	for i in sides:
		var b := Basis(Vector3.UP, -TAU * i / sides)
		var sec := Node3D.new()
		sec.name = "Roof%d" % i
		put(sec, Transform3D(b, Vector3.ZERO))
		_sectors.append([sec, b * Vector3.FORWARD])
		# panels: a strip of flat quads between the two corner lines, facing down
		var st := SurfaceTool.new()
		st.begin(Mesh.PRIMITIVE_TRIANGLES)
		for j in segments:
			var p0 := _at(float(j) / segments)
			var p1 := _at(float(j + 1) / segments)
			var a := Vector3(-p0.x * t, p0.y, -p0.x)
			var bb := Vector3(p0.x * t, p0.y, -p0.x)
			var c := Vector3(p1.x * t, p1.y, -p1.x)
			var d := Vector3(-p1.x * t, p1.y, -p1.x)
			var n := (c - bb).cross(a - bb).normalized()
			if n.y > 0.0:
				n = -n
			var lift := -n * 0.02 + Vector3(0, rib_depth * 0.5, 0)
			VenueMesh.tri(st, a + lift, bb + lift, c + lift, n)
			VenueMesh.tri(st, a + lift, c + lift, d + lift, n)
			# and the top, facing up (seen from high cameras outside)
			VenueMesh.tri(st, a + lift + Vector3(0, 0.12, 0), bb + lift + Vector3(0, 0.12, 0), c + lift + Vector3(0, 0.12, 0), -n)
			VenueMesh.tri(st, a + lift + Vector3(0, 0.12, 0), c + lift + Vector3(0, 0.12, 0), d + lift + Vector3(0, 0.12, 0), -n)
		var pm := st.commit()
		if i != open:
			var pmi := MeshInstance3D.new()
			pmi.mesh = pm
			pmi.material_override = _flat(v, panel)
			pmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			sec.add_child(pmi)
		# the rib over this section's left corner, an I-beam in segments
		var rs := SurfaceTool.new()
		rs.begin(Mesh.PRIMITIVE_TRIANGLES)
		var cdir := Vector3(-t, 0, -1).normalized()
		for j in segments:
			var p0 := _at(float(j) / segments)
			var p1 := _at(float(j + 1) / segments)
			var A := cdir * p0.x * k_c + Vector3(0, p0.y, 0)
			var B := cdir * p1.x * k_c + Vector3(0, p1.y, 0)
			var ext := (B - A).normalized() * 0.02
			var up := (B - A).cross(cdir.cross(Vector3.UP)).normalized()
			if up.y < 0.0:
				up = -up
			VenueMesh.ibeam_into(rs, A - ext, B + ext, up, rib_depth, 0.34, 0.06, 0.05)
		_add(sec, rs.commit(), _toon(v, steel, 0.0), 0.014, v)
		# rings: the rim, the purlins, the oculus's compression ring, along this section's chord
		var rings := [[0.0, 0.7, 0.55], [1.0, 0.95, 0.7]]
		for s in purlins:
			rings.append([s, 0.32, 0.26])
		for rg in rings:
			var p := _at(rg[0])
			var h: float = rg[1]
			var w: float = rg[2]
			var gs := SurfaceTool.new()
			gs.begin(Mesh.PRIMITIVE_TRIANGLES)
			var L := p.x * t
			VenueMesh.box_into(gs, Vector3(0, p.y, -p.x), Vector3(L + w * t * 0.5, 0, 0), Vector3(0, h * 0.5, 0), Vector3(0, 0, w * 0.5))
			_add(sec, gs.commit(), _toon(v, ring if rg[0] in [0.0, 1.0] else steel, 0.0), 0.012, v)


## The bay facing the venue's volcano (open_to_volcano), else -1: bay i faces
## compass 360 i / sides (north -Z, east +X), counted in this node's frame.
func _open_bay(v: Node) -> int:
	if not open_to_volcano or v == null:
		return -1
	for p in v._parts(v, []):
		if "volcano_azimuth" in p:
			var az := float(p.volcano_azimuth)
			var f := global_transform.basis.inverse() * Vector3(sin(deg_to_rad(az)), 0.0, -cos(deg_to_rad(az)))
			var local_az := fposmod(rad_to_deg(atan2(f.x, -f.z)), 360.0)
			return int(round(local_az / (360.0 / sides))) % sides
	return -1


## Panels are lit flat (they all face down, away from the sun: toon shading
## would put the whole underside in shade).
func _flat(v: Node, role: String) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	m.albedo_color = v.tone(role)
	m.cull_mode = BaseMaterial3D.CULL_DISABLED
	return m


func _add(sec: Node3D, mesh: Mesh, m: Material, outline: float, v: Node) -> void:
	var mi := MeshInstance3D.new()
	mi.mesh = mesh
	mi.material_override = m
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	sec.add_child(mi)
	if outline > 0.0:
		mi.add_child(VenueMesh.hull_outline(mesh, v.ink(), outline))


func _process(_delta: float) -> void:
	if _sectors.is_empty() or not cutaway():
		return
	var vp := get_viewport()
	var cam := vp.get_camera_3d() if vp else null
	if cam == null:
		return
	var c := to_local(cam.global_position)
	var flat := Vector3(c.x, 0, c.z)
	var above := c.y > oculus_y + 1.0
	for s in _sectors:
		(s[0] as Node3D).visible = not above and flat.dot(s[1]) < cut
