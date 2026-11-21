extends Node3D
## The knocked-silly ring (event_icons.gd "knock", a head blow of face.gd
## KNOCK_DRAIN or more, in place of the daze spiral): a level white hoop over the
## head with STARS stars on it, the whole turning slowly. The hoop is broken
## where each star sits, so it reads as threading through them. The hoop is a
## ribbon facing the camera (knock_arc.gdshader: white, a thin edge in the tint
## so it shows on pale clay); stars on the far side are drawn smaller, so it
## reads as a ring seen from above. Drawn over everything, like the other icons;
## the hoop under the stars.

const STARS := 3
const RADIUS := 0.22          # m, the hoop
const STAR_SIZE := 0.17       # m across a star at the front of the hoop
const BACK_SHRINK := 0.7      # ... this share of that at the back
const TURN := 0.9             # rad/s round the hoop
const BREAK := 0.42           # the hoop stops this many star sizes either side of a star's centre
const LINE := 0.012           # m, the hoop's half width
const SEGS := 16              # segments per piece of hoop between stars

static var _arc_material: ShaderMaterial

var _stars: Array = []        # MeshInstance3D
var _arcs: MeshInstance3D
var _mesh: ImmediateMesh


## `star`: the star icon's material (icon.gdshader); `quad`: its centred mesh.
func setup(star: ShaderMaterial, quad: Mesh, tint: Color) -> void:
	for i in STARS:
		var mi := MeshInstance3D.new()
		mi.mesh = quad
		mi.material_override = star
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi.set_instance_shader_parameter("tint", tint)
		add_child(mi)
		_stars.append(mi)
	if _arc_material == null:
		_arc_material = ShaderMaterial.new()
		_arc_material.shader = load("res://knock_arc.gdshader")
		_arc_material.render_priority = 10       # under the stars (11)
	_mesh = ImmediateMesh.new()
	_arcs = MeshInstance3D.new()
	_arcs.top_level = true                       # vertices in world space
	_arcs.mesh = _mesh
	_arcs.material_override = _arc_material
	_arcs.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_arcs.set_instance_shader_parameter("tint", tint)
	add_child(_arcs)


## The hoop round `centre` (world) at replay time `t`, grown by the icon
## envelope `e` (0 hidden).
func update(centre: Vector3, e: float, t: float, cam: Camera3D) -> void:
	visible = e > 0.001
	if not visible:
		return
	var to_cam := Vector3.BACK
	if cam:
		to_cam = cam.global_position - centre
		to_cam.y = 0.0
		to_cam = to_cam.normalized() if to_cam.length() > 1e-4 else Vector3.BACK
	var r := RADIUS * e
	var step := TAU / STARS
	var a0 := t * TURN
	var gap := PackedFloat32Array()      # each star's half break in the hoop, radians
	for i in STARS:
		var a := a0 + i * step
		var d := Vector3(cos(a), 0.0, sin(a))
		var size := STAR_SIZE * e * lerpf(BACK_SHRINK, 1.0, 0.5 + 0.5 * d.dot(to_cam))
		var mi: MeshInstance3D = _stars[i]
		mi.global_position = centre + d * r
		mi.scale = Vector3.ONE * size
		gap.append(minf(BREAK * size / maxf(r, 1e-4), 0.45 * step))

	_mesh.clear_surfaces()
	_mesh.surface_begin(Mesh.PRIMITIVE_TRIANGLES)
	var eye := cam.global_position if cam else centre + Vector3(0, 1, 3)
	var w := LINE * e
	for i in STARS:
		var from := a0 + i * step + gap[i]
		var to := a0 + (i + 1) * step - gap[(i + 1) % STARS]
		var pts := PackedVector3Array()
		for k in SEGS + 1:
			var a := lerpf(from, to, float(k) / SEGS)
			pts.append(centre + Vector3(cos(a), 0.0, sin(a)) * r)
		for k in SEGS:
			var n0 := _across(pts, k, eye) * w
			var n1 := _across(pts, k + 1, eye) * w
			_quad(pts[k] - n0, pts[k] + n0, pts[k + 1] - n1, pts[k + 1] + n1)
	_mesh.surface_end()


## Unit vector across the line at point k, in the plane facing the eye.
func _across(pts: PackedVector3Array, k: int, eye: Vector3) -> Vector3:
	var tan := pts[mini(k + 1, pts.size() - 1)] - pts[maxi(k - 1, 0)]
	var n := tan.cross(eye - pts[k])
	return n.normalized() if n.length() > 1e-6 else Vector3.UP


## Two triangles: a0-a1 one end of the strip, b0-b1 the other (UV.y -1 .. 1 across).
func _quad(a0: Vector3, a1: Vector3, b0: Vector3, b1: Vector3) -> void:
	for v in [[a0, -1.0], [a1, 1.0], [b1, 1.0], [a0, -1.0], [b1, 1.0], [b0, -1.0]]:
		_mesh.surface_set_uv(Vector2(0.0, v[1]))
		_mesh.surface_add_vertex(v[0])
