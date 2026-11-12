extends RefCounted
## Portrait poses: joint angles for the stat-card portraits (portrait.gd).
##
## Each pose maps a body part to (flex, abduct, twist) in degrees, applied as a
## rotation of that part in its parent's frame (Godot body axes: +x forward,
## +y up, -z the wrestler's left):
##   flex    about the left-right axis; + swings a hanging limb forward and
##           tips an upright part (abdomen, chest, head) backward
##   abduct  about the forward axis; + lifts an arm / leg out to its own side
##           (for the spine and head: + leans toward the wrestler's right)
##   twist   about the part's long axis; + turns a limb outward (external
##           rotation) and the spine / head toward the wrestler's left
## "upper_arm" applies to both sides, mirrored; "upper_arm_l" overrides one.
## Unlisted parts keep the neutral standing pose.
## "pelvis" is not an angle but a shift of the whole body from where it stands,
## in metres (forward, up, left-is-minus-z as above); the portrait drops or
## leans by it, legs and all.
##
## A wrestler's pose is the "pose" field of their roster entry when it names
## one of these, otherwise picked from their id (stable between runs).

const POSES := {
	"hands_clasped_behind": {
		"chest": Vector3(6, 0, 0), "head": Vector3(-4, 0, 0),
		"upper_arm": Vector3(-28, 12, -95), "forearm": Vector3(71, 0, 0),
		"thigh": Vector3(0, 6, 0),
	},
	"hands_clasped_infront": {
		"head": Vector3(-6, 0, 0),
		"upper_arm": Vector3(38, 14, -72), "forearm": Vector3(88, 0, 0),
		"thigh": Vector3(0, 6, 0),
	},
	"single_bicep_flex": {
		"chest": Vector3(0, 0, -8), "head": Vector3(0, -6, -22),
		"upper_arm_l": Vector3(-14, 45, -79), "forearm_l": Vector3(93, 0, 0),
		"upper_arm_r": Vector3(8, 88, 80), "forearm_r": Vector3(125, 0, 0),
		"thigh_l": Vector3(3, 8, 21), "shin_l": Vector3(-5, 0, 0), "foot_l": Vector3(3, 2, -21),
		"thigh_r": Vector3(0, 8, 0),
	},
	"double_bicep_flex": {
		"pelvis": Vector3(0.017, -0.097, 0.095), "chest": Vector3(4, 0, 0), "head": Vector3(-6, 0, 0),
		"upper_arm": Vector3(4, 88, 82), "forearm": Vector3(128, 0, 0),
		"thigh_l": Vector3(22, 23, 14), "shin_l": Vector3(-46, 0, 0), "foot_l": Vector3(22, -7, -21),
		"thigh_r": Vector3(25, 13, 18), "shin_r": Vector3(-55, 0, 0), "foot_r": Vector3(31, 5, -22),
	},
	"arnold_pose": {
		"abdomen": Vector3(0, 0, 10), "chest": Vector3(0, -4, 12), "head": Vector3(0, 0, -20),
		"upper_arm_l": Vector3(24, 27, -63), "forearm_l": Vector3(88, 0, 0),
		"upper_arm_r": Vector3(35, 70, 70), "forearm_r": Vector3(130, 0, 0),
		"thigh_l": Vector3(12, 4, 0), "shin_l": Vector3(-14, 0, 0),
		"thigh_r": Vector3(0, 6, 0),
	},
	"archer_pose": {
		"pelvis": Vector3(0.014, -0.095, 0.072), "chest": Vector3(0, 0, -12), "head": Vector3(0, 0, 55),
		"upper_arm_l": Vector3(70, 58, 0), "forearm_l": Vector3(4, 0, 0),
		"upper_arm_r": Vector3(-38, 80, 0), "forearm_r": Vector3(145, 0, 0),
		"thigh_l": Vector3(18, 24, 38), "shin_l": Vector3(-45, 0, 0), "foot_l": Vector3(25, 4, -43),
		"thigh_r": Vector3(20, 17, 25), "shin_r": Vector3(-48, 0, 0), "foot_r": Vector3(30, 7, -29),
	},
	"shiko": {
		"pelvis": Vector3(0.012, -0.067, 0.005), "abdomen": Vector3(-6, 14, 0), "chest": Vector3(0, 4, 0), "head": Vector3(0, -14, 0),
		"upper_arm_l": Vector3(20, 48, 0), "forearm_l": Vector3(20, 0, 0),
		"upper_arm_r": Vector3(35, 12, -20), "forearm_r": Vector3(30, 0, 0),
		"thigh_l": Vector3(87, 22, -29), "shin_l": Vector3(-111, 0, 0), "foot_l": Vector3(31, 27, -1),
		"thigh_r": Vector3(12, 2, 57), "shin_r": Vector3(-33, 0, 0), "foot_r": Vector3(33, 13, -56),
	},
	"chiri_chozu": {
		"pelvis": Vector3(0.055, -0.193, -0.006), "head": Vector3(-6, 0, 0),
		"upper_arm_l": Vector3(-35, 44, 24), "forearm_l": Vector3(134, 0, 0),
		"upper_arm_r": Vector3(-69, 30, 64), "forearm_r": Vector3(141, 0, 0),
		"thigh_l": Vector3(38, 17, 1), "shin_l": Vector3(-67, 0, 0), "foot_l": Vector3(30, 7, -2),
		"thigh_r": Vector3(36, 16, 0), "shin_r": Vector3(-68, 0, 0), "foot_r": Vector3(33, 7, 0),
	},
	"bicep_touch": {
		"pelvis": Vector3(-0.003, -0.096, 0.044), "chest": Vector3(0, 0, -8), "head": Vector3(0, -6, -22),
		"upper_arm_l": Vector3(92, -31, 107), "forearm_l": Vector3(-55, 0, 0),
		"upper_arm_r": Vector3(106, -14, -23), "forearm_r": Vector3(46, 0, 0),
		"thigh_l": Vector3(25, 19, 15), "shin_l": Vector3(-50, 0, 0), "foot_l": Vector3(24, -1, -21),
		"thigh_r": Vector3(27, 16, 16), "shin_r": Vector3(-54, 0, 0), "foot_r": Vector3(27, 2, -22),
	},
	"wave": {
		"pelvis": Vector3(0.061, -0.359, 0.012), "head": Vector3(-6, 0, 0),
		"upper_arm_l": Vector3(107, 27, -4), "forearm_l": Vector3(75, 0, 0),
		"upper_arm_r": Vector3(-8, 10, 12), "forearm_r": Vector3(102, 0, 0),
		"thigh_l": Vector3(52, 3, 14), "shin_l": Vector3(-112, 0, 0), "foot_l": Vector3(65, -17, 10),
		"thigh_r": Vector3(48, 6, -13), "shin_r": Vector3(-109, 0, 0), "foot_r": Vector3(76, -37, 31),
	},
}


## The pose library (pose_library.gd) edits a working copy of POSES here; when
## it is set, every lookup reads it instead, so portraits follow the edits live.
static var live := {}


static func table() -> Dictionary:
	return live if not live.is_empty() else POSES


static func names() -> Array:
	return table().keys()


static func for_wrestler(w: Dictionary, id: String) -> String:
	var p = w.get("pose")
	if p is String and table().has(p):
		return p
	var all := names()
	return all[absi(hash(id)) % all.size()]


## The pose's pelvis shift (see above), metres.
static func offset(pose_name: String) -> Vector3:
	return table().get(pose_name, {}).get("pelvis", Vector3.ZERO)


## Rotation of `part` ("upper_arm_l", "head", ...) in its parent's frame.
static func basis(pose_name: String, part: String) -> Basis:
	var pose: Dictionary = table().get(pose_name, {})
	var side := 0.0
	var base := part
	if part.ends_with("_l"):
		side = 1.0
		base = part.trim_suffix("_l")
	elif part.ends_with("_r"):
		side = -1.0
		base = part.trim_suffix("_r")
	if not pose.has(part) and not pose.has(base):
		return Basis.IDENTITY
	var a: Vector3 = pose.get(part, pose.get(base))
	var s := side if side != 0.0 else 1.0
	return (Basis(Vector3(0, 0, 1), deg_to_rad(a.x))
		* Basis(Vector3(1, 0, 0), deg_to_rad(a.y) * s)
		* Basis(Vector3(0, 1, 0), deg_to_rad(a.z) * s))
