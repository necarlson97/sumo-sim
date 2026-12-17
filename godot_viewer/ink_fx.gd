## The ink view's compute passes (ink_view.gd puts this on its camera): after it has
## drawn the wrestlers' hulls (ink_hull.gdshader) and bodies, an opening of the ink
## (ink_open.comp): every part of a line thinner than RHO_FRAC of its width taken away,
## the rest kept as it was, cut ends rounded. The result (`out_tex`: palette index,
## cover, the nearest depth the ink view has round it, the notch fill: ink_open.comp) is what ink_composite.gdshader lays into the main
## view. The compute shader is plain GLSL read as text, compiled here.
extends CompositorEffect

const RHO_FRAC := 0.45                   # of the expected line width: thinner than twice this is cut
const BRIDGE := 1.5                      # line widths: a neck cut shorter than this is kept
const WIDTH := 0.010                     # m: the hull's (Style.toon outline_width for a body's part)
const Style = preload("res://style.gd")
const EDT_STEPS := [32, 16, 8, 4, 2, 1, 1]
const DISC_STEPS := [32, 16, 8, 4, 2, 1, 1]

var out_tex := Texture2DRD.new()
## --ink-fade=FULL,GONE (px): lines fade by their own thickness on screen, full at FULL
## wide, gone at GONE (ink_open.comp); off (0,0) by default, 2,0.75 was tried
var fade := Vector2.ZERO
## --ink-notch=0: no notch fill (ink_open.comp `fill_notch`, ink_composite.gdshader `notch_far`):
## the line's spike into a concave corner of the body (the neck) left cut, the background
## showing between the line and the skin
var notch := true
## the owner view's (ink_owner_fx.gd; null: colours from the ink view alone): each line
## pixel takes its frontmost hull's colour from there
var owner = null

var _rd: RenderingDevice
var _shader := RID()
var _pipe := RID()
var _sampler := RID()
var _tex := {}
var _made: Array[RID] = []
var _size := Vector2i.ZERO
var _pending := Vector2i.ZERO


func _init() -> void:
	effect_callback_type = EFFECT_CALLBACK_TYPE_POST_TRANSPARENT
	access_resolved_depth = true
	access_resolved_color = true
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--ink-fade="):
			var v := a.get_slice("=", 1).split(",")
			fade = Vector2(float(v[0]), float(v[1]) if v.size() > 1 else 0.0)
		elif a.begins_with("--ink-notch="):
			notch = a.get_slice("=", 1) != "0"
	RenderingServer.call_on_render_thread(_setup)


func _setup() -> void:
	_rd = RenderingServer.get_rendering_device()
	var src := RDShaderSource.new()
	src.language = RenderingDevice.SHADER_LANGUAGE_GLSL
	src.source_compute = FileAccess.get_file_as_string("res://ink_open.comp")
	var spirv := _rd.shader_compile_spirv_from_source(src)
	if spirv.compile_error_compute != "":
		push_error("ink_open.comp: " + spirv.compile_error_compute)
		return
	_shader = _rd.shader_create_from_spirv(spirv)
	_pipe = _rd.compute_pipeline_create(_shader)
	var ss := RDSamplerState.new()
	ss.min_filter = RenderingDevice.SAMPLER_FILTER_NEAREST
	ss.mag_filter = RenderingDevice.SAMPLER_FILTER_NEAREST
	_sampler = _rd.sampler_create(ss)
	_make_targets(Vector2i(8, 8))


func _make_targets(size: Vector2i) -> void:
	# (old ones aren't freed mid-frame; release() frees every one made)
	var fmt := RDTextureFormat.new()
	fmt.format = RenderingDevice.DATA_FORMAT_R32G32B32A32_SFLOAT
	fmt.width = size.x
	fmt.height = size.y
	fmt.usage_bits = RenderingDevice.TEXTURE_USAGE_STORAGE_BIT | RenderingDevice.TEXTURE_USAGE_SAMPLING_BIT \
		| RenderingDevice.TEXTURE_USAGE_CAN_UPDATE_BIT
	for name in ["info", "f0", "f1", "out"]:
		_tex[name] = _rd.texture_create(fmt, RDTextureView.new())
		_made.append(_tex[name])
	out_tex.texture_rd_rid = _tex["out"]
	_size = size


func _resize_later(size: Vector2i) -> void:
	RenderingServer.call_on_render_thread(_make_targets.bind(size))


## Frees everything on the GPU (ink_view.gd, as it leaves the tree).
func release() -> void:
	RenderingServer.call_on_render_thread(_release)


func _release() -> void:
	if _rd == null:
		return
	out_tex.texture_rd_rid = RID()
	for r in [_pipe, _shader, _sampler]:
		if r.is_valid():
			_rd.free_rid(r)
	for t in _made:
		if t.is_valid():
			_rd.free_rid(t)
	_made.clear()
	_tex.clear()
	_pipe = RID()
	_shader = RID()
	_sampler = RID()


func _image(binding: int, rid: RID) -> RDUniform:
	var u := RDUniform.new()
	u.uniform_type = RenderingDevice.UNIFORM_TYPE_IMAGE
	u.binding = binding
	u.add_id(rid)
	return u


func _sampled(binding: int, rid: RID) -> RDUniform:
	var u := RDUniform.new()
	u.uniform_type = RenderingDevice.UNIFORM_TYPE_SAMPLER_WITH_TEXTURE
	u.binding = binding
	u.add_id(_sampler)
	u.add_id(rid)
	return u


func _render_callback(_type: int, render_data: RenderData) -> void:
	if not _pipe.is_valid():
		return
	var buffers := render_data.get_render_scene_buffers() as RenderSceneBuffersRD
	if buffers == null:
		return
	var size := buffers.get_internal_size()
	if size.x == 0 or size.y == 0:
		return
	if size != _size:
		if size != _pending:
			_pending = size
			_resize_later.call_deferred(size)
		return
	var color := buffers.get_texture("render_buffers", "color")
	var depth := buffers.get_texture("render_buffers", "depth")
	if not color.is_valid() or not depth.is_valid():
		return
	# (the corrected, reverse-z projection: linear depth from its z and w columns)
	var proj: Projection = render_data.get_render_scene_data().get_cam_projection()
	var has_owner: bool = owner != null and owner.color.is_valid() and owner.size == size
	var own: RID = owner.color if has_owner else color
	var sz := Vector2(size)
	var pass_fn := func(mode: int, stride: float, fin: String, fout: String) -> void:
		var uniforms := [_sampled(0, color), _sampled(1, depth), _image(2, _tex["info"]),
			_image(3, _tex[fin]), _image(4, _tex[fout]), _image(5, _tex["out"]), _sampled(6, own)]
		var set_rid := UniformSetCacheRD.get_cache(_shader, 0, uniforms)
		var push := PackedFloat32Array([sz.x, sz.y, float(mode), stride, proj.z.z, proj.w.z,
			absf(proj.y.y), WIDTH * Style.ink_width, RHO_FRAC, BRIDGE, fade.x, fade.y,
			1.0 if has_owner else 0.0, 1.0 if proj.is_orthogonal() else 0.0, 1.0 if notch else 0.0, 0.0])
		var cl := _rd.compute_list_begin()
		_rd.compute_list_bind_compute_pipeline(cl, _pipe)
		_rd.compute_list_bind_uniform_set(cl, set_rid, 0)
		_rd.compute_list_set_push_constant(cl, push.to_byte_array(), push.size() * 4)
		_rd.compute_list_dispatch(cl, ceili(sz.x / 8.0), ceili(sz.y / 8.0), 1)
		_rd.compute_list_end()
	# decode, then the distance from each ink pixel to the nearest non-ink one
	pass_fn.call(0, 0.0, "f1", "f0")
	var a := "f0"
	var b := "f1"
	for st in EDT_STEPS:
		pass_fn.call(1, float(st), a, b)
		var t := a
		a = b
		b = t
	# the core's discs, then each pixel's nearest disc edge
	pass_fn.call(2, 0.0, a, b)
	var t2 := a
	a = b
	b = t2
	for st in DISC_STEPS:
		pass_fn.call(3, float(st), a, b)
		var t := a
		a = b
		b = t
	pass_fn.call(4, 0.0, a, b)
