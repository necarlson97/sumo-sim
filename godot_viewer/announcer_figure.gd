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
const HAND_TUCK := 0.03            # m each forearm stops short of its hand point: its rounded end (nearly
                                   # the hand's size) sits inside the hand, so its outline can't ring it
const FOREARMS := [1, 3]           # Rig.LIMBS indices ending at a hand
const HEAD_R := 0.105
const FOOT_SIZE := Vector3(0.11, 0.06, 0.26)
const HEEL := 0.065                 # m the foot reaches behind the ankle
const TOE_R := 0.035                # the toe point's radius (its ball touches the ground)
const TORSO_CAPS := [[0.1, 0.3], [0.095, 0.27], [0.095, 0.28], [0.1, 0.36]]   # hips, lower belly, belly, chest
const DESK_TOP := 1.05

var limbs: Array = []          # MeshInstance3D per Rig.LIMBS
var feet: Array = []
var hands: Array = []
var head: MeshInstance3D
var torso: Array = []
var face: Node3D
var desk: MeshInstance3D
var hatch_px := 1.0
var skin := SKIN                # set before adding to the tree to dress another gyoji (picture_banzuke.gd)
var robe := ROBE
var with_face := true           # false: no face at all (spectator.gd's default)
var face_info := {"eyes": "gyoji", "mouth": "gyoji", "name": "announcer"}
var with_desk := true
var dressed := false            # dress() called: limbs placed for the robe pattern (part_xforms twist)
var low_poly := false
var _pose := PackedVector3Array()     # the last set_pose's, to place again once dressed
var _look = null           # coarser capsules and spheres (the crowd's instanced mesh: many, small on screen)


func _ready() -> void:
	var start := Rig.start()
	for k in Rig.LIMBS.size():
		var l: Array = Rig.LIMBS[k]
		var cap := CapsuleMesh.new()
		cap.radius = LIMB_R[k]
		cap.height = start[l[0]].distance_to(start[l[1]]) + 2.0 * LIMB_R[k] - (HAND_TUCK if k in FOREARMS else 0.0)
		cap.radial_segments = 10 if low_poly else 24
		cap.rings = 2 if low_poly else 8
		limbs.append(_mesh(cap, robe))
	for i in 2:
		feet.append(_mesh(Style.rounded_box(FOOT_SIZE / 2.0, Style.FOOT_ROUND * FOOT_SIZE.y / 2.0), skin))
		var sp := SphereMesh.new()
		if low_poly:
			sp.radial_segments = 10
			sp.rings = 5
		sp.radius = HAND_R
		sp.height = 2.0 * HAND_R
		hands.append(_mesh(sp, skin))
	var hs := SphereMesh.new()
	if low_poly:
		hs.radial_segments = 16
		hs.rings = 8
	hs.radius = HEAD_R
	hs.height = 2.0 * HEAD_R
	head = _mesh(hs, skin)
	for spec in TORSO_CAPS:
		var cap := CapsuleMesh.new()
		cap.radius = spec[0]
		cap.height = spec[1]
		cap.radial_segments = 10 if low_poly else 24
		cap.rings = 2 if low_poly else 8
		torso.append(_mesh(cap, robe))
	if with_face:
		# face.gd's patch faces +x with the wearer's left at -z; the head's frame has +x left and +z forward
		var pivot := Node3D.new()
		pivot.basis = Basis(Vector3(0, 0, 1), Vector3.UP, Vector3(-1, 0, 0))
		head.add_child(pivot)
		face = Face.new()
		pivot.add_child(face)
		face.setup(face_info, 0.02, 0.0, Vector3.ZERO, HEAD_R)
		face.tint(skin)
	if with_desk:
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


## Dress this figure as a gyoji: GyojiDress.look(...) `lk`'s robe pattern, and one
## top-down gradient over the whole figure (look.gd). Call once it is in the tree.
func dress(lk: Dictionary) -> void:
	var xfs := part_xforms(Rig.start())
	var frame := Rig.torso_frame(Rig.start())
	var heights: Array = []
	for k in 4:
		heights.append(((xfs[PARTS - 4 + k] as Transform3D).origin - frame.origin).dot(frame.basis.y))
	load("res://gyoji_dress.gd").dress(limbs, torso, heights, lk)
	dressed = true
	if not _pose.is_empty():
		set_pose(_pose, _look, desk != null and desk.visible)
	Look.figure(limbs + feet + hands + [head] + torso)


## Place every part for pose points `p`; `look`: the way the head faces (null: with the torso).
func set_pose(p: PackedVector3Array, look = null, show_desk := false) -> void:
	_pose = p
	_look = look
	var xfs := part_xforms(p, look, dressed)
	var parts: Array = limbs + [feet[0], hands[0], feet[1], hands[1], head] + torso
	for k in parts.size():
		(parts[k] as Node3D).transform = xfs[k]
	if desk:
		desk.visible = show_desk


static var _foot_local: Array = []   # each foot's box in its ankle-toe frame (gyoji.gd's): as standing, sole flat on the ground, heel HEEL behind the ankle
const PARTS := 17                    # part_xforms()'s count ...
const HEAD_PART := 12                # ... and the head's place in it


## Every part's transform for pose points `p` (and `look`), in the order the
## parts are made (and children): the limbs (Rig.LIMBS), left foot, left hand,
## right foot, right hand, head, the torso's four. No nodes needed: spectators
## (spectator_clips.gd) bake these into the crowd shader's bone texture.
## `twist`: each limb turned about its own axis as GyojiDress.limb_bases has it (so a
## dressed gyoji's robe pattern meets at elbows and knees; looks the same otherwise).
static func part_xforms(p: PackedVector3Array, look = null, twist := false) -> Array:
	if _foot_local.is_empty():
		var start := Rig.start()
		for k in 2:
			var a: Vector3 = start[[Rig.ANKLE_L, Rig.ANKLE_R][k]]
			var b: Vector3 = start[[Rig.TOE_L, Rig.TOE_R][k]]
			var flat := Vector3(b.x - a.x, 0.0, b.z - a.z).normalized()
			var want := Transform3D(Basis(Vector3.UP.cross(flat).normalized(), Vector3.UP, flat),
				Vector3(a.x, b.y - TOE_R, a.z) + flat * (FOOT_SIZE.z * 0.5 - HEEL) + Vector3.UP * FOOT_SIZE.y * 0.5)
			_foot_local.append(_foot_frame(a, b).affine_inverse() * want)
	var out: Array = []
	var frame := Rig.torso_frame(p)
	var bases: Array = load("res://gyoji_dress.gd").limb_bases(p, Rig.LIMBS, frame.basis.x) if twist else []
	for k in Rig.LIMBS.size():
		var l: Array = Rig.LIMBS[k]
		var b: Vector3 = p[l[1]]
		if k in FOREARMS:
			b -= (b - p[l[0]]).normalized() * HAND_TUCK
		if twist and (b - p[l[0]]).length() > 1e-5:
			out.append(Transform3D(bases[k], (p[l[0]] + b) * 0.5))
		else:
			out.append(_along_xf(p[l[0]], b))
	for k in 2:
		var a: Vector3 = p[[Rig.ANKLE_L, Rig.ANKLE_R][k]]
		var b: Vector3 = p[[Rig.TOE_L, Rig.TOE_R][k]]
		out.append(_foot_frame(a, b) * _foot_local[k])
		out.append(Transform3D(Basis(), p[[Rig.HAND_L, Rig.HAND_R][k]]))
	var hb := frame.basis
	if look != null and (look as Vector3).length() > 1e-3:
		var z := (look as Vector3).normalized()
		var x := frame.basis.y.cross(z)
		if x.length() < 1e-3:
			x = frame.basis.x
		x = x.normalized()
		hb = Basis(x, z.cross(x), z)
	out.append(Transform3D(hb, p[Rig.HEAD]))
	var left := frame.basis.x
	var hips := frame.origin
	var chest := (p[Rig.SH_L] + p[Rig.SH_R]) * 0.5 - frame.basis.y * 0.06
	var belly := hips.lerp(chest, 0.5).lerp(p[Rig.CHEST], 0.35)
	for k in 4:
		var at: Vector3 = [hips, hips.lerp(belly, 0.5), belly, chest][k]
		out.append(Transform3D(_basis_along(left, frame.basis.z), at))
	return out


static func _along_xf(a: Vector3, b: Vector3) -> Transform3D:
	var d := b - a
	if d.length() < 1e-5:
		return Transform3D(Basis(), a)
	return Transform3D(_basis_along(d.normalized(), Vector3.UP), (a + b) * 0.5)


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
