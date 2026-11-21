@tool
extends "res://venues/venue_part.gd"
## A hinadan plot (reusable; Lantern Hall's graveyard): a raised rectangle of
## ground `size` m, `rise` m over the floor, bordered by long rectangular
## kerbstones (`kerb_w` thick, standing `kerb_up` over the plot, `kerb_len` long,
## seeded, flat-shaded, chamfered, each its own tone), with its own small lawn
## (a grass.gd patch, `rect`, built as a child: short, sparse blades).
##
## On it, a grid of slots `slot` m apart: graves (grave_kit.gd: mostly wagata,
## `hokyo_share` hōkyōintō, a gorintō in `gorinto_slot`), seats for the crowd
## (`seat_share`: cushions among the graves) and a few left empty. A share of
## the graves (`incense_share`) has an incense cup of sand on its lowest step,
## a cluster of sticks smoking thin threads (incense.gd, the jōkōro's threads,
## startled by hard thuds). `graves` false: the plot holds only its lawn (the
## sakura's).
##
## The node stands on the floor at the plot's middle; the graves and the
## sitters face its local +Z (turn it to face the ring). pillows() are the seats
## (spectator_pillows.gd's); grass_holes() keeps the lawns out from under the
## cushions; raised_ground() its top for falling_leaves.gd; ground_covered() its
## footprint for the floor's scatter.

const Kit = preload("res://venues/forest_kit.gd")
const GraveKit = preload("res://venues/grave_kit.gd")
const Incense = preload("res://venues/incense.gd")
const Pillows = preload("res://spectator_pillows.gd")
const GrassScript = preload("res://venues/parts/grass.gd")

@export var size := Vector2(6.0, 2.4):
	set(v):
		size = v
		changed()
@export var rise := 0.4:
	set(v):
		rise = v
		changed()
@export var kerb_w := 0.2:
	set(v):
		kerb_w = v
		changed()
@export var kerb_up := 0.06:
	set(v):
		kerb_up = v
		changed()
@export var kerb_len := Vector2(1.2, 2.3):
	set(v):
		kerb_len = v
		changed()
@export var seed := 1:
	set(v):
		seed = v
		changed()
@export_group("Graves")
@export var graves := true:
	set(v):
		graves = v
		changed()
@export var slot := Vector2(1.15, 1.25):     # m between slots (x, z)
	set(v):
		slot = v
		changed()
@export var margin := 0.12:                  # m inside the kerbs before the slots
	set(v):
		margin = v
		changed()
@export var seat_share := 0.42:
	set(v):
		seat_share = v
		changed()
@export var empty_share := 0.1:
	set(v):
		empty_share = v
		changed()
@export var hokyo_share := 0.14:             # of the graves
	set(v):
		hokyo_share = v
		changed()
@export var gorinto_slot := Vector2i(-1, -1):    # (column, row from the front) of the gorintō (-1: none)
	set(v):
		gorinto_slot = v
		changed()
@export var incense_share := 0.3:            # of the graves
	set(v):
		incense_share = v
		changed()
@export_group("Lawn")
@export var lawn := true:
	set(v):
		lawn = v
		changed()
@export var lawn_height := Vector2(0.1, 0.2):
	set(v):
		lawn_height = v
		changed()
@export var lawn_density := 40.0:
	set(v):
		lawn_density = v
		changed()
@export var lawn_tip_yellow := 0.18:       # grass.gd tip_yellow
	set(v):
		lawn_tip_yellow = v
		changed()
@export_group("Incense")
@export var cup_size := 2.0                 # the cups and their sticks (1: 15 cm across); they stand in front of their grave
@export var grave_back := 0.15              # m the graves stand back from their slots' middles (room for the cups)
@export var smoke_scale := 1.5
@export var smoke_height := 1.2
@export var smoke_alpha := 0.5
@export var smoke_every := 3                 # every Nth stick smokes
@export var ember := Color(1.0, 0.56, 0.42)
@export_group("Roles")
@export var kerb_role := "kerb"
@export var top_role := "floor"
@export var base_role := "stone"
@export var body_role := "stone_light"
@export var sand_role := "sand"
@export var stick_role := "wood"
@export var smoke_role := "paper"

var _grass: Node3D = null
var _seats: Array = []          # local positions (on the plot's top)
var grave_count := 0            # graves built on it (for the record: spectators to graves)
var _smoke: ShaderMaterial = null
var _startles: Array = []
var _driven := false


func _half() -> Vector2:
	return size * 0.5


func _make(v: Node) -> void:
	_grass = null
	_smoke = null
	_seats.clear()
	grave_count = 0
	var rng := RandomNumberGenerator.new()
	rng.seed = seed * 9973 + 17
	var h := _half()
	# the kerbs: the front and back run the full width, the sides between them
	var kst := SurfaceTool.new()
	kst.begin(Mesh.PRIMITIVE_TRIANGLES)
	for sz in [-1.0, 1.0]:
		_kerb_run(kst, rng, Vector3(-h.x, 0, sz * (h.y - kerb_w * 0.5)), Vector3(1, 0, 0), size.x)
	for sx in [-1.0, 1.0]:
		_kerb_run(kst, rng, Vector3(sx * (h.x - kerb_w * 0.5), 0, -h.y + kerb_w), Vector3(0, 0, 1), size.y - 2.0 * kerb_w)
	var km := Kit.stone_mat(v, kerb_role, 0.0, 0.0, 0.0)
	km.set_shader_parameter("color_vary", true)
	km.set_shader_parameter("vary", 0.04)
	put_mesh(kst.commit(), km, Transform3D.IDENTITY, 0.008, v)
	# the earth inside them
	var inner := Vector2(h.x - kerb_w, h.y - kerb_w)
	var fill := MeshInstance3D.new()
	fill.mesh = Style.rounded_box(Vector3(inner.x + 0.02, rise * 0.5, inner.y + 0.02), 0.01, 1)
	fill.material_override = Style.toon(v.tone(top_role), 0.0)
	put(fill, Transform3D(Basis(), Vector3(0, rise * 0.5, 0)))
	var shapes: Array = []
	var xfs: Array = []
	var box := BoxShape3D.new()
	box.size = Vector3(size.x, rise + kerb_up, size.y)
	shapes.append(box)
	xfs.append(Transform3D(Basis(), Vector3(0, (rise + kerb_up) * 0.5, 0)))
	if graves:
		_graves(v, rng, inner, shapes, xfs)
	collide(shapes, xfs)
	if lawn:
		var g: Node3D = GrassScript.new()
		g.name = "Lawn"
		g.rect = Rect2(-inner.x, -inner.y, 2.0 * inner.x, 2.0 * inner.y)
		g.height = lawn_height
		g.density = lawn_density
		g.tip_yellow = lawn_tip_yellow
		g.width = Vector2(0.03, 0.045)
		g.seed = seed * 13 + 1
		g.lod = Vector3(6.0, 20.0, 0.25)
		put(g, Transform3D(Basis(), Vector3(0, rise, 0)))
		g.build(v)
		_grass = g


## Kerbstones along `dir` from `start` for `length` m.
func _kerb_run(st: SurfaceTool, rng: RandomNumberGenerator, start: Vector3, dir: Vector3, length: float) -> void:
	var across := dir.cross(Vector3.UP)      # (dir, up, across) right-handed
	var s := 0.0
	while s < length - 0.05:
		var L := minf(rng.randf_range(kerb_len.x, kerb_len.y), length - s)
		if length - (s + L) < kerb_len.x * 0.5:
			L = length - s
		var c := start + dir * (s + L * 0.5)
		var faces := Kit._box_faces(Vector3(-(L * 0.5 - 0.015), -0.02, -kerb_w * 0.5), Vector3(L * 0.5 - 0.015, rise + kerb_up, kerb_w * 0.5))
		for pl in Kit._edge_planes(faces, 0.018):
			faces = Kit._clip_solid(faces, pl[0], pl[1])
		var b := Basis(dir, Vector3.UP, across)
		st.set_color(Color(rng.randf(), 0, 0))
		for f in faces:
			var poly: PackedVector3Array = f[0]
			for k in range(1, poly.size() - 1):
				VenueMesh.tri(st, c + b * poly[0], c + b * poly[k], c + b * poly[k + 1], (b * (f[1] as Vector3)).normalized())
		s += L


## The slots: graves (with a cup now and then), seats, a few empty.
func _graves(v: Node, rng: RandomNumberGenerator, inner: Vector2, shapes: Array, xfs: Array) -> void:
	var cols := maxi(int(floor((2.0 * inner.x - 2.0 * margin) / slot.x)), 1)
	var rows := maxi(int(floor((2.0 * inner.y - 2.0 * margin) / slot.y)), 1)
	var base := SurfaceTool.new()
	base.begin(Mesh.PRIMITIVE_TRIANGLES)
	var body := SurfaceTool.new()
	body.begin(Mesh.PRIMITIVE_TRIANGLES)
	var cups := SurfaceTool.new()
	cups.begin(Mesh.PRIMITIVE_TRIANGLES)
	var sand := SurfaceTool.new()
	sand.begin(Mesh.PRIMITIVE_TRIANGLES)
	var sticks := SurfaceTool.new()
	sticks.begin(Mesh.PRIMITIVE_TRIANGLES)
	var embers := SurfaceTool.new()
	embers.begin(Mesh.PRIMITIVE_TRIANGLES)
	var tips: Array = []
	var n_cups := 0
	for j in rows:
		for i in cols:
			var x := (i - (cols - 1) * 0.5) * slot.x
			var z := ((rows - 1) * 0.5 - j) * slot.y      # row 0 at the front (+Z)
			var roll := rng.randf()
			var kind := "grave"
			if Vector2i(i, j) == gorinto_slot:
				kind = "gorinto"
			elif roll < seat_share:
				kind = "seat"
			elif roll < seat_share + empty_share:
				kind = "empty"
			if kind == "seat":
				_seats.append(Vector3(x + rng.randf_range(-0.05, 0.05), rise, z + rng.randf_range(-0.05, 0.05)))
				continue
			if kind == "empty":
				continue
			var xf := Transform3D(Basis(Vector3.UP, rng.randf_range(-0.04, 0.04)),
				Vector3(x + rng.randf_range(-0.04, 0.04), rise - 0.01, z - grave_back + rng.randf_range(-0.04, 0.04)))
			var got: Dictionary
			if kind == "gorinto":
				got = GraveKit.gorinto(base, body, xf, rng)
			elif rng.randf() < hokyo_share:
				got = GraveKit.hokyointo(base, body, xf, rng)
			else:
				got = GraveKit.wagata(base, body, xf, rng)
			grave_count += 1
			var bx := BoxShape3D.new()
			bx.size = Vector3(0.6, float(got["height"]), 0.6)
			shapes.append(bx)
			xfs.append(Transform3D(Basis(), xf.origin + Vector3(0, float(got["height"]) * 0.5, 0)))
			if rng.randf() < incense_share:
				var at: Vector3 = xf * Vector3(0, 0.01, 0.44 + 0.075 * cup_size)      # on the plot, in front of the grave
				tips.append_array(GraveKit.cup(cups, sand, sticks, embers, Transform3D(Basis(Vector3.UP, rng.randf() * TAU), at), rng, 6, cup_size))
				n_cups += 1
	var bm := Kit.stone_mat(v, base_role, 0.0, 0.0, 0.0)
	bm.set_shader_parameter("color_vary", true)
	bm.set_shader_parameter("vary", 0.035)
	var tm := Kit.stone_mat(v, body_role, 0.0, 0.0, 0.0)
	tm.set_shader_parameter("color_vary", true)
	tm.set_shader_parameter("vary", 0.035)
	_put_st(base, bm, 0.009, v)
	_put_st(body, tm, 0.009, v)
	if n_cups == 0:
		return
	_put_st(cups, bm, 0.004, v)
	_put_st(sand, Kit.stone_mat(v, sand_role, 0.0, 0.0, 0.0), 0.0, v)
	_put_st(sticks, Style.toon(v.tone(stick_role), 0.0), 0.0, v)
	var glow := StandardMaterial3D.new()
	glow.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	glow.albedo_color = ember
	var em := _put_st(embers, glow, 0.0, v)
	if em:
		em.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	if Engine.is_editor_hint() or not ("--incense=0" in OS.get_cmdline_user_args()):
		var chosen: Array = []
		for k in tips.size():
			if k % maxi(smoke_every, 1) == 0:
				chosen.append(tips[k])
		var mi := Incense.threads(chosen, v.tone(smoke_role), {"smoke_scale": smoke_scale, "smoke_height": smoke_height,
			"smoke_alpha": smoke_alpha, "thin": Vector2(0.0018, 0.011), "spread": 0.035, "wave": 0.04})     # (lengths before smoke_scale)
		put(mi)
		_smoke = mi.material_override as ShaderMaterial


func _put_st(st: SurfaceTool, m: Material, outline: float, v: Node) -> MeshInstance3D:
	var mesh := st.commit()
	if mesh.get_surface_count() == 0 or mesh.surface_get_array_len(0) == 0:
		return null
	return put_mesh(mesh, m, Transform3D.IDENTITY, outline, v)


## The seats among the graves (spectator_pillows.gd's), one seater group per plot.
func pillows(group: int) -> Array:
	var out: Array = []
	var xf := global_transform
	var yaw := xf.basis.get_euler().y
	for k in _seats.size():
		var p: Vector3 = _seats[k]
		var at: Vector3 = xf * (p + Vector3(0, Pillows.CUSHION.y, 0))
		var score := maxf(absf(at.x), absf(at.z)) - 4.0 + rise * 0.25
		out.append({"at": at, "yaw": yaw, "score": score, "group": group * 1000 + k, "kind": "row"})
	return out


## The cushions' footprints (world xz), for grass.gd to keep its blades out from under.
func grass_holes() -> Array:
	var out: Array = []
	var xf := global_transform
	var hw := Pillows.CUSHION.x * 0.5 + 0.05
	var hd := Pillows.CUSHION.z * 0.5 + 0.05
	for p in _seats:
		var poly := PackedVector2Array()
		for c in [Vector2(-hw, -hd), Vector2(hw, -hd), Vector2(hw, hd), Vector2(-hw, hd)]:
			var w: Vector3 = xf * ((p as Vector3) + Vector3(c.x, 0, c.y))
			poly.append(Vector2(w.x, w.z))
		out.append(poly)
	return out


## The plot's top for falling_leaves.gd (smoke_trails.gd's format): [world xz Rect2, top y].
func raised_ground() -> Array:
	var xf := global_transform
	var h := _half()
	var a := xf * Vector3(-h.x, 0, -h.y)
	var b := xf * Vector3(h.x, 0, h.y)
	var lo := Vector2(minf(a.x, b.x), minf(a.z, b.z))
	var hi := Vector2(maxf(a.x, b.x), maxf(a.z, b.z))
	return [Rect2(lo, hi - lo), (xf * Vector3(0, rise, 0)).y]


## Whether the world point `xz` is on the plot.
func ground_covered(xz: Vector2) -> bool:
	var p := to_local(Vector3(xz.x, global_position.y, xz.y))
	var h := _half()
	return absf(p.x) < h.x + 0.05 and absf(p.z) < h.y + 0.05


func plan(data: Dictionary, win: Dictionary, thuds: Array) -> void:
	_startles = Incense.plan(thuds, win, 3000.0, 9000.0)
	if _grass:
		_grass.plan(data, win, thuds)


func update(t: float) -> void:
	_driven = true
	Incense.clock(_smoke, t, _startles)
	if _grass:
		_grass.update(t)


func _process(_delta: float) -> void:
	if not _driven and _smoke:
		Incense.clock(_smoke, Time.get_ticks_msec() / 1000.0, _startles)
		_driven = false
