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
##   hurt          knocked over: both hands clutch where the knocking blow
##                 landed, side by side (IK, following the struck part; a blow
##                 on the back is clutched round the flank), only the other
##                 hand if an arm was hit; the rest is drawn slowly and weakly
##                 toward a fetal pose (point_body.gd CURL), for as long as
##                 they lie there
##
## Active ragdoll (point_body.gd, shared with falling spectators, crowd.gd):
## the body is point masses held at fixed distances (a rigid
## torso + head, and limb chains), and the pose is only a target each point is
## pulled toward with a spring capped at a maximum acceleration, so it lags,
## overshoots and can fail to get there. Standing, the targets are in the
## world (the legs "push off the clay"). Once a wrestler hits the gyoji hard
## enough they are knocked off their track: the targets become relative to the
## torso, with every pull paid for by an equal and opposite push on the torso,
## so a curling gyoji only works against the clay instead of flying, and
## the gunbai drops as a thin free body of its own. While down, the gyoji's
## parts also collide with each other (and the gunbai), all but neighbours,
## and sweat flies off their head, slowing to nothing as the shock fades.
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
## otherwise be out of reach. Held at its butt the staff puts them ~2.1 m back
## from the contact, past the bales for a pair near the middle of the ring (the
## carry rung's jolts nearly all fell back to the arrow), so where that won't do
## they choke up on it (the butt sticking out behind, grips down to
## STAFF_GRIP_MIN from the contact), then poke off the push's line (up to
## STAFF_YAW round the contact, with the side of the push still on the spot),
## then stand out past the bales; the staff kept off the other wrestler, the
## gyoji off both (_push_place, _HOLDS). `--staff-log` prints per push how
## much of it the staff was home, the hold picked and why not. A second gyoji (which = 1, main.tscn's Gyoji2)
## joins in, starting opposite the first; each push goes to whichever can get
## to its spot at the slower pace (_assign_pushes), so one can get ready while
## the other pushes, and one no gyoji could reach by its start at REACH_SPEED is
## left to its arrow rather than sprinted after. They go round at the pace that
## gets them there in time (_pace, PACE_*), not flat out. A kept hold that fails
## for under HOLD_GRACE is held through, and once a push is over a hold that
## fails is let go for good, so the staff doesn't flick between levelled and
## carried. They don't avoid each other. They level the staff READY_LEAD before it, jab it home as the push starts,
## hold it there while it lasts (both hands on it, arms reaching by IK, the
## body crouching for a low staff), then pull back and return to carrying.
## While the staff is home the push's arrow is hidden. The arrow shows instead
## whenever the staff can't do it: even tilted, a grip would be below
## STAFF_LOW or above STAFF_HIGH, the spot is outside the bales, the gyoji hasn't got there
## yet, they are knocked over (dropping the staff as a free body, like the
## gunbai), or they are hidden (G). The walk cycle runs off how fast the
## gyoji's root actually moves, so it walks whenever the orbit point moves.
##
## The simulation runs on the replay clock at a fixed step and is recorded
## (sim_recording.gd) ahead of the playhead, so pause, speed, stepping,
## scrubbing and --shot just look it up; a shove (P) or another crowd (its
## still spectators are colliders once the gyoji is out by them) re-records.

const Style = preload("res://style.gd")
const PointBody = preload("res://point_body.gd")
const ReplayGeoms = preload("res://replay_geoms.gd")
const SimRecording = preload("res://sim_recording.gd")

## 0 for the gyoji; 1 for a second one (main.tscn's Gyoji2), who only comes
## out in staff mode, starting opposite the first, to share the pushes.
@export var which := 0
const Face = preload("res://face.gd")
const EventIcons = preload("res://event_icons.gd")
const GyojiDress = preload("res://gyoji_dress.gd")
const DohyoShape = preload("res://dohyo_shape.gd")

const H := PointBody.H
const ITERATIONS := PointBody.ITERATIONS
const GRAVITY := PointBody.GRAVITY
const MAX_STEPS := 2400                # per rendered frame, when catching up
const AHEAD := 3000                    # us a frame spent recording ahead of the playhead
const END_HOLD := 1.5                  # s recorded past the last frame (the viewer holds it)
const CROWD_NEAR := 0.6                # m inside the mound's foot the gyoji's hips must be past to meet the crowd
const CROWD_REACH := 1.4               # m from the hips: the crowd's colliders taken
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
const SHOCK_FADE := PointBody.SHOCK_FADE
const SWEAT_RATE := 16.0               # droplets/s flung off the head when just knocked over, fading with the shock (SHOCK_FADE)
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
const STAFF_GRIP_MIN := 1.0            # m: choked up, the rear grip comes no nearer the contact than this ...
const STAFF_CHOKE_STEP := 0.15         # ... in these steps
const STAFF_YAW := 50.0                # degrees the poke may turn off the push's line, round the contact ...
const STAFF_YAW_STEPS := 5             # ... in this many steps each way
const STAFF_CHOKE_COST := 0.5          # a choke step costs this many yaw steps (choking up is tried first)
const STAFF_CLEAR := 0.04              # m the shaft keeps off the other wrestler's capsules (the pushed one's own it may lie on)
const STAFF_BODY_CLEAR := 0.3          # m the gyoji's root column keeps off them
const RETRY_HOLD := 0.1                # s between looks for another hold while the kept one fails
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
const REACH_SPEED := 1.2               # m/s: a push no gyoji could get to by its start at this pace or less is left to its arrow
const PACE_LEAD := 0.3                 # s: going round for a push, aim to be there this long before it starts ...
const PACE_K := 1.3                    # ... at this much over the slowest pace that would do ...
const PACE_MIN := 0.6                  # ... and no slower than this (m/s)
const HOLD_GRACE := 0.25               # s a kept hold may fail before the gyoji gives up on it
const ENGAGE_IN := 0.3                 # m: the root this close to its spot levels the staff ...
const ENGAGE_OUT := 0.6                # ... and this far off gives up
const GRIP_FADE := 0.15                # m past the arm's length over which a hand lets go of its grip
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
const TORSO := PointBody.TORSO
const UPPER := PointBody.UPPER
const MIRROR := PointBody.MIRROR
# limb bones: [a, b, radius, skin?]; also the gyoji's colliders
const LIMBS := PointBody.LIMBS
const FEET := [[ANKLE_L, TOE_L], [ANKLE_R, TOE_R]]
const TORSO_COLLIDERS := PointBody.TORSO_COLLIDERS
const RADIUS := PointBody.RADIUS
# the extra points (gunbai, staff): their masses and radii
const EXTRA_MASS := [0.15, 0.1, 0.1, 0.6, 0.6]
const EXTRA_RADIUS := [0.015, 0.015, 0.015, STAFF_R, STAFF_R]
const FOOT_SIZE := Vector3(0.11, 0.06, 0.26)   # width, height, length
const HEEL := 0.065                    # m the foot reaches behind the ankle
const HAND_TUCK := 0.03                # m each forearm stops short of its hand point (announcer_figure.gd's): its rounded
                                       # end (nearly the hand's size) sits inside the hand, so its outline can't ring it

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
var _gunbai_mid := GUNBAI_TINT     # the fan's middle when not pointing: a named gyoji's own
var _dress := {}                   # GyojiDress.look of the replay's named gyoji (meta "gyoji", the `which`th of a list); {}: anonymous
var _wrestlers: Array = []             # {prefix, pelvis (body index), start (Vector3), geoms: [{body, a, b, r}]}

# poses: {p: PackedVector3Array (N_BODY, local), tip, normal}
var _poses := {}
var _foot_local: Array = []            # each foot's box in its ankle-toe frame

# state
var _sim_t := 0.0
var _play_t := 0.0                     # the playhead
var _rec := SimRecording.new(H)        # the simulation, recorded (_snap()): playing and scrubbing look it up
var _crowd_v := -1                     # the crowd's collider_version recorded against
var _ccaps: Array = []                 # the crowd's colliders near the gyoji this step
var _b: PointBody = PointBody.new(EXTRA_MASS, EXTRA_RADIUS)   # the body (point_body.gd)
var _orbit_a := 0.0
var _orbit_v := 0.0                    # rad/s
var _swap_to := NAN                    # angle of a spot switched to, or NAN
var _dir := 0                          # way round the circle, while moving
var _facing := Vector3.FORWARD
var _phase := 0.0
var _sweat: Array = []                 # [spawn time, position, velocity], every droplet flung while in shock (drawn by age)
var _sweat_acc := 0.0
var _sweat_rng := RandomNumberGenerator.new()
var _look_bodies: Array = []           # replay body indices that can be looked at
var _look_target := -1                 # one of them, or -1: straight ahead
var _look_next := 0.0                  # sim time to pick again
var _look_rng := RandomNumberGenerator.new()
var _look := Vector2.ZERO              # head (yaw, pitch down) off the torso, radians
var _sweat_mi: Array = []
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
var _staff_log := "--staff-log" in OS.get_cmdline_user_args()
var _slog := {}                        # --staff-log's tallies, by push t0
var _slog_done := false
var _staff_lim := 0.0                  # m from the ring centre the gyoji may stand (past the bales for a "wide" hold)
var _aim := {}                         # the push being planned for (see _staff_aim)
var _spot := Vector3.ZERO              # its spot, smoothed
var _spot_t0 := NAN                    # the push _spot is for ...
var _spot_hold := Vector3.INF          # ... and its hold (_HOLDS)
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
	_b.on_knock = _on_knock
	_build_poses()
	# the dropped gunbai and staff collide with everything
	_b.build_self_pairs([[GB_GRIP, GB_TIP, 0.02], [ST_TIP, ST_BUTT, STAFF_R]])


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
	_play_t = t
	var crowd := _crowd()
	var v: int = crowd.collider_version if crowd else -1
	if v != _crowd_v:
		_crowd_v = v
		_restart()
	_rec.run(_record_step, t, (_frames.size() - 1) * _dt + END_HOLD, AHEAD, MAX_STEPS)
	var pr := _rec.pair(t)
	_draw(pr[0], pr[1], pr[2])
	_draw_sweat(t)
	_face.update(t)
	_hide_staffed_arrow(host, pr[0])


## Start the recording again from the first state (new inputs: a replay, a shove, another crowd).
func _restart() -> void:
	_reset()
	_rec.clear()
	_rec.push(_snap())


func _record_step() -> void:
	_step()
	_rec.push(_snap())
	if _staff_log:
		_log_staff_step()


## --staff-log: once the recording reaches the end, a line per push this gyoji
## owns: the share of it the staff was home, the hold picked (yaw off the push's
## line, rear grip back from the contact, out past the bales), how the holds
## fare at its start, and why the staff wasn't home when it wasn't. Read only:
## it changes nothing the simulation does.
func _log_staff_step() -> void:
	var t := _sim_t
	for p in _pushes:
		if p["owner"] != which or t < float(p["t0"]) or t > float(p["t1"]):
			continue
		var k: float = p["t0"]
		if not _slog.has(k):
			_slog[k] = {"n": 0, "held": 0, "why": {}, "p": p}
		var e: Dictionary = _slog[k]
		e["n"] += 1
		if not _b.knocked and _staff_w >= 0.5 and not _aim.is_empty() and float(_aim["t0"]) == k:
			e["held"] += 1
			e["hold"] = p.get("hold")
		else:
			var pl := _place_held(p, t, _frame_at(t), p.get("hold", _holds()[0]))
			var why: String = pl["why"] if not pl["ok"] else ("knocked" if _b.knocked else "not there")
			e["why"][why] = int(e["why"].get(why, 0)) + 1
	if not _slog_done and t >= (_frames.size() - 1) * _dt:
		_slog_done = true
		for k in _slog:
			var e: Dictionary = _slog[k]
			var p: Dictionary = e["p"]
			var fares := {}
			for h in _holds():
				var r: String = _place_held(p, k, _frame_at(k), h)["why"]
				fares[r] = int(fares.get(r, 0)) + 1
			var h = e.get("hold")
			var hs := "-" if h == null else "yaw %d grip %.2f%s" % [roundi(rad_to_deg(h.x)), h.y, " wide" if h.z > 0.0 else ""]
			print("staff-log g%d t0=%.2f %.2f s home %d%% hold %s; holds at t0 %s; not home: %s" % [which, k,
				float(p["t1"]) - k, 100 * e["held"] / maxi(e["n"], 1), hs, str(fares), str(e["why"])])
		if which == 0:
			for p in _pushes:
				if p["owner"] == -1:
					var nd = p.get("need")
					print("staff-log t0=%.2f left to its arrow: %s" % [float(p["t0"]),
						"can't be held" if nd == null else "needs %.1f m/s to get there" % float(nd)])


## What drawing needs of the state after a step.
func _snap() -> Dictionary:
	var staffed := not _b.knocked and _staff_w >= 0.5 and not _aim.is_empty()
	return {"x": _b.x.duplicate(), "look": _look, "knocked": _b.knocked, "point": _point,
		"staffed": float(_aim["t0"]) if staffed else NAN}


## Its body as capsules at replay time t ([a, b, r], world: its parts' and
## feet's colliders), for things it pushes about (venues/parts/smoke_trails.gd);
## [] while it isn't out.
func capsules_at(t: float) -> Array:
	if not _ready_ok or not _active() or _rec.frames.is_empty():
		return []
	var pr := _rec.pair(t)
	if pr[0] == null:
		return []
	var xa: PackedVector3Array = pr[0]["x"]
	var xb: PackedVector3Array = pr[1]["x"]
	var out: Array = []
	for c in PointBody.COLLIDERS:
		out.append([xa[c[0]].lerp(xb[c[0]], pr[2]), xa[c[1]].lerp(xb[c[1]], pr[2]), float(c[2])])
	return out


## The crowd (crowd.gd) beside us, if any: its still spectators are colliders.
func _crowd() -> Node:
	for c in get_parent().get_children():
		if c.has_method("colliders_near"):
			return c
	return null


## While the staff is home on a push, hide that push's arrow but keep its
## force label (event_icons.gd shows the whole arrow node each frame, the
## viewer, our parent, updating its icons before we run; it never touches the
## node's parts, so every other push's are shown again here).
func _hide_staffed_arrow(host: Node, snap: Dictionary) -> void:
	if not _staff_mode:
		return
	var icons = host.get("icons")
	if icons == null or not "pushes" in icons:
		return
	var staffed := not is_nan(snap["staffed"]) and is_visible_in_tree()
	for p in icons.pushes:
		if _owner_of(float(p["t0"])) != which:
			continue            # the other gyoji's to show or hide
		var hide := staffed and absf(float(p["t0"]) - float(snap["staffed"])) < 1e-6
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
			_add_shove(_play_t)
			_restart()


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
	_b.ground = (func(_x: float, _z: float) -> float: return 0.0) if _flat else _ground
	_b.ring = 0.0 if _flat else _ring
	_b.bale = BALE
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
	_dress = {}
	var who := GyojiDress.of_meta(data.get("meta", {}), which)
	if not who.is_empty():
		_dress = GyojiDress.look(who)
	_build_body(data.get("looks", {}))
	_ready_ok = true
	_restart()


## A wrestler geom as a capsule in its body's frame: {body, a, b, r}. Spheres
## are zero-length; boxes (feet) become a capsule along their long axis.
func _geom_capsule(g: Dictionary) -> Dictionary:
	return ReplayGeoms.capsule(g)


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
	var skin: Color = _dress["skin"] if _dress.has("skin") else _skin(looks)
	var robe: Color = _dress["robe"] if _dress.has("robe") else Style.complement(skin)
	var start: PackedVector3Array = _poses["start"]["p"]
	for l in LIMBS:
		var mi := MeshInstance3D.new()
		var cap := CapsuleMesh.new()
		cap.radius = l[2]
		cap.height = start[l[0]].distance_to(start[l[1]]) + 2.0 * l[2] - (HAND_TUCK if l[1] in [HAND_L, HAND_R] else 0.0)
		cap.radial_segments = 24
		cap.rings = 8
		mi.mesh = cap
		Style.body_part(mi, robe)
		add_child(mi)
		_limb_mi.append(mi)
	for f in FEET:
		var mi := MeshInstance3D.new()
		mi.name = "foot_l" if _foot_mi.is_empty() else "foot_r"     # (names: the announcer's [arrow:] finds parts by them)
		mi.mesh = Style.rounded_box(FOOT_SIZE / 2.0, Style.FOOT_ROUND * FOOT_SIZE.y / 2.0)
		Style.body_part(mi, skin)
		add_child(mi)
		_foot_mi.append(mi)
	for i in 2:
		var mi := MeshInstance3D.new()
		mi.name = "hand_l" if i == 0 else "hand_r"
		var sp := SphereMesh.new()
		sp.radius = RADIUS[HAND_L]
		sp.height = 2.0 * sp.radius
		mi.mesh = sp
		Style.body_part(mi, skin)
		add_child(mi)
		_hand_mi.append(mi)
	_head_mi = MeshInstance3D.new()
	_head_mi.name = "head"
	var head := SphereMesh.new()
	head.radius = RADIUS[HEAD]
	head.height = 2.0 * head.radius
	_head_mi.mesh = head
	Style.body_part(_head_mi, skin)
	add_child(_head_mi)
	_build_face(skin)
	# the torso: three side-to-side capsules like the wrestlers', much thinner
	for spec in [[0.1, 0.3], [0.095, 0.27], [0.095, 0.28], [0.1, 0.36]]:
		var mi := MeshInstance3D.new()
		var cap := CapsuleMesh.new()
		cap.radius = spec[0]
		cap.height = spec[1]
		cap.radial_segments = 24
		cap.rings = 8
		mi.mesh = cap
		Style.body_part(mi, robe)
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
	_gunbai_mi.name = "gunbai"
	var quad := QuadMesh.new()
	quad.size = Vector2.ONE * GUNBAI_SIZE
	_gunbai_mi.mesh = quad
	_gunbai_mat = _gunbai_material()
	_gunbai_mi.material_override = _gunbai_mat
	_gunbai_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(_gunbai_mi)
	_staff_mi = MeshInstance3D.new()
	_staff_mi.name = "staff"
	_staff_mi.mesh = Style.round_cylinder(STAFF_R, STAFF_LEN, 0.0, 12)     # (its hull wraps the caps)
	Style.body_part(_staff_mi, EventIcons.PUSH_COLOR)
	add_child(_staff_mi)
	_gunbai_mid = _dress.get("gunbai", GUNBAI_TINT)
	_winner_tint = _gunbai_mid
	if _winner != "" and looks.has(_winner):
		_winner_tint = looks[_winner]["skin"]
	GyojiDress.gunbai_rim(_gunbai_mi, _dress)
	if not _dress.is_empty():
		GyojiDress.dress(_limb_mi, _torso_mi, _torso_heights(start), _dress)
	# one top-down gradient over the whole figure (look.gd), robe and pattern alike
	Look.figure(_limb_mi + _foot_mi + _hand_mi + [_head_mi] + _torso_mi)


## The torso capsules' heights in pose points `p` (as _set_parts places them), so
## their robe patterns line up across them.
func _torso_heights(p: PackedVector3Array) -> Array:
	var up := PointBody.torso_frame(p).basis.y
	var hips := (p[HIP_L] + p[HIP_R]) * 0.5
	var chest := (p[SH_L] + p[SH_R]) * 0.5 - up * 0.06
	var belly := hips.lerp(chest, 0.5).lerp(p[CHEST], 0.35)
	return [hips, hips.lerp(belly, 0.5), belly, chest].map(func(v): return (v - hips).dot(up))


## The gyoji's own eyes and mouth (assets/eyes|mouths/gyoji.png), blinking
## like the wrestlers'. While the bout is on the mouth opens for TALK_OPEN
## every TALK_GAP; at the end it shouts (o_shout) for SHOUT, then rests.
func _build_face(skin: Color) -> void:
	# face.gd's patch faces +x with the wearer's left at -z; the head's frame
	# has +x left and +z forward
	var pivot := Node3D.new()
	pivot.basis = Basis(Vector3(0, 0, 1), Vector3.UP, Vector3(-1, 0, 0))
	_head_mi.add_child(pivot)
	var duration := (_frames.size() - 1) * _dt
	var end := minf(_result_t, duration)
	_face = Face.new()
	pivot.add_child(_face)
	_face.setup({"eyes": _dress.get("eyes", "gyoji"), "mouth": _dress.get("mouth", "gyoji"), "name": "gyoji"}, _dt, duration + 30.0, Vector3.ZERO, RADIUS[HEAD])
	_face.tint(skin)
	var rng := RandomNumberGenerator.new()
	rng.seed = hash("gyoji") + _frames.size() + 97 * which
	var spans: Array = []
	var t := rng.randf_range(0.2, TALK_GAP.x)
	while t + TALK_OPEN < end:
		spans.append([t, t + TALK_OPEN, "open"])
		t += rng.randf_range(TALK_GAP.x, TALK_GAP.y)
	spans.append([end, end + SHOUT, "o_shout"])
	_face.mouth_spans = spans


## The gunbai art as a two-sided flat card in the world (GyojiDress.gunbai_material).
func _gunbai_material() -> ShaderMaterial:
	return GyojiDress.gunbai_material(GUNBAI_SIZE, GUNBAI_GRIP)


# ------------------------------------------------------------------ poses

## The gyoji's poses, from the body's start pose (point_body.gd builds the
## links and the fetal pose from it too).
func _build_poses() -> void:
	var s: PackedVector3Array = _b.start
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
	_poses["move1"] = {"p": _b.variant(s, -0.035, 0.03, right_fwd, 0.05), "tip": Vector3.BACK, "normal": Vector3.DOWN}
	_poses["move2"] = {"p": _b.variant(s, 0.035, -0.02, right_fwd, -0.04), "tip": Vector3.BACK, "normal": Vector3.DOWN}
	_poses["point_l"] = {"p": _b.variant(s, 0.04, -0.03, {ELB_R: Vector3(0.0, 1.30, 0.42), HAND_R: Vector3(0.40, 1.32, 0.52)}),
		"tip": Vector3(1, 0, 0), "normal": Vector3.DOWN}
	_poses["point_r"] = {"p": _b.variant(s, 0.04, -0.03, {ELB_R: Vector3(-0.52, 1.30, 0.18), HAND_R: Vector3(-0.82, 1.32, 0.24)}),
		"tip": Vector3(-1, 0, 0), "normal": Vector3.DOWN}
	_poses["point_down"] = {"p": _b.variant(s, 0.0, 0.0, {ELB_R: Vector3(-0.16, 1.05, 0.42), HAND_R: Vector3(-0.10, 0.86, 0.66)}),
		"tip": Vector3(0, -0.5, 0.866), "normal": Vector3(0, -0.866, -0.5)}
	# the low ones: each with the hips well down, knees forward, feet wider
	# and the upper body leaning forward
	for k in ["start", "move1", "move2"]:
		var src: Dictionary = _poses[k]
		_poses[k + "_low"] = {"p": _lowered(src["p"]), "tip": src["tip"], "normal": src["normal"]}


## A pose crouched: LOW_DROP down, knees LOW_KNEE forward, feet LOW_FEET
## wider, then the upper body tipped LOW_LEAN forward about the hips.
func _lowered(src: PackedVector3Array) -> PackedVector3Array:
	var p := _b.variant(src, -LOW_DROP, LOW_KNEE, {}, LOW_FEET)
	var hips := (p[HIP_L] + p[HIP_R]) * 0.5
	var tip := Basis(Vector3.RIGHT, deg_to_rad(LOW_LEAN))
	for i in UPPER:
		p[i] = hips + tip * (p[i] - hips)
	return p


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
	return ReplayGeoms.body_xf(_frames, k, i0, i1, a)


func _frame_at(t: float) -> Array:
	return ReplayGeoms.frame_at(_frames, _dt, t)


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
	_staff_lim = _orbit_in
	for p in _pushes:      # the holds picked (_push_place) are picked again, as on the first run
		p.erase("hold")
		p.erase("retry")
		p.erase("ok_t")
		p.erase("done")
	_b.knocked = false
	_b.hit = {}
	_b.contact = {}
	_sweat.clear()
	_sweat_acc = 0.0
	_sweat_rng.seed = 4321 + which
	_look_rng.seed = 2468 + 13 * which
	_look_target = -1
	_look_next = 0.0
	_look = Vector2.ZERO
	_gunbai_free = false
	_b.push_time = 0.0
	_point = ""
	_phase = 0.0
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
	_spot_hold = Vector3.INF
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
	var world := PackedVector3Array()
	world.resize(N_BODY)
	for i in N_BODY:
		world[i] = root * p[i]
	_b.reset(world)
	_place_gunbai(_poses["start"])
	_place_staff()
	_b.prev = _b.x.duplicate()
	_wcache_t = -1.0


func _orbit_u(a: float) -> Vector3:
	return Vector3(cos(a), 0, sin(a))


func _orbit_pos(a: float) -> Vector3:
	return _orbit_u(a) * _orbit_r


## A ground point pulled in to the ring's orbit circle if beyond it (any point
## on a flat floor).
func _inside(p: Vector3) -> Vector3:
	return _inside_r(p, _orbit_r)


func _inside_r(p: Vector3, r: float) -> Vector3:
	p.y = 0.0
	if not _flat and p.length() > r:
		p = p.normalized() * r
	return p


## How hard a hand may be held to its grip on the staff: fully while the grip is
## within the arm's length of its shoulder, fading to nothing GRIP_FADE past it,
## so a staff out of reach lets go of the hand rather than dragging the body
## after it (a hold switched mid-push once flung a gyoji 1.6 m into the pair).
func _grip_reach(sh: int, elb: int, hand: int, grip: Vector3) -> float:
	var arm := _b.x[sh].distance_to(_b.x[elb]) + _b.x[elb].distance_to(_b.x[hand])
	return 1.0 - smoothstep(arm, arm + GRIP_FADE, _b.x[sh].distance_to(grip))


## Staff mode's furthest out: the wide circle, past the bales.
func _staff_out() -> float:
	return _ring + 2.0 * BALE + WIDE_OUT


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
	if not _b.knocked:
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
		pose = {"p": _b.hurt_target(), "tip": Vector3.UP, "normal": Vector3.BACK}

	# shoves due this step: the chest takes the blow, shoulders and head some of it
	for sh in _shoves:
		if sh[0] >= _sim_t - 1e-9 and sh[0] < t - 1e-9:
			for i in [CHEST, SH_L, SH_R, HEAD]:
				_b.v[i] += (sh[1] as Vector3) * (1.0 if i == CHEST else 0.7)
			_knock(_b.hit_at(CHEST, CHEST, PointBody.torso_frame(_b.x) * Vector3(0, 0.25, 0.04), sh[1], 0.12))

	# drives
	var acc := _b.gravity_acc()
	var p: PackedVector3Array = pose["p"]
	if not _b.knocked:
		var root := _root_xf()
		var tgt := PackedVector3Array()
		tgt.resize(N_BODY)
		for i in N_BODY:
			tgt[i] = root * p[i]
		_b.drive_stand(tgt, acc)
	else:
		_b.drive_hurt(p, acc)

	# integrate
	var sim: Array = range(N_BODY)
	if _gunbai_free:
		sim += [GB_GRIP, GB_TIP, GB_SIDE]
	if _staff_free:
		sim += [ST_TIP, ST_BUTT]
	_b.integrate(acc, sim)
	var pin := 0.0
	if not _b.knocked and not _aim.is_empty():
		pin = PIN * smoothstep(0.0, 1.0, _staff_w)

	# constraints and contacts
	var near := false
	for h in hips:
		if (h as Vector3).distance_to(Vector3(_b.x[HIP_L].x, 0, _b.x[HIP_L].z)) < 2.4:
			near = true
	if near:
		_cache_wrestlers(fr, t)
	_ccaps = []
	var hp := (_b.x[HIP_L] + _b.x[HIP_R]) * 0.5
	var crowd := _crowd()
	if crowd and not _flat and maxf(absf(hp.x), absf(hp.z)) > CLAY_BASE - CROWD_NEAR:
		_ccaps = crowd.colliders_near(hp, CROWD_REACH)
	var caps: Array = (_wcache if near else []) + _ccaps
	var friction := PointBody.FRICTION_DOWN if _b.knocked else PointBody.FRICTION_STAND
	for it in ITERATIONS:
		# hands on the levelled staff: held there, the arms (and body) follow
		if pin > 0.0:
			_b.x[HAND_R] += ((_aim["rear"] as Vector3) - _b.x[HAND_R]) * pin * _grip_reach(SH_R, ELB_R, HAND_R, _aim["rear"])
			_b.x[HAND_L] += ((_aim["front"] as Vector3) - _b.x[HAND_L]) * pin * _grip_reach(SH_L, ELB_L, HAND_L, _aim["front"])
		_b.solve_links()
		if _staff_free:
			_b.solve_link(ST_TIP, ST_BUTT, STAFF_LEN)
		if _gunbai_free:
			_b.solve_link(GB_GRIP, GB_TIP, GUNBAI_LEN)
			_b.solve_link(GB_GRIP, GB_SIDE, Vector2(GUNBAI_LEN * 0.6, 0.15).length())
			_b.solve_link(GB_TIP, GB_SIDE, Vector2(GUNBAI_LEN * 0.4, 0.15).length())
		if not caps.is_empty() and (it == 0 or it == ITERATIONS - 1):
			_collide_wrestlers(it == 0, caps)
		if _b.knocked and it % 2 == 1:
			_b.collide_self()
		for i in sim:
			_b.collide_ground(i, friction if i < N_BODY else 0.6)
	_b.finish(sim)
	if not _gunbai_free:
		_place_gunbai(pose)
		for i in [GB_GRIP, GB_TIP, GB_SIDE]:
			_b.v[i] = (_b.x[i] - _b.prev[i]) / H
	if not _staff_free:
		_place_staff()
		for i in [ST_TIP, ST_BUTT]:
			_b.v[i] = (_b.x[i] - _b.prev[i]) / H
	if _b.knocked:
		_fling_sweat(t)
	_update_look(t, fr)
	_sim_t = t


static func _ground(x: float, z: float) -> float:
	return DohyoShape.ground_y(x, z)


## Wrestler parts push the gyoji's parts (and the dropped gunbai / staff) out
## of them; a fast or lasting push knocks the gyoji over. `caps` also has the
## crowd's still spectators near them (fixed, never knocking).
func _collide_wrestlers(first: bool, caps: Array) -> void:
	var colliders: Array = PointBody.COLLIDERS
	if _gunbai_free:
		colliders = colliders + [[GB_GRIP, GB_TIP, 0.02]]
	if _staff_free:
		colliders = colliders + [[ST_TIP, ST_BUTT, STAFF_R]]
	_b.collide_capsules(caps, colliders, first, _sim_t)


func _knock(hit := {}) -> void:
	_b.knock(_sim_t, hit if not hit.is_empty() else _b.hit_at(CHEST, CHEST, PointBody.torso_frame(_b.x) * Vector3(0, 0.25, 0.04), _facing, 0.12))


## As the body is knocked over (point_body.gd on_knock): the gunbai or staff drops.
func _on_knock() -> void:
	if _staff_mode:
		_staff_free = true      # the staff drops (and its arrow comes back)
		_staff_w = 0.0
		for i in [ST_TIP, ST_BUTT]:
			_b.free[i] = 1
	else:
		_gunbai_free = true
		for i in [GB_GRIP, GB_TIP, GB_SIDE]:
			_b.free[i] = 1


## The held gunbai follows the hand, turned with the torso from the pose's
## tip / face directions.
func _place_gunbai(pose: Dictionary) -> void:
	# pose directions are in the root frame; through the pose's torso frame
	# into the body's actual one (= the root's turn when the pose is reached)
	var rot := PointBody.torso_frame(_b.x).basis * PointBody.torso_frame(pose["p"]).basis.inverse()
	var tip: Vector3 = (rot * (pose["tip"] as Vector3)).normalized()
	var normal: Vector3 = rot * (pose["normal"] as Vector3)
	var side := tip.cross(normal).normalized()
	var grip := _b.x[HAND_R]
	_b.x[GB_GRIP] = grip
	_b.x[GB_TIP] = grip + tip * GUNBAI_LEN
	_b.x[GB_SIDE] = grip + tip * GUNBAI_LEN * 0.6 + side * 0.15


# ------------------------------------------------------------------ looking

## Where body k is from the gyoji's head, as (yaw, pitch down) off the torso.
func _look_angles(k: int, fr: Array) -> Vector2:
	var frame := PointBody.torso_frame(_b.x)
	var d := frame.basis.inverse() * (_body_xf(k, fr[0], fr[1], fr[2]).origin - _b.x[HEAD])
	return Vector2(atan2(d.x, d.z), atan2(-d.y, Vector2(d.x, d.z).length()))


func _lookable(a: Vector2) -> bool:
	return absf(a.x) <= deg_to_rad(LOOK_YAW) and a.y <= deg_to_rad(LOOK_DOWN) and a.y >= -deg_to_rad(LOOK_UP)


## The head's look: a wrestler's head, chest or pelvis, swapped every
## LOOK_HOLD (to another if there is one) or as soon as it gets past the
## head's turn (LOOK_YAW / DOWN / UP); straight ahead with nothing in view
## (looking round again every LOOK_RETRY) or while knocked over. The head turns
## toward it smoothly.
func _update_look(t: float, fr: Array) -> void:
	var goal := Vector2.ZERO
	if _b.knocked:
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


## Shares the pushes out between the gyoji (both work this out the same way,
## before the simulation): each holdable push goes to whichever gyoji can get to
## its spot at the slowest pace (round the orbit point: the arc, on the tighter
## circle while far round, plus the change of radius), counting each as standing
## where their last push had them, free once it is RELEASE over. A push no one
## could reach by its start at REACH_SPEED or less, or that can't be held at
## all, is left to its arrow (owner -1): no gyoji sprints across the ring and
## arrives late. With one gyoji the same rules hold.
func _assign_pushes() -> void:
	for p in _pushes:
		p["owner"] = -1
		p.erase("need")
	if not _staff_mode:
		return
	var n := mini(_gyoji_count(), 2)
	var first := _staff_start(_frame_at(0.0))
	var at := [first, Vector2(first.x + PI, STAFF_ORBIT)]     # (angle, radius) round the orbit point, as _ready places them
	var free := [-INF, -INF]
	for p in _pushes:
		var t0: float = p["t0"]
		var fr := _frame_at(t0)
		var place := _push_place(p, t0, fr)
		if not place["ok"]:
			continue
		var to: Vector3 = place["spot"] - _pelvis_at(_wrestlers[_center_w], fr)
		var want := Vector2(atan2(to.z, to.x), clampf(to.length(), STAFF_ORBIT_MIN, STAFF_ORBIT_MAX))
		var best := -1
		var best_need := INF
		for k in n:
			var need := _travel(at[k], want) / maxf(t0 - free[k], 0.05)
			if need < best_need:
				best_need = need
				best = k
		p["need"] = best_need
		if best_need > REACH_SPEED:
			continue
		p["owner"] = best
		at[best] = want
		free[best] = float(p["t1"]) + RELEASE


## How far a gyoji goes round the orbit point from (angle, radius) a to b, as
## _staff_orbit takes them: the short way round, on the tighter STAFF_TRAVEL
## circle while far round, and in or out.
static func _travel(a: Vector2, b: Vector2) -> float:
	var r := minf(a.y, b.y)
	var arc := absf(wrapf(b.x - a.x, -PI, PI)) * r
	if arc > STAFF_TRAVEL_ARC:
		r = minf(r, STAFF_TRAVEL)
		return absf(wrapf(b.x - a.x, -PI, PI)) * r + absf(a.y - r) + absf(b.y - r)
	return arc + absf(b.y - a.y)


## The push to plan for at time t (this gyoji's own one that is on, or the
## next once the last is RELEASE over) and where the staff goes for it, or {}
## (see _push_place).
func _staff_aim(t: float, fr: Array) -> Dictionary:
	for p in _pushes:
		if p["owner"] == which and t < float(p["t1"]) + RELEASE and t < float(p.get("done", INF)):
			var place := _push_place(p, t, fr)
			if not place["ok"] and t > float(p["t1"]):
				p["done"] = t       # over and no longer holdable: let go of it for good, rather than coming back to it
				continue
			place["pace"] = _pace(place, t)
			place["hold"] = p["hold"]
			return place
	return {}


## How fast to go round for a push (m/s): fast enough to be there
## PACE_LEAD before it starts with PACE_K to spare, at least PACE_MIN, at most
## STAFF_SPEED (and that once it is on, to catch up).
func _pace(place: Dictionary, t: float) -> float:
	var left: float = float(place["t0"]) - PACE_LEAD - t
	if left <= 0.0:
		return STAFF_SPEED
	var to: Vector3 = place["spot"] - _center
	var want := Vector2(atan2(to.z, to.x), clampf(to.length(), STAFF_ORBIT_MIN, STAFF_ORBIT_MAX))
	return clampf(PACE_K * _travel(Vector2(_orbit_a, _rad), want) / left, PACE_MIN, STAFF_SPEED)


## Where the staff goes for push p at time t:
##   t0, t1     the push's span
##   tip, butt  the levelled staff: tip at the arrow's tip, along the push but
##              tilted (about the tip) as little as will bring both grips
##              between STAFF_LOW and STAFF_HIGH, at most STAFF_TILT; pulled
##              back RETRACT except while jabbed home (see the header)
##   rear, front  where the right / left hand hold it
##   spot, fwd  where the gyoji's root should be to hold it, facing fwd (flat)
##   ok         holdable: the tilt was enough, the spot is inside the bales and
##              the staff clear of the other wrestler (STAFF_CLEAR), the gyoji of both
##   why        if not, the first reason ("vertical", "tilt", "outside", "blocked")
##   level      time to have it levelled (READY_LEAD before to RELEASE_AIM after)
## When the full-length hold won't do (most often: its spot, ~2.1 m back from the
## contact, is past the bales), the gyoji chokes up on the staff (the butt
## sticking out behind, the grips down to STAFF_GRIP_MIN from the contact) and
## then pokes off the push's line, turned up to STAFF_YAW round it (the tip still
## on the spot): the first of _HOLDS that works, picked once per push (at its
## start) and kept while it still works, so the staff doesn't flick between them.
func _push_place(p: Dictionary, t: float, fr: Array) -> Dictionary:
	if not p.has("hold"):
		p["hold"] = _pick_hold(p, p["t0"], _frame_at(p["t0"]))
	var place := _place_held(p, t, fr, p["hold"])
	if place["ok"]:
		p["ok_t"] = t
		return place
	if t >= float(p.get("retry", -INF)):
		# the kept hold stopped working: look again (every RETRY_HOLD at most), keeping a new one that works
		p["retry"] = t + RETRY_HOLD
		var other := _pick_hold(p, t, fr)
		if other != p["hold"]:
			var again := _place_held(p, t, fr, other)
			if again["ok"]:
				p["hold"] = other
				p["ok_t"] = t
				return again
	# a kept hold failing only for a moment (the pair swaying the staff onto the
	# other wrestler, the spot over the bales) is held through for HOLD_GRACE,
	# so the staff doesn't flick between levelled and carried
	var ok_t := float(p.get("ok_t", INF))
	if t >= ok_t and t - ok_t < HOLD_GRACE:
		place["ok"] = true
		place["grace"] = true
	return place


## The holds to try, as (yaw, rear grip's distance back from the contact, 1 if
## standing out past the bales), in order: on the clay first.
static var _HOLDS: Array = []
static func _holds() -> Array:
	if _HOLDS.is_empty():
		var g_full := RETRACT * 0.5 + STAFF_LEN - STAFF_GRIP_END
		var gs: Array = []
		var g := g_full
		while g > STAFF_GRIP_MIN - 1e-6:
			gs.append(g)
			g -= STAFF_CHOKE_STEP
		var cands: Array = []
		for yi in range(0, STAFF_YAW_STEPS + 1):
			for gi in gs.size():
				for sgn in ([1.0] if yi == 0 else [1.0, -1.0]):
					var yaw: float = sgn * deg_to_rad(STAFF_YAW) * yi / STAFF_YAW_STEPS
					cands.append([yi + gi * STAFF_CHOKE_COST, yaw, gs[gi]])
		cands.sort_custom(func(x, y): return x[0] < y[0])
		for wide in [0.0, 1.0]:
			for c in cands:
				_HOLDS.append(Vector3(c[1], c[2], wide))
	return _HOLDS


## The first hold that works for push p at t (the full one if none does, for its arrow and reason).
func _pick_hold(p: Dictionary, t: float, fr: Array) -> Vector3:
	var holds := _holds()
	var caps := _staff_caps(p, fr)
	for h in holds:
		if _place_held(p, t, fr, h, caps)["ok"]:
			return h
	return holds[0]


## Every wrestler's capsules at fr, [a, b, r, the pushed one's?].
func _staff_caps(p: Dictionary, fr: Array) -> Array:
	var out: Array = []
	for w in _wrestlers:
		var own := str(_data["bodies"][int(p["body"])]).begins_with(w["prefix"])
		for c in ReplayGeoms.world(w["geoms"], _frames, fr):
			out.append([c[0], c[1], c[2], own])
	return out


func _place_held(p: Dictionary, t: float, fr: Array, hold: Vector3, caps = null) -> Dictionary:
	var t0: float = p["t0"]
	var t1: float = p["t1"]
	var push: Vector3 = p["dir"]
	var back := RETRACT
	if t >= t0 - THRUST and t <= t1:
		back = RETRACT * (1.0 - smoothstep(t0 - THRUST, t0, t))
	elif t > t1:
		back = RETRACT * smoothstep(t1, t1 + 2.0 * THRUST, t)
	var fwd := Vector3(push.x, 0, push.z)
	var ok := fwd.length() > 0.1
	var why := "ok" if ok else "vertical"
	var g_rear := hold.y      # grips half way through the jab (the spot is set for them, so the jab is in the arms)
	var dir := push
	var surface := _body_xf(p["body"], fr[0], fr[1], fr[2]) * (p["at"] as Vector3)
	var contact := surface - push * EventIcons.PUSH_GAP
	if ok:
		fwd = fwd.normalized().rotated(Vector3.UP, hold.x)
		var rise := push.y if hold.x == 0.0 else push.y * cos(hold.x)
		# the staff's rise dir.y allowed by both grips (height = contact.y - g * dir.y)
		var lo := -sin(deg_to_rad(STAFF_TILT))
		var hi := -lo
		for g in [g_rear, g_rear - STAFF_HAND_GAP]:
			lo = maxf(lo, (contact.y - STAFF_HIGH + STAFF_MARGIN) / g)
			hi = minf(hi, (contact.y - STAFF_LOW - STAFF_MARGIN) / g)
		if lo <= hi:
			var dy := clampf(rise, lo, hi)
			dir = fwd * sqrt(1.0 - dy * dy) + Vector3.UP * dy
			contact = surface - dir * EventIcons.PUSH_GAP
		else:
			ok = false
			why = "tilt"
	else:
		fwd = Vector3.FORWARD
	var tip := contact - dir * back
	var rear := tip - dir * (g_rear - RETRACT * 0.5)
	var g := contact - dir * g_rear
	var left := Vector3.UP.cross(fwd)
	var spot := Vector3(g.x, 0, g.z) + left * STAFF_SIDE - fwd * STAFF_FWD
	if ok and _inside_r(spot, _staff_out() if hold.z > 0.0 else _orbit_in).distance_to(spot) >= 0.05:
		ok = false
		why = "outside"
	if ok:
		# the staff (short of its tip on the pushed wrestler) and the gyoji clear of the wrestlers
		if caps == null:
			caps = _staff_caps(p, fr)
		var butt := contact - dir * STAFF_LEN
		var root_a := spot + Vector3.UP * 0.3
		var root_b := spot + Vector3.UP * 1.5
		var near: PackedVector3Array
		for c in caps:
			if not c[3]:
				near = Geometry3D.get_closest_points_between_segments(butt, contact, c[0], c[1])
				if near[0].distance_to(near[1]) < float(c[2]) + STAFF_CLEAR:
					ok = false
			near = Geometry3D.get_closest_points_between_segments(root_a, root_b, c[0], c[1])
			if near[0].distance_to(near[1]) < float(c[2]) + STAFF_BODY_CLEAR:
				ok = false
			if not ok:
				why = "blocked"
				break
	return {"t0": t0, "t1": t1, "tip": tip, "butt": tip - dir * STAFF_LEN, "rear": rear,
		"front": rear + dir * STAFF_HAND_GAP, "spot": spot, "fwd": fwd,
		"level": t >= t0 - READY_LEAD and t < t1 + RELEASE_AIM,
		"ok": ok, "why": why, "wide": hold.z > 0.0}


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
		# a new push, or a new hold for this one (its old hold stopped working),
		# starts the spot afresh: a hold far from the old one lowers the staff
		# (ENGAGE_OUT) until the gyoji has walked there, rather than the grips
		# jumping while the hands are on them
		if _aim["t0"] != _spot_t0 or _aim["hold"] != _spot_hold:
			_spot_t0 = _aim["t0"]
			_spot_hold = _aim["hold"]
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
	var top: float = _aim["pace"] if has_spot else STAFF_SPEED
	var want := signf(da) * minf(top, sqrt(2.0 * STAFF_ACCEL * arc)) / _rad
	if arc < 0.02:
		want = 0.0
	_orbit_v = move_toward(_orbit_v, want, STAFF_ACCEL / _rad * H)
	_orbit_a += _orbit_v * H
	# ... and in or out
	var dr := goal_r - _rad
	var want_r := signf(dr) * minf(minf(RADIAL_SPEED, top), sqrt(2.0 * STAFF_ACCEL * absf(dr)))
	if absf(dr) < 0.01:
		want_r = 0.0
	_rad_v = move_toward(_rad_v, want_r, STAFF_ACCEL * H)
	_rad = clampf(_rad + _rad_v * H, STAFF_ORBIT_MIN, STAFF_ORBIT_MAX)
	# kept on the clay inside the bales, unless the push's hold stands out past them
	_staff_lim = move_toward(_staff_lim, _staff_out() if has_spot and _aim["wide"] else _orbit_in, RADIAL_SPEED * H)
	_root_p = _inside_r(_center + _orbit_u(_orbit_a) * _rad, _staff_lim)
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
		var ik := PointBody.two_bone(p[arm[0]], hand, _b.rest[Vector2i(arm[0], arm[1])], _b.rest[Vector2i(arm[1], arm[2])], arm[4])
		p[arm[1]] = ik[0]
		p[arm[2]] = ik[1]
	return {"p": p, "tip": pose["tip"], "normal": pose["normal"]}


## The held staff: upright in the right hand (turned with the torso, like the
## gunbai), blended toward the levelled one as _staff_w goes to 1.
func _place_staff() -> void:
	var rot := PointBody.torso_frame(_b.x).basis * PointBody.torso_frame(_poses["start"]["p"]).basis.inverse()
	var axis := (rot * STAFF_CARRY_AXIS).normalized()
	var butt := _b.x[HAND_R] - axis * STAFF_CARRY_GRIP
	var tip := butt + axis * STAFF_LEN
	var w := smoothstep(0.0, 1.0, _staff_w)
	if w > 0.0 and not _aim.is_empty():
		butt = butt.lerp(_aim["butt"], w)
		tip = tip.lerp(_aim["tip"], w)
		var mid := (butt + tip) * 0.5
		var d := (tip - butt).normalized()
		butt = mid - d * STAFF_LEN * 0.5
		tip = mid + d * STAFF_LEN * 0.5
	_b.x[ST_TIP] = tip
	_b.x[ST_BUTT] = butt


# ------------------------------------------------------------------ drawing

## Sweat flies off the head once knocked over, less and less as the shock fades. Each
## droplet starts on the head's surface and flies ballistically; spawned on
## the simulation clock (seeded), so scrubbing shows the same droplets.
func _fling_sweat(t: float) -> void:
	_sweat_acc += SWEAT_RATE * _b.shock(t) * H
	while _sweat_acc >= 1.0:
		_sweat_acc -= 1.0
		var a := _sweat_rng.randf_range(0.0, TAU)
		var out := Vector3(cos(a), 0.0, sin(a))
		var vel := out * _sweat_rng.randf_range(SWEAT_SPEED.x, SWEAT_SPEED.y) 			+ Vector3.UP * _sweat_rng.randf_range(SWEAT_UP.x, SWEAT_UP.y) + _b.v[HEAD]
		_sweat.append([t, _b.x[HEAD] + (out + Vector3.UP * 0.5).normalized() * RADIUS[HEAD], vel])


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


## Draw the recorded state between snapshots `sa` and `sb` (_snap()), `alpha` of the way.
func _draw(sa: Dictionary, sb: Dictionary, alpha: float) -> void:
	var xa: PackedVector3Array = sa["x"]
	var xb: PackedVector3Array = sb["x"]
	var knocked: bool = sb["knocked"]
	var p := PackedVector3Array()
	p.resize(N_ALL)
	for i in N_ALL:
		p[i] = xa[i].lerp(xb[i], alpha)
	var frame := PointBody.torso_frame(p)
	var bases := GyojiDress.limb_bases(p, LIMBS, frame.basis.x)     # (turned about their axes so the robe's pattern meets at elbows and knees)
	for k in LIMBS.size():
		var l: Array = LIMBS[k]
		var b: Vector3 = p[l[1]]
		if l[1] in [HAND_L, HAND_R]:
			b -= (b - p[l[0]]).normalized() * HAND_TUCK
		if (b - p[l[0]]).length() > 1e-5:
			_limb_mi[k].global_transform = Transform3D(bases[k], (p[l[0]] + b) * 0.5)
	for k in FEET.size():
		var up := frame.basis.y if knocked else Vector3.UP
		var mi: MeshInstance3D = _foot_mi[k]
		mi.global_transform = _foot_frame(p[FEET[k][0]], p[FEET[k][1]], up) * _foot_local[k]
	_hand_mi[0].global_position = p[HAND_L]
	_hand_mi[1].global_position = p[HAND_R]
	var look: Vector2 = (sa["look"] as Vector2).lerp(sb["look"], alpha)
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
	var tint := _winner_tint if sb["point"] in ["l", "r"] else _gunbai_mid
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
