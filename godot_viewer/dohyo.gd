extends Node3D
## The dohyo (dohyo.tscn), for stages that wrestle on it (the replay's "dohyo"):
## a raised, light-gray clay square with sloped sides, the ring of straw bales
## (tawara) and a square of bales along its top edge, on a pale floor that
## fades into the background. Its shape comes from data/dohyo.json
## (DohyoShape), which the physics uses too. flat_ground.tscn is the flat
## stages' counterpart; replay_viewer.gd picks one.

const DohyoShape = preload("res://dohyo_shape.gd")
const Style = preload("res://style.gd")
const CameraCollide = preload("res://camera_collide.gd")


## `radius` is the replay's ring (the bales' inner edge).
var floor_material: ShaderMaterial    # the floor plane's (venues recolour it)
var mound_material: ShaderMaterial    # the mound's (clay_wear.gd marks it)


func setup(radius: float) -> void:
	var TOP := DohyoShape.value("clay_top_half")
	var BASE := DohyoShape.value("clay_base_half")
	var DEPTH := DohyoShape.value("clay_height")
	var BALE := DohyoShape.value("bale_radius")

	var floor_mi := MeshInstance3D.new()
	var plane := PlaneMesh.new()
	plane.size = Vector2(60, 60)
	floor_mi.mesh = plane
	floor_mi.position.y = -DEPTH
	floor_material = _dohyo_mat(radius, BALE, true)
	floor_mi.material_override = floor_material
	floor_mi.material_override.set_shader_parameter("base_half", BASE)   # clay spilled round the foot
	add_child(floor_mi)

	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var top := [Vector3(-TOP, 0, -TOP), Vector3(TOP, 0, -TOP), Vector3(TOP, 0, TOP), Vector3(-TOP, 0, TOP)]
	var foot := [Vector3(-BASE, -DEPTH, -BASE), Vector3(BASE, -DEPTH, -BASE), Vector3(BASE, -DEPTH, BASE), Vector3(-BASE, -DEPTH, BASE)]
	_quad(st, top[0], top[1], top[2], top[3])
	for i in 4:
		var j := (i + 1) % 4
		_quad(st, foot[i], foot[j], top[j], top[i])
	var mound := MeshInstance3D.new()
	mound.mesh = st.commit()
	mound_material = _dohyo_mat(radius, BALE, false)
	mound.material_override = mound_material
	add_child(mound)

	# for the camera to slide along (camera_collide.gd): the mound and the floor
	var hull := ConvexPolygonShape3D.new()
	hull.points = PackedVector3Array(top + foot)
	CameraCollide.add_collider(self, CameraCollide.floor_shape(-DEPTH) + [hull])

	# ring of bales, sunk to half their height; an even count puts a seam where
	# the straw pattern wraps round
	var rope := MeshInstance3D.new()
	var torus := TorusMesh.new()
	torus.inner_radius = radius
	torus.outer_radius = radius + 2.0 * BALE
	torus.rings = 128
	torus.ring_segments = 16
	rope.mesh = torus
	var count := 2 * roundi(TAU * (radius + BALE) / 0.62 / 2.0)
	rope.material_override = _straw_mat(true, count)
	add_child(rope)

	var edge := TOP - DohyoShape.value("edge_bale_inset")
	for i in 4:
		var bale := MeshInstance3D.new()
		var cap := CapsuleMesh.new()
		cap.radius = BALE
		cap.height = 2.0 * edge + 2.0 * BALE
		cap.radial_segments = 16
		bale.mesh = cap
		bale.material_override = _straw_mat(false, 0)
		var a := i * PI / 2.0
		bale.transform = Transform3D(Basis(Vector3.UP, a) * Basis(Vector3(0, 0, 1), PI / 2.0),
			Vector3(sin(a), 0, cos(a)) * edge)
		add_child(bale)


## One flat-shaded quad of the mound, its normal facing up / away from the
## middle (dohyo.gdshader draws both sides, so winding doesn't matter).
func _quad(st: SurfaceTool, a: Vector3, b: Vector3, c: Vector3, d: Vector3) -> void:
	var n := (b - a).cross(d - a).normalized()
	var mid := (a + c) * 0.5
	if n.dot(Vector3(mid.x, 0.01, mid.z)) < 0.0:
		n = -n
	for v in [a, b, c, a, c, d]:
		st.set_normal(n)
		st.add_vertex(v)


func _dohyo_mat(radius: float, bale: float, is_floor: bool) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	if is_floor:
		# it fades out far off, so it's transparent: first of all transparent things,
		# so translucent effects (which mostly write no depth) land over it
		m.shader = load("res://dohyo_floor.gdshader")
		m.render_priority = -120     # (before the bodies' marks and lines: Style.toon)
	else:
		m.shader = load("res://dohyo.gdshader")    # opaque
	m.set_shader_parameter("ring_radius", radius)
	m.set_shader_parameter("bale", bale)
	m.set_shader_parameter("is_floor", is_floor)
	m.set_shader_parameter("fade_to", Style.HORIZON)
	if is_floor:
		m.set_shader_parameter("clay", Color(0.84, 0.81, 0.87))
		m.set_shader_parameter("clay_dark", Color(0.81, 0.78, 0.85))
	return m


func _straw_mat(ring: bool, count: int) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = load("res://straw.gdshader")
	m.set_shader_parameter("ring", ring)
	if ring:
		m.set_shader_parameter("count", float(count))
	return m
