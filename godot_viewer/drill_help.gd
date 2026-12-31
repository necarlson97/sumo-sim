extends Node3D
## A strategy drill's helpers (sumo/stages/ Drills / DrillsAll), drawn as flat
## Memphis marks in the gyoji's robe colour (the stage's doing, as the hint arrow and
## the press are; the squiggles and wobbles in the wrestler's own), each a ribbon with a
## paper edge like the icons' stickers:
##   lift      the lift assist pushing B up (DrillsAll.lift_assist): the chevrons
##             (assets/icons/chevrons.png) over B's head, bobbing up, bigger the larger a
##             share of B's weight it lifts (CHEV_FULL), popping in and out with it
##   sticky    a hold the sticky belt made or keeps (Drills.belt_snap, Grip.sticky): a
##             squiggle from the hand to the belt's surface under the hold's anchor (a
##             snapped hold latches as far off the belt as the hand was); thicker and
##             tighter while the hold is past where it would have torn without the snap;
##             depth tested (in the world, hidden by bodies in front), unlike the other marks
##   charge    dodge's charge line (Drills.hh_aim): a dashed lane on the clay from B's
##             start along the way it walks, and a dashed tick from A's start across to
##             it with the aim beside A in cm ("aimed 100 cm aside"; none at the gate)
##   beat      helped strike's thrust clock: a target ring on B per hand where it strikes,
##             swelling and filled while that hand drives, small and empty while it reloads
##   weak      pull's dummy weakened over its toes (Drills.pull_overcommit): a wobble line
##             with round ends either side of each of B's knees, a progress bar of how much:
##             a paper-white track the whole length, filled from the bottom in B's own colour by the
##             share of strength taken off its giving muscles (row "weak"; 1 fills it: no
##             muscle left, and replays before 2026-12-16, which only said that it was)
##   pull      pull / pull_still: an arrow from each hold on B along that hand's whole force on them
##             (row "pull" [3]: minus the grip's force on A's hand, world; replays before 2026-12-29 only its part
##             along B -> A, what the yank reward and the pull assist measure, drawn flat), as long and wide as it, in A's
##             colour (solid, and wide enough that its paper edge never outweighs it: a pale or thin one read as
##             white, as the help's marks); the pull assist's push on top of it
##             dashed in the robe colour, stacked on the arrow's end (dashed: help, whatever A's colour);
##             each fresh pull (the tracker's count going up) bursts a ring of ticks at the hold
## The verdict's thumbs (event_icons.gd `helped`) also come from here: `helped`.
##
## From the replay's "drill_help" (sumo/replay.py): {helped, type, b_head, knees, b_weight,
## rows (per frame null or {sticky, belt, lift, beat, weak, pull}), charge}.

const Style = preload("res://style.gd")
const DohyoShape = preload("res://dohyo_shape.gd")

const EDGE := 0.012           # m of paper edge round every overlay ribbon
const CAP_COS := [1.0, 0.8660254, 0.5, 0.0, -0.5, -0.8660254, -1.0, -0.8660254, -0.5, 0.0, 0.5, 0.8660254, 1.0]   # a round cap's 12 steps
const CAP_SIN := [0.0, 0.5, 0.8660254, 1.0, 0.8660254, 0.5, 0.0, -0.5, -0.8660254, -1.0, -0.8660254, -0.5, 0.0]
const EventIcons = preload("res://event_icons.gd")
const CHEV_FULL := 1.0        # x B's weight lifted: the chevrons at full size
const CHEV_SIZE := Vector2(0.2, 0.42)   # m, the art's square at none / CHEV_FULL
const CHEV_ABOVE := 0.06      # m between the top of B's head and the art's bottom
const CHEV_BOB := 0.05        # m it rises and drops back ...
const CHEV_HZ := 2.0          # ... this often a second
const CHEV_EASE := 0.12       # s: its size follows the force over about this long (so it pops, not flickers)
const SQ_LINE := Vector2(0.012, 0.02)  # m stroke: latched / past its tear reach
const SQ_WAVE := Vector2(0.07, 0.045)  # m wavelength, likewise
const SQ_AMP := 0.014         # m
const SQ_SPEED := 2.0         # waves a second along it (toward the belt)
const SQ_LIFT := 0.003        # m the colour sits toward the eye off its paper edge (both depth tested)
const SQ_MIN := 0.015         # m: closer than this, only a dot on the belt
const LANE_W := 0.03          # m
const LANE_DASH := Vector2(0.18, 0.12)   # m dash, gap
const LANE_LEN := 4.0         # m from B's start
const LIFT := 0.006           # m above the clay
const BEAT_R := Vector2(0.05, 0.085)     # m: the target ring reloading / driving
const BEAT_LINE := 0.012
const BEAT_OUT := 0.03        # m toward A off B's surface, so it isn't inside them
const WOBBLE_LEN := 0.2       # m, each wobble line end to end (round caps included): the bar's full length
const WOBBLE_W := 0.02        # m, its stroke
const WOBBLE_OFF := 0.13      # m either side of the knee, along the screen
const WOBBLE_HZ := 0.6        # waves a second
const WOBBLE_FILL_L := 0.6    # the fill no lighter than this OKLab L (pale prop greys darkened), so it reads
const PULL_LEN := 0.8         # m of arrow per B's weight of pull (a counted pull, ~0.16 x A's weight, ~0.15 m)
const PULL_MAX := 0.9         # m: the longest arrow (own and assist together)
const PULL_MIN := 20.0        # N: a hold pulling less draws no arrow
const PULL_W := Vector2(0.024, 0.04)   # m stroke: a light pull / one of B's weight (2 x EDGE at least)
const PULL_HEAD := 0.045      # m, the arrowhead's barbs
const PULL_DASH := Vector2(0.05, 0.035)   # m dash, gap of the assist's part
const PULL_BURST := 0.35      # s a fresh pull's ring of ticks lasts
const PULL_BURST_R := Vector2(0.05, 0.13)   # m: the ticks' ring at its start / end

var dt := 0.02
var helped := false
var rows: Array = []
var robe := Style.CORAL
var b_colour := Style.CORAL   # the dummy's own (the wobbly knees are theirs)
var a_colour := Style.CORAL   # wrestler A's own (the sticky holds' squiggles are theirs)
var _bodies: Array = []
var _head: Node3D
var _head_r := 0.11
var _knees: Array = []
var _b_weight := 1500.0
var _grips: Array = []        # A's grip rows (event_icons' "grips")
var _gf := 10                 # fields per hand
var _shapes := {}             # body -> [[geom transform in the body, radius, capsule height (0: sphere)]]
var _charge := {}
var _dohyo := false
var _mesh := ArrayMesh.new()
var _v := PackedVector3Array()     # the surface being built: its vertices ...
var _c := PackedColorArray()       # ... and their colours
var _charge_tris: Array = []       # the charge lane's triangles on the clay (it never moves): built once
var _over_mat: StandardMaterial3D
var _floor_mat: StandardMaterial3D
var _world_mat: StandardMaterial3D   # depth tested: the squiggles, hidden by bodies in front
var _mi: MeshInstance3D
var _label: Label3D
var _chev: MeshInstance3D
var _chev_k := PackedFloat32Array()   # per frame, the chevrons' size share (0: none), eased
var _any_lift := false
var _pull_t := PackedFloat32Array()   # the replay times of each fresh pull (the "pull" rows' count going up)


## False if the replay has no drill helpers (then nothing is built). `a_prefix` is
## wrestler A's, whose holds the sticky belt helps.
func setup(data: Dictionary, bodies: Array, colour: Color, a_prefix: String, b_tint: Color, a_tint: Color = Style.CORAL) -> bool:
	var h = data.get("drill_help")
	if not h is Dictionary:
		return false
	dt = data["dt"]
	_bodies = bodies
	robe = colour
	b_colour = b_tint
	a_colour = a_tint
	helped = bool(h.get("helped", false))
	rows = h.get("rows", [])
	_b_weight = maxf(float(h.get("b_weight", 1500.0)), 1.0)
	_head = bodies[int(h["b_head"])] if h.has("b_head") else null
	for k in h.get("knees", []):
		_knees.append(bodies[int(k)])
	for g in data["geoms"]:
		if _head and int(g["body"]) == int(h["b_head"]) and str(g["name"]).ends_with("head"):
			_head_r = float(g["size"][0])
		if str(g["type"]) in ["capsule", "sphere"]:     # (for _surface: a hold's nearest skin)
			var q: Array = g["quat"]
			var gp: Array = g["pos"]
			if not _shapes.has(int(g["body"])):
				_shapes[int(g["body"])] = []
			_shapes[int(g["body"])].append([Transform3D(Basis(Quaternion(q[0], q[1], q[2], q[3])), Vector3(gp[0], gp[1], gp[2])),
				float(g["size"][0]), float(g["size"][1]) if str(g["type"]) == "capsule" else 0.0])
	_gf = (data.get("grip_fields", []) as Array).size()
	if _gf == 0:
		_gf = 10
	for ev in data.get("events", []):
		if str(ev["prefix"]) == a_prefix:
			_grips = ev["grips"]
	_dohyo = DohyoShape.in_replay(data)
	if h.has("charge"):
		_charge = h["charge"]
	_over_mat = _material(false)
	_floor_mat = _material(true)
	_world_mat = _material(true)
	_world_mat.render_priority = 0
	_ease_lift()
	_find_pulls()
	var art := EventIcons._material("chevrons")
	if art != null and _head != null and _any_lift:
		_chev = MeshInstance3D.new()
		_chev.mesh = EventIcons._mesh(EventIcons.BOTTOM)
		_chev.material_override = art
		_chev.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		_chev.set_instance_shader_parameter("tint", robe)
		_chev.visible = false
		add_child(_chev)
	_mi = MeshInstance3D.new()
	_mi.mesh = _mesh
	_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(_mi)
	if not _charge.is_empty() and absf(float(_charge.get("aim", 0.0))) > 1e-3:
		_label = Label3D.new()
		_label.text = "aimed %d cm aside" % roundi(100.0 * absf(float(_charge["aim"])))
		_label.font = Style.font(800)
		_label.font_size = 28
		_label.pixel_size = 0.004
		_label.modulate = robe.darkened(0.25)
		_label.outline_size = 12
		_label.outline_modulate = Style.PAPER
		_label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		_label.no_depth_test = true
		_label.render_priority = 11
		_label.outline_render_priority = 10
		add_child(_label)
	return true


func _material(floor: bool) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	m.vertex_color_use_as_albedo = true
	m.cull_mode = BaseMaterial3D.CULL_DISABLED
	if floor:
		m.render_priority = -115 if Style.outline_over() else 11   # as event_icons' floor art
	else:
		m.no_depth_test = true
		m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		m.render_priority = 12
	return m


## The lift's per-frame size share, eased toward the force's (up and down) so it
## swells and shrinks instead of flickering with the holds' jitter.
func _ease_lift() -> void:
	_chev_k.resize(rows.size())
	var k := 0.0
	var a := clampf(dt / CHEV_EASE, 0.0, 1.0)
	for i in rows.size():
		var r = rows[i]
		var goal := 0.0
		if r is Dictionary and r.has("lift"):
			goal = clampf(float(r["lift"]) / (_b_weight * CHEV_FULL), 0.0, 1.0) * 0.8 + 0.2
		k += (goal - k) * a
		_chev_k[i] = k if k > 0.02 else 0.0
		_any_lift = _any_lift or _chev_k[i] > 0.0


func _row(t: float):
	if rows.is_empty():
		return null
	return rows[clampi(int(round(maxf(t, 0.0) / dt)), 0, rows.size() - 1)]


func _ground(x: float, z: float) -> Vector3:
	return Vector3(x, (DohyoShape.ground_y(x, z) if _dohyo else 0.0) + LIFT, z)


func update(t: float) -> void:
	if _mi == null:
		return
	_mesh.clear_surfaces()
	var cam := get_viewport().get_camera_3d()
	if cam == null:
		return
	var over: Array = []          # [polyline (PackedVector3Array), width, colour, closed]
	var world: Array = []         # the same, depth tested
	if _charge_tris.is_empty():
		_draw_charge(_charge_tris)
	var floor_tris := _charge_tris     # [a, b, c, colour] flat on the clay
	_draw_lift(t)
	var r = _row(t)
	if r is Dictionary:
		if r.has("sticky"):
			_draw_sticky(world, r, t, cam)
		if r.has("beat"):
			_draw_beat(over, r["beat"], cam)
		if r.has("weak"):
			_draw_weak(over, float(r["weak"]), t, cam)
		if r.has("pull"):
			_draw_pull(over, r["pull"], t, cam)
	if not floor_tris.is_empty():
		_begin()
		for tri in floor_tris:
			_v.append_array([tri[0], tri[1], tri[2]])
			_c.append_array([tri[3], tri[3], tri[3]])
		_end(_floor_mat)
	for set_i in 2:
		var lines: Array = over if set_i == 0 else world
		if lines.is_empty():
			continue
		_begin()
		var eye := cam.global_position
		var sides: Array = []     # each line's unit side vectors, shared by both passes
		for l in lines:
			sides.append(_sides(l[0], l[3], eye))
		for pass_i in 2:      # the paper edges first, then the colour over them
			for li in lines.size():
				var l: Array = lines[li]
				var w: float = l[1] + (2.0 * EDGE if pass_i == 0 else 0.0)
				var c: Color = l[2]
				var pts: PackedVector3Array = l[0]
				if set_i == 1 and pass_i == 1:    # depth tested: lift the colour off its edge
					pts = pts.duplicate()
					for i in pts.size():
						pts[i] += (eye - pts[i]).normalized() * SQ_LIFT
				_ribbon(pts, sides[li], w, Color(Style.PAPER, c.a) if pass_i == 0 else c, l[3], cam, l.size() > 4 and bool(l[4]))
		_end(_over_mat if set_i == 0 else _world_mat)


## A new surface's vertices go into _v / _c, and _end adds them to the mesh in one go
## (until 2026-12-19, an ImmediateMesh call per vertex).
func _begin() -> void:
	_v = PackedVector3Array()
	_c = PackedColorArray()


func _end(mat: Material) -> void:
	if _v.is_empty():
		return
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = _v
	arrays[Mesh.ARRAY_COLOR] = _c
	_mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	_mesh.surface_set_material(_mesh.get_surface_count() - 1, mat)


## The unit vectors across a camera-facing strip along `pts` (world), seen from `eye`.
func _sides(pts: PackedVector3Array, closed: bool, eye: Vector3) -> PackedVector3Array:
	var n := pts.size()
	var sides := PackedVector3Array()
	sides.resize(n)
	for i in n:
		var a := pts[(i - 1 + n) % n] if (closed or i > 0) else pts[i]
		var b := pts[(i + 1) % n] if (closed or i < n - 1) else pts[i]
		sides[i] = (b - a).normalized().cross(eye - pts[i]).normalized()
	return sides


## A camera-facing strip `w` m wide along `pts` (world; `sides` from _sides), into the open
## surface; with `round`, an open one gets a round cap (a disc w across) on each end.
func _ribbon(pts: PackedVector3Array, sides: PackedVector3Array, w: float, c: Color, closed: bool, cam: Camera3D, round := false) -> void:
	var n := pts.size()
	if n < 2:
		return
	var start := _v.size()
	if round and not closed:
		var bx := cam.global_transform.basis.x * 0.5 * w
		var by := cam.global_transform.basis.y * 0.5 * w
		for end in [pts[0], pts[n - 1]]:
			for i in 12:
				_v.append_array([end, end + bx * CAP_COS[i] + by * CAP_SIN[i], end + bx * CAP_COS[i + 1] + by * CAP_SIN[i + 1]])
	var h := 0.5 * w
	var last := n if closed else n - 1
	for i in last:
		var j := (i + 1) % n
		var p0 := pts[i] + sides[i] * h
		var p1 := pts[i] - sides[i] * h
		var q0 := pts[j] + sides[j] * h
		var q1 := pts[j] - sides[j] * h
		_v.append_array([p0, p1, q0, q0, p1, q1])
	_c.resize(_v.size())
	for i in range(start, _v.size()):
		_c[i] = c


## The chevrons over B's head, sized by the share of B's weight the assist lifts.
func _draw_lift(t: float) -> void:
	if _chev == null:
		return
	var k := _chev_k[clampi(int(round(maxf(t, 0.0) / dt)), 0, _chev_k.size() - 1)]
	_chev.visible = k > 0.0
	if not _chev.visible:
		return
	var bob := CHEV_BOB * (0.5 - 0.5 * cos(TAU * CHEV_HZ * t))
	_chev.global_position = _head.global_position + Vector3.UP * (_head_r + CHEV_ABOVE + bob)
	_chev.scale = Vector3.ONE * lerpf(CHEV_SIZE.x, CHEV_SIZE.y, k)
	_chev.set_instance_shader_parameter("fade", clampf(k * 4.0, 0.0, 1.0))


## The nearest point on `body`'s colliders' surface to `p` (world), as Wrestler._skin
## finds it; `p` itself if it has none.
func _surface(body: int, p: Vector3) -> Vector3:
	var best := p
	var best_d := INF
	var xf: Transform3D = (_bodies[body] as Node3D).global_transform
	for sh in _shapes.get(body, []):
		var gx: Transform3D = xf * (sh[0] as Transform3D)
		var lp := gx.affine_inverse() * p
		var half := maxf(0.5 * float(sh[2]) - float(sh[1]), 0.0)
		var c := Vector3(0, clampf(lp.y, -half, half), 0)
		var v := lp - c
		var dist := v.length() - float(sh[1])
		if absf(dist) < best_d and v.length() > 1e-6:
			best_d = absf(dist)
			best = gx * (c + v.normalized() * float(sh[1]))
	return best


## Hand -> belt squiggles for the holds the sticky belt makes or keeps.
func _draw_sticky(over: Array, r: Dictionary, t: float, cam: Camera3D) -> void:
	var f := clampi(int(round(maxf(t, 0.0) / dt)), 0, _grips.size() - 1)
	if _grips.is_empty():
		return
	var g: Array = _grips[f]
	var belt: Array = r.get("belt", [null, null])     # (none in replays from before 2026-11-23 12:00)
	for h in 2:
		var s := int(r["sticky"][h])
		if s == 0:
			continue
		var o := h * _gf
		var body := int(g[o])
		if body < 0 or body >= _bodies.size():
			continue
		var anchor: Vector3 = (_bodies[body] as Node3D).global_transform * Vector3(g[o + 4], g[o + 5], g[o + 6])
		var hand := anchor + Vector3(g[o + 7], g[o + 8], g[o + 9])
		var to: Vector3 = Vector3(belt[h][0], belt[h][1], belt[h][2]) if h < belt.size() and belt[h] != null 			else _surface(body, anchor)
		var c := a_colour if s == 1 else a_colour.darkened(0.2)
		var line := SQ_LINE.x if s == 1 else SQ_LINE.y
		var d := to - hand
		var length := d.length()
		if length < SQ_MIN:
			var dot := PackedVector3Array()
			for i in 8:
				var a := TAU * i / 8.0
				dot.append(to + (cam.global_transform.basis.x * cos(a) + cam.global_transform.basis.y * sin(a)) * 0.012)
			over.append([dot, line, c, true])
			continue
		var along := d / length
		var side := along.cross(cam.global_position - hand).normalized()
		var wave := SQ_WAVE.x if s == 1 else SQ_WAVE.y
		var n := maxi(8, int(length / wave * 8.0))
		var pts := PackedVector3Array()
		for i in n + 1:
			var u := float(i) / n
			var env := sin(PI * u)       # pinned at both ends
			var ph := TAU * (u * length / wave - t * SQ_SPEED)
			pts.append(hand + d * u + side * SQ_AMP * env * sin(ph))
		over.append([pts, line, c, false])


## Each hand's strike target on B: big and filled while it drives, small while it reloads.
func _draw_beat(over: Array, b: Array, cam: Camera3D) -> void:
	var bx := cam.global_transform.basis.x
	var by := cam.global_transform.basis.y
	for h in 2:
		var spot := Vector3(b[2 + h][0], b[2 + h][1], b[2 + h][2])
		spot += (cam.global_position - spot).normalized() * BEAT_OUT
		var drive := int(b[h]) == 1
		var rad := BEAT_R.y if drive else BEAT_R.x
		var ring := PackedVector3Array()
		for i in 20:
			var a := TAU * i / 20.0
			ring.append(spot + (bx * cos(a) + by * sin(a)) * rad)
		over.append([ring, BEAT_LINE, robe, true])
		if drive:      # a filled dot inside, and a cross hair
			var dot := PackedVector3Array()
			for i in 12:
				var a := TAU * i / 12.0
				dot.append(spot + (bx * cos(a) + by * sin(a)) * 0.35 * rad)
			over.append([dot, 0.35 * rad, robe, true])
			for s in [-1.0, 1.0]:
				over.append([PackedVector3Array([spot + bx * s * 1.15 * rad, spot + bx * s * 1.55 * rad]), BEAT_LINE, robe, false])
				over.append([PackedVector3Array([spot + by * s * 1.15 * rad, spot + by * s * 1.55 * rad]), BEAT_LINE, robe, false])


## Wobble lines either side of B's knees while the dummy is weakened, each a progress bar
## of `share` (0..1, the strength taken off): track first, the fill drawn over it.
func _draw_weak(over: Array, share: float, t: float, cam: Camera3D) -> void:
	var bx := cam.global_transform.basis.x
	var by := cam.global_transform.basis.y
	var fill := clampf(share, 0.0, 1.0)
	var full := b_colour
	if full.ok_hsl_l > WOBBLE_FILL_L:
		full.ok_hsl_l = WOBBLE_FILL_L
	# (the caps add half the stroke at each end: the centre line is that much shorter)
	var half := 0.5 * WOBBLE_LEN - 0.5 * WOBBLE_W
	for knee in _knees:
		var at: Vector3 = (knee as Node3D).global_position
		for s in [-1.0, 1.0]:
			var base: Vector3 = at + bx * s * WOBBLE_OFF       # one wavy bar a side
			for part in 2:      # the whole track in paper, then the fill rising in it up to `fill`
				var top := 1.0 if part == 0 else fill
				var n := maxi(2, ceili(12.0 * top) + 1)
				var pts := PackedVector3Array()
				for i in n:
					var u := top * float(i) / (n - 1)
					var ph := TAU * (2.0 * u + WOBBLE_HZ * t)
					pts.append(base + by * lerpf(-half, half, u) + bx * s * 0.012 * sin(ph))
				if part == 1 and top <= 0.0:
					break
				over.append([pts, WOBBLE_W, Style.PAPER if part == 0 else full, false, true])


## The times the "pull" rows' count of fresh pulls goes up.
func _find_pulls() -> void:
	var last := -1
	for i in rows.size():
		var r = rows[i]
		if not (r is Dictionary and r.has("pull")):
			continue
		var n := int(r["pull"][4])
		if last >= 0 and n > last:
			_pull_t.append(i * dt)
		last = n


## Each hold's force on B: an arrow from the hold along it (the whole force, any way: up, down, sideways, a push
## away from A; replays before 2026-12-29 have only its part toward A, drawn flat along B -> A), A's own solid in
## A's colour, the assist's (flat, B -> A) stacked on its end, dashed in the robe colour; a ring of ticks bursting
## at the holds on a fresh pull.
func _draw_pull(over: Array, p: Array, t: float, cam: Camera3D) -> void:
	var dir := Vector3(float(p[2][0]), 0.0, float(p[2][1])).normalized()
	var burst := -1.0
	for pt in _pull_t:
		if t >= pt and t - pt < PULL_BURST:
			burst = (t - pt) / PULL_BURST
	var bx := cam.global_transform.basis.x
	var by := cam.global_transform.basis.y
	for h in 2:
		var hd = p[h]
		if hd == null:
			continue
		var at := Vector3(hd[2][0], hd[2][1], hd[2][2])
		var own_v := dir * maxf(float(hd[0]), 0.0)
		if hd.size() > 3:
			own_v = Vector3(float(hd[3][0]), float(hd[3][1]), float(hd[3][2]))
		var assist_v := dir * maxf(float(hd[1]), 0.0)
		if burst >= 0.0:
			var rad := lerpf(PULL_BURST_R.x, PULL_BURST_R.y, burst)
			var c := Color(a_colour, 1.0 - burst)
			for i in 8:
				var a := TAU * i / 8.0
				var v := bx * cos(a) + by * sin(a)
				over.append([PackedVector3Array([at + v * rad, at + v * (rad + 0.04)]), 0.014, c, false, true])
		var n := own_v.length() + assist_v.length()
		if n < PULL_MIN:
			continue
		var k := minf(n / _b_weight * PULL_LEN, PULL_MAX) / n      # m of arrow per N
		var w := lerpf(PULL_W.x, PULL_W.y, clampf(n / _b_weight, 0.0, 1.0))
		force_arrow(over, at, [[own_v * k, a_colour, false], [assist_v * k, robe, true]], w, cam)


## An arrow from `at` along `segs` ([vector m, colour, dashed], laid end to end: a force and the parts stacked on it),
## each a stroke `w` wide into `over` (this node's overlay ribbons), the head along the last one drawn, in its colour.
func force_arrow(over: Array, at: Vector3, segs: Array, w: float, cam: Camera3D) -> void:
	var p := at
	var last := Vector3.ZERO
	var head_c := a_colour
	for sg in segs:
		var v: Vector3 = sg[0]
		var seg := v.length()
		if seg < 1e-4:
			continue
		var along := v / seg
		if sg[2]:      # dashed, the last dash ending at the segment's end
			var s0 := 0.0
			while s0 < seg:
				var s1 := minf(s0 + PULL_DASH.x, seg)
				over.append([PackedVector3Array([p + along * s0, p + along * s1]), w, sg[1], false, true])
				s0 = s1 + PULL_DASH.y
		else:
			over.append([PackedVector3Array([p, p + v]), w, sg[1], false, true])
		p += v
		last = along
		head_c = sg[1]
	if last == Vector3.ZERO:
		return
	# the arrowhead: two barbs back from the tip, across the arrow as the camera sees it
	var side := last.cross(cam.global_position - p)
	if side.length() < 1e-6:      # (pointing straight at the camera)
		side = cam.global_transform.basis.x
	side = side.normalized()
	var back := last * PULL_HEAD
	over.append([PackedVector3Array([p - back + side * PULL_HEAD * 0.8, p, p - back - side * PULL_HEAD * 0.8]),
		w, head_c, false, true])


## Dodge's charge lane on the clay, and the aim's tick across from A's start.
func _draw_charge(tris: Array) -> void:
	if _charge.is_empty():
		return
	var from := Vector3(_charge["from"][0], 0, _charge["from"][1])
	var dir := Vector3(_charge["dir"][0], 0, _charge["dir"][1]).normalized()
	_dashes(tris, from, from + dir * LANE_LEN, LANE_W, robe)
	var a := Vector3(_charge["a_start"][0], 0, _charge["a_start"][1])
	var foot := from + dir * (a - from).dot(dir)
	if (foot - a).length() > 0.05:
		_dashes(tris, a, foot, 0.7 * LANE_W, robe)
		if _label:      # by the lane, clear of A at its start
			_label.global_position = _ground(foot.x, foot.z) + Vector3.UP * 0.12


func _dashes(tris: Array, a: Vector3, b: Vector3, w: float, c: Color) -> void:
	var d := b - a
	var length := d.length()
	if length < 1e-3:
		return
	var along := d / length
	var side := Vector3(-along.z, 0, along.x) * 0.5 * w
	var s := 0.0
	while s < length:
		var e := minf(s + LANE_DASH.x, length)
		var n := maxi(1, int((e - s) / 0.05))    # a few pieces so it follows the mound
		for i in n:
			var u0 := lerpf(s, e, float(i) / n)
			var u1 := lerpf(s, e, float(i + 1) / n)
			var p0 := a + along * u0
			var p1 := a + along * u1
			var g00 := _ground(p0.x + side.x, p0.z + side.z)
			var g01 := _ground(p0.x - side.x, p0.z - side.z)
			var g10 := _ground(p1.x + side.x, p1.z + side.z)
			var g11 := _ground(p1.x - side.x, p1.z - side.z)
			tris.append([g00, g01, g10, c])
			tris.append([g10, g01, g11, c])
		s += LANE_DASH.x + LANE_DASH.y
