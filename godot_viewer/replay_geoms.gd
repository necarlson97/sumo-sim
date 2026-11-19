extends RefCounted
## A replay's wrestler parts as capsules, for the visual-only things that get
## knocked by them (gyoji.gd, crowd.gd): the replay's geoms (in their body's
## frame) and its frames (each body's position and rotation).


## A geom as a capsule in its body's frame: {body, a, b, r}. Spheres are
## zero-length; boxes (feet) become a capsule along their long axis.
static func capsule(g: Dictionary) -> Dictionary:
	var size: Array = g["size"]
	var q: Array = g["quat"]
	var p: Array = g["pos"]
	var xf := Transform3D(Basis(Quaternion(q[0], q[1], q[2], q[3])), Vector3(p[0], p[1], p[2]))
	var r: float
	var half := Vector3.ZERO
	match str(g["type"]):
		"capsule":
			r = size[0]
			half = Vector3(0, maxf(float(size[1]) * 0.5 - r, 0.0), 0)
		"box":
			r = minf(size[1], size[2]) * 0.5
			half = Vector3(maxf(float(size[0]) * 0.5 - r, 0.0), 0, 0)
		_:
			r = size[0]
	return {"body": int(g["body"]), "a": xf * (-half), "b": xf * half, "r": r}


## Every wrestler (a body named *_pelvis): {prefix, pelvis (body index), geoms: [capsule()]}.
static func wrestlers(data: Dictionary) -> Array:
	var names: Array = data["bodies"]
	var out: Array = []
	for i in names.size():
		var name := str(names[i])
		if not name.ends_with("_pelvis"):
			continue
		var prefix := name.trim_suffix("pelvis")
		var geoms: Array = []
		for g in data.get("geoms", []):
			if str(g["name"]).begins_with(prefix):
				geoms.append(capsule(g))
		out.append({"prefix": prefix, "pelvis": i, "geoms": geoms})
	return out


## Where time t falls among the frames: [i0, i1, share of the way to i1].
static func frame_at(frames: Array, dt: float, t: float) -> Array:
	var f := clampf(t / dt, 0.0, float(frames.size() - 1))
	var i0 := int(floor(f))
	return [i0, mini(i0 + 1, frames.size() - 1), f - i0]


## Body k's transform between frames i0 and i1 (a of the way).
static func body_xf(frames: Array, k: int, i0: int, i1: int, a: float) -> Transform3D:
	var fa: Dictionary = frames[i0]
	var fb: Dictionary = frames[i1]
	var pa: Array = fa["p"][k]
	var pb: Array = fb["p"][k]
	var qa: Array = fa["q"][k]
	var qb: Array = fb["q"][k]
	var q := Quaternion(qa[0], qa[1], qa[2], qa[3]).slerp(Quaternion(qb[0], qb[1], qb[2], qb[3]), a)
	return Transform3D(Basis(q), Vector3(pa[0], pa[1], pa[2]).lerp(Vector3(pb[0], pb[1], pb[2]), a))


## Capsules `geoms` in the world at frame position `fr` (frame_at()): [[a, b, r]].
static func world(geoms: Array, frames: Array, fr: Array) -> Array:
	var out: Array = []
	var xfs := {}
	for g in geoms:
		var b: int = g["body"]
		if not xfs.has(b):
			xfs[b] = body_xf(frames, b, fr[0], fr[1], fr[2])
		var xf: Transform3D = xfs[b]
		out.append([xf * (g["a"] as Vector3), xf * (g["b"] as Vector3), g["r"]])
	return out
