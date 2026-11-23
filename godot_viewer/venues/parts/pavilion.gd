@tool
extends "res://venues/parts/pagoda.gd"
## An open pavilion in the pagoda's style (Cyclone Hall's east and west wings):
## the pagoda's roof (pagoda.gd `roof()`, the same curve, swept corners, fascia
## and snow) over four posts instead of walls, rectangular, with a rectangular
## smoke hole at its top. Under it, `rows` rows of cushions on wooden tiers
## stepping up `tier_rise` a row away from the ring (its local -X), so each row
## sees over the heads in front; they are this part's own seats (pillows(), as
## seat_row.gd's). The middle `fire_seats` seats of `fire_rows` rows from
## `fire_row` are left out for the hearth: a fire_pit.gd node of the venue's
## (`fire`, moved here to fire_spot(): on the first of those rows' tier, between
## them, under the hole), the tiers behind notched round it. This draws the fire's smoke rising out through the hole as a
## tall incense thread (incense.gd), leaning and whipped by the wind once out.
## Origin: the floor's centre on the ground; the long side along local Z.

const Incense = preload("res://venues/incense.gd")
const Pillows = preload("res://spectator_pillows.gd")

@export var half := Vector2(2.3, 5.2):        # m: the posts' rectangle, half sides (x, z)
	set(v):
		half = v
		changed()
@export var post_h := 3.3:                    # m over the floor
	set(v):
		post_h = v
		changed()
@export var hole := Vector2(0.8, 1.5):        # m: the smoke hole's half sides
	set(v):
		hole = v
		changed()
@export var floor_h := 0.25:                  # m: the wooden floor (the front row sits on it)
	set(v):
		floor_h = v
		changed()
@export_group("Seats")
@export var rows := 5:
	set(v):
		rows = v
		changed()
@export var row_depth := 0.8:
	set(v):
		row_depth = v
		changed()
@export var tier_rise := 0.3:                 # m each row sits higher than the one in front
	set(v):
		tier_rise = v
		changed()
@export var seats := 14:                      # a row
	set(v):
		seats = v
		changed()
@export var gap := 0.75:
	set(v):
		gap = v
		changed()
@export var fire_row := 1:                    # the first row the hearth takes seats from (< 0: none)
	set(v):
		fire_row = v
		changed()
@export var fire_rows := 2:                   # rows it spans
	set(v):
		fire_rows = v
		changed()
@export var fire_seats := 2:                  # middle seats it takes from each
	set(v):
		fire_seats = v
		changed()
@export_group("Smoke")
@export var smoke_scale := 3.0
@export var smoke_lean := Vector2(0.35, 0.1)
@export var fire: NodePath                     # the hearth (fire_pit.gd): the smoke leaves its flame's tip
@export var trail_dt := 0.3                    # s between the tip's remembered spots (16 of them)

var _smoke_mat: ShaderMaterial
var _startles: Array = []
var _driven := false


## Row r's middle (local x) and its seats' height.
func _row(r: int) -> Vector2:
	return Vector2((r - (rows - 1) * 0.5) * row_depth, floor_h + r * tier_rise)


## Where the hearth goes (local): between its rows, on the first one's tier.
func fire_spot() -> Vector3:
	var a := _row(maxi(fire_row, 0))
	var b := _row(maxi(fire_row, 0) + maxi(fire_rows, 1) - 1)
	return Vector3((a.x + b.x) * 0.5, a.y, 0)


func _fire_node() -> Node3D:
	return get_node_or_null(fire) as Node3D if not fire.is_empty() else null


## Is seat i of row r the hearth's?
func _hearth_seat(r: int, i: int) -> bool:
	return fire_row >= 0 and r >= fire_row and r < fire_row + fire_rows and absf(i - (seats - 1) * 0.5) < fire_seats * 0.5


func _make(v: Node) -> void:
	_cap = null
	var front := -half.x - 0.3
	var back := half.x + 0.3
	var hearth := fire_spot()
	var f := _fire_node()
	if f and fire_row >= 0:
		f.global_position = global_transform * hearth
	var pit_r: float = f.radius if f and "radius" in f else 0.7
	var notch_z := fire_seats * gap * 0.5                # the notch round the hearth in the tiers behind it
	var notch_x := hearth.x + pit_r + 0.12
	put_box(v, Vector3(back - front, floor_h, half.y * 2.0 + 0.6), wood, Transform3D(Basis(), Vector3(0, floor_h * 0.5, 0)), 0.03, 0.012)
	# the tiers: each a step from its row's front edge to the back
	for r in range(1, rows):
		var x0 := _row(r).x - row_depth * 0.5
		var h := tier_rise
		var role: String = wood if r % 2 == 0 else wood_dark
		var y := floor_h + (r - 1) * tier_rise + h * 0.5
		var zl := half.y * 2.0 + 0.2
		if fire_row >= 0 and r > fire_row and r < fire_row + fire_rows and notch_x > x0:
			# notched round the hearth: two side pieces, and the middle behind it
			var side := (zl - notch_z * 2.0) * 0.5
			for sz in [-1.0, 1.0]:
				put_box(v, Vector3(back - x0, h, side), role, Transform3D(Basis(), Vector3((x0 + back) * 0.5, y, sz * (notch_z + side * 0.5))), 0.02, 0.012)
			if notch_x < back:
				put_box(v, Vector3(back - notch_x, h, notch_z * 2.0), role, Transform3D(Basis(), Vector3((notch_x + back) * 0.5, y, 0)), 0.02, 0.012)
			continue
		put_box(v, Vector3(back - x0, h, zl), role, Transform3D(Basis(), Vector3((x0 + back) * 0.5, y, 0)), 0.02, 0.012)
	# stone pads, posts and the beams round their tops
	for sx in [-1.0, 1.0]:
		for sz in [-1.0, 1.0]:
			var at := Vector3(sx * half.x, 0, sz * half.y)
			put_box(v, Vector3(0.55, 0.22, 0.55), stone_role, Transform3D(Basis(), at + Vector3(0, floor_h + 0.11, 0)), 0.04, 0.012)
			put_box(v, Vector3(0.3, post_h, 0.3), wood, Transform3D(Basis(), at + Vector3(0, floor_h + 0.22 + post_h * 0.5, 0)), 0.03, 0.012)
	var top := floor_h + 0.22 + post_h
	for sz in [-1.0, 1.0]:
		put_box(v, Vector3(half.x * 2.0 + 0.6, 0.28, 0.26), wood, Transform3D(Basis(), Vector3(0, top + 0.14, sz * half.y)), 0.02, 0.012)
	for sx in [-1.0, 1.0]:
		put_box(v, Vector3(0.26, 0.28, half.y * 2.0 + 0.6), wood, Transform3D(Basis(), Vector3(sx * half.x, top + 0.14, 0)), 0.02, 0.012)
	# the wall plate: a frame round the top, open in the middle so the roof's
	# smoke hole shows from below
	var fw := 0.45
	for sz in [-1.0, 1.0]:
		put_box(v, Vector3(half.x * 2.0 + 1.0, 0.2, fw), wood_dark, Transform3D(Basis(), Vector3(0, top + 0.38, sz * (half.y + 0.5 - fw * 0.5))), 0.02, 0.012)
	for sx in [-1.0, 1.0]:
		put_box(v, Vector3(fw, 0.2, half.y * 2.0 + 1.0 - fw * 2.0), wood_dark, Transform3D(Basis(), Vector3(sx * (half.x + 0.5 - fw * 0.5), top + 0.38, 0)), 0.02, 0.012)
	var y0 := top + 0.48
	put_roof(v, half + Vector2(overhang, overhang), hole, y0, rise, lift, 0.22, true, snow)
	var b := BoxShape3D.new()
	b.size = Vector3(back - front, floor_h + (rows - 1) * tier_rise, half.y * 2.0 + 0.6)
	collide([b], [Transform3D(Basis(), Vector3(0, b.size.y * 0.5, 0))])
	_smoke(v, y0 + rise)


## The cushions, as seat_row.gd's: row by row, the sitters facing local -X
## (the ring), the hearth's seat left out.
func pillows(group: int) -> Array:
	var xf := global_transform
	var yaw := xf.basis.get_euler().y - PI * 0.5
	var out: Array = []
	var span := (seats - 1) * gap
	for r in rows:
		var rw := _row(r)
		for i in seats:
			if _hearth_seat(r, i):
				continue
			var u := -span * 0.5 + i * gap
			var at: Vector3 = xf * Vector3(rw.x, rw.y, u) + Vector3(0, Pillows.CUSHION.y, 0)
			var score := maxf(absf(at.x), absf(at.z)) - 4.0 + Pillows.OFF_MIDDLE * absf(u) + maxf(at.y + 0.5, 0.0) * 0.5
			out.append({"at": at, "yaw": yaw, "score": score, "group": group * 1000 + r * 100 + i, "kind": "row"})
	return out


func _smoke(v: Node, hole_y: float) -> void:
	_smoke_mat = null
	if smoke_scale <= 0.0 or fire_row < 0 or (not Engine.is_editor_hint() and "--fire=0" in OS.get_cmdline_user_args()):
		return
	var w: Vector2 = v.local_wind(self) if v and v.has_method("local_wind") else Vector2.ZERO
	var col: Color = v.tone("paper") if v else Color(0.95, 0.95, 0.97)
	var f := _fire_node()
	var tip_h := 0.72
	if f and "flame_height" in f:
		tip_h = f.height - f.sink + f.flame_height * 0.9
	var at := fire_spot() + Vector3(0, tip_h, 0)    # the flame's tip
	var height := (hole_y - at.y) / smoke_scale + 0.9
	var lean := smoke_lean * clampf(w.length() / 2.0, 0.3, 1.5)
	# the quad wide enough for the thread's lean, the flame tip's sway (the
	# trail) and its waves, so the wind never pushes it off the side
	var tip_sway := 1.0
	if f and "lean" in f:
		tip_sway = f.lean * w.length() * 1.6 + f.sway * 2.0
	var reach := lean.length() * height * height + tip_sway / smoke_scale + 0.25
	var mi := Incense.threads([at], col, {"smoke_scale": smoke_scale, "smoke_height": height,
		"smoke_alpha": 0.4, "rise": 0.28, "laminar": 0.35, "wave": 0.06, "spread": 0.08, "erode": 0.75,
		"lean": lean, "thin": Vector2(0.006, 0.05), "startle": 0.1, "quad_w": reach * 2.0})
	put(mi)
	_smoke_mat = mi.material_override


func plan(_data: Dictionary, win: Dictionary, thuds: Array) -> void:
	_startles = Incense.plan(thuds, win, 2500.0, 9000.0)


func update(t: float) -> void:
	_driven = true
	Incense.clock(_smoke_mat, t, _startles)
	_trail(t)


## Where the flame's tip has been over the last 16 trail_dt (world x / z), for the smoke.
func _trail(t: float) -> void:
	if _smoke_mat == null or fire.is_empty():
		return
	var f := get_node_or_null(fire)
	if f == null or not f.has_method("tip_offset"):
		return
	var b: Basis = f.global_transform.basis
	var arr := PackedVector2Array()
	for k in 16:
		var o: Vector2 = f.tip_offset(t - k * trail_dt)
		var w := b * Vector3(o.x, 0.0, o.y)
		arr.append(Vector2(w.x, w.z))
	_smoke_mat.set_shader_parameter("src_trail", arr)
	_smoke_mat.set_shader_parameter("src_dt", trail_dt)


func _process(_delta: float) -> void:
	if not _driven and _smoke_mat:
		var t := Time.get_ticks_msec() / 1000.0
		Incense.clock(_smoke_mat, t, [])
		_trail(t)


## Raised ground for the smoke (smoke_trails.gd) and leaves: the floor.
func raised_ground() -> Array:
	var xf := global_transform
	var a := xf * Vector3(-half.x - 0.3, 0, -half.y - 0.3)
	var c := xf * Vector3(half.x + 0.3, 0, half.y + 0.3)
	var lo := Vector2(minf(a.x, c.x), minf(a.z, c.z))
	var hi := Vector2(maxf(a.x, c.x), maxf(a.z, c.z))
	return [Rect2(lo, hi - lo), (xf * Vector3(0, floor_h, 0)).y]
