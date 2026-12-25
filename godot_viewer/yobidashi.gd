extends "res://announcer_figure.gd"
## A yobidashi (ring attendant): the gyoji's figure and rig (announcer_figure.gd,
## announcer_rig.gd: the gyoji's points, shapes and face), kinematic, standing
## upright with both hands on a pole held in front of the chest (a kenshō
## banner's, sponsor_flag.gd). Skin: a random point on the wrestlers' gradient
## (Style.memphis_skin); robe: cream for everyone (ROBE_CREAM).
##
## Poses (local frame as the gyoji's: +X their left, +Y up, +Z forward), like
## the gyoji's short list:
##   stand        upright, feet under the hips, hands on the pole
##   move 1 / 2   a sidestep's two ends: feet wide with the hips low / feet
##                back together under the hips (as stand)
## walk_pose() goes between them: one stand -> move 1 -> move 2 per stride, the
## lead foot stepping out while the other is planted, then the other drawn in,
## so neither slides on the clay however fast they go (the distance walked, not
## time, drives it). They sidestep because they face out to the crowd.
##
##   var y = Yobidashi.new()
##   y.dress_seed(seed)         # before adding to the tree
##   add_child(y)
##   y.set_pose(Yobidashi.walk_pose(dist, dir, stride))

const ROBE_CREAM := Color("efe2c2")
const RAISE := 0.05                  # m the hips stand higher than the gyoji's low stance
const UPRIGHT := 13.0                # degrees the upper body is tipped back from the gyoji's forward lean
const STANCE := 0.15                 # m: each ankle out from the middle, standing
const STRIDE := 0.36                 # m travelled per sidestep (out and together)
const BOB := 0.045                   # m the hips drop with the feet wide
const LIFT := 0.05                   # m a stepping foot comes off the clay
## The pole's grips (stand frame), held off to their right so the face shows:
## the right hand low, the left (across the chest) high; and where each elbow points.
const GRIP_LOW := Vector3(-0.22, 1.0, 0.27)
const GRIP_HIGH := Vector3(-0.21, 1.44, 0.25)
const ELBOW_L := Vector3(0.10, 1.12, 0.32)
const ELBOW_R := Vector3(-0.36, 0.95, 0.0)

static var POSES := {}               # "stand", "move1", "move2" (point arrays)

var pose := PackedVector3Array()     # the last one set


## Dress before adding to the tree: a random skin on the wrestlers' gradient,
## the cream robe, the gyoji's face (blinking on its own seed).
func dress_seed(seed: int) -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = hash("yobidashi") + seed
	skin = Style.memphis_skin(rng.randf())
	robe = ROBE_CREAM
	with_desk = false
	face_info = {"eyes": "gyoji", "mouth": "gyoji", "name": "yobidashi%d" % seed}


## Plan blinks out to `until` s (the figure's own setup plans none).
func blink_until(until: float) -> void:
	if face == null:
		return
	var rng := RandomNumberGenerator.new()
	rng.seed = hash(str(face_info["name"]))
	var t := rng.randf_range(0.3, Face.BLINK_GAP.y)
	face.blink_t.clear()
	while t < until:
		face.blink_t.append(t)
		t += rng.randf_range(Face.BLINK_GAP.x, Face.BLINK_GAP.y)


func set_pose(p: PackedVector3Array, look = null, show_desk := false) -> void:
	pose = p
	super(p, look, show_desk)


## The pole's grips in this figure's last pose (local): [low, high].
func grips() -> Array:
	if pose.is_empty():
		return [GRIP_LOW, GRIP_HIGH]
	return [pose[Rig.HAND_R], pose[Rig.HAND_L]]


static func poses() -> Dictionary:
	if POSES.is_empty():
		POSES["stand"] = build(0.0, STANCE, -STANCE)
		POSES["move1"] = build(-BOB, STANCE + STRIDE * 0.5, -STANCE - STRIDE * 0.5)
		POSES["move2"] = build(0.0, STANCE, -STANCE)
	return POSES


## The gyoji's start pose stood up: the upper body tipped back UPRIGHT about
## the hips, hips (and everything above) up by RAISE + dy, the legs reaching their ankles at x = ankle_l / ankle_r (lifted
## lift_l / lift_r), the hands on the pole's grips.
static func build(dy: float, ankle_l: float, ankle_r: float, lift_l := 0.0, lift_r := 0.0) -> PackedVector3Array:
	var p := Rig.start()
	var hips := Rig.hips_mid(p)
	Rig.move_upper(p, Transform3D(Basis(Vector3.RIGHT, deg_to_rad(-UPRIGHT)), hips - Basis(Vector3.RIGHT, deg_to_rad(-UPRIGHT)) * hips), false)
	for i in Rig.TORSO + [Rig.ELB_L, Rig.HAND_L, Rig.ELB_R, Rig.HAND_R]:
		p[i].y += RAISE + dy
	var ankle_y: float = p[Rig.ANKLE_L].y
	Rig.leg(p, "_l", Vector3(ankle_l, ankle_y + lift_l, 0.0), Vector3(ankle_l, 0.45, 0.6))
	Rig.leg(p, "_r", Vector3(ankle_r, ankle_y + lift_r, 0.0), Vector3(ankle_r, 0.45, 0.6))
	var up := Vector3.UP * dy
	Rig.arm(p, "_r", GRIP_LOW + up, ELBOW_R + up)
	Rig.arm(p, "_l", GRIP_HIGH + up, ELBOW_L + up)
	return p


## The pose `dist` m into a sidestepping walk toward local +X (dir 1, their
## left) or -X (dir -1), at `stride` m a step. dist 0 (or any whole number of
## strides) is the stand pose; half a stride on, move 1 (feet wide). The lead
## foot steps out over the first half of each stride, the other is drawn in
## over the second, each planted while the other moves.
static func walk_pose(dist: float, dir: float, stride := STRIDE) -> PackedVector3Array:
	var u := fposmod(dist / stride, 1.0)
	var lead_e := smoothstep(0.0, 1.0, clampf(2.0 * u, 0.0, 1.0))
	var trail_e := smoothstep(0.0, 1.0, clampf(2.0 * u - 1.0, 0.0, 1.0))
	var lead := dir * (STANCE + stride * (lead_e - u))
	var trail := dir * (-STANCE + stride * (trail_e - u))
	var lead_lift := LIFT * sin(PI * clampf(2.0 * u, 0.0, 1.0))
	var trail_lift := LIFT * sin(PI * clampf(2.0 * u - 1.0, 0.0, 1.0))
	var spread := 0.5 - 0.5 * cos(TAU * u)          # 0 together .. 1 wide (u = 0.5)
	var dy := -BOB * spread
	if dir >= 0.0:
		return build(dy, lead, trail, lead_lift, trail_lift)
	return build(dy, trail, lead, trail_lift, lead_lift)
