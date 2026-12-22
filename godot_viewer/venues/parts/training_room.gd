@tool
extends "res://venues/venue_part.gd"
## A stable's training room round the dohyo (docs/venues.md "Training halls"): the
## keikoba where its wrestlers practise, for training bouts (highlights, self-play,
## the live view) rather than honbasho. A closed room, no windows, no crowd: four
## walls `half` from the floor's middle, a ceiling `height` up, the floor, one
## doorway in the middle of the south wall with a wall `baffle` m behind it so the
## view out stops there, the same pendant lamps in every hall, and the stablemaster's
## shrine on the north wall (a kakejiku of their ukiyo-e portrait, an incense cup
## smoking on the floor under it; north, as a kamidana or butsudan faces south and
## the honbasho's shōmen is north). The walls, ceiling and floor borrow the stable's
## showtime hall's styling, and nothing else of it:
##
##   wall     hall (Throne Hall's wainscot, panels, posts and beam), tsuiji (Lantern
##            Hall's plank-fill panels on plaster, tsuiji_wall.gd), dock (Tide Hall's
##            planks on posts), earth (a cellar's bumpy grey earth in the clay's
##            texture, room_clay.gdshader), pagoda (Cyclone Hall's cream plank walls
##            between proud posts), steel_i (concrete behind steel I-beams), steel_tube
##            (concrete behind Caldera's round steel columns)
##   ceiling  gable (a plain peaked roof, ridge east to west), coffered (a grid of
##            beams over sunk panels), earth (the walls' bumpy earth, in `ceiling_clay`
##            roles), steel_grid (beams both ways, square node plates where they
##            cross, concrete above), steel_x (beams across, X braces in each bay)
##   floor    clay (the dohyo's floor as it is), paving (Sunstone's crazy paving,
##            paving.gd), concrete (a pale slab with joints)
##
## Posts and columns stand in an odd number of bays, so the middle of each wall is a
## bay's: the door and the scroll never meet one. Built light: no wind, glare,
## particles, sky or moths; the incense threads are a closed-form shader on the
## replay clock. The room is small, so its walls and ceiling always cut away round
## the camera (a wall hides while the camera is outside it, the ceiling while the
## camera is above it), whatever `--cutaway` says.
##
## The stablemaster is the canon's (canon_ledger.gd stablemaster_at): today's as the
## room builds, then whoever ran the stable at the replay's instant (at_meta) once a
## replay is planned; their own portrait once exported (data/ukiyoe/<id>.png), else the
## unknown figure under their name.

const DohyoShape = preload("res://dohyo_shape.gd")
const Tsuiji = preload("res://venues/parts/tsuiji_wall.gd")
const Paving = preload("res://venues/parts/paving.gd")
const GraveKit = preload("res://venues/grave_kit.gd")
const Incense = preload("res://venues/incense.gd")
const UnfurlPaper = preload("res://unfurl_paper.gd")
const RoomClay = preload("res://venues/room_clay.gdshader")
const Roster = preload("res://roster_data.gd")
const Moss = preload("res://venues/parts/moss.gd")

@export var half := Vector2(6.25, 6.25):     # m: to the walls' inner faces (x, z)
	set(v):
		half = v
		changed()
@export var height := 3.8:                   # m: floor to the ceiling (a gable's eaves)
	set(v):
		height = v
		changed()
@export_enum("hall", "tsuiji", "dock", "earth", "pagoda", "steel_i", "steel_tube") var wall := "hall":
	set(v):
		wall = v
		changed()
@export_enum("gable", "coffered", "earth", "steel_grid", "steel_x") var ceiling := "gable":
	set(v):
		ceiling = v
		changed()
@export_enum("clay", "paving", "concrete") var floor_kind := "clay":
	set(v):
		floor_kind = v
		changed()
@export var door := Vector2(1.5, 2.4):       # m: the doorway's width and height
	set(v):
		door = v
		changed()
@export var baffle := 1.3:                   # m from the south wall's outer face to the wall behind the door
	set(v):
		baffle = v
		changed()
@export var baffle_width := 3.8:
	set(v):
		baffle_width = v
		changed()
@export var bay := 2.4:                      # m: about how far apart posts and columns stand
	set(v):
		bay = v
		changed()
@export var gable_rise := 1.6:               # m: the gable's ridge over its eaves
	set(v):
		gable_rise = v
		changed()
@export var seed := 5
@export_group("Roles")
@export var wall_role := "light"             # the wall's face (panels, planks, concrete)
@export var frame_role := "wood"             # posts, beams, wainscot, door frames
@export var trim_role := "wood_light"
@export var steel_role := "base"
@export var ceiling_role := "tint"           # flat ceiling panels, the gable's boards
@export var clay_roles := PackedStringArray(["earth", "earth_dark"])          # earth walls
@export var ceiling_clay := PackedStringArray(["earth", "earth_dark"])        # an earth ceiling
@export var floor_role := "concrete"         # the concrete floor
@export var lamp_role := "paper"
@export_group("Shrine")
@export var scroll_height := 2.3             # m: the portrait's page (the whole scroll: no mount)
@export var scroll_top := 3.45               # m over the floor: the top stick
@export var scroll_wash := 0.5               # how far the portrait is mixed toward the wall's colour (washed, quieter)
@export var cup_size := 1.6
@export var smoke_role := "paper"
@export_group("Moss")
@export var moss_threshold := 0.0            # >0: moss.gd's carpets on earth walls, this its threshold (higher: less)
@export var moss_cell := 0.32

var _sides: Array = []      # [Node3D, inward normal, a point on its face] (local)
var _ceiling: Node3D = null
var _scroll: Node3D = null
var _master := ""
var _smoke: ShaderMaterial = null
var _startles: Array = []
var _driven := false
var _rng := RandomNumberGenerator.new()


func _t() -> float:          # the wall's thickness
	return 0.6 if wall == "tsuiji" else 0.3


func _make(v: Node) -> void:
	_sides.clear()
	_rng.seed = seed
	var t := _t()
	# north (-z), east (+x), south (+z), west (-x): each built along its own +X, facing +Z (in)
	var walls := [["north", Vector3(0, 0, -half.y), 0.0, half.x], ["east", Vector3(half.x, 0, 0), -PI / 2.0, half.y],
		["south", Vector3(0, 0, half.y), PI, half.x], ["west", Vector3(-half.x, 0, 0), PI / 2.0, half.y]]
	for w in walls:
		var side := Node3D.new()
		side.name = "Wall_" + w[0]
		put(side, Transform3D(Basis(Vector3.UP, w[2]), w[1]))
		var L: float = w[3]
		var south: bool = w[0] == "south"
		var gap := door.x * 0.5 if south else 0.0
		_wall(v, side, -L - t, L + t, gap, w[0])
		if south:
			_vestibule(v, side, t)
		_sides.append([side, Basis(Vector3.UP, w[2]) * Vector3.BACK, w[1]])
	_ceiling = Node3D.new()
	_ceiling.name = "Ceiling"
	put(_ceiling, Transform3D(Basis(), Vector3(0, height, 0)))
	_make_ceiling(v)
	_lamps(v)
	_no_shadow(_ceiling)
	_floor(v)
	_shrine(v)


# ------------------------------------------------------------------ walls

## Post / column spots along a wall from -L to L: an odd number of bays about `bay`
## wide, so the wall's middle is a bay's.
func _stations(L: float) -> Array:
	var n := maxi(int(round(2.0 * L / bay)), 1)
	if n % 2 == 0:
		n += 1
	var out := []
	for i in n + 1:
		out.append(-L + 2.0 * L * i / n)
	return out


## One wall along local X from a to b (its inner face at z = 0, facing +Z), with a
## doorway `gap` either side of the middle.
func _wall(v: Node, side: Node3D, a: float, b: float, gap: float, name: String) -> void:
	var L := minf(-a, b) - _t()
	var top := height
	var spans := [[a, -gap], [gap, b]] if gap > 0.0 else [[a, b]]
	var posts: Array = _stations(L)
	if wall == "tsuiji":
		for s in spans:
			var p := Tsuiji.new()
			p.line = PackedVector3Array([Vector3(s[0], 0, -_t() * 0.5), Vector3(s[1], 0, -_t() * 0.5)])
			p.height = top + 0.2                # the little roof sits over the ceiling, out of sight
			p.seed = hash(name) % 1000 + int(s[0] * 10.0)
			p.panel_role = wall_role
			p.plaster_role = "plaster"
			p.plinth_role = "stone"
			side.add_child(p)
			p.build(v)
		if gap > 0.0:
			_lintel(v, side, gap, top)
		return
	for s in spans:
		_span(v, side, s[0], s[1], 0.0, top)
	if gap > 0.0:
		_span(v, side, -gap, gap, door.y, top)
		_door_frame(v, side, gap)
	if wall == "earth" and moss_threshold > 0.0:
		_moss(v, side)
	# posts / columns, in the style's own way
	for x in posts:
		if gap > 0.0 and absf(x) < gap + 0.2:
			continue
		_post(v, side, x, top)


## The wall's face over [a, b] x [y0, y1], in the style.
func _span(v: Node, side: Node3D, a: float, b: float, y0: float, y1: float) -> void:
	var w := b - a
	var cx := (a + b) * 0.5
	var h := y1 - y0
	var t := _t()
	match wall:
		"hall":
			var wain := 1.2
			if y0 < wain:
				_box(v, side, Vector3(w, wain - y0, 0.2), frame_role, Vector3(cx, (y0 + wain) * 0.5, -0.1))
				_box(v, side, Vector3(w, 0.1, 0.24), trim_role, Vector3(cx, wain, -0.08))
			var p0 := maxf(y0, wain)
			_box(v, side, Vector3(w, y1 - p0, 0.12), wall_role, Vector3(cx, (y1 + p0) * 0.5, -0.12))
			_box(v, side, Vector3(w, 0.32, 0.3), frame_role, Vector3(cx, y1 - 0.12, -0.05))
		"dock":
			_box(v, side, Vector3(w, h, t * 0.6), "deep", Vector3(cx, (y0 + y1) * 0.5, -t * 0.5))
			var pitch := 0.22
			var y := y0
			while y < y1 - 0.02:
				var ph := minf(pitch - 0.025, y1 - y)
				_box(v, side, Vector3(w, ph, 0.05), wall_role if _rng.randf() < 0.6 else trim_role, Vector3(cx, y + ph * 0.5, -0.04), 0.008)
				y += pitch
		"earth":
			_box(v, side, Vector3(w, h, t * 0.5), clay_roles[1], Vector3(cx, (y0 + y1) * 0.5, -t * 0.75), 0.0)
			var mi := _bumpy(side, Vector2(a, y0), Vector2(b, y1), Transform3D.IDENTITY, 0.13, _clay_mat(v, clay_roles))
			mi.set_meta("mossy", true)
			mi.set_meta("moss_any", true)
		"pagoda":
			_box(v, side, Vector3(w, h, t * 0.5), wall_role, Vector3(cx, (y0 + y1) * 0.5, -t * 0.25), 0.01)
			if y0 < 0.3:
				_box(v, side, Vector3(w, 0.28, 0.12), frame_role, Vector3(cx, 0.14, 0.02))     # sill
			if y1 >= height - 0.01:
				_box(v, side, Vector3(w, 0.24, 0.14), frame_role, Vector3(cx, y1 - 0.12, 0.03))   # the beam band
		"steel_i", "steel_tube":
			_box(v, side, Vector3(w, h, t), wall_role, Vector3(cx, (y0 + y1) * 0.5, -t * 0.5), 0.0)
			if y0 < 0.2:
				_box(v, side, Vector3(w, 0.12, 0.04), "shade", Vector3(cx, 0.06, 0.02), 0.0)    # a dark skirting line


## A post or column standing at x along the wall, as the style has them.
func _post(v: Node, side: Node3D, x: float, top: float) -> void:
	match wall:
		"hall":
			_box(v, side, Vector3(0.3, top + 0.2, 0.26), frame_role, Vector3(x, (top + 0.2) * 0.5, 0.0))
		"dock":
			_box(v, side, Vector3(0.26, top, 0.22), frame_role, Vector3(x, top * 0.5, 0.06))
		"pagoda":
			_box(v, side, Vector3(0.24, top, 0.2), frame_role, Vector3(x, top * 0.5, 0.06), 0.012)
		"steel_i":
			# an I-beam: two flanges and the web, its flanges across the wall
			var d := 0.26
			var f := 0.2
			for z in [0.015, d - 0.015]:
				_box(v, side, Vector3(f, top, 0.03), steel_role, Vector3(x, top * 0.5, z), 0.01)
			_box(v, side, Vector3(0.025, top, d), steel_role, Vector3(x, top * 0.5, d * 0.5), 0.0)
		"steel_tube":
			var r := 0.17
			var foot := Vector3(x, 0, r + 0.02)
			var mi := MeshInstance3D.new()
			mi.mesh = VenueMesh.lathe(VenueMesh.cylinder_profile(r, 0.0, top, 0.02), 20)
			mi.material_override = _toon(v, steel_role, 0.016)
			mi.position = foot
			side.add_child(mi)
			for at in [0.0, top - 0.08]:
				var plate := MeshInstance3D.new()
				plate.mesh = VenueMesh.lathe(VenueMesh.cylinder_profile(r + 0.1, 0.0, 0.08, 0.015), 20)
				plate.material_override = _toon(v, steel_role, 0.01)
				plate.position = foot + Vector3(0, at, 0)
				side.add_child(plate)
		"earth":
			pass


## The doorway's frame (posts and a head) in the style's frame role. It stands
## proud of the wall's faces (of an earth wall's bumps too) and a little into the
## opening, so no face of it lies on one of the wall's (they fought).
func _door_frame(v: Node, side: Node3D, gap: float) -> void:
	var role := steel_role if wall in ["steel_i", "steel_tube"] else frame_role
	if wall == "earth":
		role = "wood"
	var depth := _t() + (0.4 if wall == "earth" else 0.08)
	for x in [-gap - 0.08, gap + 0.08]:
		_box(v, side, Vector3(0.2, door.y + 0.18, depth), role, Vector3(x, (door.y + 0.18) * 0.5, -_t() * 0.5), 0.012)
	_box(v, side, Vector3(2.0 * gap + 0.4, 0.2, depth), role, Vector3(0, door.y + 0.08, -_t() * 0.5), 0.012)


## Over a tsuiji doorway: a beam and the wall's plaster above it.
func _lintel(v: Node, side: Node3D, gap: float, top: float) -> void:
	_box(v, side, Vector3(2.0 * gap + 0.4, top - door.y - 0.1, _t() - 0.1), "plaster", Vector3(0, (door.y + 0.1 + top) * 0.5, -_t() * 0.5), 0.0)
	_box(v, side, Vector3(2.0 * gap + 0.5, 0.22, _t() + 0.06), frame_role, Vector3(0, door.y + 0.11, -_t() * 0.5), 0.012)


## Behind the doorway: a short passage closed by a wall `baffle` out, so the view out
## stops there; its ceiling and floor. Built in the south wall's frame (outside is -Z).
func _vestibule(v: Node, side: Node3D, t: float) -> void:
	var back := Node3D.new()
	back.name = "Baffle"
	back.position = Vector3(0, 0, -t - baffle)
	side.add_child(back)
	var bw := baffle_width * 0.5
	if wall == "tsuiji":
		var p := Tsuiji.new()
		p.line = PackedVector3Array([Vector3(-bw, 0, -t * 0.5), Vector3(bw, 0, -t * 0.5)])
		p.height = height + 0.2
		p.seed = 77
		p.panel_role = wall_role
		p.plaster_role = "plaster"
		p.plinth_role = "stone"
		back.add_child(p)
		p.build(v)
	else:
		_span(v, back, -bw, bw, 0.0, height)
		for x in _stations(bw):
			_post(v, back, x, height)
	# the passage's ceiling (a plain slab) and, over a floor of the room's own, its floor
	_box(v, side, Vector3(baffle_width, 0.12, baffle + 0.1), ceiling_role, Vector3(0, height + 0.06, -t - baffle * 0.5), 0.0)
	if floor_kind != "clay":
		_box(v, side, Vector3(baffle_width, 0.02, baffle + t), floor_role if floor_kind == "concrete" else "stone_light",
			Vector3(0, 0.0, -(t + baffle) * 0.5), 0.0)


# ---------------------------------------------------------------- ceiling

func _make_ceiling(v: Node) -> void:
	var c := _ceiling
	var hx := half.x + _t()
	var hz := half.y + _t()
	match ceiling:
		"gable":
			# two plain slopes from the north and south eaves to a ridge running east to west
			var run := hz
			var ang := atan2(gable_rise, run)
			var slope := sqrt(run * run + gable_rise * gable_rise)
			for s in [-1.0, 1.0]:
				var b := Basis(Vector3.RIGHT, s * ang)
				_box(v, c, Vector3(2.0 * hx, 0.08, slope), ceiling_role, Vector3(0, gable_rise * 0.5 + 0.04, s * run * 0.5), 0.0, b)
				# purlins under it, and the eaves' beam
				for k in [0.33, 0.66]:
					_box(v, c, Vector3(2.0 * hx, 0.16, 0.14), frame_role, Vector3(0, gable_rise * (1.0 - k) - 0.06, s * run * k), 0.012, b)
			_box(v, c, Vector3(2.0 * hx, 0.3, 0.26), frame_role, Vector3(0, gable_rise - 0.1, 0), 0.014)     # ridge
			# the gable ends: a triangle of the wall's panel over the east and west walls
			for sx in [-1.0, 1.0]:
				# a triangle (z, rise) extruded 0.12 m along x: extrude's x -> z, its y -> x, its z -> y
				var x: float = sx * (half.x + 0.06)
				var mi := MeshInstance3D.new()
				mi.mesh = VenueMesh.extrude(PackedVector2Array([Vector2(-hz, 0), Vector2(hz, 0), Vector2(0, gable_rise)]), -0.06, 0.06)
				mi.material_override = _toon(v, wall_role, 0.0)
				# with its wall, so it cuts away with it
				var side: Node3D = _sides[1 if sx > 0.0 else 3][0]
				mi.transform = side.transform.affine_inverse() * Transform3D(Basis(Vector3(0, 0, 1), Vector3(1, 0, 0), Vector3(0, 1, 0)), Vector3(x, height, 0))
				side.add_child(mi)
		"coffered":
			_box(v, c, Vector3(2.0 * hx, 0.1, 2.0 * hz), ceiling_role, Vector3(0, 0.2, 0), 0.0)
			var n := 10
			for i in n + 1:
				var x := -hx + 2.0 * hx * i / n
				_box(v, c, Vector3(0.12, 0.2, 2.0 * hz), frame_role, Vector3(x, 0.1, 0), 0.01)
				var z := -hz + 2.0 * hz * i / n
				_box(v, c, Vector3(2.0 * hx, 0.2, 0.12), frame_role, Vector3(0, 0.1, z), 0.01)
		"earth":
			_box(v, c, Vector3(2.0 * hx, 0.2, 2.0 * hz), ceiling_clay[1], Vector3(0, 0.45, 0), 0.0)
			# a flat-ish vault: the plane bowed up 0.35 m in the middle, bumped
			_bumpy(c, Vector2(-hx, -hz), Vector2(hx, hz), Transform3D(Basis(Vector3.RIGHT, PI / 2.0), Vector3.ZERO),
				0.08, _clay_mat(v, ceiling_clay), 0.35)
		"steel_grid", "steel_x":
			_box(v, c, Vector3(2.0 * hx, 0.15, 2.0 * hz), wall_role, Vector3(0, 0.38, 0), 0.0)
			var xs := _stations(half.x)
			var zs := _stations(half.y)
			var d := 0.3
			for x in xs:
				_ibeam(v, c, Vector3(x, 0.3 - d * 0.5, 0), Vector3(0, 0, 2.0 * hz), d)
			if ceiling == "steel_grid":
				for z in zs:
					_ibeam(v, c, Vector3(0, 0.3 - d * 0.5, z), Vector3(2.0 * hx, 0, 0), d)
				for x in xs:
					for z in zs:
						_box(v, c, Vector3(0.42, 0.06, 0.42), steel_role, Vector3(x, 0.3 - d - 0.03, z), 0.01)
						_box(v, c, Vector3(0.3, 0.06, 0.3), "shade", Vector3(x, 0.3 - d - 0.07, z), 0.0)
			else:
				# X braces in each bay between the beams, tubes just under the slab
				var st := SurfaceTool.new()
				st.begin(Mesh.PRIMITIVE_TRIANGLES)
				var y := 0.3 - 0.06
				for i in xs.size() - 1:
					var x0: float = xs[i] + 0.12
					var x1: float = xs[i + 1] - 0.12
					VenueMesh.tube_into(st, Vector3(x0, y, -hz), Vector3(x1, y, hz), 0.05, 8)
					VenueMesh.tube_into(st, Vector3(x1, y, -hz), Vector3(x0, y, hz), 0.05, 8)
				for z in zs:
					VenueMesh.tube_into(st, Vector3(-hx, y, z), Vector3(hx, y, z), 0.06, 8)
				var mi := MeshInstance3D.new()
				mi.mesh = st.commit()
				mi.material_override = _toon(v, steel_role, 0.012)
				c.add_child(mi)


## An I-beam along `along` (its length and axis) centred at `at`, `d` deep, flanges flat.
func _ibeam(v: Node, n: Node3D, at: Vector3, along: Vector3, d: float) -> void:
	var L := along.length()
	var b := Basis() if absf(along.z) > absf(along.x) else Basis(Vector3.UP, PI / 2.0)
	for y in [-d * 0.5 + 0.015, d * 0.5 - 0.015]:
		_box(v, n, Vector3(0.22, 0.03, L), steel_role, at + Vector3(0, y, 0), 0.01, b)
	_box(v, n, Vector3(0.025, d, L), steel_role, at, 0.0, b)


## The pendant lamps: the same fixture in every hall, four over the ring, each on a
## short cord. They only show where the light comes from: the light itself is the
## venue's key light from above (the ceiling casts no shadow, so it reaches the room).
func _lamps(v: Node) -> void:
	var shade_m := Style.toon(v.tone("deep").lerp(v.tone("paper"), 0.5), 0.01)
	var bulb: Material = v.glow_mat(lamp_role, 1.15)
	for sx in [-1.0, 1.0]:
		for sz in [-1.0, 1.0]:
			var roof := 0.0
			if ceiling == "gable":
				roof = gable_rise * (1.0 - 2.3 / (half.y + _t())) - 0.1
			var at := Vector3(sx * 2.3, roof - 0.18 - 0.06, sz * 2.3)     # 6 cm of cord
			var cord := MeshInstance3D.new()
			var len := roof - at.y - 0.18
			cord.mesh = Style.rounded_box(Vector3(0.008, len * 0.5, 0.008), 0.004)
			cord.material_override = _toon(v, "deep", 0.0)
			cord.position = at + Vector3(0, 0.18 + len * 0.5, 0)
			_ceiling.add_child(cord)
			var shade := MeshInstance3D.new()
			shade.mesh = VenueMesh.lathe(PackedVector2Array([Vector2(0.03, 0.2), Vector2(0.07, 0.17), Vector2(0.3, 0.0),
				Vector2(0.28, -0.01), Vector2(0.06, 0.15), Vector2(0.0, 0.16)]), 24)
			shade.material_override = shade_m
			shade.position = at
			shade.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			_ceiling.add_child(shade)
			var b := MeshInstance3D.new()
			b.mesh = VenueMesh.lathe(PackedVector2Array([Vector2(0, -0.02), Vector2(0.24, -0.005), Vector2(0.24, 0.01), Vector2(0, 0.02)]), 24)
			b.material_override = bulb
			b.position = at
			b.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			_ceiling.add_child(b)


# ------------------------------------------------------------------ floor

func _floor(v: Node) -> void:
	var base := DohyoShape.value("clay_base_half")
	match floor_kind:
		"paving":
			var p := Paving.new()
			p.inner = base
			p.outer = maxf(half.x, half.y) + 0.2
			p.moss = 0.15
			add_child(p)
			p.set_meta("built", true)
			p.build(v)
		"concrete":
			var hx := half.x + 0.05
			var hz := half.y + 0.05
			var m := _toon(v, floor_role, 0.0)
			for s in [-1.0, 1.0]:      # four slabs round the mound's foot
				put_mesh(Style.rounded_box(Vector3(hx, 0.01, (hz - base) * 0.5), 0.005), m,
					Transform3D(Basis(), Vector3(0, 0.0, s * (base + hz) * 0.5)))
				put_mesh(Style.rounded_box(Vector3((hx - base) * 0.5, 0.01, base), 0.005), m,
					Transform3D(Basis(), Vector3(s * (base + hx) * 0.5, 0.0, 0)))
			# the joints: thin darker lines every bay (not under the mound)
			var jm := _toon(v, "shade", 0.0)
			var k := -hx + 2.0
			while k < hx:
				for s in [-1.0, 1.0]:
					put_mesh(Style.rounded_box(Vector3(0.008, 0.012, (hz - base) * 0.5), 0.004), jm,
						Transform3D(Basis(), Vector3(k, 0.0, s * (base + hz) * 0.5)))
					put_mesh(Style.rounded_box(Vector3((hz - base) * 0.5, 0.012, 0.008), 0.004), jm,
						Transform3D(Basis(), Vector3(s * (base + hz) * 0.5, 0.0, k)))
				k += 2.0
			# the camera's floor (venue floor_hidden drops the dohyo's)
			var shape := BoxShape3D.new()
			shape.size = Vector3(2.0 * hx, 0.1, 2.0 * hz)
			collide([shape], [Transform3D(Basis(), Vector3(0, -0.05, 0))])


# ------------------------------------------------------------------ shrine

## The stablemaster's shrine on the north wall: their portrait as a hanging scroll,
## an incense cup smoking on the floor under it.
func _shrine(v: Node) -> void:
	var wall_z := -half.y + (0.24 if wall == "earth" else 0.06 if wall in ["hall", "steel_i", "steel_tube"] else 0.1)
	_scroll = Node3D.new()
	_scroll.name = "Shrine"
	put(_scroll, Transform3D(Basis(), Vector3(0, 0, wall_z)))
	# the incense cup on the floor
	var stone := SurfaceTool.new()
	var sand := SurfaceTool.new()
	var sticks := SurfaceTool.new()
	var embers := SurfaceTool.new()
	for st in [stone, sand, sticks, embers]:
		st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var rng := RandomNumberGenerator.new()
	rng.seed = 11
	var tips := GraveKit.cup(stone, sand, sticks, embers, Transform3D(Basis(), Vector3(0, 0.01, 0.35)), rng, 5, cup_size)
	_put_into(_scroll, stone.commit(), _toon(v, "shade", 0.004))
	_put_into(_scroll, sand.commit(), _toon(v, "paper", 0.0))
	_put_into(_scroll, sticks.commit(), _toon(v, "wood", 0.0))
	var glow := StandardMaterial3D.new()
	glow.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	glow.albedo_color = Color(1.0, 0.56, 0.42)
	_put_into(_scroll, embers.commit(), glow).cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_smoke = null
	if Engine.is_editor_hint() or not ("--incense=0" in OS.get_cmdline_user_args()):
		var chosen := [tips[0], tips[2]]
		var mi := Incense.threads(chosen, v.tone(smoke_role), {"smoke_scale": 1.3, "smoke_height": 1.4,
			"smoke_alpha": 0.5, "thin": Vector2(0.0018, 0.011), "spread": 0.035, "wave": 0.04})
		_scroll.add_child(mi)
		_smoke = mi.material_override as ShaderMaterial
	_master = Roster.stablemaster(v.stable_id).get("id", "") if not Engine.is_editor_hint() else ""
	_hang(v, _master)


## Nothing under `n` casts a shadow (the ceiling: else it shades the whole room from the key light).
static func _no_shadow(n: Node) -> void:
	for c in n.get_children():
		if c is GeometryInstance3D:
			c.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		_no_shadow(c)


## Moss carpets (moss.gd) on this wall's earth, cut away with it.
func _moss(v: Node, side: Node3D) -> void:
	var m := Moss.new()
	m.root = side
	m.threshold = moss_threshold
	m.cell = moss_cell
	side.add_child(m)
	m.build(v)


func _put_into(n: Node3D, mesh: Mesh, m: Material) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.mesh = mesh
	mi.material_override = m
	n.add_child(mi)
	return mi


## The scroll: master `id`'s portrait (the unknown figure under their name when theirs
## isn't exported), drawn once off screen, hung unrolled.
func _hang(v: Node, id: String) -> void:
	var old := _scroll.get_node_or_null("Scroll")
	if old:
		old.free()
	var paper := UnfurlPaper.new()
	paper.name = "Scroll"
	paper.style = "kakejiku"
	paper.page_height = scroll_height
	paper.mount = 0.0
	paper.progress = 1.0
	paper.position = Vector3(0, scroll_top - scroll_height * 0.5, 0.0)
	_scroll.add_child(paper)
	if Engine.is_editor_hint():
		return
	_portrait(v, id, paper)


func _portrait(v: Node, id: String, paper: Node3D) -> void:
	var Portrait = load("res://ukiyoe_portrait.gd")
	var vp := SubViewport.new()
	vp.size = Vector2i(Portrait.CARD * 2.0)
	vp.own_world_3d = true
	vp.transparent_bg = false
	vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	add_child(vp)
	var holder := Control.new()
	holder.scale = Vector2(2, 2)
	vp.add_child(holder)
	var pt = Portrait.new()
	holder.add_child(pt)
	var mw := Roster.load_entry("wrestlers", id)
	var stable := Roster.load_entry("stables", v.stable_id)
	if id != "" and FileAccess.file_exists(Roster.dir().path_join("ukiyoe/%s.png" % id)):
		pt.setup(id)
	else:
		pt.setup(Portrait.UNKNOWN_ID, {"shikona": str(mw.get("shikona", "Unknown")),
			"shikona_kanji": str(mw.get("shikona_kanji", "不明"))}, stable)
	# washed toward the wall's colour, so it hangs quietly in the room
	if scroll_wash > 0.0:
		var wash := ColorRect.new()
		var c: Color = v.tone(clay_roles[0] if wall == "earth" else wall_role)
		wash.color = Color(c, scroll_wash)
		wash.size = Portrait.CARD
		holder.add_child(wash)
	for i in 8:
		await RenderingServer.frame_post_draw
	if not is_instance_valid(paper) or not is_instance_valid(vp):
		return
	var img := vp.get_texture().get_image()
	img.generate_mipmaps()
	paper.texture = ImageTexture.create_from_image(img)
	vp.queue_free()


# ------------------------------------------------------------------ helpers

func _box(v: Node, n: Node3D, size: Vector3, role: String, at: Vector3, outline := 0.014, b := Basis()) -> void:
	var mi := MeshInstance3D.new()
	mi.mesh = Style.rounded_box(size * 0.5, minf(0.03, minf(size.z, minf(size.x, size.y)) * 0.4))
	mi.material_override = _toon(v, role, outline)
	mi.transform = Transform3D(b, at)
	n.add_child(mi)


## The clay's texture in two roles (room_clay.gdshader), a little darker than the dohyo's.
func _clay_mat(v: Node, roles: PackedStringArray) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = RoomClay
	m.set_shader_parameter("clay", v.tone(roles[0]))
	m.set_shader_parameter("clay_dark", v.tone(roles[1]))
	m.set_shader_parameter("shade", Style.SHADE)
	return m


## A bumpy sheet over [lo, hi] in a frame (`xf`: its u along X, v along Y, bumps along
## +Z, toward the room), bowed by `bow` m toward -Z in its middle (a vault), bumps `amp`
## m, the noise sampled in world space so neighbouring sheets agree.
func _bumpy(n: Node3D, lo: Vector2, hi: Vector2, xf: Transform3D, amp: float, m: Material, bow := 0.0) -> MeshInstance3D:
	var noise := FastNoiseLite.new()
	noise.seed = seed
	noise.frequency = 0.9
	noise.fractal_octaves = 2
	var cell := 0.2
	var nu := maxi(int(ceil((hi.x - lo.x) / cell)), 1)
	var nv := maxi(int(ceil((hi.y - lo.y) / cell)), 1)
	var to_world := n.global_transform * xf if n.is_inside_tree() else xf
	var pts: Array = []
	for j in nv + 1:
		for i in nu + 1:
			var u := lerpf(lo.x, hi.x, float(i) / nu)
			var w := lerpf(lo.y, hi.y, float(j) / nv)
			var p := Vector3(u, w, 0.0)
			var g := to_world * p
			var d := amp * noise.get_noise_3dv(g)
			if bow != 0.0:
				var su := (u - lo.x) / (hi.x - lo.x) * 2.0 - 1.0
				var sv := (w - lo.y) / (hi.y - lo.y) * 2.0 - 1.0
				d -= bow * (1.0 - su * su) * (1.0 - sv * sv)
			pts.append(xf * (p + Vector3(0, 0, d)))
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	st.set_smooth_group(0)
	var into_room := xf.basis * Vector3.BACK
	for j in nv:
		for i in nu:
			var a: Vector3 = pts[j * (nu + 1) + i]
			var b: Vector3 = pts[j * (nu + 1) + i + 1]
			var c: Vector3 = pts[(j + 1) * (nu + 1) + i + 1]
			var d: Vector3 = pts[(j + 1) * (nu + 1) + i]
			# wound to face into the room
			if (b - a).cross(d - a).dot(into_room) > 0.0:
				for p in [a, d, b, b, d, c]:
					st.add_vertex(p)
			else:
				for p in [a, b, d, b, c, d]:
					st.add_vertex(p)
	st.generate_normals()
	var mi := MeshInstance3D.new()
	mi.mesh = st.commit()
	mi.material_override = m
	n.add_child(mi)
	return mi


# --------------------------------------------------------- replay clock

func plan(data: Dictionary, win: Dictionary, thuds: Array) -> void:
	_startles = Incense.plan(thuds, win, 3000.0, 9000.0)
	# the master at the replay's instant (a honbasho bout's day; else today)
	var v := _venue()
	if v == null or _scroll == null:
		return
	var led = load("res://canon_ledger.gd").shared()
	var id: String = led.stablemaster_at(v.stable_id, led.at_meta(data.get("meta", {})))
	if id != _master:
		_master = id
		_hang(v, id)


func update(t: float) -> void:
	_driven = true
	if _smoke:
		Incense.clock(_smoke, t, _startles)


func _process(_delta: float) -> void:
	if not _driven and _smoke:
		Incense.clock(_smoke, Time.get_ticks_msec() / 1000.0, _startles)
	if Engine.is_editor_hint():
		return
	var vp := get_viewport()
	var cam := vp.get_camera_3d() if vp else null
	if cam == null:
		return
	var c := cam.global_position
	for s in _sides:
		var n: Vector3 = global_transform.basis * (s[1] as Vector3)
		var p: Vector3 = global_transform * (s[2] as Vector3)
		(s[0] as Node3D).visible = (c - p).dot(n) > -0.2
	if _ceiling:
		_ceiling.visible = c.y < _ceiling.global_position.y - 0.1
