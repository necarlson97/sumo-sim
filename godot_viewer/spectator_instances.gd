extends Node3D
## Spectators drawn as MultiMeshes: one per seat (spectator.gd crowd_mesh, the
## seat's parts in its still pose), every spectator on it an instance posed in
## the vertex shader (crowd.gdshaderinc) from spectator_clips.gd's bone texture.
## Each instance has its own row (a clip played from its still pose), start
## time and colours, so a whole crowd plays its clips on its own clocks for
## the cost of setting one uniform a frame (set_time). Used by crowd.gd and
## spectator_bake.tscn.
##
##   setup(people)   people: [{base: Transform3D, seat, row, start, robe, skin, [mirrored]}]
##                   (mirrored: base flips their x; they go on a MultiMesh of the
##                   seat's mesh with its winding reversed, as one instance can't flip it)
##   set_cue(i, row, start), set_hidden(i, hidden), refresh() after new rows,
##   set_time(t) every frame
##
## Every instance also idles (breathes, bobs its head: crowd.gdshaderinc
## crowd_idle_offset, numbers from IDLE); idle_offset() is the same on the CPU,
## for what rides a head (crowd.gd's faces). `idle` scales it (0: none).

const Style = preload("res://style.gd")
const Spectator = preload("res://spectator.gd")
const SpectatorPoses = preload("res://spectator_poses.gd")
const Clips = preload("res://spectator_clips.gd")

const AABB_ALL := AABB(Vector3(-20, -3, -20), Vector3(40, 8, 40))
const FAR := 1e6                       # a start this far ahead: the still pose
## The idling, as crowd.gdshaderinc's uniforms (see there): m and cycles a second.
const IDLE := {"crowd_breath_rise": 0.004, "crowd_breath_swell": 0.003, "crowd_breath_rate": 0.25,
	"crowd_bob": Vector2(0.010, 0.006), "crowd_bob_rate": 0.15}

var shadows := true
var idle := 1.0                         # scales the idling (set before setup)
var _mms := {}                          # "seat|mirrored (0 / 1)" -> MultiMesh
var _slots: Array = []                  # per person: [seat, instance]
var _bases: Array = []                  # per person: Transform3D
var _hidden: Array = []

var _mats: Array = []                   # [skin, robe] toon materials, outline next pass
var _tex: ImageTexture = null
var _rows := -1                         # rows in _tex


func _materials() -> Array:
	if _mats.is_empty():
		for part in 2:
			var m := ShaderMaterial.new()
			m.shader = Style.shader("crowd_toon")
			m.set_shader_parameter("part", part)
			m.set_shader_parameter("shade", Style.SHADE)
			var o := ShaderMaterial.new()
			o.shader = Style.shader("crowd_outline")
			o.set_shader_parameter("part", part)
			o.set_shader_parameter("ink", Style.INK)
			o.set_shader_parameter("width", 0.007)
			m.next_pass = o
			for mat in [m, o]:
				for k in IDLE:
					mat.set_shader_parameter(k, IDLE[k])
				mat.set_shader_parameter("crowd_idle", idle)
			_mats.append(m)
	return _mats


## The seat's still (neutral) pose: what its mesh is built in.
static func seat_pose(seat: String) -> String:
	return SpectatorPoses.by_seat()[seat]["neutral"]


func setup(people: Array) -> void:
	for c in get_children():
		c.queue_free()
	_mms.clear()
	_slots.clear()
	_bases.clear()
	_hidden.clear()
	var counts := {}
	for p in people:
		var key := "%s|%d" % [p["seat"], int(p.get("mirrored", false))]
		counts[key] = int(counts.get(key, 0)) + 1
	for key in counts:
		var mesh := Spectator.crowd_mesh(seat_pose(key.get_slice("|", 0)), self, key.ends_with("|1"))     # its own: the materials go on it
		for k in 2:
			mesh.surface_set_material(k, _materials()[k])
		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.use_custom_data = true
		mm.mesh = mesh
		mm.instance_count = counts[key]
		var mmi := MultiMeshInstance3D.new()
		mmi.multimesh = mm
		mmi.custom_aabb = AABB_ALL

		if not shadows:
			mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		add_child(mmi)
		_mms[key] = mm
		counts[key] = 0
	for p in people:
		var key := "%s|%d" % [p["seat"], int(p.get("mirrored", false))]
		var i: int = counts[key]
		counts[key] = i + 1
		_slots.append([key, i])
		_bases.append(p["base"])
		_hidden.append(false)
		var mm: MultiMesh = _mms[key]
		mm.set_instance_transform(i, p["base"])
		mm.set_instance_custom_data(i, Color(float(p["start"]), float(p["row"]), _pack(p["robe"]), _pack(p["skin"])))
	refresh()


## Person i plays `row` from replay time `start` (FAR: held still in its frame 0).
func set_cue(i: int, row: int, start: float) -> void:
	var mm: MultiMesh = _mms[_slots[i][0]]
	var c := mm.get_instance_custom_data(_slots[i][1])
	mm.set_instance_custom_data(_slots[i][1], Color(start, float(row), c.b, c.a))


## Hide person i (a simulated spectator stands in) or show them again.
func set_hidden(i: int, hidden: bool) -> void:
	if _hidden[i] == hidden:
		return
	_hidden[i] = hidden
	var xf: Transform3D = Transform3D(Basis().scaled(Vector3.ZERO), (_bases[i] as Transform3D).origin) if hidden else _bases[i]
	(_mms[_slots[i][0]] as MultiMesh).set_instance_transform(_slots[i][1], xf)


## Hand the shaders the bone texture as it is now (rebuilt if rows were added).
func refresh() -> void:
	var d := Clips.bone_image()
	if d["rows"] == _rows and _tex != null:
		return
	_rows = d["rows"]
	_tex = ImageTexture.create_from_image(d["image"])
	for m in _materials():
		for mat in [m, m.next_pass]:
			mat.set_shader_parameter("crowd_bones", _tex)
			mat.set_shader_parameter("crowd_frames", d["frames"])
			mat.set_shader_parameter("crowd_fps", Clips.FPS)
			mat.set_shader_parameter("crowd_bone_count", Clips.BONES)


## A venue's stands cut away round the camera (crowd.gdshaderinc crowd_cut):
## `cut` (sections, podium apothem; x 0: none), the camera's world xz.
func set_cut(cut: Vector2, cam: Vector2) -> void:
	for m in _materials():
		for mat in [m, m.next_pass]:
			mat.set_shader_parameter("crowd_cut", cut)
			mat.set_shader_parameter("crowd_cam", cam)


func set_time(t: float) -> void:
	for m in _materials():
		m.set_shader_parameter("crowd_time", t)
		m.next_pass.set_shader_parameter("crowd_time", t)


## Person i's instance id (on its seat's MultiMesh): what its idling is seeded from.
func instance_id(i: int) -> int:
	return _slots[i][1]


## How far idling moves person `id`'s head (instance_id) at time t, in their
## frame: crowd.gdshaderinc crowd_idle_offset(id, 1, true).
func head_offset(id: int, t: float) -> Vector3:
	var f := float(id)
	var br: float = IDLE["crowd_breath_rate"] * (0.8 + 0.4 * fposmod(f * 0.7548777, 1.0))
	var o := Vector3(0, IDLE["crowd_breath_rise"] * sin(TAU * (t * br + fposmod(f * 0.6180340, 1.0))), 0)
	var bob: Vector2 = IDLE["crowd_bob"]
	var h1 := fposmod(f * 0.6180340, 1.0)
	var h2 := fposmod(f * 0.7548777, 1.0)
	var h3 := fposmod(f * 0.5698403, 1.0)
	var h4 := fposmod(f * 0.4142136, 1.0)
	var r: float = IDLE["crowd_bob_rate"] * (0.8 + 0.4 * h4)
	var nod := 0.67 * sin(TAU * (t * r + h3)) + 0.33 * sin(TAU * (t * r * 2.31 + h1))
	var sway := 0.67 * sin(TAU * (t * r * 0.83 + h4)) + 0.33 * sin(TAU * (t * r * 1.77 + h2))
	o += Vector3(sway * bob.y, -0.25 * maxf(nod, 0.0) * bob.x, nod * bob.x)
	return o * idle


## An sRGB colour's 8-bit channels in one float (exact in a float32).
static func _pack(c: Color) -> float:
	return float((c.r8 << 16) | (c.g8 << 8) | c.b8)
