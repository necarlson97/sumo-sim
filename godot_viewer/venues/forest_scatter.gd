extends RefCounted
## Scattering plants over the ground (grass.gd, ferns.gd, moss.gd): seeded points
## in a ring round a part, thinned by a patch noise, kept off whatever another
## part of the venue says covers the ground (any part with ground_covered(xz):
## paving, tiers, tōrō, tree trunks, walls).

const Kit = preload("res://venues/forest_kit.gd")


## Points (this part's local x, z; y 0) in the ring `inner`..`outer` (m) at
## `density` per m², kept where the patch noise (scale `patch` 1/m) beats
## `threshold` (0: everywhere), off covered ground; each [Vector2 local xz,
## patch value 0..1].
static func points(part: Node3D, v: Node, inner: float, outer: float, density: float, patch: float,
		threshold: float, seed: int, square := false) -> Array:
	var covers: Array = []
	if v and "_part_list" in v:
		for p in v._part_list:
			if p != part and p.has_method("ground_covered"):
				covers.append(p)
	var rng := RandomNumberGenerator.new()
	rng.seed = seed * 92821 + 11
	var area := (4.0 if square else PI) * (outer * outer - inner * inner)
	var n := int(area * density)
	var out: Array = []
	var xf := part.global_transform
	for i in n:
		var p: Vector2
		if square:
			p = Vector2(rng.randf_range(-outer, outer), rng.randf_range(-outer, outer))
			if maxf(absf(p.x), absf(p.y)) < inner:
				continue
		else:
			var a := rng.randf() * TAU
			p = Vector2(cos(a), sin(a)) * sqrt(lerpf(inner * inner, outer * outer, rng.randf()))
		var w: Vector3 = xf * Vector3(p.x, 0, p.y)
		var nz := 1.0
		if threshold > 0.0:
			var q := Vector3(w.x, 0.0, w.z) * patch
			nz = Kit.noise3(q) * 0.7 + Kit.noise3(q * 2.3 + Vector3(5, 5, 5)) * 0.3
			if nz < threshold:
				continue
		var hit := false
		for c in covers:
			if c.ground_covered(Vector2(w.x, w.z)):
				hit = true
				break
		if not hit:
			out.append([p, nz])
	return out
