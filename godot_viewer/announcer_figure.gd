extends Node3D
## The announcer drawn kinematically from a pose's 16 points (announcer_rig.gd
## names), for the pose library's announcer tab and its contact sheet: the
## gyoji's shapes (gyoji.gd _build_body: capsule limbs, sphere head and hands,
## rounded box feet, a thin torso of side-to-side capsules), pink skin, an
## off-white robe, the gyoji's face. No physics: set_pose() places every part.
## Points are in this node's frame (+X the announcer's left, +Y up, +Z forward).

const Style = preload("res://style.gd")
const Face = preload("res://face.gd")
const Rig = preload("res://announcer_rig.gd")

const SKIN := Color("f6a6b9")
const ROBE := Color("f3eee2")
# radii as gyoji.gd's
const LIMB_R := [0.055, 0.045, 0.055, 0.045, 0.075, 0.055, 0.075, 0.055]
const HAND_R := 0.05
const HEAD_R := 0.105
const FOOT_SIZE := Vector3(0.11, 0.06, 0.26)
const HEEL := 0.065                 # m the foot reaches behind the ankle
const TOE_R := 0.035                # the toe point's radius (its ball touches the ground)
const TORSO_CAPS := [[0.1, 0.3], [0.095, 0.27], [0.095, 0.28], [0.1, 0.36]]   # hips, lower belly, belly, chest
const DESK_TOP := 1.05

var limbs: Array = []          # MeshInstance3D per Rig.LIMBS
var feet: Array = []
var foot_local: Array = []      # each foot's box in its ankle-toe frame (gyoji.gd's)
var hands: Array = []
var head: MeshInstance3D
var torso: Array = []
var face: Node3D
var desk: MeshInstance3D
var hatch_px := 1.0
var skin := SKIN                # set before adding to the tree to dress another gyoji (picture_banzuke.gd)
var robe := ROBE


func _ready() -> void:
	var start := Rig.start()
	for k in Rig.LIMBS.size():
		var l: Array = Rig.LIMBS[k]
		var cap := CapsuleMesh.new()
		cap.radius = LIMB_R[k]
		cap.height = start[l[0]].distance_to(start[l[1]]) + 2.0 * LIMB_R[k]
		cap.radial_segments = 24
		cap.rings = 8
		limbs.append(_mesh(cap, robe))
	for k in 2:
		# as standing: sole flat on the ground, heel HEEL behind the ankle
		var a: Vector3 = start[[Rig.ANKLE_L, Rig.ANKLE_R][k]]
		var b: Vector3 = start[[Rig.TOE_L, Rig.TOE_R][k]]
		var flat := Vector3(b.x - a.x, 0.0, b.z - a.z).normalized()
		var want := Transform3D(Basis(Vector3.UP.cross(flat).normalized(), Vector3.UP, flat),
			Vector3(a.x, b.y - TOE_R, a.z) + flat * (FOOT_SIZE.z * 0.5 - HEEL) + Vector3.UP * FOOT_SIZE.y * 0.5)
		foot_local.append(_foot_frame(a, b).affine_inverse() * want)
	for i in 2:
		feet.append(_mesh(Style.rounded_box(FOOT_SIZE / 2.0, Style.FOOT_ROUND * FOOT_SIZE.y / 2.0), skin))
		var sp := SphereMesh.new()
		sp.radius = HAND_R
		sp.height = 2.0 * HAND_R
		hands.append(_mesh(sp, skin))
	var hs := SphereMesh.new()
	hs.radius = HEAD_R
	hs.height = 2.0 * HEAD_R
	head = _mesh(hs, skin)
	for spec in TORSO_CAPS:
		var cap := CapsuleMesh.new()
		cap.radius = spec[0]
		cap.height = spec[1]
		cap.radial_segments = 24
		cap.rings = 8
		torso.append(_mesh(cap, robe))
	# face.gd's patch faces +x with the wearer's left at -z; the head's frame has +x left and +z forward
	var pivot := Node3D.new()
	pivot.basis = Basis(Vector3(0, 0, 1), Vector3.UP, Vector3(-1, 0, 0))
	head.add_child(pivot)
	face = Face.new()
	pivot.add_child(face)
	face.setup({"eyes": "gyoji", "mouth": "gyoji", "name": "announcer"}, 0.02, 0.0, Vector3.ZERO, HEAD_R)
	var box := BoxMesh.new()
	box.size = Vector3(1.1, 0.05, 0.5)
	desk = _mesh(box, Color("c9a27a"))
	desk.position = Vector3(0, DESK_TOP - 0.025, 0.55)
	desk.visible = false


func _mesh(m: Mesh, c: Color) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.mesh = m
	mi.material_override = Style.toon(c)
	if hatch_px != 1.0:
		mi.set_instance_shader_parameter("hatch_px", hatch_px)
	add_child(mi)
	return mi


## Place every part for pose points `p`; `look`: the way the head faces (null: with the torso).
func set_pose(p: PackedVector3Array, look = null, show_desk := false) -> void:
	for k in Rig.LIMBS.size():
		var l: Array = Rig.LIMBS[k]
		_along(limbs[k], p[l[0]], p[l[1]])
	var frame := Rig.torso_frame(p)
	for k in 2:
		var a: Vector3 = p[[Rig.ANKLE_L, Rig.ANKLE_R][k]]
		var b: Vector3 = p[[Rig.TOE_L, Rig.TOE_R][k]]
		(feet[k] as MeshInstance3D).transform = _foot_frame(a, b) * foot_local[k]
	(hands[0] as Node3D).position = p[Rig.HAND_L]
	(hands[1] as Node3D).position = p[Rig.HAND_R]
	var hb := frame.basis
	if look != null and (look as Vector3).length() > 1e-3:
		var z := (look as Vector3).normalized()
		var x := frame.basis.y.cross(z)
		if x.length() < 1e-3:
			x = frame.basis.x
		x = x.normalized()
		hb = Basis(x, z.cross(x), z)
	head.transform = Transform3D(hb, p[Rig.HEAD])
	var left := frame.basis.x
	var hips := frame.origin
	var chest := (p[Rig.SH_L] + p[Rig.SH_R]) * 0.5 - frame.basis.y * 0.06
	var belly := hips.lerp(chest, 0.5).lerp(p[Rig.CHEST], 0.35)
	for k in 4:
		var at: Vector3 = [hips, hips.lerp(belly, 0.5), belly, chest][k]
		(torso[k] as MeshInstance3D).transform = Transform3D(_basis_along(left, frame.basis.z), at)
	desk.visible = show_desk


func _along(mi: MeshInstance3D, a: Vector3, b: Vector3) -> void:
	var d := b - a
	if d.length() < 1e-5:
		return
	mi.transform = Transform3D(_basis_along(d.normalized(), Vector3.UP), (a + b) * 0.5)


static func _basis_along(y: Vector3, hint: Vector3) -> Basis:
	var x := hint.cross(y)
	if x.length() < 1e-3:
		x = Vector3.RIGHT.cross(y)
	x = x.normalized()
	return Basis(x, y, x.cross(y))


## The ankle-toe bone's frame: at the ankle, Z toward the toe, Y as near up as it goes.
static func _foot_frame(a: Vector3, b: Vector3) -> Transform3D:
	var fwd := (b - a).normalized()
	var side := Vector3.UP.cross(fwd).normalized()
	return Transform3D(Basis(side, fwd.cross(side).normalized(), fwd), a)
