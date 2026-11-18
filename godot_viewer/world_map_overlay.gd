extends Control
## What world_map.gd draws over the land and sea, in screen space from the 3D
## points each frame (so it stays crisp and follows the camera's zoom):
## drifting Memphis clouds and their flat shadows, the subway (near-white tints
## of each line's own colour, with a flat shadow), the visitors' rides filling
## in their stables' hues (side by side where rides share track, a little
## train at the head), smoke from active cones, the host's pulsing rings and
## the stable dots (hue, paper ring, white icon).

const Style = preload("res://style.gd")
const BanzukeInk = preload("res://banzuke_ink.gd")

const LINE_TINT := 0.72        # how far toward white a line's own colour is drawn
const CLOUDS := 6
const CLOUD_HEIGHT := 16.0

var world                      # world_map.gd
var t := 0.0
var host := ""

var _edges := []      # {a, b, cost, pts: PackedVector3Array, cum: PackedFloat32Array, length}
var _stations := []   # {id, p: Vector3, colour: Color}
var _lines := []      # {colour: Color, legs: [[edge, reversed], ...]}
var _rides := []      # {station, colour, legs: [{e, rev, off}], length, start, dur}
var _smoke := []      # summit points of active cones
var _clouds := []     # {x, y, size, speed}
var _wind := Vector2.RIGHT
var _built := false


func _build() -> void:
	_built = true
	var d: Dictionary = world.data
	for s in d["stations"]:
		var st: Dictionary = world.stable_by_id.get(s["id"], {})
		_stations.append({"id": s["id"], "p": world.ground(s["x"], s["y"], 0.3),
			"colour": stable_colour(st)})
	for e in d["edges"]:
		var pts := PackedVector3Array()
		var cum := PackedFloat32Array()
		var acc := 0.0
		var prev := Vector2.ZERO
		for i in e["path"].size():
			var q: Array = e["path"][i]
			var m := Vector2(q[0], q[1])
			if i > 0:
				acc += m.distance_to(prev)
			prev = m
			pts.append(world.ground(m.x, m.y, 0.2))
			cum.append(acc)
		_edges.append({"a": int(e["a"]), "b": int(e["b"]), "cost": float(e["cost"]), "pts": pts,
			"cum": cum, "length": acc})
	for ln in d["lines"]:
		var legs := []
		var st: Array = ln["stations"]
		for k in st.size() - 1:
			var ei := _edge_between(int(st[k]), int(st[k + 1]))
			if ei >= 0:
				legs.append([ei, _edges[ei]["a"] != int(st[k])])
		_lines.append({"colour": Color(str(ln["colour"])).lerp(Color.WHITE, LINE_TINT), "legs": legs})
	for v in d["volcanoes"]:
		if v["active"]:
			_smoke.append(world.ground(v["x"], v["y"], 0.0))
	var wa := float(d.get("wind", 0.0))
	_wind = Vector2(cos(wa), sin(wa))
	var rng := RandomNumberGenerator.new()
	rng.seed = int(d.get("seed", 1)) * 7919 + 13
	for i in CLOUDS:
		_clouds.append({"x": rng.randf(), "y": rng.randf_range(0.08, 0.92), "size": rng.randf_range(2.6, 4.6),
			"speed": rng.randf_range(0.6, 1.2)})


static func stable_colour(st: Dictionary) -> Color:
	return Color.from_hsv(float(st.get("hue", 0.0)), 0.62, 0.93)


func _edge_between(a: int, b: int) -> int:
	for i in _edges.size():
		var e: Dictionary = _edges[i]
		if (e["a"] == a and e["b"] == b) or (e["a"] == b and e["b"] == a):
			return i
	return -1


func _station_index(id: String) -> int:
	for i in _stations.size():
		if _stations[i]["id"] == id:
			return i
	return -1


## Stations along the cheapest ride from a to b (Dijkstra over the edges).
func route(a: int, b: int) -> Array:
	var dist := {a: 0.0}
	var prev := {}
	var open := [a]
	var done := {}
	while not open.is_empty():
		var best := 0
		for k in open.size():
			if dist[open[k]] < dist[open[best]]:
				best = k
		var i: int = open.pop_at(best)
		if i == b:
			break
		done[i] = true
		for e in _edges:
			var j := -1
			if e["a"] == i:
				j = e["b"]
			elif e["b"] == i:
				j = e["a"]
			if j < 0 or done.has(j):
				continue
			var nd: float = dist[i] + e["cost"]
			if nd < dist.get(j, INF):
				dist[j] = nd
				prev[j] = i
				if not open.has(j):
					open.append(j)
	var out := [b]
	while out[-1] != a:
		if not prev.has(out[-1]):
			return []
		out.append(prev[out[-1]])
	out.reverse()
	return out


## Plan the showing for `host_id`: every other stable's ride, its slot on each
## shared edge, and when it sets off and how long it takes.
func start(host_id: String) -> void:
	if not _built:
		_build()
	host = host_id
	_rides.clear()
	var h := _station_index(host_id)
	if h < 0:
		return
	var use := {}
	var plans := []
	for v in _stations.size():
		if v == h:
			continue
		var r := route(v, h)
		if r.is_empty():
			continue
		var legs := []
		var length := 0.0
		for k in r.size() - 1:
			var ei := _edge_between(r[k], r[k + 1])
			legs.append({"e": ei, "rev": _edges[ei]["a"] != r[k]})
			length += _edges[ei]["length"]
			if not use.has(ei):
				use[ei] = []
			use[ei].append(v)
		plans.append({"station": v, "colour": _stations[v]["colour"], "legs": legs, "length": length})
	for p in plans:
		for leg in p["legs"]:
			var vs: Array = use[leg["e"]]
			leg["off"] = vs.find(p["station"]) - (vs.size() - 1) / 2.0
	plans.sort_custom(func(a, b): return a["length"] > b["length"])
	var longest: float = plans[0]["length"] if not plans.is_empty() else 1.0
	for k in plans.size():
		var p: Dictionary = plans[k]
		p["start"] = world.TRACE_AT + k * world.TRACE_STAGGER
		p["dur"] = lerpf(world.TRACE_MIN, world.TRACE_MAX, p["length"] / maxf(longest, 1e-6))
		_rides.append(p)


func trace_end() -> float:
	var e: float = world.TRACE_AT
	for r in _rides:
		e = maxf(e, r["start"] + r["dur"])
	return e


func host_point() -> Vector3:
	var h := _station_index(host)
	return _stations[h]["p"] if h >= 0 else Vector3.ZERO


# --- drawing -------------------------------------------------------------------

func _unit() -> float:
	var cam: Camera3D = world.cam
	var k: float = world.view_dist / maxf(cam.position.distance_to(world.cam_target), 1.0)
	return size.y * 0.0085 * pow(k, 0.8)


func _screen(pts: PackedVector3Array) -> PackedVector2Array:
	var cam: Camera3D = world.cam
	var out := PackedVector2Array()
	out.resize(pts.size())
	for i in pts.size():
		out[i] = cam.unproject_position(pts[i])
	return out


static func _offset(pts: PackedVector2Array, d: float) -> PackedVector2Array:
	if is_zero_approx(d) or pts.size() < 2:
		return pts
	var out := PackedVector2Array()
	out.resize(pts.size())
	for i in pts.size():
		var n1 := Vector2.ZERO
		var n0 := Vector2.ZERO
		if i > 0:
			var s := (pts[i] - pts[i - 1]).normalized()
			n0 = Vector2(-s.y, s.x)
		if i < pts.size() - 1:
			var s := (pts[i + 1] - pts[i]).normalized()
			n1 = Vector2(-s.y, s.x)
		var nv := (n0 + n1).normalized()
		var ref := n1 if i < pts.size() - 1 else n0
		var c := maxf(0.5, nv.dot(ref))
		out[i] = pts[i] + nv * d / c
	return out


func _poly(pts: PackedVector2Array, colour: Color, width: float) -> void:
	if pts.size() < 2:
		return
	draw_polyline(pts, colour, width, true)
	draw_circle(pts[0], width * 0.5, colour, true, -1.0, true)
	draw_circle(pts[pts.size() - 1], width * 0.5, colour, true, -1.0, true)


func _leg_screen(ei: int, rev: bool, off: float) -> PackedVector2Array:
	var s := _offset(_screen(_edges[ei]["pts"]), off)
	if rev:
		s.reverse()
	return s


func _draw() -> void:
	if not _built or world.cam == null:
		return
	var u := _unit()
	var ink := Style.INK
	_draw_clouds(u, true)

	# the subway
	var sh := Vector2(u, u) * 0.4
	for ln in _lines:
		for leg in ln["legs"]:
			var s := _leg_screen(leg[0], false, 0.0)
			for i in s.size():
				s[i] += sh
			_poly(s, Color(ink, 0.2), u)
	for ln in _lines:
		for leg in ln["legs"]:
			_poly(_leg_screen(leg[0], false, 0.0), ln["colour"], u)

	# the rides
	var tw := u * 0.62
	for r in _rides:
		var p := clampf((t - r["start"]) / r["dur"], 0.0, 1.0)
		if p <= 0.0:
			continue
		p = p * p * (3.0 - 2.0 * p)
		var budget: float = p * r["length"]
		var head := Vector2.ZERO
		for leg in r["legs"]:
			var e: Dictionary = _edges[leg["e"]]
			var s := _offset(_screen(e["pts"]), leg["off"] * tw)
			var cum: PackedFloat32Array = e["cum"]
			var L: float = e["length"]
			if leg["rev"]:
				s.reverse()
				var c2 := PackedFloat32Array()
				for i in range(cum.size() - 1, -1, -1):
					c2.append(L - cum[i])
				cum = c2
			if budget >= L:
				_poly(s, r["colour"], tw * 0.95)
				budget -= L
				head = s[s.size() - 1]
				continue
			var part := PackedVector2Array([s[0]])
			for i in range(1, s.size()):
				if cum[i] <= budget:
					part.append(s[i])
				else:
					var k := (budget - cum[i - 1]) / maxf(cum[i] - cum[i - 1], 1e-9)
					part.append(s[i - 1].lerp(s[i], k))
					break
			_poly(part, r["colour"], tw * 0.95)
			head = part[part.size() - 1]
			budget = -1.0
			break
		if p < 1.0:
			draw_circle(head + Vector2(u, u) * 0.25, tw * 1.05, Color(ink, 0.18), true, -1.0, true)
			draw_circle(head, tw * 1.05, Style.PAPER, true, -1.0, true)
			draw_circle(head, tw * 0.7, r["colour"], true, -1.0, true)

	_draw_smoke(u)
	_draw_clouds(u, false)

	# the host's rings
	var h := _station_index(host)
	var cam: Camera3D = world.cam
	var r_dot := u * 2.6
	if h >= 0 and t > world.IDLE:
		var c: Color = _stations[h]["colour"]
		var hp := cam.unproject_position(_stations[h]["p"])
		var ramp := clampf((t - world.IDLE) / 0.6, 0.0, 1.0)
		for k in 3:
			var ph := fmod((t - world.IDLE) * 0.55 + k / 3.0, 1.0)
			var rad := r_dot * 1.1 + ph * u * 10.0
			draw_arc(hp, rad, 0.0, TAU, 64, Color(c, (1.0 - ph) * 0.85 * ramp), u * 0.45, true)

	# the stable dots
	for i in _stations.size():
		var st: Dictionary = _stations[i]
		var p := cam.unproject_position(st["p"])
		var r := r_dot
		if i == h and t > world.IDLE:
			var b := clampf((t - world.IDLE) / 0.5, 0.0, 1.0)
			r *= 1.0 + 0.25 * sin(b * PI) + 0.12 * b
		draw_circle(p + Vector2(u, u) * 0.45, r, Color(ink, 0.28), true, -1.0, true)
		draw_circle(p, r, Style.PAPER, true, -1.0, true)
		draw_circle(p, r * 0.8, st["colour"], true, -1.0, true)
		var icon := BanzukeInk.stable_icon(st["id"])
		if icon:
			var s := r * 0.8 * 1.35
			draw_texture_rect(icon, Rect2(p - Vector2(s, s) * 0.5, Vector2(s, s)), false, Style.PAPER)


func _draw_smoke(u: float) -> void:
	var cam: Camera3D = world.cam
	var drift := Vector3(_wind.x, 0.0, _wind.y)
	for s in _smoke:
		for k in 5:
			var ph := fmod(t * 0.16 + k / 5.0, 1.0)
			var p: Vector3 = s + Vector3.UP * (0.8 + ph * 7.0) + drift * ph * 6.0
			var sp := cam.unproject_position(p)
			var r := u * (0.6 + ph * 2.0)
			var a := (1.0 - ph) * smoothstep(0.0, 0.1, ph) * 0.9
			draw_circle(sp + Vector2(r, r) * 0.25, r, Color(Style.SHADE, a * 0.6), true, -1.0, true)
			draw_circle(sp, r, Color(Style.PAPER, a), true, -1.0, true)


## Bean-shaped Memphis clouds drifting with the wind: their flat shadows on the
## ground first (`shadows`), the clouds themselves later.
func _draw_clouds(u: float, shadows: bool) -> void:
	var cam: Camera3D = world.cam
	var lobes := [Vector3(-0.75, 0.0, 0.15), Vector3(0.0, 0.0, -0.2), Vector3(0.7, 0.0, 0.1), Vector3(0.1, 0.0, 0.35)]
	var radii := [0.62, 0.9, 0.7, 0.75]
	for c in _clouds:
		var x := fposmod(c["x"] + _wind.x * t * 0.0025 * c["speed"] + 0.15, 1.3) - 0.15
		var y := fposmod(c["y"] + _wind.y * t * 0.0025 * c["speed"] + 0.15, 1.3) - 0.15
		var centre := Vector3((x - 0.5) * world.MAP_SIZE, CLOUD_HEIGHT, (y - 0.5) * world.MAP_SIZE)
		if shadows:
			centre += Vector3(3.0, -CLOUD_HEIGHT, 3.0)
		var sz: float = c["size"]
		# one outline: the lobes' circles merged, so overlaps don't darken
		var shape := PackedVector2Array()
		var mid := Vector2.ZERO
		var reach := 0.0
		for k in lobes.size():
			var p: Vector3 = centre + lobes[k] * sz
			var sp := cam.unproject_position(p)
			var r := sp.distance_to(cam.unproject_position(p + cam.global_transform.basis.x * radii[k] * sz))
			mid += sp / lobes.size()
			reach = maxf(reach, r)
			var circ := PackedVector2Array()
			for a in 28:
				circ.append(sp + Vector2.from_angle(a * TAU / 28.0) * r)
			if shape.is_empty():
				shape = circ
			else:
				var m := Geometry2D.merge_polygons(shape, circ)
				if not m.is_empty():
					shape = m[0]
		# fade where it would cover a stable's dot
		var near := INF
		for st in _stations:
			near = minf(near, cam.unproject_position(st["p"]).distance_to(mid))
		var alpha := smoothstep(reach * 1.2, reach * 2.6, near)
		if alpha <= 0.0 or shape.size() < 3:
			continue
		if shadows:
			draw_colored_polygon(shape, Color(Style.INK, 0.07 * alpha))
		else:
			var under := shape.duplicate()
			for i in under.size():
				under[i] += Vector2(0, reach * 0.16)
			draw_colored_polygon(under, Color(Style.SHADE.lerp(Color.WHITE, 0.3), alpha))
			draw_colored_polygon(shape, Color(Style.PAPER, alpha))
