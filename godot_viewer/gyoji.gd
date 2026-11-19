extends Node3D
## The gyoji (referee): purely visual, not a trained agent. Add this node under
## the replay viewer (main.tscn does) and it runs itself; remove it and nothing
## else changes. Each frame it reads the viewer's `replay` (the parsed replay
## dictionary, already recoloured) and `play_time`, and nothing else.
##
## Look: the wrestlers' shapes (capsule limbs, sphere head and hands, rounded
## box feet, toon shaded) on a much thinner frame. Hands, feet and head are
## skin, the rest is robe, the skin's complement. The skin is "triadic" to the
## wrestlers: on the far side of the hue wheel from two of them (equally far
## from both), or 60 degrees round from a lone one. Their own face
## (assets/eyes|mouths/gyoji.png) blinks, calls the bout while it is on, and
## shouts at the end. G toggles the gyoji.
##
## For testing (and fun), P shoves the gyoji's chest a random way, hard enough
## to knock them over; `-- --push-gyoji=S[,S...]` does the same at replay times
## S (e.g. with --shot). Shoves are kept with the replay's time, so scrubbing
## back and forth replays them; loading another replay clears them.
##
## Post mode: a replay with a facing target (goto_facing: its target's "look",
## a point past the spot the wrestler should face from it) stands the gyoji
## still with their head over that point (Style.GYOJI_HEAD), facing the spot,
## so the wrestler faces the gyoji. Knocked over, they stay down.
##
## Where (otherwise): on a circle just inside the bales. Each bout starts at the same spot,
## equidistant from the wrestlers at the back of the ring (away from the
## camera). Then, of the two points on the circle equidistant from both
## wrestlers, the gyoji heads for the one nearer them, unless that one is too
## close to a wrestler, in which case they switch to the other (and keep it
## until it is the nearer one, or gets worse), taking whichever way round the
## circle keeps clear of the wrestlers. With one wrestler they stay put until
## the wrestler comes close, then go to the far side. They keep heading for the
## spot they chose until the new one is GOAL_SLACK away round the circle (or
## the chosen one gets too close to a wrestler), so small drifts of the
## wrestlers don't set them shuffling.
## When getting round seems unlikely (a wrestler's hips within RETREAT of
## them, or within DANGER for CHASED on end, or both ways round blocked) they step back out past the bales, to a
## circle WIDE_OUT outside them, and go on from there by the same rules; once
## the inner circle has been DANGER clear of both for WIDE_HOLD they step back
## in. Wrestlers driven out over the bales can still run them down.
##
## Poses (local frame: +X the gyoji's left, +Y up, +Z forward):
##   start         low stance, hands on hips, leaning forward; gunbai tip up
##                 (tilted forward), face forward
##   move 1 / 2    the start stance with the hips lower and feet wider / hips
##                 higher and feet closer, gunbai tip forward and face down;
##                 walked through 1->2->1 once per STRIDE travelled, so faster
##                 movement cycles faster
##   start low,    the start / move poses crouched (_lowered): hips well
##   move 1 / 2 low  down, knees forward, feet wider, leaning forward. The
##                 gyoji crouches toward them while any wrestler's pelvis is
##                 low (CROUCH_AT of their standing height), and in staff mode
##                 to reach a low staff
##   point L / R   at the end of a bout, arm out to the side the winner started
##                 from; gunbai tip that way, face down. Points are upper-body
##                 only, so legs still on the move keep walking
##   point down    with one wrestler (training) or no winner: arm out toward
##                 the ring centre, gunbai tip toward it and down
##   (looking)     the head alone turns (within LOOK_YAW / DOWN / UP of the
##                 torso) toward a look target: some wrestler's head, chest or
##                 pelvis, picked at random every LOOK_HOLD, or when it leaves
##                 that range; straight ahead when none is in it
##   hurt          knocked over: the hand on the other side from where the
##                 knocking blow landed clutches that spot (IK, following the
##                 struck part; a blow on the back is clutched round the flank
##                 by the same side's hand); the other arm braces out to the side, or is
##                 drawn in front of the chest if it was the one hit; a hit leg
##                 is drawn up, the others kick (flail 1 / 2's legs, looped at
##                 FLAIL_PERIOD). Weaker and weaker until they lie limp after
##                 FLAIL_FADE
##
## Active ragdoll: the body is point masses held at fixed distances (a rigid
## torso + head, and limb chains), and the pose is only a target each point is
## pulled toward with a spring capped at a maximum acceleration, so it lags,
## overshoots and can fail to get there. Standing, the targets are in the
## world (the legs "push off the clay"). Once a wrestler hits the gyoji hard
## enough they are knocked off their track: the targets become relative to the
## torso, with every pull paid for by an equal and opposite push on the torso,
## so a flailing gyoji only thrashes against the clay instead of flying, and
## the gunbai drops as a thin free body of its own. While down, the gyoji's
## parts also collide with each other (and the gunbai), all but neighbours,
## and sweat flies off their head, slowing to nothing as they tire.
## Wrestlers' parts (from the replay's geoms, moved by its frames) push the
## gyoji's parts and gunbai.
##
## Staff mode: on a replay with outside pushes (stand_perturbed,
## walk_perturbed), the gyoji is their source. They carry a quarterstaff (in
## the push arrow's colour, event_icons.PUSH_COLOR) upright in the right hand
## instead of the gunbai, and orbit a smoothed ground point under the pushed
## wrestler's pelvis rather than the ring centre (at STAFF_ORBIT, kept inside
## the bales). The pushes are known ahead in the replay, so once the last one
## is over they head (round the orbit, changing its radius as needed) for where
## the next one's staff will be: along the push, its tip at the arrow's tip,
## tilted up or down about the tip (up to STAFF_TILT) if the grips would
## otherwise be out of reach. A second gyoji (which = 1, main.tscn's Gyoji2)
## joins in, starting opposite the first; each push goes to whichever was
## nearer its spot (_assign_pushes), so one can get ready while the other
## pushes. They don't avoid each other. They level the staff READY_LEAD before it, jab it home as the push starts,
## hold it there while it lasts (both hands on it, arms reaching by IK, the
## body crouching for a low staff), then pull back and return to carrying.
## While the staff is home the push's arrow is hidden. The arrow shows instead
## whenever the staff can't do it: even tilted, a grip would be below
## STAFF_LOW or above STAFF_HIGH, the spot is outside the bales, the gyoji hasn't got there
## yet, they are knocked over (dropping the staff as a free body, like the
## gunbai), or they are hidden (G). The walk cycle runs off how fast the
## gyoji's root actually moves, so it walks whenever the orbit point moves.
##
## The simulation runs on the replay clock at a fixed step, so pause, speed,
## stepping and --shot all work; going back in time re-simulates from the start.

const Style = preload("res://style.gd")

## 0 for the gyoji; 1 for a second one (main.tscn's Gyoji2), who only comes
## out in staff mode, starting opposite the first, to share the pushes.
@export var which := 0
const Face = preload("res://face.gd")
const EventIcons = preload("res://event_icons.gd")
const DohyoShape = preload("res://dohyo_shape.gd")

const H := 1.0 / 120.0                 # s per simulation step
const ITERATIONS := 6                  # constraint passes per step
const GRAVITY := Vector3(0, -9.81, 0)
const MAX_STEPS := 2400                # per rendered frame, when catching up
const ORBIT_IN := 0.3                  # m inside the bales' inner edge
const ORBIT_SPEED := 1.6               # m/s along the circle at most
const ORBIT_ACCEL := 5.0               # m/s^2
const DANGER := 1.5                    # m from a wrestler's hips: a spot this close is too close
const RETREAT := 1.0                   # m from a wrestler's hips (or no way round): step out past the bales ...
const CHASED := 1.2                    # ... as after this long (s) with one closer than DANGER
const WIDE_OUT := 0.35                 # m outside the bales' outer edge, the wide circle
const WIDE_HOLD := 1.5                 # s the inner circle must stay clear before stepping back in
const SWAP_MARGIN := 0.2               # m: the other spot must be at least this much clearer
const PATH_CLEAR := 0.95               # m: a way round passing closer than this is avoided ...
const PATH_BLOCKED := 0.7              # ... and with both ways closer than this, the gyoji holds still
const GOAL_SLACK := 0.4                # m round the circle the spot must move before the gyoji follows it
const STRIDE := 0.45                   # m travelled per move 1 -> 2 -> 1
const MOVE_SPEED := Vector2(0.05, 0.35)  # m/s: from standing to fully moving
const MOVE_BLEND_TIME := 0.25          # s to go fully from standing to moving or back, so short shuffles don't snap the pose (and the gunbai)
const FLAIL_PERIOD := 0.55             # s per flail 1 -> 2 -> 1
const FLAIL_FADE := 5.0                # s after being knocked over until they lie limp
const SWEAT_RATE := 16.0               # droplets/s flung off the head when just knocked over, fading with the flailing
const SWEAT_LIFE := 0.7                # s each droplet flies
const SWEAT_SIZE := 0.1                # m
const SWEAT_SPEED := Vector2(0.6, 1.4) # m/s outward ...
const SWEAT_UP := Vector2(1.0, 2.0)    # ... and upward
const SWEAT_MAX := 32                  # droplets drawn at once
const POINT_DELAY := 0.15              # s after the result
const POINT_BLEND := 0.3               # s to swing into the point
const TALK_OPEN := 0.3                 # s the mouth is open each time, while the bout is on ...
const TALK_GAP := Vector2(1.0, 2.0)    # ... starting this often (s)
const PUSH_SPEED := Vector2(3.0, 5.5)  # m/s the chest is shoved to, by P
const SHOUT := 0.8                     # s of o_shout once it is over, then the resting mouth for good
const KNOCK_SPEED := 0.5               # m/s a wrestler's part must be moving into the gyoji
const KNOCK_PUSH := 0.3                # s of steady pushing also knocks them over
const TURN_RATE := 5.0                 # 1/s, facing
# looking (see the header)
const LOOK_PARTS := ["head", "chest", "pelvis"]
const LOOK_HOLD := Vector2(1.0, 4.0)   # s on one target before swapping
const LOOK_YAW := 70.0                 # degrees the head turns left / right of the torso at most ...
const LOOK_DOWN := 45.0                # ... down ...
const LOOK_UP := 30.0                  # ... and up
const LOOK_RETRY := 0.25               # s between looks round for a target while looking ahead
const LOOK_RATE := 7.0                 # 1/s the head turns toward its target ...
const LOOK_SPEED := 6.0                # ... at most this fast (rad/s)
# the low poses (start_low, move1_low, move2_low)
const LOW_DROP := 0.3                  # m the hips (and upper body) go down
const LOW_KNEE := 0.12                 # m the knees go forward
const LOW_FEET := 0.05                 # m each foot goes outward
const LOW_LEAN := 14.0                 # degrees the upper body tips forward
const CROUCH_AT := Vector2(0.9, 0.65)  # a wrestler's pelvis at this share of standing: no .. full crouch
const CROUCH_TIME := 0.4               # s to go fully down or up
# drives: stiffness (1/s^2), damping (1/s), max acceleration (m/s^2)
const STAND := Vector3(140.0, 14.0, 0.0)
const STAND_CAP := {"torso": 22.0, "limb": 30.0, "hand": 45.0}
const FLAIL := Vector3(160.0, 12.0, 30.0)
const CLUTCH_BACK := Vector3(0.05, 0.24, -0.04)  # torso frame: a spot behind z (m) is clutched on the flank instead, at least y out to the side and no further back than z
const CLUTCH_POLE := Vector3(-1.0, -0.5, -0.3)  # the clutching right arm's elbow bends this way (torso frame, X left; mirrored for the left)
const FRICTION_STAND := 0.05           # share of the sliding undone per step on the clay
const FRICTION_DOWN := 0.35
const GUNBAI_SIZE := 0.6               # m, the art's quad
const GUNBAI_GRIP := 0.31              # share of the quad from its centre down to the grip
const GUNBAI_LEN := 0.5                # m grip to tip, as a free body
const GUNBAI_TINT := Color("ffe08a")   # Style.BUTTER
# staff mode (see the header)
const STAFF_LEN := 2.1                 # m
const STAFF_R := 0.022                 # m
const STAFF_GRIP_END := 0.12           # m from the butt to the rear (right) hand
const STAFF_HAND_GAP := 0.38           # m between the hands
const STAFF_CARRY_GRIP := 0.82         # m from the butt to the right hand, carried upright
const STAFF_CARRY_AXIS := Vector3(-0.12, 1.0, 0.18)  # carried staff, torso frame
const STAFF_SIDE := 0.15               # m: the rear hand is this far to the right of the root ...
const STAFF_FWD := 0.15                # ... and this far in front of it
const STAFF_LOW := 0.3                 # m: a grip lower than this can't be held ...
const STAFF_HIGH := 1.85               # ... nor higher than this (head + arm)
const STAFF_TILT := 55.0               # degrees the staff may be tilted up / down (about its tip) to bring its grips into reach
const STAFF_MARGIN := 0.05             # m the tilt keeps the grips inside STAFF_LOW .. STAFF_HIGH
const STAFF_CROUCH := Vector2(1.05, 0.45)  # m: rear grip heights from no crouch .. full crouch
const STAFF_ORBIT := 1.8               # m from the orbit point, when not pushing
const STAFF_ORBIT_MIN := 1.0
const STAFF_ORBIT_MAX := 3.0
const STAFF_TRAVEL := 1.4              # m: radius taken while more than STAFF_TRAVEL_ARC away round the orbit
const STAFF_TRAVEL_ARC := 1.0
const STAFF_SPEED := 2.4               # m/s round the orbit at most ...
const STAFF_ACCEL := 6.0               # m/s^2 (round and in / out)
const RADIAL_SPEED := 1.2              # m/s in / out at most
const CENTER_TAU := 1.5                # s, smoothing of the orbit point
const SPOT_TAU := 0.8                  # s, smoothing of the spot to stand at for a push ...
const SPOT_SLACK := 0.15               # m: ... which, holding the staff, has to wander this far before the gyoji steps after it (the arms take up the rest)
const READY_LEAD := 1.0                # s before a push the staff is levelled at it ...
const RETRACT := 0.3                   # m short of the body, until ...
const THRUST := 0.1                    # s before the push, when it is jabbed home
const RELEASE_AIM := 0.3               # s after a push ends the staff stays levelled (pulling back over 2 THRUST)
const RELEASE := 0.65                  # s after a push ends before the next one is planned for
const STAFF_BLEND := 0.2               # s between carrying and levelled
const ENGAGE_IN := 0.3                 # m: the root this close to its spot levels the staff ...
const ENGAGE_OUT := 0.6                # ... and this far off gives up
const PIN := 0.5                       # share of the gap from a hand to its grip closed per constraint pass
# the dohyo, from data/dohyo.json (as drawn by dohyo.gd, and as the physics
# builds it); flat-floor replays have just the ground at height 0
static var CLAY_TOP := DohyoShape.value("clay_top_half")
static var CLAY_BASE := DohyoShape.value("clay_base_half")
static var CLAY_DEPTH := DohyoShape.value("clay_height")
static var BALE := DohyoShape.value("bale_radius")

enum { HIP_L, HIP_R, SH_L, SH_R, CHEST, HEAD, ELB_L, HAND_L, ELB_R, HAND_R,
	KNEE_L, ANKLE_L, TOE_L, KNEE_R, ANKLE_R, TOE_R, N_BODY }
enum { GB_GRIP = N_BODY, GB_TIP, GB_SIDE, ST_TIP, ST_BUTT, N_ALL }
const TORSO := [HIP_L, HIP_R, SH_L, SH_R, CHEST, HEAD]
const UPPER := [SH_L, SH_R, CHEST, HEAD, ELB_L, HAND_L, ELB_R, HAND_R]
const MIRROR := [HIP_R, HIP_L, SH_R, SH_L, CHEST, HEAD, ELB_R, HAND_R, ELB_L, HAND_L,
	KNEE_R, ANKLE_R, TOE_R, KNEE_L, ANKLE_L, TOE_L]
const MASS := [7.0, 7.0, 6.0, 6.0, 6.0, 5.0, 2.0, 1.2, 2.0, 1.2, 4.0, 2.0, 1.0, 4.0, 2.0, 1.0, 0.15, 0.1, 0.1, 0.6, 0.6]
const RADIUS := [0.09, 0.09, 0.08, 0.08, 0.08, 0.105, 0.045, 0.05, 0.045, 0.05,
	0.06, 0.045, 0.035, 0.06, 0.045, 0.035, 0.015, 0.015, 0.015, STAFF_R, STAFF_R]
# limb bones: [a, b, radius, skin?]; also the gyoji's colliders
const LIMBS := [[SH_L, ELB_L, 0.055], [ELB_L, HAND_L, 0.045], [SH_R, ELB_R, 0.055], [ELB_R, HAND_R, 0.045],
	[HIP_L, KNEE_L, 0.075], [KNEE_L, ANKLE_L, 0.055], [HIP_R, KNEE_R, 0.075], [KNEE_R, ANKLE_R, 0.055]]
const FEET := [[ANKLE_L, TOE_L], [ANKLE_R, TOE_R]]
const TORSO_COLLIDERS := [[HIP_L, SH_L, 0.1], [HIP_R, SH_R, 0.1], [HIP_L, HIP_R, 0.1], [SH_L, SH_R, 0.1],
	[HEAD, HEAD, 0.105], [HAND_L, HAND_L, 0.05], [HAND_R, HAND_R, 0.05], [ANKLE_L, TOE_L, 0.04], [ANKLE_R, TOE_R, 0.04]]
const FOOT_SIZE := Vector3(0.11, 0.06, 0.26)   # width, height, length
const HEEL := 0.065                    # m the foot reaches behind the ankle
const ANKLE_FLEX := Vector2(45.0, 105.0)  # degrees between shin and foot (82 standing)

static var _back := Vector3.ZERO       # "the back of the ring", fixed the first time a camera is seen

var _data = null
var _ready_ok := false
var _frames: Array = []
var _dt := 0.02
var _ring := 2.275
var _flat := false           # flat-floor stage: no mound, no bales
var _orbit_r := 1.975                  # the circle walked now: _orbit_in, or out past the bales
var _orbit_in := 1.975
var _wide := false                     # stepping out to / walking the wide circle
var _chased := 0.0                     # s a wrestler's hips have been within DANGER, on the inner circle
var _wide_clear := 0.0                 # s the inner circle has been clear while wide
var _orbit_rv := 0.0                   # m/s in / out
var _result_t := INF
var _winner := ""
var _winner_tint := GUNBAI_TINT
var _wrestlers: Array = []             # {prefix, pelvis (body index), start (Vector3), geoms: [{body, a, b, r}]}

# poses: {p: PackedVector3Array (N_BODY, local), tip, normal}
var _poses := {}
var _rest := {}                        # Vector2i(a, b) -> length
var _links: Array = []                 # [a, b, rest] or [a, b, min, max]
var _foot_local: Array = []            # each foot's box in its ankle-toe frame
var _self_pairs: Array = []            # collider pairs that may touch each other, [[a, b, r], [c, d, r]]

# state
var _sim_t := 0.0
var _x := PackedVector3Array()
var _prev := PackedVector3Array()
var _v := PackedVector3Array()
var _target_prev := PackedVector3Array()
var _inv := PackedFloat32Array()
var _orbit_a := 0.0
var _orbit_v := 0.0                    # rad/s
var _swap_to := NAN                    # angle of a spot switched to, or NAN
var _dir := 0                          # way round the circle, while moving
var _facing := Vector3.FORWARD
var _phase := 0.0
var _flail_phase := 0.0
var _knocked := false
var _knock_t := 0.0
var _hit := {}                         # where the knocking blow landed: {i, j, u (along i -> j), off (torso frame, axis to surface), side, hand (the clutching one): 1 left, -1 right}
var _contact := {}                     # the latest wrestler contact, the same shape
var _hurt := {}                        # arm / leg points for the hurt pose: {"brace"|"cradle"|"curl": {index: local point}}, left side
var _sweat: Array = []                 # [spawn time, position, velocity], flung while flailing
var _sweat_acc := 0.0
var _sweat_rng := RandomNumberGenerator.new()
var _look_bodies: Array = []           # replay body indices that can be looked at
var _look_target := -1                 # one of them, or -1: straight ahead
var _look_next := 0.0                  # sim time to pick again
var _look_rng := RandomNumberGenerator.new()
var _look := Vector2.ZERO              # head (yaw, pitch down) off the torso, radians
var _look_prev := Vector2.ZERO
var _sweat_mi: Array = []
var _push_time := 0.0
var _gunbai_free := false
var _shoves: Array = []                # [replay time, velocity change], from P / --push-gyoji
var _shove_rng := RandomNumberGenerator.new()
var _point := ""                       # "", "l", "r", "down"
var _point_t := 0.0
var _wcache: Array = []                # per wrestler geom: [a, b, r, vel] at the current step
var _wprev: Array = []
var _wcache_t := -1.0
var _root_p := Vector3.ZERO            # where the gyoji stands (the pose's root)
# staff mode
var _staff_mode := false
var _post_mode := false                # standing still at a facing target (header)
var _post := Vector3.ZERO              # where they stand then
var _post_face := Vector3.FORWARD      # and the way they face (the spot)
var _pushes: Array = []                # {t0, t1, body, at, dir}, by t0
var _center_w := 0                     # the wrestler whose pelvis is orbited
var _center := Vector3.ZERO            # the smoothed orbit point
var _rad := STAFF_ORBIT
var _rad_v := 0.0
var _staff_w := 0.0                    # 0 carried .. 1 levelled at the push
var _staff_free := false
var _aim := {}                         # the push being planned for (see _staff_aim)
var _spot := Vector3.ZERO              # its spot, smoothed
var _spot_t0 := NAN                    # the push _spot is for
var _goal_a := NAN                     # the orbit angle headed for, held until the spot moves GOAL_SLACK
var _stand_h: Array = []               # per wrestler, their standing pelvis height
var _crouch := 0.0                     # 0 .. 1, toward the low poses, for low wrestlers
var _move_w := 0.0                     # 0 .. 1, standing to moving pose, eased toward the speed's share

# drawing
var _limb_mi: Array = []
var _foot_mi: Array = []
var _hand_mi: Array = []
var _head_mi: MeshInstance3D
var _face: Node3D
var _torso_mi: Array = []              # hips, lower belly, belly, chest
var _gunbai_mi: MeshInstance3D
var _gunbai_mat: ShaderMaterial
var _staff_mi: MeshInstance3D


func _ready() -> void:
	_build_poses()
	_build_self_pairs()


func _process(_delta: float) -> void:
	var host := get_parent()
	var data = host.get("replay") if host else null
	if not data is Dictionary or (data as Dictionary).get("frames", []).is_empty():
		for c in get_children():
			(c as Node3D).visible = false
		return
	if not is_same(data, _data):
		_setup(data)
	if not _ready_ok or not _active():
		for c in get_children():
			(c as Node3D).visible = false
		return
	var t: float = maxf(float(host.get("play_time")), 0.0)
	if t < _sim_t - 1e-6:
		_reset()
	var steps := 0
	while _sim_t + H <= t + 1e-9 and steps < MAX_STEPS:
		_step()
		steps += 1
	_draw(clampf((t - (_sim_t - H)) / H, 0.0, 1.0))
	_draw_sweat(t)
	_face.update(t)
	_hide_staffed_arrow(host)


## While the staff is home on a push, hide that push's arrow but keep its
## force label (event_icons.gd shows the whole arrow node each frame, the
## viewer, our parent, updating its icons before we run; it never touches the
## node's parts, so every other push's are shown again here).
func _hide_staffed_arrow(host: Node) -> void:
	if not _staff_mode:
		return
	var icons = host.get("icons")
	if icons == null or not "pushes" in icons:
		return
	var staffed := not _knocked and _staff_w >= 0.5 and not _aim.is_empty() and is_visible_in_tree()
	for p in icons.pushes:
		if _owner_of(float(p["t0"])) != which:
			continue            # the other gyoji's to show or hide
		var hide := staffed and absf(float(p["t0"]) - float(_aim["t0"])) < 1e-6
		for c in (p["node"] as Node3D).get_children():
			if c is MeshInstance3D:
				(c as MeshInstance3D).visible = not hide


## Which gyoji has the push starting at t0 (-1: none of ours).
func _owner_of(t0: float) -> int:
	for p in _pushes:
		if absf(float(p["t0"]) - t0) < 1e-6:
			return p["owner"]
	return -1


## The second gyoji only takes part in staff mode, alongside the first.
func _active() -> bool:
	return which == 0 or (_staff_mode and _gyoji_count() >= 2)


## How many gyoji nodes (this script) share our parent.
func _gyoji_count() -> int:
	var n := 0
	for c in get_parent().get_children():
		if c.get_script() == get_script():
			n += 1
	return n


## The viewer adds these to its hint bar when a gyoji is present (once, for both).
func key_hints() -> String:
	return "G gyoji · P push gyoji" if which == 0 else ""


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey and event.pressed and not event.echo:
		if event.keycode == KEY_G:
			visible = not visible
		elif event.keycode == KEY_P and _ready_ok:
			_add_shove(_sim_t)


## A shove at replay time t: a random way round, a little upward.
func _add_shove(t: float) -> void:
	var a := _shove_rng.randf_range(0.0, TAU)
	var dir := Vector3(cos(a), _shove_rng.randf_range(0.1, 0.5), sin(a)).normalized()
	_shoves.append([t, dir * _shove_rng.randf_range(PUSH_SPEED.x, PUSH_SPEED.y)])


# ------------------------------------------------------------------ setup

func _setup(data: Dictionary) -> void:
	_data = data
	_shoves.clear()
	_shove_rng.seed = 1234 + 7 * which
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--push-gyoji="):
			for x in arg.substr(13).split(","):
				_add_shove(float(x))
	_ready_ok = false
	_frames = data["frames"]
	_dt = float(data["dt"])
	_ring = float(data.get("ring_radius", DohyoShape.value("ring_radius")))
	_orbit_in = _ring - ORBIT_IN
	_orbit_r = _orbit_in
	_wide = false
	_chased = 0.0
	_wide_clear = 0.0
	_orbit_rv = 0.0
	_flat = not DohyoShape.in_replay(data)
	var names: Array = data["bodies"]
	var index := {}
	for i in names.size():
		index[str(names[i])] = i
	_wrestlers.clear()
	_look_bodies.clear()
	for n in names:
		var name := str(n)
		if not name.ends_with("_pelvis"):
			continue
		var prefix := name.trim_suffix("pelvis")
		var w := {"prefix": prefix, "pelvis": index[name], "geoms": []}
		w["start"] = _body_xf(index[name], 0, 0, 0.0).origin
		for part in LOOK_PARTS:
			if index.has(prefix + part):
				_look_bodies.append(index[prefix + part])
		for g in data["geoms"]:
			if str(g["name"]).begins_with(prefix):
				w["geoms"].append(_geom_capsule(g))
		_wrestlers.append(w)
	if _wrestlers.is_empty():
		return
	# outside pushes (as event_icons.gd draws them): staff mode
	# each wrestler's standing pelvis height: high in the run of the replay
	_stand_h.clear()
	for w in _wrestlers:
		var hs: Array = []
		for i in range(0, _frames.size(), 5):
			hs.append(float(_frames[i]["p"][w["pelvis"]][1]))
		hs.sort()
		_stand_h.append(maxf(float(hs[int(0.9 * (hs.size() - 1))]), 0.3))
	_pushes.clear()
	var end := (_frames.size() - 1) * _dt
	for p in data.get("pushes", []):
		var f := Vector3(p["force"][0], p["force"][1], p["force"][2])
		if f.length() < 1e-3:
			continue
		var t1 = p.get("t1")
		_pushes.append({"t0": float(p["t0"]), "t1": float(t1) if t1 != null else end + 1.0,
			"body": int(p["body"]), "at": Vector3(p["at"][0], p["at"][1], p["at"][2]), "dir": f.normalized()})
	_pushes.sort_custom(func(a, b): return a["t0"] < b["t0"])
	_staff_mode = not _pushes.is_empty()
	_post_mode = false
	var tg = data.get("target")
	if not _staff_mode and tg is Dictionary and tg.has("look") and tg.has("at"):
		var at := Vector3(tg["at"][0], 0, tg["at"][2])
		var look := Vector3(tg["look"][0], 0, tg["look"][2])
		var d := at - look
		if d.length() > 0.05:
			_post_mode = true
			_post_face = d.normalized()
			_post = look - _post_face * Style.GYOJI_HEAD.z     # the head, forward of the root, over `look`
	_center_w = 0
	if _staff_mode:
		var body := str(names[_pushes[0]["body"]])
		for k in _wrestlers.size():
			if body.begins_with(_wrestlers[k]["prefix"]):
				_center_w = k
	_result_t = INF
	_winner = ""
	var result = data.get("result")
	if result is Dictionary and result.has("t"):
		_result_t = float(result["t"])
		var meta: Dictionary = data.get("meta", {})
		if _wrestlers.size() >= 2:
			if meta.get("winner") is float and int(meta["winner"]) < _wrestlers.size():
				_winner = _wrestlers[int(meta["winner"])]["prefix"]
			elif result.get("win") != result.get("loss"):
				_winner = _wrestlers[0 if result.get("win") else 1]["prefix"]
	if _back == Vector3.ZERO:
		var cam := get_viewport().get_camera_3d()
		var look := -cam.global_basis.z if cam else Vector3.ZERO
		look.y = 0.0
		_back = look.normalized() if look.length() > 0.1 else Vector3(0, 0, -1)
	_assign_pushes()
	_build_body(data.get("looks", {}))
	_ready_ok = true
	_reset()


## A wrestler geom as a capsule in its body's frame: {body, a, b, r}. Spheres
## are zero-length; boxes (feet) become a capsule along their long axis.
func _geom_capsule(g: Dictionary) -> Dictionary:
	var size: Array = g["size"]
	var q: Array = g["quat"]
	var p: Array = g["pos"]
	var xf := Transform3D(Basis(Quaternion(q[0], q[1], q[2], q[3])), Vector3(p[0], p[1], p[2]))
	var r: float
	var half := Vector3.ZERO
	match str(g["type"]):
		"capsule":
			r = size[0]
			half = Vector3(0, maxf(float(size[1]) * 0.5 - r, 0.0), 0)
		"box":
			r = minf(size[1], size[2]) * 0.5
			half = Vector3(maxf(float(size[0]) * 0.5 - r, 0.0), 0, 0)
		_:
			r = size[0]
	return {"body": int(g["body"]), "a": xf * (-half), "b": xf * half, "r": r}


## The gyoji's skin (Style.gyoji_skin): triadic to the wrestlers; the second
## gyoji's hue moved away from the first's (Style.hue_apart, as for two
## wrestlers of one colour). Robe: its complement.
func _skin(looks: Dictionary) -> Color:
	var skins: Array = []
	for w in _wrestlers:
		if not looks.get(w["prefix"], {}).get("prop", false):    # (a prop's greys have no hue)
			skins.append(looks[w["prefix"]]["skin"] if looks.has(w["prefix"]) else Style.CORAL)
	var skin := Style.gyoji_skin(skins)
	return Style.hue_apart(skin, [skin]) if which == 1 else skin


func _build_body(looks: Dictionary) -> void:
	for c in get_children():
		c.queue_free()
	_limb_mi.clear()
	_foot_mi.clear()
	_hand_mi.clear()
	_torso_mi.clear()
	var skin := _skin(looks)
	var robe := Style.complement(skin)
	var start: PackedVector3Array = _poses["start"]["p"]
	for l in LIMBS:
		var mi := MeshInstance3D.new()
		var cap := CapsuleMesh.new()
		cap.radius = l[2]
		cap.height = start[l[0]].distance_to(start[l[1]]) + 2.0 * l[2]
		cap.radial_segments = 24
		cap.rings = 8
		mi.mesh = cap
		mi.material_override = Style.toon(robe)
		add_child(mi)
		_limb_mi.append(mi)
	for f in FEET:
		var mi := MeshInstance3D.new()
		mi.mesh = Style.rounded_box(FOOT_SIZE / 2.0, Style.FOOT_ROUND * FOOT_SIZE.y / 2.0)
		mi.material_override = Style.toon(skin)
		add_child(mi)
		_foot_mi.append(mi)
	for i in 2:
		var mi := MeshInstance3D.new()
		var sp := SphereMesh.new()
		sp.radius = RADIUS[HAND_L]
		sp.height = 2.0 * sp.radius
		mi.mesh = sp
		mi.material_override = Style.toon(skin)
		add_child(mi)
		_hand_mi.append(mi)
	_head_mi = MeshInstance3D.new()
	var head := SphereMesh.new()
	head.radius = RADIUS[HEAD]
	head.height = 2.0 * head.radius
	_head_mi.mesh = head
	_head_mi.material_override = Style.toon(skin)
	add_child(_head_mi)
	_build_face()
	# the torso: three side-to-side capsules like the wrestlers', much thinner
	for spec in [[0.1, 0.3], [0.095, 0.27], [0.095, 0.28], [0.1, 0.36]]:
		var mi := MeshInstance3D.new()
		var cap := CapsuleMesh.new()
		cap.radius = spec[0]
		cap.height = spec[1]
		cap.radial_segments = 24
		cap.rings = 8
		mi.mesh = cap
		mi.material_override = Style.toon(robe)
		add_child(mi)
		_torso_mi.append(mi)
	# sweat droplets: the event icons' droplet art, as small camera-facing stickers
	_sweat_mi.clear()
	var drop_mat := EventIcons._material("droplet")
	if drop_mat:
		for i in SWEAT_MAX:
			var mi := MeshInstance3D.new()
			var q := QuadMesh.new()
			q.size = Vector2.ONE * SWEAT_SIZE
			mi.mesh = q
			mi.material_override = drop_mat
			mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			mi.set_instance_shader_parameter("tint", Style.SKY)
			mi.visible = false
			add_child(mi)
			_sweat_mi.append(mi)
	_gunbai_mi = MeshInstance3D.new()
	var quad := QuadMesh.new()
	quad.size = Vector2.ONE * GUNBAI_SIZE
	_gunbai_mi.mesh = quad
	_gunbai_mat = _gunbai_material()
	_gunbai_mi.material_override = _gunbai_mat
	_gunbai_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(_gunbai_mi)
	_staff_mi = MeshInstance3D.new()
	var staff := CylinderMesh.new()
	staff.top_radius = STAFF_R
	staff.bottom_radius = STAFF_R
	staff.height = STAFF_LEN
	staff.radial_segments = 12
	_staff_mi.mesh = staff
	_staff_mi.material_override = Style.toon(EventIcons.PUSH_COLOR)
	add_child(_staff_mi)
	_winner_tint = GUNBAI_TINT
	if _winner != "" and looks.has(_winner):
		_winner_tint = looks[_winner]["skin"]


## The gyoji's own eyes and mouth (assets/eyes|mouths/gyoji.png), blinking
## like the wrestlers'. While the bout is on the mouth opens for TALK_OPEN
## every TALK_GAP; at the end it shouts (o_shout) for SHOUT, then rests.
func _build_face() -> void:
	# face.gd's patch faces +x with the wearer's left at -z; the head's frame
	# has +x left and +z forward
	var pivot := Node3D.new()
	pivot.basis = Basis(Vector3(0, 0, 1), Vector3.UP, Vector3(-1, 0, 0))
	_head_mi.add_child(pivot)
	var duration := (_frames.size() - 1) * _dt
	var end := minf(_result_t, duration)
	_face = Face.new()
	pivot.add_child(_face)
	_face.setup({"eyes": "gyoji", "mouth": "gyoji", "name": "gyoji"}, _dt, duration + 30.0, Vector3.ZERO, RADIUS[HEAD])
	var rng := RandomNumberGenerator.new()
	rng.seed = hash("gyoji") + _frames.size() + 97 * which
	var spans: Array = []
	var t := rng.randf_range(0.2, TALK_GAP.x)
	while t + TALK_OPEN < end:
		spans.append([t, t + TALK_OPEN, "open"])
		t += rng.randf_range(TALK_GAP.x, TALK_GAP.y)
	spans.append([end, end + SHOUT, "o_shout"])
	_face.mouth_spans = spans


## The gunbai art as a two-sided flat card in the world (icon_decal.gdshader:
## depth tested, unlike the event icons' billboards).
func _gunbai_material() -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = load("res://icon_decal.gdshader")
	var path := ProjectSettings.globalize_path("res://").path_join("../assets/icons/gunbai.png").simplify_path()
	if FileAccess.file_exists(path):
		var img := Image.load_from_file(path)
		# clear pixels take their edge colour, so filtering never pulls in their
		# (maybe black) rgb as a dark fringe
		img.fix_alpha_edges()
		img.generate_mipmaps()
		m.set_shader_parameter("icon", ImageTexture.create_from_image(img))
	return m


# ------------------------------------------------------------------ poses

func _build_poses() -> void:
	var s := PackedVector3Array()
	s.resize(N_BODY)
	s[HIP_L] = Vector3(0.10, 0.80, 0.0)
	s[SH_L] = Vector3(0.17, 1.27, 0.13)
	s[CHEST] = Vector3(0.0, 1.10, 0.16)
	s[HEAD] = Style.GYOJI_HEAD
	s[ELB_L] = Vector3(0.36, 1.03, -0.08)
	s[HAND_L] = Vector3(0.17, 0.87, 0.03)
	s[KNEE_L] = Vector3(0.18, 0.45, 0.16)
	s[ANKLE_L] = Vector3(0.21, 0.08, 0.0)
	s[TOE_L] = Vector3(0.23, 0.035, 0.17)
	for i in [HIP_L, SH_L, ELB_L, HAND_L, KNEE_L, ANKLE_L, TOE_L]:
		s[MIRROR[i]] = _mirror(s[i])
	s[HAND_R] = Vector3(-0.20, 0.88, 0.13)      # gunbai hand: in front of the hip, so the fan shows
	# rest lengths, from the start pose
	_links.clear()
	for a in TORSO.size():
		for b in range(a + 1, TORSO.size()):
			_link(s, TORSO[a], TORSO[b])
	for l in LIMBS:
		_link(s, l[0], l[1])
	for f in FEET:
		_link(s, f[0], f[1])
	# knee to toe holds the ankle's angle, within ANKLE_FLEX (a crouch bends it)
	for leg in [[KNEE_L, ANKLE_L, TOE_L], [KNEE_R, ANKLE_R, TOE_R]]:
		var shin := s[leg[0]].distance_to(s[leg[1]])
		var foot := s[leg[1]].distance_to(s[leg[2]])
		var reach := func(deg: float) -> float:
			return sqrt(shin * shin + foot * foot - 2.0 * shin * foot * cos(deg_to_rad(deg)))
		_links.append([leg[0], leg[2], reach.call(ANKLE_FLEX.x), reach.call(ANKLE_FLEX.y)])
	# the foot box in its ankle-toe frame: as standing, sole flat on the ground
	# (under the toe's ball) and the heel HEEL behind the ankle
	_foot_local.clear()
	for f in FEET:
		var a: Vector3 = s[f[0]]
		var b: Vector3 = s[f[1]]
		var flat := Vector3(b.x - a.x, 0.0, b.z - a.z).normalized()
		var sole := Vector3(a.x, b.y - RADIUS[f[1]], a.z)
		var want := Transform3D(Basis(Vector3.UP.cross(flat).normalized(), Vector3.UP, flat),
			sole + flat * (FOOT_SIZE.z * 0.5 - HEEL) + Vector3.UP * FOOT_SIZE.y * 0.5)
		_foot_local.append(_foot_frame(a, b, Vector3.UP).affine_inverse() * want)

	# gunbai tip up, tilted forward 30 degrees to clear the shoulder, face forward
	_poses["start"] = {"p": s, "tip": Vector3(0, 0.866, 0.5), "normal": Vector3(0, -0.5, 0.866)}
	var right_fwd := {ELB_R: Vector3(-0.27, 1.00, 0.12), HAND_R: Vector3(-0.15, 0.93, 0.36)}
	# hips low with the feet wider, hips high with them closer
	_poses["move1"] = {"p": _variant(s, -0.035, 0.03, right_fwd, 0.05), "tip": Vector3.BACK, "normal": Vector3.DOWN}
	_poses["move2"] = {"p": _variant(s, 0.035, -0.02, right_fwd, -0.04), "tip": Vector3.BACK, "normal": Vector3.DOWN}
	_poses["point_l"] = {"p": _variant(s, 0.04, -0.03, {ELB_R: Vector3(0.0, 1.30, 0.42), HAND_R: Vector3(0.40, 1.32, 0.52)}),
		"tip": Vector3(1, 0, 0), "normal": Vector3.DOWN}
	_poses["point_r"] = {"p": _variant(s, 0.04, -0.03, {ELB_R: Vector3(-0.52, 1.30, 0.18), HAND_R: Vector3(-0.82, 1.32, 0.24)}),
		"tip": Vector3(-1, 0, 0), "normal": Vector3.DOWN}
	_poses["point_down"] = {"p": _variant(s, 0.0, 0.0, {ELB_R: Vector3(-0.16, 1.05, 0.42), HAND_R: Vector3(-0.10, 0.86, 0.66)}),
		"tip": Vector3(0, -0.5, 0.866), "normal": Vector3(0, -0.866, -0.5)}
	var f1 := _variant(s, 0.0, 0.0, {
		ELB_L: Vector3(0.38, 1.55, 0.10), HAND_L: Vector3(0.42, 1.88, 0.18),
		ELB_R: Vector3(-0.30, 1.05, 0.30), HAND_R: Vector3(-0.20, 0.95, 0.58),
		KNEE_L: Vector3(0.18, 0.62, 0.38), ANKLE_L: Vector3(0.20, 0.30, 0.48), TOE_L: Vector3(0.21, 0.27, 0.65),
		KNEE_R: Vector3(-0.22, 0.42, 0.10), ANKLE_R: Vector3(-0.30, 0.05, 0.06), TOE_R: Vector3(-0.32, 0.02, 0.23)})
	var f2 := PackedVector3Array()
	f2.resize(N_BODY)
	for i in N_BODY:
		f2[MIRROR[i]] = _mirror(f1[i])
	_poses["flail1"] = {"p": f1, "tip": Vector3.UP, "normal": Vector3.BACK}
	_poses["flail2"] = {"p": f2, "tip": Vector3.UP, "normal": Vector3.BACK}
	# hurt (left side; mirrored for the right): the free arm braced out to the
	# side, or a hit arm drawn in front of the chest, and a hit leg drawn up
	var brace := _variant(s, 0.0, 0.0, {ELB_L: Vector3(0.36, 1.10, 0.06), HAND_L: Vector3(0.58, 0.92, 0.16)})
	var cradle := _variant(s, 0.0, 0.0, {ELB_L: Vector3(0.30, 1.02, 0.14), HAND_L: Vector3(0.06, 1.10, 0.38)})
	_hurt = {"brace": {ELB_L: brace[ELB_L], HAND_L: brace[HAND_L]},
		"cradle": {ELB_L: cradle[ELB_L], HAND_L: cradle[HAND_L]},
		"curl": {KNEE_L: f1[KNEE_L], ANKLE_L: f1[ANKLE_L], TOE_L: f1[TOE_L]}}
	# the low ones: each with the hips well down, knees forward, feet wider
	# and the upper body leaning forward
	for k in ["start", "move1", "move2"]:
		var src: Dictionary = _poses[k]
		_poses[k + "_low"] = {"p": _lowered(src["p"]), "tip": src["tip"], "normal": src["normal"]}


## Which of the gyoji's own parts collide: every pair except neighbours,
## i.e. parts sharing a point (upper arm / forearm, forearm / hand, ...) and
## parts hung on the torso (upper arms, thighs) against the torso, which is
## rigid anyway. The dropped gunbai collides with everything.
func _build_self_pairs() -> void:
	var parts: Array = LIMBS + TORSO_COLLIDERS + [[GB_GRIP, GB_TIP, 0.02], [ST_TIP, ST_BUTT, STAFF_R]]
	_self_pairs.clear()
	for m in parts.size():
		for n in range(m + 1, parts.size()):
			var a: Array = parts[m]
			var b: Array = parts[n]
			var a_pts := [a[0], a[1]]
			var b_pts := [b[0], b[1]]
			var shared := false
			for i in a_pts:
				if i in b_pts:
					shared = true
			var a_torso: bool = a[0] in TORSO and a[1] in TORSO
			var b_torso: bool = b[0] in TORSO and b[1] in TORSO
			if shared or (a_torso and (b[0] in TORSO or b[1] in TORSO)) or (b_torso and (a[0] in TORSO or a[1] in TORSO)):
				continue
			_self_pairs.append([a, b])


func _link(p: PackedVector3Array, a: int, b: int) -> void:
	var d := p[a].distance_to(p[b])
	_rest[Vector2i(a, b)] = d
	_links.append([a, b, d])


static func _mirror(v: Vector3) -> Vector3:
	return Vector3(-v.x, v.y, v.z)


## The start pose with the upper body (torso, head, arms) raised by `dy`, the
## knees moved forward by `knee_dz`, each foot moved `feet_dx` outward, then
## the points in `set`. Arms are brought back to their rest lengths keeping
## each bone's direction; legs reach from the hip to the ankle (moved in if out
## of reach) with the knee bent toward where it was put.
func _variant(s: PackedVector3Array, dy: float, knee_dz: float, set: Dictionary, feet_dx := 0.0) -> PackedVector3Array:
	var p := s.duplicate()
	for i in TORSO + [ELB_L, HAND_L, ELB_R, HAND_R]:
		p[i] += Vector3(0, dy, 0)
	p[KNEE_L] += Vector3(feet_dx * 0.5, 0, knee_dz)
	p[KNEE_R] += Vector3(-feet_dx * 0.5, 0, knee_dz)
	for i in [ANKLE_L, TOE_L]:
		p[i] += Vector3(feet_dx, 0, 0)
	for i in [ANKLE_R, TOE_R]:
		p[i] -= Vector3(feet_dx, 0, 0)
	for i in set:
		p[i] = set[i]
	for chain in [[SH_L, ELB_L, HAND_L], [SH_R, ELB_R, HAND_R]]:
		for k in range(1, chain.size()):
			var a: int = chain[k - 1]
			var b: int = chain[k]
			var d := p[b] - p[a]
			p[b] = p[a] + d.normalized() * float(_rest[Vector2i(a, b)])
	for leg in [[HIP_L, KNEE_L, ANKLE_L, TOE_L], [HIP_R, KNEE_R, ANKLE_R, TOE_R]]:
		var hip: Vector3 = p[leg[0]]
		var l1: float = _rest[Vector2i(leg[0], leg[1])]
		var l2: float = _rest[Vector2i(leg[1], leg[2])]
		var d: Vector3 = p[leg[2]] - hip
		var reach := clampf(d.length(), absf(l1 - l2) + 0.01, l1 + l2 - 0.001)
		var dir := d.normalized()
		var foot: Vector3 = p[leg[3]] - p[leg[2]]
		p[leg[2]] = hip + dir * reach
		var along := (l1 * l1 - l2 * l2 + reach * reach) / (2.0 * reach)
		var pole: Vector3 = p[leg[1]] - hip
		pole = pole - dir * pole.dot(dir)
		if pole.length() < 1e-4:
			pole = Vector3.BACK
		p[leg[1]] = hip + dir * along + pole.normalized() * sqrt(maxf(l1 * l1 - along * along, 0.0))
		p[leg[3]] = p[leg[2]] + foot.normalized() * float(_rest[Vector2i(leg[2], leg[3])])
	return p


## A pose crouched: LOW_DROP down, knees LOW_KNEE forward, feet LOW_FEET
## wider, then the upper body tipped LOW_LEAN forward about the hips.
func _lowered(src: PackedVector3Array) -> PackedVector3Array:
	var p := _variant(src, -LOW_DROP, LOW_KNEE, {}, LOW_FEET)
	var hips := (p[HIP_L] + p[HIP_R]) * 0.5
	var tip := Basis(Vector3.RIGHT, deg_to_rad(LOW_LEAN))
	for i in UPPER:
		p[i] = hips + tip * (p[i] - hips)
	return p


## A pose's torso frame (origin mid-hips, X left, Y up the spine, Z forward).
static func _torso_frame(p: PackedVector3Array) -> Transform3D:
	var hips := (p[HIP_L] + p[HIP_R]) * 0.5
	var up := ((p[SH_L] + p[SH_R]) * 0.5 - hips).normalized()
	var left := (p[HIP_L] - p[HIP_R] + p[SH_L] - p[SH_R])
	left = (left - up * left.dot(up)).normalized()
	return Transform3D(Basis(left, up, left.cross(up)), hips)


## Two poses mixed: points and gunbai direction.
func _mix(a: Dictionary, b: Dictionary, w: float) -> Dictionary:
	if w <= 0.0:
		return a
	if w >= 1.0:
		return b
	var p := PackedVector3Array()
	p.resize(N_BODY)
	var pa: PackedVector3Array = a["p"]
	var pb: PackedVector3Array = b["p"]
	for i in N_BODY:
		p[i] = pa[i].lerp(pb[i], w)
	return _mix_gunbai(a, b, w, p)


## `a` with its upper body (shoulders, chest, head, arms) mixed toward `b`'s,
## carried on `a`'s hips: the legs keep doing what `a` does.
func _mix_upper(a: Dictionary, b: Dictionary, w: float) -> Dictionary:
	if w <= 0.0:
		return a
	var pa: PackedVector3Array = a["p"]
	var pb: PackedVector3Array = b["p"]
	var p := pa.duplicate()
	var shift := (pa[HIP_L] + pa[HIP_R] - pb[HIP_L] - pb[HIP_R]) * 0.5
	for i in UPPER:
		p[i] = pa[i].lerp(pb[i] + shift, w)
	return _mix_gunbai(a, b, minf(w, 1.0), p)


func _mix_gunbai(a: Dictionary, b: Dictionary, w: float, p: PackedVector3Array) -> Dictionary:
	if w >= 1.0:
		return {"p": p, "tip": b["tip"], "normal": b["normal"]}
	var tip: Vector3 = (a["tip"] as Vector3).lerp(b["tip"], w)
	if tip.length() < 1e-3:
		tip = b["tip"]
	tip = tip.normalized()
	var n: Vector3 = (a["normal"] as Vector3).lerp(b["normal"], w)
	n = n - tip * n.dot(tip)
	if n.length() < 1e-3:
		n = b["normal"]
	return {"p": p, "tip": tip, "normal": n.normalized()}


# ------------------------------------------------------------------ replay

func _body_xf(k: int, i0: int, i1: int, a: float) -> Transform3D:
	var fa: Dictionary = _frames[i0]
	var fb: Dictionary = _frames[i1]
	var pa: Array = fa["p"][k]
	var pb: Array = fb["p"][k]
	var qa: Array = fa["q"][k]
	var qb: Array = fb["q"][k]
	var q := Quaternion(qa[0], qa[1], qa[2], qa[3]).slerp(Quaternion(qb[0], qb[1], qb[2], qb[3]), a)
	return Transform3D(Basis(q), Vector3(pa[0], pa[1], pa[2]).lerp(Vector3(pb[0], pb[1], pb[2]), a))


func _frame_at(t: float) -> Array:
	var f := clampf(t / _dt, 0.0, float(_frames.size() - 1))
	var i0 := int(floor(f))
	return [i0, mini(i0 + 1, _frames.size() - 1), f - i0]


func _pelvis_at(w: Dictionary, fr: Array) -> Vector3:
	var p := _body_xf(w["pelvis"], fr[0], fr[1], fr[2]).origin
	return Vector3(p.x, 0, p.z)


## Every wrestler part as a world capsule at time t, with its velocity (zero
## unless the last cache was the step before).
func _cache_wrestlers(fr: Array, t: float) -> void:
	_wprev = _wcache if absf(_wcache_t - (t - H)) < 1e-6 else []
	_wcache_t = t
	_wcache = []
	var k := 0
	for w in _wrestlers:
		var xfs := {}
		for g in w["geoms"]:
			var b: int = g["body"]
			if not xfs.has(b):
				xfs[b] = _body_xf(b, fr[0], fr[1], fr[2])
			var xf: Transform3D = xfs[b]
			var a: Vector3 = xf * (g["a"] as Vector3)
			var e: Vector3 = xf * (g["b"] as Vector3)
			var vel := Vector3.ZERO
			if k < _wprev.size():
				vel = ((a + e) * 0.5 - ((_wprev[k][0] as Vector3) + (_wprev[k][1] as Vector3)) * 0.5) / H
			_wcache.append([a, e, g["r"], vel])
			k += 1


# ------------------------------------------------------------------ simulation

func _reset() -> void:
	_sim_t = 0.0
	_knocked = false
	_hit = {}
	_contact = {}
	_sweat.clear()
	_sweat_acc = 0.0
	_sweat_rng.seed = 4321 + which
	_look_rng.seed = 2468 + 13 * which
	_look_target = -1
	_look_next = 0.0
	_look = Vector2.ZERO
	_look_prev = Vector2.ZERO
	_gunbai_free = false
	_push_time = 0.0
	_point = ""
	_phase = 0.0
	_flail_phase = 0.0
	_swap_to = NAN
	_dir = 0
	_orbit_v = 0.0
	_wcache = []
	_wprev = []
	var fr := _frame_at(0.0)
	var start: Vector3
	if _wrestlers.size() >= 2:
		var spots := _spots(_pelvis_at(_wrestlers[0], fr), _pelvis_at(_wrestlers[1], fr))
		start = _back * _orbit_r
		if not spots.is_empty():
			start = spots[0] if (spots[0] as Vector3).dot(_back) >= (spots[1] as Vector3).dot(_back) else spots[1]
	else:
		start = _back * _orbit_r
	_orbit_a = atan2(start.z, start.x)
	_root_p = _orbit_pos(_orbit_a)
	_facing = _face_dir(_root_p, fr)
	_staff_w = 0.0
	_staff_free = false
	_aim = {}
	_rad_v = 0.0
	_spot_t0 = NAN
	_goal_a = NAN
	_move_w = 0.0
	_crouch = 0.0          # starting already crouched with a low wrestler
	for k in _wrestlers.size():
		var h := _body_xf(_wrestlers[k]["pelvis"], fr[0], fr[1], fr[2]).origin.y
		_crouch = maxf(_crouch, smoothstep(CROUCH_AT.x, CROUCH_AT.y, h / float(_stand_h[k])))
	if _staff_mode:
		# round the pushed wrestler: the first gyoji at the first push's spot
		# (else at the back, away from the camera), the second opposite
		_center = _pelvis_at(_wrestlers[_center_w], fr)
		var first := _staff_start(fr)
		_orbit_a = first.x + PI * which
		_rad = first.y if which == 0 else STAFF_ORBIT
		_root_p = _inside(_center + _orbit_u(_orbit_a) * _rad)
		var d := _center - _root_p
		_facing = d.normalized() if d.length() > 0.05 else -_back
	elif _post_mode:
		_root_p = _post
		_facing = _post_face
	var root := _root_xf()
	var p: PackedVector3Array = _mix(_poses["start"], _poses["start_low"], _crouch)["p"]
	_x.resize(N_ALL)
	_v.resize(N_ALL)
	_inv.resize(N_ALL)
	_target_prev.resize(N_BODY)
	for i in N_ALL:
		_inv[i] = 1.0 / float(MASS[i])
		_v[i] = Vector3.ZERO
	for i in N_BODY:
		_x[i] = root * p[i]
		_target_prev[i] = _x[i]
	_place_gunbai(_poses["start"])
	_place_staff()
	_prev = _x.duplicate()
	_wcache_t = -1.0


func _orbit_u(a: float) -> Vector3:
	return Vector3(cos(a), 0, sin(a))


func _orbit_pos(a: float) -> Vector3:
	return _orbit_u(a) * _orbit_r


## A ground point pulled in to the ring's orbit circle if beyond it (any point
## on a flat floor).
func _inside(p: Vector3) -> Vector3:
	p.y = 0.0
	if not _flat and p.length() > _orbit_r:
		p = p.normalized() * _orbit_r
	return p


func _root_xf() -> Transform3D:
	var left := Vector3.UP.cross(_facing).normalized()
	return Transform3D(Basis(left, Vector3.UP, _facing), _root_p)


## Facing: the ring centre, pulled a little toward the wrestlers.
func _face_dir(at: Vector3, fr: Array) -> Vector3:
	var mid := Vector3.ZERO
	for w in _wrestlers:
		mid += _pelvis_at(w, fr)
	mid /= _wrestlers.size()
	var d := mid * 0.4 - at
	d.y = 0
	return d.normalized() if d.length() > 0.05 else -at.normalized()


## The two points of the circle equidistant from a and b (nearest the wrestlers' line first), or [].
func _spots(a: Vector3, b: Vector3) -> Array:
	var d := b - a
	if d.length() < 1e-3:
		return []
	var n := Vector3(-d.z, 0, d.x).normalized()
	var m := (a + b) * 0.5
	var mn := m.dot(n)
	var disc := mn * mn - m.length_squared() + _orbit_r * _orbit_r
	if disc < 0.0:
		return []
	var r := sqrt(disc)
	return [m + n * (-mn + r), m + n * (-mn - r)]


func _clearance(p: Vector3, hips: Array) -> float:
	var c := INF
	for h in hips:
		c = minf(c, p.distance_to(h))
	return c


## Where on the circle to head for (an angle), by the rules in the header.
func _orbit_goal(hips: Array) -> float:
	var me := _orbit_pos(_orbit_a)
	if hips.size() == 1:
		var here := _orbit_pos(_orbit_a if is_nan(_swap_to) else _swap_to)
		var h: Vector3 = hips[0]
		if _clearance(here, hips) < DANGER and h.length() > 0.05:
			var away := -h.normalized()
			_swap_to = atan2(away.z, away.x)
		return _orbit_a if is_nan(_swap_to) else _swap_to
	var spots := _spots(hips[0], hips[1])
	if spots.is_empty():
		return _orbit_a if is_nan(_swap_to) else _swap_to
	var near: Vector3 = spots[0] if me.distance_to(spots[0]) <= me.distance_to(spots[1]) else spots[1]
	var far: Vector3 = spots[1] if near == spots[0] else spots[0]
	var goal := near
	if not is_nan(_swap_to):
		# keep tracking the spot switched to, until it is the near one or worse
		var was := _orbit_pos(_swap_to)
		var held: Vector3 = spots[0] if was.distance_to(spots[0]) <= was.distance_to(spots[1]) else spots[1]
		if held == near or (_clearance(held, hips) < DANGER and _clearance(near, hips) > _clearance(held, hips) + SWAP_MARGIN):
			_swap_to = NAN
		else:
			goal = held
	elif _clearance(near, hips) < DANGER and _clearance(far, hips) > _clearance(near, hips) + SWAP_MARGIN:
		goal = far
	if goal != near:
		_swap_to = atan2(goal.z, goal.x)
	return atan2(goal.z, goal.x)


## Out to the wide circle past the bales when getting round seems unlikely,
## back in once the inner one has stayed clear (header); then in / out toward it.
func _widen(hips: Array, route: Vector2) -> void:
	if _flat:
		return
	var stuck := route.y == 0.0 and absf(wrapf(_goal_a - _orbit_a, -PI, PI)) * _orbit_r > 0.03
	var c := _clearance(_orbit_pos(_orbit_a), hips)
	_chased = _chased + H if c < DANGER else 0.0
	if not _wide and (stuck or c < RETREAT or _chased >= CHASED):
		_wide = true
		_wide_clear = 0.0
	elif _wide:
		var inner := _orbit_u(_orbit_a) * _orbit_in
		_wide_clear = _wide_clear + H if _clearance(inner, hips) > DANGER and not stuck else 0.0
		if _wide_clear >= WIDE_HOLD:
			_wide = false
	var goal_r := _ring + 2.0 * BALE + WIDE_OUT if _wide else _orbit_in
	var dr := goal_r - _orbit_r
	var want := signf(dr) * minf(RADIAL_SPEED, sqrt(2.0 * ORBIT_ACCEL * absf(dr)))
	_orbit_rv = move_toward(_orbit_rv, want, ORBIT_ACCEL * H)
	_orbit_r += _orbit_rv * H
	if (goal_r - _orbit_r) * dr <= 0.0:
		_orbit_r = goal_r
		_orbit_rv = 0.0


## The way round (+1 / -1) to an angle, and how far that way: the short way,
## unless it passes too close to a wrestler and the long way is clearer; no
## distance at all if both ways are blocked.
func _route(goal: float, hips: Array) -> Vector2:
	var short := wrapf(goal - _orbit_a, -PI, PI)
	var ways := []
	for s in [signf(short) if short != 0.0 else 1.0, -signf(short) if short != 0.0 else -1.0]:
		var dist := fposmod(s * (goal - _orbit_a), TAU)
		var clear := INF
		for k in range(1, 9):
			clear = minf(clear, _clearance(_orbit_pos(_orbit_a + s * dist * k / 8.0), hips))
		ways.append([s, dist, clear])
	var pick: Array = ways[0]
	var other: Array = ways[1]
	if pick[2] < PATH_CLEAR and other[2] > pick[2] + 0.3:
		pick = ways[1]
		other = ways[0]
	# while moving, don't turn round unless the way ahead got bad
	if _dir != 0 and pick[0] != _dir and absf(_orbit_v) > 0.1:
		var ahead: Array = ways[0] if ways[0][0] == _dir else ways[1]
		if ahead[2] >= PATH_CLEAR and ahead[1] < PI * 1.2:
			pick = ahead
	if pick[2] < PATH_BLOCKED:
		return Vector2(pick[0], 0.0)
	return Vector2(pick[0], pick[1])


func _step() -> void:
	var t := _sim_t + H
	var fr := _frame_at(t)
	var hips: Array = []
	for w in _wrestlers:
		hips.append(_pelvis_at(w, fr))

	# where to be, and the pose
	var pose: Dictionary
	if not _knocked:
		var was := _root_p
		var face: Vector3
		if _staff_mode:
			face = _staff_orbit(t, fr)
		elif _post_mode:
			face = _post_face
		else:
			var goal := _orbit_goal(hips)
			if is_nan(_goal_a) or absf(wrapf(goal - _goal_a, -PI, PI)) * _orbit_r > GOAL_SLACK \
					or _clearance(_orbit_pos(_goal_a), hips) < DANGER:
				_goal_a = goal
			var route := _route(_goal_a, hips)
			var want := route.x * minf(ORBIT_SPEED, sqrt(2.0 * ORBIT_ACCEL * route.y * _orbit_r)) / _orbit_r
			if route.y * _orbit_r < 0.03:
				want = 0.0
			_orbit_v = move_toward(_orbit_v, want, ORBIT_ACCEL / _orbit_r * H)
			_dir = int(signf(_orbit_v)) if absf(_orbit_v) > 0.02 else 0
			_orbit_a += _orbit_v * H
			_widen(hips, route)
			_root_p = _orbit_pos(_orbit_a)
			face = _face_dir(_root_p, fr)
		_facing = _facing.slerp(face, minf(1.0, TURN_RATE * H)).normalized()
		# walk at the speed the root actually moves (the orbit point's too)
		var speed := was.distance_to(_root_p) / H
		_phase = fmod(_phase + TAU * speed / STRIDE * H, TAU)
		_move_w = move_toward(_move_w, smoothstep(MOVE_SPEED.x, MOVE_SPEED.y, speed), H / MOVE_BLEND_TIME)
		var mw := _move_w
		var stride := 0.5 - 0.5 * cos(_phase)
		pose = _mix(_poses["start"], _mix(_poses["move1"], _poses["move2"], stride), mw)
		# crouched along with a low wrestler, or to reach a low staff
		var low_w := 0.0
		for k in _wrestlers.size():
			var h := _body_xf(_wrestlers[k]["pelvis"], fr[0], fr[1], fr[2]).origin.y
			low_w = maxf(low_w, smoothstep(CROUCH_AT.x, CROUCH_AT.y, h / float(_stand_h[k])))
		_crouch = move_toward(_crouch, low_w, H / CROUCH_TIME)
		var crouch := maxf(_crouch, _staff_crouch())
		if crouch > 0.0:
			var low := _mix(_poses["start_low"], _mix(_poses["move1_low"], _poses["move2_low"], stride), mw)
			pose = _mix(pose, low, crouch)
		if _staff_mode:
			pose = _staff_pose(pose)
		elif t >= _result_t + POINT_DELAY:
			if _point == "":
				_point = _point_side()
				_point_t = t
			pose = _mix_upper(pose, _poses["point_" + _point], smoothstep(0.0, POINT_BLEND, t - _point_t))
	else:
		_flail_phase = fmod(_flail_phase + TAU / FLAIL_PERIOD * H, TAU)
		pose = _hurt_pose(_mix(_poses["flail1"], _poses["flail2"], 0.5 - 0.5 * cos(_flail_phase)))

	# shoves due this step: the chest takes the blow, shoulders and head some of it
	for sh in _shoves:
		if sh[0] >= _sim_t - 1e-9 and sh[0] < t - 1e-9:
			for i in [CHEST, SH_L, SH_R, HEAD]:
				_v[i] += (sh[1] as Vector3) * (1.0 if i == CHEST else 0.7)
			_knock(_hit_at(CHEST, CHEST, _torso_frame(_x) * Vector3(0, 0.25, 0.04), sh[1], 0.12))

	# drives
	var acc := PackedVector3Array()
	acc.resize(N_ALL)
	for i in N_ALL:
		acc[i] = GRAVITY
	var p: PackedVector3Array = pose["p"]
	if not _knocked:
		var root := _root_xf()
		for i in N_BODY:
			var tgt := root * p[i]
			var tv := (tgt - _target_prev[i]) / H
			_target_prev[i] = tgt
			var a := -GRAVITY + (tgt - _x[i]) * STAND.x + (tv - _v[i]) * STAND.y
			var cap: float = STAND_CAP["torso"] if i in TORSO else STAND_CAP["hand"] if i in [HAND_L, HAND_R] else STAND_CAP["limb"]
			acc[i] += a.limit_length(cap)
	else:
		# limbs pull toward the pose relative to the torso; the torso pays for it.
		# The pull's cap tires away to nothing over FLAIL_FADE, so they go limp
		var strength := _flail_strength(t)
		var frame := _torso_frame(_x) * _torso_frame(p).affine_inverse()
		var tv := Vector3.ZERO
		var tm := 0.0
		for i in TORSO:
			tv += _v[i] * MASS[i]
			tm += MASS[i]
		tv /= tm
		var total := Vector3.ZERO
		for i in N_BODY:
			if i in TORSO:
				continue
			var a := ((frame * p[i]) - _x[i]) * FLAIL.x + (tv - _v[i]) * FLAIL.y
			a = a.limit_length(FLAIL.z * strength)
			acc[i] += a
			total += a * MASS[i]
		for i in TORSO:
			acc[i] -= total / tm

	# integrate
	_prev = _x.duplicate()
	var sim: Array = range(N_BODY)
	if _gunbai_free:
		sim += [GB_GRIP, GB_TIP, GB_SIDE]
	if _staff_free:
		sim += [ST_TIP, ST_BUTT]
	for i in sim:
		_v[i] = (_v[i] + acc[i] * H) * 0.999
		_x[i] += _v[i] * H
	var pin := 0.0
	if not _knocked and not _aim.is_empty():
		pin = PIN * smoothstep(0.0, 1.0, _staff_w)

	# constraints and contacts
	var near := false
	for h in hips:
		if (h as Vector3).distance_to(Vector3(_x[HIP_L].x, 0, _x[HIP_L].z)) < 2.4:
			near = true
	if near:
		_cache_wrestlers(fr, t)
	var friction := FRICTION_DOWN if _knocked else FRICTION_STAND
	for it in ITERATIONS:
		# hands on the levelled staff: held there, the arms (and body) follow
		if pin > 0.0:
			_x[HAND_R] += ((_aim["rear"] as Vector3) - _x[HAND_R]) * pin
			_x[HAND_L] += ((_aim["front"] as Vector3) - _x[HAND_L]) * pin
		for l in _links:
			if l.size() == 3:
				_solve_link(l[0], l[1], l[2])
			else:
				var len := _x[l[0]].distance_to(_x[l[1]])
				if len < l[2] or len > l[3]:
					_solve_link(l[0], l[1], clampf(len, l[2], l[3]))
		if _staff_free:
			_solve_link(ST_TIP, ST_BUTT, STAFF_LEN)
		if _gunbai_free:
			_solve_link(GB_GRIP, GB_TIP, GUNBAI_LEN)
			_solve_link(GB_GRIP, GB_SIDE, Vector2(GUNBAI_LEN * 0.6, 0.15).length())
			_solve_link(GB_TIP, GB_SIDE, Vector2(GUNBAI_LEN * 0.4, 0.15).length())
		if near and (it == 0 or it == ITERATIONS - 1):
			_collide_wrestlers(it == 0)
		if _knocked and it % 2 == 1:
			_collide_self()
		for i in sim:
			_collide_ground(i, friction if i < N_BODY else 0.6)
	for i in sim:
		_v[i] = (_x[i] - _prev[i]) / H
	if not _gunbai_free:
		_place_gunbai(pose)
		for i in [GB_GRIP, GB_TIP, GB_SIDE]:
			_v[i] = (_x[i] - _prev[i]) / H
	if not _staff_free:
		_place_staff()
		for i in [ST_TIP, ST_BUTT]:
			_v[i] = (_x[i] - _prev[i]) / H
	if _knocked:
		_fling_sweat(t)
	_update_look(t, fr)
	_sim_t = t


func _solve_link(a: int, b: int, rest: float) -> void:
	var d := _x[b] - _x[a]
	var len := d.length()
	if len < 1e-6:
		return
	var w := _inv[a] + _inv[b]
	var c := (len - rest) / (len * w)
	_x[a] += d * (c * _inv[a])
	_x[b] -= d * (c * _inv[b])


static func _ground(x: float, z: float) -> float:
	var m := maxf(absf(x), absf(z))
	if m <= CLAY_TOP:
		return 0.0
	return -CLAY_DEPTH * clampf((m - CLAY_TOP) / (CLAY_BASE - CLAY_TOP), 0.0, 1.0)


## The clay (and its slopes) and the ring of bales, with some friction; on a
## flat-floor replay just the floor.
func _collide_ground(i: int, friction: float) -> void:
	var r: float = RADIUS[i]
	var p := _x[i]
	var g := (0.0 if _flat else _ground(p.x, p.z)) + r
	if p.y < g:
		p.y = g
		p.x = lerpf(p.x, _prev[i].x, friction)
		p.z = lerpf(p.z, _prev[i].z, friction)
	var flat := Vector2(p.x, p.z)
	var dist := flat.length()
	if dist > 1e-4 and not _flat:
		var c := flat / dist * (_ring + BALE)
		var off := p - Vector3(c.x, 0.0, c.y)
		var ol := off.length()
		if ol < r + BALE and ol > 1e-6:
			p += off / ol * (r + BALE - ol)
	_x[i] = p


## Wrestler parts push the gyoji's parts (and the dropped gunbai) out of them.
## A fast or lasting push knocks the gyoji over.
func _collide_self() -> void:
	for pair in _self_pairs:
		var a: Array = pair[0]
		var b: Array = pair[1]
		if not (_is_free(a[0]) and _is_free(b[0])):
			continue
		var i: int = a[0]
		var j: int = a[1]
		var k: int = b[0]
		var l: int = b[1]
		var cp := Geometry3D.get_closest_points_between_segments(_x[i], _x[j], _x[k], _x[l])
		var d := cp[0] - cp[1]
		var dist := d.length()
		var reach: float = float(a[2]) + float(b[2])
		if dist >= reach:
			continue
		var n := d / dist if dist > 1e-6 else Vector3.UP
		var u := _along(i, j, cp[0])
		var v := _along(k, l, cp[1])
		# each end moves by its share of the contact point and its lightness
		var wi := _inv[i] * (1.0 - u)
		var wj := _inv[j] * u if j != i else 0.0
		var wk := _inv[k] * (1.0 - v)
		var wl := _inv[l] * v if l != k else 0.0
		var denom := wi * (1.0 - u) + wj * u + wk * (1.0 - v) + wl * v
		if denom < 1e-9:
			continue
		var lam := (reach - dist) / denom
		_x[i] += n * (lam * wi)
		if j != i:
			_x[j] += n * (lam * wj)
		_x[k] -= n * (lam * wk)
		if l != k:
			_x[l] -= n * (lam * wl)


## Whether point i is simulated: the body always, the gunbai / staff once dropped.
func _is_free(i: int) -> bool:
	if i < N_BODY:
		return true
	return _staff_free if i >= ST_TIP else _gunbai_free


## Where along segment i -> j a point lies, 0 .. 1 (0 for a sphere).
func _along(i: int, j: int, p: Vector3) -> float:
	var seg := _x[j] - _x[i]
	if i == j or seg.length_squared() < 1e-9:
		return 0.0
	return clampf((p - _x[i]).dot(seg) / seg.length_squared(), 0.0, 1.0)


func _collide_wrestlers(first: bool) -> void:
	var colliders: Array = LIMBS + TORSO_COLLIDERS
	if _gunbai_free:
		colliders = colliders + [[GB_GRIP, GB_TIP, 0.02]]
	if _staff_free:
		colliders = colliders + [[ST_TIP, ST_BUTT, STAFF_R]]
	var pushed := false
	for c in colliders:
		var i: int = c[0]
		var j: int = c[1]
		var r: float = c[2]
		for w in _wcache:
			var cp := Geometry3D.get_closest_points_between_segments(_x[i], _x[j], w[0], w[1])
			var d := cp[0] - cp[1]
			var dist := d.length()
			var reach: float = r + float(w[2])
			if dist >= reach:
				continue
			var n := d / dist if dist > 1e-6 else Vector3.UP
			var seg := _x[j] - _x[i]
			var u := 0.0 if seg.length_squared() < 1e-9 else clampf((cp[0] - _x[i]).dot(seg) / seg.length_squared(), 0.0, 1.0)
			var wi := _inv[i] * (1.0 - u)
			var wj := _inv[j] * u if j != i else 0.0
			var denom := wi * (1.0 - u) + wj * u
			if denom < 1e-9:
				continue
			var lam := (reach - dist) / denom
			_x[i] += n * (lam * wi)
			if j != i:
				_x[j] += n * (lam * wj)
			if first and i < N_BODY:
				pushed = true
				if not _knocked:
					_contact = _hit_at(i, j, cp[0], n, r)
				if (w[3] as Vector3).dot(n) > KNOCK_SPEED:
					_knock(_contact)
	if first:
		_push_time = _push_time + H if pushed else 0.0
		if _push_time > KNOCK_PUSH:
			_knock(_contact)


func _knock(hit := {}) -> void:
	if _knocked:
		return
	_knocked = true
	_knock_t = _sim_t
	_hit = hit if not hit.is_empty() else _hit_at(CHEST, CHEST, _torso_frame(_x) * Vector3(0, 0.25, 0.04), _facing, 0.12)
	if _staff_mode:
		_staff_free = true      # the staff drops (and its arrow comes back)
		_staff_w = 0.0
	else:
		_gunbai_free = true


## The held gunbai follows the hand, turned with the torso from the pose's
## tip / face directions.
func _place_gunbai(pose: Dictionary) -> void:
	# pose directions are in the root frame; through the pose's torso frame
	# into the body's actual one (= the root's turn when the pose is reached)
	var rot := _torso_frame(_x).basis * _torso_frame(pose["p"]).basis.inverse()
	var tip: Vector3 = (rot * (pose["tip"] as Vector3)).normalized()
	var normal: Vector3 = rot * (pose["normal"] as Vector3)
	var side := tip.cross(normal).normalized()
	var grip := _x[HAND_R]
	_x[GB_GRIP] = grip
	_x[GB_TIP] = grip + tip * GUNBAI_LEN
	_x[GB_SIDE] = grip + tip * GUNBAI_LEN * 0.6 + side * 0.15


# ------------------------------------------------------------------ looking

## Where body k is from the gyoji's head, as (yaw, pitch down) off the torso.
func _look_angles(k: int, fr: Array) -> Vector2:
	var frame := _torso_frame(_x)
	var d := frame.basis.inverse() * (_body_xf(k, fr[0], fr[1], fr[2]).origin - _x[HEAD])
	return Vector2(atan2(d.x, d.z), atan2(-d.y, Vector2(d.x, d.z).length()))


func _lookable(a: Vector2) -> bool:
	return absf(a.x) <= deg_to_rad(LOOK_YAW) and a.y <= deg_to_rad(LOOK_DOWN) and a.y >= -deg_to_rad(LOOK_UP)


## The head's look: a wrestler's head, chest or pelvis, swapped every
## LOOK_HOLD (to another if there is one) or as soon as it gets past the
## head's turn (LOOK_YAW / DOWN / UP); straight ahead with nothing in view
## (looking round again every LOOK_RETRY) or while knocked over. The head turns
## toward it smoothly.
func _update_look(t: float, fr: Array) -> void:
	_look_prev = _look
	var goal := Vector2.ZERO
	if _knocked:
		_look_target = -1
	else:
		var cur := _look_angles(_look_target, fr) if _look_target >= 0 else Vector2.ZERO
		if t >= _look_next or (_look_target >= 0 and not _lookable(cur)):
			var options: Array = []
			for k in _look_bodies:
				if k != _look_target and _lookable(_look_angles(k, fr)):
					options.append(k)
			if options.is_empty() and _look_target >= 0 and _lookable(cur):
				options.append(_look_target)
			if options.is_empty():
				_look_target = -1
				_look_next = t + LOOK_RETRY
			else:
				_look_target = options[_look_rng.randi_range(0, options.size() - 1)]
				_look_next = t + _look_rng.randf_range(LOOK_HOLD.x, LOOK_HOLD.y)
				cur = _look_angles(_look_target, fr)
		if _look_target >= 0:
			goal = cur
	var step := (goal - _look) * (1.0 - exp(-LOOK_RATE * H))
	_look += step.limit_length(LOOK_SPEED * H)


# ------------------------------------------------------------------ staff mode

## Where the first gyoji starts in staff mode, as (angle, radius) round the
## orbit point: the first push's spot if it can be held, else the back of the
## ring (away from the camera) at STAFF_ORBIT.
func _staff_start(fr: Array) -> Vector2:
	var c := _pelvis_at(_wrestlers[_center_w], fr)
	if not _pushes.is_empty():
		var first := _push_place(_pushes[0], 0.0, fr)
		if first["ok"]:
			var to: Vector3 = first["spot"] - c
			return Vector2(atan2(to.z, to.x), clampf(to.length(), STAFF_ORBIT_MIN, STAFF_ORBIT_MAX))
	return Vector2(atan2(_back.z, _back.x), STAFF_ORBIT)


## Shares the pushes out between the gyoji (both work this out the same way):
## each goes to whichever is nearer its spot (round the orbit point, as the
## push starts), counting each gyoji as where their last holdable push had
## them stand. Pushes that can't be held go to the nearer one too, for its
## arrow. With one gyoji, it has them all.
func _assign_pushes() -> void:
	for p in _pushes:
		p["owner"] = 0
	if not _staff_mode or _gyoji_count() < 2:
		return
	var a0 := _staff_start(_frame_at(0.0)).x
	var at := [a0, a0 + PI]
	for p in _pushes:
		var fr := _frame_at(p["t0"])
		var place := _push_place(p, p["t0"], fr)
		var to: Vector3 = place["spot"] - _pelvis_at(_wrestlers[_center_w], fr)
		var a := atan2(to.z, to.x)
		var k := 0 if absf(wrapf(a - at[0], -PI, PI)) <= absf(wrapf(a - at[1], -PI, PI)) else 1
		p["owner"] = k
		if place["ok"]:
			at[k] = a


## The push to plan for at time t (this gyoji's own one that is on, or the
## next once the last is RELEASE over) and where the staff goes for it, or {}
## (see _push_place).
func _staff_aim(t: float, fr: Array) -> Dictionary:
	for p in _pushes:
		if p["owner"] == which and t < float(p["t1"]) + RELEASE:
			return _push_place(p, t, fr)
	return {}


## Where the staff goes for push p at time t:
##   t0, t1     the push's span
##   tip, butt  the levelled staff: tip at the arrow's tip, along the push but
##              tilted (about the tip) as little as will bring both grips
##              between STAFF_LOW and STAFF_HIGH, at most STAFF_TILT; pulled
##              back RETRACT except while jabbed home (see the header)
##   rear, front  where the right / left hand hold it
##   spot, fwd  where the gyoji's root should be to hold it, facing fwd (flat)
##   ok         holdable: the tilt was enough, and the spot is inside the bales
##   level      time to have it levelled (READY_LEAD before to RELEASE_AIM after)
func _push_place(p: Dictionary, t: float, fr: Array) -> Dictionary:
	var t0: float = p["t0"]
	var t1: float = p["t1"]
	var push: Vector3 = p["dir"]
	var back := RETRACT
	if t >= t0 - THRUST and t <= t1:
		back = RETRACT * (1.0 - smoothstep(t0 - THRUST, t0, t))
	elif t > t1:
		back = RETRACT * smoothstep(t1, t1 + 2.0 * THRUST, t)
	var contact := _body_xf(p["body"], fr[0], fr[1], fr[2]) * (p["at"] as Vector3) - push * EventIcons.PUSH_GAP
	var fwd := Vector3(push.x, 0, push.z)
	var dir := push
	var ok := fwd.length() > 0.1
	# grips half way through the jab (the spot is set for them, so the jab is in the arms)
	var g_rear := RETRACT * 0.5 + STAFF_LEN - STAFF_GRIP_END
	if ok:
		fwd = fwd.normalized()
		# the staff's rise dir.y allowed by both grips (height = contact.y - g * dir.y)
		var lo := -sin(deg_to_rad(STAFF_TILT))
		var hi := -lo
		for g in [g_rear, g_rear - STAFF_HAND_GAP]:
			lo = maxf(lo, (contact.y - STAFF_HIGH + STAFF_MARGIN) / g)
			hi = minf(hi, (contact.y - STAFF_LOW - STAFF_MARGIN) / g)
		if lo <= hi:
			var dy := clampf(push.y, lo, hi)
			dir = fwd * sqrt(1.0 - dy * dy) + Vector3.UP * dy
		else:
			ok = false
	else:
		fwd = Vector3.FORWARD
	var tip := contact - dir * back
	var rear := tip - dir * (STAFF_LEN - STAFF_GRIP_END)
	var g := contact - dir * g_rear
	var left := Vector3.UP.cross(fwd)
	var spot := Vector3(g.x, 0, g.z) + left * STAFF_SIDE - fwd * STAFF_FWD
	return {"t0": t0, "t1": t1, "tip": tip, "butt": tip - dir * STAFF_LEN, "rear": rear,
		"front": rear + dir * STAFF_HAND_GAP, "spot": spot, "fwd": fwd,
		"level": t >= t0 - READY_LEAD and t < t1 + RELEASE_AIM,
		"ok": ok and _inside(spot).distance_to(spot) < 0.05}


## Staff mode's "where to be": round the smoothed orbit point, heading for
## the next push's spot (changing the orbit's radius as needed), else staying
## put at STAFF_ORBIT. Both the orbit point and the spot are smoothed, and a
## gyoji holding the staff stays put in the world while the spot is within
## SPOT_SLACK, so the arms (pinned to the staff) take up the wrestler's sway. Sets _root_p, _aim and _staff_w; returns the facing.
func _staff_orbit(t: float, fr: Array) -> Vector3:
	_center = _center.lerp(_pelvis_at(_wrestlers[_center_w], fr), 1.0 - exp(-H / CENTER_TAU))
	_aim = _staff_aim(t, fr)
	var goal_a := _orbit_a
	var goal_r := STAFF_ORBIT
	var has_spot: bool = _aim.get("ok", false)
	if has_spot:
		# the spot smoothed, and while holding the staff left alone until it has
		# wandered SPOT_SLACK: the wrestler's sway is taken up by the arms
		if _aim["t0"] != _spot_t0:
			_spot_t0 = _aim["t0"]
			_spot = _aim["spot"]
		else:
			_spot = _spot.lerp(_aim["spot"], 1.0 - exp(-H / SPOT_TAU))
		var stand := _spot
		if _staff_w > 0.5 and _root_p.distance_to(_spot) < SPOT_SLACK:
			stand = _root_p
		var to: Vector3 = stand - _center
		goal_a = atan2(to.z, to.x)
		goal_r = clampf(to.length(), STAFF_ORBIT_MIN, STAFF_ORBIT_MAX)
	elif not _flat and (_center + _orbit_u(_orbit_a) * STAFF_ORBIT).length() > _orbit_r:
		goal_a = atan2(-_center.z, -_center.x)      # squeezed by the bales: round to the inside
	# round the circle (the short way: it never crosses the wrestler), on a
	# tighter one while far round ...
	var da := wrapf(goal_a - _orbit_a, -PI, PI)
	var arc := absf(da) * _rad
	if arc > STAFF_TRAVEL_ARC:
		goal_r = minf(goal_r, STAFF_TRAVEL)
	var want := signf(da) * minf(STAFF_SPEED, sqrt(2.0 * STAFF_ACCEL * arc)) / _rad
	if arc < 0.02:
		want = 0.0
	_orbit_v = move_toward(_orbit_v, want, STAFF_ACCEL / _rad * H)
	_orbit_a += _orbit_v * H
	# ... and in or out
	var dr := goal_r - _rad
	var want_r := signf(dr) * minf(RADIAL_SPEED, sqrt(2.0 * STAFF_ACCEL * absf(dr)))
	if absf(dr) < 0.01:
		want_r = 0.0
	_rad_v = move_toward(_rad_v, want_r, STAFF_ACCEL * H)
	_rad = clampf(_rad + _rad_v * H, STAFF_ORBIT_MIN, STAFF_ORBIT_MAX)
	_root_p = _inside(_center + _orbit_u(_orbit_a) * _rad)
	# level the staff once there; give up if left too far behind
	var engage := false
	if has_spot and _aim["level"]:
		var off := _root_p.distance_to(_spot)
		engage = off < (ENGAGE_OUT if _staff_w > 0.5 else ENGAGE_IN)
	_staff_w = move_toward(_staff_w, 1.0 if engage else 0.0, H / STAFF_BLEND)
	if has_spot and (_aim["level"] or _staff_w > 0.0):
		return _aim["fwd"]
	var d := _center - _root_p
	return d.normalized() if d.length() > 0.05 else _facing


## How far toward the low poses to reach a levelled staff's lower grip.
func _staff_crouch() -> float:
	if _aim.is_empty() or _staff_w <= 0.0:
		return 0.0
	var low := minf((_aim["rear"] as Vector3).y, (_aim["front"] as Vector3).y)
	return smoothstep(0.0, 1.0, _staff_w) * clampf(inverse_lerp(STAFF_CROUCH.x, STAFF_CROUCH.y, low), 0.0, 1.0)


## The (maybe crouched) walking / standing pose with the hands reaching (by
## IK) for the staff's grips as it is levelled.
func _staff_pose(pose: Dictionary) -> Dictionary:
	var w := smoothstep(0.0, 1.0, _staff_w)
	if w <= 0.0 or _aim.is_empty():
		return pose
	var inv := _root_xf().affine_inverse()
	var rear: Vector3 = inv * (_aim["rear"] as Vector3)
	var front: Vector3 = inv * (_aim["front"] as Vector3)
	var p: PackedVector3Array = (pose["p"] as PackedVector3Array).duplicate()
	for arm in [[SH_R, ELB_R, HAND_R, rear, Vector3(-1, -0.6, -0.3)], [SH_L, ELB_L, HAND_L, front, Vector3(1, -0.6, -0.3)]]:
		var hand: Vector3 = p[arm[2]].lerp(arm[3], w)
		var ik := _two_bone(p[arm[0]], hand, _rest[Vector2i(arm[0], arm[1])], _rest[Vector2i(arm[1], arm[2])], arm[4])
		p[arm[1]] = ik[0]
		p[arm[2]] = ik[1]
	return {"p": p, "tip": pose["tip"], "normal": pose["normal"]}


## A blow on collider i -> j (radius r) at `at` on its axis (or, for i == j,
## anywhere: the torso's middle for a shove), pushed along `push` (into the
## gyoji), as a _hit: kept relative to the part, so a hand
## reaching for it follows the part as it moves. The side is the part's (a
## limb, or a side of the torso), else which side of the spine it landed.
func _hit_at(i: int, j: int, at: Vector3, push: Vector3, r: float) -> Dictionary:
	var seg := _x[j] - _x[i]
	var u := 0.0 if i == j or seg.length_squared() < 1e-9 else clampf((at - _x[i]).dot(seg) / seg.length_squared(), 0.0, 1.0)
	var tf := _torso_frame(_x)
	var off := tf.basis.inverse() * (at - push.normalized() * (r + RADIUS[HAND_L] * 0.8) - _x[i].lerp(_x[j], u))
	var left := [HIP_L, SH_L, ELB_L, HAND_L, KNEE_L, ANKLE_L, TOE_L]
	var right := [HIP_R, SH_R, ELB_R, HAND_R, KNEE_R, ANKLE_R, TOE_R]
	var side := 0
	if i in left and j in left:
		side = 1
	elif i in right and j in right:
		side = -1
	else:
		side = 1 if (tf.affine_inverse() * (at - push.normalized() * r)).x >= 0.0 else -1
	# the other side's hand clutches, but the back is reached round the flank by the same side's
	var back: bool = i in TORSO and j in TORSO and (tf.affine_inverse() * (at - push.normalized() * r)).z < CLUTCH_BACK.x
	return {"i": i, "j": j, "u": u, "off": off, "side": side, "hand": side if back else -side}


## The knocked-over pose (see "hurt" in the header): `base` (flail 1 / 2,
## for the legs) with the arms and a hit leg set, and the other side's hand
## reaching by IK for where the blow landed.
func _hurt_pose(base: Dictionary) -> Dictionary:
	var p: PackedVector3Array = (base["p"] as PackedVector3Array).duplicate()
	var side: int = _hit["side"]
	var hand: int = _hit["hand"]
	var hi: int = _hit["i"]
	var hj: int = _hit["j"]
	# the free arm: drawn in if it was hit, else braced; a hit leg drawn up
	var arm := [ELB_L, HAND_L] if hand < 0 else [ELB_R, HAND_R]
	var leg := [KNEE_L, ANKLE_L, TOE_L] if side > 0 else [KNEE_R, ANKLE_R, TOE_R]
	var sets: Array = [["cradle" if (hi in arm or hj in arm) else "brace", -hand]]
	if hi in leg or hj in leg:
		sets.append(["curl", side])
	for k in sets:
		var part: Dictionary = _hurt[k[0]]
		for i in part:
			if k[1] > 0:
				p[i] = part[i]
			else:
				p[MIRROR[i]] = _mirror(part[i])
	# the spot, from the struck part as it is now, into the pose's frame
	var tf := _torso_frame(_x)
	var at := _x[hi].lerp(_x[hj], float(_hit["u"])) + tf.basis * (_hit["off"] as Vector3)
	if hi in TORSO and hj in TORSO:
		# no reaching through the body for the back: the hand goes round to the flank
		var l := tf.affine_inverse() * at
		if hand == side and l.z < CLUTCH_BACK.x:
			l = Vector3(side * maxf(absf(l.x), CLUTCH_BACK.y), l.y, maxf(l.z, CLUTCH_BACK.z))
			at = tf * l
	var goal := (tf * _torso_frame(p).affine_inverse()).affine_inverse() * at
	var c := [SH_R, ELB_R, HAND_R] if hand < 0 else [SH_L, ELB_L, HAND_L]
	var pole := CLUTCH_POLE if hand < 0 else _mirror(CLUTCH_POLE)
	var ik := _two_bone(p[c[0]], goal, _rest[Vector2i(c[0], c[1])], _rest[Vector2i(c[1], c[2])], pole)
	p[c[1]] = ik[0]
	p[c[2]] = ik[1]
	return {"p": p, "tip": base["tip"], "normal": base["normal"]}


## Two-bone IK from `root` toward `goal` (moved in if out of reach), the joint
## bent toward `pole`: [joint, end].
static func _two_bone(root: Vector3, goal: Vector3, l1: float, l2: float, pole: Vector3) -> Array:
	var d := goal - root
	var reach := clampf(d.length(), absf(l1 - l2) + 0.01, l1 + l2 - 0.001)
	var dir := d.normalized() if d.length() > 1e-5 else Vector3.DOWN
	var end := root + dir * reach
	var along := (l1 * l1 - l2 * l2 + reach * reach) / (2.0 * reach)
	var side := pole - dir * pole.dot(dir)
	if side.length() < 1e-4:
		side = Vector3.DOWN - dir * dir.y
	return [root + dir * along + side.normalized() * sqrt(maxf(l1 * l1 - along * along, 0.0)), end]


## The held staff: upright in the right hand (turned with the torso, like the
## gunbai), blended toward the levelled one as _staff_w goes to 1.
func _place_staff() -> void:
	var rot := _torso_frame(_x).basis * _torso_frame(_poses["start"]["p"]).basis.inverse()
	var axis := (rot * STAFF_CARRY_AXIS).normalized()
	var butt := _x[HAND_R] - axis * STAFF_CARRY_GRIP
	var tip := butt + axis * STAFF_LEN
	var w := smoothstep(0.0, 1.0, _staff_w)
	if w > 0.0 and not _aim.is_empty():
		butt = butt.lerp(_aim["butt"], w)
		tip = tip.lerp(_aim["tip"], w)
		var mid := (butt + tip) * 0.5
		var d := (tip - butt).normalized()
		butt = mid - d * STAFF_LEN * 0.5
		tip = mid + d * STAFF_LEN * 0.5
	_x[ST_TIP] = tip
	_x[ST_BUTT] = butt


# ------------------------------------------------------------------ drawing

## How much fight a knocked-over gyoji has left: 1 when knocked, 0 after FLAIL_FADE.
func _flail_strength(t: float) -> float:
	return 1.0 - smoothstep(0.0, FLAIL_FADE, t - _knock_t)


## Sweat flies off the head while flailing, less and less as they tire. Each
## droplet starts on the head's surface and flies ballistically; spawned on
## the simulation clock (seeded), so scrubbing shows the same droplets.
func _fling_sweat(t: float) -> void:
	_sweat_acc += SWEAT_RATE * _flail_strength(t) * H
	while _sweat_acc >= 1.0:
		_sweat_acc -= 1.0
		var a := _sweat_rng.randf_range(0.0, TAU)
		var out := Vector3(cos(a), 0.0, sin(a))
		var vel := out * _sweat_rng.randf_range(SWEAT_SPEED.x, SWEAT_SPEED.y) 			+ Vector3.UP * _sweat_rng.randf_range(SWEAT_UP.x, SWEAT_UP.y) + _v[HEAD]
		_sweat.append([t, _x[HEAD] + (out + Vector3.UP * 0.5).normalized() * RADIUS[HEAD], vel])
	while not _sweat.is_empty() and t - float(_sweat[0][0]) > SWEAT_LIFE + H:
		_sweat.pop_front()


func _draw_sweat(t: float) -> void:
	var k := 0
	for d in _sweat:
		var age := t - float(d[0])
		if age < 0.0 or age > SWEAT_LIFE or k >= _sweat_mi.size():
			continue
		var mi: MeshInstance3D = _sweat_mi[k]
		mi.global_position = (d[1] as Vector3) + (d[2] as Vector3) * age + GRAVITY * (0.5 * age * age)
		mi.set_instance_shader_parameter("fade", 1.0 - smoothstep(0.6, 1.0, age / SWEAT_LIFE))
		mi.visible = true
		k += 1
	for i in range(k, _sweat_mi.size()):
		(_sweat_mi[i] as MeshInstance3D).visible = false


func _draw(alpha: float) -> void:
	var p := PackedVector3Array()
	p.resize(N_ALL)
	for i in N_ALL:
		p[i] = _prev[i].lerp(_x[i], alpha)
	for k in LIMBS.size():
		var l: Array = LIMBS[k]
		_place_along(_limb_mi[k], p[l[0]], p[l[1]], Vector3.UP)
	var frame := _torso_frame(p)
	for k in FEET.size():
		var up := frame.basis.y if _knocked else Vector3.UP
		var mi: MeshInstance3D = _foot_mi[k]
		mi.global_transform = _foot_frame(p[FEET[k][0]], p[FEET[k][1]], up) * _foot_local[k]
	_hand_mi[0].global_position = p[HAND_L]
	_hand_mi[1].global_position = p[HAND_R]
	var look := _look_prev.lerp(_look, alpha)
	_head_mi.global_transform = Transform3D(frame.basis * Basis(Vector3.UP, look.x) * Basis(Vector3.RIGHT, look.y), p[HEAD])
	var left := frame.basis.x
	var hips := (p[HIP_L] + p[HIP_R]) * 0.5
	var chest := (p[SH_L] + p[SH_R]) * 0.5 - frame.basis.y * 0.06
	var belly := hips.lerp(chest, 0.5).lerp(p[CHEST], 0.35)
	for k in 4:
		var at: Vector3 = [hips, hips.lerp(belly, 0.5), belly, chest][k]
		(_torso_mi[k] as MeshInstance3D).global_transform = Transform3D(_basis_along(left, frame.basis.z), at)
	# the gunbai card: Y along the tip, Z out of its face
	var tip := (p[GB_TIP] - p[GB_GRIP]).normalized()
	var x := p[GB_SIDE] - p[GB_GRIP] - tip * (p[GB_SIDE] - p[GB_GRIP]).dot(tip)
	x = x.normalized()
	var normal := x.cross(tip)
	_gunbai_mi.global_transform = Transform3D(Basis(x, tip, normal), p[GB_GRIP] + tip * GUNBAI_GRIP * GUNBAI_SIZE)
	var tint := _winner_tint if _point in ["l", "r"] else GUNBAI_TINT
	_gunbai_mi.set_instance_shader_parameter("tint", tint)
	_place_along(_staff_mi, p[ST_BUTT], p[ST_TIP], Vector3.UP)
	for c in get_children():
		(c as Node3D).visible = true
	_gunbai_mi.visible = not _staff_mode
	_staff_mi.visible = _staff_mode


## The ankle-toe bone's frame: at the ankle, Z toward the toe, Y as near `up` as it goes.
static func _foot_frame(a: Vector3, b: Vector3, up: Vector3) -> Transform3D:
	var fwd := (b - a).normalized()
	var side := up.cross(fwd).normalized()
	return Transform3D(Basis(side, fwd.cross(side).normalized(), fwd), a)


## A capsule (or anything along its Y) from a to b.
func _place_along(mi: MeshInstance3D, a: Vector3, b: Vector3, hint: Vector3) -> void:
	var d := b - a
	if d.length() < 1e-5:
		return
	mi.global_transform = Transform3D(_basis_along(d.normalized(), hint), (a + b) * 0.5)


static func _basis_along(y: Vector3, hint: Vector3) -> Basis:
	var x := hint.cross(y)
	if x.length() < 1e-3:
		x = Vector3.RIGHT.cross(y)
	x = x.normalized()
	return Basis(x, y, x.cross(y))


## Which point: the side the winner started on, as the gyoji stands now; or
## down toward the middle with one wrestler or no winner.
func _point_side() -> String:
	if _winner == "":
		return "down"
	for w in _wrestlers:
		if w["prefix"] == _winner:
			var root := _root_xf()
			return "l" if ((w["start"] as Vector3) - root.origin).dot(root.basis.x) >= 0.0 else "r"
	return "down"
