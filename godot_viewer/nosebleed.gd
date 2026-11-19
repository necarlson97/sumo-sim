extends Node3D
## Nosebleeds: a hit near the middle of the face starts blood running from one
## or both nostrils, drawn as flat vector strokes on the skin (blood.gdshader).
##
## Each nostril is a source with a reservoir of droplets still to come; a hit
## tops it up in proportion to its strength, and the source lets droplets out at
## a rate that grows with what's left. A droplet swells at the nostril as a red
## dot, then runs along the source's path, laying a trail behind it. It loses
## wetness (fresh red -> dried brick) with distance: slowly along path already
## laid (over earlier blood), fast past its end (over dry skin). When it's dry
## it stops, a dried bead at the end of its trail. Trails dry with time as well.
##
## Each source has one path, and every droplet follows it. Only a droplet that
## runs past its end adds to it, a step at a time, downhill as gravity lies at
## that moment (with a sideways sine wobble) over the analytic colliders (head
## sphere, chest and abdomen capsules). So the stroke grows down the face, drips
## off the chin onto the chest and on down the belly; tip the body and the
## blood already laid keeps its course, while the next droplet past the end
## turns to run the new way down. Where one collider sinks into another (the
## head into the chest) the path steps across; where the surface faces down
## enough (the chin) the drop falls straight down until it lands on another
## collider, or with nothing below, falls away and is lost. The path is kept in
## the frame of the node carrying each collider's mesh, so blood moves (and
## breathes) with the body.
##
## Driven by step(dt) on a fixed clock and drawn by redraw(), so a lab or a
## replay can fast-forward it deterministically.
##
## The state (sources, paths, droplets, the clock) lives in a wounds.gd, so it
## can be saved and loaded, and so other nosebleed.gd nodes set up on the same
## wounds can draw it on another copy of the body (a stat-card portrait): those
## only redraw(); the one that takes the hits and steps is the sim. Paths are
## kept per collider in the frame of the node carrying its mesh (KINDS order),
## which every copy of the body builds alike.

const Style = preload("res://style.gd")
const Wounds = preload("res://wounds.gd")

const KINDS := ["head", "chest", "abdomen"]   # the colliders blood runs over; a path's "surf" indexes these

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
const SPEED := 0.05              # m/s while fresh down a steep face; slows as it dries
const FALL := 1.0                # m/s dropping through the air
const DRY_SKIN := 1.0 / 0.05     # wetness lost per metre over dry skin
const DRY_BLOOD := 1.0 / 0.6     # ... along path already laid
const DRY_STILL := 0.25          # ... per second while it sits on level skin, going nowhere
const DRY_TIME := 3.0            # s for laid blood's wetness to fall to 1/e
const JITTER := 0.25             # a droplet's sideways offset from its line, in droplet radii

# running
const STEP := 0.002              # m between path points
const MAX_LEN := 0.9             # m a path may grow to
const WAVE_AMP := 0.006
const WAVE_LEN := 0.07
const DRIP_NY := 0.6             # how far the surface faces down before a drop falls off it
const LEVEL := 0.05              # downhill slope (sin) below which a droplet sits still
const LIFT := 0.002              # m strokes float off the skin
const DISC_SEGS := 18
const NEVER := 1e9               # "time laid" for blood still fresh: it hasn't started drying

# blood colours, wet and dried (blood.gdshader `fresh` / `dry`); hit lab --blood=FRESH,DRY
static var fresh_color := Color("f0566a")     # watermelon
static var dry_color := Color("9a4a62")       # dries to rose

var gravity := Vector3.DOWN
var surfaces: Array = []   # {node, xf (collider in node frame), r, half, mesh: ArrayMesh}
var wounds                 # wounds.gd: the state, shared with any other view of it
var sources: Array:
	get:
		return wounds.blood
var t: float:
	get:
		return wounds.t
	set(v):
		wounds.t = v
var _mat: ShaderMaterial
var _baked := {}           # "source:drop" -> [the drop, its strokes per collider]: drops that have stopped
var _ws: Array = []        # colliders in world space, this step


## `w`: a posed_wrestler.gd (anything with `geoms`: kind -> [MeshInstance3D, replay geom]).
## `wounds_`: the wounds.gd to run or draw (a fresh one if none).
func setup(w, wounds_ = null) -> void:
	wounds = wounds_ if wounds_ != null else Wounds.new()
	_mat = ShaderMaterial.new()
	_mat.shader = Style.shader("blood")
	_mat.set_shader_parameter("shade", Style.SHADE)
	_mat.set_shader_parameter("dry_time", DRY_TIME)
	_mat.set_shader_parameter("fresh", fresh_color)
	_mat.set_shader_parameter("dry", dry_color)
	_mat.render_priority = 2           # over the face art: blood runs over the lip
	for kind in KINDS:
		if not w.geoms.has(kind):
			push_warning("nosebleed: no %s collider" % kind)
			surfaces.clear()
			return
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
		s["inst"] = inst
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
	var dir := _face_dir(NOSE_UP, side * NOSTRIL_SIDE)
	var xf: Transform3D = head["xf"]
	var src := {"side": side, "at": xf * (dir * float(head["r"])), "nrm": (xf.basis * dir).normalized(),
		"phase": 0.6 + 0.35 * side,        # nostrils wobble together, a little out of step
		"skin": 0.0, "reservoir": 0.0, "accum": 0.0, "drops": [], "last_spawn": -1e9,
		"path": {"pos": PackedVector3Array(), "nrm": PackedVector3Array(), "side": PackedVector3Array(),
			"surf": PackedInt32Array(), "air": [], "s": PackedFloat32Array()}}
	sources.append(src)
	if _ws.is_empty():
		for i in surfaces.size():
			_ws.append(_world(i))
	var node := _node(0)
	_append(src, 0, node.global_transform * (src["at"] as Vector3), node.global_basis * (src["nrm"] as Vector3), gravity, false)
	return src


# ---------------------------------------------------------------------- colliders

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


func _node(i: int) -> Node3D:
	return surfaces[i]["node"]


# ---------------------------------------------------------------------- sim

func step(dt: float) -> void:
	t += dt
	_ws.clear()
	for i in surfaces.size():
		_ws.append(_world(i))
	for src in sources:
		_spawn(src, dt)
		for dr in src["drops"]:
			if dr["moving"] and t - dr["born"] >= GROW:
				if dr.has("free"):
					_fall_free(dr, dt)
				else:
					_move(src, dr, dt)


func _spawn(src: Dictionary, dt: float) -> void:
	if src["reservoir"] < 1.0:
		return
	src["accum"] += minf(RATE_BASE + RATE_PER_DROP * src["reservoir"], RATE_MAX) * dt
	if src["accum"] < 1.0 or t - src["last_spawn"] < GROW:
		return
	src["accum"] -= 1.0
	src["reservoir"] -= 1.0
	src["last_spawn"] = t
	# a steady per-droplet look: how far off the path's middle it runs, how big it is
	var h := absi(hash(Vector2i(src["side"], src["drops"].size())))
	src["drops"].append({"born": t, "d": 0.0, "k": 0, "w": 1.0, "moving": true, "stop_t": 1e9,
		"pass_t": PackedFloat32Array([t + GROW]), "pass_w": PackedFloat32Array([1.0]),
		"off": ((h % 1000) / 999.0 * 2.0 - 1.0) * JITTER * DROP_R,
		"size": 0.85 + 0.3 * ((h / 1000) % 1000) / 999.0})


## Move a droplet along its source's path. Along path already laid (over blood)
## it dries slowly; past the end it is on dry skin, and lays more path as it
## goes, downhill as gravity lies now.
func _move(src: Dictionary, dr: Dictionary, dt: float) -> void:
	var path: Dictionary = src["path"]
	var s: PackedFloat32Array = path["s"]
	var last := s.size() - 1
	var k: int = dr["k"]
	var falling: bool = k < last and path["air"][k + 1]
	var dd: float = (FALL if falling else SPEED * (0.3 + 0.7 * dr["w"])) * dt
	var laid := s[last]                      # path already there before this step
	if dr["d"] + dd > laid:
		var why := OK
		while s[last] < dr["d"] + dd:
			why = _extend(src)
			s = path["s"]
			last = s.size() - 1
			if why != OK:
				break
		if s[last] < dr["d"] + dd:
			dd = maxf(s[last] - dr["d"], 0.0)
			if why == ERR_DOES_NOT_EXIST:
				# the path runs off into the air with nothing below: it falls, and is lost
				var node := _node(path["surf"][last])
				dr["free"] = node.global_transform * (path["pos"][last] + path["nrm"][last] * LIFT)
				dr["fell"] = 0.0
			else:
				dr["w"] -= DRY_STILL * dt       # sitting on level skin, or at the longest path
	if not falling:
		var on_skin := maxf(dr["d"] + dd - maxf(laid, dr["d"]), 0.0)
		dr["w"] -= DRY_SKIN * on_skin + DRY_BLOOD * (dd - on_skin)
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
	if dr["w"] <= 0.0:
		dr["w"] = 0.0
		dr["moving"] = false
		dr["stop_t"] = t


## A droplet dropped off the end of the path with nothing below.
func _fall_free(dr: Dictionary, dt: float) -> void:
	dr["free"] = dr["free"] + gravity * FALL * dt
	dr["fell"] += FALL * dt
	if dr["fell"] > 2.5:
		dr["moving"] = false
		dr["lost"] = true


## Grow `src`'s path one step downhill from its end, as gravity lies now.
## OK, or ERR_BUSY (level skin, or the path is as long as it gets: nowhere to
## go), or ERR_DOES_NOT_EXIST (it would fall with nothing below to land on).
func _extend(src: Dictionary) -> int:
	var path: Dictionary = src["path"]
	var last: int = path["s"].size() - 1
	if path["s"][last] >= MAX_LEN:
		return ERR_BUSY
	var cur: int = path["surf"][last]
	var p: Vector3 = _node(cur).global_transform * (path["pos"][last] as Vector3)
	var n := _normal(_ws[cur], p)
	if n.dot(gravity) > DRIP_NY:
		# facing too far down to cling: a drop falls straight down until it meets a collider
		var d := 0.003
		while d < 0.6:
			var q := p + gravity * d
			for j in _ws.size():
				if (j != cur or d > 0.03) and _sdf(_ws[j], q) < 0.0:
					q = _project(_ws[j], q)
					_append(src, j, q, _normal(_ws[j], q), gravity, true)
					return OK
			d += 0.003
		return ERR_DOES_NOT_EXIST
	var down := gravity - n * gravity.dot(n)
	var slope := down.length()
	if slope < LEVEL:
		return ERR_BUSY
	down /= slope
	var k := TAU / WAVE_LEN
	var heading := (down + n.cross(down) * WAVE_AMP * k * cos(k * src["skin"] + src["phase"])).normalized()
	var q := _project(_ws[cur], p + heading * STEP)
	# sinking into another collider (the head into the chest): step onto it
	for j in _ws.size():
		if j != cur and _sdf(_ws[j], q) < 0.0:
			q = _project(_ws[j], q)
			cur = j
			break
	src["skin"] += STEP
	_append(src, cur, q, _normal(_ws[cur], q), heading, false)
	return OK


## Add world point `p` on collider `ci` (normal `n`, running along `along`) to
## the path; `air`: the step arriving here is a fall.
func _append(src: Dictionary, ci: int, p: Vector3, n: Vector3, along: Vector3, air: bool) -> void:
	var path: Dictionary = src["path"]
	var inv := _node(ci).global_transform.affine_inverse()
	var side := n.cross(along)
	if side.length() < 1e-6:
		side = n.cross(Vector3.FORWARD if absf(n.z) < 0.9 else Vector3.RIGHT)
	var pos: PackedVector3Array = path["pos"]
	var nrm: PackedVector3Array = path["nrm"]
	var sd: PackedVector3Array = path["side"]
	var surf: PackedInt32Array = path["surf"]
	var s: PackedFloat32Array = path["s"]
	var dist := 0.0
	if not pos.is_empty():
		var prev: Vector3 = _node(surf[-1]).global_transform * pos[-1]
		dist = s[-1] + prev.distance_to(p)
	pos.append(inv * p)
	nrm.append((inv.basis * n).normalized())
	sd.append((inv.basis * side).normalized())
	surf.append(ci)
	s.append(dist)
	path["pos"] = pos
	path["nrm"] = nrm
	path["side"] = sd
	path["surf"] = surf
	path["s"] = s
	path["air"].append(air)


# ---------------------------------------------------------------------- drawing

func redraw() -> void:
	if surfaces.is_empty():
		return
	var bufs := _bufs()
	for src in sources:
		if src["drops"].is_empty():
			continue
		var wet := Vector2(1.0, src["last_spawn"] if src["reservoir"] < 1.0 else NEVER)
		_disc(bufs[0], src["at"] + src["nrm"] * LIFT, src["nrm"], SOURCE_R, wet)
	# Strokes never change shape once laid (drying is the shader's, from when
	# each bit was laid), so each drop's are built once and copied after: its
	# trail as far as the segment it is on, or all of it, droplet too, once it
	# has stopped. Only the newest segment and a running droplet are drawn anew.
	var live := {}
	for si in sources.size():
		var src: Dictionary = sources[si]
		var drops: Array = src["drops"]
		for di in drops.size():
			var dr: Dictionary = drops[di]
			var still: bool = not dr["moving"] and (dr.get("lost", false) or not dr.has("free"))
			var key := "%d:%d" % [si, di]
			live[key] = true
			var bk: Array = _baked.get(key, [])
			if bk.is_empty() or not is_same(bk[0], dr):
				bk = [dr, _bufs(), 0, false]       # drop, strokes, trail segments in them, all of it?
				_baked[key] = bk
			var k: int = dr["k"]
			if still and not bk[3]:
				_draw_drop(bk[1], src["path"], dr, bk[2])
				bk[2] = k
				bk[3] = true
			elif not still and bk[2] < k - 1:
				_draw_drop(bk[1], src["path"], dr, bk[2], k - 1, false)
				bk[2] = k - 1
			if not still:
				_draw_drop(bufs, src["path"], dr, bk[2])
			for i in surfaces.size():
				var b: Dictionary = bufs[i]
				var o: Dictionary = bk[1][i]
				for f in ["v", "n", "w"]:
					var xs = b[f]
					b[f] = null            # (so the append doesn't copy it: see _quad)
					xs.append_array(o[f])
					b[f] = xs
	if _baked.size() > live.size():
		for key in _baked.keys():
			if not live.has(key):
				_baked.erase(key)
	for i in surfaces.size():
		var mesh: ArrayMesh = surfaces[i]["mesh"]
		(surfaces[i]["inst"] as MeshInstance3D).set_instance_shader_parameter("now", t)
		mesh.clear_surfaces()
		var b: Dictionary = bufs[i]
		if b["v"].is_empty():
			continue
		var arrays := []
		arrays.resize(Mesh.ARRAY_MAX)
		arrays[Mesh.ARRAY_VERTEX] = b["v"]
		arrays[Mesh.ARRAY_NORMAL] = b["n"]
		arrays[Mesh.ARRAY_TEX_UV] = b["w"]
		mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)


## An empty stroke buffer per collider: vertices, normals, and wetness as
## (wetness when laid, time laid) for blood.gdshader to dry.
func _bufs() -> Array:
	var out := []
	for s in surfaces:
		out.append({"v": PackedVector3Array(), "n": PackedVector3Array(), "w": PackedVector2Array()})
	return out


## Drop `dr`'s strokes into `bufs`: its trail's segments `from` up to `to`
## (-1: all it has laid), then, with `head`, the droplet itself.
func _draw_drop(bufs: Array, path: Dictionary, dr: Dictionary, from := 0, to := -1, head := true) -> void:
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
	var freed: bool = dr.has("free")
	# the trail, vertex to vertex, in runs broken by falls
	for a in range(from, k if to < 0 else to):
		var b := a + 1
		if air[b] or surf[a] != surf[b]:
			continue
		var pa := pos[a] + side[a] * off + nrm[a] * LIFT
		var pb := pos[b] + side[b] * off + nrm[b] * LIFT
		var ha := hw * _taper(pw[a])
		var hb := hw * _taper(pw[b])
		_quad(bufs[surf[a]], pa, side[a], nrm[a], ha, Vector2(pw[a], pt[a]), pb, side[b], nrm[b], hb, Vector2(pw[b], pt[b]))
		# round off the stroke where it lands on a collider or leaves it
		if a > 0 and (air[a] or surf[a - 1] != surf[a]):
			_disc(bufs[surf[a]], pa, nrm[a], ha, Vector2(pw[a], pt[a]))
		if (b < k and (air[b + 1] or surf[b + 1] != surf[b])) or (b == k and freed):
			_disc(bufs[surf[b]], pb, nrm[b], hb, Vector2(pw[b], pt[b]))
	if not head or dr.get("lost", false):
		return
	# ... and on to the droplet itself
	var w := Vector2(dr["w"], NEVER if dr["moving"] else dr["stop_t"])
	var grow := clampf((t - dr["born"]) / GROW, 0.0, 1.0)
	var r: float = hw * _taper(dr["w"]) * sqrt(grow)
	var last := pos.size() - 1
	if freed:
		_air_disc(bufs, surf[k], dr["free"], r, w)
		return
	if k >= last:
		_disc(bufs[surf[k]], pos[k] + side[k] * off + nrm[k] * LIFT, nrm[k], r, w)
		return
	var b := k + 1
	var f := clampf((dr["d"] - s[k]) / maxf(s[b] - s[k], 1e-6), 0.0, 1.0)
	if air[b] or surf[k] != surf[b]:
		# dropping between colliders
		var wa: Vector3 = _node(surf[k]).global_transform * (pos[k] + nrm[k] * LIFT)
		var wb: Vector3 = _node(surf[b]).global_transform * (pos[b] + nrm[b] * LIFT)
		_air_disc(bufs, surf[b], wa.lerp(wb, f), r, w)
		return
	var c := pos[k].lerp(pos[b], f)
	var n := nrm[k].lerp(nrm[b], f).normalized()
	var sd := side[k].lerp(side[b], f).normalized()
	var tip := c + sd * off + n * LIFT
	_quad(bufs[surf[k]],
		pos[k] + side[k] * off + nrm[k] * LIFT, side[k], nrm[k], hw * _taper(pw[k]), Vector2(pw[k], pt[k]),
		tip, sd, n, hw * _taper(dr["w"]), Vector2(dr["w"], NEVER))
	_disc(bufs[surf[k]], tip, n, r, w)


## A droplet in the air at world `p`: a dot facing the camera, drawn in collider `ci`'s frame.
func _air_disc(bufs: Array, ci: int, p: Vector3, r: float, w: Vector2) -> void:
	var inv := _node(ci).global_transform.affine_inverse()
	var cam := get_viewport().get_camera_3d()
	var face: Vector3 = (cam.global_position - p).normalized() if cam else -gravity
	_disc(bufs[ci], inv * p, (inv.basis * face).normalized(), r, w)


static func _quad(b: Dictionary, p0: Vector3, s0: Vector3, n0: Vector3, h0: float, c0: Vector2,
		p1: Vector3, s1: Vector3, n1: Vector3, h1: float, c1: Vector2) -> void:
	# take the buffers out of the dict while appending: packed arrays copy on
	# write, so with the dict still holding them every append copied it all
	var v: PackedVector3Array = b["v"]
	var n: PackedVector3Array = b["n"]
	var c: PackedVector2Array = b["w"]
	b["v"] = PackedVector3Array()
	b["n"] = PackedVector3Array()
	b["w"] = PackedVector2Array()
	var a0 := p0 - s0 * h0
	var a1 := p0 + s0 * h0
	var b0 := p1 - s1 * h1
	var b1 := p1 + s1 * h1
	v.append(a0); v.append(a1); v.append(b0); v.append(a1); v.append(b1); v.append(b0)
	n.append(n0); n.append(n0); n.append(n1); n.append(n0); n.append(n1); n.append(n1)
	c.append(c0); c.append(c0); c.append(c1); c.append(c0); c.append(c1); c.append(c1)
	b["v"] = v
	b["n"] = n
	b["w"] = c


static func _disc(b: Dictionary, center: Vector3, normal: Vector3, r: float, col: Vector2) -> void:
	if r <= 1e-5:
		return
	var u := normal.cross(Vector3.UP if absf(normal.y) < 0.9 else Vector3.RIGHT).normalized()
	var vv := normal.cross(u)
	# take the buffers out of the dict while appending: packed arrays copy on
	# write, so with the dict still holding them every append copied it all
	var v: PackedVector3Array = b["v"]
	var n: PackedVector3Array = b["n"]
	var c: PackedVector2Array = b["w"]
	b["v"] = PackedVector3Array()
	b["n"] = PackedVector3Array()
	b["w"] = PackedVector2Array()
	var prev := center + u * r
	for i in DISC_SEGS:
		var a1 := TAU * (i + 1) / DISC_SEGS
		var next := center + (u * cos(a1) + vv * sin(a1)) * r
		v.append(center); v.append(prev); v.append(next)
		n.append(normal); n.append(normal); n.append(normal)
		c.append(col); c.append(col); c.append(col)
		prev = next
	b["v"] = v
	b["n"] = n
	b["w"] = c


## How much a droplet (and the trail it lays) has shrunk at wetness `w`.
static func _taper(w: float) -> float:
	return 0.6 + 0.4 * w
