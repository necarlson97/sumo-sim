extends Control
## What world_map.gd draws over the land and sea, in screen space from the 3D
## points each frame (so it stays crisp and follows the camera's zoom):
## drifting Memphis clouds and their flat shadows, the subway (near-white tints
## of each line's own colour, with a flat shadow), the visitors' rides filling
## in their stables' hues (side by side where rides share track, a little
## train at the head), smoke from active cones, the host's pulsing rings and
## the stable dots (hue, paper ring, white icon).
##
## Where the track runs through high ground (`tunnel_height` up) it goes into
## a tunnel: the line is dotted there (the rides stay solid), with a stone
## portal at each mouth (3D, world_props.gd `portals`; a flat arch on the print). Runs
## shorter than `tunnel_min` stay in the open, daylight gaps shorter than
## `tunnel_gap` are tunnelled through, and no mouth comes within `tunnel_clear`
## of a station (all in map units, 0..1 across; `--tunnel=H,MIN,GAP` sets them).

const Style = preload("res://style.gd")
const BanzukeInk = preload("res://banzuke_ink.gd")

const LINE_TINT := 0.72        # how far toward white a line's own colour is drawn
const LINE_TINT_PAPER := 0.42  # ... on the print (paper is no lighter than the lines)
const CLOUDS := 6
const CLOUD_HEIGHT := 16.0
const TUNNEL_SAMPLE := 0.002    # map units between height samples along a track
const TRACK_LIFT := 0.2         # the track's points sit this far over the ground (world units)
const PORTAL_INSET := 0.009     # map units: the dots start this far in, behind the portal
const PORTAL := Color(0.6, 0.6, 0.63)          # the arch's stone
const PORTAL_PAPER := Color(0.52, 0.53, 0.57)
const PORTAL_MOUTH := Color(0.2, 0.2, 0.26)    # the dark inside

var tunnel_height := 0.4        # height (sea 0, ~1 the peaks) from which a track is underground
var tunnel_min := 0.025         # shorter runs of high ground stay in the open
var tunnel_gap := 0.015         # shorter daylight between two tunnels is tunnelled through
var tunnel_clear := 0.03        # no mouth this close to a station

var world                      # world_map.gd
var t := 0.0
var host := ""

var _edges := []      # {a, b, cost, pts: PackedVector3Array, cum: PackedFloat32Array, length,
                      #  tunnels / open: [Vector2(from, to)] along cum, mouths: [{p, dir}]}
var _stations := []   # {id, p: Vector3, colour: Color}
var _lines := []      # {colour: Color, legs: [[edge, reversed], ...]}
var _rides := []      # {station, colour, legs: [{e, rev, off}], length, start, dur}
var _smoke := []      # summit points of active cones
var _clouds := []     # {x, y, size, speed}
var _wind := Vector2.RIGHT
var _built := false
var paper := false              # the print: no cloud shadows, flat ink
var _label_layer: Control       # the names, behind everything else here, under the water
var _wave_mat: ShaderMaterial
var _label_ink: ShaderMaterial

# the names' colours: a shade or two off the sea, as if under the water
const LABEL_ISLAND := Color(0.4, 0.47, 0.79)
const LABEL_SEA := Color(0.95, 0.94, 0.9)        # off-white, live and print
const LABEL_FS := 64                                # the size labels' glyphs are rasterized at
const KANJI_FONT := preload("res://fonts/DelaGothicOne-Regular.ttf")     # the live view's kanji
const ISLAND_WEIGHT := 800          # the live view's sans (Style.font) ...
const SEA_WEIGHT := 500             # ... lighter for the sea, widely spaced
const SEA_KANJI_THIN := -0.5        # Dela Gothic One thinned (FontVariation embolden) for the sea
const PRINT_ISLAND_WEIGHT := 0.6    # the print's Yuji Syuku brush (BanzukeInk.font embolden)
const PRINT_SEA_WEIGHT := 0.35
const LABEL_PAPER := Color(0.24, 0.33, 0.53)        # key ink: the print's sea-name shadow
const LABEL_PAPER_ISLAND := Color(0.46, 0.57, 0.69)  # the print's sea (blue ink on paper), a shade or two darker


func _build() -> void:
	_built = true
	_label_layer = Control.new()
	_label_layer.set_anchors_preset(Control.PRESET_FULL_RECT)
	_label_layer.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_label_layer.show_behind_parent = true
	_wave_mat = ShaderMaterial.new()
	_wave_mat.shader = load("res://world_label_water.gdshader")
	add_child(_label_layer)
	_label_layer.draw.connect(func(): _draw_labels(_label_layer))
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
			pts.append(world.ground(m.x, m.y, TRACK_LIFT))
			cum.append(acc)
		var ed := {"a": int(e["a"]), "b": int(e["b"]), "cost": float(e["cost"]), "pts": pts,
			"cum": cum, "length": acc}
		_find_tunnels(ed, e["path"])
		_edges.append(ed)
	if world.props:
		var mouths := []
		for ed in _edges:
			mouths.append_array(ed["mouths"])
		world.props.portals(mouths)
	for ln in d["lines"]:
		var legs := []
		var st: Array = ln["stations"]
		for k in st.size() - 1:
			var ei := _edge_between(int(st[k]), int(st[k + 1]))
			if ei >= 0:
				legs.append([ei, _edges[ei]["a"] != int(st[k])])
		_lines.append({"colour": Color(str(ln["colour"])), "legs": legs})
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


## The edge's tunnels from the ground height under its path: runs at or above
## `tunnel_height`, short gaps closed, short runs dropped, kept off the stations.
func _find_tunnels(ed: Dictionary, path: Array) -> void:
	var cum: PackedFloat32Array = ed["cum"]
	var L: float = ed["length"]
	var runs := []
	var inside := false
	var from := 0.0
	for i in range(1, path.size()):
		var a := Vector2(path[i - 1][0], path[i - 1][1])
		var b := Vector2(path[i][0], path[i][1])
		var seg := cum[i] - cum[i - 1]
		var k := maxi(1, ceili(seg / TUNNEL_SAMPLE))
		for j in k + (1 if i == path.size() - 1 else 0):
			var f := float(j) / k
			var m := a.lerp(b, f)
			var at := cum[i - 1] + seg * f
			var high: bool = world.height_at(m.x, m.y) >= tunnel_height
			if high and not inside:
				from = at
			elif inside and not high:
				runs.append(Vector2(from, at))
			inside = high
	if inside:
		runs.append(Vector2(from, L))
	var merged := []
	for r in runs:
		if not merged.is_empty() and r.x - merged[-1].y < tunnel_gap:
			merged[-1].y = r.y
		else:
			merged.append(r)
	var tunnels := []
	for r in merged:
		var c := Vector2(maxf(r.x, tunnel_clear), minf(r.y, L - tunnel_clear))
		if c.y - c.x >= tunnel_min:
			tunnels.append(c)
	var open := []
	var at := 0.0
	var mouths := []
	for r in tunnels:
		open.append(Vector2(at, r.x))
		at = r.y
		for end in [[r.x, 1.0], [r.y, -1.0]]:
			var p := _point_at(ed, end[0])
			var q := _point_at(ed, end[0] + end[1] * 0.004)
			mouths.append({"p": p - Vector3(0, TRACK_LIFT, 0), "dir": q - p})
	open.append(Vector2(at, L))
	ed["tunnels"] = tunnels
	ed["open"] = open
	ed["mouths"] = mouths


static func _point_at(ed: Dictionary, at: float) -> Vector3:
	var pts: PackedVector3Array = ed["pts"]
	var cum: PackedFloat32Array = ed["cum"]
	for i in range(1, cum.size()):
		if cum[i] >= at:
			return pts[i - 1].lerp(pts[i], (at - cum[i - 1]) / maxf(cum[i] - cum[i - 1], 1e-9))
	return pts[pts.size() - 1]


## The piece of screen polyline `s` (arc lengths `cum`) from `a` to `b`.
static func _clip(s: PackedVector2Array, cum: PackedFloat32Array, a: float, b: float) -> PackedVector2Array:
	var out := PackedVector2Array()
	if b <= a:
		return out
	for i in range(1, s.size()):
		var c0 := cum[i - 1]
		var c1 := cum[i]
		if c1 < a:
			continue
		var d := maxf(c1 - c0, 1e-9)
		if out.is_empty():
			out.append(s[i - 1].lerp(s[i], clampf((a - c0) / d, 0.0, 1.0)))
		if c1 >= b:
			out.append(s[i - 1].lerp(s[i], clampf((b - c0) / d, 0.0, 1.0)))
			break
		out.append(s[i])
	return out


## `s` drawn in the open only.
func _poly_open(s: PackedVector2Array, cum: PackedFloat32Array, open: Array,
		colour: Color, width: float) -> void:
	for r in open:
		_poly(_clip(s, cum, r.x, r.y), colour, width)


## `s` dotted through the tunnels (starting inside the portals), a dot every
## `gap` px on the screen.
func _dots_tunnels(s: PackedVector2Array, cum: PackedFloat32Array, tunnels: Array,
		colour: Color, radius: float, gap: float) -> void:
	for r in tunnels:
		var part := _clip(s, cum, r.x + PORTAL_INSET, r.y - PORTAL_INSET)
		if part.size() < 2:
			continue
		var total := 0.0
		for i in range(1, part.size()):
			total += part[i].distance_to(part[i - 1])
		var count := maxi(1, roundi(total / gap))
		var step := total / count
		var want := step * 0.5
		var acc := 0.0
		for i in range(1, part.size()):
			var a := part[i - 1]
			var b := part[i]
			var d := a.distance_to(b)
			while want <= acc + d and d > 0.0:
				draw_circle(a.lerp(b, (want - acc) / d), radius, colour, true, -1.0, true)
				want += step
			acc += d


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
	return size.y * 0.0085 * pow(world.zoom_scale(), 0.8)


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
	if not paper:
		_draw_clouds(u, true)
		_draw_wakes(u)
		_draw_whales(u)

	# the subway
	var sh := Vector2(u, u) * 0.4
	for ln in _lines:
		for leg in ln["legs"]:
			var e: Dictionary = _edges[leg[0]]
			var s := _leg_screen(leg[0], false, 0.0)
			for i in s.size():
				s[i] += sh
			_poly_open(s, e["cum"], e["open"], Color(ink, 0.2), u)
			_dots_tunnels(s, e["cum"], e["tunnels"], Color(ink, 0.2), u * 0.3, u * 1.1)
	var tint := LINE_TINT_PAPER if paper else LINE_TINT
	for ln in _lines:
		var lc: Color = ln["colour"].lerp(Color.WHITE, tint)
		for leg in ln["legs"]:
			var e: Dictionary = _edges[leg[0]]
			var s := _leg_screen(leg[0], false, 0.0)
			_poly_open(s, e["cum"], e["open"], lc, u)
			_dots_tunnels(s, e["cum"], e["tunnels"], lc, u * 0.3, u * 1.1)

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
			var part := _clip(s, cum, 0.0, budget)
			_poly(part, r["colour"], tw * 0.95)
			head = part[part.size() - 1] if part.size() > 0 else s[0]
			break
		if p < 1.0:
			draw_circle(head + Vector2(u, u) * 0.25, tw * 1.05, Color(ink, 0.18), true, -1.0, true)
			draw_circle(head, tw * 1.05, Style.PAPER, true, -1.0, true)
			draw_circle(head, tw * 0.7, r["colour"], true, -1.0, true)

	if paper:
		_draw_portals(u)   # the live view has 3D ones (world_props.gd portals)
	_draw_smoke(u)
	if not paper:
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


## A little grey arch at each tunnel mouth, standing up on the screen, the
## track running into its dark opening.
func _draw_portals(u: float) -> void:
	var cam: Camera3D = world.cam
	var w := u * 1.6          # half width
	var leg_h := u * 0.7      # straight sides below the arch
	var stone := PORTAL_PAPER if paper else PORTAL
	for e in _edges:
		for m in e["mouths"]:
			var p := cam.unproject_position(m["p"]) + Vector2(0.0, u * 0.45)
			draw_colored_polygon(_arch(p + Vector2(u, u) * 0.3, w, leg_h), Color(Style.INK, 0.2))
			draw_colored_polygon(_arch(p, w, leg_h), stone)
			draw_colored_polygon(_arch(p, w * 0.58, leg_h * 0.75), PORTAL_MOUTH)


## An arch (straight sides `leg_h` tall under a half circle `w` across) on
## base midpoint `p`.
static func _arch(p: Vector2, w: float, leg_h: float) -> PackedVector2Array:
	var out := PackedVector2Array([p + Vector2(w, 0.0)])
	var top := p - Vector2(0.0, leg_h)
	for k in 17:
		var a := PI * k / 16.0
		out.append(top + Vector2(cos(a) * w, -sin(a) * w))
	out.append(p - Vector2(w, 0.0))
	return out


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


## A ring on the water (y = 0) round `c`, radii rx (along yaw) and rz, on screen.
func _water_ring(c: Vector3, rx: float, rz: float, yaw := 0.0, seg := 28) -> PackedVector2Array:
	var cam: Camera3D = world.cam
	var out := PackedVector2Array()
	var along := Vector3(sin(yaw), 0.0, cos(yaw))
	var across := Vector3(along.z, 0.0, -along.x)
	for i in seg:
		var a := TAU * i / seg
		out.append(cam.unproject_position(Vector3(c.x, 0.03, c.z) + along * cos(a) * rx + across * sin(a) * rz))
	return out


## White V wakes spreading behind each sailing boat (world_props.gd), fading
## as the boat slows at the ends of its run.
func _draw_wakes(u: float) -> void:
	var cam: Camera3D = world.cam
	if world.props == null:
		return
	for bt in world.props.boats:
		var pace: float = bt["pace"]
		if pace < 0.1:
			continue
		var dir: Vector3 = bt["dir"]
		var stern: Vector3 = bt["pos"] - dir * 0.5 * world.props.BOAT_SCALE
		stern.y = 0.03
		for side in [-1.0, 1.0]:
			var arm := (-dir).rotated(Vector3.UP, side * 0.32)
			var steps := 7
			for k in steps:
				var p0: Vector3 = stern + arm * (2.7 * world.props.BOAT_SCALE * pace * k / steps)
				var p1: Vector3 = stern + arm * (2.7 * world.props.BOAT_SCALE * pace * (k + 1) / steps)
				var a := pace * 0.75 * (1.0 - float(k) / steps)
				draw_line(cam.unproject_position(p0), cam.unproject_position(p1), Color(1, 1, 1, a), u * 0.12, true)


## Now and then a whale surfaces at each spot in world.json props "whales": a
## dark back breaks the water, a ripple spreads, and it blows a spout.
func _draw_whales(u: float) -> void:
	var cam: Camera3D = world.cam
	var period := 11.0
	var list: Array = world.data.get("props", {}).get("whales", [])
	for k in list.size():
		var local := fmod(t + k * 5.3, period)
		if local > 3.2:
			continue
		var c: Vector3 = world.ground(list[k][0], list[k][1])
		c.y = 0.0
		var yaw := float(k) * 2.1 + 0.6
		# ripple
		var rr := 0.7 + local * 1.1
		var ring := _water_ring(c, rr, rr)
		ring.append(ring[0])
		draw_polyline(ring, Color(1, 1, 1, 0.55 * (1.0 - local / 3.2)), u * 0.22, true)
		# the back: up, then down again
		var up := smoothstep(0.0, 0.4, local) * (1.0 - smoothstep(2.2, 3.0, local))
		if up > 0.02:
			var back := _water_ring(c, 1.0 * up, 0.38 * up, yaw)
			draw_colored_polygon(back, Color(0.33, 0.42, 0.7, 0.95))
			var fin := cam.unproject_position(c + Vector3(sin(yaw), 0.0, cos(yaw)) * -0.9 * up)
			draw_circle(fin, u * 0.35 * up, Color(0.33, 0.42, 0.7, 0.95), true, -1.0, true)
		# the spout
		for j in 4:
			var ph := clampf((local - 0.3 - j * 0.12) / 1.4, 0.0, 1.0)
			if ph <= 0.0 or ph >= 1.0:
				continue
			var p := cam.unproject_position(c + Vector3.UP * (0.3 + ph * 2.4) + Vector3(0.3 * j - 0.45, 0, 0) * ph)
			draw_circle(p, u * (0.3 + ph * 0.55), Color(Style.PAPER, 0.9 * (1.0 - ph)), true, -1.0, true)


func _process(_delta: float) -> void:
	if _label_layer == null:
		return
	if paper and _label_ink == null:
		_label_ink = ShaderMaterial.new()
		_label_ink.shader = load("res://banzuke_ink.gdshader")
		_label_ink.set_shader_parameter("thin_ink", Color(0.86, 0.87, 0.9))   # thin ink goes pale, not brown
	_label_layer.material = _label_ink if paper else _wave_mat
	_wave_mat.set_shader_parameter("t", t)
	_label_layer.queue_redraw()


## The names from world.json "labels" (sumo/worldlabels.py), drawn on the label
## layer `ci` (under the water: world_label_water.gdshader): each island's
## English name ("Fire Turtle") along its curve over the island and its kanji
## under it, a shade or two darker than the sea's own blue (on the print too); the sea's
## lighter, widely spaced, in off-white, English in the top half, kanji in the
## bottom. Sans (and Dela Gothic One) live, Yuji Syuku on the print. They
## fade as the camera zooms in on the host.
func _draw_labels(ci: CanvasItem) -> void:
	var labels: Dictionary = world.data.get("labels", {})
	if labels.is_empty():
		return
	var fade: float = 1.0 - world.zoom_amount()
	if fade <= 0.0:
		return
	# the live view in the bold sans (kanji in Dela Gothic One), the print in the
	# ink banzuke's brush, Yuji Syuku, for both; the sea lighter than the islands
	var island_en: Font = BanzukeInk.font(PRINT_ISLAND_WEIGHT) if paper else Style.font(ISLAND_WEIGHT)
	var island_kj: Font = BanzukeInk.font(PRINT_ISLAND_WEIGHT) if paper else KANJI_FONT
	var sea_en: Font = BanzukeInk.font(PRINT_SEA_WEIGHT) if paper else Style.font(SEA_WEIGHT)
	var sea_kj: Font = BanzukeInk.font(PRINT_SEA_WEIGHT) if paper else _sea_kanji_font()
	for il in labels.get("islands", []):
		var c := Color(LABEL_PAPER_ISLAND, fade) if paper else Color(LABEL_ISLAND, fade)
		_text_on_path(ci, str(il["name"]).to_upper(), il["path"], float(il["size"]), island_en, 0.14, c, 0.7)
		if il.has("kanji_path"):
			_text_on_path(ci, str(il["kanji"]), il["kanji_path"], float(il["kanji_size"]), island_kj, 0.18, c, 0.92)
	var sea: Dictionary = labels.get("sea", {})
	if not sea.is_empty():
		var c := Color(LABEL_SEA, (1.0 if paper else 0.9) * fade)
		# on the print, off-white on pale blue needs a faint key-ink shadow to read
		var shadow := Color(LABEL_PAPER, 0.55 * fade) if paper else Color(0, 0, 0, 0)
		_text_on_path(ci, str(sea["name"]).to_upper(), sea["path"], float(sea["size"]), sea_en, 0.6, c, 0.7, shadow)
		if sea.has("kanji_path"):
			_text_on_path(ci, str(sea["kanji"]), sea["kanji_path"], float(sea["kanji_size"]), sea_kj, 0.9, c, 0.92, shadow)


var _sea_kanji: FontVariation


func _sea_kanji_font() -> Font:
	if _sea_kanji == null:
		_sea_kanji = FontVariation.new()
		_sea_kanji.base_font = KANJI_FONT
		_sea_kanji.variation_embolden = SEA_KANJI_THIN
	return _sea_kanji


## `text` centred along `path` (map units, on the water), letters upright on it,
## `size` map units tall (a capital's height, or a kanji's: `ink_share` is that
## height as a share of the font size), `spacing` em between letters.
## The glyphs are always rasterized at LABEL_FS and scaled to size, so they
## don't pop from one pixel size to the next as the camera moves (and the
## ripple shader, working in the glyph atlas's pixels, moves with them).
func _text_on_path(ci: CanvasItem, text: String, path: Array, size_map: float, font: Font, spacing: float,
		colour: Color, ink_share: float, shadow := Color(0, 0, 0, 0)) -> void:
	var cam: Camera3D = world.cam
	var pts := PackedVector2Array()
	for q in path:
		pts.append(cam.unproject_position(Vector3((q[0] - 0.5) * world.MAP_SIZE, 0.05, (q[1] - 0.5) * world.MAP_SIZE)))
	if pts.size() < 2:
		return
	var cum := PackedFloat32Array([0.0])
	for i in range(1, pts.size()):
		cum.append(cum[i - 1] + pts[i].distance_to(pts[i - 1]))
	var total: float = cum[cum.size() - 1]
	var mid := Vector3((path[path.size() / 2][0] - 0.5) * world.MAP_SIZE, 0.05, (path[path.size() / 2][1] - 0.5) * world.MAP_SIZE)
	var px_per_unit := cam.unproject_position(mid).distance_to(cam.unproject_position(mid + cam.global_transform.basis.x))
	var tall: float = size_map * world.MAP_SIZE * px_per_unit       # on screen
	var k: float = tall / (ink_share * LABEL_FS)                     # screen px per font px
	var widths := []
	var width := 0.0
	for i in text.length():
		var w := (font.get_string_size(text.substr(i, 1), HORIZONTAL_ALIGNMENT_LEFT, -1, LABEL_FS).x + spacing * LABEL_FS) * k
		widths.append(w)
		width += w
	width -= spacing * LABEL_FS * k
	var s := (total - width) * 0.5
	for i in text.length():
		var w: float = widths[i]
		var gw := w - spacing * LABEL_FS * k
		var at := s + gw * 0.5
		s += w
		# placed at its middle, turned to the chord across its own width (a
		# kink in the path can't twist one letter against its neighbours)
		var p := _point_along(pts, cum, at)
		var ang := (_point_along(pts, cum, at + gw * 0.5) - _point_along(pts, cum, at - gw * 0.5)).angle()
		ci.draw_set_transform(p, ang, Vector2(k, k))
		var at_px := Vector2(-gw * 0.5 / k, ink_share * LABEL_FS * 0.5)
		if shadow.a > 0.0:
			ci.draw_char(font, at_px + Vector2(1, 1) * LABEL_FS * 0.045, text.substr(i, 1), LABEL_FS, shadow)
		ci.draw_char(font, at_px, text.substr(i, 1), LABEL_FS, colour)
	ci.draw_set_transform(Vector2.ZERO, 0.0)


static func _point_along(pts: PackedVector2Array, cum: PackedFloat32Array, at: float) -> Vector2:
	var n := pts.size()
	if at <= 0.0:
		return pts[0] + (pts[1] - pts[0]).normalized() * at
	if at >= cum[n - 1]:
		return pts[n - 1] + (pts[n - 1] - pts[n - 2]).normalized() * (at - cum[n - 1])
	var seg := 1
	while seg < n - 1 and cum[seg] < at:
		seg += 1
	var k := (at - cum[seg - 1]) / maxf(cum[seg] - cum[seg - 1], 1e-6)
	return pts[seg - 1].lerp(pts[seg], k)

