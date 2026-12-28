extends Node3D
## Plays back a replay JSON written by `scripts/watch.py --replay <file>`.
##
## Which file: `godot --path godot_viewer -- --replay=/abs/path.json`, otherwise
## the newest *.json in ../replays/. `-- --open` (or `--open=/abs/dir`) asks first with
## the OS file picker in ../replays/ (cancel: the newest); Ctrl+O opens it any time,
## and a file picked there leaves live mode.
##
## Live mode: `-- --live` (or `--live=/abs/path.json`) follows ../replays/live.json,
## which scripts/live.py keeps rewriting from the newest policy during training.
## Each replay loops until it finishes; if the file has changed by then, the new
## episode loads, otherwise the same one plays again. The number keys pick what
## live.py records next from the goals its replays list (stand still, walk
## forward, ... -- whatever the stage asks for), 0 back to its random mix; the
## pick goes to live_goal.json beside live.json, and the next replay cuts in.
## Beside training it stays light: 40 fps focused, 24 not, 5 minimized (`--live-fps=F,U`),
## and live.py records only while live_watch.json (this viewer's heartbeat) says the
## window is open and not minimized (`_pace_live`).
## L toggles fails only: live.py throws away episodes the gate would pass and sends
## only failures (of the picked goal, or the mix), with how many passes it skipped.
## K cycles a drill's arm help (live.py `--helped`): forced on, forced off, as drawn.
## D cycles the difficulty: every episode type at the stage's dials at 100% (their tops, as the
## gate plays them), at 0%, or as drawn (where training has got to); the chip's tooltip lists the
## dials the episode on screen ran at (meta "dials").
## Clicking a past rung in the training panel's ladder card asks live.py for that rung's
## episodes with the same policy (its goals then on the number keys); clicking the rung
## being climbed goes back.
## S (or the Save button under the progress bar) keeps the replay on screen:
## the exact file as loaded, copied to ../replays/saved_<stage>_<date>_<time>.json
## (O and `--replay=` find it there), before live.py overwrites it.
## The icon before the title (status_icon.gd): a pulsing ring while a ladder process
## is climbing the rung the live replay came from (live_status.json beside live.json,
## which live.py keeps current from the ladder's pid), a split disc while an A/B's arms
## train (the shown arm's half pulsing), a skull when nothing trains (live.py just
## keeps replaying the last saved weights), a star for a replay file.
##
## Each wrestler gets a cartoon face (face.gd) from the art in ../assets, and
## breathes (breath.gd) faster as their stamina runs down.
##
## The training panel (train_panel.gd) shows the run's TensorBoard numbers and
## gate evaluations, the raw actions, and the reward / value per step.
##
## Each wrestler on screen gets a stat card (stat_card.gd) with a live posed
## portrait; the look throughout comes from style.gd.
##
## A gyoji (gyoji.gd, a child node in main.tscn) referees from the edge of the
## ring; it reads `replay` and `play_time` and can be removed freely. Child
## nodes with a key_hints() method get their keys added to the hint bar.
##
## Controls: Space pause | Left/Right step | R restart | +/- speed | O open next file | Ctrl+O pick a file
##           drag (left mouse) orbit | middle drag pan (follow off) | wheel zoom | F follow the wrestlers on/off
##           Esc quit | C cards: compact / verbose / body only / none | I event icons on/off | T training panel on/off
##           M sound (or its button): off (the default), acoustic, chiptune, realistic, cartoon
##           (replay_sound.gd; `--sound-family=NAME` starts on one, `--sound=0` leaves it out)
##
## The ground is the raised dohyo (dohyo.tscn) for stages that wrestle on it,
## otherwise a flat floor with the dohyo's markings (flat_ground.tscn).
##
## Skin tones are redrawn from a Memphis palette (style.gd recolor), mawashi in
## the complementary hue; event icons (event_icons.gd) mark grips, hits, dazes
## and wrestlers in trouble.
##
## Screenshots: `-- --shot=/abs/out.png [--at=SECONDS] [--hover=X,Y]` renders,
## saves the frame (after hovering the mouse at X,Y if given) and quits. The
## camera can be placed with `--yaw=RAD --pitch=RAD --dist=M`, and
## `--look=X,Y,Z` fixes its target (follow off).
##
## Diagnosis stills (shot_plan.gd has the moments and views):
##   --clean              starts with no HUD, cards, panel, expert bands (unless --gate= says) or
##                        gyoji (a venue keeps its crowd); the event icons in the scene stay
##                        (hand-hold arrows, holds, verdicts, ...)
##   --extra-clean        --clean without the event icons too: the wrestlers alone
##                        (only the starting state: H HUD, C cards, T panel, G gyoji,
##                        A crowd, I icons, E expert bands bring each back)
##   --bare               no HUD, cards or panel, but the world whole (venue stills)
##   --empty              --bare, and no wrestlers, sagari, icons, dust or gyoji either:
##                        the venue and its crowd alone (scripts/venue_value.py)
##   --dust=0             no clay dust, hit pellets or win ring (kept in a snip's args)
##   --at=SPEC            seconds, moments and ranges: `contact,a_tilt..end:3,win-0.2`
##   --view=V[,V]         side, far_side, above, three_quarter, a, b: placed from the
##                        wrestlers at each still (`--dist` overrides the fitted distance)
##   --size=WxH           the window (and so the stills) size
##   --stamp              moment, time and view written top left of each still
##   --sheet              also one contact sheet, rows = times, columns = views
##                        (stamped), <out>_sheet.png
##   --events             print the moments and quit (no stills)
## More than one still saves <out>_NN_<moment>_<view>.png. The moments found
## are printed either way.
##
## Embedded (`embedded = true`, set before it enters the tree): a replay stage
## for other scenes, e.g. the announcer's (announcer_director.gd). No camera,
## HUD, cards, panel, keys or command line; nothing loads until
## load_replay(path), and the host sets `play_time` each frame (the clock
## doesn't run by itself). `embedded_environment = false` also leaves out the
## sky and sun, for hosts that light their own world.
##
## Streaming (embedded, for a live sim: policy_showcase.gd): load_replay_data(data,
## true) builds the bodies, faces and ground from a replay dict already in memory
## (a one-frame setup), and the host then poses them each frame with
## stream_pose(frame, t); `frames` and `play_time` are left alone.

const PITCH_MIN := -1.55        # rad the orbit camera may look down (just short of straight down, where look_at flips)
const ReachGhosts = preload("res://reach_ghosts.gd")
const ImitationBand = preload("res://imitation_band.gd")
const GateView = preload("res://gate_view.gd")
const EndingChart = preload("res://ending_chart.gd")
const Face = preload("res://face.gd")
const Roster = preload("res://roster_data.gd")
const BodyMarks = preload("res://body_marks.gd")
const BodyHair = preload("res://body_hair.gd")
const Wraps = preload("res://wraps.gd")
const Swelling = preload("res://swelling.gd")
const GripGlow = preload("res://grip_glow.gd")
const InkView = preload("res://ink_view.gd")
const Breath = preload("res://breath.gd")
const Wounds = preload("res://wounds.gd")
const Bruises = preload("res://bruises.gd")
const SkinFx = preload("res://skin.gd")
const Style = preload("res://style.gd")
const StatCard = preload("res://stat_card.gd")
const EventIcons = preload("res://event_icons.gd")
const Dust = preload("res://dust.gd")
const ClayWear = preload("res://clay_wear.gd")
const ScreenShake = preload("res://screen_shake.gd")
const ReplayNosebleed = preload("res://replay_nosebleed.gd")
const WIN_THUD_DT := 0.15     # s: a thud this near the bout-ending touch is that touch's (dust win ring)
const TrainPanel = preload("res://train_panel.gd")
const FooterChip = preload("res://footer_chip.gd")
const FooterMenu = preload("res://footer_menu.gd")
const FOOTER_MARGIN := 16.0   # px between the footer and the window's bottom / sides
const BIG_STEP := 10            # ticks Shift+← / → steps at once
## The footer's key buttons: [text, keycode, ctrl?]; the add-ons' key_hints() follow.
const KEY_HINTS := [["ESC quit", KEY_ESCAPE], ["SPACE pause", KEY_SPACE], ["← back", KEY_LEFT],
	["→ step", KEY_RIGHT], ["R restart", KEY_R], ["− slower", KEY_MINUS], ["+ faster", KEY_EQUAL],
	["O next file", KEY_O], ["Ctrl+O open", KEY_O, true], ["F follow", KEY_F], ["C cards", KEY_C],
	["I icons", KEY_I], ["B reach", KEY_B], ["T training", KEY_T], ["H HUD", KEY_H], ["E experts", KEY_E], ["W ending", KEY_W]]
const DohyoShape = preload("res://dohyo_shape.gd")
const DohyoScene = preload("res://dohyo.tscn")
const Venue = preload("res://venues/venue.gd")
const FlatGroundScene = preload("res://flat_ground.tscn")
const CameraCollide = preload("res://camera_collide.gd")
const ShotPlan = preload("res://shot_plan.gd")
const END_HOLD := 1.5     # s the last frame is held, for the icons
const PARKED := 8.0       # m from the ring's centre: a pelvis further out is parked, not followed (follow_point)

@export var embedded := false
@export var embedded_environment := true
var streaming := false     # stream_pose() drives the bodies, see the header
const STREAM_SPAN := 600.0  # s of blinks and breaths laid out ahead when streaming (then repeated)
var loaded_path := ""
var replay := {}           # the loaded replay (recoloured), for optional add-ons like the gyoji
var frames: Array = []
var dt := 0.02
var bodies: Array[Node3D] = []
var pelvises: Array = []     # the bodies follow keeps in view (by replay body name)
var faces: Array = []
var breaths: Array = []
var wounds := {}            # wrestler prefix -> wounds.gd (bruises from the replay's impacts), shared with their card
var bruise_views: Array = []
var skins: Array = []       # skin.gd per wrestler (dents, ripples, grip pulls, jiggle)
var play_time := 0.0
var speed := 1.0
var paused := false
var follow := true
var replay_files: PackedStringArray = []
var file_index := 0
var live_path := ""          # set by --live: reload this file whenever it changes
var live_mtime := 0
var live_poll := 0.0
var live_fps := Vector2i(40, 24)   # live mode's frame cap: window focused, not (`--live-fps=F,U`; 0 uncapped)
var live_watch_beat := 0.0         # seconds to the next live_watch.json heartbeat
var live_watch_seen := ""          # the state last written, so a change is written at once
var live_meta := {}
var ladder_run = null         # live_status.json: the run a ladder process climbs now (null: none, or no live.py)
var training_runs: Array = []  # live_status.json: every run a train.py is training now, ladder or not
var live_jobs: Array = []      # live_status.json: evals etc. running without training (ladder_pid.job: kind, what, runs, since)
var live_stalled: Array = []   # live_status.json: trainers / the ladder alive but silent (sumo/hang_watch.py: run, phase, since)
var ab_arms: Dictionary = {}   # live_status.json: the running A/B's arm runs -> {ab, arm, control, phase, run} (ladder_pid.ab_arms)
var status_mtime := -1
var key_row: HFlowContainer  # the footer's key buttons, venue / sound / save after them
var goal_row: HFlowContainer # live mode: the stage's goals and request toggles, under the keys
var goal_pending := ""       # goal asked for whose replay hasn't arrived yet ("" none)
var goal_asked := false
var fails_only := false      # live mode: L, show only failed episodes (synced from meta)
var fails_asked := false     # a fails-only toggle whose replay hasn't arrived yet
var helped_req := ""         # live mode: K, a drill's arm help forced "on" / "off", "" as drawn (synced from meta)
var helped_asked := false    # a help request whose replay hasn't arrived yet
var diff_req := ""           # live mode: D, the dials forced to difficulty "1" / "0", "" as drawn (synced from meta)
var diff_asked := false      # a difficulty request whose replay hasn't arrived yet
var body_req := ""           # live mode: a test body's region clicked in the gate block, "" all (synced from meta)
var body_asked := false      # a body request whose replay hasn't arrived yet
var stage_req := ""          # live mode: a past rung clicked in the ladder card, "" the run's own (synced from meta)
var stage_asked := false     # a rung request whose replay hasn't arrived yet
var live_text := ""          # live mode: the replay on screen as loaded, for S to save
var save_button: Button      # live mode: saves live_text (S)
var venue_button: Button     # dohyo replays: the venue dropdown (V cycles; footer_menu.gd)
var faces_button: Button     # the faces: the 3D art or the drawn ukiyo-e ones (Y cycles; face_ukiyoe.gd MODES)
var hall_button: Button      # dohyo replays in a stable's venue: its training hall or its showtime one (Shift+V)
var sound_button: Button     # the sound family dropdown (M cycles; replay_sound.gd)
var crowd_button: Button     # the crowd dropdown (A cycles; crowd.gd)

var cam: Camera3D
var cam_yaw := 0.6
var cam_pitch := -0.45
var cam_dist := 5.0
var cam_target := Vector3(0, 0.9, 0)
var _cam_pos = null           # where the camera is (camera_collide.gd follow()); null: placed afresh
var _prev_cam_q = null          # last frame's camera rotation, to nudge the portraits by its turns
var hud: Label                # second row, first cell: the clock (or a status message)
var hud_speed: Label          # second row: the timescale
var hud_detail: Label         # second row: what the live rung is testing (body, traits)
var hud_paused: Label
var hud_title: Label
var hud_icon: Control         # before the title: live + training / live, idle / replay (status_icon.gd)
var hud_pill: Control         # the header, which the left body-only card sits under
var progress: ProgressBar
var ui: CanvasLayer
var cards: Array = []
## C cycles the cards: the portrait stat card (compact), the same card verbose
## (stat_card_verbose.gd), the body figure alone on a tall card, or none.
## Training replays start on "body", bouts on "portrait".
const CARD_MODES := ["portrait", "verbose", "body", "none"]
var card_mode := "portrait"
var cards_toggled := false  # once C is pressed, its choice sticks across file loads
var icons: Node3D
var dust: Node3D            # dust.gd: clay kicked up by sliding feet and ground thuds
var shake := ScreenShake.new()   # screen_shake.gd: the view jolted by the thuds (--shake=K)
var clay_wear               # clay_wear.gd: marks left in the clay (on unless --clay=0), or null
var show_icons := true
var dust_off := false          # no clay dust, pellets or win ring (as --dust=0; an embedding scene sets it)
var reach_mode := ReachGhosts.start_mode()   # reach_ghosts.gd: B cycles none / hands + feet / + head / label ghosts alone, held across replays
var imi_band: Control         # imitation_band.gd: which imitation source shaped each step, over the progress bar
var gate_view: Control        # gate_view.gd: the multi-expert gate's weights, band and dial, over the imitation band
var ending_chart: Control     # ending_chart.gd: data/bout_endings.json as a flowchart, the ending's path lit (W)
var show_endings := EndingChart.start_on()   # held across replays
var ending_ok := false        # this replay has an ending to chart
var gate_mode := GateView.start_mode()   # E cycles the wrestlers' bands / every band / none, held across replays
var train_panel: Control
var show_train := true
var shot := {}
var snip := {}               # --snip=snip.json (snip.gd): the look and camera a snip was taken with
var pinned_cam = null        # Transform3D: --snip's camera, placed exactly (no orbit, no collision slide)
var pinned_offset := Vector2.ZERO    # its h / v offsets (the screen shake there)
var hud_bottom: Control       # the footer: the gate view, then hud_rest
var hud_rest: Control         # the imitation band, progress bar, key hints and buttons (H hides them with the header; not the gate view, which E has)
var clean := false           # --clean / --extra-clean (see the header)
var stamp: Label             # --stamp: what each still shows, top left
var ground: Node3D          # dohyo.tscn, flat_ground.tscn or a venue, see _build_ground
var bare_parts: Array = []  # venue parts laid on the bare dohyo: ground_fog.gd (`--ground-fog=1`), smoke_trails.gd (`--smoke=1`)
var ground_key := []
var venue := ""             # --venue=ID: this venue (venues/<ID>.tscn) whatever the replay names; "none": the bare dohyo
var venue_hall := ""        # "training" / "showtime": that hall of whichever stable's venue is shown (the hall toggle, Shift+V); "": as picked
var world_env: WorldEnvironment   # the default sky and sun, swapped out while a venue lights its own world
var sun_node: DirectionalLight3D


func _ready() -> void:
	if embedded:
		if embedded_environment:
			world_env = WorldEnvironment.new()
			world_env.environment = Style.environment()
			add_child(world_env)
			sun_node = Style.sun()
			add_child(sun_node)
		return
	get_tree().root.theme = Style.theme()
	var user_args := OS.get_cmdline_user_args()
	# bodies' outlines opened in a view of their own (ink_view.gd): ink_auto.gd turns it on
	# (and reads the --ink* flags); every replay viewer, embedded ones too, makes its world's
	# ink view itself (below), so its parts' ink dups exist before skin.gd looks for them
	var snipper := preload("res://snip.gd").new()     # F8: snip a region (snip.gd); there in stills too, for its key hint
	snipper.name = "Snip"
	snipper.viewer = self
	add_child(snipper)
	# sound on the replay clock (replay_sound.gd, docs/sound.md): not in stills; before the
	# environment, so its M key reaches the hint bar
	# (in stills too, silent: it gives the faces their speaking mouths)
	if not "--sound=0" in user_args:
		add_child(preload("res://replay_sound.gd").new())
	clean ="--clean" in user_args or "--extra-clean" in user_args
	if clean:
		# the referees hidden, still there for G to bring back (sagari keep their own
		# --sagari); the crowd is left as it is: off on the bare dohyo, a venue's
		# own in a venue, where it cheers (A still cycles it)
		for c in get_children():
			if c.name.begins_with("Gyoji"):
				c.visible = false
	if "--empty" in user_args:
		for c in get_children():
			if c.name.begins_with("Gyoji") or c.name == "Sagari":
				remove_child(c)
				c.queue_free()
	_build_environment()
	for arg in user_args:
		if arg.begins_with("--gpu-bench="):     # frame times, then quit (gpu_bench.gd)
			var bench: Node = load("res://gpu_bench.gd").new()
			bench.seconds = float(arg.get_slice("=", 1))
			add_child(bench)
		if arg.begins_with("--reload-bench="):  # load the replay again N times, counting what's left behind
			var rb: Node = load("res://reload_bench.gd").new()
			rb.loads = int(arg.get_slice("=", 1))
			add_child(rb)
		if arg.begins_with("--sky-watch="):     # the sky flicker diagnostic (sky_watch.gd)
			var sw := Node.new()
			sw.set_script(load("res://sky_watch.gd"))
			var parts := arg.substr(12).split(",")
			sw.seconds = float(parts[0])
			if parts.size() > 1:
				sw.out_dir = parts[1]
			add_child(sw)
			paused = true
	replay_files = _find_replays()
	var path := ""
	var open_dir := ""
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--replay="):
			path = arg.substr(9)
		elif arg == "--open" or arg.begins_with("--open="):
			open_dir = arg.substr(7) if arg.begins_with("--open=") else _replays_dir()
		elif arg == "--live" or arg.begins_with("--live="):
			live_path = arg.substr(7) if arg.begins_with("--live=") else \
				ProjectSettings.globalize_path("res://").path_join("../replays/live.json").simplify_path()
		elif arg.begins_with("--live-fps="):
			var lf := arg.substr(11).split(",")
			live_fps = Vector2i(int(lf[0]), int(lf[1] if lf.size() > 1 else lf[0]))
		elif arg.begins_with("--shot="):
			shot["path"] = arg.substr(7)
		elif arg.begins_with("--crop="):                         # x,y,w,h in the frame's pixels
			var c := arg.substr(7).split(",")
			shot["crop"] = Rect2i(int(c[0]), int(c[1]), int(c[2]), int(c[3]))
		elif arg.begins_with("--snip="):
			var sj = JSON.parse_string(FileAccess.get_file_as_string(arg.substr(7)))
			if sj is Dictionary:
				snip = sj
			else:
				push_error("could not read " + arg.substr(7))
		elif arg.begins_with("--at="):
			shot["spec"] = arg.substr(5)
		elif arg.begins_with("--pitch="):
			cam_pitch = clampf(float(arg.substr(8)), PITCH_MIN, 1.3)     # radians, negative looks down (up to _pitch_max(): the ground decides, see _build_ground)
		elif arg.begins_with("--yaw="):
			cam_yaw = float(arg.substr(6))                           # radians round the target
		elif arg.begins_with("--dist="):
			cam_dist = clampf(float(arg.substr(7)), 1.0, 20.0)       # m from the target
			shot["dist"] = cam_dist
		elif arg.begins_with("--look="):
			var xyz := arg.substr(7).split(",")                    # a fixed target, follow off
			cam_target = Vector3(float(xyz[0]), float(xyz[1]), float(xyz[2]))
			follow = false
		elif arg.begins_with("--hover="):
			var xy := arg.substr(8).split(",")
			shot["hover"] = Vector2(float(xy[0]), float(xy[1]))
		elif arg.begins_with("--venue="):
			venue = arg.substr(8)
		elif arg.begins_with("--venue-fog="):           # BEGIN,END,AMOUNT: try other fog
			var f := arg.substr(12).split(",")
			Venue.fog_override = Vector3(float(f[0]), float(f[1]), float(f[2]))
		elif arg.begins_with("--venue-hue="):
			Venue.hue_override = float(arg.substr(12))
		elif arg.begins_with("--cards="):                        # portrait / verbose / body / none, as C picks
			if arg.substr(8) in CARD_MODES:
				card_mode = arg.substr(8)
				cards_toggled = true
		elif arg.begins_with("--view="):
			shot["views"] = Array(arg.substr(7).split(",", false))
		elif arg.begins_with("--size="):
			var wh := arg.substr(7).split("x")
			get_window().size = Vector2i(int(wh[0]), int(wh[1]))
		elif arg == "--stamp":
			shot["stamp"] = true
		elif arg == "--sheet":
			shot["sheet"] = true
			shot["stamp"] = true
		elif arg == "--events":
			shot["events_only"] = true
			shot["path"] = ""
	if "--bare" in OS.get_cmdline_user_args() or "--empty" in OS.get_cmdline_user_args():
		ui.visible = false
		show_train = false
		card_mode = "none"
		cards_toggled = true
	if clean:
		_show_hud(false)
		if not Array(OS.get_cmdline_user_args()).any(func(a): return a.begins_with("--gate=")):
			gate_mode = 0               # the gate view stays up without the HUD (E), so off for clean stills
			if gate_view:
				gate_view.set_mode(0)
		show_icons = not "--extra-clean" in OS.get_cmdline_user_args()
		show_train = false
		card_mode = "none"
		cards_toggled = true
	if shot.has("stamp"):
		var layer := CanvasLayer.new()
		layer.layer = 5
		add_child(layer)
		stamp = Style.label("", 18, Style.INK, 800)
		stamp.position = Vector2(16, 10)
		layer.add_child(stamp)
	if not snip.is_empty():
		_apply_snip(user_args)
		# a live snip's copy is played as a live file, so the header, panel and
		# hints are live mode's, as they were
		path = "" if snip.get("live", false) else str(snip["replay"])
		live_path = str(snip["replay"]) if snip.get("live", false) else ""
	if open_dir != "" and path == "":
		_open_dialog(open_dir, true)
		return
	if live_path != "":
		if FileAccess.file_exists(live_path):
			_load_live()
		else:
			hud.text = "Waiting for %s  (run scripts/live.py)" % live_path
		return
	_load_initial(path)


## The viewer as a snip (snip.gd) saw it: the replay's clock, the window's size,
## the camera exactly where it was, the HUD, training panel, icons and gyoji
## shown or not (cards, reach ghosts, venue, crowd and sagari come as flags in the
## snip's command), and with --shot, `--at` and a crop to the region (unless the
## command line gives its own).
func _apply_snip(user_args: PackedStringArray) -> void:
	var given := " ".join(user_args)
	if not "--at=" in given:
		shot["spec"] = str(snip.get("t", 0.0))
	if not "--size=" in given and snip.has("window"):
		get_window().size = Vector2i(int(snip["window"][0]), int(snip["window"][1]))
	if shot.has("path") and not shot.has("crop") and snip.has("region"):
		var r: Array = snip["region"]
		shot["crop"] = Rect2i(int(r[0]), int(r[1]), int(r[2]), int(r[3]))
		shot["frame"] = Vector2i(int(snip["frame"][0]), int(snip["frame"][1]))
	var c: Dictionary = snip.get("camera", {})
	if c.has("basis"):
		var b: Array = c["basis"]
		var o: Array = c["origin"]
		pinned_cam = Transform3D(Basis(Vector3(b[0], b[1], b[2]), Vector3(b[3], b[4], b[5]), Vector3(b[6], b[7], b[8])),
			Vector3(o[0], o[1], o[2]))
		pinned_offset = Vector2(float(c.get("h_offset", 0.0)), float(c.get("v_offset", 0.0)))
		cam.fov = float(c.get("fov", cam.fov))
		cam_yaw = float(c.get("yaw", cam_yaw))
		cam_pitch = float(c.get("pitch", cam_pitch))
		cam_dist = float(c.get("dist", cam_dist))
		var tg: Array = c.get("target", [0, 0.9, 0])
		cam_target = Vector3(tg[0], tg[1], tg[2])
	follow = false
	show_train = bool(snip.get("train", show_train))
	show_icons = bool(snip.get("icons", show_icons))
	_show_hud(bool(snip.get("hud", true)))
	var gy: Dictionary = snip.get("gyoji", {})
	for ch in get_children():
		if gy.has(str(ch.name)):
			ch.visible = bool(gy[str(ch.name)])


## Command-line flags a snip sets itself, left out of the ones it passes on.
const SNIP_OWN := ["--replay=", "--live", "--open", "--shot=", "--at=", "--view=", "--size=", "--yaw=",
	"--pitch=", "--dist=", "--look=", "--cards=", "--venue=", "--clean", "--extra-clean",
	"--reach=", "--crowd=", "--sagari=", "--tear-sagari=", "--snip=", "--crop=", "--stamp",
	"--sheet", "--events", "--hover=", "--gate=", "--gpu-bench=", "--reload-bench=", "--sky-watch=", "--snip-test="]


## What snip.gd saves with a snip (see its header): enough to render the same
## pixels again with `--snip=`. "args": the command line as given less what the
## snip sets itself, plus the look that has flags.
func snip_state() -> Dictionary:
	var t := cam.global_transform
	var b := t.basis
	var gy := {}
	for ch in get_children():
		if str(ch.name).begins_with("Gyoji"):
			gy[str(ch.name)] = ch.visible
	var args: Array = []
	for a in OS.get_cmdline_user_args():
		var own := false
		for p in SNIP_OWN:
			if a == p or a.begins_with(p if p.ends_with("=") else p + "="):
				own = true
		if not own:
			args.append(a)
	args.append("--cards=" + card_mode)
	args.append("--reach=%d" % reach_mode)
	args.append("--gate=%d" % gate_mode)
	if not replay.is_empty() and DohyoShape.in_replay(replay):
		var vid := venue_of(replay)
		args.append("--venue=" + (vid if vid != "" else "none"))
	var crowd = get_node_or_null("Crowd")
	if crowd and crowd.get("_chosen"):
		args.append("--crowd=" + str(crowd.mode))
	var sag = get_node_or_null("Sagari")
	if sag:
		if sag.has_method("style") and sag.style() != "":
			args.append("--sagari=" + sag.style())
		var tears = sag.get("_tears")
		if tears is Array and not tears.is_empty():
			args.append("--tear-sagari=" + ",".join(tears.map(func(x): return "%.4f" % float(x))))
	return {
		"replay": loaded_path,
		"live": live_path != "",
		"status": hud_icon.state,
		"live_text": live_text,
		"t": play_time,
		"window": [get_window().size.x, get_window().size.y],
		"camera": {
			"basis": [b.x.x, b.x.y, b.x.z, b.y.x, b.y.y, b.y.z, b.z.x, b.z.y, b.z.z],
			"origin": [t.origin.x, t.origin.y, t.origin.z],
			"fov": cam.fov, "h_offset": cam.h_offset, "v_offset": cam.v_offset,
			"yaw": cam_yaw, "pitch": cam_pitch, "dist": cam_dist,
			"target": [cam_target.x, cam_target.y, cam_target.z],
		},
		"hud": hud_pill.visible,
		"train": train_panel != null and train_panel.visible,
		"icons": show_icons,
		"gyoji": gy,
		"args": args,
	}


## `path`, or with none the newest replay in ../replays/.
func _load_initial(path: String) -> void:
	if path == "" and replay_files.size() > 0:
		path = replay_files[replay_files.size() - 1]
		file_index = replay_files.size() - 1
	if path == "":
		hud.text = "No replay found. Run scripts/watch.py --replay replays/x.json"
		return
	_load(path)


func _replays_dir() -> String:
	return ProjectSettings.globalize_path("res://").path_join("../replays").simplify_path()


## The OS file picker (Godot's own where there is none) on `dir`; a picked file loads
## and ends live mode. `at_start`: cancelling loads what would have loaded without it.
func _open_dialog(dir: String, at_start := false) -> void:
	var dlg := FileDialog.new()
	dlg.file_mode = FileDialog.FILE_MODE_OPEN_FILE
	dlg.access = FileDialog.ACCESS_FILESYSTEM
	dlg.use_native_dialog = true
	dlg.filters = PackedStringArray(["*.json ; Replays"])
	dlg.title = "Open replay"
	dlg.current_dir = dir
	dlg.size = Vector2i(900, 600)
	add_child(dlg)
	var done := func(picked: String) -> void:
		dlg.queue_free()
		if picked != "":
			if live_path != "":
				_write_live_watch(false, "closed")   # live.py idles
				Engine.max_fps = 0
			live_path = ""
			live_meta = {}
			replay_files = _find_replays()
			file_index = maxi(0, replay_files.find(picked.replace("\\", "/")))
			_load(picked)
		elif at_start:
			if live_path != "":
				if FileAccess.file_exists(live_path):
					_load_live()
				else:
					hud.text = "Waiting for %s  (run scripts/live.py)" % live_path
			else:
				_load_initial("")
	dlg.file_selected.connect(done)
	dlg.canceled.connect(done.bind(""))
	dlg.popup_centered()


func _find_replays() -> PackedStringArray:
	var dir_path := _replays_dir()
	var out := PackedStringArray()
	var d := DirAccess.open(dir_path)
	if d == null:
		return out
	var names: Array = []
	for f in d.get_files():
		if f.ends_with(".json"):
			names.append(dir_path.path_join(f))
	names.sort_custom(func(a, b): return FileAccess.get_modified_time(a) < FileAccess.get_modified_time(b))
	for n in names:
		out.append(n)
	return out


func _build_environment() -> void:
	world_env = WorldEnvironment.new()
	world_env.environment = Style.environment()
	add_child(world_env)
	sun_node = Style.sun()
	add_child(sun_node)

	cam = Camera3D.new()
	cam.fov = 50.0
	add_child(cam)

	var paper := CanvasLayer.new()
	paper.layer = 0
	var grain := ColorRect.new()
	grain.set_anchors_preset(Control.PRESET_FULL_RECT)
	grain.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var gm := ShaderMaterial.new()
	gm.shader = load("res://paper.gdshader")
	grain.material = gm
	paper.add_child(grain)
	add_child(paper)

	ui = CanvasLayer.new()
	ui.layer = 1
	add_child(ui)
	var pill := PanelContainer.new()
	pill.name = "header"  # (named: the announcer's [arrow:] finds it)
	hud_pill = pill
	pill.add_theme_stylebox_override("panel", Style.with_shadow(Style.box(Style.PAPER, 20, Vector2(18, 10)), Vector2(0, 4), 0.08))
	pill.position = Vector2(22, 18)
	pill.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var lines := VBoxContainer.new()
	lines.add_theme_constant_override("separation", 0)
	hud_title = Style.label("", 16, Style.INK, 800)
	hud_title.name = "header_title"
	var title_row := HBoxContainer.new()
	title_row.add_theme_constant_override("separation", 8)
	hud_icon = preload("res://status_icon.gd").new()
	hud_icon.name = "status_icon"
	title_row.add_child(hud_icon)
	title_row.add_child(hud_title)
	lines.add_child(title_row)
	# the second row is a grid of cells, each as wide as its widest value, so the
	# clock ticking over doesn't shuffle what follows it
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 0)
	hud = Style.label("", 13, Style.INK_SOFT, 600)
	hud.name = "clock"
	hud.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	hud_speed = Style.label("", 13, Style.INK_SOFT, 600)
	hud_detail = Style.label("", 13, Style.INK_SOFT, 600)
	hud_paused = Style.label("PAUSED", 13, Style.INK_SOFT, 600)
	hud_speed.name = "speed"
	hud_detail.name = "detail"
	hud_paused.name = "paused"
	for cell in [hud, hud_speed, hud_detail, hud_paused]:
		if cell != hud:
			var dot := Style.label("   ·   ", 13, Style.INK_SOFT, 600)
			row.add_child(dot)
			cell.set_meta("dot", dot)
		row.add_child(cell)
		if cell != hud:
			_show_cell(cell, false)     # until a replay is playing
	lines.add_child(row)
	pill.add_child(lines)
	ui.add_child(pill)

	var bottom := VBoxContainer.new()
	hud_bottom = bottom
	bottom.name = "footer"
	bottom.add_theme_constant_override("separation", 8)
	bottom.mouse_filter = Control.MOUSE_FILTER_IGNORE
	progress = ProgressBar.new()
	progress.name = "progress"
	progress.show_percentage = false
	progress.custom_minimum_size = Vector2(440, 10)
	progress.add_theme_stylebox_override("background", Style.box(Style.GRAY_2, 99, Vector2.ZERO))
	progress.add_theme_stylebox_override("fill", Style.box(Style.CORAL, 99, Vector2.ZERO))
	# click or drag on it scrubs (paused while held, playing again after if it was)
	progress.mouse_filter = Control.MOUSE_FILTER_STOP
	progress.mouse_default_cursor_shape = Control.CURSOR_POINTING_HAND
	progress.gui_input.connect(_scrub_input)
	gate_view = GateView.new()
	gate_view.name = "gate"
	gate_view.visible = false
	gate_view.mode = gate_mode
	bottom.add_child(gate_view)
	ending_chart = EndingChart.new()
	ending_chart.name = "endings"
	ending_chart.visible = false
	bottom.add_child(ending_chart)
	bottom.move_child(ending_chart, 0)
	imi_band = ImitationBand.new()
	imi_band.name = "imitation"
	imi_band.visible = false
	bottom.add_child(imi_band)
	bottom.add_child(progress)
	# the key hints as buttons (each presses its key), then the venue, sound and save
	# buttons; a flow that wraps onto more lines when the window is too narrow for one
	key_row = HFlowContainer.new()
	key_row.name = "key_hints"
	key_row.alignment = FlowContainer.ALIGNMENT_CENTER
	key_row.add_theme_constant_override("h_separation", 4)
	key_row.add_theme_constant_override("v_separation", 4)
	key_row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var keys: Array = KEY_HINTS.duplicate()
	# add-on children (the gyoji, sagari, crowd, snip) that are present add their own keys
	var crowd: Node = get_node_or_null("Crowd")
	for c in get_children():
		if c == crowd:
			continue                   # a dropdown of its own, below
		if c.has_method("key_hints") and str(c.key_hints()) != "":
			for h in str(c.key_hints()).split(" · "):
				var code := OS.find_keycode_from_string(h.get_slice(" ", 0))
				if code != KEY_NONE:
					keys.append([h, code])
	for k in keys:
		var chip := FooterChip.new(str(k[0]), "Same as the key: " + str(k[0]).get_slice(" ", 0))
		chip.pressed.connect(_press_key.bind(int(k[1]), k.size() > 2 and bool(k[2])))
		key_row.add_child(chip)
	# venue, sound and crowd: dropdowns (their keys still cycle them)
	venue_button = FooterMenu.new("The venue round the dohyo (V: the next one)",
		func(): return venue_ids().map(func(v): return [v, _venue_label(v)]),
		func(): return _venue_shown().trim_suffix(TRAINING) if _venue_shown() != "" else "none",
		set_venue,
		func(): return "V venue: " + _venue_label(_venue_shown()))
	hall_button = FooterChip.new("", "The stable's training hall (its keikoba: training bouts) or its showtime hall (honbasho) (Shift+V)")
	hall_button.pressed.connect(toggle_hall)
	save_button = FooterChip.new("", "Copy this replay into replays/ so it outlasts the next live one")
	save_button.pressed.connect(_save_live)
	save_button.visible = false
	faces_button = FooterChip.new("", "The faces: the 3D art, or the drawn ukiyo-e ones with brows and nose, brows alone, or neither (Y: the next)")
	faces_button.pressed.connect(toggle_faces)
	_label_faces()
	var buttons := [venue_button, hall_button, faces_button, save_button]
	if has_node("Sound"):          # replay_sound.gd: M cycles the sound families
		var sound: Node = get_node("Sound")
		sound_button = FooterMenu.new("Sound: off or a family (M: the next one)",
			func(): return [["", "off"]] + sound.families.map(func(f): return [f, f]),
			func(): return sound.family if sound.enabled else "",
			sound.select,
			sound.button_text)
		buttons.insert(1, sound_button)
	if crowd:                      # crowd.gd: A cycles its modes
		crowd_button = FooterMenu.new("The crowd: how many of the cushions are filled (A: the next setting)",
			func(): return crowd.MODES.map(func(m): return [m, "shimpan only" if m == "shimpan" else m]),
			func(): return crowd.mode,
			crowd.pick,
			func(): return "A crowd: " + ("shimpan only" if crowd.mode == "shimpan" else str(crowd.mode)))
		buttons.insert(1, crowd_button)
	for b in buttons:
		b.visibility_changed.connect(_fit_footer)
		if b.has_signal("relabelled"):
			b.relabelled.connect(_fit_footer)
		key_row.add_child(b)
	bottom.add_child(key_row)
	# live mode: the stage's goals and the request toggles (L, K, the past rung), as buttons
	goal_row = HFlowContainer.new()
	goal_row.name = "goals"
	goal_row.alignment = FlowContainer.ALIGNMENT_CENTER
	goal_row.add_theme_constant_override("h_separation", 4)
	goal_row.add_theme_constant_override("v_separation", 4)
	goal_row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	goal_row.visible = false
	bottom.add_child(goal_row)
	if ground and not replay.is_empty():
		_show_venue_button(DohyoShape.in_replay(replay), venue_of(replay))
	# everything but the gate view in one box, which H hides (the gate view keeps E's mode)
	var rest := VBoxContainer.new()
	hud_rest = rest
	rest.name = "hud"
	rest.add_theme_constant_override("separation", 8)
	rest.mouse_filter = Control.MOUSE_FILTER_IGNORE
	for c in bottom.get_children():
		if c != gate_view and c != ending_chart:
			bottom.remove_child(c)
			rest.add_child(c)
	bottom.add_child(rest)
	ui.add_child(bottom)
	bottom.set_anchors_preset(Control.PRESET_CENTER_BOTTOM)
	bottom.grow_horizontal = Control.GROW_DIRECTION_BOTH
	bottom.grow_vertical = Control.GROW_DIRECTION_BEGIN
	bottom.minimum_size_changed.connect(_fit_footer_height, CONNECT_DEFERRED)
	get_viewport().size_changed.connect(_fit_footer)
	_fit_footer()


## The ground under the replay: the raised dohyo (dohyo.tscn) for stages that
## wrestle on it, else the flat floor with the dohyo's markings painted on
## (flat_ground.tscn). On the dohyo, a venue (venues/<id>.tscn, docs/venues.md)
## stands round it when the replay's meta names one ("venue") or `--venue=ID`
## asks (`--venue=none`: the bare dohyo), and lights the world in place of the
## default sky and sun. Rebuilt only when one of those or the ring's radius
## changes, so live mode can move on to a later stage.
func _build_ground(data: Dictionary) -> void:
	var radius := float(data["ring_radius"])
	var on_dohyo := DohyoShape.in_replay(data)
	var vid := venue_of(data) if on_dohyo else ""
	var key := [on_dohyo, radius, vid]
	if ground and ground_key == key:
		return
	if ground:
		remove_child(ground)
		ground.queue_free()
	if vid != "":
		ground = load("res://venues/%s.tscn" % vid).instantiate()
	else:
		ground = (DohyoScene if on_dohyo else FlatGroundScene).instantiate()
	add_child(ground)
	ground.setup(radius)
	cam_pitch = minf(cam_pitch, _pitch_max())
	ground_key = key
	_show_venue_button(on_dohyo, vid)
	bare_parts = []
	if on_dohyo and vid == "":
		var args := OS.get_cmdline_user_args()
		# the venues' reactive ground fog and smoke, on the bare dohyo (freed with the ground)
		if "--ground-fog=1" in args:
			var fog = preload("res://venues/parts/ground_fog.gd").new()
			fog.name = "GroundFog"
			fog.half_size = Vector2(8.0, 8.0)
			bare_parts.append(fog)
		if "--smoke=1" in args:
			var smoke = preload("res://venues/parts/smoke_trails.gd").new()
			smoke.name = "Smoke"
			bare_parts.append(smoke)
		for part in bare_parts:
			part.position.y = -DohyoShape.value("clay_height")
			ground.add_child(part)
			part.build(null)
	_light_world()


## The venues V cycles through: "none" (the bare dohyo), then every
## venues/<id>.tscn but the base, the labs (`*_lab`) and the training halls
## (`<stable>_training`: the hall toggle picks those, training_id()).
static func venue_ids() -> Array:
	var ids := ["none"]
	var found: Array = []
	for f in DirAccess.get_files_at("res://venues"):
		f = f.trim_suffix(".remap")
		if f.ends_with(".tscn") and f != "venue_base.tscn" and not f.ends_with("_lab.tscn") and not f.ends_with(TRAINING + ".tscn"):
			found.append(f.get_basename())
	found.sort()
	ids.append_array(found)
	return ids


const TRAINING := "_training"


## A stable venue's training hall (venues/<stable>_training.tscn: training_room.gd).
static func training_id(vid: String) -> String:
	return vid.trim_suffix(TRAINING) + TRAINING


## Show the replay in the next venue, staying at the same moment (V, or the
## button under the progress bar), in the same hall (training or showtime).
## Sticks for later replays, like --venue.
func cycle_venue() -> void:
	if replay.is_empty() or not DohyoShape.in_replay(replay):
		return
	var ids := venue_ids()
	var now_id := venue_of(replay).trim_suffix(TRAINING)
	var i := ids.find(now_id if now_id != "" else "none")
	set_venue(ids[(i + 1) % ids.size()])


## Switch the stable's venue shown between its training hall and its showtime
## hall (Shift+V, or the footer's hall button), staying at the same moment. Sticks
## for later replays and every stable V or the dropdown moves to.
func toggle_hall() -> void:
	if replay.is_empty() or not DohyoShape.in_replay(replay):
		return
	var now_id := venue_of(replay)
	if now_id == "":
		return
	venue_hall = "showtime" if now_id.ends_with(TRAINING) else "training"
	set_venue(now_id.trim_suffix(TRAINING))


## Y: the next face mode (face_ukiyoe.gd MODES: cartoon, ukiyo-e with brows and nose, without the nose, plain), rebuilt at the same moment; held for later replays.
func toggle_faces() -> void:
	Face.Uk.set_mode(Face.Uk.mode + 1)
	_label_faces()
	if replay.is_empty():
		return
	var t := play_time
	var was_paused := paused
	_build(replay, loaded_path)
	play_time = t
	paused = was_paused


func _label_faces() -> void:
	if faces_button:
		faces_button.text = "Y faces: " + Face.Uk.MODE_LABELS[Face.Uk.mode]


## Show the replay in venue `vid` ("none": the bare dohyo), staying at the same moment
## (the footer's venue dropdown). Sticks for later replays, like --venue.
func set_venue(vid: String) -> void:
	if replay.is_empty() or not DohyoShape.in_replay(replay):
		return
	if venue_hall == "" and _venue_shown() != "":     # a stable picked keeps the hall shown
		venue_hall = "training" if _venue_shown().ends_with(TRAINING) else "showtime"
	venue = vid
	var t := play_time
	var was_paused := paused
	_build(replay, loaded_path)
	play_time = t
	paused = was_paused


## A footer key button pressed: send its key through the input as if typed (so the
## add-ons' own `_unhandled_input` / `_input` take it too).
func _press_key(code: int, ctrl := false) -> void:
	for down in [true, false]:
		var ev := InputEventKey.new()
		ev.keycode = code
		ev.physical_keycode = code
		ev.ctrl_pressed = ctrl
		ev.pressed = down
		Input.parse_input_event(ev)


## The footer as wide as its buttons on one line (never under the progress bar's 440 px),
## but no wider than the window less its margins; the flows wrap inside that.
func _fit_footer() -> void:
	if hud_bottom == null or key_row == null:
		return
	var w := progress.custom_minimum_size.x
	for f in [key_row, goal_row]:
		if f.visible:
			w = maxf(w, _line_width(f))
	if ending_chart and ending_chart.visible:      # (the chart takes the window's width)
		w = INF
	w = minf(w, get_viewport().get_visible_rect().size.x - 2.0 * FOOTER_MARGIN)
	hud_bottom.custom_minimum_size.x = w
	hud_bottom.offset_left = -w * 0.5
	hud_bottom.offset_right = w * 0.5
	_fit_footer_height()


## Keep the footer's bottom edge FOOTER_MARGIN up from the window's as its flows wrap or unwrap.
func _fit_footer_height() -> void:
	if hud_bottom == null:
		return
	hud_bottom.offset_bottom = -FOOTER_MARGIN
	hud_bottom.offset_top = -FOOTER_MARGIN - hud_bottom.get_combined_minimum_size().y


## How wide a flow's visible children are side by side on one line.
func _line_width(f: FlowContainer) -> float:
	var w := 0.0
	var n := 0
	for c in f.get_children():
		if c is Control and c.visible:
			w += c.get_combined_minimum_size().x
			n += 1
	return w + maxf(n - 1, 0) * f.get_theme_constant("h_separation")


func _show_venue_button(on_dohyo: bool, vid: String) -> void:
	if venue_button == null:
		return
	venue_button.visible = on_dohyo and not embedded
	venue_button.refresh()
	if hall_button:
		hall_button.visible = on_dohyo and not embedded and vid != "" \
			and ResourceLoader.exists("res://venues/%s.tscn" % training_id(vid))
		hall_button.text = "Shift+V hall: " + ("training" if vid.ends_with(TRAINING) else "showtime")
		hall_button.tooltip_text = "Now the %s hall; Shift+V for its %s one" % [
			"training" if vid.ends_with(TRAINING) else "showtime", "showtime" if vid.ends_with(TRAINING) else "training"]


## The venue the ground was built as ("" the bare dohyo or none).
func _venue_shown() -> String:
	return str(ground_key[2]) if ground_key.size() > 2 else ""


func _venue_label(vid: String) -> String:
	return "bare dohyo" if vid == "" or vid == "none" else vid.trim_suffix(TRAINING).replace("_", " ")


## The mound's material (dohyo.gd's, or a venue's Dohyo child's), null off the dohyo.
func _mound_material() -> ShaderMaterial:
	var d: Node = ground
	if d and not ("mound_material" in d):
		d = d.get_node_or_null("Dohyo")
	return d.get("mound_material") if d else null


## The venue a replay is shown in: --venue's, else its meta's "venue", else for a
## training episode (top-level "training"; older replays: any props) wrestler A's
## stable's training hall (none for a made-up wrestler: the bare dohyo); then the
## hall toggle's hall of it (venue_hall), if that scene exists ("" for none: the
## bare dohyo).
func venue_of(data: Dictionary) -> String:
	var vid := venue if venue != "" else str(data.get("meta", {}).get("venue", ""))
	if vid == "":
		vid = _training_hall(data)
	if vid == "none" or vid == "":
		return ""
	if venue_hall == "training" and ResourceLoader.exists("res://venues/%s.tscn" % training_id(vid)):
		vid = training_id(vid)
	elif venue_hall == "showtime":
		vid = vid.trim_suffix(TRAINING)
	if not ResourceLoader.exists("res://venues/%s.tscn" % vid):
		push_warning("no venue %s" % vid)
		return ""
	return vid


## A training episode's hall: wrestler A's stable's training hall ("" for a bout, or
## when A is made up, "random", or the stable has none).
static func _training_hall(data: Dictionary) -> String:
	var training: bool = data.get("training", not data.get("props", []).is_empty())
	var faces: Array = data.get("faces", [])
	if not training or faces.is_empty():
		return ""
	var stable := str(Roster.load_entry("wrestlers", str(faces[0].get("name", ""))).get("stable", ""))
	if stable == "" or not ResourceLoader.exists("res://venues/%s.tscn" % training_id(stable)):
		return ""
	return training_id(stable)


## The ground's own light (a venue's environment and key light) or the default.
func _light_world() -> void:
	var own: bool = ground != null and ground.has_method("environment")
	if world_env:
		world_env.environment = ground.environment() if own else Style.environment()
	if sun_node:
		sun_node.visible = not own
	if own and (world_env or not embedded):
		ground.key_light()


func _v3(a: Array) -> Vector3:
	return Vector3(a[0], a[1], a[2])


func _q(a: Array) -> Quaternion:
	return Quaternion(a[0], a[1], a[2], a[3])


## False if the file couldn't be read or parsed (nothing changes then).
## Embedded hosts: load (or reload) the replay at `path`; true if it parsed.
func load_replay(path: String) -> bool:
	return _load(path)


## Build from a replay dict in memory; `stream`: posed by stream_pose from then on.
func load_replay_data(data: Dictionary, stream := false) -> bool:
	streaming = stream
	return _build(data, "")


## Every body at one frame ({"p", "q"}, the replay's frame format) and the faces
## and breathing at `t` s (streaming).
func stream_pose(f: Dictionary, t: float) -> void:
	var ps: Array = f["p"]
	var qs: Array = f["q"]
	for k in mini(bodies.size(), ps.size()):
		bodies[k].transform = Transform3D(Basis(_q(qs[k])), _v3(ps[k]))
	var tt := fmod(maxf(t, 0.0), STREAM_SPAN)
	for face in faces:
		face.update(tt)
	for breath in breaths:
		breath.update(tt)
	for sk in skins:            # (a stream logs no hits or holds: just the jiggle)
		sk.record(t)
		sk.update(t)


func _load(path: String) -> bool:
	var json := JSON.new()      # not JSON.parse_string: a live file caught mid-swap shouldn't log an error
	var text := FileAccess.get_file_as_string(path)
	if json.parse(text) != OK or not json.data is Dictionary \
			or not (json.data.has("frames") and json.data.has("dt")):   # (a spec or summary isn't a replay)
		if hud:
			hud.text = "Could not parse " + path
		else:
			push_warning("could not parse replay " + path)
		return false
	live_text = text if path == live_path else ""
	if save_button:
		save_button.visible = live_text != ""
		save_button.disabled = false
		save_button.text = "S save this replay"
	return _build(json.data, path)


func _build(data: Dictionary, path: String) -> bool:
	loaded_path = path
	# detach before freeing: a new body added while the old one of the same name
	# is still in the tree gets renamed (@Node3D@123), which lost follow its pelvises
	for c in get_children():
		if c is Node3D and c.has_meta("replay"):
			remove_child(c)
			c.queue_free()
	for c in cards:
		c.get_parent().remove_child(c)     # (detached too: the new ones take their names)
		c.queue_free()
	cards.clear()
	if train_panel:
		train_panel.get_parent().remove_child(train_panel)
		train_panel.queue_free()
		train_panel = null
	bodies.clear()
	pelvises.clear()
	faces.clear()
	breaths.clear()
	wounds.clear()
	bruise_views.clear()
	skins.clear()
	frames = data["frames"]
	dt = data["dt"]
	Style.recolor(data)
	replay = data
	_build_ground(data)

	for name in data["bodies"]:
		var n := Node3D.new()
		n.name = name
		n.set_meta("replay", true)
		add_child(n)
		bodies.append(n)
		if str(name).ends_with("pelvis"):
			pelvises.append(n)
	var breath_pivots := {}   # wrestler prefix -> [pivot, depth] for the parts that breathe
	var info := {}
	for f in data.get("faces", []):
		info[f["prefix"]] = f
	var kinds := {}           # wrestler prefix -> {geom kind: [MeshInstance3D, geom]}, for the hair
	for g in data["geoms"]:
		var gname: String = g["name"]
		var mi := Style.geom_mesh(g)
		mi.name = gname          # (the announcer's [arrow:] finds a_hand_r etc. by it)
		var part := gname.substr(gname.find("_") + 1)
		var pre := gname.substr(0, gname.find("_") + 1)
		if not kinds.has(pre):
			kinds[pre] = {}
		kinds[pre][part] = [mi, g]
		if Breath.DEPTH.has(part):
			# scaled about the geom's centre along the body's forward axis
			var pivot := Node3D.new()
			pivot.position = mi.position
			mi.position = Vector3.ZERO
			pivot.add_child(mi)
			bodies[int(g["body"])].add_child(pivot)
			var prefix := gname.substr(0, gname.find("_") + 1)
			BodyMarks.add(g, pivot, info.get(prefix, {}))
			if not breath_pivots.has(prefix):
				breath_pivots[prefix] = []
			breath_pivots[prefix].append([pivot, Breath.DEPTH[part]])
		else:
			bodies[int(g["body"])].add_child(mi)
	for pre in kinds:     # each wrestler's (or prop's) parts share one top-down gradient
		Look.figure((kinds[pre] as Dictionary).values().map(func(e): return e[0]))
	_build_faces(data, breath_pivots)
	if Style.ink_on and cam != null and not has_node("InkView") and InkView.view_for(get_tree(), get_viewport().find_world_3d()) == null:
		var iv := InkView.new()     # (it stays across replays: it picks up every inked part as it comes)
		iv.name = "InkView"
		add_child(iv)
		iv.setup(cam)
	if has_node("InkView"):
		get_node("InkView").pick_up()     # the parts' ink dups now, so skin.gd below finds them
	for pre in info:
		if kinds.has(pre):
			var hair := BodyHair.new()
			hair.set_meta("replay", true)
			add_child(hair)
			hair.setup(kinds[pre], BodyHair.style_of(str(info[pre].get("name", ""))))
			var wraps := Wraps.new()
			wraps.set_meta("replay", true)
			add_child(wraps)
			wraps.setup(kinds[pre], Wraps.areas_in_replay(data.get("meta", {}), str(info[pre].get("name", ""))))
	# bruises where the impacts landed, each showing from its impact on
	for ev in data.get("events", []):
		var pre: String = ev.get("prefix", "")
		if not kinds.has(pre):
			continue
		var wd := Wounds.new()
		wd.bruise_from_impacts(ev.get("impacts", []), data["bodies"], pre)
		wd.bruise_from_pushes(data.get("pushes", []), data["bodies"], pre)
		wounds[pre] = wd
		var view := Bruises.new()
		view.setup(kinds[pre], wd)
		bruise_views.append(view)
		# nosebleeds from blows to the face, run on the replay clock (replay_nosebleed.gd)
		var blows := ReplayNosebleed.blows_of(ev.get("impacts", []), bodies, data["bodies"], pre)
		if not blows.is_empty():
			var nose := ReplayNosebleed.new()
			nose.set_meta("replay", true)
			add_child(nose)
			nose.setup(kinds[pre], wd, blows)
			bruise_views.append(nose)
	# joints hurt in this bout flush red from the moment of injury (after the
	# bruises, which swap in their own copies of the materials)
	for pre in info:
		var hurt := Swelling.injuries_in_replay(data.get("meta", {}), str(info[pre].get("name", "")))
		if kinds.has(pre) and not hurt.is_empty():
			var sw := Swelling.new()
			sw.setup(kinds[pre], hurt)
			bruise_views.append(sw)     # (anything with update(play_time))
	# holding hands' outlines glow white, the firmer the hold the whiter (pulsing to
	# the held part's negative in morozashi)
	var stride: int = data.get("grip_fields", ["body", "force"]).size()
	var body_colours := {}
	for g in data["geoms"]:
		if not body_colours.has(int(g["body"])):
			var rgba: Array = g["rgba"]
			body_colours[int(g["body"])] = Color(rgba[0], rgba[1], rgba[2])
	for ev in data.get("events", []):
		var gp := str(ev.get("prefix", ""))
		if kinds.has(gp):
			var gf := GripGlow.new()
			gf.setup(kinds[gp], ev, stride, dt, data.get("motion_fields", []), body_colours)
			bruise_views.append(gf)
	# the skin's dents, ripples, grip pulls and jiggle (after the bruises: it
	# shares their per-mesh materials)
	var by_prefix := {}
	for pre in info:
		if not kinds.has(pre):
			continue
		var parts := {}
		for k in bodies.size():
			var bname := str(data["bodies"][k])
			if bname.begins_with(pre):
				parts[bname.trim_prefix(pre)] = bodies[k]
		var sk := SkinFx.new()
		sk.setup(kinds[pre], parts)
		by_prefix[pre] = sk
		skins.append(sk)
		bruise_views.append(sk)
	SkinFx.link(skins)          # bellies and chests squash where the other wrestler presses in
	if streaming:
		for sk in skins:
			sk.track_dt = dt
	else:
		SkinFx.from_replay(by_prefix, data)
	icons = null
	if not streaming:          # (the icons play logged events back; a stream has none)
		icons = EventIcons.new()
		icons.set_meta("replay", true)
		icons.visible = show_icons
		add_child(icons)
		icons.setup(data, bodies)
		if icons.reach:
			icons.reach.set_mode(reach_mode)
	# clay dust: the feet's slides and blows' pellets (worked out by the icons), the logged ground
	# thuds (events "thuds": stomps, hands and bodies slapping down) and the
	# bout-ending touch's win ring in the winner's colour, with that touch's own
	# thud (the loser's, same part, within WIN_THUD_DT) as its force, if logged
	dust = null
	var win: Dictionary = icons.win_touch if icons else {}
	var thuds: Array = []
	var win_thud = null
	for ev in data.get("events", []):
		for th in ev.get("thuds", []):
			thuds.append(th)
			if (not win.is_empty() and ev["prefix"] == win["prefix"] and th["part"] == win["part"]
					and absf(float(th["t"]) - float(win["t"])) <= WIN_THUD_DT
					and (win_thud == null or float(th["smack"]) > float(win_thud["smack"]))):
				win_thud = th
	var no_dust := dust_off or "--dust=0" in OS.get_cmdline_user_args()     # (for stills of what the dust would cover)
	if not no_dust and ((icons and not (icons.slides.is_empty() and icons.hits.is_empty())) or not thuds.is_empty() or not win.is_empty()):
		dust = Dust.new()
		dust.set_meta("replay", true)
		if ground and ground.has_method("key_light"):
			dust.sun_dir = ground.key_light().global_transform.basis.z
		else:
			var sun := Style.sun()       # (the one in the scene is the default too)
			dust.sun_dir = sun.transform.basis.z
			sun.free()
		add_child(dust)
		if icons:
			for sl in icons.slides:
				dust.slide(sl)
			for h in icons.hits:     # the blows' pellets, in the hit wrestler's colour
				dust.hit(h[0], h[1], h[2], h[3], h[4])
		for th in thuds:
			if th != win_thud:
				var a: Array = th["at"]
				dust.impact(float(th["t"]), Vector3(a[0], a[1], a[2]), float(th["smack"]))
		if not win.is_empty():
			if win_thud != null:
				var a: Array = win_thud["at"]
				dust.win(float(win_thud["t"]), Vector3(a[0], a[1], a[2]), win["colour"], float(win_thud["smack"]))
			else:
				dust.win(float(win["t"]), win["at"], win["colour"])
	# marks in the clay: this bout's dents and skids, over earlier bouts' (--clay-from)
	clay_wear = null
	var mound := _mound_material()
	ClayWear.clear(mound)
	if mound and not streaming and ClayWear.wanted():
		clay_wear = ClayWear.new()
		clay_wear.half = DohyoShape.value("clay_top_half")
		var bout := ClayWear.bout_marks(path, data, icons.slides if icons else null)
		clay_wear.apply(mound, bout, clay_wear.history(ClayWear.history_days(path, data.get("meta", {}))))
	shake.plan(thuds)
	if has_node("Sound") and not streaming:
		get_node("Sound").plan(data, icons, thuds, win, win_thud)
	if ground and ground.has_method("plan"):
		ground.plan(data, win, thuds)
	for part in bare_parts:
		part.plan(data, win, thuds)
	if "--empty" in OS.get_cmdline_user_args() and not embedded:
		for c in get_children():
			if c is Node3D and c.has_meta("replay"):
				c.visible = false
	play_time = 0.0
	paused = false
	if embedded:
		return true
	var meta: Dictionary = data.get("meta", {})
	live_meta = meta
	set_meta("title", "%s  ·  %s" % [path.get_file().get_basename(), str(meta.get("stage", "?")).to_upper()])
	set_meta("subtitle", "")
	if not cards_toggled:
		card_mode = "portrait" if (meta.has("east") or meta.has("west")) else "body"
	_build_cards(data)
	if imi_band:
		imi_band.setup(data)
	if gate_view:
		gate_view.setup(data, dt)
	if ending_chart:
		ending_ok = ending_chart.setup(data, maxf(frames.size() - 1, 0) * dt)
		ending_chart.visible = show_endings and ending_ok
		_fit_footer()
	train_panel = TrainPanel.new()
	train_panel.name = "training"
	ui.add_child(train_panel)
	if live_path != "":
		train_panel.pick_rungs = true
		train_panel.asked_stage = stage_req if stage_asked and stage_req != "" else null
		train_panel.rung_picked.connect(_ask_stage)
		train_panel.asked_body = body_req if body_asked else null
		train_panel.body_picked.connect(_ask_body)
	train_panel.setup(data)
	train_panel.visible = show_train
	return true


## A stat card per wrestler but props: wrestler A on the left and B on the
## right, or a lone wrestler (or one beside a prop) on the right.
func _build_cards(data: Dictionary) -> void:
	var info := {}
	for f in data.get("faces", []):
		info[f["prefix"]] = f
	var prefixes: Array = []
	for b in data["bodies"]:
		var n: String = b
		if n.ends_with("_pelvis") and not Style.is_prop(data, n.trim_suffix("pelvis")):
			prefixes.append(n.trim_suffix("pelvis"))     # (a prop gets no card)
	for i in prefixes.size():
		var on_left: bool = prefixes.size() > 1 and i == 0
		for body_only in [false, true]:
			var card := StatCard.new()
			# card_a / card_a_body (named: the announcer's [arrow:] finds them)
			card.name = "card_" + str(prefixes[i]).trim_suffix("_") + ("_body" if body_only else "")
			card.body_only = body_only
			card.set_meta("on_left", on_left)
			ui.add_child(card)
			card.setup(data, prefixes[i], info.get(prefixes[i], {}), on_left, wounds.get(prefixes[i]))
			card.anchor_left = 0.0 if on_left else 1.0
			card.anchor_right = card.anchor_left
			_place_card_x(card, StatCard.W)
			card.offset_top = 132.0
			cards.append(card)
	_show_cards()


const CARD_MARGIN := 28.0


func _place_card_x(card: Control, w: float) -> void:
	var on_left: bool = card.get_meta("on_left")
	card.offset_left = CARD_MARGIN if on_left else -w - CARD_MARGIN
	card.offset_right = card.offset_left + w


func _show_cards() -> void:
	for c in cards:
		c.visible = card_mode != "none" and c.body_only == (card_mode == "body")
		if not c.body_only:
			c.set_verbose(card_mode == "verbose")
	if ui and progress:
		_lift_cards()


## A face on every wrestler's head, and their breathing. Replays from before
## faces were recorded get a resting default face and a fresh breathing rate.
func _build_faces(data: Dictionary, breath_pivots: Dictionary) -> void:
	var info := {}
	for f in data.get("faces", []):
		info[f["prefix"]] = f
	var duration: float = STREAM_SPAN if streaming else (frames.size() - 1) * dt
	for g in data["geoms"]:
		var gname: String = g["name"]
		if not gname.ends_with("head") or g["type"] != "sphere":
			continue
		var face := Face.new()
		face.name = "Face"
		face.setup(info.get(gname.trim_suffix("head"), {}), dt, duration, _v3(g["pos"]), g["size"][0])
		face.tint(Color(g["rgba"][0], g["rgba"][1], g["rgba"][2]))
		face.knock_t = Face.knocks(data, gname.trim_suffix("head"))
		bodies[int(g["body"])].add_child(face)
		face.set_meta("prefix", gname.trim_suffix("head"))
		faces.append(face)
	if Face.Uk.on:
		_drawn_face_links(data)
	for prefix in breath_pivots:
		var breath := Breath.new()
		breath.setup(info.get(prefix, {}), dt, int(STREAM_SPAN / dt) if streaming else frames.size(),
			breath_pivots[prefix])
		breaths.append(breath)


## The drawn faces (`--faces=ukiyoe`): each face's pupils look at the nearest other head, and its brows know how
## the bout ended for it (the result's winner, as event_icons.gd _winner reads it).
func _drawn_face_links(data: Dictionary) -> void:
	for face in faces:
		var best: Node3D = null
		var bd := INF
		for other in faces:
			if other == face:
				continue
			var d: float = face.get_parent().position.distance_to(other.get_parent().position)
			if d < bd:
				bd = d
				best = other
		face.look_target = best
	var result = data.get("result")
	var prefixes: Array = []
	for f in data.get("faces", []):
		prefixes.append(str(f["prefix"]))
	if not result is Dictionary or prefixes.size() < 2 or result.get("truncated", false):
		return
	var meta: Dictionary = data.get("meta", {})
	var w := ""
	if meta.get("winner") is float and int(meta["winner"]) < prefixes.size():
		w = prefixes[int(meta["winner"])]
	elif result.get("win") != result.get("loss"):
		w = prefixes[0] if result.get("win") else prefixes[1]
	if w == "":
		return
	for face in faces:
		var pre := str(face.get_meta("prefix", ""))
		if pre in prefixes:
			face.outcome = 1 if pre == w else -1
			face.outcome_t = float(result.get("t", 0.0))


func _load_live() -> void:
	if not _load(live_path):
		return                  # caught mid-swap (Windows): try again at the next poll
	live_mtime = FileAccess.get_modified_time(live_path)
	# the body shown (live.py draws one from the rung's body randomization, if any)
	var body: Dictionary = live_meta.get("body", {})
	var who := ""
	if body.has("height_cm"):
		who = "%dcm %dkg" % [int(round(float(body["height_cm"]))), int(round(float(body["weight_kg"])))]
		var difficulty = body.get("difficulty", body.get("level"))   # "level" in older replays
		if difficulty != null:
			who += ", %d%% of range" % int(round(100.0 * float(difficulty)))
		else:
			who += ", own body"
		for t in body.get("traits", []):      # "strength_arms x1.15" -> "strength arms ×1.15"
			who += ", " + str(t).replace("_", " ").replace(" x", " ×")
		who += "."
	set_meta("subtitle", who)
	# "Live: Walk Perturbed - best run. Saved 8:22pm. Showcase #8 (time limit)."
	var stage := str(live_meta.get("stage", "?")).replace("_", " ").capitalize()
	var model := str(live_meta.get("model", "")).replace("\\", "/").get_file().get_basename()
	var head := "Live: %s" % stage
	var own := str(live_meta.get("own_stage", live_meta.get("stage", "")))
	if own != str(live_meta.get("stage", "")):      # a past rung, played by the followed run's policy
		head += " (past rung, %s's policy)" % own.replace("_", " ").capitalize()
	if model != "":
		head += " - %s run" % model.replace("_", " ")
	head += ". Saved %s. Showcase #%d" % [_clock_12h(str(live_meta.get("policy_saved", "?"))),
		int(live_meta.get("episode", 0))]
	var result := str(live_meta.get("result", ""))
	if live_meta.has("success") and result != "":
		result += ", passed" if bool(live_meta["success"]) else ", failed"
	head += (" (%s)." % result) if result != "" else "."
	set_meta("title", head)
	var meta_stage := str(live_meta.get("stage_req", ""))
	if meta_stage == own:      # a request naming the run's own stage (left in live_goal.json) is no past rung
		meta_stage = ""
	if not stage_asked:
		stage_req = meta_stage
	elif meta_stage == stage_req:
		stage_asked = false
	if goal_asked and not stage_asked and str(live_meta.get("goal", "")) == goal_pending:
		goal_asked = false
	var meta_fails: bool = live_meta.get("fails_only") is Dictionary
	if not fails_asked:
		fails_only = meta_fails          # e.g. a viewer opened while live.py is in the mode
	elif meta_fails == fails_only:
		fails_asked = false
	var meta_body := str(live_meta.get("body_req", ""))
	if not body_asked:
		body_req = meta_body
	elif meta_body == body_req:
		body_asked = false
	var meta_helped := str(live_meta.get("helped_req", ""))
	if not helped_asked:
		helped_req = meta_helped
	elif meta_helped == helped_req:
		helped_asked = false
	var meta_diff := str(live_meta.get("difficulty_req", ""))
	if not diff_asked:
		diff_req = meta_diff
	elif meta_diff == diff_req:
		diff_asked = false
	_update_goal_hint()


## How wide `label` would be showing `sample` with every digit its widest digit,
## so a cell sized by it never has to grow as the numbers in it change.
func _widest(label: Label, sample: String) -> float:
	var font: Font = label.get_theme_font("font")
	var size: int = label.get_theme_font_size("font_size")
	var wide := "0"
	for d in "0123456789":
		if font.get_string_size(d, HORIZONTAL_ALIGNMENT_LEFT, -1, size).x > 				font.get_string_size(wide, HORIZONTAL_ALIGNMENT_LEFT, -1, size).x:
			wide = d
	var widened := ""
	for c in sample:
		widened += wide if c.is_valid_int() else c
	return ceilf(font.get_string_size(widened, HORIZONTAL_ALIGNMENT_LEFT, -1, size).x)


func _show_cell(cell: Label, on: bool) -> void:
	cell.visible = on
	(cell.get_meta("dot") as Label).visible = on


## "20:22:14" -> "8:22pm" (anything else comes back as is).
func _clock_12h(hms: String) -> String:
	var parts := hms.split(":")
	if parts.size() < 2 or not parts[0].is_valid_int():
		return hms
	var h := int(parts[0])
	return "%d:%s%s" % [(h + 11) % 12 + 1, parts[1], "pm" if h >= 12 else "am"]


## The live goals row: a button per goal the live replay's stage offers (from its meta, so
## nothing here knows the ladder; 0 the random mix), then L fails only, the past rung shown
## (click: back to the climb) and K help. The one showing is filled; whatever was asked for
## and is still being recorded spins a throbber.
func _update_goal_hint() -> void:
	if goal_row == null:
		return
	var goals: Array = live_meta.get("goals", [])
	var on := live_path != "" and not live_meta.is_empty()
	for c in goal_row.get_children():
		goal_row.remove_child(c)
		c.queue_free()
	goal_row.visible = on
	if not on:
		_fit_footer()
		return
	var shown := str(live_meta.get("goal_shown", ""))
	# a goal's own throbber only when the goal itself is what was asked (L, K and a rung ask set it too)
	var goal_wait := goal_asked and not (fails_asked or helped_asked or stage_asked or body_asked or diff_asked)
	if goals.size() > 1:
		for i in goals.size():
			var id := str(goals[i][0])
			var waiting := goal_wait and id == goal_pending
			_goal_chip("%d %s" % [i + 1, str(goals[i][1])], "Show this goal's episodes (key %d)" % (i + 1),
				id == shown and not (goal_wait and not waiting), waiting, _ask_goal.bind(i + 1), _goal_progress(id))
		var mix_wait := goal_wait and goal_pending == ""
		_goal_chip("0 random", "Show the stage's own mix of goals (key 0)",
			str(live_meta.get("goal", "")) == "" and not goal_wait, mix_wait, _ask_goal.bind(0), _goal_progress(""))
	_goal_chip(_fails_hint(), "Failed episodes only, or back to all (key L)", fails_only, fails_asked,
		_toggle_fails_only)
	if stage_asked:
		_goal_chip("rung: %s" % ("back to the climb" if stage_req == "" else stage_req.replace("_", " ")),
			"Waiting for this rung's first episode", stage_req != "", true, _ask_stage.bind(stage_req))
	elif stage_req != "":
		_goal_chip("past rung: %s  ✕" % stage_req.replace("_", " "),
			"Showing a past rung with the current policy. Click (or the climbing rung in the ladder card): back to the climb",
			true, false, _ask_stage.bind(""))
	if body_req != "":
		_goal_chip("body: %s  ✕" % body_req.replace("_", " "),
			"Wrestler A's body drawn only where %s is the nearest test body. Click (or A in the gate block): all bodies" % \
			body_req.replace("_", " "), not body_asked, body_asked, _ask_body.bind(""))
	elif body_asked:
		_goal_chip("body: all", "Waiting for an episode on any body", false, true, _ask_body.bind(""))
	if live_meta.get("helped") != null or helped_asked:
		_goal_chip(_helped_hint(), "A drill's arm help: forced on, forced off, as drawn (key K)",
			helped_req != "", helped_asked, _cycle_helped)
	if live_meta.get("dials") is Dictionary and not (live_meta["dials"] as Dictionary).is_empty() or diff_asked:
		_goal_chip(_diff_hint(), _diff_tip(), diff_req != "", diff_asked, _cycle_diff)
	if train_panel and train_panel.has_method("show_asked"):
		train_panel.show_asked(stage_req if stage_asked else null)
		train_panel.show_body_asked(body_req if body_asked else null)
	_fit_footer()


func _goal_chip(text: String, tip: String, active: bool, pending: bool, act: Callable, prog := []) -> void:
	var chip := FooterChip.new(text, tip)
	chip.set_state(active, pending)
	if not prog.is_empty():
		chip.set_progress(prog[0], prog[1])
		chip.tooltip_text += "\n\n" + prog[2]
	chip.pressed.connect(act)
	goal_row.add_child(chip)


const GOAL_PASS := Color("9fe0c4")     # Style.MINT: every gate row passes
const GOAL_NEAR := Color("ffe08a")     # Style.BUTTER: just short of the gate
const GOAL_FAR := Color("ff8a6b")      # Style.CORAL: nothing passed


## A goal chip's progress bar, [fill 0..1, colour, tooltip line] ([] for none): the episode type's
## own difficulty now (sumo/difficulty.py TypedAdapter; "" the rung's), full from 100% on;
## green when its tests pass every gate row (the type held to the gate's bar, as the train panel's
## typed gate block; "" the gate itself), else coral to butter by its weakest body's passed share
## over the gate. Only on the run's own stage (a past rung's dials and tests aren't in the meta).
func _goal_progress(t: String) -> Array:
	var tr: Dictionary = live_meta.get("training", {})
	if tr.is_empty() or str(tr.get("stage", "")) != str(live_meta.get("stage", "")):
		return []
	var diff: Dictionary = tr.get("difficulty", {})
	var stairs: Array = diff.get("difficulty", []) if t == "" else (diff.get("by_type", {}) as Dictionary).get(t, [])
	if stairs.is_empty():
		return []
	var d := float(stairs[-1][1])
	var line := "difficulty %d%%" % roundi(100.0 * d)
	var evals: Array = tr.get("evals", [])
	var gate = tr.get("gate")
	var ev: Dictionary = {} if evals.is_empty() else (evals[-1] if t == "" else TrainPanel._typed_eval(evals[-1], t))
	if ev.is_empty() or not gate is float or float(gate) <= 0.0:
		return [d, Style.GRAY_3, line + ", no gate score for it yet"]
	var conds := TrainPanel._gate_conds(tr)
	var worst := TrainPanel._worst_success(ev)
	line += ", passed %.2f of its tests (gate %.2f" % [float(ev.get("success", 0.0)), float(gate)]
	if not (ev.get("bodies", {}) as Dictionary).is_empty():
		line += ", weakest body %.2f" % worst
	line += ")"
	if TrainPanel._gate_ok(ev, gate, conds):
		return [d, GOAL_PASS, line + ": passes every gate row"]
	var k := clampf(worst / float(gate), 0.0, 1.0)
	return [d, GOAL_FAR.lerp(GOAL_NEAR, k), line + ": short of the gate"]


## "L fails only", "L fails only: 12 passes skipped", "L all episodes" (asked, on its way).
func _fails_hint() -> String:
	if fails_asked:
		return "L fails only" if fails_only else "L all episodes"
	var info = live_meta.get("fails_only")
	if not fails_only or not info is Dictionary:
		return "L fails only"
	var n := int(info.get("skipped", 0))
	var note := "%d pass%s skipped" % [n, "" if n == 1 else "es"]
	if info.get("found") == false:
		note = "no failure in %d, showing a pass" % (n + 1)
	return "L fails only: %s" % note


## "K help: on", "K help: as drawn (off)".
func _helped_hint() -> String:
	var name := "as drawn" if helped_req == "" else helped_req
	if helped_req == "" and not helped_asked:
		name += " (%s)" % ("on" if live_meta.get("helped") else "off")
	return "K help: %s" % name


## "D difficulty: as drawn", "D difficulty: 100%".
func _diff_hint() -> String:
	return "D difficulty: %s" % {"": "as drawn", "1": "100%", "0": "0%"}.get(diff_req, diff_req)


## The chip's tooltip: what D does, and the dials the episode on screen ran at (from its meta).
func _diff_tip() -> String:
	var tip := "Every episode type at the stage's dials at 100% (as the gate plays them), at 0%, or as drawn (key D)"
	var dials = live_meta.get("dials")
	if dials is Dictionary and not dials.is_empty():
		tip += "\n\nThis episode ran at:"
		var keys: Array = dials.keys()
		keys.sort()
		for k in keys:
			tip += "\n  %s  %s" % [k, String.num(float(dials[k]), 3)]
	return tip


## Number key n: ask live.py for goal n (0: the stage's random mix).
func _ask_goal(n: int) -> void:
	var goals: Array = live_meta.get("goals", [])
	if live_path == "" or goals.size() < 2 or n > goals.size():
		return
	goal_pending = "" if n == 0 else str(goals[n - 1][0])
	goal_asked = true
	_write_goal_request()


## L: ask live.py for failed episodes only (of the goal showing or asked for), or back to all.
func _toggle_fails_only() -> void:
	if live_path == "" or live_meta.is_empty():
		return
	fails_only = not fails_only
	fails_asked = true
	if not goal_asked:
		goal_pending = str(live_meta.get("goal", ""))
	goal_asked = true                 # so the next replay cuts in at once
	_write_goal_request()


## K: cycle a drill's arm help, forced on -> forced off -> as drawn (the dial's share).
func _cycle_helped() -> void:
	if live_path == "" or live_meta.is_empty() or live_meta.get("helped") == null:
		return
	helped_req = {"": "on", "on": "off", "off": ""}[helped_req]
	helped_asked = true
	if not goal_asked:
		goal_pending = str(live_meta.get("goal", ""))
	goal_asked = true                 # so the next replay cuts in at once
	_write_goal_request()


## D: cycle the dials, as drawn -> 100% -> 0% -> as drawn.
func _cycle_diff() -> void:
	if live_path == "" or live_meta.is_empty() or not live_meta.get("dials") is Dictionary:
		return
	diff_req = {"": "1", "1": "0", "0": ""}[diff_req]
	diff_asked = true
	if not goal_asked:
		goal_pending = str(live_meta.get("goal", ""))
	goal_asked = true                 # so the next replay cuts in at once
	_write_goal_request()


## A rung clicked in the ladder card: ask live.py for that stage's episodes with the same
## policy ("" = the rung being climbed). The goal goes back to the new stage's random mix.
func _ask_stage(stage: String) -> void:
	if live_path == "" or live_meta.is_empty() or (stage == stage_req and not stage_asked):
		return
	stage_req = stage
	stage_asked = true
	goal_pending = ""
	goal_asked = true                 # so the next replay cuts in at once
	_write_goal_request()


## A test body clicked in the gate block: ask live.py to draw wrestler A's body only in that
## body's region ("" = all bodies).
func _ask_body(body: String) -> void:
	if live_path == "" or live_meta.is_empty() or (body == body_req and not body_asked):
		return
	body_req = body
	body_asked = true
	if not goal_asked:
		goal_pending = str(live_meta.get("goal", ""))
	goal_asked = true                 # so the next replay cuts in at once
	_write_goal_request()


## live_goal.json: what live.py should record next ({"goal", "fails_only", "helped", "stage", "body", "difficulty"}).
func _write_goal_request() -> void:
	var f := FileAccess.open(live_path.get_base_dir().path_join("live_goal.json"), FileAccess.WRITE)
	if f:
		f.store_string(JSON.stringify({"goal": goal_pending, "fails_only": fails_only, "helped": helped_req,
			"stage": stage_req, "body": body_req, "difficulty": diff_req}))
		f.close()
	_update_goal_hint()


## S / the Save button: write the live replay on screen (as loaded, not
## whatever live.py has put in live.json since) to
## ../replays/saved_<stage>_<goal>_<pass|fail>_<YYYYMMDD_HHMMSS>.json,
## its absolute path copied to the clipboard.
func _save_live() -> void:
	if live_text == "" or save_button.disabled:
		return
	var name := "saved_" + str(live_meta.get("stage", "live"))
	var goal := str(live_meta.get("goal_shown", ""))
	if goal != "":
		name += "_" + goal
	if live_meta.has("success"):
		name += "_pass" if bool(live_meta["success"]) else "_fail"
	var d := Time.get_datetime_dict_from_system()
	name += "_%04d%02d%02d_%02d%02d%02d" % [d.year, d.month, d.day, d.hour, d.minute, d.second]
	name = name.validate_filename().replace(" ", "_")
	var path := live_path.get_base_dir().path_join(name + ".json")
	var f := FileAccess.open(path, FileAccess.WRITE)
	if f == null:
		save_button.text = "Could not write %s" % path.get_file()
		return
	f.store_string(live_text)
	f.close()
	save_button.text = "Saved replays/%s" % path.get_file()
	save_button.disabled = true      # until the next replay loads
	replay_files = _find_replays()
	var abs_path := ProjectSettings.globalize_path(path).simplify_path()
	if OS.get_name() == "Windows":
		abs_path = abs_path.replace("/", "\\")
	DisplayServer.clipboard_set(abs_path)    # as snip.gd does its folder
	print("saved live replay: ", abs_path)


## live_status.json "stalled" entries for `run` (its trainer silent) or for the ladder climbing it, as tooltip
## lines ("" for none): what went quiet, in what phase, how long ago.
func _stalled_for(run: String) -> String:
	var lines := PackedStringArray()
	var now := Time.get_unix_time_from_system()
	for e in live_stalled:
		if not (e is Dictionary):
			continue
		var r := str(e.get("run", ""))
		var ladder := str(e.get("phase", "")) == "ladder"
		if r != run and not (ladder and ladder_run != null and str(ladder_run) == run):
			continue
		var mins := (now - float(e.get("since", now))) / 60.0
		lines.append("%s: no progress for %d min (last: %s)" % ["the ladder" if ladder else r, roundi(mins),
			str(e.get("phase", "?"))])
	return "\n".join(lines)


## The header icon for an A/B (live_status.json "ab_arms" with its arms training): the shown run one of its
## arms, or the ladder run it paused. Sets hud_icon and returns true then; false leaves the icon to the rest.
func _ab_icon(shown_run: String) -> bool:
	var training := PackedStringArray()
	for r in ab_arms:
		if r in training_runs:
			training.append(str(r))
	if training.is_empty():
		return false
	var info: Dictionary = ab_arms[training[0]]
	var arms := PackedStringArray()
	for r in training:
		var a: Dictionary = ab_arms[r]
		arms.append(str(a.get("arm", "?")) + (" (control)" if a.get("control", false) else ""))
	var head := "A/B %s (%s): arms %s" % [str(info.get("ab", "?")), str(info.get("phase", "?")), ", ".join(arms)]
	if ab_arms.has(shown_run) and shown_run in training_runs:
		var me: Dictionary = ab_arms[shown_run]
		hud_icon.ab_side = -1 if me.get("control", false) else 1
		hud_icon.detail = "%s\nshowing arm %s" % [head, str(me.get("arm", "?"))]
	elif shown_run == str(info.get("run", "")):
		hud_icon.ab_side = 0
		hud_icon.detail = "%s\nthe ladder (%s) is paused for it" % [head, shown_run]
	else:
		return false
	hud_icon.state = hud_icon.LIVE_AB
	return true


## live_status.json (written by live.py) -> ladder_run, training_runs, re-read when it changes.
## No file: no live.py running, so nothing says a ladder is.
func _read_live_status() -> void:
	var path := live_path.get_base_dir().path_join("live_status.json")
	var mtime := FileAccess.get_modified_time(path) if FileAccess.file_exists(path) else 0
	if mtime == status_mtime:
		return
	status_mtime = mtime
	ladder_run = null
	training_runs = []
	live_jobs = []
	live_stalled = []
	ab_arms = {}
	if mtime == 0:
		return
	var json := JSON.new()
	var f := FileAccess.open(path, FileAccess.READ)
	if f and json.parse(f.get_as_text()) == OK and json.data is Dictionary:
		ladder_run = json.data.get("ladder_run")
		var tr = json.data.get("training_runs", [])
		training_runs = tr if tr is Array else []
		var jb = json.data.get("jobs", [])
		live_jobs = jb if jb is Array else []
		var st = json.data.get("stalled", [])
		live_stalled = st if st is Array else []
		var ab = json.data.get("ab_arms", {})
		ab_arms = ab if ab is Dictionary else {}
	else:
		status_mtime = -1          # caught mid-swap: read it again next poll


## Live mode's light footprint beside training: the frame rate capped (`live_fps`: focused,
## not; 5 minimized), and a heartbeat in live_watch.json beside live.json saying whether the
## window can be seen, which live.py reads: it records episodes only while one is watched
## (minimized or closed: it idles, so neither renders nor simulates). Every 0.5 s poll.
func _pace_live(delta: float) -> void:
	if not shot.is_empty():
		return
	var win := get_window()
	var minimized := win.mode == Window.MODE_MINIMIZED
	var focused := win.has_focus()
	Engine.max_fps = 5 if minimized else (live_fps.x if focused else live_fps.y)
	var state := "hidden" if minimized else ("focused" if focused else "visible")
	live_watch_beat -= delta
	if state != live_watch_seen or live_watch_beat <= 0.0:
		_write_live_watch(not minimized, state)


## live_watch.json: {"t": unix time, "visible", "state", "pid"}; live.py counts it as a
## viewer watching while "visible" and t is under 10 s old.
func _write_live_watch(visible: bool, state: String) -> void:
	live_watch_seen = state
	live_watch_beat = 2.0
	var f := FileAccess.open(live_path.get_base_dir().path_join("live_watch.json"), FileAccess.WRITE)
	if f:
		f.store_string(JSON.stringify({"t": Time.get_unix_time_from_system(), "visible": visible,
			"state": state, "pid": OS.get_process_id()}))


func _exit_tree() -> void:
	if live_path != "" and shot.is_empty() and not embedded:
		_write_live_watch(false, "closed")     # live.py idles at once, not 10 s later


## Live mode: once the current replay (plus its end hold) has played, load the
## file again if it changed, else loop the one we have.
func _update_live(delta: float) -> void:
	live_poll -= delta
	if live_poll > 0.0:
		return
	_pace_live(0.5 - live_poll)
	live_poll = 0.5
	_read_live_status()
	if not FileAccess.file_exists(live_path):
		return
	var changed := FileAccess.get_modified_time(live_path) != live_mtime
	if frames.is_empty():
		if changed:
			_load_live()
		return
	if changed and goal_asked:    # a replay of a new goal cuts in at once
		_load_live()
		return
	var total := (frames.size() - 1) * dt
	if play_time >= total + END_HOLD and not paused:
		if changed:
			_load_live()
		else:
			play_time = 0.0


func _process(delta: float) -> void:
	if embedded:
		if not frames.is_empty() and not streaming:
			play_time = clamp(play_time, 0.0, (frames.size() - 1) * dt + END_HOLD)
			_pose_bodies()
		return
	if live_path != "":
		_update_live(delta)
	if frames.is_empty():
		_update_camera()
		return
	if not paused:
		play_time += delta * speed
	var total := (frames.size() - 1) * dt
	# run on past the last frame for a moment, so end-of-bout icons play out
	play_time = clamp(play_time, 0.0, total + END_HOLD)
	_pose_bodies()
	for c in cards:
		if c.visible:
			c.update(minf(play_time, total))
	if train_panel and train_panel.visible:
		train_panel.place_above(_footer_top() - 12.0)
		train_panel.update(minf(play_time, total))
	_lift_cards()
	if follow and pelvises.size() > 0:
		# midway between the wrestlers' pelvises
		var tgt := follow_point()
		# aim lower with the training panel up, so the wrestlers sit above its charts
		var aim_y := 0.45 if (train_panel and train_panel.visible) else 0.9
		cam_target = cam_target.lerp(Vector3(tgt.x, aim_y, tgt.z), 0.1)
	_update_camera()
	_nudge_portraits()
	shake.apply(cam, play_time, cam.global_position.distance_to(cam_target))
	if pinned_cam != null:
		cam.h_offset = pinned_offset.x     # the snip's shake, as it was
		cam.v_offset = pinned_offset.y
	hud_title.text = get_meta("title", "")
	# the replay's run: runs/[_live/]<run>/best.zip
	var shown_run := str(live_meta.get("model", "")).replace("\\", "/").get_base_dir().get_file()
	var hung := _stalled_for(shown_run)
	if live_path == "":
		hud_icon.state = hud_icon.REPLAY
	elif hung != "":               # alive but no progress (a hung chunk: the ladder kills it at 20 min)
		hud_icon.state = hud_icon.LIVE_HUNG
		hud_icon.detail = hung
	elif _ab_icon(shown_run):      # an A/B's arm training, or the ladder run it paused (status_icon.gd LIVE_AB)
		pass
	elif shown_run in training_runs:
		hud_icon.state = hud_icon.LIVE_TRAINING
	elif live_jobs.size() > 0:     # not training, but evals are running (an A/B's, the gate's between chunks, a probe)
		hud_icon.state = hud_icon.LIVE_BUSY
		var lines := PackedStringArray()
		for j in live_jobs:
			if j is Dictionary:
				lines.append("%s (since %s)" % [str(j.get("what", "?")), str(j.get("since", "?"))])
		hud_icon.detail = "\n".join(lines)
	elif ladder_run != null and str(ladder_run) == shown_run:
		hud_icon.state = hud_icon.LIVE_TRAINING
	else:
		hud_icon.state = hud_icon.LIVE_IDLE
	if snip.has("status"):
		hud_icon.state = int(snip["status"])     # as the snip's window had it (its copy's folder has no live_status.json)
	# the header pill's paper tinted by it: near-white green training, near-white red idle
	var pill_bg: Color = {hud_icon.LIVE_TRAINING: Style.PAPER.lerp(Style.MINT, 0.3),
		hud_icon.LIVE_BUSY: Style.PAPER.lerp(Style.BUTTER, 0.3),
		hud_icon.LIVE_AB: Style.PAPER.lerp(Style.LILAC, 0.35),
		hud_icon.LIVE_IDLE: Style.PAPER.lerp(Style.CORAL, 0.16),
		hud_icon.LIVE_HUNG: Style.PAPER.lerp(Style.CORAL, 0.4)}.get(hud_icon.state, Style.PAPER)
	(hud_pill.get_theme_stylebox("panel") as StyleBoxFlat).bg_color = pill_bg
	hud.text ="%.2f / %.2f s" % [minf(play_time, total), total]
	hud.custom_minimum_size.x = _widest(hud, "%.2f / %.2f s" % [total, total])
	hud_speed.text = "×%.2f" % speed
	hud_speed.custom_minimum_size.x = _widest(hud_speed, "×%.2f" % speed)
	hud_detail.text = str(get_meta("subtitle", ""))
	_show_cell(hud_speed, true)
	_show_cell(hud_detail, hud_detail.text != "")
	_show_cell(hud_paused, paused)
	progress.value = 100.0 * minf(play_time / maxf(total, 0.001), 1.0)
	if imi_band and imi_band.visible:
		imi_band.show_frame(roundi(minf(play_time, total) / dt))
	if gate_view and gate_view.visible:
		gate_view.show_frame(roundi(minf(play_time, total) / dt))
	if ending_chart and ending_chart.visible:
		ending_chart.show_time(play_time)
	if shot.has("path"):
		_take_shot(delta)


## Midway between the wrestlers' pelvises (the origin with none), leaving out one parked
## past PARKED from the ring's centre (a rig's "B away" at 30 m, which left the camera
## on empty ground halfway) unless they all are.
func follow_point() -> Vector3:
	var tgt := Vector3.ZERO
	var n := 0
	for b in pelvises:
		if Vector2(b.position.x, b.position.z).length() <= PARKED:
			tgt += b.position
			n += 1
	if n == 0:
		for b in pelvises:
			tgt += b.position
		n = pelvises.size()
	return tgt / maxf(n, 1)


## Every body, face, breath, bruise and icon at `play_time`.
func _pose_bodies() -> void:
	var total := (frames.size() - 1) * dt
	var f := minf(play_time, total) / dt
	var i0 := int(floor(f))
	var i1 := mini(i0 + 1, frames.size() - 1)
	var a: float = f - i0
	var fa: Dictionary = frames[i0]
	var fb: Dictionary = frames[i1]
	for k in bodies.size():
		var p := _v3(fa["p"][k]).lerp(_v3(fb["p"][k]), a)
		var q := _q(fa["q"][k]).slerp(_q(fb["q"][k]), a)
		bodies[k].transform = Transform3D(Basis(q), p)
	for face in faces:
		face.update(play_time)
	for breath in breaths:
		breath.update(play_time)
	for view in bruise_views:
		view.update(play_time)
	if icons:
		icons.update(play_time)
	if dust:
		dust.update(play_time)
	if clay_wear:
		clay_wear.update(play_time)
	if ground and ground.has_method("update"):
		ground.update(play_time)
	for part in bare_parts:
		part.update(play_time)


## For --shot: work out the stills (shot_plan.gd), then for each jump to its
## time, place the camera for its view, let things settle and save it; then the
## contact sheet if asked, and quit. The first still waits longer (shaders,
## and the portraits and any `--hover` tooltip without --clean).
func _take_shot(delta: float) -> void:
	if not shot.has("queue"):
		var ev := ShotPlan.events(replay, icons.win_touch if icons else {})
		var names := ev.keys()
		names.sort_custom(func(x, y): return float(ev[x]) < float(ev[y]))
		print("moments: ", "  ".join(names.map(func(k): return "%s %.2f" % [k, float(ev[k])])))
		if shot.has("events_only"):
			get_tree().quit()
			return
		var queue: Array = []
		var views: Array = shot.get("views", [""])
		for v in views:
			if v != "" and not v in ShotPlan.VIEWS:
				push_error("unknown --view %s (%s)" % [v, ", ".join(ShotPlan.VIEWS)])
		for tl in ShotPlan.times(str(shot.get("spec", "0")), ev):
			if float(tl[1]) < 0.0:
				print("skipped: ", tl[0])
				continue
			for v in views:
				queue.append({"label": tl[0], "t": tl[1], "view": v})
		shot["queue"] = queue
		shot["many"] = queue.size() > 1
		shot["done"] = []
		shot["cols"] = views.size()
		if shot.has("hover"):
			var e := InputEventMouseMotion.new()
			e.position = shot["hover"]
			e.global_position = shot["hover"]
			get_viewport().warp_mouse(shot["hover"])
			get_viewport().push_input(e)
		if queue.is_empty():
			get_tree().quit()
		return
	var queue: Array = shot["queue"]
	if not shot.has("wait"):
		play_time = float(queue[0]["t"])
		paused = true
		var first: bool = shot["done"].is_empty()
		shot["wait"] = (0.6 if clean else 1.2) if first else (0.12 if clean else 0.5)
		shot["frames"] = 3
		return
	_aim_view(queue[0])       # every frame: the bodies are posed at the still's time now
	shot["frames"] -= 1
	shot["wait"] -= delta
	if shot["wait"] > 0.0 or shot["frames"] > 0:
		return
	var s: Dictionary = queue.pop_front()
	var img := get_viewport().get_texture().get_image()
	if shot.has("frame") and img.get_size() != shot["frame"]:
		push_warning("frame is %s, the snip's was %s: the window didn't take the snip's size" % [img.get_size(), shot["frame"]])
	if shot.has("crop"):
		img = img.get_region(Rect2i(shot["crop"]).intersection(Rect2i(Vector2i.ZERO, img.get_size())))
	var path: String = shot["path"]
	if shot["many"]:
		var tag := "%02d_%s" % [shot["done"].size() + 1, s["label"]]
		if s["view"] != "":
			tag += "_" + s["view"]
		path = "%s_%s.png" % [path.get_basename(), tag.validate_filename()]
	img.save_png(path)
	print("saved %s  (%s, %.2f s%s)" % [path, s["label"], s["t"], (", " + s["view"]) if s["view"] != "" else ""])
	shot["done"].append(img)
	shot.erase("wait")
	if queue.is_empty():
		if shot.has("sheet"):
			_save_sheet(shot["done"], int(shot["cols"]), "%s_sheet.png" % str(shot["path"]).get_basename())
		get_tree().quit()


## The camera for still `s`: its view placed from the pelvises now, else the
## follow point (snapped, not eased) with the command line's yaw / pitch / dist.
func _aim_view(s: Dictionary) -> void:
	var view: String = s["view"]
	if stamp:
		stamp.text = "%s  ·  %.2f s%s" % [s["label"], s["t"], ("  ·  " + view) if view != "" else ""]
	if view == "":
		if follow and pelvises.size() > 0:
			var tgt := follow_point()
			cam_target = Vector3(tgt.x, 0.45 if (train_panel and train_panel.visible) else 0.9, tgt.z)
		_update_camera(true)
		return
	var pa: Vector3 = pelvises[0].position if pelvises.size() > 0 else Vector3.ZERO
	var pb = pelvises[1].position if pelvises.size() > 1 else null
	var fwd: Vector3 = pelvises[0].global_basis.x if pelvises.size() > 0 else Vector3(1, 0, 0)
	var c := ShotPlan.view_camera(view, pa, pb, fwd, float(shot.get("dist", -1.0)))
	cam_target = c["target"]
	cam_yaw = c["yaw"]
	cam_pitch = c["pitch"]
	cam_dist = c["dist"]
	follow = false
	_update_camera(true)


## Stills in a grid, `cols` across (rows = times), each scaled to SHEET_TILE wide.
func _save_sheet(imgs: Array, cols: int, path: String) -> void:
	const SHEET_TILE := 640
	var first: Image = imgs[0]
	var tw := SHEET_TILE
	var th := int(round(float(first.get_height()) * tw / first.get_width()))
	var rows := int(ceil(float(imgs.size()) / cols))
	var sheet := Image.create(tw * cols, th * rows, false, first.get_format())
	for i in imgs.size():
		var im: Image = (imgs[i] as Image).duplicate()
		im.resize(tw, th, Image.INTERPOLATE_LANCZOS)
		sheet.blit_rect(im, Rect2i(0, 0, tw, th), Vector2i((i % cols) * tw, (i / cols) * th))
	sheet.save_png(path)
	print("saved ", path)


## The orbit camera: moved from where it was toward cam_yaw / pitch / dist round
## cam_target, sliding round what's in the way (camera_collide.gd follow());
## then the orbit (angles and distance) is taken back from where it got to, so
## a drag or zoom into a deck doesn't wind up behind it (a wanted distance kept
## apart would pull it back in against the way it slides out). `snap` (stills' views): placed afresh
## from the target, as a jump should be.
func _update_camera(snap := false) -> void:
	if pinned_cam != null:
		cam.global_transform = pinned_cam      # --snip's camera, exactly
		return
	var world := cam.get_world_3d()
	var pos: Vector3
	if snap:
		pos = CameraCollide.place(world, cam_target, cam_target + CameraCollide.orbit_offset(cam_yaw, cam_pitch, cam_dist))
	else:
		pos = CameraCollide.follow(world, _cam_pos, cam_target, cam_yaw, cam_pitch, cam_dist)
		var a := CameraCollide.orbit_angles(pos - cam_target, cam_yaw)
		if a.z > 0.05:
			cam_yaw = a.x
			cam_pitch = clampf(a.y, PITCH_MIN, maxf(_pitch_max(), a.y))
			cam_dist = a.z
	_cam_pos = pos
	cam.position = pos
	if (cam_target - pos).length_squared() > 1e-6:
		cam.look_at(cam_target, Vector3.UP)


## The stat cards sit at CARD_TOP, raised (at most to HIGHEST) when the training
## panel's bottom strip (or the progress bar) would cover their foot, and scaled
## down, both alike, if even that isn't enough (a verbose card on a short window).
func _lift_cards() -> void:
	const CARD_TOP := 132.0
	const HIGHEST := 40.0
	var room := _footer_top() - 16.0
	if train_panel and train_panel.visible and train_panel.strip:
		room = train_panel.strip.get_global_rect().position.y - 10.0
	var top := CARD_TOP
	var tallest := 0.0
	for card in cards:
		if card.body_only or not card.visible:
			continue
		# its height unscaled: the info block's foot (size.y can lag the layout)
		var tall: float = card.info.position.y + card.info.size.y + StatCard.PAD
		tallest = maxf(tallest, tall)
		top = minf(top, room - tall)
	top = maxf(top, HIGHEST)
	var s := 1.0 if tallest <= 0.0 else clampf((room - top) / tallest, 0.4, 1.0)
	for card in cards:
		if not card.body_only:
			card.offset_top = top
			card.pivot_offset = Vector2(0.0 if card.get_meta("on_left") else StatCard.W, 0.0)
			card.scale = Vector2(s, s)
	_fit_body_cards()


## Body-only cards run from the top of the screen (the left one from under the
## header) down to just above the training panel's strip, or the progress bar.
func _fit_body_cards() -> void:
	var bottom := _footer_top() - 16.0
	if train_panel and train_panel.visible and train_panel.strip:
		bottom = train_panel.strip.get_global_rect().position.y - 10.0
	for card in cards:
		if not (card.body_only and card.visible):
			continue
		var top := CARD_MARGIN
		if card.get_meta("on_left"):
			top = hud_pill.get_global_rect().end.y + 12.0
		card.offset_top = top
		card.fit_height(bottom - top)
		_place_card_x(card, card.size.x)
		card.offset_bottom = top + card.size.y


## Pass this frame's camera turn (orbiting, or follow swinging the aim) on to
## the portraits, in the camera's own axes. Skipped for --shot so stills are
## the same every time.
func _nudge_portraits() -> void:
	var q := cam.global_basis.get_rotation_quaternion()
	if _prev_cam_q != null and not shot.has("path"):
		var turn: Quaternion = (_prev_cam_q as Quaternion).inverse() * q
		for c in cards:
			if c.portrait:
				c.portrait.nudge(turn)
	_prev_cam_q = q


## H: the header and the bottom bar (cards and the training panel keep C / T, the gate view E).
func _show_hud(on: bool) -> void:
	hud_pill.visible = on
	hud_rest.visible = on


## Middle drag: slide the camera's target in its own view plane, so the point
## under the cursor at the target's depth stays under it (follow is off by now).
func _pan_camera(rel: Vector2) -> void:
	follow = false
	var h := maxf(get_viewport().get_visible_rect().size.y, 1.0)
	var per_px := 2.0 * cam_dist * tan(deg_to_rad(cam.fov) * 0.5) / h
	var b := cam.global_basis
	cam_target += (-b.x * rel.x + b.y * rel.y) * per_px


## How far up the orbit camera may look: 1.3 rad (the camera stops at the floor, so it looks up from low down), or the ground's `pitch_max`
## (a venue the camera can go under, Tide Hall's sea, looks up further).
func _pitch_max() -> float:
	if ground and ground.get("pitch_max") != null:
		return float(ground.get("pitch_max"))
	return 1.3


var scrub_was_paused = null     # the pause state a progress bar drag started from; null when not dragging


## Click / drag on the progress bar: the playhead follows the mouse.
func _scrub_input(event: InputEvent) -> void:
	if embedded or frames.size() < 2:
		return
	if event is InputEventMouseButton and event.button_index == MOUSE_BUTTON_LEFT:
		if event.pressed:
			scrub_was_paused = paused
			paused = true
			_scrub_to(event.position.x)
		elif scrub_was_paused != null:
			paused = scrub_was_paused
			scrub_was_paused = null
		progress.accept_event()
	elif event is InputEventMouseMotion and scrub_was_paused != null:
		_scrub_to(event.position.x)
		progress.accept_event()


func _scrub_to(x: float) -> void:
	var total := (frames.size() - 1) * dt
	play_time = clampf(x / maxf(progress.size.x, 1.0), 0.0, 1.0) * total


func _unhandled_input(event: InputEvent) -> void:
	if embedded:
		return
	if event is InputEventMouseMotion and (event.button_mask & MOUSE_BUTTON_MASK_LEFT):
		cam_yaw -= event.relative.x * 0.01
		cam_pitch = clamp(cam_pitch - event.relative.y * 0.01, PITCH_MIN, _pitch_max())
	elif event is InputEventMouseMotion and (event.button_mask & MOUSE_BUTTON_MASK_MIDDLE):
		_pan_camera(event.relative)
	elif event is InputEventMouseButton and event.pressed:
		if event.button_index == MOUSE_BUTTON_MIDDLE:
			follow = false
		elif event.button_index == MOUSE_BUTTON_WHEEL_UP:
			cam_dist = max(1.0, cam_dist * 0.9)
		elif event.button_index == MOUSE_BUTTON_WHEEL_DOWN:
			cam_dist = min(20.0, cam_dist * 1.1)
	elif event is InputEventKey and event.pressed:
		match event.keycode:
			KEY_ESCAPE:
				get_tree().quit()
			KEY_SPACE:
				paused = not paused
			KEY_RIGHT:
				paused = true
				play_time += dt * (BIG_STEP if event.shift_pressed else 1)
			KEY_LEFT:
				paused = true
				play_time -= dt * (BIG_STEP if event.shift_pressed else 1)
			KEY_R:
				play_time = 0.0
			KEY_EQUAL, KEY_PLUS, KEY_KP_ADD:
				speed = min(8.0, speed * 1.5)
			KEY_MINUS, KEY_KP_SUBTRACT:
				speed = max(0.05, speed / 1.5)
			KEY_F:
				follow = not follow
			KEY_C:
				card_mode = CARD_MODES[(CARD_MODES.find(card_mode) + 1) % CARD_MODES.size()]
				cards_toggled = true
				_show_cards()
			KEY_T:
				show_train = not show_train
				if train_panel:
					train_panel.visible = show_train
			KEY_L:
				_toggle_fails_only()
			KEY_K:
				_cycle_helped()
			KEY_D:
				_cycle_diff()
			KEY_S:
				_save_live()
			KEY_V:
				if event.shift_pressed:
					toggle_hall()
				else:
					cycle_venue()
			KEY_Y:
				toggle_faces()
			KEY_H:
				_show_hud(not hud_pill.visible)
			KEY_I:
				show_icons = not show_icons
				if icons:
					icons.visible = show_icons
			KEY_W:
				show_endings = not show_endings
				if ending_chart:
					ending_chart.visible = show_endings and ending_ok
					_fit_footer()
			KEY_E:
				gate_mode = (gate_mode + 1) % GateView.MODES
				if gate_view:
					gate_view.set_mode(gate_mode)
			KEY_B:
				reach_mode = (reach_mode + 1) % ReachGhosts.MODES
				if icons and icons.reach:
					icons.reach.set_mode(reach_mode)
			KEY_0, KEY_1, KEY_2, KEY_3, KEY_4, KEY_5, KEY_6, KEY_7, KEY_8, KEY_9:
				_ask_goal(event.keycode - KEY_0)
			KEY_KP_0, KEY_KP_1, KEY_KP_2, KEY_KP_3, KEY_KP_4, KEY_KP_5, KEY_KP_6, KEY_KP_7, KEY_KP_8, KEY_KP_9:
				_ask_goal(event.keycode - KEY_KP_0)
			KEY_O when event.ctrl_pressed:
				_open_dialog(_replays_dir())
			KEY_O:
				replay_files = _find_replays()
				if replay_files.size() > 0:
					file_index = (file_index + 1) % replay_files.size()
					_load(replay_files[file_index])


## The footer's top edge (y px): the gate view's or the imitation band's when they show, else the progress bar's.
func _footer_top() -> float:
	if ending_chart and ending_chart.visible:
		return ending_chart.get_global_rect().position.y
	if gate_view and gate_view.visible:
		return gate_view.get_global_rect().position.y
	if imi_band and imi_band.visible:
		return imi_band.get_global_rect().position.y
	return progress.get_global_rect().position.y
