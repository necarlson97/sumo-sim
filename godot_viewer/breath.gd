extends RefCounted
## One wrestler's breathing, for looks only (the simulated colliders never change):
## on each exhale the belly, and a little of the chest, thin front-to-back.
##
## The rate follows body stamina: a resting rate when fresh, rising toward
## hyperventilation as stamina runs out. Breaths are counted along the replay
## clock, so pause / step / restart all work.

const RATE_FRESH := 15.0       # breaths a minute at full stamina
const RATE_SPENT := 50.0       # ... at zero stamina
const DEPTH := {"abdomen": 0.08, "chest": 0.04}   # front/back shrink at full exhale

var dt := 0.02
var breaths := PackedFloat32Array()   # breaths taken by each frame
var parts: Array = []                 # [pivot, depth]: pivot's x axis is the body's forward


## `info`: the replay's "faces" entry ({} for old replays: full stamina throughout).
func setup(info: Dictionary, replay_dt: float, frame_count: int, pivots: Array) -> void:
	dt = replay_dt
	parts = pivots
	var stamina: Array = info.get("stamina", [])
	var rng := RandomNumberGenerator.new()
	rng.seed = hash(str(info.get("name", "")) + str(info.get("prefix", "")) + "breath")
	var n := rng.randf()      # don't breathe in step with the opponent
	for i in frame_count:
		breaths.append(n)
		var st: float = stamina[mini(i, stamina.size() - 1)] if not stamina.is_empty() else 1.0
		n += lerpf(RATE_SPENT, RATE_FRESH, clampf(st, 0.0, 1.0)) / 60.0 * dt


func update(t: float) -> void:
	var f := clampf(t / dt, 0.0, breaths.size() - 1)
	var i := int(f)
	var n := lerpf(breaths[i], breaths[mini(i + 1, breaths.size() - 1)], f - i)
	var out := 0.5 - 0.5 * cos(TAU * n)      # 0 full lungs, 1 fully exhaled
	for p in parts:
		(p[0] as Node3D).scale = Vector3(1.0 - p[1] * out, 1.0, 1.0)
