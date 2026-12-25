extends Node3D
## Icons that call out what is happening in a bout. The art is the gray
## silhouettes in ../assets/icons (named for what they show; USES maps each use
## to its art). Icons are tinted by whoever is *doing* the thing, so it is
## always clear who grips / hits / lifts whom:
##
##   (grip)            no icon: the holding hand's outline glows white, the
##                     whiter the firmer the hold (grip_glow.gd)
##   pop               a thin ring popping out from a hand whose hold just tore
##                     away, growing and fading in POP_TIME; depth tested; gripper's colour.
##                     Also where a drill's helper moved or refused a hold (grip_ends "moved":
##                     the sticky belt took a flesh hold onto the belt, the gyoji's robe colour;
##                     "refused": the arm help's grip_allow let go of something else, red)
##   (hit)             no icon: 1-3 pellets in the hit wrestler's colour fly off
##                     the spot an impact landed (`hits`, for dust.gd hit()),
##                     more and faster for harder hits
##   clash             a star behind the first big contact of the bout (tachiai),
##                     past it from the camera, the wrestlers in front of it
##   daze              spins over the head after a head impact of DAZE_SMACK or
##                     more (the punch foul's line too); attacker's
##   knock             in place of the spiral after a head impact that drained
##                     face.gd KNOCK_DRAIN or more of stamina: a white hoop over
##                     the head with three stars on it, turning (knock_stars.gd),
##                     while the face shuts both eyes for face.gd KNOCK_SHUT;
##                     attacker's
##   foul              a punch foul (the replay's hand_strikes "kinjite"): a red
##                     do-not sign over the offender's head with a fist in it
##                     pulsing gently (do_not.gd), from the foul to the end; the
##                     fist in the offender's colour
##   alert             "!" over a wrestler with a foot at the bales; opponent's
##   (drive)           no icon: echoes of a wrestler driving the other back (moving
##                     at them, pushing, while they give ground): snapshots of the
##                     body every ECHO_GAP m, exterior silhouette only, near-white in
##                     their hue, fading fast (drive_echo.gd)
##   trip              a hook between the legs where one has wrapped behind the
##                     other's (held HOOK_MIN), one per hook, its handle toward the
##                     hooker (on screen); the hooker's colour (the one whose
##                     touching foot is off the clay, or sweeping; legs just
##                     bumping get none)
##   back_turned       an anger mark on the left temple of a wrestler who has
##                     turned their back on a close opponent, fading as that
##                     temple turns from the camera; their own colour
##   (morozashi)       no icon: while both holds are inside the opponent's arms
##                     the hands' grip glow pulses between white and the negative
##                     of the part held, or green on a grey one (grip_glow.gd)
##   lift              a flying bird under a wrestler with both feet off the
##                     clay (and hips up, so not a fall), flying (on screen) the
##                     way the hips are moving; the airborne one's colour
##   sweat             droplets running down beside the head while the effort
##                     is well above what stamina recovers from; water blue
##   touch_mark        where the touch that ended the bout landed: an X on the
##                     clay, drawn over everything; the toucher's colour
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
##   (speed)           the hips' m/s over the head, and the asked speed under it
##                     (speed_readout.gd, run)
##   (stall ring)      a no-progress ending (goto_facing's stall): an ink ring on
##                     the clay round the feet that red fills clockwise as the
##                     stall clock runs, full when it ends the episode (stall_ring.gd)
##   (reach ghosts)    where the policy asks each hand and foot to be: translucent
##                     hands and soles in the wrestler's colour, an ink line from the
##                     real one (reach_ghosts.gd; off by default, B toggles)
##   (planned footstep) recover's planned catch footstep (the footstep_plan / footstep_bonus terms):
##                     the planned foot's footprint at the re-aimed spot with its pay
##                     rings and a dashed line from the sole, then how it closed
##                     (landed: miss and pay; dropped: an X) (footstep_plan.gd)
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
##   drill_pass, drill_fail
##                     a strategy drill's verdict (the episode judged as the gate
##                     judges it: _verdict), from its end on: a green O over the
##                     dummy's head (the first prop) if the drill was passed, a red
##                     X if not (B down or out by the wrong finish, a time-out, A
##                     falling), so a felled dummy can still read "failed"
##   helped            a thumbs up by the verdict's top right corner (on screen) when any of the
##                     drill's helpers acted (the replay's "drill_help" "helped"), flipped to a
##                     thumbs down on a failed drill; the gyoji's robe colour
##   (drill helpers)   a drill's helpers while they act (drill_help.gd): the lift assist's
##                     chevrons over the dummy, the sticky belt's squiggles, dodge's charge
##                     lane, strike's beat targets, the weakened dummy's wobbly knees
##   weight            a lift episode's weight gauges beside both heads (weight_gauge.gd): the
##                     share of B's weight on their own feet, and A's honest carried share with
##                     the assist's stacked on it
##   carry             the carry rung's kg over the pair and A's balance under the load on the clay
##                     (carry_marks.gd: the loaded soles, A's own and the pair's extrapolated centre of mass)
##   flex              the dummy's strength under the difficulty's `strength` dial, a flex icon
##                     filled to it beside B's head (flex_gauge.gd), under the weight gauge on lifts
##   brace             the dummy's brace (strike, lift) as a rounded rectangle round B's hips,
##                     thicker and deeper the harder it rights them, an arrow the way (brace_frame.gd)
##   capture           a translucent footprint on the ground at each wrestler's
##                     capture point (CoM + CoM velocity / omega: where a step
##                     would stop the body), toes along their heading, from the
##                     replay's "faces" "balance" rows, fading in as the capture
##                     point strays from the centre of pressure (unbalanced);
##                     the wrestler's colour; not a drill's dummy's, but for pull's (pull, pull_still)
##   winner            the gunbai over the winner's head, with the guessed
##                     kimarite ("Yorikiri?") above it in the winner's colour
##                     (the ? because the guess can be wrong)
##
## Grips, impacts, touchdowns and the result come from the replay's "events" and
## "result", pushes from its "pushes" (older replays have none); alerts, lifts and sweat are worked out
## here from the frames, as are the feet's slides (`slides`), which aren't icons: the
## replay viewer hands them to the clay dust (dust.gd). Everything follows the replay clock, so pause / step /
## restart all work. Art that isn't in ../assets/icons is skipped.

const Style = preload("res://style.gd")
const HeightHoop = preload("res://height_hoop.gd")
const SpeedReadout = preload("res://speed_readout.gd")
const DriveEcho = preload("res://drive_echo.gd")
const HintArrow = preload("res://hint_arrow.gd")
const StallRing = preload("res://stall_ring.gd")
const FootstepPlan = preload("res://footstep_plan.gd")
const ReachGhosts = preload("res://reach_ghosts.gd")
const DrillHelp = preload("res://drill_help.gd")
const WeightGauge = preload("res://weight_gauge.gd")
const CarryMarks = preload("res://carry_marks.gd")
const FlexGauge = preload("res://flex_gauge.gd")
const BraceFrame = preload("res://brace_frame.gd")
const DoNot = preload("res://do_not.gd")
const KnockStars = preload("res://knock_stars.gd")
const Face = preload("res://face.gd")
const DohyoShape = preload("res://dohyo_shape.gd")

enum { BOTTOM, CENTER, FLOOR, CORNER, TOP }    # CORNER: the art's bottom-left corner
const USES := {
	"hit": ["hit", BOTTOM], "clash": ["star", CENTER], "daze": ["spiral", CENTER],
	"alert": ["exclamation", BOTTOM], "lift": ["flying", BOTTOM],
	"trip": ["hook", CENTER], "back_turned": ["angry", CENTER], "sweat": ["droplet", CENTER],
	"touch_mark": ["x", FLOOR],
	"target_mark": ["o", FLOOR], "target_arrow": ["arrow", TOP],
	"pace": ["arrow", FLOOR], "kick": ["push", CENTER], "press": ["push", CENTER], "hold": ["hold", CENTER],
	"control": ["control hand", CENTER],
	"winner": ["gunbai", BOTTOM], "referee": ["gunbai", BOTTOM],
	"drill_pass": ["o", CENTER], "drill_fail": ["x", CENTER], "helped": ["thumbs", CENTER],
}

const FOOT_SLIDE_SPEED := 0.3         # m/s: a grounded sole sliding faster than this kicks up dust
const FOOT_GROUND := 0.015            # m: a sole's lowest corner within this of the clay counts as grounded
const POP_TIME := 0.15                # s a torn-away hold's pop ring shows, fading out ...
const POP_GROW_TIME := 0.22           # ... while it grows at the pace of reaching POP_GROW in this long
const POP_GROW := 2.5                 # x the hand's radius (it is gone a little short of this)
const POP_LINE := 0.005               # m, the ring line's half width
const HIT_MIN_DRAIN := 0.01           # smaller bumps throw no pellets
const HARD_DRAIN := 0.3
const CLASH_FORCE := 1000.0           # N: the first opponent impact at least this hard
const CLASH_SIZE := 1.0
const CLASH_TIME := 0.3
const CLASH_BEHIND := 0.8             # m past the clash point, away from the camera (level)
const DAZE_SMACK := 800.0             # N: a head impact with this smacking force dazes (HitConfig.punch_foul)
const DAZE_FULL := 3200.0             # N: ... the longest at this (HitConfig.full_drain_head)
const DAZE_TIME := Vector2(1.2, 4.0)  # s, at DAZE_SMACK .. DAZE_FULL
const DAZE_SIZE := 0.3                # was 0.5
const DAZE_SPIN := -5.0               # rad/s
const KNOCK_ABOVE := 0.1              # m between the top of the head and the knock ring
const FOUL_SIZE := 0.42               # m across the do-not sign
const FOUL_ABOVE := 0.1               # m between the top of the head and the sign's bottom
const ALERT_SIZE := 0.5
const EDGE := 0.3                     # m: a foot this close inside the bales
const LIFT := 0.06                    # m: both feet this far above standing ...
const LIFT_HIPS := 0.85               # ... with the pelvis at least this share of its start height
const LIFT_SIZE := 0.5
const LIFT_TILT := deg_to_rad(60.0)   # the bird climbs / dives at most this steeply on screen
const LIFT_STILL := 0.15              # m/s: hips slower than this keep the bird level
const DRIVE_SPEED := 0.25            # m/s toward the opponent ...
const DRIVE_PUSH := 60.0              # ... while pushing them this hard (N) as they give ground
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
const TOUCH_SIZE := 0.4
const ARROW_SIZE := 0.45
const TARGET_SIZE := 0.5
const PACE_SIZE := 0.4
const CAPTURE_SIZE := 0.34            # m: the footprint art's square (a sole ~0.28 m inside its pad)
## its opacity, CAPTURE_FADE.x .. .y as the capture point lies CAPTURE_OFF.x .. .y m from
## the centre of pressure (the balance term the policy senses, cp - cop: ~0.2 m mid-bout,
## ~0.5 m and more in a fall); no foot down counts as the far end
const CAPTURE_FADE := Vector2(0.0, 1.0)
const CAPTURE_OFF := Vector2(0.15, 0.6)
const CAPTURE_SMOOTH := 0.1           # s: the offset averaged over this window (the CoP jumps as a foot lifts)
const CAPTURE_LIFT := 0.004           # m above the clay
const CAPTURE_AIR := 0.02             # x body weight: a foot carrying less is airborne (foot_prints.gd AIR)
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
const PASS_COLOR := Color("4fc46a")   # a passed drill's O (as height_hoop.gd's GOOD)
const VERDICT_SIZE := 0.45            # m, the drill's O / X over the dummy's head
const VERDICT_ABOVE := 0.12           # m between the top of the head and the icon's bottom
const VERDICT_OVER_CARRY := 0.32      # m more on the carry rung, clearing carry_marks.gd's kg label
const HELPED_SIZE := 0.3              # m, the thumbs over a helped drill's O / X ...
const HELPED_AT := Vector2(0.2, 0.2)  # ... its centre this far right / up (on screen) of the verdict's
const POP_IN := 0.14
const POP_OUT := 0.16

static var _materials := {}
static var _meshes := {}
static var _pop_material: ShaderMaterial

var dt := 0.02
var icons: Array = []   # {mi, use, t0, t1, body, local, lift, size, prefix, + per-use extras}
var slides: Array = []  # foot slides for the clay dust (dust.gd slide()): per slide, [t, at, vel, load] samples
var hits: Array = []    # impacts for the clay dust's hit pellets (dust.gd hit()): [t, at (world), out
                        # (away from the hit body), colour (the hit wrestler's), k (0..1, HARD_DRAIN)]
var clash_t := -1.0      # the tachiai: the first hard contact between the wrestlers (the clash star), -1 none
var win_touch := {}     # the bout-ending touch, for the clay dust's win ring (dust.gd win()): {t, at (world,
                        # on the clay), part (the geom), prefix (the loser's), colour (the winner's)}; {} none
var pushes: Array = []  # {node, t0, t1, body, at, dir, len}
var face_star := {}     # {mi, at (world), head (the wrestler's head node)}: goto_facing's facing target
var captures: Array = []  # {mi, at (per frame, world on the ground), fwd (per frame, flat unit)}
var pace := {}          # {mi, vel, starts (s), anchors (world)}: the walk stages' gliding arrow
var hoop: Node3D        # height_hoop.gd, if the replay asks for a hip height
var speed: Node3D       # speed_readout.gd, if the replay has a speed readout (run)
var echo: Node3D        # drive_echo.gd, if anyone drives the other back
var hint: Node3D        # hint_arrow.gd, if the stage gave a velocity hint
var stall: Node3D       # stall_ring.gd, if the stage has a no-progress ending
var footstep_plan: Node3D   # footstep_plan.gd, if recover planned a catch footstep
var reach: Node3D       # reach_ghosts.gd: where the hands and feet are asked to be (B toggles)
var drill_help: Node3D  # drill_help.gd, if a strategy drill's helpers acted
var weight: Node3D      # weight_gauge.gd, if a lift episode logged where B's weight is
var carry: Node3D       # carry_marks.gd, if a carry episode logged its kg and balance
var flex: Node3D        # flex_gauge.gd, if the drill's dummy was weakened by the difficulty
var brace: Node3D       # brace_frame.gd, if the dummy's brace was on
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
	var clash := _add_clash(events)
	clash_t = clash
	for ev in events:
		var p: String = ev["prefix"]
		_add_grips(ev, p, colour.call(p), Style.gyoji_robe(robe_skins))
		_add_impacts(ev, p, events, colour, clash)
		_add_foul(ev, p, colour.call(p))
	_add_touchdowns(data, events, colour)
	_find_win_touch(data, events, prefixes, colour)
	if not prefixes.is_empty():
		_add_timeout(data, prefixes[0], colour.call(prefixes[0]))
	_add_drives(data, events, colour)
	var feet := {}
	for f in data.get("faces", []):
		feet[f["prefix"]] = f.get("feet", [])
	for p in prefixes:
		_add_foot_slides(p, feet.get(p, []))
	# a drill's dummy has none, but for pull's (pull, pull_still), whose drawing forward over its feet is the point
	var help_meta = data.get("drill_help")
	var pull_drill: bool = help_meta is Dictionary and str(help_meta.get("type", "")) in ["pull", "pull_still"]
	for f in data.get("faces", []):
		var cp := str(f["prefix"])
		if cp in prefixes and (not Style.is_prop(data, cp) or pull_drill):
			_add_capture(data, cp, f.get("balance", []), f.get("feet", []), colour.call(cp))
	_add_trips(data, events, colour)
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
	_add_verdict(data)
	_add_pushes(data)
	if not prefixes.is_empty():
		_add_holds(data, colour.call(prefixes[0]), prefixes[0])
		_add_control(data, colour.call(prefixes[0]), prefixes[0])
		_add_press(data, Style.gyoji_robe(robe_skins), prefixes[0])
	if not prefixes.is_empty():
		var skins: Array = robe_skins
		_add_target(data, Style.gyoji_robe(skins), prefixes[0])
		var h := HeightHoop.new()
		# --no-hoop: leave out the asked-for hip-height hoops (the rest of the icons stay)
		if not OS.get_cmdline_user_args().has("--no-hoop") and h.setup(data, bodies, Style.gyoji_robe(skins)):
			add_child(h)
			hoop = h
		else:
			h.free()
		var sp := SpeedReadout.new()
		if sp.setup(data, bodies, Style.gyoji_robe(skins)):
			add_child(sp)
			speed = sp
		else:
			sp.free()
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
		var dh := DrillHelp.new()
		var dummy: String = str(data.get("props", [prefixes[0]])[0]) if not (data.get("props", []) as Array).is_empty() else opponent.call(prefixes[0])
		if dh.setup(data, bodies, Style.gyoji_robe(skins), prefixes[0], colour.call(dummy), colour.call(prefixes[0])):
			add_child(dh)
			drill_help = dh
		else:
			dh.free()
		var wg := WeightGauge.new()
		if wg.setup(data, bodies, Style.gyoji_robe(skins), colour.call(prefixes[0]), colour.call(dummy)):
			add_child(wg)
			weight = wg
		else:
			wg.free()
		var cm := CarryMarks.new()
		if cm.setup(data, bodies, colour.call(prefixes[0]), colour.call(dummy), _material("foot", true), _mesh(FLOOR)):
			add_child(cm)
			carry = cm
		else:
			cm.free()
		var fg := FlexGauge.new()
		if fg.setup(data, bodies, colour.call(dummy), weight != null):
			add_child(fg)
			flex = fg
		else:
			fg.free()
		var bf := BraceFrame.new()
		if bf.setup(data, bodies, Style.gyoji_robe(skins)):
			add_child(bf)
			brace = bf
		else:
			bf.free()
		var spm := FootstepPlan.new()
		if spm.setup(data, bodies, _material("foot", true), _material("x", true), _mesh(FLOOR), colour.call(prefixes[0])):
			add_child(spm)
			footstep_plan = spm
		else:
			spm.free()
	var rg := ReachGhosts.new()
	if rg.setup(data, bodies, _geoms, colour):
		rg.set_mode(0)     # (the viewer picks the mode: replay_viewer.gd reach_mode)
		add_child(rg)
		reach = rg
	else:
		rg.free()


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


## A pop at a hand whose hold was just torn away: a thin ring (pop_ring.gdshader)
## round the hand, growing quickly from the hand's size and fading out before it
## reaches POP_GROW times it, like a bubble bursting; in the scene, so bodies in
## front hide it. (The holds themselves show as the
## hand's outline glowing white: grip_glow.gd.)
func _add_grips(ev: Dictionary, p: String, tint: Color, robe: Color) -> void:
	for e in ev.get("grip_ends", []):
		var side := str(e["hand"])
		var hand: String = p + "hand_" + side
		var why := str(e.get("why"))
		if not why in ["break", "moved", "refused"] or not _geoms.has(hand):
			continue
		if _pop_material == null:
			_pop_material = ShaderMaterial.new()
			_pop_material.shader = load("res://pop_ring.gdshader")
			_pop_material.render_priority = 10       # with the moment icons
		var mi := MeshInstance3D.new()
		mi.mesh = _mesh(CENTER)
		mi.material_override = _pop_material
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		# a helper's doing: the sticky belt moving a hold onto the belt (robe), a helper's
		# grip_allow letting one go (red)
		mi.set_instance_shader_parameter("tint", robe if why == "moved" else FAIL_COLOR if why == "refused" else tint)
		mi.visible = false
		add_child(mi)
		var t0 := float(e["t"])
		icons.append({"mi": mi, "use": "pop", "t0": t0, "t1": t0 + POP_TIME, "body": _bodies[_index[p + "forearm_" + side]],
			"local": _geom_pos(hand), "lift": Vector3.ZERO, "size": float(_geoms[hand]["size"][0]), "prefix": p,
			"pop": true})


## The feet's slides of a replay without building its icons (clay_wear.gd reads
## earlier bouts' with this): as `slides` after setup().
static func foot_slides(data: Dictionary) -> Array:
	var ei = new()
	ei._frames = data["frames"]
	ei.dt = data["dt"]
	var names: Array = data["bodies"]
	for i in names.size():
		ei._index[names[i]] = i
	for g in data["geoms"]:
		ei._geoms[g["name"]] = g
	var feet := {}
	for f in data.get("faces", []):
		feet[f["prefix"]] = f.get("feet", [])
	for n in names:
		if str(n).ends_with("_pelvis"):
			var p := str(n).trim_suffix("pelvis")
			ei._add_foot_slides(p, feet.get(p, []))
	var out: Array = ei.slides
	ei.free()
	return out


## The feet's slides over the clay, for the dust (`slides`, fed to dust.gd by
## the replay viewer), worked out from the frames: the sole box's centre
## velocity (over +-2 frames, level), grounded = its lowest corner within
## FOOT_GROUND of the lowest any sole gets, and a slide while that is faster than
## FOOT_SLIDE_SPEED. Each frame of one gives a sample at the sole's leading edge
## (where it plows the clay), with the foot's load (the replay's per-frame
## "feet", body weights; 0.5 without them).
func _add_foot_slides(p: String, feet: Array) -> void:
	var n := _frames.size()
	if n < 5:
		return
	for k in 2:
		var name: String = p + "foot_" + ["l", "r"][k]
		if not _geoms.has(name) or not _index.has(name):
			continue
		var body := int(_index[name])
		var sole := _sole_track(name)
		var centre: PackedVector3Array = sole["centre"]
		var low: PackedFloat32Array = sole["low"]
		var ground: float = sole["ground"]
		var half: Vector3 = sole["half"]
		var vel := PackedVector3Array()
		for f in n:
			var a := maxi(f - 2, 0)
			var z := mini(f + 2, n - 1)
			var d := (centre[z] - centre[a]) / ((z - a) * dt)
			vel.append(Vector3(d.x, 0.0, d.z) if low[f] - ground < FOOT_GROUND else Vector3.ZERO)
		for span in _spans(n, func(f): return vel[f].length() > FOOT_SLIDE_SPEED, 0.1, 0.08):
			var samples := []
			for f in range(span[0], span[1]):
				var v := vel[f]
				if v.length() < 1e-4:
					continue
				var fwd := v.normalized()
				var b := _body_at(body, f).basis
				# how far the sole box reaches along the slide from its centre, level
				var reach := absf(b.x.normalized().dot(fwd)) * half.x + absf(b.z.normalized().dot(fwd)) * half.z
				var load := 0.5
				if f < feet.size() and (feet[f] as Array).size() >= 6:
					load = float(feet[f][3 * k])
				samples.append([f * dt, centre[f] + fwd * reach, v, load])
			if not samples.is_empty():
				slides.append(samples)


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
			var xf := _body_at(int(imp["body"]), roundi(t / dt))
			var off := xf.basis * Vector3(l[0], l[1], l[2])
			hits.append([t, xf.origin + off, off, colour.call(p), k])
		var smack := float(imp.get("peak", 0.0))      # impacts' peak is their smacking force
		var knock := drain >= Face.KNOCK_DRAIN
		if imp.get("region") == "head" and (smack >= DAZE_SMACK or knock):
			var t1 := t + 0.15 + lerpf(DAZE_TIME.x, DAZE_TIME.y, clampf((smack - DAZE_SMACK) / (DAZE_FULL - DAZE_SMACK), 0.0, 1.0))
			var on: bool = not daze.is_empty() and t <= daze["t1"]
			if on and (daze["use"] == "knock" or not knock):
				daze["t1"] = maxf(daze["t1"], t1)      # dazed again before it wore off
				continue
			if on:
				daze["t1"] = t                         # the spiral gives way to the stars
			var head: float = _geoms[p + "head"]["size"][0]
			daze = _add_knock(t + 0.15, t1, p, head, colour.call(attacker)) if knock else {}
			if daze.is_empty():
				daze = _add("daze", t + 0.15, t1, _bodies[_index[p + "head"]], _geom_pos(p + "head"),
					Vector3(0, head + 0.16, 0), DAZE_SIZE, colour.call(attacker), p)
				if not daze.is_empty():
					daze["spin_rate"] = DAZE_SPIN


## The knock ring over `p`'s head (radius `head`) from t0 to t1, or {} if the
## star art isn't drawn.
func _add_knock(t0: float, t1: float, p: String, head: float, tint: Color) -> Dictionary:
	var star := _material(USES["clash"][0])
	if star == null:
		return {}
	var ring := KnockStars.new()
	ring.visible = false
	add_child(ring)
	ring.setup(star, _mesh(CENTER), tint)
	var icon := {"mi": ring, "use": "knock", "t0": t0, "t1": t1, "body": _bodies[_index[p + "head"]],
		"local": _geom_pos(p + "head"), "lift": Vector3(0, head + KNOCK_ABOVE, 0), "size": 0.0, "prefix": p}
	icons.append(icon)
	return icon


## A punch foul (sumo/strikes.py: a fist on the head past HitConfig.punch_foul;
## at most one per wrestler, and it ends the bout): a do-not sign with a fist in
## it over the offender's head, from the strike to the end of the replay.
func _add_foul(ev: Dictionary, p: String, tint: Color) -> void:
	if not _geoms.has(p + "head"):
		return
	for s in ev.get("hand_strikes", []):
		if not s.get("kinjite", false):
			continue
		var art := _material("punch")
		if art == null:
			return
		var t := float(s["t0"])
		var sign := DoNot.new()
		sign.visible = false
		add_child(sign)
		sign.setup(art, _mesh(CENTER), tint, t)
		icons.append({"mi": sign, "use": "foul", "t0": t, "t1": INF, "body": _bodies[_index[p + "head"]],
			"local": _geom_pos(p + "head"),
			"lift": Vector3(0, float(_geoms[p + "head"]["size"][0]) + FOUL_ABOVE + 0.5 * FOUL_SIZE, 0),
			"size": FOUL_SIZE, "prefix": p})
		return


## The sign's place and pulse at time t; over a spiral (or knock ring) if they're dazed too.
func _update_foul(icon: Dictionary, t: float, dazed: Dictionary) -> void:
	var sign: Node3D = icon["mi"]
	var e := _envelope(t, icon["t0"], icon["t1"])
	sign.visible = e > 0.001
	if not sign.visible:
		return
	var lift: Vector3 = icon["lift"]
	if dazed.has(icon["prefix"]):
		lift.y += DAZE_SIZE * 0.6
	sign.global_position = (icon["body"] as Node3D).global_transform * (icon["local"] as Vector3) + lift
	sign.scale = Vector3.ONE * float(icon["size"]) * e
	sign.pulse(t)


## The touch that ended the bout: an X on the clay where it landed, until the end
## of the replay.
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
	var failed: bool = stalled or (result.has("task_ok") and not bool(result["task_ok"])) or _verdict(data) == 0
	var at := _body_at(_index[p + "pelvis"], _frames.size() - 1).origin
	_add_spot_marker(Vector3(at.x, 0, at.z), self, FAIL_COLOR if failed else tint, p, float(result["t"]),
		"touch_mark" if failed else "target_mark")


## The episode judged as the gate judges it: 1 passed, 0 failed, -1 unknown. Live
## replays say it in meta "success"; others in the result's "success" (replay.py);
## older drill replays only by the result's "win".
func _verdict(data: Dictionary) -> int:
	var meta: Dictionary = data.get("meta", {})
	var result = data.get("result")
	if meta.has("success"):
		return 1 if bool(meta["success"]) else 0
	if not result is Dictionary:
		return -1
	if result.has("success"):
		return 1 if bool(result["success"]) else 0
	if result.has("slot"):
		return 1 if bool(result.get("win", false)) else 0
	return -1


## A strategy drill's verdict (its result has a "slot") or a carry rung episode's
## (carry, hold, pickup: meta "stage" carry, or, where a script left that out, the
## result's "carried" and "drop", Carry's own): an O or X over the dummy's head (the
## first prop) from the episode's end on.
func _add_verdict(data: Dictionary) -> void:
	var result = data.get("result")
	var props: Array = data.get("props", [])
	var carry: bool = str(data.get("meta", {}).get("stage", "")) == "carry" or (result is Dictionary and result.has("carried") and result.has("drop"))
	if not result is Dictionary or not (result.has("slot") or carry) or props.is_empty():
		return
	var v := _verdict(data)
	var p := str(props[0])
	if v < 0 or not _geoms.has(p + "head"):
		return
	# over a carry's kg label (carry_marks.gd, its centre ABOVE 0.3 m over the higher head)
	var r := float(_geoms[p + "head"]["size"][0]) + (VERDICT_OVER_CARRY if carry else 0.0)
	_add("drill_pass" if v == 1 else "drill_fail", float(result["t"]), INF, _bodies[_index[p + "head"]],
		_geom_pos(p + "head"), Vector3(0, r + VERDICT_ABOVE + 0.5 * VERDICT_SIZE, 0), VERDICT_SIZE,
		PASS_COLOR if v == 1 else FAIL_COLOR, p)
	# a helped episode's thumbs over its corner (drill_help.gd `helped`: any help acted), in the robe colour
	var dh = data.get("drill_help")
	if dh is Dictionary and bool(dh.get("helped", false)):
		var skins: Array = []
		for q in data.get("looks", {}).keys():
			if not Style.is_prop(data, str(q)):
				skins.append(data["looks"][q]["skin"])
		var icon := _add("helped", float(result["t"]), INF, _bodies[_index[p + "head"]], _geom_pos(p + "head"),
			Vector3(0, r + VERDICT_ABOVE + 0.5 * VERDICT_SIZE + HELPED_AT.y * VERDICT_SIZE / 0.45, 0), HELPED_SIZE,
			Style.gyoji_robe(skins), p)
		if not icon.is_empty():
			icon["beside"] = HELPED_AT.x * VERDICT_SIZE / 0.45
			if v == 0:      # a failed drill's thumbs down: flipped top to bottom (mirrored, then turned half round)
				icon["mirror"] = -1.0
				icon["flip"] = true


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


## The capture-point footprint: the "balance" rows are in the wrestler's
## heading frame (SumoEnv._radar_rows: x forward, y left, m from the waist root;
## capture point at [2], [3]), so each frame's is put back in the world from the
## pelvis there, then dropped onto the ground under it. The art is a left foot,
## mirrored to a right one by `_capture_sides`.
func _add_capture(data: Dictionary, p: String, rows: Array, feet: Array, tint: Color) -> void:
	var mat := _material("foot", true)
	if mat == null or rows.size() != _frames.size() or not _index.has(p + "pelvis"):
		return
	var pelvis: int = _index[p + "pelvis"]
	var dohyo := DohyoShape.in_replay(data)
	var at: Array = []
	var fwd: Array = []
	var off: Array = []
	for i in rows.size():
		var row: Array = rows[i]
		var o := CAPTURE_OFF.y
		if row.size() >= 7 and float(row[6]) > 0.5:
			o = Vector2(float(row[2]) - float(row[4]), float(row[3]) - float(row[5])).length()
		off.append(o)
		var xf := _body_at(pelvis, i)
		var f := Vector3(xf.basis.x.x, 0.0, xf.basis.x.z)
		f = f.normalized() if f.length() > 1e-4 else (fwd[-1] if not fwd.is_empty() else Vector3.RIGHT)
		var left := Vector3.UP.cross(f)          # MuJoCo +y (left) is Godot -z
		var pos := xf.origin + f * float(row[2]) + left * float(row[3]) if row.size() >= 4 else xf.origin
		pos.y = (DohyoShape.ground_y(pos.x, pos.z) if dohyo else 0.0) + CAPTURE_LIFT
		at.append(pos)
		fwd.append(f)
	var mi := MeshInstance3D.new()
	mi.mesh = _mesh(FLOOR)
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.set_instance_shader_parameter("tint", tint)
	add_child(mi)
	var fade: Array = []
	var half := int(round(0.5 * CAPTURE_SMOOTH / dt))
	for i in off.size():
		var sum := 0.0
		var lo := maxi(0, i - half)
		var hi := mini(off.size() - 1, i + half)
		for j in range(lo, hi + 1):
			sum += float(off[j])
		var k := smoothstep(CAPTURE_OFF.x, CAPTURE_OFF.y, sum / (hi - lo + 1))
		fade.append(lerpf(CAPTURE_FADE.x, CAPTURE_FADE.y, k))
	captures.append({"mi": mi, "at": at, "fwd": fwd, "fade": fade,
		"right": _capture_sides(feet, rows.size())})


## Per frame, whether the capture footprint is the right foot: the foot in the
## air (the one about to step); both in the air, it stays as it was; both down,
## the foot opposite the last one that was in the air alone (the next to step).
## No "feet" rows: a left foot throughout.
func _capture_sides(feet: Array, n: int) -> Array:
	var out: Array = []
	var shown := false
	var last_air := true            # so both down from the start shows a left foot
	for i in n:
		var row: Array = feet[i] if i < feet.size() else []
		if row.size() >= 6:
			var air_l := float(row[0]) < CAPTURE_AIR
			var air_r := float(row[3]) < CAPTURE_AIR
			if air_l != air_r:
				shown = air_r
				last_air = air_r
			elif not air_l:
				shown = not last_air
		out.append(shown)
	return out


func _update_captures(t: float) -> void:
	for c in captures:
		var at: Array = c["at"]
		var fwd: Array = c["fwd"]
		var f := clampf(t / dt, 0.0, at.size() - 1.0)
		var i0 := int(floor(f))
		var i1 := mini(i0 + 1, at.size() - 1)
		var pos: Vector3 = (at[i0] as Vector3).lerp(at[i1], f - i0)
		var dir: Vector3 = (fwd[i0] as Vector3).slerp(fwd[i1], f - i0) if (fwd[i0] as Vector3).dot(fwd[i1]) > -0.99 else fwd[i1]
		# the art's toes are the plane's -Z edge, laid along the heading
		# (the left foot's art seen from above; its x flipped, a right foot)
		var side := -1.0 if c["right"][int(round(f))] else 1.0
		var b := Basis(Vector3.UP.cross(-dir) * side, Vector3.UP, -dir).scaled(Vector3.ONE * CAPTURE_SIZE)
		var mi: MeshInstance3D = c["mi"]
		mi.global_transform = Transform3D(b, pos)
		var a := lerpf(float(c["fade"][i0]), float(c["fade"][i1]), f - i0)
		mi.visible = a > 0.005
		mi.set_instance_shader_parameter("fade", a)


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


## Echoes while one wrestler drives the other back (drive_echo.gd), from the
## replay's per-frame "motion" rows (see sumo/replay.py).
func _add_drives(data: Dictionary, events: Array, colour: Callable) -> void:
	var fields: Array = data.get("motion_fields", [])
	if events.size() < 2 or not ("drive" in fields and "push" in fields):
		return
	var kd := fields.find("drive")
	var kp := fields.find("push")
	var drives: Array = []
	for i in 2:
		var me: Array = events[i].get("motion", [])
		var them: Array = events[1 - i].get("motion", [])
		var p: String = events[i]["prefix"]
		if me.is_empty() or me.size() != them.size() or not _index.has(p + "pelvis"):
			continue
		var driving := func(f: int) -> bool:
			return me[f][kd] > DRIVE_SPEED and me[f][kp] > DRIVE_PUSH and them[f][kd] < 0.0
		var spans := _spans(me.size(), driving, SPAN_MERGE, SPAN_MIN + 0.1)
		if not spans.is_empty():
			drives.append({"prefix": p, "colour": colour.call(p), "pelvis": _index[p + "pelvis"], "spans": spans})
	if drives.is_empty():
		return
	var de := DriveEcho.new()
	add_child(de)
	if de.setup(drives, _frames.size(), data["geoms"], _body_at, dt, _bodies):
		echo = de
	else:
		de.queue_free()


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


## The winner's prefix ("" none: a one-wrestler replay, a draw, no result):
## meta "winner" (a wrestler index, from bout.py) if given, else the result,
## which is from wrestler A's point of view ("win" / "loss").
func _winner(data: Dictionary, prefixes: Array) -> String:
	var result = data.get("result")
	var meta: Dictionary = data.get("meta", {})
	if not result is Dictionary or prefixes.size() < 2:
		return ""
	if meta.get("winner") is float and int(meta["winner"]) < prefixes.size():
		return prefixes[int(meta["winner"])]
	if result.get("win") != result.get("loss"):
		return prefixes[0] if result.get("win") else prefixes[1]
	return ""


## The touch that ended the bout (the loser's first one in the last frames, as
## _add_touchdowns marks), for the dust's win ring in the winner's colour.
func _find_win_touch(data: Dictionary, events: Array, prefixes: Array, colour: Callable) -> void:
	win_touch = {}
	var result = data.get("result")
	var w := _winner(data, prefixes)
	if w == "" or result.get("truncated", false) or result.get("stalled", false):
		return
	var end := float(result["t"])
	for ev in events:
		var p: String = ev["prefix"]
		if p == w:
			continue
		for tc in ev.get("touches", []):
			var t := float(tc["t"])
			if t < end - 2.5 * dt:
				continue
			var a: Array = tc["at"]
			win_touch = {"t": t, "at": Vector3(a[0], 0.0, a[2]), "part": str(tc.get("part", "")),
				"prefix": p, "colour": colour.call(w)}
			return


## The gunbai: over the winner's head, and held high over the ring, tilted
## toward the side the winner started from, under the guessed kimarite
## (the winner: _winner).
func _add_winner(data: Dictionary, prefixes: Array, colour: Callable) -> void:
	var p := _winner(data, prefixes)
	if p == "" or not _geoms.has(p + "head"):
		return
	var t := float(data["result"]["t"])
	var meta: Dictionary = data.get("meta", {})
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
	_update_captures(t)
	_update_goal(t)
	_update_face_star()
	if hoop:
		hoop.update(t)
	if speed:
		speed.update(t)
	if echo:
		echo.update(t)
	if hint:
		hint.update(t)
	if stall:
		stall.update(t)
	if footstep_plan:
		footstep_plan.update(t)
	if reach:
		reach.update(t)
	if drill_help:
		drill_help.update(t)
	if weight:
		weight.update(t)
	if carry:
		carry.update(t)
	if flex:
		flex.update(t)
	if brace:
		brace.update(t)
	var dazed := {}
	var won := {}
	var pressed := {}
	var fouled := {}
	for icon in icons:
		if icon["use"] in ["daze", "knock", "winner"] and t >= icon["t0"] and t <= icon["t1"] + POP_OUT:
			(won if icon["use"] == "winner" else dazed)[icon["prefix"]] = true
		if icon["use"] == "press" and t >= icon["t0"] and t <= icon["t1"] + POP_OUT:
			pressed[icon["prefix"]] = true
		if icon["use"] == "foul" and t >= icon["t0"]:
			fouled[icon["prefix"]] = true
	var cam := get_viewport().get_camera_3d()
	for icon in icons:
		if icon["use"] == "foul":
			_update_foul(icon, t, dazed)
			continue
		if icon["use"] == "knock":
			var at: Vector3 = (icon["body"] as Node3D).global_transform * (icon["local"] as Vector3) + icon["lift"]
			(icon["mi"] as KnockStars).update(at, _envelope(t, icon["t0"], icon["t1"]), t, cam)
			continue
		var mi: GeometryInstance3D = icon["mi"]
		var use: String = icon["use"]
		if icon.has("pop"):
			_update_pop(icon, t)
			continue
		var e := _envelope(t, icon["t0"], icon["t1"])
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
		if use == "alert" and fouled.has(icon["prefix"]):
			lift.y += FOUL_ABOVE + FOUL_SIZE - 0.04   # ... and above the do-not sign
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
		if icon.has("ground"):
			pos.y = 0.02
		if icon.has("behind") and cam:
			var away := pos - cam.global_position
			away.y = 0.0
			if away.length() > 1e-3:
				pos += away.normalized() * float(icon["behind"])
		mi.global_position = pos + lift
		mi.scale = Vector3.ONE * size * e
		if icon.has("point_to") and cam:
			var d := cam.unproject_position(icon["point_to"]) - cam.unproject_position(mi.global_position)
			spin = -deg_to_rad(REFEREE_TILT) * clampf(d.x / maxf(d.length(), 1.0) * 1.5, -1.0, 1.0)
		if mi is MeshInstance3D:
			mi.set_instance_shader_parameter("spin", spin)
			mi.set_instance_shader_parameter("fade", fade)
			if icon.has("fly_with") or icon.has("mirror") or icon.has("handle_to"):
				mi.set_instance_shader_parameter("mirror", mirror)

	_update_press(t, cam)


## A pop ring at time t: its radius eases out from the hand's toward POP_GROW
## times it (over POP_GROW_TIME) while it fades over the shorter POP_TIME, so it is
## gone a little short of full size; the line stays POP_LINE thick.
func _update_pop(icon: Dictionary, t: float) -> void:
	var mi: MeshInstance3D = icon["mi"]
	var k := (t - float(icon["t0"])) / POP_TIME
	mi.visible = k >= 0.0 and k < 1.0
	if not mi.visible:
		return
	var g := minf((t - float(icon["t0"])) / POP_GROW_TIME, 1.0)
	var grow := 1.0 - pow(1.0 - g, 3.0)
	var r := float(icon["size"]) * lerpf(1.0, POP_GROW, grow)
	var quad := 2.0 * r * 1.15          # the line sits ~0.87 of the way out (pop_ring.gdshader)
	mi.global_position = (icon["body"] as Node3D).global_transform * (icon["local"] as Vector3)
	mi.scale = Vector3.ONE * quad
	mi.set_instance_shader_parameter("width", POP_LINE / (0.5 * quad))
	mi.set_instance_shader_parameter("fade", 1.0 - k * k)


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
		# states (daze, alert, gunbai...) draw over moments (grips, hits), the
		# arrows over the floor marks they point at (O / X), and a drill's verdict
		# (an O / X standing up) over everything, the gunbai and kimarite included:
		# with no depth test, equal priorities swap order with camera distance
		m.render_priority = 10 if art in ["hit", "hook"] else 12 if art == "arrow" else \
			13 if art in ["o", "x"] and not floor else 11
		if floor and Style.outline_over():
			m.render_priority = -115    # under the bodies' lines along the clay (outline_through.gdshader)
		if art in ["o", "x"] and not floor:
			m.set_shader_parameter("outline", 0.0)    # the drill verdict: flat, no paper outline
		_materials[key] = m
	return _materials[key]
