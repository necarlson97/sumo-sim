extends RefCounted
## Cameras that follow the wrestlers of a stage's replay (announcer_stage.gd
## makes a cam_<name> marker for each and moves it every frame, so `[cam: name]`
## eases to them like any marker).
##
##   equilateral_front / _back   level with the pair, to one side of the line
##                               between them (front: A on the left, B on the
##                               right; back: the other way round), at least
##                               EQ_MIN out
##   first_person_a / _b         from that wrestler's eyes, at the other
##   third_person_a / _b         behind and above that wrestler
##   over_shoulder_a / _b        behind that wrestler's right shoulder
##   eye_level_a / _b            facing that wrestler at their eye height, from
##                               beside the other
##   hip_level_a / _b            out from that wrestler's right hip, looking at the other
##   ground_level_a / _b         by that wrestler's right foot, looking up at the other
##
## Everything is a function of the replay clock (play_time): the points are
## tent-averaged over a short window of frames, so the cameras don't shake with
## every jolt, and scrubbing or rendering gives the same shot each time.

const WIN_HEAD := 0.08     # s either side averaged, for the eyes (close to the real head)
const WIN := 0.2           # ... for everything else
const EQ_MIN := 2.4        # m: the equilateral cameras' least distance from the pair
const KINDS := ["first_person", "third_person", "over_shoulder", "eye_level", "hip_level", "ground_level"]


static func names() -> Array:
	var out: Array = ["equilateral_front", "equilateral_back"]
	for k in KINDS:
		for w in ["a", "b"]:
			out.append("%s_%s" % [k, w])
	return out


## name -> [origin, target, fov] in the replay host's frame, or {} when the
## replay hasn't two wrestlers.
static func solve(host: Node) -> Dictionary:
	var frames: Array = host.frames
	if frames.is_empty():
		return {}
	var data: Dictionary = host.replay
	var bodies: Array = data["bodies"]
	if not (bodies.has("a_pelvis") and bodies.has("b_pelvis")):
		return {}
	var geoms := {}
	for g in data["geoms"]:
		geoms[g["name"]] = g
	var dt: float = host.dt
	var t := clampf(float(host.play_time), 0.0, (frames.size() - 1) * dt)
	var pt := {}
	for w in ["a", "b"]:
		pt[w] = {
			"head": _point(frames, dt, t, bodies.find(w + "_head"), _gpos(geoms, w + "_head"), WIN_HEAD),
			"chest": _point(frames, dt, t, bodies.find(w + "_chest"), _gpos(geoms, w + "_chest"), WIN),
			"pelvis": _point(frames, dt, t, bodies.find(w + "_pelvis"), Vector3.ZERO, WIN),
			"foot_r": _point(frames, dt, t, bodies.find(w + "_foot_r"), Vector3.ZERO, WIN),
		}
	var out := {}
	var ab := _flat(pt["b"]["pelvis"] - pt["a"]["pelvis"])
	var sep := ab.length()
	var d_ab := ab / sep if sep > 1e-3 else Vector3(0, 0, 1)
	var mid: Vector3 = 0.5 * (pt["a"]["pelvis"] + pt["b"]["pelvis"])
	var side := d_ab.cross(Vector3.UP)          # A's right: seen from there, A is on the left
	var dist := maxf(sep * sqrt(3.0) / 2.0, EQ_MIN)
	var look := Vector3(mid.x, 0.75, mid.z)
	out["equilateral_front"] = [Vector3(mid.x, 1.0, mid.z) + side * dist, look, 55.0]
	out["equilateral_back"] = [Vector3(mid.x, 1.0, mid.z) - side * dist, look, 55.0]
	for w in ["a", "b"]:
		var x: Dictionary = pt[w]
		var y: Dictionary = pt["b" if w == "a" else "a"]
		var d := d_ab if w == "a" else -d_ab        # toward the other
		var r := d.cross(Vector3.UP)                # this wrestler's right
		var their_face: Vector3 = (y["head"] as Vector3).lerp(y["chest"], 0.5)
		out["first_person_" + w] = [x["head"] + d * 0.17 + Vector3.UP * 0.03, their_face, 75.0]
		var p: Vector3 = x["pelvis"]
		out["third_person_" + w] = [p - d * 2.6 + Vector3.UP * 1.5,
			p.lerp(y["pelvis"], 0.5) + Vector3.UP * 0.3, 55.0]
		out["over_shoulder_" + w] = [x["head"] - d * 1.3 + r * 0.65 + Vector3.UP * 0.35, their_face, 50.0]
		var e: Vector3 = x["head"] + d * (sep + 1.4) + r * 1.1
		e.y = (x["head"] as Vector3).y
		out["eye_level_" + w] = [e, x["head"], 40.0]
		out["hip_level_" + w] = [p - d * 0.45 + r * 0.95, y["chest"], 60.0]
		var g: Vector3 = x["foot_r"] - d * 0.3 + r * 0.5
		g.y = 0.08
		out["ground_level_" + w] = [g, y["chest"], 70.0]
	return out


static func _gpos(geoms: Dictionary, name: String) -> Vector3:
	var g = geoms.get(name)
	return Vector3(g["pos"][0], g["pos"][1], g["pos"][2]) if g else Vector3.ZERO


static func _flat(v: Vector3) -> Vector3:
	return Vector3(v.x, 0.0, v.z)


## Body `k`'s local point `off` (host frame), tent-averaged over t +- win.
static func _point(frames: Array, dt: float, t: float, k: int, off: Vector3, win: float) -> Vector3:
	if k < 0:
		return Vector3.ZERO
	var i0 := maxi(int(floor((t - win) / dt)), 0)
	var i1 := mini(int(ceil((t + win) / dt)), frames.size() - 1)
	var sum := Vector3.ZERO
	var wsum := 0.0
	for i in range(i0, i1 + 1):
		var w := maxf(0.0, 1.0 - absf(i * dt - t) / win)
		if w <= 0.0:
			continue
		var f: Dictionary = frames[i]
		var p: Array = f["p"][k]
		var q: Array = f["q"][k]
		sum += w * (Transform3D(Basis(Quaternion(q[0], q[1], q[2], q[3])), Vector3(p[0], p[1], p[2])) * off)
		wsum += w
	if wsum <= 0.0:
		var f: Dictionary = frames[clampi(int(round(t / dt)), 0, frames.size() - 1)]
		var p: Array = f["p"][k]
		var q: Array = f["q"][k]
		return Transform3D(Basis(Quaternion(q[0], q[1], q[2], q[3])), Vector3(p[0], p[1], p[2])) * off
	return sum / wsum
