@tool
extends "res://venues/venue_part.gd"
## Stone lanterns (tōrō), simplified (reusable): a six-sided foot, a round shaft
## with a collar, a six-sided platform, an open firebox (four posts between two
## plates) with a small flame inside, a broad square roof with turned-up eaves
## and a jewel finial. Stone in stone.gdshader, so moss gathers on the roof and
## platform (and moss.gd's cushions with it). The flame is fire_pit.gd's
## (fire_flame / fire_glow.gdshader on the replay clock), small, without embers,
## with a faint flickering light.
##
## One at this node, or `count` in a ring of `ring` m (the i-th out along
## Basis(UP, -TAU * i / count + phase) * -Z, as fire_pit.gd), each turned to
## face the middle. lamps() gives the fireboxes' middles (this node's frame) for
## lamp_moths.gd's `lights`. `-- --fire=0` leaves the flames out.

const Kit = preload("res://venues/forest_kit.gd")
const FirePit = preload("res://venues/parts/fire_pit.gd")
const FlameShader = preload("res://venues/fire_flame.gdshader")
const GlowShader = preload("res://venues/fire_glow.gdshader")

@export var count := 1:
	set(v):
		count = maxi(v, 1)
		changed()
@export var ring := 0.0:
	set(v):
		ring = v
		changed()
@export var phase := 0.0:
	set(v):
		phase = v
		changed()
@export var skip := PackedInt32Array():   # ring places left empty (something else stands there: Lantern Hall's sakura)
	set(v):
		skip = v
		changed()
@export var size := 1.0:                # scales the whole lantern (1: 1.9 m tall)
	set(v):
		size = v
		changed()
@export var moss := 0.75:
	set(v):
		moss = v
		changed()
@export var role := "stone_light":
	set(v):
		role = v
		changed()
@export_group("Flame")
@export var flame_height := 0.17
@export var flame_radius := 0.05
@export var sway := 0.012
@export var flicker := 0.1
@export var hot := Color("fff6e0")
@export var mid := Color("ffcf6e")
@export var tip := Color("feb95e")
@export var glow := 0.25
@export var light_energy := 0.25
@export var light_range := 1.6

# the lantern's heights (m, at size 1)
const FOOT := [0.0, 0.18]
const SHAFT := [0.18, 0.78]
const DECK := [0.78, 0.92]
const BOX := [0.92, 1.24]
const ROOF := [1.24, 1.62]
const BOX_HALF := 0.17

var _clock_mats: Array = []
var _lamps: Array = []         # [OmniLight3D, seed]
var _driven := false


## Each lantern's firebox middle, in this node's frame.
func lamps() -> PackedVector3Array:
	var out := PackedVector3Array()
	for x in _xforms():
		out.append((x as Transform3D) * (Vector3(0, (BOX[0] + BOX[1]) * 0.5, 0) * size))
	return out


func _xforms() -> Array:
	var out: Array = []
	var n := count
	for i in n:
		if i in skip:
			continue
		var b := Basis(Vector3.UP, -TAU * i / n + deg_to_rad(phase))
		var at := b * Vector3(0, 0, -ring) if n > 1 else Vector3.ZERO
		out.append(Transform3D(b.scaled(Vector3.ONE * size), at))      # faces the middle: its -Z out, +Z in
	return out


func _make(v: Node) -> void:
	_clock_mats.clear()
	_lamps.clear()
	var stone := Kit.stone_mat(v, role, 0.0, moss, 0.0)
	var meshes := _meshes()
	var fire := Engine.is_editor_hint() or not ("--fire=0" in OS.get_cmdline_user_args())
	var wind: Vector2 = v.local_wind(self) if v.has_method("local_wind") else Vector2.ZERO
	var flame_mesh := VenueMesh.lathe(FirePit.teardrop(), 24)
	var k := 0
	for xf in _xforms():
		var lantern := Node3D.new()
		lantern.name = "Toro%d" % k
		put(lantern, xf)
		for m in meshes:
			var mi := MeshInstance3D.new()
			mi.mesh = m
			mi.material_override = stone
			mi.set_meta("mossy", true)
			lantern.add_child(mi)
			mi.add_child(VenueMesh.hull_outline(m, Kit.line_color(v, v.tone(role)), 0.01))
		if fire:
			_flame(lantern, flame_mesh, wind, float(k) * 5.17 + 2.3)
		k += 1
	var shapes: Array = []
	var xfs: Array = []
	for xf in _xforms():
		var c := CylinderShape3D.new()
		c.radius = 0.4 * size
		c.height = ROOF[1] * size
		shapes.append(c)
		xfs.append(Transform3D(Basis(), (xf as Transform3D).origin + Vector3(0, ROOF[1] * size * 0.5, 0)))
	collide(shapes, xfs)


func _meshes() -> Array:
	var out: Array = []
	# foot: a six-sided block with a rounded top edge
	out.append(Kit.flat(VenueMesh.lathe(PackedVector2Array([Vector2(0, FOOT[0]), Vector2(0.36, FOOT[0]),
		Vector2(0.36, FOOT[1] - 0.05), Vector2(0.31, FOOT[1]), Vector2(0, FOOT[1])]), 6)))
	# shaft with a collar at its middle
	var y0: float = SHAFT[0]
	var y1: float = SHAFT[1]
	var ym := (y0 + y1) * 0.5
	out.append(VenueMesh.lathe(PackedVector2Array([Vector2(0, y0 - 0.01), Vector2(0.12, y0 - 0.01), Vector2(0.11, ym - 0.04),
		Vector2(0.14, ym - 0.03), Vector2(0.14, ym + 0.03), Vector2(0.11, ym + 0.04), Vector2(0.1, y1 + 0.01), Vector2(0, y1 + 0.01)]), 16))
	# deck: six-sided, wider at the top
	out.append(Kit.flat(VenueMesh.lathe(PackedVector2Array([Vector2(0, DECK[0]), Vector2(0.2, DECK[0]),
		Vector2(0.3, DECK[1] - 0.04), Vector2(0.3, DECK[1]), Vector2(0, DECK[1])]), 6)))
	# firebox: four posts, a sill and a lintel
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var h := BOX_HALF
	var p := 0.035
	for sx in [-1.0, 1.0]:
		for sz in [-1.0, 1.0]:
			VenueMesh.box_into(st, Vector3(sx * (h - p), (BOX[0] + BOX[1]) * 0.5, sz * (h - p)),
				Vector3(p, 0, 0), Vector3(0, (BOX[1] - BOX[0]) * 0.5, 0), Vector3(0, 0, p))
	VenueMesh.box_into(st, Vector3(0, BOX[0] + 0.02, 0), Vector3(h, 0, 0), Vector3(0, 0.02, 0), Vector3(0, 0, h))
	VenueMesh.box_into(st, Vector3(0, BOX[1] - 0.025, 0), Vector3(h + 0.01, 0, 0), Vector3(0, 0.025, 0), Vector3(0, 0, h + 0.01))
	out.append(st.commit())
	# roof: a broad square hip, the eaves turned up at the edge (a four-sided lathe, turned 45 degrees)
	var r0: float = ROOF[0]
	var roof := Kit.flat(VenueMesh.lathe(PackedVector2Array([Vector2(0, r0), Vector2(0.5, r0 + 0.02),
		Vector2(0.62, r0 + 0.1), Vector2(0.56, r0 + 0.12), Vector2(0.4, r0 + 0.15), Vector2(0.12, r0 + 0.31),
		Vector2(0.08, r0 + 0.33), Vector2(0, r0 + 0.33)]), 4))
	out.append(_turned(roof, PI * 0.25))
	# the finial: a jewel on a little neck
	var y := r0 + 0.32
	out.append(VenueMesh.lathe(PackedVector2Array([Vector2(0, y), Vector2(0.06, y), Vector2(0.05, y + 0.04),
		Vector2(0.075, y + 0.08), Vector2(0.06, y + 0.12), Vector2(0.02, y + 0.17), Vector2(0, y + 0.18)]), 12))
	return out


static func _turned(m: ArrayMesh, a: float) -> ArrayMesh:
	var arr := m.surface_get_arrays(0)
	var b := Basis(Vector3.UP, a)
	var pos: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
	var nor: PackedVector3Array = arr[Mesh.ARRAY_NORMAL]
	for i in pos.size():
		pos[i] = b * pos[i]
		nor[i] = b * nor[i]
	arr[Mesh.ARRAY_VERTEX] = pos
	arr[Mesh.ARRAY_NORMAL] = nor
	var out := ArrayMesh.new()
	out.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
	return out


func _flame(lantern: Node3D, mesh: Mesh, wind: Vector2, sd: float) -> void:
	var base := Vector3(0, BOX[0] + 0.04, 0)
	var fm := _clocked(FlameShader, wind)
	fm.set_shader_parameter("hot", hot)
	fm.set_shader_parameter("mid", mid)
	fm.set_shader_parameter("tip", tip)
	var fl := MeshInstance3D.new()
	fl.mesh = mesh
	fl.material_override = fm
	fl.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	fl.custom_aabb = AABB(Vector3(-0.2, -0.05, -0.2), Vector3(0.4, 0.4, 0.4))
	fl.position = base
	fl.set_instance_shader_parameter("seed", sd)
	lantern.add_child(fl)
	var gm := _clocked(GlowShader, wind)
	gm.set_shader_parameter("color", tip)
	gm.set_shader_parameter("strength", glow)
	gm.set_shader_parameter("size", 2.2)
	gm.render_priority = 2
	var gl := MeshInstance3D.new()
	gl.mesh = QuadMesh.new()
	gl.material_override = gm
	gl.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	gl.custom_aabb = AABB(Vector3(-0.6, -0.3, -0.6), Vector3(1.2, 1.2, 1.2))
	gl.position = base
	gl.set_instance_shader_parameter("seed", sd)
	lantern.add_child(gl)
	if light_energy > 0.0:
		var lamp := OmniLight3D.new()
		lamp.light_color = tip.lerp(mid, 0.4)
		lamp.light_energy = light_energy
		lamp.omni_range = light_range
		lamp.shadow_enabled = false
		lamp.position = base + Vector3(0, flame_height * 0.5, 0)
		lantern.add_child(lamp)
		_lamps.append([lamp, sd])


func _clocked(sh: Shader, wind: Vector2) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = sh
	m.set_shader_parameter("flame_height", flame_height)
	m.set_shader_parameter("flame_radius", flame_radius)
	m.set_shader_parameter("sway", sway)
	m.set_shader_parameter("flicker", flicker)
	m.set_shader_parameter("wind", wind * 0.15)     # (sheltered in the firebox)
	_clock_mats.append(m)
	return m


func update(t: float) -> void:
	_driven = true
	for m in _clock_mats:
		m.set_shader_parameter("now", t)
	for l in _lamps:
		var sd: float = l[1]
		var st := 0.5 * sin(t * 9.1 + sd * 2.0) + 0.3 * sin(t * 14.3 + sd * 5.1) + 0.2 * sin(t * 23.7 + sd)
		(l[0] as OmniLight3D).light_energy = light_energy * (1.0 + 0.25 * st)


func _process(_delta: float) -> void:
	if not _driven and not _clock_mats.is_empty():
		update(Time.get_ticks_msec() / 1000.0)
		_driven = false


## Whether the world point `xz` lies under a lantern's foot.
func ground_covered(xz: Vector2) -> bool:
	for xf in _xforms():
		var o: Vector3 = global_transform * (xf as Transform3D).origin
		if Vector2(o.x, o.z).distance_to(xz) < 0.45 * size:
			return true
	return false
