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
##
## A wrestler's pose is the "pose" field of their roster entry when it names
## one of these, otherwise picked from their id (stable between runs).

const POSES := {
	"hands_clasped_behind": {
		"chest": Vector3(6, 0, 0), "head": Vector3(-4, 0, 0),
		"upper_arm": Vector3(-28, 10, -80), "forearm": Vector3(85, 0, 0),
		"thigh": Vector3(0, 6, 0),
	},
	"hands_clasped_infront": {
		"head": Vector3(-6, 0, 0),
		"upper_arm": Vector3(38, 14, -72), "forearm": Vector3(88, 0, 0),
		"thigh": Vector3(0, 6, 0),
	},
	"single_bicep_flex": {
		"chest": Vector3(0, 0, -8), "head": Vector3(0, -6, -22),
		"upper_arm_r": Vector3(8, 88, 80), "forearm_r": Vector3(125, 0, 0),
		"upper_arm_l": Vector3(-12, 38, -75), "forearm_l": Vector3(95, 0, 0),
		"thigh": Vector3(0, 8, 0),
	},
	"double_bicep_flex": {
		"chest": Vector3(4, 0, 0), "head": Vector3(-6, 0, 0),
		"upper_arm": Vector3(4, 88, 82), "forearm": Vector3(128, 0, 0),
		"thigh": Vector3(0, 9, 0),
	},
	"arnold_pose": {
		"abdomen": Vector3(0, 0, 10), "chest": Vector3(0, -4, 12), "head": Vector3(0, 0, -20),
		"upper_arm_r": Vector3(35, 70, 70), "forearm_r": Vector3(130, 0, 0),
		"upper_arm_l": Vector3(30, 15, -85), "forearm_l": Vector3(95, 0, 0),
		"thigh_l": Vector3(12, 4, 0), "shin_l": Vector3(-14, 0, 0), "thigh_r": Vector3(0, 6, 0),
	},
	"archer_pose": {
		"chest": Vector3(0, 0, -12), "head": Vector3(0, 0, 55),
		"upper_arm_l": Vector3(70, 58, 0), "forearm_l": Vector3(4, 0, 0),
		"upper_arm_r": Vector3(-38, 80, 0), "forearm_r": Vector3(145, 0, 0),
		"thigh": Vector3(0, 14, 0),
	},
	"shiko": {
		"abdomen": Vector3(-6, 14, 0), "chest": Vector3(0, 4, 0), "head": Vector3(0, -14, 0),
		"thigh_l": Vector3(15, 62, 0), "shin_l": Vector3(-20, 0, 0),
		"thigh_r": Vector3(18, 10, 0), "shin_r": Vector3(-30, 0, 0), "foot_r": Vector3(12, 0, 0),
		"upper_arm_l": Vector3(20, 48, 0), "forearm_l": Vector3(20, 0, 0),
		"upper_arm_r": Vector3(35, 12, -20), "forearm_r": Vector3(30, 0, 0),
	},
	"chiri_chozu": {
		"head": Vector3(-6, 0, 0),
		"upper_arm": Vector3(18, 82, 0), "forearm": Vector3(14, 0, 0),
		"thigh": Vector3(25, 22, 0), "shin": Vector3(-40, 0, 0), "foot": Vector3(15, 0, 0),
	},
}


static func names() -> Array:
	return POSES.keys()


static func for_wrestler(w: Dictionary, id: String) -> String:
	var p = w.get("pose")
	if p is String and POSES.has(p):
		return p
	var all := names()
	return all[absi(hash(id)) % all.size()]


## Rotation of `part` ("upper_arm_l", "head", ...) in its parent's frame.
static func basis(pose_name: String, part: String) -> Basis:
	var pose: Dictionary = POSES.get(pose_name, {})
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
