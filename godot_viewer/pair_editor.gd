extends Control
## The pose library's Pairs tab: two-wrestler poses edited together on the dohyo, the
## kimarite museum's finishes (kimarite_poses.gd) and posed scenes' pairs (the stare-down).
##
##   godot --path godot_viewer res://pose_library.tscn -- --mode=pairs [--kimarite=ID | --scene=stare_down]
##       [--pair=WINNER,LOSER] [--refs] [--overlay[=ALPHA]] [--ref=N] [--rotate[=W:head]] [--shot=F:\abs\out.png]
##
## Drag the balls (blue the winner's, lilac the loser's; the scene's first body / second): a hand
## or foot, an elbow or knee, the head, the pelvis, each in the camera's plane. Letting go saves.
## Any edit pins the pelvis height where it stands ("y"): nothing rests on the clay by itself any more.
##   Kimarite: edits go to data/pair_pose_edits.json, laid over kimarite_poses.gd's pose
##   (pair_poses.gd), so the museum, the deck's card art (`--masks`) and the museum audit follow.
##   A hand or foot let go within SNAP of a body becomes a reach onto that geom (opponent's
##   or own: geom, angle, height, out), so it holds on any pair of bodies; near the clay a spot
##   on it in the wrestler's heading frame; anywhere else the limb goes free and keeps its
##   joint angles (Shift on release, or "Snap" off, always lets go). An elbow / knee on a reaching
##   limb sets where it points ("pole_*"), on a free one bends it with the hand / foot held. The
##   pelvis moves the wrestler ("at" and "y"); the head bends the trunk (abdomen and chest, half
##   each). A foot dragged below the clay stands flat on it.
##   The view's Move / Rotate toggle (T) swaps the balls for three rings round the picked ball
##   (pelvis, head, a foot): drag one to turn that part about its axis (_toggle_rotate).
##   Scenes: where each body stands goes to the same file (stare_down.gd's SPOTS are the
##   defaults); joints, and the pelvis's height, go to the body's poses.gd "scene_<id>" pose
##   (the library's Save), as the single-pose view edits them. Limbs are always free there.
## The right panel edits the selected wrestler (click a ball, or Tab) by numbers, and lists its
## reaches. Revert drops this entry's edits; Copy puts the merged pose on the clipboard (to fold
## it into kimarite_poses.gd by hand).
##
## Reference photos (`--refs`, R): any pictures in references/kimarite/<id>/ or
## references/scenes/<scene>/ (gitignored: never committed, never shipped) show at the top of the
## right panel (the middle is kept for the poses); [ ] steps through them, click the thumbnail to enlarge it. O (`--overlay[=ALPHA]`)
## lays the photo over the view at the slider's opacity, the view cropped to the photo's shape;
## "Save view" keeps the camera (yaw, height, distance, lens) beside the photo
## (<photo>.view.json, gitignored too), and it comes back whenever that photo is overlaid.
##
## Camera: left-drag on empty space or right-drag turns, middle-drag pans, wheel dollies,
## Ctrl+wheel the lens, Home the pose's own view. Keys: ↑ ↓ entry | Tab winner / loser | Q E turn
## the selected one 5° | T move / rotate | R refs | O overlay | [ ] photo | Ctrl+Z undo | Esc back to the wrestlers.

signal back

const Style = preload("res://style.gd")
const Posed = preload("res://posed_wrestler.gd")
const KPoses = preload("res://kimarite_poses.gd")
const PairPoses = preload("res://pair_poses.gd")
const GripPoses = preload("res://grip_poses.gd")
const Poses = preload("res://poses.gd")
const StareDown = preload("res://stare_down.gd")
const DohyoScene = preload("res://dohyo.tscn")
const DohyoShape = preload("res://dohyo_shape.gd")

const RULINGS := ["hikiwake", "dotai", "hansoku"]     # kimarite_poses.gd's poses with no kimarite.json entry
const DEFAULT_PAIR := ["iron_furnace", "drifting_cloud"]   # the museum's fixed pair (stills, the deck)
const SIDES := ["W", "L"]
const HANDLE_COLOR := {"W": Color(0.55, 0.75, 1.0, 0.55), "L": Color(0.82, 0.66, 1.0, 0.55)}
const HOVER := Color("ffd23f")
const KINDS := ["hand_l", "hand_r", "elbow_l", "elbow_r", "foot_l", "foot_r", "knee_l", "knee_r", "head", "pelvis"]
const RING_R := {"pelvis": 0.32, "head": 0.22, "foot": 0.16}    # m, the rotate mode's rings
const RING_COLORS := [Color("ff8a7a"), Color("6fd4a0"), Color("7fb0ff")]
const J_PARTS := ["pelvis", "abdomen", "chest", "head", "clavicle_l", "clavicle_r", "upper_arm_l", "upper_arm_r",
	"forearm_l", "forearm_r", "thigh_l", "thigh_r", "shin_l", "shin_r", "foot_l", "foot_r"]
const CHAIN := {"hand_l": ["upper_arm_l", "forearm_l"], "hand_r": ["upper_arm_r", "forearm_r"],
	"foot_l": ["thigh_l", "shin_l", "foot_l"], "foot_r": ["thigh_r", "shin_r", "foot_r"]}
const SNAP := 0.10           # m from a body's surface a let-go hand / foot holds on to it
const CLAY_HAND := 0.12      # a hand let go this low (m) is put on the clay
const CLAY_FOOT := 0.14      # ... and a foot (its ankle)
const PICK_PX := 16.0
const REF_W := 340.0          # the reference thumbnail's width: the right panel's
const PHOTO_EXT := ["png", "jpg", "jpeg", "webp"]

## Set by the library: writes Poses.live into poses.gd (scene joints).
var poses_save := Callable()

var catalogue: Array = []     # kimarite.json "kimarite" (+ the rulings)
var entries: Array = []       # {"kind": "kimarite" | "scene", "id", "label"}
var entry := 0
var museum_bodies := {}
var scene_bodies := {}
var pair: Array = DEFAULT_PAIR.duplicate()
var grip_pair: Array = ["median", "median"]     # Grip entries: A body, B body (grip_poses.gd)
var figs := {}                # "W" / "L" -> posed_wrestler.gd
var body_ids := {}            # "W" / "L" -> body id (scenes: the body whose pose it is)
var sel := "W"
var snap_on := true
var shot := ""
var _shot_wait := 2.0

var _temp := {}               # a drag's spec overrides, over the stored pose, until let go
var _drag := {}
var _hover := ""
var _handles := {}            # "W:hand_l" -> [MeshInstance3D, StandardMaterial3D]
var rotate_mode := false      # the Move / Rotate toggle: rings round one ball in place of the balls
var _ring_key := ""           # the ball whose rings show ("W:pelvis")
var _rings: Array = []        # 3 x [MeshInstance3D, StandardMaterial3D]
var _mode_btn: Button
var _feet_note := ""          # _feet_check's last finding (feet short of the clay)
var _undo: Array = []
var _save_in := -1.0          # s until a spin box's edit is written (and the pair posed with clear() again)
var _fast := false            # pose without clear() (a drag / spin edit under way): see _repose
var _pending = null           # the latest pointer position of a drag, applied once a frame
var _undo_at := -10.0         # when the last undo step was pushed (spin edits coalesce)
var _clock := 0.0

var _vp: SubViewport
var _vpc: SubViewportContainer
var _aspect: AspectRatioContainer
var _overlay: TextureRect
var _cam: Camera3D
var _world: Node3D
var cam_yaw := 0.0            # radians, 0: from +z (the winner on the left)
var cam_elev := 0.32          # radians above the horizontal
var cam_dist := 5.2
var cam_fov := 45.0
var cam_target := Vector3(0, 0.8, 0)

var _list: ItemList
var _filter: LineEdit
var _shown: Array = []        # entry indices in the list, after the filter
var _pick_w: OptionButton
var _pick_l: OptionButton
var _pair_row: Control
var _grip_row: Control
var _g_picks := {}           # "a" / "b" / "posture" -> OptionButton
var _title: Label
var _status: Label
var _side_btns := {}
var _spec_spins := {}         # field -> SpinBox
var _pose_spins := {}         # "shift_x", "shift_z", "view" -> SpinBox
var _pose_box: Control
var _j_spins := {}            # part -> [SpinBox x3]
var _reach_label: Label
var _check_grid: GridContainer   # the grip's 5 x 5 pairing check (_check_pairings)
var _bad_handles := {}        # "W:hand_l" -> true: handles whose limb is past its allowance (_colour_handles)
var _off_handles := {}      # handle keys of grip hands off B's body (orange)
var _audit := {}              # grip|a|b|posture|edits -> issues: the pickers' options checked (_refresh_audit)
var _audit_root: Node3D       # hidden: the figures those are posed on, so the view never changes
var _audit_figs := {}         # "a|b" -> [W, L]
var _audit_gen := 0
var _audit_for := ""          # what the pickers were last checked for
var _audit_tick := 0.0
var _dot: ImageTexture
var _grid_for := ""              # ... which grip it shows
var _loading := false

# reference photos
var refs_on := false
var overlay_on := false
var overlay_alpha := 0.5
var ref_i := 0
var _refs: Array = []         # absolute paths for this entry
var _ref_panel: VBoxContainer     # the reference section, at the top of the right panel
var _ref_thumb: TextureRect
var _ref_name: Label
var _ref_alpha: HSlider
var _ref_overlay_box: CheckBox
var _ref_big := false
var _tex_cache := {}


func _ready() -> void:
	set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	var kim = _read_json("../data/kimarite.json")
	catalogue = kim["kimarite"].duplicate()
	var ids := catalogue.map(func(k): return k["id"])
	for r in RULINGS:
		if not ids.has(r):
			catalogue.append({"id": r, "kanji": "", "english": "(ruling)", "category": "ruling"})
	museum_bodies = _read_json("../data/museum_bodies.json")["wrestlers"]
	var sb = _read_json("../data/scene_bodies.json")
	if sb is Dictionary:
		scene_bodies = sb["wrestlers"]
	if GripPoses.ready():
		for g in GripPoses.GRIPS:
			entries.append({"kind": "grip", "id": g, "label": "Grip: " + GripPoses.LABELS[g]})
	for k in catalogue:
		entries.append({"kind": "kimarite", "id": k["id"], "label": str(k["id"]).capitalize()})
	if scene_bodies.has("stare_heavy"):
		entries.append({"kind": "scene", "id": "stare_down", "label": "Scene: stare-down"})
	var start := "yorikiri"
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--kimarite="):
			start = arg.substr(11)
		elif arg.begins_with("--scene="):
			start = "scene:" + arg.substr(8)
		elif arg.begins_with("--grip="):
			start = "grip:" + arg.substr(7)
		elif arg.begins_with("--shot-wait="):         # s before a --shot (the pickers' check needs ~0.4 s an option)
			_shot_wait = float(arg.substr(12))
		elif arg.begins_with("--grip-pair="):
			grip_pair = Array(arg.substr(12).split(","))
		elif arg.begins_with("--pair="):
			pair = Array(arg.substr(7).split(","))
		elif arg == "--refs":
			refs_on = true
		elif arg == "--overlay" or arg.begins_with("--overlay="):
			refs_on = true
			overlay_on = true
			if arg.length() > 10:
				overlay_alpha = clampf(float(arg.substr(10)), 0.0, 1.0)
		elif arg.begins_with("--ref="):
			ref_i = int(arg.substr(6))
	for i in entries.size():
		var e: Dictionary = entries[i]
		if (e["kind"] != "grip" and e["id"] == start) or (str(e["kind"]) + ":" + str(e["id"])) == start:
			entry = i
	for i in 2:
		if not museum_bodies.has(pair[i]):
			pair[i] = DEFAULT_PAIR[i]
	_build_ui()


func _read_json(rel: String):
	var path := ProjectSettings.globalize_path("res://").path_join(rel).simplify_path()
	if not FileAccess.file_exists(path):
		return null
	return JSON.parse_string(FileAccess.get_file_as_string(path))


## Show the tab; `still`: save the window there and quit.
func open(still := "") -> void:
	shot = still
	visible = true
	_show(true)
	for arg in OS.get_cmdline_user_args():
		if arg == "--rotate" or arg.begins_with("--rotate="):     # start in rotate mode (=W:head: those rings)
			_toggle_rotate()
			if arg.length() > 9:
				_ring_key = arg.substr(9)
				_place_handles()
	if OS.get_cmdline_user_args().has("--pair-selftest"):
		_selftest()
	elif Array(OS.get_cmdline_user_args()).any(func(a) -> bool: return str(a).begins_with("--grip-check")):
		await get_tree().process_frame
		_grip_check_all()
		get_tree().quit()
	elif Array(OS.get_cmdline_user_args()).any(func(a) -> bool: return str(a).begins_with("--grip-export")):
		await get_tree().process_frame
		_grip_export()
		get_tree().quit()


## `--pair-selftest` (with `--pair-edits=F:\abs\scratch.json`): drags through the real handlers,
## printing what each stored: a hand nudged along the belt it holds, a hand pulled off into the air,
## the pelvis moved, an elbow swung, then undo. For checking the tab after changes.
func _selftest() -> void:
	shot = ""
	poses_save = Callable()       # a scene's joints stay in memory: poses.gd untouched
	for i in 6:
		await get_tree().process_frame
	for clear in [true, false]:
		_fast = not clear
		var t0 := Time.get_ticks_usec()
		for i in 10:
			_repose()
		print("selftest repose %s clear: %.1f ms" % ["with" if clear else "without", (Time.get_ticks_usec() - t0) / 10000.0])
	_fast = false
	var steps := [["W", "hand_l", Vector3(0, 0.03, 0.02), false], ["L", "hand_r", Vector3(-0.1, 0.45, 0.3), false],
		["W", "pelvis", Vector3(0.1, 0, 0), false], ["W", "elbow_r", Vector3(0, 0.3, 0), false], ["L", "elbow_l", Vector3(0, 0.3, 0), false],
		["W", "foot_r", Vector3(-0.1, 0.0, 0.05), false], ["W", "head", Vector3(0.12, -0.06, 0.0), false],
		["W", "foot_l", Vector3(0.05, -0.4, 0.0), false],
		# the feet check: a foot let go free 25 cm up, the pelvis raised (the clay foot falls short), then lowered
		# 60 cm (the free foot is pushed into the clay and put on it)
		["W", "foot_r", Vector3(0.0, 0.25, 0.0), true], ["W", "pelvis", Vector3(0.0, 0.3, 0.0), false],
		["W", "pelvis", Vector3(0.0, -0.6, 0.0), false]]
	for st in steps:
		if _is_grip() and st[0] == "L":
			continue
		var key: String = st[0] + ":" + st[1]
		var from: Vector3 = (_handles[key][0] as Node3D).global_position
		var a := _cam.unproject_position(from)
		var b := _cam.unproject_position(from + st[2])
		_drag_start(key, a, st[3])
		var tm := Time.get_ticks_usec()
		_drag_to(a.lerp(b, 0.5))
		var move_ms := (Time.get_ticks_usec() - tm) / 1000.0
		await get_tree().process_frame
		_drag_to(b)
		await get_tree().process_frame
		var mid_at: Vector3 = (_handles[key][0] as Node3D).global_position
		tm = Time.get_ticks_usec()
		_drag_end(false)
		var end_ms := (Time.get_ticks_usec() - tm) / 1000.0
		print("selftest %s: a move %.1f ms, letting go %.1f ms" % [key, move_ms, end_ms])
		await get_tree().process_frame
		var at: Vector3 = (_handles[key][0] as Node3D).global_position
		if str(st[1]).begins_with("elbow"):
			var fa: Node3D = figs[st[0]].parts["forearm" + str(st[1]).right(2)]
			print("selftest elbow bend %.0f deg" % rad_to_deg(fa.basis.get_rotation_quaternion().get_angle()))
		print("selftest %s: moved %.3f m (asked %.3f, %.3f while held) | %s" % [key, at.distance_to(from),
			(st[2] as Vector3).length(), mid_at.distance_to(from), _status.text])
	print("selftest foot_l height %.3f, foot_r %.3f (the clay's ankle 0.08)" % [(figs["W"].parts["foot_l"] as Node3D).global_position.y,
		(figs["W"].parts["foot_r"] as Node3D).global_position.y])
	# rotate mode: each ring of the pelvis, then the head's bend, turned ~30 degrees
	_toggle_rotate()
	for rk in ["W:pelvis", "W:head"]:
		_ring_key = rk
		_place_handles()
		var axes := _ring_axes(rk)
		for i in axes.size():
			_place_handles()
			var mi: MeshInstance3D = _rings[i][0]
			var b := mi.global_basis
			var a0 := _cam.unproject_position(mi.global_position + b.x * cos(0.3) + b.z * sin(0.3))
			var a1 := _cam.unproject_position(mi.global_position + b.x * cos(0.8) + b.z * sin(0.8))
			var before_y: float = (figs["W"].pelvis as Node3D).global_position.y
			_drag_start("ring:%d" % i, a0, false)
			_drag_to(a1)
			_drag_end(false)
			print("selftest ring %s %s: %s | pelvis y moved %.3f" % [rk, axes[i][1], _status.text,
				(figs["W"].pelvis as Node3D).global_position.y - before_y])
	_toggle_rotate()
	print("selftest edits: ", JSON.stringify(PairPoses._encode(_entry_edit())))
	var before := JSON.stringify(PairPoses._encode(PairPoses.all()))
	_undo_last()
	print("selftest undo changed the edits: ", before != JSON.stringify(PairPoses._encode(PairPoses.all())))
	await get_tree().process_frame
	await get_tree().process_frame
	var out := ""
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--selftest-shot="):
			out = arg.substr(16)
	if out != "":
		get_viewport().get_texture().get_image().save_png(out)
	get_tree().quit()


# ---------------------------------------------------------------------- pose check

## Can the posed pair happen in the sim? (docs/grip_rung.md roadmap 1.) Parts may press into each other as far as
## their softness lets them (belly and chest are fat: docs/soft_belly.md, ~6 cm belly into belly at 1 kN), a hand as
## far as a grip presses in; deeper, a segment cuts through another and the pose can't be held. Per pair of parts
## the deepest overlap (posed_wrestler.gd depth(): round cones, the replay's shapes, the sim's) against ALLOW:
const SOFT := ["abdomen", "chest"]
## The limits are force budgets, read off the sim (scripts/grip_poses.py --check, docs/grip_rung.md roadmap 1): depth
## there is force, each part's softness.
const ALLOW_SOFT := 0.08       # m, soft into soft (two bellies share the squash): ~1 kN; a heavier pair's more:
const SOFT_HEAVY := [150.0, 225.0, 0.11]   # the pair's mean kg from which it grows, where it stops, and to what
                               # (carry episodes of the live policy, 24 with random bodies, 2026-12-31: bellies pressed to
                               # 6-8 cm at ~150 kg, 8-10 at ~190, 10-11 at 230-277 kg against 150-175, at 1-3.5 kN)
const ALLOW_HALF := 0.06       # a hard part (or a hand) into the other's belly or chest: ~400 N, the fat's give
                               # before it bottoms out (past 6.5 cm 1.1-1.7 kN)
const ALLOW_OWN := 0.04        # a hard part into one's own belly or chest: stiffer, the arm pressing the trunk it hangs
                               # from (~230-490 N at 3-5 cm, ~800 N at 5-6)
const ALLOW_HAND := 0.03       # a hand into a hard part (the belt, an arm): the sim never lets it past 2 cm; posed
                               # 3-10 cm in it presses 400-580 N on the surface
const ALLOW_HARD := 0.015      # hard into hard (bones, the belt over the pelvis): ~300-400 N, ~2 kN by 3-4 cm
const REACH_TOL := 0.03        # m a posed hand may end from its target (the IK fell short past it)
## A's own parts against each other: the arms against the trunk, thighs and head; each leg against the other's
## shin. (Joined parts are left out: the upper arm and the chest it hangs from, its shoulder joint 3 cm inside the
## chest's side; the trunk's own capsules; the two thighs, which don't collide in the sim.)
const OWN_PAIRS := [["upper_arm", ["abdomen", "mawashi", "thigh_l", "thigh_r"]],
	["forearm", ["abdomen", "chest", "mawashi", "head", "thigh_l", "thigh_r"]],
	["hand", ["abdomen", "chest", "mawashi", "head", "thigh_l", "thigh_r"]]]
const BAD_HANDLE := Color(1.0, 0.45, 0.36, 0.6)      # coral: a limb past its allowance
const OFF_HANDLE := Color(1.0, 0.64, 0.12, 0.65)     # orange: a grip's hand not on B's body
const HAND_ON_TOL := 0.01      # m: a grip's hand may sit this far off B's surface and still count as on it
const ANKLE_SINK_TOL := 0.01   # m: a foot past the ankle's stop may sink its toes this far (the sim raising the body by it)
## Which handle answers for a part: an arm's to its elbow and hand, a leg's to its knee and foot, the chest and head to
## the head (it bends the trunk), the belly and belt to the pelvis. (No collarbone handle: the policy can't set it, the
## hand's target does, posed_wrestler.gd _girdle as sumo/girdle.py.)
const PART_HANDLES := {"clavicle": ["elbow"], "upper_arm": ["elbow"], "forearm": ["elbow", "hand"],
	"hand": ["hand"], "thigh": ["knee"], "shin": ["knee", "foot"], "foot": ["foot"], "abdomen": ["pelvis"],
	"chest": ["head"], "head": ["head"], "mawashi": ["pelvis"], "pelvis": ["pelvis"]}


static func _allow(a: String, b: String, own := false, soft := ALLOW_SOFT) -> float:
	var ka := a.trim_suffix("_l").trim_suffix("_r")
	var kb := b.trim_suffix("_l").trim_suffix("_r")
	var sa := SOFT.has(ka)
	var sb := SOFT.has(kb)
	if sa and sb:
		return soft
	if sa or sb:
		return ALLOW_OWN if own else ALLOW_HALF
	if ka == "hand" or kb == "hand":
		return ALLOW_HAND
	return ALLOW_HARD


static func _handles_of(part: String) -> Array:
	var side := part.right(2) if part.ends_with("_l") or part.ends_with("_r") else ""
	var k := part.trim_suffix(side)
	var out: Array = []
	for h in PART_HANDLES.get(k, []):
		out.append(h if h in ["head", "pelvis"] else h + side)
	return out


## The posed pair as it stands: [{"what", "depth", "allow", "parts": [[side, part], ..]}] past their allowance, worst
## first, and the reach misses ("parts" empty).
func _pose_check(s := "W") -> Array:
	return _check_figs(figs[s], figs["L" if s == "W" else "W"], (_pose()[s] as Dictionary).get("reach", {}), s,
		_is_grip() and s == "W")


## Soft into soft for a pair weighing `ma` and `mb` kg (0: unknown, ALLOW_SOFT).
static func soft_allow(ma: float, mb: float) -> float:
	if ma <= 0.0 or mb <= 0.0:
		return ALLOW_SOFT
	var k := clampf((0.5 * (ma + mb) - SOFT_HEAVY[0]) / (SOFT_HEAVY[1] - SOFT_HEAVY[0]), 0.0, 1.0)
	return lerpf(ALLOW_SOFT, SOFT_HEAVY[2], k)


static var _kg := {}

## A body's weight (kg): a grip body's from data/grip_bodies.json, a roster wrestler's from their file, else 0.
static func mass_of(id: String) -> float:
	if _kg.has(id):
		return _kg[id]
	var m := 0.0
	var gb: Dictionary = (GripPoses.bodies as Dictionary).get(id, {}) if GripPoses.bodies is Dictionary else {}
	if gb.has("grip"):
		m = float(gb["grip"].get("mass", 0.0))
	else:
		var f := FileAccess.open(ProjectSettings.globalize_path("res://").path_join("../data/wrestlers/%s.json" % id), FileAccess.READ)
		if f != null:
			var d = JSON.parse_string(f.get_as_text())
			if d is Dictionary:
				m = float(d.get("weight_kg", 0.0))
	_kg[id] = m
	return m


## Posed.depth without its floor at 0: negative is the gap between the two shapes.
static func _signed_depth(a: Dictionary, b: Dictionary) -> float:
	var deep := -INF
	var ab: Vector3 = b["b"] - b["a"]
	var ll := ab.length_squared()
	for i in 7:
		var t := i / 6.0
		var p: Vector3 = (a["a"] as Vector3).lerp(a["b"], t)
		var u := 0.0 if ll < 1e-9 else clampf((p - b["a"]).dot(ab) / ll, 0.0, 1.0)
		var q: Vector3 = b["a"] + ab * u
		deep = maxf(deep, Posed._radius(a, t) + Posed._radius(b, u) - p.distance_to(q))
	return deep


## `hands_on` (grips): each of f's hands must touch o's body, its gap to o's nearest part at most HAND_ON_TOL, else
## an issue of kind "off" (its handle orange).
static func _check_figs(f, o, reach: Dictionary, s := "W", hands_on := false) -> Array:
	var os_ := "L" if s == "W" else "W"
	var soft := soft_allow(float(f.get_meta("kg", 0.0)), float(o.get_meta("kg", 0.0)))
	var out: Array = []
	var shapes := {}
	for k in f.geoms:
		var sh: Dictionary = f.shape(k)
		if not sh.is_empty():
			shapes[k] = sh
	var oshapes := {}
	for k in o.geoms:
		var sh: Dictionary = o.shape(k)
		if not sh.is_empty():
			oshapes[k] = sh
	for a in shapes:
		for b in oshapes:
			var d := maxf(Posed.depth(shapes[a], oshapes[b]), Posed.depth(oshapes[b], shapes[a]))
			var al := _allow(a, b, false, soft)
			if d > al:
				out.append({"what": "%s in B's %s" % [a, b], "depth": d, "allow": al, "parts": [[s, a], [os_, b]]})
	for side in ["_l", "_r"]:
		for pr in OWN_PAIRS:
			var a: String = pr[0] + side
			if not shapes.has(a):
				continue
			for b in pr[1]:
				if not shapes.has(b):
					continue
				var d := maxf(Posed.depth(shapes[a], shapes[b]), Posed.depth(shapes[b], shapes[a]))
				var al := _allow(a, b, true)
				if d > al:
					out.append({"what": "%s in own %s" % [a, b], "depth": d, "allow": al, "parts": [[s, a], [s, b]]})
		var shin: String = "shin" + side
		var other: String = "shin" + ("_r" if side == "_l" else "_l")
		if side == "_l" and shapes.has(shin) and shapes.has(other):
			var d := maxf(Posed.depth(shapes[shin], shapes[other]), Posed.depth(shapes[other], shapes[shin]))
			if d > ALLOW_HARD:
				out.append({"what": "shins crossed", "depth": d, "allow": ALLOW_HARD, "parts": [[s, shin], [s, other]]})
	if hands_on:
		for side in ["_l", "_r"]:
			var hk: String = "hand" + side
			if not shapes.has(hk):
				continue
			var best := -INF
			for b in oshapes:
				best = maxf(best, maxf(_signed_depth(shapes[hk], oshapes[b]), _signed_depth(oshapes[b], shapes[hk])))
			if best < -HAND_ON_TOL:
				out.append({"what": "%s off B's body, a gap of" % hk, "depth": -best, "allow": HAND_ON_TOL,
					"parts": [[s, hk]], "kind": "off"})
	for foot in f.ankle_over:      # a flat foot past the ankle's stop (posed_wrestler.gd _ankle_stop): the sim's stands
		var ov: Dictionary = f.ankle_over[foot]      # heel up, the body raised by the toes' sink
		if ov["sink"] <= ANKLE_SINK_TOL:
			continue
		out.append({"what": "%s's ankle %.0f° past its %.0f° stop: the sim stands this body higher by" % [foot,
			absf(ov["deg"]), Posed.ANKLE_FLEX.y if ov["deg"] > 0.0 else -Posed.ANKLE_FLEX.x], "depth": ov["sink"],
			"allow": ANKLE_SINK_TOL, "parts": [[s, foot]]})
	out.sort_custom(func(x, y) -> bool: return x["depth"] - x["allow"] > y["depth"] - y["allow"])
	for eff in reach:
		var t: Array = reach[eff]
		var tgt: Vector3 = f.target(t, o)
		var at: Vector3 = (f.geoms[eff][0] as Node3D).global_position if eff.begins_with("hand") \
			else (f.parts[eff] as Node3D).global_position
		var miss := at.distance_to(tgt)
		if miss > REACH_TOL:
			out.append({"what": "%s short of its %s" % [eff, "clay" if t[0] == "clay" else "target"], "depth": miss,
				"allow": REACH_TOL, "parts": []})
	return out


# ---------------------------------------------------------------------- the pickers' check

## What the pickers show: the grip, the pairing, its posture and its edits.
func _audit_stamp() -> String:
	if not _is_grip():
		return ""
	var g: String = _e()["id"]
	return "%s|%s|%s|%s|%d" % [g, grip_pair[0], grip_pair[1], GripPoses.posture_of(g), hash(JSON.stringify(GripPoses.layers(g)))]


## Each A body (with this B), B body (with this A) and B posture (this pairing) posed on the hidden figures, one a
## frame, and its option dotted green (nothing past its allowance) or red (tooltip: what), the button red too when the
## shown pose is. Cached by the grip's edits, so only what an edit touched is posed again.
func _refresh_audit() -> void:
	if not _is_grip() or not _g_picks.has("posture"):
		return
	_audit_gen += 1
	var gen := _audit_gen
	_audit_for = _audit_stamp()
	var g: String = _e()["id"]
	var a: String = grip_pair[0]
	var b: String = grip_pair[1]
	var post := GripPoses.posture_of(g)
	var edits := hash(JSON.stringify(GripPoses.layers(g)))
	var ids := GripPoses.body_ids()
	var todo: Array = []
	for x in ids:
		todo.append(["a", ids.find(x), x, x if GripPoses.LIKE_WITH_LIKE else b, post])
	if not GripPoses.LIKE_WITH_LIKE:
		for x in ids:
			todo.append(["b", ids.find(x), a, x, post])
	for i in GripPoses.postures.size():
		todo.append(["posture", i, a, b, GripPoses.postures[i]])
	for t in todo:
		_paint_option(t, _audit.get("%s|%s|%s|%s|%d" % [g, t[2], t[3], t[4], edits]))
	for t in todo:
		var key := "%s|%s|%s|%s|%d" % [g, t[2], t[3], t[4], edits]
		if not _audit.has(key):
			await get_tree().process_frame
			if gen != _audit_gen or not _is_grip():
				return
			_audit[key] = _audit_pose(g, t[2], t[3], t[4])
		_paint_option(t, _audit[key])


func _audit_pose(g: String, a: String, b: String, posture: String) -> Array:
	if _audit_root == null:
		_audit_root = Node3D.new()
		_audit_root.visible = false
		add_child(_audit_root)
	var pk := a + "|" + b
	if not _audit_figs.has(pk):
		var geoms: Array = []
		var ids := {"W": a, "L": b}
		var prefixes := {"W": "a_", "L": "b_"}
		for s in SIDES:
			for gm in GripPoses.bodies[ids[s]]["geoms"]:
				var c: Dictionary = gm.duplicate(true)
				c["name"] = prefixes[s] + str(gm["name"]).trim_prefix("a_")
				geoms.append(c)
		var pairf: Array = []
		for s in SIDES:
			var w := Posed.new()
			w.set("clear_arms", s == "W")
			w.build(GripPoses.bodies[ids[s]], prefixes[s], geoms)
			w.set_meta("kg", mass_of(ids[s]))
			_audit_root.add_child(w)
			pairf.append(w)
		_audit_figs[pk] = pairf
	var fw = _audit_figs[pk][0]
	var fl = _audit_figs[pk][1]
	var p := GripPoses.pose(g, a, b)
	var st: Dictionary = GripPoses.stones[b]
	(p["L"] as Dictionary)["frame"] = st.get(posture, st.values()[0])
	fw.place(_spec(p, "W"))
	fl.place(_spec(p, "L"))
	fl.reach(fw)
	fw.reach(fl)
	return _check_figs(fw, fl, (p["W"] as Dictionary).get("reach", {}), "W", true).filter(
		func(it) -> bool: return not (it["parts"] as Array).is_empty())


func _paint_option(t: Array, issues) -> void:
	var ob: OptionButton = _g_picks[t[0]]
	if _dot == null:
		var img := Image.create(12, 12, false, Image.FORMAT_RGBA8)
		for y in 12:
			for x in 12:
				var d := Vector2(x + 0.5, y + 0.5).distance_to(Vector2(6, 6))
				img.set_pixel(x, y, Color(1, 1, 1, clampf(5.5 - d, 0.0, 1.0)))
		_dot = ImageTexture.create_from_image(img)
	var i: int = t[1]
	var col := Color(0.6, 0.6, 0.6, 0.5) if issues == null else (Color("d0563c") if not (issues as Array).is_empty()
		else Color("3c9a6a"))
	ob.set_item_icon(i, _dot)
	ob.get_popup().set_item_icon_modulate(i, col)
	ob.set_item_tooltip(i, "checking…" if issues == null else _check_text(issues))
	if i == ob.selected:
		for k in ["icon_normal_color", "icon_hover_color", "icon_pressed_color", "icon_focus_color"]:
			ob.add_theme_color_override(k, col)
		if issues != null and not (issues as Array).is_empty():
			ob.add_theme_color_override("font_color", Color("d0563c"))
			ob.add_theme_color_override("font_hover_color", Color("d0563c"))
		else:
			ob.remove_theme_color_override("font_color")
			ob.remove_theme_color_override("font_hover_color")


## The overlaps' handles on screen coral (W's against L, and L's own on a kimarite, where both are posed).
func _colour_handles() -> void:
	if figs.is_empty():
		return
	var bad := {}
	var off := {}
	var sides: Array = ["W"] if _is_grip() else ["W", "L"]
	for s in sides:
		for it in _pose_check(s):
			for sp in it["parts"]:
				for h in _handles_of(sp[1]):
					if it.get("kind", "") == "off":
						off[sp[0] + ":" + h] = true
					else:
						bad[sp[0] + ":" + h] = true
	_bad_handles = bad
	_off_handles = off
	for key in _handles:
		if key != _hover:
			(_handles[key][1] as StandardMaterial3D).albedo_color = _handle_color(key)


func _handle_color(key: String) -> Color:
	if _bad_handles.has(key):
		return BAD_HANDLE
	return OFF_HANDLE if _off_handles.has(key) else HANDLE_COLOR[key.get_slice(":", 0)]


static func _check_text(issues: Array) -> String:
	if issues.is_empty():
		return "check: ✓ no part through another, hands and feet on their targets"
	var lines: Array = []
	for it in issues.slice(0, 5):
		lines.append("⚠ %s %.1f cm (allowed %.1f)" % [it["what"], it["depth"] * 100.0, it["allow"] * 100.0])
	if issues.size() > 5:
		lines.append("  + %d more" % (issues.size() - 5))
	return "\n".join(lines)


## Every pairing of the grip on screen checked (GripPoses.pairs: like with like, a cell a body; else the 5 x 5 grid,
## A rows, B columns) ✓ / ⚠, each cell's tooltip its issues; a click opens that pairing.
func _check_pairings() -> void:
	if not _is_grip():
		return
	var keep := grip_pair.duplicate()
	var ids := GripPoses.body_ids()
	var res := {}
	for pr in GripPoses.pairs():
		grip_pair = pr.duplicate()
		_show()
		res[GripPoses.key(pr[0], pr[1])] = _pose_check()
	grip_pair = keep
	_show()
	_fill_check_grid(res)
	var bad := res.keys().filter(func(k) -> bool: return not (res[k] as Array).is_empty())
	_say("%s: %d of %d pairings ✓%s" % [_e()["id"], res.size() - bad.size(), res.size(),
		"" if bad.is_empty() else "  ⚠ " + ", ".join(bad)])


func _fill_check_grid(res: Dictionary) -> void:
	if _check_grid == null:
		return
	for c in _check_grid.get_children():
		c.queue_free()
	_grid_for = _e()["id"]
	var ids := GripPoses.body_ids()
	var like := GripPoses.LIKE_WITH_LIKE
	_check_grid.columns = ids.size() if like else ids.size() + 1
	if not like:
		_check_grid.add_child(Style.label("A \\ B", 10, Style.INK_SOFT, 700))
	for b in ids:
		_check_grid.add_child(Style.label(str(b).left(5), 10, Style.INK_SOFT, 700))
	for a in ids:
		if not like:
			_check_grid.add_child(Style.label(str(a).left(5), 10, Style.INK_SOFT, 700))
		for b in ids:
			if like and a != b:
				continue
			var issues: Array = res.get(GripPoses.key(a, b), [])
			var btn := Button.new()
			btn.text = "✓" if issues.is_empty() else "⚠"
			btn.tooltip_text = "%s : %s\n%s" % [a, b, _check_text(issues)]
			btn.focus_mode = Control.FOCUS_NONE
			btn.add_theme_color_override("font_color", Color("3c9a6a") if issues.is_empty() else Color("d0563c"))
			var aa: String = a
			var bb: String = b
			btn.pressed.connect(func() -> void:
				grip_pair = [aa, bb]
				_g_picks["a"].select(ids.find(aa))
				_g_picks["b"].select(ids.find(bb))
				_show())
			_check_grid.add_child(btn)


## `--grip-check[=g,..]`: every grip (or those) x pairing checked, printed and written to runs/grip_poses/check.json.
func _grip_check_all() -> void:
	var only: Array = GripPoses.GRIPS
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--grip-check="):
			only = Array(arg.substr(13).split(","))
	var keep_e := entry
	var keep_pair := grip_pair.duplicate()
	var report := {}
	for i in entries.size():
		if entries[i]["kind"] != "grip" or not only.has(entries[i]["id"]):
			continue
		entry = i
		var g: String = entries[i]["id"]
		report[g] = {}
		for pr in GripPoses.pairs():
			var a: String = pr[0]
			var b: String = pr[1]
			if true:
				grip_pair = [a, b]
				_show()
				var issues := _pose_check()
				var rows: Array = []
				for it in issues:
					rows.append([it["what"], snappedf(it["depth"], 0.001), it["allow"]])
				report[g][GripPoses.key(a, b)] = rows
				print("grip check %-12s %-24s %s" % [g, GripPoses.key(a, b) + "@" + GripPoses.posture_of(g),
					"ok" if rows.is_empty() else _check_text(issues).replace("\n", " | ")])
	var path := ProjectSettings.globalize_path("res://").path_join("../runs/grip_poses/check.json").simplify_path()
	DirAccess.make_dir_recursive_absolute(path.get_base_dir())
	var f := FileAccess.open(path, FileAccess.WRITE)
	f.store_string(JSON.stringify(report, "\t"))
	f.close()
	print("grip check -> ", path)
	entry = keep_e
	grip_pair = keep_pair


# ---------------------------------------------------------------------- grip export

const EXPORT_POINTS := {"hand_l": "hand_l", "hand_r": "hand_r", "elbow_l": "forearm_l", "elbow_r": "forearm_r",
	"shoulder_l": "upper_arm_l", "shoulder_r": "upper_arm_r", "foot_l": "foot_l", "foot_r": "foot_r",
	"knee_l": "shin_l", "knee_r": "shin_r", "head": "head", "pelvis": "pelvis", "chest": "chest"}


## Every grip x pairing (B in the grip's posture) posed as the tab shows it (arm clearance on), A's points written in B's heading
## frame (viewer axes: +x B's forward, +y up, -z B's left) to data/grip_poses_solved.json, with each spec, for
## scripts/reach_lab.py to drive A to (scripts/grip_poses.py --show). `--grip-export[=A,..]`: those A bodies only.
func _grip_export() -> void:
	var keep_e := entry
	var keep_pair := grip_pair.duplicate()
	var a_ids: Array = GripPoses.body_ids()
	var only: Array = GripPoses.GRIPS
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--grip-export="):
			a_ids = Array(arg.substr(14).split(","))
		elif arg.begins_with("--grip-only="):
			only = Array(arg.substr(12).split(","))
	var out := {}
	var t0 := Time.get_ticks_msec()
	for i in entries.size():
		if entries[i]["kind"] != "grip" or not only.has(entries[i]["id"]):
			continue
		entry = i
		var g: String = entries[i]["id"]
		out[g] = {}
		for pr in GripPoses.pairs():
			var a: String = pr[0]
			var b: String = pr[1]
			if a_ids.has(a):
				grip_pair = [a, b]
				var t1 := Time.get_ticks_msec()
				_show()
				var t2 := Time.get_ticks_msec()
				for post in [GripPoses.posture_of(g)]:    # (the grip's own posture: the rung's)
					_repose()
					var fw = figs["W"]
					var inv: Transform3D = (figs["L"] as Node3D).global_transform.affine_inverse()
					var pts := {}
					for k in EXPORT_POINTS:
						var n: String = EXPORT_POINTS[k]
						var w: Vector3 = (fw.geoms[n][0] as Node3D).global_position if k.begins_with("hand") \
							else (fw.parts[n] as Node3D).global_position
						var q: Vector3 = inv * w
						pts[k] = [snappedf(q.x, 0.001), snappedf(q.y, 0.001), snappedf(q.z, 0.001)]
					var sp: Dictionary = _pose()["W"]
					var clav := {}             # (the collarbones' (lift, forward) degrees the reach gave: the check compares the sim's)
					for side in fw.clavicle_turn:
						var c: Vector2 = fw.clavicle_turn[side]
						clav["clavicle" + side] = [snappedf(c.x, 0.01), snappedf(c.y, 0.01)]
					out[g]["%s:%s@%s" % [a, b, post]] = {"points": pts, "spec": PairPoses._encode(sp), "clavicle": clav}
				printt("grip export", g, a, b, "show ms", t2 - t1, "poses ms", Time.get_ticks_msec() - t2)
		print("grip export %s: %d poses (%.0f s)" % [g, out[g].size(), (Time.get_ticks_msec() - t0) / 1000.0])
	var path := ProjectSettings.globalize_path("res://").path_join(GripPoses.SOLVED).simplify_path()
	var all := {}            # (a partial export, --grip-only / --grip-export=A, merges into what's there)
	if FileAccess.file_exists(path):
		var old = JSON.parse_string(FileAccess.get_file_as_string(path))
		if old is Dictionary and old.get("grips") is Dictionary:
			all = old["grips"]
	for g in out:
		if not all.has(g):
			all[g] = {}
		for k in (all[g] as Dictionary).keys():     # this export's A bodies replace their old entries (other postures too)
			if a_ids.has(str(k).get_slice(":", 0)):
				(all[g] as Dictionary).erase(k)
		for k in out[g]:
			all[g][k] = out[g][k]
	var f := FileAccess.open(path, FileAccess.WRITE)
	f.store_string(JSON.stringify({"frame": "B heading, viewer axes (+x forward, +y up, -z left)", "grips": all}))
	f.close()
	entry = keep_e
	grip_pair = keep_pair
	_show()
	_say("exported %d grips to %s" % [out.size(), GripPoses.SOLVED])
	print("grip export -> ", path)


# ---------------------------------------------------------------------- the pair

func _e() -> Dictionary:
	return entries[entry]


func _is_grip() -> bool:
	return _e()["kind"] == "grip"


## The grip layer edits go to: the pairing's, or the base's for median : median.
func _grip_key() -> String:
	return GripPoses.key(grip_pair[0], grip_pair[1])


func _is_scene() -> bool:
	return _e()["kind"] == "scene"


## Build the world and both figures for the current entry, then pose them.
func _show(home := false) -> void:
	if _world:
		_world.queue_free()
	figs = {}
	_handles = {}
	_hover = ""
	_drag = {}
	_temp = {}
	_world = Node3D.new()
	_vp.add_child(_world)
	var env := WorldEnvironment.new()
	env.environment = Style.environment()
	_world.add_child(env)
	_world.add_child(Style.sun())
	var ground := DohyoScene.instantiate()
	_world.add_child(ground)
	ground.setup(DohyoShape.value("ring_radius"))
	_cam = Camera3D.new()
	_world.add_child(_cam)
	_cam.current = true

	var src: Dictionary
	if _is_scene():
		src = scene_bodies
		var ids: Array = StareDown.SPOTS.keys()
		body_ids = {"W": ids[0], "L": ids[1]}
	elif _is_grip():
		src = GripPoses.bodies
		body_ids = {"W": grip_pair[0], "L": grip_pair[1]}
	else:
		src = museum_bodies
		body_ids = {"W": pair[0], "L": pair[1]}
	var geoms: Array = []
	var prefixes := {"W": "a_", "L": "b_"}
	for s in SIDES:
		for g in src[body_ids[s]]["geoms"]:
			var c: Dictionary = g.duplicate(true)
			c["name"] = prefixes[s] + str(g["name"]).trim_prefix("a_")
			geoms.append(c)
	Style.recolor({"geoms": geoms})
	for s in SIDES:
		var w := Posed.new()
		if _is_scene():
			w.wrap_areas = StareDown.WRAPS.get(body_ids[s], [])
		else:
			w.set("clear_arms", true)       # as the museum poses them
		w.build(src[body_ids[s]], prefixes[s], geoms)
		w.set_meta("kg", mass_of(body_ids[s]))
		_world.add_child(w)
		figs[s] = w
	for s in SIDES:
		var f = figs[s].face
		if f:
			f.look_target = figs["L" if s == "W" else "W"].geoms["head"][0]
	for s in SIDES:
		for kind in KINDS:
			var r := 0.075 if kind == "pelvis" else (0.06 if kind == "head" else 0.045)
			var mat := StandardMaterial3D.new()
			mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
			mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
			mat.no_depth_test = true
			mat.render_priority = 10
			mat.albedo_color = HANDLE_COLOR[s]
			var mi := MeshInstance3D.new()
			var ball := SphereMesh.new()
			ball.radius = r
			ball.height = 2.0 * r
			mi.mesh = ball
			mi.material_override = mat
			mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			mi.visible = not OS.get_cmdline_user_args().has("--no-hints") and not (_is_grip() and s == "L")
			_world.add_child(mi)
			_handles[s + ":" + kind] = [mi, mat]
	_rings = []
	for i in 3:
		var rmat := StandardMaterial3D.new()
		rmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		rmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		rmat.no_depth_test = true
		rmat.render_priority = 11
		rmat.albedo_color = Color(RING_COLORS[i], 0.95)
		var torus := TorusMesh.new()
		torus.inner_radius = 0.9
		torus.outer_radius = 1.0
		torus.rings = 48
		var rmi := MeshInstance3D.new()
		rmi.mesh = torus
		rmi.material_override = rmat
		rmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		rmi.visible = false
		_world.add_child(rmi)
		_rings.append([rmi, rmat])
	if _ring_key != "" and not _handles.has(_ring_key):
		_ring_key = ""
	if _is_grip() and _ring_key.begins_with("L:"):
		_ring_key = "W:pelvis"
	_pair_row.visible = not _is_scene() and not _is_grip()
	_grip_row.visible = _is_grip()
	if _check_grid and _grid_for != "" and (not _is_grip() or _e()["id"] != _grid_for):
		for c in _check_grid.get_children():       # (another grip's check)
			c.queue_free()
		_grid_for = ""
	if _is_grip() and _g_picks.has("posture"):
		(_g_picks["posture"] as OptionButton).select(maxi(0, GripPoses.postures.find(GripPoses.posture_of(_e()["id"]))))
	if _is_grip():
		sel = "W"
	_repose()
	if home:
		_home_view()
	_load_refs()
	_load_panel()
	_titles()
	_sync_list()


## The pose as stored now (kimarite: code + edits), with a drag's overrides on top.
func _pose() -> Dictionary:
	var p: Dictionary
	if _is_scene():
		p = {}
		for s in SIDES:
			var id: String = body_ids[s]
			p[s] = StareDown.spec(id, Poses.table().get(Poses.SCENE + id, {}), scene_bodies[id])
	elif _is_grip():
		p = GripPoses.pose(_e()["id"], grip_pair[0], grip_pair[1])
	else:
		p = KPoses.pose(_e()["id"])
	return PairPoses.overlay(p, _temp) if not _temp.is_empty() else p


## The side's spec as placed (the pose's shift added to "at").
func _spec(p: Dictionary, s: String) -> Dictionary:
	var sp: Dictionary = p[s].duplicate()
	sp["at"] = sp.get("at", Vector2.ZERO) + p.get("shift", Vector2.ZERO)
	return sp


## Place both and reach, as kimarite_museum.gd's _place_pose does.
## posed_wrestler.gd clear() (arms swung out of the bodies they cut into) costs 0.2-1 s a pose
## (a free arm searches a 21 x 21 grid of turns), against well under 1 ms for the rest: so while a
## drag or a spin box edit is under way the pair is posed without it (`_fast`), and once more with
## it on letting go / 0.4 s after the last edit. The museum always poses with it.
func _repose() -> void:
	if figs.is_empty():
		return
	for s in SIDES:
		figs[s].set("clear_arms", not _fast and not _is_scene() and not (_is_grip() and s == "L"))
	var p := _pose()
	figs["W"].place(_spec(p, "W"))
	figs["L"].place(_spec(p, "L"))
	var order: Array = ["L", "W"] if p.get("first", "L") == "L" else ["W", "L"]
	figs[order[0]].reach(figs[order[1]])
	figs[order[1]].reach(figs[order[0]])
	_place_handles()
	_show_joints()


func _place_handles() -> void:
	for key in _handles:
		var s: String = key.get_slice(":", 0)
		var kind: String = key.get_slice(":", 1)
		(_handles[key][0] as Node3D).global_position = _handle_at(figs[s], kind)
	_update_rings()
	_colour_handles()


func _handle_at(f, kind: String) -> Vector3:
	var side := kind.right(2)
	if kind.begins_with("hand"):
		return (f.geoms["hand" + side][0] as Node3D).global_position
	if kind.begins_with("elbow"):
		return (f.parts["forearm" + side] as Node3D).global_position
	if kind.begins_with("foot"):
		return (f.parts["foot" + side] as Node3D).global_position
	if kind.begins_with("knee"):
		return (f.parts["shin" + side] as Node3D).global_position
	if kind == "head":
		return (f.geoms["head"][0] as Node3D).global_position
	return (f.pelvis as Node3D).global_position


# ---------------------------------------------------------------------- camera

func _home_view() -> void:
	if _is_scene():
		# stare_down.gd's own camera
		cam_yaw = deg_to_rad(-89.4)
		cam_elev = deg_to_rad(1.0)
		cam_fov = 15.0
		var aspect := float(_vp.size.x) / maxf(1.0, float(_vp.size.y))
		cam_dist = 5.19 * maxf(1.0, (16.0 / 9.0) / maxf(aspect, 0.1))   # its framing at 16:9, kept in a narrower view
		cam_target = Vector3(0.42, 0.90, -0.04)
	else:
		var a: Vector3 = figs["W"].pelvis.global_position
		var b: Vector3 = figs["L"].pelvis.global_position
		cam_target = (a + b) * 0.5
		cam_target.y = clampf(cam_target.y, 0.45, 1.0)
		cam_yaw = deg_to_rad(_pose().get("view", 0.0))
		cam_elev = 0.32
		cam_dist = 5.2
		cam_fov = 45.0
	_apply_cam()


func _apply_cam() -> void:
	if _cam == null:
		return
	_cam.fov = cam_fov
	_cam.position = cam_target + Vector3(cos(cam_elev) * sin(cam_yaw), sin(cam_elev), cos(cam_elev) * cos(cam_yaw)) * cam_dist
	_cam.look_at(cam_target, Vector3.UP)


func _cam_state() -> Dictionary:
	return {"yaw": snappedf(rad_to_deg(cam_yaw), 0.1), "elev": snappedf(rad_to_deg(cam_elev), 0.1),
		"dist": snappedf(cam_dist, 0.001), "fov": snappedf(cam_fov, 0.01),
		"target": [snappedf(cam_target.x, 0.001), snappedf(cam_target.y, 0.001), snappedf(cam_target.z, 0.001)]}


func _set_cam_state(c: Dictionary) -> void:
	cam_yaw = deg_to_rad(float(c.get("yaw", 0.0)))
	cam_elev = deg_to_rad(float(c.get("elev", 18.0)))
	cam_dist = float(c.get("dist", 5.2))
	cam_fov = float(c.get("fov", 45.0))
	var t: Array = c.get("target", [0, 0.8, 0])
	cam_target = Vector3(t[0], t[1], t[2])
	_apply_cam()


# ---------------------------------------------------------------------- input

func _on_input(ev: InputEvent) -> void:
	if _cam == null or not ev is InputEventMouse:
		return
	var px: Vector2 = ev.position * Vector2(_vp.size) / _vpc.size
	if ev is InputEventMouseButton and ev.pressed and ev.button_index in [MOUSE_BUTTON_WHEEL_UP, MOUSE_BUTTON_WHEEL_DOWN]:
		var k := 0.9 if ev.button_index == MOUSE_BUTTON_WHEEL_UP else 1.0 / 0.9
		if ev.ctrl_pressed:
			cam_fov = clampf(cam_fov * k, 4.0, 90.0)
		else:
			cam_dist = clampf(cam_dist * k, 0.8, 30.0)
		_apply_cam()
		_titles()
		return
	if ev is InputEventMouseMotion and _drag.is_empty():
		if ev.button_mask & MOUSE_BUTTON_MASK_MIDDLE:
			var m_per_px := 2.0 * cam_dist * tan(deg_to_rad(cam_fov) * 0.5) / float(_vp.size.y)
			cam_target += (-_cam.global_basis.x * ev.relative.x + _cam.global_basis.y * ev.relative.y) * m_per_px
			_apply_cam()
			return
		if ev.button_mask & (MOUSE_BUTTON_MASK_RIGHT | MOUSE_BUTTON_MASK_LEFT):
			cam_yaw -= ev.relative.x * 0.01
			cam_elev = clampf(cam_elev + ev.relative.y * 0.01, -0.3, 1.45)
			_apply_cam()
			return
	if ev is InputEventMouseButton and ev.button_index == MOUSE_BUTTON_LEFT:
		if ev.pressed and _hover != "":
			_drag_start(_hover, px, ev.shift_pressed)
		elif not ev.pressed and not _drag.is_empty():
			_drag_end(ev.shift_pressed)
			_set_hover(_pick(px))
	elif ev is InputEventMouseMotion:
		if not _drag.is_empty():
			_pending = px             # many motion events a frame: pose once, in _process
		else:
			_set_hover(_pick(px))


func _pick(px: Vector2) -> String:
	var best := ""
	var best_d := PICK_PX * float(_vp.size.y) / maxf(_vpc.size.y, 1.0)
	if rotate_mode:
		for i in _rings.size():
			var d := _ring_px(i, px)
			if d < best_d:
				best = "ring:%d" % i
				best_d = d
		if best != "":
			return best
	for key in _handles:
		var mi: MeshInstance3D = _handles[key][0]
		if not mi.visible or _cam.is_position_behind(mi.global_position):
			continue
		var d := _cam.unproject_position(mi.global_position).distance_to(px)
		if str(key).ends_with("pelvis"):
			d += 4.0             # hands and feet over a belly win
		if d < best_d:
			best = key
			best_d = d
	return best


func _set_hover(key: String) -> void:
	if key == _hover:
		return
	if _handles.has(_hover):
		(_handles[_hover][1] as StandardMaterial3D).albedo_color = _handle_color(_hover)
	if _hover.begins_with("ring:"):
		var i := int(_hover.get_slice(":", 1))
		(_rings[i][1] as StandardMaterial3D).albedo_color = Color(RING_COLORS[i], 0.95)
	_hover = key
	if _handles.has(key):
		(_handles[key][1] as StandardMaterial3D).albedo_color = Color(HOVER, 0.9)
	elif key.begins_with("ring:"):
		(_rings[int(key.get_slice(":", 1))][1] as StandardMaterial3D).albedo_color = Color(HOVER, 1.0)
	_vpc.mouse_default_cursor_shape = Control.CURSOR_POINTING_HAND if key != "" else Control.CURSOR_ARROW


func _on_plane(px: Vector2) -> Vector3:
	var hit = Plane(_drag["normal"], _drag["point"]).intersects_ray(_cam.project_ray_origin(px), _cam.project_ray_normal(px))
	return hit if hit != null else _drag["point"]


func _drag_start(key: String, px: Vector2, shift: bool) -> void:
	if key.begins_with("ring:"):
		_ring_start(int(key.get_slice(":", 1)), px)
		return
	var s := key.get_slice(":", 0)
	var kind := key.get_slice(":", 1)
	if _is_grip() and s == "L":
		return           # (the stone B: posed by the sim, scripts/grip_poses.py)
	_select(s)
	if rotate_mode:      # a ball in rotate mode picks whose rings show
		_ring_key = key
		_place_handles()
		return
	_fast = true
	var at: Vector3 = (_handles[key][0] as Node3D).global_position
	var p := _pose()
	_drag = {"side": s, "kind": kind, "normal": _cam.global_basis.z, "point": at,
		"spec": (p[s] as Dictionary).duplicate(true)}
	_drag_pin(s, p)
	_drag["grab"] = _on_plane(px)
	if kind.begins_with("elbow") or kind.begins_with("knee"):
		var eff := ("hand" if kind.begins_with("elbow") else "foot") + kind.right(2)
		_drag["eff"] = eff
		_drag["end"] = _handle_at(figs[s], eff)
		_drag["reaching"] = not _is_scene() and (p[s].get("reach", {}) as Dictionary).has(eff)


## The pelvis height as the drag starts. A pose that doesn't fix it ("y") rests on the clay, and lost
## its footing whenever an edit changed which part was lowest (a foot let go free dropped the hips to the
## ground): every edit of a kimarite or grip pose now pins "y" where the pelvis stands (`_pin_y`).
func _drag_pin(s: String, p: Dictionary) -> void:
	_drag["y0"] = float(p[s].get("y", (figs[s].pelvis as Node3D).position.y))
	_drag["pin"] = not _is_scene() and not p[s].has("y")
	_feet_note = ""


## A drag's overrides before its own: the pinned height.
func _drag_base() -> Dictionary:
	return {"y": _drag["y0"]} if _drag.get("pin", false) else {}


func _drag_to(px: Vector2) -> void:
	if _drag["kind"] == "ring":
		_ring_to(px)
		return
	var s: String = _drag["side"]
	var kind: String = _drag["kind"]
	var pt: Vector3 = (_drag["point"] as Vector3) + _on_plane(px) - (_drag["grab"] as Vector3)
	var sp: Dictionary = _drag["spec"]
	var f = figs[s]
	var t := _drag_base()
	if kind.begins_with("foot") and pt.y < CLAY_FOOT:
		# below the clay's ankle height the foot stands flat on it (as it is let go there)
		var loc: Vector3 = f.global_transform.affine_inverse() * pt
		t["reach"] = {kind: ["clay", loc.x, -loc.z]}
		pt.y = maxf(pt.y, 0.08)
	elif kind.begins_with("hand") or kind.begins_with("foot"):
		t["reach"] = {kind: ["at", pt]}
	elif kind.begins_with("elbow") or kind.begins_with("knee"):
		var eff: String = _drag["eff"]
		var root: Vector3 = (f.parts[CHAIN[eff][0]] as Node3D).global_position
		var loc: Vector3 = f.global_basis.inverse() * (pt - root)
		t["pole_" + eff] = Vector3(loc.x, loc.y, -loc.z).normalized()
		if not _drag["reaching"]:
			t["reach"] = {eff: ["at", _drag["end"]]}
	elif kind == "pelvis":
		# in the camera's plane, as every other ball: over the clay and up / down at once
		var d: Vector3 = pt - (_drag["point"] as Vector3)
		t["at"] = (sp.get("at", Vector2.ZERO) as Vector2) + Vector2(d.x, d.z)
		t["y"] = float(_drag["y0"]) + d.y
	elif kind == "head":
		_temp = {s: t}
		_repose()
		t["j"] = _bend_trunk(f, pt)

	_temp = {s: t}
	_repose()
	if kind == "pelvis" or kind == "head":
		_feet_check(s, t)
	_drag["last"] = pt


## After the body moves (the pelvis, the head, their rings, a typed height): a free foot pushed into the clay is put on
## it (a clay reach where it stands, flat), and a foot on the clay the legs can no longer reach is named in the status
## line. Writes into drag overrides `t` (and poses again) when a foot was put down. Scenes' limbs stay free there: a
## foot in the clay is only named.
func _feet_check(s: String, t: Dictionary) -> void:
	var f = figs[s]
	var reach: Dictionary = _pose()[s].get("reach", {})
	var put := false
	var notes: Array = []
	for foot in ["foot_l", "foot_r"]:
		var at: Vector3 = (f.parts[foot] as Node3D).global_position
		var tg = reach.get(foot)
		if tg == null and at.y < 0.075:
			if _is_scene():
				notes.append("%s %.0f cm into the clay" % [foot, (0.08 - at.y) * 100.0])
				continue
			var loc: Vector3 = f.global_transform.affine_inverse() * at
			if not t.has("reach"):
				t["reach"] = {}
			t["reach"][foot] = ["clay", snappedf(loc.x, 0.01), snappedf(-loc.z, 0.01)]
			put = true
		elif tg is Array and tg[0] == "clay" and at.y > 0.09:
			notes.append("%s %.0f cm short of the clay" % [foot, (at.y - 0.08) * 100.0])
	if put:
		_temp = {s: t}
		_repose()
	_feet_note = ", ".join(notes)
	if not notes.is_empty():
		_status.text = "⚠ " + _feet_note


## The head dragged to `tgt`: the abdomen and chest bent toward it, half each (a few rounds of cyclic
## coordinate descent, each joint turning half way), the neck as posed. Their angles, poses.gd's.
func _bend_trunk(f, tgt: Vector3) -> Dictionary:
	var head: Node3D = f.geoms["head"][0]
	for it in 8:
		for part in ["chest", "abdomen"]:
			var n: Node3D = f.parts[part]
			var a: Vector3 = head.global_position - n.global_position
			var b: Vector3 = tgt - n.global_position
			if a.length() < 1e-3 or b.length() < 1e-3 or a.normalized().dot(b.normalized()) > 0.99999:
				continue
			var q := Quaternion.IDENTITY.slerp(Quaternion(a.normalized(), b.normalized()), 0.5)
			n.global_basis = Basis(q) * n.global_basis
	return {"abdomen": _angles_of(f.parts["abdomen"], "abdomen"), "chest": _angles_of(f.parts["chest"], "chest")}


func _drag_end(shift: bool) -> void:
	if _pending != null:
		_drag_to(_pending)
		_pending = null
	_fast = false
	var s: String = _drag["side"]
	var kind: String = _drag["kind"]
	if not _drag.has("last"):           # a click without a move: just select
		_drag = {}
		_load_panel()
		return
	_push_undo()
	var pt: Vector3 = _drag["last"]
	var f = figs[s]
	if _is_scene():
		_scene_drag_end(s, kind, f)
	else:
		_kimarite_drag_end(s, kind, f, pt, shift)
	_temp = {}
	_drag = {}
	_repose()
	_load_panel()
	_titles()


func _is_limb(kind: String) -> bool:
	return kind.begins_with("hand") or kind.begins_with("foot") or kind.begins_with("elbow") or kind.begins_with("knee")


func _kimarite_drag_end(s: String, kind: String, f, pt: Vector3, shift: bool) -> void:
	var se := _side_edit(s)
	var code: Dictionary = _code_side(s)
	var t: Dictionary = _temp[s]
	if kind.begins_with("hand") or kind.begins_with("foot"):
		var c = null if (shift or not snap_on) else _classify(s, kind, pt)
		if c != null:
			_edit_reach(se, code, kind, c)
			_say("%s %s → %s" % [s, kind, _target_text(c)])
		else:
			_free_limb(se, code, kind, f)
			_say("%s %s let go: free, its joint angles kept" % [s, kind])
	elif kind.begins_with("elbow") or kind.begins_with("knee"):
		var eff: String = _drag["eff"]
		if _drag["reaching"]:
			var pole: Vector3 = t["pole_" + eff]
			se["pole_" + eff] = (pole * 100.0).round() / 100.0
			_mark_posed(se, eff)
			_say("%s %s points (forward, up, left) %s" % [s, kind, se["pole_" + eff]])
		else:
			_free_limb(se, code, eff, f)
			_say("%s %s bent" % [s, kind])
	else:
		# the pelvis, the head, a ring: the drag's own overrides, as they stand
		var said: Array = []
		for k in t:
			var v = t[k]
			if k == "y":
				continue
			if k == "j":
				if not se.has("j"):
					se["j"] = {}
				for part in v:
					se["j"][part] = v[part]
			elif k == "reach":         # feet the move put on the clay (_feet_check)
				for eff in v:
					_edit_reach(se, code, eff, v[eff])
			else:
				se[k] = (v * 1000.0).round() / 1000.0 if v is Vector2 else snappedf(v, 0.001 if k == "at" else 0.1)
			said.append(k)
		if t.has("at"):
			_grip_rel(se, ["at"])
		if t.has("y") and (kind == "pelvis" or _drag.get("pin", false)):
			_pin_y(s, se, float(t["y"]))
			if kind == "pelvis":
				said.append("y")
		_say("%s %s: %s%s" % [s, kind if kind != "ring" else _drag["part"] + " " + _drag["name"], ", ".join(said),
			"   ⚠ " + _feet_note if _feet_note != "" else ""])
	if _drag.get("pin", false) and _is_limb(kind):
		_pin_y(s, se, float(_drag["y0"]))
	PairPoses.save()


## Write pelvis height `y` (metres) into edit `se`: fixed from now on ("lift" only meant something while the body
## rested on the clay).
func _pin_y(s: String, se: Dictionary, y: float) -> void:
	se["y"] = snappedf(y, 0.001)
	if (_code_side(s) as Dictionary).has("lift"):
		se["lift"] = null
	else:
		se.erase("lift")
	_grip_rel(se, ["y"])


func _scene_drag_end(s: String, kind: String, f) -> void:
	var id: String = body_ids[s]
	var pname: String = Poses.SCENE + id
	if not Poses.live.has(pname):
		Poses.live[pname] = {}
	var p: Dictionary = Poses.live[pname]
	var t: Dictionary = _temp[s]
	if _is_limb(kind):
		var eff: String = kind
		if kind.begins_with("elbow") or kind.begins_with("knee"):
			eff = _drag["eff"]
		for part in CHAIN[eff]:
			_set_part(p, part, _angles_of(f.parts[part], part))
		_save_poses()
		_say("%s %s → poses.gd %s" % [id, kind, pname])
		return
	var said: Array = []
	if t.has("at") or t.has("yaw"):
		var spot: Array = PairPoses.scene_spot(_e()["id"], id, StareDown.SPOTS[id])
		PairPoses.set_scene_spot(_e()["id"], id, t.get("at", spot[0]), snappedf(float(t.get("yaw", spot[1])), 0.1))
		PairPoses.save()
		said.append("spot")
	if t.has("y"):
		var stand: float = scene_bodies[id]["p"][0][1]
		var ps: Vector3 = p.get("pelvis_shift", Vector3.ZERO)
		ps.y = snappedf(float(t["y"]) - stand, 0.001)
		p["pelvis_shift"] = ps
		said.append("pelvis height")
	if t.has("j"):
		for part in t["j"]:
			_set_part(p, part, t["j"][part])
		said.append(", ".join(t["j"].keys()))
	if t.has("y") or t.has("j"):
		_save_poses()
	_say("%s: %s → poses.gd %s / the scene's spot" % [id, ", ".join(said), pname])


# ---------------------------------------------------------------------- rotate mode

## The Move / Rotate toggle (top right of the view, T): in rotate mode the balls that can turn (the pelvis,
## the head, the feet) pick whose rings show, and dragging a ring turns that part about the ring's axis:
##   pelvis  yaw (about up), lean (about its left), roll (about its forward); in a scene lean and roll
##           are its poses.gd pelvis joint, yaw the scene's spot
##   head    the trunk: twist, forward bend, side bend about the chest's axes, half each in abdomen and chest
##   foot    on the clay its yaw alone ("toe_foot_*"); a free foot its three axes (its joint angles);
##           a hooking foot none (its shin sets it)
func _toggle_rotate() -> void:
	rotate_mode = not rotate_mode
	if rotate_mode and (_ring_key == "" or _ring_axes(_ring_key).is_empty()):
		_ring_key = sel + ":pelvis"
	_mode_btn.text = "⟳ Rotate" if rotate_mode else "✥ Move"
	_mode_btn.button_pressed = rotate_mode
	_place_handles()
	_say("rotate: click a ball (pelvis, head, foot) for its rings, drag a ring to turn it" if rotate_mode
		else "move: drag a ball")


## [world axis, name] per ring of handle `key` (see _toggle_rotate).
func _ring_axes(key: String, p := {}) -> Array:
	if key == "" or not _handles.has(key) or figs.is_empty():
		return []
	if p.is_empty():
		p = _pose()
	var s := key.get_slice(":", 0)
	var kind := key.get_slice(":", 1)
	if _is_grip() and s == "L":
		return []
	var f = figs[s]
	var root: Basis = (f as Node3D).global_basis
	if kind == "pelvis":
		var lean: float = float(p[s].get("lean", 0.0))
		var lean_b := Basis(Vector3(0, 0, 1), -deg_to_rad(lean))
		return [[Vector3.UP, "yaw"], [(root * Vector3(0, 0, 1)).normalized(), "lean"],
			[(root * (lean_b * Vector3(1, 0, 0))).normalized(), "roll"]]
	if kind == "head":
		var cb: Basis = (f.parts["chest"] as Node3D).global_basis.orthonormalized()
		return [[cb.y, "twist"], [cb.z, "bend"], [cb.x, "side"]]
	if kind.begins_with("foot"):
		var r: Dictionary = p[s].get("reach", {}) if not _is_scene() else {}
		if r.has(kind):
			return [[Vector3.UP, "toe"]] if r[kind][0] == "clay" else []
		var fb: Basis = (f.parts[kind] as Node3D).global_basis.orthonormalized()
		return [[fb.y, "twist"], [fb.z, "flex"], [fb.x, "roll"]]
	return []


## How ring `name` of `kind` is stored: ["spec", field, sign] or ["joints", [[part, share], ...]].
func _ring_how(kind: String, name: String) -> Array:
	if kind == "pelvis":
		if name == "yaw":
			return ["spec", "yaw", 1.0]
		if _is_scene():
			return ["joints", [["pelvis", 1.0]]]
		return ["spec", "lean", -1.0] if name == "lean" else ["spec", "roll", 1.0]
	if kind == "head":
		return ["joints", [["abdomen", 0.5], ["chest", 0.5]]]
	if name == "toe":
		return ["spec", "toe_" + kind, 1.0]
	return ["joints", [[kind, 1.0]]]


## The ring's frame: y its axis, x the zero of its angle.
static func _ring_basis(axis: Vector3) -> Basis:
	var y := axis.normalized()
	var x := y.cross(Vector3.UP if absf(y.y) < 0.9 else Vector3(1, 0, 0)).normalized()
	return Basis(x, y, x.cross(y))


func _ring_radius(key: String) -> float:
	var kind := key.get_slice(":", 1)
	return RING_R["pelvis"] if kind == "pelvis" else (RING_R["head"] if kind == "head" else RING_R["foot"])


## Rings and balls for the mode: in rotate mode only the balls that can turn show, the rings round the picked one.
func _update_rings() -> void:
	var hints := not OS.get_cmdline_user_args().has("--no-hints")
	var p := _pose() if rotate_mode else {}
	for key in _handles:
		var s: String = key.get_slice(":", 0)
		var v := hints and not (_is_grip() and s == "L")
		if rotate_mode:
			v = v and key != _ring_key and not _ring_axes(key, p).is_empty()
		(_handles[key][0] as Node3D).visible = v
	var axes := _ring_axes(_ring_key, p) if rotate_mode and hints else []
	var c: Vector3 = _handle_at(figs[_ring_key.get_slice(":", 0)], _ring_key.get_slice(":", 1)) if not axes.is_empty() else Vector3.ZERO
	for i in _rings.size():
		var mi: MeshInstance3D = _rings[i][0]
		mi.visible = i < axes.size()
		if mi.visible:
			mi.global_transform = Transform3D(_ring_basis(axes[i][0]).scaled(Vector3.ONE * _ring_radius(_ring_key)), c)


## Screen distance from `px` to ring i (its circle sampled), INF if hidden.
func _ring_px(i: int, px: Vector2) -> float:
	var mi: MeshInstance3D = _rings[i][0]
	if not mi.visible:
		return INF
	var b := mi.global_basis
	var best := INF
	for k in 48:
		var a := TAU * k / 48.0
		var p := mi.global_position + b.x * cos(a) + b.z * sin(a)
		if not _cam.is_position_behind(p):
			best = minf(best, _cam.unproject_position(p).distance_to(px))
	return best


func _ring_start(i: int, px: Vector2) -> void:
	var s := _ring_key.get_slice(":", 0)
	var kind := _ring_key.get_slice(":", 1)
	var ax: Array = _ring_axes(_ring_key)[i]
	_select(s)
	_fast = true
	var p := _pose()
	var axis: Vector3 = ax[0]
	var c := _handle_at(figs[s], kind)
	_drag = {"side": s, "kind": "ring", "part": kind, "name": ax[1], "axis": axis, "center": c,
		"u": _ring_basis(axis).x, "px0": px, "acc": 0.0, "how": _ring_how(kind, ax[1]),
		"spec": (p[s] as Dictionary).duplicate(true),
		# seen edge on, the pointer's angle round the ring is unstable: its sideways motion turns it instead
		"edge": absf(_cam.project_ray_normal(px).dot(axis)) < 0.25}
	_drag_pin(s, p)
	_drag["prev"] = _ring_angle(px)


## The pointer's angle round the drag's ring (in its plane), or its sideways travel when the ring is edge on.
func _ring_angle(px: Vector2) -> float:
	if _drag["edge"]:
		return (px.x - (_drag["px0"] as Vector2).x) * 0.01
	var ax: Vector3 = _drag["axis"]
	var hit = Plane(ax, _drag["center"]).intersects_ray(_cam.project_ray_origin(px), _cam.project_ray_normal(px))
	if hit == null:
		return _drag["prev"]
	var q: Vector3 = hit - (_drag["center"] as Vector3)
	var u: Vector3 = _drag["u"]
	return atan2(q.dot(ax.cross(u)), q.dot(u))


func _ring_to(px: Vector2) -> void:
	var a := _ring_angle(px)
	if _drag["edge"]:
		_drag["acc"] = a
	else:
		_drag["acc"] = float(_drag["acc"]) + wrapf(a - float(_drag["prev"]), -PI, PI)
	_drag["prev"] = a
	var turn: float = _drag["acc"]
	var s: String = _drag["side"]
	var how: Array = _drag["how"]
	var t := _drag_base()
	if how[0] == "spec":
		t[how[1]] = float((_drag["spec"] as Dictionary).get(how[1], 0.0)) + rad_to_deg(turn) * float(how[2])
	else:
		_temp = {s: t.duplicate()}
		_repose()
		var f = figs[s]
		var j := {}
		for ps in how[1]:
			var n: Node3D = f.parts[ps[0]]
			n.global_basis = Basis(_drag["axis"], turn * float(ps[1])) * n.global_basis
		for ps in how[1]:
			j[ps[0]] = _angles_of(f.parts[ps[0]], ps[0])
		t["j"] = j
	_temp = {s: t}
	_repose()
	_drag["last"] = _drag["center"]
	_status.text = "%s %s %+.0f°" % [_drag["part"], _drag["name"], rad_to_deg(turn)]
	if _drag["part"] == "pelvis" or _drag["part"] == "head":
		_feet_check(s, t)


func _code_side(s: String) -> Dictionary:
	if _is_grip():
		return GripPoses.rel_pose(_e()["id"], _grip_key(), true)["W"]
	return KPoses.code_pose(_e()["id"])[s]


## The live edit dictionary of the entry (kimarite: its edit; grip: the pairing's layer).
func _entry_edit() -> Dictionary:
	if _is_grip():
		return GripPoses.layer(_e()["id"], _grip_key())
	return PairPoses.kimarite_edit(_e()["id"])


## A grip edit's "at" / "y", written in metres, stored relative to the bodies (grip_poses.gd).
func _grip_rel(se: Dictionary, keys: Array) -> void:
	if _is_grip():
		GripPoses.to_rel(se, grip_pair[0], grip_pair[1], keys)


## The live edit dictionary of side `s` (kimarite, grip).
func _side_edit(s: String) -> Dictionary:
	var e := _entry_edit()
	if not e.has(s):
		e[s] = {}
	return e[s]


func _edit_reach(se: Dictionary, code: Dictionary, eff: String, t) -> void:
	if not se.has("reach"):
		se["reach"] = {}
	if t == null and not (code.get("reach", {}) as Dictionary).has(eff):
		(se["reach"] as Dictionary).erase(eff)      # the code never reached with it: nothing to delete
	else:
		se["reach"][eff] = t
	if (se["reach"] as Dictionary).is_empty():
		se.erase("reach")


## Let limb `eff` go free with the angles it has now (read off the posed nodes).
func _free_limb(se: Dictionary, code: Dictionary, eff: String, f) -> void:
	_edit_reach(se, code, eff, null)
	if not se.has("j"):
		se["j"] = {}
	for part in CHAIN[eff]:
		se["j"][part] = _angles_of(f.parts[part], part).round()
	_mark_posed(se, eff)


## An arm posed by hand (its elbow dragged, let go free, its angles typed) is left as posed by the
## figure's arm clearance (posed_wrestler.gd clear(), spec "posed_arms"), which would swing it back.
func _mark_posed(se: Dictionary, eff_or_part: String) -> void:
	if not (eff_or_part.begins_with("hand") or eff_or_part.contains("arm")):
		return
	var arm := eff_or_part.right(1)
	var posed: Array = se.get("posed_arms", [])
	if not arm in posed:
		posed.append(arm)
		posed.sort()
	se["posed_arms"] = posed


## Where a hand / foot let go at `pt` holds: a reach target, or null (free).
func _classify(s: String, eff: String, pt: Vector3):
	var f = figs[s]
	var other = figs["L" if s == "W" else "W"]
	var low := CLAY_HAND if eff.begins_with("hand") else CLAY_FOOT
	if pt.y < low:
		var loc: Vector3 = f.global_transform.affine_inverse() * pt
		return ["clay", snappedf(loc.x, 0.01), snappedf(-loc.z, 0.01)]
	var best = null
	var best_score := SNAP
	var mine: Array = CHAIN[eff].slice(0, 2)
	for who in [["opp", other], ["self", f]]:
		for kind in who[1].geoms:
			if str(kind).begins_with("hand_") or str(kind).begins_with("foot_"):
				continue
			if who[0] == "self" and (mine.has(kind) or kind == "mawashi" and eff.begins_with("foot")):
				continue
			var c := _surface_coords(who[1], kind, pt)
			if absf(c.y) > 1.0:
				continue
			var score := absf(c.z) + (0.02 if who[0] == "self" else 0.0)
			if score < best_score:
				best_score = score
				best = [who[0], kind, roundf(c.x), snappedf(c.y, 0.01), snappedf(clampf(c.z, -0.02, SNAP), 0.005)]
	return best


## posed_wrestler.gd surface()'s inverse: world point `pt` as (angle°, height, out) on geom `kind`.
func _surface_coords(w, kind: String, pt: Vector3) -> Vector3:
	var g: Dictionary = w.geoms[kind][1]
	var mi: MeshInstance3D = w.geoms[kind][0]
	var node: Node3D = mi.get_parent()
	var size: Array = g["size"]
	var e := Vector3.ZERO
	match g["type"]:
		"sphere":
			e = Vector3.ONE * float(size[0])
		"capsule":
			var r := float(size[0])
			var long := float(size[1]) / 2.0
			e = Vector3(r, long, r)
			if absf(mi.basis.y.z) > 0.7:
				e = Vector3(r, r, long)
		_:
			e = Vector3(size[0], size[1], size[2]) / 2.0
	var q: Vector3 = node.global_transform.affine_inverse() * pt - mi.position
	var h := q.y / maxf(e.y, 1e-3)
	var a := atan2(-q.z / maxf(e.z, 1e-3), q.x / maxf(e.x, 1e-3))
	var p0: Vector3 = node.global_transform.affine_inverse() * w.surface(kind, rad_to_deg(a), clampf(h, -1.0, 1.0), 0.0) - mi.position
	var n := Vector3(cos(a) / maxf(e.x, 1e-3), 0, -sin(a) / maxf(e.z, 1e-3)).normalized()
	return Vector3(rad_to_deg(a), h, (q - p0).dot(n))


## poses.gd's (flex, abduct, twist) of a part's local rotation (pose_library.gd _angles_of).
static func _angles_of(node: Node3D, part: String) -> Vector3:
	var m := node.basis.orthonormalized()
	var side := -1.0 if part.ends_with("_r") else 1.0
	return Vector3(rad_to_deg(atan2(-m.y.x, m.y.y)), rad_to_deg(asin(clampf(m.y.z, -1.0, 1.0))) * side,
		rad_to_deg(atan2(-m.x.z, m.z.z)) * side).round()


## Store one side of a poses.gd pose, splitting a shared base key (pose_library.gd _set_part).
static func _set_part(p: Dictionary, part: String, v: Vector3) -> void:
	var base := part.trim_suffix("_l").trim_suffix("_r")
	if base != part and p.has(base):
		var shared: Vector3 = p[base]
		p.erase(base)
		for sfx in ["_l", "_r"]:
			if not p.has(base + sfx):
				p[base + sfx] = shared
	p[part] = v


func _save_poses() -> void:
	if poses_save.is_valid():
		poses_save.call()


# ---------------------------------------------------------------------- undo

func _push_undo() -> void:
	_undo.append({"pair": PairPoses.all().duplicate(true), "poses": Poses.live.duplicate(true)})
	if _undo.size() > 60:
		_undo.pop_front()
	_undo_at = _clock


func _undo_last() -> void:
	if _undo.is_empty():
		_say("nothing to undo")
		return
	var u: Dictionary = _undo.pop_back()
	PairPoses.data = u["pair"]
	PairPoses.save()
	if _is_grip() and _g_picks.has("posture"):
		(_g_picks["posture"] as OptionButton).select(maxi(0, GripPoses.postures.find(GripPoses.posture_of(_e()["id"]))))
	if _is_scene() or u["poses"] != Poses.live:
		Poses.live = u["poses"]
		_save_poses()
	_repose()
	_load_panel()
	_titles()
	_say("undone")


func _revert() -> void:
	_push_undo()
	if _is_scene():
		(PairPoses.all()["scenes"] as Dictionary).erase(_e()["id"])
		_say("the two back at stare_down.gd's SPOTS (their joints are poses.gd's: revert them in the pose view)")
	elif _is_grip():
		GripPoses.layers(_e()["id"]).erase(_grip_key())
		_say("%s: %s's edits dropped (%s)" % [_e()["id"], _grip_key(),
			"back to grip_poses.gd's CODE" if _grip_key() == GripPoses.BASE else "back to the median : median base"])
	else:
		(PairPoses.all()["kimarite"] as Dictionary).erase(_e()["id"])
		_say("%s back to kimarite_poses.gd's pose" % _e()["id"])
	PairPoses.save()
	_repose()
	_load_panel()
	_titles()


func _copy() -> void:
	var p := _pose()
	DisplayServer.clipboard_set(var_to_str(p))
	_say("copied the merged pose (W, L, shift, ...) to the clipboard")


# ---------------------------------------------------------------------- the panel

func _select(s: String) -> void:
	if _is_grip():
		s = "W"           # (B is the stone: posed by the sim)
	sel = s
	for k in _side_btns:
		(_side_btns[k] as Button).button_pressed = k == s
	_load_panel()


## Fill the right panel from the selected side's spec as it stands.
func _load_panel() -> void:
	if figs.is_empty():
		return
	_loading = true
	var p := _pose()
	var sp: Dictionary = p[sel]
	var at: Vector2 = sp.get("at", Vector2.ZERO)
	_spec_spins["at_x"].value = at.x
	_spec_spins["at_z"].value = at.y
	for k in ["yaw", "lean", "roll", "turn"]:
		_spec_spins[k].value = float(sp.get(k, 0.0))
	_spec_spins["y"].value = float(sp.get("y", (figs[sel].pelvis as Node3D).position.y))
	var scene := _is_scene()
	for k in ["lean", "roll", "turn"]:
		_spec_spins[k].editable = not scene
	_pose_box.visible = not scene
	if not scene:
		var sh: Vector2 = p.get("shift", Vector2.ZERO)
		_pose_spins["shift_x"].value = sh.x
		_pose_spins["shift_z"].value = sh.y
		_pose_spins["view"].value = float(p.get("view", 0.0))
	var reach: Dictionary = sp.get("reach", {}) if not scene else {}
	_show_joints()
	var lines: Array = []
	for eff in ["hand_l", "hand_r", "foot_l", "foot_r"]:
		lines.append("%s  %s" % [eff, _target_text(reach[eff]) if reach.has(eff) else "free"])
		if sp.has("pole_" + eff):
			lines[-1] += "   pole %s" % [sp["pole_" + eff]]
	if _is_grip() and not _fast:
		lines.append("")
		lines.append(_check_text(_pose_check()))
	_reach_label.text = "\n".join(lines)
	_loading = false


## The joints panel: a part a reach moves (IK) shows the angles the figure has now, greyed; a collarbone follows its
## hand's reach as the sim's does (posed_wrestler.gd _girdle), so on a reaching side, and always on a grip (the policy
## has no collarbone of its own to set), it shows what the reach gave and isn't typed. Others show the pose's own.
func _show_joints() -> void:
	if figs.is_empty() or _j_spins.is_empty():
		return
	var keep := _loading
	_loading = true
	var sp: Dictionary = _pose()[sel]
	var f = figs[sel]
	var reach: Dictionary = sp.get("reach", {}) if not _is_scene() else {}
	var j: Dictionary = sp.get("j", {})
	for part in J_PARTS:
		var base: String = part.trim_suffix("_l").trim_suffix("_r")
		var v: Vector3 = j.get(part, j.get(base, Vector3.ZERO))
		var ik := false
		var why := "set by the reach (IK): drag the hand / foot off the body to free it"
		for eff in reach:
			if CHAIN[eff].has(part):
				ik = true
		if part.begins_with("clavicle"):
			var side: String = part.right(2)
			var carried: bool = reach.has("hand" + side) and not (j.has(part) or j.has("clavicle"))
			if carried or _is_grip():
				ik = true
				why = "carried by the hand's reach, as the sim's collarbone (sumo/girdle.py): no value of its own"
			if f.clavicle_turn.has(side) and not (j.has(part) or j.has("clavicle")):
				var c: Vector2 = f.clavicle_turn[side]
				v = Vector3(c.x, c.y, 0.0)
		elif ik and f.parts.has(part):
			# (posed_wrestler.gd _joint: Rz(flex) Rx(abduct * side) Ry(twist * side), so ZXY Euler read back)
			var e: Vector3 = (f.parts[part] as Node3D).basis.orthonormalized().get_euler(EULER_ORDER_ZXY)
			var sg := -1.0 if part.ends_with("_r") else 1.0
			v = Vector3(rad_to_deg(e.z), rad_to_deg(e.x) * sg, rad_to_deg(e.y) * sg)
		for i in 3:
			var sb: SpinBox = _j_spins[part][i]
			sb.set_value_no_signal(snappedf(v[i], 0.1))
			sb.editable = not ik and not (part.begins_with("clavicle") and i == 2)
			sb.tooltip_text = why if ik else ""
	_loading = keep


func _target_text(t) -> String:
	if not t is Array or t.is_empty():
		return str(t)
	match t[0]:
		"clay":
			return "clay  %.2f fwd, %.2f left" % [t[1], t[2]]
		"at":
			return "point %s" % [t[1]]
		_:
			return "%s %s  %s°, h %s, out %s" % [t[0], t[1], t[2] if t.size() > 2 else 0,
				t[3] if t.size() > 3 else 0, t[4] if t.size() > 4 else 0.05]


func _on_spec_spin(field: String) -> void:
	if _loading or figs.is_empty():
		return
	_coalesce_undo()
	var v: float = _spec_spins[field].value
	if _is_scene():
		var id: String = body_ids[sel]
		var spot: Array = PairPoses.scene_spot(_e()["id"], id, StareDown.SPOTS[id])
		var at: Vector2 = spot[0]
		var yaw: float = spot[1]
		match field:
			"at_x": at.x = v
			"at_z": at.y = v
			"yaw": yaw = v
			"y":
				return
		PairPoses.set_scene_spot(_e()["id"], id, at, yaw)
	else:
		var se := _side_edit(sel)
		if field != "y" and not _pose()[sel].has("y"):
			_pin_y(sel, se, (figs[sel].pelvis as Node3D).position.y)
		match field:
			"at_x", "at_z":
				se["at"] = Vector2(_spec_spins["at_x"].value, _spec_spins["at_z"].value)
				_grip_rel(se, ["at"])
			"y":
				_pin_y(sel, se, v)
			_:
				se[field] = v
	_save_in = 0.4
	_fast = true
	_repose()
	if not _is_scene():
		var t := {}
		_feet_check(sel, t)
		if t.has("reach"):
			for eff in t["reach"]:
				_edit_reach(_side_edit(sel), _code_side(sel), eff, t["reach"][eff])
			_temp = {}
			_repose()


func _on_pose_spin(field: String) -> void:
	if _loading or _is_scene():
		return
	_coalesce_undo()
	var e := _entry_edit()
	if field == "view":
		e["view"] = _pose_spins["view"].value
	else:
		e["shift"] = Vector2(_pose_spins["shift_x"].value, _pose_spins["shift_z"].value)
	_save_in = 0.4
	_fast = true
	_repose()


func _on_j_spin(part: String) -> void:
	if _loading or figs.is_empty():
		return
	_coalesce_undo()
	var s: Array = _j_spins[part]
	var v := Vector3(s[0].value, s[1].value, s[2].value)
	if _is_scene():
		var pname: String = Poses.SCENE + body_ids[sel]
		var p: Dictionary = Poses.live.get(pname, {})
		_set_part(p, part, v)
		Poses.live[pname] = p
	else:
		var se := _side_edit(sel)
		if not _pose()[sel].has("y"):
			_pin_y(sel, se, (figs[sel].pelvis as Node3D).position.y)
		if not se.has("j"):
			se["j"] = {}
		se["j"][part] = v
		_mark_posed(se, part)
	_save_in = 0.4
	_fast = true
	_repose()


func _coalesce_undo() -> void:
	if _clock - _undo_at > 1.0:
		_push_undo()
	_undo_at = _clock


func _say(s: String) -> void:
	if _status:
		_status.text = s


func _titles() -> void:
	if _title == null:
		return
	var e := _e()
	var t: String = e["label"]
	if _is_grip():
		t = "Grip: %s  ·  A %s  vs  B %s (stone, %s)" % [GripPoses.LABELS[e["id"]], grip_pair[0], grip_pair[1], GripPoses.posture_of(e["id"])]
		var l: Dictionary = GripPoses.layers(e["id"])
		t += "   •  edited here" if l.has(_grip_key()) and not (l[_grip_key()].get("W", {}) as Dictionary).is_empty() else ""
		t += "" if _grip_key() == GripPoses.BASE else "   (edits: this pairing)"
	elif not _is_scene():
		for k in catalogue:
			if k["id"] == e["id"]:
				t = "%s  %s  ·  %s" % [str(k["id"]).capitalize(), k.get("kanji", ""), k.get("english", "")]
		var edited := not (PairPoses.all()["kimarite"].get(e["id"], {}) as Dictionary).is_empty()
		t += "   •  edited" if edited else ""
	elif PairPoses.all()["scenes"].has(e["id"]):
		t += "   •  moved"
	_title.text = t + "      %.0f° fov" % cam_fov


# ---------------------------------------------------------------------- the list

func _fill_list() -> void:
	_list.clear()
	_shown = []
	var f := _filter.text.strip_edges().to_lower() if _filter else ""
	var edits: Dictionary = PairPoses.all()["kimarite"]
	for i in entries.size():
		var e: Dictionary = entries[i]
		if f != "" and not str(e["label"]).to_lower().contains(f):
			continue
		var mark := ""
		if e["kind"] == "kimarite" and not (edits.get(e["id"], {}) as Dictionary).is_empty():
			mark = "  •"
		elif e["kind"] == "grip" and GripPoses.edited(e["id"]):
			mark = "  •"
		if _ref_files(e).size() > 0:
			mark += "  ▣"
		_list.add_item(str(e["label"]) + mark)
		_shown.append(i)
	_sync_list()


func _sync_list() -> void:
	if _list == null:
		return
	var i := _shown.find(entry)
	if i >= 0:
		_list.select(i)
		_list.ensure_current_is_visible()


func _step(d: int) -> void:
	if _shown.is_empty():
		return
	var i := _shown.find(entry)
	entry = _shown[(i + d + _shown.size()) % _shown.size()]
	ref_i = 0
	_show(true)


# ---------------------------------------------------------------------- reference photos

func _refs_dir(e: Dictionary) -> String:
	var root := ProjectSettings.globalize_path("res://").path_join("../references").simplify_path()
	return root.path_join({"kimarite": "kimarite", "grip": "grips"}.get(e["kind"], "scenes")).path_join(e["id"])


func _ref_files(e: Dictionary) -> Array:
	var out: Array = []
	var d := DirAccess.open(_refs_dir(e))
	if d == null:
		return out
	for f in d.get_files():
		if PHOTO_EXT.has(f.get_extension().to_lower()):
			out.append(_refs_dir(e).path_join(f))
	out.sort()
	return out


func _load_refs() -> void:
	_refs = _ref_files(_e())
	ref_i = clampi(ref_i, 0, maxi(0, _refs.size() - 1))
	_show_ref()


func _tex(path: String) -> Texture2D:
	if not _tex_cache.has(path):
		var img := Image.load_from_file(path)
		_tex_cache[path] = ImageTexture.create_from_image(img) if img != null and not img.is_empty() else null
	return _tex_cache[path]


func _show_ref() -> void:
	_ref_panel.visible = refs_on
	var tex: Texture2D = _tex(_refs[ref_i]) if not _refs.is_empty() else null
	_ref_thumb.texture = tex
	_ref_thumb.visible = tex != null
	var sz := Vector2(REF_W, 440) if _ref_big else Vector2(REF_W, 230)
	_ref_thumb.custom_minimum_size = sz
	if _refs.is_empty():
		_ref_name.text = "No photos yet: put some in\nreferences/%s/%s/" % ["kimarite" if not _is_scene() else "scenes", _e()["id"]]
	else:
		var has_view := FileAccess.file_exists(_refs[ref_i] + ".view.json")
		_ref_name.text = "%d / %d  %s%s" % [ref_i + 1, _refs.size(), _refs[ref_i].get_file(), "  (view saved)" if has_view else ""]
	var on := refs_on and overlay_on and tex != null
	_overlay.visible = on
	_overlay.texture = tex if on else null
	_overlay.modulate = Color(1, 1, 1, overlay_alpha)
	_ref_overlay_box.set_pressed_no_signal(overlay_on)
	_ref_alpha.set_value_no_signal(overlay_alpha)
	if on:
		_aspect.ratio = float(tex.get_width()) / float(tex.get_height())
		var v: String = _refs[ref_i] + ".view.json"
		if FileAccess.file_exists(v):
			var c = JSON.parse_string(FileAccess.get_file_as_string(v))
			if c is Dictionary:
				_set_cam_state(c)
	else:
		_fit_aspect()
	_titles()


func _fit_aspect() -> void:
	if _aspect and not _overlay.visible and _aspect.get_parent() is Control:
		var s: Vector2 = (_aspect.get_parent() as Control).size
		if s.y > 1.0:
			_aspect.ratio = s.x / s.y


func _save_view() -> void:
	if _refs.is_empty():
		_say("no photo to save the view beside")
		return
	var f := FileAccess.open(_refs[ref_i] + ".view.json", FileAccess.WRITE)
	f.store_string(JSON.stringify(_cam_state(), "\t") + "\n")
	f.close()
	_show_ref()
	_say("saved the view beside %s" % _refs[ref_i].get_file())


func _open_refs_dir() -> void:
	var d := _refs_dir(_e())
	DirAccess.make_dir_recursive_absolute(d)
	OS.shell_open(d)


func _toggle_refs() -> void:
	refs_on = not refs_on
	_show_ref()


func _toggle_overlay() -> void:
	refs_on = true
	overlay_on = not overlay_on
	_show_ref()


func _step_ref(d: int) -> void:
	if _refs.is_empty():
		return
	ref_i = (ref_i + d + _refs.size()) % _refs.size()
	_show_ref()


# ---------------------------------------------------------------------- ui

func _build_ui() -> void:
	var bg := ColorRect.new()
	bg.color = Style.GRAY_1
	bg.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	add_child(bg)
	var row := HBoxContainer.new()
	row.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	row.add_theme_constant_override("separation", 0)
	add_child(row)

	# left: the entries
	var left := _panel(row, 250)
	var lv := VBoxContainer.new()
	lv.add_theme_constant_override("separation", 8)
	left.add_child(lv)
	lv.add_child(Style.label("Pair poses", 22))
	_button(lv, "← Wrestlers", func() -> void:
		visible = false
		back.emit())
	_filter = LineEdit.new()
	_filter.placeholder_text = "filter"
	_filter.text_changed.connect(func(_t: String) -> void: _fill_list())
	lv.add_child(_filter)
	_list = ItemList.new()
	_list.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_list.item_selected.connect(func(i: int) -> void:
		entry = _shown[i]
		ref_i = 0
		_show(true))
	lv.add_child(_list)
	var pr := VBoxContainer.new()
	_pair_row = pr
	lv.add_child(pr)
	pr.add_child(Style.label("Winner  /  loser", 13, Style.INK_SOFT, 700))
	var ids: Array = museum_bodies.keys()
	ids.sort()
	_pick_w = OptionButton.new()
	_pick_l = OptionButton.new()
	for id in ids:
		_pick_w.add_item(museum_bodies[id]["face"]["shikona"])
		_pick_l.add_item(museum_bodies[id]["face"]["shikona"])
	_pick_w.select(ids.find(pair[0]))
	_pick_l.select(ids.find(pair[1]))
	_pick_w.item_selected.connect(func(i: int) -> void:
		pair[0] = ids[i]
		_show())
	_pick_l.item_selected.connect(func(i: int) -> void:
		pair[1] = ids[i]
		_show())
	pr.add_child(_pick_w)
	pr.add_child(_pick_l)
	var gr := VBoxContainer.new()
	_grip_row = gr
	gr.visible = false
	lv.add_child(gr)
	if GripPoses.ready():
		gr.add_child(Style.label("A body  /  B body (stone)  /  B posture\n(the grip's, every pairing's)", 13, Style.INK_SOFT, 700))
		for k in ["a", "b", "posture"]:
			var ob := OptionButton.new()
			var opts: Array = GripPoses.postures if k == "posture" else GripPoses.body_ids()
			for o in opts:
				ob.add_item(str(o))
			var cur: String = "" if k == "posture" else grip_pair[0 if k == "a" else 1]
			ob.select(maxi(0, opts.find(cur)))
			ob.item_selected.connect(func(i: int) -> void:
				if k == "posture":
					# the grip's one posture, for every pairing (grip_poses.gd posture_of)
					if opts[i] == GripPoses.posture_of(_e()["id"]):
						return
					_push_undo()
					GripPoses.set_posture(_e()["id"], opts[i])
					PairPoses.save()
					_say("%s: B now %s for every pairing" % [_e()["id"], opts[i]])
				else:
					grip_pair[0 if k == "a" else 1] = opts[i]
					if GripPoses.LIKE_WITH_LIKE:          # (B the same body: GripPoses.pairs)
						grip_pair[1] = grip_pair[0]
						(_g_picks["b"] as OptionButton).select(i)
				_show())
			if k == "b" and GripPoses.LIKE_WITH_LIKE:
				ob.disabled = true
				ob.tooltip_text = "like with like for now: B is A's body (grip_poses.gd LIKE_WITH_LIKE)"
			gr.add_child(ob)
			_g_picks[k] = ob
		gr.add_child(Style.label("median / median edits the base every pairing\nstarts from; any other pairing edits its own layer", 11, Style.INK_SOFT, 600))
		_button(gr, "Check pairings", func() -> void: _check_pairings())
		_check_grid = GridContainer.new()
		_check_grid.add_theme_constant_override("h_separation", 2)
		_check_grid.add_theme_constant_override("v_separation", 2)
		gr.add_child(_check_grid)
		_button(gr, "Export grips for the lab", func() -> void: _grip_export())
	var snap := CheckBox.new()
	snap.text = "Snap hands / feet onto bodies"
	snap.button_pressed = snap_on
	snap.toggled.connect(func(on: bool) -> void: snap_on = on)
	lv.add_child(snap)
	var help := Style.label("↑ ↓ entry  ·  Tab winner / loser\nQ E turn 5°  ·  T move / rotate  ·  Ctrl+Z undo\nR photos  ·  O overlay  ·  [ ] photo\ndrag turn  ·  middle pan  ·  wheel\nCtrl+wheel lens  ·  Home view", 12, Style.INK_SOFT, 600)
	lv.add_child(help)

	# middle: the view
	var mid := VBoxContainer.new()
	mid.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	mid.add_theme_constant_override("separation", 6)
	row.add_child(mid)
	var head := MarginContainer.new()
	for side in ["left", "right", "top"]:
		head.add_theme_constant_override("margin_" + side, 14)
	mid.add_child(head)
	_title = Style.label("", 18)
	_title.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	head.add_child(_title)
	var stage := Control.new()
	stage.size_flags_vertical = Control.SIZE_EXPAND_FILL
	stage.clip_contents = true
	mid.add_child(stage)
	_aspect = AspectRatioContainer.new()
	_aspect.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	_aspect.stretch_mode = AspectRatioContainer.STRETCH_FIT
	stage.add_child(_aspect)
	stage.resized.connect(_fit_aspect)
	var frame := Control.new()
	_aspect.add_child(frame)
	_vpc = SubViewportContainer.new()
	_vpc.stretch = true
	_vpc.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	_vpc.mouse_filter = Control.MOUSE_FILTER_STOP
	_vpc.gui_input.connect(_on_input)
	frame.add_child(_vpc)
	_vp = SubViewport.new()
	_vp.own_world_3d = true
	_vp.msaa_3d = Viewport.MSAA_4X
	_vpc.add_child(_vp)
	_overlay = TextureRect.new()
	_overlay.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	_overlay.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	_overlay.stretch_mode = TextureRect.STRETCH_SCALE
	_overlay.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_overlay.visible = false
	frame.add_child(_overlay)
	_mode_btn = Button.new()
	_mode_btn.text = "✥ Move"
	_mode_btn.toggle_mode = true
	_mode_btn.tooltip_text = "T: move the balls, or turn a part with three rings"
	_mode_btn.focus_mode = Control.FOCUS_NONE
	_mode_btn.set_anchors_and_offsets_preset(Control.PRESET_TOP_RIGHT)
	_mode_btn.offset_left = -130
	_mode_btn.offset_right = -10
	_mode_btn.offset_top = 10
	_mode_btn.offset_bottom = 44
	_mode_btn.pressed.connect(func() -> void:
		_mode_btn.button_pressed = not _mode_btn.button_pressed     # (_toggle_rotate sets it)
		_toggle_rotate())
	frame.add_child(_mode_btn)
	_status = Style.label("", 13, Style.INK_SOFT, 600)
	var foot := MarginContainer.new()
	for side in ["left", "bottom"]:
		foot.add_theme_constant_override("margin_" + side, 14)
	foot.add_child(_status)
	mid.add_child(foot)

	# right: the selected wrestler
	var right := _panel(row, 380)
	var scroll := ScrollContainer.new()
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	right.add_child(scroll)
	var rv := VBoxContainer.new()
	rv.add_theme_constant_override("separation", 4)
	rv.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.add_child(rv)
	_build_ref_panel(rv)
	var sides := HBoxContainer.new()
	rv.add_child(sides)
	for s in SIDES:
		var b := Button.new()
		b.text = "Winner (blue)" if s == "W" else "Loser (lilac)"
		b.toggle_mode = true
		b.button_pressed = s == sel
		var ss: String = s
		b.pressed.connect(func() -> void: _select(ss))
		sides.add_child(b)
		_side_btns[s] = b
	var sg := GridContainer.new()
	sg.columns = 4
	rv.add_child(sg)
	for f in [["at_x", "at x", -3.0, 3.0, 0.005], ["at_z", "at z", -3.0, 3.0, 0.005], ["yaw", "yaw°", -360.0, 360.0, 1.0],
			["lean", "lean°", -120.0, 120.0, 1.0], ["roll", "roll°", -120.0, 120.0, 1.0], ["turn", "turn°", -120.0, 120.0, 1.0],
			["y", "pelvis y", -0.5, 2.5, 0.005]]:
		sg.add_child(Style.label(f[1], 13, Style.INK, 600))
		var sb := _spin(f[2], f[3], f[4])
		var field: String = f[0]
		sb.value_changed.connect(func(_v: float) -> void: _on_spec_spin(field))
		sg.add_child(sb)
		_spec_spins[field] = sb
	var pb := VBoxContainer.new()
	_pose_box = pb
	rv.add_child(pb)
	pb.add_child(Style.label("The pair", 15))
	var pg := GridContainer.new()
	pg.columns = 4
	pb.add_child(pg)
	for f in [["shift_x", "shift x", -3.0, 3.0, 0.01], ["shift_z", "shift z", -3.0, 3.0, 0.01], ["view", "view°", -360.0, 360.0, 1.0]]:
		pg.add_child(Style.label(f[1], 13, Style.INK, 600))
		var sb := _spin(f[2], f[3], f[4])
		var field: String = f[0]
		sb.value_changed.connect(func(_v: float) -> void: _on_pose_spin(field))
		pg.add_child(sb)
		_pose_spins[field] = sb
	rv.add_child(HSeparator.new())
	rv.add_child(Style.label("Reaches", 15))
	_reach_label = Style.label("", 12, Style.INK_SOFT, 600)
	_reach_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_reach_label.custom_minimum_size.x = 340
	rv.add_child(_reach_label)
	rv.add_child(HSeparator.new())
	rv.add_child(Style.label("Joints  (degrees)", 15))
	var jg := GridContainer.new()
	jg.columns = 4
	jg.add_theme_constant_override("h_separation", 4)
	rv.add_child(jg)
	jg.add_child(Control.new())
	for a in ["flex", "abduct", "twist"]:
		jg.add_child(Style.label(a, 12, Style.INK_SOFT, 700))
	for part in J_PARTS:
		var l := Style.label(part, 13, Style.INK, 600)
		l.custom_minimum_size.x = 92
		jg.add_child(l)
		var row_spins: Array = []
		for i in 3:
			var sb := _spin(-180.0, 180.0, 1.0)
			sb.custom_minimum_size.x = 80
			var pn: String = part
			sb.value_changed.connect(func(_v: float) -> void: _on_j_spin(pn))
			jg.add_child(sb)
			row_spins.append(sb)
		_j_spins[part] = row_spins
	rv.add_child(HSeparator.new())
	var br := HBoxContainer.new()
	rv.add_child(br)
	_button(br, "Undo", _undo_last)
	_button(br, "Revert", _revert)
	_button(br, "Copy", _copy)
	var note := Style.label("Edits save as you let go: data/pair_pose_edits.json (kimarite; scenes' spots), poses.gd (scenes' joints).", 12, Style.INK_SOFT, 600)
	note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	note.custom_minimum_size.x = 340
	rv.add_child(note)
	_fill_list()


## The reference photos' section, first in the right panel (`parent`), hidden until R / --refs:
## the view in the middle stays the poses'.
func _build_ref_panel(parent: Control) -> void:
	_ref_panel = VBoxContainer.new()
	_ref_panel.add_theme_constant_override("separation", 6)
	_ref_panel.visible = false
	parent.add_child(_ref_panel)
	var v := _ref_panel
	v.add_child(Style.label("Reference", 15))
	_ref_name = Style.label("", 12, Style.INK_SOFT, 600)
	v.add_child(_ref_name)
	_ref_thumb = TextureRect.new()
	_ref_thumb.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	_ref_thumb.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	_ref_thumb.custom_minimum_size = Vector2(REF_W, 230)
	_ref_thumb.mouse_filter = Control.MOUSE_FILTER_STOP
	_ref_thumb.tooltip_text = "click: taller / shorter"
	_ref_thumb.gui_input.connect(func(ev: InputEvent) -> void:
		if ev is InputEventMouseButton and ev.pressed and ev.button_index == MOUSE_BUTTON_LEFT:
			_ref_big = not _ref_big
			_show_ref())
	v.add_child(_ref_thumb)
	var nav := HBoxContainer.new()
	v.add_child(nav)
	_button(nav, "‹", func() -> void: _step_ref(-1))
	_button(nav, "›", func() -> void: _step_ref(1))
	_ref_overlay_box = CheckBox.new()
	_ref_overlay_box.text = "Overlay (O)"
	_ref_overlay_box.toggled.connect(func(on: bool) -> void:
		overlay_on = on
		_show_ref())
	nav.add_child(_ref_overlay_box)
	_ref_alpha = HSlider.new()
	_ref_alpha.min_value = 0.05
	_ref_alpha.max_value = 1.0
	_ref_alpha.step = 0.05
	_ref_alpha.custom_minimum_size.x = REF_W
	_ref_alpha.value_changed.connect(func(a: float) -> void:
		overlay_alpha = a
		if _overlay:
			_overlay.modulate = Color(1, 1, 1, a))
	v.add_child(_ref_alpha)
	var acts := HBoxContainer.new()
	v.add_child(acts)
	_button(acts, "Save view", _save_view)
	_button(acts, "Open folder", _open_refs_dir)
	v.add_child(HSeparator.new())


func _spin(lo: float, hi: float, step: float) -> SpinBox:
	var sb := SpinBox.new()
	sb.min_value = lo
	sb.max_value = hi
	sb.step = step
	sb.custom_minimum_size.x = 88
	sb.select_all_on_focus = true
	return sb


func _panel(parent: Control, w: float) -> PanelContainer:
	var p := PanelContainer.new()
	p.custom_minimum_size.x = w
	p.add_theme_stylebox_override("panel", Style.box(Style.PAPER, 0, Vector2(14, 14)))
	parent.add_child(p)
	return p


func _button(parent: Control, text: String, f: Callable) -> void:
	var b := Button.new()
	b.text = text
	b.pressed.connect(f)
	parent.add_child(b)


# ---------------------------------------------------------------------- loop

func _process(delta: float) -> void:
	if not visible:
		return
	_clock += delta
	if _pending != null and not _drag.is_empty():
		_drag_to(_pending)
		_pending = null
	if _save_in > 0.0:
		_save_in -= delta
		if _save_in <= 0.0:
			_fast = false
			_repose()
			if _is_scene():
				PairPoses.save()
				_save_poses()
			else:
				PairPoses.save()
			_load_panel()
			_titles()
	_audit_tick -= delta
	if _audit_tick <= 0.0:
		_audit_tick = 0.5
		if _is_grip() and _drag.is_empty() and _save_in <= 0.0 and _audit_stamp() != _audit_for:
			_refresh_audit()
	if shot != "":
		_shot_wait -= delta
		if _shot_wait <= 0.0:
			get_viewport().get_texture().get_image().save_png(shot)
			get_tree().quit()


func _unhandled_input(event: InputEvent) -> void:
	if not visible or not (event is InputEventKey and event.pressed and not event.echo):
		return
	if get_viewport().gui_get_focus_owner() is LineEdit:
		return
	match event.keycode:
		KEY_UP, KEY_DOWN:
			_step(1 if event.keycode == KEY_DOWN else -1)
		KEY_TAB:
			_select("L" if sel == "W" else "W")
		KEY_Q, KEY_E:
			_coalesce_undo()
			var yaw: float = _spec_spins["yaw"].value + (5.0 if event.keycode == KEY_Q else -5.0)
			_spec_spins["yaw"].value = yaw       # through _on_spec_spin
		KEY_T:
			_toggle_rotate()
		KEY_R:
			_toggle_refs()
		KEY_O:
			_toggle_overlay()
		KEY_BRACKETLEFT, KEY_BRACKETRIGHT:
			_step_ref(1 if event.keycode == KEY_BRACKETRIGHT else -1)
		KEY_Z:
			if not event.ctrl_pressed:
				return
			_undo_last()
		KEY_HOME:
			_home_view()
			_titles()
		KEY_ESCAPE:
			visible = false
			back.emit()
		_:
			return
	get_viewport().set_input_as_handled()
