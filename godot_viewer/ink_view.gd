extends Node
## The wrestlers' hull outlines drawn in a view of their own, opened there and laid back
## into the main view (prototype: `--ink=1` in the replay viewer). The opening
## (ink_fx.gd, ink_open.comp) takes away every part of a line thinner than about half
## its width (the sharp tapers where a line runs into another part, and thin necks)
## and rounds the ends it cuts: what is left is the union of discs that fit in the
## line.
##
## The ink view is a SubViewport sharing the main view's world, its camera matching the
## main camera every frame just before drawing, seeing only layer INK_LAYER: for each
## wrestler part a child mesh there drawn as an occluder (ink_body.gdshader) with the
## hull after it (ink_hull.gdshader, its line colour's palette index). The main view's
## camera leaves that layer out, and its bodies leave out their own hull pass
## (Style.ink_route); the lines through geometry and over face art stay theirs.
## ink_composite.gdshader, a full-screen quad under the main camera, lays the result in.
##
##   var ink := InkView.new()
##   add_child(ink); ink.setup(camera, meshes)     # the wrestlers' geom MeshInstance3Ds

const Style = preload("res://style.gd")
const InkFx = preload("res://ink_fx.gd")

const INK_LAYER := 20             # render layer (1-based): the ink view's own
const WIDTH := 0.010              # m: the hull's

var _vp: SubViewport
var _cam: Camera3D
var _main_cam: Camera3D
var _fx
var _quad: MeshInstance3D
var _palette := PackedColorArray()
var _hulls := {}                  # palette index -> ShaderMaterial


## `main_cam`: the main view's camera; `meshes`: the wrestlers' parts.
func setup(main_cam: Camera3D, meshes: Array) -> void:
	_main_cam = main_cam
	main_cam.set_cull_mask_value(INK_LAYER, false)
	_vp = SubViewport.new()
	_vp.world_3d = get_viewport().world_3d
	_vp.msaa_3d = Viewport.MSAA_8X
	_vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	_vp.size = get_viewport().size
	add_child(_vp)
	_cam = Camera3D.new()
	_cam.cull_mask = 0
	_cam.set_cull_mask_value(INK_LAYER, true)
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color(0, 0, 0, 0)
	_cam.environment = env
	_fx = InkFx.new()
	var comp := Compositor.new()
	comp.compositor_effects = [_fx]
	_cam.compositor = comp
	_vp.add_child(_cam)
	_cam.current = true
	_palette.resize(32)
	var body_m := ShaderMaterial.new()
	body_m.shader = load("res://ink_body.gdshader")
	for mi in meshes:
		var c := Color(0.5, 0.5, 0.5)
		var mat := (mi as MeshInstance3D).material_override as ShaderMaterial
		if mat:
			c = mat.get_shader_parameter("albedo")
		var dup := MeshInstance3D.new()
		dup.name = "Ink"
		dup.mesh = mi.mesh
		dup.layers = 0
		dup.set_layer_mask_value(INK_LAYER, true)
		dup.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var m := body_m.duplicate() as ShaderMaterial
		m.next_pass = _hull(Style.line_color(c))
		dup.material_override = m
		mi.add_child(dup)
	_quad = MeshInstance3D.new()
	var q := QuadMesh.new()
	q.size = Vector2(2, 2)
	_quad.mesh = q
	_quad.extra_cull_margin = 16384.0
	_quad.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var cm := ShaderMaterial.new()
	cm.shader = load("res://ink_composite.gdshader")
	cm.render_priority = 8     # after face.gd's layers and the nosebleed (2), before the icons (10)
	cm.set_shader_parameter("ink_tex", _fx.out_tex)
	cm.set_shader_parameter("palette", _palette)
	cm.set_shader_parameter("ink_set", true)
	_quad.material_override = cm
	main_cam.add_child(_quad)
	RenderingServer.frame_pre_draw.connect(_sync)


## The hull material for line colour `line` (one per colour, its palette index).
func _hull(line: Color) -> ShaderMaterial:
	var idx := -1
	for i in _hulls.size():
		if _palette[i].is_equal_approx(line):
			idx = i
	if idx < 0:
		idx = mini(_hulls.size(), 31)
		_palette[idx] = line
		var h := ShaderMaterial.new()
		h.shader = load("res://ink_hull.gdshader")
		h.set_shader_parameter("width", WIDTH)
		h.set_shader_parameter("index", float(idx))
		_hulls[idx] = h
	return _hulls[idx]


## The ink camera matches the main one (after this frame's camera moves, shake
## included) and the view the window.
func _sync() -> void:
	if not is_instance_valid(_main_cam) or _vp == null:
		return
	# the main view's own pixels (its visible rect is in canvas units, which a resized
	# window's stretch makes differ: the lines came out shifted and scaled)
	var want: Vector2i = get_viewport().size
	if _vp.size != want:
		_vp.size = want
	_cam.global_transform = _main_cam.global_transform
	_cam.projection = _main_cam.projection
	_cam.fov = _main_cam.fov
	_cam.size = _main_cam.size
	_cam.near = _main_cam.near
	_cam.far = _main_cam.far
	_cam.keep_aspect = _main_cam.keep_aspect
	_cam.h_offset = _main_cam.h_offset
	_cam.v_offset = _main_cam.v_offset
	_cam.frustum_offset = _main_cam.frustum_offset


func _exit_tree() -> void:
	if RenderingServer.frame_pre_draw.is_connected(_sync):
		RenderingServer.frame_pre_draw.disconnect(_sync)
	if _cam:
		_cam.compositor = null
	if is_instance_valid(_quad):
		_quad.queue_free()     # (it hangs under the main camera, which stays)
	if _fx:
		_fx.release()
