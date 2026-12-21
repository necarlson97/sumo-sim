extends Node3D
## The carry rung's marks (sumo/stages/carry.py), beside its weight gauges (weight_gauge.gd):
##   kg        "62 of 140 kg" over the pair: the kg of B A bears (what the clay doesn't) of what B
##             weighs in this episode, in A's colour; a smaller "stone 200 kg" under it when the
##             `carry_weight` dial has lightened B (so a light carry doesn't read as a strong one).
##             From 2026-12-21's replays (rows' "hold"), "grounded 9% of 15%" under it once the drop meter
##             passes METER_SHOW: the share of B's weight not carried over the last `drop_dwell` s (on the clay or
##             A's legs) against `drop_share` (dropped there, once B touches the clay), coral from METER_WARN; and
##             "18 kg on A's legs" (from 1 kg) while B rests on A's shins or feet (Carry.legs_ground: counted as on the clay),
##             with a disc where it rests, in the pale A's colour the gauge stacks it in (legs_colour). Older carry
##             replays: coral with "feet down 0.4 / 1.0 s" while their drop clock ran
##   hold      on the clay at the goal (not in a drop episode): an ink ring `goal_r` round it whose band fills in
##             A's colour as the hold runs (and "hold 0.8 of 1.5 s" in the label, since the pair stand over the ring) (rows' "hold" [1]: hold_s unbroken, the carried share's hold_mean_s
##             mean over the mark), mint once passed; a break flashes the band coral and empties it
##   balance   on the clay under A: the soles bearing weight as one ink outline (their convex hull); a ring at A's own extrapolated centre of mass (the load left out), a
##             dashed ink line from it to a disc at the pair's (A plus the weight of B it bears:
##             what the capture shaping pays on), the line being what the load costs A's balance.
##             The disc is mint while it is well inside the soles, butter at their edge, coral
##             past it (K_SAFE .. K_PAST x leg, the reward's own `pair_xcom`). What the legs hide
##             of them shows faintly through (XRAY)
## From the replay's "drill_help": "carry" {b_kg, w, drop_share, drop_dwell, goal, goal_r, drop}, "a_head" / "b_head",
## rows' "kg" [kg A bears, drop meter 0..1], "hold", "legs" [kg, x, y, z] and "bal" [k, pair x, z, A's own x, z, hull x, z, ...]
## (Godot axes; Carry.help_row, replays from 2026-12-20). `--weight=0` leaves the kg label out
## with the gauges; `--carry-balance=0` the clay marks. I hides both with the icons.

const Style = preload("res://style.gd")
const DohyoShape = preload("res://dohyo_shape.gd")

const ABOVE := 0.3            # m: the label's centre over the higher head's top
const EASE := 0.12            # s: the kg follow over about this long (the contacts jitter)
const LIFT := 0.004          # m: the lowest mark over the clay; each layer LAYER more
const LAYER := 0.0015
const EDGE := 0.01            # m of paper edge round the clay marks
const HULL_W := 0.016         # m
const LINK_W := 0.012
const LINK_DASH := Vector2(0.05, 0.035)
const MINE_R := 0.045         # m: A's own ring, centre to the stroke's middle
const MINE_W := 0.014
const PAIR_R := 0.055         # m: the pair's disc
const K_SAFE := -0.1          # x leg past the soles: mint at or inside this ...
const K_PAST := 0.1           # ... butter at 0, coral from this on
const SEGS := 20
const XRAY := 0.6             # opacity of what bodies in front hide of them
const METER_SHOW := 0.3       # drop meter: shown from here ...
const METER_WARN := 0.7       # ... coral from here
const LEGS_R := Vector2(0.025, 0.06)   # m: the legs disc's radius at none .. LEGS_FULL of B's weight
const LEGS_FULL := 0.5
const RING_W := 0.012         # m: the hold ring's ink
const BAND_W := 0.035         # m: its band, inside it
const BREAK_FLASH := 0.6      # s a broken hold's band stays, fading
const RING_SEGS := 48

var dt := 0.02
var _heads: Array = []
var _head_r := 0.11
var _kg := PackedFloat32Array()      # per frame, eased
var _clock := PackedFloat32Array()   # per frame, the drop clock 0..1
var _bal: Array = []                 # per frame, the "bal" row or null
var _of := 0.0                       # kg B weighs this episode
var _own := 0.0                      # kg B's own
var _dwell := 1.0
var _colour := Style.CORAL
var _label: Label3D
var _sub: Label3D
var _mi: MeshInstance3D
var _mesh := ArrayMesh.new()
var _mat: StandardMaterial3D
var _dohyo := false
var _judged := false                 # "hold" rows: the meter, the legs, the hold ring
var _share := 0.15                   # drop_share
var _legs := PackedFloat32Array()    # per frame, kg on A's legs (eased)
var _legs_at: Array = []             # per frame, Vector3 or null
var _hold := PackedFloat32Array()    # per frame, the hold 0..1
var _breaks: Array = []              # [t, how far it had got]
var _goal = null                     # Vector2 (Godot x, z), or null: no ring
var _goal_r := 0.2
var _hold_s := 1.5
var _legs_mi: MeshInstance3D
var _legs_c := Color.WHITE
var _v := PackedVector3Array()
var _c := PackedColorArray()


## False if the replay isn't a carry with these rows (then nothing is built).
func setup(data: Dictionary, bodies: Array, a_colour: Color) -> bool:
	var h = data.get("drill_help")
	if not h is Dictionary or not h.get("carry") is Dictionary or not h.has("a_head") or not h.has("b_head"):
		return false
	var rows: Array = h.get("rows", [])
	if not rows.any(func(r): return r is Dictionary and r.has("kg")):
		return false
	var args := OS.get_cmdline_user_args()
	var want_kg := not "--weight=0" in args
	var want_bal := not "--carry-balance=0" in args
	if not want_kg and not want_bal:
		return false
	dt = data["dt"]
	_colour = a_colour
	_dohyo = DohyoShape.in_replay(data)
	var meta: Dictionary = h["carry"]
	_own = float(meta.get("b_kg", 0.0))
	_of = _own * float(meta.get("w", 1.0))
	_dwell = float(meta.get("drop_dwell", 1.0))
	_share = float(meta.get("drop_share", 0.15))
	_judged = rows.any(func(r): return r is Dictionary and r.has("hold"))
	if _judged and meta.has("goal") and not bool(meta.get("drop", false)) and not "--carry-hold=0" in args:
		_goal = Vector2(float(meta["goal"][0]), float(meta["goal"][1]))
		_goal_r = float(meta.get("goal_r", 0.2))
		_hold_s = float(meta.get("hold_s", 1.5))
	_legs_c = legs_colour(a_colour)
	_heads = [bodies[int(h["a_head"])], bodies[int(h["b_head"])]]
	for g in data["geoms"]:
		if int(g["body"]) == int(h["a_head"]) and str(g["name"]).ends_with("head"):
			_head_r = float(g["size"][0])
	var a := clampf(dt / EASE, 0.0, 1.0)
	var kg := -1.0
	var clock := 0.0
	var legs := 0.0
	var hold := 0.0
	for r in rows:
		var b = null
		var at = null
		if r is Dictionary:
			if r.has("kg"):
				var row: Array = r["kg"]
				kg = float(row[0]) if kg < 0.0 else kg + (float(row[0]) - kg) * a
				clock = float(row[1])
			if want_bal and r.has("bal"):
				b = r["bal"]
			legs += ((float(r["legs"][0]) if r.has("legs") else 0.0) - legs) * a
			if r.has("legs"):
				at = Vector3(float(r["legs"][1]), float(r["legs"][2]), float(r["legs"][3]))
			if r.has("hold"):
				var hd := float(r["hold"][1])
				if hd < hold - 1e-3 and hold < 1.0:
					_breaks.append([_kg.size() * dt, hold])
				hold = hd
		_kg.append(maxf(kg, 0.0))
		_clock.append(clock)
		_bal.append(b)
		_legs.append(legs)
		_legs_at.append(at)
		_hold.append(hold)
	if want_kg:
		_label = _make_label(30, 0.0036)
		_sub = _make_label(22, 0.0032)
	if want_kg and _judged:
		var dm := StandardMaterial3D.new()
		dm.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		dm.albedo_color = _legs_c
		dm.no_depth_test = true
		dm.render_priority = 12
		var sm := SphereMesh.new()
		sm.radius = 1.0
		sm.height = 2.0
		sm.radial_segments = 16
		sm.rings = 8
		_legs_mi = MeshInstance3D.new()
		_legs_mi.mesh = sm
		_legs_mi.material_override = dm
		_legs_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		_legs_mi.visible = false
		add_child(_legs_mi)
	if want_bal or _goal != null:
		_mat = StandardMaterial3D.new()
		_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		_mat.vertex_color_use_as_albedo = true
		_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
		_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA   # (the transparent pass, as the floor icons)
		# after event_icons' floor art (the goal disc under A's feet, -115, writes no depth: drawn after us, it
		# covered the pair's disc), still before the bodies' marks and lines (Style.toon, -110 on)
		_mat.render_priority = -114 if Style.outline_over() else 12
		var xray := StandardMaterial3D.new()     # what A's legs and B hide of them, faintly (as brace_frame.gd)
		xray.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		xray.vertex_color_use_as_albedo = true
		xray.cull_mode = BaseMaterial3D.CULL_DISABLED
		xray.no_depth_test = true
		xray.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		xray.albedo_color = Color(1, 1, 1, XRAY)
		xray.render_priority = 13     # (over the goal arrow at A's feet, event_icons' "arrow" 12)
		_mat.next_pass = xray
		_mi = MeshInstance3D.new()
		_mi.mesh = _mesh
		_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		add_child(_mi)
	return true


func _make_label(size: int, px: float) -> Label3D:
	var l := Label3D.new()
	l.font = Style.font(800)
	l.font_size = size
	l.pixel_size = px
	l.outline_size = 10
	l.outline_modulate = Style.PAPER
	l.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	l.no_depth_test = true
	l.render_priority = 12
	l.outline_render_priority = 11
	add_child(l)
	return l


func update(t: float) -> void:
	if _kg.is_empty():
		return
	var f := clampf(maxf(t, 0.0) / dt, 0.0, _kg.size() - 1.0)
	var i0 := int(floor(f))
	var i1 := mini(i0 + 1, _kg.size() - 1)
	var u := f - i0
	var i := int(round(f))
	if _label:
		_update_label(lerpf(_kg[i0], _kg[i1], u), _clock[i], _legs[i], _hold[i])
	if _legs_mi:
		var at = _legs_at[i]
		_legs_mi.visible = at != null
		if at != null:
			var k := clampf(_legs[i] / maxf(_of * LEGS_FULL, 1e-3), 0.0, 1.0)
			_legs_mi.global_position = at
			_legs_mi.scale = Vector3.ONE * lerpf(LEGS_R.x, LEGS_R.y, sqrt(k))
	if _mi:
		_v = PackedVector3Array()
		_c = PackedColorArray()
		if _bal.size() > 0:
			_update_balance(_bal[i0], _bal[i1], u)
		if _goal != null:
			_hold_ring(maxf(t, 0.0), _hold[i])
		_mesh.clear_surfaces()
		if not _v.is_empty():
			var arrays := []
			arrays.resize(Mesh.ARRAY_MAX)
			arrays[Mesh.ARRAY_VERTEX] = _v
			arrays[Mesh.ARRAY_COLOR] = _c
			_mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
			_mesh.surface_set_material(0, _mat)


## What A's shins and feet bear of B: A's colour, paled (its stack in B's weight gauge, its disc).
static func legs_colour(a_colour: Color) -> Color:
	return a_colour.lerp(Style.PAPER, 0.45)


func _update_label(kg: float, clock: float, legs: float, held: float) -> void:
	var cam := get_viewport().get_camera_3d()
	if cam == null:
		return
	var pa: Vector3 = (_heads[0] as Node3D).global_position
	var pb: Vector3 = (_heads[1] as Node3D).global_position
	var at := Vector3(0.5 * (pa.x + pb.x), maxf(pa.y, pb.y) + _head_r + ABOVE, 0.5 * (pa.z + pb.z))
	var down := clock >= METER_WARN if _judged else clock > 0.0
	var c := Style.CORAL.darkened(0.15) if down else _colour.darkened(0.35)
	_label.text = "%d of %d kg" % [roundi(minf(kg, _of)), roundi(_of)]
	_label.modulate = c
	_label.global_position = at
	var lines: Array = []
	if _own - _of > 0.5:
		lines.append("stone %d kg" % roundi(_own))
	if _judged:
		if clock >= METER_SHOW:
			lines.append("grounded %d%% of %d%%" % [roundi(100.0 * clock * _share), roundi(100.0 * _share)])
		if legs >= 1.0:
			lines.append("%d kg on A's legs" % roundi(legs))
		if _goal != null and held > 0.0:
			lines.append("held" if held >= 1.0 else "hold %.1f of %.1f s" % [held * _hold_s, _hold_s])
	elif down:
		lines.append("feet down %.1f / %.1f s" % [clock * _dwell, _dwell])
	_sub.visible = not lines.is_empty()
	_sub.text = "\n".join(lines)
	_sub.modulate = c
	var under := 0.5 * 30 * 0.0036 + 0.5 * 22 * 0.0032 * lines.size() + 0.01
	_sub.global_position = at - cam.global_transform.basis.y * under


## The pair's disc colour: mint inside, butter at the soles' edge, coral past it.
static func balance_colour(k: float) -> Color:
	if k <= 0.0:
		return Style.MINT.lerp(Style.BUTTER, clampf(1.0 - k / K_SAFE, 0.0, 1.0))
	return Style.BUTTER.lerp(Style.CORAL, clampf(k / K_PAST, 0.0, 1.0))


func _ground(x: float, z: float, layer: int) -> Vector3:
	return Vector3(x, (DohyoShape.ground_y(x, z) if _dohyo else 0.0) + LIFT + LAYER * layer, z)


func _update_balance(b0, b1, u: float) -> void:
	var b = b0 if b0 != null else b1
	if b == null:
		return
	var row: Array = b
	var nxt: Array = b1 if b1 != null and (b1 as Array).size() == row.size() else row
	var k := lerpf(float(row[0]), float(nxt[0]), u)
	var pair := Vector2(lerpf(row[1], nxt[1], u), lerpf(row[2], nxt[2], u))
	var mine := Vector2(lerpf(row[3], nxt[3], u), lerpf(row[4], nxt[4], u))
	var hull: Array = []
	for j in range(5, row.size() - 1, 2):
		hull.append(Vector2(row[j], row[j + 1]))     # (the hull's corners jump as a foot lands: not blended)
	var hull_c := Style.INK     # (not A's colour: it hugs A's soles)
	if hull.size() >= 2:
		_strip(hull, HULL_W + 2.0 * EDGE, Style.PAPER, hull.size() > 2, 0)
		_strip(hull, HULL_W, hull_c, hull.size() > 2, 1)
	if pair.distance_to(mine) > MINE_R + PAIR_R:
		var d := pair - mine
		var along := d.normalized()
		var s := MINE_R + 0.5 * MINE_W
		var end := d.length() - PAIR_R
		while s < end:
			var e := minf(s + LINK_DASH.x, end)
			_strip([mine + along * s, mine + along * e], LINK_W + 2.0 * EDGE, Style.PAPER, false, 2)
			_strip([mine + along * s, mine + along * e], LINK_W, Style.INK, false, 3)
			s += LINK_DASH.x + LINK_DASH.y
	var ring: Array = []
	for j in SEGS:
		ring.append(mine + MINE_R * Vector2.from_angle(TAU * j / SEGS))
	_strip(ring, MINE_W + 2.0 * EDGE, Style.PAPER, true, 2)
	_strip(ring, MINE_W, _colour, true, 3)
	_disc(pair, PAIR_R + EDGE, Style.PAPER, 4)
	_disc(pair, PAIR_R, balance_colour(k), 5)


## The hold ring at the goal: ink round goal_r, the band inside filling clockwise from the far side as the hold
## runs (A's colour; mint once passed), a break's band left coral and fading for BREAK_FLASH.
func _hold_ring(t: float, held: float) -> void:
	var ring: Array = []
	for j in RING_SEGS:
		ring.append(_goal + _goal_r * Vector2.from_angle(TAU * j / RING_SEGS))
	_strip(ring, RING_W + 2.0 * EDGE, Style.PAPER, true, 0)
	_strip(ring, RING_W, Style.INK, true, 1)
	var c := Style.MINT if held >= 1.0 else _colour
	var r := _goal_r - 0.5 * RING_W - 0.5 * BAND_W
	if held > 0.0:
		_arc(r, held, c, 1)
	for b in _breaks:
		var age := t - float(b[0])
		if age >= 0.0 and age < BREAK_FLASH:
			var fc := Style.CORAL
			fc.a = 1.0 - age / BREAK_FLASH
			_arc(r, float(b[1]), fc, 1)


func _arc(r: float, share: float, c: Color, layer: int) -> void:
	var n := maxi(2, int(ceil(RING_SEGS * share)) + 1)
	var pts: Array = []
	for j in n:
		pts.append(_goal + r * Vector2.from_angle(-PI / 2.0 + TAU * share * j / (n - 1)))   # (-z: the far side)
	_strip(pts, BAND_W, c, false, layer)


## A flat strip `w` m wide along `pts` (Godot x, z) on the clay, mitred at the corners.
func _strip(pts: Array, w: float, c: Color, closed: bool, layer: int) -> void:
	var n := pts.size()
	var h := 0.5 * w
	var sides: Array = []
	for i in n:
		var p: Vector2 = pts[i]
		var a: Vector2 = pts[(i - 1 + n) % n] if (closed or i > 0) else p
		var q: Vector2 = pts[(i + 1) % n] if (closed or i < n - 1) else p
		var d0 := (p - a).normalized() if a != p else (q - p).normalized()
		var d1 := (q - p).normalized() if q != p else d0
		var m := (d0 + d1).normalized()
		m = d0 if m.length() < 1e-4 else m
		var nrm := Vector2(-m.y, m.x)
		var miter := clampf(1.0 / maxf(nrm.dot(Vector2(-d0.y, d0.x)), 0.3), 1.0, 3.0)
		sides.append(nrm * h * miter)
	var last := n if closed else n - 1
	for i in last:
		var j := (i + 1) % n
		var p0: Vector2 = pts[i] + sides[i]
		var p1: Vector2 = pts[i] - sides[i]
		var q0: Vector2 = pts[j] + sides[j]
		var q1: Vector2 = pts[j] - sides[j]
		var g := [_ground(p0.x, p0.y, layer), _ground(p1.x, p1.y, layer), _ground(q0.x, q0.y, layer), _ground(q1.x, q1.y, layer)]
		_v.append_array([g[0], g[1], g[2], g[2], g[1], g[3]])
		for _k in 6:
			_c.append(c)


func _disc(at: Vector2, r: float, c: Color, layer: int) -> void:
	var mid := _ground(at.x, at.y, layer)
	for j in SEGS:
		var a := at + r * Vector2.from_angle(TAU * j / SEGS)
		var b := at + r * Vector2.from_angle(TAU * (j + 1) / SEGS)
		_v.append_array([mid, _ground(a.x, a.y, layer), _ground(b.x, b.y, layer)])
		for _k in 3:
			_c.append(c)
