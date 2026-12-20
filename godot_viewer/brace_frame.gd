extends Node3D
## The dummy's brace (DrillsAll._brace: strike's dummy until A's win's blows are in, lift's helped
## or statue B): a righting push once B's whole body leans past a band from its feet, drawn as a
## level rounded rectangle round B's hips, turned to B's heading (height_hoop.gd's hoop, squared
## off: a frame holding them upright), fitted round B's mawashi and abdomen (`MARGIN` out), in the
## gyoji's robe colour (the stage's doing), what bodies hide of it still faintly there (`XRAY`):
##   armed     a thin pale frame while the brace is on (its share, the hand-hold's on helped lift,
##             paler the less of it)
##   pushing   thicker and deeper toward the robe colour the harder it pushes (its push over its
##             cap), with an arrow outside the frame on the side B leans to, pointing back in the
##             way it pushes, longer the harder
## Hidden while the brace is off. From the replay's "drill_help" rows' "brace" (sumo/replay.py,
## since 2026-12-16): [armed, push / cap, (while pushing) the push's way, Godot [x, z]], and its
## "b_pelvis". `--brace=0` leaves it out (I, the icons, hides it too).

const Style = preload("res://style.gd")

const MARGIN := 0.08                # m between B's hip colliders and the tube's middle
const HALF_MIN := Vector2(0.25, 0.3) # m, half its depth (B's front-back) and width (side to side) at least
const CORNER := 0.1                 # m, the corners' radius
const TUBE := Vector2(0.01, 0.026)  # m, the tube's radius: armed .. pushing at its cap
const XRAY := 0.35                  # opacity of what bodies in front hide of it
const PALE := 0.7                   # armed: the robe this far toward paper (none armed: all the way)
const ARROW_GAP := 0.04             # m between the frame and an arrow's tip
const ARROW_LEN := Vector2(0.08, 0.26)   # m, a light push .. its cap
const ARROW_R := 0.014              # m, the shaft's radius
const SIDES := 10                   # the tube's cross-section
const CORNER_STEPS := 8

var dt := 0.02
var rows: Array = []
var robe := Style.CORAL
var _pelvis: Node3D
var _hip_geoms: Array = []          # [[body, transform in it, radius, length tip to tip (0: sphere)]]: B's mawashi, abdomen
var _half := Vector2.ZERO           # fitted at the first update (the bodies posed)
var _xray: StandardMaterial3D
var _tubes := {}                    # tube radius (0.5 mm steps) -> its ArrayMesh, in the frame's own space
var _mi: MeshInstance3D
var _mat: StandardMaterial3D
var _arrow: Node3D
var _arrow_mat: StandardMaterial3D
var _shaft: MeshInstance3D
var _tip: MeshInstance3D


## False if the replay's brace never acted (then nothing is built).
func setup(data: Dictionary, bodies: Array, colour: Color) -> bool:
	if "--brace=0" in OS.get_cmdline_user_args():
		return false
	var h = data.get("drill_help")
	if not h is Dictionary or not h.has("b_pelvis"):
		return false
	rows = h.get("rows", [])
	if not rows.any(func(r): return r is Dictionary and r.has("brace")):
		return false
	dt = data["dt"]
	robe = colour
	var bp := int(h["b_pelvis"])
	_pelvis = bodies[bp]
	for g in data["geoms"]:
		var b := int(g["body"])
		if (b == bp or b == bp + 1) and str(g["type"]) in ["capsule", "sphere"]:   # (the pelvis, then the abdomen)
			var q: Array = g["quat"]
			var gp: Array = g["pos"]
			_hip_geoms.append([bodies[b], Transform3D(Basis(Quaternion(q[0], q[1], q[2], q[3])), Vector3(gp[0], gp[1], gp[2])),
				float(g["size"][0]), float(g["size"][1]) if str(g["type"]) == "capsule" else 0.0])
	_mat = StandardMaterial3D.new()
	_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_xray = StandardMaterial3D.new()
	_xray.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_xray.no_depth_test = true
	_xray.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_xray.render_priority = -1
	_mat.next_pass = _xray
	_mi = MeshInstance3D.new()
	_mi.material_override = _mat
	_mi.visible = false
	_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(_mi)
	_build_arrow()
	return true


## An arrow along +Y from its tail at 0, unit length (scaled per frame), drawn over everything
## (as height_hoop.gd's).
func _build_arrow() -> void:
	_arrow = Node3D.new()
	_arrow_mat = StandardMaterial3D.new()
	_arrow_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_arrow_mat.no_depth_test = true
	_arrow_mat.render_priority = 12
	_shaft = MeshInstance3D.new()
	var cyl := CylinderMesh.new()
	cyl.top_radius = ARROW_R
	cyl.bottom_radius = ARROW_R
	cyl.height = 1.0
	_shaft.mesh = cyl
	_tip = MeshInstance3D.new()
	var cone := CylinderMesh.new()
	cone.top_radius = 0.0
	cone.bottom_radius = ARROW_R * 2.8
	cone.height = ARROW_R * 7.0
	_tip.mesh = cone
	for mi in [_shaft, _tip]:
		(mi as MeshInstance3D).material_override = _arrow_mat
		(mi as MeshInstance3D).cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		_arrow.add_child(mi)
	add_child(_arrow)


func _row(t: float):
	if rows.is_empty():
		return null
	return rows[clampi(int(round(maxf(t, 0.0) / dt)), 0, rows.size() - 1)]


## Half its depth and width: B's hip colliders' furthest reach along its heading and across, plus MARGIN.
func _fit(fwd: Vector3, side: Vector3) -> Vector2:
	var half := Vector2.ZERO
	var c := _pelvis.global_position
	for gs in _hip_geoms:
		var x: Transform3D = (gs[0] as Node3D).global_transform * (gs[1] as Transform3D)
		var r: float = gs[2]
		var l := maxf(0.5 * float(gs[3]) - r, 0.0)
		for e in [-1.0, 1.0]:
			var p: Vector3 = x * Vector3(0, e * l, 0) - c
			half.x = maxf(half.x, absf(p.dot(fwd)) + r)
			half.y = maxf(half.y, absf(p.dot(side)) + r)
	return Vector2(maxf(half.x + MARGIN, HALF_MIN.x), maxf(half.y + MARGIN, HALF_MIN.y))


## The rounded rectangle's middle line, in its own frame (x forward, z sideways), closed.
func _path() -> PackedVector2Array:
	var pts := PackedVector2Array()
	var inner := _half - Vector2(CORNER, CORNER)
	var centres := [Vector2(inner.x, inner.y), Vector2(-inner.x, inner.y), Vector2(-inner.x, -inner.y), Vector2(inner.x, -inner.y)]
	for c in 4:
		var a0 := PI * 0.5 * c
		for i in CORNER_STEPS + 1:
			var a := a0 + PI * 0.5 * float(i) / CORNER_STEPS
			pts.append(centres[c] + Vector2(cos(a), sin(a)) * CORNER)
	return pts


## The tube `tube` m thick round the rounded rectangle, in its own frame (x forward, y up, z
## sideways): built once per radius (0.5 mm steps; it only changes while the brace pushes).
func _tube(tube: float) -> ArrayMesh:
	var key := roundi(tube * 2000.0)
	if _tubes.has(key):
		return _tubes[key]
	tube = key / 2000.0
	var path := _path()
	var n := path.size()
	var rings: Array = []
	for i in n:
		var p := path[i]
		var d := path[(i + 1) % n] - path[(i - 1 + n) % n]
		var out2 := Vector2(d.y, -d.x).normalized()      # outward in the plane (the path runs anticlockwise)
		var centre := Vector3(p.x, 0.0, p.y)
		var out := Vector3(out2.x, 0.0, out2.y)
		var ring := PackedVector3Array()
		for k in SIDES:
			var a := TAU * k / SIDES
			ring.append(centre + (out * cos(a) + Vector3.UP * sin(a)) * tube)
		rings.append(ring)
	var verts := PackedVector3Array()
	for i in n:
		var r0: PackedVector3Array = rings[i]
		var r1: PackedVector3Array = rings[(i + 1) % n]
		for k in SIDES:
			var k1 := (k + 1) % SIDES
			verts.append_array([r0[k], r1[k], r0[k1], r0[k1], r1[k], r1[k1]])
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = verts
	var m := ArrayMesh.new()
	m.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	_tubes[key] = m
	return m


func update(t: float) -> void:
	if _mi == null:
		return
	var r = _row(t)
	var on: bool = r is Dictionary and r.has("brace")
	_arrow.visible = false
	_mi.visible = on
	if not on:
		return
	var b: Array = r["brace"]
	var armed := clampf(float(b[0]), 0.0, 1.0)
	var push := clampf(float(b[1]), 0.0, 1.0)
	var pale := robe.lerp(Style.PAPER, lerpf(1.0, PALE, armed))
	var colour := pale.lerp(robe, sqrt(push))
	var tube := lerpf(TUBE.x, TUBE.y, sqrt(push))
	# level, at the hips, turned to B's heading (the pelvis's +X is its front)
	var hips := _pelvis.global_position
	var fwd := _pelvis.global_transform.basis.x
	fwd.y = 0.0
	fwd = fwd.normalized() if fwd.length() > 1e-3 else Vector3.RIGHT
	var side := fwd.cross(Vector3.UP)
	if _half == Vector2.ZERO:
		_half = _fit(fwd, side)
	_mi.mesh = _tube(tube)
	_mi.global_transform = Transform3D(Basis(fwd, Vector3.UP, side), hips)
	# (as the vertex colours it was drawn with before 2026-12-19, which the material read as linear)
	var lin := colour.linear_to_srgb()
	_mat.albedo_color = Color(lin, 1.0)
	_xray.albedo_color = Color(lin, XRAY)
	if push <= 0.0 or b.size() < 4:
		return
	var way := Vector3(float(b[2]), 0.0, float(b[3]))
	if way.length() < 1e-3:
		return
	way = way.normalized()
	# where the lean side's ray from the middle leaves the rectangle (corners as square: near enough)
	var lx := absf((-way).dot(fwd))
	var lz := absf((-way).dot(side))
	var reach := minf(_half.x / maxf(lx, 1e-3), _half.y / maxf(lz, 1e-3))
	var length := lerpf(ARROW_LEN.x, ARROW_LEN.y, push)
	var tip_at := hips - way * (reach + tube + ARROW_GAP)
	var tail := tip_at - way * length
	var x := way.cross(Vector3.UP).normalized()
	var z := x.cross(way)
	_arrow.global_transform = Transform3D(Basis(x, way, z), tail)
	var head: float = (_tip.mesh as CylinderMesh).height
	var shaft_len := maxf(length - head, 0.01)
	_shaft.scale = Vector3(1, shaft_len, 1)
	_shaft.position = Vector3(0, shaft_len / 2.0, 0)
	_tip.position = Vector3(0, shaft_len + head / 2.0, 0)
	_arrow_mat.albedo_color = colour
	_arrow.visible = true
