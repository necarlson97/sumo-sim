extends Node3D
## Icons that call out what is happening in a bout. The art is the gray
## silhouettes in ../assets/icons (named for what they show; USES maps each use
## to its art). Icons are tinted by whoever is *doing* the thing, so it is
## always clear who grips / hits / lifts whom:
##
##   grip              a radial progress ring (radial_progress.gd) round a holding
##                     hand, its gap toward the elbow, filling out from the top
##                     with how firmly the hold is attached (white as it is about
##                     to tear away); fades in and out quickly; gripper's colour
##   slip              at a hand whose hold just tore away, in line with the
##                     forearm; gripper's colour
##   foot_slip         flat on the clay beside a grounded foot sliding over it,
##                     on the trailing side and pointing away from the foot
##                     (sliding back: past the toes; forward: past the heel),
##                     turning as the slide does, a bit bigger the faster;
##                     depth tested, so bodies hide it; the slider's colour
##   hit               pops out of the spot an impact landed and follows it;
##                     attacker's colour, bigger and longer for harder hits
##   clash             a star behind the first big contact of the bout (tachiai),
##                     past it from the camera, the wrestlers in front of it
##   daze              spins over the head after a hard head impact; attacker's
##   alert             "!" over a wrestler with a foot at the bales; opponent's
##   drive             chevrons behind a wrestler driving the other back (moving
##                     at them, pushing, while they give ground), pointing at
##                     them; pusher's colour, bigger the faster
##   trip              a hook between the legs where one has wrapped behind the
##                     other's (held HOOK_MIN), one per hook, its handle toward the
##                     hooker (on screen); the hooker's colour (the one whose
##                     touching foot is off the clay, or sweeping; legs just
##                     bumping get none)
##   back_turned       an anger mark on the left temple of a wrestler who has
##                     turned their back on a close opponent, fading as that
##                     temple turns from the camera; their own colour
##   morozashi         a sparkle between the hands while both holds are inside
##                     the opponent's arms; gripper's colour
##   lift              a flying bird under a wrestler with both feet off the
##                     clay (and hips up, so not a fall), flying (on screen) the
##                     way the hips are moving; the airborne one's colour
##   sweat             droplets running down beside the head while the effort
##                     is well above what stamina recovers from; water blue
##   touch_mark, touch_arrow
##                     where the touch that ended the bout landed: an X on the
##                     clay and a bobbing arrow above it, drawn over everything;
##                     the toucher's colour
##   target_mark, target_arrow
##                     a spot to reach (a goto stage's "target", or a moving one,
##                     the replay's "goal": goto_opponent's hand-hold goal,
##                     following it frame by frame): an O on the
##                     clay and an arrow above it pointing down at it, drawn
##                     over everything, the whole replay; the gyoji's robe colour.
##                     The same pair marks how far a training wrestler got when the
##                     episode ran out of time (result "truncated"): under their
##                     hips at the last frame, from the end on, in their colour;
##                     on a failed one (result task_ok false) an X and the arrow
##                     instead, in red (FAIL_COLOR)
##   (facing star)     goto_facing's facing target: a star at the gyoji's head
##                     height over the replay's target "look", turned to face the
##                     wrestler's head; the gyoji's robe colour (the gyoji stands
##                     there: gyoji.gd post mode)
##   pace              for the walk stages (a velocity command, no goal): an
##                     arrow at hip height in front of the walker, pointing
##                     along the commanded heading in the world (turned about
##                     it to face the camera) and gliding off at that velocity; once it
##                     gets too far ahead (or after PACE_CYCLE) it fades out and
##                     starts again in front of the hips. Keeping up keeps it
##                     close; the gyoji's robe colour (Style.gyoji_robe, whether
##                     or not the gyoji is shown), so it reads as the referee's ask
##   (hip height)      a hoop at the asked-for hip height with arrows tilting
##                     the way the hips should go (height_hoop.gd, crouch_walk)
##   (stall ring)      a no-progress ending (goto_facing's stall): an ink ring on
##                     the clay round the feet that red fills clockwise as the
##                     stall clock runs, full when it ends the episode (stall_ring.gd)
##   (velocity hint)   an arrow flat on the clay just outside the ankles, pointing
##                     the way the hand-hold's walk hint asks (hint_arrow.gd: the goto
##                     rungs, box, mannequin, drills), fading with the hint; the
##                     gyoji's robe colour
##   press             a pushing hand at head height over the hips (where the force
##                     acts), turned to push straight down,
##                     while the stage presses the hips down (crouch_walk's
##                     press_down: the replay's "press"), bigger and pressing in
##                     further the harder, with the force in N beside it; the
##                     gyoji's robe colour
##   kick              on a moving start, a pushing hand behind the hips at the
##                     start, pointing the way they were shoved, bigger the
##                     faster the shove; the gyoji's robe colour
##   push              a 3D arrow into a body under an outside force (the
##                     stand_perturbed shoves), pointing the way it pushes, its
##                     length and thickness scaled by the force, labelled in N;
##                     drawn over everything
##   hold              a pair of hands either side (on screen) of the hips while
##                     a training assist is holding them up (the replay's
##                     "assist"), full size at full assist down to 0.4x as it
##                     fades out; the wrestler's colour
##   control           a pair of looming hands above the head, left and right (on
##                     screen, the right one mirrored), while the stage drives the
##                     wrestler (the replay's "control": a lead-in such as the
##                     walking start, before the policy takes over, or a hand-hold
##                     taking over part of the policy's action, e.g. crouch_walk's
##                     posture), full size under a lead-in down to 0.4x at a faint
##                     hand-hold, fading out at the handover; the wrestler's colour
##   winner            the gunbai over the winner's head, with the guessed
##                     kimarite ("Yorikiri?") above it in the winner's colour
##                     (the ? because the guess can be wrong)
##
## Grips, impacts, touchdowns and the result come from the replay's "events" and
## "result", pushes from its "pushes" (older replays have none); alerts, lifts and sweat are worked out
## here from the frames. Everything follows the replay clock, so pause / step /
## restart all work. Art that isn't in ../assets/icons is skipped.

const Style = preload("res://style.gd")
const HeightHoop = preload("res://height_hoop.gd")
const HintArrow = preload("res://hint_arrow.gd")
const StallRing = preload("res://stall_ring.gd")
const RadialProgress = preload("res://radial_progress.gd")

enum { BOTTOM, CENTER, FLOOR, CORNER, TOP }    # CORNER: the art's bottom-left corner
const USES := {
	"slip": ["whoosh", CENTER],
	"foot_slip": ["whoosh", FLOOR],
	"hit": ["hit", BOTTOM], "clash": ["star", CENTER], "daze": ["spiral", CENTER],
	"alert": ["exclamation", BOTTOM], "lift": ["flying", BOTTOM], "drive": ["chevrons", CENTER],
	"trip": ["hook", CENTER], "back_turned": ["angry", CENTER], "morozashi": ["sparkle", CENTER], "sweat": ["droplet", CENTER],
	"touch_mark": ["x", FLOOR], "touch_arrow": ["touch_ground", BOTTOM],
	"target_mark": ["o", FLOOR], "target_arrow": ["arrow", TOP],
	"pace": ["arrow", FLOOR], "kick": ["push", CENTER], "press": ["push", CENTER], "hold": ["hold", CENTER],
	"control": ["control hand", CENTER],
	"winner": ["gunbai", BOTTOM], "referee": ["gunbai", BOTTOM],
}

const GRIP_RING_SIZE := 0.3           # m: the grip ring's quad (its outer edge 0.46 of that from the hand)
const GRIP_BREAK := 0.12              # m of stretch at which a hold tears away (GripConfig.break_distance)
const RING_FADE := Vector2(0.08, 0.12)  # s: the grip ring fades in / out over this
const SLIP_SIZE := 0.32
const ARM_ON_SCREEN := 20.0           # px: a forearm shorter than this on screen eases its grip / slip upright
const FOOT_SLIP_SPEED := 0.3          # m/s: a grounded sole sliding faster than this shows "foot_slip"
const FOOT_SLIP_SIZE := 0.16          # m (half the hand's slip), at FOOT_SLIP_SPEED ...
const FOOT_SLIP_GROW := 1.5           # ... this many times that at FOOT_SLIP_FULL
const FOOT_SLIP_FULL := 1.2           # m/s
const FOOT_GROUND := 0.015            # m: a sole's lowest corner within this of the clay counts as grounded
const FOOT_SLIP_GAP := 0.02           # m between the sole's edge and the art
const BREAK_TIME := 0.4               # s "slip" shows after a hold is torn away
const HIT_SIZE := Vector2(0.42, 0.85) # m, light .. hard (HARD_DRAIN) impact
const HIT_TIME := Vector2(0.2, 0.5)   # s held after popping out, likewise
const HIT_MIN_DRAIN := 0.01           # smaller bumps get no icon
const HARD_DRAIN := 0.3
const CLASH_FORCE := 1000.0           # N: the first opponent impact at least this hard
const CLASH_SIZE := 1.0
const CLASH_TIME := 0.3
const CLASH_BEHIND := 0.8             # m past the clash point, away from the camera (level)
const DAZE_DRAIN := 0.08              # a head impact draining this much dazes
const DAZE_TIME := Vector2(1.2, 4.0)  # s, at DAZE_DRAIN .. a full drain
const DAZE_SIZE := 0.5
const DAZE_SPIN := -5.0               # rad/s
const ALERT_SIZE := 0.5
const EDGE := 0.3                     # m: a foot this close inside the bales
const LIFT := 0.06                    # m: both feet this far above standing ...
const LIFT_HIPS := 0.85               # ... with the pelvis at least this share of its start height
const LIFT_SIZE := 0.5
const LIFT_TILT := deg_to_rad(60.0)   # the bird climbs / dives at most this steeply on screen
const LIFT_STILL := 0.15              # m/s: hips slower than this keep the bird level
const DRIVE_SPEED := 0.25            # m/s toward the opponent ...
const DRIVE_PUSH := 60.0              # ... while pushing them this hard (N) as they give ground
const DRIVE_SIZE := 0.45
const DRIVE_BEHIND := 0.5             # m behind the pusher's hips
const TRIP_FORCE := 80.0              # N leg-on-leg (kimarite.LEG_FORCE)
const TRIP_SIZE := 0.4
const TRIP_HOLD := 0.25               # s shown after the hook lets go
const HOOK_PAST := 0.05               # m an ankle wraps past the other's leg to hook it (kimarite.HOOK_PAST)
const HOOK_MIN := 0.15                # s a hook holds to count (kimarite.HOOK_MIN)
const BACK_FACING := -0.6             # facing the opponent below this (> ~127 deg away) = back turned;
                                      # stricter than kimarite.BACK_TURNED, so half-turned doesn't count
const BACK_UPRIGHT := 0.5             # ... counted only with the chest this upright (its forward this level)
const BACK_NEAR := 1.3                # m between hips, so a wrestler alone isn't "back turned"
const BACK_SIZE := 0.17
const BACK_TEMPLE := Vector3(0.35, 0.45, -0.82)   # head frame (fwd +x, up +y, left -z): the left temple
const MOROZASHI_SIZE := 0.42
const SWEAT_EFFORT := 0.16            # 2x StaminaConfig.body_rest_level: well past what recovers
const SWEAT_SMOOTH := 0.3             # s of effort averaged
const SWEAT_SIZE := 0.24
const TOUCH_SIZE := 0.8
const ARROW_SIZE := 0.45
const TARGET_SIZE := 0.5
const PACE_SIZE := 0.4
const FACE_STAR_SIZE := 0.42          # m: twice the gyoji's head
const FACE_STAR_OUT := 0.16           # m in front of the gyoji's head centre (head radius 0.105)
const PACE_AHEAD := 0.45              # m in front of the hips each glide starts
const PACE_FAR := 1.0                 # m further than that from the hips and it starts again
const PACE_CYCLE := 2.5               # s: at most this long per glide, so it moves even when kept up with
const PACE_FADE := Vector2(0.15, 0.35)  # s faded in at the start / out before the end of a glide
const KICK_SIZE := Vector2(0.35, 0.75)  # at no / KICK_FULL shove
const KICK_FULL := 0.6                # m/s
const KICK_BEHIND := 0.6              # m behind the hips
const KICK_TIME := 1.2                # s shown from the start
const PRESS_SIZE := Vector2(0.4, 0.75)  # m, at no / PRESS_FULL press
const PRESS_FULL := 1500.0            # N (about a median wrestler's weight)
const PRESS_ABOVE := 0.02             # m between the top of the head and the palm, at no press ...
const PRESS_IN := 0.07                # ... and this much less at PRESS_FULL
const PRESS_MIN := 5.0                # N: lighter presses get no icon
const HOLD_SIZE := 0.4                # m at full assist
const HOLD_MIN := 0.4                 # share of that at no assist
const HOLD_BESIDE := 0.42             # m either side of the hips, along the screen
const HOLD_TILT := deg_to_rad(15.0)   # fingers lean in toward the hips
const CONTROL_SIZE := 0.42
const CONTROL_BESIDE := 0.3           # m either side of the head, along the screen
const CONTROL_ABOVE := 0.28           # m above the head's centre
const CONTROL_FADE := 0.5             # s fading out after the handover
const CONTROL_MIN := 0.4              # share of CONTROL_SIZE at a faint hand-hold
const WINNER_SIZE := 0.55
# the gunbai held high over the ring, tilted toward the winner ("referee"): off for now (_add_winner no longer adds it)
const REFEREE_SIZE := 1.1
const REFEREE_HEIGHT := 1.7           # m above the middle of the ring
const KIMARITE_SIZE := 96             # font px; at KIMARITE_PIXEL m per px
const KIMARITE_PIXEL := 0.004
const REFEREE_TILT := 50.0            # degrees toward the winner's side
const SPAN_MERGE := 0.25              # s: shorter gaps between alert / lift / sweat spans are bridged
const SPAN_MIN := 0.2                 # s: shorter spans are dropped
const PUSH_FULL := 500.0              # N: an arrow this strong or more is full length
const PUSH_LEN := Vector2(0.3, 1.1)   # m, arrow length at no force .. PUSH_FULL
const PUSH_RADIUS := Vector2(0.025, 0.05)  # m, shaft radius likewise
const PUSH_GAP := 0.14                # m the tip stops short of the body's centre (about its surface)
const PUSH_COLOR := Color("ff5f4a")
const FAIL_COLOR := Color("ff5f4a")   # a failed episode's end marker (as height_hoop.gd's BAD)
const POP_IN := 0.14
const POP_OUT := 0.16

static var _materials := {}
static var _meshes := {}

var dt := 0.02
var icons: Array = []   # {mi, use, t0, t1, body, local, lift, size, prefix, + per-use extras}
var pushes: Array = []  # {node, t0, t1, body, at, dir, len}
var face_star := {}     # {mi, at (world), head (the wrestler's head node)}: goto_facing's facing target
var pace := {}          # {mi, vel, starts (s), anchors (world)}: the walk stages' gliding arrow
var hoop: Node3D        # height_hoop.gd, if the replay asks for a hip height
var hint: Node3D        # hint_arrow.gd, if the stage gave a velocity hint
var stall: Node3D       # stall_ring.gd, if the stage has a no-progress ending
var goal_spot: Node3D   # carries the moving ground target (the replay's "goal"), if any
var _goal_at: Array = []    # per frame, world [x, z] or null
var press_label: Label3D  # the overhead press's "N" label, beside its hand
var _bodies: Array = []
var _index := {}
var _geoms := {}
var _frames: Array = []


func setup(data: Dictionary, bodies: Array) -> void:
	_bodies = bodies
	_frames = data["frames"]
	dt = data["dt"]
	var names: Array = data["bodies"]
	for i in names.size():
		_index[names[i]] = i
	for g in data["geoms"]:
		_geoms[g["name"]] = g
	var looks: Dictionary = data.get("looks", {})
	var prefixes: Array = []
	for n in names:
		if str(n).ends_with("_pelvis"):
			prefixes.append(str(n).trim_suffix("pelvis"))
	var colour := func(p: String) -> Color:
		return looks[p]["skin"] if looks.has(p) else Style.CORAL
	# the gyoji's robe (the stage's asks are in it) is worked out from the wrestlers
	# but props, as gyoji.gd does: a prop's greys have no hue
	var robe_skins: Array = prefixes.filter(func(q): return not Style.is_prop(data, q)) 		.map(func(q): return colour.call(q))
	var opponent := func(p: String) -> String:
		for q in prefixes:
			if q != p:
				return q
		return ""

	var events: Array = data.get("events", [])
	var stride: int = data.get("grip_fields", ["body", "force"]).size()
	var clash := _add_clash(events)
	for ev in events:
		var p: String = ev["prefix"]
		_add_grips(ev, p, colour.call(p), stride)
		_add_impacts(ev, p, events, colour, clash)
	_add_touchdowns(data, events, colour)
	if not prefixes.is_empty():
		_add_timeout(data, prefixes[0], colour.call(prefixes[0]))
	_add_drives(data, events, colour)
	for p in prefixes:
		_add_foot_slips(p, colour.call(p))
	_add_trips(data, events, colour)
	_add_morozashi(data, events, colour)
	for p in prefixes:
		var opp: String = opponent.call(p)
		if opp != "":
			_add_back_turned(p, opp, colour.call(p))
	for p in prefixes:
		var opp: String = opponent.call(p)
		var tint: Color = colour.call(opp) if opp != "" else Style.CORAL
		_add_alerts(data, p, tint)
		_add_lifts(p, colour.call(p))
	_add_sweat(data)
	_add_winner(data, prefixes, colour)
	_add_pushes(data)
	if not prefixes.is_empty():
		_add_holds(data, colour.call(prefixes[0]), prefixes[0])
		_add_control(data, colour.call(prefixes[0]), prefixes[0])
		_add_press(data, Style.gyoji_robe(robe_skins), prefixes[0])
	if not prefixes.is_empty():
		var skins: Array = robe_skins
		_add_target(data, Style.gyoji_robe(skins), prefixes[0])
		var h := HeightHoop.new()
		if h.setup(data, bodies, Style.gyoji_robe(skins)):
			add_child(h)
			hoop = h
		else:
			h.free()
		var ha := HintArrow.new()
		if ha.setup(data, bodies, Style.gyoji_robe(skins)):
			add_child(ha)
			hint = ha
		else:
			ha.free()
		var sr := StallRing.new()
		if sr.setup(data, bodies):
			add_child(sr)
			stall = sr
		else:
			sr.free()


## An arrow per outside push: shaft and head along +Y from the tail at 0 to the
## tip at `len`, plus a label with the force at the tail.
func _add_pushes(data: Dictionary) -> void:
	var end: float = (_frames.size() - 1) * dt
	for p in data.get("pushes", []):
		var f := Vector3(p["force"][0], p["force"][1], p["force"][2])
		var n := f.length()
		if n < 1e-3:
			continue
		var k := clampf(n / PUSH_FULL, 0.0, 1.0)
		var length := lerpf(PUSH_LEN.x, PUSH_LEN.y, k)
		var r := lerpf(PUSH_RADIUS.x, PUSH_RADIUS.y, k)
		var head := minf(r * 5.0, length * 0.45)
		var root := Node3D.new()
		root.visible = false
		# flat and drawn over everything, so a push into the far side still shows
		var mat := StandardMaterial3D.new()
		mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		mat.albedo_color = PUSH_COLOR
		mat.no_depth_test = true
		mat.render_priority = 10
		var shaft := MeshInstance3D.new()
		var cyl := CylinderMesh.new()
		cyl.top_radius = r
		cyl.bottom_radius = r
		cyl.height = length - head
		shaft.mesh = cyl
		shaft.position.y = (length - head) / 2.0
		shaft.material_override = mat
		root.add_child(shaft)
		var tip := MeshInstance3D.new()
		var cone := CylinderMesh.new()
		cone.top_radius = 0.0
		cone.bottom_radius = r * 2.6
		cone.height = head
		tip.mesh = cone
		tip.position.y = length - head / 2.0
		tip.material_override = mat
		root.add_child(tip)
		for mi in [shaft, tip]:
			(mi as MeshInstance3D).cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var label := Label3D.new()
		label.text = "%d N" % roundi(n)
		label.font = Style.font(800)
		label.font_size = 30
		label.pixel_size = 0.004
		label.modulate = PUSH_COLOR.darkened(0.25)
		label.outline_size = 12
		label.outline_modulate = Style.PAPER
		label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		label.no_depth_test = true
		label.render_priority = 11
		label.outline_render_priority = 10
		label.position.y = -0.12
		root.add_child(label)
		add_child(root)
		var t1 = p.get("t1")
		pushes.append({"node": root, "t0": float(p["t0"]), "t1": float(t1) if t1 != null else end,
			"body": _bodies[int(p["body"])], "at": Vector3(p["at"][0], p["at"][1], p["at"][2]),
			"dir": f / n, "len": length})


## Each live push arrow, its tip just short of the body's centre, popping in
## and out with the replay clock.
func _update_pushes(t: float) -> void:
	for p in pushes:
		var node: Node3D = p["node"]
		var e := _envelope(t, p["t0"], p["t1"])
		node.visible = e > 0.001
		if not node.visible:
			continue
		var dir: Vector3 = p["dir"]
		var target: Vector3 = (p["body"] as Node3D).global_transform * (p["at"] as Vector3)
		var tail := target - dir * (PUSH_GAP + float(p["len"]) * e)
		# basis with +Y along the push
		var side := dir.cross(Vector3.UP)
		if side.length() < 0.1:
			side = dir.cross(Vector3.RIGHT)
		side = side.normalized()
		var b := Basis(side, dir, side.cross(dir)).orthonormalized()
		node.global_transform = Transform3D(b.scaled(Vector3.ONE * maxf(e, 0.001)), tail)


## A new icon, or {} when its art isn't in ../assets/icons.
func _add(use: String, t0: float, t1: float, body: Node3D, local: Vector3, lift: Vector3,
		size: float, tint: Color, prefix: String) -> Dictionary:
	var mat := _material(USES[use][0], USES[use][1] == FLOOR)
	if mat == null:
		return {}
	var mi := MeshInstance3D.new()
	mi.mesh = _mesh(USES[use][1])
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.set_instance_shader_parameter("tint", tint)
	mi.visible = false
	add_child(mi)
	var icon := {"mi": mi, "use": use, "t0": t0, "t1": t1, "body": body, "local": local, "lift": lift,
		"size": size, "prefix": prefix}
	icons.append(icon)
	return icon


func _geom_pos(name: String) -> Vector3:
	var p: Array = _geoms[name]["pos"]
	return Vector3(p[0], p[1], p[2])


## A body's world transform at a given frame of the replay.
func _body_at(body: int, frame: int) -> Transform3D:
	var f: Dictionary = _frames[clampi(frame, 0, _frames.size() - 1)]
	var q: Array = f["q"][body]
	var p: Array = f["p"][body]
	return Transform3D(Basis(Quaternion(q[0], q[1], q[2], q[3])), Vector3(p[0], p[1], p[2]))


## [first, end) frame ranges where `pred(frame)` holds; with `merge` / `least`
## (s), shorter gaps are bridged and shorter spans dropped.
func _spans(n: int, pred: Callable, merge := 0.0, least := 0.0) -> Array:
	var out: Array = []
	var start := -1
	for f in n + 1:
		var on: bool = f < n and pred.call(f)
		if on and start < 0:
			start = f
		elif not on and start >= 0:
			if not out.is_empty() and (start - out[-1][1]) * dt < merge:
				out[-1][1] = f
			else:
				out.append([start, f])
			start = -1
	return out.filter(func(s): return (s[1] - s[0]) * dt >= least)


## A radial progress ring (radial_progress.gd) round each holding hand, one per
## unbroken hold, filling out both ways from the top in the gripper's colour with
## how firmly it is still attached: full at no stretch, paper white as the hand's
## pull on its anchor nears GripConfig.break_distance, where the hold tears away
## (older replays without the anchor's stretch show the force share instead). Its
## gap faces the elbow. When a hold is torn away, "slip" shows as the ring goes.
## `stride`: numbers per hand in each frame's row (replay.GRIP_FIELDS).
func _add_grips(ev: Dictionary, p: String, tint: Color, stride: int) -> void:
	var grips: Array = ev.get("grips", [])
	for h in 2:
		var side: String = "lr"[h]
		if grips.is_empty() or not _geoms.has(p + "hand_" + side):
			continue
		var forearm: Node3D = _bodies[_index[p + "forearm_" + side]]
		var at := _geom_pos(p + "hand_" + side)
		var hold := PackedFloat32Array()      # per frame: attachment 0..1, -1 not holding
		var body_of := PackedInt32Array()
		for f in grips:
			var body := int(f[stride * h])
			body_of.append(body)
			if body < 0:
				hold.append(-1.0)
			elif stride >= 10:
				var pull := Vector3(f[stride * h + 7], f[stride * h + 8], f[stride * h + 9]).length()
				hold.append(clampf(1.0 - pull / GRIP_BREAK, 0.0, 1.0))
			else:
				hold.append(clampf(float(f[stride * h + 1]), 0.0, 1.0))
		# one ring per unbroken hold on one body
		for span in _spans(hold.size(), func(f): return hold[f] >= 0.0):
			var s0: int = span[0]
			for f in range(span[0] + 1, span[1] + 1):
				if f == span[1] or body_of[f] != body_of[s0]:
					_add_grip_ring(s0 * dt, f * dt, forearm, at, hold, tint, p)
					s0 = f
	for e in ev.get("grip_ends", []):
		var side := str(e["hand"])
		if e.get("why") == "break" and _geoms.has(p + "hand_" + side):
			var icon := _add("slip", float(e["t"]), float(e["t"]) + BREAK_TIME, _bodies[_index[p + "forearm_" + side]],
				_geom_pos(p + "hand_" + side), Vector3.ZERO, SLIP_SIZE * 1.3, tint, p)
			if not icon.is_empty():
				icon["along_arm"] = true


func _add_grip_ring(t0: float, t1: float, forearm: Node3D, at: Vector3, hold: PackedFloat32Array,
		tint: Color, p: String) -> void:
	var ring := RadialProgress.new()
	ring.tint = tint
	ring.grow = RadialProgress.MIDDLE
	ring.visible = false
	add_child(ring)
	icons.append({"mi": ring, "use": "grip", "t0": t0, "t1": t1, "body": forearm, "local": at,
		"lift": Vector3.ZERO, "size": GRIP_RING_SIZE, "prefix": p, "ring": hold, "along_arm": true})


## "foot_slip" while a foot's sole is on the clay and sliding over it, worked out
## from the frames: the sole box's centre velocity (over +-2 frames, level), and
## grounded = its lowest corner within FOOT_GROUND of the lowest any sole gets.
func _add_foot_slips(p: String, tint: Color) -> void:
	var n := _frames.size()
	if n < 5:
		return
	for side in ["l", "r"]:
		var name: String = p + "foot_" + side
		if not _geoms.has(name) or not _index.has(name):
			continue
		var body := int(_index[name])
		var at := _geom_pos(name)
		var sole := _sole_track(name)
		var centre: PackedVector3Array = sole["centre"]
		var low: PackedFloat32Array = sole["low"]
		var ground: float = sole["ground"]
		var half: Vector3 = sole["half"]
		var vel := PackedVector2Array()
		for f in n:
			var a := maxi(f - 2, 0)
			var z := mini(f + 2, n - 1)
			var d := (centre[z] - centre[a]) / ((z - a) * dt)
			vel.append(Vector2(d.x, d.z) if low[f] - ground < FOOT_GROUND else Vector2.ZERO)
		for span in _spans(n, func(f): return vel[f].length() > FOOT_SLIP_SPEED, 0.1, 0.08):
			var icon := _add("foot_slip", span[0] * dt, span[1] * dt, _bodies[body], at, Vector3.ZERO,
				FOOT_SLIP_SIZE, tint, p)
			if not icon.is_empty():
				icon["skid"] = vel
				icon["half"] = half


## A sole box through the replay: per frame its centre and its lowest corner's
## height (world), the lowest that corner ever gets ("ground": the clay, which
## soles sink into a few mm) and its half sizes (the replay's sizes are full extents).
func _sole_track(name: String) -> Dictionary:
	var body := int(_index[name])
	var g: Dictionary = _geoms[name]
	var at := _geom_pos(name)
	var half := Vector3(float(g["size"][0]), float(g["size"][1]), float(g["size"][2])) * 0.5
	var centre := PackedVector3Array()
	var low := PackedFloat32Array()
	var ground := INF
	for f in _frames.size():
		var xf := _body_at(body, f)
		var c := xf * at
		var b := xf.basis
		centre.append(c)
		low.append(c.y - absf(b.x.y) * half.x - absf(b.y.y) * half.y - absf(b.z.y) * half.z)
		ground = minf(ground, low[-1])
	return {"centre": centre, "low": low, "ground": ground, "half": half}


## The star at the first hard contact between the wrestlers, midway between
## where each was struck. Returns its time (-1 if none), so that moment's
## ordinary hit icons can make way for it.
func _add_clash(events: Array) -> float:
	var first: Array = []    # [t, world point]
	for ev in events:
		for imp in ev.get("impacts", []):
			if imp.get("by") == null or float(imp.get("peak", 0.0)) < CLASH_FORCE:
				continue
			var t := float(imp["t"])
			if not first.is_empty() and t > first[0][0] + 1e-4:
				continue
			if not first.is_empty() and t < first[0][0] - 1e-4:
				first.clear()
			var l: Array = imp["local"]
			first.append([t, _body_at(int(imp["body"]), roundi(t / dt)) * Vector3(l[0], l[1], l[2])])
	if first.is_empty():
		return -1.0
	var at := Vector3.ZERO
	for f in first:
		at += f[1]
	at /= first.size()
	var icon := _add("clash", first[0][0], first[0][0] + CLASH_TIME, self, at, Vector3.ZERO, CLASH_SIZE, Style.BUTTER, "")
	if not icon.is_empty():
		icon["spin_rate"] = 1.2
		icon["behind"] = CLASH_BEHIND
		# in the scene, not over it: the wrestlers stand in front of it
		var mat := (icon["mi"] as MeshInstance3D).material_override.duplicate() as ShaderMaterial
		mat.shader = load("res://icon_depth.gdshader")
		(icon["mi"] as MeshInstance3D).material_override = mat
	return first[0][0]


func _add_impacts(ev: Dictionary, p: String, events: Array, colour: Callable, clash: float) -> void:
	var daze := {}
	for imp in ev.get("impacts", []):
		if imp.get("by") == null or int(imp["by"]) >= events.size():
			continue
		var attacker: String = events[int(imp["by"])]["prefix"]
		var drain := float(imp.get("drain", HIT_MIN_DRAIN))
		var t := float(imp["t"])
		if drain < HIT_MIN_DRAIN:
			continue
		var k := clampf(drain / HARD_DRAIN, 0.0, 1.0)
		var l: Array = imp["local"]
		if absf(t - clash) > 0.06:
			_add("hit", t, t + lerpf(HIT_TIME.x, HIT_TIME.y, k), _bodies[int(imp["body"])],
				Vector3(l[0], l[1], l[2]), Vector3.ZERO, lerpf(HIT_SIZE.x, HIT_SIZE.y, k), colour.call(attacker), p)
		if imp.get("region") == "head" and drain >= DAZE_DRAIN:
			var t1 := t + 0.15 + lerpf(DAZE_TIME.x, DAZE_TIME.y, clampf((drain - DAZE_DRAIN) / (1.0 - DAZE_DRAIN), 0.0, 1.0))
			if not daze.is_empty() and t <= daze["t1"]:
				daze["t1"] = maxf(daze["t1"], t1)      # dazed again before it wore off
			else:
				daze = _add("daze", t + 0.15, t1, _bodies[_index[p + "head"]], _geom_pos(p + "head"),
					Vector3(0, float(_geoms[p + "head"]["size"][0]) + 0.16, 0), DAZE_SIZE, colour.call(attacker), p)
				if not daze.is_empty():
					daze["spin_rate"] = DAZE_SPIN


## The touch(es) that ended the bout: an X on the clay where it landed, and an
## arrow bobbing above it, until the end of the replay.
func _add_touchdowns(data: Dictionary, events: Array, colour: Callable) -> void:
	var result = data.get("result")
	# a time-out wasn't ended by a touch: a foot stepping outside the ring on the
	# last frame (the walk stages wander past the bales) isn't a fall
	if not result is Dictionary or result.get("truncated", false) or result.get("stalled", false):
		return
	var end := float(result["t"])
	for ev in events:
		var p: String = ev["prefix"]
		for tc in ev.get("touches", []):
			var t := float(tc["t"])
			if t < end - 2.5 * dt:
				continue
			var a: Array = tc["at"]
			var at := Vector3(a[0], 0.004, a[2])
			_add("touch_mark", t, INF, self, at, Vector3.ZERO, TOUCH_SIZE, colour.call(p), p)
			var arrow := _add("touch_arrow", t + 0.1, INF, self, at, Vector3(0, 0.05, 0), ARROW_SIZE, colour.call(p), p)
			if not arrow.is_empty():
				arrow["bob"] = 0.1
			break      # only the first


## A time-out (the episode hit its time limit, no fall) or a no-progress ending
## (goto_facing's "stalled"): an O under the hips where the wrestler got to, with
## the arrow above it, from the end on. A failed one (the stage's task_ok false:
## e.g. goto_facing ending too far from the spot; every stall) gets an X instead,
## both in FAIL_COLOR.
func _add_timeout(data: Dictionary, p: String, tint: Color) -> void:
	var result = data.get("result")
	if not result is Dictionary or not _index.has(p + "pelvis"):
		return
	var stalled: bool = result.get("stalled", false)
	if not (result.get("truncated", false) or stalled):
		return
	var failed: bool = stalled or (result.has("task_ok") and not bool(result["task_ok"]))
	var at := _body_at(_index[p + "pelvis"], _frames.size() - 1).origin
	_add_spot_marker(Vector3(at.x, 0, at.z), self, FAIL_COLOR if failed else tint, p, float(result["t"]),
		"touch_mark" if failed else "target_mark")


## Hands either side of the hips while the training assist is on.
func _add_holds(data: Dictionary, tint: Color, p: String) -> void:
	var a = data.get("assist")
	if not a is Dictionary:
		return
	var level: Array = a["level"]
	var on := func(f: int) -> bool:
		return f < level.size() and float(level[f]) > 0.0
	for s in _spans(_frames.size(), on):
		for side in [-1.0, 1.0]:
			var icon := _add("hold", s[0] * dt, s[1] * dt, _bodies[int(a["body"])], Vector3.ZERO, Vector3.ZERO,
				HOLD_SIZE, tint, p)
			if icon.is_empty():
				continue
			icon["assist"] = level
			icon["beside"] = side * HOLD_BESIDE
			# the art is a right hand, thumb on the left: mirror the left one
			icon["mirror"] = -1.0 if side < 0.0 else 1.0
			icon["tilt"] = side * HOLD_TILT


## A hand over the head pushing straight down while the stage presses the hips
## down, with the force beside it (_update_press).
func _add_press(data: Dictionary, tint: Color, p: String) -> void:
	var pr = data.get("press")
	if not pr is Dictionary or not _geoms.has(p + "head") or not _index.has(p + "pelvis"):
		return
	var force: Array = pr["force"]
	var on := func(f: int) -> bool:
		return f < force.size() and float(force[f]) > PRESS_MIN
	var top := float(_geoms[p + "head"]["size"][0])
	for s in _spans(_frames.size(), on, 0.15, 0.06):
		var icon := _add("press", s[0] * dt, s[1] * dt, _bodies[int(pr["body"])], _geom_pos(p + "head"),
			Vector3(0, top, 0), 1.0, tint, p)
		if icon.is_empty():
			continue
		icon["press"] = force
		icon["over"] = _bodies[_index[p + "pelvis"]]   # over the hips (where it pushes), at head height
		icon["tilt"] = -PI / 2.0       # the art pushes right: turned, it pushes down, palm under
	if press_label == null:
		press_label = Label3D.new()
		press_label.font = Style.font(800)
		press_label.font_size = 30
		press_label.pixel_size = 0.004
		press_label.modulate = tint.darkened(0.3)
		press_label.outline_size = 12
		press_label.outline_modulate = Style.PAPER
		press_label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		press_label.no_depth_test = true
		press_label.render_priority = 13
		press_label.outline_render_priority = 12
		press_label.visible = false
		add_child(press_label)


## The press label: beside (on screen) whichever press hand is showing.
func _update_press(t: float, cam: Camera3D) -> void:
	if press_label == null:
		return
	press_label.visible = false
	for icon in icons:
		if icon["use"] != "press" or not (icon["mi"] as Node3D).visible:
			continue
		var n := _sample(icon["press"], t, icon["t1"])
		var mi: Node3D = icon["mi"]
		var right := cam.global_transform.basis.x if cam else Vector3.RIGHT
		press_label.text = "%d N" % (roundi(n / 10.0) * 10)   # to the 10 N: steadier to read
		press_label.global_position = mi.global_position + right * (0.5 * mi.scale.x + 0.12)
		press_label.scale = Vector3.ONE * clampf(mi.scale.x / PRESS_SIZE.x, 0.0, 1.0)
		press_label.visible = true


## Looming hands over the head while the stage drives the wrestler (a lead-in:
## level 1; a hand-hold: the share of the action it takes over).
func _add_control(data: Dictionary, tint: Color, p: String) -> void:
	var c = data.get("control")
	if not c is Dictionary:
		return
	var level: Array = c["level"]
	var on := func(f: int) -> bool:
		return f < level.size() and float(level[f]) > 0.0
	for s in _spans(_frames.size(), on):
		var off: float = s[1] * dt
		for side in [-1.0, 1.0]:
			# held until faded: the fade, not the pop, is the handover
			var icon := _add("control", s[0] * dt, off + CONTROL_FADE, _bodies[int(c["body"])], Vector3.ZERO,
				Vector3(0, CONTROL_ABOVE, 0), CONTROL_SIZE, tint, p)
			if icon.is_empty():
				continue
			icon["beside"] = side * CONTROL_BESIDE
			icon["mirror"] = 1.0 if side < 0.0 else -1.0     # the art's fingers lean right
			icon["fade_from"] = off
			icon["level"] = level


## The stage's target. A goal (goto) gets a spot marker (a moving one, "goal", too); a walk command (vel,
## follow) gets the gliding pace arrow, plus the kick icon on a moving start.
## All in the gyoji's robe colour (Style.gyoji_robe, whether or not the gyoji
## is shown): the stage's ask, as the referee's.
func _add_target(data: Dictionary, robe: Color, p: String) -> void:
	var gl = data.get("goal")
	if gl is Dictionary:
		# a spot that moves (goto_opponent's hand-hold goal): the marker rides a
		# node moved to it each frame (_update_goal)
		_goal_at = gl["at"]
		goal_spot = Node3D.new()
		add_child(goal_spot)
		_add_spot_marker(Vector3.ZERO, goal_spot, robe, p)
		_update_goal(0.0)
	var tg = data.get("target")
	if not tg is Dictionary:
		return
	if not tg.has("follow"):
		var a: Array = tg["at"]
		_add_spot_marker(Vector3(a[0], 0, a[2]), self, robe, p)
		if tg.has("look"):
			_add_face_star(Vector3(a[0], 0, a[2]), Vector3(tg["look"][0], 0, tg["look"][2]), robe, p)
		return
	var v: Array = tg["vel"]
	var vel := Vector3(v[0], 0, v[2])
	var follow := int(tg["follow"])
	if vel.length() > 1e-3:
		_add_pace(vel, follow, robe)
	var k: Array = tg.get("kick", [0, 0, 0])
	var kick := Vector3(k[0], 0, k[2])
	if kick.length() > 1e-3:
		var icon := _add("kick", 0.0, KICK_TIME, _bodies[follow], Vector3.ZERO, Vector3.ZERO,
			lerpf(KICK_SIZE.x, KICK_SIZE.y, clampf(kick.length() / KICK_FULL, 0.0, 1.0)), robe, p)
		if not icon.is_empty():
			icon["trail"] = kick.normalized()


## An O on the clay at `at` and an arrow above it, flipped to point down at it,
## from `t0` (the whole replay by default). With `body` other than self, `at` is a world offset
## from that body (not turned with it), kept on the clay.
func _add_spot_marker(at: Vector3, body: Node3D, tint: Color, p: String, t0 := 0.0,
		mark_use := "target_mark") -> void:
	at.y = 0.004
	var mark := _add(mark_use, t0, INF, body, at, Vector3.ZERO, TARGET_SIZE, tint, p)
	# anchored on the art's top edge (where the arrow points), turned upside
	# down: the tip sits on the O's centre from any view, the arrow above it on
	# screen, bobbing up the screen
	var arrow := _add("target_arrow", t0 + 0.1, INF, body, at, Vector3.ZERO, ARROW_SIZE, tint, p)
	for icon in [mark, arrow]:
		if not icon.is_empty() and body != self:
			icon["follow"] = true
	if not arrow.is_empty():
		arrow["screen_bob"] = 0.08
		arrow["flip"] = true


## The facing target (goto_facing): a star where the gyoji's head goes when they
## stand on `look` facing the spot `at` (gyoji.gd post mode), FACE_STAR_OUT in
## front of it so it isn't inside the head, turned to face the wrestler's head
## (not the camera); depth tested, so the gyoji and wrestler can hide it.
func _add_face_star(at: Vector3, look: Vector3, tint: Color, p: String) -> void:
	var mat := _material("star", true)     # the floor shader: no camera-facing, depth tested
	var d := at - look
	if mat == null or d.length() < 0.05 or not _index.has(p + "head"):
		return
	var fwd := d.normalized()
	var head := look + Vector3(0, Style.GYOJI_HEAD.y, 0) + fwd * FACE_STAR_OUT
	var mi := MeshInstance3D.new()
	var q := QuadMesh.new()
	q.size = Vector2.ONE * FACE_STAR_SIZE
	mi.mesh = q
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.set_instance_shader_parameter("tint", tint)
	add_child(mi)
	face_star = {"mi": mi, "at": head, "head": _bodies[_index[p + "head"]]}


## Move the moving target's node to the replay's "goal" at t (between frames
## blended; where it has none, it stays where it last was).
func _update_goal(t: float) -> void:
	if goal_spot == null or _goal_at.is_empty():
		return
	var f := maxf(t, 0.0) / dt
	var i := clampi(int(f), 0, _goal_at.size() - 1)
	var j := mini(i + 1, _goal_at.size() - 1)
	var a = _goal_at[i]
	var b = _goal_at[j]
	if a == null and b == null:
		return
	if a == null or b == null:
		var c = b if a == null else a
		goal_spot.position = Vector3(c[0], 0, c[1])
		return
	goal_spot.position = Vector3(a[0], 0, a[1]).lerp(Vector3(b[0], 0, b[1]), f - i)


func _update_face_star() -> void:
	if face_star.is_empty():
		return
	var mi: MeshInstance3D = face_star["mi"]
	var at: Vector3 = face_star["at"]
	var to := (face_star["head"] as Node3D).global_position - at
	if to.length() < 1e-3:
		return
	# the quad's front (+Z) at their head, kept upright
	var up := Vector3.UP if absf(to.normalized().y) < 0.99 else Vector3.FORWARD
	mi.global_transform = Transform3D(Basis.looking_at(-to, up), at)


## The pace arrow: worked out here from the frames, so scrubbing works. Each
## glide starts PACE_AHEAD in front of the hips along `vel` and moves at `vel`
## until it's PACE_FAR further than that from the hips, or PACE_CYCLE is up.
func _add_pace(vel: Vector3, follow: int, tint: Color) -> void:
	var mat := _material(USES["pace"][0], true)
	if mat == null or _frames.is_empty():
		return
	var mi := MeshInstance3D.new()
	mi.mesh = _mesh(FLOOR)
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.set_instance_shader_parameter("tint", tint)
	mi.visible = false
	add_child(mi)
	var dir := vel.normalized()
	var starts: Array = []
	var anchors: Array = []
	for i in _frames.size():
		var hips := _body_at(follow, i).origin
		var t := i * dt
		if not starts.is_empty():
			var at: Vector3 = anchors[-1] + vel * (t - float(starts[-1]))
			var off := Vector2(at.x - hips.x, at.z - hips.z).length()
			if t - float(starts[-1]) < PACE_CYCLE and off < PACE_AHEAD + PACE_FAR:
				continue
		starts.append(t)
		anchors.append(hips + dir * PACE_AHEAD)
	pace = {"mi": mi, "vel": vel, "starts": starts, "anchors": anchors}


func _update_pace(t: float) -> void:
	if pace.is_empty():
		return
	var mi: MeshInstance3D = pace["mi"]
	var starts: Array = pace["starts"]
	var i := clampi(starts.bsearch(t, false) - 1, 0, starts.size() - 1)
	var t0: float = starts[i]
	var t1: float = starts[i + 1] if i + 1 < starts.size() else INF
	var fade := clampf((t - t0) / PACE_FADE.x, 0.0, 1.0) * clampf((t1 - t) / PACE_FADE.y, 0.0, 1.0)
	mi.visible = fade > 0.001
	if not mi.visible:
		return
	var vel: Vector3 = pace["vel"]
	var pos: Vector3 = pace["anchors"][i] + vel * (t - t0)
	# the art's tip is the plane's -Z edge, laid along the heading; the plane
	# turns about that axis to face the camera as well as it can (lying flat at
	# hip height it would be edge-on to a low camera)
	var dir := vel.normalized()
	var normal := Vector3.UP
	var cam := get_viewport().get_camera_3d()
	if cam:
		var to_cam := cam.global_position - pos
		var n := to_cam - dir * to_cam.dot(dir)
		if n.length() > 1e-3:
			normal = n.normalized()
	var b := Basis(normal.cross(-dir), normal, -dir).scaled(Vector3.ONE * PACE_SIZE)
	mi.global_transform = Transform3D(b, pos)
	mi.set_instance_shader_parameter("fade", fade)


## "!" over the head while a foot is at the bales.
func _add_alerts(data: Dictionary, p: String, tint: Color) -> void:
	if not (_index.has(p + "foot_l") and _index.has(p + "foot_r") and _geoms.has(p + "head")):
		return
	var fl: int = _index[p + "foot_l"]
	var fr: int = _index[p + "foot_r"]
	var edge: float = float(data["ring_radius"]) - EDGE
	var near := func(f: int) -> bool:
		var a: Array = _frames[f]["p"][fl]
		var b: Array = _frames[f]["p"][fr]
		return Vector2(a[0], a[2]).length() > edge or Vector2(b[0], b[2]).length() > edge
	for s in _spans(_frames.size(), near, SPAN_MERGE, SPAN_MIN):
		_add("alert", s[0] * dt, s[1] * dt, _bodies[_index[p + "head"]], _geom_pos(p + "head"),
			Vector3(0, float(_geoms[p + "head"]["size"][0]) + 0.06, 0), ALERT_SIZE, tint, p)


## A bird under a wrestler lifted off the clay: both feet up while the hips
## stay up too (a fall also lifts the feet, but drops the hips).
func _add_lifts(p: String, tint: Color) -> void:
	if not (_index.has(p + "foot_l") and _index.has(p + "foot_r") and _index.has(p + "pelvis")):
		return
	var fl: int = _index[p + "foot_l"]
	var fr: int = _index[p + "foot_r"]
	var pel: int = _index[p + "pelvis"]
	var feet := minf(float(_frames[0]["p"][fl][1]), float(_frames[0]["p"][fr][1]))
	var hips := float(_frames[0]["p"][pel][1])
	var lifted := func(f: int) -> bool:
		var ps: Array = _frames[f]["p"]
		return minf(float(ps[fl][1]), float(ps[fr][1])) > feet + LIFT and float(ps[pel][1]) > hips * LIFT_HIPS
	for s in _spans(_frames.size(), lifted, SPAN_MERGE, SPAN_MIN):
		var icon := _add("lift", s[0] * dt, s[1] * dt, _bodies[pel], Vector3.ZERO, Vector3.ZERO, LIFT_SIZE, tint, p)
		if not icon.is_empty():
			icon["ground"] = true
			icon["bob"] = 0.08
			icon["fly_with"] = pel


## Chevrons while one wrestler drives the other back, from the replay's
## per-frame "motion" rows (see sumo/replay.py).
func _add_drives(data: Dictionary, events: Array, colour: Callable) -> void:
	var fields: Array = data.get("motion_fields", [])
	if events.size() < 2 or not ("drive" in fields and "push" in fields):
		return
	var kd := fields.find("drive")
	var kp := fields.find("push")
	for i in 2:
		var me: Array = events[i].get("motion", [])
		var them: Array = events[1 - i].get("motion", [])
		var p: String = events[i]["prefix"]
		var q: String = events[1 - i]["prefix"]
		if me.is_empty() or me.size() != them.size() or not _index.has(p + "pelvis"):
			continue
		var speed := PackedFloat32Array()
		for row in me:
			speed.append(row[kd])
		var driving := func(f: int) -> bool:
			return me[f][kd] > DRIVE_SPEED and me[f][kp] > DRIVE_PUSH and them[f][kd] < 0.0
		for s in _spans(me.size(), driving, SPAN_MERGE, SPAN_MIN + 0.1):
			var icon := _add("drive", s[0] * dt, s[1] * dt, _bodies[_index[p + "pelvis"]], Vector3.ZERO,
				Vector3(0, 0.15, 0), DRIVE_SIZE, colour.call(p), p)
			if not icon.is_empty():
				icon["chase"] = _bodies[_index[q + "pelvis"]]
				icon["speed"] = speed


## One hook icon per hook, between the two legs touching, in the hooker's colour.
## The replay's leg-on-leg force is one number for both wrestlers (every leg / foot
## contact between them, summed), so who hooks whom is worked out from the legs
## (as kimarite.hookers, which names the trips): of the two legs nearest each other
## (knee to ankle), the hooker's has wrapped behind the other's, its ankle at least
## HOOK_PAST further along (from their hips toward the other's) than the point the
## legs touch, and HOOK_PAST further than the other ankle is past it (both past =
## legs crossed). Shin against shin, walking in, has neither. A hook must hold
## HOOK_MIN, gaps shorter than that bridged, so footsteps and a stuttering force
## can't flick it from one wrestler to the other.
func _add_trips(data: Dictionary, events: Array, colour: Callable) -> void:
	var fields: Array = data.get("motion_fields", [])
	if events.size() < 2 or not "leg" in fields:
		return
	var k := fields.find("leg")
	var force: Array = events[0].get("motion", [])
	var pre := [str(events[0]["prefix"]), str(events[1]["prefix"])]
	var knees := [[], []]     # per wrestler, per side: body index
	var ankles := [[], []]
	var hips := []
	for i in 2:
		if not _index.has(pre[i] + "pelvis"):
			return
		hips.append(int(_index[pre[i] + "pelvis"]))
		for side in ["l", "r"]:
			if not (_index.has(pre[i] + "shin_" + side) and _index.has(pre[i] + "foot_" + side)):
				return
			knees[i].append(int(_index[pre[i] + "shin_" + side]))
			ankles[i].append(int(_index[pre[i] + "foot_" + side]))
	var n := mini(force.size(), _frames.size())
	var who := PackedInt32Array()          # per frame: the hooker (0 / 1), or -1
	var spot := PackedVector3Array()       # per frame: between the touching legs
	for f in n:
		who.append(-1)
		spot.append(Vector3.ZERO)
		var best := INF
		var pair := [0, 0]
		var touch := PackedVector3Array([Vector3.ZERO, Vector3.ZERO])     # on 0's leg, on 1's
		for a in 2:
			for b in 2:
				var pts := Geometry3D.get_closest_points_between_segments(
					_body_at(knees[0][a], f).origin, _body_at(ankles[0][a], f).origin,
					_body_at(knees[1][b], f).origin, _body_at(ankles[1][b], f).origin)
				var dd := pts[0].distance_to(pts[1])
				if dd < best:
					best = dd
					pair = [a, b]
					touch = pts
		spot[f] = (touch[0] + touch[1]) * 0.5      # every frame: a hook's bridged gaps show here too
		if float(force[f][k]) <= TRIP_FORCE:
			continue
		var u := _body_at(hips[1], f).origin - _body_at(hips[0], f).origin
		u = Vector3(u.x, 0.0, u.z).normalized()
		# how far each ankle is past the other's leg, going from its own hips toward theirs
		var past0 := (_body_at(ankles[0][pair[0]], f).origin - touch[1]).dot(u)
		var past1 := (_body_at(ankles[1][pair[1]], f).origin - touch[0]).dot(-u)
		if past0 > HOOK_PAST and past0 - past1 > HOOK_PAST:
			who[f] = 0
		elif past1 > HOOK_PAST and past1 - past0 > HOOK_PAST:
			who[f] = 1
	for i in 2:
		# hooks shorter than HOOK_MIN are dropped and gaps shorter bridged (as the
		# kimarite count them); then, so one doesn't overlap the next as it fades,
		# hooks closer than TRIP_HOLD show as one
		var hooks: Array = []
		for s in _spans(n, func(f): return who[f] == i, HOOK_MIN, HOOK_MIN):
			if not hooks.is_empty() and (s[0] - hooks[-1][1]) * dt < TRIP_HOLD:
				hooks[-1][1] = s[1]
			else:
				hooks.append(s)
		for s in hooks:
			var icon := _add("trip", s[0] * dt, s[1] * dt + TRIP_HOLD, self, Vector3.ZERO, Vector3(0, 0.04, 0),
				TRIP_SIZE, colour.call(pre[i]), pre[i])
			if not icon.is_empty():
				icon["handle_to"] = _bodies[hips[i]]
				icon["spot"] = spot
				icon["spot_frames"] = [s[0], s[1] - 1]       # held at the last spot while it pops out


## A sparkle between the hands while both holds are inside the opponent's arms.
func _add_morozashi(data: Dictionary, events: Array, colour: Callable) -> void:
	var fields: Array = data.get("motion_fields", [])
	if not ("inside_l" in fields and "inside_r" in fields):
		return
	var kl := fields.find("inside_l")
	var kr := fields.find("inside_r")
	for ev in events:
		var me: Array = ev.get("motion", [])
		var p: String = ev["prefix"]
		if not _geoms.has(p + "hand_l"):
			continue
		for s in _spans(me.size(), func(f): return me[f][kl] == 1 and me[f][kr] == 1, SPAN_MERGE, SPAN_MIN):
			var icon := _add("morozashi", s[0] * dt, s[1] * dt, self, Vector3.ZERO, Vector3.ZERO,
				MOROZASHI_SIZE, colour.call(p), p)
			if not icon.is_empty():
				icon["between"] = [[_bodies[_index[p + "forearm_l"]], _geom_pos(p + "hand_l")],
					[_bodies[_index[p + "forearm_r"]], _geom_pos(p + "hand_r")]]
				icon["spin_rate"] = 1.5
				icon["pulse"] = true


## An anger mark on the left temple of a wrestler whose back is to a close
## opponent (chest forward, made level, pointing away from them), in the head's
## frame so it turns with the head.
func _add_back_turned(p: String, q: String, tint: Color) -> void:
	if not (_index.has(p + "chest") and _index.has(q + "pelvis") and _geoms.has(p + "head")):
		return
	var chest: int = _index[p + "chest"]
	var mine: int = _index[p + "pelvis"]
	var theirs: int = _index[q + "pelvis"]
	var back := func(f: int) -> bool:
		var fwd := _body_at(chest, f).basis.x
		var level := Vector2(fwd.x, fwd.z)
		var a := _body_at(mine, f).origin
		var b := _body_at(theirs, f).origin
		var to := Vector2(b.x - a.x, b.z - a.z)
		return level.length() > BACK_UPRIGHT and to.length() < BACK_NEAR \
			and level.normalized().dot(to.normalized()) < BACK_FACING
	var g: Dictionary = _geoms[p + "head"]
	var hq: Array = g["quat"]
	var xf := Transform3D(Basis(Quaternion(hq[0], hq[1], hq[2], hq[3])), _geom_pos(p + "head"))
	var dir := BACK_TEMPLE.normalized()
	var at := xf * (dir * float(g["size"][0]) * 1.1)     # just off the skin
	for s in _spans(_frames.size(), back, SPAN_MERGE, SPAN_MIN + 0.05):
		var icon := _add("back_turned", s[0] * dt, s[1] * dt, _bodies[_index[p + "head"]], at,
			Vector3.ZERO, BACK_SIZE, tint, p)
		if not icon.is_empty():
			icon["facing"] = xf.basis * dir      # body frame: faded out as this turns from the camera


## Droplets running down beside the head while effort (smoothed) is well above
## the level stamina recovers from; bigger the harder they work.
func _add_sweat(data: Dictionary) -> void:
	var w := maxi(1, roundi(SWEAT_SMOOTH / dt))
	for f in data.get("faces", []):
		var p: String = f["prefix"]
		var effort: Array = f.get("effort", [])
		if effort.is_empty() or not _geoms.has(p + "head"):
			continue
		var smooth := PackedFloat32Array()
		var sum := 0.0
		for i in effort.size():
			sum += float(effort[i]) - (float(effort[i - w]) if i >= w else 0.0)
			smooth.append(sum / mini(i + 1, w))
		var r := float(_geoms[p + "head"]["size"][0])
		for s in _spans(smooth.size(), func(i): return smooth[i] > SWEAT_EFFORT, SPAN_MERGE, SPAN_MIN):
			var icon := _add("sweat", s[0] * dt, s[1] * dt, _bodies[_index[p + "head"]], _geom_pos(p + "head"),
				Vector3(0, r * 0.5, 0), SWEAT_SIZE, Style.SKY, p)
			if not icon.is_empty():
				icon["effort"] = smooth
				icon["beside"] = r * 1.15


## The gunbai: over the winner's head, and held high over the ring, tilted
## toward the side the winner started from, under the guessed kimarite. The
## winner is meta "winner" (a wrestler index, from bout.py) if given, else the
## result, which is from wrestler A's point of view ("win" / "loss").
func _add_winner(data: Dictionary, prefixes: Array, colour: Callable) -> void:
	var result = data.get("result")
	var meta: Dictionary = data.get("meta", {})
	if not result is Dictionary or prefixes.size() < 2:
		return
	var p := ""
	if meta.get("winner") is float and int(meta["winner"]) < prefixes.size():
		p = prefixes[int(meta["winner"])]
	elif result.get("win") != result.get("loss"):
		p = prefixes[0] if result.get("win") else prefixes[1]
	if p == "" or not _geoms.has(p + "head"):
		return
	var t := float(result["t"])
	_add("winner", t, INF, _bodies[_index[p + "head"]], _geom_pos(p + "head"),
		Vector3(0, float(_geoms[p + "head"]["size"][0]) + 0.1, 0), WINNER_SIZE, colour.call(p), p)
	var kimarite = meta.get("kimarite")
	if kimarite is String and kimarite != "":
		var label := Label3D.new()
		label.text = kimarite.capitalize() + "?"
		label.font = Style.font(900)
		label.font_size = KIMARITE_SIZE
		label.pixel_size = KIMARITE_PIXEL
		label.modulate = colour.call(p)
		label.outline_modulate = Style.PAPER
		label.outline_size = 28
		label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		label.no_depth_test = true
		label.render_priority = 12
		label.outline_render_priority = 11
		label.vertical_alignment = VERTICAL_ALIGNMENT_BOTTOM
		label.visible = false
		add_child(label)
		# over the winner's gunbai (BOTTOM-anchored: its art's top ~0.89 x size up)
		var top := float(_geoms[p + "head"]["size"][0]) + 0.1 + WINNER_SIZE * 0.89 + 0.06
		icons.append({"mi": label, "use": "kimarite", "t0": t + 0.35, "t1": INF, "body": _bodies[_index[p + "head"]],
			"local": _geom_pos(p + "head"), "lift": Vector3(0, top, 0), "size": 1.0, "prefix": p})


func update(t: float) -> void:
	_update_pushes(t)
	_update_pace(t)
	_update_goal(t)
	_update_face_star()
	if hoop:
		hoop.update(t)
	if hint:
		hint.update(t)
	if stall:
		stall.update(t)
	var dazed := {}
	var won := {}
	var pressed := {}
	for icon in icons:
		if icon["use"] in ["daze", "winner"] and t >= icon["t0"] and t <= icon["t1"] + POP_OUT:
			(dazed if icon["use"] == "daze" else won)[icon["prefix"]] = true
		if icon["use"] == "press" and t >= icon["t0"] and t <= icon["t1"] + POP_OUT:
			pressed[icon["prefix"]] = true
	var cam := get_viewport().get_camera_3d()
	for icon in icons:
		var mi: GeometryInstance3D = icon["mi"]
		var use: String = icon["use"]
		var e := _envelope(t, icon["t0"], icon["t1"])
		if icon.has("ring"):
			# no pop: a quick fade in and out
			e = clampf((t - float(icon["t0"])) / RING_FADE.x, 0.0, 1.0) 				* clampf(1.0 - (t - float(icon["t1"])) / RING_FADE.y, 0.0, 1.0)
		if use == "alert" and won.has(icon["prefix"]):
			e = 0.0       # the gunbai says it all
		mi.visible = e > 0.001
		if not mi.visible:
			continue
		var size: float = icon["size"]
		var lift: Vector3 = icon["lift"]
		var fade := 1.0
		var spin := 0.0
		if icon.has("assist"):
			size *= lerpf(HOLD_MIN, 1.0, clampf(_sample(icon["assist"], t, icon["t1"]), 0.0, 1.0))
		if icon.has("press"):
			# bigger, and the palm further down onto the head, the harder it presses
			var k := clampf(_sample(icon["press"], t, icon["t1"]) / PRESS_FULL, 0.0, 1.0)
			size = lerpf(PRESS_SIZE.x, PRESS_SIZE.y, k)
			# the turned art's fingers reach ~0.18 x size under its centre
			lift.y += PRESS_ABOVE - PRESS_IN * k + 0.18 * size
		if icon.has("fade_from"):
			fade = clampf(1.0 - (t - float(icon["fade_from"])) / CONTROL_FADE, 0.0, 1.0)
		if icon.has("level"):     # sampled up to the handover, so it fades at its last size
			size *= lerpf(CONTROL_MIN, 1.0, clampf(_sample(icon["level"], t, float(icon["fade_from"])), 0.0, 1.0))
		if icon.has("tilt"):
			spin += float(icon["tilt"])
		if icon.has("force"):
			size *= lerpf(0.5, 1.0, clampf(_sample(icon["force"], t, icon["t1"]), 0.0, 1.0))
		if icon.has("bob"):
			lift.y += icon["bob"] * (0.5 + 0.5 * sin(TAU * 1.4 * t))
		if icon.has("spin_rate"):
			spin = t * float(icon["spin_rate"])
		if use == "alert" and dazed.has(icon["prefix"]):
			lift.y += DAZE_SIZE * 0.6      # stack above the spiral
		if use == "alert" and pressed.has(icon["prefix"]):
			lift.y += PRESS_SIZE.y * 0.9   # ... and above the pressing hand
		if icon.has("effort"):
			# a drop runs down beside the head, on whichever side faces the camera
			var k := clampf((_sample(icon["effort"], t, icon["t1"]) - SWEAT_EFFORT) / SWEAT_EFFORT, 0.0, 1.0)
			size *= lerpf(0.8, 1.3, k)
			var run := fmod((t - float(icon["t0"])) * 1.5, 1.0)
			lift.y -= run * 0.2
			fade = 1.0 - run * run
		if icon.has("beside") and cam:
			lift += cam.global_transform.basis.x * float(icon["beside"])
		if icon.has("facing") and cam:
			# drawn over everything: gone while its spot faces away, so it never sits on the face
			var b: Node3D = icon["body"]
			var to_cam := (cam.global_position - b.global_transform * (icon["local"] as Vector3)).normalized()
			fade *= smoothstep(-0.25, 0.2, (b.global_transform.basis * (icon["facing"] as Vector3)).normalized().dot(to_cam))
		if icon.has("pulse"):
			size *= 1.0 + 0.15 * sin(TAU * 2.5 * t)
		var body: Node3D = icon["body"]
		var pos := body.global_transform * (icon["local"] as Vector3)
		if icon.has("over"):
			var under: Vector3 = (icon["over"] as Node3D).global_position
			pos = Vector3(under.x, pos.y, under.z)
		if icon.has("between"):
			pos = Vector3.ZERO
			for pair in icon["between"]:
				pos += (pair[0] as Node3D).global_transform * (pair[1] as Vector3)
			pos /= (icon["between"] as Array).size()
		if icon.has("spot"):
			var fr: Array = icon["spot_frames"]
			pos = (icon["spot"] as PackedVector3Array)[clampi(int(round(t / dt)), fr[0], fr[1])]
		if icon.has("chase"):
			# behind the pusher, pointing (on screen) at the one being driven
			var target: Vector3 = (icon["chase"] as Node3D).global_position
			var away := Vector3(pos.x - target.x, 0, pos.z - target.z).normalized()
			lift += away * DRIVE_BEHIND
			size *= lerpf(0.8, 1.3, clampf((_sample(icon["speed"], t, icon["t1"]) - DRIVE_SPEED) / 0.75, 0.0, 1.0))
			if cam:
				var d := cam.unproject_position(target + Vector3(0, 0.15, 0)) - cam.unproject_position(pos + lift)
				spin = atan2(-d.x, -d.y)
		if icon.has("trail"):
			# behind the body along a world direction, pointing (on screen) along it
			var dir: Vector3 = icon["trail"]
			pos -= dir * KICK_BEHIND
			if cam:
				var d := cam.unproject_position(pos + dir) - cam.unproject_position(pos)
				spin = atan2(-d.y, d.x)       # the art points right
		var mirror: float = icon.get("mirror", 1.0)
		if icon.has("handle_to") and cam:
			# the art's handle is bottom left: mirror it when the hooker is right of the hook on screen
			var hx := cam.unproject_position((icon["handle_to"] as Node3D).global_position).x
			mirror = -1.0 if hx > cam.unproject_position(pos + lift).x else 1.0
		if icon.has("fly_with") and cam:
			# the art flies left: mirror it for rightward motion, then tilt it up / down
			var v := _velocity(int(icon["fly_with"]), t)
			if v.length() > LIFT_STILL:
				var d := cam.unproject_position(pos + v) - cam.unproject_position(pos)
				var ang := atan2(-d.y, absf(d.x))       # climb angle on screen, up = +
				if d.x > 0.0:
					mirror = -1.0
				spin = clampf(ang, -LIFT_TILT, LIFT_TILT) * (1.0 if d.x > 0.0 else -1.0)
		if icon.has("follow"):
			# a world offset from the body's position (not turned with it), on the clay
			pos = (icon["body"] as Node3D).global_position + (icon["local"] as Vector3)
			pos.y = 0.004
		if icon.has("flip"):
			spin += PI        # about its origin: a TOP-anchored icon then rises from it
		if icon.has("screen_bob") and cam:
			lift += cam.global_transform.basis.y * float(icon["screen_bob"]) * (0.5 + 0.5 * sin(TAU * 1.4 * t))
		if icon.has("skid"):
			_place_skid(icon, mi, t, size * e, fade)
			continue
		if icon.has("ground"):
			pos.y = 0.02
		if icon.has("behind") and cam:
			var away := pos - cam.global_position
			away.y = 0.0
			if away.length() > 1e-3:
				pos += away.normalized() * float(icon["behind"])
		if icon.has("along_arm") and cam:
			# in line with the forearm: the art's up runs elbow -> hand on screen, and
			# a lifted icon (grip) sits that far on past the hand rather than above it
			var elbow := body.global_position
			var arm := pos - elbow
			if arm.length() > 0.001:
				lift = arm.normalized() * lift.length()
			var d := cam.unproject_position(pos) - cam.unproject_position(elbow)
			# a forearm pointing at the camera has no screen direction: ease back upright
			spin = lerp_angle(0.0, atan2(-d.x, -d.y), clampf(d.length() / ARM_ON_SCREEN, 0.0, 1.0))
		mi.global_position = pos + lift
		mi.scale = Vector3.ONE * size * e
		if icon.has("point_to") and cam:
			var d := cam.unproject_position(icon["point_to"]) - cam.unproject_position(mi.global_position)
			spin = -deg_to_rad(REFEREE_TILT) * clampf(d.x / maxf(d.length(), 1.0) * 1.5, -1.0, 1.0)
		if mi is MeshInstance3D:
			mi.set_instance_shader_parameter("spin", spin)
			mi.set_instance_shader_parameter("fade", fade)
			if icon.has("ring"):
				mi.set_instance_shader_parameter("fade", fade * e)
				mi.scale = Vector3.ONE * size
				mi.set("value", _sample(icon["ring"], t, icon["t1"]))
			if icon.has("fly_with") or icon.has("mirror") or icon.has("handle_to"):
				mi.set_instance_shader_parameter("mirror", mirror)

	_update_press(t, cam)


## A foot_slip icon flat on the clay: the art's up (the plane's -Z) points the
## opposite way to the slide, its base just past the sole's edge on that side.
## The direction holds the last slide seen once the foot stops (popping out).
func _place_skid(icon: Dictionary, mi: GeometryInstance3D, t: float, size: float, fade: float) -> void:
	var vel: PackedVector2Array = icon["skid"]
	var f1 := clampi(int(float(icon["t1"]) / dt) - 1, 0, vel.size() - 1)
	var f := clampi(int(round(t / dt)), int(float(icon["t0"]) / dt), f1)
	var v := vel[f]
	while v.length() < 1e-4 and f > 0 and f > int(float(icon["t0"]) / dt):
		f -= 1
		v = vel[f]
	if v.length() < 1e-4:
		mi.visible = false
		return
	size *= lerpf(1.0, FOOT_SLIP_GROW, clampf((v.length() - FOOT_SLIP_SPEED) / (FOOT_SLIP_FULL - FOOT_SLIP_SPEED), 0.0, 1.0))
	var away := Vector3(-v.x, 0.0, -v.y).normalized()
	var body: Node3D = icon["body"]
	var b := body.global_transform.basis
	var half: Vector3 = icon["half"]
	# how far the sole box reaches along `away` from its centre, level
	var reach := absf(b.x.normalized().dot(away)) * half.x + absf(b.z.normalized().dot(away)) * half.z
	var centre := body.global_transform * (icon["local"] as Vector3)
	var pos := centre + away * (reach + FOOT_SLIP_GAP + 0.5 * size)
	pos.y = 0.004      # on the clay, as the other floor marks (soles sink in a few mm)
	var basis := Basis(Vector3.UP.cross(-away), Vector3.UP, -away).scaled(Vector3.ONE * size)
	mi.global_transform = Transform3D(basis, pos)
	mi.set_instance_shader_parameter("fade", fade)


## A body's world velocity at time t, from the frames over about +-0.06 s.
func _velocity(body: int, t: float) -> Vector3:
	var f := int(round(t / dt))
	var a := maxi(f - 3, 0)
	var b := mini(f + 3, _frames.size() - 1)
	if b <= a:
		return Vector3.ZERO
	return (_body_at(body, b).origin - _body_at(body, a).origin) / ((b - a) * dt)


## A per-frame value at time t, held at its last value inside [.., t1).
func _sample(values, t: float, t1: float) -> float:
	var f := clampf(t, 0.0, t1 - dt) / dt
	var i := clampi(int(f), 0, values.size() - 1)
	var j := mini(i + 1, values.size() - 1)
	var a: float = values[i]
	var b: float = values[j] if values[j] >= 0.0 else a
	return lerpf(a, b, f - i)


## 0 -> 1 with a little overshoot from t0, hold, then 1 -> 0 after t1.
func _envelope(t: float, t0: float, t1: float) -> float:
	if t < t0 or t > t1 + POP_OUT:
		return 0.0
	var a := t - t0
	var e := 1.0
	if a < POP_IN:
		var x := a / POP_IN - 1.0
		e = 1.0 + 2.70158 * x * x * x + 1.70158 * x * x      # ease-out-back
	if t > t1:
		var x := (t - t1) / POP_OUT
		e *= 1.0 - x * x
	return e


static func _mesh(anchor: int) -> PrimitiveMesh:
	if not _meshes.has(anchor):
		if anchor == FLOOR:
			var plane := PlaneMesh.new()
			plane.size = Vector2.ONE
			_meshes[anchor] = plane
		else:
			var q := QuadMesh.new()
			q.size = Vector2.ONE
			# bottom / corner / top: the art's bottom (and left) / top edge, inside the shader's pad, sits ~11% in
			var oy := 0.39 if anchor in [BOTTOM, CORNER] else -0.39 if anchor == TOP else 0.0
			q.center_offset = Vector3(0.39 if anchor == CORNER else 0.0, oy, 0)
			_meshes[anchor] = q
	return _meshes[anchor]


## The material for a piece of art (billboard, or flat on the floor), or null
## if that art isn't drawn yet.
static func _material(art: String, floor := false) -> ShaderMaterial:
	var key := art + ("/floor" if floor else "")
	if not _materials.has(key):
		var path := ProjectSettings.globalize_path("res://").path_join("../assets/icons/%s.png" % art).simplify_path()
		if not FileAccess.file_exists(path):
			return null       # not cached: picked up once the art exists
		var img := Image.load_from_file(path)
		# clear pixels take their edge colour, so filtering never pulls in their
		# (maybe black) rgb as a dark fringe
		img.fix_alpha_edges()
		img.generate_mipmaps()
		var m := ShaderMaterial.new()
		m.shader = load("res://icon_decal.gdshader" if floor else "res://icon.gdshader")
		m.set_shader_parameter("icon", ImageTexture.create_from_image(img))
		# states (daze, alert, gunbai...) draw over moments (grips, hits)
		# states (daze, alert, gunbai...) draw over moments (grips, hits), and the
		# arrows over the floor marks they point at (O / X)
		m.render_priority = 10 if art in ["hit", "whoosh", "hook"] else 12 if art == "arrow" else 11
		_materials[key] = m
	return _materials[key]
