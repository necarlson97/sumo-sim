extends RefCounted
## Shared by the forest parts (Sunstone Hall: venues/parts/stone_tiers.gd,
## paving.gd, ruins.gd, toro.gd, camphor_trees.gd, grass.gd, ferns.gd, vines.gd,
## moss.gd):
##
##   stone_mat(v, ...)     old stone (stone.gdshader): cobbles, mossy where it faces up
##   foliage_mat(v, ...)   swaying plants (foliage.gdshader + foliage_outline.gdshader)
##   stone_block_into      wall stones: a 3D Voronoi of flat-faced, chamfered polyhedra
##   leaf_outline()        the forest's leaf, a rounded diamond
##   hash3 / noise3        look.gdshaderinc's hash and noise on the CPU
##   plan_stirs / stirs_at the thuds that push the plants about, for the shaders
##   clock(mats, t, stirs) sets every swaying material's clock
##
## Plant meshes carry their sway weights in vertex COLOR (r bend, g flutter,
## b phase: forest.gdshaderinc); the gust runs along the venue's `wind`.

const Style = preload("res://style.gd")
const VenueMesh = preload("res://venues/venue_mesh.gd")
const StoneShader = preload("res://venues/stone.gdshader")
const FoliageShader = preload("res://venues/foliage.gdshader")
const FoliageOutline = preload("res://venues/foliage_outline.gdshader")

const MAX_STIRS := 8           # keep in step with forest.gdshaderinc
const STIR_MIN := 2500.0       # N: a thud's smacking force that starts to stir the plants
const STIR_FULL := 9000.0      # ... and fully
const FOOT_SHARE := 0.35       # of a foot's thud that counts
const STIR_KEEP := 5.0         # s a stir is handed to the shaders after it lands


## Old stone in `role` (stone.gdshader), ink-outlined (`outline` m, 0: none; `soften`: line_color()'s).
## `cobble`: the cobbles' size (0: a smooth stone); `moss`: moss_amount.
## The ink line's colour for a surface filled with `fill`: darkened, leaning to
## the venue's ink, then `soften` (0..1) of the way back to the fill itself, so
## a part can ask for a quieter line (1: the line vanishes into its fill).
static func line_color(v: Node, fill: Color, soften := 0.0) -> Color:
	return fill.darkened(0.35).lerp(v.ink(), 0.25).lerp(fill, clampf(soften, 0.0, 1.0))


static func stone_mat(v: Node, role := "stone", cobble := 0.0, moss := 0.5, outline := 0.012, soften := 0.0) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = StoneShader
	var c: Color = v.tone(role)
	m.set_shader_parameter("albedo", c)
	m.set_shader_parameter("joint_color", v.tone(role + "_joint") if _has(v, role + "_joint") else c.darkened(0.12))
	m.set_shader_parameter("moss", v.tone("moss"))
	m.set_shader_parameter("moss_light", v.tone("moss_light"))
	m.set_shader_parameter("shade", Style.SHADE)
	m.set_shader_parameter("cobble", cobble)
	m.set_shader_parameter("moss_amount", moss)
	m.set_shader_parameter("moss_floor", v.floor_y() if v.has_method("floor_y") else -0.5)
	if outline > 0.0:
		var o := ShaderMaterial.new()
		o.shader = Style.shader("outline")
		o.set_shader_parameter("color", line_color(v, c, soften))
		o.set_shader_parameter("width", outline)
		m.next_pass = o
	return m


static func _has(v: Node, role: String) -> bool:
	return v.ROLES.has(role) or v.roles.has(role)


## A swaying plant material (foliage.gdshader) in `role`, its tip past `tip_at`
## (UV.y) in `tip_role`; `outline` > 0 adds a swaying ink outline (`soften`: line_color()'s). `sway`
## overrides forest.gdshaderinc's uniforms (gust, flutter, ...).
static func foliage_mat(v: Node, role: String, tip_role := "", tip_at := 2.0, outline := 0.0, sway := {}, soften := 0.0) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = FoliageShader
	var c: Color = v.tone(role)
	m.set_shader_parameter("albedo", c)
	m.set_shader_parameter("tip", v.tone(tip_role) if tip_role != "" else c)
	m.set_shader_parameter("tip_at", tip_at)
	m.set_shader_parameter("shade", Style.SHADE)
	var w: Vector2 = v.wind if "wind" in v else Vector2.ZERO
	var wd := w.normalized() if w.length() > 1e-4 else Vector2(1, 0)
	m.set_shader_parameter("wind_dir", wd)
	for k in sway:
		m.set_shader_parameter(k, sway[k])
	if outline > 0.0:
		var o := ShaderMaterial.new()
		o.shader = FoliageOutline
		o.set_shader_parameter("color", line_color(v, c, soften))
		o.set_shader_parameter("width", outline)
		o.set_shader_parameter("wind_dir", wd)
		for k in sway:
			o.set_shader_parameter(k, sway[k])
		m.next_pass = o
	return m


## Every material in `mats` (and its outline pass) on the clock: `now` and the stirs.
static func clock(mats: Array, t: float, stirs: Array) -> void:
	var arr := stirs.duplicate()
	var n := arr.size()
	while arr.size() < MAX_STIRS:
		arr.append(Vector4(0, 0, -1e6, 0))
	for m in mats:
		var mm: ShaderMaterial = m
		while mm:
			mm.set_shader_parameter("now", t)
			mm.set_shader_parameter("stirs", arr)
			mm.set_shader_parameter("stir_n", n)
			mm = mm.next_pass as ShaderMaterial


## The replay's thuds (and the bout-ending touch) as stirs: [t, x, z, strength],
## by t (venue.gd plan()'s thuds and win).
static func plan_stirs(thuds: Array, win: Dictionary) -> Array:
	var out: Array = []
	for th in thuds:
		var smack := float(th["smack"]) * (FOOT_SHARE if str(th.get("part", "")).begins_with("foot") else 1.0)
		var s := clampf((smack - STIR_MIN) / (STIR_FULL - STIR_MIN), 0.0, 1.0)
		if s <= 0.0:
			continue
		var a: Array = th["at"]
		out.append([float(th["t"]), float(a[0]), float(a[2]), s])
	if not win.is_empty():
		var at: Vector3 = win["at"]
		out.append([float(win["t"]), at.x, at.z, 1.0])
	out.sort_custom(func(a, b): return a[0] < b[0])
	return out


## The stirs still swinging at `t` (the latest MAX_STIRS), as the shaders take them.
static func stirs_at(stirs: Array, t: float) -> Array:
	var list: Array = []
	for s in stirs:
		if s[0] > t:
			break
		if t - s[0] < STIR_KEEP:
			list.append(Vector4(s[1], s[2], s[0], s[3]))
	if list.size() > MAX_STIRS:
		list = list.slice(list.size() - MAX_STIRS)
	return list


## `mesh` with every triangle flat-shaded (a few-sided lathe: a tōrō's square
## roof), for crisp facets; pair it with VenueMesh.hull_outline().
static func flat(mesh: Mesh) -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for s in mesh.get_surface_count():
		var arr := mesh.surface_get_arrays(s)
		var pos: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
		var nor: PackedVector3Array = arr[Mesh.ARRAY_NORMAL] if arr[Mesh.ARRAY_NORMAL] != null else PackedVector3Array()
		var idx = arr[Mesh.ARRAY_INDEX]
		var order: Array = Array(idx) if idx is PackedInt32Array and idx.size() > 0 else range(pos.size())
		for k in range(0, order.size(), 3):
			var a := pos[order[k]]
			var b := pos[order[k + 1]]
			var c := pos[order[k + 2]]
			var n := (c - a).cross(b - a)
			if n.length() < 1e-9:
				continue
			n = n.normalized()
			if nor.size() == pos.size() and n.dot(nor[order[k]] + nor[order[k + 1]] + nor[order[k + 2]]) < 0.0:
				n = -n
			VenueMesh.tri(st, a, b, c, n)
	return st.commit()


# ------------------------------------------------------ stones in mortar

## The part of `poly` on the near side of the line through `at` with normal `n`.
static func clip_half(poly: PackedVector2Array, at: Vector2, n: Vector2) -> PackedVector2Array:
	var out := PackedVector2Array()
	var m := poly.size()
	for i in m:
		var a := poly[i]
		var b := poly[(i + 1) % m]
		var da := (a - at).dot(n)
		var db := (b - at).dot(n)
		if da <= 0.0:
			out.append(a)
		if (da < 0.0) != (db < 0.0) and absf(da - db) > 1e-9:
			out.append(a + (b - a) * (da / (da - db)))
	return out


## `poly` with each corner rounded off (`steps` + 1 points on a curve, `r` m
## back along each edge, never more than 0.45 of it).
static func round_corners(poly: PackedVector2Array, r: float, steps := 2) -> PackedVector2Array:
	var out := PackedVector2Array()
	var m := poly.size()
	for i in m:
		var p := poly[i]
		var a := poly[(i - 1 + m) % m]
		var b := poly[(i + 1) % m]
		var pa := p + (a - p).normalized() * minf(r, (a - p).length() * 0.45)
		var pb := p + (b - p).normalized() * minf(r, (b - p).length() * 0.45)
		for k in steps + 1:
			var t := float(k) / steps
			out.append(pa.lerp(p, t).lerp(p.lerp(pb, t), t))
	return out


## The forest's leaf: a diamond with every corner well rounded, 1 long (its
## base at the origin, its tip at +y), 0.6 wide at 0.4 along. vines.gd and
## falling_leaves.gd draw it as a fan from `LEAF_MID`.
const LEAF_MID := Vector2(0.0, 0.42)
static func leaf_outline() -> PackedVector2Array:
	return round_corners(PackedVector2Array([Vector2(0, 0), Vector2(0.3, 0.4), Vector2(0, 1), Vector2(-0.3, 0.4)]), 0.16, 5)


## Stones filling the box `lo`..`hi` (its faces the stones' outer faces) into
## `st` (flat-shaded, hard-edged, COLOR.r their tone; pair with an outline): a
## 3D Voronoi of seeds about `cell` m apart (x, y, z; courses staggered), so
## one stone happily wraps an edge or a corner. Each stone is the exact convex
## polyhedron of its cell cut by the box, shrunk by `gap` from its neighbours,
## every edge then cut by a small `chamfer` (m) like the pavers' corners.
static func stone_block_into(st: SurfaceTool, lo: Vector3, hi: Vector3, cell: Vector3, gap: float, chamfer: float,
		rng: RandomNumberGenerator) -> void:
	var size := hi - lo
	var n := Vector3i(maxi(roundi(size.x / cell.x), 1), maxi(roundi(size.y / cell.y), 1), maxi(roundi(size.z / cell.z), 1))
	var step := Vector3(size.x / n.x, size.y / n.y, size.z / n.z)
	var seeds: Array = []
	for j in n.y:
		for i in n.x + (1 if j % 2 == 1 else 0):
			for l in n.z:
				var f := Vector3(i + rng.randf_range(0.2, 0.8) - (0.5 if j % 2 == 1 else 0.0), j + rng.randf_range(0.3, 0.7), l + rng.randf_range(0.25, 0.75))
				var p := lo + f * step
				p.x = clampf(p.x, lo.x + 0.04, hi.x - 0.04)
				seeds.append(p)
	var box := _box_faces(lo, hi)
	var reach := 2.2 * maxf(step.x, maxf(step.y, step.z))
	for si in seeds.size():
		var c: Vector3 = seeds[si]
		var faces: Array = box.duplicate(true)
		for oi in seeds.size():
			if oi == si:
				continue
			var o: Vector3 = seeds[oi]
			if c.distance_to(o) > reach:
				continue
			var nn := (o - c).normalized()
			faces = _clip_solid(faces, nn, nn.dot((c + o) * 0.5) - gap * 0.5)
			if faces.size() < 4:
				break
		if faces.size() < 4:
			continue
		if chamfer > 0.0:
			for pl in _edge_planes(faces, chamfer):
				faces = _clip_solid(faces, pl[0], pl[1])
		st.set_color(Color(rng.randf(), 0, 0))
		for f in faces:
			var poly: PackedVector3Array = f[0]
			for k in range(1, poly.size() - 1):
				VenueMesh.tri(st, poly[0], poly[k], poly[k + 1], f[1])


## The six faces of a box, as _clip_solid's [polygon, outward normal].
static func _box_faces(lo: Vector3, hi: Vector3) -> Array:
	var c := [Vector3(lo.x, lo.y, lo.z), Vector3(hi.x, lo.y, lo.z), Vector3(hi.x, hi.y, lo.z), Vector3(lo.x, hi.y, lo.z),
		Vector3(lo.x, lo.y, hi.z), Vector3(hi.x, lo.y, hi.z), Vector3(hi.x, hi.y, hi.z), Vector3(lo.x, hi.y, hi.z)]
	var q := [[[0, 3, 2, 1], Vector3.FORWARD], [[4, 5, 6, 7], Vector3.BACK], [[0, 4, 7, 3], Vector3.LEFT],
		[[1, 2, 6, 5], Vector3.RIGHT], [[0, 1, 5, 4], Vector3.DOWN], [[3, 7, 6, 2], Vector3.UP]]
	var out: Array = []
	for f in q:
		var poly := PackedVector3Array()
		for id in f[0]:
			poly.append(c[id])
		out.append([poly, f[1]])
	return out


## A convex solid (faces: [polygon, outward normal]) cut by the plane n.x = d,
## keeping n.x <= d, the cut closed by a new face.
static func _clip_solid(faces: Array, n: Vector3, d: float) -> Array:
	var out: Array = []
	var cut := PackedVector3Array()
	for f in faces:
		var poly: PackedVector3Array = f[0]
		var res := PackedVector3Array()
		var m := poly.size()
		for i in m:
			var a := poly[i]
			var b := poly[(i + 1) % m]
			var da := n.dot(a) - d
			var db := n.dot(b) - d
			if da <= 0.0:
				res.append(a)
			if (da < 0.0) != (db < 0.0) and absf(da - db) > 1e-9:
				var p := a + (b - a) * (da / (da - db))
				res.append(p)
				cut.append(p)
		if res.size() >= 3:
			out.append([res, f[1]])
	if cut.size() >= 3:
		var mid := Vector3.ZERO
		for p in cut:
			mid += p
		mid /= cut.size()
		var u := n.cross(Vector3.UP if absf(n.y) < 0.9 else Vector3.RIGHT).normalized()
		var w := n.cross(u)
		var pts: Array = []
		for p in cut:
			var dup := false
			for q in pts:
				if (q as Vector3).distance_squared_to(p) < 1e-10:
					dup = true
					break
			if not dup:
				pts.append(p)
		if pts.size() >= 3:
			pts.sort_custom(func(a, b): return atan2((a - mid).dot(w), (a - mid).dot(u)) < atan2((b - mid).dot(w), (b - mid).dot(u)))
			out.append([PackedVector3Array(pts), n])
	return out


## Planes cutting `amount` (m, about) off every edge of a convex solid: for each
## two faces sharing an edge, the plane along it whose normal halves theirs.
static func _edge_planes(faces: Array, amount: float) -> Array:
	var out: Array = []
	for i in faces.size():
		var pi: PackedVector3Array = faces[i][0]
		for j in range(i + 1, faces.size()):
			var ni: Vector3 = faces[i][1]
			var nj: Vector3 = faces[j][1]
			if ni.dot(nj) > 0.98:
				continue
			var shared: Array = []
			for a in pi:
				for b in (faces[j][0] as PackedVector3Array):
					if a.distance_squared_to(b) < 1e-8:
						shared.append(a)
						break
			if shared.size() < 2:
				continue
			var ne := (ni + nj).normalized()
			var e := ne.dot(shared[0])
			out.append([ne, e - amount * 0.5 * sqrt(maxf(1.0 - ni.dot(nj), 0.0) * 0.5) * 2.0])
	return out


# ---------------------------------------------- look.gdshaderinc's noise

static func _fract(x: float) -> float:
	return x - floor(x)


## look.gdshaderinc's look_hash.
static func hash3(p: Vector3) -> float:
	p = Vector3(_fract(p.x * 0.1031), _fract(p.y * 0.1031), _fract(p.z * 0.1031))
	var d := p.dot(Vector3(p.z + 31.32, p.y + 31.32, p.x + 31.32))
	p += Vector3(d, d, d)
	return _fract((p.x + p.y) * p.z)


## look.gdshaderinc's look_noise.
static func noise3(p: Vector3) -> float:
	var i := p.floor()
	var f := p - i
	f = f * f * (Vector3(3, 3, 3) - 2.0 * f)
	var a := lerpf(hash3(i), hash3(i + Vector3(1, 0, 0)), f.x)
	var b := lerpf(hash3(i + Vector3(0, 1, 0)), hash3(i + Vector3(1, 1, 0)), f.x)
	var c := lerpf(hash3(i + Vector3(0, 0, 1)), hash3(i + Vector3(1, 0, 1)), f.x)
	var d := lerpf(hash3(i + Vector3(0, 1, 1)), hash3(i + Vector3(1, 1, 1)), f.x)
	return lerpf(lerpf(a, b, f.y), lerpf(c, d, f.y), f.z)
