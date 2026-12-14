extends Control
## A flat front view of a wrestler standing with arms at their sides, as
## stamina gauges. Every body part is a capsule (the head a disc) that fills
## from the bottom with the stamina of the joint that moves it: neck -> head,
## shoulder -> upper arm, elbow -> forearm, hip -> thigh, knee -> shin,
## ankle -> foot, and the trunk's three capsules as on the body: lumbar ->
## abdomen, thoracic -> chest. A part shows its most tired muscle group, the one
## that limits it. The mawashi (the pelvis, which no joint moves) fills with
## body stamina instead, in the belt's colour, since it is the whole wrestler's
## slow pool rather than one part's. The wrestler faces us, so their left side
## is on our right.
## Hover a part for its number. A part that is draining faster than a slow
## rate pulses lighter, harder the faster it drains.
##
## With the policy's actions (the replay's "train" log, the learner's card
## only): each limb's and the head's outline goes from a light shade of the
## wrestler's card colour to white with that effector's effort; a hand icon at
## the end of each arm (assets/hands, open 0 .. closed 4) shows its grip
## command, its outline white while the hand actually holds something (the
## low-effort shade otherwise). Strain (the replay's "strain", both cards): each part's
## outline turns toward STRAIN as its most strained joint's applied torque nears what its
## muscles can give right now (their angle, speed and fatigue: muscles.py
## MuscleModel.strain), from STRAIN_FROM to fully at STRAIN_FULL, then on to the
## fail red STRAIN_OVER past it (by STRAIN_PAST: torque lagging a limit that just fell), averaged over
## STRAIN_WINDOW so a target's jump doesn't flash it; a part whose effort is held under
## full only gets there if its drive share is past STRAIN_FROM. And a pad under the feet (dir_pad.gd) shows the walk command: up =
## forward, left / right = sideways, as if seen from above and behind the
## wrestler, and the curved arrows the turn; the chevron in its middle fills with how far the
## forward command goes past +1 toward GaitParams.c_top (the gait's jog; replays from before
## 2026-11-24 had a sprint action, A_SPRINT, shown there instead). A small side-on figure left of the
## knees (crouch_figure.gd) crouches to the hip height asked for (A_HEIGHT, on
## the replay's "height_base" if it has one).
##
## Right of the left knee, two radar dials (radar_dial.gd): the dohyo and, below
## it, balance (centre of mass and capture point over the centre of pressure),
## if the replay has "ring" / "balance".
##
## Under the feet, above the walk pad, the soles seen from above with their
## centres of pressure (foot_prints.gd), if the replay has "feet".
##
## In the head, if a multi-expert policy drove this wrestler (the replay's "gate" rows,
## sumo/moe_policy.py; set_gate): one dot where the gate's weights balance, like the centre dot of
## gate_view.gd's dial (expert 1 at the top, clockwise), its offset scaled by GATE_GAIN (the soft
## gate keeps the true centre near the middle) and kept inside the head. Near white in the middle,
## it takes on the hue of the experts it leans toward (gate_view.gd's colours run round the wheel
## in corner order, so its direction is a hue) as it nears the edge; a trail of GATE_TRAIL_S shrinks
## away behind it, unbroken, the two at GATE_ALPHA. Hovering the head adds the shares and the
## leading expert's caption (sticky_lead).
##
## Right of the head, the strategy slot the wrestler was asked to play (the
## faces entry's "strategy": assets/icons/strategy/<slot>.png, "own-N" ->
## meditate-N, "own" ("your call") -> meditate-4), in the card's light shade
## (the walk pad's): a little figure whose reaching edge (the art's left)
## meets the head's outline (STRAT_TUCK px inside it), as if pushing, pulling
## or punching it; the ones that reach for nothing (dodge's dodge, the free
## slots' meditating) just clear of the head. All stand the same height, their
## bottom STRAT_LIFT px above the shoulder. None in stages that ask no strategy, or
## older replays.
##
## Left of the head, mirrored, the stance asked for: assets/icons/strategy/crouch-0
## (lowest) .. crouch-5 (standing), picked each frame from the replay's
## "height_base" (the asked-for hip height, HEIGHT_MIN .. 1 x standing), its
## reaching edge (the art's left, the right once mirrored) on the head's outline and
## its bottom on the shoulder, as the strategy icon's. Only in replays that ask for a
## height (crouch_walk on, the drills' low stance).
##
## Imitation rings (the "train" log's "imitate", docs/hand_holds.md): while a step's
## help is imitated (helped, or a DAgger label on an unhelped step), whatever shows
## the imitated actions gets a second ring outside its outline: a limb, the head or
## the trunk (its effector's target, effort, foot, gaze; the trunk the twist and
## pelvis), a hand icon (grip), each walk pad arrow (walk command, turn),
## the sprint chevron (the run rung's sprint label), the crouch figure (hip height). Its width is how hard the imitation pulls:
## IMI_MIN px when the policy already does what the help asks, up to IMI_MAX as the gap
## grows to IMI_FULL (the policy's action minus the target, each averaged over
## IMI_WINDOW so the policy's sampling noise cancels; RMS over a limb's dims), times the
## row's weight (1 helped, Stage.label_weight on a label), so a label's ring is thinner.
## Its colour is which way it pulls: green (PULL_MORE, the gate's pass green) toward
## more of what the thing shows (effort for a limb or the head, a closed grip, that
## arrow's walk or turn, sprinting, standing taller), red (PULL_LESS) toward less, the
## soft ink (stat_card.gd passes Style.INK_SOFT) where the pull has no more / less (within IMI_DEAD, or a limb's pull
## all in where its hand or foot goes, the trunk's twist and pelvis).

const Style = preload("res://style.gd")
const Sources = preload("res://imitation_sources.gd")
const DirPad = preload("res://dir_pad.gd")
const CrouchFigure = preload("res://crouch_figure.gd")
const FootPrints = preload("res://foot_prints.gd")
const RadarDial = preload("res://radar_dial.gd")
const GateView = preload("res://gate_view.gd")

const SIZE := Vector2(64, 168)
const OUTLINE := 2.5            # the white silhouette's width, all round the figure
const SPENT := Color("e5484d")  # what a gauge's fill reddens toward as it empties
const DRAIN_WINDOW := 0.5       # s over which a part's drain rate is measured
const JOINT_DRAIN := 0.03       # /s a joint must drain at to pulse (~60% effort held)
const BODY_DRAIN := 0.005       # /s for body stamina (the mawashi), which drains far slower
const STRAIN := Color("feb95e")   # a part's outline at its muscles' limit (the fire's tip: fire_pit.gd, light_truss.gd)
const STRAIN_OVER := Color("ff5f4a")   # .. past it (event_icons.gd FAIL_COLOR)
const STRAIN_FROM := 0.75       # strain (applied / capacity) where the outline starts to turn
const STRAIN_FULL := 1.0        # .. and where it is all STRAIN
const STRAIN_PAST := 1.1        # .. and all STRAIN_OVER (applied torque lagging a capacity that just fell)
const STRAIN_WINDOW := 0.3      # s: trailing mean the strain is shown over
const PULSE_HZ := 2.0
const PULSE_LIGHTEN := 0.25     # most a pulse lightens the fill toward white
const A_EFFORT := 15            # sumo/wrestler.py: effort per effector, in EFFECTORS order
const A_GRIP := 20              # grip per hand (left, right)
const HAND := 22.0              # hand icon size, px
const HAND_STATES := 5          # assets/hands/hand-0 (open) .. hand-4 (closed)
## where each hand icon's centre sits: just past the end of its forearm
const HAND_AT := {"l": Vector2(56, 109), "r": Vector2(8, 109)}
const A_GAIT := 32              # walk command: forward, left, turn
## the parts each effector's effort colours, in EFFECTORS order (hand_l, hand_r,
## foot_l, foot_r, head): its whole chain, since effort stiffens all of it
const EFFORT_PARTS := [["uarm_l", "farm_l"], ["uarm_r", "farm_r"],
	["thigh_l", "shin_l", "foot_l"], ["thigh_r", "shin_r", "foot_r"], ["head"]]
const A_HEIGHT := 35            # hip height: base + 0.4 x this (x neutral standing)
const A_SPRINT := 37            # (replays before 2026-11-24) sprint: the gait's run, max(0, this)
const OLD_WIDTH := 38           # ... whose actions were this wide (39 since 2026-12-14: 37, 38 the elbows' swivel)
const C_TOP := 3.5              # the forward command's top (sumo/gait.py GaitParams.c_top)
## where the crouch figure's hip sits: under the right hand, by the shin
const CROUCH_HIP := Vector2(7, 142)
## the radar dials' centres: right of the left shin with a few px clear, the pair
## level with the crouch figure, the dohyo on top. They overhang the figure's box
## on the right no further than the left hand's icon does. A body-only card moves
## them across to midway between the leg and its edge (centre_dials).
const DIALS_AT := {"ring": Vector2(60.5, 130), "balance": Vector2(60.5, 148)}
const LEG_EDGE := 49.0          # x of the left shin's outline, beside the dials
const PAD_GAP := 4.0            # between the feet and the walk pad
## the footprints' box: this far below the figure's box (its art starts ~2 px in, so
## the soles sit a few px under the feet) ..
const FEET_DIP := -4.0
## .. and the walk pad's box this far below theirs: the up arrow's tip rises a
## little between the heels
const PAD_TUCK := -1.5
const STRAT_ICON := 27.0        # strategy icon size (the art's square), px
const STRAT_TUCK := 0.0         # how far its left edge goes in behind the head's outline
## replays from before 2026-11-23 name the slots by sumo style (strategies.py LEGACY)
const LEGACY_SLOTS := {"oshi": "push", "tsuppari": "strike", "yotsu": "belt", "henka": "dodge",
	"hiki": "pull", "tsuri": "lift"}
const STRAT_REACH :=["push", "strike", "belt", "pull"]   # icons that touch the head; the rest sit by it
const STRAT_GAP := 1.0          # px between a sitting icon and the head's outline
const STRAT_LIFT := 0.0         # px between every icon's bottom and the shoulder's top
const STANCES := 6              # assets/icons/strategy/crouch-0 (lowest) .. crouch-5 (standing)
const STANCE_LOW := 0.6         # asked-for hip height (x standing) crouch-0 shows (wrestler.py HEIGHT_MIN)
const STEPS := 10               # arc points per capsule end
const GATE_IN := 2.4            # px from the head's edge the gate dot's centre keeps inside
const GATE_DOT := 1.6           # px, the gate dot's radius
const GATE_GAIN := 3.0          # x the gate's weighted centre's offset, so a soft gate's lean shows
const GATE_TRAIL_S := 1.0       # s of the dot's trail
const GATE_ALPHA := 0.6         # the dot and trail's opacity, as one shape
const GATE_SMOOTH := 3          # frames either side the dot's weights are averaged over (triangle)
const GATE_TAIL := 0.25          # the trail's oldest end, as a share of the dot's radius
const GATE_LIGHT := Vector2(0.99, 0.86)   # OKLab lightness in the middle, at the edge (full tint)
const IMI_MIN := 1.0            # px: an imitation ring with no gap left (see the top)
const IMI_MAX := 3.0            # px: .. at IMI_FULL or more
const IMI_FULL := 0.5           # action units: the gap that draws the widest ring
const IMI_WINDOW := 0.4         # s: the trailing window the gap is averaged over
const IMI_DEAD := 0.05          # action units: a pull smaller than this is neither more nor less
const PULL_MORE := Color("4fc46a")   # event_icons.gd PASS_COLOR
const PULL_LESS := Color("ff5f4a")   # event_icons.gd FAIL_COLOR
## the dims whose more / less colours a ring (EFFORT for a limb or the head)
const IMI_EFFORT := {"arm_l": 15, "arm_r": 16, "leg_l": 17, "leg_r": 18, "head": 19}
## each walk pad arrow: [the dim, +1 if it shows the dim's positive side]
const IMI_ARROWS := {"up": [32, 1], "down": [32, -1], "left": [33, 1], "right": [33, -1],
	"turn_left": [34, 1], "turn_right": [34, -1], }
## rings on one dim: hand icons (grip), the sprint chevron, the crouch figure
const IMI_SINGLE := {"hand_l": 20, "hand_r": 21, "sprint": 37, "height": 35}
const HAND_PAD := 0.2           # the hand icons' pad (icon_tint.gdshader), room for both rings
## imitation ring groups: the action dims each covers (sumo/wrestler.py layout; targets
## and effort in EFFECTORS order: hand_l, hand_r, foot_l, foot_r, head)
const IMI_GROUPS := {
	"arm_l": [0, 1, 2, 15], "arm_r": [3, 4, 5, 16],
	"leg_l": [6, 7, 8, 17, 25, 26, 27], "leg_r": [9, 10, 11, 18, 28, 29, 30],
	"head": [12, 13, 14, 19, 23, 24], "trunk": [22, 31],
	"hand_l": [20], "hand_r": [21],
	"walk": [32, 33], "turn": [34], "height": [35], "sprint": [37],
}
## the figure's parts each body group rings
const IMI_PARTS := {"arm_l": ["uarm_l", "farm_l"], "arm_r": ["uarm_r", "farm_r"],
	"leg_l": ["thigh_l", "shin_l", "foot_l"], "leg_r": ["thigh_r", "shin_r", "foot_r"],
	"head": ["head"], "trunk": ["chest", "abdomen", "mawashi"]}

## part -> [label, joint-name prefixes, capsule end a, end b, radius]
## (end b == end a draws a disc). Sides use the wrestler's left / right. The
## trunk is the body's three side-to-side capsules (sumo/body.py): chest,
## abdomen (the widest, the belly) and mawashi, which takes no joints (body
## stamina, see BODY_PART).
const PARTS := {
	"chest":     ["Chest (thoracic)", ["thoracic_"], Vector2(26, 41), Vector2(38, 41), 10.0],
	"abdomen":   ["Abdomen (lumbar)", ["lumbar_"], Vector2(27, 63), Vector2(37, 63), 12.0],
	"mawashi":   ["Body stamina", [], Vector2(25, 84), Vector2(39, 84), 8.0],
	"head":      ["Head", ["neck_"], Vector2(32, 15), Vector2(32, 15), 11.0],
	"uarm_l":    ["Left upper arm", ["shoulder_flex_l", "shoulder_abd_l", "shoulder_rot_l"], Vector2(51, 36), Vector2(53, 62), 5.0],
	"farm_l":    ["Left forearm", ["elbow_l"], Vector2(53, 72), Vector2(54, 96), 4.5],
	"uarm_r":    ["Right upper arm", ["shoulder_flex_r", "shoulder_abd_r", "shoulder_rot_r"], Vector2(13, 36), Vector2(11, 62), 5.0],
	"farm_r":    ["Right forearm", ["elbow_r"], Vector2(11, 72), Vector2(10, 96), 4.5],
	"thigh_l":   ["Left thigh", ["hip_flex_l", "hip_abd_l", "hip_rot_l"], Vector2(40, 98), Vector2(41, 122), 7.0],
	"shin_l":    ["Left shin", ["knee_l"], Vector2(41, 133), Vector2(41, 150), 5.5],
	"foot_l":    ["Left foot", ["ankle_flex_l", "ankle_inv_l"], Vector2(41, 160), Vector2(46, 160), 3.5],
	"thigh_r":   ["Right thigh", ["hip_flex_r", "hip_abd_r", "hip_rot_r"], Vector2(24, 98), Vector2(23, 122), 7.0],
	"shin_r":    ["Right shin", ["knee_r"], Vector2(23, 133), Vector2(23, 150), 5.5],
	"foot_r":    ["Right foot", ["ankle_flex_r", "ankle_inv_r"], Vector2(23, 160), Vector2(18, 160), 3.5],
}

const BODY_PART := "mawashi"      # the part body stamina fills
const TRUNK := ["chest", "abdomen", "mawashi"]

var body_series := PackedFloat32Array()   # body stamina per frame, 0..1
var part_series := {}                     # part -> PackedFloat32Array per frame, 0..1
var dt := 0.02
var body := 1.0
var parts := {}                           # part -> current value, 0..1
var pulse := {}                           # part -> how far its fill is lightened now
var _shapes := {}                         # part -> PackedVector2Array outline
var _halos := {}                          # part -> the same capsule grown by OUTLINE
var skin := Style.CORAL                   # fill at full stamina
var track := Style.PAPER                  # an empty gauge
var belt := Style.LILAC                   # the mawashi's fill at full body stamina
var belt_track := Style.PAPER             # .. and its empty gauge
var actions: Array = []                   # raw policy action per frame, [] if none
var halo_colour := {}                     # part -> its outline colour now (effort's)
var strain_series := {}                   # part -> its joints' max strain per frame, trailing mean
var strain := {}                          # part -> its shown strain now (trailing mean, 1 = at the limit)
var _frame := 0                           # the frame update() last showed
var pad: Control                          # walk command, if the actions have one
var low_effort := Color.WHITE             # outline at no effort (white at full)
var hands := {}                           # "l" / "r" -> its hand icon
var hand_tex: Array = []                  # hand-0 .. hand-4
var grips: Array = []                     # held grips per frame, [] if not recorded
var grip_stride := 4
var crouch: Control                       # hip height asked, if the actions have it
var feet: Control                         # sole pressure, if the replay has it
var dials: Array = []                     # the radar dials the replay has data for
var height_base := PackedFloat32Array()   # what A_HEIGHT is relative to, per frame ([]: 1)
var strategy: TextureRect                 # the asked-for strategy slot's icon, if any
var stance: TextureRect                   # the asked-for hip height's icon, if the replay asks one
var stance_tex: Array = []                # crouch-0 .. crouch-5
var stance_at: Array = []                 # each one's position (Vector2)
var stance_k := -1                        # the one showing
var imi: Array = []                       # per frame {ring: [strength 0..1, way +1 / -1 / 0]}, [] none
var imi_now := {}                         # .. this frame's
var imi_log: Array = []                   # the "train" "imitate" rows (for the tooltip's source line)
var ring_colour := Color.WHITE            # the imitation rings' with no more / less (soft ink)
var _rings := {}                          # part -> [its capsule grown by OUTLINE + the ring, colour]
var gate: Array = []                      # per frame the experts' weights (PackedFloat32Array) or null; [] none
var _gate_canvas: Node2D = null           # the dot's own canvas, in a CanvasGroup at GATE_ALPHA
var gate_smooth: Array = []               # the same averaged over GATE_SMOOTH frames either side, for the dot
var gate_lead := PackedInt32Array()       # per frame the leading expert (-1 none), hysteresis applied


## `info`: the wrestler's replay "faces" entry ({} for old replays: full
## stamina). `skin_colour`: theirs, for full gauges; empty ones are a pale tint.
## `action_log`: the policy's raw action per frame, if this is the learner;
## `light`: the card's light shade of the wrestler (outlines at no effort);
## `grip_log`: the replay's held grips per frame ("events" grips: `stride`
## fields per hand, left then right, the first the body held, -1 for none).
## `base_log`: the "train" log's height_base per frame ([] for always 1).
## `belt_colour`: their mawashi's, for the body stamina gauge.
## `imitate_log`: the "train" log's "imitate" per frame ([] for none); `ring`: the
## imitation rings' colour where they pull neither more nor less.
func setup(info: Dictionary, frame_dt: float, skin_colour: Color, action_log: Array = [],
		light := Color.WHITE, grip_log: Array = [], stride := 4, base_log: Array = [],
		ring_radius := 2.275, belt_colour := Style.LILAC, imitate_log: Array = [],
		ring := Color.WHITE) -> void:
	actions = action_log
	imi_log = imitate_log
	ring_colour = ring
	grips = grip_log
	grip_stride = maxi(stride, 1)
	low_effort = light
	dt = frame_dt
	skin = skin_colour
	track = skin_colour.lerp(Color.WHITE, 0.7)
	belt = belt_colour
	belt_track = belt_colour.lerp(Color.WHITE, 0.7)
	custom_minimum_size = SIZE
	size = SIZE
	mouse_filter = Control.MOUSE_FILTER_PASS
	tooltip_text = " "      # non-empty, so _get_tooltip is asked
	for s in info.get("stamina", []):
		body_series.append(s)
	# each part's value per frame: the minimum over its joints
	var names: Array = info.get("joint_names", [])
	var rows: Array = info.get("joints", [])
	var strain_rows: Array = info.get("strain", [])
	var win := maxi(1, int(round(STRAIN_WINDOW / dt)))
	for p in PARTS:
		parts[p] = 1.0
		strain[p] = 0.0
		var cols: Array = []
		for j in names.size():
			for prefix in PARTS[p][1]:
				if str(names[j]).begins_with(prefix):
					cols.append(j)
					break
		if not cols.is_empty() and not strain_rows.is_empty():
			# the part's most strained joint per frame, then a trailing mean over `win` frames
			var raw := PackedFloat32Array()
			raw.resize(strain_rows.size())
			for i in strain_rows.size():
				var hi := 0.0
				for j in cols:
					hi = maxf(hi, float(strain_rows[i][j]))
				raw[i] = hi / 100.0
			var mean := PackedFloat32Array()
			mean.resize(raw.size())
			var sum := 0.0
			for i in raw.size():
				sum += raw[i]
				if i >= win:
					sum -= raw[i - win]
				mean[i] = sum / mini(i + 1, win)
			strain_series[p] = mean
		if cols.is_empty() or rows.is_empty():
			continue
		var series := PackedFloat32Array()
		series.resize(rows.size())
		for i in rows.size():
			var lo := 100.0
			for j in cols:
				lo = minf(lo, float(rows[i][j]))
			series[i] = lo / 100.0
		part_series[p] = series
	for p in PARTS:
		var d: Array = PARTS[p]
		_shapes[p] = _capsule(d[2], d[3], d[4])
		_halos[p] = _capsule(d[2], d[3], d[4] + OUTLINE)
		# the trunk has no effector effort of its own: it keeps the no-effort shade
		halo_colour[p] = low_effort if p in TRUNK else Color.WHITE
	for kind in DIALS_AT:
		var dial_log: Array = info.get(kind, [])
		if RadarDial.has_data(dial_log):
			var dial := RadarDial.new()
			add_child(dial)
			dial.setup(kind, dial_log, skin, low_effort, ring_radius)
			dial.position = DIALS_AT[kind] - dial.size / 2.0
			dials.append(dial)
	var below := SIZE.y + PAD_GAP           # where the next thing under the feet goes
	var feet_log: Array = info.get("feet", [])
	if FootPrints.has_data(feet_log):
		feet = FootPrints.new()
		add_child(feet)
		feet.setup(feet_log, skin, low_effort)
		feet.position = Vector2((SIZE.x - feet.size.x) / 2.0, SIZE.y + FEET_DIP)
		below = feet.position.y + feet.size.y + PAD_TUCK
	if not actions.is_empty() and actions[0].size() >= A_GAIT + 2:
		pad = DirPad.new()
		add_child(pad)
		pad.setup(low_effort, Color.WHITE, low_effort, _sprinted())
		pad.position = Vector2((SIZE.x - pad.size.x) / 2.0, below)
	if not actions.is_empty() and actions[0].size() > A_HEIGHT:
		for b in base_log:
			height_base.append(float(b))
		crouch = CrouchFigure.new()
		add_child(crouch)
		crouch.setup(skin, low_effort)
		crouch.position = CROUCH_HIP - CrouchFigure.HIP
	if not actions.is_empty() and actions[0].size() >= A_GRIP + 2:
		for k in HAND_STATES:
			hand_tex.append(DirPad.icon("hand-%d" % k, "hands"))
		if not hand_tex.has(null):
			for side in HAND_AT:
				var h := TextureRect.new()
				h.texture = hand_tex[0]
				h.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
				h.size = Vector2(HAND, HAND) * (1.0 + 2.0 * HAND_PAD)   # the shader's pad, for the outlines
				h.pivot_offset = h.size / 2.0
				h.position = HAND_AT[side] - h.size / 2.0
				# the icons are a right hand, palm out, thumb on our left: as
				# drawn for the wrestler's right (on our left), mirrored for the left
				h.flip_h = side == "l"
				h.flip_v = true       # fingers down, hanging from the forearm
				h.mouse_filter = Control.MOUSE_FILTER_IGNORE
				h.texture_filter = CanvasItem.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS
				var m := ShaderMaterial.new()
				m.shader = load("res://icon_tint.gdshader")
				m.set_shader_parameter("tint", skin)
				m.set_shader_parameter("pad", HAND_PAD)
				m.set_shader_parameter("ring_color", ring_colour)
				h.material = m
				add_child(h)
				hands[side] = h
	_add_strategy(str(info.get("strategy", "")) if info.get("strategy") != null else "")
	_add_stance()
	if not actions.is_empty() and imitate_log.size() == actions.size():
		_imitation(imitate_log)
	update(0.0)


## Every ring's strength and way per frame (see the top) into `imi`. Each dim's action
## and target are averaged over the frames in the trailing IMI_WINDOW that imitated it.
func _imitation(log: Array) -> void:
	var n := log.size()
	var win := maxi(1, roundi(IMI_WINDOW / dt))
	var dims := 0
	for g in IMI_GROUPS:
		for d in IMI_GROUPS[g]:
			dims = maxi(dims, d + 1)
	# prefix sums per dim of the action, the target and the frames that imitated it
	var sa: Array = []
	var st: Array = []
	var cnt: Array = []
	for d in dims:
		for arr in [sa, st]:
			var a := PackedFloat32Array()
			a.resize(n + 1)
			arr.append(a)
		var c := PackedInt32Array()
		c.resize(n + 1)
		cnt.append(c)
	var on_at: Array = []                      # per frame {dim: true}
	var any := false
	for i in n:
		var row = log[i]
		var at := {}
		if row is Dictionary:
			var ds: Array = row.get("dims", [])   # (JSON numbers come in as floats)
			var to: Array = row.get("to", [])
			for k in mini(ds.size(), to.size()):
				at[int(ds[k])] = float(to[k])
		var act: Array = actions[i]
		var on := {}
		for d in dims:
			var yes: bool = at.has(d) and d < act.size()
			sa[d][i + 1] = sa[d][i] + (clampf(float(act[d]), -1.0, 1.0) if yes else 0.0)
			st[d][i + 1] = st[d][i] + (float(at[d]) if yes else 0.0)
			cnt[d][i + 1] = cnt[d][i] + (1 if yes else 0)
			if yes:
				on[d] = true
		on_at.append(on)
		any = any or not on.is_empty()
	if not any:
		return
	var way := func(pull: float) -> int:
		return 0 if absf(pull) < IMI_DEAD else (1 if pull > 0.0 else -1)
	for i in n:
		var rings := {}
		imi.append(rings)
		var on: Dictionary = on_at[i]
		if on.is_empty():
			continue
		var w := float(log[i].get("w", 1.0))
		var lo := maxi(0, i + 1 - win)
		var mean := func(arr: Array, d: int) -> float:
			return (arr[d][i + 1] - arr[d][lo]) / maxf(cnt[d][i + 1] - cnt[d][lo], 1)
		for g in IMI_PARTS:
			var sq := 0.0
			var m := 0
			for d in IMI_GROUPS[g]:
				if on.has(d):
					var gap: float = mean.call(st, d) - mean.call(sa, d)
					sq += gap * gap
					m += 1
			if m == 0:
				continue
			var e: int = IMI_EFFORT.get(g, -1)
			var pull: float = mean.call(st, e) - mean.call(sa, e) if on.has(e) else 0.0
			rings[g] = [clampf(w * sqrt(sq / m) / IMI_FULL, 0.0, 1.0), way.call(pull)]
		for k in IMI_SINGLE:
			var d: int = IMI_SINGLE[k]
			if k == "sprint" and not _sprinted():
				continue
			if on.has(d):
				var pull: float = mean.call(st, d) - mean.call(sa, d)
				rings[k] = [clampf(w * absf(pull) / IMI_FULL, 0.0, 1.0), way.call(pull)]
		for k in IMI_ARROWS:
			var d: int = IMI_ARROWS[k][0]
			if on.has(d):
				var side := float(IMI_ARROWS[k][1])
				# the pull on what that arrow shows: max(0, its side of the dim)
				var pull := maxf(0.0, side * mean.call(st, d)) - maxf(0.0, side * mean.call(sa, d))
				rings[k] = [clampf(w * absf(pull) / IMI_FULL, 0.0, 1.0), way.call(pull)]


## The actions are the old layout's with a sprint (A_SPRINT; replays before 2026-11-24).
func _sprinted() -> bool:
	return not actions.is_empty() and actions[0].size() == OLD_WIDTH


## A ring's colour for its way (+1 more, -1 less, 0 neither).
func ring_tint(way: int) -> Color:
	return PULL_MORE if way > 0 else (PULL_LESS if way < 0 else ring_colour)


## The ring width (px) for ring `r` ([strength, way], or null: none, 0).
static func ring_px(r) -> float:
	return 0.0 if r == null else lerpf(IMI_MIN, IMI_MAX, float(r[0]))


## The strategy icon right of the head (see the top), for slot `slot` ("" = none).
func _add_strategy(slot: String) -> void:
	if slot == "":
		return
	slot = LEGACY_SLOTS.get(slot, slot)
	var art_name := "meditate-4" if slot == "own" else slot.replace("own-", "meditate-")
	var tex := DirPad.icon(art_name, "icons/strategy")
	if tex == null:
		return
	strategy = _head_icon(tex)
	strategy.position = _head_icon_at(tex, slot in STRAT_REACH, false)
	add_child(strategy)


## The stance icon left of the head (see the top), if the replay asks for a height.
func _add_stance() -> void:
	if height_base.is_empty():
		return
	for k in STANCES:
		var tex := DirPad.icon("crouch-%d" % k, "icons/strategy")
		if tex == null:
			return
		stance_tex.append(tex)
		stance_at.append(_head_icon_at(tex, true, true))
	stance = _head_icon(stance_tex[0])
	stance.flip_h = true                    # pushing at the head from our left
	add_child(stance)


## Which stance icon the asked-for hip height `b` (x standing) shows.
static func stance_index(b: float) -> int:
	return clampi(roundi((b - STANCE_LOW) / (1.0 - STANCE_LOW) * (STANCES - 1)), 0, STANCES - 1)


const ICON_MARGIN := 0.08       # icon_tint.gdshader's pad, for the outline

## A head-side icon showing `tex`, in the card's light shade, behind the head disc.
func _head_icon(tex: Texture2D) -> TextureRect:
	var r := TextureRect.new()
	r.texture = tex
	r.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	r.size = Vector2.ONE * STRAT_ICON * (1.0 + 2.0 * ICON_MARGIN)
	r.show_behind_parent = true      # the head disc over its hands
	r.mouse_filter = Control.MOUSE_FILTER_IGNORE
	r.texture_filter = CanvasItem.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS
	var m := ShaderMaterial.new()
	m.shader = load("res://icon_tint.gdshader")
	m.set_shader_parameter("tint", low_effort)      # the walk pad's shade, quieter than the skin
	m.set_shader_parameter("pad", ICON_MARGIN)
	m.set_shader_parameter("outline", 0.0)          # flat, no paper outline
	r.material = m
	return r


## Where a head-side icon of `tex` goes: right of the head (`mirrored`: left of it,
## drawn flipped), its art's bottom STRAT_LIFT px above that side's shoulder, and
## either its reaching point on the head's outline (`reach`) or its box just clear.
func _head_icon_at(tex: Texture2D, reach: bool, mirrored: bool) -> Vector2:
	var art := _art(tex)          # [the art's leftmost point, its bounding box] in its UV
	var head: Array = PARTS["head"]
	var w := STRAT_ICON * (1.0 + 2.0 * ICON_MARGIN)
	var art_px := func(uv: Vector2) -> Vector2: return (Vector2.ONE * ICON_MARGIN + uv) * STRAT_ICON
	# the upper arm on that side of the card (the wrestler's left is on our right)
	var arm: Array = PARTS["uarm_r" if mirrored else "uarm_l"]
	var y: float = arm[2].y - arm[4] - OUTLINE - STRAT_LIFT - art_px.call(art[1].end).y
	var x: float
	if reach:
		# its reaching point on the head's outline (STRAT_TUCK inside), at that point's height
		var dy: float = y + art_px.call(art[0]).y - head[2].y
		var r: float = head[4] + OUTLINE - STRAT_TUCK
		x = head[2].x + sqrt(maxf(r * r - dy * dy, 0.0)) - art_px.call(art[0]).x
	else:
		# its bounding box's left just clear of the head
		x = head[2].x + head[4] + OUTLINE + STRAT_GAP - art_px.call(art[1].position).x
	if mirrored:                  # reflected about the head's centre line
		x = 2.0 * head[2].x - x - w
	return Vector2(x, y)


## `tex`'s art, in its UV: [where it reaches furthest left (the middle of the
## leftmost opaque column), its bounding box].
static func _art(tex: Texture2D) -> Array:
	var img := tex.get_image()
	img.clear_mipmaps()
	var n := 108
	img.resize(n, n, Image.INTERPOLATE_BILINEAR)
	var reach := Vector2(-1, -1)
	var lo := Vector2(n, n)
	var hi := Vector2(-1, -1)
	for x in n:
		var ys: Array = []
		for y in n:
			if img.get_pixel(x, y).a > 0.5:
				ys.append(y)
		if ys.is_empty():
			continue
		if reach.x < 0:
			reach = Vector2(x + 0.5, (ys[0] + ys[-1] + 1) / 2.0)
		lo = Vector2(minf(lo.x, x), minf(lo.y, ys[0]))
		hi = Vector2(maxf(hi.x, x + 1), maxf(hi.y, ys[-1] + 1))
	if reach.x < 0:
		return [Vector2(0.0, 0.5), Rect2(0, 0, 1, 1)]
	return [reach / n, Rect2(lo / n, (hi - lo) / n)]


## Centres the radar dials across, midway between the left leg's outline and
## `right_edge` (x, in this figure's px: the card's edge).
func centre_dials(right_edge: float) -> void:
	for dial in dials:
		dial.position.x = (LEG_EDGE + right_edge) / 2.0 - dial.size.x / 2.0


## The figure's box with everything hung round it (the crouch figure, footprints,
## walk pad), in its own coordinates. Not the hand icons or the radar dials,
## which only reach into the card's padding.
func extent() -> Rect2:
	var r := Rect2(Vector2.ZERO, SIZE)
	for c in [crouch, feet, pad]:
		if c:
			r = r.merge(Rect2(c.position, c.size))
	return r


func update(t: float) -> void:
	var i := int(round(t / dt))
	_frame = i
	if _gate_canvas != null:
		_gate_canvas.queue_redraw()
	var back := i - int(round(DRAIN_WINDOW / dt))
	body = _at(body_series, i)
	var wave := 0.5 - 0.5 * cos(TAU * PULSE_HZ * t)
	parts[BODY_PART] = body
	pulse[BODY_PART] = _pulse(body_series, back, i, BODY_DRAIN) * wave
	for p in part_series:
		parts[p] = _at(part_series[p], i)
		pulse[p] = _pulse(part_series[p], back, i, JOINT_DRAIN) * wave
	for p in strain_series:
		var s: PackedFloat32Array = strain_series[p]
		strain[p] = s[clampi(i, 0, s.size() - 1)]
	if stance:
		var k := stance_index(height_base[clampi(i, 0, height_base.size() - 1)])
		if k != stance_k:
			stance_k = k
			stance.texture = stance_tex[k]
			stance.position = stance_at[k]
	if feet:
		feet.set_frame(i)
	for dial in dials:
		dial.set_frame(i)
	if not actions.is_empty():
		var a: Array = actions[clampi(i, 0, actions.size() - 1)]
		for e in EFFORT_PARTS.size():
			var effort := clampf((float(a[A_EFFORT + e]) + 1.0) / 2.0, 0.0, 1.0)
			for p in EFFORT_PARTS[e]:
				halo_colour[p] = low_effort.lerp(Color.WHITE, effort)
		if pad:
			var fwd := float(a[A_GAIT])
			var sprint := maxf(0.0, float(a[A_SPRINT])) if a.size() == OLD_WIDTH 				else clampf((fwd - 1.0) / (C_TOP - 1.0), 0.0, 1.0)
			pad.set_value(Vector2(-float(a[A_GAIT + 1]), minf(fwd, 1.0)), float(a[A_GAIT + 2]), sprint)
		if crouch and a.size() > A_HEIGHT:
			var b := 1.0 if height_base.is_empty() else height_base[clampi(i, 0, height_base.size() - 1)]
			crouch.set_value(float(a[A_HEIGHT]), b)
		for h in hands.size():
			var side: String = ["l", "r"][h]
			if hands.has(side):
				var grip := clampf((float(a[A_GRIP + h]) + 1.0) / 2.0, 0.0, 1.0)
				hands[side].texture = hand_tex[roundi(grip * (HAND_STATES - 1))]
				var held := false
				if not grips.is_empty():
					var g: Array = grips[clampi(i, 0, grips.size() - 1)]
					held = int(g[h * grip_stride]) >= 0
				(hands[side].material as ShaderMaterial).set_shader_parameter(
					"outline_color", Color.WHITE if held else low_effort)
	if not imi.is_empty():
		imi_now = imi[clampi(i, 0, imi.size() - 1)]
		var tint := func(k: String) -> Color:
			return ring_tint(int(imi_now[k][1])) if imi_now.has(k) else ring_colour
		_rings.clear()
		for g in IMI_PARTS:
			var w := ring_px(imi_now.get(g))
			if w > 0.0:
				for p in IMI_PARTS[g]:
					var d: Array = PARTS[p]
					_rings[p] = [_capsule(d[2], d[3], d[4] + OUTLINE + w), tint.call(g)]
		for side in hands:
			var m := hands[side].material as ShaderMaterial
			m.set_shader_parameter("ring_w", ring_px(imi_now.get("hand_" + side)) / HAND)
			m.set_shader_parameter("ring_color", tint.call("hand_" + side))
		if pad:
			for k in IMI_ARROWS.keys() + ["sprint"]:
				pad.set_ring([k], tint.call(k), ring_px(imi_now.get(k)))
		if crouch:
			crouch.set_ring(tint.call("height"), ring_px(imi_now.get("height")))
	queue_redraw()


## The multi-expert gate's weights per frame (the replay's "gate" rows for this wrestler: an
## array of E weights or null per frame), drawn as the moving dot in the head.
func set_gate(rows: Array) -> void:
	gate.clear()
	for r in rows:
		gate.append(PackedFloat32Array(r) if r is Array and r.size() > 1 else null)
	# the tooltip's leader, frame by frame (so scrubbing shows the same), sticky (gate_view.gd sticky_lead)
	gate_lead = GateView.sticky_lead(gate, dt)
	gate_smooth = _smoothed(gate, GATE_SMOOTH)
	if _gate_canvas == null:
		var group := CanvasGroup.new()
		group.self_modulate = Color(1, 1, 1, GATE_ALPHA)
		_gate_canvas = Node2D.new()
		_gate_canvas.draw.connect(func(): _draw_gate(_gate_canvas))
		group.add_child(_gate_canvas)
		add_child(group)
	_gate_canvas.queue_redraw()
	queue_redraw()


## `rows` averaged with a triangle window GATE_SMOOTH frames either side (null frames skipped,
## a null frame stays null), so the dot and its trail drift rather than jitter step to step.
static func _smoothed(rows: Array, half: int) -> Array:
	var out: Array = []
	for i in rows.size():
		if rows[i] == null:
			out.append(null)
			continue
		var acc := PackedFloat32Array()
		acc.resize(rows[i].size())
		var tot := 0.0
		for k in range(-half, half + 1):
			var r = rows[i + k] if i + k >= 0 and i + k < rows.size() else null
			if r == null or r.size() != acc.size():
				continue
			var wk := float(half + 1 - absi(k))
			for e in acc.size():
				acc[e] += wk * r[e]
			tot += wk
		for e in acc.size():
			acc[e] /= tot
		out.append(acc)
	return out


## Frame i's gate dot (smoothed weights) as [offset from the head's centre (px), colour], or [] without weights.
func gate_dot(i: int) -> Array:
	var w = gate_smooth[i]
	if w == null:
		return []
	var n: int = w.size()
	var p := Vector2.ZERO
	var tot := 0.0
	for e in n:
		p += float(w[e]) * Vector2.from_angle(-PI / 2.0 + TAU * e / n)
		tot += float(w[e])
	if tot <= 0.0:
		return []
	var room: float = PARTS["head"][4] - GATE_IN
	p *= GATE_GAIN / tot                              # 1: a corner
	var reach := minf(p.length(), 1.0)
	var hue := fposmod(0.03 + (p.angle() + PI / 2.0) / TAU, 1.0)   # gate_view.gd colour()'s at that angle
	var col := Color.from_ok_hsl(hue, reach, lerpf(GATE_LIGHT.x, GATE_LIGHT.y, reach))   # a pastel lighter than any fill
	return [p.limit_length(1.0) * room, col]


## Draws the dot and its trail onto `ci` (_gate_canvas, inside a CanvasGroup faded to GATE_ALPHA
## as a whole, so the trail's overlapping dots and joins don't build up where they cross).
func _draw_gate(ci: CanvasItem) -> void:
	if gate.is_empty():
		return
	var c: Vector2 = PARTS["head"][2]
	var j := clampi(_frame, 0, gate.size() - 1)
	# every frame's dot over the last GATE_TRAIL_S, oldest first, each joined to the next by a
	# line as wide as the two, so a fast move still leaves one unbroken trail; shrinking, not fading
	var n := maxi(1, roundi(GATE_TRAIL_S / dt))
	var prev := []
	for t in range(n, 0, -1):
		var d := gate_dot(j - t) if j - t >= 0 else []
		if d.is_empty():
			prev = []
			continue
		var r := GATE_DOT * lerpf(GATE_TAIL, 1.0, 1.0 - float(t) / n)
		if not prev.is_empty() and prev[0].distance_to(d[0]) > 0.01:
			ci.draw_line(c + prev[0], c + d[0], d[1], 2.0 * minf(r, prev[2]), true)
		ci.draw_circle(c + d[0], r, d[1], true, -1.0, true)
		prev = [d[0], d[1], r]
	var now := gate_dot(j)
	if not now.is_empty():
		ci.draw_circle(c + now[0], GATE_DOT, now[1], true, -1.0, true)


## The experts' shares now, for the head's tooltip ("" without gate rows).
func gate_text() -> String:
	if gate.is_empty():
		return ""
	var i := clampi(_frame, 0, gate.size() - 1)
	var w = gate[i]
	if w == null:
		return ""
	var order: Array = range(w.size())
	order.sort_custom(func(a, b): return w[a] > w[b])
	var parts_s: Array = []
	for e in order.slice(0, 3):
		parts_s.append("%d %d%%" % [e + 1, roundi(100.0 * w[e])])
	var s := "experts: " + "  ".join(parts_s)
	if gate_lead[i] >= 0:
		var cap := GateView.label(gate_lead[i])
		if cap != "":
			s += "\n%d: %s" % [gate_lead[i] + 1, cap]
	return s


## 0 below `threshold` (/s of drain from frame `from` to `to`), ramping up to
## PULSE_LIGHTEN at twice it.
func _pulse(series: PackedFloat32Array, from: int, to: int, threshold: float) -> float:
	if series.is_empty() or from < 0:
		return 0.0
	var rate := (_at(series, from) - _at(series, to)) / ((to - from) * dt)
	return PULSE_LIGHTEN * clampf(rate / threshold - 1.0, 0.0, 1.0)


func _at(series: PackedFloat32Array, i: int) -> float:
	return 1.0 if series.is_empty() else series[clampi(i, 0, series.size() - 1)]


## The wrestler's colour when fresh (the belt's for the mawashi), redder as
## `v` runs down.
func colour(v: float, p := "") -> Color:
	return (belt if p == BODY_PART else skin).lerp(SPENT, 1.0 - clampf(v, 0.0, 1.0))


func _draw() -> void:
	# one silhouette behind everything, so outlines never cross a part; the
	# feathered line along each halo's rim smooths its edge; the imitation rings
	# behind it all, so they show only outside the whole silhouette
	for p in _rings:
		draw_colored_polygon(_rings[p][0], _rings[p][1])
		_rim(_rings[p][0], _rings[p][1])
	for p in PARTS:
		var c := strain_tint(halo_colour[p], strain.get(p, 0.0))
		draw_colored_polygon(_halos[p], c)
		_rim(_halos[p], c)
	# every empty track before any fill, so a full part covers its neighbours'
	# tracks where they overlap (a shin's rounded top over the thigh's fill)
	for p in PARTS:
		var empty := belt_track if p == BODY_PART else track
		draw_colored_polygon(_shapes[p], empty)
		_rim(_shapes[p], empty)
	for p in PARTS:
		var v: float = parts[p]
		_fill(_shapes[p], v, colour(v, p).lerp(Color.WHITE, pulse.get(p, 0.0)))


## An outline of colour `base` at strain `s`: toward STRAIN from STRAIN_FROM to
## STRAIN_FULL, then on to STRAIN_OVER by STRAIN_PAST.
static func strain_tint(base: Color, s: float) -> Color:
	if s <= STRAIN_FULL:
		return base.lerp(STRAIN, smoothstep(STRAIN_FROM, STRAIN_FULL, s))
	return STRAIN.lerp(STRAIN_OVER, smoothstep(STRAIN_FULL, STRAIN_PAST, s))


## A gauge's fill: `fill` up from the bottom of `shape` to `v` of its height.
func _fill(shape: PackedVector2Array, v: float, fill: Color) -> void:
	var top := INF
	var bottom := -INF
	for q in shape:
		top = minf(top, q.y)
		bottom = maxf(bottom, q.y)
	var level := lerpf(bottom, top, clampf(v, 0.0, 1.0))
	if level < bottom - 0.01:
		var cut := PackedVector2Array([Vector2(-1, level), Vector2(SIZE.x + 1, level),
			Vector2(SIZE.x + 1, bottom + 1), Vector2(-1, bottom + 1)])
		for poly in Geometry2D.intersect_polygons(shape, cut):
			draw_colored_polygon(poly, fill)
			_rim(poly, fill)


## A thin feathered line around `shape`, to smooth its edge.
func _rim(shape: PackedVector2Array, c: Color) -> void:
	var closed := shape.duplicate()
	closed.append(shape[0])
	draw_polyline(closed, c, 1.0, true)


## Outline of a capsule from `a` to `b` with radius `r` (a disc if a == b).
func _capsule(a: Vector2, b: Vector2, r: float) -> PackedVector2Array:
	var pts := PackedVector2Array()
	if a.is_equal_approx(b):
		for k in 4 * STEPS:
			pts.append(a + Vector2.from_angle(TAU * k / (4 * STEPS)) * r)
		return pts
	var ang := (b - a).angle()
	for k in STEPS + 1:      # round end around b, then around a
		pts.append(b + Vector2.from_angle(ang - PI / 2 + PI * k / STEPS) * r)
	for k in STEPS + 1:
		pts.append(a + Vector2.from_angle(ang + PI / 2 + PI * k / STEPS) * r)
	return pts


func _get_tooltip(at: Vector2) -> String:
	var src := ""                # what is being imitated now and where it came from (imitation_sources.gd)
	if not imi_log.is_empty():
		src = Sources.describe(imi_log[clampi(_frame, 0, imi_log.size() - 1)])
	var s := _part_tooltip(at)
	if src != "":
		s = ("%s\nimitating: %s" % [s, src]) if s != "" else "imitating: " + src
	return s


func _part_tooltip(at: Vector2) -> String:
	# topmost part under the mouse (parts draw in PARTS order, later on top)
	var hit := ""
	for p in PARTS:
		if Geometry2D.is_point_in_polygon(at, _shapes[p]):
			hit = p
	if hit != "":
		var s := "%s  %d%%" % [PARTS[hit][0], roundi(100.0 * parts[hit])]
		if strain_series.has(hit):
			var ss: PackedFloat32Array = strain_series[hit]
			s += "\nstrain %d%%" % roundi(100.0 * ss[clampi(_frame, 0, ss.size() - 1)])
		if hit == "head" and gate_text() != "":
			s += "\n" + gate_text()
		for g in IMI_PARTS:
			if hit in IMI_PARTS[g] and imi_now.has(g):
				var r: Array = imi_now[g]
				s += "\nimitated: pull %d%%%s" % [roundi(100.0 * r[0]),
					["", ", more effort", ", less effort"][[0, 1, -1].find(int(r[1]))]]
		return s
	return ""
