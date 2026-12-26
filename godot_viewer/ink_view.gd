extends Node
## The bodies' hull outlines (wrestlers, props, the gyoji: every Style.body_part) drawn in
## a view of their own, opened there and laid back into the main view: one ink view per
## world that draws inked parts (Style.ink_on; ink_auto.gd adds them, the replay viewer
## makes its own). The opening (ink_fx.gd, ink_open.comp)
## takes away every part of a line thinner than about half its width (the sharp tapers
## where a line runs into another part, and thin necks) and rounds the ends it cuts: what
## is left is the union of discs that fit in the line.
##
## The ink view is a SubViewport sharing the main view's world, its camera matching the
## main camera every frame just before drawing, seeing only layer INK_LAYER: for each
## body part a child mesh there drawn as an occluder (ink_body.gdshader) with the hull
## after it (ink_hull.gdshader, its line colour's palette index). The main view's camera
## leaves that layer out, and the parts leave out their own hull pass (Style.ink_route);
## the lines through geometry and over face art stay theirs. Parts are picked up from
## Style.INK_GROUP as they come (a new replay's, the gyoji's when it builds), so this node
## stays across replays. A part whose `glow` instance uniform (grip_glow.gd) comes up
## gets a palette slot of its own, set each frame to its line colour mixed toward its
## `glow_tint` as outline.gdshader would. ink_composite.gdshader, a full-screen quad under
## the main camera, lays the result in.
##
##   var ink := InkView.new()
##   add_child(ink); ink.setup(camera)

const Style = preload("res://style.gd")
const InkFx = preload("res://ink_fx.gd")

const GROUP := "ink_views"        # every ink view: one per world that draws inked parts (ink_auto.gd)
const INK_LAYER := 20             # render layer (1-based): the ink view's own
const OWNER_LAYER := 18           # the owner view's: hulls' front faces (ink_owner.gdshader; only 20 layers, 19 is venue.gd's soft one)
const WIDTH := 0.010              # m: the hull's

const SLOTS := 16                 # palette slots (ink_hull.gdshader's code: (index + 1) / 32) ...
const SEAM := 16                  # ... and their copies SEAM on, the seams' (ink_seam.gdshader), which the opening leaves whole

var _vp: SubViewport
var _cam: Camera3D
var _main_cam: Camera3D
var _fx
var _quad: MeshInstance3D
var _cm: ShaderMaterial
var _body_m: ShaderMaterial
var _palette := PackedColorArray()
var _used := []                   # per slot: the line colour it holds, or null (free)
var _shared := {}                 # line colour (html) -> slot
var _hull_m: ShaderMaterial
var _occ_m: ShaderMaterial        # the dohyo's, depth only (ink_occluder.gdshader)
var _seam_m: ShaderMaterial       # where a body meets the dohyo (ink_seam.gdshader)
var _back_shader: Shader = preload("res://ink_backing.gdshader")
var _back_m: ShaderMaterial       # this view's backing (ink_backing.gdshader: its ink_out, its height)
var _scan_key := Vector3i(-1, -1, -1)   # _tree_key() at the last scan for new parts
var _parts: Array = []            # [MeshInstance3D, its ink dup, line colour, own glow slot or -1, its owner dup or null]
var _owner_vp: SubViewport        # who owns each line pixel: the part whose hull is in front (--ink-owner=0: off)
var _owner_cam: Camera3D
var _owner_m: ShaderMaterial


## An inked part drawn with its own plain hull again (where no ink view draws its world).
static func plain_hull(mi: MeshInstance3D) -> void:
	var own := mi.material_override as ShaderMaterial
	if own and own.get_shader_parameter("albedo") is Color:
		mi.material_override = Style.toon(own.get_shader_parameter("albedo"), WIDTH, true)


## The ink view drawing `world`, or null.
static func view_for(tree: SceneTree, world: World3D) -> Node:
	for v in tree.get_nodes_in_group(GROUP):
		if is_instance_valid(v) and v.is_inside_tree() and not v.is_queued_for_deletion() \
				and v.get_viewport().find_world_3d() == world:
			return v
	return null


## The main camera this view follows (ink_auto.gd swaps the view when a scene changes cameras).
func main_camera() -> Camera3D:
	return _main_cam


## `main_cam`: the main view's camera.
func setup(main_cam: Camera3D) -> void:
	add_to_group(GROUP)
	_main_cam = main_cam
	main_cam.set_cull_mask_value(INK_LAYER, false)
	main_cam.set_cull_mask_value(OWNER_LAYER, false)
	if not "--ink-owner=0" in OS.get_cmdline_user_args():
		# drawn before the ink view (added first), MSAA off: one owner a pixel
		_owner_vp = SubViewport.new()
		_owner_vp.world_3d = get_viewport().find_world_3d()
		_owner_vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
		_owner_vp.size = get_viewport().size
		add_child(_owner_vp)
		_owner_cam = Camera3D.new()
		_owner_cam.cull_mask = 0
		_owner_cam.set_cull_mask_value(OWNER_LAYER, true)
		var oenv := Environment.new()
		oenv.background_mode = Environment.BG_COLOR
		oenv.background_color = Color(0, 0, 0, 0)
		_owner_cam.environment = oenv
		var ocomp := Compositor.new()
		ocomp.compositor_effects = [preload("res://ink_owner_fx.gd").new()]
		_owner_cam.compositor = ocomp
		_owner_vp.add_child(_owner_cam)
		_owner_cam.current = true
		_owner_m = ShaderMaterial.new()
		_owner_m.shader = load("res://ink_owner.gdshader")
		_owner_m.set_shader_parameter("width", WIDTH * Style.ink_width)
	_vp = SubViewport.new()
	_vp.world_3d = get_viewport().find_world_3d()     # (a SubViewport's own world, or the window's)
	_vp.msaa_3d = Style.ink_msaa      # 8x (--msaa=MAIN,INK)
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
	if _owner_cam:
		_fx.owner = _owner_cam.compositor.compositor_effects[0]
	var comp := Compositor.new()
	comp.compositor_effects = [_fx]
	_cam.compositor = comp
	_vp.add_child(_cam)
	_cam.current = true
	_palette.resize(SLOTS + SEAM)
	_used.resize(SLOTS)
	_body_m = ShaderMaterial.new()
	_body_m.shader = load("res://ink_body.gdshader")
	_occ_m = ShaderMaterial.new()
	_occ_m.shader = load("res://ink_occluder.gdshader")
	_seam_m = ShaderMaterial.new()
	_seam_m.shader = load("res://ink_seam.gdshader")
	_seam_m.set_shader_parameter("width", WIDTH * Style.ink_width)
	_seam_m.set_shader_parameter("soft", 0.01)     # (an anti-aliased edge: the composite blurs it with the rest)
	_quad = MeshInstance3D.new()
	var q := QuadMesh.new()
	q.size = Vector2(2, 2)
	_quad.mesh = q
	_quad.extra_cull_margin = 16384.0
	_quad.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_cm = ShaderMaterial.new()
	_cm.shader = load("res://ink_composite.gdshader")
	_cm.render_priority = 8     # after face.gd's layers and the nosebleed (2), before the icons (10)
	_cm.set_shader_parameter("ink_tex", _fx.out_tex)
	_cm.set_shader_parameter("palette", _palette)
	_cm.set_shader_parameter("ink_set", true)
	_cm.set_shader_parameter("soft", Style.ink_soft)     # a blur of the lines, px (--ink-soft=PX, replay_viewer.gd)
	_quad.material_override = _cm
	main_cam.add_child(_quad)
	_back_m = ShaderMaterial.new()
	_back_m.shader = _back_shader
	_back_m.set_shader_parameter("ink_out", _fx.out_tex)
	RenderingServer.frame_pre_draw.connect(_sync)


func _tree_key() -> Vector3i:
	var tree := get_tree()
	return Vector3i(tree.get_node_count(), tree.get_node_count_in_group(Style.INK_GROUP),
		tree.get_node_count_in_group("ink_occluders"))


## A free palette slot (freeing those no live part uses when none is left), or -1.
func _free_slot() -> int:
	var i := _used.find(null)
	if i >= 0:
		return i
	var live := {}
	for p in _parts:
		if is_instance_valid(p[0]):
			live[p[3] if p[3] >= 0 else _shared.get(p[2].to_html(), -1)] = true
	for k in SLOTS:
		if not live.has(k):
			_used[k] = null
	for key in _shared.keys():
		if not live.has(_shared[key]):
			_shared.erase(key)
	return _used.find(null)


## The hull pass every ink dup shares (its palette slot is the dup's own `index`, an
## instance uniform, so skin.gd can give each dup its own copy for its part's skin).
func _hull() -> ShaderMaterial:
	if _hull_m == null:
		_hull_m = ShaderMaterial.new()
		_hull_m.shader = load("res://ink_hull.gdshader")
		_hull_m.set_shader_parameter("width", WIDTH * Style.ink_width)
		_hull_m.next_pass = _seam_m     # then where the part meets the dohyo
	return _hull_m


## Slot `i`'s colour, for the hull's code and the seam's.
func _set_pal(i: int, c: Color) -> void:
	_palette[i] = c
	_palette[i + SEAM] = c


## The shared slot for line colour `line`.
func _slot_for(line: Color) -> int:
	var key := line.to_html()
	if _shared.has(key):
		return _shared[key]
	var i := _free_slot()
	if i < 0:
		return 0
	_used[i] = line
	_set_pal(i, line)
	_shared[key] = i
	return i


## Parts tagged since the last frame get their ink dup; parts gone are dropped. Run
## each frame, and by the replay viewer once its parts are built, before skin.gd
## collects the skin materials under each part (the dups ride the skin too).
func pick_up() -> void:
	_parts = _parts.filter(func(p): return is_instance_valid(p[0]))
	for n in get_tree().get_nodes_in_group(Style.INK_GROUP):
		var mi := n as MeshInstance3D
		if mi == null or mi.has_meta("inked") or not mi.is_inside_tree():
			continue
		if mi.get_world_3d() != _vp.world_3d:
			continue     # another world's (a stat card portrait's SubViewport): its own view's, or ink_auto.gd's plain hull
		mi.set_meta("inked", true)
		var toon := mi.material_override as ShaderMaterial
		if toon == null or toon.get_shader_parameter("albedo") == null:
			continue     # no longer drawn as a toon body (a drive echo's copy, drive_echo.gd): not inked
		var c := Color(0.5, 0.5, 0.5)
		var mat := mi.material_override as ShaderMaterial
		if mat and mat.get_shader_parameter("albedo") is Color:   # (a shader without albedo: grey)
			c = mat.get_shader_parameter("albedo")
		var line := Style.ink_line(c)
		var dup := MeshInstance3D.new()
		dup.name = "Ink"
		dup.mesh = mi.mesh
		dup.layers = 0
		dup.set_layer_mask_value(INK_LAYER, true)
		dup.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var m := _body_m.duplicate() as ShaderMaterial
		m.next_pass = _hull()
		dup.material_override = m
		dup.set_instance_shader_parameter("index", float(_slot_for(line)))
		for k in ["outline_shape", "outline_box", "outline_round"]:     # the part's shape, for the seam (Style.outline_shape)
			var v = mi.get_instance_shader_parameter(k)
			if v != null:
				dup.set_instance_shader_parameter(k, v)
		mi.add_child(dup)
		# and in the main view, its line's colour just behind its edge (ink_backing.gdshader)
		var back := MeshInstance3D.new()
		back.name = "InkBack"
		back.mesh = mi.mesh
		back.layers = mi.layers
		back.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		back.material_override = _back_m
		back.set_instance_shader_parameter("color", line)
		mi.add_child(back)
		var own: MeshInstance3D = null
		if _owner_m:
			own = MeshInstance3D.new()
			own.name = "InkOwner"
			own.mesh = mi.mesh
			own.layers = 0
			own.set_layer_mask_value(OWNER_LAYER, true)
			own.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			own.material_override = _owner_m
			own.set_instance_shader_parameter("index", dup.get_instance_shader_parameter("index"))
			mi.add_child(own)
		_parts.append([mi, dup, line, -1, own])


## The dohyo's meshes (dohyo.gd's "ink_occluders") get a depth-only copy in the ink view:
## the hulls hide behind the clay there as in the main view, and the seams find it.
func _pick_up_occluders() -> void:
	for n in get_tree().get_nodes_in_group("ink_occluders"):
		var mi := n as MeshInstance3D
		if mi == null or mi.has_meta("inked") or not mi.is_inside_tree() or mi.get_world_3d() != _vp.world_3d:
			continue
		mi.set_meta("inked", true)
		var dup := MeshInstance3D.new()
		dup.name = "InkOccluder"
		dup.mesh = mi.mesh
		dup.layers = 0
		dup.set_layer_mask_value(INK_LAYER, true)
		dup.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		dup.material_override = _occ_m
		mi.add_child(dup)


## A glowing part's own slot: its line mixed toward its glow tint, in linear light as
## outline.gdshader mixes (source_color); back to the shared slot when the glow is gone.
func _glows() -> void:
	for p in _parts:
		var mi: MeshInstance3D = p[0]
		var g = mi.get_instance_shader_parameter("glow")
		var k: float = g if g is float else 0.0
		if k > 0.001 and p[3] < 0:
			var i := _free_slot()
			if i < 0:
				continue
			_used[i] = p[2]
			p[3] = i
			(p[1] as MeshInstance3D).set_instance_shader_parameter("index", float(i))
			if p[4]:
				(p[4] as MeshInstance3D).set_instance_shader_parameter("index", float(i))
		elif k <= 0.001 and p[3] >= 0:
			_used[p[3]] = null
			p[3] = -1
			(p[1] as MeshInstance3D).set_instance_shader_parameter("index", float(_slot_for(p[2])))
			if p[4]:
				(p[4] as MeshInstance3D).set_instance_shader_parameter("index", float(_slot_for(p[2])))
			continue
		if p[3] >= 0:
			var t = mi.get_instance_shader_parameter("glow_tint")
			var tint: Color = t if t is Color else Color(0.98, 0.97, 0.95)
			var line: Color = p[2]
			_set_pal(p[3], line.srgb_to_linear().lerp(tint.srgb_to_linear(), k).linear_to_srgb())
	_cm.set_shader_parameter("palette", _palette)
	# an underwater lens (underwater.gdshader) covers the transparent pass with its screen
	# copy, taken before it: it lays the lines in itself
	for n in get_tree().get_nodes_in_group("ink_lens"):
		var mi := n as MeshInstance3D
		var lm := mi.material_override as ShaderMaterial if mi else null
		if lm == null or not mi.is_visible_in_tree() or mi.get_world_3d() != _vp.world_3d:
			continue
		if lm.get_shader_parameter("ink_tex") != _fx.out_tex:
			lm.set_shader_parameter("ink_tex", _fx.out_tex)
			lm.set_shader_parameter("ink_on", true)
		lm.set_shader_parameter("ink_palette", _palette)


## The ink camera matches the main one (after this frame's camera moves, shake
## included) and the view the window.
func _sync() -> void:
	if not is_instance_valid(_main_cam) or _vp == null:
		return
	# a host SubViewport that stopped drawing (the replay grid's hidden cells) stops its ink too:
	# these views draw always, and a hidden cell's kept drawing (8x MSAA) to nothing
	var host := get_viewport()
	var mode := SubViewport.UPDATE_ALWAYS
	if host is SubViewport and (host as SubViewport).render_target_update_mode == SubViewport.UPDATE_DISABLED:
		mode = SubViewport.UPDATE_DISABLED
	if _vp.render_target_update_mode != mode:
		_vp.render_target_update_mode = mode
		if _owner_vp:
			_owner_vp.render_target_update_mode = mode
	if mode == SubViewport.UPDATE_DISABLED:
		return
	# new parts only come with new nodes: scan the groups again only when the tree's node count or theirs
	# changed (each of the replay grid's cells' views scanned every cell's parts every frame)
	if _scan_key != _tree_key():
		pick_up()
		_pick_up_occluders()
		_scan_key = _tree_key()
	_glows()
	# the main view's own pixels (its visible rect is in canvas units, which a resized
	# window's stretch makes differ: the lines came out shifted and scaled)
	var want: Vector2i = get_viewport().size
	if _vp.size != want:
		_vp.size = want
	_back_m.set_shader_parameter("ink_view_h", float(want.y))
	if _owner_vp and _owner_vp.size != want:
		_owner_vp.size = want
	for c in [_cam, _owner_cam]:
		if c == null:
			continue
		c.global_transform = _main_cam.global_transform
		c.projection = _main_cam.projection
		c.fov = _main_cam.fov
		c.size = _main_cam.size
		c.near = _main_cam.near
		c.far = _main_cam.far
		c.keep_aspect = _main_cam.keep_aspect
		c.h_offset = _main_cam.h_offset
		c.v_offset = _main_cam.v_offset
		c.frustum_offset = _main_cam.frustum_offset


func _exit_tree() -> void:
	if RenderingServer.frame_pre_draw.is_connected(_sync):
		RenderingServer.frame_pre_draw.disconnect(_sync)
	if _cam:
		_cam.compositor = null
	if is_instance_valid(_quad):
		_quad.queue_free()     # (it hangs under the main camera, which stays)
	if _fx:
		_fx.release()
