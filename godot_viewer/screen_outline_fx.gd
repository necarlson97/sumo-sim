## The screen outlines' compute passes (docs/screen_outlines.md; Style.screen_outline_compositor
## puts this on the camera): after the opaque pass, before the transparent one where
## the outline passes draw.
##   1. screen_outline_seeds.comp: every outlined body pixel on the front side of an
##      edge becomes a seed: its edge point to a fraction of a pixel, the way out,
##      how sure the edge is, the line's width, depth and colour.
##   2. screen_outline_smooth.comp: each seed's strength and edge point averaged
##      along its edge.
##   3. screen_outline_jfa.comp: a jump flood gives every pixel its nearest inking
##      seed.
## The outline passes then just read the field: a pixel's ink is the width times
## the strength less its distance to that seed's edge point (round ends, tapering
## where a fold fades), the stencil and depth masks keeping it to the right samples.
## Every pixel near a line reads one coherent answer instead of judging it alone
## (line ends dithered, junctions speckled). The compute shaders are plain GLSL read
## as text (.comp: not imported), compiled here.
extends CompositorEffect

const SMOOTH_RADIUS := 2.0
const INK_MIN := 0.01                 # a seed inks once its smoothed strength passes this
# from wider than any line (a close-up's is ~20 px), with extra fine passes after (JFA+2):
# from 16, with one extra 1, the field went wrong far from a chain of seeds, wedges
# bitten out of a wide line's outer edge
const JFA_STEPS := [64, 32, 16, 8, 4, 2, 1, 2, 1]

var seed_a_tex := Texture2DRD.new()   # for the outline passes
var seed_b_tex := Texture2DRD.new()
var field_tex := Texture2DRD.new()     # nearest seed by plain distance
var prio_tex := Texture2DRD.new()      # the nearest surface's seed whose line covers fully, else the nearest
var depth_gap := 0.02                 # keep in step with screen_outline_seedline.gdshaderinc
var gap_per_m := 0.002
var fold_deg := 35.0
var width := 0.0075                   # m, the line's width, 0.75 of the hulls' (--outline-width=M tries another)
var min_contrast := 99.0             # colour coverage off (seeds.comp): its edge points were noisy, and the smoothing pass's line fit places them better; 0.06 to try it again

var _rd: RenderingDevice
var _shaders := {}                    # name -> shader RID
var _pipes := {}                      # name -> pipeline RID
var _sampler := RID()
var _tex := {}                        # name -> texture RID
var _made: Array[RID] = []            # every texture made, resizes' old ones too (freed in release)
var _size := Vector2i.ZERO
var _pending := Vector2i.ZERO


func _init() -> void:
	effect_callback_type = EFFECT_CALLBACK_TYPE_POST_OPAQUE
	# (the outline passes' own hint_normal_roughness_texture already has the prepass
	# write the normal-roughness buffer; asking here too broke their pipeline)
	access_resolved_depth = true
	access_resolved_color = true
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--outline-width="):
			width = float(a.get_slice("=", 1))
	RenderingServer.call_on_render_thread(_setup)


func _setup() -> void:
	_rd = RenderingServer.get_rendering_device()
	for name in ["seeds", "smooth", "jfa"]:
		var sh := _compile("res://screen_outline_%s.comp" % name)
		if sh.is_valid():
			_shaders[name] = sh
			_pipes[name] = _rd.compute_pipeline_create(sh)
	var ss := RDSamplerState.new()
	ss.min_filter = RenderingDevice.SAMPLER_FILTER_NEAREST
	ss.mag_filter = RenderingDevice.SAMPLER_FILTER_NEAREST
	_sampler = _rd.sampler_create(ss)
	# real textures from the start: the outline materials bind them before the first
	# frame's passes run, and an empty Texture2DRD broke their pipeline
	_make_targets(Vector2i(8, 8))


func _compile(path: String) -> RID:
	var src := RDShaderSource.new()
	src.language = RenderingDevice.SHADER_LANGUAGE_GLSL
	src.source_compute = FileAccess.get_file_as_string(path)
	var spirv := _rd.shader_compile_spirv_from_source(src)
	if spirv.compile_error_compute != "":
		push_error("%s: %s" % [path, spirv.compile_error_compute])
		return RID()
	return _rd.shader_create_from_spirv(spirv)


func _make_targets(size: Vector2i) -> void:
	# (old ones are not freed here: freeing them mid-frame was an error; release() frees
	# every one made)
	var fmt := RDTextureFormat.new()
	fmt.format = RenderingDevice.DATA_FORMAT_R32G32B32A32_SFLOAT
	fmt.width = size.x
	fmt.height = size.y
	fmt.usage_bits = RenderingDevice.TEXTURE_USAGE_STORAGE_BIT | RenderingDevice.TEXTURE_USAGE_SAMPLING_BIT \
		| RenderingDevice.TEXTURE_USAGE_CAN_UPDATE_BIT
	for name in ["seed_a", "seed_b", "seed_a2", "seed_b2", "field0", "field1", "pfield0", "pfield1"]:
		_tex[name] = _rd.texture_create(fmt, RDTextureView.new())
		_made.append(_tex[name])
	seed_a_tex.texture_rd_rid = _tex["seed_a2"]
	seed_b_tex.texture_rd_rid = _tex["seed_b2"]
	# the field: init into field0, then each step swaps
	field_tex.texture_rd_rid = _tex["field0" if JFA_STEPS.size() % 2 == 0 else "field1"]
	prio_tex.texture_rd_rid = _tex["pfield0" if JFA_STEPS.size() % 2 == 0 else "pfield1"]
	_size = size


## Frees everything on the GPU (Style.release_screen_outlines, as the replay viewer
## leaves). Without it the effect, held by a static, outlived the renderer: leaked
## pipelines and uniform sets, and a crash at exit.
func release() -> void:
	RenderingServer.call_on_render_thread(_release)


func _release() -> void:
	if _rd == null:
		return
	for t in [seed_a_tex, seed_b_tex, field_tex, prio_tex]:
		t.texture_rd_rid = RID()
	for p in _pipes.values():
		if p.is_valid():
			_rd.free_rid(p)
	for sh in _shaders.values():
		if sh.is_valid():
			_rd.free_rid(sh)     # (its cached uniform sets go with it)
	for t in _made:
		if _rd.texture_is_valid(t):
			_rd.free_rid(t)
	if _sampler.is_valid():
		_rd.free_rid(_sampler)
	_pipes.clear()
	_shaders.clear()
	_made.clear()
	_tex.clear()
	_sampler = RID()


func _resize_later(size: Vector2i) -> void:
	RenderingServer.call_on_render_thread(_make_targets.bind(size))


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


func _dispatch(name: String, uniforms: Array, push: PackedFloat32Array, size: Vector2i) -> void:
	var set_rid := UniformSetCacheRD.get_cache(_shaders[name], 0, uniforms)
	var cl := _rd.compute_list_begin()
	_rd.compute_list_bind_compute_pipeline(cl, _pipes[name])
	_rd.compute_list_bind_uniform_set(cl, set_rid, 0)
	_rd.compute_list_set_push_constant(cl, push.to_byte_array(), push.size() * 4)
	_rd.compute_list_dispatch(cl, ceili(size.x / 8.0), ceili(size.y / 8.0), 1)
	_rd.compute_list_end()


func _render_callback(_type: int, render_data: RenderData) -> void:
	if _pipes.size() < 3:
		return
	var buffers := render_data.get_render_scene_buffers() as RenderSceneBuffersRD
	if buffers == null:
		return
	var size := buffers.get_internal_size()
	if size.x == 0 or size.y == 0:
		return
	if size != _size:
		# not now: the outline materials have bound the textures for this frame, and
		# swapping them mid-frame broke their pipeline. Resized before the next one
		# (one frame drawn with the old field)
		if size != _pending:
			_pending = size
			_resize_later.call_deferred(size)
		return
	var depth := buffers.get_texture("render_buffers", "depth")
	var color := buffers.get_texture("render_buffers", "color")
	var nr := buffers.get_texture("forward_clustered", "normal_roughness")
	if not depth.is_valid() or not nr.is_valid() or not color.is_valid():
		return
	# (this projection already has the renderer's depth correction and reverse z in
	# it, so its get_z_near / get_z_far are nonsense: linear depth comes from its z
	# and w columns, z = w.z / (stored + z.z))
	var proj: Projection = render_data.get_render_scene_data().get_cam_projection()
	var sz := Vector2(size)

	_dispatch("seeds", [_sampled(0, depth), _sampled(1, nr), _sampled(2, color),
		_image(3, _tex["seed_a"]), _image(4, _tex["seed_b"])],
		PackedFloat32Array([sz.x, sz.y, proj.z.z, proj.w.z, proj.x.x, absf(proj.y.y),
			depth_gap, gap_per_m, fold_deg, width, min_contrast, 0.0]), size)
	_dispatch("smooth", [_image(0, _tex["seed_a"]), _image(1, _tex["seed_b"]), _image(2, _tex["seed_a2"]), _image(3, _tex["seed_b2"])],
		PackedFloat32Array([sz.x, sz.y, SMOOTH_RADIUS, 0.0]), size)
	# two floods: plain distance (right as a flood only for a distance: the line's side),
	# and by the front-first rule (the outline passes need the front body's seeds where
	# the other's edge lies nearer: a front line over another's); the outline passes
	# weigh both fields' seeds round each pixel
	for f in [["field", 0.0], ["pfield", 1.0]]:
		var src: String = f[0] + "1"
		var dst: String = f[0] + "0"
		_dispatch("jfa", [_image(0, _tex["seed_a2"]), _image(1, _tex["seed_b2"]), _image(2, _tex[src]), _image(3, _tex[dst])],
			PackedFloat32Array([sz.x, sz.y, 0.0, INK_MIN, proj.z.z, proj.w.z, depth_gap, f[1]]), size)
		for st in JFA_STEPS:
			var t := src
			src = dst
			dst = t
			_dispatch("jfa", [_image(0, _tex["seed_a2"]), _image(1, _tex["seed_b2"]), _image(2, _tex[src]), _image(3, _tex[dst])],
				PackedFloat32Array([sz.x, sz.y, float(st), INK_MIN, proj.z.z, proj.w.z, depth_gap, f[1]]), size)
