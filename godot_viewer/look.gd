extends Node
## The gradient-and-grain pass's CPU side (autoload `Look`; the shading is
## look.gdshaderinc's, its knobs the `look_*` global shader parameters in
## project.godot):
##  * the flags: --grain=K (0 the old smooth light / shade edge), --grain-px=PX,
##    --gradient=K (0 off), --flush=K (0 off), --look-set=name=v;name=a,b,c,d
##    (any look_* global, the prefix optional);
##  * every mesh gets its own box (look_box_c / look_box_h, for LOOK_GRADIENT
##    shaders) as it enters the tree, so any object deepens toward its own bottom,
##    and under a venue or the crowd look_bg (--bg-shade=K: their shade's share);
##  * figure(parts): those meshes share one gradient, top to bottom of them all
##    in the world each frame (look_span), so a wrestler's parts don't each
##    restart it where they overlap.

const PARAMS := ["look_grain", "look_grain_px", "look_grain_spread", "look_shade_k", "look_bg_k", "look_grad", "look_grad_k",
	"look_flush", "look_flush_k"]

var _figures: Array = []    # [[MeshInstance3D, ...], ...]
var _spans: Array = []      # each figure's span last set and parts measured (look_span is only written when they change)


func _ready() -> void:
	process_priority = 1000     # after the viewers pose their bodies this frame
	for a in OS.get_cmdline_user_args():
		var v := a.get_slice("=", 1)
		if a.begins_with("--grain="):
			_set_global("look_grain", v)
		elif a.begins_with("--grain-px="):
			_set_global("look_grain_px", v)
		elif a.begins_with("--gradient="):
			_set_global("look_grad_k", v)
		elif a.begins_with("--bg-shade="):
			_set_global("look_bg_k", v)
		elif a.begins_with("--shade="):
			_set_global("look_shade_k", v)
		elif a.begins_with("--flush="):
			_set_global("look_flush_k", v)
		elif a.begins_with("--look-set="):
			for kv in a.trim_prefix("--look-set=").split(";", false):
				var k := kv.get_slice("=", 0).strip_edges()
				_set_global(k if k.begins_with("look_") else "look_" + k, kv.get_slice("=", 1))
	get_tree().node_added.connect(_on_node_added)


func _set_global(name: String, value: String) -> void:
	if not name in PARAMS:
		push_warning("look.gd: no global %s" % name)
		return
	var f := value.split(",")
	if f.size() == 4:
		RenderingServer.global_shader_parameter_set(name,
			Vector4(f[0].to_float(), f[1].to_float(), f[2].to_float(), f[3].to_float()))
	else:
		RenderingServer.global_shader_parameter_set(name, value.to_float())


func _on_node_added(n: Node) -> void:
	if n is MeshInstance3D or n is MultiMeshInstance3D:
		_box.call_deferred(n)     # (builders often hand it its mesh just after adding it)
	elif n is DirectionalLight3D:
		_floor.call_deferred(n)


## Tells the shaders where `l`'s cast shadow bottoms out (look_shade_at's
## floor_at, read as SPECULAR_AMOUNT: a directional light's light_specular), so the grain stays on
## the shadow's edge.
func _floor(o: Variant) -> void:
	var l: DirectionalLight3D = o as DirectionalLight3D if is_instance_valid(o) else null
	if l:
		l.light_specular = (1.0 - l.shadow_opacity) if l.shadow_enabled else 1.0


## Hands `gi` its mesh's box for the gradient (instance uniforms: shaders
## without LOOK_GRADIENT ignore them).
func _box(o: Variant) -> void:     # (untyped: it may be freed by now)
	if not is_instance_valid(o):
		return
	var gi := o as GeometryInstance3D
	var mesh: Mesh = null
	if gi is MeshInstance3D:
		mesh = (gi as MeshInstance3D).mesh
	elif gi is MultiMeshInstance3D and (gi as MultiMeshInstance3D).multimesh:
		mesh = (gi as MultiMeshInstance3D).multimesh.mesh
	if mesh == null:
		return
	var b := mesh.get_aabb()
	gi.set_instance_shader_parameter("look_box_c", b.get_center())
	gi.set_instance_shader_parameter("look_box_h", b.size / 2.0)
	if _in_background(gi):
		gi.set_instance_shader_parameter("look_bg", 1.0)


## The scripts whose subtrees are background (lighter shade, look_bg_k): the
## venues, the crowd and the ground (the dohyo, in a venue or bare, and the
## flat training floor), so the wrestlers, gyoji and props stand out.
const BACKGROUND := ["res://venues/venue.gd", "res://crowd.gd", "res://dohyo.gd", "res://flat_ground.gd"]


func _in_background(n: Node) -> bool:
	while n:
		var s: Script = n.get_script()
		if s and s.resource_path in BACKGROUND:
			return true
		n = n.get_parent()
	return false


## `parts` (MeshInstance3Ds) share one top-down gradient, a whole figure's.
func figure(parts: Array) -> void:
	_figures.append(parts)
	_spans.append(Vector3.INF)


func _process(_delta: float) -> void:
	var kept: Array = []
	var kept_spans: Array = []
	for fi in _figures.size():
		var parts: Array = _figures[fi]
		var top := -INF
		var bottom := INF
		var live: Array = []
		var measured := 0
		for mi in parts:
			if not is_instance_valid(mi):
				continue
			live.append(mi)
			if not (mi as Node3D).is_inside_tree() or (mi as MeshInstance3D).mesh == null:
				continue
			var b: AABB = (mi as Node3D).global_transform * (mi as MeshInstance3D).get_aabb()
			top = maxf(top, b.end.y)
			bottom = minf(bottom, b.position.y)
			measured += 1
		if live.is_empty():
			continue
		var key := Vector3(top, bottom, measured)
		var last: Vector3 = _spans[fi]
		if top > bottom and key != last:
			for mi in live:
				(mi as GeometryInstance3D).set_instance_shader_parameter("look_span", Vector2(top, bottom))
			last = key
		kept.append(live)
		kept_spans.append(last)
	_figures = kept
	_spans = kept_spans
