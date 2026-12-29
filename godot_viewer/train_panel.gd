extends Control
## What training knows about the policy in this replay (T toggles it):
##
##   card     (top left)  the run, how many steps it has trained, its ladder gate
##            evaluations against the gate, and the PPO / rollout numbers from
##            TensorBoard over the whole run on one chart under plain names
##            (lifespan, commitment, ...; TRENDS), a coral rule where this policy
##            was saved. Hover a row or name for what it means and the real name.
##   mix      (bottom)    on a stage of several episode types, the teacher's share of
##            each in training over the run, stacked (sumo/teacher.py), the nominal
##            shares dashed across it; hover the chart for the shares at a step.
##   body mix (bottom)    the same for a body-randomized run's body regions (the body
##            teacher's shares, or the natural ones, flat, without it).
##   rehearsal (bottom)   the same for the rehearsed earlier stages (the rehearsal teacher's
##            shares, meta training "rehearse_teacher"); ⚠ marks a forgotten rung being
##            brought back (its remembered success on hover).
##   ladder   (bottom)    the ladder's rungs in order, one column, the one it is climbing
##            now highlighted and in view (meta training "ladder", "ladder_at"). Live
##            (`pick_rungs`), a rung below it (or one above a detour that its policy
##            worked on) can be clicked, off the ladder too (a one-off's rungs passed or
##            ↺ / ◐): `rung_picked` asks live.py for that stage's
##            episodes with the same policy; the one shown is ringed. On a
##            detour ("ladder_status"), rungs above it already worked on are marked:
##            ↺ passed (re-gated on the way back up), ◐ N% worked on (adopts its policy);
##            ⚠ N% a passed rung the regression check found forgotten (its success then),
##            rehearsed by every rung above it until found remembered again (↻ N% once
##            it has passed again since, on a detour: its success then);
##            the card's gate then adds NOT FORGOTTEN rows (meta training "forward").
##   actions  (left)      (shelved: SHOW_ACTIONS) the raw policy outputs (35; 32 in older replays) at the playhead, grouped as
##            in README "How a wrestler is controlled"; the body only uses
##            [-1, 1], so a bar past the dashed lines is clipped (and charged
##            for: the "bound" reward term). Below them, effort per effector.
##   reward   (bottom)    each step's reward stacked by term (gains up, costs
##            down) with the total as a line; over it, on a scale of its own, the
##            critic's value estimate V(s) against the discounted return actually
##            collected from there.
##
## Data: the replay's "train" block and meta "training" (sumo/replay.py,
## sumo/train_info.py). Replays without them show only what they have.

const Style = preload("res://style.gd")
const TrainPanel = preload("res://train_panel.gd")   # so the inner classes can reach its statics
const BodyGlyph = preload("res://body_glyph.gd")

const LEFT := 22.0
const CARD_TOP := 92.0
const CARD_W := 320.0
const CHART_H := 40.0       # the least a card chart shrinks to in a short window
const CHART_MAX_H := 230.0  # ... and the most it grows to in a tall one
const CHART_MIN_W := 240.0  # the charts stretch to the strip's width; this is their floor
const LEGEND_W := 134.0     # one legend cell; the grid fits as many columns as the width allows
const LEGEND_SEP := 8
const GAP_PX := 9.0         # a stretch of steps the run never trained (meta training "gaps"), squeezed to this
const MIX_W := (2 * LEGEND_W + LEGEND_SEP + 28) / 2.0   # the episode mix card: half its old two-column width
const LADDER_W := 150.0 + 28   # the ladder climb card: one column of rungs, clipped top and bottom
const SHOW_ACTIONS := false      # the actions card (_actions_panel), shelved for now
const Throbber = preload("res://throbber.gd")
const HIGHLIGHT := Color("e0a92a")   # the ladder's current rung
const GLYPH_PX := 24.0               # px per metre of the gate's body icons (body_glyph.gd)

const TERM_COLORS := {
	"task": Color("5cc49a"), "outcome": Color("5cc49a"), "fall": Color("2e2f45"),
	"leap": Color("ff9f6b"), "airborne": Color("ff6b8a"), "effort": Color("e8b93a"),
	"jerk": Color("6f9fe8"), "head": Color("a882d8"), "bound": Color("ff5f4a"),
}
const SPARE_COLORS := [Color("4fb3bf"), Color("c78b5a"), Color("8a8fa8"), Color("d26fb0")]
# Hover text for each reward term in the reward legend (sumo/stages/ names them in
# `Stage.terms`; a name used by more than one stage is described for all). A new term
# shows "no description yet" until it's added here.
const TERM_TIPS := {
	"total": "total: the whole reward of the step, every term summed (the black line).\n" +
		"This is what PPO trains on, before reward normalisation.",
	"task": "task: whatever the stage's task reward paid that it didn't name as a term of its own:\n" +
		"typically the alive bonus, standing tall and balanced, facing the right way and\n" +
		"keeping the head steady. Stage.task_reward minus its named parts.",
	"outcome": "outcome: the bout's end, paid once on the last step. Plus win_bonus for a win,\n" +
		"minus it for a loss (fall, ring out, foul); stages that pay while standing also add\n" +
		"or take away the rest of the episode's per-step pay, so ending early never pays.",
	"fall": "fall: the fall penalty, paid once when the wrestler falls (anything but the soles\n" +
		"on the clay, past what the stage allows) or, in some stages, steps out. Ends the episode.",
	"effort": "effort: cost of muscle effort, -0.2 x the muscles' mean effort this step.\n" +
		"Shared by every stage (Stage.posture_terms).",
	"jerk": "jerk: cost of the action changing from one step to the next,\n" +
		"-0.05 x mean (action - last action)^2. Smooths twitchy control. Shared by every stage.",
	"head": "head: cost of head acceleration (jitter, bobbing, snapping), squared and capped;\n" +
		"some stages average it over a window and only charge past an allowance. Shared by every stage.",
	"bound": "bound: cost of actions past the [-1, 1] the body uses, squared excess.\n" +
		"Keeps the policy's outputs from drifting off where they do nothing. Shared by every stage.",
	"gait_honest": "gait_honest: pay for the gait's walk command matching the velocity the body\n" +
		"actually has, exp(-(|v_body - v_cmd| / sigma)^2), stepping or not. Off unless a run turns it on.",
	"leap": "leap: cost of the pelvis rising faster than allowed (rising from the shikiri crouch\n" +
		"or a height change): no jumping up.",
	"airborne": "airborne: cost paid every step both feet are off the clay.",
	"track": "track: walking at the commanded speed in the commanded direction (body and feet\n" +
		"averaged): 1 at the speed, 0 standing still or at twice it, negative going the wrong\n" +
		"way, less for sideways drift. Only pays with the hips facing the commanded way.",
	"speed": "speed: in the run, the hips' speed along the command (capped at the asked speed)\n" +
		"over the body's top speed: every m/s pays the same, however fast it is asked.",
	"footsteps": "footsteps: a touchdown bonus for each real footstep: swing time past a minimum\n" +
		"(capped), only with the other foot down and the foot moved along the command.",
	"gait": "gait: feet matching the gait clock's stance / swing pattern (contact), plus swinging\n" +
		"feet moving along the command (swing).",
	"guide": "guide: feet near where the guide's reference footsteps put them this moment\n" +
		"(a hand-hold for the walk stages; fades with the hand-hold dial).",
	"height": "height: the hips at the asked-for height (pelvis / standing), a tight and a wide\n" +
		"Gaussian of the error mixed. In recover, held at full while a catch footstep is free.",
	"press": "press: in the height stages, a cost for pressing down on the ground with the hands;\n" +
		"in the approach stage, pay for pushing on the opponent with head, torso, arms and hands\n" +
		"(tanh of the push over body weight, scaled by facing them).",
	"settled": "settled: being at the goal spot and facing the asked-for way,\n" +
		"exp(-(distance / sigma)^2) x facing.",
	"shaping": "shaping: potential-based shaping (gamma x Phi' - Phi): pays as the wrestler gets\n" +
		"nearer the goal (or the opponent) and charges as it backs off. Over an episode it sums\n" +
		"to about nothing, so it guides without changing what's best (sumo/shaping.py).",
	"shaping_end": "shaping_end: on a terminated episode, every shaping potential paid back to a\n" +
		"terminal 0, so ending an episode never saves the cost of staying where the potential is high.",
	"head_centre": "head_centre: head over the feet side to side and the chest not rolled sideways.",
	"contact": "contact: touching the opponent (force over the touch threshold) while facing them.",
	"drive": "drive: while touching, the opponent's pelvis moving away (up to drive_speed).",
	"win": "win: the opponent down or out with this wrestler up: win_bonus plus the rest of\n" +
		"the episode's full per-step pay, so winning early pays as well as staying pressed.",
	"style": "style: pay from the strategy slot's tracker (sumo/strategies.py) for doing the\n" +
		"episode's asked-for technique (the slot), scaled by the style dial.",
	"progress": "progress: the opponent moving toward the ring's edge (or along the slot's line),\n" +
		"0.4 x the rate, clipped.",
	"hand_reach": "hand_reach: potential-based shaping for the hands nearing the slot's spots on\n" +
		"the opponent (belt, chest, ...).",
	"hands_on": "hands_on: pay for each hand touching the opponent where the slot wants it.",
	"low": "low: in low-stance episodes, pay for the hips below the opponent's while touching,\n" +
		"scaled by the style dial.",
	"capture": "capture: potential-based shaping on the extrapolated centre of mass (XCoM): pays\n" +
		"as it comes back inside the feet, charges as it goes further past them.",
	"footstep_plan": "footstep_plan: potential-based shaping for moving the planned catch footstep's foot\n" +
		"toward the plan's spot (recover.FootstepPlan; drawn on the clay). Sums to nothing over a plan.",
	"footstep_bonus": "footstep_bonus: the planned catch footstep landing within `near` of its spot: lift plus\n" +
		"land x exp(-miss / sigma), paid once on landing.",
}
# episode types (meta training "teacher", docs/glossary.md "Episode type"); others get SPARE_COLORS
const TYPE_COLORS := {
	"shikiri": Color("d26fb0"), "still": Color("8a8fa8"), "forward": Color("3fae7f"),
	"backward": Color("4f86d8"), "strafe": Color("e0a92a"),
	# body regions (meta training "body_teacher": the gate's test bodies)
	"median": Color("4fb3bf"), "giant": Color("e8705a"), "tiny": Color("e0a92a"),
	"tall_light": Color("d26fb0"), "short_heavy": Color("8a6a4a"),
	# recover's starts (sumo/recover.py)
	"tipped": Color("d9675a"), "pressed": Color("9a6fc4"),
}
const VALUE_COLOR := Color("8a5cd0")    # the critic's V(s), over the reward stack
const RETURN_COLOR := Color("8f897f")   # the return collected (dashed), a shade under GRAY_3
enum { SWATCH_BOX, SWATCH_LINE, SWATCH_DASH }

# The card's progress chart: TensorBoard scalars over the whole run under plain
# names. Most have a known range and share one 0-100% scale; the rest
# (`own` = true) get a scale each, dashed, with their first and last values
# written at the ends. Fields: tag, name, colour, [lo, hi] for the shared
# scale (hi < lo = flipped: 1 - x), own scale, hover text (the real name first).
# lifespan's hi comes from the run's max_ep_len (without it, lifespan goes on
# a scale of its own).
const TRENDS := [
	["rollout/ep_len_mean", "lifespan", Color("3fae7f"), [0.0, -1.0], false,
		"rollout/ep_len_mean: mean steps per training episode (50 per second), as a share of the longest an\n" +
		"episode can run. Low = falling early. Training episodes include the rehearsed earlier stages."],
	["train/std", "commitment", Color("e0a92a"), [1.0, 0.0], false,
		"train/std: the spread of the random noise added to every action while training, shown as 1 - std.\n" +
		"Rising = the policy is settling on what to do instead of trying things out.\n" +
		"(train/entropy_loss, minus the policy's entropy, tells the same story: it climbs as std falls.)"],
	["train/explained_variance", "foresight", Color("8a5cd0"), [0.0, 1.0], false,
		"train/explained_variance: how much of the variation in the reward still to come the critic predicts\n" +
		"(1 = all of it, 0 = no better than guessing the average; below 0 is drawn at 0)."],
	["train/approx_kl", "pace", Color("4f86d8"), [0.0, 0.05], false,
		"train/approx_kl: how far each update moved the policy (KL divergence), drawn on 0 - 0.05.\n" +
		"Steady and low is healthy; pinned at the top = updates larger than PPO's clip range likes."],
	["rollout/ep_rew_mean", "score", Style.INK, [], true,
		"rollout/ep_rew_mean: mean total reward of recent training episodes (all workers, rehearsals too).\n" +
		"On a scale of its own: reward units differ from stage to stage."],
	["train/value_loss", "surprise", Color("e8707a"), [], true,
		"train/value_loss: how far the critic's predictions missed the rewards actually collected\n" +
		"(normalised reward units, no fixed ceiling, so on a scale of its own). Rising = the task got harder\n" +
		"to predict, often because the policy changed or the stage got harder.\n" +
		"(train/loss, PPO's total loss, is mostly this plus small policy and entropy terms.)"],
]
# The ladder's difficulty dials (meta training "difficulty", sumo/train_info.py),
# drawn as shaded staircases behind the progress lines: dial -> [name, colour, hover].
const DIALS := {
	"difficulty": ["difficulty", Color("c9b458"), "difficulty: the rung's one 0-100% dial that drives the others. Training\n" +
		"raises it while 50% or more of its episodes succeed, holds it above 25%, and lowers it\n" +
		"below (never more than 20 points under its best). The gate is always judged at 100%.\n" +
		"It may go on to 150%, training harder than the gate (only the shoves grow past 100%);\n" +
		"the chart then grows to fit, with a line at 100%."],
	"push": ["shove strength", Color("f08a4b"), "push dial: the strongest training shove, as a share of the stage's full\n" +
		"strength (each shove is drawn anywhere below it). Follows the difficulty."],
	"body": ["body variety", Color("3aa6b4"), "body dial: how much of the league's range of bodies the learner is dealt\n" +
		"(a made-up wrestler every episode: heights, weights, limb sizes). Follows the difficulty;\n" +
		"the gate judges every test body at 100%."],
	"hand_hold": ["hand-hold", Color("8fb35a"), "hand-hold: how much the rung's helper still does (a scripted push on the
" +
		"actions, a nearer or lighter task, training wheels: each rung its own). Full at difficulty 0,
" +
		"gone by 50%; the gate never has it."],
	"hold": ["hand-hold", Color("8fb35a"), "hand-hold (its first name): how much the rung's helper still does.
" +
		"Full at difficulty 0, gone by 50%; the gate never has it."],
	# recover (stages.Recover, sumo/recover.py)
	"tip": ["tip", Color("d9675a"), "tip dial (recover): how far past the soles' edge a \"tipped\" start sets the body falling,\n" +
		"as its extrapolated centre of mass (where the body is headed) beyond the support, in leg lengths\n" +
		"(35% = 0.35 x the standing hip height, about the most a step or two catches). Each tipped\n" +
		"start is drawn below it; below 0 (still inside the feet) is drawn at 0. Follows the difficulty."],
	"lean": ["lean", Color("9a6fc4"), "lean dial (recover): the strongest sustained lean on the chest a \"pressed\" start\n" +
		"gets, as a share of the body's weight (an opponent leaning in; each one drawn below it,\n" +
		"for 0.6 - 2 s). Follows the difficulty."],
}

# the ladder's gate conditions under plain names: info key -> [name, hover text]
const GATE_TERMS := {
	"track": ["follows command", "track: how well the wrestler moves as commanded, averaged over each test\n" +
		"episode: 1 = the right speed in the right direction, 0 = not moving, below 0 = the wrong way.\n" +
		"Half from the body's velocity, half from the feet's; only counts with the hips facing as told."],
	"face_hips": ["faces forward", "face_hips: how well the hips keep the commanded facing while moving\n" +
		"(1 = within the allowed angle, 0 = turned away), so it can't walk backward by turning round."],
	"height_hold": ["holds height", "height_hold: how closely the hips stay at the commanded height\n" +
		"(1 = exactly, falling off within about 6 cm)."],
	"goal_dist": ["reaches goal", "goal_dist: distance left to the goal at the end of the episode, in metres."],
	"held": ["holds the spot", "held: once its deadline has passed (1.5 s + start distance / 0.5 m/s), the share\n" +
		"of the episode the wrestler stays on the spot (within 0.3 m, chest within 25° of the asked\n" +
		"facing). Success also needs it settled there by the deadline."],
	"pressed": ["leans on them", "pressed: once its deadline has passed (1.5 s + starting gap / 0.5 m/s), the share\n" +
		"of the episode the wrestler is leaning on the opponent (pushing with at least 5% of its\n" +
		"weight). Success also needs contact by the deadline; putting them down or out is a win."],
}

const ACTION_GROUPS := [
	["hand L", 0, 3], ["hand R", 3, 3], ["foot L", 6, 3], ["foot R", 9, 3], ["head", 12, 3],
	["effort", 15, 5], ["grip", 20, 2], ["twist", 22, 1], ["gaze", 23, 2], ["foot rot", 25, 6], ["pelvis", 31, 1],
	["walk", 32, 3],     # forward, left, turn for the footstep generator (absent in older replays)
]
const EFFECTORS := ["hand L", "hand R", "foot L", "foot R", "head"]

var train: Dictionary = {}
var training: Dictionary = {}
var chunk: Dictionary = {}     # live only: the ladder's chunk underway (train_info.chunk_eta)
var side_bars: Array = []      # live only: one-off schedules the run is in, the running A/B's (train_info.side_bars)
var pick_rungs := false        # live only: ladder rungs can be clicked (rung_picked); set before setup()
var trials: Array = []        # live: the open trials that touch this episode (meta "trials", train_info.trials_on)
var gate_type := ""            # the episode type the gate block shows ("" all: the mix the gate judges); meta "goal"
var shown_stage := ""          # the stage this replay is of (meta "stage"; a past rung's when live.py shows one)
var asked_stage = null         # live: a rung clicked whose replay hasn't arrived yet (null: none)

## Live: a ladder rung clicked, to see its episodes with the current policy ("" = back to the
## rung being climbed; replay_viewer writes it to live_goal.json for live.py).
signal rung_picked(stage: String)
var rung_spinners := {}        # live: pickable rung ("" the climbing one) -> its Throbber
var shown_body := ""           # live: the body region asked for (meta "body_req"), "" all
var pick_bodies := false       # live, body-randomized: the gate block's bodies can be clicked (body_picked)
var asked_body = null          # live: a body clicked whose replay hasn't arrived yet (null: none; "" all)
var body_spinners := {}        # body region ("" the A cell) -> its Throbber

## Live: a test body clicked in the gate block, to draw wrestler A's body only in its region
## ("" = all bodies; replay_viewer writes it to live_goal.json "body" for live.py).
signal body_picked(body: String)


## Live: spin the throbber on the body cell asked for (null: none).
func show_body_asked(body) -> void:
	asked_body = body
	for k in body_spinners:
		var t = body_spinners[k]
		if is_instance_valid(t):
			t.visible = body != null and str(body) == str(k)


## Live: spin the throbber on the rung whose episodes were asked for and are on their way
## (null: none; "" the climbing rung, going back to the climb).
func show_asked(stage) -> void:
	asked_stage = stage
	for k in rung_spinners:
		var t = rung_spinners[k]
		if is_instance_valid(t):
			t.visible = stage != null and str(stage) == str(k)
var dt := 0.02
var frame := 0
var card: PanelContainer
var actions: ActionBars
var reward_box: PanelContainer
var strip: HBoxContainer    # bottom, full width above the seek bar: actions | reward charts
var legend: GridContainer
var chart_cursors: Array = []
var charts: Array = []      # the card's Trends charts, sharing its spare height (_fit_card)
var split := {}             # how the card folds its two charts into one (_set_compact)
var compact := false
var rest_wide := -1.0       # the card's height less its charts, last seen with two
var legend_labels := {}     # term (or "total", "V(s)", "return", "error") -> its Label in the legend


func setup(data: Dictionary) -> void:
	set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	train = data.get("train", {})
	training = data.get("meta", {}).get("training", {})
	chunk = data.get("meta", {}).get("chunk", {})
	side_bars = data.get("meta", {}).get("side_bars", [])
	shown_stage = str(data.get("meta", {}).get("stage", ""))
	gate_type = str(data.get("meta", {}).get("goal", ""))
	trials = data.get("meta", {}).get("trials", [])
	shown_body = str(data.get("meta", {}).get("body_req", ""))
	pick_bodies = pick_rungs and (data.get("meta", {}).get("body", {}) as Dictionary).get("difficulty") != null
	dt = data.get("dt", 0.02)
	var col := VBoxContainer.new()
	col.position = Vector2(LEFT, CARD_TOP)
	col.custom_minimum_size = Vector2(CARD_W, 0)
	col.add_theme_constant_override("separation", 10)
	col.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(col)
	if not training.is_empty():
		card = _card()
		card.name = "training_card"  # (named: the announcer's [arrow:] finds it)
		col.add_child(card)
	# the bottom strip, the card margins wide; place_above() sets its bottom edge
	strip = HBoxContainer.new()
	strip.name = "strip"
	strip.add_theme_constant_override("separation", 10)
	strip.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(strip)
	strip.anchor_left = 0.0
	strip.anchor_right = 1.0
	strip.anchor_top = 1.0
	strip.anchor_bottom = 1.0
	strip.offset_left = LEFT
	strip.offset_right = -LEFT
	strip.grow_vertical = Control.GROW_DIRECTION_BEGIN
	place_above(get_viewport_rect().size.y - 58.0)
	if SHOW_ACTIONS and train.has("action"):
		var ap := _actions_panel()
		ap.name = "actions"
		strip.add_child(ap)
	if (training.get("teacher", {}).get("nominal", {}) as Dictionary).size() >= 2:
		var mc := _mix_card()
		mc.name = "mix"
		strip.add_child(mc)
	if (training.get("body_teacher", {}).get("nominal", {}) as Dictionary).size() >= 2:
		var mb := _mix_card(true)
		mb.name = "mix_body"
		strip.add_child(mb)
	if (training.get("rehearse_teacher", {}).get("nominal", {}) as Dictionary).size() >= 2:
		var mr := _mix_card(false, true)
		mr.name = "mix_rehearse"
		strip.add_child(mr)
	if not (training.get("ladder", []) as Array).is_empty():
		var lc := _ladder_card()
		lc.name = "ladder"
		strip.add_child(lc)
	if train.has("reward"):
		reward_box = _reward_panel()
		reward_box.name = "reward"
		reward_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		strip.add_child(reward_box)


## Rest the bottom strip's lower edge at y (the seek bar's top, less a gap).
func place_above(y: float) -> void:
	if strip:
		strip.offset_bottom = y - get_viewport_rect().size.y
		strip.offset_top = strip.offset_bottom
	_fit_card(y)


func update(t: float) -> void:
	var n: int = train.get("reward", []).size()
	if n == 0:
		return
	frame = clampi(int(round(t / dt)), 0, n - 1)
	var x := float(frame) / maxf(n - 1, 1)
	for c in chart_cursors:
		c.at = x
		c.queue_redraw()
	if actions:
		actions.frame = frame
		actions.queue_redraw()
	_update_legends()


# ---------------------------------------------------------------- the card
func _card() -> PanelContainer:
	var p := _panel()
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 3)
	col.mouse_filter = Control.MOUSE_FILTER_IGNORE
	p.add_child(col)
	col.add_child(Style.label("TRAINING", 10, Style.INK_SOFT, 800))
	var name_row := HBoxContainer.new()
	name_row.add_theme_constant_override("separation", 10)
	name_row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	col.add_child(name_row)
	name_row.add_child(Style.label(str(training.get("run", "?")), 16, Style.INK, 800))
	if not chunk.is_empty() or side_bars.any(func(sb): return str(sb.get("label", "")) == ""):
		name_row.add_child(_progress_bars())
	var steps = training.get("steps")
	var saved = training.get("saved")
	var sub := "%s  ·  %s" % [_steps_text(steps), str(training.get("file", ""))]
	if saved is float:
		sub += "  ·  saved %s" % Time.get_datetime_string_from_unix_time(int(saved) + _tz_offset(), true).substr(11, 5)
	col.add_child(Style.label(sub, 11, Style.INK_SOFT, 700))
	if not chunk.is_empty():
		col.add_child(_chunk_label())
	for sb in side_bars:          # a labelled side bar (the A/B's, a trial's): its line, its bar full width under it
		if str(sb.get("label", "")) != "":
			col.add_child(_side_line(sb))
			if sb.get("frac") != null:     # (a queued-trials line or a verdict has none)
				col.add_child(_side_bar(sb))

	var evals: Array = training.get("evals", [])
	var gate = training.get("gate")
	# the goal shown (live: the number keys) narrows the block to that episode type's tests, where
	# the evaluations broke success down by type and this replay is of the run's own stage
	var typed := gate_type if not evals.is_empty() and shown_stage == str(training.get("stage", shown_stage)) \
		and (evals[-1].get("types", {}) as Dictionary).has(gate_type) else ""
	if typed != "":
		evals = evals.map(func(e): return _typed_eval(e, typed))
	if not evals.is_empty():
		col.add_child(_rule())
		var last: Dictionary = evals[-1]
		var whole: Dictionary = training["evals"][-1]
		var conds := _gate_conds(training)
		var head := Style.label("GATE TO THE NEXT STAGE" + ("  ·  %s ONLY" % typed.replace("_", " ").to_upper()
			if typed != "" else ""), 10, Style.INK_SOFT, 800)
		head.mouse_filter = Control.MOUSE_FILTER_PASS
		head.tooltip_text = _gate_tip(gate, conds) + "\n\nLatest evaluation:" + _eval_text(whole)
		if typed != "":
			head.tooltip_text += "\n\nShowing the %s episodes alone (the goal on screen; 0 random shows them all).\n" % typed + \
				"The gate itself judges the whole mix (%.2f now), each type weighted by its share;\n" % \
				float(whole.get("success", 0.0)) + "the rows below hold this type to the same bar as a guide." + \
				("\nEach evaluation plays only a few %s episodes per body, so these numbers are\n" % typed +
				"its last %d evaluations together." % int(last.get("pooled", {}).get("chunks", 1))
				if int(last.get("pooled", {}).get("chunks", 1)) > 1 else "")
		col.add_child(_trial_tag(head))
		var bodies: Dictionary = last.get("bodies", {})
		var success_ok: bool = gate is float and float(last.get("success", 0.0)) >= gate
		col.add_child(_gate_row(("passed %s tests" % typed.replace("_", " ") if typed != "" else "passed tests") +
			(" (mean)" if not bodies.is_empty() else ""),
			"%.2f" % float(last.get("success", 0.0)),
			" / %.2f" % gate if gate is float else "", success_ok and _bodies_ok(last, gate, []),
			"success: the share of the test episodes that %s.\n" % _success_meaning() +
			("The gate needs at least %.2f" % gate if gate is float else "") + \
			(" on every test body (the row below), not just on average." if not bodies.is_empty() else ".") + \
			"\n\nThe gate (the whole block) is the exam: every training chunk the ladder replays\n" +
			"test episodes with the noise off and promotes the policy only when every row passes."))
		if not bodies.is_empty():
			col.add_child(_bodies_row(bodies, gate, _gate_conds(training), float(last.get("success", 0.0))))
		for c in conds:
			# the rung's extra conditions, e.g. mean track >= 0.5: the gate needs them all
			var key := str(c[0])
			var thr := float(c[1])
			var names: Array = GATE_TERMS.get(key, [key, key])
			col.add_child(_gate_row(names[0] + (" (all types)" if typed != "" else ""),
				"%.2f" % float(last[key]) if last.has(key) else "—",
				" / %s%.2f" % ["" if thr >= 0.0 else "≤ ", absf(thr)], _conds_ok(last, [c]),
				names[1] + "\n\nThis is the mean over the test episodes; the gate needs it %s %.2f." % \
					["at least" if thr >= 0.0 else "at most", absf(thr)] + \
				("\nThe evaluations keep it for the whole mix only, not per episode type." if typed != "" else "")))
		_forward_rows(col)
		var bars := EvalBars.new()
		bars.name = "gate_bars"
		bars.evals = evals
		bars.gate = gate if gate is float else -1.0
		bars.conds = conds
		bars.custom_minimum_size = Vector2(0, 28)
		bars.mouse_filter = Control.MOUSE_FILTER_PASS
		bars.tooltip_text = ("Only the %s tests (green: they reached the gate's bar).\n" % typed if typed != "" else "") + \
			"One bar per gate evaluation of this run, oldest first: its passed-tests share,\n" + \
			"the dashed line at the gate, the dark tick its weakest test body's share.\n" + \
			"Green = every condition passed on every body" + \
			(", and nothing forgotten above the detour." if training.has("forward") else ".")
		col.add_child(bars)
	elif training.has("forward") or (training.has("side_run") and gate is float):
		# a detour rung before its first gate eval (its baseline already measured), or a
		# run outside the ladder before its first check: the gate it is working toward
		col.add_child(_rule())
		var head := Style.label("GATE TO THE NEXT STAGE", 10, Style.INK_SOFT, 800)
		head.mouse_filter = Control.MOUSE_FILTER_PASS
		head.tooltip_text = _gate_tip(gate, _gate_conds(training)) + "\n\nNo gate evaluation yet (one after each training chunk)."
		col.add_child(_trial_tag(head))
		col.add_child(_gate_row("passed tests", "—", " / %.2f" % gate if gate is float else "", false,
			"success: the share of the test episodes that %s.\nNo gate evaluation yet." % _success_meaning()))
		_forward_rows(col)

	var history: Dictionary = training.get("history", {})
	var scalars: Dictionary = training.get("scalars", {})
	var shown := TRENDS.filter(func(t): return history.has(t[0]) or scalars.has(t[0]))
	if shown.is_empty():
		return p
	var mark := float(steps) if (steps is float or steps is int) else -1.0
	# both charts on one step axis: the whole run's
	var s0 := INF
	var s1 := -INF
	for t in shown:
		var pts: Array = history.get(t[0], [])
		if pts.size() >= 2:
			s0 = minf(s0, float(pts[0][0]))
			s1 = maxf(s1, float(pts[-1][0]))
	var eval_ticks := []
	for ev in training.get("evals", []):
		if ev.has("step"):
			eval_ticks.append([float(ev["step"]), _gate_ok(ev, training.get("gate"), _gate_conds(training))])

	# 1. how training itself is going: everything but the score
	col.add_child(_rule())
	var head := Style.label("PROGRESS OVER THE RUN", 10, Style.INK_SOFT, 800)
	head.mouse_filter = Control.MOUSE_FILTER_PASS
	head.tooltip_text = "Training's own numbers (TensorBoard) over every step of this run, left to right.\n" + \
		"Solid lines share one scale, 0 at the bottom to 100% at the top (more, with a line at 100%,\n" + \
		"when the difficulties are drawn here and one went past it); dashed lines each have\n" + \
		"their own, with their first and last values at the ends (lines lightly smoothed). The coral line marks where this\n" + \
		"policy was saved; the legend gives the values there. Hover a name for the real quantity.\n" + \
		"Ticks along the bottom: gate evaluations (green = passed)." + \
		("\n\nA dotted grey rule: steps this run never trained, left out of the axis (the ladder was\n" + \
		"away on a detour and came back with the detour's policy, its step count far on)." if training.has("gaps") else "")
	col.add_child(head)
	var chart := _trends(s0, s1, mark, eval_ticks)
	chart.name = "trends"
	var key := _trend_key()
	for t in shown:
		if t[1] != "score":
			_add_trend(chart, key, t, history, scalars)
	col.add_child(chart)
	col.add_child(key)

	# 2. the score against the difficulties that make it harder to earn
	var diff: Dictionary = training.get("difficulty", {})
	var score := shown.filter(func(t): return t[1] == "score")
	var has_dials := DIALS.keys().any(func(d): return (diff.get(d, []) as Array).size() >= 2) \
		or not (diff.get("by_type", {}) as Dictionary).is_empty()
	if score.is_empty() and not has_dials:
		return p
	var head2 := Style.label("SCORE AND DIFFICULTY", 10, Style.INK_SOFT, 800)
	head2.mouse_filter = Control.MOUSE_FILTER_PASS
	head2.tooltip_text = "The training score (dashed, on its own scale) over the run, with what makes it harder\n" + \
		"to earn: shaded steps are the rung's difficulty and the dials it drives (0 - 100%, or\n" + \
		"higher once a difficulty trains past 100%: the chart grows to fit, with a line at 100%), and\n" + \
		"on a stage of several episode types each type's own difficulty is a line in its colour\n" + \
		"(the rung's difficulty is then their mean at the nominal shares). A score that holds\n" + \
		"while the difficulties climb is a policy getting better. The legend gives each value at the\n" + \
		"coral line (the policy shown); \"100 → 123%\" means it has moved on to 123% since."
	col.add_child(head2)
	var chart2 := _trends(s0, s1, mark, eval_ticks)
	var key2 := _trend_key()
	for t in score:
		_add_trend(chart2, key2, t, history, scalars)
	for d in DIALS:
		var stairs: Array = diff.get(d, [])
		if stairs.size() < 2:
			continue
		var spec: Array = DIALS[d]
		chart2.dials.append([stairs, spec[1]])
		key2.add_child(_key_item("%s  %s" % [spec[0], _dial_pct(stairs, mark)], spec[1],
			SWATCH_BOX, spec[2] + "\n\nOver this run:" + _stairs_text(stairs)))
	# a difficulty per episode type (sumo/difficulty.py TypedAdapter)
	var by_type: Dictionary = diff.get("by_type", {})
	var spare_t := 0
	for t in by_type:
		var stairs: Array = by_type[t]
		if stairs.is_empty():
			continue
		var c: Color = TYPE_COLORS.get(t, SPARE_COLORS[spare_t % SPARE_COLORS.size()])
		if not TYPE_COLORS.has(t):
			spare_t += 1
		chart2.type_dials.append([stairs, c])
		key2.add_child(_key_item("%s  %s" % [_type_name(str(t)), _dial_pct(stairs, mark)], c,
			SWATCH_LINE, ("%s difficulty: this episode type's own difficulty. Each type's episodes move\n" % str(t)) +
			"its own (same rule as the rung's) and run at its dials, so a type the policy has\n" +
			"mastered gets harder while one it struggles with stays easier. The rung's\n" +
			"difficulty is their mean at the nominal shares. Past 100% it trains harder than the\n" +
			"gate judges (stronger shoves), and the chart grows to fit.\n\nOver this run:" + _stairs_text(stairs)))
	chart2.name = "difficulty_chart"
	col.add_child(chart2)
	col.add_child(key2)
	# a short window has no room for two charts: then the first takes the score and the
	# difficulties too (lines and shading, legend items for the score and dials only;
	# the per-type values are in the difficulty item's hover), and the second hides
	var extra_items := []
	var spare_chart := Trends.new()     # (a throwaway: _add_trend wants a chart)
	for t in score:
		_add_trend(spare_chart, key, t, history, scalars)
		extra_items.append(key.get_child(-1))
	spare_chart.free()
	var type_tip := ""
	for t in by_type:
		if not (by_type[t] as Array).is_empty():
			type_tip += "\n  %s: %s" % [str(t), _dial_pct(by_type[t], mark)]
	for d in DIALS:
		var stairs: Array = diff.get(d, [])
		if stairs.size() < 2:
			continue
		var spec: Array = DIALS[d]
		var tip: String = spec[2] + "\n\nOver this run:" + _stairs_text(stairs)
		if d == "difficulty" and type_tip != "":
			tip += "\n\nEach episode type's own (the thin lines):" + type_tip
		key.add_child(_key_item("%s  %s" % [spec[0], _dial_pct(stairs, mark)], spec[1],
			SWATCH_BOX, tip))
		extra_items.append(key.get_child(-1))
	split = {"chart": chart, "base": chart.series.duplicate(), "into": chart2,
		"wide": [head2, chart2, key2], "compact": extra_items}
	_set_compact(false)
	return p


## Two charts (score and difficulties on their own) or, compact, one with them all.
func _set_compact(on: bool) -> void:
	compact = on
	var c1: Trends = split["chart"]
	var c2: Trends = split["into"]
	c1.series = (split["base"] + c2.series) if on else split["base"].duplicate()
	c1.dials = c2.dials if on else []
	c1.type_dials = c2.type_dials if on else []
	c1.queue_redraw()
	for n in split["wide"]:
		n.visible = not on
	for n in split["compact"]:
		n.visible = on


## An episode type's short name in the difficulty legend.
static func _type_name(t: String) -> String:
	return {"forward": "walk fwd", "backward": "walk back", "still": "stand still"}.get(t, t)


func _trends(s0: float, s1: float, mark: float, ticks: Array) -> Trends:
	var chart := Trends.new()
	chart.s_lo = s0
	chart.s_hi = s1
	chart.mark_step = mark
	chart.evals = ticks
	chart.gaps = training.get("gaps", [])
	chart.custom_minimum_size = Vector2(0, CHART_H)
	chart.mouse_filter = Control.MOUSE_FILTER_IGNORE
	charts.append(chart)
	return chart


func _trend_key() -> GridContainer:
	var key := GridContainer.new()
	key.columns = 2
	key.add_theme_constant_override("h_separation", LEGEND_SEP)
	key.add_theme_constant_override("v_separation", 0)
	key.mouse_filter = Control.MOUSE_FILTER_IGNORE
	return key


## One TRENDS line on `chart`, its legend item in `key`.
func _add_trend(chart: Trends, key: GridContainer, t: Array, history: Dictionary, scalars: Dictionary) -> void:
	var rng: Array = t[3]
	var own: bool = t[4]
	if t[1] == "lifespan":
		var ml = training.get("max_ep_len")
		if ml is float or ml is int:
			rng = [0.0, float(ml)]
		else:
			own = true
	chart.series.append([history.get(t[0], []), t[2], rng, own])
	var now = scalars.get(t[0])
	var txt: String = t[1]
	var real := ""
	if now is float or now is int:
		real = _fmt(float(now))
		txt += "  " + (real if own else "%d%%" % roundi(100.0 * _norm(float(now), rng)))
	var tip: String = t[5]
	if real != "":
		tip += "\n\nAt this policy: %s = %s" % [t[0], real]
		if t[1] == "lifespan" and not own:
			tip += " of %d possible" % int(rng[1])
	key.add_child(_key_item(txt, t[2], SWATCH_DASH if own else SWATCH_LINE, tip))


## A staircase's value at `step` (its last before it; < 0: its latest).
static func _stairs_at(stairs: Array, step: float) -> float:
	var now := float(stairs[0][1])
	for st in stairs:
		if step < 0.0 or float(st[0]) <= step:
			now = float(st[1])
	return now


## A dial's value at the saved policy (the coral line), and where it is now if it
## has moved since (the policy shown is often best.zip, from earlier in the run).
static func _dial_pct(stairs: Array, mark: float) -> String:
	var at := roundi(100.0 * _stairs_at(stairs, mark))
	var now := roundi(100.0 * float(stairs[-1][1]))
	return "%d%%" % at if now == at else "%d → %d%%" % [at, now]


static func _stairs_text(stairs: Array) -> String:
	var out := ""
	for st in stairs:
		out += "\n  %.1fM steps: %d%%" % [float(st[0]) / 1e6, roundi(100.0 * float(st[1]))]
	return out


## Share the room between the card's top and the bottom strip's (whose lower edge is
## at y) among the card's charts, CHART_H to CHART_MAX_H each: a taller window, taller charts.
## Too little room for two at CHART_H: one chart (_set_compact); back to two once they fit.
func _fit_card(y: float) -> void:
	if card == null or charts.is_empty():
		return
	var room := y - (strip.get_combined_minimum_size().y if strip else 0.0) - 12.0 - CARD_TOP
	var shown := charts.filter(func(c): return c.visible)
	var rest := card.get_combined_minimum_size().y
	for c in shown:
		rest -= c.custom_minimum_size.y
	if not split.is_empty():
		if not compact:
			rest_wide = rest
			if (room - rest) / 2.0 < CHART_H:
				_set_compact(true)
				return            # (measured again next frame, laid out compact)
		elif rest_wide > 0.0 and (room - rest_wide) / 2.0 >= CHART_H + 6.0:
			_set_compact(false)
			return
	var each := clampf((room - rest) / maxf(shown.size(), 1), CHART_H, CHART_MAX_H)
	for c in shown:
		if absf(c.custom_minimum_size.y - each) > 0.5:
			c.custom_minimum_size.y = each


# ---------------------------------------------------------------- the episode mix
## The teacher's episode-type shares over the run as a stacked chart, a legend with
## each type's share where this policy was saved (its nominal one on hover). `body`:
## the body teacher's region shares instead (meta training "body_teacher"); `rehearse`:
## the rehearsal teacher's stage shares (meta training "rehearse_teacher").
func _mix_card(body := false, rehearse := false) -> PanelContainer:
	var tm: Dictionary = training["rehearse_teacher" if rehearse else ("body_teacher" if body else "teacher")]
	var remembered: Dictionary = tm.get("remembered", {})
	var slips: Dictionary = tm.get("slip", {})
	var nominal: Dictionary = tm["nominal"]
	var labels: Dictionary = tm.get("labels", {})
	var types: Array = nominal.keys()
	var colors := {}
	var spare := 0
	var looks: Dictionary = training.get("bodies", {}) if body else {}
	for t in types:
		if looks.has(t):
			# the colour a made-up wrestler of that size wears (Style.size_skin)
			var st: Array = looks[t].get("size_t", [0.5, 0.5])
			colors[t] = Style.size_skin(float(st[0]), float(st[1]))
		elif rehearse:
			# stages: hues spread round the wheel (golden angle), soft like the rest
			colors[t] = Color.from_hsv(fmod(0.07 + 0.381966 * types.find(t), 1.0), 0.42, 0.84)
		elif TYPE_COLORS.has(t):
			colors[t] = TYPE_COLORS[t]
		else:
			colors[t] = SPARE_COLORS[spare % SPARE_COLORS.size()]
			spare += 1
	# the shares were nominal until the teacher's first update
	# from where the run's progress charts start (a run's steps count on from the
	# rungs before it, so not from 0)
	var s0 := INF
	for tag in training.get("history", {}):
		var series: Array = training["history"][tag]
		if not series.is_empty():
			s0 = minf(s0, float(series[0][0]))
	var pts: Array = []
	var hist: Array = tm.get("history", [])
	if s0 == INF:
		s0 = float(hist[0][0]) if not hist.is_empty() else 0.0
	if hist.is_empty() or float(hist[0][0]) > s0:
		pts.append([s0, nominal, {}])
	for h in hist:
		pts.append([float(h[0]), h[1], h[2] if h.size() > 2 else {}])
	var steps = training.get("steps")
	var mark := float(steps) if (steps is float or steps is int) else -1.0

	var p := _panel()
	p.custom_minimum_size = Vector2(MIX_W, 0)
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 3)
	col.mouse_filter = Control.MOUSE_FILTER_IGNORE
	p.add_child(col)
	var head := Style.label("REHEARSAL MIX" if rehearse else ("BODY MIX" if body else "EPISODE MIX"), 10, Style.INK_SOFT, 800)
	head.mouse_filter = Control.MOUSE_FILTER_PASS
	if rehearse:
		head.tooltip_text = "The earlier stages kept in training on the rehearsal workers (so they are not forgotten)
" + 			"and how much of their episodes each got over the run, oldest left; dashed lines are the even
" + 			"nominal shares. The rehearsal teacher leans toward the stages slipping: success under its
" + 			"best so far (up to 3x, down to half the nominal share).
" + 			"⚠ marks a rung the regression check found forgotten: every rung above it rehearses it, and
" + 			"it counts as slipping from the success it once had (its own policy's), not from its first
" + 			"scores here. The coral line marks where this policy was saved."
	elif body:
		head.tooltip_text = "Which sizes of wrestler training practised over the run, oldest left. The height x weight\n" + \
			"plane is split into regions, one per gate test body (each size goes to the nearest test\n" + \
			"body); each starts at its natural share of the random sizes (dashed lines). Every 100\n" + \
			"training episodes the body teacher leans toward the regions whose success trails the rest\n" + \
			"(within half to twice the natural share), and leaves out regions failing with no progress.\n" + \
			"Only training's sampling moves: the gate still tests every body alike.\n" + \
			"The coral line marks where this policy was saved." + \
			("\n\nThis run had no body teacher: every region stayed at its natural share." if tm.get("fixed") else "")
	else:
		head.tooltip_text = "The kinds of episode this stage mixes (its episode types) and how much of training
	" + 		"each got over the run, oldest left. Each starts at its nominal share (dashed lines); every 100
	" + 		"training episodes the teacher leans the mix toward the types whose success trails the rest
	" + 		"(within half to twice the nominal share), and leaves out types failing with no progress.
	" + 		"Only training's sampling moves: the difficulty, the gate and the pundit score always judge
	" + 		"every type at its nominal share. The coral line marks where this policy was saved."
	col.add_child(head)
	var sub := Style.label("natural · no teacher" if tm.get("fixed") else (
		"⚠ %d forgotten" % remembered.size() if not remembered.is_empty() else "share · dark = passed"),
		11, Style.CORAL.darkened(0.15) if not remembered.is_empty() else Style.INK_SOFT, 700)
	sub.clip_text = true
	sub.mouse_filter = Control.MOUSE_FILTER_PASS
	sub.tooltip_text = ("Each band is a rehearsed stage's" if rehearse else ("Each band is a body region's" if body else "Each band is an episode type's")) + 		" share of training (the teacher's). Its darker part,
	" + 		"at the bottom of the band, is the share of that type's training episodes that passed
	" + 		"(succeeded as the gate counts it, at training's difficulty), the paler part those that
	" + 		"failed: each type's success over its last ~50 episodes (the teacher's own average; before
	" + 		"the teacher kept it, the training log's). Hover the chart for the numbers."
	col.add_child(sub)
	var chart := MixChart.new()
	chart.pts = pts
	chart.types = types
	chart.colors = colors
	chart.labels = labels
	chart.nominal = nominal
	chart.mark_step = mark
	chart.s0 = s0
	chart.s1 = maxf(float(pts[-1][0]), mark)
	chart.gaps = training.get("gaps", [])
	chart.custom_minimum_size = Vector2(0, 64)
	chart.size_flags_vertical = Control.SIZE_EXPAND_FILL
	chart.mouse_filter = Control.MOUSE_FILTER_PASS
	col.add_child(chart)
	# The key: the entry nearest the saved policy (the last one, without a mark). Nearest,
	# not the last before it: an adopted policy is saved just before its new run's first
	# entry, and the last one before it can be from the run's earlier stretch, long ago.
	var now: Dictionary = pts[0][1]
	var ok_now: Dictionary = {}
	var best := INF
	for q in pts:
		var d := 0.0 if mark < 0.0 else absf(float(q[0]) - mark)
		if d <= best or mark < 0.0:
			best = d
			now = q[1]
			if not (q[2] as Dictionary).is_empty():
				ok_now = q[2]
	var key := VBoxContainer.new()
	key.add_theme_constant_override("separation", 0)
	key.mouse_filter = Control.MOUSE_FILTER_IGNORE
	for t in types:
		var name := str(labels.get(t, t))
		var share := float(now.get(t, nominal[t]))
		var nom := float(nominal[t])
		var tip := "%s (%s \"%s\"): %d%% of training episodes where this policy was saved,
" % 			[name, "rehearsed stage" if rehearse else ("body region" if body else "episode type"), t,
			roundi(100.0 * share)] + ("nominal %d%% (an even share of the rehearsal workers)." % roundi(100.0 * nom) if rehearse
			else "nominal %d%% (what the difficulty, the gate and the pundit score judge it at)." % roundi(100.0 * nom))
		if ok_now.has(t):
			tip += "
%d%% of its training episodes pass, %d%% fail (its last ~50)." % 				[roundi(100.0 * float(ok_now[t])), 100 - roundi(100.0 * float(ok_now[t]))]
		if slips.has(t):
			tip += "
Slip %d points under its best%s." % [roundi(100.0 * float(slips[t])),
				" (its remembered %d%%)" % roundi(100.0 * float(remembered[t])) if remembered.has(t) else ""]
		if remembered.has(t):
			tip += "
⚠ FORGOTTEN: the regression check found it under its own policy's success (%d%%);
" % 				roundi(100.0 * float(remembered[t])) + "rehearsed until a later check finds it remembered."
		var item := _key_item("%s%s  %d%%" % ["⚠ " if remembered.has(t) else "", name, roundi(100.0 * share)],
			colors[t], SWATCH_BOX, tip)
		item.custom_minimum_size.x = 0.0   # one column, the card's narrow width
		key.add_child(item)
	col.add_child(key)
	return p


# ---------------------------------------------------------------- the ladder climb
## The ladder's rungs in order, the one it is climbing now highlighted (meta training
## "ladder", "ladder_at"; without "ladder_at", this replay's own stage).
func _ladder_card() -> PanelContainer:
	var rungs: Array = training["ladder"]
	var at := str(training.get("ladder_at", training.get("stage", "")))
	var here := rungs.find(at)
	var view := rungs.find(shown_stage) if rungs.has(shown_stage) else here   # kept in view
	var p := _panel()
	p.custom_minimum_size = Vector2(LADDER_W, 0)
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 0)
	col.mouse_filter = Control.MOUSE_FILTER_IGNORE
	p.add_child(col)
	var head := Style.label("LADDER CLIMB", 10, Style.INK_SOFT, 800)
	head.mouse_filter = Control.MOUSE_FILTER_PASS
	head.tooltip_text = "The ladder's rungs (scripts/ladder.py), first at the top. The highlighted one is\n" + \
		"the rung the ladder is climbing now (the last run started in runs/ladder.log)." + \
		("\nThis replay is from \"%s\"." % training["stage"] if training.has("stage") else "")
	col.add_child(head)
	var gap := Control.new()
	gap.custom_minimum_size = Vector2(0, 3)
	gap.mouse_filter = Control.MOUSE_FILTER_IGNORE
	col.add_child(gap)
	# one column in a clipped window as tall as the strip lets it be (it never sets the
	# strip's height), slid so the current rung sits in the middle; the rungs far
	# before or after it fall out of view
	var window := Control.new()
	window.clip_contents = true
	window.custom_minimum_size = Vector2(0, 30)
	window.size_flags_vertical = Control.SIZE_EXPAND_FILL
	window.mouse_filter = Control.MOUSE_FILTER_IGNORE
	col.add_child(window)
	var into := VBoxContainer.new()
	into.add_theme_constant_override("separation", 0)
	into.mouse_filter = Control.MOUSE_FILTER_IGNORE
	window.add_child(into)
	window.resized.connect(_slide_ladder.bind(window, into, view))
	# each rung's state (meta training "ladder_status"; older replays: passed below the
	# current rung, ahead above it). Above a detour, rungs already worked on are marked:
	# "↺" passed (re-gated on the way back up), "◐ N%" worked on (adopts the detour's policy)
	var status: Dictionary = training.get("ladder_status", {})
	var detour := status.values().any(func(e): return str(e.get("state", "")) in ["regate", "worked"])
	var side: Dictionary = training.get("side_run", {})
	if not side.is_empty():
		head.text = "OFF THE LADDER"
		var note := str(side.get("note", ""))
		head.tooltip_text = ("\"%s\" is a run outside the ladder (a one-off: its own script, not a rung;\n" % str(side.get("run", ""))) + \
			"runs/<run>/run_info.json says what it trains). The highlighted rung is the stage it\n" + \
			"trains on; rungs above it marked ↺ / ◐ are the ones its policy has worked on, which it\n" + \
			"rehearses and is checked against (NOT FORGOTTEN rows in the card), as a detour would." + \
			("" if note == "" else "\n\n" + note)
	elif detour:
		head.text = "LADDER CLIMB · DETOUR"
		head.tooltip_text += "\n\nA detour: the rung being climbed was added below rungs its policy had already\n" + \
			"worked on (docs/glossary.md \"Worked on\"). It rehearses them forward and must not forget\n" + \
			"them; climbing back up, ↺ rungs (passed) are re-gated with the newer policy and ◐ rungs\n" + \
			"(worked on, not passed; at the difficulty shown) adopt it."
	for i in rungs.size():
		var cur := i == here
		var e: Dictionary = status.get(str(rungs[i]), {})
		var state := str(e.get("state", "now" if cur else ("passed" if here >= 0 and i < here else "ahead")))
		var txt := "%d  %s" % [i + 1, str(rungs[i])]
		var tip := ("  (this run trains here)" if not side.is_empty() else "  (climbing now)") if cur \
			else ("  (passed)" if state == "passed" else "")
		var ink: Color = Style.INK if cur else (Style.INK_SOFT if state == "passed" else Style.GRAY_3)
		if state == "regate":
			var rg: Dictionary = e.get("regate", {})
			txt += "  ↺"
			ink = Style.INK_SOFT
			tip = "  (passed before this detour; re-gated with its policy on the way back up%s)" % (
				"" if rg.is_empty() else ": %s, gate score %.2f" % ["holds" if rg.get("ok") else "LOST",
					float(rg.get("gate_score", 0.0))])
		if e.has("forgotten") and (e["forgotten"] as Dictionary).get("relearned") is Dictionary:
			var fg: Dictionary = e["forgotten"]
			var rl: Dictionary = fg["relearned"]
			txt += "  ↻ %d%%" % roundi(100.0 * float(rl.get("success", 0.0)))
			tip = ("  (passed, forgotten when %s passed (%d%% here), then passed again at %d%% (%s).\n" +
				"   Every rung above still rehearses it until a regression check finds it remembered.)") % [
				str(fg.get("by", "?")), roundi(100.0 * float(fg.get("success", 0.0))),
				roundi(100.0 * float(rl.get("success", 0.0))), str(rl.get("t", "?"))]
		elif e.has("forgotten"):
			var fg: Dictionary = e["forgotten"]
			txt += "  ⚠ %d%%" % roundi(100.0 * float(fg.get("success", 0.0)))
			ink = Style.CORAL.darkened(0.15)
			var each := ""
			for b in (fg.get("bodies", {}) as Dictionary):
				each += "%s%s %d%%" % ["" if each.is_empty() else ", ", b, roundi(100.0 * float(fg["bodies"][b]))]
			tip = "  (passed, then FORGOTTEN: after %s passed, its policy scored %d%% here against this rung's
" % [
				str(fg.get("by", "?")), roundi(100.0 * float(fg.get("success", 0.0)))] + 				"   own policy's %d%%%s. Every rung above rehearses it until a later regression
" % [
				roundi(100.0 * float(fg.get("own_success", 0.0))), "" if each.is_empty() else " (" + each + ")"] + 				"   check finds it remembered.)"
		elif state == "worked":
			var dv = e.get("difficulty")
			txt += "  ◐" + (" %d%%" % roundi(100.0 * float(dv)) if dv != null else "")
			ink = Style.INK_SOFT
			tip = "  (worked on before this detour, not passed%s: rehearsed forward now, and it adopts\n" % (
				"" if dv == null else ", difficulty %d%%" % roundi(100.0 * float(dv))) + \
				"   the detour's policy when the climb gets back to it)"
		# live: rungs the policy has been through (passed below, worked on above a detour)
		# can be shown with it; the one shown now (a past rung's replay) is ringed
		var shown := str(rungs[i]) == shown_stage and not cur
		var asked := asked_stage != null and str(asked_stage) == str(rungs[i])
		var pickable := pick_rungs and (cur or state in ["passed", "regate", "worked"])
		if shown:
			txt = "▶ " + txt
		var l := Style.label(txt, 10, ink, 800 if cur or shown else 700)
		l.clip_text = true
		l.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		l.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		var tooltip := "%s%s" % [rungs[i], tip]
		if shown:
			tooltip += "\n\nShowing this rung with the current policy, as its rehearsal workers see it\n" + \
				"(passed: finished, no hand-hold; worked on: at its own difficulty)."
		var line := HBoxContainer.new()
		line.add_theme_constant_override("separation", 3)
		line.mouse_filter = Control.MOUSE_FILTER_IGNORE
		line.add_child(l)
		var pick := "" if cur else str(rungs[i])
		if pickable:
			# a throbber at the row's end while this rung's episodes are on their way
			var spin := Throbber.new(9.0, Style.INK)
			spin.size_flags_vertical = Control.SIZE_SHRINK_CENTER
			spin.visible = asked or (cur and asked_stage != null and str(asked_stage) == "")
			line.add_child(spin)
			rung_spinners[pick] = spin
		# the row's box: the climbing rung filled, the one shown ringed (pickable rungs
		# are buttons: filled and outlined on hover)
		var fill := Color(TrainPanel.HIGHLIGHT, 0.22) if cur else Color(0, 0, 0, 0)
		var edge := TrainPanel.HIGHLIGHT if shown else Color(0, 0, 0, 0)
		var normal := Style.box(fill, 5, Vector2(4, 1 if pickable else 0))
		normal.border_color = edge
		normal.set_border_width_all(1 if edge.a > 0.0 else 0)
		var box := PanelContainer.new()
		box.add_theme_stylebox_override("panel", normal)
		box.mouse_filter = Control.MOUSE_FILTER_PASS
		box.tooltip_text = tooltip
		box.add_child(line)
		if pickable:
			var hover := Style.box(Color(TrainPanel.HIGHLIGHT, 0.34) if cur else Color(Style.GRAY_2, 0.8), 5, Vector2(4, 1))
			hover.border_color = Style.INK_SOFT
			hover.set_border_width_all(1)
			box.mouse_filter = Control.MOUSE_FILTER_STOP
			box.mouse_default_cursor_shape = Control.CURSOR_POINTING_HAND
			box.mouse_entered.connect(func(): box.add_theme_stylebox_override("panel", hover))
			box.mouse_exited.connect(func(): box.add_theme_stylebox_override("panel", normal))
			if not cur:
				box.tooltip_text += "\n\nClick: this rung's episodes with the current policy (its goals on the number keys)."
			elif shown_stage != str(rungs[i]):
				box.tooltip_text += "\n\nClick: back to this rung's own episodes."
			box.gui_input.connect(func(ev: InputEvent):
				if ev is InputEventMouseButton and ev.pressed and ev.button_index == MOUSE_BUTTON_LEFT:
					rung_picked.emit(pick))
		# a 2 px gap under each row, so neighbouring hover boxes stay apart
		var m := MarginContainer.new()
		m.add_theme_constant_override("margin_bottom", 2 if pick_rungs else 0)
		m.mouse_filter = Control.MOUSE_FILTER_IGNORE
		m.add_child(box)
		into.add_child(m)
	return p


## Fit the ladder's rung list to its window's width and slide it so rung `here` sits
## mid-window (held at the ends rather than leaving a gap above the first or below the last).
func _slide_ladder(window: Control, list: VBoxContainer, here: int) -> void:
	var h := list.get_combined_minimum_size().y
	list.size = Vector2(window.size.x, h)
	if here < 0 or here >= list.get_child_count():
		list.position.y = 0.0
		return
	var row := 0.0
	for i in here:
		row += (list.get_child(i) as Control).get_combined_minimum_size().y
	var mid := row + (list.get_child(here) as Control).get_combined_minimum_size().y * 0.5
	list.position.y = clampf(window.size.y * 0.5 - mid, minf(window.size.y - h, 0.0), 0.0)

## One gate row: plain name, then the latest value against its threshold, green when it passes.
func _gate_row(name: String, val: String, thr: String, ok: bool, tip: String) -> Control:
	var row := HBoxContainer.new()
	row.mouse_filter = Control.MOUSE_FILTER_PASS
	row.tooltip_text = tip
	row.add_child(Style.label(name, 11, Style.INK_SOFT, 700))
	var sp := Control.new()
	sp.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	sp.mouse_filter = Control.MOUSE_FILTER_IGNORE
	row.add_child(sp)
	row.add_child(Style.label(val + thr, 12, Color("2f9e6f") if ok else Style.CORAL.darkened(0.15), 800))
	return row


## The gate per test body (body-randomized rungs judge each one: ladder.py passes):
## every body's passed-tests share, red where that body fails its gate.
func _bodies_row(bodies: Dictionary, gate, conds: Array, mean := 0.0) -> Control:
	var flow := HFlowContainer.new()
	flow.mouse_filter = Control.MOUSE_FILTER_PASS
	flow.add_theme_constant_override("h_separation", 4 if pick_bodies else 8)   # buttons pad themselves
	var tip := "Each test body's own passed-tests share. The gate is judged on every body\n" + \
		"separately (its other conditions too): the stage passes only when every one\n" + \
		"of these is green. Each is ~10-20 episodes, so one body can swing by 0.1-0.2\n" + \
		"between evaluations on luck alone. Each icon is that body, drawn to scale and in the\n" + \
		"colour a made-up wrestler of its size wears, filled up to its share over the gate's\n" + \
		"(full = at or past the gate)."
	flow.tooltip_text = tip
	var looks: Dictionary = training.get("bodies", {})
	# left to right by height, then weight (bodies without a look keep their order, last)
	var names := bodies.keys()
	var key := func(n) -> Vector2:
		var lk: Dictionary = looks.get(n, {})
		return Vector2(float(lk.get("height_cm", INF)), float(lk.get("weight_kg", INF)))
	names.sort_custom(func(a, b): return key.call(a) < key.call(b))
	if pick_bodies:
		# "A": every body (the mean over them), the default pick
		var a_ok: bool = gate is float and mean >= float(gate)
		var a_ink := Color("2f9e6f") if a_ok else Style.CORAL.darkened(0.15)
		var a := Style.label("A", 15, Style.INK, 800)
		a.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
		var a_val := Style.label("%.2f" % mean, 11, a_ink, 700 if a_ok else 800)
		a_val.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
		var a_cell := VBoxContainer.new()
		a_cell.alignment = BoxContainer.ALIGNMENT_END
		a_cell.add_theme_constant_override("separation", 0)
		a_cell.mouse_filter = Control.MOUSE_FILTER_IGNORE
		a_cell.add_child(a)
		a_cell.add_child(a_val)
		flow.add_child(_body_button(a_cell, "", "All bodies: the mean of the test bodies' shares, %.2f.\n" % mean +
			"Click: wrestler A's body drawn anywhere, as training draws it (the default)."))
	for name in names:
		var b: Dictionary = bodies[name]
		var ok: bool = gate is float and _body_ok(b, gate, conds)
		var success := float(b.get("success", 0.0))
		var ink := Color("2f9e6f") if ok else Style.CORAL.darkened(0.15)
		var l := Style.label(("%.2f" if looks.has(name) else str(name) + " %.2f") % success, 11, ink, 700 if ok else 800)
		l.mouse_filter = Control.MOUSE_FILTER_PASS
		l.tooltip_text = tip
		if not looks.has(name):
			flow.add_child(l)
			continue
		# the body's icon, filled toward the gate (full = passing it), its number beside it
		var look: Dictionary = looks[name]
		var st: Array = look.get("size_t", [0.5, 0.5])
		var icon := BodyGlyph.make(look["glyph"], GLYPH_PX, Style.size_skin(float(st[0]), float(st[1])))
		icon.fill = success / float(gate) if gate is float and float(gate) > 0.0 else success
		icon.mouse_filter = Control.MOUSE_FILTER_IGNORE
		# picking (live): the number under the icon, so the A cell fits on the row too
		var cell: BoxContainer = VBoxContainer.new() if pick_bodies else HBoxContainer.new()
		cell.size_flags_vertical = Control.SIZE_SHRINK_END
		cell.add_theme_constant_override("separation", 0 if pick_bodies else 3)
		cell.alignment = BoxContainer.ALIGNMENT_END if pick_bodies else BoxContainer.ALIGNMENT_BEGIN
		if pick_bodies:
			icon.size_flags_horizontal = Control.SIZE_SHRINK_CENTER
			l.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
		cell.mouse_filter = Control.MOUSE_FILTER_PASS
		cell.tooltip_text = "%s: %.0f cm, %.0f kg. Passed %.2f of its tests%s.\n\n%s" % [
			str(name).replace("_", " "), float(look.get("height_cm", 0.0)), float(look.get("weight_kg", 0.0)),
			success, " (gate %.2f)" % gate if gate is float else "", tip]
		l.tooltip_text = cell.tooltip_text
		l.size_flags_vertical = Control.SIZE_SHRINK_END
		icon.size_flags_vertical = Control.SIZE_SHRINK_END
		cell.add_child(icon)
		cell.add_child(l)
		if pick_bodies:
			cell.mouse_filter = Control.MOUSE_FILTER_IGNORE
			l.mouse_filter = Control.MOUSE_FILTER_IGNORE
			flow.add_child(_body_button(cell, str(name), cell.tooltip_text + "\n\nClick: wrestler A's body drawn only " +
				"where %s is the nearest test body (its region of the size plane)." % str(name).replace("_", " ")))
		else:
			flow.add_child(cell)
	return flow


## A test body's cell as a button (live, body-randomized): filled when it is the body asked
## for ("" the A cell: all), boxed on hover, a throbber while its episode is on its way.
func _body_button(cell: Control, body: String, tip: String) -> Control:
	var on := body == shown_body and asked_body == null
	var normal := Style.box(Color(TrainPanel.HIGHLIGHT, 0.30) if on else Color(0, 0, 0, 0), 5, Vector2(4, 1))
	var hover := Style.box(Color(TrainPanel.HIGHLIGHT, 0.42) if on else Color(Style.GRAY_2, 0.8), 5, Vector2(4, 1))
	hover.border_color = Style.INK_SOFT
	hover.set_border_width_all(1)
	var spin := Throbber.new(9.0, Style.INK)
	spin.size_flags_horizontal = Control.SIZE_SHRINK_END      # over the cell's top right corner
	spin.size_flags_vertical = Control.SIZE_SHRINK_BEGIN
	spin.visible = asked_body != null and str(asked_body) == body
	body_spinners[body] = spin
	var box := PanelContainer.new()
	box.add_theme_stylebox_override("panel", normal)
	box.size_flags_vertical = Control.SIZE_SHRINK_END
	box.mouse_filter = Control.MOUSE_FILTER_STOP
	box.mouse_default_cursor_shape = Control.CURSOR_POINTING_HAND
	box.tooltip_text = tip
	box.mouse_entered.connect(func(): box.add_theme_stylebox_override("panel", hover))
	box.mouse_exited.connect(func(): box.add_theme_stylebox_override("panel", normal))
	box.gui_input.connect(func(ev: InputEvent):
		if ev is InputEventMouseButton and ev.pressed and ev.button_index == MOUSE_BUTTON_LEFT:
			body_picked.emit(body))
	box.add_child(cell)
	box.add_child(spin)
	return box


## An evaluation narrowed to one episode type: its success (overall and each body's) that
## type's alone, the rest (the conditions' means) still the whole mix's; {} when it has no
## per-type breakdown for `t` (older evaluations). Where the evaluation carries "pooled"
## (sumo/train_info.py `_pool`: each cell averaged over the last few chunks' evals, since one
## eval plays only a couple of episodes per body and type), those numbers are used.
static func _typed_eval(ev: Dictionary, t: String) -> Dictionary:
	var types: Dictionary = ev.get("types", {})
	if not types.has(t):
		return {}
	var pooled: Dictionary = ev.get("pooled", {})
	var p_types: Dictionary = pooled.get("types", {})
	var p_bodies: Dictionary = pooled.get("bodies", {})
	var out := ev.duplicate()
	out["success"] = p_types.get(t, types[t])
	var bodies := {}
	for name in (ev.get("bodies", {}) as Dictionary):
		var b: Dictionary = ev["bodies"][name]
		if (b.get("types", {}) as Dictionary).has(t):
			bodies[name] = b.duplicate()
			bodies[name]["success"] = (p_bodies.get(name, {}) as Dictionary).get(t, b["types"][t])
	out["bodies"] = bodies
	return out


static func _body_ok(b: Dictionary, gate: float, conds: Array) -> bool:
	return float(b.get("success", 0.0)) >= gate and _conds_ok(b, conds)


## Every test body passes (true when the evaluation has no per-body breakdown).
static func _bodies_ok(ev: Dictionary, gate, conds: Array) -> bool:
	if not gate is float:
		return false
	var bodies: Dictionary = ev.get("bodies", {})
	for name in bodies:
		if not _body_ok(bodies[name], gate, conds):
			return false
	return true


## The weakest test body's passed-tests share (the mean when there is no breakdown).
static func _worst_success(ev: Dictionary) -> float:
	var bodies: Dictionary = ev.get("bodies", {})
	if bodies.is_empty():
		return float(ev.get("success", 0.0))
	var w := INF
	for name in bodies:
		w = minf(w, float(bodies[name].get("success", 0.0)))
	return w


func _gate_tip(gate, conds: Array) -> String:
	var t := "The gate is the exam that ends this stage of the ladder. After each training chunk the\n" + \
		"policy plays test episodes with its action noise off; it moves on to the next stage only\n" + \
		"when all of these pass:\n  passed tests: %s, at least %s" % [_success_meaning(), "%.2f" % gate if gate is float else "?"]
	for c in conds:
		var names: Array = GATE_TERMS.get(str(c[0]), [str(c[0])])
		t += "\n  %s (%s): mean %s %.2f" % [names[0], c[0], "at least" if float(c[1]) >= 0.0 else "at most", absf(float(c[1]))]
	var fwd: Dictionary = training.get("forward", {})
	if not fwd.is_empty():
		t += "\n  not forgotten: each stage above this detour keeps its gate score within %.2f of\n" % \
			float(fwd.get("forgot", 0.1)) + "  the starting policy's"
	return t


## A detour's forward stages (meta training "forward", scripts/ladder.py forward_check):
## each one's gate score at the latest check against the most it may fall to (the
## starting policy's less FORGOT), green while it holds.
func _forward_rows(col: VBoxContainer) -> void:
	var fwd: Dictionary = training.get("forward", {})
	var stages: Dictionary = fwd.get("stages", {})
	if stages.is_empty():
		return
	var forgot := float(fwd.get("forgot", 0.1))
	var hist: Array = fwd.get("history", [])
	var last: Dictionary = hist[-1].get("stages", {}) if not hist.is_empty() else {}
	var tip := "This rung is a detour: it was added below rungs its policy had already trained on\n" + \
		"(docs/glossary.md \"Worked on\"). It rehearses them as it trains, and its gate also asks that\n" + \
		"none is forgotten: after each chunk every one is tested, and its gate score (how near its\n" + \
		"own gate it comes, 1 = passing; the worst ratio over its conditions and test bodies) may\n" + \
		"fall at most %.2f under the score of the policy this detour started from.\n" % forgot + \
		"Climbing back up afterwards, the passed ones are re-gated and the rest adopt this policy."
	var head := Style.label("NOT FORGOTTEN (DETOUR)", 9, Style.INK_SOFT, 800)
	head.mouse_filter = Control.MOUSE_FILTER_PASS
	head.tooltip_text = tip
	col.add_child(head)
	for s in stages:
		var b = stages[s].get("baseline")
		var floor_v := maxf(0.0, float(b) - forgot) if b != null else 0.0
		var now: Dictionary = last.get(s, {})
		var val := "%.2f" % float(now["gate_score"]) if now.has("gate_score") else "—"
		var ok: bool = not now.is_empty() and not now.get("forgotten", false)
		var row_tip := "%s: gate score %s at the latest check (success %s), against %s at the start\n" % [
			s, val, "%.2f" % float(now["success"]) if now.has("success") else "—",
			"%.2f" % float(b) if b != null else "?"] + \
			"(success %s); forgotten below %.2f.%s\n\n%s" % [
			"%.2f" % float(stages[s]["baseline_success"]) if stages[s].get("baseline_success") != null else "?",
			floor_v, "" if not now.is_empty() else " Not checked yet (after the first chunk).", tip]
		if hist.size() >= 2:
			row_tip += "\n\nEvery check:"
			for h in hist:
				var e: Dictionary = h.get("stages", {}).get(s, {})
				if e.has("gate_score"):
					row_tip += "\n  %s  %.2f%s" % [str(h.get("t", "")).substr(5, 11), float(e["gate_score"]),
						"  FORGOTTEN" if e.get("forgotten", false) else ""]
		col.add_child(_gate_row("  " + str(s).replace("_", " "), val, " / ≥ %.2f" % floor_v, ok, row_tip))


## An evaluation's top-level numbers, a few per line (per-body breakdowns left out).
func _eval_text(ev: Dictionary) -> String:
	var parts := []
	for k in ev:
		if ev[k] is float or ev[k] is int:
			var v := float(ev[k])
			parts.append("%s %s" % [k, str(int(v)) if v == roundf(v) and absf(v) >= 1.0 else _fmt(v)])
	var out := ""
	for i in parts.size():
		out += ("\n  " if i % 5 == 0 else ",  ") + parts[i]
	return out


## What counts as a successful test episode for this stage (scripts/ladder.py success()).
func _success_meaning() -> String:
	var st := str(training.get("stage", ""))
	if st in ["static_opponent", "sumo"]:
		return "won the bout"
	if st.begins_with("box_"):
		return "finished the task without falling or stepping out"
	if st == "goto_opponent":
		return "stayed up and reached the opponent by the deadline (or put them down or out)"
	if st == "recover":
		return "stayed up to the time limit from a start already off balance (tipped or pressed)"
	return "lasted to the time limit without falling"


static func _norm(v: float, rng: Array) -> float:
	if rng.size() != 2:
		return v
	return clampf((v - rng[0]) / (rng[1] - rng[0]), 0.0, 1.0)


## The gaps (meta training "gaps": [[last step before, first after], ...], the steps this
## run never trained, e.g. while the ladder was away on a detour) inside s0..s1.
static func _gaps_in(gaps: Array, s0: float, s1: float) -> Array:
	var out := []
	for g in gaps:
		var a := float(g[0])
		var b := float(g[1])
		if b > a and a >= s0 and b <= s1:
			out.append([a, b])
	return out


## A step's x on a chart `w` wide whose axis runs s0..s1, each of `gaps` squeezed to GAP_PX.
static func step_x(step: float, s0: float, s1: float, gaps: Array, w: float) -> float:
	var inside := _gaps_in(gaps, s0, s1)
	var live := s1 - s0
	for g in inside:
		live -= g[1] - g[0]
	var px := maxf(w - GAP_PX * inside.size(), 1.0) / maxf(live, 1e-9)
	var x := 0.0
	var at := s0
	for g in inside:
		if step <= g[0]:
			break
		x += (g[0] - at) * px
		if step < g[1]:
			return x + (step - g[0]) / (g[1] - g[0]) * GAP_PX
		x += GAP_PX
		at = g[1]
	return x + (step - at) * px


## step_x's inverse (a gap's pixels spread over its steps).
static func x_step(x: float, s0: float, s1: float, gaps: Array, w: float) -> float:
	var inside := _gaps_in(gaps, s0, s1)
	var live := s1 - s0
	for g in inside:
		live -= g[1] - g[0]
	var px := maxf(w - GAP_PX * inside.size(), 1.0) / maxf(live, 1e-9)
	var gx := 0.0
	var at := s0
	for g in inside:
		var ga: float = gx + (g[0] - at) * px
		if x <= ga:
			break
		if x < ga + GAP_PX:
			return g[0] + (x - ga) / GAP_PX * (g[1] - g[0])
		gx = ga + GAP_PX
		at = g[1]
	return at + (x - gx) / px


## A dotted grey rule down the middle of each gap: the chart's axis skips steps there.
static func draw_gaps(c: CanvasItem, s0: float, s1: float, gaps: Array, sz: Vector2) -> void:
	for g in _gaps_in(gaps, s0, s1):
		var x := step_x(g[0], s0, s1, gaps, sz.x)
		c.draw_rect(Rect2(x, 0, GAP_PX, sz.y), Color(Style.PAPER, 0.75))
		c.draw_dashed_line(Vector2(x + GAP_PX * 0.5, 0), Vector2(x + GAP_PX * 0.5, sz.y), Style.GRAY_3.darkened(0.1), 1.5, 2.0)


static func _fmt(v: float) -> String:
	var a := absf(v)
	if a >= 100.0:
		return "%.0f" % v
	if a >= 1.0:
		return "%.2f" % v
	return "%.3f" % v if a >= 0.01 else "%.4f" % v


func _steps_text(steps) -> String:
	if steps is float or steps is int:
		return "%.1fM steps" % (float(steps) / 1e6)
	return "? steps"


## Live: how far the ladder's chunk underway has got and when its gate eval should
## be logged ("chunk 30% · gate ~01:09, in 19 min").
func _chunk_label() -> Label:
	var steps := float(chunk.get("steps", 0.0))
	var done := float(chunk.get("done", 0.0))
	var text := "chunk %d%%" % int(100.0 * done / steps) if steps > 0.0 else "chunk"
	var now := Time.get_unix_time_from_system()
	var end = chunk.get("gate_end", chunk.get("train_end"))
	if end is float:
		var mins := int(round((float(end) - now) / 60.0))
		text += "  ·  %s ~%s" % ["gate" if chunk.has("gate_end") else "trained", _clock(float(end))]
		text += ", in %d min" % mins if mins > 0 else ", any moment"
	else:
		text += "  ·  timing it"
	var l := Style.label(text, 11, Style.INK_SOFT, 700)
	l.mouse_filter = Control.MOUSE_FILTER_PASS
	var tip := "The ladder trains a rung in chunks, then runs the gate eval on the result.
" + 		"This chunk: %.1fM of %.1fM steps (to its last checkpoint), started %s." % [
			done / 1e6, steps / 1e6, _clock(float(chunk.get("started", 0.0)))]
	if chunk.has("rate"):
		tip += "
Training at %d steps/s (last few checkpoints): done ~%s." % [
			int(chunk["rate"]), _clock(float(chunk["train_end"]))]
	if chunk.has("gate_end"):
		tip += "
Gate eval result ~%s (the eval took as long last chunk)." % _clock(float(chunk["gate_end"]))
	tip += "
An estimate: the rate changes with whatever else the machine is running."
	l.tooltip_text = tip
	return l


## Live: small bars beside the run's name, the chunk underway and the rung's
## step budget (where the ladder calls it: stops for a human look without a pass),
## then any side bars without a label (one-off schedules the run is in, e.g. the body's humanization; labelled
## ones, the running A/B's, sit full width under their own line).
func _progress_bars() -> Control:
	var box := VBoxContainer.new()
	box.add_theme_constant_override("separation", 3)
	box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	box.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	if not chunk.is_empty():
		_chunk_bars(box)
	for sb in side_bars:
		if str(sb.get("label", "")) == "":     # (labelled ones go under their line: _card)
			box.add_child(_side_bar(sb))
	return box


## The gate's head, with a butter tag after it per open trial that touches this episode: its numbers may be
## moving with the trial's switch, not training alone (docs/trials.md).
func _trial_tag(head: Label) -> Control:
	if trials.is_empty():
		return head
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 6)
	row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	row.add_child(head)
	for tr in trials:
		var sw: Dictionary = tr.get("switches", {})
		var tip := "This episode's type is one trial %s touches (%s): its switch%s %s on in training since the trial " % [
			str(tr.get("name", "")), ", ".join(tr.get("touches", [])), "es" if sw.size() > 1 else "",
			", ".join(sw.keys().map(func(k): return "%s=%s" % [k, sw[k]]))] + \
			"began, so the gate's numbers for it may move with the trial, not with training alone.\n" + \
			"The trial's bar on the training card says when it is judged."
		row.add_child(_chip("trial " + str(tr.get("name", "")), Style.BUTTER, tip))
	return row


## A labelled side bar's line: its text (in "label_color" if given, wrapping), then its "chips" (a trial's
## touches, each area always one colour: train_info._touch_chips) as small rounded tags.
func _side_line(sb: Dictionary) -> Control:
	var row := HFlowContainer.new()
	row.add_theme_constant_override("h_separation", 5)
	row.add_theme_constant_override("v_separation", 2)
	row.mouse_filter = Control.MOUSE_FILTER_PASS
	row.tooltip_text = str(sb.get("tip", ""))
	var c := Style.INK_SOFT if sb.get("label_color") == null else _bar_color(str(sb["label_color"]))
	var sl := Style.label(str(sb["label"]), 11, c, 800 if sb.get("label_color") != null else 700)
	sl.mouse_filter = Control.MOUSE_FILTER_PASS
	sl.tooltip_text = row.tooltip_text
	sl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	sl.custom_minimum_size.x = 120
	sl.size_flags_horizontal = Control.SIZE_EXPAND_FILL if sb.get("chips", []).is_empty() else Control.SIZE_FILL
	if not sb.get("chips", []).is_empty():
		sl.autowrap_mode = TextServer.AUTOWRAP_OFF
	for ch in sb.get("chips", []):
		row.add_child(_chip(str(ch.get("text", "")), _bar_color(str(ch.get("color", "ink"))), row.tooltip_text))
	row.add_child(sl)
	return row


func _chip(text: String, c: Color, tip: String) -> PanelContainer:
	var p := PanelContainer.new()
	var sb := StyleBoxFlat.new()
	sb.bg_color = c.lerp(Color.WHITE, 0.55)
	sb.set_corner_radius_all(6)
	sb.content_margin_left = 5
	sb.content_margin_right = 5
	sb.content_margin_top = 0
	sb.content_margin_bottom = 0
	p.add_theme_stylebox_override("panel", sb)
	p.mouse_filter = Control.MOUSE_FILTER_PASS
	p.tooltip_text = tip
	p.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	p.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	var l := Style.label(text, 10, c.darkened(0.45), 800)
	l.mouse_filter = Control.MOUSE_FILTER_PASS
	l.tooltip_text = tip
	p.add_child(l)
	return p


func _side_bar(sb: Dictionary) -> MiniBar:
	var bar := _mini_bar(float(sb.get("frac", 0.0)), _bar_color(str(sb.get("color", "mint"))), str(sb.get("tip", "")))
	bar.ticks = sb.get("ticks", [])
	return bar


func _chunk_bars(box: VBoxContainer) -> void:
	var steps := float(chunk.get("steps", 0.0))
	var done := float(chunk.get("done", 0.0))
	box.add_child(_mini_bar(done / steps if steps > 0.0 else 0.0, Style.INK_SOFT,
		"This chunk: %.1fM of %.1fM steps (%d%%). The gate eval runs when it ends." % [
			done / 1e6, steps / 1e6, int(100.0 * done / maxf(steps, 1.0))]))
	if chunk.has("budget"):
		var budget := float(chunk["budget"])
		var used := float(chunk.get("used", done))
		box.add_child(_mini_bar(used / budget, Style.CORAL,
			"The rung's step budget: %.1fM of %.0fM steps used this ladder climb (%d%%).
" % [
				used / 1e6, budget / 1e6, int(100.0 * used / budget)] +
			"If the gate isn't passed by then, the ladder calls it and stops for a human look
" +
			"(~%d more chunks)." % ceili((budget - used) / maxf(steps, 1.0))))


func _bar_color(name: String) -> Color:
	match name:
		"mint": return Style.MINT.darkened(0.25)
		"coral": return Style.CORAL
		"sky": return Style.SKY
		"lilac": return Style.LILAC
		"butter": return Style.BUTTER
		"ink": return Style.INK_SOFT
	return Color(name) if Color.html_is_valid(name) else Style.INK_SOFT


func _mini_bar(frac: float, c: Color, tip: String) -> MiniBar:
	var b := MiniBar.new()
	b.frac = clampf(frac, 0.0, 1.0)
	b.color = c
	b.custom_minimum_size = Vector2(0, 5)
	b.mouse_filter = Control.MOUSE_FILTER_PASS
	b.tooltip_text = tip
	return b


func _clock(epoch: float) -> String:
	return Time.get_datetime_string_from_unix_time(int(epoch) + _tz_offset(), true).substr(11, 5)


func _tz_offset() -> int:
	return int(Time.get_time_zone_from_system().get("bias", 0)) * 60


# ---------------------------------------------------------------- actions
func _actions_panel() -> PanelContainer:
	var p := _panel()
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 4)
	col.mouse_filter = Control.MOUSE_FILTER_IGNORE
	p.add_child(col)
	var head := Style.label("ACTIONS", 10, Style.INK_SOFT, 800)
	head.mouse_filter = Control.MOUSE_FILTER_PASS
	head.tooltip_text = "Raw policy outputs this frame (range ±4, drawn to ±2; a black cap = beyond that). The body uses only [-1, 1]:\n" + \
		"a bar past the dashed line is clipped, and the reward's \"bound\" term charges for it.\n" + \
		"Below: effort per effector (0 = gentle, 1 = full force)."
	col.add_child(head)
	actions = ActionBars.new()
	actions.data = train["action"]
	actions.clip = float(train.get("action_clip", 1.0))
	actions.custom_minimum_size = Vector2(CARD_W - 28, 136)
	actions.mouse_filter = Control.MOUSE_FILTER_IGNORE
	col.add_child(actions)
	return p


# ---------------------------------------------------------------- reward charts
func _reward_panel() -> PanelContainer:
	var p := _panel()
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 4)
	col.mouse_filter = Control.MOUSE_FILTER_IGNORE
	p.add_child(col)

	var head := Style.label("REWARD PER STEP", 10, Style.INK_SOFT, 800)
	head.mouse_filter = Control.MOUSE_FILTER_PASS
	var tip := "Each step's reward split into the stage's terms: gains stacked up, costs stacked down;\n" + \
		"the black line is the total. Legend: value at the playhead (sum over the episode)."
	var has_value := train.has("value") and train.has("return_to_go")
	if has_value:
		tip += "\n\n" + _value_tip()
	head.tooltip_text = tip
	col.add_child(head)
	var stack := Stack.new()
	stack.terms = train.get("terms", {})
	stack.total = train["reward"]
	stack.colors = _term_colors(stack.terms.keys())
	if has_value:
		# drawn over the stack on a scale of their own, labelled in their colours
		stack.overlay = [[train["return_to_go"], RETURN_COLOR, true], [train["value"], VALUE_COLOR, false]]
		stack.gap_color = Color(VALUE_COLOR, 0.14)
	stack.custom_minimum_size = Vector2(CHART_MIN_W, 104 if has_value else 56)
	stack.size_flags_vertical = Control.SIZE_EXPAND_FILL   # take any spare height in the strip
	stack.mouse_filter = Control.MOUSE_FILTER_IGNORE
	col.add_child(_with_cursor(stack))
	# Fixed-width cells in a fixed column count, so the legend never reflows as the
	# playhead values change length.
	var grid := GridContainer.new()
	legend = grid
	grid.columns = 1
	grid.add_theme_constant_override("h_separation", LEGEND_SEP)
	grid.add_theme_constant_override("v_separation", 0)
	grid.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	grid.mouse_filter = Control.MOUSE_FILTER_IGNORE
	grid.resized.connect(_fit_legend)
	col.add_child(grid)
	grid.add_child(_legend_item("total", Style.INK, SWATCH_BOX, _term_tip("total")))
	for k in stack.terms:
		grid.add_child(_legend_item(k, stack.colors[k], SWATCH_BOX, _term_tip(k)))
	if has_value:
		# line swatches: these are the overlay, on its own scale
		grid.add_child(_legend_item("V(s)", VALUE_COLOR, SWATCH_LINE, _value_tip()))
		grid.add_child(_legend_item("return", RETURN_COLOR, SWATCH_DASH, _value_tip()))
		grid.add_child(_legend_item("error", Color(VALUE_COLOR, 0.35), SWATCH_BOX, _value_tip()))
	return p


## A reward term's hover text, with how to read its legend numbers.
func _term_tip(term: String) -> String:
	var tip: String = TERM_TIPS.get(term, "%s: no description yet (add it to train_panel.gd TERM_TIPS)." % term)
	return tip + "\n\nLegend: value at the playhead (sum over the episode)."


func _value_tip() -> String:
	return "Over the stack, on their own scale (labels in their colour at each end):\n" + \
		"purple: the critic's V(s), its estimate of the discounted return (γ = %s) from here;\n" % str(train.get("gamma", 0.99)) + \
		"dashed gray: the discounted return the episode actually collected from here.\n" + \
		"The shading between them is the critic's error. They part at the end of a time-limited\n" + \
		"episode: the critic expects reward to keep coming."


## As many legend columns as the strip's width holds (it changes with the window).
func _fit_legend() -> void:
	var cols := maxi(1, int((legend.size.x + LEGEND_SEP) / (LEGEND_W + LEGEND_SEP)))
	if cols != legend.columns:
		legend.columns = cols


## A colour swatch and a label the playhead keeps updated: "name +now (episode sum)".
func _legend_item(term: String, c: Color, kind := SWATCH_BOX, tip := "") -> Control:
	var row := _key_item(term, c, kind, tip)
	legend_labels[term] = row.get_child(1)
	return row


## A colour swatch and a fixed-width label, with hover text if `tip` is given.
func _key_item(term: String, c: Color, kind := SWATCH_BOX, tip := "") -> Control:
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 4)
	row.mouse_filter = Control.MOUSE_FILTER_PASS if tip != "" else Control.MOUSE_FILTER_IGNORE
	row.tooltip_text = tip
	row.custom_minimum_size = Vector2(LEGEND_W, 0)
	row.size_flags_horizontal = Control.SIZE_EXPAND_FILL   # spread spare width over the columns
	var sw := Swatch.new()
	sw.color = c
	sw.kind = kind
	sw.custom_minimum_size = Vector2(12 if kind != SWATCH_BOX else 8, 8)
	sw.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	sw.mouse_filter = Control.MOUSE_FILTER_IGNORE
	row.add_child(sw)
	var l := Style.label(term, 10, Style.INK_SOFT, 700)
	# Clip rather than grow, so a long value can't widen its column.
	l.clip_text = true
	l.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	l.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(l)
	return row


func _with_cursor(chart: Control) -> Control:
	var cur := Cursor.new()
	cur.set_anchors_preset(Control.PRESET_FULL_RECT)
	cur.mouse_filter = Control.MOUSE_FILTER_IGNORE
	chart.add_child(cur)
	chart_cursors.append(cur)
	return chart


func _term_colors(names: Array) -> Dictionary:
	var out := {}
	var spare := 0
	for n in names:
		if TERM_COLORS.has(n):
			out[n] = TERM_COLORS[n]
		else:
			out[n] = SPARE_COLORS[spare % SPARE_COLORS.size()]
			spare += 1
	return out


func _update_legends() -> void:
	var terms: Dictionary = train.get("terms", {})
	var v := 0.0
	var g := 0.0
	if train.has("value") and train.has("return_to_go"):
		v = float(train["value"][frame])
		g = float(train["return_to_go"][frame])
	for k in legend_labels:
		match k:
			"V(s)":
				legend_labels[k].text = "V(s) %.1f" % v
			"return":
				legend_labels[k].text = "return %.1f" % g
			"error":
				legend_labels[k].text = "error %+.1f" % (v - g)
			_:
				var arr: Array = train["reward"] if k == "total" else terms[k]
				legend_labels[k].text = "%s %+.3f (%.1f)" % [k, float(arr[frame]), _sum(arr)]


var _sums := {}
func _sum(arr: Array) -> float:
	var key := arr.hash()
	if not _sums.has(key):
		var s := 0.0
		for v in arr:
			s += float(v)
		_sums[key] = s
	return _sums[key]


func _panel() -> PanelContainer:
	var p := PanelContainer.new()
	p.add_theme_stylebox_override("panel", Style.with_shadow(Style.box(Style.PAPER, 20, Vector2(14, 12)), Vector2(0, 4), 0.08))
	p.mouse_filter = Control.MOUSE_FILTER_IGNORE
	return p


func _rule() -> Control:
	var r := ColorRect.new()
	r.color = Style.GRAY_2
	r.custom_minimum_size = Vector2(0, 1)
	r.mouse_filter = Control.MOUSE_FILTER_IGNORE
	return r


# ================================================================ drawing
## The gate's extra conditions, [[info key, threshold], ...] (a negative threshold
## = "at most"): the rung's metric, then any "also" ones.
static func _gate_conds(tr: Dictionary) -> Array:
	var out := []
	var m: Array = tr.get("gate_metric", [])
	if m.size() == 2:
		out.append(m)
	for c in tr.get("gate_also", []):
		if c is Array and c.size() == 2:
			out.append(c)
	return out


static func _gate_ok(ev: Dictionary, gate, conds: Array) -> bool:
	if not ev.get("forward_ok", true):     # a detour's forward check after it found one forgotten
		return false
	if ev.get("bodies", {}).is_empty():
		return gate is float and float(ev.get("success", 0.0)) >= gate and _conds_ok(ev, conds)
	return _bodies_ok(ev, gate, conds)     # judged on every body, as ladder.py passes()


static func _conds_ok(ev: Dictionary, conds: Array) -> bool:
	for c in conds:
		if not ev.has(c[0]):
			return false
		var v := float(ev[c[0]])
		var thr := float(c[1])
		if not (v >= thr if thr >= 0.0 else v <= -thr):
			return false
	return true


## One bar per ladder gate evaluation (success), with the gate as a dashed line;
## green only when the whole gate passed (extra conditions included).
class EvalBars extends Control:
	var evals: Array = []
	var gate := -1.0
	var conds: Array = []

	func _draw() -> void:
		var n := evals.size()
		var w := minf(26.0, size.x / maxf(n, 1))
		for i in n:
			if (evals[i] as Dictionary).is_empty():     # no breakdown for the type shown
				continue
			var s := float(evals[i].get("success", 0.0))
			var h := s * (size.y - 2.0)
			var ok := gate >= 0.0 and TrainPanel._gate_ok(evals[i], gate, conds)
			draw_rect(Rect2(i * w + 2.0, size.y - h, w - 4.0, h), Color("5cc49a") if ok else Style.PEACH)
			if not evals[i].get("bodies", {}).is_empty():     # the weakest body's success
				var y := size.y - TrainPanel._worst_success(evals[i]) * (size.y - 2.0)
				draw_line(Vector2(i * w + 2.0, y), Vector2(i * w + w - 2.0, y), Style.INK, 2.0)
		if gate >= 0.0:
			var y := size.y - gate * (size.y - 2.0)
			draw_dashed_line(Vector2(0, y), Vector2(size.x, y), Style.INK_SOFT, 1.0, 4.0)


## A thin progress bar: a pale track, filled `frac` of the way in `color`.
class MiniBar extends Control:
	var frac := 0.0
	var color := Style.INK
	var ticks: Array = []       # fractions: thin paper gaps (a schedule's stages)

	func _draw() -> void:
		draw_rect(Rect2(Vector2.ZERO, size), Style.GRAY_2)
		draw_rect(Rect2(0, 0, size.x * frac, size.y), color)
		for t in ticks:
			var x := roundf(float(t) * size.x)
			draw_rect(Rect2(x - 0.5, 0, 1, size.y), Style.PAPER)


## Vertical lines that follow the playhead (redrawn every frame on their own,
## so the charts under them draw once).
class Cursor extends Control:
	var at := 0.0

	func _draw() -> void:
		var x := at * size.x
		draw_line(Vector2(x, 0), Vector2(x, size.y), Style.INK, 1.5)


## Stacked reward terms: gains up from zero, costs down, total as a line.
class Stack extends Control:
	var terms: Dictionary = {}
	var total: Array = []
	var colors: Dictionary = {}
	var overlay: Array = []             # [[values, colour, dashed], ...], drawn on a scale of their own
	var gap_color := Color(0, 0, 0, 0)  # shading between overlay[0] and overlay[1]

	func _draw() -> void:
		var n := total.size()
		if n < 2:
			return
		var up := PackedFloat32Array()
		var down := PackedFloat32Array()
		up.resize(n)
		down.resize(n)
		var hi := 0.0
		var lo := 0.0
		for i in n:
			var u := 0.0
			var d := 0.0
			for k in terms:
				var v := float(terms[k][i])
				if v > 0.0:
					u += v
				else:
					d += v
			hi = maxf(hi, maxf(u, float(total[i])))
			lo = minf(lo, minf(d, float(total[i])))
		if hi - lo < 1e-6:
			hi = lo + 1.0
		var zero := _y(0.0, lo, hi)
		draw_line(Vector2(0, zero), Vector2(size.x, zero), Style.GRAY_2, 1.0)
		# one filled band per term, stacked
		var base_up := PackedFloat32Array()
		var base_down := PackedFloat32Array()
		base_up.resize(n)
		base_down.resize(n)
		for k in terms:
			var top := PackedVector2Array()
			var bottom := PackedVector2Array()
			var any := false
			for i in n:
				var v := float(terms[k][i])
				var x := float(i) / (n - 1) * size.x
				var b: float = base_up[i] if v > 0.0 else base_down[i]
				bottom.append(Vector2(x, _y(b, lo, hi)))
				top.append(Vector2(x, _y(b + v, lo, hi)))
				if v > 0.0:
					base_up[i] += v
				else:
					base_down[i] += v
				any = any or absf(v) > 1e-6
			if not any:
				continue
			_band(top, bottom, Color(colors.get(k, Style.GRAY_3), 0.55))
		var line := PackedVector2Array()
		for i in n:
			line.append(Vector2(float(i) / (n - 1) * size.x, _y(float(total[i]), lo, hi)))
		draw_polyline(line, Style.INK, 1.5, true)
		var f := Style.font(700)
		if not overlay.is_empty():
			_draw_overlay(f)
		# the stack's scale, last so the overlay never covers it
		for at in [[Vector2(2, 10), "%+.2f" % hi], [Vector2(2, size.y - 1), "%+.2f" % lo]]:
			draw_string_outline(f, at[0], at[1], HORIZONTAL_ALIGNMENT_LEFT, -1, 9, 4, Style.PAPER)
			draw_string(f, at[0], at[1], HORIZONTAL_ALIGNMENT_LEFT, -1, 9, Style.INK_SOFT)

	## The overlay lines on their own scale (inset a little so a 2 px line isn't
	## cut at the edge): shading between the first two, each line on a paper
	## halo so it reads over the bands, and its first and last values written
	## at its ends in its own colour (that is the overlay's whole axis).
	func _draw_overlay(f: Font) -> void:
		var lo := INF
		var hi := -INF
		for s in overlay:
			for v in s[0]:
				lo = minf(lo, float(v))
				hi = maxf(hi, float(v))
		if hi - lo < 1e-6:
			hi = lo + 1.0
		var pad := 3.0
		var paths := []
		for s in overlay:
			var vals: Array = s[0]
			var pts := PackedVector2Array()
			for i in vals.size():
				pts.append(Vector2(float(i) / maxf(vals.size() - 1, 1) * size.x,
					size.y - pad - (float(vals[i]) - lo) / (hi - lo) * (size.y - 2.0 * pad)))
			paths.append(pts)
		if paths.size() >= 2 and gap_color.a > 0.0 and paths[0].size() == paths[1].size():
			_band(paths[1], paths[0], gap_color)
		for i in overlay.size():
			draw_polyline(paths[i], Color(Style.PAPER, 0.85), 4.0, true)
		for i in overlay.size():
			if overlay[i][2]:
				_dashed(paths[i], overlay[i][1], 2.0, 5.0)
			else:
				draw_polyline(paths[i], overlay[i][1], 2.0, true)
		# end labels: starts just right of the stack's own hi/lo labels, ends at the right edge
		var starts := []
		var ends := []
		for i in overlay.size():
			var vals: Array = overlay[i][0]
			if vals.is_empty():
				continue
			var c: Color = overlay[i][1].darkened(0.15)
			starts.append([paths[i][0].y, "%.1f" % float(vals[0]), c])
			ends.append([paths[i][-1].y, "%.1f" % float(vals[-1]), c])
		_labels(f, starts, 44.0, false)
		_labels(f, ends, size.x - 3.0, true)

	## Value labels beside their lines' ends, nudged apart so none overlap.
	func _labels(f: Font, items: Array, x: float, right: bool) -> void:
		const FS := 9
		const GAP := 10.0
		items.sort_custom(func(a, b): return a[0] < b[0])
		var ys := []
		for it in items:
			# text sits just above its line where there's room, else below
			var y: float = it[0] - 3.0 if it[0] > 12.0 else it[0] + 11.0
			ys.append(clampf(y, 9.0, size.y - 1.0))
		for i in range(1, ys.size()):
			ys[i] = maxf(ys[i], ys[i - 1] + GAP)
		if not ys.is_empty() and ys[-1] > size.y - 1.0:   # pushed off the bottom: back up
			ys[-1] = size.y - 1.0
			for i in range(ys.size() - 2, -1, -1):
				ys[i] = minf(ys[i], ys[i + 1] - GAP)
		for i in items.size():
			var text: String = items[i][1]
			var px := x - f.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, FS).x if right else x
			var pos := Vector2(px, ys[i])
			draw_string_outline(f, pos, text, HORIZONTAL_ALIGNMENT_LEFT, -1, FS, 4, Style.PAPER)
			draw_string(f, pos, text, HORIZONTAL_ALIGNMENT_LEFT, -1, FS, items[i][2])

	## A dashed polyline whose dashes run on across its (often sub-pixel) segments.
	func _dashed(pts: PackedVector2Array, c: Color, w: float, dash: float) -> void:
		var run := PackedVector2Array()
		var on := true
		var left := dash
		for i in pts.size() - 1:
			var a := pts[i]
			var b := pts[i + 1]
			var seg := a.distance_to(b)
			var t := 0.0
			while seg - t > left:
				t += left
				var p := a.lerp(b, t / maxf(seg, 1e-6))
				if on:
					run.append(p)
					if run.size() >= 2:
						draw_polyline(run, c, w, true)
					run = PackedVector2Array()
				else:
					run = PackedVector2Array([p])
				on = not on
				left = dash
			left -= seg - t
			if on:
				if run.is_empty():
					run.append(a)
				run.append(b)
		if on and run.size() >= 2:
			draw_polyline(run, c, w, true)

	## A band between two polylines, as triangle pairs. Quads can collapse to a
	## triangle with a repeated vertex (term is zero at one end) or twist into a
	## bowtie (term changes sign), and the triangulator rejects both; single
	## triangles never need triangulating, so just skip the zero-area ones.
	func _band(top: PackedVector2Array, bottom: PackedVector2Array, c: Color) -> void:
		for i in top.size() - 1:
			_tri(bottom[i], top[i], top[i + 1], c)
			_tri(bottom[i], top[i + 1], bottom[i + 1], c)

	func _tri(a: Vector2, b: Vector2, d: Vector2, c: Color) -> void:
		if absf((b - a).cross(d - a)) < 0.05:
			return
		draw_primitive(PackedVector2Array([a, b, d]), PackedColorArray([c, c, c]), PackedVector2Array())

	func _y(v: float, lo: float, hi: float) -> float:
		return size.y - (v - lo) / (hi - lo) * size.y


## TensorBoard scalars over the run on one chart: `series` = [[[[step, value], ...],
## colour, [lo, hi], own scale?], ...]. Shared-scale lines map lo..hi to bottom..top
## (clamped; hi < lo flips them), solid; own-scale lines fill the height, dashed,
## with first and last values at their ends. A coral rule marks `mark_step`.
class Trends extends Stack:
	var series: Array = []
	var mark_step := -1.0
	var dials: Array = []    # [[[[step, 0..1], ...] (a staircase), colour], ...], shaded behind the lines
	var type_dials: Array = []   # the same per episode type: edges only, no shading
	var s_lo := INF          # the step axis (shared with the card's other chart); unset: this chart's series'
	var s_hi := -INF
	var evals: Array = []    # [[step, passed?], ...], ticks along the bottom
	var gaps: Array = []     # [[a, b], ...]: steps never trained, squeezed out of the axis (TrainPanel.step_x)
	var top := 1.0           # the shared scale's top (_top: past 100% when a difficulty went there)

	func _draw() -> void:
		var s0 := s_lo
		var s1 := s_hi
		if s0 >= s1:
			for sr in series:
				if sr[0].size() >= 2:
					s0 = minf(s0, float(sr[0][0][0]))
					s1 = maxf(s1, float(sr[0][-1][0]))
		if s0 >= s1:
			return
		var pad := 3.0
		var f := Style.font(700)
		top = _top()
		var grid := [[0.0, Style.GRAY_2], [0.5, Style.GRAY_1], [1.0, Style.GRAY_2]]
		if top > 1.0:
			grid.append([top, Style.GRAY_2])
		for g in grid:
			var gy := _vy(g[0], pad)
			draw_line(Vector2(0, gy), Vector2(size.x, gy), g[1], 1.0)
		for d in dials:
			_stairs(d[0], d[1], s0, s1, pad)
		for d in type_dials:
			_stairs(d[0], d[1], s0, s1, pad, false)
		TrainPanel.draw_gaps(self, s0, s1, gaps, size)
		var starts := []
		var ends := []
		var paths := []
		for sr in series:
			var pts: Array = sr[0]
			if pts.size() < 2:
				paths.append([])
				continue
			var rng: Array = sr[2]
			var own: bool = sr[3]
			var lo := INF
			var hi := -INF
			if own:
				for p in pts:
					lo = minf(lo, float(p[1]))
					hi = maxf(hi, float(p[1]))
				if hi - lo < 1e-9:
					hi = lo + 1.0
			# a line per stretch between gaps, each smoothed on its own
			var pieces := []
			for seg in _pieces(pts, s0, s1):
				var vals := _smooth(seg)
				var line := PackedVector2Array()
				for j in seg.size():
					var t := (vals[j] - lo) / (hi - lo) if own else clampf((vals[j] - rng[0]) / (rng[1] - rng[0]), 0.0, 1.0)
					if not own:
						t /= top
					line.append(Vector2(_sx(float(seg[j][0]), s0, s1), size.y - pad - t * (size.y - 2.0 * pad)))
				pieces.append(line)
			paths.append(pieces)
			if own:
				var c: Color = sr[1].darkened(0.1)
				starts.append([pieces[0][0].y, TrainPanel._fmt(float(pts[0][1])), c])
				ends.append([pieces[-1][-1].y, TrainPanel._fmt(float(pts[-1][1])), c])
		for pieces in paths:
			for line in pieces:
				if line.size() >= 2:
					draw_polyline(line, Color(Style.PAPER, 0.85), 4.0, true)
		for i in series.size():
			for line in paths[i]:
				if line.size() < 2:
					continue
				if series[i][3]:
					_dashed(line, series[i][1], 1.5, 4.0)
				else:
					draw_polyline(line, series[i][1], 2.0, true)
		for ev in evals:
			if ev[0] >= s0 and ev[0] <= s1:
				var ex := _sx(ev[0], s0, s1)
				draw_line(Vector2(ex, size.y - 5.0), Vector2(ex, size.y), Color("2f9e6f") if ev[1] else Style.CORAL.darkened(0.1), 2.0)
		if mark_step >= s0:
			var x := clampf(_sx(mark_step, s0, s1), 0.0, size.x)
			draw_line(Vector2(x, 0), Vector2(x, size.y), Style.CORAL, 1.5)
		var marks := [[Vector2(2, 10), "%d%%" % roundi(100.0 * top)], [Vector2(2, size.y - 1), "0"]]
		if top > 1.0:
			marks.append([Vector2(2, _vy(1.0, pad) + 10.0), "100%"])
		for at in marks:
			draw_string_outline(f, at[0], at[1], HORIZONTAL_ALIGNMENT_LEFT, -1, 9, 4, Style.PAPER)
			draw_string(f, at[0], at[1], HORIZONTAL_ALIGNMENT_LEFT, -1, 9, Style.INK_SOFT)
		_labels(f, starts, 34.0, false)
		_labels(f, ends, size.x - 3.0, true)

	func _sx(step: float, s0: float, s1: float) -> float:
		return TrainPanel.step_x(step, s0, s1, gaps, size.x)

	## `pts` cut where a gap falls between two of them (lines break across it).
	func _pieces(pts: Array, s0: float, s1: float) -> Array:
		var inside := TrainPanel._gaps_in(gaps, s0, s1)
		if inside.is_empty():
			return [pts]
		var out := [[pts[0]]]
		for j in range(1, pts.size()):
			var a := float(pts[j - 1][0])
			var b := float(pts[j][0])
			if inside.any(func(g): return a <= g[0] and b >= g[1]):
				out.append([])
			out[-1].append(pts[j])
		return out

	## The value at the top of the chart: 100%, or more when a difficulty went past it
	## (sumo/difficulty.py DIFFICULTY_MAX), rounded up to the next 10%.
	func _top() -> float:
		var hi := 1.0
		for d in dials + type_dials:
			for p in d[0]:
				hi = maxf(hi, float(p[1]))
		return ceilf(hi * 10.0 - 1e-6) / 10.0

	## A 0..top value's height on the chart.
	func _vy(v: float, pad: float) -> float:
		return size.y - pad - v / top * (size.y - 2.0 * pad)

	## A difficulty dial: a staircase from its first known step to the chart's right
	## edge, filled pale down to zero, with its edge drawn in.
	func _stairs(stairs: Array, c: Color, s0: float, s1: float, pad: float, fill := true) -> void:
		var edge := PackedVector2Array()
		for i in stairs.size():
			var a := clampf(_sx(float(stairs[i][0]), s0, s1), 0.0, size.x)
			var b := size.x if i == stairs.size() - 1 else clampf(_sx(float(stairs[i + 1][0]), s0, s1), 0.0, size.x)
			var y := _vy(clampf(float(stairs[i][1]), 0.0, top), pad)
			if fill and b - a >= 0.5:
				draw_rect(Rect2(a, y, b - a, size.y - pad - y), Color(c, 0.13))
			edge.append(Vector2(a, y))
			edge.append(Vector2(b, y))
		draw_polyline(edge, Color(c, 0.7), 1.5)

	## A centred moving average over about 1/25 of the run, so the trend reads
	## through PPO's update-to-update noise (the end labels keep the raw values).
	func _smooth(pts: Array) -> PackedFloat32Array:
		var n := pts.size()
		var r := maxi(0, n / 50)
		var out := PackedFloat32Array()
		out.resize(n)
		for i in n:
			var a := maxi(0, i - r)
			var b := mini(n - 1, i + r)
			var sum := 0.0
			for j in range(a, b + 1):
				sum += float(pts[j][1])
			out[i] = sum / (b - a + 1)
		return out


## Episode-type shares over the run, stacked bottom up in `types` order: `pts` =
## [[step, {type: share}], ...], each held until the next (the last to `s1`); the
## nominal shares' boundaries dashed across, a coral rule at `mark_step`. Hover: the
## shares at that step.
class MixChart extends Control:
	var pts: Array = []
	var types: Array = []
	var colors: Dictionary = {}
	var labels: Dictionary = {}
	var nominal: Dictionary = {}
	var mark_step := -1.0
	var s0 := 0.0
	var s1 := 1.0
	var gaps: Array = []     # steps never trained, squeezed out of the axis (TrainPanel.step_x)

	func _x(step: float) -> float:
		return clampf(TrainPanel.step_x(step, s0, maxf(s1, s0 + 1.0), gaps, size.x), 0.0, size.x)

	func _draw() -> void:
		for i in pts.size():
			var a := _x(float(pts[i][0]))
			var b := size.x if i == pts.size() - 1 else _x(float(pts[i + 1][0]))
			if b - a < 0.25:
				continue
			var y := size.y
			var ok: Dictionary = pts[i][2]
			for t in types:
				var h := float(pts[i][1].get(t, 0.0)) * size.y
				var c: Color = colors[t]
				if ok.has(t):       # two tones: passed (dark, below), failed (pale, above)
					var hp := clampf(float(ok[t]), 0.0, 1.0) * h
					draw_rect(Rect2(a, y - hp, b - a + 0.5, hp), c.darkened(0.12))
					draw_rect(Rect2(a, y - h, b - a + 0.5, h - hp), c.lerp(Style.PAPER, 0.55))
				else:
					draw_rect(Rect2(a, y - h, b - a + 0.5, h), c.lerp(Style.PAPER, 0.2))
				y -= h
		TrainPanel.draw_gaps(self, s0, maxf(s1, s0 + 1.0), gaps, size)
		var y0 := size.y
		for j in types.size() - 1:
			y0 -= float(nominal[types[j]]) * size.y
			draw_dashed_line(Vector2(0, y0), Vector2(size.x, y0), Color(Style.PAPER, 0.9), 1.5, 4.0)
		if mark_step >= 0.0:
			var x := _x(mark_step)
			draw_line(Vector2(x, 0), Vector2(x, size.y), Style.CORAL, 2.0)
		var f := Style.font(700)
		var end := "%.1fM steps" % (s1 / 1e6)
		var w := f.get_string_size(end, HORIZONTAL_ALIGNMENT_LEFT, -1, 9).x
		draw_string_outline(f, Vector2(size.x - w - 2.0, size.y - 3.0), end, HORIZONTAL_ALIGNMENT_LEFT, -1, 9, 4, Style.PAPER)
		draw_string(f, Vector2(size.x - w - 2.0, size.y - 3.0), end, HORIZONTAL_ALIGNMENT_LEFT, -1, 9, Style.INK_SOFT)

	func _get_tooltip(at: Vector2) -> String:
		if pts.is_empty():
			return ""
		var step := TrainPanel.x_step(at.x, s0, maxf(s1, s0 + 1.0), gaps, size.x)
		var q: Array = pts[0]
		for p in pts:
			if float(p[0]) <= step:
				q = p
		var lines: Array[String] = ["%.2fM steps (teacher's shares from %.2fM):" % [step / 1e6, float(q[0]) / 1e6]]
		var ok: Dictionary = q[2]
		for t in types:
			var line := "  %s  %d%%  (nominal %d%%)" % [str(labels.get(t, t)), roundi(100.0 * float(q[1].get(t, 0.0))),
				roundi(100.0 * float(nominal[t]))]
			if ok.has(t):
				line += "  ·  %d%% pass" % roundi(100.0 * float(ok[t]))
			lines.append(line)
		return "
".join(lines)


## A legend swatch: a box (a stacked term), or a short solid or dashed line (an overlay line).
class Swatch extends Control:
	var color := Color.BLACK
	var kind := 0   # SWATCH_BOX, SWATCH_LINE or SWATCH_DASH

	func _draw() -> void:
		var y := size.y * 0.5
		match kind:
			1:
				draw_line(Vector2(0, y), Vector2(size.x, y), color, 2.0, true)
			2:
				draw_line(Vector2(0, y), Vector2(4, y), color, 2.0, true)
				draw_line(Vector2(8, y), Vector2(size.x, y), color, 2.0, true)
			_:
				draw_rect(Rect2(Vector2.ZERO, size), Color(color, 0.8 * color.a))


## The raw actions at `frame` as bars around zero (±4 full scale), dashed
## lines at the clip, grouped and labelled; then effort per effector.
class ActionBars extends Control:
	var data: Array = []
	var clip := 1.0
	var frame := 0
	const LIMIT := 2.0       # full scale; anything beyond gets a cap mark
	const BARS_H := 84.0

	func _draw() -> void:
		if data.is_empty():
			return
		var a: Array = data[clampi(frame, 0, data.size() - 1)]
		var f := Style.font(700)
		var n := a.size()
		var gap := 3.0           # extra space between groups
		var groups: Array = ACTION_GROUPS.filter(func(g): return g[1] + g[2] <= n)
		var bw := (size.x - gap * (groups.size() - 1)) / n
		var mid := BARS_H / 2.0
		var scale := (BARS_H / 2.0 - 2.0) / LIMIT
		draw_line(Vector2(0, mid), Vector2(size.x, mid), Style.GRAY_2, 1.0)
		for sgn in [-1.0, 1.0]:
			var y: float = mid - sgn * clip * scale
			draw_dashed_line(Vector2(0, y), Vector2(size.x, y), Style.GRAY_3, 1.0, 3.0)
		var x := 0.0
		var sat := 0
		for gi in groups.size():
			var g: Array = groups[gi]
			var gx := x
			for j in g[2]:
				var v := float(a[g[1] + j])
				var over := absf(v) > clip
				sat += 1 if over else 0
				var h := clampf(v, -LIMIT, LIMIT) * scale
				var r := Rect2(x + 1.0, mid - maxf(h, 0.0), bw - 2.0, absf(h))
				draw_rect(r, Style.CORAL if over else (Style.SKY.darkened(0.15) if gi % 2 == 0 else Style.MINT.darkened(0.15)))
				if absf(v) > LIMIT:      # off the scale
					var cy := mid - signf(v) * (BARS_H / 2.0 - 1.0)
					draw_line(Vector2(x, cy), Vector2(x + bw, cy), Style.INK, 2.0)
				x += bw
			# labels alternate between two rows so neighbours don't collide
			var ly := BARS_H + (10.0 if gi % 2 == 0 else 20.0)
			draw_line(Vector2(gx + 1, BARS_H + 1), Vector2(x - 1, BARS_H + 1), Style.GRAY_3, 1.0)
			draw_string(f, Vector2(gx, ly), g[0], HORIZONTAL_ALIGNMENT_LEFT, -1, 8, Style.INK_SOFT)
			x += gap
		draw_string(f, Vector2(size.x - 120, 9), "%d / %d clipped" % [sat, n], HORIZONTAL_ALIGNMENT_RIGHT, 120, 9,
			Style.CORAL.darkened(0.2) if sat > 0 else Style.INK_SOFT)
		# effort per effector, 0..1 (actions 15-19 mapped from [-1, 1])
		var ey := BARS_H + 30.0
		var ew := size.x / 5.0
		for e in 5:
			var v := clampf(0.5 * (float(a[15 + e]) + 1.0), 0.0, 1.0)
			var bx := e * ew
			draw_rect(Rect2(bx + 2, ey, ew - 4, 10), Style.GRAY_1)
			draw_rect(Rect2(bx + 2, ey, (ew - 4) * v, 10), Style.BUTTER.darkened(0.1))
			draw_string(f, Vector2(bx + 2, ey + 24), "%s %.2f" % [EFFECTORS[e], v],
				HORIZONTAL_ALIGNMENT_LEFT, ew - 4, 9, Style.INK_SOFT)
