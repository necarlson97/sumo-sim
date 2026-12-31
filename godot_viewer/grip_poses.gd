extends RefCounted
## The grip rung's poses (docs/grip_rung.md), edited in the pose library's Pairs tab (pair_editor.gd "Grip"
## entries): per grip, A's pose against the stone B, as data/pair_pose_edits.json's "grips":
##
##   {GRIP: {"median:median": {"W": spec edit, "view": deg}, "tiny:giant": {"W": spec edit}, ...}}
##
## "median:median" is the base every pairing starts from; a pairing's layer (A body : B body) is laid over it
## (PairPoses.overlay: dictionaries merge, a null deletes), and the code's CODE under both.
##
## Each grip has one posture of the stone B, the one that invites it (the user, 2026-12-30: "the head-hook grip
## only works if the dummy is leaning forward"), the same for every pairing: the file's "grip_postures", set by
## the Pairs tab's posture picker; first picked (2026-12-30) from the reach lab's scripted grips (runs/reach_lab/
## grips2, grips_in3, hooks2: the posture with the most firm holds) and, for the head hook, the user's lean.
## The rung draws B in it (with jitter round it), so B's posture shows when a grip is worth trying, and no
## episode asks for a grip B's posture rules out.
##
## A spec is posed_wrestler.gd's, but stored relative to the bodies so it fits any pairing:
##   "at"  Vector2(gap, left): the gap between the two bellies' fronts (m) and A's offset to its own right (z)
##   "y"   A's pelvis height (if fixed) as a share of its standing pelvis height
## pose() turns them into the pairing's metres: B stands at the origin facing -x (yaw 180), A at -x facing +x.
##
## The bodies (roster.eval_bodies) and the stone B's frames come from scripts/grip_poses.py --build.

const PairPoses = preload("res://pair_poses.gd")

const BODIES := "../data/grip_bodies.json"
const STONES := "../data/grip_stones.json"
const SOLVED := "../data/grip_poses_solved.json"
const BASE := "median:median"
const GRIPS := ["belt_any", "belt_lift", "wrists_each", "wrist_two", "hug", "hook_head", "hook_chest", "hook_pelvis"]
const LABELS := {
	"belt_any": "belt anywhere", "belt_lift": "belt, lift spots", "wrists_each": "a wrist each",
	"wrist_two": "both on one wrist", "hug": "hug behind", "hook_head": "hook behind the head",
	"hook_chest": "hook the shoulder blades", "hook_pelvis": "hook the belt's rear",
}
## Where each grip starts before any edit (median against median). Reaches are posed_wrestler.gd targets on
## B ("opp", part, angle°, height, out): angle 0 B's front, 180 its back, -90 B's right (A's left hand's side);
## on a capsule lying sideways (mawashi, chest) the angle runs round it from the front toward its ends.
const CODE := {
	"belt_any": {"W": {"at": Vector2(0.10, 0.0), "lean": 12.0, "reach": {
		"hand_l": ["opp", "mawashi", -75.0, 0.0, 0.0], "hand_r": ["opp", "mawashi", 75.0, 0.0, 0.0]}}},
	"belt_lift": {"W": {"at": Vector2(0.02, 0.0), "lean": 18.0, "reach": {
		"hand_l": ["opp", "mawashi", -135.0, 0.3, 0.0], "hand_r": ["opp", "mawashi", 135.0, 0.3, 0.0]}}},
	"wrists_each": {"W": {"at": Vector2(0.30, 0.0), "lean": 8.0, "reach": {
		"hand_l": ["opp", "forearm_r", 0.0, -0.6, 0.0], "hand_r": ["opp", "forearm_l", 0.0, -0.6, 0.0]}}},
	"wrist_two": {"W": {"at": Vector2(0.30, 0.0), "lean": 8.0, "reach": {
		"hand_l": ["opp", "forearm_r", 90.0, -0.6, 0.0], "hand_r": ["opp", "forearm_r", -90.0, -0.2, 0.0]}}},
	"hug": {"W": {"at": Vector2(0.0, 0.0), "lean": 12.0, "reach": {
		"hand_l": ["opp", "abdomen", -150.0, 0.2, 0.0], "hand_r": ["opp", "abdomen", 150.0, 0.2, 0.0]}}},
	"hook_head": {"W": {"at": Vector2(0.10, 0.0), "lean": 5.0, "reach": {
		"hand_l": ["opp", "head", -160.0, -0.3, 0.0], "hand_r": ["opp", "head", 160.0, -0.3, 0.0]}}},
	"hook_chest": {"W": {"at": Vector2(0.05, 0.0), "lean": 10.0, "reach": {
		"hand_l": ["opp", "chest", -155.0, -0.3, 0.0], "hand_r": ["opp", "chest", 155.0, -0.3, 0.0]}}},
	"hook_pelvis": {"W": {"at": Vector2(0.02, 0.0), "lean": 18.0, "reach": {
		"hand_l": ["opp", "mawashi", -165.0, 0.0, 0.0], "hand_r": ["opp", "mawashi", 165.0, 0.0, 0.0]}}},
}

static var bodies = null      # body id -> museum_bodies.py entry + "grip" {front, pelvis_y, ...}
static var stones = null      # body id -> posture -> {part: [x, y, z, qx, qy, qz, qw]}
static var postures: Array = []


static func _read(rel: String):
	var path := ProjectSettings.globalize_path("res://").path_join(rel).simplify_path()
	if not FileAccess.file_exists(path):
		return null
	return JSON.parse_string(FileAccess.get_file_as_string(path))


## False (and a warning) until scripts/grip_poses.py --build has run.
static func ready() -> bool:
	if bodies == null:
		var b = _read(BODIES)
		var s = _read(STONES)
		if not (b is Dictionary and s is Dictionary):
			push_warning("grip_poses: run scripts/grip_poses.py --build first")
			return false
		bodies = b["wrestlers"]
		stones = s["stones"]
		postures = s["postures"]
	return true


static func body_ids() -> Array:
	return ["median", "giant", "tiny", "tall_light", "short_heavy"].filter(func(k): return bodies.has(k))


## Like with like for now (2026-12-31): A and B the same body, 5 pairings a grip rather than 25 (posing every body
## against every other proved too much); median : median is still the base the others are layered on.
const LIKE_WITH_LIKE := true


## The pairings a grip is posed, checked and exported for: [[A, B], ..].
static func pairs() -> Array:
	var out: Array = []
	for a in body_ids():
		for b in body_ids():
			if a == b or not LIKE_WITH_LIKE:
				out.append([a, b])
	return out


static func key(a: String, b: String) -> String:
	return a + ":" + b


## Grip `grip`'s layers (a live dictionary: pairing key -> edit).
static func layers(grip: String) -> Dictionary:
	var g: Dictionary = PairPoses.all()["grips"]
	if not g.has(grip):
		g[grip] = {}
	return g[grip]


## The live edit of one layer ({"W": {...}} made if missing).
static func layer(grip: String, k: String) -> Dictionary:
	var l := layers(grip)
	if not l.has(k):
		l[k] = {}
	if not l[k].has("W"):
		l[k]["W"] = {}
	return l[k]


## The relative pose under layer `upto` (the code, then the base, then the pairing up to but not including
## `upto` when `below`): what an edit in that layer is laid over.
static func rel_pose(grip: String, k: String, below := false) -> Dictionary:
	var p: Dictionary = CODE.get(grip, {"W": {}}).duplicate(true)
	var l := layers(grip)
	var chain: Array = [BASE] if k == BASE else [BASE, k]
	if below:
		chain.pop_back()
	for c in chain:
		if l.has(c):
			p = PairPoses.overlay(p, l[c])
	return p


## The stone B's posture for `grip`.
static func posture_of(grip: String) -> String:
	return str((PairPoses.all()["grip_postures"] as Dictionary).get(grip, "own"))


static func set_posture(grip: String, posture: String) -> void:
	PairPoses.all()["grip_postures"][grip] = posture


static func front(id: String) -> float:
	return float(bodies[id]["grip"]["front"])


static func pelvis_y(id: String) -> float:
	return float(bodies[id]["grip"]["pelvis_y"])


## A side spec relative -> metres for pairing a : b (in place).
static func to_abs(sp: Dictionary, a: String, b: String) -> Dictionary:
	var at: Vector2 = sp.get("at", Vector2.ZERO)
	sp["at"] = Vector2(-(at.x + front(a) + front(b)), at.y)
	if sp.has("y"):
		sp["y"] = float(sp["y"]) * pelvis_y(a)
	return sp


## An edit's "at" / "y" written in metres (a drag, a spin box) -> relative (in place). Only `keys`: the ones just
## written (the others are relative already, and converting them again moved A).
static func to_rel(se: Dictionary, a: String, b: String, keys := ["at", "y"]) -> void:
	if "at" in keys and se.get("at") is Vector2:
		var at: Vector2 = se["at"]
		se["at"] = Vector2(snappedf(-at.x - front(a) - front(b), 0.001), snappedf(at.y, 0.001))
	if "y" in keys and se.get("y") is float:
		se["y"] = snappedf(float(se["y"]) / pelvis_y(a), 0.001)


## The pose for the Pairs tab's figures: "W" A in metres, "L" the stone B in the grip's posture (its frame).
static func pose(grip: String, a: String, b: String) -> Dictionary:
	var posture := posture_of(grip)
	var p := rel_pose(grip, key(a, b))
	p["W"] = to_abs((p["W"] as Dictionary).duplicate(true), a, b)
	# (no collarbone of the pose's own: the policy has none to set, the hand's reach carries it as the sim's does,
	# posed_wrestler.gd _girdle; a value stored before the shoulder ball went would hold it still)
	var j: Dictionary = (p["W"] as Dictionary).get("j", {})
	for k in ["clavicle", "clavicle_l", "clavicle_r"]:
		j.erase(k)
	var fr: Dictionary = stones[b].get(posture, stones[b].values()[0])
	p["L"] = {"at": Vector2.ZERO, "yaw": 180.0, "frame": fr}
	p["first"] = "L"
	return p


static func edited(grip: String) -> bool:
	for k in layers(grip):
		var l: Dictionary = layers(grip)[k]
		if not (l.get("W", {}) as Dictionary).is_empty() or l.size() > 1:
			return true
	return false
