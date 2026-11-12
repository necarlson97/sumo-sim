extends Node3D
## Nosebleeds: a hit near the middle of the face starts blood running from one
## or both nostrils, drawn as flat vector strokes on the skin (blood.gdshader).
##
## Each nostril is a source with a reservoir of droplets still to come; a hit
## tops it up in proportion to its strength, and the source lets droplets out at
## a rate that grows with what's left. A droplet swells at the nostril as a red
## dot, then runs down a fixed sinusoidal path over the skin, laying a trail
## behind it. It loses wetness (fresh red -> dried brick) with distance: fast
## over dry skin, slowly where an earlier droplet has already been. When it's
## dry it stops, a dried bead at the end of its trail. Every droplet from a
## source follows the same path, so each new one runs over the old blood and
## then a little further, and the stroke grows down the face, drips off the chin
## onto the chest and on down the belly. Trails dry with time as well.
##
## The path is built once per source, when it first bleeds, by walking downhill
## over the analytic colliders (head sphere, chest and abdomen capsules) with a
## sideways sine wobble. Where the head sinks into the chest the walk steps
## across; where the surface turns under (the chin) the drop falls straight
## down onto whatever is below. Points are kept in the frame of the node that
## carries each collider's mesh, so blood moves (and breathes) with the body.
##
## Driven by step(dt) on a fixed clock and drawn by redraw(), so a lab or a
## replay can fast-forward it deterministically.

const Style = preload("res://style.gd")

# where blood comes from: face frame in head radii (up, toward the wrestler's left)
const NOSE_UP := -0.13
const NOSTRIL_SIDE := 0.09
const NOSE_CONE := 35.0          # deg from the nose a blow may land and still bleed
const BOTH_WITHIN := 0.12        # head radii either side of the middle: both nostrils
const MIN_STRENGTH := 0.3        # weaker blows don't bleed
const DROPS_PER_STRENGTH := 10.0
const RATE_BASE := 0.5           # droplets a second while there's blood to come ...
const RATE_PER_DROP := 0.2       # ... plus this for each droplet still to come
const RATE_MAX := 3.0

# droplets: metres, seconds
const DROP_R := 0.0075           # a fresh droplet's radius, and its trail's half-width
const SOURCE_R := 0.008          # the spot at the nostril
const GROW := 0.35               # s a new droplet swells at the nostril before it runs
const SPEED := 0.05              # m/s while fresh; slows as it dries
const FALL := 1.0                # m/s dropping through the air
const DRY_SKIN := 1.0 / 0.05     # wetness lost per metre over dry skin
const DRY_BLOOD := 1.0 / 0.6     # ... over blood an earlier droplet laid
const DRY_TIME := 3.0                 # s for laid blood's wetness to fall to 1/e
const JITTER := 0.25             # a droplet's sideways offset from the path, in droplet radii

# path
const STEP := 0.002
const MAX_LEN := 0.9
const WAVE_AMP := 0.006
const WAVE_LEN := 0.07
const DRIP_NY := -0.6            # how far the surface faces down before a drop falls off it
const LIFT := 0.002              # m strokes float off the skin
const DISC_SEGS := 18

var surfaces: Array = []   # {node, xf (collider in node frame), r, half, mesh: ArrayMesh}
var sources: Array = []
var t := 0.0
var _mat: ShaderMaterial


## `w`: a posed_wrestler.gd (anything with `geoms`: kind -> [MeshInstance3D, replay geom]).
func setup(w) -> void:
	_mat = ShaderMaterial.new()
	_mat.shader = Style.shader("blood")
	_mat.set_shader_parameter("shade", Style.SHADE)
	_mat.render_priority = 2           # over the face art: blood runs over the lip
	for kind in ["head", "chest", "abdomen"]:
		if not w.geoms.has(kind):
			continue
		var mi: MeshInstance3D = w.geoms[kind][0]
		var g: Dictionary = w.geoms[kind][1]
		var r := float(g["size"][0])
		var s := {"node": mi.get_parent(), "xf": mi.transform, "r": r,
			"half": float(g["size"][1]) / 2.0 - r if g["type"] == "capsule" else 0.0}
		var inst := MeshInstance3D.new()
		s["mesh"] = ArrayMesh.new()
		inst.mesh = s["mesh"]
		inst.material_override = _mat
		inst.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		(s["node"] as Node3D).add_child(inst)
		surfaces.append(s)


func reset() -> void:
	sources.clear()
	t = 0.0
	redraw()


func drop_count() -> int:
	var n := 0
	for src in sources:
		n += src["drops"].size()
	return n


# ---------------------------------------------------------------------- hits

## A blow (see hit_fx.gd): bleeds if it lands on the head near the nose.
func on_hit(ev: Dictionary) -> void:
	if surfaces.is_empty() or ev.get("part") != "head" or float(ev["strength"]) < MIN_STRENGTH:
		return
	var head: Dictionary = surfaces[0]
	var local: Vector3 = (head["node"] as Node3D).global_transform.affine_inverse() * (ev["point"] as Vector3)
	var dir := ((head["xf"] as Transform3D).affine_inverse() * local).normalized()
	var ang := rad_to_deg(dir.angle_to(_face_dir(NOSE_UP, 0.0)))
	if ang > NOSE_CONE:
		return
	var amount := DROPS_PER_STRENGTH * float(ev["strength"]) * (1.0 - 0.5 * ang / NOSE_CONE)
	var lateral := -dir.z          # + toward the wrestler's left
	var sides := [-1, 1] if absf(lateral) < BOTH_WITHIN else [int(signf(lateral))]
	for side in sides:
		var src := _source(side)
		src["reservoir"] += amount / sides.size() * (1.2 if sides.size() == 2 else 1.0)
		src["accum"] = maxf(src["accum"], 1.0)


## A unit direction in the head sphere's frame: forward +x, up +y, left -z.
static func _face_dir(up: float, side: float) -> Vector3:
	return Vector3(sqrt(maxf(1.0 - up * up - side * side, 0.0)), up, -side)


func _source(side: int) -> Dictionary:
	for src in sources:
		if src["side"] == side:
			return src
	var head: Dictionary = surfaces[0]
	var local: Vector3 = (head["xf"] as Transform3D) * (_face_dir(NOSE_UP, side * NOSTRIL_SIDE) * float(head["r"]))
	var start: Vector3 = (head["node"] as Node3D).global_transform * local
	var phase := 0.6 + 0.35 * side                  # nostrils wobble together, a little out of step
	var src := {"side": side, "path": _build_path(start, phase), "reservoir": 0.0,
		"accum": 0.0, "drops": [], "last_spawn": -INF}
	sources.append(src)
	return src


# ---------------------------------------------------------------------- path

## Collider `i` in world space, as a segment a-b swept by radius r (a == b: a sphere).
func _world(i: int) -> Dictionary:
	var s: Dictionary = surfaces[i]
	var xf: Transform3D = (s["node"] as Node3D).global_transform * (s["xf"] as Transform3D)
	var axis := xf.basis.y.normalized() * float(s["half"])
	return {"a": xf.origin - axis, "b": xf.origin + axis, "r": s["r"]}


static func _closest(ws: Dictionary, p: Vector3) -> Vector3:
	var a: Vector3 = ws["a"]
	var ab: Vector3 = ws["b"] - a
	var l2 := ab.length_squared()
	if l2 < 1e-10:
		return a
	return a + ab * clampf((p - a).dot(ab) / l2, 0.0, 1.0)


static func _sdf(ws: Dictionary, p: Vector3) -> float:
	return p.distance_to(_closest(ws, p)) - float(ws["r"])


static func _normal(ws: Dictionary, p: Vector3) -> Vector3:
	return (p - _closest(ws, p)).normalized()


static func _project(ws: Dictionary, p: Vector3) -> Vector3:
	var q := _closest(ws, p)
	return q + (p - q).normalized() * float(ws["r"])


## Walk downhill from `start` (world, on the head) and return the path in each
## point's collider-node frame: pos / nrm / side (unit, across the stroke) /
## surf (collider index) / air (the step arriving here is a fall) / s (distance).
func _build_path(start: Vector3, phase: float) -> Dictionary:
	var ws: Array = []
	for i in surfaces.size():
		ws.append(_world(i))
	var cur := 0
	var p := _project(ws[0], start)
	var pts: Array = [p]
	var surf := PackedInt32Array([0])
	var air: Array = [false]
	var dist := PackedFloat32Array([0.0])
	var k := TAU / WAVE_LEN
	var skin := 0.0
	var total := 0.0
	while total < MAX_LEN and pts.size() < 4000:
		var n := _normal(ws[cur], p)
		var down := Vector3.DOWN - n * Vector3.DOWN.dot(n)
		if n.y < DRIP_NY or down.length() < 1e-3:
			var land := _drop(ws, cur, p)
			if land.is_empty():
				break
			cur = land[0]
			total += p.distance_to(land[1])
			p = land[1]
			pts.append(p)
			surf.append(cur)
			air.append(true)
			dist.append(total)
			continue
		down = down.normalized()
		var across := n.cross(down)
		var heading := (down + across * WAVE_AMP * k * cos(k * skin + phase)).normalized()
		var q := _project(ws[cur], p + heading * STEP)
		# sinking into the next collider down (the head into the chest): step onto it
		for j in range(cur + 1, ws.size()):
			if _sdf(ws[j], q) < 0.0:
				q = _project(ws[j], q)
				cur = j
				break
		total += p.distance_to(q)
		skin += STEP
		p = q
		pts.append(p)
		surf.append(cur)
		air.append(false)
		dist.append(total)

	var out_pos := PackedVector3Array()
	var out_nrm := PackedVector3Array()
	var out_side := PackedVector3Array()
	var n_pts := pts.size()
	for i in n_pts:
		var ci := surf[i]
		var n: Vector3 = _normal(ws[ci], pts[i])
		# along the stroke, from neighbours on the same collider
		var a: Vector3 = pts[i - 1] if i > 0 and surf[i - 1] == ci and not air[i] else pts[i]
		var b: Vector3 = pts[i + 1] if i + 1 < n_pts and surf[i + 1] == ci and not air[i + 1] else pts[i]
		var along := b - a
		if along.length() < 1e-6:
			along = Vector3.DOWN - n * Vector3.DOWN.dot(n)
		var across := n.cross(along).normalized()
		var inv := (surfaces[ci]["node"] as Node3D).global_transform.affine_inverse()
		out_pos.append(inv * pts[i])
		out_nrm.append((inv.basis * n).normalized())
		out_side.append((inv.basis * across).normalized())
	return {"pos": out_pos, "nrm": out_nrm, "side": out_side, "surf": surf, "air": air, "s": dist}


## Fall straight down from `p` off collider `cur`: [collider index, landing point], or [].
func _drop(ws: Array, cur: int, p: Vector3) -> Array:
	var d := 0.003
	while d < 0.6:
		var q := p + Vector3.DOWN * d
		for j in range(cur + 1, ws.size()):
			if _sdf(ws[j], q) < 0.0:
				return [j, _project(ws[j], q)]
		d += 0.003
	return []


# ---------------------------------------------------------------------- sim

func step(dt: float) -> void:
	t += dt
	for src in sources:
		_spawn(src, dt)
		var drops: Array = src["drops"]
		for i in drops.size():
			_move(src, i, dt)


func _spawn(src: Dictionary, dt: float) -> void:
	if src["reservoir"] < 1.0:
		return
	src["accum"] += minf(RATE_BASE + RATE_PER_DROP * src["reservoir"], RATE_MAX) * dt
	if src["accum"] < 1.0 or t - src["last_spawn"] < GROW:
		return
	src["accum"] -= 1.0
	src["reservoir"] -= 1.0
	src["last_spawn"] = t
	var n: int = src["drops"].size()
	# a steady per-droplet look: how far off the path's middle it runs, how big it is
	var h := absi(hash(Vector2i(src["side"], n)))
	src["drops"].append({"born": t, "d": 0.0, "k": 0, "w": 1.0, "moving": true, "stop_t": INF,
		"pass_t": PackedFloat32Array([t + GROW]), "pass_w": PackedFloat32Array([1.0]),
		"off": ((h % 1000) / 999.0 * 2.0 - 1.0) * JITTER * DROP_R,
		"size": 0.85 + 0.3 * ((h / 1000) % 1000) / 999.0})


func _move(src: Dictionary, i: int, dt: float) -> void:
	var drops: Array = src["drops"]
	var dr: Dictionary = drops[i]
	if not dr["moving"] or t - dr["born"] < GROW:
		return
	var path: Dictionary = src["path"]
	var s: PackedFloat32Array = path["s"]
	var last := s.size() - 1
	var k: int = dr["k"]
	var falling: bool = k < last and path["air"][k + 1]
	var v: float = FALL if falling else SPEED * (0.3 + 0.7 * dr["w"])
	var dd: float = v * dt
	if not falling:
		var on_blood := false
		for j in drops.size():
			if j != i and drops[j]["d"] > dr["d"]:
				on_blood = true
				break
		dr["w"] -= (DRY_BLOOD if on_blood else DRY_SKIN) * dd
	dr["d"] += dd
	var pt: PackedFloat32Array = dr["pass_t"]
	var pw: PackedFloat32Array = dr["pass_w"]
	while k < last and dr["d"] >= s[k + 1]:
		k += 1
		pt.append(t)
		pw.append(maxf(dr["w"], 0.0))
	dr["pass_t"] = pt
	dr["pass_w"] = pw
	dr["k"] = k
	if dr["w"] <= 0.0 or k >= last:
		dr["w"] = maxf(dr["w"], 0.0)
		dr["d"] = minf(dr["d"], s[last])
		dr["moving"] = false
		dr["stop_t"] = t


# ---------------------------------------------------------------------- drawing

func redraw() -> void:
	var bufs: Array = []
	for s in surfaces:
		bufs.append({"v": PackedVector3Array(), "n": PackedVector3Array(), "c": PackedColorArray()})
	for src in sources:
		if src["drops"].is_empty():
			continue
		var path: Dictionary = src["path"]
		var wet := exp(-(t - src["last_spawn"]) / DRY_TIME) if src["reservoir"] < 1.0 else 1.0
		_disc(bufs[path["surf"][0]], path["pos"][0] + path["nrm"][0] * LIFT, path["nrm"][0], SOURCE_R, wet)
	for src in sources:
		for dr in src["drops"]:
			_draw_drop(bufs, src["path"], dr)
	for i in surfaces.size():
		var mesh: ArrayMesh = surfaces[i]["mesh"]
		mesh.clear_surfaces()
		var b: Dictionary = bufs[i]
		if b["v"].is_empty():
			continue
		var arrays := []
		arrays.resize(Mesh.ARRAY_MAX)
		arrays[Mesh.ARRAY_VERTEX] = b["v"]
		arrays[Mesh.ARRAY_NORMAL] = b["n"]
		arrays[Mesh.ARRAY_COLOR] = b["c"]
		mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)


func _draw_drop(bufs: Array, path: Dictionary, dr: Dictionary) -> void:
	var pos: PackedVector3Array = path["pos"]
	var nrm: PackedVector3Array = path["nrm"]
	var side: PackedVector3Array = path["side"]
	var surf: PackedInt32Array = path["surf"]
	var s: PackedFloat32Array = path["s"]
	var air: Array = path["air"]
	var pt: PackedFloat32Array = dr["pass_t"]
	var pw: PackedFloat32Array = dr["pass_w"]
	var off: float = dr["off"]
	var k: int = dr["k"]
	var hw: float = DROP_R * dr["size"]
	# the trail, vertex to vertex
	var last := pos.size() - 1
	for a in k:
		var b := a + 1
		if air[b] or surf[a] != surf[b]:
			continue
		var pa := pos[a] + side[a] * off + nrm[a] * LIFT
		var pb := pos[b] + side[b] * off + nrm[b] * LIFT
		var ha := hw * _taper(pw[a])
		var hb := hw * _taper(pw[b])
		_quad(bufs[surf[a]], pa, side[a], nrm[a], ha, _dried(pw[a], pt[a]), pb, side[b], nrm[b], hb, _dried(pw[b], pt[b]))
		# round off the stroke where it leaves or lands on a collider
		if a > 0 and (air[a] or surf[a - 1] != surf[a]):
			_disc(bufs[surf[a]], pa, nrm[a], ha, _dried(pw[a], pt[a]))
		if b < last and b < k and (air[b + 1] or surf[b + 1] != surf[b]):
			_disc(bufs[surf[b]], pb, nrm[b], hb, _dried(pw[b], pt[b]))
	# ... and on to the droplet itself
	var w: float = dr["w"] * (1.0 if dr["moving"] else exp(-(t - dr["stop_t"]) / DRY_TIME))
	var grow := clampf((t - dr["born"]) / GROW, 0.0, 1.0)
	var r: float = hw * _taper(dr["w"]) * sqrt(grow)
	if k >= last:
		_disc(bufs[surf[k]], pos[k] + side[k] * off + nrm[k] * LIFT, nrm[k], r, w)
		return
	var b := k + 1
	var f := clampf((dr["d"] - s[k]) / maxf(s[b] - s[k], 1e-6), 0.0, 1.0)
	if air[b] or surf[k] != surf[b]:
		# dropping between colliders: place it in the landing collider's frame
		var na: Node3D = surfaces[surf[k]]["node"]
		var nb: Node3D = surfaces[surf[b]]["node"]
		var wa: Vector3 = na.global_transform * (pos[k] + nrm[k] * LIFT)
		var tip := nb.global_transform.affine_inverse() * wa.lerp(nb.global_transform * (pos[b] + nrm[b] * LIFT), f)
		_disc(bufs[surf[b]], tip, nrm[b], r, w)
		return
	var c := pos[k].lerp(pos[b], f)
	var n := nrm[k].lerp(nrm[b], f).normalized()
	var sd := side[k].lerp(side[b], f).normalized()
	var tip := c + sd * off + n * LIFT
	_quad(bufs[surf[k]],
		pos[k] + side[k] * off + nrm[k] * LIFT, side[k], nrm[k], hw * _taper(pw[k]), _dried(pw[k], pt[k]),
		tip, sd, n, hw * _taper(dr["w"]), dr["w"])
	_disc(bufs[surf[k]], tip, n, r, w)


## Wetness laid at `w0` at time `t0`, dried since.
func _dried(w0: float, t0: float) -> float:
	return w0 * exp(-maxf(t - t0, 0.0) / DRY_TIME)


static func _quad(b: Dictionary, p0: Vector3, s0: Vector3, n0: Vector3, h0: float, w0: float,
		p1: Vector3, s1: Vector3, n1: Vector3, h1: float, w1: float) -> void:
	var c0 := Color(w0, 0, 0)
	var c1 := Color(w1, 0, 0)
	var v: PackedVector3Array = b["v"]
	var n: PackedVector3Array = b["n"]
	var c: PackedColorArray = b["c"]
	v.append_array([p0 - s0 * h0, p0 + s0 * h0, p1 - s1 * h1, p0 + s0 * h0, p1 + s1 * h1, p1 - s1 * h1])
	n.append_array([n0, n0, n1, n0, n1, n1])
	c.append_array([c0, c0, c1, c0, c1, c1])
	b["v"] = v
	b["n"] = n
	b["c"] = c


static func _disc(b: Dictionary, center: Vector3, normal: Vector3, r: float, w: float) -> void:
	if r <= 1e-5:
		return
	var u := normal.cross(Vector3.UP if absf(normal.y) < 0.9 else Vector3.RIGHT).normalized()
	var vv := normal.cross(u)
	var col := Color(w, 0, 0)
	var v: PackedVector3Array = b["v"]
	var n: PackedVector3Array = b["n"]
	var c: PackedColorArray = b["c"]
	for i in DISC_SEGS:
		var a0 := TAU * i / DISC_SEGS
		var a1 := TAU * (i + 1) / DISC_SEGS
		v.append_array([center, center + (u * cos(a0) + vv * sin(a0)) * r, center + (u * cos(a1) + vv * sin(a1)) * r])
		n.append_array([normal, normal, normal])
		c.append_array([col, col, col])
	b["v"] = v
	b["n"] = n
	b["c"] = c


## How much a droplet (and the trail it lays) has shrunk at wetness `w`.
static func _taper(w: float) -> float:
	return 0.6 + 0.4 * w
