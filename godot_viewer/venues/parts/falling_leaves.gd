@tool
extends "res://venues/venue_part.gd"
## Falling leaves (reusable): `count` leaves (forest_kit.gd's rounded diamond)
## dropping from under the canopy clumps other parts offer (leaf_sources():
## camphor_trees.gd), zigzagging and tumbling down, drifting on the breeze and
## swaying with the same gust wave and thud rings as the trees and vines
## (forest.gdshaderinc), then lying flat on the floor a while before shrinking
## away and falling again elsewhere. Only from clumps more than `keep_out` + 2 m
## out and within `reach`, and never drawn over the ring (inside the square
## `keep_out`). Closed form in the replay clock (falling_leaves.gdshader), so
## scrubbing works. One MultiMesh; two flat tones (front `role`, back `back_role`).
## Put the node at the floor's height, unturned. `-- --leaves=0` leaves them out.
## They land on raised ground (every part's raised_ground(): block.gd's
## platforms, hinadan.gd's plots). `shape` "petal": a cherry petal (rounded,
## notched at the tip) instead of the forest's leaf (Lantern Hall's sakura).

const Kit = preload("res://venues/forest_kit.gd")
const LeafShader = preload("res://venues/falling_leaves.gdshader")
const MAX_SOURCES := 64        # keep in step with the shader
const MAX_RAISED := 16

@export var count := 375:
	set(v):
		count = v
		changed()
@export var size := 0.3:                   # m long
	set(v):
		size = v
		changed()
@export var period := 40.0:                # s: a leaf's fall, rest and fade, about
	set(v):
		period = v
		changed()
@export var fall_speed := 0.55:            # m/s
	set(v):
		fall_speed = v
		changed()
@export var sway_amp := 0.45:              # m it zigzags each way
	set(v):
		sway_amp = v
		changed()
@export var sway_period := 2.8:            # s
	set(v):
		sway_period = v
		changed()
@export var drift := 0.2:                  # m/s down the venue's wind
	set(v):
		drift = v
		changed()
@export var breeze := 3.0:                 # how hard the trees' gust carries a falling leaf (its bend weight)
	set(v):
		breeze = v
		changed()
@export var keep_out := 5.5:
	set(v):
		keep_out = v
		changed()
@export var source_margin := 2.0:          # m past keep_out a clump must be to drop leaves
	set(v):
		source_margin = v
		changed()
@export var reach := 20.0:
	set(v):
		reach = v
		changed()
@export var seed := 3:
	set(v):
		seed = v
		changed()
@export var shape := "leaf":                # "leaf" (forest_kit.gd's) or "petal"
	set(v):
		shape = v
		changed()
@export var role := "leaf_light"
@export var back_role := "leaf"
@export var gust := 0.14                   # as the trees' (camphor_trees.gd gust)

var _clock: Array = []
var _stirs: Array = []
var _driven := false


func _make(v: Node) -> void:
	_clock.clear()
	if not Engine.is_editor_hint() and "--leaves=0" in OS.get_cmdline_user_args():
		return
	var srcs: Array = []
	if v and "_part_list" in v:
		for p in v._part_list:
			if p != self and p.has_method("leaf_sources"):
				srcs.append_array(p.leaf_sources())
	var inv := global_transform.affine_inverse()
	var keep: Array = []
	for s4 in srcs:
		var c: Vector3 = inv * Vector3(s4.x, s4.y, s4.z)
		var d := Vector2(c.x, c.z).length()
		if maxf(absf(c.x), absf(c.z)) > keep_out + source_margin and d < reach:
			keep.append([d, Vector4(c.x, c.y, c.z, s4.w)])
	keep.sort_custom(func(a, b): return a[0] < b[0])
	if keep.size() > MAX_SOURCES:      # every so many, so they spread right round
		var picked: Array = []
		for i in MAX_SOURCES:
			picked.append(keep[int(float(i) * keep.size() / MAX_SOURCES)])
		keep = picked
	var arr: Array = []
	for i in MAX_SOURCES:
		arr.append(keep[i][1] if i < keep.size() else Vector4.ZERO)
	var m := ShaderMaterial.new()
	m.shader = LeafShader
	m.set_shader_parameter("sources", arr)
	m.set_shader_parameter("source_n", keep.size())
	var rs: Array = []
	var ry: Array = []
	if v and "_part_list" in v:
		for p in v._part_list:
			if p.has_method("raised_ground"):
				var r: Array = p.raised_ground()
				if r.size() == 2 and rs.size() < MAX_RAISED:
					var rect: Rect2 = r[0]
					var a := inv * Vector3(rect.position.x, float(r[1]), rect.position.y)
					var b := inv * Vector3(rect.end.x, float(r[1]), rect.end.y)
					rs.append(Vector4(minf(a.x, b.x), minf(a.z, b.z), maxf(a.x, b.x), maxf(a.z, b.z)))
					ry.append(a.y)
	m.set_shader_parameter("raised_n", rs.size())
	while rs.size() < MAX_RAISED:
		rs.append(Vector4.ZERO)
		ry.append(0.0)
	m.set_shader_parameter("raised", rs)
	m.set_shader_parameter("raised_y", PackedFloat32Array(ry))
	for k in ["period", "fall_speed", "sway_amp", "sway_period", "drift", "breeze", "size", "keep_out"]:
		m.set_shader_parameter(k, get(k))
	m.set_shader_parameter("seed", float(seed))
	m.set_shader_parameter("albedo", v.tone(role))
	m.set_shader_parameter("albedo_back", v.tone(back_role))
	m.set_shader_parameter("shade", Style.SHADE)
	var w: Vector2 = v.wind if "wind" in v else Vector2.ZERO
	m.set_shader_parameter("wind_dir", w.normalized() if w.length() > 1e-4 else Vector2(1, 0))
	m.set_shader_parameter("gust", gust)
	m.set_shader_parameter("gust_swing", gust * 0.6)
	m.set_shader_parameter("flutter", 0.0)
	_clock = [m]
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.mesh = _leaf_mesh()
	mm.instance_count = count
	for i in count:
		mm.set_instance_transform(i, Transform3D.IDENTITY)
	var mmi := MultiMeshInstance3D.new()
	mmi.multimesh = mm
	mmi.material_override = m
	mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mmi.custom_aabb = AABB(Vector3(-reach - 6, -1, -reach - 6), Vector3(2 * reach + 12, 16, 2 * reach + 12))
	put(mmi)


## The leaf, 1 long, flat in XZ round its middle, facing up.
func _leaf_mesh() -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var o := petal_outline() if shape == "petal" else Kit.leaf_outline()
	var c := PETAL_MID if shape == "petal" else Kit.LEAF_MID
	var mid := Vector3.ZERO
	for j in o.size():
		var a := o[j] - c
		var b := o[(j + 1) % o.size()] - c
		VenueMesh.tri(st, mid, Vector3(a.x, 0, a.y), Vector3(b.x, 0, b.y), Vector3.UP)
	return st.commit()


## A cherry petal, 1 long (base at the origin, tip at +y): narrow at the base,
## round, a small notch in its tip; drawn as a fan from PETAL_MID.
const PETAL_MID := Vector2(0.0, 0.5)
static func petal_outline() -> PackedVector2Array:
	return Kit.round_corners(PackedVector2Array([Vector2(0, 0), Vector2(0.3, 0.32), Vector2(0.36, 0.7), Vector2(0.2, 1.0),
		Vector2(0, 0.88), Vector2(-0.2, 1.0), Vector2(-0.36, 0.7), Vector2(-0.3, 0.32)]), 0.12, 4)


func plan(_data: Dictionary, win: Dictionary, thuds: Array) -> void:
	_stirs = Kit.plan_stirs(thuds, win)


func update(t: float) -> void:
	_driven = true
	Kit.clock(_clock, t, Kit.stirs_at(_stirs, t))


func _process(_delta: float) -> void:
	if not _driven and not _clock.is_empty():
		update(Time.get_ticks_msec() / 1000.0)
		_driven = false
