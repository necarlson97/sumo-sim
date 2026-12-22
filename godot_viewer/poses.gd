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
## "pelvis" turns the hips (and everything on them) like any other part;
## "pelvis_shift" is not an angle but a shift of the whole body from where it
## stands, in metres (forward, up, left-is-minus-z as above); the portrait
## drops or leans by it, legs and all.
##
## A wrestler's pose is the "pose" field of their roster entry when it names
## one of these, otherwise picked from their id (stable between runs).

const POSES := {
	"hands_clasped_behind": {
		"pelvis_shift": Vector3(0.001, -0.004, 0), "chest": Vector3(6, 0, 0), "head": Vector3(-4, 0, 0),
		"upper_arm": Vector3(-28, 12, -95), "forearm": Vector3(71, 0, 0),
		"thigh": Vector3(5, 8, 21), "shin": Vector3(-11, 0, 0), "foot": Vector3(5, 0, -22),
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
		"pelvis_shift": Vector3(0.017, -0.097, 0.095), "chest": Vector3(4, 0, 0), "head": Vector3(-6, 0, 0),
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
		"pelvis_shift": Vector3(0.014, -0.095, 0.072), "chest": Vector3(0, 0, -12), "head": Vector3(0, 0, 55),
		"upper_arm_l": Vector3(70, 58, 0), "forearm_l": Vector3(4, 0, 0),
		"upper_arm_r": Vector3(-38, 80, 0), "forearm_r": Vector3(145, 0, 0),
		"thigh_l": Vector3(18, 24, 38), "shin_l": Vector3(-45, 0, 0), "foot_l": Vector3(25, 4, -43),
		"thigh_r": Vector3(20, 17, 25), "shin_r": Vector3(-48, 0, 0), "foot_r": Vector3(30, 7, -29),
	},
	"shiko": {
		"pelvis_shift": Vector3(0.012, -0.067, 0.005), "abdomen": Vector3(-6, 14, 0), "chest": Vector3(0, 4, 0), "head": Vector3(0, -14, 0),
		"upper_arm_l": Vector3(20, 48, 0), "forearm_l": Vector3(20, 0, 0),
		"upper_arm_r": Vector3(35, 12, -20), "forearm_r": Vector3(30, 0, 0),
		"thigh_l": Vector3(87, 22, -29), "shin_l": Vector3(-111, 0, 0), "foot_l": Vector3(31, 27, -1),
		"thigh_r": Vector3(12, 2, 57), "shin_r": Vector3(-33, 0, 0), "foot_r": Vector3(33, 13, -56),
	},
	"chiri_chozu": {
		"pelvis_shift": Vector3(0.055, -0.193, -0.006), "head": Vector3(-6, 0, 0),
		"upper_arm_l": Vector3(-35, 44, 24), "forearm_l": Vector3(134, 0, 0),
		"upper_arm_r": Vector3(-69, 30, 64), "forearm_r": Vector3(141, 0, 0),
		"thigh_l": Vector3(38, 17, 1), "shin_l": Vector3(-67, 0, 0), "foot_l": Vector3(30, 7, -2),
		"thigh_r": Vector3(36, 16, 0), "shin_r": Vector3(-68, 0, 0), "foot_r": Vector3(33, 7, 0),
	},
	"bicep_touch": {
		"pelvis_shift": Vector3(-0.003, -0.096, 0.044), "chest": Vector3(0, 0, -8), "head": Vector3(0, -6, -22),
		"upper_arm_l": Vector3(92, -31, 107), "forearm_l": Vector3(-55, 0, 0),
		"upper_arm_r": Vector3(106, -14, -23), "forearm_r": Vector3(46, 0, 0),
		"thigh_l": Vector3(25, 19, 15), "shin_l": Vector3(-50, 0, 0), "foot_l": Vector3(24, -1, -21),
		"thigh_r": Vector3(27, 16, 16), "shin_r": Vector3(-54, 0, 0), "foot_r": Vector3(27, 2, -22),
	},
	"wave": {
		"pelvis_shift": Vector3(0.008, -0.073, 0.069), "head": Vector3(-6, 0, 0),
		"upper_arm_l": Vector3(124, 21, -25), "forearm_l": Vector3(60, 0, 0),
		"upper_arm_r": Vector3(-2, 26, -18), "forearm_r": Vector3(95, 0, 0),
		"shin": Vector3(-47, 0, 0),
		"thigh_l": Vector3(27, 1, 4), "foot_l": Vector3(20, 0, 17),
		"thigh_r": Vector3(25, 5, 1), "foot_r": Vector3(22, -4, 16),
	},
	"low": {
		"pelvis_shift": Vector3(0.096, -0.448, 0.066), "chest": Vector3(-37, 1, 0), "head": Vector3(33, 2, 0),
		"upper_arm": Vector3(49, 15, 142), "forearm": Vector3(-19, 0, 0),
		"thigh": Vector3(61, 37, 16), "shin": Vector3(-122, 0, 0), "foot": Vector3(55, -2, -19),
	},
	"low_point": {
		"pelvis_shift": Vector3(0.096, -0.448, 0.066), "chest": Vector3(-37, 1, 0), "head": Vector3(33, 2, 0),
		"upper_arm_l": Vector3(122, -11, 162), "forearm_l": Vector3(-7, 0, 0),
		"upper_arm_r": Vector3(-15, 11, 164), "forearm_r": Vector3(-76, 0, 0),
		"thigh": Vector3(61, 37, 16), "shin": Vector3(-122, 0, 0), "foot": Vector3(55, -2, -19),
	},
	"thinking": {
		"pelvis_shift": Vector3(0.008, -0.073, 0.069), "chest": Vector3(13, 14, -2), "head": Vector3(2, 10, 0),
		"upper_arm_l": Vector3(73, -16, -59), "forearm_l": Vector3(120, 0, 0),
		"upper_arm_r": Vector3(-27, 32, -44), "forearm_r": Vector3(60, 0, 0),
		"shin": Vector3(-47, 0, 0),
		"thigh_l": Vector3(27, 1, 4), "foot_l": Vector3(20, 0, 17),
		"thigh_r": Vector3(25, 5, 1), "foot_r": Vector3(22, -4, 16),
	},
	"shiko_high": {
		"pelvis_shift": Vector3(0.012, -0.071, -0.145), "pelvis": Vector3(3, 64, 0), "abdomen": Vector3(-6, -9, 0), "chest": Vector3(0, -13, 0), "head": Vector3(0, -14, 0),
		"upper_arm_l": Vector3(-97, 52, -104), "forearm_l": Vector3(-123, 0, 0),
		"upper_arm_r": Vector3(5, 10, -65), "forearm_r": Vector3(39, 0, 0),
		"thigh_l": Vector3(144, 65, 92), "shin_l": Vector3(25, 0, 0), "foot_l": Vector3(41, 26, -159),
		"thigh_r": Vector3(63, 51, -45), "shin_r": Vector3(-74, 0, 0), "foot_r": Vector3(36, 2, -18),
	},
	"scene_stare_heavy": {
		"pelvis_shift": Vector3(0.083, -0.449, -0.018), "pelvis": Vector3(-42, 0, 0), "abdomen": Vector3(30, 0, 0), "chest": Vector3(-13, -3, 8), "head": Vector3(30, 7, 0),
		"clavicle_l": Vector3(3, 0, 0), "upper_arm_l": Vector3(19, 42, -71), "forearm_l": Vector3(40, 0, 0),
		"clavicle_r": Vector3(23, -14, 0), "upper_arm_r": Vector3(20, 12, -75), "forearm_r": Vector3(34, 0, 0),
		"thigh_l": Vector3(125, 68, -1), "shin_l": Vector3(-105, 0, 0), "foot_l": Vector3(18, -8, -38),
		"thigh_r": Vector3(125, 55, -12), "shin_r": Vector3(-101, 0, 0), "foot_r": Vector3(15, -18, -26),
	},
	"scene_stare_lean": {
		"pelvis_shift": Vector3(0.004, -0.678, -0.020), "pelvis": Vector3(-62, 0, 0), "abdomen": Vector3(-14, 0, 0), "chest": Vector3(-10, -1, -1), "head": Vector3(81, 0, 2),
		"clavicle": Vector3(-2, 12, 0),
		"upper_arm_l": Vector3(85, 31, -57), "forearm_l": Vector3(103, 0, 0),
		"upper_arm_r": Vector3(81, 39, -53), "forearm_r": Vector3(106, 0, 0),
		"thigh_l": Vector3(158, 37, -10), "shin_l": Vector3(-147, 0, 0), "foot_l": Vector3(53, -6, -17),
		"thigh_r": Vector3(160, 33, -19), "shin_r": Vector3(-145, 0, 0), "foot_r": Vector3(48, -16, -14),
	},
}


## The pose library (pose_library.gd) edits a working copy of POSES here; when
## it is set, every lookup reads it instead, so portraits follow the edits live.
static var live := {}


static func table() -> Dictionary:
	return live if not live.is_empty() else POSES


static func names() -> Array:
	return table().keys()


## The collarbone (sumo/girdle.py, $SUMO_GIRDLE): "clavicle" / "clavicle_l" / "clavicle_r" is
## Vector3(lift, forward, 0) in degrees: the shoulder joint swung about the sternoclavicular
## point, up (girdle_elev) and forward (girdle_prot), within girdle.RANGE. The upper arm's
## angles are then in the collarbone's frame, as in the physics. add_clavicles() puts the
## pivot into a posed body (portrait.gd, posed_wrestler.gd).
const SC := Vector3(0.08, 0.22, -0.03)        # girdle.SC in Godot's chest frame (left side), x k
const CLAV_LIFT := Vector2(-5.7, 22.9)        # degrees, girdle.RANGE["girdle_elev"]
const CLAV_FWD := Vector2(-14.3, 22.9)        # degrees, girdle.RANGE["girdle_prot"]
const HEAD_OVER_CHEST := 0.30                 # x k: the head body's offset over the chest's (body.py)


static func clamp_clavicle(v: Vector3) -> Vector3:
	return Vector3(clampf(v.x, CLAV_LIFT.x, CLAV_LIFT.y), clampf(v.y, CLAV_FWD.x, CLAV_FWD.y), 0.0)


## The collarbone's turn for `part` ("clavicle_l" / "clavicle_r") in a pose's dictionary.
static func clavicle_basis_in(pose: Dictionary, part: String) -> Basis:
	var s := 1.0 if part.ends_with("_l") else -1.0
	var v: Vector3 = clamp_clavicle(pose.get(part, pose.get("clavicle", Vector3.ZERO)))
	return Basis(Vector3(1, 0, 0), deg_to_rad(v.x) * s) * Basis(Vector3(0, 1, 0), -deg_to_rad(v.y) * s)


static func clavicle_basis(pose_name: String, part: String) -> Basis:
	return clavicle_basis_in(table().get(pose_name, {}), part)


## Hang each upper arm in `parts` (part name -> Node3D, the arms children of the chest)
## from a new "clavicle_l" / "_r" node at the sternoclavicular point. Unturned, nothing moves.
static func add_clavicles(parts: Dictionary) -> void:
	if not (parts.has("chest") and parts.has("head")) or parts.has("clavicle_l"):
		return
	var k: float = (parts["head"] as Node3D).position.length() / HEAD_OVER_CHEST
	for side in ["_l", "_r"]:
		var arm: Node3D = parts.get("upper_arm" + side)
		if arm == null:
			continue
		var sc := Vector3(SC.x, SC.y, SC.z * (1.0 if side == "_l" else -1.0)) * k
		var clav := Node3D.new()
		clav.name = "clavicle" + side
		(parts["chest"] as Node3D).add_child(clav)
		clav.position = sc
		arm.get_parent().remove_child(arm)
		clav.add_child(arm)
		arm.position -= sc
		parts["clavicle" + side] = clav


## Poses named "scene_<body id>" belong to a posed scene's body (data/scene_bodies.json,
## e.g. stare_down.tscn's): the pose library edits them on that body, and cards never
## pick them.
const SCENE := "scene_"


static func scene_body(pose_name: String) -> String:
	return pose_name.trim_prefix(SCENE) if pose_name.begins_with(SCENE) else ""


## The poses a card can pick from (every pose but the scenes').
static func card_names() -> Array:
	return names().filter(func(n: String) -> bool: return not n.begins_with(SCENE))


static func for_wrestler(w: Dictionary, id: String) -> String:
	var p = w.get("pose")
	if p is String and table().has(p):
		return p
	var all := card_names()
	return all[absi(hash(id)) % all.size()]


## The pose's pelvis shift (see above), metres.
static func offset(pose_name: String) -> Vector3:
	return table().get(pose_name, {}).get("pelvis_shift", Vector3.ZERO)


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
