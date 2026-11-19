extends RefCounted
## What a bout leaves on one wrestler's body: bruises and nosebleeds. One of
## these is the state; any number of views draw it (bruises.gd on a set of skin
## meshes, nosebleed.gd for the blood), so the wrestler in the ring and their
## stat-card portrait show the same marks. It saves to JSON and loads back, so
## the marks can outlast the bout (after-bout scenes).
##
## Bruises: patches of one flat colour (bruises.gd tone: the skin a fixed
## perceptual step darker, greyer and toward purple), their edges wobbled by
## low-detail noise (toon.gdshader), that merge where they overlap. Each is a sphere in its body part's
## frame (part names as in replay bodies, prefix dropped: "chest", "head",
## "forearm_l", ...); the skin shows the bruise wherever the sphere cuts it.
## Its radius runs from 1.5x a nipple (the lightest blow that bruises at all)
## to 1.5x a fist (a blow at the region's full-drain force), the same scale
## sumo/config.py HitConfig uses for stamina: bruise_force .. full_drain_*.
## None on the pelvis (the mawashi).
##
## Nosebleeds: nosebleed.gd's sources (paths and droplets), kept here so a view
## can draw them; only the nosebleed.gd that runs the sim changes them.

const R_MIN := 0.0255         # m: 1.5x a nipple (body_marks.gd NIPPLE_SIZE on a chest)
const R_MAX := 0.075          # m: 1.5x a fist
const NO_BRUISE := ["pelvis"] # parts that never bruise
# sumo/config.py HitConfig defaults, for replays recorded before impacts carried
# their own "bruise" size
const BRUISE_FORCE := 500.0
const FULL_DRAIN := {"head": 4000.0, "torso": 10000.0, "limb": 16000.0}

var t := 0.0                  # s, the nosebleed sim's clock
var bruises: Array = []       # {part, at: Vector3 (part frame), r: m, t: s}, oldest first
var blood: Array = []         # nosebleed.gd sources
var version := 0              # bumps whenever the bruises change, so views know to redraw


func clear() -> void:
	t = 0.0
	bruises.clear()
	blood.clear()
	version += 1


## A bruise on `part` at `at` (in that part's frame), sized by `k`: 0 the
## smallest blow that bruises, 1 a full-drain one. Returns false if that part
## doesn't bruise.
func bruise(part: String, at: Vector3, k: float, when: float) -> bool:
	if part in NO_BRUISE:
		return false
	bruises.append({"part": part, "at": at, "r": lerpf(R_MIN, R_MAX, clampf(k, 0.0, 1.0)), "t": when})
	version += 1
	return true


## The part a geom kind ("hand_l", "mawashi", "chest", ...) sits on.
static func part_of(kind: String) -> String:
	if kind == "mawashi":
		return "pelvis"
	if kind.begins_with("hand_"):
		return "forearm_" + kind.right(1)
	return kind


## Bruises from the impacts in a replay's "events" entry for one wrestler.
## `bodies`: the replay's body names (impacts name theirs by index).
func bruise_from_impacts(impacts: Array, bodies: Array, prefix: String) -> void:
	for imp in impacts:
		var body := int(imp.get("body", -1))
		if body < 0 or body >= bodies.size():
			continue
		var l: Array = imp["local"]
		bruise(str(bodies[body]).trim_prefix(prefix), Vector3(l[0], l[1], l[2]), impact_size(imp), float(imp["t"]))


## Bruises from a replay's outside "pushes" (training shoves) that were hard
## enough to leave one (those carry "hit" and "bruise"), on this wrestler's bodies.
func bruise_from_pushes(pushes: Array, bodies: Array, prefix: String) -> void:
	for p in pushes:
		var body := int(p.get("body", -1))
		if not p.has("hit") or body < 0 or body >= bodies.size() or not str(bodies[body]).begins_with(prefix):
			continue
		var h: Array = p["hit"]
		bruise(str(bodies[body]).trim_prefix(prefix), Vector3(h[0], h[1], h[2]), float(p["bruise"]), float(p["t0"]))
	bruises.sort_custom(func(a, b): return a["t"] < b["t"])


## How big a replay impact's bruise is, 0..1: its own "bruise" if it carries
## one (sumo/env.py), else from its peak force on HitConfig's default scale. An
## impact still going when the replay ended has neither: the smallest bruise
## (every impact is past bruise_force).
static func impact_size(imp: Dictionary) -> float:
	if imp.has("bruise"):
		return float(imp["bruise"])
	if not imp.has("peak"):
		return 0.0
	var full: float = FULL_DRAIN.get(str(imp.get("region", "torso")), FULL_DRAIN["torso"])
	return clampf((float(imp["peak"]) - BRUISE_FORCE) / (full - BRUISE_FORCE), 0.0, 1.0)


# ---------------------------------------------------------------------- saving

## Plain JSON: vectors as [x, y, z], packed arrays as lists.
func to_dict() -> Dictionary:
	return {"t": t, "bruises": _plain(bruises), "blood": _plain(blood)}


func from_dict(d: Dictionary) -> void:
	t = float(d.get("t", 0.0))
	bruises = []
	for b in d.get("bruises", []):
		bruises.append({"part": str(b["part"]), "at": _v3(b["at"]), "r": float(b["r"]), "t": float(b["t"])})
	blood = []
	for src in d.get("blood", []):
		var s: Dictionary = src.duplicate()
		s["side"] = int(s["side"])
		s["at"] = _v3(s["at"])
		s["nrm"] = _v3(s["nrm"])
		var p: Dictionary = s["path"]
		s["path"] = {"pos": _v3s(p["pos"]), "nrm": _v3s(p["nrm"]), "side": _v3s(p["side"]),
			"surf": PackedInt32Array(p["surf"]), "s": PackedFloat32Array(p["s"]), "air": p["air"]}
		var drops: Array = []
		for dr in s["drops"]:
			var e: Dictionary = dr.duplicate()
			e["k"] = int(e["k"])
			e["pass_t"] = PackedFloat32Array(e["pass_t"])
			e["pass_w"] = PackedFloat32Array(e["pass_w"])
			if e.has("free"):
				e["free"] = _v3(e["free"])
			drops.append(e)
		s["drops"] = drops
		blood.append(s)
	version += 1


func save(path: String) -> Error:
	var f := FileAccess.open(path, FileAccess.WRITE)
	if f == null:
		return FileAccess.get_open_error()
	f.store_string(JSON.stringify(to_dict()))
	return OK


func load_file(path: String) -> Error:
	var d = JSON.parse_string(FileAccess.get_file_as_string(path))
	if not d is Dictionary:
		return ERR_PARSE_ERROR
	from_dict(d)
	return OK


## `v` with every vector and packed array turned into plain lists.
static func _plain(v):
	match typeof(v):
		TYPE_VECTOR3:
			return [snappedf(v.x, 1e-5), snappedf(v.y, 1e-5), snappedf(v.z, 1e-5)]
		TYPE_DICTIONARY:
			var out := {}
			for k in v:
				out[k] = _plain(v[k])
			return out
		TYPE_ARRAY, TYPE_PACKED_VECTOR3_ARRAY:
			var out: Array = []
			for x in v:
				out.append(_plain(x))
			return out
		TYPE_PACKED_FLOAT32_ARRAY:
			var out: Array = []
			for x in v:
				out.append(snappedf(x, 1e-4))
			return out
		TYPE_PACKED_INT32_ARRAY:
			return Array(v)
		TYPE_FLOAT:
			return snappedf(v, 1e-5)
	return v


static func _v3(a: Array) -> Vector3:
	return Vector3(a[0], a[1], a[2])


static func _v3s(a: Array) -> PackedVector3Array:
	var out := PackedVector3Array()
	for x in a:
		out.append(_v3(x))
	return out
