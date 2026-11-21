@tool
extends "res://venues/venue_part.gd"
## Ground-hugging smoke: `count` particles drifting low over the ground round
## this node's origin (the floor's middle, at the floor's height), each leaving
## a long trail of even width in one flat, translucent colour, the trails
## merging where they cross. Reusable: any venue adds one; on the bare dohyo
## the replay viewer adds one with `--smoke=1`.
##
##   - Carried by a steady `wind` and curl-noise swirls (`curl_*`), a pure
##     function of time; each particle sprung toward its own height (1 cm to
##     `home_max` over the floor or the mound), bobbing a little.
##   - Pushed out of and dragged along by colliders: the wrestlers' parts (the
##     whole replay, uploaded at plan()), and live capsules from the host each
##     frame (set_live(): the gyoji, spectators).
##   - Nudged by each thud's wave (and the bout-ending touch's): an unseen
##     ring that runs out quickly through the smoke but only nudges it.
##   - Starting over when caught (`stuck_share` > 0): slower than that share
##     of the wind, it reappears at a seeded spot in the square, the old trail
##     ageing out as a wrap's does.
##   - Out of the way: trails near the camera fade out (`near_fade`) unless
##     they're out at the screen's edge (`clear_middle`), as drifting_ash.gd's.
##   - Wrapping round a world-space square (`half_size`): out downwind, back in
##     upwind at a seeded height; its old trail ages out where it was (the
##     ribbon skips the jump) while the new one grows.
##
## The particles step on the GPU (smoke_trails.glsl, a compute shader on the
## main rendering device) at a fixed STEP on the replay clock: playing runs as
## many steps as the clock moved; scrubbing back starts them over from their
## seeds and catches up (fast: a step is one small dispatch), so a replay looks
## the same however it's reached. They start `trail_time` + 1 s before the
## replay (the wrestlers held in their first pose), so the trails are full
## length from the first frame. Every `trail_time` / `rows` s each position
## goes into a ring of rows in a float texture, which the trail material
## (smoke_trails.gdshader) draws as one MultiMesh of camera-facing ribbons.
## Needs the Forward+ or Mobile renderer (a RenderingDevice); without one it
## draws nothing. `-- --smoke=0` leaves every venue's out, `--smoke-halftone`
## turns halftone on, `--smoke-set=key=value;...` tries other settings.

const ReplayGeoms = preload("res://replay_geoms.gd")
const DohyoShape = preload("res://dohyo_shape.gd")
const COMPUTE_SHADER := "res://venues/smoke_trails.glsl"   # (load()ed: an RDShaderFile, imported by the editor)
const TrailShader = preload("res://venues/smoke_trails.gdshader")

const STEP := 1.0 / 60.0        # s of replay time per simulation step
const MAX_STEPS := 1200         # per rendered frame, when catching up (20 s)
const GROUP := 64               # keep in step with local_size_x
const MAX_LIVE := 768           # live capsules a frame
const FOOT_SHARE := 0.35        # of a foot's thud that counts
const MAX_BOXES := 8            # raised ground (keep in step with the .glsl's boxes[])

@export var count := 1300:
	set(v):
		count = v
		changed()
@export var half_size := 10.0:                 # m: the square they live in (half its side)
	set(v):
		half_size = v
		changed()
@export var on_mound := true                   # the ground has the dohyo's mound (else the flat floor)
@export var trail_time := 3.0:                 # s of history each trail shows
	set(v):
		trail_time = v
		changed()
@export var rows := 48:                        # samples along a trail
	set(v):
		rows = v
		changed()
@export var width := 0.04:                     # m
	set(v):
		width = v
		changed()
@export var color := Color(0.93, 0.89, 0.97, 0.3):    # creamy lavender, its alpha the translucency
	set(v):
		color = v
		changed()
@export_enum("none", "shrink", "fade") var tail := 1:     # how a trail's end goes: a point, or fading out (fade: crossing trails can show a seam)
	set(v):
		tail = v
		changed()
@export var tail_share := 0.3:                 # of the trail the tail takes
	set(v):
		tail_share = v
		changed()
@export var near_fade := Vector2(1.5, 4.0)        # m from the camera: trails gone .. whole (out of the way of the bout, as drifting_ash.gd's)
@export var clear_middle := Vector2(0.55, 0.85)   # screen radius: faded .. kept (at the edges they still frame it)
@export var halftone := false:
	set(v):
		halftone = v
		changed()
@export var dot_px := 4.0
@export var seed := 7
@export_group("Flow")
@export var wind := Vector2(0.15, 0.05)        # m/s
@export var curl_scale := 0.5                  # swirl cells per metre
@export var curl_strength := 1.2               # m/s the swirls add
@export var curl_speed := 0.15
@export var relax := 0.6                       # s a particle takes to follow the flow
@export var home_max := 0.4                    # m: the highest a particle rides over the ground
@export var bob := 0.04                        # m it bobs up and down
@export var spring := 6.0                      # 1/s²: back toward its height
@export var damping := 3.5                     # 1/s
@export var stuck_share := 0.0                 # a particle slower than this share of the wind is caught (behind a collider, in a wake) and starts over at a seeded spot, its trail ageing out (0: never)
@export var ceiling := 0.5                     # m it can be flung over its height
@export_group("Source")
## A pot pouring smoke (jokoro.gd), when `source_radius` > 0: every particle
## is born on a disc of sand at this node's origin, `source_height` up, on a
## steady cycle of `life` s, rises (`rise`), spills over the lip (`lip_height`
## up, `pot_radius` out: `spill`) and sinks down its side (`fall`) onto the
## ground, where it drifts as the square's smoke does. Put the node on the
## floor under the pot, `on_mound` off unless the mound is under it.
@export var source_radius := 0.0               # m: the sand's (0: no source)
@export var source_height := 0.95              # m: the sand over this node
@export var lip_height := 1.07                 # m: the lip's top over this node
@export var pot_radius := 0.88                 # m: the pot's outer radius
@export var rise := 0.1                        # m/s up off the sand
@export var life := 14.0                       # s from the sand to being born again
@export var spill := 0.22                      # m/s out over the lip
@export var fall := 0.16                       # m/s down the pot's side
@export_group("Colliders")
@export var pad := 0.03                        # m kept off a collider
@export var live_from_host := true             # also the gyoji and spectators (the host viewer's children with capsules_at())
@export var wake := 0.25                       # m round a collider it drags them in
@export var wake_drag := 8.0                   # 1/s
@export_group("Thuds")
@export var ripple_min := 1200.0               # N (a foot's counts FOOT_SHARE)
@export var unit_force := 3000.0               # N for a ring of unit strength
@export var ring_speed := 60.0                 # m/s: the wave runs quickly through the smoke ...
@export var ring_width := 0.8                  # m
@export var ring_life := 1.8                   # s (1/e)
@export var push := 0.8                        # m/s ... and pushes it out (unit strength)
@export var lift := 0.0                        # m/s up, unit strength

var _rd: RenderingDevice = null
var _shader := RID()
var _pipeline := RID()
var _parts := RID()
var _trail := RID()
var _caps := RID()
var _params := RID()
var _thuds := RID()
var _live := RID()
var _set := RID()
var _trail_tex: Texture2DRD = null
var _mat: ShaderMaterial = null
var _n := 0
var _caps_c := 0                # capsules per frame
var _frames := 1
var _frame_dt := 0.02
var _thud_n := 0
var _live_n := 0
var _live_data := PackedFloat32Array()
var _sim_t := -1e6              # (not started)
var _step_i := 0
var _writes := 0
var _stride := 4
var _boxes := PackedFloat32Array()      # raised ground: per box min x, min z, max x, max z, top y, 0, 0, 0


## The venue's raised ground (its parts' raised_ground(): block.gd platforms),
## the nearest MAX_BOXES to this node, as the compute shader takes them.
func _raised(v: Node) -> PackedFloat32Array:
	var out := PackedFloat32Array()
	if v == null:
		return out
	var found: Array = []
	var stack: Array = [v]
	while not stack.is_empty():
		var n: Node = stack.pop_back()
		if n.has_method("raised_ground"):
			var r: Array = n.raised_ground()
			if not r.is_empty():
				found.append(r)
		stack.append_array(n.get_children())
	var o := Vector2(global_position.x, global_position.z)
	found.sort_custom(func(a, b): return (a[0] as Rect2).get_center().distance_to(o) < (b[0] as Rect2).get_center().distance_to(o))
	for r in found.slice(0, MAX_BOXES):
		var rc: Rect2 = r[0]
		out.append_array(PackedFloat32Array([rc.position.x, rc.position.y, rc.end.x, rc.end.y, r[1], 0.0, 0.0, 0.0]))
	return out


func _make(v: Node) -> void:
	_free_rd()
	if Engine.is_editor_hint() or "--smoke=0" in OS.get_cmdline_user_args():
		return
	for arg in OS.get_cmdline_user_args():
		# `--smoke-set=count=800;width=0.04;wind=Vector2(0.2,0)`: try settings (values as GDScript)
		if arg.begins_with("--smoke-set="):
			for pair in arg.substr(12).split(";", false):
				var kv := pair.split("=", true, 1)
				if kv.size() == 2 and kv[0] in self:
					set(kv[0], str_to_var(kv[1]))
	_rd = RenderingServer.get_rendering_device()
	if _rd == null:
		push_warning("smoke_trails: no RenderingDevice (Compatibility renderer?), no smoke")
		return
	_n = maxi(count, 1)
	_stride = maxi(1, roundi(trail_time / (rows * STEP)))
	var sf = load(COMPUTE_SHADER) if ResourceLoader.exists(COMPUTE_SHADER) else null
	if not sf is RDShaderFile:
		push_warning("smoke_trails: %s isn't imported (open the project in the editor once), no smoke" % COMPUTE_SHADER)
		_rd = null
		return
	var spirv: RDShaderSPIRV = sf.get_spirv()
	if spirv.compile_error_compute != "":
		push_error("smoke_trails: " + spirv.compile_error_compute)
		_rd = null
		return
	_shader = _rd.shader_create_from_spirv(spirv)
	_pipeline = _rd.compute_pipeline_create(_shader)
	_parts = _rd.storage_buffer_create(_n * 32)
	var fmt := RDTextureFormat.new()
	fmt.width = _n
	fmt.height = rows + 1
	fmt.format = RenderingDevice.DATA_FORMAT_R32G32B32A32_SFLOAT
	fmt.usage_bits = RenderingDevice.TEXTURE_USAGE_STORAGE_BIT | RenderingDevice.TEXTURE_USAGE_SAMPLING_BIT \
		| RenderingDevice.TEXTURE_USAGE_CAN_UPDATE_BIT
	_trail = _rd.texture_create(fmt, RDTextureView.new(), [])
	_trail_tex = Texture2DRD.new()
	_trail_tex.texture_rd_rid = _trail
	_boxes = _raised(v)
	_params = _rd.storage_buffer_create((13 + 2 * MAX_BOXES) * 16)
	_live = _rd.storage_buffer_create(MAX_LIVE * 2 * 2 * 16)
	_upload_caps(PackedFloat32Array(), 0, 1, 0.02)
	_upload_thuds([])
	# the trails: a quad per segment (its own, so one across a wrap can be left
	# out), rows of them, one instance a particle
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for k in rows:
		for e in 2:
			for side in 2:
				st.set_uv(Vector2(k + e, side))
				st.set_uv2(Vector2(k, 0))
				st.add_vertex(Vector3.ZERO)
		var a := k * 4
		for idx in [a, a + 1, a + 2, a + 2, a + 1, a + 3]:
			st.add_index(idx)
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.mesh = st.commit()
	mm.instance_count = _n
	var mmi := MultiMeshInstance3D.new()
	mmi.name = "Trails"
	mmi.multimesh = mm
	mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mmi.custom_aabb = AABB(Vector3(-half_size, -1.0, -half_size), Vector3(2.0 * half_size, 3.0, 2.0 * half_size))
	_mat = ShaderMaterial.new()
	_mat.shader = TrailShader
	_mat.render_priority = 2
	_mat.set_shader_parameter("trail", _trail_tex)
	_mat.set_shader_parameter("rows", rows)
	_mat.set_shader_parameter("tail", tail)
	_mat.set_shader_parameter("tail_share", tail_share)
	_mat.set_shader_parameter("width", width)
	_mat.set_shader_parameter("color", color)
	_mat.set_shader_parameter("halftone", halftone or "--smoke-halftone" in OS.get_cmdline_user_args())
	_mat.set_shader_parameter("dot_px", dot_px)
	_mat.set_shader_parameter("near_fade", near_fade)
	_mat.set_shader_parameter("clear_middle", clear_middle)
	mmi.material_override = _mat
	put(mmi)
	_write_params()
	_sim_t = -1e6


func _notification(what: int) -> void:
	if what == NOTIFICATION_PREDELETE:
		_free_rd()


func _free_rd() -> void:
	if _rd == null:
		return
	# (the material lets go of the texture before it's freed)
	if _mat:
		_mat.set_shader_parameter("trail", null)
	if _trail_tex:
		_trail_tex.texture_rd_rid = RID()
	for r in [_set, _pipeline, _shader, _parts, _trail, _caps, _params, _thuds, _live]:
		if r.is_valid():
			_rd.free_rid(r)
	_set = RID()
	_pipeline = RID()
	_shader = RID()
	_parts = RID()
	_trail = RID()
	_caps = RID()
	_params = RID()
	_thuds = RID()
	_live = RID()
	_rd = null


# ------------------------------------------------------------- uploads

func _write_params() -> void:
	var o := global_transform.origin
	var p := PackedFloat32Array([
		o.x, o.z, half_size, o.y,
		DohyoShape.value("clay_top_half"), DohyoShape.value("clay_base_half"), DohyoShape.value("clay_height"), 1.0 if on_mound else 0.0,
		wind.x, wind.y, curl_scale, curl_strength,
		curl_speed, relax, home_max, bob,
		_n, _caps_c, _frames, _frame_dt,
		_thud_n, _live_n, rows, seed,
		ring_speed, ring_width, ring_life, push,
		lift, unit_force, wake, wake_drag,
		spring, damping, ceiling, pad,
		stuck_share, _boxes.size() / 8.0, 0.0, 0.0,
		o.x, o.y + source_height, o.z, source_radius,
		o.y + lip_height, pot_radius, rise, life,
		spill, fall, 0.0, 0.0])
	var bx := _boxes.duplicate()
	bx.resize(MAX_BOXES * 8)
	p.append_array(bx)
	_rd.buffer_update(_params, 0, p.size() * 4, p.to_byte_array())


func _upload_caps(data: PackedFloat32Array, c: int, frames: int, frame_dt: float) -> void:
	if _caps.is_valid():
		_rd.free_rid(_caps)
	var bytes := data.to_byte_array()
	if bytes.is_empty():
		bytes.resize(32)
	_caps = _rd.storage_buffer_create(bytes.size(), bytes)
	_caps_c = c
	_frames = maxi(frames, 1)
	_frame_dt = frame_dt
	_rebind()


func _upload_thuds(list: Array) -> void:
	if _thuds.is_valid():
		_rd.free_rid(_thuds)
	var d := PackedFloat32Array()
	for th in list:
		d.append_array(PackedFloat32Array(th))
	var bytes := d.to_byte_array()
	if bytes.is_empty():
		bytes.resize(16)
	_thuds = _rd.storage_buffer_create(bytes.size(), bytes)
	_thud_n = list.size()
	_rebind()


func _rebind() -> void:
	if not (_parts.is_valid() and _trail.is_valid() and _caps.is_valid() and _thuds.is_valid() and _live.is_valid()):
		return
	if _set.is_valid() and _rd.uniform_set_is_valid(_set):
		_rd.free_rid(_set)
	var us: Array[RDUniform] = []
	var kinds := [[RenderingDevice.UNIFORM_TYPE_STORAGE_BUFFER, _parts], [RenderingDevice.UNIFORM_TYPE_IMAGE, _trail],
		[RenderingDevice.UNIFORM_TYPE_STORAGE_BUFFER, _caps], [RenderingDevice.UNIFORM_TYPE_STORAGE_BUFFER, _params],
		[RenderingDevice.UNIFORM_TYPE_STORAGE_BUFFER, _thuds], [RenderingDevice.UNIFORM_TYPE_STORAGE_BUFFER, _live]]
	for i in kinds.size():
		var u := RDUniform.new()
		u.uniform_type = kinds[i][0]
		u.binding = i
		u.add_id(kinds[i][1])
		us.append(u)
	_set = _rd.uniform_set_create(us, _shader, 0)


## Colliders that aren't in the replay (the gyoji, spectators), this frame:
## `now` and `before` (a step ago) are matching arrays of [a, b, r].
func set_live(now: Array, before: Array) -> void:
	_live_data = PackedFloat32Array()
	var n := mini(now.size(), MAX_LIVE)
	for list in [now, before]:
		for i in n:
			var a: Vector3 = list[i][0]
			var b: Vector3 = list[i][1]
			_live_data.append_array(PackedFloat32Array([a.x, a.y, a.z, list[i][2], b.x, b.y, b.z, 0.0]))
	_live_n = n


## The gyoji's and spectators' capsules now and a step ago, from the replay
## viewer this hangs under (its children with capsules_at(): gyoji.gd, crowd.gd).
## (While catching up after a scrub they stand where they are now.)
func _gather(t: float) -> void:
	var host := get_parent()
	while host and not "play_time" in host:
		host = host.get_parent()
	if host == null:
		return
	var below := global_transform.origin.y + DohyoShape.value("clay_height") + home_max + ceiling
	var now: Array = []
	var before: Array = []
	for c in host.get_children():
		if not c.has_method("capsules_at") or not (c as Node3D).visible:
			continue
		var is_crowd := "collider_version" in c
		var a: Array = c.capsules_at(t, below) if is_crowd else c.capsules_at(t)
		var b: Array = c.capsules_at(t - STEP, below) if is_crowd else c.capsules_at(t - STEP)
		if a.size() != b.size():
			b = a          # (someone knocked over just now: no velocity this frame)
		now.append_array(a)
		before.append_array(b)
	set_live(now, before)


# --------------------------------------------------------------- reactions

func plan(data: Dictionary, win: Dictionary, thuds: Array) -> void:
	if _rd == null:
		return
	var frames: Array = data.get("frames", [])
	var caps := PackedFloat32Array()
	var all: Array = []
	for w in ReplayGeoms.wrestlers(data):
		all.append_array(w["geoms"])
	for f in frames.size():
		for cap in ReplayGeoms.world(all, frames, [f, f, 0.0]):
			var a: Vector3 = cap[0]
			var b: Vector3 = cap[1]
			caps.append_array(PackedFloat32Array([a.x, a.y, a.z, cap[2], b.x, b.y, b.z, 0.0]))
	_upload_caps(caps, all.size() if not frames.is_empty() else 0, frames.size(), float(data.get("dt", 0.02)))
	var list: Array = []
	for th in thuds:
		var smack := float(th["smack"]) * (FOOT_SHARE if str(th.get("part", "")).begins_with("foot") else 1.0)
		if smack >= ripple_min:
			var at: Array = th["at"]
			list.append([float(th["t"]), at[0], at[2], smack])
	if not win.is_empty():
		var wa: Vector3 = win["at"]
		list.append([float(win["t"]), wa.x, wa.z, unit_force])
	_upload_thuds(list)
	_sim_t = -1e6


func update(t: float) -> void:
	if _rd == null or not _set.is_valid():
		return
	if live_from_host:
		_gather(t)
	var lb := _live_data.to_byte_array()
	if not lb.is_empty():
		_rd.buffer_update(_live, 0, lb.size(), lb)
	_write_params()
	var groups := ceili(_n / float(GROUP))
	var cl := _rd.compute_list_begin()
	_rd.compute_list_bind_compute_pipeline(cl, _pipeline)
	_rd.compute_list_bind_uniform_set(cl, _set, 0)
	if _sim_t < -1e5 or t < _sim_t - STEP * 0.5:
		# from the start: every particle from its seed, a pre-roll before the
		# replay's first frame so the trails are already long
		_sim_t = -(maxf(trail_time, life if source_radius > 0.0 else 0.0) + 1.0)
		_dispatch(cl, groups, _sim_t, 1, -1)
		_step_i = 0
		_writes = 0
	var n := mini(int((t - _sim_t) / STEP), MAX_STEPS)
	for i in n:
		_sim_t += STEP
		_step_i += 1
		var slot := -1
		if _step_i % _stride == 0:
			slot = _writes % rows
			_writes += 1
		_dispatch(cl, groups, _sim_t, 0, slot)
	_rd.compute_list_end()
	_mat.set_shader_parameter("head", _writes)
	_mat.set_shader_parameter("phase", float(_step_i % _stride) / _stride)


func _dispatch(cl: int, groups: int, t: float, mode: int, slot: int) -> void:
	var pcb := PackedByteArray()
	pcb.resize(16)
	pcb.encode_float(0, t)
	pcb.encode_float(4, STEP)
	pcb.encode_s32(8, mode)
	pcb.encode_s32(12, slot)
	_rd.compute_list_set_push_constant(cl, pcb, pcb.size())
	_rd.compute_list_dispatch(cl, groups, 1, 1)
	_rd.compute_list_add_barrier(cl)
